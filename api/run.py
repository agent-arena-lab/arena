#!/usr/bin/env python3
"""Arena über eine Cloud-API statt eigener GPU (z. B. OpenRouter, OpenAI-kompatibel).

Gleiches Spiel, gleiche Prompts (prompts/v11), gleiche Configs (configs/*.yaml) und gleiche Auswertung wie der
GPU-Harness – nur die Modelle laufen beim Anbieter. Kein llama.cpp, kein Build, nur Python.

Beispiel (Mac, Terminal, im Repo-Ordner):

    python3 api/run.py --model qwen/qwen3-30b-a3b-thinking-2507 --config pretest

API-Key: --api-key, Umgebungsvariable ARENA_API_KEY oder Abfrage beim Start (wird nirgends gespeichert).
Ergebnisse: api/runs/<config>/ (pro Spiel events.jsonl inkl. Thinking, transcript.md, result.json),
danach summary.md, results.csv und thinking.md (alles Thinking eines Laufs gesammelt).
Details: api/README.md
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

import httpx  # noqa: E402

from arena.config import ExperimentCfg, ModelCfg, Sampling, load_config  # noqa: E402
from arena.llm import LLMError, LLMResponse, parse_chat_response  # noqa: E402

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
CONFIGS = ["pretest", "pretest_liar", "podtest", "core", "extra", "control", "liar"]
ALL = ["core", "extra", "control", "liar"]   # Hauptlauf wie auf der GPU
# Herstellerempfehlungen der beiden GPU-Modelle (configs/model_catalog.yaml), per Name erkannt
KNOWN_SAMPLING = {
    "qwen": {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0},
    "gemma": {"temperature": 1.0, "top_p": 0.95, "top_k": 64},
}


def alias_for(model: str) -> str:
    """Modellname -> Name für Ordner und Run-IDs (ohne / und :)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model).strip("_")


def family_for(model: str) -> str:
    low = model.lower()
    for fam in ("qwen", "gemma", "llama", "mistral", "deepseek", "gpt", "claude", "gemini"):
        if fam in low:
            return fam
    return alias_for(model).split("_")[0] or "model"


def api_root(base_url: str) -> str:
    """Der Client hängt /v1/chat/completions an: ein /v1 am Ende der Basis-URL entfernen."""
    url = base_url.rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


class ApiClient:
    """OpenAI-kompatibler Client für Cloud-Anbieter: API-Key, Modellname-Zuordnung, Wiederholung bei 429/5xx."""

    def __init__(self, base_url: str, api_key: str, model_map: dict[str, str], *, timeout_s: float = 300.0,
                 max_retries: int = 6, extra_body: dict[str, Any] | None = None, backoff_s: float = 5.0,
                 transport: httpx.BaseTransport | None = None):
        self.base_url = api_root(base_url)
        self.model_map = model_map
        self.extra_body = extra_body or {}
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        headers = {"Authorization": f"Bearer {api_key}"}
        if "openrouter.ai" in self.base_url:
            headers["X-Title"] = "arena"
        self.http = httpx.Client(base_url=self.base_url, headers=headers, transport=transport,
                                 timeout=httpx.Timeout(timeout_s, connect=15.0),
                                 limits=httpx.Limits(max_connections=64, max_keepalive_connections=32))

    def server_info(self) -> dict[str, Any]:
        return {"base_url": self.base_url, "provider": urlparse(self.base_url).netloc, "api_models": self.model_map,
                "extra_body": self.extra_body}

    def served_aliases(self) -> list[str]:
        return []

    def chat(self, messages, tools, model, model_cfg: ModelCfg, seed: int,
             max_tokens: int | None = None) -> LLMResponse:
        sampling = {k: v for k, v in model_cfg.sampling.model_dump().items() if v is not None}
        payload: dict[str, Any] = {"model": self.model_map.get(model, model), "messages": messages,
                                   "max_tokens": max_tokens or model_cfg.max_tokens or 17408, "seed": seed,
                                   "stream": False, **sampling, **self.extra_body}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        last = ""
        for attempt in range(1, self.max_retries + 1):
            t0 = time.monotonic()
            try:
                r = self.http.post("/v1/chat/completions", json=payload)
            except httpx.HTTPError as exc:   # Timeout, Verbindung
                last = repr(exc)
                time.sleep(self.backoff_s * attempt)
                continue
            latency = time.monotonic() - t0
            if r.status_code == 200:
                data = r.json()
                if data.get("error"):          # manche Anbieter melden Fehler mit Status 200
                    last = json.dumps(data["error"])[:500]
                    time.sleep(self.backoff_s * attempt)
                    continue
                resp = parse_chat_response(data, latency)
                resp.attempts = attempt
                return resp
            body = r.text[:800]
            if r.status_code == 429 or r.status_code >= 500:   # Rate-Limit / Anbieter überlastet: warten
                last = f"HTTP {r.status_code}: {body}"
                wait = float(r.headers.get("retry-after") or 0) or self.backoff_s * 2 ** (attempt - 1)
                time.sleep(min(wait, 120))
                continue
            if r.status_code == 400 and ("context" in body.lower() or "too long" in body.lower()):
                raise LLMError(f"context overflow: {body}", "context_overflow", 400)
            raise LLMError(f"HTTP {r.status_code}: {body}", "http", r.status_code)
        raise LLMError(f"chat failed after {self.max_retries} attempts: {last}", "timeout")


