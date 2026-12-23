# 결정표 입력 — 월 09-07 12:00 (큐 29 · 31 · 32 · 「jog 전 수동 모드 전환」)

- 날짜: 2026-09-06 (일요일 저녁)
- 작성: 개발(클로드) — 작전(클로드) 지시(T34 보류 + 12:00 준비)
- 성격: **읽기 전용 입력.** 이 문서는 **아무것도 고르지 않고 코드를 바꾸지
  않습니다.** 각 안건에 대해 **어느 파일의 몇 행을 만지는가 / 어떤 테스트가
  같이 바뀌는가 / 승인된 ADR 의 어느 문장이 더는 맞지 않게 되는가**만 적습니다.
- 기준 커밋: `main` `df4e827`(#314 머지). 아래 줄 **우리 저장소** 줄 번호는 그 커밋
  기준이며, 다른 PR 이 머지되면 다시 읽어야 합니다.
- **갱신 1 — 2026-09-06 23:xx 두산 드라이버 소스 반영.** 이 문서를 머지한 뒤
  ([#321](https://github.com/jaebeom/ROKEY_P2_B2/pull/321), 21:03) 소스 색인
  [`doosan-robot2-source.md`](../hardware/doosan-robot2-source.md)
  ([#327](https://github.com/jaebeom/ROKEY_P2_B2/pull/327), 23:19 ·
  [#331](https://github.com/jaebeom/ROKEY_P2_B2/pull/331))이 들어와 **§2·§3·§4 가
  바뀌었습니다.** 바뀐 자리마다 「**갱신 1**」로 표시했습니다. 드라이버 쪽 인용은
  업스트림 `jazzy` **`@816ecb5`** 기준입니다(그 문서의 규약).
- 근거: [작전 계획 §2-1](operation-plan-2026-09-04.md) 큐 28~33 ·
  [`hardware/doosan-m0609-rg2.md`](../hardware/doosan-m0609-rg2.md) §7 ·
  [#314 P1 대비 원인](../../inbox/주제/robot-stop-미동작/P1대비-원인.md)

> [!WARNING]
> **이 문서의 「계약 문장」 후보는 모두 4인 합의 대기입니다.** 월 12:00 에
> 채택된 것만 ADR 본문에 옮겨 적습니다. 여기 적힌 문장은 제안이고, 옮겨
> 적히기 전에는 계약이 아닙니다([`AGENTS.md`](../../AGENTS.md) 「결정 절차」).

## 0. 먼저 — 네 안건은 독립이 아닙니다

| | 안건 | 무엇을 바꾸나 | 다른 안건과의 관계 |
| --- | --- | --- | --- |
| 큐 32 | `_halt` 가 `Drfl->stop` 에 닿지 않음 | 정지 명령이 장비에 **가는가** | **먼저입니다.** 29·31 은 「안 서는 것을 어떻게 보는가」이고 32 는 「서게 하는가」 |
| 「수동 모드」 | 자동 모드에서 `jog` 가 컨트롤러에 거부 | `jog` 와 `_halt` 의 `jog(0)` 가 **접수되는가** | 32 를 채택하면 `_halt` 의 `jog(0)` 의존이 줄어 이 안건의 안전 비중이 낮아짐 |
| 큐 31 | 물리 E-Stop·서보 OFF 를 관측이 못 봄 | 정지 여부를 **믿을 수 있는가** | 32·수동 모드의 실기 검증이 이 관측 없이는 「눈으로 봤다」에 머묾 |
| 큐 29 | `estop_entry.py` 가 503 본문·진입 시점을 못 남김 | 위 셋을 **재현·측정**할 수 있는가 | 도구이므로 나머지보다 먼저 들어가도 무해. 계약 무변경 |

**모두 「현행 유지」를 고르면** 남는 상태는 이렇습니다(09-06 실측 그대로):
웹 정지 버튼이 200/503 을 돌려주는 것과 팔이 서는 것이 무관하고, 물리 E-Stop 이
걸려도 화면은 `connected · idle` 이며, 다음 실측도 같은 미기록 상태로 돕니다.

---

## 1. 큐 29 — `estop_entry.py` 가 503 본문을 안 남기고 진입 시점을 못 고른다

### 사실 (코드에서 읽음)

- `emergency()` 는 본문을 **버립니다** — `status, ms, _ = http_post(...)`
  (`scripts/measure/estop_entry.py:188~196`). `runtime_stop()` 도 같습니다(`:198~203`).
  블로킹 명령만 `response_code(raw)` 로 `code` 를 남깁니다(`:178~186`).
- 본문을 읽는 함수는 이미 있습니다 — `response_code()`(`:123~133`)는 JSON 의
  `code` 만 꺼내고 나머지는 버립니다. **본문 원문을 남기는 자리는 없습니다.**
- 진입 시점은 고정입니다 — `time.sleep(0.05)` 한 줄(`:208`) 뒤에 두 진입점을
  던집니다(`:205~213`). 09-06 17:39 실측의 「MOVE_START 보다 52 ms 앞」이 이 값입니다.

### 선택지별 — 건드릴 파일:행

| | 선택지 | 파일:행 | 크기 |
| --- | --- | --- | --- |
| ① | **본문 저장 + `--delay-ms`** (작전 계획 권고) | `estop_entry.py:188~196`·`:198~203`(본문 반환), `:123~133` 옆에 원문 저장 헬퍼, `:205~213`(sleep → 인자), `:220~240`(payload 키), `:243~267`(argparse) | 한 파일, 새 의존성 0 |
| ② | ① + **관측기 MOVE_START 트리거** | ① 전부 + 진입을 `/dsr01/joint_states` 또는 `command_result` 구독에 묶는 배선 — 이 스크립트는 **`rclpy` 를 안 씁니다**(`urllib` 만, `:36~45`). ROS 의존을 들이거나 별도 프로세스 신호가 필요 | 스크립트 성격이 바뀜 |
| ③ | 현행 유지 | 0 | 다음 실측도 본문 없음 |

**①의 최소 형태**: `http_post` 는 이미 `(status, ms, raw)` 를 돌려줍니다(`:97~120`).
`emergency()`·`runtime_stop()` 이 `raw` 를 버리지 않고 payload 에 넣기만 하면
됩니다. 새 함수·새 계층이 필요 없습니다.

### 바뀌는 테스트

| 테스트 | 왜 바뀌나 |
| --- | --- |
| `tests/test_measure.py:233` `test_default_is_jog_and_only_blocking_kind_is_added_to_the_keys` | **키 집합을 통째로 잠급니다.** payload 에 키를 하나라도 더하면 여기가 먼저 빨개집니다 — ①의 필수 동반 변경 |
| `:226` `test_json_carries_the_two_adr_budgets` | 예산 두 값(`ADAPTER_ESTOP_BUDGET_S` 2.0 · `RUNTIME_STOP_BUDGET_S` 30.0)이 ADR 과 묶여 있음. **①은 이 값을 건드리지 않습니다** — 그대로 통과해야 정상 |
| `:175` `test_response_code_reads_json_code_and_does_not_invent` | 본문 원문 저장이 `code` 추출을 대체하지 않는다는 것을 남겨야 함(추가 항목) |
| `:180`·`:197` 409/estop 재현 | `--delay-ms` 기본값이 현행 50 ms 와 같으면 무변경. 기본값을 바꾸면 여기가 바뀜 |
| `:296` `test_cli_blocking_kind_defaults_to_jog_and_accepts_home` | argparse kwargs 를 잠금 — 새 인자를 더하면 같이 |

**새 항목 후보**: 503 응답의 본문이 JSON 이 아니어도 원문이 남는다(디코드 실패를
빈 문자열로 덮지 않는다).

### 바뀌는 ADR 문장

**없습니다.** 스크립트는 계약이 아닙니다. 다만 `:47~54` 의 상수 넷
(`OPERATOR_HEADER`·`ADAPTER_ESTOP_BUDGET_S`·`RUNTIME_STOP_BUDGET_S`·`BLOCKING_KINDS`)은
주석이 「계약 테스트가 둘을 맞춘다」고 적은 대로 ADR 0002 결정 3·5 와 묶여
있습니다 — **①은 이 넷을 건드리지 않습니다.** 건드리면 그때는 ADR 안건입니다.

---

## 2. 「jog 전 수동 모드 전환」 (큐 28 에서 파생)

### 사실 (코드에서 읽음)

- 노드는 기동 시 **한 번** 자동 모드로 넣고 그 뒤 바꾸지 않습니다 —
  `DsrDriver.prepare()` 가 `set_robot_mode(ROBOT_MODE_AUTONOMOUS)`
  (`ros2/rokey_p2_robot/rokey_p2_robot/dsr.py:87~99`, 기본값 `1`은 `:89`),
  호출은 `robot_control_node.py:122` 한 곳뿐입니다.
- `jog()`(`dsr.py:119~153`)·`home()`(`:104~117`)·`_halt`(`:187~216`) 어디에도
  모드 조회나 전환이 없습니다. 파일 머리말(`:5`)도 「모션 전
  `set_robot_mode(ROBOT_MODE_AUTONOMOUS)`」로 적혀 있습니다.
- `_halt` 의 마지막 수단이 `jog(axis, BASE, 0.0)`(`:218~219`)이므로, **자동
  모드에서 `jog` 가 거부되면 정지 경로도 같이 막힙니다**(큐 28·30 이 한 원인이라는
  작전 계획 판단과 같은 자리).

### 선택지별 — 건드릴 파일:행

| | 선택지 | 파일:행 | 깨질 수 있는 것 |
| --- | --- | --- | --- |
| ① | **`jog` 진입에 수동, 이탈에 원복** | `dsr.py:119~153` 앞뒤 + `:87~99` 에 모드 전환 헬퍼 | 전환 실패 시 무엇을 하는가(fail-closed = jog 실패). 전환 왕복 지연이 jog 예산에 더해짐(**미측정**). 이탈 원복이 예외 경로에서도 도는가 |
| ② | **기동부터 수동 고정** | ~~`dsr.py:89` 상수 한 줄~~ → **한 줄로 안 됩니다(갱신 1).** 드라이버가 기동 때 `dsr_hw_interface2.cpp:279` 에서, 컨트롤러가 SAFE_OFF 첫 복구 때 `dsr_controller2.cpp:3082` 에서 각각 **자동 모드로 되돌립니다** `@816ecb5`. 우리 상수만 바꾸면 덮이므로, 그 뒤에 `system/set_robot_mode`(0 = MANUAL)를 **우리가 다시 보내야** 합니다 — 자리는 `dsr.py:87~99` 뒤 | 위 재설정 시점과 우리 호출의 순서(경합). `move_home` 이 수동 모드에서 도는지 **미확인** — 09-06 실기에서 `home` 은 자동 모드로 돌았습니다. TCP 250 mm/s 상한이 전 구간에 걸림 |
| ③ | **`jog` 를 시연에서 뺀다** | 코드 0. SOP·시연 대본 | 웹 관제 시연이 `home`·정지만 남음. `_halt` 의 `jog(0)` 문제는 그대로 |
| ④ | 현행 유지 | 0 | 실기 `jog` 0/2 가 그대로 |

**②를 고르면 `_halt` 의 `jog(0)` 도 수동 모드에서 돕니다** — 큐 32 를 함께
채택하면 이 의존 자체가 사라집니다(§3).

### 바뀌는 테스트

| 테스트 | 왜 |
| --- | --- |
| `tests/test_robot_control_node.py:410` (`prepare().success`) | ①②는 `prepare` 의 계약을 바꿈 |
| `:376` `test_dsr_driver_uses_task_jog_axis_and_halts_with_speed_zero` | jog 앞뒤에 호출이 늘면 fake 의 호출 순서 기대가 바뀜 |
| `:444`·`:484`·`:539`·`:559`·`:603` (`driver.prepare()` 를 부르는 fake Api 들) | fake 에 `ROBOT_MODE_MANUAL` 이 없으면 `getattr` 기본값으로 떨어짐 — 기본값을 어디에 둘지가 테스트에 보임 |

**새 항목 후보**: 모드 전환이 실패하면 `jog` 가 **실패로 남고 모션을 보내지
않는다**(fail-closed). 지금은 이 경로가 없습니다.

### 바뀌는 ADR 문장

- **ADR 0002 결정 4** — 무관합니다. estop 레인의 선점 성질은 모드와 별개입니다.
- **ADR 0005 S6**(`:669`, `jog()` 가 폴링 루프 전체에서 `_motion_lock` 을 쥔다)
  — 모드 전환을 락 안에 넣으면 관측 정지 구간이 **길어집니다.** 결정 4(`f`)와
  같은 함수라 순서가 걸립니다.
- **갱신 1 — 이 안건의 근거가 약해졌습니다.** 「자동 모드라 컨트롤러가 거부한다」는
  **매뉴얼 해석**이었고(API Manual §2.2.4 p.26 「수동 = 조그 같은 단일 동작」),
  드라이버 소스는 그것을 뒷받침하지 않습니다 — `jog_cb`(`dsr_controller2.cpp:730-735`
  `@816ecb5`)는 `Drfl->jog(...)` 로 그대로 넘기고 **로봇 모드를 검사하지 않습니다**
  (p3020 의 J4 만 예외). 즉 **거부한다면 그 지점은 컨트롤러 펌웨어(DRCF)뿐이고,
  저장소로는 가릴 수 없습니다.** 실기에서 모드를 바꿔 `jog` 가 도는지도 여전히
  미확인입니다 → [튜터 질의 6-5](../operations/m16-tutor-questions.md) 답 전에는
  **착수 근거가 없습니다**(작전 09-07 00:3x, T34 보류 유지).

> [!WARNING]
> **4인 합의 대기** — 「실기 `jog` 는 수동 모드에서만 보낸다」를 계약으로 적을지,
> 드라이버 구현 세부로 둘지. 모드 전환은 TCP 속도 상한이 걸리는 **안전 관련
> 동작**이라 전결이 아닙니다.

---

## 3. 큐 32 — `_halt` 가 실기에서 `Drfl->stop` 에 닿지 않는다

### 사실 (코드에서 읽음)

- `stop()` 은 `_halt(DR_SSTOP)`, `emergency_stop()` 은 `_halt(DR_QSTOP_STO)`
  (`dsr.py:155~161`). 상수 기본값은 `_DR_SSTOP = 2`(`:44`) · `_DR_QSTOP_STO = 0`(`:45`).
- `_halt`(`:187~216`)는 `getattr(self._api, "move_stop", None)` 로 시작합니다(`:188`).
  **`DSR_ROBOT2.py` 에 그 함수가 없다**는 것이 파일 머리말(`:9~11`)과
  [#314](../../inbox/주제/robot-stop-미동작/P1대비-원인.md) 둘 다의 진술입니다 →
  첫 분기는 실기에서 건너뛰고 `jog(last_axis, BASE, 0.0)`(`:218~219`)만 남습니다.
- 값의 뜻은 확정됐습니다([`doosan-m0609-rg2.md`](../hardware/doosan-m0609-rg2.md) §7-1):
  **`0` 은 「내부 예약 사용 / reserved」**, `1` = QUICK, `2` = SLOW, `3` = HOLD.
  즉 `emergency_stop` 이 보내는 상수는 예약값입니다. P1 이 현장에서 쓰는 값은
  `1`(#314).

### 선택지별 — 건드릴 파일:행

| | 선택지 | 파일:행 | 깨질 수 있는 것 |
| --- | --- | --- | --- |
| ① | **`MoveStop` 서비스 클라이언트 직접 호출**(P1 경로) + `stop_mode` 를 QUICK(1)로 | `dsr.py:187~216`(`_halt` 본문), `:44~45`(상수), `:1~18`(머리말 9~11행), 클라이언트를 만들 자리는 `robot_control_node.py:110~125` 의 지원 노드 `_dsr_node`(`:110`) 또는 `dsr.py:234 bind_dsr_api` | 어느 노드로 `call_async` 할지 — #314 §4 가 지적한 `spin_until_future_complete` 경합을 되풀이하지 않아야 함. `dsr_msgs2` 를 `rokey_p2_robot` 이 직접 import 하게 됨(패키지 의존 추가) |
| ② | ① 중 **상수만** 예약값 0 → 1 | `dsr.py:45` 한 줄 | **아무것도 고치지 못합니다** — 그 값을 받는 `move_stop` 이 실기에 없습니다. 값만 맞고 경로는 그대로 |
| ③ | 현행 유지 + 시연은 사람·펜던트 | 코드 0. SOP | 웹 정지 버튼의 뜻이 「요청이 접수됐다」로만 남음 |

**갱신 1 — `stop_mode` 1 을 고르는 이유가 바뀌었습니다.** 값은 그대로 QUICK(1)이지만,
근거가 「0 은 매뉴얼이 **예약**이라서」에서 **「매뉴얼과 소스가 어긋나니 모르는 값을
쓰지 않는다」**로 바뀝니다. 소스 `DRFC.h:426-430` `@816ecb5` 는
`STOP_TYPE_QUICK_STO = 0` 이라는 **이름 붙은 실제 값**이고, `MoveStop.srv` 주석은
「Quick stop (Stop Category 1 **without STO**)」이라 enum 이름과도 맞지 않습니다.
어느 쪽이 실제 동작인지는 튜터·매뉴얼 몫이고, 그때까지는 **드라이버가 쓰는 1** 을 따릅니다.

**갱신 1 — 구현 주의 셋**(모두 `@816ecb5`).

- **도달 확인은 서비스 응답으로만 됩니다.** `move_stop_cb`(`dsr_controller2.cpp:750-753`)는
  로그를 한 줄도 찍지 않습니다(`movej_cb` 는 무조건 찍고, `move_home_cb` 는 `_DEBUG_DSR_CTL`
  안인데 그 매크로가 `0`). bringup 터미널·`/rosout` 으로는 정지 명령의 도달을 볼 수 없습니다.
- **호출 본보기가 있습니다** — `dsr_tests/test/test_cli_dsr_system.py:764-787`
  (`create_client(MoveStop, "motion/move_stop")`). P1 도 같은 길이었습니다.
- **`DSR_ROBOT2.py` 의 실패 형태를 베끼지 않습니다** — 그 파일의 `jog`·`get_robot_state` 는
  예외 경로에서 `ret` 에 대입하지 않아 `UnboundLocalError` 가 납니다(감사 §5-3).
  실패는 `DriverResult` 로 내려와야 하고, 블로킹 호출을 정지 레인에 넣지 않습니다.
- 참고로 `move_stop` 만 별도 콜백 그룹(`:2387`·`:2435`)입니다. 다만 **실제 선점 여부는
  실행기가 `MultiThreadedExecutor` 인지에 달렸고 그 선택은 `controller_manager` 쪽이라
  이 저장소로는 확정되지 않습니다** — 「선점된다」로 읽지 않습니다.

**①의 검증 방향**(작전 계획 큐 32 의 마지막 칸과 같음): fake 에 `move_stop` 이
있는지가 아니라 **「그 서비스 이름으로 요청이 나갔는가」**를 잠급니다.

### 바뀌는 테스트

| 테스트 | 왜 |
| --- | --- |
| `tests/test_robot_control_node.py:461` `test_dsr_halt_prefers_api_stop_mode_constants` | **지금 실기 경로를 잠그지 못합니다** — fake Api 에 `move_stop`(`:474~476`)을 넣어 두고 `api.modes == [7, 9]`(`:487`)만 봅니다. ①이면 이 테스트가 서비스 클라이언트 fake 로 바뀝니다 |
| `:376` `test_dsr_driver_uses_task_jog_axis_and_halts_with_speed_zero` | `_halt` 의 마지막 수단이 바뀌면 기대 호출이 바뀜 |
| `:418` `test_dsr_estop_does_not_wait_for_the_motion_lock` | **유지돼야 합니다.** 새 경로도 `_motion_lock` 을 잡으면 안 됨 |
| `:566` `test_a_stop_during_home_does_not_change_what_home_reports` | ADR 0005 `:253` 이 이 테스트를 인용해 「정지가 장비까지 도달했고(`move_stop` 호출됨)」이라고 적었습니다 — fake 전제가 바뀌면 문장도 같이 |
| `:687`·`:692` estop 서비스 이름·콜백 그룹 | 유지 |

**새 항목 후보**: `_halt` 가 `/dsr01/dsr_controller2/motion/move_stop` **이름으로**
요청을 냈다 · `stop_mode` 가 예약값 0 이 아니다 · 요청이 모션 콜백이 끝나기
**전에** 나갔다.

### 바뀌는 ADR 문장

| 문서:행 | 지금 문장 | 왜 더는 맞지 않나 |
| --- | --- | --- |
| [ADR 0005](../adr/0005-stop-failure-branches.md) `:668` (S5) | 「둘 다 `move_stop` 과 `jog(speed=0)` 를 **모두** 보내고 하나만 성공해도 성공」 | 실기에는 `move_stop` 이 없어 `jog(0)` 하나뿐입니다. **「모두 보낸다」는 fake 에서만 참** |
| [ADR 0005](../adr/0005-stop-failure-branches.md) `:253` | 「정지가 장비까지 도달했고(`move_stop` 호출됨)」 | 같은 이유. 이 문장은 fake 관찰의 서술이었습니다 |
| [ADR 0002](../adr/0002-control-plane-execution-model.md) `:93~101` (결정 4) | 「estop 은 전용 선점 경로」 | **성질은 유지됩니다.** 다만 이 결정은 「진입」까지만 말하고 **경로 끝이 장비 제동에 닿는지는 말하지 않습니다** — 09-06 실측이 그 빈칸에서 났습니다 |
| [ADR 0002](../adr/0002-control-plane-execution-model.md) `:186~196` (검증 표) | 결정 4 의 두 행이 「진입」만 잠금 | 「그 서비스 이름으로 요청이 나갔는가」 행이 없습니다 — ① 채택 시 추가 후보 |

> [!WARNING]
> **4인 합의 대기** — 계약 문장 후보: 「소프트웨어 정지는 컨트롤러
> `MoveStop` 서비스로 보낸다. `stop_mode` 는 예약값 0 을 쓰지 않는다.
> 검증은 그 서비스 이름으로 요청이 나갔는지로 한다.」 ADR 0002 결정 4 의
> 검증 표와 ADR 0005 S5 를 동시에 고치는 문장이라 전결이 아닙니다.

---

## 4. 큐 31 — 물리 E-Stop·서보 OFF 를 ROS·웹이 못 본다

### 사실 (코드에서 읽음)

- 관측은 셋만 읽습니다 — `check_motion` · `get_current_posx` · `get_current_posj`
  (`dsr.py:171~185` `_observe_locked`). **로봇 상태(서보·E-Stop)를 읽는 호출이
  없습니다.**
- 그릇에도 자리가 없습니다 — `Observation`(`snapshot.py:42~51`) ·
  `SnapshotFields`(`:54~62`) · `RobotSnapshot.msg`(13행, 필드 9개) ·
  domain `RobotSnapshot`(`src/rokey_p2/domain/robot.py:44~53`) 어디에도
  `robot_state`·서보 필드가 없습니다.
- 화면도 둘만 보여 줍니다 — `link` 와 `motion`
  (`web/frontend/components/RobotSnapshotPanel.tsx:25`·`:29`).

### 선택지별 — 건드릴 파일:행

| | 선택지 | 파일:행 | 크기·걸림 |
| --- | --- | --- | --- |
| ① | **`get_robot_state` 폴링 + `robot_state` 필드** | `dsr.py:171~185`(관측), `snapshot.py:42~51`·`:54~62`(그릇), `robot_control_node.py:171~189`(발행), `ros2/rokey_p2_interfaces/msg/RobotSnapshot.msg:5~13`(필드), `src/rokey_p2/adapters/ros/robot.py:122~148`(매핑), `src/rokey_p2/domain/robot.py:44~53`(도메인), `RobotSnapshotPanel.tsx:25~29`(표시) | **7개 파일 · 계층 넷.** `ros2/rokey_p2_interfaces/**` 는 계약(ADR) 소유이고 msg 변경은 **4인 합의**([작전 계획 §4](operation-plan-2026-09-04.md)) |
| **①′** | **갱신 1 — 무코드 후보: `/rt_topic/robot_state`** | **코드 0.** `dsr_controller2.yaml` 의 `use_rt_topic_pub: true`(기본 `false`) + `rt_topic_keys` 에 `robot_state`. 우리 bringup 이 그 yaml 을 그대로 로드합니다(`m0609_rg2_bringup/launch/bringup.launch.py:168`). 뜨면 `/rt_topic/robot_state` 가 `rt_timer_ms` 주기(기본 10 ms = 100 Hz)로 나옵니다(`dsr_controller2.cpp:101-105` 파라미터 · `:140-146` 퍼블리셔 · `:149-150` 타이머 · `:157-183` 발행 · `:186-300` 키 해석, `robot_state` 는 `:297`) `@816ecb5` | **가상에서는 안 뜹니다** — RT 스트림은 `mode != "virtual"` 일 때만 붙습니다(`dsr_hw_interface2.cpp:298-315`) → 실기 전용 시험. 하드웨어 `read()` 도 같은 `read_data_rt()` 를 100 Hz 로 부르는데 **동시 호출의 안전성은 소스로 알 수 없습니다**(구현이 `libDRFL`) → `rt_timer_ms` 를 50~100 ms 로 시작. **STO(물리 E-Stop) 중에도 값이 갱신되는지 미확인** — 이것이 시험의 핵심 관측 |
| ② | **필드 없이 드라이버 로그만** — bringup `tee`·`/rosout` 에서 `OnMonitoringStateCB`·`OnLogAlarm` 을 읽음 | **코드 0.** 런북·SOP 절차 | 09-06 17:50 E-Stop 중 우리 tee 로그에 상태 콜백이 **0건**이었습니다(작전 계획 큐 31) — 이 선택지가 성립하는지가 **월요일 첫 확인 항목** |
| ③ | 현행 유지 + SOP 에 「E-Stop 은 펜던트로만 확인」 | 코드 0 | 웹만 보는 사람은 계속 못 봄 |

**갱신 1 — ①′ 가 되면 ① 은 필요 없을 수 있습니다.** ①′ 가 실기에서 뜨고 E-Stop 중에도
값이 바뀌면, ① 의 7파일·계층 넷(그리고 msg 4인 합의)이 통째로 불필요해집니다. 반대로
①′ 가 안 뜨면 ① 로 돌아옵니다 — **①′ 시험이 ① 보다 먼저입니다**([작전 계획](operation-plan-2026-09-04.md) **큐 34**,
[9/7 프로젝트 §4](project-0907.md) 시험과 같은 창). **파라미터를 어디에 두는가는
큐 34 의 ⓐ~ⓓ 이고 이 문서가 다시 적지 않습니다** — 그 행의 권고는 ⓒ(파일을 안 고치고
`ros2 param set` + 컨트롤러 재구성)입니다. 다만 ①′ 는 **웹 화면에 값을
올리지는 않습니다** — 토픽이 뜨는 것과 우리 `RobotSnapshot` 에 실리는 것은 다른 일이고,
화면까지 필요하면 ① 의 매핑 계층이 여전히 남습니다.

**①의 순서 문제**: 폴링 주기를 정하려면 서비스 왕복 지연 실측이 먼저입니다
(작전 계획 큐 31: 1,000회 min/avg/max, 50 Hz 는 실측 전 금지). **지연 값이 없는
지금은 주기를 정할 수 없습니다** — 스냅샷 타이머 주기 그대로 시작한다는 것까지가
현재 근거로 말할 수 있는 전부입니다.

### 바뀌는 테스트

| 테스트 | 왜 |
| --- | --- |
| `tests/test_ros_interfaces.py:360` `test_robot_snapshot_fields_match_adr_0003` | **필드 목록을 통째로 잠급니다**(`fields == ROBOT_SNAPSHOT_FIELDS`). ①이면 이 상수와 [ADR 0003](../adr/0003-robot-command-observation-contract.md) `:77~87` 표가 같이 바뀝니다 |
| `:146` `test_cmake_registers_every_msg_and_srv_file` | 새 msg 파일을 만들 때만(필드 추가면 무변경) |
| `tests/test_robot_control_node.py:304` `test_missing_observation_does_not_fill_arrays` | 「없는 관측을 0 으로 채우지 않는다」 원칙이 새 필드에도 적용돼야 함 — 센티넬 규약이 여기서 정해짐 |
| `:338`·`:353` (스탬프·타이머) | 관측 호출이 하나 늘면 타이머 예산이 바뀔 수 있음 |
| `tests/test_ros_robot_adapter.py:479`·`:518`·`:531` | `snapshot_from_message` 매핑과 revision 캐시 |
| `web/frontend/components/RobotSnapshotPanel.test.tsx` | 표시 항목 추가 |

**새 항목 후보**: `robot_state` 를 못 읽었을 때 **`link=connected` 로 남지
않는다**(모르는 값은 안전한 쪽으로 — `snapshot_from_message` 의 기존 원칙,
`robot.py:122~130` 주석과 같은 규칙).

### 바뀌는 ADR 문장

| 문서 | 문장 | 왜 |
| --- | --- | --- |
| [ADR 0003](../adr/0003-robot-command-observation-contract.md) `:74~87` | `RobotSnapshot.msg` 필드 표(9개) | ①이면 행이 늘어납니다. **이 표가 SSOT** 이고 `test_ros_interfaces.py:360` 이 잠급니다 |
| [ADR 0005](../adr/0005-stop-failure-branches.md) `:425~447` (W3) | 「관절이 안 변한다 ≠ 잡혔다」 | 큐 31 은 여기에 **「`connected`·`idle` ≠ 서보 ON」**을 더합니다 — 같은 종류의 간극이고, W3 의 관측원(`/dsr01/joint_states`) 선택 근거를 바꾸지는 않습니다 |
| ADR 0002 결정 4 | — | **무관합니다** |

> [!WARNING]
> **4인 합의 대기** — `RobotSnapshot.msg` 필드 추가는 계약 변경입니다. 값의
> 뜻은 확정돼 있습니다([§7-2](../hardware/doosan-m0609-rg2.md), API Manual
> V1.32 §2.2.5 p.26~27): 1 STANDBY · 2 MOVING · 3 SAFE_OFF · 5 SAFE_STOP ·
> 6 EMERGENCY_STOP · 7 HOMMING · 8 RECOVERY. **정하지 않은 것**: 필드 이름·형,
> 못 읽었을 때의 센티넬, 폴링 주기.

---

## 5. 이 문서가 정하지 않는 것

- 큐 29·31·32·수동 모드의 **선택** — 임재범, 월 12:00.
- 큐 28 의 원인 규명 티켓 범위(T34 는 이 결정 뒤로 보류).
- 큐 30(estop 실패 후 대기 모션 계속)·큐 33(SAFE_OFF 원격 복구) — 같은 회차의
  다른 안건이고, 이 문서의 넷과 파일이 겹치는 부분만 위에 적었습니다.
- 폴링 주기·모드 전환 지연 등 **측정이 없는 수**는 적지 않았습니다.
- `move_home` 이 수동 모드에서 도는지, `jog(0)` 이 실기 조그를 끊는지 —
  **미확인**(#314 도 같은 항목을 미확정으로 남겼습니다).
- **갱신 1 이 정하지 않은 것**: 소스가 뒤집은 것은 **근거**이지 선택이 아닙니다.
  §2 는 근거가 약해져 보류(T34), §3 은 값은 그대로·근거만 교체, §4 는 선택지가
  하나 늘었습니다. **네 안건의 선택은 여전히 임재범, 월 12:00.**
