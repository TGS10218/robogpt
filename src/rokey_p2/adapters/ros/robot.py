"""Robot write path over ROS: command publish, result correlation, telemetry cache.

This is the adapter `gateway.py` deliberately did not implement. It follows
ADR 0002 (execution model) and ADR 0003 (command/observation contract); where
the two disagree with convenience, the ADR wins.

Four rules shape everything here.

**estop never rides the command topic.** ADR 0003 decision 1 allows only
`home`, `jog` and `stop` on `/rokey/robot/command`. `emergency_stop` routes to
the `/robot_control_node/emergency_stop` Trigger — its own service client, its
own 2s budget (ADR 0002 decision 3), never behind a motion result. A command
topic message cannot preempt a running DSR callback; only the Trigger can.

**Delivery is not execution.** Publishing to a RELIABLE topic means DDS
accepted the message. `RobotCommandResult` with the *same* `command_id` is what
says the equipment did it. A result for another command is another command's.

**The request path never blocks the event loop.** rclpy futures complete on the
executor thread, so the result is read *there* and handed to the loop through
`call_soon_threadsafe`. No `wait_for_service`, no `Event.wait`, no
`spin_until_future_complete`. A service that is not up fails immediately rather
than waiting — a robot that is not there should say so, not hang the request.

**Missing telemetry stays missing.** ROS fixed arrays cannot express absence, so
`has_tcp`/`has_joints` gate them (ADR 0003 decision 3). A false flag maps to
domain `None`, never to six zeros — the origin is a real pose and would read as
a robot parked at home. A stamp of 0 is not an observation time. A snapshot
whose `revision` went backwards is a stale republish and is dropped.

The module imports no ROS package at import time. `load_robot_runtime()` is the
only place that does, and it runs inside the real composition root.
"""

from __future__ import annotations

