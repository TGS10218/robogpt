# task-worker — ExecuteMotionStage → posx × YAML → MoveLine.
# No GPU. No DSR. Same cyclonedds host-network contract as vision/web-api.
FROM ros:jazzy-ros-base

RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-rmw-cyclonedds-cpp \
        ros-jazzy-tf2-ros \
        ros-jazzy-tf2-py \
        python3-colcon-common-extensions \
    && rm -rf /var/lib/apt/lists/*

COPY ros2/rokey_p2_interfaces/ /opt/rokey_ws/src/rokey_p2_interfaces/
COPY ros2/rokey_p2_robot/ /opt/rokey_ws/src/rokey_p2_robot/
COPY ros2/rokey_p2_task/ /opt/rokey_ws/src/rokey_p2_task/
COPY config/calibration/handeye_gripper2camera.yaml \
     /opt/rokey/config/calibration/handeye_gripper2camera.yaml
RUN . /opt/ros/jazzy/setup.sh \
    && cd /opt/rokey_ws \
    && colcon build --merge-install

COPY docker/ros-entrypoint.sh /usr/local/bin/rokey-entrypoint
RUN chmod +x /usr/local/bin/rokey-entrypoint
ENTRYPOINT ["/usr/local/bin/rokey-entrypoint"]
