"""P&P ports over ROS. rclpy is imported inside `load_pnp_runtime`, nowhere else.

Same shape as `adapters/ros/robot.py` and `transform.py`: the module imports no
ROS package at module scope, so CI — which has no rclpy — can import and test
everything except the one loader.

What lives here and what does not
    These adapters carry a request across a wire and map the reply. They do not
    decide anything: which candidate to try, how many attempts, when to give up
    and park for review are the use case's (ADR 0004), and the geometry behind
    a candidate is the vision node's. An adapter that started choosing would be
    a second place to look when a grasp goes wrong.
"""

from __future__ import annotations

import asyncio
import importlib
import math
from dataclasses import dataclass, field
from typing import Any

from rokey_p2.domain.pick_and_place import GraspCandidate, MotionStage, PickTarget
from rokey_p2.ports.pick_and_place import GraspPlan, GripperResult
from rokey_p2.ports.robot import CommandResult

GRASP_CANDIDATES_SERVICE = "/rokey/vision/get_grasp_candidates"
EXECUTE_MOTION_STAGE_SERVICE = "/rokey/task/execute_motion_stage"
GRIPPER_COMMAND_SERVICE = "/robot_control_node/gripper_command"
ROBOT_STATE_SERVICE_SUFFIX = "system/get_robot_state"
STATE_STANDBY = 1
"""`get_robot_state` answers this when the servos are on and the arm is idle.

ADR 0004 block ③: `connected · idle` from our snapshot is **not** servo-on —
the two agree most of the time and disagree exactly when it matters, because a
snapshot can read `idle` from an arm whose servos went off under it.
"""

# Request halves of the locked `.srv` files. A client JSON key must not grow
# a field here: HTTP already forbids extras, and these lists are the second
# gate before a call leaves the adapter.
GRASP_CANDIDATES_REQUEST_FIELDS: tuple[tuple[str, str], ...] = (
    ("string", "detection_id"),
    ("string", "label"),
    ("float32", "max_age_ms"),
    ("uint8", "max_candidates"),
)
EXECUTE_MOTION_STAGE_REQUEST_FIELDS: tuple[tuple[str, str], ...] = (
    ("string", "command_id"),
    ("string", "stage"),
    ("string", "frame_id"),
    ("builtin_interfaces/Time", "stamp"),
    ("geometry_msgs/Pose", "pose"),
    ("float32", "speed_ratio"),
    ("float32", "accel_ratio"),
    ("uint32", "timeout_ms"),
    ("float32", "pre_grasp_offset_m"),
    ("float32", "grasp_z_offset_m"),
    ("bool", "has_support_surface"),
    ("geometry_msgs/Point", "support_surface_point"),
)
GRIPPER_REQUEST_FIELDS: tuple[tuple[str, str], ...] = (
    ("string", "mode"),
    ("float32", "width_m"),
    ("float32", "force_n"),
)
GRIPPER_MODES = frozenset({"open", "close"})
UINT8_MAX = 255
UINT32_MAX = 4_294_967_295
NANOSEC_MAX = 999_999_999


def request_field_names(request: Any) -> set[str] | None:
    """Declared field names, or None when the object cannot list them."""

    getter = getattr(request, "get_fields_and_field_types", None)
    if callable(getter):
        return set(getter())
    try:
        return set(vars(request))
    except TypeError:
        return None


