"""Doosan M0609 control node: command / result / snapshot / estop Trigger.

Public ROS contract is ADR 0003. This node is the only P2 node that calls
DSR_ROBOT2. It does not open the controller TCP socket — `m0609_rg2_bringup`
owns that. Until DSR is bound, snapshots are `link=disconnected` and
commands fail; those are real failures, not inferred successes.

The spinning node stays at `/robot_control_node` so
`/robot_control_node/emergency_stop` keeps its absolute name. DSR clients
are created on a support node namespaced `dsr01` (DR_init), matching the
Doosan tutorial without moving this node's services under `/dsr01/`.

Two lanes (inbox/주제/robot-stop-미동작/P1대비-원인.md, 최소 방향 ①~④):

- motion lane (`_motion_group`): `home` / `jog` from the command topic. A DSR
  call blocks this lane until the motion returns.
- estop lane (`_estop_group`, Trigger only), stop lane (`_stop_group`, topic
  `stop` via a second subscription) and the MoveStop client (`_client_group`,
  responses). Each is its own MutuallyExclusive group so an estop never queues
  behind a stop callback or a response handler. Both stop kinds go out as
  `dsr_msgs2/srv/MoveStop` `call_async` on the controller service
  `/<robot_id>/dsr_controller2/motion/move_stop` — the same request P1
  `m0609_*` sends — so the brake request leaves before the motion callback
  finishes. Nothing in this file spins the DSR support node from those lanes.
  If the request cannot leave (no server) the command **fails**; there is no
  jog(0) fallback. `stop_mode` defaults: estop 1 (`DR_QSTOP`, P1 value) and
  stop 2 (`DR_SSTOP`); both are node parameters so 결정 2 can move them
  without a code change.
- emergency stop primitive (09-07 한현준, 튜터 확인 매뉴얼, 실기 3단계 성공):
  `estop_primitive` = `servo_off` sends `dsr_msgs2/srv/ServoOff {stop_type: 3}`
  (STOP_TYPE_HOLD == STOP_TYPE_EMERGENCY) on
  `/<robot_id>/dsr_controller2/system/servo_off` → robot goes STATE_SAFE_OFF
  (brakes). Recovery is a person's `system/set_robot_control {robot_control: 3}`
  (CONTROL_SERVO_ON). `estop_primitive` = `move_stop` (**default**, 큐 32 ① /
  큐 41 ⓑ) sends `MoveStop {stop_mode: stop_mode_estop}` (servo stays on). The
  default stays `move_stop` because of the driver auto servo-on chain below
  (큐 42, 맥마클2 09-07 13:0x/13:1x): a SAFE_OFF produced by our servo_off is
  undone the moment the controller's own callback sees a *new*
  ACCESS_CONTROL_GRANT event. Switching is one parameter. See
  inbox/주제/두산-ROS2-jazzy-매뉴얼/system-services.md.
  **`servo_off_cb` and `set_robot_control_cb` answer `success=true` unconditionally**
  (`dsr_controller2.cpp:402-414`; only `move_stop_cb` returns the DRFL value), so
  around a ServoOff the node reads `system/get_robot_state`: once just before the
  send (`pre`), then every 0.25 s for a 2 s window, and publishes every reading
  plus a final `verdict` on the evidence topic. The verdict is **staying** in a
  settled state (3 SAFE_OFF …), not merely reaching it: the driver's
  `OnMonitoringStateCB` re-arms the servo on the first SAFE_OFF it sees while
  its `g_bHasControlAuthority` flag is TRUE (`dsr_controller2.cpp:3078-3087`;
  `init_state` is consumed only inside that guard, and `:3126-3127` re-evaluates
  the current state the instant the controller callback sees a GRANT). The
  connection always holds authority (hw interface FORCE_REQUEST at startup) but
  the controller's flag starts FALSE and stays stale because `on_configure`
  re-registers the callbacks after that GRANT — so the branch is dormant until a
  *new* GRANT event arrives, at an unpredictable time. A bounce 3 → 1 is
  recorded as a failure, a window with no settled reading as `unverified` (not
  a failure), and a `settled` verdict also starts a hold watch (1 Hz, up to
  `estop_hold_watch_sec`) that publishes `…:released` if the robot leaves the
  settled state without this node commanding anything.
- evidence: every MoveStop request ends as one `RobotCommandResult` on
  `/rokey/robot/move_stop_result` (sent-failure, or the response with
  `success` and round-trip ms). The controller's `move_stop_cb` logs nothing,
  so this topic is what a field record can `ros2 topic echo`.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any

import rclpy
from diagnostic_msgs.msg import DiagnosticStatus
from geometry_msgs.msg import WrenchStamped
from onrobot_rg_msgs.srv import SetCommand
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from rokey_p2_interfaces.msg import RobotCommand, RobotCommandResult, RobotSnapshot
from rokey_p2_interfaces.srv import GripperCommand, MoveJoint, MoveLine
from sensor_msgs.msg import JointState
from std_srvs.srv import Trigger
from tf2_ros import Buffer, TransformListener

from rokey_p2_robot.dispatch import (
    CODE_CANCELLED,
    CODE_DSR_FAILED,
    CODE_INVALID_COMMAND,
    CODE_MOTION_IN_FLIGHT,
    CODE_NEVER_MOVED,
    CODE_NOT_CONNECTED,
    CODE_OK,
    CODE_STREAM_STALE,
    CODE_TIMED_OUT,
    CODE_UNVERIFIED,
    KIND_STOP,
    DriverResult,
    IncomingCommand,
    MotionSlot,
    MoveLineRequest,
    WorkspaceBox,
    handle_command,
    handle_estop,
    handle_move_joint,
    move_line_problem,
)
from rokey_p2_robot.dsr import (
    DEFAULT_STOP_MODE_ESTOP,
    DEFAULT_STOP_MODE_STOP,
    STOP_MODE_MAX,
    STOP_MODE_MIN,
    DsrDriver,
    NullDriver,
    bind_dsr_api,
)
from rokey_p2_robot.gripper import (
    GripperRequest,
    GripThresholds,
    handle_gripper_command,
)
from rokey_p2_robot.latest_tool import lookup_tool_xyzw
from rokey_p2_robot.motion_complete import (
    MotionState,
    MotionWatcher,
    StopWindow,
    needs_halt,
)
from rokey_p2_robot.onrobot import OnRobotGripper, OnRobotStatus
from rokey_p2_robot.posx import live_zyz_deg, to_posx
from rokey_p2_robot.snapshot import ObservationCache, SnapshotFields, take_snapshot
from rokey_p2_robot.topics import (
    COMMAND_QOS,
    COMMAND_RESULT_QOS,
    COMMAND_RESULT_TOPIC,
    COMMAND_TOPIC,
    EMERGENCY_STOP_SERVICE,
    GRIPPER_COMMAND_SERVICE,
    MOVE_JOINT_SERVICE,
    MOVE_LINE_SERVICE,
    MOVE_STOP_RESULT_TOPIC,
    ONROBOT_COMMAND_SERVICE,
    ONROBOT_STATUS_TOPIC,
    SNAPSHOT_QOS,
    SNAPSHOT_TOPIC,
    TOOL_FORCE_QOS,
    TOOL_FORCE_TOPIC,
    QosSpec,
    joint_states_topic,
)
from rokey_p2_robot.wrist import (
    joint_sample_problem,
    ordered_arm_joints,
    wrist_singularity_problem,
)

SNAPSHOT_PERIOD_SEC = 0.1
ONROBOT_CALL_TIMEOUT_S = 2.0
"""The vendor service answers as soon as it writes a register; this only
bounds a call that never returns."""
_MOVE_LINE_CODES = {
    MotionState.NEVER_MOVED: CODE_NEVER_MOVED,
    MotionState.TIMED_OUT: CODE_TIMED_OUT,
    MotionState.STREAM_STALE: CODE_STREAM_STALE,
}
MOVE_STOP_CONTROLLER = "dsr_controller2"
ESTOP_PRIMITIVE_SERVO_OFF = "servo_off"
ESTOP_PRIMITIVE_MOVE_STOP = "move_stop"
ESTOP_PRIMITIVES = (ESTOP_PRIMITIVE_SERVO_OFF, ESTOP_PRIMITIVE_MOVE_STOP)
# ServoOff.srv: STOP_TYPE_HOLD = 3 = STOP_TYPE_EMERGENCY — the value 한현준 verified on the
# real robot (servo_off 3 → get_robot_state 3 SAFE_OFF → set_robot_control 3 → STANDBY).
SERVO_OFF_STOP_TYPE_EMERGENCY = 3
# GetRobotState.srv / DRFC.py:54-69
ROBOT_STATE_NAMES = {
    0: "STATE_INITIALIZING",
    1: "STATE_STANDBY",
    2: "STATE_MOVING",
    3: "STATE_SAFE_OFF",
    4: "STATE_TEACHING",
    5: "STATE_SAFE_STOP",
    6: "STATE_EMERGENCY_STOP",
    7: "STATE_HOMMING",
    8: "STATE_RECOVERY",
    9: "STATE_SAFE_STOP2",
    10: "STATE_SAFE_OFF2",
    15: "STATE_NOT_READY",
}
# States in which the arm is not under motion after an estop; 3 is what servo_off(3) produced.
ESTOP_SETTLED_STATES = frozenset({3, 5, 6, 9, 10})
# Window/period are unmeasured guesses until the first real servo_off is timed (리뷰 E).
ESTOP_PROBE_WINDOW_SEC = 2.0
ESTOP_PROBE_PERIOD_SEC = 0.25
# After a `settled` verdict keep watching: the GRANT event that re-arms the servo
# (dsr_controller2.cpp:3126-3127 → :3078-3087) can come minutes later.
ESTOP_HOLD_WATCH_SEC = 600.0
ESTOP_HOLD_WATCH_PERIOD_SEC = 1.0


def qos_profile(spec: QosSpec) -> QoSProfile:
    return QoSProfile(
        reliability=getattr(QoSReliabilityPolicy, spec.reliability),
        history=getattr(QoSHistoryPolicy, spec.history),
        depth=spec.depth,
        durability=getattr(QoSDurabilityPolicy, spec.durability),
    )


def move_stop_service_name(robot_id: str) -> str:
    """`/dsr01/dsr_controller2/motion/move_stop` — the controller's `svc_prefix_ + "motion/move_stop"`."""

    return f"/{robot_id}/{MOVE_STOP_CONTROLLER}/motion/move_stop"


