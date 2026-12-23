"""OpenAI tool drafts become IntentDraft. They never execute a robot command."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from rokey_p2.adapters.openai_tools import (
    OpenAIToolIntentExtractor,
    draft_from_tool_body,
    format_observed_cell,
)
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot
from rokey_p2.domain.voice import VoiceTraceContext, VoiceTranscript


def _transcript(text: str = "bolt 집어줘") -> VoiceTranscript:
    return VoiceTranscript(
        transcript_id="tr-1",
        text=text,
        language="ko",
        confidence=1.0,
        source_model="operator_text",
        model_version="none",
    )


def test_pick_tool_maps_alias_to_manifest_label() -> None:
    body = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "type": "function",
                            "function": {
                                "name": "pick_and_place",
                                "arguments": json.dumps({"object_name": "볼트"}),
                            },
                        }
                    ]
                }
            }
        ]
    }
    draft = draft_from_tool_body(body, _transcript())
    assert draft.action == "pick"
    assert draft.slots[0].value == "bolt"
    assert draft.confidence == 0.99


def test_pen_is_pick_without_known_label() -> None:
    body = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "pick_and_place",
                                "arguments": '{"object_name":"파란색 펜"}',
                            }
                        }
                    ]
                }
            }
        ]
    }
    draft = draft_from_tool_body(body, _transcript("파란색 펜 집어줘"))
    assert draft.action == "pick"
    assert draft.slots == ()
    assert draft.confidence < 0.75


def test_unregistered_tool_is_unknown() -> None:
    body = {
        "choices": [
            {
                "message": {
                    "tool_calls": [{"function": {"name": "launch_missile", "arguments": "{}"}}]
                }
            }
        ]
    }
    draft = draft_from_tool_body(body, _transcript("발사"))
    assert draft.action == "unknown"


def test_jog_tool_is_jog_draft_not_executed_here() -> None:
    body = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "jog_robot",
                                "arguments": '{"axis":"x","distance":500}',
                            }
                        }
                    ]
                }
            }
        ]
    }
    draft = draft_from_tool_body(body, _transcript("x 500"))
    assert draft.action == "jog"
    assert ("axis", "x") in {(slot.name, slot.value) for slot in draft.slots}


def test_stop_and_home_and_status_and_scan() -> None:
    for name, action in (
        ("stop_robot", "stop"),
        ("move_home", "home"),
        ("get_robot_status", "status"),
        ("scan_3d_workspace", "scan"),
    ):
        body = {
            "choices": [
                {"message": {"tool_calls": [{"function": {"name": name, "arguments": "{}"}}]}}
            ]
        }
        assert draft_from_tool_body(body, _transcript()).action == action


def test_no_tool_call_is_unknown() -> None:
    body = {"choices": [{"message": {"content": "안녕하세요"}}]}
    draft = draft_from_tool_body(body, _transcript("안녕"))
    assert draft.action == "unknown"


class Route:
    def __init__(self) -> None:
        self.status = 200
        self.body = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "stop_robot",
                                        "arguments": "{}",
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        ).encode()
        self.payloads: list[dict[str, object]] = []


class _Handler(BaseHTTPRequestHandler):
    route: Route

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        self.route.payloads.append(json.loads(raw.decode("utf-8")))
        self.send_response(self.route.status)
        self.send_header("Content-Length", str(len(self.route.body)))
        self.end_headers()
        self.wfile.write(self.route.body)

    def log_message(self, *args: object) -> None:
        return


@pytest.fixture
def daemon():
    route = Route()
    handler = type("Bound", (_Handler,), {"route": route})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield route, f"http://{host}:{port}/v1/chat/completions"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_extractor_posts_tools_and_detection_context(daemon) -> None:
    from rokey_p2.schemas.robot import DetectionArrayResponse

    array = DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": 1, "nanosec": 0},
            },
            "source_model": "yolo11n",
            "model_version": "v",
            "detections": [
                {
                    "detection_id": "1.0:0",
                    "label": "bolt",
                    "confidence": 0.9,
                    "x": 0.1,
                    "y": 0.2,
                    "width": 0.3,
                    "height": 0.4,
                    "has_position": False,
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                }
            ],
        }
    )
    route, url = daemon
    extractor = OpenAIToolIntentExtractor(
        api_key="sk-test",
        url=url,
        timeout_seconds=2.0,
        detections_getter=lambda: array,
        robot_getter=lambda: RobotSnapshot(
            link=RobotLinkStatus.CONNECTED,
            motion=RobotMotionStatus.IDLE,
            robot_state=2,
            tcp_mm_deg=(1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
        ),
    )
    draft = asyncio.run(
        extractor.extract(
            _transcript("정지해"),
            trace=VoiceTraceContext(
                request_id="r",
                stt_model="operator_text",
                stt_model_version="none",
                extractor_model="openai-tools",
                extractor_model_version="1",
                prompt_version="1",
            ),
        )
    )
    assert draft.action == "stop"
    sent = route.payloads[0]
    assert "tools" in sent
    names = [item["function"]["name"] for item in sent["tools"]]
    assert names == [
        "pick_and_place",
        "scan_3d_workspace",
        "move_home",
        "jog_robot",
        "stop_robot",
        "get_robot_status",
    ]
    assert "bolt(1.0:0)" in sent["messages"][0]["content"]
    assert "robot_state: 2" in sent["messages"][0]["content"]
    assert "TCP mm/deg" in sent["messages"][0]["content"]
    assert "RoboGPT" in sent["messages"][0]["content"]
    assert "detection_id is not a tool argument" in sent["messages"][0]["content"]


def test_from_env_without_key_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert OpenAIToolIntentExtractor.from_env() is None


def test_format_observed_cell_uses_snapshot_fields_not_invented_keys() -> None:
    text = format_observed_cell(
        robot=RobotSnapshot(
            link=RobotLinkStatus.CONNECTED,
            motion=RobotMotionStatus.IDLE,
            robot_state=1,
            tcp_mm_deg=(10.0, 20.0, 30.0, 0.0, 0.0, 0.0),
        ),
        detections=None,
    )
    assert "controller_state" not in text
    assert "tcp_pos" not in text
    assert "robot_state: 1" in text
    assert "Observed detections: unobserved (null)." in text
