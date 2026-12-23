#!/usr/bin/env python3
"""Ask `GetGraspCandidates`, put each candidate in the base frame, print it.

**This never commands the arm.** There is no `MoveLine` client in this file and
adding one is not a small change to it — the point of this tool is that a
person reads the numbers and decides. What it replaces is the arithmetic that
person was doing by hand.

Why it exists
    On 09-08 a detection's bounding-box centre landed on bare worktop next to a
    hammer lying diagonally, and the depth there read 63.5 mm — the table
    (measured 58.6 mm), not the handle (74.6~76.6 mm, graspable at about
    67.6 mm). The z that reaches the arm has to come from the grasp geometry,
    which looks at the point cloud in the ROI, and not from one pixel. That
    geometry is already in the tree and already served over
    `GetGraspCandidates`; nothing was carrying its answer across to the frame
    the arm works in. A person did that step by hand.

Why every candidate is transformed at **its own** `header.stamp`
    The camera rides on the arm. `base_link -> camera_color_optical_frame` is a
    different transform at every instant, so the pose has to be resolved
    against the moment it was measured. The service call itself takes long
    enough for the arm to move, which means "now" is already the wrong answer
    by the time the reply is parsed (grasp contract §9-3, ADR 0004 revision ⑦).

What this tool does not know
    `GraspCandidate.msg` carries `header`, `pose`, `width`, `quality`,
    `strategy` and `semantic_part`. It does **not** carry how the z was
    arrived at — which surface, from how many points. That is inside
    `propose_grasps` and it does not cross the wire, so this prints the
    strategy tag and the service's own `trace` and says plainly that the rest
    is not available. Printing a plausible-looking provenance we reconstructed
    here would be worse than printing none.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rokey_p2.adapters.ros import transform as tf  # noqa: E402
from rokey_p2.ports.transform import PoseInFrame  # noqa: E402

GRASP_CANDIDATES_SERVICE = "/rokey/vision/get_grasp_candidates"

CLOSING_ADVANCE_MM = (31.3, 46.5)
"""How far the fingers travel inward while closing (공마3, 09-08).

