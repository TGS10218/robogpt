"""robot_control_node judgment locked without rclpy.

Same split as `latency.py` / `publish_gate.py`: the ROS node imports these
modules, CI imports them from the package path and never loads
`robot_control_node.py`.
"""

from __future__ import annotations

import ast
import math
import sys
import threading
import time
from pathlib import Path

import pytest

from rokey_p2.adapters.ros.robot import COMMAND_QOS as ADAPTER_COMMAND_QOS
from rokey_p2.adapters.ros.robot import COMMAND_RESULT_QOS as ADAPTER_COMMAND_RESULT_QOS
from rokey_p2.adapters.ros.robot import EMERGENCY_STOP_SERVICE as ADAPTER_ESTOP
from rokey_p2.adapters.ros.robot import ROBOT_COMMAND_RESULT_TOPIC as ADAPTER_RESULT_TOPIC
from rokey_p2.adapters.ros.robot import ROBOT_COMMAND_TOPIC as ADAPTER_COMMAND_TOPIC
from rokey_p2.adapters.ros.robot import ROBOT_SNAPSHOT_TOPIC as ADAPTER_SNAPSHOT_TOPIC
from rokey_p2.adapters.ros.robot import SNAPSHOT_QOS as ADAPTER_SNAPSHOT_QOS

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_robot.dispatch import (  # noqa: E402
    CODE_DSR_FAILED,
    CODE_INVALID_COMMAND,
    CODE_MOTION_IN_FLIGHT,
    CODE_NOT_CONNECTED,
    CODE_OK,
    CODE_REJECTED_KIND,
    DriverResult,
    IncomingCommand,
    MotionSlot,
    handle_command,
    handle_estop,
)
from rokey_p2_robot.dsr import DsrDriver, NullDriver  # noqa: E402
from rokey_p2_robot.snapshot import (  # noqa: E402
    LINK_CONNECTED,
    LINK_DISCONNECTED,
    MOTION_IDLE,
    Observation,
    ObservationCache,
    six_axis_or_none,
    take_snapshot,
)
from rokey_p2_robot.topics import (  # noqa: E402
    COMMAND_QOS,
    COMMAND_RESULT_QOS,
    COMMAND_RESULT_TOPIC,
    COMMAND_TOPIC,
    EMERGENCY_STOP_SERVICE,
    MOVE_STOP_RESULT_TOPIC,
    SNAPSHOT_QOS,
    SNAPSHOT_TOPIC,
    QosSpec,
)

NODE_PATH = PKG / "rokey_p2_robot" / "robot_control_node.py"


def _load_node_module_symbols() -> dict[str, object]:
    """Execute only the rclpy-free constants/functions of robot_control_node.py (CI has no ROS)."""

    tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
    wanted = {"ESTOP_SETTLED_STATES", "ROBOT_STATE_NAMES", "estop_verdict", "_probe_id"}
    body = [
        node
        for node in tree.body
        if (isinstance(node, ast.FunctionDef) and node.name in wanted)
        or (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id in wanted for t in node.targets)
        )
    ]
    module = ast.Module(body=body, type_ignores=[])
    namespace: dict[str, object] = {}
    exec(compile(module, str(NODE_PATH), "exec"), namespace)  # noqa: S102 - our own file
    return namespace


def _node_function(name: str) -> ast.FunctionDef:
    tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} is not defined in {NODE_PATH.name}")


def _calls_name(function: ast.FunctionDef, name: str) -> bool:
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name:
            return True
    return False


def _names_and_attrs(node: ast.AST) -> set[str]:
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
    return found


def _is_message_observed_at(target: ast.AST) -> bool:
    current = target
    while isinstance(current, ast.Attribute):
        if current.attr == "observed_at" and isinstance(current.value, ast.Name):
            return current.value.id == "message"
        current = current.value
    return False


def _self_attr_name(node: ast.AST | None) -> str | None:
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    ):
        return node.attr
    return None


def _call_kwarg(call: ast.Call, name: str) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _callback_group_aliases(tree: ast.AST, groups: tuple[str, ...]) -> list[tuple[str, str]]:
    aliases: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = _self_attr_name(node.targets[0])
        source = _self_attr_name(node.value)
        if target in groups and source in groups and target != source:
            aliases.append((target, source))
    return aliases


