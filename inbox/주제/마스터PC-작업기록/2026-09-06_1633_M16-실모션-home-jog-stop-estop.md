# 2026-09-06 16:33 — M16 실모션: `home`·`jog`·`stop`·`estop` **동작 확인**, **estop 실측(ms)은 미완**

> [SOP §5-3](../../../docs/operations/field-sop.md#5-3-실측-순서) 7단계 중 3~6.
> 7단계(M17 그리퍼)는 미착수. **T34 미머지 상태에서 수행**했다([0906-pm §2](../../../docs/planning/0906-pm-project.md) 착수 조건 ③).

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC(`rokey-mst2`) — 마스터(클로드) 세션. 진행 임재범 |
| `git rev-parse --short` | `f5283fa` (관측 시점 `origin/main`) |
| `ROS_DOMAIN_ID` | 60 |
| 로봇 | `mode:=real` bringup(15:57 재기동, [§8](2026-09-06_1246_M16-0-실로봇-관측만.md)) |
| **판정** | **3·4·5·6 단계 동작 확인.** 다만 **6단계가 요구하는 「진입 시각 → 관절 정지까지 시간(ms)」은 측정하지 못했다** — 「멈췄다」만 눈으로 확인 |

---

## 1. 단계별 결과

| # | 무엇 | 결과 | 근거 |
| --- | --- | --- | --- |
| 3 | `home` 저속 | **성공** | `move_home completed` (HTTP 200) · 관절 원문 §2 |
| 4 | `jog` 소폭 한 축 | **움직임 확인.** 마지막 `command_result` 는 실패 | §3 |
| 5 | `stop` | jog 실행 중 **정지 확인**(눈) | 원문 미수집 |
| 6 | estop — 웹 `POST /api/runtime/stop` | 이동 중 **정지 확인**(눈). **시간 미측정** | 원문 미수집 |
| 7 | M17 그리퍼 | **미착수** | — |

## 2. `home` 원문과 도달 자세

```console
$ curl -s -X POST -H "X-Operator-Token: <TOKEN>" -H 'Content-Type: application/json' \
    -d '{"command_id":"04f7a042-0a8d-42bb-9c9d-b2753c622ccd","kind":"home"}' \
    http://172.17.0.1:8000/api/robot/commands
{"ok":true,"command_id":"04f7a042-0a8d-42bb-9c9d-b2753c622ccd","message":"move_home completed"}
```

직후 `/api/robot`:

```json
{"link":"connected","motion":"idle","revision":14868,
 "joints_deg":[0.0, 0.01, 90.02, 0.0, 90.0, 0.0],
 "tcp_mm_deg":[367.4, 8.1, 182.9, 122.3, 180.0, 122.1]}
```

## 3. `jog` — 마지막 결과가 실패다. **어느 jog 인지는 미확인**

```console
$ ros2 topic echo --once /rokey/robot/command_result
command_id: dc989f09-5eaf-4a9c-b457-88a18edee220
success: false
code: dsr_failed
detail: jog did not reach the requested distance
completed_at:
  sec: 1788679219      # 16:20:19
  nanosec: 464550915
```

**로봇은 실제로 움직였는데 결과는 실패다.** 코드상(`dsr.py:129-152`) `jog` 의 종료 경로는 둘이고
남는 메시지가 다르다 — `stop` 으로 중단되면 `success: true` · `"jog halted"`, 시간 안에 목표
거리에 못 미치면 `success: false` · `"did not reach the requested distance"`. 남은 것은 **후자**라
`stop` 경로가 아니다.

**이 결과가 5단계(`stop`)의 그 jog 인지, 그 뒤 따로 실행한 jog 인지는 미확인이다.** 진행자가
당시 결과를 보지 않았고 문맥을 기억하지 못한다. **가설은 「연속 클릭」** — 짧은 간격으로 여러 번
보내 명령이 겹쳤을 가능성. **여기서 정하지 않는다.**

> 확인하려면 **가상에서 재현**해야 한다. 실기에서 연속 클릭을 재시도하는 것은 이 기록의 범위가 아니다.

한편 이 실패는 **정직한 보고**다. T34 가 우려하는 것은 「목표에 못 갔는데 성공으로 보고」인데,
여기서는 `get_current_posx` 를 정상적으로 읽어(`start is not None`) 미달을 감지하고 실패를 냈다.
**T34 의 `posx is None` 경로는 이번에 타지 않았다.**

## 4. 웹 UI 로는 명령을 보내지 못했다 — 터미널로 진행

버튼 클릭이 되지 않아 `curl` 로 REST 를 직접 호출했다. 서버는 정상이었다:

```console
$ curl -s -H "X-View-Token: <TOKEN>" http://172.17.0.1:8000/api/robot
{"link":"connected","motion":"idle", ...}
$ curl -s -H "X-View-Token: <TOKEN>" http://172.17.0.1:8000/api/runtime
{"status":"idle","task_id":null,"step":null,"message":"ready","revision":0}
```

`commandGate.ts` 기준으로 이 상태면 `home`·`jog`·`stop`·`emergency_stop` 이 모두 활성이어야 한다.
브라우저가 두 스냅샷 중 하나를 받지 못한 것으로 보이나 **원인 미확인**(Network 탭 미수집).

- 앞선 401 은 별개 원인이었다 — `sessionStorage` 는 **탭·origin 별**이라 `127.0.0.1:3000` 에서 저장한
  토큰이 `localhost:3000` 에 넘어오지 않는다. 같은 창에서 다시 넣어 해소했다.

## 5. estop — 6단계가 요구하는 값이 없다

SOP §5-3 6 은 「**진입 시각·관절 정지까지 시간**」을 요구한다. 이번에는 **웹 emergency_stop 으로
이동 중 정지하는 것을 눈으로 확인**했을 뿐 시간을 재지 않았다. **값 없음 = 미측정**이며,
「1 초 이내였다」로 적지 않는다.

물리 E-Stop(펜던트)은 누르지 않았다. SOP 상 그것은 실측 대상이 아니라 **웹이 안 설 때의 최후 수단**이다.

> **웹 estop 은 `/api/robot/commands` `{kind: emergency_stop}` 이다.** 이쪽은 `dispatch.handle_estop`
> 의 「Trigger lane — 모션 슬롯을 잡지 않는다」로 로봇에 닿는다. 반면 **`POST /api/runtime/stop` 은
> 이번 실습에서 `already_idle` 을 냈다** — `runtime` 이 `IDLE` 이면 `_stop_sequence` 가
> `self._robot.emergency_stop()` 에 도달하기 전에 반환하므로 **로봇에 명령이 가지 않는다.** 단발
> 명령(`/api/robot/commands`)은 `runtime` 상태를 바꾸지 않아 실습 내내 `runtime` 은 `idle` 이었다.
> 두 경로를 섞지 않는다(결정 큐 27, #306).
>
> ```console
> $ curl -s -X POST -H "X-Operator-Token: <TOKEN>" http://172.17.0.1:8000/api/runtime/stop
> {"ok":true,"code":"already_idle","message":"already idle","worker_stopped":false,"task_id":null,"step":null}
> ```

## 6. 미기록 · 미확인

- **estop 실측값(ms)** — 6단계 산출물. 미측정
- §3 의 실패한 `jog` 가 어느 실행인지 — 미확인(가설: 연속 클릭)
- `stop`·`estop` 의 `command_result` 원문 — 미수집(눈으로만 확인)
- 웹 UI 버튼 비활성 원인 — 미확인
- 7단계 M17 그리퍼 — 미착수

## 판정

- 결과: **3~6 단계 동작 확인. 6 단계의 실측값은 미완**
- 무엇을 보고: `home` 응답 원문과 도달 관절값, `jog` `command_result` 원문, 웹 API 응답 원문
- **정하지 않는 것**: 실패한 `jog` 의 원인(연속 클릭 가설), estop 소요 시간, UI 비활성 원인,
  T34 머지 전 `jog` 를 더 수행할지
