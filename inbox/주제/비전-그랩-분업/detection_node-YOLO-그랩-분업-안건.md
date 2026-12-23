# 안건: `detection_node` YOLO / 그랩 분업

> 상태: **트랙 B 코드가 SSOT**. `grasp/types.py`·`grasp/geometry.py` 는
> [#68](https://github.com/jaebeom/ROKEY_P2_B2/pull/68) 로 `main`에 있다.
> 트랙 A는 `GetGraspCandidates`를 `detection_node`에 **아직 배선하지 않음**.
> 트랙 C·P&P·핸드오버는 이 안건에서 바꾸지 않는다. 계약이 아님.
> 알고리즘 수치는 `geometry.py`가 이기고, 설계 문서는 그에 맞춘다.

관련 기준: [`파지-계약-설계.md`](../웹-ROS-통합-아키텍처/파지-계약-설계.md),
[`docs/architecture/web-ros.md`](../../../docs/architecture/web-ros.md) §2-2,
[`docs/rfc/0001-yolo26-vision-engine.md`](../../../docs/rfc/0001-yolo26-vision-engine.md),
[`docs/adr/0001-web-robot-control-foundation.md`](../../../docs/adr/0001-web-robot-control-foundation.md),
[`docs/adr/0003-robot-command-observation-contract.md`](../../../docs/adr/0003-robot-command-observation-contract.md),
[`기하학기반-파지포즈-설계.md`](../../개인/한현준/포인트클라우드-파지-알고리즘/기하학기반-파지포즈-설계.md),
`robot-control-node-상세-기능-설계.md` (초안 공간).

ADR 0003은 [#43](https://github.com/jaebeom/ROKEY_P2_B2/pull/43)으로 `main`에 머지됐고
상태는 **승인**이다. 명령·결과·관측 토픽 이름을 구현 근거로 인용해도 된다.
다만 **로봇 쓰기 어댑터와 `main_ros` 실배선은 여전히 Phase 3**이다 — 계약이
고정된 것이지 지금 구현을 시작해도 된다는 뜻이 아니다.

---

## 0. 결정할 질문

1. `detection_node`를 **한 프로세스**로 유지하고, YOLO와 그랩을 **파일·함수 경계**로만 나누는가.
2. 임재범이 노드·캐시·YOLO·`GetDetectionPose`를, 한현준이 `grasp/` 순수 모듈과 `robot_control_node`를 맡는가.
3. 둘이 공유하는 경계는 ROS 서비스가 아니라 아래 §3의 `GraspRegion` → `GraspHypothesis` 함수인가.
4. `grasp_node` 신설, 그랩을 `robot_control_node`에 넣는 안은 채택하지 않는가.

파일 경계(§2·§6)는 유지한다. 트랙 B 알고리즘 PR은 다시 열지 않는다.
배선은 계획 §2 대로 수요일 12:00 P&P 판정 뒤다.
`detection_node.py`는 임재범만 수정한다. 트랙 C의 명령·결과·관측 토픽은
ADR 0003이 머지됐어도 **로봇 쓰기 어댑터와 `main_ros` 실배선은 Phase 3** 이다.

---

## 1. 왜 한 노드에 두 일이 섞여 보이는가

파지 계약은 지각과 파지 계획을 **서비스로** 갈라 두었다.

| 서비스 | 질문 | 기본 담당 |
| --- | --- | --- |
| `/rokey/vision/get_detection_pose` | 무엇이 어디에 | 임재범 |
| `/rokey/vision/get_grasp_candidates` | 어떻게 잡나 | 한현준 알고리즘, 임재범이 노드에서 호출 |

그런데 두 서비스는 **같은 프레임**의 YOLO bbox와 aligned depth가 필요하다.
bbox와 depth stamp가 다르면 실패다 (`파지-계약-설계.md` 프레임 동기화 캐시).
`PointCloud2` DDS 발행도 금지다. 그래서 런타임은 `vision` 컨테이너의
`detection_node` 한 프로세스다. RFC 0001도 추론 프로세스를 나누지 않는다.

한 노드 ≠ 한 사람. 캐시와 ROS I/O만 임재범이 쥐고, 기하는 한현준의 import 가능한
함수로 둔다.

이름도 갈라 쓴다. **그랩**은 파지 기하 모듈, **그립**은 RG2 하드웨어다.
한현준이 둘을 맡아도 파일과 의존이 다르다.

---

## 2. 채택하지 않는 분할

| 안 | 이유 |
| --- | --- |
| `grasp_node` 신설 | bbox·depth가 프로세스 밖으로 나감. 구독·캐시 이중화. `PointCloud2` 금지와 충돌 |
| 그랩을 `robot_control_node`에 넣기 | 카메라 프레임 Pose·depth가 로봇 노드로 샘. 비전/로봇 경계 붕괴 |
| `detection_node.py`를 둘이 수정 | 머지 충돌만 남음 |
| 그랩 모듈이 `GripperCommand`를 호출 | 그랩 폭과 그립 명령은 같은 미터 단위여도 연결은 worker다 |

범용 `move_joint` / `move_line` 서비스는 만들지 않는다. 근거는 ADR 0001
allowlist(`home`/`jog`/`stop`/`emergency_stop`)와 파지 계약 §4-6(P&P는 별도
use case·ADR)이다. P&P pose 실행은 이 안건의 범위가 아니다.

---

## 3. 세 트랙 (병렬)

```text
임재범  ── A. detection_node ROS 껍질 + YOLO + 프레임 캐시 + GetDetectionPose
              │
              │  고정 함수 (numpy, rclpy 없음)
              ▼
한현준  ── B. grasp 순수 모듈 (ROI depth → GraspHypothesis[])
한현준  ── C. robot_control_node (DSR + RG2)     ← A/B와 파일 의존 없음
```

P&P worker·hand-eye·pre-grasp는 A+B+C와 P&P ADR이 끝난 뒤다.

### 트랙 A — 임재범 (지각)

소유 예정 파일 (`ros2/rokey_p2_vision/rokey_p2_vision/`):

- `detection_node.py` — ROS I/O, 서비스 콜백. **이 파일은 임재범만 수정**
- `detector.py` — YOLO 로드·추론·정규화 bbox
- `pose_3d.py` — `GetDetectionPose` 역투영
- `frame_cache.py` — `stamp → (DetectionArray, aligned depth, CameraInfo)`

구독 (카메라 프로파일 `config/camera/d435i.yaml`은 이 안건에서 바꾸지 않음):

| 토픽 | 용도 |
| --- | --- |
| `/camera/camera/color/image_raw` | YOLO 입력 |
| `/camera/camera/color/camera_info` | 컬러 프레임 intrinsics (`fx,fy,cx,cy`) |
| `/camera/camera/aligned_depth_to_color/image_raw` | 그랩 ROI·`GetDetectionPose` depth |

네이티브 `/camera/camera/depth/image_rect_raw`(848×480)는 컬러 bbox(1280×720)와
어긋나므로 그랩 ROI와 `GetDetectionPose`에 쓰지 않는다. RFC 0001이 아직 그 토픽을
적더라도 트랙 A는 aligned-to-color를 따른다.

하는 일:

1. 위 토픽 구독. 처리 중 프레임 drop.
2. YOLO → `/rokey/detections`. `detection_id` 프레임 내 유일. 토픽 경로 `has_position=false`.
3. 동일 stamp 프레임 캐시.
4. `/rokey/vision/get_detection_pose`.
5. `/rokey/vision/get_grasp_candidates` **콜백만**. 아래 게이트를 통과한 ROI만
   트랙 B에 넘긴다. 기하 계산은 넣지 않는다.

`GetGraspCandidates`에서 **트랙 A만** 하는 검사 (`main`의 `.srv` 필드 기준):

- `detection_id`로 인스턴스 선택. 빈 id는 label 매칭 폴백. 0건·2건 이상은
  `success=false` (임의 선택 금지).
- `max_age_ms` 신선도와 bbox·depth **동일 stamp**. 다르면 실패.
- `max_candidates`는 **노드가 자른다**. `propose_grasps` 결과를 quality 내림차순으로
  받은 뒤 앞에서 N개만 `GraspCandidate[]`에 넣는다.
- ROS 응답의 `header.stamp`, `detection_id`, `strategy="geometry-1d-pca-rg2"`는
  노드가 채운다.

그랩이 아직 없어도 노드는 뜬다. 미탑재·빈 후보면 서비스는 `success=false`와
명시 메시지를 반환하고 정상 후보로 위장하지 않는다.

완료 조건: bag 재생 Detection 골든 회귀 + `GetDetectionPose`가 카메라 프레임 3D를 냄.
골든 회귀는 Phase 1.5 bag이 필요하다. 그 전에 2a를 크게 열지 않는다.

### 트랙 B — 한현준 (그랩 기하, ROS 없음) — **main에 착지**

소유 파일 (`#68`):

- `ros2/rokey_p2_vision/rokey_p2_vision/grasp/types.py`
- `ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py`
- `tests/test_grasp_types.py`, `tests/test_grasp_geometry.py`

`rclpy`, `sensor_msgs`, `ultralytics` import 금지. `detection_node.py`를 건드리지 않는다.

```python
def propose_grasps(req: GraspRegion) -> list[GraspHypothesis]: ...
```

입력·출력 (코드 dataclass가 SSOT):

| `GraspRegion` | `GraspHypothesis` |
| --- | --- |
| `label` | `xyz`, `xyzw` (카메라 광학 프레임) |
| 정규화 bbox `x, y, width, height` (`Detection`과 동일) | `width_m`, `quality` |
| aligned-to-color depth (uint16) + `depth_scale` | |
| `fx, fy, cx, cy`, 이미지 폭·높이 (컬러 프레임) | |

순수 함수는 Pose·폭·quality만 낸다. `detection_id`·stamp·`strategy`는 반환하지
않는다 (노드가 `GraspCandidate`에 채움). `semantic_part`는 v1에서 `""`이고, 채울
일이 생겨도 노드가 아니라 이 함수의 후속 필드다.

규칙:

- 인스턴스 선택·신선도·동일 stamp·label 폴백·`max_candidates` 절삭은 하지 않는다.
  받은 ROI가 한 프레임이라고 가정한다.
- `propose_grasps`는 quality 내림차순 전체(또는 내부 상한)를 내고, 빈 리스트를
  성공 후보로 위장하지 않는다. N개로 자르는 것은 노드다.
- 입력은 전장면 점군이 아니라 bbox ROI에 쓸 수 있는 aligned-to-color depth다.
- letterbox 보정은 YOLO 쪽(트랙 A)이다. 그랩은 원본 컬러 프레임 정규화 bbox만 받는다.
- 알고리즘 파라미터(RG2 개구·Region Growing 각도·quality 가중치)의 SSOT는
  `geometry.py`다. 설계 문서
  [`기하학기반-파지포즈-설계.md`](../../개인/한현준/포인트클라우드-파지-알고리즘/기하학기반-파지포즈-설계.md)는
  그 구현을 따른다.

완료 조건(착지): 합성 fixture에서 후보가 quality 내림차순, 폭이 RG2 스트로크 안,
실패 입력이 빈 리스트. 노드 배선은 트랙 A.

### 트랙 C — 한현준 (그립 하드웨어)

`ros2/rokey_p2_robot/`만 수정한다. 그랩 모듈과 파일을 공유하지 않는다.

`main`에 이미 있는 서비스 (ADR 0003과 독립, 시그니처 PR을 기다리지 않음):

1. `/robot_control_node/emergency_stop` (`std_srvs/Trigger`) 보강
2. `/robot_control_node/gripper/command` — `grip_detected`는 실측만
3. allowlist `home` / `jog` / `stop` (ADR 0001)

명령·결과·관측 토픽 (`/rokey/robot/command`, `command_result`, `snapshot`)은
[#43](https://github.com/jaebeom/ROKEY_P2_B2/pull/43)이 머지된 뒤에만 구현한다.
초안 공간(`inbox/`) 문서의 토픽 이름을 코드에 박지 않는다. 계약은 ADR 0003이다.

가상 모드 smoke로 A/B와 파일상 병렬 가능하다. 상세는 `robot-control-node-상세-기능-설계.md`(초안 공간)를 본다.
그 문서와 ADR 0003이 어긋나면 ADR이 이긴다.

---

## 4. 반나절 합의 항목 (이후 머지 충돌 방지)

1. **함수 시그니처** — §3의 `GraspRegion` / `GraspHypothesis`. ROS 메시지 타입은
   grasp 모듈에 넣지 않는다. `Detection` → `GraspRegion`, `GraspHypothesis` →
   `GraspCandidate` 변환은 `detection_node`만 한다.
2. **GetGraspCandidates 게이트는 트랙 A** — `detection_id` 선택·빈 id의 label 폴백
   (0건·2건 이상은 실패)·`max_age_ms`·동일 stamp. `max_candidates` 절삭도 노드.
   트랙 B는 검사하지 않는다.
3. **깊이 토픽** — `/camera/camera/aligned_depth_to_color/image_raw` (uint16)만.
   `depth/image_rect_raw` 금지. `PointCloud2` 없음. 카메라 YAML은 변경하지 않음.
4. **`depth_scale`** — `CameraInfo`에 없다. 트랙 A가 노드 파라미터 또는 RealSense
   드라이버가 광고하는 스케일 메타에서 주입한다. 코드에 `0.001`을 추측하지 않는다.
5. **bbox** — `Detection`과 같은 원본 컬러 프레임 정규화 top-left.
6. **실패** — 후보 없음 = 빈 리스트. 예외를 성공으로 바꾸지 않음.
7. **ROS 필드 소유** — 노드: `header.stamp`, `detection_id`, `strategy`.
   함수: Pose, `width_m`, `quality`.

캐시 키(`stamp`)는 임재범 소유다. 한현준은 주어진 ROI가 한 프레임이라고 가정한다.

디버그 `/rokey/grasp/poses`가 필요하면 노드가 발행한다. 실행 계약이 아니다.

---

## 5. 머지 순서

| 순서 | 누가 | 산출 | 상태 |
| --- | --- | --- | --- |
| 1 | 둘 (한 PR) | `grasp/types.py` + 시그니처·테스트 스텁 | **착지** (`#68`) |
| 2a | 임재범 | YOLO + aligned depth 캐시 + `GetDetectionPose`. grasp는 `return []` stub | 진행 중. Phase 1.5 bag 전에는 골든 회귀를 크게 열지 않음 |
| 2b | 한현준 | `grasp/geometry.py` + fixture 테스트 | **착지** (`#68`) |
| 2c-estop | 한현준 | `emergency_stop`·`GripperCommand` 보강 (`main` 서비스) | `main` 서비스 존재. 보강은 별도 |
| 2c-topics | 한현준 | 명령·결과·스냅샷 토픽 | ADR 0003 머지됨. **실배선은 Phase 3** |
| 3 | 임재범 | stub을 `propose_grasps()` 호출로 교체. ROS 매핑·`max_candidates` 절삭만 | **대기**. 계획 §2 — 수요일 12:00 P&P 판정 뒤 |
| 4 | 후속 안건 | `PickAndPlaceUseCase` (hand-eye, pre-grasp, grip 재시도) | 3 + 2c + P&P ADR. 이 안건에서 하지 않음 |

`2c-estop`은 시그니처 PR을 기다리지 않는다. `2c-topics` 실배선은 Phase 3.

---

## 6. 파일 소유 (충돌 방지)

| 경로 | 수정자 |
| --- | --- |
| `ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py` | 임재범만 |
| `ros2/rokey_p2_vision/rokey_p2_vision/detector.py`, `pose_3d.py`, `frame_cache.py` | 임재범만 |
| `ros2/rokey_p2_vision/rokey_p2_vision/grasp/` | 한현준만 |
| `ros2/rokey_p2_robot/` | 한현준만 |
| `ros2/rokey_p2_interfaces/` | 이미 있는 타입 재사용. 필드 추가는 별도 ADR |

`src/rokey_p2`의 application/ports는 이 안건에서 바꾸지 않는다. 그랩 기하를
core에 올리지 않는다 (opencv/numpy 점군은 노드 패키지 안, 파지 계약 §5).
그립 Protocol은 파지 계약대로 별도 PR이다.

---

## 7. 문서 위치

`GraspRegion` / `GraspHypothesis` / `propose_grasps` 는 코드가 SSOT다.
분업·파일 소유를 `docs/` 로 옮기는 일은 선택이다. 이 PR에서 승격하지 않는다.
새 ROS 노드·새 서비스는 이 안건만으로는 불가(ADR).

---

## 8. 이 안건에서 정하지 않는 것

- P&P pose 실행 경로 (ADR 0001 allowlist + 파지 계약 §4-6. 공통 `move_line`/`move_joint` 금지)
- `PickAndPlaceUseCase` 작성자
- YOLO 가중치·클래스 목록·학습 데이터
- 그랩 마진·quality 가중치 (SSOT는 `geometry.py`. 설계 문서는 추종)
- 명령·결과·관측 토픽의 실배선 (ADR 0003이 이름을 고정. Phase 3)
- stream-relay / stream-gateway
- `voice_node`, 핸드오버, 컨베이어
- `detection_node` 골격의 QoS=10 → BEST_EFFORT KeepLast(1) (트랙 A 구현 때)
