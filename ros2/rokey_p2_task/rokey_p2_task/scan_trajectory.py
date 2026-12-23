"""Four-corner workspace scan in ``base_link``. No rclpy.

The rectangle is P1 (xmin, ymin) → P2 (xmax, ymin) → P3 (xmax, ymax) →
P4 (xmin, ymax) at ``Z_scan = table_z + SCAN_CLEARANCE_M``. Tool Z stays
world-down so the eye-in-hand camera looks at the table.

``MoveLine.srv`` has no blend radius (ADR 0005 W3: success is a stopped
arm). Corners therefore settle. Speed 0.4 is the fast end of the locked
0.05–0.5 band; 0.6 would be refused at the gate. A 50 mm blend is not
sent — inventing a radius field would be a contract change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rokey_p2_robot.dispatch import WorkspaceBox

from rokey_p2_task.poses import Point3, Quaternion, multiply, tool_z

SCAN_CLEARANCE_M = 0.350
"""Height above the measured table, metres. Not a Git-stored table Z."""
SCAN_SPEED_RATIO = 0.4
SCAN_ACCEL_RATIO = 0.4
SCAN_TIMEOUT_MS = 20_000
TOOL_Z_DOWN: Quaternion = (1.0, 0.0, 0.0, 0.0)
"""180° about X: tool +Z is world −Z."""
_MAX_TILT_DEG = 20.0


@dataclass(frozen=True, slots=True)
class ScanRectangle:
    x_min_m: float
    x_max_m: float
    y_min_m: float
    y_max_m: float
    z_scan_m: float


@dataclass(frozen=True, slots=True)
class ScanWaypoint:
    name: str
    position_m: Point3
    orientation_xyzw: Quaternion


def scan_z_m(table_z_m: float, *, clearance_m: float = SCAN_CLEARANCE_M) -> float:
    if not math.isfinite(table_z_m):
        raise ValueError("table z must be finite")
    if not math.isfinite(clearance_m) or clearance_m <= 0.0:
        raise ValueError("scan clearance must be a positive finite number")
    return table_z_m + clearance_m


def scan_orientation(tilt_forward_deg: float = 0.0) -> Quaternion | str:
    """Tool Z world-down, optional forward tilt about world Y (degrees)."""

    if not math.isfinite(tilt_forward_deg):
        return "scan tilt must be finite"
    if tilt_forward_deg < -_MAX_TILT_DEG or tilt_forward_deg > _MAX_TILT_DEG:
        return f"scan tilt must be within ±{_MAX_TILT_DEG:.0f} deg"
    down = TOOL_Z_DOWN
    if tilt_forward_deg == 0.0:
        return down
    half = math.radians(tilt_forward_deg) / 2.0
    ry = (0.0, math.sin(half), 0.0, math.cos(half))
    return multiply(ry, down)


def rectangle(
    *,
    x_min_m: float,
    x_max_m: float,
    y_min_m: float,
    y_max_m: float,
    table_z_m: float,
    clearance_m: float = SCAN_CLEARANCE_M,
) -> ScanRectangle | str:
    values = (x_min_m, x_max_m, y_min_m, y_max_m, table_z_m, clearance_m)
    if not all(math.isfinite(value) for value in values):
        return "scan rectangle must be finite"
    if not (x_max_m > x_min_m and y_max_m > y_min_m):
        return "scan rectangle is empty"
    if clearance_m <= 0.0:
        return "scan clearance must be a positive finite number"
    return ScanRectangle(
        x_min_m=x_min_m,
        x_max_m=x_max_m,
        y_min_m=y_min_m,
        y_max_m=y_max_m,
        z_scan_m=scan_z_m(table_z_m, clearance_m=clearance_m),
    )


def corners(rect: ScanRectangle) -> tuple[Point3, Point3, Point3, Point3]:
    z = rect.z_scan_m
    p1 = (rect.x_min_m, rect.y_min_m, z)
    p2 = (rect.x_max_m, rect.y_min_m, z)
    p3 = (rect.x_max_m, rect.y_max_m, z)
    p4 = (rect.x_min_m, rect.y_max_m, z)
    return p1, p2, p3, p4


def scan_corners(
    *,
    x_min_m: float,
    x_max_m: float,
    y_min_m: float,
    y_max_m: float,
    z_scan_m: float,
) -> tuple[Point3, Point3, Point3, Point3]:
    """P1–P4 at an already-computed scan height. QA lock name."""

    return (
        (x_min_m, y_min_m, z_scan_m),
        (x_max_m, y_min_m, z_scan_m),
        (x_max_m, y_max_m, z_scan_m),
        (x_min_m, y_max_m, z_scan_m),
    )


def plan_scan(
    rect: ScanRectangle,
    workspace: WorkspaceBox,
    *,
    tilt_forward_deg: float = 0.0,
) -> tuple[ScanWaypoint, ...] | str:
    """Four corners inside ``workspace``, or a refusal. Does not send motion."""

    attitude = scan_orientation(tilt_forward_deg)
    if isinstance(attitude, str):
        return attitude
    down = tool_z(attitude)
    if down[2] >= 0.0:
        return "scan orientation does not point tool Z down"
    names = ("P1", "P2", "P3", "P4")
    planned: list[ScanWaypoint] = []
    for name, position in zip(names, corners(rect), strict=True):
        problem = workspace.outside(position)
        if problem is not None:
            return f"{name} is outside the workspace: {problem}"
        planned.append(ScanWaypoint(name=name, position_m=position, orientation_xyzw=attitude))
    return tuple(planned)
