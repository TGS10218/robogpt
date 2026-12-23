# ROKEY P2 B2

**"말로 시키면, 처음 보는 물체도 알아보고, 물체에 맞는 파지법을 스스로 결정해
집어서, 사람 손에 안전하게 건네주고 받아오며, 실패하면 스스로 복구하고, 나아가
시키기 전에 먼저 준비하는 협동 어시스턴트"**
([단계형 프로젝트 제안](docs/planning/project-proposal.md) 「한 문장 목표」)

가장 어려운 최종상을 정점에 두고, **각 단계가 그 자체로 완결된 데모**가 되도록
설계합니다. 어느 단계에서 멈춰도 발표 가능한 프로젝트가 남습니다.

| 단계 | 무엇 | 완료 조건 |
| --- | --- | --- |
| **1** | 보고, 파지법 정해서, 집는다 | N종 물체 × 반복 파지 성공률 측정치 |
| **2** | 말로 시키면, 처음 보는 것도 | 지시문 평가셋 grounding 정확도 + E2E 성공률 |
| **3** | 실패해도 스스로 복구 | 유발 실패 시나리오 복구율 |

> **지금 도달선: `v0.8.0` — 웹 클릭 잡기 소프트웨어 사슬이 `main`에 있습니다.**
> 그 뒤 `main` HEAD **`2606b37`** (`v0.8.0` 이후 first-parent **137**).
> **웹에서 클릭해서 집힌 실기는 0회입니다**
> ([09-10 12:47 기록](inbox/주제/마스터PC-작업기록/2026-09-10_1247_잡기-기동-불가-런타임-failed-잠김-진단-복구.md)).
> `v1.0.0` 은 안 찍습니다. 다음 태그 조건은
> [`roadmap.md` 릴리즈](docs/planning/roadmap.md)입니다.
> 태그 본문: https://github.com/jaebeom/ROKEY_P2_B2/releases/tag/v0.8.0

## 팀

| 사람 | 맡은 것 |
| --- | --- |
| **임재범** | 결정 · 머지 · 태그 · 비전 트랙 A |
| **한현준** | 그랩 기하 · `robot_control_node` · DSR/RG2 (트랙 B·C) |
| **박성은** | 데이터셋 · MANIFEST |
| **이원호** | PM · QA · 발표 |

에이전트 호칭과 역할은 [`AGENTS.md`](AGENTS.md) 「역할과 호칭」이 소유합니다.

## 지금 어디

[**마일스톤 현황판**](docs/planning/milestones.md) 이 M0~M19 를 한 표로 보여 줍니다.
태그·Phase 는 [`roadmap.md`](docs/planning/roadmap.md) 입니다. 어긋나면 현황판이
이깁니다.

- **마지막 태그:** `v0.8.0` (`e1c3ffe`). 웹 클릭 → PLAN → 잡기 **코드 사슬**.
  집힘이 아닙니다. `v0.9.0` 행은 없습니다.
