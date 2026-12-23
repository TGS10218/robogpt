# robot-driver — 두산 M0609 + RG2 bringup (docs/architecture/web-ros.md §2-1, §3).
# Phase 0 스켈레톤: --profile real 에서만 참조된다. m0609_rg2_bringup(두산 DSR 스택 +
# RG2)의 소스·버전 성문화는 Phase 3(mode:=virtual 컨테이너 기동 검증)에서 확정한다 —
# P1의 tmux 기반 supervisor 원본은 가져오지 않는다 (docs/transfer/p1-manifest.md).
FROM ros:jazzy-ros-base

RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-rmw-cyclonedds-cpp \
        python3-colcon-common-extensions \
    && rm -rf /var/lib/apt/lists/*

# TODO(Phase 3): 두산 DSR2(Jazzy) + m0609_rg2_bringup 소스 COPY + colcon build.
# 로봇 IP·포트·mode는 이미지에 굽지 않는다 — compose env와 launch 인자만 쓴다.

COPY docker/ros-entrypoint.sh /usr/local/bin/rokey-entrypoint
RUN chmod +x /usr/local/bin/rokey-entrypoint
ENTRYPOINT ["/usr/local/bin/rokey-entrypoint"]