import asyncio
import importlib
import math
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from rokey_p2.adapters.ros.gateway import NodeDestroyedError
from rokey_p2.domain.robot import (
    JogAxis,
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.ports.robot import EMERGENCY_STOP_BUDGET_SECONDS, CommandResult

ROBOT_COMMAND_TOPIC = "/rokey/robot/command"
ROBOT_COMMAND_RESULT_TOPIC = "/rokey/robot/command_result"
ROBOT_SNAPSHOT_TOPIC = "/rokey/robot/snapshot"
EMERGENCY_STOP_SERVICE = "/robot_control_node/emergency_stop"

TOPIC_COMMAND_KINDS = frozenset(
    {RobotCommandKind.HOME, RobotCommandKind.JOG, RobotCommandKind.STOP}
)
"""Kinds the command topic accepts. `emergency_stop` and HTTP-only
`gripper_open` are absent on purpose."""

ESTOP_BUDGET_SECONDS = EMERGENCY_STOP_BUDGET_SECONDS
"""ADR 0002 decision 3, owned by `ports.robot`.

Re-exported under the adapter's own name for readability, never redefined: the
application enforces the same budget on whatever `RobotSafety` is wired, and two
independent 2.0 literals would let one drift while the other stayed honest.
"""


@dataclass(frozen=True, slots=True)
class QosSpec:
    """One QoS profile as plain data, so tests can compare it without rclpy."""

    reliability: str
    history: str
    depth: int
    durability: str


COMMAND_QOS = QosSpec("RELIABLE", "KEEP_LAST", 1, "VOLATILE")
COMMAND_RESULT_QOS = QosSpec("RELIABLE", "KEEP_LAST", 10, "VOLATILE")
SNAPSHOT_QOS = QosSpec("BEST_EFFORT", "KEEP_LAST", 1, "VOLATILE")


def stamp_to_datetime(sec: int, nanosec: int) -> datetime | None:
    """ROS time to UTC datetime. Stamp 0 is absence, not the epoch.

    ADR 0003 decision 3: `observed_at` 0 maps to domain `None`. Returning
    1970-01-01 would put a real-looking timestamp on an unobserved robot.
    """

    if sec == 0 and nanosec == 0:
        return None
    return datetime.fromtimestamp(sec + nanosec / 1_000_000_000, tz=UTC)


def six_axis_or_none(present: bool, values: Any) -> tuple[float, ...] | None:
    """A gated fixed array. False flag means absent, never six zeros.

    A wrong length is absence too: the domain type is exactly six, and padding
    or truncating would invent numbers the robot never reported. So is a
    non-finite axis: `inf` and `nan` ride a `float64` fine, but neither is a
    pose the robot held.
    """

    if not present:
        return None
    try:
        axes = tuple(float(value) for value in values)
    except (TypeError, ValueError, OverflowError):
        # An int too large for a float raises OverflowError, not ValueError.
        # Letting it out would drop the whole message - link, motion and both
        # poses - over one bad axis.
        return None
    if len(axes) != 6:
        return None
    if not all(math.isfinite(axis) for axis in axes):
        return None
    return axes


def robot_state_or_none(present: bool, value: Any) -> int | None:
    """A gated controller state. False flag means absent, never state 0.

    0 is INITIALIZING in `GetRobotState.srv`, so there is no number free to
    mean "not read". A value outside 0..15 is absence for the same reason a
    wrong-length array is: it is not something the controller reported.

    The gate takes `int` only. `"3"`, `3.0` and `3.5` all survive `int()` and
    none of them is a value the controller reported. `bool` is an `int`
    subclass, so it has to be turned away by name.
    """

    if not present or not isinstance(value, int) or isinstance(value, bool):
        return None
    try:
        state = int(value)
    except (TypeError, ValueError, OverflowError):
        # A plain int cannot reach this; an int subclass overriding __int__
        # can. inf raises OverflowError, not ValueError, and letting either
        # out would drop the whole message — link, motion and both poses.
        return None
    if not 0 <= state <= 15:
        return None
    return state


def snapshot_from_message(message: Any) -> RobotSnapshot:
    """One `RobotSnapshot.msg` to the domain model.

    Unknown `link`/`motion` strings fall back to the safest reading —
    `ERROR` and `UNKNOWN` — rather than to `CONNECTED`/`IDLE`. A value this
    adapter cannot interpret must not read as a robot ready to move.
    """

    try:
        link = RobotLinkStatus(str(message.link))
    except ValueError:
        link = RobotLinkStatus.ERROR
    try:
        motion = RobotMotionStatus(str(message.motion))
    except ValueError:
        motion = RobotMotionStatus.UNKNOWN
    stamp = message.observed_at
    return RobotSnapshot(
        link=link,
        motion=motion,
        robot_state=robot_state_or_none(
            bool(getattr(message, "has_robot_state", False)),
            getattr(message, "robot_state", None),
        ),
        tcp_mm_deg=six_axis_or_none(bool(message.has_tcp), message.tcp_mm_deg),
        joints_deg=six_axis_or_none(bool(message.has_joints), message.joints_deg),
        observed_at=stamp_to_datetime(int(stamp.sec), int(stamp.nanosec)),
        revision=max(int(message.revision), 0),
        detail=str(message.detail)[:1_000],
    )


def accepts_snapshot(current: RobotSnapshot, incoming: RobotSnapshot) -> bool:
    """Whether a snapshot may replace the cached one.

    ADR 0003 decision 3 refuses a **stale republish**, and the first version of
    this read that as "a revision that went backwards". On 09-08 that froze the
    web plane's robot state for eight minutes while the rig was running:
    `robot_control_node` restarted, its revision counter started again from
    zero, and every snapshot after that was `5354 >= 77738` — false. The cache
    kept answering with the last observation from before the restart, which
    said `connected`.

    The old docstring had the shape of this in view — it accepted equal
    revisions so a counter restarting *at the value we hold* would not freeze —
    and stopped one step short of a counter restarting *below* it.

    So the observation time decides, and the revision only breaks ties within
    one instant. **A newer observation cannot be a stale republish**, whatever
    its revision says; that is what "stale" means. The counter is a node-side
    sequence number and it is not comparable across a restart of the node that
    issues it.

    When either side has no stamp there is nothing to compare and this falls
    back to the revision — which can still freeze. `RosRobotLink` does not rely
    on this being airtight: a cache that stops moving goes `STALE` on its own
    (`snapshot`), and that is the backstop for every cause, including ones
    nobody has thought of.
    """

    if current.observed_at is not None and incoming.observed_at is not None:
        if incoming.observed_at != current.observed_at:
            return incoming.observed_at > current.observed_at
        return incoming.revision >= current.revision
    if incoming.observed_at is not None and current.observed_at is None:
        # We had no instant and now we have one. That is strictly more than
        # what is cached, whatever the counters say.
        return True
    return incoming.revision >= current.revision


def command_result_payload(message: Any) -> CommandResult:
    """A `RobotCommandResult.msg` to a `CommandResult`.

    Correlation is not done here — `RosRobotLink` keys its waiters by
    `command_id` and only the matching waiter is ever handed a result
    (ADR 0003 decision 2). This function only decides success and wording, and
    `success` is equipment execution: a message arriving at all means DDS
    delivered it, which is a different claim.
    """

    detail = str(message.detail)[:1_000]
    code = str(message.code)
    if bool(message.success):
        return CommandResult(True, detail or code or "command completed")
    return CommandResult(False, detail or code or "command failed")


def command_topic_refusal(command: RobotCommand) -> str | None:
    """Why this command must not be published, or None if it may be.

    ADR 0003 decision 1: `emergency_stop` is not an allowed kind on this topic.
    `RobotCommand.msg` carries `KIND_EMERGENCY_STOP` for the HTTP and domain
    schemas; the topic is not where it goes. HTTP-only `gripper_open` is the
    same shape: GripperCommand.srv, never this publisher.
    """

    if command.kind in TOPIC_COMMAND_KINDS:
        return None
    if command.kind is RobotCommandKind.EMERGENCY_STOP:
        return (
            f"{command.kind.value} is not published on {ROBOT_COMMAND_TOPIC} "
            f"(ADR 0003 decision 1); it routes to {EMERGENCY_STOP_SERVICE}"
        )
    if command.kind is RobotCommandKind.GRIPPER_OPEN:
        return (
            f"{command.kind.value} is not published on {ROBOT_COMMAND_TOPIC}; "
            "it routes to /robot_control_node/gripper_command"
        )
    return f"{command.kind.value} is not published on {ROBOT_COMMAND_TOPIC}"


@dataclass(frozen=True, slots=True)
class RobotRosRuntime:
    """Injectable bindings around rclpy and the generated interface types."""

    command_type: type[Any]
    command_result_type: type[Any]
    snapshot_type: type[Any]
    trigger_type: type[Any]
    command_qos: Any
    command_result_qos: Any
    snapshot_qos: Any


def _qos_profile(qos: Any, spec: QosSpec) -> Any:
    return qos.QoSProfile(
        reliability=getattr(qos.QoSReliabilityPolicy, spec.reliability),
        history=getattr(qos.QoSHistoryPolicy, spec.history),
        depth=spec.depth,
        durability=getattr(qos.QoSDurabilityPolicy, spec.durability),
    )


def load_robot_runtime() -> RobotRosRuntime:
    """Import ROS only inside the real adapter boundary.

    The QoS profiles are built from the same `QosSpec` constants the tests
    assert on, so a profile cannot drift from the contract without the test
    that reads those constants failing too.
    """

    qos = importlib.import_module("rclpy.qos")
    interfaces = importlib.import_module("rokey_p2_interfaces.msg")
    std_srvs = importlib.import_module("std_srvs.srv")

    return RobotRosRuntime(
        command_type=interfaces.RobotCommand,
        command_result_type=interfaces.RobotCommandResult,
        snapshot_type=interfaces.RobotSnapshot,
        trigger_type=std_srvs.Trigger,
        command_qos=_qos_profile(qos, COMMAND_QOS),
        command_result_qos=_qos_profile(qos, COMMAND_RESULT_QOS),
        snapshot_qos=_qos_profile(qos, SNAPSHOT_QOS),
    )


class RosRobotLink:
    """Publishers, subscriptions and the estop client on an already-running node.

    It does not own the node or the executor. `RosGateway` owns those (ADR 0002
    decision 1: one rclpy context per process), and the composition root attaches
    this link to the same node so both ends share one spin thread.
    """

    def __init__(
        self,
        runtime: RobotRosRuntime | Callable[[], RobotRosRuntime],
        *,
        stale_after_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """`stale_after_s` has **no default**, and it is a safety value.

        How long the cache may go without a snapshot before it stops being
        called live. The node publishes at 10 Hz, so this is a multiple of
        100 ms, not a guess about the network — but the multiple belongs to
        whoever runs the deployment.

        Measured on our own clock, not the observation's: the two questions are
        "how old is the observation" and "how long since anyone told us
        anything", and only the second one catches a stream that stopped.
        """

        if not (stale_after_s > 0.0):
            raise ValueError("stale_after_s must be positive")
        # A callable defers the rclpy import to `attach`, so the composition
        # root can build this object at module import on a machine without ROS.
        self._runtime_source = runtime
        self._stale_after_s = float(stale_after_s)
        self._clock = clock
        self._received_at: float | None = None
        self._runtime: RobotRosRuntime | None = (
            runtime if isinstance(runtime, RobotRosRuntime) else None
        )
        self._gate: Callable[[], AbstractContextManager[object]] | None = None
        self._lock = threading.Lock()
        self._snapshot = RobotSnapshot(detail="robot telemetry has not arrived")
        self._node: Any | None = None
        self._command_pub: Any | None = None
        self._result_sub: Any | None = None
        self._snapshot_sub: Any | None = None
        self._estop_client: Any | None = None
        self._callbacks: dict[str, Callable[[CommandResult], None]] = {}

    # -- lifecycle -----------------------------------------------------------

    def attach(
        self,
        node: Any,
        *,
        gate: Callable[[], AbstractContextManager[object]] | None = None,
    ) -> None:
        """Create the ROS handles on `node`. Called from the gateway's thread.

        `gate` is the gateway's dispatch guard (ADR 0002 decision 7). Held for
        the whole of each outbound request, it does two things a flag alone
        cannot: it turns away a request that arrives after shutdown began, and
        it keeps `stop` waiting while one is still running — so no publisher is
        ever used against a node that has already been destroyed.
        """

        runtime = self._runtime
        if runtime is None:
            runtime = self._runtime_source()  # type: ignore[operator]
            self._runtime = runtime
        with self._lock:
            self._gate = gate
            self._node = node
            self._command_pub = node.create_publisher(
                runtime.command_type, ROBOT_COMMAND_TOPIC, runtime.command_qos
            )
            self._result_sub = node.create_subscription(
                runtime.command_result_type,
                ROBOT_COMMAND_RESULT_TOPIC,
                self._on_command_result,
                runtime.command_result_qos,
            )
            self._snapshot_sub = node.create_subscription(
                runtime.snapshot_type,
                ROBOT_SNAPSHOT_TOPIC,
                self._on_snapshot,
                runtime.snapshot_qos,
            )
            self._estop_client = node.create_client(runtime.trigger_type, EMERGENCY_STOP_SERVICE)

    def detach(self) -> None:
        """Drop the handles. Every later request fails instead of publishing.

        **In-flight waiters are left alone.** Detach does not wait for them and
        must not discard them either. Each `execute` removes its own entry in a
        `finally`, so `_callbacks` is self-cleaning; clearing it here could only
        ever remove an entry a running request still needs, and the result that
        entry is waiting for is already on the wire. Dropping it turned a
        command that completed into `no command_result within Ns` — a false
        failure, and one that stalls shutdown for the whole motion timeout.

        Not waiting is deliberate. The gateway's dispatch gate (ADR 0002
        decision 7) is what keeps the node alive until in-flight work finishes:
        `RosGateway.stop()` refuses new dispatch and then drains. Detach
        duplicating that wait would add a second place to deadlock and buy
        nothing — the subscription stays live on the node until `destroy_node()`,
        so a result arriving between detach and destroy is still delivered.
        """

        with self._lock:
            self._gate = None
            self._node = None
            self._command_pub = None
            self._result_sub = None
            self._snapshot_sub = None
            self._estop_client = None

    def _dispatch_gate(self) -> AbstractContextManager[object]:
        with self._lock:
            gate = self._gate
        return gate() if gate is not None else nullcontext()

    # -- observation ---------------------------------------------------------

    def snapshot(self) -> RobotSnapshot:
        """The cached observation, or `STALE` once nothing has arrived for a while.

        **This is the backstop the 09-08 freeze went through.** The cache had
        stopped updating and kept answering `connected`, so the screen showed a
        live robot for eight minutes and both gates that check for `STALE`
        (`robot_control.py`, `pick_and_place.py`) let commands past. Those gates
        were reading a value **nothing in this repository ever produced**: the
        node emits `disconnected`/`connected`/`error` only, and no web-plane
        code set `STALE` either. The check existed; the state did not.

        A specific cause was found and fixed (`accepts_snapshot`). This is the
        part that does not depend on having found it: whatever stops the
        stream — a rejected revision, a dead executor, a QoS mismatch, a
        publisher that went away — the answer stops being "connected".

        The fields are kept, not blanked. Where the arm last was is still true
        and still useful; what is no longer true is that it is being watched.
        """

        with self._lock:
            snapshot = self._snapshot
            received_at = self._received_at
            if received_at is None:
                return snapshot
            age = self._clock() - received_at
            if age <= self._stale_after_s:
                return snapshot
        return snapshot.model_copy(
            update={
                "link": RobotLinkStatus.STALE,
                "detail": f"no robot snapshot for {age:.1f}s (last: {snapshot.detail})"[:1_000],
            }
        )

    def _on_snapshot(self, message: Any) -> None:
        """Executor thread. Replace the cache unless the revision went back."""

        incoming = snapshot_from_message(message)
        received = self._clock()
        with self._lock:
            if not accepts_snapshot(self._snapshot, incoming):
                return
            self._snapshot = incoming
            self._received_at = received

    def _on_command_result(self, message: Any) -> None:
        """Executor thread. Hand the result to whoever is waiting on that id."""

        with self._lock:
            callback = self._callbacks.get(str(message.command_id))
        if callback is None:
            # A result for a command nobody is waiting on. Another request's,
            # or one that already timed out. Not ours to report.
            return
        callback(command_result_payload(message))

    # -- commands ------------------------------------------------------------

    async def execute(self, command: RobotCommand, *, result_timeout: float) -> CommandResult:
        """Publish one command and wait for the result carrying its own id."""

        if command.kind is RobotCommandKind.EMERGENCY_STOP:
            return await self.emergency_stop()

        refusal = command_topic_refusal(command)
        if refusal is not None:
            # Reached if a kind is added to RobotCommandKind without being
            # added to TOPIC_COMMAND_KINDS. Refusing beats publishing a kind
            # the node's contract does not cover.
            return CommandResult(False, refusal)

        try:
            gate = self._dispatch_gate()
        except NodeDestroyedError as error:  # pragma: no cover - raised on enter
            return CommandResult(False, str(error))

        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[CommandResult] = loop.create_future()

        def deliver(result: CommandResult) -> None:
            # Executor thread. Never touch `waiter` from here.
            loop.call_soon_threadsafe(_settle, result)

        def _settle(result: CommandResult) -> None:
            if not waiter.done():
                waiter.set_result(result)

        try:
            gate.__enter__()
        except NodeDestroyedError as error:
            return CommandResult(False, str(error))

        with self._lock:
            publisher = self._command_pub
            if publisher is None:
                gate.__exit__(None, None, None)
                return CommandResult(False, "ROS robot link is not attached")
            self._callbacks[command.command_id] = deliver

        try:
            publisher.publish(self._to_command_message(command))
            return await asyncio.wait_for(waiter, result_timeout)
        except NodeDestroyedError as error:
            # The node went away mid-request. A published-then-destroyed command
            # has no result and never will; saying so beats waiting for one.
            return CommandResult(False, f"ROS node was destroyed: {error}")
        except TimeoutError:
            # Delivery succeeded and the equipment did not answer in time. That
            # is not a success: a published command is not a completed one
            # (ADR 0003 decision 2).
            return CommandResult(
                False,
                f"no {ROBOT_COMMAND_RESULT_TOPIC} for {command.command_id} "
                f"within {result_timeout}s",
            )
        finally:
            with self._lock:
                self._callbacks.pop(command.command_id, None)
            gate.__exit__(None, None, None)

    def _to_command_message(self, command: RobotCommand) -> Any:
        message = self._runtime.command_type()
        message.command_id = command.command_id
        message.kind = command.kind.value
        message.axis = command.axis.value if isinstance(command.axis, JogAxis) else ""
        message.distance = float(command.distance or 0.0)
        message.speed_ratio = float(command.speed_ratio)
        return message

    # -- emergency stop ------------------------------------------------------

    async def emergency_stop(self) -> CommandResult:
        """The dedicated lane. Readiness and response share one 2s budget.

        ADR 0002 decision 3 measures the estop budget as service wait plus
        response wait. There is no service wait here — an unready client fails
        at once — so the whole budget is available to the response, and the
        deadline is taken before the readiness check so a slow one cannot
        borrow from it.
        """

        deadline = time.monotonic() + ESTOP_BUDGET_SECONDS
        try:
            gate = self._dispatch_gate()
            gate.__enter__()
        except NodeDestroyedError as error:
            return CommandResult(False, str(error))
        try:
            return await self._emergency_stop_locked(deadline)
        finally:
            gate.__exit__(None, None, None)

    async def _emergency_stop_locked(self, deadline: float) -> CommandResult:
        with self._lock:
            client = self._estop_client
        if client is None:
            return CommandResult(False, "ROS robot link is not attached")
        if not client.service_is_ready():
            # Immediate, deliberate. Waiting for a service that is not up burns
            # the estop budget on discovery (ADR 0002 decision 2's test row:
            # "서비스 부재 시 대기 없이 즉시 실패").
            return CommandResult(False, f"{EMERGENCY_STOP_SERVICE} is not available")

        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[Any] = loop.create_future()

        def _on_done(done: Any) -> None:
            # Executor thread. The future is already complete, so reading it
            # here does not wait; the loop only ever sees the plain outcome.
            try:
                outcome: tuple[str, Any] = ("ok", done.result())
            except Exception as error:  # noqa: BLE001 - reported, not raised here
                outcome = ("error", error)
            loop.call_soon_threadsafe(_settle, outcome)

        def _settle(outcome: tuple[str, Any]) -> None:
            if waiter.done():
                return
            kind, payload = outcome
            if kind == "ok":
                waiter.set_result(payload)
            else:
                waiter.set_exception(payload)

        ros_future = client.call_async(self._runtime.trigger_type.Request())
        ros_future.add_done_callback(_on_done)

        remaining = deadline - time.monotonic()
        try:
            response = await asyncio.wait_for(waiter, max(remaining, 0.0))
        except TimeoutError:
            return CommandResult(False, f"emergency stop exceeded {ESTOP_BUDGET_SECONDS}s")
        except Exception as error:  # noqa: BLE001 - a failed stop is reported, not raised
            return CommandResult(False, f"emergency stop failed: {error}")
        return CommandResult(bool(response.success), str(response.message)[:1_000])


@dataclass(slots=True)
class RosRobotControl:
    """`RobotControl` over ROS. Owns no handles; the link does."""

    link: RosRobotLink
    result_timeout: float
    """Motion result budget. ADR 0002 leaves the value undecided (DSR 실측 후),
    so it has no default here — the composition root must state it."""

    async def snapshot(self) -> RobotSnapshot:
        return self.link.snapshot()

    async def execute(self, command: RobotCommand) -> CommandResult:
        return await self.link.execute(command, result_timeout=self.result_timeout)


@dataclass(slots=True)
class RosRobotSafety:
    """`RobotSafety` over ROS. The Trigger lane, never the command topic."""

    link: RosRobotLink

    async def emergency_stop(self) -> CommandResult:
        return await self.link.emergency_stop()
