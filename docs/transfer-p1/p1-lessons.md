# P1 반면교사 적용표

| P1에서 겪은 문제 | P2의 예방 설계 | 자동 검증 |
| --- | --- | --- |
| `main.py`가 HTTP·ROS·DB·안전 순서를 함께 소유 | api/application/ports/adapters 분리 | `test_architecture.py` |
| `app.js`가 여러 화면과 책임을 함께 소유 | UI 구현 시 feature 모듈 분리 | UI 도입 시 경계 테스트 추가 |
| `inspecting` 하나로 실제 프로세스와 조작 잠금 추론 | runtime/link/motion/worker 상태 분리 | lifecycle·control 테스트 |
| 정지 후 화면만 idle로 바뀔 위험 | emergency stop과 worker 종료 성공 후 idle | `test_runtime_lifecycle.py` |
| 보낸 명령을 실제 로봇 상태처럼 표시 | `RobotSnapshot`은 adapter 관측 전용 | `test_sent_command_does_not_fabricate_observed_telemetry` |
| 연결 끊김·오래된 telemetry에서 조작 가능 | disconnected/stale 상태의 motion 명령 거부 | `test_robot_control.py` |
| UI 버튼만 숨기면 제어가 막힌다고 가정 | 서버 인증·allowlist·policy gate | API·control 테스트 |
| 프로젝트 전용 데모가 공통 코드에 누적 | 주사위·데모 명령 제외, use case별 추가 | enum/schema validation |
| 외부 실패가 정상 판정으로 보일 수 있음 | typed error와 fail-closed | pipeline·control 테스트 |

이 표는 회고 문서가 아니라 설계 제약입니다. P2에서 같은 종류의 문제가 발견되면 코드 수정과 함께 이 표와 대응 테스트를 갱신합니다.
