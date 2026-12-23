"""Web robot-control policy and orchestration."""

from dataclasses import dataclass, field
from enum import StrEnum

from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.domain.robot import (
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.ports.pick_and_place import Gripper
from rokey_p2.ports.robot import CommandResult, RobotControl


class ControlErrorCode(StrEnum):
    ROBOT_UNAVAILABLE = "robot_unavailable"
    TELEMETRY_STALE = "telemetry_stale"
    RUNTIME_BUSY = "runtime_busy"
    ROBOT_MOVING = "robot_moving"
    COMMAND_FAILED = "command_failed"
    MOTION_IN_FLIGHT = "motion_in_flight"


class ControlError(RuntimeError):
    def __init__(self, code: ControlErrorCode, message: str) -> None:
        self.code = code
        self.detail = message
        super().__init__(f"{code.value}: {message}")


SERIALIZED_KINDS = frozenset({RobotCommandKind.HOME, RobotCommandKind.JOG})
"""Kinds that take the motion slot.

ADR 0003 decision 1: "거절은 두 번째 `home`/`jog`만이며, `stop`은 거절하지
않는다." A stop that had to wait for the motion it is stopping would be useless,
and `emergency_stop` has its own lane entirely (ADR 0002 decision 4).
"""


class MotionSlot:
    """One in-flight motion, or none. ADR 0002 decision 5's `maxsize=1` queue.

    Not an `asyncio.Lock`: acquiring one is a coroutine, so a second caller
    would *wait* for the first and then succeed. The ADR's own test row calls
    that a failure — "대기 후 성공은 실패로 간주" — because a queued jog runs
    after the operator has stopped watching for it.

    Not an `asyncio.Queue(maxsize=1)` either: this is a slot, not a buffer, and
    pairing `put_nowait` with `get_nowait` invites a double release that would
    silently widen the queue to two.

    Correctness rests on there being **no await between the check and the set**.
    The event loop cannot switch tasks inside `acquire`, so two coroutines
    cannot both observe a free slot.
    """

    __slots__ = ("_occupied",)

    def __init__(self) -> None:
        self._occupied = False

    @property
    def occupied(self) -> bool:
        return self._occupied

    def acquire(self) -> bool:
        """Take the slot, or return False at once. Never waits."""

        if self._occupied:
            return False
        self._occupied = True
        return True

    def release(self) -> None:
        self._occupied = False


@dataclass(frozen=True, slots=True)
class RobotControlPolicy:
    """Allow only explicit commands under observed safe state."""

    def validate(
        self,
        command: RobotCommand,
        *,
        robot: RobotSnapshot,
        runtime_status: RuntimeStatus,
    ) -> None:
        if command.kind is RobotCommandKind.EMERGENCY_STOP:
            return
        if robot.link is RobotLinkStatus.STALE:
            raise ControlError(ControlErrorCode.TELEMETRY_STALE, "robot telemetry is stale")
        if robot.link is not RobotLinkStatus.CONNECTED:
            raise ControlError(ControlErrorCode.ROBOT_UNAVAILABLE, "robot is not connected")
        if command.kind is RobotCommandKind.GRIPPER_OPEN:
            # Release is not arm motion. Block only while a managed pick is
            # still driving the gripper; FAILED/IDLE must still be able to drop.
            if runtime_status is RuntimeStatus.RUNNING:
                raise ControlError(ControlErrorCode.RUNTIME_BUSY, "a managed task is active")
            return
        if command.kind in {RobotCommandKind.HOME, RobotCommandKind.JOG}:
            if runtime_status is not RuntimeStatus.IDLE:
                raise ControlError(ControlErrorCode.RUNTIME_BUSY, "a managed task is active")
            if robot.motion is RobotMotionStatus.MOVING:
                raise ControlError(ControlErrorCode.ROBOT_MOVING, "robot is already moving")


@dataclass(slots=True)
class RobotControlService:
    runtime: RuntimeStateStore
    robot: RobotControl
    policy: RobotControlPolicy
    motion_slot: MotionSlot = field(default_factory=MotionSlot)
    gripper: Gripper | None = None

    async def snapshot(self) -> RobotSnapshot:
        return await self.robot.snapshot()

    async def execute(self, command: RobotCommand) -> CommandResult:
        if command.kind not in SERIALIZED_KINDS:
            return await self._dispatch(command)
        if not self.motion_slot.acquire():
            # Immediately, without waiting. The gates in `validate` read a
            # snapshot and can both pass for two commands that arrive together;
            # this slot is what actually keeps one motion in flight.
            raise ControlError(
                ControlErrorCode.MOTION_IN_FLIGHT,
                "another motion command is already in flight",
            )
        try:
            return await self._dispatch(command)
        finally:
            self.motion_slot.release()

    async def _dispatch(self, command: RobotCommand) -> CommandResult:
        runtime = await self.runtime.snapshot()
        robot = await self.snapshot()
        self.policy.validate(command, robot=robot, runtime_status=runtime.status)
        if command.kind is RobotCommandKind.GRIPPER_OPEN:
            result = await self._open_gripper()
        else:
            result = await self.robot.execute(command)
        if not result.ok:
            raise ControlError(ControlErrorCode.COMMAND_FAILED, result.message)
        return result

    async def _open_gripper(self) -> CommandResult:
        """RG2 open via the gripper port. Never published on the arm command topic."""

        gripper = self.gripper
        if gripper is None:
            return CommandResult(False, "gripper is not wired")
        opened = await gripper.open()
        return CommandResult(opened.ok, opened.message or "gripper opened")
