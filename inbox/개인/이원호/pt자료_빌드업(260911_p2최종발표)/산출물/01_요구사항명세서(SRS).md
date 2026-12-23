# 요구사항 명세서 (Software Requirements Specification)

> **문서 코드:** `P2B2-SRS-01`
> **프로젝트:** Doosan M0609 · Intel RealSense D435i 기반 인지-판단-제어 협동 조작 시스템
> **팀:** 피지컬 AI 부트캠프 협동2 P2B2
> **작성:** 2026-09-04 · 이원호 세션
> **근거 시점:** `main` `71ec78e`, 태그 `v0.3.0` 까지 반영
> **산출물 목차 대응:** `project_deliverables(메인샘플)` 1항 「요구사항 명세서」

---

## 0. 이 문서의 위상 — 계약을 만들지 않고 옮겨 적는다

이 명세는 **새 요구사항을 만들지 않습니다.** 저장소에서 이미 승인·합의된 계약을
요구사항 문장으로 다시 배열하고, 각 항목에 근거 파일과 검증 수단을 붙인 것입니다.
계약의 SSOT(Single Source of Truth - 단일 진실 공급원)는 아래 순서를 그대로 따르며,
이 문서와 충돌하면 **아래쪽 원본이 이깁니다.**

`AGENTS.md` → `docs/adr/*` → `docs/architecture/*` → `docs/planning/roadmap.md` → 이 문서

이 순서를 앞에 두는 이유는 발표 산출물이 계약을 바꾸는 통로가 되면 안 되기
때문입니다. 발표를 위해 문장을 다듬다가 원본과 어긋나면, 그 어긋남은 문서가 아니라
결함으로 취급합니다.

### 상태 표기 규약

각 요구사항에는 다음 다섯 가지 중 하나의 상태를 붙입니다. 「구현 완료」와
「설계 확정」을 섞지 않는 것이 이 문서의 핵심 규율입니다.

| 표기 | 뜻 |
| :--- | :--- |
| **구현·검증 완료** | 코드가 있고, 테스트 또는 게이트로 잠겨 있으며, 통과 기록이 있다 |
| **구현 완료·실기 미검증** | 코드와 테스트는 있으나 실기(로봇·카메라)에서 돌린 기록이 없다 |
| **설계 확정·미구현** | ADR 또는 합의 문서로 계약이 확정됐고 코드는 아직 없다 |
| **부분** | 조각 중 일부만 있다. 어느 조각인지 본문에 적는다 |
| **미정** | 팀 결정이 아직 없다. `docs/planning/project-brief.md` 결정표 대상 |

---

## 1. 시스템 개요와 범위 경계

### 1.1 무엇을 만드는가

웹 브라우저에서 협동로봇의 **관측된 상태를 보고**, **허용된 명령만**, **정책 게이트와
사람 승인을 거쳐** 실행하는 제어 평면(control plane)과, 그 판단에 쓰이는 RGB-D 비전
인지 파이프라인입니다.

상위 비전은 「단계형 협동 어시스턴트 6단계 사다리」이지만, **요구사항으로 확정된
범위는 사다리 1단계(정지 물체 Pick & Place)를 위한 기반 계층**입니다. 사다리
2단계 이상(음성 어휘 규칙, 실패 복구, 컨베이어 트래킹, 핸드오버)은 골격만 있거나
후순위로 명시되어 있으므로 이 명세의 요구사항 대상이 아닙니다
(`docs/planning/roadmap.md` 「이 계획이 다루지 않는 것」).

### 1.2 명시적으로 범위 밖인 것

범위를 좁게 잡은 것은 누락이 아니라 결정입니다. 아래 항목은 각각 근거를 갖고
제외됐습니다.

| 제외 항목 | 근거 |
| :--- | :--- |
| P1 주사위 검사 과제의 도메인·UI | ADR 0001 — P2는 주사위 과제를 대상으로 하지 않는다 |
| 범용 모션 서비스(`move_joint`·`move_line`) | ADR 0003 결정 4 — 임의 관절·pose 입력은 allowlist를 우회한다 |
| Pick & Place 실행 use case | 작전 계획 §2 — 수요일 정오 판정 전까지 착수 금지. 별도 ADR 선행 |
| 임의 Python/ROS/shell 명령 API | ADR 0001 — 공통 API에 넣지 않는다 |
| LLM 판정 실행 권한 | `AGENTS.md` — LLM 출력이 장비를 직접 조작하지 않는다 |

---

## 2. 이해관계자와 사용자 역할

시스템은 인증 수준이 다른 **두 역할**만 정의합니다. 역할을 더 쪼개지 않은 것은
현재 필요한 구분이 「보기만 하는 사람」과 「명령을 내는 사람」 둘뿐이기 때문입니다.

