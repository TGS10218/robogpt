# doosan-robot2 (jazzy) 소스 — 참고 사본과 우리 스택에 필요한 것

> **참고용 원본 소스의 위치와, 그 안에서 우리 제어 평면(estop·jog·상태·알람)이 기대는 줄들의 색인.**
> 작성: 마스터(클로드2), 2026-09-06 23:0x. 대조 1차: 커글(대타) 09-06 22:xx(빌드본 직접 대조), 재확인: 마스터(클로드2)(`diff -rq`·`cmp`).
> 규범이 아니라 **소스 관측**입니다. 튜터 질의·결정 큐에서 「어느 파일 몇 줄」을 인용할 때 이 문서를 쓰십시오.

| 항목 | 값 |
| --- | --- |
| 업스트림 | `https://github.com/DoosanRobotics/doosan-robot2` 브랜치 **`jazzy`**(원격 브랜치는 `humble`·`jazzy` 둘뿐), 커밋 **`816ecb5d1c2599303eaf9540216afa03552f80ad`** = 2026-09-06 23:0x 시점 `refs/heads/jazzy` 헤드(`git ls-remote` 로 확인), 커밋 일시 2026-04-23 11:18:18 +0000, 작성자 `github-actions[bot]` 「chore: release 20260423」, `dsr_controller2/package.xml` 2.33.0, README 「ROS2(Jazzy) environment」 |
| 로컬 사본 | **`~/reference/doosan-robot2-jazzy`** (마스터 PC, 저장소 밖, `--depth 1`, 511 MB). **읽기 전용** — 어떤 워크스페이스 `src/` 에도 넣지 않고 `colcon build` 하지 않는다(패키지 이름이 빌드본과 겹쳐 충돌). `AMENT_PREFIX_PATH`·compose·scripts 어디에도 참조 없음(09-06 확인) |
| 우리 빌드본 | `~/cobot2_ws/src/doosan-robot2` = **ROKEY-SPARK 포크** `https://github.com/ROKEY-SPARK/doosan-robot2_jazzy` 브랜치 `main`, 커밋 `31750d68ed2855c780a8169c39aadb0a2cd80e1f`(2026-07-10 16:43 +0900 「Point the clone instruction at this fork」) — bringup(`m0609_rg2_bringup`)이 쓰는 것 |
| 대조 결과 | `.git` 제외 **다른 파일 2개**: 루트 `README.md`(클론 안내), `dsr_common2/imp/DSR_ROBOT2.py`(**코드 3줄**, §1). `dsr_controller2.cpp`·`dsr_hw_interface2.cpp`·`DRFC.h`·`DRFLEx.h` 는 `cmp` **바이트 동일** → 아래 줄 번호는 양쪽에서 같다 |
| 갱신법 | `git -C ~/reference/doosan-robot2-jazzy pull` 뒤 이 표의 커밋을 고친다. 참고 사본은 저장소에 넣지 않는다(레슨런 0906 §16) |

## 0. 출처·검증 방법 — 인용은 「파일:줄 @816ecb5」

- 받은 명령(마스터 PC, 2026-09-06 22:5x): `git clone --depth 1 --branch jazzy https://github.com/DoosanRobotics/doosan-robot2.git ~/reference/doosan-robot2-jazzy`
- 브랜치·커밋 증명: `git -C ~/reference/doosan-robot2-jazzy rev-parse --abbrev-ref HEAD` → `jazzy` · `git ls-remote --heads https://github.com/DoosanRobotics/doosan-robot2.git jazzy` → `816ecb5d1c2599303eaf9540216afa03552f80ad refs/heads/jazzy`(2026-09-06 23:0x 실행, 클론 HEAD 와 일치)
- **이 문서의 모든 `파일:줄` 은 그 커밋 기준**이다. 업스트림이 갱신되면 줄이 밀리므로, 인용할 때 `@816ecb5` 를 같이 적는다.
- 포크 대조 명령: `diff -rq -x .git ~/reference/doosan-robot2-jazzy ~/cobot2_ws/src/doosan-robot2` → 다른 파일 2개(`README.md`, `dsr_common2/imp/DSR_ROBOT2.py`) · `cmp` 로 `dsr_controller2/src/dsr_controller2.cpp`·`dsr_hardware2/src/dsr_hw_interface2.cpp`·`dsr_common2/include/DRFC.h`·`DRFLEx.h` 바이트 동일 확인. 1차 대조 커글(대타) 09-06 22:xx(빌드본 직접 클론), 재확인 마스터(클로드2) 09-06 23:0x.
- 이 문서가 보증하지 않는 것: `libDRFL` 바이너리 내부 동작(캐시·RPC), 컨트롤러 펌웨어(DRCF) 쪽 동작. 그것은 두산 매뉴얼(User/Programming Manual V3.2.0, API Manual V1.32 — [`doosan-m0609-rg2.md`](doosan-m0609-rg2.md))과 튜터 몫.

### 0-1. **왜 그렇게 짰나」는 클론으로 못 본다 — 업스트림 이력으로 본다**

우리 클론은 **`--depth 1`** 이다. `git log` 가 **커밋 하나**(`816ecb5 chore: release 20260423`, github-actions bot)뿐이라 **`git blame` 이 아무것도 주지 않는다.** 09-07 에 이것 때문에 「이유는 소스로 알 수 없다 → 사람에게만 물을 수 있다」로 닫을 뻔했다. **틀렸다.** 안 되는 것은 **우리 스냅샷**이지 소스가 아니다.

**업스트림에는 이력이 있다**(2026-09-07 기준 커밋 14만). 네트워크만 있으면 `gh` 로 읽힌다.

**① 그 줄이 언제 지금 모양이 됐나 — blame**

```bash
gh api graphql -f query='
{ repository(owner:"DoosanRobotics", name:"doosan-robot2") {
    object(expression:"jazzy") { ... on Commit {
      blame(path:"dsr_controller2/src/dsr_controller2.cpp") {
        ranges { startingLine endingLine commit { oid committedDate messageHeadline } } } } } } }'   --jq '.data.repository.object.blame.ranges[]
        | select(.startingLine <= 3083 and .endingLine >= 3075)
        | "줄 \(.startingLine)-\(.endingLine)  \(.commit.oid[0:8])  \(.commit.committedDate[0:10])  \(.commit.messageHeadline)"'
```

**② 그 커밋 전에는 어땠나 — 부모 시점 파일을 통째로 받는다**

```bash
P=$(gh api repos/DoosanRobotics/doosan-robot2/commits/<oid> --jq '.parents[0].sha')
gh api "repos/DoosanRobotics/doosan-robot2/contents/<경로>?ref=$P" --jq '.content' | base64 -d > /tmp/pre.cpp
grep -n "<찾는 것>" /tmp/pre.cpp
```

**③ 그 파일의 커밋 목록** — `gh api "repos/.../commits?path=<경로>&sha=jazzy&per_page=100"`

**09-07 에 이것으로 얻은 것.** `:3075`·`:3083` 의 주석이 `830bcda8`(2026-01-09 "Refactor controller (#215)")에서 **처음부터 주석으로** 들어왔고, **부모 커밋의 같은 코드가 활성이었으며 그 위에 이유가 주석으로 적혀 있었다**(§5-0-4). 「왜 껐나」가 **소스로 닫혔다.**

**규칙.** **「소스로는 알 수 없다」를 쓰기 전에 위 셋 중 하나는 돌린다.** 돌리고도 안 나오면 **그때 「돌린 명령」을 문장 옆에 적는다.** 「알 수 없다」와 「안 해 봤다」는 다르다.

**한계.** 벤더가 **squash 해서 릴리스**하면 업스트림 이력도 의미가 줄어든다. 그리고 **주석의 「이유」는 개발자 서술이지 명세가 아니다** — 여전히 매뉴얼·튜터로 교차 확인한다.

## 1. 포크와 업스트림의 차이 — `DSR_ROBOT2.py` 3줄

| 줄 | 업스트림 `816ecb5` | 포크 `31750d6` | 뜻 |
| --- | --- | --- | --- |
| `:43` | `_srv_name_prefix = ''` | `_srv_name_prefix = 'dsr_controller2/'` | **이 한 줄로 우리 스택이 돈다.** 컨트롤러는 `dsr_controller2.cpp:317` 에서 `svc_prefix_ = get_node()->get_name() + "/"` 로 서비스를 `…/dsr_controller2/motion/…` 에 등록한다. 업스트림 그대로면 파이썬 클라이언트(교육장 스크립트·`DSR_ROBOT2`)는 `/dsr01/motion/…` 을 찾아 아무것도 못 만난다 |
| `:104` | `create_client(SetSingularityHandlingForce, …)` | `create_client(SetSingularHandlingForce, …)` | 실제 srv 파일은 `dsr_msgs2/srv/SetSingularHandlingForce.srv`(`CMakeLists.txt:82`). 업스트림 이름은 미정의 심볼이고 모듈 최상위라 **`import DSR_ROBOT2` 자체가 `NameError`** |
| `:6669` | 같음(클래스 판) | 같음 | 위와 동일 |

남은 결함(양쪽 공통): `:104` 의 경로는 `motion/set_singularity_handling_force` 인데 컨트롤러 등록은 `dsr_controller2.cpp:2449` 의 `motion/set_singular_handling_force` — 타입만 고치고 경로는 안 고쳤다. 우리가 안 쓰는 서비스라 영향 없음.

**튜터 질의·큐 32 에 붙일 한 줄:** 「`dsr_controller2`·`dsr_hardware2`·`dsr_msgs2` 는 업스트림 jazzy `816ecb5` 와 바이트 동일. `DSR_ROBOT2.py` 만 3줄 다르고(`_srv_name_prefix`, `SetSingularHandlingForce` ×2), **`move_stop` 래퍼 부재는 양쪽 동일**.」 — 「전부 동일」이라 적으면 나중에 업스트림을 그대로 받은 사람이 `_srv_name_prefix` 에서 막힌다.

## 2. 이름 규약 — 어디에 무엇이 뜨나

