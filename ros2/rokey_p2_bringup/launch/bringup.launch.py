"""Launch the three ROKEY P2 skeleton nodes with the shared parameter file.

The RealSense driver and the Doosan DSR bringup are launched separately by
their own packages; this file only starts our nodes.
"""

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    config = get_package_share_directory("rokey_p2_bringup") + "/config/default.yaml"
    return LaunchDescription(
        [
            Node(
                package="rokey_p2_vision",
                executable="detection_node",
                name="detection_node",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="rokey_p2_voice",
                executable="voice_node",
                name="voice_node",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="rokey_p2_robot",
                executable="robot_control_node",
                name="robot_control_node",
                parameters=[config],
                output="screen",
            ),
        ]
    )