| 역할 | 인증 | 할 수 있는 것 | 할 수 없는 것 |
| :--- | :--- | :--- | :--- |
| **operator** | `X-Operator-Token` | 명령 발행, 승인 큐 결정, runtime 정지, 스트림 세션 발급 | — |
| **viewer** | `X-View-Token` (operator 토큰도 통과) | runtime·robot 상태 조회, 규칙 조회, telemetry WebSocket 구독 | 쓰기 라우트 일체 |

`GET /api/health` 하나만 무인증입니다. 조회 토큰은 `operator_only` 라우트를 열지
않습니다 — 두 토큰은 상하 관계가 아니라 **범위가 다른 열쇠**입니다.

---

## 3. 운영 환경 요구사항 (ENV)

| ID | 요구사항 | 근거 | 상태 |
| :--- | :--- | :--- | :--- |
| ENV-1 | 런타임은 Ubuntu 24.04 LTS · ROS 2 Jazzy · Python 3.12 · CycloneDDS RMW 위에서 동작한다 | `.env.example`, `docs/architecture/ros2-workspace.md` | 구현·검증 완료 |
| ENV-2 | 운용 도메인과 관측 도메인을 분리한다. 관측 도메인 = `ROS_DOMAIN_ID` + `OBSERVE_DOMAIN_OFFSET`(기본 100) | `.env.example`, `docs/architecture/web-ros.md` | 구현·검증 완료 |
| ENV-3 | `ROS_DOMAIN_ID`가 비면 compose가 기동을 거부한다(`:?` 가드) | `.env.example`, `compose.yaml` | 구현·검증 완료 |
| ENV-4 | 매니퓰레이터는 Doosan M0609(6-DOF, 가반하중 6 kg, 작업반경 900 mm)이다 | 하드웨어 제원 | 확정 |
| ENV-5 | 엔드이펙터는 OnRobot RG2(Modbus/DIO 제어)이다 | `docs/study/corecode.md`, bringup 파라미터 | 확정 |
| ENV-6 | 카메라는 RealSense D435i이며 Eye-in-Hand로 장착한다. 구동 프로파일은 color `1280x720x30`, depth `848x480x30`, `align_depth: true`, pointcloud 비활성 | `config/camera/d435i.yaml` | 설계 확정·실기 프로파일 검증은 Phase 4a |
| ENV-7 | **캘리브레이션 프로파일과 추론 프로파일은 같은 값으로 고정한다.** 이 값이 바뀌면 hand-eye 결과와 depth 좌표가 전부 무효가 된다 | `config/camera/d435i.yaml` 주석 | 확정 |
| ENV-8 | 실기 하드웨어(로봇·RealSense·GPU·bag)는 마스터 PC 한 대에만 있다. 개인 PC·원격 세션은 ROS 기동·bag 재생·이미지 빌드를 할 수 없다 | `AGENTS.md` 「마스터(클코)」 | 확정 (환경 제약) |

ENV-8은 편의 사항이 아니라 **일정과 검증 방식을 결정하는 제약**입니다. Phase 0~3의
요구사항이 전부 fake 어댑터와 bag 재생으로 검증 가능하도록 설계된 이유가 이
한 줄에 있습니다.

---

## 4. 기능 요구사항 (FR)

### 4.1 제어 평면 — 명령 allowlist와 정책 게이트

| ID | 요구사항 | 근거 | 검증 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| FR-C1 | 로봇 명령은 `home`·`jog`·`stop`·`emergency_stop` 네 가지만 허용한다. 그 밖의 값은 스키마 단계에서 거절한다(HTTP 422) | ADR 0001, `domain/robot.py: RobotCommandKind` | `tests/test_api.py`, Phase 1 curl Gate(`roll_dice` 422) | 구현·검증 완료 |
| FR-C2 | `jog`는 축(`x`·`y`·`z`·`rx`·`ry`·`rz`)과 0이 아닌 거리를 반드시 함께 받는다. 거리는 ±10.0 이내, `speed_ratio`는 0.05~0.5(기본 0.2)로 제한한다 | `domain/robot.py: RobotCommand.validate_shape` | `tests/test_models.py` | 구현·검증 완료 |
| FR-C3 | `jog` 외의 kind에 축·거리를 실으면 거절한다 | 같음 | 같음 | 구현·검증 완료 |
| FR-C4 | 정책 게이트는 telemetry가 `stale`이면 `telemetry_stale`(503), 미연결이면 `robot_unavailable`(503)로 차단한다 | `application/robot_control.py: RobotControlPolicy` | `tests/test_robot_control.py` | 구현·검증 완료 |
| FR-C5 | `home`·`jog`는 runtime이 idle이 아니면 `runtime_busy`(409), 로봇이 이동 중이면 `robot_moving`(409)으로 차단한다 | 같음 | 같음 | 구현·검증 완료 |
| FR-C6 | 동시 모션 명령은 **대기시키지 않고 즉시** `motion_in_flight`(409)로 거절한다. 슬롯은 `maxsize=1`이며 `asyncio.Lock`을 쓰지 않는다 | ADR 0002 결정 5, `application/robot_control.py: MotionSlot` | `tests/test_motion_queue.py` | 구현 완료·동시성 실부하 미검증 |
| FR-C7 | `emergency_stop`은 위 게이트 전부를 우회한다. 큐 획득보다 분기가 먼저 온다 | ADR 0002 결정 4·5 | `tests/test_robot_control.py::test_emergency_stop_bypasses_stale_and_busy_gates` | 구현·검증 완료 |
| FR-C8 | 위험 명령 차단은 UI 비활성화가 아니라 **서버 정책**이 담당한다. UI 버튼 활성화는 backend 응답을 근거로만 바꾼다 | ADR 0001, `docs/architecture/web-ros.md` §2-3 | `tests/test_frontend_rewrites.py`, 프론트 테스트 | 구현·검증 완료 |

