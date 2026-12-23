#!/usr/bin/env python3
"""6-DoF reference playback: stdlib simulation, RViz, or verified DSR VIRTUAL.

There is intentionally no hardware mode. RViz and the DSR emulator have no
physical gripper/contact model: all gripper events say SIMULATED, and the final
report never claims a physical grasp. No servo-on, home, reset or retry command.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ros2" / "rokey_p2_task"))

from rokey_p2_task.motion.smooth_trajectory import (  # noqa: E402
    M0609,
    MODEL_REF,
    GripperGeometry,
    MotionLimits,
    PlanError,
    Pose,
    ToolTransform,
    axis_angle,
    check_clearance,
    check_joint_segment,
    finite,
    from_posx,
    jacobian_metrics,
    plan_showcase,
    posx,
    quat_mul,
    rotation_error,
    sub,
    validate_plan,
    wrist_clearance_rad,
)


def sample_input(tilt_deg: float) -> dict:
    """Synthetic geometry, explicitly not a saved master-PC calibration."""
    if not math.isfinite(tilt_deg) or not 0 <= tilt_deg <= 45:
        raise PlanError("synthetic tilt must be 0..45 degrees")
    return {
        "schema": "showcase6dof.input.v1",
        "synthetic": True,
        "flange_to_tcp": {"position_m": [0, 0, 0], "orientation_xyzw": [0, 0, 0, 1]},
        "seed_deg": [0, 0, 90, 0, 90, 0],
        "grasp": {
            "position_m": [0.393, 0.0062, 0.2944],
            "orientation_xyzw": quat_mul(
                axis_angle((0, 1, 0), -math.radians(tilt_deg)), axis_angle((1, 0, 0), math.pi)
            ),
            "frame_id": "base_link",
        },
        "object_width_m": 0.022,
    }


def load_input(path: Path | None, tilt: float) -> dict:
    if path is None:
        return sample_input(tilt)
    if path.stat().st_size > 100000:
        raise PlanError("input exceeds 100 KB")
    data = json.loads(path.read_text(encoding="utf-8"))
    # Python's decoder accepts NaN/Infinity extensions; this input contract does not.
    try:
        json.dumps(data, allow_nan=False)
    except ValueError as exc:
        raise PlanError("input contains a non-finite JSON number") from exc
    if not isinstance(data, dict) or data.get("schema") != "showcase6dof.input.v1":
        raise PlanError("invalid input schema")
    required = {"flange_to_tcp", "seed_deg", "grasp", "object_width_m"}
    if not required <= data.keys():
        raise PlanError("input must state pose, seed, object width and active-TCP transform")
    if not isinstance(data["grasp"], dict) or data["grasp"].get("frame_id") != "base_link":
        raise PlanError("input grasp must explicitly state frame_id=base_link")
    return data


def build_model(data: dict) -> M0609:
    tool = data["flange_to_tcp"]
    options = {}
    if "joint_limits_deg" in data:
        options["joint_limits_rad"] = tuple(
            tuple(math.radians(v) for v in finite(pair, 2)) for pair in data["joint_limits_deg"]
        )
    return M0609(ToolTransform(tool["position_m"], tool["orientation_xyzw"]), **options)


def event(events: list, name: str, **values) -> None:
    record = {"event": name, "monotonic_ns": time.monotonic_ns(), **values}
    events.append(record)
    print(json.dumps(record, ensure_ascii=False, allow_nan=False), flush=True)


class Simulation:
    """Model playback; no ROS import, wall-clock wait or network by default."""

    def __init__(self, events: list, validated):
        self.events, self.validated = events, validated
        self.virtual_width_m = None

    def move(self, segment, index: int) -> None:
        # FK/IK were checked for every reference sample before phase playback.
        # These events remain MODEL_ONLY, never observed robot telemetry.
        event(self.events, segment.name, samples=len(segment.waypoints), source="MODEL_ONLY")

    def preclose(self, width_m: float) -> float:
        self.virtual_width_m = width_m
        event(self.events, "PRE_CLOSE", width_m=width_m, source="SIMULATED_GRIPPER")
        return width_m

    def grip(self, object_width_m: float) -> None:
        self.virtual_width_m = object_width_m
        event(self.events, "FINAL_GRIP", source="SIMULATED_GRIPPER", width_m=object_width_m)

    def verify(self) -> bool:
        event(
            self.events,
            "VERIFY",
            source="SIMULATED_CONTACT_ASSUMPTION",
            physical_grasp_verified=False,
        )
        return self.virtual_width_m is not None

    def abort(self) -> None:
        event(self.events, "ABORT", source="MODEL_ONLY")

    def close(self) -> None:
        pass


def run_showcase(validated, backend) -> None:
    """Mandatory measured/simulated preclose and contact barriers; no fly-through.

    Any backend exception aborts the remaining phases. In particular a rejected
    preclose or grasp verification cannot fall through into descent or lift.
    """
    approach, descend, lift, showcase = validated.plan.segments
    g = validated.plan.gripper
    try:
        backend.move(approach, 0)
        width = backend.preclose(g.preclose_width_m)
        if not math.isfinite(width) or abs(width - g.preclose_width_m) > 0.0005:
            raise PlanError("PRE_CLOSE completion / width unconfirmed")
        # Account for the full negative feedback tolerance, not just nominal w.
        if width + 1e-12 < g.preclose_width_m:
            raise PlanError("PRE_CLOSE has insufficient actual side clearance")
        backend.move(descend, 1)
        backend.grip(g.object_width_m)
        if backend.verify() is not True:
            raise PlanError("grasp not verified; LIFT and SHOWCASE refused")
        backend.move(lift, 2)
        backend.move(showcase, 3)
    except BaseException:
        backend.abort()
        raise


class RvizSimulation(Simulation):
    """Publishes model joint samples/path to an isolated ROS domain, no services."""

    def __init__(self, events, validated):
        super().__init__(events, validated)
        import rclpy
        from nav_msgs.msg import Path as RosPath
        from sensor_msgs.msg import JointState

        self.rclpy, self.joint_type = rclpy, JointState
        rclpy.init(args=[])
        self.node = rclpy.create_node("showcase6dof_model_preview")
        self.joints = self.node.create_publisher(JointState, "/showcase/joint_states", 10)
        self.path = self.node.create_publisher(RosPath, "/showcase/path", 10)
        from geometry_msgs.msg import PoseStamped

        self.path_msg = RosPath()
        self.path_msg.header.frame_id = "base_link"
        for segment in validated.plan.segments:
            for point in segment.waypoints:
                p = PoseStamped()
                p.header.frame_id = "base_link"
                p.pose.position.x, p.pose.position.y, p.pose.position.z = point.pose.position_m
                q = point.pose.orientation_xyzw
                (
                    p.pose.orientation.x,
                    p.pose.orientation.y,
                    p.pose.orientation.z,
                    p.pose.orientation.w,
                ) = q
                self.path_msg.poses.append(p)

    def move(self, segment, index):
        super().move(segment, index)
        began = time.monotonic()
        for point, joints in zip(
            segment.waypoints, self.validated.joint_segments[index], strict=True
        ):
            delay = point.time_s - (time.monotonic() - began)
            if delay > 0:
                time.sleep(delay)
            msg = self.joint_type()
            msg.header.stamp = self.node.get_clock().now().to_msg()
            msg.name = [f"joint_{i}" for i in range(1, 7)]
            msg.position = list(joints)
            self.joints.publish(msg)
            self.path_msg.header.stamp = msg.header.stamp
            self.path.publish(self.path_msg)
            self.rclpy.spin_once(self.node, timeout_sec=0)

    def close(self):
        self.node.destroy_node()
        self.rclpy.shutdown()


def spline_request_data(segment, previous_zyz_deg, limits: MotionLimits) -> dict:
    """Actual MoveSplineTask fields only. time=0 preserves vendor vel/acc caps.

    The vendor does not accept reference timestamps or jerk. Sending a total
    duration would IGNORE vel/acc, so it is deliberately zero. This transport
    must not claim to execute the exact septic reference timing or straight
    interpolant. All reference samples were checked before this export.
    """
    points = segment.waypoints[1:]
    # MAX_SPLINE_POINT=100. Preserve both ends of the reference list; this is a
    # virtual transport sample, not a continuous collision certificate.
    if len(points) > 100:
        points = tuple(points[round(i * (len(points) - 1) / 99)] for i in range(100))
    positions = []
    for point in points:
        converted = posx(point.pose, previous_zyz_deg)
        positions.append(list(converted))
        previous_zyz_deg = converted[3:]
    return {
        "pos": positions,
        "pos_cnt": len(positions),
        "vel": [1000 * limits.velocity_m_s, math.degrees(limits.angular_velocity_rad_s)],
        "acc": [1000 * limits.acceleration_m_s2, math.degrees(limits.angular_acceleration_rad_s2)],
        "time": 0.0,
        "ref": 0,
        "mode": 0,
        "opt": 0,
        "sync_type": 1,
    }


class DsrVirtual(Simulation):
    """Direct vendor services are allowed only while GetRobotSystem returns 1.

    This is an isolated emulator experiment. It does not wrap the production
    worker, alter its option-A gates, or operate a real RG2 attached to a PC.
    """

    def __init__(self, events: list, model: M0609, prefix: str, limits: MotionLimits):
        import rclpy
        from dsr_msgs2 import srv

        super().__init__(events, None)
        if not re.fullmatch(r"/[A-Za-z0-9_/]+", prefix) or "//" in prefix:
            raise PlanError("invalid service prefix")
        self.rclpy, self.srv = rclpy, srv
        self.model, self.prefix, self.limits = model, prefix.rstrip("/"), limits
        self.clients, self.fk_cache = {}, {}
        self.pending_motion = False
        rclpy.init(args=[])
        self.node = rclpy.create_node("showcase6dof_dsr_virtual")

    def call(self, path, type_name, **fields):
        service_type = getattr(self.srv, type_name)
        client = self.clients.get(path)
        if client is None:
            client = self.node.create_client(service_type, self.prefix + "/" + path)
            self.clients[path] = client
        if not client.wait_for_service(timeout_sec=2.0):
            raise PlanError(f"service unavailable: {path}")
        request = service_type.Request()
        for key, value in fields.items():
            setattr(request, key, value)
        future = client.call_async(request)
        self.rclpy.spin_until_future_complete(self.node, future, timeout_sec=2.0)
        if not future.done():
            future.cancel()
            raise PlanError(f"service timeout (not retried): {path}")
        response = future.result()
        if response is None or response.success is not True:
            raise PlanError(f"service rejected: {path}")
        return response

    def require_virtual(self):
        result = self.call("system/get_robot_system", "GetRobotSystem")
        if result.robot_system != 1:
            raise PlanError("REAL/unknown robot system: no motion permitted")

    def read_joints(self):
        response = self.call("aux_control/get_current_posj", "GetCurrentPosj")
        return self.model.check_limits(tuple(math.radians(v) for v in finite(response.pos, 6)))

    def read_pose(self):
        result = self.call("aux_control/get_current_posx", "GetCurrentPosx", ref=0)
        if len(result.task_pos_info) != 1:
            raise PlanError("ambiguous current task pose")
        values = finite(result.task_pos_info[0].data, 7)
        if values[6] != int(values[6]) or not 0 <= values[6] <= 7:
            raise PlanError("invalid IK solution space")
        return from_posx(values[:6]), values[3:6], int(values[6])

    def startup(self):
        self.require_virtual()
        state = self.call("system/get_robot_state", "GetRobotState").robot_state
        if state != 1 or self.call("motion/check_motion", "CheckMotion").status != 0:
            raise PlanError("virtual controller must already be STANDBY and idle; no reset/home")
        joints = self.read_joints()
        pose, self.euler, self.solution_space = self.read_pose()
        self.tcp_name = self.call("tcp/get_current_tcp", "GetCurrentTcp").info
        event(
            self.events,
            "DSR_VIRTUAL_PREFLIGHT",
            robot_system=1,
            tcp_name=self.tcp_name,
            solution_space=self.solution_space,
        )
        return joints, pose

    def inverse(self, target, seed):
        converted = posx(target, self.euler)
        response = self.call(
            "motion/ikin", "Ikin", pos=list(converted), sol_space=self.solution_space, ref=0
        )
        raw = tuple(math.radians(v) for v in finite(response.conv_posj, 6))
        # Numeric wrapping is permitted only to the nearest equivalent angle;
        # joint-limit and branch-continuity gates still check the actual values.
        return tuple(s + math.remainder(q - s, 2 * math.pi) for s, q in zip(seed, raw, strict=True))

    def forward(self, joints):
        if joints not in self.fk_cache:
            response = self.call(
                "motion/fkin", "Fkin", pos=[math.degrees(v) for v in joints], ref=0
            )
            self.fk_cache[joints] = from_posx(response.conv_posx)
        return self.fk_cache[joints]

    def move(self, segment, index):
        from std_msgs.msg import Float64MultiArray

        self.require_virtual()
        if self.call("tcp/get_current_tcp", "GetCurrentTcp").info != self.tcp_name:
            raise PlanError("active TCP changed after preflight")
        initial = self.read_joints()
        expected = self.validated.joint_segments[index][0]
        if max(abs(v) for v in sub(initial, expected)) > math.radians(0.2):
            raise PlanError("virtual joint pose changed since the checked plan")
        if self.call("motion/check_motion", "CheckMotion").status != 0:
            raise PlanError("another virtual motion is active")
        state = self.call("system/get_robot_state", "GetRobotState").robot_state
        if state != 1:
            raise PlanError("virtual robot is not STANDBY")
        _, euler, solution = self.read_pose()
        if solution != self.solution_space:
            raise PlanError("IK solution branch changed")
        first, last = segment.waypoints[0].pose, segment.waypoints[-1].pose
        if (
            math.hypot(*sub(last.position_m, first.position_m)) < 1e-10
            and math.hypot(*rotation_error(last.orientation_xyzw, first.orientation_xyzw)) < 1e-10
        ):
            event(self.events, segment.name, source="DSR_VIRTUAL", no_motion_needed=True)
            return
        payload = spline_request_data(segment, euler, self.limits)
        payload["pos"] = [Float64MultiArray(data=v) for v in payload["pos"]]
        self.pending_motion = True  # a lost acceptance must still attempt stop
        self.call("motion/move_spline_task", "MoveSplineTask", **payload)
        event(self.events, segment.name, source="DSR_VIRTUAL", timing="VENDOR_SPLINE_UNVERIFIED")
        self.wait_arrival(segment, initial)
        self.pending_motion = False

    def wait_arrival(self, segment, initial):
        deadline = time.monotonic() + max(15, segment.duration_s * 4)
        target = segment.waypoints[-1].pose
        last, settled_since, seen_motion = initial, None, False
        while time.monotonic() < deadline:
            self.require_virtual()
            state = self.call("system/get_robot_state", "GetRobotState").robot_state
            if state not in (1, 2):
                raise PlanError(f"virtual controller fault state={state}")
            status = self.call("motion/check_motion", "CheckMotion").status
            if status not in (0, 1, 2):
                raise PlanError("unknown virtual motion status")
            joints = self.read_joints()
            check_joint_segment(last, joints)
            det, sigma = jacobian_metrics(self.model, joints)
            if (
                wrist_clearance_rad(joints[4]) <= math.radians(15)
                or abs(det) <= math.sin(math.radians(15))
                or sigma <= 0.02
            ):
                raise PlanError("observed virtual singularity margin violated")
            observed, _, branch = self.read_pose()
            if branch != self.solution_space:
                raise PlanError("observed virtual IK branch changed")
            seen_motion |= status in (1, 2) or max(
                abs(v) for v in sub(joints, initial)
            ) > math.radians(0.02)
            reached = math.hypot(
                *sub(observed.position_m, target.position_m)
            ) <= 0.0005 and math.hypot(
                *rotation_error(observed.orientation_xyzw, target.orientation_xyzw)
            ) <= math.radians(0.1)
            stable = max(abs(v) for v in sub(joints, last)) <= math.radians(0.02)
            event(
                self.events,
                "VIRTUAL_SAMPLE",
                segment=segment.name,
                joints_rad=joints,
                posx=posx(observed, self.euler),
                state=state,
                motion=status,
            )
            if seen_motion and reached and stable and status == 0:
                settled_since = settled_since or time.monotonic()
                if time.monotonic() - settled_since >= 0.5:
                    return
            else:
                settled_since = None
            last = joints
            time.sleep(0.05)
        raise PlanError("virtual target arrival/stability unconfirmed")

    def abort(self):
        if not self.pending_motion:
            return
        try:
            self.require_virtual()
            # Existing numeric QSTOP=1; no automatic reset or servo command.
            self.call("motion/move_stop", "MoveStop", stop_mode=1)
            event(self.events, "VIRTUAL_STOP_REQUESTED", stop_mode=1, stopped_verified=False)
        except Exception as exc:
            event(self.events, "VIRTUAL_STOP_FAILED", error=str(exc), stopped_verified=False)
        self.pending_motion = False

    def close(self):
        self.node.destroy_node()
        self.rclpy.shutdown()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("simulate", "rviz", "dsr-virtual"), default="simulate")
    parser.add_argument("--pose-json", type=Path)
    parser.add_argument("--tilt-deg", type=float, default=18)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--write-example", type=Path, help="write synthetic input and exit")
    parser.add_argument("--service-prefix", help="exact isolated DSR service prefix, no default")
    args = parser.parse_args(argv)
    events, backend = [], None
    report = {
        "schema": "showcase6dof.report.v1",
        "mode": args.mode,
        "model_ref": MODEL_REF,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "physical_grasp_verified": False,
        "hardware_authorized": False,
        "full_collision_checked": False,
        "events": events,
        "status": "FAILED",
    }
    output = args.output or ROOT / "config" / "local" / (
        "showcase6dof-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".json"
    )
    try:
        if args.write_example:
            write_json(args.write_example, sample_input(args.tilt_deg))
            print(args.write_example)
            return 0
        if output.exists():
            raise PlanError("output already exists; evidence is never overwritten")
        data = load_input(args.pose_json, args.tilt_deg)
        report["input"] = data
        model, limits = build_model(data), MotionLimits()
        seed = tuple(math.radians(v) for v in finite(data["seed_deg"], 6))
        start = model.fk(seed)
        if args.mode == "dsr-virtual":
            if not args.pose_json or not args.service_prefix:
                raise PlanError("dsr-virtual requires explicit pose JSON and service prefix")
            backend = DsrVirtual(events, model, args.service_prefix, limits)
            observed_seed, start = backend.startup()
            if max(abs(v) for v in sub(seed, observed_seed)) > math.radians(0.2):
                raise PlanError("input seed differs from observed virtual joints; no auto-home")
            seed = observed_seed
        grasp = Pose(**data["grasp"])
        plan = plan_showcase(start, grasp, GripperGeometry(data["object_width_m"]), limits)
        scene_keys = {"envelope_vertices_tcp_m", "clearance_planes", "clearance_margin_m"}
        if scene_keys & data.keys():
            if not scene_keys <= data.keys():
                raise PlanError("incomplete clearance geometry")
            report["sampled_envelope_clearance_m"] = check_clearance(
                plan,
                data["envelope_vertices_tcp_m"],
                data["clearance_planes"],
                margin_m=data["clearance_margin_m"],
            )
        validated = validate_plan(
            plan,
            model,
            seed,
            inverse=backend.inverse if backend else None,
            forward=backend.forward if backend else None,
        )
        report.update(
            {"input": data, "validation": asdict(validated), "reference_limits": asdict(limits)}
        )
        event(
            events,
            "PREFLIGHT_PASSED",
            samples=validated.samples_checked,
            min_sigma_lower_bound=validated.min_sigma_lower_bound,
            min_abs_det_jw=validated.min_abs_wrist_determinant,
            tilt_clamped=plan.tilt_clamped,
            yaw_twin_selected=plan.yaw_twin_selected,
            coverage=validated.coverage,
        )
        if backend:
            backend.validated = validated
        elif args.mode == "rviz":
            backend = RvizSimulation(events, validated)
        else:
            backend = Simulation(events, validated)
        run_showcase(validated, backend)
        report["status"] = "VIRTUAL_SEQUENCE_COMPLETE"
        event(events, report["status"], physical_grasp_verified=False)
        return_code = 0
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = str(exc) or type(exc).__name__
        event(events, "FAILED", error=report["error"])
        return_code = 2
    finally:
        if backend:
            try:
                backend.close()
            except Exception as exc:
                report["status"] = "FAILED"
                event(events, "CLEANUP_FAILED", error=str(exc))
                return_code = 2
    try:
        write_json(output, report)
        print(f"report: {output}", flush=True)
    except OSError as exc:
        print(f"report save failed: {exc}", file=sys.stderr)
        return_code = 2
    return return_code


if __name__ == "__main__":
    raise SystemExit(main())
