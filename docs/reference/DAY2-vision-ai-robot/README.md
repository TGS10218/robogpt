# Vision AI 모델 기반 로봇 서비스 구축 - 딥러닝 기반 인공지능 모델 학습 기초 이해

> 본 문서는 로봇 비전 AI 서비스 구축을 위한 딥러닝 기초, 객체 검출(Object Detection), 음성 인식(STT & Wakeup Word), LLM 파이프라인 연계 및 강화학습(Reinforcement Learning) 핵심 이론을 체계적으로 정리한 강의 학습 문서입니다. Git 저장소와 AI/LLM 파서가 쉽게 탐색하고 이해할 수 있도록 표준 마크다운(Markdown)과 디렉토리 기반 이미지 참조 구조로 제작되었습니다.

---

## 📑 목차
1. [서비스 개요 및 시스템 파이프라인 (Overview & Process)](#1-서비스-개요-및-시스템-파이프라인)
2. [컴퓨터 비전 및 객체 검출 기초 (Computer Vision & Object Detection)](#2-컴퓨터-비전-및-객체-검출-기초)
3. [바운딩 박스(Bounding Box)와 데이터 표현 방식](#3-바운딩-박스bounding-box와-데이터-표현-방식)
4. [모델 성능 평가지표 (Evaluation Metrics)](#4-모델-성능-평가지표-evaluation-metrics)
5. [Two-Stage vs One-Stage Detectors](#5-two-stage-vs-one-stage-detectors)
6. [YOLO (You Only Look Once) 아키텍처 및 발전사](#6-yolo-you-only-look-once-아키텍처-및-발전사)
7. [음성 인식 (STT & Wakeup Word) 및 LangChain 응용](#7-음성-인식-stt--wakeup-word-및-langchain-응용)
8. [강화학습 (Reinforcement Learning) 기반 로봇 제어](#8-강화학습-reinforcement-learning-기반-로봇-제어)

---

## 1. 서비스 개요 및 시스템 파이프라인

### 1.1 음성 명령 기반 로봇 피킹(Pick & Place) 시나리오
사용자의 자연어 음성 명령을 받아 로봇 팔(Manipulator)이 작업 공간 내 특정 공구(예: 드라이버, 해머 등)를 시각적으로 탐지하고 파지하여 전달하는 지능형 서비스 파이프라인입니다.

![Robot Voice Command Scene](images/01_robot_voice_command_scene.jpg)

### 1.2 전체 서비스 처리 흐름 (End-to-End Pipeline)

```
[사용자 발화]
     ↓ (음성 신호)
[Wakeup Word 감지] ─── "Hello Rokey" / "시리야" 등 기동 트리거
     ↓
[STT (Speech-to-Text)] ─── 음성 → 텍스트 변환 ("드라이버 가져와")
     ↓
[Keyword 추출 (LLM/NLP)] ─── 명령: '가져와', 대상: '드라이버'
     ↓
[Object Detection (Vision AI)] ─── YOLO/RealSense로 '드라이버' 탐지 (3D 공간 좌표 [x, y, z] 추출)
     ↓
[Movement Controller] ─── ROS 2 기반 로봇 매니퓰레이터 동작 및 파지 제어
```

### 1.3 핵심 컴포넌트 및 ROS 2 아키텍처

![ROS 2 and AI Architecture Diagram](images/02_ros2_ai_system_architecture.png)

| 컴포넌트 | 통신/구분 | 역할 및 상세 설명 |
| :--- | :---: | :--- |
| **`MicController.py`** | Audio Stream | 마이크 하드웨어 스트림을 열고 실시간 음성 신호를 캡처하여 컨트롤러 반환 |
| **`wakeup_word.py`** | Local Inference | 실시간 음성 스트림에서 특정 기동어(e.g., "Hello Rokey")를 감지하여 메인 수음 시작 |
| **`STT API`** | Cloud / Local | 음성 신호를 자연어 텍스트(e.g. "give me hammer")로 변환 (Whisper, gpt-4o-audio 등) |
| **`OpenAI API / get_keyword.py`** | Service (Req/Res) | 텍스트 자연어 명령에서 로봇이 타깃팅해야 할 핵심 명사/키워드(Keyword)를 추출 |
| **`RealSense (RGB-D)`** | Topic (Publish) | RGB 이미지 및 깊이(Depth frame) 데이터를 지속적으로 송출 |
| **`OD Model (Object Detection)`** | Service (Req/Res) | 타깃 키워드에 해당하는 물체의 바운딩 박스를 탐지하고 Depth와 결합해 3차원 위치(x, y, z) 반환 |
| **`Robot Control`** | Controller / Action | 변환된 3D 좌표로 로봇 암을 이동시키고 그리퍼를 구동하여 물체를 집어 사용자에게 전달 |

---

## 2. 컴퓨터 비전 및 객체 검출 기초

### 2.1 컴퓨터 비전의 주요 태스크 분류

![Computer Vision Tasks Overview](images/04_cv_core_tasks_overview.jpg)

1. **분류 (Classification)**:
   - 이미지 전체를 하나의 라벨/클래스로 분류 (예: "이 이미지는 고양이인가?").
2. **검출 (Object Detection)**:
   - 이미지 내에 존재하는 다중 물체들의 위치를 Bounding Box(사각 좌표)로 찾고, 각각의 클래스와 신뢰도(Confidence)를 예측.
3. **분할 (Segmentation)**:
   - 픽셀 단위로 어떤 물체 영역에 속하는지 정밀 분할 (Semantic / Instance Segmentation).
4. **추적 (Tracking)**:
   - 영상 프레임 간 움직이는 객체의 위치를 동일한 ID로 연속적으로 추적 (Multi-Object Tracking).
5. **행동 분석 (Pose / Action Recognition)**:
   - 인체 관절(Keypoints)을 추정하여 현재 취하고 있는 포즈나 동작(Standing, Spiking, Blocking 등)을 분석.

![Classification vs Detection vs Segmentation](images/03_cv_task_segmentation_cat_dog.jpg)

### 2.2 Classification vs Object Detection 데이터 요구사항

![Object Detection Concept](images/05_object_detection_concept_pets.jpg)

| 구분 | Classification (분류) | Object Detection (객체 검출) |
| :--- | :--- | :--- |
| **질문** | "이미지 안에 무엇이 있는가?" | "무엇이 어디에 있는가?" |
| **필요 학습 데이터** | ① 이미지, ② 라벨(Class Label) | ① 이미지, ② 라벨(Class Label), **③ 위치 정보 (Bounding Box 좌표)** |
| **출력 형태** | 단일 클래스 확률 분포 | 복수 개의 $(x, y, w, h, 	ext{Class}, 	ext{Confidence})$ |

---

## 3. 바운딩 박스(Bounding Box)와 데이터 표현 방식

### 3.1 Bounding Box 좌표 표현 구조
Bounding Box는 이미지 좌표계에서 관심 객체의 사각형 영역을 정의합니다.

![Bounding Box Concept](images/06_bounding_box_skateboard_concept.jpg)

주요 데이터 표현 포맷:
- **Center format**: $(x_c, y_c, 	ext{width}, 	ext{height})$
- **Corner format**: $(x_{\min}, y_{\min}, x_{\max}, y_{\max})$
- **JSON / XML 포맷 예시**:
```json
{
  "x": 47.5,
  "y": 171.4,
  "width": 109.1,
  "height": 67.4,
  "points": [[47.5, 171.4], [47.5, 238.8], [156.6, 238.8], [156.6, 171.4]],
  "center": [102.05, 205.1],
  "label": "SKATEBOARD"
}
```

### 3.2 수평 바운딩 박스(HBB) vs 지향 바운딩 박스(OBB)
- **HBB (Horizontal Bounding Box)**: 축에 평행한 사각형. 물체가 회전되어 있거나 대각선으로 밀집된 경우 불필요한 배경 및 인접 물체 영역이 포함됨.
- **OBB (Oriented Bounding Box)**: 회전 각도($	heta$)를 포함하여 회전된 물체도 타이트하게 감싸는 방식 (항공/위성 영상, 로봇 그리퍼 파지 각도 산출 시 필수).

![Oriented Bounding Box Types](images/07_oriented_bounding_box_obb_types.jpg)

- **$	heta$-based OBB**: $(cx, cy, w, h, 	heta)$
- **Point-based OBB**: $(x_1, y_1, x_2, y_2, x_3, y_3, x_4, y_4)$
- **$h$-based OBB**: $(x_1, y_1, x_2, y_2, h)$

---

## 4. 모델 성능 평가지표 (Evaluation Metrics)

### 4.1 오차 행렬 (Confusion Matrix)

![Confusion Matrix Grid](images/08_confusion_matrix_grid.jpg)

| 실제 \ 예측 | Positive (1) 예측 | Negative (0) 예측 |
| :---: | :---: | :---: |
| **Positive (1) 실제** | **TP** (True Positive: 양성을 양성으로 적중) | **FN** (False Negative: 양성을 음성으로 놓침, Type 2 Error) |
| **Negative (0) 실제** | **FP** (False Positive: 음성을 양성으로 오탐, Type 1 Error) | **TN** (True Negative: 음성을 음성으로 적중) |

#### 핵심 수식 정의
1. **정확도 (Accuracy)**: 전체 데이터 중 올바르게 분류한 비율
   $$	ext{Accuracy} = rac{TP + TN}{TP + FP + FN + TN}$$
2. **정밀도 (Precision)**: 모델이 양성이라고 예측한 것 중 실제 양성인 비율 (오탐 방지)
   $$	ext{Precision} = rac{TP}{TP + FP}$$
3. **재현율 (Recall / Sensitivity)**: 실제 양성 중 모델이 빠뜨리지 않고 검출한 비율 (누락 방지)
   $$	ext{Recall} = rac{TP}{TP + FN}$$
4. **F1-Score**: Precision과 Recall의 조화평균
   $$	ext{F1-Score} = 2 	imes rac{	ext{Precision} 	imes 	ext{Recall}}{	ext{Precision} + 	ext{Recall}}$$

### 4.2 ROC Curve 및 AUC

![ROC AUC Curves](images/09_roc_curve_detailed.png)

- **TPR (True Positive Rate, 재현율)**: $rac{TP}{TP + FN}$
- **FPR (False Positive Rate)**: $rac{FP}{FP + TN}$
- **AUC (Area Under the Curve)**: ROC 곡선 아래 면적 ($0.5 \sim 1.0$). $1.0$에 가까울수록 뛰어난 분류 성능을 의미.

### 4.3 Object Detection 특화 평가지표: Confidence, IoU, mAP

| 평가지표 | 의미 | 계산 기준 | 적용 목적 |
| :--- | :--- | :--- | :--- |
| **Confidence (신뢰도)** | 특정 영역 안에 객체가 존재하며 지정 클래스일 확률 ($0.0 \sim 1.0$) | $P(	ext{Object}) 	imes P(	ext{Class}|	ext{Object})$ | 예측 필터링 임계값 기준 |
| **IoU (Intersection over Union)** | 예측된 Bounding Box와 실제 Ground Truth 박스의 겹침 비율 | $rac{	ext{Area of Overlap}}{	ext{Area of Union}}$ | 박스 위치 정확도 채점 (보통 $IoU \ge 0.5$) |
| **mAP (mean Average Precision)** | 모든 클래스별 Precision-Recall 곡선의 하구 면적(AP) 평균 | $rac{1}{N}\sum_{i=1}^N 	ext{AP}_i$ | 객체 검출 모델의 종합 벤치마크 평가 |

![IoU Calculation Diagram](images/11_iou_calculation_diagram.jpg)
![IoU Visual Comparison](images/11_iou_poor_good_excellent.jpg)

---

## 5. Two-Stage vs One-Stage Detectors

![Two Stage vs One Stage Tree](images/12_one_stage_vs_two_stage_tree.jpg)

| 비교 항목 | Two-Stage Detector (e.g., Faster R-CNN) | One-Stage Detector (e.g., YOLO, SSD) |
| :--- | :--- | :--- |
| **처리 방식** | **1단계: 위치 제안(Proposal) $ightarrow$ 2단계: 분류 및 보정** | **이미지 전체를 단일 신경망에 통과시켜 위치+분류 동시 예측** |
| **대표 모델** | R-CNN, Fast R-CNN, Faster R-CNN, Mask R-CNN | YOLO 시리즈 (v1~v12), SSD, RetinaNet |
| **Stage 1** | RPN(Region Proposal Network)으로 수천 개의 후보 박스 생성 | Backbone 특징 맵을 균일한 Grid 셀로 분할 |
| **Stage 2** | RoI Pooling 후 FC Layer를 통해 클래스 분류 및 박스 회귀 | 각 Grid 셀별 Bounding Box + Class 확률 직관적 회귀 |
| **추론 속도** | 느림 ($5 \sim 15	ext{ FPS}$) | 매우 빠름 ($30 \sim 150+	ext{ FPS}$, 실시간 처리 가능) |
| **정확도** | 미세/소형 객체 탐지 정확도 우수 | 과거엔 낮았으나 최신 YOLO 버전은 Two-Stage 수준 도달 |
| **주요 용도** | 정밀 의료 영상 분석, 고해상도 위성 영상 판독 | **로봇 제어, 자율주행, 실시간 CCTV 보안, 드론** |

### 5.1 Faster R-CNN의 RPN 구조

![Faster R-CNN Architecture RPN](images/13_faster_rcnn_architecture_rpn.png)
![Faster R-CNN Flow Diagram](images/14_faster_rcnn_flow_diagram.jpg)

1. **Feature Extraction**: 입력 이미지를 백본(VGG, ResNet)에 통과시켜 Feature Map 추출.
2. **RPN (Region Proposal Network)**: Feature Map 상에서 $3	imes3$ 슬라이딩 윈도우와 Anchor Box(다양한 스케일/비율)를 활용해 객체 존재 여부($2k$) 및 위치 오프셋($4k$) 예측.
3. **RoI Pooling**: 크기가 서로 다른 후보 영역을 고정된 크기($7	imes7$)의 텐서로 변환.
4. **Classification & Regression**: FC Layer를 거쳐 최종 클래스 확률 및 정밀 BBox 출력.

---

## 6. YOLO (You Only Look Once) 아키텍처 및 발전사

### 6.1 YOLO의 기본 동작 원리

![YOLO Grid and Detection Flow](images/15_yolo_grid_and_detection_flow.jpg)

1. **그리드 분할**: 입력 이미지를 $S 	imes S$ 크기의 그리드 셀로 분할.
2. **동시 예측**: 각 그리드 셀은 $B$개의 Bounding Box 정보 $(x, y, w, h, 	ext{Confidence})$와 $C$개의 클래스 조건부 확률 $P(	ext{Class}_i | 	ext{Object})$를 동시에 예측.
3. **출력 텐서 구조**: $S 	imes S 	imes (5 	imes B + C)$

![YOLO Tensor Structure](images/16_yolo_tensor_structure.jpg)

### 6.2 YOLO 진화 타임라인 및 버전별 비교

![YOLO Evolution Timeline](images/17_yolo_evolution_timeline.png)

- **YOLOv1 (2016)**: One-stage 실시간 탐지 개념 최초 제시.
- **YOLOv2 / YOLO9000**: Anchor Box 도입, Darknet-19, 9000개 클래스 확장.
- **YOLOv3**: Darknet-53, FPN(Feature Pyramid Network) 도입으로 멀티 스케일/소형 객체 성능 개선.
- **YOLOv4 / YOLOv5**: CSPNet 백본, Mosaic 증강, PyTorch 기반의 높은 사용성 및 대중화.
- **YOLOv8**: Anchor-free 구조 전환, C2f 모듈, C2f-based Path Aggregation, Seg/Pose/OBB 통합 프레임워크 지원.
- **YOLO11 / YOLO12**: C3k2, SPPF, Area Attention 메커니즘을 통한 최적화된 FLOPS 대비 최고 mAP 및 추론 속도 달성.

![YOLOv8 Architecture](images/19_yolov8_architecture_detailed.jpg)

---

## 7. 음성 인식 (STT & Wakeup Word) 및 LangChain 응용

### 7.1 Wakeup Word Detection vs STT 비교

![Wakeup Trigger Waveform](images/21_audio_waveform_wakeup_trigger.png)

| 항목 | Wakeup Word 감지 | STT (Speech-to-Text) |
| :--- | :--- | :--- |
| **정의** | 특정 호출어("Hey Siri", "Hello Rokey")를 감지하는 경량 AI | 연속적인 사용자 발화 음성을 전체 텍스트로 변환하는 AI |
| **동작 상태** | 항상 마이크를 감시하며 저전력 백그라운드 대기 | Wakeup Word 감지 후 또는 명시적 트리거 시 작동 |
| **연산 자원** | 극도로 가벼움 (온디바이스 / MCU / TFLite 동작 가능) | 상대적으로 무거움 (GPU 서버 / 고성능 온디바이스) |
| **사용 목적** | STT 상시 구동으로 인한 자원 낭비 및 프라이버시 침해 방지 | 실제 명령 내용 분석 및 의도 파악 |

### 7.2 Wakeup Word 신경망 모델 구조

![Wakeup Word Neural Net Structure](images/20_wakeup_word_neural_network_structure.png)

- 마이크 오디오 $ightarrow$ Spectrogram/Mel-Vector 변환 $ightarrow$ `Flatten` $ightarrow$ `Linear + LayerNorm + ReLU` $ightarrow$ `Sigmoid` $ightarrow$ **Score Output ($0.0 \sim 1.0$)**
- $	ext{Score} > 	ext{Threshold}$ 인 경우 True 판정 후 STT 모듈 호출.

### 7.3 주요 STT 기술 및 Whisper 구조

![Speech to Text Concept](images/22_stt_voice_to_text_concept.png)
![Whisper Seq2Seq Architecture](images/23_whisper_seq2seq_architecture.jpg)

- **OpenAI Whisper**: 680,000시간 이상의 다국어/멀티태스크 오디오 데이터로 학습된 Transformer 기반 인코더-디코더 모델.
- Log-Mel Spectrogram을 입력받아 음성 인식(Transcription), 다국어 번역(Translation), 음성 감지(VAD) 등을 통합 처리.

---

## 8. 강화학습 (Reinforcement Learning) 기반 로봇 제어

### 8.1 강화학습 기본 루프 (Agent-Environment Loop)

![Reinforcement Learning Loop](images/24_reinforcement_learning_agent_env_loop.png)

- **에이전트 (Agent)**: 로봇 제어 정책(Policy $\pi$).
- **환경 (Environment)**: 로봇 작업대, 물리 법칙, 물체들.
- **상태 ($S_t$)**: RGB-D 카메라 관측값, 관절 각도, 그리퍼 상태.
- **행동 ($A_t$)**: 관절 목표 토크/속도, 목표 TCP(Tool Center Point) 좌표, 그리핑 on/off.
- **보상 ($R_{t+1}$)**: 성공적 파지(+30), 충돌 방지(-50), 목표 도달 거리 보너스.

### 8.2 DQN vs PPO 비교 및 로봇 적용 방안

| 알고리즘 | 특성 및 적합 작업 | 로봇 제어 적용 시나리오 |
| :--- | :--- | :--- |
| **DQN (Deep Q-Network)** | - 이산 행동 공간 (Discrete Actions)<br>- Q-Function 근사 기반 | **고수준 작업 계획 (Task Planning)**<br>- 조립 순서 결정, 파지 각도 인덱스 선택, 부품 배치 슬롯 선택 |
| **PPO (Proximal Policy Optimization)** | - 연속 행동 공간 (Continuous Actions)<br>- 정책 경사(Policy Gradient) 기반 안정적 학습 | **저수준 연속 모션 제어 (Motion Control)**<br>- 엔드이펙터 정밀 궤적 제어, 그리퍼 힘 제어(Force Control), 유연 조립 |

### 8.3 비전 AI + 음성 + 로봇 강화학습 결합 전략
1. **계층적 의사결정**:
   - 음성 인식(STT) 및 LLM이 작업 목표 키워드 도출 $ightarrow$ 비전 AI(YOLO)가 객체 3D 위치 산출.
2. **RL 환경 엔지니어링**:
   - DQN으로 장애물 회피를 위한 최적 파지 방향($Q_{	ext{ori}}$) 및 접근 방향($Q_{	ext{pos}}$) 결정.
   - PPO로 그리퍼의 접촉력(Gripping Force)과 미세 접근 높이를 부드럽게 제어하여 파손 방지.
3. **안전성 확보 (Safety Singularity Guard)**:
   - 관절 특이점(Singularity) 각도 진입 방지 마스킹 및 물리 충돌 페널티 적용.

---

## 📁 Git 리포지토리 파일 구성

```
.
├── README.md                                  # 본 메인 문서
└── images/                                    # 이미지 에셋 디렉토리
    ├── 01_robot_voice_command_scene.jpg       # 로봇 음성 명령 서비스 예시
    ├── 02_ros2_ai_system_architecture.png     # ROS 2 & AI 파이프라인 시퀀스 다이어그램
    ├── 03_cv_task_segmentation_cat_dog.jpg    # 분류/검출/분할 비교 이미지
    ├── 04_cv_core_tasks_overview.jpg          # 컴퓨터 비전 5대 태스크 다이어그램
    ├── 05_object_detection_concept_pets.jpg   # 객체 검출 개념 이미지
    ├── 06_bounding_box_skateboard_concept.jpg # 바운딩 박스 파라미터 구조
    ├── 07_oriented_bounding_box_obb_types.jpg # 회전 바운딩 박스(OBB) 표현법
    ├── 08_confusion_matrix_grid.jpg           # 오차 행렬(Confusion Matrix) 그리드
    ├── 09_roc_curve_detailed.png              # ROC 커브 상세
    ├── 10_confidence_traffic_detection.jpg    # 검출 신뢰도(Confidence) 예시
    ├── 11_iou_calculation_diagram.jpg         # IoU 수식 및 영역 다이어그램
    ├── 11_iou_poor_good_excellent.jpg         # IoU 일치도 단계별 비교
    ├── 12_one_stage_vs_two_stage_tree.jpg     # One-stage vs Two-stage 구조도
    ├── 13_faster_rcnn_architecture_rpn.png    # Faster R-CNN RPN 상세 아키텍처
    ├── 14_faster_rcnn_flow_diagram.jpg        # Faster R-CNN 처리 흐름
    ├── 15_yolo_grid_and_detection_flow.jpg    # YOLO 그리드 검출 흐름도
    ├── 16_yolo_tensor_structure.jpg           # YOLO 출력 텐서 구조
    ├── 17_yolo_evolution_timeline.png         # YOLO 버전별 진화 타임라인
    ├── 18_yolo_v1_architecture.png            # YOLO v1 네트워크 구조
    ├── 19_yolov8_architecture_detailed.jpg    # YOLOv8 상세 아키텍처 다이어그램
    ├── 20_wakeup_word_neural_network_structure.png # Wakeup Word 신경망 레이어
    ├── 21_audio_waveform_wakeup_trigger.png   # 음성 파형 트리거 감지
    ├── 22_stt_voice_to_text_concept.png       # STT 음성 변환 컨셉
    ├── 23_whisper_seq2seq_architecture.jpg    # Whisper Seq2Seq 아키텍처
    └── 24_reinforcement_learning_agent_env_loop.png # 강화학습 에이전트-환경 루프
```
