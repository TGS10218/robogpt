# `robot_control_node` 상세 기능 설계

> 상태: 구현 전 설계. 이 문서는 현재 레포의 인터페이스와 이미 승인된 ADR 0001·0002를
> 기준으로 한다. ADR 0003도 `main`에 머지되어 **승인**이므로 그 명령·결과·관측 계약을
> 따른다. 다만 구현(로봇 쓰기 어댑터·`main_ros` 실배선)은 여전히 Phase 3이다.
> `inbox/`의 초기 P&P 다이어그램에만 있는 `MoveJoint`, `MoveLine`은
> 확정 인터페이스가 아니므로, 본 설계의 공개 ROS 계약으로 추가하지 않는다.
> `RobotSnapshot`과 `/rokey/robot/snapshot`은 ADR 0003 결정 3을 따른다.
> 이 문서와 ADR이 어긋나면 ADR이 이긴다.
> 두산 구동 구현은 `m0609_rg2_bringup`으로 DSR 연결을 먼저 만든 뒤, 동일 ROS graph의
> `DSR_ROBOT2` Python API를 호출하는 방식으로 한정한다.

## 1. 목적과 책임 경계

`robot_control_node`는 Doosan M0609과 RG2 그리퍼에 닿는 유일한 ROS 장비 어댑터다.
장비 SDK/DSR 서비스/Modbus는 이 노드 안에서만 호출한다. 다음을 수행한다.

1. 실측 로봇 연결·운동·TCP·관절 상태를 수집하고 최신 관측 캐시를 유지한다.
2. 정책 게이트를 통과한 `home`, `jog`, `stop`만 명령 topic으로 번역한다.
   `emergency_stop`은 `/robot_control_node/emergency_stop` Trigger만 사용한다.
3. RG2 열기·닫기 명령을 검증하고, 장비가 보고한 폭과 파지 감지만 반환한다.
4. 일반 모션과 독립된 비상 정지 경로로 실제 정지를 요청한다.
5. 장비·드라이버·피드백이 없으면 가짜 성공·가짜 telemetry를 만들지 않고 명시적으로 실패한다.

이 노드는 다음을 **하지 않는다**.

- Pick & Place 순서, 파지 후보 선택, hand-eye 변환, pre-grasp 계산: `pick_and_place_worker` 책임
- 자연어·Vision 판단·사용자 승인·HTTP 인증: application/web-api 책임
- 컨베이어·데모·임의 DSR/Python/쉘 명령 실행: 별도 use case와 ADR 없이는 금지
- 마지막 명령을 근거로 `moving`, TCP 좌표, `grip_detected`를 추정하는 행위

## 2. 공개 ROS 계약

### 2-1. 확정 서비스

| 이름 | 타입 | 제공 기능 | 성공 기준 |
| --- | --- | --- | --- |
| `/robot_control_node/emergency_stop` | `std_srvs/srv/Trigger` | 일반 모션을 우회해 DSR 정지/abort를 요청 | 실제 정지 경로가 성공할 때만 `success=true` |
| `/robot_control_node/gripper/command` | `rokey_p2_interfaces/srv/GripperCommand` | RG2 열기·닫기와 실측 피드백 조회 | 장비 명령 완료 및 실측 폭 확인 시만 `success=true` |

`~/emergency_stop`으로 등록하면 노드명이 `robot_control_node`일 때 첫 서비스 이름으로
해석된다. 노드 이름을 변경하거나 namespace를 추가하는 변경은 이 절의 절대 이름을
깨뜨리므로 허용하지 않는다.

#### `emergency_stop` 동작

- 요청 값은 없으며, 연결 여부·일반 모션 상태가 불확실해도 정지를 **시도**한다.
- DSR의 비상 정지 또는 abort API를 호출한다. DIO/별도 Modbus가 실제 안전 사슬에
  포함되는 후속 과제에서만, 동일 호출 안에서 해당 장치 off까지 성공해야 한다.
- 서비스 가용성·SDK 호출·응답 확인을 합쳐 2초 이내에 끝낸다. 호출 전 서비스 대기나
  일반 모션 큐 대기는 하지 않는다.
