"""Nominal-model / protocol regressions; no ROS or physical hardware required."""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2" / "rokey_p2_task"))

from rokey_p2_task.motion import smooth_trajectory as st  # noqa: E402

SPEC = importlib.util.spec_from_file_location(
    "showcase_demo_under_test", ROOT / "scripts/demo/demo_showcase_6dof.py"
)
demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(demo)


@pytest.fixture(scope="module")
def scenario():
    data = demo.sample_input(18)
    model = demo.build_model(data)
    seed = tuple(math.radians(v) for v in data["seed_deg"])
    plan = st.plan_showcase(model.fk(seed), st.Pose(**data["grasp"]), st.GripperGeometry(0.022))
    return model, seed, plan, st.validate_plan(plan, model, seed)


@pytest.mark.parametrize("tilt", [0, 15, 20, 25, 35, 90, 180])
def test_tilt_cone_and_tool_z_line_are_physical_not_world_z(tilt):
    q = st.quat_mul(
        st.axis_angle((0, 1, 0), -math.radians(tilt)), st.axis_angle((1, 0, 0), math.pi)
    )
    grasp = st.Pose((0.35, 0.02, 0.3), q)
    limited, angle = st.clamp_tilt(grasp)
    assert math.degrees(angle) == pytest.approx(tilt, abs=1e-6)
    z = st.rotate(limited.orientation_xyzw, (0, 0, 1))
    assert math.degrees(math.acos(-z[2])) == pytest.approx(min(25, tilt), abs=1e-6)
    plan = st.plan_showcase(st.Pose((0.4, 0.0, 0.5), q), grasp, st.GripperGeometry(0.022))
    descend = plan.segments[1]
    origin = descend.waypoints[0].pose.position_m
    last_projection = -1
    for point in descend.waypoints:
        delta = st.sub(point.pose.position_m, origin)
        projection = st.dot(delta, z)
        assert math.hypot(*st.cross(delta, z)) < 1e-12
        assert projection >= last_projection - 1e-12
        orientation_distance = math.hypot(
            *st.rotation_error(point.pose.orientation_xyzw, limited.orientation_xyzw)
        )
        assert min(orientation_distance, abs(orientation_distance - math.pi)) < 1e-7
        last_projection = projection
    assert last_projection == pytest.approx(0.080)
    assert descend.waypoints[-1].pose.position_m == pytest.approx(grasp.position_m)
    assert plan.hardware_authorized is False


@pytest.mark.parametrize("q", [(0, 0, 0, 0), (math.nan, 0, 0, 1), (0, 0, 0, math.inf)])
def test_invalid_quaternion_refuses(q):
    with pytest.raises(st.PlanError):
        st.Pose((0, 0, 0), q)


def test_wrong_frame_and_units_cannot_be_silently_converted(scenario):
    with pytest.raises(st.PlanError, match="base_link"):
        st.Pose((0.3, 0, 0.2), (1, 0, 0, 0), "camera_color_optical_frame")
    model, seed, plan, _ = scenario
    far = st.Pose((350, 0, 200), (1, 0, 0, 0))
    with pytest.raises(st.PlanError, match="IK"):
        model.inverse(far, seed)
    with pytest.raises(st.PlanError, match="25"):
        st.clamp_tilt(plan.segments[1].waypoints[-1].pose, math.radians(26))


@pytest.mark.parametrize("u", [0, 1])
def test_c3_stop_boundaries(u):
    s, v, a, j = st.septic(u)
    assert s == u
    assert (v, a, j) == (0, 0, 0)


