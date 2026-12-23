import asyncio

import pytest

from rokey_p2.adapters.fake import FakeIntentExtractor, FakeSpeechToText
from rokey_p2.application.voice_pipeline import VoiceCommandPipeline
from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.models import DecisionStatus
from rokey_p2.domain.policy import VoiceIntentPolicy
from rokey_p2.domain.voice import (
    AudioRef,
    IntentDraft,
    IntentSlot,
    VoiceTraceContext,
    VoiceTranscript,
)


def audio() -> AudioRef:
    return AudioRef(
        asset_id="audio-001",
        sha256="b" * 64,
        source_uri="file:///private/audio-001.wav",
    )


def trace() -> VoiceTraceContext:
    return VoiceTraceContext(
        request_id="request-001",
        stt_model="fake-stt",
        stt_model_version="1",
        extractor_model="fake-extractor",
        extractor_model_version="1",
        prompt_version="prompt-001",
    )


def transcript(text: str = "빨간 블록 집어") -> VoiceTranscript:
    return VoiceTranscript(
        transcript_id="tr-001",
        text=text,
        confidence=0.95,
        source_model="fake-stt",
        model_version="1",
    )


def draft(
    *,
    action: str = "pick",
    transcript_id: str = "tr-001",
    confidence: float = 0.9,
) -> IntentDraft:
    return IntentDraft(
        transcript_id=transcript_id,
        action=action,
        slots=(IntentSlot(name="target", value="red_block"),),
        confidence=confidence,
    )


def run_pipeline(
    stt: FakeSpeechToText,
    extractor: FakeIntentExtractor,
    *,
    allowed_actions: frozenset[str] = frozenset({"pick"}),
):
    pipeline = VoiceCommandPipeline(
        stt=stt,
        extractor=extractor,
        policy=VoiceIntentPolicy(allowed_actions=allowed_actions),
    )
    return asyncio.run(pipeline.run(audio(), trace=trace()))


def test_accepts_allowlisted_grounded_intent() -> None:
    result = run_pipeline(
        FakeSpeechToText(transcript=transcript()),
        FakeIntentExtractor(draft=draft()),
    )

    assert result.intent.status is DecisionStatus.ACCEPTED
    assert result.intent.action == "pick"


def test_default_allowlist_is_empty() -> None:
    """VoiceIntentPolicy() must not silently allow pick (or any action)."""

    assert VoiceIntentPolicy().allowed_actions == frozenset()


def test_empty_allowlist_routes_everything_to_review() -> None:
    result = run_pipeline(
        FakeSpeechToText(transcript=transcript()),
        FakeIntentExtractor(draft=draft()),
        allowed_actions=frozenset(),
    )

    assert result.intent.status is DecisionStatus.NEEDS_REVIEW
    assert "action 'pick' is not in the allowlist" in result.intent.reasons


def test_empty_transcript_requires_review() -> None:
    result = run_pipeline(
        FakeSpeechToText(transcript=transcript(text=" ")),
        FakeIntentExtractor(draft=draft(confidence=0.99)),
    )

    assert result.intent.status is DecisionStatus.NEEDS_REVIEW
    assert "transcript is empty" in result.intent.reasons


def test_low_confidence_requires_review() -> None:
    result = run_pipeline(
        FakeSpeechToText(transcript=transcript()),
        FakeIntentExtractor(draft=draft(confidence=0.4)),
    )

    assert result.intent.status is DecisionStatus.NEEDS_REVIEW


def test_unknown_transcript_reference_fails_closed() -> None:
    with pytest.raises(PipelineError) as caught:
        run_pipeline(
            FakeSpeechToText(transcript=transcript()),
            FakeIntentExtractor(draft=draft(transcript_id="tr-else")),
        )

    assert caught.value.code is PipelineErrorCode.INVALID_OUTPUT


def test_stt_failure_is_not_a_normal_intent() -> None:
    with pytest.raises(PipelineError) as caught:
        run_pipeline(
            FakeSpeechToText(transcript=transcript(), error=TimeoutError("mic timeout")),
            FakeIntentExtractor(draft=draft()),
        )

    assert caught.value.code is PipelineErrorCode.STT_UNAVAILABLE
    assert caught.value.stage == "stt"


def test_extractor_failure_is_not_a_normal_intent() -> None:
    with pytest.raises(PipelineError) as caught:
        run_pipeline(
            FakeSpeechToText(transcript=transcript()),
            FakeIntentExtractor(draft=draft(), error=RuntimeError("provider down")),
        )

    assert caught.value.code is PipelineErrorCode.INTENT_UNAVAILABLE
    assert caught.value.stage == "intent"


def test_audio_source_uri_stays_private() -> None:
    item = audio()

    assert "source_uri" not in item.model_dump()
    assert "/private/" not in repr(item)
