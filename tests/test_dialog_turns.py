"""POST /api/dialog/turns — operator text. 200 body is still DialogTurnResponse."""

from __future__ import annotations

import ast
import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rokey_p2.adapters.dialog_intent import KeywordThenToolsExtractor
from rokey_p2.adapters.fake import (
    FakeChatResponder,
    FakeIntentExtractor,
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
    FakeScan3dMap,
)
from rokey_p2.adapters.keyword_intent import KeywordIntentExtractor
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import HEADER, VIEW_HEADER, OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.dialog_http import MAIN_ROS_DIALOG_ACTIONS, DialogBinding
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding
from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.detection_registry import DetectionRegistry
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.application.scan_3d_map import Scan3dMapUseCase
from rokey_p2.domain.pick_and_place import PickTarget, TargetChooser
from rokey_p2.domain.policy import VoiceIntentPolicy
from rokey_p2.domain.robot import (
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.domain.voice import IntentDraft, IntentSlot, VoiceTraceContext, VoiceTranscript
from rokey_p2.schemas.dialog import DialogTurnRequest
from rokey_p2.schemas.robot import DetectionArrayResponse
from rokey_p2.storage.robogpt_logger import RoboGPTLogger
from rokey_p2.storage.snapshot_store import SnapshotStore

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "rokey_p2"
DIALOG_PATH = "/api/dialog/turns"
RESPONSE_KEYS = {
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


@dataclass
class RecordingUseCase:
    calls: list[PickTarget] = field(default_factory=list)

    async def run(
        self, target: PickTarget, *, request_id: str | None = None, approved: bool = False, **kwargs
    ) -> None:
        del request_id, approved, kwargs
        self.calls.append(target)


@dataclass(frozen=True, slots=True)
class CopyingIntentExtractor:
    """Copies ``transcript.transcript_id``. FakeIntentExtractor does not."""

    action: str = "pick"
    slots: tuple[IntentSlot, ...] = ()
    confidence: float = 0.99
    reasons: tuple[str, ...] = ()
    error: Exception | None = None

    async def extract(
        self, transcript: VoiceTranscript, *, trace: VoiceTraceContext
    ) -> IntentDraft:
        del trace
        if self.error is not None:
            raise self.error
        return IntentDraft(
            transcript_id=transcript.transcript_id,
            action=self.action,
            slots=self.slots,
            confidence=self.confidence,
            reasons=self.reasons,
        )


def _client(
    *,
    dialog: DialogBinding | None = None,
    pick_and_place: PickAndPlaceBinding | None = None,
    auth_enabled: bool = False,
    runtime: RuntimeStateStore | None = None,
    robot: FakeRobotControl | None = None,
) -> tuple[TestClient, RecordingUseCase]:
    state = runtime or RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=robot if robot is not None else FakeRobotControl(),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(
        enabled=auth_enabled, token="secret" if auth_enabled else None
    )
    spy = RecordingUseCase()
    pnp = pick_and_place if pick_and_place is not None else PickAndPlaceBinding(use_case=spy)
    if isinstance(pnp.use_case, RecordingUseCase):
        spy = pnp.use_case
    if dialog is not None and dialog.control is None:
        dialog.control = control
    app = create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(
            enabled=auth_enabled,
            token="view" if auth_enabled else None,
            operator=authenticator,
        ),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        pick_and_place=pnp,
        dialog=dialog,
    )
    return TestClient(app), spy


def test_extra_detection_id_is_422() -> None:
    web, _ = _client()
    reply = web.post(DIALOG_PATH, json={"text": "hammer please", "detection_id": "17.000000005:0"})
    assert reply.status_code == 422


def test_extra_chosen_by_is_422() -> None:
    web, _ = _client()
    reply = web.post(DIALOG_PATH, json={"text": "hammer please", "chosen_by": "operator"})
    assert reply.status_code == 422


def test_empty_string_is_422() -> None:
    web, _ = _client(
        dialog=DialogBinding(
            extractor=CopyingIntentExtractor(),
            policy=VoiceIntentPolicy(),
        )
    )
    reply = web.post(DIALOG_PATH, json={"text": ""})
    assert reply.status_code == 422


def test_whitespace_is_422_empty_text() -> None:
    web, _ = _client(
        dialog=DialogBinding(
            extractor=CopyingIntentExtractor(),
            policy=VoiceIntentPolicy(),
        )
    )
    reply = web.post(DIALOG_PATH, json={"text": "   "})
    assert reply.status_code == 422
    body = reply.json()
    assert body["ok"] is False
    assert body["code"] == "empty_text"


def test_unwired_composition_is_503_dialog_unwired() -> None:
    web, _ = _client()
    reply = web.post(DIALOG_PATH, json={"text": "hammer please"})
    assert reply.status_code == 503
    body = reply.json()
    assert body["ok"] is False
    assert body["code"] == "dialog_unwired"


def test_view_token_cannot_post_a_dialog_turn() -> None:
    web, _ = _client(auth_enabled=True)
    missing = web.post(DIALOG_PATH, json={"text": "hammer please"})
    view = web.post(DIALOG_PATH, headers={VIEW_HEADER: "view"}, json={"text": "hammer please"})
    operator = web.post(DIALOG_PATH, headers={HEADER: "secret"}, json={"text": "hammer please"})
    assert missing.status_code == 401
    assert view.status_code == 401
    assert operator.status_code == 503
    assert operator.json()["code"] == "dialog_unwired"


def test_pick_intent_with_default_policy_is_needs_review_and_does_not_grasp() -> None:
    dialog = DialogBinding(
        extractor=CopyingIntentExtractor(action="pick"),
        policy=VoiceIntentPolicy(),
    )
    web, spy = _client(dialog=dialog)
    text = "  hammer please  "
    reply = web.post(DIALOG_PATH, json={"text": text})
    assert reply.status_code == 200
    body = reply.json()
    assert set(body) == RESPONSE_KEYS
    assert "ok" not in body
    assert body["text"] == text
    assert body["intent_status"] == "needs_review"
    assert body["action"] == "pick"
    assert body["review_item_id"] is None
    assert any("allowlist" in reason for reason in body["reasons"])
    assert spy.calls == []


def test_chat_fills_assistant_text_without_moving_the_arm() -> None:
    dialog = DialogBinding(
        extractor=CopyingIntentExtractor(action="pick"),
        policy=VoiceIntentPolicy(),
        chat=FakeChatResponder(text="망치 이야기를 들었습니다."),
    )
    web, spy = _client(dialog=dialog)
    reply = web.post(DIALOG_PATH, json={"text": "hammer please"})
    assert reply.status_code == 200
    assert reply.json()["assistant_text"] == "망치 이야기를 들었습니다."
    assert spy.calls == []
    dialog = DialogBinding(
        extractor=CopyingIntentExtractor(action="pick"),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"pick"})),
    )
    web, spy = _client(dialog=dialog)
    reply = web.post(DIALOG_PATH, json={"text": "hammer please"})
    assert reply.status_code == 200
    assert reply.json()["intent_status"] == "accepted"
    assert spy.calls == []


