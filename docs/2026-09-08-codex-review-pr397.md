# PR #397 — 개정 문안 준비 완료 · 반영/검증 및 보류 해제 승인 요청

결정: 임재범(2026-09-08) — PR #397 패치·문서를 반영하고 main 충돌(DIRTY)을 해소하라는 지시.
검토 기준: main `82174539f228d57e9b4b00b59e67ff2bf1309f7e`, PR head(당시) `a58c97ddaa37799600f05510e172ff6a143751e8`.

> [!NOTE]
> **§1~§6 은 2026-09-08 준비 판정의 원문이고 문장을 고치지 않았습니다.** 그래서 바로 아래
> 「아직 수행하지 않았습니다」와 §5 의 실행 가이드는 **작성 시점의 사실**입니다. 실제 반영과
> 그 결과는 **§7 에 따로** 적었습니다 — 준비 판정과 실행 결과를 한 절에 섞으면 어느 쪽이
> 언제의 사실인지 다음 사람이 가릴 수 없습니다.

**문안의 결론: 1·2·3은 본문으로 확정하고, 4는 `4인 합의 대기` 경고 블록과 별도 리서치 PR로 분리합니다.** 상태 머신은 파지 계약 §4 하나를 정본으로 사용합니다.

이 파일은 팀 공유와 PR 코멘트 게시를 위한 작성본입니다. **GitHub 코멘트 게시, PR 브랜치 수정·push, Draft 변경, 머지는 아직 수행하지 않았습니다.** 아래의 「준비 완료」는 문서와 적용 패치에 대한 판정이며, 현재 PR이 바로 머지 가능하다는 뜻이 아닙니다.

## 1. 네 항목 결정 브리핑

| 항목 | 이번 문안에 반영한 결정 | 피드백 반영 |
| --- | --- | --- |
| **1. 시간 임계 재진입 폐지** | 음성→텍스트/의도 확인→사람 OK→최초 PLAN. 기존 §4-3의 승인 대기용 경과 시간 임계를 삭제합니다. 후보 신선도·시계원·telemetry·안전 검사는 유지합니다 | jaebeom의 순서·폐지 결정, pcpcsm2·TGS10218의 동의를 반영했습니다. barlide의 이동 대상용 재관측 조건은 정지 대상 계약과 구분했습니다 |
| **2. TF 규칙** | 매 PLAN 직후 후보별 `header.stamp` 시각으로 1회 변환합니다. `Time(0)`·최신 TF fallback 금지, 영 stamp는 조회 전 거부, 해당 TF가 없으면 실패합니다 | jaebeom·TGS10218의 시각 일치 원칙과 pcpcsm2의 기존 변환 의미 유지를 반영했습니다. barlide의 요격 시각 pose 재계산은 이동 대상 후속 안건입니다 |
| **3. 재질의와 제한된 재시도** | `RETRACT_FAIL` 후 안전한 관측 자세에 도달하면 `GetGraspCandidates`를 다시 호출합니다. 동일 물체·안전 영역·신선도·TF·실행 가능성을 확인하고, 새 유효 목록의 k번째 후보를 시도합니다. 같은 요청의 재시도에 사람 재승인은 없습니다 | jaebeom의 동일 물체·승인 생략, pcpcsm2의 새 PLAN·유한 반복, TGS10218의 동일성·안전 영역·상한, barlide의 관측 자세 후 재질의를 반영했습니다 |
| **4. 승인 큐 다형성/포트 변경** | 확정 본문에서 제거하고 **후속 4인 합의 대기** 블록으로 격리했습니다. 단일 창구 방향은 리서치하며, payload·union·DB·`decide()` 분기는 확정하지 않습니다 | jaebeom의 새 PR 분리 결정, pcpcsm2가 제기한 합의 전 본문 삽입 문제, TGS10218의 분리 동의, barlide의 텍스트 의도 기반 지적을 반영했습니다 |

**3번의 숫자는 다음처럼 읽습니다.** N은 최초 시도를 제외한 재시도 횟수이고 `0 ≤ N ≤ 2`입니다. 최초 `k=1`, 재시도 `k=2,3`으로 **총 실행은 최대 3회**입니다. 기존 「시도 예산 N=3」과 새 「재시도 N≤2」를 섞지 않습니다. k번째는 이전 목록이 아니라 **이번 재질의에서 검증을 통과한 품질순 목록**의 순위입니다. 동일성이 불명하거나 안전 영역을 벗어나면 예산이 남아도 중단합니다.