def test_septic_derivatives_and_peak_duration_bounds():
    # Numerical differentiation independently checks each reported derivative.
    eps = 1e-5
    for u in (0.1, 0.3, 0.5, 0.7, 0.9):
        left, right = st.septic(u - eps), st.septic(u + eps)
        for order in range(3):
            assert (right[order] - left[order]) / (2 * eps) == pytest.approx(
                st.septic(u)[order + 1], abs=2e-6
            )
    limits = st.MotionLimits()
    duration = limits.duration(0.08, math.radians(20))
    for i in range(1001):
        _, v, a, j = st.septic(i / 1000)
        for length, caps in (
            (0.08, (limits.velocity_m_s, limits.acceleration_m_s2, limits.jerk_m_s3)),
            (
                math.radians(20),
                (
                    limits.angular_velocity_rad_s,
                    limits.angular_acceleration_rad_s2,
                    limits.angular_jerk_rad_s3,
                ),
            ),
        ):
            for order, derivative in enumerate((v, a, j), 1):
                assert abs(length * derivative / duration**order) <= caps[order - 1] + 1e-12


@pytest.mark.parametrize(
    "limits", [{"velocity_m_s": 0}, {"jerk_m_s3": -1}, {"angular_velocity_rad_s": math.nan}]
)
def test_invalid_motion_bounds_refuse(limits):
    with pytest.raises(st.PlanError):
        st.MotionLimits(**limits)


def test_quaternion_sign_and_exact_half_turn_choose_same_slerp():
    for q in ((1, 0, 0, 0), st.axis_angle((0.2, 1, 0.5), 2.3)):
        for u in (0, 0.25, 0.5, 1):
            a = st.slerp((0, 0, 0, 1), q, u)
            b = st.slerp((0, 0, 0, 1), st.scale(q, -1), u)
            assert math.hypot(*st.rotation_error(a, b)) < 1e-12


def test_yaw_twin_preserves_tilt_and_avoids_unnecessary_half_turn(scenario):
    model, seed, plan, _ = scenario
    assert plan.yaw_twin_selected
    chosen = plan.segments[1].waypoints[-1].pose.orientation_xyzw
    requested = st.Pose(**demo.sample_input(18)["grasp"]).orientation_xyzw
    assert st.rotate(chosen, (0, 0, 1)) == pytest.approx(st.rotate(requested, (0, 0, 1)))
    assert (
        math.degrees(math.hypot(*st.rotation_error(chosen, model.fk(seed).orientation_xyzw))) < 19
    )


@pytest.mark.parametrize("beta", [0, 0.001, 1, 20, 160, 179, 179.999, 180])
def test_posx_is_exact_near_euler_degeneracy(beta):
    pose = st.from_posx((300, 0, 200, 170, beta, 110))
    converted = st.posx(pose, (170, beta, 110))
    back = st.from_posx(converted)
    assert converted[:3] == pytest.approx((300, 0, 200))
    assert math.hypot(*st.rotation_error(pose.orientation_xyzw, back.orientation_xyzw)) < 1e-10
    assert converted[3:] == pytest.approx((170, beta, 110), abs=1e-7)


def test_gripper_margin_is_per_side_and_opening_overflow_is_not_clamped():
    assert st.GripperGeometry(0.022, 0.001, 0.002).preclose_width_m == pytest.approx(0.028)
    with pytest.raises(st.PlanError, match="exceeds"):
        st.GripperGeometry(0.108, 0.001, 0.001, 0.110)
    with pytest.raises(st.PlanError):
        st.GripperGeometry(-0.022)


def test_fk_home_and_active_tcp_transform_are_not_double_applied(scenario):
    model, seed, _, _ = scenario
    flange = model.fk(seed)
    assert flange.position_m == pytest.approx((0.3679753523, 0.0061841032, 0.4244250448), abs=1e-10)
    offset = st.ToolTransform((0.01, 0.002, 0.2), st.axis_angle((0, 0, 1), 0.3))
    tool = st.M0609(offset).fk(seed)
    assert tool.position_m == pytest.approx(
        st.add(flange.position_m, st.rotate(flange.orientation_xyzw, offset.position_m))
    )
    assert (
        math.hypot(
            *st.rotation_error(
                tool.orientation_xyzw, st.quat_mul(flange.orientation_xyzw, offset.orientation_xyzw)
            )
        )
        < 1e-12
    )


