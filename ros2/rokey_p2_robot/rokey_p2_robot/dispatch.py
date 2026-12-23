"""Command kind branching, busy slot, stable result codes. No rclpy.

The web adapter already serializes home/jog (ADR 0002). This slot refuses a
second home/jog without waiting, but only if `handle_command` is re-entered
while the first call is still running. The node's command callback group is
MutuallyExclusive, so a second topic message waits for the first callback
to finish and then runs — it does not hit this refusal. `stop` does not take
the slot, and the node runs it on the estop callback group (a second
subscription), so it is not queued behind a blocking home/jog either. Topic
`emergency_stop` is not executed (ADR 0003 decision 1).
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

KIND_HOME = "home"
KIND_JOG = "jog"
KIND_STOP = "stop"
KIND_EMERGENCY_STOP = "emergency_stop"
KIND_MOVE_LINE = "move_line"
"""The P&P straight-line move. **Deliberately absent from `EXECUTED_KINDS`.**

ADR 0004 decision 1 keeps the common web allowlist at four and routes `movel`
through its own service instead, because the web plane must never accept
coordinates. Adding this to the topic lane would hand any `ros2 topic pub` an
arbitrary target pose, which is the thing that decision refused."""

EXECUTED_KINDS = frozenset({KIND_HOME, KIND_JOG, KIND_STOP})
SERIALIZED_KINDS = frozenset({KIND_HOME, KIND_JOG})
JOG_AXES = frozenset({"x", "y", "z", "rx", "ry", "rz"})

SPEED_RATIO_MIN = 0.05
SPEED_RATIO_MAX = 0.5
MOVE_JOINT_SPEED_MIN = 0.05
MOVE_JOINT_SPEED_MAX = 0.5
MOVE_JOINT_ACCEL_MIN = 0.05
MOVE_JOINT_ACCEL_MAX = 0.5
DEFAULT_MOVE_JOINT_TIMEOUT_MS = 30000
JOINT_SETTLED_TOLERANCE_DEG = 0.5
JOINT_SETTLED_SAMPLES_REQUIRED = 3

CODE_OK = "ok"
CODE_REJECTED_KIND = "rejected_kind"
CODE_MOTION_IN_FLIGHT = "motion_in_flight"
CODE_INVALID_COMMAND = "invalid_command"
CODE_NOT_CONNECTED = "not_connected"
CODE_DSR_FAILED = "dsr_failed"
# evidence-topic only: a state window ended without observing the settled state — not a failure
CODE_UNVERIFIED = "unverified"
# move_line lane. Each names a different thing that is not "arrived", because
# `success=false` with one code for all of them tells the caller nothing about
# whether to retry, re-plan, or stop trusting the stream.
CODE_NEVER_MOVED = "never_moved"
CODE_TIMED_OUT = "timed_out"
CODE_STREAM_STALE = "stream_stale"
CODE_CANCELLED = "cancelled"
CODE_WRONG_FRAME = "wrong_frame"
CODE_OUT_OF_BOUNDS = "out_of_bounds"
CODE_COMPLETED = "completed"


@dataclass(frozen=True, slots=True)
class MoveJointOutcome:
    success: bool
    code: str
    detail: str


SEAT_FLOOR_M = 0.005
"""Same millimetres as ``table_remove.SEAT_FLOOR_M``.

