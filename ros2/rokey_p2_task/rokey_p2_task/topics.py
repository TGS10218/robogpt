EXECUTE_MOTION_STAGE_SERVICE = "/rokey/task/execute_motion_stage"
SCAN_3D_MAP_SERVICE = "/rokey/task/scan_3d_map"
MOVE_LINE_SERVICE = "/robot_control_node/move_line"
# Same name `adapters/ros/transform.py` and bringup `default.yaml` use.
# `robot_control_node` refuses a `frame_id` that is not its `base_frame`
# parameter. A different string here would pass TF and fail at MoveLine.
BASE_FRAME = "base_link"
# Wrist frame whose **orientation** is the one `movel` interpolates.
#
# It is not `tool0`. Measured on the rig 09-09 19:3x, at two very different
# poses, as ZYZ degrees (the `posx` convention, where beta = 180 means tool Z
# points down and only alpha - gamma is defined):
#
#     pose A   tool0 (169.2,  90.0,   0.1)   link_6 ( -87.5, 179.9, -76.7)
#              vendor posx ( 94.8, -180.0, 105.3)
#     pose B   tool0 (180.0,  90.0,   0.0)   link_6 (-148.0, 180.0, -148.0)
#              vendor posx (121.7,  180.0, 121.5)
#
# `link_6` tracks the vendor `posx` invariant to 0.3 deg at both; `tool0` sits
# 90 deg away in beta and its alpha - gamma is a different number entirely. The
# old comment here claimed tool0's orientation matched the TCP and that the
# flange offset ran along tool Z; the offset is along tool0 **X** (tool0 ->
# finger = 182.8, 0, +/-32.0 mm), so neither half held.
#
# This matters because `shortest_parallel_orientation` picks the 180 deg twin
# by geodesic distance **from this frame**. Judged in tool0 it chose the far
# twin: 09-09 19:3x a candidate needing 19.7 deg of wrist yaw was sent as
# 160.3 deg, and the wrist spun on every approach.
TOOL_FRAME = "link_6"
