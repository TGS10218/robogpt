#!/usr/bin/env python3
"""hand-eye 장착값 합격 시험 — 툴 요 0°/180° 에서 같은 물체가 같은 자리로 보이는가.

왜 이것이 판정 기준인가
    카메라를 같은 자리에 두고 **툴만 180° 돌리면** 물체는 움직이지 않았으므로 base 좌표도
    같아야 한다. 장착 평행이동이 틀려 있으면 그 오차는 툴과 함께 돌아 **부호가 뒤집히고**,
    두 관측의 차이로 2배가 되어 나타난다. 2026-09-09 에 42.3 mm 였고, 두 값의 평균이
    접촉 실측과 1.5 mm 이내로 맞았다. URDF 보정 후 3.1 mm.

    「패드 중심 vs 비전 목표」 비교로는 이 오차를 **절대** 못 잡는다. 패드 중심은 툴 축 위이고
    (`tool0 → 손가락 = 182.8, 0, ±32.0`) 제어는 목표에 0.1 mm 로 안착하므로 그 차이는 항상 0 이다.

무엇을 하나
    작업대의 물체를 깊이 영상으로 찾아(파지 파이프라인을 거치지 않는다) 카메라가 그 위에 오도록
    두 자세로 이동하고, 각 자세에서 물체의 base 좌표를 잰다. **접촉 없음. 그리퍼 안 씀.**

  python3 scripts/handeye_check.py [--tol 5.0] [--speed 0.15]

판정
    두 자세의 중심 차이가 --tol(기본 5 mm) 이내면 통과. 넘으면 장착값을 다시 봐야 한다.

주의
    * **모서리가 뚜렷한 상자**로 재라. 길쭉한 공구는 시점에 따라 잘려 무게중심이 형상 탓에
      흔들린다(09-09: x 범위가 130.5 vs 160.9 로 30 mm 차이).
    * 고아 `robot_state_publisher` 가 남아 있으면 **옛 URDF 로 TF 가 섞여** 이 시험이 무의미해진다.
      먼저 `python3 scripts/ros_orphans.py --check`.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rokey_p2_interfaces.srv import ExecuteMotionStage
from sensor_msgs.msg import CameraInfo, Image
from tf2_ros import Buffer, TransformListener

OPTICAL = "camera_color_optical_frame"
DEPTH_TOPIC = "/camera/camera/aligned_depth_to_color/image_raw"
MOTION_SRV = "/rokey/task/execute_motion_stage"
API = "http://172.17.0.1:8000/api"

# 요 0° 자세에서 실측한 카메라 − TCP 수평 오프셋 (시점 배치용. 정확할 필요 없다)
CAM_DX, CAM_DY = 81.6, 33.8
TCP_Z = 83.0  # pre_grasp 가 +100 하므로 TCP 는 183 — 홈과 같은 높이
Q_YAW0 = (0.7071067811865476, 0.7071067811865476, 0.0, 0.0)
Q_YAW180 = (0.7071067811865476, -0.7071067811865476, 0.0, 0.0)


def quat_to_R(x, y, z, w):
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def object_center(node: Node, buf: Buffer, min_h: float = 20.0):
    """깊이 영상에서 책상 위로 솟은 것의 중심 (base, mm). 파지 파이프라인을 안 거친다."""
    got: dict = {}
    qos = QoSProfile(depth=1)
    qos.reliability = ReliabilityPolicy.BEST_EFFORT
    s1 = node.create_subscription(Image, DEPTH_TOPIC, lambda m: got.__setitem__("d", m), qos)
    s2 = node.create_subscription(
        CameraInfo,
        "/camera/camera/color/camera_info",
        lambda m: got.__setitem__("k", list(m.k)),
        qos,
    )
    end = time.time() + 10
    while ("d" not in got or "k" not in got) and time.time() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    node.destroy_subscription(s1)
    node.destroy_subscription(s2)
    if "d" not in got or "k" not in got:
        return None
    try:
        tf = buf.lookup_transform("base_link", OPTICAL, rclpy.time.Time())
    except Exception:
        return None

    msg = got["d"]
    if msg.encoding != "16UC1":
        return None
    depth = (
        np.frombuffer(msg.data, dtype=np.uint16).reshape(msg.height, msg.width).astype(np.float64)
    )
    fx, fy, cx, cy = got["k"][0], got["k"][4], got["k"][2], got["k"][5]
    t, q = tf.transform.translation, tf.transform.rotation
    C = np.array([t.x, t.y, t.z]) * 1000.0
    R = quat_to_R(q.x, q.y, q.z, q.w)
    vv, uu = np.mgrid[0 : msg.height, 0 : msg.width]
    P = np.stack([(uu - cx) / fx * depth, (vv - cy) / fy * depth, depth], axis=-1)
    B = P @ R.T + C
    zb, valid = B[..., 2], depth > 0
    hist, edges = np.histogram(zb[valid], bins=200)
    table = 0.5 * (edges[hist.argmax()] + edges[hist.argmax() + 1])
    obj = valid & (zb > table + min_h) & (zb < table + 120)
    if obj.sum() < 200:
        return None
    return (
        float(np.median(B[..., 0][obj])),
        float(np.median(B[..., 1][obj])),
        float(np.median(B[..., 2][obj])),
        float(C[0]),
        float(C[1]),
    )


def move(node: Node, cli, x: float, y: float, quat, speed: float) -> bool:
    from geometry_msgs.msg import Pose

    req = ExecuteMotionStage.Request()
    req.command_id = f"handeye-{int(time.time() * 1000)}"
    req.stage, req.frame_id = "pre_grasp", "base_link"
    req.stamp = node.get_clock().now().to_msg()
    p = Pose()
    p.position.x, p.position.y, p.position.z = x / 1000.0, y / 1000.0, TCP_Z / 1000.0
    p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w = quat
    req.pose = p
    req.speed_ratio, req.accel_ratio = speed, speed
    req.timeout_ms, req.pre_grasp_offset_m = 20000, 0.100
    req.grasp_z_offset_m = 0.0
    fut = cli.call_async(req)
    rclpy.spin_until_future_complete(node, fut, timeout_sec=45.0)
    r = fut.result()
    return bool(r and r.success)


def main() -> None:
    args = sys.argv[1:]
    tol = float(args[args.index("--tol") + 1]) if "--tol" in args else 5.0
    speed = float(args[args.index("--speed") + 1]) if "--speed" in args else 0.15

    print("\n=== hand-eye 합격 시험 — 툴 요 0° / 180° ===")
    print("접촉 없음 · 그리퍼 안 씀 · 모서리가 뚜렷한 상자로 재십시오\n")

    rclpy.init()
    node = Node("handeye_check")
    buf = Buffer()
    TransformListener(buf, node)
    for _ in range(60):
        rclpy.spin_once(node, timeout_sec=0.05)
    cli = node.create_client(ExecuteMotionStage, MOTION_SRV)
    if not cli.wait_for_service(timeout_sec=10.0):
        print("✗ 모션 서비스 없음 — bringup 과 robot_control_node 를 확인하십시오")
        rclpy.shutdown()
        sys.exit(2)

    rough = object_center(node, buf)
    if rough is None:
        print("✗ 작업대에서 물체를 못 찾았습니다 (깊이 영상)")
        rclpy.shutdown()
        sys.exit(2)
    ox, oy = rough[0], rough[1]
    print(f"물체 어림 위치 ({ox:.1f}, {oy:.1f}) — 시점 배치용\n")

    out = []
    for tag, quat, sign in (("A 요 0°", Q_YAW0, -1.0), ("B 요 180°", Q_YAW180, +1.0)):
        tx, ty = ox + sign * CAM_DX, oy + sign * CAM_DY
        if not move(node, cli, tx, ty, quat, speed):
            print(f"✗ {tag} 이동 실패")
            rclpy.shutdown()
            sys.exit(2)
        time.sleep(1.5)
        got = object_center(node, buf)
        if got is None:
            print(f"✗ {tag} 에서 물체를 못 봤습니다")
            rclpy.shutdown()
            sys.exit(2)
        print(
            f"{tag}  카메라 ({got[3]:7.1f}, {got[4]:6.1f})  →  물체 중심 ({got[0]:7.1f}, {got[1]:6.1f})  윗면 {got[2]:6.1f}"
        )
        out.append(got)

    dx, dy = out[1][0] - out[0][0], out[1][1] - out[0][1]
    d = math.hypot(dx, dy)
    print(f"\n두 자세 차이  ({dx:+.1f}, {dy:+.1f})  =  {d:.1f} mm")
    print(
        f"두 자세 평균  ({(out[0][0] + out[1][0]) / 2:.1f}, {(out[0][1] + out[1][1]) / 2:.1f})  "
        f"← 장착값이 틀려도 이 평균은 참값에 가깝다"
    )

    subprocess.run(
        [
            "curl",
            "-s",
            "-o",
            "/dev/null",
            "-X",
            "POST",
            f"{API}/robot/commands",
            "-H",
            "content-type: application/json",
            "-H",
            "x-operator-token: dev_operator_token",
            "-d",
            json.dumps(
                {
                    "command_id": f"handeye-home-{int(time.time())}",
                    "kind": "home",
                    "speed_ratio": 0.2,
                }
            ),
        ],
        timeout=30,
        check=False,
    )
    print("홈 복귀 요청")

    if d <= tol:
        print(f"\n★ 통과 — {d:.1f} mm ≤ {tol:.1f} mm")
        rclpy.shutdown()
        sys.exit(0)
    print(f"\n✗ 불통과 — {d:.1f} mm > {tol:.1f} mm")
    print(f"  장착 평행이동이 약 {d / 2:.1f} mm 틀렸다는 뜻입니다(차이의 절반).")
    print("  m0609_rg2_bringup/urdf/realsense_bracket.urdf.xacro 의 tool0_to_bracket origin 을")
    print("  tool0 축 기준으로 그만큼 옮기고, 설치본까지 반영한 뒤 다시 돌리십시오.")
    print("  부호가 헷갈리면 한 번 넣어 보고 이 값이 줄어드는지로 가릅니다.")
    rclpy.shutdown()
    sys.exit(1)


if __name__ == "__main__":
    main()
