# 파지 알고리즘 — 팀이 같이 읽는 그림

이 문서는 **지금 저장소에 있는 파지 경로를 한 장으로** 풀어 씁니다.
수식·논문 재현이 아니라, 다른 트랙 작업자가 「카메라에서 손가락까지 무엇이
일어나는가」를 같은 그림으로 보게 하는 것이 목적입니다.

왜 이 그림이 되었는지 — 합성 도형에서 원판 가장자리·U 기둥·책상 bbox·드라이버
목까지, 한현준이 그림을 보고 무엇을 고치라고 했는지 — 는
[파지 알고리즘 진화](grasp-algorithm-evolution.md) 입니다.

| 이 문서 | 아닌가 |
| --- | --- |
| 동작 설명 · 그림 | 새 계약. ADR·메시지 필드를 여기서 바꾸지 않습니다 |
| 코드가 하는 일 | 「되면 좋겠다」는 미래 기능 |

숫자·함수의 정본은 코드입니다. 자세한 기하 메모는
[한현준의 설계 노트](../../inbox/개인/한현준/포인트클라우드-파지-알고리즘/기하학기반-파지포즈-설계.md),
서비스 타입은
[파지 계약 설계](../../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md),
실행 모델은 [ADR 0004](../adr/0004-pick-and-place-execution-model.md)입니다.
웹 클릭이 새 사진을 찍지 않는 이유(3초 원형 버퍼 역추적)는
[클릭은 셔터가 아니다](click-frame-lookback.md)입니다.
ROI 미리보기를 연습 화면에 붙이는 제안(계약 아님)은
[파지 미리보기 웹](grasp-preview-web.md)입니다.

---

## 30초 요약

로봇은 사진을 보고 「저걸 어떻게 집을까」를 **여러 가설**로 답합니다.
한 점만 주지 않습니다. 품질이 높은 것부터 시도할 수 있게 목록으로 줍니다.

1. 카메라가 **색깔 사진**과, 같은 픽셀에 맞춘 **깊이 사진**을 냅니다.
2. YOLO가 「망치가 이 상자 안에 있다」고 **네모**를 그립니다.
3. (선택·서비스 전처리) 그 네모 안의 **책상 면**을 찾아 지웁니다. 물체만 남깁니다.
4. 남은 점을 **5 mm 칸**으로 줄여 위에서 본 실루엣(occupancy)을 만듭니다.
5. 실루엣을 **뼈대**로 줄입니다. T·Y는 손잡이 끝에서 **40 mm** 안쪽만 찾고,
   볼트처럼 대칭인 막대는 뼈대 전체에서 찾습니다.
6. 그 칸에서 양쪽으로 쏴 **180° 직경**(두 손가락이 맞닿을 현)을 고르고 점수를 매깁니다.
7. 고른 점을 **보이는 표면에서 법선 안쪽으로 핑거 길이의 절반**(14.9 mm) 넣습니다.
   뚜껑에 앉힌 채 보내지 않습니다. 노드가 책상 면에 한 번 더 내리지 않습니다.
8. 결과는 카메라 좌표계의 **자세(쿼터니언) + 벌릴 폭**입니다. 두산 각도로
   바꾸지 않습니다. 바꾸는 곳은 로봇 어댑터입니다.

학습된 「여기가 손잡이다」모델이 없습니다. CAD도 없습니다. **지금 이 순간의
깊이 사진과 RG2 손가락 크기**만 씁니다.

---

## 1. 부엌 비유로 보는 전체 그림

작업대를 위에서 내려다본다고 생각하십시오.

```text
  색깔 사진 ─────────────► YOLO가 물건마다 네모를 붙임
       │                         │
  깊이 사진 (같은 픽셀)           │  「이 네모 안의 높이가 진짜 그 물건이다」
       │                         ▼
       └────────────► 네모 안만 3D 점으로 살림
                              │
                              ▼
                    책상처럼 큰 평면을 찾아 지움
                    (손잡이처럼 얇게 뜬 점은 남김)
                              │
                              ▼
                    5 mm 칸으로 줄여 위에서 본 실루엣
                              │
                              ▼
                    뼈대로 손잡이/막대를 읽고
                    (비대칭이면 끝에서 40 mm)
                    → 180°로 손가락 두 개를 밀어 넣어 봄
                              │
                              ▼
                    보이는 뚜껑에서 법선 안쪽으로
                    핑거 길이의 절반(14.9 mm)
                              │
                              ▼
                    「이렇게 집으면 되겠다」목록
                    (점수가 높은 것부터)
```

