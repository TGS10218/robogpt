"""Review queue contract: approval executes through the robot gate, restarts never resume."""

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import HEADER, VIEW_HEADER, OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.review_queue import (
    RECONFIRM_NOTE,
    ReviewQueueError,
    ReviewQueueErrorCode,
    ReviewQueueService,
    RulesService,
)
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.review import ReviewDecision, ReviewItem, ReviewStatus, Rule
from rokey_p2.domain.robot import (
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.ports.review_queue import ReviewQueueRepository, RulesRepository
from rokey_p2.ports.robot import CommandResult
from rokey_p2.storage.sqlite import (
    SqliteReviewQueueRepository,
    SqliteRulesRepository,
    SqliteStore,
    StorageError,
)

OPERATOR = {HEADER: "secret"}
VIEW = {VIEW_HEADER: "view"}
T0 = datetime(2026, 9, 2, 12, 0, tzinfo=UTC)


class ExplodingRobot(FakeRobotControl):
    """Adapter that dies mid-call, so the execution outcome is unknown."""

    async def execute(self, command: RobotCommand) -> CommandResult:
        del command
        raise RuntimeError("driver connection dropped")


class RecordingControl(RobotControlService):
    """Records execute() calls to prove the queue drives this exact gate and no other path."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.executed: list[RobotCommand] = []

    async def execute(self, command: RobotCommand):
        self.executed.append(command)
        return await super().execute(command)


@dataclass
class Env:
    app: object
    state: RuntimeStateStore
    robot: FakeRobotControl
    control: RecordingControl
    repo: ReviewQueueRepository
    rules_repo: RulesRepository
    service: ReviewQueueService


def connected() -> RobotSnapshot:
    return RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE, revision=1)


def home(command_id: str = "cmd-home") -> RobotCommand:
    return RobotCommand(command_id=command_id, kind=RobotCommandKind.HOME)


def ticking_clock(start: datetime = T0):
    """Deterministic, strictly increasing timestamps so ordering is by submission."""

    current = [start]

    def now() -> datetime:
        current[0] = current[0] + timedelta(seconds=1)
        return current[0]

    return now


def build(
    *,
    repo: ReviewQueueRepository | None = None,
    rules_repo: RulesRepository | None = None,
    robot: FakeRobotControl | None = None,
    auth_enabled: bool = False,
    view_token: str | None = "view",
) -> Env:
    state = RuntimeStateStore()
    robot = robot if robot is not None else FakeRobotControl(observed=connected())
    control = RecordingControl(runtime=state, robot=robot, policy=RobotControlPolicy())
    repo = repo if repo is not None else FakeReviewQueueRepository()
    rules_repo = rules_repo if rules_repo is not None else FakeRulesRepository()
    service = ReviewQueueService(repository=repo, control=control, clock=ticking_clock())
    authenticator = OperatorAuthenticator(enabled=auth_enabled, token="secret")
    app = create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(
            enabled=auth_enabled, token=view_token, operator=authenticator
        ),
        review_queue=service,
        rules=RulesService(repository=rules_repo),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        telemetry_interval_seconds=0.01,
    )
    return Env(app, state, robot, control, repo, rules_repo, service)


def sqlite_env(path: Path, **kwargs) -> Env:
    store = SqliteStore(path)
    return build(
        repo=SqliteReviewQueueRepository(store),
        rules_repo=SqliteRulesRepository(store),
        **kwargs,
    )


def submit(env: Env, command: RobotCommand | None = None) -> ReviewItem:
    return asyncio.run(
        env.service.submit(
            command=command or home(),
            source="voice",
            summary="operator asked to home the arm",
            reasons=("action 'home' is not in the allowlist",),
        )
    )


def decide(web: TestClient, item_id: str, decision: str, headers: dict | None = None):
    return web.post(
        f"/api/review-queue/{item_id}/decision",
        json={"decision": decision},
        headers=headers or {},
    )


def test_submitted_item_is_pending_and_the_route_needs_the_operator_token() -> None:
    env = build(auth_enabled=True)
    with TestClient(env.app) as web:
        item = submit(env)
        assert web.get("/api/review-queue").status_code == 401
        assert web.get("/api/review-queue", headers=VIEW).status_code == 401
        assert decide(web, item.item_id, "approve").status_code == 401
        assert decide(web, item.item_id, "approve", VIEW).status_code == 401
        body = web.get("/api/review-queue", headers=OPERATOR).json()

    assert [entry["item_id"] for entry in body["items"]] == [item.item_id]
    assert body["items"][0]["status"] == "needs_review"
    assert body["items"][0]["command"]["kind"] == "home"
    assert body["items"][0]["reasons"] == ["action 'home' is not in the allowlist"]
    assert env.robot.commands == []


def test_approval_executes_through_robot_control_service_and_records_the_result() -> None:
    env = build()
    with TestClient(env.app) as web:
        item = submit(env)
        response = decide(web, item.item_id, "approve")
        pending = web.get("/api/review-queue").json()["items"]

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["item"]["status"] == "executed"
    assert body["item"]["execution_message"] == "fake command accepted"
    assert env.control.executed == [home()]
    assert env.robot.commands == [home()]
    assert pending == []


def test_gate_rejection_parks_the_item_for_reconfirmation_without_sending() -> None:
    env = build()
    with TestClient(env.app) as web:
        item = submit(env)
        asyncio.run(env.state.mark_running(task_id="vision-task"))
        response = decide(web, item.item_id, "approve")

    assert response.status_code == 409
    assert response.json() == {
        "ok": False,
        "code": "runtime_busy",
        "message": "a managed task is active",
    }
    assert env.control.executed == [home()]
    assert env.robot.commands == []
    stored = env.repo.get(item.item_id)
    assert stored is not None
    assert stored.status is ReviewStatus.NEEDS_RECONFIRM
    assert stored.last_error == "a managed task is active"


def test_disconnected_robot_is_refused_by_the_same_gate_as_direct_commands() -> None:
    env = build(robot=FakeRobotControl())
    with TestClient(env.app) as web:
        item = submit(env)
        response = decide(web, item.item_id, "approve")

    assert response.status_code == 503
    assert response.json()["code"] == "robot_unavailable"
    assert env.robot.commands == []


def test_unknown_adapter_failure_parks_the_item_in_needs_reconfirm() -> None:
    env = build(robot=ExplodingRobot(observed=connected()))
    with TestClient(env.app, raise_server_exceptions=False) as web:
        item = submit(env)
        response = decide(web, item.item_id, "approve")
        pending = web.get("/api/review-queue").json()["items"]

    assert response.status_code == 500
    stored = env.repo.get(item.item_id)
    assert stored is not None
    assert stored.status is ReviewStatus.NEEDS_RECONFIRM
    assert stored.last_error == "RuntimeError: driver connection dropped"
    assert [entry["status"] for entry in pending] == ["needs_reconfirm"]


def test_long_adapter_messages_are_clipped_so_rows_stay_readable(tmp_path: Path) -> None:
    failing = FakeRobotControl(observed=connected(), result=CommandResult(False, "x" * 5_000))
    env = sqlite_env(tmp_path / "rokey.db", robot=failing)
    with TestClient(env.app) as web:
        item = submit(env)
        failed = decide(web, item.item_id, "approve")
        failing.result = CommandResult(True, "y" * 5_000)
        succeeded = decide(web, item.item_id, "approve")

    assert failed.status_code == 503
    assert succeeded.status_code == 200
    parked = failed.json()
    assert parked["code"] == "command_failed"
    stored = env.repo.get(item.item_id)
    assert stored is not None
    assert stored.status is ReviewStatus.EXECUTED
    assert stored.execution_message is not None
    assert len(stored.execution_message) == 1_000
    assert stored.execution_message.endswith("\u2026")


class SurrogateRobot(FakeRobotControl):
    """Adapter whose failure text carries a lone surrogate (bytes decoded with surrogateescape)."""

    async def execute(self, command: RobotCommand) -> CommandResult:
        del command
        raise RuntimeError(
            "bad " + b"\xff".decode("utf-8", "surrogateescape") + " byte " + "z" * 2_000
        )


@pytest.mark.parametrize("kind", ["fake", "sqlite"])
def test_failed_approval_reason_is_clipped_and_sanitized(kind: str, tmp_path: Path) -> None:
    robot = SurrogateRobot(observed=connected())
    if kind == "sqlite":
        env = sqlite_env(tmp_path / "rokey.db", robot=robot)
    else:
        env = build(robot=robot)
    with TestClient(env.app, raise_server_exceptions=False) as web:
        item = submit(env)
        response = decide(web, item.item_id, "approve")
        pending = web.get("/api/review-queue")

    assert response.status_code == 500
    assert pending.status_code == 200
    assert [entry["status"] for entry in pending.json()["items"]] == ["needs_reconfirm"]
    stored = env.repo.get(item.item_id)
    assert stored is not None
    assert stored.status is ReviewStatus.NEEDS_RECONFIRM
    assert stored.last_error is not None
    assert len(stored.last_error) == 1_000
    assert stored.last_error.startswith("RuntimeError: bad ? byte ")


def test_sqlite_transition_rolls_back_values_the_domain_rejects(tmp_path: Path) -> None:
    repo = SqliteReviewQueueRepository(SqliteStore(tmp_path / "rokey.db"))
    repo.prepare()
    repo.add(item("a", ReviewStatus.NEEDS_REVIEW, T0))
    with pytest.raises(ValidationError):
        repo.transition(
            "a",
            expected={ReviewStatus.NEEDS_REVIEW},
            to=ReviewStatus.ACCEPTED,
            updated_at=T0,
            last_error="x" * 1_001,
        )
    unchanged = repo.get("a")
    assert unchanged is not None
    assert unchanged.status is ReviewStatus.NEEDS_REVIEW
    assert unchanged.last_error is None


def test_sqlite_normalises_timestamps_to_utc(tmp_path: Path) -> None:
    repo = SqliteReviewQueueRepository(SqliteStore(tmp_path / "rokey.db"))
    repo.prepare()
    seoul = timezone(timedelta(hours=9))
    # 21:00+09:00 is 12:00Z; a naive text sort would put "2026-09-02T21:00" after "...T12:30".
    repo.add(item("seoul", ReviewStatus.NEEDS_REVIEW, datetime(2026, 9, 2, 21, 0, tzinfo=seoul)))
    repo.add(item("utc", ReviewStatus.NEEDS_REVIEW, datetime(2026, 9, 2, 12, 30, tzinfo=UTC)))
    listed = repo.list()
    assert [entry.item_id for entry in listed] == ["seoul", "utc"]
    assert listed[0].created_at == datetime(2026, 9, 2, 12, 0, tzinfo=UTC)
    assert listed[0].created_at.utcoffset() == timedelta(0)


def test_decision_route_bounds_the_item_id() -> None:
    env = build()
    with TestClient(env.app) as web:
        response = decide(web, "x" * 129, "approve")
    assert response.status_code == 422


def test_authenticators_and_issuer_hide_secrets_in_repr() -> None:
    operator = OperatorAuthenticator(enabled=True, token="top-secret")
    viewer = ViewAuthenticator(enabled=True, token="view-secret", operator=operator)
    issuer = StreamSessionIssuer(secret="cookie-secret")
    for secret, obj in (
        ("top-secret", operator),
        ("view-secret", viewer),
        ("cookie-secret", issuer),
    ):
        assert secret not in repr(obj)


def test_concurrent_approvals_execute_exactly_once(repo: ReviewQueueRepository) -> None:
    env = build(repo=repo)
    item = submit(env)
    gate = threading.Barrier(2)

    def approve() -> str:
        gate.wait()
        try:
            return asyncio.run(env.service.decide(item.item_id, ReviewDecision.APPROVE)).status
        except ReviewQueueError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(str(value) for value in pool.map(lambda _: approve(), range(2)))

    assert outcomes == ["executed", "review_item_conflict"]
    assert env.robot.commands == [home()]
    stored = repo.get(item.item_id)
    assert stored is not None
    assert stored.status is ReviewStatus.EXECUTED


def test_reject_is_terminal_and_unknown_items_are_404() -> None:
    env = build()
    with TestClient(env.app) as web:
        item = submit(env)
        rejected = decide(web, item.item_id, "reject")
        again = decide(web, item.item_id, "approve")
        missing = decide(web, "nope", "approve")

    assert rejected.status_code == 200
    assert rejected.json()["item"]["status"] == "rejected"
    assert again.status_code == 409
    assert again.json()["code"] == "review_item_conflict"
    assert missing.status_code == 404
    assert missing.json()["code"] == "review_item_not_found"
    assert env.robot.commands == []


def test_decision_body_is_strict() -> None:
    env = build()
    with TestClient(env.app) as web:
        item = submit(env)
        assert decide(web, item.item_id, "maybe").status_code == 422
        extra = web.post(
            f"/api/review-queue/{item.item_id}/decision",
            json={"decision": "approve", "force": True},
        )
    assert extra.status_code == 422
    assert env.robot.commands == []


def test_emergency_stop_never_enters_the_queue() -> None:
    env = build()
    with pytest.raises(ValidationError):
        submit(env, RobotCommand(command_id="estop", kind=RobotCommandKind.EMERGENCY_STOP))


def test_restart_demotes_accepted_to_needs_reconfirm_and_never_resumes(tmp_path: Path) -> None:
    path = tmp_path / "rokey.db"
    first = sqlite_env(path)
    with TestClient(first.app):
        in_flight = submit(first)
        untouched = submit(first)
        done = submit(first)
        # Crash window: the operator approved (accepted was persisted) but the
        # process died before execution was confirmed.
        accepted = first.repo.transition(
            in_flight.item_id,
            expected={ReviewStatus.NEEDS_REVIEW},
            to=ReviewStatus.ACCEPTED,
            updated_at=T0,
        )
        assert accepted is not None and accepted.status is ReviewStatus.ACCEPTED
        first.repo.transition(
            done.item_id,
            expected={ReviewStatus.NEEDS_REVIEW},
            to=ReviewStatus.EXECUTED,
            updated_at=T0,
            execution_message="finished earlier",
        )

    second = sqlite_env(path)
    second.repo.prepare()
    still_accepted = second.repo.get(in_flight.item_id)
    assert still_accepted is not None and still_accepted.status is ReviewStatus.ACCEPTED
    with TestClient(second.app) as web:
        # Demotion happens in lifespan startup itself, before any request is served.
        at_startup = second.repo.get(in_flight.item_id)
        assert at_startup is not None and at_startup.status is ReviewStatus.NEEDS_RECONFIRM
        pending = web.get("/api/review-queue").json()["items"]

    statuses = {entry["item_id"]: entry["status"] for entry in pending}
    assert statuses == {
        in_flight.item_id: "needs_reconfirm",
        untouched.item_id: "needs_review",
    }
    demoted = second.repo.get(in_flight.item_id)
    assert demoted is not None
    assert demoted.last_error == RECONFIRM_NOTE
    finished = second.repo.get(done.item_id)
    assert finished is not None
    assert finished.status is ReviewStatus.EXECUTED
    assert second.control.executed == []
    assert second.robot.commands == []


def test_startup_demotes_only_accepted_rows_and_is_idempotent(tmp_path: Path) -> None:
    env = sqlite_env(tmp_path / "rokey.db")
    env.repo.prepare()
    seeded = {}
    for index, status in enumerate(ReviewStatus):
        seeded[status] = ReviewItem(
            item_id=f"item-{index}",
            status=status,
            command=home(f"cmd-{index}"),
            source="test",
            summary="seeded",
            created_at=T0,
            updated_at=T0,
        )
        env.repo.add(seeded[status])
    env.repo.add(
        ReviewItem(
            item_id="item-accepted-2",
            status=ReviewStatus.ACCEPTED,
            command=home("cmd-x"),
            source="test",
            summary="seeded",
            created_at=T0,
            updated_at=T0,
        )
    )

    assert asyncio.run(env.service.startup()) == 2
    assert asyncio.run(env.service.startup()) == 0

    after = {item.item_id: item.status for item in env.repo.list()}
    assert after == {
        "item-0": ReviewStatus.NEEDS_REVIEW,
        "item-1": ReviewStatus.NEEDS_RECONFIRM,
        "item-2": ReviewStatus.NEEDS_RECONFIRM,
        "item-3": ReviewStatus.EXECUTED,
        "item-4": ReviewStatus.REJECTED,
        "item-accepted-2": ReviewStatus.NEEDS_RECONFIRM,
    }
    assert env.robot.commands == []


def test_needs_reconfirm_executes_only_after_an_explicit_new_approval(tmp_path: Path) -> None:
    path = tmp_path / "rokey.db"
    first = sqlite_env(path)
    with TestClient(first.app):
        item = submit(first)
        first.repo.transition(
            item.item_id,
            expected={ReviewStatus.NEEDS_REVIEW},
            to=ReviewStatus.ACCEPTED,
            updated_at=T0,
        )

    second = sqlite_env(path)
    with TestClient(second.app) as web:
        before = web.get("/api/review-queue").json()["items"][0]["status"]
        response = decide(web, item.item_id, "approve")

    assert before == "needs_reconfirm"
    assert response.status_code == 200
    assert response.json()["item"]["status"] == "executed"
    assert second.control.executed == [home()]
    assert second.robot.commands == [home()]


def test_store_opens_in_wal_mode_with_both_tables(tmp_path: Path) -> None:
    path = tmp_path / "rokey.db"
    SqliteStore(path).open()

    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert {"review_queue", "rules"} <= tables


def test_in_memory_database_is_refused_because_wal_is_impossible() -> None:
    with pytest.raises(StorageError):
        SqliteStore(":memory:").open()


def test_startup_fails_closed_when_the_store_cannot_open(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the data directory should be", encoding="utf-8")
    env = sqlite_env(blocker / "rokey.db")

    with pytest.raises(StorageError):
        with TestClient(env.app):
            pass


def test_startup_fails_closed_on_a_corrupted_database_file(tmp_path: Path) -> None:
    path = tmp_path / "rokey.db"
    path.write_bytes(b"this is not a sqlite database" * 40)
    env = sqlite_env(path)

    with pytest.raises(StorageError):
        with TestClient(env.app):
            pass


def test_review_item_timestamps_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError):
        item("naive", ReviewStatus.NEEDS_REVIEW, datetime(2026, 9, 2, 12, 0))


def test_repository_refuses_use_before_open(tmp_path: Path) -> None:
    repo = SqliteReviewQueueRepository(SqliteStore(tmp_path / "rokey.db"))
    with pytest.raises(StorageError):
        repo.list()


@pytest.fixture(params=["fake", "sqlite"])
def repo(request: pytest.FixtureRequest, tmp_path: Path) -> ReviewQueueRepository:
    if request.param == "fake":
        repository: ReviewQueueRepository = FakeReviewQueueRepository()
    else:
        repository = SqliteReviewQueueRepository(SqliteStore(tmp_path / "contract.db"))
    repository.prepare()
    return repository


def item(item_id: str, status: ReviewStatus, created_at: datetime) -> ReviewItem:
    return ReviewItem(
        item_id=item_id,
        status=status,
        command=home(f"cmd-{item_id}"),
        source="test",
        summary="contract",
        reasons=("r1", "r2"),
        created_at=created_at,
        updated_at=created_at,
    )


def test_fake_and_sqlite_repositories_share_the_same_contract(
    repo: ReviewQueueRepository,
) -> None:
    later = item("b", ReviewStatus.NEEDS_REVIEW, T0 + timedelta(seconds=5))
    earlier = item("a", ReviewStatus.NEEDS_RECONFIRM, T0)
    accepted = item("c", ReviewStatus.ACCEPTED, T0 + timedelta(seconds=1))
    repo.add(later)
    repo.add(earlier)
    repo.add(accepted)

    with pytest.raises(ValueError):
        repo.add(earlier)

    assert repo.get("a") == earlier
    assert repo.get("missing") is None
    assert [entry.item_id for entry in repo.list()] == ["a", "c", "b"]
    assert [entry.item_id for entry in repo.list({ReviewStatus.NEEDS_REVIEW})] == ["b"]
    assert repo.list(()) == ()

    wrong_state = repo.transition(
        "b", expected={ReviewStatus.ACCEPTED}, to=ReviewStatus.EXECUTED, updated_at=T0
    )
    assert wrong_state is None
    assert repo.get("b") == later
    assert (
        repo.transition(
            "missing", expected=set(ReviewStatus), to=ReviewStatus.REJECTED, updated_at=T0
        )
        is None
    )

    moved = repo.transition(
        "b",
        expected={ReviewStatus.NEEDS_REVIEW, ReviewStatus.NEEDS_RECONFIRM},
        to=ReviewStatus.ACCEPTED,
        updated_at=T0 + timedelta(seconds=9),
        last_error=None,
        execution_message=None,
    )
    assert moved is not None
    assert moved.status is ReviewStatus.ACCEPTED
    assert moved.updated_at == T0 + timedelta(seconds=9)
    assert moved.command == later.command
    assert moved.reasons == ("r1", "r2")

    failed = repo.transition(
        "b",
        expected={ReviewStatus.ACCEPTED},
        to=ReviewStatus.NEEDS_REVIEW,
        updated_at=T0 + timedelta(seconds=10),
        last_error="robot is not connected",
    )
    assert failed is not None
    assert failed.last_error == "robot is not connected"
    assert failed.execution_message is None

    assert repo.demote_accepted(updated_at=T0 + timedelta(seconds=11), note="restart") == 1
    assert repo.demote_accepted(updated_at=T0 + timedelta(seconds=12), note="restart") == 0
    demoted = repo.get("c")
    assert demoted is not None
    assert demoted.status is ReviewStatus.NEEDS_RECONFIRM
    assert demoted.last_error == "restart"
    assert repo.get("b") == failed


def test_service_raises_typed_errors_for_missing_and_decided_items() -> None:
    env = build()
    with pytest.raises(ReviewQueueError) as missing:
        asyncio.run(env.service.decide("missing", ReviewDecision.APPROVE))
    assert missing.value.code is ReviewQueueErrorCode.NOT_FOUND

    submitted = submit(env)
    asyncio.run(env.service.decide(submitted.item_id, ReviewDecision.REJECT))
    with pytest.raises(ReviewQueueError) as conflict:
        asyncio.run(env.service.decide(submitted.item_id, ReviewDecision.APPROVE))
    assert conflict.value.code is ReviewQueueErrorCode.CONFLICT


def rule(rule_id: str = "alias-red-tray") -> Rule:
    return Rule(
        rule_id=rule_id,
        kind="alias",
        content='{"alias": "A구역", "target": "red tray"}',
        source="operator",
        created_at=T0,
        updated_at=T0,
    )


def test_rules_route_lists_stored_rules_behind_the_view_token() -> None:
    env = build(auth_enabled=True)
    env.rules_repo.add(rule())
    with TestClient(env.app) as web:
        anonymous = web.get("/api/rules")
        wrong = web.get("/api/rules", headers={VIEW_HEADER: "nope"})
        viewer = web.get("/api/rules", headers=VIEW)
        operator = web.get("/api/rules", headers=OPERATOR)

    assert anonymous.status_code == 401
    assert wrong.status_code == 401
    assert viewer.status_code == 200
    assert operator.status_code == 200
    assert [entry["rule_id"] for entry in viewer.json()["rules"]] == ["alias-red-tray"]
    assert viewer.json()["rules"][0]["enabled"] is True


def test_non_ascii_tokens_are_a_401_not_a_server_error() -> None:
    env = build(auth_enabled=True)
    latin1 = "v\u00efew".encode("latin-1")
    with TestClient(env.app) as web:
        view = web.get("/api/rules", headers={VIEW_HEADER.encode(): latin1})
        operator = web.get("/api/review-queue", headers={HEADER.encode(): latin1})
    assert view.status_code == 401
    assert operator.status_code == 401


def test_rules_route_is_open_in_explicit_local_fake_mode_and_503_when_unconfigured() -> None:
    open_env = build(auth_enabled=False)
    with TestClient(open_env.app) as web:
        assert web.get("/api/rules").json() == {"rules": []}

    unconfigured = build(auth_enabled=True, view_token=None)
    with TestClient(unconfigured.app) as web:
        response = web.get("/api/rules", headers=VIEW)
    assert response.status_code == 503
    assert response.json()["auth"] == "unconfigured"


def test_sqlite_rules_repository_round_trips_and_orders_by_creation(tmp_path: Path) -> None:
    repo = SqliteRulesRepository(SqliteStore(tmp_path / "rules.db"))
    repo.prepare()
    second = rule("second").model_copy(update={"created_at": T0 + timedelta(seconds=1)})
    repo.add(second)
    repo.add(rule("first"))
    with pytest.raises(ValueError):
        repo.add(rule("first"))

    assert [entry.rule_id for entry in repo.list()] == ["first", "second"]
    assert repo.list()[0] == rule("first")


# --- POST /api/review-queue (operator enqueue) -------------------------------
# The Phase 1 Gate needs a way to put an item in the queue from the browser;
# without one, "approve -> execute" and the restart demotion have nothing to act
# on. The queue producer question stays open (docs/planning/project-brief.md), so this
# route only covers an operator enqueuing one command by hand.


def submit_body(kind: str = "home", **extra) -> dict:
    command = {"command_id": "cmd-submit-1", "kind": kind}
    command.update(extra)
    return {"command": command, "summary": "operator asked for a home move"}


def test_submitted_item_lands_in_the_pending_queue_as_needs_review() -> None:
    env = build()
    with TestClient(env.app) as web:
        created = web.post("/api/review-queue", json=submit_body())
        assert created.status_code == 200
        item = created.json()["item"]
        assert item["status"] == ReviewStatus.NEEDS_REVIEW
        assert item["source"] == "operator"
        assert item["command"]["kind"] == RobotCommandKind.HOME

        listed = web.get("/api/review-queue").json()["items"]
        assert [entry["item_id"] for entry in listed] == [item["item_id"]]

    # Nothing reached the robot on submit: only a decision dispatches.
    assert env.control.executed == []


def test_submit_then_approve_executes_through_the_robot_gate() -> None:
    env = build()
    with TestClient(env.app) as web:
        item_id = web.post("/api/review-queue", json=submit_body()).json()["item"]["item_id"]
        decided = web.post(
            f"/api/review-queue/{item_id}/decision",
            json={"decision": ReviewDecision.APPROVE},
        )

    assert decided.status_code == 200
    assert decided.json()["item"]["status"] == ReviewStatus.EXECUTED
    # The queue's only path to the robot is RobotControlService.execute.
    assert [command.kind for command in env.control.executed] == [RobotCommandKind.HOME]
    assert [command.kind for command in env.robot.commands] == [RobotCommandKind.HOME]


def test_submit_refuses_emergency_stop_with_422_not_a_domain_crash() -> None:
    env = build()
    with TestClient(env.app) as web:
        response = web.post("/api/review-queue", json=submit_body(kind="emergency_stop"))

    assert response.status_code == 422
    assert env.control.executed == []


def test_submit_rejects_a_command_outside_the_allowlist() -> None:
    env = build()
    with TestClient(env.app) as web:
        assert web.post("/api/review-queue", json=submit_body(kind="roll_dice")).status_code == 422


def test_submit_requires_the_operator_token() -> None:
    env = build(auth_enabled=True)
    with TestClient(env.app) as web:
        assert web.post("/api/review-queue", json=submit_body()).status_code == 401
        assert (
            web.post("/api/review-queue", json=submit_body(), headers=OPERATOR).status_code == 200
        )
        # A view token reads the queue but must not be able to fill it.
        assert web.post("/api/review-queue", json=submit_body(), headers=VIEW).status_code == 401


def test_client_cannot_forge_the_source_of_a_queued_item() -> None:
    env = build()
    body = submit_body()
    body["source"] = "vision-pipeline"
    with TestClient(env.app) as web:
        # extra="forbid" on the transport model: an unknown field is a 422, never
        # a silently accepted provenance claim.
        assert web.post("/api/review-queue", json=body).status_code == 422
