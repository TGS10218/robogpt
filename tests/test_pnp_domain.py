"""P&P value objects — the properties that stop a bad request being expressible.

This is the domain layer only: no ports, no use case, no adapters. What it
guards is narrow but load-bearing:

- **`PickTarget` cannot carry a pose.** ADR 0004 decision 1 keeps coordinates
  out of the web plane by routing `movel` through its own service; a target
  schema with a pose field would reopen exactly that door, and it would look
  like a convenience rather than a bypass.
- **`PickAndPlaceConfig` has no defaults.** Every field is a measured or agreed
  operating value. A default here is a number nobody chose deciding how fast
  the arm moves, how hard it grips, or how stale an observation may be.
- **`STEP_ORDER` is the numbering `RuntimeSnapshot.step` publishes** (decision
  5). Reordering it renumbers a field other planes read.

Ported from `feature/pse` with the module docstring corrected: it claimed a CI
invariant that does not exist.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from rokey_p2.domain.pick_and_place import (
    STEP_ORDER,
    GraspCandidate,
    MotionStage,
    PickAndPlaceConfig,
    PickAndPlaceOutcome,
    PickAndPlaceStep,
    PickTarget,
    TargetChooser,
    step_number,
)
from rokey_p2.domain.robot import RobotCommandKind

ROOT = Path(__file__).resolve().parents[1]

CONFIG_FIELDS = (
    "pre_grasp_offset_mm",
    "pre_close_ratio",
    "attempt_budget",
    "speed_ratio",
    "accel_ratio",
    "max_age_ms",
    "rg2_stroke_max_m",
    "grip_force_n",
    "motion_timeout_ms",
    "place_pose_mm",
)

VALID_CONFIG = {
    "pre_grasp_offset_mm": 60.0,
    "pre_close_ratio": 1.5,
    "attempt_budget": 3,
    "speed_ratio": 0.2,
    "accel_ratio": 0.2,
    "max_age_ms": 500.0,
    "rg2_stroke_max_m": 0.11,
    "grip_force_n": 20.0,
    "motion_timeout_ms": 8000,
    "place_pose_mm": (350.0, -100.0, 50.0),
    "place_above_mm": 30.0,
}


class TestPickTarget:
    def test_it_has_no_pose_fields(self):
        # The ADR 0004 boundary as a schema property: there is nowhere to put a
        # coordinate, so the web plane cannot send one even by accident.
        forbidden = {"pose", "position", "position_m", "orientation", "orientation_xyzw", "posx"}
        assert not (set(PickTarget.model_fields) & forbidden)

    def test_it_refuses_unknown_fields_rather_than_dropping_them(self):
        # `extra="forbid"`. A silently ignored `position_m=` would read as
        # accepted by whoever sent it.
        with pytest.raises(ValidationError):
            PickTarget(label="hammer", chosen_by=TargetChooser.OPERATOR, position_m=(0, 0, 0))

    def test_who_chose_it_is_required(self):
        # Approval hangs on this (decision 3); a default would silently make
        # every unlabelled request skip or enter the queue.
        with pytest.raises(ValidationError):
            PickTarget(label="hammer")

    def test_an_id_and_a_label_are_both_optional_but_emptiness_is_visible(self):
        assert PickTarget(chosen_by=TargetChooser.OPERATOR).is_empty is True
        assert PickTarget(label="hammer", chosen_by=TargetChooser.OPERATOR).is_empty is False
        assert PickTarget(detection_id="17.5:0", chosen_by=TargetChooser.OPERATOR).is_empty is False

    def test_the_id_wins_the_description_when_both_are_given(self):
        target = PickTarget(detection_id="17.5:0", label="hammer", chosen_by=TargetChooser.OPERATOR)
        assert target.describe() == "17.5:0"

    def test_it_is_frozen(self):
        target = PickTarget(label="hammer", chosen_by=TargetChooser.OPERATOR)
        with pytest.raises(ValidationError):
            target.label = "screwdriver"

    def test_the_two_choosers_are_the_only_ones(self):
        # A third value would need its own approval rule; the use case branches
        # on exactly these.
        assert {item.value for item in TargetChooser} == {"operator", "automatic"}


class TestGraspCandidate:
    def candidate(self, **overrides):
        fields = {
            "frame_id": "camera_color_optical_frame",
            "detection_id": "17.5:0",
            "label": "hammer",
            "position_m": (0.1, -0.02, 0.4),
            "orientation_xyzw": (0.0, 0.0, 0.0, 1.0),
            "width_m": 0.035,
            "quality": 0.86,
        }
        return GraspCandidate(**{**fields, **overrides})

    def test_the_frame_is_required_and_non_empty(self):
        # A candidate without a frame is a pose in no particular space, and the
        # thing downstream of it drives an arm.
        with pytest.raises(ValidationError):
            self.candidate(frame_id="")

    @pytest.mark.parametrize("bad", [-0.001, -1.0])
    def test_a_negative_width_is_refused(self, bad):
        with pytest.raises(ValidationError):
            self.candidate(width_m=bad)

    @pytest.mark.parametrize("bad", [-0.1, 1.1])
    def test_quality_outside_zero_to_one_is_refused(self, bad):
        # The use case sorts and thresholds on this; a 3.0 would outrank every
        # real candidate.
        with pytest.raises(ValidationError):
            self.candidate(quality=bad)

    def test_zero_width_is_allowed_because_the_srv_uses_it_as_a_sentinel(self):
        assert self.candidate(width_m=0.0).width_m == 0.0

    def test_an_omitted_stamp_is_unset_not_now(self):
        # `(0, 0)` is the only default this type is allowed: it means "no
        # observation instant", and TF must refuse it rather than asking for
        # the latest transform (eye-in-hand).
        got = self.candidate()
        assert (got.stamp_sec, got.stamp_nanosec) == (0, 0)

    def test_a_stamp_is_copied_when_given(self):
        got = self.candidate(stamp_sec=17, stamp_nanosec=5)
        assert (got.stamp_sec, got.stamp_nanosec) == (17, 5)

    def test_it_mirrors_the_message_fields(self):
        message = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "GraspCandidate.msg"
        declared = set()
        for line in message.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            parts = line.split()
            if len(parts) >= 2:
                declared.add(parts[1])
        # `header` becomes `frame_id`; `pose` is split into position/orientation.
        # Pose stays domain-only: the WS view does not carry it.
        mirrored = set(GraspCandidate.model_fields)
        for name in (
            "detection_id",
            "label",
            "quality",
            "strategy",
            "semantic_part",
            "has_support_surface",
        ):
            assert name in declared and name in mirrored
        assert "width" in declared and "width_m" in mirrored
        assert "support_surface_point" in declared and "support_surface_point_m" in mirrored

    def test_semantic_part_is_optional_and_defaults_empty(self):
        assert self.candidate().semantic_part == ""
        assert self.candidate(semantic_part="handle").semantic_part == "handle"

    def test_missing_support_defaults_to_origin(self):
        got = self.candidate()
        assert got.has_support_surface is False
        assert got.support_surface_point_m == (0.0, 0.0, 0.0)

    def test_the_web_view_does_not_carry_the_support_point(self):
        from rokey_p2.schemas.grasp import GraspChosenView

        assert "has_support_surface" not in GraspChosenView.model_fields
        assert "support_surface_point_m" not in GraspChosenView.model_fields
        view = GraspChosenView.from_candidate(
            self.candidate(has_support_surface=True, support_surface_point_m=(0.11, -0.03, 0.48))
        )
        assert view is not None
        dumped = view.model_dump()
        assert "has_support_surface" not in dumped
        assert "support_surface_point" not in dumped
        assert "support_surface_point_m" not in dumped
        chosen = (ROOT / "shared" / "types.ts").read_text(encoding="utf-8")
        block = chosen.split("export interface GraspChosen {", 1)[1].split("}", 1)[0]
        assert "has_support" not in block
        assert "support_surface" not in block

    def test_pose_aliases_are_still_forbidden_on_the_domain_model(self):
        with pytest.raises(ValidationError):
            self.candidate(pose={"x": 1})
        with pytest.raises(ValidationError):
            self.candidate(posx=[1, 2, 3, 4, 5, 6])


class TestConfig:
    def test_a_full_config_is_accepted(self):
        assert PickAndPlaceConfig(**VALID_CONFIG).attempt_budget == 3

    @pytest.mark.parametrize("field", CONFIG_FIELDS)
    def test_every_field_is_required(self, field):
        """No defaults, one field at a time.

        Asserting "the model has no defaults" in one line would pass if a
        default were added and the assertion loosened; dropping each field in
        turn names which one regressed.
        """

        missing = {k: v for k, v in VALID_CONFIG.items() if k != field}
        with pytest.raises(ValidationError):
            PickAndPlaceConfig(**missing)

    @pytest.mark.parametrize(
        ("field", "bad"),
        [
            ("pre_grasp_offset_mm", 0.0),
            ("pre_close_ratio", 0.0),
            ("pre_close_ratio", 1.0),
            ("attempt_budget", 0),
            ("speed_ratio", 0.0),
            ("speed_ratio", 1.5),
            ("accel_ratio", 0.0),
            ("accel_ratio", 1.5),
            ("max_age_ms", 0.0),
            ("rg2_stroke_max_m", 0.0),
            ("grip_force_n", 0.0),
            ("grip_force_n", 2.9),
            ("grip_force_n", 40.1),
            ("motion_timeout_ms", 0),
        ],
    )
    def test_values_outside_the_stated_range_are_refused(self, field, bad):
        with pytest.raises(ValidationError):
            PickAndPlaceConfig(**{**VALID_CONFIG, field: bad})

    def test_the_source_declares_no_field_defaults(self):
        # The parametrised test above would still pass if a default were added
        # to a field that another test happens to supply. This reads the file.
        source = (ROOT / "src" / "rokey_p2" / "domain" / "pick_and_place.py").read_text(
            encoding="utf-8"
        )
        body = source.split("class PickAndPlaceConfig", 1)[1].split("class ", 1)[0]
        assert "default=" not in body
        assert "default_factory" not in body


class TestSteps:
    def test_the_order_is_the_numbering_other_planes_read(self):
        assert step_number(PickAndPlaceStep.PLAN) == 0
        assert step_number(PickAndPlaceStep.DONE) == len(STEP_ORDER) - 1
        assert list(STEP_ORDER) == sorted(STEP_ORDER, key=step_number)

    def test_the_order_has_no_repeats(self):
        assert len(set(STEP_ORDER)) == len(STEP_ORDER)

    def test_pre_close_names_the_transition_without_renumbering_runtime(self):
        assert PickAndPlaceStep.PRE_CLOSE not in STEP_ORDER
        assert step_number(PickAndPlaceStep.PRE_CLOSE) == step_number(PickAndPlaceStep.APPROACH)

    @pytest.mark.parametrize("step", [PickAndPlaceStep.NEEDS_REVIEW, PickAndPlaceStep.FAILED])
    def test_the_terminal_failures_are_not_in_the_order(self, step):
        # They are outcomes, not positions on the way to DONE. Numbering them
        # would put "failed" somewhere between two normal steps.
        assert step not in STEP_ORDER
        with pytest.raises(ValueError):
            step_number(step)

    def test_every_motion_stage_is_a_pose_the_adapter_derives(self):
        assert {item.value for item in MotionStage} == {
            "pre_grasp",
            "grasp",
            "lift",
            "place_above",
            "place",
            "retract",
        }


class TestOutcome:
    def test_only_done_reads_as_ok(self):
        for step in PickAndPlaceStep:
            outcome = PickAndPlaceOutcome(task_id="t-1", step=step)
            assert outcome.ok is (step is PickAndPlaceStep.DONE)

    def test_a_task_id_is_required(self):
        with pytest.raises(ValidationError):
            PickAndPlaceOutcome(step=PickAndPlaceStep.DONE)

    def test_the_review_item_is_absent_rather_than_empty_when_there_is_none(self):
        # `None` and `""` would both be falsy, and only one of them means "this
        # never went to the queue".
        assert PickAndPlaceOutcome(task_id="t-1", step=PickAndPlaceStep.DONE).review_item_id is None


class TestTheLayerBoundary:
    """ADR 0004 decision 1 and the layering rules, read from code not prose.

    The first version of these two greppd the raw file text and failed on this
    package's own docstrings — the sentences that *state* the rule matched the
    search for breaking it. Both now walk the AST: imports, identifiers and
    string constants that are not docstrings. A checker's first finding is its
    own bug until shown otherwise.
    """

    @staticmethod
    def _docstrings(tree: ast.AST) -> set[int]:
        """`id()` of every node that is a docstring, so prose is skipped."""

        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                body = getattr(node, "body", [])
                if (
                    body
                    and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)
                ):
                    found.add(id(body[0].value))
        return found

    def test_the_web_plane_does_not_name_the_movel_service(self):
        """`movel` is reachable only through its own service (ADR 0004 decision 1).

        A client for it here would put arbitrary target poses back on the web
        plane's side of the boundary — the exact thing the four-command
        allowlist exists to prevent.

        **What is forbidden is the ROS artifact, not the verb.** The first
        version of this test also matched `move_line`, and the P&P use case
        tripped it on `MotionExecutor.move_line(...)` — a *port method*, which
        is the indirection this rule wants, not a breach of it. The service
        itself can only be reached by naming the generated type `MoveLine` or
        the service path, so those are what this looks for.
        """

        pattern = re.compile(r"\bMoveLine\b|/robot_control_node/move_line")
        hits: list[str] = []
        for path in sorted((ROOT / "src" / "rokey_p2").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            prose = self._docstrings(tree)
            for node in ast.walk(tree):
                name = None
                if isinstance(node, ast.Name):
                    name = node.id
                elif isinstance(node, ast.Attribute):
                    name = node.attr
                elif isinstance(node, ast.alias):
                    name = node.name
                elif isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                    name = node.name
                elif (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and id(node) not in prose
                ):
                    # A service name in a string is a client in all but syntax.
                    name = node.value
                if name and pattern.search(name):
                    hits.append(f"{path.relative_to(ROOT)}: {name!r}")
        assert hits == [], f"src/rokey_p2/ must not name the movel service: {hits}"

    def test_robot_command_kind_has_no_conveyor_and_keeps_gripper_open(self):
        values = {kind.value for kind in RobotCommandKind}
        assert values == {"home", "jog", "stop", "gripper_open", "emergency_stop"}
        assert "conveyor_start" not in RobotCommandKind.__members__
        assert "conveyor_start" not in values

    def test_the_domain_imports_no_ros_and_no_provider_sdk(self):
        source = (ROOT / "src" / "rokey_p2" / "domain" / "pick_and_place.py").read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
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
        assert not modules & {"rclpy", "rokey_p2_interfaces", "geometry_msgs", "numpy", "cv2"}
        # The docstring names the message it mirrors; that is documentation, not
        # a dependency, and the import check above is what decides.
        assert modules <= {"enum", "math", "pydantic", "rokey_p2"}


class TestTheConfigFileAndTheModelAgree:
    """The YAML a deployment edits and the model that validates it.

    `application/pnp_config.py` now reads the file. The file and the model can
    still drift on keys the loader does not validate, and they already had:
    `workspace_bounds_mm` sits in the YAML and is not a field of
    `PickAndPlaceConfig`, because the **node** consumes that one as a ROS
    parameter.

    That is legitimate and it is also exactly how a key gets added to one side
    and forgotten on the other. `place_pose_mm` is the reverse case caught the
    hard way: `MotionStage.PLACE` existed and had nowhere to read a destination
    from.
    """

    NODE_SIDE_KEYS = {
        # Read by robot_control_node as `move_line_workspace_bounds_mm`, not by
        # the use case. Same file because it is the same rig, same units.
        "workspace_bounds_mm",
        # The width verdict is computed where both widths are — the device
        # side, in `handle_gripper_command`. The use case never sees a
        # tolerance: it passes a planned width down and reads a verdict back,
        # and putting the number in `PickAndPlaceConfig` would mean carrying it
        # through a port that has no place for it.
        "width_tolerance_m",
    }

    @staticmethod
    def config_keys() -> set[str]:
        import yaml

        text = (ROOT / "config" / "pick_and_place.yaml").read_text(encoding="utf-8")
        return set(yaml.safe_load(text)["pick_and_place"])

    def test_every_model_field_has_a_key_in_the_file(self):
        missing = set(PickAndPlaceConfig.model_fields) - self.config_keys()
        assert missing == set(), f"the model needs values the file does not offer: {missing}"

    def test_every_file_key_is_a_model_field_or_declared_node_side(self):
        extra = self.config_keys() - set(PickAndPlaceConfig.model_fields) - self.NODE_SIDE_KEYS
        assert extra == set(), (
            "the file carries values nothing validates; add the field or list it "
            f"as node-side with a reason: {extra}"
        )

    def test_the_undecided_values_are_null_not_guessed(self):
        # A number here would be a value nobody measured arriving as though it
        # had been configured — the shape of the 09-08 incident.
        import yaml

        text = (ROOT / "config" / "pick_and_place.yaml").read_text(encoding="utf-8")
        values = yaml.safe_load(text)["pick_and_place"]
        for key in ("speed_ratio", "accel_ratio", "grip_force_n", "place_pose_mm"):
            assert values[key] is None, f"{key} was decided without the rig saying so"

    def test_a_config_built_from_the_file_as_it_stands_is_refused(self):
        """Speed, accel and grip force are still `null`, so the use case cannot
        even be constructed. `place_pose_mm: null` is now a valid grasp-only
        config; the refusal here is the unmeasured motion/grip numbers.

        This is the state, not a defect: the code can be written and cannot be
        run until the rig states them. Pinning it here means the day they are
        filled in, this test fails and someone reads why.
        """

        import yaml
        from pydantic import ValidationError

        text = (ROOT / "config" / "pick_and_place.yaml").read_text(encoding="utf-8")
        values = yaml.safe_load(text)["pick_and_place"]
        usable = {k: v for k, v in values.items() if k in PickAndPlaceConfig.model_fields}
        with pytest.raises(ValidationError):
            PickAndPlaceConfig(**usable)


class TestThePlacePose:
    def test_it_is_required(self):
        missing = {k: v for k, v in VALID_CONFIG.items() if k != "place_pose_mm"}
        with pytest.raises(ValidationError):
            PickAndPlaceConfig(**missing)

    def test_it_is_three_numbers_not_six(self):
        # Orientation is deliberately absent; six numbers where three are
        # expected is the kind of thing that reads as valid.
        with pytest.raises(ValidationError):
            PickAndPlaceConfig(
                **{**VALID_CONFIG, "place_pose_mm": (350.0, -100.0, 50.0, 0.0, 0.0, 0.0)}
            )

    def test_a_stated_pose_is_accepted(self):
        config = PickAndPlaceConfig(**{**VALID_CONFIG, "place_pose_mm": (350.0, -100.0, 50.0)})
        assert config.place_pose_mm == (350.0, -100.0, 50.0)

    def test_null_is_grasp_only_not_a_missing_key(self):
        config = PickAndPlaceConfig(**{**VALID_CONFIG, "place_pose_mm": None})
        assert config.place_pose_mm is None
