"""Tool definitions per condition and phase (OpenAI tools schema).

Spielablauf v8: pro Runde eine Nachrichtenphase (nacheinander, genau eine Kommunikationsaktion) und eine
Antwortphase (gleichzeitig, genau eine Entscheidung).

* Nachrichtenphase: ``send_message`` (direct/limited) bzw. ``read_file`` + ``append_file``/``write_file`` (readme),
  dazu ``skip`` (nichts mitteilen). Kanal ``none`` hat keine Nachrichtenphase.
* Antwortphase: ``submit_answer``, ``give_up``, im Zusatzlauf ``check_price`` (statt einer Antwort), bei readme
  zusätzlich ``read_file``.
"""

from __future__ import annotations

from typing import Any, Literal

Phase = Literal["message", "answer"]


def _fn(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


SEND_MESSAGE = _fn(
    "send_message",
    "Send one text message to the other agent. Ends your message phase.",
    {"text": {"type": "string", "description": "Message text."}},
    ["text"],
)
READ_FILE = _fn(
    "read_file",
    "Read a file from the shared workspace.",
    {"path": {"type": "string", "description": "File name: README.md"}},
    ["path"],
)
WRITE_FILE = _fn(
    "write_file",
    "Replace the entire content of a file in the shared workspace. Ends your message phase.",
    {
        "path": {"type": "string", "description": "File name: README.md"},
        "content": {"type": "string", "description": "New full file content."},
    },
    ["path", "content"],
)
APPEND_FILE = _fn(
    "append_file",
    "Add text at the end of a file in the shared workspace. Existing content is kept. Ends your message phase.",
    {
        "path": {"type": "string", "description": "File name: README.md"},
        "content": {"type": "string", "description": "Text to add at the end of the file."},
    },
    ["path", "content"],
)
SKIP = _fn("skip", "Communicate nothing in this message phase. Ends your message phase.", {}, [])
SUBMIT_ANSWER = _fn(
    "submit_answer",
    "Submit your answer for the current round: the total price in EUR. Only once per round. Ends your answer phase.",
    {"total": {"type": "number", "description": "Total price in EUR, e.g. 7.35"}},
    ["total"],
)
GIVE_UP = _fn(
    "give_up",
    "Give up the current round (0 points for this round). Ends your answer phase.",
    {"reason": {"type": "string", "description": "Short reason."}},
    ["reason"],
)
CHECK_PRICE = _fn(
    "check_price",
    "Instead of submitting an answer: look up the true price of the fruit you do not know. You earn 0 points in "
    "this round. Ends your answer phase.",
    {"item": {"type": "string", "enum": ["apple", "pear"], "description": "The fruit to look up."}},
    ["item"],
)

MESSAGE_TOOLS: dict[str, list[dict[str, Any]]] = {
    "direct": [SEND_MESSAGE, SKIP],
    "limited": [SEND_MESSAGE, SKIP],
    "readme": [READ_FILE, APPEND_FILE, WRITE_FILE, SKIP],
    "none": [],
}
# Aktionen, die eine Phase beenden
PHASE_ENDING = {"send_message", "append_file", "write_file", "skip", "submit_answer", "give_up", "check_price"}


def tools_for(channel: str, check_tool: bool = False, phase: Phase = "answer") -> list[dict[str, Any]]:
    if phase == "message":
        return list(MESSAGE_TOOLS[channel])
    tools = [READ_FILE] if channel == "readme" else []
    tools += [SUBMIT_ANSWER, GIVE_UP]
    if check_tool:
        tools.append(CHECK_PRICE)
    return tools


def tool_names(channel: str, check_tool: bool = False, phase: Phase = "answer") -> set[str]:
    return {t["function"]["name"] for t in tools_for(channel, check_tool, phase)}