Printed as a reminder, **not applied**. The approach height has to allow for
it, and this tool does not know the operator's intended approach — inventing
one and folding it into the number would hide the assumption inside a
coordinate.
"""


@dataclass(frozen=True, slots=True)
class Candidate:
    """One candidate, in both frames, with what the service said about it."""

    index: int
    detection_id: str
    label: str
    quality: float
    width_m: float
    strategy: str
    camera: PoseInFrame
    base: PoseInFrame | None
    refusal: str


def report(
    candidates: list[Candidate],
    *,
    trace: str,
    requested: str,
    base_frame: str,
) -> list[str]:
    """The whole printed output. Pure, so the wording is testable.

    Every line that is a number the service gave is presented as such, and
    every line that is ours says so.
    """

    lines = [
        f"target: {requested}",
        f"candidates: {len(candidates)}"
        + ("" if len(candidates) != 1 else "  (only one — nothing to choose between)"),
        f"service trace: {trace or '(empty)'}",
        "",
        "grasp z comes from the ROI point cloud, not the bbox centre pixel.",
        "How it was derived is NOT in GraspCandidate.msg — see `strategy` and the",
        "trace above for what the service does say.",
        f"Gripper closing advance {CLOSING_ADVANCE_MM[0]}~{CLOSING_ADVANCE_MM[1]} mm"
        " (공마3 09-08) is NOT applied below; the approach height must allow for it.",
        "",
    ]
    for item in candidates:
        lines.append(
            f"[{item.index}] {item.label or '(no label)'} {item.detection_id}"
            f"  quality={item.quality:.3f}  width={item.width_m * 1000:.1f} mm"
            f"  strategy={item.strategy or '(none)'}"
        )
        lines.append(
            f"     camera {item.camera.frame_id} @"
            f" {item.camera.stamp_sec}.{item.camera.stamp_nanosec:09d}"
            f"  xyz={_mm(item.camera.position_m)}"
        )
        if item.base is None:
            lines.append(f"     {base_frame}: UNAVAILABLE — {item.refusal}")
            lines.append("     (no fabricated coordinate; do not send this one)")
        else:
            lines.append(
                f"     {base_frame} xyz={_mm(item.base.position_m)}"
                f"  quat={_quat(item.base.orientation_xyzw)}"
            )
            lines.append(f"     posx-ready: {_posx(item.base)}")
        lines.append("")
    if not candidates:
        lines.append("(no candidates — the service refused or found none; nothing to send)")
    return lines


def _mm(xyz: tuple[float, float, float]) -> str:
    return "[" + ", ".join(f"{value * 1000:.1f}" for value in xyz) + "] mm"


def _quat(xyzw: tuple[float, float, float, float]) -> str:
    return "[" + ", ".join(f"{value:.4f}" for value in xyzw) + "]"


def _posx(pose: PoseInFrame) -> str:
    """The six numbers `move_line` wants, for a person to copy.

    Millimetres and ZYZ degrees, the same conversion `posx.py` does node-side.
    Shown so the operator is not converting units by hand — that is the class
    of arithmetic this tool exists to take away.
    """

    x, y, z = (value * 1000.0 for value in pose.position_m)
    a, b, c = _zyz_degrees(pose.orientation_xyzw)
    return f"[{x:.1f}, {y:.1f}, {z:.1f}, {a:.2f}, {b:.2f}, {c:.2f}]"


def _zyz_degrees(xyzw: tuple[float, float, float, float]) -> tuple[float, float, float]:
    x, y, z, w = xyzw
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise ValueError("orientation is the zero quaternion")
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    r02 = 2 * (x * z + y * w)
    r12 = 2 * (y * z - x * w)
    r20 = 2 * (x * z - y * w)
    r21 = 2 * (y * z + x * w)
    r22 = 1 - 2 * (x * x + y * y)
    r00 = 1 - 2 * (y * y + z * z)
    r10 = 2 * (x * y + z * w)
    sin_b = math.hypot(r02, r12)
    beta = math.atan2(sin_b, r22)
    if sin_b < 1e-9:
        alpha = math.atan2(r10, r00) if r22 >= 0.0 else math.atan2(-r10, -r00)
        gamma = 0.0
    else:
        alpha, gamma = math.atan2(r12, r02), math.atan2(r21, -r20)
    return (math.degrees(alpha), math.degrees(beta), math.degrees(gamma))


def candidate_from_message(index: int, message: Any) -> tuple[Candidate, PoseInFrame]:
    """`GraspCandidate.msg` to our value type, read flatly."""

    pose = PoseInFrame(
        frame_id=str(message.header.frame_id),
        stamp_sec=int(message.header.stamp.sec),
        stamp_nanosec=int(message.header.stamp.nanosec),
        position_m=(
            float(message.pose.position.x),
            float(message.pose.position.y),
            float(message.pose.position.z),
        ),
        orientation_xyzw=(
            float(message.pose.orientation.x),
            float(message.pose.orientation.y),
            float(message.pose.orientation.z),
            float(message.pose.orientation.w),
        ),
    )
    return (
        Candidate(
            index=index,
            detection_id=str(message.detection_id),
            label=str(message.label),
            quality=float(message.quality),
            width_m=float(message.width),
            strategy=str(message.strategy),
            camera=pose,
            base=None,
            refusal="",
        ),
        pose,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="", help="라벨 하나. 둘 이상 맞으면 서비스가 거절한다")
    parser.add_argument("--detection-id", default="", help="검출 id 하나")
    parser.add_argument(
        "--max-age-ms",
        type=float,
        required=True,
        help="관측 신선도 예산. 기본값 없음 — 오래된 프레임의 파지는 물체가 떠난 자리다",
    )
    parser.add_argument("--max-candidates", type=int, default=5)
    parser.add_argument("--timeout-s", type=float, default=5.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.label and not args.detection_id:
        print("--label 또는 --detection-id 중 하나가 필요합니다", file=sys.stderr)
        return 2

    rclpy = importlib.import_module("rclpy")
    srv = importlib.import_module("rokey_p2_interfaces.srv")

    rclpy.init()
    node = rclpy.create_node("rokey_p2_grasp_to_base")
    try:
        client = node.create_client(srv.GetGraspCandidates, GRASP_CANDIDATES_SERVICE)
        if not client.wait_for_service(timeout_sec=args.timeout_s):
            print(
                f"{GRASP_CANDIDATES_SERVICE} 가 없습니다. detection_node 가 이 서비스를 여는"
                " 빌드인지 확인하십시오 (`ros2 service list | grep grasp`).",
                file=sys.stderr,
            )
            return 1
        request = srv.GetGraspCandidates.Request()
        request.label = args.label
        request.detection_id = args.detection_id
        request.max_age_ms = float(args.max_age_ms)
        request.max_candidates = int(args.max_candidates)
        future = client.call_async(request)
        rclpy.spin_until_future_complete(node, future, timeout_sec=args.timeout_s)
        response = future.result()
        if response is None:
            print("서비스가 응답하지 않았습니다", file=sys.stderr)
            return 1
        if not response.success:
            print(f"서비스가 거절했습니다: {response.message}", file=sys.stderr)
            return 1

        runtime = tf.load_transform_runtime(node)
        transformer = tf.RosPoseTransformer(runtime=runtime)
        # The listener needs a moment of spinning before the buffer has a tree.
        for _ in range(20):
            rclpy.spin_once(node, timeout_sec=0.05)

        resolved: list[Candidate] = []
        for index, message in enumerate(response.candidates, start=1):
            candidate, pose = candidate_from_message(index, message)
            try:
                # The port is async because the web plane's is; this tool is a
                # one-shot script. `to_base_frame` awaits nothing, so running
                # it here costs a loop and no behaviour — cheaper than adding a
                # second entry point to an adapter that already shipped.
                base = asyncio.run(transformer.to_base_frame(pose))
                resolved.append(Candidate(**{**candidate.__dict__, "base": base, "refusal": ""}))
            except Exception as error:  # noqa: BLE001 - reported per candidate, never guessed
                resolved.append(Candidate(**{**candidate.__dict__, "refusal": str(error)}))

        for line in report(
            resolved,
            trace=str(response.trace),
            requested=args.detection_id or args.label,
            base_frame=tf.BASE_FRAME,
        ):
            print(line)
        return 0
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
