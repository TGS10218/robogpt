"""RoboGPT JSONL/Markdown logger and JPEG snapshot store."""

from __future__ import annotations

from pathlib import Path

import pytest

from rokey_p2.storage.robogpt_logger import RoboGPTLogger, RoboGPTTurnLog
from rokey_p2.storage.snapshot_store import SnapshotStore, safe_stem


def test_append_writes_jsonl_and_markdown(tmp_path: Path) -> None:
    logger = RoboGPTLogger(tmp_path)
    logger.append(
        RoboGPTTurnLog(
            turn_id="abc",
            text="bolt 잡아줘",
            intent_status="accepted",
            action="pick",
            slots=(("object", "bolt"),),
            reasons=("keyword pick with a known object label",),
            tool="pick_and_place",
            tool_ok=True,
            snapshot_file="pick.jpg",
            ts="2026-09-10T11:20:00+00:00",
        )
    )
    jsonl = tmp_path / "chat_2026-09-10.jsonl"
    markdown = tmp_path / "chat_2026-09-10.md"
    line = jsonl.read_text(encoding="utf-8").strip()
    assert '"turn_id": "abc"' in line
    assert '"tool": "pick_and_place"' in line
    text = markdown.read_text(encoding="utf-8")
    assert "bolt 잡아줘" in text
    assert "pick_and_place" in text


def test_from_env_blank_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ROKEY_ROBOGPT_LOG_DIR", raising=False)
    assert RoboGPTLogger.from_env() is None
    monkeypatch.delenv("ROKEY_ROBOGPT_SNAPSHOT_DIR", raising=False)
    assert SnapshotStore.from_env() is None


def test_snapshot_rejects_non_jpeg(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    with pytest.raises(ValueError):
        store.save("x", b"not-jpeg")


def test_snapshot_writes_jpeg(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    path = store.save("pick_and_place:deadbeef", b"\xff\xd8\xff\xd9")
    assert path.suffix == ".jpg"
    assert path.read_bytes().startswith(b"\xff\xd8")
    assert safe_stem("pick_and_place:deadbeef") == "pick_and_place_deadbeef"
