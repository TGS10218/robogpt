# 2026-09-04 21:20 — M9-d: 특이점을 벗어나 잰다 · **`home()` 이 완료를 안 기다린다 확정**

**`web-api` 이미지 `1da6dc4b712e`. `vision` 이미지 `73db175d212b`.**

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC, 마스터(클코) |
| `git rev-parse --short HEAD` | `853b449` |
| **★ `home()` 완료 대기 여부** | **확정 — 기다리지 않습니다.** 응답 0.014초, 실제 이동 **약 4.3초** |
| **home 왕복 실측** | **약 4.8초** (관절 `[0,0,90,0,90,0]` → home) |
| `jog` | **움직입니다.** 특이점 경고 0. 그런데 **여전히 503 「거리 미달」** |
| split-brain | **타임아웃으로는 유발 불가.** 대신 **더 분명한 형태**가 나왔습니다 |

**제어 평면 계약을 건드리지 않았습니다.** allowlist 는 넷 그대로이고,
자세 이동은 **DSR 자체 서비스**로 했습니다(시험 준비).

---

## 1. 특이점을 벗어나는 수단

`--show-args` 에 초기 자세 인자가 없습니다.

```console
$ ros2 launch m0609_rg2_bringup bringup.launch.py --show-args
    'mode'   virtual | real          (default: 'virtual')
    'host'   (default: '192.168.1.100')
    'port'   (default: '12345')
    'rt_host'(default: '192.168.137.50')
    'camera' true | false            (default: 'false')
    'rviz'   (default: 'true')
```

그래서 부관 지시 2)대로 **DSR 이 제공하는 서비스**를 썼습니다.

```console
$ ros2 service list | grep -i 'move_joint\|jog\|move_home'
/dsr01/dsr_controller2/motion/jog
/dsr01/dsr_controller2/motion/jog_multi
/dsr01/dsr_controller2/motion/move_home
/dsr01/dsr_controller2/motion/move_joint
/dsr01/dsr_controller2/motion/move_jointx

$ ros2 service type /dsr01/dsr_controller2/motion/move_joint
dsr_msgs2/srv/MoveJoint
```

**쓴 명령 원문입니다.**

```console
$ ros2 service call /dsr01/dsr_controller2/motion/move_joint dsr_msgs2/srv/MoveJoint \
    "{pos: [0.0, 0.0, 90.0, 0.0, 90.0, 0.0], vel: 30.0, acc: 30.0, time: 0.0, \
      radius: 0.0, mode: 0, blend_type: 0, sync_type: 0}"
response:
dsr_msgs2.srv.MoveJoint_Response(success=True)
```

### a) 관절값이 0 이 아닌 것 확인

```console
$ ros2 topic echo --once /dsr01/joint_states --field position
array('d', [0.0, 0.0, 1.5707963267950003, 0.0, 1.5707963267950003, 0.0])   # rad = 0,0,90°,0,90°,0

$ grep -c 'NOT pass in singular' <bringup 로그>
0
```

**특이점 경고가 사라졌습니다.**

웹에서도 같은 자세가 보입니다(관측 창 오염을 피하려고 `web-api` 를 재시작해
토픽과 정렬한 뒤 쟀습니다 — 부관 주의사항).

```console
  웹=463 토픽=477
  웹=499 토픽=513
  rev=535  motion=idle  joints=[0.00, 0.00, 90.00, 0.00, 90.00, 0.00]  tcp=[368.0, 6.2, 425.0, 45.0, 180.0, 45.0]
```

## 2. ★ `home` — 응답 0.014초, 이동 4.3초

```console
$ POST /api/robot/commands {"command_id":"m9d-home-1","kind":"home"}
{"ok":true,"command_id":"m9d-home-1","message":"move_home completed"}
  HTTP 200 time_total=0.005486s
  === HTTP 왕복 0.014초
```

**응답 뒤에 로봇이 움직였습니다.**

```console
  t= +0.00s rev=669 motion=idle    joints=[0.0, 0.0, 90.0, 0.0, 90.0, 0.0]
  t= +0.42s rev=673 motion=moving  joints=[0.0, 0.0, 89.6, 0.0, 89.6, 0.0]
  t= +0.86s rev=678 motion=moving  joints=[0.0, 0.0, 82.2, 0.0, 82.2, 0.0]
  t= +1.72s rev=686 motion=moving  joints=[0.0, 0.0, 58.6, 0.0, 58.6, 0.0]
  t= +2.59s rev=695 motion=moving  joints=[0.0, 0.0, 34.6, 0.0, 34.6, 0.0]
  t= +3.46s rev=703 motion=moving  joints=[0.0, 0.0, 10.7, 0.0, 10.7, 0.0]
  t= +4.32s rev=712 motion=moving  joints=[0.0, 0.0,  0.0, 0.0,  0.0, 0.0]
  t= +4.76s rev=716 motion=idle    joints=[0.0, 0.0,  0.0, 0.0,  0.0, 0.0]
```

> **★ 부관이 지정한 조건이 걸렸습니다.** 응답이 0.014초인데 관절이 그
> **뒤에** 움직였습니다. **`home()` 이 완료를 기다리지 않는다가
> 확정입니다.** `dsr.py:104-117` 에 도달 폴링이 없다는 코드 관찰이 실측으로
> 확인됐습니다.

### home 왕복 실측 — **약 4.8초**

명령 시각부터 `motion` 이 `idle` 로 돌아온 `t=+4.76s` 까지입니다.
관절 3·5 축이 각 90° 이동한 경우입니다.

