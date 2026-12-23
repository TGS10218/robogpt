"""T-SAFE 스모크. 구현을 고치지 않는다. 실기·집힘 주장 없음.

마스터 PC에 소프트웨어를 올린 뒤 게이트가 살아 있는지 1분 안에 본다.
live API·로봇에 붙지 않는다 — 같은 네 칸을 TestClient로 닫는다.

1. GET /api/robot 이 200 이고 robot_state == 1 (STANDBY)
2. 기본 0.5 s(2 Hz) WS 프레임이 스키마에 맞고 간격이 그 근처
3. emergency_stop 200
4. 스냅샷 공급을 끊으면 home 503 telemetry_stale, estop 은 통과
"""

from __future__ import annotations

import time

from harness import Clock, LinkBackedRobot, assert_payload, make_client
from test_ros_robot_adapter import (
    STALE_AFTER_S,
    FakeSnapshotMessage,
    FakeStamp,
    attached_link,
    snapshot_callback,
)

from rokey_p2.adapters.fake import FakeRobotControl
from rokey_p2.adapters.ros.pick_and_place import STATE_STANDBY
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot

TELEMETRY_HZ = 2.0
INTERVAL_S = 1.0 / TELEMETRY_HZ


def _standby() -> FakeRobotControl:
    return FakeRobotControl(
        observed=RobotSnapshot(
            link=RobotLinkStatus.CONNECTED,
            motion=RobotMotionStatus.IDLE,
            robot_state=STATE_STANDBY,
            revision=1,
        )
    )


def test_get_robot_reports_standby_when_servos_are_on() -> None:
    web = make_client(robot=_standby())
    with web:
        reply = web.get("/api/robot")
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["link"] == "connected"
    assert body["robot_state"] == STATE_STANDBY
    assert body["motion"] == "idle"


def test_ws_telemetry_is_two_hertz_and_schema_valid() -> None:
    web = make_client(robot=_standby(), telemetry_interval_seconds=INTERVAL_S)
    stamps: list[float] = []
    with web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            for _ in range(3):
                frame = socket.receive_json()
                assert_payload(frame)
                assert frame["robot"]["link"] == "connected"
                assert frame["robot"]["robot_state"] == STATE_STANDBY
                stamps.append(time.monotonic())
    gaps = [stamps[i] - stamps[i - 1] for i in range(1, len(stamps))]
    assert gaps, "need two intervals"
    for gap in gaps:
        assert 0.35 <= gap <= 0.80, gap


def test_emergency_stop_returns_200() -> None:
    web = make_client(robot=_standby())
    with web:
        reply = web.post(
            "/api/robot/commands",
            json={"command_id": "tsafe-estop", "kind": "emergency_stop"},
        )
    assert reply.status_code == 200, reply.text
    assert reply.json()["command_id"] == "tsafe-estop"


def test_stale_feed_blocks_home_with_503_and_keeps_estop() -> None:
    clock = Clock()
    link, node = attached_link(clock=clock)
    snapshot_callback(node)(
        FakeSnapshotMessage(link="connected", observed_at=FakeStamp(1000, 0), revision=2)
    )
    robot = LinkBackedRobot(link=link)
    web = make_client(robot=robot)
    with web:
        clock.now = STALE_AFTER_S - 0.1
        live = web.get("/api/robot")
        assert live.status_code == 200
        assert live.json()["link"] == "connected"
        clock.now = STALE_AFTER_S + 0.1
        blocked = web.post(
            "/api/robot/commands",
            json={"command_id": "tsafe-home", "kind": "home"},
        )
        estop = web.post(
            "/api/robot/commands",
            json={"command_id": "tsafe-estop-stale", "kind": "emergency_stop"},
        )
        stale_snap = web.get("/api/robot")
    assert blocked.status_code == 503
    assert blocked.json()["code"] == "telemetry_stale"
    assert estop.status_code == 200, estop.text
    assert stale_snap.status_code == 200
    assert stale_snap.json()["link"] == "stale"
