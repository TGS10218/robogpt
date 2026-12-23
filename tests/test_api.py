import asyncio

import pytest
from fastapi.testclient import TestClient

from rokey_p2.adapters.fake import (
    FakeGripper,
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import HEADER, VIEW_HEADER, OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot


def client(
    *,
    auth_enabled: bool = False,
    robot: FakeRobotControl | None = None,
    gripper: FakeGripper | None = None,
) -> tuple[TestClient, RuntimeStateStore]:
    state = RuntimeStateStore()
    lifecycle = RuntimeLifecycle(
        state=state,
        robot=FakeRobotSafety(),
        supervisor=FakeProcessSupervisor(),
        robot_mode_getter=lambda: False,
    )
    adapter = robot if robot is not None else FakeRobotControl()
    control = RobotControlService(
        runtime=state,
        robot=adapter,
        policy=RobotControlPolicy(),
        gripper=gripper,
    )
    authenticator = OperatorAuthenticator(enabled=auth_enabled, token="secret")
    app = create_app(
        state=state,
        lifecycle=lifecycle,
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(
            enabled=auth_enabled, token="view", operator=authenticator
        ),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
    )
    return TestClient(app), state


def test_env_flag_treats_empty_values_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    from rokey_p2.api.main import env_flag

    monkeypatch.setenv("ROKEY_TEST_FLAG", "")
    assert env_flag("ROKEY_TEST_FLAG", default=True) is True
    monkeypatch.setenv("ROKEY_TEST_FLAG", "0")
    assert env_flag("ROKEY_TEST_FLAG", default=True) is False
    monkeypatch.setenv("ROKEY_TEST_FLAG", " yes ")
    assert env_flag("ROKEY_TEST_FLAG") is True


def test_health_stays_unauthenticated_when_view_routes_require_a_token() -> None:
    web, _ = client(auth_enabled=True)
    assert web.get("/api/health").json() == {"ok": True}
    runtime = web.get("/api/runtime")
    robot = web.get("/api/robot")
    assert runtime.status_code == 401
    assert runtime.json()["auth"] == "required"
    assert robot.status_code == 401
    assert robot.json()["auth"] == "required"


def test_runtime_and_robot_accept_view_or_operator_token() -> None:
    web, _ = client(auth_enabled=True)
    view = {VIEW_HEADER: "view"}
    operator = {HEADER: "secret"}
    runtime = web.get("/api/runtime", headers=view)
    robot = web.get("/api/robot", headers=view)
    assert runtime.status_code == 200
    assert runtime.json()["status"] == "idle"
    assert robot.status_code == 200
    assert robot.json()["link"] == "disconnected"
    assert web.get("/api/runtime", headers=operator).json()["status"] == "idle"
    assert web.get("/api/robot", headers=operator).json()["link"] == "disconnected"
    assert web.get("/api/runtime", headers={VIEW_HEADER: "nope"}).status_code == 401
    assert web.get("/api/robot", headers={VIEW_HEADER: "nope"}).status_code == 401


def test_runtime_and_robot_are_open_in_explicit_local_fake_mode() -> None:
    web, _ = client(auth_enabled=False)
    assert web.get("/api/runtime").json()["status"] == "idle"
    assert web.get("/api/robot").json()["link"] == "disconnected"


def test_control_route_requires_operator_token_when_enabled() -> None:
    web, _ = client(auth_enabled=True)
    response = web.post("/api/runtime/stop")
    assert response.status_code == 401
    assert response.json()["auth"] == "required"


def test_control_route_accepts_valid_operator_token() -> None:
    web, state = client(auth_enabled=True)
    asyncio.run(state.mark_running(task_id="task-001"))
    response = web.post("/api/runtime/stop", headers={HEADER: "secret"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_control_route_is_open_in_explicit_local_fake_mode() -> None:
    web, state = client(auth_enabled=False)
    asyncio.run(state.mark_running(task_id="task-001"))
    assert web.post("/api/runtime/stop").status_code == 200


def test_robot_command_is_an_authenticated_allowlist() -> None:
    web, _ = client(auth_enabled=True)
    invalid = web.post(
        "/api/robot/commands",
        headers={HEADER: "secret"},
        json={"command_id": "cmd-001", "kind": "roll_dice"},
    )
    unauthorized = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-002", "kind": "emergency_stop"},
    )
    assert invalid.status_code == 422
    assert unauthorized.status_code == 401


def test_pick_and_place_route_exists_and_stays_unwired_in_the_default_app() -> None:
    """ADR 0004 follow-up 5: the entry exists, fake main does not invent motion.

    A missing route is 404 and the frontend treats that as "not deployed".
    An unwired composition is 503 with an explicit code so the two states
    stay apart. Operator-only: a view token is 401.
    """

    web, _ = client(auth_enabled=True)
    path = "/api/tasks/pick_and_place"
    body = {"detection_id": "det-1"}
    missing = web.post(path, json=body)
    view = web.post(path, headers={VIEW_HEADER: "view"}, json=body)
    operator = web.post(path, headers={HEADER: "secret"}, json=body)
    assert missing.status_code == 401
    assert view.status_code == 401
    assert operator.status_code == 503
    assert operator.json()["code"] == "pnp_unwired"


def test_scan_3d_map_route_exists_and_stays_unwired_in_the_default_app() -> None:
    web, _ = client(auth_enabled=True)
    path = "/api/tasks/scan_3d_map"
    body: dict[str, object] = {}
    missing = web.post(path, json=body)
    view = web.post(path, headers={VIEW_HEADER: "view"}, json=body)
    operator = web.post(path, headers={HEADER: "secret"}, json=body)
    assert missing.status_code == 401
    assert view.status_code == 401
    assert operator.status_code == 503
    assert operator.json()["code"] == "scan_unwired"


def test_fake_composition_root_observes_a_connected_robot() -> None:
    """The fake root must be able to demonstrate the approval path it exists for.

    With the default DISCONNECTED snapshot the gate refused home/jog/stop with 503,
    so the Phase 1 browser Gate could not be run at all. Importing the module has no
    disk side effects: SqliteStore only touches the filesystem in open(), during the
    app lifespan.
    """
    from rokey_p2.api.main import FAKE_OBSERVED
    from rokey_p2.application.robot_control import RobotControlPolicy
    from rokey_p2.application.runtime_state import RuntimeStatus
    from rokey_p2.domain.robot import (
        RobotCommand,
        RobotCommandKind,
        RobotLinkStatus,
        RobotMotionStatus,
    )

    assert FAKE_OBSERVED.link is RobotLinkStatus.CONNECTED
    assert FAKE_OBSERVED.motion is RobotMotionStatus.IDLE

    # The gate accepts a normal command against this observation instead of 503.
    RobotControlPolicy().validate(
        RobotCommand(command_id="cmd-gate", kind=RobotCommandKind.HOME),
        robot=FAKE_OBSERVED,
        runtime_status=RuntimeStatus.IDLE,
    )


def test_stale_robot_snapshot_rejects_control_rest_with_telemetry_stale() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.STALE,
            motion=RobotMotionStatus.IDLE,
            revision=1,
        )
    )
    web, _ = client(robot=robot)
    observed = web.get("/api/robot")
    home = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-stale-home", "kind": "home"},
    )
    jog = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-stale-jog", "kind": "jog", "axis": "x", "distance": 1.0},
    )
    estop = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-stale-estop", "kind": "emergency_stop"},
    )

    assert observed.status_code == 200
    assert observed.json()["link"] == "stale"
    assert home.status_code == 503
    assert home.json() == {
        "ok": False,
        "code": "telemetry_stale",
        "message": "robot telemetry is stale",
    }
    assert jog.status_code == 503
    assert jog.json()["code"] == "telemetry_stale"
    assert estop.status_code == 200
    assert [item.kind.value for item in robot.commands] == ["emergency_stop"]


def test_gripper_open_calls_the_gripper_not_the_arm() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.CONNECTED,
            motion=RobotMotionStatus.IDLE,
            revision=1,
        )
    )
    gripper = FakeGripper()
    web, _ = client(robot=robot, gripper=gripper)
    response = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-open", "kind": "gripper_open"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert gripper.calls == ["open"]
    assert robot.commands == []


def test_gripper_open_unwired_is_503() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.CONNECTED,
            motion=RobotMotionStatus.IDLE,
            revision=1,
        )
    )
    web, _ = client(robot=robot)
    response = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-open", "kind": "gripper_open"},
    )
    assert response.status_code == 503
    assert response.json()["code"] == "command_failed"
    assert "not wired" in response.json()["message"]
    assert robot.commands == []
