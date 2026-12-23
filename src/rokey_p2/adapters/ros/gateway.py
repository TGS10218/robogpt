"""Thread-safe rclpy observation gateway for the FastAPI control plane.

The module intentionally does not import ROS packages at import time. CI and the
fake composition therefore stay ROS-independent, while the real composition
loads rclpy and generated interface classes when its lifespan starts.

Scope: this gateway **observes only**. It subscribes to the vision and voice
topics and serves the latest cached values. It deliberately implements neither
`RobotControl` nor `RobotSafety`, because the write path they require depends on
decisions this repository has ratified but not yet implemented — ADR 0002
decision 2 (awaitable robot ports), decision 4 (dedicated estop lane) and
decision 9 (`RobotCommand.msg` instead of `std_msgs/String` JSON). Publishing
before those land would ship a contract violation that has to be rewritten.
"""

import asyncio
import importlib
import threading
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot
from rokey_p2.schemas.robot import DetectionArrayResponse, VoiceIntentResponse

DETECTIONS_TOPIC = "/rokey/detections"
VOICE_INTENT_TOPIC = "/rokey/voice/intent"


class NodeDestroyedError(RuntimeError):
    """A ROS handle was used after its node was destroyed.

    Real rclpy raises `InvalidHandle` for this; fakes must raise too, or a test
    that "proves" the shutdown ordering proves only that a no-op is quiet.
    ADR 0002 decision 7's row says exactly that: "destroy 후 `publish`/
    `call_async` 호출 시 fake·실 어댑터 모두 예외".
    """


@dataclass(frozen=True, slots=True)
class RosRuntime:
    """Small injectable binding set around rclpy and generated ROS types."""

    init: Callable[[], None]
    shutdown: Callable[[], None]
    ok: Callable[[], bool]
    node_factory: Callable[[str], Any]
    executor_factory: Callable[[], Any]
    detection_array_type: type[Any]
    voice_intent_type: type[Any]
    # QoS for /rokey/detections only. It must match what detection_node
    # publishes (BEST_EFFORT + KeepLast(1) + VOLATILE, RFC 0001 §2-3); a
    # RELIABLE subscriber silently never matches a BEST_EFFORT publisher and
    # this cache would stay empty with no error anywhere.
    detections_qos: Any


def load_ros_runtime() -> RosRuntime:
    """Load ROS dependencies only inside the real adapter boundary."""

    rclpy = importlib.import_module("rclpy")
    executors = importlib.import_module("rclpy.executors")
    node_module = importlib.import_module("rclpy.node")
    qos = importlib.import_module("rclpy.qos")
    interfaces = importlib.import_module("rokey_p2_interfaces.msg")

    return RosRuntime(
        init=lambda: rclpy.init(args=None),
        shutdown=rclpy.shutdown,
        ok=rclpy.ok,
        node_factory=node_module.Node,
        executor_factory=lambda: executors.MultiThreadedExecutor(num_threads=2),
        detection_array_type=interfaces.DetectionArray,
        voice_intent_type=interfaces.VoiceIntent,
        detections_qos=qos.QoSProfile(
            reliability=qos.QoSReliabilityPolicy.BEST_EFFORT,
            history=qos.QoSHistoryPolicy.KEEP_LAST,
            depth=1,
            durability=qos.QoSDurabilityPolicy.VOLATILE,
        ),
    )


