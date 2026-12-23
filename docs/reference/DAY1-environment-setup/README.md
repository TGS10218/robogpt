# 두산로보틱스 협동로봇 2 — 1일차 강의 통합본

원본: https://ai-robot-victor.github.io/dw9kei/ (crawler.py로 수집한 조각 md를 사이트 목차 순서로 병합)

## 목차
- [협동 로봇 2 Project](#협동-로봇-2-project)
- [1. 개발환경 설치](#1-개발환경-설치)
- [2. 개발환경 구축](#2-개발환경-구축)
- [3. Core Code — Corecode 구조](#3-core-code--corecode-구조)
- [3-1. Modbus 통신](#3-1-modbus-통신)
- [3-2. Camera Calibration](#3-2-camera-calibration)
- [3-3. Voice Processing](#3-3-voice-processing)
- [4. Container 구축 — Container 구조](#4-container-구축--container-구조)
- [4-1. NVIDIA Container Toolkit](#4-1-nvidia-container-toolkit)
- [4-2. Container Setup](#4-2-container-setup)
- [4-3. Yolo Train](#4-3-yolo-train)
- [4-4. Subscriber](#4-4-subscriber)
- [5. Pick and Place — 구조](#5-pick-and-place--구조)
- [5-1. Pick and Place Voice](#5-1-pick-and-place-voice)
- [6. 협동2 Utility (ROKEY)](#6-협동2-utility-rokey)
- [7. Doosan Robot](#7-doosan-robot)

---

## 협동 로봇 2 Project


#### [협동 로봇2 단축 url (https://url.kr/q2uoqx)](https://url.kr/q2uoqx)

```bash
    https://url.kr/q2uoqx
```

#### 주제 : AI(Computer Vision)기반 협동 로봇 작업 어시스턴트 구현 프로젝트

[![](images/gemini_robot.jpg)](https://www.youtube.com/watch?v=ikZeU3wKVjM)

---

## 1. 개발환경 설치


1. **install_bash.zip 파일 다운로드 후 아래 Case 1 또는 Case 2 중 택 1 (주의!!!)**

   * **[Download install_bash.zip](downloads/install_bash.zip)**
   * **Case 1 MSI Katana Notebook PC 또는 Doosan Robot Package와 ROS2 등 완전 설치**

     + 압축 풀고 a01.sh부터 a11.sh까지 번호 순으로 Terminal 창에서 실행
   * **Case 2 Doosan Robot Package와 ROS2 등 기존 개발환경 유지**

     + a01.sh ~ a11.sh 중에서 Nvidia, ROS2, 두산 패키지는 설치하지 않음
2. **.bashrc 아래 쪽에 추가**

   ```bash
   source /opt/ros/jazzy/setup.bash
   source /usr/share/colcon_argcomplete/hook/colcon-argcomplete.bash
   export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
   export CYCLONEDDS_URI="file://$HOME/.config/cyclonedds/cyclonedds.xml"
   export ROS_DOMAIN_ID=99

   alias r='cd ~/cobot2_ws'
   alias s="source ~/cobot2_ws/install/setup.bash; echo \"source ~/cobot2_ws/install/setup.bash\""

   alias roboton="ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real host:=192.168.1.100"
   alias realsense="ros2 run realsense2_camera realsense2_camera_node --ros-args \
   -r __ns:=/ -r __node:=camera \
   -p enable_color:=true -p enable_depth:=true \
   -p depth_module.depth_profile:=848x480x30 -p rgb_camera.color_profile:=1280x720x30 \
   -p align_depth.enable:=true -p enable_rgbd:=true -p enable_sync:=true \
   -p pointcloud.enable:=true -p pointcloud.stream_filter:=2 \
   -p enable_accel:=false -p enable_gyro:=false -p initial_reset:=true"
   ```
3. **.bashrc에 ROS_DOMAIN_ID등 필요 시 수정**
4. **필요 시 설치**
   • gedit 설치

   ```bash
   sudo apt install gedit
   ```

   • terminator 설치

   ```bash
   sudo apt install terminator
   ```

---

## 2. 개발환경 구축


##### 1. Network Configuration 확인

* MSI Katana 노트북 IP, 개인 노트북 IP, Doosan Robot IP, RG2 Gripper IP address 확인
* 각 장비 별 어떤 방식으로 서로 연결되어 있는지 꼭 확인해보자!!! (Physical & Logical Connection)
* 노트북 IP Address 설정
* 설정 후 ping안되는 경우 네트워크 재시작 명령어

```bash
systemctl restart NetworkManager
```

![alt text](images/network_setting.png)

##### 2. Doosan Robot과 ONROBOT RG2 Gripper Network 확인

* 노트북에서 Doosan Robot으로 ping 테스트 : ping 192.168.1.100
* 노트북에서 RG2 Gripper로 ping 테스트 : ping 192.168.1.1
* 만약 ping했는데 reply가 안된다면? 어떻게 해야 할까?

  ![alt text](images/ping.png)

##### 3. Realsense Depth Camera 확인

* CLI에서 Realsense-Viewer로 Depth Camera 동작 상태 확인
* 아래와 같은 영상이 나오지 않는다면? Camera문제? USB Cable? LAN선? IP address? ping테스트?

  ![alt text](images/realsense.png)

---

## 3. Core Code — Corecode 구조


##### corecode.zip 다운로드해서 Home/corecode로 압축을 풀어두고 corecode 디렉토리로 이동

* Python Code로 구현되어 있음(**왜 ROS2 패키지가 아닌지 확인해보기**)
* **[Download corecode.zip](downloads/corecode.zip)**
  ![alt text](images/corecode_directory.png)

---

## 3-1. Modbus 통신


#### RG2 Gripper 작동 확인

##### 1. ONROBOT Gripper Webpage Link

[![ONROBOT Gripper](images/gripper.png)](https://onrobot.com/en/products?categories=grippers)

##### 2. MODBUS 통신 방식

[![Modbus](images/modbus.png)](https://ko.wikipedia.org/wiki/%EB%AA%A8%EB%93%9C%EB%B2%84%EC%8A%A4)

##### 3. Modbus.py 실행 Gripper 동작확인

![Modbus.py](images/modbus_py.png)

---

## 3-2. Camera Calibration


1. **home/corecode/Calibration_Tutorial 디렉토리로 이동**
2. **Checker Board 출력**

   **[Download checkerboard.pdf](downloads/Checkerboard-A4-25mm-10x7.pdf)**
3. **Doosan Robot Bringup과 Service Call 실행하기**
   • Terminal 창 1: `roboton` alias 실행

   ```bash
   roboton
   ```

   • Terminal 창 2: `service call` 실행(직접 교시 모드 Service call)

   ```bash
   ros2 service call /dsr01/dsr_controller2/system/set_robot_mode dsr_msgs2/srv/SetRobotMode "robot_mode: 0"
   ```
4. **data_recording.py 실행하기**
5. **영상에 Color Image가 보이도록 Device Number 수정**
   • 디바이스 번호 확인 명령어

   ```bash
   v4l2-ctl --list-devices
   ```

   • 번호에 대한 디바이스 정보 명령어

   ```bash
   v4l2-ctl -d /dev/video0 --get-fmt-video
   ```
6. **data_recording.py 실행해서 화면 영상 Color가 보이면 Q 눌러서 사진 찍기**

   ![alt text](images/calibration.png)
7. **Checker Board 사진 20장 이상 촬영하기**
8. **handeye_calibration.py 실행**
9. **T_gripper2camera.npy 파일 생성되었는지 확인**
10. **Terminal 창에서 `python3 verify.py`실행**
11. **화면 click하면 해당 위치로 로봇이 움직이는지 확인**

---

## 3-3. Voice Processing


1. **home/corecode/VoiceProcessing 디렉토리로 이동**
2. **mic_test.py로 Microphone 작동 확인**

   ![alt text](images/mic_test.png)
3. **Wakeup_word.py로 Hello ROKEY(헬로우 로키)라고 말하면 인식되는지 확인**

   ![alt text](images/hello_rokey.png)
4. **OPENAI_API_KEY 입력하기**

   * 조장에게 배포한 API key 복사 후 `.env` 파일에 붙여넣기
   * OPENAI_API_KEY(만료되면 재발급 받은 코드를 입력해야 API 사용할 수 있음)

     ![alt text](images/openai_apikey.png)
5. **STT(Speech To Text) 실행해서 음성이 Text로 변환되는지 확인**

   ![alt text](images/whisper.png)

   ![alt text](images/stt.png)
6. **Keyword extraction(키워드 추출)**

   6-1. **키워드 추출**

   • 자연어에서 키워드 추출(ex. 망치가져와 → 망치)
   • 도구리스트를 수정하여 도구 추가 및 삭제 가능

   6-2. **GPT-4o(Langchain 기반 LLM)**

   • Prompt Engineering
   • LLMChain

   6-3. **Tool 등록**

   • `"hammer"`와 `"pos1"` 단어 추출
   • `output_message` 수정
   • keyword_extraction.py의 `output_message` 변수 내용을 적절히 수정

   ![alt text](images/keyword_extraction.png)

---

## 4. Container 구축 — Container 구조


##### Cobot2 Core Architecture

![alt text](images/container_od.jpg)

![alt text](images/docker_vm.png)

![alt text](images/container_registry.png)

#### Container, Venv, VM(Virtual Machine)

| **구분** | **venv** | **Docker** | **Virtual Machine** |
| --- | --- | --- | --- |
| 핵심 목적 | **Python 환경 분리** | **애플리케이션 실행환경 분리** | **컴퓨터/OS 전체 분리** |
| 격리 대상 | Python 패키지 | 앱 + 라이브러리 + 실행환경 | OS + 앱 전체 |
| OS | Host OS 사용 | Host OS Kernel 공유 | 독립적인 Guest OS |
| Kernel | Host 사용 | Host 사용 | Guest OS가 별도 Kernel 사용 |
| Python | 별도 환경 가능 | 이미지 안에 별도 구성 가능 | VM 안에 별도 설치 |
| Ubuntu 버전 | Host와 동일 | 보통 컨테이너 이미지 기준 | Host와 완전히 달라도 됨 |
| 격리 수준 | 낮음 | 중간~높음 | 가장 높음 |
| 성능 오버헤드 | **매우 낮음** | **낮음** | 상대적으로 높음 |
| 디스크 사용량 | 작음 | 작음~중간 | 큼 |
| 시작 속도 | 매우 빠름 | 매우 빠름 | 느림 |
| GPU 사용 | Host GPU 직접 사용 | GPU 패스스루 가능 | GPU 패스스루/가상화 필요 |
| 관리 난이도 | ★ | ★★~★★★ | ★★★★ |
| 주 용도 | Python 개발 | 배포/AI/ROS2 환경 | OS 테스트/서버/강한 격리 |

![ROS2 Communication](images/ros2_communication.jpg)

![alt text](images/docker.jpg)

#### [A. Docker.com(https://docs.docker.com)](https://docs.docker.com)

#### [B. Docker Github(https://github.com/docker)](https://github.com/docker)

---

## 4-1. NVIDIA Container Toolkit


1. **home/cobot2_ws/src 디렉토리로 이동**

   * **[Download cobot2.zip](downloads/cobot2.zip)**
2. **cobot2.zip 다운로드 후 아래와 같이 압축풀고 디렉토리 구조 만들기**
   ![cobot2_ws\src 디렉토리](images/cobot2ws_src.png)
   ![src\cobot2 디렉토리](images/src_cobot2.png)
3. **`OPENAI_API_KEY`가 들어 있는 `.env` 복사해두기(복사해둘 디렉토리 찾아보기)**
4. **ROS2 Jazzy에 필요한 의존성 데이터베이스 최신 상태로 갱신 및 자동설치**
   • cobot2_ws로 이동

   ```bash
   cd ~/cobot2_ws
   ```

   • 최신 상태 갱신

   ```bash
   rosdep update
   ```

   • 자동설치

   ```bash
   rosdep install --from-paths src --ignore-src --rosdistro jazzy \
   --skip-keys="librealsense2 message_generation message_runtime" -y
   ```
5. **Object Detection 패키지 제외 전체 Build**

   ```bash
   colcon build --packages-skip object_detection
   ```
6. **패키지 검증(build 했으면 source)**

   ```bash
   ros2 pkg list | grep -E \
   "m0609_rg2_bringup|onrobot_rg_control|dsr_bringup2|voice_processing|robot_control"
   ```
7. **Docker가 GPU를 사용할 수 있도록 NVIDIA Container Toolkit 설치**
   • APT 저장소의 GPG Key저장할 디렉토리 생성

   ```bash
   sudo install -d -m 0755 /etc/apt/keyrings
   ```

   • GPG인증키 다운로드 후 저장

   ```bash
   curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
   | sudo gpg --dearmor -o /etc/apt/keyrings/nvidia-container-toolkit.gpg
   ```

   • NVIDIA Container Toolkit의 APT 패키지 저장소를 Ubutu에 등록

   ```bash
   curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
   | sed 's#deb https://#deb [signed-by=/etc/apt/keyrings/nvidia-container-toolkit.gpg] https://#' \
   | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
   ```

   • 패키지 목록 갱신 후 NVIDIA Container Toolkit 설치

   ```bash
   sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
   ```

   • Docker가 NVIDIA GPU 사용 할 수 있도록 runtime 설정

   ```bash
   sudo nvidia-ctk runtime configure --runtime=docker
   ```

   • Docker 재시작

   ```bash
   sudo systemctl restart docker
   ```

   • ros:jazzy image Pull 및 GPU 확인(GPU Driver, CUDA 등 Version 표시되면 정상)

   ```bash
   docker run --rm --gpus all ros:jazzy-ros-base-noble nvidia-smi
   ```

---

## 4-2. Container Setup


1. **Host에서 Home / corecode / yolo_train 디렉토리 생성**

   ```bash
   mkdir -p ~/corecode/yolo_train
   ```

   ![alt text](images/yolo_train.png)
2. **docker run으로 컨테이너 생성 + start**

   ```bash
   docker run -d --name yolo-detection -w /ros2_ws \
   --network host --gpus all --shm-size=8g \
   --device=/dev/video6:/dev/video6 \
   -e DISPLAY=$DISPLAY \
   -e QT_X11_NO_MITSHM=1 \
   -e ROS_DISTRO=jazzy \
   -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
   -e ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0} \
   -e CYCLONEDDS_URI=file:///cyclonedds.xml \
   -e PYTHONUNBUFFERED=1 \
   -v /tmp/.X11-unix:/tmp/.X11-unix:rw \
   -v ~/.config/cyclonedds/cyclonedds.xml:/cyclonedds.xml:ro \
   -v ~/cobot2_ws/src/cobot2/yolo_container:/ros2_ws/src \
   -v ~/corecode/yolo_train:/yolo_train \
   ros:jazzy-ros-base-noble \
   bash -c "groupadd -g 992 render 2>/dev/null || true; exec sleep infinity"
   ```
3. **옵션 설명**

   * -d : 백그라운드 상주
   * --name yolo-detection : 이름(별칭)
   * -w /ros2_ws : 컨테이너 Working Directory 설정
   * --network host : host 네트워크 공유
   * --gpus all : GPU 명시(GPU가 여러 장인 경우 0,1,,3... 등으로 지정)
   * -e ROS_DISTRO=jazzy : echo $ROS_DISTRO와 동일한 역할
   * -e RMW_IMPLEMENTATION : cyclonedds로 설정
   * --e ROS_DOMAIN_ID : Host의 ROS DOMAIN ID 적용. 없으면 default로 0
   * -e CYCLONEDDS_URI : echo $CYCLONEDDS_URI
   * -e PYTHONUNBUFFERED=1 : docker logs 실시간 확인
   * -v cyclonedds.xml:ro : cyclonedds xml을 읽기 전용으로 마운트
   * -v yolo_container:/ros2_ws/src : 호스트의 yolo_container를 컨테이너의 ros2_ws로 마운트
   * --shm-size=8g : 학습 시 DataLoader 공유메모리
   * -v ~/corecode/yolo_train:/train : 호스트에 있는 yolo_train을 컨테이너에 마운트
   * bash -c "groupadd -g 992 render 2>/dev/null : 992 warning message 방지
   * sleep infinity : PID 1 컨테이너 상주 — 노드는 docker exec 로 수동 기동
4. **실행되어 있는 Container 접속**

   ```bash
   docker exec -it yolo-detection bash
   ```
5. **Container 내부 개발환경 및 ROS2 의존 패키지 설치(pip도 설치)**

   ```bash
   apt-get update && apt-get install -y --no-install-recommends \
   build-essential python3-dev python3-pip \
   python3-colcon-common-extensions python3-rosdep \
   ros-$ROS_DISTRO-rosidl-default-generators \
   ros-$ROS_DISTRO-cv-bridge ros-$ROS_DISTRO-sensor-msgs \
   ros-$ROS_DISTRO-rmw-cyclonedds-cpp
   ```
6. **Numpy, PyTorch, Torchvision, Ultralytics, OpenCV 등 설치**

   ```bash
   pip install --break-system-packages --ignore-installed "numpy<2"
   pip install --break-system-packages --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0 torchvision==0.26.0
   pip install --break-system-packages "ultralytics<9" "opencv-python<4.10"
   python3 -c "import numpy; assert numpy.__version__.startswith('1.'), numpy.__version__; assert '/usr/local/' in numpy.__file__, numpy.__file__"
   ```
7. **ROS2 의존성 자동설치**
   • Ultralytics와 Numpy 제외
   • object_detection Node는 Ctrl+C로 종료

   ```bash
   rosdep init 2>/dev/null || true; rosdep update
   echo 'source /opt/ros/jazzy/setup.bash' >> ~/.bashrc
   source /opt/ros/$ROS_DISTRO/setup.bash
   rosdep install --from-paths src --ignore-src --rosdistro "$ROS_DISTRO" -y --skip-keys "ultralytics numpy"
   colcon build --merge-install
   source install/setup.bash
   ros2 run object_detection object_detection
   ```
8. **Yolo-detection Container 검증(호스트에서 실행!!!)**

   ```bash
   docker exec yolo-detection bash -c '
   set +u
   source "/opt/ros/${ROS_DISTRO}/setup.bash"
   source /ros2_ws/install/setup.bash
   exec python3 -c "$0"
   ' "import torch, torchvision, ultralytics, cv2, numpy
   from od_msg.srv import SrvDepthPosition
   import object_detection.yolo, object_detection.realsense, object_detection.detection
   assert numpy.__version__.startswith('1.'), numpy.__version__
   print('  import OK — numpy', numpy.__version__)"
   ```

---

## 4-3. Yolo Train


1. **Host에서 아래 명령어 실행**

   ```bash
   xhost +local:docker
   ```
2. **실행되어 있는 Container 접속**

   ```bash
   docker exec -it yolo-detection bash
   ```
3. **Container 내부에서**
   • yolo_train 이동

   ```bash
   cd /yolo_train
   ```
4. **yolo_train.py 실행**

   ![alt text](images/Fruits.png)
5. **best.pt를 찾아서 옮기고**
6. **yolo_predict_camera.py 실행**

   ![alt text](images/yolo_fruits.jpg)

---

## 4-4. Subscriber


1. **Host에서 realsense subscriber package 만들기**

   ```bash
   ros2 pkg create --build-type ament_python realsense_subscriber
   ```
2. **setup.py 등 수정**
3. **실행되어 있는 Container 접속**

   ```bash
   docker exec -it yolo-detection bash
   ```
4. **Container 내부에서**
   • ros2_ws로 이동

   ```bash
   cd /ros2_ws
   ```
5. **build 후 source**
6. **realsense subscriber Node 실행**
   • subscriber_txt 실행

   ```bash
   ros2 run realsense_subscriber subscriber_txt
   ```

   • subscriber_img 실행

   ```bash
   ros2 run realsense_subscriber subscriber_img
   ```

![](images/realsense_pubsub.png)

---

## 5. Pick and Place — 구조


##### VLA/Physical AI Pipeline Sample

**1) Natural Language(LLM) ➜ 2)Semantic Parsing ➜ 3)Scene Understanding ➜ 4)Task Planning ➜ 5)Robot Execution**

**음성 명령 : 빨간색 물체를 잡아서 오른쪽에 놓아줘**

```bash
{
  "action": "pick_and_place",
  "object": {
    "color": "red",
    "type": "object"
  },
  "target": {
    "position": "right"
  }
}
```

##### System Architecture

![alt text](images/container_hierarchy.jpg)

---

##### 협동로봇 2 Machanism and Process

![alt text](images/pipeline.jpg)

---

## 5-1. Pick and Place Voice


1. **Terminal 1번 roboton Alias 실행(Doosan Robot Bringup Launch)**

   ```bash
   roboton
   ```
2. **Terminal 2번 realsense Alias 실행(Realsense Launch)**

   ```bash
   realsense
   ```
3. **Termanal 3번 Yolo-Detection Container Start**

   ```bash
   docker start yolo-detection
   ```
4. **Terminal 3번 Yolo-Detection Container로 들어가기**
   • yolo-detection Container로 들어가기

   ```bash
   docker exec -it yolo-detection bash
   ```

   • 컨테이너의 .bashrc에 추가하기

   ```bash
   echo 'source /opt/ros/jazzy/setup.bash' >> ~/.bashrc
   ```

   • source 하기(ROS2 Jazzy Underlay, Overlay)

   ```bash
   source /opt/ros/$ROS_DISTRO/setup.bash && source /ws/install/setup.bash
   ```

   • build 후개 사용가능한 package list 확인

   ```bash
   ros2 pkg list | grep -E "object_detection|od_msg"
   ```

   • yolo-detection Node 실행

   ```bash
   ros2 run object_detection object_detection
   ```
5. **Terminal 4번 Robot_Control 실행**

   ```bash
   ros2 run robot_control robot_control
   ```
6. **Terminal 5번 Voice Processing Node 실행**

   ```bash
   ros2 run voice_processing get_keyword
   ```

---

## 6. 협동2 Utility (ROKEY)


#### Robot 좌표 추출 및 jog 제어 기능

##### 1. rokey package 위치(src/cobot2_ws/rokey)

![alt text](images/rokey_utility.jpg)

##### 2. get_cur_pos Node

* 직접 교시하면서 로봇 좌표 추출 및 복사(posx, posj)

![alt text](images/get_cur_pos.png)

##### 3. jog Node

* joint좌표, XYZ, Rx, Ry, Rz좌표 입력 및 +, - key로 좌표 입력 후 movej, movel 및 Z축 정렬

![alt text](images/jog.png)

---

## 7. Doosan Robot


#### [A. 두산 로보틱스 Technical Manual](https://robotlab.doosanrobotics.com/ko/board/Resources/Manual)

#### [B. Doosan Robotics ROS2 Jazzy documentation](https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy)

#### [C. 두산 로보틱스 ROS2 for Doosan Robot(bringup) Github Link](https://github.com/DoosanRobotics/doosan-robot2)

#### [D. 두산 로보틱스 Youtube Link](https://www.youtube.com/@DOOSANROBOTICS)

#### [E. Doosan ROS2 Architecture](https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/overview/architecture.html#architecture)

![alt text](images/drcf_architecture.png)

#### [F. DSR_ROBOT2 Python Library Tutorial](https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/tutorials/advanced_tutorials/dsr_robot_tutorial.html#overview)

![alt text](images/ros2_wrapper.png)
