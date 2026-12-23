# System Services — Doosan ROS 2 jazzy 매뉴얼 요약 + 우리 빌드 대조 + 09-07 실기 확인

- 출처: https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/services/system_services.html (Doosan ROS2 Manual (jazzy) › Services › system Services, 「ROS2 Manual Guide v1.0」). **튜터 확인 사이트**(09-07 12:3x, 한현준).
- 옮긴 사람: 마스터(클로드) 세션(공마3), 09-07 12:4x — 웹 페이지 텍스트를 옮긴 것이라 링크에서 재확인 가능. 서비스 이름 앞에는 우리 스택의 접두 `/dsr01/dsr_controller2/` 가 붙는다(`svc_prefix_ = "dsr_controller2/"`, 컨트롤러 노드 네임스페이스 `/dsr01`).

## 1. 서비스 14개 (페이지 순서)

| # | 서비스 (`system/…`) | 요청 | 응답 | 페이지 설명(원문) |
| --- | --- | --- | --- | --- |
| 1 | `get_robot_mode` | — | `int8 robot_mode`, `bool success` | checking the current operation mode of the robot controller |
| 2 | `set_robot_mode` | `int8 robot_mode` | `bool success` | setting the current operation mode of the robot controller |
| 3 | `get_robot_system` | — | `int8 robot_system`(0 REAL · 1 VIRTUAL), `bool success` | confirming the current operation mode (virtual robot, actual robot) |
| 4 | `set_robot_system` | `int8 robot_system` | `bool success` | setting up the current robot system of the robot controller |
| 5 | `get_robot_speed_mode` | — | `int8 speed_mode`(0 NORMAL · 1 REDUCED), `bool success` | check the current speed mode (normal mode, deceleration mode) |
| 6 | `set_robot_speed_mode` | `int8 speed_mode` | `bool success` | set and change the currently operating speed mode |
| 7 | `set_safe_stop_reset_type` | `int8 reset_type`(0 PROGRAM_STOP=DEFAULT · 1 PROGRAM_RESUME) | `bool success` | define a series of actions to be executed automatically after state transition |
| 8 | `set_safety_mode` | `int8 safety_mode`, `int8 safety_event` | `bool success` | Set the controller safety mode and associated safety event |
| 9 | `get_current_pose` | `int8 space_type`(0 JOINT · 1 TASK) | `float64[6] pos`, `bool success` | check the current position information of each axis |
| 10 | `get_last_alarm` | — | `LogAlarm log_alarm`(`level`·`group`·`index`·`string[] param`), `bool success` | check the most recent log and alarm codes generated |
| 11 | `change_collision_sensitivity` | `int8 sensitivity`(0~100) | `bool success` | configure the collision sensitivity in the robot controller |
| 12 | **`get_robot_state`** | — | `int8 robot_state`, `bool success` | checking information on the current operation mode |
| 13 | **`servo_off`** | `int8 stop_type` | `bool success` | **set the motor and brake power (robot power off)** |
| 14 | **`set_robot_control`** | `int8 robot_control` | `bool success` | set and convert the current operation state |

## 2. enum 표 (페이지 원문) — 우리 빌드와의 대조는 오른쪽