@pytest.mark.parametrize("offset", [(0, 0, 0), (0.01, -0.02, 0.2)])
def test_analytic_full_jacobian_against_central_fk_difference(offset):
    model = st.M0609(st.ToolTransform(offset, st.axis_angle((1, 0, 0), 0.3)))
    joints = tuple(math.radians(v) for v in (20, 10, 80, 30, 60, -20))
    jacobian = model.jacobian(joints)
    eps = 1e-6
    for col in range(6):
        positive = list(joints)
        negative = list(joints)
        positive[col] += eps
        negative[col] -= eps
        a, b = model.fk(positive), model.fk(negative)
        differential = (
            *st.sub(a.position_m, b.position_m),
            *st.rotation_error(a.orientation_xyzw, b.orientation_xyzw),
        )
        assert tuple(row[col] for row in jacobian) == pytest.approx(
            st.scale(differential, 1 / (2 * eps)), abs=1e-8
        )


@pytest.mark.parametrize("j5", [-170, -20, 0, 20, 90, 180])
def test_wrist_determinant_uses_actual_urdf_axes(scenario, j5):
    model, seed, _, _ = scenario
    joints = (*seed[:3], 0.7, math.radians(j5), 0.5)
    determinant, _ = st.jacobian_metrics(model, joints)
    assert determinant == pytest.approx(-math.sin(math.radians(j5)), abs=1e-7)


def test_full_jacobian_catches_elbow_singularity_with_safe_j5(scenario):
    model, _, _, _ = scenario
    joints = (0, 0, 0, 0, math.pi / 2, 0)
    determinant, sigma = st.jacobian_metrics(model, joints)
    assert abs(determinant) > 0.99
    assert sigma < 0.02
    assert st.wrist_clearance_rad(joints[4]) > math.radians(15)


@pytest.mark.parametrize("lo,hi", [(-3, 3), (177, 183), (357, 363)])
def test_safe_wrist_endpoints_cannot_cross_k_pi(lo, hi):
    a = (0, 0, 1, 0, math.radians(lo), 0)
    b = (0, 0, 1, 0, math.radians(hi), 0)
    with pytest.raises(st.PlanError, match="crossing"):
        st.check_joint_segment(a, b)


def test_branch_jump_refused_without_wrapping_away_physical_travel(scenario):
    _, seed, _, _ = scenario
    changed = (*seed[:3], 2 * math.pi, *seed[4:])
    with pytest.raises(st.PlanError, match="branch jump"):
        st.check_joint_segment(seed, changed)


@pytest.mark.parametrize("axis,value", [(2, 151), (3, 360), (4, -360), (5, 360)])
def test_m0609_joint_limits_include_wrist_and_j3(scenario, axis, value):
    model, seed, _, _ = scenario
    q = list(seed)
    q[axis] = math.radians(value)
    with pytest.raises(st.PlanError, match=f"J{axis + 1}"):
        model.check_limits(q)


def test_supplied_controller_limits_only_narrow_the_nominal_limits(scenario):
    model, seed, _, _ = scenario
    custom = list(st.URDF_LIMITS_RAD)
    custom[3] = (-0.1, 0.1)
    limited = st.M0609(model.flange_to_tcp, tuple(custom))
    q = list(seed)
    q[3] = 0.09
    with pytest.raises(st.PlanError, match="J4"):
        limited.check_limits(q)
    broad = st.M0609(model.flange_to_tcp, ((-100, 100),) * 6)
    assert broad.joint_limits_rad == st.URDF_LIMITS_RAD


def test_no_calibrated_ik_can_be_inferred_from_xyz_alone(scenario):
    model, seed, plan, _ = scenario
    with pytest.raises(st.PlanError, match="FK position residual"):
        st.validate_plan(plan, model, seed, inverse=lambda pose, previous: seed)
    with pytest.raises(st.PlanError, match="did not converge"):
        model.inverse(st.Pose((5, 5, 5), (0, 0, 0, 1)), seed)