- **그 뒤 `main` (09-10, `2606b37`, first-parent 137):** 클릭은
  `{detection_id}` 와 선택 `motion_profile` (`safe`/`fly_in`,
  [#687](https://github.com/jaebeom/ROKEY_P2_B2/pull/687)). 카메라→베이스는
  live TCP × hand-eye YAML
  ([#660](https://github.com/jaebeom/ROKEY_P2_B2/pull/660)). 수직 접근·벌림
  +12 mm 는 [#642](https://github.com/jaebeom/ROKEY_P2_B2/pull/642) 로 제품
  경로에 있습니다. `main_ros` 키워드 `pick` 은 P&P 큐에 들어갑니다
  ([#658](https://github.com/jaebeom/ROKEY_P2_B2/pull/658)). fake 대화 HTTP는
  여전히 503 `dialog_unwired`. STT 노드
  ([#620](https://github.com/jaebeom/ROKEY_P2_B2/pull/620)) 는 웹 대화 전체
  배선이 아닙니다. 검출 상자는 MJPEG가 아니라 WS `detections`
  ([#634](https://github.com/jaebeom/ROKEY_P2_B2/pull/634)).
  감사 F1–F7 계약 테스트는
  [#713](https://github.com/jaebeom/ROKEY_P2_B2/pull/713). 웹 클릭 실기 0회.
- **실기 게이트:** 09-09 오전 T-SAFE R1~R4 실패는
  [1200 기록](inbox/주제/마스터PC-작업기록/2026-09-09_1200_T-SAFE-R1-R4-실기.md)
  그대로입니다. 그날 저녁 실습 **4/4** 기록은
  [#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641) 로 `main` — **웹
  클릭 집힘이 아닙니다.** 주범은 파지 알고리즘이 아니라 **카메라 장착 21 mm**.
  물리 E-Stop 관측 **코드**는 [#390](https://github.com/jaebeom/ROKEY_P2_B2/pull/390)
  으로 `main`. 버섯 버튼 시험 A~D는 0회라 큐 31 Gate는 안 닫혔습니다.
- **동결·발표:** 계획상 코드 동결은 목 09-10 **14:00**. 이 HEAD 는 그 시각
  이후 머지를 포함합니다. 금 09-11 발표. 현황판 마지막 갱신은
  09-10 00:4x (`eabc854`). 단계 표는 현황판, **커밋 해시**는 이 절의 HEAD.
- **프론트·백 지금 붙여넣기:**
  [사다리 프론트·백 지시문](docs/planning/ladder-fe-be-instructions.md)
  (**창 끝**). HTTP 정본은
  [웹 실습 계약](docs/contracts/web-practice.md) 입니다.

## 시스템 흐름

근거는 [`architecture/web-ros.md`](docs/architecture/web-ros.md)·[`overview.md`](docs/architecture/overview.md)
입니다. **거기 없는 화살표는 그리지 않습니다.**

### (a) 데이터 흐름 — 보는 쪽

```mermaid
flowchart LR
    CAM["카메라 (D435i)"] --> DET["검출 노드<br/>(detection_node · YOLO26)"]
    DET -->|"/rokey/detections"| API["관제 웹 (FastAPI)"]
    CAM -->|"압축 이미지"| RELAY["스트림 릴레이<br/>(stream-relay · MJPEG)"]
    RELAY --> GW["스트림 게이트웨이<br/>(stream-gateway)"]
    GW -->|"MJPEG · 쿠키"| BROWSER["브라우저"]
    API --> BROWSER
```

**관측 평면은 DDS 도메인이 분리돼 있습니다**(제어 `ROS_DOMAIN_ID`, 관측 `+100`).
스트림 게이트웨이는 로봇 서비스를 **discovery 조차 못 합니다**.

### (b) 제어 흐름 — 움직이는 쪽

```mermaid
flowchart LR
    BROWSER["브라우저"] -->|"allowlist 명령<br/>home · jog · stop · emergency_stop"| API["관제 웹 (FastAPI)"]
    API --> POL["정책 게이트<br/>(DecisionPolicy)"]
    POL --> ADP["로봇 어댑터<br/>(adapters/ros)"]
    ADP --> DSR["DSR 컨트롤러<br/>(M0609 + RG2)"]
    API -.->|"별도 레인 · 모션 슬롯 통과 안 함"| ESTOP["emergency_stop<br/>(std_srvs/Trigger)"]
    ESTOP -.-> DSR
```

**allowlist 밖의 명령은 422 입니다.** 화면의 버튼은 시각화일 뿐이고 판정은 서버가
합니다. `emergency_stop` 은 자기가 세우려는 모션을 기다리지 않도록 **별도 경로**
입니다(ADR 0002 결정 4). 클릭 잡기는 이 네 종이 아닙니다 —
`POST /api/tasks/pick_and_place` 는 `{detection_id}` 필수, 선택
`motion_profile` (`safe` 기본 · `fly_in`), 성공 **202**. 본문은
[웹 실습 계약](docs/contracts/web-practice.md) §2 입니다. 로봇·그리퍼에서
**확인된 값과 미확인 값**은
[`hardware/doosan-m0609-rg2.md`](docs/hardware/doosan-m0609-rg2.md) 에 있습니다.

원본 미디어 경로는 런타임 입력에만 있고 로그·JSON 직렬화에서 빠집니다. provider
오류는 정상 결과로 위장하지 않습니다. 로봇 작업 정지는 P1 과 같은
`안전 정지 → worker 확인 → worker 종료 → idle` 순서를 유지하고, 앞 단계가 실패하면
상태 잠금을 풀지 않습니다.

## 빠른 시작

운영체제 기준은 **Ubuntu 24.04** 또는 동등한 Linux 개발 환경이며, Python 3.12를 사용합니다.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
ruff check .
python scripts/ci/check_architecture_invariants.py
pytest
```

기본 `pytest`는 fake provider만 쓰며 실기 하드웨어와 live API에 연결하지 않습니다.

개발 서버는 다음 명령으로 실행합니다.

```bash
uvicorn rokey_p2.api.main:app --host 127.0.0.1 --port 8000 --reload
```

기본 구성은 fake robot이며 조회 API만 즉시 사용할 수 있습니다. **로봇 없이 자기 노트북에서 웹 실습을 하는 절차는 [`docs/operations/laptop-practice.md`](docs/operations/laptop-practice.md) 입니다** — 화면 흐름·명령 게이트·승인 큐·정지 3단은 실기 없이 연습할 수 있습니다. 승인 큐·규칙 저장소는 첫 기동 때 `data/rokey_p2.db`(gitignore)에 만들어지며 `ROKEY_DB_PATH`로 바꿀 수 있습니다. 실제 로봇을 연결하기 전에는 운영자 인증을 활성화하고 실제 adapter를 composition root에 주입해야 합니다.

## 디렉터리

| 경로 | 책임 |
| --- | --- |
| `src/rokey_p2/domain` | provider와 무관한 스키마, 오류, 정책 |
| `src/rokey_p2/ports` | Vision·LLM·음성·로봇 제어 구현체가 만족해야 할 인터페이스 |
| `src/rokey_p2/application` | 파이프라인 단계와 실패 경계 |
| `src/rokey_p2/api` | FastAPI app factory. `main.py`는 fake 조립, `main_ros.py`는 실 ROS 조립 |
| `src/rokey_p2/adapters` | fake provider와 ROS 관측·쓰기 (로봇 명령, pick-and-place) |
| `src/rokey_p2/storage` | 승인 큐·규칙 저장소 (표준 라이브러리 `sqlite3` + WAL) |
| `shared/` | FE/BE 공유 DTO·경로·OpenAPI ([`shared/types.ts`](shared/types.ts)) |
| `web/frontend` | 관제 UI. 와이어 타입은 `shared/` 를 따릅니다 |
| `config/` | 추적하는 카메라·DDS·스트림 계약. 현장 실값은 `config/local/` (Git 제외) |
| `ros2` | ROS2 패키지 — 노드는 adapters 계층 ([docs/architecture/ros2-workspace.md](docs/architecture/ros2-workspace.md)) |
| `tests` | 계약·정책·아키텍처 회귀 검증 |
| `docs` | 종류별 문서. 색인은 [`docs/README.md`](docs/README.md) |
| `inbox` | 팀원이 공유할 초안·참고자료와 주제별 의견 |

문서 색인과 읽는 순서는 [`docs/README.md`](docs/README.md) 가 소유합니다.

## inbox — 팀 자료를 올리고 AI와 같이 보는 곳

[`inbox/`](inbox/)는 각 팀원이 의견·문서·참고자료를 공유하는 공간입니다.
개인 초안은 `inbox/개인/<이름>/`, 함께 결정할 안건은
`inbox/주제/<안건>/`에 올립니다. 주제 폴더에서는 각자 자기 이름의 파일만
수정하면 의견을 한곳에 모으면서 Git 충돌을 줄일 수 있습니다.

```text
inbox/
├── 개인/<이름>/
└── 주제/<안건>/
```

자료를 올린 뒤 AI에게 경로와 원하는 작업을 명시합니다.

```text
inbox/주제/비전-provider-선정/ 읽고 쟁점과 합의가 필요한 항목 정리해줘
inbox/개인/임재범/카메라-스펙.pdf 3~5페이지만 요약해줘
```

추적 가능한 형식은 `.md`, `.txt`, `.pdf`, `.csv`와 이미지입니다. 오피스 파일과
압축파일은 PDF 또는 텍스트로 변환해 올립니다. API 키, 개인정보, 원본 Vision 데이터는
올리지 않습니다. 자세한 규칙은 [`docs/process/inbox.md`](docs/process/inbox.md)를 참고하세요.

## 열린 결정

열려 있는 결정과 기한은 [작전 계획 §2-1 결정 큐](docs/planning/operation-plan-2026-09-04.md)
가 소유합니다. 구현 전에 답해야 할 제품·장비 질문은
[`planning/project-brief.md`](docs/planning/project-brief.md) 입니다.
