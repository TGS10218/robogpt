"""ROS robot write path — the contract, not the convenience.

ADR 0002 verification table and ADR 0003 decisions 1-3. rclpy is not installed
in CI, so the node, publisher, subscription and service client are fakes. The
one thing a fake must not simplify away is **where the future completes**: a
`CompletedFuture` that calls back on the calling thread proves nothing about the
`call_soon_threadsafe` bridge (ADR 0002's own test-harness note). The estop fake
here completes on a real separate thread.

What these tests are trying to catch, in order of how badly it would hurt:

1. `emergency_stop` published on `/rokey/robot/command` — a message that cannot
   preempt a running DSR callback, reported as if it could.
2. A published command read as a completed one, or another command's result
   read as this one's.
3. Six zeros standing in for telemetry the robot never sent.
4. The request path blocking the event loop, so estop queues behind a motion.
"""

from __future__ import annotations

import ast
import asyncio
import functools
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from rokey_p2.adapters.ros.robot import (
    COMMAND_QOS,
    COMMAND_RESULT_QOS,
    EMERGENCY_STOP_SERVICE,
    ESTOP_BUDGET_SECONDS,
    ROBOT_COMMAND_RESULT_TOPIC,
    ROBOT_COMMAND_TOPIC,
    ROBOT_SNAPSHOT_TOPIC,
    SNAPSHOT_QOS,
    TOPIC_COMMAND_KINDS,
    QosSpec,
    RobotRosRuntime,
    RosRobotControl,
    RosRobotLink,
    RosRobotSafety,
    accepts_snapshot,
    command_result_payload,
    command_topic_refusal,
    robot_state_or_none,
    six_axis_or_none,
    snapshot_from_message,
    stamp_to_datetime,
)
from rokey_p2.domain.robot import (
    JogAxis,
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)

MODULE_PATH = (
    Path(__file__).resolve().parents[1] / "src" / "rokey_p2" / "adapters" / "ros" / "robot.py"
)


def asyncio_test(func):
    """Run an async test body on a fresh loop.

    This repo has no pytest-asyncio — `tests/test_robot_control.py` calls
    `asyncio.run` directly — and one adapter is not a reason to add a test
    dependency. The wrapper keeps that convention while letting these tests
    create tasks and interleave, which a bare `asyncio.run(coro)` cannot.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


# --- fakes ------------------------------------------------------------------


class FakeStamp:
    def __init__(self, sec: int = 0, nanosec: int = 0) -> None:
        self.sec = sec
        self.nanosec = nanosec


class FakeSnapshotMessage:
    def __init__(
        self,
        *,
        link: str = "connected",
        motion: str = "idle",
        has_robot_state: bool = False,
        robot_state: object = 0,
        has_tcp: bool = False,
        tcp_mm_deg: tuple[float, ...] = (0.0,) * 6,
        has_joints: bool = False,
        joints_deg: tuple[float, ...] = (0.0,) * 6,
        observed_at: FakeStamp | None = None,
        revision: int = 1,
        detail: str = "",
    ) -> None:
        self.link = link
        self.motion = motion
        self.has_robot_state = has_robot_state
        self.robot_state = robot_state
        self.has_tcp = has_tcp
        self.tcp_mm_deg = tcp_mm_deg
        self.has_joints = has_joints
        self.joints_deg = joints_deg
        self.observed_at = observed_at or FakeStamp()
        self.revision = revision
        self.detail = detail


class FakeResultMessage:
    def __init__(
        self, *, command_id: str, success: bool = True, code: str = "", detail: str = ""
    ) -> None:
        self.command_id = command_id
        self.success = success
        self.code = code
        self.detail = detail


class FakeCommandMessage:
    def __init__(self) -> None:
        self.command_id = ""
        self.kind = ""
        self.axis = ""
        self.distance = 0.0
        self.speed_ratio = 0.0


class FakeTriggerResponse:
    def __init__(self, *, success: bool, message: str) -> None:
        self.success = success
        self.message = message


class FakeTrigger:
    class Request:  # noqa: D106 - shape only
        pass

    Response = FakeTriggerResponse


class FakeFuture:
    """Completes on a real separate thread, like rclpy's executor does."""

    def __init__(self) -> None:
        self._callbacks: list[Any] = []
        self._outcome: tuple[str, Any] | None = None
        self._lock = threading.Lock()

    def add_done_callback(self, callback: Any) -> None:
        with self._lock:
            outcome = self._outcome
            if outcome is None:
                self._callbacks.append(callback)
                return
        callback(self)

    def complete_on_another_thread(self, value: Any, *, delay: float = 0.0) -> threading.Thread:
        def run() -> None:
            if delay:
                time.sleep(delay)
            with self._lock:
                self._outcome = ("ok", value)
                callbacks = list(self._callbacks)
                self._callbacks.clear()
            for callback in callbacks:
                callback(self)

        thread = threading.Thread(target=run, name="fake-ros-executor")
        thread.start()
        return thread

    def fail_on_another_thread(self, error: BaseException) -> threading.Thread:
        def run() -> None:
            with self._lock:
                self._outcome = ("error", error)
                callbacks = list(self._callbacks)
                self._callbacks.clear()
            for callback in callbacks:
                callback(self)

        thread = threading.Thread(target=run, name="fake-ros-executor")
        thread.start()
        return thread

    def result(self) -> Any:
        assert self._outcome is not None, "result() read before completion"
        kind, payload = self._outcome
        if kind == "error":
            raise payload
        return payload