- 성공 응답 뒤에도 관측 콜백이 `STOPPED`를 보고하기 전까지 telemetry를 임의 변경하지
  않는다. 장비가 실패·타임아웃·미연결을 보고하면 `success=false`와 원인 메시지를 반환한다.
- emergency stop은 그리퍼를 자동으로 열지 않는다.

#### `gripper/command` 동작

| 요청 | 검증 및 장비 동작 |
| --- | --- |
| `mode=open`, `width_m=0.0` | RG2 전체 스트로크 열기. `force_n`은 무시한다. |
| `mode=open`, `width_m>0` | 장비 허용 범위 안의 지정 폭 열기. 범위 밖이면 장비 호출 없이 실패한다. |
| `mode=close` | `width_m`을 0.1 mm, `force_n`을 0.1 N으로 변환해 `RG.move_gripper(width, force)`로 닫는다. |
| 그 외 mode, 음수/NaN/범위 밖 값 | 장비 호출 없이 `success=false`로 거절한다. |

응답 `final_width_m`은 명령값이 아니라 RG2가 읽어 준 최종 폭이다. `grip_detected` 역시
실제 feedback만 사용한다. 이 교육장 RG 드라이버는 그 피드백 API를 제공한다.

- `get_width()`는 holding register 267을 읽어 실제 폭을 mm로 반환한다. 응답에는
  `final_width_m = get_width() / 1000`을 넣는다.
- `get_status()`는 holding register 268을 읽어 상태 목록을 반환한다. `status[0]`은
  Busy, `status[1]`은 내부/외부 grip 감지이며, `grip_detected = (status[1] == 1)`로
  매핑한다. `status[2:7]`의 안전 스위치/안전 회로 상태는 정상 완료로 취급하지 않는다.
- `get_width_with_offset()`은 fingertip offset 포함 폭이므로 `final_width_m`의 기준으로
  `get_width()`와 혼용하지 않는다.

따라서 서비스 완료는 **명령 Modbus write 성공 → 제한 시간 내 Busy 해제 확인 → 실제 폭과
상태 재조회** 순서로 판정한다. write 성공만으로 `success=true` 또는
`grip_detected=true`를 반환하지 않는다. Modbus read/write 오류, 완료 timeout, 또는 안전
상태면 `success=false`를 반환한다.

#### RG2 Modbus 어댑터 결합

참고 예제 `modbus.py`는 RG2를 `onrobot.RG`의 **별도 Modbus TCP 클라이언트**로 생성하고
`move_gripper(...)`, `close_gripper()`, `open_gripper()`를 호출한다. 즉, 팔의
`m0609_rg2_bringup`/`DSR_ROBOT2` 경로와 RG2 명령 경로를 같은 노드 안에서 조합하되,
그리퍼 명령을 DSR motion API로 위장하지 않는다.

| `GripperCommand` 요청 | `Rg2Adapter` 호출 | 추가 조건 |
| --- | --- | --- |
| `open`, `width_m=0.0` | `RG.open_gripper()` | 전체 열기 요청이다. `force_n`은 전달하지 않는다. |
| `open`, `width_m>0` | `round(width_m * 10_000)`으로 0.1 mm 단위로 변환 후 `RG.move_gripper(...)` | RG2 최대값 1100(110 mm)을 넘으면 장비 호출 없이 거절한다. |
| `close` | `round(force_n * 10)`의 0.1 N force 값과 목표 폭을 `RG.move_gripper(width, force)`로 전달 | RG2는 0~400(0~40 N)만 허용한다. 폭·힘 중 하나라도 범위 밖이면 장비 호출 없이 거절한다. |

연결 생성은 `RG(gripper_name, toolcharger_host, toolcharger_port)` 형태로 캡슐화한다.
`gripper_name`, Tool Changer host, TCP port, connect/read timeout은 배포 설정으로 주입하며
host 값은 코드·로그·커밋에 넣지 않는다. 기존 `gripper_modbus_port`와
`gripper_modbus_slave_id`만으로는 Modbus TCP endpoint(host와 port)를 완전하게 표현할 수
없으므로, 이 교육장 구성과 혼용하지 않는다. 구현 시 파라미터 이름을 TCP 의미에 맞게 교체하는 별도 계약 변경과
테스트를 함께 수행한다.

