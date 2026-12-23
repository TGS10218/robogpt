# 환경 — 다섯 터미널은 배포 경계의 스케치다

1일차 자료의 통합 실행은 터미널 다섯 개를 켜는 절차입니다. 그것은
설치 팁이 아니라 **프로세스가 이미 다섯 개인 아키텍처**입니다.

```text
[1] 로봇 bringup          ─┐
[2] RealSense 카메라        │  같은 ROS_DOMAIN_ID,
[3] YOLO (Docker 안)        ├  같은 DDS 구현,
[4] robot_control           │  topic/service로만 결합
[5] voice_processing       ─┘
```

corecode가 순수 파이썬인 이유를 교육 자료가 직접 묻습니다. 알고리즘은
ROS 없이 테스트하고, 노드는 통신 껍데기라는 분리입니다. P2의
domain / adapters 분리와 같은 논리입니다. YOLO 컨테이너가 바뀌어도
서비스 계약이 같으면 나머지가 버팁니다. 그것이 ports입니다.

## 디버깅의 1단계는 코드가 아니다

노트북, 로봇 제어기, 그리퍼 컴퓨트 박스가 유선으로 같은 작업 서브넷에
있고, 인터넷은 보통 무선으로 분리됩니다. 로봇이 안 움직이면 먼저
물리 연결입니다.

현장 점검 순서:

1. 링크와 주소 — ping, 케이블, 인터페이스
2. 카메라 — 장치 목록, viewer로 depth/color
3. 마이크 — 파형이 실제로 들어오는지
4. ROS — 같은 domain, 같은 RMW, 토픽이 보이는지
5. 그 다음 애플리케이션 로그

교육장의 장비 주소는 실습 환경의 기본값일 뿐입니다. P2 코드와 Git에는
역할 이름과 설정 주입만 남깁니다.

## 왜 YOLO만 컨테이너인가

venv는 파이썬 패키지, Docker는 앱과 라이브러리, VM은 OS까지 가둡니다.
이 프로젝트에서 검출만 컨테이너로 뺀 이유는 GPU 스택과 호스트 ROS가
충돌하기 쉽기 때문입니다.

실습이 `numpy<2`를 고정하는 것은 ABI 이야기입니다. NumPy 2로 올라가면
구버전으로 빌드된 `cv_bridge` 같은 바이너리가 깨집니다. “최신”이 아니라
**한 세트의 버전이 왜 묶여 있는지**를 설명할 수 있어야 합니다.

컨테이너가 ROS와 대화하려면 아래가 사실상 필수입니다.

| 옵션 | 하는 일 |
| --- | --- |
| `--network host` | 컨테이너가 호스트 DDS 네트워크에 합류 |
| `--gpus all` | 추론·학습에 GPU. `nvidia-smi`로 검증 |
| 같은 `RMW_IMPLEMENTATION` | CycloneDDS로 통일 |
| 같은 `ROS_DOMAIN_ID` | 팀 간 토픽 격리. 겹치면 남의 로봇이 내 노드에 들어옴 |
| `cyclonedds.xml` 읽기 전용 마운트 | 설정을 이미지에 굽지 않음 |
| `--shm-size` | DataLoader 공유 메모리 |

`sleep infinity`로 상주시키고 `docker exec`로 노드를 켜는 패턴은
개발용입니다. 운영은 launch/compose로 묶되, 묶은 뒤에도 정지 순서는
[execution.md](execution.md)를 유지합니다. 다섯 터미널 수동 기동은
데모 리스크입니다.

GUI를 컨테이너에서 띄우려면 X11 소켓과 `DISPLAY`가 필요합니다. 그것은
개발 편의이지 아키텍처 요구가 아닙니다.

## ROS2에서 반복되는 실패

- underlay(`/opt/ros/...`)를 먼저 source하고 overlay(워크스페이스
  `install`)를 연다. 빌드했는데 패키지가 없으면 source부터 본다.
- `colcon build` 후 반드시 overlay를 다시 source한다.
- `ROS_DOMAIN_ID` 기본값이 팀마다 다르면 디버깅이 안 된다. 팀 고유 값으로
  통일하고, P2에서는 환경 변수로 주입한다.
- 카메라 프로파일(해상도·fps·align)은 캘리브레이션 때와 추론 때가 같아야
  한다. 프로파일이 바뀌면 intrinsics와 정렬이 깨진다.

`.bashrc` alias(`roboton`, `realsense`)는 긴 launch를 팀 표준으로 만드는
습관입니다. P2에서는 그 명령을 supervisor/launch 설정으로 옮기고,
tmux 문자열을 애플리케이션에 박지 않습니다. P1에서 그 패턴을 제외한
이유가 있습니다.

## 비밀과 키

OpenAI 키는 `.env`와 `os.getenv()`만 사용합니다. `.env`는 Git에 없습니다.
로그에 프롬프트 비밀값, 원본 미디어 URI, 개인 경로를 남기지 않습니다.
교육 자료의 “조장에게 키를 배포한다”는 실습 운영이지 제품 비밀 관리가
아닙니다.

가져올 것과 버릴 것의 목록은 [transfer.md](transfer.md)입니다.
