"""Offline audit of ROKEY_P2_B2 @7f53c08 and @0eb0ed7; standard library.

Usage: python3 docs/audit/e2e-grasp-repro.py --repo /path/to/ROKEY_P2_B2
REPRODUCED means a defect/coverage limitation exists, not a safety PASS.
ROS-dependent methods are extracted unchanged with ast and given fake ports.
The preflight fixture is skipped on machines with /opt/ros/jazzy installed.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS


def module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


def extracted(path: Path, name: str, globals_: dict | None = None):
    tree = ast.parse(path.read_text())
    node = next(
        n
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
    )
    namespace = {"math": math, **(globals_ or {})}
    source = "from __future__ import annotations\n" + ast.unparse(node)
    exec(compile(source, str(path), "exec"), namespace)
    return namespace[name]


def quat_zyz(a: float, b: float, c: float):
    a, b, c = (math.radians(x) / 2 for x in (a, b, c))
    return (
        -math.sin(b) * math.sin(a - c),
        math.sin(b) * math.cos(a - c),
        math.cos(b) * math.sin(a + c),
        math.cos(b) * math.cos(a + c),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    args = parser.parse_args()
    root = args.repo.resolve()
    robot = root / "ros2/rokey_p2_robot/rokey_p2_robot"
    task = root / "ros2/rokey_p2_task/rokey_p2_task"
    usecase = root / "src/rokey_p2/application/pick_and_place.py"
    adapter = root / "src/rokey_p2/adapters/ros/pick_and_place.py"
    results = {}
    posx = module(robot / "posx.py", "audit_posx")
    poses = module(task / "poses.py", "audit_poses")
    wrist = module(robot / "wrist.py", "audit_wrist")
    motion = module(robot / "motion_complete.py", "audit_motion")

    desired = quat_zyz(0, 179, 0)
    sent = posx.to_posx((0.4, 0.0, 0.1), desired, (0, 180, 90))
    returned = quat_zyz(*sent[3:])
    dot = min(1.0, abs(sum(x * y for x, y in zip(desired, returned, strict=True))))
    angle = math.degrees(2 * math.acos(dot))
    r1, r2 = posx.rotation_matrix(desired), posx.rotation_matrix(returned)
    # Illustrative point 39.3 mm along local Z, not a calibrated full pad model.
    tip_mm = 39.3 * math.sqrt(sum((r1[i][2] - r2[i][2]) ** 2 for i in range(3)))
    assert angle > 1.4 and sent[:3] == [400.0, 0.0, 100.0]
    results["zyz_rotation_changed"] = {
        "sent_zyz_deg": sent[3:],
        "rotation_error_deg": angle,
        "39.3mm_local_z_point_error_mm": tip_mm,
    }

    # DESCEND offset 0 remains exactly the base-frame candidate position.
    p = (0.4, 0.1, 0.08)
    grasp = poses.stage_pose(
        "grasp", position_m=p, orientation_xyzw=desired, offset_m=0.1, grasp_z_offset_m=0.0
    )
    assert grasp[0] == p
    results["descend_zero_offset"] = "PASS: identical XYZ"

    keep = extracted(
        task / "tool_frame_approach.py", "keep_grasp_orientation", {"_UNIT_TOLERANCE": 0.05}
    )
    invalid = []
    for q in ((0.0, 0.0, 0.0, 0.0), (math.nan, 0.0, 0.0, 1.0)):
        invalid.append(isinstance(keep(q), str))
    assert all(invalid)
    results["invalid_quaternion"] = "PASS: zero and NaN refused"

    measure = extracted(usecase, "_measured_preclose_width_m")
    accepted = measure(NS(width_m=0.005))
    assert accepted == 0.005
    results["preclose_clearance_not_checked"] = {
        "candidate_width_mm": 40,
        "accepted_measured_width_mm": accepted * 1000,
    }

    # The production ROS observe method always returns None; the use case skips verification.
    observe = extracted(adapter, "observe")
    verify = extracted(usecase, "_verify_after_lift")

    class MustNotBeCalled:
        async def after_lift(self, request):
            raise AssertionError("verification unexpectedly called")

    class Gripper:
        async def observe(self):
            return await observe(self)

    asyncio.run(verify(NS(verifier=MustNotBeCalled(), gripper=Gripper()), NS()))
    results["post_lift_verification_skipped"] = "REPRODUCED: returns without verifier call"

    if "FrozenPosx" in (task / "worker.py").read_text():
        handeye = module(robot / "tcp_handeye.py", "audit_handeye")
        on_snapshot = extracted(task / "worker.py", "_on_snapshot")
        worker = NS(_live_posx=None)
        old = NS(
            has_tcp=True, tcp_mm_deg=(10, 0, 0, 0, 0, 0), link="stale", stamp=NS(sec=1, nanosec=0)
        )
        on_snapshot(worker, old)
        live = extracted(
            task / "worker.py",
            "_current_tool_orientation",
            {"tcp_orientation_xyzw": handeye.tcp_orientation_xyzw},
        )
        assert live(worker) == (0.0, 0.0, 0.0, 1.0)
        results["live_posx_age_unchecked"] = "REPRODUCED: finite stale snapshot accepted"
        frozen = handeye.FrozenPosx().for_stamp(100, 0, worker._live_posx)
        identity = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        calibration = handeye.Rigid(
            handeye.TCP_FRAME, handeye.CAMERA_FRAME, identity, (0.0, 0.0, 0.0)
        )
        p = (0.0, 0.0, 0.5)
        q = (0.0, 0.0, 0.0, 1.0)
        at_capture = handeye.camera_pose_to_base(
            p, q, tcp_posx=(0, 0, 0, 0, 0, 0), gripper_from_camera=calibration
        )[0]
        actual = handeye.camera_pose_to_base(
            p, q, tcp_posx=frozen, gripper_from_camera=calibration
        )[0]
        error = math.dist(at_capture, actual) * 1000
        assert abs(error - 10) < 1e-9
        results["freeze_does_not_pair_capture_time"] = {"synthetic_X_error_mm": error}
        remap = extracted(
            root / "ros2/rokey_p2_vision/rokey_p2_vision/detection_pose.py", "snap_select_id"
        )
        latest = NS(
            detections=[
                NS(detection_id="101.000000000:0", label="screwdriver"),
                NS(detection_id="101.000000000:1", label="hammer"),
            ]
        )
        new_id = remap("100.000000000:0", latest)
        assert new_id == latest.detections[0].detection_id
        results["snap_index_switches_object"] = {
            "clicked": "hammer at old index 0",
            "selected": latest.detections[0].label,
            "rewritten_id": new_id,
        }
    else:
        old_tf = NS(
            header=NS(stamp=NS(sec=1, nanosec=0)), transform=NS(rotation=NS(x=0, y=0, z=0, w=1))
        )
        fake_ros = NS(time=NS(Time=lambda: object()), duration=NS(Duration=lambda **_: object()))
        live = extracted(
            task / "worker.py",
            "_current_tool_orientation",
            {
                "rclpy": fake_ros,
                "BASE_FRAME": "base_link",
                "TOOL_FRAME": "link_6",
                "TF_TIMEOUT_S": 0.1,
            },
        )
        accepted_q = live(NS(_tf=NS(lookup_transform=lambda *a, **k: old_tf)))
        assert accepted_q == (0.0, 0.0, 0.0, 1.0)
        results["latest_tf_age_unchecked"] = "REPRODUCED: TF stamp 1 s accepted without age check"

    # This is a joint-space counterexample to a start-only gate, not M0609 IK output.
    q_start = (0, 0, 0, 0, math.radians(20), 0)
    q_middle = (0, 0, 0, 0, 0, 0)
    assert wrist.wrist_singularity_problem(q_start) is None
    assert wrist.wrist_singularity_problem(q_middle) is not None
    results["start_only_wrist_gate"] = {
        "start_scale": wrist.wrist_speed_scale(q_start),
        "illustrative_J5_path_deg": [20, 0, -20],
        "middle_abs_sin_J5": 0,
    }

    watcher = motion.MotionWatcher(
        motion.StopWindow(20, 0.04, math.radians(0.002)), start_budget_s=5, timeout_s=20
    )
    watcher.observe((0.0,) * 6, 0.0)
    partial = (0.01, 0, 0, 0, 0, 0)
    watcher.observe(partial, 0.01)
    for i in range(2, 22):
        watcher.observe(partial, i * 0.01)
    assert watcher.state is motion.MotionState.SETTLED
    results["w3_is_stop_not_target_arrival"] = "CONFIRMED: settles at arbitrary intermediate joints"

    results["preflight_missing_motion_parameters"] = preflight_fixture(root)
    print(json.dumps(results, ensure_ascii=False, indent=2))


def preflight_fixture(root: Path):
    if Path("/opt/ros/jazzy/setup.bash").exists():
        return "SKIPPED: fixture requires a machine without installed Jazzy setup"
    with tempfile.TemporaryDirectory(prefix="rokey-audit-") as tmp:
        base = Path(tmp)
        repo, bins = base / "repo", base / "bin"
        (repo / "scripts").mkdir(parents=True)
        bins.mkdir()
        shutil.copy(root / "scripts/ros_orphans.py", repo / "scripts/ros_orphans.py")
        for cmd in (
            ["git", "init", "-q", "-b", "main", str(repo)],
            ["git", "-C", str(repo), "add", "scripts/ros_orphans.py"],
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=Audit Fixture",
                "-c",
                "user.email=fixture@invalid.example",
                "commit",
                "-qm",
                "fixture",
            ],
        ):
            subprocess.run(cmd, check=True, capture_output=True, timeout=10)
        commands = {
            "ros2": """case "$1 $2" in
