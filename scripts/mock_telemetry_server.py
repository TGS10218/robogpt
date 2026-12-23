#!/usr/bin/env python3
"""FE mock: 2 Hz TelemetryPayload + 1 fps MJPEG. Not the real control plane.

Usage:
  python scripts/mock_telemetry_server.py --scenario connected
  python scripts/mock_telemetry_server.py --scenario stale
  python scripts/mock_telemetry_server.py --scenario estop

`link` is never `ok`. Nominal is `connected` (shared/types.ts ROBOT_LINK_STATUSES).
Query-string tickets are rejected. Auth is header or first `{"type":"auth"}`.
Bad auth closes 1008. After auth, rosbridge-shaped client frames close 1008.
Disconnect does not simulate hardware E-Stop.
"""

from __future__ import annotations

import argparse
import asyncio
import hmac
import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.websockets import WebSocketState

ROOT = Path(__file__).resolve().parents[1]
_SRC = ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from rokey_p2.api.bridge_ops import (  # noqa: E402
    payload_carries_forbidden_bridge_ops,
    websocket_json_payload,
)

SCHEMA_PATH = ROOT / "shared" / "bridge.schema.json"
_SCHEMA: dict[str, Any] | None = None
WS_POLICY_VIOLATION = 1008
AUTH_TIMEOUT_SECONDS = 5.0
INTERVAL_SECONDS = 0.5
MJPEG_INTERVAL_SECONDS = 1.0
VIEW_HEADER = "x-view-token"
OPERATOR_HEADER = "x-operator-token"
COLOR_SLUG = "camera.camera.color.image_raw.compressed"
BOUNDARY = "rokeyframe"
MJPEG_TYPE = f"multipart/x-mixed-replace; boundary={BOUNDARY}"

Scenario = Literal["connected", "stale", "estop"]
SCENARIOS: tuple[Scenario, ...] = ("connected", "stale", "estop")

# 8×8 grey JPEG. No extra imaging dependency.
_JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c"
    "140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27"
    "393d38323c2e333432ffc0000b080008000801011100ffc400140001000000000000000000000000"
    "000008ffc400141001000000000000000000000000000000ffda0008010100003f007f3fffd9"
)


def load_schema() -> dict[str, Any]:
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _SCHEMA


