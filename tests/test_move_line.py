"""`MoveLine` — the gates before the send and the judgment after it.

Three failures this file exists to stop, each of which produces a confident
`success=true`:

- **"arrived" before the arm moved.** `amovel` returns immediately and the arm
  stands still for a while after; a settle rule fed those samples reports the
  move finished before it started. That is #479 (`move_home` returning ahead of
  its motion) rebuilt inside W3.
- **"arrived" because nobody was watching.** If `/dsr01/joint_states` stops,
  positions stop changing, and a duration-based rule calls that stopped. ADR
  0005 names this twice as the way W3 fails.
- **a camera-frame pose driven as a base-frame target.** Both are three metres-
  scaled floats; nothing downstream can tell them apart once unpacked.

Everything here is rclpy-free. `robot_control_node` is not importable in CI, so
its callback is read as source the same way the vision callbacks are.
"""

from __future__ import annotations

import ast
import math
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
NODE_PATH = ROBOT_PKG / "rokey_p2_robot" / "robot_control_node.py"
VISION_ROBOT = ROBOT_PKG / "rokey_p2_robot"
SRV_PATH = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "MoveLine.srv"
CMAKE = ROOT / "ros2" / "rokey_p2_interfaces" / "CMakeLists.txt"

if str(ROBOT_PKG) not in sys.path:
    sys.path.insert(0, str(ROBOT_PKG))

from rokey_p2_robot import dispatch, posx  # noqa: E402
from rokey_p2_robot.dispatch import WorkspaceBox  # noqa: E402
from rokey_p2_robot.dsr import DsrDriver  # noqa: E402
from rokey_p2_robot.motion_complete import (  # noqa: E402
    MotionState,
    MotionWatcher,
    StopWindow,
    needs_halt,
)

BASE = "base_link"
WORKSPACE = WorkspaceBox(min_m=(0.10, -0.60, 0.05), max_m=(0.80, 0.60, 0.90))
"""A test box. The real one is measured and stated by the deployment — the
service refuses while `move_line_workspace_bounds_mm` is unset."""
QUANTUM_RAD = math.radians(0.000148026)
"""The stationary floor: one J4 encoder quantum, seen every 4.2 s across 55
minutes on 09-08. Not noise around a value — one fixed step, toggling."""
HOME_RAD = (0.0, 0.0, math.pi / 2, 0.0, math.pi / 2, 0.0)
MOVE_LINE_POSX = [350.0, -100.0, 420.0, 0.0, 0.0, 0.0]

SLOW_MOTION_RAD_PER_100MS = math.radians(0.022499)
"""The slowest motion measured (0.379 °/s), per 100 ms. 152x the floor."""

DISPLACEMENT_RAD = math.radians(0.002)
"""The threshold the W3 document suggests: 13x over the floor, 11x under the
slowest motion tested."""

WINDOW = StopWindow(settled_samples=5, max_gap_s=0.0133, max_displacement=DISPLACEMENT_RAD)
"""5 samples is a test value. 13.3 ms is the measured worst gap (09-08)."""


def request(**overrides) -> dispatch.MoveLineRequest:
    fields = {
        "frame_id": BASE,
        "stamp_sec": 1788,
        "stamp_nanosec": 500,
        "position_m": (0.35, -0.10, 0.42),
        "orientation_xyzw": (0.0, 0.0, 0.0, 1.0),
        "speed_ratio": 0.2,
        "accel_ratio": 0.2,
        "timeout_ms": 8000,
    }
    return dispatch.MoveLineRequest(**{**fields, **overrides})


class TestTheContractIsRegistered:
    def test_the_srv_is_generated(self):
        assert '"srv/MoveLine.srv"' in CMAKE.read_text(encoding="utf-8")

    def test_the_srv_carries_the_observed_floor_flag(self):
        text = SRV_PATH.read_text(encoding="utf-8")
        assert "bool has_surface_floor" in text
        assert "float32 surface_floor_m" in text
        assert "does not look up TF" in text

    def test_the_srv_header_does_not_deny_what_the_server_does(self):
        """The `.srv` is the document the agreement will be made on.

        Its first version carried `GraspCandidate.msg`'s sentence — "this
        server does neither" — while `robot_control_node` was already calling
        `to_posx`. The prose described one design and the code implemented the
        other, and nothing failed. 작전 caught it by reading both; this test is
        so the next divergence does not need a person.
        """

        text = SRV_PATH.read_text(encoding="utf-8")
        node = NODE_PATH.read_text(encoding="utf-8")
        converts_here = "to_posx(" in node
        assert converts_here, "the server no longer converts; update this test and the .srv header"
        assert "does neither" not in text
        assert "CONVERSION HAPPENS HERE" in text
        assert "GraspCandidate.msg" in text, "the divergence has to be named, not hidden"

    def test_the_srv_says_completed_is_not_the_call_returning(self):
        text = SRV_PATH.read_text(encoding="utf-8")
        assert "completed_at" in text
        assert "W3" in text

    def test_move_line_is_not_on_the_command_allowlist(self):
        # ADR 0004 decision 1: the web plane never receives coordinates. Putting
        # this kind on the topic lane would hand any `ros2 topic pub` a pose.
        assert dispatch.KIND_MOVE_LINE not in dispatch.EXECUTED_KINDS
        assert dispatch.KIND_MOVE_LINE not in dispatch.SERIALIZED_KINDS


class TestTheGates:
    def test_a_good_request_passes(self):
        assert dispatch.move_line_problem(request(), base_frame=BASE, workspace=WORKSPACE) is None

    def test_a_camera_frame_pose_is_refused_not_transformed(self):
        problem = dispatch.move_line_problem(
            request(frame_id="camera_color_optical_frame"), base_frame=BASE, workspace=WORKSPACE
        )
        assert problem is not None
        assert "camera_color_optical_frame" in problem

    def test_an_unset_base_frame_closes_the_service(self):
        # Not "accept anything": with nothing to compare against, the check that
        # separates camera metres from base metres does not exist.
        assert dispatch.move_line_problem(request(), base_frame="", workspace=WORKSPACE) is not None

    def test_an_unstamped_target_is_refused(self):
        assert (
            dispatch.move_line_problem(
                request(stamp_sec=0, stamp_nanosec=0), base_frame=BASE, workspace=WORKSPACE
            )
            is not None
        )

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
    def test_a_non_finite_position_is_refused(self, bad):
        assert (
            dispatch.move_line_problem(
                request(position_m=(0.3, bad, 0.4)), base_frame=BASE, workspace=WORKSPACE
            )
            is not None
        )

    def test_an_unnormalised_quaternion_is_refused_not_scaled(self):
        # Scaling it would hide that the caller sent a different quantity.
        problem = dispatch.move_line_problem(
            request(orientation_xyzw=(0.0, 0.0, 0.0, 4.0)), base_frame=BASE, workspace=WORKSPACE
        )
        assert problem is not None
        assert "unit quaternion" in problem

    def test_a_slightly_unnormalised_quaternion_still_passes(self):
        assert (
            dispatch.move_line_problem(
                request(orientation_xyzw=(0.0, 0.0, 0.02, 0.9998)),
                base_frame=BASE,
                workspace=WORKSPACE,
            )
            is None
        )

    @pytest.mark.parametrize("ratio", [0.0, 0.04, 0.51, 1.0])
    def test_a_speed_outside_the_band_is_refused_not_clamped(self, ratio):
        assert (
            dispatch.move_line_problem(
                request(speed_ratio=ratio), base_frame=BASE, workspace=WORKSPACE
            )
            is not None
        )
        assert (
            dispatch.move_line_problem(
                request(accel_ratio=ratio), base_frame=BASE, workspace=WORKSPACE
            )
            is not None
        )

    def test_the_band_is_the_one_home_and_jog_use(self):
        assert (dispatch.SPEED_RATIO_MIN, dispatch.SPEED_RATIO_MAX) == (0.05, 0.5)

    @pytest.mark.parametrize("timeout", [0, -1])
    def test_a_missing_timeout_is_refused_not_defaulted(self, timeout):
        problem = dispatch.move_line_problem(
            request(timeout_ms=timeout), base_frame=BASE, workspace=WORKSPACE
        )
        assert problem is not None
        assert "no server default" in problem