class FakePublisher:
    def __init__(self) -> None:
        self.published: list[Any] = []

    def publish(self, message: Any) -> None:
        self.published.append(message)


class FakeClient:
    def __init__(self, *, ready: bool = True) -> None:
        self.ready = ready
        self.calls: list[Any] = []
        self.futures: list[FakeFuture] = []
        self.wait_for_service_calls = 0

    def service_is_ready(self) -> bool:
        return self.ready

    def wait_for_service(self, timeout_sec: float | None = None) -> bool:
        # Present so a regression that starts calling it is visible, not so it
        # may be used. ADR 0002: the request path must not wait for discovery.
        self.wait_for_service_calls += 1
        return self.ready

    def call_async(self, request: Any) -> FakeFuture:
        self.calls.append(request)
        future = FakeFuture()
        self.futures.append(future)
        return future


class FakeNode:
    def __init__(self, *, client_ready: bool = True) -> None:
        self.publishers: list[tuple[Any, str, Any]] = []
        self.subscriptions: list[tuple[Any, str, Any, Any]] = []
        self.clients: list[tuple[Any, str]] = []
        self.client = FakeClient(ready=client_ready)

    def create_publisher(self, msg_type: Any, topic: str, qos: Any) -> FakePublisher:
        self.publishers.append((msg_type, topic, qos))
        return FakePublisher()

    def create_subscription(self, msg_type: Any, topic: str, callback: Any, qos: Any) -> object:
        self.subscriptions.append((msg_type, topic, callback, qos))
        return object()

    def create_client(self, srv_type: Any, name: str) -> FakeClient:
        self.clients.append((srv_type, name))
        return self.client


def fake_runtime() -> RobotRosRuntime:
    return RobotRosRuntime(
        command_type=FakeCommandMessage,
        command_result_type=FakeResultMessage,
        snapshot_type=FakeSnapshotMessage,
        trigger_type=FakeTrigger,
        command_qos=COMMAND_QOS,
        command_result_qos=COMMAND_RESULT_QOS,
        snapshot_qos=SNAPSHOT_QOS,
    )


STALE_AFTER_S = 3.0
"""Test value. The real one is stated by the composition root and has no
default — `RosRobotLink` refuses to be built without it."""


def attached_link(
    *, client_ready: bool = True, clock: object | None = None
) -> tuple[RosRobotLink, FakeNode]:
    link = RosRobotLink(
        fake_runtime(),
        stale_after_s=STALE_AFTER_S,
        **({"clock": clock} if clock is not None else {}),
    )
    node = FakeNode(client_ready=client_ready)
    link.attach(node)
    return link, node


def publisher_of(link: RosRobotLink) -> FakePublisher:
    return link._command_pub  # noqa: SLF001 - inspecting the handle is the point


def result_callback(node: FakeNode) -> Any:
    for _, topic, callback, _ in node.subscriptions:
        if topic == ROBOT_COMMAND_RESULT_TOPIC:
            return callback
    raise AssertionError(f"no subscription on {ROBOT_COMMAND_RESULT_TOPIC}")


def snapshot_callback(node: FakeNode) -> Any:
    for _, topic, callback, _ in node.subscriptions:
        if topic == ROBOT_SNAPSHOT_TOPIC:
            return callback
    raise AssertionError(f"no subscription on {ROBOT_SNAPSHOT_TOPIC}")


# --- the contract the ADR fixes ---------------------------------------------


class TestTopicAndQosContract:
    def test_topics_match_adr_0003(self):
        assert ROBOT_COMMAND_TOPIC == "/rokey/robot/command"
        assert ROBOT_COMMAND_RESULT_TOPIC == "/rokey/robot/command_result"
        assert ROBOT_SNAPSHOT_TOPIC == "/rokey/robot/snapshot"
        assert EMERGENCY_STOP_SERVICE == "/robot_control_node/emergency_stop"

    def test_qos_profiles_match_adr_0003(self):
        assert COMMAND_QOS == QosSpec("RELIABLE", "KEEP_LAST", 1, "VOLATILE")
        assert COMMAND_RESULT_QOS == QosSpec("RELIABLE", "KEEP_LAST", 10, "VOLATILE")
        assert SNAPSHOT_QOS == QosSpec("BEST_EFFORT", "KEEP_LAST", 1, "VOLATILE")

    def test_no_profile_is_the_rclpy_default(self):
        # ADR 0003 decisions 1-3 all say the same thing: `qos=10`
        # (RELIABLE KeepLast(10)) is not to be used as a default. Only
        # command_result is legitimately that shape, and it is chosen.
        default = QosSpec("RELIABLE", "KEEP_LAST", 10, "VOLATILE")
        assert COMMAND_QOS != default
        assert SNAPSHOT_QOS != default

    def test_the_handles_are_created_with_those_profiles(self):
        link, node = attached_link()
        assert node.publishers == [(FakeCommandMessage, ROBOT_COMMAND_TOPIC, COMMAND_QOS)]
        by_topic = {topic: qos for _, topic, _, qos in node.subscriptions}
        assert by_topic[ROBOT_COMMAND_RESULT_TOPIC] == COMMAND_RESULT_QOS
        assert by_topic[ROBOT_SNAPSHOT_TOPIC] == SNAPSHOT_QOS
        assert node.clients == [(FakeTrigger, EMERGENCY_STOP_SERVICE)]
        del link

    def test_the_adapter_does_not_subscribe_to_the_command_topic(self):
        # Publisher only. ADR 0003 decision 1 names robot_control_node as the
        # sole subscriber; a second one would race it.
        _, node = attached_link()
        assert ROBOT_COMMAND_TOPIC not in {topic for _, topic, _, _ in node.subscriptions}


