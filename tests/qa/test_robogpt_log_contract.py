"""T-ROBOGPT-QA-FINAL — 마스터 PC 대화 로그 JSONL/MD. 구현을 고치지 않는다.

실경로 ``~/ROKEY_P2_B2/inbox/...`` 에 쓰지 않는다. tmp_path + ``RoboGPTLogger`` 만.
"""

from __future__ import annotations

import json
from pathlib import Path

from robogpt_contract import LOG_RECORD_KEYS, LOGGER_SOURCE

from rokey_p2.storage.robogpt_logger import RoboGPTLogger, RoboGPTTurnLog


def test_logger_writes_jsonl_and_markdown_in_tmp(tmp_path: Path) -> None:
    logger = RoboGPTLogger(tmp_path)
    logger.append(
        RoboGPTTurnLog(
            turn_id="qa-1",
            text="bolt 잡아줘",
            intent_status="accepted",
            action="pick",
            slots=(("object", "bolt"),),
            reasons=("keyword pick with a known object label",),
            tool="pick_and_place",
            tool_ok=True,
            snapshot_file="pick_and_place_deadbeef.jpg",
            ts="2026-09-10T11:21:00+00:00",
        )
    )
    jsonl = tmp_path / "chat_2026-09-10.jsonl"
    markdown = tmp_path / "chat_2026-09-10.md"
    assert jsonl.is_file()
    assert markdown.is_file()
    parsed = json.loads(jsonl.read_text(encoding="utf-8").splitlines()[0])
    assert set(parsed) == LOG_RECORD_KEYS
    assert parsed["text"] == "bolt 잡아줘"
    assert parsed["tool"] == "pick_and_place"
    assert parsed["tool_ok"] is True
    assert parsed["snapshot_file"] == "pick_and_place_deadbeef.jpg"
    text = markdown.read_text(encoding="utf-8")
    assert "bolt 잡아줘" in text
    assert "pick_and_place" in text


def test_logger_appends_a_second_turn(tmp_path: Path) -> None:
    logger = RoboGPTLogger(tmp_path)
    first = RoboGPTTurnLog(
        turn_id="qa-1",
        text="bolt 잡아줘",
        intent_status="accepted",
        action="pick",
        slots=(),
        reasons=(),
        tool="pick_and_place",
        tool_ok=True,
        ts="2026-09-10T11:21:00+00:00",
    )
    second = RoboGPTTurnLog(
        turn_id="qa-2",
        text="로봇 정지해",
        intent_status="accepted",
        action="stop",
        slots=(),
        reasons=(),
        tool="stop",
        tool_ok=True,
        snapshot_file="",
        ts="2026-09-10T11:22:00+00:00",
    )
    logger.append(first)
    logger.append(second)
    lines = (tmp_path / "chat_2026-09-10.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    parsed = json.loads(lines[1])
    assert parsed["text"] == "로봇 정지해"
    assert parsed["tool"] == "stop"
    assert parsed["action"] == "stop"


def test_logger_source_is_env_backed_not_a_new_http_route() -> None:
    text = LOGGER_SOURCE.read_text(encoding="utf-8")
    assert "ROKEY_ROBOGPT_LOG_DIR" in text
    assert "chat_" in text and ".jsonl" in text and ".md" in text
    assert "/api/chat/agent" not in text
    assert "class RoboGPTLogger" in text