### 4.2 승인 큐 — 사람 결정의 영속화

| ID | 요구사항 | 근거 | 검증 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| FR-Q1 | 승인 항목의 상태는 `needs_review` → (`accepted` → `executed` \| `rejected`)이며, 완료되지 못한 승인은 `needs_reconfirm`으로 내려간다 | `domain/review.py: ReviewStatus` | `tests/test_review_queue.py` | 구현·검증 완료 |
| FR-Q2 | **서버 재시작 시 디스크의 모든 `accepted`를 `needs_reconfirm`으로 강등한다.** 재시작이 스스로 모션을 재개할 수 없어야 한다 | `docs/architecture/overview.md`, lifespan | Phase 1 curl Gate(재시작 강등 확인) | 구현·검증 완료 |
| FR-Q3 | `emergency_stop`은 승인 큐에 들어가지 않는다. 스키마 단계에서 거절한다 | `domain/review.py: reject_emergency_stop` | `tests/test_review_queue.py::test_emergency_stop_never_enters_the_queue` | 구현·검증 완료 |
| FR-Q4 | 승인된 항목의 실행은 `RobotControlService.execute` **하나만** 경유한다. 별도 실행 경로를 두지 않는다 | `docs/architecture/overview.md` | `tests/test_review_queue.py` | 구현·검증 완료 |
| FR-Q5 | 동시 승인이 들어와도 실행은 정확히 한 번이다 | ADR 0002 | `tests/test_review_queue.py::test_concurrent_approvals_execute_exactly_once` | 구현·검증 완료 |
| FR-Q6 | 저장소를 열지 못하면 **기동 자체가 실패한다**(fail-closed). 메모리로 대체하지 않는다 | `docs/architecture/overview.md` | `tests/test_api.py` | 구현·검증 완료 |
| FR-Q7 | 큐의 자동 생산자(파이프라인이 스스로 enqueue하는 조건)는 정하지 않는다 | `api/app.py` 주석, `project-brief.md` | — | **미정** |

### 4.3 관측 — 명령과 실측의 분리

| ID | 요구사항 | 근거 | 검증 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| FR-O1 | telemetry는 **어댑터가 실제 관측한 값만** 싣는다. 마지막으로 보낸 명령에서 상태를 추측하지 않는다 | ADR 0001, `AGENTS.md` | `tests/test_stream_and_telemetry.py` | 구현·검증 완료 |
| FR-O2 | runtime 상태·robot link·robot motion·managed worker 상태를 하나의 문자열로 합치지 않는다 | ADR 0001 | `tests/test_runtime_lifecycle.py` | 구현·검증 완료 |
| FR-O3 | 결측은 값 0이 아니라 플래그로 표현한다. `has_tcp`/`has_joints`/`observed_at`이 비면 domain 값은 `None`이다 | ADR 0003 결정 3 | `tests/test_ros_robot_adapter.py` | 구현 완료·실기 미검증 |
| FR-O4 | `revision`이 역행한 snapshot은 낡은 재발행으로 보고 버린다 | ADR 0003 결정 3, `adapters/ros/robot.py: accepts_revision` | `tests/test_ros_robot_adapter.py` | 구현 완료·실기 미검증 |
| FR-O5 | WebSocket telemetry는 미관측을 `detections: null`로, 「모델이 0건」을 빈 배열로 구분한다. `has_position=false`면 `position`을 싣지 않는다 | roadmap Phase 2 | `tests/test_stream_and_telemetry.py` | 구현·검증 완료 |
| FR-O6 | DDS 전달 성공을 실행 성공으로 표시하지 않는다. 결과는 같은 `command_id`의 `RobotCommandResult`로만 확인한다 | ADR 0003 결정 2 | `tests/test_ros_robot_adapter.py` | 구현 완료·실기 미검증 |

