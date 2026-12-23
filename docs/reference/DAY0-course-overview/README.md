# 🤖 [두산로보틱스] 지능형 로보틱스 엔지니어 양성과정
## AI(Computer Vision) 및 음성/언어 모델 기반 협동 로봇 작업 어시스턴트 구현 프로젝트

---

## 📑 목차 (Table of Contents)

- [Chapter 00. 프로젝트 개요 및 커리큘럼](#chapter-00-프로젝트-개요-및-커리큘럼)
  - [1. 과정 개요 및 목표](#1-과정-개요-및-목표)
  - [2. 10일차 수업 계획](#2-10일차-수업-계획)
  - [3. 핵심 구현 파이프라인 및 필요 기술](#3-핵심-구현-파이프라인-및-필요-기술)
- [Chapter 01. 하드웨어 환경 구성 및 통신 환경 구축](#chapter-01-하드웨어-환경-구성-및-통신-환경-구축)
  - [1. 시스템 네트워크 구성도 (System Configuration)](#1-시스템-네트워크-구성도-system-configuration)
  - [2. 개별 디바이스 동작 확인 및 점검 절차](#2-개별-디바이스-동작-확인-및-점검-절차)
  - [3. Doosan Robot & OnRobot RG2 I/O 제어 설정 (DIO)](#3-doosan-robot--onrobot-rg2-io-제어-설정-dio)
- [Chapter 02. RealSense Depth Camera & ROS 2 시각화 (RQt / RViz2)](#chapter-02-realsense-depth-camera--ros-2-시각화-rqt--rviz2)
  - [1. Intel RealSense D435i 센서 개요 및 내부 구조](#1-intel-realsense-d435i-센서-개요-및-내부-구조)
  - [2. 하드웨어 상세 스펙 (Specifications)](#2-하드웨어-상세-스펙-specifications)
  - [3. RealSense ROS 2 노드 실행](#3-realsense-ros-2-노드-실행)
  - [4. RQt 및 RViz 2 토픽/포인트클라우드 시각화](#4-rqt-및-rviz-2-토픽포인트클라우드-시각화)
- [Chapter 03. OnRobot RG2 그리퍼 제어 및 Modbus 통신](#chapter-03-onrobot-rg2-그리퍼-제어-및-modbus-통신)
  - [1. RG2 전기식 2-핑거 그리퍼 사양](#1-rg2-전기식-2-핑거-그리퍼-사양)
  - [2. Modbus 프로토콜 이론 및 패킷 구조](#2-modbus-프로토콜-이론-및-패킷-구조)
  - [3. Python Pymodbus 기반 그리퍼 제어 구현](#3-python-pymodbus-기반-그리퍼-제어-구현)
- [Chapter 04. Camera Hand-Eye Calibration (Eye-in-Hand)](#chapter-04-camera-hand-eye-calibration-eye-in-hand)
  - [1. 카메라 캘리브레이션 이론 (내부/외부 파라미터)](#1-카메라-캘리브레이션-이론-내부외부-파라미터)
  - [2. Eye-in-Hand 체인룰(Chain-Rule) 좌표 변환 수학적 모델](#2-eye-in-hand-체인룰chain-rule-좌표-변환-수학적-모델)
  - [3. 데이터 수집 절차 (직접 교시 및 이미지 취득)](#3-데이터-수집-절차-직접-교시-및-이미지-취득)
  - [4. Hand-Eye 캘리브레이션 알고리즘 실행](#4-hand-eye-캘리브레이션-알고리즘-실행)
  - [5. 변환 검증 (verify.py)](#5-변환-검증-verifypy)
- [Chapter 05. Vision AI 기반 Object Detection (Ultralytics YOLO / YOLO-World / YOLOE)](#chapter-05-vision-ai-기반-object-detection-ultralytics-yolo--yolo-world--yoloe)
  - [1. Ultralytics 플랫폼 및 YOLOv11 소개](#1-ultralytics-플랫폼-및-yolov11-소개)
  - [2. Ultralytics 환경 설정 및 추론(Inference) 실습](#2-ultralytics-환경-설정-및-추론inference-실습)
  - [3. Roboflow 기반 커스텀 데이터셋 수집·라벨링·증강](#3-roboflow-기반-커스텀-데이터셋-수집라벨링증강)
  - [4. YOLO 커스텀 모델 학습 및 평가](#4-yolo-커스텀-모델-학습-및-평가)
  - [5. Zero-Shot Open-Vocabulary Detection (YOLO-World)](#5-zero-shot-open-vocabulary-detection-yolo-world)
  - [6. 차세대 프롬프트 기반 검출 (YOLOE)](#6-차세대-프롬프트-기반-검출-yoloe)
- [Chapter 07. 음성/언어 모델 기반 지능형 음성 명령 시스템](#chapter-07-음성언어-모델-기반-지능형-음성-명령-시스템)
  - [1. Wakeup Word 감지 (TFLite 머신러닝 모델)](#1-wakeup-word-감지-tflite-머신러닝-모델)
  - [2. 음성-텍스트 변환 (STT: Speech-to-Text)](#2-음성-텍스트-변환-stt-speech-to-text)
  - [3. LLM (GPT-4o / LangChain) 기반 핵심 키워드 추출 (Keyword Extraction)](#3-llm-gpt-4o--langchain-기반-핵심-키워드-추출-keyword-extraction)
- [Chapter 06 & 08. 반자율 협동 로봇 Pick & Place 통합 구현](#chapter-06--08-반자율-협동-로봇-pick--place-통합-구현)

---

## Chapter 00. 프로젝트 개요 및 커리큘럼

### 1. 과정 개요 및 목표
본 과정은 두산 협동 로봇(Doosan Robotics), Intel RealSense 깊이 카메라, OnRobot 그리퍼 및 Vision AI(YOLO), Voice AI(STT, Wakeup Word), LLM(LangChain)을 결합하여 **사람의 자연어 음성 명령을 이해하고 지정된 물체를 시각적으로 인식하여 목표 위치로 반자율 픽 앤 플레이스(Pick and Place)를 수행하는 지능형 어시스턴트 로봇**을 구축하는 실전 엔지니어링 프로젝트입니다.

- **운영 환경:** Ubuntu 24.04 LTS (Noble Numbat), ROS 2 Jazzy Jalisco, Python 3.10+
- **핵심 파이프라인:** 
  $$	ext{음성 명령 입력} ightarrow 	ext{STT/LLM 의도 분석} ightarrow 	ext{RealSense 3D 비전 처리} ightarrow 	ext{YOLO 물체 탐지} ightarrow 	ext{Hand-Eye 변환} ightarrow 	ext{두산 로봇/그리퍼 제어}$$

---

### 2. 10일차 수업 계획

| 차시 | 주제 | 세부 내용 | 주요 챕터 |
| :--- | :--- | :--- | :--- |
| **1일차** | RGBD Camera 로봇 통신환경 구축 - 1 | RealSense 패키지 설치, Camera Topic 확인, PointCloud with RQt & RViz2, OnRobot RG2 그리퍼 제어와 Modbus TCP/IP 통신 | 01, 02, 03 |
| **2일차** | RGBD Camera 로봇 통신환경 구축 - 2 | Depth Camera Calibration 이론, Checkerboard & Eye-in-Hand Calibration, 3차원 좌표계 변환 행렬 추정 | 04 |
| **3일차** | Vision AI 모델 기반 로봇 서비스 구축 - 1 | 딥러닝 기반 객체 탐지 기초 (YOLOv11, Ultralytics 설정, Roboflow 데이터셋 수집 및 라벨링, 모델 학습/추론) | 05 |
| **4일차** | Vision AI 모델 기반 로봇 서비스 구축 - 2 | Doosan ROS 2 & DRL 기반 제어 서비스 구축, Object Detection 연동 Pick and Place 기초 | 06 |
| **5일차** | Vision AI 모델 기반 로봇 서비스 구축 - 3 | Object Detection $ightarrow$ Text 입력 기반 Pick and Place 구현 및 예외 처리 | 06 |
| **6일차** | 음성/언어 모델 기반 로봇 서비스 구축 - 1 | Wakeup Word 감지 모델(TFLite), Voice Recognition API (STT: Speech To Text), 키워드 파싱 기초 | 07 |
| **7일차** | 음성/언어 모델 기반 로봇 서비스 구축 - 2 | LLM(GPT-4o) 소개 및 프롬프트 엔지니어링, LangChain 기반 ROS 2 Node 생성 및 구조화 메시지 발행 | 08 |
| **8일차** | AI기반 협동 로봇 작업 어시스턴트 구현 - 1 | 음성인식 + 객체인식 + 로봇제어 단위 모듈 통합 파이프라인 완성 | 전체 모듈 |
| **9일차** | AI기반 협동 로봇 작업 어시스턴트 구현 - 2 | 실제 작업 시나리오 기반 시스템 예외처리, 팀 프로젝트 개발 실습 및 적용 | 전체 모듈 |
| **10일차**| AI기반 협동 로봇 작업 어시스턴트 구현 - 3 | 팀 프로젝트 시연 및 평가, 결과물 피드백 및 코드 패키징 정리 | 프로젝트 산출물 |

---

### 3. 핵심 구현 파이프라인 및 필요 기술

- **Object Detection (YOLOv11, YOLO-World, YOLOE):** 카메라 영상 내 사용자가 요청한 도구/물품의 2D 바운딩 박스 및 픽셀 좌표 검출
- **Wakeup Word:** 음성 비서 상시 대기 모드 활성화 트리거 (예: "Hello Rokey", "시리야")
- **STT (Speech-to-Text):** 사용자의 음성 발화를 텍스트로 고정밀 변환 (Whisper API 등)
- **LangChain & LLM:** 자연어 문장에서 대상 물체(Target Object)와 목적지(Destination)를 유추 및 정형 데이터(`JSON`/`List`)로 파싱
- **Eye-in-Hand Transformation:** 카메라 좌표계 $(x_c, y_c, z_c)$를 로봇 베이스 기준 좌표계 $(x_b, y_b, z_b)$로 변환

---

## Chapter 01. 하드웨어 환경 구성 및 통신 환경 구축

### 1. 시스템 네트워크 구성도 (System Configuration)

전체 시스템은 유선 이더넷(Wired LAN)과 무선 네트워크(Wi-Fi AP)가 분리 또는 브릿지된 토폴로지로 구성됩니다.

![System Configuration](images/01_system_configuration.jpg)

#### 🌐 IP 대역 할당 및 역할
- **두산 협동 로봇 제어기 (Controller):** `192.168.1.100` (Wired TCP/IP, Port 12345)
- **OnRobot Compute Box (Tool Changer):** `192.168.1.1` (Modbus TCP/IP, Port 502)
- **ROS 2 메인 워크스테이션 PC (Rokey):** 
  - 유선(Wired): `192.168.1.55` (로봇 제어기 및 그리퍼 직접 연결)
  - 무선(Wireless): `172.68.10.xxx` (외부 인터넷, 모델 다운로드, API 통신)
  - 보조 PC (DART Studio/Platform Windows): `192.168.1.60` (SSH/모니터링)
- **Intel RealSense D435i Camera:** USB 3.1 Gen1 Type-C 직결
- **마이크로폰 (USB Microphone):** 로컬 오디오 입력

---

### 2. 개별 디바이스 동작 확인 및 점검 절차

![Device Check Flow](images/02_device_check_flow.jpg)

실습 시작 전 각 장비의 물리적 연결 및 네트워크 통신을 아래 순서로 반드시 점검합니다:

```bash
# 1. 두산 협동 로봇 핑 테스트
ping 192.168.1.100

# 2. OnRobot RG2 그리퍼 툴체인저 핑 테스트
ping 192.168.1.1

# 3. RealSense 카메라 USB 연결 확인
lsusb | grep Intel
v4l2-ctl --list-devices

# 4. 마이크로폰 입력 테스트
python3 ~/Tutorial/VoiceProcessing/mic_test.py
```

---

### 3. Doosan Robot & OnRobot RG2 I/O 제어 설정 (DIO)

OnRobot 그리퍼와 두산 로봇 간의 디지털 입출력(DIO) 배선 및 OnRobot WebLogic 설정을 통해 물리 신호를 연동할 수 있습니다.

![RG2 Wiring](images/03_rg2_gripper_controller_wiring.jpg)
![Doosan DIO Wiring](images/04_doosan_dio_wiring.jpg)

#### OnRobot WebLogic™ 프로그램 설정
Web GUI(`http://192.168.1.1`)를 통해 디지털 입력 신호 조합에 따른 그리퍼 폭(Width) 및 악력(Force)을 사전 매핑합니다.

![OnRobot WebLogic Config](images/05_onrobot_weblogic_dio_config.png)

- **Grip 명령:** `IN[0]=1, IN[1]=0` $ightarrow$ Width 0mm (10N/40N 악력)
- **Release 명령:** `IN[0]=0, IN[1]=1` $ightarrow$ Width 110mm (완전 오픈)

---

## Chapter 02. RealSense Depth Camera & ROS 2 시각화 (RQt / RViz2)

### 1. Intel RealSense D435i 센서 개요 및 내부 구조

RealSense D435i는 적외선 스테레오 카메라와 RGB 센서, IMU가 통합된 대표적인 RGB-D 센서입니다.

![RealSense Hardware Exploded View](images/06_realsense_d435i_structure.jpg)
![RealSense Depth Sensor Block Diagram](images/07_realsense_depth_sensor_block_diagram.jpg)
![RealSense Dimensions](images/08_realsense_fov_dimensions.jpg)

- **Depth Sensor (IR Stereo Pair):** 두 개의 적외선 이미저(Left/Right Imager) 간의 시차(Disparity)를 계산하여 거리를 추출
- **IR Projector:** 무늬가 없는 표면(단색 벽, 유리 등)에 보이지 않는 구조화 적외선 패턴을 투사하여 스테레오 매칭 정밀도 향상
- **Color Camera:** Full HD RGB 이미지 취득 및 Depth 맵과의 정렬(Align)을 통한 3D Colored Point Cloud 생성

---

### 2. 하드웨어 상세 스펙 (Specifications)

| 항목 (Specification) | 사양 (Values) |
| :--- | :--- |
| **사용 환경 (Environment)** | 실내 / 실외 (Indoor / Outdoor) |
| **이미지 센서 기술** | Global Shutter (Depth) / Rolling Shutter (RGB) |
| **권장 측정 거리 (Ideal Range)** | $0.3\,	ext{m} \sim 3\,	ext{m}$ (최소 측정거리 약 $28\,	ext{cm}$) |
| **깊이 정확도 (Depth Accuracy)** | $< 2\%$ at $2\,	ext{m}$ |
| **Depth FOV (가로 $	imes$ 세로)** | $87^\circ 	imes 58^\circ$ |
| **Depth 해상도 및 FPS** | 최대 $1280 	imes 720$, 최대 90 fps |
| **RGB 센서 해상도 및 FOV** | $1920 	imes 1080$ (2 MP), $69^\circ 	imes 42^\circ$, 30 fps |
| **프로세서 칩셋** | Intel RealSense Vision Processor D4 + D430 Module |
| **인터페이스 / 크기** | USB-C 3.1 Gen1 / $90\,	ext{mm} 	imes 25\,	ext{mm} 	imes 25\,	ext{mm}$ |

---

### 3. RealSense ROS 2 노드 실행

`.bashrc`에 등록된 `realsense` 별칭(alias) 또는 직접 명령어를 통해 컬러/깊이 동기화 및 포인트클라우드를 활성화하여 실행합니다.

```bash
# realsense 별칭 실행
realsense
```

**실제 구동 파라미터 구성:**
```bash
ros2 run realsense2_camera realsense2_camera_node --ros-args   -r __ns:=/ -r __node:=camera   -p enable_color:=true   -p enable_depth:=true   -p depth_module.depth_profile:=848x480x30   -p rgb_camera.color_profile:=1280x720x30   -p align_depth.enable:=true   -p enable_rgbd:=true   -p enable_sync:=true   -p pointcloud.enable:=true   -p pointcloud.stream_filter:=2   -p enable_accel:=false   -p enable_gyro:=false   -p initial_reset:=true
```

---

### 4. RQt 및 RViz 2 토픽/포인트클라우드 시각화

#### 1) RQt를 이용한 2D 영상 확인
```bash
rqt
```
- **메뉴 경로:** `Plugins` $ightarrow$ `Visualization` $ightarrow$ `Image View`
- **Color Topic:** `/camera/camera/color/image_raw`
- **Depth Topic:** `/camera/camera/depth/image_rect_raw`

![RQt Image View](images/09_rqt_image_view_gui.jpg)
![RQt Color Stream](images/10_rqt_color_stream_sample.jpg)
![RQt Depth Stream](images/11_rqt_depth_stream_sample.png)

#### 2) RViz 2를 이용한 3D Point Cloud 확인
```bash
rviz2
```
- 좌측 하단 `Add` $ightarrow$ `By topic` 탭 이동
- `/camera/camera/depth/color/points` $ightarrow$ `PointCloud2` 선택 후 추가
- `Global Options`의 `Fixed Frame`을 `camera_depth_frame`으로 변경

![RViz2 PointCloud Topic](images/12_rviz2_pointcloud_topic_selection.png)
![RViz2 Fixed Frame](images/13_rviz2_fixed_frame_config.png)
![RViz2 3D PointCloud](images/14_rviz2_pointcloud_3d_view.jpg)

---

## Chapter 03. OnRobot RG2 그리퍼 제어 및 Modbus 통신

### 1. RG2 전기식 2-핑거 그리퍼 사양
- **Force-Fit 가반하중 (Payload):** $2.0\,	ext{kg}$
- **Form-Fit 가반하중 (Payload):** $5.0\,	ext{kg}$
- **스트로크 범위 (Total Stroke):** $0 \sim 110\,	ext{mm}$ (조정 분해능 $0.1\,	ext{mm}$)
- **파지력 (Gripping Force):** $3 \sim 40\,	ext{N}$

---

### 2. Modbus 프로토콜 이론 및 패킷 구조

Modbus는 산업용 자동화 기기 간 마스터-슬레이브(Master-Slave / Client-Server) 구조로 데이터를 주고받는 표준 통신 규약입니다.

![Modbus Industrial Architecture](images/16_modbus_industrial_network_architecture.jpg)
![Modbus Network Master Slave](images/18_modbus_master_slave_network.jpg)
![Modbus Packet Structure](images/17_modbus_packet_structure.jpg)

#### 📊 Modbus 통신 방식 비교
| 항목 | Modbus RTU | Modbus ASCII | Modbus TCP/IP |
| :--- | :--- | :--- | :--- |
| **물리 계층** | Serial (RS-232, RS-485) | Serial (RS-232, RS-485) | Ethernet (TCP/IP) |
| **프레임 형식**| Binary | ASCII Text | TCP/IP Packet (MBAP Header 포함) |
| **전송 속도** | 빠름 ($9600 \sim 115200\,	ext{bps}$) | 느림 | 매우 빠름 ($100\,	ext{Mbps} \sim 1\,	ext{Gbps}$) |
| **에러 검증** | CRC (Cyclic Redundancy) | LRC (Longitudinal) | TCP 패킷 체크섬 자체 검증 |
| **적용 환경** | 공장 센서, 인버터 제어 | 디버깅, 초기 개발 | SCADA, 로봇 툴체인저, 통합 제어기 |

---

### 3. Python Pymodbus 기반 그리퍼 제어 구현

워크스페이스 내 `onrobot.py` 모듈과 `modbus.ipynb` 예제를 통해 그리퍼를 직접 제어합니다.

![Corecode VS Code Directory](images/15_corecode_directory_vscode.png)

```python
# pymodbus 모듈 및 드라이버 불러오기
import time
from onrobot import RG

# 접속 설정
GRIPPER_NAME = "rg2"
TOOLCHARGER_IP = "192.168.1.1"
TOOLCHARGER_PORT = "502"

# 그리퍼 인스턴스 생성
gripper = RG(GRIPPER_NAME, TOOLCHARGER_IP, TOOLCHARGER_PORT)

# 1. 그리퍼 폭 설정 제어 (단위: 1/10 mm -> 500 = 50.0mm)
gripper.move_gripper(500)

# 2. 그리퍼 닫기 (Close)
gripper.close_gripper()

# 3. 그리퍼 열기 (Open)
gripper.open_gripper()

# 4. 그리퍼 상태 확인 및 동작 완료 대기
while gripper.get_status()[0]: # 0번 비트: Busy flag
    time.sleep(0.2)
```

#### 📋 RG2 상태 비트 (Status Flag) 매핑 테이블
| 비트 번호 | 상태 플래그 (Flag Name) | 설명 |
| :---: | :--- | :--- |
| **0** | **Busy** | `1`: 동작 중 (모터 가동 중), `0`: 대기 중 (명령 수신 가능) |
| **1** | **Grip Detected** | `1`: 물체 파지 감지됨, `0`: 미감지 |
| **2** | **S1 Pushed** | `1`: 안전 스위치 1 눌림 |
| **3** | **S1 Triggered** | `1`: 안전 회로 1 활성화 (재부팅 필요) |
| **4** | **S2 Pushed** | `1`: 안전 스위치 2 눌림 |
| **5** | **S2 Triggered** | `1`: 안전 회로 2 활성화 (재부팅 필요) |
| **6** | **Safety Error** | `1`: 전원 투입 시 비정상 안전 상태 |

> ⚠️ **주의사항 (Troubleshooting):** `pymodbus` 라이브러리가 3.x 버전인 경우 호환성 문제가 발생할 수 있으므로 `pip3 install pymodbus==2.5.3` 버전을 권장합니다.

---

## Chapter 04. Camera Hand-Eye Calibration (Eye-in-Hand)

### 1. 카메라 캘리브레이션 이론 (내부/외부 파라미터)

![Checkerboard Calibration](images/19_checkerboard_camera_calibration.jpg)

- **내부 파라미터 (Intrinsic Parameters $K$):** 초점거리 $(f_x, f_y)$, 주점 $(c_x, c_y)$, 렌즈 왜곡 계수 $(k_1, k_2, p_1, p_2)$
- **외부 파라미터 (Extrinsic Parameters $[R|t]$):** 카메라와 외부 기준 좌표계 간의 3차원 위치 및 회전 관계

![Coordinate Frames](images/20_camera_extrinsic_intrinsic_frames.jpg)

---

### 2. Eye-in-Hand 체인룰(Chain-Rule) 좌표 변환 수학적 모델

로봇 팔의 엔드이펙터(Flange/Gripper)에 카메라를 장착하는 **Eye-in-Hand** 방식에서는 아래의 체인룰 변환 방정식을 구성합니다.

![Eye-in-Hand Transformation Graph](images/22_eye_in_hand_transform_graph.jpg)
![Eye-in-Hand vs Eye-to-Hand Comparison](images/23_eye_in_hand_vs_eye_to_hand.jpg)

$$T_{	ext{base}}^{	ext{target}} = T_{	ext{base}}^{	ext{gripper}} \cdot T_{	ext{gripper}}^{	ext{camera}} \cdot T_{	ext{camera}}^{	ext{target}}$$

- $T_{	ext{base}}^{	ext{gripper}}$: 로봇 순기구학(Forward Kinematics)으로 얻는 알고 있는 베이스 $ightarrow$ 그리퍼 변환
- $T_{	ext{camera}}^{	ext{target}}$: 카메라 영상의 체커보드 코너 검출(PnP)로 얻는 알고 있는 변환
- $T_{	ext{gripper}}^{	ext{camera}}$: **우리가 구하고자 하는 불변의 외부 파라미터 (Extrinsics)**
- $T_{	ext{base}}^{	ext{target}}$: 체커보드가 책상에 고정되어 있으므로 로봇 팔의 모든 자세 $i, j$에 대해 항상 일정한 상수 행렬

이를 통해 다수의 자세 $(N \ge 20)$에서 취득한 행렬 쌍을 통해 $A X = X B$ 형태의 Hand-Eye 방정식을 풀이합니다.

---

### 3. 데이터 수집 절차 (직접 교시 및 이미지 취득)

1. [Checkerboard A4 PDF](https://raw.githubusercontent.com/MarkHedleyJones/markhedleyjones.github.io/master/media/calibration-checkerboard-collection/Checkerboard-A4-25mm-10x7.pdf) 출력 후 작업 테이블에 완전 고정
2. 두산 로봇 Bringup 실행:
   ```bash
   cd ~/cobot_ws
   source install/setup.bash
   ros2 launch dsr_bringup2 dsr_bringup2_rviz.launch.py mode:=real host:=192.168.1.100 port:=12345 model:=m0609
   ```
3. 로봇 모드를 **직접 교시 모드 (Manual Teaching Mode)** 로 변경 (LED가 파란색으로 점등):
   ```bash
   ros2 service call /dsr01/system/set_robot_mode dsr_msgs2/srv/SetRobotMode "robot_mode: 0"
   ```
4. 데이터 수집 스크립트 실행:
   ```bash
   cd ~/cobot_ws/src/Tutorial/Calibration_Tutorial
   export PYTHONPATH=$PYTHONPATH:~/cobot_ws/install/dsr_common2/lib/dsr_common2/imp
   python3 data_recording.py
   ```
   - 영상 창에서 체커보드가 잘 보일 때 `q` 키를 눌러 현재 로봇 TCP 포즈와 컬러 이미지를 저장 (최소 20장 이상 다양한 각도/높이에서 취득)

![Data JSON Sample](images/24_calibrate_data_json_structure.jpg)

---

### 4. Hand-Eye 캘리브레이션 알고리즘 실행

OpenCV의 `cv2.calibrateHandEye`를 사용하여 변환 행렬을 추정하고 `.npy` 파일로 저장합니다.

```python
import cv2
import json
import numpy as np
from scipy.spatial.transform import Rotation

# 캘리브레이션 데이터 로드
with open("data/calibrate_data.json") as f:
    data = json.load(f)

# 체커보드 파라미터 (내부 코너 개수 7x10 or 8x6, 격자 크기 25mm)
checkerboard_size = (8, 6)
square_size = 25.0

# Hand-Eye 알고리즘 실행 (Tsai, Park, Daniilidis 등 비교 가능)
R_cam2gripper, t_cam2gripper = cv2.calibrateHandEye(
    R_gripper2base_list,
    t_gripper2base_list,
    R_checker2camera_list,
    t_checker2camera_list,
    method=cv2.CALIB_HAND_EYE_PARK
)

# 4x4 동차 변환 행렬 생성 및 저장
T_gripper2camera = np.eye(4)
T_gripper2camera[:3, :3] = R_cam2gripper
T_gripper2camera[:3, 3] = t_cam2gripper.flatten()
np.save("T_gripper2camera.npy", T_gripper2camera)
print("Saved T_gripper2camera.npy successfully.")
```

---

### 5. 변환 검증 (verify.py)

```bash
# 로봇 및 RealSense 실행 상태에서
python3 verify.py
```
카메라로 인식한 3D 물체 좌표가 로봇 베이스 기준 실제 물리 좌표와 일치하여 로봇 엔드이펙터가 해당 좌표 상공으로 정확하게 이동하는지 확인합니다.

![Doosan Robot Verification](images/25_doosan_robot_controller.jpg)

---

## Chapter 05. Vision AI 기반 Object Detection (Ultralytics YOLO / YOLO-World / YOLOE)

### 1. Ultralytics 플랫폼 및 YOLOv11 소개

Ultralytics는 YOLOv5부터 최신 YOLOv11까지 최첨단 컴퓨터 비전 모델을 쉽게 학습, 검증, 추론할 수 있는 프레임워크를 제공합니다.

![Ultralytics Roadmap](images/27_ultralytics_yolo_timeline.jpg)
![YOLO11 Performance Comparison](images/33_ultralytics_yolo11_performance_chart.png)

---

### 2. Ultralytics 환경 설정 및 추론(Inference) 실습

```bash
# 경로 환경 변수 등록
echo 'export PATH=$PATH:~/.local/bin' >> ~/.bashrc
source ~/.bashrc

# 1. 샘플 이미지 사전학습 모델 테스트
yolo detect predict model=yolo11n.pt source='https://ultralytics.com/images/bus.jpg'

# 2. 실시간 웹캠/RealSense 추론
yolo detect predict model=yolo11n.pt source=0 show=True
```

![YOLO Bus Prediction](images/28_yolo_predict_bus_sample.jpg)

---

### 3. Roboflow 기반 커스텀 데이터셋 수집·라벨링·증강

1. **Roboflow Universe 검색:** [https://universe.roboflow.com/](https://universe.roboflow.com/)에서 도구(`tools`), 과일(`fruits`) 등 데이터셋 탐색 및 다운로드
   
   ![Roboflow Universe](images/35_roboflow_universe_search.jpg)
   ![Roboflow Dataset Select](images/36_roboflow_dataset_selection.jpg)

2. **커스텀 데이터셋 생성 워크플로우:**
   - Workspace 생성 및 팀원 초대 (`Label With My Team`)
   - Bounding Box Tool을 이용한 라벨링 (`cup`, `hammer`, `screwdriver`, `wrench`, `apple`, `banana` 등)
   - 전처리(Preprocessing): Auto-Orient, Resize ($640 	imes 640$)
   - 데이터 증강(Augmentation): Flip, Rotation, Crop, Saturation, Noise

![Roboflow Create Project](images/41_roboflow_create_project.jpg)
![Roboflow Annotation Tool](images/44_roboflow_annotation_tool.png)
![Roboflow Augmentation Types](images/47_roboflow_image_level_augmentation.jpg)

3. **데이터셋 터미널 다운로드:**
   ```bash
   curl -L "https://universe.roboflow.com/ds/YOUR_DATASET_KEY" > roboflow.zip; unzip roboflow.zip; rm roboflow.zip
   ```

---

### 4. YOLO 커스텀 모델 학습 및 평가

```python
from ultralytics import YOLO
import os

# 1. 사전 학습 모델 로드
model = YOLO("yolo11n.pt")

# 2. 커스텀 데이터셋 학습 실행
results = model.train(
    data="data.yaml", 
    epochs=100, 
    imgsz=640,
    batch=16,
    name="custom_tool_detector"
)

# 3. 최적 가중치(best.pt) 확인
# 저장 경로: runs/detect/custom_tool_detector/weights/best.pt
```

![VSCode Training Code](images/29_vscode_tools_dataset_yolo_training.png)
![Training Epoch Progress](images/30_vscode_fruits_training_epoch_metrics.png)
![Realtime Fruit Prediction](images/31_yolo_predict_fruits_realtime.png)
![Realtime Tool Prediction](images/32_yolo_predict_tools_realtime.png)

---

### 5. Zero-Shot Open-Vocabulary Detection (YOLO-World)

새로운 클래스를 재학습(Re-training)하지 않고, 텍스트 프롬프트만으로 임의의 객체를 실시간 감지하는 Open-Vocabulary 모델입니다.

| 구분 | 기존 YOLO | YOLO-World |
| :--- | :--- | :--- |
| **탐지 대상** | 고정된 학습 클래스 | 자연어 텍스트로 정의된 모든 객체 |
| **학습 필요 여부**| 새로운 객체마다 필수 학습 | **불필요 (Zero-Shot)** |
| **입력 형태** | 이미지 / 영상 | **이미지 + 텍스트 어휘 (Text Vocabulary)** |
| **유연성** | 한정적 | 무한한 확장성 |

```python
from ultralytics import YOLOWorld

# 사전 학습된 YOLO-World 모델 로드
model = YOLOWorld("yolov8m-worldv2.pt")

# 탐지하고자 하는 클래스 목록을 실시간 동적 지정
model.set_classes(["lemon", "watermelon", "pineapple", "orange", "peach", "banana"])
model.save("yoloworld_custom.pt")

# 추론 실행
results = model.predict(source='camera_frame.jpg', show=True)
```

![YOLO World Inference](images/48_yolo_world_zero_shot_prediction.jpg)
![YOLO World Custom Classes](images/49_yolo_world_classes_custom_inference.jpg)

---

### 6. 차세대 프롬프트 기반 검출 (YOLOE)

- **프롬프트 프리 모델 (`yoloe-11m-seg-pf.pt`):** 별도 프롬프트 입력 없이 자체 내장된 대규모 어휘로 이미지 내 모든 객체를 자동 분할/검출
- **프롬프트 기반 모델 (`yoloe-11m-seg.pt`):** 사용자가 명시적으로 전달한 클래스 프롬프트(예: `['apple', 'banana']`)만 선별 검출

![YOLOE Prompt Free](images/50_yoloe_prompt_free_segmentation.jpg)
![YOLOE Prompt Based](images/51_yoloe_prompt_based_inference.jpg)

---

## Chapter 07. 음성/언어 모델 기반 지능형 음성 명령 시스템

### 1. Wakeup Word 감지 (TFLite 머신러닝 모델)

기기가 대화 입력 상태로 진입하도록 경량 딥러닝 모델(`hello_rokey_8332_32.tflite`)을 활용해 특정 시동어("Hello Rokey")를 실시간 감지합니다.

```bash
cd ~/Tutorial/VoiceProcessing
python3 mic_test.py      # 마이크 오디오 파형 정상 입력 확인
python3 wakeup_word.py   # Wakeup word 실시간 감지 테스트
```

![Audio Waveform](images/26_audio_waveform_mic_test.png)

```text
INFO: Created TensorFlow Lite XNNPACK delegate for CPU.
confidence: 0.00092
confidence: 0.99286
Wakeword detected! -> "Hello Rokey" 감지 성공
```

---

### 2. 음성-텍스트 변환 (STT: Speech-to-Text)

`.env` 파일에 OpenAI API Key를 등록한 후 발화된 음성을 고품질 텍스트로 변환합니다.

```bash
# .env 파일 설정
echo "OPENAI_API_KEY=your-api-key-here" > ~/Tutorial/VoiceProcessing/.env
python3 STT.py
```

---

### 3. LLM (GPT-4o / LangChain) 기반 핵심 키워드 추출 (Keyword Extraction)

자연어 명령(예: *"못 박을 수 있는 공구를 위치 1에 넣어줘"*)에서 로봇이 수행할 도구명과 목표 위치를 프롬프트 엔지니어링을 통해 구조화된 데이터로 추출합니다.

```python
prompt_content = """
당신은 사용자의 문장에서 특정 도구와 목적지를 추출해야 합니다.

<목표>
- 문장에서 다음 리스트에 포함된 도구를 최대한 정확히 추출하세요.
- 문장에 등장하는 도구의 목적지(어디로 옮기라고 했는지)도 함께 추출하세요.

<도구 리스트>
- 망치, 드라이버, 가위, 위치1, 위치2, 위치3

<출력 형식>
- 다음 형식을 반드시 따르세요: [도구1 도구2... / 위치1 위치2...]
- 도구와 위치는 각각 공백으로 구분
- 도구가 없으면 앞쪽은 공백 없이 비우고, 목적지가 없으면 '/' 뒤는 공백 없이 비웁니다.

<특수 규칙>
- 명확한 도구 명칭이 없지만 문맥상 유추 가능한 경우(예: "못 박는 것" -> 망치)는 리스트 내 항목 매핑

<사용자 입력>
{user_input}
"""
```

```bash
python3 keyword_extraction.py
# 입력: "못 박을 수 있는 공구를 위치1에 넣어줘"
# 추출 결과: [망치 / 위치1]
```

---

## Chapter 06 & 08. 반자율 협동 로봇 Pick & Place 통합 구현

### 🔄 전체 시스템 아키텍처 다이어그램

```text
+---------------------------------------------------------------+
|                      User Voice Command                       |
|           ("Hello Rokey, 못 박는 공구를 위치1로 옮겨줘")        |
+-------------------------------+-------------------------------+
                                |
                                v
+---------------------------------------------------------------+
|                      Voice AI Module                          |
|  1. Wakeup Word ("Hello Rokey") [TFLite]                      |
|  2. STT (Speech-to-Text) [Whisper API]                        |
|  3. Keyword Extraction [GPT-4o / LangChain Prompt]            |
|     -> Target Object: "망치(hammer)", Target Pos: "위치1"      |
+-------------------------------+-------------------------------+
                                |
                                v
+---------------------------------------------------------------+
|                      Vision AI Module                         |
|  1. Intel RealSense D435i Color/Depth Aligned Frame           |
|  2. Object Detection [YOLOv11 / YOLO-World]                   |
|     -> "hammer" Bounding Box Center: (u, v) + Depth: Z        |
|  3. 3D Camera Coordinate: P_camera = (X_c, Y_c, Z_c)          |
+-------------------------------+-------------------------------+
                                |
                                v
+---------------------------------------------------------------+
|                Coordinate Transformation (ROS 2)              |
|  P_base = T_base_gripper * T_gripper_camera * P_camera        |
|  -> 로봇 베이스 기준 물리 좌표 P_base = (X_b, Y_b, Z_b) 계산    |
+-------------------------------+-------------------------------+
                                |
                                v
+---------------------------------------------------------------+
|                      Robot Control & Motion                   |
|  1. Doosan Robot Motion: MoveJ / MoveL -> P_base Approach     |
|  2. OnRobot RG2 Gripper: Modbus TCP/IP Close Command          |
|  3. Target Location Move: "위치1"로 이동 후 Gripper Open       |
|  4. Home Position 복귀 및 다음 음성 대기 상태 전환             |
+---------------------------------------------------------------+
```

---

## 🛠️ 실습 파일 디렉토리 구조 (Repository Layout)

```text
├── README.md                          # 전체 프로젝트 및 강의자료 통합 문서 (본 파일)
├── images/                            # 다이어그램 및 시각 자료 폴더
│   ├── 01_system_configuration.jpg
│   ├── 02_device_check_flow.jpg
│   ├── 03_rg2_gripper_controller_wiring.jpg
│   ├── 04_doosan_dio_wiring.jpg
│   ├── 05_onrobot_weblogic_dio_config.png
│   ├── 06_realsense_d435i_structure.jpg
│   ├── 07_realsense_depth_sensor_block_diagram.jpg
│   ├── 08_realsense_fov_dimensions.jpg
│   ├── ... (전체 상세 이미지 파일)
│   └── 51_yoloe_prompt_based_inference.jpg
├── Calibration_Tutorial/              # 캘리브레이션 실습 코드
│   ├── data/                          # 취득한 체커보드 이미지 및 로봇 포즈 JSON
│   ├── data_recording.py              # 직접 교시 기반 포즈 및 이미지 기록
│   ├── handeye_calibration.py         # Hand-Eye Calibration 알고리즘
│   ├── onrobot.py                     # OnRobot RG2 Modbus TCP 드라이버
│   ├── realsense.py                   # RealSense 파이프라인 유틸리티
│   └── verify.py                      # 캘리브레이션 3D 좌표 이동 검증
├── OD_Tutorial/                       # 객체 탐지 실습 코드
│   ├── yolo_train.py                  # YOLOv11 커스텀 학습 스크립트
│   ├── yolo_predict_camera.py         # 실시간 카메라 추론
│   └── custom_config.yaml             # 학습 하이퍼파라미터 설정
└── VoiceProcessing/                   # 음성 및 언어 처리 실습 코드
    ├── .env                           # OpenAI API Key 환경 파일
    ├── audio_device.py                # 오디오 디바이스 탐색
    ├── mic_test.py                    # 실시간 마이크 파형 시각화
    ├── wakeup_word.py                 # TFLite 기반 시동어 감지
    ├── STT.py                         # 음성 텍스트 변환
    └── keyword_extraction.py          # LangChain 기반 LLM 키워드 추출
```

---
*Created for [Doosan Robotics] Intelligent Robotics Engineer Boot Camp - AI & Cobot Project*
