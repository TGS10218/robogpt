"""P&P adapters over ROS — what they refuse to reconstruct.

An adapter's whole job here is to carry a request and map a reply. The risk is
not that it crashes; it is that it produces something plausible when it should
produce nothing:

- a partial candidate list from a reply that said `success=false`, turning a
  refusal into a choice;
- a re-sorted list, silently overriding a producer that ordered them for a
  reason;
- `servo_on() == True` because the service was missing and the code read that
  as "no objection".

`rclpy` is absent from CI, so the loader is the only thing not exercised here
and everything else runs against fakes.
"""

from __future__ import annotations

import ast
import asyncio
import functools
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_ros_interfaces import (
    EXECUTE_MOTION_STAGE_REQUEST,
    GRASP_CANDIDATE_FIELDS,
    GRASP_CANDIDATES_REQUEST,
    GRIPPER_REQUEST,
)

from rokey_p2.adapters.ros import pick_and_place as adapters
from rokey_p2.domain.pick_and_place import GraspCandidate, MotionStage, PickTarget, TargetChooser

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "pick_and_place.py"


def _request_field_writes(tree: ast.AST, *, class_name: str, method_name: str) -> set[str]:
    """Top-level `request.<field>` names written in one adapter method."""

    cls = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    method = next(
        node
        for node in cls.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == method_name
    )
    names: set[str] = set()
    for node in ast.walk(method):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "request"
        ):
            names.add(node.attr)
    return names


