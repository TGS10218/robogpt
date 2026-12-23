"""HTTP start of one operator text dialog turn.

Unwired composition (extractor or policy missing) returns 503
``code=dialog_unwired``. Fake ``main`` stays unwired. ``main_ros`` injects
keyword-then-tools extraction and an allowlist of pick/stop/home/status.

A 200 body is still ``DialogTurnResponse``. Extra keys such as
``tier1_messages`` or ``snapshot_url`` are not on this contract. Spoken 1-tier
text is ``assistant_text``. An *accepted* allowlisted action may be admitted
onto an existing use case (pick-and-place, ``RobotCommand``, or
``scan_3d_map``). ``jog`` is never auto-admitted from this route. That is not a
new HTTP path.

Example (placeholder token only):

    curl -sS -X POST http://127.0.0.1:8000/api/dialog/turns \\
      -H 'X-Operator-Token: OPERATOR_TOKEN' \\
      -H 'Content-Type: application/json' \\
      -d '{"text":"bolt 잡아줘"}'
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from rokey_p2.api.pick_and_place_http import (
    PickAndPlaceBinding,
    start_label_grasp,
    start_operator_grasp,
)
from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding, admit_scan_3d_map
from rokey_p2.application.robot_control import ControlError, RobotControlService
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.models import DecisionStatus
from rokey_p2.domain.policy import VoiceIntentPolicy
from rokey_p2.domain.robot import RobotCommand, RobotCommandKind, RobotSnapshot
from rokey_p2.domain.voice import VoiceIntent, VoiceTraceContext, VoiceTranscript
from rokey_p2.ports.speech import ChatResponder, IntentExtractor
from rokey_p2.schemas.dialog import DialogIntentSlot, DialogTurnResponse
from rokey_p2.schemas.robot import DetectionArrayResponse, DetectionResponse
from rokey_p2.storage.robogpt_logger import RoboGPTLogger, RoboGPTTurnLog
from rokey_p2.storage.snapshot_store import SnapshotStore

LOGGER = logging.getLogger("rokey_p2.api.dialog")

CODE_UNWIRED = "dialog_unwired"
CODE_EMPTY = "empty_text"

# Actions ``main_ros`` may auto-admit. jog/scan stay off this set on purpose.
MAIN_ROS_DIALOG_ACTIONS = frozenset({"pick", "stop", "home", "status"})

_PIPELINE_HTTP = {
    PipelineErrorCode.INTENT_UNAVAILABLE: 503,
}

_UNWIRED_DETECTIONS = object()


@dataclass(slots=True)
class DialogBinding:
    """Filled by ``main_ros`` or a test. Fake ``main`` leaves extractor/policy empty."""

    extractor: IntentExtractor | None = None
    policy: VoiceIntentPolicy | None = None
    pick_and_place: PickAndPlaceBinding | None = None
    scan_3d_map: Scan3dMapBinding | None = None
    runtime: RuntimeStateStore | None = None
    chat: ChatResponder | None = None
    control: RobotControlService | None = None
    detections_getter: Callable[[], DetectionArrayResponse | None] | None = None
    logger: RoboGPTLogger | None = None
    snapshots: SnapshotStore | None = None
    jpeg_getter: Callable[[], bytes | None] | None = None
    refusal: str = "dialog is not wired"


@dataclass(slots=True)
class _Dispatch:
    tool: str | None = None
    tool_ok: bool | None = None
    snapshot_file: str = ""
    spoken: str = ""
    notes: list[str] = field(default_factory=list)


def _pipeline_http(error: PipelineError, *, turn_id: str) -> tuple[int, dict[str, object]]:
    status = _PIPELINE_HTTP.get(error.code, 500)
    LOGGER.info("dialog turn %s failed: %s", turn_id, error.code.value)
    return status, {"ok": False, "code": error.code.value, "message": error.detail}


def _object_label(intent: VoiceIntent) -> str | None:
    for slot in intent.slots:
        if slot.name == "object" and slot.value.strip():
            return slot.value.strip()
    return None


def _detections(binding: DialogBinding) -> object:
    getter = binding.detections_getter
    if getter is None:
        return _UNWIRED_DETECTIONS
    return getter()


def _match_detection(array: DetectionArrayResponse, label: str) -> DetectionResponse | None:
    hits = [item for item in array.detections if item.label.casefold() == label.casefold()]
    if len(hits) != 1:
        return None
    return hits[0]


async def submit_dialog_turn(
    binding: DialogBinding,
    *,
    text: str,
) -> tuple[int, dict[str, object]]:
    """Admit one operator text turn, or explain why not."""

    extractor = binding.extractor
    policy = binding.policy
    if extractor is None or policy is None:
        return 503, {"ok": False, "code": CODE_UNWIRED, "message": binding.refusal}

    if text.strip() == "":
        return 422, {
            "ok": False,
            "code": CODE_EMPTY,
            "message": "text is empty",
        }

    request_id = uuid.uuid4().hex
    transcript = VoiceTranscript(
        transcript_id=uuid.uuid4().hex,
        text=text,
        language="ko",
        confidence=1.0,
        source_model="operator_text",
        model_version="none",
    )
    trace = VoiceTraceContext(
        request_id=request_id,
        stt_model="operator_text",
        stt_model_version="none",
        extractor_model="dialog-intent",
        extractor_model_version="dialog-keyword-tools-1",
        prompt_version="dialog-turn-2",
        schema_version="1",
    )

    try:
        draft = await extractor.extract(transcript, trace=trace)
    except PipelineError as error:
        return _pipeline_http(error, turn_id=request_id)
    except Exception as exc:
        return _pipeline_http(
            PipelineError(
                PipelineErrorCode.INTENT_UNAVAILABLE,
                "intent",
                type(exc).__name__,
            ),
            turn_id=request_id,
        )

    try:
        intent = policy.finalize(draft, transcript)
    except PipelineError as error:
        return _pipeline_http(error, turn_id=request_id)

    reasons = list(intent.reasons)
    dispatch = _Dispatch()
    if intent.status is DecisionStatus.ACCEPTED:
        dispatch = await _apply_accepted(binding, intent=intent, request_id=request_id)
        reasons.extend(dispatch.notes)

    robot = await _robot_snapshot(binding)
    observed = _detections(binding)
    context = _operator_context(
        robot=robot,
        detections=observed,
        intent=intent,
        reasons=reasons,
    )
    fallback = dispatch.spoken or _spoken_fallback(intent, dispatch, robot, observed)
    assistant_text = await _assistant_text(binding.chat, text, context=context, fallback=fallback)
    response = DialogTurnResponse(
        turn_id=request_id,
        transcript_id=transcript.transcript_id,
        text=transcript.text,
        intent_status=intent.status.value,
        action=intent.action,
        slots=[DialogIntentSlot(name=slot.name, value=slot.value) for slot in intent.slots],
        reasons=reasons,
        confidence=intent.confidence,
        review_item_id=None,
        assistant_text=assistant_text,
    )
    _log_turn(
        binding,
        turn_id=request_id,
        text=transcript.text,
        intent=intent,
        reasons=reasons,
        dispatch=dispatch,
    )
    LOGGER.info("dialog turn %s", request_id)
    return 200, response.model_dump()


async def _apply_accepted(
    binding: DialogBinding,
    *,
    intent: VoiceIntent,
    request_id: str,
) -> _Dispatch:
    if intent.action == "pick":
        return await _apply_pick(binding, intent=intent, request_id=request_id)
    if intent.action == "stop":
        return await _apply_robot_command(
            binding,
            request_id=request_id,
            kind=RobotCommandKind.STOP,
            tool="stop",
            spoken="로봇을 정지합니다.",
        )
    if intent.action == "home":
        return await _apply_robot_command(
            binding,
            request_id=request_id,
            kind=RobotCommandKind.HOME,
            tool="home",
            spoken="홈 위치로 이동 작업을 시작하겠습니다.",
        )
    if intent.action == "status":
        return _Dispatch(tool="status", tool_ok=True)
    if intent.action == "scan":
        return await _apply_scan(binding, request_id=request_id)
    if intent.action == "jog":
        return _Dispatch(
            notes=["jog is not auto-admitted from dialog"],
            spoken="조그는 대화에서 자동 실행하지 않습니다.",
        )
    return _Dispatch(notes=["accepted action has no dialog dispatcher"])


async def _apply_pick(
    binding: DialogBinding,
    *,
    intent: VoiceIntent,
    request_id: str,
) -> _Dispatch:
    if binding.pick_and_place is None or binding.runtime is None:
        return _Dispatch(notes=["pick_and_place was not wired"])
    label = _object_label(intent)
    if label is None:
        return _Dispatch(
            notes=["accepted pick has no object label; pick_and_place was not started"],
            spoken="집으려는 물체 이름이 없어 파지를 시작하지 않았습니다.",
        )
    observed = _detections(binding)
    if observed is None:
        return _Dispatch(
            notes=["detections unobserved; pick_and_place was not started"],
            spoken="지금은 검출이 관측되지 않았습니다. 카메라 장면을 확인한 뒤 다시 말씀해 주세요.",
        )
    if isinstance(observed, DetectionArrayResponse) and not observed.detections:
        return _Dispatch(
            notes=["detections empty; pick_and_place was not started"],
            spoken=(
                "검출된 물체가 없습니다. 3D 맵핑이 필요할 수 있습니다. "
                "장면을 확인한 뒤 다시 말씀해 주세요."
            ),
        )
    if isinstance(observed, DetectionArrayResponse) and binding.pick_and_place.registry is not None:
        matched = _match_detection(observed, label)
        if matched is not None:
            status, payload = await start_operator_grasp(
                binding.pick_and_place,
                detection_id=matched.detection_id,
                runtime=binding.runtime,
            )
            return await _finish_pick(
                binding,
                status=status,
                payload=payload,
                request_id=request_id,
                label=label,
            )
    status, payload = await start_label_grasp(
        binding.pick_and_place, label=label, runtime=binding.runtime
    )
    return await _finish_pick(
        binding,
        status=status,
        payload=payload,
        request_id=request_id,
        label=label,
    )


async def _finish_pick(
    binding: DialogBinding,
    *,
    status: int,
    payload: dict[str, object],
    request_id: str,
    label: str,
) -> _Dispatch:
    if status != 202:
        return _Dispatch(
            tool="pick_and_place",
            tool_ok=False,
            notes=[str(payload.get("message") or payload.get("code") or status)],
            spoken="파지 작업을 시작하지 못했습니다.",
        )
    task_id = str(payload.get("task_id") or "")
    LOGGER.info("dialog turn %s admitted %s", request_id, task_id)
    snapshot_file = _capture_snapshot(binding, stem=task_id or request_id)
    notes = ["pick_and_place admitted"]
    if snapshot_file:
        notes.append(f"snapshot saved {snapshot_file}")
    return _Dispatch(
        tool="pick_and_place",
        tool_ok=True,
        snapshot_file=snapshot_file,
        spoken=f"{label} 파지 작업을 시작하겠습니다.",
        notes=notes,
    )


async def _apply_scan(binding: DialogBinding, *, request_id: str) -> _Dispatch:
    if binding.scan_3d_map is None or binding.runtime is None:
        return _Dispatch(
            notes=["scan_3d_map was not wired"],
            spoken="3D 맵핑을 시작하지 못했습니다.",
        )
    status, payload = await admit_scan_3d_map(binding.scan_3d_map, runtime=binding.runtime)
    if status != 202:
        return _Dispatch(
            tool="scan_3d_map",
            tool_ok=False,
            notes=[str(payload.get("message") or payload.get("code") or status)],
            spoken="3D 맵핑을 시작하지 못했습니다.",
        )
    task_id = str(payload.get("task_id") or "")
    LOGGER.info("dialog turn %s admitted %s", request_id, task_id)
    return _Dispatch(
        tool="scan_3d_map",
        tool_ok=True,
        spoken="작업공간 3D 맵핑을 시작하겠습니다.",
        notes=["scan_3d_map admitted"],
    )


async def _apply_robot_command(
    binding: DialogBinding,
    *,
    request_id: str,
    kind: RobotCommandKind,
    tool: str,
    spoken: str,
) -> _Dispatch:
    if binding.control is None:
        return _Dispatch(notes=[f"{tool} was not wired"])
    command = RobotCommand(command_id=f"dialog-{request_id}-{tool}", kind=kind)
    try:
        result = await binding.control.execute(command)
    except ControlError as error:
        return _Dispatch(
            tool=tool,
            tool_ok=False,
            notes=[f"{error.code.value}: {error.detail}"],
            spoken="로봇 명령을 거절했습니다.",
        )
    if not result.ok:
        return _Dispatch(
            tool=tool,
            tool_ok=False,
            notes=[result.message],
            spoken="로봇 명령을 거절했습니다.",
        )
    return _Dispatch(tool=tool, tool_ok=True, spoken=spoken, notes=[f"{tool} executed"])


def _capture_snapshot(binding: DialogBinding, *, stem: str) -> str:
    if binding.snapshots is None or binding.jpeg_getter is None:
        return ""
    try:
        jpeg = binding.jpeg_getter()
    except Exception:
        LOGGER.info("snapshot jpeg getter failed")
        return ""
    if not jpeg:
        return ""
    try:
        path = binding.snapshots.save(stem, jpeg)
    except Exception:
        LOGGER.info("snapshot save failed")
        return ""
    return path.name


async def _robot_snapshot(binding: DialogBinding) -> RobotSnapshot | None:
    if binding.control is None:
        return None
    try:
        return await binding.control.snapshot()
    except Exception:
        LOGGER.info("dialog robot snapshot failed")
        return None


def _operator_context(
    *,
    robot: RobotSnapshot | None,
    detections: object,
    intent: VoiceIntent,
    reasons: list[str],
) -> str:
    lines = [
        f"intent action={intent.action} status={intent.status.value}",
        "reasons: " + "; ".join(reasons[:8]),
    ]
    if robot is None:
        lines.append("robot: unavailable")
    else:
        lines.append(
            "robot: "
            f"link={robot.link.value} motion={robot.motion.value} "
            f"state={robot.robot_state} revision={robot.revision}"
        )
        if robot.tcp_mm_deg is not None:
            lines.append(f"tcp_mm_deg={robot.tcp_mm_deg}")
        if robot.joints_deg is not None:
            lines.append(f"joints_deg={robot.joints_deg}")
    if detections is _UNWIRED_DETECTIONS:
        lines.append("detections: getter not wired")
    elif detections is None:
        lines.append("detections: unobserved")
    elif isinstance(detections, DetectionArrayResponse):
        labels = ", ".join(item.label for item in detections.detections) or "none"
        lines.append(f"detections: {len(detections.detections)} ({labels})")
    return "\n".join(lines)


def _spoken_fallback(
    intent: VoiceIntent,
    dispatch: _Dispatch,
    robot: RobotSnapshot | None,
    detections: object,
) -> str:
    if dispatch.spoken:
        return dispatch.spoken
    if intent.action == "status" and intent.status is DecisionStatus.ACCEPTED:
        return _status_spoken(robot, detections)
    if intent.status is DecisionStatus.NEEDS_REVIEW and intent.action in {"jog", "scan"}:
        return "허용된 명령이 아니라서 실행하지 않았습니다."
    return ""


def _status_spoken(robot: RobotSnapshot | None, detections: object) -> str:
    if robot is None:
        robot_line = "로봇 관측값을 아직 모릅니다"
    else:
        robot_line = f"로봇 연결 {robot.link.value}, 동작 {robot.motion.value}"
    if detections is _UNWIRED_DETECTIONS:
        det_line = "검출 게이지가 없습니다"
    elif detections is None:
        det_line = "검출은 아직 관측되지 않았습니다"
    elif isinstance(detections, DetectionArrayResponse):
        det_line = f"검출 {len(detections.detections)}건"
    else:
        det_line = "검출을 모릅니다"
    return f"{robot_line}. {det_line}."


async def _assistant_text(
    chat: ChatResponder | None,
    text: str,
    *,
    context: str,
    fallback: str,
) -> str:
    if chat is None:
        return fallback
    try:
        reply = await chat.reply(text, context=context)
    except Exception:
        LOGGER.info("chat reply failed")
        return fallback or "OpenAI 응답을 받지 못했습니다."
    stripped = reply.strip()[:8000]
    return stripped or fallback


def _log_turn(
    binding: DialogBinding,
    *,
    turn_id: str,
    text: str,
    intent: VoiceIntent,
    reasons: list[str],
    dispatch: _Dispatch,
) -> None:
    if binding.logger is None:
        return
    try:
        binding.logger.append(
            RoboGPTTurnLog(
                turn_id=turn_id,
                text=text,
                intent_status=intent.status.value,
                action=intent.action,
                slots=tuple((slot.name, slot.value) for slot in intent.slots),
                reasons=tuple(reasons),
                tool=dispatch.tool,
                tool_ok=dispatch.tool_ok,
                snapshot_file=dispatch.snapshot_file,
            )
        )
    except Exception:
        LOGGER.info("robogpt log failed")
