"""`Rg2Hardware` over the vendor's ROS service and status topic. No judgment here.

Why this exists
    `gripper.py` has held the grip judgment since #432 and **nothing has ever
    called it outside tests**: there was no `Rg2Hardware` implementation and no
    server for `GripperCommand.srv` (queue 47). Three layers, none joined. This
    is the missing bottom one.

Why the vendor service and not our own Modbus client
    M17 drove this path end to end on the rig — both directions, timings,
    feedback rate — and it does not go through the DSR controller (queue 47
    ⓑ′). A second Modbus client to the same hardware is a second thing that can
    hold the port.

**This file decides nothing.** It reads registers and writes commands; whether
a grip happened is `handle_gripper_command`'s, and it stays there so there is
one answer to that question rather than one per caller.

Units, because they are the whole risk
    The vendor's width command is an **integer string in 0.1 mm** — `'400'` is
    40.0 mm — and `/onrobot/status` reports `width_mm` in **millimetres**.
    `Rg2Hardware` says `get_width` returns millimetres, so the status value
    passes through unconverted and the command is scaled. Getting this backward
    is silent: 10.5 mm unconverted reads as 105 mm, inside the stroke and above
    every grip floor (`gripper.py` docstring).

Force
    The vendor has no numeric force command. ``'i'``/``'d'`` step ``rgfr`` by
    2.5 N, and ``'c'``/``'o'`` leave it (they do **not** reset to 40 N). Until
    this process has sent a force, leftover ``rgfr`` is unknown — then it
    homes to 0 with ``'d'`` and 5 N with ``'i'`` **once**, and keeps the last
    grid value. A later close only sends the difference, so a 5 N probe then
    a 20 N squeeze does not dip through 0 N. ``begin_command`` stays on the
    width motion, not on the nudges: ``'i'``/``'d'`` while open do not move.

What it cannot do
    The reachable opening **quantises in 10 mm steps** — `'450'` and `'500'`
    both land at 46.6 mm — and that gap is systematic and unmeasured. This
    class sends what it is told and reports what it reads; it does not correct
    for the quantisation, because correcting with an unmeasured number would
    freeze that number into the contract.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

WIDTH_TO_REGISTER = 10_000
"""Metres to the vendor's 0.1 mm register: `0.040` -> `'400'`."""

OPEN_COMMAND = "o"
CLOSE_COMMAND = "c"
FORCE_INCREASE = "i"
FORCE_DECREASE = "d"
FORCE_STEP_REGISTER = 25
"""Vendor ``rgfr`` step: ``'i'``/``'d'`` add or subtract 25 = 2.5 N (0.1 N units)."""

RGFR_MAX_REGISTER = 400
"""40.0 N. Process default and RG2 ceiling."""

RGFR_MIN_IN_BAND_REGISTER = 50
"""5.0 N. 3 N is not on the 2.5 N grid; 2.5 N is below the spec floor."""

RGFR_BASE_STEPS = RGFR_MIN_IN_BAND_REGISTER // FORCE_STEP_REGISTER
"""``'i'`` count from 0 N to 5 N."""

RGFR_HOME_STEPS = RGFR_MAX_REGISTER // FORCE_STEP_REGISTER
"""``'d'`` count that drives any leftover ``rgfr`` ≤ 40 N to 0 (``max(0, …)``)."""


def snap_force_register(force_register: int) -> int:
    """Nearest 2.5 N step inside 5–40 N, or 0 to leave ``rgfr`` alone.

    ``'i'``/``'d'`` cannot land on 3 N (M17: 40 N − 14×2.5 N = 5 N). A
    request below 5 N snaps up so the fingers still close inside the spec.
    """

    if force_register <= 0:
        return 0
    stepped = int(round(force_register / FORCE_STEP_REGISTER) * FORCE_STEP_REGISTER)
    if stepped < RGFR_MIN_IN_BAND_REGISTER:
        stepped = RGFR_MIN_IN_BAND_REGISTER
    if stepped > RGFR_MAX_REGISTER:
        stepped = RGFR_MAX_REGISTER
    return stepped


STATUS_WIDTH_KEY = "width_mm"
STATUS_BUSY_KEY = "bit0_busy"
STATUS_GRIP_KEY = "bit1_grip_detected"
STATUS_SAFETY_KEY = "bit6_safety_error"
"""Keys in `/onrobot/status` (`diagnostic_msgs/DiagnosticStatus.values`).

They exist because we patched the vendor server to publish them; upstream has
no such topic. A deployment without that patch has no `/onrobot/status` at all
and this class reports nothing read — **and the vendor's own service still
answers `success=True`**, so the command looks fine and only the judgment
disappears (#432 §2-f-1).
"""


