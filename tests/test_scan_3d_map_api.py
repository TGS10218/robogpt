"""POST /api/tasks/scan_3d_map — admit a scan, stream progress on runtime."""

from __future__ import annotations

import asyncio
import time

from fastapi.testclient import TestClient

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
    FakeScan3dMap,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding
from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.detection_registry import DetectionRegistry
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.application.scan_3d_map import (
    SCANNING_MESSAGE,
    Scan3dMapUseCase,
    complete_message,
    mapped_object_count,
)
from rokey_p2.ports.scan_3d_map import Scan3dMapOutcome
from rokey_p2.schemas.pick_and_place import PickAndPlaceRequest
from rokey_p2.schemas.robot import DetectionArrayResponse
from rokey_p2.schemas.scan_3d_map import Scan3dMapRequest


def _geometry_array(*labels: str) -> DetectionArrayResponse:
    detections = [
        {
            "detection_id": f"17.000000005:{index}",
            "label": label,
            "confidence": 1.0,
            "x": 0.1,
            "y": 0.2,
            "width": 0.3,
            "height": 0.4,
            "has_position": False,
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        }
        for index, label in enumerate(labels)
    ]
    return DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": 17, "nanosec": 5},
            },
            "source_model": "geometry",
            "model_version": "map-0",
            "detections": detections,
        }
    )


