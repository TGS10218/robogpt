# ADR 0003 — 로봇 명령·결과·관측 ROS 계약

- 상태: 승인
- 날짜: 2026-09-02
- 기준: [ADR 0001](0001-web-robot-control-foundation.md), [ADR 0002](0002-control-plane-execution-model.md)

## 맥락

ADR 0002는 명령에 `RobotCommand.msg`를 쓰도록 정했지만 topic 이름과 QoS, 완료 결과,
telemetry의 ROS 타입은 정하지 않았다. 이 공백은 명령 전송 성공을 실행 성공으로 표시하거나
초안의 범용 모션 서비스를 도입할 위험을 만든다.

## 결정

### 1. 명령 topic

일반 명령은 `/rokey/robot/command` 하나만 사용하며 `RobotCommand.msg`만 발행한다.

- 발행자: `web-api`의 `adapters/ros` 구현만
- 구독자: `robot_control_node`만
- QoS: `RELIABLE`, `KEEP_LAST(1)`, `VOLATILE`

web-api `adapters/ros`의 발행 QoS는 노드 구독과 동일하다. rclpy 기본 프로파일인
`qos=10`(Reliable KeepLast(10))은 쓰지 않는다.

`VOLATILE`은 재기동 뒤 과거 명령의 재실행을 막는다. 이 topic에 발행하는 kind는
`home`, `jog`, `stop`뿐이다. `emergency_stop`은 이 topic의 허용 kind가 아니다.

HTTP `POST /api/robot/commands {kind: emergency_stop}`는 ADR 0002 결정 4대로 남는다.
어댑터는 그 kind를 `/rokey/robot/command`가 아니라
`/robot_control_node/emergency_stop` Trigger로 라우팅한다.
`RobotCommand.msg`의 `KIND_EMERGENCY_STOP`은 HTTP/domain 스키마용이며 이 topic에는
내지 않는다. 노드가 이 topic에서 그 kind를 받으면 실행하지 않고 결과
`success=false`만 낸다.

거절은 두 번째 `home`/`jog`만이며, `stop`은 거절하지 않는다. HTTP `{kind: stop}`은
이미 모션 중에도 허용된다. DSR 콜백을 끊는 즉시 선점은 Trigger
`/robot_control_node/emergency_stop`만 보장한다. 명령 topic의 `stop`에 그 기대를
두지 않는다.

