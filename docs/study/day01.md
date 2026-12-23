# 1일차 스터디 레슨런 — 시스템 통합과 인프라

P2 관점의 재구성은 [`docs/insight/`](../insight/README.md)에 있습니다. 이 문서는
원본 1일차 통합본에 가까운 요약입니다.

`docs/reference/DAY1-environment-setup/README.md`(교육 사이트 크롤링 통합본)를 읽고 정리한 1일차 학습
내용입니다. 코드 수준 레슨은 [`corecode.md`](corecode.md)에
있고, 이 문서는 그 코드들이 **어떤 인프라 위에서 어떻게 하나의 시스템으로
합쳐지는가**를 다룹니다.

## 프로젝트 주제

교육 과정의 공식 주제는 **"AI(Computer Vision) 기반 협동 로봇 작업 어시스턴트
구현"** 입니다. 목표 시나리오는 음성 명령("빨간색 물체를 잡아서 오른쪽에
놓아줘") → 의미 해석 → 장면 이해 → 작업 계획 → 로봇 실행으로 이어지는
**VLA(Vision-Language-Action) 파이프라인**이고, 교육 자료가 제시하는 5단계는
P2 아키텍처와 그대로 대응됩니다.

| 교육 자료의 VLA 단계 | P2에서의 대응 |
| --- | --- |
| 1. Natural Language (LLM) | 음성 계약 (STT → IntentDraft) |
| 2. Semantic Parsing | LLM adapter가 만드는 구조화 draft |
| 3. Scene Understanding | Vision provider → Evidence |
| 4. Task Planning | DecisionPolicy (결정론적 게이트) |
| 5. Robot Execution | robot port 뒤의 실행 계층 |

교육 자료도 로봇 명령을 자유 텍스트가 아니라 **JSON 구조**
(`{"action": "pick_and_place", "object": {...}, "target": {...}}`)로
표현합니다. "LLM 출력은 구조화하고, 실행은 별도 계층이 한다"는 P2 원칙이
교육 과정에서도 동일하게 나온다는 점을 기억하세요.

## 시스템 전체 구조 — 터미널 5개가 곧 아키텍처다

통합 실행 절차(통합본 README의 "5-1. Pick and Place Voice")는 터미널 5개를
띄우는 순서인데,
이것이 사실상 시스템 구성도입니다.

```text
[터미널1] 두산 로봇 bringup (ROS2 launch)        ─┐
[터미널2] RealSense 카메라 노드                   │  하나의 ROS2 네트워크
[터미널3] yolo-detection (Docker 컨테이너 내부)   ├  (topic/service로 통신,
[터미널4] robot_control 노드                      │   같은 ROS_DOMAIN_ID)
[터미널5] voice_processing (get_keyword) 노드    ─┘
```

corecode의 각 파이썬 모듈이 여기서는 **ROS2 노드**로 포장되어 topic/service로
데이터를 주고받습니다. 검출 결과는 `od_msg/SrvDepthPosition` 같은 서비스로
robot_control에 전달됩니다.

> 토론 과제(교육 자료가 직접 던진 질문): corecode는 왜 ROS2 패키지가 아니라
> 순수 Python으로 되어 있을까? — 알고리즘(캘리브레이션 연산, STT, YOLO 추론)은
> ROS와 무관하게 개발·테스트할 수 있고, ROS2 노드는 그것을 감싸는 통신
> 껍데기라는 분리. P2의 domain/adapters 분리와 같은 논리입니다.

## 팀원이 알아야 할 개념

### 1. 하드웨어 네트워크 토폴로지

노트북, 두산 로봇 제어기, OnRobot 그리퍼(컴퓨트 박스)가 유선 랜으로 같은
서브넷에 묶입니다. **모든 디버깅의 1단계는 ping**입니다 — 로봇이 안 움직이면
코드보다 먼저 물리 연결(케이블, IP 설정)을 의심합니다. `systemctl restart
NetworkManager`, `v4l2-ctl --list-devices`(카메라 디바이스 번호 확인),
`realsense-viewer`(depth 카메라 단독 확인)가 기본 점검 도구입니다.

### 2. venv vs Docker vs VM — 왜 YOLO만 컨테이너인가

교육 자료의 비교표 요점: venv는 Python 패키지만, Docker는 앱+라이브러리+실행
환경을(커널은 호스트 공유), VM은 OS 전체를 격리합니다. 이 프로젝트에서 YOLO
학습·추론만 Docker 컨테이너(`ros:jazzy` 베이스)로 분리한 이유:

- GPU 스택(CUDA torch)과 정확한 버전 고정(`numpy<2`, `torch==2.11.0+cu128`,
  `ultralytics<9`)이 필요한데, 호스트 ROS2 환경과 의존성이 충돌하기 쉬움
- 컨테이너는 실험을 깨뜨려도 지우고 다시 만들면 됨 (재현 가능한 환경)

`numpy<2` 고정은 실무에서 자주 만나는 사례입니다 — NumPy 2.0의 ABI 변경으로
구버전 빌드된 패키지(cv_bridge 등)가 깨지기 때문에, "왜 이 버전 제약인가"를
설명할 수 있어야 합니다.