def refuse_idl_value(idl: str, value: Any, name: str) -> str | None:
    """Why this Python value may not occupy a locked `.srv` field, or None."""

    if idl == "string":
        if not isinstance(value, str):
            return f"{name} is not a string"
        return None
    if idl in {"float32", "float64"}:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return f"{name} is not a finite float"
        if not math.isfinite(float(value)):
            return f"{name} is not a finite float"
        return None
    if idl in {"uint8", "uint32"}:
        if isinstance(value, bool) or not isinstance(value, int):
            return f"{name} is not an unsigned int"
        ceiling = UINT8_MAX if idl == "uint8" else UINT32_MAX
        if not (0 <= value <= ceiling):
            return f"{name} is outside the unsigned range"
        return None
    if idl == "builtin_interfaces/Time":
        sec = getattr(value, "sec", None)
        nanosec = getattr(value, "nanosec", None)
        sec_problem = refuse_idl_value("uint32", sec, f"{name}.sec")
        if sec_problem is not None:
            return sec_problem
        nanosec_problem = refuse_idl_value("uint32", nanosec, f"{name}.nanosec")
        if nanosec_problem is not None:
            return nanosec_problem
        if int(nanosec) > NANOSEC_MAX:
            return f"{name}.nanosec is outside 0..{NANOSEC_MAX}"
        return None
    if idl == "bool":
        if not isinstance(value, bool):
            return f"{name} is not a bool"
        return None
    if idl == "geometry_msgs/Point":
        for axis in ("x", "y", "z"):
            problem = refuse_idl_value("float64", getattr(value, axis, None), f"{name}.{axis}")
            if problem is not None:
                return problem
        return None
    if idl == "geometry_msgs/Pose":
        position = getattr(value, "position", None)
        orientation = getattr(value, "orientation", None)
        for axis in ("x", "y", "z"):
            problem = refuse_idl_value(
                "float64", getattr(position, axis, None), f"{name}.position.{axis}"
            )
            if problem is not None:
                return problem
        for axis in ("x", "y", "z", "w"):
            problem = refuse_idl_value(
                "float64", getattr(orientation, axis, None), f"{name}.orientation.{axis}"
            )
            if problem is not None:
                return problem
        return None
    return f"{name} has an unknown IDL type {idl}"


def refuse_srv_request(request: Any, fields: tuple[tuple[str, str], ...]) -> str | None:
    """Refuse extra keys or a value that does not match the locked `.srv` types."""

    expected = tuple(name for _, name in fields)
    names = request_field_names(request)
    if names is not None:
        extra = names - set(expected)
        if extra:
            return "request has undeclared fields: " + ", ".join(sorted(extra))
        missing = set(expected) - names
        if missing:
            return "request is missing fields: " + ", ".join(sorted(missing))
    for idl, name in fields:
        if not hasattr(request, name):
            return f"request is missing {name}"
        problem = refuse_idl_value(idl, getattr(request, name), name)
        if problem is not None:
            return problem
    return None


@dataclass(frozen=True, slots=True)
class PnpRuntime:
    """Injectable bindings around rclpy and the generated service types."""

    node: Any
    grasp_type: type[Any]
    call_timeout_s: float
    robot_state_type: type[Any] | None = None
    motion_type: type[Any] | None = None
    gripper_type: type[Any] | None = None


def load_pnp_runtime(node: Any, *, call_timeout_s: float) -> PnpRuntime:
    """Import ROS only inside the real adapter boundary.

    `call_timeout_s` has no default. How long the web plane may wait on the
    vision node is an operating value, and a number chosen here would be the
    one that decides whether an operator's click returns or hangs.
    """

    if not (call_timeout_s > 0.0):
        raise ValueError("call_timeout_s must be positive")
    interfaces = importlib.import_module("rokey_p2_interfaces.srv")
    # `dsr_msgs2` stays out of this loader: the web plane reads servo-on from
    # the snapshot `#390` already caches (`SnapshotStandbyProbe`). Importing
    # DSR here would crash `web-api`, which does not ship that package.
    return PnpRuntime(
        node=node,
        grasp_type=interfaces.GetGraspCandidates,
        call_timeout_s=call_timeout_s,
        motion_type=interfaces.ExecuteMotionStage,
        gripper_type=interfaces.GripperCommand,
    )


