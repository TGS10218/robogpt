# ADR 0002 — 제어 평면 실행 모델 (rclpy × FastAPI)

- 상태: 승인
- 날짜: 2026-09-01
- 기준: [`docs/adr/0001-web-robot-control-foundation.md`](0001-web-robot-control-foundation.md),
  [`docs/architecture/web-ros.md`](../architecture/web-ros.md) §6.5 (승격 전 초안)
- 관련: #10 (하이브리드 2평면 설계), #11 (FastAPI ROS2 제어 게이트웨이)

## 맥락

ADR 0001은 **무엇을** 허용할지(명령 allowlist와 정책 게이트)를 정했지만 **어떻게 실행할지**는
정하지 않았습니다. 그 결과 제어 평면 실행 모델이 확정 문서 어디에도 없고,
당시 `inbox/주제/웹-ROS-통합-아키텍처/통합-아키텍처-설계.md` §6.5의 초안만
존재했습니다 (그 문서는 이후 [`docs/architecture/web-ros.md`](../architecture/web-ros.md)로
옮겨졌고, §6.5 본문은 이 ADR로 대체됐습니다).
`docs/process/inbox.md`가 정의하듯 `inbox/`는 "아직 확정되지 않은 초안"의 공간이므로,
그 초안은 리뷰에서 계약으로 인용될 수 없습니다.

실제로 #11 리뷰에서 이 공백이 드러났습니다. 동시성 결함 지적과 반박이
"확정되지 않은 문서를 기준으로 삼았다"는 이유로 서로 근거를 갖지 못했습니다.
이 ADR은 §6.5를 확정 계약으로 승격해 그 공백을 닫습니다.

물리적 제약은 둘입니다.

- **rclpy 노드는 스레드 안전하지 않습니다.** 노드·publisher·client 핸들을 여러
  스레드에서 동시에 만지면 파괴된 핸들 접근이나 프로세스 크래시로 이어집니다.
- **DSR 모션 호출은 블로킹입니다.** 모션 한 건이 초 단위로 스레드를 점유합니다.

비상 정지가 이 둘 뒤에서 대기하면 안전 기능이 아닙니다.

## 결정

### 1. 프로세스당 rclpy context 1개

전용 `MultiThreadedExecutor`를 **하나의 소유된 백그라운드 스레드**에서 spin합니다.
`uvicorn --workers 1`을 고정하고, 워커 수가 1을 넘으면 CI가 실패합니다
(`scripts/ci/check_architecture_invariants.py`의 `WORKERS_RE` 검사).

### 2. 로봇 포트는 async Protocol

`ports/robot.py`의 `RobotControl`·`RobotSafety`를 async Protocol로 정의합니다.
HTTP 핸들러도 `application` 계층도 `asyncio.to_thread`로 ROS 노드를 직접 만지지
않습니다. 브리지는 어댑터 안에서만 일어납니다.

`ProcessSupervisor`는 **sync로 남깁니다.** 기아의 원인은 estop이 모션과 기본
`to_thread` 풀을 공유하는 것인데, supervisor는 rclpy가 아니고 `RuntimeLifecycle.stop`
에서 estop이 **반환된 뒤에** 직렬로 호출됩니다. 결정 4의 전용 estop 경로가 있으면
supervisor의 `to_thread` 점유는 estop 선점을 위협하지 않습니다. 포트·fake·테스트를
모두 바꾸는 비용에 상응하는 안전 이득이 없습니다.

```
어댑터: call_async() → rclpy Future
       → loop.call_soon_threadsafe 로 asyncio.Future 에 연결
       → await asyncio.wait_for(fut, timeout=...)
```

rclpy Future의 done 콜백은 executor 스레드에서 실행되므로 `call_soon_threadsafe`
브리징이 필수입니다. 이 브리징을 빼면 이벤트 루프가 다른 스레드에서 조작됩니다.

`ports/vision.py`·`ports/llm.py`·`ports/speech.py`는 이미 async이므로 이 결정은
새 패턴 도입이 아니라 로봇 포트를 기존 관례에 맞추는 것입니다.

