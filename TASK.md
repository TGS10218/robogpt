# 세션 계약

Cursor에서 이 저장소를 여는 세션의 저장소 호칭은 모두
커서(배경 에이전트)이고, **역할로 가른다.** 제목 괄호가 역할이다.
(2026-09-08 까지의 호칭은 커서(Grok) 이다 — 같은 자리이고,
그때까지의 기록은 고치지 않는다. [`AGENTS.md`](AGENTS.md) 「역할과 호칭」)

**워크스페이스 이름에 붙은 모델 접두어는 저장소 표기가 아니다.** 기록·PR·문서에는
자리와 역할만 쓴다 — `커서(배경 에이전트 — 두로)`.

| 제목 괄호 | 역할 | 작업 트리 | 브랜치 |
| --- | --- | --- | --- |
| 아키 | 아키텍트 | 이 규격 브랜치 | `cursor/contract-first-*` |
| 백엔 | 백엔드 | `../rokey-be` | `feature/backend` |
| 프론 | 프론트엔드 | `../rokey-fe` | `feature/frontend` |
| QA | QA | `../rokey-qa` | `feature/qa` |
| 두로 | 두산 매니퓰레이터 · RG2 | 미확인 — 각 세션 워크스페이스 | `cursor/*` |
| 브릿 | ROS↔웹 브리지 · 미들웨어 | 미확인 | `cursor/*` |
| 3D | 비전 · 3D 공간 인식 · 캘리브레이션 | 미확인 | `cursor/*` |
| 머전 | 머지 대행 | 미확인 | 머지 대상 브랜치 |

뒤 넷은 2026-09-09 에 늘어난 자리다. **이 표가 권한을 새로 주지 않는다** —
머전의 머지 조건은 [`AGENTS.md`](AGENTS.md) 「역할 승계」가 정하고(CI 초록 ·
`main` 과 충돌 0 · 큐 순서 · 태그는 사람), 지명은 임재범이 한다.

아키텍트가 인터페이스를 먼저 박습니다. 구현·QA는 이 규격 밖으로 필드를
만들지 않습니다. 바꿔야 하면 코드보다 **제안**이 먼저입니다.

## 규격 (Contract-First)

| 산출물 | 역할 |
| --- | --- |
| [`shared/types.ts`](shared/types.ts) | TypeScript DTO · 경로 상수 |
| [`shared/openapi.yaml`](shared/openapi.yaml) | HTTP 경로 · 인증 · 스키마 |
| [`docs/architecture/system_interfaces.md`](docs/architecture/system_interfaces.md) | HTTP·ROS·Foxglove 세 층 인덱스. ROS 필드 정본은 `.srv` |

Prisma는 이 저장소의 계약이 아닙니다. 승인 큐는 기존 SQLite 저장소를 씁니다.

`POST /api/tasks/pick_and_place` 본문은 `{detection_id}` 필수.
선택 `motion_profile`: `"safe"`(기본, SAFE_STEP) | `"fly_in"`(CONTINUOUS_FLY_IN).
좌표 없음. `chosen_by` 없음(서버가 OPERATOR를 박음).

`web/frontend/types/control.ts`는 `@shared/types` 재export다. 규격 이전
사본이 아니다. 프론트가 키를 여기 다시 적지 않는다. 아키텍트는 프론트를
고치지 않는다.

## 세션 격리 (Scope Lockdown)

작업 트리는 저장소 루트에서 다음으로 엽니다.

```
git worktree add ../rokey-be feature/backend
git worktree add ../rokey-fe feature/frontend
git worktree add ../rokey-qa feature/qa
```

각 트리는 저장소 전체 사본입니다. 폴더가 없다고 가정하지 말고 규칙을 지킵니다.
`package.json` / `tsconfig.json` / `pyproject.toml`은 세션이 임의로 고치지 않습니다.

역할 전용 `alwaysApply: true` 잠금을 **같은 브랜치에 동시에 두지 않습니다.**
모순된 금지 목록이 둘 다 매 턴에 들어갑니다. `main`에는 glob 규칙만 둡니다.

### 아키텍트 세션

