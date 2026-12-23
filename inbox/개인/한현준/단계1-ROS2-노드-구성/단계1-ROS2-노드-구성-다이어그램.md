# 단계1 ROS2 노드 구성 및 인터페이스 설계 (사다리 1단계 P&P)

> 상태: **한현준 검토용 초안 (사다리 1단계 P&P 기준 설계. 로드맵 Phase 1 웹 관제와 구분)**  
> 관련 기준: [`compose.yaml`](../../../../compose.yaml), [`docs/architecture/overview.md`](../../../../docs/architecture/overview.md), [`ADR 0001`](../../../../docs/adr/0001-web-robot-control-foundation.md), [`ADR 0002`](../../../../docs/adr/0002-control-plane-execution-model.md), [`파지-계약-설계.md`](../../../주제/웹-ROS-통합-아키텍처/파지-계약-설계.md)

---

## 1. 단계1 시스템 토폴로지 다이어그램

CycloneDDS 도메인 격리(`ROS_DOMAIN_ID` vs `+100` 관측 도메인)와 헥사고날 어댑터 원칙에 따른 사다리 1단계 전체 노드 토폴로지입니다.

```mermaid
flowchart TD
    %% 1. 상단: 웹 관제 및 UI
    subgraph G_WEB["1. 클라이언트 및 웹 관제 (Web & Client)"]
        direction TB
        FRONTEND["🖥️ Frontend UI<br/>(Next.js :3000)"]
        WEB_API["⚙️ web-api (FastAPI / workers=1)<br/>Policy · RuntimeLifecycle · SQLite"]
        HAPROXY["🔒 docker-socket-proxy<br/>(HAProxy :2375 ACL)"]
        FRONTEND <-->|"REST API / Telemetry WS"| WEB_API
        WEB_API -->|"TCP :2375"| HAPROXY
    end

    %% 2. 중앙: 태스크 오케스트레이터
    subgraph G_WORKER["2. 태스크 실행 계층 (Task Worker)"]
        WORKER_NODE["🤖 pick_and_place_worker<br/>(P&P UseCase 상태 머신)"]
        HAPROXY -.->|"/var/run/docker.sock (제어)"| WORKER_NODE
    end

    %% 3. 좌측: 비전 및 스트리밍
    subgraph G_VISION["3. 비전 및 스트리밍 (Vision & Stream)"]
        direction TB
        CAM_NODE["📷 camera 컨테이너<br/>(realsense2_camera_node)"]
        VISION_NODE["👁️ vision 컨테이너<br/>(detection_node : YOLO+PCA)"]
        RELAY_NODE["🔄 stream-relay<br/>(One-way Topic Bridge)"]
        GW_NODE["📡 stream-gateway<br/>(MJPEG Server :8081)"]
        
        CAM_NODE -->|"/camera/... (SensorData QoS)"| VISION_NODE
        CAM_NODE -.->|"Raw Image Stream"| RELAY_NODE
        RELAY_NODE -->|"도메인 분리 발행"| GW_NODE
    end

    %% 4. 우측: 로봇 제어
    subgraph G_ROBOT["4. 로봇 제어 (Robot Control)"]
        direction TB
        ROBOT_NODE["🦾 robot-driver 컨테이너<br/>(DSR 모션 API + RG2 Modbus)"]
    end

    %% 5. 하단: 물리 하드웨어
    subgraph G_HW["5. 물리 하드웨어 (Hardware)"]
        direction TB
        CAM_HW["📷 RealSense D435i"]
        ROBOT_HW["🦾 Doosan M0609 + RG2"]
        CAM_HW -->|"USB Video / Depth"| CAM_NODE
        ROBOT_NODE <-->|"Ethernet / DSR / Modbus"| ROBOT_HW
    end

    %% 상하/좌우 핵심 통신선
    WEB_API -.->|"태스크 시작 / 관제"| WORKER_NODE
    GW_NODE -->|"MJPEG Stream"| FRONTEND

    WORKER_NODE <-->|"/rokey/vision/get_grasp_candidates (Srv)"| VISION_NODE
    WORKER_NODE <-->|"/robot_control_node/move_line, joint (Srv)"| ROBOT_NODE
    WORKER_NODE <-->|"/robot_control_node/gripper/command (Srv)"| ROBOT_NODE

    VISION_NODE -->|"/rokey/detections (BestEffort)"| WEB_API
    ROBOT_NODE -->|"/rokey/robot/snapshot (BestEffort)"| WEB_API
    WEB_API <-->|"/robot_control_node/emergency_stop (최우선 선점)"| ROBOT_NODE
```

