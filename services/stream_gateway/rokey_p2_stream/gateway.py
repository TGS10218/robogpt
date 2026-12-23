"""Observation-plane MJPEG gateway: subscribe-only rclpy + GET-only aiohttp.

Isolation (docs/architecture/web-ros.md §2-1, §6). This process joins the
observation domain (`ROS_DOMAIN_ID` = base + offset, re-exported by
docker/ros-entrypoint.sh) and nothing else. It cannot discover the robot
services because they live on the control domain, and it advertises nothing of
its own: no publisher, no service, no service client, and
`start_parameter_services=False` so even the parameter services stay off.

The real evidence of isolation is the domain split, the 127.0.0.1 bind and the
missing advertisements — the AST check over this directory is a lint that
catches a mistake, not a sandbox. A DDS participant on the same domain can
create whatever it wants at runtime, so nothing here is load-bearing security
on its own.

HTTP surface: `GET /stream/<slug>` and `GET /healthz`. Nothing else, no methods
other than GET, and the cookie is the only credential (`cookie.py`).
"""

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rokey_p2_stream.cookie import CookieVerifier, cookie_from_header
from rokey_p2_stream.frames import (
    CONTENT_TYPE,
    LatestFrame,
    UnsupportedFrameFormat,
    mjpeg_part,
)
from rokey_p2_stream.topics import StreamTopic, load_topics

# The frontend hardcodes this shape in its Next rewrite and <img src> (#56), so
# changing it here passes every unit test and 404s the browser. Named so a test
# can assert it.
STREAM_ROUTE = "/stream/{slug}"
HEALTH_ROUTE = "/healthz"
DEFAULT_TOPICS_PATH = "/etc/rokey/stream_topics.yaml"
DEFAULT_BIND = "127.0.0.1:8081"
# A viewer whose camera stopped gets a closed response instead of a held socket.
FRAME_TIMEOUT_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class RosRuntime:
    """Injectable rclpy binding — the same seam `adapters/ros/gateway.py` uses."""

    init: Callable[[], None]
    shutdown: Callable[[], None]
    ok: Callable[[], bool]
    node_factory: Callable[..., Any]
    executor_factory: Callable[[], Any]
    compressed_image_type: type[Any]
    sensor_qos: Any


def load_ros_runtime() -> RosRuntime:
    """Import ROS only inside a real container. Plain imports — no importlib here."""

    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
    from sensor_msgs.msg import CompressedImage

    # Matches the camera: BEST_EFFORT + KeepLast(1) + VOLATILE. A RELIABLE
    # subscription silently never matches a BEST_EFFORT publisher, which is the
    # same failure that recorded zero-message bags in Phase 1.5.
    profile = QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=1,
        durability=QoSDurabilityPolicy.VOLATILE,
    )
    return RosRuntime(
        init=lambda: rclpy.init(args=None),
        shutdown=rclpy.shutdown,
        ok=rclpy.ok,
        node_factory=Node,
        executor_factory=SingleThreadedExecutor,
        compressed_image_type=CompressedImage,
        sensor_qos=profile,
    )


class FrameStore:
    """One `LatestFrame` per allowlisted topic. Unknown slugs are not served."""

    def __init__(self, topics: tuple[StreamTopic, ...]) -> None:
        self._by_slug = {topic.slug: LatestFrame() for topic in topics}
        self._topics = topics

    @property
    def topics(self) -> tuple[StreamTopic, ...]:
        return self._topics

    def slugs(self) -> tuple[str, ...]:
        return tuple(self._by_slug)

    def get(self, slug: str) -> LatestFrame | None:
        return self._by_slug.get(slug)

    def accept(self, slug: str, data: bytes, format_text: str) -> bool:
        """Store one frame. Returns False when the payload is not JPEG."""

        buffer = self._by_slug.get(slug)
        if buffer is None:
            return False
        try:
            buffer.publish(data, format_text)
        except UnsupportedFrameFormat:
            return False
        return True


