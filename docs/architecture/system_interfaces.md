# 시스템 통신 계약 인덱스

이 문서는 **새 필드·경로·상태 코드를 만들지 않는다.** 이미 잠긴 세 층의
정본을 한곳에서 가리키고, foxglove_bridge 의
`package 'rokey_p2_interfaces' not found` 가 **IDL 부재가 아님**을 적는다.

작성: 커서(배경 에이전트 — 아키). 트리 `origin/main` `@eabc854`(2026-09-09).
ADR 본문·`web-ros.md` 계약 문장은 여기서 고치지 않는다.
모듈 실/더미·로드맵 위치는 §6. **동결 전 시급은 재설계가 아니라 T-REBUILD.**

| 층 | 정본 | 잠금 테스트 |
| --- | --- | --- |
| HTTP DTO·경로 | [`shared/types.ts`](../../shared/types.ts) · [`shared/openapi.yaml`](../../shared/openapi.yaml) · [`docs/contracts/web-practice.md`](../contracts/web-practice.md) | [`tests/test_shared_http_contract.py`](../../tests/test_shared_http_contract.py) |
| ROS msg/srv | [`ros2/rokey_p2_interfaces/`](../../ros2/rokey_p2_interfaces/) `.msg`/`.srv` + `CMakeLists.txt` | [`tests/test_ros_interfaces.py`](../../tests/test_ros_interfaces.py) |
| 웹 브릿지 와이어 | [`shared/bridge-types.ts`](../../shared/bridge-types.ts) | 같은 HTTP 계약 테스트. **Foxglove/rosbridge 경로를 정하지 않음** |

어긋나면 **정본 파일이 이기고**, 이 인덱스를 고친다. 구현 세션이 필드를
여기나 코드에 보태지 않는다.

---

## 0. 장애 진단 (이 세션이 연 트리에서 확인)

킥오프가 적은 증상 세 줄은 맞다. **원인 한 줄은 틀렸다.**

foxglove_bridge 가 다음 세 서비스를 바인딩하지 못한다.

| 이름 | 타입 |
| --- | --- |
| `/rokey/task/execute_motion_stage` | `rokey_p2_interfaces/srv/ExecuteMotionStage` |
| `/rokey/vision/get_detection_pose` | `rokey_p2_interfaces/srv/GetDetectionPose` |
| `/rokey/vision/get_grasp_candidates` | `rokey_p2_interfaces/srv/GetGraspCandidates` |

로그의 `package 'rokey_p2_interfaces' not found` 는 **그 프로세스의
`AMENT_PREFIX_PATH` 에 패키지 설치본이 없다**는 뜻이다. 저장소에 IDL 이
없거나 Mock 이라는 뜻이 아니다.

이 세션이 `@eabc854` 에서 연 것:

1. IDL 소스가 [`ros2/rokey_p2_interfaces/`](../../ros2/rokey_p2_interfaces/) 에
   있고, `CMakeLists.txt` 의 `rosidl_generate_interfaces` 가 위 세 `.srv` 를
   등록한다. [`package.xml`](../../ros2/rokey_p2_interfaces/package.xml) 이름도
   `rokey_p2_interfaces`.
2. [`tests/test_ros_interfaces.py`](../../tests/test_ros_interfaces.py) 가
   요청/응답 필드 목록을 잠근다. 필드를 바꾸면 CI `test` 잡이 빨강이다.
