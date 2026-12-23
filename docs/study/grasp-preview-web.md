# 파지 ROI 미리보기를 웹에 띄우는 제안

이 문서는 **구현이 아니라 제안**입니다. HTTP·WS 필드를 여기서 정하지 않습니다.
파지 기하의 동작 설명은 [파지 알고리즘](grasp-algorithm.md)입니다.

| 이 문서 | 아닌가 |
| --- | --- |
| 지금 있는 미리보기 코드 · 웹에 붙일 때 막히는 곳 | 새 OpenAPI 필드 이름 |
| 문항과 권고 하나 | 프론트·백엔드가 당장 넣을 경로 |

---

## 1. 지금 있는 것

오프라인 하네스가 A1에서 쓰는 그림은 **검출 bbox ROI** 안의 occupancy 칸과
**1등 파지 하나**(시안 개구 · 마젠타 축 · 흰 손끝)입니다. 검색 ROI는 바꾸지
않습니다. 주변 프레임을 패딩해 보여 주던 것은 뺐습니다.

| 코드 | 역할 |
| --- | --- |
| [`geometry.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py) `propose_grasps` | 후보 목록. 그림을 안 그림 |
| [`scripts/grasp_from_bag.py`](../../scripts/grasp_from_bag.py) `render_roi_view` | ROI RGB 버퍼. 파일 안 씀 |
| 같은 파일 `encode_png` | 그 버퍼 → PNG 바이트 |
| [`scripts/view_grasp_preview.py`](../../scripts/view_grasp_preview.py) | 결과를 **받아** 보여 줌. `propose_grasps`를 다시 돌리지 않음 |

웹 연습 화면은 이미 카메라 MJPEG 위에 **검출 상자**를 그립니다
([`CameraStream.tsx`](../../web/frontend/components/CameraStream.tsx)).
파지 칸은 숫자입니다 — `width_m` · `quality` · `strategy`
([`shared/types.ts`](../../shared/types.ts) `GraspChosen`).

09-10 통신 SSOT 붙여넣기: **`GraspChosen`에 pose 없음.** 프론트는 좌표로
손가락을 투영할 수 없습니다.

---

## 2. 왜 지금 웹에 그 그림이 없는가

미리보기 PNG는 **관측 토픽이 아닙니다.** YOLO 상자와 달리 WS
`detections`에 occupancy 칸이 없고, 파지 텔레메트리에도 이미지가 없습니다.

산 카메라 스트림에 파지를 구워 넣으면, 화면이 **센서 사진**과 **방금 고른
계획**을 한 장으로 보여 줍니다. 이 저장소는 보낸 명령과 관측을 같은 칸에
두지 않습니다.

그래서 「코드는 있으니 `<img>`만 붙이면 된다」가 아닙니다. 붙이려면 **어디에
실어 줄지**가 규격 문항입니다.

---

## 3. 제안사항 — 파지 ready일 때 ROI 미리보기 한 장

연습 화면에 붙일 그림은 A1 뷰어와 같게 둡니다. 파지 상태가 `ready`일 때만
한 장이고, 산 카메라 MJPEG를 바꾸지 않습니다.

| | 제안 |
| --- | --- |
| 무엇이 보이나 | 검출 bbox ROI occupancy 칸 + 1등 시안 개구 · 마젠타 축 · 흰 손끝 |
| 언제 | 파지 텔레메트리가 `ready`이고 `chosen`이 있을 때. 그 전에는 빈 칸 |
| 어디에 | 카메라 패널 **옆(또는 아래)** 의 별도 `<img>`. 라이브 스트림과 칸을 나눔 |
| 그림은 누가 그리나 | 서버. `render_roi_view` + `encode_png` 재사용. 프론트가 선을 짐작하지 않음 |
| 어느 장인가 | 클릭한 `detection_id`의 캐시 프레임. 최신 한 장이 아님 ([클릭은 셔터가 아니다](click-frame-lookback.md)) |
| 규격 | 이미지를 실어 줄 경로가 **새 계약**. 아키텍트 규격 PR이 칸을 정한다 |

`GraspChosen`에 pose·UV를 몰래 넣지 않습니다. 숫자는 지금처럼 두고, 그림은
그 숫자와 **같은 후보**를 그린 PNG입니다.

흰 손끝이 ROI 가장자리에서 잘릴 수 있습니다. 검색 상자를 키우지 않기로
했으므로 웹도 그렇게 둡니다.

> [!WARNING]
> **4인 합의 대기** — 아래는 문항과 권고이지 계약이 아니다. `shared/` 에
> 필드·경로를 이 문서로 넣지 않는다.
>
> **문항.** 파지 `ready`일 때 ROI occupancy 미리보기 한 장을 연습 화면에
> 붙일 것인가.
>
> **권고.** 붙인다. 산 카메라 MJPEG에 굽지 않고, 검출 상자 옆(또는 아래)
> 패널로 둔다. 그림은 `render_roi_view` + `encode_png`를 재사용하고, stamp는
> 클릭한 `detection_id`의 캐시 프레임과 같게 한다. 실어 주는 칸(별도 이미지
> 경로인지, WS 필드인지)은 아키텍트 규격 PR이 정한다. `GraspChosen`에 pose를
> 몰래 넣지 않는다.

---

## 4. 규격이 열리기 전에 하지 말 것

- `shared/types.ts` · `shared/openapi.yaml`에 이미지 필드를 구현 PR로 추가하기
- 라이브 `/api/stream` JPEG를 파지 그림으로 바꾸기
- 프론트가 `width_m`만 보고 occupancy 칸을 짐작해 그리기

그 전까지 확인은
`python3 scripts/view_grasp_preview.py --bag … --golden … --depth-scale 0.001 --one-per-label`
입니다. PNG는 git에 넣지 않습니다.