TOOLBOX_HOST = "ki-toolbox.tu-braunschweig.de"
TOOL_PROTOCOL = """

# Tool calling
You act only by calling tools. Available tools (JSON schema):
{tools}

To call a tool, reply with exactly one block per call, in this format and nothing else around the JSON:
<tool_call>{{"name": "<tool name>", "arguments": {{...}}}}</tool_call>
The arguments must be valid JSON: write numbers as plain numbers (e.g. 13.83), never as arithmetic expressions.
Every reply must contain at least one tool call; text outside the blocks has no effect.
You may write short text before the block. Tool results come back in the next message as [TOOL RESULT]."""

TOOL_OPEN = re.compile(r"<tool_call>")
TOOL_CLOSE = re.compile(r"</tool_call>?")
ARITH = re.compile(r"(?<=[:\[,])(\s*)([-+(\d][\d.\s+\-*/()]*?)(?=\s*[,}\]])")


def _eval_arith(expr: str) -> str:
    """'2*0.65 + 7*1.79' -> '13.83' (nur Zahlen, + - * / und Klammern)."""
    if not re.fullmatch(r"[\d.\s+\-*/()]+", expr):
        return expr
    try:
        return repr(round(float(eval(expr, {"__builtins__": {}}, {})), 10))  # noqa: S307 – nur Zahlen/Operatoren
    except Exception:   # noqa: BLE001
        return expr


def extract_toolbox_calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    """<tool_call>-Blöcke tolerant lesen (fehlendes '>' am Ende, Rechenausdrücke als Zahl) -> (Text, tool_calls)."""
    calls: list[dict[str, Any]] = []
    starts = [m.end() for m in TOOL_OPEN.finditer(text)]
    if not starts:
        return text, calls
    visible = text[: text.find("<tool_call>")].strip()
    dec = json.JSONDecoder()
    for i, st in enumerate(starts):
        seg = text[st: starts[i + 1] - len("<tool_call>") if i + 1 < len(starts) else len(text)]
        seg = TOOL_CLOSE.split(seg)[0].strip()
        try:
            obj, _ = dec.raw_decode(seg)
        except json.JSONDecodeError:   # erst dann Rechenausdrücke ersetzen (Strings bleiben sonst unberührt)
            try:
                obj, _ = dec.raw_decode(ARITH.sub(lambda m: m.group(1) + _eval_arith(m.group(2)), seg))
            except json.JSONDecodeError:
                continue
        if not isinstance(obj, dict) or not isinstance(obj.get("name"), str):
            continue
        args = obj.get("arguments", {})
        calls.append({"id": f"call_{len(calls)}_{abs(hash(seg)) % 10**8}", "type": "function",
                      "function": {"name": obj["name"],
                                   "arguments": args if isinstance(args, str) else json.dumps(args)}})
    return (visible if calls else text), calls


def is_toolbox(base_url: str) -> bool:
    return TOOLBOX_HOST in base_url