"node list") printf '%s\\n' /robot_control_node /detection_node /pick_and_place_worker ;;
"param get") case "$4" in
gripper_empty_hand_width_m) echo 'Double value is: 0.0105' ;;
gripper_grip_margin_m) echo 'Double value is: 0.0007' ;;
gripper_width_tolerance_m) echo 'Double value is: 0.0' ;;
*) exit 1 ;;
esac ;;
"topic hz") echo 'average rate: 100.0' ;;
*) exit 1 ;;
esac
""",
            "docker": """case "$*" in
*StartedAt*) echo '2099-01-01T00:00:00Z' ;;
*Status*) echo running ;;
*) exit 1 ;;
esac
""",
            "ps": """case "$*" in
*lstart*) echo 'Mon Jan 1 00:00:00 2024' ;;
*) printf '%s\\n' '101 bringup.launch.py' '102 robot_control_node' '103 pick_and_place_worker' '104 detection_node' ;;
esac
""",
            "python3": "exit 0\n",
        }
        for name, body in commands.items():
            p = bins / name
            p.write_text("#!/bin/bash\n" + body)
            p.chmod(0o755)
        env = {
            **os.environ,
            "PATH": f"{bins}:{os.environ['PATH']}",
            "ROKEY_REPO": str(repo),
            "ROKEY_WS": str(base / "no_ros_workspace"),
        }
        run = subprocess.run(
            ["bash", str(root / "scripts/preflight.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        assert "통과. 회차를 시작해도 된다." in run.stdout
        return {
            "exit_code": run.returncode,
            "motion_parameters": "absent",
            "pnp_yaml": "absent",
            "message": "REPRODUCED: all preflight gates green",
        }


if __name__ == "__main__":
    main()
