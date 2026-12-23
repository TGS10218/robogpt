"""Ports required for object delivery orchestration (Track D)."""

from typing import Protocol

from rokey_p2.domain.delivery import DeliveryTargetPose, PersonLocation


class DeliveryRobotControlPort(Protocol):
    """Port for controlling robot joints, Cartesian moves, gripper, and reading force."""

    async def move_joint(
        self,
        target_deg: tuple[float, float, float, float, float, float],
        *,
        speed_ratio: float = 0.2,
        timeout_ms: int = 10000,
    ) -> bool: ...

    async def move_line(
        self,
        position_m: tuple[float, float, float],
        orientation_xyzw: tuple[float, float, float, float],
        *,
        speed_ratio: float = 0.2,
        timeout_ms: int = 10000,
    ) -> bool: ...

    async def read_tool_force(self) -> tuple[float, float, float, float, float, float] | None: ...

    async def control_gripper(self, *, open_gripper: bool) -> bool: ...

    async def move_home(self) -> bool: ...


class DeliveryPersonVisionPort(Protocol):
    """Port for detecting upper torso and returning 3D location in base_link frame."""

    async def detect_person(self, *, timeout_s: float = 5.0) -> PersonLocation | None: ...


class DeliveryGraspPlannerPort(Protocol):
    """Port for planning delivery grasp (avoiding human zone, tool +Y aligned)."""

    async def plan_grasp(self, target_item: str) -> DeliveryTargetPose | None: ...