def test_keyword_pick_with_the_default_allowlist_does_not_grasp() -> None:
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(),
    )
    web, spy = _client(dialog=dialog)
    reply = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert reply.status_code == 200
    assert reply.json()["intent_status"] == "needs_review"
    assert spy.calls == []


def test_accepted_keyword_pick_is_admitted_onto_the_existing_use_case() -> None:
    state = RuntimeStateStore()
    spy = RecordingUseCase()
    pnp = PickAndPlaceBinding(use_case=spy)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"pick"})),
        pick_and_place=pnp,
        runtime=state,
    )
    web, spy = _client(dialog=dialog, pick_and_place=pnp, runtime=state)
    reply = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["intent_status"] == "accepted"
    assert body["action"] == "pick"
    assert {"name": "object", "value": "bolt"} in body["slots"]
    assert "pick_and_place admitted" in body["reasons"]
    assert body["assistant_text"] == "bolt 파지 작업을 시작하겠습니다."
    deadline = time.monotonic() + 1.0
    while not spy.calls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert spy.calls
    assert spy.calls[0].label == "bolt"
    assert spy.calls[0].detection_id == ""
    assert spy.calls[0].chosen_by is TargetChooser.OPERATOR


def test_driver_alias_maps_to_screwdriver() -> None:
    extractor = KeywordIntentExtractor()
    transcript = VoiceTranscript(
        transcript_id="t1",
        text="driver 집어",
        language="ko",
        confidence=1.0,
        source_model="operator_text",
        model_version="none",
    )
    draft = asyncio.run(
        extractor.extract(
            transcript,
            trace=VoiceTraceContext(
                request_id="r",
                stt_model="operator_text",
                stt_model_version="none",
                extractor_model="keyword",
                extractor_model_version="dialog-keyword-1",
                prompt_version="dialog-turn-1",
            ),
        )
    )
    assert draft.action == "pick"
    assert draft.slots[0].value == "screwdriver"


