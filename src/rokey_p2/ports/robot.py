"""Robot safety and managed-process contracts inherited from the P1 runtime."""

from dataclasses import dataclass
from typing import Protocol

from rokey_p2.domain.robot import RobotCommand, RobotSnapshot


@dataclass(frozen=True, slots=True)
class CommandResult:
    ok: bool
    message: str


EMERGENCY_STOP_BUDGET_SECONDS = 2.0
"""ADR 0002 decision 3. The `RobotSafety` contract, not one adapter's detail.

Service wait and response wait share this budget; it is not per step. The
application enforces it on whatever implementation is wired, so a hanging
adapter cannot make a stop request wait forever. It is deliberately separate
from the motion timeout — a stop that shares a budget with a motion is a stop
that a slow motion can spend.
"""


class RobotSafety(Protocol):
    async def emergency_stop(self) -> CommandResult: ...


class RobotControl(Protocol):
    async def snapshot(self) -> RobotSnapshot: ...

    async def execute(self, command: RobotCommand) -> CommandResult: ...


class ProcessSupervisor(Protocol):
    """Deliberately sync (ADR 0002 decision 2).

    The supervisor is not rclpy, and ``RuntimeLifecycle.stop`` calls it only
    after ``emergency_stop`` has already returned. With the dedicated estop lane
    of decision 4, its ``to_thread`` slot cannot starve an estop, so making it
    awaitable would change ports, fakes and tests for no safety gain.
    """

    def is_managed_running(self, name: str) -> bool: ...

    def stop(self, name: str) -> CommandResult: ...


class ContainerPower(Protocol):
    """Start/stop one named compose container. Not a host ``ros2 launch``.

    ``container_state`` must distinguish missing from stopped. A 404 that
    reads as "stopped" would let POST on try to start a stack that is not
    this server's to start.
    """

    def container_state(self, name: str) -> str: ...

    def start(self, name: str) -> CommandResult: ...

    def stop(self, name: str) -> CommandResult: ...
