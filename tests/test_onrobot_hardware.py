"""`Rg2Hardware` over the vendor path — units, and what "no reading" means.

`gripper.py` has held the grip judgment since #432 and nothing outside tests
ever called it: no hardware implementation, no server. This is the bottom
layer, and the two ways it can be silently wrong are:

- **units.** The vendor commands width in 0.1 mm and reports it in mm. A width
  that passes through unconverted reads 10x, and 10.5 mm read as 105 mm sits
  inside the stroke and above every grip floor — nothing rejects it.
- **staleness.** A status sample from before the command answers the question
  that was asked after it. Reporting an old width as current is how a grip is
  judged against the previous grip.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2" / "rokey_p2_robot"))

from rokey_p2_robot.onrobot import (  # noqa: E402
    CLOSE_COMMAND,
    FORCE_DECREASE,
    FORCE_INCREASE,
    OPEN_COMMAND,
    RGFR_BASE_STEPS,
    RGFR_HOME_STEPS,
    OnRobotGripper,
    OnRobotStatus,
    snap_force_register,
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def status_message(**values):
    fields = {
        "gsta_raw": "0",
        "bit0_busy": "0",
        "bit1_grip_detected": "1",
        "bit6_safety_error": "0",
        "width_mm": "32.4",
    }
    fields.update({k: str(v) for k, v in values.items()})
    return SimpleNamespace(values=[SimpleNamespace(key=k, value=v) for k, v in fields.items()])


def fresh_status(**values):
    clock = Clock()
    status = OnRobotStatus(max_age_s=0.5, clock=clock)
    status.remember(status_message(**values))
    return status, clock


class TestTheStatusCache:
    def test_pre_command_and_delayed_idle_cannot_complete_a_close(self):
        status, _ = fresh_status(width_mm="50.0")
        gripper = OnRobotGripper(send=lambda _: True, status=status)
        assert gripper.move_gripper(500, 0)
        assert gripper.get_status() is None
        status.remember(status_message(bit0_busy=0, width_mm=50.0))
        assert gripper.get_status() is None
        assert gripper.get_width() is None
        status.remember(status_message(bit0_busy=1, width_mm=60.0))
        assert gripper.get_status()[0] == 1
        status.remember(status_message(bit0_busy=0, width_mm=50.0))
        assert gripper.get_status()[0] == 0
        assert gripper.get_width() == pytest.approx(50.0)

    def test_each_new_command_requires_its_own_busy_edge(self):
        status, _ = fresh_status()
        gripper = OnRobotGripper(send=lambda _: True, status=status)
        gripper.move_gripper(500, 0)
        status.remember(status_message(bit0_busy=1))
        status.remember(status_message(bit0_busy=0))
        assert gripper.get_status()[0] == 0
        gripper.move_gripper(400, 0)
        assert gripper.get_status() is None

    def test_a_fresh_sample_answers(self):
        status, _ = fresh_status()
        assert status.width_mm() == pytest.approx(32.4)
        assert status.bits()[:2] == [0, 1]

    def test_nothing_received_is_none_not_zero(self):
        # "We have not been told" and "the fingers are shut" are different, and
        # zero is what a caller would read the second way.
        status = OnRobotStatus(clock=Clock())
        assert status.width_mm() is None
        assert status.bits() is None

    def test_a_stale_sample_is_none(self):
        # A sample from before the command answers the question that was asked
        # after it. That is how a grip gets judged against the previous grip.
        status, clock = fresh_status()
        clock.now = 0.6
        assert status.width_mm() is None
        assert status.bits() is None

    def test_a_sample_inside_the_window_still_answers(self):
        status, clock = fresh_status()
        clock.now = 0.4
        assert status.width_mm() == pytest.approx(32.4)

    def test_a_missing_key_is_none_rather_than_a_default(self):
        # The keys exist because we patched the vendor server. A deployment
        # without that patch has no such topic at all, and the vendor service
        # still answers success=True — so the command looks fine and only the
        # judgment disappears (#432 §2-f-1).
        clock = Clock()
        status = OnRobotStatus(clock=clock)
        status.remember(SimpleNamespace(values=[SimpleNamespace(key="gsta_raw", value="0")]))
        assert status.width_mm() is None
        assert status.bits() is None

    def test_an_unparsable_value_is_none_not_zero(self):
        status, _ = fresh_status(width_mm="n/a")
        assert status.width_mm() is None


class TestTheCommands:
    def gripper(self, *, accepted=True):
        sent: list[str] = []

        def send(command: str) -> bool:
            sent.append(command)
            return accepted

        status, _ = fresh_status()
        return OnRobotGripper(send=send, status=status), sent

    def test_open_sends_the_vendor_open(self):
        gripper, sent = self.gripper()
        assert gripper.open_gripper() is True
        assert sent == [OPEN_COMMAND]

    def test_force_home_is_sixteen_d_then_two_i(self):
        gripper, sent = self.gripper()
        assert gripper.home_force_to_5n() is True
        assert sent == [FORCE_DECREASE] * RGFR_HOME_STEPS + [FORCE_INCREASE] * RGFR_BASE_STEPS
        assert OPEN_COMMAND not in sent
        assert all(item in {FORCE_DECREASE, FORCE_INCREASE} for item in sent)

    def test_after_home_twenty_newton_only_climbs(self):
        gripper, sent = self.gripper()
        gripper.home_force_to_5n()
        sent.clear()
        gripper.move_gripper(400, 200)
        assert sent == [FORCE_INCREASE] * 6 + ["400"]

    def test_a_width_is_sent_as_an_integer_string_in_tenths_of_a_millimetre(self):
        # 0.040 m -> register 400 -> '400'. The vendor reads an integer string
        # as a width register; anything else is a mode letter.
        gripper, sent = self.gripper()
        gripper.move_gripper(400, 0)
        assert sent == ["400"]

    def test_the_close_letter_is_not_what_a_width_command_sends(self):
        # `'c'` closes to whatever the server's current force reaches, which is
        # not the same request as "close to this opening".
        gripper, sent = self.gripper()
        gripper.move_gripper(400, 0)
        assert CLOSE_COMMAND not in sent

    def test_three_newton_snaps_to_five(self):
        assert snap_force_register(30) == 50
        assert snap_force_register(50) == 50
        assert snap_force_register(200) == 200
        assert snap_force_register(0) == 0

    def test_twenty_newton_from_unknown_homes_then_climbs(self):
        gripper, sent = self.gripper()
        gripper.move_gripper(400, 200)
        assert sent == [FORCE_DECREASE] * RGFR_HOME_STEPS + [FORCE_INCREASE] * 8 + ["400"]
        assert FORCE_DECREASE not in sent[-9:]

    def test_five_newton_from_unknown_homes_then_climbs(self):
        gripper, sent = self.gripper()
        gripper.move_gripper(400, 50)
        assert sent == [FORCE_DECREASE] * RGFR_HOME_STEPS + [FORCE_INCREASE] * 2 + ["400"]

    def test_a_second_close_at_the_same_force_sends_only_width(self):
        gripper, sent = self.gripper()
        gripper.move_gripper(400, 200)
        sent.clear()
        gripper.move_gripper(300, 200)
        assert sent == ["300"]

    def test_five_then_twenty_only_sends_the_difference(self):
        # Probe at 5 N then squeeze at 20 N: do not home through 0 N while holding.
        gripper, sent = self.gripper()
        gripper.move_gripper(0, 50)
        sent.clear()
        gripper.move_gripper(0, 200)
        assert FORCE_DECREASE not in sent
        assert sent == [FORCE_INCREASE] * 6 + ["0"]

    def test_open_does_not_forget_the_force(self):
        gripper, sent = self.gripper()
        gripper.move_gripper(400, 200)
        gripper.open_gripper()
        sent.clear()
        gripper.move_gripper(300, 200)
        assert sent == ["300"]

    def test_failed_force_nudge_does_not_send_the_width(self):
        gripper, sent = self.gripper(accepted=False)
        assert gripper.move_gripper(400, 200) is False
        assert "400" not in sent

    def test_a_refused_command_reports_false(self):
        gripper, _ = self.gripper(accepted=False)
        assert gripper.open_gripper() is False
        assert gripper.move_gripper(400, 0) is False

    def test_the_readback_passes_millimetres_through_unconverted(self):
        # `/onrobot/status` reports mm and `Rg2Hardware.get_width` returns mm.
        # A conversion here would be the 10x error the protocol docstring warns
        # about: 10.5 mm read as 105 mm clears every grip floor.
        gripper, _ = self.gripper()
        assert gripper.get_width() == pytest.approx(32.4)


class TestItJudgesNothing:
    def test_the_module_does_not_decide_whether_a_grip_happened(self):
        # That answer lives in `handle_gripper_command` and stays there, so
        # there is one of it rather than one per caller.
        import ast

        source = (ROOT / "ros2" / "rokey_p2_robot" / "rokey_p2_robot" / "onrobot.py").read_text(
            encoding="utf-8"
        )
        names = {node.id for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Name)}
        assert "GripThresholds" not in names
        assert "grip_detected" not in source.replace("bit1_grip_detected", "")