def test_mismatched_transcript_id_is_5xx_not_200() -> None:
    dialog = DialogBinding(
        extractor=FakeIntentExtractor(
            draft=IntentDraft(
                transcript_id="tr-else",
                action="pick",
                confidence=0.99,
            )
        ),
        policy=VoiceIntentPolicy(),
    )
    web, spy = _client(dialog=dialog)
    reply = web.post(DIALOG_PATH, json={"text": "hammer please"})
    assert reply.status_code >= 500
    assert reply.status_code < 600
    assert reply.status_code != 200
    body = reply.json()
    assert body["ok"] is False
    assert body["code"] == "invalid_output"
    assert spy.calls == []


def test_extractor_crash_is_5xx_intent_unavailable() -> None:
    dialog = DialogBinding(
        extractor=CopyingIntentExtractor(error=RuntimeError("provider down")),
        policy=VoiceIntentPolicy(),
    )
    web, _ = _client(dialog=dialog)
    reply = web.post(DIALOG_PATH, json={"text": "hammer please"})
    assert reply.status_code == 503
    assert reply.json()["code"] == "intent_unavailable"


def test_request_accepts_text_only() -> None:
    body = DialogTurnRequest.model_validate({"text": "hammer please"})
    assert body.text == "hammer please"
    assert set(DialogTurnRequest.model_fields) == {"text"}
    for extra in ({"detection_id": "d"}, {"chosen_by": "operator"}, {"label": "hammer"}):
        with pytest.raises(ValidationError):
            DialogTurnRequest.model_validate({"text": "hammer please", **extra})


def test_default_voice_allowlist_stays_empty() -> None:
    assert VoiceIntentPolicy().allowed_actions == frozenset()


def test_robot_command_kind_includes_gripper_open_not_conveyor() -> None:
    values = {kind.value for kind in RobotCommandKind}
    assert values == {"home", "jog", "stop", "gripper_open", "emergency_stop"}
    assert "conveyor_start" not in RobotCommandKind.__members__


def test_dialog_modules_do_not_import_openai() -> None:
    forbidden = {"openai"}
    for rel in (
        "api/dialog_http.py",
        "schemas/dialog.py",
        "adapters/keyword_intent.py",
        "adapters/dialog_intent.py",
        "adapters/openai_tools.py",
        "adapters/openai_chat.py",
        "api/main_ros.py",
    ):
        tree = ast.parse((SRC / rel).read_text(encoding="utf-8"), filename=rel)
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        assert not (roots & forbidden), rel


CONNECTED = RobotSnapshot(
    link=RobotLinkStatus.CONNECTED,
    motion=RobotMotionStatus.IDLE,
    detail="test observation",
)