**왜 네모 안만 보나.** 방 전체를 점구름으로 흘리면 DDS 버퍼가 터집니다.
계약이 **전장면 PointCloud2 금지**인 이유입니다. 필요한 3D는 항상
「색깔과 같은 크기로 맞춘 깊이 사진」에서 네모만큼만 꺼냅니다.

**왜 책상을 먼저 빼나.** 네모가 헐거우면 책상 픽셀이 물건처럼 보입니다.
그러면 알고리즘이 **상자 테두리를 손잡이인 줄 알고** 집습니다. 스패너처럼
바닥에 붙은 얇은 막대는, 책상과의 높이 차가 몇 밀리미터라서 잘못 지우면
손잡이가 구멍으로 사라집니다. 그래서 「조금 뜬 점은 씨로 남기고, 그와
이어진 얇은 다리만 지킨다」는 규칙이 있습니다.

---

## 2. 누가 누구와 말하는가 — 노드 · 토픽 · 서비스

파지는 **한 노드의 비밀 함수가 아닙니다.** 카메라가 사진을 내고, 비전 노드가
검출과 파지 계획을 나누어 답하고, (아직 웹 버튼은 없음) Pick & Place 유스케이스가
그 답을 받아 팔·그리퍼를 움직이도록 생겨 있습니다.

### 2-1. 한눈에 보는 그래프

실선은 **지금 코드가 구독·발행·서비스로 이어 둔 것**입니다.
점선은 **포트와 유스케이스는 있으나 HTTP 라우트·ROS 클라이언트가 아직 Fake**인
경로입니다. 있는 것과 없는 것을 한 그림에 섞어 「이미 된다」로 읽히지 않게
했습니다.

```mermaid
flowchart TB
  subgraph cam["camera 컨테이너"]
    RS["RealSense D435i"]
    RS --> COLOR["/camera/camera/color/image_raw"]
    RS --> DEPTH["/camera/camera/aligned_depth_to_color/image_raw"]
    RS --> INFO["/camera/camera/color/camera_info"]
  end

  subgraph vis["vision 컨테이너 · detection_node"]
    YOLO["YOLO 추론"]
    CACHE["FrameCache<br/>stamp → 깊이+CameraInfo"]
    POSE["서비스 GetDetectionPose<br/>어디에 있나"]
    GRASP["서비스 GetGraspCandidates<br/>어떻게 집나"]
    GEO["grasp/geometry.py<br/>propose_grasps<br/>skeleton · antipodal · 40 mm"]
    COLOR --> YOLO
    DEPTH --> CACHE
    INFO --> CACHE
    YOLO --> DET["토픽 /rokey/detections"]
    CACHE --> POSE
    CACHE --> GRASP
    DET -.-> POSE
    DET -.-> GRASP
    GRASP --> GEO
  end

  subgraph web["웹 · 제어 평면"]
    UI["화면"]
    API["FastAPI web-api"]
    UI -->|"검출 구독"| API
    DET --> ADP["adapters/ros/gateway"]
    ADP --> API
  end

  subgraph pnp["Pick and Place · 아직 점선"]
    UC["PickAndPlaceUseCase PLAN"]
    PORT["포트 GraspPlanner"]
    UC --> PORT
    PORT -.->|"구현체는 Fake,<br/>실기 클라이언트 없음"| GRASP
    UC -.->|"POST /api/tasks/pick_and_place<br/>2026-09-08 기준 404"| API
  end

  subgraph robot["robot-driver · profile real"]
    RCN["robot_control_node"]
    RCN --> ARM["두산 M0609"]
    RCN --> RG2["OnRobot RG2"]
  end

  UC -.->|"move_line · 그리퍼"| RCN
```

### 2-2. 토픽 — 흘러가는 사진과 검출

| 이름 | 무엇이 실리나 | 누가 내나 | 누가 보나 |
| --- | --- | --- | --- |
| `/camera/camera/color/image_raw` | 색깔 프레임 | camera | `detection_node` (YOLO) |
| `/camera/camera/aligned_depth_to_color/image_raw` | 색깔과 **같은 픽셀**의 깊이 (uint16) | camera | `detection_node` 캐시. 그랩과 `GetDetectionPose`의 입력 |
| `/camera/camera/color/camera_info` | 초점·주점·가로세로 | camera | 같은 캐시. 픽셀 → 미터 역투영 |
| `/rokey/detections` | 네모·라벨·`detection_id`. 3D는 아직 비어 있을 수 있음 | `detection_node` | web-api 게이트웨이 |