def servo_off_service_name(robot_id: str) -> str:
    """`/dsr01/dsr_controller2/system/servo_off` — `servo_off_cb` → `Drfl->servo_off((STOP_TYPE)stop_type)`."""

    return f"/{robot_id}/{MOVE_STOP_CONTROLLER}/system/servo_off"


def _import_move_stop_srv() -> Any | None:
    """`dsr_msgs2` ships with doosan-robot2; without it there is no stop path (see _bind_dsr)."""

    try:
        from dsr_msgs2.srv import MoveStop
    except ImportError:
        return None
    return MoveStop


def _import_servo_off_srv() -> Any | None:
    try:
        from dsr_msgs2.srv import ServoOff
    except ImportError:
        return None
    return ServoOff


def _import_get_robot_state_srv() -> Any | None:
    try:
        from dsr_msgs2.srv import GetRobotState
    except ImportError:
        return None
    return GetRobotState


def get_robot_state_service_name(robot_id: str) -> str:
    return f"/{robot_id}/{MOVE_STOP_CONTROLLER}/system/get_robot_state"


def _clamp_stop_mode(value: int, default: int) -> int:
    if STOP_MODE_MIN <= int(value) <= STOP_MODE_MAX:
        return int(value)
    return default


def _probe_id(record_id: str, attempt: int) -> str:
    return f"{record_id}:pre" if attempt == 0 else f"{record_id}:state{attempt}"


def estop_verdict(states: list[int]) -> str:
    """`settled` = the last reading is settled and nothing left it after the first settled one;
    `bounced` = settled once, then a non-settled reading followed; `unobserved` = never settled."""

    seen = False
    for state in states:
        if state in ESTOP_SETTLED_STATES:
            seen = True
        elif seen:
            return "bounced"
    return "settled" if seen and states and states[-1] in ESTOP_SETTLED_STATES else "unobserved"


