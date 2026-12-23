# Phase 3 게이트 — 돌리기 전에 읽을 것

[roadmap](../planning/roadmap.md) Phase 3 의 Gate 는 **가상 로봇에서 웹 명령
실행·비상 정지 100%, estop 선점 테스트 통과**이고, `v0.5.0` 의 조건은 **ADR 0002
계약 테스트 전항 + 가상 로봇 estop 선점**입니다.

[`phase2-gate.md`](phase2-gate.md) 와 같은 목적입니다 — **무엇이 남아 있는지**를
먼저 적어, 게이트를 돌리려다 원인을 찾는 데 시간을 쓰지 않게 합니다.

계약은 [ADR 0002](../adr/0002-control-plane-execution-model.md) 와
[ADR 0003](../adr/0003-robot-command-observation-contract.md) 이 소유하고, 이
문서는 **그 계약이 지금 코드에서 어디까지 와 있는지**만 적습니다. 여기서 계약을
바꾸지 않습니다.

## 이 문서를 읽는 법

- 상태는 **됨 / 일부 / 안 됨** 셋입니다.
- 「됨」에는 반드시 **근거 파일과 테스트 이름**이 붙습니다. 테스트가 없으면
  「됨」이 아닙니다 — 지금 우연히 도는 것과 잠긴 것은 다릅니다.
- **의도적으로 안 한 것**은 「안 됨」이되 그 사실을 적습니다. ADR 이 순서를
  정해 둔 항목(실 `ProcessSupervisor` 등)은 미룬 것이지 빠뜨린 것이 아닙니다.

근거 시점은 `main` `5d20df2` 이고, 코드를 읽어 확인했습니다. 실기에서 돌려 본
것이 아니므로 **런타임 동작이 아니라 코드 상태**입니다.

> **2026-09-04 재판정.** 직전 판정은 `e348f78` 기준이었고 「쓰기 경로가 통째로
> 없다」였습니다. 그 뒤 #132 · #135 · #138 · #140 · #149 · #151 · #163 · #178 이
> 들어와 **여덟 행 중 다섯이 「됨」, 셋이 「일부」로 바뀌었습니다.** 옛 판정을 근거로 M9 를
> 설계하면 이미 있는 것을 다시 만들게 됩니다.

## 요약

