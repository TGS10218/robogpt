"""Framework-neutral safe stop lifecycle generalized from ROKEY P1."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.ports.robot import (
    EMERGENCY_STOP_BUDGET_SECONDS,
    ProcessSupervisor,
    RobotSafety,
)

RUNTIME_STOP_BUDGET_SECONDS = 30.0
"""ADR 0002 decision 3. The whole safe-stop sequence, not the estop step.

Kept separate from `EMERGENCY_STOP_BUDGET_SECONDS` on purpose: stopping a
worker process can legitimately take longer than two seconds, and folding
the two budgets together would report a slow container stop as a failed
emergency stop — the one diagnosis that sends an operator to the wrong
part of the system while the robot is already stopped.
"""


@dataclass(frozen=True, slots=True)
class LifecycleOutcome:
    code: "LifecycleCode"
    message: str
    worker_stopped: bool
    task_id: str | None = None
    step: int | None = None

    @property
    def ok(self) -> bool:
        return self.code in {LifecycleCode.STOPPED, LifecycleCode.ALREADY_IDLE}


class LifecycleCode(StrEnum):
    STOPPED = "stopped"
    ALREADY_IDLE = "already_idle"
    STOP_TIMEOUT = "stop_timeout"
    EMERGENCY_STOP_FAILED = "emergency_stop_failed"
    UNMANAGED_WORKER = "unmanaged_worker"
    WORKER_STOP_FAILED = "worker_stop_failed"


class RuntimeLifecycle:
    """Stop robot work without releasing the state lock before it is safe."""

    def __init__(
        self,
        *,
        state: RuntimeStateStore,
        robot: RobotSafety,
        supervisor: ProcessSupervisor,
        robot_mode_getter: Callable[[], bool],
        worker_name: str = "task",
        perception_supervisor: ProcessSupervisor | None = None,
        perception_name: str | None = None,
    ) -> None:
        self._state = state
        self._robot = robot
        self._supervisor = supervisor
        self._robot_mode_getter = robot_mode_getter
        self._worker_name = worker_name
        # The worker `stop` cancels and the worker a click needs to be *up* are
        # not the same process. Until 09-10 they were both `vision`, so every
        # 「런타임 중지」 took perception down (socket-proxy log: 14:31, 15:21)
        # and the next click answered "perception_stopped". Callers that do not
        # split them keep the old behaviour.
        self._perception = (
            perception_supervisor if perception_supervisor is not None else supervisor
        )
        self._perception_name = perception_name if perception_name is not None else worker_name
        self._stop_lock = asyncio.Lock()

    async def perception_running(self) -> bool:
        """Is the managed worker up right now.

        `stop` takes this same reading before it stops the worker; a caller that
        is about to *start* something needs it too. 09-09: a safe stop leaves
        `vision` down by design (`MANAGED_WORKER`), and the next grasp request
        then reported "no feasible grasp candidate" - true, but about the wrong
        thing, because nothing was looking. Hours went into the grasp planner
        for a stopped container.

        Not a restart. Reviving the worker the stop deliberately stopped would
        make "stopped" mean nothing; the caller refuses instead and says which
        state it found.

        This reads the *perception* worker (`perception_supervisor`), which may
        differ from the worker `stop` cancels. In `main_ros` the stop target is
        the in-process pick-and-place run and perception is the `vision`
        container; a stop no longer takes perception down, so this probe now
        catches only a container someone stopped by hand.
        """

        return await asyncio.to_thread(
            self._perception.is_managed_running,
            self._perception_name,
        )

    async def stop(self) -> LifecycleOutcome:
        """Preserve P1 order: emergency stop, worker check/stop, then idle.

        Two budgets, never one. The estop step gets
        `EMERGENCY_STOP_BUDGET_SECONDS`; the whole sequence gets
        `RUNTIME_STOP_BUDGET_SECONDS`. A sequence that runs past its budget does
        not fall through to idle — the robot's state is unknown at that point,
        and idle is a claim that it is safe.
        """

        async with self._stop_lock:
            try:
                return await asyncio.wait_for(self._stop_sequence(), RUNTIME_STOP_BUDGET_SECONDS)
            except TimeoutError:
                message = f"safe stop did not finish within {RUNTIME_STOP_BUDGET_SECONDS}s"
                await self._state.mark_failed(message=message)
                return LifecycleOutcome(
                    code=LifecycleCode.STOP_TIMEOUT,
                    message=message,
                    worker_stopped=False,
                )

    async def _stop_sequence(self) -> LifecycleOutcome:
        previous = await self._state.snapshot()
        if previous.status is RuntimeStatus.IDLE:
            return LifecycleOutcome(
                code=LifecycleCode.ALREADY_IDLE,
                message="already idle",
                worker_stopped=False,
            )

        robot_mode = self._robot_mode_getter()
        if robot_mode:
            try:
                stopped = await asyncio.wait_for(
                    self._robot.emergency_stop(), EMERGENCY_STOP_BUDGET_SECONDS
                )
            except TimeoutError:
                return LifecycleOutcome(
                    code=LifecycleCode.EMERGENCY_STOP_FAILED,
                    message=(f"emergency stop exceeded {EMERGENCY_STOP_BUDGET_SECONDS}s"),
                    worker_stopped=False,
                )
            if not stopped.ok:
                return LifecycleOutcome(
                    code=LifecycleCode.EMERGENCY_STOP_FAILED,
                    message=stopped.message,
                    worker_stopped=False,
                )

            managed = await asyncio.to_thread(
                self._supervisor.is_managed_running,
                self._worker_name,
            )
            if not managed:
                return LifecycleOutcome(
                    code=LifecycleCode.UNMANAGED_WORKER,
                    message="worker is not managed by this server",
                    worker_stopped=False,
                )

            await self._state.mark_stopping(message="robot stopped; stopping worker")
            worker = await asyncio.to_thread(
                self._supervisor.stop,
                self._worker_name,
            )
            if not worker.ok:
                await self._state.mark_failed(message=worker.message)
                return LifecycleOutcome(
                    code=LifecycleCode.WORKER_STOP_FAILED,
                    message=worker.message,
                    worker_stopped=False,
                )

        idle = await self._state.mark_idle(message="safe stop complete")
        return LifecycleOutcome(
            code=LifecycleCode.STOPPED,
            message=idle.message,
            worker_stopped=robot_mode,
            task_id=idle.task_id,
            step=idle.step,
        )