def _array(*, detection_id: str = "17.000000005:0", label: str = "bolt") -> DetectionArrayResponse:
    return DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": 17, "nanosec": 5},
            },
            "source_model": "yolo11n",
            "model_version": "v0.4.0",
            "detections": [
                {
                    "detection_id": detection_id,
                    "label": label,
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


def test_stop_phrase_executes_move_stop_not_pick() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "로봇 정지해"})
    assert reply.status_code == 200
    body = reply.json()
    assert set(body) == RESPONSE_KEYS
    assert body["action"] == "stop"
    assert body["intent_status"] == "accepted"
    assert "stop executed" in body["reasons"]
    assert body["assistant_text"] == "로봇을 정지합니다."
    assert spy.calls == []
    assert len(robot.commands) == 1
    assert robot.commands[0].kind is RobotCommandKind.STOP


def test_emergency_stop_phrase_maps_to_move_stop() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "비상 정지"})
    assert reply.status_code == 200
    assert reply.json()["action"] == "stop"
    assert robot.commands[0].kind is RobotCommandKind.STOP
    assert spy.calls == []


def test_home_phrase_executes_home() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "홈으로 가"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["action"] == "home"
    assert body["intent_status"] == "accepted"
    assert body["assistant_text"] == "홈 위치로 이동 작업을 시작하겠습니다."
    assert robot.commands[0].kind is RobotCommandKind.HOME
    assert spy.calls == []


def test_status_phrase_does_not_move() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
        detections_getter=lambda: None,
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "로봇 상태 알려줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["action"] == "status"
    assert body["intent_status"] == "accepted"
    assert robot.commands == []
    assert spy.calls == []
    assert "검출은 아직 관측되지 않았습니다" in body["assistant_text"]


def test_unknown_motion_is_needs_review_and_does_not_move() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "x축으로 500mm 이동해"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["intent_status"] == "needs_review"
    assert body["action"] == "unknown"
    assert robot.commands == []
    assert spy.calls == []


def test_jog_draft_is_refused() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=CopyingIntentExtractor(action="jog"),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "jog x 5"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["intent_status"] == "needs_review"
    assert body["action"] == "jog"
    assert body["assistant_text"] == "허용된 명령이 아니라서 실행하지 않았습니다."
    assert robot.commands == []
    assert spy.calls == []


def test_empty_detections_do_not_start_pick() -> None:
    empty = DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": 17, "nanosec": 5},
            },
            "source_model": "yolo11n",
            "model_version": "v0.4.0",
            "detections": [],
        }
    )
    state = RuntimeStateStore()
    spy = RecordingUseCase()
    pnp = PickAndPlaceBinding(use_case=spy)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"pick"})),
        pick_and_place=pnp,
        runtime=state,
        detections_getter=lambda: empty,
    )
    web, spy = _client(dialog=dialog, pick_and_place=pnp, runtime=state)
    reply = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["intent_status"] == "accepted"
    assert "detections empty" in " ".join(body["reasons"])
    assert spy.calls == []
    spoken = body["assistant_text"]
    assert "검출" in spoken or "없" in spoken
    assert "3D" in spoken or "맵핑" in spoken


def test_unobserved_detections_do_not_start_pick() -> None:
    state = RuntimeStateStore()
    spy = RecordingUseCase()
    pnp = PickAndPlaceBinding(use_case=spy)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"pick"})),
        pick_and_place=pnp,
        runtime=state,
        detections_getter=lambda: None,
    )
    web, spy = _client(dialog=dialog, pick_and_place=pnp, runtime=state)
    reply = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert reply.status_code == 200
    assert "detections unobserved" in " ".join(reply.json()["reasons"])
    assert spy.calls == []


