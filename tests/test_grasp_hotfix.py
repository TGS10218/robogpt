"""Production regressions for #627: metric stations and mandatory clearance.

No bag-script copies, camera, ROS or hardware. The six original failures are
the diagonal case, four short handles, and the production collision case.
"""

from __future__ import annotations

import math
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros2/rokey_p2_vision"))
from rokey_p2_vision.grasp import antipodal as anti  # noqa: E402
from rokey_p2_vision.grasp import asymmetric as asym  # noqa: E402
from rokey_p2_vision.grasp import geometry as geo  # noqa: E402

VOXEL = 0.005
TOLERANCE = math.sqrt(2) * VOXEL / 2


def rect(x0, y0, x1, y1):
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


@pytest.mark.parametrize("diagonal", [False, True])
def test_40mm_station_uses_euclidean_arc_length(diagonal):
    handle = [(i, i if diagonal else 0) for i in range(30)]
    station = asym._station_on_handle(handle, 0.040, VOXEL)
    assert station is not None
    assert math.dist(station, handle[0]) * VOXEL == pytest.approx(0.040, abs=TOLERANCE)


@pytest.mark.parametrize("length", [1, 2, 5, 8])
def test_short_handle_cannot_clamp_to_head(length):
    assert asym._station_on_handle([(i, 0) for i in range(length)], 0.040, VOXEL) is None


def test_bent_handle_measures_path_not_endpoint_chord():
    handle = [(i, 0) for i in range(5)] + [(4, j) for j in range(1, 21)]
    station = asym._station_on_handle(handle, 0.040, VOXEL)
    assert station == (4, 4)
    assert math.dist(station, handle[0]) * VOXEL == pytest.approx(math.sqrt(2) * 0.020)


def test_station_leaves_pad_and_grid_clearance_before_junction():
    handle = [(i, 0) for i in range(10)]  # 45 mm usable arc, not 50 mm.
    assert asym._station_on_handle(handle, 0.040, VOXEL) == (8, 0)
    assert asym._station_on_handle(handle, 0.040, VOXEL, geo.FINGER_THICKNESS_M / 2) is None
    assert asym._station_on_handle(handle + [(10, 0)], 0.040, VOXEL, 0.0057) == (8, 0)


def test_short_fork_is_not_revived_as_unrestricted_search(monkeypatch):
    occupied = rect(0, 0, 20, 6)
    handle = tuple((i, 2) for i in range(6))
    policy = asym.AsymPolicy("asymm-fork", handle, None, handle[0], 0.0, 0.0)
    monkeypatch.setattr(asym, "classify_and_handle", lambda *a, **kw: policy)

    def forbidden(*a, **kw):
        pytest.fail("rejected asymmetric handle reached unrestricted search")

    monkeypatch.setattr(anti, "search_antipodal", forbidden)
    actual, grasps = asym.search_asymmetric(occupied, voxel_m=VOXEL, max_aperture_m=0.11)
    assert actual is policy
    assert grasps == []


def test_real_short_fork_fails_closed():
    occupied = rect(0, 8, 8, 14) | rect(6, 0, 12, 22)
    policy, grasps = asym.search_asymmetric(occupied, voxel_m=VOXEL, max_aperture_m=0.11)
    assert policy.kind == "asymm-fork"
    assert policy.station is None
    assert grasps == []


def test_production_filters_the_seven_of_32_colliding_candidates(monkeypatch):
    occupied = rect(0, 0, 30, 6) | rect(0, 7, 30, 16)
    cloud = [((x + 0.5) * VOXEL, (y + 0.5) * VOXEL, 0.4) for x, y in occupied]
    monkeypatch.setattr(geo, "_roi_cloud", lambda req: cloud)
    reachable = geo._reachable_free(occupied)
    # Reconstruct the old unfiltered top-32 on the same observed occupancy.
    _, raw = asym.search_asymmetric(occupied, voxel_m=VOXEL, max_aperture_m=0.11)
    old = [geo._antipodal_to_hypothesis(g, 0.4, cloud) for g in raw]
    bad = [h for h in old if not geo._fingers_in_free_space(h, occupied, reachable)]
    assert len(old) == 32
    assert len(bad) == 7
    actual = geo.propose_grasps(SimpleNamespace(label="hammer"))
    assert actual
    assert all(geo._fingers_in_free_space(h, occupied, reachable) for h in actual)
    assert not any(h in actual for h in bad)
    assert len(actual) == 32  # safe candidates after the old top-32 remain available


def test_production_rejects_unreachable_approach_even_when_unoccupied(monkeypatch):
    occupied = rect(0, 0, 30, 6)
    cloud = [((x + 0.5) * VOXEL, (y + 0.5) * VOXEL, 0.4) for x, y in occupied]
    monkeypatch.setattr(geo, "_roi_cloud", lambda req: cloud)
    assert geo.propose_grasps(SimpleNamespace(label="hammer"))
    monkeypatch.setattr(geo, "_reachable_free", lambda cells: set())
    assert geo.propose_grasps(SimpleNamespace(label="hammer")) == []


