# 웹-ROS 통합 아키텍처

## 이 문서의 지위

절마다 지위가 다릅니다. **충돌하면 ADR이 이깁니다.**

| 지위 | 절 | 읽는 법 |
| --- | --- | --- |
| **계약** | §9 (확정 결정), §2-2·§2-3 (ROS·HTTP 인터페이스) | 뒤집으려면 새 ADR이 필요합니다 |
| **사실** | §1 (데이터 흐름), §2-1 (서비스 책임), §4 (DDS 설정), §5 (레포 구조) | 코드·설정과 대조해 갱신합니다 |
| **계획** | §3 (compose), §6 (경계 테스트), §7 (마이그레이션), §8 (운영 규칙), §8.5·§8.7 | 아직 구현되지 않았고 순서는 [`planning/roadmap.md`](../planning/roadmap.md)가 정합니다 |

제어 평면 실행 모델(구 §6.5)은 [ADR 0002](../adr/0002-control-plane-execution-model.md)로
승격됐습니다. 이 문서에 사본을 두지 않습니다.

관련 문서: [`overview.md`](overview.md) (계층 의존성·불변 조건),
[`web-robot-control.md`](web-robot-control.md) (관제 상태 분리·API 기반),
[`planning/roadmap.md`](../planning/roadmap.md) (단계와 릴리즈).


### 유래

머지된 단계형 프로젝트 제안(`docs/planning/project-proposal.md`)의 실행 아키텍처입니다.
독립 설계 3안(rosbridge 중심 / FastAPI 게이트웨이 중심 / 하이브리드)을 경쟁시키고
3인 심사·3렌즈 적대적 검증(이슈 26건)을 거쳐 종합했으며, 이후 PR 리뷰의 2차 적대적
검토(DDS 격리·estop 실행 모델·스트리밍·영속화)를 반영해 §9의 미결정 4건과 컨베이어
안전 사슬을 확정 결정으로 승격했습니다. estop 실행 모델은 그 뒤 #11·#19 리뷰를 거쳐
ADR 0002가 됐습니다.

## 0. 핵심 결정 요약

| 결정 | 내용 | 이유 |
| --- | --- | --- |
| Web-ROS 통신 | **하이브리드 2평면**: 제어 평면 = FastAPI 게이트웨이(rclpy 어댑터 내장), 관측 평면 = 구독 전용 스트림 릴레이. **두 평면은 DDS 도메인도 분리**(제어=`ROS_DOMAIN_ID`, 관측=`+100`) | 쓰기 경로가 하나여야 정책 게이트 우회가 토폴로지로 불가능. AST "구독 전용" 검사는 보조 린트일 뿐 — 같은 도메인의 DDS participant는 런타임에 서비스 호출이 가능하므로, 격리의 실제 증거는 **도메인 분리 + localhost 바인드 + 서비스 미광고** |
| rosbridge_suite | **배제** | 프로토콜 자체가 publish/서비스 호출을 포함 — read-only는 "설정으로 막는" 것이라 설정 드리프트 한 번에 allowlist·안전 정지 순서가 웹소켓 한 줄로 우회됨. 전체 ROS graph 노출도 관측/명령 분리 원칙과 충돌 |
| DDS 네트워크 | ROS 컨테이너 전부 `network_mode: host` + lo 고정 CycloneDDS(단일 xml) + `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 이중 잠금 + `ROS_DOMAIN_ID` .env 필수 주입 | compose bridge 네트워크에서 멀티캐스트 discovery 불성립. xml 부재·오설정 시 CycloneDDS가 전 NIC로 fail-open하므로 discovery range가 두 번째 자물쇠(구 `ROS_LOCALHOST_ONLY`는 Jazzy에서 deprecated). 호스트 26.04여도 컨테이너는 Jazzy 유지 |
| Frontend | Next.js + 브라우저는 **same-origin**만. 프록시 대상은 `host.docker.internal`(extra_hosts host-gateway) — frontend는 bridge 네트워크라 rewrite의 `localhost`는 자기 컨테이너를 가리킴 | `NEXT_PUBLIC_*` 빌드 타임 인라인 함정 + 쓰기 경로 이원화 방지. uvicorn·stream은 `127.0.0.1` 바인드로 LAN 직접 노출 차단 |
| 기존 코드 | `src/rokey_p2` 레이어·`ros2/` 워크스페이스·`create_app` 게이트웨이 **그대로 확장** | 인증·allowlist·정책 게이트·안전 정지 순서가 이미 구현·테스트됨 |

## 1. 전체 데이터 흐름

한 장에 제어·판정·관측을 모두 그리면 화살표가 겹친다. **어디에 무엇이 있는지**와
**무엇이 어떤 순서로 흐르는지**를 나눈다. 라우트·QoS·프로파일 숫자는 §2·§3에 있다.

공통 전제 (그림에 반복하지 않음):

- ROS 컨테이너는 `network_mode: host`, CycloneDDS는 lo, discovery는 `LOCALHOST`
- 제어 도메인 = `ROS_DOMAIN_ID`, 관측 도메인 = `+100` (같은 graph에서 로봇 서비스를 볼 수 없음)
- `web-api`와 `stream-gateway`는 `127.0.0.1`만 연다. 브라우저는 Next.js same-origin만 호출한다
- 로봇 쓰기는 FastAPI → policy → `adapters/ros` 한 길뿐이다

### 1-1. 배치

위가 사람, 아래가 장비다.

```mermaid
flowchart TB
  UI["브라우저 · Next.js"]

  subgraph HOST["단일 호스트"]
    direction LR
    subgraph CTRL["제어 평면 · web-api · ROS_DOMAIN_ID"]
      API["FastAPI"]
      APP["policy · pipeline · 승인 큐"]
      ADP["adapters/ros"]
      LLM["LLM adapter"]
    end
    subgraph ROS["ROS2 Jazzy"]
      CAM["camera"]
      YOLO["vision"]
      DRV["robot-driver · profile real"]
      CAM --> YOLO
    end
    subgraph OBS["관측 평면 · 도메인 +100"]
      RLY["one-way relay · 이미지만"]
      SG["stream-gateway · MJPEG"]
      RLY --> SG
    end
  end

  ROBOT["Doosan M0609 + RG2"]

  UI -->|"HTTP / WS"| API
  UI -->|"MJPEG · 쿠키"| SG
  ADP -->|"명령 / 실측"| DRV
  DRV -->|"TCP"| ROBOT
  YOLO -->|"/rokey/detections"| ADP
  CAM -->|"compressed"| RLY
  APP -.->|"draft만"| LLM
```

왼쪽이 쓰기 권한 있는 제어 평면, 가운데가 카메라·추론·드라이버, 오른쪽이 영상 전용 관측 평면이다. 로봇은 드라이버와만 TCP로 붙는다.

### 1-2. 제어 경로 — 로봇을 움직이거나 멈춘다

화면의 버튼은 시각화일 뿐이고, 서버가 allowlist 밖에서 받은 명령은 422다.
telemetry는 마지막 보낸 명령이 아니라 **드라이버가 관측한 값**만 올린다.

```mermaid
sequenceDiagram
  actor Op as 운영자
  participant UI as Next.js
  participant API as FastAPI
  participant Pol as RobotControlPolicy
  participant Adp as adapters/ros
  participant Drv as robot-driver
  participant Robot as M0609

  Op->>UI: 관제
  UI->>API: POST /api/robot/commands
  API->>Pol: home / jog / stop / emergency_stop
  Pol->>Adp: 통과한 명령만
  Adp->>Drv: service / topic
  Drv->>Robot: TCP
  Robot-->>Drv: 실측
  Drv-->>Adp: telemetry
  Adp-->>API: RobotSnapshot
  API-->>UI: GET /api/robot, WS telemetry
  Note over API,Robot: 정지는 POST /api/runtime/stop — estop이 작업보다 앞
