"""하드웨어 없는 끝단 왕복. 구현을 고치지 않는다. 실기·집힘 주장 없음.

1. mock WS 프레임 ↔ shared/bridge.schema.json
2. 텔레메트리 공급 중단 → HTTP 503 telemetry_stale
3. 프론트 잠금은 vitest 재실행으로 관측 (이 파일이 web/ 를 패치하지 않음)
"""

from __future__ import annotations

import json

from harness import (
    BRIDGE_SCHEMA,
    ROOT,
    Clock,
    LinkBackedRobot,
    assert_payload,
    make_client,
)
from jsonschema_lite import SchemaError, validate
from test_ros_robot_adapter import (
    STALE_AFTER_S,
    FakeSnapshotMessage,
    FakeStamp,
    attached_link,
    snapshot_callback,
)

from rokey_p2.adapters.fake import FakeRobotControl
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot


def _connected_fake() -> FakeRobotControl:
    return FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE, revision=1
        )
    )


def test_bridge_schema_file_is_the_named_contract() -> None:
    assert (ROOT / "shared" / "bridge.schema.json").is_file()
    assert BRIDGE_SCHEMA["$id"].endswith("bridge.schema.json")
    dumped = json.dumps(BRIDGE_SCHEMA)
    assert '"op"' not in dumped
    assert "TelemetryPayload" in dumped


def test_mock_ws_connected_frame_conforms_to_bridge_schema() -> None:
    web = make_client(robot=_connected_fake())
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            frame = socket.receive_json()
    assert_payload(frame)
    assert frame["revision"] >= 1
    assert frame["runtime"]["status"] == "idle"
    assert frame["robot"]["link"] == "connected"
    assert "grasp" in frame


def test_mock_ws_stale_frame_conforms_to_bridge_schema() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.STALE, motion=RobotMotionStatus.IDLE, revision=4
        )
    )
    web = make_client(robot=robot)
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            frame = socket.receive_json()
    assert_payload(frame)
    assert frame["robot"]["link"] == "stale"


def test_auth_frame_matches_bridge_schema_and_is_not_a_server_payload() -> None:
    auth = {"type": "auth", "view_token": "view"}
    validate(auth, BRIDGE_SCHEMA)
    try:
        validate(auth, BRIDGE_SCHEMA["$defs"]["TelemetryPayload"], root=BRIDGE_SCHEMA)
    except SchemaError:
        return
    raise AssertionError("auth frame must not also be a TelemetryPayload")


def test_rosbridge_op_frame_is_rejected_by_bridge_schema() -> None:
    try:
        validate({"op": "subscribe", "topic": "/joint_states"}, BRIDGE_SCHEMA)
    except SchemaError:
        return
    raise AssertionError("rosbridge op must not validate")


def test_stopping_ros_snapshot_feed_returns_http_503_telemetry_stale() -> None:
    clock = Clock()
    link, node = attached_link(clock=clock)
    deliver = snapshot_callback(node)
    deliver(FakeSnapshotMessage(link="connected", observed_at=FakeStamp(1000, 0), revision=2))
    robot = LinkBackedRobot(link=link)
    web = make_client(robot=robot)
    body = {"command_id": "loop-home-1", "kind": "home"}
    with web:
        clock.now = STALE_AFTER_S - 0.1
        live = web.post("/api/robot/commands", json=body)
        assert live.status_code == 200, live.text
        assert robot.commands[-1].kind.value == "home"
        clock.now = STALE_AFTER_S + 0.1
        stale = web.post("/api/robot/commands", json={"command_id": "loop-home-2", "kind": "home"})
        estop = web.post(
            "/api/robot/commands",
            json={"command_id": "loop-estop-1", "kind": "emergency_stop"},
        )
        with web.websocket_connect("/api/ws/telemetry") as socket:
            frame = socket.receive_json()
    assert stale.status_code == 503
    assert stale.json()["ok"] is False
    assert stale.json()["code"] == "telemetry_stale"
    assert estop.status_code == 200, estop.text
    assert_payload(frame)
    assert frame["robot"]["link"] == "stale"
    assert robot.commands[-1].kind.value == "emergency_stop"
    assert [item.kind.value for item in robot.commands].count("home") == 1


def test_fake_stale_snapshot_also_503_on_stop_but_not_estop() -> None:
    robot = FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.STALE, motion=RobotMotionStatus.IDLE, revision=1
        )
    )
    web = make_client(robot=robot)
    with web:
        stop = web.post("/api/robot/commands", json={"command_id": "s1", "kind": "stop"})
        jog = web.post(
            "/api/robot/commands",
            json={"command_id": "j1", "kind": "jog", "axis": "x", "distance": 1.0},
        )
        estop = web.post("/api/robot/commands", json={"command_id": "e1", "kind": "emergency_stop"})
    assert stop.status_code == 503 and stop.json()["code"] == "telemetry_stale"
    assert jog.status_code == 503 and jog.json()["code"] == "telemetry_stale"
    assert estop.status_code == 200
    assert robot.commands[-1].kind.value == "emergency_stop"