- **수정 가능:** [`shared/`](shared/), [`TASK.md`](TASK.md),
  [`.cursor/rules/`](.cursor/rules/),
  [`tests/test_shared_http_contract.py`](tests/test_shared_http_contract.py),
  규격 인덱스 [`docs/architecture/system_interfaces.md`](docs/architecture/system_interfaces.md)
  · 하달 [`docs/planning/interface-ssot-orchestration-2026-09-09.md`](docs/planning/interface-ssot-orchestration-2026-09-09.md)
  · 붙여넣기 [`docs/planning/interface-ssot-paste-2026-09-10.md`](docs/planning/interface-ssot-paste-2026-09-10.md)
  · 동결 창 [`docs/planning/freeze-dummy-hold-2026-09-10.md`](docs/planning/freeze-dummy-hold-2026-09-10.md)
  · [`docs/contracts/web-practice.md`](docs/contracts/web-practice.md) 의
  **이미 잠긴 `.srv` 필드 표 드리프트**만. ADR 본문·`web-ros.md` 계약 문장은
  4인 합의 항목으로 혼자 고치지 않는다.
- **수정 금지:** [`src/`](src/), [`web/`](web/), [`services/`](services/),
  [`tests/qa/`](tests/qa/), 매니페스트

규격을 박고, 구현은 다른 세 세션에 맡깁니다.

### 백엔드 세션

- **수정 가능:** [`src/rokey_p2/`](src/rokey_p2/), [`tests/`](tests/)(파이썬,
  [`tests/qa/`](tests/qa/) 제외), [`services/`](services/)
- **읽기만:** [`shared/`](shared/), [`TASK.md`](TASK.md)
- **수정 금지:** [`web/`](web/), [`tests/qa/`](tests/qa/), `package.json`,
  `tsconfig.json`, [`pyproject.toml`](pyproject.toml)

이 스키마와 DTO대로 쿼리·컨트롤러를 구현합니다. 없는 필드를 응답에 넣지 않습니다.

### 프론트엔드 세션

- **수정 가능:** [`web/frontend/`](web/frontend/)
- **읽기만:** [`shared/`](shared/), [`TASK.md`](TASK.md)
- **수정 금지:** [`src/`](src/), [`tests/`](tests/), [`services/`](services/),
  [`pyproject.toml`](pyproject.toml), 백엔드 설정

이 타입에 맞춰 UI를 만들고, 실제 API가 붙기 전에는 Mock으로 렌더합니다.
`shared/`를 프론트가 복제해 키를 늘리지 않습니다.

### QA 세션

- **수정 가능:** [`tests/qa/`](tests/qa/)
- **읽기만:** 저장소 전체, 특히 [`shared/`](shared/), [`TASK.md`](TASK.md)
- **수정 금지:** [`src/`](src/), [`web/`](web/), [`services/`](services/),
  [`shared/`](shared/), 매니페스트, `tests/` 아래 `qa/`가 아닌 파일

규격에 대한 **실패하는 테스트**를 먼저 씁니다. 구현을 고쳐 초록으로 만들지
않습니다. 빨강은 백엔드·프론트 세션이 받습니다. 실기 하드웨어와 live API에는
연결하지 않습니다.

### 공통

- `shared/` 변경은 아키텍트(또는 명시된 규격 PR)만.

## Cursor 규칙 파일

| 파일 | alwaysApply | 역할 |
| --- | --- | --- |
| [`.cursor/rules/contract-first.mdc`](.cursor/rules/contract-first.mdc) | 예 | 규격 SSOT. 네 세션 모두 |
| [`.cursor/rules/architect-session.mdc`](.cursor/rules/architect-session.mdc) | 아니오 | 규격 파일을 고칠 때 |
| [`.cursor/rules/backend-session.mdc`](.cursor/rules/backend-session.mdc) | 아니오 | 백엔드 파일을 고칠 때 |
| [`.cursor/rules/frontend-session.mdc`](.cursor/rules/frontend-session.mdc) | 아니오 | 프론트 파일을 고칠 때 |
| [`.cursor/rules/qa-session.mdc`](.cursor/rules/qa-session.mdc) | 아니오 | `tests/qa/`를 고칠 때 |

세션을 열 때 시스템 프롬프트에 자기 역할 블록만 붙입니다.

### 아키텍트 세션 붙여넣기

```
이 세션은 아키텍트다. 수정 허용: shared/, TASK.md, .cursor/rules/.
금지: src/, web/, services/, package.json, tsconfig.json, pyproject.toml.
HTTP 규격은 shared/types.ts 와 shared/openapi.yaml 이다. ROS 필드는
ros2/rokey_p2_interfaces 와 tests/test_ros_interfaces.py 이다. 구현을 대신
치지 마라. 없는 필드를 규격에 몰래 넣지 마라. Foxglove 경로를 HTTP 에 올리지 마라.
```