| enum | 값 (페이지) | 우리 빌드 대조 |
| --- | --- | --- |
| **STOP_TYPE** (`servo_off`) | 0 `STOP_TYPE_QUICK_STO` (Internal reservation) · 1 `STOP_TYPE_QUICK` (Quick Stop, 궤적 유지) · 2 `STOP_TYPE_SLOW` (Slow Stop, 궤적 유지) · **3 `STOP_TYPE_HOLD` / `STOP_TYPE_EMERGENCY` (Emergency Stop)** | `ServoOff.srv` 상수 동일(`STOP_TYPE_EMERGENCY = 3`), `DRFC.py:235-239` 동일. **0 을 「Internal reservation」이라 적은 점은 API Manual V1.32 와 같고, 2.12.1 DRL 매뉴얼 `stop(st_mode)`(「Quick stop, Stop Category 1 without STO」)와 다르다** — 6-4 그대로 |
| **ROBOT_STATE** (`get_robot_state`) | 0 INITIALIZING · 1 STANDBY · 2 MOVING · **3 SAFE_OFF** · 4 TEACHING · **5 SAFE_STOP** · **6 EMERGENCY_STOP** · 7 HOMING · 8 RECOVERY · 9 SAFE_STOP2 · 10 SAFE_OFF2 · 11~14 RESERVED · 15 NOT_READY | `DRFC.py:54-69` 동일(`STATE_HOMMING` 철자만 다름), `GetRobotState.srv` 주석 동일 |
| **ROBOT_CONTROL** (`set_robot_control`) | 0 `CONTROL_INIT_CONFIG`(NOT_READY→INITIALIZING) · 1 `CONTROL_ENABLE_OPERATION`(INITIALIZING→STANDBY) · 2 `CONTROL_RESET_SAFE_STOP`(SAFE_STOP→STANDBY) · **3 `CONTROL_RESET_SAFE_OFF`(SAFE_OFF→STANDBY)** · 4 `CONTROL_RECOVERY_SAFE_STOP`(SAFE_STOP2→RECOVERY) · 5 `CONTROL_RECOVERY_SAFE_OFF`(SAFE_OFF2→RECOVERY) · 6 `CONTROL_RECOVERY_BACKDRIVE` · 7 `CONTROL_RESET_RECOVERY`(RECOVERY→STANDBY) | `DRFC.py:74-82` 동일하고 **`CONTROL_SERVO_ON = CONTROL_RESET_SAFET_OFF = 3`**(`:78`, `DRFC.h:162`). `SetRobotControl.srv` 주석은 철자 `SAFET`. 즉 **`set_robot_control 3` = 서보 온** |
| ROBOT_MODE (`get/set_robot_mode`) | 0 MANUAL · 1 AUTONOMOUS · 2 RECOVERY · 3 BACKDRIVE · 4 MEASURE · 5 INITIALIZE · 6 LAST | **다르다**: 우리 `DRFC.py:98-100`·`SetRobotMode.srv` 는 0 MANUAL · 1 AUTONOMOUS · 2 **MEASURE** 셋뿐. 페이지가 더 새 컨트롤러 기준일 수 있다 — **정하지 않는다**, 우리는 0·1 만 쓴다 |
| SAFETY_MODE / EVENT (`set_safety_mode`) | MODE 0 MANUAL · 1 AUTONOMOUS · 2 RECOVERY · 3 BACKDRIVE · 4 MEASURE · 5 INITIALIZE / EVENT 0 ENTER · 1 MOVE · 2 STOP · 3 LAST | 미대조 |
| LOG_LEVEL / LOG_GROUP (`get_last_alarm`) | LEVEL 0 RESERVED · 1 SYSINFO · 2 SYSWARN(기본 기능/동작 오류로 정지) · 3 SYSERROR(안전/장치 오류로 정지) / GROUP 0 RESERVED · 1 SYSTEMFMK · 2 MOTIONLIB · 3 SMARTTP · 4 INVERTER · 5 SAFETYCONTROLLER | `DRFC.py:336-340` 동일. 알람은 `(group, index)` 쌍으로 읽는다 — 1020·1037 이 group 1 과 4 에 겹침([09-06 알람 1020](../마스터PC-작업기록/2026-09-06_1709_M16-알람1020-52건.md)) |

