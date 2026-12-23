# 2026-09-03 16:51 — 미푸시 브랜치 2개 push, `legacy-inspect.json` 정본 판정

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC, Claude Code CLI |
| 작업 시점 `git rev-parse --short HEAD` | `4c81925` |
| ROS | 이 작업에서 ROS를 띄우지 않음 |
| 판정 | **A: 두 브랜치 push 완료. B: 세 판본이 같은 데이터의 원문/마스킹본으로 확인됨 — 내용 충돌 아님** |

### 이 문서의 마스킹

폴더 README의 "개인 홈 경로 → `~/`" 규칙과 이번 작업 내용이 정면으로 부딪힙니다.
**`origin/main` 본이 마스킹본이고 `work/hhj` 본이 원문이라는 것이 이번 판정의
핵심**이라, 원문 쪽을 그대로 붙이면 마스킹한 값을 이 파일에 되살리게 됩니다.

그래서 아래 diff 에서만 원문 쪽 값을 치환했습니다.

| 원문에 있는 것 | 이 문서에서 |
| --- | --- |
| 실제 홈 경로의 사용자명 | `<원문-사용자명>` |
| 실제 호스트명 | `<원문-호스트명>` |

`<lab-user>` / `<lab-host>` 는 **치환이 아니라 `origin/main` 파일에 실제로 들어
있는 문자열**입니다. 그 외 출력은 원문입니다.

---

## 시킨 것 (프롬프트 원문)

````
추가 작업 두 건. 판정 ② 확인과 별개로, 먼저 해도 된다.

## A. 원격에 없는 브랜치 2개 (유실 위험)

현황 문서 §4 에 따르면 이 PC 에만 있고 push 되지 않은 브랜치가 둘 남았다.
PC 가 고장나면 그대로 사라진다.

  docs/tutor-briefing-script   BDK   브리핑 대본 526줄
  work/hhj                     barlide   docker/legacy-diff.txt (3.1MB)

둘 다 그대로 push 해라. 내용을 고치거나 정리하지 마라 — 다른 사람 작업이다.
work/hhj 는 .claude/worktrees/hhj 에 worktree 로 붙어 있으니 push 만 하고
worktree 를 떼지 마라.

push 후 PR 은 열지 마라. 소유자가 정할 일이다. 푸시했다는 것만 보고해라.

## B. docker/legacy-inspect.json 정본 판정

현황 문서 §4 가 "로컬본과 main 본의 내용이 다르다" 고 적었다. 어느 쪽이
정본인지 모르는 상태다.

두 파일의 sha256 과 크기, 그리고 diff 의 요약(몇 줄이 다른지, 어떤 키가
다른지)을 보고해라. **어느 쪽을 채택할지 정하지 마라** — 판단 근거만 모아라.
legacy-inspect.json 은 레거시 컨테이너 감사 덤프라 통독 대상이 아니다
(CLAUDE.md). diff 요약만 필요하다.

## 기록

두 건 모두 inbox/주제/마스터PC-작업기록/ 에 그 폴더 README 형식으로 남겨라.
출력 원문을 요약하지 마라.
````

---

## A. 브랜치 2개 push

### push 전 — 손대지 않았음을 확인

```console
$ git log --oneline -2 docs/tutor-briefing-script
907301a docs: 교수 브리핑 노트 커밋
8d3de9e docs: 튜터·타팀 브리핑 대본 7분 분량 추가

$ git log --oneline -1 work/hhj
1761193 docker legacy 생성
```

### push

```console
$ git push origin docs/tutor-briefing-script:docs/tutor-briefing-script
remote:      https://github.com/jaebeom/ROKEY_P2_B2/pull/new/docs/tutor-briefing-script
To github-rokey-p2:jaebeom/ROKEY_P2_B2.git
 * [new branch]      docs/tutor-briefing-script -> docs/tutor-briefing-script

$ git push origin work/hhj:work/hhj
remote:      https://github.com/jaebeom/ROKEY_P2_B2/pull/new/work/hhj
To github-rokey-p2:jaebeom/ROKEY_P2_B2.git
 * [new branch]      work/hhj -> work/hhj
```

