# 1단계 다음 — 배포 · 안전선

아키텍트 세션이 씁니다. 비즈니스 로직은 없습니다. 시연 도달선은
[잡기 실습 계획](grasp-practice-plan-2026-09-08.md) §4, HTTP 정본은
[웹 실습 데이터 계약](../contracts/web-practice.md) 입니다.
직전 보드([#558 후속](web-click-grasp-558-followup.md))는 `#563` 시점의 기록입니다.

**이 글을 쓴 기준.** `origin/main` `1f50bed` (2026-09-08 22:35 KST 확인,
[#567](https://github.com/jaebeom/ROKEY_P2_B2/pull/567) 머지 커밋. 그 직전
[#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568) `6879010` 22:27 KST).
열린 PR 은 [#397](https://github.com/jaebeom/ROKEY_P2_B2/pull/397) 하나
(`OPEN` · `CONFLICTING` · Draft 아님).
전제가 바뀌면 이 지시문은 폐기합니다([레슨런 0906](../lessons/0906.md) §22).

`#567` 본문은 `bd61291` 기준이라 T-SHARED-ALIGN 을 **이번 창**으로 적었습니다.
그 전선은 12초 전에 `#568` 로 들어가 있습니다. **그 표는 폐기**합니다.

## 1. 끝난 소프트웨어

| 티켓 | PR | `main` |
| --- | --- | --- |
| 클릭→잡기 사슬 | [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561) | 있음 |
| T-BE-SCHEMA `detection_id` 만 | [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564) `562292a` | 있음. `{label}` → **422** |
| T-FE-GRASP code·진행 칸 | [#565](https://github.com/jaebeom/ROKEY_P2_B2/pull/565) | 있음. `STAGE_1_KEYS` 가 transfer/release 를 활성 칸에서 뺌 |
| T-QA-MATRIX | [#566](https://github.com/jaebeom/ROKEY_P2_B2/pull/566) | 있음 |
| T-SHARED-ALIGN 전선 | [#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568) `6879010` | 있음. `PickAndPlaceRequest` `{detection_id}` 만. OpenAPI 성공 `"202"` |
| 계획 문서 | [#563](https://github.com/jaebeom/ROKEY_P2_B2/pull/563) · [#567](https://github.com/jaebeom/ROKEY_P2_B2/pull/567) | 있음. `#567` 의 「전선 대기」표는 위 한 줄로 대체 |
| 넣지 않음 | [#558](https://github.com/jaebeom/ROKEY_P2_B2/pull/558) · [#554](https://github.com/jaebeom/ROKEY_P2_B2/pull/554) | Closed, not Merged |

런타임 Pydantic · `types.ts` · OpenAPI · `TASK.md` 한 문장이 계약 §2 와 같습니다.
화면은 `{detection_id}` 만 보냅니다(`detectionStartRequest`).

QA 행렬 기록([`tests/qa/http-pnp-matrix.md`](../../tests/qa/http-pnp-matrix.md) ·
[`tests/qa/README.md`](../../tests/qa/README.md))은 아직 OpenAPI `"200"` ·
`types.ts` `{label}` 유니온을 **현행**처럼 적습니다. 코드는 아닙니다. 한 줄
정정은 QA 세션 경로입니다.

## 2. 열지 않는 PR

| PR | 상태 | 처리 |
| --- | --- | --- |
| [#397](https://github.com/jaebeom/ROKEY_P2_B2/pull/397) | **MERGED** 09-09 00:05 UTC | ADR 0004 개정 본문. T-MERGE-397 끝 |

## 3. 이번 창의 일

소프트웨어 사슬과 OPERATOR 전선은 `main` 에 있습니다. 웹 클릭 실기는 아직
아닙니다. 막는 것은 현장입니다.

| ID | 누가 | 목표 | 만지는 경로 |
| --- | --- | --- | --- |
| T-MASTER | 마스터(클로드) | 돌고 있는 이미지가 `1f50bed` 이후를 담게 한다. worker 기동 | 마스터 PC. Git YAML 숫자 금지 |
| T-SAFE-1 | 한현준 · 임재범 | 안전선 1회 — 웹에서 검출을 보고 사람이 좌표를 넣어 집기 | 실기. 티어 3 |
| T-MERGE-397 | — | `#397` 머지됨 (09-09) | GitHub |
| T-QA-NOTE | QA | 행렬 문서의 OpenAPI `"200"` · `{label}` 유니온 **현행** 서술을 `#568` 에 맞춤 | [`tests/qa/`](../../tests/qa/) 만 |
| T-FE-CHECK | 프론트 | `npx tsc --noEmit` · `npm test`. 화면이 `label` 로 시작하지 않는지 | [`web/frontend/`](../../web/frontend/) 만. 새 기능 없음 |

백엔드·아키텍트는 이번 창에서 **새 기능·새 전선 PR 을 열지 않습니다.** YAML
숫자를 채우지 않습니다. 2단계(놓기)를 시작하지 않습니다.

현장 막힘(숫자는 여기서 안 짓는다):

- Git YAML `speed_ratio` · `accel_ratio` · `grip_force_n` · `workspace_bounds_mm` 가 `null` 이면 거절이 정답. 로컬 오버레이.
- `ROKEY_DETECTION_TTL_SECONDS` 비면 레지스트리 없음.
- worker 는 compose 서비스가 아님. `ros2 run rokey_p2_task pick_and_place_worker`
- 이미지 재빌드([레슨런 0907](../lessons/0907.md) §8). 마스터 PC 현황 문서의 `main` 해시·이미지 id 는 **09-07** 판이다. 오늘 배포 여부는 그 파일이 아니라 마스터(클로드) 시작 선언·`docker inspect` 가 답한다.
- 09-08 17:00 기록: 운반 사슬은 섰고 **계산 파지점 0회**. 패드 z 쓸림. 웹 클릭 전에 안전선이 그 조준을 통과해야 한다.

## 4. 선후

1. T-MERGE-397 — 지금(유지).
2. T-MASTER — `1f50bed` 이후(#564·#565·#566·#568·#567)를 이미지에 굽는다. 전선 머지를 기다릴 것 없다.
3. T-SAFE-1 — 재빌드·오버레이·워커 이후. 임재범 승인. **웹 클릭은 그 다음.**
4. T-QA-NOTE · T-FE-CHECK — 로봇 전원 무관. 현장과 병렬.

## 5. 전달 지시문

형식은 [`AGENTS.md`](../../AGENTS.md) 「지시문」입니다. 발신은 아키텍트 세션(커서(Grok))입니다.
**펜스 안만** 해당 수신자의 지시입니다.

### ▣ 머전에게

```
[커서(Grok) → 머지 세션 | 전달: 임재범 | T-MERGE-397 | 09-08 22:35]

목표
#397 을 지시 없이 넣지 않는다. 닫지도 않는다.

현황 (22:35 KST, origin/main 1f50bed)
- #568 Merged (13:27:59Z) — T-SHARED-ALIGN 끝. 큐에 올릴 전선 PR 없음.
- #567 Merged (13:28:11Z) — 계획 문서. 본문의 「전선 대기」는 폐기.
- #397 Open CONFLICTING — ADR 0004, 지시 대기.
- #558·#554 Closed not Merged.

제약
- #397 squash/rebase/부분 머지 없음. ADR 0004 · 파지 계약 설계를 이 티켓에서 고치지 않는다.
- #558·#554 를 다시 열지 않는다.
- Git YAML 숫자를 넣는 PR 은 머지하지 않는다.

입출력
- 입력: origin/main 1f50bed, gh pr view 397 (OPEN CONFLICTING).
- 출력: #397 Open 유지. 한 줄 보고.

DoD
1. #397 이 Open 이고 Merged 가 아니다.
2. main TASK.md 첫 제목이 「네 세션 계약」이다.

하지 말 것
#397 본문 반영. 닫힌 PR 재오픈.
```

### ▣ 아키에게

```
[커서(Grok) → 아키텍트 세션 | 전달: 임재범 | T-ARCH-HOLD | 09-08 22:35]

목표
전선은 #568 로 닫혔다. 이번 창에서 shared/ 기능 PR 을 열지 않는다.

제약
- 베이스는 origin/main 1f50bed.
- src/, web/frontend/, ros2/, config YAML 숫자, ADR, 파지 계약 금지.
- Detection.msg 의 label 과 TelemetryDetection.label 은 지우지 않는다.

입출력
- 없음. 한 줄 보고: 「대기. 만진 파일 0」. 현황 문서는 이 파일이 정본.

DoD
1. 이 창의 새 PR files 에 shared/types.ts · openapi.yaml 이 없다.
2. #397 을 이 세션이 고치지 않는다.

하지 말 것
label 유니온을 되돌리기. place_pose. compose task-worker. YAML 숫자.
```

### ▣ 백엔에게

```
[커서(Grok) → 백엔드 세션 | 전달: 임재범 | T-BE-HOLD | 09-08 22:35]

목표
이번 창에서 src/ 기능 PR 을 열지 않는다. #564 가 OPERATOR DTO 를 닫았다.

제약
- config/pick_and_place.yaml 의 null 을 숫자로 채우지 않는다.
- src/rokey_p2/ 에 MoveLine 이름을 넣지 않는다.
- compose 에 task-worker 를 추가하지 않는다.
- shared/ · TASK.md · web/frontend/ 금지.

입출력
- 없음. 한 줄 보고: 「대기. 만진 파일 0」.

DoD
1. 이 창의 PR files 에 src/ 가 없다.
2. YAML 숫자가 Git 에 안 들어간다.

하지 말 것
label 필드를 DTO 에 되돌리기. 놓을 자리 발명.
```

### ▣ 프론에게

```
[커서(Grok) → 프론트엔드 세션 | 전달: 임재범 | T-FE-CHECK | 09-08 22:35]

목표
#565 가 클릭 code·1단계 칸을 닫았다. #568 이 types.ts 를 {detection_id} 만으로 좁혔다.
새 화면 기능을 열지 않는다. tsc·vitest 만 확인한다.

현황 (22:35 KST)
- pickPlace.ts 의 detectionStartRequest 는 detection_id 만 반환한다(아키텍트 grep, 소스).
- TelemetryDetection.label 은 관측 필드다. 지우지 않는다.

제약
- web/frontend/ 만. shared/types.ts 를 고치지 않는다.
- label·좌표·chosen_by 로 시작하지 않는다. 202 를 집힘으로 표시하지 않는다.
- 놓을 자리 UI 금지.

입출력
- web/frontend 에서 npx tsc --noEmit 과 npm test.
- 깨지면 PickAndPlaceRequest 유니온의 label 분기를 아직 쓰는 것이다 — 그 분기만 지운다.
- 초록이면 한 줄 「대기. tsc·vitest 초록」.

DoD
1. 새 기능 PR 이 없으면 「대기」한 줄. 확인 PR 을 열면 files 가 web/frontend/ 뿐이다.
2. label 전송 코드 0건.

하지 말 것
shared/ 패키지화. 안전선(사람 좌표) 화면을 이 티켓에서 새로 만들기.
```

### ▣ QA에게

```
[커서(Grok) → QA 세션 | 전달: 임재범 | T-QA-NOTE | 09-08 22:35]

목표
#566 행렬 테스트는 main 에 있다. 기록 두 파일이 아직 OpenAPI "200" 과 types.ts
{label} 유니온을 현행이라고 적는다. #568 이후 그 문장만 고친다.

현황 (22:35 KST, origin/main 1f50bed)
- shared/openapi.yaml /api/tasks/pick_and_place 성공 키 "202".
- shared/types.ts PickAndPlaceRequest = { detection_id: string }.
- tests/qa/http-pnp-matrix.md :10 · :28 과 tests/qa/README.md :9 가 옛 전선.

제약
- tests/qa/ 만. src/ · web/frontend/ · shared/ · TASK.md 금지.
- 실기·집힘 주장 없음.
- {label} → 422 를 404 시절로 되돌리지 않는다.

입출력
- pytest tests/qa/test_http_pnp_matrix.py 초록.
- 행렬·README 에서 OpenAPI 성공을 202, 요청 DTO 를 detection_id 만으로 적는다.

DoD
1. 새 보드를 TASK.md 에 쓰지 않는다.
2. 후속 확인 PR files 가 tests/qa/ 뿐이다.

하지 말 것
#397. 315cce9 보드 부활. YAML 숫자 기억으로 채우기.
```

### ▣ 맥마클에게

```
[커서(Grok) → 마스터(클로드) | 전달: 임재범 | T-MASTER | 09-08 22:35]

목표
main 1f50bed 이후(#564·#565·#566·#568·#567)를 돌고 있는 이미지에 굽고 worker 를 띄운다.
웹 클릭 실기는 안전선 1회 전이다.

제약
- 시작 선언: whoami; hostname; git -C ~/ROKEY_P2_B2 log --oneline -1.
  작업 기록 첫 표에 호스트·사람·세션 이름.
- 만지기 전 ros2 node list 와 docker ps. 같은 이름 노드가 있으면 띄우지 않고 한 줄 보고.
- 마스터 작업트리는 main 고정. PR 시험은 git worktree add.
- speed_ratio · accel_ratio · grip_force_n · workspace_bounds_mm · TTL 숫자는 한현준 로컬 오버레이.
  없으면 거절이 정답. 저장소 YAML 을 채우지 않는다.
- compose 에 task-worker 신설 금지.
- 웹 클릭은 티어 3. 임재범 승인 전 금지.
- 안전선(사람 좌표 1회)이 먼저다. 09-08 17:00 기록: 운반은 섰고 계산 파지점은 0회(패드 z 쓸림).
  그 조준이 안 서면 웹 클릭을 시작하지 않는다.
- docs/operations/master-pc-status.md 마지막 갱신은 09-07 이다. 오늘 이미지 id 를 그 파일에서 복사하지 않는다.

입출력
- 재빌드: web-api (ExecuteMotionStage.srv), frontend (#565), vision (90장 캐시).
  레슨런 0907 §8.
- colcon: rokey_p2_interfaces + rokey_p2_task + vision.
- 호스트: ros2 run rokey_p2_task pick_and_place_worker
- 기록: inbox/주제/마스터PC-작업기록/ 형식. 실패는 실패한 채로. ROS_DOMAIN_ID 와 커밋 해시.

DoD
1. docker inspect / 빌드 로그가 1f50bed 이후를 담는다.
2. worker 가 떠 있거나 못 띄운 이유가 원문에 있다.
3. Git diff 에 실측 숫자·내부 IP 가 없다.

하지 말 것
#558 브랜치 체크아웃. 기억으로 오버레이 값을 쓰기. 안전선 없이 웹 클릭.
```

## 6. 이 문서가 안 하는 것

- [#397](https://github.com/jaebeom/ROKEY_P2_B2/pull/397) ADR 본문.
- `place_pose_mm` 큐 46, compose `task-worker`, 잡기 뒤 idle 전환.
- 패드 z 보정 값을 Git 에 넣기.
- YAML 숫자 발명.
- [`milestones.md`](milestones.md) · [`master-pc-status.md`](../operations/master-pc-status.md) ·
  레슨런 — 소유자가 작전(클로드) · 마스터(클로드N). 후보는 이 PR 본문에만 적는다.
