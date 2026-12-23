"""Persistence contracts for the operator review queue and the rule store."""

from collections.abc import Collection
from datetime import datetime
from typing import Protocol

from rokey_p2.domain.review import ReviewItem, ReviewStatus, Rule


class ReviewQueueRepository(Protocol):
    def prepare(self) -> None:
        """Make the store usable or raise; a failure here must stop the server."""
        ...

    def add(self, item: ReviewItem) -> None:
        """Insert a new item; a duplicate item_id raises ValueError."""
        ...

    def get(self, item_id: str) -> ReviewItem | None: ...

    def list(self, statuses: Collection[ReviewStatus] | None = None) -> tuple[ReviewItem, ...]:
        """Return items oldest first, optionally limited to the given statuses."""
        ...

    def transition(
        self,
        item_id: str,
        *,
        expected: Collection[ReviewStatus],
        to: ReviewStatus,
        updated_at: datetime,
        last_error: str | None = None,
        execution_message: str | None = None,
    ) -> ReviewItem | None:
        """Atomically move the item to ``to`` only if it is in one of ``expected``.

        Returns the updated item, or None when the item is absent or not in an
        expected status (a lost race or an already decided item).
        """
        ...

    def demote_accepted(self, *, updated_at: datetime, note: str) -> int:
        """Set every ``accepted`` row to ``needs_reconfirm``; returns the row count."""
        ...


class RulesRepository(Protocol):
    def prepare(self) -> None: ...

    def add(self, rule: Rule) -> None: ...

    def list(self) -> tuple[Rule, ...]: ...
