"""Append-only RoboGPT turn log on the web-api host.

Not an HTTP contract. Default directory is ``data/robogpt_logs`` (compose volume
``/data`` when ``ROKEY_ROBOGPT_LOG_DIR`` is set). This is not the Git inbox;
master PC overlay may point the env at a human-readable folder.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

MAX_LINE_BYTES = 32_000


@dataclass(frozen=True, slots=True)
class RoboGPTTurnLog:
    turn_id: str
    text: str
    intent_status: str
    action: str
    slots: tuple[tuple[str, str], ...]
    reasons: tuple[str, ...]
    tool: str | None
    tool_ok: bool | None
    snapshot_file: str = ""
    ts: str = ""


class RoboGPTLogger:
    """One JSONL line and one Markdown section per turn. Sync file IO."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> RoboGPTLogger | None:
        raw = (os.getenv("ROKEY_ROBOGPT_LOG_DIR") or "").strip()
        if raw == "":
            return None
        return cls(Path(raw))

    def append(self, entry: RoboGPTTurnLog) -> None:
        stamped = entry.ts.strip() or datetime.now(UTC).isoformat()
        payload = {
            "ts": stamped,
            "turn_id": entry.turn_id,
            "text": entry.text,
            "intent_status": entry.intent_status,
            "action": entry.action,
            "slots": [{"name": name, "value": value} for name, value in entry.slots],
            "reasons": list(entry.reasons),
            "tool": entry.tool,
            "tool_ok": entry.tool_ok,
            "snapshot_file": entry.snapshot_file,
        }
        line = json.dumps(payload, ensure_ascii=False)
        encoded = (line + "\n").encode("utf-8")
        if len(encoded) > MAX_LINE_BYTES:
            raise ValueError("robogpt log line is larger than 32 KB")
        day = stamped[:10]
        if len(day) != 10:
            day = datetime.now(UTC).date().isoformat()
        jsonl = self._directory / f"chat_{day}.jsonl"
        markdown = self._directory / f"chat_{day}.md"
        md = (
            f"### {stamped} `{entry.turn_id}`\n"
            f"- operator: {entry.text}\n"
            f"- action: {entry.action} ({entry.intent_status})\n"
            f"- tool: {entry.tool or 'none'}"
            f" {'ok' if entry.tool_ok else 'no' if entry.tool_ok is False else ''}\n"
            f"- snapshot: {entry.snapshot_file or 'none'}\n\n"
        )
        with self._lock:
            self._directory.mkdir(parents=True, exist_ok=True)
            with jsonl.open("ab") as handle:
                handle.write(encoded)
            with markdown.open("a", encoding="utf-8") as handle:
                handle.write(md)
