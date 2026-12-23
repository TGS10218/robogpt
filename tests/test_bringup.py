"""GET/POST /api/bringup — observed driver stack, not a RobotCommandKind."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rokey_p2.adapters.fake import (
    FakeContainerPower,
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.bringup import BRINGUP_CONTAINER
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import (
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.schemas.bringup import BringupRequest


def _client(
    *,
    robot: FakeRobotControl | None = None,
    power: FakeContainerPower | None = None,
) -> tuple[TestClient, FakeContainerPower, RuntimeStateStore]:
    state = RuntimeStateStore()
    adapter = robot if robot is not None else FakeRobotControl()
    control = RobotControlService(
        runtime=state,
        robot=adapter,
        policy=RobotControlPolicy(),
    )
    power = power if power is not None else FakeContainerPower()
    authenticator = OperatorAuthenticator(enabled=False, token=None)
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
        view_authenticator=ViewAuthenticator(enabled=False, token=None, operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        container_power=power,
    )
    return TestClient(app), power, state


def test_get_observes_the_snapshot_not_a_last_command() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE)
    )
    web, _, _ = _client(robot=robot)
    body = web.get("/api/bringup").json()
    assert body["running"] is True
    assert body["managed"] is False
    assert body["container_running"] is None


def test_host_owned_stack_cannot_be_stopped_from_the_web() -> None:
    robot = FakeRobotControl(observed=RobotSnapshot(link=RobotLinkStatus.CONNECTED))
    web, power, _ = _client(robot=robot)
    reply = web.post("/api/bringup", json={"action": "off"})
    assert reply.status_code == 409
    assert reply.json()["code"] == "bringup_host_owned"
    assert power.calls == ["state:robot-driver"]


def test_unmanaged_off_is_409_when_the_arm_is_silent() -> None:
    web, _, _ = _client()
    reply = web.post("/api/bringup", json={"action": "on"})
    assert reply.status_code == 409
    assert reply.json()["code"] == "bringup_not_managed"


def test_compose_on_starts_the_named_container() -> None:
    power = FakeContainerPower(state_name="stopped")
    web, power, _ = _client(power=power)
    reply = web.post("/api/bringup", json={"action": "on"})
    assert reply.status_code == 200
    assert reply.json() == {"ok": True, "action": "on", "message": "fake bringup started"}
    assert "start:robot-driver" in power.calls
    assert power.state_name == "running"


def test_compose_off_stops_the_named_container() -> None:
    power = FakeContainerPower(state_name="running")
    web, power, _ = _client(power=power)
    reply = web.post("/api/bringup", json={"action": "off"})
    assert reply.status_code == 200
    assert reply.json()["action"] == "off"
    assert "stop:robot-driver" in power.calls


def test_a_second_bringup_is_refused_while_the_snapshot_is_connected() -> None:
    robot = FakeRobotControl(observed=RobotSnapshot(link=RobotLinkStatus.CONNECTED))
    power = FakeContainerPower(state_name="stopped")
    web, power, _ = _client(robot=robot, power=power)
    reply = web.post("/api/bringup", json={"action": "on"})
    assert reply.status_code == 409
    assert reply.json()["code"] == "bringup_already_up"
    assert "start:robot-driver" not in power.calls


def test_off_is_refused_while_the_arm_is_moving() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.MOVING)
    )
    power = FakeContainerPower(state_name="running")
    web, power, _ = _client(robot=robot, power=power)
    reply = web.post("/api/bringup", json={"action": "off"})
    assert reply.status_code == 409
    assert reply.json()["code"] == "robot_moving"
    assert "stop:robot-driver" not in power.calls


def test_off_is_refused_while_a_grasp_is_running() -> None:
    power = FakeContainerPower(state_name="running")
    web, power, state = _client(power=power)
    asyncio.run(state.mark_running(task_id="pick_and_place:x"))
    reply = web.post("/api/bringup", json={"action": "off"})
    assert reply.status_code == 409
    assert reply.json()["code"] == "runtime_busy"
    assert "stop:robot-driver" not in power.calls


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"action": "start"},
        {"action": "on", "kind": "home"},
        {"action": "on", "command_id": "x"},
        {"kind": "bringup"},
    ],
)
def test_extra_and_unknown_actions_are_422(payload: dict) -> None:
    with pytest.raises(ValidationError):
        BringupRequest.model_validate(payload)
    web, _, _ = _client()
    assert web.post("/api/bringup", json=payload).status_code == 422


def test_bringup_is_not_a_robot_command_kind() -> None:
    assert "bringup" not in {kind.value for kind in RobotCommandKind}
    web, _, _ = _client()
    reply = web.post(
        "/api/robot/commands",
        json={"command_id": "cmd-1", "kind": "bringup"},
    )
    assert reply.status_code == 422


def test_compose_pins_the_bringup_container_name() -> None:
    from pathlib import Path

    text = Path(__file__).resolve().parents[1].joinpath("compose.yaml").read_text(encoding="utf-8")
    assert "container_name: robot-driver" in text
    assert BRINGUP_CONTAINER == "robot-driver"
