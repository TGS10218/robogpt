"""DeliveryUseCase orchestrating the 10-step handover scenario (Track D)."""

from __future__ import annotations

import asyncio
import logging
from typing import Final

from rokey_p2.domain.delivery import (
    INTERMEDIATE_JOINTS_DEG,
    LIFT_HEIGHT_M,
    SCAN_J5_MAX_DEG,
    SCAN_J5_MIN_DEG,
    DeliveryRequest,
    DeliveryState,
    DeliveryStatus,
    DeliveryStep,
    DeliveryTargetPose,
    PersonLocation,
    compute_force_magnitude_delta,
    compute_handover_orientation,
    compute_reach_position,
)
from rokey_p2.ports.delivery import (
    DeliveryGraspPlannerPort,
    DeliveryPersonVisionPort,
    DeliveryRobotControlPort,
)

LOGGER = logging.getLogger("rokey_p2.delivery")
FORCE_CHECK_INTERVAL_S: Final[float] = 0.05  # 20 Hz
WAIT_PULL_TIMEOUT_S: Final[float] = 30.0


class DeliveryUseCase:
    """State machine for orchestrating human handover delivery."""

    def __init__(
        self,
        *,
        robot: DeliveryRobotControlPort,
        vision: DeliveryPersonVisionPort,
        grasp_planner: DeliveryGraspPlannerPort,
    ) -> None:
        self._robot = robot
        self._vision = vision
        self._grasp_planner = grasp_planner
        self._state = DeliveryState()
        self._cancel_requested = False

    @property
    def state(self) -> DeliveryState:
        return self._state

    def cancel(self) -> None:
        """Signal the delivery state machine to stop as soon as possible."""
        self._cancel_requested = True
        LOGGER.info("Delivery cancellation requested.")

    def _check_cancelled(self) -> bool:
        if self._cancel_requested:
            self._state = DeliveryState(
                status=DeliveryStatus.CANCELLED,
                step=DeliveryStep.CANCELLED,
                target_item=self._state.target_item,
                error_message="Operation cancelled by operator.",
            )
            return True
        return False

    async def execute(self, request: DeliveryRequest) -> DeliveryState:
        """Run the 10-step delivery sequence."""
        self._cancel_requested = False
        self._state = DeliveryState(
            status=DeliveryStatus.RUNNING,
            step=DeliveryStep.STEP_1_REQUEST,
            target_item=request.target_item,
        )

        try:
            # Step 1: Request tool
            LOGGER.info("Step 1: Request tool '%s'", request.target_item)
            if self._check_cancelled():
                return self._state

            # Step 2: Plan grasp (human zone excluded, +Y aligned)
            self._state = self._state.model_copy(update={"step": DeliveryStep.STEP_2_PLAN_GRASP})
            LOGGER.info("Step 2: Planning delivery grasp for '%s'", request.target_item)
            grasp_pose = await self._grasp_planner.plan_grasp(request.target_item)
            if grasp_pose is None:
                return self._fail("No valid grasp pose found for target object.")
            if self._check_cancelled():
                return self._state

            # Step 3: Pick object and lift 50mm
            self._state = self._state.model_copy(update={"step": DeliveryStep.STEP_3_PICK_AND_LIFT})
            LOGGER.info("Step 3: Picking object and lifting 50mm")
            await self._robot.control_gripper(open_gripper=True)
            ok = await self._robot.move_line(
                grasp_pose.position_m,
                grasp_pose.orientation_xyzw,
            )
            if not ok:
                return self._fail("Failed to move to grasp pose.")
            await self._robot.control_gripper(open_gripper=False)

            gx, gy, gz = grasp_pose.position_m
            lift_pos = (gx, gy, gz + LIFT_HEIGHT_M)
            ok = await self._robot.move_line(lift_pos, grasp_pose.orientation_xyzw)
            if not ok:
                return self._fail("Failed to lift after grip.")
            if self._check_cancelled():
                return self._state

            # Step 4: Move to intermediate pose
            self._state = self._state.model_copy(
                update={"step": DeliveryStep.STEP_4_MOVE_INTERMEDIATE}
            )
            LOGGER.info("Step 4: Moving to intermediate joint pose %s", INTERMEDIATE_JOINTS_DEG)
            ok = await self._robot.move_joint(INTERMEDIATE_JOINTS_DEG)
            if not ok:
                return self._fail("Failed to move to intermediate pose.")
            if self._check_cancelled():
                return self._state

            # Step 5: Scan person with J5
            self._state = self._state.model_copy(update={"step": DeliveryStep.STEP_5_SCAN_PERSON})
            LOGGER.info("Step 5: Scanning for person with J5 panning")
            person = await self._scan_and_detect_person()
            if person is None:
                return self._fail("No person detected during J5 scan.")
            self._state = self._state.model_copy(update={"person_location": person})
            if self._check_cancelled():
                return self._state

            # Step 6: Reach toward person (30cm standoff, safe height, horizontal attitude)
            self._state = self._state.model_copy(update={"step": DeliveryStep.STEP_6_REACH_PERSON})
            LOGGER.info(
                "Step 6: Reaching toward person at (%f, %f, %f)",
                person.x_m,
                person.y_m,
                person.z_m,
            )
            reach_pos = compute_reach_position(
                person.x_m,
                person.y_m,
                person.z_m,
                standoff_m=request.standoff_m,
                chest_z_offset_m=request.chest_z_offset_m,
                min_safe_z_m=request.min_safe_z_m,
            )
            reach_q = compute_handover_orientation(person.x_m, person.y_m, tilt_deg=0.0)
            self._state = self._state.model_copy(
                update={"target_pose": DeliveryTargetPose(reach_pos, reach_q)}
            )
            ok = await self._robot.move_line(reach_pos, reach_q)
            if not ok:
                return self._fail("Failed to reach person standoff pose.")
            if self._check_cancelled():
                return self._state

            # Step 7: Tilt tool along +X axis (+15~20 deg)
            self._state = self._state.model_copy(update={"step": DeliveryStep.STEP_7_TILT_TOOL})
            LOGGER.info("Step 7: Tilting tool +X axis by %f deg", request.tilt_deg)
            tilt_q = compute_handover_orientation(person.x_m, person.y_m, tilt_deg=request.tilt_deg)
            self._state = self._state.model_copy(
                update={"target_pose": DeliveryTargetPose(reach_pos, tilt_q)}
            )
            ok = await self._robot.move_line(reach_pos, tilt_q)
            if not ok:
                return self._fail("Failed to tilt tool for handover.")
            if self._check_cancelled():
                return self._state

            # Step 8: Monitor pulling force and release
            self._state = self._state.model_copy(
                update={"step": DeliveryStep.STEP_8_WAIT_PULL_RELEASE}
            )
            LOGGER.info(
                "Step 8: Waiting for human pull force (threshold: %f N)",
                request.pull_threshold_n,
            )
            pull_detected = await self._wait_for_pull_force(
                threshold_n=request.pull_threshold_n,
                timeout_s=WAIT_PULL_TIMEOUT_S,
            )
            if not pull_detected:
                return self._fail("Handover pull detection timed out.")

            LOGGER.info("Step 8: Pull force detected! Releasing gripper.")
            await self._robot.control_gripper(open_gripper=True)
            if self._check_cancelled():
                return self._state

            # Step 9: Retract to intermediate pose
            self._state = self._state.model_copy(
                update={"step": DeliveryStep.STEP_9_RETRACT_INTERMEDIATE}
            )
            LOGGER.info("Step 9: Retracting to intermediate joint pose")
            ok = await self._robot.move_joint(INTERMEDIATE_JOINTS_DEG)
            if not ok:
                return self._fail("Failed to retract to intermediate pose.")
            if self._check_cancelled():
                return self._state

            # Step 10: Home pose
            self._state = self._state.model_copy(update={"step": DeliveryStep.STEP_10_HOME})
            LOGGER.info("Step 10: Returning to home pose")
            ok = await self._robot.move_home()
            if not ok:
                return self._fail("Failed to return to home pose.")

            self._state = self._state.model_copy(
                update={
                    "status": DeliveryStatus.COMPLETED,
                    "step": DeliveryStep.COMPLETED,
                }
            )
            LOGGER.info("Delivery sequence completed successfully.")
            return self._state

        except Exception as exc:
            LOGGER.exception("Unexpected error during delivery execution: %s", exc)
            return self._fail(f"Unexpected error: {exc}")

    async def _scan_and_detect_person(self) -> PersonLocation | None:
        """Scan J5 from 0 -> -45 -> +45 deg while monitoring vision detection."""
        # Initial check at 0 deg
        person = await self._vision.detect_person(timeout_s=1.0)
        if person is not None:
            return person

        # Scan to -45 deg
        j_min = (
            INTERMEDIATE_JOINTS_DEG[0],
            INTERMEDIATE_JOINTS_DEG[1],
            INTERMEDIATE_JOINTS_DEG[2],
            INTERMEDIATE_JOINTS_DEG[3],
            SCAN_J5_MIN_DEG,
            INTERMEDIATE_JOINTS_DEG[5],
        )
        await self._robot.move_joint(j_min)
        person = await self._vision.detect_person(timeout_s=1.0)
        if person is not None:
            return person

        # Scan to +45 deg
        j_max = (
            INTERMEDIATE_JOINTS_DEG[0],
            INTERMEDIATE_JOINTS_DEG[1],
            INTERMEDIATE_JOINTS_DEG[2],
            INTERMEDIATE_JOINTS_DEG[3],
            SCAN_J5_MAX_DEG,
            INTERMEDIATE_JOINTS_DEG[5],
        )
        await self._robot.move_joint(j_max)
        person = await self._vision.detect_person(timeout_s=1.0)
        return person

    async def _wait_for_pull_force(self, *, threshold_n: float, timeout_s: float) -> bool:
        """Sample force at 20 Hz until delta > threshold_n or timeout."""
        f_base_full = await self._robot.read_tool_force()
        f_base = f_base_full[:3] if f_base_full is not None else (0.0, 0.0, 0.0)

        elapsed = 0.0
        while elapsed < timeout_s:
            if self._cancel_requested:
                return False
            await asyncio.sleep(FORCE_CHECK_INTERVAL_S)
            elapsed += FORCE_CHECK_INTERVAL_S

            f_cur_full = await self._robot.read_tool_force()
            if f_cur_full is None:
                continue

            delta = compute_force_magnitude_delta(f_cur_full[:3], f_base)
            if delta >= threshold_n:
                LOGGER.info("Measured force delta %.2f N >= threshold %.2f N", delta, threshold_n)
                return True

        return False

    def _fail(self, message: str) -> DeliveryState:
        LOGGER.error("Delivery failed: %s", message)
        self._state = self._state.model_copy(
            update={
                "status": DeliveryStatus.FAILED,
                "step": DeliveryStep.FAILED,
                "error_message": message,
            }
        )
        return self._state