def test_all_motion_phases_are_checked_before_first_send(scenario):
    _, _, plan, validated = scenario
    assert len(validated.joint_segments) == 4
    assert validated.samples_checked == sum(len(s.waypoints) for s in plan.segments)
    assert validated.min_sigma_lower_bound > 0.02
    assert validated.max_sampled_joint_acceleration_rad_s2 < 0.5
    assert validated.max_sampled_joint_jerk_rad_s3 < 2
    assert "UNVERIFIED" in validated.coverage


def test_zero_time_and_too_fast_reference_refuse(scenario):
    model, seed, plan, _ = scenario
    s = plan.segments[0]
    for factor, message in ((0, "timestamps"), (0.05, "joint velocity")):
        altered = replace(
            s, waypoints=tuple(replace(p, time_s=p.time_s * factor) for p in s.waypoints)
        )
        with pytest.raises(st.PlanError, match=message):
            st.validate_plan(replace(plan, segments=(altered, *plan.segments[1:])), model, seed)


def test_vendor_fk_mismatch_rejects_a_wrong_tcp_model(scenario):
    model, seed, plan, _ = scenario

    def wrong(q):
        p = model.fk(q)
        return replace(p, position_m=st.add(p.position_m, (0, 0, 0.01)))

    with pytest.raises(st.PlanError, match="residual"):
        st.validate_plan(plan, model, seed, forward=wrong)


def test_under_25_degrees_can_still_hit_the_support(scenario):
    _, _, plan, _ = scenario
    assert plan.requested_tilt_rad < math.radians(25)
    vertices = [(0.03, 0, 0.04), (-0.03, 0, 0.04)]
    with pytest.raises(st.PlanError, match="clearance plane"):
        st.check_clearance(plan, vertices, [((0, 0, 1), 0.28)], margin_m=0.001)
    assert st.check_clearance(plan, vertices, [((0, 0, 1), 0)], margin_m=0.001) > 0.2


def test_no_envelope_means_no_claim_of_pad_clearance(scenario):
    _, _, plan, _ = scenario
    with pytest.raises(st.PlanError):
        st.check_clearance(plan, [], [((0, 0, 1), 0)], margin_m=0.001)


class FakeSequence(demo.Simulation):
    def __init__(self, validated, *, width=None, verify=True, fail_motion=None):
        super().__init__([], validated)
        self.width, self.verified, self.fail_motion = width, verify, fail_motion
        self.calls = []

    def move(self, segment, index):
        self.calls.append(segment.name)
        if self.fail_motion == segment.name:
            raise st.PlanError("lost motion response")

    def preclose(self, width_m):
        self.calls.append("PRE_CLOSE")
        return width_m if self.width is None else self.width

    def grip(self, width_m):
        self.calls.append("FINAL_GRIP")

    def verify(self):
        self.calls.append("VERIFY")
        return self.verified

    def abort(self):
        self.calls.append("ABORT")


def test_showcase_order_keeps_feedback_barriers(scenario):
    backend = FakeSequence(scenario[3])
    demo.run_showcase(scenario[3], backend)
    assert backend.calls == [
        "APPROACH",
        "PRE_CLOSE",
        "DESCEND",
        "FINAL_GRIP",
        "VERIFY",
        "LIFT",
        "SHOWCASE",
    ]


@pytest.mark.parametrize("width", [math.nan, 0.0259, 0.11])
def test_failed_preclose_never_descends(scenario, width):
    backend = FakeSequence(scenario[3], width=width)
    with pytest.raises(st.PlanError, match="PRE_CLOSE"):
        demo.run_showcase(scenario[3], backend)
    assert backend.calls == ["APPROACH", "PRE_CLOSE", "ABORT"]


def test_failed_verification_never_lifts_or_rotates(scenario):
    backend = FakeSequence(scenario[3], verify=False)
    with pytest.raises(st.PlanError, match="not verified"):
        demo.run_showcase(scenario[3], backend)
    assert backend.calls[-2:] == ["VERIFY", "ABORT"]
    assert "LIFT" not in backend.calls


