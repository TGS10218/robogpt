# web-api — 제어 평면 게이트웨이 (docs/architecture/web-ros.md §2-1, §3, ADR 0002).
# ros-base 위에 rokey_p2 파이썬 패키지와 rokey_p2_interfaces 를 얹는다.
FROM ros:jazzy-ros-base

RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-rmw-cyclonedds-cpp \
        python3-colcon-common-extensions \
        python3-pip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/rokey
COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY config/pick_and_place.yaml ./config/pick_and_place.yaml
RUN pip install --break-system-packages .

# `main_ros` 는 기동 중 `rokey_p2_interfaces.msg` 를 import 한다
# (`adapters/ros/gateway.py` `load_ros_runtime`). 이 두 단계가 없으면 컨테이너가
# `ModuleNotFoundError` 로 exit 3 재시작 루프에 들어가고, **웹이 아예 뜨지
# 않는다** — M9(2026-09-04 18:30)이 그렇게 막혔다.
#
# 굽는 것은 `rokey_p2_interfaces` 하나다. 이 이미지가 쓰는 나머지(rclpy·std_srvs)는
# ros-base 에 있고, `rokey_p2_vision`·`rokey_p2_robot` 은 여기서 돌지 않는다 —
# 그것들을 같이 구우면 cv_bridge·DSR 의존이 이 이미지로 따라 들어온다.
# 워크스페이스 source 는 entrypoint 가 이미 한다(`/opt/rokey_ws/install/setup.sh`).
COPY ros2/rokey_p2_interfaces/ /opt/rokey_ws/src/rokey_p2_interfaces/
RUN . /opt/ros/jazzy/setup.sh \
    && cd /opt/rokey_ws \
    && colcon build --merge-install

COPY docker/ros-entrypoint.sh /usr/local/bin/rokey-entrypoint
RUN chmod +x /usr/local/bin/rokey-entrypoint
ENTRYPOINT ["/usr/local/bin/rokey-entrypoint"]
# 실행 명령은 compose가 소유한다:
#   uvicorn rokey_p2.api.${ROKEY_COMPOSITION:-main}:app --host 127.0.0.1 --workers 1
# workers는 1 고정 — rclpy context는 프로세스당 1개다 (ADR 0002).