**aligned 깊이가 아니면 안 됩니다.** 네이티브 깊이(`848×480`)에 색깔 네모(`1280×720`)를
씌우면 다른 화소를 읽습니다. 카메라 프로파일은 `align_depth.enable: true`입니다.

검출 토픽의 QoS는 카메라와 같습니다. **BEST_EFFORT + KeepLast(1)**.
한쪽만 RELIABLE이면 구독이 **조용히 0건**입니다.

### 2-3. 서비스 — 물어볼 때만 답한다

토픽은 계속 흐릅니다. 파지 후보는 **누가 물어봐야** 계산합니다.
물어보는 대상은 「지금 최신 장」이 아니라, 클릭이 보낸
`detection_id`(`sec.nanosec:index`)가 가리키는 **그 stamp**입니다.
깊이 캐시에서 되짚는 경위는
[클릭은 셔터가 아니다](click-frame-lookback.md)입니다.
YOLO와 그랩이 **같은 실행 스레드**라, 물어보는 동안 색깔 콜백이 밀릴 수 있습니다.
그 비용은 응답 `trace`의 `planning_ms`에 적힙니다.

```mermaid
sequenceDiagram
  participant C as 호출자
  participant N as detection_node
  participant F as FrameCache
  participant T as 책상 전처리
  participant G as propose_grasps

  C->>N: GetGraspCandidates<br/>detection_id 또는 label<br/>max_age_ms, max_candidates
  N->>N: DetectionHistory에서<br/>그 stamp의 DetectionArray
  N->>N: depth_scale 파라미터<br/>없으면 거절 추측 금지
  N->>N: 프레임이 너무 오래됐나
  N->>N: 라벨이 0개 또는 2개면 거절<br/>임의로 고르지 않음
  N->>F: 검출과 같은 stamp의<br/>깊이 + CameraInfo
  alt stamp 짝이 없음
    N-->>C: success=false
  end
  Note over T: detection_node 가 책상 면을 뺌<br/>table_remove · 지지면 없으면 원본 깊이<br/>bag 하네스도 같은 모듈
  N->>G: 네모 + 깊이 + 내부파라미터
  G-->>N: 가설 목록 품질 내림차순
  N->>N: max_candidates만큼 자름<br/>기본 5
  alt 목록이 비면
    N-->>C: success=false<br/>빈 성공으로 위장하지 않음
  else
    N-->>C: GraspCandidate[]<br/>카메라 프레임 쿼터니언
  end
```

두 서비스를 헷갈리면 안 됩니다.

| 서비스 | 질문 | 답이 아닌 것 |
| --- | --- | --- |
| `/rokey/vision/get_detection_pose` | 이 네모의 3D 점은 어디인가 | 손가락을 어떻게 돌릴지 |
| `/rokey/vision/get_grasp_candidates` | 이 물건을 어떻게 집을까 (여러 가설) | 팔이 미리 가서 기다릴 접근점. 그건 Pick & Place가 `-n̂`으로 만듦 |

요청이 고른 그 검출의 `header.stamp`가 후보에도 복사됩니다.
어댑터가 TF를 볼 때 **그 시각**의 팔을 써야 하기 때문입니다.
지금 시각(`Time(0)` = 최신)으로 조회하면 카메라가 흔들린 뒤의 좌표가 섞입니다.

### 2-4. 파지 후보 하나에 들어 있는 것

[`GraspCandidate.msg`](../../ros2/rokey_p2_interfaces/msg/GraspCandidate.msg)가 정본입니다.

```text
  header.stamp     이 숫자가 나온 사진의 시각
  detection_id     YOLO 네모와 같은 이름
  pose             카메라에서 본 집는 자세 (쿼터니언). 두산 posx 아님
  width            그리퍼가 벌려야 하는 폭 (미터).
                   Detection.width(화면 비율)와 이름이 같지만 다른 양
  quality          클수록 먼저 시도
  strategy         v1 태그 "geometry-1d-pca-rg2"
  semantic_part    v1은 빈 문자열. 「손잡이」를 추측해 채우지 않음
```

---

