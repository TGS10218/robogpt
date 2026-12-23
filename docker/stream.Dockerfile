# stream-relay / stream-gateway 공용 이미지 (docs/architecture/web-ros.md §2-1, §3).
# 같은 이미지를 쓰는 두 서비스는 compose의 command로 역할이 갈린다 — service name은
# 컨테이너에 실행 역할로 전달되지 않으므로 command 명시가 필수다.
# rokey_p2_stream 은 두 디렉터리에 나뉜 하나의 네임스페이스 패키지(PEP 420)다:
# services/stream_gateway 는 check_architecture_invariants.py 의 AST 린트 대상이라
# create_publisher 가 금지되는데, 발행은 relay 의 존재 이유라 같은 디렉터리에 둘 수
# 없다. 두 경로를 PYTHONPATH 에 올리면 compose 의 `python3 -m rokey_p2_stream.relay`
# 와 `.gateway` 가 그대로 동작한다. __init__.py 를 추가하면 반대쪽이 조용히 사라지므로
# 넣지 않는다.
FROM ros:jazzy-ros-base

RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-rmw-cyclonedds-cpp \
        ros-jazzy-compressed-image-transport \
        python3-pip \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages "aiohttp<4"

# 게이트웨이 계약(구현됨): 파라미터 서비스 미광고(start_parameter_services=False),
# GET-only, 쿠키 인증(쿼리 티켓 금지), CompressedImage 를 그대로 fan-out(재인코딩
# 없음), 프레임 슬롯 1칸 drop-oldest.
COPY services/stream_gateway/rokey_p2_stream /opt/rokey/stream_gateway/rokey_p2_stream
COPY services/stream_relay/rokey_p2_stream /opt/rokey/stream_relay/rokey_p2_stream
ENV PYTHONPATH=/opt/rokey/stream_gateway:/opt/rokey/stream_relay

# 게이트웨이 전용: 진입점이 ROS_DOMAIN_BASE(+OBSERVE_DOMAIN_OFFSET)를 보고
# 관측 도메인 ROS_DOMAIN_ID로 재export한다 (compose는 산술 불가 — §3 주석).
COPY docker/ros-entrypoint.sh /usr/local/bin/rokey-entrypoint
RUN chmod +x /usr/local/bin/rokey-entrypoint
ENTRYPOINT ["/usr/local/bin/rokey-entrypoint"]
