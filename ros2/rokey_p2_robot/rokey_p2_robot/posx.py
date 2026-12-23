"""Quaternion pose (metres, base frame) to Doosan `posx`. No rclpy, no numpy.

Where this belongs is an open question, and the PR says so
    `GraspCandidate.msg` writes "Doosan posx/ZYZ conversion belongs in
    adapters/ros/robot.py, not this message". That sentence is about the
    *message* — it refuses to carry posx — and it names the web-plane adapter
    as the owner. But that adapter is `move_line`'s **client**: the only code
    that can call `movel` is this node, so a `.srv` carrying a quaternion pose
    has to be converted here.

    The alternative keeps the named owner and costs a safety gate: the `.srv`
    would carry six posx floats, and with them goes `frame_id` — the check that
    stops a camera-frame pose being driven as a base-frame target. This module
    is separate and pure so that decision can move it without rewriting the
    server.

Units, because they are the whole risk
    ROS poses are **metres**; Doosan `posx` is **millimetres** and **degrees**.
    A pose handed over unconverted is off by 1000x, and 0.35 m arriving as
    0.35 mm looks like a tiny move rather than an error. There is no reading of
    the six numbers that reveals which convention they are in.
"""

from __future__ import annotations

import math

M_TO_MM = 1000.0

_GIMBAL_EPS = 1e-9
"""Below this, `sin(beta)` cannot separate the two Z rotations.

Not a tolerance to tune: at `beta = 0` the first and third angles turn about
the same axis and only their sum is defined. The convention below picks one
representative rather than pretending the other angle was measured.
"""