## 3. 단계별 — 사진이 집는 자세가 되기까지

아래는 **한 번의 `GetGraspCandidates` 호출** 안에서 일어나는 일입니다.
호출 앞의 게이트(신선도, 인스턴스 선택, stamp 짝)는 2-3절입니다.

```mermaid
flowchart TD
  A["① 같은 순간의 네모 + 깊이"] --> B["② 책상 면 찾기와 지우기"]
  B --> C["③ 네모 안만 3D 점 → 5 mm 복셀"]
  C --> D["④ 위에서 본 occupancy"]
  D --> E["⑤ 뼈대 · 손잡이/대칭 분류"]
  E --> F["⑥ 비대칭이면 끝에서 40 mm"]
  F --> G["⑦ 180° 직경(antipodal)"]
  G --> H["⑧ 점수 매기고 정렬"]
  H --> J["⑨ 뚜껑 법선 안쪽으로 h/2"]
  J --> I["⑩ 메시지로 옮기고 개수 자르기"]
```

### 3-1. 같은 순간의 네모와 깊이

YOLO 네모는 **정규화 좌표**입니다. 왼쪽 위가 `(x, y)`, 크기가 `(width, height)`,
모두 0~1입니다. 깊이는 그 사진을 찍은 **바로 그 stamp**의 aligned 프레임이어야
합니다. 최신 깊이와 조금 전 네모를 짝지으면, 물건이 움직인 순간에 그럴듯한
잘못된 점이 나옵니다.

`depth_scale`은 CameraInfo에 없습니다. 노드 파라미터로 받습니다.
비어 있으면 **0.001을 짐작하지 않고 거절**합니다. 밀리미터를 미터로 읽으면
모든 점이 천 배 이동합니다.

### 3-2. 책상 빼기 — 여러 번 RANSAC, 겹치는 바닥만