@dataclass(slots=True)
class OnRobotStatus:
    """The last `/onrobot/status` sample, or nothing.

    Kept as "the newest we were told", never extrapolated. A stale sample and
    no sample are the same answer here — neither says what the fingers are
    doing now — so both come back as None.
    """

    _values: dict[str, str] = field(default_factory=dict, init=False)
    _at_s: float | None = field(default=None, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    max_age_s: float = 0.5
    clock: Any = time.monotonic
    _awaiting_busy: bool = field(default=False, init=False)

    def begin_command(self) -> None:
        """Discard pre-command status and require observed BUSY before completion.

        A fresh idle sample during the vendor's start delay is not completion.
        Commands with no observed BUSY edge time out conservatively.
        """

        with self._lock:
            self._at_s = None
            self._awaiting_busy = True

    def remember(self, message: Any) -> None:
        """Take one status message. Called from the executor thread."""

        values = {str(item.key): str(item.value) for item in message.values}
        with self._lock:
            self._values = values
            self._at_s = self.clock()
            if values.get(STATUS_BUSY_KEY) == "1":
                self._awaiting_busy = False

    def _fresh(self) -> dict[str, str] | None:
        with self._lock:
            if self._at_s is None or self._awaiting_busy:
                return None
            if self.clock() - self._at_s > self.max_age_s:
                return None
            return dict(self._values)

    def width_mm(self) -> float | None:
        values = self._fresh()
        if values is None or STATUS_WIDTH_KEY not in values:
            return None
        try:
            return float(values[STATUS_WIDTH_KEY])
        except ValueError:
            return None

    def bits(self) -> list[int] | None:
        """`gsta` bits in the order `gripper.py` reads them: [0] busy, [1] grip."""

        values = self._fresh()
        if values is None:
            return None
        try:
            busy = int(values[STATUS_BUSY_KEY])
            grip = int(values[STATUS_GRIP_KEY])
            safety = int(values.get(STATUS_SAFETY_KEY, "0"))
        except (KeyError, ValueError):
            return None
        return [busy, grip, 0, 0, 0, 0, safety]


@dataclass(slots=True)
class OnRobotGripper:
    """`Rg2Hardware` over `/onrobot/sendCommand` and `/onrobot/status`.

    `send` is whatever calls the vendor service and returns whether the request
    was accepted. **Accepted is not done** — the vendor answers immediately and
    `handle_gripper_command` is what waits for `busy` to clear, which is the
    same separation `move_line` makes between `amovel` returning and the arm
    stopping.
    """

    send: Any
    status: OnRobotStatus
    _rgfr_register: int = field(default=0, init=False)
    _rgfr_known: bool = field(default=False, init=False)

    def open_gripper(self) -> bool:
        self.status.begin_command()
        return bool(self.send(OPEN_COMMAND))

    def home_force_to_5n(self) -> bool:
        """Drive leftover ``rgfr`` to 0 N then 5 N. Only when force is unknown.

        ``'c'``/``'o'`` leave leftover ``rgfr``. After this runs, later closes
        step from the remembered value — they do not home again.
        """

        for _ in range(RGFR_HOME_STEPS):
            if not self.send(FORCE_DECREASE):
                self._rgfr_known = False
                return False
        self._rgfr_register = 0
        for _ in range(RGFR_BASE_STEPS):
            if not self.send(FORCE_INCREASE):
                self._rgfr_known = False
                return False
            self._rgfr_register += FORCE_STEP_REGISTER
        self._rgfr_known = True
        return True

    def move_gripper(self, width_register: int, force_register: int) -> bool:
        """Width in 0.1 mm units. Force via ``'i'``/``'d'`` to a 2.5 N grid.

        ``force_register`` 0 means "do not touch ``rgfr``" (open-by-width).
        Unknown leftover force homes 0→5 N once, then this only steps from
        the last known ``rgfr`` to the request. ``'c'``/``'o'`` must not run
        here: they ignore the width.
        """

        if not self._apply_force_register(force_register):
            return False
        self.status.begin_command()
        return bool(self.send(str(int(width_register))))

    def _apply_force_register(self, force_register: int) -> bool:
        target = snap_force_register(force_register)
        if target <= 0:
            return True
        if not self._rgfr_known:
            if not self.home_force_to_5n():
                return False
        steps = (target - self._rgfr_register) // FORCE_STEP_REGISTER
        command = FORCE_INCREASE if steps > 0 else FORCE_DECREASE
        for _ in range(abs(steps)):
            if not self.send(command):
                self._rgfr_known = False
                return False
            self._rgfr_register += FORCE_STEP_REGISTER if steps > 0 else -FORCE_STEP_REGISTER
        return True

    def get_width(self) -> float | None:
        return self.status.width_mm()

    def get_status(self) -> list[int] | None:
        return self.status.bits()