def _msg_point3(item: Any, name: str) -> tuple[float, float, float]:
    """Nested ``geometry_msgs/Point``, or origin when the field is absent."""

    raw = getattr(item, name, None)
    if raw is None:
        return (0.0, 0.0, 0.0)
    return (
        float(getattr(raw, "x", 0.0) or 0.0),
        float(getattr(raw, "y", 0.0) or 0.0),
        float(getattr(raw, "z", 0.0) or 0.0),
    )


def candidates_from_response(response: Any) -> tuple[GraspCandidate, ...]:
    """`GetGraspCandidates` reply to domain candidates, in the order given.

    **Order is preserved and nothing is re-ranked.** The service returns them
    quality-descending and the geometry that produced that order is not
    repeated here; re-sorting on `quality` would look harmless and would
    silently override a producer that had a reason for its order.

    An unsuccessful reply is an empty tuple, never a partial list: the `.srv`
    says zero matches and an ambiguous label are both `success=false`, and
    handing back "some of them" would turn a refusal into a choice.
    """

    if not bool(response.success):
        return ()
    return tuple(
        GraspCandidate(
            frame_id=str(item.header.frame_id),
            stamp_sec=int(getattr(getattr(item.header, "stamp", None), "sec", 0) or 0),
            stamp_nanosec=int(getattr(getattr(item.header, "stamp", None), "nanosec", 0) or 0),
            detection_id=str(item.detection_id),
            label=str(item.label),
            position_m=(
                float(item.pose.position.x),
                float(item.pose.position.y),
                float(item.pose.position.z),
            ),
            orientation_xyzw=(
                float(item.pose.orientation.x),
                float(item.pose.orientation.y),
                float(item.pose.orientation.z),
                float(item.pose.orientation.w),
            ),
            width_m=max(float(item.width), 0.0),
            quality=min(max(float(item.quality), 0.0), 1.0),
            strategy=str(item.strategy),
            semantic_part=str(getattr(item, "semantic_part", "") or ""),
            has_support_surface=bool(getattr(item, "has_support_surface", False)),
            support_surface_point_m=_msg_point3(item, "support_surface_point"),
        )
        for item in response.candidates
    )


@dataclass(slots=True)
class RosGraspPlanner:
    """`GraspPlanner` over `/rokey/vision/get_grasp_candidates`."""

    runtime: PnpRuntime
    _client: Any | None = field(default=None, init=False)
    """Created on first use and kept: a client per call would re-run discovery
    on every request, and discovery is the slow part."""

    async def candidates(self, target: PickTarget, *, max_age_ms: float) -> GraspPlan:
        """Ask the vision node. A refusal or a timeout is an empty candidate list.

        The use case reads empty as "no feasible candidate" and fails the task
        without moving, which is the right answer to every way this can go
        wrong here — the service refused, the service is not up, the reply did
        not arrive. None of those is a grasp.

        `response.message` is kept on the plan so a vision refusal
        ("depth 품질 부족", "프레임 만료") reaches `last_error_message`.

        `max_age_ms` travels rather than being applied here: the node holds the
        frames and only it can say whether the one this id names is still
        inside the budget.
        """

        request = self.runtime.grasp_type.Request()
        request.detection_id = target.detection_id
        request.label = target.label
        request.max_age_ms = max_age_ms
        # 0 takes the server's default. The use case's budget is attempts, not
        # candidates, and a number here would cap the planner from the wrong
        # side of the wire.
        request.max_candidates = 0
        if refuse_srv_request(request, GRASP_CANDIDATES_REQUEST_FIELDS) is not None:
            return ()
        response = await self._call(self._grasp_client(), request)
        if response is None:
            return GraspPlan((), "get_grasp_candidates did not answer")
        message = str(getattr(response, "message", "") or "").strip()
        return GraspPlan(candidates_from_response(response), message)

    def _grasp_client(self) -> Any:
        if self._client is None:
            self._client = self.runtime.node.create_client(
                self.runtime.grasp_type, GRASP_CANDIDATES_SERVICE
            )
        return self._client

    async def _call(self, client: Any, request: Any) -> Any | None:
        return await call_service(client, request, self.runtime.call_timeout_s)


