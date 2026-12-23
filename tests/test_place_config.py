"""The worker reads PLACE from the same overlay web-api reads. No rclpy."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_task"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_task.place_config import parse_mapping, read_place  # noqa: E402

OVERLAY = """# local overlay
pick_and_place:
  pre_grasp_offset_mm: 50       # comment
  place_pose_mm: {pose}
  place_above_mm: {above}
  home_after_place: true
other:
  ignored: 1
"""


def _write(tmp_path: Path, *, pose: str, above: str) -> Path:
    path = tmp_path / "pick_and_place.local.yaml"
    path.write_text(OVERLAY.format(pose=pose, above=above), encoding="utf-8")
    return path


def test_the_parser_reads_only_the_pick_and_place_block() -> None:
    values = parse_mapping(OVERLAY.format(pose="[1, 2, 3]", above="30"))
    assert values["place_pose_mm"] == [1, 2, 3]
    assert values["place_above_mm"] == 30
    assert values["home_after_place"] is True
    assert "ignored" not in values


def test_null_place_is_grasp_only(tmp_path: Path) -> None:
    place = read_place(_write(tmp_path, pose="null", above="null"))
    assert place.position_m is None
    assert place.above_m == 0.0


def test_a_set_place_comes_back_in_metres(tmp_path: Path) -> None:
    place = read_place(_write(tmp_path, pose="[330.6, 73.5, 72.6]", above="30"))
    assert place.position_m == pytest.approx((0.3306, 0.0735, 0.0726))
    assert place.above_m == pytest.approx(0.030)


def test_a_set_place_without_an_approach_height_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="place_above_mm"):
        read_place(_write(tmp_path, pose="[330.6, 73.5, 72.6]", above="null"))
    with pytest.raises(ValueError, match="place_above_mm"):
        read_place(_write(tmp_path, pose="[330.6, 73.5, 72.6]", above="0"))


def test_a_malformed_place_is_an_error_not_a_default(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="place_pose_mm"):
        read_place(_write(tmp_path, pose="[330.6, 73.5]", above="30"))
    with pytest.raises(ValueError, match="place_pose_mm"):
        read_place(_write(tmp_path, pose="[330.6, true, 72.6]", above="30"))
    no_block = tmp_path / "other.yaml"
    no_block.write_text("other:\n  ignored: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="pick_and_place"):
        read_place(no_block)