def rotation_matrix(
    xyzw: tuple[float, float, float, float],
) -> tuple[tuple[float, float, float], ...]:
    """Rows of the rotation matrix for a unit quaternion `(x, y, z, w)`.

    Order matters and is not guessable from the values: ROS writes `(x, y, z,
    w)` and several libraries write `(w, x, y, z)`. Swapping them yields a
    perfectly valid rotation that is simply the wrong one.
    """

    x, y, z, w = (float(value) for value in xyzw)
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise ValueError("orientation is the zero quaternion")
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return (
        (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
    )


def zyz_degrees(xyzw: tuple[float, float, float, float]) -> tuple[float, float, float]:
    """ZYZ Euler angles in degrees, the convention Doosan `posx` uses.

    `R = Rz(a) Ry(b) Rz(c)`, so `b = atan2(hypot(R02, R12), R22)` and the two Z
    angles come from the last column and the last row. `b` is taken
    non-negative, which is the branch that keeps `a` and `c` continuous through
    ordinary motions.
    """

    r = rotation_matrix(xyzw)
    sin_b = math.hypot(r[0][2], r[1][2])
    beta = math.atan2(sin_b, r[2][2])
    if sin_b < _GIMBAL_EPS:
        # Only `a + c` (beta 0) or `a - c` (beta pi) is defined. Report it as
        # `a` with `c = 0` rather than splitting it arbitrarily between the two.
        if r[2][2] >= 0.0:
            alpha, gamma = math.atan2(r[1][0], r[0][0]), 0.0
        else:
            alpha, gamma = math.atan2(-r[1][0], -r[0][0]), 0.0
    else:
        alpha = math.atan2(r[1][2], r[0][2])
        gamma = math.atan2(r[2][1], -r[2][0])
    return (math.degrees(alpha), math.degrees(beta), math.degrees(gamma))


def nearest_deg(value: float, around: float) -> float:
    """``value + 360k`` closest to ``around``. ``amovel`` interpolates the number."""

    return around + math.remainder(value - around, 360.0)


_DEGENERATE_SIN = math.sin(math.radians(2.0))
"""Below this ``|sin(beta)|`` the two Z angles are not separately defined.

Same 2 deg the wrist gate uses (``wrist.py``): there the wrist rate blows up,
here the Euler split stops being a measurement. One number, one reason.
"""


def _live_split(
    alpha: float,
    beta: float,
    gamma: float,
    current_gamma: float,
) -> tuple[float, float]:
    """Re-split ``(alpha, gamma)`` around the live gamma on the degenerate axis.

    At ``beta = 180`` only ``alpha - gamma`` is defined, and at ``beta = 0``
    only ``alpha + gamma`` is; the canonical conversion reports the whole angle
    as ``alpha`` and sets ``gamma = 0`` because it has nothing better to say.
    That is a convention, not a measurement, and ``amovel`` interpolates the
    numbers: commanding ``gamma = 0`` against a live ``gamma = 105.3`` turns a
    stationary wrist into a 105 deg spin (measured 09-09 19:3x, with #642
    flattening every grasp to exactly ``beta = 180``).

    Unwrapping cannot fix it — ``nearest_deg`` only shifts by +/-360, and the
    split is a different degree of freedom. So keep the invariant the rotation
    actually carries and hand the rest to the angle the arm already holds.

    Away from the axis both angles are separately defined and this returns them
    untouched.
    """

    if abs(math.sin(math.radians(beta))) >= _DEGENERATE_SIN:
        return alpha, gamma
    if math.cos(math.radians(beta)) < 0.0:
        return (alpha - gamma) + current_gamma, current_gamma
    return (alpha + gamma) - current_gamma, current_gamma


def _xyzw_from_zyz_degrees(
    alpha: float, beta: float, gamma: float
) -> tuple[float, float, float, float]:
    """``Rz(α) Ry(β) Rz(γ)`` as ROS ``(x, y, z, w)``. Same convention as ``zyz_degrees``."""

    def _qz(deg: float) -> tuple[float, float, float, float]:
        half = math.radians(deg) / 2.0
        return (0.0, 0.0, math.sin(half), math.cos(half))

    def _qy(deg: float) -> tuple[float, float, float, float]:
        half = math.radians(deg) / 2.0
        return (0.0, math.sin(half), 0.0, math.cos(half))

    def _mul(
        left: tuple[float, float, float, float], right: tuple[float, float, float, float]
    ) -> tuple[float, float, float, float]:
        lx, ly, lz, lw = left
        rx, ry, rz, rw = right
        return (
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
            lw * rw - lx * rx - ly * ry - lz * rz,
        )

    x, y, z, w = _mul(_mul(_qz(alpha), _qy(beta)), _qz(gamma))
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise ValueError("ZYZ converted to the zero quaternion")
    return (x / norm, y / norm, z / norm, w / norm)


MAX_ZYZ_ROUNDTRIP_DEG = 0.25
"""Largest attitude change a live ZYZ split (or ``to_posx``) may send.

Audit F1's β=179° split was 1.41°. Exact β=0/180 still matches, which is
the #642 wrist-spin case.
"""


def _same_rotation(
    left: tuple[float, float, float, float], right: tuple[float, float, float, float]
) -> bool:
    """True when the two unit quaternions are the same attitude (sign-insensitive)."""

    dot = abs(sum(a * b for a, b in zip(left, right, strict=True)))
    return dot >= math.cos(math.radians(MAX_ZYZ_ROUNDTRIP_DEG) / 2.0)


def nearest_zyz_degrees(
    xyzw: tuple[float, float, float, float],
    current_zyz_deg: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Canonical ZYZ, each angle unwrapped toward the live TCP Euler.

    At β ≈ 180° (#642 vertical tool Z) the principal `atan2` branch can jump
    α by ~190° for a 170° yaw. The rotation is the same after ±360°; Doosan
    `amovel` follows the Euler numbers, so the far branch is a wrist spin.
    This is not the parallel-jaw twin (#626): that pick is SO(3) geodesic
    on the quaternion, before this conversion.

    The live α/γ split is applied only when it still represents the same
    quaternion. Near the axis but not on it, the split is an offset, not an
    equivalent (audit F1).
    """

    x, y, z, w = (float(value) for value in xyzw)
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise ValueError("orientation is the zero quaternion")
    xyzw = (x / norm, y / norm, z / norm, w / norm)
    alpha, beta, gamma = zyz_degrees(xyzw)
    current_a, current_b, current_c = (float(angle) for angle in current_zyz_deg)
    for angle in (current_a, current_b, current_c):
        if not math.isfinite(angle):
            raise ValueError("current ZYZ carries a non-finite value")
    split_a, split_g = _live_split(alpha, beta, gamma, current_c)
    split = (
        nearest_deg(split_a, current_a),
        nearest_deg(beta, current_b),
        nearest_deg(split_g, current_c),
    )
    if _same_rotation(xyzw, _xyzw_from_zyz_degrees(*split)):
        return split
    return (
        nearest_deg(alpha, current_a),
        nearest_deg(beta, current_b),
        nearest_deg(gamma, current_c),
    )


def live_zyz_deg(
    vendor_zyz_deg: tuple[float, float, float] | None,
    tool_xyzw: tuple[float, float, float, float] | None,
) -> tuple[float, float, float] | None:
    """Current TCP Euler for the short ZYZ branch.

    Vendor ``get_current_posx`` wins: that is the frame ``amovel`` interpolates.
    When that read is absent, the same ``zyz_degrees`` on latest tool0 (not a
    detection stamp) is the fallback. Missing both is ``None`` — canonical ZYZ,
    not an invented IK.
    """

    if vendor_zyz_deg is not None:
        angles = tuple(float(value) for value in vendor_zyz_deg)
        if len(angles) == 3 and all(math.isfinite(value) for value in angles):
            return angles
    if tool_xyzw is None:
        return None
    return zyz_degrees(tool_xyzw)


def to_posx(
    position_m: tuple[float, float, float],
    orientation_xyzw: tuple[float, float, float, float],
    current_zyz_deg: tuple[float, float, float] | None = None,
) -> list[float]:
    """`[x_mm, y_mm, z_mm, rz1_deg, ry_deg, rz2_deg]` for `movel`."""

    for value in (*position_m, *orientation_xyzw):
        if not math.isfinite(value):
            raise ValueError("pose carries a non-finite value")
    x, y, z = (float(value) * M_TO_MM for value in position_m)
    qx, qy, qz, qw = (float(value) for value in orientation_xyzw)
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm == 0.0:
        raise ValueError("orientation is the zero quaternion")
    target = (qx / norm, qy / norm, qz / norm, qw / norm)
    if current_zyz_deg is None:
        angles = zyz_degrees(target)
    else:
        angles = nearest_zyz_degrees(target, current_zyz_deg)
    sent = _xyzw_from_zyz_degrees(*angles)
    if not _same_rotation(target, sent):
        raise ValueError(
            "ZYZ conversion changes the rotation by more than "
            f"{MAX_ZYZ_ROUNDTRIP_DEG} deg; refusing the command"
        )
    return [x, y, z, *angles]