**블로킹 API 금지**: `wait_for_service()`, `threading.Event.wait()`,
`Future.result()`의 블로킹 대기는 **요청 처리 경로 어디에도** 두지 않습니다.
estop 경로도 예외가 아닙니다 — 결정 4의 전용 경로는 별도 스레드가 아니라
전용 async 레인이므로(대안 표에서 전용 `ThreadPoolExecutor`를 기각), 거기서
블로킹 호출을 하면 이벤트 루프가 멈춰 두 번째 stop을 포함한 모든 HTTP가 함께
멈춥니다.

서비스 가용성은 **기동 시 1회** 확인합니다. estop 요청 시점에 서비스가 없으면
대기하지 않고 즉시 실패를 반환합니다 — 응답 없는 estop보다 실패한 estop이
조작자에게 정확한 정보입니다.

### 3. 타임아웃은 모션과 estop을 분리

예산은 **두 층**입니다. 섞으면 한쪽이 반드시 깨집니다.

| 층 | 대상 | 상한 |
| --- | --- | --- |
| 어댑터 | `RobotSafety.emergency_stop` 한 번의 호출 | **≤ 2s** — 이 경로 안 직렬 대기의 **합계** |
| 어댑터 | `RobotControl.execute` (`RobotCommandKind`의 `home`/`jog`/`stop`) | 별도 상한. estop 예산과 공유 금지 |
| 종단 | `POST /api/runtime/stop`(`RuntimeLifecycle.stop`)과 SIGTERM 핸들러 전체 | **30s** (`stop_grace_period`, 결정 8) |

`RuntimeLifecycle.stop`은 `emergency_stop` → `is_managed_running` →
`supervisor.stop` 순서입니다. 여기에 2s를 통째로 적용하면 docker worker stop이
예산을 깨고, 반대로 `emergency_stop`에 30s를 적용하면 선점 계약이 사라집니다.
**2s는 어댑터의 estop 호출에만, 30s는 lifecycle 전체에만** 적용합니다.

estop 경로에 두 개의 독립 대기(예: 서비스 대기 + 응답 대기)를 직렬로 두면
각각이 상한 이하라도 합계가 2s를 넘습니다. **합계로 계산합니다.**
(결정 2에 따라 애초에 요청 경로에는 대기를 두지 않습니다.)

### 4. emergency_stop은 전용 선점 경로

estop은 일반 명령의 스레드풀·큐·세마포어를 **공유하지 않습니다**.
maxsize=1 전용 경로를 쓰고 모션 큐를 건너뜁니다.

estop 진입점은 둘이며 **양쪽 모두** 이 계약을 만족해야 합니다.

- `POST /api/runtime/stop` → `RuntimeLifecycle.stop`
- `POST /api/robot/commands` `{kind: emergency_stop}` → `RobotControlService.execute`

### 5. 모션 큐 maxsize=1, 초과는 409

**`emergency_stop`은 이 가드를 건너뜁니다** (결정 4). `RobotControlService.execute`
는 estop 진입점이기도 하므로, 큐 획득보다 `RobotCommandKind.EMERGENCY_STOP` 분기가
**먼저** 와야 합니다. estop이 모션 큐를 기다리면 결정 4가 무효가 됩니다.

동시 모션 명령은 직렬화합니다. 이미 처리 중이면 **대기하지 않고 즉시**
`409 ROBOT_MOVING`을 반환합니다. `asyncio.Lock`은 이 계약을 만족하지 않습니다 —
Lock은 두 번째 요청을 대기시키고, 계약은 거절입니다.

가드는 `RobotControlService.execute`에 둡니다. 어댑터에 두면 fake 구성과 실제
구성의 계약이 갈라집니다(ADR 0001: "실제 adapter는 같은 계약을 만족해야 한다").

`ControlErrorCode.ROBOT_MOVING`과 `CONTROL_HTTP` 매핑은 이미 존재하므로
추가할 것은 직렬화 가드뿐입니다.

### 6. `snapshot()`은 관측 캐시만 읽는다

어댑터가 DDS 콜백으로 갱신하는 최신 관측 캐시만 반환합니다.
요청 스레드에서 `wait_for_message`를 호출하지 않습니다.
신선도는 기존 `RobotLinkStatus.STALE` 게이트로 판정합니다.

**전송한 명령으로 스냅샷을 갱신하지 않습니다** (ADR 0001의 관측·명령 분리).

### 7. 종료는 신규 디스패치 거부 후 in-flight 완료 대기

`stopped` 플래그와 in-flight 카운터로 충분합니다. RWLock은 과합니다.