class TestEmergencyStopNeverRidesTheCommandTopic:
    def test_the_allowed_kinds_exclude_emergency_stop(self):
        assert TOPIC_COMMAND_KINDS == {
            RobotCommandKind.HOME,
            RobotCommandKind.JOG,
            RobotCommandKind.STOP,
        }
        assert RobotCommandKind.EMERGENCY_STOP not in TOPIC_COMMAND_KINDS
        assert RobotCommandKind.GRIPPER_OPEN not in TOPIC_COMMAND_KINDS

    def test_refusal_names_the_trigger_it_should_go_to(self):
        command = RobotCommand(command_id="e1", kind=RobotCommandKind.EMERGENCY_STOP)
        refusal = command_topic_refusal(command)
        assert refusal is not None
        assert EMERGENCY_STOP_SERVICE in refusal

    def test_refusal_sends_gripper_open_to_the_gripper_service(self):
        command = RobotCommand(command_id="g1", kind=RobotCommandKind.GRIPPER_OPEN)
        refusal = command_topic_refusal(command)
        assert refusal is not None
        assert "gripper_command" in refusal
        assert EMERGENCY_STOP_SERVICE not in refusal

    @pytest.mark.parametrize(
        "command",
        [
            RobotCommand(command_id="h1", kind=RobotCommandKind.HOME),
            RobotCommand(command_id="s1", kind=RobotCommandKind.STOP),
            RobotCommand(command_id="j1", kind=RobotCommandKind.JOG, axis=JogAxis.X, distance=1.0),
        ],
    )
    def test_topic_kinds_are_not_refused(self, command):
        assert command_topic_refusal(command) is None

    @asyncio_test
    async def test_execute_routes_estop_to_the_trigger_and_publishes_nothing(self):
        link, node = attached_link()
        task = asyncio.create_task(
            link.execute(
                RobotCommand(command_id="e1", kind=RobotCommandKind.EMERGENCY_STOP),
                result_timeout=5.0,
            )
        )
        await asyncio.sleep(0)
        assert node.client.calls, "estop did not reach the Trigger client"
        node.client.futures[0].complete_on_another_thread(
            FakeTriggerResponse(success=True, message="stopped")
        ).join()
        result = await task

        assert result.ok is True
        assert publisher_of(link).published == [], "estop was published on the command topic"


class TestDeliveryIsNotExecution:
    @asyncio_test
    async def test_a_command_completes_only_on_its_own_result(self):
        link, node = attached_link()
        command = RobotCommand(command_id="c1", kind=RobotCommandKind.HOME)
        task = asyncio.create_task(link.execute(command, result_timeout=5.0))
        await asyncio.sleep(0)

        assert len(publisher_of(link).published) == 1, "the command was not published"
        assert not task.done(), "publishing was treated as completion"

        deliver = result_callback(node)
        deliver(FakeResultMessage(command_id="another", success=True, detail="not ours"))
        await asyncio.sleep(0)
        assert not task.done(), "another command's result completed this one"

        deliver(FakeResultMessage(command_id="c1", success=True, detail="homed"))
        result = await asyncio.wait_for(task, 1.0)
        assert result.ok is True
        assert result.message == "homed"

    @asyncio_test
    async def test_a_failed_result_stays_a_failure(self):
        link, node = attached_link()
        task = asyncio.create_task(
            link.execute(
                RobotCommand(command_id="c2", kind=RobotCommandKind.HOME), result_timeout=5.0
            )
        )
        await asyncio.sleep(0)
        result_callback(node)(
            FakeResultMessage(command_id="c2", success=False, code="E_LIMIT", detail="")
        )
        result = await asyncio.wait_for(task, 1.0)
        assert result.ok is False
        assert result.message == "E_LIMIT"

    @asyncio_test
    async def test_no_result_in_time_is_a_failure_not_a_success(self):
        link, _ = attached_link()
        result = await link.execute(
            RobotCommand(command_id="c3", kind=RobotCommandKind.HOME), result_timeout=0.01
        )
        assert result.ok is False
        assert "c3" in result.message

    @asyncio_test
    async def test_a_timed_out_command_stops_waiting_for_its_result(self):
        link, node = attached_link()
        await link.execute(
            RobotCommand(command_id="c4", kind=RobotCommandKind.HOME), result_timeout=0.01
        )
        # A late result must not blow up in the subscription callback.
        result_callback(node)(FakeResultMessage(command_id="c4", success=True))

    @asyncio_test
    async def test_publishing_without_an_attached_link_fails_closed(self):
        link, _ = attached_link()
        link.detach()
        result = await link.execute(
            RobotCommand(command_id="c5", kind=RobotCommandKind.HOME), result_timeout=1.0
        )
        assert result.ok is False
        assert "not attached" in result.message

    def test_the_published_message_carries_the_command_fields(self):
        link, _ = attached_link()
        command = RobotCommand(
            command_id="j9", kind=RobotCommandKind.JOG, axis=JogAxis.RZ, distance=-2.5
        )
        message = link._to_command_message(command)  # noqa: SLF001
        assert message.command_id == "j9"
        assert message.kind == "jog"
        assert message.axis == "rz"
        assert message.distance == pytest.approx(-2.5)
        assert message.speed_ratio == pytest.approx(0.2)

    def test_a_non_jog_command_carries_no_axis(self):
        link, _ = attached_link()
        message = link._to_command_message(  # noqa: SLF001
            RobotCommand(command_id="h9", kind=RobotCommandKind.HOME)
        )
        assert message.axis == ""
        assert message.distance == 0.0


