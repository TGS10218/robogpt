"""Vision depth lookback and the web-api click window must describe one window.

The packages cannot import each other (separate images). The numbers are
copied on purpose; this test is what keeps the copies from drifting.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from rokey_p2.application.detection_registry import frames_to_cover_ttl
from rokey_p2.application.pnp_config import CLICK_LOOKBACK_S as API_LOOKBACK_S

ROOT = Path(__file__).resolve().parents[1]
VISION = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision"


def _load_detection_pose():
    module_name = "rokey_p2_vision.detection_pose"
    spec = importlib.util.spec_from_file_location(module_name, VISION / "detection_pose.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load detection_pose")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def test_lookback_seconds_match_across_packages() -> None:
    pose = _load_detection_pose()
    assert pose.CLICK_LOOKBACK_S == API_LOOKBACK_S


def test_node_frame_count_matches_registry_formula_at_the_depth_window() -> None:
    pose = _load_detection_pose()
    assert pose.CLICK_LOOKBACK_FRAMES == frames_to_cover_ttl(API_LOOKBACK_S)
    assert pose.CLICK_LOOKBACK_HZ == 30.0
    assert pose.CLICK_LOOKBACK_SLACK_FRAMES == 30