1. `stop()`이 `stopped`를 세워 신규 디스패치를 즉시 거부
2. in-flight 호출이 끝나기를 기다림
3. 그 다음에만 executor shutdown → node destroy → context shutdown

핸들을 lock 안에서 복사하고 `publish()`/`call_async()`를 lock 밖에서 호출하면
그 사이에 노드가 파괴될 수 있습니다.

**fake 어댑터도 destroy 후 호출을 거부해야 합니다.** 거부하지 않는 fake는
이 결함을 테스트에서 숨깁니다.

### 8. SIGTERM은 estop만 시도

모션 완료를 기다리지 않습니다. `stop_grace_period: 30s`는 estop과 worker stop을
합한 **종단 예산**입니다 — 결정 3의 어댑터 estop 2s와 다른 층이며, 서로 대체하지
않습니다. P1에서 계승한 순서(estop → worker 확인·정지 → idle)는 바꾸지
않으며, 실패 시 idle로 전환하지 않습니다.

### 9. 명령 토픽은 전용 msg 타입

`std_msgs/String` + JSON 발행은 채택하지 않습니다. DDS 타입 레벨 검증,
필드 변경 추적, 스키마 호환성을 모두 무력화합니다.

`ros2/rokey_p2_interfaces/msg/RobotCommand.msg`를 Phase 0에서 정의하고
제어 평면 발행 경로는 그 타입만 사용합니다. 현재 `rokey_p2_interfaces`에는
`Detection`, `DetectionArray`, `VoiceIntent`만 있습니다.

## 이 ADR이 다루지 않음

승격에서 **의도적으로 뺀** 항목입니다. 여기 없다고 계약이 아닌 것이 아니라,
아직 확정되지 않았다는 뜻입니다. 리뷰에서 이 항목을 인용해야 한다면 inbox 초안이
아니라 별도 안건으로 올립니다.

| 항목 | 출처 | 사유 |
| --- | --- | --- |
| InspectionPipeline 트리거 레이트(≤1–2Hz), `Evidence` 프레임 stamp 신선도(150–200ms) fail-closed, 비전·LLM in-flight 1 초과 프레임 드랍 | §6.5-7 | 지각·판정 파이프라인 실행 모델입니다. 이 ADR의 범위는 제어 평면이고, 두 평면은 정책 게이트가 다릅니다. 별도 ADR 안건 |
| stream-gateway 관측 평면 격리(도메인 +100, AST 린트의 한계) | §2-1, §6 | 관측 평면. `scripts/ci/check_architecture_invariants.py`가 이미 기계화하고 있어 문서 승격의 시급성이 낮음 |
| 모션 타임아웃 구체값 | — | DSR 실측 후. 결정 3은 "estop 예산과 분리한다"만 확정 |

## 대안과 기각 사유

| 대안 | 기각 사유 |
| --- | --- |
| estop 전용 `ThreadPoolExecutor(max_workers=1)` | 결정 2의 "핸들러가 `to_thread`로 노드를 만지지 않는다"와 어긋납니다. 풀을 나눠도 블로킹 호출은 그대로 남아 estop 예산(결정 3)을 초과합니다. |
| `asyncio.Lock`으로 모션 직렬화 | 두 번째 요청을 거절하지 않고 대기시킵니다. 조작자는 응답 없는 버튼을 보게 되고 계약(409)이 깨집니다. |
| 어댑터에만 동시성 가드 배치 | fake 구성이 같은 409를 주지 않아 계약이 갈라집니다. |
| Read-Write Lock으로 종료 경합 해결 | `stopped` 플래그 + 카운터로 같은 보장을 얻습니다. 더 작은 기존 해법이 있습니다. |
| `std_msgs/String` JSON을 만료 조건부 임시 계약으로 등재 | 만료 시점에 발행·구독 양쪽을 다시 씁니다. `RobotCommand.msg`를 먼저 정의하는 쪽이 재작업이 적습니다. |
| `ProcessSupervisor`도 async Protocol로 승격 | estop 선점에 기여하지 않습니다. supervisor는 rclpy가 아니고 lifecycle에서 estop 반환 뒤 직렬로 호출되므로, 결정 4의 전용 레인이 있으면 그 `to_thread` 점유가 estop을 막지 못합니다. 포트·fake·테스트 변경 비용만 남습니다. |

