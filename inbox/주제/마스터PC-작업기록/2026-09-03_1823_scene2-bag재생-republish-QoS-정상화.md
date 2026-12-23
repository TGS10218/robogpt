# 2026-09-03 18:23 — scene2 bag 재생과 republish QoS 정상화

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC, Claude Code CLI |
| 작업 시점 `git rev-parse --short HEAD` | `adc7f0c` (`main`) |
| `ROS_DOMAIN_ID` | `60` |
| bag | `~/rokey_bags/rokey_p2_phase15_scene2_1914` (11.9 GiB, 92.19초, 11,055 msg) |
| 판정 | **통과 — 29.9 Hz 연속, 루프 경계 통과 확인** |
| 부수 발견 | **`~/temp/bag_qos.yaml`의 전제가 프롬프트와 다름**, **`vision` 이미지가 8시간 낡은 빌드** |

경로는 폴더 규칙에 따라 `~/`로 줄였습니다. 그 외 출력은 원문입니다.

---

## 시킨 것 (프롬프트 원문)

````
# 마스터 PC 작업 — rosbag 재생 및 image_transport republish QoS 불일치 해결과 정상화

> 목적: `rosbag2_player`와 `image_transport republish` 간의 QoS 비호환(RELIABILITY_QOS_POLICY) 에러를 해결하고, 압축 이미지 토픽이 30 Hz로 정상 발행되는지 확인한다.
> 관련 문서: `docs/operations/phase2-gate.md` §앞선 진단이 틀렸습니다

## 1. 현상 및 원인
- `rosbag2_player`는 `--qos-profile-overrides-path`를 통해 토픽을 `BEST_EFFORT`로 발행하고 있습니다.
- 반면 `image_transport republish`는 기본값인 `RELIABLE`로 구독하고 있어, DDS 정책 불일치로 메시지가 0건 수신(드롭)되고 아래 경고가 발생합니다:
  `[WARN] ... offering incompatible QoS. No messages will be sent to it. Last incompatible policy: RELIABILITY_QOS_POLICY`
- bag 파일 재생 시 `--loop`가 누락되어 재생이 곧바로 종료되거나 키보드 입력 간섭이 발생하고 있습니다.

## 2. 수행할 작업 절차

1. **기존 프로세스 확인 및 정리**
   - 현재 실행 중인 `republish`와 `rosbag2_player` 프로세스를 확인하고 모두 안전하게 종료하세요 (`pkill -f republish`, `pkill -f rosbag2`).

2. **QoS 오버라이드 설정 확인**
   - bag 재생용 QoS 오버라이드 YAML(`~/temp/bag_qos.yaml` 또는 `~/rokey_qos_override.yaml`)에 `/camera/camera/color/image_raw`가 `reliability: best_effort` 및 `durability: volatile`로 설정되어 있는지 확인하세요.

3. **올바른 QoS 오버라이드로 `republish` 실행**
   - `republish` 구독 시 반드시 파라미터 오버라이드를 적용하여 실행하세요:
     ```bash
     ros2 run image_transport republish \
       --ros-args -p in_transport:=raw -p out_transport:=compressed \
       -r in:=/camera/camera/color/image_raw \
       -r out/compressed:=/camera/camera/color/image_raw/compressed \
       -p "qos_overrides./camera/camera/color/image_raw.subscription.reliability:=best_effort"
     ```
   - 기동 로그에서 `The 'in_transport' parameter is set to: raw`, `The 'out_transport' parameter is set to: compressed`가 찍히는지 확인하세요.

4. **루프 옵션을 포함한 `ros2 bag play` 실행**
   - 끊기지 않고 연속 재생되도록 `--loop` 플래그를 붙여 실행하세요:
     ```bash
     ros2 bag play ~/rokey_bags/rokey_p2_phase15_scene2_1914 \
       --qos-profile-overrides-path ~/temp/bag_qos.yaml --loop
     ```

5. **판정 및 검증**
   - 새 셸에서 토픽 주파수를 실측하여 판정하세요:
     ```bash
     ros2 topic hz /camera/camera/color/image_raw/compressed
     ```
   - **성공 기준**: `average rate: ~30.0 Hz`로 끊김 없이 수신되는지 확인.