- 네임스페이스는 launch 인자 `name`(기본 `dsr01`) → 모든 것이 `/dsr01/…`. 컨트롤러 노드 이름 `dsr_controller2` → **서비스는 `/dsr01/dsr_controller2/<묶음>/<이름>`** (`dsr_controller2.cpp:317`).
- 서비스 묶음과 수(`svc_prefix_ + "…"` 등록 기준): `motion/` 29 · `system/` 14 · `aux_control/` 19 · `realtime/` 16 · `force/` 23 · `io/` 10 · `plc/` 9 · `drl/` 5 · `tool/` 5 · `tcp/` 4 · `modbus/` 4.
- 우리가 쓰거나 써야 할 서비스(등록 줄): `system/set_robot_mode` `:2402` · `system/get_robot_mode` `:2403` · **`system/get_robot_state` `:2406`** · `system/set_safe_stop_reset_type` `:2410` · **`system/get_last_alarm` `:2411`** · **`system/set_robot_control` `:2413`** · `motion/move_joint` `:2419` · `motion/move_line` `:2420` · `motion/move_wait` `:2428` · **`motion/jog` `:2429`** · `motion/move_pause` `:2431` · **`motion/move_stop` `:2432`** · `motion/move_resume` `:2435` · **`motion/move_home` `:2442`** · `motion/check_motion` `:2443` · `aux_control/get_current_posj` `:2454` · `aux_control/get_current_posx` `:2458`.
- 토픽(컨트롤러 노드 네임스페이스 `/dsr01/` 아래): **`error`**(`dsr_msgs2/msg/RobotError`, 큐 100, `:2384`) · **`robot_disconnection`**(`dsr_msgs2/msg/RobotDisconnection`, `:2385` — DRFL 연결이 끊기면 `OnDisConnected` `:3197-3208` 이 연결을 닫고 빈 메시지를 한 번 낸다) · 스트림 구독 `<prefix>servoj_stream`·`speedj_stream`·`…_rt_stream` 등(`:2389-2399`). `/dsr01/joint_states` 는 ros2_control 의 `joint_state_broadcaster`(100 Hz).
- **`RobotState.msg` 는 정의만 있고 퍼블리셔가 없다**(`create_publisher<dsr_msgs2::msg::RobotState>` 0건). 상태는 서비스로만.

## 3. 정지 — 무엇이 실제로 컨트롤러에 닿나

