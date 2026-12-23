"""Tests for MoveJoint service logic, DsrDriver move_joint, and tool_force interfaces."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_robot.dispatch import (  # noqa: E402
    CODE_CANCELLED,
    CODE_COMPLETED,
    CODE_DSR_FAILED,
    CODE_INVALID_COMMAND,
    CODE_MOTION_IN_FLIGHT,
    CODE_NOT_CONNECTED,
    CODE_OK,
    CODE_TIMED_OUT,
    DriverResult,
    MotionSlot,
    handle_move_joint,
)
from rokey_p2_robot.dsr import DsrDriver, NullDriver  # noqa: E402


class FakeMoveDriver:
    def __init__(self) -> None:
        self.ready = True
        self.motion_state = "idle"
        self.current_posj: list[float] = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        self.send_calls: list[dict[str, Any]] = []
        self.fail_send = False
        self.tool_force: tuple[float, float, float, float, float, float] | None = (
            1.0,
            2.0,
            3.0,
            0.1,
            0.2,
            0.3,
        )

    def is_ready(self) -> bool:
        return self.ready

    def home(self, speed_ratio: float) -> DriverResult:
        del speed_ratio
        return DriverResult(True, CODE_OK)

    def jog(self, axis: str, distance: float, speed_ratio: float) -> DriverResult:
        del axis, distance, speed_ratio
        return DriverResult(True, CODE_OK)

    def stop(self) -> DriverResult:
        self.motion_state = "stopped"
        return DriverResult(True, CODE_OK)

    def emergency_stop(self) -> DriverResult:
        self.motion_state = "stopped"
        return DriverResult(True, CODE_OK)

    def send_move_joint(
        self, posj: list[float], speed_ratio: float, accel_ratio: float
    ) -> DriverResult:
        self.send_calls.append(
            {"posj": list(posj), "speed_ratio": speed_ratio, "accel_ratio": accel_ratio}
        )
        if self.fail_send:
            return DriverResult(False, CODE_DSR_FAILED, "simulated send failure")
        return DriverResult(True, CODE_OK, "amovej sent")

    def read_tool_force(
        self, ref: int = 1
    ) -> tuple[float, float, float, float, float, float] | None:
        del ref
        return self.tool_force

    def read_posj(self) -> tuple[float, ...] | None:
        return tuple(self.current_posj)

    def read_motion_state(self) -> str:
        return self.motion_state


class TestHandleMoveJoint:
    def test_rejects_target_deg_with_wrong_length(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        outcome = handle_move_joint([0.0, 0.0], 0.2, 0.2, 1000, slot, driver)
        assert outcome.success is False
        assert outcome.code == CODE_INVALID_COMMAND
        assert not slot.occupied
        assert driver.send_calls == []

    def test_rejects_speed_ratio_out_of_range(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

        too_low = handle_move_joint(target, 0.04, 0.2, 1000, slot, driver)
        assert too_low.success is False
        assert too_low.code == CODE_INVALID_COMMAND

        too_high = handle_move_joint(target, 0.51, 0.2, 1000, slot, driver)
        assert too_high.success is False
        assert too_high.code == CODE_INVALID_COMMAND
        assert not slot.occupied
        assert driver.send_calls == []

    def test_rejects_accel_ratio_out_of_range(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

        too_low = handle_move_joint(target, 0.2, 0.04, 1000, slot, driver)
        assert too_low.success is False
        assert too_low.code == CODE_INVALID_COMMAND

        too_high = handle_move_joint(target, 0.2, 0.51, 1000, slot, driver)
        assert too_high.success is False
        assert too_high.code == CODE_INVALID_COMMAND
        assert not slot.occupied
        assert driver.send_calls == []

    def test_rejects_when_driver_not_connected(self) -> None:
        driver = FakeMoveDriver()
        driver.ready = False
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

        outcome = handle_move_joint(target, 0.2, 0.2, 1000, slot, driver)
        assert outcome.success is False
        assert outcome.code == CODE_NOT_CONNECTED
        assert not slot.occupied
        assert driver.send_calls == []

    def test_rejects_when_slot_occupied(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        assert slot.acquire() is True
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

        outcome = handle_move_joint(target, 0.2, 0.2, 1000, slot, driver)
        assert outcome.success is False
        assert outcome.code == CODE_MOTION_IN_FLIGHT
        assert driver.send_calls == []

    def test_handles_send_failure(self) -> None:
        driver = FakeMoveDriver()
        driver.fail_send = True
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

        outcome = handle_move_joint(target, 0.2, 0.2, 1000, slot, driver)
        assert outcome.success is False
        assert outcome.code == CODE_DSR_FAILED
        assert not slot.occupied
        assert len(driver.send_calls) == 1

    def test_successful_settled_completion(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]
        driver.current_posj = list(target)

        outcome = handle_move_joint(
            target,
            0.2,
            0.2,
            1000,
            slot,
            driver,
            poll_interval_sec=0.001,
            settled_samples=2,
        )
        assert outcome.success is True
        assert outcome.code == CODE_COMPLETED
        assert not slot.occupied
        assert len(driver.send_calls) == 1
        assert driver.send_calls[0]["posj"] == target

    def test_rejects_non_positive_timeout_ms(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

        outcome_zero = handle_move_joint(target, 0.2, 0.2, 0, slot, driver)
        assert outcome_zero.success is False
        assert outcome_zero.code == CODE_INVALID_COMMAND
        assert "timeout_ms must be positive" in outcome_zero.detail

        outcome_neg = handle_move_joint(target, 0.2, 0.2, -100, slot, driver)
        assert outcome_neg.success is False
        assert outcome_neg.code == CODE_INVALID_COMMAND
        assert not slot.occupied
        assert driver.send_calls == []

    def test_times_out_when_target_not_reached(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]
        driver.current_posj = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]  # Far from target

        outcome = handle_move_joint(
            target,
            0.2,
            0.2,
            50,  # 50ms timeout
            slot,
            driver,
            poll_interval_sec=0.01,
        )
        assert outcome.success is False
        assert outcome.code == CODE_TIMED_OUT
        assert not slot.occupied
        assert driver.motion_state == "stopped"

    def test_detects_cancelled_motion(self) -> None:
        driver = FakeMoveDriver()
        slot = MotionSlot()
        target = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]
        driver.current_posj = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        driver.motion_state = "stopped"

        outcome = handle_move_joint(
            target,
            0.2,
            0.2,
            500,
            slot,
            driver,
            poll_interval_sec=0.001,
        )
        assert outcome.success is False
        assert outcome.code == CODE_CANCELLED
        assert not slot.occupied


class TestDsrDriverMoveJointAndForce:
    def test_dsr_driver_send_move_joint(self) -> None:
        class Api:
            def __init__(self) -> None:
                self.calls: list[dict[str, Any]] = []

            def amovej(self, pos: list[float], vel: float, acc: float) -> int:
                self.calls.append({"pos": pos, "vel": vel, "acc": acc})
                return 0

        api = Api()
        driver = DsrDriver(api)
        target = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        result = driver.send_move_joint(target, 0.2, 0.3)
        assert result.success is True
        assert result.code == CODE_OK
        assert len(api.calls) == 1
        assert api.calls[0]["pos"] == target
        assert api.calls[0]["vel"] == 20.0
        assert api.calls[0]["acc"] == 30.0

    def test_dsr_driver_read_tool_force(self) -> None:
        class Api:
            def get_tool_force(self, ref: int) -> list[float]:
                assert ref == 1
                return [10.0, -5.0, 2.5, 0.1, 0.2, 0.3]

        api = Api()
        driver = DsrDriver(api)
        force = driver.read_tool_force(ref=1)
        assert force == (10.0, -5.0, 2.5, 0.1, 0.2, 0.3)

    def test_dsr_driver_read_tool_force_none_on_error(self) -> None:
        class Api:
            def get_tool_force(self, ref: int) -> int:
                del ref
                return -1  # error code

        api = Api()
        driver = DsrDriver(api)
        assert driver.read_tool_force() is None

    def test_null_driver_returns_safe_defaults(self) -> None:
        driver = NullDriver()
        assert driver.is_ready() is False
        assert driver.send_move_joint([0.0] * 6, 0.2, 0.2).success is False
        assert driver.send_move_joint([0.0] * 6, 0.2, 0.2).code == CODE_NOT_CONNECTED
        assert driver.read_tool_force() is None
        assert driver.read_posj() is None
        assert driver.read_motion_state() == "unknown"