class TestPosx:
    def test_metres_become_millimetres(self):
        out = posx.to_posx((0.35, -0.10, 0.42), (0.0, 0.0, 0.0, 1.0))
        assert out[:3] == pytest.approx([350.0, -100.0, 420.0])

    def test_the_identity_rotation_is_all_zero(self):
        assert posx.to_posx((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))[3:] == pytest.approx(
            [0.0, 0.0, 0.0]
        )

    def test_a_quarter_turn_about_z_is_the_first_angle(self):
        half = math.sqrt(0.5)
        angles = posx.to_posx((0.0, 0.0, 0.0), (0.0, 0.0, half, half))[3:]
        assert angles == pytest.approx([90.0, 0.0, 0.0], abs=1e-9)

    def test_the_quaternion_order_is_xyzw_not_wxyz(self):
        # `(0, 0, 0.7071, 0.7071)` is 90 deg about Z read as xyzw and 90 deg
        # about Y read as wxyz. Both are valid rotations; only one is ours.
        half = math.sqrt(0.5)
        assert posx.zyz_degrees((0.0, 0.0, half, half))[1] == pytest.approx(0.0, abs=1e-9)
        assert posx.zyz_degrees((0.0, half, half, 0.0))[1] == pytest.approx(90.0, abs=1e-9)

    @pytest.mark.parametrize("seed", range(12))
    def test_the_angles_reproduce_the_rotation(self, seed):
        import random

        rng = random.Random(seed)
        raw = [rng.gauss(0.0, 1.0) for _ in range(4)]
        norm = math.sqrt(sum(v * v for v in raw))
        quat = tuple(v / norm for v in raw)
        a, b, c = (math.radians(v) for v in posx.zyz_degrees(quat))
        ca, sa, cb, sb, cg, sg = (
            math.cos(a),
            math.sin(a),
            math.cos(b),
            math.sin(b),
            math.cos(c),
            math.sin(c),
        )
        rebuilt = (
            (ca * cb * cg - sa * sg, -ca * cb * sg - sa * cg, ca * sb),
            (sa * cb * cg + ca * sg, -sa * cb * sg + ca * cg, sa * sb),
            (-sb * cg, sb * sg, cb),
        )
        original = posx.rotation_matrix(quat)
        for row in range(3):
            assert rebuilt[row] == pytest.approx(original[row], abs=1e-9)

    def test_the_zero_quaternion_raises_rather_than_pointing_somewhere(self):
        with pytest.raises(ValueError):
            posx.to_posx((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0))

    @pytest.mark.parametrize("bad", [float("nan"), float("inf")])
    def test_a_non_finite_pose_raises(self, bad):
        with pytest.raises(ValueError):
            posx.to_posx((0.0, bad, 0.0), (0.0, 0.0, 0.0, 1.0))

    def test_practice_yaw0_is_the_vertical_zyz_branch(self):
        # #642: tool Z = (0,0,−1) → β = 180°. Corecode yaw0.
        half = math.sqrt(0.5)
        assert posx.zyz_degrees((half, half, 0.0, 0.0)) == pytest.approx((-90.0, 180.0, 0.0))

    def test_vertical_poses_170_apart_use_the_short_alpha(self):
        """Principal α jumps 190°; the unwrapped command must take 170°.

        #626 already picked the quaternion twin. This is the remaining Euler
        branch at β = 180°, which `amovel` interpolates as numbers.
        """

        half = math.sqrt(0.5)
        q0 = (half, half, 0.0, 0.0)
        current = posx.zyz_degrees(q0)
        half_yaw = math.radians(-170.0) / 2.0
        qz = (0.0, 0.0, math.sin(half_yaw), math.cos(half_yaw))
        target = _qmul(qz, q0)
        canonical = posx.zyz_degrees(target)
        nearest = posx.nearest_zyz_degrees(target, current)
        sent = posx.to_posx((0.0, 0.0, 0.0), target, current)[3:]
        assert abs(canonical[0] - current[0]) == pytest.approx(190.0, abs=1e-6)
        assert abs(nearest[0] - current[0]) == pytest.approx(170.0, abs=1e-6)
        assert sent == pytest.approx(nearest)
        rebuilt = _zyz_matrix(*nearest)
        original = posx.rotation_matrix(target)
        for row in range(3):
            assert rebuilt[row] == pytest.approx(original[row], abs=1e-9)

    def test_without_current_euler_the_principal_branch_is_unchanged(self):
        half = math.sqrt(0.5)
        q0 = (half, half, 0.0, 0.0)
        half_yaw = math.radians(-170.0) / 2.0
        target = _qmul((0.0, 0.0, math.sin(half_yaw), math.cos(half_yaw)), q0)
        assert posx.to_posx((0.0, 0.0, 0.0), target)[3:] == pytest.approx(posx.zyz_degrees(target))

    def test_live_zyz_prefers_vendor_posx_over_tool_quaternion(self):
        half = math.sqrt(0.5)
        tool = (half, half, 0.0, 0.0)
        vendor = (10.0, 20.0, 30.0)
        assert posx.live_zyz_deg(vendor, tool) == vendor
        assert posx.live_zyz_deg(None, tool) == pytest.approx((-90.0, 180.0, 0.0))
        assert posx.live_zyz_deg(None, None) is None
        assert posx.live_zyz_deg((float("nan"), 180.0, 0.0), tool) == pytest.approx(
            (-90.0, 180.0, 0.0)
        )

    def test_tool0_lookup_is_latest_not_a_detection_stamp(self):
        from rokey_p2_robot.latest_tool import TOOL_FRAME, lookup_tool_xyzw

        half = math.sqrt(0.5)
        buffer = _FakeTfBuffer((half, half, 0.0, 0.0))
        got = lookup_tool_xyzw(buffer, base_frame="base_link", stamp="latest", timeout=0.1)
        assert got == pytest.approx((half, half, 0.0, 0.0))
        assert buffer.calls[0][:2] == ("base_link", TOOL_FRAME)
        assert buffer.calls[0][2] == "latest"
        assert (
            lookup_tool_xyzw(
                _FakeTfBuffer(error="no frame"),
                base_frame="base_link",
                stamp="latest",
                timeout=0.1,
            )
            is None
        )
        assert lookup_tool_xyzw(buffer, base_frame="", stamp="latest", timeout=0.1) is None
        assert TOOL_FRAME == "tool0"

    def test_move_line_passes_vendor_posx_euler_into_to_posx(self):
        text = NODE_PATH.read_text(encoding="utf-8")
        assert "to_posx(" in text
        assert "read_tcp_zyz_deg" in text
        assert "_live_zyz_deg" in text
        assert "lookup_tool_xyzw" in text
        run = text.split("def _run_move_line", 1)[1].split("def ", 1)[0]
        assert "self._live_zyz_deg()" in run
        live = text.split("def _live_zyz_deg", 1)[1].split("def ", 1)[0]
        assert "read_tcp_zyz_deg" in live
        assert "rclpy.time.Time()" in live
        assert "header.stamp" not in live
        assert "MoveLine.Request" not in run


