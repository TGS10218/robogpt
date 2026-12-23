#!/usr/bin/env python3
"""Camera container healthcheck: is the newest frame on a topic fresh?

compose.yaml runs this as the `camera` service healthcheck::

    python3 /opt/rokey/frame_health.py --topic /camera/camera/color/image_raw --max-age 3

It answers one question and nothing else: did a message whose `header.stamp`
is no older than `--max-age` seconds arrive on `--topic`. Exit 0 means yes,
1 means no message inside the budget or a stale one. There is no watchdog,
no hardware reset and no restart here — Docker marks the container unhealthy
and a person decides (docs/architecture/web-ros.md §3).

Docker runs the healthcheck command directly, not through the image
ENTRYPOINT, so ROS is not on `sys.path` when this starts. The script
re-executes itself once through /usr/local/bin/rokey-entrypoint, which
sources the same ROS setup and applies the same CycloneDDS guard the camera
node itself started under — the check therefore sees the graph the way the
node does, or refuses for the same reason the node would.

The stamp arithmetic is a pure function so it is unit-tested without ROS.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

ENTRYPOINT = "/usr/local/bin/rokey-entrypoint"
REEXEC_FLAG = "ROKEY_FRAME_HEALTH_REEXEC"
NANOS_PER_SECOND = 1_000_000_000


def stamp_age_seconds(stamp_sec: int, stamp_nanosec: int, now_sec: int, now_nanosec: int) -> float:
    """Seconds from a message stamp to `now`; negative when the stamp is ahead of `now`.

    Computed in integer nanoseconds first so a stamp and a clock that differ
    by a few nanoseconds do not turn into float noise across the second
    boundary.
    """

    delta_nanos = (now_sec - stamp_sec) * NANOS_PER_SECOND + (now_nanosec - stamp_nanosec)
    return delta_nanos / NANOS_PER_SECOND


def is_fresh(age_seconds: float, max_age_seconds: float) -> bool:
    """A frame is fresh when its age is within the budget.

    A slightly negative age (stamp a little ahead of the clock) is clock skew
    between the device timestamp domain and the host, not a stale frame, so
    it counts as fresh. An unset stamp (0, 0) yields an age of decades and is
    never fresh.
    """

    return age_seconds <= max_age_seconds


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="exit 0 if the newest frame on a topic is fresh")
    parser.add_argument("--topic", required=True, help="sensor_msgs/msg/Image topic to watch")
    parser.add_argument(
        "--max-age",
        type=float,
        required=True,
        help="seconds: the stamp must be at most this old, and a message must arrive within it",
    )
    return parser.parse_args(argv)


def _reexec_through_entrypoint() -> None:
    """Restart under the image entrypoint so ROS is sourced. Never returns."""

    env = dict(os.environ, **{REEXEC_FLAG: "1"})
    os.execve(
        ENTRYPOINT, [ENTRYPOINT, sys.executable, os.path.abspath(__file__), *sys.argv[1:]], env
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not args.max_age > 0:
        print("frame_health: --max-age must be a positive number of seconds", file=sys.stderr)
        return 1

    try:
        import rclpy
    except ImportError:
        if os.environ.get(REEXEC_FLAG) != "1" and os.path.exists(ENTRYPOINT):
            _reexec_through_entrypoint()
        print("frame_health: rclpy is not importable even after sourcing ROS", file=sys.stderr)
        return 1

    from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
    from sensor_msgs.msg import Image

    # The camera publishes RELIABLE (M11-f); a BEST_EFFORT subscriber matches
    # that as well as a sensor-data publisher, and this check must never make
    # the driver wait on it. Same shape as rokey_p2_vision.detection_node.sensor_qos.
    qos = QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=1,
        durability=QoSDurabilityPolicy.VOLATILE,
    )

    stamps: list[object] = []
    rclpy.init(args=[])
    node = rclpy.create_node(f"frame_health_{os.getpid()}")
    node.create_subscription(Image, args.topic, lambda msg: stamps.append(msg.header.stamp), qos)
    deadline = time.monotonic() + args.max_age
    verdict = 1
    try:
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
            if not stamps:
                continue
            stamp = stamps[-1]
            now = node.get_clock().now().to_msg()
            age = stamp_age_seconds(stamp.sec, stamp.nanosec, now.sec, now.nanosec)
            fresh = is_fresh(age, args.max_age)
            print(
                f"frame_health: {args.topic} age={age:.3f}s max-age={args.max_age:g}s "
                f"{'ok' if fresh else 'stale'}"
            )
            verdict = 0 if fresh else 1
            break
        else:
            print(f"frame_health: no message on {args.topic} within {args.max_age:g}s")
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return verdict


if __name__ == "__main__":
    sys.exit(main())