### 4.4 영상 스트림

| ID | 요구사항 | 근거 | 검증 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| FR-S1 | 스트림 평면은 관측 도메인에서만 동작하고, `stream_gateway`는 ROS에 **쓰기를 하지 않는다**(AST 린트로 강제) | `docs/architecture/web-ros.md` §6, `tests/test_architecture.py` | 아키텍처 린트 | 구현·검증 완료 |
| FR-S2 | 릴레이 대상 토픽은 allowlist로 고정하고, 밀리면 오래된 프레임을 버린다(drop-oldest) | `services/stream_relay`, `config/stream_topics.yaml` | `tests/test_stream_relay.py`, `tests/test_stream_topics.py` | 구현·검증 완료 |
| FR-S3 | 스트림 접근은 서명 쿠키로 통제한다. 쿠키는 `httponly`·`samesite=strict`이며 TLS 종단 뒤에서는 `secure=1`이다 | `api/stream_session.py`, `.env.example` | `tests/test_stream_cookie.py` | 구현·검증 완료 |
| FR-S4 | bag 재생 입력만으로 브라우저에 MJPEG 프레임이 표시되어야 한다 | roadmap Phase 2 Gate | 2026-09-03 19:01 마스터 PC 육안 확인 | 구현·검증 완료 |

### 4.5 인지 (Vision)

| ID | 요구사항 | 근거 | 검증 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| FR-V1 | 검출 모델은 `detection_node` **한 곳에만** 배치한다. 다른 노드에 모델을 두지 않는다 | `docs/rfc/0001-yolo26-vision-engine.md` | 아키텍처 린트 | 구현·검증 완료 |
| FR-V2 | 검출 결과는 자유 텍스트가 아니라 `DetectionArray`(정규화 bbox·confidence·`detection_id`)로만 발행한다 | `docs/architecture/overview.md`, `Detection.msg` | `tests/test_ros_interfaces.py` | 구현·검증 완료 |
| FR-V3 | 같은 클래스가 둘 이상일 때를 위해 `detection_id`로 대상을 지정한다. `label`만으로 지정하지 않는다 | roadmap Phase 0 주의 | `tests/test_vision_mapper.py` | 구현·검증 완료 |
| FR-V4 | 모든 발행에 `source_model`과 `model_version`(`<sha256 앞 12자>+<export 형식>`)을 싣는다. **둘 중 하나라도 비면 발행하지 않는다** | `models/MANIFEST.md`, `publish_gate.py` | `tests/test_vision_publish_gate.py` | 구현·검증 완료 |
| FR-V5 | 적재된 가중치의 sha256이 선언된 `model_version`과 다르면 노드는 구독하지 않고 거부 로그만 남긴다 | `publish_gate.py: weights_block_reason` | 같음 | 구현·검증 완료 |
| FR-V6 | 추론 입력 크기는 학습과 같은 `imgsz=960`을 쓴다. 640으로 추론하지 않는다 | `letterbox.py: DEFAULT_IMGSZ` | `tests/test_vision_letterbox.py` | 구현·검증 완료 |
| FR-V7 | 클래스 이름과 **순서**는 학습 `data.yaml`의 `names` 계약이다(0 `bolt` ~ 6 `wrench`, 7종). 순서가 틀리면 오류 없이 이름이 바뀐다 | `models/MANIFEST.md` | `tests/test_golden_fixtures.py` | 구현·검증 완료 |
| FR-V8 | 3D 좌표는 2D bbox ROI 기반 깊이 역투영으로 얻는다. 카메라 좌표계 산출과 로봇 베이스 좌표계 변환은 **게이트를 분리한다** | roadmap Phase 2, `GetDetectionPose.srv` | `tests/test_vision_detection_pose.py` | 카메라 좌표계 구현 완료 · 베이스 변환 실기 검증 Phase 4a |
| FR-V9 | 시연 대상 클래스 목록은 화요일 라이브 파리티에서 실제로 잡히는 클래스로 확정한다. 그 전에는 확정 표기하지 않는다 | 작전 계획 §2 | — | **미정 (2026-09-08 화 판정)** |

---

## 5. 안전 요구사항 (SR)

안전 요구사항은 다른 요구사항과 절충하지 않습니다. 성능·편의·발표 편의를 이유로
완화한 항목은 하나도 없습니다.