class _FakeTfBuffer:
    def __init__(self, xyzw=None, *, error: str | None = None) -> None:
        self.xyzw = xyzw
        self.error = error
        self.calls: list[tuple[object, ...]] = []

    def lookup_transform(self, target, source, stamp, timeout=None):
        self.calls.append((target, source, stamp, timeout))
        if self.error is not None:
            raise RuntimeError(self.error)

        class _Rotation:
            def __init__(self, xyzw) -> None:
                self.x, self.y, self.z, self.w = xyzw

        class _Transform:
            def __init__(self, xyzw) -> None:
                self.rotation = _Rotation(xyzw)

        class _Message:
            def __init__(self, xyzw) -> None:
                self.transform = _Transform(xyzw)

        return _Message(self.xyzw)


def _qmul(left, right):
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return (
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
        lw * rw - lx * rx - ly * ry - lz * rz,
    )


def _zyz_matrix(alpha_deg, beta_deg, gamma_deg):
    a, b, c = (math.radians(v) for v in (alpha_deg, beta_deg, gamma_deg))
    ca, sa, cb, sb, cg, sg = (
        math.cos(a),
        math.sin(a),
        math.cos(b),
        math.sin(b),
        math.cos(c),
        math.sin(c),
    )
    return (
        (ca * cb * cg - sa * sg, -ca * cb * sg - sa * cg, ca * sb),
        (sa * cb * cg + ca * sg, -sa * cb * sg + ca * cg, sa * sb),
        (-sb * cg, sb * sg, cb),
    )


def watcher(
    *,
    settled=5,
    gap_s=0.0133,
    start_budget_s=1.0,
    timeout_s=8.0,
    displacement=DISPLACEMENT_RAD,
) -> MotionWatcher:
    return MotionWatcher(
        window=StopWindow(settled_samples=settled, max_gap_s=gap_s, max_displacement=displacement),
        start_budget_s=start_budget_s,
        timeout_s=timeout_s,
    )


def feed(w: MotionWatcher, samples, *, step=0.01, start=0.0):
    at = start
    for sample in samples:
        w.observe(sample, at)
        at += step
    return w.state


STILL = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


class TestTheWatcher:
    def test_standing_still_before_the_move_is_not_arrival(self):
        # The whole point. 20 identical samples, far more than `settled_samples`,
        # arriving before the arm has moved once.
        assert feed(watcher(), [STILL] * 20) is MotionState.WAITING

    def test_never_moving_within_the_budget_is_its_own_failure(self):
        state = feed(watcher(start_budget_s=0.05), [STILL] * 20)
        assert state is MotionState.NEVER_MOVED

    def test_movement_then_stillness_settles(self):
        moving = [(0.0, 0.0, 0.0, 0.0, 0.0, i * 1e-3) for i in range(1, 8)]
        w = watcher()
        assert feed(w, [STILL, *moving, *([moving[-1]] * 8)]) is MotionState.SETTLED
        assert w.settled_at_s is not None

    def test_it_does_not_settle_before_the_window_is_full_of_stillness(self):
        # The window spans `settled_samples`; until every sample in it is from
        # after the arm stopped, the oldest one still carries the motion.
        moving = [(0.0, 0.0, 0.0, 0.0, 0.0, i * 1e-3) for i in range(1, 4)]
        w = watcher(settled=5)
        assert feed(w, [STILL, *moving, *([moving[-1]] * 4)]) is MotionState.MOVING

    def test_clustered_quantisation_ticks_do_not_delay_the_verdict(self):
        """The failure that killed the exact comparison.

        The toggles are not spread out. Across 55 minutes the 781 gaps between
        them ran 9.3 ms at the shortest, 20 ms median, **89.2% under 200 ms**,
        and the longest cluster spanned 3390 ms. Under `current != previous`
        each one restarts the settle count, so a **parked** arm reads as still
        moving for up to 3.59 s — 72% of a 5 s start budget — and `_abandon`
        then sends a MoveStop into a perfectly normal move.

        From an anchor, a toggle is one quantum however often it flips.
        """

        held = (0.0, 0.0, 0.0, 0.0, 0.0, 1e-3)
        moved = [(0.0, 0.0, 0.0, 0.0, 0.0, i * 1e-3) for i in range(1, 4)]
        w = watcher(settled=5)
        feed(w, [STILL, *moved])
        assert w.state is MotionState.MOVING
        ticking = [(0.0, 0.0, 0.0, QUANTUM_RAD if i % 2 else 0.0, 0.0, 1e-3) for i in range(8)]
        assert feed(w, [held, *ticking], start=0.04) is MotionState.SETTLED

    def test_the_measured_floor_sits_under_the_threshold_and_the_motion_over_it(self):
        assert QUANTUM_RAD < DISPLACEMENT_RAD < SLOW_MOTION_RAD_PER_100MS
        assert SLOW_MOTION_RAD_PER_100MS / QUANTUM_RAD > 100

    def test_the_slowest_measured_motion_reads_as_moving(self):
        step = SLOW_MOTION_RAD_PER_100MS / 10
        samples = [(0.0, 0.0, 0.0, 0.0, 0.0, i * step) for i in range(1, 25)]
        assert feed(watcher(settled=10), samples) is MotionState.MOVING

    def test_a_gap_wider_than_the_stream_is_a_refusal_not_an_arrival(self):
        moved = (0.0, 0.0, 0.0, 0.0, 0.0, 1e-3)
        w = watcher(settled=2)
        w.observe(STILL, 0.0)
        w.observe(moved, 0.01)
        assert w.observe(moved, 0.10) is MotionState.STREAM_STALE

    def test_a_gap_inside_the_configured_worst_is_fine(self):
        # The test window is 13.3 ms; the number a deployment should use is the
        # moving stream's 18.23 ms, which is a parameter, not a constant here.
        moved = (0.0, 0.0, 0.0, 0.0, 0.0, 1e-3)
        w = watcher(settled=2)
        w.observe(STILL, 0.0)
        w.observe(moved, 0.010)
        w.observe(moved, 0.0232)  # 13.2 ms, just inside the configured 13.3
        assert w.state is MotionState.MOVING

    def test_a_move_that_never_stops_times_out(self):
        samples = [(0.0, 0.0, 0.0, 0.0, 0.0, i * 1e-3) for i in range(1, 40)]
        assert feed(watcher(timeout_s=0.1), samples) is MotionState.TIMED_OUT

    def test_a_finished_watcher_does_not_change_its_mind(self):
        w = watcher(start_budget_s=0.02)
        feed(w, [STILL] * 10)
        assert w.state is MotionState.NEVER_MOVED
        assert w.observe((0.0, 0.0, 0.0, 0.0, 0.0, 1.0), 5.0) is MotionState.NEVER_MOVED

    @pytest.mark.parametrize("bad", [0, -1])
    def test_the_window_refuses_a_meaningless_sample_count(self, bad):
        with pytest.raises(ValueError):
            StopWindow(settled_samples=bad, max_gap_s=0.0133, max_displacement=DISPLACEMENT_RAD)

    @pytest.mark.parametrize("bad", [0.0, -0.01])
    def test_the_window_refuses_a_meaningless_gap(self, bad):
        with pytest.raises(ValueError):
            StopWindow(settled_samples=5, max_gap_s=bad, max_displacement=DISPLACEMENT_RAD)

    @pytest.mark.parametrize("bad", [0.0, -1e-6])
    def test_the_window_refuses_a_zero_displacement_threshold(self, bad):
        # Zero would mean "any quantisation toggle is movement" — which the
        # 55-minute recording shows happening every 4.2 s on a parked arm.
        with pytest.raises(ValueError):
            StopWindow(settled_samples=5, max_gap_s=0.0133, max_displacement=bad)