class TestMissingTelemetryStaysMissing:
    def test_a_false_flag_maps_to_none_not_to_six_zeros(self):
        snapshot = snapshot_from_message(FakeSnapshotMessage(has_tcp=False, has_joints=False))
        assert snapshot.tcp_mm_deg is None
        assert snapshot.joints_deg is None

    def test_a_true_flag_keeps_the_values(self):
        axes = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
        snapshot = snapshot_from_message(
            FakeSnapshotMessage(has_tcp=True, tcp_mm_deg=axes, has_joints=True, joints_deg=axes)
        )
        assert snapshot.tcp_mm_deg == axes
        assert snapshot.joints_deg == axes

    @pytest.mark.parametrize("values", [(1.0,) * 5, (1.0,) * 7, (), ("x",) * 6, None])
    def test_a_wrong_shaped_array_is_absence_not_a_guess(self, values):
        assert six_axis_or_none(True, values) is None

    def test_stamp_zero_is_not_an_observation_time(self):
        assert stamp_to_datetime(0, 0) is None
        assert snapshot_from_message(FakeSnapshotMessage()).observed_at is None

    def test_a_real_stamp_becomes_an_aware_datetime(self):
        value = stamp_to_datetime(1_788_344_170, 500_000_000)
        assert value == datetime.fromtimestamp(1_788_344_170.5, tz=UTC)
        assert value.tzinfo is not None

    @pytest.mark.parametrize(
        ("link_value", "expected"),
        [
            ("connected", RobotLinkStatus.CONNECTED),
            ("stale", RobotLinkStatus.STALE),
            ("nonsense", RobotLinkStatus.ERROR),
        ],
    )
    def test_an_uninterpretable_link_reads_as_error_not_connected(self, link_value, expected):
        assert snapshot_from_message(FakeSnapshotMessage(link=link_value)).link is expected

    @pytest.mark.parametrize(
        ("motion_value", "expected"),
        [
            ("moving", RobotMotionStatus.MOVING),
            ("nonsense", RobotMotionStatus.UNKNOWN),
        ],
    )
    def test_an_uninterpretable_motion_reads_as_unknown_not_idle(self, motion_value, expected):
        assert snapshot_from_message(FakeSnapshotMessage(motion=motion_value)).motion is expected


class TestRobotStateGate:
    """0 is INITIALIZING, so absence rides on has_robot_state (ADR 0003 decision 3)."""

    def test_the_flag_gates_the_state_and_zero_survives(self):
        assert robot_state_or_none(False, 3) is None, "a false flag is absence, not state 3"
        assert robot_state_or_none(True, 0) == 0, "0 is INITIALIZING, a real state"
        assert robot_state_or_none(True, 15) == 15

    @pytest.mark.parametrize(
        ("value", "why"),
        [
            (-1, "GetRobotState.srv starts at 0"),
            (16, "GetRobotState.srv stops at 15"),
            (99, "outside 0..15 is not a state the controller reported"),
            ("3", "a string survives int() but is not a controller read"),
            (3.5, "3.5 survives int() and is not a whole state"),
            (True, "bool is not a state; True would otherwise read as 1"),
            (False, "bool is not a state; False would otherwise read as 0"),
            (None, "nothing was read"),
        ],
    )
    def test_a_value_the_controller_never_reported_is_absence(self, value, why):
        assert robot_state_or_none(True, value) is None, why

    @pytest.mark.parametrize(
        ("value", "why"),
        [
            (3.0, "a float is not a controller read, even when it equals 3"),
            (0.0, "not even when it equals state 0"),
        ],
    )
    def test_a_float_is_not_a_state(self, value, why):
        """PR #390: "the gate takes int only" — the wording is the contract.

        `int8 robot_state` means DDS only ever delivers an int here, so this
        fires for in-process callers; the gate says int either way.
        """

        assert robot_state_or_none(True, value) is None, why

    @pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
    def test_a_non_finite_state_is_absence_not_an_exception(self, value):
        """inf raises OverflowError inside int(), which is not a ValueError."""

        assert robot_state_or_none(True, value) is None

    def test_a_bad_state_does_not_take_the_whole_message_with_it(self):
        """The state is one field; link, motion and both poses were still read."""

        axes = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
        snapshot = snapshot_from_message(
            FakeSnapshotMessage(
                has_robot_state=True,
                robot_state=float("inf"),
                has_tcp=True,
                tcp_mm_deg=axes,
                has_joints=True,
                joints_deg=axes,
            )
        )
        assert snapshot.robot_state is None
        assert snapshot.tcp_mm_deg == axes
        assert snapshot.joints_deg == axes
        assert snapshot.link is RobotLinkStatus.CONNECTED


