# M9 통합 스모크 — 실패 지점 체크리스트

M9 는 [phase3-gate](phase3-gate.md) 의 여덟 행이 **처음으로 같이 도는** 자리입니다.
이 문서는 그 전에 **로봇·카메라 없이** 확인할 수 있는 것을 미리 돌려 보고, M9 에서
무엇이 처음 드러나는지를 갈라 둡니다.

**§1 의 12단계에서 초록인 것은 M9 에서 다시 볼 필요가 없습니다.** 빨간 것이
있으면 그것은 월요일 문제가 아니라 지금 문제입니다.

**§2·§3 은 반대입니다** — fake 로는 재현이 안 되거나 실기에서만 드러나므로 **M9 에서
반드시 다시 봅니다.** 이 문서를 급하게 읽고 「전부 확인됐다」로 넘어가면 슬롯 409,
`RUNNING` 경로, DDS 발견 범위가 통째로 빠집니다.

| 항목 | 값 |
| --- | --- |
| 돌린 것 | `rokey_p2.api.main`(fake 조립근) + `TestClient` |
| 새로 만든 것 | **없음.** 있는 fake·있는 라우트만 씁니다 |
| 실기 | 없음. 로봇·카메라·ROS 없이 돕니다 |

## 1. fake 왕복 — 12단계 전부 통과

`web → application → adapters(fake) → 결과 → 응답` 이 실제로 돕니다.

```
=== 1. 관측 왕복 ===
[01] OK GET /api/health          → 200  {"ok": true}
[02] OK GET /api/robot           → 200  {"link": "connected", "motion": "idle", "tcp_mm_deg": null,
                                          "joints_deg": null, "observed_at": null, "revision": 0, ...}
[03] OK GET /api/runtime         → 200  {"status": "idle", "revision": 0, ...}

=== 2. 명령 → 결과 상관 ===
[04] OK POST home                → 200  {"ok": true, "command_id": "smoke-home"}
[05] OK POST jog +z              → 200  {"ok": true, "command_id": "smoke-jog"}

=== 3. 계약 거절 ===
[06] OK 미허용 kind              → 422  "Input should be 'home', 'jog', 'stop' or 'emergency_stop'"
[07] OK jog, axis 없음           → 422  "jog requires an axis and a non-zero distance"
[08] OK speed_ratio 0.9          → 422  "Input should be less than or equal to 0.5"

=== 4. stop 은 거절되지 않는다 (ADR 0003 결정 1) ===
[09] OK POST stop                → 200

=== 5. emergency_stop 은 정책 게이트를 우회한다 (ADR 0002 결정 5) ===
[10] OK POST emergency_stop      → 200

=== 6. 안전 정지 ===
[11]    POST /api/runtime/stop   → 200  {"ok": true, "code": "already_idle", "worker_stopped": false}
[12] OK GET /api/runtime         → 200  {"status": "idle"}
```

**[06]~[08] 이 특히 값어치가 있습니다.** 잘못된 명령이 어댑터에 닿기 전에 스키마에서
막힙니다 — M9 에서 오타로 로봇이 움직이는 일은 이 세 줄이 막습니다.

## 2. 이 스모크가 **덮지 못한** 것 셋

초록 12줄을 「다 된다」로 읽으면 안 됩니다. 아래 셋은 **fake 로는 재현이 안 됩니다.**

### 2-1. 모션 슬롯 409 — fake 로는 못 만듭니다

`FakeRobotControl.execute` 에 await 지점이 없어 **즉시 반환**합니다. 두 HTTP 요청이
겹칠 수 없으므로 `MotionSlot` 이 잡히는 순간이 없습니다.

```python
async def execute(self, command: RobotCommand) -> CommandResult:
    self.commands.append(command)
    return self.result  # 대기 없음
```

**단위 테스트는 덮습니다** — `tests/test_motion_queue.py::test_the_second_of_two_concurrent_jogs_is_refused_without_waiting`,
`::test_a_refused_concurrent_motion_is_a_409`, 그리고 느린 fake 를 쓰는
`tests/test_measure.py::test_script_against_the_app_gets_motion_slot_409`.

> **M9 에서 확인할 것.** 실제 노드는 즉시 반환하지 않으므로 그때 처음 창이 열립니다.
> 그리고 **경로마다 보장이 다릅니다** — 웹으로 두 번 누르면 409, `ros2 topic pub` 로
> 직접 쏘면 순차 실행입니다([phase3-gate 후속 2](phase3-gate.md)). 어느 경로로
> 눌렀는지 기록에 남겨야 결과를 읽을 수 있습니다.

### 2-2. 안전 정지 순서 — `RUNNING` 을 만드는 코드가 없습니다

[11] 이 `already_idle` 인 것은 fake 의 한계가 아닙니다.

```
$ grep -rn "mark_running" --include=*.py . | grep -v .venv
src/rokey_p2/application/runtime_state.py:37:    async def mark_running(     ← 정의
tests/... (13곳)                                                             ← 호출은 테스트뿐
```