## 검증 (계약 테스트)

이 ADR의 각 항목은 테스트로 고정합니다.

| 결정 | 테스트 |
| --- | --- |
| 1 | compose 렌더에서 `--workers` > 1 이면 CI 실패 (`check_architecture_invariants.py`) |
| 2 | `RobotControl`·`RobotSafety`가 awaitable — `application`에 `to_thread`로 로봇 포트를 감싸는 호출이 없음 (`tests/test_architecture.py`) |
| 2 | executor 스레드에서 완료되는 Future로 `call_soon_threadsafe` 브리징 검증 — 호출 스레드에서 즉시 콜백하는 fake로는 무효 |
| 2 | 요청 경로에 `wait_for_service`·`Event.wait`·`Future.result` 없음. 서비스 부재 시 대기 없이 즉시 실패 |
| 3 | estop 어댑터 호출이 2s 초과 시 타임아웃. 서비스 대기 + 응답 대기 합계로 측정 |
| 3 | `RuntimeLifecycle.stop` 전체는 2s가 아닌 30s 예산 — 느린 worker stop이 estop 타임아웃으로 오분류되지 않음 |
| 4 | 블로킹 JOG 다수 in-flight 중 `POST /api/runtime/stop`이 풀 대기 없이 진입 |
| 4 | 같은 조건에서 `POST /api/robot/commands {kind: emergency_stop}`도 즉시 진입 |
| 5 | 동시 JOG 2건 중 하나는 **즉시** 409 — 대기 후 성공은 실패로 간주 |
| 5 | 모션 큐가 찬 상태에서 `emergency_stop`이 409 없이 통과 |
| 7 | destroy 후 `publish`/`call_async` 호출 시 fake·실 어댑터 모두 예외 |
| 9 | 제어 평면 발행이 `RobotCommand.msg` 타입만 사용 — `std_msgs/String` 발행 시 실패 |

**테스트 하네스 요구사항 2건**

- 콜백을 호출 스레드에서 즉시 실행하는 fake Future(`CompletedFuture` 형태)는
  executor 스레드 완료 경로를 검증하지 못합니다. 동시성 테스트는 실제 스케줄러와
  별도 스레드에서 완료되는 Future를 써야 합니다.
- `RuntimeLifecycle`의 `robot_mode_getter`가 `False`이면 `emergency_stop`이
  **호출 자체가 되지 않습니다**. estop 관련 재현 테스트는 반드시
  `robot_mode_getter=lambda: True`로 구성합니다. 이 전제 없이 관측한
  `estop_calls == 0`은 스레드 기아의 증거가 아닙니다.

## 결과

**즉시 적용**

- 리뷰에서 §6.5 대신 이 ADR을 인용합니다. 위반은 결함이고, 여기에 없는 요구는
  결함이 아니라 별도 안건입니다.

**후속 작업** (각각 별도 PR)

1. ~~`ports/robot.py`의 `RobotControl`·`RobotSafety` async화 + `adapters/fake.py`·
   `application` 정합 (결정 2). `ProcessSupervisor`는 건드리지 않습니다~~ — 완료.
   검증은 `tests/test_architecture.py`의 `test_robot_ports_are_awaitable`과
   `test_application_does_not_wrap_robot_ports_in_to_thread`
2. estop 전용 경로 + 모션 큐 maxsize=1 → 409 + 동시성 재현 테스트 (결정 3·4·5)
3. `RosGateway` 종료 경합 수정 + fake destroy 가드 (결정 7)
4. `RobotCommand.msg` 정의 + 발행 경로 교체 (결정 9)
5. Phase 0: `compose.yaml` + `api/main_ros.py` + 실 `ProcessSupervisor` 한 묶음

**미결정**

- 모션 타임아웃 구체값 — DSR 실측 후 결정. estop 예산과 분리한다는 것만 확정.
- `RobotCommand.msg` 필드 구성 — 결정 9의 후속 PR에서 `RobotCommandKind`와
  1:1 대응하도록 정의.
- 실 `ProcessSupervisor` 구현(docker-socket-proxy 경유) — Phase 0 범위.
  그전까지 실기 composition root를 `FakeProcessSupervisor`로 배선하지 않습니다.
  fake supervisor는 정지 성공을 거짓 보고하므로 `main_ros.py` 부재보다 위험합니다.