`<branch>:<branch>` 형태로 밀어 체크아웃 없이 push 했습니다. rebase·squash·amend
없음, 커밋 해시 그대로입니다.

### push 후 — 원격 해시가 로컬과 같은지

```console
$ git ls-remote --heads origin docs/tutor-briefing-script work/hhj
907301a0fb06d09e17b0feeb2127c8ed3bf0c740	refs/heads/docs/tutor-briefing-script
1761193d36633cf509ecb187a3b08ff40873e335	refs/heads/work/hhj
```

로컬 `907301a` / `1761193` 과 일치합니다.

### worktree 유지 확인

```console
$ git worktree list
/home/rokey/ROKEY_P2_B2                        4c81925 [docs/agents-writing-style]
/home/rokey/ROKEY_P2_B2/.claude/worktrees/hhj  1761193 [work/hhj]
```

`.claude/worktrees/hhj` 그대로 붙어 있습니다. 떼지 않았습니다.

**PR 은 열지 않았습니다.**

> 메인 worktree 가 `docs/agents-writing-style` 로 되어 있는 것은 이 작업이 아니라
> **같은 시간대에 이 저장소에서 돌던 다른 Claude Code 세션**이 브랜치를 만든
> 결과입니다. 이 작업은 브랜치를 체크아웃하지 않았습니다.

---

## B. `docker/legacy-inspect.json` 정본 판정

비교 대상이 **둘이 아니라 셋**이었습니다.

| 이름 | 출처 |
| --- | --- |
| `local` | `work/hhj:docker/legacy-inspect.json` (커밋 `1761193`) |
| `main` | `origin/main:docker/legacy-inspect.json` |
| `worktree` | 작업트리에 untracked 로 있던 사본 (16:25 작업 중 scratchpad 로 백업) |

### sha256 · 크기 · 줄수

```console
$ sha256sum inspect-local.json inspect-main.json inspect-worktree.json
1e0a683cd8f9faee81e893988f0c96740b15229d3b309654219e1033f3057cc7  inspect-local.json
196c8f4ead7dcbabacc1b6661d8be29c91192e152d3da480e02065d4ffea3db0  inspect-main.json
1907cc888a507569c094d401a05246c38d69575b66f8077583a8198e0081edda  inspect-worktree.json

$ 크기/줄수
inspect-local          9277 bytes    252 lines
inspect-main           9312 bytes    252 lines
inspect-worktree       9277 bytes    252 lines
```

셋 다 252줄입니다. `main` 만 35바이트 큽니다.

### 다른 줄 수

```console
local vs main: 다른 줄 14개
local vs worktree: 다른 줄 16개
main vs worktree: 다른 줄 28개
```

### diff ① — `local` vs `main`: 마스킹 여부 하나뿐

```console
$ diff inspect-local.json inspect-main.json
39,40c39,40
<                 "/home/<원문-사용자명>/cobot2_ws/src/cobot2/yolo_container:/ros2_ws/src",
<                 "/home/<원문-사용자명>/corecode/yolo_train:/yolo_train",
---
>                 "/home/<lab-user>/cobot2_ws/src/cobot2/yolo_container:/ros2_ws/src",
>                 "/home/<lab-user>/corecode/yolo_train:/yolo_train",
42c42
<                 "/home/<원문-사용자명>/.config/cyclonedds/cyclonedds.xml:/cyclonedds.xml:ro"
---
>                 "/home/<lab-user>/.config/cyclonedds/cyclonedds.xml:/cyclonedds.xml:ro"
140c140
<                 "Source": "/home/<원문-사용자명>/cobot2_ws/src/cobot2/yolo_container",
---
>                 "Source": "/home/<lab-user>/cobot2_ws/src/cobot2/yolo_container",
148c148
<                 "Source": "/home/<원문-사용자명>/corecode/yolo_train",
---
>                 "Source": "/home/<lab-user>/corecode/yolo_train",
164c164
<                 "Source": "/home/<원문-사용자명>/.config/cyclonedds/cyclonedds.xml",
---
>                 "Source": "/home/<lab-user>/.config/cyclonedds/cyclonedds.xml",
172c172
<             "Hostname": "<원문-호스트명>",
---
>             "Hostname": "<lab-host>",
```