class RobotControlNode(Node):
    def __init__(self) -> None:
        super().__init__("robot_control_node")
        self.declare_parameter("robot_id", "dsr01")
        self.declare_parameter("robot_model", "m0609")
        self.declare_parameter("gripper_modbus_port", "")
        self.declare_parameter("gripper_modbus_slave_id", 1)
        # Gripper judgment values. No defaults: `empty_hand_width_m` is a
        # measured property of this gripper with these fingers and it is not
        # one number — 09-08 logged 10.0, 10.2, 10.3 and 10.5 mm for an empty
        # close at the same force. A constant here would freeze a five-tick
        # spread into the line between "held" and "dropped"
        # (`gripper.py:GripThresholds`).
        self.declare_parameter("gripper_empty_hand_width_m", 0.0)
        self.declare_parameter("gripper_grip_margin_m", 0.0)
        self.declare_parameter("gripper_width_tolerance_m", 0.0)
        self.declare_parameter("stop_mode_estop", DEFAULT_STOP_MODE_ESTOP)
        self.declare_parameter("stop_mode_stop", DEFAULT_STOP_MODE_STOP)
        self.declare_parameter("move_stop_service", "")
        self.declare_parameter("estop_primitive", ESTOP_PRIMITIVE_MOVE_STOP)
        self.declare_parameter("estop_stop_type", SERVO_OFF_STOP_TYPE_EMERGENCY)
        self.declare_parameter("servo_off_service", "")
        self.declare_parameter("estop_probe_window_sec", ESTOP_PROBE_WINDOW_SEC)
        self.declare_parameter("estop_probe_period_sec", ESTOP_PROBE_PERIOD_SEC)
        self.declare_parameter("estop_hold_watch_sec", ESTOP_HOLD_WATCH_SEC)
        self.declare_parameter("estop_hold_watch_period_sec", ESTOP_HOLD_WATCH_PERIOD_SEC)
        # move_line lane. Every one of these is unset by default and the
        # service refuses while any is. They were measured on 09-08 (W3 runs),
        # and a measurement is still not a default: those numbers are one arm,
        # one day, one speed, and a value baked in here would decide whether
        # the arm is still moving on a rig nobody checked. Same rule as
        # `depth_scale` and `GripThresholds` — the composition root states them
        # or the feature does not run. The refusal message carries the figures
        # so whoever sets them is reading the measurement, not guessing.
        self.declare_parameter("base_frame", "")
        self.declare_parameter("move_line_settled_samples", 0)
        self.declare_parameter("move_line_max_gap_ms", 0.0)
        self.declare_parameter("move_line_start_budget_ms", 0.0)
        # Degrees here, radians inside the judgment. The W3 measurements are
        # written in degrees and an operator copies the number from that
        # document, so the one conversion lives next to the one read — not
        # spread across a contract where a wrong unit reads as a valid value.
        self.declare_parameter("move_line_max_displacement_deg", 0.0)
        # [x_min, x_max, y_min, y_max, z_min, z_max] in MILLIMETRES, the unit
        # `config/pick_and_place.yaml` already speaks (`workspace_bounds_mm`).
        # Empty refuses the service: on 09-08 a target past the arm's limits
        # made the controller switch its own servos off, and this gate was the
        # one that was not there.
        self.declare_parameter(
            "move_line_workspace_bounds_mm",
            [0.0] * 0,
            # `dynamic_typing` because the default is an EMPTY list, and rclpy
            # infers a parameter's type from its default: `Parameter(value=[])`
            # is `BYTE_ARRAY`. Six floats then fail the type check that runs
            # **after** declaration, inside `__init__` — so the node does not
            # start at all, by launch file or `--params-file` alike, and 550.0
            # cannot be a byte either way.
            #
            # The empty default is the point and stays: it is what makes the
            # service refuse until someone states the box. What was wrong was
            # the type it implied, not the value.
            #
            # Do not "fix" this by defaulting to `[0.0] * 6`. That types
            # cleanly and passes the six-number check with min == max on every
            # axis — a box that admits nothing, arriving as though it had been
            # configured.
            ParameterDescriptor(dynamic_typing=True),
        )
        # One number in millimetres, or nothing. The floor for the fixture that
        # is on the table today — a sponge mat, a jig, the bare surface — kept
        # apart from the reach envelope above because they change on different
        # schedules. Empty is "no fixture floor", which is what this node
        # enforced before the two were separated, so leaving it out changes
        # nothing. Same `dynamic_typing` reason as the bounds: an empty list
        # types as BYTE_ARRAY and a float would then be refused.
        self.declare_parameter(
            "move_line_surface_floor_mm",
            [0.0] * 0,
            ParameterDescriptor(dynamic_typing=True),
        )

        robot_id = str(self.get_parameter("robot_id").value)
        robot_model = str(self.get_parameter("robot_model").value)
        self._stop_mode_estop = _clamp_stop_mode(
            int(self.get_parameter("stop_mode_estop").value), DEFAULT_STOP_MODE_ESTOP
        )
        self._stop_mode_stop = _clamp_stop_mode(
            int(self.get_parameter("stop_mode_stop").value), DEFAULT_STOP_MODE_STOP
        )
        configured_service = str(self.get_parameter("move_stop_service").value).strip()
        self._move_stop_service = configured_service or move_stop_service_name(robot_id)
        primitive = str(self.get_parameter("estop_primitive").value).strip().lower()
        if primitive not in ESTOP_PRIMITIVES:
            self.get_logger().warn(
                f"estop_primitive {primitive!r} is not one of {ESTOP_PRIMITIVES}; using move_stop"
            )
            primitive = ESTOP_PRIMITIVE_MOVE_STOP
        self._estop_primitive = primitive
        self._estop_stop_type = _clamp_stop_mode(
            int(self.get_parameter("estop_stop_type").value), SERVO_OFF_STOP_TYPE_EMERGENCY
        )
        configured_servo_off = str(self.get_parameter("servo_off_service").value).strip()
        self._servo_off_service = configured_servo_off or servo_off_service_name(robot_id)
        self._probe_period = max(0.05, float(self.get_parameter("estop_probe_period_sec").value))
        window = max(self._probe_period, float(self.get_parameter("estop_probe_window_sec").value))
        self._probe_attempts = max(1, int(round(window / self._probe_period)))
        self._probe_runs: dict[str, dict[str, Any]] = {}
        self._hold_watch_sec = max(0.0, float(self.get_parameter("estop_hold_watch_sec").value))
        self._hold_watch_period = max(
            0.2, float(self.get_parameter("estop_hold_watch_period_sec").value)
        )
        self._hold_watch: dict[str, Any] | None = None

        self._slot = MotionSlot()
        self._cache = ObservationCache()
        self._dsr_node: Node | None = None
        self._driver: NullDriver | DsrDriver = NullDriver()
        self._move_stop_srv: Any | None = None
        self._move_stop_client: Any | None = None
        self._servo_off_srv: Any | None = None
        self._servo_off_client: Any | None = None
        self._state_srv: Any | None = None
        self._state_client: Any | None = None
        self._state_service = get_robot_state_service_name(robot_id)

        self._motion_group = MutuallyExclusiveCallbackGroup()
        self._estop_group = MutuallyExclusiveCallbackGroup()
        self._stop_group = MutuallyExclusiveCallbackGroup()
        self._client_group = MutuallyExclusiveCallbackGroup()
        self._timer_group = MutuallyExclusiveCallbackGroup()
        # move_line blocks its thread for the whole motion, so it gets its own
        # group and the joint samples it waits on get another. Sharing either
        # with the motion lane would make the watcher wait for the callback it
        # is watching.
        self._move_line_group = MutuallyExclusiveCallbackGroup()
        self._joint_group = MutuallyExclusiveCallbackGroup()
        # The gripper blocks its thread while it waits for `busy` to clear —
        # up to 8 s at 5 N — so it gets its own lane, and the status samples it
        # waits on arrive on another. Sharing either would make the wait block
        # the readings that end it.
        self._gripper_group = MutuallyExclusiveCallbackGroup()
        self._onrobot_group = MutuallyExclusiveCallbackGroup()
        self._onrobot_status = OnRobotStatus()
        self._joint_sample: tuple[tuple[float, ...], float] | None = None
        self._joint_lock = threading.Lock()
        self._tf = Buffer()
        self._tf_listener = TransformListener(self._tf, self)

        # motion lane: home / jog. `stop` messages are skipped here (see _on_command).
        self._command_sub = self.create_subscription(
            RobotCommand,
            COMMAND_TOPIC,
            self._on_command,
            qos_profile(COMMAND_QOS),
            callback_group=self._motion_group,
        )
        # stop lane: the same topic, only `stop`, in its own group so it does not
        # wait behind a blocking home/jog callback (P1대비-원인 §2, 최소 방향 ④).
        self._stop_sub = self.create_subscription(
            RobotCommand,
            COMMAND_TOPIC,
            self._on_stop_command,
            qos_profile(COMMAND_QOS),
            callback_group=self._stop_group,
        )
        self._result_pub = self.create_publisher(
            RobotCommandResult, COMMAND_RESULT_TOPIC, qos_profile(COMMAND_RESULT_QOS)
        )
        self._move_stop_pub = self.create_publisher(
            RobotCommandResult, MOVE_STOP_RESULT_TOPIC, qos_profile(COMMAND_RESULT_QOS)
        )
        self._snapshot_pub = self.create_publisher(
            RobotSnapshot, SNAPSHOT_TOPIC, qos_profile(SNAPSHOT_QOS)
        )
        self._estop_srv = self.create_service(
            Trigger,
            EMERGENCY_STOP_SERVICE,
            self._on_emergency_stop,
            callback_group=self._estop_group,
        )
        self._move_joint_srv = self.create_service(
            MoveJoint,
            MOVE_JOINT_SERVICE,
            self._on_move_joint,
            callback_group=self._motion_group,
        )
        self._tool_force_pub = self.create_publisher(
            WrenchStamped, TOOL_FORCE_TOPIC, qos_profile(TOOL_FORCE_QOS)
        )
        self._snapshot_timer = self.create_timer(
            SNAPSHOT_PERIOD_SEC, self._on_snapshot_timer, callback_group=self._timer_group
        )
        self._joint_sub = self.create_subscription(
            JointState,
            joint_states_topic(robot_id),
            self._on_joint_states,
            qos_profile(SNAPSHOT_QOS),
            callback_group=self._joint_group,
        )
        self._move_line_srv = self.create_service(
            MoveLine,
            MOVE_LINE_SERVICE,
            self._on_move_line,
            callback_group=self._move_line_group,
        )
        self._onrobot_sub = self.create_subscription(
            DiagnosticStatus,
            ONROBOT_STATUS_TOPIC,
            self._onrobot_status.remember,
            qos_profile(SNAPSHOT_QOS),
            callback_group=self._onrobot_group,
        )
        self._onrobot_client = self.create_client(
            SetCommand, ONROBOT_COMMAND_SERVICE, callback_group=self._client_group
        )
        self._onrobot_gripper = OnRobotGripper(send=self._send_onrobot, status=self._onrobot_status)
        self._gripper_srv = self.create_service(
            GripperCommand,
            GRIPPER_COMMAND_SERVICE,
            self._on_gripper_command,
            callback_group=self._gripper_group,
        )

        self._bind_move_stop_client()
        self._bind_servo_off_client()
        self._bind_state_client()
        self._bind_dsr(robot_id, robot_model)
        self._publish_snapshot(self._cache.current)

    def destroy_node(self) -> bool:
        dsr_node = self._dsr_node
        self._dsr_node = None
        result = super().destroy_node()
        if dsr_node is not None:
            dsr_node.destroy_node()
        return result

    def _bind_move_stop_client(self) -> None:
        self._move_stop_srv = _import_move_stop_srv()
        if self._move_stop_srv is None:
            # Without DSR_ROBOT2 this node is a NullDriver anyway (every command fails);
            # with DSR_ROBOT2 bound, _bind_dsr refuses to start (no stop path).
            self.get_logger().warn("dsr_msgs2.srv.MoveStop is not importable; no MoveStop client")
            return
        self._move_stop_client = self.create_client(
            self._move_stop_srv,
            self._move_stop_service,
            callback_group=self._client_group,
        )
        self.get_logger().info(
            f"MoveStop client on {self._move_stop_service} "
            f"(stop_mode estop={self._stop_mode_estop}, stop={self._stop_mode_stop})"
        )

    def _bind_servo_off_client(self) -> None:
        self._servo_off_srv = _import_servo_off_srv()
        if self._servo_off_srv is None:
            self.get_logger().warn("dsr_msgs2.srv.ServoOff is not importable; no ServoOff client")
            return
        self._servo_off_client = self.create_client(
            self._servo_off_srv,
            self._servo_off_service,
            callback_group=self._client_group,
        )
        self.get_logger().info(
            f"ServoOff client on {self._servo_off_service} "
            f"(estop_primitive={self._estop_primitive}, stop_type={self._estop_stop_type})"
        )

    def _bind_state_client(self) -> None:
        self._state_srv = _import_get_robot_state_srv()
        if self._state_srv is None:
            self.get_logger().warn(
                "dsr_msgs2.srv.GetRobotState is not importable; ServoOff cannot be verified by state"
            )
            return
        self._state_client = self.create_client(
            self._state_srv, self._state_service, callback_group=self._client_group
        )

    def _bind_dsr(self, robot_id: str, robot_model: str) -> None:
        self._dsr_node = rclpy.create_node("dsr_api", namespace=robot_id)
        api = bind_dsr_api(self._dsr_node, robot_id=robot_id, robot_model=robot_model)
        if api is None:
            self.get_logger().warn(
                "DSR_ROBOT2 is not importable; commands fail and snapshots stay disconnected"
            )
            if self._dsr_node is not None:
                self._dsr_node.destroy_node()
                self._dsr_node = None
            self._driver = NullDriver()
            return
        if self._move_stop_client is None:
            # No brake path (리뷰 09-07 12:2x): with the jog(0) fallback gone, a node that
            # can move the arm but cannot request MoveStop must not come up quietly.
            self.get_logger().fatal(
                "no stop path: DSR_ROBOT2 is bound but dsr_msgs2.srv.MoveStop is not; refusing to start"
            )
            raise RuntimeError("no stop path: dsr_msgs2.srv.MoveStop is not importable")
        estop = None
        if self._estop_primitive == ESTOP_PRIMITIVE_SERVO_OFF:
            if self._servo_off_client is None:
                self.get_logger().fatal(
                    "no estop path: estop_primitive=servo_off but dsr_msgs2.srv.ServoOff is not "
                    "importable; refusing to start"
                )
                raise RuntimeError("no estop path: dsr_msgs2.srv.ServoOff is not importable")
            estop = self._send_servo_off
        driver = DsrDriver(
            api,
            move_stop=self._send_move_stop,
            estop=estop,
            stop_mode_stop=self._stop_mode_stop,
            stop_mode_estop=self._stop_mode_estop,
        )
        prepared = driver.prepare()
        if prepared.success:
            # Says which of the two ways it became ready — the mode was set here,
            # or it was already set and the read-back confirmed it (09-10 7170).
            self.get_logger().info(f"DSR prepare: {prepared.detail}")
        else:
            self.get_logger().warn(f"DSR prepare failed: {prepared.detail}")
        self._driver = driver

    def _send_move_stop(self, stop_mode: int) -> DriverResult:
        """Fire `MoveStop` with `call_async`. Success means the request left, not that the arm stopped."""

        mode = int(stop_mode)
        record_id = f"move_stop:{mode}:{int(time.time() * 1000)}"
        client = self._move_stop_client
        srv = self._move_stop_srv
        if client is None or srv is None:
            return self._move_stop_failed(
                record_id, CODE_DSR_FAILED, "MoveStop client is not bound"
            )
        if not client.service_is_ready():
            return self._move_stop_failed(
                record_id, CODE_NOT_CONNECTED, f"{self._move_stop_service} has no server"
            )
        request = srv.Request()
        request.stop_mode = mode
        sent_at = time.monotonic()
        try:
            future = client.call_async(request)
        except Exception as error:  # noqa: BLE001 - reported to the caller
            return self._move_stop_failed(
                record_id, CODE_DSR_FAILED, f"MoveStop call_async failed: {error}"
            )
        future.add_done_callback(
            lambda done: self._on_move_stop_response(done, record_id, mode, sent_at)
        )
        detail = f"MoveStop(stop_mode={mode}) sent to {self._move_stop_service}"
        self.get_logger().warn(detail)
        return DriverResult(True, CODE_OK, detail)

    def _send_servo_off(self) -> DriverResult:
        """Emergency stop primitive: `ServoOff {stop_type}` with `call_async` — HOLD then servo off.

        Success means the request left. The robot's answer is `get_robot_state` == 3
        (STATE_SAFE_OFF); recovery is a person's `set_robot_control {robot_control: 3}`.
        """

        stop_type = int(self._estop_stop_type)
        record_id = f"servo_off:{stop_type}:{int(time.time() * 1000)}"
        client = self._servo_off_client
        srv = self._servo_off_srv
        if client is None or srv is None:
            return self._move_stop_failed(
                record_id, CODE_DSR_FAILED, "ServoOff client is not bound"
            )
        if not client.service_is_ready():
            return self._move_stop_failed(
                record_id, CODE_NOT_CONNECTED, f"{self._servo_off_service} has no server"
            )
        request = srv.Request()
        request.stop_type = stop_type
        sent_at = time.monotonic()
        self._probe_runs[record_id] = {"states": [], "ms": [], "sent_at": sent_at}
        # `pre`: the state just before the request — a robot already in SAFE_OFF proves nothing.
        self._probe_robot_state(record_id, 0, sent_at)
        try:
            future = client.call_async(request)
        except Exception as error:  # noqa: BLE001 - reported to the caller
            return self._move_stop_failed(
                record_id, CODE_DSR_FAILED, f"ServoOff call_async failed: {error}"
            )
        future.add_done_callback(
            lambda done: self._on_move_stop_response(done, record_id, stop_type, sent_at)
        )
        detail = f"ServoOff(stop_type={stop_type}) sent to {self._servo_off_service}"
        self.get_logger().warn(detail)
        return DriverResult(True, CODE_OK, detail)

    def _move_stop_failed(self, record_id: str, code: str, detail: str) -> DriverResult:
        self.get_logger().error(detail)
        self._publish_move_stop_result(record_id, False, code, detail)
        return DriverResult(False, code, detail)

    # rclpy caches severity per call site (file, line): one line that picks info/error by
    # condition raises ValueError('Logger severity cannot be changed between calls.') on the
    # second, different-severity call and kills the node. Killed this node at 16:11:52 on
    # 09-07 — the stop had gone out, the failure response came back, and logging it took the
    # error branch. Never select a logger method conditionally; branch the call itself.
    def _on_move_stop_response(
        self, future: Any, record_id: str, stop_mode: int, sent_at: float
    ) -> None:
        elapsed_ms = (time.monotonic() - sent_at) * 1000.0
        try:
            response = future.result()
        except Exception as error:  # noqa: BLE001 - recorded, nothing else can act on it
            detail = f"{record_id.split(':', 1)[0]}({stop_mode}) failed after {elapsed_ms:.1f} ms: {error}"
            self.get_logger().error(detail)
            self._publish_move_stop_result(record_id, False, CODE_DSR_FAILED, detail)
            return
        success = bool(getattr(response, "success", False))
        kind = record_id.split(":", 1)[0]
        service = self._servo_off_service if kind == "servo_off" else self._move_stop_service
        detail = (
            f"{kind}({stop_mode}) response success={success} "
            f"after {elapsed_ms:.1f} ms via {service}"
        )
        if kind == "servo_off":
            # servo_off_cb answers success=true unconditionally — the state is the verdict.
            detail += " (response is constant; see state probes)"
        if success:
            self.get_logger().info(detail)
        else:
            self.get_logger().error(detail)
        self._publish_move_stop_result(
            record_id, success, CODE_OK if success else CODE_DSR_FAILED, detail
        )
        if kind == "servo_off":
            self._probe_robot_state(record_id, 1, sent_at)

    def _probe_robot_state(self, record_id: str, attempt: int, sent_at: float) -> None:
        """`system/get_robot_state` around a ServoOff; attempt 0 is `pre`, 1..N the window."""

        probe_id = _probe_id(record_id, attempt)
        client = self._state_client
        srv = self._state_srv
        if client is None or srv is None or not client.service_is_ready():
            self._publish_move_stop_result(
                probe_id,
                False,
                CODE_UNVERIFIED,
                f"{self._state_service} unavailable; state unverified",
            )
            if attempt >= 1:
                self._publish_estop_verdict(record_id)
            return
        try:
            future = client.call_async(srv.Request())
        except Exception as error:  # noqa: BLE001 - recorded
            self._publish_move_stop_result(
                probe_id, False, CODE_UNVERIFIED, f"get_robot_state call_async failed: {error}"
            )
            if attempt >= 1:
                self._publish_estop_verdict(record_id)
            return
        future.add_done_callback(
            lambda done: self._on_state_probe(done, record_id, attempt, sent_at)
        )

    def _on_state_probe(self, future: Any, record_id: str, attempt: int, sent_at: float) -> None:
        probe_id = _probe_id(record_id, attempt)
        elapsed_ms = (time.monotonic() - sent_at) * 1000.0
        try:
            response = future.result()
            state = int(getattr(response, "robot_state", -1))
        except Exception as error:  # noqa: BLE001 - recorded
            self._publish_move_stop_result(
                probe_id, False, CODE_UNVERIFIED, f"get_robot_state failed: {error}"
            )
            state = -1
        else:
            name = ROBOT_STATE_NAMES.get(state, f"UNKNOWN({state})")
            settled = state in ESTOP_SETTLED_STATES
            when = "just before" if attempt == 0 else f"at +{elapsed_ms:.0f} ms after"
            detail = f"get_robot_state={state} ({name}) {when} servo_off"
            if settled or attempt == 0:
                self.get_logger().warn(detail)
            else:
                self.get_logger().error(detail)
            self._publish_move_stop_result(
                probe_id, settled, CODE_OK if settled else CODE_UNVERIFIED, detail
            )
        if attempt == 0:
            run = self._probe_runs.get(record_id)
            if run is not None:
                run["pre"] = state
            return
        run = self._probe_runs.get(record_id)
        if run is not None:
            run["states"].append(state)
            run["ms"].append(round(elapsed_ms))
        # Never stop at the first settled reading: the driver may re-arm the servo
        # (dsr_controller2.cpp:3078-3086) and 3 → 1 would go unseen. Read the whole window.
        if attempt >= self._probe_attempts:
            self._publish_estop_verdict(record_id)
            return
        timer_box: dict[str, Any] = {}

        def fire() -> None:
            timer = timer_box.pop("timer", None)
            if timer is not None:
                timer.cancel()
                self.destroy_timer(timer)
            self._probe_robot_state(record_id, attempt + 1, sent_at)

        timer_box["timer"] = self.create_timer(
            self._probe_period, fire, callback_group=self._client_group
        )

    def _publish_estop_verdict(self, record_id: str) -> None:
        """One record per ServoOff: stayed settled / bounced / unobserved — from the whole window."""

        run = self._probe_runs.pop(record_id, None)
        if run is None:
            return
        states: list[int] = run["states"]
        pre = run.get("pre")
        verdict = estop_verdict(states)
        first_ms = next(
            (ms for st, ms in zip(states, run["ms"], strict=False) if st in ESTOP_SETTLED_STATES),
            None,
        )
        last = states[-1] if states else None
        detail = (
            f"servo_off verdict={verdict} pre={pre} states={states} ms={run['ms']} "
            f"first_settled_ms={first_ms} last={last}"
            + (f" ({ROBOT_STATE_NAMES.get(last, 'UNKNOWN')})" if last is not None else "")
        )
        if verdict == "bounced":
            detail += " — left the settled state again; driver auto servo-on? (dsr_controller2.cpp:3078-3086)"
        code = (
            CODE_OK
            if verdict == "settled"
            else (CODE_DSR_FAILED if verdict == "bounced" else CODE_UNVERIFIED)
        )
        if verdict == "settled":
            self.get_logger().warn(detail)
        else:
            self.get_logger().error(detail)
        self._publish_move_stop_result(f"{record_id}:verdict", verdict == "settled", code, detail)
        if verdict == "settled":
            self._start_hold_watch(record_id, run["sent_at"])

    def _start_hold_watch(self, record_id: str, sent_at: float) -> None:
        """1 Hz `get_robot_state` after a settled servo_off; `…:released` if it leaves SAFE_OFF."""

        self._stop_hold_watch()
        if self._hold_watch_sec <= 0.0:
            return
        watch: dict[str, Any] = {"record_id": record_id, "sent_at": sent_at, "timer": None}
        self._hold_watch = watch

        def tick() -> None:
            if self._hold_watch is not watch:
                return
            elapsed = time.monotonic() - sent_at
            client = self._state_client
            srv = self._state_srv
            if client is None or srv is None or not client.service_is_ready():
                self._publish_move_stop_result(
                    f"{record_id}:watch_ended",
                    False,
                    CODE_UNVERIFIED,
                    f"hold watch lost {self._state_service} at +{elapsed:.0f} s",
                )
                self._stop_hold_watch()
                return
            if elapsed > self._hold_watch_sec:
                self._publish_move_stop_result(
                    f"{record_id}:watch_ended",
                    True,
                    CODE_OK,
                    f"still settled after {elapsed:.0f} s; hold watch ended",
                )
                self._stop_hold_watch()
                return
            try:
                future = client.call_async(srv.Request())
            except Exception as error:  # noqa: BLE001 - recorded
                self._publish_move_stop_result(
                    f"{record_id}:watch_ended",
                    False,
                    CODE_UNVERIFIED,
                    f"hold watch failed: {error}",
                )
                self._stop_hold_watch()
                return
            future.add_done_callback(lambda done: self._on_hold_watch(done, watch))

        watch["timer"] = self.create_timer(
            self._hold_watch_period, tick, callback_group=self._client_group
        )

    def _on_hold_watch(self, future: Any, watch: dict[str, Any]) -> None:
        if self._hold_watch is not watch:
            return
        try:
            state = int(getattr(future.result(), "robot_state", -1))
        except Exception:  # noqa: BLE001 - next tick retries
            return
        if state in ESTOP_SETTLED_STATES or state < 0:
            return
        elapsed = time.monotonic() - watch["sent_at"]
        name = ROBOT_STATE_NAMES.get(state, f"UNKNOWN({state})")
        detail = (
            f"servo_off RELEASED: get_robot_state={state} ({name}) at +{elapsed:.0f} s — this node "
            "commanded nothing; pendant recovery or driver auto servo-on on a new GRANT event "
            "(dsr_controller2.cpp:3126-3127 → :3078-3087)"
        )
        self.get_logger().error(detail)
        self._publish_move_stop_result(
            f"{watch['record_id']}:released", False, CODE_DSR_FAILED, detail
        )
        self._stop_hold_watch()

    def _stop_hold_watch(self) -> None:
        watch = self._hold_watch
        self._hold_watch = None
        if watch is None:
            return
        timer = watch.get("timer")
        if timer is not None:
            timer.cancel()
            self.destroy_timer(timer)

    def _publish_move_stop_result(
        self, record_id: str, success: bool, code: str, detail: str
    ) -> None:
        message = RobotCommandResult()
        message.command_id = record_id
        message.success = success
        message.code = code
        message.detail = detail[:1_000]
        message.completed_at = self.get_clock().now().to_msg()
        self._move_stop_pub.publish(message)

    def _on_command(self, message: RobotCommand) -> None:
        if str(message.kind) == KIND_STOP:
            return  # stop lane (_on_stop_command) executes it without waiting here
        outcome = handle_command(_incoming(message), self._slot, self._driver)
        self._publish_result(outcome.command_id, outcome.success, outcome.code, outcome.detail)

    def _on_stop_command(self, message: RobotCommand) -> None:
        if str(message.kind) != KIND_STOP:
            return  # home / jog belong to the motion lane
        outcome = handle_command(_incoming(message), self._slot, self._driver)
        self._publish_result(outcome.command_id, outcome.success, outcome.code, outcome.detail)

    # -- move_line lane ------------------------------------------------------

    def _on_joint_states(self, msg: JointState) -> None:
        """Keep six named arm joints in canonical order.

        ``JointState`` binds each position to ``name``. Treating array index 4
        as J5 without checking names can approve a singular wrist from the
        wrong joint. An unusable sample is not cached; the existing one then
        becomes stale and the pre-send gate closes.
        """

        ordered = ordered_arm_joints(
            tuple(str(name) for name in msg.name),
            tuple(float(value) for value in msg.position),
        )
        if isinstance(ordered, str):
            return
        with self._joint_lock:
            self._joint_sample = (ordered, time.monotonic())

    def _move_line_window(self) -> tuple[StopWindow, float, WorkspaceBox] | str:
        """The three unset-by-default numbers, or why the service is closed."""

        settled = int(self.get_parameter("move_line_settled_samples").value)
        gap_ms = float(self.get_parameter("move_line_max_gap_ms").value)
        budget_ms = float(self.get_parameter("move_line_start_budget_ms").value)
        displacement_deg = float(self.get_parameter("move_line_max_displacement_deg").value)
        bounds_mm = list(self.get_parameter("move_line_workspace_bounds_mm").value or [])
        missing = [
            name
            for name, value in (
                ("move_line_settled_samples", settled),
                ("move_line_max_gap_ms", gap_ms),
                ("move_line_start_budget_ms", budget_ms),
                ("move_line_max_displacement_deg", displacement_deg),
            )
            if value <= 0
        ]
        if missing:
            # The refusal has to say where the numbers come from: this message
            # is the only thing the person setting them actually reads. Its
            # first version described the measurement as still outstanding, and
            # stayed that way after 09-08 measured it — sending the reader to
            # look for something that already existed.
            return (
                f"{', '.join(missing)} unset; move_line has no defaults for these. "
                "Measured 2026-09-08 — inbox/주제/마스터PC-작업기록/"
                "2026-09-08_1413_W3-모션4회-정지시험-감속-Δ실측.md, and the full table "
                "is in StopWindow's docstring: T_stop 58 ms at a 2e-4°/sample "
                "threshold, stationary floor 0.000148°, 0.379°/s motion travels "
                "0.0225° per 100 ms, sample gaps while MOVING 9.99 median / 18.23 max "
                "ms (the 13.3 ms figure is from a parked arm and is the wrong one for "
                "this parameter). Those are one arm on one day, not defaults"
            )
        if len(bounds_mm) != 6:
            return (
                "move_line_workspace_bounds_mm must be six numbers "
                "[x_min, x_max, y_min, y_max, z_min, z_max] in millimetres; "
                f"got {len(bounds_mm)}. There is no default — a box guessed here "
                "would be a reachable volume nobody measured"
            )
        # Unset (0 length) means no fixture floor: only the reach envelope
        # applies, which is what this node did before the two were separated.
        floor_mm = list(self.get_parameter("move_line_surface_floor_mm").value or [])
        if len(floor_mm) > 1:
            return (
                "move_line_surface_floor_mm takes one number (millimetres) or nothing; "
                f"got {len(floor_mm)}. It is the floor for the fixture on the table "
                "today, not a second reach envelope"
            )
        try:
            workspace = WorkspaceBox(
                min_m=(bounds_mm[0] / 1000.0, bounds_mm[2] / 1000.0, bounds_mm[4] / 1000.0),
                max_m=(bounds_mm[1] / 1000.0, bounds_mm[3] / 1000.0, bounds_mm[5] / 1000.0),
                surface_floor_m=(floor_mm[0] / 1000.0 if floor_mm else None),
            )
        except ValueError as error:
            return f"move_line_workspace_bounds_mm is unusable: {error}"
        return (
            StopWindow(
                settled_samples=settled,
                max_gap_s=gap_ms / 1000.0,
                max_displacement=math.radians(displacement_deg),
            ),
            budget_ms / 1000.0,
            workspace,
        )

    def _on_move_line(
        self, request: MoveLine.Request, response: MoveLine.Response
    ) -> MoveLine.Response:
        """Straight-line move to a base-frame pose, answered when the arm stops.

        The gates run before anything is sent, and each refuses rather than
        repairs: a frame that is not the base frame, an unstamped target, a
        speed outside the band, a missing timeout. Repairing any of them would
        move the arm somewhere the caller did not ask for.

        **`success=true` means the arm stopped moving**, judged from
        `/dsr01/joint_states` (ADR 0005 W3). It is never the `amovel` call
        returning: that returns before the motion starts, and treating it as
        completion is #479 rebuilt.
        """

        del response
        try:
            window = self._move_line_window()
            if isinstance(window, str):
                return self._move_line_fail(CODE_INVALID_COMMAND, window)
            stop_window, start_budget_s, workspace = window

            parsed = MoveLineRequest(
                frame_id=str(request.target.header.frame_id),
                stamp_sec=int(request.target.header.stamp.sec),
                stamp_nanosec=int(request.target.header.stamp.nanosec),
                position_m=(
                    float(request.target.pose.position.x),
                    float(request.target.pose.position.y),
                    float(request.target.pose.position.z),
                ),
                orientation_xyzw=(
                    float(request.target.pose.orientation.x),
                    float(request.target.pose.orientation.y),
                    float(request.target.pose.orientation.z),
                    float(request.target.pose.orientation.w),
                ),
                speed_ratio=float(request.speed_ratio),
                accel_ratio=float(request.accel_ratio),
                timeout_ms=int(request.timeout_ms),
                has_surface_floor=bool(request.has_surface_floor),
                surface_floor_m=float(request.surface_floor_m),
            )
            problem = move_line_problem(
                parsed,
                base_frame=str(self.get_parameter("base_frame").value),
                workspace=workspace,
            )
            if problem is not None:
                return self._move_line_fail(CODE_INVALID_COMMAND, problem)

            if not self._driver.is_ready():
                return self._move_line_fail(CODE_NOT_CONNECTED, "DSR is not connected")
            if not self._slot.acquire():
                # The same slot home/jog take. A move_line running beside a web jog
                # is two motions on one arm, and the web plane cannot see this lane.
                return self._move_line_fail(
                    CODE_MOTION_IN_FLIGHT, "another motion is already in flight"
                )
            try:
                return self._run_move_line(parsed, stop_window, start_budget_s)
            finally:
                self._slot.release()
        except Exception as error:  # noqa: BLE001 - a missing reply hangs the caller
            self.get_logger().error(f"move_line raised: {error}")
            return self._move_line_fail(CODE_DSR_FAILED, f"move_line raised: {error}")

    def _live_zyz_deg(self) -> tuple[float, float, float] | None:
        """Vendor posx Euler, else latest tool0 through the same ZYZ function."""

        vendor = self._driver.read_tcp_zyz_deg()
        tool = (
            None
            if vendor is not None
            else lookup_tool_xyzw(
                self._tf,
                base_frame=str(self.get_parameter("base_frame").value),
                stamp=rclpy.time.Time(),
                timeout=rclpy.duration.Duration(seconds=0.1),
            )
        )
        return live_zyz_deg(vendor, tool)

    def _run_move_line(
        self, parsed: MoveLineRequest, window: StopWindow, start_budget_s: float
    ) -> MoveLine.Response:
        try:
            posx = to_posx(
                parsed.position_m,
                parsed.orientation_xyzw,
                self._live_zyz_deg(),
            )
        except ValueError as error:
            return self._move_line_fail(CODE_INVALID_COMMAND, f"pose is not usable: {error}")

        with self._joint_lock:
            sample = self._joint_sample
        freshness = joint_sample_problem(
            sample,
            now=time.monotonic(),
            max_age_s=window.max_gap_s,
        )
        if freshness is not None:
            return self._move_line_fail(CODE_STREAM_STALE, freshness)
        joints = sample[0] if sample is not None else None
        singular = wrist_singularity_problem(joints)
        if singular is not None:
            # Current J5 only (no DH for the target). Do not flatten the
            # grasp quaternion into a vertical world drop — that inverts
            # DESCEND. The use case retreats along tool −Z after a failed
            # DESCEND; in-flight loss of judgment is ``_abandon`` (MoveStop).
            return self._move_line_fail(CODE_INVALID_COMMAND, singular)

        sent = self._driver.send_move_line(
            posx, parsed.speed_ratio, parsed.accel_ratio, joints_rad=joints
        )
        if not sent.success:
            return self._move_line_fail(sent.code or CODE_DSR_FAILED, sent.detail)

        watcher = MotionWatcher(
            window=window,
            start_budget_s=start_budget_s,
            timeout_s=parsed.timeout_ms / 1000.0,
        )
        seen: tuple[tuple[float, ...], float] | None = None
        deadline = time.monotonic() + parsed.timeout_ms / 1000.0 + start_budget_s
        while not watcher.finished and time.monotonic() < deadline:
            if self._driver.cancelled():
                # `stop` arrived on its own group and already sent MoveStop. The
                # arm is being halted by that lane; this one only reports it,
                # and reporting it as an arrival would be a lie about where the
                # arm ended up.
                return self._move_line_fail(CODE_CANCELLED, "stop arrived during move_line")
            with self._joint_lock:
                sample = self._joint_sample
            if sample is not None and sample is not seen:
                seen = sample
                watcher.observe(sample[0], sample[1])
            else:
                time.sleep(0.002)
        if not watcher.finished:
            return self._abandon(
                CODE_TIMED_OUT, "no joint_states verdict within the request budget"
            )
        if watcher.state is not MotionState.SETTLED:
            code = _MOVE_LINE_CODES[watcher.state]
            # `needs_halt` owns which endings leave the arm running; NEVER_MOVED
            # is the one that does not, and it is decided there rather than here
            # so a new state cannot slip past as "no halt needed".
            if needs_halt(watcher.state):
                return self._abandon(code, watcher.detail)
            return self._move_line_fail(code, watcher.detail)

        answer = MoveLine.Response()
        answer.success = True
        answer.code = CODE_OK
        answer.message = watcher.detail
        # The instant the judgment fired, not now. Stamping this with the reply
        # time would make it W1 wearing W3's name.
        settled_ns = self.get_clock().now().nanoseconds
        answer.completed_at.sec = settled_ns // 1_000_000_000
        answer.completed_at.nanosec = settled_ns % 1_000_000_000
        return answer

    def _abandon(self, code: str, message: str) -> MoveLine.Response:
        """End a move that is still running, and **stop the arm before answering**.

        `amovel` has gone out and the arm is travelling to the target. Every
        ending here — the stream went quiet, the budget ran out, no verdict
        arrived — means we stopped being able to judge, not that the motion
        stopped. Returning `success=false` and releasing the slot without
        sending MoveStop leaves an arm in motion that nobody is watching and
        nobody is halting.

        This is the second time today the same sentence was true of this
        service: the `_cancel` race said "the operator pressed stop and the arm
        is moving", and this one says "the observation ended and the arm is
        moving" (작전 09-08 review of #510).

        The halt leads the reply. ADR 0005 keeps stop failure as its own
        branch, because "the stop did not go out" and "the move did not finish"
        are different things to be told — `jog` and `send_move_line` word it
        the same way.
        """

        halt = self._driver.stop()
        if not halt.success:
            return self._move_line_fail(
                CODE_DSR_FAILED,
                f"{message}; and the halt failed: {halt.detail}",
            )
        return self._move_line_fail(code, f"{message}; the arm was halted")

    def _move_line_fail(self, code: str, message: str) -> MoveLine.Response:
        """Every refusal carries a code and a reason, and `completed_at` stays 0."""

        answer = MoveLine.Response()
        answer.success = False
        answer.code = code
        answer.message = message
        return answer

    # -- gripper lane --------------------------------------------------------

    def _send_onrobot(self, command: str) -> bool:
        """One vendor command. **Accepted, not done.**

        `/onrobot/sendCommand` answers as soon as it has written the register —
        it answers `success=True` even where our status patch is missing, which
        is why a deployment without that patch looks like it is working
        (#432 §2-f-1). Waiting for `busy` to clear is
        `handle_gripper_command`'s, and it happens above this line.
        """

        if not self._onrobot_client.service_is_ready():
            return False
        request = SetCommand.Request()
        request.command = command
        future = self._onrobot_client.call_async(request)
        deadline = time.monotonic() + ONROBOT_CALL_TIMEOUT_S
        while not future.done() and time.monotonic() < deadline:
            time.sleep(0.005)
        response = future.result() if future.done() else None
        return bool(response is not None and response.success)

    def _grip_thresholds(self) -> GripThresholds | str:
        """The measured widths, or why the service is closed without them."""

        empty = float(self.get_parameter("gripper_empty_hand_width_m").value)
        margin = float(self.get_parameter("gripper_grip_margin_m").value)
        missing = [
            name
            for name, value in (
                ("gripper_empty_hand_width_m", empty),
                ("gripper_grip_margin_m", margin),
            )
            if value <= 0.0
        ]
        if missing:
            return (
                f"{', '.join(missing)} unset; the grip judgment has no defaults. "
                "An empty close measured 10.0, 10.2, 10.3 and 10.5 mm on 09-08 at "
                "one force — a five-tick spread, not a constant — and the margin "
                "above it was never measured at all"
            )
        return GripThresholds(empty_hand_width_m=empty, margin_m=margin)

    def _on_gripper_command(
        self, request: GripperCommand.Request, response: GripperCommand.Response
    ) -> GripperCommand.Response:
        """Open or close, and report what was observed — not what was sent.

        The judgment is `handle_gripper_command`'s and stays there: it has been
        in the tree since #432 with **no caller outside tests**, because there
        was no hardware implementation and no server. This is the server.
        """

        del response
        try:
            thresholds = self._grip_thresholds()
            if isinstance(thresholds, str):
                return self._gripper_refusal(thresholds)

            tolerance = float(self.get_parameter("gripper_width_tolerance_m").value)
            outcome = handle_gripper_command(
                GripperRequest(
                    mode=str(request.mode),
                    width_m=float(request.width_m),
                    force_n=float(request.force_n),
                ),
                self._onrobot_gripper,
                thresholds=thresholds,
                # Unset means nobody judges: the reply carries both widths and no
                # verdict, and the screen shows the subtraction (#548).
                width_tolerance_m=tolerance if tolerance > 0.0 else None,
            )

            answer = GripperCommand.Response()
            answer.success = outcome.success
            answer.planned_width_m = outcome.planned_width_m
            answer.has_measured_width = outcome.has_measured_width
            answer.final_width_m = outcome.final_width_m
            answer.grip_detected = outcome.grip_detected
            answer.has_width_verdict = outcome.width_matches is not None
            answer.width_matches = bool(outcome.width_matches)
            return answer
        except Exception as error:  # noqa: BLE001 - a missing reply hangs the caller
            self.get_logger().error(f"gripper_command raised: {error}")
            return self._gripper_refusal(f"gripper_command raised: {error}")

    def _gripper_refusal(self, message: str) -> GripperCommand.Response:
        """Refuse with every judgment ungated, so nothing reads as established."""

        answer = GripperCommand.Response()
        answer.success = False
        answer.has_measured_width = False
        answer.has_width_verdict = False
        self.get_logger().warn(message, throttle_duration_sec=10.0)
        return answer

    def _on_emergency_stop(
        self, request: Trigger.Request, response: Trigger.Response
    ) -> Trigger.Response:
        del request, response
        try:
            result = handle_estop(self._driver)
        except Exception as error:  # noqa: BLE001 - a missing reply hangs the caller
            self.get_logger().error(f"emergency_stop raised: {error}")
            answer = Trigger.Response()
            answer.success = False
            answer.message = f"emergency_stop raised: {error}"
            return answer
        answer = Trigger.Response()
        answer.success = result.success
        answer.message = result.detail or result.code
        if not answer.success:
            self.get_logger().error(answer.message)
        return answer

    def _on_move_joint(
        self, request: MoveJoint.Request, response: MoveJoint.Response
    ) -> MoveJoint.Response:
        outcome = handle_move_joint(
            target_deg=list(request.target_deg),
            speed_ratio=float(request.speed_ratio),
            accel_ratio=float(request.accel_ratio),
            timeout_ms=int(request.timeout_ms),
            slot=self._slot,
            driver=self._driver,
        )
        response.success = outcome.success
        response.code = outcome.code
        response.message = outcome.detail
        response.completed_at = self.get_clock().now().to_msg()
        return response

    def _on_snapshot_timer(self) -> None:
        observation = self._driver.observe()
        now = self.get_clock().now().to_msg()
        if observation is not None:
            # ROS clock: same axis as Image.header.stamp / ExecuteMotionStage.stamp.
            observed_at = (int(now.sec), int(now.nanosec))
            if observed_at != (0, 0):
                snapshot = take_snapshot(
                    self._cache,
                    observation,
                    observed_at=observed_at,
                )
                if snapshot is not None:
                    self._publish_snapshot(snapshot)

        self._publish_tool_force(now)

    def _publish_tool_force(self, stamp: Any) -> None:
        force = self._driver.read_tool_force(ref=1)
        if force is None:
            return
        msg = WrenchStamped()
        msg.header.stamp = stamp
        msg.header.frame_id = "tool0"
        msg.wrench.force.x = float(force[0])
        msg.wrench.force.y = float(force[1])
        msg.wrench.force.z = float(force[2])
        msg.wrench.torque.x = float(force[3])
        msg.wrench.torque.y = float(force[4])
        msg.wrench.torque.z = float(force[5])
        self._tool_force_pub.publish(msg)

    def _publish_result(self, command_id: str, success: bool, code: str, detail: str) -> None:
        message = RobotCommandResult()
        message.command_id = command_id
        message.success = success
        message.code = code
        message.detail = detail[:1_000]
        now = self.get_clock().now().to_msg()
        message.completed_at = now
        self._result_pub.publish(message)

    def _publish_snapshot(self, snapshot: SnapshotFields) -> None:
        message = RobotSnapshot()
        message.link = snapshot.link
        message.motion = snapshot.motion
        message.has_robot_state = snapshot.has_robot_state
        if snapshot.has_robot_state and snapshot.robot_state is not None:
            message.robot_state = snapshot.robot_state
        message.has_tcp = snapshot.has_tcp
        if snapshot.has_tcp and snapshot.tcp_mm_deg is not None:
            message.tcp_mm_deg = list(snapshot.tcp_mm_deg)
        message.has_joints = snapshot.has_joints
        if snapshot.has_joints and snapshot.joints_deg is not None:
            message.joints_deg = list(snapshot.joints_deg)
        if snapshot.observed_at is None:
            message.observed_at.sec = 0
            message.observed_at.nanosec = 0
        else:
            message.observed_at.sec = snapshot.observed_at[0]
            message.observed_at.nanosec = snapshot.observed_at[1]
        message.revision = snapshot.revision
        message.detail = snapshot.detail[:1_000]
        self._snapshot_pub.publish(message)


def _incoming(message: RobotCommand) -> IncomingCommand:
    return IncomingCommand(
        command_id=str(message.command_id),
        kind=str(message.kind),
        axis=str(message.axis),
        distance=float(message.distance),
        speed_ratio=float(message.speed_ratio),
    )


def main() -> None:
    rclpy.init()
    try:
        node = RobotControlNode()
    except Exception:
        rclpy.shutdown()
        raise
    # One thread per MutuallyExclusive group, which is what the existing
    # invariant test pins — a group short of a thread waits for one, and that
    # is the starvation the lane split exists to prevent. `move_line` holds
    # its thread for the whole motion; the gripper holds its thread until
    # `busy` clears (up to 8 s at 5 N). The joint and `/onrobot/status`
    # samples those waits read arrive on the matching extra lanes.
    executor = MultiThreadedExecutor(num_threads=9)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        executor.remove_node(node)
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
