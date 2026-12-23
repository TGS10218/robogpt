# E2E 파지 정합성 감사 (`0eb0ed7`)

판정: **FAIL — 현재 코드만으로 실기 1회 발사를 승인할 근거가 부족하다.**

요청 기준은 `6e3663d9ad89bef7b07e83f7c5c9785a9171f6d4`이다. 최초 대조본 `7f53c08`에 이어, 마감 대조에서 확인한 main `0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02`까지 변경된 연결부를 추가 감사했다. 아래 파일·라인은 별도 표시가 없으면 **0eb0ed7** 기준이다. 물리 로봇, 마스터 PC 실행 프로세스, 설치 오버레이에는 접속하지 않았다. 운영 코드·런타임 파라미터·기존 결정은 변경하지 않았다.

관련 기존 테스트는 최초 대조본에서 92개, 최종 대조본에서 **110개 통과**했다. 별도 표준 라이브러리 재현기는 실제 함수와 ROS 의존 메서드의 변경 없는 AST 추출본을 사용했다. 반례 재현 성공은 결함 존재의 증거이며 실기 안전 통과가 아니다. 전체 CI 재실행이나 실물 0.1 mm 정밀도 검증을 수행한 결과는 아니다.

**1. 버전과 통과한 데이터 체인**

- [6e3663d→7f53c08 비교](https://github.com/jaebeom/ROKEY_P2_B2/compare/6e3663d9ad89bef7b07e83f7c5c9785a9171f6d4...7f53c081339fee6b8a2c304dd78ef3dae26f38f2): #678의 base +Z 50 mm LIFT와 #679의 unstamped(시각 없는) 후보 거절이 추가되었다. #684는 독립 가상 시연 모듈이며 라이브 worker에 IK·25° 틸트 게이트를 주입하지 않았다.
- [7f53c08→0eb0ed7 비교](https://github.com/jaebeom/ROKEY_P2_B2/compare/7f53c081339fee6b8a2c304dd78ef3dae26f38f2...0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02): #686/#687 snap-solve·motion_profile, #690 posx×YAML 변환, #695/#696 snap 기본 활성화, #704 완료 후 idle 및 정지 대상 분리가 들어왔다. 따라서 최신 worker를 여전히 TF@stamp 방식으로 설명하면 틀린다.

| 경계 | 실제 동작 | 판정 |
| --- | --- | --- |
| 웹→HTTP | detection_id, 선택 motion_profile만 전송. 기본 safe. 웹이 XYZ·쿼터니언을 만들지 않는다. | PASS |
| HTTP→UseCase | 기존 ID를 registry에서 조회하고 서버가 OPERATOR를 부여한다. 202는 접수다. 새 프레임으로의 대상 재식별은 별도 결함이다. | 전달 PASS |
| 비전 | 표면의 국소 법선으로 14.9 mm 삽입한 점을 후보로 생성한다. 자세 Tool Z는 카메라 +Z다. | 체적 중심/표면 기울기와 동일하다는 전제는 불성립 |
| UseCase→ROS 어댑터 | safe는 APPROACH 완료→PRE_CLOSE 완료→DESCEND. DESCEND의 grasp_z_offset_m=0.0. XYZ와 XYZW 복사. | PASS |
| worker→RobotNode | camera 좌표는 FrozenPosx×hand-eye YAML로 base 변환. keep_grasp_orientation 후 180° 평행 그리퍼 twin 선택. | 공간 합성식 PASS, 시각 정합성 FAIL |
| stage_pose | GRASP의 추가 위치 변화 0. LIFT는 같은 XY에서 base +Z 50 mm. | PASS |
| RobotNode→DSR | 위치 ×1000으로 m→mm. 쿼터니언→ZYZ 후 amovel(..., ref=BASE). | 위치 단위 PASS, 근축 ZYZ 자세 보존 FAIL |

근거: [practice.tsx L72](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/web/frontend/pages/practice.tsx#L72), [pick_and_place_http.py L109](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/api/pick_and_place_http.py#L109), [UseCase L574](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/application/pick_and_place.py#L574), [poses.py L228](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_task/rokey_p2_task/poses.py#L228), [DSR L296](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_robot/rokey_p2_robot/dsr.py#L296).

**DESCEND의 식**: base 변환 완료 후보를 p_b, 그 자세의 Tool Z를 a=R(q_b)e_z라 하면 p_descend=p_b−0·a=p_b다. 이 호출 사슬에 3 mm, 39.3 mm 또는 패드 모델 s(w)를 다시 더하는 실행 연산은 없다. 양수 오프셋을 허용하는 범용 ROS 서비스와 웹 호출의 0 고정은 서로 다른 범위다. 남아 있는 패드 보정 설명 주석은 실행 연산의 증거가 아니다.

**잘못된 쿼터니언**: 카메라 변환의 _unit_xyzw와 worker의 keep_grasp_orientation이 NaN·0-norm을 거절한다. RobotNode의 move_line_problem과 to_posx에도 finite 검사가 있다. 라이브 경로에서 잘못된 쿼터니언을 identity 또는 수직 자세로 대체해 계속 움직이지 않는다. 그러나 아래 F1은 유효한 단위 쿼터니언에서도 발생한다. [worker L170](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_task/rokey_p2_task/worker.py#L170), [dispatch.py L153](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_robot/rokey_p2_robot/dispatch.py#L153).

**2. 잔여 결함과 실기 한계**

| 번호·위험도 | 정확한 위치 | 증거·영향 |
| --- | --- | --- |
| F1 P1: 유효 자세 변경 | [robot/posx.py L124](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_robot/rokey_p2_robot/posx.py#L124), L149 | β가 0°/180°에서 2° 이내이면 α±γ만 보존하며 분할을 바꾼다. 이 등가는 정확히 0°/180°에서만 성립한다. (0,179,0)→(90,179,90), 회전 오차 1.4142046° 재현. |
| F2 P1: 클릭한 물체 교체 | [vision/detection_pose.py L281](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_vision/rokey_p2_vision/detection_pose.py#L281), [detection_node.py L328](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py#L328) | snap 모드는 과거 ID의 index만 최신 배열에 적용한다. 옛 [망치, 드라이버]가 새 [드라이버, 망치]로 바뀌면 망치 클릭이 드라이버로 치환된다. 기본 env=1이라 다중 물체에서 활성 경로다. |
| F3 P1: 촬영 시각과 TCP 불일치 | [task/worker.py L86](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_task/rokey_p2_task/worker.py#L86), L140, L247; [robot/tcp_handeye.py L112](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_robot/rokey_p2_robot/tcp_handeye.py#L112) | snapshot 수신은 has_tcp와 finite 6수만 검사한다. 촬영 stamp에 대응하는 TCP 조회나 snapshot age 검사가 없다. 첫 Execute의 live 값을 촬영 stamp 키에 저장한다. 이후 변환은 일관되지만 최초 값의 시각이 맞는지는 보장하지 못한다. 합성 10 mm TCP 이동이 그대로 10 mm 좌표 오차가 됐다. |
| F4 P1: PRE_CLOSE 실측 여유 미검사 | [application/pick_and_place.py L113](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/application/pick_and_place.py#L113), L562 | 실측 폭은 양의 유한값이면 통과한다. 후보 폭+안전 여유 이상인지 검사하지 않는다. 40 mm 물체에 실측 5 mm도 이 검사를 통과한다. 여기서 실제 서비스 success 응답을 가정한 반례이며 하드웨어가 그 응답을 냈다는 주장은 아니다. |
| F5 P1: 잘못된 GO 판정 | [scripts/preflight.sh L198](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/scripts/preflight.sh#L198), L265 | 숫자 파싱은 수정됐으나 모션 창·작업영역·handeye_yaml·P&P 설정을 검사하지 않는다. 이 항목이 없는 stub 환경에서 exit 0과 '회차 시작' 문구 재현. 누락된 필수 설정은 실제 서버에서 대체로 안전 거절되어 시연 실패를 만든다. |
| F6 P1: 경사 진입의 경로 안전 미검증 | [robot_control_node.py L1067](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_robot/rokey_p2_robot/robot_control_node.py#L1067), [geometry.py L1256](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py#L1256) | 출발 시 J5와 TCP 작업영역을 검사한다. 도착 IK·J4–J6 리밋·경로 중 J5·전체 그리퍼의 3D 지지면 충돌 검사는 없다. 2D 핑거 검사 복원은 이 보증을 대신하지 않는다. 기존 설계 범위의 한계이며 #611을 다시 열거나 큐 55 결정을 바꾸지 않았다. |
| F7 P2: 성공 증거 부족 | [ROS pick_and_place.py L282](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/adapters/ros/pick_and_place.py#L282), [UseCase L713](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/application/pick_and_place.py#L713) | RosGripper.observe()는 항상 None이며 리프트 후 검증을 건너뛴다. W3도 정지 판정이지 목표점 도달 판정이 아니다. DONE/idle만으로 파지 유지·정확한 도착을 입증할 수 없다. |

F1 검산: R=Rz(α)Ry(β)Rz(γ). β=π에서만 α−γ가 불변량이다. β=179°, live γ=90°를 실제 to_posx에 넣으면 α=γ=90°로 바뀐다. acos((tr(R_targetᵀR_sent)−1)/2)=1.4142046°. TCP 위치 자체는 그대로지만, 로컬 Z로 39.3 mm 떨어진 예시 점의 변위는 0.9699802 mm다. 이는 실제 전체 패드 CAD/제어기 추종 오차를 측정한 값이 아니다. Euler β의 축퇴와 로봇 관절 J5의 특이점은 같은 상태 변수가 아니다.

F3 검산: 필요한 변환은 T_base←tcp(t_capture)·T_tcp←cam 이다. 현재 freeze는 T_base←tcp(t_first_execute)를 촬영 stamp 이름으로 저장할 수 있다. 위치 오차는 Δp=(T(t_execute)−T(t_capture))·T_tcp←cam·p_cam 이다. 순수 TCP 평행 이동에서는 Δp=Δt, 작은 회전에서는 추가 오차가 약 r·Δθ다. 촬영부터 최초 변환까지 로봇 정지와 최신 snapshot을 현장에서 입증하면 해당 회차의 위험을 줄일 수 있지만 코드가 이를 검증하지는 않는다. 이전 7f53c08의 latest TF 문제는 최신 worker에서 사라진 코드 경로다. 최신 결함은 age 검증 없는 posx 캐시로 기술해야 한다.

F4 지령식: w_cmd=min(w_max,max(r·w_target,w_target+12 mm)). 최대 개구에서 clamp하면 여유가 줄어든다. DESCEND 허용에는 지령값보다 실측 w_measured≥w_target+2·(접근 오차+측정 불확실성+필요 측면 여유)가 중요하다. 해당 오차·여유 값은 실측 자산이며 이번 감사에서 임의 값을 주입하지 않았다.

F6 수학적 범위: 현재 게이트의 m=|sin(J5_start)|, m<sin2°이면 거절, 나머지 속도 배율은 min(1,m/sin15°)이다. 허용 영역의 최저 배율은 약 0.13485로 0 속도 데드락을 만들지 않는다. 그러나 J5가 +20°→0°→−20°로 변하는 연속 경로의 시작만 검사하면 중앙의 m=0을 놓친다. 이 예시는 출발 검사만으로 경로를 증명할 수 없다는 반례이며 실제 M0609 IK 해를 계산한 결과는 아니다. 매뉴얼상의 J4/J5/J6 범위는 ±360°지만 설치 현장의 소프트 리밋·솔루션 분기는 별도다. [M0609 공식 사양](https://manual.doosanrobotics.com/en/user-manual/3.3.0/1-m-h-series/m0609).

전체 핑거의 바닥 여유는 min(v∈G(w)) e_zᵀ(p+Rv)−z_support 로 판단해야 한다. 현재 _fingers_in_free_space는 두 XY 셀의 점유·접근 가능성만 본다. 예를 들어 중심 여유 1 mm, 수평 반폭 16 mm, 해당 축 기울기 20°인 형상은 낮은 쪽이 1−16·sin20°=−4.47 mm에 이를 수 있다. 합성 기하 반례이며 특정 실제 패드가 이만큼 관통했다는 측정은 아니다. 제어기 자체의 singularity handling 설정도 확인 대상이다. 공식 문서는 자동 회피가 경로 정확도를 낮출 수 있고, 다른 모드는 감속 후 종료하거나 속도를 바꾼다고 설명한다. [공식 singularity handling](https://manual.doosanrobotics.com/en/programming-manual/3.2.2/publish/set_singularity_handling-mode). 설정 변경은 이번 감사 범위에서 수행하지 않는다.

**3. 비전의 Z·자세 의미와 설정 배선**

현 비전의 GRASP_INSERT_M=FINGER_LENGTH_M/2=14.9 mm, p_vision=p_lid−14.9 mm·n_out이다. 물체 두께의 절반이 아니다. 평평한 지지면에서 두께 18–28 mm인 물체의 기하 중심과 비교하면 0.9–5.9 mm 더 깊은 점이다. 이는 의도된 패드 삽입 모델의 차이이므로 DESCEND에서 중복 적용되는 버그라고 부르면 안 된다. 다만 '단면 중심 보정으로 이미 정확한 체적 중심을 얻었다'는 전제는 현재 코드와 다르다. 또한 법선은 위치 삽입에 쓰고, 반환 자세의 접근축은 camera +Z다. 물체의 3D 표면 기울기가 자동으로 그리퍼 자세가 되지 않는다. [geometry.py L74](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py#L74), [L218](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py#L218).

seat_point_on_support 함수가 table_remove.py에 남아 있다는 사실만으로 이중 보정을 판정하지 않았다. 실제 detection_node 파지 후보 반환부는 추가 seating을 호출하지 않는다. 이 함수나 잠금 테스트를 수정하지 않았다.

| 설정 | 실제 소비자·배선 | 현장 확인 |
| --- | --- | --- |
| config/pick_and_place.yaml / config/local/pick_and_place.local.yaml | web-api의 Python/Pydantic config. 명시 경로→ROKEY_PICK_AND_PLACE_CONFIG→local→기본 파일 순. local은 전체 대체이며 자동 병합이 아니다. | 기본 파일의 speed/accel/force=null, pre_close_ratio=0은 실행 가능한 실측 설정이 아니다. |
| ROKEY_PICK_AND_PLACE_CONFIG | Python loader는 읽지만 compose environment에는 없다. 호스트 .env에 적는 것만으로 전달되지 않는다. | 컨테이너에서 실제 resolve 경로와 load 결과 확인. |
| pre_grasp_offset_mm | ROS 어댑터가 /1000하여 ExecuteMotionStage 요청 필드로 보낸다. | worker rclpy 파라미터가 아니라 요청 필드다. |
| base_frame, move_line_* 및 gripper_* | robot_control_node의 rclpy 파라미터. bringup default.yaml/호스트 기동 인자에서 공급. | 실제 param dump 확인. Python YAML의 workspace_bounds_mm를 쓰는 것만으로 노드의 move_line_workspace_bounds_mm가 채워지지 않는다. |
| handeye_yaml | #690 compose task-worker는 mount+--ros-args로 전달. 호스트 worker는 별도 시작 인자가 필요. | /pick_and_place_worker param get. 로더는 초기화 때 읽으므로 숫자만 런타임 변경한 것으로 재로딩을 가정하지 않는다. |
| ROKEY_SNAP_SOLVE | compose는 vision/web-api 모두 기본 1. vision은 parameter OR env. | param False만 보고 비활성이라고 판단하지 않는다. 빈 문자열은 compose의 :-1 때문에 기본 1이 된다. |
| motion_profile | HTTP 기본 safe, fly_in은 별도 opt-in. | 본 회차는 safe. #684 독립 시연기와 혼동하지 않는다. |
| 실행 코드 | 웹 Python은 이미지에 설치되고 호스트 ROS 노드는 별도 colcon 산출물을 사용. | git HEAD만으로 실행 버전을 입증할 수 없다. import 경로와 이미지/프로세스 기동 정보 확인. |

근거: [pnp_config.py L124](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/application/pnp_config.py#L124), [compose.yaml L99](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/compose.yaml#L99), [main_ros.py L182](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/src/rokey_p2/api/main_ros.py#L182), [실행 배치 문서](https://github.com/jaebeom/ROKEY_P2_B2/blob/0eb0ed7a7287d82e65858552ae3ed5fa23bdbd02/docs/architecture/infrastructure-topology.md). 배치 문서의 현장 측정 기록은 이번 원격 감사자가 다시 측정한 결과가 아니다.

**4. 실기 발사 직전 5분 점검표 — 조회 명령만**

F1–F6에 해당하는 미해소 조건이 있으면 GO로 해석하지 않는다. 아래는 상태를 확인하는 절차이며 자동 실기 발사 스크립트가 아니다. 본 회차 설정과 이미 승인된 물체·자세를 사용한다. ROS 환경은 해당 노드를 기동한 셸과 같아야 하며, 문서상 제어 도메인은 60, 관측 relay 도메인은 160이다.

**① 코드·실행본 식별, 0–1분**

```bash
cd "${ROKEY_REPO:-$HOME/Dev/ROKEY_P2_B2}" || exit 1
git rev-parse HEAD
git status --short
ps -eo pid,args | rg '[r]obot_control_node|[p]ick_and_place_worker|[b]ringup.launch.py'
python3 -c 'import rokey_p2_task.poses as t, rokey_p2_robot.posx as r; print(t.__file__); print(r.__file__)'
docker compose ps
```

감사 SHA와 실제 승인 배포 SHA를 대조한다. 소스 경로·설치 오버레이·이미지가 다르면 이전 코드 실행 여부부터 확인한다. 여기서 pull/build/restart는 하지 않는다.

**② 기본 preflight, 1–2분**

```bash
ROKEY_REPO="$PWD" bash scripts/preflight.sh
```

`--fix`를 붙이지 않는다. 음수·지수 처리 테스트는 통과했지만, 이 스크립트의 녹색 결과에는 다음 ③–⑤가 포함되지 않는다.

**③ 실제 모션 파라미터·캘리브레이션, 2–3분**

```bash
timeout 12 ros2 param dump /robot_control_node
timeout 8 ros2 param get /pick_and_place_worker handeye_yaml
```

base_frame=base_link, move_line_workspace_bounds_mm는 순서가 맞는 유한 6수, settled_samples/max_gap_ms/start_budget_ms/max_displacement_deg는 승인 실측값이어야 한다. empty_hand_width와 grip_margin은 양수. width_tolerance=0은 기존 설계상 비활성 경고이며 새 필수값을 임의 주입하지 않는다. handeye 경로가 실제 로드한 캘리브레이션과 같고, 펜던트의 활성 TCP가 그 YAML의 TCP 정의와 같은지 확인한다.

**④ 웹 설정과 snap 상태, 3–4분**

```bash
docker compose exec -T web-api python3 - <<'PY'
import os
from rokey_p2.application.pnp_config import (
    load_pick_and_place_config, resolve_pick_and_place_path, with_click_window,
)
print('config:', resolve_pick_and_place_path())
c = load_pick_and_place_config()
ttl = float(os.environ['ROKEY_DETECTION_TTL_SECONDS'])
print(with_click_window(c, ttl).model_dump())
print('snap_solve:', os.getenv('ROKEY_SNAP_SOLVE'))
for key in ('ROKEY_MOTION_RESULT_TIMEOUT_SECONDS', 'ROKEY_SNAPSHOT_STALE_AFTER_SECONDS'):
    print(key, os.getenv(key))
PY
docker compose exec -T vision printenv ROKEY_SNAP_SOLVE
timeout 8 ros2 param get /detection_node snap_solve
```

이는 현재 파일의 로딩 가능성을 검사한다. 실행 중 UseCase는 기동 때 만들어지므로 이후 파일 변경이 메모리에 자동 반영됐다는 증거로 삼지 않는다. 실제 web-api 프로세스가 main_ros를 실행하는지 확인한다. snap 활성 상태의 다중 물체 인덱스 재배치는 F2 미해소 조건이다.

**⑤ 물리·관측 확인, 4–5분**

```bash
timeout 5 ros2 topic echo /rokey/robot/snapshot --once
timeout 5 ros2 topic echo /dsr01/joint_states --once
timeout 5 ros2 topic echo /onrobot/status --once
timeout 8 ros2 service call /dsr01/dsr_controller2/system/get_robot_state dsr_msgs2/srv/GetRobotState '{}'
```

- snapshot은 새로 갱신되고 has_tcp=true, tcp_mm_deg는 유한 6수. joint_states J5는 출발 게이트 밖이며 승인된 전체 경로를 사용한다.
- STANDBY=1만으로 최초 모션 기동·종료를 판정하지 않는다. 펜던트 알람 없음, 실제 정지, 물리 E-Stop 접근 가능을 함께 확인한다.
- 웹은 safe 선택. 촬영·PLAN부터 최초 변환까지 arm과 대상이 정지한 단일 대상 장면을 확인한다. 이 제한은 F1/F4/F6 해결을 대체하지 않는다.
- PRE_CLOSE 실측 폭이 물체보다 충분히 넓고 패드의 가장 낮은 모서리가 지지면에 먼저 닿지 않는지 확인한다. 단일 top Z 값만 보지 않는다.
- 리프트 뒤 실제 물체 유지와 최신 grip bit·폭을 확인한다. #704의 idle 복구나 DONE 표시를 파지 유지의 대리 증거로 쓰지 않는다.

**5. 검증 재현**

```bash
python3 docs/audit/e2e-grasp-repro.py --repo /path/to/ROKEY_P2_B2
pytest -q tests/test_preflight.py tests/test_posx_degenerate_split.py \
  tests/test_wrist.py tests/test_task_poses.py tests/test_grasp_path.py \
  tests/test_tool_frame_approach.py tests/test_pnp_config.py tests/test_tcp_handeye.py
```

재현기는 두 감사 버전을 지원하며, 순수 모듈과 가짜 포트만 사용한다. `/opt/ros/jazzy/setup.bash`가 있는 장비에서는 실제 ROS 환경을 잘못 읽지 않도록 preflight fixture를 건너뛴다. 이 fixture는 임시 Git 저장소와 ros2/docker/ps/python3 stub을 만들며 운영 노드를 기동하거나 로봇 명령을 보내지 않는다.

최종 표본 출력: DESCEND XYZ 동일, zero/NaN 쿼터니언 거절, ZYZ 오차 1.4142046°, 39.3 mm 예시 점 오차 0.9699802 mm, 실측 폭 5 mm 수용, 리프트 검증 생략, stale posx 수용, 시각 불일치 10 mm, snap 대상 교체, 출발 J5 검사 한계, W3 정지 판정, 필수 설정 없는 preflight exit 0. 현장 E2E 성공·특이점 통과·충돌 무발생을 새로 입증한 결과는 없다.