class TestSnapshotAcceptance:
    """Which snapshot may replace the cached one — and the 09-08 freeze.

    The rule used to be "the revision must not go backwards". On 09-08 the
    web plane's robot state froze for eight minutes while the rig was running:
    `robot_control_node` restarted, its revision counter began again at zero,
    and every snapshot after that was `5354 >= 77738` — false. The screen kept
    saying `connected` because the last accepted observation had said so.
    """

    @staticmethod
    def cached(revision: int, seconds: int) -> RobotSnapshot:
        return RobotSnapshot(
            link=RobotLinkStatus.CONNECTED,
            observed_at=datetime.fromtimestamp(seconds, tz=UTC),
            revision=revision,
        )

    def test_a_newer_observation_wins_however_far_the_counter_fell_back(self):
        # The incident, in one assertion. 77738 -> 5354 is a node restart, not
        # a republish, and the observation that carries it is newer.
        before = self.cached(77738, 1000)
        after_restart = self.cached(5354, 1001)
        assert accepts_snapshot(before, after_restart) is True

    def test_an_older_observation_is_refused_whatever_its_counter_says(self):
        # That is what "stale republish" means: it describes an earlier moment.
        assert accepts_snapshot(self.cached(5, 1000), self.cached(9999, 999)) is False

    @pytest.mark.parametrize(
        ("current", "incoming", "accepted"), [(5, 5, True), (5, 6, True), (5, 4, False)]
    )
    def test_within_one_instant_the_counter_breaks_the_tie(self, current, incoming, accepted):
        assert accepts_snapshot(self.cached(current, 1000), self.cached(incoming, 1000)) is accepted

    def test_a_first_stamped_observation_is_taken_over_an_unstamped_cache(self):
        blank = RobotSnapshot(revision=900)
        assert accepts_snapshot(blank, self.cached(1, 1000)) is True

    @pytest.mark.parametrize(("current", "incoming", "accepted"), [(0, 1, True), (5, 4, False)])
    def test_without_stamps_it_falls_back_to_the_counter(self, current, incoming, accepted):
        assert (
            accepts_snapshot(RobotSnapshot(revision=current), RobotSnapshot(revision=incoming))
            is accepted
        )

    def test_the_cache_keeps_the_newer_snapshot_when_an_old_one_arrives(self):
        link, node = attached_link()
        deliver = snapshot_callback(node)

        deliver(
            FakeSnapshotMessage(
                revision=7, motion="moving", detail="new", observed_at=FakeStamp(1000, 0)
            )
        )
        assert link.snapshot().revision == 7

        deliver(
            FakeSnapshotMessage(
                revision=3,
                motion="idle",
                detail="stale republish",
                observed_at=FakeStamp(999, 0),
            )
        )
        kept = link.snapshot()
        assert kept.revision == 7
        assert kept.motion is RobotMotionStatus.MOVING
        assert kept.detail == "new"

    def test_the_cache_follows_a_node_that_restarted_its_counter(self):
        link, node = attached_link()
        deliver = snapshot_callback(node)

        deliver(
            FakeSnapshotMessage(revision=77738, detail="before", observed_at=FakeStamp(1000, 0))
        )
        deliver(FakeSnapshotMessage(revision=5354, detail="after", observed_at=FakeStamp(1001, 0)))

        assert link.snapshot().detail == "after"


class TestTheCacheGoesStaleWhenNobodyFeedsIt:
    """The backstop that the freeze went through.

    Two gates refuse a `STALE` link (`robot_control.py`, `pick_and_place.py`),
    and before this **nothing in the repository ever produced that value** —
    the node emits `disconnected`/`connected`/`error` and no web-plane code set
    it either. The check existed; the state did not, so a cache that stopped
    updating answered `connected` for as long as the process lived.
    """

    class Clock:
        def __init__(self) -> None:
            self.now = 0.0

        def __call__(self) -> float:
            return self.now

    def link_with_clock(self):
        clock = self.Clock()
        link, node = attached_link(clock=clock)
        return link, snapshot_callback(node), clock

    def test_a_fed_cache_reads_connected(self):
        link, deliver, clock = self.link_with_clock()
        deliver(FakeSnapshotMessage(link="connected", observed_at=FakeStamp(1000, 0)))
        clock.now = 2.9
        assert link.snapshot().link is RobotLinkStatus.CONNECTED

    def test_a_cache_nobody_fed_stops_calling_itself_connected(self):
        link, deliver, clock = self.link_with_clock()
        deliver(FakeSnapshotMessage(link="connected", observed_at=FakeStamp(1000, 0)))
        clock.now = 3.1
        assert link.snapshot().link is RobotLinkStatus.STALE

    def test_the_stale_answer_keeps_what_was_last_observed(self):
        # Where the arm last was is still true. What is no longer true is that
        # anyone is watching it.
        link, deliver, clock = self.link_with_clock()
        deliver(
            FakeSnapshotMessage(
                link="connected", motion="moving", revision=7, observed_at=FakeStamp(1000, 0)
            )
        )
        clock.now = 60.0
        stale = link.snapshot()
        assert stale.motion is RobotMotionStatus.MOVING
        assert stale.revision == 7
        assert "60.0s" in stale.detail

    def test_a_cache_that_was_never_fed_is_not_called_stale(self):
        # It is `DISCONNECTED` already, and that is the more precise word for
        # "nothing has ever arrived".
        link, _ = attached_link()
        assert link.snapshot().link is RobotLinkStatus.DISCONNECTED

    def test_the_link_refuses_to_be_built_without_the_budget(self):
        with pytest.raises(ValueError):
            RosRobotLink(fake_runtime(), stale_after_s=0.0)

    def test_the_cache_starts_as_not_observed(self):
        link, _ = attached_link()
        snapshot = link.snapshot()
        assert snapshot.link is RobotLinkStatus.DISCONNECTED
        assert snapshot.tcp_mm_deg is None
        assert snapshot.observed_at is None


