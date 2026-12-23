# 클릭은 셔터가 아니다 — 스트리밍 원형 버퍼 역추적

웹에서 상자를 누르는 순간 카메라를 한 장 찍는 구조가 **아닙니다.**
카메라는 이미 ~30 Hz로 밀고 있고, 클릭은 **그 흐름 안의 한 주소를 되짚습니다.**

숫자·함수의 정본은 코드입니다. 이 문서는 그 경로를 한 장으로 그립니다.

| 이 문서 | 아닌가 |
| --- | --- |
| 지금 코드가 하는 일 | 새 ROS 필드·온디맨드 캡처 API |
| 왜 좌표가 흔들릴 수 있는가 | 캘리브레이션 실값 |

관련: [파지 알고리즘](grasp-algorithm.md) · [레슨런 0909 §8](../lessons/0909.md) · ADR 0004 개정 ⑦.

---

## 1. 온디맨드 스냅샷이 아닌 것

클릭 경로에는 셔터 서비스가 없습니다. `GetGraspCandidates`는 새 사진을 찍지
않고, 이미 캐시에 있는 **그 stamp의 aligned depth**로 점구름을 만듭니다.

| | 스냅샷(안 함) | 원형 버퍼 역추적(함) |
| --- | --- | --- |
| 클릭 순간 | 카메라 트리거 | 아무 트리거 없음 |
| 웹이 보내는 것 | 좌표 또는 「지금 찍어」 | `{detection_id}` 만 |
| 서버가 찾는 것 | 최신 프레임 | `detection_id`가 가리키는 **그** 프레임 |
| 짝이 없으면 | 최신으로 대체 | `success=false`. 가까운 stamp로 바꾸지 않음 |

`detection_id`는 물체 이름이 아닙니다.
[`mapper.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/mapper.py)가 붙이는
`{sec}.{nanosec:09d}:{index}` — **한 장의 시각과, 그 장 안의 몇 번째 상자**입니다.

화면이 그 상자를 그릴 때 이미 그 프레임은 수십 ms 전의 것입니다. POST가
도착할 때는 **수백 ms**가 더 지나 있습니다. 그래서 최신 한 장만 보면
클릭한 id는 이미 없습니다.

---

## 2. 누가 몇 장을 들고 있나

카메라는 계속 밀어냅니다. **검출 배열**과 **aligned depth**는 값이 달라서
창을 같은 숫자로 두면 안 됩니다.

| 층 | 무엇 | 창 | 코드 |
| --- | --- | --- | --- |
| 비전 노드 | stamp → aligned depth + CameraInfo | **3 s** (`ceil(3×30)+30` 장, 슬랙 1 s) | `FrameCache(size=CLICK_LOOKBACK_FRAMES)` |
| 비전 노드 | stamp → 그 장의 `DetectionArray` | 위와 같음 | `DetectionHistory` |
| web-api | 웹이 받은 검출 배열, id로 조회 | **`ROKEY_DETECTION_TTL_SECONDS`** (장 수는 `frames_to_cover_ttl`) | `DetectionRegistry` |
| PLAN | `GetGraspCandidates.max_age_ms` | YAML 200 ms를 클릭 창까지 넓히되 **3 s를 넘기지 않음** | `with_click_window` |

깊이 한 장은 메가바이트입니다. 레지스트리의 검출 배열은 작습니다. 그래서
TTL을 60 s로 두면(#641) 웹은 그 id를 아직 알고, 노드 깊이 캐시는 이미
버렸습니다. 그때 `max_age_ms`까지 60 s로 넓히면 신선도는 통과하고 실패
문구는 「그 stamp의 깊이가 없다」가 됩니다. 지금은 PLAN 예산을 깊이 창에
맞춰 잘라, 그 경우는 **stale**로 거절합니다.

`GetDetectionPose`의 기본 신선도(`DEFAULT_MAX_AGE_MS = 200`)는 그대로입니다 —
포즈 질문은 「방금」이고, 클릭 파지는 「화면이 보여 준 그 장」입니다.

깊이 입력은
`/camera/camera/aligned_depth_to_color/image_raw` 만입니다.
`depth/image_rect_raw`는 금지입니다.

stamp는 **완전 일치**만 답합니다. 최신 색깔 + 최신 깊이를 짝지으면 움직이는
장면에서 그럴듯한 잘못된 점이 나옵니다.

```mermaid
sequenceDiagram
  participant Cam as 카메라 ~30 Hz
  participant Node as detection_node
  participant Buf as FrameCache 3s 창
  participant Hist as DetectionHistory 3s 창
  participant Web as 화면
  participant API as POST pick_and_place

  loop 스트림
    Cam->>Node: color + aligned depth + CameraInfo
    Node->>Buf: stamp 키로 깊이·내부파라미터
    Node->>Hist: stamp 키로 DetectionArray
    Node->>Web: /rokey/detections<br/>id = sec.nanosec:index
  end

  Note over Web: 운영자가 보는 상자는<br/>이미 수백 ms 전 프레임
  Web->>API: {detection_id} 만
  API->>Node: GetGraspCandidates(detection_id)
  Node->>Hist: id에서 stamp 파싱, 그 장 찾기
  Node->>Buf: 같은 stamp의 깊이
  alt 창 밖이거나 stamp 짝 없음
    Node-->>API: success=false
  else
    Node->>Node: 그 깊이로 점구름 · 파지 후보
    Node-->>API: GraspCandidate[] header.stamp = 그 장
  end
```

---

## 3. 이 창에서 좌표가 어긋나는 세 갈래

역추적이 맞더라도, **그 장의 시각**을 끝까지 들고 가지 않으면 점이 이동합니다.

1. **클릭 지연.** 화면 id → HTTP → 레지스트리 → 서비스. 깊이 창(3 s)을
   넘기면 stale / 캐시 미스입니다. 최신 물체로 바꿔 답하지 않습니다.
2. **TF 버퍼 만료.** 후보는 `header.stamp`에 그 장의 시각을 복사합니다.
   worker는 그 stamp로 `camera → base`를 조회합니다(ADR 0004 ⑦, `Time(0)` 금지).
   버퍼가 사슬보다 짧으면 후반 단계에서
   `Lookup would require extrapolation into the past` — [레슨런 0909 §8](../lessons/0909.md).
   지금 worker 캐시는 60 s (`TF_CACHE_S`). **stamp 고정과 버퍼 수명은 짝**입니다.
3. **로봇 미세 진동.** 같은 점을 `Time(0)`(최신 TF)으로 올리면, 찍힌 순간의 팔이
   아니라 **지금** 흔들린 팔이 좌표에 섞입니다. eye-in-hand에서는 그 오차가
   그리퍼에 그대로 갑니다.

점구름은 「지금 책상」이 아니라 **클릭된 사진의 책상**입니다. 그 사이 물체나
팔이 움직였으면, 기하가 맞아도 집은 자리는 빈자리일 수 있습니다.