def asyncio_test(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


def candidate_msg(*, detection_id="17.5:0", width=0.032, quality=0.9, label="hammer"):
    return SimpleNamespace(
        header=SimpleNamespace(
            frame_id="camera_color_optical_frame",
            stamp=SimpleNamespace(sec=17, nanosec=5),
        ),
        detection_id=detection_id,
        label=label,
        pose=SimpleNamespace(
            position=SimpleNamespace(x=0.1, y=-0.02, z=0.4),
            orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
        ),
        width=width,
        quality=quality,
        strategy="geometry-1d-pca-rg2",
        semantic_part="",
        has_support_surface=False,
        support_surface_point=SimpleNamespace(x=0.0, y=0.0, z=0.0),
    )


def test_the_candidate_fixture_declares_every_locked_msg_field() -> None:
    assert set(vars(candidate_msg())) == {name for _, name in GRASP_CANDIDATE_FIELDS}


class FakeClient:
    def __init__(self, response=None, *, ready=True, never_returns=False):
        self.response, self.ready, self.never_returns = response, ready, never_returns
        self.requests: list[object] = []

    def service_is_ready(self) -> bool:
        return self.ready

    def call_async(self, request):
        self.requests.append(request)
        return SimpleNamespace(done=lambda: not self.never_returns, result=lambda: self.response)


class FakeNode:
    def __init__(self, client):
        self.client = client

    def create_client(self, service_type, name):
        del service_type, name
        return self.client


def _grasp_request():
    return SimpleNamespace(
        detection_id="",
        label="",
        max_age_ms=0.0,
        max_candidates=0,
    )


def _gripper_request():
    return SimpleNamespace(mode="", width_m=0.0, force_n=0.0)


def runtime(client, *, timeout_s=0.05):
    return adapters.PnpRuntime(
        node=FakeNode(client),
        grasp_type=SimpleNamespace(Request=_grasp_request),
        robot_state_type=SimpleNamespace(Request=lambda: SimpleNamespace()),
        call_timeout_s=timeout_s,
    )


class TestTheCandidateMapping:
    def reply(self, *, success=True, items=()):
        return SimpleNamespace(success=success, candidates=list(items), trace="", message="")

    def test_a_refusal_maps_to_nothing_not_to_a_shorter_list(self):
        # `success=false` covers "no match" and "the label matched two". Handing
        # back "some of them" would turn a refusal into a choice.
        reply = self.reply(success=False, items=[candidate_msg()])
        assert adapters.candidates_from_response(reply) == ()

    def test_the_order_is_kept_exactly(self):
        items = [
            candidate_msg(detection_id=str(i), quality=q) for i, q in enumerate([0.4, 0.9, 0.6])
        ]
        got = adapters.candidates_from_response(self.reply(items=items))
        assert [c.detection_id for c in got] == ["0", "1", "2"]

    def test_it_does_not_re_rank_on_quality(self):
        """The service returns them quality-descending; that order is kept.

        Locate the function in the module's AST rather than slicing text
        between two markers — the slice broke the moment a field was added
        above it, and a check that stops parsing stops checking.
        """

        module = ast.parse(MODULE.read_text(encoding="utf-8"))
        function = next(
            node
            for node in ast.walk(module)
            if isinstance(node, ast.FunctionDef) and node.name == "candidates_from_response"
        )
        called = {
            node.func.id
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        } | {
            node.func.attr
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        assert not called & {"sorted", "sort", "reverse"}

    def test_the_fields_are_read_flat(self):
        got = adapters.candidates_from_response(self.reply(items=[candidate_msg()]))[0]
        assert got.frame_id == "camera_color_optical_frame"
        assert (got.stamp_sec, got.stamp_nanosec) == (17, 5)
        assert got.width_m == pytest.approx(0.032)
        assert got.position_m == pytest.approx((0.1, -0.02, 0.4))
        assert got.semantic_part == ""
        assert got.has_support_surface is False
        assert got.support_surface_point_m == pytest.approx((0.0, 0.0, 0.0))

    def test_support_contact_is_copied_not_transformed(self):
        filled = candidate_msg()
        filled.has_support_surface = True
        filled.support_surface_point = SimpleNamespace(x=0.04, y=-0.01, z=0.50)
        got = adapters.candidates_from_response(self.reply(items=[filled]))[0]
        assert got.has_support_surface is True
        assert got.support_surface_point_m == pytest.approx((0.04, -0.01, 0.50))
        source = MODULE.read_text(encoding="utf-8")
        assert "tf2" not in source
        assert "base_link" not in source

    def test_semantic_part_is_copied_not_guessed(self):
        filled = candidate_msg()
        filled.semantic_part = "handle"
        got = adapters.candidates_from_response(self.reply(items=[filled]))[0]
        assert got.semantic_part == "handle"
        bare = adapters.candidates_from_response(self.reply(items=[candidate_msg()]))[0]
        assert bare.semantic_part == ""

    @pytest.mark.parametrize(("raw", "expected"), [(-0.5, 0.0), (1.5, 1.0), (0.7, 0.7)])
    def test_quality_is_clamped_into_the_domain_range(self, raw, expected):
        # The domain refuses outside 0~1 and a message can carry anything. This
        # is the one place clamping is right: the alternative is a validation
        # error that loses every other candidate in the reply.
        got = adapters.candidates_from_response(self.reply(items=[candidate_msg(quality=raw)]))
        assert got[0].quality == pytest.approx(expected)


class TestThePlanner:
    def target(self):
        return PickTarget(label="hammer", chosen_by=TargetChooser.OPERATOR)

    @asyncio_test
    async def test_it_asks_with_the_callers_freshness_budget(self):
        client = FakeClient(SimpleNamespace(success=True, candidates=[]))
        await adapters.RosGraspPlanner(runtime=runtime(client)).candidates(
            self.target(), max_age_ms=250.0
        )
        assert client.requests[0].max_age_ms == pytest.approx(250.0)
        assert client.requests[0].label == "hammer"

    @asyncio_test
    async def test_it_leaves_the_candidate_cap_to_the_server(self):
        # The use case budgets attempts, not candidates. A cap here would limit
        # the planner from the wrong side of the wire.
        client = FakeClient(SimpleNamespace(success=True, candidates=[]))
        await adapters.RosGraspPlanner(runtime=runtime(client)).candidates(
            self.target(), max_age_ms=200.0
        )
        assert client.requests[0].max_candidates == 0

    @asyncio_test
    async def test_a_service_that_is_not_up_gives_nothing(self):
        client = FakeClient(None, ready=False)
        got = await adapters.RosGraspPlanner(runtime=runtime(client)).candidates(
            self.target(), max_age_ms=200.0
        )
        assert got.candidates == ()
        assert got.message == "get_grasp_candidates did not answer"
        assert client.requests == [], "it must not send into a service that is not there"

    @asyncio_test
    async def test_a_reply_that_never_arrives_gives_nothing(self):
        client = FakeClient(None, never_returns=True)
        got = await adapters.RosGraspPlanner(runtime=runtime(client)).candidates(
            self.target(), max_age_ms=200.0
        )
        assert got.candidates == ()
        assert got.message == "get_grasp_candidates did not answer"

    @asyncio_test
    async def test_a_refused_reply_keeps_the_service_message(self):
        client = FakeClient(
            SimpleNamespace(
                success=False,
                candidates=[candidate_msg()],
                message="depth 품질 부족",
            )
        )
        got = await adapters.RosGraspPlanner(runtime=runtime(client)).candidates(
            self.target(), max_age_ms=200.0
        )
        assert got.candidates == ()
        assert got.message == "depth 품질 부족"

    def test_it_writes_exactly_the_locked_grasp_request_fields(self):
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        written = _request_field_writes(
            tree, class_name="RosGraspPlanner", method_name="candidates"
        )
        locked = {name for _, name in GRASP_CANDIDATES_REQUEST}
        assert written == locked

    def test_the_grasp_fake_does_not_drop_or_add_locked_fields(self):
        assert set(vars(_grasp_request())) == {name for _, name in GRASP_CANDIDATES_REQUEST}

    def test_the_adapter_grasp_fields_match_the_srv_lock(self):
        assert adapters.GRASP_CANDIDATES_REQUEST_FIELDS == tuple(GRASP_CANDIDATES_REQUEST)

    @asyncio_test
    async def test_an_extra_grasp_request_field_is_not_sent(self):
        client = FakeClient(SimpleNamespace(success=True, candidates=[]))

        def extra_request():
            request = _grasp_request()
            request.chosen_by = "operator"
            return request

        runtime = adapters.PnpRuntime(
            node=FakeNode(client),
            grasp_type=SimpleNamespace(Request=extra_request),
            call_timeout_s=0.05,
        )
        got = await adapters.RosGraspPlanner(runtime=runtime).candidates(
            self.target(), max_age_ms=200.0
        )
        assert got == ()
        assert client.requests == []


class TestTheStateProbe:
    def probe(self, client):
        return adapters.RosRobotStateProbe(runtime=runtime(client), robot_id="dsr01")

    @asyncio_test
    async def test_standby_is_the_only_true(self):
        client = FakeClient(SimpleNamespace(robot_state=adapters.STATE_STANDBY))
        assert await self.probe(client).servo_on() is True

    @pytest.mark.parametrize("state", [0, 2, 10, -1])
    @asyncio_test
    async def test_every_other_state_is_false(self, state):
        # ADR 0004 block ③: `connected · idle` is not servo-on, and 10 is the
        # SAFE_OFF2 the arm entered on 09-08.
        client = FakeClient(SimpleNamespace(robot_state=state))
        assert await self.probe(client).servo_on() is False

    @asyncio_test
    async def test_a_missing_service_is_false_not_no_objection(self):
        assert await self.probe(FakeClient(None, ready=False)).servo_on() is False

    @asyncio_test
    async def test_a_reply_without_the_field_is_false(self):
        # A message shape this code did not expect must not read as ready.
        assert await self.probe(FakeClient(SimpleNamespace())).servo_on() is False

    @asyncio_test
    async def test_an_unwired_state_type_is_false(self):
        client = FakeClient(SimpleNamespace(robot_state=adapters.STATE_STANDBY))
        probe = adapters.RosRobotStateProbe(
            runtime=adapters.PnpRuntime(
                node=FakeNode(client),
                grasp_type=SimpleNamespace(Request=lambda: SimpleNamespace()),
                call_timeout_s=0.05,
            ),
            robot_id="dsr01",
        )
        assert await probe.servo_on() is False
        assert client.requests == []


class TestTheModuleBoundary:
    def test_ros_is_imported_only_inside_the_loader(self):
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        top_level = {
            alias.name.split(".")[0]
            for node in tree.body
            if isinstance(node, ast.Import)
            for alias in node.names
        } | {
            node.module.split(".")[0]
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module
        }
        assert not top_level & {"rclpy", "rokey_p2_interfaces", "dsr_msgs2"}

    def test_the_call_timeout_has_no_default(self):
        source = MODULE.read_text(encoding="utf-8")
        signature = source[source.index("def load_pnp_runtime") : source.index('"""Import ROS')]
        assert "call_timeout_s: float" in signature
        assert "call_timeout_s: float =" not in signature

    def test_the_loader_does_not_import_dsr(self):
        """web-api does not ship `dsr_msgs2`. Servo-on is the snapshot probe."""

        module = ast.parse(MODULE.read_text(encoding="utf-8"))
        loader = next(
            node
            for node in ast.walk(module)
            if isinstance(node, ast.FunctionDef) and node.name == "load_pnp_runtime"
        )
        imported = []
        for node in ast.walk(loader):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "import_module" and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant):
                        imported.append(arg.value)
        assert imported == ["rokey_p2_interfaces.srv"]

    def test_it_does_not_spin_the_node(self):
        # `RosGateway` owns the executor thread (ADR 0002 decision 7). A second
        # spinner on one node is not allowed and fails only under load.
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        attrs = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        assert not attrs & {
            "spin",
            "spin_once",
            "spin_until_future_complete",
            "wait_for_service",
        }


def _motion_request():
    return SimpleNamespace(
        command_id="",
        stage="",
        frame_id="",
        stamp=SimpleNamespace(sec=0, nanosec=0),
        pose=SimpleNamespace(
            position=SimpleNamespace(x=0.0, y=0.0, z=0.0),
            orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
        ),
        speed_ratio=0.0,
        accel_ratio=0.0,
        timeout_ms=0,
        pre_grasp_offset_m=0.0,
        grasp_z_offset_m=0.0,
        has_support_surface=False,
        support_surface_point=SimpleNamespace(x=0.0, y=0.0, z=0.0),
    )


def motion_runtime(client, *, timeout_s=0.05):
    return adapters.PnpRuntime(
        node=FakeNode(client),
        grasp_type=SimpleNamespace(Request=_grasp_request),
        robot_state_type=SimpleNamespace(Request=lambda: SimpleNamespace()),
        call_timeout_s=timeout_s,
        motion_type=SimpleNamespace(Request=_motion_request),
        gripper_type=SimpleNamespace(Request=_gripper_request),
    )


def _candidate():
    return GraspCandidate(
        frame_id="camera_color_optical_frame",
        stamp_sec=17,
        stamp_nanosec=5,
        detection_id="17.000000005:0",
        label="hammer",
        position_m=(0.1, -0.02, 0.4),
        orientation_xyzw=(0.0, 0.0, 0.0, 1.0),
        width_m=0.032,
        quality=0.9,
    )


class TestTheMotionExecutor:
    @asyncio_test
    async def test_an_unstamped_candidate_is_refused_without_a_call(self):
        client = FakeClient(SimpleNamespace(success=True, message="moved"))
        executor = adapters.RosMotionExecutor(
            runtime=motion_runtime(client), pre_grasp_offset_m=0.1
        )
        unstamped = _candidate().model_copy(update={"stamp_sec": 0, "stamp_nanosec": 0})
        result = await executor.move_line(
            command_id="t:1:pre_grasp",
            candidate=unstamped,
            stage=MotionStage.PRE_GRASP,
            speed_ratio=0.2,
            accel_ratio=0.2,
            timeout_ms=20_000,
            grasp_z_offset_m=0.0,
        )
        assert result.ok is False
        assert "stamp" in result.message
        assert client.requests == []

    @asyncio_test
    async def test_it_carries_the_candidate_stamp_and_the_offset(self):
        client = FakeClient(SimpleNamespace(success=True, message="moved"))
        executor = adapters.RosMotionExecutor(
            runtime=motion_runtime(client), pre_grasp_offset_m=0.1
        )
        await executor.move_line(
            command_id="t:1:pre_grasp",
            candidate=_candidate(),
            stage=MotionStage.PRE_GRASP,
            speed_ratio=0.2,
            accel_ratio=0.2,
            timeout_ms=20_000,
            grasp_z_offset_m=0.0035,
        )
        sent = client.requests[0]
        assert sent.command_id == "t:1:pre_grasp"
        assert sent.stage == "pre_grasp"
        assert (sent.stamp.sec, sent.stamp.nanosec) == (17, 5)
        assert sent.pre_grasp_offset_m == pytest.approx(0.1)
        assert sent.grasp_z_offset_m == pytest.approx(0.0035)
        assert sent.timeout_ms == 20_000
        assert (sent.stamp.sec, sent.stamp.nanosec) != (0, 0)
        assert sent.has_support_surface is False
        point = sent.support_surface_point
        assert (point.x, point.y, point.z) == (0.0, 0.0, 0.0)

    @asyncio_test
    async def test_it_carries_the_support_contact_when_the_candidate_has_one(self):
        client = FakeClient(SimpleNamespace(success=True, message="moved"))
        executor = adapters.RosMotionExecutor(
            runtime=motion_runtime(client), pre_grasp_offset_m=0.1
        )
        chosen = _candidate().model_copy(
            update={
                "has_support_surface": True,
                "support_surface_point_m": (0.11, -0.03, 0.48),
            }
        )
        await executor.move_line(
            command_id="t:1:grasp",
            candidate=chosen,
            stage=MotionStage.GRASP,
            speed_ratio=0.2,
            accel_ratio=0.2,
            timeout_ms=20_000,
            grasp_z_offset_m=0.0,
        )
        sent = client.requests[0]
        assert sent.has_support_surface is True
        assert sent.support_surface_point.x == pytest.approx(0.11)
        assert sent.support_surface_point.y == pytest.approx(-0.03)
        assert sent.support_surface_point.z == pytest.approx(0.48)

    def test_it_writes_exactly_the_locked_motion_request_fields(self):
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        written = _request_field_writes(
            tree, class_name="RosMotionExecutor", method_name="move_line"
        )
        locked = {name for _, name in EXECUTE_MOTION_STAGE_REQUEST}
        assert "grasp_z_offset_m" in written
        assert written == locked

    def test_the_motion_fake_does_not_drop_or_add_locked_fields(self):
        assert set(vars(_motion_request())) == {name for _, name in EXECUTE_MOTION_STAGE_REQUEST}

    def test_the_adapter_motion_fields_match_the_srv_lock(self):
        assert adapters.EXECUTE_MOTION_STAGE_REQUEST_FIELDS == tuple(EXECUTE_MOTION_STAGE_REQUEST)

    @asyncio_test
    async def test_an_extra_motion_request_field_is_not_sent(self):
        client = FakeClient(SimpleNamespace(success=True, message="moved"))

        def extra_request():
            request = _motion_request()
            request.blend_radius = 0.05
            return request

        runtime = adapters.PnpRuntime(
            node=FakeNode(client),
            grasp_type=SimpleNamespace(Request=_grasp_request),
            call_timeout_s=0.05,
            motion_type=SimpleNamespace(Request=extra_request),
            gripper_type=SimpleNamespace(Request=_gripper_request),
        )
        executor = adapters.RosMotionExecutor(runtime=runtime, pre_grasp_offset_m=0.1)
        result = await executor.move_line(
            command_id="t:1:pre_grasp",
            candidate=_candidate(),
            stage=MotionStage.PRE_GRASP,
            speed_ratio=0.2,
            accel_ratio=0.2,
            timeout_ms=20_000,
            grasp_z_offset_m=0.0,
        )
        assert result.ok is False
        assert "undeclared" in result.message
        assert client.requests == []

    @asyncio_test
    async def test_a_bool_timeout_is_not_sent(self):
        client = FakeClient(SimpleNamespace(success=True, message="moved"))
        executor = adapters.RosMotionExecutor(
            runtime=motion_runtime(client), pre_grasp_offset_m=0.1
        )
        result = await executor.move_line(
            command_id="t:1:pre_grasp",
            candidate=_candidate(),
            stage=MotionStage.PRE_GRASP,
            speed_ratio=0.2,
            accel_ratio=0.2,
            timeout_ms=True,  # type: ignore[arg-type]
            grasp_z_offset_m=0.0,
        )
        assert result.ok is False
        assert "timeout_ms" in result.message
        assert client.requests == []

    def test_grasp_z_offset_is_not_the_handle_radius(self):
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        method = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "move_line"
        )
        literals = [
            node.value
            for node in ast.walk(method)
            if isinstance(node, ast.Constant) and isinstance(node.value, int | float)
        ]
        assert 0.015 not in literals
        assert 15 not in literals