| ID | 요구사항 | 근거 | 검증 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| SR-1 | runtime 정지는 `emergency stop → managed worker 확인 → worker 종료 → idle` 순서를 지킨다. **앞 단계가 하나라도 실패하면 idle로 전환하지 않는다** | `AGENTS.md`, P1 `InspectionLifecycle` 계승 | `tests/test_runtime_lifecycle.py` | 구현·검증 완료 |
| SR-2 | `emergency_stop`은 일반 명령의 스레드풀·큐·세마포어를 공유하지 않는 **전용 선점 경로**를 쓴다 | ADR 0002 결정 4 | `tests/test_ros_robot_adapter.py` | 구현 완료·선점 실부하 미검증 (Phase 3 게이트) |
| SR-3 | 어댑터의 `emergency_stop` 한 번의 호출은 **직렬 대기 합계 2초 이내**여야 한다. lifecycle 종단 예산 30초와 섞지 않는다 | ADR 0002 결정 3 | Phase 3 게이트 | 설계 확정·실측 미완 |
| SR-4 | 요청 처리 경로 어디에도 블로킹 대기(`wait_for_service()`, `Event.wait()`, `Future.result()`)를 두지 않는다. estop 경로도 예외가 아니다 | ADR 0002 결정 2 | 아키텍처 린트, 코드 리뷰 | 구현·검증 완료 |
| SR-5 | 서비스 가용성은 기동 시 1회만 확인한다. estop 시점에 서비스가 없으면 **대기하지 않고 즉시 실패를 반환한다** — 응답 없는 estop보다 실패한 estop이 정확한 정보다 | ADR 0002 결정 2 | 같음 | 구현·검증 완료 |
| SR-6 | `emergency_stop`은 `/rokey/robot/command` 토픽으로 내보내지 않는다. 노드가 이 토픽에서 그 kind를 받으면 실행하지 않고 `success=false`만 낸다 | ADR 0003 결정 1 | `adapters/ros/robot.py: command_topic_refusal` | 구현 완료·노드 측 미구현 |
| SR-7 | 명령 토픽 QoS는 `RELIABLE`·`KEEP_LAST(1)`·`VOLATILE`이다. `VOLATILE`은 재기동 뒤 과거 명령의 재실행을 막기 위한 것이다 | ADR 0003 결정 1 | `tests/test_ros_interfaces.py` | 구현 완료·실기 미검증 |
| SR-8 | **fail-closed와 안전 정지는 같은 조치가 아니다.** 불확실하면 실행하지 않는 것이 fail-closed이고, 장비가 움직이는 중일 때만 정지 순서를 적용한다. 인식 공백이나 조회 provider 실패에 emergency stop을 자동으로 올리지 않는다 | `AGENTS.md` 「실패 처리」 | 코드 리뷰 · 정책 테스트 | 확정 |
| SR-9 | Pause/Stop 시 그리퍼 상태 유지(Hold)는 `GripperCommand` **계약 규격**이며 하드웨어 E-STOP의 구현이 아니다 | `GripperCommand.srv`, 파지 계약 설계 | — | 설계 확정·미구현 |
| SR-10 | 실 로봇 모드(`--profile real`)와 composition root(`main_ros`)는 배타 검사(XOR)를 통과해야만 기동한다 | `scripts/compose-up.sh` | `tests/test_compose_up_guard.py` | 구현·검증 완료 |

**SR-3·SR-6·SR-9는 발표 시 「설계 확정」으로만 말합니다.** 실측 근거가 없는 상태에서
숫자를 완료형으로 말하면 그 자리에서 방어할 수 없습니다.

---

## 6. 비기능 요구사항 (NFR)

### 6.1 성능 예산

예산은 **목표치이며 실측치가 아닙니다.** 이번 주 정책은 "측정·기록만 하고, 초과는
게이트 실패가 아니라 ADR 안건"입니다(작전 계획 §2).

| ID | 예산 | 정의 | 근거 | 상태 |
| :--- | :--- | :--- | :--- | :--- |
| NFR-P1 | 검출 신선도 150~200 ms | `now − DetectionArray.header.stamp`, **ROS 시간 기준** | RFC 0001 §2-4 | 예산 확정·실측 미완 |
| NFR-P2 | vision 컨테이너 VRAM peak 8 GB | 디바이스 용량 기준이지 프로세스 할당 상한이 아님 | `phase2-gate.md` §③ | 예산 확정·실측 미완 |
| NFR-P3 | glass-to-glass 200 ms (localhost) | 카메라 노출부터 브라우저 표시까지 | `web-ros.md` §9-2 | 예산 확정·실측 Phase 4a |
| NFR-P4 | 처리 지연 p95 | 콜백이 추론에 들어간 순간부터 `publish` 직전까지, **노드 시계**로 측정. 신선도와 다른 값이다 | `phase2-gate.md` §③, `latency.py` | 계측 구현 완료·수집 미완 |
| NFR-P5 | 발행한 명령의 결과 대기 상한 20초(잠정) | 허용된 가장 느린 모션(`home` 전체 이동)보다 길어야 한다 | `.env.example`, 작전 계획 §2 | 잠정 확정 · 가상 `home` 왕복 실측 후 조정 |

