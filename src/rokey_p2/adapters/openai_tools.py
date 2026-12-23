"""OpenAI tool *drafts* for dialog intent. Never executes a robot command.

Tool names are the design's six. Mapping is onto ``IntentDraft.action`` only.
``jog`` and ``scan`` are proposed so policy can refuse them; they are not on
the ``main_ros`` allowlist. ``detection_id`` is not a tool argument — ids expire
and the LLM must not invent them.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rokey_p2.adapters.keyword_intent import OBJECT_SLOT, canonical_object_label
from rokey_p2.adapters.openai_chat import (
    DEFAULT_MODEL,
    DEFAULT_URL,
    OpenAIChatError,
    first_message,
    post_chat_completions,
)
from rokey_p2.domain.robot import RobotSnapshot
from rokey_p2.domain.voice import IntentDraft, IntentSlot, VoiceTraceContext, VoiceTranscript
from rokey_p2.schemas.robot import DetectionArrayResponse

SYSTEM_PROMPT = (
    "당신은 두산 협동로봇 M0609를 제어하는 대화형 어시스턴트 RoboGPT입니다. "
    "사용자의 자연어 의도를 분석하여 등록된 툴을 정확히 하나 호출하십시오. "
    "툴 호출은 초안입니다. 정책이 거절하면 팔은 움직이지 않습니다. "
    "detection_id is not a tool argument. 좌표와 새 툴을 발명하지 마십시오. "
    "조그·임의 모션·미등록 요청은 툴을 호출하지 마십시오. "
    "인사에는 툴을 호출하지 마십시오."
)

ObservedRobot = Callable[[], RobotSnapshot | None]

TOOL_TO_ACTION = {
    "pick_and_place": "pick",
    "scan_3d_workspace": "scan",
    "move_home": "home",
    "jog_robot": "jog",
    "stop_robot": "stop",
    "get_robot_status": "status",
}

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "pick_and_place",
            "description": "Pick a known MANIFEST class. No coordinates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "object_name": {
                        "type": "string",
                        "description": "Object name as spoken, e.g. bolt or 망치",
                    }
                },
                "required": ["object_name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scan_3d_workspace",
            "description": (
                "Propose a 3D workspace scan. Policy may refuse it; "
                "dialog admits it only when scan is allowlisted."
            ),
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_home",
            "description": "Move the arm to the home pose via the existing robot command.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "jog_robot",
            "description": "Jog. Will be refused by policy unless separately allowlisted.",
            "parameters": {
                "type": "object",
                "properties": {
                    "axis": {"type": "string"},
                    "distance": {"type": "number"},
                },
                "required": ["axis", "distance"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_robot",
            "description": "Stop the arm (MoveStop). Not the physical E-Stop button.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_robot_status",
            "description": "Read current robot and detection observation. No motion.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
]

ObservedDetections = Callable[[], DetectionArrayResponse | None]


def format_observed_cell(
    *,
    robot: RobotSnapshot | None,
    detections: DetectionArrayResponse | None,
) -> str:
    """Live cell snapshot for the tool-draft system prompt. Not a command."""

    lines = ["[현재 로봇 및 비전 상태]"]
    if robot is None:
        lines.append("- 로봇: unobserved")
    else:
        lines.append(f"- 연결: {robot.link.value}")
        lines.append(f"- 동작: {robot.motion.value}")
        lines.append(f"- robot_state: {robot.robot_state}")
        if robot.tcp_mm_deg is not None:
            lines.append(f"- TCP mm/deg: {robot.tcp_mm_deg}")
        if robot.joints_deg is not None:
            lines.append(f"- joints_deg: {robot.joints_deg}")
    if detections is None:
        lines.append("Observed detections: unobserved (null).")
    else:
        labels = ", ".join(f"{item.label}({item.detection_id})" for item in detections.detections)
        lines.append(f"Observed detections ({len(detections.detections)}): {labels or 'none'}.")
    return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class OpenAIToolIntentExtractor:
    api_key: str
    model: str = DEFAULT_MODEL
    url: str = DEFAULT_URL
    timeout_seconds: float = 20.0
    detections_getter: ObservedDetections | None = None
    robot_getter: ObservedRobot | None = None

    @classmethod
    def from_env(
        cls,
        *,
        detections_getter: ObservedDetections | None = None,
        robot_getter: ObservedRobot | None = None,
    ) -> OpenAIToolIntentExtractor | None:
        key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if key == "":
            return None
        model = (os.getenv("OPENAI_CHAT_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        return cls(
            api_key=key,
            model=model,
            detections_getter=detections_getter,
            robot_getter=robot_getter,
        )

    async def extract(
        self, transcript: VoiceTranscript, *, trace: VoiceTraceContext
    ) -> IntentDraft:
        del trace
        return await asyncio.to_thread(self._extract_sync, transcript)

    def _extract_sync(self, transcript: VoiceTranscript) -> IntentDraft:
        robot = self.robot_getter() if self.robot_getter is not None else None
        observed = self.detections_getter() if self.detections_getter is not None else None
        system = SYSTEM_PROMPT + "\n" + format_observed_cell(robot=robot, detections=observed)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": transcript.text},
            ],
            "tools": TOOLS,
            "tool_choice": "auto",
            "temperature": 0.0,
        }
        try:
            body = post_chat_completions(
                url=self.url,
                api_key=self.api_key,
                payload=payload,
                timeout_seconds=self.timeout_seconds,
            )
        except OpenAIChatError:
            return _unknown(transcript, "openai tool call failed")
        return draft_from_tool_body(body, transcript)


def draft_from_tool_body(body: object, transcript: VoiceTranscript) -> IntentDraft:
    """Map one Chat Completions body onto an IntentDraft. Used by tests."""

    message = first_message(body)
    if message is None:
        return _unknown(transcript, "openai tool body had no message")
    tool_calls = message.get("tool_calls")
    if not isinstance(tool_calls, list) or not tool_calls:
        return _unknown(transcript, "openai returned no tool call")
    first = tool_calls[0]
    if not isinstance(first, dict):
        return _unknown(transcript, "openai tool call is not an object")
    function = first.get("function")
    if not isinstance(function, dict):
        return _unknown(transcript, "openai tool call has no function")
    name = function.get("name")
    if not isinstance(name, str) or name not in TOOL_TO_ACTION:
        return _unknown(transcript, "openai named a tool that is not registered")
    action = TOOL_TO_ACTION[name]
    arguments = _parse_arguments(function.get("arguments"))
    reasons = ["openai tool draft", name]
    if len(tool_calls) > 1:
        reasons.append("ignored extra tool calls")
    slots: tuple[IntentSlot, ...] = ()
    confidence = 0.9
    if action == "pick":
        spoken = ""
        if isinstance(arguments.get("object_name"), str):
            spoken = arguments["object_name"].strip()
        label = canonical_object_label(spoken) if spoken else None
        if label is None:
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="pick",
                slots=(),
                confidence=0.4,
                reasons=tuple([*reasons, "pick without a known object label"]),
            )
        slots = (IntentSlot(name=OBJECT_SLOT, value=label),)
        confidence = 0.99
    elif action == "jog":
        axis = arguments.get("axis")
        distance = arguments.get("distance")
        jog_slots: list[IntentSlot] = []
        if isinstance(axis, str) and axis.strip():
            jog_slots.append(IntentSlot(name="axis", value=axis.strip()[:64]))
        if isinstance(distance, int | float):
            jog_slots.append(IntentSlot(name="distance", value=str(distance)[:64]))
        slots = tuple(jog_slots)
    return IntentDraft(
        transcript_id=transcript.transcript_id,
        action=action,
        slots=slots,
        confidence=confidence,
        reasons=tuple(reasons),
    )


def _parse_arguments(raw: object) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or raw.strip() == "":
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return parsed


def _unknown(transcript: VoiceTranscript, reason: str) -> IntentDraft:
    return IntentDraft(
        transcript_id=transcript.transcript_id,
        action="unknown",
        slots=(),
        confidence=0.0,
        reasons=(reason,),
    )