### 백엔드 세션 붙여넣기

```
이 세션은 백엔드 전용이다. 수정 허용: src/rokey_p2/, tests/(tests/qa/ 제외), services/.
금지: web/, shared/(규격 변경 금지), tests/qa/, package.json, tsconfig.json, pyproject.toml.
규격은 shared/types.ts 와 shared/openapi.yaml 이다. 없는 필드를 발명하지 마라.
한 단위가 끝나면 단위 테스트와 cURL 예시를 남겨라.
```

### 프론트엔드 세션 붙여넣기

```
이 세션은 프론트엔드 전용이다. 수정 허용: web/frontend/.
금지: src/, tests/, services/, shared/(규격 변경 금지), package.json, tsconfig.json, pyproject.toml.
규격은 shared/types.ts 이다. API 가 붙기 전에는 같은 타입의 Mock 으로 렌더링하라.
없는 필드를 화면에 만들지 마라.
```

### QA 세션 붙여넣기

```
이 세션은 QA 전용이다. 수정 허용: tests/qa/.
금지: src/, web/, services/, shared/, tests/qa/ 밖의 tests/, package.json, tsconfig.json, pyproject.toml.
규격은 shared/types.ts 와 shared/openapi.yaml 이다. 규격을 어기는 테스트를 추가하라.
구현을 고쳐 테스트를 통과시키지 마라. 실기·live API 에 연결하지 마라.
```

---

# TASK — 웹으로 완벽한 실습

총괄 소프트웨어 아키텍트 보드. **코드를 여기서 고치지 않습니다.**
구현은 이 표의 담당이 각자 PR 로 합니다. 데이터 계약 정본은
[`docs/contracts/web-practice.md`](docs/contracts/web-practice.md) 입니다.

시연 도달선(임재범 09-08 오후)은
[잡기 실습 계획](docs/planning/grasp-practice-plan-2026-09-08.md) §4 가 정본입니다.
이 파일은 그 도달선을 **소프트웨어 태스크로 쪼갠 것**만 담습니다. 숫자는
여기서 짓지 않습니다.

## 0. 식구 넷 — 태스크 소유

호칭과 「맡은 것」은 [`AGENTS.md`](AGENTS.md) 표를 복사합니다. 새 별명을
만들지 않습니다.

| 사람 | 이 보드에서 닫는 것 |
| --- | --- |
| 임재범 | 결정·머지·태그·비전 트랙 A. 안전선 1회 파지의 **티어 3·4 승인**. 계약 문항의 전결 여부 |
| 한현준 | 그랩 기하 · `robot_control_node` · DSR/RG2. 호스트 worker · `workspace_bounds_mm` 실측 기입(Git 아님) |
| 박성은 | 데이터셋 · MANIFEST. 1단계 클릭-파지 **임계 경로 밖**. 2단계(놓을 자리·클래스 안정)에 합류 |
| 이원호 | PM · QA · 발표. 웹 실습 통과 시나리오(클릭 한 번 → 집힘 → 정지 → 다시 고름)와 시연 10분 스크립트 |

에이전트 세션은 사람이 아닙니다. 구현 PR 의 작성자일 뿐입니다.

| 세션 | 이 보드에서 하는 일 |
| --- | --- |
| 커서(Grok) | 1단계 소프트웨어 사슬. 09-09 부터 **작전 겸임**(현황판·레슨런·지시문 창). 붙여넣기: [T-REACH 배포](docs/planning/operation-window-2026-09-09-t-reach.md) |
| 마스터(클로드N) | 이미지 재빌드 · colcon · worker 기동 · 실기 로그. 티어 3 |
| 개발(클로드) | 1단계 머지 뒤 후속 PR(진행 UI 잡기만, compose `task-worker` 후보) |

## 1. 목표와 단계 경계

**목표.** 웹만으로 실습이 끝난다. 사람이 좌표를 타이핑하지 않는다.

