# vision — YOLO 추론 detection_node (docs/architecture/web-ros.md §2-1, §3).
#
# 버전은 구 yolo-detection 컨테이너의 freeze 스냅샷(docker/vision.lock.txt,
# Phase 1.5 채집)과 맞춘 실측값이다. 범위 핀("ultralytics<9")이 아니라 정확한
# 버전을 박는 이유는 그것이 실제로 돌던 조합이기 때문이다 — 범위는 빌드 시점마다
# 다른 스택을 만들고, 그러면 골든 회귀가 코드 변경 없이 깨진다.
# 핀과 스냅샷이 어긋나면 tests/ci/test_vision_pins.py 가 CI 에서 잡는다.
FROM ros:jazzy-ros-base-noble

# apt 버전은 하드 핀하지 않는다. 스냅샷 시점 값은 아래에 기록만 한다 — 데비안
# 저장소에서 특정 빌드가 내려가면 하드 핀은 빌드를 못 하게 만든다. 드리프트
# 방어는 아래 pip 정확 핀 + 임포트 assert 가 한다.
#   스냅샷(docker/legacy-apt.txt): cv-bridge 4.1.0-1noble.20260615.144656
#                                  rmw-cyclonedds-cpp 2.2.3-1noble.20260615.123728
#
# compressed-image-transport 는 레거시 컨테이너에 **없었다**(legacy-apt.txt 확인).
# 의도한 추가다 — 관측 평면이 CompressedImage 전용이라 이게 없으면 compressed
# 토픽이 아예 생기지 않고 스트림이 빈 화면으로 침묵 실패한다.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-cv-bridge \
        ros-jazzy-rmw-cyclonedds-cpp \
        ros-jazzy-compressed-image-transport \
        python3-colcon-common-extensions \
        python3-pip \
    && rm -rf /var/lib/apt/lists/*

# 설치 순서 고정 (§3 주석): numpy 먼저(--ignore-installed) → torch cu128 →
# ultralytics/opencv. 순서가 바뀌면 numpy 2.x가 끌려와 cv_bridge와 충돌한다.
# nvidia-*, polars, matplotlib, pillow 등은 torch/ultralytics 가 끌어오므로
# 여기서 따로 박지 않는다 — 위 넷을 고정하면 따라 고정된다.
RUN pip install --break-system-packages --ignore-installed numpy==1.26.4 \
    && pip install --break-system-packages \
        torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128 \
    && pip install --break-system-packages ultralytics==8.4.137 opencv-python==4.9.0.80

# 빌드 시점 검증. 임포트가 되는지와 배포판 버전이 스냅샷과 같은지를 같이 본다 —
# 임포트만 보면 되끌려온 버전을 놓치고, 버전만 보면 깨진 설치를 놓친다.
# importlib.metadata 를 쓰는 이유: cv2.__version__ 은 4번째 자리를 떨어뜨리는 등
# 모듈마다 표기가 달라서, pip 이 기록한 배포판 버전이 lock 파일과 직접 비교된다.
RUN python3 -c "\
import cv2, numpy, torch, torchvision, ultralytics; \
from importlib.metadata import version; \
expected = { \
    'numpy': '1.26.4', \
    'opencv-python': '4.9.0.80', \
    'torch': '2.11.0+cu128', \
    'torchvision': '0.26.0+cu128', \
    'ultralytics': '8.4.137', \
}; \
actual = {name: version(name) for name in expected}; \
assert actual == expected, f'vision.lock.txt 와 다름: {actual}'; \
print('vision stack pinned:', actual)"

# 레거시 스냅샷에 있으나 일부러 넣지 않은 것:
#   cuda-toolkit==12.8.1, cuda-bindings==12.9.7, cuda-pathfinder==1.6.0
# torch cu128 휠이 필요한 CUDA 런타임을 nvidia-* 패키지로 이미 들고 온다. 추론에
# 별도 toolkit 이 필요한 지점이 없고 이미지만 크게 불린다. 컴파일이 필요한 기능을
# 쓰게 되면 그때 근거와 함께 넣는다.

# 소스는 이미지에 굽는다 (바인드 마운트 없음 — §3 주석). 가중치는 named volume(/models).
COPY ros2/ /opt/rokey_ws/src/
RUN . /opt/ros/jazzy/setup.sh \
    && cd /opt/rokey_ws \
    && colcon build --merge-install
COPY ros2/rokey_p2_bringup/config/default.yaml /opt/rokey_ws/config/default.yaml

COPY docker/ros-entrypoint.sh /usr/local/bin/rokey-entrypoint
RUN chmod +x /usr/local/bin/rokey-entrypoint
ENTRYPOINT ["/usr/local/bin/rokey-entrypoint"]
