import asyncio

import pytest
from pydantic import ValidationError

from rokey_p2.adapters.fake import FakeGripper, FakeRobotControl
from rokey_p2.application.robot_control import (
    ControlError,
    ControlErrorCode,
    RobotControlPolicy,
    RobotControlService,
)
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import (
    JogAxis,
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)


def command(kind: RobotCommandKind, **kwargs) -> RobotCommand:
    return RobotCommand(command_id="cmd-001", kind=kind, **kwargs)


def service(robot: FakeRobotControl) -> tuple[RobotControlService, RuntimeStateStore]:
    runtime = RuntimeStateStore()
    return RobotControlService(runtime, robot, RobotControlPolicy()), runtime


def connected(*, motion: RobotMotionStatus = RobotMotionStatus.IDLE) -> RobotSnapshot:
    return RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=motion, revision=1)


def test_disconnected_robot_rejects_jog_without_sending_it() -> None:
    robot = FakeRobotControl()
    control, _ = service(robot)
    with pytest.raises(ControlError) as caught:
        asyncio.run(control.execute(command(RobotCommandKind.JOG, axis=JogAxis.X, distance=1.0)))
    assert caught.value.code is ControlErrorCode.ROBOT_UNAVAILABLE
    assert robot.commands == []


def test_stale_telemetry_rejects_motion_command() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.STALE,
            motion=RobotMotionStatus.IDLE,
        )
    )
    control, _ = service(robot)
    with pytest.raises(ControlError) as caught:
        asyncio.run(control.execute(command(RobotCommandKind.HOME)))
    assert caught.value.code is ControlErrorCode.TELEMETRY_STALE


def test_managed_runtime_rejects_jog() -> None:
    robot = FakeRobotControl(observed=connected())
    control, runtime = service(robot)
    asyncio.run(runtime.mark_running(task_id="vision-task"))
    with pytest.raises(ControlError) as caught:
        asyncio.run(control.execute(command(RobotCommandKind.JOG, axis=JogAxis.Z, distance=-1.0)))
    assert caught.value.code is ControlErrorCode.RUNTIME_BUSY


def test_emergency_stop_bypasses_stale_and_busy_gates() -> None:
    robot = FakeRobotControl()
    control, runtime = service(robot)
    asyncio.run(runtime.mark_running(task_id="vision-task"))
    result = asyncio.run(control.execute(command(RobotCommandKind.EMERGENCY_STOP)))
    assert result.ok is True
    assert [item.kind for item in robot.commands] == [RobotCommandKind.EMERGENCY_STOP]


def test_sent_command_does_not_fabricate_observed_telemetry() -> None:
    observed = connected()
    robot = FakeRobotControl(observed=observed)
    control, _ = service(robot)
    asyncio.run(control.execute(command(RobotCommandKind.JOG, axis=JogAxis.X, distance=1.0)))
    assert asyncio.run(control.snapshot()) == observed


def test_non_allowlisted_command_and_invalid_jog_are_rejected_by_schema() -> None:
    with pytest.raises(ValidationError):
        RobotCommand(command_id="dice", kind="roll_dice")
    with pytest.raises(ValidationError):
        command(RobotCommandKind.JOG)


def test_gripper_open_uses_the_gripper_port_not_the_arm() -> None:
    robot = FakeRobotControl(observed=connected())
    gripper = FakeGripper()
    runtime = RuntimeStateStore()
    control = RobotControlService(runtime, robot, RobotControlPolicy(), gripper=gripper)
    result = asyncio.run(control.execute(command(RobotCommandKind.GRIPPER_OPEN)))
    assert result.ok is True
    assert gripper.calls == ["open"]
    assert robot.commands == []


def test_gripper_open_unwired_fails_closed() -> None:
    robot = FakeRobotControl(observed=connected())
    control, _ = service(robot)
    with pytest.raises(ControlError) as caught:
        asyncio.run(control.execute(command(RobotCommandKind.GRIPPER_OPEN)))
    assert caught.value.code is ControlErrorCode.COMMAND_FAILED
    assert "not wired" in caught.value.detail
    assert robot.commands == []


def test_gripper_open_rejects_while_a_task_runs() -> None:
    robot = FakeRobotControl(observed=connected())
    gripper = FakeGripper()
    runtime = RuntimeStateStore()
    control = RobotControlService(runtime, robot, RobotControlPolicy(), gripper=gripper)
    asyncio.run(runtime.mark_running(task_id="pick-1"))
    with pytest.raises(ControlError) as caught:
        asyncio.run(control.execute(command(RobotCommandKind.GRIPPER_OPEN)))
    assert caught.value.code is ControlErrorCode.RUNTIME_BUSY
    assert gripper.calls == []
    assert robot.commands == []


def test_gripper_open_still_releases_after_a_failed_task() -> None:
    robot = FakeRobotControl(observed=connected())
    gripper = FakeGripper()
    runtime = RuntimeStateStore()
    control = RobotControlService(runtime, robot, RobotControlPolicy(), gripper=gripper)
    asyncio.run(runtime.mark_failed(message="lift failed"))
    result = asyncio.run(control.execute(command(RobotCommandKind.GRIPPER_OPEN)))
    assert result.ok is True
    assert gripper.calls == ["open"]
    assert robot.commands == []


def test_gripper_open_rejects_stale_telemetry() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(link=RobotLinkStatus.STALE, motion=RobotMotionStatus.IDLE)
    )
    gripper = FakeGripper()
    runtime = RuntimeStateStore()
    control = RobotControlService(runtime, robot, RobotControlPolicy(), gripper=gripper)
    with pytest.raises(ControlError) as caught:
        asyncio.run(control.execute(command(RobotCommandKind.GRIPPER_OPEN)))
    assert caught.value.code is ControlErrorCode.TELEMETRY_STALE
    assert gripper.calls == []
