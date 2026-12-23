"""Relay direction and narrowness, with rclpy replaced by recording doubles."""

import ast
from pathlib import Path
from typing import Any

import pytest
from rokey_p2_stream.relay import (
    RelayRuntime,
    build_bridges,
    insert_jpeg_com_after_soi,
    is_jpeg,
    observation_domain,
    watermarked_jpeg_data,
)
from rokey_p2_stream.topics import StreamTopic

RELAY_SOURCE = (
    Path(__file__).resolve().parents[1]
    / "services"
    / "stream_relay"
    / "rokey_p2_stream"
    / "relay.py"
)
TOPICS = (
    StreamTopic(
        name="/camera/camera/color/image_raw/compressed", type="sensor_msgs/msg/CompressedImage"
    ),
)


class Publisher:
    def __init__(self, topic: str) -> None:
        self.topic = topic
        self.published: list[Any] = []

    def publish(self, message: Any) -> None:
        self.published.append(message)


class Node:
    def __init__(self, name: str) -> None:
        self.name = name
        self.publishers: list[Publisher] = []
        self.subscriptions: list[tuple[str, Any]] = []

    def create_publisher(self, message_type: Any, topic: str, qos: Any) -> Publisher:
        del message_type, qos
        publisher = Publisher(topic)
        self.publishers.append(publisher)
        return publisher

    def create_subscription(self, message_type: Any, topic: str, callback: Any, qos: Any) -> str:
        del message_type, qos
        self.subscriptions.append((topic, callback))
        return f"sub:{topic}"


def runtime() -> RelayRuntime:
    return RelayRuntime(
        context_factory=object,
        init=lambda context, domain_id: None,
        shutdown=lambda context: None,
        node_factory=Node,
        executor_factory=lambda **_: None,
        compressed_image_type=object,
        sensor_qos=object(),
    )


def test_publisher_is_on_the_observation_node_and_subscription_on_the_control_node() -> None:
    # The direction is what makes this one-way. If both ended up on one node the
    # relay would be a loop, and if they swapped the control plane would be
    # publishing what the observation plane sees.
    control, observe = Node("control"), Node("observe")

    bridges, subscriptions = build_bridges(control, observe, runtime(), TOPICS)

    assert control.publishers == []
    assert observe.subscriptions == []
    assert [topic for topic, _ in control.subscriptions] == [TOPICS[0].name]
    assert [publisher.topic for publisher in observe.publishers] == [TOPICS[0].name]
    assert len(bridges) == len(subscriptions) == 1


def test_a_non_jpeg_message_crosses_unchanged_and_keeps_its_topic_name() -> None:
    control, observe = Node("control"), Node("observe")
    build_bridges(control, observe, runtime(), TOPICS)
    message = object()

    _, callback = control.subscriptions[0]
    callback(message)

    assert observe.publishers[0].published == [message]
    assert observe.publishers[0].topic == TOPICS[0].name


class _Stamp:
    def __init__(self, sec: int, nanosec: int) -> None:
        self.sec = sec
        self.nanosec = nanosec


class _Header:
    def __init__(self, sec: int, nanosec: int) -> None:
        self.stamp = _Stamp(sec, nanosec)


class _Compressed:
    def __init__(self, format_text: str, data: bytes, sec: int = 1, nanosec: int = 5) -> None:
        self.format = format_text
        self.data = data
        self.header = _Header(sec, nanosec)


def test_jpeg_forward_inserts_com_after_soi_without_reencoding() -> None:
    control, observe = Node("control"), Node("observe")
    build_bridges(control, observe, runtime(), TOPICS)
    original = b"\xff\xd8\xff\xdaentropy\xff\xd9"
    message = _Compressed("jpeg", original)

    _, callback = control.subscriptions[0]
    callback(message)

    published = observe.publishers[0].published[0]
    assert published is message
    assert published.format == "jpeg"
    assert published.data.startswith(b"\xff\xd8\xff\xfe")
    assert b"rokey_g2g stamp=1.000000005" in published.data
    assert published.data.endswith(b"\xff\xdaentropy\xff\xd9")
    assert original[2:] in published.data


