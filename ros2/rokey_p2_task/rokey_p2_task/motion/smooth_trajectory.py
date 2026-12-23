"""Independent 6-DoF *reference* generator, in base-frame metres/radians.

No ROS import or motion side effect. A sampled IK/Jacobian check is NOT a
continuous collision certificate, a controller timing guarantee or permission
to drive hardware. The existing worker and MoveLine contract are unchanged.

M0609 geometry/URDF limits: DoosanRobotics/doosan-robot2, commit
816ecb5d1c2599303eaf9540216afa03552f80ad,
dsr_description2/xacro/macro.m0609.blue.xacro. Rounded 1.571 origins are retained.
This is a nominal model, not the controller's calibrated model/soft limits.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]  # ROS xyzw
Joints = tuple[float, ...]
MODEL_REF = "DoosanRobotics/doosan-robot2@816ecb5d1c2599303eaf9540216afa03552f80ad:m0609.blue"
MAX_TILT_RAD = math.radians(25)
PREGRASP_M = 0.080


class PlanError(ValueError):
    """Input, geometry or sampled kinematics is unsuitable; do not execute."""


def finite(values: Sequence[float], size: int) -> tuple[float, ...]:
    if len(values) != size:
        raise PlanError(f"expected {size} values")
    result = tuple(float(v) for v in values)
    if not all(math.isfinite(v) for v in result):
        raise PlanError("non-finite value")
    return result


def dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def add(a, b) -> tuple[float, ...]:
    return tuple(x + y for x, y in zip(a, b, strict=True))


def scale(a, k: float) -> tuple[float, ...]:
    return tuple(x * k for x in a)


def sub(a, b) -> tuple[float, ...]:
    return add(a, scale(b, -1))


def cross(a, b) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def unit(values: Sequence[float], size: int) -> tuple[float, ...]:
    values = finite(values, size)
    length = math.hypot(*values)
    if not math.isfinite(length) or length < 1e-12:
        raise PlanError("zero or unnormalizable vector/quaternion")
    return scale(values, 1 / length)


def quat_mul(a: Quat, b: Quat) -> Quat:
    av, bv = a[:3], b[:3]
    return (
        *add(add(scale(bv, a[3]), scale(av, b[3])), cross(av, bv)),
        a[3] * b[3] - dot(av, bv),
    )


def conjugate(q: Quat) -> Quat:
    return (-q[0], -q[1], -q[2], q[3])


def rotate(q: Quat, v: Vec3) -> Vec3:
    q = unit(q, 4)
    return add(
        v,
        add(scale(cross(q[:3], v), 2 * q[3]), scale(cross(q[:3], cross(q[:3], v)), 2)),
    )


def axis_angle(axis: Vec3, angle: float) -> Quat:
    finite((angle,), 1)
    return (*scale(unit(axis, 3), math.sin(angle / 2)), math.cos(angle / 2))


def rotation_error(target: Quat, current: Quat) -> Vec3:
    q = unit(quat_mul(unit(target, 4), conjugate(unit(current, 4))), 4)
    if q[3] < -1e-12 or (abs(q[3]) <= 1e-12 and next((v for v in q[:3] if abs(v) > 1e-12), 1) < 0):
        q = scale(q, -1)
    sn = math.hypot(*q[:3])
    return scale(q[:3], 2 if sn < 1e-12 else 2 * math.atan2(sn, q[3]) / sn)


def slerp(start: Quat, end: Quat, fraction: float) -> Quat:
    if not math.isfinite(fraction) or not 0 <= fraction <= 1:
        raise PlanError("SLERP fraction outside [0, 1]")
    err = rotation_error(end, start)
    angle = math.hypot(*err)
    if angle < 1e-12:
        return unit(start, 4)
    return unit(quat_mul(axis_angle(err, angle * fraction), unit(start, 4)), 4)


@dataclass(frozen=True)
class Pose:
    """BASE active-TCP pose. Tool +Z points INTO the grasp; +X closes the jaws.

    The position is already the final TCP reference, not a visible top surface,
    flange position or object centroid. Apply measured tool/pad geometry once,
    before constructing this pose. No implicit pad offset is applied here.
    """

    position_m: Vec3
    orientation_xyzw: Quat
    frame_id: str = "base_link"

    def __post_init__(self):
        object.__setattr__(self, "position_m", finite(self.position_m, 3))
        object.__setattr__(self, "orientation_xyzw", unit(self.orientation_xyzw, 4))
        if self.frame_id != "base_link":
            raise PlanError("pose must already be transformed to base_link")


def clamp_tilt(pose: Pose, limit_rad: float = MAX_TILT_RAD) -> tuple[Pose, float]:
    """Project tool Z onto the downward cone; return original tilt in radians.

    A changed orientation invalidates the original contact geometry. The result
    needs contact/collision revalidation; clamping itself proves no clearance.
    """
    if not math.isfinite(limit_rad) or not 0 < limit_rad <= MAX_TILT_RAD:
        raise PlanError("tilt limit must be in (0, 25] degrees")
    down = (0.0, 0.0, -1.0)
    approach = rotate(pose.orientation_xyzw, (0.0, 0.0, 1.0))
    angle = math.acos(max(-1.0, min(1.0, dot(approach, down))))
    if angle <= limit_rad:
        return pose, angle
    axis = cross(approach, down)
    if math.hypot(*axis) < 1e-10:
        # Antiparallel: closing X supplies a deterministic perpendicular axis.
        axis = rotate(pose.orientation_xyzw, (1.0, 0.0, 0.0))
    q = quat_mul(axis_angle(axis, angle - limit_rad), pose.orientation_xyzw)
    return replace(pose, orientation_xyzw=q), angle


def septic(u: float) -> tuple[float, float, float, float]:
    """s, ds/du, d²s/du², d³s/du³; zero endpoint velocity/acceleration/jerk."""
    if not math.isfinite(u) or not 0 <= u <= 1:
        raise PlanError("profile time outside [0, 1]")
    return (
        u**4 * (35 + u * (-84 + u * (70 - 20 * u))),
        140 * u**3 * (1 - u) ** 3,
        420 * u**2 * (1 - u) ** 2 * (1 - 2 * u),
        840 * u * (1 - u) * (1 - 5 * u + 5 * u**2),
    )


@dataclass(frozen=True)
class MotionLimits:
    """Conservative demonstration reference limits, NOT certified robot limits."""

    velocity_m_s: float = 0.025
    acceleration_m_s2: float = 0.08
    jerk_m_s3: float = 0.4
    angular_velocity_rad_s: float = math.radians(12)
    angular_acceleration_rad_s2: float = math.radians(35)
    angular_jerk_rad_s3: float = math.radians(150)

    def __post_init__(self):
        values = finite(tuple(vars(self).values()), 6)
        if min(values) <= 0:
            raise PlanError("motion limits must be positive")

    def duration(self, distance: float, angle: float) -> float:
        def duration_for(length, velocity, acceleration, jerk):
            return max(
                35 / 16 * length / velocity,
                math.sqrt(84 / (5 * math.sqrt(5)) * length / acceleration),
                math.cbrt(52.5 * length / jerk),
            )

        return max(
            0.25,
            duration_for(distance, self.velocity_m_s, self.acceleration_m_s2, self.jerk_m_s3),
            duration_for(
                angle,
                self.angular_velocity_rad_s,
                self.angular_acceleration_rad_s2,
                self.angular_jerk_rad_s3,
            ),
        )


@dataclass(frozen=True)
class Waypoint:
    time_s: float
    pose: Pose
    linear_velocity_m_s: Vec3
    linear_acceleration_m_s2: Vec3
    angular_velocity_rad_s: Vec3
    angular_acceleration_rad_s2: Vec3


@dataclass(frozen=True)
class Segment:
    name: str
    waypoints: tuple[Waypoint, ...]

    @property
    def duration_s(self) -> float:
        return self.waypoints[-1].time_s


def interpolate(name: str, start: Pose, end: Pose, limits: MotionLimits) -> Segment:
    delta = sub(end.position_m, start.position_m)
    angular = rotation_error(end.orientation_xyzw, start.orientation_xyzw)
    distance, angle = math.hypot(*delta), math.hypot(*angular)
    duration = limits.duration(distance, angle)
    # Bound maximum adjacent displacement using max(ds/du)=35/16. Time is
    # sampled as well: these are references, not one service call per point.
    count = max(
        2,
        math.ceil(35 / 16 * distance / 0.002),
        math.ceil(35 / 16 * angle / math.radians(1)),
        math.ceil(duration / 0.1),
    )
    if count > 10000:
        raise PlanError("trajectory exceeds sampling budget")
    points = []
    for i in range(count + 1):
        s, ds, dds, _ = septic(i / count)
        points.append(
            Waypoint(
                duration * i / count,
                Pose(
                    add(start.position_m, scale(delta, s)),
                    slerp(start.orientation_xyzw, end.orientation_xyzw, s),
                ),
                scale(delta, ds / duration),
                scale(delta, dds / duration**2),
                scale(angular, ds / duration),
                scale(angular, dds / duration**2),
            )
        )
    return Segment(name, tuple(points))


@dataclass(frozen=True)
class GripperGeometry:
    """Widths are actual inside-pad separation in metres, never a force command."""

    object_width_m: float
    lateral_uncertainty_m: float = 0.001
    side_clearance_m: float = 0.001
    max_opening_m: float = 0.110

    def __post_init__(self):
        w, uncertainty, clearance, maximum = finite(tuple(vars(self).values()), 4)
        if not 0 < w <= maximum or uncertainty < 0 or clearance <= 0:
            raise PlanError("invalid object width / gripper clearance")
        if self.preclose_width_m > maximum:
            raise PlanError("preclose opening exceeds gripper range; do not clamp it")

    @property
    def preclose_width_m(self) -> float:
        return self.object_width_m + 2 * (self.lateral_uncertainty_m + self.side_clearance_m)


@dataclass(frozen=True)
class ShowcasePlan:
    segments: tuple[Segment, ...]
    gripper: GripperGeometry
    requested_tilt_rad: float
    tilt_clamped: bool
    yaw_twin_selected: bool
    hardware_authorized: bool = field(default=False, init=False)


def plan_showcase(
    start: Pose,
    grasp: Pose,
    gripper: GripperGeometry,
    limits: MotionLimits | None = None,
    *,
    lift_m: float = 0.050,
    showcase_rad: float = math.radians(30),
) -> ShowcasePlan:
    limits = limits or MotionLimits()
    if not math.isfinite(lift_m) or not 0.050 <= lift_m <= 0.200:
        raise PlanError("demonstration lift must be 50..200 mm")
    if not math.isfinite(showcase_rad) or not 0 < abs(showcase_rad) <= math.radians(45):
        raise PlanError("showcase rotation must be nonzero and at most 45 degrees")
    grasp, requested_tilt = clamp_tilt(grasp)
    # Parallel-jaw symmetry, as in #626: a LOCAL Tool-Z half turn preserves
    # approach Z. This minimizes SO(3) angle, not joint travel or collisions.
    twin = quat_mul(grasp.orientation_xyzw, axis_angle((0, 0, 1), math.pi))
    twin_selected = math.hypot(*rotation_error(twin, start.orientation_xyzw)) < math.hypot(
        *rotation_error(grasp.orientation_xyzw, start.orientation_xyzw)
    )
    if twin_selected:
        grasp = replace(grasp, orientation_xyzw=twin)
    approach = rotate(grasp.orientation_xyzw, (0.0, 0.0, 1.0))
    pregrasp = replace(grasp, position_m=sub(grasp.position_m, scale(approach, PREGRASP_M)))
    # Match the current table-demo convention (#678): base +Z, constant XY.
    # Tilted insertion does not authorize dragging the held object sideways.
    # A constrained slot would require its own validated extraction path.
    lifted = replace(grasp, position_m=add(grasp.position_m, (0.0, 0.0, lift_m)))
    showcase = replace(
        lifted,
        orientation_xyzw=quat_mul(
            axis_angle((0.0, 0.0, 1.0), showcase_rad),
            lifted.orientation_xyzw,
        ),
    )
    segments = (
        interpolate("APPROACH", start, pregrasp, limits),
        interpolate("DESCEND", pregrasp, grasp, limits),
        interpolate("LIFT", grasp, lifted, limits),
        interpolate("SHOWCASE", lifted, showcase, limits),
    )
    return ShowcasePlan(
        segments, gripper, requested_tilt, requested_tilt > MAX_TILT_RAD, twin_selected
    )


# URDF joint-origin facts: translate, then Rz(yaw) Ry(pitch) Rx(roll), then Rz(q).
_ORIGINS = (
    ((0.0, 0.0, 0.1345), (0.0, 0.0, 0.0)),
    ((0.0, 0.0062, 0.0), (0.0, -1.571, -1.571)),
    ((0.411, 0.0, 0.0), (0.0, 0.0, 1.571)),
    ((0.0, -0.368, 0.0), (1.571, 0.0, 0.0)),
    ((0.0, 0.0, 0.0), (-1.571, 0.0, 0.0)),
    ((0.0, -0.121, 0.0), (1.571, 0.0, 0.0)),
)
URDF_LIMITS_RAD = tuple(
    (-bound, bound) for bound in (6.2832, 6.2832, 2.618, 6.2832, 6.2832, 6.2832)
)
URDF_VELOCITY_RAD_S = (2.618, 2.618, 3.1416, 3.927, 3.927, 3.927)


def _rpy_quat(rpy) -> Quat:
    r, p, y = rpy
    return quat_mul(
        quat_mul(axis_angle((0, 0, 1), y), axis_angle((0, 1, 0), p)),
        axis_angle((1, 0, 0), r),
    )


_ORIGIN_QUATS = tuple(_rpy_quat(rpy) for _, rpy in _ORIGINS)


def solve_linear(matrix, vector) -> tuple[float, ...]:
    """Small pivoted dense solve; singular/NaN is a refusal, never zero motion."""
    n = len(vector)
    rows = [
        list(finite(row, n)) + [value] for row, value in zip(matrix, finite(vector, n), strict=True)
    ]
    for col in range(n):
        pivot = max(range(col, n), key=lambda i: abs(rows[i][col]))
        if abs(rows[pivot][col]) < 1e-12:
            raise PlanError("singular linear system")
        rows[col], rows[pivot] = rows[pivot], rows[col]
        rows[col] = [v / rows[col][col] for v in rows[col]]
        for i in range(n):
            if i != col:
                factor = rows[i][col]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[col], strict=True)]
    return finite(tuple(row[-1] for row in rows), n)


@dataclass(frozen=True)
class ToolTransform:
    """Rigid link6/flange→active-TCP transform expressed in the FLANGE frame."""

    position_m: Vec3
    orientation_xyzw: Quat

    def __post_init__(self):
        object.__setattr__(self, "position_m", finite(self.position_m, 3))
        object.__setattr__(self, "orientation_xyzw", unit(self.orientation_xyzw, 4))


@dataclass(frozen=True)
class M0609:
    """Nominal blue-URDF kinematics with EXPLICIT flange→active-TCP transform.

    Additional bounds are intersected with the published URDF; they cannot
    silently broaden it. No controller calibration is inferred from this class.
    """

    flange_to_tcp: ToolTransform
    joint_limits_rad: tuple[tuple[float, float], ...] = URDF_LIMITS_RAD

    def __post_init__(self):
        if not isinstance(self.flange_to_tcp, ToolTransform):
            raise PlanError("explicit ToolTransform required")
        if len(self.joint_limits_rad) != 6:
            raise PlanError("six joint limits required")
        limits = []
        for supplied, published in zip(self.joint_limits_rad, URDF_LIMITS_RAD, strict=True):
            lo, hi = finite(supplied, 2)
            lo, hi = max(lo, published[0]), min(hi, published[1])
            if lo >= hi:
                raise PlanError("empty joint-limit intersection")
            limits.append((lo, hi))
        object.__setattr__(self, "joint_limits_rad", tuple(limits))

    def check_limits(self, joints: Joints, margin_rad: float = math.radians(1)) -> Joints:
        joints = finite(joints, 6)
        for i, (q, (lo, hi)) in enumerate(zip(joints, self.joint_limits_rad, strict=True), 1):
            if not lo + margin_rad <= q <= hi - margin_rad:
                raise PlanError(f"J{i} joint limit / margin")
        return joints

    def chain(self, joints: Joints):
        joints = finite(joints, 6)
        p, q = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)
        origins, axes = [], []
        for theta, (translation, _), fixed in zip(joints, _ORIGINS, _ORIGIN_QUATS, strict=True):
            p = add(p, rotate(q, translation))
            q = unit(quat_mul(q, fixed), 4)
            origins.append(p)
            axes.append(rotate(q, (0.0, 0.0, 1.0)))
            q = unit(quat_mul(q, axis_angle((0.0, 0.0, 1.0), theta)), 4)
        p = add(p, rotate(q, self.flange_to_tcp.position_m))
        q = quat_mul(q, self.flange_to_tcp.orientation_xyzw)
        return Pose(p, q), origins, axes

    def fk(self, joints: Joints) -> Pose:
        return self.chain(joints)[0]

    def jacobian(self, joints: Joints) -> tuple[tuple[float, ...], ...]:
        tcp, origins, axes = self.chain(joints)
        columns = [
            (*cross(z, sub(tcp.position_m, o)), *z) for o, z in zip(origins, axes, strict=True)
        ]
        return tuple(zip(*columns, strict=True))

    def inverse(self, target: Pose, seed: Joints) -> Joints:
        """Bounded damped Newton solve; one local branch, no random retry/jump.

        Damping regularizes the solve only. Every returned solution still has
        to pass FK residual, full-J and wrist checks in validate_plan().
        """
        q = self.check_limits(seed)
        for _ in range(100):
            pose = self.fk(q)
            error = (
                *sub(target.position_m, pose.position_m),
                *rotation_error(target.orientation_xyzw, pose.orientation_xyzw),
            )
            if math.hypot(*error[:3]) <= 0.00002 and math.hypot(*error[3:]) <= 0.00005:
                return self.check_limits(q)
            j = self.jacobian(q)
            # Scale translation by a 0.5 m characteristic length.
            j = [scale(row, 2 if i < 3 else 1) for i, row in enumerate(j)]
            e = tuple(v * (2 if i < 3 else 1) for i, v in enumerate(error))
            columns = tuple(zip(*j, strict=True))
            normal = [
                [dot(a, b) + (1e-6 if i == k else 0) for k, b in enumerate(columns)]
                for i, a in enumerate(columns)
            ]
            dq = solve_linear(normal, tuple(dot(col, e) for col in columns))
            step = min(1.0, math.radians(5) / max(1e-12, max(abs(v) for v in dq)))
            accepted = False
            for _ in range(12):
                candidate = add(q, scale(dq, step))
                try:
                    self.check_limits(candidate)
                except PlanError:
                    step *= 0.5
                    continue
                p = self.fk(candidate)
                new_error = (
                    *scale(sub(target.position_m, p.position_m), 2),
                    *rotation_error(target.orientation_xyzw, p.orientation_xyzw),
                )
                if math.hypot(*new_error) < math.hypot(*e):
                    q, accepted = candidate, True
                    break
                step *= 0.5
            if not accepted:
                break
        raise PlanError("IK did not converge on the seeded joint branch")


def wrist_clearance_rad(j5: float) -> float:
    return abs(math.remainder(j5, math.pi))


def check_joint_segment(start: Joints, end: Joints) -> None:
    start, end = finite(start, 6), finite(end, 6)
    if max(abs(v) for v in sub(end, start)) > math.radians(10):
        raise PlanError("IK branch jump / insufficient joint sampling")
    lo, hi = sorted((start[4], end[4]))
    # No crossing ANY k*pi, including +/-180 and +/-360. This is a branch
    # screen, not a claim about an unobserved controller interpolation curve.
    if math.ceil(lo / math.pi) <= math.floor(hi / math.pi):
        raise PlanError("J5 singular crossing between valid endpoints")


def jacobian_metrics(model: M0609, joints: Joints) -> tuple[float, float]:
    _, _, axes = model.chain(joints)
    det_w = dot(axes[3], cross(axes[4], axes[5]))
    j = model.jacobian(joints)
    normalized = [scale(row, 2 if i < 3 else 1) for i, row in enumerate(j)]
    try:
        inverse_columns = [
            solve_linear(normalized, tuple(float(k == i) for k in range(6))) for i in range(6)
        ]
    except PlanError:
        return det_w, 0.0
    # 1/||J_n^-1||_F <= sigma_min(J_n), hence a conservative lower bound.
    return det_w, 1 / math.hypot(*(v for col in inverse_columns for v in col))


@dataclass(frozen=True)
class ValidatedPlan:
    plan: ShowcasePlan
    joint_segments: tuple[tuple[Joints, ...], ...]
    min_sigma_lower_bound: float
    min_abs_wrist_determinant: float
    samples_checked: int
    max_sampled_joint_velocity_rad_s: float
    max_sampled_joint_acceleration_rad_s2: float
    max_sampled_joint_jerk_rad_s3: float
    model_ref: str = MODEL_REF
    coverage: str = "sampled_reference_only; controller interpolation and full collision UNVERIFIED"


def validate_plan(
    plan: ShowcasePlan,
    model: M0609,
    seed: Joints,
    inverse: Callable[[Pose, Joints], Joints] | None = None,
    forward: Callable[[Joints], Pose] | None = None,
) -> ValidatedPlan:
    """All segments, including approach/lift/ceremony, must pass before sending.

    A strict 15° J5 cone is excluded in this independent experiment; it neither
    changes queue 55 option A nor adds monitoring to the existing worker.
    No divide-by-zero speed scale: rejected paths need another pose/branch.
    """
    solve = inverse or model.inverse
    fk = forward or model.fk
    if tuple(s.name for s in plan.segments) != ("APPROACH", "DESCEND", "LIFT", "SHOWCASE"):
        raise PlanError("expected the four ordered showcase segments")
    previous = model.check_limits(seed)
    first = plan.segments[0].waypoints[0].pose
    _check_residual(fk(previous), first)
    sigma_min, det_min, checked = math.inf, math.inf, 0
    maxima = [0.0, 0.0, 0.0]
    joint_segments = []
    for segment in plan.segments:
        if len(segment.waypoints) < 2 or segment.waypoints[0].time_s != 0:
            raise PlanError("each segment needs two or more points starting at t=0")
        _check_residual(fk(previous), segment.waypoints[0].pose)
        joint_points, prev_time = [], None
        for point in segment.waypoints:
            if not math.isfinite(point.time_s) or point.time_s < 0:
                raise PlanError("invalid waypoint timestamp")
            joints = model.check_limits(solve(point.pose, previous))
            actual = fk(joints)
            _check_residual(actual, point.pose)
            # The published xacro rounds joint origins. A vendor FK may be
            # authoritative for residuals, but must agree with this nominal
            # model within a bounded comparison budget before using its J.
            nominal = model.fk(joints)
            if math.hypot(*sub(nominal.position_m, actual.position_m)) > 0.001 or math.hypot(
                *rotation_error(nominal.orientation_xyzw, actual.orientation_xyzw)
            ) > math.radians(0.2):
                raise PlanError("nominal/vendor model disagreement / wrong active TCP")
            if wrist_clearance_rad(joints[4]) <= math.radians(15):
                raise PlanError(f"{segment.name}: J5 exclusion cone")
            check_joint_segment(previous, joints)
            det, sigma = jacobian_metrics(model, joints)
            if abs(det) <= math.sin(math.radians(15)) or sigma <= 0.02:
                raise PlanError(f"{segment.name}: wrist/full-J singularity margin")
            if prev_time is not None:
                dt = point.time_s - prev_time
                if not math.isfinite(dt) or dt <= 0:
                    raise PlanError("waypoint timestamps must increase")
                if any(
                    abs(d) / dt > v * 0.2
                    for d, v in zip(sub(joints, previous), URDF_VELOCITY_RAD_S, strict=True)
                ):
                    raise PlanError(
                        f"{segment.name}: sampled joint velocity exceeds 20% URDF limit"
                    )
            previous, prev_time = joints, point.time_s
            joint_points.append(joints)
            sigma_min, det_min = min(sigma_min, sigma), min(det_min, abs(det))
            checked += 1
        # Interior finite differences only: these conservative demonstration
        # caps are reference screens, not measured actuator acceleration/jerk.
        values = joint_points
        times = [point.time_s for point in segment.waypoints]
        for order in range(3):
            rates = [
                scale(sub(b, a), 1 / (tb - ta))
                for a, b, ta, tb in zip(values[:-1], values[1:], times[:-1], times[1:], strict=True)
            ]
            maxima[order] = max(
                maxima[order], max((abs(v) for row in rates for v in row), default=0)
            )
            times = [(a + b) / 2 for a, b in zip(times[:-1], times[1:], strict=True)]
            values = rates
        if maxima[1] > 0.5 or maxima[2] > 2.0:
            raise PlanError(f"{segment.name}: sampled joint acceleration/jerk exceeds demo cap")
        joint_segments.append(tuple(joint_points))
    return ValidatedPlan(plan, tuple(joint_segments), sigma_min, det_min, checked, *maxima)


def _check_residual(actual: Pose, desired: Pose) -> None:
    if math.hypot(*sub(actual.position_m, desired.position_m)) > 0.0001:
        raise PlanError("FK position residual > 0.1 mm / wrong TCP model")
    if math.hypot(
        *rotation_error(actual.orientation_xyzw, desired.orientation_xyzw)
    ) > math.radians(0.05):
        raise PlanError("FK orientation residual > 0.05 degrees")


def check_clearance(
    plan: ShowcasePlan,
    vertices_tcp_m: Sequence[Vec3],
    planes: Sequence[tuple[Vec3, float]],
    *,
    margin_m: float,
) -> float:
    """Optional convex-envelope/halfspace screen at all reference samples.

    Each plane is unit n·p >= offset + margin, with n pointing into free space.
    Vertices must bound the tool through ALL gripper widths and the held object.
    This cannot see unknown obstacles or certify the robot's other links.
    """
    if not vertices_tcp_m or not planes or not math.isfinite(margin_m) or margin_m <= 0:
        raise PlanError("clearance requires envelope vertices, planes and positive margin")
    vertices = [finite(v, 3) for v in vertices_tcp_m]
    checked_planes = []
    for normal, offset in planes:
        normal = finite(normal, 3)
        finite((offset,), 1)
        if abs(math.hypot(*normal) - 1) > 1e-6:
            raise PlanError("support normal must be unit length")
        checked_planes.append((normal, offset))
    minimum = math.inf
    for segment in plan.segments:
        for point in segment.waypoints:
            for vertex in vertices:
                world = add(point.pose.position_m, rotate(point.pose.orientation_xyzw, vertex))
                for normal, offset in checked_planes:
                    distance = dot(normal, world) - offset
                    minimum = min(minimum, distance)
                    if distance < margin_m:
                        raise PlanError(
                            f"{segment.name}: tool/object envelope crosses clearance plane"
                        )
    return minimum


def posx(pose: Pose, previous_zyz_deg: Sequence[float]) -> tuple[float, ...]:
    """Exact ZYZ branches, nearest prior Euler; metres→mm and radians→degrees.

    Only a genuinely degenerate beta uses a live split. Approximating a 1°
    tilt as beta=0/pi would change the orientation of a 6-DoF grasp.
    """
    previous = finite(previous_zyz_deg, 3)
    q = pose.orientation_xyzw
    x, y, z = (rotate(q, axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
    beta = math.atan2(math.hypot(z[0], z[1]), z[2])
    if abs(math.sin(beta)) < 1e-10:
        gamma = math.radians(previous[2])
        if z[2] >= 0:
            alpha = math.atan2(x[1], x[0]) - gamma
        else:
            alpha = math.atan2(-x[1], -x[0]) + gamma
    else:
        alpha, gamma = math.atan2(z[1], z[0]), math.atan2(y[2], -x[2])
    candidates = []
    for angles in ((alpha, beta, gamma), (alpha + math.pi, -beta, gamma + math.pi)):
        candidates.append(
            tuple(
                p + math.remainder(math.degrees(a) - p, 360)
                for a, p in zip(angles, previous, strict=True)
            )
        )
    angles = min(
        candidates,
        key=lambda a: sum((v - p) ** 2 for v, p in zip(a, previous, strict=True)),
    )
    return (*scale(pose.position_m, 1000), *angles)


def from_posx(values: Sequence[float]) -> Pose:
    x, y, z, a, b, c = finite(values, 6)
    q = quat_mul(
        quat_mul(
            axis_angle((0, 0, 1), math.radians(a)),
            axis_angle((0, 1, 0), math.radians(b)),
        ),
        axis_angle((0, 0, 1), math.radians(c)),
    )
    return Pose((x / 1000, y / 1000, z / 1000), q)
