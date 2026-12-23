"""Gateway store, subscription wiring and bind parsing, without rclpy or aiohttp."""

from typing import Any

import pytest
from rokey_p2_stream.gateway import (
    HEALTH_ROUTE,
    STREAM_ROUTE,
    FrameStore,
    RosRuntime,
    split_bind,
    subscribe_all,
)
from rokey_p2_stream.topics import StreamTopic

COLOR = StreamTopic(
    name="/camera/camera/color/image_raw/compressed", type="sensor_msgs/msg/CompressedImage"
)
DEPTH = StreamTopic(
    name="/camera/camera/depth/image_raw/compressed", type="sensor_msgs/msg/CompressedImage"
)


class Node:
    def __init__(self) -> None:
        self.subscriptions: list[tuple[str, Any]] = []

    def create_subscription(self, message_type: Any, topic: str, callback: Any, qos: Any) -> str:
        del message_type, qos
        self.subscriptions.append((topic, callback))
        return f"sub:{topic}"


def runtime() -> RosRuntime:
    return RosRuntime(
        init=lambda: None,
        shutdown=lambda: None,
        ok=lambda: True,
        node_factory=lambda *a, **k: Node(),
        executor_factory=lambda: None,
        compressed_image_type=object,
        sensor_qos=object(),
    )


class Message:
    def __init__(self, data: bytes, format_text: str) -> None:
        self.data = data
        self.format = format_text


def test_store_serves_only_allowlisted_slugs() -> None:
    store = FrameStore((COLOR,))

    assert store.slugs() == ("camera.camera.color.image_raw.compressed",)
    assert store.get("camera.camera.color.image_raw.compressed") is not None
    assert store.get("camera.camera.depth.image_raw.compressed") is None
    assert store.get("../../etc/passwd") is None


def test_store_keeps_one_buffer_per_topic() -> None:
    store = FrameStore((COLOR, DEPTH))
    store.accept(COLOR.slug, b"color", "jpeg")

    color = store.get(COLOR.slug)
    depth = store.get(DEPTH.slug)

    assert color is not None and depth is not None
    assert color.latest() is not None
    assert depth.latest() is None


def test_accept_reports_a_non_jpeg_payload_instead_of_storing_it() -> None:
    store = FrameStore((COLOR,))

    assert store.accept(COLOR.slug, b"data", "png") is False
    buffer = store.get(COLOR.slug)
    assert buffer is not None and buffer.latest() is None


def test_accept_reports_an_unknown_slug() -> None:
    assert FrameStore((COLOR,)).accept("nope", b"data", "jpeg") is False


def test_subscriptions_are_created_per_topic_and_route_to_their_own_buffer() -> None:
    # The loop binds slug per iteration; a late-binding closure would send every
    # topic's frames into the last buffer.
    node, store, dropped = Node(), FrameStore((COLOR, DEPTH)), []

    subscribe_all(node, runtime(), store, dropped.append)

    assert [topic for topic, _ in node.subscriptions] == [COLOR.name, DEPTH.name]
    for (_, callback), payload in zip(node.subscriptions, (b"color", b"depth"), strict=True):
        callback(Message(payload, "jpeg"))
    color, depth = store.get(COLOR.slug), store.get(DEPTH.slug)
    assert color is not None and depth is not None
    assert (color.latest().data, depth.latest().data) == (b"color", b"depth")  # type: ignore[union-attr]
    assert dropped == []


def test_a_dropped_frame_is_reported_by_topic_name() -> None:
    # Silence here looks exactly like a camera that stopped; name the topic.
    node, store, dropped = Node(), FrameStore((COLOR,)), []
    subscribe_all(node, runtime(), store, dropped.append)

    node.subscriptions[0][1](Message(b"data", "16UC1; png compressed"))

    assert dropped == [COLOR.name]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("127.0.0.1:8081", ("127.0.0.1", 8081)),
        ("localhost:9000", ("localhost", 9000)),
        ("::1:8081", ("::1", 8081)),
    ],
)
def test_split_bind_parses_host_and_port(text: str, expected: tuple[str, int]) -> None:
    assert split_bind(text) == expected


@pytest.mark.parametrize("text", ["8081", "127.0.0.1", "127.0.0.1:", "127.0.0.1:http", ""])
def test_split_bind_refuses_anything_it_cannot_read(text: str) -> None:
    with pytest.raises(ValueError, match="STREAM_BIND"):
        split_bind(text)


def test_route_paths_match_what_the_frontend_hardcodes() -> None:
    # web/frontend builds `/stream/<slug>` in its Next rewrite and <img src>
    # (#56). Changing these strings passes every other test here and 404s the
    # browser, so the contract is asserted rather than assumed.
    assert STREAM_ROUTE == "/stream/{slug}"
    assert HEALTH_ROUTE == "/healthz"