def _resolve_ref(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    ref = node.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/$defs/"):
        return node
    return schema["$defs"][ref.rsplit("/", 1)[1]]


def validate_against_def(schema: dict[str, Any], def_name: str, value: Any) -> None:
    """Subset JSON Schema checker for this file's $defs. Fail closed on extras."""

    spec = schema["$defs"][def_name]
    _validate_node(schema, spec, value, def_name)


def _validate_node(schema: dict[str, Any], spec: dict[str, Any], value: Any, path: str) -> None:
    spec = _resolve_ref(schema, spec)
    if "oneOf" in spec:
        errors: list[str] = []
        for option in spec["oneOf"]:
            try:
                _validate_node(schema, option, value, path)
                return
            except ValueError as exc:
                errors.append(str(exc))
        raise ValueError(f"{path}: no oneOf matched ({'; '.join(errors[:2])})")
    expected = spec.get("type")
    if expected == "null" or (isinstance(expected, list) and "null" in expected and value is None):
        if value is None:
            return
        if expected == "null":
            raise ValueError(f"{path}: expected null")
    if isinstance(expected, list):
        if value is None and "null" in expected:
            return
        remaining = [item for item in expected if item != "null"]
        if len(remaining) != 1:
            raise ValueError(f"{path}: unsupported union {expected}")
        expected = remaining[0]
    if expected == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        extras = set(value) - set(spec.get("properties", {}))
        if spec.get("additionalProperties") is False and extras:
            raise ValueError(f"{path}: extra keys {sorted(extras)}")
        for key in spec.get("required", []):
            if key not in value:
                raise ValueError(f"{path}: missing {key}")
        for key, child in spec.get("properties", {}).items():
            if key in value:
                _validate_node(schema, child, value[key], f"{path}.{key}")
        return
    if expected == "array":
        if not isinstance(value, list):
            raise ValueError(f"{path}: expected array")
        min_items = spec.get("minItems")
        max_items = spec.get("maxItems")
        if min_items is not None and len(value) < min_items:
            raise ValueError(f"{path}: array too short")
        if max_items is not None and len(value) > max_items:
            raise ValueError(f"{path}: array too long")
        item_spec = spec.get("items", {})
        for index, item in enumerate(value):
            _validate_node(schema, item_spec, item, f"{path}[{index}]")
        return
    if expected == "string":
        if not isinstance(value, str):
            raise ValueError(f"{path}: expected string")
        if "const" in spec and value != spec["const"]:
            raise ValueError(f"{path}: expected const {spec['const']}")
        if "enum" in spec and value not in spec["enum"]:
            raise ValueError(f"{path}: {value!r} not in enum")
        if "minLength" in spec and len(value) < spec["minLength"]:
            raise ValueError(f"{path}: string too short")
        if "maxLength" in spec and len(value) > spec["maxLength"]:
            raise ValueError(f"{path}: string too long")
        return
    if expected == "integer":
        if type(value) is not int:
            raise ValueError(f"{path}: expected integer")
        if "minimum" in spec and value < spec["minimum"]:
            raise ValueError(f"{path}: integer below minimum")
        if "maximum" in spec and value > spec["maximum"]:
            raise ValueError(f"{path}: integer above maximum")
        return
    if expected == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(f"{path}: expected number")
        if "minimum" in spec and value < spec["minimum"]:
            raise ValueError(f"{path}: number below minimum")
        if "exclusiveMinimum" in spec and value <= spec["exclusiveMinimum"]:
            raise ValueError(f"{path}: number not exclusiveMinimum")
        if "maximum" in spec and value > spec["maximum"]:
            raise ValueError(f"{path}: number above maximum")
        return
    if expected == "boolean":
        if not isinstance(value, bool):
            raise ValueError(f"{path}: expected boolean")
        return
    raise ValueError(f"{path}: unsupported schema type {expected}")


def normalize_scenario(name: str) -> Scenario:
    raw = name.strip().lower()
    if raw in {"ok", "nominal", "normal", "connected"}:
        return "connected"
    if raw in {"stale", "timeout", "heartbeat"}:
        return "stale"
    if raw in {"estop", "e-stop", "failed", "error"}:
        return "estop"
    raise ValueError(f"unknown scenario {name!r}; use {', '.join(SCENARIOS)}")


def build_payload(scenario: Scenario, revision: int, tick: int) -> dict[str, Any]:
    if revision < 1:
        raise ValueError("revision must be >= 1")
    now = datetime.now(UTC)
    observed = now.isoformat().replace("+00:00", "Z")
    phase = tick / 8.0
    joints = [round(20.0 * math.sin(phase + axis), 3) for axis in range(6)]
    tcp = [100.0 + joints[0], -50.0, 200.0, 180.0, 0.0, 90.0]

    if scenario == "connected":
        moving = tick % 8 >= 4
        robot = {
            "link": "connected",
            "motion": "moving" if moving else "idle",
            "robot_state": 1,
            "tcp_mm_deg": tcp,
            "joints_deg": joints,
            "observed_at": observed,
            "revision": revision,
            "detail": "mock connected",
        }
        runtime = {
            "status": "running" if moving else "idle",
            "task_id": "pick_and_place:" + "a" * 32 if moving else None,
            "step": 4 if moving else None,
            "message": "lift" if moving else "",
            "revision": revision,
        }
        detections: dict[str, Any] | None = {
            "header": {
                "stamp": {"sec": int(now.timestamp()), "nanosec": now.microsecond * 1000},
                "frame_id": "camera_color_optical_frame",
            },
            "source_model": "mock-yolo",
            "model_version": "mock-0",
            "detections": [
                {
                    "detection_id": f"{int(now.timestamp())}.000000001:0",
                    "label": "mock_part",
                    "confidence": 0.91,
                    "x": 0.2,
                    "y": 0.2,
                    "width": 0.15,
                    "height": 0.12,
                    "has_position": False,
                }
            ],
        }
        grasp = {
            "status": "absent",
            "attempt": 0,
            "attempt_budget": 3,
            "force_n": None,
            "last_error_code": "",
            "last_error_message": "",
            "chosen": None,
        }
    elif scenario == "stale":
        frozen = (now - timedelta(seconds=30)).isoformat().replace("+00:00", "Z")
        robot = {
            "link": "stale",
            "motion": "unknown",
            "robot_state": 1,
            "tcp_mm_deg": tcp,
            "joints_deg": joints,
            "observed_at": frozen,
            "revision": revision,
            "detail": "mock heartbeat timeout",
        }
        runtime = {
            "status": "idle",
            "task_id": None,
            "step": None,
            "message": "robot telemetry is stale",
            "revision": revision,
        }
        detections = None
        grasp = {
            "status": "absent",
            "attempt": 0,
            "attempt_budget": 3,
            "force_n": None,
            "last_error_code": "",
            "last_error_message": "",
            "chosen": None,
        }
    else:
        robot = {
            "link": "connected",
            "motion": "stopped",
            "robot_state": 0,
            "tcp_mm_deg": tcp,
            "joints_deg": joints,
            "observed_at": observed,
            "revision": revision,
            "detail": "mock emergency stop observed",
        }
        runtime = {
            "status": "failed",
            "task_id": "pick_and_place:" + "b" * 32,
            "step": 2,
            "message": "emergency stop simulated",
            "revision": revision,
        }
        detections = None
        grasp = {
            "status": "absent",
            "attempt": 0,
            "attempt_budget": 3,
            "force_n": None,
            "last_error_code": "",
            "last_error_message": "",
            "chosen": None,
        }

    payload = {
        "revision": revision,
        "runtime": runtime,
        "robot": robot,
        "detections": detections,
        "grasp": grasp,
    }
    if payload["robot"]["link"] == "ok":
        raise RuntimeError("contract forbids link=ok")
    validate_against_def(load_schema(), "TelemetryPayload", payload)
    return payload


def mjpeg_part(data: bytes) -> bytes:
    header = (
        f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(data)}\r\n\r\n"
    ).encode("ascii")
    return header + data + b"\r\n"


