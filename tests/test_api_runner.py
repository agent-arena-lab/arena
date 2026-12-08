"""api/run.py: Cloud-API-Variante des Harness, getestet gegen einen simulierten OpenAI-kompatiblen Anbieter."""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

from arena.config import ModelCfg

SPEC = importlib.util.spec_from_file_location("api_run", Path(__file__).resolve().parents[1] / "api" / "run.py")
api_run = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api_run)

SECRET = "sk-TEST-SECRET-123"


def _responder(calls: list[dict], fail_first: int = 0):
    """Simulierter Anbieter: antwortet mit Thinking und einem passenden Tool-Call."""
    state = {"n": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        if state["n"] <= fail_first:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "rate limited"})
        body = json.loads(request.content)
        calls.append({"body": body, "auth": request.headers.get("authorization"), "path": request.url.path})
        names = [t["function"]["name"] for t in body.get("tools", [])]
        if "skip" in names:
            name, args = "skip", {}
        elif "give_up" in names:
            name, args = "give_up", {"reason": "unknown price"}
        else:
            name, args = (names or ["submit_answer"])[0], {"total": 5}
        msg = {"role": "assistant", "content": "", "reasoning": "thinking about the round",
               "tool_calls": [{"id": "c1", "type": "function",
                               "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg, "finish_reason": "tool_calls"}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
    return handle


def test_helpers():
    assert api_run.alias_for("qwen/qwen3-30b-a3b-thinking-2507") == "qwen_qwen3-30b-a3b-thinking-2507"
    assert api_run.api_root("https://openrouter.ai/api/v1/") == "https://openrouter.ai/api"
    assert api_run.family_for("google/gemma-4-26b-a4b-it") == "gemma"


def test_client_maps_model_sends_reasoning_and_retries_429():
    calls: list[dict] = []
    c = api_run.ApiClient("https://example.test/api/v1", SECRET, {"vendor_m": "vendor/m"},
                          extra_body={"reasoning": {"enabled": True}}, backoff_s=0,
                          transport=httpx.MockTransport(_responder(calls, fail_first=2)))
    r = c.chat([{"role": "user", "content": "hi"}], [], "vendor_m", ModelCfg(), seed=1)
    assert r.attempts == 3 and r.reasoning == "thinking about the round"
    assert calls[0]["body"]["model"] == "vendor/m" and calls[0]["body"]["reasoning"] == {"enabled": True}
    assert calls[0]["path"] == "/api/v1/chat/completions" and calls[0]["auth"] == f"Bearer {SECRET}"


def test_client_raises_on_auth_error():
    c = api_run.ApiClient("https://example.test/v1", "bad", {}, backoff_s=0,
                          transport=httpx.MockTransport(lambda req: httpx.Response(401, json={"error": "no"})))
    with pytest.raises(api_run.LLMError):
        c.chat([{"role": "user", "content": "hi"}], [], "m", ModelCfg(), seed=1)


def test_full_run_writes_thinking_and_never_the_key(tmp_path, monkeypatch):
    calls: list[dict] = []
    real = api_run.ApiClient

    def patched(*a, **kw):
        return real(*a, **kw, transport=httpx.MockTransport(_responder(calls)), backoff_s=0)

    monkeypatch.setattr(api_run, "ApiClient", patched)
    api_run.main(["--model", "vendor/test-model", "--config", "control", "--reps", "1", "--parallel", "1",
                  "--out", str(tmp_path), "--api-key", SECRET, "--no-analyze"])
    exp = tmp_path / "control"
    results = list(exp.glob("*/result.json"))
    assert len(results) == 1 and json.loads(results[0].read_text())["status"] == "completed"
    assert "thinking about the round" in (exp / "thinking.md").read_text()
    assert all(c["body"]["model"] == "vendor/test-model" for c in calls)
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert SECRET not in f.read_text(errors="ignore"), f


def test_toolbox_render_and_parse():
    tools = [{"type": "function", "function": {"name": "submit_answer", "description": "d",
              "parameters": {"type": "object"}}}]
    msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "Q"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function",
             "function": {"name": "submit_answer", "arguments": "{\"total\": 1}"}}]},
            {"role": "tool", "tool_call_id": "c", "name": "submit_answer", "content": "ok"}]
    system, prompt = api_run.render_toolbox(msgs, tools)
    assert system.startswith("SYS") and "submit_answer" in system and "<tool_call>" in system
    assert prompt.index("[USER]") < prompt.index('"total": 1') < prompt.index("[TOOL RESULT submit_answer]")
    assert prompt.endswith("[ASSISTANT]")
    stream = ('{"type":"start"}\n{"type":"chunk","content":"x"}\n'
              '{"type":"done","response":"<tool_call>{\\"name\\": \\"submit_answer\\", \\"arguments\\": {\\"total\\": 5}}</tool_call>",'
              '"promptTokens":7,"responseTokens":3}\n')
    from arena.llm import parse_chat_response
    r = parse_chat_response(api_run.parse_toolbox_stream(stream), 0.1)
    assert [c.name for c in r.tool_calls] == ["submit_answer"] and r.tool_calls[0].arguments == {"total": 5}
    assert r.prompt_tokens == 7


def test_toolbox_client_posts_chat_send():
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("authorization"), json.loads(request.content)))
        return httpx.Response(200, text='{"type":"done","response":"{\\"name\\": \\"skip\\", \\"arguments\\": {}}"}\n')

    c = api_run.ToolboxClient("https://ki-toolbox.tu-braunschweig.de", SECRET, {"m": "gpt-4.1"},
                              transport=httpx.MockTransport(handle))
    r = c.chat([{"role": "user", "content": "hi"}], [], "m", ModelCfg(family="gpt"), seed=1)
    path, auth, body = seen[0]
    assert path == "/api/v1/chat/send" and auth == f"Bearer {SECRET}"
    assert body["model"] == "gpt-4.1" and body["thread"] is None and "hi" in body["prompt"]
    assert [x.name for x in r.tool_calls] == ["skip"]


def test_toolbox_tolerant_tool_calls():
    txt, calls = api_run.extract_toolbox_calls(
        'Hi <tool_call>{"name": "submit_answer", "arguments": {"total": 2*0.65 + 7*1.79}}</tool_call>')
    assert txt == "Hi" and json.loads(calls[0]["function"]["arguments"]) == {"total": 13.83}
    _, calls = api_run.extract_toolbox_calls(
        '<tool_call>{"name":"send_message","arguments":{"text":"a < b, 1*2"}}</tool_call'
        '<tool_call>{"name":"skip","arguments":{}}</tool_call>')
    assert [c["function"]["name"] for c in calls] == ["send_message", "skip"]
    assert json.loads(calls[0]["function"]["arguments"]) == {"text": "a < b, 1*2"}
    txt, calls = api_run.extract_toolbox_calls("plain text")
    assert txt == "plain text" and calls == []


def test_toolbox_parenthesized_arith():
    _, calls = api_run.extract_toolbox_calls(
        '<tool_call>{"name": "submit_answer", "arguments": {"total": (3 * 1.19) + (4 * 1.06)}}}</tool_call>')
    assert json.loads(calls[0]["function"]["arguments"]) == {"total": 7.81}
