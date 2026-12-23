"""Contract tests for the ROS-independent grasp proposal types."""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

TYPES_PATH = (
    Path(__file__).resolve().parents[1]
    / "ros2"
    / "rokey_p2_vision"
    / "rokey_p2_vision"
    / "grasp"
    / "types.py"
)
SPEC = importlib.util.spec_from_file_location("rokey_p2_vision.grasp.types", TYPES_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load grasp types from {TYPES_PATH}")
TYPES = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = TYPES
SPEC.loader.exec_module(TYPES)
GraspHypothesis = TYPES.GraspHypothesis
GraspRegion = TYPES.GraspRegion

FORBIDDEN_IMPORTS = frozenset({"rclpy", "sensor_msgs", "ultralytics", "numpy", "cv2"})
REGION_FIELDS = (
    "label",
    "x",
    "y",
    "width",
    "height",
    "depth",
    "depth_scale",
    "fx",
    "fy",
    "cx",
    "cy",
    "image_width",
    "image_height",
)
HYPOTHESIS_FIELDS = ("xyz", "xyzw", "width_m", "quality")
FORBIDDEN_FIELD_NAMES = frozenset(
    {
        "approach_pose",
        "detection_id",
        "force_n",
        "posx",
        "semantic_part",
        "strategy",
    }
)


def _region() -> GraspRegion:
    return GraspRegion(
        label="hammer",
        x=0.1,
        y=0.2,
        width=0.3,
        height=0.4,
        depth=[[1000, 1000], [1000, 1000]],
        depth_scale=0.001,
        fx=600.0,
        fy=600.0,
        cx=320.0,
        cy=240.0,
        image_width=2,
        image_height=2,
    )


def test_types_module_does_not_import_ros_or_detector_sdks() -> None:
    tree = ast.parse(TYPES_PATH.read_text(encoding="utf-8"), filename=str(TYPES_PATH))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", maxsplit=1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", maxsplit=1)[0])

    assert roots.isdisjoint(FORBIDDEN_IMPORTS)


def test_grasp_region_fields_match_the_call_contract() -> None:
    names = tuple(field.name for field in dataclasses.fields(GraspRegion))
    assert names == REGION_FIELDS
    assert FORBIDDEN_FIELD_NAMES.isdisjoint(names)


def test_grasp_hypothesis_fields_are_camera_frame_pose_only() -> None:
    names = tuple(field.name for field in dataclasses.fields(GraspHypothesis))
    assert names == HYPOTHESIS_FIELDS
    assert FORBIDDEN_FIELD_NAMES.isdisjoint(names)


def test_types_module_does_not_define_propose_grasps() -> None:
    assert not hasattr(TYPES, "propose_grasps")


def test_region_and_hypothesis_are_frozen() -> None:
    region = _region()
    with pytest.raises(dataclasses.FrozenInstanceError):
        region.label = "wrench"  # type: ignore[misc]

    hypothesis = GraspHypothesis(
        xyz=(0.1, 0.2, 0.3),
        xyzw=(0.0, 0.0, 0.0, 1.0),
        width_m=0.05,
        quality=0.9,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        hypothesis.quality = 0.1  # type: ignore[misc]
