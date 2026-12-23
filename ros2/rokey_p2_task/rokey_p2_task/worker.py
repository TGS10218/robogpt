"""`ExecuteMotionStage` server. Names MoveLine. Not imported by `src/rokey_p2/`."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from rokey_p2_interfaces.msg import RobotSnapshot
from rokey_p2_interfaces.srv import ExecuteMotionStage, MoveLine
from rokey_p2_robot.tcp_handeye import (
    CAMERA_FRAME,
    FrozenPosx,
    PosxHistory,
    camera_pose_to_base,
    freeze_capture_posx,
    load_gripper_from_camera,
    tcp_orientation_xyzw,
)
from rokey_p2_robot.topics import SNAPSHOT_QOS, SNAPSHOT_TOPIC

from rokey_p2_task.grasp_path import derive_pick_pose
from rokey_p2_task.place_config import read_place
from rokey_p2_task.poses import PLACE_STAGES, shortest_parallel_orientation
from rokey_p2_task.stage_limits import ratios_for_stage
from rokey_p2_task.tool_frame_approach import keep_grasp_orientation
from rokey_p2_task.topics import (
    BASE_FRAME,
    EXECUTE_MOTION_STAGE_SERVICE,
    MOVE_LINE_SERVICE,
)

# Snapshot `tcp_mm_deg` is vendor get_current_posx. Camera→base uses
# `PosxHistory.nearest` on `RobotSnapshot.observed_at` (ROS time, same axis
# as `Image.header.stamp`). A gap above 1 s is refused. `FrozenPosx` then
# holds that six-tuple for later stages of the same observation (ADR 0004).
# The parallel-jaw ±180° twin still reads live posx (the wrist now).


def _qos_profile(spec: Any) -> QoSProfile:
    return QoSProfile(
        reliability=getattr(QoSReliabilityPolicy, spec.reliability),
        history=getattr(QoSHistoryPolicy, spec.history),
        depth=spec.depth,
        durability=getattr(QoSDurabilityPolicy, spec.durability),
    )


def _preclose_clears_object(*, measured_m: float, object_width_m: float) -> None:
    """Refuse DESCEND when the pads are not wider than the object (audit F4)."""

    if not math.isfinite(measured_m) or not math.isfinite(object_width_m):
        raise ValueError("pre-close widths must be finite")
    if measured_m < object_width_m:
        raise ValueError(
            f"pre-close measured {measured_m * 1000:.1f} mm is narrower than "
            f"the object {object_width_m * 1000:.1f} mm"
        )


def _verify_after_lift(observed: object | None) -> None:
    """Missing after-lift observation is a skip, not a crash (audit F7)."""

    if observed is None:
        return
    width = getattr(observed, "width_m", None)
    grip = getattr(observed, "grip_detected", None)
    if width is None and grip is None:
        return


class PickAndPlaceWorker(Node):
    def __init__(self) -> None:
        super().__init__("pick_and_place_worker")
        group = ReentrantCallbackGroup()
        self._handeye = None
        self._handeye_error = self._load_handeye()
        self._pnp_yaml = self._declare_pnp_yaml()
        self._frozen_posx = FrozenPosx()
        self._posx_history = PosxHistory()
        self._live_posx: tuple[float, float, float, float, float, float] | None = None
        self.create_subscription(
            RobotSnapshot,
            SNAPSHOT_TOPIC,
            self._on_snapshot,
            _qos_profile(SNAPSHOT_QOS),
            callback_group=group,
        )
        self._move = self.create_client(MoveLine, MOVE_LINE_SERVICE, callback_group=group)
        self.create_service(
            ExecuteMotionStage,
            EXECUTE_MOTION_STAGE_SERVICE,
            self._on_execute,
            callback_group=group,
        )

    def _load_handeye(self) -> str | None:
        self.declare_parameter("handeye_yaml", "")
        raw = str(self.get_parameter("handeye_yaml").value or "").strip()
        if not raw:
            return "handeye_yaml is empty; camera→base has no T_tcp←camera"
        path = Path(raw)
        try:
            self._handeye = load_gripper_from_camera(path)
        except (OSError, ValueError) as error:
            return f"hand-eye YAML {path}: {error}"
        return None

    def _declare_pnp_yaml(self) -> Path | None:
        """The overlay web-api already reads (`config/local/pick_and_place.local.yaml`).

        `ExecuteMotionStage.srv` carries no place fields and the web plane must
        not send coordinates the operator did not choose, so the release point
        is read here from the same file. Read per request, so moving the plate
        is an edit, not a worker restart. Empty means grasp-only.
        """

        self.declare_parameter("pnp_yaml", "")
        raw = str(self.get_parameter("pnp_yaml").value or "").strip()
        return Path(raw) if raw else None

    def _on_snapshot(self, message: RobotSnapshot) -> None:
        if not bool(message.has_tcp):
            self._live_posx = None
            return
        values = tuple(float(item) for item in message.tcp_mm_deg)
        if len(values) != 6 or not all(math.isfinite(item) for item in values):
            self._live_posx = None
            return
        tcp = (
            values[0],
            values[1],
            values[2],
            values[3],
            values[4],
            values[5],
        )
        self._live_posx = tcp
        observed = getattr(message, "observed_at", None)
        if observed is None:
            return
        try:
            sec = int(observed.sec)
            nsec = int(observed.nanosec)
        except (AttributeError, TypeError, ValueError):
            return
        if sec != 0 or nsec != 0:
            self._posx_history.put((sec, nsec), tcp)

    def _on_execute(
        self, request: ExecuteMotionStage.Request, response: ExecuteMotionStage.Response
    ) -> ExecuteMotionStage.Response:
        del response
        answer = ExecuteMotionStage.Response()
        if request.stamp.sec == 0 and request.stamp.nanosec == 0:
            answer.success = False
            answer.message = "pose has no stamp; cannot freeze the TCP that belongs with it"
            return answer
        if request.timeout_ms == 0:
            answer.success = False
            answer.message = "timeout_ms 0 is refused; there is no server default"
            return answer
        if not self._move.service_is_ready():
            answer.success = False
            answer.message = f"{MOVE_LINE_SERVICE} is not up"
            return answer

        position_in = (
            float(request.pose.position.x),
            float(request.pose.position.y),
            float(request.pose.position.z),
        )
        orientation_in = (
            float(request.pose.orientation.x),
            float(request.pose.orientation.y),
            float(request.pose.orientation.z),
            float(request.pose.orientation.w),
        )
        try:
            capture_posx = None
            if str(request.frame_id) == BASE_FRAME:
                base_position, base_orientation = position_in, orientation_in
            elif str(request.frame_id) == CAMERA_FRAME:
                if self._handeye_error is not None or self._handeye is None:
                    answer.success = False
                    answer.message = self._handeye_error or "hand-eye YAML is not loaded"
                    return answer
                capture_posx = freeze_capture_posx(
                    self._frozen_posx,
                    self._posx_history,
                    int(request.stamp.sec),
                    int(request.stamp.nanosec),
                )
                base_position, base_orientation = camera_pose_to_base(
                    position_in,
                    orientation_in,
                    tcp_posx=capture_posx,
                    gripper_from_camera=self._handeye,
                )
            else:
                answer.success = False
                answer.message = (
                    f"frame_id {request.frame_id!r} is neither {CAMERA_FRAME} nor {BASE_FRAME}"
                )
                return answer
        except (ValueError, TypeError) as error:
            answer.success = False
            answer.message = f"camera→base via posx×YAML refused: {error}"
            return answer

        # Keep the vision quaternion. Flattening tool Z to world-down
        # rewrites DESCEND back-off into world +Z, so a positive
        # grasp_z_offset_m lifts the TCP. Wrist J5 singularity is refused
        # on MoveLine (not rewritten into a vertical world drop). The via
        # list stays in derive_pick_pose. PRE_CLOSE may start while
        # APPROACH travels (HTTP motion_profile=fly_in); DESCEND still
        # waits for both MoveLine W3 and measured pre-close. Not a blend
        # radius — this .srv has none. The 180° twin is below.
        oriented = keep_grasp_orientation(base_orientation)
        if isinstance(oriented, str):
            answer.success = False
            answer.message = oriented
            return answer
        base_orientation = oriented
        place_position_m: tuple[float, float, float] | None = None
        place_above_m = 0.0
        is_place = str(request.stage) in PLACE_STAGES
        if is_place or str(request.stage) == "lift":
            if self._pnp_yaml is None:
                if is_place:
                    answer.success = False
                    answer.message = "place is not configured (worker pnp_yaml parameter is empty)"
                    return answer
            else:
                try:
                    place = read_place(self._pnp_yaml)
                except (OSError, ValueError) as error:
                    if is_place:
                        answer.success = False
                        answer.message = f"place config {self._pnp_yaml}: {error}"
                        return answer
                else:
                    place_position_m, place_above_m = place.position_m, place.above_m
        derived = derive_pick_pose(
            str(request.stage),
            position_m=base_position,
            orientation_xyzw=base_orientation,
            offset_m=float(request.pre_grasp_offset_m),
            grasp_z_offset_m=float(request.grasp_z_offset_m),
            place_position_m=place_position_m,
            place_above_m=place_above_m,
        )
        if isinstance(derived, str):
            answer.success = False
            answer.message = derived
            return answer
        position_m, orientation_xyzw = derived
        current_tool = self._current_tool_orientation()
        if isinstance(current_tool, str):
            answer.success = False
            answer.message = current_tool
            return answer
        chosen = shortest_parallel_orientation(current_tool, orientation_xyzw)
        if isinstance(chosen, str):
            answer.success = False
            answer.message = chosen
            return answer
        orientation_xyzw = chosen
        speed_ratio, accel_ratio = ratios_for_stage(
            str(request.stage),
            speed_ratio=float(request.speed_ratio),
            accel_ratio=float(request.accel_ratio),
        )

        move = MoveLine.Request()
        target = PoseStamped()
        target.header.frame_id = BASE_FRAME
        target.header.stamp.sec = int(request.stamp.sec)
        target.header.stamp.nanosec = int(request.stamp.nanosec)
        target.pose.position.x = float(position_m[0])
        target.pose.position.y = float(position_m[1])
        target.pose.position.z = float(position_m[2])
        target.pose.orientation.x = float(orientation_xyzw[0])
        target.pose.orientation.y = float(orientation_xyzw[1])
        target.pose.orientation.z = float(orientation_xyzw[2])
        target.pose.orientation.w = float(orientation_xyzw[3])
        move.target = target
        move.speed_ratio = speed_ratio
        move.accel_ratio = accel_ratio
        move.timeout_ms = int(request.timeout_ms)
        move.has_surface_floor = False
        move.surface_floor_m = 0.0
        if bool(getattr(request, "has_support_surface", False)) and not is_place:
            if self._handeye_error is not None or self._handeye is None:
                answer.success = False
                answer.message = self._handeye_error or "hand-eye YAML is not loaded"
                return answer
            try:
                if capture_posx is None:
                    capture_posx = freeze_capture_posx(
                        self._frozen_posx,
                        self._posx_history,
                        int(request.stamp.sec),
                        int(request.stamp.nanosec),
                    )
                support_cam = (
                    float(request.support_surface_point.x),
                    float(request.support_surface_point.y),
                    float(request.support_surface_point.z),
                )
                support_base, _ = camera_pose_to_base(
                    support_cam,
                    (0.0, 0.0, 0.0, 1.0),
                    tcp_posx=capture_posx,
                    gripper_from_camera=self._handeye,
                )
            except (ValueError, TypeError, AttributeError) as error:
                answer.success = False
                answer.message = f"support surface via posx×YAML refused: {error}"
                return answer
            move.has_surface_floor = True
            move.surface_floor_m = float(support_base[2])
        if is_place and place_position_m is not None:
            # Place contact Z. Dispatch subtracts the 5 mm seat.
            # Pick support on PLACE would false-refuse pick-from-step / place-on-table.
            move.has_surface_floor = True
            move.surface_floor_m = float(place_position_m[2])

        future = self._move.call_async(move)
        deadline = time.monotonic() + (int(request.timeout_ms) / 1000.0)
        while not future.done():
            if time.monotonic() > deadline:
                answer.success = False
                answer.message = f"move_line did not finish within {request.timeout_ms} ms"
                return answer
            time.sleep(0.02)
        result = future.result()
        if result is None:
            answer.success = False
            answer.message = "move_line returned no reply"
            return answer
        answer.success = bool(result.success)
        answer.message = str(getattr(result, "message", "") or getattr(result, "code", ""))
        return answer

    def _current_tool_orientation(self) -> tuple[float, float, float, float] | str:
        """Wrist attitude *now*, for the parallel-gripper ±180° pick.

        Camera→base uses the frozen capture posx. This lookup is the
        opposite: the arm as it stands, so the shorter twin is chosen
        against live J6 and not against the capture TCP.
        """

        if self._live_posx is None:
            return "no live TCP posx (needed to pick the shorter parallel-gripper yaw)"
        try:
            return tcp_orientation_xyzw(self._live_posx)
        except ValueError as error:
            return f"live TCP posx is not an orientation: {error}"


def main(args: Any = None) -> None:
    rclpy.init(args=args)
    node = PickAndPlaceWorker()
    executor = MultiThreadedExecutor(num_threads=2)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