코드 위치(지금 `main`): [`table_remove.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/table_remove.py).
`GetGraspCandidates` 가 `propose_grasps` 앞에 항상 호출합니다
([PR #538](https://github.com/jaebeom/ROKEY_P2_B2/pull/538)).
bag 하네스 [`scripts/grasp_from_bag.py`](../../scripts/grasp_from_bag.py) 도 같은 모듈을 씁니다.

**한 장면에서 큰 평면이 여럿일 수 있습니다.** 책상, 벽, 옆 상자.
그래서 한 번 맞추고 끝이 아닙니다.

```mermaid
flowchart LR
  P["전체 프레임 점"] --> R1["RANSAC 1번째 큰 면"]
  R1 --> M1["그 면의 점을 남은 구름에서 뺌"]
  M1 --> R2["RANSAC 2번째"]
  R2 --> M2["또 뺌"]
  M2 --> R3["최대 4장까지"]
  R3 --> PICK["수평이고<br/>네모/링과 겹치는 것 중<br/>광학 z가 가장 먼 면"]
  PICK --> SUB["네모 안에서만 그 면을 지움"]
```

고른 면 **하나**만 네모 안에서 지웁니다. 찾은 면을 전부 지우지 않습니다.
점이 가장 많은 면이 아닙니다. 가까운 그리퍼·상자 면이 이기면 시팅이
카메라 쪽으로 50 mm 떠오릅니다([#652](https://github.com/jaebeom/ROKEY_P2_B2/pull/652)).

네모가 물건에 딱 붙어 책상이 안 보이면, 네모를 **40 mm만큼 부풀린 고리**로
다시 겹침을 봅니다. 책상이 고리에만 있어도 「이 물건 아래의 바닥」으로 인정합니다.

지우기 규칙(시험값, 잠긴 규격 아님):

| 이름 | 값 | 쉬운 말 |
| --- | --- | --- |
| τ (씨) | 5 mm | 이보다 높이 뜬 픽셀은 「분명히 물건」 |
| keep | 2 mm | 이보다 낮으면 책상으로 봄 |
| 그 사이 | 2~5 mm | 씨에 **상하좌우로 이어져 있을 때만** 남김 |

스패너 손잡이는 매트 위로 약 3 mm입니다. 픽셀마다 「5 mm 이하면 책상」으로
지으면 손잡이만 사라지고 양쪽 머리만 섬처럼 남습니다. 씨-연결 규칙이 그 사고를
막습니다.

겹치는 수평 면이 없으면 하네스는 후보를 만들지 않습니다(`[]`).
실기 `GetGraspCandidates` 는 그때 **원본 깊이로 계속**합니다. 빈 성공으로
바꾸지는 않습니다.

평면 맞추기는 **프레임 전체**에서 합니다. 네모 안에서만 맞추면 얇은 공구
자체가 책상으로 오인되기 쉽습니다. 같은 사진(`header.stamp`)을 여러 라벨로
물으면 평면을 다시 맞추지 않고 재사용합니다.

### 3-3. 네모 → 점 → 5 mm 칸

살아 있는 깊이 화소만 카메라 공식으로 3D 점이 됩니다. 그다음 **5 mm 격자**로
근처 점을 한 칸의 평균으로 줄입니다. 점이 50개보다 적으면 여기서 빈 목록입니다.
카메라 원점에 가짜 자세를 만들지 않습니다.

테이블 높이로 점을 자르는 필터(PassThrough Z)는 없습니다. 그러려면 로봇 기준
책상 높이가 필요하고, 그 변환은 이 함수 밖입니다.

### 3-4. 뼈대로 손잡이를 읽기

occupancy를 Zhang-Suen으로 **한 칸 두께의 뼈대**로 줄입니다. 끝점과 갈림점(접합)이
남습니다.

| 모양 | 판정 | 어디서 집나 |
| --- | --- | --- |
| T·Y (갈림점 있음) | `asymm-fork` | 길고 가는 팔 = 손잡이. **자유단에서 40 mm** 안쪽 |
| 굵기·무게가 한쪽으로 치우친 막대 | `asymm-dt` | 가는 쪽 팔. 마찬가지로 끝에서 40 mm |
| 볼트·양끝 링 스패너처럼 대칭 | `symmetric` | 뼈대 전체. occupancy 중심에 가까운 직경이 이김 |
| 뼈대가 사라지는 원반 | 대칭 취급 | 거리변환 내부 칸에서 직경을 찾음 (세선화가 점을 다 지울 때) |

40 mm는 사람 손(~10 cm)의 중심을 A1 그림에서 고른 값입니다. 손잡이가 더 짧으면
목(머리 직전)에서 멈춥니다. 스크류드라이버만 라벨로 **굵은 손잡이**를 고릅니다.

코드: [`asymmetric.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/asymmetric.py),
[`skeleton.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/skeleton.py).

PCA로 면을 나누고 볼록 조각으로 자르던 경로는 `propose_grasps`가 더 이상
쓰지 않습니다. 헬퍼 함수는 bag 리포트·단위 테스트용으로 파일에 남아 있습니다.

### 3-5. 180° 직경 (antipodal)

고른 칸의 한가운데에서 10° 간격으로 양방향 레이를 쏩니다. occupancy 경계에
마지막으로 남은 점이 손가락 접촉입니다. 두 거리의 합 × 5 mm가 **그리퍼 개구**입니다.

```text
        접촉 1 ●────────────● 접촉 2
                 직경 = 폭
        균형(짧은/긴) < 0.55 이면 버림
        폭 > 110 mm 이면 버림
        접촉 바깥 한 칸이 막혀 있으면 버림
```

비대칭은 스테이션 ±1칸부터 찾고, 현이 하나라도 있으면 창을 더 안 엽니다.
대칭은 뼈대(또는 원반 내부) 전체를 씁니다.

### 3-6. 점수

클수록 먼저 시도합니다. 정본은
[`asymmetric.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/asymmetric.py) /
[`antipodal.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/antipodal.py)입니다.

**비대칭** (손잡이 스테이션 근처):

| 항 | 가중 | 쉬운 말 |
| --- | --- | --- |
| 균형 `balance` | 0.45 | 양쪽 손가락까지 거리가 비슷할수록 1 |
| 폭 여유 `width_margin` | 0.35 | 110 mm에 가까울수록 낮음 |
| 스테이션 가까움 | 0.20 | 끝에서 40 mm 지점에 가까울수록 1 |
| 손잡이 방향 벌점 | −0.15 | 직경이 손잡이와 나란하면 깎음 (수직이 이김) |

**대칭** 막대는 스테이션 대신 occupancy 중심 가까움 0.20을 씁니다.

한 호출에서 최대 32개까지 기하가 남기고, 노드가 `max_candidates`(기본 5)로
다시 자릅니다.

### 3-7. 자세가 가리키는 축

카메라에서 본 집는 자세의 세 축은 이렇게 붙습니다.

```text
  X  손가락이 닫히는 방향 (직경)
  Y  손잡이 쪽으로 90°
  Z  카메라 광축 (위에서 내려다보는 가정, +Z)
```

비전은 쿼터니언만 냅니다. 두산 `posx` / ZYZ는
[`adapters/ros/robot.py`](../../src/rokey_p2/adapters/ros/robot.py)와
[`transform.py`](../../src/rokey_p2/adapters/ros/transform.py) 쪽입니다.

### 3-8. 보내는 점은 뚜껑이 아니라 법선 안쪽

XY 스테이션(손잡이 끝에서 40 mm, 직경의 가운데)은 **보이는 표면**의
칸입니다. 깊이는 밑면을 못 봅니다. 그 칸의 깊이 중앙값이 뚜껑입니다.
그대로 보내면 DESCEND 가 표면에 멈추고 손가락이 두께의 한가운데까지
안 들어갑니다.

그래서 `_antipodal_to_hypothesis` 가 마지막에
[`_insert_along_inward_normal`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py)
으로 **바깥 법선 `n-hat`의 반대**를 따라
`GRASP_INSERT_M = h/2 = 14.9 mm` 만큼 물체 안으로 걷습니다
([#659](https://github.com/jaebeom/ROKEY_P2_B2/pull/659)).

```text
  카메라
    │  광학 +Z 는 장면 쪽 (아래로)
    ▼
  보이는 뚜껑  (칸의 깊이 중앙값)
    │
    │  바깥 법선 n-hat 은 공기 쪽 (뚜껑이면 n_z < 0)
    │  안쪽 = −n-hat  → 카메라에서 더 먼 +Z
    ▼
  보내는 파지점  = 뚜껑에서 14.9 mm 안쪽
```

- 이웃 점이 너무 적거나 옆면처럼 `|n_z|` 가 작으면 **카메라 −Z** 로
  떨어집니다. 세로 PCA 축을 따라 물체 옆으로 빠지지 않게 하려는
  가드입니다.
- `GetGraspCandidates` 는 이 뒤에 **책상 면에 다시 앉히지 않습니다.**
  한 번 더 내리면 물림을 지나칩니다.
- 이것은 손잡이 **길이 방향** 40 mm(`HANDLE_INSET_M`)가 아닙니다.
  실행 층의 `grasp_z_offset_m`(패드 후퇴)도 아닙니다.

미리 가서 기다리는 점(pre-grasp)은 서비스 필드가 아니고,
Pick & Place가 접근 축으로 뒤로 밀어 만듭니다.

ROS `strategy` 태그 `"geometry-1d-pca-rg2"` 는 **계약 이름**입니다.
구현이 바뀌어도 `.srv` 문자열은 그대로입니다.

---

## 4. 후보가 팔까지 가려면

기하 모듈은 로봇을 모릅니다. 아는 것은 「카메라에서 본 집는 자세」뿐입니다.

```mermaid
sequenceDiagram
  participant P as PickAndPlaceUseCase
  participant V as GetGraspCandidates
  participant TF as /tf 조회 stamp 고정
  participant M as move_line
  participant G as RG2

  P->>P: 런타임 IDLE · 연결 · 안 움직임 · 서보 온
  P->>V: 대상 detection_id 또는 label
  V-->>P: 후보 목록 품질 순
  P->>P: RG2가 못 벌리는 폭은 버림
  Note over P: 웹이 좌표를 보내지 않음<br/>대상 이름만
  loop 시도 예산만큼 후보 하나
    P->>TF: 후보 stamp의 base ← 카메라
    TF-->>P: 베이스 좌표. 없으면 실패<br/>최신 TF로 대체 금지
    P->>M: 접근점으로 직선
    P->>M: 집는 점으로 하강
    P->>G: 닫기 · 실제로 물렸는지 관측
    P->>M: 들어 올리기 → 옮기기 → 놓기
  end
```

**지금 화면에서 이 시퀀스를 누르면 404입니다.**
[`web/frontend/lib/pickPlace.ts`](../../web/frontend/lib/pickPlace.ts)가
「`POST /api/tasks/pick_and_place`가 없다」고 적어 두었습니다.
유스케이스와 포트는
[`pick_and_place.py`](../../src/rokey_p2/application/pick_and_place.py)에 있고,
`GraspPlanner`의 실기 ROS 클라이언트는 Fake뿐입니다. 비전 **서비스 자체**는
`detection_node`에 있습니다. `ros2 service call`로 두드릴 수 있습니다.

그리퍼가 「잡았다」고 말하는 조건은 폭 숫자 하나가 아닙니다.
빈 손 닫힘이 약 10 mm인데, 드라이버 축은 그보다 얇아 물려도 폭만으로는
구별이 안 됩니다. 그래서 손잡이처럼 **빈 손보다 굵은 부분**을 집는 것이
판정이 성립하는 전제입니다.

---

## 5. 그리퍼 크기 — 왜 이런 밀리미터인가

상수는 YAML이 아닙니다.
[`geometry.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py)
파일 맨 위입니다.

