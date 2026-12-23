"""HTTP transport models for the review queue, the rule store and stream sessions."""

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from rokey_p2.domain.review import ReviewDecision, ReviewItem, Rule
from rokey_p2.domain.robot import RobotCommandKind
from rokey_p2.schemas.robot import RobotCommandRequest, TransportModel


class ReviewQueueResponse(TransportModel):
    items: tuple[ReviewItem, ...]


class ReviewSubmitRequest(TransportModel):
    """One command an operator puts in the queue for a second, explicit decision.

    ``source`` is not a client field: the server stamps it, so a caller cannot
    forge the provenance of a queued item. Which pipeline may enqueue on its own
    is still open (docs/planning/project-brief.md, the "안전" row) — this route only covers
    the operator putting one in by hand.
    """

    command: RobotCommandRequest
    summary: str = Field(min_length=1, max_length=2_000)
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def reject_emergency_stop(self) -> "ReviewSubmitRequest":
        # Mirrors the ReviewItem invariant so the caller gets 422, not a 500 from
        # the domain model. emergency_stop has its own two entry points (ADR 0002
        # decision 4) and never waits behind an approval.
        if self.command.kind is RobotCommandKind.EMERGENCY_STOP:
            raise ValueError("emergency_stop never waits for approval; it has its own entry points")
        return self


class ReviewSubmitResponse(TransportModel):
    ok: Literal[True] = True
    item: ReviewItem


class ReviewDecisionRequest(TransportModel):
    decision: ReviewDecision


class ReviewDecisionResponse(TransportModel):
    ok: Literal[True] = True
    item: ReviewItem


class RulesResponse(TransportModel):
    rules: tuple[Rule, ...]


class StreamSessionResponse(TransportModel):
    ok: Literal[True] = True
    cookie: str = Field(min_length=1, max_length=64)
    expires_at: datetime
    max_age_seconds: int = Field(ge=1)
