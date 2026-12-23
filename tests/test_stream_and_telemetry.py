"""Stream cookie issuance and the telemetry WebSocket contract."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import HEADER, VIEW_HEADER, OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import COOKIE_NAME, StreamSessionIssuer
from rokey_p2.api.telemetry import (
    TELEMETRY_HZ,
    TELEMETRY_INTERVAL_SECONDS,
    TelemetryBroadcaster,
    TelemetryDetection,
    TelemetryMessage,
)
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot
from rokey_p2.schemas.grasp import GraspChosenView, GraspObservationMessage
from rokey_p2.schemas.robot import (
    DetectionArrayResponse,
    DetectionResponse,
    HeaderResponse,
    PointResponse,
    TimeResponse,
)

OPERATOR = {HEADER: "secret"}
VIEW = {VIEW_HEADER: "view"}


def build(
    *,
    auth_enabled: bool = False,
    issuer: StreamSessionIssuer | None = None,
    detections_getter=None,
    grasp_getter=None,
    robot: FakeRobotControl | None = None,
) -> tuple[TestClient, RuntimeStateStore]:
    state = RuntimeStateStore()
    adapter = (
        robot
        if robot is not None
        else FakeRobotControl(
            observed=RobotSnapshot(
                link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE, revision=1
            )
        )
    )
    control = RobotControlService(
        runtime=state,
        robot=adapter,
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=auth_enabled, token="secret")
    app = create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(
            enabled=auth_enabled, token="view", operator=authenticator
        ),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=issuer
        or StreamSessionIssuer(secret="stream-secret", clock=lambda: 1_000.0),
        telemetry_interval_seconds=0.01,
        detections_getter=detections_getter,
        grasp_getter=grasp_getter,
    )
    return TestClient(app), state


def cookie_value(header: str) -> str:
    return header.split(";", 1)[0].split("=", 1)[1]


def test_stream_session_sets_a_scoped_httponly_strict_cookie() -> None:
    issuer = StreamSessionIssuer(secret="stream-secret", clock=lambda: 1_000.0)
    web, _ = build(auth_enabled=True, issuer=issuer)
    with web:
        assert web.post("/api/stream-session").status_code == 401
        assert web.post("/api/stream-session", headers=VIEW).status_code == 401
        response = web.post("/api/stream-session", headers=OPERATOR)
        health = web.get("/api/health")

    assert response.status_code == 200
    header = response.headers["set-cookie"]
    attributes = header.lower()
    assert header.startswith(f"{COOKIE_NAME}=")
    for attribute in ("httponly", "path=/stream", "samesite=strict", "max-age=300", "secure"):
        assert attribute in attributes, header
    assert issuer.verify(cookie_value(header)) is True
    assert response.json() == {
        "ok": True,
        "cookie": COOKIE_NAME,
        "expires_at": "1970-01-01T00:21:40Z",
        "max_age_seconds": 300,
    }
    assert "cookie" not in health.request.headers


def test_stream_cookie_secure_flag_follows_configuration() -> None:
    web, _ = build(issuer=StreamSessionIssuer(secret="stream-secret", secure=False))
    with web:
        header = web.post("/api/stream-session").headers["set-cookie"]
        stream = web.get("/stream/anything")
        api = web.get("/api/health")
    assert "secure" not in header.lower()
    assert "samesite=strict" in header.lower()
    # Path=/stream: the browser sends the cookie to the stream plane only.
    assert COOKIE_NAME in stream.request.headers.get("cookie", "")
    assert "cookie" not in api.request.headers


def test_stream_session_without_secret_is_503_unconfigured() -> None:
    web, _ = build(issuer=StreamSessionIssuer(secret=None))
    with web:
        response = web.post("/api/stream-session")
    assert response.status_code == 503
    assert response.json()["auth"] == "unconfigured"


def test_stream_cookie_verification_rejects_tampering_expiry_and_garbage() -> None:
    now = [1_000.0]
    issuer = StreamSessionIssuer(secret="stream-secret", max_age_seconds=60, clock=lambda: now[0])
    session = issuer.issue()

    assert issuer.verify(session.value) is True
    expires, nonce, signature = session.value.split(".")
    assert issuer.verify(f"{int(expires) + 1}.{nonce}.{signature}") is False
    flipped = "0" if signature[-1] != "0" else "1"
    assert issuer.verify(f"{expires}.{nonce}.{signature[:-1]}{flipped}") is False
    assert issuer.verify("garbage") is False
    assert issuer.verify("") is False
    assert issuer.verify(f"\u00b2{expires[1:]}.{nonce}.{signature}") is False
    assert issuer.verify(f"{expires}.{nonce}.\udcff{signature[1:]}") is False
    assert StreamSessionIssuer(secret="other", clock=lambda: now[0]).verify(session.value) is False

    now[0] = 1_000.0 + 60
    assert issuer.verify(session.value) is False


def test_telemetry_pushes_observed_state_with_a_monotonic_revision() -> None:
    web, state = build()
    with web:
        asyncio.run(state.mark_running(task_id="task-9", step=2))
        with web.websocket_connect("/api/ws/telemetry") as socket:
            messages = [socket.receive_json() for _ in range(3)]

    revisions = [message["revision"] for message in messages]
    assert revisions == sorted(revisions)
    assert len(set(revisions)) == 3
    assert revisions[0] >= 1
    assert messages[0]["runtime"]["status"] == "running"
    assert messages[0]["runtime"]["task_id"] == "task-9"
    assert messages[0]["runtime"]["revision"] == 1
    assert messages[0]["robot"]["link"] == "connected"
    assert messages[0]["robot"]["motion"] == "idle"
    assert messages[0]["detections"] is None
    grasp = messages[0]["grasp"]
    assert grasp["status"] == "absent"
    assert grasp["chosen"] is None
    assert "pose" not in grasp


def test_telemetry_requires_the_view_or_operator_token_when_auth_is_enabled() -> None:
    web, _ = build(auth_enabled=True)
    with web:
        # A browser cannot put the token on the handshake (#92), so the socket is
        # accepted and the first frame must carry it. No token, or the wrong one,
        # is closed with 1008 before anything is pushed.
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth"})
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == 1008
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "view_token": "wrong"})
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == 1008
        with web.websocket_connect("/api/ws/telemetry", headers=VIEW) as socket:
            assert socket.receive_json()["revision"] >= 1
        with web.websocket_connect("/api/ws/telemetry", headers=OPERATOR) as socket:
            assert socket.receive_json()["revision"] >= 1


def test_telemetry_accepts_the_token_in_the_first_frame_when_headers_are_impossible() -> None:
    web, _ = build(auth_enabled=True)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "view_token": "view"})
            assert socket.receive_json()["revision"] >= 1
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "operator_token": "secret"})
            assert socket.receive_json()["revision"] >= 1


def test_telemetry_first_frame_must_be_the_auth_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    import rokey_p2.api.app as app_module

    monkeypatch.setattr(app_module, "AUTH_FRAME_TIMEOUT_SECONDS", 0.05)
    web, _ = build(auth_enabled=True)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "ping", "view_token": "view"})
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == 1008
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_text("not json")
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == 1008
        with web.websocket_connect("/api/ws/telemetry") as socket:
            # Silence: nothing is pushed and the socket closes once the grace is spent.
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == 1008


def test_telemetry_ignores_an_auth_frame_when_auth_is_disabled() -> None:
    web, _ = build()
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "view_token": "anything"})
            assert socket.receive_json()["revision"] >= 1


def test_telemetry_closes_1008_on_forbidden_bridge_ops_and_does_not_command() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE, revision=1
        )
    )
    web, _ = build(robot=robot)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            first = socket.receive_json()
            assert "op" not in first
            socket.send_json({"hello": 1})
            second = socket.receive_json()
            assert second["revision"] >= first["revision"]
            socket.send_json({"op": "advertise", "topic": "/rokey/robot/command"})
            with pytest.raises(WebSocketDisconnect) as refused:
                while True:
                    socket.receive_json()
            assert refused.value.code == 1008
    assert robot.commands == []


def test_telemetry_closes_1008_on_call_service_client_frame() -> None:
    web, _ = build()
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.receive_json()
            socket.send_json({"op": "call_service", "service": "/rokey/task/execute_motion_stage"})
            with pytest.raises(WebSocketDisconnect) as refused:
                while True:
                    socket.receive_json()
            assert refused.value.code == 1008


def test_telemetry_auth_frame_cannot_smuggle_forbidden_ops() -> None:
    web, _ = build(auth_enabled=True)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "view_token": "view", "op": "advertise"})
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == 1008


def _observed_array(*, has_position: bool) -> DetectionArrayResponse:
    return DetectionArrayResponse(
        header=HeaderResponse(
            stamp=TimeResponse(sec=12, nanosec=34),
            frame_id="camera_color_optical_frame",
        ),
        source_model="yolo26n",
        model_version="deadbeef0123+onnx",
        detections=(
            DetectionResponse(
                detection_id="12.000000034:0",
                label="hammer",
                confidence=0.91,
                x=0.1,
                y=0.2,
                width=0.3,
                height=0.4,
                has_position=has_position,
                position=PointResponse(x=0.5, y=0.6, z=0.7),
            ),
        ),
    )


def test_telemetry_detections_are_null_when_nothing_has_been_observed() -> None:
    web, _ = build()
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()
    assert payload["detections"] is None


def test_telemetry_forwards_cached_detections_without_guessing_position() -> None:
    web, _ = build(detections_getter=lambda: _observed_array(has_position=False))
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()

    observed = payload["detections"]
    assert observed["source_model"] == "yolo26n"
    assert observed["model_version"] == "deadbeef0123+onnx"
    assert observed["header"]["stamp"] == {"sec": 12, "nanosec": 34}
    item = observed["detections"][0]
    assert item["label"] == "hammer"
    assert item["has_position"] is False
    assert "position" not in item


def test_telemetry_includes_position_only_when_has_position_is_true() -> None:
    web, _ = build(detections_getter=lambda: _observed_array(has_position=True))
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()

    item = payload["detections"]["detections"][0]
    assert item["has_position"] is True
    assert item["position"] == {"x": 0.5, "y": 0.6, "z": 0.7}


def test_telemetry_empty_detection_array_is_an_observation_not_null() -> None:
    empty = DetectionArrayResponse(
        header=HeaderResponse(
            stamp=TimeResponse(sec=1, nanosec=0),
            frame_id="camera_color_optical_frame",
        ),
        source_model="yolo26n",
        model_version="deadbeef0123+onnx",
        detections=(),
    )
    web, _ = build(detections_getter=lambda: empty)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()

    assert payload["detections"]["detections"] == []
    assert payload["detections"]["source_model"] == "yolo26n"
    assert payload["runtime"]["task_id"] is None
    assert payload["runtime"]["step"] is None


def test_telemetry_detection_rejects_has_position_without_a_point() -> None:
    with pytest.raises(ValidationError):
        TelemetryDetection(
            detection_id="12.000000034:0",
            label="hammer",
            confidence=0.91,
            x=0.1,
            y=0.2,
            width=0.3,
            height=0.4,
            has_position=True,
            position=None,
        )


def test_telemetry_detection_keeps_detection_response_field_constraints() -> None:
    """A cached DetectionResponse must construct a TelemetryDetection.

    If one side relaxes a bound (width ``gt`` → ``ge``) the gateway cache still
    accepts the row and ``next_message()`` raises, which kills every telemetry
    WS client until the cache is replaced. Compare ``model_fields`` metadata so
    a one-sided Field edit fails here instead of on a live socket.
    """
    observed = DetectionResponse.model_fields
    telem = TelemetryDetection.model_fields
    assert set(observed) == set(telem)
    for name, source in observed.items():
        if name == "position":
            # Intentionally different: DetectionResponse keeps a required Point
            # (ROS 1:1). TelemetryDetection makes it optional and omits the key
            # when has_position is false, so clients cannot treat 0,0,0 as a
            # measured pose. Do not fold this field into the constraint loop.
            continue
        copied = telem[name]
        assert copied.annotation == source.annotation, name
        assert copied.metadata == source.metadata, name


def test_telemetry_grasp_defaults_to_an_absent_object() -> None:
    web, _ = build()
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()
    grasp = payload["grasp"]
    assert grasp["status"] == "absent"
    assert grasp["chosen"] is None
    assert grasp["force_n"] is None
    assert "pose" not in grasp
    assert "pose" not in payload


def test_telemetry_grasp_getter_is_copied_into_the_envelope() -> None:
    chosen = GraspChosenView(
        detection_id="17.000000005:0",
        label="hammer",
        strategy="pca",
        width_m=0.032,
        quality=0.9,
        semantic_part="handle",
    )
    observation = GraspObservationMessage(
        status="ready",
        attempt=1,
        attempt_budget=2,
        force_n=20.0,
        last_error_code="",
        last_error_message="",
        chosen=chosen,
    )
    web, _ = build(grasp_getter=lambda: observation)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()
    wire = payload["grasp"]["chosen"]
    assert wire["width_m"] == 0.032
    assert wire["semantic_part"] == "handle"
    assert "pose" not in wire
    assert "position_m" not in wire


def test_grasp_observation_rejects_pose_extra() -> None:
    with pytest.raises(ValidationError):
        GraspObservationMessage(
            status="absent",
            attempt=0,
            attempt_budget=0,
            force_n=None,
            last_error_code="",
            last_error_message="",
            chosen=None,
            pose={"x": 1},
        )


def test_telemetry_default_cadence_is_two_hertz() -> None:
    assert TELEMETRY_INTERVAL_SECONDS == 0.5
    assert TELEMETRY_HZ == 2
    assert abs(1 / TELEMETRY_INTERVAL_SECONDS - TELEMETRY_HZ) < 1e-9

    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(
            observed=RobotSnapshot(
                link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE, revision=1
            )
        ),
        policy=RobotControlPolicy(),
    )
    broadcaster = TelemetryBroadcaster(state=state, control=control)
    assert broadcaster._interval == TELEMETRY_INTERVAL_SECONDS

    payload = asyncio.run(broadcaster.next_message()).as_json()
    assert payload["revision"] == 1
    assert "runtime" in payload
    assert "robot" in payload
    assert "type" not in payload
    assert "op" not in payload
    assert set(payload) <= {"revision", "runtime", "robot", "detections", "grasp"}


def test_telemetry_ws_carries_stale_link_on_the_snapshot() -> None:
    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(
            observed=RobotSnapshot(
                link=RobotLinkStatus.STALE, motion=RobotMotionStatus.IDLE, revision=4
            )
        ),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=False, token="secret")
    app = create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=False, token="view", operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret", clock=lambda: 1_000.0),
        telemetry_interval_seconds=0.01,
    )
    web = TestClient(app)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            payload = socket.receive_json()
    assert payload["robot"]["link"] == "stale"
    TelemetryMessage.model_validate(payload)
