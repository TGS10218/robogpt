"""RG2 GripperCommand judgment. No rclpy, no Modbus SDK.

Completion is write → Busy clear → get_width()/get_status() read-back.
A successful Modbus write is not success.

`grip_detected` is **not** status[1] alone. The RG2 raises that bit whenever the
fingers stop, including on nothing: 09-07 measured 10.5 mm with an empty hand
and the bit set, against 16.6 mm holding the object at 40 N (18.1 mm at 5 N)
([#432](https://github.com/jaebeom/ROKEY_P2_B2/pull/432) §2-g). Reporting the
bit as a grip means "picked it up" is true every time the gripper closes, and a
Pick & Place run carries on with an empty hand.

So the judgment is the bit **and** an opening wider than an empty close. The two
widths that separate those cases are measurements, not constants: they come in
through `GripThresholds` and this module has no default for them.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

MODE_OPEN = "open"
MODE_CLOSE = "close"

RG2_MAX_WIDTH_M = 0.110
# RG2 grip force spec is 3-40 N (docs/hardware/doosan-m0609-rg2.md §2). Below the
# floor the gripper's behaviour is unspecified, so the floor is refused exactly
# like the ceiling - never clamped (grasp contract §9-7, team decision 2026-09-06).
RG2_MIN_FORCE_N = 3.0
RG2_MAX_FORCE_N = 40.0
# 0.1 mm register units: metres * 10_000.
_WIDTH_TO_REGISTER = 10_000
# 0.1 N register units: newtons * 10.
_FORCE_TO_REGISTER = 10

_BUSY = 0
_GRIP = 1


@dataclass(frozen=True, slots=True)
class GripThresholds:
    """Where an empty close ends and a grip begins, in metres.

    No defaults on purpose. `empty_hand_width_m` is a measured property of this
    gripper with these fingers, and **it is not one number**: 09-08 logged
    10.0, 10.2 and 10.5 mm for an empty close at the same force on the same
    gripper. `margin_m` is how far above it a reading has to sit before it
    counts as an object, and **that one is not in #432** — the report states
    the rule (`width >` empty + margin) without fixing the margin.

    Neither belongs in this file. A constant here would freeze a five-tick
    spread into a threshold, and guessing the margin would put a number nobody
    measured between "held" and "dropped".
    """

    empty_hand_width_m: float
    margin_m: float

    @property
    def grip_floor_m(self) -> float:
        return self.empty_hand_width_m + self.margin_m


class Rg2Hardware(Protocol):
    """The device behind the judgment. **Units are part of this contract.**

    Commands go out in register units and feedback comes back in millimetres —
    the two are not the same scale, and nothing but this docstring says so. An
    implementation that hands back the width register unconverted reports ten
    times the opening, and that error is silent: `grip_detected` rides a bit and
    stays correct, so only the width is wrong. A ten-times width clears every
    grip floor, and an empty close (10.5 mm) reads as 105 mm — near full open.
    Fakes hold whatever the test gives them, so it first shows on the rig.
    """

    def open_gripper(self) -> bool: ...

    def move_gripper(self, width_register: int, force_register: int) -> bool:
        """`width_register` is 0.1 mm units, `force_register` is 0.1 N units."""
        ...

    def get_width(self) -> float | None:
        """The measured opening in **millimetres**, or None when unread.

        The RG2 register is 0.1 mm, so an implementation that reads it directly
        divides by 10. A joint-state implementation converts from the finger
        angle.

        **Check an empty close: 10.5 mm** (M17, 09-07). Not full open — 110.6 mm
        unconverted is 1106, outside the 0–110 stroke, so a range check catches
        it whether or not anyone looks. 10.5 unconverted is **105 mm**: inside
        the stroke, close to full open, and above every grip floor. Nothing
        rejects it, and the judgment reads an empty hand as holding something —
        the same failure `grip_detected` was fixed to stop.
        """
        ...

    def get_status(self) -> list[int] | None:
        """`gsta` bits: [0] busy, [1] grip detected, [2:6] S1/S2, [6] safety error."""
        ...


@dataclass(frozen=True, slots=True)
class GripperRequest:
    mode: str
    width_m: float
    force_n: float


@dataclass(frozen=True, slots=True)
class GripperOutcome:
    success: bool
    final_width_m: float
    grip_detected: bool
    detail: str
    planned_width_m: float = 0.0
    has_measured_width: bool = False
    """False means the device gave no reading. **Not** "it closed to zero" —
    those are the same number and different facts."""

    width_matches: bool | None = None
    """Whether the measured opening matches the planned one, or None when no
    tolerance was configured and nobody judged.

    None rather than False on purpose: this is the layer that can express
    absence, and the `.srv` pairs it with `has_width_verdict` because a message
    cannot. Collapsing "they disagree" into "nobody looked" is the defect that
    appeared four times on 09-08 — `final_width_m = 0`, `grip_detected = false`,
    a `Δ` floor of 0, and this field."""


MAX_BUSY_READS = 160
"""Busy polls before a close is called stuck: 160 x 50 ms = **8.0 s**.

