# 사다리 프론트·백 지시문 (붙여넣기)

**이것이 지금 붙여넣는 지시문입니다.** GitHub 에서 이 파일을 연 세션은
여기 펜스만 복사합니다. 작성: 커서(Grok) (아키텍트). 시각: 2026-09-09 01:50
KST. `main` 기준 **`a5ee0c2`**
([#590](https://github.com/jaebeom/ROKEY_P2_B2/pull/590) FE-3 ·
[#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591) BE-3 머지).

> [!WARNING]
> **이 창은 끝났다.** FE-0..FE-3 · BE-0..BE-3 가 `main` 에 있다.
> **다음 구현 PR 을 열지 않는다. 파일을 고치지 않는다.**
> FE-4 / BE-4 / BE-5 펜스는 없다. 규격이 밀린 것이 아니다.
> 장면 DTO 를 `shared/` 에 넣지 않는다. 보고는 **완료. 다음 칸 없음**
> 이지 **막힘** 이 아니다.
> **09-09 01:30 의 FE-3 / BE-3 붙여넣기는 폐기한다.** 그 본문은 아래에
> 없다. 구현은 `#590` · `#591` 이다.

이 문서는 구현 PR 이 아닙니다. 검증 포트는
[#588](https://github.com/jaebeom/ROKEY_P2_B2/pull/588), 배선은
[#591](https://github.com/jaebeom/ROKEY_P2_B2/pull/591), 배너 한국어는
[#590](https://github.com/jaebeom/ROKEY_P2_B2/pull/590) 으로 `main` 에
있습니다. 새 키·새 HTTP 경로·장면 DTO·open-vocab 을 발명하지 않습니다.

TTS · 컨베이어 · 장면 기하 숫자 · `#397` 은 계속 이 지시 밖입니다.

## 이미 끝난 것 — 다시 하지 않습니다

| PR | 한 줄 |
| --- | --- |
| `#576` | FE-0. `GripResultPanel result={null}` 가 `pages/index.tsx` 에 있습니다. |
| `#577` | BE-0. click 202/`ok` 없음, `allowed_actions` 빈 튜플, 명령 4종. |
| `#578` | `ChatPanel` 이 `index.tsx` 에 있습니다. |
| `#579` | grasp·대화 **계약**. `TelemetryPayload.grasp`, `POST /api/dialog/turns`. |
| `#580` | `SceneObservation` 빈 상태 「장면 관측 없음」. |
| `#581` | BE-1. WS `telemetry.grasp`. |
| `#582` | FE-1. 파서가 grasp 를 살리고 패널이 absent/empty/ready 를 가름. |
| `#584` | BE-2. `POST /api/dialog/turns`. 기본 503 `dialog_unwired`. |
| `#585` | FE-2. ChatPanel 전송 켜짐. |
| `#587` | empty 칸 문구를 `describeGraspObservation` 이 담당. |
| `#588` | `GraspVerifier` 포트 · `diagnose_after_lift` · 코드 셋. HTTP 경로 없음. |
| `#589` | 붙여넣기 헤더를 `#588` 머지 sha 에 맞춤. |
| `#590` | FE-3. `last_error_code` 한국어 배너. 계약 밖 grasp 는 봉투 전체 거절. |
| `#591` | BE-3. LIFT 뒤 `GraspVerifier.after_lift` 배선. |

`index.tsx` 에 ChatPanel·GripResultPanel·SceneObservation·`grasp-last-error`
배너를 **두 번째 만들지 않습니다.**

봉투 거절은 [`docs/contracts/web-practice.md`](../contracts/web-practice.md)
§4-4 입니다 (`parseTelemetryPayload` → `null`). `#582` 의 grasp 만 버리는
거동은 `#590` 이 뒤집었습니다.

## 이 창에 있는 계약 — 늘리지 않습니다

- WS 경로는 `API.telemetryWs` (`/api/ws/telemetry`). grasp 는 봉투 키.
  `RuntimeSnapshot` 최상위에 `strategy` / `width_m` / `grasp` 를 두지 않습니다.
- `POST /api/dialog/turns` `{text}` 만, 성공 200 `DialogTurnResponse`.
- click P&P 는 `{detection_id}` 만, 202 `{task_id}`, `ok` 없음. **안 바뀝니다.**
- LIFT 뒤 검증은 HTTP 가 아닙니다. OpenAPI 는 `/api/dialog/turns` 에서 끝.
  `/api/grasp/verify` 를 열지 않습니다.
- 포트 `GraspVerifier.after_lift` · `Gripper.observe`.
  헬퍼 `diagnose_after_lift(*, grip_detected, width_matches, observation_stale)`.
- 와이어 코드 `GRASP_ERROR_CODES`:
  `no_feasible_candidate`, `missing_detection_id`, `attempt_budget_exhausted`,
  `empty_gripper_after_lift`, `width_mismatch`, `verify_stale`.
  빈 문자열 = 오류 없음.
- 포트 미주입 · `observe() is None` → 검증 **건너뜀**. 와이어에
  `verify_unwired` 없음.

상세는 [`docs/contracts/web-practice.md`](../contracts/web-practice.md)
§4-4 · §4-5 · §5-5 입니다.

## 이 창에서 계약하지 않는 것 — 발명하지 않습니다

- 장면 기하 DTO. 이름 BE-4 를 다음 칸으로 쓰지 않습니다.
- open-vocab 실행 allowlist. 이름 BE-5 를 다음 칸으로 쓰지 않습니다.
- `GripperCommand.srv` status/observe 모드. `VerifyGrasp.srv`.
- 검증 실패 뒤 다음 후보 재시도.
- TTS · 컨베이어 버튼 · `#397` ReviewItem 다형.
- WS JSON 의 그랩 `stamp`.

> [!WARNING]
> **4인 합의 대기** — 위 다섯(status 모드 · `VerifyGrasp.srv` · 실패 재시도 ·
> 장면 DTO · open-vocab 실행 목록). 계약 문장으로 올리지 않습니다.
> **이 창에서 계약하지 않습니다.** 「아직」이 아닙니다. 아키텍트가
> `shared/` 에 장면 DTO 를 넣어 막힘을 푸는 다음 칸이 없습니다.

## 공통 하지 말 것

- T-SAFE 생략. `#397` 머지. `v1.0.0` 태그.
- overlay 숫자 git 커밋. YOLO-World 클래스 allowlist 확장.
- HTTP 202 를 그랩 성공으로 읽기. `grip==1` 을 held 로 읽기.
- `place_pose_mm` 발명. 컨베이어 버튼.
- 채팅 전송이 `MoveLine` 또는 `pick_and_place` 를 부르게 하기.
- 펜스 안에 펜스(지시문 복사가 깨집니다).
- `RuntimeSnapshot` 최상위에 grasp 필드를 평평하게 두기.
- 와이어 키 이름 `grip_force_n` (와이어는 `force_n`). 패키지 이름
  `rokey_p2_b2` (구현 패키지는 `rokey_p2`).
- `stamp` 를 WS JSON 에 올리기.
- FE-3 과 BE-3 를 다시 구현하기.
- 장면 DTO 를 `shared/` 에 넣어 다음 칸을 스스로 열기.
- 다음 칸 없음을 **막힘** 으로 보고하기.

---

### ▣ 프론트엔드 세션에게

```
[커서(Grok) → 프론트엔드 세션 | 전달: 임재범 | FE-창끝 | 09-09 01:50]

목표
  이 창은 FE-3(#590) 에서 끝났다. 다음 PR 을 열지 않는다.
  파일을 고치지 않는다.

제약
  - git fetch origin main. HEAD 가 a5ee0c2 이후이면 FE-3 는 main 이다.
  - FE-4 펜스는 없다. 장면 DTO · open-vocab · TTS · 컨베이어 · #397 은
    이 지시 밖이다. 만들지 않는다.
  - 01:30 FE-3 붙여넣기는 폐기됐다. 그 본문을 다시 구현하지 않는다.

입출력
  없음. 이 칸은 구현 칸이 아니다.

하지 말 것
  - 다음 PR. 장면 칸에 숫자. 새 패널. shared/ 변경 요청.

DoD
  1. 만진 파일 0. 연 PR 0.
  2. 보고 한 줄: 완료. 다음 칸 없음. 막힘 아님.
  3. overlay 숫자·IP 가 diff 에 없다 — diff 자체가 없어야 한다.
```

---

### ▣ 백엔드 세션에게

```
[커서(Grok) → 백엔드 세션 | 전달: 임재범 | BE-창끝 | 09-09 01:50]

목표
  이 창은 BE-3(#591) 에서 끝났다. 다음 PR 을 열지 않는다.
  파일을 고치지 않는다.

제약
  - git fetch origin main. HEAD 가 a5ee0c2 이후이면 BE-3 는 main 이다.
  - BE-4(장면) · BE-5(open-vocab) 펜스는 없다. 규격이 없어서가 아니다.
    이 창에서 계약하지 않는다. 장면 DTO 를 shared/ 에 넣어 달라고
    하지 않는다. 아키텍트가 넣을 다음 칸이 아니다.
  - OpenAPI 는 /api/dialog/turns 에서 끝. /api/grasp/verify 를 열지 않는다.
  - 01:30 BE-3 붙여넣기는 폐기됐다. 그 본문을 다시 구현하지 않는다.

입출력
  없음. 이 칸은 구현 칸이 아니다.

하지 말 것
  - 다음 PR. 장면 스키마. YOLO-World allowlist. VerifyGrasp.srv.
  - 제목을 L-BE-4 / 막힘 으로 달기.

DoD
  1. 만진 파일 0. 연 PR 0.
  2. 보고 한 줄: 완료. 다음 칸 없음. 막힘 아님.
  3. overlay 숫자·IP 가 diff 에 없다 — diff 자체가 없어야 한다.
```

---

## 이 지시문을 쓰는 법

1. 수신자 제목 아래 펜스 **전체**를 복사합니다. 한 블록에 한 수신자입니다.
2. 지금 펜스는 **창 끝** 입니다. 구현 칸이 아닙니다. 상대를 기다리지
   않습니다 — 할 구현이 없습니다.
3. 펜스 밖의 문장은 임재범의 것입니다.
4. 구현 세션은 이 파일을 고치지 않습니다. 지시가 바뀌면 커서(Grok)가
   **이 같은 파일**을 갱신합니다. 새 파일로 옮기지 않습니다 — GitHub
   blob URL 이 북마크입니다.
5. 마지막 번호 칸이 `main` 에 들어가면 이 파일의 **첫 경고**가 「창
   끝」입니다. 다음 번호는 아키텍트가 **새 창**을 열 때만 생깁니다.
   「펜스 없음」을 막힘으로 보고하지 않습니다.