def _token_ok(expected: str, given: object) -> bool:
    if not isinstance(given, str) or not given:
        return False
    return hmac.compare_digest(expected, given)


class MockSettings:
    def __init__(
        self,
        *,
        scenario: Scenario = "connected",
        view_token: str = "view",
        operator_token: str = "secret",
        interval_seconds: float = INTERVAL_SECONDS,
        auth_enabled: bool = True,
        schema: dict[str, Any] | None = None,
        mjpeg_max_frames: int | None = None,
    ) -> None:
        self.scenario = scenario
        self.view_token = view_token
        self.operator_token = operator_token
        self.interval_seconds = interval_seconds
        self.auth_enabled = auth_enabled
        self.schema = schema if schema is not None else load_schema()
        self.mjpeg_max_frames = mjpeg_max_frames


def create_mock_app(settings: MockSettings | None = None) -> FastAPI:
    cfg = settings if settings is not None else MockSettings()
    app = FastAPI(title="ROKEY P2 mock telemetry")
    app.state.mock = cfg

    @app.get("/api/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/healthz")
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.websocket("/api/ws/telemetry")
    async def telemetry(websocket: WebSocket) -> None:
        await websocket.accept()
        if cfg.auth_enabled and not await _auth_passes(websocket, cfg):
            await websocket.close(code=WS_POLICY_VIOLATION)
            return
        revision = 0
        tick = 0

        async def push() -> None:
            nonlocal revision, tick
            while websocket.client_state == WebSocketState.CONNECTED:
                revision += 1
                payload = build_payload(cfg.scenario, revision, tick)
                validate_against_def(cfg.schema, "TelemetryPayload", payload)
                await websocket.send_json(payload)
                tick += 1
                await asyncio.sleep(cfg.interval_seconds)

        async def guard() -> None:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if payload_carries_forbidden_bridge_ops(websocket_json_payload(message)):
                    await websocket.close(code=WS_POLICY_VIOLATION)
                    return

        tasks = {asyncio.create_task(push()), asyncio.create_task(guard())}
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        except WebSocketDisconnect:
            return
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        for task in done:
            error = task.exception()
            if error is not None and not isinstance(error, WebSocketDisconnect):
                raise error

    @app.get("/stream/{slug}")
    async def stream(slug: str, request: Request) -> Response:
        if request.query_params:
            return JSONResponse({"ok": False, "message": "query tickets are forbidden"}, 400)
        if slug != COLOR_SLUG:
            return JSONResponse({"ok": False, "message": "unknown stream"}, 404)

        async def frames():
            sent = 0
            while cfg.mjpeg_max_frames is None or sent < cfg.mjpeg_max_frames:
                yield mjpeg_part(_JPEG)
                sent += 1
                await asyncio.sleep(MJPEG_INTERVAL_SECONDS)

        return StreamingResponse(frames(), media_type=MJPEG_TYPE)

    return app


async def _auth_passes(websocket: WebSocket, cfg: MockSettings) -> bool:
    headers = {k.lower(): v for k, v in websocket.headers.items()}
    if _token_ok(cfg.view_token, headers.get(VIEW_HEADER)) or _token_ok(
        cfg.operator_token, headers.get(OPERATOR_HEADER)
    ):
        return True
    try:
        frame = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT_SECONDS)
    except (TimeoutError, WebSocketDisconnect, json.JSONDecodeError, ValueError, KeyError):
        return False
    if not isinstance(frame, dict) or frame.get("type") != "auth":
        return False
    if payload_carries_forbidden_bridge_ops(frame):
        return False
    extras = set(frame) - {"type", "view_token", "operator_token"}
    if extras:
        return False
    return _token_ok(cfg.view_token, frame.get("view_token")) or _token_ok(
        cfg.operator_token, frame.get("operator_token")
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--stream-port", type=int, default=8081)
    parser.add_argument("--scenario", default="connected")
    parser.add_argument("--interval", type=float, default=INTERVAL_SECONDS)
    parser.add_argument("--view-token", default="view")
    parser.add_argument("--operator-token", default="secret")
    parser.add_argument("--no-auth", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    scenario = normalize_scenario(args.scenario)
    settings = MockSettings(
        scenario=scenario,
        view_token=args.view_token,
        operator_token=args.operator_token,
        interval_seconds=args.interval,
        auth_enabled=not args.no_auth,
    )
    app = create_mock_app(settings)
    import uvicorn

    async def serve() -> None:
        api = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port, log_level="info"))
        if args.stream_port == args.port:
            await api.serve()
            return
        stream = uvicorn.Server(
            uvicorn.Config(app, host=args.host, port=args.stream_port, log_level="info")
        )
        await asyncio.gather(api.serve(), stream.serve())

    asyncio.run(serve())


if __name__ == "__main__":
    main()