---

## 2. 노드별 책임 경계 및 인터페이스 계약

### 1) `detection_node` (`rokey_p2_vision`)
* **역할**: 고정 물체 검출 및 RGB-D 기반 3D PCA 파지 후보군(`GraspCandidate[]`) 산출
* **특징**: 스트리밍 검출 토픽 발행과 파지 계산 서비스의 실행을 격리하여 상시 토픽 누락 방지

| 통신 종류 | 이름 | 메시지 / 서비스 타입 | QoS 정책 | 설명 |
| :--- | :--- | :--- | :--- | :--- |
| **Sub Topic** | `/camera/camera/color/image_raw` | `sensor_msgs/Image` | `SensorData` (Depth=1) | 실시간 컬러 프레임 |
| **Sub Topic** | `/camera/camera/aligned_depth_to_color/image_raw` | `sensor_msgs/Image` | `SensorData` (Depth=1) | 컬러 정렬 깊이 프레임 |
| **Sub Topic** | `/camera/camera/color/camera_info` | `sensor_msgs/CameraInfo` | `Reliable` | 카메라 내부 파라미터 |
| **Pub Topic** | `/rokey/detections` | `rokey_p2_interfaces/DetectionArray` | `BestEffort, Volatile, Depth=1` | 실시간 검출 바운딩 박스 및 3D 중심점 |
| **Srv Server** | `/rokey/vision/get_detection_pose` | `rokey_p2_interfaces/GetDetectionPose` | Service Default | 단일 물체 3D 위치 질의 (`success`, `pose_camera`) |
| **Srv Server** | `/rokey/vision/get_grasp_candidates` | `rokey_p2_interfaces/GetGraspCandidates` | Service Default | **PCA 기반 복수 파지 후보 배열 반환** (`GraspCandidate[]`) |

> ⚠️ **핵심 계약**: `get_grasp_candidates`의 응답 포즈는 **카메라 광학 좌표계(`camera_color_optical_frame`)** 기준 쿼터니언입니다. 사전 접근 포즈(`approach_pose`)는 비전이 계산하지 않고 Worker 상태 머신이 파지축(-Z) 오프셋으로 직접 계산합니다.

---

### 2) `robot_control_node` (`rokey_p2_robot`)
* **역할**: 두산 M0609 로봇 제어(DSR), RG2 그리퍼 Modbus 제어, 관측 텔레메트리 발행, 1순위 비상 정지 처리
* **특징**: ADR 0002에 따라 `emergency_stop`은 일반 모션 큐를 완전히 건너뛰어 1초 이내 정지 보장

| 통신 종류 | 이름 | 메시지 / 서비스 타입 | QoS 정책 | 설명 |
| :--- | :--- | :--- | :--- | :--- |
| **Pub Topic** | `/rokey/robot/snapshot` | `rokey_p2_interfaces/RobotSnapshot` | `BestEffort, Depth=1` | 실제 관측된 관절각, TCP 포즈, 링크 상태 |
| **Srv Server** | `/robot_control_node/emergency_stop` | `std_srvs/Trigger` | Service Default | **최우선 선점 비상 정지** (진행 중 모션 즉시 Abort) |
| **Srv Server** | `/robot_control_node/gripper/command` | `rokey_p2_interfaces/GripperCommand` | Service Default | 파지폭(`width_m`) / 파지력(`force_n`) 제어 및 실측 `grip_detected` 반환 |
| **Srv Server** | `/robot_control_node/move_joint` | `rokey_p2_interfaces/MoveJoint` | Service Default | 관절 모션 (`home` 및 안전 이송) |
| **Srv Server** | `/robot_control_node/move_line` | `rokey_p2_interfaces/MoveLine` | Service Default | 베이스 좌표계 직선 모션 (사전 파지 → 파지 접근) |

---

### 3) `pick_and_place_worker` (`task-worker` 프로세스)
* **역할**: 1단계 복합 P&P 시퀀스(파지 분석 → 접근 → 그립 → 이송 → 릴리즈)를 전담 실행하는 독립 워커
* **특징**: `web-api` 외부에서 실행되며, `ProcessSupervisor`에 의해 생명주기(시작/강제종료)가 관리됨

| 통신 종류 | 대상 노드 | 인터페이스 | 역할 |
| :--- | :--- | :--- | :--- |
| **Srv Client** | `detection_node` | `/rokey/vision/get_grasp_candidates` | 파지 후보 질의 |
| **Srv Client** | `robot_control_node` | `/robot_control_node/move_line`, `/move_joint` | 로봇 베이스 기준 모션 명령 |
| **Srv Client** | `robot_control_node` | `/robot_control_node/gripper/command` | 그리퍼 제어 및 파지 성공 피드백 확인 |
| **Sub Topic** | `robot_control_node` | `/rokey/robot/snapshot` | 로봇 실시간 관측 위치 동기화 |

