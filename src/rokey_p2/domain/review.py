"""Operator review queue and rule-store contracts, independent of any storage engine."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from rokey_p2.domain.models import FrozenModel
from rokey_p2.domain.robot import RobotCommand, RobotCommandKind


class ReviewStatus(StrEnum):
    """Lifecycle of one queued command.

    ``accepted`` means an operator approved the item and execution was dispatched
    but not yet confirmed. Every ``accepted`` row found on disk at startup is
    demoted to ``needs_reconfirm`` so a restart can never resume motion by itself;
    an approval that did not complete (gate refusal, adapter failure, crash)
    lands there too, so a fresh decision is always explicit.
    """

    NEEDS_REVIEW = "needs_review"
    NEEDS_RECONFIRM = "needs_reconfirm"
    ACCEPTED = "accepted"
    EXECUTED = "executed"
    REJECTED = "rejected"


DECIDABLE_STATUSES = frozenset({ReviewStatus.NEEDS_REVIEW, ReviewStatus.NEEDS_RECONFIRM})


class ReviewDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


def _require_timezone(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value


class ReviewItem(FrozenModel):
    """One allowlisted command waiting for, or decided by, a human operator."""

    item_id: str = Field(min_length=1, max_length=128)
    status: ReviewStatus
    command: RobotCommand
    source: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=2_000)
    reasons: tuple[str, ...] = ()
    created_at: datetime
    updated_at: datetime
    last_error: str | None = Field(default=None, max_length=1_000)
    execution_message: str | None = Field(default=None, max_length=1_000)

    @field_validator("created_at", "updated_at")
    @classmethod
    def aware_timestamps(cls, value: datetime) -> datetime:
        return _require_timezone(value)

    @model_validator(mode="after")
    def reject_emergency_stop(self) -> "ReviewItem":
        if self.command.kind is RobotCommandKind.EMERGENCY_STOP:
            raise ValueError("emergency_stop never waits for approval; it has its own entry points")
        return self


class Rule(FrozenModel):
    """One persisted rule applied by deterministic policy, never by the model itself."""

    rule_id: str = Field(min_length=1, max_length=128)
    kind: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=4_000)
    source: str = Field(min_length=1, max_length=64)
    enabled: bool = True
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def aware_timestamps(cls, value: datetime) -> datetime:
        return _require_timezone(value)