| 항목 | 상태 | 한 줄 |
| --- | --- | --- |
| ADR 0002 후속 2 — estop 전용 레인 · 모션 큐 409 · 동시성 테스트 | **일부** | 409·동시성·예산 분리·콜백 그룹 분리는 잠김(#201). **모션 타임아웃이 로봇을 안 세우고, `home` 에서는 애초에 발동하지 않습니다**(M9-d) |
| ADR 0002 후속 3 — `RosGateway` 종료 경합 · fake destroy 가드 | **됨** | `NodeDestroyedError` 가 생겼고 dispatch gate 가 in-flight 를 기다림 |
| ADR 0002 후속 4 — `RobotCommand.msg` 정의 · 발행 경로 | **됨** | 발행 경로가 `adapters/ros/robot.py` 에 있고 타입 계약도 잠김 |
| ADR 0002 후속 5 — Phase 0 묶음 | **됨** | `main_ros.py` 가 실배선이고 `DockerProcessSupervisor` 가 있음 |
| ADR 0003 결과 1 — `RobotCommandResult.msg` · `RobotSnapshot.msg` | **됨** | 두 파일 다 있고 rosidl 등록·필드 계약 테스트까지 |
| ADR 0003 결과 2 — `robot_control_node` 구독·발행 | **됨** | 59줄 스켈레톤이 826줄 다섯 모듈로. 테스트 24개 |
| ADR 0003 결과 3 — command-result correlation · snapshot cache | **일부** | `command_id` 상관은 잠김. **revision 역행 거부가 노드 재시작을 구분하지 못해, 죽은 인스턴스의 관측을 계속 내보냅니다**(M9-b 실측) |
| ADR 0003 결과 4 — fake 계약 테스트 | **됨** | 상관·revision·QoS·과거 명령 비재실행 전부 잠김(마지막은 #201) |

**한 줄 요약: 쓰기 경로가 코드로 다 들어왔고, 아직 한 번도 같이 돌려 본 적이
없습니다.** 여덟 행 중 여섯이 「됨」, 둘이 「일부」입니다(0003-4 는 #201 로 「됨」 — 아래 정정). 직전 판정의 「없는 층을 만드는 일」은 끝났습니다. 남은 것은 조각을
**붙여서 실제로 도는지** 보는 일이고 그것이 M9 입니다.

**이 문서는 코드 상태만 말합니다.** 어느 행이 「됨」이라는 것은 계약이 코드와
테스트에 박혔다는 뜻이지, 가상 로봇에서 도는 것을 봤다는 뜻이 아닙니다. 실제로
처음 확인되는 것들은 아래 「M9 에서 처음 확인되는 것」에 모았습니다.

> **「일부」 둘 중 하나(ADR 0003 결과 3)는 M9 에서 나왔습니다.** ADR 0003 결과 3 은 코드 읽기로는 「됨」이었고, 실기 첫 통합에서 **판정이 덮지 않는 케이스**가 나와 내려갔습니다 — 아래 「ADR 0003 결과 3」 절.

---

## ADR 0002 후속 2 — estop 전용 레인 · 모션 큐 409 · 동시성 테스트 (결정 3·4·5)

**일부.** 직전 판정의 「안 됨」 다섯 조각은 다 닫혔고, 대신 **새로 두 가지가 열렸습니다.**

| 조각 | 상태 | 근거 |
| --- | --- | --- |
| estop 이 정책 게이트를 우회 (결정 5) | **됨** | [`robot_control.py`](../../src/rokey_p2/application/robot_control.py) `RobotControlPolicy.validate` 첫 줄이 `EMERGENCY_STOP` 이면 즉시 반환. `tests/test_robot_control.py::test_emergency_stop_bypasses_stale_and_busy_gates` |
| 모션 큐 `maxsize=1` · **즉시** 409 (결정 5) | **됨** | `robot_control.py:42` `MotionSlot`, `:117` `acquire()` 실패 시 `MOTION_IN_FLIGHT` → [`app.py`](../../src/rokey_p2/api/app.py)`:62` 가 409. `tests/test_motion_queue.py::TestConcurrentMotionIsRefusedImmediately::test_the_second_of_two_concurrent_jogs_is_refused_without_waiting`, `::test_a_refused_concurrent_motion_is_a_409`, `tests/test_measure.py::TestEstopEntry::test_script_against_the_app_gets_motion_slot_409`(#192 — 실제 앱에 붙여서) |
| 동시성 재현 테스트 | **됨** | `tests/test_motion_queue.py` 전체. `::test_stop_passes_while_a_jog_is_in_flight`, `::test_emergency_stop_passes_while_a_jog_is_in_flight` 가 「대기 후 성공」을 실패로 봅니다 |
| estop 전용 레인 (결정 4) | **됨** | 노드: [`robot_control_node.py`](../../ros2/rokey_p2_robot/rokey_p2_robot/robot_control_node.py)`:72·92` 의 `_estop_group` 이 `_motion_group` 과 별개. 어댑터: `tests/test_ros_robot_adapter.py:539` `TestEstopLane`. `tests/test_robot_control_node.py::TestDispatch::test_estop_runs_while_home_is_blocked`, `tests/test_ros_robot_adapter.py::TestRequestPathDoesNotBlock::test_a_pending_command_does_not_stop_an_estop_from_entering`. 콜백 그룹 분리·`num_threads=3` 자체는 `tests/test_robot_control_node.py::TestQosAndNames::test_estop_uses_a_separate_callback_group_and_three_executor_threads`(#201) — 아래 참조 |
| **모션 타임아웃이 로봇 정지를 동반하는가** | **안 됨** | 아래 별도 절 (A-1) |
| **그 정지마저 무응답일 때의 갈래** | **없음** | 로봇 안전 정지 갈래 없음, fail-closed 는 일부. ADR 에 해당 상태 없음 (A-2) |
| 결정 3 타임아웃 둘 분리 | **됨** | estop 은 `robot.py:68` `ESTOP_BUDGET_SECONDS`, 모션은 `main_ros.py:88` `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS`(저장소 기본값 없음 — 배포가 정합니다). `tests/test_motion_queue.py::TestTwoBudgetsNotOne::test_a_hanging_estop_times_out_at_its_own_budget`, `::test_a_timed_out_estop_does_not_publish_idle`, `tests/test_ros_robot_adapter.py::TestEstopLane::test_the_budget_is_the_adr_value`, `tests/test_main_ros.py::TestAMissingSettingStillMeansNoServer::test_an_unusable_motion_timeout_refuses` |

### 직전 판정의 「409 는 check-then-act」 경고는 해소됐습니다 — HTTP 경로에서만

옛 판정은 동시 JOG 두 건이 같은 스냅샷을 읽고 **둘 다 통과할 수 있다**고
적었습니다. `MotionSlot` 이 그 창을 닫았습니다 — 슬롯은 스냅샷이 아니라
**슬롯 자신**을 보고, 두 번째는 기다리지 않고 409 입니다.

**다만 노드의 토픽 경로에는 그 보장이 없습니다.** `dispatch.py` 의 슬롯은
`handle_command` 재진입에만 걸리는데, `_on_command` 가 **MutuallyExclusive**
콜백 그룹에 있어 두 번째 토픽 메시지는 첫 콜백이 끝난 뒤 실행됩니다 —
**거절이 아니라 지연**입니다. `dispatch.py` docstring 이 그렇게 적어 두었고,
이것은 결함이 아니라 경로별 보장의 차이입니다. 웹을 거치면 409, `ros2 topic
pub` 로 직접 쏘면 순차 실행입니다.

### 그 정지마저 무응답이면 — 갈래가 없습니다

위 구멍의 다음 질문입니다. 타임아웃 뒤에 정지를 보내기로 정하더라도, **그 정지가
또 무응답이면** 조치가 둘로 갈립니다. 둘은 다른 일이고 합치면 안 됩니다.

| 갈래 | 누가 | 무엇 | 코드에 있나 |
| --- | --- | --- | --- |
| **fail-closed** | 게이트웨이 | 신규 명령 거부 · 해당 `command_id` 를 「미확인 영구 실패」로 격리 · 종료 데드락 차단 | **일부** |
| **로봇 안전 정지** | 제어기 | 먹통 채널을 포기하고 `_estop_group` 전용 레인으로 직접 호출 | **없음** |

**로봇 안전 정지 갈래는 없습니다.** `robot.py` 의 estop 경로도 예산을 넘기면
실패만 반환합니다.

```python
except TimeoutError:
    return CommandResult(False, f"emergency stop exceeded {ESTOP_BUDGET_SECONDS}s")
```

다시 시도하지도, 다른 경로로 넘기지도 않습니다. **estop 이 안 먹으면 그것으로
끝입니다.**

**fail-closed 는 두 조각 중 하나만 있습니다.**

- **신규 명령 거부: 있음.** `gateway.py` 의 dispatch gate 가 `stop` 이 시작되면
  새 요청을 거부합니다(`tests/test_main_ros.py::TestGatewayDispatchGate::test_dispatch_is_refused_once_stop_has_begun`)
- **`command_id` 격리: 없음.** 타임아웃된 명령은 `_callbacks` 에서 지워질 뿐,
  「미확인」으로 남는 자리가 없습니다. 나중에 결과가 와도 받을 대기자가 없어
  **조용히 버려집니다**
- **강제 회수: 하지 않습니다 — 그리고 그게 맞습니다.** 종료 시 in-flight 가
  남아 있으면 `gateway.py:205-220` 이 노드를 부수는 대신 **실패로 보고**합니다
  (「Destroying now would pull the node out from under a request that is still
  running. Report it rather than doing it quietly.」). 움직일 수 있는 하부를
  「정리됨」으로 표시하지 않는다는 원칙은 이미 지켜지고 있습니다

### ADR 이 이 갈래를 정한 적이 없습니다 — 상태도 없습니다

ADR 0002·0003 을 「미확인·격리·`FAULT`·degraded」로 훑었고 **해당 상태가
없습니다.** 유일한 「격리」 용례는 stream-gateway 관측 평면 격리로 이 주제와
무관합니다.

**그래서 이 문서는 상태를 만들지 않습니다.** 「미확인 영구 실패」라는 상태를
여기서 신설하면 계약을 문서가 만드는 것이 됩니다. **상태 신설이 필요하다면
ADR 안건이지 이 게이트 문서가 아닙니다.** 여기서는 「없다」까지만 적습니다.

정할 것은 위 표의 두 갈래 중 무엇을 할지이고, **임재범 님 결정**입니다.

### estop 레인 분리는 코드에 있고, 잠겨 있습니다 (#201)

설계는 됐습니다 — `robot_control_node.py:71-73` 이 `_motion_group` ·
`_estop_group` · `_timer_group` 을 따로 만들고, `:195` `main()` 이
`MultiThreadedExecutor(num_threads=3)` 으로 띄웁니다. 셋이 같이 있어야 estop 이
모션 뒤에서 기다리지 않습니다.

**이 분리를 지키는 테스트가 있습니다** — 앞 판정(09-04 09:08, `5d20df2`)이 「없다」고
적은 뒤 35분 만에 T2 가 들어왔습니다(#201 `6038799`, 09:43). 그 뒤로 이 절이
낡은 채 남아 있었습니다.

`tests/test_robot_control_node.py::TestQosAndNames::test_estop_uses_a_separate_callback_group_and_three_executor_threads`
가 AST 로 잠그는 것 — `MutuallyExclusiveCallbackGroup()` 호출 셋이 각각 다른
그룹에 묶이고(같은 호출을 둘이 나눠 갖지 않음, 별칭 없음), 명령 구독은
`_motion_group`·estop 서비스는 `_estop_group`·타이머는 `_timer_group`,
`main()` 의 `MultiThreadedExecutor` 가 하나이고 `num_threads == 3`. 앞 판정이
예로 든 두 변이(`_estop_group` 을 `_motion_group` 으로 합침, `num_threads` 를
1 로 줄임)가 정확히 이 단언에 걸립니다.

지금 estop 테스트들이 잠그는 **`dispatch` 계층**(`handle_estop` 이 모션 락을 안
잡는다, `DsrDriver.emergency_stop` 이 락을 안 기다린다)과 합쳐서, 레인 분리는
두 계층 모두에서 잠깁니다. `main()` 이 rclpy 를 쓰므로 CI 는 실행이 아니라
AST 로 봅니다 — 그 한계는 그대로입니다.

### 모션 타임아웃이 로봇을 세우지 않습니다 — 계약이 정한 적 없는 구멍

**안 됨.** [`robot.py`](../../src/rokey_p2/adapters/ros/robot.py)`:409` 가
`asyncio.wait_for(waiter, result_timeout)` 로 기다리고, 초과하면:

```python
except TimeoutError:
    return CommandResult(False, f"no {ROBOT_COMMAND_RESULT_TOPIC} for ... within {result_timeout}s")
finally:
    with self._lock:
        self._callbacks.pop(command.command_id, None)
    gate.__exit__(None, None, None)
```

**대기를 끊고 실패를 반환할 뿐, 하부로 취소도 정지도 나가지 않습니다.**
`finally` 가 하는 일은 콜백 정리와 게이트 해제뿐입니다.

그래서 **상위는 「실패」로 기록하고 하부 로봇은 그 명령을 계속 수행합니다.**
웹은 「끝났다(실패)」로 보이고 팔은 움직이는 상태입니다. 타임아웃이 늦게 잡힐수록
그 창이 깁니다.

### 그런데 실측은 더 나쁩니다 — **타임아웃은 애초에 발동하지 않습니다**

[M9-d 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_2120_M9d-특이점-이탈-home실측-splitbrain.md)의
실측입니다. 특이점을 벗어난 자세
(`[0,0,90,0,90,0]`)에서 `home` 을 눌렀습니다.

```console
$ POST /api/robot/commands {"command_id":"m9d-home-1","kind":"home"}
{"ok":true,"message":"move_home completed"}   HTTP 200, 왕복 0.014초

  t= +0.00s  motion=idle    joints=[0,0,90.0,0,90.0,0]
  t= +0.42s  motion=moving  joints=[0,0,89.6,0,89.6,0]     ← 응답 뒤에 움직이기 시작
  t= +4.32s  motion=moving  joints=[0,0, 0.0,0, 0.0,0]
  t= +4.76s  motion=idle
```

**「완료」를 받은 뒤 로봇이 4.3초 더 움직입니다.** 이 절이 위에서 적은
「실패로 보고하는데 하부는 움직인다」보다 **나쁜 쪽**입니다 — 운영자는 실패도
아니고 **끝났다고 믿습니다.**

그리고 그 결과로:

> **`ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` 는 지금 아무것도 지키지 않습니다.**
> `home` 이 0.014초에 응답하므로 **기다리는 구간 자체가 없습니다.** M9-d 가
> `.env` 를 20 → **1** 로 낮춰 확인했고(그리고 되돌렸습니다), 그래도
> **발동하지 않았습니다.**

**그러므로 값을 정하는 것이 첫 질문이 아닙니다.** 먼저 정할 것은
**「무엇을 기다릴 것인가」**입니다 — 호출 반환인가, 도달인가, 정지 확인인가.
그 정의가 없으면 어떤 값을 넣어도 재는 것이 없습니다. 갈래는
[ADR 0005](../adr/0005-stop-failure-branches.md) 에 적었고 **결정은 임재범**입니다.

**`home` 왕복 실측은 약 4.8초**입니다(관절 3·5 축 각 90°). 이동량에 비례하므로
최대 이동은 더 깁니다. **다만 이 값은 지금 타임아웃이 재는 구간이 아닙니다** —
값 근거로 쓰기 전에 위 정의가 먼저입니다.

**ADR 이 이 동작을 정한 적이 없습니다.** 확인한 조항은 이것뿐입니다.

| 조항 | 무엇을 정하나 | 이 구멍을 덮나 |
| --- | --- | --- |
| ADR 0002 결정 3 | 「타임아웃은 모션과 estop 을 분리」 | ❌ 예산 분리만. 초과 뒤 조치는 없음 |
| ADR 0002 「미결정」 | 「모션 타임아웃 구체값 — DSR 실측 후」 | ❌ 값만 |
| ADR 0003 결정 2 | 「결과만 사용하며 DDS 전달 성공을 실행 성공으로 표시하지 않는다」 | ❌ **보고**를 정하지 실행 중단을 정하지 않음 |

**계약 위반이 아니라 계약 공백입니다.** 이 문서는 계약을 만들지 않으므로 여기서
동작을 정하지 않고, **임재범 님 결정 항목으로 올립니다.**

정할 것은 「타임아웃 시 무엇을 보내는가」입니다 — 아무것도(현재), `stop` 명령,
또는 estop. 셋의 값이 다릅니다. `stop` 은 같은 명령 토픽을 타므로 그 자체가
또 타임아웃될 수 있고, estop 은 전용 레인이라 확실하지만 과잉일 수 있습니다.

**M16 실기 전에 정해야 합니다.** 사람이 옆에 선 상태에서 「웹은 실패, 팔은
계속」이 되는 형태입니다. 지금은 가상 로봇이라 관측만 어긋납니다.

## ADR 0002 후속 3 — `RosGateway` 종료 경합 · fake destroy 가드 (결정 7)

**됨.**

| 조각 | 상태 | 근거 |
| --- | --- | --- |
| 종료 순서 · 실패를 삼키지 않음 | **됨** | `gateway.py` `RosGateway.stop` 이 `_lifecycle_lock` 안에서 순서대로, 단계별 예외를 `failures` 로 모아 올립니다. `tests/test_ros_gateway.py::test_gateway_lifespan_runs_executor_and_shutdown_callback_in_order` |
| dispatch gate — 새 요청 거부 후 in-flight 대기 (결정 7) | **됨** | `gateway.py:103-107` 의 `_in_flight` 카운터와 플래그. `tests/test_main_ros.py::TestGatewayDispatchGate::test_dispatch_is_refused_once_stop_has_begun`, `::test_stop_waits_for_an_in_flight_request`, `::test_the_counter_alone_is_not_the_guard` |
| fake destroy 가드 (결정 7 「destroy 후 `publish`/`call_async` 호출 시 fake·실 어댑터 모두 예외」) | **됨** | `gateway.py:33` `NodeDestroyedError`, `:271` 에서 발생. `adapters/ros/robot.py` 네 곳이 이것을 잡아 실패로 옮깁니다. `tests/test_main_ros.py::TestDestroyGuard::test_publish_after_destroy_raises_a_custom_exception`, `::test_call_async_after_destroy_raises_a_custom_exception`, `::test_the_exception_is_not_a_bare_runtime_error_callers_would_swallow` |

직전 판정이 「막을 대상이 없다」고 적은 이유가 사라졌습니다 — 후속 4 의 발행
경로가 생겼고, 가드는 그 경로와 같이 왔습니다.

## ADR 0002 후속 4 — `RobotCommand.msg` 정의 · 발행 경로 교체 (결정 9)

**됨.**

| 조각 | 상태 | 근거 |
| --- | --- | --- |
| msg 정의 · rosidl 등록 | **됨** | [`RobotCommand.msg`](../../ros2/rokey_p2_interfaces/msg/RobotCommand.msg), `CMakeLists.txt:14`. `tests/test_ros_interfaces.py::test_robot_command_msg_matches_pydantic_command_contract`, `::test_cmake_registers_every_msg_and_srv_file` |
| 발행 경로 | **됨** | [`adapters/ros/robot.py`](../../src/rokey_p2/adapters/ros/robot.py)`:430` 이 필드를 채워 발행합니다. `tests/test_ros_robot_adapter.py::TestDeliveryIsNotExecution::test_the_published_message_carries_the_command_fields`, `::test_a_non_jog_command_carries_no_axis`, `::test_publishing_without_an_attached_link_fails_closed` |
| 결정 9 타입 계약 (`std_msgs/String` 금지) | **됨** | 발행이 생성된 msg 타입만 씁니다. `tests/test_ros_robot_adapter.py::TestTopicAndQosContract::test_the_handles_are_created_with_those_profiles`, `::test_the_adapter_does_not_subscribe_to_the_command_topic` |

**`emergency_stop` 은 이 토픽을 타지 않습니다.** 어댑터가 Trigger 로 보내고,
노드가 토픽으로 받아도 실행하지 않습니다 —
`tests/test_ros_robot_adapter.py::TestEmergencyStopNeverRidesTheCommandTopic::test_execute_routes_estop_to_the_trigger_and_publishes_nothing`,
`tests/test_robot_control_node.py::TestDispatch::test_emergency_stop_on_the_command_topic_is_not_executed`.

## ADR 0002 후속 5 — Phase 0 묶음 (`compose.yaml` · `main_ros.py` · 실 `ProcessSupervisor`)

**됨.**

| 조각 | 상태 | 근거 |
| --- | --- | --- |
| `compose.yaml` | **됨** | CI `compose-render` 잡이 `--profile real`·`camera`·기본 렌더를 **검사합니다. 다만 머지를 막지는 않습니다** — 룰셋 `protect-main` 의 필수 검사는 `test`·`changes` 둘뿐이라 이 잡은 빨개도 머지됩니다(문서 PR 에서 건너뛰기 때문이며, 맞바꿈입니다). 필수화 제안은 [09-08 07:21 감사 기록](../../inbox/주제/마스터PC-작업기록/2026-09-08_0721_감사-CI-필수검사-둘이-빠져있다.md) §5 |
| `api/main_ros.py` | **됨** | fail-closed 스텁이 아니라 실배선입니다. `build_app()` 이 `RosGateway`·`RosRobotLink`·`DockerProcessSupervisor` 를 조립하고, 설정이 없으면 **기동을 거부**합니다. `tests/test_main_ros.py::TestNoFakeIsAssembledHere::test_it_imports_the_real_adapters`, `::test_no_fake_adapter_is_imported_or_called`, `::test_startup_refuses_rather_than_guessing`, `::test_ci_can_import_this_file_without_rclpy` |
| 실 `ProcessSupervisor` | **됨** | [`adapters/docker/supervisor.py`](../../src/rokey_p2/adapters/docker/supervisor.py) `DockerProcessSupervisor`. `tests/test_main_ros.py::TestNoFakeIsAssembledHere::test_the_safe_stop_sequence_actually_calls_emergency_stop`, `::test_a_bad_docker_host_refuses`, `::test_compose_pins_the_container_name_the_supervisor_will_ask_for` |

직전 판정의 「fake supervisor 로 배선하지 않는다」는 원칙은 그대로 지켜졌습니다
— fake 로 채운 것이 아니라 **실 supervisor 가 와서** 채워졌습니다.

## ADR 0003 결과 1 — `RobotCommandResult.msg` · `RobotSnapshot.msg` · rosidl

**됨.** 두 파일 다 있고 `CMakeLists.txt:15·16` 에 등록돼 있습니다.

`tests/test_ros_interfaces.py::test_robot_command_result_fields_match_adr_0003`,
`::test_robot_snapshot_fields_match_adr_0003`,
`::test_robot_command_result_and_snapshot_topics_and_qos_match_adr_0003` 이
필드와 QoS 를 ADR 에 붙들어 둡니다.

## ADR 0003 결과 2 — `robot_control_node` 명령 구독 · 결과 발행 · 실측 snapshot 발행

**됨.** 59줄 스켈레톤이 여섯 파일 826줄이 됐습니다(#178).

| 모듈 | 줄 | 무엇 |
| --- | --- | --- |
| `robot_control_node.py` | 208 | 구독·발행·타이머·콜백 그룹 |
| `dispatch.py` | 171 | kind 분기·슬롯·결과 코드 (rclpy 없음) |
| `dsr.py` | 287 | DSR 바인딩·모션·정지·관측 |
| `snapshot.py` | 130 | 관측 캐시·`has_*` 게이트 |
| `topics.py` | 29 | 토픽 이름·QoS 상수 |
| `__init__.py` | 1 | — |

테스트 24개가 `tests/test_robot_control_node.py` 에 있습니다. 계약을 잡는 것들:
`::test_emergency_stop_on_the_command_topic_is_not_executed`,
`::test_revision_is_monotonic_and_commands_do_not_write_the_cache`,
`::test_missing_observation_does_not_fill_arrays`,
`::test_take_snapshot_does_not_restamp_when_observe_returns_none`,
`::test_node_passes_profiles_not_bare_depth`,
`::test_estop_service_uses_the_absolute_name`.

**직전 판정의 「텔레메트리를 아예 발행하지 않는다」는 더 이상 맞지 않습니다.**
지금은 `DsrDriver.observe()` 가 읽은 값만 발행하고, 못 읽으면 **발행하지
않습니다**(옛 값에 새 시각을 찍지 않습니다).

## ADR 0003 결과 3 — `adapters/ros` command-result correlation · snapshot cache

**일부.** 조각 셋은 그대로 잠겨 있고, **그 잠금이 덮지 않는 케이스가 M9-b 에서
나왔습니다.**

| 조각 | 상태 | 근거 |
| --- | --- | --- |
| command-result correlation | **됨** | `robot.py:263` `_callbacks` 가 `command_id` 로 대기자를 찾습니다. `tests/test_ros_robot_adapter.py::TestDeliveryIsNotExecution::test_a_command_completes_only_on_its_own_result`(남의 `command_id` 는 완료시키지 않음), `::test_no_result_in_time_is_a_failure_not_a_success`, `::test_a_timed_out_command_stops_waiting_for_its_result` |
| 로봇 snapshot cache — 역행 거부 | **됨** | `TestRevisionRegression::test_only_a_non_regressing_revision_is_accepted`, `::test_the_cache_keeps_the_newer_snapshot_when_an_old_one_arrives`, `::test_the_cache_starts_as_not_observed` |
| 로봇 snapshot cache — **노드 재시작** | **안 됨** | 재시작한 노드는 revision 을 다시 세고, 그 스트림이 역행으로 읽혀 버려집니다. `TestARestartedNodeCountsFromZero::test_the_dead_instance_keeps_being_served_while_a_live_stream_is_discarded` |
| 결측을 0 으로 채우지 않음 | **됨** | `TestMissingTelemetryStaysMissing::test_a_false_flag_maps_to_none_not_to_six_zeros`, `::test_a_wrong_shaped_array_is_absence_not_a_guess`, `::test_stamp_zero_is_not_an_observation_time` |

### 무엇이 나왔나 — 죽은 관측이 정상으로 보입니다

[M9-b 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_2011_M9b-home-단독-게이트웨이-정지관측.md)의
실측입니다.

```console
$ ros2 topic echo --once /rokey/robot/snapshot --field revision
992
(3초 뒤)
1037

$ curl .../api/robot
  rev=2743   link=connected   motion=idle
```

`2743` 은 **그 런에서 죽인 이전 `robot_control_node` 인스턴스의 값**입니다.
그 자리에서는 `web-api` 재시작으로 풀었지만, **그것이 유일한 수단은 아닙니다** —
[M9-c](../../inbox/주제/마스터PC-작업기록/2026-09-04_2050_M9c-웹관측정지-실기재현.md)
가 **개입 없이도 창이 지나면 회복된다**를 실측했습니다(아래).

**위험한 것은 오류가 아니라 그럴듯한 화면입니다.** 살아 있는 노드가 `moving`
이라고 말하는 동안 운영자는 `link: connected · motion: idle` 을 봅니다. 컨테이너는
`healthy` 였고 HTTP 200 이었습니다.

### 원인 — **갈렸습니다. 캐시 정책입니다**

`robot.py:150` `accepts_revision` 이 `incoming >= current` 입니다. 노드가
재시작해 992 부터 다시 세면 `992 >= 2743` 이 거짓이라 **버려집니다.**

```python
def accepts_revision(current: int, incoming: int) -> bool:
    return incoming >= current
```

docstring 이 「노드가 우리가 가진 값에서 카운터를 다시 시작하면 캐시가 언다」를
**동등한 경우에 한해** 이미 걱정하고 있습니다. **더 낮은 값으로 재시작하는 경우가
빠져 있습니다.**

fake 로 재현했습니다 — 위 표의 테스트가 그것이고, `accepts_revision` 을
양쪽으로 변이시켜 셋 다 깨지는 것을 확인했습니다.

이 문서의 앞 판은 **DDS 재매칭 실패도 증상이 같아 가르지 못한다**고 적고,
가르는 관측 하나를 제안했습니다 — 노드를 재시작한 뒤 아무것도 하지 않고 기다려서
저절로 풀리면 캐시 정책, 영원히 안 풀리면 DDS.

**M9-c 가 그것을 실행했고, 저절로 풀렸습니다.**

```console
죽이기 직전 웹 revision: 672      (A 의 마지막은 673)

  t=  11.3s  웹=673    토픽=116
  t=  60.6s  웹=673    토픽=609
  t=  67.2s  웹=673    토픽=675      ← 토픽이 673 을 막 넘음
  t=  73.8s  웹=727    토픽=741      ← 개입 없이 따라잡음
```

**DDS 재매칭은 아닙니다.** 구독은 붙어 있고, 게이트웨이가 **받아서 버립니다.**

### 얼마나 오래 틀린 화면인가

**영구 정지가 아니라 시간 창입니다.** 새 카운터가 죽은 값을 넘으면 저절로
풀립니다.

> **이 문서의 앞 판이 폭을 잘못 적었습니다.** `(죽은 revision − 살아 있는
> revision) / 발행 주기` 로 적고 M9-b 에 대해 `≈ 171초`를 냈는데, 거기 쓴
> `1037` 은 **재시작 시각의 값이 아니라 창 한가운데서 잰 값**입니다. 그 식이
> 주는 것은 **그 순간부터 남은 시간**이지 창의 폭이 아닙니다.

새 노드는 **0 부터** 셉니다. 그러므로

```
창의 폭 = 죽은 revision ÷ 발행률
```

M9-c 실측이 이것과 맞습니다 — 죽은 값 `673`, 10 Hz, `673 / 10 ≈ 67초`이고
토픽이 `t=67.2s` 에 넘었습니다. **M9-b 의 경우는 `2743 / 10 ≈ 274초`**이고,
앞 판의 171초는 그만큼 짧게 적은 것입니다.

**앞 노드가 얼마나 오래 돌았는지가 폭을 정합니다 — 위를 막는 것이 없습니다.**
10 Hz 로 한 시간 돈 노드가 죽으면 창은 한 시간이고, **그것은 사실상 영구와
다르지 않습니다.**

> **「유한하다」가 「덜 위험하다」는 아닙니다.** 창 동안 나가는 것은 여전히
> `link: connected · motion: idle` 인 그럴듯한 정상 화면이고, 운영자는 그것이
> 죽은 노드의 값인지 알 수 없습니다. 바뀐 것은 **「영구」가 아니라 「노드 수명에
> 비례해 길어진다」**는 점뿐입니다.

**창 안인지 보는 방법**은 두 값을 나란히 읽는 것입니다 — 토픽이 웹보다 **낮으면**
창 안입니다.

```bash
ros2 topic echo --once /rokey/robot/snapshot --field revision
curl -s -H "X-View-Token: $VT" http://172.17.0.1:8000/api/robot
```

### ADR 0003 은 이 경우를 정하지 않았습니다 — 계약 공백입니다

계약이 말하는 것은 둘입니다.

> `revision` | 단조 증가 revision
>
> web-api는 revision이 역행한 값을 버린다.

**「단조 증가」가 발행자 인스턴스마다인지, 토픽 수명 전체인지 적혀 있지
않습니다.** 그래서 지금은 어느 쪽도 계약 위반이 아닙니다 — 카운터를 다시 세는
노드도, 그것을 버리는 web-api 도 각자 적힌 대로 하고 있습니다.

**이 문서는 정하지 않습니다.** 코드로 정해서도 안 됩니다. 다만 방향 하나는
적어 둡니다 — **stale 을 정상으로 표시하는 것보다 「관측 없음」이 안전합니다.**
지금은 `link` 도 `observed_at` 도 캐시된 메시지에서 나오므로, 죽은 인스턴스가
스스로 「연결됨」이라고 한 말을 계속 내보냅니다. 그 자리에 「모른다」를 놓을 수
있는지가 결정 사항이고, **결정은 임재범입니다.**

**`gateway.py` 는 여전히 쓰기 포트를 구현하지 않습니다** —
`tests/test_ros_gateway.py::test_gateway_does_not_implement_the_robot_write_ports`
가 그대로 있습니다. 쓰기 경로는 `adapters/ros/robot.py` 의 `RosRobotLink` 가
게이트웨이의 노드를 **빌려** 씁니다(ADR 0002 결정 1 — 프로세스당 rclpy 컨텍스트
하나). 그 잠금이 남아 있는 것은 낡아서가 아니라 경계가 그렇게 그어져서입니다.

## ADR 0003 결과 4 — fake 기반 계약 테스트

**됨.** 여섯 칸 전부(마지막 칸은 #201).

| 검증 항목 | 상태 | 테스트 |
| --- | --- | --- |
| topic 이름 | **됨** | `test_topics_match_adr_0003`, `tests/test_robot_control_node.py::TestQosAndNames::test_constants_match_the_web_adapter`(노드와 웹이 같은 상수) |
| QoS | **됨** | `test_qos_profiles_match_adr_0003`, `test_no_profile_is_the_rclpy_default`, `test_node_passes_profiles_not_bare_depth` |
| stale | **됨** | `test_snapshot_reports_disconnected_until_robot_telemetry_exists`, `test_emergency_stop_bypasses_stale_and_busy_gates` |
| 결과 상관관계 | **됨** | `TestDeliveryIsNotExecution` 네 건 |
| revision | **됨** | `test_only_a_non_regressing_revision_is_accepted`, `test_revision_is_monotonic_and_commands_do_not_write_the_cache` |
| **과거 명령 비재실행** | **됨** (#201) | `tests/test_robot_control_node.py::TestQosAndNames::test_command_topic_qos_does_not_replay_past_commands` — 명령 토픽이 노드·어댑터 양쪽에서 `VOLATILE`·`KEEP_LAST`·`depth 1` 이고, 노드의 명령 구독이 그 `COMMAND_QOS` 를 실제로 넘긴다는 것을 AST 로 잠급니다. 재구독 시 옛 명령이 재생되지 않는 **구조**의 잠금입니다 — 재생 자체를 fake 로 재현한 테스트는 아닙니다(DDS 없이는 못 합니다) |

앞 판정은 이 칸을 「추론이지 잠금이 아니다」로 적었고, 그 판정 35분 뒤에
T2(#201) 가 잠갔습니다. 잠근 것은 **`VOLATILE`·`KEEP_LAST(1)` 이라는 구조**까지이고,
「노드가 옛 명령을 다시 실행하지 않는다」는 그 구조에서 따라 나옵니다.

## M9 에서 처음 확인되는 것

행이 「됨」이라도 **조각을 같이 돌려 본 적은 없습니다.** 아래는 코드 읽기로
확인할 수 없고 M9 에서 처음 드러나는 것들입니다. 순서가 곧 의심 순서입니다.

> **M9-b 가 이미 하나를 내놨습니다** — 노드 재시작 뒤 웹이 죽은 관측을 계속
> 내보내는 것(위 「ADR 0003 결과 3」). 이 목록이 예측한 자리는 아니었습니다.

### 1. DDS 발견 범위 — 호스트와 컨테이너가 다릅니다

**가장 먼저 의심할 자리입니다.** 마스터 PC 실측
([M8-0 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_1830_M8-0-호스트-DDS-전제.md) §3, #191):

| | `ROS_AUTOMATIC_DISCOVERY_RANGE` |
| --- | --- |
| 호스트 DSR 셸(`.bashrc`) | **`SUBNET`** |
| 컨테이너 | **`LOCALHOST`** |

`RMW_IMPLEMENTATION`·`CYCLONEDDS_URI` 는 양쪽 같고 xml 도 양쪽 다 `lo` 고정이라
**첫 자물쇠는 걸려 있습니다.** 안 맞는 것은 이 하나이고, 호스트 셸에서
`export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 가 필요합니다.

**이게 틀리면 ROS 는 붙는데 아무것도 안 옵니다.** 에러가 없습니다 — 게이트 ①
에서 `camera_info` 0건으로 겪은 것과 같은 침묵입니다. M9 에서 명령이 안 먹으면
코드를 보기 전에 양쪽 env 를 먼저 찍으십시오.

### 2. QoS 는 맞지만 실제로 붙는지

토픽 이름과 프로파일은 노드·어댑터 양쪽에서 상수로 잠겨 있고 테스트가
대조합니다. **그러나 두 프로세스가 실제로 서로를 발견한 적은 없습니다.**
DDS 불일치는 조용히 실패합니다 — `ros2 topic echo` 로 양쪽을 따로 확인하십시오.

### 3. 슬롯 보장이 경로마다 다릅니다

웹을 거치면 두 번째 모션은 **409**, `ros2 topic pub` 로 직접 쏘면 **순차 실행**
입니다(위 후속 2 참조). M9 에서 어느 경로로 눌렀는지 기록에 남겨야 결과를
읽을 수 있습니다.

### 4. `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` 에 저장소 기본값이 없습니다

ADR 0002 가 「DSR 실측 후」로 남겨 둔 값이라 `main_ros.py` 가 없으면 기동을
거부합니다. **M9 전에 값을 정해야 합니다.** 정하는 것은 임재범 님이고, 이
문서는 값을 제안하지 않습니다.

### 5. estop 예산 2초가 가상 DSR 에서도 지켜지는지

`ESTOP_BUDGET_SECONDS` 는 테스트에서 fake 로 지켜집니다. 가상 로봇의 `move_stop`
이 그 안에 답하는지는 실측입니다.

### 5-a. 프로세스를 죽이면 로봇이 서는가 — **미확인 하드웨어 주장**

「컨테이너나 노드를 `SIGKILL` 하면 제어기가 물리 브레이크를 건다」는 말이 있는데
**이 저장소에 근거가 없습니다.** 설계 근거로 쓰지 않습니다 — 위 갈래 표의
「로봇 안전 정지」를 이것으로 대신할 수 없습니다.

가상 로봇에서 한 줄로 확인됩니다: 모션 중 노드를 죽이고 팔이 서는지 봅니다.
**서면 안전망이 하나 있는 것이고, 안 서면 위 표의 갈래가 그만큼 더 급합니다.**

### 6. 정지 모드·jog 축 상수

`dsr.py` 의 `DR_SSTOP`·`DR_QSTOP_STO` 는 API 값을 먼저 쓰지만
(`getattr(self._api, ...)`), `_TASK_JOG_AXIS` 의 6~11 은 지역 리터럴입니다.
`docs/reference/` 에 근거가 없어 **저장소로는 확인 불가**입니다. M8/M9 에서 한 번
찍어 기록에 남기면 `check_motion` 매핑까지 같이 확정됩니다.

## `jog` 가 도는 동안 웹이 `idle` 로 보입니다 — 보고만 합니다

M9-d 가 특이점 밖에서 `jog` 를 돌리며 관측했습니다.

```console
  t=+0.00s  rev=1414  idle  z=454.6
  t=+0.45s  rev=1415  idle  z=454.6      ← jog 진행 중, revision 정지
  t=+0.92s  rev=1418  idle  z=484.1      ← jog 끝난 뒤 한 번에 반영
```

`home` 때는 같은 구간에서 `moving` 이 보였습니다(위 절). **관측 경로가 `jog`
중에만 막힙니다.**

**어느 행도 내리지 않았습니다.** 기록이 「원인은 정하지 않습니다」로 남겼고,
이 문서의 규칙이 추측으로 판정하지 않는 것입니다. 있는 것은 코드 사실 하나뿐
입니다 — `dsr.py` 의 `observe()` 가 `_motion_lock.acquire(blocking=False)` 를
쓰고, `jog()` 는 도달 폴링 내내 그 락을 잡습니다. **그것이 이 관측을 설명하는지는
확인되지 않았습니다.**

> **M9-e(09-05 13:09)가 확인했습니다** — [기록](../../inbox/주제/마스터PC-작업기록/2026-09-05_1309_M9e-jog중-snapshot-hz.md). `ros2 topic hz --window 20
> /rokey/robot/snapshot` 을 켠 채 `jog` 1회: 발행 간격 최대 **0.701초**(평소
> 0.101초), 공백 ≈ 0.60초, `jog` 응답 뒤 10 Hz 복귀. ADR 0005 의 산술(0.58초)·
> HTTP 왕복 0.624초와 맞습니다. **원인은 위 비차단 락입니다.** 고칠지(어댑터
> 잠금 범위) 런북 5-22 수칙으로 둘지는 [결정 큐](../planning/operation-plan-2026-09-04.md) 4번 — 이 문서는 정하지 않습니다.

> **운영에는 지금 당장 걸립니다.** `jog` 중에 찍은 화면은 「멈춰 있다」의 근거가
> 못 됩니다. `revision` 이 멈춘 것과 로봇이 멈춘 것이 같아 보입니다 — 위
> revision 창과 **화면상 구분되지 않습니다.**

같은 런에서 `jog` 가 **실제로 29.6mm 움직였는데** `jog did not reach the
requested distance` 로 503 이 났습니다(요청 1.0). 완료 판정도 같이 봐야 하는
자리이고, 이 문서는 **원인을 정하지 않습니다.**

## 게이트를 열려면 남은 것

roadmap 의 Phase 3 Gate 는 「**가상 로봇에서** 웹 명령 실행·비상 정지 100%,
estop 선점 테스트 통과」입니다. 위 표를 그 순서로 다시 세우면 이렇습니다.

**직전 판정의 1~6 단계는 코드로 다 들어왔습니다.** 그때 표는 「무엇을 만들
것인가」였고, 지금 남은 것은 「무엇을 확인할 것인가」입니다.

| 순서 | 무엇 | 상태 |
| --- | --- | --- |
| 1 | `RobotCommandResult.msg`·`RobotSnapshot.msg` + rosidl (0003-1) | **들어옴** |
| 2 | `robot_control_node` 구독·발행 (0003-2) | **들어옴** (#178) |
| 3 | `adapters/ros` 쓰기 포트 + correlation + 로봇 snapshot (0003-3, 0002-4) | **들어옴** |
| 4 | 모션 큐 409 + estop 레인 + 타임아웃 분리 (0002-2) | **들어옴** — 단 아래 두 구멍 |
| 5 | destroy 가드 (0002-3) | **들어옴** |
| 6 | 실 `ProcessSupervisor` + `main_ros.py` (0002-5) | **들어옴** |
| 7 | 계약 테스트 전항 + 가상 로봇 estop 선점 실측 | **됨** (`v0.5.0` `b5eacd6`, M10 #227 · M10-e #239) |

7 에 들어가기 전에 닫아야 할 것 — `b`·`c` 는 #201 로 닫혔고(09-04 09:43, 앞 판정 35분
뒤 — 이 표가 낡아 있었습니다), 남은 것은 결정 항목입니다.

| # | 무엇 | 누구 |
| --- | --- | --- |
| a | **모션 타임아웃 시 로봇을 세울 것인가** — 계약 공백. 아무것도 / `stop` / estop 중 하나 | **임재범 결정** |
| a′ | ~~**무엇을 기다릴 것인가** — 호출 반환 / 도달 / 정지 확인~~ | **결정됨**(09-05 13:35, 임재범) — **W3 정지 확인, 관측원 `/dsr01/joint_states` 의 `position` 변화.** [ADR 0005 「W3 채택」](../adr/0005-stop-failure-branches.md)(#240). `home` 이 0.014초에 답하는 W1 은 기각 |
| b | ~~콜백 그룹 분리·`num_threads=3` 을 잠그는 계약 테스트~~ | **됨** — #201 `::TestQosAndNames::test_estop_uses_a_separate_callback_group_and_three_executor_threads` |
| c | ~~과거 명령 비재실행 테스트 (0003-4 의 마지막 칸)~~ | **됨** — #201 `::TestQosAndNames::test_command_topic_qos_does_not_replay_past_commands` |
| d | `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` 값 | **임재범 결정** — `a′` 가 정해져 **도출 가능**: 상한 = 4.8초(M9-d) + T_stop, T_stop ∈ {200, 300, 500} ms 는 결정 큐 10번(월 09-07 12:00). 값을 정해도 `joint_states` 구독자가 아직 없어 지금은 발동하지 않습니다(ADR 0005 「후속」) |
| e | **노드 재시작 시 revision 을 어떻게 볼 것인가** — 계약 공백(ADR 0003). 창의 폭이 `죽은 revision ÷ 발행률` 이라 노드 수명에 비례합니다(M9-c) | **임재범 결정** |
| f | **`jog` 가 도는 동안 웹이 `idle` 로 보이는 것** — M9-d 관측, **원인은 M9-e 로 확정**(위 절: `observe()` 의 비차단 락). 남은 것은 고칠지(어댑터 잠금 범위) 런북 5-22 수칙으로 둘지 | **임재범 결정** (결정 큐 4번) |

**가상 bringup 이 뜨는지는 위 어느 것과도 독립입니다.** 로봇 네트워크 없이
`mode:=virtual` 이 뜨는지는 코드를 한 줄도 안 고치고 지금 확인할 수 있고, 안 뜨면
위 7단계가 전부 갈 곳을 잃습니다. **먼저 확인할 항목입니다.**

> **정정(2026-09-04 낮).** 위 문단은 처음에 「컨테이너 안에서」 확인하라고
> 적었습니다. 그런데 [`docker/robot.Dockerfile`](../../docker/robot.Dockerfile) 은
> Phase 0 스켈레톤입니다 — `ros:jazzy-ros-base` + cyclonedds 뿐이고 DSR 스택도
> `m0609_rg2_bringup` 도 없습니다(파일의 `TODO(Phase 3)` 주석). `compose.yaml` 의
> `robot-driver` 를 `--profile real` 로 띄우면 `package not found` 로 죽습니다.
> 그래서 이 확인은 **마스터 PC 호스트**(`~/cobot2_ws`, 교육 환경과 같은 빌드)에서
> 하고, 이번 주 로봇 스택은 호스트에서 돌립니다([작전 계획 §2](../planning/operation-plan-2026-09-04.md)).
> 이미지 성문화는 발표 뒤입니다.

## 이 문서가 정하지 않는 것

- **모션 타임아웃 구체값** — ADR 0002 미결정. DSR 실측 후입니다. estop
  예산과 분리한다는 것만 확정입니다.
- **`RobotCommandResult`·`RobotSnapshot` 의 필드 구성** — **이미 정해졌습니다.**
  ADR 0003 결과 1 의 구현이 들어왔고 `test_robot_command_result_fields_match_adr_0003`
  ·`test_robot_snapshot_fields_match_adr_0003` 이 ADR 에 붙들어 둡니다. 바꾸려면
  ADR 을 먼저 고칩니다.
- **P&P(파지 실행)** — ADR 0003 결정 4(범용 motion 서비스 금지)와 작전 계획
  §2 가 착수 시점을 따로 정해 두었습니다. Phase 3 게이트 항목이 아닙니다.
- **합격/불합격 판정** — 이 문서는 상태만 적습니다. 게이트를 여는 것은
  실측이고, 실측은 마스터 PC 입니다.
