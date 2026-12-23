#!/usr/bin/env bash
# 운영 기동 wrapper — (--profile real) XOR (ROKEY_COMPOSITION=main_ros) 가드.
#
# Compose는 활성 profile을 컨테이너 env에 주입하지 않으므로 이 검사는 컨테이너
# entrypoint에서 불가능하고(검증됨 — docs/architecture/web-ros.md §3), 정적 린터
# (scripts/ci/check_architecture_invariants.py)도 docstring에 명시한 대로 범위 밖이다.
# 그래서 운영 기동은 반드시 이 wrapper 경유로만 한다.
#
# 차단하는 조합:
#   --profile real  + ROKEY_COMPOSITION!=main_ros → fake 웹 + 실기 드라이버 (위험)
#   드라이버 없음   + ROKEY_COMPOSITION=main_ros  → 실 어댑터 웹 + 드라이버 부재
#   ROBOT_STACK=host + --profile real             → 드라이버가 둘 (호스트와 컨테이너)
#   ROBOT_STACK=host + ROKEY_COMPOSITION!=main_ros → 호스트에 로봇이 도는데 웹은 fake
#
# ROBOT_STACK 은 "로봇 스택이 어디서 도는가" 하나만 말한다.
#   compose (기본) — robot-driver 컨테이너. 지금까지의 유일한 경로
#   host           — bringup 을 호스트에서 직접 띄운 상태
# host 일 때 robot-driver 를 띄우지 않는 것은 compose 쪽 변경이 아니다:
# 그 서비스는 이미 profiles: ["real"] 뒤에 있고, host 경로는 그 profile 을
# 켜지 않는다. compose.yaml 기본값은 그대로다.
#
# 사용법:
#   scripts/compose-up.sh                    # 집: fake 스택 (camera·robot-driver 없음)
#   scripts/compose-up.sh --profile camera   # 카메라만 (실기 장치 필요, robot-driver 없음)
#   scripts/compose-up.sh --profile real     # 교육장: camera + robot-driver
#                                            # (.env에 ROKEY_COMPOSITION=main_ros)
#   ROBOT_STACK=host scripts/compose-up.sh   # 호스트 bringup + 실 어댑터 웹
#                                            # (.env에 ROKEY_COMPOSITION=main_ros,
#                                            #  robot-driver 는 안 뜬다)
# 인자는 전부 `docker compose <인자...> up -d`의 전역 플래그 위치로 그대로 넘어간다.
# --profile camera 는 real 이 아니다. 장치 심링크를 보고 profile 을 자동으로
# 켜지 않는다 — 없으면 camera 서비스를 건너뛰는 것이 기본 기동이다.
set -euo pipefail

cd "$(dirname "$0")/.."

# OS env가 .env보다 우선 — compose 보간 우선순위와 동일하게 읽는다.
# 값 정규화도 compose의 dotenv 규칙에 맞춘다: CRLF 제거, 양끝 공백 trim,
# 둘러싼 따옴표 한 겹 제거, 비인용 값의 공백+'#' 인라인 주석 절단.
# 원문 그대로 비교하면 `KEY="main_ros"` 같은 인용 값이 가드를 그대로 통과한다.
env_file_lookup() {
    local key="$1" line="" value=""
    if [ -f .env ]; then
        # compose dotenv는 'export KEY=' 표기도 읽는다 — 여기서 빼먹으면 우회가 된다.
        line=$(grep -E "^(export[[:space:]]+)?${key}=" .env | tail -n 1 | tr -d '\r') || true
    fi
    value="${line#*"${key}="}"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    case "$value" in
        \"*)
            value="${value#\"}"
            value="${value%%\"*}"
            ;;
        \'*)
            value="${value#\'}"
            value="${value%%\'*}"
            ;;
        *)
            value=$(printf '%s' "$value" | sed -E 's/[[:space:]]+#.*$//')
            value="${value%"${value##*[![:space:]]}"}"
            ;;
    esac
    printf '%s' "$value"
}

composition="${ROKEY_COMPOSITION-$(env_file_lookup ROKEY_COMPOSITION)}"
composition="${composition:-main}"

# 오타를 조용히 기본값으로 떨어뜨리지 않는다. ROBOT_STACK=hots 가 compose 로
# 읽히면 호스트에 로봇이 도는 채로 fake 웹이 뜬다.
robot_stack="${ROBOT_STACK-$(env_file_lookup ROBOT_STACK)}"
robot_stack="${robot_stack:-compose}"
case "$robot_stack" in
    compose|host) ;;
    *)
        echo "compose-up: ROBOT_STACK 은 compose 또는 host 여야 합니다 (받은 값: ${robot_stack})" >&2
        exit 2
        ;;
esac

