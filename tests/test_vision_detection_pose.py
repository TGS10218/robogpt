"""GetDetectionPose — the decisions around the deprojection, with synthetic depth.

`pose.py` is already covered by `tests/test_vision_pose.py`. What this file
guards is everything that decides *whether* to call it, and each of those exists
to stop one way of answering confidently with the wrong number:

- two bolts on the bench and a request for "bolt" — answering with the first
  one sends the gripper to whichever the detector happened to list first;
- depth from a different instant than the bbox — a plausible-looking point that
  is wrong exactly when the scene is moving;
- a frame past its freshness budget — a position the object has already left;
- `depth_scale` unset — metres that are silently millimetres, or the reverse.

detection_node.py imports rclpy, so detection_pose.py is loaded by path the same
way tests/test_vision_publish_gate.py loads publish_gate.py.
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
VISION = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision"
NODE_PATH = VISION / "detection_node.py"


def _load(name: str):
    """Load one rclpy-free vision module by path.

    Registered in `sys.modules` before execution: a `@dataclass(slots=True)`
    resolves its own module during class creation and fails with a bare
    AttributeError if it cannot find itself there.
    """

    module_name = f"rokey_p2_vision.{name}"
    spec = importlib.util.spec_from_file_location(module_name, VISION / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


POSE = _load("detection_pose")
DEPROJECT = _load("pose").deproject_detection_pose

DEFAULT_MAX_AGE_MS = POSE.DEFAULT_MAX_AGE_MS
FRAME_CACHE_SIZE = POSE.FRAME_CACHE_SIZE
FrameCache = POSE.FrameCache
Stamp = POSE.Stamp
bbox_of = POSE.bbox_of
freshness_problem = POSE.freshness_problem
intrinsics_from_camera_info = POSE.intrinsics_from_camera_info
select_detection = POSE.select_detection
stamp_from_detection_id = POSE.stamp_from_detection_id
array_for_grasp_request = POSE.array_for_grasp_request
array_for_snap_grasp = POSE.array_for_snap_grasp
snap_select_id = POSE.snap_select_id
DetectionHistory = POSE.DetectionHistory
CLICK_LOOKBACK_FRAMES = POSE.CLICK_LOOKBACK_FRAMES
CLICK_LOOKBACK_S = POSE.CLICK_LOOKBACK_S
click_lookback_frames = POSE.click_lookback_frames

MS = 1_000_000
SECOND = 1_000_000_000


DETECTION_MSG = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "Detection.msg"


def detection(detection_id: str, label: str, **box: float):
    """A stand-in shaped like the real `Detection.msg`: **flat** x/y/width/height.

    An earlier version of this helper invented a nested `bbox` object. Every
    test passed and the production callback would have raised `AttributeError`
    on the first real message — caught by nothing, because the callback only
    handled `ValueError`. `test_the_fixture_carries_the_real_message_fields`
    is what stops that happening again.
    """

    fields = {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.2, **box}
    return SimpleNamespace(
        detection_id=detection_id,
        label=label,
        confidence=0.9,
        has_position=False,
        position=SimpleNamespace(x=0.0, y=0.0, z=0.0),
        **fields,
    )


def msg_field_names(path: Path) -> set[str]:
    """Field names declared in a .msg file, ignoring comments and constants."""

    names: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or "=" in line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            names.add(parts[1])
    return names


def flat_depth(value: int, width: int = 8, height: int = 6) -> list[list[int]]:
    """Synthetic aligned depth: one distance everywhere, in device units."""

    return [[value] * width for _ in range(height)]


def intrinsics(width: int = 8, height: int = 6) -> dict[str, float | int]:
    return {
        "fx": 400.0,
        "fy": 400.0,
        "cx": width / 2,
        "cy": height / 2,
        "width": width,
        "height": height,
    }


class TestTheFakeMatchesTheRealMessage:
    """The one thing a fake must not simplify away.

    A helper that invents fields the message does not have makes every test
    below meaningless: they exercise a shape that only exists in this file.
    """

    def test_the_fixture_carries_the_real_message_fields(self):
        declared = msg_field_names(DETECTION_MSG)
        sample = vars(detection("d1", "bolt"))
        missing = declared - set(sample)
        assert missing == set(), f"the fake is missing real fields: {sorted(missing)}"

    def test_the_fixture_invents_nothing(self):
        declared = msg_field_names(DETECTION_MSG)
        invented = set(vars(detection("d1", "bolt"))) - declared
        assert invented == set(), f"the fake has fields the message does not: {sorted(invented)}"

    def test_the_bbox_is_flat_not_nested(self):
        # `bbox_of` reads detection.x, not detection.bbox.x.
        declared = msg_field_names(DETECTION_MSG)
        assert {"x", "y", "width", "height"} <= declared
        assert "bbox" not in declared


class TestSelectDetection:
    def test_one_label_match_is_the_answer(self):
        items = [detection("d1", "bolt"), detection("d2", "hammer")]
        chosen, why = select_detection(items, detection_id="", label="bolt")
        assert chosen is items[0]
        assert why == ""

    def test_two_label_matches_refuse_rather_than_pick_the_first(self):
        # The .srv is explicit: "do not pick an instance arbitrarily".
        items = [detection("d1", "bolt"), detection("d2", "bolt")]
        chosen, why = select_detection(items, detection_id="", label="bolt")
        assert chosen is None
        assert "detection_id" in why

    def test_no_match_refuses(self):
        chosen, why = select_detection([detection("d1", "bolt")], detection_id="", label="nail")
        assert chosen is None
        assert "nail" in why

    def test_an_empty_frame_refuses(self):
        chosen, why = select_detection([], detection_id="", label="bolt")
        assert chosen is None

    def test_detection_id_narrows_a_duplicated_label(self):
        items = [detection("d1", "bolt"), detection("d2", "bolt")]
        chosen, _ = select_detection(items, detection_id="d2", label="bolt")
        assert chosen is items[1]

    def test_detection_id_wins_over_a_mismatched_label(self):
        # The id identifies an instance; the label is a convenience. If they
        # disagree the caller named something specific, and that is the answer.
        items = [detection("d1", "bolt")]
        chosen, _ = select_detection(items, detection_id="d1", label="hammer")
        assert chosen is items[0]

    def test_an_unknown_detection_id_refuses(self):
        chosen, why = select_detection([detection("d1", "bolt")], detection_id="d9", label="")
        assert chosen is None
        assert "d9" in why

    def test_a_duplicated_detection_id_refuses(self):
        items = [detection("d1", "bolt"), detection("d1", "hammer")]
        chosen, why = select_detection(items, detection_id="d1", label="")
        assert chosen is None
        assert "not unique" in why

    def test_a_request_naming_nothing_refuses(self):
        chosen, why = select_detection([detection("d1", "bolt")], detection_id="", label="")
        assert chosen is None
        assert "detection_id or a label" in why

    @pytest.mark.parametrize(("id_value", "label_value"), [("  ", "bolt"), ("", "  bolt  ")])
    def test_whitespace_is_trimmed_like_a_typed_field(self, id_value, label_value):
        items = [detection("d1", "bolt")]
        chosen, _ = select_detection(items, detection_id=id_value, label=label_value)
        assert chosen is items[0]

    def test_every_refusal_carries_a_reason(self):
        cases = [
            ([], "", "bolt"),
            ([detection("a", "bolt"), detection("b", "bolt")], "", "bolt"),
            ([detection("a", "bolt")], "zz", ""),
            ([detection("a", "bolt")], "", ""),
        ]
        for items, wanted_id, label in cases:
            chosen, why = select_detection(items, detection_id=wanted_id, label=label)
            assert chosen is None
            assert why, "a bare success=false sends the caller to read node logs"


class TestFreshness:
    def test_a_fresh_frame_has_no_problem(self):
        stamp = Stamp(10, 0)
        assert (
            freshness_problem(
                frame=stamp, now_nanoseconds=stamp.nanoseconds + 50 * MS, max_age_ms=0.0
            )
            is None
        )

    def test_zero_means_the_node_default_not_no_limit(self):
        stamp = Stamp(10, 0)
        just_past = stamp.nanoseconds + int((DEFAULT_MAX_AGE_MS + 1) * MS)
        assert freshness_problem(frame=stamp, now_nanoseconds=just_past, max_age_ms=0.0) is not None

    def test_the_caller_budget_is_used_when_given(self):
        stamp = Stamp(10, 0)
        now = stamp.nanoseconds + 60 * MS
        assert freshness_problem(frame=stamp, now_nanoseconds=now, max_age_ms=100.0) is None
        assert freshness_problem(frame=stamp, now_nanoseconds=now, max_age_ms=50.0) is not None

    def test_an_unstamped_frame_is_refused(self):
        problem = freshness_problem(frame=Stamp(0, 0), now_nanoseconds=SECOND, max_age_ms=0.0)
        assert problem is not None
        assert "timestamp" in problem

    def test_a_frame_from_the_future_is_refused_not_treated_as_fresh(self):
        # Age would be negative and pass any "age <= budget" check. That is a
        # clock disagreement, and an age that cannot be computed is not fresh.
        stamp = Stamp(10, 0)
        problem = freshness_problem(
            frame=stamp, now_nanoseconds=stamp.nanoseconds - 500 * MS, max_age_ms=0.0
        )
        assert problem is not None
        assert "future" in problem

    @pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
    def test_an_unusable_budget_is_refused(self, bad):
        assert freshness_problem(frame=Stamp(10, 0), now_nanoseconds=SECOND, max_age_ms=bad)

    def test_the_default_sits_inside_the_pipeline_budget(self):
        # RFC 0001 §2-4 budgets 150-200ms end to end. A pose older than that
        # cannot be part of a fresh answer.
        assert 150.0 <= DEFAULT_MAX_AGE_MS <= 200.0


class TestFrameCacheMatchesOneCapture:
    def test_both_halves_of_the_same_stamp_answer(self):
        cache = FrameCache()
        stamp = Stamp(5, 100)
        cache.put_depth(stamp, flat_depth(1000))
        cache.put_camera_info(stamp, intrinsics())
        frame = cache.get(stamp)
        assert frame is not None
        assert frame.intrinsics["fx"] == 400.0

    def test_depth_alone_does_not_answer(self):
        cache = FrameCache()
        stamp = Stamp(5, 100)
        cache.put_depth(stamp, flat_depth(1000))
        assert cache.get(stamp) is None

    def test_camera_info_alone_does_not_answer(self):
        cache = FrameCache()
        stamp = Stamp(5, 100)
        cache.put_camera_info(stamp, intrinsics())
        assert cache.get(stamp) is None

    def test_a_neighbouring_stamp_does_not_answer(self):
        """The whole point. Nearest-stamp matching is what this refuses.

        One nanosecond apart is two captures. Pairing them would put a bbox
        from one instant against distances from another, and the result looks
        like a pose.
        """

        cache = FrameCache()
        cache.put_depth(Stamp(5, 100), flat_depth(1000))
        cache.put_camera_info(Stamp(5, 101), intrinsics())
        assert cache.get(Stamp(5, 100)) is None
        assert cache.get(Stamp(5, 101)) is None

    def test_an_unstamped_message_is_not_remembered(self):
        cache = FrameCache()
        cache.put_depth(Stamp(0, 0), flat_depth(1000))
        cache.put_camera_info(Stamp(0, 0), intrinsics())
        assert cache.get(Stamp(0, 0)) is None
        assert len(cache) == 0

    def test_the_oldest_stamp_is_evicted_first(self):
        cache = FrameCache(size=2)
        for index in range(3):
            stamp = Stamp(index + 1, 0)
            cache.put_depth(stamp, flat_depth(1000))
            cache.put_camera_info(stamp, intrinsics())
        assert cache.get(Stamp(1, 0)) is None
        assert cache.get(Stamp(3, 0)) is not None

    def test_the_cache_is_smaller_than_the_freshness_budget_allows(self):
        # At ~30Hz the cache spans FRAME_CACHE_SIZE/30 seconds. If it held more
        # than the freshness budget, a stamp match would stop being evidence
        # that the two messages describe one recent instant.
        span_ms = FRAME_CACHE_SIZE / 30.0 * 1000.0
        assert span_ms < DEFAULT_MAX_AGE_MS * 2


class TestClickLookback:
    def test_mapper_ids_round_trip_to_a_stamp(self):
        assert stamp_from_detection_id("17.000000005:0") == Stamp(17, 5)
        assert stamp_from_detection_id("not-an-id") is None
        assert stamp_from_detection_id("0.000000000:0") is None

    def test_a_click_finds_the_named_frame_not_the_latest(self):
        history = DetectionHistory(size=4)
        older = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=17, nanosec=5)),
            detections=[detection("17.000000005:0", "hammer")],
        )
        newer = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=18, nanosec=0)),
            detections=[detection("18.000000000:0", "hammer")],
        )
        history.put(Stamp(17, 5), older)
        history.put(Stamp(18, 0), newer)
        array, why = array_for_grasp_request(
            detection_id="17.000000005:0", last=newer, history=history
        )
        assert why == ""
        assert array is older

    def test_snap_solve_uses_the_latest_array_not_the_named_stamp(self):
        older = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=17, nanosec=5)),
            detections=[detection("17.000000005:0", "hammer")],
        )
        newer = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=18, nanosec=0)),
            detections=[detection("18.000000000:0", "hammer")],
        )
        history = DetectionHistory(size=4)
        history.put(Stamp(17, 5), older)
        history.put(Stamp(18, 0), newer)
        array, why = array_for_snap_grasp(
            detection_id="17.000000005:0", last=newer, history=history
        )
        assert why == ""
        assert array is newer
        snapped, why_snap = snap_select_id("17.000000005:0", newer, history)
        assert why_snap == ""
        assert snapped == "18.000000000:0"
        ignored, _ = array_for_snap_grasp(
            detection_id="17.000000005:0", last=older, history=history
        )
        assert ignored is older

    def test_snap_keeps_the_clicked_label_when_order_swaps(self):
        """Audit F2: [hammer, driver] then [driver, hammer] must stay hammer."""

        older = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=100, nanosec=0)),
            detections=[
                detection("100.000000000:0", "hammer"),
                detection("100.000000000:1", "screwdriver"),
            ],
        )
        newer = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=101, nanosec=0)),
            detections=[
                detection("101.000000000:0", "screwdriver"),
                detection("101.000000000:1", "hammer"),
            ],
        )
        history = DetectionHistory(size=4)
        history.put(Stamp(100, 0), older)
        history.put(Stamp(101, 0), newer)
        array, why = array_for_snap_grasp(
            detection_id="100.000000000:0", last=newer, history=history
        )
        assert why == ""
        assert array is newer
        snapped, why_snap = snap_select_id("100.000000000:0", newer, history)
        assert why_snap == ""
        assert snapped == "101.000000000:1"

    def test_snap_refuses_two_of_the_clicked_label(self):
        older = SimpleNamespace(
            detections=[detection("100.000000000:0", "hammer")],
        )
        newer = SimpleNamespace(
            detections=[
                detection("101.000000000:0", "hammer"),
                detection("101.000000000:1", "hammer"),
            ],
        )
        history = DetectionHistory(size=4)
        history.put(Stamp(100, 0), older)
        array, why = array_for_snap_grasp(
            detection_id="100.000000000:0", last=newer, history=history
        )
        assert array is None
        assert "exactly one" in why
        snapped, why_snap = snap_select_id("100.000000000:0", newer, history)
        assert snapped == ""
        assert "exactly one" in why_snap

    def test_snap_refuses_when_the_clicked_label_is_gone(self):
        older = SimpleNamespace(
            detections=[detection("100.000000000:0", "hammer")],
        )
        newer = SimpleNamespace(
            detections=[detection("101.000000000:0", "screwdriver")],
        )
        history = DetectionHistory(size=4)
        history.put(Stamp(100, 0), older)
        array, why = array_for_snap_grasp(
            detection_id="100.000000000:0", last=newer, history=history
        )
        assert array is None
        assert "exactly one" in why
        snapped, why_snap = snap_select_id("100.000000000:0", newer, history)
        assert snapped == ""
        assert "exactly one" in why_snap

    def test_lock_stamp_copy_is_not_mutated_by_a_later_put(self):
        class Depth:
            def __init__(self, value: int) -> None:
                self.value = value

            def copy(self) -> Depth:
                return Depth(self.value)

        cache = FrameCache(size=2)
        stamp = Stamp(18, 0)
        original = Depth(1)
        cache.put_depth(stamp, original)
        cache.put_camera_info(
            stamp, {"fx": 1.0, "fy": 1.0, "cx": 0.0, "cy": 0.0, "width": 2, "height": 2}
        )
        locked = cache.lock_stamp(stamp)
        assert locked is not None
        original.value = 99
        cache.put_depth(stamp, Depth(3))
        assert locked.depth.value == 1

    def test_an_id_from_a_frame_that_fell_out_is_refused_not_substituted(self):
        history = DetectionHistory(size=1)
        history.put(
            Stamp(17, 5),
            SimpleNamespace(detections=[detection("17.000000005:0", "hammer")]),
        )
        history.put(
            Stamp(18, 0),
            SimpleNamespace(detections=[detection("18.000000000:0", "hammer")]),
        )
        array, why = array_for_grasp_request(
            detection_id="17.000000005:0", last=None, history=history
        )
        assert array is None
        assert "still cached" in why

    def test_the_default_frame_cache_span_is_unchanged(self):
        # The node uses CLICK_LOOKBACK_FRAMES; the default size the pose tests
        # pin stays 8 so this assertion keeps meaning what it says.
        assert FRAME_CACHE_SIZE == 8
        assert CLICK_LOOKBACK_S == 3.0
        assert CLICK_LOOKBACK_FRAMES == click_lookback_frames()
        assert CLICK_LOOKBACK_FRAMES == 120

    def test_the_node_keeps_the_click_window_not_the_pose_default(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "FrameCache(size=CLICK_LOOKBACK_FRAMES)" in source
        assert "DetectionHistory(size=CLICK_LOOKBACK_FRAMES)" in source


class TestDeprojectionWiring:
    """The mapping helpers, checked against `pose.py`'s real contract."""

    def test_bbox_of_produces_what_pose_expects(self):
        box = bbox_of(detection("d1", "bolt", x=0.25, y=0.5, width=0.25, height=0.25))
        assert box == {"x": 0.25, "y": 0.5, "width": 0.25, "height": 0.25}

    def test_intrinsics_are_read_from_k_not_derived(self):
        message = SimpleNamespace(
            k=[600.0, 0.0, 320.0, 0.0, 610.0, 240.0, 0.0, 0.0, 1.0], width=640, height=480
        )
        assert intrinsics_from_camera_info(message) == {
            "fx": 600.0,
            "fy": 610.0,
            "cx": 320.0,
            "cy": 240.0,
            "width": 640,
            "height": 480,
        }

    def test_the_helpers_feed_a_real_deprojection(self):
        # 2000 device units at 0.001 m/unit is 2 m. The bbox is centred, so x
        # and y land near zero and z carries the distance.
        box = bbox_of(detection("d1", "bolt", x=0.375, y=0.333, width=0.25, height=0.334))
        x, y, z = DEPROJECT(box, flat_depth(2000), intrinsics(), depth_scale=0.001)
        assert z == pytest.approx(2.0)
        assert abs(x) < 0.02
        assert abs(y) < 0.02

    def test_the_scale_is_what_turns_units_into_metres(self):
        box = bbox_of(detection("d1", "bolt"))
        metres = DEPROJECT(box, flat_depth(2000), intrinsics(), depth_scale=0.001)[2]
        millimetres = DEPROJECT(box, flat_depth(2000), intrinsics(), depth_scale=1.0)[2]
        # A thousandfold difference from one unset parameter. This is why the
        # node refuses rather than assuming 0.001.
        assert millimetres == pytest.approx(metres * 1000)

    def test_an_all_zero_roi_raises_rather_than_returning_the_origin(self):
        with pytest.raises(ValueError):
            DEPROJECT(
                bbox_of(detection("d1", "bolt")), flat_depth(0), intrinsics(), depth_scale=0.001
            )


