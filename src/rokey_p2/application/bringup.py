"""Host-or-compose driver stack as a web control, not a RobotCommandKind.

Observation is the robot snapshot. The last POST is never the displayed
state. Start/stop only the compose container named ``robot-driver``; a
host ``ros2 launch`` is not a process this plane may SIGTERM (09-07).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import StrEnum

from pydantic import Field

from rokey_p2.application.robot_control import RobotControlService
from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.domain.models import FrozenModel
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus
from rokey_p2.ports.robot import CommandResult, ContainerPower

BRINGUP_CONTAINER = "robot-driver"


class BringupAction(StrEnum):
    ON = "on"
    OFF = "off"


class BringupErrorCode(StrEnum):
    NOT_MANAGED = "bringup_not_managed"
    HOST_OWNED = "bringup_host_owned"
    ALREADY_UP = "bringup_already_up"
    ALREADY_DOWN = "bringup_already_down"
    RUNTIME_BUSY = "runtime_busy"
    ROBOT_MOVING = "robot_moving"
    COMMAND_FAILED = "bringup_failed"


class UnmanagedContainerPower:
    """Default when no compose robot-driver is wired. GET still observes the snapshot."""

    def container_state(self, name: str) -> str:
        del name
        return "missing"

    def start(self, name: str) -> CommandResult:
        return CommandResult(False, f"no such container: {name}")

    def stop(self, name: str) -> CommandResult:
        return CommandResult(False, f"no such container: {name}")


class BringupError(Exception):
    def __init__(self, code: BringupErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class BringupSnapshot(FrozenModel):
    """Observed driver stack. ``running`` is the robot link, not last POST."""

    running: bool
    managed: bool
    container_running: bool | None = None
    detail: str = Field(default="", max_length=1_000)


@dataclass(slots=True)
class BringupService:
    control: RobotControlService
    runtime: RuntimeStateStore
    power: ContainerPower
    container_name: str = BRINGUP_CONTAINER

    async def snapshot(self) -> BringupSnapshot:
        robot = await self.control.snapshot()
        observed = robot.link is RobotLinkStatus.CONNECTED
        state = await asyncio.to_thread(self.power.container_state, self.container_name)
        if state == "missing":
            detail = (
                "host bringup is answering"
                if observed
                else "no compose robot-driver container; host launch is not web-managed"
            )
            return BringupSnapshot(
                running=observed,
                managed=False,
                container_running=None,
                detail=detail,
            )
        container_running = state == "running"
        return BringupSnapshot(
            running=observed,
            managed=True,
            container_running=container_running,
            detail=(
                "compose robot-driver is running"
                if container_running
                else "compose robot-driver is stopped"
            ),
        )

    async def apply(self, action: BringupAction) -> CommandResult:
        robot = await self.control.snapshot()
        runtime = await self.runtime.snapshot()
        state = await asyncio.to_thread(self.power.container_state, self.container_name)
        if state == "missing":
            if robot.link is RobotLinkStatus.CONNECTED:
                raise BringupError(
                    BringupErrorCode.HOST_OWNED,
                    "the driver stack is a host launch; the web plane cannot start or stop it",
                )
            raise BringupError(
                BringupErrorCode.NOT_MANAGED,
                "no compose robot-driver container; bringup stays on the master PC",
            )
        if action is BringupAction.ON:
            return await self._start(
                robot_link=robot.link, runtime_status=runtime.status, state=state
            )
        return await self._stop(
            motion=robot.motion,
            runtime_status=runtime.status,
            state=state,
        )

    async def _start(
        self,
        *,
        robot_link: RobotLinkStatus,
        runtime_status: RuntimeStatus,
        state: str,
    ) -> CommandResult:
        if robot_link is RobotLinkStatus.CONNECTED:
            raise BringupError(
                BringupErrorCode.ALREADY_UP,
                "a driver stack is already answering; a second bringup is refused",
            )
        if runtime_status is RuntimeStatus.RUNNING:
            raise BringupError(BringupErrorCode.RUNTIME_BUSY, "a managed task is active")
        if state == "running":
            raise BringupError(
                BringupErrorCode.ALREADY_UP, "compose robot-driver is already running"
            )
        result = await asyncio.to_thread(self.power.start, self.container_name)
        if not result.ok:
            raise BringupError(BringupErrorCode.COMMAND_FAILED, result.message)
        return result

    async def _stop(
        self,
        *,
        motion: RobotMotionStatus,
        runtime_status: RuntimeStatus,
        state: str,
    ) -> CommandResult:
        if runtime_status is RuntimeStatus.RUNNING:
            raise BringupError(
                BringupErrorCode.RUNTIME_BUSY,
                "stop the managed task first; killing bringup under a grasp is refused",
            )
        if motion is RobotMotionStatus.MOVING:
            raise BringupError(
                BringupErrorCode.ROBOT_MOVING,
                "the arm is moving; use POST /api/runtime/stop, not bringup off",
            )
        if state != "running":
            raise BringupError(
                BringupErrorCode.ALREADY_DOWN, "compose robot-driver is already stopped"
            )
        result = await asyncio.to_thread(self.power.stop, self.container_name)
        if not result.ok:
            raise BringupError(BringupErrorCode.COMMAND_FAILED, result.message)
        return result
