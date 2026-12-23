# 2026-09-07 12:15 — estop 가상 e2e **미실행·중단**: 실기 bringup(12:07:37, 현장 콘솔 `pts/34`)이 떠 있는 도메인 60 에 가상 bringup 을 77초 겹쳐 올렸다 — 스포너 교차 2건 + `robot_description` 밀어넣기 1건(무시됨), 로봇 명령 0, 12:15:09 가상 쪽만 내림. 실기는 12:19:06 정상 종료

> **한 줄**: T50 「2번 가」로 12:13:52 가상 bringup 기동 → 12:14:5x 맥마클2 알림으로 **같은 도메인에 실기 bringup 이 12:07:37 부터 있음**을 인지 → 12:15:09 내 가상 launch 종료. 그 사이 나간 것은 내 스포너 2개의 `load_controller`(already loaded)·`configure`(Failed, active) 시도뿐이다. 수정 노드는 띄우지 않았고 모션·정지·모드 명령은 없다. **가상 e2e 는 하지 못했다.**

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC(`rokey-mst2`) — 마스터(클로드) 세션(공마3). 지시: T50(작전 → 한현준 전달, 12:1x) 「2번 가」 |
| `git rev-parse --short` (ROKEY_P2_B2) | `bd9488c` + PR #359 head `579b658`(시험 대상 노드, **미기동**) |
| **판정** | **미실행(중단).** 사고: 실기 bringup 이 떠 있는 도메인 60 에 가상 bringup 을 올렸다. 로봇 영향 근거 없음(명령 0), 다만 실기 터미널 로그는 내가 못 봤다 |
| 지금 상태(12:16) | 도메인 60: `/dsr01/controller_manager`·`/dsr01/dsr_controller2`·`/dsr01/joint_state_broadcaster`·`/dsr01/m0609`·`/rviz2` — **실기 것만**. 로봇 홈 `[0.0, -0.01, 90.0, 0.02, 90.0, 0.0]`, `joint_states` 100.022 Hz, 컨트롤러 둘 active. 에뮬레이터 컨테이너 0, 내 프로세스 0 |
| 실기 bringup | pid `1772442`, **`pts/34`** = 현장 데스크톱의 GUI 터미널(부모 사슬 `x-terminal-emulator` ← `systemd --user`, `who` 에 없음 → SSH 아님; 맥마클2 판독), `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real host:=<ROBOT_IP>`, 창 12:07:25 · 기동 12:07:37. **한현준 본인 확인(14:3x)**: 「내가 topic과 service 리스트를 보기 위해 실행했고 지금은 껐어」 — 12:07:37·12:26:52 bringup 은 한현준이 띄운 것이다. 12:5x 추가 사실: `pts/34` 는 **박성은 세션과 같은 터미널 창의 탭**(같은 `x-terminal-emulator` 195692; 박성은 세션 답, 맥마클2 대조)이고, 12:26:52 재기동 세션에서 12:28~12:29 에 실행된 `servo_off`/`get_robot_state`/`set_robot_control` 3건은 한현준이 붙여넣은 원문과 같다 — 두 사실을 그대로 두고 한 사람으로 좁히지 않는다. **12:19:06~08 정상 종료**(`Successful 'shutdown' of hardware 'm0609'`, rviz2 exit -6·gripper_joint_state_publisher exit 1 은 종료 과정). bringup 은 자동 서보오프를 끄므로 무인이면 [09-06 §7 무인가동](2026-09-06_1246_M16-0-실로봇-관측만.md)과 같은 상황이었다 |

---

## 1. 시각표