| 단계 | 운영자가 하는 일 | 시스템이 하는 일 | 상태 |
| --- | --- | --- | --- |
| **1단계 (지금)** | 화면의 검출 상자를 클릭하고 「잡기 시작」 | 그 `detection_id` 로 파지 계획을 세우고 팔이 집는다. **놓지 않는다** | 소프트웨어 [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561) · DTO [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564) · 전선 [#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568). 실기는 T-SAFE · T-REACH |
| **2단계** | (미정) 놓을 자리를 고르거나 YAML 에 둔다 | LIFT 뒤 TRANSFER → RELEASE | **결정 대기** — `place_pose_mm`(큐 46). 계약 문장 금지 |

1단계는 `place_pose_mm: null` 이 계약입니다. 놓을 좌표를 코드나 Git YAML 에
지어 넣는 것이 09-08 사고의 형태입니다.

> [!WARNING]
> **4인 합의 대기** — 「웹 실습 2단계는 놓을 자리까지다」를 계약 문장으로
> 승격하지 않습니다. 큐 46 이 닫히기 전에는 태스크 T-PLACE 만 열어 둡니다.

사다리 2~6 · 웹 대화(STT/텍스트) · 실습대 장면(패드/벨트) · 미학습 파지의
실행 순서는
[단계 사다리 실행 계획](docs/planning/ladder-execution-plan.md) 입니다.
프론트·백엔드에 **지금** 붙여 넣는 글은
[사다리 프론트·백 지시문](docs/planning/ladder-fe-be-instructions.md)
입니다 (**창 끝**. FE-3/BE-3 는 `#590` · `#591`). GitHub blob 북마크가
이 파일입니다. 다음 구현 PR 을 열지 않습니다.
검증 포트·코드는 [#588](https://github.com/jaebeom/ROKEY_P2_B2/pull/588),
배선은 [#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591), 배너 한국어는
[#590](https://github.com/jaebeom/ROKEY_P2_B2/pull/590) 로 `main`
(`a5ee0c2`).
09-08 FE-0/BE-0 는 [#576](https://github.com/jaebeom/ROKEY_P2_B2/pull/576) ·
[#577](https://github.com/jaebeom/ROKEY_P2_B2/pull/577) 로 끝났고, 그 본문은
지시문에서 뺐습니다.
이 보드는 **이번 창의 클릭 실습**만 닫습니다. 사다리 티켓을
여기서 착수하지 않습니다. 지시문을 붙여 넣는 사람이 착수합니다.

**지금 붙여넣는 창**은
[더미 채우기 금지 · 배포](docs/planning/freeze-dummy-hold-2026-09-10.md)
(09-10 00:40, §6). 마스터 PC 배포는 그 파일 맨 아래와
[T-REACH 배포 작전](docs/planning/operation-window-2026-09-09-t-reach.md)
이다. IDL 동결 창
[interface-ssot-paste-2026-09-10.md](docs/planning/interface-ssot-paste-2026-09-10.md)
은 유효하고 기능 추가를 다시 열지 않는다.

## 2. 태스크

상태 값: `완료` · `리뷰` · `실기대기` · `막힘` · `미착수` · `결정대기`.

### 2-1. 소프트웨어 사슬 (코드, 로봇 전원 무관)

| ID | 목표 | 담당 | 상태 | 막힘 | DoD |
| --- | --- | --- | --- | --- | --- |
| T-CONTRACT | FE/BE 공유 계약을 모호함 없이 적는다 | 커서(Grok) | 완료(이 커밋) | — | [`docs/contracts/web-practice.md`](docs/contracts/web-practice.md) 에 필드명·타입·널·에러 코드. DB 는 「이 경로에 테이블 없음」을 명시 |
| T-BRIDGE-WIRE | WS·스트림 브릿지 규격을 필드 발명 없이 박는다 | 커서(Grok) | 완료(이 커밋) | — | [`shared/bridge-types.ts`](shared/bridge-types.ts) · [`shared/bridge.schema.json`](shared/bridge.schema.json). 새 HTTP 경로 0. rosbridge/WebRTC/SSE 없음. stale=`robot.link`, 정지는 `POST /api/runtime/stop`. FE 목: [`scripts/mock_telemetry_server.py`](scripts/mock_telemetry_server.py) (`connected`/`stale`/`estop`. `link=ok` 없음) |
| T-CHAIN | 클릭 → PLAN → 잡기 사슬을 코드로 잇는다 | 커서(Grok) | 완료 [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561). [#558](https://github.com/jaebeom/ROKEY_P2_B2/pull/558) 은 Closed not Merged | — | `POST /api/tasks/pick_and_place` 202. 비전 stamp 조회. worker 가 `ExecuteMotionStage`. 프론트 `httpPickAndPlace`. `src/rokey_p2/` 가 `MoveLine` 을 이름하지 않음 |
| T-UI-GRASP | 진행 UI 가 잡기만 단계(PLAN…LIFT·DONE)만 보여 준다 | 커서(Grok) | 완료 [#565](https://github.com/jaebeom/ROKEY_P2_B2/pull/565) | — | `PickPlaceProgress` 가 TRANSFER/RELEASE 를 **1단계 설정에서** 활성 단계로 제시하지 않음. 계약 `RuntimeSnapshot.step` 표와 불일치 0 |
| T-SHARED-ALIGN | OPERATOR 전선을 계약 §2 에 맞춘다 | 커서(Grok) | 완료 [#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568) | — | `PickAndPlaceRequest` 에 `label` 유니온 없음. OpenAPI 성공 `"202"`. `{label}` 본문은 422 |
| T-WORKER-COMPOSE | compose 에 `task-worker` 를 넣을지 | 임재범 결정 후 개발(클로드) | 결정대기 | ADR 0004 결정 2 vs 분할. **드리프트:** `compose.yaml` 에 `task-worker` 서비스는 이미 있음. 파일이 있다고 `MANAGED_WORKER` 를 옮긴 것이 아님 | 결정 전 `MANAGED_WORKER` 는 `vision` 유지. 동결 전 서비스 삭제·승격 없음 |
| T-PRECLOSE | 하강 전에 그리퍼를 목표폭 근처로 좁힌다 | 커서(배경 에이전트 — 두로) | 완료 [#603](https://github.com/jaebeom/ROKEY_P2_B2/pull/603) · [#612](https://github.com/jaebeom/ROKEY_P2_B2/pull/612) · [#613](https://github.com/jaebeom/ROKEY_P2_B2/pull/613) · [#635](https://github.com/jaebeom/ROKEY_P2_B2/pull/635) · 선개방 바닥 [#642](https://github.com/jaebeom/ROKEY_P2_B2/pull/642) | — | `_attempt` 가 APPROACH → **PRE_CLOSE** → DESCEND → GRIP. 목표폭은 설정에서 오고 **Git YAML 에 수치 0** — 없거나 `null` 이면 거절이고 그 테스트가 있다. 미리 닫기 실패가 정상 파지로 바뀌지 않음 |
| T-GRIP-FORCE | 「파지력은 하드웨어에 안 간다」를 코드와 기록이 같이 말하게 한다 | 커서(배경 에이전트 — 두로) | 완료 [#608](https://github.com/jaebeom/ROKEY_P2_B2/pull/608) · 기록 [#605](https://github.com/jaebeom/ROKEY_P2_B2/pull/605) | — | ⓑ 확정(임재범 전결 09-09, [작전 계획 §2](docs/planning/operation-plan-2026-09-04.md))대로 **명령 전달 배제 · 관측 기록용 유지**. 적용된 힘 ≠ 요청한 힘을 테스트가 잠금. 못 읽으면 「미확인」. **3~40 N 거절과 `MAX_BUSY_READS` 는 안 건드림** |
| T-J6-1 | 하강 `amovel` 이 ZYZ 먼 가지로 손목을 돌리지 않게 한다 | 커서(배경 에이전트 — 두로) | 완료 [#646](https://github.com/jaebeom/ROKEY_P2_B2/pull/646) · [#647](https://github.com/jaebeom/ROKEY_P2_B2/pull/647) | — | live `posx` 오일러에 대해 α·γ 짧은 가지. 없으면 tool0 TF 최신. `MoveLine.srv` 불변. #626 SO(3) 쌍둥이와 다름 |
| T-IFACE-INDEX | foxglove 세 서비스 경고를 IDL 재설계로 읽지 않게, 잠긴 계약을 인덱스로 고정한다 | 커서(배경 에이전트 — 아키) | 리뷰 [#662](https://github.com/jaebeom/ROKEY_P2_B2/pull/662) | — | [`system_interfaces.md`](docs/architecture/system_interfaces.md) 가 세 `.srv` 필드를 잠금 테스트와 같게 인용. HTTP 새 경로 0. IDL 창 [`interface-ssot-paste-2026-09-10.md`](docs/planning/interface-ssot-paste-2026-09-10.md) |
| T-IFACE-DUMMY | 모듈 실/더미를 갈라 동결 전 「채우기」를 잠근다 | 커서(배경 에이전트 — 아키) | 리뷰 [#662](https://github.com/jaebeom/ROKEY_P2_B2/pull/662) | — | [`system_interfaces.md`](docs/architecture/system_interfaces.md) §6. 시급은 T-REBUILD. 스켈레톤(`robot.Dockerfile`·`tcp_handeye` unwired)·fake composition·overview 드리프트를 구현 티켓으로 승격하지 않음. 창 [`freeze-dummy-hold-2026-09-10.md`](docs/planning/freeze-dummy-hold-2026-09-10.md) |
| T-IFACE-FREEZE | `.srv` 를 바꾸는 열린 PR 을 머지하지 않는다 | 커서(배경 에이전트 — 머전) | 미착수 | T-IFACE-INDEX | `ros2/rokey_p2_interfaces/**` diff 있는 열린 PR 표. 0건이면 검색 ref |
| T-IFACE-OVERLAY | foxglove_bridge 셸에 `rokey_p2_interfaces` 오버레이를 빌드·source | 마스터(클로드N) | 실기대기 | T-IFACE-INDEX · 마스터 PC | `Failed to add service` 0건 로그 원문. 경로 `mv` 없음. IDL 소스 무변경 |

T-CHAIN 의 빈칸·감사는
[`docs/planning/web-click-grasp-step1.md`](docs/planning/web-click-grasp-step1.md) 입니다.

### 2-2. 실기 기동 (저장소에 숫자를 넣지 않음)

값이 없으면 **거절이 정답**입니다. Git 의 `config/pick_and_place.yaml` 에
실측값을 채우지 않습니다.

| ID | 목표 | 담당 | 상태 | 막힘 | DoD |
| --- | --- | --- | --- | --- | --- |
| T-OVERLAY | 클릭 창과 잡기 속도를 로컬에만 기입 | 한현준(값) · 마스터(클로드N)(파일) | 실기대기 | 실기 창. 코드 사슬은 [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561) | `ROKEY_DETECTION_TTL_SECONDS` 가 비어 있지 않음. `config/local/pick_and_place.local.yaml` 에 `speed_ratio` · `accel_ratio` · `grip_force_n` 이 `null` 이 아님. **세 값의 수치는 이 보드에 적지 않음** |
| T-BOUNDS | `workspace_bounds_mm` 실측 기입 | 한현준 | 실기대기 | 실기 창 | 노드 `move_line` 이 작업공간 거절로 전 명령을 막지 않음. 값은 Git 이 아니라 로컬 |
| T-REBUILD | 도는 컨테이너가 새 소스를 품게 한다 | 마스터(클로드N) | **막힘 (배포)** | 구울 커밋 `eabc854` (`#659`, 아래 `#660` `#656` `#642`…). [이번 창](docs/planning/freeze-dummy-hold-2026-09-10.md) · [T-REACH 배포](docs/planning/operation-window-2026-09-09-t-reach.md) | web-api · vision 재빌드. 레슨런 0907 §8 — 소스만 바꿔서는 안 바뀜. `up -d` 금지(런북 5-16) |
| T-COLCON | 호스트에 워커·로봇 노드 | 마스터(클로드N) · 한현준 | **막힘 (배포)** | T-REBUILD 와 같은 창 | `rokey_p2_task`(#642) + `rokey_p2_robot`(#646·#647). `ros2 run rokey_p2_task pick_and_place_worker` 와 `robot_control_node` 가 그 커밋 이후 기동 |
| T-GRIPPER | 그리퍼 판정 여유 · `/onrobot/status` 벤더 패치 | 한현준 | 막힘 | 큐 47 | `width_tolerance_m` 와 `grip_force_n` 이 로컬에 있음. **빈 손 LIFT 판정은 B4 와 섞지 않음** |

### 2-3. 안전선 → 도달선 (티어 3)

[잡기 실습 계획](docs/planning/grasp-practice-plan-2026-09-08.md) §4.
안전선은 목표가 아니라 **한 번**의 관문입니다.

| ID | 목표 | 담당 | 상태 | 막힘 | DoD |
| --- | --- | --- | --- | --- | --- |
| T-SAFE | 사람이 준 좌표로 한 번 집는다 | 임재범(승인·입회) · 한현준(실행) | **오전 R1~R4 실패. 저녁 실습 4/4 — Git 밖 스크립트** | 장착 21 mm 는 이 PC URDF([#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641) 기록). 수직 접근·선개방 +12 mm 는 [#642](https://github.com/jaebeom/ROKEY_P2_B2/pull/642) 로 `main` — **도는 스택 재빌드 전엔 옛 동작**. 웹 클릭이 아님 | 팔이 그 자리로 가고, 그 부위에서 닫히고, 드는 동안 놓치지 않음. 성공률·다른 물체는 **확인하지 않음**. 오전 `bit1_grip_detected` 1 표본 0건. 저녁 4/4 를 제품 성공으로 읽지 않음([0909](docs/lessons/0909.md) §13) |
| T-REACH | 웹 클릭으로 집는다 | 임재범(입회) · 마스터(클로드N)(로그) · 이원호(시나리오) | 실기대기 | **T-REBUILD · T-COLCON** (코드 #642·#644·#646·#647 은 `main`). T-SAFE R1~R4 는 Git 밖 실습 — 제품 경로와 섞지 않음([0909](docs/lessons/0909.md) §13·§26) | 클릭 한 번 → 202 `task_id` → WS `runtime.step` 이 LIFT(4) 뒤 DONE 보고. 물체는 손에 남음. 다음 클릭은 409 `pnp_busy` 가 계약 |
| T-STOP | 잡은 뒤 런타임을 대기로 되돌린다 | 이원호(QA) · 운영자 | 실기대기 | T-REACH | `POST /api/runtime/stop` 후 관측 `runtime.status=idle`. **보낸 200 만으로 섰다고 말하지 않음**(ADR 0005) |
| T-QA | 웹 실습 스크립트(발표 10분) | 이원호 | 미착수 | T-REACH 1회 성공 로그 | 시나리오: 토큰 → 검출 보임 → 클릭 → 잡힘 → 정지 → 다시 고름. E-Stop 복구 15분은 시연 안에 넣지 않음 |

### 2-4. 1단계 밖 — 열기만 한다

| ID | 목표 | 담당 | 상태 | 메모 |
| --- | --- | --- | --- | --- |
| T-PLACE | `place_pose_mm` | 임재범 | 결정대기 | 큐 46. 09-08 `[350, -100, 50]` 은 후보지이지 결정이 아님 |
| T-IDLE-AFTER-GRASP | 잡기만 성공 뒤 런타임을 idle 로 내릴지 | 임재범 | 결정대기 | 지금은 RUNNING 유지(물체를 들고 있음). 내리면 다음 클릭이 열린 채로 물체를 든다 |
| T-DATASET | 클릭 실습용 클래스 안정 | 박성은 | 미착수 | 1단계 구동과 독립. 검출이 안 보이면 T-REACH 가 실패로 보이지만 원인은 데이터셋 |

## 3. 의존 순서

```
T-CONTRACT ─┐
T-CHAIN ────┴─ 머지 ─ T-REBUILD ─┬─ T-COLCON ─┐
                                 T-OVERLAY ─┤
                                 T-BOUNDS  ─┴─ T-SAFE(1회) ─ T-REACH ─ T-STOP ─ T-QA
T-UI-GRASP (머지 뒤, 실기와 병렬 가능)
T-PLACE / T-IDLE-AFTER-GRASP / T-WORKER-COMPOSE  (결정 전 구현 금지)
```

T-SAFE 없이 T-REACH 를 열지 않습니다. 결정은 「안전선 통과 후 즉시 도달선」이지
「안전선을 건너뛴다」가 아닙니다.

09-09 19:30 창: T-SAFE R1~R4 는 Git 밖 실습으로 실패했다. 제품 경로(웹)의
막힘은 배포(T-REBUILD·T-COLCON)이다. 상세는
[T-REACH 배포 작전](docs/planning/operation-window-2026-09-09-t-reach.md).

## 4. 이 보드가 닫지 않는 것

- 결정 큐 문항의 채택 — [작전 계획 §2-1](docs/planning/operation-plan-2026-09-04.md)
- 레슨런 번호 — 커서(Grok) (작전 겸임, 09-09)
- ADR 본문 개정 — `4인 합의 대기` 블록이 있는 문장
- `#397` ReviewItem 다형성
- 음성 파이프라인 · 공통 allowlist(`home`/`jog`/`stop`/`emergency_stop`) 확장
  — 순서는 [사다리 실행 계획](docs/planning/ladder-execution-plan.md) W2·§5.
  이번 창에 ChatPanel 코드를 열지 않음