It was 40 (2.0 s), which is shorter than the gripper takes. M17 measured a
full stroke at **7.0 s at 5 N** — the low force moves slowly — plus 419~504 ms
of dead time between the command and the first movement. At 40 N the same
close finished at 1.65 s, so 2.0 s only ever worked because everything was
measured at the high force.

Raised with `GripperResult.grip_detected` in one change on purpose: the two
land together or a correct grip fails as `busy did not clear` for a week
(작전 T0908-71 문항 3).

Not a fail-closed value — being too short causes a false failure, not an
unsafe motion — so it keeps a default, and the default is the measurement plus
margin rather than a round number.
"""


def _width_verdict(planned_m: float, measured_m: float, tolerance_m: float | None) -> bool | None:
    """Whether the opening came out where it was asked to, or None.

    The tolerance is a property of the grasp geometry — how far off is too far
    for *this* object — and nothing here knows it. Without one this returns
    None and the caller reports both numbers with no verdict, which is what a
    screen can honestly draw. Inventing a tolerance would freeze a number
    nobody chose into the judgment that says a grasp went wrong.
    """

    if tolerance_m is None:
        return None
    if not (tolerance_m > 0.0):
        raise ValueError("width_tolerance_m must be positive when given")
    return abs(measured_m - planned_m) <= tolerance_m


def handle_gripper_command(
    request: GripperRequest,
    hardware: Rg2Hardware,
    *,
    thresholds: GripThresholds,
    width_tolerance_m: float | None = None,
    max_busy_reads: int = MAX_BUSY_READS,
    pause: Callable[[float], None] = time.sleep,
    pause_s: float = 0.05,
) -> GripperOutcome:
    rejected = _reject(request)
    if rejected is not None:
        return rejected

    if request.mode == MODE_OPEN and request.width_m == 0.0:
        wrote = hardware.open_gripper()
    else:
        width_register = round(request.width_m * _WIDTH_TO_REGISTER)
        force_register = (
            0 if request.mode == MODE_OPEN else round(request.force_n * _FORCE_TO_REGISTER)
        )
        wrote = hardware.move_gripper(width_register, force_register)
    if not wrote:
        return _fail("command write failed")

    if not _wait_not_busy(hardware, max_busy_reads, pause, pause_s):
        return _fail("busy did not clear")

    width_mm = hardware.get_width()
    status = hardware.get_status()
    if width_mm is None or status is None or len(status) <= _GRIP:
        return _fail("width or status feedback missing")

    final_width_m = float(width_mm) / 1000.0
    return GripperOutcome(
        planned_width_m=request.width_m,
        has_measured_width=True,
        width_matches=_width_verdict(request.width_m, final_width_m, width_tolerance_m),
        success=True,
        final_width_m=final_width_m,
        # The bit is 1 on an empty close (#432 §2-g) **and stays 1 while the
        # object is pulled out of the jaws**: on 09-08 11:41 it read 1 across
        # the whole release — holding, slipping, and finger-stop at 10.2 mm.
        # So it is not "gates little"; on its own it separates nothing we ask
        # about, and the width is what carries this judgment. It stays in the
        # `and` because a wide reading after an open is not a grip either.
        #
        # Losing a held object has its own signature and it is not this bit:
        # `gsta == 3` (busy and grip together) with no command of ours in
        # flight — 23 of 12,341 samples that day, all of them inside the
        # release. Reading it needs to know whether we commanded the motion,
        # which this function does not; it is recorded here so the caller that
        # does know can use it.
        grip_detected=status[_GRIP] == 1 and final_width_m > thresholds.grip_floor_m,
        detail="feedback reached",
    )


def _reject(request: GripperRequest) -> GripperOutcome | None:
    if request.mode not in {MODE_OPEN, MODE_CLOSE}:
        return _fail(f"mode {request.mode!r} is not executed")
    if not _finite_non_negative(request.width_m) or request.width_m > RG2_MAX_WIDTH_M:
        return _fail("width_m is outside 0–0.110")
    if request.mode == MODE_CLOSE:
        if not math.isfinite(request.force_n) or not (
            RG2_MIN_FORCE_N <= request.force_n <= RG2_MAX_FORCE_N
        ):
            return _fail("force_n is outside 3–40")
    return None


def _wait_not_busy(
    hardware: Rg2Hardware,
    max_busy_reads: int,
    pause: Callable[[float], None],
    pause_s: float,
) -> bool:
    for _ in range(max_busy_reads):
        status = hardware.get_status()
        if status is None or len(status) <= _BUSY:
            # None is "not yet", not idle. After begin_command the cache
            # hides samples until BUSY=1; treating None as done would fail
            # every command, and treating it as idle would complete on the
            # pre-command sample during the vendor start delay.
            pause(pause_s)
            continue
        if status[_BUSY] == 0:
            return True
        pause(pause_s)
    return False


def _finite_non_negative(value: float) -> bool:
    return math.isfinite(value) and value >= 0.0


def _fail(detail: str) -> GripperOutcome:
    return GripperOutcome(
        success=False,
        final_width_m=0.0,
        grip_detected=False,
        detail=detail,
        # No reading was taken, so the zero above is padding and the gate says
        # so. And nobody judged the width, so the verdict is absent rather than
        # negative.
        has_measured_width=False,
        width_matches=None,
    )