| 무엇을 막나 | 값 | 출처 |
| --- | --- | --- |
| 이보다 넓은 물건은 집지 않음 | 110 mm | RG2 최대 개구 |
| 띠의 두께 · 접촉 패드 | 11.4 mm | 팁 CAD 두께 |
| 물체 안으로 들어갈 수 있는 깊이 창 | 29.8 mm | 팁 CAD 길이 `h` |
| 뚜껑에서 법선 안쪽으로 넣는 거리 | **14.9 mm** | `GRASP_INSERT_M = h/2` (#659) |
| 「충분히 깊이 물렸다」보너스 문턱 | 15 mm | 운용값. 창을 이 값으로 자르지 않음 |
| 띠 바깥 장애물 여유 | 25 mm | 운용값 |

플랜지에서 예상 집는 점까지 약 240 mm는 **컨트롤러 TCP**이지, 이 표의 손가락
길이가 아닙니다.

---

## 6. 실패가 어떻게 보이나

파지는 불확실하면 **실행하지 않습니다.** 빈 목록을 성공인 척하지 않습니다.

| 상황 | 보이는 것 |
| --- | --- |
| 검출이 아직 없음 / 깊이 stamp 짝 없음 / 너무 오래됨 | `success=false` + 이유 문자열 |
| 같은 라벨이 두 개 | 거절. 첫 번째를 고르지 않음 |
| 네모 안 점이 너무 적음 · 잡을 면이 없음 | `success=false`. 「원점에 집는 자세」없음 |
| 후보를 잘랐다 | `trace`에 `found=`와 `returned=`가 다름 |
| 화면이 아직 안 물어봄 | 「0개」가 아님. 프론트는 `notAsked`와 `empty`를 가름 |

---

## 7. 코드 지도 — 다음에 파일을 열 때

```text
카메라 사진
    detection_node.py          구독, 캐시, 두 서비스
         │
         ├─ grasp_service.py   네모→영역, 개수 자르기, 메시지 채우기
         │        │
         │        └─ grasp/geometry.py   propose_grasps (입구)
         │           grasp/skeleton.py   Zhang-Suen 뼈대
         │           grasp/antipodal.py  180° 직경
         │           grasp/asymmetric.py 손잡이 40 mm · 분류
         │           grasp/types.py      GraspRegion / GraspHypothesis
         │
         └─ scripts/grasp_from_bag.py    책상 빼기 + bag 한 장 오프라인
                                         토픽을 발행하지 않음

호출자 쪽 (점선)
    application/pick_and_place.py   PLAN에서 GraspPlanner 포트
    adapters/fake.py                테스트용 FakeGraspPlanner
    adapters/ros/transform.py       stamp 고정 TF, 카메라→베이스
```

오프라인으로 실측 깊이를 보려면 마스터 PC에서 bag을 읽습니다.
DDS에 붙지 않습니다. 절차는 [`tests/fixtures/README.md`](../../tests/fixtures/README.md) §5입니다.

합성 실루엣 테스트는 [`tests/test_grasp_geometry.py`](../../tests/test_grasp_geometry.py)입니다.
카메라와 bag이 없습니다.

---

## 8. 이 문서가 의도적으로 안 하는 일

- 밀리미터 시험값(τ 5 mm, keep 2 mm, 접촉 30°)을 규격으로 잠그지 않습니다.
- LLM이 「손잡이」를 말해 네모를 다시 그리는 2단계는 v1 경로에 없습니다.
- 교육 실습 노트북의 pick&place를 이 코드가 그대로 돌린다고 적지 않습니다.
- 내부 IP, 실제 캘리브레이션 행렬, 원본 bag을 넣지 않습니다.
