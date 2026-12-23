"""POST /api/tasks/pick_and_place — operator click, server stamps chosen_by."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rokey_p2.adapters.fake import (
    FakeGraspPlanner,
    FakeGripper,
    FakeMotionExecutor,
    FakeProcessSupervisor,
    FakeProgressSink,
    FakeReviewGate,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRobotStateProbe,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.detection_registry import DetectionRegistry
from rokey_p2.application.pick_and_place import PickAndPlaceUseCase
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.pick_and_place import (
    GraspCandidate,
    MotionProfile,
    MotionStage,
    PickAndPlaceConfig,
    PickTarget,
    TargetChooser,
)
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot
from rokey_p2.schemas.pick_and_place import PickAndPlaceAccepted, PickAndPlaceRequest
from rokey_p2.schemas.robot import DetectionArrayResponse


@dataclass
class RecordingUseCase:
    calls: list[PickTarget] = field(default_factory=list)
    profiles: list[object] = field(default_factory=list)

    async def run(
        self, target: PickTarget, *, request_id: str | None = None, approved: bool = False, **kwargs
    ):
        del request_id, approved
        self.calls.append(target)
        self.profiles.append(kwargs.get("motion_profile"))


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


def _client(
    binding: PickAndPlaceBinding | None = None,
    *,
    perception_running: bool = True,
) -> tuple[TestClient, PickAndPlaceBinding, RuntimeStateStore]:
    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=False, token=None)
    handle = binding if binding is not None else PickAndPlaceBinding()
    app = create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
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
        pick_and_place=handle,
    )
    return TestClient(app), handle, state


def test_unwired_composition_is_503_not_404() -> None:
    web, _, _ = _client()
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": "17.000000005:0"})
    assert reply.status_code == 503
    assert reply.json()["code"] == "pnp_unwired"


def test_a_coordinate_field_is_not_expressible() -> None:
    web, _, _ = _client()
    reply = web.post(
        "/api/tasks/pick_and_place",
        json={"detection_id": "17.000000005:0", "position_m": [0, 0, 0]},
    )
    assert reply.status_code == 422


def test_chosen_by_is_not_a_request_field() -> None:
    web, _, _ = _client()
    reply = web.post(
        "/api/tasks/pick_and_place",
        json={"detection_id": "17.000000005:0", "chosen_by": "operator"},
    )
    assert reply.status_code == 422


def test_operator_click_is_accepted_and_stamped_on_the_server() -> None:
    registry = DetectionRegistry(ttl_s=3.0)
    detection_id = "17.000000005:0"
    registry.remember(_array(detection_id))
    use_case = RecordingUseCase()
    binding = PickAndPlaceBinding(use_case=use_case, registry=registry, refusal="wired")
    web, _, _ = _client(binding)

    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 202
    body = reply.json()
    assert "ok" not in body
    assert set(body) == {"task_id"}
    assert body["task_id"].startswith("pick_and_place:")

    deadline = time.monotonic() + 1.0
    while not use_case.calls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert use_case.calls
    assert use_case.calls[0].detection_id == detection_id
    assert use_case.calls[0].chosen_by is TargetChooser.OPERATOR


def test_an_unknown_id_is_404() -> None:
    registry = DetectionRegistry(ttl_s=3.0)
    binding = PickAndPlaceBinding(use_case=RecordingUseCase(), registry=registry, refusal="wired")
    web, _, _ = _client(binding)
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": "missing"})
    assert reply.status_code == 404
    assert reply.json()["code"] == "detection_unknown"


def test_a_second_start_while_the_first_is_in_flight_is_409() -> None:
    registry = DetectionRegistry(ttl_s=3.0)
    detection_id = "17.000000005:0"
    registry.remember(_array(detection_id))
    binding = PickAndPlaceBinding(
        use_case=RecordingUseCase(), registry=registry, refusal="wired", inflight=True
    )
    web, _, _ = _client(binding)
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 409
    assert reply.json()["code"] == "pnp_busy"


def test_a_running_runtime_is_409() -> None:
    registry = DetectionRegistry(ttl_s=3.0)
    detection_id = "17.000000005:0"
    registry.remember(_array(detection_id))
    binding = PickAndPlaceBinding(use_case=RecordingUseCase(), registry=registry, refusal="wired")
    web, _, state = _client(binding)
    asyncio.run(state.mark_running(task_id="other"))
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 409
    assert reply.json()["code"] == "pnp_busy"


def test_an_expired_id_is_409() -> None:
    clock = {"now": 0.0}
    registry = DetectionRegistry(ttl_s=1.0, clock=lambda: clock["now"])
    detection_id = "17.000000005:0"
    registry.remember(_array(detection_id))
    clock["now"] = 2.0
    binding = PickAndPlaceBinding(use_case=RecordingUseCase(), registry=registry, refusal="wired")
    web, _, _ = _client(binding)
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 409
    assert reply.json()["code"] == "detection_expired"


def test_request_accepts_detection_id_and_defaults_to_safe() -> None:
    body = PickAndPlaceRequest.model_validate({"detection_id": "det-1"})
    assert body.detection_id == "det-1"
    assert body.motion_profile == "safe"
    assert "label" not in PickAndPlaceRequest.model_fields
    assert set(PickAndPlaceRequest.model_fields) == {"detection_id", "motion_profile"}


def test_request_accepts_fly_in_profile() -> None:
    body = PickAndPlaceRequest.model_validate({"detection_id": "det-1", "motion_profile": "fly_in"})
    assert body.motion_profile == "fly_in"


def test_http_forwards_fly_in_profile_to_use_case() -> None:
    detection_id = "17.000000005:0"
    registry = DetectionRegistry(ttl_s=5.0)
    registry.remember(_array(detection_id))
    use_case = RecordingUseCase()
    binding = PickAndPlaceBinding(use_case=use_case, registry=registry, refusal="wired")
    web, _, _ = _client(binding)
    reply = web.post(
        "/api/tasks/pick_and_place",
        json={"detection_id": detection_id, "motion_profile": "fly_in"},
    )
    assert reply.status_code == 202
    deadline = time.monotonic() + 2.0
    while not use_case.profiles and time.monotonic() < deadline:
        time.sleep(0.01)
    assert use_case.profiles == [MotionProfile.FLY_IN]


def test_http_omitted_profile_is_safe() -> None:
    detection_id = "17.000000005:0"
    registry = DetectionRegistry(ttl_s=5.0)
    registry.remember(_array(detection_id))
    use_case = RecordingUseCase()
    binding = PickAndPlaceBinding(use_case=use_case, registry=registry, refusal="wired")
    web, _, _ = _client(binding)
    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 202
    deadline = time.monotonic() + 2.0
    while not use_case.profiles and time.monotonic() < deadline:
        time.sleep(0.01)
    assert use_case.profiles == [MotionProfile.SAFE]


def test_unknown_motion_profile_is_422() -> None:
    with pytest.raises(ValidationError):
        PickAndPlaceRequest.model_validate({"detection_id": "det-1", "motion_profile": "blend"})


def test_label_only_body_is_422_not_404() -> None:
    """A label is not an operator-click field. Extra keys fail closed as 422."""

    web, _, _ = _client()
    reply = web.post("/api/tasks/pick_and_place", json={"label": "hammer"})
    assert reply.status_code == 422
    with pytest.raises(ValidationError):
        PickAndPlaceRequest.model_validate({"label": "hammer"})


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"detection_id": ""},
        {"detection_id": "det-1", "label": "hammer"},
        {"detection_id": "det-1", "chosen_by": "operator"},
        {"detection_id": "det-1", "motion_profile": "blend"},
        {"detection_id": "det-1", "pose": {"x": 0.0, "y": 0.0, "z": 0.0}},
        {"detection_id": "det-1", "speed_ratio": 0.2},
        {"detection_id": "det-1", "accel_ratio": 0.2},
        {"detection_id": "det-1", "force_n": 20.0},
        {"detection_id": "det-1", "width_m": 0.04},
        {"detection_id": "det-1", "stage": "grasp"},
        {"chosen_by": "automatic"},
        {"label": "hammer"},
    ],
)
def test_request_rejects_empty_label_extra_and_coordinates(payload: dict) -> None:
    with pytest.raises(ValidationError):
        PickAndPlaceRequest.model_validate(payload)


def test_http_rejects_undeclared_ros_fields() -> None:
    """A click must not smuggle ExecuteMotionStage / GripperCommand keys."""

    web, _, _ = _client()
    reply = web.post(
        "/api/tasks/pick_and_place",
        json={
            "detection_id": "17.000000005:0",
            "speed_ratio": 0.2,
            "force_n": 20.0,
            "pose": {"x": 0.1, "y": 0.0, "z": 0.4},
        },
    )
    assert reply.status_code == 422


def test_accepted_body_is_only_task_id() -> None:
    accepted = PickAndPlaceAccepted(task_id="pick_and_place:req")
    assert accepted.model_dump() == {"task_id": "pick_and_place:req"}


def test_grasp_verify_is_not_an_http_path() -> None:
    web, _, _ = _client()
    reply = web.post("/api/grasp/verify", json={})
    assert reply.status_code == 404


def test_stopped_perception_is_refused_by_name() -> None:
    """A safe stop leaves the worker down; the click must say so, not the planner.

    09-09: after a stop, this endpoint accepted the click and the task failed
    with "no feasible grasp candidate" - true of the candidates and wrong about
    the cause. The refusal names the state, and the use case is never reached.
    """

    use_case = RecordingUseCase()
    binding = PickAndPlaceBinding(use_case=use_case, registry=DetectionRegistry(ttl_s=5.0))
    binding.registry.remember(_array("17.5:0"))
    client, _binding, _state = _client(binding, perception_running=False)

    response = client.post("/api/tasks/pick_and_place", json={"detection_id": "17.5:0"})

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "perception_stopped"
    assert "stopped" in body["message"]
    assert use_case.calls == [], "a refused click must not start a task"


def test_http_click_descends_to_the_candidate_z_and_requires_grip() -> None:
    """Operator POST does not carry a pose; the planner's Z is the movel target.

    This VM has no Doosan. The substitute is the same HTTP admission path the
    cockpit uses, then the use case's GRASP ``grasp_z_offset_m`` and the fake
    gripper's ``grip_detected`` (the device bit the worker refuses without).
    """

    detection_id = "17.000000005:0"
    z_target_m = 0.347
    planned = GraspCandidate(
        frame_id="base_link",
        stamp_sec=17,
        stamp_nanosec=5,
        detection_id=detection_id,
        label="hammer",
        position_m=(0.412, -0.088, z_target_m),
        orientation_xyzw=(0.0, 0.0, 0.0, 1.0),
        width_m=0.018,
        quality=0.9,
        strategy="geometry-1d-pca-rg2",
    )
    motion = FakeMotionExecutor()
    gripper = FakeGripper()
    use_case = PickAndPlaceUseCase(
        config=PickAndPlaceConfig(
            pre_grasp_offset_mm=100.0,
            pre_close_ratio=1.5,
            attempt_budget=1,
            speed_ratio=0.2,
            accel_ratio=0.2,
            max_age_ms=200.0,
            rg2_stroke_max_m=0.110,
            grip_force_n=20.0,
            motion_timeout_ms=20_000,
            place_pose_mm=None,
        ),
        planner=FakeGraspPlanner(candidates_by_call=[(planned,)]),
        motion=motion,
        gripper=gripper,
        probe=FakeRobotStateProbe(standby=True),
        review=FakeReviewGate(),
        progress=FakeProgressSink(),
        robot=FakeRobotControl(
            observed=RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE)
        ),
        runtime=RuntimeStateStore(),
        id_factory=lambda: "http-descend",
    )
    registry = DetectionRegistry(ttl_s=3.0)
    registry.remember(_array(detection_id))
    binding = PickAndPlaceBinding(use_case=use_case, registry=registry, refusal="wired")
    web, _, _ = _client(binding)

    reply = web.post("/api/tasks/pick_and_place", json={"detection_id": detection_id})
    assert reply.status_code == 202

    deadline = time.monotonic() + 2.0
    while "close:0.000" not in gripper.calls and time.monotonic() < deadline:
        time.sleep(0.01)

    assert motion.stages[:2] == [MotionStage.PRE_GRASP, MotionStage.GRASP]
    assert motion.grasp_z_offsets_m[1] == 0.0
    assert planned.position_m[2] == pytest.approx(z_target_m)
    assert gripper.calls[:3] == ["preclose:0.030", "close:0.000", "close:0.029"]
    assert gripper._last_close is not None
    assert gripper._last_close.grip_detected is True