## 3. 기록
- 작업 완료 후 실행 명령과 `topic hz` 출력 결과를 `inbox/주제/마스터PC-작업기록/`에 남겨주세요.
````

---

## 1단계 — 기존 프로세스 정리

`republish`와 bag player가 **각각 2개씩** 떠 있었습니다. scene2가 `--loop` 없이
이미 기동돼 있었고, 14:42 세션의 1913 bag도 함께 돌고 있었습니다.

```console
$ pgrep -af 'republish|rosbag2|bag play'
294570 ros2 bag play ~/rokey_bags/rokey_p2_phase15_20260902_1913 \
       --qos-profile-overrides-path ~/rokey_qos_override.yaml --loop
295581 ros2 run image_transport republish --ros-args -p in_transport:=raw ...
295584 /opt/ros/jazzy/lib/image_transport/republish --ros-args ...
330690 ros2 run image_transport republish --ros-args -p in_transport:=raw ...
330693 /opt/ros/jazzy/lib/image_transport/republish --ros-args ...
332043 ros2 bag play ~/rokey_bags/rokey_p2_phase15_scene2_1914/ \
       --qos-profile-overrides-path ~/temp/bag_qos.yaml
```

### `pkill -f 'bag play'`가 자기 셸을 죽입니다

```console
$ pkill -f 'image_transport/republish'; pkill -f rosbag2; pkill -f 'bag play'; ...
(exit 144 — 명령이 중간에 끊김)
```

`pkill -f`는 **명령줄 전체**를 봅니다. `pkill -f 'bag play'`를 실행한 셸의
명령줄에도 `bag play`가 들어 있어 자기 자신이 매칭됩니다. `republish`는
종료됐지만 bag player 둘은 살아남았습니다. PID로 다시 죽였습니다.

```console
$ kill 294570 332043
$ pgrep -af 'republish|rosbag2_player|/ros2 bag'
(없음 - 전부 종료됨)
```

**`rosbag2`도 매칭되지 않습니다.** 프로세스 명령줄은 `ros2 bag play`라
`pkill -f rosbag2`로는 안 잡힙니다. 프롬프트의 두 `pkill` 중 하나는 무해하게
빗나가고 하나는 자기 셸을 죽입니다.

---

## 2단계 — QoS 오버라이드 확인: **프롬프트의 전제와 다릅니다**

```console
$ cat ~/temp/bag_qos.yaml
/camera/camera/color/image_raw:
  history: keep_last
  depth: 10
  reliability: reliable          ← best_effort 가 아닙니다
  durability: volatile
/camera/camera/aligned_depth_to_color/image_raw:
  history: keep_last
  depth: 10
  reliability: best_effort
  durability: volatile

$ cat ~/rokey_qos_override.yaml
/camera/camera/color/image_raw:
  history: keep_last
  depth: 10
  reliability: best_effort       ← 이쪽은 best_effort
  durability: volatile
/camera/camera/aligned_depth_to_color/image_raw:
  history: keep_last
  depth: 10
  reliability: best_effort
  durability: volatile
```

프롬프트 §1은 "`rosbag2_player`는 토픽을 `BEST_EFFORT`로 발행하고 있습니다"를
전제로 합니다. **`~/temp/bag_qos.yaml`을 쓰면 그 전제가 성립하지 않습니다** —
color 토픽이 `reliable`입니다.

파일을 고치지 않고 **프롬프트 4단계의 명령을 그대로** 실행했습니다. 결과는
아래처럼 정상이고, 그 이유는 QoS 호환 규칙입니다.

---

## 3단계 — republish 기동

```console
$ ros2 run image_transport republish \
    --ros-args -p in_transport:=raw -p out_transport:=compressed \
    -r in:=/camera/camera/color/image_raw \
    -r out/compressed:=/camera/camera/color/image_raw/compressed \
    -p "qos_overrides./camera/camera/color/image_raw.subscription.reliability:=best_effort"
republish pid 332363

[INFO] [1788427239.710664769] [image_republisher]: The 'in_transport' parameter is set to: raw
[INFO] [1788427239.710738070] [image_republisher]: The 'out_transport' parameter is set to: compressed
```

두 줄 모두 확인했습니다.

---

## 4단계 — bag 재생 (`--loop`)

