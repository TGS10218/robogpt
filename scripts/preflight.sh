#!/usr/bin/env bash
# 실기 회차 전 점검 — git · 고아 노드 · bringup · 컨테이너를 한 번에 본다.
#
# 09-09 하루에 회차를 막은 것은 로봇이 아니라 전부 그 앞단이었다: 8커밋 뒤처진
# 트리로 빌드, 재부모화된 고아 노드가 이름을 겹쳐 `robot_control_node` 데드락,
# 재기동으로 사라진 그리퍼 임계값, 노드보다 오래된 `web-api` 가 스테일 스냅샷을
# 물고 있어 웹이 「미관측」. 넷 다 30초면 보이는 것인데 매번 손으로 확인하다
# 빠뜨렸다. 그래서 검사 문장이 아니라 실행 파일로 둔다.
#
# 로봇은 움직이지 않는다. `home` 을 포함한 모션은 사람의 말이 있어야 하고
# (AGENTS.md 「마스터(클로드)」), 이 파일은 그 말을 대신하지 않는다. §9 리셋
# 4단계 중 3단계(home)는 그래서 여기 없고, 통과 뒤 사람이 친다.
#
# 사용:
#   scripts/preflight.sh          검사만. 아무것도 바꾸지 않는다
#   scripts/preflight.sh --fix    고칠 수 있는 것을 고친다(로봇은 여전히 안 건드림)
#
# `--fix` 가 하는 것: 고아 노드 정리 · `web-api` 재시작 · `main` fast-forward.
# 기본이 읽기 전용인 이유는 이 기계를 여러 세션이 공유하기 때문이다 — 남이
# 회차 도중일 수 있다. 상시로 쓸 것이면 `--fix` 를 붙여 별명으로 두면 된다.

set -uo pipefail

REPO="${ROKEY_REPO:-$HOME/ROKEY_P2_B2}"
WS="${ROKEY_WS:-$HOME/rokey_p2_ws}"
DOMAIN="${ROS_DOMAIN_ID:-60}"
COMPOSE_PROJECT="${ROKEY_COMPOSE_PROJECT:-rokey_p2_b2}"

FIX=0
[ "${1:-}" = "--fix" ] && FIX=1

FAILED=0
FIXED=0

pass() { printf '  [통과] %s\n' "$1"; }
fail() { printf '  [실패] %s\n' "$1"; FAILED=$((FAILED + 1)); }
warn() { printf '  [주의] %s\n' "$1"; }
info() { printf '  [정보] %s\n' "$1"; }
did()  { printf '  [조치] %s\n' "$1"; FIXED=$((FIXED + 1)); }
head2() { printf '\n== %s\n' "$1"; }

# ROS 환경. `set -u` 는 setup.bash 를 죽인다(AMENT_TRACE_SETUP_FILES) — 09-05·
# 09-07 에 세 번 물렸다. 그래서 이 구간만 -u 를 끈다.
setup_ros() {
  export ROS_DOMAIN_ID="$DOMAIN"
  export RMW_IMPLEMENTATION="${RMW_IMPLEMENTATION:-rmw_cyclonedds_cpp}"
  # `~/.bashrc` 가 SUBNET 을 export 하므로 `:-` 기본값은 절대 이기지 못한다 —
  # 첫 판에서 이 검사가 SUBNET 으로 돌았다. 스택은 LOCALHOST 로 뜨고(런북 5-9),
  # SUBNET 이면 남의 기계 노드까지 보여 중복 판정이 거짓 양성이 된다. 그래서
  # 물려받지 않고 덮어쓴다. 정말 넓혀야 하면 ROKEY_DISCOVERY_RANGE 로 준다.
  export ROS_AUTOMATIC_DISCOVERY_RANGE="${ROKEY_DISCOVERY_RANGE:-LOCALHOST}"
  set +u
  # shellcheck disable=SC1091
  [ -f /opt/ros/jazzy/setup.bash ] && source /opt/ros/jazzy/setup.bash >/dev/null 2>&1
  # shellcheck disable=SC1091
  [ -f "$WS/install/setup.bash" ] && source "$WS/install/setup.bash" >/dev/null 2>&1
  set -u
}

