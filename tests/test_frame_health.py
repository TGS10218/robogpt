"""The camera healthcheck's stamp arithmetic (docker/frame_health.py).

Only the pure functions are tested here — the ROS side needs a running
graph and is verified on the master PC (`docker compose ps` → healthy).
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "frame_health.py"


def _load():
    spec = importlib.util.spec_from_file_location("frame_health", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frame_health = _load()


class TestStampAge:
    def test_same_second_is_the_nanosecond_difference(self) -> None:
        assert frame_health.stamp_age_seconds(100, 250_000_000, 100, 750_000_000) == pytest.approx(
            0.5
        )

    def test_borrows_across_the_second_boundary(self) -> None:
        # stamp 100.9s, now 101.1s -> 0.2s, not 1s minus something odd
        assert frame_health.stamp_age_seconds(100, 900_000_000, 101, 100_000_000) == pytest.approx(
            0.2
        )

    def test_a_stamp_ahead_of_the_clock_is_negative(self) -> None:
        assert frame_health.stamp_age_seconds(101, 0, 100, 500_000_000) == pytest.approx(-0.5)

    def test_an_unset_stamp_is_decades_old(self) -> None:
        now_sec = 1_788_000_000  # 2026
        age = frame_health.stamp_age_seconds(0, 0, now_sec, 0)
        assert age == pytest.approx(now_sec)


class TestIsFresh:
    @pytest.mark.parametrize("age", [0.0, 1.5, 3.0])
    def test_within_the_budget_including_the_boundary(self, age: float) -> None:
        assert frame_health.is_fresh(age, 3.0)

    def test_just_over_the_budget_is_stale(self) -> None:
        assert not frame_health.is_fresh(3.000001, 3.0)

    def test_clock_skew_ahead_of_now_still_counts_as_fresh(self) -> None:
        assert frame_health.is_fresh(-0.02, 3.0)

    def test_an_unset_stamp_is_never_fresh(self) -> None:
        assert not frame_health.is_fresh(1_788_000_000.0, 3.0)
        assert not frame_health.is_fresh(math.inf, 3.0)
