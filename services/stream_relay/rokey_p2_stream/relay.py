"""One-way image relay: control domain subscribe -> observation domain publish.

This is the only link between the two planes (docs/architecture/web-ros.md
§1-4). It runs two rclpy contexts in one process — the control domain the
camera publishes on, and that domain plus `OBSERVE_DOMAIN_OFFSET` where the
gateway lives — and copies allowlisted image messages across. JPEG payloads
get a COM watermark after SOI (`rokey_g2g stamp=<sec>.<9-digit ns>` from
`CompressedImage.header.stamp`); pixels are not re-encoded.

Why this directory is not under the gateway's AST lint: publishing is this
process's entire job, and `services/stream_gateway` forbids `create_publisher`.
Putting the relay there would mean loosening that rule for the one service it
exists to constrain. The boundary is real, so the directories are separate.

What keeps the relay narrow instead:

- it publishes only topics `config/stream_topics.yaml` names, under the same
  name and type it subscribed to — no renaming, no new topics, no re-encode;
- the allowlist admits image types only (`topics.ALLOWED_TYPES`), so a service,
  command or state topic cannot be listed into the observation domain;
- it creates no service client and no service, which `tests/test_stream_relay.py`
  checks over this file's AST.

Direction is enforced by construction: the subscription belongs to the control
context and the publisher to the observation context, and nothing reads from the
observation side.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rokey_p2_stream.topics import StreamTopic, load_topics

DEFAULT_TOPICS_PATH = "/etc/rokey/stream_topics.yaml"
DEFAULT_OFFSET = 100
# Same substring contract as services/stream_gateway/.../frames.py JPEG_MARKERS.
JPEG_MARKERS = ("jpeg", "jpg")
SOI = b"\xff\xd8"
COM_MARKER = b"\xff\xfe"
G2G_PREFIX = "rokey_g2g stamp="


@dataclass(frozen=True, slots=True)
class RelayRuntime:
    """Injectable rclpy binding so the wiring is testable without a ROS install."""

    context_factory: Callable[[], Any]
    init: Callable[[Any, int], None]
    shutdown: Callable[[Any], None]
    node_factory: Callable[..., Any]
    executor_factory: Callable[..., Any]
    compressed_image_type: type[Any]
    sensor_qos: Any


def load_relay_runtime() -> RelayRuntime:
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
    from sensor_msgs.msg import CompressedImage

    # Both sides use the camera's QoS. A RELIABLE subscriber never matches a
    # BEST_EFFORT publisher and the relay would go silent with no error.
    profile = QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=1,
        durability=QoSDurabilityPolicy.VOLATILE,
    )
    return RelayRuntime(
        context_factory=Context,
        init=lambda context, domain_id: rclpy.init(args=None, context=context, domain_id=domain_id),
        shutdown=lambda context: rclpy.shutdown(context=context),
        node_factory=Node,
        executor_factory=SingleThreadedExecutor,
        compressed_image_type=CompressedImage,
        sensor_qos=profile,
    )


def observation_domain(base: str | None, offset: str | None) -> int:
    """Compose cannot do arithmetic (§3), so the relay derives the pair itself."""

    if base is None or not base.isdigit():
        raise SystemExit(f"ROS_DOMAIN_ID must be a non-negative integer, got {base!r}")
    # Unset (or empty, which is how compose's `:-` treats it) takes the default.
    # A value that is *set* but unreadable is a typo, and defaulting past a typo
    # is how the observation plane silently lands on the wrong domain.
    if offset is None or offset == "":
        step = DEFAULT_OFFSET
    elif offset.isdigit():
        step = int(offset)
    else:
        raise SystemExit(f"OBSERVE_DOMAIN_OFFSET must be a positive integer, got {offset!r}")
    if step <= 0:
        raise SystemExit(f"OBSERVE_DOMAIN_OFFSET must be a positive integer, got {offset!r}")
    domain = int(base) + step
    if domain > 232:
        # 232 is the Linux maximum. rclpy rejects a larger id too, but it does so
        # with a traceback from inside init; say which pair produced it instead.
        raise SystemExit(
            f"observation domain {domain} exceeds the ROS 2 maximum of 232 "
            f"(ROS_DOMAIN_ID={base} + OBSERVE_DOMAIN_OFFSET={offset})"
        )
    return domain


def is_jpeg(format_text: str) -> bool:
    lowered = format_text.lower()
    return any(marker in lowered for marker in JPEG_MARKERS)


def g2g_comment(sec: int, nanosec: int) -> bytes:
    return f"{G2G_PREFIX}{int(sec)}.{int(nanosec):09d}".encode("ascii")


def insert_jpeg_com_after_soi(jpeg: bytes, comment: bytes) -> bytes:
    """Insert a COM segment immediately after SOI. Does not re-encode pixels."""

    if len(jpeg) < 2 or jpeg[:2] != SOI:
        return jpeg
    length = len(comment) + 2
    if length > 0xFFFF:
        return jpeg
    return jpeg[:2] + COM_MARKER + length.to_bytes(2, "big") + comment + jpeg[2:]


def watermarked_jpeg_data(message: Any) -> bytes | None:
    """JPEG bytes with G2G COM, or None to publish the original payload."""

    format_text = getattr(message, "format", "")
    if not isinstance(format_text, str) or not is_jpeg(format_text):
        return None
    try:
        stamp = message.header.stamp
        sec, nanosec = int(stamp.sec), int(stamp.nanosec)
    except (AttributeError, TypeError, ValueError):
        return None
    raw = bytes(message.data)
    stamped = insert_jpeg_com_after_soi(raw, g2g_comment(sec, nanosec))
    if stamped == raw:
        return None
    return stamped


@dataclass(frozen=True, slots=True)
class Bridge:
    """One topic crossing the plane boundary."""

    topic: StreamTopic
    publisher: Any

    def forward(self, message: Any) -> None:
        stamped = watermarked_jpeg_data(message)
        if stamped is not None:
            message.data = stamped
        self.publisher.publish(message)


def build_bridges(
    control_node: Any,
    observe_node: Any,
    runtime: RelayRuntime,
    topics: tuple[StreamTopic, ...],
) -> tuple[list[Bridge], list[Any]]:
    """Publisher on the observation node, subscription on the control node."""

    bridges: list[Bridge] = []
    subscriptions: list[Any] = []
    for topic in topics:
        publisher = observe_node.create_publisher(
            runtime.compressed_image_type, topic.name, runtime.sensor_qos
        )
        bridge = Bridge(topic=topic, publisher=publisher)
        bridges.append(bridge)
        subscriptions.append(
            control_node.create_subscription(
                runtime.compressed_image_type,
                topic.name,
                bridge.forward,
                runtime.sensor_qos,
            )
        )
    return bridges, subscriptions


def main() -> None:
    topics = load_topics(os.environ.get("STREAM_TOPICS_PATH", DEFAULT_TOPICS_PATH))
    control_domain = os.environ.get("ROS_DOMAIN_ID")
    observe = observation_domain(control_domain, os.environ.get("OBSERVE_DOMAIN_OFFSET"))

    runtime = load_relay_runtime()
    control_context = runtime.context_factory()
    observe_context = runtime.context_factory()
    runtime.init(control_context, int(str(control_domain)))
    runtime.init(observe_context, observe)

    control_node = runtime.node_factory(
        "stream_relay_control", context=control_context, start_parameter_services=False
    )
    observe_node = runtime.node_factory(
        "stream_relay_observe", context=observe_context, start_parameter_services=False
    )
    build_bridges(control_node, observe_node, runtime, topics)

    # Only the control node spins. Publishing is synchronous into DDS and the
    # observation node has no subscription, timer or service to service, so
    # spinning it would add a thread that never has work. If that node ever
    # gains something to serve, it needs its own executor on its own context.
    executor = runtime.executor_factory(context=control_context)
    executor.add_node(control_node)
    try:
        executor.spin()
    finally:
        executor.shutdown()
        control_node.destroy_node()
        observe_node.destroy_node()
        runtime.shutdown(control_context)
        runtime.shutdown(observe_context)


if __name__ == "__main__":
    main()