# 프로세스 검사는 이 한 형태만 쓴다. 문자 클래스가 자기 매칭을 끊는다.
# `pkill -f` 는 09-09 에 자기 셸을 세 번 죽였고 `pgrep -x` 는 comm 15자에서
# 잘린다(레슨런 master-pc.md §I-2). 개수로 세지 않는다.
running() {
  ps -eo pid,args | /bin/grep -E "$1" | /bin/grep -v '/bin/grep'
}

# 인쇄된 줄에서 숫자를 꺼내는 한 가지 형태. 부호와 지수를 통째로 가져온다.
# 앞판의 `[0-9.]+$` 는 `-0.005` 를 `0.005` 로, `1e-05` 를 `05` 로 읽었다 —
# 앞의 것은 노드가 닫아 둔 상태를 통과로 찍고, 뒤의 것은 사람이 보고 판단하는
# 화면에 55배 큰 값을 근거로 인쇄한다. 같은 함정을 09-10 에 다른 스크립트가
# `strip('- ')` 로 밟아 드라이버에 없는 결함을 문서 두 곳에 적었다가 철회했다.
number() { /bin/grep -oE '\-?[0-9]+\.?[0-9]*([eE][+-]?[0-9]+)?$'; }

# 비었거나 0 이하인가. `robot_control_node.py` 의 `_grip_thresholds` 는
# `value <= 0.0` 이면 서비스를 닫으므로 **음수는 「없음」과 같은 편이다.**
# tolerance·margin 은 mm 단위 소수라 `1e-05` 로 인쇄되는 크기고, 지수 표기는
# shell `case` 의 문자열 대조로 못 본다 — 숫자 비교는 awk 에 맡긴다.
nonpositive() { [ -z "$1" ] || awk -v v="$1" 'BEGIN { exit !((v + 0) <= 0) }'; }

head2 "1. 저장소"

if [ ! -d "$REPO/.git" ]; then
  fail "$REPO 가 git 저장소가 아니다"
else
  branch=$(git -C "$REPO" rev-parse --abbrev-ref HEAD 2>/dev/null)
  if [ "$branch" = "main" ]; then
    pass "작업트리가 main 이다"
  else
    # 런북 1-1. 이 트리로 compose·bringup 이 돌기 때문에 브랜치가 바뀌면
    # 엉뚱한 코드로 기동한다. 09-09 에 세 번 났다.
    fail "작업트리가 main 이 아니다 (지금 '$branch') — 되돌리십시오"
  fi

  git -C "$REPO" fetch -q origin 2>/dev/null || warn "origin fetch 실패(네트워크?)"
  local_sha=$(git -C "$REPO" rev-parse HEAD 2>/dev/null)
  remote_sha=$(git -C "$REPO" rev-parse origin/main 2>/dev/null)
  behind=$(git -C "$REPO" rev-list --count HEAD..origin/main 2>/dev/null || echo "?")

  if [ "$local_sha" = "$remote_sha" ]; then
    pass "origin/main 과 같다 (${local_sha:0:7})"
  elif [ "$branch" = "main" ] && [ "$behind" != "0" ] && [ "$behind" != "?" ]; then
    if [ "$FIX" = "1" ]; then
      if git -C "$REPO" pull --ff-only -q 2>/dev/null; then
        did "main 을 $behind 커밋 앞으로 당겼다 → $(git -C "$REPO" rev-parse --short HEAD)"
      else
        fail "$behind 커밋 뒤처졌는데 fast-forward 가 안 된다 — 사람이 봐야 한다"
      fi
    else
      fail "$behind 커밋 뒤처졌다 (--fix 로 당기거나 git pull --ff-only)"
    fi
  else
    warn "origin/main 과 다르다 — 앞서 있거나 갈라졌다"
  fi

  dirty=$(git -C "$REPO" status --porcelain 2>/dev/null | wc -l)
  if [ "$dirty" = "0" ]; then
    pass "작업트리가 깨끗하다"
  else
    # 남의 미커밋 작업일 수 있다. 지우지 않고 보고만 한다(레슨런 §I-35).
    warn "미커밋 항목 $dirty 개 — 남의 작업일 수 있으니 지우지 마십시오"
  fi
