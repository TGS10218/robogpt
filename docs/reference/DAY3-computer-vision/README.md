# Computer Vision 및 Tracking Model 종합 가이드

본 문서는 Computer Vision의 기본 개념부터 주요 Task, 모델 계열(CNN, Transformer, YOLO), Foundation Model, Annotation 도구, Bounding Box 좌표 변환, 그리고 Tracking Model(Pose Estimation 및 Multi-Object Tracking)에 이르기까지 전체 강의 자료의 내용을 체계적으로 정리한 README 파일입니다.

---

## 목차
- [1. Computer Vision 개요](#1-computer-vision-개요)
- [2. Computer Vision 주요 Task 및 출력 비교](#2-computer-vision-주요-task-및-출력-비교)
- [3. Computer Vision 모델 계열 비교 (CNN vs Transformer vs YOLO)](#3-computer-vision-모델-계열-비교-cnn-vs-transformer-vs-yolo)
- [4. Computer Vision Task별 대표 모델 및 로봇 프로젝트 활용도](#4-computer-vision-task별-대표-모델-및-로봇-프로젝트-활용도)
- [5. CNN (Convolutional Neural Network) 대표 모델](#5-cnn-convolutional-neural-network-대표-모델)
- [6. Transformer 및 YOLO Model Family](#6-transformer-및-yolo-model-family)
- [7. Task 및 데이터 분류별 주요 Vision 모델](#7-task-및-데이터-분류별-주요-vision-모델)
- [8. Foundation Vision Models 및 프로젝트 적용](#8-foundation-vision-models-및-프로젝트-적용)
- [9. Vision Language & Vision Language Action Models (VLM / VLA)](#9-vision-language--vision-language-action-models-vlm--vla)
- [10. Ultralytics YOLO 모델 비교](#10-ultralytics-yolo-모델-비교)
- [11. Data Annotation 도구 비교](#11-data-annotation-도구-비교)
- [12. Bounding Box 포맷 및 YOLO 좌표 계산법](#12-bounding-box-포맷-및-yolo-좌표-계산법)
- [13. Segmentation 종류 및 시각적 예시](#13-segmentation-종류-및-시각적-예시)
- [14. Tracking Model: Body Pose Estimation Keypoints](#14-tracking-model-body-pose-estimation-keypoints)
- [15. Tracking Model: Hand Pose Estimation Keypoints](#15-tracking-model-hand-pose-estimation-keypoints)
- [16. Tracking Model: 다중 객체 추적 및 자세 추정 모델 비교 (YOLO-Pose / ByteTrack / DeepSORT)](#16-tracking-model-다중-객체-추적-및-자세-추정-모델-비교-yolo-pose--bytetrack--deepsort)

---

## 1. Computer Vision 개요

* **정의**: 이미지를 이해하고 분석하는 인공지능 분야
* **핵심 목표**: 시각적 데이터를 입력받아 의미 있는 정보(객체의 존재 여부, 위치, 영역, 동작, 3차원 구조 등)를 추출하고 해석하는 기술

---

## 2. Computer Vision 주요 Task 및 출력 비교

Computer Vision의 주요 Task는 분석 대상 객체의 수(Single vs Multiple) 및 출력 정보의 수준(클래스, Bounding Box, 픽셀 마스크 등)에 따라 분류됩니다.

| Task | 출력 | 위치 정보 | 픽셀 정보 | 설명 |
| :--- | :--- | :---: | :---: | :--- |
| **Classification** | Cat | X | X | "무엇인가?"만 판단 (이미지 전체에 대한 단일 클래스) |
| **Localization** | Cat + Box (1개) | O | X | "무엇이며 어느 위치에 존재하는가?" (단일 객체 대상) |
| **Object Detection** | 여러 Box | O | X | "여러 개의 객체가 각각 무엇이며 어느 위치에 있는가?" |
| **Semantic Segmentation** | 모든 픽셀 클래스 | O | O | "모든 픽셀이 어떤 클래스에 속하는가?" (동일 클래스는 하나로 취급) |
| **Instance Segmentation** | 객체별 픽셀 분리 | O | O | "모든 픽셀이 어떤 '개별 객체'에 속하는가?" (개체 구분) |

---

## 3. Computer Vision 모델 계열 비교 (CNN vs Transformer vs YOLO)

| 구분 | CNN 계열 | Transformer 계열 | YOLO 계열 |
| :--- | :--- | :--- | :--- |
| **개념** | Convolution을 이용하여 특징을 추출하는 신경망 | Attention을 이용하여 이미지 전체의 관계를 학습하는 신경망 | 실시간 Computer Vision을 위한 모델 패밀리 및 프레임워크 |
| **최초 등장** | 1998년 (LeNet), 2012년 이후 본격 발전 | 2020년 | 2016년 |
| **핵심 기술** | Convolution Filter | Self-Attention | CNN/Hybrid Backbone + Detection Head |
| **입력 처리** | 작은 영역(Local)을 순차적으로 분석 | 이미지를 Patch로 나누어 전체(Global)를 동시에 분석 | Task에 따라 이미지 전체를 입력받아 Detection, Segmentation 등 수행 |
| **장점** | 계산량이 적고 빠름, 적은 데이터에서도 성능 우수 | 전역 정보를 잘 학습, 대규모 데이터에서 매우 높은 성능 | 실시간 처리에 강하고 다양한 Vision Task를 하나의 프레임워크에서 지원 |
| **단점** | 멀리 떨어진 객체 간 관계를 학습하기 어려움 | 많은 데이터와 높은 연산 성능이 필요 | Framework이므로 내부 구조를 이해해야 함 |
| **대표 모델** | AlexNet, VGG, ResNet, EfficientNet | Vision Transformer (ViT), DETR, RT-DETR, SAM | YOLO, YOLO-seg, YOLO-pose, YOLO-OBB |
| **주로 사용하는 Task** | Classification, Detection Backbone, Segmentation | Classification, Detection, Segmentation, Foundation Models | Classification, Detection, Segmentation, Pose, Tracking |
| **실시간 처리** | ★☆☆☆☆ | ★★☆☆☆ | ★★★★★ |
| **정확도** | ★★★☆☆ | ★★★★★ | ★★★★☆ |
| **학습 데이터 요구량** | 적음 | 많음 | 중간 |
| **산업 활용** | 매우 높음 | 빠르게 증가 | 매우 높음 |

---

## 4. Computer Vision Task별 대표 모델 및 로봇 프로젝트 활용도

| Computer Vision Task | 목적 | 대표 모델 (역사적 포함) | 현재 실무에서 많이 사용하는 모델 | 로봇 프로젝트 활용도 |
| :--- | :--- | :--- | :--- | :---: |
| **Image Classification** | 이미지 전체를 하나의 클래스로 분류 | AlexNet, VGG, ResNet, EfficientNet, ViT | Vision Transformer (ViT), YOLO-cls | ★★★☆☆ |
| **Object Localization** | 객체 1개의 위치와 클래스를 예측 | OverFeat | Detection 모델에 통합되어 단독 사용 거의 없음 | ★☆☆☆☆ |
| **Object Detection** | 여러 객체의 위치와 클래스를 검출 | R-CNN, Fast R-CNN, Faster R-CNN, SSD, RetinaNet, YOLO, DETR | YOLO, RT-DETR, Grounding DINO | ★★★★★ |
| **Oriented Object Detection** | 회전된 객체의 위치와 각도를 검출 | Rotated R-CNN 계열, YOLO-OBB | YOLO-OBB | ★★★★☆ |
| **Semantic Segmentation** | 픽셀 단위로 클래스 분류 | FCN, SegNet, U-Net, DeepLab | DeepLab, Segment Anything Model (SAM) | ★★☆☆☆ |
| **Instance Segmentation** | 객체별 픽셀 마스크 생성 | Mask R-CNN, YOLACT | YOLO-seg, Segment Anything Model (SAM) | ★★★★★ |
| **Panoptic Segmentation** | Semantic + Instance Segmentation 통합 | Panoptic FPN, Mask2Former | Mask2Former, OneFormer | ★★☆☆☆ |
| **Pose Estimation** | 사람 또는 로봇의 관절 위치 추정 | OpenPose, AlphaPose, HRNet | YOLO-pose, MediaPipe | ★★☆☆☆ |
| **Object Tracking** | 영상에서 객체를 지속적으로 추적 | SORT, DeepSORT | ByteTrack, BoT-SORT | ★★★☆☆ |
| **OCR** | 이미지에서 문자 인식 | Tesseract OCR | PaddleOCR, TrOCR | ★★☆☆☆ |
| **Depth Estimation** | 깊이(거리) 추정 | Stereo Vision, Monocular Depth Estimation | Intel RealSense SDK 기반 깊이 추정 | ★★★★★ |
| **3D Vision** | 3차원 좌표 및 공간 인식 | PointNet, PointNet++ | Open3D, ORB-SLAM3 | ★★★★★ |
| **Foundation Vision Models** | 하나의 모델로 여러 Vision Task 수행 | Segment Anything Model (SAM), Grounding DINO | SAM, Grounding DINO, Florence-2 | ★★★★★ |
| **Image Generation** | 새로운 이미지 생성 | Stable Diffusion, DALL-E | FLUX.1, Stable Diffusion | ★☆☆☆☆ |

---

## 5. CNN (Convolutional Neural Network) 대표 모델

CNN 구조는 입력 이미지로부터 Convolution과 Pooling 레이어를 통해 **Feature Extraction**(특징 추출)을 수행한 후, Fully Connected Layer를 통해 **Classification**(분류)을 진행합니다.

| 대표 모델 | 주로 수행하는 Task | 주요 특징 |
| :--- | :--- | :--- |
| **AlexNet** | Image Classification | 최초의 Deep Learning 기반 이미지 분류 모델 |
| **VGG** | Image Classification | 단순한 $3 \times 3$ 커널 구조를 깊게 쌓은 CNN |
| **GoogLeNet** | Image Classification | 다양한 스케일의 특징을 추출하는 Inception Module 도입 |
| **DenseNet** | Image Classification | 이전 레이어의 특징 맵을 계속 연결하는 Dense Connection 적용 |
| **EfficientNet** | Image Classification | 모델의 폭, 깊이, 해상도를 균형있게 스케일링하여 성능 최적화 |
| **ResNet** | Classification, Detection Backbone | Skip Connection (Residual Connection)을 도입하여 그래디언트 소실 문제 해결 |
| **FCN** | Semantic Segmentation | Fully Connected Layer를 1x1 Convolution으로 대체한 최초의 FCN 기반 분할 모델 |
| **U-Net** | Semantic Segmentation | Contracting Path와 Expansive Path를 대칭 연결하여 의료 영상 등에서 우수한 성능 보임 |
| **SegNet** | Semantic Segmentation | Encoder-Decoder 구조 기반의 효율적인 세그멘테이션 |
| **DeepLab** | Semantic Segmentation | 수용 영역을 넓히는 Atrous Convolution (Dilated Conv) 및 CRFs 활용 |
| **Mask R-CNN** | Instance Segmentation | Faster R-CNN에 Mask Branch를 추가하여 Detection과 Mask 생성을 동시에 수행 |

---

## 6. Transformer 및 YOLO Model Family

### Transformer 기반 모델
* **Vision Transformer (ViT)**: NLP용 Transformer를 이미지에 적용하여 이미지를 Patch 단위로 분할 분석. Classification 담당.
* **DETR**: Transformer 기반의 end-to-end Object Detection 모델.
* **RT-DETR**: 실시간 처리가 가능하도록 성능과 속도를 최적화한 Transformer Detection 모델.
* **SegFormer**: Transformer 기반의 Semantic Segmentation 모델.
* **Mask2Former / OneFormer**: Universal / Panoptic Segmentation을 수행하는 단일 모델 프레임워크.
* **Segment Anything Model (SAM)**: 프롬프트 기반의 범용 Foundation Segmentation 모델.
* **Grounding DINO**: 텍스트 프롬프트를 입력받아 해당하는 객체를 검출하는 Open-Vocabulary Detection 모델.
* **Florence-2**: 다양한 시각적 작업을 통합적으로 수행하는 Vision Foundation Model.

### YOLO Model Family (Ultralytics Framework)
* **YOLO-cls**: Image Classification 전용 YOLO 패밀리
* **YOLO (Detection)**: 실시간 객체 탐지 (가장 널리 사용)
* **YOLO-seg**: Instance Segmentation (Bounding Box + Mask)
* **YOLO-pose**: Pose Estimation (사람 관절 및 키포인트 검출)
* **YOLO-OBB**: Oriented Object Detection (회전된 Bounding Box 검출)
* **YOLO + ByteTrack / BoT-SORT**: Detection과 Multi-Object Tracking 결합

---

## 7. Task 및 데이터 분류별 주요 Vision 모델

* **Recognition (인식)**:
  * Image Classification: YOLO-cls
  * Object Detection: YOLO
* **Pixel Level Vision (픽셀 단위 시각 인식)**:
  * Instance Segmentation: YOLO-seg
  * Oriented Object Detection: YOLO-obb
  * Semantic Segmentation: U-Net, DeepLab
* **Pose Estimation**:
  * Human Pose Keypoints: YOLO-pose
* **Video Process**:
  * Multi Object Tracking (추론 모드): YOLO-track, ByteTrack, BoT-SORT
* **3D Vision**:
  * Point Cloud 처리: Point Cloud 기반 알고리즘 및 3D 모델

---

## 8. Foundation Vision Models 및 프로젝트 적용

| 모델 | 개발사/기관 | 주요 기능 | 프로젝트 적용 방법 | Annotation 필요량 | 난이도 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Segment Anything Model (SAM)** | Meta | 어떤 객체든 프롬프트로 Segmentation | Grounding DINO + SAM 연동 자동 분할 | 거의 없음 | 쉬움 |
| **Grounding DINO** | IDEA | 텍스트 기반 객체 Detection | Roboflow Auto Annotation + YOLO 학습 | 적음 | 쉬움 |
| **Florence-2** | Microsoft | 다양한 Vision Task 통합 수행 | YOLO Pretrained + Fine-tuning 또는 단독 활용 | 50~100장 | 쉬움 |
| **PaliGemma** | Google | 이미지 + 언어 VLM | Florence-2/PaliGemma 기반 멀티모달 구축 | 거의 없음 | 중간 |
| **CLIP** | OpenAI | 이미지와 텍스트를 동일한 의미 공간에 임베딩 | Zero-shot 분류 및 검색 | 거의 없음 | 중간 |
| **OWL-ViT** | Google | Open Vocabulary Object Detection | 처음부터 YOLO 등 커스텀 학습 수행 | 500~1000장 | 어려움 |

---

## 9. Vision Language & Vision Language Action Models (VLM / VLA)

AI 모델은 다루는 모달리티 및 적용 목적에 따라 다음과 같이 발전하고 있습니다.

* **Large Language Models (LLM)**: GPT, Llama, Gemma, Qwen
* **Foundation Vision Models**: DINOv2, SAM, Grounding DINO, Florence-2, CLIP
* **Vision Language Models (VLM)**: GPT-4o, PaliGemma, Qwen2.5-VL, LLaVA, InternVL (시각 정보와 언어 정보를 함께 이해 및 생성)
* **Vision Language Action Models (VLA)**: RT-2, OpenVLA, GROOT, $\pi_0$, Octo (시각+언어 지시를 로봇/에이전트의 제어 행동(Action)으로 직접 매핑)

---

## 10. Ultralytics YOLO 모델 비교

| 기능 / 성능 지표 | YOLOv5 | YOLOv8 | YOLO11 | YOLO26 |
| :--- | :---: | :---: | :---: | :---: |
| **속도 (이미지 처리 시간)** | 1.06 ms | 0.99 ms | 1.5 ms | 1.7 ms |
| **정확도 (mAP50-95)** | 34.3% | 37.3% | 39.5% | 40.9% |
| **객체 탐지 (Object Detection)** | O | O | O | O |
| **이미지 분류 (Classification)** | O | O | O | O |
| **인스턴스 분할 (Instance Segmentation)** | O | O | O | O |
| **시맨틱 세그멘테이션 (Semantic Segmentation)** | - | O | - | - |
| **자세 추정 (Pose Estimation)** | - | O | O | O |
| **OBB 탐지 (Oriented Bounding Box)** | - | O | O | O |

---

## 11. Data Annotation 도구 비교

| 항목 | LabelImg | labelme | CVAT | Roboflow | MAKESENSE.AI | Label Studio |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **설치 형태** | 로컬 | 로컬 | 서버 필요 | 클라우드/웹 | 불필요 (웹) | 서버/클라우드 |
| **Bounding Box** | O | O | O | O | O | O |
| **Polygon** | X | O | O | O | O | O |
| **Segmentation** | X | O | O | O | O | O |
| **Keypoint** | X | O | O | O | O | O |
| **Video Annotation** | X | X | O | O | X | O |
| **협업 기능** | X | X | O | O | X | O |
| **Auto Labeling** | X | X | O | O | O | O |
| **YOLO 포맷 지원** | O | O | O | O | O | O |
| **난이도** | 매우 쉬움 | 쉬움 | 중급 | 중급 | 쉬움 | 매우 쉬움 |

---

## 12. Bounding Box 포맷 및 YOLO 좌표 계산법

### COCO (JSON) 포맷 vs YOLO (txt) 포맷

* **COCO (JSON)**:
  * 좌표 표현: `[x_min, y_min, width, height]` (절대 픽셀 단위)
  * 예시: `{"id": 1, "image_id": 1, "category_id": 1, "bbox": [50, 80, 150, 240], "area": 36000}`
* **YOLO (txt)**:
  * 좌표 표현: `[class_id] [x_center] [y_center] [width] [height]` (0~1 사이로 정규화된 값)
  * 예시: `0 0.208 0.500 0.250 0.600`

### YOLO 정규화 좌표 $\rightarrow$ 실제 Pixel 좌표 변환 예시

이미지 크기: $640 \times 480$ ($W = 640, H = 480$)  
YOLO 입력값: `x_center = 0.234375`, `y_center = 0.365234`, `width = 0.15625`, `height = 0.520833`

1. **중심 좌표 $\rightarrow$ 실제 Pixel 위치**:
   $$\text{x\_center\_pixel} = 0.234375 \times 640 = 150$$
   $$\text{y\_center\_pixel} = 0.365234 \times 480 \approx 175.31$$

2. **너비와 높이 $\rightarrow$ 실제 Pixel 크기**:
   $$\text{box\_width\_pixel} = 0.15625 \times 640 = 100$$
   $$\text{box\_height\_pixel} = 0.520833 \times 480 \approx 250$$

3. **좌상단 $(x_{\min}, y_{\min})$ 및 우하단 $(x_{\max}, y_{\max})$ 계산**:
   $$x_{\min} = \text{x\_center\_pixel} - \frac{\text{box\_width\_pixel}}{2} = 150 - 50 = 100$$
   $$x_{\max} = \text{x\_center\_pixel} + \frac{\text{box\_width\_pixel}}{2} = 150 + 50 = 200$$
   $$y_{\min} = \text{y\_center\_pixel} - \frac{\text{box\_height\_pixel}}{2} \approx 175.31 - 125 = 50.31$$
   $$y_{\max} = \text{y\_center\_pixel} + \frac{\text{box\_height\_pixel}}{2} \approx 175.31 + 125 = 300.31$$

   * **결과**: 좌상단 $(100, 50.31)$, 우하단 $(200, 300.31)$

---

## 13. Segmentation 종류 및 시각적 예시

* **Semantic Segmentation**:
  * 배경, 사람, 도로, 건물 등의 클래스를 픽셀 단위로 구분.
  * 동일한 클래스에 속하는 여러 개체(예: 여러 명의 사람)를 하나의 색상/클래스로 통합 레이블링.
* **Instance Segmentation**:
  * 클래스 구분뿐만 아니라 개별 개체(Person 1, Person 2, Sheep 1, Sheep 2 등)를 독립적으로 구분하여 마스킹.
* **Panoptic Segmentation**:
  * Background/Stuff 영역(도로, 풀밭, 하늘 등 - Semantic)과 Foreground/Thing 영역(사람, 동물, 차량 등 - Instance)을 결합하여 완벽한 시각적 분할 제공.

---

## 14. Tracking Model: Body Pose Estimation Keypoints

MediaPipe / YOLO-pose 등의 인체 자세 추정(Body Pose Estimation) 모델에서 활용되는 33개(0~32) 신체 Keypoint 인덱스는 다음과 같습니다.

```text
                  [0] Nose
             [1] L.Eye(Inner)   [4] R.Eye(Inner)
             [2] L.Eye          [5] R.Eye
             [3] L.Eye(Outer)   [6] R.Eye(Outer)
             [7] L.Ear          [8] R.Ear
             [9] Mouth(L)       [10] Mouth(R)

     [11] L.Shoulder -------------- [12] R.Shoulder
           |                              |
     [13] L.Elbow                   [14] R.Elbow
           |                              |
     [15] L.Wrist                   [16] R.Wrist
     /    |    \                    /    |    \
  [17]   [19]  [21]              [18]   [20]  [22]
 L.Pinky L.Index L.Thumb        R.Pinky R.Index R.Thumb

             [23] L.Hip ----------- [24] R.Hip
                   |                      |
             [25] L.Knee            [26] R.Knee
                   |                      |
             [27] L.Ankle           [28] R.Ankle
            /    |                 /    |
         [29]   [31]            [30]   [32]
        L.Heel L.FootIndex     R.Heel R.FootIndex
```

### 신체 Keypoint 번호별 세부 명칭 목록 (0 ~ 32)
* `0`: nose (코)
* `1`: left eye (inner) (왼쪽 눈 안쪽)
* `2`: left eye (왼쪽 눈)
* `3`: left eye (outer) (왼쪽 눈 바깥쪽)
* `4`: right eye (inner) (오른쪽 눈 안쪽)
* `5`: right eye (오른쪽 눈)
* `6`: right eye (outer) (오른쪽 눈 바깥쪽)
* `7`: left ear (왼쪽 귀)
* `8`: right ear (오른쪽 귀)
* `9`: mouth (left) (입술 왼쪽)
* `10`: mouth (right) (입술 오른쪽)
* `11`: left shoulder (왼쪽 어깨)
* `12`: right shoulder (오른쪽 어깨)
* `13`: left elbow (왼쪽 팔꿈치)
* `14`: right elbow (오른쪽 팔꿈치)
* `15`: left wrist (왼쪽 손목)
* `16`: right wrist (오른쪽 손목)
* `17`: left pinky (왼쪽 새끼손가락)
* `18`: right pinky (오른쪽 새끼손가락)
* `19`: left index (왼쪽 집게손가락)
* `20`: right index (오른쪽 집게손가락)
* `21`: left thumb (왼쪽 엄지손가락)
* `22`: right thumb (오른쪽 엄지손가락)
* `23`: left hip (왼쪽 고관절/골반)
* `24`: right hip (오른쪽 고관절/골반)
* `25`: left knee (왼쪽 무릎)
* `26`: right knee (오른쪽 무릎)
* `27`: left ankle (왼쪽 발목)
* `28`: right ankle (오른쪽 발목)
* `29`: left heel (왼쪽 뒤꿈치)
* `30`: right heel (오른쪽 뒤꿈치)
* `31`: left foot index (왼쪽 발가락 끝)
* `32`: right foot index (오른쪽 발가락 끝)

---

## 15. Tracking Model: Hand Pose Estimation Keypoints

손가락 자세 추정(Hand Tracking)을 위한 21개(0~20) Keypoint 구성은 다음과 같습니다.

```text
         [12] Middle Tip
            |
         [11] Middle DIP      [16] Ring Tip
            |                    |
         [10] Middle PIP      [15] Ring DIP      [20] Pinky Tip
            |                    |                  |
  [8] Index |                 [14] Ring PIP      [19] Pinky DIP
      Tip   |                    |                  |
     |   [9] Middle MCP       [13] Ring MCP      [18] Pinky PIP
  [7] DIP   |                    |                  |
     |      +---------+----------+               [17] Pinky MCP
  [6] PIP             |
     |             [5] Index MCP
  [4] Thumb Tip       |
     |                |
  [3] Thumb IP        |
     |                |
  [2] Thumb MCP       |
     |                |
  [1] Thumb CMC ------+
            \        /
             \      /
              [0] WRIST
```

### 손 Keypoint 번호별 세부 명칭 목록 (0 ~ 20)
* `0`: WRIST (손목)
* **엄지손가락 (Thumb)**:
  * `1`: THUMB_CMC
  * `2`: THUMB_MCP
  * `3`: THUMB_IP
  * `4`: THUMB_TIP
* **검지손가락 (Index Finger)**:
  * `5`: INDEX_FINGER_MCP
  * `6`: INDEX_FINGER_PIP
  * `7`: INDEX_FINGER_DIP
  * `8`: INDEX_FINGER_TIP
* **중지손가락 (Middle Finger)**:
  * `9`: MIDDLE_FINGER_MCP
  * `10`: MIDDLE_FINGER_PIP
  * `11`: MIDDLE_FINGER_DIP
  * `12`: MIDDLE_FINGER_TIP
* **약지손가락 (Ring Finger)**:
  * `13`: RING_FINGER_MCP
  * `14`: RING_FINGER_PIP
  * `15`: RING_FINGER_DIP
  * `16`: RING_FINGER_TIP
* **새끼손가락 (Pinky Finger)**:
  * `17`: PINKY_MCP
  * `18`: PINKY_PIP
  * `19`: PINKY_DIP
  * `20`: PINKY_TIP

---

## 16. Tracking Model: 다중 객체 추적 및 자세 추정 모델 비교 (YOLO-Pose / ByteTrack / DeepSORT)

동영상 시퀀스에서 객체를 추적(Multi-Object Tracking)하거나 관절을 인식하는 대표 모델 성능 및 기능 비교표입니다.

| 항목 | YOLO-Pose | ByteTrack | DeepSORT |
| :--- | :---: | :---: | :---: |
| **주요 목적** | 사람 및 자세 검출 (Pose) | 객체 추적 (Tracking) | 객체 추적 (Tracking) |
| **입력 데이터** | 이미지 / 비디오 프레임 | Bounding Box | Bounding Box + 이미지 |
| **출력 데이터** | Bounding Box + Keypoints | Tracking ID | Tracking ID |
| **사람 검출** | O | X (외부 Detector 필요) | X (외부 Detector 필요) |
| **객체 검출** | O | X | X |
| **Pose 추정** | O | X | X |
| **Keypoint 추정** | O | X | X |
| **ID 부여** | X | O | O |
| **다중 사람 추적** | X (단독) | O | O |
| **ReID (외형 특징 추출)** | X | X | O |
| **Kalman Filter 활용** | X | O | O |
| **Hungarian Matching** | X | O | O |
| **IoU Matching** | X | O | O (일부) |
| **Appearance Matching** | X | X | O |
| **처리 속도** | 매우 빠름 | 매우 빠름 | 중간 |
| **GPU 사용량** | 중간 | 매우 적음 | 다소 높음 |
| **CPU 사용량** | 중간 | 매우 적음 | 높음 |
| **구현 난이도** | 쉬움 | 매우 쉬움 | 쉬움 |
| **산업 적용도** | 매우 많음 | 매우 많음 | 많음 |
