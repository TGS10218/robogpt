"""Provider-independent data contracts for the Vision/LLM pipeline."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FrozenModel(BaseModel):
    """Immutable value object shared across pipeline stages."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class AssetRef(FrozenModel):
    """Reference to runtime media without serializing its private location."""

    asset_id: str = Field(min_length=1, max_length=128)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: Literal["image", "video"]
    source_uri: str = Field(min_length=1, repr=False, exclude=True)


class BoundingBox(FrozenModel):
    """Normalized top-left bounding box."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)


class Evidence(FrozenModel):
    """One structured observation produced by a Vision provider."""

    evidence_id: str = Field(min_length=1, max_length=128)
    kind: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=2_000)
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: BoundingBox | None = None
    source_model: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=128)


class DecisionStatus(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"


class DecisionDraft(FrozenModel):
    """Untrusted structured proposal returned by an LLM provider."""

    summary: str = Field(min_length=1, max_length=2_000)
    evidence_ids: tuple[str, ...] = ()
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: tuple[str, ...] = ()


class Decision(FrozenModel):
    """Final result after deterministic policy validation."""

    status: DecisionStatus
    summary: str = Field(min_length=1, max_length=2_000)
    evidence_ids: tuple[str, ...]
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: tuple[str, ...]


class TraceContext(FrozenModel):
    """Version provenance required to reproduce and compare a result."""

    request_id: str = Field(min_length=1, max_length=128)
    dataset_version: str = Field(min_length=1, max_length=128)
    preprocessing_version: str = Field(min_length=1, max_length=128)
    vision_model: str = Field(min_length=1, max_length=128)
    vision_model_version: str = Field(min_length=1, max_length=128)
    llm_model: str = Field(min_length=1, max_length=128)
    llm_model_version: str = Field(min_length=1, max_length=128)
    prompt_version: str = Field(min_length=1, max_length=128)
    schema_version: str = Field(default="1", min_length=1, max_length=32)


class PipelineResult(FrozenModel):
    """Successful pipeline output; failures are raised, never embedded here."""

    asset_id: str
    evidence: tuple[Evidence, ...]
    decision: Decision
    trace: TraceContext
