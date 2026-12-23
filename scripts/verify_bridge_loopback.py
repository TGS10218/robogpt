#!/usr/bin/env python3
"""Robot-free Web → worker → WS loopback (architect gap 3 / T-BRIDGE-1).

Layers:
  real — FastAPI HTTP, PickAndPlaceUseCase, TelemetryBroadcaster, LatestFrame
  fake — motion, gripper, planner, robot snapshot (no DSR, no RealSense)

Does not invent HTTP paths. Cadence for catching steps is faster than the
production 0.5 s so PLAN…LIFT is visible; payloads still match bridge.schema.json.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
GATEWAY = ROOT / "services" / "stream_gateway"
for path in (SCRIPTS, GATEWAY):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from mock_telemetry_server import (  # noqa: E402
    COLOR_SLUG,
    MockSettings,
    create_mock_app,
    load_schema,
    validate_against_def,
)
from rokey_p2_stream.frames import LatestFrame  # noqa: E402

from rokey_p2.adapters.fake import (  # noqa: E402
    FakeGraspPlanner,
    FakeGripper,
    FakeMotionExecutor,
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRobotStateProbe,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app  # noqa: E402
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator  # noqa: E402
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding  # noqa: E402
from rokey_p2.api.stream_session import StreamSessionIssuer  # noqa: E402
from rokey_p2.application.detection_registry import DetectionRegistry  # noqa: E402
from rokey_p2.application.pick_and_place import (  # noqa: E402
    AfterLiftVerifier,
    ParkWithoutQueue,
    PickAndPlaceUseCase,
    RuntimeStateProgress,
)
from rokey_p2.application.review_queue import ReviewQueueService, RulesService  # noqa: E402
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService  # noqa: E402
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle  # noqa: E402
from rokey_p2.application.runtime_state import RuntimeStateStore  # noqa: E402
from rokey_p2.domain.pick_and_place import (  # noqa: E402
    GraspCandidate,
    MotionStage,
    PickAndPlaceConfig,
    PickAndPlaceStep,
    step_number,
)
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot  # noqa: E402
from rokey_p2.ports.robot import CommandResult  # noqa: E402
from rokey_p2.schemas.robot import DetectionArrayResponse  # noqa: E402

DETECTION_ID = "17.000000005:0"
DONE_STEP = step_number(PickAndPlaceStep.DONE)
LIFT_STEP = step_number(PickAndPlaceStep.LIFT)
SCHEMA = load_schema()
GRASP_ONLY = PickAndPlaceConfig(
    pre_grasp_offset_mm=100.0,
    pre_close_ratio=1.5,
    attempt_budget=2,
    speed_ratio=0.2,
    accel_ratio=0.2,
    max_age_ms=200.0,
    rg2_stroke_max_m=0.110,
    grip_force_n=20.0,
    motion_timeout_ms=20_000,
    place_pose_mm=None,
)
CONNECTED = RobotSnapshot(
    link=RobotLinkStatus.CONNECTED,
    motion=RobotMotionStatus.IDLE,
    robot_state=1,
    revision=1,
)
STALE = RobotSnapshot(
    link=RobotLinkStatus.STALE,
    motion=RobotMotionStatus.UNKNOWN,
    robot_state=1,
    revision=1,
)


class PacedProgress:
    """Yield after each running() so PLAN…DONE can appear on a 20 Hz test cadence."""

    def __init__(self, store: RuntimeStateStore, delay_s: float = 0.06) -> None:
        self._inner = RuntimeStateProgress(store)
        self._delay_s = delay_s

    async def running(self, *, task_id: str, step: int, message: str) -> None:
        await self._inner.running(task_id=task_id, step=step, message=message)
        await asyncio.sleep(self._delay_s)

    async def failed(self, *, task_id: str, message: str) -> None:
        await self._inner.failed(task_id=task_id, message=message)

    async def parked(self, *, task_id: str, message: str) -> None:
        await self._inner.parked(task_id=task_id, message=message)

    async def finished(self, *, task_id: str, message: str) -> None:
        await self._inner.finished(task_id=task_id, message=message)


class PacedMotion:
    """Wrap FakeMotionExecutor. Do not subclass its slotted dataclass."""

    def __init__(self, delay_s: float = 0.08) -> None:
        self._inner = FakeMotionExecutor()
        self._delay_s = delay_s

    @property
    def stages(self) -> list[MotionStage]:
        return self._inner.stages

    async def move_line(
        self,
        *,
        command_id: str,
        candidate: GraspCandidate,
        stage: MotionStage,
        speed_ratio: float,
        accel_ratio: float,
        timeout_ms: int,
        grasp_z_offset_m: float,
    ) -> CommandResult:
        result = await self._inner.move_line(
            command_id=command_id,
            candidate=candidate,
            stage=stage,
            speed_ratio=speed_ratio,
            accel_ratio=accel_ratio,
            timeout_ms=timeout_ms,
            grasp_z_offset_m=grasp_z_offset_m,
        )
        await asyncio.sleep(self._delay_s)
        return result


def _array(detection_id: str) -> DetectionArrayResponse:
    return DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": 17, "nanosec": 5},
            },
            "source_model": "mock-loopback",
            "model_version": "loopback-0",
            "detections": [
                {
                    "detection_id": detection_id,
                    "label": "mock_part",
                    "confidence": 0.9,
                    "x": 0.1,
                    "y": 0.2,
                    "width": 0.3,
                    "height": 0.4,
                    "has_position": False,
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                }
            ],
        }
    )


def _candidate(detection_id: str) -> GraspCandidate:
    return GraspCandidate(
        frame_id="camera_color_optical_frame",
        stamp_sec=17,
        stamp_nanosec=5,
        detection_id=detection_id,
        label="mock_part",
        position_m=(0.01, 0.02, 0.35),
        orientation_xyzw=(0.0, 0.0, 0.0, 1.0),
        width_m=0.04,
        quality=0.9,
        strategy="geometry-1d-pca-rg2",
        semantic_part="",
    )


def _wired_app(*, robot: RobotSnapshot, interval_s: float) -> tuple[TestClient, PacedMotion]:
    store = RuntimeStateStore()
    motion = PacedMotion()
    robot_port = FakeRobotControl(observed=robot)
    use_case = PickAndPlaceUseCase(
        config=GRASP_ONLY,
        planner=FakeGraspPlanner(candidates_by_call=[(_candidate(DETECTION_ID),)]),
        motion=motion,
        gripper=FakeGripper(),
        probe=FakeRobotStateProbe(standby=True),
        review=ParkWithoutQueue(),
        progress=PacedProgress(store),
        robot=robot_port,
        runtime=store,
        verifier=AfterLiftVerifier(),
    )
    registry = DetectionRegistry(ttl_s=30.0)
    registry.remember(_array(DETECTION_ID))
    control = RobotControlService(runtime=store, robot=robot_port, policy=RobotControlPolicy())
    authenticator = OperatorAuthenticator(enabled=False, token=None)
    app = create_app(
        state=store,
        lifecycle=RuntimeLifecycle(
            state=store,
            robot=FakeRobotSafety(),
            # Loopback checks the bridge, not the worker state: perception is up
            # so a stopped-worker refusal does not stand in for the codes it locks.
            supervisor=FakeProcessSupervisor(running=True),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=False, token=None, operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="loopback-stream"),
        telemetry_interval_seconds=interval_s,
        grasp_getter=use_case.grasp_snapshot,
        pick_and_place=PickAndPlaceBinding(use_case=use_case, registry=registry, config=GRASP_ONLY),
    )
    return TestClient(app), motion


def _remember_only_app() -> TestClient:
    """Registry missing → 503 pnp_unwired (TTL / wiring empty)."""

    store = RuntimeStateStore()
    robot_port = FakeRobotControl(observed=CONNECTED)
    control = RobotControlService(runtime=store, robot=robot_port, policy=RobotControlPolicy())
    authenticator = OperatorAuthenticator(enabled=False, token=None)
    app = create_app(
        state=store,
        lifecycle=RuntimeLifecycle(
            state=store,
            robot=FakeRobotSafety(),
            # Loopback checks the bridge, not the worker state: perception is up
            # so a stopped-worker refusal does not stand in for the codes it locks.
            supervisor=FakeProcessSupervisor(running=True),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=False, token=None, operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="loopback-stream"),
        telemetry_interval_seconds=0.05,
        pick_and_place=PickAndPlaceBinding(),
    )
    return TestClient(app)


def _roundtrip_happy(*, interval_s: float) -> dict[str, Any]:
    client, motion = _wired_app(robot=CONNECTED, interval_s=interval_s)
    steps: list[dict[str, Any]] = []
    first_ws_ms: float | None = None
    done_ms: float | None = None
    revisions: list[int] = []
    with client:
        with client.websocket_connect("/api/ws/telemetry") as socket:
            idle = socket.receive_json()
            validate_against_def(SCHEMA, "TelemetryPayload", idle)
            t0 = time.perf_counter()
            accepted = client.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
            post_ms = (time.perf_counter() - t0) * 1000
            label = client.post("/api/tasks/pick_and_place", json={"label": "hammer"})
            deadline = time.monotonic() + 8.0
            done_payload: dict[str, Any] | None = None
            while time.monotonic() < deadline:
                payload = socket.receive_json()
                validate_against_def(SCHEMA, "TelemetryPayload", payload)
                if first_ws_ms is None:
                    first_ws_ms = (time.perf_counter() - t0) * 1000
                revisions.append(int(payload["revision"]))
                runtime = payload["runtime"]
                steps.append(
                    {
                        "revision": payload["revision"],
                        "status": runtime["status"],
                        "step": runtime["step"],
                        "message": runtime["message"],
                        "task_id": runtime["task_id"],
                    }
                )
                if (
                    runtime.get("status") == "running"
                    and runtime.get("step") == DONE_STEP
                    and runtime.get("message") == "done"
                    and runtime.get("task_id")
                ):
                    done_ms = (time.perf_counter() - t0) * 1000
                    done_payload = payload
                    break
            busy = client.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
            after = socket.receive_json()
            validate_against_def(SCHEMA, "TelemetryPayload", after)
            socket_alive = after["revision"] > revisions[-1] if revisions else False

    messages = [row["message"] for row in steps if row["message"]]
    return {
        "name": "happy_pnp_ws",
        "http_202": accepted.status_code,
        "task_id": accepted.json().get("task_id") if accepted.status_code == 202 else None,
        "ok_absent": "ok" not in (accepted.json() if accepted.status_code == 202 else {}),
        "label_http": label.status_code,
        "busy_http": busy.status_code,
        "busy_code": busy.json().get("code") if busy.status_code >= 400 else None,
        "post_ms": round(post_ms, 2),
        "first_ws_ms": None if first_ws_ms is None else round(first_ws_ms, 2),
        "done_ws_ms": None if done_ms is None else round(done_ms, 2),
        "ws_interval_s": interval_s,
        "messages": messages,
        "saw_lift": any(row["step"] == LIFT_STEP or row["message"] == "lift" for row in steps),
        "saw_done": done_payload is not None,
        "final_status": None if done_payload is None else done_payload["runtime"]["status"],
        "place_skipped": "transfer" not in messages and "release" not in messages,
        "saw_plan": "plan" in messages,
        "fake_motion_stages": [stage.value for stage in motion.stages],
        "socket_alive_after_busy": socket_alive,
        "schema_ok": True,
    }


def _stale_503_socket() -> dict[str, Any]:
    client, _ = _wired_app(robot=STALE, interval_s=0.05)
    with client:
        with client.websocket_connect("/api/ws/telemetry") as socket:
            before = socket.receive_json()
            validate_against_def(SCHEMA, "TelemetryPayload", before)
            pnp = client.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
            command = client.post(
                "/api/robot/commands",
                json={"command_id": "loopback-home", "kind": "home"},
            )
            after = socket.receive_json()
            validate_against_def(SCHEMA, "TelemetryPayload", after)
    return {
        "name": "stale_command_503_ws_held",
        "ws_link_before": before["robot"]["link"],
        "pnp_http": pnp.status_code,
        "pnp_code": pnp.json().get("code")
        if pnp.headers.get("content-type", "").startswith("application/json")
        else None,
        "command_http": command.status_code,
        "command_code": command.json().get("code"),
        "ws_link_after": after["robot"]["link"],
        "revision_grew": after["revision"] > before["revision"],
        "socket_held": after["revision"] > before["revision"] and after["robot"]["link"] == "stale",
        "pnp_left_runtime_idle": after["runtime"]["status"] == "idle",
    }


def _ttl_unwired() -> dict[str, Any]:
    client = _remember_only_app()
    with client:
        reply = client.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    body = reply.json()
    return {
        "name": "ttl_unwired_no_202",
        "http": reply.status_code,
        "code": body.get("code"),
        "not_202": reply.status_code != 202,
    }


def _mjpeg_drop_oldest() -> dict[str, Any]:
    buffer = LatestFrame()
    for index in range(5):
        buffer.publish(f"frame-{index}".encode(), "jpeg")
    latest = buffer.latest()
    mock = create_mock_app(MockSettings(auth_enabled=False, mjpeg_max_frames=1))
    with TestClient(mock) as web:
        ticket = web.get(f"/stream/{COLOR_SLUG}?ticket=no")
        frame = web.get(f"/stream/{COLOR_SLUG}")
    return {
        "name": "mjpeg_drop_oldest",
        "latest_sequence": None if latest is None else latest.sequence,
        "latest_is_last_write": latest is not None and latest.data == b"frame-4",
        "query_ticket_http": ticket.status_code,
        "mjpeg_http": frame.status_code,
        "jpeg_marker": b"\xff\xd8" in frame.content,
        "multipart": "multipart/x-mixed-replace" in frame.headers.get("content-type", ""),
    }


def verify() -> dict[str, Any]:
    happy = _roundtrip_happy(interval_s=0.05)
    stale = _stale_503_socket()
    unwired = _ttl_unwired()
    mjpeg = _mjpeg_drop_oldest()
    ok = (
        happy["http_202"] == 202
        and happy["ok_absent"]
        and happy["label_http"] == 422
        and happy["busy_http"] == 409
        and happy["busy_code"] == "pnp_busy"
        and happy["saw_done"]
        and happy["saw_plan"]
        and happy["saw_lift"]
        and happy["final_status"] == "running"
        and happy["place_skipped"]
        and happy["socket_alive_after_busy"]
        and stale["command_http"] == 503
        and stale["command_code"] == "telemetry_stale"
        and stale["ws_link_before"] == "stale"
        and stale["socket_held"]
        and stale["pnp_left_runtime_idle"]
        and unwired["http"] == 503
        and unwired["code"] == "pnp_unwired"
        and unwired["not_202"]
        and mjpeg["latest_is_last_write"]
        and mjpeg["latest_sequence"] == 5
        and mjpeg["query_ticket_http"] == 400
        and mjpeg["mjpeg_http"] == 200
        and mjpeg["jpeg_marker"]
    )
    return {
        "ok": ok,
        "layers": {
            "http_ws_use_case": "real",
            "motion_gripper_planner_robot": "fake",
            "dsr_realsense": "absent",
        },
        "cases": [happy, stale, unwired, mjpeg],
        "note": (
            "P&P gate stale is not an HTTP 503 in web-practice §2-7; "
            "this script locks 503 on POST /api/robot/commands telemetry_stale "
            "and records P&P status separately."
        ),
    }


def main() -> int:
    report = verify()
    print(json.dumps(report, indent=2, ensure_ascii=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