NFR-P1과 NFR-P4를 굳이 나눠 적은 이유는, 둘을 같은 자로 재면 bag 재생에서 신선도가
벽시계 차이로 계산되어 **추론 시간이 아닌 값**이 나오기 때문입니다.

### 6.2 보안·데이터

| ID | 요구사항 | 근거 | 상태 |
| :--- | :--- | :--- | :--- |
| NFR-S1 | API 키·토큰·인증서 개인키를 Git에 넣지 않는다. `.env.example`은 키 이름과 placeholder만 담는다 | `docs/policy/security-data.md` | 구현·검증 완료 |
| NFR-S2 | 개인 식별 정보가 포함된 원본 미디어, 내부 IP, 운영 장비 좌표, 개인 홈 경로를 커밋하지 않는다 | 같음 | 구현·검증 완료 |
| NFR-S3 | 모델 가중치·대용량 데이터셋·운영 DB를 커밋하지 않는다. **sha256만 기록한다** | 같음, `models/MANIFEST.md` | 구현·검증 완료 |
| NFR-S4 | 현장 전용 캘리브레이션·장비 주소·네트워크 오버레이는 `config/local/`·`*.local.yaml`로 격리한다 | 같음 | 구현·검증 완료 |
| NFR-S5 | 프롬프트와 Vision 텍스트를 **신뢰하지 않는 입력**으로 취급한다 | 같음 | 확정 |
| NFR-S6 | 오류 로그에는 단계·오류 코드·추적 ID를 우선 기록하고 원본 데이터를 남기지 않는다 | 같음 | 구현·검증 완료 |

### 6.3 아키텍처 제약

이 절의 항목은 「좋은 설계 권고」가 아니라 **CI가 실패시키는 검사**입니다.

| ID | 요구사항 | 검증 | 상태 |
| :--- | :--- | :--- | :--- |
| NFR-A1 | `domain`은 Pydantic 외 provider SDK·웹·DB에 의존하지 않는다 | `tests/test_architecture.py` | 구현·검증 완료 |
| NFR-A2 | `ports`는 Protocol 계약만 정의하고 구현을 두지 않는다 | 같음 | 구현·검증 완료 |
| NFR-A3 | `application`은 ports를 조합하되 adapters를 직접 생성하지 않는다 | 같음 | 구현·검증 완료 |
| NFR-A4 | FastAPI는 `api` 계층에만 둔다. application lifecycle이 HTTP 응답을 만들지 않는다 | 같음 | 구현·검증 완료 |
| NFR-A5 | 외부 SDK의 유일한 진입점은 `adapters`이며, ROS2 노드(`ros2/`)도 adapters 계층이다 | 같음 | 구현·검증 완료 |
| NFR-A6 | 프로세스당 rclpy context는 1개, `uvicorn --workers 1` 고정. 워커 수가 1을 넘으면 CI가 실패한다 | `scripts/ci/check_architecture_invariants.py: WORKERS_RE` | 구현·검증 완료 |
| NFR-A7 | 로봇 포트(`RobotControl`·`RobotSafety`)는 async Protocol이다. `ProcessSupervisor`는 의도적으로 sync로 남긴다 | ADR 0002 결정 2 | 구현·검증 완료 |
| NFR-A8 | fake 어댑터와 실제 어댑터는 **같은 계약**을 만족해야 하며 같은 fixture로 계약 테스트를 돌린다 | ADR 0001 | 구현·검증 완료 |

### 6.4 추적성·재현성

| ID | 요구사항 | 근거 | 상태 |
| :--- | :--- | :--- | :--- |
| NFR-T1 | 성공 결과마다 데이터·전처리·모델·프롬프트·스키마 버전을 함께 보존한다 | `docs/architecture/overview.md` | 구현·검증 완료 |
| NFR-T2 | 릴리즈 태그는 단계 Gate를 통과한 `main`에만 붙이고, 태그 후에는 고치지 않는다 | roadmap 「릴리즈」 | 구현·검증 완료 (`v0.0.1`~`v0.3.0`) |
| NFR-T3 | 모델을 바꾸면 같은 golden set으로 이전 버전과 비교하고, 임계값 변경은 별도 PR과 근거를 요구한다 | `docs/policy/evaluation.md` | 확정 |
| NFR-T4 | 실측값과 문서 기록이 어긋나면 **실측이 이긴다.** 추측으로 적힌 문서는 결함이다 | `AGENTS.md` | 확정 |

---

## 7. 인터페이스 요구사항 (IF)

### 7.1 HTTP / WebSocket