`modbus.py`는 명령 경로를, `onrobot.py`는 `get_width()`와 `get_status()` 기반의 feedback
경로를 제공한다. 연결·명령·관측 중 어느 하나라도 확인하지 못하면 `success=false`를
반환한다. 서비스 callback에서 임의의 `sleep` polling을 추가하지 않으며, bounded timeout을
둔 adapter 수준의 상태 조회만 허용한다.

`onrobot.py`의 `RG` 상수(`rg2.max_force=400`, `rg6.max_force=1200`)는 각각 확인된 RG2
40 N, RG6 120 N 최대 파지력과 대응한다. 따라서 force register는 0.1 N 단위로 해석한다.
`force_n`은 `round(force_n * 10)`으로 변환하며, RG2 노드에서는 0~400만 허용한다. RG6는
현재 P2 대상이 아니지만 같은 adapter를 재사용할 경우에만 0~1200 범위를 적용한다.

### 2-2. 토픽과 명령 채널

제어 평면은 ADR 0002·0003대로 `RobotCommand.msg`만 발행한다. 필드와 허용 값은 아래와 같다. `/rokey/robot/snapshot`은 §2-3의 관측 계약이며, 비표준 `String`/JSON 명령 토픽은 만들지 않는다.

| 필드 | 허용 값/제약 | 노드의 해석 |
| --- | --- | --- |
| `command_id` | 비어 있지 않음 | 추적 ID. 재전송 중복 처리는 상위 제어 평면이 결정한다. |
| `kind` | `home`, `jog`, `stop` | `emergency_stop`은 이 토픽에서 실행하지 않고 거절 결과만 낸다. 정지는 Trigger 서비스만. allowlist 밖 값도 실행하지 않는다. |
| `axis` | `jog`에서만 `x/y/z/rx/ry/rz` | DSR 좌표계와 안전 제한으로 변환한다. |
| `distance` | `jog`에서만 0이 아님 | domain 검증 범위는 -10.0~10.0, 실제 단위·작업공간 제한은 장비 설정으로 추가 검증한다. |
| `speed_ratio` | 0.05~0.5 | DSR 속도/가속도 프로파일의 허용 범위로 변환한다. |

### 2-3. ADR 0003 (승인) — 이 설계가 따르는 계약

| 결정 항목 | 확정 계약 | 적용 규칙 |
| --- | --- | --- |
| `RobotCommand` 명령 topic | `/rokey/robot/command`, `RobotCommand.msg` | 발행 kind는 `home`/`jog`/`stop`만. 발행자는 `web-api` adapter, 구독자는 `robot_control_node`뿐이다. |
| ROS 평면 estop | `/robot_control_node/emergency_stop` Trigger만 | HTTP `{kind: emergency_stop}`는 어댑터가 Trigger로 라우팅한다. 명령 topic으로는 내지 않는다. |
| 명령 QoS | `RELIABLE`, `KEEP_LAST(1)`, `VOLATILE` | 양단 동일. rclpy 기본 프로파일인 `qos=10`은 쓰지 않는다. 재기동 뒤 과거 명령을 재실행하지 않는다. `KEEP_LAST(1)`을 미구현 409에 기대지 않는다. 거절은 두 번째 `home`/`jog`만이며 `stop`은 거절하지 않는다. |
| 명령 완료/실패 | `RobotCommandResult.msg`를 `/rokey/robot/command_result`에 발행 | `command_id`, `success`, `code`, `detail`, `completed_at`을 포함한다. adapter는 같은 ID의 결과만 사용한다. QoS는 `RELIABLE`, `KEEP_LAST(10)`, `VOLATILE`이며 양단 동일. 기본 프로파일인 `qos=10`은 쓰지 않는다. |
| `RobotSnapshot` ROS 타입 | `RobotSnapshot.msg` | link, motion, `has_tcp`/`tcp_mm_deg`, `has_joints`/`joints_deg`, observed stamp, revision, detail. `has_*=false`이면 배열을 쓰지 않고 domain `None`으로 매핑한다. 명령 값이나 추정 상태는 넣지 않는다. |
| telemetry topic·QoS | `/rokey/robot/snapshot`, `BEST_EFFORT`, `KEEP_LAST(1)`, `VOLATILE` | 최신 실측값만 발행하고, web-api는 revision이 역행한 값을 버린다. 구독 QoS는 노드와 동일. rclpy 기본 프로파일인 `qos=10`은 쓰지 않는다. |
| `/robot_control_node/move_joint`, `/move_line` | 공통 서비스로 만들지 않음 | 임의 pose/관절 입력은 allowlist를 우회한다. P&P는 별도 use case·schema·policy·계약 테스트와 ADR이 필요하다. |

