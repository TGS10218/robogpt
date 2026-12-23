import asyncio
import threading
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.adapters.ros.gateway import (
    DETECTIONS_TOPIC,
    VOICE_INTENT_TOPIC,
    RosGateway,
    RosRuntime,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.api.telemetry import TelemetryBroadcaster
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot
from rokey_p2.schemas.grasp import absent_grasp
from rokey_p2.schemas.robot import DetectionArrayResponse, VoiceIntentResponse

SENSOR_QOS = object()  # stands in for the rclpy QoSProfile the real runtime builds


class Logger:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)


class Node:
    def __init__(self, name: str) -> None:
        self.name = name
        self.subscriptions: dict[str, Any] = {}
        self.destroyed = False
        self.logger = Logger()

    def create_subscription(self, message_type, topic: str, callback, depth: int) -> object:
        del message_type, depth
        self.subscriptions[topic] = callback
        return object()

    def get_logger(self) -> Logger:
        return self.logger

    def destroy_node(self) -> None:
        self.destroyed = True


class Executor:
    def __init__(self) -> None:
        self.node: Node | None = None
        self.stopped = threading.Event()

    def add_node(self, node: Node) -> None:
        self.node = node

    def spin(self) -> None:
        self.stopped.wait()

    def shutdown(self, *, timeout_sec: float) -> None:
        del timeout_sec
        self.stopped.set()

    def remove_node(self, node: Node) -> None:
        assert node is self.node


class RuntimeHarness:
    def __init__(self) -> None:
        self.initialized = False
        self.shutdown_calls = 0
        self.node: Node | None = None
        self.executor: Executor | None = None

    def runtime(self) -> RosRuntime:
        def init() -> None:
            self.initialized = True

        def shutdown() -> None:
            self.shutdown_calls += 1
            self.initialized = False

        def node_factory(name: str) -> Node:
            self.node = Node(name)
            return self.node

        def executor_factory() -> Executor:
            self.executor = Executor()
            return self.executor

        return RosRuntime(
            init=init,
            shutdown=shutdown,
            ok=lambda: self.initialized,
            node_factory=node_factory,
            executor_factory=executor_factory,
            detection_array_type=object,
            voice_intent_type=object,
            detections_qos=SENSOR_QOS,
        )


def web_app(*, lifespan=None):
    """Wire the fake robot providers; the ROS gateway is observation-only."""

    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(observed=connected_snapshot()),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=False, token=None)
    return create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=False, token=None, operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret=None),
        lifespan=lifespan,
    )


def header() -> SimpleNamespace:
    return SimpleNamespace(
        stamp=SimpleNamespace(sec=12, nanosec=34),
        frame_id="camera_color_optical_frame",
    )


def detection_array(*, label: str = "hammer", confidence: float = 0.91) -> SimpleNamespace:
    return SimpleNamespace(
        header=header(),
        source_model="yolo11",
        model_version="tools-v1",
        detections=[
            SimpleNamespace(
                detection_id="det-hammer-1",
                label=label,
                confidence=confidence,
                x=0.1,
                y=0.2,
                width=0.3,
                height=0.4,
                has_position=True,
                position=SimpleNamespace(x=0.5, y=0.6, z=0.7),
            )
        ],
    )


def voice_intent(*, confidence: float = 0.95) -> SimpleNamespace:
    return SimpleNamespace(
        header=header(),
        transcript_id="tr-1",
        transcript="망치 가져와",
        action="pick",
        slot_names=["target"],
        slot_values=["hammer"],
        confidence=confidence,
        status="accepted",
    )


def connected_snapshot() -> RobotSnapshot:
    return RobotSnapshot(
        link=RobotLinkStatus.CONNECTED,
        motion=RobotMotionStatus.IDLE,
        revision=1,
    )


def test_ros_message_schemas_map_detection_and_voice_intent_one_to_one() -> None:
    array = DetectionArrayResponse.from_ros(detection_array())
    intent = VoiceIntentResponse.from_ros(voice_intent())

    first = array.model_dump()["detections"][0]
    assert first["detection_id"] == "det-hammer-1"
    assert first["position"]["z"] == 0.7
    assert intent.model_dump()["slot_values"] == ("hammer",)


def test_detection_array_rejects_duplicate_detection_ids() -> None:
    message = detection_array()
    duplicate = SimpleNamespace(**vars(message.detections[0]))
    message.detections = [message.detections[0], duplicate]

    with pytest.raises(ValidationError) as caught:
        DetectionArrayResponse.from_ros(message)

    assert "unique" in str(caught.value)


def test_voice_intent_rejects_mismatched_slot_lengths() -> None:
    message = voice_intent()
    message.slot_values = ["hammer", "extra"]

    with pytest.raises(ValidationError) as caught:
        VoiceIntentResponse.from_ros(message)

    assert "same length" in str(caught.value)


def test_gateway_subscribes_to_observation_topics_only() -> None:
    harness = RuntimeHarness()
    gateway = RosGateway(runtime=harness.runtime())
    gateway.start()
    try:
        assert harness.node is not None
        assert set(harness.node.subscriptions) == {DETECTIONS_TOPIC, VOICE_INTENT_TOPIC}
    finally:
        gateway.stop()


def test_subscription_callbacks_update_the_observation_cache() -> None:
    harness = RuntimeHarness()
    gateway = RosGateway(runtime=harness.runtime())
    gateway.start()
    try:
        assert harness.node is not None
        harness.node.subscriptions[DETECTIONS_TOPIC](detection_array())
        harness.node.subscriptions[VOICE_INTENT_TOPIC](voice_intent())

        detections = gateway.last_detections()
        intent = gateway.last_voice_intent()
        assert detections is not None and detections.detections[0].label == "hammer"
        assert intent is not None and intent.action == "pick"
    finally:
        gateway.stop()