class FakeDriver:
    def __init__(self) -> None:
        self.ready = True
        self.calls: list[tuple[str, object]] = []
        self.block_home = threading.Event()
        self.entered_home = threading.Event()
        self.fail_home = False
        self.observed = Observation(
            connected=True,
            motion=MOTION_IDLE,
            tcp_mm_deg=(1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
            joints_deg=(0.0, 10.0, 20.0, 30.0, 40.0, 50.0),
        )

    def is_ready(self) -> bool:
        return self.ready

    def home(self, speed_ratio: float) -> DriverResult:
        self.calls.append(("home", speed_ratio))
        self.entered_home.set()
        if self.block_home.is_set():
            self.block_home.wait(timeout=2.0)
        if self.fail_home:
            return DriverResult(False, "dsr_failed", "home failed")
        return DriverResult(True, CODE_OK, "home ok")

    def jog(self, axis: str, distance: float, speed_ratio: float) -> DriverResult:
        self.calls.append(("jog", (axis, distance, speed_ratio)))
        return DriverResult(True, CODE_OK, "jog ok")

    def stop(self) -> DriverResult:
        self.calls.append(("stop", None))
        return DriverResult(True, CODE_OK, "stop ok")

    def emergency_stop(self) -> DriverResult:
        self.calls.append(("emergency_stop", None))
        return DriverResult(True, CODE_OK, "estop ok")

    def observe(self) -> Observation:
        return self.observed


def _cmd(kind: str, **kwargs: object) -> IncomingCommand:
    values = {"command_id": "cmd-1", "kind": kind, **kwargs}
    return IncomingCommand(**values)  # type: ignore[arg-type]


class TestDispatch:
    def test_emergency_stop_on_the_command_topic_is_not_executed(self) -> None:
        driver = FakeDriver()
        outcome = handle_command(_cmd("emergency_stop"), MotionSlot(), driver)
        assert outcome.success is False
        assert outcome.code == CODE_REJECTED_KIND
        assert driver.calls == []

    def test_unknown_kind_is_not_executed(self) -> None:
        driver = FakeDriver()
        outcome = handle_command(_cmd("move_line"), MotionSlot(), driver)
        assert outcome.success is False
        assert outcome.code == CODE_REJECTED_KIND
        assert driver.calls == []

    def test_second_home_is_rejected_without_waiting(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        assert slot.acquire() is True
        started = time.monotonic()
        outcome = handle_command(_cmd("home"), slot, driver)
        assert time.monotonic() - started < 0.2
        assert outcome.success is False
        assert outcome.code == CODE_MOTION_IN_FLIGHT
        assert driver.calls == []

    def test_second_jog_is_rejected_stop_is_not(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        slot.acquire()
        jog = handle_command(
            _cmd("jog", axis="x", distance=1.0),
            slot,
            driver,
        )
        stop = handle_command(_cmd("stop"), slot, driver)
        assert jog.code == CODE_MOTION_IN_FLIGHT
        assert stop.success is True
        assert [name for name, _ in driver.calls] == ["stop"]

    def test_stop_is_not_rejected_on_speed_ratio(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        slot.acquire()
        # RobotCommand.speed_ratio defaults to 0; a `ros2 topic pub` stop
        # must still halt. Busy home/jog must not gate it either.
        outcome = handle_command(_cmd("stop", speed_ratio=0.0), slot, driver)
        assert outcome.success is True
        assert outcome.code == CODE_OK
        assert [name for name, _ in driver.calls] == ["stop"]
        assert slot.occupied is True

    def test_home_and_jog_still_reject_out_of_range_speed_ratio(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        home = handle_command(_cmd("home", speed_ratio=0.0), slot, driver)
        jog = handle_command(
            _cmd("jog", axis="x", distance=1.0, speed_ratio=0.9),
            slot,
            driver,
        )
        assert home.code == CODE_INVALID_COMMAND
        assert jog.code == CODE_INVALID_COMMAND
        assert driver.calls == []

    def test_jog_without_axis_or_zero_distance_is_rejected(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        missing = handle_command(_cmd("jog", distance=1.0), slot, driver)
        zero = handle_command(_cmd("jog", axis="x", distance=0.0), slot, driver)
        assert missing.code == CODE_INVALID_COMMAND
        assert zero.code == CODE_INVALID_COMMAND
        assert driver.calls == []

    def test_empty_command_id_is_rejected(self) -> None:
        driver = FakeDriver()
        outcome = handle_command(_cmd("home", command_id=""), MotionSlot(), driver)
        assert outcome.code == CODE_INVALID_COMMAND
        assert driver.calls == []

    def test_not_connected_driver_fails_without_pretending_success(self) -> None:
        driver = FakeDriver()
        driver.ready = False
        outcome = handle_command(_cmd("home"), MotionSlot(), driver)
        assert outcome.success is False
        assert outcome.code == CODE_NOT_CONNECTED
        assert driver.calls == []

    def test_successful_home_releases_the_slot(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        first = handle_command(_cmd("home"), slot, driver)
        second = handle_command(_cmd("home", command_id="cmd-2"), slot, driver)
        assert first.success is True
        assert second.success is True
        assert slot.occupied is False

    def test_estop_does_not_take_the_motion_slot(self) -> None:
        driver = FakeDriver()
        slot = MotionSlot()
        slot.acquire()
        result = handle_estop(driver)
        assert result.success is True
        assert slot.occupied is True
        assert [name for name, _ in driver.calls] == ["emergency_stop"]

    def test_estop_runs_while_home_is_blocked(self) -> None:
        driver = FakeDriver()
        driver.block_home.set()
        slot = MotionSlot()

        def run_home() -> None:
            handle_command(_cmd("home"), slot, driver)

        worker = threading.Thread(target=run_home)
        worker.start()
        assert driver.entered_home.wait(timeout=1.0)
        started = time.monotonic()
        result = handle_estop(driver)
        assert time.monotonic() - started < 0.2
        assert result.success is True
        driver.block_home.clear()
        worker.join(timeout=1.0)
        names = [name for name, _ in driver.calls]
        assert "home" in names
        assert "emergency_stop" in names

    def test_estop_raise_is_a_failed_result_not_idle(self) -> None:
        """DoD: Trigger still answers; failure is not a disguised idle snapshot."""

        class Boom:
            def emergency_stop(self) -> DriverResult:
                raise RuntimeError("vendor call died")

        result = handle_estop(Boom())  # type: ignore[arg-type]
        assert result.success is False
        assert result.code == CODE_DSR_FAILED
        assert "raised" in result.detail
        assert MOTION_IDLE not in result.detail


class TestRobotStateField:
    """0 is INITIALIZING, so absence has to ride on the flag (ADR 0003 decision 3)."""

    def test_unreadable_state_is_absence_not_a_number(self) -> None:
        from rokey_p2_robot.snapshot import robot_state_or_none

        assert robot_state_or_none(0) == 0, "0 is INITIALIZING, a real state"
        assert robot_state_or_none(3) == 3
        assert robot_state_or_none(15) == 15
        for absent in (None, -1, 16, 99, "3", 3.5, True, False, object()):
            assert robot_state_or_none(absent) is None, absent

    def test_only_an_int_counts_as_a_state(self) -> None:
        """PR #390: "the gate takes int only" — the wording is the contract.

        A float that happens to equal 3 is still not what the controller
        reported, so `3.0` is absence, not state 3. `bool` is an `int`
        subclass and has to be turned away by name.
        """

        from rokey_p2_robot.snapshot import robot_state_or_none

        assert robot_state_or_none(3) == 3, "an int in range is the state"
        assert robot_state_or_none(3.0) is None, "a float is not a controller read"
        assert robot_state_or_none(0.0) is None, "not even when it equals state 0"
        assert robot_state_or_none("3") is None, "a string is not a controller read"
        assert robot_state_or_none(16) is None, "GetRobotState.srv stops at 15"
        assert robot_state_or_none(True) is None, "bool is an int subclass, not a state"

    def test_a_non_finite_state_is_absence_not_an_exception(self) -> None:
        """inf raises OverflowError inside int(), which is not a ValueError."""

        from rokey_p2_robot.snapshot import robot_state_or_none

        for absent in (float("inf"), float("-inf"), float("nan")):
            assert robot_state_or_none(absent) is None, absent

    def test_a_bad_state_does_not_take_the_rest_of_the_observation_with_it(self) -> None:
        """One unusable state is one missing field, not a lost snapshot."""

        cache = ObservationCache()
        axes = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
        got = cache.apply(
            Observation(
                connected=True,
                motion=MOTION_IDLE,
                robot_state=float("inf"),
                tcp_mm_deg=axes,
                joints_deg=axes,
            )
        )
        assert (got.has_robot_state, got.robot_state) == (False, None)
        assert got.tcp_mm_deg == axes, "the pose was read; a bad state must not erase it"
        assert got.joints_deg == axes
        assert got.link == LINK_CONNECTED
        assert got.revision == 1, "the observation was published, not skipped"

    def test_cache_gates_the_state_and_disconnected_has_none(self) -> None:
        cache = ObservationCache()
        assert cache.current.has_robot_state is False
        assert cache.current.robot_state is None

        got = cache.apply(Observation(connected=True, motion=MOTION_IDLE, robot_state=3))
        assert (got.has_robot_state, got.robot_state) == (True, 3)

        got = cache.apply(Observation(connected=True, motion=MOTION_IDLE, robot_state=None))
        assert (got.has_robot_state, got.robot_state) == (False, None)

    def test_node_publishes_the_flag_and_never_a_state_it_did_not_read(self) -> None:
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "message.has_robot_state = snapshot.has_robot_state" in source
        tree = ast.parse(source)
        publish = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_publish_snapshot"
        )
        guarded = [
            node
            for node in ast.walk(publish)
            if isinstance(node, ast.If) and "has_robot_state" in _names_and_attrs(node.test)
        ]
        assert guarded, "robot_state must only be assigned behind the has_robot_state guard"

    class _ObserveApi:
        """Reads that succeed, plus a controller state under the test's control."""

        def __init__(self, state: object) -> None:
            self._state = state

        def check_motion(self) -> int:
            return 0

        def get_current_posj(self) -> list[float]:
            return [0.0, 0.0, 90.0, 0.0, 90.0, 0.0]

        def get_current_posx(self) -> tuple[list[float], int]:
            return [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], 0

        def get_robot_state(self) -> object:
            if isinstance(self._state, Exception):
                raise self._state
            return self._state

    def test_observation_carries_the_state_it_read(self) -> None:
        observation = DsrDriver(self._ObserveApi(3)).observe()

        assert observation is not None
        assert observation.connected is True
        assert observation.robot_state == 3

    def test_a_failed_state_read_does_not_take_down_the_observation(self) -> None:
        """The vendor `get_robot_state()` returns an unbound `ret` when its
        service call raises. That must cost the state only — joints and TCP were
        already read, and reporting them as a disconnected robot would be a lie."""

        for broken in (UnboundLocalError("ret"), RuntimeError("no service"), -1, None):
            observation = DsrDriver(self._ObserveApi(broken)).observe()

            assert observation is not None
            assert observation.connected is True, broken
            assert observation.robot_state is None, broken
            assert observation.joints_deg == (0.0, 0.0, 90.0, 0.0, 90.0, 0.0), broken


class TestSnapshot:
    def test_missing_observation_does_not_fill_arrays(self) -> None:
        cache = ObservationCache()
        fields = cache.apply(Observation(connected=False))
        assert fields.link == LINK_DISCONNECTED
        assert fields.has_tcp is False
        assert fields.has_joints is False
        assert fields.tcp_mm_deg is None
        assert fields.joints_deg is None

    def test_revision_is_monotonic_and_commands_do_not_write_the_cache(self) -> None:
        cache = ObservationCache()
        driver = FakeDriver()
        first = cache.apply(driver.observe())
        handle_command(_cmd("jog", axis="z", distance=-1.0), MotionSlot(), driver)
        assert cache.current == first
        second = cache.apply(
            Observation(
                connected=True,
                motion=MOTION_IDLE,
                tcp_mm_deg=(9.0, 8.0, 7.0, 6.0, 5.0, 4.0),
                joints_deg=(1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
            )
        )
        assert second.revision == first.revision + 1
        assert second.has_tcp is True
        assert second.tcp_mm_deg == (9.0, 8.0, 7.0, 6.0, 5.0, 4.0)

    def test_wrong_length_pose_is_absence_not_padded_zeros(self) -> None:
        assert six_axis_or_none((1.0, 2.0)) is None
        cache = ObservationCache()
        fields = cache.apply(Observation(connected=True, tcp_mm_deg=(0.0, 0.0), joints_deg=None))
        assert fields.has_tcp is False
        assert fields.link == LINK_CONNECTED

    def test_take_snapshot_does_not_restamp_when_observe_returns_none(self) -> None:
        cache = ObservationCache()
        first = take_snapshot(
            cache,
            Observation(connected=True, motion=MOTION_IDLE),
            observed_at=(10, 20),
        )
        assert first is not None
        assert first.observed_at == (10, 20)
        skipped = take_snapshot(cache, None, observed_at=(99, 0))
        assert skipped is None
        assert cache.current is first
        assert cache.current.observed_at == (10, 20)
        assert cache.current.revision == 1

    def test_snapshot_timer_stamps_through_take_snapshot_not_clock(self) -> None:
        timer = _node_function("_on_snapshot_timer")
        assert _calls_name(timer, "take_snapshot")
        publisher = _node_function("_publish_snapshot")
        assert "get_clock" not in _names_and_attrs(publisher)
        for node in ast.walk(publisher):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if _is_message_observed_at(target):
                    assert "get_clock" not in _names_and_attrs(node.value)


class TestNullAndDsrDriver:
    def test_null_driver_never_reports_success(self) -> None:
        driver = NullDriver()
        assert driver.is_ready() is False
        assert driver.home(0.2).success is False
        assert driver.emergency_stop().success is False
        observed = driver.observe()
        assert observed is not None
        assert observed.connected is False
        assert driver.read_tcp_zyz_deg() is None

    def test_dsr_driver_read_tcp_zyz_is_vendor_posx_euler(self) -> None:
        class Api:
            def get_current_posx(self) -> tuple[list[float], int]:
                return [350.0, -100.0, 420.0, -90.0, 180.0, 0.0], 0

        assert DsrDriver(Api()).read_tcp_zyz_deg() == (-90.0, 180.0, 0.0)

    def test_a_refused_mode_request_is_ready_when_the_arm_is_already_autonomous(self) -> None:
        # 09-10 19:05:55·19:17:34 실기: 컨트롤러가 `set_robot_mode(1)` 을 알람 7170
        # (`OPERATION_PARAM_INVALID_SYSTEM_STATE`) 로 거절하는데 `get_robot_mode` 는
        # 1(자동)을 답했다. 요청이 거절된 것과 모드가 안 걸린 것은 다른 사실이다.
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1

            def __init__(self) -> None:
                self.reads = 0

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return -1

            def get_robot_mode(self) -> int:
                self.reads += 1
                return 1

        api = Api()
        driver = DsrDriver(api)
        result = driver.prepare()
        assert result.success is True
        assert driver.is_ready() is True
        assert api.reads == 1
        assert "already in autonomous mode" in result.detail

    def test_a_refused_mode_request_stays_failed_when_the_arm_is_in_another_mode(self) -> None:
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return -1

            def get_robot_mode(self) -> int:
                return 0

        driver = DsrDriver(Api())
        result = driver.prepare()
        assert result.success is False
        assert driver.is_ready() is False
        # The reader must be sent to the robot's mode, not to the network.
        assert "robot_mode is 0" in result.detail
        assert "not autonomous (1)" in result.detail

    def test_an_unreadable_mode_after_a_refusal_is_not_ready(self) -> None:
        class Raises:
            ROBOT_MODE_AUTONOMOUS = 1

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return -1

            def get_robot_mode(self) -> int:
                # `DSR_ROBOT2.get_robot_mode` leaves `ret` unbound when the call
                # throws (dsr_common2/imp/DSR_ROBOT2.py:647-666 @816ecb5).
                raise UnboundLocalError("ret")

        class Negative:
            ROBOT_MODE_AUTONOMOUS = 1

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return -1

            def get_robot_mode(self) -> int:
                return -1

        class Missing:
            ROBOT_MODE_AUTONOMOUS = 1

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return -1

        for api in (Raises(), Negative(), Missing()):
            driver = DsrDriver(api)
            result = driver.prepare()
            assert result.success is False, type(api).__name__
            assert driver.is_ready() is False, type(api).__name__
            assert "unreadable" in result.detail, type(api).__name__

    def test_the_mode_is_not_read_back_when_the_request_succeeds(self) -> None:
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1

            def __init__(self) -> None:
                self.reads = 0

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return 0

            def get_robot_mode(self) -> int:
                self.reads += 1
                return 0

        api = Api()
        driver = DsrDriver(api)
        assert driver.prepare().success is True
        assert api.reads == 0

    def test_dsr_driver_uses_task_jog_axis_and_halts_with_speed_zero(self) -> None:
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1
            DR_HOME_TARGET_USER = 1

            def __init__(self) -> None:
                self.calls: list[tuple[str, tuple[object, ...]]] = []
                self.pos = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

            def set_robot_mode(self, mode: int) -> int:
                self.calls.append(("set_robot_mode", (mode,)))
                return 0

            def move_home(self, target: int) -> int:
                self.calls.append(("move_home", (target,)))
                return 0

            def jog(self, axis: int, ref: int, speed: float) -> int:
                self.calls.append(("jog", (axis, ref, speed)))
                if speed != 0:
                    self.pos[0] = 5.0
                return 0

            def check_motion(self) -> int:
                return 0

            def get_current_posj(self) -> list[float]:
                return [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

            def get_current_posx(self) -> tuple[list[float], int]:
                return list(self.pos), 0

        api = Api()
        driver = DsrDriver(api)
        assert driver.prepare().success is True
        result = driver.jog("x", 1.0, 0.2)
        assert result.success is True
        jog_calls = [item for item in api.calls if item[0] == "jog"]
        assert jog_calls[0][1][0] == 6
        assert jog_calls[0][1][2] > 0
        assert jog_calls[-1][1][2] == 0.0

    def test_dsr_estop_does_not_wait_for_the_motion_lock(self) -> None:
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1

            def __init__(self) -> None:
                self.home_gate = threading.Event()
                self.entered = threading.Event()
                self.estop_calls = 0

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return 0

            def move_home(self, target: int) -> int:
                del target
                self.entered.set()
                self.home_gate.wait(timeout=2.0)
                return 0

        api = Api()

        def sender(stop_mode: int) -> DriverResult:
            del stop_mode
            api.estop_calls += 1
            return DriverResult(True, CODE_OK, "sent")

        driver = DsrDriver(api, move_stop=sender)
        driver.prepare()

        def run_home() -> None:
            driver.home(0.2)

        worker = threading.Thread(target=run_home)
        worker.start()
        assert api.entered.wait(timeout=1.0)
        started = time.monotonic()
        result = driver.emergency_stop()
        elapsed = time.monotonic() - started
        api.home_gate.set()
        worker.join(timeout=1.0)
        assert result.success is True
        assert elapsed < 0.3
        assert api.estop_calls >= 1

    class _StopApi:
        """API constants deliberately disagree with the wire numbering."""

        ROBOT_MODE_AUTONOMOUS = 1
        DR_SSTOP = 7
        DR_QSTOP_STO = 9

        def __init__(self) -> None:
            self.modes: list[int] = []
            self.jogs: list[tuple[int, int, float]] = []

        def set_robot_mode(self, mode: int) -> int:
            del mode
            return 0

        def move_stop(self, mode: int) -> int:
            self.modes.append(mode)
            return 0

        def jog(self, axis: int, ref: int, speed: float) -> int:
            self.jogs.append((axis, ref, speed))
            return 0

    def test_dsr_stop_and_estop_send_move_stop_and_do_not_jog(self) -> None:
        """P1대비-원인 최소 방향 ①③④: the request is the injected async MoveStop sender,
        the **defaults** are stop = 2 (DR_SSTOP) and estop = 1 (DR_QSTOP, the P1 value),
        and once the request has left nothing else spins the DSR node (no jog(0), no
        legacy `move_stop`).

        `[2, 1]` is a default check, not a ban on 0: the values are node parameters
        (`stop_mode_stop` / `stop_mode_estop`, 0..3) so 결정 2 / 질의 6-4 can move them
        without a code change (T49, 09-07 12:2x).
        """

        sent: list[int] = []

        def sender(stop_mode: int) -> DriverResult:
            sent.append(stop_mode)
            return DriverResult(True, CODE_OK, f"MoveStop(stop_mode={stop_mode}) sent")

        api = self._StopApi()
        driver = DsrDriver(api, move_stop=sender)
        driver.prepare()
        stopped = driver.stop()
        halted = driver.emergency_stop()
        assert stopped.success is True
        assert halted.success is True
        assert sent == [2, 1]
        assert api.modes == []
        assert api.jogs == []
        assert "MoveStop(stop_mode=1) sent" in halted.detail

    def test_dsr_estop_uses_the_bound_estop_primitive_and_stop_keeps_move_stop(self) -> None:
        """09-07 한현준 결정: emergency stop = `servo_off {stop_type: 3}`; Stop stays MoveStop(2)."""

        sent: list[tuple[str, int | None]] = []

        def move_stop(stop_mode: int) -> DriverResult:
            sent.append(("move_stop", stop_mode))
            return DriverResult(True, CODE_OK, "MoveStop sent")

        def servo_off() -> DriverResult:
            sent.append(("servo_off", None))
            return DriverResult(True, CODE_OK, "ServoOff(stop_type=3) sent")

        driver = DsrDriver(self._StopApi(), move_stop=move_stop, estop=servo_off)
        driver.prepare()
        assert driver.stop().success is True
        halted = driver.emergency_stop()
        assert halted.success is True
        assert sent == [("move_stop", 2), ("servo_off", None)]
        assert "ServoOff(stop_type=3) sent" in halted.detail

        def failing_servo_off() -> DriverResult:
            return DriverResult(False, CODE_NOT_CONNECTED, "…/system/servo_off has no server")

        driver = DsrDriver(self._StopApi(), move_stop=move_stop, estop=failing_servo_off)
        driver.prepare()
        result = driver.emergency_stop()
        assert result.success is False
        assert result.code == CODE_NOT_CONNECTED
        assert "has no server" in result.detail
        assert sent[-1] == ("servo_off", None), "no MoveStop substitute when the primitive fails"

    def test_dsr_stop_modes_come_from_the_node_not_the_api_constants(self) -> None:
        sent: list[int] = []

        def sender(stop_mode: int) -> DriverResult:
            sent.append(stop_mode)
            return DriverResult(True, CODE_OK, "sent")

        driver = DsrDriver(self._StopApi(), move_stop=sender, stop_mode_stop=3, stop_mode_estop=3)
        driver.prepare()
        driver.stop()
        driver.emergency_stop()
        assert sent == [3, 3]

    def test_dsr_halt_reports_failure_when_the_request_cannot_leave(self) -> None:
        """No fallback (리뷰 09-07 12:1x): `jog(0)` only ends a jog and spins the DSR
        node from the stop lane, and 큐 28 says real `jog` is refused intermittently —
        so a stop that could not be requested is reported as a failure, with the
        reason, instead of a `success` that stands for nothing."""

        def no_server(stop_mode: int) -> DriverResult:
            del stop_mode
            return DriverResult(
                False, CODE_NOT_CONNECTED, "/dsr01/dsr_controller2/motion/move_stop has no server"
            )

        api = self._StopApi()
        driver = DsrDriver(api, move_stop=no_server)
        driver.prepare()
        result = driver.emergency_stop()
        assert result.success is False
        assert result.code == CODE_NOT_CONNECTED
        assert "has no server" in result.detail
        assert api.modes == [], "no legacy api-level move_stop"
        assert api.jogs == [], "no jog(0) fallback"

        def raising(stop_mode: int) -> DriverResult:
            raise RuntimeError(f"boom {stop_mode}")

        api = self._StopApi()
        driver = DsrDriver(api, move_stop=raising)
        driver.prepare()
        result = driver.stop()
        assert result.success is False
        assert "sender raised" in result.detail
        assert api.jogs == []

    def test_dsr_halt_without_any_path_reports_failure(self) -> None:
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return 0

        driver = DsrDriver(Api())
        driver.prepare()
        result = driver.emergency_stop()
        assert result.success is False
        assert result.code == "dsr_failed"
        assert "no MoveStop sender bound" in result.detail

    def test_dsr_estop_sender_fires_while_home_is_blocked(self) -> None:
        class Api:
            ROBOT_MODE_AUTONOMOUS = 1

            def __init__(self) -> None:
                self.home_gate = threading.Event()
                self.entered = threading.Event()

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return 0

            def move_home(self, target: int) -> int:
                del target
                self.entered.set()
                self.home_gate.wait(timeout=2.0)
                return 0

        sent: list[int] = []

        def sender(stop_mode: int) -> DriverResult:
            sent.append(stop_mode)
            return DriverResult(True, CODE_OK, "sent")

        api = Api()
        driver = DsrDriver(api, move_stop=sender)
        driver.prepare()
        worker = threading.Thread(target=lambda: driver.home(0.2))
        worker.start()
        try:
            assert api.entered.wait(timeout=1.0)
            started = time.monotonic()
            result = driver.emergency_stop()
            elapsed = time.monotonic() - started
        finally:
            api.home_gate.set()
            worker.join(timeout=1.0)
        assert result.success is True
        assert elapsed < 0.3
        assert sent == [1], "the brake request left while move_home was still blocking"


class TestHomeDoesNotWaitForArrival:
    """M9-b: `home` answered `ok: true` in 0.013s and nothing moved for 5 seconds.

    Two causes were open and the master PC could not separate them — the virtual
    robot boots with every joint at 0.0, so it may already have been at the
    target, and nothing in the allowlist can move it away first. A fake can:
    these robots are demonstrably not at the target and never move.

    These tests record what the code does today. They do not say it is right.
    """

    class StuckApi:
        """The call succeeds; the arm stays where it is."""

        ROBOT_MODE_AUTONOMOUS = 1
        DR_HOME_TARGET_USER = 1

        def __init__(self) -> None:
            self.calls: list[str] = []
            self.joints = [40.0, -25.0, 70.0, 0.0, 55.0, 0.0]
            self.pose = [310.0, 12.0, 480.0, 0.0, 180.0, 0.0]

        def set_robot_mode(self, mode: int) -> int:
            del mode
            return 0

        def move_home(self, target: int) -> int:
            del target
            self.calls.append("move_home")
            return 0

        def jog(self, axis: int, ref: int, speed: float) -> int:
            del axis, ref, speed
            self.calls.append("jog")
            return 0

        def check_motion(self) -> int:
            return 0

        def get_current_posj(self) -> list[float]:
            return list(self.joints)

        def get_current_posx(self) -> tuple[list[float], int]:
            return list(self.pose), 0

    def test_home_reports_completed_for_a_robot_that_never_moved(self) -> None:
        api = self.StuckApi()
        before = list(api.joints)
        driver = DsrDriver(api)
        assert driver.prepare().success is True

        result = driver.home(0.2)

        assert api.calls == ["move_home"], "it called move_home and then nothing"
        assert api.joints == before, "the fake did not move"
        assert result.success is True
        assert result.code == CODE_OK
        assert result.detail == "move_home completed"

    def test_a_jog_without_a_readable_pose_never_leaves(self) -> None:
        """`start is None` refuses before `jog_fn`, not after (queue 22, T34).

        Everything that stops a jog at the requested distance compares against
        the starting pose. Without it the loop cannot break, so it runs the full
        timeout — `_jog_timeout_seconds` gives the requested travel time times
        four — and then reports "jog completed". A 50 mm request keeps jogging
        for roughly 200 mm and calls that a success.

        The assertion is that the arm was never sent, not that the caller got an
        error: an error after the motion left is a different, worse outcome.
        """

        class BlindApi(self.StuckApi):
            """Vendor `get_current_posx` has three failure returns; this is one.

            `DSR_ROBOT2.get_current_posx` can fall out of an exception handler
            with no `return` at all, hand back `(None, None)`, or return `0`.
            `_as_six` folds all three to `None`, so one case covers the gate.
            """

            def get_current_posx(self):
                return None

        api = BlindApi()
        driver = DsrDriver(api)
        assert driver.prepare().success is True

        result = driver.jog("x", 50.0, 0.05)

        assert api.calls == [], "a jog went out with no pose to measure it against"
        assert result.success is False
        assert result.code == CODE_DSR_FAILED
        assert "posx" in result.detail

    def test_a_blind_jog_and_a_seeing_one_do_not_return_the_same_thing(self) -> None:
        """The caller must be able to tell the two apart. Before the guard it could not.

        Run once with `get_current_posx` working and once with it failing,
        changing nothing else. Before the guard both came back
        `(True, ok, "jog completed")` — identical to the character — while the
        second had jogged for the whole timeout. `success`, `code` and `detail`
        are all the caller has.

        This holds for any implementation of the refusal, which the call-count
        assertion above does not: move the check after `jog_fn` and `calls == []`
        breaks, but "the two must differ" still has to be true.
        """

        class SteppingApi(self.StuckApi):
            """Each pose read advances 4 mm, so a 10 mm jog arrives on the third."""

            def __init__(self, *, blind: bool) -> None:
                super().__init__()
                self.blind = blind
                self.pose = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

            def get_current_posx(self):
                if self.blind:
                    return None
                self.pose[0] += 4.0
                return list(self.pose), 0

        seeing = DsrDriver(SteppingApi(blind=False))
        blind = DsrDriver(SteppingApi(blind=True))
        assert seeing.prepare().success is True
        assert blind.prepare().success is True

        with_pose = seeing.jog("x", 10.0, 0.5)
        without_pose = blind.jog("x", 10.0, 0.5)

        assert (with_pose.success, with_pose.code, with_pose.detail) != (
            without_pose.success,
            without_pose.code,
            without_pose.detail,
        ), "a jog that could not measure itself answered exactly like one that did"
        assert with_pose.success is True
        assert without_pose.success is False

    def test_a_pose_that_fails_mid_move_still_sends_speed_zero(self) -> None:
        """The arm is already jogging. Whatever breaks next, speed=0 must go out.

        A `get_current_posx` that raises after the motion left used to escape
        through the loop: `_jog_halt` was never reached, the caller got the
        exception, and the arm kept jogging. The stop is now in a `finally`.
        """

        class RaisingApi(self.StuckApi):
            def __init__(self) -> None:
                super().__init__()
                self.reads = 0
                self.speeds: list[float] = []

            def jog(self, axis: int, ref: int, speed: float) -> int:
                self.speeds.append(speed)
                return 0

            def get_current_posx(self):
                self.reads += 1
                if self.reads == 1:
                    return list(self.pose), 0
                raise RuntimeError("posx blew up")

        api = RaisingApi()
        driver = DsrDriver(api)
        assert driver.prepare().success is True

        result = driver.jog("x", 10.0, 0.5)

        assert 0.0 in api.speeds, "the halt never went out; the arm is still jogging"
        assert result.success is False
        assert "unreadable" in result.detail

    def test_a_stop_that_failed_is_never_reported_as_success(self) -> None:
        """Both went wrong: the pose stopped being readable and the halt failed.

        The halt is what the caller has to know about — the arm may still be
        moving — so it leads, and the watching failure rides along instead of
        being dropped.
        """

        class BadHaltApi(self.StuckApi):
            def __init__(self) -> None:
                super().__init__()
                self.reads = 0

            def jog(self, axis: int, ref: int, speed: float) -> int:
                return -1 if speed == 0 else 0

            def get_current_posx(self):
                self.reads += 1
                if self.reads == 1:
                    return list(self.pose), 0
                raise RuntimeError("posx blew up")

        result = DsrDriver(BadHaltApi()).jog("x", 10.0, 0.5)

        assert result.success is False
        assert "halt" in result.detail
        assert "unreadable" in result.detail, "the second failure was dropped"

    @pytest.mark.parametrize("bad", [math.inf, math.nan])
    def test_a_non_finite_pose_is_not_arrival(self, bad: float) -> None:
        """`abs(inf - start) >= distance` is true, so Inf used to read as arrival.

        A jog that lost its pose reported "jog completed" having travelled
        nothing anyone measured.
        """

        class NonFiniteApi(self.StuckApi):
            def __init__(self) -> None:
                super().__init__()
                self.reads = 0

            def get_current_posx(self):
                self.reads += 1
                if self.reads == 1:
                    return list(self.pose), 0
                return [bad] * 6, 0

        result = DsrDriver(NonFiniteApi()).jog("x", 10.0, 0.5)

        assert result.success is False
        assert result.detail == "jog did not reach the requested distance"

    def test_a_non_finite_start_is_refused_before_the_arm_moves(self) -> None:
        """NaN at the start is absence too — the same gate, one step earlier."""

        class NanStartApi(self.StuckApi):
            def __init__(self) -> None:
                super().__init__()
                self.speeds: list[float] = []

            def jog(self, axis: int, ref: int, speed: float) -> int:
                self.speeds.append(speed)
                return 0

            def get_current_posx(self):
                return [math.nan] * 6, 0

        api = NanStartApi()
        result = DsrDriver(api).jog("x", 10.0, 0.5)

        assert api.speeds == [], "a jog went out with a pose nobody can subtract"
        assert result.success is False

    def test_the_same_stuck_robot_makes_jog_report_failure(self) -> None:
        """The difference is in the code, not in the fake.

        Same api, same immobility. `jog` polls for arrival and says so; `home`
        does not poll, so "이미 목표 자세였다" cannot be what produced M9-b's
        `ok: true` — this robot is not at the target and `home` still succeeds.
        """

        api = self.StuckApi()
        driver = DsrDriver(api)
        assert driver.prepare().success is True

        result = driver.jog("x", 1.0, 1.0)

        assert result.success is False
        assert result.detail == "jog did not reach the requested distance"

    def test_a_stop_during_home_does_not_change_what_home_reports(self) -> None:
        """`home()` never reads `self._cancel`; `jog()`'s loop does.

        So what an interrupted `home` reports is decided entirely by what
        `move_home` returns — and that DSR behaviour is now confirmed: **the
        return comes before the motion finishes** (#391, same direction in every
        run). So `home` can report completion while the arm is still moving, and
        this test pins that: the fake returns success and `home` calls it done.

        How far ahead the return is has **not** settled — that measurement is
        being redone, so no number from it belongs in this docstring as a bound.
        The direction is what this test rests on, and the direction does not
        move with the number.
        """

        class GatedApi:
            ROBOT_MODE_AUTONOMOUS = 1
            DR_HOME_TARGET_USER = 1

            def __init__(self) -> None:
                self.entered = threading.Event()
                self.release = threading.Event()
                self.stops: list[int] = []

            def set_robot_mode(self, mode: int) -> int:
                del mode
                return 0

            def move_home(self, target: int) -> int:
                del target
                self.entered.set()
                self.release.wait(timeout=2.0)
                return 0

        api = GatedApi()

        def sender(stop_mode: int) -> DriverResult:
            api.stops.append(stop_mode)
            return DriverResult(True, CODE_OK, "sent")

        driver = DsrDriver(api, move_stop=sender)
        assert driver.prepare().success is True

        reported: list[DriverResult] = []
        worker = threading.Thread(target=lambda: reported.append(driver.home(0.2)))
        worker.start()
        try:
            assert api.entered.wait(timeout=2.0), "move_home never started"
            stopped = driver.emergency_stop()
        finally:
            api.release.set()
            worker.join(timeout=2.0)

        assert stopped.success is True
        assert api.stops, "the stop reached the equipment"
        assert reported[0].success is True
        assert reported[0].detail == "move_home completed"


class TestQosAndNames:
    def test_constants_match_the_web_adapter(self) -> None:
        assert COMMAND_TOPIC == ADAPTER_COMMAND_TOPIC == "/rokey/robot/command"
        assert COMMAND_RESULT_TOPIC == ADAPTER_RESULT_TOPIC
        assert SNAPSHOT_TOPIC == ADAPTER_SNAPSHOT_TOPIC
        assert EMERGENCY_STOP_SERVICE == ADAPTER_ESTOP
        assert COMMAND_QOS == QosSpec("RELIABLE", "KEEP_LAST", 1, "VOLATILE")
        assert COMMAND_RESULT_QOS == QosSpec("RELIABLE", "KEEP_LAST", 10, "VOLATILE")
        assert SNAPSHOT_QOS == QosSpec("BEST_EFFORT", "KEEP_LAST", 1, "VOLATILE")
        assert (
            COMMAND_QOS.reliability,
            COMMAND_QOS.history,
            COMMAND_QOS.depth,
            COMMAND_QOS.durability,
        ) == (
            ADAPTER_COMMAND_QOS.reliability,
            ADAPTER_COMMAND_QOS.history,
            ADAPTER_COMMAND_QOS.depth,
            ADAPTER_COMMAND_QOS.durability,
        )
        assert (
            COMMAND_RESULT_QOS.reliability,
            COMMAND_RESULT_QOS.history,
            COMMAND_RESULT_QOS.depth,
            COMMAND_RESULT_QOS.durability,
        ) == (
            ADAPTER_COMMAND_RESULT_QOS.reliability,
            ADAPTER_COMMAND_RESULT_QOS.history,
            ADAPTER_COMMAND_RESULT_QOS.depth,
            ADAPTER_COMMAND_RESULT_QOS.durability,
        )
        assert (
            SNAPSHOT_QOS.reliability,
            SNAPSHOT_QOS.history,
            SNAPSHOT_QOS.depth,
            SNAPSHOT_QOS.durability,
        ) == (
            ADAPTER_SNAPSHOT_QOS.reliability,
            ADAPTER_SNAPSHOT_QOS.history,
            ADAPTER_SNAPSHOT_QOS.depth,
            ADAPTER_SNAPSHOT_QOS.durability,
        )

    def test_node_passes_profiles_not_bare_depth(self) -> None:
        source = NODE_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        by_topic: dict[str, ast.expr] = {}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in {"create_subscription", "create_publisher"}:
                continue
            names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
            for constant in ("COMMAND_TOPIC", "COMMAND_RESULT_TOPIC", "SNAPSHOT_TOPIC"):
                if constant in names and node.args:
                    by_topic[constant] = node.args[-1]
        assert set(by_topic) == {
            "COMMAND_TOPIC",
            "COMMAND_RESULT_TOPIC",
            "SNAPSHOT_TOPIC",
        }
        for topic, argument in by_topic.items():
            assert not isinstance(argument, ast.Constant), (
                f"{topic} uses a bare qos depth; that is rclpy default KEEP_LAST(10)"
            )

    def test_estop_service_uses_the_absolute_name(self) -> None:
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "EMERGENCY_STOP_SERVICE" in source
        assert "~/emergency_stop" not in source

    def test_dsr_services_keep_their_names_and_always_build_a_reply(self) -> None:
        """Foxglove's three other servers are not this node. These three are.

        GetDetectionPose / GetGraspCandidates live on detection_node.
        ExecuteMotionStage lives on pick_and_place_worker. This node answers
        MoveLine, GripperCommand, and std_srvs/Trigger emergency_stop — and a
        raise on any of them still produces a response object (#380: log the
        failure with a fixed severity, do not pick the logger method).
        """

        topics = (PKG / "rokey_p2_robot" / "topics.py").read_text(encoding="utf-8")
        assert 'EMERGENCY_STOP_SERVICE = "/robot_control_node/emergency_stop"' in topics
        assert 'MOVE_LINE_SERVICE = "/robot_control_node/move_line"' in topics
        assert 'GRIPPER_COMMAND_SERVICE = "/robot_control_node/gripper_command"' in topics

        source = NODE_PATH.read_text(encoding="utf-8")
        assert "from std_srvs.srv import Trigger" in source
        estop = ast.get_source_segment(source, _node_function("_on_emergency_stop"))
        move = ast.get_source_segment(source, _node_function("_on_move_line"))
        grip = ast.get_source_segment(source, _node_function("_on_gripper_command"))
        refuse = ast.get_source_segment(source, _node_function("_gripper_refusal"))
        assert estop is not None and move is not None and grip is not None and refuse is not None
        assert "Trigger.Response()" in estop
        assert "except Exception" in estop
        assert "success = False" in estop
        assert "MOTION_IDLE" not in estop
        assert "except Exception" in move
        assert "_move_line_fail" in move
        assert "except Exception" in grip
        assert "_gripper_refusal" in grip
        assert "has_measured_width = False" in refuse
        assert "has_width_verdict = False" in refuse

    def test_estop_uses_a_separate_callback_group_and_three_executor_threads(self) -> None:
        """Lock the lane split that dispatch tests cannot see.

        `handle_estop` not taking the motion slot is already tested. That still
        passes if `_estop_group` is merged into `_motion_group`, aliased to it
        after construction, or `num_threads` drops to 1, and estop then waits
        behind a blocking home.
        """

        tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
        groups = (
            "_motion_group",
            "_estop_group",
            "_stop_group",
            "_client_group",
            "_timer_group",
            # move_line blocks its thread for the whole motion and reads the
            # joint samples that decide when it ends; sharing either lane would
            # make the watcher wait for the callback it is watching.
            "_move_line_group",
            "_joint_group",
            # gripper blocks its thread until busy clears; status samples that
            # end the wait arrive on the other. Leaving them out of this tuple
            # kept num_threads at 7 while the groups were 9, so the invariant
            # still passed and estop could queue behind an 8 s grip (#552).
            "_gripper_group",
            "_onrobot_group",
        )
        constructors: dict[str, ast.Call] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            value = node.value
            if not (
                isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == "MutuallyExclusiveCallbackGroup"
            ):
                continue
            bound = [name for name in (_self_attr_name(target) for target in node.targets) if name]
            assert len(bound) <= 1, (
                "estop and motion must not share one MutuallyExclusiveCallbackGroup() call"
            )
            if bound:
                constructors[bound[0]] = value
        assert set(constructors) == set(groups)
        assert len({id(call) for call in constructors.values()}) == len(groups)
        aliases = _callback_group_aliases(tree, groups)
        assert aliases == [], "callback groups must not be aliases of each other: " + ", ".join(
            f"{target}={source}" for target, source in aliases
        )

        subscription_groups: dict[str, str | None] = {}
        estop_group = timer_group = client_group = None
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "create_subscription"
                and "COMMAND_TOPIC" in _names_and_attrs(node.value)
            ):
                target = _self_attr_name(node.targets[0])
                if target is not None:
                    subscription_groups[target] = _self_attr_name(
                        _call_kwarg(node.value, "callback_group")
                    )
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
            group = _self_attr_name(_call_kwarg(node, "callback_group"))
            if node.func.attr == "create_service" and "EMERGENCY_STOP_SERVICE" in names:
                estop_group = group
            elif node.func.attr == "create_timer" and "SNAPSHOT_PERIOD_SEC" in names:
                timer_group = group
            elif node.func.attr == "create_timer":
                # one-shot get_robot_state probe timers ride the client lane
                assert group == "_client_group", "probe timers belong to _client_group"
            elif node.func.attr == "create_client":
                client_group = group
        # motion lane, stop lane, estop Trigger and MoveStop responses each have their
        # own MutuallyExclusive group (리뷰 09-07 12:1x): an estop never queues behind a
        # stop callback or a response handler, and `stop` never queues behind home/jog.
        assert subscription_groups == {
            "_command_sub": "_motion_group",
            "_stop_sub": "_stop_group",
        }
        assert estop_group == "_estop_group"
        assert client_group == "_client_group"
        assert timer_group == "_timer_group"

        executors = [
            node
            for node in ast.walk(_node_function("main"))
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "MultiThreadedExecutor"
            )
        ]
        assert len(executors) == 1
        threads = _call_kwarg(executors[0], "num_threads")
        assert isinstance(threads, ast.Constant) and threads.value == len(groups)

    def test_logger_severity_is_never_selected_conditionally(self) -> None:
        """rclpy caches severity per call site; `x = log.info if c else log.error; x(msg)` raises
        ValueError on the second, different-severity call and kills the node (09-07 16:11:52,
        during F-2c: the MoveStop failure response took the error branch after info)."""

        tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
        levels = {"info", "warn", "warning", "error", "fatal", "debug"}

        def picks_a_logger(node: ast.AST) -> bool:
            names = _names_and_attrs(node)
            return "get_logger" in names and bool(names & levels)

        offenders = []
        for node in ast.walk(tree):
            # 1) 즉시 호출 형태: (log.warn if c else log.error)(detail)
            if isinstance(node, ast.IfExp) and picks_a_logger(node):
                offenders.append(("conditional expression", node.lineno))
            # 2) 변수에 담는 형태: log = log.info if c else log.error  /  log = log.info
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                value = node.value
                bound = (
                    isinstance(value, ast.Attribute)
                    and value.attr in levels
                    and "get_logger" in _names_and_attrs(value)
                ) or (isinstance(value, ast.IfExp) and picks_a_logger(value))
                if bound:
                    offenders.append(("bound to a name", node.lineno))
        assert offenders == [], (
            "a logger method must not be selected or stored; branch the call itself: "
            + ", ".join(f"{why} at line {line}" for why, line in offenders)
        )

    def test_stop_lane_sends_move_stop_with_call_async_on_the_controller_service(self) -> None:
        """P1대비-원인 최소 방향 ①②④: the brake request is `dsr_msgs2/srv/MoveStop` on
        `/<robot_id>/dsr_controller2/motion/move_stop`, sent with `call_async`; nothing
        in the node spins the DSR support node; topic `stop` is skipped by the motion
        lane and executed by the stop lane through the same `handle_command`."""

        source = NODE_PATH.read_text(encoding="utf-8")
        assert "spin_until_future_complete" not in source
        assert 'MOVE_STOP_CONTROLLER = "dsr_controller2"' in source
        assert 'f"/{robot_id}/{MOVE_STOP_CONTROLLER}/motion/move_stop"' in source
        assert "from dsr_msgs2.srv import MoveStop" in source

        sender = _node_function("_send_move_stop")
        assert any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "call_async"
            for node in ast.walk(sender)
        )
        assert "service_is_ready" in _names_and_attrs(sender)

        tree = ast.parse(source)
        clients = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "create_client"
        ]
        # MoveStop (stop), ServoOff (emergency stop primitive, 09-07), GetRobotState
        # (the only true verdict after ServoOff: servo_off_cb answers success=true
        # always) and the vendor gripper's SetCommand — the node is the only
        # thing that talks to the device, so the web plane asks the node rather
        # than reaching past it, and the grip judgment stays in one place.
        assert len(clients) == 4
        assert all(
            _self_attr_name(_call_kwarg(client, "callback_group")) == "_client_group"
            for client in clients
        )
        assert 'f"/{robot_id}/{MOVE_STOP_CONTROLLER}/system/servo_off"' in source
        assert "from dsr_msgs2.srv import ServoOff" in source
        assert "SERVO_OFF_STOP_TYPE_EMERGENCY = 3" in source
        servo_off = _node_function("_send_servo_off")
        assert any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "call_async"
            for node in ast.walk(servo_off)
        )
        assert "service_is_ready" in _names_and_attrs(servo_off)
        assert 'f"/{robot_id}/{MOVE_STOP_CONTROLLER}/system/get_robot_state"' in source
        probe = _node_function("_probe_robot_state")
        assert any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "call_async"
            for node in ast.walk(probe)
        )
        on_response = _node_function("_on_move_stop_response")
        assert "_probe_robot_state" in _names_and_attrs(on_response), (
            "a ServoOff response must be followed by a get_robot_state probe"
        )
        assert "ESTOP_SETTLED_STATES = frozenset({3, 5, 6, 9, 10})" in source
        # pre-state before the send, whole-window reading, one verdict record (리뷰 A·C·E)
        assert "_probe_robot_state" in _names_and_attrs(servo_off), "pre probe before ServoOff"
        on_probe = _node_function("_on_state_probe")
        assert "_publish_estop_verdict" in _names_and_attrs(on_probe)
        assert "CODE_UNVERIFIED" in _names_and_attrs(on_probe)
        verdict = _node_function("_publish_estop_verdict")
        assert "estop_verdict" in _names_and_attrs(verdict)
        assert "3078-3087" in source, "the driver auto servo-on hazard is cited where it matters"
        # the grant that re-arms the servo can come minutes later → hold watch after settled
        assert "_start_hold_watch" in _names_and_attrs(verdict)
        hold = _node_function("_on_hold_watch")
        assert ":released" in source and "_publish_move_stop_result" in _names_and_attrs(hold)
        # default primitive stays move_stop (큐 41 ⓑ) until 임재범 decides otherwise
        assert 'self.declare_parameter("estop_primitive", ESTOP_PRIMITIVE_MOVE_STOP)' in source

        on_command = _node_function("_on_command")
        assert "KIND_STOP" in _names_and_attrs(on_command)
        on_stop = _node_function("_on_stop_command")
        assert "KIND_STOP" in _names_and_attrs(on_stop)
        assert _calls_name(on_stop, "handle_command")

        bind = _node_function("_bind_dsr")
        assert "_send_move_stop" in _names_and_attrs(bind), "the driver gets the async sender"
        assert "_send_servo_off" in _names_and_attrs(bind), "the driver gets the estop primitive"

        # evidence lane: every request ends as one RobotCommandResult on the move_stop
        # result topic — the controller's move_stop_cb logs nothing (큐 32).
        assert MOVE_STOP_RESULT_TOPIC == "/rokey/robot/move_stop_result"
        publishers = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "create_publisher"
            and "MOVE_STOP_RESULT_TOPIC" in _names_and_attrs(node)
        ]
        assert len(publishers) == 1
        assert "COMMAND_RESULT_QOS" in _names_and_attrs(publishers[0])
        for name in ("_on_move_stop_response", "_move_stop_failed"):
            assert "_publish_move_stop_result" in _names_and_attrs(_node_function(name)), name
        assert "_last_move_stop" not in source, "no dead state; the record is the topic"

        # no stop path → no node: DSR bound without MoveStop must refuse to start
        assert any(isinstance(node, ast.Raise) for node in ast.walk(bind)), (
            "_bind_dsr must raise when DSR_ROBOT2 is bound but MoveStop is not"
        )
        assert "no stop path" in source

    def test_estop_verdict_requires_staying_settled_not_just_reaching_it(self) -> None:
        """dsr_controller2.cpp:3078-3086 can re-arm the servo after our servo_off; a 3 → 1
        bounce must not read as success, and an empty window is `unobserved`, not failure."""

        module = _load_node_module_symbols()
        estop_verdict = module["estop_verdict"]
        assert estop_verdict([2, 2, 3, 3, 3]) == "settled"
        assert estop_verdict([3, 3, 3, 3]) == "settled"
        assert estop_verdict([2, 3, 1, 1]) == "bounced"
        assert estop_verdict([3, 1]) == "bounced"
        assert estop_verdict([2, 2, 2, 2]) == "unobserved"
        assert estop_verdict([]) == "unobserved"
        assert estop_verdict([-1, -1]) == "unobserved"

    def test_command_topic_qos_does_not_replay_past_commands(self) -> None:
        """ADR 0003: VOLATILE KEEP_LAST(1) so a restart does not re-run the last command.

        Correlation tests lock that a result is not attached to someone else's
        id. They do not lock the subscription durability that would replay an
        old command after the node comes back.
        """

        assert COMMAND_QOS.durability == "VOLATILE"
        assert COMMAND_QOS.history == "KEEP_LAST"
        assert COMMAND_QOS.depth == 1
        assert (
            ADAPTER_COMMAND_QOS.durability,
            ADAPTER_COMMAND_QOS.history,
            ADAPTER_COMMAND_QOS.depth,
        ) == ("VOLATILE", "KEEP_LAST", 1)

        tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
        found = False
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "create_subscription":
                continue
            names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
            if "COMMAND_TOPIC" not in names:
                continue
            found = True
            assert "COMMAND_QOS" in names
        assert found


class TestSixAxisIsFinite:
    """The docstring said "six finite numbers" long before anything enforced it.

    `inf` and `nan` ride a `float64` fine, so nothing upstream stops them: they
    reach the gate as ordinary values. A huge int is the `robot_state` bug in
    the array: `float()` raises `OverflowError`, which the old `except` did not
    name, and one bad axis would have taken the whole snapshot with it.
    """

    def test_a_non_finite_axis_is_absence_not_a_pose(self) -> None:
        from rokey_p2_robot.snapshot import six_axis_or_none

        assert six_axis_or_none([1.0] * 6) == (1.0,) * 6
        for bad in ([float("inf")] * 6, [float("-inf")] * 6, [float("nan")] * 6):
            assert six_axis_or_none(bad) is None, bad
        assert six_axis_or_none([1.0, 2.0, 3.0, 4.0, 5.0, float("inf")]) is None

    def test_an_unconvertible_axis_does_not_raise(self) -> None:
        from rokey_p2_robot.snapshot import six_axis_or_none

        assert six_axis_or_none([10**400] * 6) is None, "float() raises OverflowError"
        assert six_axis_or_none(["x"] * 6) is None
        assert six_axis_or_none(object()) is None