class TestPositionedCopyLeavesTheCacheAlone:
    """RFC 0001: copy the cached detection, then fill. Never fill in place."""

    def test_the_answer_carries_the_point(self):
        answer = POSE.positioned_copy(detection("d1", "bolt"), (1.0, 2.0, 3.0))
        assert (answer.position.x, answer.position.y, answer.position.z) == (1.0, 2.0, 3.0)
        assert answer.has_position is True

    def test_the_original_is_untouched(self):
        original = detection("d1", "bolt")
        POSE.positioned_copy(original, (1.0, 2.0, 3.0))
        # The original is still in the node's cache and was already published.
        assert original.has_position is False
        assert original.position.x == 0.0

    def test_two_requests_on_one_frame_do_not_see_each_others_answers(self):
        cached = detection("d1", "bolt")
        first = POSE.positioned_copy(cached, (1.0, 0.0, 0.0))
        second = POSE.positioned_copy(cached, (9.0, 0.0, 0.0))
        assert first.position.x == 1.0
        assert second.position.x == 9.0
        assert cached.has_position is False

    def test_the_copy_keeps_the_identifying_fields(self):
        answer = POSE.positioned_copy(detection("d7", "hammer"), (1.0, 2.0, 3.0))
        assert answer.detection_id == "d7"
        assert answer.label == "hammer"