Subtracted from an observed base_link support Z so RANSAC noise of 1–2 mm
does not refuse a grasp that sits a few millimetres above the table.
This package does not import vision.
"""


@dataclass(frozen=True, slots=True)
class IncomingCommand:
    command_id: str
    kind: str
    axis: str = ""
    distance: float = 0.0
    speed_ratio: float = 0.2


@dataclass(frozen=True, slots=True)
class MoveLineRequest:
    """`MoveLine.srv` with the ROS types removed.

    `frame_id` and the stamp travel because refusing them is the point: a
    camera-frame pose is metres from the lens, and executing it as a base-frame
    target sends the arm somewhere else entirely. Nothing downstream can tell
    the two apart once the numbers are unpacked.
    """

    frame_id: str
    stamp_sec: int
    stamp_nanosec: int
    position_m: tuple[float, float, float]
    orientation_xyzw: tuple[float, float, float, float]
    speed_ratio: float
    accel_ratio: float
    timeout_ms: int
    has_surface_floor: bool = False
    surface_floor_m: float = 0.0


@dataclass(frozen=True, slots=True)
class WorkspaceBox:
    """The volume `move_line` targets must fall inside, in metres.

    **Necessary, not sufficient.** A pose inside this box can still be
    unreachable — the arm has joint limits and singularities that no
    axis-aligned box describes. What the box catches is the class that took the
    robot down on 09-08: a target far enough outside that the controller shut
    its own servos off rather than attempt it.

    Refusing is the whole point, and clamping would be worse than useless here.
    `move_line` carries a **goal**, so a clamped goal sends the arm somewhere
    nobody asked for — and in a pick that means the gripper closes in the wrong
    place, on nothing or on something it should not have touched. "The caller
    asked for something we cannot honour" is not "go a little less far".

    (`jog` clamps, and that is right for `jog`: an interactive increment that
    stops at the edge is what the operator meant. A goal is not an increment.)
    """

    min_m: tuple[float, float, float]
    max_m: tuple[float, float, float]
    surface_floor_m: float | None = None
    """How low the tool may go **over this fixture**, or None for no such limit.

    Separate from ``min_m[2]`` on purpose, because the two answer different
    questions and change on different schedules:

    * ``min_m[2]`` is the **reach envelope** — a property of the arm. It is the
      limit this class's docstring is about: the 09-08 target far enough out
      that the controller shut its own servos off.
    * ``surface_floor_m`` is the **work surface** — a property of whatever is
      on the table today, and it moves whenever the fixture does.

    Carrying both in one number is why 09-10 broke: ``z_min`` had been measured
    as "작업면 − 패드 오프셋" with a sponge mat down, and taking the mat away
    dropped every grasp 7.4 mm — the plan was right and the gate refused it
    (``z=0.0026 m is 0.0074 m below the workspace minimum 0.0100``). One number
    also cannot describe a stepped fixture at all: two surfaces, two floors.

    Unset means only the reach envelope applies. That is this change's default,
    so nothing moves lower than it does today without someone measuring and
    saying so.
    """

    def __post_init__(self) -> None:
        for axis, (low, high) in enumerate(zip(self.min_m, self.max_m, strict=True)):
            if not (math.isfinite(low) and math.isfinite(high)):
                raise ValueError("workspace bounds must be finite")
            if not (high > low):
                raise ValueError(f"workspace bounds axis {axis} is empty ({low} >= {high})")
        if self.surface_floor_m is not None:
            if not math.isfinite(self.surface_floor_m):
                raise ValueError("surface floor must be finite")
            if self.surface_floor_m > self.max_m[2]:
                raise ValueError(
                    f"surface floor {self.surface_floor_m} is above the reach ceiling "
                    f"{self.max_m[2]}; nothing would be allowed"
                )

    @property
    def z_floor_m(self) -> float:
        """Static fixture vs reach, when no per-request observation is given."""

        floor, _source = self.evaluate_floor(None)
        return floor

    def evaluate_floor(self, observed_surface_floor_m: float | None) -> tuple[float, str]:
        """Floor actually enforced, and which limit named it.

        Observed replaces the static fixture (a leftover sponge millimetre
        must not win over a live plane). Neither value may lower the arm
        below the reach envelope. Written without ``min``/``max``/``clamp``
        because ``TestTheWorkspaceGate`` refuses those calls on this class.
        """

        limit = self.min_m[2]
        source = "reach_envelope"
        if observed_surface_floor_m is not None:
            gated = observed_surface_floor_m - SEAT_FLOOR_M
            if gated > limit:
                limit = gated
                source = "observed_support_plane"
            return limit, source
        if self.surface_floor_m is not None:
            if self.surface_floor_m > limit:
                limit = self.surface_floor_m
                source = "static_fixture"
        return limit, source

    def outside(
        self,
        position_m: tuple[float, float, float],
        *,
        observed_surface_floor_m: float | None = None,
    ) -> str | None:
        """Which axis is out and by how much, or None.

        The message names the axis, the overshoot and the limit, because a
        refusal that only says "outside" cannot be acted on — the caller has to
        know what to change and by how much. **It also names which of the two
        limits stopped it**: "move the object" and "the arm cannot go there"
        are different instructions, and one sentence for both is what sent
        09-10 looking at the planner for an hour.
        """

        for axis, value in enumerate(position_m):
            low, high = self.min_m[axis], self.max_m[axis]
            name = "xyz"[axis]
            if value < low:
                return (
                    f"{name}={value:.4f} m is {low - value:.4f} m below the reach envelope "
                    f"minimum {low:.4f}"
                )
            if value > high:
                return (
                    f"{name}={value:.4f} m is {value - high:.4f} m above the reach envelope "
                    f"maximum {high:.4f}"
                )
        floor, source = self.evaluate_floor(observed_surface_floor_m)
        if source == "reach_envelope":
            return None
        if position_m[2] < floor:
            label = (
                "observed support floor"
                if source == "observed_support_plane"
                else "work-surface floor"
            )
            return (
                f"z={position_m[2]:.4f} m is {floor - position_m[2]:.4f} m below the {label} "
                f"{floor:.4f} (the reach envelope would allow {self.min_m[2]:.4f} — this is "
                f"the fixture limit, not the arm's)"
            )
        return None


def move_line_problem(
    request: MoveLineRequest, *, base_frame: str, workspace: WorkspaceBox
) -> str | None:
    """Why this request must not reach `movel`, or None.

    Every gate here refuses rather than repairs. A clamped speed, an assumed
    frame or a defaulted timeout would each turn "the caller asked for
    something we cannot honour" into a motion nobody requested.
    """

    if not base_frame:
        return "base_frame is unset; the target frame cannot be checked"
    if request.frame_id != base_frame:
        return (
            f"target frame {request.frame_id!r} is not the base frame {base_frame!r}; "
            "this server does not transform"
        )
    if request.stamp_sec == 0 and request.stamp_nanosec == 0:
        return "target has no stamp; 'unstamped' and 1970 are the same bits"
    for name, value in (
        ("position_m", request.position_m),
        ("orientation_xyzw", request.orientation_xyzw),
    ):
        for item in value:
            if not math.isfinite(item):
                return f"{name} carries a non-finite value"
    norm = math.sqrt(sum(item * item for item in request.orientation_xyzw))
    if not (0.9 <= norm <= 1.1):
        # Not normalised for the caller: a quaternion this far off is a wrong
        # quantity, not a rounding error, and scaling it hides that.
        return f"orientation is not a unit quaternion (norm {norm:.4f})"
    for name, ratio in (("speed_ratio", request.speed_ratio), ("accel_ratio", request.accel_ratio)):
        if not (SPEED_RATIO_MIN <= ratio <= SPEED_RATIO_MAX):
            return f"{name} {ratio} is outside {SPEED_RATIO_MIN}–{SPEED_RATIO_MAX}"
    if request.timeout_ms <= 0:
        return "timeout_ms must be positive; there is no server default"
    observed: float | None = None
    if request.has_surface_floor:
        observed = float(request.surface_floor_m)
        if not math.isfinite(observed):
            return "observed surface floor is not finite"
    out = workspace.outside(request.position_m, observed_surface_floor_m=observed)
    if out is not None:
        # 09-08: a target past the arm's limits made the controller switch its
        # own servos off. Nobody pressed stop; the robot refused, after the
        # request had already reached it.
        return f"target is outside the configured workspace: {out}"
    return None


@dataclass(frozen=True, slots=True)
class CommandOutcome:
    command_id: str
    success: bool
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class DriverResult:
    success: bool
    code: str = CODE_OK
    detail: str = ""


class MotionDriver(Protocol):
    def is_ready(self) -> bool: ...

    def home(self, speed_ratio: float) -> DriverResult: ...

    def jog(self, axis: str, distance: float, speed_ratio: float) -> DriverResult: ...

    def send_move_line(
        self,
        posx: list[float],
        speed_ratio: float,
        accel_ratio: float,
        *,
        joints_rad: tuple[float, ...] | None = None,
    ) -> DriverResult:
        """Send the straight-line move and return. **Not arrival** — the caller
        judges that from `/dsr01/joint_states` (ADR 0005 W3).

        `joints_rad` is the sample the node already freshness-checked and
        singularity-gated. Missing joints are a refusal, not full speed.
        """
        ...

    def cancelled(self) -> bool:
        """True once `stop`/`emergency_stop` has been asked for."""
        ...

    def stop(self) -> DriverResult: ...

    def emergency_stop(self) -> DriverResult: ...

    def send_move_joint(
        self, posj: list[float], speed_ratio: float, accel_ratio: float
    ) -> DriverResult: ...

    def read_tool_force(
        self, ref: int = 1
    ) -> tuple[float, float, float, float, float, float] | None: ...

    def read_posj(self) -> tuple[float, ...] | None: ...

    def read_motion_state(self) -> str: ...


class MotionSlot:
    """One in-flight home/jog. Acquire never waits."""

    __slots__ = ("_occupied",)

    def __init__(self) -> None:
        self._occupied = False

    @property
    def occupied(self) -> bool:
        return self._occupied

    def acquire(self) -> bool:
        if self._occupied:
            return False
        self._occupied = True
        return True

    def release(self) -> None:
        self._occupied = False


def handle_command(
    command: IncomingCommand,
    slot: MotionSlot,
    driver: MotionDriver,
) -> CommandOutcome:
    if not command.command_id:
        return _fail(command, CODE_INVALID_COMMAND, "command_id is empty")
    if command.kind == KIND_EMERGENCY_STOP:
        return _fail(
            command,
            CODE_REJECTED_KIND,
            "emergency_stop is not executed on the command topic; use the Trigger",
        )
    if command.kind not in EXECUTED_KINDS:
        return _fail(command, CODE_REJECTED_KIND, f"kind {command.kind!r} is not executed")
    # `stop` must not be refused (ADR 0003 decision 1). speed_ratio is a jog/home
    # motion parameter; a `ros2 topic pub` stop with the msg default 0 would
    # otherwise come back `invalid_command` and never halt the arm.
    if command.kind != KIND_STOP and not (
        SPEED_RATIO_MIN <= command.speed_ratio <= SPEED_RATIO_MAX
    ):
        return _fail(
            command,
            CODE_INVALID_COMMAND,
            f"speed_ratio {command.speed_ratio} is outside {SPEED_RATIO_MIN}–{SPEED_RATIO_MAX}",
        )
    if command.kind == KIND_JOG:
        jog_error = _jog_problem(command)
        if jog_error is not None:
            return _fail(command, CODE_INVALID_COMMAND, jog_error)

    if command.kind in SERIALIZED_KINDS:
        if not slot.acquire():
            return _fail(
                command,
                CODE_MOTION_IN_FLIGHT,
                "another home/jog is already in flight",
            )
        try:
            return _run(command, driver)
        finally:
            slot.release()
    return _run(command, driver)


def handle_estop(driver: MotionDriver) -> DriverResult:
    """Trigger lane. Does not take the motion slot.

    A raise here would leave ``/robot_control_node/emergency_stop`` without a
    ``std_srvs/Trigger`` reply. Failure is ``success=false`` on that reply —
    not an idle snapshot.
    """

    try:
        return driver.emergency_stop()
    except Exception as error:  # noqa: BLE001 - the Trigger must still answer
        return DriverResult(False, CODE_DSR_FAILED, f"emergency_stop raised: {error}")


def _jog_problem(command: IncomingCommand) -> str | None:
    if command.axis not in JOG_AXES:
        return f"jog requires axis in {sorted(JOG_AXES)}"
    if command.distance == 0.0:
        return "jog requires a non-zero distance"
    return None


def _run(command: IncomingCommand, driver: MotionDriver) -> CommandOutcome:
    if not driver.is_ready():
        return _fail(command, CODE_NOT_CONNECTED, "DSR is not connected")
    if command.kind == KIND_HOME:
        result = driver.home(command.speed_ratio)
    elif command.kind == KIND_JOG:
        result = driver.jog(command.axis, command.distance, command.speed_ratio)
    else:
        result = driver.stop()
    if result.success:
        return CommandOutcome(
            command.command_id, True, CODE_OK, result.detail or "command completed"
        )
    code = result.code if result.code else CODE_DSR_FAILED
    return _fail(command, code, result.detail or "command failed")


def _fail(command: IncomingCommand, code: str, detail: str) -> CommandOutcome:
    return CommandOutcome(command.command_id, False, code, detail)


def handle_move_joint(
    target_deg: Sequence[float],
    speed_ratio: float,
    accel_ratio: float,
    timeout_ms: int,
    slot: MotionSlot,
    driver: MotionDriver,
    *,
    poll_interval_sec: float = 0.05,
    tolerance_deg: float = JOINT_SETTLED_TOLERANCE_DEG,
    settled_samples: int = JOINT_SETTLED_SAMPLES_REQUIRED,
) -> MoveJointOutcome:
    if len(target_deg) != 6:
        return MoveJointOutcome(
            False,
            CODE_INVALID_COMMAND,
            f"target_deg must have 6 elements, got {len(target_deg)}",
        )
    try:
        targets = [float(x) for x in target_deg]
    except (TypeError, ValueError):
        return MoveJointOutcome(
            False,
            CODE_INVALID_COMMAND,
            "target_deg elements must be numeric",
        )

    if not (MOVE_JOINT_SPEED_MIN <= speed_ratio <= MOVE_JOINT_SPEED_MAX):
        return MoveJointOutcome(
            False,
            CODE_INVALID_COMMAND,
            f"speed_ratio {speed_ratio} is outside {MOVE_JOINT_SPEED_MIN}–{MOVE_JOINT_SPEED_MAX}",
        )

    if not (MOVE_JOINT_ACCEL_MIN <= accel_ratio <= MOVE_JOINT_ACCEL_MAX):
        return MoveJointOutcome(
            False,
            CODE_INVALID_COMMAND,
            f"accel_ratio {accel_ratio} is outside {MOVE_JOINT_ACCEL_MIN}–{MOVE_JOINT_ACCEL_MAX}",
        )

    if timeout_ms <= 0:
        return MoveJointOutcome(
            False,
            CODE_INVALID_COMMAND,
            "timeout_ms must be positive; there is no server default",
        )

    if not driver.is_ready():
        return MoveJointOutcome(False, CODE_NOT_CONNECTED, "DSR is not connected")

    if not slot.acquire():
        return MoveJointOutcome(
            False,
            CODE_MOTION_IN_FLIGHT,
            "another motion is already in flight",
        )

    try:
        result = driver.send_move_joint(targets, speed_ratio, accel_ratio)
        if not result.success:
            return MoveJointOutcome(
                False,
                result.code or CODE_DSR_FAILED,
                result.detail or "send_move_joint failed",
            )

        timeout_sec = timeout_ms / 1000.0
        deadline = time.monotonic() + timeout_sec
        settled_count = 0

        while time.monotonic() < deadline:
            motion_state = (
                driver.read_motion_state() if hasattr(driver, "read_motion_state") else ""
            )
            if motion_state == "stopped":
                return MoveJointOutcome(False, CODE_CANCELLED, "motion was stopped")

            current_posj = driver.read_posj() if hasattr(driver, "read_posj") else None
            if current_posj is not None and len(current_posj) == 6:
                diffs = [abs(c - t) for c, t in zip(current_posj, targets, strict=True)]
                if max(diffs) <= tolerance_deg:
                    settled_count += 1
                    if settled_count >= settled_samples:
                        return MoveJointOutcome(
                            True, CODE_COMPLETED, "move_joint completed and settled"
                        )
                else:
                    settled_count = 0
            time.sleep(poll_interval_sec)

        # Safety Halt (ADR 0005): Stop moving arm before returning timeout
        try:
            driver.stop()
        except Exception:
            pass

        return MoveJointOutcome(
            False,
            CODE_TIMED_OUT,
            f"move_joint timed out after {timeout_ms}ms; arm stopped",
        )
    finally:
        slot.release()