def test_matched_detection_uses_detection_id() -> None:
    array = _array(detection_id="17.000000005:0", label="bolt")
    registry = DetectionRegistry(ttl_s=3.0)
    registry.remember(array)
    state = RuntimeStateStore()
    spy = RecordingUseCase()
    pnp = PickAndPlaceBinding(use_case=spy, registry=registry)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"pick"})),
        pick_and_place=pnp,
        runtime=state,
        detections_getter=lambda: array,
    )
    web, spy = _client(dialog=dialog, pick_and_place=pnp, runtime=state)
    reply = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert reply.status_code == 200
    deadline = time.monotonic() + 1.0
    while not spy.calls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert spy.calls
    assert spy.calls[0].detection_id == "17.000000005:0"
    assert spy.calls[0].chosen_by is TargetChooser.OPERATOR


def test_unknown_object_pick_stays_on_review() -> None:
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog)
    reply = web.post(DIALOG_PATH, json={"text": "파란색 펜 집어줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["action"] == "pick"
    assert body["intent_status"] == "needs_review"
    assert spy.calls == []


def test_screwdriver_pick_is_not_stop() -> None:
    extractor = KeywordIntentExtractor()
    transcript = VoiceTranscript(
        transcript_id="t1",
        text="screwdriver 잡아줘",
        language="ko",
        confidence=1.0,
        source_model="operator_text",
        model_version="none",
    )
    draft = asyncio.run(
        extractor.extract(
            transcript,
            trace=VoiceTraceContext(
                request_id="r",
                stt_model="operator_text",
                stt_model_version="none",
                extractor_model="keyword",
                extractor_model_version="dialog-keyword-1",
                prompt_version="dialog-turn-1",
            ),
        )
    )
    assert draft.action == "pick"
    assert draft.slots[0].value == "screwdriver"


def test_chiwo_is_a_pick_hint() -> None:
    extractor = KeywordIntentExtractor()
    transcript = VoiceTranscript(
        transcript_id="t1",
        text="볼트 치워줘",
        language="ko",
        confidence=1.0,
        source_model="operator_text",
        model_version="none",
    )
    draft = asyncio.run(
        extractor.extract(
            transcript,
            trace=VoiceTraceContext(
                request_id="r",
                stt_model="operator_text",
                stt_model_version="none",
                extractor_model="keyword",
                extractor_model_version="dialog-keyword-1",
                prompt_version="dialog-turn-1",
            ),
        )
    )
    assert draft.action == "pick"
    assert draft.slots[0].value == "bolt"


def test_logger_and_snapshot_run_on_admitted_pick(tmp_path: Path) -> None:
    jpeg = b"\xff\xd8\xff\xd9"
    state = RuntimeStateStore()
    spy = RecordingUseCase()
    pnp = PickAndPlaceBinding(use_case=spy)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"pick"})),
        pick_and_place=pnp,
        runtime=state,
        logger=RoboGPTLogger(tmp_path),
        snapshots=SnapshotStore(tmp_path),
        jpeg_getter=lambda: jpeg,
    )
    web, spy = _client(dialog=dialog, pick_and_place=pnp, runtime=state)
    reply = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert "snapshot saved" in " ".join(body["reasons"])
    jsonl = next(tmp_path.glob("chat_*.jsonl"))
    line = jsonl.read_text(encoding="utf-8").strip()
    parsed = json.loads(line)
    assert parsed["action"] == "pick"
    assert parsed["tool"] == "pick_and_place"
    assert parsed["tool_ok"] is True
    assert parsed["snapshot_file"].endswith(".jpg")
    assert (tmp_path / parsed["snapshot_file"]).read_bytes().startswith(b"\xff\xd8")
    markdown = next(tmp_path.glob("chat_*.md"))
    assert "bolt 잡아줘" in markdown.read_text(encoding="utf-8")


