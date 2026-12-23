# ADR 0001 — 웹 로봇 관제를 P2 공통 기반으로 유지

- 상태: 승인
- 날짜: 2026-08-28
- 기준: P1 `refactor/runtime-state-lifecycle` (`7cf3806e`)

## 결정

P2는 주사위 과제를 대상으로 하지 않습니다. P1의 제품 도메인과 UI를 복사하지 않고, **웹에서 로봇 상태를 관찰하고 안전하게 제어하는 기능**을 공통 기반으로 유지합니다.

초기 허용 명령은 다음 네 가지로 제한합니다.

| 명령 | 기본 허용 조건 |
| --- | --- |
| `home` | 로봇 연결·최신 텔레메트리·runtime idle·로봇 비이동 |
| `jog` | 위 조건 + 축·거리·속도 제한 |
| `stop` | 로봇 연결 확인 |
| `emergency_stop` | 연결·상태가 불확실해도 전송 시도 |

주사위·데모·임의 Python/ROS/shell 명령은 공통 API에 넣지 않습니다. P2 시나리오가 정해지면 별도 application use case와 명시적 스키마로 추가합니다.

## P1에서 바꾸는 점

- `main.py`가 HTTP·상태·ROS·프로세스를 모두 소유하지 않습니다.
- `app.js` 한 파일이 검사·관제·설정을 모두 다루지 않습니다.
- 마지막으로 보낸 명령과 실제 관측 텔레메트리를 구분합니다.
- runtime 상태, robot link, robot motion, managed worker 상태를 하나의 `state` 문자열로 합치지 않습니다.
- 위험 명령은 UI 비활성화에 의존하지 않고 서버 policy에서 차단합니다.
- emergency stop 경로는 일반 작업 pipeline과 독립적으로 유지합니다.

## 결과

실제 ROS topic과 launch 명령이 정해지기 전에는 fake adapter로 API·정책을 검증합니다. 실제 adapter는 같은 `RobotControl`, `RobotSafety`, `ProcessSupervisor` 계약을 만족해야 합니다.
