# 좌표 변환 두 경로 — 실습 곱셈과 `/tf` 조회

**실습 때 좌표 변환은 이미 끝나 있었다.** 교육
`Calibration_Tutorial`이 만든 것은 픽셀을 로봇 베이스로 보내는 변환
자체이고, 09-02 실측과 09-08 `/tf` 대조가 그 변환이 장비 위에 이미
서 있음을 확인했다. 지금 코드가 하는 일은 그 변환을 새로 푸는 것이
아니라, **이미 끝난 체인을 관측 stamp 로 조회하는 것**이다.

이 문서는 교육 실습의 행렬 곱과 현재 P2 의 `/tf` 조회를 같은 체인룰
위에서 비교한다. 수학은 [calibration.md](calibration.md)가 맡고, 여기는
**구현 경로가 어디서 갈라지는지**만 적는다.

## 1. 먼저 이 문장을 고정한다

실습 `verify.py`의 런타임 한 줄과 지금 워커의 lookup 은 **같은 변환을
다른 자리에서 읽는 것**이다.

```text
P_base = T_base←camera · P_camera
```

실습은 그 `T_base←camera` 를 매번 손으로 합성했다.

```text
T_base←camera = T_base←gripper · T_gripper←camera
```

- `T_gripper←camera` 는 실습 캘리브레이션의 산출물
  (`T_gripper2camera.npy`). 툴과 카메라 마운트가 바뀌지 않는 한
  **불변량**이다. 실습이 끝난 시점에 이미 파일로 있다.
- `T_base←gripper` 는 그 순간의 팔 자세. 실습은
  `get_current_posx()` 로 읽었다.

09-08 에 `/tf` 의 `base_link → camera_color_optical_frame` 이 조회되고
모션 중에도 따라가는 것이 확인됐다. URDF 장착값과 09-02 실측
TCP→camera 가 **1.2 mm** 안에서 맞았다
([grasp-practice-plan 2026-09-08](../planning/grasp-practice-plan-2026-09-08.md)
§3-3, 큐 53). 그 순간 「변환을 다시 짠다」는 안건은 닫혔다. 남은 일은
**이미 있는 체인을 어느 시각으로 읽느냐**이다.

hand-eye YAML 을 런타임이 안 읽는 것은 결함이 아니다. 그 값은 실습이
끝난 변환의 **대조본**으로 남는다
([`config/calibration/handeye_gripper2camera.yaml`](../../config/calibration/handeye_gripper2camera.yaml)).

## 1-1. 로컬 URDF 를 고쳐 다시 시험한 것은 낭비였다

**이미 완성된 좌표 변환이 있는데, 마스터 PC 로컬 로봇 URDF 를 수정하며
그 체인을 다시 맞추는 시험을 진행했다. 그 시험은 불필요했고, 프로젝트
기간을 낭비했다.**

실습 `verify.py` 가 픽셀을 베이스로 보내는 곱은 이미 있었고, 09-08 은
`/tf` 체인이 살아 있으며 실측과 1.2 mm 안에서 맞다고 닫았다. 그 다음
할 일은 관측 stamp 로 조회하는 것이었다. 로컬 `m0609_rg2_bringup` 의
`realsense_bracket.urdf.xacro` 를 고치며 변환이 「되는지」를 다시 증명하는
것은 두 번째 캘리브레이션을 여는 일이다. 이 저장소 밖의 그 패치·시험이
변환을 새로 만들어 낸 것이 아니다.

변환을 「아직 없다」고 가정하고 로컬 URDF 를 만지는 시험을 다시 열지
않는다.

## 2. 같은 체인룰

Eye-in-hand 에서 프레임 네 개는 실습과 지금이 같다. 표는
[calibration.md](calibration.md)와 같다.

```text
T_base←target = T_base←gripper · T_gripper←camera · T_camera←target
```

