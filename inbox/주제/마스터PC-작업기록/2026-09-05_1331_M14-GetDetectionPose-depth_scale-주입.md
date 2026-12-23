# 2026-09-05 13:31 — M14 `GetDetectionPose` 라이브 — **`depth_scale` 미설정으로 거부 → M11-f 원문 값 0.001 주입 → 응답 성립. 자 대조는 대기** (vision `73db175d212b` · camera `3753eecda0d0` · main `38c471d`)

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC(`rokey-mst2`), 맥마클2(Claude Code) |
| `git rev-parse --short HEAD` | `38c471d` (관측 시점) |
| **판정** | **부분.** 서비스 왕복은 성립(`success=True`, `has_position=True`, `trace='depth_scale=0.001'`). **자로 잰 거리와의 대조는 사람 대기** |
| `depth_scale` 출처 | [M11-f](2026-09-05_1313_M11f-camera-프레임.md) 컨테이너 안 `rs-enumerate-devices -o` 의 **Depth Units 기본값 `0.001`** — 추측 아님 |
| 주입 방식 | `ros2 param set /detection_node depth_scale 0.001` — **런타임만.** `ros2/rokey_p2_bringup/config/default.yaml` 은 안 고쳤다(항목 자체가 없음). `vision` 컨테이너를 재생성하면 다시 0.0 이다 |
| **결정 항목** | `default.yaml` 에 `depth_scale: 0.001` 을 박을지 — RFC 0001 이 「CameraInfo 에 없으니 0.001 을 가정하지 말라」고 한 자리인데 이제 실측값이 있다. 임재범 |
| 주의 | 아래 응답의 물체는 **제외 클래스 스패너(`hammer` 로 오검출)** 다. M14 판정에 쓰지 않는다 — 파이프라인 확인용 |

---

## 1. 첫 호출 — 거부 (13:31:06)

```console
$ ros2 service call /rokey/vision/get_detection_pose rokey_p2_interfaces/srv/GetDetectionPose "{detection_id: '', label: 'hammer', max_age_ms: 0.0}"
response:
GetDetectionPose_Response(success=False, detection=Detection(detection_id='', label='', confidence=0.0, ..., has_position=False, position=Point(x=0.0, y=0.0, z=0.0)),
  stamp=Time(sec=0, nanosec=0),
  trace='depth_scale parameter is unset; it is not in CameraInfo and must not be assumed (RFC 0001)')
$ ros2 param get /detection_node depth_scale
Double value is: 0.0
$ ros2 param get /detection_node aligned_depth_topic
String value is: /camera/camera/aligned_depth_to_color/image_raw
$ ros2 param get /detection_node min_confidence
Double value is: 0.5
```

`detection_node.py:78-82` 가 기본값을 일부러 0.0 으로 두고(「0.001 must not be assumed」), `:204` 에서 **호출 시점에** 읽는다 — 그래서 재기동 없이 `param set` 이 먹는다.

## 2. 주입 (13:32:29)

```console
$ ros2 param set /detection_node depth_scale 0.001     # M11-f 컨테이너 -o 원문: Depth Units 기본 0.001
Set parameter successful
$ ros2 param get /detection_node depth_scale
Double value is: 0.001
```

## 3. 응답 — 원문 (13:33, 재시도 1회 만에)

검출이 간헐적(42%)이라 「최신 프레임에 hammer 없음」이 한 번 나온 뒤 성공했다.

```console
$ ros2 service call /rokey/vision/get_detection_pose rokey_p2_interfaces/srv/GetDetectionPose "{detection_id: '', label: 'hammer', max_age_ms: 0.0}"
  (직전 시도) success=False trace="no detection labelled 'hammer' in the latest frame"
response:
GetDetectionPose_Response(success=True,
  detection=Detection(detection_id='1788582790.628197021:0', label='hammer', confidence=0.661664605140686,
    x=0.1974295973777771, y=0.0025427360087633133, width=0.0877542495727539, height=0.5013706088066101,
    has_position=True, position=Point(x=-0.12461855033929732, y=-0.0712209865134405, z=0.341)),
  stamp=Time(sec=1788582790, nanosec=628197021), trace='depth_scale=0.001')
```

카메라 좌표(m): **x −0.125, y −0.071, z 0.341** → 카메라에서 물체까지 직선거리 **0.370 m**, 광축 방향 **0.341 m**. `z` 가 소수 셋째 자리에서 끝나는 것은 정렬 깊이 `uint16` × 0.001 그대로라서다.

## 4. 남은 것 — 사람

잠정 4종을 놓은 뒤 그 중 하나(예: `bolt`)로 같은 호출 → 응답 `position` 과 **카메라 렌즈에서 그 물체까지 자로 잰 거리**를 한 번 대조. 기록에 자 값·응답 값·차이. 대조 전에는 「맞다」고 적지 않는다.

## 판정

- 결과: **부분 — 파이프라인 성립, 대조 대기**
- 무엇을 보고: 거부 원문·파라미터 원문·주입 뒤 응답 원문
- 정하지 않는 것: 응답 거리의 정확도, `default.yaml` 반영 여부
