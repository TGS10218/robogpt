# ROS2 워크스페이스 골격

`ros2/`는 주제·태스크가 정해지기 전에 팀이 나눠 작업할 수 있는 공통 골격입니다.
프로젝트 역할(로봇 제어·객체 탐지·음성 처리)이 패키지 하나씩과 대응합니다.

## 아키텍처와의 관계

ROS2 노드는 hexagonal 구조에서 **adapters 계층**입니다. 외부 SDK(rclpy,
ultralytics, cv2, DSR API, Modbus, STT)는 노드 안에만 존재하며, 판정 규칙은
`src/rokey_p2`의 domain·application 계층이 소유합니다.

```mermaid
flowchart LR
    MIC["마이크"] --> VOICE["voice_node (adapter)"]
    CAM["RealSense"] --> VISION["detection_node (adapter)"]
    VOICE -->|VoiceIntent| ORCH["태스크 orchestration (주제 확정 후)"]
    VISION -->|DetectionArray| ORCH
    ORCH --> ROBOT["robot_control_node (adapter)"]
    ROBOT --> DSR["두산 DSR·그리퍼"]
```

핵심 규칙:

- **voice**: STT·추출기 출력은 draft일 뿐이며, `VoiceIntentPolicy`
  (allowlist + 신뢰도 게이트)를 통과한 `VoiceIntent`만 발행합니다.
  allowlist는 태스크 확정 전까지 비어 있어 모든 의도가 `needs_review`입니다.
- **vision**: 탐지는 실제 추론 결과만 발행하고, 3D 위치는 실제 depth에서만
  채웁니다(`has_position`). 모델 미탑재 시 발행하지 않습니다.
- **robot**: telemetry는 관측값만 발행하고, 명령은 allowlist 스키마
  (`home`/`jog`/`stop`/`emergency_stop`)를 따릅니다. 어댑터 미연결 상태의
  emergency_stop은 `success=False`로 정직하게 실패를 알립니다.
- 태스크 전용 데모 노드는 공통 패키지에 넣지 않고 주제 확정 후 별도
  패키지로 추가합니다.

## 토픽·서비스 (초안)

| 이름 | 타입 | 방향 |
| --- | --- | --- |
| `/rokey/detections` | `rokey_p2_interfaces/DetectionArray` | detection_node 발행 |
| `/rokey/voice/intent` | `rokey_p2_interfaces/VoiceIntent` | voice_node 발행 |
| `/robot_control_node/emergency_stop` | `std_srvs/Trigger` | robot_control_node 서비스 |

카메라 입력 토픽과 두산 DSR 토픽·서비스 이름은 장비 확정 후
`rokey_p2_bringup/config/default.yaml`에서 조정합니다.

## 아직 결정하지 않은 것

`docs/planning/project-brief.md`의 결정표를 따릅니다. 특히:

- 태스크 정의와 그에 따른 intent action allowlist, 태스크용 srv/action 계약
- YOLO 클래스 목록과 학습 데이터셋(가중치 `.pt`는 커밋 금지)
- wake word, STT 모델(로컬/클라우드), LLM 기반 추출기 여부
- DSR 제어 방식(dsr_msgs2 서비스 vs DR_init 스크립트)과 그리퍼 배선

## 검증

CI는 ROS 없이 `ruff` + 아키텍처 불변식 + `pytest`(코어 계약)를 실행합니다. ROS 패키지 빌드는
장비가 있는 로컬에서 `colcon build`로 확인하고, 코어 정책 로직은
`tests/test_voice_pipeline.py`처럼 fake provider로 검증합니다.
