"""Provider-independent contracts for the voice command pipeline."""

from typing import Literal

from pydantic import Field

from rokey_p2.domain.models import DecisionStatus, FrozenModel


class AudioRef(FrozenModel):
    """Reference to captured audio without serializing its private location."""

    asset_id: str = Field(min_length=1, max_length=128)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: Literal["audio"] = "audio"
    source_uri: str = Field(min_length=1, repr=False, exclude=True)


class VoiceTranscript(FrozenModel):
    """Raw STT output; empty text is preserved instead of being hidden."""

    transcript_id: str = Field(min_length=1, max_length=128)
    text: str = Field(max_length=2_000)
    language: str = Field(default="ko", min_length=2, max_length=16)
    confidence: float = Field(ge=0.0, le=1.0)
    source_model: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=128)


class IntentSlot(FrozenModel):
    """One extracted argument such as a target object or a location."""

    name: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=256)


class IntentDraft(FrozenModel):
    """Untrusted structured proposal returned by a keyword/LLM extractor."""

    transcript_id: str = Field(min_length=1, max_length=128)
    action: str = Field(min_length=1, max_length=64)
    slots: tuple[IntentSlot, ...] = ()
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: tuple[str, ...] = ()


class VoiceIntent(FrozenModel):
    """Final intent after deterministic policy validation."""

    status: DecisionStatus
    action: str = Field(min_length=1, max_length=64)
    slots: tuple[IntentSlot, ...]
    transcript_id: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: tuple[str, ...]


class VoiceTraceContext(FrozenModel):
    """Version provenance required to reproduce a voice pipeline result."""

    request_id: str = Field(min_length=1, max_length=128)
    stt_model: str = Field(min_length=1, max_length=128)
    stt_model_version: str = Field(min_length=1, max_length=128)
    extractor_model: str = Field(min_length=1, max_length=128)
    extractor_model_version: str = Field(min_length=1, max_length=128)
    prompt_version: str = Field(min_length=1, max_length=128)
    schema_version: str = Field(default="1", min_length=1, max_length=32)


class VoicePipelineResult(FrozenModel):
    """Successful voice pipeline output; failures are raised, never embedded here."""

    asset_id: str
    transcript: VoiceTranscript
    intent: VoiceIntent
    trace: VoiceTraceContext