def test_motion_failure_is_not_retried_or_followed_by_grip(scenario):
    backend = FakeSequence(scenario[3], fail_motion="DESCEND")
    with pytest.raises(st.PlanError):
        demo.run_showcase(scenario[3], backend)
    assert backend.calls == ["APPROACH", "PRE_CLOSE", "DESCEND", "ABORT"]


def test_vendor_payload_has_real_fields_and_does_not_override_caps(scenario):
    _, _, plan, _ = scenario
    extended = st.plan_showcase(
        plan.segments[0].waypoints[0].pose,
        plan.segments[1].waypoints[-1].pose,
        plan.gripper,
        lift_m=0.120,
    )
    segment = extended.segments[2]
    assert len(segment.waypoints) > 100
    payload = demo.spline_request_data(segment, (0, 180, 0), st.MotionLimits())
    assert payload.keys() == {
        "pos",
        "pos_cnt",
        "vel",
        "acc",
        "time",
        "ref",
        "mode",
        "opt",
        "sync_type",
    }
    assert payload["pos_cnt"] == len(payload["pos"]) == 100
    assert payload["time"] == 0
    assert payload["vel"] == pytest.approx([25.0, 12.0])
    last = st.from_posx(payload["pos"][-1])
    assert last.position_m == pytest.approx(segment.waypoints[-1].pose.position_m)


@pytest.mark.parametrize("system", [0, -1, None, 2])
def test_dsr_real_or_unknown_system_cannot_authorize_a_motion(system):
    backend = object.__new__(demo.DsrVirtual)
    calls = []

    def call(path, name):
        calls.append(path)
        return SimpleNamespace(robot_system=system)

    backend.call = call
    with pytest.raises(st.PlanError, match="REAL/unknown"):
        backend.require_virtual()
    assert calls == ["system/get_robot_system"]


def test_virtual_startup_does_not_auto_home_or_reset():
    backend = object.__new__(demo.DsrVirtual)
    calls = []

    def call(path, name):
        calls.append(path)
        return SimpleNamespace(robot_system=1, robot_state=6)

    backend.call = call
    with pytest.raises(st.PlanError, match="STANDBY"):
        backend.startup()
    assert calls == ["system/get_robot_system", "system/get_robot_state"]


@pytest.mark.parametrize("tilt", [15, 20, 35])
def test_cli_stdlib_simulation_preserves_evidence_limits(tmp_path, tilt):
    output = tmp_path / "simulation.json"
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/demo/demo_showcase_6dof.py"),
            "--mode",
            "simulate",
            "--tilt-deg",
            str(tilt),
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(output.read_text())
    assert report["status"] == "VIRTUAL_SEQUENCE_COMPLETE"
    assert report["physical_grasp_verified"] is False
    assert report["hardware_authorized"] is False
    assert report["validation"]["plan"]["tilt_clamped"] == (tilt > 25)
    assert report["validation"]["samples_checked"] > 200
    assert output.stat().st_mode & 0o777 == 0o600
    before = output.read_bytes()
    repeated = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/demo/demo_showcase_6dof.py"),
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert repeated.returncode == 2
    assert output.read_bytes() == before


def test_no_hardware_cli_mode():
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/demo/demo_showcase_6dof.py"), "--mode", "real"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 2
    assert "invalid choice" in result.stderr


