# 인프라 토폴로지 — 마스터 PC 에 실제로 무엇이 어디서 도는가

> [!WARNING]
> **상태: 4인 합의 대기 (실측 관측 초안).** `docs/architecture/` 는 4인 합의 항목이다. 이 문서는 마스터 PC 를
> 2026-09-10 12:47~14:55 KST 에 실측한 관측이고, 확정 표기는 임재범 결정 뒤에 붙인다. 모든 「실제」는 그 시각의
> 프로세스·노드·컨테이너·파일에서 읽은 값이며, 각 절 끝의 「다시 재는 법」 명령으로 누구나 같은 값을 다시 얻을 수 있다.
> 기준 커밋: `origin/main` `0a6b56f`(14:06) · 마스터 PC 작업트리 `main` `1571a51`(12:47) → `0a6b56f`(14:3x 당김).
> 작성: 마스터(클로드2). 계기: [#700](https://github.com/jaebeom/ROKEY_P2_B2/pull/700) 의 초안(대화 붙여넣기)을
> 실물로 대조한 결과, 경로·도메인·호출 사슬·컨테이너 구성이 실제와 달랐다. #700 리뷰 코멘트 반영: 09-10 15:2x.

**이 문서가 답하는 것**: 장비 → 호스트 프로세스 → 컨테이너 → 브라우저의 **배치**와, 클릭
한 번이 제어기까지 닿는 **호출 사슬**, 그리고 설정·비밀·실측값이 **어느 파일에** 있는가.
**답하지 않는 것**: 소프트웨어 계층 규칙([overview.md](overview.md)), 두 평면의 설계 근거
([web-ros.md](web-ros.md)), IDL 필드([system_interfaces.md](system_interfaces.md)), 절차와
함정([운영 런북](../operations/master-pc-runbook.md)). 여기서 다시 쓰지 않고 가리킨다.

## 0. 한 장 그림

```text
════════════════════════════════════════════════════════════════════════════════════════════
 1. 장비
════════════════════════════════════════════════════════════════════════════════════════════
  Doosan M0609 + 제어기(2.12.1)      OnRobot RG2 + Compute Box           Intel RealSense D435i
  │ Ethernet · TCP/IP                 │ Ethernet · Modbus TCP              │ USB 3
  │ bringup host:=<ROBOT_CONTROLLER_IP>│ 파라미터 /onrobot/ip · /onrobot/port│ udev 심링크
  │        port:=12345                 │ (onrobot_rg_modbus_tcp)            │ /dev/video-rs-color · -depth
════════════════════════════════════════════════════════════════════════════════════════════
 2. 호스트  Ubuntu 24.04.4 · ROS 2 Jazzy · CycloneDDS 루프백(lo) 멀티캐스트 · 도메인 60(제어) / 160(관측) · Zero-copy 아님
════════════════════════════════════════════════════════════════════════════════════════════
  실행 워크스페이스 (라이브 프로세스의 AMENT_PREFIX_PATH 에 있는 것)
    ~/m0609_rg2_integration/install   dsr_* · onrobot_rg_* · m0609_rg2_bringup · m0609_rg2_moveit
    ~/rokey_p2_ws/install             rokey_p2_interfaces · rokey_p2_robot · rokey_p2_task (· rokey_p2_vision)
  참조 클론 (읽기 전용 — colcon build 대상이 아님)
    ~/Dev/reference/doosan-robot2-jazzy      두산 업스트림 @816ecb5 — 소스 감사 인용 기준
    ~/Dev/reference/m0609_rg2_integration    ROKEY-SPARK 통합 저장소 작업 클론(jazzy 브랜치)
    ~/cobot2_ws                              같은 포크의 옛 워크스페이스 — 라이브 경로에 없음
  호스트 프로세스
    ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real camera:=false
      /dsr01/controller_manager(ros2_control 100 Hz) /dsr01/dsr_controller2 /dsr01/joint_state_broadcaster
      /dsr01/m0609 /OnRobotRGControllerServer /robot_state_publisher /joint_state_publisher
      /gripper_joint_state_publisher /rviz2
    ros2 run rokey_p2_robot robot_control_node --params-file ros2/rokey_p2_bringup/config/default.yaml
      /robot_control_node (+ 같은 프로세스 안의 /dsr01/dsr_api = DSR_ROBOT2 파이썬 API 노드)
    ros2 run rokey_p2_task pick_and_place_worker -p handeye_yaml:=config/calibration/handeye_gripper2camera.yaml
      /pick_and_place_worker
════════════════════════════════════════════════════════════════════════════════════════════
 3. 컨테이너  저장소 루트 compose.yaml · ROS 서비스는 network_mode: host · ipc 지정 없음
════════════════════════════════════════════════════════════════════════════════════════════
  camera         realsense2_camera_node        → /camera/camera/* (color 1280x720x30, depth 848x480x30)
  vision         detection_node (YOLO26n)      → /rokey/detections 30 Hz · get_grasp_candidates(웹이 부름) · get_detection_pose(웹 클라이언트 없음)
  web-api        uvicorn main_ros @172.17.0.1:8000 (REST · WS 2 Hz) · 정지 시퀀스의 워커 = 프로세스 안 P&P 런(취소) · vision 은 인지 프로브
  stream-relay   도메인 60 → 160 단방향 (컬러 compressed 한 토픽)
  stream-gateway 160 구독 → MJPEG @172.17.0.1:8081 /stream/…
  docker-socket-proxy  haproxy @127.0.0.1:2375 → docker.sock:ro (inspect · stop 만)
  frontend       Next.js @127.0.0.1:3000 (bridge) → /api/* 는 :8000, /stream/* 는 :8081 로 프록시
  task-worker    정의만 (Exited 137 — 호스트 워커를 쓴다)
  robot-driver   compose 에 profiles: [real] 로 선언만 돼 있다 — 실습은 호스트 bringup 을 쓰므로 미기동
════════════════════════════════════════════════════════════════════════════════════════════
 4. 브라우저  http://localhost:3000 · 조회 X-View-Token · 운영 X-Operator-Token · 영상은 /stream 쿠키
════════════════════════════════════════════════════════════════════════════════════════════
```

## 1. 장비와 연결

| 장비 | 연결 | 호스트 쪽 끝 | 근거 |
| --- | --- | --- | --- |
| Doosan M0609 (제어기 소프트웨어 2.12.1) | Ethernet, TCP/IP | `bringup.launch.py mode:=real host:=<ROBOT_CONTROLLER_IP> port:=12345` → `dsr_hardware2`(ros2_control) | 프로세스 인자 · [doosan-m0609-rg2.md](../hardware/doosan-m0609-rg2.md) |
| OnRobot RG2 | Compute Box 경유 Ethernet, **Modbus TCP** | `/OnRobotRGControllerServer` (`onrobot_rg_control`, 파라미터 `/onrobot/ip`·`/onrobot/port`) | `ros2 param list /OnRobotRGControllerServer` |
| Intel RealSense D435i | USB 3 | udev 규칙 `/etc/udev/rules.d/99-rokey-realsense.rules` 가 `/dev/video-rs-color`·`/dev/video-rs-depth` 심링크를 만들고 `camera` 컨테이너가 그 둘만 `devices:` 로 받는다 | [compose.yaml](../../compose.yaml) `camera` · [host-setup.sh](../../scripts/host-setup.sh) |

RG2 는 툴 플랜지 I/O 도 RS-485 도 아니다. 그리퍼 명령은 DSR 제어기를 거치지 않고
OnRobot 서버 노드가 자체 Modbus TCP 로 보낸다([M17 기록](../../inbox/주제/마스터PC-작업기록/2026-09-07_1638_M17-RG2-open-close-실행.md)).

## 2. 호스트 계층

### 2-1. 워크스페이스와 참조 클론 — 무엇이 실제로 빌드되어 도는가

| 경로 | 무엇 | 빌드 명령(로그 원문) | 라이브에서 쓰는가 |
| --- | --- | --- | --- |
| `~/m0609_rg2_integration/` | ROKEY-SPARK `m0609_rg2_integration` 클론(`main` `e80512d`, 2026-08-11). `src/` = `doosan-robot2`(**ROKEY-SPARK 포크** `31750d6`) · `onrobot-ros2` · `m0609_rg2_bringup` · `m0609_rg2_moveit` | `colcon build --symlink-install` | **예.** bringup 이 뜨는 곳. dsr_*·onrobot_rg_*·bringup·moveit 전부 이 `install/` |
| `~/rokey_p2_ws/` | 저장소 `ros2/` 의 우리 패키지 산출물. 소스는 저장소, 산출물은 밖 | `colcon build --base-paths ~/Dev/ROKEY_P2_B2/ros2 --packages-select rokey_p2_interfaces rokey_p2_robot rokey_p2_task` | **예.** `robot_control_node`·`pick_and_place_worker`. `install.bak-*` 가 재빌드 이력 |
| `~/Dev/ROKEY_P2_B2/` | 애플리케이션 저장소. `src/`(웹 평면) · `ros2/`(노드) · `web/frontend/` · `services/`(stream) · `config/` · `docker/` · **루트 `compose.yaml`** | 컨테이너는 `docker compose build`, 노드는 위 colcon | **예.** compose 라벨 `working_dir` 와 노드 프로세스 인자가 이 경로 |
| `~/ROKEY_P2_B2/` | [CLAUDE.md](../../CLAUDE.md) 시작 선언·[런북](../operations/master-pc-runbook.md)·[housekeeping](../operations/master-pc-housekeeping.md) 이 적는 경로 | — | **이 기계에 없다**(09-10 `ls -d ~/ROKEY_P2_B2` → No such file). 그 문서들의 경로는 정정 후보(소유자: 작전 자리·마스터 세션). 여기서 빌드하지 않는다 |
| `~/Dev/reference/doosan-robot2-jazzy/` | DoosanRobotics 업스트림 클론 `@816ecb5`. 「드라이버가 실제로 무엇을 하는가」 인용 기준 | 없음 | **아니오.** 감사용([소스 감사](../hardware/doosan-robot2-source.md)) |
| `~/Dev/reference/m0609_rg2_integration/` | 같은 통합 저장소의 작업 클론, `jazzy` 브랜치 `d511d29`(09-10 10:32) | 없음 | **아니오.** 21 mm 패치의 되돌림이 여기 기록됨(§5-3) |
| `~/cobot2_ws/` | 같은 포크(`31750d6`)의 옛 워크스페이스 | (과거) | **아니오.** 어느 라이브 프로세스의 경로에도 없음 |
| `~/reference/` | `~/Dev/reference/` 와 같은 내용의 사본(통합 저장소 클론만 없음) | 없음 | 아니오 |

포크와 업스트림의 차이는 `README.md` 와 `dsr_common2/imp/DSR_ROBOT2.py` 6줄뿐이다
(`git -C ~/m0609_rg2_integration/src/doosan-robot2 diff --stat 816ecb5`).

[소스 감사 문서](../hardware/doosan-robot2-source.md)는 「참조 = `~/reference/doosan-robot2-jazzy`(업스트림, 읽기 전용) ·
빌드본 = `~/cobot2_ws/src/doosan-robot2`(포크)」로 적는다. **참조 클론이 읽기 전용이고 빌드본이 포크라는 것은
그대로 맞다.** 다만 같은 포크 체크아웃이 `~/cobot2_ws/src` 와 `~/m0609_rg2_integration/src` 두 곳에 있고(둘 다
`31750d6`), **09-10 라이브 bringup 이 소싱한 install 은 `~/m0609_rg2_integration`** 이다 — 그 문서의 「빌드본」
경로는 정정 후보다(소유자: 그 문서를 쓴 세션. 여기서는 고치지 않는다).

**다시 재는 법**
```bash
tr '\0' '\n' < /proc/$(pgrep -f 'bringup.launch.py' | head -1)/environ | grep ^AMENT_PREFIX_PATH= | tr ':' '\n'
for d in ~/m0609_rg2_integration/src/doosan-robot2 ~/cobot2_ws/src/doosan-robot2 ~/Dev/reference/doosan-robot2-jazzy; do git -C $d log -1 --format="$d %h %cs"; git -C $d remote get-url origin; done
head -1 ~/rokey_p2_ws/log/latest_build/logger_all.log
```

### 2-2. 호스트 프로세스와 노드

| 시작 명령(관측) | 노드 | 하는 일 | 파라미터·입력 |
| --- | --- | --- | --- |
| `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real host:=<IP> port:=12345 camera:=false` | `/dsr01/controller_manager` `/dsr01/dsr_controller2` `/dsr01/joint_state_broadcaster` `/dsr01/m0609` | ros2_control 루프(`dsr_controller2.yaml update_rate: 100`, 실측 `/dsr01/joint_states` 100.0 Hz). DSR 서비스 `/dsr01/dsr_controller2/{motion/*, system/*}` 를 연다 | 제어기 IP·포트는 launch 인자, 저장소에 없음 |
| 〃 | `/OnRobotRGControllerServer` | Modbus TCP 로 RG2 구동. `/onrobot/sendCommand`(`onrobot_rg_msgs/SetCommand`) · `/onrobot/status`(`diagnostic_msgs/DiagnosticStatus`) · `/onrobot_joint_states` | `/onrobot/{ip,port,gripper,control,offset,changer_addr}` |
| 〃 | `/robot_state_publisher` `/joint_state_publisher` `/gripper_joint_state_publisher` `/rviz2` | URDF(`m0609_rg2_bringup`, **origin/main 값, 21 mm 보정 없음**) 로 `/tf`·`/tf_static`. RViz 는 launch 기본 `rviz:=true` | `install/m0609_rg2_bringup/share/.../rviz/default.rviz` |
| `ros2 run rokey_p2_robot robot_control_node --ros-args --params-file ~/Dev/ROKEY_P2_B2/ros2/rokey_p2_bringup/config/default.yaml` | `/robot_control_node` **와 `/dsr01/dsr_api`**(같은 프로세스가 `rclpy.create_node("dsr_api", namespace=robot_id)` 로 만든 DSR_ROBOT2 API 노드) | DSR 접근의 단일 진입점. 구독 `/dsr01/joint_states` `/onrobot/status` `/rokey/robot/command` `/tf` `/tf_static`(용도: [latest_tool.py](../../ros2/rokey_p2_robot/rokey_p2_robot/latest_tool.py) 가 **플랜지 자세 base←tool0** 을 최신 시각으로 읽어 벤더 posx 가 없을 때 ZYZ 자세를 채우는 폴백 — **카메라→base 파지 변환용이 아니다**). 발행 `/rokey/robot/{snapshot, command_result, move_stop_result}`. 서비스 `/robot_control_node/{move_line, gripper_command, emergency_stop}`. 클라이언트 `/dsr01/dsr_controller2/{motion/move_stop, system/get_robot_state, system/servo_off}` · `/onrobot/sendCommand`. 모션은 [dsr.py](../../ros2/rokey_p2_robot/rokey_p2_robot/dsr.py)(`amovel`·`move_home`·`jog`) → `/dsr01/dsr_api` 의 클라이언트 `/dsr01/dsr_controller2/motion/{move_line, move_home}` | [default.yaml](../../ros2/rokey_p2_bringup/config/default.yaml) |
| `ros2 run rokey_p2_task pick_and_place_worker --ros-args -p handeye_yaml:=~/Dev/ROKEY_P2_B2/config/calibration/handeye_gripper2camera.yaml` | `/pick_and_place_worker` | 구독 `/rokey/robot/snapshot`(`tcp_mm_deg` = `get_current_posx`). 서비스 `/rokey/task/execute_motion_stage`. 클라이언트 `/robot_control_node/move_line`. **카메라→base 는 촬영 시점 posx 를 동결해 hand-eye YAML 과 곱한다. TF 조회가 아니다**([ADR 0004](../adr/0004-pick-and-place-execution-model.md) §4) | [worker.py](../../ros2/rokey_p2_task/rokey_p2_task/worker.py) |

저장소의 [rokey_p2_bringup/launch/bringup.launch.py](../../ros2/rokey_p2_bringup/launch/bringup.launch.py)
는 `detection_node`·`voice_node`·`robot_control_node` 셋을 한 launch 에 두지만, **마스터 PC 는
그렇게 띄우지 않는다**: `detection_node` 는 `vision` 컨테이너, `robot_control_node` 와 워커는
호스트 `ros2 run`, `voice_node` 는 미기동(그래프 60 에 없음). 호스트 세 프로세스의 env 는
`ROS_DOMAIN_ID=60 · RMW_IMPLEMENTATION=rmw_cyclonedds_cpp · ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ·
CYCLONEDDS_URI=file://~/.config/cyclonedds/cyclonedds.xml` 이다.

**[system_interfaces.md](system_interfaces.md) §6-1 의 「모션 스테이지 … TF `@stamp` → move_line」과 §6-3 의
「`tcp_handeye` 는 worker 에 안 붙었다 · 라이브 경로는 `/tf` @stamp」는 #690(09-10 12:18 머지) 이전 서술이다.**
현행 라이브 워커는 [tcp_handeye.py](../../ros2/rokey_p2_robot/rokey_p2_robot/tcp_handeye.py) 의 posx × hand-eye YAML
경로를 쓰고 `/tf` 를 읽지 않는다(위 표·§4-2). 이 항목에 한해 이 문서의 실측이 최신이며, §6 은 같은 4인 합의
영역이라 여기서 고치지 않고 정정 후보로 남긴다.

**다시 재는 법**
```bash
ps -eo pid,lstart,cmd | grep -E '[r]os2 (launch|run)|[r]obot_state_publisher|[O]nRobot|[r]viz2'
ros2 node list; ros2 node info /robot_control_node; ros2 node info /pick_and_place_worker
ros2 topic hz /dsr01/joint_states --window 60
```

### 2-3. DDS — 두 판본의 설정과 두 도메인

| 항목 | 값 | 어디에 |
| --- | --- | --- |
| 제어 평면 도메인 | **60** (마스터 PC compose 스택 + 호스트 로봇 노드) | `.env` `ROS_DOMAIN_ID=60`, 배정표는 [web-ros.md §4-1](web-ros.md) |
| 관측 평면 도메인 | **160** = 60 + `OBSERVE_DOMAIN_OFFSET` 100 (relay 가 발행, gateway 가 구독) | `.env` `OBSERVE_DOMAIN_OFFSET=100` |
| 컨테이너 DDS 설정 | [config/cyclonedds/cyclonedds.xml](../../config/cyclonedds/cyclonedds.xml) — `lo` 고정 멀티캐스트, `SocketReceiveBufferSize min=64MB`. 모든 ROS 컨테이너에 `:ro` 마운트, 없으면 [ros-entrypoint.sh](../../docker/ros-entrypoint.sh) 가 exit 3 | compose `x-ros-common` |
| 호스트 DDS 설정 | `~/.config/cyclonedds/cyclonedds.xml` — 저장소 판본과 **다른 파일**(스키마 헤더·`priority="default"`·`SocketSendBufferSize` 가 더 있음). 건드리지 않는다(§4-1) | 호스트 셸 `CYCLONEDDS_URI` |
| 두 번째 자물쇠 | `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` (컨테이너 env 와 호스트 셸 둘 다) | compose `x-ros-env` |
| 커널 전제 | `net.core.rmem_max >= 64 MiB`. 미달이면 one-shot `dds-check` 가 스택 기동을 거부 | [host-setup.sh](../../scripts/host-setup.sh) |

「Zero-copy」가 아니다. 컨테이너와 호스트는 같은 커널의 loopback UDP 멀티캐스트로 붙고,
공유메모리 전송(iceoryx)은 설정에 없다. `network_mode: host` 를 쓰는 이유는 성능이 아니라
**bridge 네트워크에서는 `lo` 고정 DDS 발견이 성립하지 않기 때문**이다(compose 머리말 주석).

## 3. 컨테이너 계층

`compose.yaml` 은 **저장소 루트**에 하나뿐이다(`docker/` 에는 Dockerfile 만). 기동은
[scripts/compose-up.sh](../../scripts/compose-up.sh) 로만 한다 — `(--profile real)` XOR
`(ROKEY_COMPOSITION=main_ros)` 가드와 `ROBOT_STACK=host` 를 여기서만 검사할 수 있다.

| 서비스 | 컨테이너 이름 | 이미지(base) | 네트워크 | 마운트·볼륨 | 프로세스 | 포트 |
| --- | --- | --- | --- | --- | --- | --- |
| `dds-check` | — | `busybox:1.36` | host | — | `sysctl rmem_max` 검사 후 종료(Exited 0) | — |
| `camera` (profile `camera`) | `rokey_p2_b2-camera-1` | [camera.Dockerfile](../../docker/camera.Dockerfile) (`ros:jazzy-ros-base`) | host | `cyclonedds.xml` · [d435i.yaml](../../config/camera/d435i.yaml) → `/etc/rokey/d435i.yaml` · `devices: /dev/video-rs-color, -depth` | `realsense2_camera_node --params-file /etc/rokey/d435i.yaml` (color 1280x720x30 · depth 848x480x30 · align · **`publish_tf: false`**) · healthcheck [frame_health.py](../../docker/frame_health.py) `--max-age 3` | — |
| `vision` | **`vision`**(container_name 고정) | [vision.Dockerfile](../../docker/vision.Dockerfile) (`ros:jazzy-ros-base-noble`, CUDA `NVIDIA_VISIBLE_DEVICES=0`) | host | `cyclonedds.xml` · **named volume `models:/models`**(`best.pt`) · `default.yaml` 은 이미지에 구움(`/opt/rokey_ws/config/default.yaml` ← [ros2/rokey_p2_bringup/config/default.yaml](../../ros2/rokey_p2_bringup/config/default.yaml)) | `ros2 run rokey_p2_vision detection_node` — YOLO26n(`model_version ba841bc0b9bd+pt`, [MANIFEST](../../models/MANIFEST.md)) · `/rokey/detections` 30 Hz · 서비스 `/rokey/vision/{get_grasp_candidates, get_detection_pose}` · env `ROKEY_SNAP_SOLVE: ${ROKEY_SNAP_SOLVE:-1}` | — |
| `web-api` | `rokey_p2_b2-web-api-1` | [api.Dockerfile](../../docker/api.Dockerfile) (`ros:jazzy-ros-base`, `pip install .` + `rokey_p2_interfaces` colcon) | host | `cyclonedds.xml` · [config/pick_and_place.yaml](../../config/pick_and_place.yaml) · `config/local/`(실측값) · named volume `data:/data`(sqlite 승인 큐) | `uvicorn rokey_p2.api.main_ros:app --host 172.17.0.1 --port 8000 --workers 1` · env `DOCKER_HOST=tcp://127.0.0.1:2375`, 토큰 셋, `ROKEY_*` 운영값(§5) | **172.17.0.1:8000** (docker0 게이트웨이. LAN 도 loopback 도 아님) |
| `stream-relay` | `rokey_p2_b2-stream-relay-1` | [stream.Dockerfile](../../docker/stream.Dockerfile) (`services/stream_relay/rokey_p2_stream`) | host | `cyclonedds.xml` · [stream_topics.yaml](../../config/stream_topics.yaml) | `python3 -m rokey_p2_stream.relay` — 60 → 160 단방향, 토픽은 `/camera/camera/color/image_raw/compressed` 하나 | — |
| `stream-gateway` | `rokey_p2_b2-stream-gateway-1` | 〃 (`services/stream_gateway/rokey_p2_stream`) | host | 〃 | `python3 -m rokey_p2_stream.gateway` — 160 구독 → MJPEG, `STREAM_BIND` 기본 `172.17.0.1:8081`, 쿠키 세션(`STREAM_COOKIE_SECRET`) | **172.17.0.1:8081** |
| `docker-socket-proxy` | `rokey_p2_b2-docker-socket-proxy-1` | `haproxy:3.2-alpine` | bridge `supervisor` | `/var/run/docker.sock:ro` · [haproxy.cfg](../../docker/socket-proxy/haproxy.cfg) | 허용 둘뿐: `GET /containers/{name}/json`, `POST /containers/{name}/stop`. 나머지 403 | **127.0.0.1:2375** |
| `frontend` | `rokey_p2_b2-frontend-1` | [frontend.Dockerfile](../../docker/frontend.Dockerfile) (`node:22-alpine`) | **bridge** + `extra_hosts: host.docker.internal:host-gateway` | — | Next.js 14.2 / React 18.3. [next.config.js](../../web/frontend/next.config.js) 가 `/api/*` → `http://host.docker.internal:8000`, `/stream/*` → `http://host.docker.internal:8081` 로 프록시 | **127.0.0.1:3000** |
| `task-worker` | — | [task.Dockerfile](../../docker/task.Dockerfile) | host | `handeye_gripper2camera.yaml` | 정의만. 마스터 PC 는 `ROBOT_STACK=host` 라 **호스트 워커**를 쓰고 이 컨테이너는 Exited 137 | — |
| `robot-driver` (profile `real`) | — | [robot.Dockerfile](../../docker/robot.Dockerfile) | host | — | 정의만. bringup 은 호스트에서 뜨므로 이 profile 을 켜지 않는다 | — |

이 표에 없는 `portainer` 컨테이너는 팀원 개인 도구이지 스택이 아니다.

### 3-1. 관리 워커와 안전 정지 사슬

정지 순서(비상정지 → 관리 워커 확인 → 워커 종료 → idle, [overview.md](overview.md))의 「워커」는
두 가지로 갈라져 있다.

- **정지 시퀀스가 종료하는 워커** = `web-api` 프로세스 안에서 도는 **P&P 런**(asyncio task).
  `PickAndPlaceTaskSupervisor` 가 취소한다. 컨테이너가 아니라서 `vision`·task worker·로봇 노드는
  그대로 남고, 비상정지 뒤에도 모션을 계속 명령할 수 있는 유일한 주체만 끊긴다.
- **클릭 게이트가 「살아 있는가」를 묻는 인지 워커** = `vision` 컨테이너(`MANAGED_WORKER`).
  [DockerProcessSupervisor](../../src/rokey_p2/adapters/docker/supervisor.py) 가 `127.0.0.1:2375` 의
  haproxy 를 거쳐 `inspect` 만 부른다(`stop` 경로는 허용 목록에 남아 있으나 이 조합은 호출하지 않는다).

09-10 15:2x 까지는 둘 다 `vision` 이었다. 그래서 운영자가 실행 중인 파지를 끊으려 「런타임 중지」를
누를 때마다 `POST /containers/vision/stop` 이 나갔고(socket-proxy 로그 14:31:21·15:21:19), 다음 클릭은
`perception_stopped` 로 거절됐다([09-10 기록](../../inbox/주제/마스터PC-작업기록/2026-09-10_1247_잡기-기동-불가-런타임-failed-잠김-진단-복구.md) §3).
`POST /api/runtime/stop` 은 여전히 **MoveStop 을 때리는** 안전 정지이지, 잠긴 런타임을 푸는 단추가
아니다 — 다만 성공(DONE)한 런은 스스로 idle 로 돌아오므로 누를 이유가 줄었다.

**다시 재는 법**
```bash
docker compose ps -a --format 'table {{.Service}}\t{{.State}}\t{{.Status}}'
docker inspect vision --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E 'ROS_DOMAIN|SNAP'
docker compose config | grep -nE 'network_mode|ports:|container_name|- \./|models:'
```

## 4. 통신 — 토픽·서비스·HTTP·WS 와 클릭 한 번의 호출 사슬

### 4-1. 그래프 60 에서 실제로 보이는 이름

| 종류 | 이름 | 타입 | 누가 내고 누가 받나 |
| --- | --- | --- | --- |
| 토픽 | `/camera/camera/color/image_raw`(+`/compressed`) · `/camera/camera/aligned_depth_to_color/image_raw` · `/camera/camera/color/camera_info` | sensor_msgs | camera → vision(둘 다) · relay(compressed) |
| 토픽 | `/rokey/detections` | `rokey_p2_interfaces/DetectionArray` | vision → web-api `RosGateway`. `detection_id = {sec}.{nanosec}:{index}` |
| 토픽 | `/rokey/robot/snapshot` | `rokey_p2_interfaces/RobotSnapshot` | robot_control_node → web-api `RosRobotLink`, worker(`tcp_mm_deg`) |
| 토픽 | `/rokey/robot/command` · `/rokey/robot/command_result` · `/rokey/robot/move_stop_result` | `RobotCommand` / `RobotCommandResult` | web-api `RosRobotControl` → robot_control_node → 결과 회신(home·jog·stop) |
| 토픽 | `/dsr01/joint_states`(100 Hz) · `/dsr01/error` · `/onrobot/status` · `/onrobot_joint_states` · `/tf` · `/tf_static` | 표준 | 드라이버들 → robot_control_node(`/tf` 는 플랜지 자세 폴백용, `latest_tool.py`) · RViz. 파지 변환은 `/tf` 를 읽지 않는다 |
| 서비스 | `/rokey/vision/get_grasp_candidates` | [GetGraspCandidates.srv](../../ros2/rokey_p2_interfaces/srv/GetGraspCandidates.srv) | web-api `RosGraspPlanner` → vision. **P&P 의 3D 는 이 응답의 pose 하나뿐이다** |
| 서비스 | `/rokey/vision/get_detection_pose` | [GetDetectionPose.srv](../../ros2/rokey_p2_interfaces/srv/GetDetectionPose.srv) | vision 노드가 열어 두는 서비스. **웹 평면(`src/rokey_p2/`)에 클라이언트가 없다**(09-10 grep 0건). 응답 z 는 ROI 중앙값(결정 25·M14). 파지용 두 번째 3D 경로로 붙이지 않는다 |
| 서비스 | `/rokey/task/execute_motion_stage` | [ExecuteMotionStage.srv](../../ros2/rokey_p2_interfaces/srv/ExecuteMotionStage.srv) | web-api `RosMotionExecutor` → worker |
| 서비스 | `/robot_control_node/move_line` · `/robot_control_node/gripper_command` · `/robot_control_node/emergency_stop` | [MoveLine.srv](../../ros2/rokey_p2_interfaces/srv/MoveLine.srv) · [GripperCommand.srv](../../ros2/rokey_p2_interfaces/srv/GripperCommand.srv) · `std_srvs/Trigger` | worker → move_line · web-api `RosGripper` → gripper_command · web-api `RosRobotSafety` → emergency_stop |
| 서비스 | `/dsr01/dsr_controller2/{motion/move_line, motion/move_stop, motion/move_home, system/get_robot_state, system/servo_off}` | dsr_msgs2 | robot_control_node(직접 또는 `/dsr01/dsr_api` 경유) → 두산 컨트롤러 노드 |
| 서비스 | `/onrobot/sendCommand` · `/onrobot/pose` · `/onrobot/restartPower` | `onrobot_rg_msgs/SetCommand` 등 | robot_control_node → OnRobot 서버 |
| HTTP | `/api/health` `/api/runtime` `/api/robot` `/api/robot/commands` `/api/runtime/stop` `/api/tasks/pick_and_place` `/api/review-queue(…/decision)` `/api/rules` `/api/dialog/turns` `/api/stream-session` | 정본 [shared/openapi.yaml](../../shared/openapi.yaml) · [shared/types.ts](../../shared/types.ts). 핸들러는 [app.py](../../src/rokey_p2/api/app.py) | frontend → web-api. 조회 `X-View-Token`, 쓰기 `X-Operator-Token`. 경로를 보태면 OpenAPI 부터 |
| WS | `/api/ws/telemetry` | [telemetry.py](../../src/rokey_p2/api/telemetry.py) `TELEMETRY_INTERVAL_SECONDS = 0.5`(2 Hz) | web-api → frontend. **서버 푸시 전용** — rosbridge 식 `subscribe`·`advertise`·`call_service` 는 거절([bridge_ops.py](../../src/rokey_p2/api/bridge_ops.py)) |
| MJPEG | `/stream/camera.camera.color.image_raw.compressed` | [stream.ts](../../web/frontend/lib/stream.ts) `streamPath()` | gateway → 브라우저(`Path=/stream` 쿠키) |

웹 평면(`src/rokey_p2/`)은 `MoveLine` 을 import 하지도 그 경로 문자열을 쓰지도 않는다
(CI 불변식, [ADR 0004](../adr/0004-pick-and-place-execution-model.md) §6-1). HTTP·WS 필드의
정본은 [shared/](../../shared/README.md)(`openapi.yaml`·`bridge-types.ts`) 와
[web-practice 계약](../contracts/web-practice.md) 이다.

### 4-2. 클릭 한 번이 제어기까지 가는 길 (2026-09-10 코드 기준)

```text
브라우저  상자 클릭 = detection_id 선택 (DetectionRegistry TTL 60 s — 현행 .env 관측값. 웹 TTL 과 비전 깊이 창을 한 숫자로 묶을지는 미결)
   │  「잡기 시작」 → POST /api/tasks/pick_and_place {detection_id, motion_profile?}   ← 클릭이 아니라 버튼이 POST
   ▼
web-api   게이트: runtime IDLE · robot CONNECTED · not MOVING · grip_force 3~40 N · snapshot robot_state == 1
   │  PLAN: RosGraspPlanner ── /rokey/vision/get_grasp_candidates(detection_id, max_age_ms) ──► vision
   │        snap_solve 켜짐: 이 호출 시점의 최신 RGB-D 한 장으로 계획 (클릭 시점이 아님). 파라미터가 False 여도 컨테이너 env ROKEY_SNAP_SOLVE=1 이면 OR 로 켜짐
   │        꺼짐: detection_id 의 stamp 로 3 s 히스토리 조회 → 사람 지연이 「후보 0개」로 나타남
   │        플래너: 책상 제거(RANSAC) → 5 mm 격자 → 뼈대 → 180° 직경(antipodal) → 점수. wire 라벨은 v1 `geometry-1d-pca-rg2`
   │        후보 0개: 14:36 재빌드본(#694 포함)부터 런타임이 idle 로 돌아온다. 14:36 이전 배포본은 FAILED 로 잠겼다
   │                 (09-10 오전 세 번 재현). 성공 뒤 running 잔류는 남아 있다(결정 대기, §6-6)
   │  단계마다 RosMotionExecutor ── /rokey/task/execute_motion_stage ──► pick_and_place_worker
   │                                  워커: 요청 stamp 가 (0,0) 이면 거절. 그 stamp 의 첫 단계에서 posx 를 동결(FrozenPosx)하고
   │                                        카메라 pose × (동결 posx × hand-eye YAML) → base pose. stamp 는 TF 조회 키가 아니라 동결 키
   │                                  ── /robot_control_node/move_line ──► robot_control_node
   │                                       dsr.py amovel ── /dsr01/dsr_api ── /dsr01/dsr_controller2/motion/move_line ──► 제어기
   │  그리퍼 단계 RosGripper ── /robot_control_node/gripper_command ──► robot_control_node ── /onrobot/sendCommand ──► Compute Box
   │  순서(SAFE_STEP): APPROACH → PRE_CLOSE → DESCEND → GRIP → LIFT(base +Z 50 mm, #678). place_pose_mm 가 null 이면 LIFT 뒤 DONE(든 채)
   │  놓기가 설정되면: TRANSFER → PLACE_ABOVE(= place + place_above_mm, base +Z) → PLACE(하강 법칙 0.4) → RELEASE → RETRACT
   │                 → home_after_place 면 HOME(allowlist home, STANDBY 대기) → DONE. 놓기 쪽은 safe 와 fly_in 이 같다(겹칠 그리퍼 동작이 없다).
   │                 워커는 놓기 좌표를 web-api 와 같은 config/local/pick_and_place.local.yaml 에서 요청마다 읽는다(파라미터 pnp_yaml)
   │  범례: 위는 런타임 스텝 이름(RuntimeSnapshot.step)이다. ExecuteMotionStage.srv 의 stage 는 pre_grasp · grasp · lift ·
   │        place_above · place · retract 여섯뿐 — APPROACH=pre_grasp, DESCEND=grasp, LIFT=lift. PRE_CLOSE 와 GRIP 은
   │        그리퍼 단계라 stage 가 아니다(.srv 에 보태지 않는다)
   ▼
피드백   robot_control_node 가 /dsr01/joint_states + /onrobot/status → /rokey/robot/snapshot → web-api → WS 2 Hz
         gripper_command 응답(width_m · grip_detected) → GraspObservation → WS `grasp`
정지     웹 「정지」 = /rokey/robot/command(stop) → MoveStop.  POST /api/runtime/stop = 비상정지 + 프로세스 안 P&P 런 취소 → idle. vision 은 내리지 않음(§3-1)
```

## 5. 설정·비밀·실측값이 있는 자리

### 5-1. 저장소 안 (Git 추적)

| 파일 | 무엇 |
| --- | --- |
| [compose.yaml](../../compose.yaml) | 서비스 정의. `${VAR:?}` 가드 때문에 `.env` 없이는 렌더링이 안 된다 |
| [.env.example](../../.env.example) | 키 이름과 근거. 값은 `.env`(미추적) |
| [config/cyclonedds/cyclonedds.xml](../../config/cyclonedds/cyclonedds.xml) | 컨테이너 DDS 단일 소스 |
| [config/camera/d435i.yaml](../../config/camera/d435i.yaml) | 캘리브레이션 프로파일 = 추론 프로파일. 바꾸면 hand-eye·depth 무효 |
| [config/stream_topics.yaml](../../config/stream_topics.yaml) | 릴레이할 토픽 목록(현재 하나) |
| [config/pick_and_place.yaml](../../config/pick_and_place.yaml) | 파지 설정의 **키와 null**. 숫자는 로컬 오버레이 |
| [config/calibration/handeye_gripper2camera.yaml](../../config/calibration/handeye_gripper2camera.yaml) | `frames: gripper->camera`(gripper = 두산 TCP), `~/rokey_calib/T_gripper2camera.npy` 에서 [handeye_npy_to_yaml.py](../../scripts/handeye_npy_to_yaml.py) 로 옮긴 것. 원시 `.npy` 는 커밋하지 않고 sha256 만 |
| [ros2/rokey_p2_bringup/config/default.yaml](../../ros2/rokey_p2_bringup/config/default.yaml) | `robot_control_node`·`detection_node` 파라미터(vision 이미지에도 구움) |
| [models/MANIFEST.md](../../models/MANIFEST.md) | 가중치의 sha256·클래스·export 형식. 파일 자체는 없음 |
| [docker/socket-proxy/haproxy.cfg](../../docker/socket-proxy/haproxy.cfg) | web-api 가 도커 데몬에 할 수 있는 일 둘 |

### 5-2. 저장소 밖 (마스터 PC 에만)

| 자리 | 무엇 | 주의 |
| --- | --- | --- |
| `~/Dev/ROKEY_P2_B2/.env` | `ROS_DOMAIN_ID=60` `OBSERVE_DOMAIN_OFFSET=100` `ROKEY_COMPOSITION=main_ros` `ROBOT_STACK=host` `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS=20` `ROKEY_SNAPSHOT_STALE_AFTER_SECONDS=3` `ROKEY_DETECTION_TTL_SECONDS=60` `STREAM_COOKIE_SECURE=0` + 토큰 셋(`ROKEY_OPERATOR_TOKEN` `ROKEY_VIEW_TOKEN` `STREAM_COOKIE_SECRET`). `ROKEY_SNAP_SOLVE` 는 **없다**(compose 기본 1 이 대신 든다) | 토큰은 기록에 `<TOKEN>` |
| `~/Dev/ROKEY_P2_B2/config/local/pick_and_place.local.yaml` | 속도·가속·힘·`place_pose_mm: null` 실측값. 로더가 있으면 이것을 읽는다([config/local/README.md](../../config/local/README.md)) | 좌표·힘 값을 문서에 옮기지 않는다 |
| `~/rokey_calib/T_gripper2camera.npy` | hand-eye 원시 행렬 | 커밋 금지, sha256 만 |
| docker named volume `models` | `best.pt` (`ba841bc0b9bd…`, 5,419,269 bytes) | 이미지에 굽지 않는다 |
| docker named volume `data` | `/data/rokey_p2.db` 승인 큐·규칙 (sqlite, WAL) | `compose down -v` 가 지운다 |
| `/etc/udev/rules.d/99-rokey-realsense.rules` (+ `99-realsense-libusb.rules`) | `/dev/video-rs-color`·`-depth` 심링크 | `host-setup.sh` 가 설치 |
| `~/.config/cyclonedds/cyclonedds.xml` | 호스트 셸의 DDS 설정 | 저장소 판본과 다름. 손대지 않음 |
| `~/.ros/log/` · `docker logs <컨테이너>` | 호스트 노드 로그 · 컨테이너 로그 | 앱 로거는 uvicorn 접근 로그와 달리 컨테이너 로그에 안 찍힌다(09-10 관측) |
| launch 인자 `host:=<ROBOT_CONTROLLER_IP>` | 제어기 주소 | 내부 IP — 저장소·기록에 쓰지 않는다 |

### 5-3. 21 mm 브래킷 보정은 어디에 있는가 — URDF 가 아니다

09-09 접촉 측정으로 `tool0_to_bracket` 평행이동이 약 21 mm 어긋난 것을 찾았고
([패치 원문](../../inbox/주제/마스터PC-작업기록/2026-09-09_handeye-urdf-21mm.patch.txt),
[T-SAFE 기록](../../inbox/주제/마스터PC-작업기록/2026-09-09_1900_T-SAFE-실습-교정값-전체와-재발방지.md)),
`~/Dev/reference/m0609_rg2_integration` 에 `b03cdf6` 으로 넣었다가 **09-10 10:32 `d511d29` 에서
되돌렸다** — 「URDF 는 로컬에서 손대지 않고 무조건 origin/main 과 맞춘다. 보정은 URDF 가 아닌
곳에서 실린다」(임재범 지시). 라이브 `robot_state_publisher` 의 URDF 에도 그 값이 없다. 값 자체는
브랜치 `fix/handeye-bracket-21mm` 와 `b03cdf6` 에만 남아 있다. 지금 파지 좌표를 만드는 변환은
§2-2 워커의 posx × YAML 이고, **그 YAML 에 보정이 이미 실려 있다.** 09-10 14:4x 대조: YAML(09-02 캘리브레이션,
20 표본)의 카메라 위치를 TCP 프레임에서 URDF 체인과 견주면 **패치 전 URDF 와는 가로 20.8 mm, 패치 후 URDF 와는
2.2 mm** 차이다(회전 잔차 1.0°, 추정 TCP 오프셋 236 mm 는 큐 53 의 「약 240 mm」와 맞는다). 즉 09-09 접촉 측정이
찾은 δ_tool0 = (0, −18.4, +13.2) mm 는 URDF 가 아니라 **측정값인 YAML 쪽에 들어 있고**, URDF 를 되돌린 것은 파지
좌표를 바꾸지 않는다. 가정 둘: TCP 는 접근축 위에 있다, YAML 의 카메라 프레임은 컬러 광학 프레임이다. 행렬 값은
[YAML](../../config/calibration/handeye_gripper2camera.yaml) 에 있고 여기 옮기지 않는다.

> [!WARNING]
> **YAML 과 `/tf` 를 겹쳐 곱하지 않는다.** YAML 의 `gripper` 는 두산 **TCP**(컨트롤러에 설정된 툴 중심점,
> `get_current_posx` 가 돌려주는 자세의 원점)이고, `/tf` 의 `tool0` 은 팔 끝 **플랜지면**이다. 둘 사이 간격은
> 약 240 mm(큐 53; 09-10 대조의 추정치 236 mm). TF 조회 위에 YAML 을 합성하면 그 오프셋이 두 번 들어간다 —
> [ADR 0004](../adr/0004-pick-and-place-execution-model.md) §4 의 금지 항목이고,
> [tcp_handeye.py](../../ros2/rokey_p2_robot/rokey_p2_robot/tcp_handeye.py) 머리말이 같은 말을 적는다.

**다시 재는 법**
```bash
ros2 param get /robot_state_publisher robot_description | grep -c -- '-0.0184'     # 0 이면 미반영
git -C ~/Dev/reference/m0609_rg2_integration log --format='%h %ci %s' -3
ros2 run tf2_ros tf2_echo tool0 camera_color_optical_frame      # URDF 체인. YAML 과 TCP 프레임에서 견준다(§5-3 수치의 입력)
```

## 6. 기동·정지·복구 — 순서만. 절차의 함정은 런북

1. **호스트 전제**: [host-setup.sh](../../scripts/host-setup.sh)(rmem_max ≥ 64 MiB, udev). 로그인 셸의
   `ROS_AUTOMATIC_DISCOVERY_RANGE` 가 `SUBNET` 이면 DSR 셸에서 `LOCALHOST` 로 export(런북 §4-7).
2. **로봇 스택(호스트)**: `source ~/m0609_rg2_integration/install/setup.bash` 뒤
   `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real host:=<IP> port:=12345 camera:=false`.
   실기 통전·서보 온·복구 판정은 [필드 SOP](../operations/field-sop.md) 와 런북 §5 를 따른다.
3. **우리 노드(호스트)**: `source ~/rokey_p2_ws/install/setup.bash` 뒤 `robot_control_node` 와
   `pick_and_place_worker` 를 §2-2 의 인자로 띄운다. 재빌드는 §2-1 의 colcon 명령, 재기동 전
   [ros_orphans.py](../../scripts/ros_orphans.py) 로 고아 노드를 확인한다(0909 §16: 이름이 겹치면
   `_bind_dsr()` 데드락).
4. **컨테이너**: `ROBOT_STACK=host scripts/compose-up.sh --profile camera`(`.env` 에
   `ROKEY_COMPOSITION=main_ros`). `robot_control_node` 를 재시작했으면 `web-api` 도 재시작(런북 5-16).
5. **회차 전 점검**: [preflight.sh](../../scripts/preflight.sh) — git 뒤처짐·고아 노드·bringup·컨테이너를
   30초에 본다. 관측 한 사이클은 [run_e2e_practice_demo.py](../../scripts/run_e2e_practice_demo.py)
   (`--execute` 없이는 모션을 보내지 않는다).
6. **복구**: 런타임이 `failed`(14:36 이전 배포본의 후보 0개) 또는 `running`(성공 뒤 잔류 — DONE 이 idle 을 발행하는 판 이전) 에 걸려 클릭·`home` 이 409 면 `docker compose restart web-api`
   (약 16 s, 로봇 무접촉). `POST /api/runtime/stop` 은 §3-1 대로 비상정지 뒤 P&P 런만 취소하고 vision 은 내리지 않는다. compose env 를 바꾼
   서비스는 `restart` 가 아니라 `docker compose up -d <서비스>` 라야 새 env 가 들어간다.

## 7. 배포 상태 스냅샷 — 2026-09-10 동결 기준 (14:55 KST 재실측; 이 절만 날마다 낡는다)

**현재 상태의 정본은 [master-pc-status.md](../operations/master-pc-status.md) 와
[작업기록](../../inbox/주제/마스터PC-작업기록/README.md) 이다.** 이 절은 09-10 동결 시점의 **고정 기록**이라
갱신하지 않으며, 지금 상태로 읽지 않는다 — 값이 아니라 절 끝의 「다시 재는 법」을 쓴다.

코드 동결(09-10 14:00) 직후의 상태다. 14:36 에 마스터(클로드) 세션이 `main` 작업트리(`0a6b56f`)에서
`web-api`·`frontend` 를 재빌드하고 셋을 재생성했다(compose 라벨 `working_dir` 로 확인). 12:24 빌드본
`c4c66bdc0d78` 은 한 번도 기동되지 않은 채 대체됐다.

| 무엇 | 도는 것 | `origin/main`(`0a6b56f`)과의 거리 |
| --- | --- | --- |
| `web-api` 컨테이너 | 14:36 재생성, 이미지 `141753e6056a`(14:36 빌드). **설치된 `rokey_p2` 가 `origin/main` 과 파일 단위로 동일**(#690·#694 후보 0 → idle·#697 거절 사유 포함). env `ROKEY_SNAP_SOLVE=1`(#696) | 없음 |
| `vision` 컨테이너 | 14:36 재생성, 이미지 `9b2a640c16c4`(10:05) 그대로. env `ROKEY_SNAP_SOLVE=1` 들어옴. 파라미터 `snap_solve` 는 재생성으로 False 로 돌아갔지만 노드는 `param OR env` 라 **켜져 있다** | 이미지의 소스 거리 미확인(`git log --since=2026-09-10T10:05 -- ros2/rokey_p2_vision`) |
| `frontend` 컨테이너 | 14:36 재생성, 이미지 `00ba16e027c3`(14:36 빌드) | 미확인 — 메뉴의 빌드 식별자(#693)가 보이면 최신 |
| `camera` · `stream-relay` · `stream-gateway` · `docker-socket-proxy` | 11:59 생성, 이미지 09-05 빌드(haproxy 제외) | 미확인(`git log --since=2026-09-05 -- services docker/stream.Dockerfile docker/camera.Dockerfile`) |
| 호스트 `robot_control_node` · 워커 | 12:24 재빌드·재기동, 설치본 == 저장소(내용 대조) | 없음 |
| 호스트 bringup | 12:20 기동 | — |

배포하는 법은 [런북](../operations/master-pc-runbook.md)과
[T-REACH 배포 작전](../planning/operation-window-2026-09-09-t-reach.md). 빌드는 **깨끗한 체크아웃**에서
한다 — 다른 세션의 미커밋 `src/` 수정이 있는 작업트리에서 `docker compose build` 하면 그 수정이
이미지에 들어간다(09-10 관측). env 만 바뀐 서비스는 `restart` 가 아니라 `up -d <서비스>` 라야 들어간다.

**다시 재는 법**
```bash
docker ps --format '{{.Names}}\t{{.CreatedAt}}\t{{.Image}}'
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.CreatedAt}}' | grep rokey_p2_b2
docker exec rokey_p2_b2-web-api-1 python3 -c "import inspect,rokey_p2.application.pick_and_place as p;print('lock_runtime' in inspect.getsource(p))"   # True 면 #694 배포됨
docker inspect vision --format '{{range .Config.Env}}{{println .}}{{end}}' | grep SNAP   # 1 이면 파라미터가 False 여도 켜짐
```

## 8. 자주 틀리는 것 — 이 문서가 생긴 이유

| 틀린 서술 | 사실 | 확인 명령 |
| --- | --- | --- |
| `web-api` 가 두산 `move_line` 을 직접 부른다 | 두 단이 더 있다: 워커(`execute_motion_stage`) → `robot_control_node`(`move_line`) → `dsr_api` → 컨트롤러 | `ros2 node info /pick_and_place_worker` |
| 도메인 0 | 60, 관측 160 | `grep ^ROS_DOMAIN_ID .env` |
| `~/cobot2_ws` 가 라이브 워크스페이스 | `~/m0609_rg2_integration/install` + `~/rokey_p2_ws/install` | §2-1 첫 명령 |
| `~/Dev/reference/` 를 빌드한다 | 감사용 업스트림 클론과 작업 클론. 빌드 원천은 각 ws 의 `src/` | `git remote get-url origin` 세 곳 |
| 21 mm 보정은 URDF 에 있다 | URDF 는 되돌림(`d511d29`). 보정은 측정값인 hand-eye YAML 에 이미 실려 있다(패치 후 URDF 와 2.2 mm) | §5-3 |
| `compose.yaml` 이 `docker/` 에 있다 | 루트 | `ls compose.yaml docker/` |
| `weights/` 바인드 마운트 | named volume `models` | `docker volume ls` |
| `ipc: host`, 모두 host 네트워크 | `ipc` 없음. frontend·socket-proxy 는 bridge | `docker compose config` |
| YOLOv11, 1D-PCA | YOLO26n, 뼈대·antipodal 플래너(라벨만 v1) | MANIFEST · `grasp_service.py` |
| 상자 클릭이 POST | 「잡기 시작」이 POST. snap 동결은 PLAN 호출 시점 | `web/frontend/lib/pickPlace.ts` |
| `/api/runtime/stop` 으로 잠금 해제 | 비상정지 + 프로세스 안 P&P 런 취소. vision 은 그대로. 해제가 아니라 안전 정지 | §3-1 |
| 카메라 노드는 호스트 | `camera` 컨테이너 | `docker compose ps camera` |
| 컨테이너 셋 | 일곱이 돈다 | `docker compose ps` |
| `#698` 덕분에 안 잠긴다 | 후보 0개 잠금을 푼 것은 `#694`. 성공 뒤 `running` 잔류는 `#704` 가 idle 로 돌림. `#698` 은 닫힘 | `gh pr view 694 704` |
| `ros2 param get snap_solve` 가 False 면 꺼진 것 | 노드는 `param OR env`. 14:36 부터 컨테이너 env 가 1 이라 파라미터가 False 여도 켜져 있다 | §7 마지막 명령 |

## 9. 관련 문서

- 소프트웨어 계층과 안전 정지 순서: [overview.md](overview.md)
- 두 평면(제어 60 · 관측 160)의 설계와 compose 근거: [web-ros.md](web-ros.md) §1-1·§3·§4
- IDL 과 층별 인터페이스, 모듈 실배선/더미 표: [system_interfaces.md](system_interfaces.md) §2·§6
- ROS 패키지 경계: [ros2-workspace.md](ros2-workspace.md)
- 파지 실행 모델과 변환 계약: [ADR 0004](../adr/0004-pick-and-place-execution-model.md), 정지 레인: [ADR 0002](../adr/0002-control-plane-execution-model.md)
- 두산 드라이버 소스 감사(업스트림 `816ecb5` 인용 규칙): [doosan-robot2-source.md](../hardware/doosan-robot2-source.md)
- 기계의 현황과 절차: [master-pc-status.md](../operations/master-pc-status.md) · [master-pc-runbook.md](../operations/master-pc-runbook.md)
- 오늘의 근거 기록: [2026-09-10 12:47 기록](../../inbox/주제/마스터PC-작업기록/2026-09-10_1247_잡기-기동-불가-런타임-failed-잠김-진단-복구.md)