**다른 키는 `HostConfig.Binds`, `Mounts[].Source`, `Config.Hostname` 셋뿐이고,
값의 차이는 전부 마스킹 적용 여부입니다.** 컨테이너 설정값(이미지, 커맨드,
환경변수, 네트워크, 디바이스)에는 차이가 없습니다.

### diff ② — `local` vs `worktree`: 배열 순서만

```console
$ diff inspect-local.json inspect-worktree.json
140,147d139
<                 "Source": "/home/<원문-사용자명>/cobot2_ws/src/cobot2/yolo_container",
<                 "Destination": "/ros2_ws/src",
<                 "Mode": "",
<                 "RW": true,
<                 "Propagation": "rprivate"
<             },
<             {
<                 "Type": "bind",
167a160,167
>                 "Propagation": "rprivate"
>             },
>             {
>                 "Type": "bind",
>                 "Source": "/home/<원문-사용자명>/cobot2_ws/src/cobot2/yolo_container",
>                 "Destination": "/ros2_ws/src",
>                 "Mode": "",
>                 "RW": true,
```

`Mounts` 배열에서 같은 항목이 자리만 옮겨간 형태입니다. `docker inspect` 의
`Mounts` 순서는 안정적이지 않습니다.

### 정규화 비교 — 키 정렬 + 배열 정렬 후

```console
정규화 후 local == worktree : True
정규화 후 local == main     : False
local 에 마스킹 적용 후 == main : True
```

마스킹 치환(`/home/<원문-사용자명>` → `/home/<lab-user>`,
`"<원문-호스트명>"` → `"<lab-host>"`)만 적용하면 `local` 이 `main` 과
**바이트 단위로 같아집니다.**

---

## 판정

- 결과: **A 통과 / B 통과 (판단 근거 수집 완료)**
- 무엇을 보고 그렇게 판정했나:
  - A — `git ls-remote` 의 원격 해시가 로컬 커밋 해시와 일치하고,
    `git worktree list` 에 `hhj` 가 그대로 있습니다.
  - B — 정규화 비교에서 `local == worktree` 가 True, 마스킹 적용 후
    `local == main` 이 True 입니다.

### B 의 사실관계

**세 판본은 같은 `docker inspect` 결과물입니다. 내용 충돌이 아닙니다.**

| 관계 | 차이의 성격 |
| --- | --- |
| `work/hhj` ↔ 작업트리 사본 | 없음. `Mounts` 배열 순서만 다름 |
| `work/hhj` ↔ `origin/main` | `origin/main` 이 홈 경로·호스트명을 마스킹한 판본 |

즉 **원문(마스킹 전) 1개와 마스킹본 1개**이며, 어느 쪽이 더 최신이거나 더
정확한 감사 결과인지의 문제가 아닙니다.

**어느 쪽을 채택할지는 정하지 않았습니다.** 지시대로 근거만 모았습니다.

## 다음 사람에게

1. **정본을 고르는 문제가 아니라 "원문을 저장소에 남길 것인가"의 문제입니다.**
   폴더 README 와 `AGENTS.md` 의 데이터 규칙은 개인 홈 경로·호스트명을
   커밋하지 않게 되어 있습니다. `work/hhj` 는 그 규칙 이전에 만들어진
   커밋으로 보입니다. barlide 확인이 필요합니다.

2. **아직 확인 못 한 것 — `docker/legacy-diff.txt` 도 같은 상황인지.**
   3.1MB / 39,990줄이라 이번에 열지 않았습니다(CLAUDE.md: 통독 대상 아님).
   `origin/main` 에는 아예 없는 파일이라 비교 대상 자체가 없습니다.
   마스킹 안 된 경로가 들어 있는지는 `grep` 으로 확인해야 합니다.

3. **`docker/legacy-diff.txt` 는 여전히 작업트리에 untracked 로 있습니다.**
   이번 push 로 `work/hhj` 브랜치에는 올라갔으니 유실 위험은 사라졌습니다.
   작업트리 사본은 정리해도 됩니다.

4. `work/hhj` 와 `docs/tutor-briefing-script` 의 **PR 은 열지 않았습니다.**
   소유자(barlide / BDK)가 정할 일입니다.
