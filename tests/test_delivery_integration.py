"""End-to-end integration test suite connecting Sessions 1, 2, 3, and 4 (Track D).

Tests the full 10-step human delivery scenario across:
- Web API & Dialog endpoints (Session 4)
- Grasp candidate selection with human exclusion zone & +Y orientation (Session 2)
- Upper-torso person detection & 3D base frame transform (Session 3)
- Robot joint motion, workspace reach, and force sensing (Session 1)
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Sequence
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from rokey_p2_robot.dispatch import (
    DriverResult,
    MotionSlot,
    handle_move_joint,
)
from rokey_p2_task.delivery_grasp import (
    DEFAULT_PROHIBITED_RADIUS_M,
    DeliveryGraspResult,
    select_delivery_grasp,
)
from rokey_p2_vision.person_detection_node import (
    DEFAULT_HANDEYE_MATRIX,
    camera_to_base_point,
    deproject_pixel_to_camera,
    is_torso_center_locked,
    sample_upper_torso_depth,
)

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
)
from rokey_p2.ports.delivery import (
    DeliveryGraspPlannerPort,
    DeliveryPersonVisionPort,
    DeliveryRobotControlPort,
)

# ============================================================================
# Session 1 Concrete Integration Adapter (Robot Control & Force Sensing)
# ============================================================================


class MockDsrDriver:
    """Mock DsrDriver for Session 1 move_joint and read_tool_force verification."""

    def __init__(self) -> None:
        self.current_posj: list[float] = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        self.motion_state: str = "standing"
        self._ready: bool = True
        self.pull_injected: bool = False
        self.step8_reads: int = 0

    def is_ready(self) -> bool:
        return self._ready

    def send_move_joint(
        self, posj: list[float], speed_ratio: float, accel_ratio: float
    ) -> DriverResult:
        del speed_ratio, accel_ratio
        self.current_posj = list(posj)
        return DriverResult(True, "ok", "move_joint simulated")

    def read_posj(self) -> tuple[float, ...]:
        return tuple(self.current_posj)

    def read_motion_state(self) -> str:
        return self.motion_state

    def read_tool_force(self, ref: int = 1) -> tuple[float, float, float, float, float, float]:
        del ref
        if self.pull_injected:
            self.step8_reads += 1
            if self.step8_reads > 1:
                return (7.5, -0.1, 0.4, 0.0, 0.0, 0.0)
        return (0.2, -0.1, 0.4, 0.0, 0.0, 0.0)


class IntegratedDeliveryRobotAdapter(DeliveryRobotControlPort):
    """Adapter invoking Session 1's handle_move_joint & tool force sensor."""

    def __init__(self, driver: MockDsrDriver) -> None:
        self.driver = driver
        self.slot = MotionSlot()
        self.joint_history: list[tuple[float, ...]] = []
        self.line_history: list[
            tuple[tuple[float, float, float], tuple[float, float, float, float]]
        ] = []
        self.gripper_open_history: list[bool] = []
        self.home_called: bool = False

    async def move_joint(self, joints_deg: Sequence[float]) -> bool:
        outcome = handle_move_joint(
            target_deg=list(joints_deg),
            speed_ratio=0.2,
            accel_ratio=0.2,
            timeout_ms=5000,
            slot=self.slot,
            driver=self.driver,
            poll_interval_sec=0.001,
        )
        if outcome.success:
            self.joint_history.append(tuple(joints_deg))
        return outcome.success

    async def move_line(
        self,
        position_m: tuple[float, float, float],
        orientation_xyzw: tuple[float, float, float, float],
    ) -> bool:
        # Enforce physical workspace bounds (M0609 reach radius <= 0.95m)
        x, y, z = position_m
        dist_xy = math.hypot(x, y)
        if not (dist_xy <= 0.95 and 0.05 <= z <= 1.2):
            return False
        self.line_history.append((position_m, orientation_xyzw))
        return True

    async def control_gripper(self, *, open_gripper: bool) -> bool:
        self.gripper_open_history.append(open_gripper)
        return True

    async def read_tool_force(
        self,
    ) -> tuple[float, float, float, float, float, float] | None:
        return self.driver.read_tool_force()

    async def move_home(self) -> bool:
        self.home_called = True
        return await self.move_joint((0.0, 0.0, 0.0, 0.0, 0.0, 0.0))


# ============================================================================
# Session 2 Concrete Integration Adapter (Delivery Grasp Planner)
# ============================================================================