---

### 4) `web-api` (`src/rokey_p2/api/main_ros.py`)
* **역할**: 웹 REST API 제공, WebSocket 텔레메트리 브로드캐스트, 작업 승인 큐, 비상 정지 4단계 라이프사이클 총괄
* **특징**: `uvicorn --workers 1` + 단일 rclpy context 유지 (ADR 0002). 직접 블로킹 모션 루프를 돌지 않음

| 통신 종류 | 대상 노드 | 인터페이스 | 역할 |
| :--- | :--- | :--- | :--- |
| **Srv Client** | `robot_control_node` | `/robot_control_node/emergency_stop` | 비상 정지 1단계 (`RobotSafety` 어댑터) |
| **Sub Topic** | `detection_node` | `/rokey/detections` | 대시보드 표시용 검출 캐시 |
| **Sub Topic** | `robot_control_node` | `/rokey/robot/snapshot` | 대시보드 WebSocket 텔레메트리 중계 |
| **Docker Client** | `docker-socket-proxy` | HTTP REST (`GET /containers/json`, `POST /stop`) | 비상 정지 2~3단계 (`ProcessSupervisor` 어댑터) |

---

## 3. 좌표계 변환 구조 (Hand-Eye Calibration)

비전 노드가 산출하는 포즈와 로봇 제어기가 필요로 하는 포즈의 좌표계 경계를 엄격히 분리합니다:

```
[카메라 광학 좌표계 (camera_color_optical_frame)]
    ↓  GraspCandidate.pose (x, y, z, qx, qy, qz, qw)
[Hand-Eye 변환 매트릭스 T_base_cam (config/calibration/hand_eye.yaml)]
    ↓  pick_and_place_worker 또는 TF2 변환 엔진이 변환 수행
[로봇 베이스 좌표계 (base_0)]
    ↓  Target Pose (x, y, z, roll, pitch, yaw) 또는 PosX
[robot_control_node (DSR 모션 API)]
```

* **변환 책임 주체**: `pick_and_place_worker`가 `config/calibration/`의 캘리브레이션 YAML을 로드하여 `T_base_cam * P_cam` 변환을 수행한 후 로봇 노드에 전송합니다.
* **사전 파지 오프셋**: 파지 지점 $P_{grasp}$에서 파지 접근 방향 단위벡터 $\hat{n}$의 반대 방향으로 $50\text{mm}$ 오프셋:
  $$P_{pre\_grasp} = P_{grasp} - 0.05 \cdot \hat{n}$$

---

## 4. 핵심 시나리오 시퀀스 다이어그램

### 시나리오 A: 1단계 파지 후보 산출 및 Pick & Place 실행

```mermaid
sequenceDiagram
    autonumber
    actor Operator as 웹 조작자 / UI
    participant WebAPI as web-api (FastAPI)
    participant Supervisor as ProcessSupervisor
    participant Vision as detection_node
    participant Worker as pick_and_place_worker
    participant Robot as robot_control_node

    Operator->>WebAPI: POST /api/tasks/start (task: pick_and_place)
    WebAPI->>WebAPI: RobotControlPolicy 상태 검증 (idle 확인)
    WebAPI->>Supervisor: start_worker("pick_and_place_worker")
    Supervisor->>Worker: 프로세스 기동 (Spawn and Run)
    Supervisor-->>WebAPI: Worker Started (PID or Container ID)
    WebAPI-->>Operator: 200 OK (Task Running)

    %% 1. 파지 후보 요청
    Worker->>Vision: srv: GetGraspCandidates(label="can")
    Vision-->>Worker: GraspCandidate[] (품질순 N개 후보 반환)

    %% 2. 파지 시도 루프
    loop 파지 후보 순회 (품질 높은 순서)
        Worker->>Worker: Hand-Eye 변환 및 Pre-Grasp 오프셋 산출 (-50mm)
        
        %% 사전 파지 이동
        Worker->>Robot: srv: move_line(PreGraspPose)
        Robot-->>Worker: Success
        
        %% 파지 접근 및 그리퍼 닫기
        Worker->>Robot: srv: move_line(GraspPose)
        Robot-->>Worker: Success
        Worker->>Robot: srv: GripperCommand(mode="grip", force_n=20)
        Robot-->>Worker: grip_detected=True (Success)

        alt 파지 성공 (grip_detected == True)
            Worker->>Robot: srv: move_line(RetractPose)
            Robot-->>Worker: Success
            Worker->>Robot: srv: move_joint(PlacePose)
            Robot-->>Worker: Success
            Worker->>Robot: srv: GripperCommand(mode="release")
            Robot-->>Worker: Success
            Worker->>Robot: srv: move_joint(HomePose)
            Robot-->>Worker: Success
            Note over Worker: Task Complete (Exit 0)
        else 파지 실패 (slip / grip_detected == False)
            Worker->>Robot: srv: GripperCommand(mode="release")
            Worker->>Robot: srv: move_line(PreGraspPose)
            Note over Worker: 다음 파지 후보(Candidate[i+1])로 재시도
        end
    end
```

