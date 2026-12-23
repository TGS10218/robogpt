# RFC 0001 — YOLO26 비전 추론 엔진 도입 (Phase 2–3)

- 상태: **검토 초안**. 계약이 아님. 확정되면 ADR로 승격한다.
- 날짜: 2026-09-02
- 범위: 계획·인터페이스 매핑. 이 문서는 프로덕션 코드를 바꾸지 않는다.
- 충돌 회피: `docs/planning/roadmap.md`와 `scripts/ci/check_architecture_invariants.py`는
  이미 main(#39)에 있다. 이 RFC는 그 파일을 건드리지 않는다.
- 검토 반영: letterbox 되돌리기(같은 브랜치 Claude 커밋). 아래는 코드 대조 후
  고친 매핑 함정 — QoS 양단, class_id 인덱스, 정렬 depth, `analyze` 스탬프 결합,
  e2e fallback fail-closed.

## 0. 한 줄 결정 (제안)

추론은 **기존 `vision` compose 서비스의 `detection_node` 한 프로세스**에서만 돌린다.
YOLO26 런타임(Ultralytics / ONNX Runtime / TensorRT / PyTorch)은 `web-api`·`domain`·`application`에
들어가지 않는다. FastAPI 쪽 `adapters/ros/vision.py`는 ROS 메시지를 `Evidence`로 옮기는
**클라이언트**이며, 모델을 로드하지 않는다.

이 제안은 새 compose 서비스·새 ROS 메시지·새 HTTP 라우트를 만들지 않는다.
이미 있는 계약만 쓴다.

| 이미 있는 것 | 위치 |
| --- | --- |
| `VisionProvider.analyze(AssetRef) → Evidence[]` | `src/rokey_p2/ports/vision.py` |
| `Detection` / `DetectionArray` / `GetDetectionPose.srv` | `ros2/rokey_p2_interfaces` |
| 침묵하는 `detection_node` 골격 | `ros2/rokey_p2_vision` |
| GPU·numpy<2 고정 vision 이미지 골격 | `docker/vision.Dockerfile` |
| 관측 구독 | `adapters/ros/gateway.py` (`/rokey/detections`) |
| 발행 QoS 계약 | [`web-ros.md`](../architecture/web-ros.md) §2-1: BEST_EFFORT + KeepLast(1) + VOLATILE, 처리 중 프레임 drop |
| 골든 회귀 허용오차 | [`roadmap.md`](../planning/roadmap.md) Phase 2: 클래스 집합 일치, bbox IoU ≥ 0.95, confidence 차 ≤ 0.02 |
| 3D 단일 계약 | `GetDetectionPose` — 별도 depth 파이프라인 금지 (아키텍처 §9-1) |

## 1. 아키텍처 경계와 어댑터 격리

### 1-1. 육각 구조에서 엔진이 살 곳

```mermaid
flowchart LR
  CAM["camera 컨테이너"] -->|Image + Depth + CameraInfo| NODE
  subgraph VISION["vision 컨테이너 — 유일한 추론 프로세스"]
    NODE["detection_node"]
    ENG["YOLO26 런타임"]
    NODE --> ENG
  end
  NODE -->|DetectionArray /rokey/detections| GW["RosGateway 구독"]
  NODE -->|GetDetectionPose.srv| GW
  GW --> APP["application 파이프라인"]
  APP --> EV["Evidence[]"]
  APP --> POL["DecisionPolicy"]
```

| 계층 | YOLO26을 아는가 | 하는 일 |
| --- | --- | --- |
| `domain` / `ports` / `application` | 아니오 | `Evidence`, `TraceContext`, 정책. `ultralytics`는 이미 `tests/test_architecture.py` `PROVIDER_PACKAGES`에 있다. 구현 PR에서 `torch`·`onnxruntime`·`tensorrt`만 같은 목록에 추가한다. |
| `adapters/ros/vision.py` (Phase 3에 신설) | 아니오 | gateway가 캐시한 `DetectionArrayResponse`(또는 동일 ROS 메시지) → `Evidence[]`. `GetDetectionPose` 클라이언트. rclpy만. 3D는 Evidence에 넣지 않는다(`Evidence`에 position 필드 없음). |
| `adapters/ros/gateway.py` | 아니오 | 이미 탐지 토픽을 캐시. 쓰기·추론 없음. |
| `ros2/rokey_p2_vision/detection_node` | 예 | 가중치 로드, 전처리, 추론, bbox 정규화, `detection_id` 발급, 토픽 발행, 서비스로 3D 샘플 |
| `adapters/fake.py` `FakeVisionProvider` | 아니오 | CI·`ROKEY_COMPOSITION=main` 기본. 모델 없음. |
| `web-api` (`docker/api.Dockerfile`) | 아니오 | torch/CUDA 스택을 넣지 않음. 지금도 없음. 유지. |

`VisionProvider`는 이미지 한 장(`AssetRef`)을 `Evidence[]`로 바꾸는 포트다.
카메라 루프의 진실 공급원은 ROS `DetectionArray`다. 두 경로를 한 엔진으로 맞춘다.

- **실시간 카메라**: `detection_node`만 추론한다. `adapters/ros/vision.py`는 캐시한
  `DetectionArray`를 `Evidence`로 옮긴다. 웹 프로세스가 프레임을 다시 추론하지 않는다.
  캐시가 `AssetRef`와 같은 프레임이 아니면 (`header.stamp` 또는 `asset.sha256`로
  묶이지 않으면) 최신 배열을 빌려 쓰지 않고 `PipelineError`다. 스탬프가 없는
  스냅샷 경로가 생기기 전에는 이 어댑터를 inspection 파이프라인에 연결하지 않는다.
- **CI / fake**: `FakeVisionProvider`와 빈 `model_path`(노드 침묵)만 쓴다. live 가중치 금지.
- **여전히 파일 한 장을 파이프라인에 넣는 경로**: Phase 2 Gate에 필수가 아니다. 필요해지면 vision 컨테이너 안에서만 돌리는 별도 진입점을 검토한다. `web-api`에 넣지 않는다.

### 1-2. 왜 프로세스를 나누는가

교육 환경은 GPU 스택과 호스트 ROS가 충돌하기 쉽다
([`insight/environment.md`](../insight/environment.md), [`master-pc-spec.md`](../operations/master-pc-spec.md)).
`docker/vision.Dockerfile`이 이미 torch cu128 + `ultralytics<9` + `numpy<2`를 가둔 이유다.
`cv_bridge`는 NumPy 2와 ABI가 깨진다. 이 묶음을 `api.Dockerfile`에 복사하지 않는다.

권장 런타임 사다리 (Ponytail: 위가 되면 아래를 추가하지 않음):

1. **로컬·CI**: 모델 없음. fake + 침묵 노드.
2. **Phase 2 PC, GPU 없음**: bag 재생 + 골든 JSON 비교기는 **저장된 검출 픽스처**로 돈다. 추론 엔진이 없어도 계약 테스트가 통과해야 한다.
3. **교육장·`--profile` GPU**: YOLO26을 TensorRT 엔진(또는 ONNX)으로 보내 `vision` 컨테이너에서만 로드. 가중치는 named volume `models` + `models/MANIFEST.md` sha256. `.pt`는 Git에 넣지 않는다.
4. **PyTorch eager**: 학습·export 워크스테이션 전용. 관제 런타임 기본값이 아니다.

YOLO26 기본 헤드는 end-to-end(NMS 없음), export 시 검출 텐서가 `(N, 300, 6)`
(`xyxy` 픽셀, confidence, class id)이다. 커스텀 ONNX/TensorRT 후처리는 이 형식에
맞춘다. 정확도 우선이 필요하면 `end2end=False`(NMS 필요)는 **측정 후 ADR**로만 연다.

export가 e2e가 아니면 침묵하지 않는다. Ultralytics는 NCNN/RKNN 등과 TensorRT
< 8.5, 일부 양자화에서 one-to-many `(N, nc+4, 8400)`으로 떨어진다. 그 그래프에
YOLO11 NMS를 몰래 넣지 않는다 — 로드 실패. 출력 shape만으로 헤드를 단정하지
않는다: `end2end=False, nms=True`도 `(1, 300, 6)`을 낸다. MANIFEST에 export
인자(`end2end`, `imgsz`, `max_det`, 런타임 버전)를 적고, `(6, 300)`처럼 축이
바뀐 텐서는 전치 추측 없이 실패로 본다.

노드 안에서 Ultralytics를 쓸 때는 `import ultralytics`를 `_load_model` 시점까지
미룬다. 골격 주석과 같다. 모델 경로가 비면 발행하지 않는다(날조 금지).

### 1-3. 하지 않는 것

- `web-api`에 YOLO를 넣는 “빠른 경로”
- 추론 전용 두 번째 compose 서비스 (`yolo-sidecar` 등). 이미 `vision`이 그 자리다.
- ROS 메시지를 우회해 LLM이 박스를 파싱하게 하기
- 클래스 프롬프트(YOLO-World/YOLOE)로 allowlist를 조용히 넓히기
  ([`insight/perception.md`](../insight/perception.md))

## 2. ROS 2 인터페이스 매핑

### 2-1. YOLO26 원시 출력 → `Detection`

입력: 한 프레임의 검출 행. 기본 e2e 헤드 기준 `x1, y1, x2, y2, conf, class_id`.
raw export에서 이 네 좌표는 **모델 입력 좌표계**(letterbox된 `imgsz` 정사각)다.
`imgsz` 값 자체는 여기 박지 않는다 — 가중치마다 다르고 SSOT는
[`models/MANIFEST.md`](../../models/MANIFEST.md)의 학습 설정이다(2026-09-03 현재 960).
Ultralytics Python API의 `Results.boxes.xyxy`는 이미 원본 프레임 픽셀이다.
정규화 분모 `W×H`는 항상 **원본 컬러 프레임**(D435i 프로파일은 1280×720)이다.

| YOLO26 | `Detection` 필드 | 변환 |
| --- | --- | --- |
| — | `detection_id` | 아래 2-2. 빈 값·배열 내 중복이면 **프레임 전체 폐기** (`DetectionArrayResponse`가 그렇게 검증하고, gateway는 `ValidationError`면 캐시를 갱신하지 않음) |
| `class_id` | `label` | **학습된 모델의 names**로만 인덱스한다 (`names[class_id]`). 태스크 allowlist는 그 문자열을 거르는 두 번째 집합이다. allowlist 순서와 class_id를 같게 두지 않는다(COCO 0=person인 가중치에 allowlist[0]=hammer를 씌우면 라벨이 바뀐다). allowlist에 없으면 **그 박스만 drop**. 추측 라벨 금지 |
| `conf` | `confidence` | `[0, 1]`로 clip. 노드 `min_confidence`(기본 0.5, `default.yaml`) 미만 drop. 패딩 행(`conf==0`) drop. 이 값과 `DecisionPolicy.minimum_confidence`(기본 0.75, **draft** 신뢰도)는 다른 게이트다 |
| `x1,y1,x2,y2` | `x, y, width, height` | **원본 프레임 좌표로 되돌린 뒤** top-left 정규화: `x=x1/W`, `y=y1/H`, `width=(x2-x1)/W`, `height=(y2-y1)/H` (`W×H`는 원본 컬러). 되돌리는 규칙은 아래 letterbox 주의. 클램프로 `[0,1]`. 되돌린 뒤 `width/height<=0`이거나 박스 전체가 패딩이면 **그 박스만 drop** — 면적 0을 만들지 않음. 기존 `BoundingBox`·메시지와 동일 |
| depth 없음 | `has_position` | 토픽 경로 기본 `false`. 위치는 채우지 않음(0,0,0 추측 금지) |
| depth+intrinsics 성공 | `has_position` + `position` | 카메라 프레임 미터. `GetDetectionPose`가 신선 샘플에서 채우는 것이 기본. 토픽에 매 프레임 3D를 넣어도 되지만, 실패 시 `has_position=false`만 |

**letterbox 주의 (구현 시 실수 지점).** 위 `x1..y2`는 **모델 입력 좌표계**의 픽셀이다.
Ultralytics 전처리는 원본을 비율 유지로 축소하고 남는 변을 패딩하므로(letterbox),
출력 좌표는 그 `imgsz` 정사각 기준이지 원본 1280×720 기준이 아니다.
raw ONNX/TensorRT 출력을 원본 `W×H`로 바로 나누면 박스가 어긋난다.

- **raw export 경로**(§1-2 사다리 3, 교육장 TensorRT/ONNX): 패딩을 빼고 스케일로 나눠
  원본 좌표로 되돌린 뒤 정규화한다 —
  `x_orig = (x1 - pad_x) / gain`, `y_orig = (y1 - pad_y) / gain` (x2/y2도 동일).
  `gain`·`pad`는 전처리에서 계산한 값을 그대로 쓴다. 다시 유도하지 않는다.
- **Ultralytics Python API 경로**(`model(frame)`의 `Results.boxes.xyxy`): 라이브러리가
  이미 원본 좌표로 되돌려 준다. 추가 보정을 하면 두 번 나눈다.

Phase 2 구현 순서 4-2의 매퍼 순수 함수 테스트는 **정사각형이 아닌 입력**(예: 1280×720 →
640×640 letterbox) 픽스처를 반드시 포함한다. 정사각형만 쓰면 `pad=0`이라 이 결함이
테스트를 통과한다.

`DetectionArray`:

| 필드 | 값 |
| --- | --- |
| `header.stamp` | **카메라 이미지 stamp를 복사**. 추론 시각으로 바꾸지 않음 (`GetDetectionPose` max_age의 기준) |
| `header.frame_id` | 컬러 광학 프레임 (카메라 노드와 동일) |
| `source_model` | 예: `yolo26n` — `TraceContext.vision_model`과 같은 문자열 |
| `model_version` | MANIFEST의 가중치 id (sha256 12자 + export 형식). 학습 태그만 쓰지 말 것 |
| `detections` | 필터 후 0개여도 배열은 발행 가능. 다만 모델 미탑재면 **메시지를 아예 내지 않음** |

### 2-2. `detection_id` 발급

계약: 배열 안에서 유일. 트래킹이 있으면 프레임 간 안정
(`Detection.msg` 주석, GetDetectionPose/GetGraspCandidates가 같은 id를 씀).

Phase 2 v1 (트래커 없음):

```text
detection_id = f"{stamp_sec:d}.{stamp_nsec:09d}:{index:d}"
```

`index`는 필터 후 배열 순번(0부터). e2e 기본 `max_det=300`이라 두 자리로 고정하지
않는다. 길이 ≤ 128 (`DetectionResponse.detection_id`).

Phase 2 후속(선택): ByteTrack 등 id를 쓰면 그 정수/문자열을 쓰되, 유일성 검증은 그대로.
트래커 miss는 새 id. **빈 id로 폴백하지 않음.**

label만으로 집을 수 없다. 같은 클래스 2개면 `GetDetectionPose`에 빈
`detection_id`는 `success=false`다.

### 2-3. `DetectionArray` 발행 주기와 QoS

카메라가 30Hz여도 웹에 30Hz DetectionArray를 직결하지 않는다
(아키텍처 §2-3: WS는 1–5Hz). 노드는 **처리가 끝나는 대로 최신 1장만** 낸다.

| 항목 | 계획 |
| --- | --- |
| 구독 | `camera_topic` (`/camera/camera/color/image_raw`, 파라미터). QoS는 카메라와 맞춤: **BEST_EFFORT, KeepLast(1), VOLATILE** |
| 처리 중 신규 프레임 | 명시적 drop (§2-1). 큐를 쌓아 지연을 키우지 않음 |
| 발행 | `/rokey/detections`, 같은 BEST_EFFORT + KeepLast(1) + VOLATILE |
| 제어 평면 구독 | `RosGateway`도 **같은 QoS**로 맞춘다. 지금 골격은 노드 pub/sub와 gateway sub가 모두 `qos=10`(Reliable KeepLast(10))이다. 발행만 BEST_EFFORT로 바꾸면 Reliable 구독과 매칭되지 않아 **캐시가 영원히 비어 있다**. 구현 PR에서 노드와 gateway를 한 커밋에 바꾼다 |
| 목표 주기 | 추론 p95가 신선도 예산(150–200ms) 안이면 카메라와 동기. 넘으면 drop이 늘어날 뿐 백프레셔로 카메라 노드를 막지 않음 |
| bag 재생 | 동일 토픽명. 비교기는 stamp+id가 아니라 **클래스 집합·IoU·confidence** |

depth는 `GetDetectionPose`용으로 같은 노드가 aligned depth
(`/camera/camera/aligned_depth_to_color/image_raw`)와 color `camera_info`를 KeepLast(1)로
구독한다. 네이티브 `/camera/camera/depth/image_rect_raw`는 쓰지 않는다 — 848×480 depth
격자에 1280×720 컬러 bbox를 씌우면 다른 픽셀을 읽는다. 토픽 allowlist(`config/stream_topics.yaml`)에는
이미지를 넣지, 검출·서비스를 넣지 않는다. 스트림 릴레이가 검출을 관측 도메인으로
넘기지 않는다(쓰기 경로 이원화 방지와는 별개로, 검출은 제어 도메인 소비자인 web-api가 구독).

### 2-4. `GetDetectionPose.srv` 연계

서비스는 **vision 프로세스 안**에 둔다. web-api는 클라이언트로만 호출한다
(Phase 3 `adapters/ros/vision.py`). 별도 depth 노드·별도 파이프라인 없음.

요청 `{detection_id, label, max_age_ms}`:

1. 마지막 `DetectionArray`와 **그 컬러 스탬프에 맞춘** aligned depth + color `CameraInfo`를 고른다.
   D435i 프로파일은 color `1280x720x30`, depth `848x480x30`, `align_depth.enable=true`다.
   정규화 박스는 컬러 픽셀이다. native depth(848×480)에 그대로 ROI를 씌우지 않는다.
   토픽 이름은 기동 후 확인하고, 계획값은 `/camera/camera/aligned_depth_to_color/image_raw`와
   `/camera/camera/color/camera_info`다(네임스페이스 드리프트는 아키텍처 §2-2).
   `depth_scale`은 `CameraInfo`에 없다 — 출처를 노드 파라미터로 고정하고 0.001을
   추측으로 쓰지 않는다.
2. `max_age_ms==0`이면 서버 기본 신선도(아키텍처 예산 150–200ms, 값은 파라미터로 고정하고 ADR에 적기).
3. 신선도 시각은 **ROS 시간**이다. Python `time.time()`과 카메라 stamp를 빼지 않는다.
   bag Gate는 `use_sim_time`이거나, detection stamp와 짝 depth stamp의 차이만 본다.
   벽시계로 녹음 stamp를 재면 모든 pose가 `success=false`가 된다.
4. `now - header.stamp`가 예산을 넘으면 `success=false`. 오래된 박스로 집을 좌표를 만들지 않음.
5. `detection_id`가 비어 있지 않으면 그 id 한 건. 없으면 label로 매칭 — 0건 또는 2건 이상이면 `success=false`.
6. 해당 bbox ROI의 **aligned** depth + color `CameraInfo`로 카메라 좌표 3D. 실패 시 `has_position=false`가 아니라 **서비스 실패**(`success=false`). 추측 Z 금지.
7. 응답 `detection`은 그 순간의 신선 샘플(토픽 캐시 박스를 그대로 복사한 뒤 position만 채움).
8. `trace`는 `source_model`/`model_version`/전처리 버전(`imgsz`, letterbox). 원본 미디어 URI·프롬프트 비밀 없음.

게이트 분리 ([`roadmap.md`](../planning/roadmap.md) Phase 2):

| | Phase 2 Gate | Phase 4a |
| --- | --- | --- |
| 카메라 프레임 3D | bag으로 검증 | live 재확인 |
| hand-eye → 베이스 | YAML 수치 검증만 | 실측 |

`adapters/ros/robot.py`가 ZYZ/`posx`를 담당한다. 비전 노드는 베이스 좌표를 발행하지 않는다.

## 3. Compose와 하드웨어 가속 프로파일

`compose.yaml`의 `vision` 서비스를 **확장**한다. 서비스를 추가하지 않는다.
이 RFC는 compose 실파일을 수정하지 않는다. 구현 PR에서 한 번에 맞춘다
(Phase 0과 같이 부속 Dockerfile·lock이 빠지면 불변식이 깨진다).

### 3-1. 역할 유지

지금 골격:

- `network_mode: host`, CycloneDDS xml, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`
- `gpus: all`, `shm_size: 1g`, named volume `models:/models`
- `labels: [rokey.managed=true]` — ProcessSupervisor 종료 대상
- command: `ros2 run rokey_p2_vision detection_node ...`

남길 것: host 네트워크, 관리 라벨, 가중치 volume, numpy<2 assert.
바꿀 것(구현 PR): 이미지 태그의 패키지 pin을 Phase 1.5 `docker/vision.lock.txt`와 대조,
YOLO26 export 산출물 경로 파라미터, QoS를 §2-3대로 노드와 gateway에 함께 맞추기.

### 3-2. 프로파일 분리

로봇 `--profile real`과 비전 GPU는 **같은 스위치가 아니다**.
`real`은 `robot-driver`(+`ROBOT_IP`)와 `camera`다. 집 PC에서 검출만 돌릴 수 있어야 한다.

| 환경 | 구성 | 추론 |
| --- | --- | --- |
| CI / 기본 fake (`ROKEY_COMPOSITION=main`) | `vision`을 띄우지 않거나 `model_path: ""`로 침묵. pytest는 `FakeVisionProvider` | 없음 |
| Phase 2 PC, bag 재생, GPU 없음 | camera 없이 bag → 필요 시 vision 구독. 골든 비교는 fixture JSON | 엔진 없이도 비교기 통과 |
| 교육장 / 로컬 GPU | 제안: compose profile `gpu` (이름은 구현 때 확정). `gpus: all` + NVIDIA Container Toolkit. TensorRT 엔진을 `/models`에서 로드 | YOLO26 TRT 또는 ONNX |
| `--profile camera` | `camera`만(로봇 없음, #48). 카메라 실기 결합에 로봇 점유가 필요 없다 | 로봇 없이 실프레임 |
| `--profile real` | `robot-driver` + `camera`. vision GPU와 XOR 아님 | 로봇과 독립 |

`gpus: all`이 NVIDIA 런타임 없는 호스트에서 compose up을 실패시키면, 구현 때
`gpu` 프로파일로 옮겨 **가짜 기동을 막지 않게** 한다. 지금 파일이 집 기동을
막는지 여부는 구현 PR의 compose-render와 로컬 재현으로 확인한다. 이 RFC가
`compose.yaml`을 직접 고치지 않는 이유다.

집 PC에서 `compose up`이 깨지던 다른 원인(`camera`가 프로파일 없이
`/dev/video-rs-color`·`/dev/video-rs-depth`를 바인딩)은 #48에서 `camera`를
`profiles: ["camera", "real"]`로 옮겨 해결됐다. `gpu` 프로파일과는 별개 문제였고,
이 RFC의 대상도 아니다.

환경 변수 (키만 `.env.example`, 실값 금지):

- `ROKEY_VISION_MODEL` — `yolo26n` 등 논리 이름
- `ROKEY_VISION_WEIGHTS` — `/models/...` 경로. 빈 값 = 침묵
- 현장 오버레이는 `config/local/` 또는 `*.local.yaml`만

카메라 프로파일(`config/camera/d435i.yaml`)은 손대지 않는다. 바꾸면 hand-eye와
depth가 무효다.

### 3-3. 이미지 레이어

권장: **builder**에서 `yolo26n.pt` → TensorRT/ONNX export, **runtime**은
`ros:jazzy` + cv_bridge + 추론 런타임만. 관제 이미지에 torch를 남기지 않기.
Phase 2 첫 구현이 골격처럼 torch+ultralytics를 한 이미지에 두더라도,
export 산출물을 volume에 두는 경로는 열어 둔다. 측정(VRAM peak, p95) 후에
티어를 ADR로 줄인다. 예산을 위협할 때만.

## 4. Phase 연계 마일스톤

코드 착수 순서는 로드맵과 같다. YOLO26은 Phase 2 비전 칸을 채우는 엔진 선택이지
Phase 1을 다시 열지 않는다.

```mermaid
flowchart LR
  P15["Phase 1.5 현장 1회"] --> P2A["2a 매퍼·픽스처 계약"]
  P2A --> P2B["2b vision 이미지 pin + export"]
  P2B --> P2C["2c 골든 회귀"]
  P2C --> P2D["2d GetDetectionPose 카메라 3D"]
  P2D --> P2E["2e 스트림 평면"]
  P2E --> P3["Phase 3 adapters/ros/vision.py + 로봇"]
```

### 4-1. Phase 1.5와의 정합

현장 산출물(레포에는 메타·비식별 JSON만):

| 산출물 | YOLO26에 쓰는 법 |
| --- | --- |
| rosbag color/depth/camera_info | 회귀 입력. Git 금지, sha256은 `tests/fixtures/README.md` |
| 골든 검출 JSON 5–10장 (class, bbox 정규화, confidence, 가능하면 GetDetectionPose 응답) | 비교기 fixture. 스키마는 `Detection` 필드와 1:1 |
| hand-eye YAML `config/calibration/` | Phase 2는 수치 검사만. npy·내부 IP 커밋 금지 |
| `docker/vision.lock.txt` (pip/dpkg freeze) | `vision.Dockerfile` pin 대조. YOLO26 export 도구 버전을 여기에 박음 |

비교기 (Phase 2에 코드로 커밋, CI는 픽스처만, live YOLO 없음):

1. 라벨 집합이 골든과 같음 (allowlist 밖 박스는 이미 drop되어 있어야 함).
2. 같은 라벨끼리 헝가리안/그리디 매칭 후 IoU ≥ 0.95.
3. `|Δconfidence| ≤ 0.02`.
4. `has_position`이 골든에서 true인 샘플만 3D 오차 한도(카메라 프레임, 값은 골든 채집 때 명시).

엔진을 YOLO11 골격에서 YOLO26으로 바꿀 때도 **같은 골든 파일**로 비교한다.
임계값 완화는 별도 PR + 근거 ([`evaluation.md`](../policy/evaluation.md)).

### 4-2. Phase 2 구현 순서

1. **매퍼 순수 함수** (ROS·GPU 없이 pytest): `xyxy`+class_id → `Detection`. id 유일, 정규화 박스, allowlist drop. 픽스처는 합성. `(6, 300)` 전치 추측 금지. `class_id=0`인데 allowlist[0]이 모델 names[0]과 다른 픽스처를 넣어 인덱스 혼선을 잠근다.
2. `detection_node`: 게으른 로드, 빈 경로 침묵, QoS §2-3(노드와 gateway 함께), stamp 복사. 가중치는 volume.
3. Dockerfile을 1.5 freeze와 대조. export 경로 문서화. `docker exec` 설치 금지.
4. bag + 골든 비교기. Gate: IoU/confidence.
5. `GetDetectionPose` 카메라 3D. bag으로 검증.
6. `stream-relay` / `stream-gateway` (이미지 한정). 검출 토픽은 릴레이하지 않음.
7. VRAM·지연 실측. 예산 초과 때만 TRT/양자화 ADR.

### 4-3. Phase 3 진입

Phase 3 첫 리스크는 `mode:=virtual` bringup이지 YOLO가 아니다.

그다음:

1. `adapters/ros/vision.py`: gateway의 `DetectionArrayResponse` → `Evidence`.
   `evidence_id` ← `detection_id`, `kind="object"`(기존 `tests/test_pipeline.py` fixture와
   같은 작은 택소노미), `value` ← `label`, `confidence`·bbox·`source_model`·
   `model_version` 복사. `kind`에 라벨을 넣지 않는다. `has_position`/3D는 복사하지
   않는다 — 집은 `GetDetectionPose`다. `VisionProvider` 구현. ultralytics 없음.
   `analyze(asset)`는 캐시가 그 asset과 묶일 때만 성공한다(§1-1).
2. fake와 동일 fixture 계약 테스트.
3. `GetDetectionPose` 클라이언트 + timeout (`call_async` + `call_soon_threadsafe`,
   ADR 0002). `Future.result()`로 이벤트 루프를 막지 않는다. 블로킹 추론을
   web-api 스레드로 가져오지 않음.
4. 로봇 쓰기 어댑터·estop 레인. 비전과 독립.

Pick/Grasp는 같은 게이트를 쓰는 별도 use case다. YOLO 라벨이 grasp allowlist를
자동으로 넓히지 않는다.

## 5. 미결정 (ADR 전)

| 항목 | 기본 제안 | 닫는 조건 |
| --- | --- | --- |
| 스케일 n/s/m/l/x | 교육장 RTX 4060 8GB 가정, **n 또는 s** | Phase 2 VRAM 실측 |
| 런타임 | 관제: TensorRT(교육장) / 개발: 빈 모델+픽스처 | lock 파일 |
| end-to-end 헤드 | 기본 ON (NMS 없음) | 골든이 n 헤드에서만 통과하면 ADR |
| 클래스 목록 | 태스크 allowlist와 동일 집합 | `docs/planning/project-brief.md` Vision·문제 행 |
| 트래커 | v1 없음 | 같은 라벨 2개가 빈번하면 |
| `gpus: all`을 `gpu` 프로파일로 이동 | NVIDIA 런타임 없는 호스트에서 vision이 깨질 때만 | compose-up 재현. camera `/dev/video-rs-*`와는 별개 |
| TensorRT 하한 | e2e를 유지하려면 ≥ 8.5 (Ultralytics export 안내) | lock 파일에 런타임 버전 |
| `Evidence.kind` | v1은 `"object"` | 제품이 더 고운 택소노미를 정하면 ADR |

`docs/planning/project-brief.md`의 Vision 모델 칸은 이 RFC를 가리키는 초안으로만 갱신한다.
제품 확정은 아직 아니다.

## 6. 검증 (구현 PR이 생기기 전에도 깨지면 안 되는 것)

- 기본 `pytest`는 하드웨어·live YOLO·가중치 다운로드에 의존하지 않음.
- 실기 추론은 `hardware` marker를 **그 변경에서** 정의하기 전에는 CI에 넣지 않음.
- 원본 이미지·`.pt`·내부 IP·캘리브 실값은 Git 금지.
- 이 RFC 승인 전 코드 착수는 `detection_node`의 NotImplementedError를 임시 가중치로
  메우지 않는다. 매퍼 테스트와 픽스처가 먼저다.