| 경로 | 메서드 | 인증 | 실패 코드 |
| :--- | :--- | :--- | :--- |
| `/api/health` | GET | 없음 | — |
| `/api/runtime` | GET | view | 401 |
| `/api/robot` | GET | view | 401 |
| `/api/robot/commands` | POST | operator | 422(스키마) · 409(`runtime_busy`·`robot_moving`·`motion_in_flight`) · 503(`robot_unavailable`·`telemetry_stale`·`command_failed`) |
| `/api/runtime/stop` | POST | operator | 409(`unmanaged_worker`) · 503(`emergency_stop_failed`·`worker_stop_failed`·`stop_timeout`) |
| `/api/review-queue` | GET · POST | operator | 401 |
| `/api/review-queue/{item_id}/decision` | POST | operator | 404 · 409 · 제어 오류 코드 |
| `/api/rules` | GET | view | 401 |
| `/api/stream-session` | POST | operator | 401 |
| `/api/ws/telemetry` | WS | view | policy violation close |

### 7.2 ROS 2 인터페이스

| 대상 | 이름 | QoS | 상태 |
| :--- | :--- | :--- | :--- |
| 명령 | `/rokey/robot/command` (`RobotCommand`) | `RELIABLE`·`KEEP_LAST(1)`·`VOLATILE` | 발행측 구현 완료 · **구독 노드 미구현** |
| 결과 | `/rokey/robot/command_result` (`RobotCommandResult`) | `RELIABLE`·`KEEP_LAST(10)`·`VOLATILE` | 구독측 구현 완료 · **발행 노드 미구현** |
| 관측 | `/rokey/robot/snapshot` (`RobotSnapshot`) | `BEST_EFFORT`·`KEEP_LAST(1)`·`VOLATILE` | 구독측 구현 완료 · **발행 노드 미구현** |
| 비상 정지 | `/robot_control_node/emergency_stop` (`Trigger`) | 서비스 | 양측 구현 완료 · 실기 미검증 |
| 검출 | `DetectionArray` | RFC 0001 | 구현·검증 완료 |
| 좌표 | `GetDetectionPose.srv` | 서비스 | 카메라 좌표계 구현 완료 |
| 파지 | `GetGraspCandidates.srv`·`GripperCommand.srv` | 서비스 | 인터페이스 확정·구현 미착수 |

**발행/구독 어느 한쪽만 있는 항목은 발표에서 "연결됐다"고 말하지 않습니다.**
현재 `robot_control_node`는 비상 정지 서비스만 가진 59줄 골격이며, 명령 구독과
결과·snapshot 발행은 Phase 3의 남은 작업입니다.

### 7.3 저장소 (SQLite)

표준 라이브러리 `sqlite3` + WAL 모드를 쓰고 ORM을 도입하지 않습니다. 테이블은
`review_queue`(`item_id`, `status`)와 `rules` 둘입니다. `compose down -v`는 승인
이력을 지웁니다.

---

## 8. 검증 요구사항 (V) — 요구사항은 게이트로만 닫힌다

| 단계 | Gate | 대응 요구사항 | 현재 |
| :--- | :--- | :--- | :--- |
| Phase 0 | 인터페이스 colcon 빌드 + 아키텍처 린트 + compose 양 프로파일 렌더 | NFR-A1~A8, ENV-3 | **통과** (`v0.1.0`) |
| Phase 1 | allowlist 422 차단, 승인→실행, 재시작 `needs_reconfirm` 강등 | FR-C1~C8, FR-Q1~Q6 | **통과** (`v0.2.0`) |
| Phase 1.5 | rosbag·골든 JSON·hand-eye YAML 커밋 | FR-V4~V7, ENV-7 | **통과** (`v0.3.0`) |
| Phase 2 | 골든 회귀(클래스 집합 일치·bbox IoU ≥ 0.95·confidence 차 ≤ 0.02) + 브라우저 MJPEG | FR-S1~S4, FR-V1~V8 | MJPEG **통과**, 회귀 **미실행** |
| Phase 3 | 가상 로봇 명령 실행·비상 정지 100% + estop 선점 | SR-2·SR-3, FR-C6, FR-O3~O6 | 미실행 |
| Phase 4a | live 파리티 + glass-to-glass ≤ 200 ms | NFR-P3, ENV-6, FR-V8 | 미실행 |
| Phase 4b | 실기 E2E 완주 + estop ≤ 1 s + 레거시 아카이브 | SR-1~SR-9 전항 | 미실행 |

평가 지표는 데모 몇 건의 성공이 아니라 **재현 가능한 평가 집합**으로 잽니다
(`docs/policy/evaluation.md`). 최소 지표는 Vision의 클래스별 precision/recall/F1 또는
IoU, end-to-end의 자동 수용 정확도·`needs_review` 비율·치명 오류의 fail-closed 비율,
운영의 p50/p95 지연입니다.

---

## 9. 요구사항 상태 종합

