# 단계 사다리 실행 계획 — 웹이 모든 상황의 창

> 상태: **제안.** 사다리 정의의 SSOT 는
> [프로젝트 제안](project-proposal.md) 이다. 이 문서는 **실행 순서와 웹 표면**만
> 담는다. 새 계약 문장은 본문에 쓰지 않고 `4인 합의 대기` 로만 둔다.
>
> 작성: 커서(Grok) 아키텍트. 지시: 임재범 (09-08, 사다리 + 웹 관제 + 실습대
> 장면 + 미학습 파지).
> 기준 트리: `origin/main` **`a5ee0c2`** ([#590](https://github.com/jaebeom/ROKEY_P2_B2/pull/590)
> FE-3 · [#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591) BE-3 머지.
> `GraspVerifier` 배선·배너 한국어 `main`).
> 마지막 태그 **`v0.8.0`** (`e1c3ffe`). `#397` 은 09-09 에 머지됨.
> 프론·백엔 **지금** 붙여넣기:
> [사다리 프론트·백 지시문](ladder-fe-be-instructions.md) (**창 끝**.
> 다음 구현 PR 없음).

이번 주 실기 창은 [잡기 실습 계획](grasp-practice-plan-2026-09-08.md) §4 와
[1단계 다음](web-click-grasp-next.md) 이 이긴다. **이 문서가 그 창을
건너뛰라고 하지 않는다.** T-SAFE → T-REACH 가 W0 이다.

## 0. 한 줄

운영자는 어느 단계에서도 **웹 한 곳**에서 보고, 시키고, 멈추고, 실패를
승인한다. 클릭·말·텍스트·복구·장면(노란 패드 / 벨트)·미학습 물체는 입력이
다르고, **팔이 움직이는 길은 같다** — allowlist · `DecisionPolicy` /
`VoiceIntentPolicy` · `POST /api/tasks/pick_and_place`. LLM 은 대화와
`DecisionDraft` / `IntentDraft` 만 만든다. 장비를 직접 지시하지 않는다.

## 1. 지금 성립 / 불성립

직접 확인한 것만 적는다. 마스터 PC 이미지가 이 커밋을 담는지는
[현황 문서](../operations/master-pc-status.md) 가 09-07 판이라 **단정하지
않는다.**

| | 성립 | 근거 |
| --- | --- | --- |
| 사다리 비전 | 제안서에 1~6 · 3.5 가 있다 | [프로젝트 제안](project-proposal.md) |
| 웹 클릭 HTTP | `{detection_id}` 만, 성공 **202**, `{label}` **422** | [웹 실습 계약](../contracts/web-practice.md) §2 · `v0.8.0` |
| 클릭 소프트웨어 사슬 | `main` | #561 · #564 · #568 · #572 |
| 빈 파지 결과 칸 (FE-0) | `main` | [#576](https://github.com/jaebeom/ROKEY_P2_B2/pull/576) `GripResultPanel result={null}` |
| 클릭 회귀 잠금 (BE-0) | `main` | [#577](https://github.com/jaebeom/ROKEY_P2_B2/pull/577) 202 `ok` 없음 · 빈 allowlist |
| 그랩 관측 WS (BE-1/FE-1) | `main` | [#581](https://github.com/jaebeom/ROKEY_P2_B2/pull/581) · [#582](https://github.com/jaebeom/ROKEY_P2_B2/pull/582) |
| 대화 HTTP (BE-2/FE-2) | `main` | [#584](https://github.com/jaebeom/ROKEY_P2_B2/pull/584) 기본 503 `dialog_unwired` · [#585](https://github.com/jaebeom/ROKEY_P2_B2/pull/585) |
| LIFT 검증 포트 | `main` | [#588](https://github.com/jaebeom/ROKEY_P2_B2/pull/588) 포트 · [#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591) 배선 · [#590](https://github.com/jaebeom/ROKEY_P2_B2/pull/590) 배너 |
| 후보 재시도 | LIFT **전** 후보를 `attempt_budget` 만큼 순회. 소진 시 승인 큐 | `PickAndPlaceUseCase` |
| 음성 골격 | STT → `IntentDraft` → `VoiceIntentPolicy`. **허용 액션 기본값 빈 집합** → 전부 `needs_review` | [`overview.md`](../architecture/overview.md) · `VoiceIntentPolicy` |
| 컨베이어 명령 | 공통 allowlist 에 **넣지 않음**. estop 이 벨트를 끈다는 설계 | [`web-ros.md`](../architecture/web-ros.md) §8.5 · §9-5 |

| | 불성립 |
| --- | --- |
| 웹에서 클릭해서 집는다 | 09-08 17:00 기록: 운반 사슬 OK, **계산 파지점 0회**(그리퍼 패드 z 쓸림) |
| 대화형 관제 (STT/텍스트 채팅) | HTTP [#584](https://github.com/jaebeom/ROKEY_P2_B2/pull/584) · 화면 전송 [#585](https://github.com/jaebeom/ROKEY_P2_B2/pull/585). 기본 503 `dialog_unwired`. STT/LLM 미연결 |
| 매 동작 후 **비전** 검증 | 포트 [#588](https://github.com/jaebeom/ROKEY_P2_B2/pull/588) · 배선 [#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591). 장면 DTO·open-vocab 없음. 이 창에서 계약하지 않음 |
| 실습대 장면 모델 (패드 vs 벨트, 벨트 on/off) | 없음. 작업공간 숫자는 Git YAML 이 아니라 로컬 오버레이 |
| 미학습 물체 open-vocab 실행 | YOLO26 고정 7클래스. YOLO-World 는 insight 상 **allowlist 를 조용히 넓히면 안 됨** |
| `v1.0.0` | 안 찍는다. 큐 31 실기 A~D 0회 · 웹 클릭 실기 0회 |

제안서의 「10종 × 5회」「지시문 20문장」은 **예** 이지 확정 숫자가 아니다.
완료 조건 숫자는 결정 문항이다.

## 2. 핵심 — 모든 상황을 웹이 가린다

```mermaid
flowchart LR
  OP["운영자"] --> WEB["웹 한 화면"]
  WEB --> CLICK["클릭 → detection_id"]
  WEB --> CHAT["말/텍스트 → IntentDraft"]
  WEB --> SCENE["장면 관측 패드·벨트"]
  WEB --> REV["승인 큐"]
  WEB --> STOP["정지"]
  CLICK --> GATE["정책 게이트"]
  CHAT --> GATE
  GATE --> PNP["pick_and_place"]
  GATE --> REV
  PNP --> WS["WS 관측 step·message"]
  WS --> WEB
```

**대화는 Claude/GPT 의 말투를 빌려도, 로봇 API 를 빌리지 않는다.**
채팅이 `MoveLine` 좌표나 allowlist 밖 명령을 실어 나르면 결함이다.
진행 문장("지금 내려가는 중")은 `RuntimeSnapshot` 을 옮긴 것이고, LLM 이
지어 낸 진행이 아니다.

| 상황 | 운영자가 웹에서 하는 일 | 지금 화면 | 다음 |
| --- | --- | --- | --- |
| 1단계 클릭 파지 | 검출 상자 클릭 → 잡기 시작 | `CameraStream` · `PickPlacePanel` · 진행 칸 | 파지 근거(축·폭·힘·`strategy`)를 **같은 판**에 |
| 2단계 말/텍스트 | 한 스레드에서 지시·확인·상황 | 없음 | `ChatPanel`. STT 와 텍스트가 **같은** `IntentDraft` 경로 |
| 1·2 실패 복구 | 시도 n/예산, 왜 실패, 다음 후보 또는 승인 | `message` 문자열 · `ReviewQueue` | 시도 단위를 칸으로. 비전 검증 결과 |
| 장면 | 패드인지 벨트인지, 벨트가 도는지 | 없음 | 스트림 오버레이 + 관측 배지. **가정이 아님** |
| 미학습 물체 | 제안된 파지를 보고 승인하거나 클릭으로 고름 | 클릭은 OPERATOR 라 큐를 안 탐 | 음성 AUTOMATIC 은 큐. 기하 후보를 보여 줌 |
| 안전 | 정지 · 콕핏 알람 확인 | `RuntimeStopPanel` · `TeachingAlarm` | 유지. 대화가 정지를 우회하지 않음 |

이미 확정된 웹 경계는 그대로다.

- 공통 명령은 `home` / `jog` / `stop` / `emergency_stop` 네 개.
  `conveyor_start` 를 여기 넣지 않는다.
- 자동 모드 중 콕핏 금지. 콕핏 중 웹은 알람 확인 전 명령 금지
  (결정: 임재범 2026-09-07).
- 화면이 마지막으로 **보낸** 명령을 관측처럼 그리지 않는다.
- 장비 명령을 **같은 내용으로 자동 재전송하지 않는다.** 복구는 새 계획
  (다음 후보 · 새 `detection_id` · 승인) 이지 `MoveLine` 재송신이 아니다.

## 3. 사다리 × 웨이브

사다리 번호(1~6)는 제안서를 따른다. 웨이브는 **착수 순서**다.
사용자 지시의 「1·2에서 실패하면 복구」「실습대 장면」「미학습 파지」는
6단계 뒤에 붙이지 않고, 1단계 실기 직후 **병렬 트랙**으로 연다.

```
W0  T-SAFE → T-REACH          이번 창. 이 문서가 시작시키지 않음
     │
     ├─ W1  1단계 닫기         클릭 파지 측정 + 파지 근거를 웹에
     ├─ W4  장면 모델          노란 패드 · 벨트 영역 · 벨트 on/off 관측
     │
     └─ W2  대화 표면          STT/텍스트. place 는 큐 46 이 열기 전 구현 금지
            ├─ W3  복구 핵     비전 검증 + 웹에 시도 단위. 후보 루프는 이미 있음
            └─ W5  미학습      기하 파지 + 승인. open-vocab 은 찾기만
W6  3.5 벨트 요격             튜터 하드웨어 확인 뒤. W4·W3 전제
W7  4·5 핸드오버              안전 계층이 기능. 웹에 손 거리·속도 제한 관측
W8  6 선제                    규칙 저장소 + 자동 실행 허용 범위가 가장 좁음
```

집 / 교육장 분담은 제안서와 같다 — 지능·계약·fake 는 집, 실기 파지·핸드오버는
교육장. 로봇 점유 창을 사다리가 잡아먹지 않게 한다.

### W0 — 이번 창 (이미 보드에 있음)

[TASK.md](../../TASK.md) · [1단계 다음](web-click-grasp-next.md).
안전선 1회(사람 좌표) 없이 웹 클릭 실기를 열지 않는다.

### W1 — 1단계 닫기 (★★★)

고정 세트 → 탐지 → 파지 분석 → pick. **놓지 않는다** (`place_pose_mm: null`
이 1단계 계약).

| 칸 | 집 | 교육장 |
| --- | --- | --- |
| 클릭 → 계획 → 잡기 | 소프트웨어 있음 | T-REACH |
| 파지 근거 로그 | `GraspCandidate.strategy` · `width` · `semantic_part` 는 메시지에 있음. 웹 칸은 없음 | 같은 회차의 화면 캡처 |
| N종 × 반복 성공률 | 숫자 미정 | T-REACH 1회 뒤 측정 계획 |

난제(기하 안정)의 현장 실체는 09-08 17:00 기록의 **패드 z 쓸림** 이다.
장면 모델(W4)과 그리퍼 오프셋은 여기와 한 묶음으로 본다. 스펀지 색을
바꿔서 풀 문제가 아니다.

### W2 — 말로 시키면 (★★★★)

음성/텍스트 → 구조화 의도 → (open-vocab 으로 **찾기**) → 1단계 파이프라인 →
지정 위치 place.

대화 UX 최소핵:

1. 운영자가 말하거나 친다.
2. 화면이 transcript 를 그대로 보여 준다 (실패를 빈 칸으로 지우지 않음).
3. 정책이 막히거나 대상이 여럿이면 **같은 스레드에서** 되묻는다
   ("망치가 둘입니다. 왼쪽을 고르시겠습니까?").
4. 실행에 들어가면 턴마다 `RuntimeSnapshot.step` / `message` 를 문장으로
   옮긴다. 클로드처럼 보이되 **관측이 문장의 유일한 출처**다.
5. 모호·allowlist 밖·예산 소진은 `ReviewQueue` 로 보낸다. 채팅이 승인을
   우회하지 않는다.

`VoiceIntentPolicy.allowed_actions` 기본값이 빈 집합이라, **지금 음성을
켜면 모든 의도가 승인 큐로 간다.** 그것이 안전 기본값이다. 자동 수용
액션을 채우는 것은 결정 문항이지 구현 기본값이 아니다.

place 좌표는 큐 46. 닫히기 전에 놓을 자리를 코드에 짓지 않는다
([TASK.md](../../TASK.md) T-PLACE).

### W3 — 1·2에 붙는 복구 핵 (사다리 3단계의 앞부분)

제안서 3단계는 유발 실패 golden set 까지다. 지시는 「1·2에서 실패하면
스스로 확인하고 다시 집어 끝낸다」이므로 **핵을 앞당긴다.** 3단계 완료
조건(미끄럼·위치 이동 복구율)은 그대로 뒤에 둔다.

이미 있는 것: 후보 순회, 그립 실패 시 열고 다음 후보, 예산 소진 시 큐,
LIFT 이후는 재시도 금지(물체를 든 채 다음 물체로 가면 안 됨).

없는 것: 매 동작 후 **비전**("그리퍼에 물체 있나", "위치가 맞나"),
실패 진단 코드, 그 결과를 채팅/진행 칸에 칸으로 보여 주기.

집: 녹화 영상 + fake robot 으로 검증기·재계획 계약 테스트.
교육장: 유발 실패는 3단계 완료 조건. W3 실기는 T-REACH 가 선 뒤.

### W4 — 실습대 장면 (추가 1)

실습대에 배경이 둘이다. **같은 테이블이 아니다.**

1. 노란 스펀지 사각형 박스
2. 가로로 얇은 컨베이어. 상황에 따라 켜지거나 꺼진다

벨트가 꺼져 있으면 정지 물체 작업면이 둘이고, 켜져 있으면 한쪽이
등속 이동이다. 운영자가 웹에서 **어느 면 위에 있는지, 벨트가 도는지**를
봐야 파지·충돌·TTL 이 성립한다. 코드가 꺼진 벨트를 움직인다고 가정하면
안 된다.

장면 모델 (제안, 계약 아님):

| 필드 | 뜻 |
| --- | --- |
| `kind` | `pad` · `conveyor` · `table` |
| 기하 | base 프레임 폴리곤 또는 평면 (z = 그 면의 위) |
| `conveyor_motion` | **관측** `moving` / `stopped` / `unknown`. 명령이 아님 |

획득 방법 셋. 한 번에 다 하지 않는다.

| 방법 | 무엇 | 언제 |
| --- | --- | --- |
| **A 웹 매핑** | 스트림에서 패드 네 모서리·벨트 양 끝을 운영자가 찍는다. depth 로 base 로 올린다 | **먼저.** 3D 프린터 대기 없음 |
| B 색+깊이 | 노란 패드 분할, 벨트 ROI 의 흐름으로 on/off | A 의 점을 매 프레임 추적하는 자동화 |
| **C 3D 프린트** | 테이블 전체를 출력하지 않는다. **마커 지그**(치수 아는 캘리브 피처)로 A 를 반복 가능하게 | A 가 회차마다 흔들릴 때 |

권고는 A → B, C 는 흔들림이 측정된 뒤. 출력물이 Git 에 들어가지 않고,
실측 포즈는 `config/local/` 이다.

벨트 기동·정지는 공통 관제 버튼이 아니다. 튜터 확인 전 하드웨어(DIO /
Modbus / 수동 스위치)는 [제안서 3.5](project-proposal.md) 의 열린 항목
그대로다. 웹이 먼저 할 일은 **관측을 그리는 것**이다.

### W5 — 학습하지 않은 물체 (추가 2)

말로 시키면 7클래스 밖이 온다. 그때의 파지는 **클래스를 기다리지 않고**
기하가 후보를 낸다.

1. 찾기: open-vocab 또는 운영자 클릭 박스. 프롬프트가 실행 allowlist 를
   넓히지 않는다 ([perception insight](../insight/perception.md)).
2. 잡기: 포인트클라우드 → 주축 → RG2 스트로크 안 후보 여러 개
   (`GetGraspCandidates`, `strategy` · `width`). 한현준 기하 초안이 이미
   inbox 에 있다 — 이 문서가 그 식을 승격하지 않는다.
3. 의미: LLM 이 `semantic_part` 초안("손잡이"). 정책이 폭·충돌·날붙이를
   거부하면 초안은 버려진다.
4. 실행: 음성/자동은 `needs_review` 가 기본. 운영자 클릭은 이미 사람이
   고른 것이라 1단계와 같다.

고정 클래스 YOLO 가 안 보인다고 2단계가 멈추지 않게, **찾기와 잡기를
가른다.** 재학습은 박성은 트랙이고 1단계 클릭의 임계 경로가 아니다.

### W6 — 3.5 컨베이어 요격

제안서 3.5 와 [`web-ros.md`](../architecture/web-ros.md) §8.5 를 따른다.
W4 장면과 W3 복구가 전제다. 벨트 on 에서 TTL·stamp 시각 TF 가 없으면
움직이는 대상을 최신 좌표로 집는다.

### W7 · W8 — 핸드오버와 선제

4단계: 손 탐지 + 거리 기반 속도 제한은 **결정론**, LLM 배제. 웹은 손
거리·제한 속도·정지 이유를 관측으로 보여 준다. 실기는 튜터 지도.
5단계: 4와 왕복. 6단계: 규칙 저장소 기반 선제, 자동 실행 허용이 가장
좁고 웹 승인이 기본.

교육 기간 도달선은 제안서 그대로 — **3까지 확실히, 4 도전, 5·6 은
인터페이스.** 이 문서가 그 컷을 올리지 않는다.

## 4. 결정 문항 — 권고 하나

계약·제품 요구다. 채택은 임재범(전결 또는 4인). 표기는 유지한다.

> [!WARNING]
> **4인 합의 대기** — 아래는 문항과 권고이지 계약이 아니다.

1. **대화 UI 를 어디에 두나.** 권고: 기존 실습 페이지에 `ChatPanel` 하나.
   새 라우트·새 로봇 명령 enum 없음. 시연 다섯 판을 버리지 않는다
   ([project-brief 시연 화면](project-brief.md)).
2. **TTS 로 상황 음성 안내를 하나.** 권고: 1차는 채팅 텍스트 =
   `RuntimeSnapshot.message` 옮김. TTS 는 adapter 로 뒤.
3. **장면 획득.** 권고: 웹 클릭 매핑(A) 먼저. 3D 프린트는 마커 지그(C).
4. **미학습 물체 자동 실행.** 권고: 음성/자동은 승인 큐. 클릭(OPERATOR)만
   기존 1단계. open-vocab 클래스를 allowlist 에 자동 추가하지 않음.
5. **1단계 완료 숫자 N×반복.** 권고: 지금 박지 않음. T-REACH 1회 로그 뒤
   측정 계획을 따로. 제안서의 10×5 는 예.
6. **복구를 1단계 완료 조건에 넣나.** 권고: 넣지 않음. 1단계는 클릭 파지.
   복구 핵은 W3 병렬. 유발 실패 golden 은 사다리 3단계.
7. **음성 자동 수용 액션.** 권고: 빈 집합 유지한 채로 대화 UX 를 연다.
   `pick` 하나를 넣을지는 T-REACH 와 오탐 측정 뒤.

## 5. 하지 않는 것

- T-SAFE 를 건너뛰고 웹 클릭·대화를 실기하는 것
- `#397` 머지
- `v1.0.0` 을 이 계획으로 찍는 것
- LLM 출력으로 팔·그리퍼·벨트를 직접 움직이는 것
- `conveyor_start` / `conveyor_stop` 을 `RobotCommandKind` 에 넣는 것
- Git YAML 에 패드 좌표·벨트 속도·파지 오프셋을 채우는 것
- 같은 `MoveLine` 을 복구라고 재전송하는 것
- YOLO-World 프롬프트로 실행 허용 목록을 넓히는 것
- 현장 W0 에서 ChatPanel · open-vocab · 장면 오버레이를 **실기 조건**으로
  올리는 것. 집 소프트웨어 FE-3/BE-3 는
  [#590](https://github.com/jaebeom/ROKEY_P2_B2/pull/590) ·
  [#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591) 로 끝났다. 다음
  칸은 [지시문](ladder-fe-be-instructions.md) 이 **창 끝**으로 닫는다.

## 6. 티켓 초안 — 결정 전 착수 금지

ID 는 이 문서의 초안이다. 작전(클로드)가 큐에 올리기 전에는 PR 을 열지
않는다. 이번 창의 T-\* 와 섞지 않는다.

| ID | 웨이브 | 목표 | 담당 후보 | 집/장 |
| --- | --- | --- | --- | --- |
| L-GRASP-LOG | W1 | 선택한 후보의 `strategy` · `width` · `semantic_part` · 힘을 웹이 보여 줌 | 아키 계약 → FE/BE | 집 |
| L-CHAT | W2 | 텍스트+STT 한 스레드. `IntentDraft` 만. 진행 문장은 스냅샷 | 아키 계약 → FE/BE | 집 |
| L-SCENE | W4 | 패드/벨트 영역 로컬 장면 + 스트림 배지. 벨트 on/off 는 관측 | 비전 · 한현준(실측) | 집 골격 / 장 실측 |
| L-VERIFY | W3 | LIFT 뒤 비전 검증 포트. 실패는 다음 후보가 아니라 진단 코드 | BE · 한현준 | 집 fake / 장 1회 |
| L-OPENVOCAB | W5 | 찾기 전용 open-vocab adapter. 실행 allowlist 불변 테스트 | 비전 | 집 |
| L-GEOM-UNK | W5 | 클래스 없는 크롭에서 `GetGraspCandidates` | 한현준 | 집 단위 / 장 실물 |

L-CHAT 의 HTTP 필드는 [웹 실습 계약](../contracts/web-practice.md) 을 고치기
전에 아키텍트가 제안한다. 구현 세션이 필드를 발명하지 않는다.

프론트·백엔드에 붙여 넣는 지시문 정본은
[사다리 프론트·백 지시문](ladder-fe-be-instructions.md) 이다. 한 수신자
한 블록. `shared/` 는 그 지시문이 만지지 않는다. 09-08 FE-0/BE-0 은
#576 · #577 로 끝났다. L-GRASP-LOG 화면·L-CHAT HTTP 는 #581~#585 로
`main`. L-VERIFY **포트** 는 #588. 배선은 #591. 배너는 #590. 그 다음
칸은 이 창에 없다.

## 7. 이 문서가 만지지 않은 소유 문서 — 후보

소급 소유 표([`AGENTS.md`](../../AGENTS.md)) 밖이라 여기만 적는다.

| 파일 | 한 줄 요지 |
| --- | --- |
| [project-proposal.md](project-proposal.md) | 상단에 이 문서 링크. 사다리 본문은 그대로 |
| [project-brief.md](project-brief.md) | LLM · 안전 · 평가 행이 이 문항과 맞닿음 |
| [milestones.md](milestones.md) | 사다리 웨이브 행은 작전(클로드) |
| [operation-plan-2026-09-04.md](operation-plan-2026-09-04.md) §2-1 | 문항 7 을 큐에 |
| [roadmap.md](roadmap.md) | Phase 4b 이후 슬롯에 사다리 W2~ 한 줄 |
