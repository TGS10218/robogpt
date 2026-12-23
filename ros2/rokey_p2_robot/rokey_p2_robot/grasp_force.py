"""Minimum RG2 force from a Coulomb friction cone. Not a live command.

A two-finger antipodal pinch holds a mass ``m`` through a vertical lift
with extra acceleration ``a`` when

    ``n_fingers * μ * F_n ≥ m (g + a)``

i.e. the tangential load sits inside the friction cone (Mason & Salisbury
1985). Solving for the normal (grip) force:

    ``F_n = m (g + a) / (n_fingers * μ)``

This module **does not send** that force. ``grip_force_n`` is a config
value owned by queue 47; a number written here would become a default the
way 09-08 inventing a place pose did. Callers that have a measured mass
and μ can compute; the gripper still refuses anything outside 3–40 N
instead of clamping (grasp contract §9-7).

``μ`` is an input. The RG2 force-fit rating (2 kg at 40 N) is *not* used
as a default μ — that rating is a catalogue ceiling, not a measured cone
on this table.
"""

from __future__ import annotations

import math

from .gripper import RG2_MAX_FORCE_N, RG2_MIN_FORCE_N

_G = 9.80665
_FINGERS = 2


def min_grip_force_n(
    *,
    mass_kg: float,
    mu: float,
    lift_accel_m_s2: float = 0.0,
    fingers: int = _FINGERS,
) -> float | str:
    """Smallest grip force that keeps ``m(g+a)`` inside the cone, or why not.

    The return is a finite newton value inside the RG2 band, or a refusal
    string. Below 3 N the hardware is unspecified, so a computed 1 N is not
    rounded up to 3 N — that would claim a cone the pads do not have.
    """

    for name, value in (
        ("mass_kg", mass_kg),
        ("mu", mu),
        ("lift_accel_m_s2", lift_accel_m_s2),
    ):
        if not math.isfinite(value):
            return f"{name} is not finite"
    if mass_kg <= 0.0:
        return "mass_kg must be positive"
    if mu <= 0.0:
        return "mu must be positive"
    if lift_accel_m_s2 < 0.0:
        return "lift_accel_m_s2 is an extra upward accel; negative is not a cone input"
    if fingers < 1:
        return "fingers must be at least 1"

    load = mass_kg * (_G + lift_accel_m_s2)
    force = load / (float(fingers) * mu)
    if force < RG2_MIN_FORCE_N:
        return (
            f"computed {force:.2f} N is below the RG2 floor {RG2_MIN_FORCE_N:.0f} N; "
            "the hardware band is refused, not raised"
        )
    if force > RG2_MAX_FORCE_N:
        return (
            f"computed {force:.2f} N exceeds the RG2 ceiling {RG2_MAX_FORCE_N:.0f} N; "
            "this mass/μ/accel cannot be held by force-fit"
        )
    return force