---

### 시나리오 B: 비상 정지(Emergency Stop) 4단계 라이프사이클 (P1 계승 안전 계약)

```mermaid
sequenceDiagram
    autonumber
    actor Operator as 웹 조작자 / UI
    participant WebAPI as web-api (FastAPI)
    participant Safety as RobotSafety Adapter
    participant Robot as robot_control_node
    participant DSR as Doosan Controller
    participant Supervisor as ProcessSupervisor
    participant State as RuntimeStateStore

    Note over Robot,DSR: 로봇 작업(P&P) 실행 중
    Operator->>WebAPI: POST /api/runtime/stop
    WebAPI->>WebAPI: RuntimeLifecycle.stop() 진입 (_stop_lock 획득)

    %% 1단계: Robot Emergency Stop
    rect rgb(255, 230, 230)
    Note over WebAPI,Robot: [1단계] 로봇 하드웨어 비상 정지 (최우선 선점, 상한 2s 이하)
    WebAPI->>Safety: emergency_stop()
    Safety->>Robot: srv: Trigger (/emergency_stop) [모션 큐 선점]
    Robot->>DSR: DSR Emergency Stop / Abort
    DSR-->>Robot: Halted
    Robot-->>Safety: success=True (Robot stopped immediately)
    Safety-->>WebAPI: OK
    end

    %% 2단계: Managed Worker 확인
    rect rgb(255, 255, 230)
    Note over WebAPI,Supervisor: [2단계] 관리 대상 워커 실행 여부 확인
    WebAPI->>Supervisor: is_managed_running("pick_and_place_worker")
    Supervisor-->>WebAPI: True (Worker Running)
    end

    %% 3단계: Worker 종료
    rect rgb(230, 240, 255)
    Note over WebAPI,Supervisor: [3단계] 워커 프로세스 강제 정지
    WebAPI->>State: mark_stopping("robot stopped, stopping worker")
    WebAPI->>Supervisor: stop("pick_and_place_worker")
    Supervisor->>Supervisor: SIGTERM -> SIGKILL 워커 프로세스 회수
    Supervisor-->>WebAPI: OK (Worker Stopped)
    end

    %% 4단계: Runtime IDLE 전환
    rect rgb(230, 255, 230)
    Note over WebAPI,State: [4단계] 상태 잠금 해제 및 IDLE 안전 전환
    WebAPI->>State: mark_idle("safe stop complete")
    State-->>WebAPI: Status = IDLE
    WebAPI-->>Operator: 200 OK (Lifecycle Outcome: STOPPED)
    end
```

---

## 5. 단계1을 위한 로드맵 Phase 및 실기(Phase 1.5/4b) 구현 체크리스트

1. **Phase 1 (PC Fake 환경)**:
   - `rokey_p2_interfaces`의 `GetGraspCandidates.srv` 및 `GraspCandidate.msg` 계약 검증
   - Fake `ProcessSupervisor` 및 Fake `RobotSafety`를 통한 비상 정지 4단계 테스트(`test_runtime_lifecycle.py`)
   - `scripts/compose-up.sh` (fake 프로파일, `ROKEY_COMPOSITION=main`) 가동 확인
2. **Phase 1.5 (교육장 실기 데이터 수집)**:
   - RealSense D435i rosbag 기록 (RGB-D + CameraInfo)
   - Hand-Eye 캘리브레이션 매트릭스(`T_base_cam`) YAML 추출 및 `config/calibration/` 커밋
3. **Phase 2 & 3 (Vision 컨테이너화 및 가상 로봇)**:
   - rosbag 입력 기반 `detection_node`의 PCA 파지 후보 산출 회귀 테스트
   - 가상 로봇(`ROBOT_MODE=virtual`) 기반 `pick_and_place_worker` E2E 루프 검증