class TestNodeWiring:
    """AST only — rclpy is absent, so the service cannot be spun up here."""

    @staticmethod
    def source() -> str:
        return NODE_PATH.read_text(encoding="utf-8")

    @staticmethod
    def _function(name: str) -> ast.FunctionDef:
        for node in ast.walk(ast.parse(NODE_PATH.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
        raise AssertionError(f"detection_node.py has no {name}")

    @staticmethod
    def _callback() -> ast.FunctionDef:
        for node in ast.walk(ast.parse(NODE_PATH.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name == "_on_get_detection_pose":
                return node
        raise AssertionError("detection_node.py has no _on_get_detection_pose")

    def test_a_depth_frame_before_the_first_colour_frame_is_not_dropped(self):
        """The bridge is built on demand instead of the frame being skipped.

        `_cv_bridge` was only ever built inside `_infer`, so until the first
        *colour* frame had been inferred `_on_depth` returned early. Every depth
        frame in that window vanished — no log line, no counter, nothing that
        would show up as a refusal. `dropped_total` does not see it either: that
        counter is about `_busy`, and this is a different loss.

        The window is small but it sits at the front of a replay, which is
        exactly where `--skip` is measured and where the golden frames were
        chosen from.
        """

        depth = self._function("_on_depth")
        guards = [
            node
            for node in ast.walk(depth)
            if isinstance(node, ast.If)
            and any(
                isinstance(child, ast.Attribute) and child.attr == "_cv_bridge"
                for child in ast.walk(node.test)
            )
        ]
        assert len(guards) == 1, "expected exactly one branch on the bridge being unset"
        guard = guards[0]
        assert not any(isinstance(node, ast.Return) for node in guard.body), (
            "_on_depth still returns instead of building the bridge"
        )
        assert any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "CvBridge"
            for node in ast.walk(guard)
        ), "the branch does not build a CvBridge"

    def test_cv_bridge_stays_off_module_scope(self):
        """Why the import sits inside the function, as `_infer` already does.

        The fail-closed path — blocked weights, no subscriptions — has to run on
        a machine without cv_bridge installed. A module-scope import would make
        the refusal itself unimportable.
        """

        tree = ast.parse(self.source())
        module_level = {
            node.module.split(".")[0]
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module
        }
        module_level.update(
            alias.name.split(".")[0]
            for node in tree.body
            if isinstance(node, ast.Import)
            for alias in node.names
        )
        assert "cv_bridge" not in module_level

    def test_the_node_uses_the_pure_helpers_rather_than_inlining_them(self):
        source = self.source()
        for name in (
            "select_detection",
            "freshness_problem",
            "bbox_of",
            "FrameCache",
            "DetectionHistory",
            "array_for_grasp_request",
            "array_for_snap_grasp",
            "snap_select_id",
            "CLICK_LOOKBACK_FRAMES",
        ):
            assert name in source

    def test_depth_scale_has_no_usable_default(self):
        """`0.0` is the unset marker; the callback refuses on it.

        The forbidden value is checked as a *literal in the code*, not as text:
        the comment right above the parameter explains why 0.001 must not be
        assumed, and a substring search flags that explanation. Prose that names
        a value and code that uses one are different things.
        """

        tree = ast.parse(self.source())
        declared = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "declare_parameter"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "depth_scale"
        ]
        assert len(declared) == 1
        default = declared[0].args[1]
        assert isinstance(default, ast.Constant) and default.value == 0.0

        literals = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, float)
        ]
        assert 0.001 not in literals, "the assumed scale must not appear in the code"

    def test_every_early_return_in_the_callback_refuses_explicitly(self):
        """No path may return a response that is neither a refusal nor a pose.

        A bare `return` or a `success` left at its default would answer with a
        zeroed position and `has_position` false — shaped like an answer.
        """

        callback = self._callback()
        returns = [node for node in ast.walk(callback) if isinstance(node, ast.Return)]
        assert returns, "the callback never returns"
        for node in returns:
            assert node.value is not None, "a bare return would answer with a default response"

    def test_the_service_name_matches_the_architecture_document(self):
        """`web-ros.md` marks `/rokey/vision/get_detection_pose` 확정.

        The document is the SSOT. A shorter name here would leave M14 and
        `adapters/ros/vision.py` calling a service that does not exist, with
        no error until someone waits for a response that never comes.
        """

        name = "/rokey/vision/get_detection_pose"
        assert f'DETECTION_POSE_SERVICE = "{name}"' in self.source()
        contract = (ROOT / "docs" / "architecture" / "web-ros.md").read_text(encoding="utf-8")
        assert name in contract

    def test_the_callback_does_not_fill_the_cached_detection_in_place(self):
        source = self.source()
        assert "positioned_copy(detection, point)" in source
        assert "answer.detection.position" not in source

    def test_the_callback_turns_a_shape_mismatch_into_a_refusal(self):
        # A message without the expected fields raises AttributeError, which
        # `except ValueError` would let escape as a stack trace.
        source = self.source()
        assert "except (ValueError, AttributeError, TypeError)" in source

    def test_depth_and_camera_info_ride_the_sensor_profile(self):
        # A RELIABLE end against the camera's BEST_EFFORT publisher never
        # matches, and the cache would stay empty with no error anywhere.
        source = self.source()
        block = source[source.index("aligned_depth_topic") :]
        assert block.count("qos,") >= 2