**`src/` 에 호출자가 하나도 없습니다.** `RuntimeStatus.RUNNING` 을 세우는 다른 경로도
없습니다. 그래서 지금 저장소에서는:

- `/api/runtime/stop` 이 **항상** `already_idle` 입니다 — estop → worker 정지 → idle
  순서가 도는 일이 없습니다
- `RobotControlPolicy` 의 `runtime_status is not IDLE → RUNTIME_BUSY`(409)가 **발동하지
  않습니다**
- `tests/test_runtime_lifecycle.py` 는 통과합니다 — 상태를 손으로 세우고 시작하기 때문입니다

**이것이 결함인지 미구현인지 이 문서가 정하지 않습니다.** 관리 대상 작업(`vision`)을
시작하는 주체가 아직 없으니 「멈출 것이 없다」가 맞을 수도 있습니다.

> **임재범 님 확인 항목.** M9·M10 전에 `RUNNING` 을 세우는 경로를 넣을 것인지,
> 아니면 M9 에서 `already_idle` 이 나오는 것이 **정상 결과**인지 정해야 합니다.
> 후자라면 M9 지시문에 그렇게 적어야 「안전 정지가 안 돈다」로 오독되지 않습니다.

### 2-3. snapshot `revision` 이 안 오릅니다 — fake 가 고정값이라서

[02] 가 `revision: 0`, `observed_at: null` 입니다. fake 는 고정 관측을 돌려주므로
revision 이 오를 일이 없습니다. **계약상 `revision: 0` 은 「아직 관측되지 않음」입니다.**

실제 노드는 관측할 때마다 올려야 하고, 역행하면 어댑터가 버립니다
(`tests/test_ros_robot_adapter.py::test_only_a_non_regressing_revision_is_accepted`).

> **M9 에서 확인할 것.** `GET /api/robot` 을 두 번 불러 `revision` 이 **오르는지**,
> `observed_at` 이 **null 이 아닌지**. 둘 다 그대로면 노드가 발행하지 않는 것이거나
> 웹이 못 받는 것이고, 그때는 아래 3-1 부터 봅니다.

## 3. M9 에서 처음 드러나는 것 — 의심 순서

[phase3-gate 「M9 에서 처음 확인되는 것」](phase3-gate.md)과 같은 순서입니다. 여기서는
**무엇을 찍어 볼지**만 적습니다.

| # | 무엇 | 안 되면 나타나는 모습 | 먼저 찍을 것 |
| --- | --- | --- | --- |
| 1 | **DDS 발견 범위** | ROS 는 붙는데 **아무것도 안 온다**(에러 없음) | 호스트·컨테이너 양쪽 `ROS_AUTOMATIC_DISCOVERY_RANGE` |
| 2 | 토픽이 실제로 붙는지 | 명령 발행은 되는데 결과가 안 옴 | `ros2 topic echo` 를 **양쪽에서 따로** |
| 3 | 슬롯 보장(경로별) | 두 번째 모션이 409 가 아니라 지연 | 웹으로 눌렀는지 토픽으로 쐈는지 |
| 4 | `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` | **기동 자체가 거부됨** | `.env` 에 값이 있는지 |
| 5 | estop 2초 예산 | 예산 초과 실패 | 가상 DSR `move_stop` 응답 시간 |
| 6 | jog 축 6~11 | **다른 축으로 움직임** | 한 축씩 최소 거리로 |

**1번이 첫 자물쇠입니다.** 호스트 셸은 `SUBNET`, 컨테이너는 `LOCALHOST` 이고
xml 은 양쪽 다 `lo` 고정입니다
([M8-0 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_1830_M8-0-호스트-DDS-전제.md) §3).
안 맞으면 **게이트 ① 의 `camera_info` 0건과 같은 침묵**입니다 — 코드를 보기 전에
양쪽 env 를 먼저 찍으십시오.

## 4. 다시 돌리는 법

새 스크립트를 만들지 않았습니다. 위 12단계는 **있는 라우트에 `TestClient` 를 붙인
것**이고, 회귀로 계속 돌릴 값이면 `tests/` 에 넣는 것이 맞습니다 — 그건 별도
판단입니다.

지금 저장소에서 같은 경로를 잠그고 있는 테스트는 이것들입니다.

| 무엇 | 어디 |
| --- | --- |
| 명령 → 결과 상관 | `tests/test_ros_robot_adapter.py::TestDeliveryIsNotExecution` |
| 모션 슬롯 409 | `tests/test_motion_queue.py`, `tests/test_measure.py::test_script_against_the_app_gets_motion_slot_409` |
| 안전 정지 순서 | `tests/test_runtime_lifecycle.py::test_robot_stop_keeps_p1_safety_order_and_step` |
| snapshot revision | `tests/test_ros_robot_adapter.py::TestRevisionRegression` |
| HTTP 계약 | `tests/test_api.py` |