```

### 1-3. 판정 경로 — 보고 초안을 내고 정책이 닫는다

카메라 프레임 레이트에 파이프라인을 달지 않는다. 트리거는 운영자 요청 또는
1~2Hz 샘플러이고, 오래된 stamp는 fail-closed다.

```mermaid
sequenceDiagram
  participant Cam as camera
  participant Yolo as vision
  participant Adp as adapters/ros
  participant Pipe as InspectionPipeline
  participant LLM as LLM adapter
  participant Pol as DecisionPolicy
  participant Q as 승인 큐
  participant API as FastAPI

  Cam->>Yolo: Image
  Yolo->>Adp: /rokey/detections
  Adp->>Pipe: Evidence + TraceContext
  Pipe->>LLM: draft 요청
  LLM-->>Pipe: DecisionDraft 비신뢰
  Pipe->>Pol: draft + evidence
  Pol-->>Q: accepted / needs_review
  Q-->>API: 검토 UI
  Note over Pipe,Pol: Policy만 최종 판정. LLM은 장비를 직접 건드리지 않음
```

### 1-4. 관측 경로 — 영상만, 로봇 서비스는 보이지 않음

relay가 제어 도메인에서 압축 이미지만 받아 관측 도메인으로 넘긴다.
stream-gateway는 그 도메인에만 있어서 로봇 서비스를 discovery조차 못 한다.

```mermaid
sequenceDiagram
  participant Cam as camera
  participant Rly as one-way relay
  participant SG as stream-gateway
  participant UI as Next.js

  Cam->>Rly: compressed image 제어 도메인
  Rly->>SG: 같은 이미지 관측 도메인 +100
  UI->>SG: GET MJPEG 쿠키
  SG-->>UI: 프레임 drop-oldest
  Note over Rly,SG: 이미지만. publisher/service client 없음
