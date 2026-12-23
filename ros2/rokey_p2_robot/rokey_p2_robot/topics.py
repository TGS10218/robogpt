"""Topic names and QoS as plain data. rclpy is not imported here.

CI has no ROS. The node builds real profiles from these specs, and
`tests/test_robot_control_node.py` compares them to
`src/rokey_p2/adapters/ros/robot.py` so a one-sided edit is a failed test
instead of a silent empty DDS match.
"""

from __future__ import annotations

from dataclasses import dataclass

COMMAND_TOPIC = "/rokey/robot/command"
COMMAND_RESULT_TOPIC = "/rokey/robot/command_result"
SNAPSHOT_TOPIC = "/rokey/robot/snapshot"
EMERGENCY_STOP_SERVICE = "/robot_control_node/emergency_stop"
MOVE_LINE_SERVICE = "/robot_control_node/move_line"
MOVE_JOINT_SERVICE = "/robot_control_node/move_joint"
TOOL_FORCE_TOPIC = "/rokey/robot/tool_force"
"""P&P only. Not reachable from the command topic — ADR 0004 decision 1 keeps
the web allowlist at four and gives `movel` its own path."""
GRIPPER_COMMAND_SERVICE = "/robot_control_node/gripper_command"
ONROBOT_COMMAND_SERVICE = "/onrobot/sendCommand"
ONROBOT_STATUS_TOPIC = "/onrobot/status"
"""The vendor's own service and the status topic **we added to it**.

`/onrobot/status` is not upstream — it exists because of a patch that lives in
this repository as a `.diff` and on one machine's vendor clone (#432 §2-f-1).
Without it the gripper still accepts commands and answers `success=True`, and
only the judgment disappears: a deployment that forgets the patch looks like it
is working."""


def joint_states_topic(robot_id: str) -> str:
    """The controller's own publication, e.g. `/dsr01/joint_states`.

    ADR 0005 picked this over our snapshot topic by name: it comes straight
    from `dsr_controller2` and passes through neither `observe()` nor the
    adapter's revision cache, so the two false-idle paths the runbook records
    (5-16, 5-18) are not inherited."""

    return f"/{robot_id.strip('/')}/joint_states"


# Node-only evidence lane (not consumed by the web adapter): one RobotCommandResult per
# MoveStop request — sent / response success / ms. `move_stop_cb` on the controller logs
# nothing, so this topic is the only machine record that the brake request went out.
MOVE_STOP_RESULT_TOPIC = "/rokey/robot/move_stop_result"


@dataclass(frozen=True, slots=True)
class QosSpec:
    reliability: str
    history: str
    depth: int
    durability: str


COMMAND_QOS = QosSpec("RELIABLE", "KEEP_LAST", 1, "VOLATILE")
COMMAND_RESULT_QOS = QosSpec("RELIABLE", "KEEP_LAST", 10, "VOLATILE")
SNAPSHOT_QOS = QosSpec("BEST_EFFORT", "KEEP_LAST", 1, "VOLATILE")
TOOL_FORCE_QOS = QosSpec("BEST_EFFORT", "KEEP_LAST", 1, "VOLATILE")
