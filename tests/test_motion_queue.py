"""ADR 0002 decisions 3-5 — the motion slot and the two stop budgets.

The gates already in `RobotControlPolicy` read a snapshot and then act. Two
commands that arrive together can both read "idle, not moving" and both pass:
check-then-act, exactly the window `docs/operations/phase3-gate.md` warns about.
Seeing a 409 by pressing a button twice by hand is not evidence this window is
closed — the second press simply arrived after the first finished.

So the test that matters is the one where **both commands are in flight at the
same time**, and the rule the ADR states for it: "동시 JOG 2건 중 하나는 즉시
409 — 대기 후 성공은 실패로 간주."
"""

from __future__ import annotations

import asyncio
import functools

import pytest

from rokey_p2.api.app import CONTROL_HTTP, LIFECYCLE_HTTP
from rokey_p2.application.robot_control import (
    SERIALIZED_KINDS,
    ControlError,
    ControlErrorCode,
    MotionSlot,
    RobotControlPolicy,
    RobotControlService,
)
from rokey_p2.application.runtime_lifecycle import (
    RUNTIME_STOP_BUDGET_SECONDS,
    LifecycleCode,
    RuntimeLifecycle,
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
from rokey_p2.ports.robot import EMERGENCY_STOP_BUDGET_SECONDS, CommandResult


def asyncio_test(func):
    """Run an async test body on a fresh loop (no pytest-asyncio in this repo)."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


CONNECTED = RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE, revision=1)


class GatedRobotControl:
    """A robot whose motions stay in flight until the test releases them.

    Only `home`/`jog` are gated. `stop` and `emergency_stop` return at once,
    which is the behaviour the whole design rests on: a stop that had to queue
    behind the motion it is stopping would be no stop at all. Gating them here
    too would let a test pass by holding the fake rather than the slot.
    """

    def __init__(self, *, observed: RobotSnapshot = CONNECTED) -> None:
        self.observed = observed
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.commands: list[RobotCommand] = []

    async def snapshot(self) -> RobotSnapshot:
        return self.observed

    async def execute(self, command: RobotCommand) -> CommandResult:
        self.commands.append(command)
        if command.kind in SERIALIZED_KINDS:
            self.started.set()
            await self.release.wait()
        return CommandResult(True, f"{command.kind.value} done")


class SlowSafety:
    def __init__(self, *, delay: float, ok: bool = True) -> None:
        self.delay = delay
        self.ok = ok
        self.calls = 0

    async def emergency_stop(self) -> CommandResult:
        self.calls += 1
        await asyncio.sleep(self.delay)
        return CommandResult(self.ok, "stopped" if self.ok else "no stop path")


class SlowSupervisor:
    """Blocking `stop`, like a container that takes its time to come down."""

    def __init__(self, *, stop_delay: float) -> None:
        self.stop_delay = stop_delay
        self.calls: list[str] = []

    def is_managed_running(self, name: str) -> bool:
        self.calls.append(f"alive:{name}")
        return True

    def stop(self, name: str) -> CommandResult:
        self.calls.append(f"stop:{name}")
        import time

        time.sleep(self.stop_delay)
        return CommandResult(True, "worker stopped")


REFUSAL_DEADLINE = 0.5
"""How long a refusal may take before the test calls it a wait.

Bounded on purpose. Without the slot the second command would block on the
first one's gate forever, and an unbounded `await` would make a regression
*hang* CI instead of failing it — a hang reads as an infrastructure problem and
gets re-run, which is exactly the wrong response to a lost safety property.
"""


def jog(command_id: str) -> RobotCommand:
    return RobotCommand(
        command_id=command_id, kind=RobotCommandKind.JOG, axis=JogAxis.X, distance=1.0
    )


async def service(robot: GatedRobotControl) -> RobotControlService:
    runtime = RuntimeStateStore()
    return RobotControlService(runtime=runtime, robot=robot, policy=RobotControlPolicy())


class TestMotionSlot:
    def test_a_free_slot_is_taken_once(self):
        slot = MotionSlot()
        assert slot.acquire() is True
        assert slot.occupied is True

    def test_a_taken_slot_refuses_rather_than_queues(self):
        slot = MotionSlot()
        slot.acquire()
        assert slot.acquire() is False

    def test_release_frees_it_again(self):
        slot = MotionSlot()
        slot.acquire()
        slot.release()
        assert slot.acquire() is True

    def test_acquire_is_not_a_coroutine(self):
        # A coroutine would mean the second caller waits and then succeeds,
        # which the ADR counts as a failure. Keeping it sync is the contract.
        assert not asyncio.iscoroutinefunction(MotionSlot.acquire)

    def test_only_home_and_jog_take_the_slot(self):
        assert SERIALIZED_KINDS == {RobotCommandKind.HOME, RobotCommandKind.JOG}
        assert RobotCommandKind.STOP not in SERIALIZED_KINDS
        assert RobotCommandKind.EMERGENCY_STOP not in SERIALIZED_KINDS


class TestConcurrentMotionIsRefusedImmediately:
    @asyncio_test
    async def test_the_second_of_two_concurrent_jogs_is_refused_without_waiting(self):
        robot = GatedRobotControl()
        control = await service(robot)

        first = asyncio.create_task(control.execute(jog("j1")))
        await asyncio.wait_for(robot.started.wait(), 1.0)

        # The first is genuinely still in flight.
        assert not first.done()

        with pytest.raises(ControlError) as refused:
            await asyncio.wait_for(control.execute(jog("j2")), REFUSAL_DEADLINE)
        assert refused.value.code is ControlErrorCode.MOTION_IN_FLIGHT

        # And it was refused, not queued: the robot never saw it.
        assert [c.command_id for c in robot.commands] == ["j1"]

        robot.release.set()
        assert (await asyncio.wait_for(first, 1.0)).ok is True

    @asyncio_test
    async def test_waiting_then_succeeding_would_be_a_failure_so_it_returns_at_once(self):
        robot = GatedRobotControl()
        control = await service(robot)
        first = asyncio.create_task(control.execute(jog("j1")))
        await asyncio.wait_for(robot.started.wait(), 1.0)

        loop = asyncio.get_running_loop()
        started = loop.time()
        with pytest.raises(ControlError):
            await asyncio.wait_for(control.execute(jog("j2")), REFUSAL_DEADLINE)
        elapsed = loop.time() - started

        # No sleeping, no lock wait. The refusal is a return, not a timeout.
        assert elapsed < 0.05

        robot.release.set()
        await asyncio.wait_for(first, 1.0)

    @asyncio_test
    async def test_the_slot_is_free_again_after_the_first_finishes(self):
        robot = GatedRobotControl()
        control = await service(robot)
        first = asyncio.create_task(control.execute(jog("j1")))
        await asyncio.wait_for(robot.started.wait(), 1.0)
        robot.release.set()
        await asyncio.wait_for(first, 1.0)

        robot.release.set()
        assert (await control.execute(jog("j2"))).ok is True

    @asyncio_test
    async def test_a_failing_command_still_releases_the_slot(self):
        class FailingRobot(GatedRobotControl):
            async def execute(self, command: RobotCommand) -> CommandResult:
                return CommandResult(False, "equipment refused")

        robot = FailingRobot()
        control = await service(robot)
        with pytest.raises(ControlError) as first:
            await control.execute(jog("j1"))
        assert first.value.code is ControlErrorCode.COMMAND_FAILED

        # If the slot leaked, this would be MOTION_IN_FLIGHT instead.
        with pytest.raises(ControlError) as second:
            await control.execute(jog("j2"))
        assert second.value.code is ControlErrorCode.COMMAND_FAILED

    @asyncio_test
    async def test_a_rejected_command_does_not_hold_the_slot(self):
        robot = GatedRobotControl(observed=RobotSnapshot(link=RobotLinkStatus.STALE, revision=1))
        control = await service(robot)
        with pytest.raises(ControlError) as first:
            await control.execute(jog("j1"))
        assert first.value.code is ControlErrorCode.TELEMETRY_STALE

        with pytest.raises(ControlError) as second:
            await control.execute(jog("j2"))
        assert second.value.code is ControlErrorCode.TELEMETRY_STALE


class TestStopAndEstopBypassTheSlot:
    @asyncio_test
    async def test_stop_passes_while_a_jog_is_in_flight(self):
        # ADR 0003 decision 1: "stop 은 거절하지 않는다." A stop that waited for
        # the motion it is stopping would be pointless.
        robot = GatedRobotControl()
        control = await service(robot)
        jogging = asyncio.create_task(control.execute(jog("j1")))
        await asyncio.wait_for(robot.started.wait(), 1.0)

        robot.release.set()
        stop = await control.execute(RobotCommand(command_id="s1", kind=RobotCommandKind.STOP))
        assert stop.ok is True
        await asyncio.wait_for(jogging, 1.0)

    @asyncio_test
    async def test_emergency_stop_passes_while_a_jog_is_in_flight(self):
        robot = GatedRobotControl()
        control = await service(robot)
        jogging = asyncio.create_task(control.execute(jog("j1")))
        await asyncio.wait_for(robot.started.wait(), 1.0)

        stopped = await asyncio.wait_for(
            control.execute(RobotCommand(command_id="e1", kind=RobotCommandKind.EMERGENCY_STOP)),
            REFUSAL_DEADLINE,
        )
        assert stopped.ok is True
        robot.release.set()
        await asyncio.wait_for(jogging, 1.0)

    @asyncio_test
    async def test_many_blocking_jogs_do_not_keep_runtime_stop_from_entering(self):
        """ADR 0002 decision 4's row, at the layer where the slot lives.

        The refused jogs return immediately and hold nothing, and the one that
        is in flight holds a slot, not a thread. `RuntimeLifecycle.stop` runs on
        the same loop and must reach `emergency_stop` regardless.
        """

        robot = GatedRobotControl()
        control = await service(robot)
        in_flight = asyncio.create_task(control.execute(jog("j0")))
        await asyncio.wait_for(robot.started.wait(), 1.0)

        refused = 0
        for index in range(5):
            try:
                await asyncio.wait_for(control.execute(jog(f"j{index + 1}")), REFUSAL_DEADLINE)
            except ControlError as error:
                assert error.code is ControlErrorCode.MOTION_IN_FLIGHT
                refused += 1
        assert refused == 5

        state = RuntimeStateStore()
        await state.mark_running(task_id="vision-task")
        safety = SlowSafety(delay=0.0)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=safety,
            supervisor=SlowSupervisor(stop_delay=0.0),
            robot_mode_getter=lambda: True,
        )
        outcome = await asyncio.wait_for(lifecycle.stop(), 1.0)

        assert safety.calls == 1, "estop never entered while a motion was in flight"
        assert outcome.code is LifecycleCode.STOPPED

        robot.release.set()
        await asyncio.wait_for(in_flight, 1.0)


class TestTwoBudgetsNotOne:
    def test_the_budgets_are_the_adr_values_and_are_not_the_same_one(self):
        assert EMERGENCY_STOP_BUDGET_SECONDS == 2.0
        assert RUNTIME_STOP_BUDGET_SECONDS == 30.0
        assert RUNTIME_STOP_BUDGET_SECONDS > EMERGENCY_STOP_BUDGET_SECONDS

    @asyncio_test
    async def test_a_hanging_estop_times_out_at_its_own_budget(self, monkeypatch=None):
        state = RuntimeStateStore()
        await state.mark_running(task_id="vision-task")
        safety = SlowSafety(delay=60.0)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=safety,
            supervisor=SlowSupervisor(stop_delay=0.0),
            robot_mode_getter=lambda: True,
        )

        import rokey_p2.application.runtime_lifecycle as module

        original = module.EMERGENCY_STOP_BUDGET_SECONDS
        module.EMERGENCY_STOP_BUDGET_SECONDS = 0.02
        try:
            outcome = await asyncio.wait_for(lifecycle.stop(), 2.0)
        finally:
            module.EMERGENCY_STOP_BUDGET_SECONDS = original

        assert outcome.code is LifecycleCode.EMERGENCY_STOP_FAILED
        assert "exceeded" in outcome.message
        assert outcome.worker_stopped is False

    @asyncio_test
    async def test_a_timed_out_estop_does_not_publish_idle(self):
        state = RuntimeStateStore()
        await state.mark_running(task_id="vision-task")
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=SlowSafety(delay=60.0),
            supervisor=SlowSupervisor(stop_delay=0.0),
            robot_mode_getter=lambda: True,
        )

        import rokey_p2.application.runtime_lifecycle as module

        original = module.EMERGENCY_STOP_BUDGET_SECONDS
        module.EMERGENCY_STOP_BUDGET_SECONDS = 0.02
        try:
            await asyncio.wait_for(lifecycle.stop(), 2.0)
        finally:
            module.EMERGENCY_STOP_BUDGET_SECONDS = original

        # Idle is a claim the robot is safe. A stop that timed out cannot make it.
        assert (await state.snapshot()).status.value != "idle"

    @asyncio_test
    async def test_a_slow_worker_stop_is_not_reported_as_a_failed_emergency_stop(self):
        """The misclassification ADR 0002 decision 3 exists to prevent.

        The estop returned fine; the worker took longer than the estop budget.
        Reporting that as `emergency_stop_failed` sends the operator to the
        safety chain while the robot is already stopped.
        """

        state = RuntimeStateStore()
        await state.mark_running(task_id="vision-task")
        safety = SlowSafety(delay=0.0)
        supervisor = SlowSupervisor(stop_delay=EMERGENCY_STOP_BUDGET_SECONDS + 0.5)
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=safety,
            supervisor=supervisor,
            robot_mode_getter=lambda: True,
        )

        outcome = await asyncio.wait_for(lifecycle.stop(), RUNTIME_STOP_BUDGET_SECONDS)

        assert safety.calls == 1
        assert outcome.code is LifecycleCode.STOPPED
        assert outcome.code is not LifecycleCode.EMERGENCY_STOP_FAILED
        assert "stop:task" in supervisor.calls

    @asyncio_test
    async def test_a_sequence_past_its_budget_fails_instead_of_going_idle(self):
        state = RuntimeStateStore()
        await state.mark_running(task_id="vision-task")
        lifecycle = RuntimeLifecycle(
            state=state,
            robot=SlowSafety(delay=0.0),
            supervisor=SlowSupervisor(stop_delay=0.2),
            robot_mode_getter=lambda: True,
        )

        import rokey_p2.application.runtime_lifecycle as module

        original = module.RUNTIME_STOP_BUDGET_SECONDS
        module.RUNTIME_STOP_BUDGET_SECONDS = 0.02
        try:
            outcome = await asyncio.wait_for(lifecycle.stop(), 5.0)
        finally:
            module.RUNTIME_STOP_BUDGET_SECONDS = original

        assert outcome.code is LifecycleCode.STOP_TIMEOUT
        assert (await state.snapshot()).status.value != "idle"


class TestEveryOutcomeHasAnHttpStatus:
    """A missing entry is a 500, because both maps are direct lookups.

    This caught `STOP_TIMEOUT` being added to the enum and not to the map while
    this very change was being written.
    """

    def test_every_lifecycle_code_is_mapped(self):
        assert set(LIFECYCLE_HTTP) == set(LifecycleCode)

    def test_every_control_error_code_is_mapped(self):
        assert set(CONTROL_HTTP) == set(ControlErrorCode)

    def test_a_refused_concurrent_motion_is_a_409(self):
        assert CONTROL_HTTP[ControlErrorCode.MOTION_IN_FLIGHT] == 409

    def test_a_stop_that_ran_out_of_budget_is_not_a_success(self):
        assert LIFECYCLE_HTTP[LifecycleCode.STOP_TIMEOUT] >= 500


class TestCompletedIsNotStopped:
    """`home`'s completed arrives 82-116 ms **before** the joints move (#391, bag n=6).

    `move_home()` returns at once and `dsr.home()` reports completed off that
    return value, so `RobotControlService.execute`'s `finally` opens the motion
    slot while the arm has not started. At that instant the observation still
    reads `idle`, so `policy.validate`'s ROBOT_MOVING gate passes too.

    What the second command then makes the robot do is **unmeasured**: the
    driver's `_motion_lock` is released with `move_home()`'s return too, so a
    second `move_home`/`movej` reaches DSR while the first motion runs. Whether
    the trajectory is replaced, queued, or refused is not in this repository and
    not in any bag. This test does not answer that, and neither does the ADR.

    This test states the hole as it is today rather than the guarantee we want.
    It fails the day someone makes `home` wait for arrival — and that is the
    point: the change should be deliberate, and ADR 0003 decision 2 records why
    it is not made yet (home has no arrival test and the repo has no home
    target angles).
    """

    class ReportsBeforeItMoves:
        """The real `home` path: a result now, motion later, `idle` throughout."""

        def __init__(self) -> None:
            self.commands: list[RobotCommand] = []

        async def snapshot(self) -> RobotSnapshot:
            return CONNECTED  # the arm has not started, so nothing reads MOVING

        async def execute(self, command: RobotCommand) -> CommandResult:
            self.commands.append(command)
            return CommandResult(True, "move_home completed")

    @asyncio_test
    async def test_a_second_home_sent_on_completed_is_accepted_not_refused(self):
        robot = self.ReportsBeforeItMoves()
        service = RobotControlService(
            runtime=RuntimeStateStore(),
            robot=robot,
            policy=RobotControlPolicy(),
        )
        home = RobotCommand(kind=RobotCommandKind.HOME, command_id="home-1")

        first = await service.execute(home)
        second = await service.execute(
            RobotCommand(kind=RobotCommandKind.HOME, command_id="home-2")
        )

        assert first.ok and second.ok
        assert len(robot.commands) == 2, (
            "both reached the robot: the slot was free and motion read idle, "
            "because 'completed' does not mean the first motion finished"
        )
        assert service.motion_slot.occupied is False