> **이 값을 그대로 타임아웃 근거로 쓰기 전에 읽을 것.** 이동량에 비례합니다.
> 90°/90° 에서 4.8초이므로 최대 이동은 더 깁니다. 그리고 **`home()` 이
> 기다리지 않으므로 이 시간은 `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` 가
> 실제로 재는 구간이 아닙니다** — 그 타임아웃은 응답을 기다리는 상한인데
> 응답이 0.014초에 옵니다.

## 3. `jog` — 움직이지만 실패로 보고합니다

특이점을 벗어난 자세에서 웹으로 발행했습니다.

```console
jog 전   joints=[0.00, 0.00, 90.00, 0.00, 90.00, 0.00]  tcp z=425.0
$ POST {"command_id":"m9d-jog-1","kind":"jog","axis":"z","distance":1.0,"speed_ratio":0.2}
{"ok":false,"code":"command_failed","message":"jog did not reach the requested distance"}
  HTTP 503 time_total=0.630074s
jog 후   joints=[-0.00, 0.17, 85.21, 0.00, 94.62, 0.00]  tcp z=454.6
  특이점 경고 증가분: 0
```

**요청 1.0 에 실제 이동 29.6 인데 「거리 미달」입니다.**

두 번째 jog 중 관측입니다.

```console
  t=+0.00s  rev=1414  idle  z=454.6
  t=+0.45s  rev=1415  idle  z=454.6      ← jog 진행 중, 관측 정지
  t=+0.68s  rev=1415  idle  z=454.6
  t=+0.92s  rev=1418  idle  z=484.1      ← jog 끝난 뒤 한 번에 반영
  t=+2.94s  rev=1438  idle  z=484.1
```

**jog 가 도는 동안 `revision` 이 멈추고 `motion` 이 `idle` 로 보입니다.**
`home` 때는 `moving` 이 보였습니다. 관측 경로가 `jog` 중에만 막힙니다.

**원인은 정하지 않습니다.** `dsr.py` 의 `observe()` 가
`_motion_lock.acquire(blocking=False)` 를 쓰고 `jog()` 가 그 락을 폴링
내내 잡는다는 코드 사실은 있으나, 그것이 폴링 실패까지 설명하는지는
확인하지 않았습니다.

## 4. split-brain — 타임아웃으로는 못 만듭니다

`.env` 를 바꿔 시도했습니다. **변경과 되돌림 둘 다 기록합니다.**

```console
변경 전  40:ROKEY_MOTION_RESULT_TIMEOUT_SECONDS=20
변경 후  40:ROKEY_MOTION_RESULT_TIMEOUT_SECONDS=1
$ docker exec ... echo $ROKEY_MOTION_RESULT_TIMEOUT_SECONDS
1
```

```console
$ POST {"command_id":"sb-home-1","kind":"home"}
{"ok":true,"command_id":"sb-home-1","message":"move_home completed"}
  HTTP 200 time_total=0.006211s

  t= +0.00s  idle    j3=90.0
  t= +0.42s  moving  j3=89.7
  t= +2.15s  moving  j3=47.3
  t= +4.30s  moving  j3=0.0
  t= +4.73s  idle    j3=0.0
```

**타임아웃 1초인데 발동하지 않았습니다.** `home` 이 0.006초에 응답하므로
**기다리는 구간 자체가 없습니다.**

```console
되돌림  40:ROKEY_MOTION_RESULT_TIMEOUT_SECONDS=20
$ diff <변경 전 사본> .env      # 출력 없음 = 원상 복귀
$ docker exec ... echo $ROKEY_MOTION_RESULT_TIMEOUT_SECONDS
20
```

### 대신 나온 것이 더 분명합니다

부관이 물은 것은 **「상위가 실패로 보고한 뒤 하위가 계속 움직이는가」**
였습니다. 실측은 그보다 나쁜 형태입니다.

> **상위가 「완료」로 보고한 뒤 하위가 4.3초 더 움직입니다.**

`{"ok":true,"message":"move_home completed"}` 를 받은 시점에 로봇은
90° 자세에 그대로 있고, 그 뒤에 움직여 4.3초 만에 도착합니다. **운영자는
끝났다고 믿는데 로봇이 가고 있습니다.** 실패 보고보다 위험한 쪽입니다.

## 판정

- **★ `home()` 은 완료를 기다리지 않습니다 — 확정.** 오퍼스5 T8 근거입니다
- **home 이동 시간 약 4.8초**(90°/90°). 다만 타임아웃이 재는 구간이
  아닙니다(§2 단서)
- **`jog` 는 특이점 밖에서 움직입니다.** 그런데 완료 판정이 실패하고,
  `jog` 중에는 관측이 멈추며 `idle` 로 보입니다
- **split-brain 은 타임아웃으로 만들 수 없고, 「완료 보고 후 이동」 형태로
  이미 존재합니다**
- `.env` 는 원상 복귀했습니다. 계약·allowlist 를 건드리지 않았습니다

## 다음 사람에게

1. **`ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` 는 지금 아무것도 지키지
   않습니다.** `home` 이 0.01초에 응답하므로 값이 20이든 1이든 같습니다.
   **값을 정하기 전에 「무엇을 기다릴 것인가」가 먼저입니다.**

2. **특이점 이탈은 `move_joint` 서비스로 합니다**(§1 원문). 제어 평면
   allowlist 가 아니라 DSR 자체 도구이고, 시험 준비 용도입니다.

3. **`jog` 중에는 웹이 `idle` 로 보입니다.** 실제로는 움직입니다. 이
   구간에 찍은 화면을 근거로 쓰지 마십시오.

4. **`home` 이 끝났는지 보려면 응답이 아니라 `motion` 이 `idle` 로
   돌아오는 것을 보십시오.**
