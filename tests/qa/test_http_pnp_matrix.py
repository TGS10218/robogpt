"""1단계 HTTP 행렬 — origin/main 런타임 관측. 구현을 고치지 않는다.

정본은 docs/contracts/web-practice.md §2. `#556` 의 200·label 을
계약으로 쓰지 않는다. 실기·집힘 주장 없음.
"""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass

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
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import HEADER, OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.detection_registry import DetectionRegistry
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.pick_and_place import PickAndPlaceStep, PickTarget, step_number
from rokey_p2.schemas.pick_and_place import PickAndPlaceRequest
from rokey_p2.schemas.robot import DetectionArrayResponse

DETECTION_ID = "17.000000005:0"
LIFT_STEP = step_number(PickAndPlaceStep.LIFT)
DONE_STEP = step_number(PickAndPlaceStep.DONE)


@dataclass
class LiftThenDoneUseCase:
    """HTTP 시나리오용 스텁. 모션을 부르지 않는다 — 집힘 증거가 아니다."""

    state: RuntimeStateStore

    async def run(
        self, target: PickTarget, *, request_id: str | None = None, approved: bool = False, **kwargs
    ) -> None:
        del target, approved, kwargs
        task_id = f"pick_and_place:{request_id}"
        await self.state.mark_running(task_id=task_id, step=LIFT_STEP, message="lift")
        await self.state.mark_running(task_id=task_id, step=DONE_STEP, message="done")


@dataclass
class HoldUntilReleasedUseCase:
    """idle 인 채로 inflight 만 켠다. 모션 없음."""

    started: threading.Event
    release: threading.Event

    async def run(
        self, target: PickTarget, *, request_id: str | None = None, approved: bool = False, **kwargs
    ) -> None:
        del target, request_id, approved, kwargs
        self.started.set()
        while not self.release.is_set():
            await asyncio.sleep(0.01)


