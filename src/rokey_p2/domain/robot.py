"""Provider-neutral robot telemetry and command contracts."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field, model_validator

from rokey_p2.domain.models import FrozenModel


class RobotLinkStatus(StrEnum):
    DISCONNECTED = "disconnected"
    CONNECTED = "connected"
    STALE = "stale"
    ERROR = "error"


class RobotMotionStatus(StrEnum):
    UNKNOWN = "unknown"
    IDLE = "idle"
    MOVING = "moving"
    STOPPED = "stopped"


class RobotCommandKind(StrEnum):
    HOME = "home"
    JOG = "jog"
    STOP = "stop"
    # HTTP only. Dispatched to Gripper.open() / GripperCommand.srv MODE_OPEN.
    # Not a RobotCommand.msg KIND_* and never published on /rokey/robot/command.
    GRIPPER_OPEN = "gripper_open"
    EMERGENCY_STOP = "emergency_stop"


class JogAxis(StrEnum):
    X = "x"
    Y = "y"
    Z = "z"
    RX = "rx"
    RY = "ry"
    RZ = "rz"


SixAxis = tuple[float, float, float, float, float, float]


class RobotSnapshot(FrozenModel):
    """Observed robot state; never inferred from the last sent command."""

    link: RobotLinkStatus = RobotLinkStatus.DISCONNECTED
    motion: RobotMotionStatus = RobotMotionStatus.UNKNOWN
    robot_state: int | None = Field(default=None, ge=0, le=15)
    tcp_mm_deg: SixAxis | None = None
    joints_deg: SixAxis | None = None
    observed_at: datetime | None = None
    revision: int = Field(default=0, ge=0)
    detail: str = Field(default="", max_length=1_000)


class RobotCommand(FrozenModel):
    """Small allowlisted command schema; arbitrary scripts are intentionally absent."""

    command_id: str = Field(min_length=1, max_length=128)
    kind: RobotCommandKind
    axis: JogAxis | None = None
    distance: float | None = Field(default=None, ge=-10.0, le=10.0)
    speed_ratio: float = Field(default=0.2, ge=0.05, le=0.5)

    @model_validator(mode="after")
    def validate_shape(self) -> "RobotCommand":
        if self.kind is RobotCommandKind.JOG:
            if self.axis is None or self.distance in {None, 0.0}:
                raise ValueError("jog requires an axis and a non-zero distance")
        elif self.axis is not None or self.distance is not None:
            raise ValueError("axis and distance are allowed only for jog")
        return self
