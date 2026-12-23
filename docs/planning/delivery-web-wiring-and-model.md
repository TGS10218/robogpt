# 물품 전달(Object Delivery) 웹 서버 와이어링 및 비전 모델 가이드

> **문서 목적:** 웹/상위 시스템의 의사결정(Decision Making) API 호출을 통해 물품 전달 파이프라인(10단계 시퀀스)을 실제 프로덕션 서버(`main_ros.py`)에서 구동하기 위한 기술 명세서 및 사람 검출 모델 가이드입니다.  
> **기준 커밋:** `0e9cc83` (`feat(delivery): integrate multi-track delivery orchestration and e2e tests`)

---

## 1. 개요 및 아키텍처 결정

### 1.1. 현재 통합 상태
- **세션 1:** 관절 제어 서비스(`MoveJoint.srv`, `/move_joint`) 및 툴 힘 센서 10Hz 발행(`WrenchStamped`)
- **세션 2:** 최고 점수 35mm 배제 영역 필터링 및 툴 +Y축 사람 손 방향 정렬 알고리즘(`select_delivery_grasp`)
- **세션 3:** 상반신 가슴 깊이 샘플링 및 Hand-Eye 베이스 3D 변환(`person_detection_node.py`)
- **세션 4:** 10단계 상태 머신(`DeliveryUseCase`), REST API(`delivery_http.py`), 스키마(`schemas/delivery.py`)
- **통합 검증:** `tests/test_delivery_integration.py` (5개 E2E 시나리오 통과, 전체 2,176개 테스트 Pass)

### 1.2. 아키텍처 결정: API 기반 직접 실행 (키워드 추출기 배제)
- 웹 프론트엔드 또는 상위 AI 시스템이 도구 전달 여부와 대상 도구를 직접 결정(Decision Making)하므로, **비정형 자연어 키워드 추출기(`KeywordIntentExtractor`) 및 정책 검사 레이어(`VoiceIntentPolicy`)는 완전히 배제(YAGNI)**합니다.
- 웹은 전용 실행 엔드포인트인 **`POST /api/delivery/start`**에 구조화된 JSON 데이터(`{"target_item": "..."}`)를 직접 전송합니다.

---

## 2. 웹 서버 와이어링(Wiring) 상세 명세

```mermaid
flowchart TD
    WebUI["웹 관제 / 의사결정 엔진<br/>(Decision Making)"] -->|POST /api/delivery/start<br/>{'target_item': 'hammer'}| DeliveryAPI["delivery_http.py<br/>(start_delivery)"]
    DeliveryAPI -->|execute(domain_req)| Usecase["DeliveryUseCase<br/>(application/delivery.py)"]
    Usecase --> RosAdapter["RosDeliveryAdapter<br/>(adapters/ros/delivery.py)"]
    RosAdapter --> ROSNodes["실제 ROS 2 실기 노드들<br/>(/move_joint, /tool_force, person_pose, move_line)"]
```

### 2.1. HTTP API 엔드포인트 규격

#### ① 전달 작업 시작: `POST /api/delivery/start`
- **인증:** `X-Operator-Token` 헤더 필수
- **Request Body:**
  ```json
  {
    "target_item": "hammer"
  }
  ```
- **Response (202 Accepted):**
  ```json
  {
    "ok": true,
    "task_id": "9a1c8f4...",
    "target_item": "hammer",
    "status": "running"
  }
  ```
- **에러 응답:**
  - `409 Conflict` (`delivery_busy`): 이미 다른 전달 작업이 실행 중인 경우
  - `503 Service Unavailable` (`delivery_unwired`): 서버에 `DeliveryUseCase`가 주입되지 않은 경우

#### ② 전달 상태 조회: `GET /api/delivery/status`
- **인증:** `X-View-Token` 또는 `X-Operator-Token`
- **Response (200 OK):**
  ```json
  {
    "status": "running",
    "step": "step6_reach_standoff",
    "target_item": "hammer",
    "error_message": null
  }
  ```
  *(상태 값: `idle`, `running`, `completed`, `aborted`, `failed`)*

---

### 2.2. ROS 2 전달 어댑터 신설 (`src/rokey_p2/adapters/ros/delivery.py`)

실제 하드웨어 및 ROS 2 토픽/서비스와 통신하는 구체 어댑터를 작성하여 `DeliveryUseCase`에 주입합니다.

1. **`RosDeliveryRobotControlAdapter` (포트: `DeliveryRobotControlPort`):**
   - **조인트 제어:** `/move_joint` (`MoveJoint.srv`) 클라이언트 호출 (중간 자세, 스탠스 자세, 홈 복귀)
   - **외력 감지:** `/tool_force` (`geometry_msgs/msg/WrenchStamped`) 토픽 구독을 통한 Z축/합력 외력($\Delta \ge 5.0\text{N}$) 실시간 모니터링
   - **직선 이동:** `/move_line` (`MoveLine.srv`) 클라이언트 호출 (50mm 상승, 30cm 스탠드오프 도달, +15~20도 틸팅)
   - **그리퍼 제어:** 그리퍼 명령 서비스 호출 (물품 파지 `close`, 전달 완료 시 `open`)
2. **`RosDeliveryPersonVisionAdapter` (포트: `DeliveryPersonVisionPort`):**
   - 조인트 5 스캔($0 \to -45 \to +45^\circ$)을 지시하고, `/rokey/vision/person_pose` (`PointStamped`) 토픽에서 사람 3D 베이스 좌표 획득.
3. **`RosDeliveryGraspPlannerAdapter` (포트: `DeliveryGraspPlannerPort`):**
   - `rokey_p2_task.delivery_grasp.select_delivery_grasp` 함수를 호출하여 35mm 사람 배제 영역 적용 및 툴 +Y축 정렬 파지점 산출.

