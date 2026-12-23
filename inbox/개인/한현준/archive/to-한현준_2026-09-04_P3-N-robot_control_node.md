# to. 한현준 — 2026-09-04 (금) P3-N `robot_control_node`, 지금 시작

> 태그: `로봇` `Phase 3` `요청`
> 작성: Claude Code (임재범 요청). **읽는 용도**입니다. 틀린 부분은 말만 해 주세요.
> 계약은 [ADR 0003](../../../../docs/adr/0003-robot-command-observation-contract.md)이 소유하고,
> 이 문서와 어긋나면 ADR 이 이깁니다.

## 왜 지금 이것인가

오늘 낮 기준으로 Phase 3 코드 중 **비어 있는 칸은 `robot_control_node` 하나**입니다.
웹 쪽 어댑터(#132), 모션 큐·estop 레인(#135), supervisor(#138), 호스트 스택 기동
경로(#140), 메시지 세 종(#129)은 전부 `main` 에 있습니다. 월요일 M9(브라우저 →
가상 로봇 `home`/`jog`)가 이 노드를 기다립니다.

기한: **토요일 18:00** 까지 PR. 그때까지 없으면 원클(원격 클코)로 넘기는 것으로
작전 계획에 적어 두었습니다(소유 예외, 한현준 동의 전제).

**실로봇에는 붙이지 않습니다.** 수업장에 로봇이 있어도 이번 주 실로봇은 수요일
M16 이고, 이 노드는 가상 모드(`mode:=virtual`)로만 개발·검증합니다.

## 이미 `main` 에 있어서 그대로 쓰면 되는 것

| 무엇 | 어디 | 쓰는 법 |
| --- | --- | --- |
| `RobotCommand.msg` | `ros2/rokey_p2_interfaces/msg/` | `command_id` `kind` `axis` `distance` `speed_ratio`. `kind` 상수 `home`/`jog`/`stop`/`emergency_stop`, 축 `x y z rx ry rz` |
| `RobotCommandResult.msg` | 같은 곳 (#129) | `command_id` `success` `code` `detail` `completed_at`. **`success` 는 장비 실행·확인이지 DDS 전달이 아님** |
| `RobotSnapshot.msg` | 같은 곳 (#129) | `link` `motion` `has_tcp` `tcp_mm_deg[6]` `has_joints` `joints_deg[6]` `observed_at` `revision` `detail`. 실측 없으면 `has_*=false`, 배열은 쓰지 않음 |
| 웹 어댑터가 기대하는 이름·QoS | `src/rokey_p2/adapters/ros/robot.py` (#132) | 아래 표 그대로. 여기서 바꾸면 웹과 갈라집니다 |
| 호스트 가상 bringup | [M6 기록](../../../주제/마스터PC-작업기록/2026-09-04_1132_M6-가상-bringup-스모크.md) | `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=virtual host:=127.0.0.1 port:=12345 rviz:=false` — 노드 `/dsr01/controller_manager`, `/dsr01/dsr_controller2`, `/dsr01/joint_state_broadcaster` 가 뜹니다. 에뮬레이터는 `dsr01_emulator` 컨테이너로 자동 기동·회수 |
| 웹을 호스트 로봇 스택과 같이 띄우기 | `scripts/compose-up.sh` (#140) | `ROBOT_STACK=host scripts/compose-up.sh` — 월요일 M9 가 이 경로 |
| 본인 설계 | [`robot-control-node-상세-기능-설계.md`](../robot-control-node-설계/robot-control-node-상세-기능-설계.md) §2~4 | 계약 해석의 기준. `DR_init` → `DSR_ROBOT2` import 순서(§3-1)는 불변식 |

### 노드가 맞춰야 하는 이름과 QoS (어댑터 쪽 상수 그대로)

| 채널 | 이름 | 타입 | QoS | 노드의 역할 |
| --- | --- | --- | --- | --- |
| 명령 | `/rokey/robot/command` | `RobotCommand` | RELIABLE · KEEP_LAST(1) · VOLATILE | **구독**. 오는 `kind` 는 `home`/`jog`/`stop` 뿐 |
| 결과 | `/rokey/robot/command_result` | `RobotCommandResult` | RELIABLE · KEEP_LAST(10) · VOLATILE | **발행**. 같은 `command_id` |
| 관측 | `/rokey/robot/snapshot` | `RobotSnapshot` | BEST_EFFORT · KEEP_LAST(1) · VOLATILE | **발행**. 실측만 |
| 비상 정지 | `/robot_control_node/emergency_stop` | `std_srvs/Trigger` | — | **서비스**. 스켈레톤에 이미 있음 |

rclpy 기본 프로파일(`qos=10`)은 쓰지 않습니다. 한쪽만 다르면 **에러 없이 0건**입니다.

## 이번 PR 에서 만들 것 (범위 고정)

1. `/rokey/robot/command` 구독 → `kind` 분기. `home`·`jog`·`stop` 만 실행한다.
   토픽으로 `emergency_stop` 이 오면 실행하지 않고 `success=false` 결과만 낸다
   (ADR 0003 결정 1).
2. 실행 결과를 `/rokey/robot/command_result` 로. `success` 는 DSR 응답과 후속
   실측으로 판정한다 — 전송 완료가 아니다.
3. `/rokey/robot/snapshot` 주기 발행. 값은 DSR 에서 읽은 것만(연결·모션 상태·TCP·관절).
   연결 전에는 `link=disconnected`, `has_*=false`. **마지막으로 보낸 명령으로 상태를
   추정하지 않는다.** `revision` 은 단조 증가.
4. `emergency_stop` Trigger 는 실제 정지 API 가 성공할 때만 `success=true`. 지금
   스켈레톤이 그렇게 돼 있으니 그 성질을 유지한다. 일반 모션 경로(큐)를 타지 않는다.
5. 두 번째 `home`/`jog` 는 대기 없이 거절(`success=false`, 안정된 `code`). `stop` 은
   거절하지 않는다.
6. `DR_init.__dsr__id/model/node` 를 먼저 채우고 그 뒤에만 `DSR_ROBOT2` 를 import
   (설계 §3-1). 네임스페이스 `dsr01`.

**넣지 않는 것**: `move_joint`/`move_line` 류 범용 서비스(ADR 0003 결정 4), 임의 DRL·
스크립트 실행, 그리퍼(`GripperCommand` 는 이 PR 뒤 별도 PR), 컨베이어. 로봇 IP·홈 경로는
코드·로그·커밋에 넣지 않는다.

## 테스트 — CI 에는 ROS 가 없다

CI 는 `rclpy` 없이 돕니다. 그래서 **판단 로직을 rclpy 없는 모듈로 빼고** 그 모듈을
pytest 로 잠급니다. 같은 패턴이 이미 있습니다:
`ros2/rokey_p2_vision/rokey_p2_vision/latency.py` ↔ `tests/test_vision_latency.py`,
`publish_gate.py` ↔ `tests/test_vision_publish_gate.py`.

| 빼낼 로직(예) | 잠글 것 |
| --- | --- |
| `kind` 분기·busy 거절·결과 `code` | 토픽으로 온 `emergency_stop` 은 실행 안 함, 두 번째 `home`/`jog` 즉시 거절, `stop` 은 통과 |
| 스냅샷 매핑 | 관측 없으면 `has_*=false`·배열 미기록, `revision` 단조, 명령 송신으로 값이 안 바뀜 |
| QoS 상수 | 어댑터 쪽 상수와 같은지(`tests/test_vision_qos.py` 가 하는 방식) |

fake DSR(메서드 몇 개짜리 클래스)로 노드 로직을 돌립니다. 실 DSR 호출은 얇은
어댑터 클래스 한 곳에만 둡니다.

## 개발 환경

- 본인 PC 의 DSR 워크스페이스(`cobot2_ws`)에 이 저장소 `ros2/` 를 **overlay** 로 얹어
  `colcon build --packages-select rokey_p2_interfaces rokey_p2_robot`. 워크스페이스에
  `rokey_p2_interfaces` 가 없다는 것은 어제 목록에서 확인했습니다.
- 가상 bringup 을 띄우고(위 M6 명령) 노드를 실행, `ros2 topic echo /rokey/robot/snapshot`
  으로 실측 값이 오는지, `ros2 topic pub` 으로 `RobotCommand` 를 넣어 결과가 오는지.
- 개인 PC 에서는 FastDDS 로도 노드 자체는 돕니다. 월요일 마스터 PC 는 CycloneDDS +
  `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 라 M8-0 에서 맞춥니다 — 노드 코드가
  RMW 를 가정하지 않으면 됩니다.

## 제출

1. **개인 PC** 에서 `main` 기준 새 브랜치(예: `feat/p3n-robot-control-node`). 마스터 PC
   에서는 checkout 하지 않습니다.
2. 로컬 게이트: `ruff format --check .`, `ruff check .`,
   `python scripts/ci/check_architecture_invariants.py`, `pytest`.
3. PR 제목 앞에 `[P3-N]`, 템플릿의 검증·미결정 칸을 채웁니다. 커밋은 본인 계정으로.
4. 원클이 ADR 0003 검증표로 리뷰하고 임재범이 머지합니다.

## 월요일에 이 노드가 쓰이는 자리

M8-0(호스트 RMW 를 CycloneDDS 로) → M8(호스트 가상 bringup) → **이 노드를 호스트에서
기동** → `ROBOT_STACK=host scripts/compose-up.sh` → 브라우저 `home`/`jog` → `RobotSnapshot`
갱신 확인 → M10 estop 선점 실측(P3-S 스크립트) → `v0.5.0`.

막히면 임재범에게. "어디까지 됐고 무엇이 안 되는지" 만 원문으로 주시면 원클이
같이 봅니다.
