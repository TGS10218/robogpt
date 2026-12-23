"""T-ROBOGPT-QA-FINAL 계약 상수. 제품 코드가 아니다.

현행 구현(#741·#744)은 새 HTTP 경로를 만들지 않는다.
대화는 ``POST /api/dialog/turns``, 음성 1티어는 ``assistant_text``,
스냅샷은 브라우저 오버레이 박스·디스크 JPEG 이다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from harness import ROOT

DIALOG_PATH = "/api/dialog/turns"
FORBIDDEN_HTTP_PATHS = ("/api/chat/agent", "/api/agent/chat", "/api/dialog/agent")
SNAPSHOT_HTTP_PREFIX = "/api/snapshots/"
WAKE_WORD_RE = re.compile(r"(어이\s*로보|로보야|헤이\s*로보)[,\s]*(.*)", re.IGNORECASE)
DIALOG_RESPONSE_KEYS = frozenset(
    {
        "turn_id",
        "transcript_id",
        "text",
        "intent_status",
        "action",
        "slots",
        "reasons",
        "confidence",
        "review_item_id",
        "assistant_text",
    }
)
INVENTED_DTO_KEYS = frozenset(
    {"tier1_messages", "spoken_notification", "snapshot_url", "snapshot_meta", "target_uv"}
)
LOG_RECORD_KEYS = frozenset(
    {
        "ts",
        "turn_id",
        "text",
        "intent_status",
        "action",
        "slots",
        "reasons",
        "tool",
        "tool_ok",
        "snapshot_file",
    }
)
JPEG_MAGIC = b"\xff\xd8"
BOLT_DETECTION_ID = "17.000000005:0"

WAKE_WORD_FRONTEND = ROOT / "web" / "frontend" / "lib" / "wakeWord.ts"
STT_HOOK = ROOT / "web" / "frontend" / "hooks" / "useSpeechToText.ts"
TTS_HOOK = ROOT / "web" / "frontend" / "hooks" / "useTextToSpeech.ts"
CHAT_VIEW_FRONTEND = ROOT / "web" / "frontend" / "components" / "RoboGPT" / "ChatView.tsx"
SNAPSHOT_CARD_FRONTEND = ROOT / "web" / "frontend" / "components" / "RoboGPT" / "SnapshotCard.tsx"
WORKSPACE_FRONTEND = ROOT / "web" / "frontend" / "components" / "RoboGptWorkspace.tsx"
DIALOG_NOTICE = ROOT / "web" / "frontend" / "lib" / "dialogNotice.ts"
STREAM_FRAME = ROOT / "web" / "frontend" / "lib" / "streamFrame.ts"
CONTROL_CSS = ROOT / "web" / "frontend" / "styles" / "control.css"
SHARED_TYPES = ROOT / "shared" / "types.ts"
SHARED_OPENAPI = ROOT / "shared" / "openapi.yaml"
OPENAI_TOOLS = ROOT / "src" / "rokey_p2" / "adapters" / "openai_tools.py"
LOGGER_SOURCE = ROOT / "src" / "rokey_p2" / "storage" / "robogpt_logger.py"
SNAPSHOT_STORE = ROOT / "src" / "rokey_p2" / "storage" / "snapshot_store.py"


def parse_wake_command(utterance: str) -> str | None:
    matched = WAKE_WORD_RE.search(utterance)
    if matched is None:
        return None
    return matched.group(2).strip()


def tool_body(name: str, arguments: dict[str, Any] | str) -> dict[str, Any]:
    payload = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {"type": "function", "function": {"name": name, "arguments": payload}}
                    ]
                }
            }
        ]
    }


def frontend_product_files() -> tuple[Path, ...]:
    return (
        WAKE_WORD_FRONTEND,
        STT_HOOK,
        TTS_HOOK,
        CHAT_VIEW_FRONTEND,
        SNAPSHOT_CARD_FRONTEND,
        WORKSPACE_FRONTEND,
        DIALOG_NOTICE,
        STREAM_FRAME,
        CONTROL_CSS,
    )
