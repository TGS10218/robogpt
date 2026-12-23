# camera — RealSense D435i 드라이버 (docs/architecture/web-ros.md §2-1, §3).
# 실기 프레임 흐름은 M11-f(09-05)에서 확인됐다: color 30 Hz, depth 30 Hz.
# 프레임 stamp healthcheck 는 아래 frame_health.py — compose.yaml 의 healthcheck 가
# 부른다. 무수신 워치독(hardware_reset·재시작)은 여기 없다 — 판정만 하고 조치는
# 사람이 한다.
FROM ros:jazzy-ros-base

# compressed-image-transport 미설치면 compressed 토픽이 아예 생기지 않고
# 스트림 릴레이가 빈 화면으로 침묵 실패한다 (§2-2) — 여기서 함께 고정한다.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-realsense2-camera \
        ros-jazzy-compressed-image-transport \
        ros-jazzy-rmw-cyclonedds-cpp \
    && rm -rf /var/lib/apt/lists/*

COPY docker/ros-entrypoint.sh /usr/local/bin/rokey-entrypoint
RUN chmod +x /usr/local/bin/rokey-entrypoint
# healthcheck 는 ENTRYPOINT 를 거치지 않으므로 스크립트가 스스로 entrypoint 를 통해
# 다시 실행해 ROS 를 source 한다 (frame_health.py 머리 주석).
COPY docker/frame_health.py /opt/rokey/frame_health.py
ENTRYPOINT ["/usr/local/bin/rokey-entrypoint"]