- `dsr_msgs2/srv/MoveStop.srv`: `int32 stop_mode` — 주석 원문 「`DR_QSTOP_STO(0)` : Quick stop (Stop Category 1 without STO(Safe Torque Off)」「`DR_QSTOP(1)` : Quick stop (Stop Category 2)」「`DR_SSTO(2)` : Soft Stop」「`DR_HOLD(3)` : HOLD stop」. `DRFC.h:426-430` 의 enum 은 `STOP_TYPE_QUICK_STO = 0, STOP_TYPE_QUICK, STOP_TYPE_SLOW, STOP_TYPE_HOLD, STOP_TYPE_EMERGENCY = STOP_TYPE_HOLD`. → **srv 주석의 「without STO」와 enum 이름 `QUICK_STO` 가 서로 맞지 않는다** — 어느 쪽이 실제 동작인지는 튜터·매뉴얼(큐 20·32) 몫이고 여기서 정하지 않는다.
- 컨트롤러 `move_stop_cb` `:750-753`: `res->success = Drfl->stop((STOP_TYPE)req->stop_mode)` — 한 줄, 다른 검사 없음.
- **`DSR_ROBOT2.py` 에는 `move_stop`/`stop` 래퍼가 없다**(`grep -c "def move_stop\|motion/move_stop"` → 0, 업스트림·포크 동일). 그래서 우리 `ros2/rokey_p2_robot/rokey_p2_robot/dsr.py:9-11` 주석대로 `_halt` 는 `jog(axis, 0)` 만 남는다(큐 32, [#314 P1 대비](../../inbox/주제/robot-stop-미동작/P1대비-원인.md)).
- **`move_stop_cb` 는 로그를 한 줄도 안 찍는다.** `movej_cb` `:431-433` 은 `RCLCPP_INFO` 를 무조건 찍고, `move_home_cb` `:823-828` 은 `#if (_DEBUG_DSR_CTL)` 안에서만 찍는데 그 매크로는 `dsr_controller2/include/dsr_controller2/dsr_controller2.hpp:240` 에서 **`#define _DEBUG_DSR_CTL 0`** 이다. `move_stop_cb` 에는 그 debug 블록조차 없다. → **bringup 터미널·`/rosout` 로는 정지 명령의 도달을 볼 수 없다**(9/7 §4 의 A·B 터미널). 큐 32 로 `MoveStop` 을 직접 부르면 도달 확인은 **응답으로만** 된다. M10-e 의 「컨트롤러 로그가 `movej_cb()` 만 찍는다」는 이 사실이지 호출 미도달의 근거가 아니다.
- **`move_stop` 만 별도 콜백 그룹이다.** `:2387` `cb_group_ = create_callback_group(MutuallyExclusive)` 를 넘기는 서비스는 `:2435` 의 `move_stop` 하나뿐(전수 확인, 나머지는 노드 기본 그룹). **다만 실제 선점 여부는 실행기가 `MultiThreadedExecutor` 인지에 달렸고 그 선택은 `controller_manager` 쪽이라 이 저장소로는 확정되지 않는다.** 드라이버 개발자의 의도로 읽지 않는다. (부수: `:2435` 한 줄에 `m_nh_srv_move_resume` 대입이 붙어 있고 `:2437` 에서 같은 변수에 다시 대입 — 앞 객체는 즉시 파괴)
- 서비스를 직접 치는 본보기: `dsr_tests/test/test_cli_dsr_system.py:764-787` — `create_client(MoveStop, "motion/move_stop")`, `stop_mode = 2`(Soft Stop). P1 도 같은 길이었다.
- **매뉴얼 근거와 `stop_mode` 0 의 소스↔매뉴얼 불일치(0 = 「내부 예약」 vs `STOP_TYPE_QUICK_STO`), 정지 콜백 무로그·범위 검사 없음·별도 콜백 그룹은 [`doosan-m0609-rg2.md` §7](doosan-m0609-rg2.md)(#328) 에도 있다.**

### 3-2. `system/servo_off` — 두 번째 정지 경로, `move_stop` 과 **정반대의 성질**

09-07 12:3x 에 한현준이 튜터 확인 매뉴얼에서 찾아 **실기 3단계를 성공**시켰다. 그 뒤 이 경로가 비상정지 후보가 됐다(큐 41).

- **등록 줄은 `system/` 아래다** — `servo_off :2412` · `set_robot_control :2413` · `get_robot_state :2406`. **`motion/move_stop :2432` 과 접두사가 다르다.** 클라이언트 경로를 틀리기 쉬운 자리다.
- **`ServoOff.srv`**: `int8 stop_type`, 상수를 메시지에 박아 둔다 — `STOP_TYPE_QUICK_STO=0` · `QUICK=1` · `SLOW=2` · **`HOLD=3`** · **`EMERGENCY=3`**. 즉 `stop_type: 3` 이 비상정지다.
- **`servo_off_cb` `:402-407` 원문**:

```cpp
RCLCPP_INFO(rclcpp::get_logger("dsr_controller2"),"servo_off_cb() called and calling Drfl->servo_off()");
Drfl->servo_off((STOP_TYPE)req->stop_type);
res->success = true;
```

**`Drfl->servo_off()` 의 반환값을 받지도 않는다.** `res->success` 가 무조건 `true` 다.

**`move_stop_cb` 와 정확히 반대다.** 두 경로의 성질을 바꿔 표로 둔다.

| | `motion/move_stop` | `system/servo_off` |
| --- | --- | --- |
| 응답 `success` | **`Drfl->stop()` 의 반환값**(`:750-753`) | **상수 `true`** |
| 컨트롤러 로그 | **한 줄도 안 찍음**(§3) | **`RCLCPP_INFO` 를 찍음**(`:404`) |
| 도달 확인 수단 | 응답뿐 | 로그 + `get_robot_state` |
| 성공 확인 수단 | 응답 | **`get_robot_state` 재조회뿐** |

→ **`servo_off` 로 바꾸면 응답의 정보량이 줄고 로그 증적이 는다.** 어느 쪽을 쓰든 **성공 판정은 상태로** 해야 한다.

- **`set_robot_control_cb` `:409-414` 도 같은 형태다** — `Drfl->set_robot_control(…)` 뒤 무조건 `success = true`. 즉 **3단계 중 1단계와 3단계 둘 다 응답이 무의미**하다. `get_robot_state_cb` `:344-351` 만 `res->robot_state = Drfl->get_robot_state()` 로 실제 값을 싣는다(그 `success` 도 상수지만 값이 따로 오므로 무방).


- **전수를 셌다 — 그런 콜백은 정확히 다섯이고, 다섯이 다 안전 상태를 바꾸는 서비스다**(감사관 09-08 05:5x).
  `dsr_controller2.cpp` 의 서비스 콜백 **146개** 중 **`Drfl->…` 의 반환을 버리고 `success = true` 만 세우는 것이 5개**다.
  나머지 **131개는 반환을 쓰거나 분기**하고, 파일 전체에 **`success = false` 가 36곳**이다 —
  **이 다섯은 이 컨트롤러의 문체가 아니라 예외다.**

  | 줄 | 콜백 | ROS 서비스 | 우리 코드가 부르나 |
  | --- | --- | --- | --- |
  | `:382` | `set_safe_stop_reset_type_cb` | `system/set_safe_stop_reset_type` | 0건 |
  | `:402` | `servo_off_cb` | `system/servo_off` | **44건** |
  | `:409` | `set_robot_control_cb` | `system/set_robot_control` | **5건** |
  | `:416` | `change_collision_sensitivity_cb` | `system/change_collision_sensitivity` | 0건 |
  | `:423` | `set_safety_mode_cb` | `system/set_safety_mode` | 0건 |

  **우리가 부르는 둘은 이미 코드가 알고 있다** — `robot_control_node.py:41` 이 모듈 docstring 에,
  `:519` 가 「`servo_off_cb` answers `success=true` unconditionally — **the state is the verdict**」로 적어 뒀다.
  **이 항목의 값은 「닫혔다」는 것이다** — 안 부르는 셋도 같은 성질이니, **나중에 `set_safety_mode` 를
  쓰게 되면 그때도 응답으로 판정하면 안 된다.** 그리고 **이 다섯 말고는 없다.**
- **파이썬 래퍼**: `DSR_ROBOT2.py` 에 `servo_off` 도 `set_robot_control` 도 **없다.** `get_robot_state` 만 `:711` 에 있다. `move_stop` 과 같은 상황이라 앞의 둘은 **직접 서비스 클라이언트**로 가야 한다.
- **복구 값은 상태에 따라 갈린다** — `SAFE_OFF → 3` · `SAFE_STOP → 2` · `SAFE_OFF2 → 5`(§5 의 `SetRobotControl.srv` 표). **실기에서 본 것은 `SAFE_OFF`(3) 한 갈래뿐이다.**
- **여기에 §5 의 자동 서보온 잠복이 겹친다** — `servo_off(3)` 뒤 로봇 상태가 정확히 `SAFE_OFF` 이고, 컨트롤러 콜백이 새 `GRANT` 를 보면 `:3127` → `:3081` 로 **스스로 서보온한다.** 정지가 명령 없이 풀린다. 판정 창이 끝난 뒤에 올 수 있으므로 **보류 감시가 따로 필요**하다.

**실기 원문(09-07, `~/.ros/log/2026-09-07-12-26-53-…`)** — 세 호출 사이 간격은 사람 조작 시간이다.

| 시각 | 로그 |
| --- | --- |
| 12:28:09 | `servo_off_cb() called and calling Drfl->servo_off()` |
| 12:28:48 | `get_robot_state_cb() called and calling Drfl->get_robot_state()` |
| 12:29:47 | `set_robot_control_cb() called and calling Drfl->set_robot_control_cb()` |
| 12:29:49 | `[callback OnLogAlarm] (1,1037)` = 마스터링 필요 |

`get_robot_state_cb` 는 **호출만 찍고 반환값은 안 찍는다.** 그래서 12:28:48 에 읽은 값이 로그 어디에도 없다 — **값을 남기려면 우리가 토픽이나 스냅샷으로 빼야 한다.**

**주의: 이 시험은 팔이 멈춘 상태에서 했다.** 같은 세션의 모션 호출이 0건이고 자세가 불변이다. **모션 중 처짐량은 여전히 0건 측정**이다.

## 4. `jog` — 연속 조그, 그리고 모드

- `dsr_msgs2/srv/Jog.srv`: `jog_axis` 0~5 = JOINT 1~6, 6~11 = TASK X,Y,Z,rx,ry,rz · `move_reference` 0 BASE / 1 TOOL · `speed` [%] **+ 전진, 0 = 정지, − 후진**, 「single jog speed = (250 mm/s) × speed[%]」. 즉 **거리 인자가 없는 연속 조그** — 우리 `dsr.py:119-152` 는 `posx` 를 폴링해 거리에 닿으면 `jog(…, 0)` 으로 세운다.
- 컨트롤러 `jog_cb` `:730-735`: `Drfl->jog((JOG_AXIS)axis, (MOVE_REFERENCE)ref, speed)` — p3020 의 J4 만 예외, **로봇 모드 검사 없음**.
- 파이썬 `jog()` `DSR_ROBOT2.py:4039`: 타입 검사 뒤 `motion/jog` 서비스를 `spin_until_future_complete` 로 동기 호출.
- **모드**: 하드웨어 인터페이스가 기동 때 `SetRobotMode(ROBOT_MODE_AUTONOMOUS)` (`dsr_hw_interface2.cpp:279`), 컨트롤러는 SAFE_OFF 첫 복구 때 다시 AUTONOMOUS(`dsr_controller2.cpp:3082`). ROS 층 어디에서도 MANUAL 로 바꾸지 않는다. `system/set_robot_mode`(0 MANUAL · 1 AUTONOMOUS · 2 MEASURE, `SetRobotMode.srv`) 는 있다. → 큐 28 가설(「조그는 수동 모드용」, API Manual §2.2.4)의 소스 쪽 근거.

## 5. 상태·알람·연결 — 큐 31·33 이 기대는 줄

- **`system/get_robot_state`** `:348-351` → `Drfl->get_robot_state()`; `DRFLEx.h:987` `get_robot_state() { return _get_robot_state(_rbtCtrl); }` — 구현은 `libDRFL` 바이너리라 캐시인지 RPC 인지 소스로는 알 수 없다(큐 31 폴링 지침 「10 Hz 이하로 시작」 그대로).
- 값(`GetRobotState.srv` 주석 = `DRFC.h:133-148` enum): 0 INITIALIZING · 1 STANDBY · 2 MOVING · **3 SAFE_OFF** · 4 TEACHING · **5 SAFE_STOP** · **6 EMERGENCY_STOP** · 7 HOMMING · 8 RECOVERY · **9 SAFE_STOP2** · **10 SAFE_OFF2** · 11~14 RESERVED · 15 NOT_READY. 「정지/비상」으로 볼 값 = 3·5·6·9·10.
- **컨트롤러의 자동 복구**(`OnMonitoringStateCB` `:3056-3100`, `g_bHasControlAuthority` 일 때만): SAFE_STOP → `set_safe_stop_reset_type(DEFAULT)` + `set_robot_control(CONTROL_RESET_SAFET_STOP)` · SAFE_OFF → **기동 뒤 첫 한 번만**(`init_state`) `CONTROL_SERVO_ON` + AUTONOMOUS · SAFE_STOP2 → `CONTROL_RECOVERY_SAFE_STOP` · SAFE_OFF2 → `CONTROL_RECOVERY_SAFE_OFF` · **EMERGENCY_STOP → 아무것도 안 함**. 그리고 `g_stDrState.nRobotState` 갱신. → **정정(09-07 13:0x)**: 초고는 「기동 뒤 첫 한 번만 돌고 그 뒤엔 서보온하지 않는다」고 적었다. **틀렸다.** `init_state = FALSE`(`:3084`)는 `g_bHasControlAuthority` 가드(`:3079`) **안쪽**이라 플래그가 거짓이면 **소비되지 않는다.** 그리고 그 플래그는 **거의 항상 거짓**이다 — 권한 GRANT 는 `dsr_hw_interface2:200-211` 의 람다가 먼저 받고, `dsr_controller2::on_configure:133-135` 가 **그 뒤에** 콜백을 덮어쓰므로 컨트롤러는 GRANT 를 본 적이 없다(`hpp:520` `FALSE` 유지). **따라서 자동 서보온은 무장된 채 남아 있고**, 나중에 컨트롤러 콜백이 새 GRANT 를 보는 순간 로봇이 SAFE_OFF 면 `:3127` → `:3081` 로 **스스로 서보온한다.** `servo_off(3)` 비상정지 뒤가 정확히 그 상태다 — 큐 41·42, [작업기록 1220](../../inbox/주제/마스터PC-작업기록/2026-09-07_1220_실기-접근권한-미보유-알람1020-감시결함.md) §2-3. 원격 복구는 **`system/set_robot_control` 3**(`CONTROL_RESET_SAFET_OFF` = `CONTROL_SERVO_ON`, `DRFC.h:160-162`) 또는 펜던트 — 큐 33.
- `SetRobotControl.srv` 값: 0 INIT_CONFIG · 1 ENABLE_OPERATION · 2 RESET_SAFET_STOP(SAFE_STOP→STANDBY) · **3 RESET_SAFET_OFF(SAFE_OFF→STANDBY)** · 4 RECOVERY_SAFE_STOP · 5 RECOVERY_SAFE_OFF · 6 RECOVERY_BACKDRIVE · 7 RESET_RECOVERY. 컨트롤러 `set_robot_control_cb` `:409-413` 은 `Drfl->set_robot_control(…)` 뒤 **무조건 `success = true`** → 결과는 `get_robot_state` 재조회로만 안다([9/7 프로젝트 §4 D](../planning/project-0907.md) 그대로).
- 알람: `OnLogAlarm` `:3146-3195` — level 1 INFO / 2 WARN / 3 ERROR 로 RCLCPP 로그 + `RobotError{level,group,code,msg1~3}` 를 `error` 토픽에 publish. **`system/get_last_alarm`** `:389-396` → `Drfl->get_last_alarm()` 의 `level/group/index/param[3]`(코드 = `index`). 09-06 의 1020(「Homing 모드 완료」, 정보)이 이 경로로 찍혔다.
- 연결 끊김: `OnDisConnected` `:3197-3208` — 「Disconnected.. Please check out Ethernet Cable..」 로그 + `close_connection()` + `robot_disconnection` 1건. 웹 `link` 를 만들 때 이 토픽을 구독하면 「노드 생존 ≠ 로봇 연결」(레슨런 0906 §19)의 한쪽을 닫을 수 있다 — 결정은 큐 31.

### 5-0. **소스가 예측한 침묵이 실기에서 확인됐다** (09-07 16:03) — 그리고 30분 안에 성격이 다른 정지가 하나 더 났다

위의 「**`EMERGENCY_STOP` → 아무것도 안 함**」(`:3064-3066` 이 `// popup` + `break`)은 서술이 아니라 **관측**이 됐다.

#### 사건 1 — 물리 E-Stop (16:03), **로그 0줄**

16:03:38 에 `move_joint`(J3 상대 +31°, `vel 20`) 가 도는 중, **이동 구간에 충돌이 예상되어 한현준이 펜던트 물리 E-Stop 을 눌렀다**(본인 진술). 팔은 목표 124.9° 에 못 가고 **116.71° 에서 섰다**. `movej` 응답 `success=False`.

그 bringup 로그의 **16:03:30 ~ 16:05:00 전 구간**을 뒤진 결과다.

| 찾은 것 | 결과 |
| --- | --- |
| `ROBOT_STATE` | **0줄** (로그 전체의 마지막은 14:43 기동 때의 `SAFE_OFF → STANDBY`) |
| `OnLogAlarm` | **0줄** |
| `Access control` | **0줄** |
| `system/get_last_alarm` | **`(level 0, group 0, index 0)`** — 안전 컨트롤러 알람도 없음 |

**보인 경로는 `system/get_robot_state` 폴링 하나뿐이었다.**

```text
16:04:03   6  STATE_EMERGENCY_STOP   ← 이 값이 유일한 증거였다
16:04:4x   3  STATE_SAFE_OFF          ← 버튼 해제
16:08:12   1  STATE_STANDBY           ← set_robot_control 3 로 복구
```

**큐 31(「물리 E-Stop 을 ROS·웹이 못 본다」)은 이제 정황이 아니다.** 09-06 은 「알람 0건이었다」였는데, 이번에는 **E-Stop 시점을 알고 그 구간을 뒤졌는데도 0줄**이다. **폴링을 안 돌리면 웹은 E-Stop 을 영원히 모른다.**

#### 사건 2 — 안전기능 트립 (16:11), **알람이 있다.** 원인 미확정

복구 3분 뒤 같은 노드로 `home` 을 보냈더니 **399 ms 만에 섰고** 알람이 떴다.

```text
[callback OnLogAlarm]  level : 2   group : 5   index : 7056
```

`DRFC.py:684` → **`OPERATION_SAFETY_FUNCTION_SOS_VIOLATION`**(Safe Operating Stop 위반). **오늘 다른 알람 셋(`1037`)이 전부 level 1 INFO 인 데 비해 이것은 level 2 WARN 이고 group 5(안전 컨트롤러)다.**

**두 사건은 성격이 다르다. 섞으면 안 된다.**

| | 16:03 | 16:11 |
| --- | --- | --- |
| 무엇 | 물리 E-Stop, **사람이 누름**(진술 있음) | **안전기능 트립**, 진술 없음 |
| 알람 | **0** | **`(2, 5, 7056)`** |
| 상태 | 6 → 3 | 3 |

**알람의 유무가 「사람이 눌렀나 / 기능이 걸렸나」를 가른다.** 이것이 이 두 사건에서 얻은 실용 규칙이다.

**아직 모르는 것 — 여기서 사실로 승격하지 않는다.**

- **왜 걸렸는가.** 같은 `home` 경로가 오늘 세 번(14:50 · 15:18 · 15:35) 무사했다. 그 사이에 새로 생긴 유일한 변수는 **16:03 의 E-Stop** 이다. 「물리 E-Stop 뒤에는 `set_robot_control 3` 으로 `STANDBY` 에 닿아도 안전 컨트롤러 상태가 다 안 풀린다」가 유력하나 **확인 안 됐다.** 시작 자세가 116.7° 라 속도가 더 붙었다는 대안도 남아 있다.
- **어느 축·어느 한계인지.** `param` 셋이 **전부 빈 문자열**이라 기계에서 안 나온다. ~~펜던트 화면이 유일한 출처다.~~ → **정정(09-07 17:4x)**: **펜던트에도 없었다**(공마3 현장 확인). `7056` 은 **ROS 쪽에만** 있었다 — 컨트롤러 콜백 로그와 `get_last_alarm` 에는 보이는데 **펜던트 화면에는 안 떴다.** **어느 축·어느 한계인지는 이제 알 방법이 없다.** §5-0-5 참조.

**절차에 주는 것.** [SOP §5-5](../operations/field-sop.md) 는 복구 판정을 「`get_robot_state` 재조회로 1 확인」으로 둔다. **16:08 에 그 판정을 통과했는데 3분 뒤 움직이자 트립했다.** 즉 **`state = 1` 은 「움직여도 된다」의 충분조건이 아니다.** 원인이 확정되면 §5-5 를 고쳐야 한다 — 확정 전에 문구를 바꾸지 않는다.

#### 5-0-1. **`7056` 의 기전 — 복구에 단계가 하나 빠져 있다** (소스, 가설)

**`SOS` 는 위반 코드가 아니라 안전 컨트롤러의 상태다.** `DRFC.h:709-730` 의 `SAFETY_STATE` 는 **모드마다 SOS 와 MOVE 를 쌍으로** 갖는다.

```text
SAFETY_STATE_JH_SOS   /* jog & homming SOS */   ↔  SAFETY_STATE_JH_MOVE
SAFETY_STATE_RV_SOS   /* recovery SOS      */   ↔  SAFETY_STATE_RV_MOVE
SAFETY_STATE_SW_SOS   /* standalone ws SOS */   ↔  SAFETY_STATE_SW_RUN
SAFETY_STATE_VD_SOS   /* violation detected SOS */
```

**SOS = 「서 있어야 하는 상태」**이고 안전 컨트롤러가 그것을 감시한다. `SOS_VIOLATION`(7056)은 **그 상태인데 움직였다**는 뜻이다.

**SOS 에서 나오는 이벤트가 따로 있다.** `SetSafetyMode.srv`:

| `safety_mode` | 0 MANUAL · **1 AUTONOMOUS** · 2 RECOVERY · 3 BACKDRIVE · 4 MEASURE · 5 INITIALIZE |
| --- | --- |
| `safety_event` | 0 ENTER · **1 MOVE** · 2 STOP |

**★ 드라이버는 그 호출을 주석 처리해 두었다.** 자동 복구 갈래 **두 곳 모두**, `set_robot_control` 바로 **다음 줄**이다.

```cpp
3073:  case STATE_SAFE_STOP:
3074:      set_safe_stop_reset_type(...) + set_robot_control(CONTROL_RESET_SAFET_STOP)
3075:      // Drfl->set_safety_mode(SAFETY_MODE_AUTONOMOUS, SAFETY_MODE_EVENT_MOVE);   ← 죽어 있다

3081:  case STATE_SAFE_OFF:
3082:      set_robot_control(CONTROL_SERVO_ON) + set_robot_mode(AUTONOMOUS)
3083:      // Drfl->set_safety_mode(SAFETY_MODE_AUTONOMOUS, SAFETY_MODE_EVENT_MOVE);   ← 죽어 있다
```

**그래서 09-07 의 순서가 설명된다.**

```text
16:03  E-Stop               → 안전 컨트롤러가 SOS 계열로 들어감
16:08  set_robot_control 3  → 로봇 상태만 STANDBY(1). 안전 상태는 SOS 그대로
16:11  home                 → SOS 인데 움직임 → 7056 SOS_VIOLATION
```

**`get_robot_state = 1` 이 「움직여도 된다」의 충분조건이 아닌 이유가 이것이다.**

**칠 명령은 이미 서비스로 있다 — 코드 변경 0.** `:2415` 등록, `set_safety_mode_cb :423-427` 이 그대로 `Drfl->set_safety_mode` 로 넘긴다.

```bash
ros2 service call /dsr01/dsr_controller2/system/set_safety_mode \
  dsr_msgs2/srv/SetSafetyMode "{safety_mode: 1, safety_event: 1}"
```

**여기서 사실로 승격하지 않는다. 넷을 지킨다.**

1. **`res->success` 는 여기서도 상수 `true`**(`:427`). 판정은 **「그 뒤 모션이 트립 없이 도는가」**로만 한다.
2. **안전 상태를 읽을 방법이 없다.** `set_on_monitoring_safety_state`(`DRFLEx.h:334`)가 API 에 있는데 **드라이버가 등록하지 않는다.** 「지금 SOS 인가」를 확인할 수 없고 **결과로만 안다.**
3. ~~**드라이버가 왜 주석 처리했는지 모른다.**~~ → **§5-0-4 에서 답이 나왔다.** 「껐다」가 아니라 **처음부터 주석**이었고, **같은 호출이 궤적 경로에서는 지금도 동작한다.** 다만 **서비스 경로 모션 뒤에 되살리는 책임이 누구에게 있는지**는 여전히 튜터 몫이다.
4. **속도 가설이 아직 안 죽었다.** 이 명령을 치고도 트립하면 그쪽이다.

#### 5-0-2. 드라이버가 **등록하지 않는 콜백 셋** — 오늘 우리를 괴롭힌 것이 정확히 그 셋이다

`dsr_controller2::on_configure`(`:127-137`)는 콜백 **11개**를 등록한다. `DRFLEx.h` 가 제공하는 것 중 **아래 셋은 어디에서도 등록하지 않는다**(`dsr_controller2.cpp`·`dsr_hw_interface2.cpp` 전수).

| 안 쓰는 콜백 | 있었으면 무엇을 알았나 | 오늘 |
| --- | --- | --- |
| `set_on_monitoring_safety_state` `:334` | `SAFETY_STATE` 전이 — **SOS 인지 MOVE 인지** | 16:11 `7056` 의 원인을 못 봄 |
| `set_on_monitoring_safety_stop_type` `:—` | 어떤 종류의 정지였는지 | 16:03 물리 E-Stop 이 로그에 0줄 |
| `set_on_mastering_need` `:325` | 마스터링 필요 **전용 신호** | `1037` 을 알람으로만 세 번 봄 |

**RT 토픽(큐 34)과 같은 형태다** — 능력은 API 에 있는데 드라이버가 배선하지 않았다. 다만 **RT 토픽은 파라미터로 켜지는데 이 셋은 콜백 등록이라 코드가 필요하다.** `set_on_*` 은 슬롯 하나이고 이 셋은 **비어 있으므로**, 등록해도 드라이버 콜백을 덮어쓰지 않는다 — **덮어쓰기 위험 없이 얻을 수 있는 관측**이다. 채택 여부는 결정 큐로.

#### 5-0-3. 알람은 **이미 토픽으로 나가고 있다** — 그리고 그 사실이 우리 문서에 두 번 적혀 있었다

§5-0-2 에서 「콜백 셋을 배선하려면 코드가 필요하다」고 적었다. **절반은 틀렸다.**

    $ ros2 topic info /dsr01/error
      Type: dsr_msgs2/msg/RobotError
      Publisher count: 1
      Subscription count: 0        ← 아무도 안 듣는다

`OnLogAlarm`(`:3146`)은 로그만 찍는 게 아니라 **끝에서 발행한다.**

```cpp
3180-3185  g_stDrError ← pLogAlarm 에서 채움 (현재 알람, 낡은 값이 아니다)
3187-3192  msg ← g_stDrError
3194       if (0 == instance->error_log_pub_.use_count()) return;
3195       instance->error_log_pub_->publish(msg);     // "error", :2384 에 등록
```

`RobotError.msg` = `level · group · code · msg1~3`. **09-07 16:11 의 `7056` 은 이 토픽으로 나갔고, 우리가 안 듣고 있었을 뿐이다.**

**그래서 §5-0-2 의 표를 이렇게 가른다.**

| 무엇 | 필요한 것 | 비용 |
| --- | --- | --- |
| **위반이 났는가**(사후) | `/dsr01/error` 구독 | **코드 0** |
| **지금 SOS 인가**(사전) | `set_on_monitoring_safety_state` 등록 | 코드 필요 |

##### 이 절을 쓰는 진짜 이유 — **우리가 이미 두 번 적어 뒀다**

- [운영계획 큐 31](../planning/operation-plan-2026-09-04.md): 「관측 경로 후보 셋: ① `get_robot_state` 폴링 ② **`error` 토픽**(`:2384`, `RobotError{level,group,code,msg1~3}`) ③ `robot_disconnection` 토픽」 — **09-06 에 내가 쓴 문장이다.**
- **이 문서 §5** 도 「`RobotError{level,group,code,msg1~3}` 를 `error` 토픽에 publish」라고 적고 있다.

**오늘 16:11 에 알람이 났을 때 나는 이 둘 중 어느 것도 다시 읽지 않았고, 「로그에 없다 → 관측 수단이 없다」로 갔다.** 30분 뒤 소스를 처음부터 다시 캐서 「발견」했는데, **발견이 아니라 재발견이다.** 작전이 같은 것을 지적했다 — 「`/dsr01/error` 는 큐 31 ②였다」.

**레슨런 0907 §6 과 정확히 같은 형태다** — 「반대 사실은 같은 저장소에 있었다」. §6 은 남의 판정을 받을 때의 이야기였고, **이번은 내가 내 문서를 안 읽은 것**이다.

**바꾸는 것.** 새 관측 앞에서 **「이 현상에 대한 관측 경로를 우리가 이미 적어 뒀는가」를 결정 큐와 이 문서에서 먼저 grep 한다.** 오늘 그 비용은 30초였고, 안 해서 30분과 한 번의 잘못된 보고(「코드가 필요하다」)를 썼다.

##### 한계 둘 — 이걸로 안 닫히는 것

- **알람이 나야 뜬다.** 16:03 물리 E-Stop 은 알람이 **0** 이었으므로 이 토픽에도 안 뜬다. **큐 31 은 여전히 `get_robot_state` 폴링뿐이다.** 두 큐를 섞지 않는다.
- **`msg1~3` 이 오늘 `7056` 에서 전부 빈 문자열이었다.** 「어느 축·어느 한계」는 이 토픽으로도 안 나온다. ~~펜던트가 유일한 출처다.~~ → **정정**: **펜던트에도 없었다**(§5-0-5).

#### 5-0-4. **업스트림 이력 — 「껐다」가 아니라 처음부터 주석이었다.** 그리고 원인 후보가 바뀐다

§5-0-1 은 「드라이버가 왜 주석 처리했는지 모른다」로 닫았다. **업스트림 이력에 답이 있었다.**

우리 클론은 릴리스 스냅샷 **커밋 하나**(`816ecb5 chore: release 20260423`)라 `git blame` 이 아무것도 안 준다. **업스트림(`DoosanRobotics/doosan-robot2`, 커밋 14만)에는 있다.**

| 대상 | 결과 |
| --- | --- |
| `:3075`·`:3083` blame | `830bcda8` **2026-01-09 "Refactor controller (#215)"** |
| 그 커밋의 부모(`fbc3f76f`)의 `dsr_controller2.cpp` | **`OnMonitoringStateCB` 자체가 없다** |

**콜백은 원래 `dsr_hw_interface2.cpp` 에 있었고, 리팩터가 옮기면서 그 두 줄을 주석 상태로 넣었다.** 그 자리에서 활성이었던 적이 없다.

##### 그리고 같은 호출이 **지금도 살아 있다**

우리 판 `dsr_hardware2/src/dsr_hw_interface2.cpp @816ecb5`:

```text
:326   m_Drfl.set_safety_mode(SAFETY_MODE_AUTONOMOUS, SAFETY_MODE_EVENT_MOVE);   // 활성화 끝(기동)
:505   m_Drfl.set_safety_mode(SAFETY_MODE_AUTONOMOUS, SAFETY_MODE_EVENT_MOVE);   // 궤적 명령이 idle 에서 재개될 때
```

**드라이버는 이 호출을 쓴다. 다만 궤적 경로에서만 쓴다.**

##### ★ 리팩터 전 코드가 이유를 적어 두었다

`fbc3f76f` 의 `dsr_hw_interface2.cpp:585-591` 원문:

```cpp
// This is workaround to overcome issues :
// move_joint (drfl) API internally sent safety_off right after moving.
// which occurs problems like :
// "move_joint service command -> trajectory command => error !"
Drfl.set_safety_mode(SAFETY_MODE_AUTONOMOUS,SAFETY_MODE_EVENT_MOVE);
```

**`move_joint` 가 움직인 직후 내부적으로 `safety_off` 를 보낸다.** 그러니 이 호출은 **안전을 끄는 것이 아니라 드라이버가 스스로 내린 것을 되살리는 우회**다. §5-0-1 이 「안전상의 이유로 껐을 수 있다」고 남긴 것은 **방향이 반대였다 — 철회한다.**

##### 그래서 09-07 16:11 의 원인 후보가 바뀐다

```text
16:03:38  move_joint (CLI, 서비스)  → 이 API 가 움직인 뒤 내부적으로 safety_off
16:03:5x  물리 E-Stop
16:08     set_robot_control 3       → 로봇 상태만 STANDBY
16:11     home (서비스 경로)        → :505 되살림을 안 탄다 → 7056 SOS 위반
```

**오늘 무사했던 `home` 세 번(14:50·15:18·15:35)은 전부 `move_joint` 이전이다.** 그 뒤 처음 보낸 `home` 이 걸렸다. **E-Stop 보다 `move_joint` 가 더 그럴듯한 조건이다** — 다만 **둘 다 살아 있고 아직 안 가렸다.**

**싸게 가린다.** 복구 뒤 **`move_joint` 없이 `home` 만** 한 번 보낸다. 되면 `move_joint` 가 조건이고, 또 걸리면 E-Stop 쪽이거나 둘 다다. 로봇을 크게 안 움직이고 답이 나온다.

##### 튜터 질의도 바뀐다

「왜 껐나」가 아니라 **「`move_joint` 같은 서비스 경로 모션 뒤에 안전 상태를 되살리는 책임이 누구에게 있나 — 드라이버인가 응용인가」**. 훨씬 좁고 답하기 쉽다.

#### 5-0-5. **두 창은 서로 다른 것을 놓친다 — 어느 한쪽만 보면 안 된다**

09-07 의 정지 두 건을 **관측 경로별로** 놓으면 이렇게 갈린다.

| | 물리 E-Stop (16:03) | 안전기능 트립 `7056` (16:11) |
| --- | --- | --- |
| **ROS** (콜백 로그 · `get_last_alarm` · `/dsr01/error`) | **0줄** | **있음** `(2, 5, 7056)` |
| **펜던트 화면** | 있음(사람이 눌렀고 화면에 떴다) | **없음** (공마3 현장 확인) |
| 보인 유일한 경로 | `get_robot_state` 폴링(6→3) | ROS 알람 |

**정확히 반대다.** 물리 E-Stop 은 펜던트에만 있고 ROS 에 한 줄도 없었으며, `7056` 은 ROS 에만 있고 펜던트에 안 떴다.

**따르는 규칙.**

> **어느 한쪽 창만 보고 「알람 없음」으로 판정하지 않는다.** 두 창은 서로 다른 사건을 놓친다.
> 실기 시험에서는 **ROS 쪽(알람 토픽·`get_last_alarm`)과 펜던트 화면을 둘 다** 확인하고, **둘 다 기록에 남긴다.**

**그리고 이 조합의 결과가 나쁘다.** `7056` 의 `param` 셋이 ROS 에서 **전부 빈 문자열**이고 펜던트에는 **항목 자체가 없었으므로**, **「어느 축·어느 한계였는가」를 알 방법이 지금은 없다.** 09-07 16:11 건은 그 상태로 닫힌다 — 재현되면 **그때 두 창을 동시에 잡아야** 한다.

**앞선 서술 정정.** §5-0-1·§5-0-3 은 「펜던트가 유일한 출처」라고 적었다. **틀렸다** — 그때는 펜던트에 떴다고 가정했고, 확인하지 않았다. 현장 확인은 공마3 이 했다.

### 5-1. 알람은 `(group, code)` 쌍으로만 판정한다 — `1020` 이 겹친다

`dsr_common2/imp/DRFC.py` 는 그룹별 enum 을 **한 네임스페이스에 평평하게** 풀어 놓아 값이 충돌한다.

```text
:366  OPERATION_HOMMING_COMPLETED      = 1020            # SYSTEMFMK  (group 1)
:596  OPERATION_INVT_HALL_SENSOR_ERROR = 1020  # 0x7388  (INVERTER   (group 4)
```

group 정의는 `DRFC.h:603-611` — `1 SYSTEMFMK · 2 MOTIONLIB · 3 SMARTTP · 4 INVERTER · 5 SAFETYCONTROLLER`(API Manual §3.2.2 와 일치, [`doosan-m0609-rg2.md`](doosan-m0609-rg2.md) §7-3). **09-06 의 `1020` 은 `level 1 / group 1` 이라 「Homing 모드 완료」가 맞다.** 다만 **`code` 만 보는 판정 코드를 쓰면 안 된다** — group 4 의 홀센서 결함이 같은 번호다. 큐 31 이 알람 수신부를 만들 때 이 조건이 들어가야 한다.

드라이버는 코드값으로 분기하지 않는다 — `_iGroup`·`nCode` 는 출력·복사에만 쓰이고(`:3154`·`:3163`·`:3173`·`:3181`·`:3188`) 비교하는 곳이 **0건**이다. `OPERATION_DETECT_STO_RELAY_FAULT = 7122`(`DRFC.h:1318` · `DRFC.py:740`)도 상수 정의로만 있다. 판정은 전적으로 구독자 몫이다.

`OnLogAlarm` 이 `param[0..2]` 를 찍는 세 줄(`:3156-3158` 등)은 **라벨이 셋 다 `" param : "` 로 같다** — 로그만으로는 인덱스를 출력 순서로만 가린다(09-06 의 `param 1:1 · 2:1`).

### 5-2. group 대응을 우리 원문으로 한 번 검증했다

M9 재개 기록([`2026-09-04_1939_M9-재개-부분통과.md`](../../inbox/주제/마스터PC-작업기록/2026-09-04_1939_M9-재개-부분통과.md))의 컨트롤러 출력:

```console
[WARN] [dsr_controller2]:  group : 2
[WARN] [dsr_controller2]:  index : 3217
[WARN] [dsr_controller2]:  param : NOT pass in singular, singluar_value_limit = 0.020769, current_sv = 0.000000
```

`group 2` = `LOG_GROUP_MOTIONLIB`, `index 3217` = **`RC_ERROR_JOG_SINGULARITY`**(`DRFC.h:1053`, MOTIONLIB enum `:960` 아래). **`(group, code)` → 상수 이름 매핑이 우리 실측 로그와 맞는다.** [질의 6-1](../operations/m16-tutor-questions.md) 의 「로그 및 알람 코드 정의서」를 받으면 같은 방식으로 `7122` 를 검증할 수 있다.

### 5-3. `DSR_ROBOT2.py` 의 실패 반환 — 큐 32 로 옮길 때 물려오지 않게

`jog`(`:4049` `if __ROS2__:` / `:4060` `except` / `:4067` `return ret`)와 `get_robot_state`(`:713` / `:721` / `:728`)는 **예외가 잡히면 `ret` 에 대입하는 경로가 없다.** `g_node.get_logger().info(...)` 만 찍고 `return ret` 에서 **`UnboundLocalError`** 가 난다. 즉 **서비스 호출 실패가 반환값이 아니라 예외로 튄다.** 같은 패턴이 파일 전반에 반복된다. 호출은 `rclpy.spin_until_future_complete` 로 동기 블로킹이다.

큐 32 로 `MoveStop` 클라이언트를 직접 구현할 때 이 형태를 베끼지 않는다 — 실패는 `DriverResult` 로 내려와야 하고(`dsr.py` 의 `_failed_ret` 계약), 블로킹 호출이 정지 레인에 들어가면 안 된다.

## 6. 기동 시퀀스 (`dsr_hw_interface2.cpp`) — 어제 로그가 나온 자리

`ManageAccessControl(FORCE_REQUEST)` `:223` → `set_robot_control(CONTROL_SERVO_ON)` `:228`(= 로그 「INITIAL CONTROL_SERVO_ON called」) → `setup_monitoring_version(1)` → STANDBY 확인 → **`SetRobotMode(ROBOT_MODE_AUTONOMOUS)`** `:279` → `SetRobotSystem` → `set_auto_servo_off(0, 5.0)` → `connect_rt_control(drcf_ip_)` `:302`(= 「Connected RT control stream」) → `set_rt_control_output(version, period, losscount)` `:310` → `start_rt_control()` `:315`. 100 Hz 루프에서 주기 이탈은 `[REAL] Skip dt=…` `:467`. **종료 때 `disconnect_rt_control()` 은 주석(To-do v3.6, `:572-573`)** — 09-06 17:52 SIGINT 뒤 펜던트에 찍힌 주의 3014 「실시간 외부 제어 중 heartbeat 5초 미수신」과 시각이 맞는다(인과는 정하지 않음).

## 7. launch 인자 (`dsr_bringup2/launch/dsr_bringup2_rviz.launch.py:46-55`)

`name`=dsr01 · `host`=127.0.0.1 · `port`=12345 · `mode`=virtual · `model`=m1013 · `color`=white · `gui`=false · `gz`=false · `rt_host`=192.168.137.50(소스 기본값) · `remap_tf`=false. 우리는 포크의 `m0609_rg2_bringup/bringup.launch.py` 가 이를 감싸 `mode:=real host:=<ROBOT_IP>` 로 띄운다.

## 8. 버전 — 가상과 실기가 다른 세대

- `dsr_controller2/package.xml` 2.33.0. README: **컨트롤러 3.x 는 `colcon build --cmake-args -DDRCF_VER=3`**, MoveIt2 는 컨트롤러 2.12 이상.
- 가상(`install_emulator.sh`)은 `doosanrobot/dsr_emulator:3.0.1` — 09-05 가상 로그 DRCF `GF03020000`. 실기는 09-06 launch 원문 **DRCF `GF02120100`(2.12.1)·DRFL `GL013303`**. → 가상에서 통과한 정지·모드 동작을 실기 2.12 로 그대로 옮기지 않는다(큐 20 「버전 병기」).

## 9. 큐·질의 대응표

| 큐 | 이 문서 |
| --- | --- |
| 28 `jog` 미이동 | §4 — **ROS 층에 모드 검사 없음**(`jog_cb :730-735`), 하드웨어가 AUTONOMOUS 고정(`dsr_hw_interface2.cpp:279`, `dsr_controller2.cpp:3082`). **거부 지점은 컨트롤러 쪽이고 소스로는 확인 불가** — 「자동 모드 jog 거부」는 가설로 남는다 |
| 30·32 estop 이 컨트롤러에 안 닿음 | §3 (`move_stop_cb :750`, 래퍼 부재, `test_cli_dsr_system.py:764-787`) |
| 31 물리 E-Stop 미가시 | §5 (`get_robot_state` 값 3·5·6·9·10, `robot_disconnection`, `RobotState` 퍼블리셔 없음) |
| 33 SAFE_OFF 원격 복구 | §5 (`set_robot_control` 3, `OnMonitoringStateCB` 첫 한 번만 자동, `success` 무조건 true) |
| **41 비상정지 원시 명령(`servo_off` vs `MoveStop`)** | **§3-2** (성질 대조표·실기 3단계 원문·복구 값 분기·래퍼 부재) |
| **42 제어 권한 운용** | **§5**(플래그가 거짓인 이유·자동 서보온 잠복) · **§16**(`FORCE_REQUEST` 로 늘 취득, 펜던트 `REQUEST` 자동 거절) |
| 20 정지 모드·버전 | §3 (srv 주석 ↔ enum 불일치), §8 |
| **31 물리 E-Stop 미가시 — 코드 변경 없는 후보** | **§10** (`/rt_topic/robot_state` 100 Hz, `dsr_controller2.yaml` 파라미터 셋) |
| **무인 가동 통전(SOP §5-4)** | **§11** (`set_auto_servo_off(0, 5.0)` = 컨트롤러 5분 자동 서보오프를 끈다) |
| **자리 비움·시연 종료 절차** | **§11** (`system/servo_off`, bringup 을 죽이지 않고 서보만 내림) |
| 시연 저속 | **§12** (`set_robot_speed_mode` REDUCED, `change_operation_speed` 1~100) |
| 파지 계약 §9 후속 | **§13** (`force/` 15개 — 지금 안 씀, 「있다」만) |
| **펜던트 복구 절차** | **§16** (드라이버가 제어권 요청을 자동 거절·상실 시 자동 재요청) |
| 정지 선점 | §3 · **§16-1** (`move_stop` 만 별도 콜백 그룹 + `ros2_control_node` 는 MultiThreadedExecutor) |
| 31 알람 수신부의 판정 조건 | §5-1 (`1020` group 1·4 충돌, 드라이버는 코드 분기 0건), §5-2 (M9 로그로 매핑 검증) |
| 32 `MoveStop` 직접 호출로 교체 | §3 (무로그·별도 콜백 그룹), §5-3 (`ret` 미초기화를 베끼지 않는다) |

## 10. RT 토픽 — `/rt_topic/robot_state` 100 Hz, **코드 변경 없이 파라미터만**

`dsr_controller2` 는 실시간 데이터를 키별 토픽으로 낼 수 있고 **기본이 꺼져 있다.**

```yaml
# dsr_controller2/config/dsr_controller2.yaml (업스트림·설치본 동일)
dsr_controller2:
  ros__parameters:
    use_rt_topic_pub: false        # ← 기본 꺼짐
    rt_timer_ms: 10                # ms (= 100 Hz)
    rt_topic_keys:
      - actual_joint_position
```

**우리 bringup 이 이 파일을 그대로 로드한다** — `m0609_rg2_bringup/launch/bringup.launch.py:168`
`PathJoinSubstitution([FindPackageShare('dsr_controller2'), 'config', 'dsr_controller2.yaml'])`.

동작(`dsr_controller2.cpp`): **파라미터를 읽는 곳은 `on_init()`(`:90`) 이다** — `use_rt_topic_pub_`(`:101`)·`rt_timer_ms`(`:102`)·`rt_topic_keys_`(`:105`). `on_configure`(`:124`)는 그 값을 **보기만** 하고(`:140` `if (use_rt_topic_pub_)`), 다시 읽는 것은 `rt_timer_ms`(`:149`) 하나다(공마3 지적, 09-07 00:5x 마스터(클로드2) 원문 확인). `use_rt_topic_pub` 이면 키마다
`/rt_topic/<key>` `std_msgs/Float64MultiArray` 퍼블리셔를 만들고(`:140-146`) `rt_timer_ms` 주기 타이머를
건다(`:149-150`). 타이머가 `publish_read_data_rt_selected()`(`:157-183`)에서 `Drfl->read_data_rt()` 를 **한 번**
읽어 키별로 발행한다. 널이면 2 s throttle 경고, 지원 안 되는 키는 5 s throttle 경고만 낸다.

`extract_field()`(`:186-300`)가 지원하는 키 **44개** — 우리에게 걸리는 것:

| 키 | 줄 | 왜 |
| --- | --- | --- |
| **`robot_state`** | `:297` | **큐 31.** 서비스 폴링 없이 100 Hz 로 3 SAFE_OFF·5 SAFE_STOP·6 EMERGENCY_STOP·9·10 을 본다. **`system/get_robot_state` 와 같은 enum 이다** — RT 구조체 `_RT_OUTPUT_DATA_LIST` 의 `unsigned char robot_state`(`DRFS.h:846-848 @816ecb5`) 주석이 「`STATE_INITIALIZING(0)` … `STATE_SAFE_OFF2`, Refer to 'ROBOT_STATE' struct in DRFL」로 §5 의 값표와 같은 것을 가리킨다(개발(클로드) 지적, 09-07 00:4x 마스터(클로드2) 원문 확인) |
| `robot_mode` | `:296` | 큐 28 — MANUAL/AUTONOMOUS 를 실시간으로. 주석은 `ROBOT_MODE_MANUAL(0)`·`AUTONOMOUS(1)`·`SAFETY_MODE_RECOVERY(2)`(`DRFS.h:843-845`) |
| `control_mode` | `:298` | position(3)/torque(4) |
| `singularity` | `:290` | M9 의 특이점 거부와 같은 지표 |
| `operation_speed_rate` | `:291` | §12 의 전역 속도 배율이 실제로 걸렸는지 |
| `external_tcp_force`·`external_joint_torque` | — | 충돌·접촉 감지(시연 안전 지표 후보) |
| `joint_temperature`·`actual_motor_torque` | — | 장시간 가동 상태 |

그 밖에 `actual_/target_joint_position·velocity`, `actual_tcp_position`, `goal_*`, `jacobian_matrix`,
`mass_matrix`, `coriolis_matrix`, 컨트롤박스·플랜지 디지털/아날로그 IO, `time_stamp`, `solution_space`.

**켜는 법 — 「재구성」으로는 안 된다.** `use_rt_topic_pub`·`rt_topic_keys` 는 `on_init` 에서만 읽히므로
**`deactivate → cleanup → configure → activate` 로는 새 값이 반영되지 않는다**(그 경로는 `on_init` 을 다시 돌리지 않는다).
컨트롤러를 **`unload_controller` 로 내렸다가 다시 `load_controller` 해야** `on_init` 이 다시 돈다. 그래서 파일을 안 고치는
경로는 ① `ros2 param list /dsr01/controller_manager | grep dsr_controller2` 로 파라미터가 거기 있는지 먼저 보고
② `unload_controller` → ③ `/dsr01/controller_manager` 에 `dsr_controller2.use_rt_topic_pub` 등을 `param set` →
④ `load_controller --set-state active` 순이다. jazzy 의 `ros2 control load_controller` 에는 `--param-file` 이 없다(`--set-state`·`-c` 뿐).

> **타이머는 생명주기 콜백에서 취소되지 않는다.** `rt_timer_` 는 `:150` 에서 만들어질 뿐 `on_deactivate`(`:2763`)·
> `on_cleanup`(`:2770`)·`on_shutdown`(`:2781`) 어디에서도 `cancel()`·`reset()` 되지 않는다(그 셋은
> `RCLCPP_INFO("on deactivate")` 한 줄뿐이다). 다만 `rt_timer_` 는 `rclcpp::TimerBase::SharedPtr` **멤버**이므로
> (`dsr_controller2.hpp:773`) **컨트롤러 객체가 파괴되면 함께 소멸한다** — 즉 `unload_controller` 로 내렸다 올리는
> 경로는 겹치지 않는다. **겹칠 수 있는 것은 `unload` 없이 `cleanup → configure` 를 되풀이할 때**다(그때만 `:150`
> 이 다시 돌고 옛 타이머가 지워지지 않는다). executor 가 콜백을 붙들고 있는 경로가 있는지는 소스로 못 가리므로
> **실행 미확인**으로 두고, 시험에서는 재구성을 되풀이하지 않으며 `load`/`unload` 횟수를 기록에 남긴다
> (공마3 지적, 09-07 01:0x 양쪽 소스 확인 일치 — [E-1 사전 검토](../../inbox/주제/마스터PC-작업기록/2026-09-07_0110_E-1-사전검토-on_init-한정-unload경로.md) §5-2).

**아직 모르는 것 셋** — 월요일 시험 전에 단정하지 않는다.

> **값의 형은 바뀌지 않는다.** RT 구조체의 `robot_state`·`robot_mode` 는 `unsigned char`, `control_mode` 는 `unsigned short` 인데 `extract_field` 는 셋 다 `copy_scalar_i32(값)`(`:219-222`, **값 전달·`static_cast<float>`**)로 넘긴다 — 포인터 재해석이 아니라 정수 확장이므로 값이 그대로 실린다. 토픽에는 `Float64MultiArray.data[0]` 하나로 온다.

1. `read_data_rt()` 는 **RT 제어 스트림이 붙어야** 값이 온다. 하드웨어는 `mode != "virtual"` 일 때만
   `connect_rt_control`·`start_rt_control` 을 한다(`dsr_hw_interface2.cpp:298-315`) → **가상에서는 이 토픽이
   안 뜨고 경고만 난다.** 실기에서만 시험할 수 있다.
2. 하드웨어 `read()` 도 100 Hz 로 같은 `read_data_rt()` 를 부른다(`:375`). **두 곳이 동시에 부르는 것이
   안전한지는 소스로 알 수 없다**(구현이 `libDRFL` 바이너리). 처음엔 `rt_timer_ms` 를 크게(50~100 ms) 잡는다.
3. **STO(물리 E-Stop) 중에도 RT 스트림이 갱신되는지 미확인.** 09-06 17:50 에 `joint_states` 는 100 Hz 로
   계속 나왔으므로(그 값 자체가 RT 경로다) 가능성은 있으나, `robot_state` 필드가 그때 6/3 으로 바뀌는지는
   봐야 안다. 이것이 **큐 31 시험의 핵심 관측**이다.

## 11. 서보 — 무인 가동에서 통전이 유지된 이유, 그리고 내릴 방법

**① `set_auto_servo_off` 을 끈다.** `dsr_hw_interface2.cpp:293-295` 원문:

```cpp
// Basically, Controller automatically servo-off after elapse time (5 min)
// Deactivate it.
m_Drfl.set_auto_servo_off(0, 5.0);
```

시그니처는 `set_auto_servo_off(bool bFuncEnable, float fElapseTime)`(`DRFLEx.h:1352`) — 첫 인자 `0` = **비활성**.
즉 **bringup 을 띄우면 컨트롤러의 5분 자동 서보오프가 꺼진다.** 09-06 13:02~13:59 무인 가동 1h11m 동안
로봇이 계속 통전 상태였던 것과 이 설정은 **일치한다**([SOP §5-4](../operations/field-sop.md) 규칙의 코드 근거).
실기에서 「끄지 않았다면 5분 뒤 서보가 내려갔을 것」인지는 확인하지 않았다 — 인과는 단정하지 않는다.

**② `system/servo_off` — bringup 을 죽이지 않고 서보만 내린다.** `ServoOff.srv` 는 정지 유형 상수를
메시지에 박아 둔다(`STOP_TYPE_QUICK_STO=0` · `QUICK=1` · `SLOW=2` · `HOLD=3` · `EMERGENCY=3`), 필드는 `int8 stop_type`.
콜백(`dsr_controller2.cpp` `servo_off_cb`)은 `Drfl->servo_off((STOP_TYPE)req->stop_type)` 뒤 **반환값을 보지 않고
`success = true`** 를 넣는다 — 결과는 `system/get_robot_state` 재조회로만 안다(§5 의 `set_robot_control` 과 같은 형태).
「자리를 비운다」·「시연을 끝낸다」에서 **프로세스를 죽이는 것보다 이쪽이 맞는 순서**다. **09-07 12:28~12:29 에 실기로 검증됐다** — `servo_off(3)` → `get_robot_state` → `set_robot_control(3)` 3단계가 bringup 을 살린 채 돌았다(§3-2 에 로그 원문). 정지 3단 결정에서 **웹 「서보 오프」 버튼의 실체**가 이것이다. 다만 **모션 중 처짐량이 미측정**이라 시연 기본값으로 켜는 것은 보류다(큐 41).

## 12. 속도 — 시연 저속의 손잡이 둘 (지금 둘 다 안 씀)

| 서비스 | 정의 | 콜백 |
| --- | --- | --- |
| `system/set_robot_speed_mode` | `int8 speed_mode` — **0 SPEED_NORMAL_MODE · 1 SPEED_REDUCED_MODE** | `:356` `res->success = Drfl->set_robot_speed_mode(...)` (반환 반영) |
| `system/get_robot_speed_mode` | 현재 모드 조회 | `:363` |
| `motion/change_operation_speed` | `int8 speed` — **1~100 (%)** 전역 배율 | `:847-856` `res->success = Drfl->change_operation_speed((float)speed)` — 구현돼 있다 |

우리는 지금 저속을 **명령마다 `vel`/`acc`** 로만 만든다. 전역 감속(REDUCED 또는 배율)은 「사람이 옆에 있는
시연」의 안전 여백을 코드 한 줄 없이 넓힐 수 있는 자리다 — 값 선택은 결정 큐, 여기서는 「있다」까지.

## 13. 힘·컴플라이언스 — 파지 계약이 나중에 볼 15개 (지금 안 씀)

`force/` 묶음. RG2(모드버스)와 **다른 층**이다 — 로봇 자체의 힘 제어다.

- `task_compliance_ctrl` — `float64[6] stx`(병진 3 + 회전 3 강성, 기본 `[3000, 3000, 3000, 200, 200, 200]`), `ref`, `time` 0~1 s
- `set_desired_force` — `fd[6]`, `dir[6]`(1 이면 그 축을 힘 제어, 0 이면 컴플라이언스), `ref`, `time`, `mod`(ABS 0 / REL 1)
- `release_force`(`time` 0~1 s) · `release_compliance_ctrl`
- `check_force_condition` — `axis`(X0·Y1·Z2·A10·B11·C12), `min`·`max`(≥ 0), `ref`(BASE 0·TOOL 1·WORLD 2·user 101~200). **방향은 무시하고 크기만 비교**한다
- `check_position_condition` · `is_done_bolt_tightening`(`m` 목표 토크, `timeout`, `axis`) · `get_workpiece_weight`/`reset_workpiece_weight` · `set_stiffnessx` · `calc_coord`/`coord_transform`/`overwrite_user_cart_coord`/`get_user_cart_coord`

[파지 계약 §9](../../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md) 논의에서 「접촉을 힘으로 판정한다」가
나오면 이 묶음이 답이다. 지금은 채택하지 않는다.

## 14. 두산 자체 CLI 본보기 — `dsr_tests/test/test_cli_dsr_system.py`

`create_client(<Srv 타입>, "<묶음>/<이름>")` 패턴 30여 개(`aux_control/*` 13, `force/*` 10, `io/*` 3,
`motion/move_stop` 등). **서비스를 직접 호출하는 우리 코드(큐 32)의 요청 필드 채우기 본보기**로 쓴다 —
저장소가 스스로 그렇게 부르고 있다는 근거이기도 하다.

## 15. 정의만 있고 아무도 안 쓰는 것

- **`RobotStateRt.msg`** — RT 전체 필드(위치·속도·토크·야코비안·중력토크 …)를 담은 메시지가 정의돼 있으나
  **퍼블리셔가 없다.** §10 의 `/rt_topic/<key>` 는 이 메시지가 아니라 키별 `Float64MultiArray` 다.
- **`RobotStop.msg`** — `dsr_msgs2/CMakeLists.txt:25` 에 등록만 돼 있고 발행·구독 0건. 내용은 정지 유형 표
  (`0 STOP_TYPE_QUICK_STO · 1 QUICK · 2 SLOW · 3 HOLD = EMERGENCY`)라 §3 의 값 표를 한 번 더 확인해 준다.
- `RobotState.msg` — §2 에 적은 대로 퍼블리셔 없음.

## 15-1. 링크 기하 — 관절 각도를 mm 로 바꾸는 값 (URDF 원문)

**정지 거리는 관절 각도로 나오는데 사람이 볼 값은 mm 다.** 그 환산에 쓰는 팔 길이가 저장소에 없었다
([`doosan-m0609-rg2.md`](doosan-m0609-rg2.md) 「채우지 못했습니다」 — 제조사 사이트가 프록시로 안 열림).
**URDF 에 있다.** 매뉴얼이 아니라 **드라이버가 실제로 쓰는 모델**이라 출처로 더 낫다.

`dsr_description2/xacro/macro.m0609.blue.xacro @816ecb5` 의 관절 원점(부모 → 자식 오프셋):

```text
joint_1  xyz = 0      0       0.1345
joint_2  xyz = 0      0.0062  0
joint_3  xyz = 0.411  0       0
joint_4  xyz = 0     -0.368   0
joint_5  xyz = 0      0       0
joint_6  xyz = 0     -0.121   0
```

**여기서 두 값이 나온다.**

| 값 | 계산 | 쓰임 |
| --- | --- | --- |
| **리치 900 mm** | `0.411 + 0.368 + 0.121 = 0.900` | [`doosan-m0609-rg2.md`](doosan-m0609-rg2.md) 의 「6축 · 6 kg · **900 mm**」를 **출처와 함께 확정**한다. 그 문서는 「출처가 달려 있지 않아 옮기지 않았다」고 적었는데, 이 줄이 그 출처다 |
| **J3 축 이후 0.489 m** | `0.368 + 0.121`(joint_5 는 0) | **J3 관절 각도 → 플랜지 변위** 환산. `mm = radians(deg) × 0.489 × 1000` |

**09-07 정지 실측에 적용하면:**

| 관절 이동 | 플랜지 변위 |
| --- | --- |
| 0.152° (F-2, 7.71°/s) | **1.3 mm** |
| 0.494° (F-2b, 16.55°/s) | **4.2 mm** |

**주의 둘.**

- **그리퍼는 안 들어 있다.** 위 값은 **플랜지(joint_6 끝) 기준**이다. 시연에서 사람과 닿는 것은 RG2 끝이므로 그리퍼 길이만큼 더해야 하는데, **`onrobot_rg2_model.xacro` 에서 그 오프셋을 아직 못 뽑았고 저장소 문서에도 RG2 무게(0.78 kg)만 있고 길이가 없다.** 기록할 때 **「플랜지 기준 실측」과 「그리퍼 끝 기준 가정」을 반드시 갈라 적는다.**
- **이건 흰색/파란색 모델 중 blue 다.** `macro.m0609.white.xacro` 도 있다 — 값이 같은지는 확인하지 않았다.


## 16. 제어권(access control) — 펜던트와 ROS 가 다투는 자리

`OnMonitoringAccessControlCB`(`dsr_controller2.cpp:3108-3140`):

| 이벤트 | 드라이버가 하는 일 |
| --- | --- |
| `REQUEST`(다른 쪽이 제어권을 달라고 함) | **`ManageAccessControl(MANAGE_ACCESS_CONTROL_RESPONSE_NO)` — 자동 거절** |
| `GRANT` | `g_bHasControlAuthority = TRUE` + **그 자리에서 `OnMonitoringStateCB(GetRobotState())` 호출** → §5 의 자동 복구 분기가 즉시 돈다 |
| `DENY` | 로그만 |
| `LOSS` | `g_bHasControlAuthority = FALSE`, TP 초기화가 끝난 상태면 **`MANAGE_ACCESS_CONTROL_REQUEST` 로 되찾으려 시도** |

기동 때는 `MANAGE_ACCESS_CONTROL_FORCE_REQUEST` 로 **탈취**하고 **실제로 받는다**(`dsr_hw_interface2.cpp:221-232`, 최대 10회 재시도). 로그 원문 `INITIAL AUTHORITY GRANTED !!!` — 09-06·09-07 확인한 **8개 bringup 전부**에 있다. **그 GRANT 는 `:200-211` 의 hw_interface 람다가 받고, 컨트롤러(`:133-135`)는 그보다 나중에 콜백을 달므로 못 본다** — §5 정정 참조.
enum(`DRFC.h:402-408`)은 `FORCE_REQUEST` · `REQUEST` · `RESPONSE_YES` · `RESPONSE_NO` 넷뿐 — **반납(RELEASE) 값이 없다**.

→ **bringup 이 떠 있는 동안 펜던트가 제어권을 요청하면 ROS 가 자동으로 거절한다.** 「펜던트로 복구한다」는
절차는 이 거절·재요청 루프와 부딪힐 수 있다. 09-06 17:50 물리 E-Stop 시험에서 펜던트 복구가 어떤 순서로
됐는지는 기록에 없다 — **월요일 시험에서 `Access control granted/deny/…` 로그 줄을 같이 본다.**
「종료할 때 곱게 반납」은 API 에 값이 없어 **불가능**하다 — 다음 노드가 `FORCE_REQUEST` 로 다시 뺏는다.

### 16-1. `move_stop` 은 선점될 수 있게 만들어져 있다

`move_stop` **하나만** 별도 콜백 그룹으로 등록된다 — `cb_group_ = create_callback_group(MutuallyExclusive)`
(`:2387`), `create_service<MoveStop>(…, move_stop_cb, qos_profile, cb_group_)`(`:2435`). 나머지 서비스는 전부
노드 기본 그룹이다. 그리고 `ros2_control_node` 바이너리에는 `rclcpp::executors::MultiThreadedExecutor`
심볼이 있다(`strings` 확인). **다른 그룹 + 다중 스레드 실행기 = 블로킹 모션 콜백이 도는 중에도 `move_stop`
콜백이 들어갈 수 있다**는 뜻이다 — 두산이 의도적으로 그렇게 등록했다. 실제 선점 시간은 실기에서 재야 한다.


## 17. 응답이 상수인 콜백 — 전수로 셌다 (146 중 53, 그중 다섯이 위험하다)

**계기**: 09-08 에 이 성질이 하루에 두 번 나왔다 — `set_robot_control_cb`(SOP §5-5 복구, [#393](https://github.com/jaebeom/ROKEY_P2_B2/pull/393))와
OnRobot `sendCommand`(측정 준비, [#485](https://github.com/jaebeom/ROKEY_P2_B2/pull/485)). **개별 함정인지 이 계층의 성질인지 가르려고 전수로 셌다.**

**세는 법**: `auto <name>_cb = [this]` 로 시작하는 서비스 콜백을 잘라, 각 본문의 **마지막** `res->success = …` 대입이
리터럴 `true` 인지 본다. 그리고 그 본문에서 `Drfl->…()` 호출이 **대입 없이** 쓰였는지 같이 본다.

| | 수 |
| --- | --- |
| 서비스 콜백 총수 | **146** |
| `Drfl` 반환값을 `res->success` 에 넣는 것 | **81** |
| **무조건 `res->success = true`** | **53** |

**53 을 그대로 「53개가 거짓말한다」로 읽으면 틀린다. 갈라야 한다.**

| 갈래 | 수 | 성질 |
| --- | --- | --- |
| `get_*` 조회 | **38** | 응답 필드를 채우는 것이 곧 성공이다. **다만 조회 실패를 말할 수단이 없다** |
| 계산만 하는 것 (`fkin`·`ikin`·`trans`·`calc_coord`·좌표계 설정 등) | **10** | `Drfl` 을 안 부른다. 계산 실패를 못 말한다 |
| **`Drfl` 호출의 반환값을 버리고 `true` 를 넣는 것** | **5** | **여기가 위험하다** |

**그 다섯이 이것이다. 다섯 다 안전·상태 경로다.**

```
servo_off_cb                     Drfl->servo_off((STOP_TYPE)req->stop_type);      → res->success = true;
set_robot_control_cb             Drfl->set_robot_control(...);                     → res->success = true;
set_safety_mode_cb               Drfl->set_safety_mode(...);                       → res->success = true;
set_safe_stop_reset_type_cb      Drfl->SetSafeStopResetType(...);                  → res->success = true;
change_collision_sensitivity_cb  Drfl->change_collision_sensitivity(...);          → res->success = true;
```

**우연으로 보기 어렵다.** 반환값을 버리는 다섯이 **전부** 서보·복구·안전모드·안전정지리셋·충돌민감도다.
**계산 콜백과 조회 콜백은 원래 반환값이 없거나 응답에 실리는데, 이 다섯만 「있는 반환값을 버린다」.**

### 우리에게 무엇을 뜻하나

| 콜백 | 우리가 부르나 | 지금 상태 |
| --- | --- | --- |
| `servo_off` | **부른다** | **이미 알고 있다** — `robot_control_node.py:41` 이 「answer `success=true` unconditionally」로 적어 뒀고, `:519-520` 이 **「응답은 상수다. 판정은 상태 조회로」**로 다룬다 |
| `set_robot_control` | **부른다** | 같다. **SOP §5-5 도 「판정은 응답이 아니라 `get_robot_state` 재조회」**로 적혀 있다 |
| `set_safety_mode` · `set_safe_stop_reset_type` · `change_collision_sensitivity` | **안 부른다** | **아무도 안 봤다.** 쓰게 되면 같은 자리를 밟는다 |

**그래서 이 절의 값은 「새 결함」이 아니라 「범위」다.** 우리가 이미 다루는 둘 옆에 **셋이 더 있고, 그 셋은 아직 아무도 안 봤다.**

### 벤더가 하나가 아니다

**OnRobot 도 같다** — `onrobot_rg_control/OnRobotRGControllerServer.py:320` 의 `sendCommandCallback` 이
`self.gripper.sendCommand(...)` 뒤에 **`res.success = True`** 를 무조건 넣는다. **다른 회사, 다른 언어, 같은 형태다.**

> **수를 정확히 적는다** — 09-08 에 이것을 **「셋」**으로 옮긴 회신이 있었는데, 그중 둘이 **같은 서비스**(`/onrobot/sendCommand`)를
> 다른 사람이 다른 날 찾은 것이었다. **정확히는 두 벤더이고, 두산 쪽이 다섯이다.**
> 「셋이면 형태다」의 근거가 수였으므로 그 수를 세어 두는 것이 맞다([레슨런 §14-2](../lessons/cross-checks.md)).

### 검토 기준으로

**벤더 서비스 응답을 성공 판정에 쓰는 코드를 볼 때, 그 응답이 무조건 참인지부터 본다.**
`res->success` 의 **마지막 대입**을 보면 30초에 갈린다. **참이면 판정은 상태 재조회여야 한다.**
