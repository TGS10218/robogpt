"""Thin DSR_ROBOT2 wrapper. Import happens only after DR_init is filled.

The Python API (Doosan ROS 2 manual) is the source for function names:

- `set_robot_mode(ROBOT_MODE_AUTONOMOUS)` before motion
- `move_home(target)` — user home, no coordinates in this file
- `jog(jog_axis, ref, speed)` — task axes 6–11, speed % (sign = direction, 0 = stop)
- `check_motion` / `get_current_posj` / `get_current_posx` for observation
- `DSR_ROBOT2.py` does **not** wrap `move_stop` (jazzy, checked 09-06). Stop and
  estop therefore go through an injected `move_stop` sender — the node's
  `dsr_msgs2/srv/MoveStop` client, `call_async` on
  `/<robot_id>/dsr_controller2/motion/move_stop` (P1 `m0609_*` path,
  inbox/주제/robot-stop-미동작/P1대비-원인.md). If no request can leave, stop and
  estop **report failure** — there is no fallback: `jog(..., speed=0)` only ends
  a jog (the jog loop already sends it itself on `_cancel`) and it would spin the
  DSR support node from the stop lane (P1대비-원인 §4, 큐 28 jog 간헐 거부).

`DSR_ROBOT2` uses `spin_until_future_complete` on `DR_init.__dsr__node`. That
node must not be the spinning `robot_control_node`, or a callback would nest
spin on itself. The node passes a dedicated support node with namespace
`dsr01` so relative DSR client names resolve under `/dsr01/...`.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from typing import Any

from .dispatch import (
    CODE_CANCELLED,
    CODE_DSR_FAILED,
    CODE_NOT_CONNECTED,
    CODE_OK,
    DriverResult,
)
from .snapshot import (
    MOTION_IDLE,
    MOTION_MOVING,
    MOTION_STOPPED,
    MOTION_UNKNOWN,
    Observation,
    robot_state_or_none,
)
from .wrist import wrist_speed_scale

# Manual: jog_axis 6–11 are TASK X,Y,Z,rx,ry,rz. 0–5 are joints; we do not use those.
_TASK_JOG_AXIS = {"x": 6, "y": 7, "z": 8, "rx": 9, "ry": 10, "rz": 11}
_TASK_INDEX = {"x": 0, "y": 1, "z": 2, "rx": 3, "ry": 4, "rz": 5}

# Manual: resulting jog speed = 250 mm/s × speed[%]. Used only as a poll timeout.
_JOG_MM_PER_SEC_AT_FULL = 250.0
_MOVE_REFERENCE_BASE = 0
# movel takes absolute mm/s and mm/s^2, not a ratio (vendor MoveLine.srv). The
# band 0.05-0.5 the rest of this node speaks in is turned into those here, and
# these two ceilings are the only place the translation happens. They are the
# arm's rated task-space limits, not a measured safe speed for a loaded
# gripper - narrowing them is a decision, not a code change.
_MOVE_LINE_MAX_VEL_MM_S = 250.0
_MOVE_LINE_MAX_ACC_MM_S2 = 1000.0
_DR_HOME_TARGET_USER = 1
# MoveStop.srv / DSR_ROBOT2.py:277-280 / DRFC.h:426-430 — same numbering in all three.
STOP_MODE_QSTOP_STO = 0  # Quick stop, Stop Category 1 without STO
STOP_MODE_QSTOP = 1  # Quick stop, Stop Category 2 — the value P1 uses
STOP_MODE_SSTOP = 2  # Soft stop
STOP_MODE_HOLD = 3  # Hold, no deceleration ramp (== STOP_TYPE_EMERGENCY in DRFC.h)
STOP_MODE_MIN = STOP_MODE_QSTOP_STO
STOP_MODE_MAX = STOP_MODE_HOLD
# Defaults follow P1대비-원인 최소 방향 ③ (estop 1, not 0). They are node parameters
# (`stop_mode_estop` / `stop_mode_stop`, 0..3); 0 stays selectable if 질의 6-4 answers so.
DEFAULT_STOP_MODE_ESTOP = STOP_MODE_QSTOP
DEFAULT_STOP_MODE_STOP = STOP_MODE_SSTOP
MoveStopSender = Callable[[int], DriverResult]
# emergency-stop primitive chosen by the node (09-07 한현준: `system/servo_off {stop_type: 3}`,
# recovery is `system/set_robot_control {robot_control: 3}` by a person). Takes no argument:
# the node owns the request contents.
EstopSender = Callable[[], DriverResult]
_DR_STATE_IDLE = 0
_DR_STATE_BUSY = 2
_SPEED_FLOOR = 0.05


class NullDriver:
    """Bound when DSR_ROBOT2 cannot be imported. Commands fail; observe is disconnected."""

    def is_ready(self) -> bool:
        return False

    def home(self, speed_ratio: float) -> DriverResult:
        del speed_ratio
        return DriverResult(False, CODE_NOT_CONNECTED, "DSR_ROBOT2 is not bound")

    def jog(self, axis: str, distance: float, speed_ratio: float) -> DriverResult:
        del axis, distance, speed_ratio
        return DriverResult(False, CODE_NOT_CONNECTED, "DSR_ROBOT2 is not bound")

    def send_move_line(
        self,
        posx: list[float],
        speed_ratio: float,
        accel_ratio: float,
        *,
        joints_rad: tuple[float, ...] | None = None,
    ) -> DriverResult:
        del posx, speed_ratio, accel_ratio, joints_rad
        return DriverResult(False, CODE_NOT_CONNECTED, "DSR_ROBOT2 is not bound")

    def cancelled(self) -> bool:
        return False

    def stop(self) -> DriverResult:
        return DriverResult(False, CODE_NOT_CONNECTED, "DSR_ROBOT2 is not bound")

    def emergency_stop(self) -> DriverResult:
        return DriverResult(
            False, CODE_NOT_CONNECTED, "DSR_ROBOT2 is not bound; no stop was issued"
        )

    def observe(self) -> Observation | None:
        return Observation(connected=False, detail="DSR_ROBOT2 is not bound")

    def read_tcp_zyz_deg(self) -> tuple[float, float, float] | None:
        return None

    def send_move_joint(
        self, posj: list[float], speed_ratio: float, accel_ratio: float
    ) -> DriverResult:
        del posj, speed_ratio, accel_ratio
        return DriverResult(False, CODE_NOT_CONNECTED, "DSR_ROBOT2 is not bound")

    def read_tool_force(
        self, ref: int = 1
    ) -> tuple[float, float, float, float, float, float] | None:
        del ref
        return None

    def read_posj(self) -> tuple[float, ...] | None:
        return None

    def read_motion_state(self) -> str:
        return MOTION_UNKNOWN


class DsrDriver:
    """One bound `DSR_ROBOT2` module. Motion calls share a lock; stop/estop do not.

    `move_stop` is the node's async `MoveStop` sender: it returns as soon as the
    request has left (success) or could not leave (failure). `stop_mode_*` are
    the values put on the wire; the API module's `DR_*` constants are not
    consulted, the numbering is fixed by `MoveStop.srv`.
    """

    def __init__(
        self,
        api: Any,
        *,
        move_stop: MoveStopSender | None = None,
        estop: EstopSender | None = None,
        stop_mode_stop: int = DEFAULT_STOP_MODE_STOP,
        stop_mode_estop: int = DEFAULT_STOP_MODE_ESTOP,
    ) -> None:
        self._api = api
        self._move_stop = move_stop
        self._estop = estop
        self._stop_mode_stop = int(stop_mode_stop)
        self._stop_mode_estop = int(stop_mode_estop)
        self._motion_lock = threading.Lock()
        self._cancel = threading.Event()
        self._last_jog_axis = 6
        self._ready = False

    def prepare(self) -> DriverResult:
        """Autonomous mode is a *state*, not a request. Ready is decided by reading it.

        09-10 19:05:55 and 19:17:34: two `robot_control_node` restarts each sent
        `set_robot_mode(AUTONOMOUS)`, the controller refused both
        (`OnLogAlarm` level 2 group 5 index **7170**
        `OPERATION_PARAM_INVALID_SYSTEM_STATE`, `DRFC.h:1339 @816ecb5`) and
        `get_robot_mode` answered **1 AUTONOMOUS** the whole time — the arm was
        connected, autonomous, `STATE_STANDBY`. `prepare` failed on the refusal
        alone, so `is_ready()` stayed false and every `move_line`/`home`/`jog`
        was refused with "DSR is not connected"; on that path the arm is only
        recoverable by a full bringup cycle. The 09-08 audit had already named
        the shape of this (「모드만 안 걸린 것이다」).

        So a refused request is not the end: read the mode back and let the
        answer decide. If it is already autonomous the precondition holds and we
        are ready. If it is not, this still fails — the read-back can only
        confirm the state, never invent it — and the detail names the mode so the
        reader looks at the robot instead of the network.
        """

        set_mode = getattr(self._api, "set_robot_mode", None)
        mode = getattr(self._api, "ROBOT_MODE_AUTONOMOUS", 1)
        if set_mode is None:
            return DriverResult(False, CODE_DSR_FAILED, "set_robot_mode is missing")
        try:
            ret = set_mode(mode)
        except Exception as error:  # noqa: BLE001 - reported to the node
            return DriverResult(False, CODE_DSR_FAILED, f"set_robot_mode failed: {error}")
        if _failed_ret(ret):
            current = self._read_robot_mode()
            if current is not None and current == _as_int(mode):
                self._ready = True
                return DriverResult(
                    True, CODE_OK, f"DSR is already in autonomous mode (robot_mode={current})"
                )
            found = "unreadable" if current is None else str(current)
            return DriverResult(
                False,
                CODE_DSR_FAILED,
                f"set_robot_mode returned failure and robot_mode is {found}, "
                f"not autonomous ({_as_int(mode)})",
            )
        self._ready = True
        return DriverResult(True, CODE_OK, "DSR autonomous mode set")

    def _read_robot_mode(self) -> int | None:
        """The mode the controller reports, or None if it cannot be read.

        `DSR_ROBOT2.get_robot_mode` returns `result.robot_mode`, `-1` when the
        service answers nothing, and can raise `UnboundLocalError` when the call
        itself throws — `ret` is only bound in the `else` branch
        (`dsr_common2/imp/DSR_ROBOT2.py:647-666 @816ecb5`). None of those three
        may turn into a mode number.
        """

        get_mode = getattr(self._api, "get_robot_mode", None)
        if get_mode is None:
            return None
        try:
            ret = get_mode()
        except Exception:  # noqa: BLE001 - an unreadable mode is a refusal, not a crash
            return None
        value = _as_int(ret)
        if value is None or value < 0:
            return None
        return value

    def is_ready(self) -> bool:
        return self._ready

    def home(self, speed_ratio: float) -> DriverResult:
        del speed_ratio
        move_home = getattr(self._api, "move_home", None)
        if move_home is None:
            return DriverResult(False, CODE_DSR_FAILED, "move_home is missing")
        self._cancel.clear()
        with self._motion_lock:
            try:
                ret = move_home(getattr(self._api, "DR_HOME_TARGET_USER", _DR_HOME_TARGET_USER))
            except Exception as error:  # noqa: BLE001
                return DriverResult(False, CODE_DSR_FAILED, f"move_home failed: {error}")
        if _failed_ret(ret):
            return DriverResult(False, CODE_DSR_FAILED, "move_home returned failure")
        return DriverResult(True, CODE_OK, "move_home completed")

    def jog(self, axis: str, distance: float, speed_ratio: float) -> DriverResult:
        jog_fn = getattr(self._api, "jog", None)
        if jog_fn is None:
            return DriverResult(False, CODE_DSR_FAILED, "jog is missing")
        jog_axis = _TASK_JOG_AXIS[axis]
        self._last_jog_axis = jog_axis
        speed = math.copysign(max(abs(speed_ratio) * 100.0, 1.0), distance)
        timeout = _jog_timeout_seconds(distance, speed_ratio)
        self._cancel.clear()
        with self._motion_lock:
            start = _as_six(self._read_posx())
            if start is None:
                # Refuse before the arm moves, not after. Everything that stops
                # this jog at the requested distance reads `start`: without it
                # the loop below cannot compare, never breaks, and runs the full
                # timeout — which is the requested travel time times four
                # (`_jog_timeout_seconds`). A 50 mm request keeps jogging for
                # roughly 200 mm and then reports "jog completed". The moment we
                # cannot tell how far the arm went is the moment not to send it
                # (queue 22, T34: "start is None 이면 jog_fn 호출 전에 실패 반환").
                return DriverResult(
                    False, CODE_DSR_FAILED, "jog needs the current pose; posx read failed"
                )
            try:
                ret = jog_fn(jog_axis, _MOVE_REFERENCE_BASE, float(speed))
            except Exception as error:  # noqa: BLE001
                return DriverResult(False, CODE_DSR_FAILED, f"jog failed: {error}")
            if _failed_ret(ret):
                return DriverResult(False, CODE_DSR_FAILED, "jog returned failure")
            index = _TASK_INDEX[axis]
            deadline = time.monotonic() + timeout
            travelled = False
            watch_error: Exception | None = None
            try:
                while not self._cancel.is_set() and time.monotonic() < deadline:
                    pose = _as_six(self._read_posx())
                    if pose is not None and abs(pose[index] - start[index]) >= abs(distance):
                        travelled = True
                        break
                    time.sleep(0.05)
            except Exception as error:  # noqa: BLE001 - reported below, after the halt
                # The arm is moving at this point. Whatever went wrong reading
                # the pose, the one thing that must still happen is speed=0 —
                # so the failure is carried out of the block instead of thrown
                # through it. Before this, a raising `get_current_posx` left the
                # jog running and handed the caller an exception.
                watch_error = error
            finally:
                stop_ret = self._jog_halt(jog_fn, jog_axis)
        if _failed_ret(stop_ret):
            # A stop that did not go out is the worst outcome here, so it is
            # reported first — and it never reads as success, whatever else
            # happened. The watching failure rides along rather than being lost.
            detail = "jog halt (speed=0) failed"
            if watch_error is not None:
                detail = f"{detail}; the pose was also unreadable: {watch_error}"
            return DriverResult(False, CODE_DSR_FAILED, detail)
        if watch_error is not None:
            return DriverResult(
                False, CODE_DSR_FAILED, f"jog stopped: the pose became unreadable: {watch_error}"
            )
        if self._cancel.is_set():
            return DriverResult(True, CODE_OK, "jog halted")
        if not travelled:
            return DriverResult(False, CODE_DSR_FAILED, "jog did not reach the requested distance")
        return DriverResult(True, CODE_OK, "jog completed")

    def send_move_line(
        self,
        posx: list[float],
        speed_ratio: float,
        accel_ratio: float,
        *,
        joints_rad: tuple[float, ...] | None = None,
    ) -> DriverResult:
        """Ask for the straight-line move. **Sends only — this is not arrival.**

        `amovel`, not `movel`: the async form returns as soon as the controller
        accepts the request, and the caller judges completion from
        `/dsr01/joint_states` (ADR 0005 W3). The synchronous form would block
        this thread for the whole motion inside `_motion_lock`, which is the
        cost that got W2 rejected — `observe()` takes that lock non-blocking
        and would hand back `None` for every sample of the move (#225).

        So the lock is held for the **send** and released immediately. Nothing
        here waits, and the success it returns says "the controller took the
        request", which is exactly what `move_home` returning meant in #479 —
        and why that string must never read as "completed".

        `speed_ratio`/`accel_ratio` reach `movel` as `vel`/`acc`. `home` drops
        its ratio because DSR `move_home` has no velocity argument (#460);
        `movel` has one, so dropping it here would be this code's own fault.

        "time" is deliberately omitted. The Doosan API ignores `vel` and `acc`
        whenever `time` is specified, so supplying a separately calculated
        duration would discard the only verified motion ceilings and would not
        prove which interpolation profile the controller uses.

        Vendor ``radius`` / ``blend_type`` are not passed. ``MoveLine.srv`` has
        none of those fields, and blending PRE_GRASP into GRASP would skip
        PRE_CLOSE completion. CONTINUOUS_FLY_IN overlaps the gripper command
        with APPROACH travel in the use case; it does not change this send.

        Wrist scale uses the joints the node already judged. A second
        `get_current_posj` inside this lock is how missing J5 became full
        speed, and `max(vel, 1.0)` after the scale would undo damping.
        """

        amovel = getattr(self._api, "amovel", None)
        if amovel is None:
            return DriverResult(False, CODE_DSR_FAILED, "amovel is missing")
        try:
            scale = wrist_speed_scale(joints_rad)
        except ValueError as error:
            return DriverResult(False, CODE_DSR_FAILED, str(error))
        vel = abs(speed_ratio) * _MOVE_LINE_MAX_VEL_MM_S * scale
        acc = abs(accel_ratio) * _MOVE_LINE_MAX_ACC_MM_S2 * scale
        self._cancel.clear()
        with self._motion_lock:
            try:
                ret = amovel(posx, vel=vel, acc=acc, ref=_MOVE_REFERENCE_BASE)
            except Exception as error:  # noqa: BLE001
                return DriverResult(False, CODE_DSR_FAILED, f"amovel failed: {error}")
        if _failed_ret(ret):
            return DriverResult(False, CODE_DSR_FAILED, "amovel returned failure")
        if self._cancel.is_set():
            # `stop` landed between `_cancel.clear()` and here. Its own MoveStop
            # went out while the arm was still standing, so it stopped nothing —
            # and `amovel` has since started the motion. Without this the caller
            # is told "cancelled" about an arm that is moving and that nobody is
            # halting (작전 09-08 review of #510).
            #
            # The halt leads the result, and a halt that did not go out is never
            # reported as an ordinary cancellation: ADR 0005 keeps stop failure
            # as its own branch, and `jog` already words it this way.
            halt = self._halt(self._stop_mode_stop, "stop")
            if not halt.success:
                return DriverResult(
                    False,
                    CODE_DSR_FAILED,
                    f"stop arrived during the send and the halt failed: {halt.detail}",
                )
            return DriverResult(
                False, CODE_CANCELLED, f"stop arrived during the send; {halt.detail}"
            )
        return DriverResult(True, CODE_OK, f"movel accepted (vel={vel:g} acc={acc:g})")

    def cancelled(self) -> bool:
        """Whether `stop`/`emergency_stop` has been asked for since the send.

        `move_line` watches this the way `jog`'s loop does. `home` does not —
        it clears `_cancel` and never reads it again (:147), which is why a
        `move_line` shaped like `home` could not be stopped.
        """

        return self._cancel.is_set()

    def stop(self) -> DriverResult:
        self._cancel.set()
        return self._halt(self._stop_mode_stop, "stop")

    def emergency_stop(self) -> DriverResult:
        """The estop sender when the node bound one (servo_off), else MoveStop(stop_mode_estop)."""

        self._cancel.set()
        if self._estop is not None:
            return self._dispatch("emergency_stop", self._estop)
        return self._halt(self._stop_mode_estop, "emergency_stop")

    def send_move_joint(
        self, posj: list[float], speed_ratio: float, accel_ratio: float
    ) -> DriverResult:
        amovej_fn = getattr(self._api, "amovej", None)
        if amovej_fn is None:
            return DriverResult(False, CODE_DSR_FAILED, "amovej is missing")
        if len(posj) != 6:
            return DriverResult(False, CODE_DSR_FAILED, f"expected 6 joint angles, got {len(posj)}")
        self._cancel.clear()
        vel = max(float(speed_ratio) * 100.0, 1.0)
        acc = max(float(accel_ratio) * 100.0, 1.0)
        with self._motion_lock:
            try:
                ret = amovej_fn(list(posj), vel=vel, acc=acc)
            except TypeError:
                try:
                    ret = amovej_fn(list(posj), vel, acc)
                except Exception as error:  # noqa: BLE001
                    return DriverResult(False, CODE_DSR_FAILED, f"amovej failed: {error}")
            except Exception as error:  # noqa: BLE001
                return DriverResult(False, CODE_DSR_FAILED, f"amovej failed: {error}")
            if _failed_ret(ret):
                return DriverResult(False, CODE_DSR_FAILED, "amovej returned failure")
        if self._cancel.is_set():
            self.stop()
            return DriverResult(False, "cancelled", "move_joint cancelled immediately")
        return DriverResult(True, CODE_OK, "amovej sent")

    def read_tool_force(
        self, ref: int = 1
    ) -> tuple[float, float, float, float, float, float] | None:
        get_tool_force = getattr(self._api, "get_tool_force", None)
        if get_tool_force is None:
            return None
        try:
            raw = get_tool_force(ref)
        except Exception:  # noqa: BLE001
            return None
        six = _as_six(raw)
        if six is None or len(six) != 6:
            return None
        return (six[0], six[1], six[2], six[3], six[4], six[5])

    def read_posj(self) -> tuple[float, ...] | None:
        try:
            raw = self._call("get_current_posj")
        except Exception:  # noqa: BLE001
            return None
        return _as_six(raw)

    def read_motion_state(self) -> str:
        try:
            code = self._call("check_motion")
        except Exception:  # noqa: BLE001
            return MOTION_UNKNOWN
        return _motion_from_check(code)

    def observe(self) -> Observation | None:
        if not self._motion_lock.acquire(blocking=False):
            return None
        try:
            return self._observe_locked()
        finally:
            self._motion_lock.release()

    def _observe_locked(self) -> Observation:
        try:
            motion_code = self._call("check_motion")
            tcp = _as_six(self._read_posx())
            joints = _as_six(self._call("get_current_posj"))
        except Exception as error:  # noqa: BLE001
            return Observation(connected=False, error=True, detail=str(error)[:1_000])
        if motion_code is None and tcp is None and joints is None:
            return Observation(connected=False, detail="DSR observation returned nothing")
        return Observation(
            connected=True,
            motion=_motion_from_check(motion_code),
            robot_state=self._read_robot_state(),
            tcp_mm_deg=tcp,
            joints_deg=joints,
        )

    def _read_robot_state(self) -> int | None:
        """The controller state, or absence — never at the cost of the other reads.

        `link`/`motion` cannot say "the servo is off": on 09-06 17:50 and 09-07
        16:03 both read connected/idle through a physical E-Stop. This read is
        separately guarded because the vendor `get_robot_state()` returns an
        unbound `ret` when its service call raises; letting that escape would
        turn a live snapshot into a disconnected one.
        """

        try:
            return robot_state_or_none(self._call("get_robot_state"))
        except Exception:  # noqa: BLE001
            return None

    def _halt(self, stop_mode: int, label: str) -> DriverResult:
        """Send MoveStop from this thread and return; never spin the DSR node here.

        Success means the request left. If it cannot leave (no sender, no server,
        exception) the result is a failure with the reason — nothing else is tried,
        so a 200/`success=true` never stands in for a brake that was not requested.
        """

        if self._move_stop is None:
            return DriverResult(False, CODE_DSR_FAILED, f"{label} failed: no MoveStop sender bound")
        return self._dispatch(label, lambda: self._move_stop(stop_mode))

    @staticmethod
    def _dispatch(label: str, send: Callable[[], DriverResult]) -> DriverResult:
        try:
            sent = send()
        except Exception as error:  # noqa: BLE001 - reported, not retried
            return DriverResult(False, CODE_DSR_FAILED, f"{label} failed: sender raised: {error}")
        if sent.success:
            return DriverResult(True, CODE_OK, f"{label}: {sent.detail or 'request sent'}")
        code = sent.code if sent.code and sent.code != CODE_OK else CODE_DSR_FAILED
        return DriverResult(False, code, f"{label} failed: {sent.detail or 'request not sent'}")

    def _jog_halt(self, jog_fn: Callable[..., Any], jog_axis: int) -> Any:
        return jog_fn(jog_axis, _MOVE_REFERENCE_BASE, 0.0)

    def read_tcp_zyz_deg(self) -> tuple[float, float, float] | None:
        """Live Doosan posx Euler, or None. No TF and no IK."""

        try:
            pose = _as_six(self._read_posx())
        except Exception:  # noqa: BLE001 - absence, not a synthesized pose
            return None
        if pose is None:
            return None
        return (pose[3], pose[4], pose[5])

    def _read_posx(self) -> Any:
        raw = self._call("get_current_posx")
        if isinstance(raw, tuple) and raw and raw[0] is not None:
            return raw[0]
        return raw

    def _call(self, name: str) -> Any:
        func = getattr(self._api, name, None)
        if func is None:
            return None
        return func()


def bind_dsr_api(node: Any, *, robot_id: str, robot_model: str) -> Any | None:
    """Fill DR_init, then import DSR_ROBOT2. Returns the module or None."""

    try:
        dr_init = __import__("DR_init")
    except ImportError:
        return None
    dr_init.__dsr__id = robot_id
    dr_init.__dsr__model = robot_model
    dr_init.__dsr__node = node
    try:
        return __import__("DSR_ROBOT2")
    except ImportError:
        return None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return int(value)


def _failed_ret(ret: Any) -> bool:
    if ret is None:
        return True
    if isinstance(ret, bool):
        return not ret
    if isinstance(ret, (int, float)):
        return int(ret) < 0
    return False


def _as_six(values: Any) -> tuple[float, ...] | None:
    if values is None or values is False:
        return None
    if isinstance(values, (int, float)) and values < 0:
        return None
    try:
        axes = tuple(float(value) for value in values)
    except (TypeError, ValueError, OverflowError):
        return None
    if len(axes) != 6:
        return None
    if not all(math.isfinite(axis) for axis in axes):
        # NaN and Inf ride a float fine and nothing upstream stops them, but a
        # pose the arm never held must read as absence. Inf is the worse of the
        # two here: `abs(pose[i] - start[i]) >= abs(distance)` is true for it,
        # so a jog that lost its pose would report "completed" having travelled
        # nothing measurable.
        return None
    return axes


def _motion_from_check(code: Any) -> str:
    if code is None or (isinstance(code, (int, float)) and int(code) < 0):
        return MOTION_UNKNOWN
    status = int(code)
    if status == _DR_STATE_IDLE:
        return MOTION_IDLE
    if status == _DR_STATE_BUSY or status in {1, 3, 4, 5, 6}:
        return MOTION_MOVING
    return MOTION_STOPPED


def _jog_timeout_seconds(distance: float, speed_ratio: float) -> float:
    speed_mm_s = _JOG_MM_PER_SEC_AT_FULL * max(abs(speed_ratio), _SPEED_FLOOR)
    return min(30.0, max(0.5, abs(distance) / speed_mm_s * 4.0 + 0.5))