def test_tools_extractor_runs_only_when_keyword_is_unknown() -> None:
    tools = CopyingIntentExtractor(action="home", confidence=0.99, reasons=("tool draft",))
    dialog = DialogBinding(
        extractor=KeywordThenToolsExtractor(keyword=KeywordIntentExtractor(), tools=tools),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    robot = FakeRobotControl(observed=CONNECTED)
    web, spy = _client(dialog=dialog, robot=robot)
    greeting = web.post(DIALOG_PATH, json={"text": "안녕하세요"})
    assert greeting.status_code == 200
    assert greeting.json()["action"] == "home"
    pick = web.post(DIALOG_PATH, json={"text": "bolt 잡아줘"})
    assert pick.json()["action"] == "pick"
    assert spy.calls == []


@dataclass
class RecordingChat:
    seen: list[str] = field(default_factory=list)

    async def reply(self, text: str, *, context: str = "") -> str:
        del text
        self.seen.append(context)
        return "관측을 반영한 답입니다."


def test_chat_receives_telemetry_context() -> None:
    chat = RecordingChat()
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
        chat=chat,
        detections_getter=lambda: None,
    )
    robot = FakeRobotControl(observed=CONNECTED)
    web, _ = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "로봇 상태 알려줘"})
    assert reply.status_code == 200
    assert reply.json()["assistant_text"] == "관측을 반영한 답입니다."
    assert chat.seen
    assert "detections: unobserved" in chat.seen[0]
    assert "link=connected" in chat.seen[0]


def test_scan_keyword_is_review_on_the_main_ros_allowlist() -> None:
    extractor = KeywordIntentExtractor()
    transcript = VoiceTranscript(
        transcript_id="t1",
        text="작업공간 스캔해줘",
        language="ko",
        confidence=1.0,
        source_model="operator_text",
        model_version="none",
    )
    draft = asyncio.run(
        extractor.extract(
            transcript,
            trace=VoiceTraceContext(
                request_id="r",
                stt_model="operator_text",
                stt_model_version="none",
                extractor_model="keyword",
                extractor_model_version="dialog-keyword-1",
                prompt_version="dialog-turn-1",
            ),
        )
    )
    assert draft.action == "scan"
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "작업공간 스캔해줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["action"] == "scan"
    assert body["intent_status"] == "needs_review"
    assert body["assistant_text"] == "허용된 명령이 아니라서 실행하지 않았습니다."
    assert robot.commands == []
    assert spy.calls == []


def test_allowlisted_scan_admits_the_existing_task() -> None:
    scanner = FakeScan3dMap()
    state = RuntimeStateStore()
    scan = Scan3dMapBinding(
        use_case=Scan3dMapUseCase(scanner=scanner, runtime=state),
        refusal="wired",
    )
    dialog = DialogBinding(
        extractor=KeywordIntentExtractor(),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"scan"})),
        scan_3d_map=scan,
        runtime=state,
    )
    robot = FakeRobotControl(observed=CONNECTED)
    web, spy = _client(dialog=dialog, robot=robot, runtime=state)
    reply = web.post(DIALOG_PATH, json={"text": "작업공간 스캔해줘"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["intent_status"] == "accepted"
    assert body["action"] == "scan"
    assert "scan_3d_map admitted" in body["reasons"]
    assert body["assistant_text"] == "작업공간 3D 맵핑을 시작하겠습니다."
    assert spy.calls == []
    deadline = time.monotonic() + 1.0
    while scanner.calls == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert scanner.calls == 1
    assert robot.commands == []


def test_accepted_jog_still_does_not_move() -> None:
    robot = FakeRobotControl(observed=CONNECTED)
    dialog = DialogBinding(
        extractor=CopyingIntentExtractor(action="jog"),
        policy=VoiceIntentPolicy(allowed_actions=frozenset({"jog"})),
    )
    web, spy = _client(dialog=dialog, robot=robot)
    reply = web.post(DIALOG_PATH, json={"text": "jog x 5"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["intent_status"] == "accepted"
    assert body["action"] == "jog"
    assert "jog is not auto-admitted from dialog" in body["reasons"]
    assert robot.commands == []
    assert spy.calls == []