def test_invalid_payload_is_logged_and_leaves_the_cache_untouched() -> None:
    harness = RuntimeHarness()
    gateway = RosGateway(runtime=harness.runtime())
    gateway.start()
    try:
        assert harness.node is not None
        harness.node.subscriptions[DETECTIONS_TOPIC](detection_array())
        good = gateway.last_detections()

        harness.node.subscriptions[DETECTIONS_TOPIC](detection_array(confidence=1.5))

        assert gateway.last_detections() is good
        assert harness.node.logger.errors
        assert "DetectionArray" in harness.node.logger.errors[0]
        assert "dropped, cache unchanged" in harness.node.logger.errors[0]
    finally:
        gateway.stop()


@pytest.mark.parametrize(
    ("field", "value"),
    (("source_model", ""), ("model_version", "")),
)
def test_empty_trace_fields_are_dropped_and_logged(field: str, value: str) -> None:
    """The #57 hole: ROS defaults are empty strings, Pydantic min_length=1."""

    harness = RuntimeHarness()
    gateway = RosGateway(runtime=harness.runtime())
    gateway.start()
    try:
        assert harness.node is not None
        harness.node.subscriptions[DETECTIONS_TOPIC](detection_array())
        good = gateway.last_detections()

        message = detection_array()
        setattr(message, field, value)
        harness.node.subscriptions[DETECTIONS_TOPIC](message)

        assert gateway.last_detections() is good
        assert harness.node.logger.errors
        log = harness.node.logger.errors[0]
        assert "DetectionArray" in log
        assert "dropped, cache unchanged" in log
        assert field in log
    finally:
        gateway.stop()


def test_snapshot_reports_disconnected_until_robot_telemetry_exists() -> None:
    harness = RuntimeHarness()
    gateway = RosGateway(runtime=harness.runtime())
    gateway.start()
    try:
        snapshot = gateway.snapshot()
        assert snapshot.link is RobotLinkStatus.DISCONNECTED
        assert snapshot.motion is RobotMotionStatus.UNKNOWN
    finally:
        gateway.stop()

    assert gateway.snapshot().detail == "ROS gateway is not started"


def test_gateway_does_not_implement_the_robot_write_ports() -> None:
    """ADR 0002 decisions 2, 4 and 9 must land before this adapter may command."""

    gateway = RosGateway(runtime=RuntimeHarness().runtime())
    assert not hasattr(gateway, "execute")
    assert not hasattr(gateway, "emergency_stop")


def test_gateway_lifespan_runs_executor_and_shutdown_callback_in_order() -> None:
    harness = RuntimeHarness()
    events: list[str] = []

    async def safe_stop() -> object:
        assert harness.initialized is True
        events.append("safe_stop")
        return object()

    gateway = RosGateway(runtime=harness.runtime(), shutdown_callback=safe_stop)
    with TestClient(web_app(lifespan=gateway.lifespan)) as web:
        assert web.get("/api/health").status_code == 200
        assert harness.initialized is True

    assert events == ["safe_stop"]
    assert harness.shutdown_calls == 1
    assert harness.node is not None and harness.node.destroyed is True


def test_command_request_schema_accepts_allowlisted_kinds() -> None:
    response = TestClient(web_app()).post(
        "/api/robot/commands",
        json={"command_id": "cmd-1", "kind": "jog", "axis": "x", "distance": 1.5},
    )

    assert response.status_code == 200
    assert response.json()["command_id"] == "cmd-1"


def test_command_request_schema_rejects_unlisted_kind_with_422() -> None:
    response = TestClient(web_app()).post(
        "/api/robot/commands",
        json={"command_id": "cmd-bad", "kind": "roll_dice"},
    )

    assert response.status_code == 422


def test_telemetry_reports_detections_that_arrive_after_the_app_is_wired() -> None:
    """The composition root's order: wire the getter first, observe second.

    `main_ros.build_app` passes `gateway.last_detections` to
    `TelemetryBroadcaster` at **import**, long before ROS delivers anything.
    While that was a property the argument was the cache's value at that
    moment — `None` — which is also the parameter's "no detections source"
    sentinel, so every later frame was sampled by nobody and the websocket
    pushed `detections: null` for the life of the process. Feeding the gateway
    *after* wiring is the whole point of this test: assert it before, and it
    passes against the defect.
    """

    harness = RuntimeHarness()
    gateway = RosGateway(runtime=harness.runtime())
    gateway.start()
    try:
        state = RuntimeStateStore()
        broadcaster = TelemetryBroadcaster(
            state=state,
            control=RobotControlService(
                runtime=state,
                robot=FakeRobotControl(observed=connected_snapshot()),
                policy=RobotControlPolicy(),
            ),
            detections_getter=gateway.last_detections,
        )

        assert asyncio.run(broadcaster.next_message()).detections is None

        assert harness.node is not None
        harness.node.subscriptions[DETECTIONS_TOPIC](detection_array())

        message = asyncio.run(broadcaster.next_message())
        assert message.detections is not None
        assert message.detections.detections[0].label == "hammer"
    finally:
        gateway.stop()


def test_a_getter_that_is_not_callable_is_refused() -> None:
    """The sentinel collision, caught at construction rather than at 30 Hz."""

    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(observed=connected_snapshot()),
        policy=RobotControlPolicy(),
    )
    with pytest.raises(TypeError):
        TelemetryBroadcaster(
            state=state,
            control=control,
            detections_getter=DetectionArrayResponse.from_ros(detection_array()),
        )
    with pytest.raises(TypeError):
        TelemetryBroadcaster(
            state=state,
            control=control,
            grasp_getter=absent_grasp(),
        )