@dataclass(slots=True)
class RosRobotStateProbe:
    """`RobotStateProbe` over the DSR `get_robot_state` service.

    Fail-closed in the strict sense: **every** way of not getting a clear
    `STATE_STANDBY` answers False. The service is missing, the call times out,
    the reply carries another state — all of them mean "we did not establish
    that the servos are on", and moving on that is how an arm is commanded
    while its brakes are engaged.
    """

    runtime: PnpRuntime
    robot_id: str
    _client: Any | None = field(default=None, init=False)

    async def servo_on(self) -> bool:
        if self.runtime.robot_state_type is None:
            return False
        client = self._state_client()
        request = self.runtime.robot_state_type.Request()
        response = await call_service(client, request, self.runtime.call_timeout_s)
        if response is None:
            return False
        return int(getattr(response, "robot_state", -1)) == STATE_STANDBY

    def _state_client(self) -> Any:
        if self._client is None:
            self._client = self.runtime.node.create_client(
                self.runtime.robot_state_type,
                f"/{self.robot_id.strip('/')}/{ROBOT_STATE_SERVICE_SUFFIX}",
            )
        return self._client


@dataclass(slots=True)
class RosMotionExecutor:
    """`MotionExecutor` over `/rokey/task/execute_motion_stage`.

    The worker converts camera poses with frozen posx × YAML and calls MoveLine.
    This adapter never names that service.
    """

    runtime: PnpRuntime
    pre_grasp_offset_m: float
    _client: Any | None = field(default=None, init=False)

    async def move_line(
        self,
        *,
        command_id: str,
        candidate: GraspCandidate,
        stage: MotionStage,
        speed_ratio: float,
        accel_ratio: float,
        timeout_ms: int,
        grasp_z_offset_m: float,
    ) -> CommandResult:
        if self.runtime.motion_type is None:
            return CommandResult(False, "motion executor is not wired")
        if candidate.stamp_sec == 0 and candidate.stamp_nanosec == 0:
            return CommandResult(False, "candidate has no stamp")
        request = self.runtime.motion_type.Request()
        request.command_id = command_id
        request.stage = stage.value
        request.frame_id = candidate.frame_id
        request.stamp.sec = candidate.stamp_sec
        request.stamp.nanosec = candidate.stamp_nanosec
        request.pose.position.x = candidate.position_m[0]
        request.pose.position.y = candidate.position_m[1]
        request.pose.position.z = candidate.position_m[2]
        request.pose.orientation.x = candidate.orientation_xyzw[0]
        request.pose.orientation.y = candidate.orientation_xyzw[1]
        request.pose.orientation.z = candidate.orientation_xyzw[2]
        request.pose.orientation.w = candidate.orientation_xyzw[3]
        request.speed_ratio = speed_ratio
        request.accel_ratio = accel_ratio
        request.timeout_ms = timeout_ms
        request.pre_grasp_offset_m = self.pre_grasp_offset_m
        request.grasp_z_offset_m = grasp_z_offset_m
        request.has_support_surface = bool(candidate.has_support_surface)
        request.support_surface_point.x = candidate.support_surface_point_m[0]
        request.support_surface_point.y = candidate.support_surface_point_m[1]
        request.support_surface_point.z = candidate.support_surface_point_m[2]
        problem = refuse_srv_request(request, EXECUTE_MOTION_STAGE_REQUEST_FIELDS)
        if problem is not None:
            return CommandResult(False, problem)
        response = await self._call(request)
        if response is None:
            return CommandResult(False, "execute_motion_stage did not answer")
        message = str(getattr(response, "message", "") or "")
        if bool(response.success):
            return CommandResult(True, message or "moved")
        return CommandResult(False, message or "execute_motion_stage refused")

    def _motion_client(self) -> Any:
        if self._client is None:
            self._client = self.runtime.node.create_client(
                self.runtime.motion_type, EXECUTE_MOTION_STAGE_SERVICE
            )
        return self._client

    async def _call(self, request: Any) -> Any | None:
        return await call_service(self._motion_client(), request, self.runtime.call_timeout_s)