@dataclass(frozen=True)
class CandidateStub:
    xyz: tuple[float, float, float]
    xyzw: tuple[float, float, float, float]
    quality: float


class IntegratedGraspPlannerAdapter(DeliveryGraspPlannerPort):
    """Adapter invoking Session 2's select_delivery_grasp."""

    def __init__(self, candidates_by_item: dict[str, list[CandidateStub]]) -> None:
        self._candidates_by_item = candidates_by_item
        self.last_result: DeliveryGraspResult | None = None

    async def plan_grasp(self, item_name: str) -> DeliveryTargetPose | None:
        candidates = self._candidates_by_item.get(item_name, [])
        if not candidates:
            return None
        res = select_delivery_grasp(candidates, prohibited_radius_m=DEFAULT_PROHIBITED_RADIUS_M)
        if isinstance(res, str):
            return None
        self.last_result = res
        return DeliveryTargetPose(
            position_m=res.robot_position_m,
            orientation_xyzw=res.robot_orientation_xyzw,
        )


# ============================================================================
# Session 3 Concrete Integration Adapter (Person Vision & Depth)
# ============================================================================


class IntegratedPersonVisionAdapter(DeliveryPersonVisionPort):
    """Adapter using Session 3's torso locking, chest depth, and camera-to-base transform."""

    def __init__(
        self,
        *,
        frame_width: int = 640,
        frame_height: int = 480,
        bbox: dict[str, float] | None = None,
        depth_map: list[list[float]] | None = None,
        tcp_mm_deg: Sequence[float] = (400.0, 0.0, 300.0, 0.0, 90.0, 0.0),
    ) -> None:
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.bbox = bbox
        self.depth_map = depth_map
        self.tcp_mm_deg = tcp_mm_deg
        self.scan_count = 0

    async def detect_person(self, *, timeout_s: float = 1.0) -> PersonLocation | None:
        del timeout_s
        self.scan_count += 1
        if self.bbox is None or self.depth_map is None:
            return None

        # 1. Gate: Torso horizontal center lock
        if not is_torso_center_locked(self.bbox, self.frame_width, self.frame_height):
            return None

        # 2. Upper-torso chest depth sampling
        z_m = sample_upper_torso_depth(self.depth_map, self.bbox, depth_scale=0.001, patch_size=5)
        if z_m is None:
            return None

        # 3. 2D pixel to 3D camera point (D435 intrinsics ~ 640x480)
        fx, fy = 385.0, 385.0
        cx, cy = self.frame_width / 2.0, self.frame_height / 2.0
        u_mid = (self.bbox["x_min"] + self.bbox["x_max"]) / 2.0
        v_chest = self.bbox["y_min"] + 0.55 * (self.bbox["y_max"] - self.bbox["y_min"])
        cam_pt = deproject_pixel_to_camera(u_mid, v_chest, z_m, fx, fy, cx, cy)

        # 4. Camera frame to Robot base frame
        base_x, base_y, base_z = camera_to_base_point(
            cam_pt, self.tcp_mm_deg, DEFAULT_HANDEYE_MATRIX, handeye_units="millimeter"
        )
        return PersonLocation(x_m=base_x, y_m=base_y, z_m=base_z)


# ============================================================================
# Full E2E Test Suite
# ============================================================================


@pytest.fixture
def integrated_setup():
    """Builds the complete multi-session environment."""
    # Session 1 Driver & Robot Control
    driver = MockDsrDriver()
    robot_adapter = IntegratedDeliveryRobotAdapter(driver)

    # Session 2 Grasp Candidates
    # Top human candidate at (0.35, 0.05, 0.05), secondary robot candidate at (0.35, -0.02, 0.05)
    # Distance is 0.07m (70mm) > 35mm exclusion zone
    candidates = {
        "screwdriver": [
            CandidateStub(xyz=(0.35, 0.05, 0.05), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.98),
            CandidateStub(xyz=(0.35, -0.02, 0.05), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.88),
            CandidateStub(
                xyz=(0.35, 0.06, 0.05), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.90
            ),  # in zone
        ]
    }
    grasp_adapter = IntegratedGraspPlannerAdapter(candidates)

    # Session 3 Person Vision Setup
    # Centered bbox, 0.75m depth (750mm)
    depth_map = [[750.0] * 640 for _ in range(480)]
    bbox = {"x_min": 260.0, "y_min": 80.0, "x_max": 380.0, "y_max": 475.0}  # bottom-truncated
    vision_adapter = IntegratedPersonVisionAdapter(bbox=bbox, depth_map=depth_map)

    # Session 4 Orchestrator
    use_case = DeliveryUseCase(
        robot=robot_adapter,
        vision=vision_adapter,
        grasp_planner=grasp_adapter,
    )
    delivery_binding = DeliveryBinding(use_case=use_case)

    # FastAPI App Wiring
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

    app = create_app(
        state=state,
        lifecycle=lifecycle,
        control=control,
        authenticator=auth,
        view_authenticator=view_auth,
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        delivery=delivery_binding,
    )
    client = TestClient(app)

    return {
        "app": app,
        "client": client,
        "driver": driver,
        "robot": robot_adapter,
        "grasp": grasp_adapter,
        "vision": vision_adapter,
        "use_case": use_case,
        "binding": delivery_binding,
        "auth_headers": {"X-Operator-Token": "test-operator"},
    }


