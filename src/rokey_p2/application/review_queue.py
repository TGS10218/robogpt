"""Operator approval queue: decisions execute through the same robot gate as direct commands."""

import asyncio
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from rokey_p2.application.robot_control import ControlError, RobotControlService
from rokey_p2.domain.review import (
    DECIDABLE_STATUSES,
    ReviewDecision,
    ReviewItem,
    ReviewStatus,
    Rule,
)
from rokey_p2.domain.robot import RobotCommand
from rokey_p2.ports.review_queue import ReviewQueueRepository, RulesRepository

RECONFIRM_NOTE = "accepted before a restart; an operator must decide again (no automatic resume)"
MESSAGE_LIMIT = 1_000


class ReviewQueueErrorCode(StrEnum):
    NOT_FOUND = "review_item_not_found"
    CONFLICT = "review_item_conflict"


class ReviewQueueError(RuntimeError):
    def __init__(self, code: ReviewQueueErrorCode, message: str) -> None:
        self.code = code
        self.detail = message
        super().__init__(f"{code.value}: {message}")


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_item_id() -> str:
    return uuid.uuid4().hex


def clip(text: object) -> str:
    """Make any adapter message safe to persist: text, valid UTF-8, within the field limit."""
    cleaned = str(text).encode("utf-8", "replace").decode("utf-8")
    if len(cleaned) <= MESSAGE_LIMIT:
        return cleaned
    return cleaned[: MESSAGE_LIMIT - 1] + "\u2026"


@dataclass(slots=True)
class ReviewQueueService:
    """The only path from a queued item to the robot is ``RobotControlService.execute``."""

    repository: ReviewQueueRepository
    control: RobotControlService
    clock: Callable[[], datetime] = field(default=utc_now)
    id_factory: Callable[[], str] = field(default=new_item_id)

    async def startup(self) -> int:
        """Open the store and demote every ``accepted`` row; never re-dispatch anything."""
        await asyncio.to_thread(self.repository.prepare)
        return await asyncio.to_thread(
            self.repository.demote_accepted,
            updated_at=self.clock(),
            note=RECONFIRM_NOTE,
        )

    async def submit(
        self,
        *,
        command: RobotCommand,
        source: str,
        summary: str,
        reasons: Sequence[str] = (),
    ) -> ReviewItem:
        now = self.clock()
        item = ReviewItem(
            item_id=self.id_factory(),
            status=ReviewStatus.NEEDS_REVIEW,
            command=command,
            source=source,
            summary=summary,
            reasons=tuple(reasons),
            created_at=now,
            updated_at=now,
        )
        await asyncio.to_thread(self.repository.add, item)
        return item

    async def pending(self) -> tuple[ReviewItem, ...]:
        return await asyncio.to_thread(self.repository.list, DECIDABLE_STATUSES)

    async def get(self, item_id: str) -> ReviewItem:
        item = await asyncio.to_thread(self.repository.get, item_id)
        if item is None:
            raise ReviewQueueError(ReviewQueueErrorCode.NOT_FOUND, f"no review item {item_id!r}")
        return item

    async def decide(self, item_id: str, decision: ReviewDecision) -> ReviewItem:
        current = await self.get(item_id)
        if decision is ReviewDecision.REJECT:
            rejected = await asyncio.to_thread(
                self.repository.transition,
                item_id,
                expected=DECIDABLE_STATUSES,
                to=ReviewStatus.REJECTED,
                updated_at=self.clock(),
            )
            if rejected is None:
                raise self._conflict(current)
            return rejected

        accepted = await asyncio.to_thread(
            self.repository.transition,
            item_id,
            expected=DECIDABLE_STATUSES,
            to=ReviewStatus.ACCEPTED,
            updated_at=self.clock(),
        )
        if accepted is None:
            raise self._conflict(current)

        try:
            result = await self.control.execute(accepted.command)
        except ControlError as exc:
            # The gate refused or the adapter reported failure. An approval that did
            # not complete always needs a fresh decision, so the item goes to
            # needs_reconfirm (never back to a status read before the race) with the
            # reason attached for the operator.
            await self._park(item_id, clip(exc.detail))
            raise
        except Exception as exc:
            # Outcome unknown (adapter crashed mid-call): same rule as a restart —
            # the operator must reconfirm, nothing resumes on its own.
            await self._park(item_id, clip(f"{type(exc).__name__}: {exc}"))
            raise

        executed = await asyncio.to_thread(
            self.repository.transition,
            item_id,
            expected={ReviewStatus.ACCEPTED},
            to=ReviewStatus.EXECUTED,
            updated_at=self.clock(),
            execution_message=clip(result.message),
        )
        if executed is None:
            raise ReviewQueueError(
                ReviewQueueErrorCode.CONFLICT,
                f"review item {item_id!r} left the accepted state during execution",
            )
        return executed

    async def _park(self, item_id: str, reason: str) -> None:
        await asyncio.to_thread(
            self.repository.transition,
            item_id,
            expected={ReviewStatus.ACCEPTED},
            to=ReviewStatus.NEEDS_RECONFIRM,
            updated_at=self.clock(),
            last_error=reason,
        )

    @staticmethod
    def _conflict(current: ReviewItem) -> ReviewQueueError:
        return ReviewQueueError(
            ReviewQueueErrorCode.CONFLICT,
            f"review item {current.item_id!r} is {current.status.value}, not decidable",
        )


@dataclass(slots=True)
class RulesService:
    repository: RulesRepository

    async def startup(self) -> None:
        await asyncio.to_thread(self.repository.prepare)

    async def list(self) -> tuple[Rule, ...]:
        return await asyncio.to_thread(self.repository.list)
