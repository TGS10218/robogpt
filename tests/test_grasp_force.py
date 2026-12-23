"""Friction-cone grip force. Queue 47 still owns the live value."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(ROBOT_PKG) not in sys.path:
    sys.path.insert(0, str(ROBOT_PKG))

from rokey_p2_robot.grasp_force import min_grip_force_n  # noqa: E402
from rokey_p2_robot.gripper import RG2_MAX_FORCE_N, RG2_MIN_FORCE_N  # noqa: E402


def test_a_light_object_at_rest_is_inside_the_rg2_band() -> None:
    # F = m g / (2 μ) = 0.5 * 9.80665 / 0.8
    force = min_grip_force_n(mass_kg=0.5, mu=0.4)
    assert force == pytest.approx(6.12915625)
    assert RG2_MIN_FORCE_N < force < RG2_MAX_FORCE_N


def test_lift_accel_raises_the_required_force() -> None:
    at_rest = min_grip_force_n(mass_kg=0.5, mu=0.4, lift_accel_m_s2=0.0)
    lifting = min_grip_force_n(mass_kg=0.5, mu=0.4, lift_accel_m_s2=2.0)
    assert isinstance(at_rest, float)
    assert isinstance(lifting, float)
    assert lifting > at_rest


def test_a_force_fit_beyond_40_n_is_refused_not_clamped() -> None:
    # 2 kg force-fit at μ=0.2 needs ~49 N > 40 N.
    refusal = min_grip_force_n(mass_kg=2.0, mu=0.2)
    assert isinstance(refusal, str)
    assert "ceiling" in refusal
    assert f"{RG2_MAX_FORCE_N:.0f}" in refusal


def test_a_computed_value_below_3_n_is_not_raised_to_the_floor() -> None:
    refusal = min_grip_force_n(mass_kg=0.05, mu=0.8)
    assert isinstance(refusal, str)
    assert "floor" in refusal
    assert f"{RG2_MIN_FORCE_N:.0f}" in refusal


def test_non_positive_mu_or_mass_is_refused() -> None:
    assert isinstance(min_grip_force_n(mass_kg=0.0, mu=0.4), str)
    assert isinstance(min_grip_force_n(mass_kg=0.5, mu=0.0), str)