구현 PR은 `RobotCommandResult.msg`와 `RobotSnapshot.msg` 추가, rosidl 빌드 등록,
topic 구현, fake 기반 계약 테스트를 한 변경으로 묶는다. 상세 근거는
[`ADR 0003`](../../../../docs/adr/0003-robot-command-observation-contract.md)에서 관리한다.

## 3. 내부 구성 요소와 세부 기능

| 구성 요소 | 세부 기능 | 실패 처리 |
| --- | --- | --- |
| `DsrAdapter` | DSR bringup/서비스 또는 검증된 Python API 연결, home·jog·stop·estop 호출, 현재 관절/TCP/운동상태 수신 | 연결·호출·응답 오류를 원인 코드로 반환; 성공처럼 변환하지 않음 |
| `Rg2Adapter` | `onrobot.RG` Modbus TCP 연결, open/close/폭 명령 변환, 최종 폭·grip feedback 읽기 | 연결/timeout/프로토콜/feedback 오류를 명시 실패로 반환 |
| `ObservedStateCache` | link, motion, TCP, joints, 관측 시각, revision을 실제 콜백으로만 갱신 | 새 관측이 없으면 값 생성 금지; 상위 계층이 stale로 판정 가능하게 시각 보존 |
| `MotionDispatcher` | `home`/`jog`의 단일 in-flight와 `stop`(거절하지 않음) | 두 번째 `home`/`jog`만 대기열 없이 거절. `stop`은 거절하지 않는다. DSR 콜백 선점은 Trigger만 |
| `EmergencyStopLane` | 일반 dispatcher와 독립된 estop 호출 경로 | 모션 진행·큐 포화와 관계 없이 즉시 호출; 2초 내 실패 보고 |
| `GripperController` | 요청 형상·RG2 물리 범위·단위 변환, feedback 검증 | feedback 부재를 성공 파지로 해석하지 않음 |
| `LifecycleGuard` | 초기화 완료 전 명령 거부, 종료 중 신규 호출 거부, in-flight 종료 후 핸들 파괴 | destroy 이후 SDK/ROS 핸들 재사용 금지 |

### 3-1. 두산 bringup 및 Python API 결합

로봇 TCP/IP 연결과 DSR controller 기동은 `m0609_rg2_bringup`이 소유한다.
`robot_control_node`는 controller를 새로 구현하거나 TCP 소켓을 직접 열지 않으며,
bringup이 만든 ROS 2/DSR 경로를 통해 `DSR_ROBOT2` API를 사용한다.

```text
m0609_rg2_bringup (mode=virtual | real, host, port)
    → dsr_controller2 / DRFL
    → DSR_ROBOT2 Python wrapper
    → robot_control_node
```

`gear_pnp.py`와 동일한 초기화 순서는 구현 불변식이다.

1. `rclpy.init()` 후 노드를 `robot_id` namespace(현재 `dsr01`)로 생성한다.
2. `DR_init.__dsr__id`와 `DR_init.__dsr__model`에 파라미터 값을 넣는다.
3. `DR_init.__dsr__node`에 **생성한 `robot_control_node`**를 지정한다.
4. 그 뒤에만 `DSR_ROBOT2`와 `DR_common2`의 필요한 심볼을 import한다.
5. import/연결/제어권 획득 실패 시 서비스는 명시 실패를 반환하고, motion·telemetry를
   꾸며 내지 않는다.

