# 아키텍처 기준

## 의존성 방향

```mermaid
flowchart TD
    API["FastAPI adapter"] --> APP
    APP["application"] --> DOMAIN["domain"]
    APP --> PORTS["ports"]
    PORTS --> DOMAIN
    ADAPTERS["adapters"] --> PORTS
    ADAPTERS --> DOMAIN
    STORAGE["storage (sqlite3)"] --> PORTS
    STORAGE --> DOMAIN
```

상위 정책은 특정 SDK를 알지 않습니다. fake composition root는 `api/main.py`입니다.
실 ROS 쓰기 adapter가 붙기 전까지 `api/main_ros.py`는 기동을 거부합니다.

## 불변 조건

- Vision 출력은 자유 텍스트가 아니라 `Evidence[]`입니다.
- LLM 출력은 최종 행동이 아니라 `DecisionDraft`입니다.
- `DecisionPolicy`만 자동 수용과 검토 필요 상태를 결정합니다.
- 존재하지 않는 evidence를 인용한 draft는 명시적으로 실패합니다.
- evidence가 없거나 신뢰도가 임계값 미만이면 사람 검토로 보냅니다.
- 외부 호출 실패는 성공 응답이나 빈 정상 결과로 바꾸지 않습니다.
- fail-closed(실행 거부)와 로봇 안전 정지(동작 중 lifecycle)는 같은 조치가 아닙니다.
  구분은 [`AGENTS.md`](../../AGENTS.md)를 따릅니다.
- 성공 결과마다 데이터·전처리·모델·프롬프트·스키마 버전을 보존합니다.

음성 파이프라인도 같은 패턴을 따릅니다.

- STT 출력은 자유 해석이 아니라 `VoiceTranscript`입니다.
- 키워드/LLM 추출기 출력은 최종 명령이 아니라 `IntentDraft`입니다.
- `VoiceIntentPolicy`만 자동 수용을 결정하며, action allowlist가 비어 있으면
  모든 의도가 사람 검토로 갑니다.
- 실행되지 않은 transcript를 인용한 draft는 명시적으로 실패합니다.

ROS2 노드(`ros2/`)는 adapters 계층입니다. rclpy·모델·장비 SDK는 노드 안에만
두고, 판정은 core 계층의 정책이 담당합니다. 자세한 경계는
[`ros2-workspace.md`](ros2-workspace.md)를 보세요.

## P1에서 계승한 로봇 안전 정지

```mermaid
flowchart TD
    A["정지 요청"] --> B["Robot emergency stop"]
    B --> C["웹 관리 worker 확인"]
    C --> D["worker 종료"]
    D --> E["runtime idle 전환"]
```

`B`, `C`, `D` 중 하나라도 실패하면 `idle`로 전환하지 않습니다. 이 순서는 P1 `InspectionLifecycle`의 안전 불변 조건을 일반화한 것이며 `tests/test_runtime_lifecycle.py`가 회귀를 막습니다.

## 웹 로봇 관제 경계

```mermaid
flowchart TD
    WEB["웹 관제 UI"] --> API["FastAPI schema·auth"]
    API --> POLICY["RobotControlPolicy"]
    POLICY --> PORT["RobotControl port"]
    PORT --> ROS["ROS adapter·실제 관측"]
```

API는 임의 명령 문자열을 받지 않습니다. telemetry는 마지막 명령에서 추측하지 않고 adapter가 실제 관측한 값만 `RobotSnapshot`으로 반환합니다. 주사위·데모 동작은 공통 command enum에서 제외했습니다.

## 아직 추가하지 않은 계층

준비된 것: fake composition root, fail-closed `main_ros` stub, ROS 관측 전용
gateway(탐지·음성만), 카메라 컨테이너 스켈레톤(`compose.yaml`·
`docker/camera.Dockerfile`), 승인 큐·규칙 저장소(`src/rokey_p2/storage`).
카메라 프레임 health 검증은 `docker/frame_health.py`(최신 stamp 나이만 본다,
워치독 없음 — 실기에서 healthy 로 뜨는지는 마스터 PC 확인 항목).
아직 없는 것: 실장치 패스스루의 Phase 4a 게이트 확인, 실제 Vision/LLM adapter,
`RobotControl`·`RobotSafety`·`ProcessSupervisor` ROS 쓰기 경로.

추가 시 domain 계약을 변경하기보다 외곽 adapter로 연결하는 것을 우선합니다.

승인 큐와 규칙 저장소는 `src/rokey_p2/storage`(표준 라이브러리 `sqlite3` + WAL)가 담당하며 `ports/review_queue.py` 계약을 구현합니다. 승인의 실행은 `RobotControlService.execute` 하나를 경유하고, 서버 재시작 시 lifespan이 `accepted`를 `needs_reconfirm`으로 강등해 모션이 자동으로 재개되지 않게 합니다. 저장소를 열지 못하면 기동 자체가 실패합니다(fail-closed). 항목 상태는 `needs_review` → (`accepted` → `executed` | `rejected`)이며, 승인이 완료되지 못한 경우(재시작, 게이트 거부, 어댑터 실패·불명)는 `needs_reconfirm`으로 내려가 운영자가 다시 결정합니다. `emergency_stop`은 큐에 들어오지 않습니다.