```console
$ ros2 bag play ~/rokey_bags/rokey_p2_phase15_scene2_1914 \
    --qos-profile-overrides-path ~/temp/bag_qos.yaml --loop
bag play pid 332510

stdin is not a terminal device. Keyboard handling disabled.
[INFO] [1788427262.063051280] [rosbag2_player]: Set rate to 1
[INFO] [1788427262.065819840] [rosbag2_player]: Overriding QoS profile for topic /camera/camera/aligned_depth_to_color/image_raw
[INFO] [1788427262.066292143] [rosbag2_player]: Overriding QoS profile for topic /camera/camera/color/image_raw
[INFO] [1788427262.068745282] [rosbag2_player]: Adding keyboard callbacks.
[INFO] [1788427262.068761723] [rosbag2_player]: Press SPACE for Pause/Resume
[INFO] [1788427262.069971061] [rosbag2_player]: Playback until timestamp: -1
```

**`RELIABILITY_QOS_POLICY` 경고는 나오지 않았습니다.**
`nohup`으로 띄워 stdin이 터미널이 아니므로 키보드 핸들링도 자동으로 꺼집니다 —
프롬프트가 말한 "키보드 입력 간섭"이 구조적으로 막힙니다.

### bag 정보

```console
$ ros2 bag info ~/rokey_bags/rokey_p2_phase15_scene2_1914
Bag size:          11.9 GiB
Storage id:        mcap
Duration:          92.187386551s
Messages:          11055
Topic information: Topic: /camera/camera/aligned_depth_to_color/camera_info | Count: 2763
                   Topic: /camera/camera/aligned_depth_to_color/image_raw   | Count: 2763
                   Topic: /camera/camera/color/camera_info                  | Count: 2764
                   Topic: /camera/camera/color/image_raw                    | Count: 2764
                   Topic: /camera/camera/extrinsics/depth_to_color          | Count: 1
```

1913 bag(9.7초)과 달리 **92초**입니다. `compressed` 토픽이 없는 것은 동일합니다.

---

## 5단계 — 판정

```console
$ ros2 topic hz /camera/camera/color/image_raw/compressed
average rate: 29.129
	min: 0.014s max: 0.070s std dev: 0.01332s window: 32
average rate: 29.882
	min: 0.014s max: 0.070s std dev: 0.01103s window: 63
average rate: 29.845
	min: 0.014s max: 0.070s std dev: 0.01032s window: 94
average rate: 29.857
	min: 0.014s max: 0.070s std dev: 0.01001s window: 124
average rate: 29.932
	min: 0.014s max: 0.070s std dev: 0.00959s window: 155
average rate: 29.940
	min: 0.014s max: 0.070s std dev: 0.00904s window: 185
```

### 루프 경계 통과 확인

bag 길이가 92초입니다. 재생 **137초 경과** 시점에 다시 쟀습니다.

```console
$ ros2 topic hz /camera/camera/color/image_raw/compressed   # 재생 137초 경과
average rate: 29.464
	min: 0.014s max: 0.057s std dev: 0.00982s window: 32
average rate: 29.981
	min: 0.006s max: 0.064s std dev: 0.01165s window: 63
average rate: 29.662
	min: 0.006s max: 0.064s std dev: 0.01194s window: 92
average rate: 29.887
	min: 0.004s max: 0.088s std dev: 0.01283s window: 123
```

**`--loop`가 실제로 돕니다.** 경계에서 끊기지 않습니다.

### 실제로 맺어진 QoS — `reliable`이어도 되는 이유

```console
$ ros2 topic info -v /camera/camera/color/image_raw
Publisher count: 1
Node name: rosbag2_player
  Reliability: RELIABLE          ← bag_qos.yaml 이 만든 값
  History (Depth): KEEP_LAST (10)
  Durability: VOLATILE
Subscription count: 2
Node name: detection_node
  Reliability: RELIABLE
  History (Depth): KEEP_LAST (10)
  Durability: VOLATILE
Node name: image_republisher
  Reliability: BEST_EFFORT       ← 우리가 준 오버라이드
  History (Depth): KEEP_LAST (10)
  Durability: VOLATILE
```

**RELIABLE 발행자는 BEST_EFFORT 구독자와 매칭됩니다.** DDS는 제공(offered)이
요청(requested)보다 강하면 호환으로 봅니다. 안 되는 조합은 그 반대,
**BEST_EFFORT 발행자 + RELIABLE 구독자**입니다(14:42 기록이 겪은 것).

