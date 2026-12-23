"""Tests for delivery domain math, DeliveryUseCase state machine, and HTTP endpoints."""

from __future__ import annotations

import asyncio
import math

import pytest
from fastapi.testclient import TestClient

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.delivery_http import DeliveryBinding
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.delivery import DeliveryUseCase
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.delivery import (
    INTERMEDIATE_JOINTS_DEG,
    MIN_SAFE_DELIVERY_Z_M,
    DeliveryRequest,
    DeliveryStatus,
    DeliveryStep,
    DeliveryTargetPose,
    PersonLocation,
    compute_force_magnitude_delta,
    compute_handover_orientation,
    compute_reach_position,
)

# --- 1. Geometry and Math Unit Tests ---


def test_compute_reach_position_straight() -> None:
    reach = compute_reach_position(1.0, 0.0, 0.5, standoff_m=0.30, chest_z_offset_m=-0.10)
    assert pytest.approx(reach[0]) == 0.70
    assert pytest.approx(reach[1]) == 0.0
    assert pytest.approx(reach[2]) == 0.40


def test_compute_reach_position_diagonal() -> None:
    reach = compute_reach_position(1.0, 1.0, 0.5, standoff_m=0.30, chest_z_offset_m=-0.10)
    d_xy = math.hypot(1.0, 1.0)
    expected_x = 1.0 - 0.30 * (1.0 / d_xy)
    expected_y = 1.0 - 0.30 * (1.0 / d_xy)
    assert pytest.approx(reach[0]) == expected_x
    assert pytest.approx(reach[1]) == expected_y
    assert pytest.approx(reach[2]) == 0.40


def test_compute_reach_position_safe_min_z_enforced() -> None:
    reach = compute_reach_position(
        1.0, 0.0, 0.15, standoff_m=0.30, chest_z_offset_m=-0.10, min_safe_z_m=MIN_SAFE_DELIVERY_Z_M
    )
    assert pytest.approx(reach[2]) == MIN_SAFE_DELIVERY_Z_M
    assert reach[2] > 0.100


def test_compute_reach_position_origin_error() -> None:
    with pytest.raises(ValueError, match="too close"):
        compute_reach_position(0.0, 0.0, 1.0)


def test_compute_handover_orientation() -> None:
    q_no_tilt = compute_handover_orientation(2.0, 0.0, tilt_deg=0.0)
    assert pytest.approx(q_no_tilt[0]) == 0.0
    assert pytest.approx(q_no_tilt[1]) == 0.0
    assert pytest.approx(q_no_tilt[2]) == 0.0
    assert pytest.approx(q_no_tilt[3]) == 1.0

    q_tilt = compute_handover_orientation(2.0, 0.0, tilt_deg=20.0)
    half_rad = math.radians(20.0) * 0.5
    assert pytest.approx(q_tilt[0]) == math.sin(half_rad)
    assert pytest.approx(q_tilt[3]) == math.cos(half_rad)


def test_compute_force_magnitude_delta() -> None:
    f_cur = (10.0, 2.0, 5.0)
    f_base = (7.0, 2.0, 1.0)
    delta = compute_force_magnitude_delta(f_cur, f_base)
    assert pytest.approx(delta) == 5.0


# --- 2. Fake Ports for UseCase Testing ---


class FakeDeliveryRobot:
    def __init__(self) -> None:
        self.joint_moves: list[tuple[float, ...]] = []
        self.line_moves: list[
            tuple[tuple[float, float, float], tuple[float, float, float, float]]
        ] = []
        self.gripper_states: list[bool] = []
        self.home_called = False
        self.forces: list[tuple[float, float, float, float, float, float]] = [
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        ]
        self.force_index = 0

    async def move_joint(
        self,
        target_deg: tuple[float, float, float, float, float, float],
        *,
        speed_ratio: float = 0.2,
        timeout_ms: int = 10000,
    ) -> bool:
        await asyncio.sleep(0.005)
        self.joint_moves.append(target_deg)
        return True

    async def move_line(
        self,
        position_m: tuple[float, float, float],
        orientation_xyzw: tuple[float, float, float, float],
        *,
        speed_ratio: float = 0.2,
        timeout_ms: int = 10000,
    ) -> bool:
        await asyncio.sleep(0.005)
        self.line_moves.append((position_m, orientation_xyzw))
        return True

    async def read_tool_force(self) -> tuple[float, float, float, float, float, float] | None:
        idx = min(self.force_index, len(self.forces) - 1)
        res = self.forces[idx]
        self.force_index += 1
        return res

    async def control_gripper(self, *, open_gripper: bool) -> bool:
        self.gripper_states.append(open_gripper)
        return True

    async def move_home(self) -> bool:
        self.home_called = True
        return True


class FakeDeliveryVision:
    def __init__(self, person: PersonLocation | None = None) -> None:
        self.person = person

    async def detect_person(self, *, timeout_s: float = 5.0) -> PersonLocation | None:
        return self.person


class FakeDeliveryGraspPlanner:
    def __init__(self, pose: DeliveryTargetPose | None = None) -> None:
        self.pose = pose

    async def plan_grasp(self, target_item: str) -> DeliveryTargetPose | None:
        return self.pose