**4번의 핵심 모순도 제거했습니다.** 승인 전에는 비전이 실행되지 않으므로 검출 `detection_id`가 없습니다. 사람은 해석된 텍스트/의도를 확인하고, 물리 인스턴스는 승인 후 PLAN에서 정합니다. 같은 `label`의 망치가 두 개라면 임의 선택하지 않습니다. 이 의미를 확정하는 것과 실제 `ReviewItem`의 자료형을 확정하는 것은 별개입니다.

현재 [AGENTS.md](https://github.com/jaebeom/ROKEY_P2_B2/blob/82174539f228d57e9b4b00b59e67ff2bf1309f7e/AGENTS.md)는 계약의 임재범 전결도 허용하지만, **이번 요청의 4번은 명시된 대로 후속 4인 합의 대기**로 유지합니다.

## 2. 정본과 안전 한계

- **SSOT:** 개정된 파지 계약 §4와 채택된 §9-1~§9-5·§9-7만 적용합니다. §9-6 보류와 다른 절의 초안 지위를 유지합니다. ADR과 계약 §4를 한 변경으로 반영합니다.
- **STANDBY:** pcpcsm2의 「모션 수용 후 미기동 상태와 `STATE_STANDBY(1)`의 구분이 미측정」을 ADR §6-2에 명시했습니다. 당시 보고된 **82~116ms**는 안전 대기값이나 슬롯 해제 기준으로 쓰지 않습니다. 후속 문서가 측정 축·임계 혼합 및 **모션 종료까지 0.40~1.46s**로 구간을 구분해 정정했다는 이력도 함께 남겼습니다. 새 실측을 수행했다는 주장은 없습니다.
- **파지 결과 불명:** 최신 `GripperCommand.srv`의 `grip_detected=false`는 빈 손 확정이 아닙니다. VERIFY 결과 불명을 자동 후퇴·재파지로 연결하지 않도록 계약 §4의 전이와 설명을 맞췄습니다.
- **이동 대상:** barlide는 이동 대상을 전제로 1~3에 조건을 붙였습니다. 이번 문안은 기존 ADR의 정지 대상 범위로 한정했습니다. 따라서 「네 명이 이동 대상까지 같은 규칙으로 무조건 동의했다」고 기록하지 않습니다. 이동 대상까지 이번 PR에서 확정하려면 문안을 다시 합의해야 합니다.

## 3. 산출물과 실제 반영 경로

| 제공 파일 | 실제 사용 |
| --- | --- |
| `docs/adr/0004-grasp-pipeline-and-review-flow.md` | ADR 개정 전문. 기존 `docs/adr/0004-pick-and-place-execution-model.md`의 본문으로 반영 |
| `docs/contracts/grasp_contract.md` | 패치 요약·머리말 추가 문구·§4 전체 교체 문구. 기존 `inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md`에 반영 |
| `docs/2026-09-08-codex-review-pr397.md` | 이 결정 브리핑 및 PR 코멘트 작성본 |
| `pr397-existing-paths.patch` | 위 **기존 두 문서 경로**에 바로 적용하는 unified diff |

요청한 새 경로 두 개는 확인한 main에 없습니다. 이번 PR은 **기존 파일의 내용을 고치고 경로는 유지**합니다. 새 파일명으로 ADR을 하나 더 만들거나 파지 계약 정본을 복제하지 않습니다. 경로 변경이 필요하면 `AGENTS.md`의 이동 PR 규칙에 따라 내용 변경과 분리합니다.

패치는 아래 main 스냅샷을 기준으로 작성했습니다. main에 추가된 **영 stamp의 TF 호출 전 거부**와 **실행 차단 스위치 제안 ⑧**을 보존했습니다. 옛 `MoveLine` 필드 표는 현재 `.srv`와 충돌하므로 현행 파일을 참조하고, posx/ZYZ 책임 차이는 후속 계약 정합화 경고로 남겼습니다. **새 wire 필드를 이번 PR에서 승인하거나 고치지 않습니다.**

## 4. 실제 GitHub 상태와 검증 범위

| 항목 | 조회 결과 |
| --- | --- |
| PR | [#397](https://github.com/jaebeom/ROKEY_P2_B2/pull/397), OPEN, 미머지 |
| 제목 | `do not merge without instruction: ADR 0004 개정 본문` |
| head | `adr-0004-body` @ `a58c97ddaa37799600f05510e172ff6a143751e8` |
| 이번 작성의 main 기준 | `82174539f228d57e9b4b00b59e67ff2bf1309f7e` |
| 공통 조상 | `9cb01e6199438125d833c2cc060e26259fcd9129` |
| Draft | **false** — 입력에 적힌 Draft 상태와 달리 조회 시점에는 해제됨 |
| 충돌 | `mergeable=false`, `mergeable_state=dirty` |
| 기존 CI | head 기준 `test`·`changes` success, `frontend`·`compose-render` skipped. 실행 시작은 2026-09-07 11:55Z 부근 |
| 최신 main과의 결합 검증 | 새 통합 커밋과 새 CI가 필요. 기존 초록은 수정된 문안/최신 main의 증거가 아님 |

**이번에 완료한 검증:** 기존 두 파일 기준 `git apply --check` 통과, 임시 트리에 적용한 결과와 작성본의 일치 확인, 변경 문서의 상대 링크 대상 31건 확인(깨진 링크 0), 충돌 표식 없음, 계약 §0~§3 및 §5 이후 본문 보존 확인. 전체 저장소 CI·코드 테스트·로봇 실기는 실행하지 않았습니다.

**현재 판정은 문안·패치 준비 완료입니다.** 원격 충돌이 해소됐거나 새 CI가 통과했다고 보고하지 않습니다.

## 5. DIRTY 충돌 해소 가이드

PR 작성자 또는 지명된 담당자가 최신 PR 상태를 다시 확인하고 진행합니다. 아래는 **실행 가이드**이며 이번 작성 작업에서 원격에 실행한 명령이 아닙니다.

### 5-1. 원본 보존과 격리 작업트리

기존 작업트리의 변경을 덮어쓰지 않습니다. `origin`이 대상 저장소인지 확인하고, PR head와 main을 fetch한 뒤 별도 작업트리에서 통합합니다.

```bash
git status --short
git remote -v
gh pr view 397 --repo jaebeom/ROKEY_P2_B2 --json headRefName,headRefOid,baseRefName,isDraft,mergeable,mergeStateStatus
git fetch origin main adr-0004-body
git rev-parse origin/main origin/adr-0004-body
git worktree add -b docs/pr397-reconcile ../ROKEY_P2_B2-pr397 origin/adr-0004-body
cd ../ROKEY_P2_B2-pr397
git merge --no-commit --no-ff origin/main
```

충돌로 merge가 멈추면 정상적인 해소 단계로 넘어갑니다. 같은 작업트리·브랜치 이름이 이미 있으면 재사용 여부를 확인하거나 다른 이름을 사용합니다. **남의 작업을 삭제해 자리를 만들지 않습니다.**

### 5-2. 의미를 보존해 두 파일을 해소

```bash
git diff --name-only --diff-filter=U
git diff --cc
```

머지 대상에서 **1~3은 새 문안, 4는 합의 대기**, 파지 계약 §4의 예외·전이는 동일하게 맞춥니다. `ours`/`theirs`로 파일 전체를 선택해 끝내지 않습니다. 특히 영 stamp 거부, 스위치 제안 ⑧, 최신 서비스/관측 계약을 잃지 않았는지 확인합니다.

**조회한 두 SHA가 위 스냅샷과 정확히 같을 때만**, 이 패치로 두 문서를 재구성할 수 있습니다. 패치 파일을 `/tmp/pr397-existing-paths.patch`에 두고 다음을 실행합니다. 이 단계는 main의 두 파일을 작업트리에 놓은 뒤, PR의 합의된 변경과 main 보완을 함께 담은 패치를 적용합니다.

```bash
git restore --source=origin/main --worktree -- docs/adr/0004-pick-and-place-execution-model.md 'inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md'
git apply --check /tmp/pr397-existing-paths.patch
git apply /tmp/pr397-existing-paths.patch
git add -- docs/adr/0004-pick-and-place-execution-model.md 'inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md'
git diff --name-only --diff-filter=U
git diff --cached --check
git diff --cached origin/main --stat
```

**SHA가 다르면 위 `restore`와 패치를 그대로 실행하지 않습니다.** 새 커밋의 두 문서 diff를 대조하고 그 변경을 보존해 해소합니다. `--reject`·충돌 무시·force push로 통과시키지 않습니다. 다른 파일 충돌이 있으면 그 내용을 확인해 별도로 해결하며, 미해결 목록 0을 확인합니다.

### 5-3. 검증·커밋·같은 PR에 push

최신 CI의 기본 검증을 통합 결과에서 실행합니다. 필요한 개발 의존성 설치는 저장소 절차를 따릅니다.

```bash
ruff format --check .
ruff check .
python scripts/ci/check_architecture_invariants.py
python scripts/ci/check_doc_links.py
pytest
git diff --cached origin/main -- docs/adr/0004-pick-and-place-execution-model.md 'inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md'
git commit -m "docs: reconcile ADR 0004 and grasp contract"
git push origin HEAD:adr-0004-body
```

원격 head가 그 사이 바뀌어 push가 거절되면 fetch 후 새 변경을 다시 대조합니다. 히스토리를 강제로 덮어쓰지 않습니다. 이번 통합은 merge 방식이므로 정상 진행에 force push가 필요하지 않습니다.

PR 본문도 정정해야 합니다. 기존 본문의 **「④ 항목 두 종류로 결정」 표·후속 7/8의 확정 표현**을 이 브리핑의 4번과 같이 고쳐, 파일은 제안인데 PR 설명은 확정으로 읽히는 불일치를 없앱니다. PR 본문 편집 시 여러 줄은 파일에 작성해 `gh pr edit 397 --body-file ...`로 전달합니다.

### 5-4. 새 head에서 검사와 리뷰 확인

```bash
gh pr view 397 --repo jaebeom/ROKEY_P2_B2 --json headRefOid,isDraft,mergeable,mergeStateStatus,statusCheckRollup,reviewDecision
gh pr checks 397 --repo jaebeom/ROKEY_P2_B2 --watch
gh pr checks 397 --repo jaebeom/ROKEY_P2_B2 --required
```

모든 요구 검사가 **방금 push한 head와 확인한 main을 결합한 결과**를 대상으로 실행됐는지 봅니다. 문서 전용 변경에서 `frontend`·`compose-render`의 skip은 현행 CI 분류와 일치하는지 확인하고, `test` 실행을 skip이나 검사 0건으로 대신하지 않습니다. main 또는 head가 바뀌면 검토한 조합도 바뀌므로 재통합·재검증합니다.

## 6. 보류 해제 및 Draft 해제 승인 요청 문안

> 임재범님, PR #397의 1~3번은 확정 본문으로 정리하고, 4번 승인 큐 포트 변경은 **후속 4인 합의 대기 제안과 별도 리서치 PR**로 분리한 문안을 준비했습니다. 파지 계약 §4도 같은 규칙으로 맞췄습니다.
>
> 이번 실행 범위는 **정지 대상**, 예산은 **최초 1회 + 재시도 최대 2회**입니다. STANDBY의 미측정 한계와 82~116ms 보고값의 후속 정정도 반영했습니다.
>
> **현재 원격 반영·충돌 해소·새 CI 검증은 아직 완료되지 않았습니다.** 위 문안을 반영한 커밋에서 충돌 0, 필수 검사 통과, 미해결 리뷰와 작성자 보류 사유가 해소된 것을 확인한 뒤 **보류 해제와 리뷰 재개를 승인해 주세요.**
>
> PR이 그때 Draft라면 `gh pr ready 397`을 실행합니다. 조회 시점에는 이미 `isDraft=false`이므로 같은 명령을 반복할 필요는 없습니다. **Draft 해제는 머지 승인이나 실기 실행 승인이 아니며, 실제 머지는 별도 명시 지시를 따릅니다.**

위 조건 확인과 승인 뒤에만, Draft인 경우 다음을 실행합니다.

```bash
gh pr ready 397 --repo jaebeom/ROKEY_P2_B2
```

## 7. 실제 반영 결과 (§1~§6 뒤에 일어난 일)

여기부터가 실행 기록입니다. 위 절들은 손대지 않았습니다.

### 7-1. 먼저 온 세션의 충돌 해소 기록 — 원문 보존

**같은 브랜치에 다른 세션이 먼저 main 을 머지했습니다**(`6547122`, 2026-09-08 23:42 UTC).
그 세션이 같은 경로에 남긴 기록을 지우지 않고 그대로 옮겨 둡니다 — 그 세션이 무엇을 보고
무엇을 못 봤는지가 아래 7-2 를 읽는 전제입니다.

> #### #397 충돌 해소 기록 (기존 경로)
>
> 작성: 커서(배경 에이전트) — 머지. 2026-09-08.
>
> 이 작업 트리에는 `pr397-existing-paths.patch`와
> `docs/adr/0004-grasp-pipeline-and-review-flow.md` ·
> `docs/contracts/grasp_contract.md` 원문이 **없었다.** 저장소의 실제 경로는 아래다.
>
> | 지시문에 적힌 이름 | 이 저장소의 정본 |
> | --- | --- |
> | `docs/adr/0004-grasp-pipeline-and-review-flow.md` | [`docs/adr/0004-pick-and-place-execution-model.md`](adr/0004-pick-and-place-execution-model.md) |
> | `docs/contracts/grasp_contract.md` §4 | [`inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md`](../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md) §4 |
>
> **한 일**
>
> 1. [#605](https://github.com/jaebeom/ROKEY_P2_B2/pull/605)는 이미 `main` `99ca2b3`(2026-09-08 18:13 UTC)에 들어가 있다. 다시 머지하지 않았다.
> 2. `adr-0004-body`에 `origin/main`(`8217453`)을 머지했다. 충돌은 ADR 0004 한 파일뿐이었다.
> 3. ①~⑦ 합의 본문(이 PR)을 살리고, `main`의 ⑧(P&P `move_line_enabled` 스위치)은 끝의 `4인 합의 대기` 블록으로 남겼다.
> 4. `main` 개정 ⑦에서 온 규칙만 본문에 넣었다 — 스탬프 `(0,0)`은 TF 조회 전에 거절, 검증은 TF 버퍼 호출 0건.
>
> 파지 계약 §4 머리말·§4-3 대체 주는 이 브랜치에서 자동 머지됐다. 정본 링크는 위 ADR 파일이다.
>
> **이 PR을 `main`에 넣는 것** — 제목이 「do not merge without instruction」이다. 이 기록은
> **충돌 해소와 Ready**까지다. `main` 머지는 별도 지시가 있을 때 한다.

### 7-2. 그 위에 패치를 얹었다 — 무엇이 달라졌는가

**그 세션에는 패치 파일이 없었고**(위 기록 첫 문장), 그래서 해소가 **①~⑦ 본문 유지**로
끝났습니다. 이 커밋은 그 결과를 지우지 않고 **그 위에** 산출물을 얹었습니다. 두 해소는
같은 문항에 대한 다른 답이 아니라 **입력이 하나 빠진 답과 채워진 답**입니다.

| 대상 | 먼저 온 해소 | 이 커밋 |
| --- | --- | --- |
| ADR 0004 | 504줄. ①~⑦ 블록 유지 | **217줄.** ①~⑦ 은 본문으로 확정, ⑧ 은 그대로 대기 |
| 파지 계약 §4 | 자동 머지 — 옛 §4-3 명령문 아래에 「대체됐다」 주만 붙음 | **§4 전체 교체.** 폐지된 명령문을 남기지 않음 |
| 이 문서 | 26줄 경로 대조 기록 | 산출물 전문 + 그 기록을 §7-1 에 보존 |

**패치 적용은 재구성이 아니라 그대로 옮긴 것입니다.** `git restore --source=origin/main` 으로
두 파일을 패치의 기준 상태로 되돌린 뒤 `git apply` 했고, 결과가 산출물 전문과 **바이트 단위로
같은지** `diff` 로 확인했습니다(차이 0). 기준 SHA 셋이 §4 표와 일치하는 것도 먼저 확인했습니다.

**보존을 따로 확인한 것 둘** — `main` 이 이 브랜치보다 늦게 더한 것들입니다.

- 스탬프 `(0, 0)` 후보의 **TF 조회 전 거절**(개정 ⑦) — ADR §4 표와 계약 §4 규칙 1 에 있음.
- **`move_line_enabled` 스위치 제안 ⑧** — 합의 대기 경고 블록으로 남아 있음.

**합의 대기 표식 수가 ADR 에서 9 → 5 로 줄었습니다.** 줄어든 넷은 **①~⑦ 이 본문으로
확정되면서 미결이 아니게 된 것**이고, 남은 다섯은 ⑧(유지) · ④ 승인 큐 다형성 · 이동 대상
파지 · `MoveLine` wire 계약 정합화 · 머리말의 범위 한 줄입니다. **미결이 조용히 사라진 것은
없습니다.**

> [!NOTE]
> **세는 사람에게.** [`AGENTS.md`](../AGENTS.md) 는 그 표식을 문자열로 `grep` 해 미결 계약
> 문장을 셉니다. **이 문서는 그 표식을 산문으로 인용하므로 계수에 잡힙니다** — §1·§6 과
> §7-1(다른 세션 기록 원문)이 그렇습니다. 미결 항목을 셀 때는 경고 블록의 헤더 줄만
> 세십시오. 이 주의를 문서 밖으로 옮기지 못하는 이유는 인용을 지우면 그 세션이 무엇을
> 결정했는지가 사라지기 때문입니다.

> [!WARNING]
> **번호가 겹칩니다 — ④ 가 두 가지를 가리킵니다.** 이 문서와 개정 ADR 의 **①~④** 는
> 임재범의 **결정 항목 1~4** 이고, `main` 에 있던 **①~⑧** 은 박성은의 **개정 제안 블록**입니다.
> 그래서 옛 **④(결정 4 수치)** 와 새 **④(승인 큐 다형성·포트 변경)** 는 다른 것입니다.
> 개정 ADR 은 옛 번호를 인용할 때 「기존 개정 제안 ⑧」처럼 적어 가르고 있습니다.
> **인용할 때 어느 번호 체계인지 밝히십시오.**

### 7-3. 검증 — 티어 1(문서)

문서 변경이라 로봇·실기 근거는 없고, 저장소 검사만입니다.

```
python3 scripts/ci/check_doc_links.py     → ok: 247 markdown files, no broken links
python3 scripts/ci/check_doc_structure.py → ok: anchors and section order
ruff format --check .                     → 439 files already formatted
ruff check .                              → All checks passed!
python3 scripts/ci/check_architecture_invariants.py → exit 0
pytest                                    → 1547 passed, 2 skipped
```

충돌 표식 0, 미해결 파일 0, `main` 대비 변경 파일은 위 표의 셋뿐입니다.

**확인하지 못한 것.** 실기·로봇·CI 원격 실행은 이 세션이 못 합니다. 원격 필수 검사는
push 뒤 새 head 에서 돕니다 — 이 문서의 초록은 **로컬 실행 결과**입니다.

## 근거

- [jaebeom 항목별 결정](https://github.com/jaebeom/ROKEY_P2_B2/pull/397#issuecomment-5577722735), [pcpcsm2 재시도 의견](https://github.com/jaebeom/ROKEY_P2_B2/pull/397#issuecomment-5582577499), [TGS10218 안전 보완](https://github.com/jaebeom/ROKEY_P2_B2/pull/397#issuecomment-5582622632), [barlide 조건부 의견](https://github.com/jaebeom/ROKEY_P2_B2/pull/397#issuecomment-5582878339).
- [합의 전 포트 계약 본문 삽입 지적](https://github.com/jaebeom/ROKEY_P2_B2/pull/397#issuecomment-5570313245), [STANDBY 미측정 코멘트](https://github.com/jaebeom/ROKEY_P2_B2/pull/397#issuecomment-5570259393).
- [09-08 결정 입력의 측정 정정](https://github.com/jaebeom/ROKEY_P2_B2/blob/82174539f228d57e9b4b00b59e67ff2bf1309f7e/docs/planning/decision-inputs-2026-09-08.md), [검토 기준 main](https://github.com/jaebeom/ROKEY_P2_B2/commit/82174539f228d57e9b4b00b59e67ff2bf1309f7e), [기존 CI 실행](https://github.com/jaebeom/ROKEY_P2_B2/actions/runs/34119076346).
