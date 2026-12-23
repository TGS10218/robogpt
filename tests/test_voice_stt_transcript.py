"""Contract tests for the STT gates and the VoiceTranscript message.

The gates exist because a Whisper-class provider answers silence with fluent
text and reports no confidence of its own. Every test here is one way that
could reach `/rokey/voice/transcript` as a command nobody spoke.
"""

from __future__ import annotations

import importlib.util
import math
import struct
from pathlib import Path

import pytest

from rokey_p2.domain.voice import VoiceTranscript as DomainTranscript

ROOT = Path(__file__).resolve().parents[1]
TRANSCRIPT_PATH = ROOT / "ros2" / "rokey_p2_voice" / "rokey_p2_voice" / "transcript.py"
MESSAGE = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "VoiceTranscript.msg"

SPEC = importlib.util.spec_from_file_location("rokey_p2_voice.transcript", TRANSCRIPT_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load transcript module from {TRANSCRIPT_PATH}")
TRANSCRIPT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TRANSCRIPT)


def pcm(*samples: int) -> bytes:
    return struct.pack(f"<{len(samples)}h", *samples)


def segment(
    *,
    avg_logprob: float = -0.1,
    no_speech_prob: float = 0.01,
    start: float = 0.0,
    end: float = 1.0,
) -> dict[str, float]:
    return {
        "avg_logprob": avg_logprob,
        "no_speech_prob": no_speech_prob,
        "start": start,
        "end": end,
    }


# -- level gate --------------------------------------------------------------


def test_digital_silence_is_negative_infinity_not_a_floor_value() -> None:
    """-inf compares correctly against any threshold and cannot be mistaken for
    a measurement of a very quiet room."""

    assert TRANSCRIPT.rms_dbfs(pcm(0, 0, 0, 0)) == float("-inf")


def test_full_scale_is_zero_dbfs() -> None:
    assert TRANSCRIPT.rms_dbfs(pcm(-32768, 32767, -32768, 32767)) == pytest.approx(0.0, abs=0.01)


def test_a_truncated_sample_is_an_error_not_a_quiet_reading() -> None:
    with pytest.raises(ValueError, match="16-bit samples"):
        TRANSCRIPT.rms_dbfs(b"\x00")
    with pytest.raises(ValueError, match="empty"):
        TRANSCRIPT.rms_dbfs(b"")


def test_a_silent_recording_is_refused_before_the_request_goes_out() -> None:
    refusal = TRANSCRIPT.level_refusal(level_dbfs=float("-inf"), min_level_dbfs=-45.0)

    assert refusal is not None
    assert "not transcribing silence" in refusal


def test_speech_level_passes_the_gate() -> None:
    assert TRANSCRIPT.level_refusal(level_dbfs=-20.0, min_level_dbfs=-45.0) is None


def test_the_threshold_itself_passes() -> None:
    """A boundary value is speech, not silence: the parameter is a floor."""

    assert TRANSCRIPT.level_refusal(level_dbfs=-45.0, min_level_dbfs=-45.0) is None


# -- speech gate -------------------------------------------------------------


def test_high_no_speech_prob_is_refused_however_fluent_the_text() -> None:
    refusal = TRANSCRIPT.speech_refusal(
        text="시청해주셔서 감사합니다",
        segments=[segment(no_speech_prob=0.94)],
        max_no_speech_prob=0.6,
    )

    assert refusal is not None
    assert "narrated silence" in refusal


def test_a_response_with_no_segments_is_refused() -> None:
    refusal = TRANSCRIPT.speech_refusal(text="망치 줘", segments=[], max_no_speech_prob=0.6)

    assert refusal is not None
    assert "no segments" in refusal


def test_empty_text_is_refused_with_a_reason_rather_than_published_blank() -> None:
    refusal = TRANSCRIPT.speech_refusal(text="  ", segments=[segment()], max_no_speech_prob=0.6)

    assert refusal == "provider returned empty text"


def test_real_speech_passes_both_field_checks() -> None:
    assert (
        TRANSCRIPT.speech_refusal(text="망치 줘", segments=[segment()], max_no_speech_prob=0.6)
        is None
    )


def test_the_loudest_no_speech_segment_decides() -> None:
    """One confident-silence segment is enough. A mean would hide it behind
    the segments that did contain speech."""

    refusal = TRANSCRIPT.speech_refusal(
        text="망치 줘",
        segments=[segment(no_speech_prob=0.01), segment(no_speech_prob=0.9)],
        max_no_speech_prob=0.6,
    )

    assert refusal is not None


# -- derived confidence ------------------------------------------------------


def test_confidence_is_the_exponentiated_mean_logprob() -> None:
    value = TRANSCRIPT.confidence_from_segments([segment(avg_logprob=-0.2)])

    assert value == pytest.approx(math.exp(-0.2))


def test_confidence_weighs_segments_by_duration() -> None:
    value = TRANSCRIPT.confidence_from_segments(
        [
            segment(avg_logprob=-0.1, start=0.0, end=3.0),
            segment(avg_logprob=-0.9, start=3.0, end=4.0),
        ]
    )

    assert value == pytest.approx(math.exp((-0.1 * 3.0 + -0.9 * 1.0) / 4.0))


def test_confidence_stays_inside_the_domain_models_bounds() -> None:
    """`VoiceTranscript.confidence` is `ge=0.0, le=1.0`. A provider reporting a
    positive avg_logprob must not push the value past 1 and fail validation at
    the far end of the pipeline."""

    value = TRANSCRIPT.confidence_from_segments([segment(avg_logprob=0.5)])

    assert value == 1.0
    DomainTranscript(
        transcript_id="stt-1.000000000",
        text="망치 줘",
        confidence=value,
        source_model="fake-stt",
        model_version="1",
    )


def test_no_usable_logprob_returns_none_so_the_caller_must_refuse() -> None:
    assert TRANSCRIPT.confidence_from_segments([]) is None
    assert TRANSCRIPT.confidence_from_segments([{"no_speech_prob": 0.1}]) is None


def test_segments_may_be_objects_or_mappings() -> None:
    """The provider SDK returns model objects in some versions and dicts in
    others; a failed attribute read here would look like "no segments", which
    is a refusal reason — the failure would present as a quiet room."""

    class Segment:
        avg_logprob = -0.2
        no_speech_prob = 0.01
        start = 0.0
        end = 1.0

    assert TRANSCRIPT.confidence_from_segments([Segment()]) == pytest.approx(math.exp(-0.2))
    assert (
        TRANSCRIPT.speech_refusal(text="망치", segments=[Segment()], max_no_speech_prob=0.6) is None
    )


def test_a_boolean_is_not_a_logprob() -> None:
    """`isinstance(True, int)` is True in Python; without the bool guard a
    provider field of `True` would become a confidence of e**1 clipped to 1.0."""

    assert TRANSCRIPT.confidence_from_segments([{"avg_logprob": True}]) is None


# -- the message contract ----------------------------------------------------


def test_message_carries_every_field_of_the_domain_transcript() -> None:
    """Drift here means an adapter can publish something the core layer cannot
    reconstruct, and CI does not compile the .msg files."""

    names: set[str] = set()
    for raw in MESSAGE.read_text(encoding="utf-8").splitlines():
        parts = raw.split("#", 1)[0].split()
        if len(parts) >= 2:
            names.add(parts[1])

    assert set(DomainTranscript.model_fields) <= names
    assert {"header", "lexicon_labels", "lexicon_surfaces"} <= names