class TestARestartedNodeCountsFromZero:
    """M9-b: the node restarted, the topic climbed 992 -> 1037, the web served 2743.

    `accepts_snapshot` reads a lower revision as a stale republish (ADR 0003
    decision 3). A restarted publisher produces exactly that shape, and the
    contract does not distinguish the two. These tests state what the code does
    today; they do not assert that it is what it should do.
    """

    def test_the_dead_instance_keeps_being_served_while_a_live_stream_is_discarded(self):
        link, node = attached_link()
        deliver = snapshot_callback(node)

        deliver(
            FakeSnapshotMessage(
                revision=2743, link="connected", motion="idle", detail="before the restart"
            )
        )

        # The node restarts. Its counter starts over and climbs at 10 Hz.
        for revision in (992, 1010, 1037):
            deliver(
                FakeSnapshotMessage(
                    revision=revision, link="connected", motion="moving", detail="after the restart"
                )
            )

        served = link.snapshot()
        assert served.revision == 2743
        assert served.detail == "before the restart"

        # The dangerous half: what is served is not an error, it is a healthy
        # screen. The live node says `moving`; the operator sees `idle`.
        assert served.link is RobotLinkStatus.CONNECTED
        assert served.motion is RobotMotionStatus.IDLE

    def test_it_recovers_only_once_the_new_counter_passes_the_dead_one(self):
        """So the window is (dead - live) messages wide, not permanent.

        At the recorded 10 Hz that is (2743 - 1037) / 10 = about 171 seconds of
        a screen that looks fine. A longer-lived dead instance makes it longer:
        the width is set by how long the previous node ran, which nothing bounds.
        """

        link, node = attached_link()
        deliver = snapshot_callback(node)
        deliver(FakeSnapshotMessage(revision=2743, motion="idle", detail="before the restart"))

        deliver(FakeSnapshotMessage(revision=2742, motion="moving", detail="one short"))
        assert link.snapshot().motion is RobotMotionStatus.IDLE

        deliver(FakeSnapshotMessage(revision=2743, motion="moving", detail="caught up"))
        assert link.snapshot().motion is RobotMotionStatus.MOVING
        assert link.snapshot().detail == "caught up"

    def test_nothing_marks_the_cache_as_no_longer_observed(self):
        """There is no third state between "serving" and "serving stale".

        `link` and `observed_at` both come from the cached message, so a frozen
        cache reports the dead instance's own claim of being connected. Whether
        it should instead read as absent is a contract question (ADR 0003 does
        not say), not something this test decides.
        """

        link, node = attached_link()
        deliver = snapshot_callback(node)
        stamped = FakeStamp(sec=1_757_000_000, nanosec=0)
        deliver(
            FakeSnapshotMessage(revision=2743, link="connected", motion="idle", observed_at=stamped)
        )
        for revision in (1, 2, 3):
            deliver(FakeSnapshotMessage(revision=revision, link="connected", motion="moving"))

        served = link.snapshot()
        assert served.link is RobotLinkStatus.CONNECTED
        assert served.observed_at == stamp_to_datetime(1_757_000_000, 0)