`DSR_ROBOT2` import를 `DR_init.__dsr__node` 설정보다 앞당기면 wrapper가 올바른 ROS
node/namespace를 사용한다는 보장이 사라지므로 금지한다. 실제 모드에서는 bringup의
`host`/`port`만 환경 설정에서 주입하고, 로봇 IP는 코드·문서 예시에 고정하지 않는다.
가상 모드로 동일 경로를 먼저 smoke test한 뒤 real 모드로 전환한다.

### 3-2. 허용 명령과 두산 API 매핑

`DSR_ROBOT2`에는 더 많은 API가 있어도, 공통 관제의 allowlist는 확장하지 않는다.
아래 API만 현재 기능에 연결한다. 호출 시에는 API 반환값과 후속 실측을 함께 확인한다.

| P2 기능 | 사용할 두산 API | 구현 규칙 |
| --- | --- | --- |
| 기동 준비 | `set_robot_mode(ROBOT_MODE_AUTONOMOUS)` | motion 전 올바른 모드인지 확인한다. 수동 교시·설정 단계는 작업 명령으로 자동 전환하지 않는다. |
| tool/TCP 선택 | `set_current_tool`/`set_current_tcp` 계열 | `gear_pnp.py`의 `set_tool`, `set_tcp` 사용례처럼 기등록 이름만 선택한다. 신규 tool/TCP 생성·변경은 설치/보정 절차로 분리한다. |
| `home` | `move_home()` 또는 승인된 home `movej(posj(...))` | home pose와 속도·가속도는 검증된 설정에서만 읽고, 코드에 좌표를 넣지 않는다. |
| `jog` | `jog()` | `x/y/z/rx/ry/rz`를 task-space 축으로 명시 변환하고 BASE/TOOL 기준계를 고정한다. `speed_ratio`는 검증된 백분율로 변환하며, 0이 아닌 distance를 임의 고수준 궤적으로 바꾸지 않는다. |
| P&P 전용 직선 이동 | `movel(posx(...), vel, acc, ref=...)` | 공통 `RobotCommand`가 아니라 승인된 P&P worker use case에서만 호출한다. 입력 pose는 base 좌표계·단위·workspace 검증을 통과해야 한다. |
| P&P 전용 관절 이동 | `movej(posj(...), vel, acc)` | 공통 home 외 임의 관절 배열을 웹/API에 노출하지 않는다. |
| 진행 상태 | `check_motion()`, `get_current_posj()`, `get_current_posx()` 등 조회 API | 실제 controller 응답만 관측 캐시에 반영한다. |
| 일반 정지 | 공급자 문서로 확인된 motion stop API | `stop`은 제어된 정지다. 실제 패키지/firmware에서 사용할 함수명·stop mode를 기동 smoke test로 확인한 뒤 설정에 고정한다. |
| 비상 정지 | 공급자 문서로 확인된 emergency/quick-stop 경로 | `/robot_control_node/emergency_stop`에서만 호출하며 일반 모션 경로를 우회한다. 실제 stop category와 controller 동작은 실기 검증 전 가정하지 않는다. |

`servoj`, `servol`, `speedj`, `speedl` 및 RT streaming API는 고주기 제어용이므로 이
노드의 home/jog/P&P v1 범위에 넣지 않는다. 별도 주기·watchdog·안전 분석 없이 topic 기반
실시간 API를 추가하면 기존 단일 쓰기 경로와 estop 선점 보장이 약해진다.

### 기동

1. 파라미터(`robot_id`, `robot_model`)와 `m0609_rg2_bringup`의 mode/host/port 기동 상태,
   그리고 RG2의 `gripper_name`/Tool Changer host/TCP port 설정을 검증한다. 비밀값·IP·개인 경로는 로그에 남기지 않는다.
