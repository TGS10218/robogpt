"""Deterministic operator-text intent. Not an LLM. Not OpenAI.

Maps a short Korean/English phrase onto an allowlisted action. Unknown text
becomes action ``unknown`` so ``VoiceIntentPolicy`` keeps it on review.
Pick labels are the MANIFEST set; aliases do not add classes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rokey_p2.domain.voice import IntentDraft, IntentSlot, VoiceTraceContext, VoiceTranscript

OBJECT_SLOT = "object"

# Longest alias first so ``screwdriver`` wins over ``driver``.
_LABEL_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("screwdriver", ("screwdriver", "드라이버", "driver")),
    ("monkeyspanner", ("monkeyspanner", "몽키스패너", "몽키")),
    ("pliers", ("pliers", "플라이어", "펜치")),
    ("hammer", ("hammer", "망치")),
    ("wrench", ("wrench", "렌치")),
    ("bolt", ("bolt", "볼트")),
    ("nail", ("nail", "못")),
)

_PICK_HINTS = (
    "잡아줘",
    "집어줘",
    "치워줘",
    "옮겨줘",
    "잡아",
    "집어",
    "치워",
    "집기",
    "pick",
    "grasp",
    "grab",
)

_EMERGENCY_STOP_PHRASES = (
    "비상 정지",
    "비상정지",
)

_EMERGENCY_STOP_WORDS = (
    "emergency stop",
    "e-stop",
    "estop",
)

_STOP_PHRASES = (
    "정지해",
    "멈춰",
    "스톱",
    "정지",
)

_STOP_WORDS = ("stop",)

_HOME_PHRASES = (
    "홈으로",
    "홈 위치",
    "제자리",
)

_HOME_WORDS = (
    "move home",
    "go home",
    "home",
)

_STATUS_PHRASES = (
    "로봇 상태",
    "지금 상태",
    "상태 알려",
)

_STATUS_WORDS = ("status",)

_SCAN_PHRASES = (
    "3d 스캔",
    "3d 맵",
    "3d맵",
    "3d스캔",
    "작업공간 스캔",
    "작업공간 맵",
    "스캔해",
    "맵핑해",
    "맵핑",
    "스캔 시작",
)

_SCAN_WORDS = ("scan",)


def _folded(text: str) -> str:
    return text.casefold()


def _has_any(text: str, hints: tuple[str, ...]) -> bool:
    folded = _folded(text)
    return any(_folded(hint) in folded for hint in hints)


def _has_english_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text.casefold()) is not None


def _has_any_word(text: str, words: tuple[str, ...]) -> bool:
    return any(_has_english_word(text, word) for word in words)


def canonical_object_label(text: str) -> str | None:
    """First MANIFEST class whose alias appears in ``text``, or None."""

    folded = _folded(text)
    hits: list[tuple[int, str]] = []
    for label, aliases in _LABEL_ALIASES:
        for alias in aliases:
            at = folded.find(_folded(alias))
            if at >= 0:
                hits.append((at, label))
                break
    if not hits:
        return None
    hits.sort(key=lambda item: item[0])
    return hits[0][1]


def _wants_pick(text: str) -> bool:
    folded = _folded(text)
    return any(_folded(hint) in folded for hint in _PICK_HINTS)


@dataclass(frozen=True, slots=True)
class KeywordIntentExtractor:
    """Keyword/alias extractor used by ``main_ros``. Tests may construct it too."""

    async def extract(
        self, transcript: VoiceTranscript, *, trace: VoiceTraceContext
    ) -> IntentDraft:
        del trace
        text = transcript.text
        if (
            _has_any(text, _EMERGENCY_STOP_PHRASES)
            or _has_any_word(text, _EMERGENCY_STOP_WORDS)
            or _has_any(text, _STOP_PHRASES)
            or _has_any_word(text, _STOP_WORDS)
        ):
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="stop",
                confidence=0.99,
                reasons=("keyword stop",),
            )
        label = canonical_object_label(text)
        if _wants_pick(text) and label is not None:
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="pick",
                slots=(IntentSlot(name=OBJECT_SLOT, value=label),),
                confidence=0.99,
                reasons=("keyword pick with a known object label",),
            )
        if _wants_pick(text):
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="pick",
                slots=(),
                confidence=0.5,
                reasons=("pick verb without a known object label",),
            )
        if _has_any(text, _HOME_PHRASES) or _has_any_word(text, _HOME_WORDS):
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="home",
                confidence=0.99,
                reasons=("keyword home",),
            )
        if _has_any(text, _STATUS_PHRASES) or _has_any_word(text, _STATUS_WORDS):
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="status",
                confidence=0.99,
                reasons=("keyword status",),
            )
        if _has_any(text, _SCAN_PHRASES) or _has_any_word(text, _SCAN_WORDS):
            return IntentDraft(
                transcript_id=transcript.transcript_id,
                action="scan",
                confidence=0.99,
                reasons=("keyword scan",),
            )
        return IntentDraft(
            transcript_id=transcript.transcript_id,
            action="unknown",
            slots=(),
            confidence=0.0,
            reasons=("no allowlisted verb and no known object label",),
        )
