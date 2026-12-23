"""Grip force: 3–40 N refuse band, WS observation, and vendor ``'i'``/``'d'``.

Config ``grip_force_n`` is the validity criterion. ``OnRobotGripper`` steps
``rgfr`` onto the 2.5 N grid. WS ``grasp.force_n`` still records the request
or an in-band friction-cone estimate (#595), never an invented applied value.
"""

from __future__ import annotations

import ast
import asyncio
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from rokey_p2.adapters.fake import (
    FakeGraspPlanner,
    FakeGripper,
    FakeMotionExecutor,
    FakeProgressSink,
    FakeReviewGate,
    FakeRobotControl,
    FakeRobotStateProbe,
)
from rokey_p2.application.pick_and_place import PickAndPlaceUseCase, observed_grip_force_n
from rokey_p2.application.pnp_config import load_pick_and_place_config
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.pick_and_place import (
    RG2_MAX_FORCE_N,
    RG2_MIN_FORCE_N,
    GraspCandidate,
    PickAndPlaceConfig,
    PickTarget,
    TargetChooser,
    refuse_grip_force_n,
)
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "rokey_p2"
ONROBOT = ROOT / "ros2" / "rokey_p2_robot" / "rokey_p2_robot" / "onrobot.py"
VALID_CONFIG = {
    "pre_grasp_offset_mm": 100.0,
    "pre_close_ratio": 1.5,
    "attempt_budget": 2,
    "speed_ratio": 0.2,
    "accel_ratio": 0.2,
    "max_age_ms": 200.0,
    "rg2_stroke_max_m": 0.110,
    "grip_force_n": 20.0,
    "motion_timeout_ms": 20_000,
    "place_pose_mm": (350.0, -100.0, 50.0),
    "place_above_mm": 30.0,
}

CONFIG = PickAndPlaceConfig(**VALID_CONFIG)
CONNECTED = RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE)


def _candidate() -> GraspCandidate:
    return GraspCandidate(
        frame_id="camera_color_optical_frame",
        stamp_sec=17,
        stamp_nanosec=5,
        detection_id="det-1",
        label="bolt",
        position_m=(0.01, 0.02, 0.35),
        orientation_xyzw=(0.0, 0.0, 0.0, 1.0),
        width_m=0.04,
        quality=0.9,
        strategy="geometry-1d-pca-rg2",
    )


def operator_target() -> PickTarget:
    return PickTarget(detection_id="det-1", chosen_by=TargetChooser.OPERATOR)


class Harness:
    def __init__(
        self,
        *,
        config: PickAndPlaceConfig | None = None,
        cone_force_n: float | str | None = None,
    ) -> None:
        self.planner = FakeGraspPlanner(candidates_by_call=[(_candidate(),)])
        self.motion = FakeMotionExecutor()
        self.gripper = FakeGripper()
        self.probe = FakeRobotStateProbe(standby=True)
        self.review = FakeReviewGate()
        self.progress = FakeProgressSink()
        self.runtime = RuntimeStateStore()
        self.robot = FakeRobotControl(observed=CONNECTED)
        self.use_case = PickAndPlaceUseCase(
            config=config or CONFIG,
            planner=self.planner,
            motion=self.motion,
            gripper=self.gripper,
            probe=self.probe,
            review=self.review,
            progress=self.progress,
            robot=self.robot,
            runtime=self.runtime,
            cone_force_n=cone_force_n,
            id_factory=lambda: "req",
        )

    def run(self, target: PickTarget):
        return asyncio.run(self.use_case.run(target))


def test_the_rg2_band_is_3_to_40_inclusive() -> None:
    assert RG2_MIN_FORCE_N == 3.0
    assert RG2_MAX_FORCE_N == 40.0
    assert refuse_grip_force_n(3.0) is None
    assert refuse_grip_force_n(40.0) is None
    PickAndPlaceConfig(**{**VALID_CONFIG, "grip_force_n": 3.0})
    PickAndPlaceConfig(**{**VALID_CONFIG, "grip_force_n": 40.0})


@pytest.mark.parametrize("bad", [2.9, 40.1, 0.0, -1.0, math.inf, -math.inf, math.nan])
def test_out_of_band_force_is_refused_not_clamped(bad: float) -> None:
    reason = refuse_grip_force_n(bad)
    assert reason is not None
    assert "clamp" not in reason
    with pytest.raises(ValidationError):
        PickAndPlaceConfig(**{**VALID_CONFIG, "grip_force_n": bad})


def test_a_yaml_force_outside_the_band_does_not_become_a_default(tmp_path: Path) -> None:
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
  grip_force_n: 2.9
  place_pose_mm: null
  motion_timeout_ms: 20000
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="not a valid config"):
        load_pick_and_place_config(path)


def test_gate_refuses_a_constructed_out_of_band_config_before_motion() -> None:
    config = PickAndPlaceConfig.model_construct(**{**VALID_CONFIG, "grip_force_n": 2.9})
    h = Harness(config=config)
    outcome = h.run(operator_target())
    assert outcome.ok is False
    assert "outside 3–40" in outcome.message
    assert h.gripper.calls == []
    assert h.motion.calls == []


def test_in_band_cone_is_the_ws_observation_not_the_vendor_send() -> None:
    cone = 12.257  # #595 example mass/μ at rest, still inside 3–40
    h = Harness(cone_force_n=cone)
    outcome = h.run(operator_target())
    assert outcome.ok
    snap = h.use_case.grasp_snapshot()
    assert snap.force_n == pytest.approx(cone)
    assert snap.force_n != CONFIG.grip_force_n
    assert h.gripper.requested_force_n == [
        CONFIG.grip_force_n,
        5.0,
        CONFIG.grip_force_n,
    ]
    assert h.gripper.vendor_force_n == [None, None, None]
    assert h.gripper.calls[0] == "preclose:0.060"
    assert "close:0.000" in h.gripper.calls
    assert "close:0.029" in h.gripper.calls


def test_out_of_band_cone_stays_in_the_log_the_criterion_stays_on_the_wire() -> None:
    h = Harness(cone_force_n=1.2)
    h.run(operator_target())
    assert h.use_case.grasp_snapshot().force_n == pytest.approx(CONFIG.grip_force_n)
    assert h.gripper.vendor_force_n == [None, None, None]


def test_a_cone_refusal_string_is_not_written_as_applied_force() -> None:
    h = Harness(
        cone_force_n="computed 1.23 N is below the RG2 floor 3 N; the hardware band is refused, not raised"
    )
    h.run(operator_target())
    assert h.use_case.grasp_snapshot().force_n == pytest.approx(CONFIG.grip_force_n)


def test_observed_helper_prefers_in_band_cone() -> None:
    assert observed_grip_force_n(criterion_n=20.0, cone_n=8.0) == 8.0
    assert observed_grip_force_n(criterion_n=20.0, cone_n=None) == 20.0
    assert observed_grip_force_n(criterion_n=20.0, cone_n=50.0) == 20.0
    with pytest.raises(ValueError, match="outside 3–40"):
        observed_grip_force_n(criterion_n=2.0)


def test_src_rokey_p2_does_not_import_the_friction_cone_module() -> None:
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "grasp_force" not in node.module
                assert "min_grip_force_n" not in node.module
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "grasp_force" not in alias.name


def test_onrobot_steps_force_with_i_and_d() -> None:
    source = ONROBOT.read_text(encoding="utf-8")
    assert "del force_register" not in source
    assert 'FORCE_INCREASE = "i"' in source
    assert 'FORCE_DECREASE = "d"' in source
    assert "snap_force_register" in source
