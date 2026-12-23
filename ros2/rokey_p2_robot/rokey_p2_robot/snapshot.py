"""Map a DSR observation onto RobotSnapshot fields. No rclpy.

Telemetry is what the driver read, never a command we just sent. A missing
pose stays missing: ROS fixed arrays cannot express absence, so the `has_*`
flags are the contract. Zeros in those arrays are not a home pose.

`observed_at` is the time of that DSR read, as `(sec, nanosec)` ROS time.
It is not the publish time. Stamp 0 (None here) is not an observation time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

LINK_DISCONNECTED = "disconnected"
LINK_CONNECTED = "connected"
LINK_ERROR = "error"

MOTION_UNKNOWN = "unknown"
MOTION_IDLE = "idle"
MOTION_MOVING = "moving"
MOTION_STOPPED = "stopped"

_SIX = 6
# GetRobotState.srv numbering. 0 is a real state (INITIALIZING), so absence has
# to be carried by the has_robot_state flag, not by a magic number.
ROBOT_STATE_MIN = 0
ROBOT_STATE_MAX = 15


def robot_state_or_none(value: object) -> int | None:
    """A controller state in 0..15, or absence. Out-of-range is absence.

    The gate takes `int` only. `"3"`, `3.0` and `3.5` all survive `int()` and
    none of them is a value the controller reported. `bool` is an `int`
    subclass, so it has to be turned away by name.
    """

    if not isinstance(value, int) or isinstance(value, bool):
        return None
    try:
        state = int(value)
    except (TypeError, ValueError, OverflowError):
        # A plain int cannot reach this; an int subclass overriding __int__
        # can. inf raises OverflowError, not ValueError, and letting either
        # out would take the whole snapshot down with one bad state.
        return None
    if not ROBOT_STATE_MIN <= state <= ROBOT_STATE_MAX:
        return None
    return state


def six_axis_or_none(values: object) -> tuple[float, ...] | None:
    """Exactly six finite numbers, or absence. Wrong length is absence."""

    if values is None:
        return None
    try:
        axes = tuple(float(value) for value in values)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        # An int too large for a float raises OverflowError, not ValueError.
        # Letting it out would drop the whole snapshot over one bad axis.
        return None
    if len(axes) != _SIX:
        return None
    if not all(math.isfinite(axis) for axis in axes):
        # The first line of this docstring already said finite. inf and nan
        # ride a float64 fine, so nothing upstream stops them: a pose the
        # robot never held must read as absence, not as a number.
        return None
    return axes


@dataclass(frozen=True, slots=True)
class Observation:
    """One read from the equipment. The cache is the only place this becomes a snapshot."""

    connected: bool
    motion: str = MOTION_UNKNOWN
    robot_state: int | None = None
    tcp_mm_deg: tuple[float, ...] | None = None
    joints_deg: tuple[float, ...] | None = None
    detail: str = ""
    error: bool = False
    observed_at: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class SnapshotFields:
    link: str
    motion: str
    has_robot_state: bool
    robot_state: int | None
    has_tcp: bool
    tcp_mm_deg: tuple[float, ...] | None
    has_joints: bool
    joints_deg: tuple[float, ...] | None
    revision: int
    detail: str
    observed_at: tuple[int, int] | None = None


def disconnected_snapshot(*, revision: int = 0, detail: str = "") -> SnapshotFields:
    return SnapshotFields(
        link=LINK_DISCONNECTED,
        motion=MOTION_UNKNOWN,
        has_robot_state=False,
        robot_state=None,
        has_tcp=False,
        tcp_mm_deg=None,
        has_joints=False,
        joints_deg=None,
        revision=revision,
        detail=detail,
        observed_at=None,
    )


class ObservationCache:
    """Last published snapshot. `apply` is the only writer; commands are not."""

    def __init__(self) -> None:
        self._current = disconnected_snapshot()

    @property
    def current(self) -> SnapshotFields:
        return self._current

    def apply(self, observation: Observation) -> SnapshotFields:
        tcp = six_axis_or_none(observation.tcp_mm_deg)
        joints = six_axis_or_none(observation.joints_deg)
        if observation.error:
            link = LINK_ERROR
        elif observation.connected:
            link = LINK_CONNECTED
        else:
            link = LINK_DISCONNECTED
        motion = observation.motion if observation.motion else MOTION_UNKNOWN
        state = robot_state_or_none(observation.robot_state)
        self._current = SnapshotFields(
            link=link,
            motion=motion,
            has_robot_state=state is not None,
            robot_state=state,
            has_tcp=tcp is not None,
            tcp_mm_deg=tcp,
            has_joints=joints is not None,
            joints_deg=joints,
            revision=self._current.revision + 1,
            detail=observation.detail[:1_000],
            observed_at=observation.observed_at,
        )
        return self._current


def take_snapshot(
    cache: ObservationCache,
    observation: Observation | None,
    *,
    observed_at: tuple[int, int] | None,
) -> SnapshotFields | None:
    """Apply a DSR read, or skip when the driver could not observe.

    `None` means the motion lock was busy (or equivalent): there is no new
    equipment sample. Returning `None` tells the node not to publish and not
    to restamp the last pose as if it were just read.
    """

    if observation is None:
        return None
    return cache.apply(replace(observation, observed_at=observed_at))
