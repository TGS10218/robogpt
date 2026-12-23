"""Spherical-wrist singularity gate for ``movel``.

M0609 has a spherical wrist: Yoshikawa manipulability of the wrist block is
``w ∝ |sin(θ5)|`` (Yoshikawa 1985). At ``θ5 = 0`` or ``±π`` the wrist Jacobian
loses rank and a finite Cartesian rate demands unbounded J5 rate. M9-d on
this rig is the same fact: the all-zero start pose (J5 = 0) rejected
task-space ``jog``.

ADR 0004 tells ``move_line`` to refuse a singular configuration rather than
send it. This module only judges the *current* joints — the target of a
``movel`` would need inverse kinematics, and this tree has no confirmed DH
for that. Current J5 is what ``/dsr01/joint_states`` already carries.

The refuse floor is ``|sin(θ5)| < sin(2°)``. At 2° the wrist rate multiplier
is about ``1/sin(2°) ≈ 29``; J5 is rated 225 °/s (User Manual V3.2.0). That
floor is a software gate, not a measured 2° from this arm.

Between 2° and 15° the speed scale is ``|sin(θ5)| / sin(15°)``. This is a
transparent manipulability envelope, not damped least squares: DLS requires
the full Jacobian (and a damping law), which this repository does not have.
It never raises the commanded speed.
"""

from __future__ import annotations

import math

WRIST_REFUSE_DEG = 2.0
WRIST_DAMP_DEG = 15.0
_J5_INDEX = 4
_ARM_JOINTS = tuple(f"joint_{index}" for index in range(1, 7))


def ordered_arm_joints(
    names: tuple[str, ...],
    positions: tuple[float, ...],
) -> tuple[float, ...] | str:
    """Positions in ``joint_1`` … ``joint_6`` order, or a refusal reason.

    ``sensor_msgs/JointState`` couples values to ``name``; array index alone
    is not the contract. Doosan's M0609 controller normally publishes this
    order, but explicit mapping keeps J5 correct if a broadcaster reorders
    fields or adds another joint.
    """

    if len(names) != len(positions):
        return (
            f"joint_states name/position lengths differ "
            f"({len(names)} names, {len(positions)} positions)"
        )
    if len(set(names)) != len(names):
        return "joint_states contains duplicate joint names"
    by_name = dict(zip(names, positions, strict=True))
    missing = [name for name in _ARM_JOINTS if name not in by_name]
    if missing:
        return f"joint_states is missing arm joints: {', '.join(missing)}"
    ordered = tuple(float(by_name[name]) for name in _ARM_JOINTS)
    if not all(math.isfinite(value) for value in ordered):
        return "joint_states contains a non-finite arm position"
    return ordered


def _sin_j5(joints_rad: tuple[float, ...]) -> float | str:
    if len(joints_rad) < 6:
        return f"joint_states has {len(joints_rad)} positions; wrist singularity needs J5 (index 4)"
    j5 = joints_rad[_J5_INDEX]
    if not math.isfinite(j5):
        return "J5 is not finite; wrist singularity cannot be judged"
    return abs(math.sin(j5))


def joint_sample_problem(
    sample: tuple[tuple[float, ...], float] | None,
    *,
    now: float,
    max_age_s: float,
) -> str | None:
    """Why a current-joint gate cannot trust this monotonic-time sample.

    The same ``max_gap_s`` that supervises motion bounds pre-send age. Letting
    an old J5 pass the singularity gate is worse than having no gate: the arm
    may have entered the singular region after the last sample.
    """

    if sample is None:
        return "joint_states has not been observed; wrist singularity cannot be judged"
    if not (math.isfinite(now) and math.isfinite(max_age_s) and max_age_s > 0.0):
        return "joint-state freshness limit is not usable"
    stamp = sample[1]
    if not math.isfinite(stamp):
        return "joint_states monotonic stamp is not finite"
    age = now - stamp
    if age < 0.0:
        return f"joint_states monotonic stamp is {abs(age):.6f} s in the future"
    if age > max_age_s:
        return (
            f"joint_states is stale by {age:.6f} s "
            f"(pre-send limit {max_age_s:.6f} s); wrist singularity cannot be judged"
        )
    return None


def wrist_singularity_problem(joints_rad: tuple[float, ...] | None) -> str | None:
    """Why ``movel`` must not start, or None.

    ``None`` joints means the caller has separately checked freshness. It is
    not itself a singularity, and this function does not invent one.
    """

    if joints_rad is None:
        return None
    sin_j5 = _sin_j5(joints_rad)
    if isinstance(sin_j5, str):
        return sin_j5
    floor = math.sin(math.radians(WRIST_REFUSE_DEG))
    if sin_j5 < floor:
        deg = math.degrees(joints_rad[_J5_INDEX])
        return (
            f"wrist singularity: |sin(J5)|={sin_j5:.4f} at J5={deg:.2f} deg "
            f"(below sin({WRIST_REFUSE_DEG:g}°); M9-d all-zero pose). movel is refused"
        )
    return None


def wrist_speed_scale(joints_rad: tuple[float, ...] | None) -> float:
    """Multiplier in ``(0, 1]`` on Cartesian ``vel``/``acc``. Never above 1.

    Missing or unusable J5 is a refusal, not full speed: treating ``None`` as
    1.0 is how a second ``get_current_posj`` inside the motion lock could
    send undamped ``amovel`` after the node had already checked joints.
    Damped between the refusal boundary and :data:`WRIST_DAMP_DEG`. The
    refuse floor is a *gate*, not a scale of zero: a zero scale would look
    like a send that commanded no motion.
    """

    if joints_rad is None:
        raise ValueError("joint_states is missing; wrist speed cannot be scaled")
    sin_j5 = _sin_j5(joints_rad)
    if isinstance(sin_j5, str):
        raise ValueError(sin_j5)
    damp = math.sin(math.radians(WRIST_DAMP_DEG))
    if sin_j5 >= damp:
        return 1.0
    floor = math.sin(math.radians(WRIST_REFUSE_DEG))
    return max(sin_j5 / damp, floor / damp)
