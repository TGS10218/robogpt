"""The committed YAML is not a runnable config until the rig fills the nulls."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from rokey_p2.application.pnp_config import (
    CLICK_LOOKBACK_S,
    ENV_PATH,
    FLY_IN_ENV,
    SNAP_SOLVE_ENV,
    load_pick_and_place_config,
    missing_grasp_keys,
    parse_pick_and_place_mapping,
    resolve_pick_and_place_path,
    with_click_window,
)
from rokey_p2.domain.pick_and_place import PickAndPlaceConfig

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "src" / "rokey_p2" / "application" / "pnp_config.py"


def test_the_shipped_file_is_missing_the_unmeasured_grasp_keys() -> None:
    text = (ROOT / "config" / "pick_and_place.yaml").read_text(encoding="utf-8")
    values = parse_pick_and_place_mapping(text)
    assert missing_grasp_keys(values) == ("speed_ratio", "accel_ratio", "grip_force_n")


def test_loading_the_shipped_file_refuses_rather_than_inventing_numbers() -> None:
    with pytest.raises(ValueError, match="unset grasp keys"):
        load_pick_and_place_config(ROOT / "config" / "pick_and_place.yaml")


def test_a_complete_file_loads_and_null_place_is_grasp_only(tmp_path: Path) -> None:
    path = tmp_path / "pick_and_place.yaml"
    path.write_text(
        """
pick_and_place:
  pre_grasp_offset_mm: 100
  pre_close_ratio: 1.5
  attempt_budget: 2
  speed_ratio: 0.2
  accel_ratio: 0.2
  max_age_ms: 200
  rg2_stroke_max_m: 0.110
  grip_force_n: 20
  place_pose_mm: null
  motion_timeout_ms: 20000
  workspace_bounds_mm: null
""",
        encoding="utf-8",
    )
    config = load_pick_and_place_config(path)
    assert config.place_pose_mm is None
    assert config.grip_force_n == pytest.approx(20.0)
    assert config.pre_grasp_offset_mm == pytest.approx(100.0)


def test_a_stated_place_pose_is_three_numbers(tmp_path: Path) -> None:
    path = tmp_path / "pick_and_place.yaml"
    path.write_text(
        """
pick_and_place:
  pre_grasp_offset_mm: 100
  pre_close_ratio: 1.5
  attempt_budget: 2
  speed_ratio: 0.2
  accel_ratio: 0.2
  max_age_ms: 200
  rg2_stroke_max_m: 0.110
  grip_force_n: 20
  place_pose_mm: [350, -100, 50]
  place_above_mm: 30
  motion_timeout_ms: 20000
""",
        encoding="utf-8",
    )
    config = load_pick_and_place_config(path)
    assert config.place_pose_mm == (350.0, -100.0, 50.0)


def test_the_click_window_widens_plan_freshness_up_to_the_depth_lookback() -> None:
    config = PickAndPlaceConfig(
        pre_grasp_offset_mm=100.0,
        pre_close_ratio=1.5,
        attempt_budget=2,
        speed_ratio=0.2,
        accel_ratio=0.2,
        max_age_ms=200.0,
        rg2_stroke_max_m=0.110,
        grip_force_n=20.0,
        motion_timeout_ms=20_000,
        place_pose_mm=None,
    )
    widened = with_click_window(config, ttl_s=3.0)
    assert widened.max_age_ms == pytest.approx(CLICK_LOOKBACK_S * 1000.0)
    assert with_click_window(config, ttl_s=0.1).max_age_ms == pytest.approx(200.0)
    # Registry TTL can be a minute (#641). Depth lookback cannot.
    assert with_click_window(config, ttl_s=60.0).max_age_ms == pytest.approx(
        CLICK_LOOKBACK_S * 1000.0
    )
    too_wide = config.model_copy(update={"max_age_ms": 5_000.0})
    assert with_click_window(too_wide, ttl_s=60.0).max_age_ms == pytest.approx(
        CLICK_LOOKBACK_S * 1000.0
    )


def test_snap_solve_does_not_widen_plan_freshness_to_the_click_lookback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = PickAndPlaceConfig(
        pre_grasp_offset_mm=100.0,
        pre_close_ratio=1.5,
        attempt_budget=2,
        speed_ratio=0.2,
        accel_ratio=0.2,
        max_age_ms=200.0,
        rg2_stroke_max_m=0.110,
        grip_force_n=20.0,
        motion_timeout_ms=20_000,
        place_pose_mm=None,
    )
    monkeypatch.setenv(SNAP_SOLVE_ENV, "1")
    assert with_click_window(config, ttl_s=3.0).max_age_ms == pytest.approx(200.0)


def test_env_example_turns_snap_solve_on() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "ROKEY_SNAP_SOLVE=1" in text


def test_fly_in_env_sets_the_config_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "filled.yaml"
    path.write_text(FILLED, encoding="utf-8")
    monkeypatch.setenv(FLY_IN_ENV, "1")
    config = load_pick_and_place_config(path)
    assert config.fly_in_mode is True


FILLED = """
pick_and_place:
  pre_grasp_offset_mm: 100
  pre_close_ratio: 1.5
  attempt_budget: 2
  speed_ratio: 0.2
  accel_ratio: 0.2
  max_age_ms: 200
  rg2_stroke_max_m: 0.110
  grip_force_n: 20
  place_pose_mm: null
  motion_timeout_ms: 20000
