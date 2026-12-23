# #558 후속 — 머지 금지와 클릭 스키마 회귀

> **다음 계획**은 [`web-click-grasp-next.md`](web-click-grasp-next.md) 입니다.
> 이 파일은 `#563` 시점(`4243d1c`)의 보드입니다. 런타임 DTO 는
> [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564) 로, 전선
> (`types.ts` · OpenAPI `"202"`) 은
> [#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568) 로 맞춰졌습니다.

아키텍트 세션이 씁니다. 비즈니스 로직은 없습니다. 시연 도달선은
[잡기 실습 계획](grasp-practice-plan-2026-09-08.md) §4, 1단계 HTTP 정본은
[웹 실습 데이터 계약](../contracts/web-practice.md) 입니다.

**이 글을 쓴 기준.** `origin/main` `4243d1c` (`#562` 머지 커밋).
표는 2026-09-08 21:40 KST 전달. GitHub 재확인 **21:47 KST** (UTC 12:47).
전제가 바뀌면 이 지시문은 폐기합니다([레슨런 0906](../lessons/0906.md) §22).

## 1. 지금 열리지 않는 PR

이 표가 머지 세션의 정본입니다. MERGEABLE 이어도 넣지 않습니다.

| PR | `main` 대비 (21:47 KST) | 이유 |
| --- | --- | --- |
| [#558](https://github.com/jaebeom/ROKEY_P2_B2/pull/558) | **Closed** · not Merged (12:42:34Z, 임재범) | 내용은 [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561). 옛 파일로 다시 넣으면 [#559](https://github.com/jaebeom/ROKEY_P2_B2/pull/559)·[#562](https://github.com/jaebeom/ROKEY_P2_B2/pull/562) 정합이 깨집니다. **완료.** |
| [#554](https://github.com/jaebeom/ROKEY_P2_B2/pull/554) | **Closed** · not Merged (12:44:22Z, 코멘트 cursor 「superseded by #559」) | 옛 `main` `315cce9` QA [`TASK.md`](../../TASK.md). [#559](https://github.com/jaebeom/ROKEY_P2_B2/pull/559) 가 대체. **완료.** |
| [#397](https://github.com/jaebeom/ROKEY_P2_B2/pull/397) | OPEN · CONFLICTING | ADR 0004. 계약 문서라 지시 없이 안 넣습니다. **열어둠.** |

**09-09:** `#397` 은 머지됐다. 위 칸은 09-08 21:47 보드의 원문이다.

클릭 DTO 런타임 수정은 새 PR [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564) (T-BE-SCHEMA, Draft, CI 초록). `shared/types.ts` 의 `label` 유니온은 아직 `main` 에 있습니다.

#558 과 `main` 의 남은 파일은 [`TASK.md`](../../TASK.md),
[`docs/contracts/web-practice.md`](../contracts/web-practice.md)(+4),
[`shared/README.md`](../../shared/README.md) 입니다. `TASK.md` 를 넣으면
[#559](https://github.com/jaebeom/ROKEY_P2_B2/pull/559) 세션 계약과
[`tests/test_shared_http_contract.py`](../../tests/test_shared_http_contract.py) 가
깨지고, README 의 「`types.ts` 를 추가하지 않는다」는
[#562](https://github.com/jaebeom/ROKEY_P2_B2/pull/562) 가 이미 import 하는 전선과
맞섭니다.

클릭 → 잡기 **코드**는 [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561)
(`2527bbe`) 로 들어갔습니다. 남은 일은 **새 브랜치를 `origin/main` 에서** 엽니다.
#558 · #554 브랜치에 이어서 고치지 않습니다.

## 2. `main` 위에 있는 결함

런타임 핸들러 [`src/rokey_p2/api/app.py`](../../src/rokey_p2/api/app.py) 는
`start_operator_grasp(..., detection_id=body.detection_id)` 만 씁니다.
성공은 **202**. 거절 `code` 는 `pnp_unwired` · `detection_unknown` ·
`detection_expired` · `pnp_busy`. 계약 문서 §2 와 같습니다.

어긋나는 층:

| 층 | `4243d1c` 에서 보이는 것 | 1단계 계약 |
| --- | --- | --- |
| Pydantic [`PickAndPlaceRequest`](../../src/rokey_p2/schemas/pick_and_place.py) | `detection_id` **또는** `label` 정확히 하나 | `detection_id` 만. `label` 보내면 **422** |
| 같은 스키마 + 핸들러 | `label` 만 보내면 검증은 통과하고 `detection_id=""` 로 `resolve` → **404** | OPERATOR 경로에 라벨 시작이 없음 |
| [`shared/openapi.yaml`](../../shared/openapi.yaml) | 성공 **200**, 요청 `oneOf` 에 `label` | 성공 **202**, 요청 `{detection_id}` |
| [`shared/types.ts`](../../shared/types.ts) | `{detection_id} \| {label}` | `{detection_id}` |
| [`tests/test_pick_and_place_api.py`](../../tests/test_pick_and_place_api.py) | `test_request_accepts_label_only` 통과 | 그 본문은 422 여야 함 |
| [`tests/test_shared_http_contract.py`](../../tests/test_shared_http_contract.py) | `PickAndPlaceRequest` 본문에 `label` 문자열을 **요구** | 그 고정이 계약을 반대로 잠금 |
| 프론트 [`web/frontend/lib/pickPlace.ts`](../../web/frontend/lib/pickPlace.ts) | 주석이 `types.ts` 를 계약으로 읽고, 404·503 을 한 문장으로 묶음 | 정본은 계약 문서. `code` 로 분기 |

`label` 만으로 이 OPERATOR 라우트에 들어오면 승인 큐를 건너뛰는 경로입니다.
지금은 404 로 죽지만, 스키마가 그 본문을 **합법으로 표시**합니다. 핸들러가
라벨을 쓰기 시작하면 리뷰 우회가 됩니다. 도메인 `PickTarget.label` 과
자동 소진 경로는 이 티켓이 **아닙니다.**

프론트 진행 UI(잡기만 칸)와 409 두 `code` 가름은 #561 에 없습니다.

실기(이미지·워커·오버레이·안전선 1회)는 소프트웨어 PR 이 아닙니다.
숫자는 여기서 짓지 않습니다.

## 3. 경로 잠금

`main` [`TASK.md`](../../TASK.md) 의 세션 격리(아키텍트=`shared/`·`TASK.md`,
백엔드=`src/`·`tests/`(`tests/qa/` 제외), 프론트=`web/frontend/`,
QA=`tests/qa/`)를 **이 후속에서 뒤집지 않습니다.** 이 PR 은 `TASK.md` 를
고치지 않습니다. [#554](https://github.com/jaebeom/ROKEY_P2_B2/pull/554) 는
§1 표대로 **이미 닫혔습니다.**

| ID | 누가 | 만지는 경로 | 만지지 않음 |
| --- | --- | --- | --- |
| T-MERGE-LOCK | 머지 세션 | GitHub 상태만. #558·#554 Closed. **#397 유지** | 코드, [`TASK.md`](../../TASK.md), ADR 본문 |
| T-SHARED-ALIGN | 아키텍트 | [`shared/types.ts`](../../shared/types.ts), [`shared/openapi.yaml`](../../shared/openapi.yaml), [`tests/test_shared_http_contract.py`](../../tests/test_shared_http_contract.py) | `src/`, `web/frontend/` |
| T-BE-SCHEMA | 백엔드 | [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564) Draft · CI 초록. 두 파일만 | `shared/`, `TASK.md`, `web/frontend/` |
| T-FE-GRASP | 프론트 | [`web/frontend/`](../../web/frontend/) | `shared/`, `src/`, `TASK.md` |
| T-QA-MATRIX | QA | [`tests/qa/`](../../tests/qa/) (기록은 그 아래 또는 `docs/qa/` **신설** — 지금 트리에 `docs/qa/` 없음) | [`TASK.md`](../../TASK.md), 기능 코드 |
| T-MASTER | 마스터(클로드) | 마스터 PC 이미지·colcon·워커 기동 | Git YAML 숫자, 이 저장소에 실측값 커밋 |

T-SHARED-ALIGN 과 T-BE-SCHEMA 는 경로가 안 겹쳐 **병렬**입니다. 둘 다
`origin/main` 에서 새 `cursor/…` 브랜치. #558 브랜치를 베이스로 쓰지 않습니다.

## 4. 선후

1. T-MERGE-LOCK — #558·#554 Closed(not Merged). **잔여는 #397 을 넣지 않는 것.**
2. T-BE-SCHEMA 는 [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564) (Draft). T-SHARED-ALIGN · T-FE-GRASP · T-QA-MATRIX 는 아직 PR 없음.
3. T-MASTER — #564 와 T-SHARED-ALIGN 이 `main` 에 들어간 **뒤**, 그리고
   [잡기 실습 계획](grasp-practice-plan-2026-09-08.md) §4 안전선 1회가
   사람 쪽에서 열린 뒤. 이 문서 PR 만으로는 이미지를 안 바꿉니다.

웹 클릭 실기는 티어 3 입니다. 승인 이름은 임재범입니다.

## 5. 전달 지시문

형식은 [`AGENTS.md`](../../AGENTS.md) 「지시문」입니다. 발신은 작전(클로드)가
아니라 아키텍트 세션(커서(Grok))입니다. **펜스 안만** 해당 수신자의 지시입니다.
제목은 전달자가 스크롤용으로 부르는 이름입니다.

### ▣ 머전에게

```
[커서(Grok) → 머지 세션 | 전달: 임재범 | T-MERGE-LOCK | 09-08 21:47]

목표
잠금 셋 중 닫기는 끝났다. 남은 금지: #397 을 지시 없이 넣지 않는다. #558·#554 를 다시 열지 않는다.

현황 (21:47 KST, origin/main 4243d1c)
- #558 Closed not Merged (12:42:34Z)
- #554 Closed not Merged (12:44:22Z, superseded by #559)
- #397 Open CONFLICTING — ADR 0004, 지시 대기
- #564 T-BE-SCHEMA Draft · MERGEABLE · CI 4잡 초록. 이 잠금의 대상이 아니다. Draft 를 이 세션이 ready 로 바꾸지 않는다.
- #563 문서 PR 은 사람이 ready 로 바꿨다. 이 세션이 draft 로 되돌리지 않는다.

제약
- #397 squash/rebase/부분 머지 없음.
- TASK.md · ADR 0004 본문을 이 티켓에서 고치지 않는다.

DoD
1. #397 이 Open 이고 Merged 가 아니다.
2. #558·#554 가 Closed 이고 Merged 가 아니다.
3. main TASK.md 첫 제목이 「네 세션 계약」이다.

하지 말 것
#397 본문 반영. 닫힌 PR 재오픈. #564 를 Draft 인 채로 머지.
```

### ▣ 아키에게

```
[커서(Grok) → 아키텍트 세션 | 전달: 임재범 | T-SHARED-ALIGN | 09-08 21:40]

목표
shared/types.ts 와 shared/openapi.yaml 을 웹 실습 계약 문서 §2 에 맞춘다.
런타임 Pydantic 은 백엔드 T-BE-SCHEMA 몫이다.

제약
- 베이스는 origin/main. #558 브랜치에 이어 쓰지 않는다.
- 만지는 파일: shared/types.ts, shared/openapi.yaml, tests/test_shared_http_contract.py.
- src/, web/frontend/, TASK.md, ros2/, config YAML 숫자 금지.
- PickAndPlaceRequest 에서 label 유니온/oneOf 를 제거한다. chosen_by·좌표 필드를 만들지 않는다.
- 비즈니스 로직(유스케이스·노드·화면) 금지.

입출력
- 입력: docs/contracts/web-practice.md §2, 현재 test_shared_http_contract.py 가 label 문자열을 요구하는 줄.
- 출력: 타입은 { detection_id: string } 하나. OpenAPI 성공 응답 키는 "202". 요청 스키마에 label 키 없음.

DoD
1. test_shared_http_contract.py 가 PickAndPlaceRequest 본문에 label 을 요구하지 않고, 없음을 고정한다.
2. openapi.yaml 의 /api/tasks/pick_and_place 성공 예가 200 이 아니다.
3. pytest tests/test_shared_http_contract.py 초록.
4. 숫자를 YAML 에 채우지 않았다.

하지 말 것
Pydantic 을 이 브랜치에서 같이 고치기(백엔드 경로). #558 의 TASK.md 를 되살리기.
```

### ▣ 백엔에게

```
[커서(Grok) → 백엔드 세션 | 전달: 임재범 | T-BE-SCHEMA | 09-08 21:40]

목표
OPERATOR 클릭 라우트의 HTTP DTO 를 detection_id 만 받게 한다.
label 단독 본문은 404 가 아니라 422 여야 한다.

제약
- 베이스는 origin/main (4243d1c 이후). #558 브랜치에 이어 쓰지 않는다.
- 만지는 파일: src/rokey_p2/schemas/pick_and_place.py, tests/test_pick_and_place_api.py.
  핸들러 시그니처를 바꾸지 않아도 되면 app.py / pick_and_place_http.py 는 그대로 둔다.
- shared/, TASK.md, web/frontend/, docs/contracts/, config 의 speed_ratio·accel_ratio·grip_force_n·place_pose_mm 숫자 금지.
- src/rokey_p2/ 에 MoveLine 이름을 넣지 않는다.
- 도메인 PickTarget.label 과 자동 소진 경로를 이 티켓에서 지우지 않는다.
- compose task-worker 신설 금지.

입출력
- 요청 JSON: {"detection_id": "<sec>.<nanosec>:<index>"} 만. extra=forbid.
- detection_id 누락·빈 문자열·label 키·chosen_by·좌표 → 422.
- 성공 유지: 202 {"task_id": "pick_and_place:" + hex}. ok 필드 없음.
- 거절 code 유지: pnp_unwired 503, detection_unknown 404, detection_expired 409, pnp_busy 409.

DoD
1. PickAndPlaceRequest 에 label 필드가 없다. detection_id 는 min_length=1.
2. test_request_accepts_label_only 가 없거나, 같은 본문이 ValidationError / 422 를 고정한다.
3. POST {"label":"hammer"} 는 404 가 아니다.
4. 기존 detection_id 202·extra 키 422·chosen_by 422 테스트가 살아 있다.
5. pytest tests/test_pick_and_place_api.py 초록. YAML 숫자를 채우지 않았다.

하지 말 것
OpenAPI/types.ts 수정(아키텍트 T-SHARED-ALIGN). 화면. 실기 오버레이 값을 Git 에 넣기.
```

### ▣ 프론에게

```
[커서(Grok) → 프론트엔드 세션 | 전달: 임재범 | T-FE-GRASP | 09-08 21:40]

목표
클릭 시작이 {detection_id} 만 보내고, 거절 code 와 1단계 진행 칸을 운영자가 가릴 수 있게 한다.

제약
- 베이스는 origin/main. #558 브랜치에 이어 쓰지 않는다.
- 만지는 경로: web/frontend/ 만. shared/types.ts 를 고치지 않는다 (아키텍트 T-SHARED-ALIGN).
- 좌표·chosen_by 를 요청에 넣지 않는다. label 로 시작하지 않는다.
- 202 를 집힘으로 표시하지 않는다. 진행은 WS runtime 만.
- 진행 칸을 타이머로 추정하지 않는다.

입출력
- 호출: POST /api/tasks/pick_and_place, 본문 {detection_id}.
- 거절 분기: detection_expired → 지금 상자를 다시 클릭.
  pnp_busy → 정지 후 idle 관측.
  pnp_unwired → 배포/오버레이(팔 문제가 아님).
  detection_unknown → id 를 다시 찍음. 다른 검출로 치환 금지.
  401/503 auth 는 code 가 아니라 auth 필드.
- PickPlaceProgress: 1단계 성공 경로의 현재 칸은 plan…lift 와 done.
  transfer/release 를 「지금 하는 일」로 제시하지 않는다. message === STEPS[step] 유지.

DoD
1. pickPlace.ts 주석이 shared/types.ts 를 정본이라고 쓰지 않는다. 정본은 docs/contracts/web-practice.md.
2. 404 와 503 을 한 문장으로 묶지 않는다. code 를 읽는다.
3. vitest 가 expired 와 busy 를 가른다.
4. 성공 뒤 재클릭이 busy 로 보이는 경로가 있다 (계약이지 버그 표시가 아님).

하지 말 것
shared/ 패키지화. 놓을 자리 UI. 안전선(사람 좌표) 화면을 이 티켓에서 새로 만들기.
```

### ▣ QA에게

```
[커서(Grok) → QA 세션 | 전달: 임재범 | T-QA-MATRIX | 09-08 21:40]

목표
1단계 HTTP 계약 네 code 와 202/422/401 본문 모양이 테스트 행렬에 있는지,
지금 origin/main 기준으로 기록한다.

제약
- TASK.md 를 쓰지 않는다. #554 는 닫힌다. 315cce9 게이트 원문이 필요하면 닫힌 브랜치에서 tests/qa/ 로만 옮긴다.
- 기능 코드(src/, web/frontend/, ros2/) 금지.
- #556 시점의 성공 200 · label 본문을 1단계 계약으로 승격하지 않는다.
- 실기 수치·팔이 집혔다는 주장을 이 티켓에 쓰지 않는다 (티어 3 아님).
- 베이스는 origin/main. #558 트리 게이트를 「머지 전 필수」로 적지 않는다 — 구현은 #561 로 들어갔다.

입출력
- 입력: docs/contracts/web-practice.md §2-5, tests/test_pick_and_place_api.py, 프론트 vitest (있으면).
- 출력: 표. 각 code × HTTP × 본문 필드(ok/code/message vs auth). 빈칸은 「테스트 없음」이지 통과가 아니다.
- #558 을 다시 돌리지 않는다. 게이트는 현 main 과 후속 T-BE-SCHEMA / T-FE-GRASP PR.

DoD
1. TASK.md 가 이 PR 의 files 목록에 없다.
2. 행렬이 label 단독 → 지금 main 은 스키마 통과 후 404 일 수 있음을 결함으로 적는다 (정상으로 적지 않음).
3. 소프트웨어 시나리오: 토큰 → 검출 보임 → 클릭 → 202 → WS lift→done(running) → 재클릭 409 pnp_busy → stop → idle. 팔 문장 없음.

하지 말 것
main 315cce9 보드를 TASK.md 에 다시 쓰기. 기억으로 TTL·force 숫자를 채우기.
```

### ▣ 맥마클에게

```
[커서(Grok) → 마스터(클로드) | 전달: 임재범 | T-MASTER | 09-08 21:40]

목표
T-BE-SCHEMA 와 프론트 PR 이 main 에 들어간 뒤, 돌고 있는 이미지가 그 소스를 담게 한다.
워커 프로세스를 띄운다. Git 에 숫자를 넣지 않는다.

제약
- 이 문서 PR 만으로는 재빌드하지 않는다 (이미지에 들어갈 클릭 스키마가 아직 후속임).
- 시작 선언: whoami; hostname; git -C ~/ROKEY_P2_B2 log --oneline -1. 작업 기록 첫 표에 호스트·사람·세션 이름.
- 만지기 전 ros2 node list 와 docker ps. 같은 이름 노드가 있으면 띄우지 않고 한 줄 보고.
- 마스터 작업트리는 main 고정. PR 시험은 git worktree add.
- speed_ratio · accel_ratio · grip_force_n · workspace_bounds_mm · TTL 숫자는 한현준 로컬 오버레이.
  값이 없으면 거절이 정답이다. 저장소 YAML 을 채우지 않는다.
- compose 에 task-worker 서비스를 이 티켓에서 추가하지 않는다.
- 웹 클릭 실기는 티어 3. 임재범 승인 전에 팔로 집을 시도하지 않는다.
- 안전선(사람 좌표 1회)과 도달선(웹 클릭)은 잡기 실습 계획 §4. 안전선이 안 열렸으면 웹 클릭을 시작하지 않는다.

입출력
- 재빌드 대상: web-api (ExecuteMotionStage.srv 포함), frontend, vision (90장 캐시).
  레슨런 0907 §8 — 소스만 바꿔서는 돌고 있는 컨테이너가 안 바뀐다.
- colcon: rokey_p2_interfaces + rokey_p2_task + vision.
- 호스트: ros2 run rokey_p2_task pick_and_place_worker
- 기록: inbox/주제/마스터PC-작업기록/ 형식. 실패는 실패한 채로. ROS_DOMAIN_ID 와 커밋 해시.

DoD
1. docker 이미지가 후속 머지 커밋을 담는다 (inspect / 빌드 로그 원문).
2. worker 프로세스가 떠 있거나, 못 띄운 이유가 원문으로 있다.
3. Git diff 에 실측 숫자·내부 IP 가 없다.

하지 말 것
#558 브랜치를 마스터 작업트리에 체크아웃. 기억으로 오버레이 값을 쓰기.
```

## 6. 이 문서가 안 하는 것

- [#397](https://github.com/jaebeom/ROKEY_P2_B2/pull/397) ADR 0004 본문 반영 (지시 대기).
- T-SHARED-ALIGN · T-FE-GRASP · T-QA-MATRIX 구현 (아직 PR 없음).
- #554 게이트 표의 `tests/qa/` 이관 (QA 가 필요하면 닫힌 브랜치에서).
- `place_pose_mm` 큐 46, compose `task-worker`, 잡기 뒤 idle 전환.
- YAML 숫자 발명.