fi

head2 "2. 고아 ROS 노드"

ORPHANS="$REPO/scripts/ros_orphans.py"
if [ ! -f "$ORPHANS" ]; then
  fail "$ORPHANS 가 없다"
elif python3 "$ORPHANS" --check >/dev/null 2>&1; then
  pass "고아 없음"
else
  python3 "$ORPHANS" | /bin/sed -n '/^STALE/,$p' | /bin/sed 's/^/    /'
  if [ "$FIX" = "1" ]; then
    if python3 "$ORPHANS" --kill; then
      did "고아를 정리했다"
    else
      fail "고아 정리가 실패했다"
    fi
  else
    fail "고아가 남아 있다 (--fix 로 정리)"
  fi
fi

head2 "3. bringup"

setup_ros
info "ROS_DOMAIN_ID=$ROS_DOMAIN_ID RMW=$RMW_IMPLEMENTATION 탐색=$ROS_AUTOMATIC_DISCOVERY_RANGE"

if running 'bringup\.[l]aunch\.py' >/dev/null; then
  pass "bringup 이 떠 있다"
else
  fail "bringup 이 없다 — 회차를 시작할 수 없다"
fi

for pattern in 'robot_[c]ontrol_node' 'pick_and_[p]lace_worker' 'detection_[n]ode'; do
  name=${pattern//[\[\]]/}
  if running "$pattern" >/dev/null; then
    pass "프로세스 있음 — $name"
  else
    fail "프로세스 없음 — $name"
  fi
done

if ! command -v ros2 >/dev/null 2>&1; then
  fail "ros2 를 찾을 수 없다 — ROS 환경이 안 잡혔다"
else
  nodes=$(timeout 15 ros2 node list 2>/dev/null)
  if [ -z "$nodes" ]; then
    fail "ros2 node list 가 비었다 (도메인 $ROS_DOMAIN_ID)"
  else
    dupes=$(printf '%s\n' "$nodes" | /bin/sort | /bin/uniq -d)
    if [ -z "$dupes" ]; then
      pass "노드 이름 중복 없음"
    else
      # §2-3: 이름이 겹치면 /dsr01/dsr_api 를 잔재가 쥐고 데드락이 난다.
      fail "노드 이름이 겹친다: $(printf '%s' "$dupes" | tr '\n' ' ')"
    fi
  fi

  # §2-3 감별법. node info 는 응답하는데 param get 이 타임아웃이면 executor 가
  # 콜백을 안 돌리는 것이다 — 「살아 있다」로 읽으면 안 된다.
  if timeout 15 ros2 param get /robot_control_node gripper_grip_margin_m >/dev/null 2>&1; then
    pass "robot_control_node 가 파라미터에 응답한다 (데드락 아님)"
  else
    fail "robot_control_node 가 param get 에 응답하지 않는다 — 데드락 의심"
  fi

  # 재기동하면 사라지는 값들이다(§4·§14-2). 값은 실측이라 Git 에 없고(원칙 2)
  # `--fix` 도 채워 주지 않는다 — 알리기만 한다.
  #
  # 셋의 성격이 다르다. `robot_control_node.py:1169-1186` 은 empty·margin 이
  # `<= 0.0` 이면 **그리퍼 서비스를 닫는다.** 반면 `:1203-1214` 의 tolerance 는
  # 0 이면 `None` 으로 넘어가 **판정을 아무도 하지 않을 뿐**이고(응답에 폭 둘이
  # 실리고 화면이 뺄셈을 보여준다, #548) 서비스는 열려 있다. 처음 판에서 셋을
  # 한 덩어리로 묶어 tolerance 만 0 인 상태를 「실패」로 냈다 — 상수 이름이
  # 아니라 그 값을 읽는 코드가 성격을 정한다.
  blocking=""
  for key in gripper_empty_hand_width_m gripper_grip_margin_m; do
    value=$(timeout 15 ros2 param get /robot_control_node "$key" 2>/dev/null | number)
    nonpositive "$value" && blocking="$blocking $key"
  done
  if [ -z "$blocking" ]; then
    pass "그리퍼 서비스를 여는 임계값 둘이 주입돼 있다"
  else
    fail "그리퍼 서비스가 닫혀 있다 — 비었거나 0 이하:$blocking (ros2 param set 으로 재주입)"
  fi

  tolerance=$(timeout 15 ros2 param get /robot_control_node gripper_width_tolerance_m 2>/dev/null | number)
  if nonpositive "$tolerance"; then
    warn "gripper_width_tolerance_m 이 ${tolerance:-비어 있음} — 파지 성패를 아무도 판정하지 않는다(설계상 허용). 판정을 원하면 주입하십시오"
  else
    pass "gripper_width_tolerance_m = $tolerance (판정 활성)"
  fi

  for topic in /dsr01/joint_states /rokey/detections; do
    rate=$(timeout 12 ros2 topic hz "$topic" 2>/dev/null | /bin/grep -m1 -oE 'average rate: [0-9.eE+-]+' | number)
    if [ -n "$rate" ]; then
      pass "$topic $rate Hz"
    else
      fail "$topic 이 발행되지 않는다"
    fi
  done
fi

head2 "4. 컨테이너"

if ! command -v docker >/dev/null 2>&1; then
  warn "docker 가 없다 — 컨테이너 검사를 건너뛴다"
else
  for name in "${COMPOSE_PROJECT}-web-api-1" vision "${COMPOSE_PROJECT}-camera-1"; do
    status=$(docker inspect "$name" --format '{{.State.Status}}' 2>/dev/null)
    if [ "$status" = "running" ]; then
      pass "$name 이 running 이다"
    else
      fail "$name 이 running 이 아니다 (${status:-없음})"
    fi
  done

  # 런북 5-16 / 레슨런 §I-7. 노드가 새로 뜨면 게이트웨이는 이전 인스턴스의 높은
  # revision 에 묶여 웹이 「미관측」으로 남는다. `up -d` 로는 안 풀리고 restart 다.
  api_started=$(docker inspect "${COMPOSE_PROJECT}-web-api-1" --format '{{.State.StartedAt}}' 2>/dev/null)
  node_pid=$(running 'robot_[c]ontrol_node' | /bin/head -1 | /bin/awk '{print $1}')
  if [ -n "$api_started" ] && [ -n "$node_pid" ]; then
    api_epoch=$(date -d "$api_started" +%s 2>/dev/null || echo 0)
    node_epoch=$(date -d "$(ps -o lstart= -p "$node_pid" 2>/dev/null)" +%s 2>/dev/null || echo 0)
    if [ "$api_epoch" -ge "$node_epoch" ] && [ "$api_epoch" -gt 0 ]; then
      pass "web-api 가 robot_control_node 보다 나중에 떴다"
    elif [ "$FIX" = "1" ]; then
      if docker compose -p "$COMPOSE_PROJECT" restart web-api >/dev/null 2>&1; then
        did "web-api 를 재시작했다 (스테일 스냅샷 해소)"
      else
        fail "web-api 재시작이 실패했다"
      fi
    else
      fail "web-api 가 robot_control_node 보다 오래됐다 — 웹이 스테일이다 (--fix 로 재시작)"
    fi
  fi
fi

head2 "결과"

if [ "$FIXED" != "0" ]; then
  printf '  조치 %d건\n' "$FIXED"
fi
if [ "$FAILED" = "0" ]; then
  printf '  통과. 회차를 시작해도 된다.\n'
  printf '  다음은 사람이 칩니다 — §9 리셋 3단계 home 은 로봇을 움직이므로 이 파일이 하지 않습니다.\n'
  exit 0
fi
printf '  실패 %d건. 위를 해소하기 전에는 회차를 시작하지 마십시오.\n' "$FAILED"
exit 1