3. 서버는 stub 이 아니다.
   - `GetDetectionPose` / `GetGraspCandidates` —
     [`detection_node.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py)
     `_on_get_detection_pose` · `_on_get_grasp_candidates`
   - `ExecuteMotionStage` —
     [`worker.py`](../../ros2/rokey_p2_task/rokey_p2_task/worker.py)
     `_on_execute` → TF `@stamp` → `/robot_control_node/move_line`
4. CI 는 colcon 을 돌리지 않는다([`ros2-workspace.md`](ros2-workspace.md)).
   이미지 쪽은 `docker/api.Dockerfile` · `docker/task.Dockerfile` ·
   `docker/vision.Dockerfile` 이 패키지를 COPY 하고 `colcon build` 한다.
   호스트 foxglove 셸이 그 오버레이를 `source` 하지 않으면 같은 경고가 난다.
5. 저장소 `compose.yaml` 에 foxglove 서비스는 **없다.** 웹 관제 계약은
   FastAPI `:3000` + `WS /api/ws/telemetry` + MJPEG `/stream` 이다.
   [`shared/bridge-types.ts`](../../shared/bridge-types.ts) 머리말이
   Foxglove / rosbridge / WebRTC / gRPC 경로를 **정하지 않는다.**

URDF·`/tf` 27 링크가 Foxglove 3D 에 보이는 것과 모순되지 않는다. 그 타입은
표준 메시지(`tf2_msgs` · `std_msgs` · URDF)라 `/opt/ros/jazzy` 만으로
열린다. 커스텀 세 서비스만 타입 서포트가 없다.

**고치는 자리.** IDL 재설계가 아니다. foxglove_bridge 를 띄우는 **같은 셸**에서
`rokey_p2_interfaces` 가 빌드된 워크스페이스를 `source` 한다. 마스터 PC 의
호스트 오버레이는 [`master-pc-runbook.md`](../operations/master-pc-runbook.md)
§4 가 `~/rokey_p2_ws` 로 적는다. `~/cobot2_ws` 만 소싱한 셸에서 커스텀
타입을 열지 않는다. 경로를 `mv` 하지 않는다.

워크트리 난립이 증상을 키울 수는 있다. 그래도 **정본은 `main` 의 이 패키지**
이고, 에이전트 브랜치가 `.srv` 필드를 보태면 잠금 테스트와 깨진다. 개별 기능
PR 은 이 세 파일을 건드리지 않는다.

---

## 1. 층 1 — 웹 프론트 (`:3000`) ↔ FastAPI

브라우저는 ROS 서비스 이름을 적지 않는다(ADR 0004 결정 1). 클릭 한 번의
본문은 `{detection_id}` 필수, 선택 `motion_profile` (`safe` 기본 · `fly_in`).
좌표·`chosen_by`·pose 없음.

| 방향 | 경로 | 인증 | 본문 |
| --- | --- | --- | --- |
| 시작 | `POST /api/tasks/pick_and_place` | `X-Operator-Token` | `{detection_id, motion_profile?}` → **202** `{task_id}`. 생략 시 `safe` |
| 3D 맵 스캔 | `POST /api/tasks/scan_3d_map` | 운영자 토큰 | 빈 본문 `{}` → **202** `{task_id}`. 진행은 WS runtime. `step` 은 P&P 정수 그대로 |
| 정지 | `POST /api/runtime/stop` | 운영자 토큰 | 본문 없음. HTTP 200 은 팔이 선 증거가 아님(ADR 0005) |
| allowlist | `POST /api/robot/commands` | 운영자 토큰 | `home`/`jog`/`stop`/`emergency_stop` 만. 그 외 422 |
| 진행·관측 | `WS /api/ws/telemetry` | 조회 토큰(헤더 또는 첫 프레임 `auth`) | `runtime` / `robot` / `detections` / `grasp?`. `detections == null` 은 미관측 |
| 조회 | `GET /api/runtime` · `GET /api/robot` | 조회 토큰 | 관측 스냅샷. 마지막 보낸 명령을 telemetry 로 표시하지 않음 |
| 영상 | `GET /stream/...` (stream-gateway) | 쿠키 `rokey_stream` | MJPEG. 쿼리 티켓 금지 |

필드·널·에러 코드의 표는 [`web-practice.md`](../contracts/web-practice.md)
§2~§4. TypeScript 옮김은 `shared/types.ts`. 경로 옮김은 `shared/openapi.yaml`.

프론트가 `/rokey/task/execute_motion_stage` 를 부르거나 rosbridge `call_service`
프레임을 보내면 계약 위반이다(`FORBIDDEN_BRIDGE_OPS`).

---

## 2. 층 2 — 오케스트레이터 ↔ ROS 2 서비스

web-api 의 ROS 어댑터가 부르는 이름만 적는다. 웹 평면이 이 이름을 코드에
적으면 ADR 0004 / `tests/test_pnp_domain.py` 위반이다.

### 2-1. 누가 서버인가

| 서비스 | 서버 노드 | 패키지 | 가상 모드 |
| --- | --- | --- | --- |
| `/rokey/vision/get_detection_pose` | `detection_node` | `rokey_p2_vision` | 카메라 또는 bag. 실물 불필요(합성 depth 테스트 있음) |
| `/rokey/vision/get_grasp_candidates` | `detection_node` | `rokey_p2_vision` | 위와 같음. aligned-to-color depth 만 |
| `/rokey/task/execute_motion_stage` | `pick_and_place_worker` | `rokey_p2_task` | `mode:=virtual` bringup + `robot_control_node` 의 `MoveLine` |
| `/rokey/task/scan_3d_map` | 태스크 워커(광고 시) | `std_srvs/Trigger` | web-api 클라이언트. 없으면 완료 맵을 만들지 않음. 웹은 이 이름을 적지 않는다 |
| `/robot_control_node/move_line` | `robot_control_node` | `rokey_p2_robot` | worker **만** 호출. 웹 금지 |
| `/robot_control_node/gripper_command` | `robot_control_node` | `rokey_p2_robot` | PRE_CLOSE·GRIP 는 이 경로. `ExecuteMotionStage` 의 `stage` 가 아님 |
| `/robot_control_node/emergency_stop` | `robot_control_node` | `rokey_p2_robot` | `std_srvs/Trigger`. 웹은 `kind=emergency_stop` 또는 runtime stop |

`PRE_CLOSE` 는 런타임 스텝 이름이지 `MotionStage` 값이 아니다
(`tests/test_pnp_domain.py`: `pre_grasp`/`grasp`/`lift`/`place_above`/`place`/`retract`).

### 2-2. `GetDetectionPose` — 확정 IDL (초안이 아님)

정본: [`GetDetectionPose.srv`](../../ros2/rokey_p2_interfaces/srv/GetDetectionPose.srv).
잠금: `DETECTION_POSE_REQUEST` / `DETECTION_POSE_RESPONSE`.

요청:

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `detection_id` | string | 인스턴스 선택. 빈 문자열이면 `label` 폴백 |
| `label` | string | 폴백 키. 빈 문자열 가능 |
| `max_age_ms` | float32 | 0 = 서버 기본 신선도. 오래된 프레임은 `success=false` |

응답:

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `success` | bool | false 면 좌표를 쓰지 않음. 임의 인스턴스 선택 금지 |
| `detection` | `Detection` | 아래 메시지. `has_position=false` 면 `position` 무효 |
| `stamp` | `builtin_interfaces/Time` | 그 검출 프레임 stamp. TF 조회 키 |
| `trace` | string | 실패 이유 또는 `depth_scale=…`. 빈 거절 금지 |

`Detection` ([`Detection.msg`](../../ros2/rokey_p2_interfaces/msg/Detection.msg)):

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `detection_id` | string | 배열 안 유일 |
| `label` | string | |
| `confidence` | float32 | 0..1 |
| `x` `y` | float32 | 박스 좌상단, **정규화 0~1** |
| `width` `height` | float32 | 박스, **정규화**. RG2 폭이 아님 |
| `has_position` | bool | false 면 `position` 을 추측 좌표로 채우지 않음 |
| `position` | `geometry_msgs/Point` | **카메라 프레임, m**. z 정의는 ROI 중앙값(결정 25, 현행 유지) |

빈 `detection_id` 의 label 매치가 0건이거나 2건 이상이면 `success=false`.
depth 입력은 `/camera/camera/aligned_depth_to_color/image_raw` 만.
`depth/image_rect_raw` 금지. 구 `od_msg/SrvDepthPosition` · 응답 필드
`pose_camera` 는 **현행 계약이 아니다**(inbox 다이어그램 잔재).

### 2-3. `GetGraspCandidates` — 확정 IDL (초안이 아님)

정본: [`GetGraspCandidates.srv`](../../ros2/rokey_p2_interfaces/srv/GetGraspCandidates.srv).
잠금: `GRASP_CANDIDATES_REQUEST` / `GRASP_CANDIDATES_RESPONSE`.

요청:

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `detection_id` | string | 인스턴스 선택. 빈 문자열이면 label 폴백(0 또는 2+ 는 실패) |
| `label` | string | |
| `max_age_ms` | float32 | GetDetectionPose 와 같은 신선도 |
| `max_candidates` | uint8 | 0 = 서버 기본 |

응답:

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `success` | bool | |
| `message` | string | |
| `candidates` | `GraspCandidate[]` | **quality 내림차순**. `approach_pose` 없음 |
| `trace` | string | |

`GraspCandidate` ([`GraspCandidate.msg`](../../ros2/rokey_p2_interfaces/msg/GraspCandidate.msg)):

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `header.stamp` | time | `(0,0)` 이면 TF 조회 **전** 거절 |
| `header.frame_id` | string | 기본 카메라 광학 프레임 |
| `detection_id` | string | |
| `label` | string | |
| `pose` | `geometry_msgs/Pose` | **쿼터니언**. posx/ZYZ 아님 |
| `width` | float32 | **m, RG2 필요 개방**. 박스 정규화 폭 아님 |
| `quality` | float32 | |
| `strategy` | string | v1 `"geometry-1d-pca-rg2"` |
| `semantic_part` | string | |
| `has_support_surface` | bool | `table=none` 이면 false. 거절이 아님 |
| `support_surface_point` | `geometry_msgs/Point` | 카메라 광학 프레임. 파지점의 지지면 **법선 투영**. 단일 float Z 아님. 미검출 시 `(0,0,0)` |

도메인 `GraspCandidate.width_m`(필요 개방) 과 `GripperCommand.width_m`(시킬
개방) 은 같은 단위(m)이지 같은 역할이 아니다. 변환 주체: 카메라→베이스 TF 는
worker 가 `stamp` 시점에 조회(ADR 0004 ⑦). posx/ZYZ 는 `MoveLine` 서버
쪽 — [`MoveLine.srv`](../../ros2/rokey_p2_interfaces/srv/MoveLine.srv) 헤더의
미결 문항은 그 파일에 남겨 두고 여기서 닫지 않는다.

### 2-4. `ExecuteMotionStage` — 확정 IDL (초안이 아님)

정본: [`ExecuteMotionStage.srv`](../../ros2/rokey_p2_interfaces/srv/ExecuteMotionStage.srv).
잠금: `EXECUTE_MOTION_STAGE_REQUEST` / `EXECUTE_MOTION_STAGE_RESPONSE`.

요청:

| 필드 | 타입 | 단위·규약 |
| --- | --- | --- |
| `command_id` | string | `{task_id}:{attempt}:{stage}` |
| `stage` | string | `pre_grasp` \| `grasp` \| `lift` \| `place_above` \| `place` \| `retract` |
| `frame_id` | string | 후보 헤더 프레임 |
| `stamp` | Time | **`(0,0)` 거절** — tf2 latest 가 됨 |
| `pose` | Pose | 카메라(또는 후보) 프레임. worker 가 base 로 변환 |
| `speed_ratio` | float32 | YAML. 노드 대역 0.05~0.5 와 유스케이스 `le=1.0` 이 갈릴 수 있음 — **숫자를 여기서 정하지 않음** |
| `accel_ratio` | float32 | 위와 같음 |
| `timeout_ms` | uint32 | **0 거절**. 서버 기본값 없음 |
| `pre_grasp_offset_m` | float32 | 베이스 변환 뒤 tool Z 로 적용. YAML mm → m |
| `grasp_z_offset_m` | float32 | GRASP 목표를 접촉면에서 패드 Z 만큼 후퇴. 음수·비유한 거절. **자루 반지름 15 mm 를 여기 더하지 않음**(큐 56 · 레슨런 0909 §11) |
| `has_support_surface` | bool | 후보의 지지면 접촉 유무. false 면 MoveLine 관측 바닥을 안 채움. 거절이 아님 |
| `support_surface_point` | `geometry_msgs/Point` | 카메라 광학 프레임. worker 가 pose 와 같은 동결 posx×YAML 로 바꿔 `MoveLine.surface_floor_m`(base_link Z, 여유 빼기 전)에 넣음. 이 서비스는 WorkspaceBox 를 평가하지 않음 |

응답:

| 필드 | 타입 | 규약 |
| --- | --- | --- |
| `success` | bool | 장비 실행 완료. DDS 전달이 아님 |
| `message` | string | 거절 이유. 1단계 `place`/`place_above` 는 `place is not configured (grasp-only)` |

`#595` 리뷰가 말한 `has_pad_extension` / `pad_extension_m` 은 **이 트리의
`.srv` 에 없다.** 넣지 않는다. `#611` 은 통째 머지하지 않고 닫혔다.

worker 의 TF 캐시는 60 s (`TF_CACHE_S`). stamp 고정 설계의 짝 제약은
「버퍼 수명 > 사슬 최대 소요」(레슨런 0909 §8).

---

## 3. 층 3 — Foxglove (`ws://localhost:8765`) ↔ ROS 그래프

Foxglove 는 **관제 평면이 아니다.** 3D 뷰어가 URDF·TF 를 그리는 진단
오버레이다. 웹 대시보드 `:3000` 을 대체하지 않고, 브라우저에서 ROS 서비스를
호출하는 경로를 만들지 않는다.

### 3-1. 바인딩이 되려면

foxglove_bridge 프로세스가 커스텀 타입을 열려면 다음이 **그 프로세스**에
있어야 한다.

1. `colcon build --packages-select rokey_p2_interfaces` 가 성공한
   워크스페이스(마스터 PC 관례: `~/rokey_p2_ws`, 저장소 `ros2/` 를
   `--base-paths` 로). CI 클라우드에는 ROS 가 없다.
2. 같은 셸에서 `source /opt/ros/jazzy/setup.bash` 다음
   `source <ws>/install/setup.bash`.
3. 서버 노드가 실제로 advertise. 패키지만 빌드하고 `detection_node` /
   `pick_and_place_worker` 가 꺼져 있으면 서비스 목록에 없다 — 그때의 경고는
   `not found` 가 아니라 서비스 부재다. `ros2 service list` 를 먼저 본다
   (레슨런 마스터PC §I-10).

가상 모드 표준: `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=virtual`
([`compose.yaml`](../../compose.yaml) `ROBOT_MODE` 기본값). 실물 전원 없이
E2E 의 기준은 이 모드다. Foxglove WARN 0 은 **오버레이 검증**이지 T-REACH
(웹 클릭 실기)의 대체 증적이 아니다.

### 3-2. 뷰어가 보는 토픽 (제품 HTTP 가 아님)

| 토픽 | 타입 | 비고 |
| --- | --- | --- |
| `/robot_description` | `std_msgs/String` | URDF. 표준 타입 |
| `/tf` | `tf2_msgs/TFMessage` | 동적. 카메라 정적 체인은 여기 없을 수 있음(마스터PC §I-22) |
| `/tf_static` | `tf2_msgs/TFMessage` | 정적. realsense 와 URDF 값이 갈릴 수 있음 |
| `/camera/camera/color/image_raw` | `sensor_msgs/Image` | |
| `/camera/camera/aligned_depth_to_color/image_raw` | `sensor_msgs/Image` | 그랩·pose depth |
| `/rokey/detections` | `rokey_p2_interfaces/msg/DetectionArray` | **같은 패키지 오버레이가 없으면** Foxglove 가 이 토픽도 못 연다 |
| `/rokey/robot/snapshot` | `rokey_p2_interfaces/msg/RobotSnapshot` | BEST_EFFORT · depth 1. 관측값만 |

allowlist 밖의 토픽을 Foxglove 설정에 넣어도 웹 계약이 늘지 않는다.

> [!WARNING]
> **4인 합의 대기** — `compose.yaml` 에 foxglove_bridge 를 제품 서비스로
> 넣는 것, 브라우저→Foxglove WS 를 관제 경로로 승격하는 것, 세 서비스를
> Foxglove 화이트리스트에 Git 으로 고정하는 것. 이 문서가 그 셋을 계약으로
> 올리지 않는다. 지금은 호스트에서 오버레이를 맞춰 띄우는 운영 절차다.

---

## 4. 가상 모드 통과 기준 (구현 세션 DoD)

하드웨어 실물 없이 닫는 것:

1. `ros2 pkg prefix rokey_p2_interfaces` 가 오버레이 설치 경로를 낸다.
2. `ros2 interface show rokey_p2_interfaces/srv/ExecuteMotionStage` (나머지
   둘도) 가 이 문서 §2 표와 같은 필드를 낸다. **필드를 고쳐 맞추지 않는다.**
3. `ros2 service type` 이 세 이름에 대해 위 타입 문자열을 낸다(노드가 떠 있을
   때).
4. foxglove_bridge 로그에 `Failed to add service` / `package 'rokey_p2_interfaces' not found` 가
   **0건**.
5. 웹 쪽은 기존 계약: `POST /api/tasks/pick_and_place` `{detection_id, motion_profile?}` 202.
   `motion_profile` 생략은 `safe`. Foxglove 에서 `ros2 service call` 로 집을 성공을 T-REACH 로 읽지 않는다.

`ros2 service call` 예시(가상·QA). 숫자는 현장에서 채운다. Git 에 실측
좌표를 넣지 않는다.

```bash
ros2 service type /rokey/vision/get_detection_pose
ros2 service type /rokey/vision/get_grasp_candidates
ros2 service type /rokey/task/execute_motion_stage

# 타입만 확인하는 거절 호출 — stamp 0 은 거절이 정답
ros2 service call /rokey/task/execute_motion_stage \
  rokey_p2_interfaces/srv/ExecuteMotionStage \
  "{command_id: 'qa-stamp0', stage: 'pre_grasp', frame_id: 'base_link', stamp: {sec: 0, nanosec: 0}}"
```

---

## 5. 이 인덱스가 닫지 않는 것

- `place_pose_mm` (큐 46) · 잡기만 성공 뒤 idle 강등
- compose `task-worker` 를 `MANAGED_WORKER` 로 올릴지 (서비스 파일은 이미 있음 — §6)
- `GripperCommand.srv` 에 status/observe 모드 · `VerifyGrasp.srv` 신설
- YAML `speed_ratio` 상한과 노드 대역을 한 숫자로 맞출지
- Foxglove 를 compose 제품 경로로 넣을지 (위 경고 블록)
- `MoveLine.srv` 헤더의 posx/ZYZ 변환 주체 문항
- `GetDetectionPose` ②(서비스가 베이스 좌표를 돌려줌) — 현행 `.srv` 는 카메라 프레임. 파지 경로의 변환은 worker `/tf` @stamp
- `docker/robot.Dockerfile` 에 DSR COPY 를 넣을지 — 현행 실기는 호스트 bringup
- **클릭 창이 둘이다.** 웹 `DetectionRegistry`(`ROKEY_DETECTION_TTL_SECONDS`, 배열이라 길 수 있음)와 비전 `FrameCache`(`CLICK_LOOKBACK_FRAMES` ← `CLICK_LOOKBACK_S` 3 s × 30 Hz + slack). PLAN `max_age_ms` 는 깊이 창에 천장(#681). 레지스트리 TTL 이 더 길면 HTTP 202 뒤 `GetGraspCandidates` 가 stamp 깊이 없음으로 거절될 수 있다. 창을 한 숫자로 묶을지는 닫지 않는다. HTTP 필드·셔터를 만들지 않는다
- **파지점 장축 선택.** `strategy` `"geometry-1d-pca-rg2"` 는 알고리즘 이름이지 반복성 게이트가 아니다. 폭 게이트만 있으면 장축 PCA 점이 옮겨도 통과한다(레슨런 0909 §6·§7). 좌표 편차 상한은 이 인덱스가 닫지 않는다. 숫자를 여기서 짓지 않는다. `.srv` 필드를 보태지 않는다

열린 문항은 [`web-practice.md`](../contracts/web-practice.md) §9 와
[작전 계획 §2-1](../planning/operation-plan-2026-09-04.md) 이다. 기본값을
지어 스키마에 넣지 않는다.

---

## 6. 모듈 실배선 · 더미 · 문서가 거짓으로 더미라고 부르는 것

육각형(`domain` → `ports` → `application` → `adapters`/`api`)은 그대로다.
**시급한 구멍은 모듈이 비어 있는 것이 아니다.** 코드가 `main` 에 있는데 도는
스택이 옛것이고, 문서 한 절이 어댑터를 없다고 말한다.

이 표는 새 필드를 만들지 않는다. 겉보기(TODO·Fake·스켈레톤)와 현행을 갈라
동결(목 09-10 14:00) 전에 **채우지 말 것**을 잠근다.

### 6-1. 실배선 — 더미가 아님

| 모듈 | 자리 | 현행 |
| --- | --- | --- |
| HTTP 관제 | `shared/types.ts` · `openapi.yaml` · FastAPI | `POST /api/tasks/pick_and_place` `{detection_id, motion_profile?}` 202. `POST /api/tasks/scan_3d_map` `{}` 202. 웹은 ROS 서비스 이름을 안 적는다 |
| 실 composition | [`src/rokey_p2/api/main_ros.py`](../../src/rokey_p2/api/main_ros.py) | stub 이 아님. `RosRobotControl` · `RosRobotSafety` · `DockerProcessSupervisor` · `RosGraspPlanner` · `RosMotionExecutor` · `RosGripper`. fake 조립은 여기 없다(`tests/test_main_ros.py`) |
| 검출·그랩 서비스 | `detection_node` | `GetDetectionPose` · `GetGraspCandidates` 서버. YOLO 는 이 노드. Python `FakeVisionProvider` 가 라이브를 대체하지 않는다 |
| 모션 스테이지 | `pick_and_place_worker` | `ExecuteMotionStage` → TF `@stamp` → `/robot_control_node/move_line` |
| 로봇 쓰기 | `robot_control_node` | `MoveLine` · `GripperCommand` · `emergency_stop`. 호스트 `~/rokey_p2_ws` |
| 그리퍼 판정 | [`gripper.py`](../../ros2/rokey_p2_robot/rokey_p2_robot/gripper.py) | `grip_detected` = 비트 **그리고** 빈 손 폭+여유. 비트 단독이 아님. 임계는 파라미터(기본 0 → 거절). Git YAML 에 실측을 넣지 않는다 |
| 스트림 | stream-relay · stream-gateway | MJPEG `/stream`. WS `detections` 는 별 전선 |
| 프론트 DTO | [`web/frontend/types/control.ts`](../../web/frontend/types/control.ts) | `@shared/types` 재export. 규격 이전 사본이 **아님** |
| 키워드 대화 | `KeywordIntentExtractor` + `POST /api/dialog/turns` | `pick` allowlist. LLM 이 아님 |

세 ROS 서비스가 Foxglove 에서 `package not found` 인 것은 §0. 서버 부재가 아니다.

### 6-2. Fake by design — 채우지 않는다 (CI·집)

| 모듈 | 자리 | 뜻 |
| --- | --- | --- |
| fake composition | [`src/rokey_p2/api/main.py`](../../src/rokey_p2/api/main.py) | `FakeRobotControl` 등. `ROKEY_COMPOSITION=main`. 고정 관측, 하드웨어 없음. 교육장 `.env` 는 `main_ros` |
| 포트 fake | [`adapters/fake.py`](../../src/rokey_p2/adapters/fake.py) | 계약 테스트 짝. `main_ros` 가 import 하면 회귀 |
| FE 단위 테스트 Mock | `web/frontend/**/*.test.ts*` | vitest. 제품 화면의 데이터 소스가 아님 |
| `scripts/mock_telemetry_server.py` | 브릿지 목 | `link=ok` 없음. 실 스택 대체 아님 |

### 6-3. 스켈레톤·미배선 — 동결 전 채우면 안 되는 것

| 모듈 | 겉보기 | 현행 | 동결 전 |
| --- | --- | --- | --- |
| [`docker/robot.Dockerfile`](../../docker/robot.Dockerfile) | `TODO(Phase 3)` DSR COPY | Phase 3 게이트는 **호스트** `mode:=virtual` 로 닫힘. `--profile real` 의 `robot-driver` 는 이 스켈레톤을 가리킨다. 실기 bringup 은 호스트 | 이미지에 드라이버를 굽지 않는다. 로봇 IP 를 Dockerfile 에 넣지 않는다 |
| [`tcp_handeye.py`](../../ros2/rokey_p2_robot/rokey_p2_robot/tcp_handeye.py) | TCP×YAML 변환 **라이브러리** | 모듈 머리말이 **worker 에 안 붙었다고** 적는다. 라이브 경로는 `/tf` @stamp ([`transform.py`](../../src/rokey_p2/adapters/ros/transform.py)). YAML `gripper`=TCP, `/tf` `tool0`=플랜지 — 둘을 곱하면 240 mm 가 두 번(큐 53) | worker 에 합성하지 않는다. `GetDetectionPose` 응답을 베이스로 바꾸지 않는다 |
| Python LLM/STT adapter | `FakeLLMProvider` · `FakeSpeechToText` | 제품 `main_ros` 대화는 키워드. STT 노드 `#620` 은 웹 ChatPanel 이 아님 | 사다리 W2 창이 아니면 OpenAI 를 이 파이프라인에 넣지 않는다 |
| `GetDetectionPose` ② | roadmap `[ ]` 서비스가 베이스를 돌려줌 | ① 카메라 프레임은 실기(M14). 파지 변환은 worker. `.srv` 의 `Detection.position` 은 카메라 m | 응답에 `pose_camera`/베이스 필드를 보태지 않는다. 잠금 테스트가 필드 목록을 잠근다 |
| 레거시 아카이브 | roadmap `[ ]` | 롤백 리허설은 됨. `docker commit`+`save` 미실행. `docker rm` 은 Gate 밖 | 동결 전 삭제하지 않는다 |

`compose.yaml` 의 `task-worker` 서비스는 **이미 있다.** 보드
`T-WORKER-COMPOSE` 는 결정대기 — 파일이 있다고 `MANAGED_WORKER` 를 `vision`
에서 옮긴 것이 아니다. 동결 전 그 이름을 바꾸지 않는다.

### 6-4. 문서가 더미라고 말하는 거짓

| 문서 | 거짓 문장 | 현행 |
| --- | --- | --- |
| [`overview.md`](overview.md) 「아직 추가하지 않은 계층」 | `main_ros` stub, 실제 Vision/LLM adapter 없음, `RobotControl` ROS 쓰기 없음 | 본문은 4인 합의라 **여기서 고치지 않는다.** 쓰기는 `main_ros` + `adapters/ros/robot.py`. Vision 은 ROS 노드. LLM 은 이번 창 범위 밖 |
| [`TASK.md`](../../TASK.md) (이 PR 전까지) | `web/frontend/types/control.ts` 는 규격 이전 사본 | 재export |
| [`milestones.md`](../planning/milestones.md) M17 긴 칸 (09-08 정정 잔재) | `gripper.py:92` 가 `grip==1` 만으로 판정 | 그 줄은 이제 `get_width` docstring. 판정은 `GripThresholds` |

어긋나면 **코드·잠금 테스트가 이기고**, 이 표를 고친다. overview 본문을
구현 세션이 고쳐서 계약을 맞추지 않는다.

### 6-5. 로드맵 위치 (09-10 00:3x KST)

정본 표: [`milestones.md`](../planning/milestones.md) · 순서:
[`roadmap.md`](../planning/roadmap.md). 태그: **`v0.8.0`**. `origin/main`
**`eabc854`**. 코드 동결 **오늘 14:00**.

| Phase | 상태 |
| --- | --- |
| 0 · 1 · 1.5 · 2 · 3 · 4a | 완료 (`v0.3.0`~`v0.6.0`) |
| 4b | **진행.** 소프트웨어 정지 실기 닫힘(`v0.7.0`). 클릭 잡기 **소프트웨어 사슬** `main`(`v0.8.0`). **집힘 0회.** 물리 E-Stop 가시성 시험 A~D **0회** |
| `v1.0.0` | 미찍음. 블로커: 웹 클릭 집힘 1회 + E-Stop A~D. 레거시 아카이브는 로봇 불필요 |

M16 `home`/`stop` 부분 완료. `jog` 시연 제외. M17 open/close 실측 완료.
M19 시연 영상은 목 오전. 저녁 Git 밖 실습 4/4 는 T-REACH 가 아니다.

### 6-6. 시급 하나 — 채울 더미가 아니라 배포

**제일 시급한 수정은 T-REBUILD · T-COLCON 이다.** 09-09 보드와 같다.
`#642` `#644` `#646` `#647` 및 그 뒤 그랩 커밋은 `main` 에 있다. 도는
web-api·vision·호스트 노드가 그 커밋을 품었는지는 마스터 PC 기록만 답한다
([레슨런 0907](../lessons/0907.md) §8).

그다음(같은 기계, 직렬):

1. `T-OVERLAY` · `T-BOUNDS` — 로컬 값. Git 에 숫자를 쓰지 않는다. 그리퍼
   `gripper_empty_hand_width_m` / `gripper_grip_margin_m` 이 0 이면 판정이
   거절하는 것이 정답이다.
2. `T-REACH` — 웹 클릭 1회. Foxglove `service call` 로 대체하지 않는다.
3. 시간이 남으면 큐 31 시험 A~D (`v1.0.0` 다른 블로커).

**동결 전에 하지 말 것:** `.srv` 재설계, Foxglove 를 관제 평면으로 승격,
`tcp_handeye` 를 worker 에 합성, `robot.Dockerfile` 에 DSR 굽기,
`GetDetectionPose` 베이스 필드 추가, LLM adapter, `place_pose_mm` 좌표를
Git 에 넣기.

붙여넣기: [`freeze-dummy-hold-2026-09-10.md`](../planning/freeze-dummy-hold-2026-09-10.md).
배포 창(마스터 PC):
[`operation-window-2026-09-09-t-reach.md`](../planning/operation-window-2026-09-09-t-reach.md).