def virtual_fixture(scenario, monkeypatch, *, lost_reply=False, robot_system=1):
    # Exercise the actual runner's request orchestration without importing ROS.
    monkeypatch.setitem(sys.modules, "std_msgs", SimpleNamespace())
    monkeypatch.setitem(
        sys.modules, "std_msgs.msg", SimpleNamespace(Float64MultiArray=SimpleNamespace)
    )
    backend = object.__new__(demo.DsrVirtual)
    backend.model, seed, plan, backend.validated = scenario
    backend.events, backend.pending_motion = [], False
    backend.limits, backend.tcp_name, backend.solution_space = st.MotionLimits(), "virtual_tcp", 0
    backend.euler = st.posx(backend.model.fk(seed), (0, 180, 0))[3:]
    calls = []

    def call(path, service, **fields):
        calls.append((path, fields))
        if path == "motion/move_spline_task" and lost_reply:
            raise st.PlanError("lost acceptance response")
        return SimpleNamespace(
            robot_system=robot_system, robot_state=1, status=0, info="virtual_tcp"
        )

    backend.call = call
    backend.read_joints = lambda: seed
    backend.read_pose = lambda: (backend.model.fk(seed), backend.euler, 0)
    return backend, calls, seed, plan


def test_actual_move_path_checks_real_mode_before_any_send(scenario, monkeypatch):
    backend, calls, _, plan = virtual_fixture(scenario, monkeypatch, robot_system=0)
    with pytest.raises(st.PlanError, match="REAL/unknown"):
        backend.move(plan.segments[0], 0)
    assert [p for p, _ in calls] == ["system/get_robot_system"]
    assert backend.pending_motion is False


def test_lost_virtual_acceptance_requests_stop_once_and_never_retries(scenario, monkeypatch):
    backend, calls, _, _ = virtual_fixture(scenario, monkeypatch, lost_reply=True)
    with pytest.raises(st.PlanError, match="lost acceptance"):
        demo.run_showcase(scenario[3], backend)
    paths = [p for p, _ in calls]
    assert paths.count("motion/move_spline_task") == 1
    assert paths.count("motion/move_stop") == 1
    assert "PRE_CLOSE" not in [e["event"] for e in backend.events]
    assert backend.events[-1]["stopped_verified"] is False


def test_standby_and_accepted_are_not_arrival_evidence(scenario, monkeypatch):
    backend, _, seed, plan = virtual_fixture(scenario, monkeypatch)
    clock = [1.0]
    monkeypatch.setattr(demo.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        demo.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds)
    )
    # Driver forever says STANDBY/IDLE and repeats the initial pose. No motion.
    with pytest.raises(st.PlanError, match="arrival/stability"):
        backend.wait_arrival(plan.segments[0], seed)
    assert clock[0] > 15
    assert all(e["motion"] == 0 for e in backend.events)


def test_stationary_segment_does_not_send_or_wait_for_nonexistent_motion(scenario, monkeypatch):
    backend, calls, seed, _ = virtual_fixture(scenario, monkeypatch)
    start = backend.model.fk(seed)
    segment = st.interpolate("APPROACH", start, start, st.MotionLimits())
    backend.move(segment, 0)
    assert "motion/move_spline_task" not in [p for p, _ in calls]
    assert backend.events[-1]["no_motion_needed"] is True


def test_stop_failure_is_recorded_without_a_success_claim(scenario, monkeypatch):
    backend, _, _, _ = virtual_fixture(scenario, monkeypatch)
    backend.pending_motion = True
    backend.require_virtual = lambda: None

    def fail(*args, **kwargs):
        raise st.PlanError("stop response missing")

    backend.call = fail
    backend.abort()
    assert backend.events[-1]["event"] == "VIRTUAL_STOP_FAILED"
    assert backend.events[-1]["stopped_verified"] is False


def test_lift_matches_main_678_base_z_50mm_and_preserves_tilt(scenario):
    lift = scenario[2].segments[2]
    first, last = lift.waypoints[0].pose, lift.waypoints[-1].pose
    assert st.sub(last.position_m, first.position_m) == pytest.approx((0, 0, 0.050))
    for point in lift.waypoints:
        assert point.pose.position_m[:2] == pytest.approx(first.position_m[:2])
        assert (
            math.hypot(*st.rotation_error(point.pose.orientation_xyzw, first.orientation_xyzw))
            < 1e-12
        )