def station_fixture(monkeypatch):
    handle = tuple((i, 2) for i in range(25))
    policy = asym.AsymPolicy("asymm-dt", handle, (8, 2), handle[0], 0.02, 0.01)
    monkeypatch.setattr(asym, "classify_and_handle", lambda *a, **kw: policy)
    grasp = anti.AntipodalGrasp(
        cell=(8, 2),
        theta=math.pi / 2,
        width_m=0.030,
        d1_m=0.015,
        d2_m=0.015,
        c1=(0.0425, 0.0275),
        c2=(0.0425, -0.0025),
        center=(0.0425, 0.0125),
        balance=1.0,
        width_margin=1 - 0.030 / 0.11,
        com_prox=0.0,
        quality=0.7,
    )
    return policy, grasp


@pytest.mark.parametrize("drifted_midpoint", [False, True])
def test_159mm_shaft_cannot_win_outside_station(monkeypatch, drifted_midpoint):
    policy, handle_grasp = station_fixture(monkeypatch)
    shaft = replace(
        handle_grasp,
        cell=(8, 2) if drifted_midpoint else (18, 2),
        center=(0.0925, 0.0125),
        width_m=0.0159,
        width_margin=1 - 0.0159 / 0.11,
        quality=1.0,
    )
    monkeypatch.setattr(anti, "search_antipodal", lambda *a, **kw: [shaft, handle_grasp])
    _, grasps = asym.search_asymmetric(
        rect(0, 0, 25, 6),
        voxel_m=VOXEL,
        max_aperture_m=0.11,
        skeleton=set(policy.handle),
        distance={c: 9 for c in policy.handle},
    )
    assert len(grasps) == 1
    assert grasps[0].width_m == 0.030


def test_final_station_winner_survives_old_com_top32(monkeypatch):
    policy, winner = station_fixture(monkeypatch)
    others = [replace(winner, theta=math.radians(70), balance=0.8, quality=0.99) for _ in range(32)]

    def ranked(*a, max_keep=32, **kw):
        candidates = others + [winner]
        return candidates if max_keep is None else candidates[:max_keep]

    monkeypatch.setattr(anti, "search_antipodal", ranked)
    _, grasps = asym.search_asymmetric(
        rect(0, 0, 25, 6),
        voxel_m=VOXEL,
        max_aperture_m=0.11,
        skeleton=set(policy.handle),
        distance={c: 9 for c in policy.handle},
    )
    assert grasps
    assert grasps[0].theta == math.pi / 2
    assert len(grasps) == 32


def test_empty_station_never_expands_or_drops_orientation_gate(monkeypatch):
    policy, grasp = station_fixture(monkeypatch)
    calls = []

    def parallel(*a, **kw):
        calls.append(kw["skeleton"])
        return [replace(grasp, theta=0.0)]

    monkeypatch.setattr(anti, "search_antipodal", parallel)
    _, grasps = asym.search_asymmetric(
        rect(0, 0, 25, 6),
        voxel_m=VOXEL,
        max_aperture_m=0.11,
        skeleton=set(policy.handle),
        distance={c: 9 for c in policy.handle},
    )
    assert calls == [{(8, 2)}]
    assert grasps == []


def test_antipodal_supports_deferred_top_k():
    occupied = rect(0, 0, 30, 6)
    limited = anti.search_antipodal(occupied, voxel_m=VOXEL, max_aperture_m=0.11)
    complete = anti.search_antipodal(occupied, voxel_m=VOXEL, max_aperture_m=0.11, max_keep=None)
    assert len(complete) > 32
    assert limited == complete[:32]


def test_pca_sign_flip_preserves_asymmetry_score(monkeypatch):
    occupied = rect(0, 0, 20, 6) | rect(20, 2, 50, 4)
    expected = asym.com_off_d2(occupied)
    original = asym._pca_axis

    def flipped(cells):
        center, axis = original(cells)
        return center, (-axis[0], -axis[1])

    monkeypatch.setattr(asym, "_pca_axis", flipped)
    assert asym.com_off_d2(occupied) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
@pytest.mark.parametrize("kind", ["hammer300", "screwdriver150"])
def test_metric_handles_survive_grid_rotations(kind, rotation):
    if kind == "hammer300":
        handle, head = rect(0, 8, 50, 14), rect(48, 0, 60, 22)
    else:
        handle, head = rect(0, 0, 17, 6), rect(17, 2, 30, 5)

    def rotate(cell):
        x, y = cell
        for _ in range(rotation):
            x, y = -y, x
        return x, y

    occupied = {rotate(c) for c in handle | head}
    policy, grasps = asym.search_asymmetric(
        occupied,
        voxel_m=VOXEL,
        max_aperture_m=0.11,
        fat_handle=kind == "screwdriver150",
        end_clearance_m=0.0057,
    )
    assert policy.station is not None
    assert grasps
    assert all(g.cell in {rotate(c) for c in handle} for g in grasps)
    assert all(asym._center_on_station(g.center, policy.handle, 0.040, VOXEL) for g in grasps)
