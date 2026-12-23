"""Domain models, constraints, and geometry for object delivery (Track D).

10-step handover scenario:
1. Request tool from web text.
2. Plan grasp (avoid human grip zone, align +Y tool axis).
3. Pick object and lift 50mm.
4. Move to intermediate joint pose [0, -35, 125, 90, 0, 0] deg.
5. Scan person with J5 (-45 to 45 deg) and sample upper-torso depth.
6. Reach toward nearest person (30cm standoff, safe height >= 100mm, horizontal attitude).
7. Tilt tool along +X axis (15-20 deg) to present handle.
8. Monitor external pulling force (delta > 5.0N) and release gripper.
9. Retract to intermediate joint pose.
10. Return to home pose.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import NamedTuple

from pydantic import Field

from rokey_p2.domain.models import FrozenModel

# Geometry and Safety Constants
INTERMEDIATE_JOINTS_DEG: tuple[float, float, float, float, float, float] = (
    0.0,
    -35.0,
    125.0,
    90.0,
    0.0,
    0.0,
)
SCAN_J5_MIN_DEG: float = -45.0
SCAN_J5_MAX_DEG: float = 45.0
LIFT_HEIGHT_M: float = 0.050  # 50mm

DEFAULT_STANDOFF_DISTANCE_M: float = 0.30  # 30cm before person
CHEST_TO_HANDOVER_Z_OFFSET_M: float = -0.10  # 10cm below chest
MIN_SAFE_DELIVERY_Z_M: float = 0.120  # Base frame safety margin (>100mm)
DEFAULT_TILT_DEG: float = 15.0  # +X axis tilt (15-20 deg)
DEFAULT_PULL_THRESHOLD_N: float = 5.0  # Pull force threshold for release


class DeliveryStep(StrEnum):
    IDLE = "idle"
    STEP_1_REQUEST = "step_1_request"
    STEP_2_PLAN_GRASP = "step_2_plan_grasp"
    STEP_3_PICK_AND_LIFT = "step_3_pick_and_lift"
    STEP_4_MOVE_INTERMEDIATE = "step_4_move_intermediate"
    STEP_5_SCAN_PERSON = "step_5_scan_person"
    STEP_6_REACH_PERSON = "step_6_reach_person"
    STEP_7_TILT_TOOL = "step_7_tilt_tool"
    STEP_8_WAIT_PULL_RELEASE = "step_8_wait_pull_release"
    STEP_9_RETRACT_INTERMEDIATE = "step_9_retract_intermediate"
    STEP_10_HOME = "step_10_home"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DeliveryStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PersonLocation(FrozenModel):
    """Upper torso location in robot base coordinate frame."""

    x_m: float
    y_m: float
    z_m: float
    frame_id: str = Field(default="base_link")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class DeliveryTargetPose(NamedTuple):
    """Target 3D position and orientation (quaternion xyzw)."""

    position_m: tuple[float, float, float]
    orientation_xyzw: tuple[float, float, float, float]


class DeliveryRequest(FrozenModel):
    """User request for delivering an object."""

    target_item: str = Field(min_length=1, max_length=64)
    standoff_m: float = Field(default=DEFAULT_STANDOFF_DISTANCE_M, gt=0.1, le=1.0)
    chest_z_offset_m: float = Field(default=CHEST_TO_HANDOVER_Z_OFFSET_M, ge=-0.3, le=0.1)
    min_safe_z_m: float = Field(default=MIN_SAFE_DELIVERY_Z_M, ge=0.100)
    tilt_deg: float = Field(default=DEFAULT_TILT_DEG, ge=0.0, le=45.0)
    pull_threshold_n: float = Field(default=DEFAULT_PULL_THRESHOLD_N, ge=1.0, le=30.0)


class DeliveryState(FrozenModel):
    """Runtime telemetry and state of the delivery task."""

    status: DeliveryStatus = DeliveryStatus.IDLE
    step: DeliveryStep = DeliveryStep.IDLE
    target_item: str = ""
    error_message: str = ""
    person_location: PersonLocation | None = None
    target_pose: DeliveryTargetPose | None = None


# --- Pure Mathematics & Geometric Functions ---


def compute_reach_position(
    person_x: float,
    person_y: float,
    person_z: float,
    *,
    standoff_m: float = DEFAULT_STANDOFF_DISTANCE_M,
    chest_z_offset_m: float = CHEST_TO_HANDOVER_Z_OFFSET_M,
    min_safe_z_m: float = MIN_SAFE_DELIVERY_Z_M,
) -> tuple[float, float, float]:
    """Compute reach target (x, y, z) 30cm before person and above safe height limit.

    X_reach = X_b - standoff_m * (X_b / D_xy)
    Y_reach = Y_b - standoff_m * (Y_b / D_xy)
    Z_reach = max(Z_b + chest_z_offset_m, min_safe_z_m)
    """
    d_xy = math.hypot(person_x, person_y)
    if d_xy < 1e-4:
        raise ValueError("Person position is too close to robot base origin.")

    ux = person_x / d_xy
    uy = person_y / d_xy

    x_reach = person_x - standoff_m * ux
    y_reach = person_y - standoff_m * uy
    z_target = person_z + chest_z_offset_m
    z_reach = max(z_target, min_safe_z_m)

    return (x_reach, y_reach, z_reach)


def quaternion_from_yaw(yaw_rad: float) -> tuple[float, float, float, float]:
    """Quaternion (x, y, z, w) for pure yaw rotation around Z axis."""
    half = yaw_rad * 0.5
    return (0.0, 0.0, math.sin(half), math.cos(half))


def quaternion_from_axis_angle(
    axis: tuple[float, float, float], angle_rad: float
) -> tuple[float, float, float, float]:
    """Quaternion (x, y, z, w) for rotation around unit axis."""
    ax, ay, az = axis
    norm = math.hypot(ax, ay, az)
    if norm < 1e-6:
        return (0.0, 0.0, 0.0, 1.0)
    ax, ay, az = ax / norm, ay / norm, az / norm
    half = angle_rad * 0.5
    s = math.sin(half)
    return (ax * s, ay * s, az * s, math.cos(half))


def quaternion_multiply(
    q1: tuple[float, float, float, float],
    q2: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """q1 * q2 product in ROS order (x, y, z, w)."""
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    return (
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
    )


def compute_handover_orientation(
    person_x: float,
    person_y: float,
    *,
    tilt_deg: float = 0.0,
) -> tuple[float, float, float, float]:
    """Compute tool orientation: horizontal roll/pitch, yaw facing person, with optional +X tilt.

    Step 6: roll=0, pitch=0, yaw = atan2(person_y, person_x).
    Step 7: additional tilt around local tool +X axis (+15~20 deg).
    """
    yaw = math.atan2(person_y, person_x)
    q_yaw = quaternion_from_yaw(yaw)

    if abs(tilt_deg) < 1e-4:
        return q_yaw

    tilt_rad = math.radians(tilt_deg)
    q_tilt_x = quaternion_from_axis_angle((1.0, 0.0, 0.0), tilt_rad)
    # Local rotation: q_final = q_base * q_local
    return quaternion_multiply(q_yaw, q_tilt_x)


def compute_force_magnitude_delta(
    f_current: tuple[float, float, float],
    f_baseline: tuple[float, float, float],
) -> float:
    """Euclidean norm of force vector difference: ||F - F0||."""
    fx, fy, fz = f_current
    bx, by, bz = f_baseline
    return math.hypot(fx - bx, fy - by, fz - bz)