class TestTheGripper:
    @asyncio_test
    async def test_a_missing_service_is_not_a_grip(self):
        client = FakeClient(None, ready=False)
        got = await adapters.RosGripper(runtime=motion_runtime(client)).close(
            width_m=0.04, force_n=20.0
        )
        assert got.ok is False
        assert got.grip_detected is False

    @asyncio_test
    async def test_it_copies_the_device_verdict(self):
        client = FakeClient(
            SimpleNamespace(
                success=True,
                has_measured_width=True,
                final_width_m=0.032,
                planned_width_m=0.04,
                has_width_verdict=False,
                width_matches=False,
                grip_detected=True,
            )
        )
        got = await adapters.RosGripper(runtime=motion_runtime(client)).close(
            width_m=0.04, force_n=20.0
        )
        assert got.ok is True
        assert got.grip_detected is True
        assert got.width_m == pytest.approx(0.032)
        assert got.width_matches is None
        assert client.requests[0].force_n == pytest.approx(20.0)
        assert not hasattr(got, "applied_force_n")
        assert "force_n" not in got.__dataclass_fields__

    def test_it_writes_exactly_the_locked_gripper_request_fields(self):
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        written = _request_field_writes(tree, class_name="RosGripper", method_name="_command")
        locked = {name for _, name in GRIPPER_REQUEST}
        assert written == locked

    def test_the_gripper_fake_does_not_drop_or_add_locked_fields(self):
        assert set(vars(_gripper_request())) == {name for _, name in GRIPPER_REQUEST}

    def test_the_adapter_gripper_fields_match_the_srv_lock(self):
        assert adapters.GRIPPER_REQUEST_FIELDS == tuple(GRIPPER_REQUEST)

    @asyncio_test
    async def test_a_bool_force_is_not_sent_to_the_robot_node(self):
        client = FakeClient(SimpleNamespace(success=True, grip_detected=True))
        got = await adapters.RosGripper(runtime=motion_runtime(client)).close(
            width_m=0.04, force_n=True
        )
        assert got.ok is False
        assert "force_n" in got.message
        assert client.requests == []

    @asyncio_test
    async def test_an_unknown_gripper_mode_is_not_sent(self):
        client = FakeClient(SimpleNamespace(success=True))
        got = await adapters.RosGripper(runtime=motion_runtime(client))._command(
            mode="move", width_m=0.04, force_n=20.0
        )
        assert got.ok is False
        assert "mode" in got.message
        assert client.requests == []

    def test_the_loader_does_not_grow_a_detection_pose_client(self):
        """GetDetectionPose is vision 3D (ROI median), not the P&P client.

        Click → GetGraspCandidates. A second 3D path here would mix z definitions.
        """

        text = MODULE.read_text(encoding="utf-8")
        assert "GetDetectionPose" not in text
        assert "get_detection_pose" not in text

    @asyncio_test
    async def test_observe_is_none_and_does_not_command(self):
        client = FakeClient(
            SimpleNamespace(success=True, message="should not be called"), ready=True
        )
        got = await adapters.RosGripper(runtime=motion_runtime(client)).observe()
        assert got is None
        assert client.requests == []