| 시각 | 무엇 | 출처 |
| --- | --- | --- |
| 12:07:37 | 실기 bringup 기동(`pts/34`) | `/proc` `lstart`, 맥마클2 관측(STATE_SAFE_OFF → STANDBY, DRCF `GF02120100`) |
| 12:1x | 작전 T50 「2번(가상 e2e) 가」 — 이 시점에 나는 실기 bringup 이 떠 있는 줄 몰랐다 | 한현준 전달 |
| 12:13:4x | 기동 전 잔여 확인: `pgrep -u rokey -x ros2_control_node` → 0, `pgrep -x python3` 의 cmdline 스캔 → launch 없음. **둘 다 틀린 방법**(§3) | 내 셸 |
| 12:13:52 | `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=virtual` 기동(pid 1777627, 도메인 60) | [launch 원문](2026-09-07_1213_가상bringup-실기충돌-launch원문.log) |
| 12:13:52.99 | **실기 매니저가 내 가상 쪽의 `robot_description` 을 받았다** — `Received robot description from topic.` → `[WARN] ResourceManager has already loaded a urdf. Ignoring attempt to reload a robot description.` **근접 사고**: 실기 매니저가 아직 urdf 를 못 받은 타이밍이었다면 가상 urdf 가 실기에 실릴 수 있었다 | 실기 로그(맥마클2 판독) |
| 12:13:53.4 | 내 `spawner joint_state_broadcaster`: `Controller already loaded, skipping load_controller` → `Failed to configure controller` → exit 1. 실기 매니저 쪽 사유: `Controller 'joint_state_broadcaster' can not be configured from 'active' state.`(12:13:53.42) — 이름 충돌이 아니라 **생명주기 거부** | 원문 64~69행 · 실기 로그 |
| 12:13:54.2 | 내 `spawner dsr_controller2`: 같은 두 줄 → exit 1 — **내 매니저에는 아무것도 로드된 적이 없으므로 이 응답은 실기 매니저의 것이다.** 실기 로그 `Controller 'dsr_controller2' can not be configured from 'active' state.`(12:13:54.25) | 원문 71~74행 · 실기 로그 |
| 12:13:56 | 내 확인 `ros2 service list \| grep move_stop` 통과, `list_controllers` 둘 active — 실기 것을 본 것 | 내 셸 |
| 12:14:5x | 맥마클2 메시지: 「12:07:37 에 `mode:=real` bringup 이 떴고 로봇이 실제로 붙었습니다」 | 세션 간 메시지 |
| 12:14:58 | 내 가상 launch 에 SIGINT | 내 셸 |
| ~12:15:04~09 | 내 `ros2_control_node` SIGINT 5 s·SIGTERM 10 s 무응답 → **SIGKILL**, launch 종료 12:15:09. 에뮬레이터 컨테이너 0 | 원문 123~127행 |
| 12:15:08.99 | 실기 로그에 `Access control granted` — 실기 로그 **전체에서 유일**. 12:07:42 활성화 이후 이때까지 ROS 컨트롤러는 제어 권한이 없었다는 뜻. 내 kill 과 초 단위로 붙어 있으나 **인과 미확정**(드라이버는 권한 요청을 자동 거부하고 스스로 달라고 하지 않음 → 펜던트 쪽에서 넘어왔을 가능성) | 실기 로그(맥마클2) |
| 12:15:10.76 | 실기 알람 `OnLogAlarm level 1 group 1 index 1037`(param 3개 빈 문자열) — **내가 내린 뒤**. 충돌 구간(12:13:53~12:15:09) 알람 **0건** | 실기 로그(맥마클2) |
| 12:16:16 | `/proc` 전수 스캔: 실기 launch·`ros2_control_node` 만 남음 | 내 셸 |
| 12:19:06~08 | 실기 bringup 정상 종료 — estop 실측 창 닫힘 | 실기 로그(맥마클2) |

## 2. 나간 것 / 안 나간 것

- **나간 것**: 스포너 2개의 `load_controller` + `configure` 요청(둘 다 실기 매니저가 `active` 라 거부). 내 `robot_state_publisher` 의 `/robot_description`(실기 매니저가 받았으나 이미 urdf 가 있어 무시 — 근접 사고). `ros2 control list_controllers` 1회(읽기). `ros2 service list`(읽기).
- **안 나간 것**: 수정 `robot_control_node` **미기동**. `/rokey/robot/command` 발행 0, `MoveStop` 호출 0, 모드 변경 0, 웹 POST 0(GET 만). 관측기(`vtest_jswatch.py`)도 안 띄움.
- 내 가상 `dsr_hw_interface2` 는 `127.0.0.1:12345` 에뮬레이터에 붙었고 실기 IP 는 만지지 않았다. 내 매니저에 브로드캐스터가 로드되지 않아 `/dsr01/joint_states` 이중 발행도 없었다.
- **실기 로그는 맥마클2 가 읽었다**(§6): 스포너 흔적 2건 + `robot_description` 수신 1건, 충돌 구간 알람 0건.

## 3. 왜 못 잡았나 — 잔여 확인이 둘 다 틀렸다

1. `pgrep -x ros2_control_node` — 프로세스 이름은 15자에서 잘려 `ros2_control_no` 다. pgrep 이 경고까지 찍었는데(`pattern … longer than 15 characters will result in zero matches`) 0 을 「없음」으로 읽었다. 09-07 E-1 종료 검증(10:53)도 같은 명령이었다 — 그때는 실제로 없었으므로 결과는 맞았지만 방법은 틀렸다.
2. `pgrep -x python3` 뒤 cmdline 스캔 — `ros2 launch` 는 셔뱅 스크립트라 comm 이 **`ros2`** 다. python3 목록에 안 잡힌다.
3. 고친 방법: `/proc/*/cmdline` 전수 스캔(`bringup.launch.py`·`ros2_control_node`·`spawner`), 패턴은 자기 셸을 안 잡도록 쪼갠 문자열. 12:16:16 결과가 §1 마지막 줄.
4. 더 근본: **실기 스택이 떠 있을 수 있는 시간대에는 가상 시험을 도메인 60 에서 하지 않는다.** 가상은 격리 도메인(예: 61)에서 ROS CLI 로만.

