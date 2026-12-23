"""Four-corner table scan. Calls MoveLine; does not invent a custom .srv.

Trigger ``/rokey/task/scan_3d_map`` (std_srvs/Trigger, the name
``docs/architecture/system_interfaces.md`` gives and web-api calls). The rectangle is
ROS parameters so Git does not store a measured table Z. Each corner is one
MoveLine; the arm settles (ADR 0005 W3). ``RobotSnapshot.observed_at`` at
that stop is the capture instant for freeze posx × depth. The locked IDL
has no extra capture-trigger field.

After P4 the node publishes ``kind=home`` on the existing command topic.
P&P stays on ``pick_and_place_worker``.
"""

from __future__ import annotations

import time
from typing import Any

import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from rokey_p2_interfaces.msg import RobotCommand
from rokey_p2_interfaces.srv import MoveLine
from rokey_p2_robot.dispatch import WorkspaceBox
from rokey_p2_robot.topics import COMMAND_QOS, COMMAND_TOPIC, MOVE_LINE_SERVICE
from std_srvs.srv import Trigger

from rokey_p2_task.scan_trajectory import (
    SCAN_ACCEL_RATIO,
    SCAN_CLEARANCE_M,
    SCAN_SPEED_RATIO,
    SCAN_TIMEOUT_MS,
    plan_scan,
    rectangle,
)
from rokey_p2_task.topics import BASE_FRAME, SCAN_3D_MAP_SERVICE


def _qos_profile(spec: Any) -> QoSProfile:
    return QoSProfile(
        reliability=getattr(QoSReliabilityPolicy, spec.reliability),
        history=getattr(QoSHistoryPolicy, spec.history),
        depth=spec.depth,
        durability=getattr(QoSDurabilityPolicy, spec.durability),
    )


class ScanWorkspaceWorker(Node):
    def __init__(self) -> None:
        super().__init__("scan_workspace_worker")
        # Millimetres, empty = refuse. Same pattern as move_line bounds:
        # a guessed rectangle would be a reachable volume nobody measured.
        self.declare_parameter("scan_xy_mm", [0.0] * 0)
        self.declare_parameter("scan_table_z_mm", [0.0] * 0)
        self.declare_parameter("scan_tilt_deg", 0.0)
        self.declare_parameter("scan_speed_ratio", SCAN_SPEED_RATIO)
        self.declare_parameter("scan_timeout_ms", SCAN_TIMEOUT_MS)
        self.declare_parameter("move_line_workspace_bounds_mm", [0.0] * 0)

        self._move = self.create_client(
            MoveLine, MOVE_LINE_SERVICE, callback_group=ReentrantCallbackGroup()
        )
        self._commands = self.create_publisher(
            RobotCommand, COMMAND_TOPIC, _qos_profile(COMMAND_QOS)
        )
        self.create_service(
            Trigger,
            SCAN_3D_MAP_SERVICE,
            self._on_scan,
            callback_group=MutuallyExclusiveCallbackGroup(),
        )

    def _on_scan(self, request: Trigger.Request, response: Trigger.Response) -> Trigger.Response:
        del request
        planned = self._plan()
        if isinstance(planned, str):
            response.success = False
            response.message = planned
            return response
        waypoints, table_z_m = planned
        if not self._move.service_is_ready():
            response.success = False
            response.message = f"{MOVE_LINE_SERVICE} is not up"
            return response
        speed = float(self.get_parameter("scan_speed_ratio").value)
        timeout_ms = int(self.get_parameter("scan_timeout_ms").value)
        # Contact Z. Dispatch subtracts the 5 mm seat; do not subtract it here.
        for waypoint in waypoints:
            problem = self._move_to(waypoint, speed=speed, timeout_ms=timeout_ms, floor_m=table_z_m)
            if problem is not None:
                response.success = False
                response.message = f"{waypoint.name}: {problem}"
                return response
        home = RobotCommand()
        home.command_id = f"scan-home:{int(time.time())}"
        home.kind = RobotCommand.KIND_HOME
        home.speed_ratio = speed
        self._commands.publish(home)
        response.success = True
        response.message = "scanned P1–P4; home requested"
        return response

    def _plan(self):
        xy = list(self.get_parameter("scan_xy_mm").value or [])
        table = list(self.get_parameter("scan_table_z_mm").value or [])
        bounds_mm = list(self.get_parameter("move_line_workspace_bounds_mm").value or [])
        if len(xy) != 4:
            return (
                "scan_xy_mm must be four numbers [x_min, x_max, y_min, y_max] "
                f"in millimetres; got {len(xy)}. There is no default"
            )
        if len(table) != 1:
            return (
                "scan_table_z_mm takes one number (millimetres) or nothing useful; "
                f"got {len(table)}. Z_scan is that value plus "
                f"{SCAN_CLEARANCE_M * 1000:.0f} mm"
            )
        if len(bounds_mm) != 6:
            return (
                "move_line_workspace_bounds_mm must be six numbers "
                "[x_min, x_max, y_min, y_max, z_min, z_max] in millimetres; "
                f"got {len(bounds_mm)}"
            )
        table_z_m = table[0] / 1000.0
        rect = rectangle(
            x_min_m=xy[0] / 1000.0,
            x_max_m=xy[1] / 1000.0,
            y_min_m=xy[2] / 1000.0,
            y_max_m=xy[3] / 1000.0,
            table_z_m=table_z_m,
        )
        if isinstance(rect, str):
            return rect
        try:
            workspace = WorkspaceBox(
                min_m=(bounds_mm[0] / 1000.0, bounds_mm[2] / 1000.0, bounds_mm[4] / 1000.0),
                max_m=(bounds_mm[1] / 1000.0, bounds_mm[3] / 1000.0, bounds_mm[5] / 1000.0),
            )
        except ValueError as error:
            return f"workspace bounds are unusable: {error}"
        tilt = float(self.get_parameter("scan_tilt_deg").value)
        waypoints = plan_scan(rect, workspace, tilt_forward_deg=tilt)
        if isinstance(waypoints, str):
            return waypoints
        return waypoints, table_z_m

    def _move_to(self, waypoint, *, speed: float, timeout_ms: int, floor_m: float) -> str | None:
        move = MoveLine.Request()
        target = PoseStamped()
        now = self.get_clock().now().to_msg()
        target.header.frame_id = BASE_FRAME
        target.header.stamp = now
        target.pose.position.x = float(waypoint.position_m[0])
        target.pose.position.y = float(waypoint.position_m[1])
        target.pose.position.z = float(waypoint.position_m[2])
        target.pose.orientation.x = float(waypoint.orientation_xyzw[0])
        target.pose.orientation.y = float(waypoint.orientation_xyzw[1])
        target.pose.orientation.z = float(waypoint.orientation_xyzw[2])
        target.pose.orientation.w = float(waypoint.orientation_xyzw[3])
        move.target = target
        move.speed_ratio = speed
        move.accel_ratio = SCAN_ACCEL_RATIO
        move.timeout_ms = timeout_ms
        move.has_surface_floor = True
        move.surface_floor_m = float(floor_m)
        future = self._move.call_async(move)
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while not future.done():
            if time.monotonic() > deadline:
                return f"move_line did not finish within {timeout_ms} ms"
            time.sleep(0.02)
        result = future.result()
        if result is None:
            return "move_line returned no reply"
        if not bool(result.success):
            return str(getattr(result, "message", "") or getattr(result, "code", "") or "refused")
        return None


def main(args: Any = None) -> None:
    rclpy.init(args=args)
    node = ScanWorkspaceWorker()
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