2. 위 3-1 절 순서로 `DR_init`과 `DSR_ROBOT2` wrapper를 초기화하고, DSR과 RG2 capability·단위·안전 한계를 읽는다. 실기값은 코드 상수가
   아니라 검증된 설정 파일에서 주입한다.
3. 관측 구독/폴링을 시작하고 첫 실제 관측 전까지 link는 `DISCONNECTED` 또는 `UNKNOWN`이다.
4. 두 서비스를 등록한다. 장비 연결이 실패해도 프로세스를 침묵 성공 상태로 두지 않으며,
   서비스 호출은 명시 실패를 반환한다.

### 일반 명령 실행

명령 채널이 ADR로 확정된 뒤 다음 순서를 사용한다.

1. `RobotCommand.msg` 타입과 필드 형상을 다시 검증한다.
2. `kind`별로 실행기를 분기한다. 이 토픽의 `emergency_stop`은 실행하지 않고 거절
   결과만 낸다. 실제 정지는 Trigger가 `EmergencyStopLane`으로 들어가며
   `MotionDispatcher`를 거치지 않는다.
3. `home`은 홈 위치·속도 프로파일, `jog`는 축·거리·속도·작업공간·soft-limit을 검증한다.
   `stop`은 장비의 제어된 정지 API를 사용하며 emergency stop과 동일시하지 않는다.
4. 거절은 두 번째 `home`/`jog`만이다. 작업 중 `stop`은 거절하지 않는다. DSR 콜백을
   끊는 선점은 Trigger만 보장한다.
5. 실행 결과는 장비 응답과 후속 실측으로 판정한다. 전송 완료만으로 위치 도달·정지·연결을
   확정하지 않는다.

### 관측 상태 갱신

- DSR의 연결, 모션 상태, TCP pose, 관절각 이벤트를 수신하면 원자적으로 캐시를 갱신하고
  revision을 단조 증가시킨다.
- 좌표 단위는 adapter 경계에서 명시적으로 변환한다. core의 `RobotSnapshot`은
  `tcp_mm_deg`, `joints_deg`를 사용하므로 장비 원 단위를 섞지 않는다.
- 관측 시각이 임계값을 넘으면 노드는 예전 관측을 새 값처럼 갱신하지 않는다. 상위
  `RobotControlPolicy`가 `STALE`을 보고 모션을 차단한다.
- 웹 화면은 이 캐시의 실제 관측만 사용해야 하며, 명령 성공 콜백이 telemetry를 덮어쓰면 안 된다.

## 4. 동시성·안전 불변식

```text
명령 topic (home/jog/stop) ──> MotionDispatcher (in-flight 최대 1) ──> DSR
                                                                      ▲
Trigger /emergency_stop ──> EmergencyStopLane ────────────────────────┘
                            (큐 대기 없음. 명령 topic kind 아님)
```

- estop 경로와 일반 모션 경로는 큐·세마포어·스레드풀을 공유하지 않는다.
- HTTP/application의 `RobotControlService`가 먼저 busy를 409로 차단한다. 노드는 이를
  신뢰하되 장비 보호를 위해 내부에서도 둘 이상의 모션을 병렬 실행하지 않는다.
- P1 lifecycle의 순서는 `emergency stop → managed worker 확인 → worker 종료 → idle`이다.
  estop 실패 시 worker를 종료하거나 runtime을 idle로 바꾸는 판단은 하지 않는다.
- rclpy context와 SDK 핸들은 한 소유자만 생성·파괴한다. 종료 시 신규 디스패치를 거부하고
  in-flight 호출이 끝난 뒤 executor/노드/연결을 순서대로 닫는다.
- callback·서비스 요청 경로에서 무기한 `wait_for_service`, `Future.result`, `Event.wait`를
  사용하지 않는다. FastAPI 어댑터의 rclpy future는 ADR 0002의 event-loop bridge를 따른다.

## 5. P&P worker와의 관계