# compose가 읽는 정의·env 파일을 가드가 본 것과 분리시키는 경로는 전부 거부한다:
# CLI 플래그(--env-file/--project-directory/-f/--file)는 아래 인자 루프에서,
# 같은 뜻의 env 변수(COMPOSE_FILE, COMPOSE_ENV_FILES)는 여기서 (OS env·.env 모두).
for forbidden in COMPOSE_FILE COMPOSE_ENV_FILES; do
    if [ "$forbidden" = "COMPOSE_FILE" ]; then
        forbidden_value="${COMPOSE_FILE-$(env_file_lookup COMPOSE_FILE)}"
    else
        forbidden_value="${COMPOSE_ENV_FILES-$(env_file_lookup COMPOSE_ENV_FILES)}"
    fi
    if [ -n "$forbidden_value" ]; then
        echo "compose-up: ${forbidden} 는 이 wrapper에서 허용되지 않습니다 (가드는 레포 compose.yaml과 ./.env만 신뢰)" >&2
        exit 2
    fi
done

# 프로필 판정은 compose와 동일해야 한다: COMPOSE_PROFILES는 쉼표 분할 + 토큰별
# 공백 trim, '*'는 전 프로필 활성(= real 포함). 단순 부분문자열 비교는
# 'foo, real' 같은 표기를 놓쳐 fail-open이었다(검증됨).
profile_token_activates_real() {
    local token="$1"
    token="${token#"${token%%[![:space:]]*}"}"
    token="${token%"${token##*[![:space:]]}"}"
    [ "$token" = "real" ] || [ "$token" = "*" ]
}

real_profile=0
profiles="${COMPOSE_PROFILES-$(env_file_lookup COMPOSE_PROFILES)}"
if [ -n "$profiles" ]; then
    IFS=',' read -r -a profile_tokens <<<"$profiles"
    for token in "${profile_tokens[@]}"; do
        if profile_token_activates_real "$token"; then
            real_profile=1
        fi
    done
fi

previous=""
for argument in "$@"; do
    case "$argument" in
        --env-file|--env-file=*|--project-directory|--project-directory=*|-f|-f=*|-f?*|--file|--file=*)
            echo "compose-up: ${argument%%=*} 는 이 wrapper에서 허용되지 않습니다 (가드는 레포 compose.yaml과 ./.env만 신뢰)" >&2
            exit 2
            ;;
        --profile=*)
            # CLI --profile은 compose가 쉼표 분할하지 않으므로 토큰 전체를 비교한다.
            # '*'는 전 프로필 활성 와일드카드다.
            if [ "${argument#--profile=}" = "real" ] || [ "${argument#--profile=}" = "*" ]; then
                real_profile=1
            fi
            ;;
    esac
    if [ "$previous" = "--profile" ]; then
        if [ "$argument" = "real" ] || [ "$argument" = "*" ]; then
            real_profile=1
        fi
    fi
    previous="$argument"
done

if [ "$robot_stack" = "host" ] && [ "$real_profile" -eq 1 ]; then
    echo "compose-up: ROBOT_STACK=host 는 --profile real 과 함께 쓸 수 없습니다" >&2
    echo "compose-up: (호스트 bringup 과 robot-driver 컨테이너가 같은 로봇을 잡습니다)" >&2
    exit 2
fi
if [ "$real_profile" -eq 1 ] && [ "$composition" != "main_ros" ]; then
    echo "compose-up: --profile real 은 ROKEY_COMPOSITION=main_ros 와 함께만 허용됩니다" >&2
    echo "compose-up: (fake 웹 + 실기 드라이버 조합 차단 — docs/architecture/web-ros.md §3)" >&2
    exit 2
fi
if [ "$robot_stack" = "host" ] && [ "$composition" != "main_ros" ]; then
    echo "compose-up: ROBOT_STACK=host 는 ROKEY_COMPOSITION=main_ros 와 함께만 허용됩니다" >&2
    echo "compose-up: (호스트에 로봇이 도는데 웹은 fake 인 조합 차단)" >&2
    exit 2
fi
# 드라이버가 아예 없는데 실 어댑터 웹을 띄우는 조합. ROBOT_STACK=host 는 드라이버가
# 호스트에 있다고 선언한 것이므로 이 검사에서 빠진다.
if [ "$real_profile" -eq 0 ] && [ "$robot_stack" != "host" ] && [ "$composition" = "main_ros" ]; then
    echo "compose-up: ROKEY_COMPOSITION=main_ros 는 --profile real 또는 ROBOT_STACK=host 와 함께만 허용됩니다" >&2
    echo "compose-up: (실 어댑터 웹 + 드라이버 부재 조합 차단 — docs/architecture/web-ros.md §3)" >&2
    exit 2
fi

if [ -z "${FRONTEND_BUILD_ID:-}" ]; then
  FRONTEND_BUILD_ID="$(git describe --tags --always --dirty 2>/dev/null || true)"
  FRONTEND_BUILD_ID="${FRONTEND_BUILD_ID:-unknown}"
  export FRONTEND_BUILD_ID
fi

exec docker compose "$@" up -d
