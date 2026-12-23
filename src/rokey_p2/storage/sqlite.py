"""SQLite persistence for the review queue and the rule store.

Standard-library ``sqlite3`` only, one file, WAL journal, inside the web-api
process (docs/architecture/web-ros.md §9-3). Every call opens a short-lived
connection so the repositories can run under ``asyncio.to_thread``; the process
is the single writer because compose pins ``--workers 1``.
"""

import json
import sqlite3
from collections.abc import Collection
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from rokey_p2.domain.review import ReviewItem, ReviewStatus, Rule
from rokey_p2.domain.robot import RobotCommand

SCHEMA = """
CREATE TABLE IF NOT EXISTS review_queue (
    item_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    command TEXT NOT NULL,
    source TEXT NOT NULL,
    summary TEXT NOT NULL,
    reasons TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_error TEXT,
    execution_message TEXT
);
CREATE INDEX IF NOT EXISTS review_queue_status_created
    ON review_queue (status, created_at, item_id);
CREATE TABLE IF NOT EXISTS rules (
    rule_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    enabled INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

REVIEW_COLUMNS = (
    "item_id, status, command, source, summary, reasons, created_at, updated_at, "
    "last_error, execution_message"
)
RULE_COLUMNS = "rule_id, kind, content, source, enabled, created_at, updated_at"


class StorageError(RuntimeError):
    """The store could not be opened or is not in the mode the contract requires."""


class SqliteStore:
    """Owns the database path; ``open()`` must succeed before any repository call."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._opened = False

    def open(self) -> None:
        """Create the schema and force WAL. Any failure propagates: startup fails closed."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._connect()) as conn:
                conn.executescript(SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise StorageError(f"cannot open review store at {self._path}: {exc}") from exc
        self._opened = True

    def connect(self) -> sqlite3.Connection:
        if not self._opened:
            raise StorageError("store is not open; call open() during startup first")
        return self._connect()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=5.0, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            mode = conn.execute("PRAGMA journal_mode=WAL;").fetchone()[0]
            if str(mode).lower() != "wal":
                raise StorageError(f"journal_mode is {mode!r}, expected 'wal'")
        except Exception:
            conn.close()
            raise
        return conn


def _iso(value: datetime) -> str:
    """Store every timestamp as UTC so ORDER BY on the text equals chronological order."""
    return value.astimezone(UTC).isoformat()


def _status_values(statuses: Collection[ReviewStatus]) -> list[str]:
    return sorted({status.value for status in statuses})


def _row_to_item(row: sqlite3.Row) -> ReviewItem:
    return ReviewItem(
        item_id=row["item_id"],
        status=ReviewStatus(row["status"]),
        command=RobotCommand.model_validate_json(row["command"]),
        source=row["source"],
        summary=row["summary"],
        reasons=tuple(json.loads(row["reasons"])),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        last_error=row["last_error"],
        execution_message=row["execution_message"],
    )


def _row_to_rule(row: sqlite3.Row) -> Rule:
    return Rule(
        rule_id=row["rule_id"],
        kind=row["kind"],
        content=row["content"],
        source=row["source"],
        enabled=bool(row["enabled"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


@dataclass(frozen=True, slots=True)
class SqliteReviewQueueRepository:
    store: SqliteStore

    def prepare(self) -> None:
        self.store.open()

    def add(self, item: ReviewItem) -> None:
        with closing(self.store.connect()) as conn:
            try:
                conn.execute(
                    f"INSERT INTO review_queue ({REVIEW_COLUMNS}) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        item.item_id,
                        item.status.value,
                        item.command.model_dump_json(),
                        item.source,
                        item.summary,
                        json.dumps(list(item.reasons)),
                        _iso(item.created_at),
                        _iso(item.updated_at),
                        item.last_error,
                        item.execution_message,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"review item {item.item_id!r} already exists") from exc

    def get(self, item_id: str) -> ReviewItem | None:
        with closing(self.store.connect()) as conn:
            row = conn.execute(
                f"SELECT {REVIEW_COLUMNS} FROM review_queue WHERE item_id = ?", (item_id,)
            ).fetchone()
        return None if row is None else _row_to_item(row)

    def list(self, statuses: Collection[ReviewStatus] | None = None) -> tuple[ReviewItem, ...]:
        query = f"SELECT {REVIEW_COLUMNS} FROM review_queue"
        params: list[str] = []
        if statuses is not None:
            values = _status_values(statuses)
            if not values:
                return ()
            query += f" WHERE status IN ({', '.join('?' * len(values))})"
            params = values
        query += " ORDER BY created_at, item_id"
        with closing(self.store.connect()) as conn:
            rows = conn.execute(query, params).fetchall()
        return tuple(_row_to_item(row) for row in rows)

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
        values = _status_values(expected)
        if not values:
            return None
        with closing(self.store.connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = conn.execute(
                    "UPDATE review_queue SET status = ?, updated_at = ?, last_error = ?, "
                    "execution_message = ? "
                    f"WHERE item_id = ? AND status IN ({', '.join('?' * len(values))})",
                    (
                        to.value,
                        _iso(updated_at),
                        last_error,
                        execution_message,
                        item_id,
                        *values,
                    ),
                )
                updated = None
                if cursor.rowcount == 1:
                    row = conn.execute(
                        f"SELECT {REVIEW_COLUMNS} FROM review_queue WHERE item_id = ?",
                        (item_id,),
                    ).fetchone()
                    # Validate before committing: a value the domain model rejects
                    # must roll back rather than leave an unreadable row behind.
                    updated = _row_to_item(row)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return updated

    def demote_accepted(self, *, updated_at: datetime, note: str) -> int:
        with closing(self.store.connect()) as conn:
            cursor = conn.execute(
                "UPDATE review_queue SET status = ?, updated_at = ?, last_error = ? "
                "WHERE status = ?",
                (
                    ReviewStatus.NEEDS_RECONFIRM.value,
                    _iso(updated_at),
                    note,
                    ReviewStatus.ACCEPTED.value,
                ),
            )
        return cursor.rowcount


@dataclass(frozen=True, slots=True)
class SqliteRulesRepository:
    store: SqliteStore

    def prepare(self) -> None:
        self.store.open()

    def add(self, rule: Rule) -> None:
        with closing(self.store.connect()) as conn:
            try:
                conn.execute(
                    f"INSERT INTO rules ({RULE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        rule.rule_id,
                        rule.kind,
                        rule.content,
                        rule.source,
                        int(rule.enabled),
                        _iso(rule.created_at),
                        _iso(rule.updated_at),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"rule {rule.rule_id!r} already exists") from exc

    def list(self) -> tuple[Rule, ...]:
        with closing(self.store.connect()) as conn:
            rows = conn.execute(
                f"SELECT {RULE_COLUMNS} FROM rules ORDER BY created_at, rule_id"
            ).fetchall()
        return tuple(_row_to_rule(row) for row in rows)
