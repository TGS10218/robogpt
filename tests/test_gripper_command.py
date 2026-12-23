"""GripperCommand judgment: feedback reach, not write-success.

CI has no ROS and no RG2. Fake hardware stands in for onrobot.RG.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_robot.gripper import (  # noqa: E402
    MODE_CLOSE,
    GripperRequest,
    GripThresholds,
    handle_gripper_command,
)


def _pause(_seconds: float) -> None:
    return


class FakeRg2:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.write_ok = True
        self.width_mm: float | None = 85.0
        self.status: list[int] | None = [0, 0, 0, 0, 0, 0, 0]
        self.busy_reads_left = 0

    def open_gripper(self) -> bool:
        self.calls.append(("open_gripper", None))
        return self.write_ok

    def move_gripper(self, width_register: int, force_register: int) -> bool:
        self.calls.append(("move_gripper", (width_register, force_register)))
        return self.write_ok

    def get_width(self) -> float | None:
        self.calls.append(("get_width", None))
        return self.width_mm

    def get_status(self) -> list[int] | None:
        self.calls.append(("get_status", None))
        if self.status is None:
            return None
        if self.busy_reads_left > 0:
            self.busy_reads_left -= 1
            busy = list(self.status)
            busy[0] = 1
            return busy
        return list(self.status)

    def get_width_with_offset(self) -> float:
        raise AssertionError("get_width_with_offset must not be used for final_width_m")


THRESHOLDS = GripThresholds(empty_hand_width_m=0.0105, margin_m=0.003)
"""09-07 measured an empty close at 10.5 mm ([#432](https://github.com/jaebeom/ROKEY_P2_B2/pull/432) §2-g).
The 3 mm margin is a value for these tests only — #432 states the rule without
fixing a margin, so nothing here should be read as the operating number."""

EMPTY_HAND_MM = 10.5
OBJECT_HELD_MM = 16.6
FULL_OPEN_MM = 110.6
"""Measured widths from #432 §2-g, in millimetres — the unit `get_width` owes.

They double as the anchor for a unit slip: the RG2 register is 0.1 mm, so an
implementation that forwards it raw would put 105 mm where an empty close is,
which is nearly full open. A judgment built on width cannot tell those apart."""


def _handle(hw: FakeRg2, **fields: object) -> object:
    request = GripperRequest(
        mode=str(fields.get("mode", "open")),
        width_m=float(fields.get("width_m", 0.0)),
        force_n=float(fields.get("force_n", 0.0)),
    )
    return handle_gripper_command(
        request,
        hw,
        thresholds=fields.get("thresholds", THRESHOLDS),  # type: ignore[arg-type]
        max_busy_reads=5,
        pause=_pause,
    )


class TestWriteIsNotSuccess:
    def test_open_write_without_width_or_status_fails(self) -> None:
        hw = FakeRg2()
        hw.width_mm = None
        hw.status = None
        outcome = _handle(hw, mode="open", width_m=0.0)
        assert outcome.success is False
        assert outcome.final_width_m == 0.0
        assert outcome.grip_detected is False
        assert [name for name, _ in hw.calls][0] == "open_gripper"
        assert "get_width" in {name for name, _ in hw.calls} or "get_status" in {
            name for name, _ in hw.calls
        }

    def test_missing_status_is_waited_not_treated_as_idle(self) -> None:
        """A None status is the start delay, not BUSY=0.

        Instant False on None would fail every command after begin_command
        (bits stay None until BUSY is seen). Instant True would complete on
        the pre-command idle sample. Timeout still fail-closes.
        """

        class Delayed:
            def __init__(self) -> None:
                self.reads = 0

            def open_gripper(self) -> bool:
                return True

            def move_gripper(self, width_register: int, force_register: int) -> bool:
                del width_register, force_register
                return True

            def get_width(self) -> float:
                return 109.0

            def get_status(self) -> list[int] | None:
                self.reads += 1
                if self.reads < 3:
                    return None
                return [0, 0, 0, 0, 0, 0, 0]

        hw = Delayed()
        outcome = handle_gripper_command(
            GripperRequest(mode="open", width_m=0.0, force_n=0.0),
            hw,
            thresholds=THRESHOLDS,
            max_busy_reads=5,
            pause=_pause,
        )
        assert outcome.success is True
        assert hw.reads >= 3

    def test_busy_timeout_fails_even_if_write_succeeded(self) -> None:
        hw = FakeRg2()
        hw.busy_reads_left = 99
        hw.width_mm = 110.0
        outcome = _handle(hw, mode="open", width_m=0.0)
        assert outcome.success is False
        assert outcome.final_width_m != 110.0 / 1000.0
        assert "get_width" not in {name for name, _ in hw.calls}


class TestFeedbackReach:
    def test_open_uses_get_width_not_the_command_value(self) -> None:
        hw = FakeRg2()
        hw.width_mm = 109.0
        outcome = _handle(hw, mode="open", width_m=0.0, force_n=12.0)
        assert outcome.success is True
        assert outcome.final_width_m == 0.109
        assert outcome.grip_detected is False
        assert hw.calls[0] == ("open_gripper", None)
        names = [name for name, _ in hw.calls]
        assert names.count("get_width") == 1
        assert "get_width_with_offset" not in names

    def test_close_grip_detected_comes_from_status_not_the_mode(self) -> None:
        hw = FakeRg2()
        hw.width_mm = OBJECT_HELD_MM
        hw.status = [0, 1, 0, 0, 0, 0, 0]
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=20.0)
        assert outcome.success is True
        assert outcome.final_width_m == OBJECT_HELD_MM / 1000.0
        assert outcome.grip_detected is True
        assert hw.calls[0] == ("move_gripper", (100, 200))

    def test_an_empty_close_is_not_a_grip_even_though_the_bit_is_set(self) -> None:
        """#432 §2-g: the RG2 raises the grip bit whenever the fingers stop.

        An empty close reads 10.5 mm with the bit set. Reporting that as a grip
        makes "picked it up" true every time the gripper closes on nothing, and
        the pick continues with an empty hand.
        """

        hw = FakeRg2()
        hw.width_mm = EMPTY_HAND_MM
        hw.status = [0, 1, 0, 0, 0, 0, 0]
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=20.0)
        assert outcome.success is True, "the command completed; only the grip claim is false"
        assert outcome.final_width_m == EMPTY_HAND_MM / 1000.0
        assert outcome.grip_detected is False

    def test_a_wide_reading_without_the_bit_is_not_a_grip_either(self) -> None:
        """An open ends wide with the bit clear; width alone must not read as a grip."""

        hw = FakeRg2()
        hw.width_mm = FULL_OPEN_MM
        hw.status = [0, 0, 0, 0, 0, 0, 0]
        assert _handle(hw, mode="open", width_m=0.0).grip_detected is False

    def test_a_ten_times_unit_slip_would_read_an_empty_close_as_nearly_open(self) -> None:
        """Why `get_width`'s docstring names its unit: the judgment flips.

        A raw 0.1 mm register for an empty close is 105 mm — inside the 0–110
        stroke, so no range check rejects it, and above any grip floor, so the
        judgment calls an empty hand a grip. **That is the failure `grip_detected`
        was fixed to stop, coming back through the units.**

        The empty close is the case that has to be checked. Full open slips to
        1106, which is outside the stroke and gets caught anyway.
        """

        hw = FakeRg2()
        hw.width_mm = EMPTY_HAND_MM * 10
        hw.status = [0, 1, 0, 0, 0, 0, 0]
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=20.0)
        assert outcome.grip_detected is True, "a unit slip passes the floor unnoticed"
        assert outcome.final_width_m > FULL_OPEN_MM / 1000.0 * 0.9, "and lands near full open"

    def test_the_floor_is_the_empty_width_plus_the_margin(self) -> None:
        """Neither number is invented here: the caller states both."""

        thresholds = GripThresholds(empty_hand_width_m=0.0105, margin_m=0.003)
        assert thresholds.grip_floor_m == pytest.approx(0.0135)

    def test_close_without_grip_bit_is_not_detected(self) -> None:
        hw = FakeRg2()
        hw.width_mm = OBJECT_HELD_MM
        hw.status = [0, 0, 0, 0, 0, 0, 0]
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=20.0)
        assert outcome.success is True
        assert outcome.grip_detected is False

    def test_specified_open_moves_to_register_units_and_ignores_force(self) -> None:
        hw = FakeRg2()
        hw.width_mm = 50.0
        outcome = _handle(hw, mode="open", width_m=0.05, force_n=40.0)
        assert outcome.success is True
        assert hw.calls[0] == ("move_gripper", (500, 0))
        assert outcome.final_width_m == 0.05


class TestRejectWithoutHardware:
    def test_unknown_mode_does_not_touch_hardware(self) -> None:
        hw = FakeRg2()
        outcome = _handle(hw, mode="pinch", width_m=0.0)
        assert outcome.success is False
        assert hw.calls == []

    def test_width_out_of_range_does_not_touch_hardware(self) -> None:
        hw = FakeRg2()
        outcome = _handle(hw, mode="open", width_m=0.12)
        assert outcome.success is False
        assert hw.calls == []

    def test_nan_width_does_not_touch_hardware(self) -> None:
        hw = FakeRg2()
        outcome = _handle(hw, mode="close", width_m=math.nan, force_n=1.0)
        assert outcome.success is False
        assert hw.calls == []

    def test_close_force_out_of_range_does_not_touch_hardware(self) -> None:
        hw = FakeRg2()
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=41.0)
        assert outcome.success is False
        assert hw.calls == []


class TestCloseForceSpecBoundary:
    """RG2 spec is 3-40 N. Both ends are checked and nothing is clamped."""

    def test_2_9_n_is_refused_without_touching_hardware(self) -> None:
        hw = FakeRg2()
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=2.9)
        assert outcome.success is False
        assert "force_n" in outcome.detail
        assert hw.calls == []

    def test_3_0_n_reaches_hardware_unchanged(self) -> None:
        hw = FakeRg2()
        hw.width_mm = 12.0
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=3.0)
        assert outcome.success is True
        assert hw.calls[0] == ("move_gripper", (100, 30))

    def test_40_0_n_reaches_hardware_unchanged(self) -> None:
        hw = FakeRg2()
        hw.width_mm = 12.0
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=40.0)
        assert outcome.success is True
        assert hw.calls[0] == ("move_gripper", (100, 400))

    def test_40_1_n_is_refused_without_touching_hardware(self) -> None:
        hw = FakeRg2()
        outcome = _handle(hw, mode="close", width_m=0.01, force_n=40.1)
        assert outcome.success is False
        assert "force_n" in outcome.detail
        assert hw.calls == []


class TestTheWidthVerdict:
    """Planned against measured — and "nobody judged" kept separate from "no".

    09-08 produced the same defect four times: one boolean or one zero carrying
    both "we established this is not so" and "we did not establish it".
    `final_width_m = 0` read as closed-to-zero, `grip_detected = false` read as
    empty, a measured `Δ` floor of 0 read as noiseless, and `width_matches`
    would have been the fourth. Each gets its own gate here.
    """

    def hardware(self, *, width_mm: float = 32.0):
        class Rig:
            def open_gripper(self) -> bool:
                return True

            def move_gripper(self, width_register: int, force_register: int) -> bool:
                del width_register, force_register
                return True

            def get_width(self) -> float:
                return width_mm

            def get_status(self) -> list[int]:
                return [0, 1, 0, 0, 0, 0, 0]

        return Rig()

    def close(self, *, planned_m: float, width_mm: float, tolerance_m=None):
        return handle_gripper_command(
            GripperRequest(mode=MODE_CLOSE, width_m=planned_m, force_n=20.0),
            self.hardware(width_mm=width_mm),
            thresholds=GripThresholds(empty_hand_width_m=0.0105, margin_m=0.002),
            width_tolerance_m=tolerance_m,
            pause=lambda _s: None,
        )

    def test_without_a_tolerance_nobody_judges(self):
        # The tolerance is a property of the grasp geometry. Inventing one here
        # would freeze a number nobody chose into "this grasp went wrong".
        outcome = self.close(planned_m=0.0558, width_mm=33.6)
        assert outcome.width_matches is None

    def test_a_close_match_is_a_match(self):
        outcome = self.close(planned_m=0.032, width_mm=32.4, tolerance_m=0.001)
        assert outcome.width_matches is True

    def test_the_09_08_pair_does_not_match(self):
        # 55.8 mm planned, 33.6 measured — the grasp the screen reported as a
        # success because nothing compared the two.
        outcome = self.close(planned_m=0.0558, width_mm=33.6, tolerance_m=0.005)
        assert outcome.width_matches is False

    def test_the_planned_width_is_echoed_not_invented(self):
        outcome = self.close(planned_m=0.0558, width_mm=33.6)
        assert outcome.planned_width_m == pytest.approx(0.0558)

    def test_a_measured_width_is_gated(self):
        outcome = self.close(planned_m=0.032, width_mm=32.0)
        assert outcome.has_measured_width is True
        assert outcome.final_width_m == pytest.approx(0.032)

    def test_a_failure_reports_no_measurement_rather_than_zero(self):
        class Silent:
            def open_gripper(self) -> bool:
                return True

            def move_gripper(self, width_register: int, force_register: int) -> bool:
                del width_register, force_register
                return True

            def get_width(self):
                return None

            def get_status(self):
                return [0, 0, 0, 0, 0, 0, 0]

        outcome = handle_gripper_command(
            GripperRequest(mode=MODE_CLOSE, width_m=0.032, force_n=20.0),
            Silent(),
            thresholds=GripThresholds(empty_hand_width_m=0.0105, margin_m=0.002),
            pause=lambda _s: None,
        )
        assert outcome.has_measured_width is False
        assert outcome.width_matches is None
        assert outcome.final_width_m == 0.0, "the zero is padding, and the gate says so"

    @pytest.mark.parametrize("bad", [0.0, -0.001])
    def test_a_meaningless_tolerance_is_refused_not_ignored(self, bad):
        with pytest.raises(ValueError):
            self.close(planned_m=0.032, width_mm=32.0, tolerance_m=bad)