class RosGateway:
    """Observation adapter with a FastAPI-compatible lifespan."""

    def __init__(
        self,
        *,
        runtime: RosRuntime | None = None,
        shutdown_timeout: float = 5.0,
        shutdown_callback: Callable[[], Awaitable[object]] | None = None,
    ) -> None:
        self._runtime = runtime
        self._shutdown_timeout = shutdown_timeout
        self._shutdown_callback = shutdown_callback
        self._lifecycle_lock = threading.RLock()
        self._observation_lock = threading.Lock()
        # ADR 0002 decision 7: refuse new dispatch, then wait for in-flight work
        # to finish, and only then destroy. A request that got past the flag is
        # already counted, so `stop` cannot destroy the node underneath it.
        self._request_lock = threading.Lock()
        self._stopped = False
        self._in_flight = 0
        self._drained = threading.Event()
        self._drained.set()
        self._node: Any | None = None
        self._executor: Any | None = None
        self._spin_thread: threading.Thread | None = None
        self._owns_context = False
        self._snapshot = RobotSnapshot(detail="ROS gateway is not started")
        self._last_detections: DetectionArrayResponse | None = None
        self._detection_sink: Callable[[DetectionArrayResponse], None] | None = None
        self._last_voice_intent: VoiceIntentResponse | None = None

    @asynccontextmanager
    async def lifespan(self, app: Any):
        """Start rclpy off the event loop and always tear it down on exit."""

        del app
        await asyncio.to_thread(self.start)
        try:
            yield
        finally:
            try:
                if self._shutdown_callback is not None:
                    await self._shutdown_callback()
            finally:
                await asyncio.to_thread(self.stop)

    def start(self) -> None:
        """Create the node and spin its executor in one owned background thread."""

        with self._lifecycle_lock:
            if self._spin_thread is not None:
                return

            with self._request_lock:
                self._stopped = False
                self._in_flight = 0
                self._drained.set()
            runtime = self._runtime or load_ros_runtime()
            self._runtime = runtime
            self._owns_context = not runtime.ok()
            if self._owns_context:
                runtime.init()

            try:
                node = runtime.node_factory("rokey_p2_fastapi_gateway")
                executor = runtime.executor_factory()
                node.create_subscription(
                    runtime.detection_array_type,
                    DETECTIONS_TOPIC,
                    self._on_detections,
                    runtime.detections_qos,
                )
                # The voice topic keeps the default depth: voice_node has no
                # published QoS contract yet, and narrowing this end alone would
                # break the pair the same way. It changes when that node does.
                node.create_subscription(
                    runtime.voice_intent_type,
                    VOICE_INTENT_TOPIC,
                    self._on_voice_intent,
                    10,
                )
                executor.add_node(node)
                spin_thread = threading.Thread(
                    target=executor.spin,
                    name="rokey-p2-rclpy",
                    daemon=True,
                )
                self._node = node
                self._executor = executor
                self._spin_thread = spin_thread
                with self._observation_lock:
                    self._snapshot = RobotSnapshot(
                        link=RobotLinkStatus.DISCONNECTED,
                        motion=RobotMotionStatus.UNKNOWN,
                        detail="ROS gateway started; observed robot telemetry is unavailable",
                    )
                spin_thread.start()
            except Exception:
                self._clear_handles()
                if self._owns_context and runtime.ok():
                    runtime.shutdown()
                self._owns_context = False
                raise

    def stop(self) -> None:
        """Stop the executor before destroying the node and owned ROS context."""

        # Refuse new dispatch before taking the lifecycle lock, so a request
        # that arrives during shutdown is turned away rather than queued behind
        # a teardown it would then outlive.
        with self._request_lock:
            self._stopped = True
        drained = self._drained.wait(self._shutdown_timeout)

        with self._lifecycle_lock:
            executor = self._executor
            spin_thread = self._spin_thread
            node = self._node
            runtime = self._runtime
            owns_context = self._owns_context
            if spin_thread is None:
                return

            failures: list[Exception] = []
            if not drained:
                # Destroying now would pull the node out from under a request
                # that is still running. Report it rather than doing it quietly.
                failures.append(
                    RuntimeError(
                        f"{self._in_flight} in-flight ROS request(s) did not finish "
                        f"before the {self._shutdown_timeout}s shutdown timeout"
                    )
                )
            try:
                executor.shutdown(timeout_sec=self._shutdown_timeout)
            except Exception as exc:  # pragma: no cover - defensive for vendor executors
                failures.append(exc)
            spin_thread.join(self._shutdown_timeout)
            if spin_thread.is_alive():
                failures.append(RuntimeError("rclpy executor did not stop before the timeout"))
            else:
                try:
                    executor.remove_node(node)
                except Exception as exc:  # pragma: no cover - defensive for vendor executors
                    failures.append(exc)
                try:
                    node.destroy_node()
                except Exception as exc:  # pragma: no cover - defensive for vendor nodes
                    failures.append(exc)

            if owns_context and runtime is not None and runtime.ok():
                try:
                    runtime.shutdown()
                except Exception as exc:  # pragma: no cover - defensive for vendor contexts
                    failures.append(exc)

            self._clear_handles()
            self._owns_context = False
            if failures:
                raise RuntimeError("failed to shut down ROS gateway cleanly") from failures[0]

    @property
    def node(self) -> Any | None:
        """The running node, or None. The composition root attaches to this."""

        with self._lifecycle_lock:
            return self._node

    @property
    def stopped(self) -> bool:
        with self._request_lock:
            return self._stopped

    @contextmanager
    def dispatching(self) -> Any:
        """Hold the gate for one outbound request.

        Enter raises once `stop` has begun, so a request never starts against a
        node that is about to be destroyed. While any holder is inside, `stop`
        waits — that is the half a `stopped` flag alone cannot do.
        """

        with self._request_lock:
            if self._stopped:
                raise NodeDestroyedError("ROS gateway is stopping; new requests are refused")
            self._in_flight += 1
            self._drained.clear()
        try:
            yield
        finally:
            with self._request_lock:
                self._in_flight -= 1
                if self._in_flight == 0:
                    self._drained.set()

    def snapshot(self) -> RobotSnapshot:
        """Return observed state only; commands never mutate this value."""

        with self._observation_lock:
            return self._snapshot

    def last_detections(self) -> DetectionArrayResponse | None:
        """The newest accepted frame, or `None` before the first one arrives.

        A method, not a property, and for the same reason `snapshot` is one:
        the composition root hands this to `TelemetryBroadcaster` as the
        `detections_getter` callable. As a property `gateway.last_detections`
        read the cache **once, at import**, and passed `None` — the parameter's
        "no getter configured" sentinel — so the websocket reported
        `detections: null` for the life of the process while the callback ran
        30 times a second. Nothing raised, and no log said so.
        """

        with self._observation_lock:
            return self._last_detections

    def last_voice_intent(self) -> VoiceIntentResponse | None:
        """The newest accepted intent. A method for the reason above."""

        with self._observation_lock:
            return self._last_voice_intent

    def set_detection_sink(self, sink: Callable[[DetectionArrayResponse], None] | None) -> None:
        """Hand every accepted frame to `sink` as well as keeping the latest.

        The web plane needs more than the newest frame: a `detection_id` is a
        row address inside one frame and is replaced about every 34 ms, so a
        click that arrives later has nothing to name. What keeps the window is
        `application.detection_registry`; this is only the tap that feeds it,
        so the gateway does not have to know what is done with the frames.
        """

        with self._observation_lock:
            self._detection_sink = sink

    def _on_detections(self, message: Any) -> None:
        try:
            parsed = DetectionArrayResponse.from_ros(message)
        except ValidationError as exc:
            self._log_invalid("DetectionArray", exc)
            return
        with self._observation_lock:
            self._last_detections = parsed
            sink = self._detection_sink
        if sink is not None:
            # Outside the lock: this runs on the executor thread and the sink is
            # not ours. A slow one must not hold the observation lock that
            # `/api/detections` reads under.
            sink(parsed)

    def _on_voice_intent(self, message: Any) -> None:
        try:
            parsed = VoiceIntentResponse.from_ros(message)
        except ValidationError as exc:
            self._log_invalid("VoiceIntent", exc)
            return
        with self._observation_lock:
            self._last_voice_intent = parsed

    def _log_invalid(self, message_type: str, exc: ValidationError) -> None:
        node = self._node
        if node is not None:
            node.get_logger().error(f"invalid {message_type} dropped, cache unchanged: {exc}")

    def _clear_handles(self) -> None:
        self._node = None
        self._executor = None
        self._spin_thread = None
        with self._observation_lock:
            self._snapshot = RobotSnapshot(detail="ROS gateway is not started")