"""


@pytest.mark.parametrize(
    ("field", "configured"),
    [
        ("pre_close_ratio", "pre_close_ratio: 1.5"),
    ],
)
def test_zero_preclose_settings_are_refused(tmp_path: Path, field: str, configured: str) -> None:
    path = tmp_path / "zero-preclose.yaml"
    path.write_text(FILLED.replace(configured, f"{field}: 0"), encoding="utf-8")

    with pytest.raises(ValueError, match=field):
        load_pick_and_place_config(path)


@pytest.mark.parametrize("replacement", ["", "  pre_close_ratio: null"])
def test_missing_or_null_preclose_ratio_is_refused(tmp_path: Path, replacement: str) -> None:
    path = tmp_path / "unset-preclose.yaml"
    path.write_text(
        FILLED.replace("  pre_close_ratio: 1.5", replacement),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="pre_close_ratio"):
        load_pick_and_place_config(path)


def test_the_env_path_is_used_when_no_path_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "filled.yaml"
    path.write_text(FILLED, encoding="utf-8")
    monkeypatch.setenv(ENV_PATH, str(path))
    config = load_pick_and_place_config()
    assert config.grip_force_n == pytest.approx(20.0)
    assert resolve_pick_and_place_path() == path


def test_the_api_image_ships_the_yaml() -> None:
    dockerfile = (ROOT / "docker" / "api.Dockerfile").read_text(encoding="utf-8")
    assert "COPY config/pick_and_place.yaml" in dockerfile


def test_the_loader_does_not_import_pyyaml() -> None:
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    modules = {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert "yaml" not in modules


_PLACE_FILE = """
pick_and_place:
  pre_grasp_offset_mm: 50
  pre_close_ratio: 1.25
  attempt_budget: 2
  speed_ratio: 0.2
  accel_ratio: 0.2
  max_age_ms: 200
  rg2_stroke_max_m: 0.110
  grip_force_n: 40.0
  place_pose_mm: [330.6, 73.5, 72.6]
  place_above_mm: {above}
  home_after_place: {home}
  motion_timeout_ms: 20000
  workspace_bounds_mm: null
"""


def test_a_place_pose_needs_an_approach_height(tmp_path: Path) -> None:
    path = tmp_path / "pick_and_place.yaml"
    path.write_text(_PLACE_FILE.format(above="null", home="false"), encoding="utf-8")
    with pytest.raises(ValueError, match="place_above_mm"):
        load_pick_and_place_config(path)


def test_place_and_home_keys_load(tmp_path: Path) -> None:
    path = tmp_path / "pick_and_place.yaml"
    path.write_text(_PLACE_FILE.format(above="30", home="true"), encoding="utf-8")
    config = load_pick_and_place_config(path)
    assert config.place_pose_mm == (330.6, 73.5, 72.6)
    assert config.place_above_mm == pytest.approx(30.0)
    assert config.home_after_place is True