> [!WARNING]
> **4인 합의 대기 — 위 문장의 개정 제안 (2026-09-07 12:2x, 작전(클로드))**
>
> [#359](https://github.com/jaebeom/ROKEY_P2_B2/pull/359) 가 명령 topic 에 **두 번째
> 구독을 estop 콜백 그룹으로** 달아 `stop` 을 선점 경로로 만듭니다. 그러면 위의
> 「명령 topic 의 `stop` 에 그 기대를 두지 않는다」가 **코드보다 보수적인 문장**이 되고,
> 계약과 구현이 갈립니다. 머지(클로드)가 이 어긋남을 근거로 #359 를 hard-block 했고,
> 그 판단이 맞습니다.
>
> **제안**: 「DSR 콜백을 끊는 즉시 선점은 Trigger `/robot_control_node/emergency_stop`
> **과 명령 topic 의 `stop`** 이 보장한다 — `stop` 은 motion lane 이 아니라 stop lane
> (estop 콜백 그룹)의 두 번째 구독으로 실행되므로 블로킹 중인 `home`/`jog` 콜백 뒤에
> 줄 서지 않는다」로 바꾸고, 「보장」의 뜻을 **「요청이 나간다」이지 「관절이 선다」가
> 아니다**로 한정합니다.
>
> **합의 전에는 본문 문장이 유효합니다.** 이 제안은 #359 배포 뒤 실기 시험 A~D 의
> 실측(`MoveStop` 응답 시각·관절 정지 시각)을 근거로 확정하는 것이 정확합니다 —
> 지금 고치면 또 실측 없는 계약 문장이 됩니다([레슨런 0906](../lessons/0906.md) §15).
>
> **09-07 14:5x — 그 실측이 나왔습니다**([#372](https://github.com/jaebeom/ROKEY_P2_B2/pull/372), bag 100 Hz).
> 배포 뒤 첫 실기에서 **모션 중 명령 topic 의 `stop` 이 팔을 세웠습니다**(F-2): `home` 실행 중 stop POST 20.871 →
> **정지 시간 53 ms · 정지 거리 0.152° · 명령 시각 속도 7.71°/s**, J3 103.2° → 102.4° 에서 정지(홈 90° 미도달),
> 알람 0, STANDBY. 정지 상태(F-1)에서는 `MoveStop(2)` 컨트롤러 응답 `success=True` 3.4 ms — **이 3.4 ms 를 정지 성능으로 인용하지 않습니다.** 전 관절 `|v|` 가 `0.0000°/s` 인 **400 표본 구간**에서 잰 **왕복 시간**이고, **이동 중에는 같은 왕복이 122~142 ms** 입니다([#391](https://github.com/jaebeom/ROKEY_P2_B2/pull/391)). **세 값을 갈라 옮기지 마십시오** — 조건(팔 정지 상태)·금지(정지 성능 아님)·대비값(이동 중 122~142 ms)이 한 덩어리여야 합니다(09-08 작전, 인수인계 미이행 1번).
>
> **응답은 관절이 선 뒤 +72 ms 에 왔습니다**(125 ms). 이 ADR 이 「보장」을 **「요청이 나간다」로 한정**해야 하는
> 이유가 숫자로 나왔습니다 — **서비스 응답을 정지의 증거로 쓰면 정지 시간을 2.3~2.5 배 늦게 잽니다.**
> (**09-08 정정.** 원래 「3~5 배」로 적혀 있었는데 **관측기 값(23~43 ms)을 분모로 쓴 값**이었다. 같은 문단이 그 값을 물리고 「시험표에는 bag 값을 쓴다」고 정했는데 **비율만 다시 안 쟀다.** bag 기준: F-2 `125.2/53=2.36` · F-2e `122.4/51=2.40` · F-2b `141.5/62=2.28` · F-2be `138.8/60=2.31`. **결론은 안 바뀐다 — 응답으로 정지를 판정하지 않는다.** 다만 판정 창 `T`(큐 10)를 정할 때 2.4 배와 5 배는 다른 수다.)
>
> **이 실측이 뒷받침하는 것과 아닌 것.** 뒷받침하는 것: 「`stop` 이 블로킹 중인 `home` 콜백 뒤에 줄 서지 않는다」
> — 실제로 그랬습니다. 뒷받침하지 **않는** 것: ① **가속 중**에 잰 값이라(7.71°/s) 시연 속도의 정지 거리가
> 아닙니다 ② 쓰인 것은 `stop` 레인의 **`MoveStop(2)`** 이고 **estop 레인의 `MoveStop(1)` 은 아직 0건**입니다.
>
> **09-07 저녁 bag 재계산 — 판정 창 `T` 를 서비스 응답으로 잡으면 안 됩니다**(맥마클2,
> [#391](https://github.com/jaebeom/ROKEY_P2_B2/pull/391)). 다섯 회차를 같은 자로 다시 재니
> `MoveStop` 왕복은 **팔이 서 있을 때 3.4 ms, 이동 중에는 122~142 ms** 였습니다(36~41배).
> F-1 의 3.4 ms 는 정지 상태 값입니다 — 14:48:41~45 의 전 관절 `|v|` 최대가 0.0000°/s(400표본).
> 같은 구간에서 **관절은 9~11 ms 에 꺾이고 40~60 ms 에 섭니다.** 즉 **응답은 팔이 이미 선 뒤
> 73~82 ms 에 옵니다**(F-2 +75.2 · F-2e +73.4 · F-2b +82.5 · F-2be +77.8). 위 문단의 「+72 ms」는
> 정지 시간을 53 ms 로 잡았던 첫 계산이고, 재측정에서 같은 회차가 50 ms 로 바뀌어 +75.2 가
> 됐습니다 — 결론은 같습니다. 정지의 판정 창은 `/dsr01/joint_states`(또는 `robot_state` 폴링)로
> 잡습니다. 서비스 응답은 **「요청이 나갔다」의 증거일 뿐 「관절이 섰다」의 증거가 아닙니다.**
> 따라서 「관절이 선다」로 넓히지 않고 제안 문구를 그대로 둡니다. `KEEP_LAST(1)`은 재기동 뒤 과거 명령 재실행을 막는 용도이며, ADR 0002의
모션 큐 409(아직 미구현)에 기대어 동시 명령을 한 칸으로 보장하지 않는다.

### 2. 명령 결과 topic

`RobotCommandResult.msg`를 추가하고 `robot_control_node`는
`/rokey/robot/command_result`에 발행한다.

| 필드 | 의미 |
| --- | --- |
| `command_id` | 원 명령과 결과를 연결하는 필수 ID |
| `success` | 장비 실행과 확인의 성공 여부 |
| `code` | 안정적인 오류/결과 코드 |
| `detail` | 운영자용 제한 길이 상세 메시지 |
| `completed_at` | 결과를 관측한 시각 |

QoS는 `RELIABLE`, `KEEP_LAST(10)`, `VOLATILE`이다. web-api `adapters/ros`의 구독
QoS는 노드 발행과 동일하다. rclpy 기본 프로파일인 `qos=10`(Reliable KeepLast(10))은
쓰지 않는다. web adapter는 동일 `command_id`의
결과만 사용하며, DDS 전달 성공을 실행 성공으로 표시하지 않는다. 결과 timeout은 일반 모션
timeout 계층에서 설정하며 estop의 2초 예산과 공유하지 않는다.

> **미해결 — `home` 의 `completed` 는 「관절이 섰다」가 아니라 「관절이 아직 안 움직였다」입니다**
> (맥마클2 bag 재계산, [#391](https://github.com/jaebeom/ROKEY_P2_B2/pull/391)).
> `move_home()` 은 즉시 반환하고 `dsr.home()` 은 그 반환값만 보고 completed 를 냅니다
> (`ros2/rokey_p2_robot/rokey_p2_robot/dsr.py`). 실측으로 그 보고는 관절이 움직이기
> **82~116 ms 전**(n=6)에 나옵니다 — 09-07 20:12 의 `home` 회차가 여섯 번째 점(82.1 ms)이고,
> 그 회차에서 홈 각도 `[0,0,90,0,90,0]` 도 같이 나왔습니다.
>
> 여기에 걸리는 것이 하나 더 있습니다. `RobotControlService.execute` 는 `finally` 에서
> `motion_slot.release()` 를 하므로 **모션 슬롯도 같은 만큼 일찍 열립니다.** 그 순간
> `robot.motion` 은 아직 `idle` 이라 `policy.validate` 의 `ROBOT_MOVING` 게이트도 통과합니다.
> **「한 모션만 in-flight」 보장에 82~116 ms 의 구멍이 있습니다** — 「완료」를 보고 곧바로 보낸
> 두 번째 `home`/`jog` 는 거절되지 않고 **받아들여집니다.**
>
> **여기서 아는 것은 「게이트가 통과한다」까지입니다.** 그 두 번째 명령이 드라이버까지 갔을 때
> **로봇이 무엇을 하는지는 미측정입니다**(맥마클2 지적). 드라이버 `_motion_lock` 도
> `move_home()` 반환과 함께 이미 풀려 있어 거기서도 안 걸리므로, 첫 모션이 실행 중인 상태로
> 두 번째 `move_home`/`movej` 가 DSR 에 들어갑니다. 궤적이 교체되는지 · 큐에 쌓이는지 ·
> 오류가 나는지는 **저장소에도 없고 09-07 bag 에도 그런 회차가 없습니다.** 위험한지 아닌지를
> 이 문단으로 판단하지 마십시오 — 아직 재지 않았습니다.
>
> 재는 법: `home` 을 걸고 completed 직후(100 ms 안) 두 번째 `home` 을 **스크립트로** 한 번 쏘면
> bag 에 답이 남습니다. **F-2c 본 측정 뒤에** 합니다 — 궤적이 교체되는 쪽이면 그 회차의 정지
> 측정이 못 쓰게 됩니다.
>
> 지금 고치지 않는 이유: 막으려면 도착을 기다려야 하는데 `home` 에는 도착 판정이 없고
> (`jog` 만 폴링한다) **홈 목표 각도가 저장소 어디에도 없습니다**(`DR_HOME_TARGET_USER` 는
> 각도가 아니라 홈 선택자다). 실측 없이 계약을 고치지 않는다는 이 ADR 의 규칙 그대로,
> **다음 실기에서 홈 각도를 펜던트로 읽고** 도착 판정을 붙인 뒤 결정합니다. 그 전까지
> 화면·후속 동작은 **「완료 = 멈춰 있다」를 전제하면 안 됩니다.**

구현할 메시지 정의는 다음과 같다.

```text
# RobotCommandResult.msg
string command_id
bool success
string code
string detail
builtin_interfaces/Time completed_at
```

### 3. 관측 telemetry

`RobotSnapshot.msg`를 추가하고 `robot_control_node`는
`/rokey/robot/snapshot`에 발행한다.

| 필드 | 의미 |
| --- | --- |
| `link` | `disconnected`, `connected`, `stale`, `error` 중 실제 연결 상태 |
| `motion` | `unknown`, `idle`, `moving`, `stopped` 중 실제 운동 상태 |
| `has_robot_state` | 컨트롤러 상태 실측 여부. false면 `robot_state`를 쓰지 않는다 |
| `robot_state` | `system/get_robot_state`의 값(0~15). `has_robot_state`가 true일 때만 유효 |
| `has_tcp` | TCP 실측 여부. false면 `tcp_mm_deg`를 쓰지 않는다 |
| `tcp_mm_deg` | 실측 TCP 6축, mm·deg. `has_tcp`가 true일 때만 유효 |
| `has_joints` | 관절 실측 여부. false면 `joints_deg`를 쓰지 않는다 |
| `joints_deg` | 실측 관절 6축, deg. `has_joints`가 true일 때만 유효 |
| `observed_at` | 장비 상태를 관측한 시각. stamp 0은 관측 시각이 아니다 |
| `revision` | 단조 증가 revision |
| `detail` | 제한 길이 진단 상세 |

ROS 고정 배열은 결측을 표현하지 못한다. `Detection.msg`의 `has_position`과 같이
플래그를 두고, 어댑터는 `has_tcp`/`has_joints`가 false이면 domain
`RobotSnapshot.tcp_mm_deg`/`joints_deg`를 `None`으로 매핑한다. 배열의 0을 원점
좌표로 올리지 않는다. `observed_at`이 0이면 domain `observed_at`은 `None`이다.

`robot_state`도 같은 규약이다. **0은 `INITIALIZING`이라는 실제 상태**여서 숫자
하나를 「못 읽음」으로 뺄 수 없다. `has_robot_state`가 false이면 domain
`robot_state`는 `None`이고, **화면은 그것을 정상으로 표시하지 않는다** — 해석할
수 없는 `link`/`motion`을 `ERROR`/`UNKNOWN`으로 떨어뜨리는 것과 같은 규칙이다.
`link`/`motion`만으로는 서보가 꺼진 것을 표현할 수 없다: 09-06 17:50과 09-07
16:03의 물리 E-Stop에서 둘 다 `connected`/`idle`로 읽혔다.

QoS는 `BEST_EFFORT`, `KEEP_LAST(1)`, `VOLATILE`이다. web-api `adapters/ros`의 구독
QoS는 노드 발행과 동일하다. rclpy 기본 프로파일인 `qos=10`(Reliable KeepLast(10))은
쓰지 않는다. telemetry는 최신 실측만 발행하고,
명령 발행이나 결과 callback으로 갱신하지 않는다. web-api는 revision이 역행한 값을 버린다.

구현할 메시지 정의는 다음과 같다.

```text
# RobotSnapshot.msg
string link
string motion
bool has_robot_state
int8 robot_state
bool has_tcp
float64[6] tcp_mm_deg
bool has_joints
float64[6] joints_deg
builtin_interfaces/Time observed_at
uint64 revision
string detail
```

### 4. 범용 motion 서비스 금지

`/robot_control_node/move_joint`와 `/robot_control_node/move_line`은 만들지 않는다.
임의 관절·pose 입력은 ADR 0001의 allowlist를 우회한다. Pick & Place pose 실행이 필요하면
별도 application use case, 명시 schema, policy, 계약 테스트를 포함한 ADR을 먼저 승인한다.

## 결과

다음 구현 PR은 한 묶음으로 수행한다.

1. `RobotCommandResult.msg`, `RobotSnapshot.msg`와 rosidl CMake/package 의존성을 추가한다.
2. `robot_control_node`의 명령 구독, 결과 발행, 실측 snapshot 발행을 구현한다.
3. `adapters/ros`의 command-result correlation과 snapshot cache를 구현한다.
4. fake 기반 계약 테스트로 topic 이름, QoS, 결과 상관관계, stale/revision, 과거 명령
   비재실행을 검증한다.

이 ADR은 P&P의 pose 실행 API, 일반 모션 timeout의 수치, 장비별 workspace 제한을 정하지 않는다.