class TestEstopLane:
    @asyncio_test
    async def test_the_response_is_bridged_from_another_thread(self):
        link, node = attached_link()
        task = asyncio.create_task(link.emergency_stop())
        await asyncio.sleep(0)
        thread = node.client.futures[0].complete_on_another_thread(
            FakeTriggerResponse(success=True, message="stopped"), delay=0.02
        )
        result = await asyncio.wait_for(task, 1.0)
        thread.join()

        assert result.ok is True
        assert result.message == "stopped"

    @asyncio_test
    async def test_an_unready_service_fails_at_once_without_waiting(self):
        link, node = attached_link(client_ready=False)
        started = time.monotonic()
        result = await link.emergency_stop()
        elapsed = time.monotonic() - started

        assert result.ok is False
        assert EMERGENCY_STOP_SERVICE in result.message
        assert elapsed < ESTOP_BUDGET_SECONDS / 2, "it waited for discovery"
        assert node.client.wait_for_service_calls == 0
        assert node.client.calls == [], "it called a service it knew was down"

    @asyncio_test
    async def test_a_failed_stop_is_reported_as_a_failure(self):
        link, node = attached_link()
        task = asyncio.create_task(link.emergency_stop())
        await asyncio.sleep(0)
        node.client.futures[0].complete_on_another_thread(
            FakeTriggerResponse(success=False, message="no stop path")
        ).join()
        result = await asyncio.wait_for(task, 1.0)

        assert result.ok is False
        assert result.message == "no stop path"

    @asyncio_test
    async def test_an_exception_from_the_service_is_a_failure_not_a_crash(self):
        link, node = attached_link()
        task = asyncio.create_task(link.emergency_stop())
        await asyncio.sleep(0)
        node.client.futures[0].fail_on_another_thread(RuntimeError("dds down")).join()
        result = await asyncio.wait_for(task, 1.0)

        assert result.ok is False
        assert "dds down" in result.message

    @asyncio_test
    async def test_a_detached_link_reports_failure_rather_than_crashing(self):
        link, _ = attached_link()
        link.detach()
        result = await link.emergency_stop()
        assert result.ok is False

    @asyncio_test
    async def test_a_ready_but_silent_service_fails_inside_the_budget(self):
        """The lane that must never hang: the service answers, then never does.

        `test_an_unready_service_fails_at_once_without_waiting` covers the
        client that reports itself down. This is the other half and the worse
        one — `service_is_ready()` says yes, `call_async` returns, and the
        response never comes. Nothing else bounds that wait; if the
        `asyncio.wait_for` around the waiter were dropped, an operator pressing
        emergency stop would wait forever and the runtime would never reach
        idle.

        Two seconds of wall clock, deliberately. Shrinking the budget for speed
        would test a number this repo does not ship. The outer `wait_for` is
        there so a regression fails the run instead of hanging it.
        """

        link, node = attached_link()
        started = time.monotonic()
        result = await asyncio.wait_for(link.emergency_stop(), ESTOP_BUDGET_SECONDS + 3.0)
        elapsed = time.monotonic() - started

        assert result.ok is False
        assert "exceeded" in result.message
        assert node.client.calls, "it never called the service it said was ready"
        assert elapsed >= ESTOP_BUDGET_SECONDS * 0.9, "it gave up before the budget"
        assert elapsed < ESTOP_BUDGET_SECONDS + 1.0, "it ran past the budget"

    def test_the_budget_is_the_adr_value(self):
        assert ESTOP_BUDGET_SECONDS == 2.0


class TestDetachDoesNotStrandInFlightWork:
    """Shutdown ordering: `link.detach()` runs while a command may still be out.

    `main_ros`'s lifespan detaches the link inside the gateway's lifespan, so
    detach happens *before* the node is destroyed and can overlap a request
    that is still waiting for its `command_result`. What detach does to that
    request is the contract here.
    """

    @asyncio_test
    async def test_a_result_arriving_after_detach_still_completes_the_command(self):
        """The result is already on the wire. Detach must not throw it away.

        The subscription stays live on the node until `destroy_node()`, so this
        message really does arrive in production. Discarding the waiter turned a
        command that *succeeded* into `no command_result within Ns` and made
        shutdown sit out the whole motion timeout waiting for a result it had
        already decided to ignore.
        """

        link, node = attached_link()
        command = RobotCommand(command_id="cmd-detach", kind=RobotCommandKind.HOME, speed_ratio=0.5)
        task = asyncio.create_task(link.execute(command, result_timeout=0.4))
        await asyncio.sleep(0)

        link.detach()
        result_callback(node)(
            FakeResultMessage(command_id="cmd-detach", success=True, detail="done")
        )

        result = await asyncio.wait_for(task, 1.0)
        assert result.ok is True
        assert result.message == "done"

    @asyncio_test
    async def test_a_finished_command_leaves_nothing_behind(self):
        """Why detach does not need to clear anything: `execute` cleans up itself.

        If this stopped holding, `_callbacks` would grow for the life of the
        process and detach's `clear()` would look necessary again.
        """

        link, node = attached_link()
        command = RobotCommand(command_id="cmd-done", kind=RobotCommandKind.HOME, speed_ratio=0.5)
        task = asyncio.create_task(link.execute(command, result_timeout=0.4))
        await asyncio.sleep(0)
        result_callback(node)(FakeResultMessage(command_id="cmd-done", success=True))
        await asyncio.wait_for(task, 1.0)

        assert link._callbacks == {}  # noqa: SLF001 - the cleanup is the claim

    @asyncio_test
    async def test_a_timed_out_command_leaves_nothing_behind(self):
        link, _ = attached_link()
        command = RobotCommand(command_id="cmd-late", kind=RobotCommandKind.HOME, speed_ratio=0.5)
        result = await asyncio.wait_for(link.execute(command, result_timeout=0.05), 1.0)

        assert result.ok is False
        assert link._callbacks == {}  # noqa: SLF001 - even on the failure path

    @asyncio_test
    async def test_detach_still_refuses_a_new_command(self):
        """The other half. Keeping in-flight work must not make detach a no-op."""

        link, node = attached_link()
        link.detach()
        command = RobotCommand(command_id="cmd-new", kind=RobotCommandKind.HOME, speed_ratio=0.5)
        result = await asyncio.wait_for(link.execute(command, result_timeout=0.4), 1.0)

        assert result.ok is False
        assert "not attached" in result.message
        assert node.publishers, "the handle was created at attach"

    @asyncio_test
    async def test_detach_still_refuses_a_new_emergency_stop(self):
        link, _ = attached_link()
        link.detach()
        result = await asyncio.wait_for(link.emergency_stop(), 1.0)

        assert result.ok is False
        assert "not attached" in result.message


