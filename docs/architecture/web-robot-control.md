# 웹 로봇 관제 설계

## 상태를 분리해서 보여준다

| 상태 | 소유자 | 예시 |
| --- | --- | --- |
| 관리 작업 | `RuntimeStateStore` | idle, running, stopping, failed |
| 로봇 링크 | robot adapter 관측 | connected, disconnected, stale, error |
| 로봇 움직임 | robot adapter 관측 | idle, moving, stopped, unknown |
| worker 생존 | process supervisor 관측 | managed running 여부 |

P1처럼 하나의 검사 상태로 로봇 연결과 조작 잠금을 함께 추론하지 않습니다.

## API 기반

| API | 성격 | 인증 |
| --- | --- | --- |
| `GET /api/health` | 서버 생존 | 없음 |
| `GET /api/runtime` | 관리 작업 상태 | 조회 토큰 |
| `GET /api/robot` | 실제 관측 로봇 상태 | 조회 토큰 |
| `POST /api/robot/commands` | allowlist 제어 | 운영자 토큰 |
| `POST /api/runtime/stop` | 안전 정지 lifecycle | 운영자 토큰 |
| `POST /api/review-queue` | 승인 큐 투입 (각주 1) | 운영자 토큰 |
| `GET /api/review-queue`, `POST /api/review-queue/{id}/decision` | 승인 큐 조회·결정 — 승인 실행은 `RobotControlService.execute` 경유 | 운영자 토큰 |
| `GET /api/rules` | 규칙 저장소 조회 | 조회 토큰 |
| `POST /api/stream-session` | 스트림 쿠키 발급 (HttpOnly, SameSite=Strict, Path=/stream) | 운영자 토큰 |
| `WS /api/ws/telemetry` | 관측값 push (`runtime` / `robot` / `detections`), `revision` 단조 증가. 미관측 검출은 `detections: null` | 조회 토큰 — 헤더 `X-View-Token`, 또는 브라우저처럼 헤더를 못 실으면 **첫 프레임** `{"type": "auth", "view_token": …}`(#92). 그 검사 전엔 아무것도 push 하지 않고, 쿼리 티켓은 금지 |

각주 1 — 승인 큐 투입: 운영자가 손으로 한 건 넣는 투입 경로. `source`는 서버가 `"operator"`로 박아 출처 위조를 막고, `emergency_stop`은 422(ADR 0002 결정 4의 두 진입점 전용). 투입은 로봇을 호출하지 않는다 — 실행은 decision에서만. 어떤 파이프라인이 스스로 넣는지는 `docs/planning/project-brief.md` "안전" 행 미정.

실제 UI는 이 API 계약 위에서 화면별 모듈로 구성합니다. 관제 화면이 보낸 명령은 “전송됨”으로만 표시하고, 로봇 그림과 좌표는 `GET /api/robot` 또는 향후 telemetry stream의 **관측값**으로만 갱신합니다.

## 다음 구현 순서

1. ~~탐지·음성 관측 토픽·read-only gateway~~ — `adapters/ros/gateway.py`는
   `/rokey/detections`와 `/rokey/voice/intent`만 구독한다. 로봇 링크/모션
   텔레메트리는 이 게이트웨이가 채우지 않으며, 스냅샷은 `DISCONNECTED` /
   `UNKNOWN`으로 남는다. DSR 실토픽과 로봇 관측은 Phase 3 쓰기 adapter 이후.
2. 실제 emergency stop adapter와 현장 검증 (Phase 3 `RobotSafety` / `ProcessSupervisor`)
3. home/jog/stop 쓰기 adapter를 하나씩 연결
4. ~~telemetry WebSocket~~ — `WS /api/ws/telemetry`가 관측 스냅샷·캐시된
   검출(`detections`)과 단조 증가 `revision`을 보낸다. 30Hz 토픽을 직결하지
   않으며, 미관측은 `null`(빈 배열과 구분). stale heartbeat는 아직 없다.
5. 관제 UI를 status, manual control, task control 모듈로 분리

실제 로봇 연결 전까지 fake mode가 기본이며, 운영자 인증을 켜지 않은 구성은 실기에 사용하지 않습니다.