def subscribe_all(
    node: Any, runtime: RosRuntime, store: FrameStore, on_drop: Callable[[str], None]
):
    """Wire one subscription per allowlisted topic. Subscriptions only."""

    subscriptions = []
    for topic in store.topics:

        def handler(message: Any, slug: str = topic.slug, name: str = topic.name) -> None:
            if not store.accept(slug, bytes(message.data), str(message.format)):
                on_drop(name)

        subscriptions.append(
            node.create_subscription(
                runtime.compressed_image_type, topic.name, handler, runtime.sensor_qos
            )
        )
    return subscriptions


def authorize(cookie_header: str | None, verifier: CookieVerifier) -> bool:
    if not cookie_header:
        return False
    value = cookie_from_header(cookie_header)
    return bool(value) and verifier.verify(str(value))


def split_bind(text: str) -> tuple[str, int]:
    host, separator, port = text.rpartition(":")
    if not separator or not port.isdigit():
        raise ValueError(f"STREAM_BIND must be host:port, got {text!r}")
    return host, int(port)


def build_app(store: FrameStore, verifier: CookieVerifier) -> Any:
    """GET-only aiohttp application. aiohttp is imported here, not at module load."""

    from aiohttp import web

    async def healthz(request: Any) -> Any:
        del request
        return web.json_response({"ok": True, "topics": list(store.slugs())})

    async def stream(request: Any) -> Any:
        if not authorize(request.headers.get("Cookie"), verifier):
            # No WWW-Authenticate: the credential is a cookie web-api issues,
            # not something a browser prompt can supply.
            return web.json_response({"ok": False, "auth": "required"}, status=401)
        buffer = store.get(request.match_info["slug"])
        if buffer is None:
            return web.json_response({"ok": False, "error": "unknown topic"}, status=404)

        response = web.StreamResponse(headers={"Content-Type": CONTENT_TYPE})
        response.headers["Cache-Control"] = "no-store"
        await response.prepare(request)
        seen = 0
        while True:
            frame = await asyncio.get_running_loop().run_in_executor(
                None, buffer.wait_for_next, seen, FRAME_TIMEOUT_SECONDS
            )
            if frame is None:
                break
            seen = frame.sequence
            await response.write(mjpeg_part(frame.data))
        return response

    app = web.Application()
    app.router.add_get(HEALTH_ROUTE, healthz)
    app.router.add_get(STREAM_ROUTE, stream)
    return app


def main() -> None:
    from aiohttp import web

    topics = load_topics(os.environ.get("STREAM_TOPICS_PATH", DEFAULT_TOPICS_PATH))
    secret = os.environ.get("STREAM_COOKIE_SECRET")
    if not secret:
        # fail-closed: an unset secret would otherwise serve the camera to anyone
        # who can reach the port.
        raise SystemExit("STREAM_COOKIE_SECRET is required; refusing to serve frames")
    host, port = split_bind(os.environ.get("STREAM_BIND", DEFAULT_BIND))

    runtime = load_ros_runtime()
    store = FrameStore(topics)
    runtime.init()
    node = runtime.node_factory("stream_gateway", start_parameter_services=False)
    subscribe_all(node, runtime, store, lambda name: node.get_logger().warn(f"dropped {name}"))

    executor = runtime.executor_factory()
    executor.add_node(node)
    spinner = _spin_in_background(executor, runtime)
    try:
        web.run_app(build_app(store, CookieVerifier(secret=secret)), host=host, port=port)
    finally:
        executor.shutdown()
        node.destroy_node()
        runtime.shutdown()
        spinner.join(timeout=2.0)


def _spin_in_background(executor: Any, runtime: RosRuntime) -> Any:
    import threading

    def spin() -> None:
        while runtime.ok():
            executor.spin_once(timeout_sec=0.1)

    thread = threading.Thread(target=spin, name="stream-gateway-spin", daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    main()
