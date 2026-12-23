import asyncio

from rokey_p2.adapters.fake import FakeProcessSupervisor, FakeRobotSafety
from rokey_p2.application.runtime_lifecycle import LifecycleCode, RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.ports.robot import CommandResult


async def running_state() -> RuntimeStateStore:
    state = RuntimeStateStore()
    await state.mark_running(task_id="task-007", step=3)
    return state


def test_robot_stop_keeps_p1_safety_order_and_step() -> None:
    async def scenario():
        state = await running_state()
        robot = FakeRobotSafety()
        supervisor = FakeProcessSupervisor(running=True)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=robot,
            supervisor=supervisor,
            robot_mode_getter=lambda: True,
        )
        outcome = await lifecycle.stop()
        return outcome, await state.snapshot(), robot, supervisor

    outcome, snapshot, robot, supervisor = asyncio.run(scenario())
    assert outcome.code is LifecycleCode.STOPPED
    assert robot.calls == 1
    assert supervisor.calls == ["alive:task", "stop:task"]
    assert snapshot.status is RuntimeStatus.IDLE
    assert snapshot.task_id == "task-007"
    assert snapshot.step == 3


def test_emergency_stop_failure_does_not_publish_idle() -> None:
    async def scenario():
        state = await running_state()
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(CommandResult(False, "qstop failed")),
            supervisor=FakeProcessSupervisor(running=True),
            robot_mode_getter=lambda: True,
        )
        outcome = await lifecycle.stop()
        return outcome, await state.snapshot()

    outcome, snapshot = asyncio.run(scenario())
    assert outcome.code is LifecycleCode.EMERGENCY_STOP_FAILED
    assert snapshot.status is RuntimeStatus.RUNNING


def test_unmanaged_worker_does_not_release_runtime_lock() -> None:
    async def scenario():
        state = await running_state()
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(running=False),
            robot_mode_getter=lambda: True,
        )
        outcome = await lifecycle.stop()
        return outcome, await state.snapshot()

    outcome, snapshot = asyncio.run(scenario())
    assert outcome.code is LifecycleCode.UNMANAGED_WORKER
    assert snapshot.status is RuntimeStatus.RUNNING


def test_worker_stop_failure_is_explicitly_failed_not_idle() -> None:
    async def scenario():
        state = await running_state()
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(
                running=True,
                stop_result=CommandResult(False, "worker stop failed"),
            ),
            robot_mode_getter=lambda: True,
        )
        outcome = await lifecycle.stop()
        return outcome, await state.snapshot()

    outcome, snapshot = asyncio.run(scenario())
    assert outcome.code is LifecycleCode.WORKER_STOP_FAILED
    assert snapshot.status is RuntimeStatus.FAILED


def test_perception_probe_is_not_the_stop_target() -> None:
    """The worker `stop` cancels and the worker a click needs up are different.

    Until 09-10 both were the `vision` container, so every stop took perception
    down. With a separate perception supervisor the stop sequence still runs
    estop → worker check → worker stop → idle against the task runner, and the
    perception probe reads the other process.
    """

    async def scenario():
        state = await running_state()
        robot = FakeRobotSafety()
        runner = FakeProcessSupervisor(running=True)
        perception = FakeProcessSupervisor(running=False)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=robot,
            supervisor=runner,
            robot_mode_getter=lambda: True,
            worker_name="pick_and_place",
            perception_supervisor=perception,
            perception_name="vision",
        )
        alive_before = await lifecycle.perception_running()
        outcome = await lifecycle.stop()
        return alive_before, outcome, await state.snapshot(), runner, perception

    alive_before, outcome, snapshot, runner, perception = asyncio.run(scenario())
    assert alive_before is False
    assert outcome.code is LifecycleCode.STOPPED
    assert snapshot.status is RuntimeStatus.IDLE
    assert runner.calls == ["alive:pick_and_place", "stop:pick_and_place"]
    assert perception.calls == ["alive:vision"]  # probed, never stopped


def test_perception_probe_defaults_to_the_stop_target() -> None:
    async def scenario():
        state = await running_state()
        supervisor = FakeProcessSupervisor(running=True)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=supervisor,
            robot_mode_getter=lambda: True,
        )
        alive = await lifecycle.perception_running()
        return alive, supervisor

    alive, supervisor = asyncio.run(scenario())
    assert alive is True
    assert supervisor.calls == ["alive:task"]


def test_non_robot_task_stops_without_robot_or_supervisor() -> None:
    async def scenario():
        state = await running_state()
        robot = FakeRobotSafety()
        supervisor = FakeProcessSupervisor(running=False)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=robot,
            supervisor=supervisor,
            robot_mode_getter=lambda: False,
        )
        outcome = await lifecycle.stop()
        return outcome, await state.snapshot(), robot, supervisor

    outcome, snapshot, robot, supervisor = asyncio.run(scenario())
    assert outcome.code is LifecycleCode.STOPPED
    assert snapshot.status is RuntimeStatus.IDLE
    assert robot.calls == 0
    assert supervisor.calls == []