@dataclass(slots=True)
class RosGripper:
    """`Gripper` over `/robot_control_node/gripper_command`."""

    runtime: PnpRuntime
    _client: Any | None = field(default=None, init=False)

    async def open(self) -> GripperResult:
        return await self._command(mode="open", width_m=0.0, force_n=0.0)

    async def preclose(self, *, width_m: float, force_n: float) -> GripperResult:
        return await self._command(mode="close", width_m=width_m, force_n=force_n)

    async def close(self, *, width_m: float, force_n: float) -> GripperResult:
        """Width to the device. ``force_n`` is the 3–40 N gate, not vendor force."""

        return await self._command(mode="close", width_m=width_m, force_n=force_n)

    async def observe(self) -> GripperResult | None:
        """GripperCommand.srv has no status mode. Not an empty hand."""

        return None

    async def _command(self, *, mode: str, width_m: float, force_n: float) -> GripperResult:
        if self.runtime.gripper_type is None:
            return GripperResult(False, "gripper is not wired", planned_width_m=width_m)
        request = self.runtime.gripper_type.Request()
        request.mode = mode
        request.width_m = width_m
        request.force_n = force_n
        problem = refuse_srv_request(request, GRIPPER_REQUEST_FIELDS)
        if problem is None and mode not in GRIPPER_MODES:
            problem = "mode is not an allowed gripper command"
        if problem is not None:
            return GripperResult(False, problem, planned_width_m=width_m)
        response = await call_service(self._gripper_client(), request, self.runtime.call_timeout_s)
        if response is None:
            return GripperResult(False, "gripper_command did not answer", planned_width_m=width_m)
        measured = None
        if bool(getattr(response, "has_measured_width", False)):
            measured = float(response.final_width_m)
        return GripperResult(
            ok=bool(response.success),
            message=str(getattr(response, "message", "") or mode),
            width_m=measured,
            planned_width_m=float(getattr(response, "planned_width_m", width_m)),
            width_matches=(
                bool(response.width_matches)
                if bool(getattr(response, "has_width_verdict", False))
                else None
            ),
            grip_detected=bool(getattr(response, "grip_detected", False)),
        )

    def _gripper_client(self) -> Any:
        if self._client is None:
            self._client = self.runtime.node.create_client(
                self.runtime.gripper_type, GRIPPER_COMMAND_SERVICE
            )
        return self._client


async def call_service(client: Any, request: Any, timeout_s: float) -> Any | None:
    """One request, or None. **None is never a partial answer.**

    Every failure collapses to None on purpose: a service that is not up, a
    call that timed out and a reply that never came are different causes with
    the same consequence — we do not know, and the caller must treat not
    knowing as a refusal rather than reconstructing something plausible.

    A service that is not up fails immediately. `wait_for_service` would block
    the asyncio loop for `timeout_s` — the same hang `adapters/ros/robot.py`
    forbids, because telemetry and estop HTTP share that loop.
    """

    if not client.service_is_ready():
        return None
    future = client.call_async(request)
    try:
        return await asyncio.wait_for(_await_future(future), timeout=timeout_s)
    except TimeoutError:
        return None


async def _await_future(future: Any) -> Any:
    """Wait on an rclpy future without spinning: the node is spun elsewhere.

    `RosGateway` owns the executor thread (ADR 0002 decision 7). Spinning here
    would be a second spinner on one node, which rclpy does not allow and which
    fails only under load.
    """

    while not future.done():
        await asyncio.sleep(0.005)
    return future.result()