def test_non_jpeg_format_is_not_watermarked() -> None:
    message = _Compressed("png", b"\xff\xd8raw")
    assert watermarked_jpeg_data(message) is None
    control, observe = Node("control"), Node("observe")
    build_bridges(control, observe, runtime(), TOPICS)
    _, callback = control.subscriptions[0]
    callback(message)
    assert observe.publishers[0].published[0].data == b"\xff\xd8raw"


def test_relay_is_jpeg_matches_gateway_contract() -> None:
    from rokey_p2_stream.frames import is_jpeg as gateway_is_jpeg

    for text in ("jpeg", "JPEG", "rgb8; jpeg compressed bgr8", "png", "rgb8", ""):
        assert is_jpeg(text) is gateway_is_jpeg(text)


def test_insert_com_is_a_byte_splice_not_a_reencode() -> None:
    rest = b"\xff\xe0\x00\x10JFIF" + bytes(range(256))
    jpeg = b"\xff\xd8" + rest
    out = insert_jpeg_com_after_soi(jpeg, b"rokey_g2g stamp=0.000000001")
    assert out.startswith(b"\xff\xd8\xff\xfe")
    assert out.endswith(rest)


def test_only_allowlisted_topics_are_bridged() -> None:
    control, observe = Node("control"), Node("observe")

    build_bridges(control, observe, runtime(), ())

    assert control.subscriptions == []
    assert observe.publishers == []


def test_relay_creates_no_service_client_and_no_service() -> None:
    # services/stream_relay is outside the gateway's AST lint because publishing
    # is its job. Everything else the lint forbids is still forbidden here.
    tree = ast.parse(RELAY_SOURCE.read_text(encoding="utf-8"), filename=str(RELAY_SOURCE))
    forbidden = {"create_client", "create_service", "call_async"}
    found = [
        f"{node.func.attr}:{node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in forbidden
    ]

    assert found == []


def test_relay_imports_no_subprocess_or_dynamic_import() -> None:
    tree = ast.parse(RELAY_SOURCE.read_text(encoding="utf-8"), filename=str(RELAY_SOURCE))
    forbidden = {"subprocess", "ctypes", "importlib"}
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])

    assert roots & forbidden == set()


@pytest.mark.parametrize(
    ("base", "offset", "expected"),
    [("42", "100", 142), ("0", "100", 100), ("42", None, 142), ("7", "50", 57)],
)
def test_observation_domain_is_base_plus_offset(
    base: str, offset: str | None, expected: int
) -> None:
    assert observation_domain(base, offset) == expected


@pytest.mark.parametrize("base", [None, "", "abc", "-1", "4 2"])
def test_a_missing_or_bogus_base_domain_refuses_to_start(base: str | None) -> None:
    with pytest.raises(SystemExit, match="ROS_DOMAIN_ID"):
        observation_domain(base, "100")


def test_an_offset_past_the_ros_maximum_refuses_to_start() -> None:
    # 133 + 100 = 233. rclpy would reject it too, but from inside init — this
    # names the base/offset pair that produced it.
    with pytest.raises(SystemExit, match="exceeds the ROS 2 maximum"):
        observation_domain("133", "100")


@pytest.mark.parametrize("offset", ["0", "-5", "1oo", "one hundred"])
def test_a_bad_offset_refuses_to_start_instead_of_defaulting(offset: str) -> None:
    # offset 0 would put the observation plane on the control domain, and a typo
    # that quietly became 100 would put it on a domain nobody chose.
    with pytest.raises(SystemExit, match="OBSERVE_DOMAIN_OFFSET"):
        observation_domain("42", offset)


@pytest.mark.parametrize("offset", [None, ""])
def test_only_an_unset_offset_takes_the_default(offset: str | None) -> None:
    # compose renders `${OBSERVE_DOMAIN_OFFSET:-100}`, so unset and empty are
    # the same thing there; anything else set is the operator's word.
    assert observation_domain("42", offset) == 142