픽셀 `(u, v)` 와 depth `z` 에서 카메라 3D 를 복원하는 핀홀 역투영도
같다. 실습 `get_camera_pos()` 와 지금 파지 기하가 쓰는 식이다.

```text
x = (u - ppx) * z / fx
y = (v - ppy) * z / fy
```

갈리는 것은 **누가 `T_base←camera` 를 들고 있느냐**뿐이다.

## 3. 실습 경로 — 행렬을 직접 곱한다

위치: 교육 실습 [`DAY1-corecode`](../reference/DAY1-corecode/) 의
`Calibration_Tutorial` (`handeye_calibration.py`, `verify.py`). 원본에
가까운 요약은 [`docs/study/corecode.md`](../study/corecode.md).

| 단계 | 코드가 하는 일 | 산출 |
| --- | --- | --- |
| 수집 | `data_recording.py` 가 `get_current_posx()` 와 이미지를 쌍으로 저장 | `calibrate_data.json` |
| 캘리브레이션 | `cv2.calibrateHandEye`(Park). 두산 회전은 **ZYZ · 도** | `T_gripper2camera.npy` |
| 검증 | 클릭 → depth → 역투영 → `base2gripper @ gripper2cam` → `movel` | 팔이 그 점으로 가는지 |

런타임 곱은 `verify.py` 의 `transform_to_base` 한 함수다. 카메라 점에
1 을 붙여 동차로 만들고, 그 순간의 TCP 자세와 저장된 고정 행렬을
곱한다. 회전은 **지금 TCP 의 rx, ry, rz 를 그대로** 쓴다. 물체가 본
자세가 아니다.

실습 코드의 알려진 함정은 [calibration.md](calibration.md)에 있다.
이름과 방향이 어긋난 재할당, `square_size` 를 무시하는 상수 `25`,
보드 코너 수 불일치. 리뷰는 변수명이 아니라 **곱하는 순서와 역행렬
위치**를 본다.

## 4. 현재 경로 — URDF 가 체인을 세우고 `/tf` 를 조회한다

URDF 수정은 이 저장소에 없다. 마스터 PC 의 `m0609_rg2_bringup` 이
브라켓과 D435 를 `tool0` 에 붙이고, 카메라 bringup 이 그것을
`robot_state_publisher` 에 넣는다.
09-08 실측 체인:

```text
base_link ──(/tf, 관절)── link_6
           ──(/tf_static)── tool0
           ──  bracket_link
           ──  camera_bottom_screw_frame
           ──  camera_link
           ──  camera_color_frame
           ──  camera_color_optical_frame
```

움직이는 간선은 `base_link → link_6` 뿐이다. 카메라 장착은 전부
fixed 라, 팔이 움직이면 카메라 프레임이 따라간다. 정적 TF 발행 조각을
P2 가 따로 짤 필요가 없었던 이유다 — **실습·장착이 이미 세워 둔
체인**을 bringup 이 발행하고 있었다.

RealSense 드라이버 TF 는 끈다.
[`config/camera/d435i.yaml`](../../config/camera/d435i.yaml) 의
`publish_tf: false`. URDF 가 같은 간선을 한 번 더 내고, 09-08 에
`camera_link → camera_color_frame` 이 **0.6703°** 어긋났다. 도착 순서로
어느 쪽이 남을지 정해지지 않는다.

P2 조회는 행렬을 곱하지 않는다. `/tf` 가 합성해 둔
`base_link ← camera_color_optical_frame` 을 **관측 stamp** 로 한 번
읽는다.

```text
P_base = R_tf · P_camera + t_tf
q_base = q_tf ⊗ q_camera
```

조회 지점은 둘이고 규칙은 같다. `Time(0)` 은 거절한다. eye-in-hand 에서
「최신 TF」는 **지금 팔 자세**이지, 찍힌 순간의 자세가 아니다.

