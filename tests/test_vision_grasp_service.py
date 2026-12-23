"""`GetGraspCandidates` — the decisions between the detection and the geometry.

`propose_grasps` is covered by `tests/test_grasp_geometry.py`; it says in its
own docstring that it "does not select instances, check stamps, or truncate".
This file guards the part that does, because each of those is a way of
answering a grasp request with something the camera never saw:

- a reply that reports `found = returned` whether or not it cut the list, so a
  caller tuning `max_candidates` cannot tell "that is all there is" from
  "there were more";
- a candidate stamped *now* rather than with the frame it was measured in —
  the adapter resolves TF at that stamp (ADR 0004 revision ⑦), so a fresh
  stamp asks the arm to place a pose against a moment that never held it;
- `success=true` with an empty list, which makes "no graspable segment here"
  and "the planner never ran" the same answer on the wire;
- `semantic_part` filled with a guess, which would read as an observation.

`detection_node.py` imports rclpy, so the callback around this module is
checked by AST the same way `tests/test_vision_detection_pose.py` checks the
pose callback.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
VISION_PKG = ROOT / "ros2" / "rokey_p2_vision"
VISION = VISION_PKG / "rokey_p2_vision"
NODE_PATH = VISION / "detection_node.py"
SERVICE_PATH = VISION / "grasp_service.py"
SRV_PATH = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "GetGraspCandidates.srv"
CANDIDATE_MSG = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "GraspCandidate.msg"

if str(VISION_PKG) not in sys.path:
    # Imported as a package, not by path: `grasp_service` reaches the geometry
    # with `from rokey_p2_vision.grasp import propose_grasps`, and loading it
    # by path would let that import line rot without any test noticing.
    sys.path.insert(0, str(VISION_PKG))

# `tests/test_grasp_geometry.py` collects first and builds *synthetic*
# `rokey_p2_vision` and `rokey_p2_vision.grasp` modules in `sys.modules` so it
# can load `geometry.py` without a package import. Those stubs have no
# `propose_grasps` attribute, so importing `grasp_service` on top of them fails
# with `ImportError: cannot import name 'propose_grasps'` — in the full run
# only, never when this file runs alone. Dropping them makes the import below
# the real one; that file holds its own references from its own import and does
# not read `sys.modules` again.
for _stub in [
    name for name in sys.modules if name == "rokey_p2_vision" or name.startswith("rokey_p2_vision.")
]:
    del sys.modules[_stub]

from rokey_p2_vision import grasp_service  # noqa: E402
from rokey_p2_vision.grasp.types import GraspHypothesis, GraspRegion  # noqa: E402

DEFAULT_MAX_CANDIDATES = grasp_service.DEFAULT_MAX_CANDIDATES
STRATEGY_V1 = grasp_service.STRATEGY_V1
SLAB_FOUND = 32

IMAGE_WIDTH = 120
IMAGE_HEIGHT = 90
FX = FY = 300.0
DEPTH_SCALE = 0.001


def _blank_depth() -> list[list[int]]:
    return [[0] * IMAGE_WIDTH for _ in range(IMAGE_HEIGHT)]


def _slab_depth() -> list[list[int]]:
    """One flat object on an empty table — enough hypotheses to exercise cuts.

    Truncation tests need ``found`` larger than every limit they ask for.
    Skeleton+antipodal keeps up to ``MAX_KEEP`` (32) on this slab.
    """

    depth = _blank_depth()
    for row in range(30, 60):
        for column in range(40, 80):
            depth[row][column] = 400
    return depth


def _intrinsics() -> dict[str, float]:
    return {
        "fx": FX,
        "fy": FY,
        "cx": IMAGE_WIDTH / 2.0,
        "cy": IMAGE_HEIGHT / 2.0,
        "width": IMAGE_WIDTH,
        "height": IMAGE_HEIGHT,
    }


def detection(detection_id: str = "17.5:0", label: str = "hammer", **box: float):
    """A stand-in shaped like the real `Detection.msg`: **flat** x/y/width/height.

    Same shape, and the same reason, as the pose service's fixture: there is no
    nested `bbox` on the wire, and a fake that invents one passes CI and raises
    `AttributeError` on the first real message.
    """

    fields = {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0, **box}
    return SimpleNamespace(detection_id=detection_id, label=label, **fields)


def candidate_stub():
    """A stand-in for `GraspCandidate.msg`, nested `pose` included."""

    position = SimpleNamespace(x=0.0, y=0.0, z=0.0)
    orientation = SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0)
    return SimpleNamespace(
        header=None,
        detection_id="",
        label="",
        pose=SimpleNamespace(position=position, orientation=orientation),
        width=0.0,
        quality=0.0,
        strategy="",
        semantic_part="",
        has_support_surface=False,
        support_surface_point=SimpleNamespace(x=0.0, y=0.0, z=0.0),
    )


def _msg_fields(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            names.add(parts[1])
    return names


def slab_region(label: str = "hammer") -> GraspRegion:
    return grasp_service.region_for(
        detection(label=label),
        depth=_slab_depth(),
        intrinsics=_intrinsics(),
        depth_scale=DEPTH_SCALE,
    )


class TestTheFixtures:
    def test_the_candidate_stub_carries_the_real_message_fields(self):
        assert _msg_fields(CANDIDATE_MSG) <= set(vars(candidate_stub()))

    def test_the_candidate_stub_invents_nothing(self):
        assert set(vars(candidate_stub())) <= _msg_fields(CANDIDATE_MSG)

    def test_the_slab_scene_still_produces_more_than_any_limit_asked_for(self):
        # If geometry changes and this drops to 1, the truncation tests below
        # would pass without ever truncating. They must fail here first.
        assert grasp_service.plan(slab_region(), max_candidates=0).found == SLAB_FOUND


class TestRegionFor:
    def test_the_bbox_is_read_flat_not_nested(self):
        region = grasp_service.region_for(
            detection(x=0.1, y=0.2, width=0.3, height=0.4),
            depth=_slab_depth(),
            intrinsics=_intrinsics(),
            depth_scale=DEPTH_SCALE,
        )
        assert (region.x, region.y, region.width, region.height) == (0.1, 0.2, 0.3, 0.4)

    def test_the_scale_is_carried_not_assumed(self):
        region = grasp_service.region_for(
            detection(), depth=_slab_depth(), intrinsics=_intrinsics(), depth_scale=0.00025
        )
        assert region.depth_scale == 0.00025

    def test_the_intrinsics_are_the_caller_s_not_derived(self):
        intrinsics = _intrinsics() | {"fx": 911.0, "cx": 7.0}
        region = grasp_service.region_for(
            detection(), depth=_slab_depth(), intrinsics=intrinsics, depth_scale=DEPTH_SCALE
        )
        assert (region.fx, region.cx) == (911.0, 7.0)

    def test_the_label_travels_with_the_region(self):
        assert slab_region(label="screwdriver").label == "screwdriver"


class TestPlan:
    def test_found_counts_what_the_planner_produced_not_what_survived_the_cut(self):
        planned = grasp_service.plan(slab_region(), max_candidates=2)
        assert len(planned.candidates) == 2
        assert planned.found == SLAB_FOUND

    def test_zero_means_the_server_default_not_no_limit(self):
        planned = grasp_service.plan(slab_region(), max_candidates=0)
        assert len(planned.candidates) == DEFAULT_MAX_CANDIDATES

    def test_asking_for_more_than_exists_is_not_an_error(self):
        planned = grasp_service.plan(slab_region(), max_candidates=255)
        assert len(planned.candidates) == planned.found == SLAB_FOUND

    def test_the_kept_ones_are_the_best_ones_in_order(self):
        planned = grasp_service.plan(slab_region(), max_candidates=4)
        qualities = [hypothesis.quality for hypothesis in planned.candidates]
        assert qualities == sorted(qualities, reverse=True)
        cut = grasp_service.plan(slab_region(), max_candidates=11).candidates
        assert planned.candidates == cut[:4]

    def test_an_empty_scene_plans_nothing_rather_than_inventing_a_pose(self):
        region = grasp_service.region_for(
            detection(), depth=_blank_depth(), intrinsics=_intrinsics(), depth_scale=DEPTH_SCALE
        )
        planned = grasp_service.plan(region, max_candidates=0)
        assert planned.found == 0
        assert planned.candidates == []


class TestTruncationTrace:
    def test_it_reports_the_cut(self):
        trace = grasp_service.truncation_trace(11, 2, 2)
        assert "found=11" in trace
        assert "returned=2" in trace
        assert "limit=2" in trace

    def test_zero_reads_back_as_the_default_not_as_zero(self):
        assert f"limit={DEFAULT_MAX_CANDIDATES}" in grasp_service.truncation_trace(3, 3, 0)

    def test_the_strategy_is_named_so_a_reply_can_be_told_apart_later(self):
        assert f"strategy={STRATEGY_V1}" in grasp_service.truncation_trace(1, 1, 1)


class TestFillCandidate:
    def hypothesis(self) -> GraspHypothesis:
        return GraspHypothesis(
            xyz=(0.01, -0.02, 0.4),
            xyzw=(0.0, 0.0, 0.7071067811865476, 0.7071067811865476),
            width_m=0.0347,
            quality=0.8573,
        )

    def test_the_header_is_the_detection_frame_s_not_a_new_one(self):
        header = SimpleNamespace(stamp=SimpleNamespace(sec=17, nanosec=5), frame_id="camera")
        filled = grasp_service.fill_candidate(
            candidate_stub(), self.hypothesis(), header=header, detection=detection()
        )
        assert filled.header is header

    def test_the_pose_is_the_hypothesis_not_a_rounded_copy(self):
        hypothesis = self.hypothesis()
        filled = grasp_service.fill_candidate(
            candidate_stub(),
            hypothesis,
            header=SimpleNamespace(stamp=None, frame_id="camera"),
            detection=detection(),
        )
        assert (filled.pose.position.x, filled.pose.position.y, filled.pose.position.z) == (
            hypothesis.xyz
        )
        assert (
            filled.pose.orientation.x,
            filled.pose.orientation.y,
            filled.pose.orientation.z,
            filled.pose.orientation.w,
        ) == hypothesis.xyzw

    def test_width_is_the_gripper_opening_not_the_bbox_width(self):
        # `GraspCandidate.width` and `Detection.width` are different quantities
        # with the same name (`GraspCandidate.msg` says so). The detection here
        # is a full-frame box, so a mix-up would read 1.0.
        filled = grasp_service.fill_candidate(
            candidate_stub(),
            self.hypothesis(),
            header=SimpleNamespace(stamp=None, frame_id="camera"),
            detection=detection(width=1.0),
        )
        assert filled.width == pytest.approx(0.0347)

    def test_the_identifying_fields_come_from_the_detection(self):
        filled = grasp_service.fill_candidate(
            candidate_stub(),
            self.hypothesis(),
            header=SimpleNamespace(stamp=None, frame_id="camera"),
            detection=detection(detection_id="99.1:3", label="screwdriver"),
        )
        assert (filled.detection_id, filled.label) == ("99.1:3", "screwdriver")

    def test_semantic_part_stays_empty_rather_than_guessing_one(self):
        filled = grasp_service.fill_candidate(
            candidate_stub(),
            self.hypothesis(),
            header=SimpleNamespace(stamp=None, frame_id="camera"),
            detection=detection(),
        )
        assert filled.semantic_part == ""

    def test_missing_support_is_origin_not_a_refusal(self):
        header = SimpleNamespace(stamp=SimpleNamespace(sec=17, nanosec=5), frame_id="camera")
        filled = grasp_service.fill_candidate(
            candidate_stub(), self.hypothesis(), header=header, detection=detection()
        )
        assert filled.has_support_surface is False
        assert (
            filled.support_surface_point.x,
            filled.support_surface_point.y,
            filled.support_surface_point.z,
        ) == (
            0.0,
            0.0,
            0.0,
        )
        assert filled.header is header
        assert (filled.header.stamp.sec, filled.header.stamp.nanosec) == (17, 5)

    def test_a_support_contact_is_copied_in_the_camera_frame(self):
        filled = grasp_service.fill_candidate(
            candidate_stub(),
            self.hypothesis(),
            header=SimpleNamespace(stamp=SimpleNamespace(sec=17, nanosec=5), frame_id="camera"),
            detection=detection(),
            support_surface_point=(0.04, -0.01, 0.500),
        )
        assert filled.has_support_surface is True
        assert filled.support_surface_point.x == pytest.approx(0.04)
        assert filled.support_surface_point.y == pytest.approx(-0.01)
        assert filled.support_surface_point.z == pytest.approx(0.500)
        # The grasp pose itself is unchanged — contact is a second point.
        assert (filled.pose.position.x, filled.pose.position.y, filled.pose.position.z) == (
            self.hypothesis().xyz
        )

    def test_the_strategy_tag_is_the_one_the_srv_names(self):
        assert f'"{STRATEGY_V1}"' in SRV_PATH.read_text(encoding="utf-8")


class TestNoCandidateMessage:
    def test_it_names_the_object_that_could_not_be_grasped(self):
        message = grasp_service.no_candidate_message(detection(label="screwdriver"), slab_region())
        assert "screwdriver" in message

    def test_it_is_not_empty_so_a_refusal_never_arrives_bare(self):
        assert grasp_service.no_candidate_message(detection(), slab_region()).strip()


class TestTheModuleStaysPure:
    def test_the_geometry_it_planned_with_is_the_real_one(self):
        # A stubbed package would make every number below meaningless while
        # every test still passed, which is how the full-run import failure
        # (see the sys.modules note at the top) could have been "fixed" wrong.
        assert grasp_service.propose_grasps.__module__ == "rokey_p2_vision.grasp.geometry"

    def test_it_imports_no_ros_runtime(self):
        tree = ast.parse(SERVICE_PATH.read_text(encoding="utf-8"))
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
        assert not modules & {"rclpy", "sensor_msgs", "rokey_p2_interfaces", "numpy", "cv2"}


class TestTheCallback:
    """The rclpy side, read as source. `detection_node` cannot be imported here."""

    @staticmethod
    def callback() -> ast.FunctionDef:
        for node in ast.walk(ast.parse(NODE_PATH.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name == "_on_get_grasp_candidates":
                return node
        raise AssertionError("_on_get_grasp_candidates is gone")

    @staticmethod
    def _calls(node: ast.AST) -> list[str]:
        names = []
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    names.append(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    names.append(child.func.attr)
        return names

    def test_the_service_is_registered_under_its_own_name(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        assert 'GRASP_CANDIDATES_SERVICE = "/rokey/vision/get_grasp_candidates"' in source
        assert "GetGraspCandidates, GRASP_CANDIDATES_SERVICE" in source

    def test_the_freshness_budget_is_actually_checked(self):
        assert "freshness_problem" in self._calls(self.callback())

    def test_the_instance_is_selected_rather_than_taken_first(self):
        assert "select_detection" in self._calls(self.callback())
        assert "array_for_grasp_request" in self._calls(self.callback())

    def test_planning_happens_after_the_gates_not_before(self):
        body = self.callback().body
        gates = [
            index
            for index, statement in enumerate(body)
            if "freshness_problem" in self._calls(statement)
            or "select_detection" in self._calls(statement)
        ]
        planning = [
            index for index, statement in enumerate(body) if "plan" in self._calls(statement)
        ]
        assert gates and planning
        assert max(gates) < min(planning)

    def test_an_empty_plan_is_a_refusal_not_an_empty_success(self):
        source = ast.get_source_segment(NODE_PATH.read_text(encoding="utf-8"), self.callback())
        assert source is not None
        refusal = source.index("no_candidate_message")
        success = source.index("answer.success = True")
        assert refusal < success

    def test_the_web_plane_registry_is_not_wired_into_the_ros_node(self):
        # #493's registry lives in `application/` and is keyed to the web
        # plane's clock and lifetime. The node has its own `FrameCache`; using
        # both would put two different windows behind one detection_id.
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "detection_registry" not in source
        assert "rokey_p2." not in source

    def test_the_cost_of_blocking_the_executor_is_reported(self):
        # Planning runs on the thread that also runs inference (single-threaded
        # spin, no callback groups), so a long call drops frames that
        # `dropped_total` never counts. The caller sees the number instead.
        source = ast.get_source_segment(NODE_PATH.read_text(encoding="utf-8"), self.callback())
        assert source is not None
        assert "planning_ms" in source

    def test_table_removal_runs_after_the_gates_and_before_plan(self):
        body = self.callback().body
        gates = [
            index
            for index, statement in enumerate(body)
            if "freshness_problem" in self._calls(statement)
            or "select_detection" in self._calls(statement)
        ]
        strip = [
            index
            for index, statement in enumerate(body)
            if "apply_table_removal" in self._calls(statement)
        ]
        planning = [
            index for index, statement in enumerate(body) if "plan" in self._calls(statement)
        ]
        assert gates and strip and planning
        assert max(gates) < min(strip) < min(planning)

    def test_a_missing_support_plane_is_not_a_refusal(self):
        source = ast.get_source_segment(NODE_PATH.read_text(encoding="utf-8"), self.callback())
        assert source is not None
        assert "apply_table_removal" in source
        assert "frame.depth if removal.support is None else" in source or (
            "removal.depth if removal.support is not None else frame.depth" in source
        )
        refuse_on_table = (
            "if removal.support is None:\n            return self._refuse_grasp"
            in source.replace("\r\n", "\n")
        )
        assert not refuse_on_table

    def test_planes_are_fit_once_per_stamp(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "_support_planes_stamp" in source
        assert "sequential_support_planes" in self._calls(self.callback())
        callback = ast.get_source_segment(source, self.callback())
        assert callback is not None
        assert "_support_planes_stamp != stamp" in callback

    def test_the_trace_records_whether_a_support_plane_was_found(self):
        source = ast.get_source_segment(NODE_PATH.read_text(encoding="utf-8"), self.callback())
        assert source is not None
        assert "table=ok" in source
        assert "table=none" in source

    def test_the_node_does_not_seat_after_plan(self):
        """Insert depth is geometry's. A second drop on the support would
        walk past the bite.
        """

        body = self.callback().body
        planning = [
            index for index, statement in enumerate(body) if "plan" in self._calls(statement)
        ]
        seating = [
            index
            for index, statement in enumerate(body)
            if "seat_point_on_support" in self._calls(statement)
        ]
        assert planning
        assert not seating
        source = ast.get_source_segment(NODE_PATH.read_text(encoding="utf-8"), self.callback())
        assert source is not None
        assert "seat_point_on_support" not in source
        assert "seated=" not in source
        assert "event=volume_center" not in source
        assert "_PAD_CLEARANCE_M" not in source

    def test_the_callback_projects_support_and_drops_punch_through(self):
        calls = self._calls(self.callback())
        assert "punches_through_support" in calls
        assert "project_point_onto_support" in calls
        assert "fill_candidate" in calls
        source = ast.get_source_segment(NODE_PATH.read_text(encoding="utf-8"), self.callback())
        assert source is not None
        assert "array.header" in source

    def test_the_vision_node_does_not_import_tf2(self):
        tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"), filename=str(NODE_PATH))
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        assert roots.isdisjoint({"tf2", "tf2_ros", "tf2_geometry_msgs"})