def _client(
    binding: Scan3dMapBinding | None = None,
    *,
    pnp: PickAndPlaceBinding | None = None,
    perception_running: bool = True,
    detections_getter=None,
    state: RuntimeStateStore | None = None,
) -> tuple[TestClient, Scan3dMapBinding, RuntimeStateStore]:
    store = state if state is not None else RuntimeStateStore()
    control = RobotControlService(
        runtime=store,
        robot=FakeRobotControl(),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=False, token=None)
    handle = binding if binding is not None else Scan3dMapBinding()
    app = create_app(
        state=store,
        lifecycle=RuntimeLifecycle(
            state=store,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(running=perception_running),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=False, token=None, operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        pick_and_place=pnp if pnp is not None else PickAndPlaceBinding(),
        scan_3d_map=handle,
        detections_getter=detections_getter,
    )
    return TestClient(app), handle, store


def _runtime(web: TestClient) -> dict[str, object]:
    reply = web.get("/api/runtime")
    assert reply.status_code == 200
    return reply.json()


def _wait_terminal(web: TestClient, *, timeout: float = 2.0) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    payload = _runtime(web)
    while time.monotonic() < deadline:
        payload = _runtime(web)
        status = payload["status"]
        if status in {"idle", "failed"} and (payload["message"] != "ready" or status == "failed"):
            return payload
        time.sleep(0.01)
    return payload


def test_unwired_composition_is_503_not_404() -> None:
    web, _, _ = _client()
    reply = web.post("/api/tasks/scan_3d_map", json={})
    assert reply.status_code == 503
    assert reply.json()["code"] == "scan_unwired"


def test_a_coordinate_field_is_not_expressible() -> None:
    web, _, _ = _client()
    reply = web.post("/api/tasks/scan_3d_map", json={"pose": {"x": 0.0}})
    assert reply.status_code == 422


def test_detection_id_is_not_a_scan_field() -> None:
    web, _, _ = _client()
    reply = web.post("/api/tasks/scan_3d_map", json={"detection_id": "17.000000005:0"})
    assert reply.status_code == 422


def test_empty_request_is_the_only_body() -> None:
    assert set(Scan3dMapRequest.model_fields) == set()
    Scan3dMapRequest.model_validate({})


def test_scan_is_accepted_and_triggers_the_port() -> None:
    scanner = FakeScan3dMap()
    state = RuntimeStateStore()
    binding = Scan3dMapBinding(
        use_case=Scan3dMapUseCase(
            scanner=scanner,
            runtime=state,
            detections=lambda: _geometry_array("geometry:object_1", "geometry:object_2"),
        ),
        refusal="wired",
    )
    web, _, _ = _client(binding, state=state)
    reply = web.post("/api/tasks/scan_3d_map", json={})
    assert reply.status_code == 202
    body = reply.json()
    assert set(body) == {"task_id"}
    assert body["task_id"].startswith("scan_3d_map:")
    deadline = time.monotonic() + 1.0
    while scanner.calls == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert scanner.calls == 1
    snapshot = _wait_terminal(web)
    assert snapshot["status"] == "idle"
    assert snapshot["message"] == complete_message(2)


def test_use_case_publishes_scanning_then_observed_count() -> None:
    async def scenario() -> None:
        store = RuntimeStateStore()
        hold = asyncio.Event()

        class HeldScan:
            async def run(self) -> Scan3dMapOutcome:
                await hold.wait()
                return Scan3dMapOutcome(ok=True)

        use_case = Scan3dMapUseCase(
            scanner=HeldScan(),
            runtime=store,
            detections=lambda: _geometry_array("geometry:object_1"),
        )
        task = asyncio.create_task(use_case.run(request_id="abc"))
        await asyncio.sleep(0)
        mid = await store.snapshot()
        assert mid.status.value == "running"
        assert mid.message == SCANNING_MESSAGE
        assert mid.task_id == "scan_3d_map:abc"
        assert mid.step is None
        hold.set()
        await task
        done = await store.snapshot()
        assert done.status.value == "idle"
        assert done.message == complete_message(1)

    asyncio.run(scenario())


def test_a_running_runtime_is_409() -> None:
    scanner = FakeScan3dMap()
    state = RuntimeStateStore()
    binding = Scan3dMapBinding(
        use_case=Scan3dMapUseCase(scanner=scanner, runtime=state),
        refusal="wired",
    )
    web, _, bound_state = _client(binding, state=state)
    asyncio.run(bound_state.mark_running(task_id="other"))
    reply = web.post("/api/tasks/scan_3d_map", json={})
    assert reply.status_code == 409
    assert reply.json()["code"] == "scan_busy"


def test_pnp_in_flight_blocks_scan() -> None:
    scanner = FakeScan3dMap()
    state = RuntimeStateStore()
    binding = Scan3dMapBinding(
        use_case=Scan3dMapUseCase(scanner=scanner, runtime=state),
        refusal="wired",
    )
    pnp = PickAndPlaceBinding(inflight=True)
    web, _, _ = _client(binding, pnp=pnp)
    reply = web.post("/api/tasks/scan_3d_map", json={})
    assert reply.status_code == 409
    assert reply.json()["code"] == "scan_busy"


def test_scan_in_flight_blocks_pick_and_place() -> None:
    class RecordingUseCase:
        async def run(self, *args, **kwargs) -> None:
            del args, kwargs

    registry = DetectionRegistry(ttl_s=3.0)
    array = _geometry_array("hammer")
    detection_id = array.detections[0].detection_id
    registry.remember(array)
    pnp = PickAndPlaceBinding(use_case=RecordingUseCase(), registry=registry, refusal="wired")
    scan = Scan3dMapBinding(inflight=True)
    web, _, _ = _client(scan, pnp=pnp)
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 409
    assert reply.json()["code"] == "pnp_busy"


def test_a_refused_scan_is_failed_not_complete() -> None:
    scanner = FakeScan3dMap(outcome=Scan3dMapOutcome(ok=False, message="workspace box refused"))
    state = RuntimeStateStore()
    binding = Scan3dMapBinding(
        use_case=Scan3dMapUseCase(scanner=scanner, runtime=state),
        refusal="wired",
    )
    web, _, _ = _client(binding, state=state)
    reply = web.post("/api/tasks/scan_3d_map", json={})
    assert reply.status_code == 202
    snapshot = _wait_terminal(web)
    assert snapshot["status"] == "failed"
    assert snapshot["message"] == "workspace box refused"
    assert "오브제 발견" not in str(snapshot["message"])


def test_a_scan_that_never_started_leaves_the_next_click_possible() -> None:
    """09-10 21:35 실기. One press of 「3D 맵핑 스캔」 locked the grasp practice.

    Nobody was serving the trigger, so the arm got no command — and yet the
    runtime went `failed`, which `admit_pick_and_place` reads as busy. The
    operator had to run a safe stop to click again. A scan that never started
    is a refusal: say so, and leave the runtime where the operator left it.
    """

    class RecordingUseCase:
        async def run(self, *args, **kwargs) -> None:
            del args, kwargs

    scanner = FakeScan3dMap(
        outcome=Scan3dMapOutcome(
            ok=False,
            started=False,
            message="/rokey/task/scan_3d_map has no server; nothing was started",
        )
    )
    state = RuntimeStateStore()
    array = _geometry_array("geometry:object_1")
    registry = DetectionRegistry(ttl_s=60.0)
    registry.remember(array)
    detection_id = array.detections[0].detection_id
    pnp = PickAndPlaceBinding(use_case=RecordingUseCase(), registry=registry, refusal="wired")
    binding = Scan3dMapBinding(
        use_case=Scan3dMapUseCase(scanner=scanner, runtime=state),
        refusal="wired",
    )
    web, _, _ = _client(binding, pnp=pnp, state=state)

    reply = web.post("/api/tasks/scan_3d_map", json={})
    assert reply.status_code == 202
    snapshot = _wait_terminal(web)
    assert snapshot["status"] == "idle"
    assert "no server" in str(snapshot["message"])

    click = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert click.status_code == 202, click.json()


def test_mapped_object_count_ignores_yolo_labels() -> None:
    array = _geometry_array("geometry:object_1", "hammer", "geometry:object_2")
    assert mapped_object_count(array) == 2
    assert mapped_object_count(None) == 0


def test_pick_and_place_body_is_unchanged() -> None:
    assert set(PickAndPlaceRequest.model_fields) == {"detection_id", "motion_profile"}