컨트롤러 쪽 핸들러(`dsr_controller2.cpp @816ecb5`, 맥마클2 원문 대조 12:5x — 소스 쪽 정본은 [소스 감사 §3-2 `system/servo_off`](https://github.com/jaebeom/ROKEY_P2_B2/pull/362 "#362 머지 뒤 docs/hardware/doosan-robot2-source.md §3-2"), 이 파일은 매뉴얼 쪽):

```cpp
// :402-407
auto servo_off_cb = [this](... req, ... res) -> void {
    RCLCPP_INFO(..., "servo_off_cb() called and calling Drfl->servo_off()");
    Drfl->servo_off((STOP_TYPE)req->stop_type);
    res->success = true;                       // 무조건 true — DRFL 반환값을 받지도 않는다
};
// :409-414  set_robot_control_cb — 같은 모양: Drfl->set_robot_control(...); res->success = true;
// :348-352  get_robot_state_cb  — res->robot_state = Drfl->get_robot_state();  실제 값을 싣는다
// :750-752  move_stop_cb        — res->success = Drfl->stop((STOP_TYPE)req->stop_mode);  실제 반환값
```

- **`servo_off`·`set_robot_control` 의 `success=True` 는 상수다.** §3 의 1단계·3단계 응답은 「요청이 처리됐다」의 근거가 못 되고, **`get_robot_state` 가 유일한 판정**이다(2단계가 그 역할). `MoveStop` 은 반대로 실제 성공/실패를 준다 — 비상정지를 `servo_off` 로 바꾸면 **응답의 정보량은 줄고**, 대신 **컨트롤러 로그가 남는다**(`servo_off_cb()`·`set_robot_control_cb()`·`get_robot_state_cb()` 는 `RCLCPP_INFO` 를 찍고 `move_stop_cb` 는 안 찍는다).
- 서비스 접두는 셋 다 `system/`(`:2406`·`:2412`·`:2413`)이고 `move_stop` 은 `motion/` 이다.
- `DSR_ROBOT2.py` 에는 `servo_off`·`set_robot_control` 래퍼가 **없고** `get_robot_state` 만 있다(`:711`) — `move_stop` 과 같은 사정이라 직접 서비스 클라이언트로 부른다(#364).

## 3. 09-07 실기 확인 원문 — 한현준(자기 터미널 `~/cobot2_ws`, 튜터 입회). 시각은 컨트롤러 로그로 복원: **12:28:09 · 12:28:48 · 12:29:47**

```console
rokey@rokey:~/cobot2_ws$ ros2 service call /dsr01/dsr_controller2/system/servo_off dsr_msgs2/srv/ServoOff stop_type:\ 3\
requester: making request: dsr_msgs2.srv.ServoOff_Request(stop_type=3)

response:
dsr_msgs2.srv.ServoOff_Response(success=True)
```
> 「다음으로 비상정지 실기 테스트 성공」

```console
~/cobot2_ws$ ros2 service call /dsr01/dsr_controller2/system/get_robot_state dsr_msgs2/srv/GetRobotState {}\
requester: making request: dsr_msgs2.srv.GetRobotState_Request()

response:
dsr_msgs2.srv.GetRobotState_Response(robot_state=3, success=True)
```
> 「다음으로 SAFE_STOP 확인함.」 — **enum 대조: `robot_state=3` 은 `STATE_SAFE_OFF`**(서보 오프·브레이크). `STATE_SAFE_STOP` 은 5 다. 뜻은 「서보가 꺼진 정지 상태」로 읽는 것이 맞다.

```console
rokey@rokey:~/cobot2_ws$ ros2 service call /dsr01/dsr_controller2/system/set_robot_control dsr_msgs2/srv/SetRobotControl robot_control:\ 3\
requester: making request: dsr_msgs2.srv.SetRobotControl_Request(robot_control=3)

response:
dsr_msgs2.srv.SetRobotControl_Response(success=True)
```
> 「다음으로 서보 on 하여 다시 동작할 수 있는 상태로 돌아 왔음을 확인함.」 — `3` = `CONTROL_RESET_SAFET_OFF` = `CONTROL_SERVO_ON`(SAFE_OFF → STANDBY). 페이지 표와 일치.

**컨트롤러 로그 대조**(맥마클2, bringup `2026-09-07-12-26-53-…-1793171` 원문, 12:5x):

```text
12:26:53  ROBOT_STATE : STATE_SAFE_OFF
12:26:56  ROBOT_STATE : STATE_STANDBY
12:28:09  servo_off_cb() called and calling Drfl->servo_off()
12:28:48  get_robot_state_cb() called and calling Drfl->get_robot_state()
12:29:47  set_robot_control_cb() called and calling Drfl->set_robot_control_cb()
12:29:49  [callback OnLogAlarm]  index : 1037
```

- 세 호출이 한현준 원문과 순서·내용이 같다. 그 bringup(12:26:52, `pts/34`)의 터미널 창은 **박성은 세션과 같은 `x-terminal-emulator` 창의 탭**이다(같은 창에서 12:27~12:28 에 `pts/35`·`pts/36` 도 열림; 박성은 세션 답, 맥마클2 대조). **14:3x 한현준 본인 확인**: 「내가 topic과 service 리스트를 보기 위해 실행했고 지금은 껐어」 — 이 bringup 은 한현준이 띄운 것이다(탭 사실은 그대로 참). 서보 오프 → 복구 98 초(사람 조작 간격 포함).
- **서보 오프는 정지 상태에서 눌렀다**: 이 세션의 모션 계열 호출(`movej`·`movel`·`move_home`·`jog`·`move_stop`) 0건, 팔 자세는 세션 시작부터 `0.000 -0.000 1.571 0.000 1.571 0.000`(홈)으로 불변. 즉 「세웠다」가 아니라 「껐다」다 — **모션 중 정지·처짐량(ms·deg)은 여전히 0건**. 어제 물리 E-Stop(17:50)도 정지 상태였다.
- 복구 2 초 뒤 알람 `(1, 1037)` **마스터링 필요** — 오늘 두 번째(12:15:10, 12:29:49), 둘 다 서보 상태가 바뀐 직후. 시연 전 원점 보정 확인 항목.
- `grep -c set_robot_control_cb` 는 한 줄에 문자열이 두 번 있어 **2 로 센다** — 호출은 1회.

**아직 미기록**: 모션 중 `servo_off(3)` 의 정지 ms 와 처짐량 · E-Stop 담당·반경 비움. 다음 `servo_off` 전에 `ros2 bag record -o ~/archive/2026-09-07/servo_off_sag /dsr01/joint_states`(저장소 밖)를 먼저 띄우면 100 Hz 로 남는다. **실기 §4 창에서.**

## 4. 결정 — 한현준(12:3x)

> 「해당 서비스들을 사용하는 것으로 비상정지하는 것으로 고정」

- 뜻: 웹 비상정지의 원시 명령은 **`servo_off {stop_type: 3}`**(HOLD/EMERGENCY 뒤 서보 오프 → SAFE_OFF). 복구는 **`set_robot_control {robot_control: 3}`**(SAFE_OFF → STANDBY, 서보 온). 상태 확인은 `get_robot_state`.
- `motion/move_stop`(#359, 큐 32 ①)은 **일반 Stop**(궤적 유지·서보 유지)으로 남는다. 두 원시 명령은 성격이 다르다 — MoveStop(1)은 범주 2, servo_off(3)은 정지 뒤 전원 차단이라 범주 1 모양.
- **기본값은 `move_stop` 으로 두었다(#364, 13:0x)** — 한현준 「servo_off(3) 로 고정」은 `estop_primitive:=servo_off` 한 줄로 켤 수 있고, 켤지는 임재범 결정(큐 41). 이유는 아래 자동 서보온 사슬이 **소스로 확정**됐기 때문이다(큐 42, 맥마클2 13:0x, 공마3 재확인):
  1. `init_state = FALSE`(`:3084`)는 `g_bHasControlAuthority` 가드(`:3079`) **안**이다. 그런데 이 플래그는 **거짓으로 남는다**(정정 13:1x, 맥마클2): 연결은 기동 때 `dsr_hw_interface2` 가 `MANAGE_ACCESS_CONTROL_FORCE_REQUEST` 로 **권한을 늘 받는다**(launch 로그 `INITIAL AUTHORITY GRANTED !!!` — 09-06 실기·09-07 가상 모두) 그리고 그 뒤 `dsr_controller2::on_configure`(`:124-140`)가 `set_on_monitoring_access_control` 등 콜백을 **덮어쓴다**. 컨트롤러의 `g_bHasControlAuthority` 는 `hpp:520` 의 FALSE 에서 시작해 자기 콜백이 GRANT 를 본 적이 없으니 FALSE 다 — **권한은 있는데 컨트롤러만 「없다」고 믿는 오래된 플래그**. 그래서 자동 복구 4분기(`:3072·3079·3089·3092`)와 `init_state` 소비가 죽어 있고 **무장 상태가 유지**된다. 컨트롤러 콜백이 **새** GRANT 이벤트를 보면(12:15:08 사례 — 그때 STANDBY 라 `break`) 플래그가 TRUE 가 된다.
  2. 권한 GRANT 순간 `:3126 g_bHasControlAuthority = TRUE; :3127 OnMonitoringStateCB(GetRobotState())` — **즉시 현재 상태로 재평가**.
  3. 따라서 `servo_off(3)` → SAFE_OFF → **컨트롤러 콜백이 새 GRANT 이벤트를 보는 순간**(펜던트 조작 등, 언제 오는지 예측 불가) → `:3081 CONTROL_SERVO_ON` + `:3082 AUTONOMOUS` → **비상정지가 아무도 명령하지 않았는데 풀린다.** 한 번 소비되면 그 컨트롤러 프로세스 수명 동안은 안전.
  4. 파생: ROS 가 권한을 쥔 채 컨트롤러는 들어오는 권한 `REQUEST` 를 `:3119` 에서 **자동 거절**(`RESPONSE_NO`)한다 → **bringup 이 떠 있는 동안 사람이 펜던트에서 제어권을 못 가져간다.** 09-06 18:06 의 펜던트 복구(안전복구 → 서보 On)는 bringup 을 내린 뒤(17:52:23)라 됐다. 복구를 펜던트로 하려면 bringup 을 내리거나, ROS 로 `set_robot_control` 을 쳐야 한다.
  → 큐 42 의 선택지 ⓐ「시연 전에 펜던트에서 권한을 ROS 로 넘긴다」는 **전제가 없다**(이미 ROS 가 갖고 있다). 항목을 다시 써야 한다(작전).
  → #364 는 `settled` 판정 뒤에도 **보류 감시**(1 Hz `get_robot_state`, 최대 600 s)를 두어 SAFE_OFF 를 벗어나면 `…:released` 를 증거 토픽에 낸다(2 s 창 밖의 풀림을 잡는 유일한 경로). 위험 창은 「컨트롤러 콜백이 새 GRANT 를 보는 순간」이고, 그것이 언제 오는지는 우리가 모른다.
- 큐 32 갱신·SOP §5-3/§5-4 문구는 작전 소유.
- **성공 판정은 응답이 아니라 상태이고, 「도달」이 아니라 「머무름」이다.** 드라이버 `OnMonitoringStateCB` 는 `STATE_SAFE_OFF` 를 보면 **제어 권한이 있고 `init_state` 가 남아 있을 때 `set_robot_control(CONTROL_SERVO_ON)` + `set_robot_mode(AUTONOMOUS)` 로 서보를 다시 켠다**(`dsr_controller2.cpp:3078-3086`, `init_state` 는 `hpp:523` 에서 TRUE 로 시작해 한 번만 소모). 즉 **우리 드라이버가 우리 `servo_off` 를 취소할 수 있다.** 12:26 세션은 `Access control granted` 가 없어 지금은 비활성이지만, 권한은 예고 없이 넘어온다(어제 18:20:54, 오늘 12:15:08) — 잠복 상태. #364 는 전송 직전 `pre` 상태 + 창(기본 2 s, 0.25 s) 전체를 읽고 `settled`(머무름) / `bounced`(정착 뒤 이탈) / `unobserved`(창 안에 정착 미관측, 실패 아님)로 판정을 낸다. `get_robot_state_cb` 는 「called」만 찍고 값은 안 찍으므로 값의 기록 경로는 이 증거 토픽뿐이다.
- **복구가 늘 `set_robot_control 3` 하나로 되는지는 모른다.** 3 은 `SAFE_OFF → STANDBY` 전용이다. 상태가 `SAFE_STOP`(5)이면 2(`CONTROL_RESET_SAFET_STOP`), `SAFE_OFF2`(10)면 5(`CONTROL_RECOVERY_SAFE_OFF`, RECOVERY 경유)다. 한현준이 실기에서 본 것은 `SAFE_OFF` 한 갈래뿐 → **복구 절차는 `get_robot_state` 로 상태를 읽고 갈라야 한다**(튜터에게 「`servo_off(3)` 뒤 상태가 항상 SAFE_OFF 인가」 확인 후보).
- 정하지 않는 것: 이 경로의 **정지 시간(ms)**, 모션 중 동작, 7122 와의 관계(E-Stop 중 ROS 종료가 아니라 ROS 가 낸 SAFE_OFF 라 다를 수 있음) — 전부 실기 측정 뒤.