## 4. 가상 e2e 의 상태 — 미실행

- 계획(합격 기준·한계 인식)은 T50 원문 그대로 유효하다: 비상정지 POST 200 · 노드 로그 `MoveStop(stop_mode=1) sent → response success` · 관절이 홈 도달 전 정지 · bringup 내린 상태의 「서버 없음」 · 에뮬레이터 3.0.1 ≠ 실기 2.12.1 이라 경로 증명까지만.
- **T51(작전 → 임재범 전달, 12:2x): 가상 e2e 생략.** 실기가 떠 있(었)고 §4 창이 곧 오며, 도메인 61 격리는 또 하나의 미검증 경로라 위험을 늘린다. #359 의 「경로가 열렸다」는 §4 창에서 실기로 본다. 그때까지 아무것도 띄우지 않는다.
- 준비물은 로컬에 있다: `~/vtest_env.sh`(환경) · `~/vtest_jswatch.py`(관절 속도 관측기, 09-06 js_watch 임계 0.02 rad/s) · PR #359 워크트리.

## 5. 실기 로그 대조 — 맥마클2 판독(12:2x), 원문 줄

```text
12:13:52.99 [dsr01.controller_manager]: Received robot description from topic.
12:13:52.99 [WARN]  ResourceManager has already loaded a urdf. Ignoring attempt to reload a robot description.
12:13:53.42 [ERROR] Controller 'joint_state_broadcaster' can not be configured from 'active' state.
12:13:54.25 [ERROR] Controller 'dsr_controller2' can not be configured from 'active' state.
12:15:08.99 [dsr_controller2]:     Access control granted
12:15:10.76 [dsr_controller2]: [callback OnLogAlarm]  level : 1  group : 1  index : 1037
12:19:06~08  Successful 'shutdown' of hardware 'm0609'
```

- 충돌 구간(12:13:53~12:15:09) 알람 **0건**. 실기 로그 전체의 알람은 12:15:10.76 의 `(1, 1, 1037)` 하나 — 뜻은 코드표가 없어 모른다(6-1).
- `Access control granted` 는 `dsr_controller2.cpp:3124`(`MONITORING_ACCESS_CONTROL_GRANT` → `g_bHasControlAuthority = TRUE`). 09-06 bringup 8건 중 이 줄이 찍힌 것은 1건(18:06:55 세션의 18:40:54) — **평소 ROS 컨트롤러는 제어 권한 없이 떠 있다**. 이 플래그를 쓰는 곳은 `OnMonitoringStateCB` 의 복구·서보온 갈래(`:3072·3079·3089·3092`)뿐이고 `move_stop_cb`·`jog_cb` 는 보지 않는다 → **권한 미보유는 safe-stop 자동 해제·자동 서보온을 막지만 정지·조그 거부와는 별개**(맥마클2 가 처음 낸 「권한 미보유 → jog 503」 가설은 소스 대조 뒤 철회). 큐 28 설명으로 쓰지 않는다.

## 6. 참고 — 유령 서비스

맥마클2 가 이 PC 의 `ros2 service list` 에 `/robot_control_node/emergency_stop` 이 보이는데 노드가 없다고 했다. 12:16 `ros2 node list` 에 `/robot_control_node` 는 없다. 수정 노드의 `service_is_ready()` 게이트 대상은 컨트롤러의 `move_stop` 이라 별개지만, 실측 때 `ros2 service list` 만 믿지 말고 노드 존재를 같이 본다.

## 판정

- 결과: **가상 e2e 미실행. 사고 1건(도메인 충돌 77초), 로봇 명령 0.**
- 무엇을 보고: 내 launch 원문 127줄 · `/proc` 스캔 · 도메인 60 노드/토픽/컨트롤러 조회
- 정하지 않는 것: 실기 bringup 을 **누가**(현장 콘솔의 사람, 개인 미특정) 왜 띄웠는지 · `Access control granted`(12:15:08.99)와 내 kill 의 인과 · 알람 1037 의 뜻. 가상 시험은 **생략**(T51: 도메인 하나 더 만드는 것은 위험 증가, §4 창에서 실기로 본다)