즉 이번 성공의 결정적 요인은 bag 쪽 `reliability` 값이 아니라
**republish 구독에 준 `qos_overrides`** 입니다. 그게 있으면 bag이
`reliable`이든 `best_effort`든 둘 다 흐릅니다.

### end-to-end (브라우저 경로)

```console
$ curl -c jar -X POST -H "X-Operator-Token: <TOKEN>" http://localhost:3000/api/stream-session
$ curl -b jar --max-time 5 http://localhost:3000/stream/camera.camera.color.image_raw.compressed
프론트 프록시 프레임(5초): 150  /  30945354 바이트
```

scene2로 바꾼 뒤에도 브라우저 경로가 그대로 삽니다.

---

## 부수 발견 — `vision` 이미지가 8시간 낡은 빌드입니다

위 `topic info -v`에 `detection_node`가 **RELIABLE + KEEP_LAST(10)** 으로
구독한다고 찍혀 있습니다. 저장소 코드는 다릅니다.

```console
$ grep -n 'BEST_EFFORT\|depth=' ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py
35:        reliability=QoSReliabilityPolicy.BEST_EFFORT,
37:        depth=1,

$ git log --format='%h %ad %s' --date=iso-strict -S'BEST_EFFORT' -- ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py
dee2430 2026-09-02T15:26:39+00:00 feat: detection_node 에 매퍼를 배선하고 QoS 를 양단 동시에 맞춘다

$ docker image inspect rokey_p2_b2-vision --format '{{.Created}}'
2026-09-02T16:27:05.854408423+09:00        (= 07:27 UTC)
```

이미지 07:27 UTC, 코드 15:26 UTC — **이미지가 8시간 먼저** 만들어졌습니다.

**14:42 기록이 0단계에서 지적한 바로 그 문제이고, 아직 안 고쳐졌습니다.**
그때는 `stream-relay`·`stream-gateway`·`frontend` 셋만 재빌드했고 `vision`은
대상이 아니었습니다.

이번 작업에는 영향이 없습니다 — 우리 경로는 `image_republisher`이고,
`detection_node`는 bag이 `reliable`로 발행하는 덕에 우연히 매칭돼 있습니다.
**bag을 `best_effort`(`~/rokey_qos_override.yaml`)로 돌리면 `detection_node`는
0건이 됩니다.** 그때는 증상이 "검출이 안 된다"로 나옵니다.

---

## 판정

- 결과: **통과**
- 무엇을 보고 그렇게 판정했나: `/camera/camera/color/image_raw/compressed`가
  29.1~29.9 Hz로 수신되고, 92초 루프 경계를 넘긴 137초 시점에도 29.9 Hz입니다.
  `RELIABILITY_QOS_POLICY` 경고는 나오지 않았고, 프론트 프록시로 5초에
  150프레임이 나옵니다.

## 다음 사람에게

1. **`~/temp/bag_qos.yaml`의 color 토픽이 `reliable`입니다.** 프롬프트 §1의
   전제("player가 BEST_EFFORT로 발행")와 다릅니다. 지금은 동작하지만
   `~/rokey_qos_override.yaml`과 값이 달라 **어느 쪽을 쓰느냐로 결과가
   갈립니다.** 파일은 고치지 않았습니다 — 어느 쪽이 의도인지 확인이 필요합니다.

2. **`vision` 이미지를 재빌드해야 합니다.** 위 부수 발견 참조.
   지금은 bag이 `reliable`이라 우연히 가려져 있습니다.

3. **`pkill -f 'bag play'`를 쓰지 마세요.** 자기 셸을 죽입니다.
   `pkill -f rosbag2`는 아무것도 안 잡습니다(명령줄이 `ros2 bag play`).
   `pgrep -af '/ros2 bag'`로 PID를 보고 `kill <PID>` 하세요.

4. **아직 확인 못 한 것 — scene2 영상의 내용.** 프레임이 30 Hz로 흐르는 것만
   확인했고 무엇이 찍혔는지는 보지 않았습니다.

5. 현재 재생 중인 것은 **scene2(92초, `--loop`)** 입니다. 1913 bag은 이 작업에서
   종료했습니다. `pgrep -af '/ros2 bag|republish'`로 확인하고 정리하세요.