`pick_and_place_worker`는 파지 후보를 받고 camera→base 변환과 pre-grasp/retract를 계산한다.
이 노드는 그 worker가 계산한 임의 pose를 그대로 받는 범용 실행기가 아니다. 그러한 실행
계약은 로봇 충돌·권한 경계를 바꾸므로 P&P 전용 application use case와 명시 schema, 정책,
계약 테스트를 별도로 승인한 뒤에만 만든다.

현재 확정된 경로에서 worker가 사용할 수 있는 로봇 기능은 `GripperCommand`와 안전 정지다.
P&P 모션 실행 경로는 아직 미결정이며, 초안의 `move_line`/`move_joint`를 구현 근거로 삼지 않는다.

## 6. 검증 계획

| 범주 | 검증 |
| --- | --- |
| 인터페이스 | 절대 서비스명과 `Trigger`/`GripperCommand` 타입, `RobotCommand.msg` 상수·필드를 계약 테스트로 확인 |
| 안전 정지 | 모션 in-flight·모션 큐 포화 중 estop이 대기 없이 실행되고 adapter 호출 총시간이 2초 이하인지 fake DSR로 검증 |
| telemetry | 명령 송신만으로 TCP/관절/motion/revision이 변하지 않고, 실제 DSR 관측만 캐시를 바꾸는지 검증 |
| gripper | `RG.open_gripper`/`close_gripper`/`move_gripper` 호출 매핑, Modbus TCP 연결·timeout, `get_status()[0]` Busy 해제 후 `get_width()`·`get_status()[1]`로 응답을 채우는지, 안전 비트·오류에서 성공 처리하지 않는지 검증 |
| 명령 | allowlist 외 kind, jog의 빈 axis/0 거리, 병렬 일반 모션을 거절하는지 검증 |
| lifecycle | estop 실패·worker 미관리·worker 종료 실패 때 runtime이 idle로 전환되지 않는지 기존 lifecycle 테스트와 함께 검증 |
| 실기 | virtual mode에서 서비스 smoke test 후, real mode에서 저속 home/jog, RG2 feedback, estop 지연을 측정; P&P E2E 전 별도 승인 |

## 7. 구현 전 결정 필요 항목

1. **해소:** `m0609_rg2_bringup`이 DSR 연결을 소유하고, `robot_control_node`는
   `DR_init` 초기화 뒤 `DSR_ROBOT2` Python API를 사용한다. `gear_pnp.py`와 같은 결합 방식이다.
2. RG2 `onrobot.RG`는 `get_width()`·`get_status()` feedback, `move_gripper`의 0.1 mm
   폭 단위, 그리고 RG2 0~40 N/RG6 0~120 N에 대응하는 0.1 N force 단위를 제공함이
   확인됐다. 남은 항목은 실기 완료 timeout과 안전 마진이다.
3. P&P의 pose 실행은 공통 `RobotCommandKind` 확장이 아닌 별도 use case로 설계·승인할지.

P&P pose 실행이 확정되기 전 구현 범위는 현재 서비스, ADR 0003의 명령·결과·관측 계약,
그리고 안전한 장비 adapter까지로 제한한다.

## 근거

- `docs/adr/0001-web-robot-control-foundation.md`
- `docs/adr/0002-control-plane-execution-model.md`
- `docs/adr/0003-robot-command-observation-contract.md`
- `docs/web-ros-architecture.md` §2-2
- `ros2/rokey_p2_interfaces/msg/RobotCommand.msg`
- `ros2/rokey_p2_interfaces/srv/GripperCommand.srv`
- `ros2/rokey_p2_robot/rokey_p2_robot/robot_control_node.py`
- `/home/rokey/ws_cobot_pjt/dsr_cobot_ws/src/gear_pnp/gear_pnp/gear_pnp.py` (참고 구현; 저장소 외 파일)
- `docs/reference/DAY1-corecode/Calibration_Tutorial/onrobot.py` (RG 클래스: Modbus TCP, 폭·상태 feedback)
- `docs/reference/DAY1-corecode/Calibration_Tutorial/modbus.py` (RG2 Modbus TCP 명령 예제)
- [Doosan ROS 2 Python API](https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/python_api.html)
- [Doosan ROS 2 operation modes](https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/tutorials/operation_modes.html)
