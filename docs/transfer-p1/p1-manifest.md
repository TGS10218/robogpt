# P1 리팩터링 기반 이전 manifest

## 기준

- 저장소: `jaebeom/ROKEY_P1_B2`
- 브랜치: `refactor/runtime-state-lifecycle`
- 기준 커밋: `7cf3806eb169704a003804856969a055c57f53f7`
- 관련 PR: P1 PR #79

이 브랜치는 P1 전체 리팩터링 완료본이 아니라 **안전 정지 lifecycle 분리 1단계**입니다. P2는 이 결과의 검증된 행동을 시작점으로 삼되 P1의 거대 파일과 검사 도메인은 복사하지 않습니다.

## 실제 계승 범위

| P1 기반 | P2 적용 | 방식 |
| --- | --- | --- |
| `InspectionLifecycle` | `RuntimeLifecycle` | 안전 순서를 일반화해 재구현 |
| module global 상태 문제 | `RuntimeStateStore` | 상태 단일 소유자 도입 |
| FastAPI route가 lifecycle 결과만 변환 | `api/app.py` | app factory와 DI로 강화 |
| 운영자 토큰 인증 | `api/auth.py` | 환경 독립 클래스로 재구현 |
| 웹 수동 조작의 서버측 잠금 | `RobotControlPolicy` | link·motion·runtime 상태를 분리해 재구현 |
| framework-free safety tests | `test_runtime_lifecycle.py` | P1 불변 조건 5종 계승 |
| ROS 없는 합성 실행 | fake robot/supervisor | CI 기본값으로 계승 |
| Ruff·pytest·PR CI | GitHub Actions | P2 Python 구조로 재작성 |

## P2에서도 유지하는 불변 조건

1. 로봇 작업 중 emergency stop이 worker 종료보다 먼저입니다.
2. 서버가 관리하는 worker만 자동 종료합니다.
3. emergency stop 또는 worker 종료 실패 시 idle을 발행하지 않습니다.
4. 종료 성공 뒤에만 수동 조작 가능 상태로 전환합니다.
5. 중단 위치인 `task_id`와 `step`을 보존합니다.
6. fake 모드는 외부 ROS·모델·API 없이 실행됩니다.

## 제외한 P1 자산

| 제외 대상 | 이유 |
| --- | --- |
| P1 `main.py` 원본 | HTTP·ROS·DB·검사·teleop이 48KB 파일에 결합됨 |
| P1 `app.js` 원본 | 검사·곡선·로봇 UI가 75KB 파일에 결합됨 |
| 주사위·프로젝트 전용 demo | P2 대상이 아니며 공통 command API 오염 방지 |
| `ws_cobot1`의 주사기 검사 패키지 | 좌표·임계값·곡선·시나리오가 P1 전용 |
| 실측 CSV, DB, 로그, inbox | 권한·용량·도메인 문제 |
| 제출·발표·팀원·내부망 문서 | P2 개발과 무관하거나 운영정보 포함 |
| tmux 명령이 박힌 supervisor 원본 | P2 launch 명령 확정 전에는 위험 |

## 후속 실제 adapter

관측 전용 ROS gateway는 있습니다. `RobotControl`, `RobotSafety`,
`ProcessSupervisor` 쓰기 경로와 `api/main_ros.py` 실배선은 Phase 3입니다.
P1 원본을 통째로 복사하지 않고 같은 Protocol과 안전 테스트를 통과시키는
방식으로 포팅합니다.