# --- 3. DeliveryUseCase State Machine Tests ---


def test_delivery_usecase_full_flow_success() -> None:
    async def _test() -> None:
        robot = FakeDeliveryRobot()
        robot.forces = [
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            (6.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        ]
        person = PersonLocation(x_m=0.8, y_m=0.0, z_m=0.5)
        vision = FakeDeliveryVision(person=person)
        grasp_pose = DeliveryTargetPose((0.3, 0.1, 0.05), (0.0, 0.0, 0.0, 1.0))
        planner = FakeDeliveryGraspPlanner(pose=grasp_pose)

        use_case = DeliveryUseCase(robot=robot, vision=vision, grasp_planner=planner)
        req = DeliveryRequest(target_item="screwdriver", standoff_m=0.30, tilt_deg=15.0)

        final_state = await use_case.execute(req)

        assert final_state.status is DeliveryStatus.COMPLETED
        assert final_state.step is DeliveryStep.COMPLETED
        assert robot.home_called is True
        assert INTERMEDIATE_JOINTS_DEG in robot.joint_moves
        assert False in robot.gripper_states
        assert True in robot.gripper_states

    asyncio.run(_test())


def test_delivery_usecase_fails_when_grasp_not_found() -> None:
    async def _test() -> None:
        robot = FakeDeliveryRobot()
        vision = FakeDeliveryVision(person=PersonLocation(x_m=0.8, y_m=0.0, z_m=0.5))
        planner = FakeDeliveryGraspPlanner(pose=None)

        use_case = DeliveryUseCase(robot=robot, vision=vision, grasp_planner=planner)
        req = DeliveryRequest(target_item="wrench")

        final_state = await use_case.execute(req)
        assert final_state.status is DeliveryStatus.FAILED
        assert "No valid grasp pose" in final_state.error_message

    asyncio.run(_test())


def test_delivery_usecase_fails_when_person_not_detected() -> None:
    async def _test() -> None:
        robot = FakeDeliveryRobot()
        vision = FakeDeliveryVision(person=None)
        grasp_pose = DeliveryTargetPose((0.3, 0.1, 0.05), (0.0, 0.0, 0.0, 1.0))
        planner = FakeDeliveryGraspPlanner(pose=grasp_pose)

        use_case = DeliveryUseCase(robot=robot, vision=vision, grasp_planner=planner)
        req = DeliveryRequest(target_item="wrench")

        final_state = await use_case.execute(req)
        assert final_state.status is DeliveryStatus.FAILED
        assert "No person detected" in final_state.error_message

    asyncio.run(_test())


def test_delivery_usecase_cancel() -> None:
    async def _test() -> None:
        robot = FakeDeliveryRobot()
        robot.forces = [(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)] * 100
        person = PersonLocation(x_m=0.8, y_m=0.0, z_m=0.5)
        vision = FakeDeliveryVision(person=person)
        grasp_pose = DeliveryTargetPose((0.3, 0.1, 0.05), (0.0, 0.0, 0.0, 1.0))
        planner = FakeDeliveryGraspPlanner(pose=grasp_pose)

        use_case = DeliveryUseCase(robot=robot, vision=vision, grasp_planner=planner)
        req = DeliveryRequest(target_item="drill")

        task = asyncio.create_task(use_case.execute(req))
        await asyncio.sleep(0.01)
        use_case.cancel()

        final_state = await task
        assert final_state.status is DeliveryStatus.CANCELLED

    asyncio.run(_test())


# --- 4. HTTP API Endpoint Tests ---


def test_delivery_http_routes() -> None:
    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(),
        policy=RobotControlPolicy(),
    )
    lifecycle = RuntimeLifecycle(
        state=state,
        robot=FakeRobotSafety(),
        supervisor=FakeProcessSupervisor(),
        robot_mode_getter=lambda: False,
    )
    auth = OperatorAuthenticator(enabled=True, token="test-operator")
    view_auth = ViewAuthenticator(enabled=True, token="test-view", operator=auth)

    robot = FakeDeliveryRobot()
    robot.forces = [
        (0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        (6.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    ]
    vision = FakeDeliveryVision(person=PersonLocation(x_m=0.8, y_m=0.0, z_m=0.5))
    planner = FakeDeliveryGraspPlanner(
        pose=DeliveryTargetPose((0.3, 0.1, 0.05), (0.0, 0.0, 0.0, 1.0))
    )
    use_case = DeliveryUseCase(robot=robot, vision=vision, grasp_planner=planner)
    binding = DeliveryBinding(use_case=use_case)

    app = create_app(
        state=state,
        lifecycle=lifecycle,
        control=control,
        authenticator=auth,
        view_authenticator=view_auth,
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        delivery=binding,
    )

    client = TestClient(app)

    # 1. Check initial delivery status
    res = client.get("/api/delivery/status", headers={"X-View-Token": "test-view"})
    assert res.status_code == 200
    assert res.json()["status"] == "idle"

    # 2. Trigger delivery
    res = client.post(
        "/api/delivery/start",
        headers={"X-Operator-Token": "test-operator"},
        json={"target_item": "hammer"},
    )
    assert res.status_code == 202
    data = res.json()
    assert data["ok"] is True
    assert data["target_item"] == "hammer"