---

### 2.3. 프로덕션 서버 주입 (`src/rokey_p2/api/main_ros.py`)

프로덕션 서버 엔트리포인트 `build_app()`에서 의존성을 주입합니다:

```python
# 1. ROS 2 Delivery 어댑터 생성
ros_delivery_robot = RosDeliveryRobotControlAdapter(node=ros_node)
ros_delivery_vision = RosDeliveryPersonVisionAdapter(node=ros_node)
ros_delivery_grasp = RosDeliveryGraspPlannerAdapter()

# 2. UseCase 및 바인딩 생성
delivery_usecase = DeliveryUseCase(
    robot_control=ros_delivery_robot,
    person_vision=ros_delivery_vision,
    grasp_planner=ros_delivery_grasp,
)
dlv_binding = DeliveryBinding(use_case=delivery_usecase)

# 3. create_app에 주입
app = create_app(
    state=state,
    lifecycle=lifecycle,
    control=control,
    authenticator=authenticator,
    view_authenticator=view_authenticator,
    review_queue=review_queue,
    rules=rules,
    stream_sessions=stream_sessions,
    delivery=dlv_binding,  # <- POST /api/delivery/start 및 status 활성화
    ...
)
```

---

## 3. 사람 검출(Person Detection) 모델 파일 가이드

사람 검출 노드([`person_detection_node.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/person_detection_node.py))의 모델 가중치 파일 운용 지침입니다.

### 3.1. 기본 모델 사양 (Default Model)
- **기본 가중치 파일명:** `yolov8n.pt` (Ultralytics YOLOv8 Nano)
- **학습 데이터셋:** MS COCO Pretrained
- **타깃 클래스:** `class_id = 0` (`"person"`)
- **인식 특성:** 전신뿐만 아니라 상반신(머리, 어깨, 가슴)만 노출되는 환경에서도 안정적으로 사람으로 검출됨.
- **자동 다운로드:** 인터넷 연결 시 첫 실행 시 `ultralytics`가 공식 릴리스에서 `yolov8n.pt`를 자동 다운로드하여 캐싱.

### 3.2. 오프라인 / 마스터 PC 환경 (수동 경로 지정)
로봇 실기 마스터 PC나 격리된 도커 컨테이너는 외부 인터넷 통신이 차단되어 있을 수 있습니다. 이 경우 자동 다운로드가 불가능하므로 **사전에 다운로드한 가중치 파일의 절대 경로**를 지정해야 합니다.

1. **가중치 파일 배치:**
   - 인터넷 연결 환경에서 `yolov8n.pt`를 다운로드하여 마스터 PC 디렉터리에 배치:
     ```bash
     mkdir -p ~/ROKEY_P2_B2/weights
     cp yolov8n.pt ~/ROKEY_P2_B2/weights/
     ```
2. **실행 시 모델 경로 지정 (ROS 2 파라미터):**
   - **CLI 실행:**
     ```bash
     ros2 run rokey_p2_vision person_detection_node --ros-args \
       -p model_path:=/home/rokey/ROKEY_P2_B2/weights/yolov8n.pt \
       -p min_confidence:=0.5
     ```
   - **Launch 파일 (`.launch.py`) 구성:**
     ```python
     Node(
         package="rokey_p2_vision",
         executable="person_detection_node",
         name="person_detection_node",
         parameters=[
             {
                 "model_path": "/home/rokey/ROKEY_P2_B2/weights/yolov8n.pt",
                 "min_confidence": 0.5,
                 "handeye_config_path": "config/calibration/handeye_gripper2camera.yaml",
                 "depth_scale": 0.001,
             }
         ],
     )
     ```

### 3.3. 상반신 검출 및 좌표계 안정화 기법
1. **바운딩 박스 하단 잘림 수용:**
   - 작업대 앞에서 작업자의 상반신만 카메라에 잡힐 때, 바운딩 박스 하단이 잘리는 현상(`y_max >= height - 5`)을 `is_torso_center_locked` 함수에서 정상 검출로 인정합니다.
2. **가슴(Upper Torso) 깊이 샘플링:**
   - 얼굴, 턱선, 머리카락의 반사/0값 깊이 결손을 방지하기 위해 가슴 높이($v = y_{\min} + 0.55 \times h$)를 타깃으로 $11 \times 11$ 패치의 중앙값(Median) 깊이를 추출합니다.
3. **Hand-Eye 베이스 변환:**
   - RealSense 깊이 $Z$와 카메라 왜곡/초점거리($f_x, f_y, c_x, c_y$)로 3D 점을 복원한 후, 두산 로봇의 TCP(ZYZ Euler) 및 Hand-Eye 행렬을 결합하여 로봇 `base_link` 기준 3D 좌표로 변환합니다.

---

## 4. 최종 점검 체크리스트

| 점검 항목 | 대상 위치 | 확인 방법 |
| :--- | :--- | :--- |
| API 기동 | `main_ros.py` | 서버 실행 후 `curl http://localhost:8000/api/delivery/status` 200 응답 확인 |
| 작업 시작 | 웹 / API 클라이언트 | `POST /api/delivery/start` (`{"target_item": "hammer"}`) 202 응답 및 로봇 구동 확인 |
| 모델 파일 | 로컬 파일시스템 | `/home/rokey/ROKEY_P2_B2/weights/yolov8n.pt` 존재 확인 |
| 사람 검출 | `person_detection_node` | `/rokey/vision/person_pose` 토픽에서 3D 좌표 퍼블리시 확인 |