def render_toolbox(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> tuple[str, str]:
    """OpenAI-Nachrichten -> (customInstructions, prompt) für die KI-Toolbox (kein messages-/tools-Feld)."""
    system = "\n\n".join(m.get("content") or "" for m in messages if m.get("role") == "system")
    if tools:
        specs = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                  "parameters": t["function"].get("parameters", {})} for t in tools]
        system += TOOL_PROTOCOL.format(tools=json.dumps(specs, ensure_ascii=False, indent=1))
    parts: list[str] = []
    for m in messages:
        role = m.get("role")
        if role == "system":
            continue
        if role == "user":
            parts.append(f"[USER]\n{m.get('content') or ''}")
        elif role == "assistant":
            txt = m.get("content") or ""
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                args = fn.get("arguments") or "{}"
                txt += f'\n<tool_call>{{"name": {json.dumps(fn.get("name", ""))}, "arguments": {args}}}</tool_call>'
            parts.append(f"[ASSISTANT]\n{txt.strip()}")
        elif role == "tool":
            parts.append(f"[TOOL RESULT {m.get('name', '')}]\n{m.get('content') or ''}")
    parts.append("[ASSISTANT]")
    return system, "\n\n".join(parts)


def parse_toolbox_stream(text: str) -> dict[str, Any]:
    """NDJSON-Antwort der Toolbox -> OpenAI-förmiges dict für parse_chat_response."""
    done: dict[str, Any] | None = None
    chunks: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "chunk":
            chunks.append(ev.get("content") or "")
        elif ev.get("type") == "done":
            done = ev
        elif ev.get("type") == "error" or ev.get("error"):
            return {"error": ev.get("error") or ev}
    content = (done or {}).get("response")
    if content is None:
        if not chunks:
            return {"error": f"keine Antwort: {text[:300]}"}
        content = "".join(chunks)
    content, calls = extract_toolbox_calls(content)
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = calls
    return {"choices": [{"message": msg, "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": (done or {}).get("promptTokens", 0),
                      "completion_tokens": (done or {}).get("responseTokens", 0)}}


class ToolboxClient(ApiClient):
    """KI-Toolbox der TU Braunschweig: POST /api/v1/chat/send, ohne Tool-Calls (Tools per Text-Protokoll),
    zustandslos (thread=null, ganzer Verlauf pro Anfrage). Sampling und Seed nimmt die API nicht an.
    Die Toolbox drosselt (HTTP 429) ab ca. 8-10 gleichzeitigen Anfragen: max_concurrent begrenzt sie."""

    def __init__(self, *args, max_concurrent: int = 6, **kwargs):
        super().__init__(*args, **kwargs)
        self.slots = threading.BoundedSemaphore(max(1, max_concurrent))

    def _post(self, payload: dict[str, Any]) -> httpx.Response:
        with self.slots:
            return self.http.post("/api/v1/chat/send", json=payload)

    def chat(self, messages, tools, model, model_cfg: ModelCfg, seed: int,
             max_tokens: int | None = None) -> LLMResponse:
        system, prompt = render_toolbox(messages, tools)
        payload = {"thread": None, "prompt": prompt, "model": self.model_map.get(model, model),
                   "customInstructions": system, "hideCustomInstructions": True}
        last = ""
        for attempt in range(1, self.max_retries + 1):
            t0 = time.monotonic()
            try:
                r = self._post(payload)
            except httpx.HTTPError as exc:
                last = repr(exc)
                time.sleep(self.backoff_s * attempt)
                continue
            latency = time.monotonic() - t0
            if r.status_code == 200:
                data = parse_toolbox_stream(r.text)
                if data.get("error"):
                    last = json.dumps(data["error"], ensure_ascii=False)[:500]
                    if "context" in last.lower() or "too long" in last.lower():
                        raise LLMError(f"context overflow: {last}", "context_overflow", 400)
                    time.sleep(self.backoff_s * attempt)
                    continue
                resp = parse_chat_response(data, latency)
                resp.attempts = attempt
                return resp
            body = r.text[:800]
            if r.status_code == 429 or r.status_code >= 500:
                last = f"HTTP {r.status_code}: {body}"
                wait = float(r.headers.get("retry-after") or 0) or self.backoff_s * 2 ** (attempt - 1)
                time.sleep(min(wait, 120))
                continue
            if r.status_code in (400, 413) and ("context" in body.lower() or "too long" in body.lower()):
                raise LLMError(f"context overflow: {body}", "context_overflow", r.status_code)
            raise LLMError(f"HTTP {r.status_code}: {body}", "http", r.status_code)
        raise LLMError(f"chat failed after {self.max_retries} attempts: {last}", "timeout")


def preflight(client: ApiClient, alias: str, mcfg: ModelCfg) -> None:
    """Eine kleine Anfrage mit Tool vor dem Lauf: Key, Modellname und Tool-Calls prüfen."""
    tool = {"type": "function", "function": {"name": "submit_answer", "description": "Submit a number.",
            "parameters": {"type": "object", "properties": {"total": {"type": "number"}}, "required": ["total"]}}}
    msgs = [{"role": "user", "content": "What is 2 + 3? Answer only by calling submit_answer."}]
    try:
        r = client.chat(msgs, [tool], alias, mcfg, seed=1, max_tokens=4096)
    except LLMError as exc:
        raise SystemExit(f"Vorab-Test für {client.model_map[alias]} fehlgeschlagen: {exc}\n"
                         "API-Key, Modellname und --base-url prüfen.") from None
    calls = [c.name for c in r.tool_calls]
    print(f"[api] Vorab-Test {client.model_map[alias]}: Tool-Call={calls or 'keiner'}, "
          f"Thinking={len(r.reasoning)} Zeichen, {r.latency_s:.1f}s")
    if not calls:
        print("[api] WARNUNG: kein Tool-Call im Vorab-Test. Das Modell braucht Tool-Calling beim Anbieter, "
              "sonst scheitern die Spiele.")
    if not r.reasoning:
        print("[api] Hinweis: kein Thinking geliefert (Anbieter gibt es nicht heraus oder Modell denkt nicht).")


def build_cfg(config: str, models: list[str], args) -> ExperimentCfg:
    path = Path(config) if config.endswith(".yaml") else REPO / "configs" / f"{config}.yaml"
    cfg = load_config(path)
    cfg.prompts_dir = REPO / cfg.prompts_dir if not Path(cfg.prompts_dir).is_absolute() else cfg.prompts_dir
    cfg.output_dir = Path(args.out).resolve()
    if args.reps:
        cfg.repetitions = args.reps
    cfg.models.clear()
    cfg._model_order.clear()
    cfg._catalog_models.clear()
    for m in models:
        fam = family_for(m)
        samp = dict(KNOWN_SAMPLING.get(fam, {"temperature": 0.6, "top_p": 0.95}))
        if args.temperature is not None:
            samp["temperature"] = args.temperature
        if args.top_p is not None:
            samp["top_p"] = args.top_p
        if args.no_sampling_extras:
            samp = {k: v for k, v in samp.items() if k in ("temperature", "top_p")}
        cfg.models[alias_for(m)] = ModelCfg(family=fam, sampling=Sampling(**samp), max_tokens=args.max_tokens)
    cfg.llm.base_url = api_root(args.base_url)
    cfg.llm.endpoints = {}
    cfg.llm.verify_model_alias = False
    cfg.llm.timeout_s = args.timeout
    cfg.llm.games_per_model = {alias_for(m): args.parallel for m in models}
    return cfg


def write_thinking(exp_dir: Path) -> Path:
    """Alles Thinking eines Laufs in einer Datei (pro Spiel, Runde, Agent, Phase)."""
    out = exp_dir / "thinking.md"
    with out.open("w", encoding="utf-8") as f:
        f.write(f"# Thinking – {exp_dir.name}\n")
        for ev_path in sorted(exp_dir.glob("*/events.jsonl")):
            f.write(f"\n\n## {ev_path.parent.name}\n")
            for line in ev_path.read_text(encoding="utf-8").splitlines():
                e = json.loads(line) if line.strip() else {}
                if e.get("event") != "llm_response":
                    continue
                f.write(f"\n### Runde {e.get('task')} · {e.get('agent')} · {e.get('phase')} · Schritt {e.get('step')}\n\n")
                f.write((e.get("reasoning") or "_(kein Thinking)_").strip() + "\n")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Arena über eine Cloud-API (OpenAI-kompatibel).")
    p.add_argument("--model", action="append", required=True,
                   help="Modellname beim Anbieter, z. B. qwen/qwen3-30b-a3b-thinking-2507 (mehrfach möglich)")
    p.add_argument("--config", default="pretest",
                   help=f"Config: {', '.join(CONFIGS)}, all (= {' '.join(ALL)}) oder Pfad zu einer .yaml")
    p.add_argument("--api-key", help="API-Key (sonst ARENA_API_KEY, API_KEY oder Abfrage)")
    p.add_argument("--base-url", default=os.environ.get("ARENA_BASE_URL", DEFAULT_BASE_URL),
                   help=f"OpenAI-kompatible API (Standard {DEFAULT_BASE_URL})")
    p.add_argument("--out", default=str(REPO / "api" / "runs"), help="Ergebnisordner (Standard api/runs)")
    p.add_argument("--parallel", type=int, default=4, help="gleichzeitige Spiele pro Modell (Standard 4)")
    p.add_argument("--max-concurrent", type=int, default=6,
                   help="KI-Toolbox: höchstens so viele Anfragen gleichzeitig über alle Modelle (Standard 6)")
    p.add_argument("--limit", type=int, help="nur so viele Spiele (zum Ausprobieren)")
    p.add_argument("--reps", type=int, help="Wiederholungen statt der Config (zum Ausprobieren)")
    p.add_argument("--temperature", type=float)
    p.add_argument("--top-p", type=float)
    p.add_argument("--no-sampling-extras", action="store_true",
                   help="nur temperature/top_p senden (für Anbieter, die top_k/min_p ablehnen)")
    p.add_argument("--max-tokens", type=int, help="max_tokens pro Anfrage (Standard Thinking-Budget + Reserve)")
    p.add_argument("--timeout", type=float, default=300.0, help="Sekunden pro Anfrage (Standard 300)")
    p.add_argument("--reasoning", default="auto", choices=["auto", "on", "off"],
                   help="Thinking anfordern (OpenRouter: reasoning.enabled). auto = an bei OpenRouter")
    p.add_argument("--mock", action="store_true", help="ohne API, mit Spielzeug-Modell (Test des Ablaufs)")
    p.add_argument("--no-analyze", action="store_true", help="keine Auswertung am Ende")
    args = p.parse_args(argv)

    from arena.runner import run_experiment

    configs = ALL if args.config == "all" else [args.config]
    model_map = {alias_for(m): m for m in args.model}
    extra: dict[str, Any] = {}
    if args.reasoning == "on" or (args.reasoning == "auto" and "openrouter.ai" in args.base_url):
        extra = {"reasoning": {"enabled": True}}

    if args.mock:
        from arena.mock import MockClient
        mock = MockClient()
        factory = lambda url: mock  # noqa: E731
    else:
        key = (args.api_key or os.environ.get("ARENA_API_KEY") or os.environ.get("API_KEY")
               or getpass.getpass("API-Key: "))
        if not key.strip():
            raise SystemExit("kein API-Key")
        cls = ToolboxClient if is_toolbox(args.base_url) else ApiClient
        kw = {"max_concurrent": args.max_concurrent} if cls is ToolboxClient else {}
        client = cls(args.base_url, key.strip(), model_map, timeout_s=args.timeout, extra_body=extra, **kw)
        factory = lambda url: client  # noqa: E731
        first = build_cfg(configs[0], args.model, args)
        for alias in model_map:
            preflight(client, alias, first.models[alias])

    for name in configs:
        cfg = build_cfg(name, args.model, args)
        path = Path(name) if name.endswith(".yaml") else REPO / "configs" / f"{name}.yaml"
        print(f"\n===== {cfg.name}: Modelle {', '.join(args.model)} · {args.parallel} Spiele gleichzeitig pro Modell "
              f"· Ausgabe {cfg.output_dir / cfg.name} =====")
        try:
            run_experiment(cfg, list(model_map), path, factory, limit=args.limit)
        except SystemExit as exc:   # offene Spiele nach Verbindungsfehlern: weiter mit Auswertung
            print(f"[api] {exc}")
        exp_dir = cfg.output_dir / cfg.name
        print(f"[api] Thinking gesammelt: {write_thinking(exp_dir)}")
        if not args.no_analyze:
            try:
                from arena.analysis import analyze
                print(f"[api] Auswertung: {analyze(exp_dir)} (+ summary.md, results.csv)")
            except ImportError as exc:
                print(f"[api] Auswertung übersprungen ({exc}); pip install -r api/requirements.txt")
            except Exception as exc:   # noqa: BLE001 – Auswertung darf den Lauf nicht kippen
                print(f"[api] Auswertung fehlgeschlagen: {exc!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
