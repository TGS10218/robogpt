"""Per-stage speed/accel envelopes under the operator ceiling.

``ExecuteMotionStage`` carries one ``speed_ratio`` / ``accel_ratio`` for
every stage — the local overlay, not a measured per-stage law. Sending
that ceiling unchanged into a 50–100 mm descend (the only stage whose
target can sit inside material if depth is off) is the same Cartesian
rate as a long transit.

Impact energy on an early contact scales as ``½ m v²``. Inertial slip on
lift, with payload unknown (``set_payload`` is not called; mass is not in
the contract), scales as ``m a / (μ F_n)``. Both are cut by lowering the
command *below* the request, never above it.

The band ``[SPEED_RATIO_MIN, SPEED_RATIO_MAX]`` is the MoveLine contract
(``dispatch.py``). A scaled value is clamped into that band so the node
does not refuse a legal request we ourselves made too small. Factors are
dimensionless; they are not measured millimetres per second.
"""

from __future__ import annotations

import math

# Lockstep with rokey_p2_robot.dispatch — asserted in tests/test_stage_limits.py.
SPEED_RATIO_MIN = 0.05
SPEED_RATIO_MAX = 0.5

# Contact (grasp, place) and unknown-payload (lift) only. Transit keeps 1.0.
# PLACE sets the held object down: the same contact law as GRASP, because the
# plate height is a configured number, not a measurement of the plate.
STAGE_SPEED = {
    "pre_grasp": 1.00,
    "grasp": 0.40,
    "lift": 0.55,
    "place_above": 1.00,
    "place": 0.40,
    "retract": 1.00,
}
STAGE_ACCEL = {
    "pre_grasp": 1.00,
    "grasp": 0.30,
    "lift": 0.40,
    "place_above": 1.00,
    "place": 0.30,
    "retract": 1.00,
}


def ratios_for_stage(
    stage: str,
    *,
    speed_ratio: float,
    accel_ratio: float,
) -> tuple[float, float]:
    """``(speed, accel)`` at or below the request, inside the MoveLine band."""

    speed = _apply(stage, speed_ratio, STAGE_SPEED)
    accel = _apply(stage, accel_ratio, STAGE_ACCEL)
    return speed, accel


def _apply(stage: str, requested: float, table: dict[str, float]) -> float:
    if not math.isfinite(requested):
        return requested
    factor = table.get(stage, 1.0)
    scaled = requested * factor
    if scaled > requested:
        scaled = requested
    if scaled > SPEED_RATIO_MAX:
        scaled = SPEED_RATIO_MAX
    if scaled < SPEED_RATIO_MIN:
        scaled = SPEED_RATIO_MIN
    return scaled