| 누가 | 역할 |
| --- | --- |
| [`ros2/rokey_p2_task/rokey_p2_task/worker.py`](../../ros2/rokey_p2_task/rokey_p2_task/worker.py) | 실제 파지. lookup → stage pose → `MoveLine` |
| [`src/rokey_p2/adapters/ros/transform.py`](../../src/rokey_p2/adapters/ros/transform.py) · [`scripts/grasp_to_base.py`](../../scripts/grasp_to_base.py) | 같은 lookup. 팔은 안 움직임 |

웹 평면은 좌표를 받지 않는다.
[`RosMotionExecutor`](../../src/rokey_p2/adapters/ros/pick_and_place.py) 는
후보의 `frame_id` 와 stamp 를 워커에 넘길 뿐이다. `MoveLine` 은 이미
베이스로 바뀐 pose 만 받고, `frame_id` 가 `base_link` 가 아니면
거절한다.

## 5. 무엇이 같고 무엇이 다른가

| | 실습 `verify.py` | 지금 코드 |
| --- | --- | --- |
| 변환이 끝났는가 | **예. npy 가 그 증거** | **예. `/tf` 체인이 그 증거** |
| 고정 변환을 누가 드는가 | 프로세스가 npy 를 로드해 곱함 | URDF `/tf_static` 이 발행. 코드는 안 곱함 |
| 팔 자세 | 그 순간의 `get_current_posx()` | `/tf` 의 `base_link→link_6`, **관측 stamp** |
| 기준점 | TCP (`GripperDA_v1`) | `/tf` 의 `tool0` 은 플랜지. `movel` 은 **TCP** pose |
| 회전 | 현재 TCP 의 ZYZ 를 유지 | 파지 쿼터니언을 TF 로 같이 변환 |
| YAML / npy | 런타임이 읽음 | 런타임이 안 읽음. 대조본으로만 남김 |

같은 변환을 다른 자리로 옮긴 것이지, 두 번째 캘리브레이션을 연 것이
아니다.

다른 점의 값은 전부 「이미 끝난 변환을 어디에 쓰느냐」에서 나온다.

- **stamp.** 실습은 이미지 시각이 아니라 클릭 순간의 `posx` 로 변환했다.
  카메라가 팔에 있으면 찍힌 시각과 변환 시각이 어긋난다. 지금 코드가
  바꾼 것은 변환 공식이 아니라 **읽는 시각**이다.
- **TCP 와 플랜지.** YAML 의 `gripper` 는 두산 TCP, `/tf` 의 `tool0` 은
  플랜지. 둘은 **240.0 mm** 떨어져 있다. YAML 을 `/tf` 위에 한 번 더
  곱하면 그 오프셋이 두 번 들어간다. 처음 나온 3.2 배는 기준 프레임이
  달랐던 것이지, 변환이 안 끝나 있었던 것이 아니다.
- **이름이 아니라 기준.** `MoveLine` 의 `frame_id` 게이트는 문자열만
  본다. 09-08 의 3.2 배가 그 모양이었다 — 이름은 맞았고 기준이 달랐다.

## 6. 다음에 손댈 때

변환을 「아직 없다」고 다시 열지 않는다. 로컬 로봇 URDF 를 고쳐 변환을
다시 시험하는 것도 같은 낭비다. 묻는 것은 아래뿐이다.

1. `/tf` 의 `base_link → camera_color_optical_frame` 이 아직 서는가.
2. 조회가 관측 `header.stamp` 인가, `Time(0)` 인가.
3. 장착·툴이 바뀌어 09-02 실측과 URDF 가 어긋났는가. 어긋난 증거는
   YAML 대조본과 `tf2_echo` 다. 어긋나기 전에 합성 코드를 되살리거나
   로컬 URDF 를 수정해 변환을 재증명하지 않는다.

`GetDetectionPose` 가 베이스 좌표를 돌려주는 것은 이 문서의 범위가
아니다. 그 서비스는 카메라 프레임 `Detection` 만 주고, 파지 경로의
베이스 변환과는 별개로 아직 열려 있다
([roadmap Phase 4a](../planning/roadmap.md)).