class TestPortsOverTheLink:
    @asyncio_test
    async def test_control_snapshot_reads_the_cache(self):
        link, node = attached_link()
        snapshot_callback(node)(FakeSnapshotMessage(revision=2, motion="moving"))
        control = RosRobotControl(link=link, result_timeout=1.0)
        assert (await control.snapshot()).motion is RobotMotionStatus.MOVING

    @asyncio_test
    async def test_safety_uses_the_trigger_lane(self):
        link, node = attached_link()
        task = asyncio.create_task(RosRobotSafety(link=link).emergency_stop())
        await asyncio.sleep(0)
        node.client.futures[0].complete_on_another_thread(
            FakeTriggerResponse(success=True, message="ok")
        ).join()
        assert (await asyncio.wait_for(task, 1.0)).ok is True

    @asyncio_test
    async def test_control_execute_uses_its_own_result_timeout(self):
        link, _ = attached_link()
        control = RosRobotControl(link=link, result_timeout=0.01)
        result = await control.execute(RobotCommand(command_id="t1", kind=RobotCommandKind.HOME))
        assert result.ok is False
        assert "0.01" in result.message

    def test_the_motion_timeout_has_no_default(self):
        # ADR 0002 leaves the motion timeout undecided (DSR 실측 후). A default
        # here would be an invented number every deployment silently inherits.
        with pytest.raises(TypeError):
            RosRobotControl(link=RosRobotLink(fake_runtime(), stale_after_s=STALE_AFTER_S))  # type: ignore[call-arg]


class TestRequestPathDoesNotBlock:
    """Source-level, because a blocking call that never fires under a fake is
    still a blocking call in the container."""

    @staticmethod
    def source() -> str:
        return MODULE_PATH.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        "forbidden",
        ["wait_for_service", "spin_until_future_complete", "threading.Event", "Event()"],
    )
    def test_the_module_never_names_a_blocking_wait(self, forbidden):
        body = self.source().split('"""', 2)[-1]  # skip the module docstring
        assert forbidden not in body

    def test_the_ros_future_is_read_exactly_once_and_off_the_loop(self):
        # `.result()` on an already-completed future does not wait, but it must
        # happen on the executor thread so the loop only sees a plain value.
        tree = ast.parse(self.source())
        reads = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "result"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "done"
        ]
        assert len(reads) == 1

    def test_the_bridge_goes_through_call_soon_threadsafe(self):
        # Once for the command result, once for the estop response. Counted in
        # the body only — the module docstring names it too.
        body = self.source().split('"""', 2)[-1]
        assert body.count("call_soon_threadsafe") == 2

    @asyncio_test
    async def test_a_pending_command_does_not_stop_an_estop_from_entering(self):
        # ADR 0002 decision 4 at the adapter layer: a motion waiting for its
        # result holds no lock and no thread, so estop reaches the Trigger.
        link, node = attached_link()
        motion = asyncio.create_task(
            link.execute(
                RobotCommand(command_id="slow", kind=RobotCommandKind.HOME),
                result_timeout=5.0,
            )
        )
        await asyncio.sleep(0)
        assert not motion.done()

        stop = asyncio.create_task(link.emergency_stop())
        await asyncio.sleep(0)
        assert node.client.calls, "estop queued behind the pending motion"
        node.client.futures[0].complete_on_another_thread(
            FakeTriggerResponse(success=True, message="stopped")
        ).join()
        assert (await asyncio.wait_for(stop, 1.0)).ok is True

        motion.cancel()


class TestModuleBoundary:
    def test_no_ros_package_is_imported_at_module_scope(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        top_level = [n for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom)]
        names: list[str] = []
        for node in top_level:
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif node.module:
                names.append(node.module)
        assert not [n for n in names if n.startswith(("rclpy", "rokey_p2_interfaces", "std_srvs"))]

    @pytest.mark.parametrize(
        ("success", "code", "detail", "expected_ok", "expected_message"),
        [
            (True, "OK", "homed", True, "homed"),
            (True, "OK", "", True, "OK"),
            (True, "", "", True, "command completed"),
            (False, "E_LIMIT", "hit a limit", False, "hit a limit"),
            (False, "E_LIMIT", "", False, "E_LIMIT"),
            (False, "", "", False, "command failed"),
        ],
    )
    def test_command_result_payload_prefers_detail_then_code(
        self, success, code, detail, expected_ok, expected_message
    ):
        result = command_result_payload(
            FakeResultMessage(command_id="x", success=success, code=code, detail=detail)
        )
        assert result.ok is expected_ok
        assert result.message == expected_message


class TestSixAxisGateIsFinite:
    """Same defect as the state gate, in the array: one bad axis must not drop
    link, motion and both poses along with it."""

    def test_a_non_finite_axis_is_absence(self) -> None:
        from rokey_p2.adapters.ros.robot import six_axis_or_none

        assert six_axis_or_none(True, [1.0] * 6) == (1.0,) * 6
        for bad in ([float("inf")] * 6, [float("nan")] * 6):
            assert six_axis_or_none(True, bad) is None, bad

    def test_an_axis_too_large_for_a_float_does_not_raise(self) -> None:
        from rokey_p2.adapters.ros.robot import six_axis_or_none

        assert six_axis_or_none(True, [10**400] * 6) is None
