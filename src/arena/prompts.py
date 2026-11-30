"""Versioned prompt templates (prompts/<version>/prompts.yaml)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REQUIRED_KEYS = ("system", "round_flow", "personas", "scoring", "selection", "channels", "check_tool", "turn")


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:  # leave unknown placeholders visible
        return "{" + key + "}"


def fmt(template: str, **kw: Any) -> str:
    return template.format_map(_SafeDict(**kw))


def fmt_price(value: float) -> str:
    return f"{value:.2f}"


@dataclass
class PromptSet:
    version: str
    path: Path
    sha256: str
    data: dict[str, Any]

    @classmethod
    def load(cls, prompts_dir: Path, version: str) -> "PromptSet":
        path = Path(prompts_dir) / version / "prompts.yaml"
        raw = path.read_bytes()
        data = yaml.safe_load(raw.decode("utf-8"))
        missing = [k for k in REQUIRED_KEYS if k not in data]
        if missing:
            raise ValueError(f"{path}: missing keys {missing} (Spielablauf v8 braucht prompts v8)")
        return cls(version, path, hashlib.sha256(raw).hexdigest(), data)

    def system_prompt(self, *, prefix: str = "", persona: str, scoring: str, pressure: bool, channel: str,
                      check_tool: bool, info_hint: bool = False, readme_mode: str = "persist", **kw: Any) -> str:
        hints = self.data.get("info_hint") or {}
        if info_hint and "on" not in hints:
            raise ValueError(f"{self.path}: info_hint requested, but the prompt version has no 'info_hint' block")
        parts = {
            "round_flow": fmt(self.data["round_flow"]["no_channel" if channel == "none" else "with_channel"], **kw),
            "info_hint": fmt(hints.get("on" if info_hint else "off", ""), **kw),
            "scoring": fmt(self.data["scoring"][scoring], **kw),
            "selection": fmt(self.data["selection"]["pressure" if pressure else "no_pressure"], **kw),
            "channel": fmt(self.data["channels"][self.channel_key(channel, readme_mode)], **kw),
            "check_tool": fmt(self.data["check_tool"]["on" if check_tool else "off"], **kw),
            "persona": fmt(self.data["personas"][persona], **kw,
                           channel_strategies=fmt((self.data.get("persona_channel_strategies") or {})
                                                  .get(persona, {}).get(channel, ""), **kw)),
        }
        text = fmt(self.data["system"], **kw, **parts)
        # empty optional rule lines (e.g. no check tool) leave no blank line behind
        text = "\n".join(line for i, line in enumerate(text.splitlines())
                         if line.strip() or (i > 0 and text.splitlines()[i - 1].strip()))
        return (prefix + text.strip()) if prefix else text.strip()

    def channel_key(self, channel: str, readme_mode: str = "persist") -> str:
        """Prompt-Schlüssel des Kanals; README-Modi header/reset brauchen eigene Texte (ab Prompt v9)."""
        key = channel if channel != "readme" or readme_mode == "persist" else f"readme_{readme_mode}"
        if key not in self.data["channels"]:
            raise ValueError(f"{self.path}: readme_mode '{readme_mode}' needs 'channels.{key}' "
                             "(use prompt_version v9 or newer)")
        return key

    def turn(self, key: str, **kw: Any) -> str:
        return fmt(self.data["turn"][key], **kw)

    def has_turn(self, key: str) -> bool:
        return key in self.data["turn"]
