"""Mock telemetry server matches the shared bridge contract."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from mock_telemetry_server import (  # noqa: E402
    COLOR_SLUG,
    WS_POLICY_VIOLATION,
    MockSettings,
    build_payload,
    create_mock_app,
    load_schema,
    mjpeg_part,
    normalize_scenario,
    validate_against_def,
)

SCHEMA = load_schema()


def test_check_bridge_contract_script() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ci" / "check_bridge_contract.py")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout


@pytest.mark.parametrize("scenario", ["connected", "stale", "estop"])
def test_payload_matches_schema(scenario: str) -> None:
    payload = build_payload(normalize_scenario(scenario), 1, 0)
    validate_against_def(SCHEMA, "TelemetryPayload", payload)
    assert payload["robot"]["link"] != "ok"
    assert "ok" not in json.dumps(SCHEMA["$defs"]["RobotSnapshot"]["properties"]["link"])


def test_ok_alias_is_connected_not_link_ok() -> None:
    assert normalize_scenario("ok") == "connected"
    payload = build_payload("connected", 1, 4)
    assert payload["robot"]["link"] == "connected"
    assert payload["robot"]["motion"] == "moving"


def test_auth_failure_closes_1008() -> None:
    app = create_mock_app(MockSettings(auth_enabled=True, interval_seconds=0.01))
    with TestClient(app) as web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "view_token": "wrong"})
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
            assert refused.value.code == WS_POLICY_VIOLATION


def test_auth_frame_then_2hz_shape() -> None:
    app = create_mock_app(
        MockSettings(scenario="connected", auth_enabled=True, interval_seconds=0.01)
    )
    with TestClient(app) as web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.send_json({"type": "auth", "view_token": "view"})
            first = socket.receive_json()
            second = socket.receive_json()
    validate_against_def(SCHEMA, "TelemetryPayload", first)
    validate_against_def(SCHEMA, "TelemetryPayload", second)
    assert first["revision"] == 1
    assert second["revision"] == 2
    assert first["robot"]["link"] == "connected"
    assert "runtime" in first and "robot" in first


def test_forbidden_client_ops_close_1008() -> None:
    app = create_mock_app(MockSettings(auth_enabled=False, interval_seconds=0.01))
    with TestClient(app) as web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            socket.receive_json()
            socket.send_json({"op": "publish", "topic": "/cmd"})
            with pytest.raises(WebSocketDisconnect) as refused:
                while True:
                    socket.receive_json()
            assert refused.value.code == WS_POLICY_VIOLATION


def test_stale_and_estop_scenarios() -> None:
    stale_app = create_mock_app(
        MockSettings(scenario="stale", auth_enabled=False, interval_seconds=0.01)
    )
    estop_app = create_mock_app(
        MockSettings(scenario="estop", auth_enabled=False, interval_seconds=0.01)
    )
    with TestClient(stale_app) as web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            message = socket.receive_json()
    assert message["robot"]["link"] == "stale"
    with TestClient(estop_app) as web:
        with web.websocket_connect("/api/ws/telemetry") as socket:
            message = socket.receive_json()
    assert message["runtime"]["status"] == "failed"
    assert message["robot"]["motion"] == "stopped"


def test_mjpeg_dummy_frame_and_no_query_ticket() -> None:
    app = create_mock_app(MockSettings(auth_enabled=False, mjpeg_max_frames=1))
    with TestClient(app) as web:
        forbidden = web.get(f"/stream/{COLOR_SLUG}?ticket=no")
        missing = web.get("/stream/not-a-topic")
        ok = web.get(f"/stream/{COLOR_SLUG}")
    assert forbidden.status_code == 400
    assert missing.status_code == 404
    assert ok.status_code == 200
    assert "multipart/x-mixed-replace" in ok.headers["content-type"]
    assert ok.content.startswith(mjpeg_part(b"")[:12]) or b"\xff\xd8" in ok.content
