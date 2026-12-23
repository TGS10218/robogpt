"""WS grasp observation. Pose stays off this wire."""

from typing import Literal

from pydantic import Field

from rokey_p2.domain.pick_and_place import GraspCandidate
from rokey_p2.schemas.robot import TransportModel


class GraspChosenView(TransportModel):
    detection_id: str = Field(min_length=1, max_length=128)
    label: str = Field(max_length=64)
    strategy: str = Field(max_length=64)
    width_m: float = Field(ge=0.0)
    quality: float = Field(ge=0.0, le=1.0)
    semantic_part: str = Field(max_length=64)

    @classmethod
    def from_candidate(cls, candidate: GraspCandidate) -> "GraspChosenView | None":
        if not candidate.detection_id:
            return None
        return cls(
            detection_id=candidate.detection_id,
            label=candidate.label,
            strategy=candidate.strategy,
            width_m=candidate.width_m,
            quality=candidate.quality,
            semantic_part=candidate.semantic_part,
        )


class GraspObservationMessage(TransportModel):
    status: Literal["absent", "empty", "ready"]
    attempt: int = Field(ge=0)
    attempt_budget: int = Field(ge=0)
    force_n: float | None
    last_error_code: str = Field(max_length=128)
    last_error_message: str = Field(max_length=1_000)
    chosen: GraspChosenView | None


def absent_grasp() -> GraspObservationMessage:
    return GraspObservationMessage(
        status="absent",
        attempt=0,
        attempt_budget=0,
        force_n=None,
        last_error_code="",
        last_error_message="",
        chosen=None,
    )
