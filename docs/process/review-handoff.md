# Claude Code 검토 인수 문서

이 문서는 2026-08-29 초기 골격 PR 을 Claude Code 가 검토할 때의 인수 순서다.
지금 리뷰 절차는 [`CLAUDE.md`](../../CLAUDE.md) 가 소유한다.

## 이번 기반 작업의 의도

P1 리팩터링 브랜치 `7cf3806e`의 안전 정지 lifecycle을 P2의 일반 runtime으로 옮기고, 그 위에 Vision·LLM 계약을 추가했습니다. FastAPI는 P1과 동일하게 유지하지만 app factory와 의존성 주입으로 monolith 재발을 막았습니다.

## 리뷰 순서

1. `AGENTS.md`: Ponytail 사다리와 줄이면 안 되는 안전 경계
2. `docs/transfer-p1/p1-manifest.md`: 실제 계승·제외 범위
3. `application/runtime_lifecycle.py`: P1 안전 순서 보존
4. `application/runtime_state.py`: 상태 단일 소유와 중단 위치 보존
5. `api/app.py`, `api/auth.py`: app factory와 제어 인증
6. `domain/models.py`, `domain/policy.py`: Vision·LLM 출력 계약과 gate
7. `tests/test_runtime_lifecycle.py`: P1 회귀 불변 조건
8. `tests/test_pipeline.py`: Vision·LLM 실패 경계
9. `tests/test_voice_pipeline.py`: STT·intent 실패 경계
10. `application/robot_control.py`: 웹 제어 allowlist와 상태 gate
11. `adapters/ros/gateway.py`: 관측 전용인지, 쓰기 경로를 구현하지 않았는지
12. `docs/transfer-p1/p1-lessons.md`: P1 문제별 예방책의 실제 구현 여부

## 특히 확인할 질문

- `source_uri`가 repr과 model dump 양쪽에서 노출되지 않는가?
- LLM이 존재하지 않는 evidence를 인용하면 실패하는가?
- 빈 evidence와 낮은 신뢰도가 자동 승인되지 않는가?
- provider 예외가 `PipelineError`의 올바른 단계·코드로 변환되는가?
- core 계층에 provider SDK나 adapter 생성이 누출되지 않는가?
- FastAPI가 api 밖으로 누출되지 않는가?
- emergency stop·worker 확인·worker 종료·idle 순서가 유지되는가?
- 실패 시 runtime 상태가 idle로 열리지 않는가?
- 마지막 전송 명령이 관측 telemetry를 덮어쓰지 않는가?
- stale/disconnected/busy 상태에서 home·jog가 차단되는가?
- 주사위·데모·임의 스크립트가 공통 명령에 들어오지 않았는가?
- 동작 전 provider 실패를 emergency stop으로 올리지 않는가?
- 새 의존성이나 테스트가 live API 키·실장비를 요구하지 않는가?
- 기존 코드·표준 라이브러리·현재 의존성보다 복잡한 해법을 추가했는가?
- 실제 사용처 없는 추상화·설정·fallback을 미래 대비용으로 추가했는가?

## 의도적으로 미룬 결정

실제 Vision 모델, LLM provider, 실행 큐, DSR 실토픽과 배포 하드웨어는
`docs/planning/project-brief.md` 답변 후 ADR로 선택합니다. ROS 메시지·launch 골격과 관측
게이트웨이는 있습니다. 웹 프레임워크는 P1 기반인 FastAPI로 확정했습니다.

## 로컬 검증

모든 PR (CI `test` 잡과 동일):

```bash
python -m pip install -e ".[dev]"
ruff format --check .
ruff check .
python scripts/ci/check_architecture_invariants.py
pytest
```

ROS 2를 소싱한 셸에서는 ROS의 pytest 플러그인과 site-packages가 함께 로드되므로
`env -u PYTHONPATH`를 pip·pytest 앞에 붙여 CI와 같은 조건으로 실행합니다.

Phase 0 Gate — colcon은 CI에 없으므로 ROS 2 Jazzy와 Docker가 있는 PC에서 사람이
실행합니다 (`docs/planning/roadmap.md` "Phase 0에서 주의할 것"):

```bash
# 인터페이스 빌드 — 산출물(build/install/log)은 레포 밖 워크스페이스에 둡니다
mkdir -p ~/rokey_p2_ws && cd ~/rokey_p2_ws
colcon build --base-paths <레포 경로>/ros2 --packages-select rokey_p2_interfaces

# compose 렌더 — `:?` 가드 때문에 CI와 같은 더미 값이 필요합니다. 실기동은 scripts/compose-up.sh로만 합니다
cd <레포 경로>
export ROS_DOMAIN_ID=63 ROKEY_OPERATOR_TOKEN=x ROKEY_VIEW_TOKEN=x STREAM_COOKIE_SECRET=x
docker compose config --quiet
docker compose --profile camera config --quiet
ROBOT_IP=203.0.113.10 docker compose --profile real config --quiet
unset ROS_DOMAIN_ID ROKEY_OPERATOR_TOKEN ROKEY_VIEW_TOKEN STREAM_COOKIE_SECRET
```