class TestTheNodeCallback:
    """Read as source: `robot_control_node` imports rclpy."""

    @staticmethod
    def source() -> str:
        return NODE_PATH.read_text(encoding="utf-8")

    @classmethod
    def function(cls, name: str) -> ast.FunctionDef:
        for node in ast.walk(ast.parse(cls.source())):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
        raise AssertionError(f"{name} is gone")

    @staticmethod
    def calls(node: ast.AST) -> list[str]:
        out = []
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    out.append(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    out.append(child.func.attr)
        return out

    def test_the_service_is_registered_under_its_own_name(self):
        assert 'MOVE_LINE_SERVICE = "/robot_control_node/move_line"' in (
            (ROBOT_PKG / "rokey_p2_robot" / "topics.py").read_text(encoding="utf-8")
        )
        source = self.source()
        assert "MOVE_LINE_SERVICE," in source
        assert "self._on_move_line," in source

    def test_it_sends_the_async_movel_not_the_blocking_one(self):
        # `movel` would hold `_motion_lock` for the whole motion and stop
        # `observe()` — the cost that got W2 rejected (#225).
        driver = (ROBOT_PKG / "rokey_p2_robot" / "dsr.py").read_text(encoding="utf-8")
        assert "amovel" in driver
        assert '"movel"' not in driver

    def test_it_takes_the_same_slot_home_and_jog_take(self):
        assert "acquire" in self.calls(self.function("_on_move_line"))

    def test_it_checks_the_frame_before_sending(self):
        body = self.function("_on_move_line")
        source = ast.get_source_segment(self.source(), body)
        assert source is not None
        assert source.index("move_line_problem") < source.index("acquire")

    def test_the_wait_loop_reads_the_cancel_flag(self):
        # Source-level only: this says the name is read in the loop, not when.
        # The behaviour that matters — a stop landing *during* the send — is
        # `TestStopDuringTheSend` below, which runs the driver for real.
        assert "cancelled" in self.calls(self.function("_run_move_line"))

    def test_the_settle_numbers_have_no_defaults(self):
        source = self.source()
        for name in (
            "move_line_settled_samples",
            "move_line_max_gap_ms",
            "move_line_start_budget_ms",
            "move_line_max_displacement_deg",
        ):
            assert f'declare_parameter("{name}", 0' in source
        assert 'declare_parameter("base_frame", "")' in source

    def test_the_executor_has_a_thread_for_the_blocking_call(self):
        # The node's own invariant test pins threads == callback groups; this
        # one only records why the count moved. `move_line` holds its thread
        # for the whole motion; the gripper holds its thread until busy
        # clears (up to 8 s). A shared one would stall a lane.
        assert "num_threads=9" in self.source()

    def test_wrist_singularity_is_judged_before_the_send(self):
        body = self.function("_run_move_line")
        source = ast.get_source_segment(self.source(), body)
        assert source is not None
        assert source.index("joint_sample_problem") < source.index("wrist_singularity_problem")
        assert source.index("wrist_singularity_problem") < source.index("send_move_line")
        assert "joints_rad=joints" in source

    def test_joint_state_positions_are_mapped_by_name_before_caching(self):
        assert "ordered_arm_joints" in self.calls(self.function("_on_joint_states"))


class TestManipulabilityScaledAmovel:
    """Keep Doosan vel/acc ceilings; never pass time because it discards them."""

    class Api:
        def __init__(self, j5_deg: float = 90.0) -> None:
            self.j5_deg = j5_deg
            self.kwargs: dict | None = None
            self.posj_calls = 0

        def amovel(self, posx_values, vel=None, acc=None, time=None, ref=None):
            del posx_values
            self.kwargs = {"vel": vel, "acc": acc, "time": time, "ref": ref}
            return 0

        def get_current_posj(self):
            self.posj_calls += 1
            return [0.0, 0.0, 90.0, 0.0, self.j5_deg, 0.0]

    def test_time_is_omitted_so_doosan_does_not_ignore_vel_and_acc(self):
        api = self.Api()
        driver = DsrDriver(api, move_stop=lambda mode: dispatch.DriverResult(True, "ok", ""))
        result = driver.send_move_line(MOVE_LINE_POSX, 0.2, 0.2, joints_rad=HOME_RAD)
        assert result.success is True
        assert api.kwargs == {
            "vel": pytest.approx(50.0),
            "acc": pytest.approx(200.0),
            "time": None,
            "ref": 0,
        }
        assert "time=" not in result.detail
        assert api.posj_calls == 0

    def test_wrist_damping_cuts_vel_and_acc_before_the_send(self):
        api = self.Api(j5_deg=5.0)
        driver = DsrDriver(api, move_stop=lambda mode: dispatch.DriverResult(True, "ok", ""))
        result = driver.send_move_line(
            MOVE_LINE_POSX,
            0.2,
            0.2,
            joints_rad=(0.0, 0.0, 0.0, 0.0, math.radians(5.0), 0.0),
        )
        assert result.success is True
        assert api.kwargs is not None
        assert api.kwargs["vel"] < 50.0
        assert api.kwargs["acc"] < 200.0
        assert api.kwargs["time"] is None
        assert api.posj_calls == 0

    def test_missing_joints_are_refused_without_a_second_posj(self):
        api = self.Api()
        driver = DsrDriver(api, move_stop=lambda mode: dispatch.DriverResult(True, "ok", ""))
        result = driver.send_move_line(MOVE_LINE_POSX, 0.2, 0.2)
        assert result.success is False
        assert "missing" in result.detail
        assert api.kwargs is None
        assert api.posj_calls == 0


class TestStopDuringTheSend:
    """The window between `_cancel.clear()` and `amovel` returning.

    Found by 작전 reviewing #510. `stop` arriving there sets the flag and fires
    its own MoveStop **while the arm is still standing**, so that MoveStop halts
    nothing; `amovel` then starts the motion. Before the fix the caller got
    "cancelled" for an arm that was moving with nobody stopping it.

    Everything else in this PR closes a narrow window, so this one does not get
    to stay open because it is narrow.
    """

    class Api:
        """`amovel` sets the driver's cancel flag, the way a `stop` on another
        thread would land mid-call."""

        def __init__(self, driver_box: list) -> None:
            self.driver_box = driver_box
            self.calls: list[str] = []

        def amovel(self, posx_values, vel=None, acc=None, ref=None):
            del posx_values, vel, acc, ref
            self.calls.append("amovel")
            self.driver_box[0]._cancel.set()
            return 0

    def build(self, *, halt_ok: bool = True):
        box: list = []
        api = self.Api(box)
        sent: list[int] = []

        def move_stop(mode: int):
            sent.append(mode)
            return dispatch.DriverResult(
                halt_ok,
                dispatch.CODE_OK if halt_ok else dispatch.CODE_DSR_FAILED,
                "request sent" if halt_ok else "no server",
            )

        driver = DsrDriver(api, move_stop=move_stop)
        box.append(driver)
        return driver, api, sent

    def test_a_stop_during_the_send_halts_the_arm(self):
        driver, api, sent = self.build()
        result = driver.send_move_line(MOVE_LINE_POSX, 0.2, 0.2, joints_rad=HOME_RAD)
        assert api.calls == ["amovel"]
        assert sent, "the arm was started and never halted"
        assert result.success is False
        assert result.code == dispatch.CODE_CANCELLED

    def test_a_halt_that_did_not_go_out_is_not_reported_as_a_cancellation(self):
        # ADR 0005 keeps stop failure as its own branch: "the stop did not
        # leave" and "the move was cancelled" are different things to be told.
        driver, _api, sent = self.build(halt_ok=False)
        result = driver.send_move_line(MOVE_LINE_POSX, 0.2, 0.2, joints_rad=HOME_RAD)
        assert sent
        assert result.success is False
        assert result.code == dispatch.CODE_DSR_FAILED
        assert "halt failed" in result.detail

    def test_an_uncancelled_send_reports_acceptance_not_completion(self):
        class Quiet:
            def amovel(self, posx_values, vel=None, acc=None, ref=None):
                del posx_values, vel, acc, ref
                return 0

        driver = DsrDriver(Quiet(), move_stop=lambda mode: dispatch.DriverResult(True, "ok", ""))
        result = driver.send_move_line(MOVE_LINE_POSX, 0.2, 0.2, joints_rad=HOME_RAD)
        assert result.success is True
        assert "accepted" in result.detail
        assert "completed" not in result.detail


class TestWhichEndingsLeaveTheArmRunning:
    """`amovel` returns before the motion starts; the arm travels on its own.

    So an ending is not a stop. Returning `success=false` and releasing the
    motion slot without sending MoveStop leaves an arm in motion that nobody is
    watching — the same sentence as the `_cancel` race, one exit further down
    (작전 09-08 review of #510).
    """

    def test_settling_needs_no_halt(self):
        assert needs_halt(MotionState.SETTLED) is False

    def test_never_having_moved_needs_no_halt(self):
        # The one ending with nothing to send: a MoveStop would halt a motion
        # that does not exist.
        assert needs_halt(MotionState.NEVER_MOVED) is False

    @pytest.mark.parametrize(
        "state",
        [
            MotionState.WAITING,
            MotionState.MOVING,
            MotionState.TIMED_OUT,
            MotionState.STREAM_STALE,
        ],
    )
    def test_every_other_ending_leaves_the_arm_running(self, state):
        assert needs_halt(state) is True

    def test_every_state_is_classified(self):
        # A state added later must be decided, not default to "no halt". This
        # fails the moment one is added without a line in `needs_halt`.
        classified = {MotionState.SETTLED, MotionState.NEVER_MOVED}
        for state in MotionState:
            assert needs_halt(state) is (state not in classified)


class TestTheAbandonPath:
    """The node's exit that must stop the arm, read where it can be read."""

    @staticmethod
    def source() -> str:
        return NODE_PATH.read_text(encoding="utf-8")

    def test_the_abandon_path_sends_a_stop(self):
        body = ast.get_source_segment(self.source(), TestTheNodeCallback.function("_abandon"))
        assert body is not None
        assert "self._driver.stop()" in body

    def test_a_halt_that_did_not_go_out_is_not_reported_as_a_timeout(self):
        # ADR 0005 again: "the stop did not leave" and "the move did not
        # finish" are different things to be told.
        body = ast.get_source_segment(self.source(), TestTheNodeCallback.function("_abandon"))
        assert body is not None
        assert body.index("halt.success") < body.index("the arm was halted")
        assert "CODE_DSR_FAILED" in body

    def test_the_watch_loop_routes_its_endings_through_the_policy(self):
        body = ast.get_source_segment(self.source(), TestTheNodeCallback.function("_run_move_line"))
        assert body is not None
        assert "needs_halt(" in body
        # The no-verdict exit is a moving arm too, so it abandons rather than
        # merely reporting.
        assert body.index("_abandon(") < body.index("needs_halt(")


class TestTheGapValueIsNotAThreshold:
    def test_the_docstring_says_the_measurement_is_not_the_setting(self):
        # 13.3 ms is the widest gap one recording showed. Setting the parameter
        # to exactly that trips `stream_stale` on the first 14 ms hiccup, and
        # then the path that stops the arm becomes the ordinary path.
        text = (VISION_ROBOT / "motion_complete.py").read_text(encoding="utf-8")
        assert "observation, not a threshold" in text

    def test_the_srv_names_the_reference_point(self):
        # `frame_id` says which frame; it cannot say which point on the arm.
        # Flange and TCP were 240.0 mm apart on 09-08.
        text = SRV_PATH.read_text(encoding="utf-8")
        assert "ACTIVE TCP" in text
        assert "240.0 mm" in text


class TestTheRefusalTellsWhereTheNumbersCameFrom:
    """The message a person setting these parameters actually reads.

    It said "ADR 0005 T_stop is not measured yet" — true when written, and
    false from 09-08, when the W3 runs measured it. A refusal that describes a
    state the repository has moved past sends the reader looking for a
    measurement that already exists (머전 09-08).
    """

    @staticmethod
    def refusal() -> str:
        """The returned string only — comments around it are not what ships.

        Slicing the whole function caught this file's own note about the old
        wording, which is the fourth time today a check matched the sentence
        describing the thing rather than the thing.
        """

        source = NODE_PATH.read_text(encoding="utf-8")
        body = source[source.index("def _move_line_window") : source.index("def _on_move_line")]
        tree = ast.parse(textwrap.dedent(body))
        parts = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        return " ".join(parts)

    def test_it_does_not_still_say_the_measurement_is_missing(self):
        assert "not measured yet" not in self.refusal()

    def test_it_points_at_the_measurement(self):
        text = self.refusal()
        assert "2026-09-08" in text
        assert "W3" in text

    def test_it_carries_the_numbers_a_reader_needs(self):
        text = self.refusal()
        for value in ("58 ms", "0.000148", "0.0225", "18.23"):
            assert value in text, f"the refusal dropped {value}"

    def test_it_warns_off_the_stationary_gap_figure(self):
        # 13.3 ms came from a parked recording. This parameter guards a move,
        # and the moving stream's worst gap is 18.23 ms — sizing a motion guard
        # from stationary data trips it on the ordinary case, and the ordinary
        # case here ends in a MoveStop (작전 T0908-76, 공마3 정정).
        text = self.refusal()
        assert "13.3 ms" in text and "parked arm" in text
        assert "MOVING" in text

    def test_it_says_the_numbers_are_not_defaults(self):
        # One arm, one day, one speed. The next rig may differ, and a reader
        # who copies these without knowing that has been misled by us.
        assert "not defaults" in self.refusal()


class TestTheUnitConversionHappensOnce:
    def test_the_parameter_is_degrees_and_the_judgment_is_radians(self):
        # The measurements are written in degrees and get copied from that
        # document; the samples are radians. One conversion, at the read.
        source = NODE_PATH.read_text(encoding="utf-8")
        assert 'declare_parameter("move_line_max_displacement_deg"' in source
        assert "math.radians(displacement_deg)" in source

    def test_the_pure_module_never_converts(self):
        # A second conversion anywhere would be the 1000x class of error the
        # posx module exists to warn about.
        text = (VISION_ROBOT / "motion_complete.py").read_text(encoding="utf-8")
        assert "radians(" not in text
        assert "degrees(" not in text


class TestTheDetectionFloor:
    """What the configuration makes invisible — stated, not discovered later.

    Declaring "stopped" means waiting `T` and requiring under `Δ` of travel, so
    motion slower than `Δ / T` reads as stopped **whatever the comparison is**.
    Anchoring stops noise from eating into `T`; it does not remove the floor.
    That is the half of the anchor proposal that does not hold: 0.010 °/s does
    cross 0.002° in 200 ms, but a 200 ms settle window finishes counting in the
    same 200 ms, and the settle wins the tie.
    """

    def test_the_floor_is_the_ratio_not_either_parameter(self):
        window = StopWindow(
            settled_samples=20, max_gap_s=0.04, max_displacement=math.radians(0.002)
        )
        assert math.degrees(window.slowest_detectable(0.01)) == pytest.approx(0.010)

    @pytest.mark.parametrize(
        ("samples", "expected_deg_s"),
        [(10, 0.020), (20, 0.010), (50, 0.004), (100, 0.002)],
    )
    def test_a_longer_settle_window_sees_slower_motion(self, samples, expected_deg_s):
        window = StopWindow(
            settled_samples=samples, max_gap_s=0.04, max_displacement=math.radians(0.002)
        )
        assert math.degrees(window.slowest_detectable(0.01)) == pytest.approx(expected_deg_s)

    def test_the_floor_cannot_go_under_the_noise_without_the_toggles_returning(self):
        window = StopWindow(settled_samples=20, max_gap_s=0.04, max_displacement=QUANTUM_RAD)
        assert math.degrees(window.slowest_detectable(0.01)) == pytest.approx(0.00074, abs=1e-5)

    def test_motion_at_the_floor_settles_and_the_message_says_so(self):
        """The known limit, demonstrated rather than asserted away.

        At the floor the arm is moving and this watcher says arrived. A test
        that pretended otherwise would be the more dangerous artifact, so it is
        here — and the settle message carries the number so the reply says what
        it could not have seen.
        """

        w = watcher(settled=20)
        step = DISPLACEMENT_RAD / 20
        feed(w, [STILL, (0.0, 0.0, 0.0, 0.0, 0.0, 1.0)])
        assert w.state is MotionState.MOVING
        creeping = [(0.0, 0.0, 0.0, 0.0, 0.0, 1.0 + i * step) for i in range(1, 21)]
        assert feed(w, creeping, start=0.02) is MotionState.SETTLED
        assert "would have looked the same" in w.detail

    def test_a_configuration_that_sees_the_creep_does_not_settle_on_it(self):
        # The same creep with a five-times-longer window. Nothing about the
        # comparison changed — only the ratio.
        w = watcher(settled=100)
        step = DISPLACEMENT_RAD / 20
        feed(w, [STILL, (0.0, 0.0, 0.0, 0.0, 0.0, 1.0)])
        creeping = [(0.0, 0.0, 0.0, 0.0, 0.0, 1.0 + i * step) for i in range(1, 41)]
        assert feed(w, creeping, start=0.02) is MotionState.MOVING

    def test_a_zero_sample_period_is_refused(self):
        window = StopWindow(settled_samples=20, max_gap_s=0.04, max_displacement=DISPLACEMENT_RAD)
        with pytest.raises(ValueError):
            window.slowest_detectable(0.0)


class TestTheWorkspaceGate:
    """09-08: a target past the arm's limits made the controller switch its own
    servos off. Nobody pressed stop — the robot refused, after the request had
    already reached it.

    The box is **necessary, not sufficient**: a pose inside it can still be
    unreachable, because joint limits and singularities are not an axis-aligned
    volume. What it catches is the class that took the robot down.
    """

    def test_a_target_inside_the_box_passes(self):
        assert (
            dispatch.move_line_problem(
                request(position_m=(0.35, -0.10, 0.42)), base_frame=BASE, workspace=WORKSPACE
            )
            is None
        )

    @pytest.mark.parametrize(
        ("position", "axis"),
        [
            ((0.05, 0.0, 0.4), "x"),
            ((0.90, 0.0, 0.4), "x"),
            ((0.35, -0.75, 0.4), "y"),
            ((0.35, 0.75, 0.4), "y"),
            ((0.35, 0.0, 0.01), "z"),
            ((0.35, 0.0, 1.20), "z"),
        ],
    )
    def test_a_target_outside_any_face_is_refused(self, position, axis):
        problem = dispatch.move_line_problem(
            request(position_m=position), base_frame=BASE, workspace=WORKSPACE
        )
        assert problem is not None
        assert problem.startswith("target is outside the configured workspace")
        assert f"{axis}=" in problem

    def test_the_refusal_says_by_how_much_and_against_what(self):
        # "Outside" alone cannot be acted on. The caller has to know what to
        # change and by how much.
        problem = dispatch.move_line_problem(
            request(position_m=(0.95, 0.0, 0.4)), base_frame=BASE, workspace=WORKSPACE
        )
        assert problem is not None
        assert "0.1500 m above" in problem
        assert "0.8000" in problem

    def test_the_target_is_refused_not_clamped(self):
        """A clamped goal is a motion nobody requested.

        `jog` clamps and that is right for `jog` — an interactive increment
        that stops at the edge is what the operator meant. `move_line` carries
        a goal, and a goal moved for us puts the gripper somewhere else: it
        closes on nothing, or on something it should not have touched.
        """

        source = (ROBOT_PKG / "rokey_p2_robot" / "dispatch.py").read_text(encoding="utf-8")
        box = next(
            node
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.ClassDef) and node.name == "WorkspaceBox"
        )
        # Read the calls, not the text. A text search for "clamp" finds the
        # docstring above explaining why this does not clamp — the fourth time
        # today a rule's own statement matched a search for breaking it.
        called = {
            child.func.id
            for child in ast.walk(box)
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
        }
        assert not called & {"min", "max", "clamp"}, (
            f"the box repairs the target instead of refusing it: {called}"
        )

    def test_without_a_fixture_floor_only_the_reach_envelope_applies(self):
        """The default. Leaving it out must behave exactly as before."""

        box = WorkspaceBox(min_m=(0.10, -0.60, 0.05), max_m=(0.80, 0.60, 0.90))
        assert box.z_floor_m == pytest.approx(0.05)
        assert box.outside((0.4, 0.0, 0.06)) is None

    def test_a_fixture_floor_raises_the_limit_and_says_which_one(self):
        """09-10: `z_min` was measured as the work surface with a sponge mat
        down. Taking the mat away dropped every grasp 7.4 mm and the gate
        refused a plan that was right, in a sentence that did not say the
        fixture was the reason."""

        box = WorkspaceBox(
            min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90), surface_floor_m=0.010
        )
        assert box.z_floor_m == pytest.approx(0.010)
        refusal = box.outside((0.4, 0.0, 0.0026))
        assert refusal is not None
        assert "work-surface floor" in refusal
        assert "the reach envelope would allow" in refusal

    def test_a_fixture_floor_below_the_envelope_cannot_lower_it(self):
        """Whoever sets the fixture cannot hand the arm more room than it has."""

        box = WorkspaceBox(
            min_m=(0.10, -0.60, 0.05), max_m=(0.80, 0.60, 0.90), surface_floor_m=-0.30
        )
        assert box.z_floor_m == pytest.approx(0.05)
        refusal = box.outside((0.4, 0.0, 0.0))
        assert refusal is not None and "reach envelope" in refusal

    def test_the_bare_surface_passes_once_the_fixture_floor_is_lowered(self):
        """The sponge case, both ways round: the same arm, two fixtures, two
        floors — which is what one number could not express."""

        envelope = {"min_m": (0.10, -0.60, -0.02), "max_m": (0.80, 0.60, 0.90)}
        with_mat = WorkspaceBox(**envelope, surface_floor_m=0.010)
        bare = WorkspaceBox(**envelope, surface_floor_m=0.002)
        assert with_mat.outside((0.4, 0.0, 0.0026)) is not None
        assert bare.outside((0.4, 0.0, 0.0026)) is None
        # And the mat's own grasps still pass on the lower floor.
        assert bare.outside((0.4, 0.0, 0.0100)) is None

    def test_an_observed_floor_replaces_a_stale_static_fixture(self):
        """09-10 leftover: static 10 mm must not beat a live plane at 0 mm."""

        box = WorkspaceBox(
            min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90), surface_floor_m=0.010
        )
        assert box.outside((0.4, 0.0, 0.0026), observed_surface_floor_m=0.0) is None
        refusal = box.outside((0.4, 0.0, 0.0026), observed_surface_floor_m=0.050)
        assert refusal is not None
        assert "observed support floor" in refusal

    def test_observed_floor_cannot_lower_the_reach_envelope(self):
        box = WorkspaceBox(min_m=(0.10, -0.60, 0.05), max_m=(0.80, 0.60, 0.90))
        refusal = box.outside((0.4, 0.0, 0.0), observed_surface_floor_m=-0.30)
        assert refusal is not None and "reach envelope" in refusal

    def test_move_line_carries_the_observed_floor_on_the_request(self):
        problem = dispatch.move_line_problem(
            request(
                position_m=(0.35, -0.10, 0.0026),
                has_surface_floor=True,
                surface_floor_m=0.0,
            ),
            base_frame=BASE,
            workspace=WorkspaceBox(
                min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90), surface_floor_m=0.010
            ),
        )
        assert problem is None

    def test_the_seat_margin_applies_only_to_an_observation(self):
        """5 mm is RANSAC noise on a live plane, not a gift to a stale static."""

        box = WorkspaceBox(
            min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90), surface_floor_m=0.010
        )
        assert dispatch.SEAT_FLOOR_M == pytest.approx(0.005)
        vision = (
            ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "grasp" / "table_remove.py"
        ).read_text(encoding="utf-8")
        assert "SEAT_FLOOR_M = 0.005" in vision
        source = (ROBOT_PKG / "rokey_p2_robot" / "dispatch.py").read_text(encoding="utf-8")
        assert "rokey_p2_vision" not in source
        assert box.outside((0.4, 0.0, 0.006), observed_surface_floor_m=0.010) is None
        assert box.outside((0.4, 0.0, 0.004), observed_surface_floor_m=0.010) is not None
        assert box.outside((0.4, 0.0, 0.007)) is not None

    def test_a_flag_off_floor_value_is_not_an_observation(self):
        problem = dispatch.move_line_problem(
            request(
                position_m=(0.35, -0.10, 0.06),
                has_surface_floor=False,
                surface_floor_m=0.50,
            ),
            base_frame=BASE,
            workspace=WorkspaceBox(
                min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90), surface_floor_m=0.010
            ),
        )
        assert problem is None

    def test_a_non_finite_observed_floor_is_refused(self):
        problem = dispatch.move_line_problem(
            request(
                position_m=(0.35, -0.10, 0.06),
                has_surface_floor=True,
                surface_floor_m=float("nan"),
            ),
            base_frame=BASE,
            workspace=WorkspaceBox(
                min_m=(0.10, -0.60, -0.02), max_m=(0.80, 0.60, 0.90), surface_floor_m=0.010
            ),
        )
        assert problem is not None
        assert "not finite" in problem

    def test_a_fixture_floor_above_the_ceiling_is_refused_at_construction(self):
        with pytest.raises(ValueError):
            WorkspaceBox(min_m=(0.10, -0.60, 0.05), max_m=(0.80, 0.60, 0.90), surface_floor_m=1.5)

    def test_the_node_declares_the_fixture_floor_separately(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        assert '"move_line_surface_floor_mm",\n            [0.0] * 0,' in source
        assert "takes one number (millimetres) or nothing" in source

    def test_an_empty_box_is_refused_at_construction(self):
        with pytest.raises(ValueError):
            WorkspaceBox(min_m=(0.5, 0.0, 0.0), max_m=(0.5, 1.0, 1.0))

    @pytest.mark.parametrize("bad", [float("nan"), float("inf")])
    def test_non_finite_bounds_are_refused(self, bad):
        with pytest.raises(ValueError):
            WorkspaceBox(min_m=(bad, 0.0, 0.0), max_m=(1.0, 1.0, 1.0))

    def test_the_node_refuses_while_the_box_is_unset(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        assert '"move_line_workspace_bounds_mm",\n            [0.0] * 0,' in source
        assert "must be six numbers" in source

    def test_the_parameter_is_millimetres_and_the_box_is_metres(self):
        # `config/pick_and_place.yaml` already says `workspace_bounds_mm`, and
        # the poses are metres. One conversion, at the read.
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "bounds_mm[0] / 1000.0" in source
        body = (ROBOT_PKG / "rokey_p2_robot" / "dispatch.py").read_text(encoding="utf-8")
        box = body[body.index("class WorkspaceBox") : body.index("def move_line_problem")]
        assert "1000" not in box, "the box must not convert; it is already metres"


class TestTheFiguresMatchTheDeployedParameters:
    """The docstring and `default.yaml` carry the same measurements.

    Two places state what this arm did on 09-08: the parameter file a
    deployment edits, and the module that judges with them. They drifted once
    already — the refusal message still said `T_stop` was unmeasured a day
    after it was measured — so this pins them to each other rather than to a
    number typed twice.
    """

    @staticmethod
    def sources() -> tuple[str, str]:
        module = (VISION_ROBOT / "motion_complete.py").read_text(encoding="utf-8")
        config = (ROOT / "ros2" / "rokey_p2_bringup" / "config" / "default.yaml").read_text(
            encoding="utf-8"
        )
        return module, config

    @pytest.mark.parametrize(
        "figure",
        [
            "102 ms",  # dead time, timed inside an rclpy client
            "0.2815",  # slowest joint at speed_ratio 0.05
            "28.2x",  # ...against the floor this pair produces
            "5.1 s",  # settling ring after the arm stops
            "252",  # position changes during that ring
            "8.4x",  # threshold over the ring
        ],
    )
    def test_the_module_carries_the_measured_figure(self, figure):
        module, config = self.sources()
        assert figure in module, f"the judgment does not mention {figure}"
        assert figure.rstrip("xs ") in config, f"{figure} is not in the parameter file either"

    def test_the_ring_is_named_as_the_path_a_move_actually_takes(self):
        # The 55-minute parked analysis was withdrawn by the person who ran it:
        # an arm that has been standing for an hour is not the arm `move_line`
        # meets. Both are kept, and which is which is the point.
        module, _ = self.sources()
        assert "parked" in module and "just stopped moving" in module

    def test_the_srv_tells_the_caller_to_budget_settling(self):
        # A timeout sized to the travel alone expires during normal settling,
        # and that ending stops the arm.
        text = SRV_PATH.read_text(encoding="utf-8")
        assert "TRAVEL PLUS SETTLING" in text
        assert "10.6" in text and "5.4" in text


class TestTheBoundsParameterCanActuallyBeSet:
    """`#533` shipped a gate no deployment could pass.

    The default is an empty list, and rclpy infers a parameter's type from its
    default — `Parameter(value=[])` is `BYTE_ARRAY`. Six floats then fail the
    type check that runs **after** declaration, inside `__init__`, so the node
    did not start at all: not by launch file, not by `--params-file`, and 550.0
    is not a byte under any of them. Unset refused every call; set refused to
    boot.

    Nothing here caught it because nothing called `declare_parameter`. The AST
    check below runs everywhere; the rclpy one runs where rclpy exists and is
    the one that actually proves it.
    """

    @staticmethod
    def declarations() -> list[ast.Call]:
        tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
        return [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "declare_parameter"
        ]

    @staticmethod
    def _is_empty_list_default(call: ast.Call) -> bool:
        if len(call.args) < 2:
            return False
        default = call.args[1]
        if isinstance(default, ast.List):
            return not default.elts
        # `[0.0] * 0`
        return (
            isinstance(default, ast.BinOp)
            and isinstance(default.op, ast.Mult)
            and isinstance(default.right, ast.Constant)
            and default.right.value == 0
        )

    def test_every_empty_list_default_carries_dynamic_typing(self):
        """The class, not just this one parameter.

        Any empty-list default has the same problem, and the next one will be
        written by someone who does not know that.
        """

        offenders = []
        for call in self.declarations():
            if not self._is_empty_list_default(call):
                continue
            names = {child.id for child in ast.walk(call) if isinstance(child, ast.Name)} | {
                child.attr for child in ast.walk(call) if isinstance(child, ast.Attribute)
            }
            keywords = {kw.arg for kw in call.keywords}
            if "ParameterDescriptor" not in names and "dynamic_typing" not in keywords:
                offenders.append(ast.get_source_segment(NODE_PATH.read_text("utf-8"), call))
        assert offenders == [], (
            "an empty-list default types as BYTE_ARRAY; pass "
            f"ParameterDescriptor(dynamic_typing=True): {offenders}"
        )

    def test_the_default_is_not_six_zeros(self):
        """`[0.0] * 6` types cleanly and breaks the gate instead.

        It passes the six-number check with `min == max` on every axis — a box
        that admits nothing, arriving as though it had been configured. Read
        from the AST: the call is multi-line, and a single-line string match
        would never fire no matter what the default became.
        """

        for call in self.declarations():
            names = [
                child.value
                for child in ast.walk(call)
                if isinstance(child, ast.Constant) and isinstance(child.value, str)
            ]
            if "move_line_workspace_bounds_mm" not in names:
                continue
            default = call.args[1]
            assert self._is_empty_list_default(call), (
                "the bounds default must stay empty; "
                f"got {ast.get_source_segment(NODE_PATH.read_text('utf-8'), default)}"
            )

    def test_the_node_starts_with_six_floats(self):
        """The real proof: declare it the way the node does, override it.

        Skipped where rclpy is absent — which is CI, and which is exactly why
        the AST check above exists as well.
        """

        rclpy = pytest.importorskip("rclpy")
        rclpy_node = pytest.importorskip("rclpy.node")
        rclpy_parameter = pytest.importorskip("rclpy.parameter")
        descriptor = pytest.importorskip("rcl_interfaces.msg").ParameterDescriptor
        bounds = [200.0, 550.0, -150.0, 150.0, 50.0, 600.0]
        rclpy.init()
        try:
            node = rclpy_node.Node(
                "rokey_bounds_type_probe",
                parameter_overrides=[rclpy_parameter.Parameter("b", value=bounds)],
            )
            node.declare_parameter("b", [0.0] * 0, descriptor(dynamic_typing=True))
            assert list(node.get_parameter("b").value) == bounds
            node.destroy_node()
        finally:
            rclpy.shutdown()