| 구분 | 항목 수 | 비고 |
| :--- | ---: | :--- |
| 구현·검증 완료 | 49 | 테스트 또는 게이트 통과 기록 있음 |
| 확정 (규범·환경 제약) | 8 | 코드로 구현할 대상이 아니라 지켜야 할 조건 |
| 구현 완료·실기(실부하) 미검증 | 9 | 코드·테스트는 있으나 로봇/카메라/동시부하 기록 없음 |
| 예산 확정·실측 미완 | 4 | 숫자는 목표치. 실측 기록 없음 (NFR-P1~P5) |
| 설계 확정·미구현 | 3 | ADR·설정 계약은 있고 코드 또는 실측이 없음 |
| 미정 | 2 | FR-Q7(큐 자동 생산자), FR-V9(시연 대상 클래스) |
| **합계** | **75** | |

계수는 이 문서에 ID를 부여한 75개 항목만 셉니다. 저장소 전체의 불변식 수가
아니며, §10의 결정표 항목은 ID를 붙이지 않았으므로 여기 포함되지 않습니다.

---

## 10. 이 명세가 정하지 않는 것 · 확인 필요 항목

아래는 **결함이 아니라 열려 있는 결정**입니다. 발표에서 질문이 나오면 "정하지
않았다"가 정확한 답이고, 억지로 답을 만들면 계약과 어긋납니다.

| 항목 | 현재 | 어디서 닫히는가 |
| :--- | :--- | :--- |
| 사용자가 해결하려는 한 문장 문제 | 미정 | `project-brief.md` 결정표 |
| 시스템 출력(판정·설명·행동)의 정확한 계약 | 미정 | 같음 |
| LLM 용도·provider·모델·응답 시간/비용 상한 | 미정 | 같음 |
| 자동 실행 가능한 행동과 사람 승인이 필요한 행동의 경계 | 미정 | 같음 |
| 데이터 수집 근거·보존 기간·비식별화·삭제 절차 | 미정 | 같음 |
| golden set 핵심 지표와 허용 임계값 | 미정 (회귀 허용오차만 확정) | 같음 |
| 이력·미디어·추적 데이터 보존 위치와 기간 | 미정 | 같음 |
| 제품 배포 대상 환경 | 미정 (교육장 마스터 PC 관측만 존재) | 같음 |
| provider 재시도 횟수·timeout | 미정. application은 성공을 합성하지 않는다 | adapter/ADR |
| bag 재생 reliability(`best_effort` 유지 여부) | **이번 주 결정하지 않음.** 값도 바꾸지 않음 | 다음 주 ADR |
| 게이트 ③ 초과 시 처리 | 이번 주는 측정·기록만. 초과는 ADR 안건 | 다음 주 ADR |
| 음성 wake word | `""` (빈 값, 노드 비활성) | 사다리 2단계 착수 시 |
| 그리퍼 Modbus 포트 | `""` (미배선) | Phase 4b |

---

## 부록 A. 근거 문서

| 계층 | 문서 |
| :--- | :--- |
| 공통 규범 | `AGENTS.md` |
| 결정 | `docs/adr/0001` (웹 로봇 관제 기반) · `0002` (제어 평면 실행 모델) · `0003` (명령·결과·관측 계약) |
| 아키텍처 | `docs/architecture/overview.md` · `web-ros.md` · `ros2-workspace.md` · `web-robot-control.md` |
| 계획 | `docs/planning/roadmap.md` · `project-brief.md` · `operation-plan-2026-09-04.md` |
| 정책 | `docs/policy/security-data.md` · `evaluation.md` |
| 게이트 | `docs/operations/phase1-5-runbook.md` · `phase2-gate.md` · `phase3-gate.md` |
| 모델·데이터 | `models/MANIFEST.md` · `tests/fixtures/README.md` · `docs/rfc/0001-yolo26-vision-engine.md` |

## 부록 B. 작성 메타데이터

- 근거 시점: `main` `71ec78e`, 태그 `v0.0.1`·`v0.1.0`·`v0.2.0`·`v0.3.0` 확인.
- `docs/operations/phase3-gate.md`의 요약표는 `main` `e348f78` 기준이라 **현재
  코드보다 이전 상태**입니다. 이 문서의 §7.2는 `e348f78` 이후 머지된 PR
  (#149·#151·#152·#153·#156)을 코드로 다시 확인해 적었습니다. 두 문서가 어긋나
  보이면 이 각주 때문입니다.
- 실기(로봇·카메라) 확인이 필요한 항목은 전부 「미검증」으로 두었습니다. 이 세션은
  마스터 PC가 아니므로 실행으로 확인한 항목이 하나도 없습니다.
- 이 문서는 발표 슬라이드가 아니라 **산출물 1항 본문**입니다. 슬라이드로 옮길 때는
  §5(안전)·§8(검증)·§10(열린 결정) 세 곳만 인용해도 방어 가능한 분량이 됩니다.
