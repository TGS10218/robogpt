"""On the ZYZ degenerate axis the split is a convention, not a measurement.

`#642` flattens every pick to tool Z straight down, which is exactly
``beta = 180``. There only ``alpha - gamma`` is defined, and the canonical
conversion reports the whole angle as ``alpha`` with ``gamma = 0``. Doosan
``amovel`` interpolates the numbers it is given, so commanding ``gamma = 0``
against a live ``gamma = 105.3`` spins a wrist that did not need to move.

Measured on the rig 09-09 19:3x, with the numbers reproduced here.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2" / "rokey_p2_robot"))

from rokey_p2_robot import posx  # noqa: E402


def _qz(deg: float) -> tuple[float, float, float, float]:
    half = math.radians(deg) / 2.0
    return (0.0, 0.0, math.sin(half), math.cos(half))


def _qy(deg: float) -> tuple[float, float, float, float]:
    half = math.radians(deg) / 2.0
    return (0.0, math.sin(half), 0.0, math.cos(half))


def _mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def _q_zyz(alpha: float, beta: float, gamma: float):
    return _mul(_mul(_qz(alpha), _qy(beta)), _qz(gamma))


def _same_rotation(left, right) -> float:
    """1.0 when the two quaternions are the same rotation (sign-insensitive)."""

    return abs(sum(x * y for x, y in zip(left, right, strict=True)))


def test_flat_pick_does_not_spin_the_wrist() -> None:
    """The 09-09 case: gamma swung 105 deg for a rotation that did not change."""

    target = _q_zyz(169.2, 180.0, 0.0)
    live = (94.8, -180.0, 105.3)

    sent = posx.nearest_zyz_degrees(target, live)

    assert abs(sent[2] - live[2]) < 1e-6, f"gamma must stay where the arm is: {sent}"
    assert _same_rotation(_q_zyz(*sent), target) > 1.0 - 1e-9, "must be the same rotation"


def test_split_keeps_the_invariant_not_the_convention() -> None:
    """At beta = 180 the rotation only fixes alpha - gamma."""

    target = _q_zyz(169.2, 180.0, 0.0)
    for live_gamma in (0.0, 105.3, -40.0, 179.0):
        sent = posx.nearest_zyz_degrees(target, (0.0, 180.0, live_gamma))
        assert _same_rotation(_q_zyz(*sent), target) > 1.0 - 1e-9
        assert abs(sent[2] - live_gamma) < 1e-6


def test_beta_zero_uses_the_other_invariant() -> None:
    """At beta = 0 it is alpha + gamma that the rotation carries."""

    target = _q_zyz(30.0, 0.0, 0.0)
    sent = posx.nearest_zyz_degrees(target, (0.0, 0.0, 50.0))
    assert _same_rotation(_q_zyz(*sent), target) > 1.0 - 1e-9
    assert abs(sent[2] - 50.0) < 1e-6


def test_away_from_the_axis_nothing_is_re_split() -> None:
    """With beta well off 0 and 180 both angles are measurements. Leave them."""

    target = _q_zyz(20.0, 60.0, -35.0)
    canonical = posx.zyz_degrees(target)
    sent = posx.nearest_zyz_degrees(target, (18.0, 61.0, -30.0))
    assert abs(sent[0] - canonical[0]) < 1e-6
    assert abs(sent[2] - canonical[2]) < 1e-6


def test_unwrap_still_takes_the_near_turn() -> None:
    """The +/-360 unwrap that #646 added must survive the re-split."""

    target = _q_zyz(20.0, 60.0, -35.0)
    sent = posx.nearest_zyz_degrees(target, (380.0, 60.0, -35.0))
    assert abs(sent[0] - 380.0) < 1.0, f"alpha should follow the live turn: {sent}"


def _geodesic_deg(left, right) -> float:
    dot = min(1.0, abs(sum(a * b for a, b in zip(left, right, strict=True))))
    return math.degrees(2.0 * math.acos(dot))


def test_near_axis_does_not_apply_the_live_split() -> None:
    """Audit F1: β=179° is not the degenerate axis. Leave (0, 179, 0)."""

    target = _q_zyz(0.0, 179.0, 0.0)
    sent = posx.nearest_zyz_degrees(target, (0.0, 179.0, 90.0))
    invented = _q_zyz(90.0, 179.0, 90.0)
    assert _geodesic_deg(_q_zyz(*sent), target) < 0.05
    assert _geodesic_deg(invented, target) == pytest.approx(1.4142046, abs=1e-4)
    assert abs(sent[0] - 90.0) > 1.0 or abs(sent[2] - 90.0) > 1.0


def test_to_posx_roundtrip_of_the_audit_case_stays_inside_a_quarter_degree() -> None:
    """DoD: the 1.41° rewrite is not a command ``to_posx`` will send."""

    target = _q_zyz(0.0, 179.0, 0.0)
    sent = posx.to_posx((0.4, 0.0, 0.1), target, (0.0, 180.0, 90.0))
    returned = posx._xyzw_from_zyz_degrees(*sent[3:])
    assert _geodesic_deg(target, returned) <= posx.MAX_ZYZ_ROUNDTRIP_DEG


def test_to_posx_refuses_a_split_that_moves_the_attitude(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 0.25° gate is on the numbers that would go to ``amovel``."""

    target = _q_zyz(0.0, 179.0, 0.0)

    def invented(_xyzw, _current):
        return (90.0, 179.0, 90.0)

    monkeypatch.setattr(posx, "nearest_zyz_degrees", invented)
    with pytest.raises(ValueError, match="0.25"):
        posx.to_posx((0.4, 0.0, 0.1), target, (0.0, 180.0, 90.0))