```

## 2. 서비스 책임과 통신 인터페이스

### 2-1. 컨테이너(서비스) 책임

| 서비스 | 이미지 기반 | 책임 | 네트워크 |
| --- | --- | --- | --- |
| `dds-check` | busybox (**비특권**, one-shot) | `sysctl -n net.core.rmem_max` ≥ 64MB 확인만 — 미달이면 명확한 exit code로 기동 거부. **privileged로 커널을 바꾸는 서비스는 두지 않는다** (sysctl 적용은 host-setup.sh 전용) | host |
| `camera` | ros:jazzy + realsense2_camera | RealSense D435i 드라이버. 프로파일은 `config/camera/d435i.yaml` 단일 소스 — **pointcloud.enable=false, accel/gyro off** 명시. 장치는 `/dev` 전체가 아니라 **RealSense 노드(video/media)만** 바인딩. **`profiles: ["camera", "real"]`** — 기본 기동(집)에서는 안 뜸. `--profile camera`는 카메라만, `--profile real`은 카메라+`robot-driver`. healthcheck는 `import rclpy`가 아니라 **최근 N초 내 프레임 stamp 갱신** 기준, 무수신 워치독→`hardware_reset` 1회→실패 시 nonzero exit로 재시작(백오프 최대 3회/분) | host |
| `vision` | ros:jazzy + CUDA torch 스택 | `detection_node`: YOLO 추론 → `/rokey/detections`. 구독·발행 QoS **BEST_EFFORT + KeepLast(1) + VOLATILE**, 처리 중 신규 프레임은 명시적 drop. 모델 미탑재 시 침묵 | host |
| `robot-driver` | ros:jazzy + dsr/bringup | 두산 M0609 + RG2 bringup. **`profiles: ["real"]`** — 집(fake) 기동에서는 아예 안 뜸 | host |
| `web-api` | ros:jazzy + rokey_p2 | **제어 평면**. FastAPI 게이트웨이 + `adapters/ros`(rclpy). 유일한 쓰기 경로. **`--host 127.0.0.1 --workers 1` 고정**. 실행 모델은 §6.5. SIGTERM 시 estop만 시도(`stop_grace_period: 30s`) | host |
| `stream-gateway` | ros:jazzy + aiohttp | **관측 평면 — 관측 도메인(+100)에서만 동작**: 제어 도메인의 로봇 서비스를 discovery조차 못 함. one-way relay(제어 도메인 구독 → 관측 도메인 발행, 이미지 한정, `start_parameter_services=False`)가 유일한 연결. AST 검사는 보조 린트 | host, 127.0.0.1 바인드 |
| `frontend` | node → Next.js standalone | 대시보드 UI. rewrites 대상은 `host.docker.internal`(extra_hosts: host-gateway) — bridge 컨테이너에서 `localhost`는 자기 자신 | bridge, :3000 |
| `docker-socket-proxy` | tecnativa/docker-socket-proxy | ProcessSupervisor용 Docker API. **host 네트워크 금지 — 내부 bridge + `127.0.0.1:2375` 바인드**, 권한은 stop/inspect 최소만(`POST=1` 전면 허용 금지) | 내부 bridge |

### 2-2. ROS 인터페이스 (레포의 실제 정의 기준 — `ros2/rokey_p2_interfaces`)

| 이름 | 타입 | 방향 |
| --- | --- | --- |
| `/camera/camera/color/image_raw` | `sensor_msgs/Image` | camera 발행 → vision·adapters 구독 |
| `/camera/camera/depth/image_rect_raw` | `sensor_msgs/Image` | camera 발행 (네이티브 depth, 보통 848×480). 컬러 bbox(1280×720)와 해상도가 달라 **그랩 ROI·`GetDetectionPose`에 쓰지 않음** |
| `/camera/camera/aligned_depth_to_color/image_raw` | `sensor_msgs/Image` | camera 발행 (aligned-to-color). **그랩 ROI와 `GetDetectionPose`의 depth 입력** |
| `/camera/camera/color/image_raw/compressed` | `sensor_msgs/CompressedImage` | camera 발행 → stream-gateway 구독. **`ros-jazzy-compressed-image-transport` 설치 필수** — 미설치 시 토픽이 존재하지 않고 릴레이는 빈 화면으로 침묵 실패 |
| `/rokey/detections` | `rokey_p2_interfaces/DetectionArray` (header, source_model, model_version, Detection[] — 각 Detection은 배열 내 유일 `detection_id`) | vision(detection_node) 발행 → web-api 어댑터 구독. `has_position=false`면 3D 좌표 무효 |
| `/rokey/voice/intent` | `rokey_p2_interfaces/VoiceIntent` (정책 게이트 통과 후 status 포함) | voice_node 발행 (후속 단계) |
| `/robot_control_node/emergency_stop` | `std_srvs/Trigger` | robot 노드 서비스 ← web-api의 RobotSafety 어댑터 호출 |
| `/rokey/vision/get_detection_pose` (확정) | `rokey_p2_interfaces/srv/GetDetectionPose` — request `{detection_id, label, max_age_ms}`, response `{success, detection, stamp, trace}` | **3D 좌표의 단일 계약**: 마지막 `DetectionArray`를 재사용하는 신선 샘플 서비스 (별도 depth 파이프라인 금지). 빈 `detection_id`는 label 매칭 폴백이며 0건·2건 이상은 `success=false`. 구 `od_msg/SrvDepthPosition`은 마이그레이션 기간에만 이 서비스로 위임하는 shim 후 폐기 |
| `/rokey/vision/get_grasp_candidates` | `rokey_p2_interfaces/srv/GetGraspCandidates` — request `{detection_id, label, max_age_ms, max_candidates}`. YOLO bbox + **aligned-to-color** depth ROI만 입력 (`depth/image_rect_raw` 금지). response는 `GraspCandidate[]`(Pose 쿼터니언·width·quality 내림차순, v1 `strategy="geometry-1d-pca-rg2"`). `approach_pose` 없음. ZYZ/`posx`는 `adapters/ros/robot.py` | **파지 계획 계약** (지각과 분리): 복수 후보로 3단계 재시도 타입 보장. 기하 모듈은 main에 있고, `detection_node` 배선은 트랙 A. 상세: [파지-계약-설계.md](../../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md) |
| `/robot_control_node/gripper/command` | `rokey_p2_interfaces/srv/GripperCommand` — `{mode, width_m, force_n}` → `{success, final_width_m, grip_detected}` | RG2 그리퍼 제어 (robot 노드의 Modbus 경유). `grip_detected`는 실측 피드백만 — 명령에서 추측 금지. 상세: [파지-계약-설계.md](../../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md) |

카메라 네임스페이스 주의: realsense 노드를 `ros2 run`으로 띄우면 래퍼 버전에 따라
`/camera/camera/...` 또는 `/camera/...`가 됩니다. 토픽 이름은 compose 인라인이 아니라
`config/stream_topics.yaml` 한 파일에서 관리하고, 기동 후 `ros2 topic list`로 검증합니다.
그랩 ROI와 `GetDetectionPose`는 `/camera/camera/aligned_depth_to_color/image_raw` 를
씁니다. 네이티브 `depth/image_rect_raw` 는 컬러 bbox와 해상도가 다릅니다.

### 2-3. HTTP/WS 인터페이스 (제어 평면 — 기존 라우트 + 신규)

| 라우트 | 인증 | 설명 |
| --- | --- | --- |
| `GET /api/health` | 없음 | 헬스체크 (무인증은 이것만) |
| `GET /api/runtime`, `GET /api/robot` | 조회 토큰 | RuntimeSnapshot / RobotSnapshot(관측값만). `#51`에서 적용됨 — `tests/test_api.py`의 공개 조회 계약도 401로 바꿨다. `GET /api/health`만 무인증으로 남는다 |
| `POST /api/robot/commands` | 운영자 토큰 | RobotCommandKind(home/jog/stop/emergency_stop)만, 그 외 422 |
| `POST /api/runtime/stop` | 운영자 토큰 | P1 안전 정지 시퀀스 (실패 시 idle 미전환) |
| `POST /api/review-queue` | 운영자 토큰 | 승인 큐 투입. 운영자가 손으로 한 건 넣는 투입 경로. `source`는 서버가 `"operator"`로 박아 출처 위조를 막고, `emergency_stop`은 422(ADR 0002 결정 4의 두 진입점 전용). 투입은 로봇을 호출하지 않는다 — 실행은 decision에서만. 어떤 파이프라인이 스스로 넣는지는 `docs/planning/project-brief.md` "안전" 행 미정 |
| `GET /api/review-queue`, `POST /api/review-queue/{id}/decision` | 운영자 토큰 | needs_review 승인 큐. **승인의 실행은 반드시 `RobotControlService.execute`(동일 정책 게이트)를 경유** — 두 번째 쓰기 경로 금지. Pick&Place는 RobotCommandKind에 넣지 않고 별도 application use case + 같은 게이트(ADR로) |
| `GET /api/rules` | 조회 토큰 | 규칙 저장소 조회 (관통 축 2) |
| `POST /api/stream-session` | 운영자 토큰 | 스트림 인증: **쿼리 티켓 금지** — `Set-Cookie`(HttpOnly, SameSite=Strict, Path=/stream, 짧은 Max-Age) 발급, stream-gateway는 쿠키만 검증. `NEXT_PUBLIC_*`에 토큰류 금지 |
| `WS /api/ws/telemetry` | 조회 토큰 (헤더, 또는 브라우저는 첫 프레임 `{"type": "auth", "view_token": …}` — #92) | 1~5Hz 관측 push (`runtime` / `robot` / `detections`). `detections: null`은 미관측(fake composition 기본). 빈 배열+`source_model`은 "모델이 0건을 봤다". `has_position=false`면 `position` 키 생략. 30Hz DetectionArray를 웹에 직결하지 않음. `revision` 단조 증가로 역행 갱신 폐기 |
| `GET /api/camera/snapshot` | 운영자 토큰 | 고해상 1장 (승인 큐 근거 프레임은 제어 평면 소속) |

UI 규율: **명령 버튼 활성/비활성은 반드시 backend 응답 기준**, 스트림은 시각화 전용.
frontend에 API 재전송/프록시 라우트 신설 금지(쓰기 경로 단일성) — rewrites 프록시만 허용.

## 3. Docker Compose (복사-실행 가능)

전제조건 (호스트 1회):

```bash
# scripts/host-setup.sh — 최소 침습 원칙 (공용 실습 PC 전제):
#  * CycloneDDS xml이 요구하는 것은 min=64MB 뿐 — a08의 2GB/256MB 블록을 복붙하지 않는다.
#  * rmem_default/wmem_default는 호스트 전체 신규 소켓에 영향 → **변경 금지**.
#  * 현재값을 백업하고, 64MB 미만일 때만 조건부 상향. host-teardown.sh로 원복 가능.
sysctl -n net.core.rmem_max net.core.wmem_max > /var/tmp/rokey-sysctl.bak
NEED=67108864
for k in net.core.rmem_max net.core.wmem_max; do
  [ "$(sysctl -n $k)" -lt "$NEED" ] && sudo sysctl -w $k=$NEED
done
# 대용량 UDP fragment 재조립 (lo 이미지 토픽용) — 상향만, 하향 금지
[ "$(sysctl -n net.ipv4.ipfrag_high_thresh)" -lt 134217728 ] \
  && sudo sysctl -w net.ipv4.ipfrag_high_thresh=134217728
# RealSense udev: scripts/host-setup.sh 가
# config/udev/99-rokey-realsense.rules 를 /etc/udev/rules.d/ 에 복사하고
# udevadm control --reload-rules && udevadm trigger 한다.
# 확인:
ls -l /dev/video-rs-color /dev/video-rs-depth
# 심링크가 없거나 잘못된 노드면, 후보 video 노드에서 name 을 읽는다:
#   udevadm info -a -n /dev/videoN | grep ATTR{name}
# RGB / Depth 구분이 규칙과 맞는지 본다. 실기 확인은 월요일 M11(마스터PC(클로드)).
```

`.env` (`.env.example`로 키만 커밋, 실값 커밋 금지):

```bash
ROS_DOMAIN_ID=            # 팀 고유값, 미설정 시 기동 거부(:? 가드).
                          # 배정표는 §4-1 — 마스터 PC 스택=60(관측 160), 개인 작업 61~64.
                          # 번호는 기계가 아니라 어느 DDS 그래프에 붙느냐. 개인 작업은
                          # 어느 기계에서 하든 자기 번호, 60 은 스택 연동을 큐 항목으로 띄울 때만.
                          # 교육장 공유 LAN에서 타 팀과 절대 겹치지 않게 — 문서 예시를
                          # 복사하지 말고 팀별 대역(예: 조번호 기반)으로 합의. .bashrc의
                          # 교육 기본값(99)과도 교차 확인.
OBSERVE_DOMAIN_OFFSET=100 # 관측 평면 도메인 = ROS_DOMAIN_ID + 100
ROBOT_IP=192.168.1.100    # 교육장 값. 코드/compose에 하드코딩 금지
ROBOT_MODE=virtual        # real은 교육장에서 --profile real과 함께 명시적으로만
ROKEY_OPERATOR_TOKEN=     # 쓰기 명령용
ROKEY_VIEW_TOKEN=         # 조회 전용 (차등 보안)
STREAM_COOKIE_SECRET=     # 스트림 쿠키 서명 시크릿 (web-api·stream-gateway 공유)
STREAM_COOKIE_SECURE=1    # TLS 종단 뒤 1, 평문 http 로컬 검증에서만 0 (§8.7-4)
ROKEY_DB_PATH=data/rokey_p2.db   # 로컬 uvicorn용. compose는 named volume /data 를 쓴다 (§9-3)
ROKEY_COMPOSITION=main    # main=fake(기본) / main_ros=실 어댑터 (composition root 이원화)
                          # 규칙: (--profile real) XOR (main_ros). Compose는 활성 profile을
                          # 컨테이너 env에 주입하지 않으므로 컨테이너 entrypoint로는 검사
                          # 불가(검증됨) — 검사는 scripts/compose-up.sh wrapper가 수행하고,
                          # 운영 기동은 반드시 wrapper 경유로만 한다.
ROBOT_STACK=compose       # 로봇 스택 위치. host=호스트 bringup(main_ros 와만, real 과 배타)
ROKEY_MOTION_RESULT_TIMEOUT_SECONDS=20  # main_ros 전용, 저장소 기본값 없음(ADR 0002).
                          # compose가 web-api 로 전달. 비어 있으면 main_ros 기동 거부
```

`compose.yaml`:

```yaml
# 핵심: config/cyclonedds/cyclonedds.xml 이 lo(loopback) 고정 멀티캐스트이므로
# compose 기본 bridge 네트워크에서는 DDS discovery가 성립하지 않는다.
# → ROS가 도는 모든 서비스는 network_mode: host (ports: 무시됨 — 곧 호스트 포트).
# 주의: YAML anchor merge는 리스트를 병합하지 않는다 — volumes를 재정의하는 서비스는
# cyclonedds 마운트를 반드시 다시 기재할 것.

x-ros-common: &ros-common
  network_mode: host
  restart: unless-stopped
  depends_on:
    dds-check: { condition: service_completed_successfully }
  environment: &ros-env
    RMW_IMPLEMENTATION: rmw_cyclonedds_cpp
    ROS_DOMAIN_ID: ${ROS_DOMAIN_ID:?set team-unique domain id in .env}
    ROS_AUTOMATIC_DISCOVERY_RANGE: LOCALHOST   # 두 번째 자물쇠 — xml 부재/오설정 시 전 NIC fail-open 차단
    CYCLONEDDS_URI: file:///etc/cyclonedds/cyclonedds.xml
    PYTHONUNBUFFERED: "1"
  volumes:
    - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
  # 각 서비스 entrypoint 첫 줄: test -s /etc/cyclonedds/cyclonedds.xml || exit 3 (xml 부재 = fail-closed)

services:
  dds-check:                     # one-shot 검사 전용 — privileged로 커널을 바꾸는 서비스는 두지 않는다
    image: busybox:1.36
    network_mode: host
    command: sh -c "[ $$(sysctl -n net.core.rmem_max) -ge 67108864 ] ||
      { echo 'run scripts/host-setup.sh first (rmem_max < 64MB)'; exit 1; }"
    restart: "no"

  camera:
    <<: *ros-common
    profiles: ["camera", "real"]  # 기본 기동에서는 안 뜸. camera 단독 또는 real 과 함께
    build: { context: ., dockerfile: docker/camera.Dockerfile }   # + ros-jazzy-compressed-image-transport
    # D435i는 /dev/video* 5~6개 + /dev/media* 를 연다. /dev 전체 마운트는 금지(타 USB 장치까지
    # reset 가능해짐) — host-setup.sh가 udev rule로 부여한 RealSense 노드만 나열해 바인딩한다.
    # 장치 목록은 scripts/list-realsense-devs.sh 로 생성 (v4l2-ctl --list-devices 기반).
    devices:
      - /dev/video-rs-color:/dev/video-rs-color     # udev SYMLINK 예시 — 실제 노드는 스크립트가 채움
      - /dev/video-rs-depth:/dev/video-rs-depth
    volumes:
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
      - ./config/camera/d435i.yaml:/etc/rokey/d435i.yaml:ro
    # d435i.yaml 고정값: color 1280x720x30, depth 848x480x30, align_depth.enable=true,
    #                    pointcloud.enable=false, accel/gyro off, initial_reset은 기동 1회만
    command: >
      ros2 run realsense2_camera realsense2_camera_node
      --ros-args --params-file /etc/rokey/d435i.yaml
    healthcheck:                 # "노드 생존"이 아니라 "프레임 흐름"을 검사
      test: ["CMD", "python3", "/opt/rokey/frame_health.py", "--topic", "/camera/camera/color/image_raw", "--max-age", "3"]
      interval: 15s
    # 노드 내 워치독: 1s 무수신 → hardware_reset 1회 → 실패 시 nonzero exit (재시작 백오프 최대 3회/분)

  vision:                        # 구 yolo-detection 대체 — sleep infinity + docker exec 패턴 폐기
    <<: *ros-common
    build: { context: ., dockerfile: docker/vision.Dockerfile }
    # vision.Dockerfile: FROM ros:jazzy-ros-base-noble
    #   apt: ros-jazzy-cv-bridge ros-jazzy-rmw-cyclonedds-cpp ros-jazzy-compressed-image-transport ...
    #   pip(--break-system-packages): "numpy<2"(--ignore-installed) →
    #        torch==2.11.0 torchvision==0.26.0 (cu128 index) → "ultralytics<9" "opencv-python<4.10"
    #   COPY ros2/ → RUN colcon build --merge-install (설치 위치 /opt/rokey_ws — 바인드 마운트 없음)
    #   RUN python3 -c "import numpy; assert numpy.__version__.startswith('1.')"  # 빌드 시점 검증
    gpus: all                    # 구형 compose는 deploy.resources.reservations.devices 문법
    shm_size: 1g                 # 추론 전용 — 학습용 8g는 불필요 (학습은 별도 잡)
    environment:
      <<: *ros-env
      NVIDIA_VISIBLE_DEVICES: "0"
    volumes:
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
      - models:/models           # 가중치는 named volume — 버전은 models/MANIFEST.md + TraceContext로 추적
    command: bash -lc "source /opt/rokey_ws/install/setup.bash && ros2 run rokey_p2_vision detection_node
      --ros-args --params-file /opt/rokey_ws/config/default.yaml"
    labels: [ "rokey.managed=true" ]   # ProcessSupervisor 관리 대상 표시

  robot-driver:
    <<: *ros-common
    profiles: ["real"]           # 집(fake) 기동에서는 아예 뜨지 않음 — 교육장에서만 --profile real
    build: { context: ., dockerfile: docker/robot.Dockerfile }
    environment:
      <<: *ros-env
      ROBOT_IP: ${ROBOT_IP:?set in .env}
    volumes:
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
    command: >
      ros2 launch m0609_rg2_bringup bringup.launch.py
      mode:=${ROBOT_MODE:-virtual} host:=${ROBOT_IP} port:=${ROBOT_PORT:-12345}

  web-api:                       # 제어 평면 — 유일한 쓰기 경로. depends_on robot-driver 금지:
    <<: *ros-common              #   드라이버 부재는 RobotSnapshot link=DISCONNECTED → 503으로 관측한다.
    build: { context: ., dockerfile: docker/api.Dockerfile }      # ros-base + rmw-cyclonedds + pip install -e .
    stop_grace_period: 30s       # SIGTERM 시 lifespan에서 P1 정지 시퀀스 시도
    environment:
      <<: *ros-env
      ROKEY_OPERATOR_AUTH_ENABLED: "1"              # 실기 프로파일에서 0이면 entrypoint가 기동 거부
      ROKEY_OPERATOR_TOKEN: ${ROKEY_OPERATOR_TOKEN:?set in .env, never commit}
      ROKEY_VIEW_TOKEN: ${ROKEY_VIEW_TOKEN:?}
      STREAM_COOKIE_SECRET: ${STREAM_COOKIE_SECRET:?}
      FRONTEND_ORIGIN: http://localhost:3000        # CORS allow_origins 명시 목록 (와일드카드 금지)
      DOCKER_HOST: tcp://127.0.0.1:2375             # socket-proxy 경유 (소켓 직접 마운트 금지)
      ROKEY_DB_PATH: /data/rokey_p2.db              # 승인 큐·규칙 저장소 (sqlite3 + WAL, §9-3)
      STREAM_COOKIE_SECURE: ${STREAM_COOKIE_SECURE:-1}   # 평문 http 로컬 검증에서만 0 (§8.7-4)
    volumes:                       # anchor merge는 리스트를 병합하지 않는다 — cyclonedds 재기재
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
      - data:/data                 # named volume — `compose down -v`는 승인 이력을 지운다
    # composition root 이원화: 기본 main(fake) — 실 어댑터는 main_ros 를 .env로 명시할 때만.
    # (--profile real) XOR (main_ros) 가드는 scripts/compose-up.sh wrapper가 수행 (컨테이너는
    #   활성 profile을 알 수 없음 — 검증됨). fake 웹 + 실 드라이버 / 실 웹 + 드라이버 부재 차단.
    # LAN 직접 노출 금지: 127.0.0.1 바인드 + --workers 1 (rclpy context는 프로세스당 1개, §6.5)
    command: uvicorn rokey_p2.api.${ROKEY_COMPOSITION:-main}:app --host 127.0.0.1 --port 8000 --workers 1
    healthcheck:
      test: ["CMD", "python3", "-c",
             "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')"]
      interval: 15s

  stream-relay:                  # one-way relay: 제어 도메인 구독 → 관측 도메인 발행 (이미지 한정)
    <<: *ros-common              # rclpy context 2개(도메인별), 서비스 클라이언트/파라미터 서비스 미생성
    build: { context: ., dockerfile: docker/stream.Dockerfile }
    volumes:
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
      - ./config/stream_topics.yaml:/etc/rokey/stream_topics.yaml:ro   # 토픽 allowlist 단일 소스(파일만, 런타임 변경 불가)
    environment:
      <<: *ros-env
      OBSERVE_DOMAIN_OFFSET: ${OBSERVE_DOMAIN_OFFSET:-100}
    # 같은 이미지를 쓰는 두 서비스는 역할별 command 명시가 필수 (service name은 컨테이너에
    # 실행 역할로 전달되지 않음 — 검증됨). CI는 렌더 결과의 두 command가 서로 다른지 검사.
    command: ["python3", "-m", "rokey_p2_stream.relay"]

  stream-gateway:                # 관측 평면 — **관측 도메인(+100)에만 합류**: 제어 도메인의 로봇
    <<: *ros-common              # 서비스를 discovery조차 못 함. AST 검사는 보조 린트일 뿐.
    build: { context: ., dockerfile: docker/stream.Dockerfile }
    volumes:
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
    environment:
      RMW_IMPLEMENTATION: rmw_cyclonedds_cpp
      # compose는 산술 불가 — entrypoint가 ROS_DOMAIN_ID=BASE+OFFSET 으로 재export 후 실행
      ROS_DOMAIN_BASE: ${ROS_DOMAIN_ID:?}
      OBSERVE_DOMAIN_OFFSET: ${OBSERVE_DOMAIN_OFFSET:-100}
      ROS_AUTOMATIC_DISCOVERY_RANGE: LOCALHOST
      CYCLONEDDS_URI: file:///etc/cyclonedds/cyclonedds.xml
      STREAM_COOKIE_SECRET: ${STREAM_COOKIE_SECRET:?}
      STREAM_BIND: "${STREAM_BIND:-172.17.0.1:8081}"  # host 네트워크: 0.0.0.0 은 LAN 노출, 127.0.0.1 은 bridge 에서 미도달
    volumes:
      - ./config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro
      - ./config/stream_topics.yaml:/etc/rokey/stream_topics.yaml:ro   # 릴레이와 같은 파일 — 없으면 기동 즉시 죽는다
    command: ["python3", "-m", "rokey_p2_stream.gateway"]
    # Node 옵션: start_parameter_services=False, start_parameter_event_publisher=False.
    # HTTP: GET만 허용(바디 있는 요청 404), MJPEG-only, 쿠키 인증(쿼리 티켓 금지),
    #       JPEG 인코딩 프레임당 1회 → fan-out, 누적 버퍼 금지, 구독 N초 무수신 = healthcheck fail

  docker-socket-proxy:           # ProcessSupervisor 최소 권한 — host 네트워크 금지
    # tecnativa env 방식은 요구 권한을 표현하지 못한다 (검증됨): 0.1 태그에는 ALLOW_STOP
    # ACL이 없고, 어느 버전이든 POST=1 없이는 모든 POST가 먼저 거부되며, POST=1을 켜면
    # CONTAINERS=1의 넓은 ACL과 결합돼 "POST 전면 허용 금지"를 위반한다.
    # → repo 소유 HAProxy 설정으로 method+path 화이트리스트만 허용:
    #    docker/socket-proxy/haproxy.cfg — inspect GET(/containers/*/json)과
    #    stop POST(/containers/*/stop)만 allow, 나머지 deny.
    image: haproxy:3-alpine
    networks: [ supervisor ]
    ports: [ "127.0.0.1:2375:2375" ]                # loopback만 — LAN에서 2375는 거부되어야 함
    volumes:
      - ./docker/socket-proxy/haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro
      - /var/run/docker.sock:/var/run/docker.sock:ro

  frontend:                      # DDS 불필요 — 유일한 bridge + ports
    build:
      context: ./web/frontend
      dockerfile: ../../docker/frontend.Dockerfile
    # 0.0.0.0 공개 금지 — 교육장 공유 LAN에도 열린다. 원격은 tailscale serve로 (§8.7).
    ports: ["127.0.0.1:3000:3000"]
    environment: { HOSTNAME: 0.0.0.0, PORT: 3000 }   # 컨테이너 내부 바인드 (§8.7-5)
    extra_hosts: [ "host.docker.internal:host-gateway" ]
    restart: unless-stopped
    # 브라우저는 same-origin만: next.config.js rewrites 목표는 반드시
    #   http://host.docker.internal:8000 (/api), http://host.docker.internal:8081 (/stream)
    #   — bridge 컨테이너에서 localhost는 자기 자신이라 프록시가 무조건 실패한다.
    # MJPEG는 Next rewrite가 버퍼링할 수 있음 → /stream 은 버퍼링 없는 경로(nginx
    #   proxy_buffering off) 또는 Next route handler 스트리밍 passthrough 로 검증 필수.
    # NEXT_PUBLIC_* 에 토큰·호스트 IP 굽지 않는다 (빌드 타임 인라인 + 번들 공개).

networks:
  supervisor: {}

volumes:
  models:
  data:                          # 승인 큐·규칙 저장소 sqlite (§9-3) — down -v 는 승인 이력 삭제
```

기동:

```bash
bash scripts/host-setup.sh                 # 최초 1회
scripts/compose-up.sh                      # 집: fake 스택 (camera·robot-driver 없음)
scripts/compose-up.sh --profile camera     # 카메라만 (실기 장치 필요, robot-driver 없음)
scripts/compose-up.sh --profile real       # 교육장: camera + robot-driver
                                           # (.env에 ROKEY_COMPOSITION=main_ros)
```

## 4. 호스트-컨테이너 CycloneDDS 통신 설정

1. **단일 소스는 컨테이너 쪽**: `config/cyclonedds/cyclonedds.xml`(lo 인터페이스, 64MB min)을
   전 ROS 컨테이너에 `:ro` 마운트. **호스트의 `~/.config/cyclonedds/cyclonedds.xml`은 건드리지
   않는다** — symlink로 덮으면 기존 호스트 노드(구 yolo-detection, bringup)가 기대하던 설정이
   조용히 바뀌고, 레포 이동 시 dangling symlink는 CycloneDDS 기본값(전 NIC)으로 **fail-open**한다.
2. **이중 잠금**: xml의 lo 바인딩 + 전 ROS 서비스 env `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`
   (Jazzy 표준 — 구 `ROS_LOCALHOST_ONLY`는 deprecated). xml 부재 시 entrypoint가
   `test -s`로 기동 거부(fail-closed).
3. **ROS_DOMAIN_ID**: 컨테이너는 `.env` → `${ROS_DOMAIN_ID:?}` 한 곳에서만.
   호스트 셸 디버깅은 값 불일치 위험이 있으므로 금지하고
   `docker compose exec web-api ros2 topic list`로 표준화. 배정은 §4-1.

### 4-1. ROS_DOMAIN_ID 배정 (팀 합의, 2026-09-04)

**번호는 기계가 아니라 「어느 DDS 그래프에 붙느냐」에 붙습니다.**
한 기계에서 여러 그래프가 동시에 돕니다 — 2026-09-04 12:20 실측입니다.

```console
$ ROS_DOMAIN_ID=60 ros2 node list        # 마스터 PC 스택
/detection_node
/stream_relay_control
$ ROS_DOMAIN_ID=64 ros2 node list        # 같은 기계, 한현준 bringup
/dsr01/controller_manager
/dsr01/dsr_controller2
... (9개)
```

| 값 | 그래프 | 관측(+`OBSERVE_DOMAIN_OFFSET` 100) |
| --- | --- | --- |
| **60** | **마스터 PC compose 스택** (`vision`·`web-api`·relay·gateway) | 160 |
| 61 | 이원호 작업 | 161 |
| 62 | 박성은 작업 | 162 |
| 63 | 임재범 작업 | 163 |
| 64 | 한현준 작업 | 164 |

**개인 작업은 어느 기계에서 하든 자기 번호입니다.** 마스터 PC에 SSH로
들어와 작업해도 자기 번호입니다.

#### `60`에 붙는 것은 스택과 연동해야 할 때뿐입니다

`60`은 마스터 PC 큐(마스터PC(클로드))가 측정·판정에 쓰는 그래프입니다. 여기에 노드를
띄우면 **그 측정의 그래프에 들어갑니다.**

예를 들어 로봇 bringup을 `60`으로 띄우면 `dsr01/*` 9개가 골든 회귀나
지연 측정이 도는 그래프에 섞입니다. 검출 값 자체는 안 바뀌더라도 DDS
발견·트래픽이 달라져 **통제되지 않은 변수**가 됩니다. 그래서 개인 작업은
`60`을 쓰지 않습니다.

`60`으로 띄워야 하는 작업(예: `web-api`가 로봇 노드를 봐야 하는 M8/M9)은
**개인 세션이 아니라 마스터 PC 큐 항목으로** 띄웁니다. 그래야 그 시점에
다른 측정이 돌지 않는 것이 보장됩니다.

#### 에이전트는 자기 번호가 없습니다

마스터PC(클로드)는 **관측 대상 그래프의 번호를 씁니다**(스택 관측이면 `60`).
사람 번호를 쓰면 `/rokey/detections`가 아예 안 보입니다.

`.bashrc` 교육 기본값 `99`와 교차 확인하십시오. 위 대역과 겹치지 않습니다.

#### "안 보인다"의 첫 의심은 도메인입니다

**도메인이 다르면 에러 없이 조용히 아무것도 안 보입니다.** 고장과 구분이
안 되므로 먼저 이것부터 찍습니다.

```bash
echo "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-미설정}"
ros2 node list          # 비어 있으면 고장이 아니라 도메인부터 의심
```

2026-09-04 M3에서 하네스 컨테이너가 검출 0건이었을 때, 도메인은 맞았고
`RMW_IMPLEMENTATION`과 `ROS_AUTOMATIC_DISCOVERY_RANGE`가 빠진 것이
원인이었습니다([기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_1125_M3-골든채집.md) §1).
**증상이 같으므로 둘 다 확인해야 합니다.**
4. **sysctl 전제**: xml의 `min="64MB"`는 커널 `rmem_max ≥ 64MB` 선행 없이는 participant
   생성이 하드 실패 — host-setup.sh(조건부 상향, default 계열 불변) + dds-check(비특권 검사).
5. **기동 스모크**: `tcpdump -i <LAN NIC> udp portrange 7400-7800` 패킷 0 확인 —
   SPDP가 lo 밖으로 새면 스택을 내리고 원인(xml/RANGE 미적용)을 잡은 뒤 재기동.
6. **멀티 호스트 DDS는 하지 않는다 (확정)**. 원격 관제는 TLS 뒤 HTTP 제어 평면만.
   두 PC가 ROS를 나눠야 하는 요구가 생기면 (1) ROS를 한쪽으로 몰거나 (2) `AllowMulticast=false`
   + 명시 unicast Peer + 방화벽 UDP allowlist + **이미지 토픽 LAN 전송 금지** — 멀티캐스트
   LAN 개방은 어떤 장애의 수리 방법도 아니다.

## 5. 모노레포 구조와 .gitignore

기존 구조를 유지·확장한다 (`ros2/`는 이미 main에 존재):

```
ROKEY_P2_B2/
├── compose.yaml                      # §3
├── compose.override.example.yaml     # dev 전용: X11, 소스 핫마운트 (본 compose에 X11 금지)
├── .env.example                      # 키 이름 + placeholder만
├── scripts/host-setup.sh             # sysctl + udev rules (§3 전제조건)
├── src/rokey_p2/                     # 기존 레이어 그대로 — 경계 불변
│   ├── adapters/
│   │   ├── fake.py                   # CI 기본, 계약 테스트 기준
│   │   ├── ros/                      # 신규: rclpy 유일 진입점 (robot.py, vision.py)
│   │   └── docker/supervisor.py      # ProcessSupervisor (socket-proxy 경유, 라벨 검증)
│   └── storage/sqlite.py             # 승인 큐·규칙 저장소 (stdlib sqlite3 + WAL, §9-3)
├── src/rokey_p2/api/main_ros.py      # 신규 composition root (실 어댑터 주입) — main.py는 불변
├── ros2/                             # 기존 colcon 워크스페이스 (build/install/log는 gitignore)
│   ├── rokey_p2_interfaces/  rokey_p2_vision/  rokey_p2_robot/  rokey_p2_voice/  rokey_p2_bringup/
│   └── (마이그레이션으로 편입) od_msg/, object_detection 자산 → rokey_p2_vision에 흡수
├── services/stream_gateway/rokey_p2_stream/   # 관측 평면 게이트웨이 (rclpy 구독 전용 + aiohttp) — AST 린트 대상
├── services/stream_relay/rokey_p2_stream/     # 제어→관측 단방향 릴레이 (발행이 역할이라 린트 대상 밖)
├── web/frontend/                     # Next.js (rewrites 프록시, 상태·스트림·명령·승인 큐·규칙 화면)
├── docker/                           # *.Dockerfile + vision.lock.txt(구 컨테이너 pip freeze 근거)
├── config/
│   ├── cyclonedds/cyclonedds.xml     # §4 단일 소스
│   ├── camera/d435i.yaml             # 캘리브레이션=추론 프로파일 고정 (변경은 리뷰 대상)
│   ├── udev/99-rokey-realsense.rules  # librealsense + /dev/video-rs-{color,depth}
│   ├── calibration/                  # hand-eye 결과 YAML(+sha256) — 반드시 추적 (원시 npy는 무시)
│   └── stream_topics.yaml            # 스트림 allowlist 단일 소스
├── models/MANIFEST.md                # 가중치 파일명·sha256·데이터셋 버전 (가중치 자체는 무시)
├── docs/  inbox/  tests/             # 기존 유지
```

`.gitignore` 추가 블록:

```gitignore
# Python
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
*.egg-info/

# ROS2 빌드 산출물 (레포에는 소스만)
ros2/build/
ros2/install/
ros2/log/

# Node / Next.js
web/frontend/node_modules/
web/frontend/.next/
web/frontend/out/

# 비밀·환경 (리뷰 우선순위 1)
.env
.env.*
!.env.example
compose.override.yaml

# 대용량 산출물: 가중치·데이터 (MANIFEST로 버전만 추적)
*.pt
*.onnx
*.engine
models/*
!models/MANIFEST.md
data/captures/
datasets/
*.db3
rosbag2_*/
*.mp4

# 캘리브레이션: 원시 캡처·npy는 무시, 공유 YAML은 추적
*.npy
!config/calibration/*.yaml

# 현장 전용 실값 (IP·serial·미공유 오버레이)
config/local/**
!config/local/README.md
*.local.yaml
*.local.json
```

가이드 요점: ① 토큰·로봇 IP는 `.env`에만 (커밋 전 `git grep -nE '192\.168\.|/home/[a-z]+'` 검사)
② `*.pt`는 무시하되 MANIFEST의 sha256·데이터셋 버전을 `TraceContext.vision/model_version`과
동일 문자열로 유지 ③ **hand-eye 캘리브레이션 결과는 반드시 추적** — 유실 시 로봇 점유
재캘리브레이션 외 복구 불가 ④ `docker/vision.lock.txt`·`package-lock.json`은 재현성 근거이므로 커밋.

## 6. 경계 테스트 보강 (기존 계약의 기계화)

- `tests/test_architecture.py`의 세 검사를 `glob` → `rglob`으로 바꿔 신설 하위 패키지
  (`adapters/ros/` 등)를 검사 범위에 포함 (현재는 비재귀라 빠져나감). `rclpy`는 이미
  금지 목록(PROVIDER_PACKAGES)에 있음.
- `services/stream_gateway` 대상 AST 테스트(구현됨, 이제 skip 되지 않음): `create_publisher`·`create_client`·
  `create_service`·`call_async`에 더해 `subprocess`·`os.system`·`os.popen`·
  `asyncio.create_subprocess_*`·`importlib`·`ctypes` 금지. 단, **AST는 보조 린트다** —
  같은 도메인의 DDS participant는 런타임(RCE 포함)에 얼마든지 클라이언트를 만들 수 있으므로,
  격리의 실제 증거는 도메인 분리(+100) + 127.0.0.1 바인드 + 서비스 미광고이고 AST는
  실수 방지용이다. 이 한계를 문서·테스트 주석에 명시한다.
  릴레이는 `services/stream_relay/`에 따로 둔다 — 발행이 릴레이의 역할이라 같은
  디렉터리에 두면 이 규칙을 게이트웨이에서까지 풀어야 한다. 두 디렉터리는 PEP 420
  네임스페이스 패키지로 하나의 `rokey_p2_stream`이 되고, 릴레이 쪽의 나머지 금지
  항목(`create_client`·`create_service`·`call_async`·subprocess류)은
  `tests/test_stream_relay.py`가 같은 AST 방식으로 잠근다.
- CI에 `docker compose config` 렌더 스냅샷(문자열 함정 검출)과 `--profile real` 유/무
  양쪽 렌더 검사, vision.Dockerfile 빌드(+임포트 assert) 잡 추가.

## 6.5 제어 평면 실행 모델 → ADR 0002

이 절은 [ADR 0002 — 제어 평면 실행 모델](../adr/0002-control-plane-execution-model.md)로
승격됐습니다 (상태: 승인). 여기에 사본을 두면 두 문서가 갈라지므로 본문을 옮겼습니다.

ADR이 고정한 것: 프로세스당 rclpy context 1개, 로봇 포트 async화,
estop 예산(어댑터 2s)과 lifecycle 종단 예산(30s)의 분리, estop 전용 선점 경로,
모션 큐 maxsize=1 초과 시 409, 관측 캐시 전용 `snapshot()`,
`stopped` 플래그 + in-flight 카운터 종료, SIGTERM은 estop만,
명령 토픽은 `RobotCommand.msg`.

## 7. yolo-detection 마이그레이션 (강화판 — 실패 시 복구 포함)

원칙: 컨테이너를 버려도 되는 상태로 만들고, 소스·버전·검증 기준을 레포로 옮긴 뒤에만 제거한다.

1. **동결·회수** (구 컨테이너 가동 중): `docker inspect > docker/legacy-inspect.json`
   (실제 Env — 특히 구 컨테이너의 `ROS_DOMAIN_ID` — 와 마운트 기록, 롤백 근거),
   `pip freeze > docker/vision.lock.txt`, `dpkg -l > docker/legacy-apt.txt`,
   `docker diff` 출력 저장 후 **마운트 밖 변경분(/root, /usr/local, /ros2_ws/install)을
   docker cp로 회수**하고 install/의 파이썬 소스를 src와 `diff -r`로 대조해 핫픽스 유입 검출.
2. **골든 채집**: 대표 이미지 5~10장의 검출 결과(클래스·bbox·confidence·
   `GetDetectionPose` 응답)를 JSON으로 `tests/fixtures/`에 커밋 + **camera color/depth/camera_info rosbag 기록**
   (bag은 gitignore, sha256·보관 위치를 fixtures/README에 기록). 사용한 캘리브레이션 버전
   문자열 병기. 비교기는 코드로 커밋하고 허용오차 명시: 클래스 집합 일치, bbox IoU≥0.95,
   confidence 차 ≤0.02 — "대충 비슷" 자의 판정 금지.
3. **소스·자산 이관**: 먼저 `sudo chown -R $USER:$USER ~/cobot2_ws/src/cobot2/yolo_container
   ~/corecode/yolo_train` (root 소유 파일로 인한 조용한 부분 복사 방지). 복사 후
   `find ros2/ -user root` 빈 결과 확인. **hand-eye 캘리브레이션 npy를 메타데이터
   (로봇·카메라·날짜·재투영 오차) 포함 YAML로 변환해 `config/calibration/`에 커밋**.
   yolo_train은 tar+sha256 백업 + `models/MANIFEST.md` 기록. 원본 디렉토리에
   MIGRATED-TO-REPO 마커 + `chmod -R a-w` (soak 기간 분기 방지). 커밋 전: 개인 경로·IP·
   토큰·가중치 잔재 검사.
4. **Dockerfile 성문화**: exec로 했던 설치 전부를 `docker/vision.Dockerfile`로 —
   1번의 pip/apt 스냅샷과 대조해 누락 검출, RUN 마지막에 버전 assert.
5. **오프라인 검증** (집에서 가능): compose build → 임포트 검증 → `nvidia-smi` →
   rosbag 재생 입력으로 골든 JSON 대비 허용오차 내 일치 확인.
6. **DDS 정합성**: `.env`에 팀 `ROS_DOMAIN_ID` 설정 + 전 ROS 서비스에
   `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 적용 확인 (호스트 xml은 건드리지 않음 — §4-1).
7. **전환**: 순차 전환은 `docker stop yolo-detection`(rm 금지) → `docker compose up -d camera vision`.
   병행 A/B는 **구 컨테이너가 discovery lock 없이 떠 있으면 금지** — 구 yolo-detection은
   xml/`ROS_AUTOMATIC_DISCOVERY_RANGE` 없이 생성돼 LAN을 오염시킬 수 있다. 병행이 꼭
   필요하면 구 컨테이너를 정지하고 rosbag 재생 비교(2번 단계)로 대체하거나, 신 스택을
   별도 도메인 오프셋으로 띄우되 구 컨테이너에도 동일 localhost lock을 적용한 뒤에만.
   **전환 직후 롤백 리허설 1회**: compose stop → `docker start yolo-detection` →
   `ros2 topic hz` 확인 → stop (구 컨테이너 Env의 DOMAIN_ID가 다르면 legacy-inspect 기반
   동일 env 재생성 명령 준비 — 롤백이 살아있음을 전환 전에 증명).
8. **온라인 계약 검증** (교육장): `docker compose exec web-api ros2 topic list`,
   각 allowlist 토픽 `ros2 topic hz`, `GetDetectionPose` 호출, 카메라 프로파일이
   캘리브레이션과 동일한지 재확인 (다르면 depth 좌표 전부 무효).
   `docker compose run --rm camera rs-enumerate-devices`로 장치 패스스루 검증.
9. **E2E 리허설**: fake 구성으로 웹 명령→정책 게이트→어댑터 경로, `--profile real` +
   `mode:=virtual`로 pick 시퀀스 1회, `POST /api/runtime/stop`이 P1 순서대로 동작 확인.
10. **폐기·재발 방지**: 신 스택 3세션 무사고 후 — `docker rm` **무조건 선행 조건**으로
    `docker commit <archive-tag> && docker save -o legacy-vision.tar` + sha256 기록,
    그리고 원본 디렉토리와 레포 사본 `diff -r` 무차이 확인. CI에 Dockerfile 빌드 잡을 넣어
    "exec로 몰래 설치" 드리프트 재발 차단.

## 8. 운영 규칙 (안전)

- **`docker compose stop`은 안전 정지가 아니다.** 정지는 반드시
  `POST /api/runtime/stop`(emergency stop→worker 확인→종료→idle, 실패 시 idle 미전환) 성공 후
  컨테이너를 내린다. 사람이 절차를 건너뛴 경우의 안전망으로 web-api lifespan의 SIGTERM
  핸들러가 같은 시퀀스를 시도한다(`stop_grace_period: 30s`).
- 집(fake)과 교육장(real)의 경계는 compose **profile + `ROKEY_COMPOSITION`** 두 겹이다 —
  집에서 실기 드라이버가 뜨는 실수를 구조적으로 차단.
- 교육장 공유 LAN은 신뢰 경계 밖이다: 전 구간 평문 HTTP이므로 운영자 토큰은 스니핑 가능 —
  실기 세션은 운영 PC 로컬 접속(localhost)을 기본으로 하고, 원격 접속이 필요하면 TLS 리버스
  프록시를 앞에 둔다. telemetry·스트림에도 조회 토큰/티켓을 요구한다(무인증 노출 금지).
- 승인 큐·규칙 저장소(sqlite, §9-3)는 named volume `data`에 있다. **`docker compose down -v`는
  승인 이력을 지운다** — 이력을 남겨야 하면 `down`만 쓰고 `-v`를 붙이지 않는다. 재시작 뒤
  `accepted`였던 항목은 `needs_reconfirm`으로 내려가 있으므로 운영자가 다시 결정한다.

## 8.5 컨베이어 벨트 확장 (교육장 신규 제공 — 3.5단계)

사다리 수정안(`docs/planning/project-proposal.md` 「3.5단계」)의 아키텍처 반영.
이 설계는 구조 변경 없이 수용된다:

- **어댑터**: 제어가 두산 컨트롤러 DIO면 `adapters/ros`의 `RobotSafety.emergency_stop`이
  DIO off를 포함한다. 별도 Modbus면 같은 포트 구현 안에서만 SDK를 부른다.
  일상 기동용 `ConveyorControl` Protocol은 3.5단계 use case가 실제로 열릴 때만 추가한다.
- **compose**: 별도 컨테이너 불필요(DIO 경로) 또는 robot-driver에 흡수.
  `.env` 키: `CONVEYOR_MODE`(dio/modbus/none), `CONVEYOR_MODBUS_PORT` 등.
- **allowlist (확정)**: `conveyor_start/conveyor_stop`을 `RobotCommandKind`에 넣지
  않는다. 공통 관제는 ADR 0001의 `home/jog/stop/emergency_stop`만 유지한다.
  일상적인 벨트 기동·정지는 3.5단계 전용 application use case + 명시 스키마·정책·
  테스트로만 추가한다 (튜터 확인 후, 제어 가능이 입증된 뒤에).
- **안전 사슬 (확정)**: P1 순서(`emergency stop → worker 확인 → 종료 → idle`)는
  바꾸지 않는다. 대신 `CONVEYOR_MODE != none`이면 `RobotSafety.emergency_stop`이
  **로봇 정지와 벨트 off를 같은 호출에서** 수행한다. 어느 한쪽이라도 실패하면
  `ok=False`이고 idle로 가지 않는다. SIGTERM lifespan도 이 경로만 탄다.
- **지각**: 이동 물체 파지에는 탐지→파지결정 지연시간이 성능 변수가 된다 —
  `DetectionArray.header.stamp`와 파지 결정 시각의 차를 TraceContext에 기록해
  3.5단계 완료 조건(처리량·성공률·지연)의 측정 기반으로 삼는다.

## 8.7 원격 접속 (Tailscale) — 1인 운영 모델

팀은 Tailscale로 마스터 PC에 원격 접속한다(활성 운영자는 항상 1명 — 현장 마스터 PC
작업자 또는 원격 1인). 이 아키텍처는 검증 결과 Tailscale과 그대로 호환된다:

1. **DDS 격리 유지 (검증됨)**: `tailscale0` 인터페이스가 떠 있어도 CycloneDDS는
   xml의 lo 바인딩 + `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 이중 잠금으로
   Tailscale 망에 새지 않는다. §4-5 기동 스모크에 **`tcpdump -i tailscale0
   udp portrange 7400-7800` 패킷 0 확인**을 추가한다.
2. **공격 표면**: 8000/8081/2375는 `127.0.0.1` 바인드라 Tailscale로도 직접 접근
   불가 — 진입점은 frontend 하나뿐. 이 구조를 바꾸지 않는다.
3. **frontend 노출 방식 (결정)**: compose의 `ports: ["3000:3000"]`은 호스트
   `0.0.0.0:3000` 공개라 **Tailscale뿐 아니라 교육장 공유 LAN에도 열린다.**
   따라서 `ports: ["127.0.0.1:3000:3000"]`으로 좁히고, 원격 접속은
   **`tailscale serve --bg http://127.0.0.1:3000`** 로 연다 — tailnet 한정 노출
   + ts.net 인증서로 **HTTPS가 공짜로** 생겨 4번의 쿠키 문제도 함께 풀린다.
   현장 작업자는 마스터 PC에서 `localhost:3000` 직접 접속.

   > 2026-09-03 마스터 PC 실측. 이전 문법 `tailscale serve https / <url>` 은
   > 현재 CLI 에서 거부된다 — `Error: the CLI for serve and funnel has changed`.
   >
   > **root 권한이 필요하다.** 그냥 치면 `Use 'sudo tailscale serve ...'` 가 뜬다.
   > 매번 `sudo` 를 붙이거나, 한 번만 `sudo tailscale set --operator=$USER` 로
   > 푼다. 성공하면 `Serve started and running in the background` 와 함께
   > `https://<머신>.<tailnet>.ts.net (tailnet only)` 주소가 출력된다.
   >
   > 뜬 URL 은 `tailscale serve status` 로 다시 볼 수 있고, 내릴 때는
   > `tailscale serve --https=443 off` 다.
   >
   > tailnet 주소는 장비 주소이므로 저장소에 적지 않는다(`AGENTS.md` 데이터 규칙).
4. **스트림 쿠키 플래그**: HTTPS(tailscale serve) 경유가 기본이므로 `Secure=True`
   유지 가능. 평문 HTTP 폴백(현장 localhost 접속)을 위해 Secure는
   `STREAM_COOKIE_SECURE` 환경변수로 분기하되, **`SameSite=Strict`는 유지**한다 —
   UI와 스트림이 rewrites로 same-origin이므로 Lax로 완화할 이유가 없다.
5. **Next.js 컨테이너 바인드**: standalone 서버가 컨테이너 안에서 `localhost`에만
   바인드되면 published 포트로 패킷이 닿지 않는다 — `frontend.Dockerfile`에
   `ENV HOSTNAME=0.0.0.0 PORT=3000` 명시 (컨테이너 내부 바인드이며, 호스트 노출
   범위는 3번의 ports 설정이 결정한다).
6. **1인 운영이어도 방어는 유지**: 모션 큐 maxsize=1·`409 ROBOT_MOVING`(§6.5)이
   탭 중복·이중 명령을 막는 안전망이므로 원격 1인 전제로 완화하지 않는다.
   tailscale serve가 추가 프록시 계층이므로 MJPEG 무버퍼 통과는 Phase 2 스트림
   검증 항목에 포함한다.

## 9. 확정 결정 (적대적 리뷰 반영 — 뒤집으려면 새 ADR 필요)

이전 판의 "미결정 4건"은 구현 분기 폭탄이므로 닫힌 결정으로 승격한다:

1. **3D 좌표 계약 단일화**: `od_msg/SrvDepthPosition`은 개명이 아니라 **폐기**.
   단일 소스는 `DetectionArray`이고, 트리거 시점 신선 샘플은
   `rokey_p2_interfaces/srv/GetDetectionPose`(`/rokey/vision/get_detection_pose`,
   request `{detection_id, label, max_age_ms}`) 하나다. 별도 depth 파이프라인을 두지 않고, 구 서비스는
   마이그레이션 기간에만 위임 shim으로 유지 후 제거.
2. **스트리밍은 v1 MJPEG-only**: HTTP GET + 쿠키 인증(HttpOnly, SameSite=Strict,
   Path=/stream, 짧은 만료) + drop-oldest + 서버 JPEG 1회 인코딩. 쿼리스트링 티켓 금지
   (로그·히스토리·Referer 유출). WS 비디오 코드 경로는 만들지 않으며(YAGNI), 전환 조건은
   측정값만: 동시 타일 ≥3 또는 glass-to-glass가 예산(localhost 200ms) 초과.
   상태/bbox는 기존 `WS /api/ws/telemetry` 1~5Hz.
3. **승인 큐·규칙 저장소 영속화 = 표준 라이브러리 `sqlite3` + WAL** (web-api 프로세스
   내부, Redis·별도 DB 금지 — 단일 호스트에 새 실패 모드를 들이지 않는다).
   부팅 시 WAL 복구 실패 → 큐를 닫고 모션 금지(fail-closed). 디스크에서 읽은
   `accepted`는 `needs_reconfirm`으로 강등, **재시작 후 모션 자동 resume 금지**.
   저장 위치는 named volume — `compose down -v`가 승인 이력을 지운다는 것을 운영 규칙에 명시.
4. **멀티 호스트 DDS 미지원 확정**: lo + `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`가
   최종값. 원격 관제는 TLS 뒤 HTTP 제어 평면만 (§4-6).

5. **컨베이어 안전 (확정, §8.5)**: 공통 allowlist에 벨트 명령을 넣지 않는다.
   벨트 off는 `RobotSafety.emergency_stop`에 포함되며, 실패 시 idle 미전환.

남은 미결정:

- 컨베이어 하드웨어: DIO vs Modbus vs 수동 스위치, 속도 조절·엔코더 유무
  (튜터 확인 전 3.5단계 범위만 축소 가능. 안전 사슬·allowlist 결정은 위 5번이 우선)
