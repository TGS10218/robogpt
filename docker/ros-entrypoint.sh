#!/bin/sh
# ROS 컨테이너 공통 진입점 (docs/architecture/web-ros.md §3, §4-2).
#
# 1) cyclonedds.xml 부재/빈 파일 = 기동 거부. 부재 시 CycloneDDS 기본값이 전 NIC로
#    fail-open하므로 조용히 계속 가면 안 된다 (exit 3 = 설정 부재를 뜻하는 고정 코드).
# 2) stream-gateway 전용: compose는 산술이 안 되므로 ROS_DOMAIN_BASE가 있으면
#    여기서 관측 도메인 ROS_DOMAIN_ID = BASE + OFFSET 을 계산해 재export한다.
set -e

# 가드는 CycloneDDS가 실제로 읽을 파일을 검사한다 — CYCLONEDDS_URI에서 경로를
# 유도해 검사 대상과 실사용 설정이 갈라질 수 없게 한다(별도 override 변수 없음).
# URI 미설정/빈 값이면 CycloneDDS는 컴파일 기본값(전 NIC)으로 fail-open하므로
# 기본 경로 검사로 대체하지 않고 즉시 거부한다. file://<경로> 외 형태도 동일.
case "${CYCLONEDDS_URI:-}" in
    file://?*)
        xml_path="${CYCLONEDDS_URI#file://}"
        ;;
    *)
        echo "rokey: CYCLONEDDS_URI must be file://<path>, got '${CYCLONEDDS_URI:-}'; refusing to start" >&2
        exit 3
        ;;
esac

# -f 필수: 호스트 파일이 없으면 docker가 마운트 지점을 디렉토리로 만들어 버리고,
# 디렉토리는 -s(크기>0)를 통과한다(검증됨) — 파일 여부부터 확인해야 fail-closed다.
if ! test -f "$xml_path" || ! test -s "$xml_path"; then
    echo "rokey: $xml_path missing, empty, or not a file; refusing to start" >&2
    exit 3
fi

# robot-driver 전용: compose가 ':?' 대신 빈 값을 넘긴다(fake 기동을 막지 않기 위해 —
# compose는 profile 제외 전에 파일 전체를 보간). 실기 기동 시점의 빈 IP는 여기서 거부한다.
if [ "${ROBOT_IP+set}" = "set" ] && [ -z "${ROBOT_IP}" ]; then
    echo "rokey: ROBOT_IP is empty; set it in .env before --profile real; refusing to start" >&2
    exit 4
fi

# 오프셋 0이면 관측 도메인 = 제어 도메인이 되어 토폴로지 격리가 조용히 사라진다 —
# 도메인 분리는 이 아키텍처의 핵심 불변 조건이므로 기동 거부. 검사는 OFFSET을 받는
# 모든 서비스에 적용한다: 게이트웨이(BASE+OFFSET 재export)뿐 아니라 relay(제어 도메인
# ROS_DOMAIN_ID + OFFSET으로 관측 도메인 발행)도 OFFSET=0이면 같은 도메인에 발행한다.
if [ -n "${OBSERVE_DOMAIN_OFFSET+set}" ] || [ -n "${ROS_DOMAIN_BASE:-}" ]; then
    observe_offset="${OBSERVE_DOMAIN_OFFSET:-100}"
    case "$observe_offset" in
        ''|*[!0-9]*)
            echo "rokey: OBSERVE_DOMAIN_OFFSET must be a positive integer, got '$observe_offset'; refusing to start" >&2
            exit 5
            ;;
    esac
    if [ "$observe_offset" -eq 0 ]; then
        echo "rokey: OBSERVE_DOMAIN_OFFSET must be greater than 0 (observation domain must differ from control domain); refusing to start" >&2
        exit 5
    fi
fi

if [ -n "${ROS_DOMAIN_BASE:-}" ]; then
    export ROS_DOMAIN_ID=$((ROS_DOMAIN_BASE + observe_offset))
fi

. /opt/ros/jazzy/setup.sh
if [ -f /opt/rokey_ws/install/setup.sh ]; then
    . /opt/rokey_ws/install/setup.sh
fi

exec "$@"