### 3. Docker 실무 옵션 (통합본 "4-2. Container Setup"의 `docker run` 해부)

- `--network host`: 컨테이너가 호스트 네트워크를 그대로 사용 — **ROS2 DDS
  통신이 컨테이너 안팎을 넘나들기 위한 핵심 옵션**
- `--gpus all` + NVIDIA Container Toolkit: 컨테이너에서 GPU 사용.
  `docker run --rm --gpus all <image> nvidia-smi`로 검증
- `-v 호스트경로:컨테이너경로`: 코드·설정 마운트 (cyclonedds.xml은 `:ro`
  읽기 전용 — 좋은 습관)
- `--shm-size=8g`: PyTorch DataLoader가 쓰는 공유 메모리
- `-e DISPLAY` + X11 소켓 마운트 + `xhost +local:docker`: 컨테이너 GUI 표시
- `sleep infinity`를 PID 1로 상주시키고 `docker exec -it ... bash`로 접속하는
  개발용 패턴

### 4. ROS2 미들웨어 설정 — DOMAIN_ID와 DDS

- `RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`: ROS2의 통신 구현체(DDS)를
  CycloneDDS로 지정. 모든 노드(컨테이너 포함)가 같은 구현체를 써야 안정적
- `ROS_DOMAIN_ID`: **같은 랜에 있는 팀들이 서로의 토픽을 보지 않게 하는
  격리 번호.** 교육장처럼 여러 팀이 한 네트워크를 쓰는 곳에서 이 값이 겹치면
  남의 로봇 토픽이 내 노드에 들어옵니다 — 반드시 팀 고유 값으로 통일
- underlay/overlay source 순서: `/opt/ros/jazzy/setup.bash` →
  `~/cobot2_ws/install/setup.bash`. "빌드했는데 패키지가 안 보이면 source부터"
- `rosdep install`(의존성 자동 설치), `colcon build`(워크스페이스 빌드),
  `ros2 pkg list | grep ...`(검증)의 기본 사이클

### 5. 운영 편의 도구

- `.bashrc` alias: `roboton`(로봇 bringup), `realsense`(카메라 노드) — 긴
  launch 명령을 팀 공통 alias로 표준화하는 습관
- rokey utility 패키지: `get_cur_pos`(직접 교시하며 posx/posj 좌표 추출·복사),
  `jog`(키보드로 축별 미세 이동) — **작업 좌표를 얻는 공식 경로**입니다.
  좌표를 손으로 때려 넣지 말고 이 도구로 추출합니다
- 직접 교시 모드 전환: `SetRobotMode` 서비스 콜(mode 0) 후 로봇을 손으로
  움직여 자세를 잡습니다

### 6. 캘리브레이션 실행 절차 (통합본 "3-2. Camera Calibration")

`corecode.md`의 이론에 대응하는 현장 절차: 체커보드(A4, 25mm, 10×7)
출력 → bringup + 직접 교시 모드 → `data_recording.py`로 **20장 이상** 다양한
자세에서 촬영 → `handeye_calibration.py` → `T_gripper2camera.npy` 생성 확인 →
`verify.py`로 클릭한 지점을 로봇이 실제로 찾아가는지 물리 검증. "20장 이상,
다양한 자세"가 품질을 좌우합니다.

### 7. API 키 운영

OpenAI 키는 조장에게 배포되고 `.env`에 넣어 사용하며, 만료 시 재발급받습니다.
`.env`는 절대 커밋하지 않고(이 저장소 `.gitignore`가 이미 차단), 코드에는
`os.getenv()`만 존재해야 합니다.

## 스터디 제안 (`corecode.md` 커리큘럼에 추가)

8. **Docker + GPU 환경 재현** — `docker run` 옵션을 한 줄씩 설명하며 컨테이너를
   직접 만들어보기. venv/Docker/VM 구분을 자기 말로 설명하기.
9. **ROS2 통신 실험** — DOMAIN_ID를 바꿔가며 토픽 격리 확인, 컨테이너
   안팎 pub/sub(`realsense_subscriber`) 실습, underlay/overlay 개념.
10. **통합 실행 리허설** — 터미널 5개 절차를 각자 처음부터 재현. 어느 단계가
    실패하면 어떤 증상이 나는지(ping 불가, 토픽 없음, source 누락) 표로 정리.

## P2 연결점

- 컨테이너 경계는 adapters 경계의 배포판입니다. YOLO 컨테이너가 바뀌어도
  ROS 인터페이스(서비스 계약)가 같으면 나머지가 영향받지 않는 구조 — P2의
  ports 계약과 같은 발상.
- ROS_DOMAIN_ID, 로봇·그리퍼 IP, 카메라 프로파일은 전부 **환경 설정**입니다.
  P2에서는 composition root에서 주입하고 코드에 하드코딩하지 않습니다.
- 터미널 5개 수동 기동은 데모 리스크입니다. 실제 운영은 launch 파일/compose로
  묶되, P1에서 계승한 안전 정지 순서(정지 → worker 확인 → 종료 → idle)가
  자동화 속에서도 유지되어야 합니다.