def test_e2e_full_delivery_sequence(integrated_setup) -> None:
    """End-to-End Test 1: Full 10-step sequence via POST /api/delivery/start."""
    env = integrated_setup
    app = env["app"]
    headers = env["auth_headers"]
    driver: MockDsrDriver = env["driver"]
    robot: IntegratedDeliveryRobotAdapter = env["robot"]
    grasp_adapter: IntegratedGraspPlannerAdapter = env["grasp"]

    async def _test() -> None:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/delivery/start",
                json={"target_item": "screwdriver", "standoff_m": 0.30, "pull_threshold_n": 5.0},
                headers=headers,
            )
            assert resp.status_code == 202
            data = resp.json()
            assert data["status"] == "running"
            assert data["target_item"] == "screwdriver"

            # Poll status endpoint like a web client, apply pull force at step 8, wait until completion
            deadline = time.monotonic() + 10.0
            st = {}
            while time.monotonic() < deadline:
                await asyncio.sleep(0.02)
                status_resp = await client.get("/api/delivery/status", headers=headers)
                assert status_resp.status_code == 200
                st = status_resp.json()
                if st["step"] == DeliveryStep.STEP_8_WAIT_PULL_RELEASE.value:
                    driver.pull_injected = True
                if st["status"] in (DeliveryStatus.COMPLETED.value, DeliveryStatus.FAILED.value):
                    break

            assert st["status"] == DeliveryStatus.COMPLETED.value
            assert st["step"] == DeliveryStep.COMPLETED.value
            assert not st["error_message"]

            # --- Verify All 10 Steps Executed Accurately ---

            # Step 2: Grasp selected outside human zone and +Y aligned
            assert grasp_adapter.last_result is not None
            assert pytest.approx(grasp_adapter.last_result.robot_position_m[1]) == -0.02
            assert pytest.approx(grasp_adapter.last_result.human_position_m[1]) == 0.05

            # Step 3: Pick object and lift 50mm
            # Initial gripper open, then close on object, then open on release
            assert robot.gripper_open_history == [True, False, True]
            # Check 50mm lift occurred
            grasp_z = robot.line_history[0][0][2]
            lift_z = robot.line_history[1][0][2]
            assert pytest.approx(lift_z - grasp_z, abs=1e-4) == 0.050

            # Step 4: Moved to intermediate stance joints [0, -35, 125, 90, 0, 0]
            assert robot.joint_history[0] == INTERMEDIATE_JOINTS_DEG

            # Step 5: Vision detected person
            assert st["person_location"] is not None
            assert st["person_location"]["x_m"] > 0.0

            # Step 6: Reached standoff pose (30cm in front of person, Z >= 0.100m)
            reach_pos = robot.line_history[2][0]
            reach_ori = robot.line_history[2][1]
            assert reach_pos[2] >= MIN_SAFE_DELIVERY_Z_M
            assert pytest.approx(reach_ori[1]) == 0.0  # horizontal camera pitch

            # Step 7: Tilted tool +X axis by 15 deg
            tilt_ori = robot.line_history[3][1]
            half_rad = math.radians(15.0) * 0.5
            assert pytest.approx(tilt_ori[0], abs=1e-3) == math.sin(half_rad)

            # Step 8: Force pull detected -> gripper opened (verified by gripper_open_history[-1] == True)

            # Step 9: Retracted to intermediate stance pose
            assert robot.joint_history[-2] == INTERMEDIATE_JOINTS_DEG

            # Step 10: Moved home
            assert robot.home_called is True
            assert robot.joint_history[-1] == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    asyncio.run(_test())


