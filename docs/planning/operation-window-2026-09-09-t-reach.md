# 작전 창 — T-REACH 배포 · 웹 클릭 1회 (09-09 19:4x)

> 상태: **지금 붙여넣는 창.** 주간 계획
> [`operation-plan-2026-09-04.md`](operation-plan-2026-09-04.md) 는 이번 창에서
> 고치지 않는다. 이 파일은 **동결(목 09-10 14:00) 전까지의 한 창**만 담는다.
>
> 작성: 커서(Grok) (아키텍트 · **작전 겸임**, 임재범 09-09).
> 시각: 2026-09-09 19:40 KST. `main` 기준 **`ee286fb`**
> ([#647](https://github.com/jaebeom/ROKEY_P2_B2/pull/647)).
> 북마크는 머지 뒤 GitHub blob. 로컬 `main` 이 아니다.
>
> 직전 붙여넣기
> [`web-click-t-reach-instructions.md`](web-click-t-reach-instructions.md)
> (09-09 19:00) 와 이 파일의 19:30 판은 **끝났다.** T-J6-1(#646)·TF 폴백(#647)·
> 자루(#644) 는 `main`. 두로에게 코드를 다시 주지 않는다.
> **작전(클로드) 펜스는 없다** — 받을 세션이 없다. 그 일은 이 파일이 한다.

이번 창의 다음 실습은 **웹 클릭으로 집는 것(T-REACH)** 이다. Git 밖 실습
스크립트로 집은 것을 제품 성공으로 읽지 않는다([레슨런 0909](../lessons/0909.md)
§13). 소스를 맞춰도 도는 스택이 옛것이면 안 바뀐다([레슨런 0907](../lessons/0907.md)
§8).

## 0. 한 줄

코드는 `main` 에 들어왔다. 막힘은 **마스터 PC 재빌드·재기동**이다. 그 뒤에
임재범 입회 웹 클릭 1회. 새 기능 PR 은 이 창에 없다.

## 1. 전황

| 층 | `main` 에 있는 것 | 도는 스택에 없으면 |
| --- | --- | --- |
| web-api | [#642](https://github.com/jaebeom/ROKEY_P2_B2/pull/642) 클릭 창을 TTL 로 씀 | `detection_unknown` (~3 s). **`up -d` 금지** — 런북 5-16 `restart` |
| worker `rokey_p2_task` | #642 수직 접근 · #626 쌍둥이 · #642 선개방 +12 mm 바닥 | 오후와 같은 기울기·얇은 선개방 |
| vision | [#644](https://github.com/jaebeom/ROKEY_P2_B2/pull/644) 얇은 목 자리를 파지점으로 안 고름 | 드라이버 목 허공 |
| `robot_control_node` | [#646](https://github.com/jaebeom/ROKEY_P2_B2/pull/646) ZYZ 짧은 가지 + [#647](https://github.com/jaebeom/ROKEY_P2_B2/pull/647) `posx` 없을 때 tool0 TF | 「빙글빙글 돌면서 내려감」 그대로. 회차 사이 `home` 은 우회이지 고침이 아님 |

열린 PR 하나 — **이번 재빌드에 넣지 않는다.**

| PR | 무엇 | 이번 창 |
| --- | --- | --- |
| [#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641) | T-SAFE 교정 기록 · 그리퍼 임계 YAML · `handeye_check.py` | `test` = ruff format 빨강. 마스터 브랜치. 임계는 재기동마다 로컬 주입으로 산다 |

T-SAFE R1~R4 는 Git 밖 실습이다. 그 실패를 T-REACH 의 코드 막힘으로 읽지 않는다.
보드 §3 「T-SAFE 없이 T-REACH 를 열지 않습니다」의 관문은 **사람이 준 좌표로 한 번
집는 것**이었고, 제품 경로는 웹이다. 이번 창은 배포 뒤 웹 1회다.

**이 창에 없는 것:** `v1.0.0` 태그 · E2E 체크박스 · 큐 56 자가관측 Δz ·
`grasp_z_offset_m` +15 mm · SPARK 원격 푸시 · dialog/OpenAI · 2단계 place(큐 46) ·
큐 55 ⓑ 이동 중 J5.

## 2. 선후

```
main ee286fb (#647)
  └─ 마스터 T-REACH-DEPLOY
        vision 재빌드(#644)
        colcon: rokey_p2_task + rokey_p2_robot
        worker · robot_control_node 재기동
        web-api restart (노드보다 나중 — 런북 5-16)
        preflight · 그리퍼 임계 <=0 이면 로컬 재주입
              │
              ├─ 한현준 T-REACH-HW (TF 발행자 · 첫 PRE_GRASP 손목 · 케이블 육안)
              │
              └─ 임재범 입회 T-REACH 1회 (웹 클릭. 스크립트 아님)
```

#641 format 은 재빌드와 파일이 달라 **병렬로 해도 된다.** 넣지 않아도 T-REACH 는
열린다(임계는 로컬).

## 3. 자리 — 지시문을 쓰는 곳만

| 자리 | 이번 창 | 지시문 |
| --- | --- | --- |
| 마스터(클로드N) | 네 층 재빌드·재기동 · preflight · 입회 로그 | 있음 |
| 한현준 | 현장 한 눈(TF·손목·케이블). 코드 PR 없음 | 있음 |
| 커서(배경 에이전트 — 두로) | 코드 끝. #646·#647 은 `main`. 다음 칸 금지 | 있음(정지) |
| 커서(Grok) | 작전 겸임. 현황판·레슨런·이 파일. `TASK.md` 보드 | **안 씀** (받을 세션이 자기) |
| 임재범 | 입회 1회 · #641 머지는 이 창 뒤 | 펜스 없음(전달자) |
| 개발(클로드) | 없음 | **안 씀** |
| 이원호 | T-QA 는 1회 로그 뒤 | **안 씀** |
| 브릿 · 3D · 머전 · 자문(Gemini) · 작전(클로드) | 없음 | **안 씀** |

## 4. 지시문 — 수신자마다 펜스 하나

펜스 밖은 전달자(임재범)의 말이다. 세션은 **자기 헤더가 붙은 펜스만** 지시로
받는다.

### ▣ 마스터(실습)에게

```
[커서(Grok) → 마스터(클로드N) | 전달: 임재범 | T-REACH-DEPLOY | 09-09 19:40]

목표
  도는 스택을 origin/main `ee286fb`(#647) 에 맞춘 뒤, 임재범 입회 웹 클릭 1회를
  거절 코드 또는 LIFT 원문으로 남긴다. 스크립트로 대신 집지 않는다.

시작 선언
  whoami; hostname; git -C ~/ROKEY_P2_B2 log --oneline -1
  ros2 node list; docker ps
  작업트리는 main 고정. 남이 띄운 같은 이름 노드가 있으면 임재범에게 한 줄 보고
  하고 이 티켓을 멈추다.

지금 할 일 (0907 §8 — 소스 ≠ 도는 것)
  1. git fetch origin && git log --oneline origin/main -5
     `ee286fb` #647 이 보여야 한다. `38b385b` #646 · `0cd927e` #644 · `1c7d4db` #642 도.
  2. 네 층. 런북 절차. 전면 「새 출발」 금지.
     - vision: docker compose build vision  (PRE/POST HEAD 가 같아야 함, 런북 §3)
       #644 가 여기다.
     - 호스트 colcon: rokey_p2_task (워커) + rokey_p2_robot (노드)
       플래그 없이. --merge-install / --symlink-install 금지(마스터PC I-27).
     - worker 재기동: ros2 run rokey_p2_task pick_and_place_worker
       #642 수직 접근 · 선개방 바닥이 여기다.
     - robot_control_node 재기동 뒤 web-api 는 restart
       (런북 5-16. up -d 금지. #646·#647 ZYZ 와 #642 레지스트리가 여기다.)
  3. scripts/preflight.sh. 고아 0. robot_state_publisher 이름 중복 0.
     pkill -f 금지.
  4. 그리퍼: ros2 param get /robot_control_node gripper_empty_hand_width_m
     와 gripper_grip_margin_m. 하나라도 <=0 이면 선개방 전부 거절.
     재기동 뒤에 다시 읽는다. Git 기록에 숫자를 올리지 말고 「주입됨/0」만.
     #641 YAML 은 이번 재빌드에 넣지 않는다(ruff 빨강 · 마스터 브랜치).

입회 (임재범이 자리에 있을 때)
  - 웹 origin 하나. 조회 토큰은 그 탭 sessionStorage. 운영자 토큰을 조회칸에 넣지 않음.
  - 카메라 칸 검출 0이면 클릭하지 않음.
  - 상자 클릭 후 바로 「잡기 시작」. practice-tools-0909 · handle_grasp.py 금지.
  - 회차 사이 home. PYTHONUNBUFFERED=1.
  - 실패는 last_error / 워커·web-api 로그의 코드 한 줄.
    detection_unknown · 그리퍼 거절 · grip_detected=0 · 모션 거부를 섞어 쓰지 않음.
  - 기록은 inbox/주제/마스터PC-작업기록/ 과 그 README 형식. $HOME 에 e1-*.log 금지.

하지 말 것
  - ROKEY-SPARK 푸시(임재범: 놔둠).
  - 깊이 −4 mm · grasp_z_offset_m +15 · 큐 56.
  - 텍스트/OpenAI. dialog 미배선(#638).
  - 남의 브랜치 docs/tsafe-handeye-0909 에 푸시. ruff 는 그 브랜치 소유자가
    자기 트리에서만(재빌드 뒤 시간이 남을 때).

보고
  한 줄: 네 층 기동 시각, param 두 줄 0 여부, preflight 통과,
  클릭 1회의 거절 코드 또는 LIFT.
```

### ▣ 한현준에게

```
[커서(Grok) → 한현준 | 전달: 임재범 | T-REACH-HW | 09-09 19:40]

목표
  재빌드 뒤 웹 클릭 1회가 TF·손목·케이블 때문에 죽지 않게 현장만 본다.
  코드 PR 은 없다. T-J6-1 은 #646·#647 으로 main.

할 일
  1. robot_state_publisher 가 읽는 URDF 가 이 PC 설치본인지. 고아 발행자가
     있으면 보정은 종이뿐이다.
  2. 마스터가 robot_control_node 를 재기동한 뒤 첫 PRE_GRASP.
     손목이 한 방향으로 끝까지 돌면 #646·#647 이 아직 안 도는 것이다
     (소스에 있어도 설치본이 옛것). 홈으로 끊고 웹을 반복하지 않음.
  3. 케이블·J6 한계는 육안. 숫자를 Git 에 짓지 않음(T-SAFE §11 7번).

하지 말 것
  - m0609_rg2_integration 원격 푸시.
  - grasp_z_offset_m 에 자루 15 mm.
  - robot_control_node 대수술.
```

### ▣ 두로에게

```
[커서(Grok) → 커서(배경 에이전트 — 두로) | 전달: 임재범 | T-J6-STOP | 09-09 19:40]

이 창에서 코드를 열지 않는다.

- T-J6-1 은 #646 · #647 으로 main. 다시 쓰지 마라.
- 다음 칸(J5 이동 중 · DH · MoveLine.srv 확장)을 스스로 만들지 마라.
```

## 5. 통과 기준

1. `origin/main` `ee286fb` 를 마스터 작업트리가 가리킨다.
2. vision 이미지 · worker · `robot_control_node` · web-api 기동 시각이 그 커밋
   **이후**다. 소스 diff 가 답이고 설치 시각만으로 「배포됨」을 말하지 않는다
   ([레슨런 0909](../lessons/0909.md) §23).
3. preflight 통과. 그리퍼 임계 두 줄이 `<=0` 이 아니다(숫자는 Git 에 안 씀).
4. 웹 클릭 1회: 202 `task_id` 와 거절 코드 또는 LIFT 원문이
   `inbox/주제/마스터PC-작업기록/` 에 있다.

이 넷이 아니면 T-QA 대본을 시작하지 않는다. 태그 `v1.0.0` 은 이 창의 통과가
아니다(큐 31).
