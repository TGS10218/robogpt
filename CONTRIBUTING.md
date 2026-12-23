# Contributing

## 작업 흐름

1. `main`을 최신화하고 목적이 하나인 브랜치를 만듭니다.
2. 인터페이스 또는 동작 변경은 테스트부터 기대 계약을 고정합니다.
3. `ruff format --check .`, `ruff check .`,
   `python scripts/ci/check_architecture_invariants.py`, `pytest`를 통과시킵니다.
   기본 `pytest`는 fake provider만 쓰며 실기 하드웨어·live API에 연결하지 않습니다.
4. PR 템플릿에 검증 결과와 미결정을 적습니다.
5. Claude Code 리뷰를 반영한 뒤 병합합니다.

권장 브랜치 접두사는 `feat/`, `fix/`, `docs/`, `test/`, `refactor/`, `chore/`, `ci/`입니다.

## 최소 변경 원칙

- `AGENTS.md`의 Ponytail 사다리를 위에서부터 적용합니다.
- 현재 요구사항과 무관한 범용화·정리·의존성 추가는 별도 PR로 분리합니다.
- 안전장치와 계약 테스트를 코드량 감축 대상으로 보지 않습니다.

## 기여 기록 원칙

- 기여의 1차 기록은 Markdown 명단이 아니라 Git 커밋의 author 정보와 GitHub PR 이력입니다.
- 각자 GitHub 계정에 연결된 이메일로 커밋하고, 가능하면 본인 브랜치에서 본인 PR을 엽니다.
- 실제 공동 작성은 커밋 메시지 끝에 `Co-authored-by: 이름 <GitHub 연결 이메일>`을 추가합니다.
- PR의 `기여자·역할`에는 이번 변경의 작성자, 리뷰어, 실제 담당 범위를 적습니다.
- README나 별도 기여 로그는 팀 소개를 위한 보조 기록이며 커밋·PR 이력을 대신하지 않습니다.

## 의존성 추가 기준

- 표준 라이브러리나 기존 의존성으로 해결할 수 있는지 먼저 확인합니다.
- provider SDK는 해당 adapter를 구현할 때만 추가하고 optional dependency로 분리합니다.
- 새 의존성의 목적, 버전 범위, 라이선스, 제거 가능성을 PR에 기록합니다.

## 완료 조건

- 정상 경로와 주요 실패 경로가 테스트됨
- 로그·직렬화에서 민감 데이터가 제외됨
- provider/version/prompt/schema 추적 정보가 보존됨
- 관련 문서와 `.env.example`이 함께 갱신됨
- CI가 live 외부 API 없이 재현 가능함