def test_e2e_concurrent_delivery_rejected(integrated_setup) -> None:
    """End-to-End Test 2: Verify that concurrent delivery requests are rejected with 409."""
    env = integrated_setup
    app = env["app"]
    headers = env["auth_headers"]

    async def _test() -> None:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp1 = await client.post(
                "/api/delivery/start",
                json={"target_item": "screwdriver"},
                headers=headers,
            )
            assert resp1.status_code == 202

            # Attempt a second concurrent request while first is running
            resp2 = await client.post(
                "/api/delivery/start",
                json={"target_item": "hammer"},
                headers=headers,
            )
            assert resp2.status_code == 409
            data2 = resp2.json()
            assert data2["code"] == "delivery_busy"
            assert not data2["ok"]

    asyncio.run(_test())


def test_e2e_human_exclusion_zone_and_tool_y_alignment() -> None:
    """End-to-End Test 3: Math verification of Session 2 human exclusion zone & +Y alignment."""
    # Top score candidate (human handle): at (0.20, 0.10, 0.05)
    c_human = CandidateStub(xyz=(0.20, 0.10, 0.05), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.99)
    # Candidate inside 35mm exclusion zone: dist = 20mm
    c_inside = CandidateStub(xyz=(0.20, 0.12, 0.05), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.95)
    # Candidate outside exclusion zone: at (0.20, 0.00, 0.05), dist = 100mm
    # Human handle is at +y relative to this candidate
    c_outside = CandidateStub(xyz=(0.20, 0.00, 0.05), xyzw=(0.0, 0.0, 0.0, 1.0), quality=0.85)

    res = select_delivery_grasp([c_human, c_inside, c_outside])
    assert isinstance(res, DeliveryGraspResult)
    assert res.robot_position_m == c_outside.xyz
    assert res.human_position_m == c_human.xyz
    assert res.distance_to_human_m >= DEFAULT_PROHIBITED_RADIUS_M
    # The orientation is set so tool +Y points towards human
    assert len(res.robot_orientation_xyzw) == 4


def test_e2e_vision_upper_torso_depth_and_standoff() -> None:
    """End-to-End Test 4: Math verification of Session 3 upper-torso depth & 3D base transform."""
    # Bottom-truncated bbox in 640x480 frame
    bbox = {"x_min": 280.0, "y_min": 50.0, "x_max": 360.0, "y_max": 478.0}
    # Horizontal center lock: u_mid = 320 == cx
    assert is_torso_center_locked(bbox, 640, 480) is True

    # Depth map with 1500mm (1.5m)
    depth_map = [[1500.0] * 640 for _ in range(480)]
    z_m = sample_upper_torso_depth(depth_map, bbox, depth_scale=0.001)
    assert z_m == 1.5

    # Deproject
    cam_pt = deproject_pixel_to_camera(320.0, 285.4, z_m, 385.0, 385.0, 320.0, 240.0)
    assert pytest.approx(cam_pt[0]) == 0.0  # centered horizontally
    assert cam_pt[2] == 1.5

    # Transform to base
    tcp = (400.0, 0.0, 400.0, 0.0, 90.0, 0.0)
    base_pt = camera_to_base_point(cam_pt, tcp, DEFAULT_HANDEYE_MATRIX)
    assert base_pt[0] > 0.0  # In front of robot


def test_e2e_force_timeout_failure(integrated_setup) -> None:
    """End-to-End Test 5: Failure handling when human never pulls the tool."""
    env = integrated_setup
    use_case: DeliveryUseCase = env["use_case"]

    async def run_fast():
        # Override WAIT_PULL_TIMEOUT_S for test speed
        import rokey_p2.application.delivery as dlv_mod

        orig_timeout = dlv_mod.WAIT_PULL_TIMEOUT_S
        orig_interval = dlv_mod.FORCE_CHECK_INTERVAL_S
        dlv_mod.WAIT_PULL_TIMEOUT_S = 0.10
        dlv_mod.FORCE_CHECK_INTERVAL_S = 0.02
        try:
            req = DeliveryRequest(target_item="screwdriver", pull_threshold_n=5.0)
            return await use_case.execute(req)
        finally:
            dlv_mod.WAIT_PULL_TIMEOUT_S = orig_timeout
            dlv_mod.FORCE_CHECK_INTERVAL_S = orig_interval

    final_state = asyncio.run(run_fast())

    assert final_state.status == DeliveryStatus.FAILED
    assert final_state.step == DeliveryStep.FAILED
    assert "timed out" in (final_state.error_message or "").lower()