def _array(detection_id: str) -> DetectionArrayResponse:
    return DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": 17, "nanosec": 5},
            },
            "source_model": "yolo11n",
            "model_version": "v0.4.0",
            "detections": [
                {
                    "detection_id": detection_id,
                    "label": "hammer",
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


def _app(
    *,
    binding: PickAndPlaceBinding | None = None,
    state: RuntimeStateStore | None = None,
    auth_enabled: bool = False,
) -> tuple[TestClient, PickAndPlaceBinding, RuntimeStateStore]:
    store = state if state is not None else RuntimeStateStore()
    control = RobotControlService(
        runtime=store,
        robot=FakeRobotControl(),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(
        enabled=auth_enabled, token="secret" if auth_enabled else None
    )
    handle = binding if binding is not None else PickAndPlaceBinding()
    app = create_app(
        state=store,
        lifecycle=RuntimeLifecycle(
            state=store,
            robot=FakeRobotSafety(),
            # The click matrix is about pnp codes, so perception is up here.
            # `test_pick_and_place_api` owns the stopped-worker refusal.
            supervisor=FakeProcessSupervisor(running=True),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(
            enabled=auth_enabled,
            token="view" if auth_enabled else None,
            operator=authenticator,
        ),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        pick_and_place=handle,
    )
    return TestClient(app), handle, store


def _wired() -> tuple[TestClient, DetectionRegistry]:
    registry = DetectionRegistry(ttl_s=3.0)
    registry.remember(_array(DETECTION_ID))
    state = RuntimeStateStore()
    binding = PickAndPlaceBinding(
        use_case=LiftThenDoneUseCase(state),
        registry=registry,
        refusal="wired",
    )
    web, _, _ = _app(binding=binding, state=state)
    return web, registry


def _wait_done(web: TestClient) -> dict[str, object]:
    deadline = time.monotonic() + 1.0
    snapshot: dict[str, object] = {}
    while time.monotonic() < deadline:
        snapshot = web.get("/api/runtime").json()
        if (
            snapshot.get("status") == "running"
            and snapshot.get("message") == "done"
            and snapshot.get("step") == DONE_STEP
        ):
            return snapshot
        time.sleep(0.01)
    raise AssertionError(f"runtime did not reach lift→done(running): {snapshot}")


def test_four_codes_and_202_body_shape() -> None:
    web, _, _ = _app()
    unwired = web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    assert unwired.status_code == 503
    assert unwired.json() == {
        "ok": False,
        "code": "pnp_unwired",
        "message": "pick and place is not wired",
    }

    wired, _ = _wired()
    accepted = wired.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    assert accepted.status_code == 202
    body = accepted.json()
    assert set(body) == {"task_id"}
    assert body["task_id"].startswith("pick_and_place:")
    assert "ok" not in body

    unknown = _wired()[0].post("/api/tasks/pick_and_place", json={"detection_id": "missing"})
    assert unknown.status_code == 404
    assert unknown.json()["ok"] is False
    assert unknown.json()["code"] == "detection_unknown"

    clock = {"now": 0.0}
    registry = DetectionRegistry(ttl_s=1.0, clock=lambda: clock["now"])
    registry.remember(_array(DETECTION_ID))
    clock["now"] = 2.0
    expired_web, _, _ = _app(
        binding=PickAndPlaceBinding(
            use_case=LiftThenDoneUseCase(RuntimeStateStore()),
            registry=registry,
            refusal="wired",
        )
    )
    expired = expired_web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    assert expired.status_code == 409
    assert expired.json()["code"] == "detection_expired"
    assert expired.json()["ok"] is False


def test_401_body_has_auth_and_no_code() -> None:
    web, _, _ = _app(auth_enabled=True)
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    assert reply.status_code == 401
    body = reply.json()
    assert body["ok"] is False
    assert body["auth"] == "required"
    assert body["message"] == "a valid operator token is required"
    assert "code" not in body
    with_token = web.post(
        "/api/tasks/pick_and_place",
        headers={HEADER: "secret"},
        json={"detection_id": DETECTION_ID},
    )
    assert with_token.status_code == 503
    assert with_token.json()["code"] == "pnp_unwired"


def test_422_body_is_fastapi_detail_not_pnp_code() -> None:
    web, _, _ = _app()
    reply = web.post(
        "/api/tasks/pick_and_place",
        json={"detection_id": DETECTION_ID, "chosen_by": "operator"},
    )
    assert reply.status_code == 422
    body = reply.json()
    assert "detail" in body
    assert "code" not in body


def test_label_only_is_422() -> None:
    """#564 이후 운영자 클릭 본문은 detection_id 만. label 단독은 422."""

    with pytest.raises(ValidationError):
        PickAndPlaceRequest.model_validate({"label": "hammer"})

    web, _ = _wired()
    reply = web.post("/api/tasks/pick_and_place", json={"label": "hammer"})
    assert reply.status_code == 422
    body = reply.json()
    assert "detail" in body
    assert "code" not in body
    assert reply.status_code != 404


def test_inflight_click_is_pnp_busy_with_the_other_message() -> None:
    """web-practice §2-5 두 번째 message. runtime idle 인데 바인딩 inflight."""

    started = threading.Event()
    release = threading.Event()
    registry = DetectionRegistry(ttl_s=3.0)
    registry.remember(_array(DETECTION_ID))
    state = RuntimeStateStore()
    binding = PickAndPlaceBinding(
        use_case=HoldUntilReleasedUseCase(started=started, release=release),
        registry=registry,
        refusal="wired",
    )
    web, _, _ = _app(binding=binding, state=state)
    with web:
        try:
            first = web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
            assert first.status_code == 202, first.text
            assert started.wait(1.0)
            idle = web.get("/api/runtime").json()
            assert idle["status"] == "idle"
            second = web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
        finally:
            release.set()
    assert second.status_code == 409
    body = second.json()
    assert body["ok"] is False
    assert body["code"] == "pnp_busy"
    assert body["message"] == "a pick and place request is already in flight"


def test_click_202_lift_done_running_reclick_409_stop_idle() -> None:
    web, _ = _wired()
    first = web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    assert first.status_code == 202
    task_id = first.json()["task_id"]

    snapshot = _wait_done(web)
    assert snapshot["task_id"] == task_id
    assert snapshot["step"] == DONE_STEP
    assert snapshot["status"] == "running"
    assert snapshot["message"] == "done"

    second = web.post("/api/tasks/pick_and_place", json={"detection_id": DETECTION_ID})
    assert second.status_code == 409
    busy = second.json()
    assert busy["code"] == "pnp_busy"
    assert busy["message"] == "runtime is not idle"

    stop = web.post("/api/runtime/stop")
    assert stop.status_code == 200
    assert stop.json()["code"] == "stopped"

    idle = web.get("/api/runtime").json()
    assert idle["status"] == "idle"
