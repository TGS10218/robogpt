# 6-DoF 경사 파지 참조 궤적 및 가상 시연 검증

2026-09-10. 최초 기준 main: `efedbed76ca8725b656c2c717663c472ebf045cf`.
후속 main `0a3b78772711b2909f9a7691f916cfbd6bdbeb97`까지 추가 감사했다.
#678의 base +Z 50 mm 인양을 독립 시연에도 반영했다. #679의 무시각 후보 거절,
#680의 WebSocket 명령 차단, #681의 depth freshness 변경과 연결되는 운영 경로는
없다. 선행 T-QA/E-Stop 변경 #683은 이 후속 main에 이미 포함되어 있다.

이번 변경은 독립 모듈·단독 시연기·회귀 테스트를 추가한다. 기존 worker,
`pick_and_place.py`, `MoveLine.srv`, TF, 패드 보정, `table_remove.py`의 동작은
바꾸지 않는다. #611 종료와 큐 55 옵션 A도 유지한다. 새 모듈을 운영 worker가
import하지 않으므로 freeze 중 기존 파지 경로에 자동으로 적용되지 않는다.

## 1. 구현 범위와 판정

| 기능 | 구현 | 검증 범위 |
| --- | --- | --- |
| Tool Z 경사 진입 | 기울기 최대 25°, 정확한 80 mm 직선 참조 | 합성 15°·18°·20° 및 초과 각도 테스트 |
| 손목 회전 | 최단 SLERP, 평행 그리퍼의 local-Z 180° yaw twin | #626과 같은 SO(3) 선택 원리, 별도 IK 검사 |
| 속도 프로파일 | 7차 다항식, 양 끝 속도·가속도·jerk 0 | 수치 미분 및 상한 검산 |
| 기구학 | 공식 M0609 blue 모델의 FK·Jacobian·제한된 수치 IK | 관절 한계, FK 잔차, 손목/전체-J 검사 |
| 패드/물체 지지면 충돌 | 명시적 envelope와 반공간을 제공할 때 표본 검사 | 전신·미관측 장애물·연속 궤적 충돌 검증 아님 |
| 시연 순서 | APPROACH → PRE_CLOSE → DESCEND → FINAL_GRIP → VERIFY → LIFT → SHOWCASE | 실패 시 후속 단계 금지 |
| DSR 전송 | `GetRobotSystem == 1`인 가상 제어기에만 `MoveSplineTask` | 응답 유실·정지 요청·도착 실패 fake 계약 테스트 |
| 실물 파지·100% 안전 | **미검증** | 실물 실행 모드 없음, `physical_grasp_verified=false` |

`PRE_CLOSE`는 정지·완료 확인 경계다. 확인되지 않은 그리퍼 닫힘과 하강을 동시에
진행하지 않는다. 각 팔 이동 구간 안에서는 연속 참조 궤적을 만들고, DSR 가상
전송도 구간당 spline 한 번을 사용한다. 로봇 팔의 가상 실행과 실제 RG2의 동작을
혼합하지 않으며, 가상 그리퍼와 접촉 가정은 로그에 `SIMULATED`로 표시한다.

> [!WARNING]
> **4인 합의 대기 — 운영 경로의 6-DoF 실행 계약 도입.**
> 이번 독립 구현 지시가 기존 worker/포트의 보간·정지·접촉 계약 변경을 뜻하지는
> 않는다. 권고는 새 모듈을 가상 검증용으로 유지하고, 실물 통합은 교정된 TCP,
> 그리퍼 피드백, 물체를 포함한 충돌 검증, 제어기의 보간/시간 추종 증적을 갖춘
> 별도 변경에서 결정하는 것이다. 각도 제한과 표본 IK만으로 실물 안전을
> 100% 보증할 수 없기 때문이다. 해당 변경은 임재범 전결 가능 항목이다.

## 2. 좌표·폭 계약과 수식

`Pose`는 `base_link`에서 표현한 **최종 active-TCP 목표**다. 위치 단위는 m,
쿼터니언은 ROS 순서 `(x,y,z,w)`다. Tool **+Z가 물체 안으로 진입**하고, Tool
X가 닫힘 축이다. 카메라 프레임·표면점·물체 중심·flange 좌표를 추측하여 바꾸지
않는다. 점군 입력은 앞단에서 pose로 해석해야 하며, 이 스크립트는 그 결과를 받는다.

`ToolTransform`은 **flange/link_6 → active-TCP** 변환이며 flange 좌표로 표현한다.
FK는 다음을 한 번만 적용한다.

\[
p_{TCP}=p_F+R_Ft_{F,TCP},\qquad R_{TCP}=R_FR_{F,TCP}.
\]

39.3 mm, 3 mm, 과거 패드 곡선의 값을 이 모듈에 다시 넣지 않는다. 실제 폭에 따라
TCP/접촉 위치가 변한다면 입력 pose를 만들 때 실측 모델을 한 번 적용해야 한다.
폭 변화 전후를 하나의 강체 TCP 모델로 설명할 수 없다면 이 독립 시연 모델의
검증 범위를 벗어난다.

진입 축을 \(a=R(q)e_z\), 하향 기준을 \(d=(0,0,-1)\)라 하면
\(\theta=\cos^{-1}(a\cdot d)\)다. 25° 초과 시 최소 회전으로 하향 원뿔에
투영한다. 반평행 퇴화에서는 Tool X를 회전축으로 사용한다. 클램프가 적용되면
`tilt_clamped=true`로 남는다. **바뀐 자세의 접촉 기하는 다시 검증해야 한다.**

\[
p_{pre}=p_g-0.080a,\qquad p(u)=p_{pre}+0.080s(u)a.
\]

DESCEND에서는 방향을 고정한다. APPROACH에서는 시작 방향에서 해당 방향까지
SLERP한다. 인양은 [#678](https://github.com/jaebeom/ROKEY_P2_B2/pull/678)의
현재 시연 기준과 같이 **base +Z로 50 mm**, XY와 자세를 유지한다. 경사 진입의
역방향으로 물체를 옆으로 끌지 않는다. 구속된 슬롯처럼 다른 추출 경로가 필요한
환경은 별도 검증 대상이다. 회전 세리머니는 인양 완료 뒤에만 별도 실행한다.

사전 닫힘은 실제 안쪽 패드 간격으로 정의한다.

\[
w_{pre}=w_{object}+2(\epsilon_{lateral}+c_{side}).
\]

기본 합성 예제는 22 mm + 2×(1 mm + 1 mm) = **26 mm**다. 최대 개방폭을
초과하면 clamp하지 않고 거절한다. 반환 폭이 명령에서 0.5 mm 넘게 벗어나거나,
측정 폭이 필요한 여유보다 좁으면 하강하지 않는다. 파지력 계산값을 하드웨어
명령으로 전송하는 경로는 없다.

선택적 충돌 검사는 tool 좌표의 envelope 꼭짓점 \(v\)와 자유 공간을 향하는
단위 법선 \(n\)에 대해 모든 표본에서 다음을 요구한다.

\[
\min_v\{n^T(p+Rv)-b\}\ge c.
\]

envelope는 모든 사용 폭의 그리퍼와 인양한 물체를 포함해야 한다. 테스트에는
**18° 자세가 지지면과 충돌하는 반례**가 있다. 25° 이하라는 이유만으로
패드 충돌 검사를 생략할 수 없음을 확인한다.

## 3. 연속 참조와 기구학 게이트

\[
s(u)=35u^4-84u^5+70u^6-20u^7,\quad 0\le u\le1.
\]

양 끝에서 \(s'=s''=s'''=0\). 최대 미분값은 각각
\(35/16\), \(84/(5\sqrt5)\), \(52.5\)다. 길이 \(L\)에 필요한 시간은

\[
T\ge\max\left(
\frac{35L}{16v_{max}},
\sqrt{\frac{84L}{5\sqrt5\,a_{max}}},
\sqrt[3]{\frac{52.5L}{j_{max}}}
\right).
\]

회전 각도에도 같은 식을 적용하고 더 긴 시간을 택한다. 기본 참조 상한은
25 mm/s, 80 mm/s², 400 mm/s³와 12°/s, 35°/s², 150°/s³다. 제조사 인증
상한이 아닌 이 독립 시연의 설계값이다. 표본 사이 최대 이동 2 mm·회전 1°·시간
100 ms를 만족하도록 다항식의 최대 기울기를 반영해 표본 수를 정한다.

M0609 기준은 [공식 blue xacro 고정 커밋](https://github.com/DoosanRobotics/doosan-robot2/blob/816ecb5d1c2599303eaf9540216afa03552f80ad/dsr_description2/xacro/macro.m0609.blue.xacro)이다.
관절 원점의 `1.571`을 임의로 π/2로 바꾸지 않았다. 제공된 관절 제한은 URDF
제한과 교집합을 취하며, 1° 여유를 둔다. 기본 값은 **현재 제어기에 설정된
soft limit이나 실측 교정값이 아니다.**

| 게이트 | 거절 조건 |
| --- | --- |
| 입력 | NaN/Inf, 영 쿼터니언, base_link 외 프레임, 잘못된 폭·시간 |
| IK | 현재 seed의 국소 해가 제한된 반복 내 수렴하지 않음 |
| FK round-trip | 위치 잔차 >0.1 mm 또는 회전 잔차 >0.05° |
| 모델 일치 | vendor FK를 쓸 때 nominal FK와 >1 mm 또는 >0.2° 불일치 |
| 관절 연속성 | 인접 해 중 어느 축이든 10° 초과 점프, J5의 kπ 교차 |
| 손목 | J5가 kπ로부터 15° 이하, 또는 \(|\det J_w|\le\sin15°\) |
| 전체 Jacobian | 정규화된 최소 특잇값 하한 ≤0.02 |
| 관절 참조 차분 | 속도 >URDF의 20%, 가속도 >0.5 rad/s², jerk >2 rad/s³ |

손목 행렬식은 모델에서 얻은 실제 축을 사용해
\(\det J_w=z_4\cdot(z_5\times z_6)\)로 계산한다. 이상적인 직교 손목에서는
\(-\sin q_5\)에 대응하지만, 이것만으로 팔 전체의 특이점을 판정하지 않는다.
J5=90°인 팔꿈치 특이점 반례도 테스트한다.

전체 Jacobian은 \(J_n=[J_v/0.5;J_\omega]\)로 무차원화한다.
\(1/\|J_n^{-1}\|_F\le\sigma_{min}(J_n)\)인 하한을 사용한다. 역행렬 계산
실패는 통과가 아니다. 0으로 줄어드는 속도로 계속 대기하는 로직도 없다.
거절된 자세는 이 경로로 보내지 않는다.

이 검사는 **표본 참조에 대한 검증**이다. 차분값은 내부 표본의 평균 미분 추정이며
연속 관절 동역학의 인증값이 아니다. 표본 사이의 비선형 IK 분기, 제어기의 spline
오버슈트, 전신/자기 충돌은 별도 검증 대상이다. 실제 제어기에서 실행되지 않은
파형을 측정 파형이라고 부르지 않는다.

## 4. DSR 계약 감사 결과

기존 [MoveLine.srv](../ros2/rokey_p2_interfaces/srv/MoveLine.srv)는 단일
`PoseStamped`, speed/accel ratio, timeout을 받는다. blending radius,
waypoint 배열, 구간별 시간, jerk 필드가 없다. 따라서 없는 파라미터를 만들어
기존 API로 보내지 않는다.

가상 실행기는 [MoveSplineTask.srv](https://github.com/DoosanRobotics/doosan-robot2/blob/816ecb5d1c2599303eaf9540216afa03552f80ad/dsr_msgs2/srv/MoveSplineTask.srv)의
실제 필드만 사용한다. 최대 100개 posx, absolute/base, default velocity option,
async 요청이다. 100개 초과 참조는 끝점을 보존하여 가상 전송 표본만 줄이며,
검증 보고서에는 원래의 모든 참조/관절 표본을 보존한다.

`time=0`으로 속도·가속도 값을 사용한다. 양수 `time`을 주면 vel/acc를 무시하고,
이전/다음 모션과의 online blending은 지원하지 않는다는 것이
[제조사 movesx API 설명](https://manual.doosanrobotics.com/en/api/1.20/publish/cdrflex-movesx)의
제약이다. 이 서비스로 **정확한 7차 S-curve 시간 추종을 보증하지 않는다**.
로그의 `VENDOR_SPLINE_UNVERIFIED`가 그 차이를 표시한다.

[고정 커밋의 controller 구현](https://github.com/DoosanRobotics/doosan-robot2/blob/816ecb5d1c2599303eaf9540216afa03552f80ad/dsr_controller2/src/dsr_controller2.cpp)에서
서비스 등록과 요청 필드 전달을 확인했다. Ikin/Fkin callback의 `success=true`만
믿지 않고 FK 잔차와 nominal 모델 일치를 추가 확인한다. 가상 실행 중에도 각 구간
시작 전 robot system·TCP 이름·관절 위치·solution space를 재확인한다.

비동기 요청 성공이나 STANDBY만으로 도착을 처리하지 않는다. 실제 가상 상태의
움직임을 관측한 뒤 목표 위치·방향에 도착하고, 관절이 500 ms 안정되며
`check_motion=0`이어야 다음 단계로 간다. 무이동 구간은 모션을 보내지 않는다.
응답 유실 시 명령을 재전송하지 않고 가상 QSTOP 1을 한 번 요청한다.
정지 요청 성공 자체도 `stopped_verified=false`로 기록한다.

## 5. 실행 및 가상 검증 절차

### ROS 없이 먼저 확인

저장소 루트, Python 3.12. 모듈과 기본 시연기는 표준 라이브러리만 사용한다.

```bash
python3 -I scripts/demo/demo_showcase_6dof.py --mode simulate --tilt-deg 15
python3 -I scripts/demo/demo_showcase_6dof.py --mode simulate --tilt-deg 20
python3 -I scripts/demo/demo_showcase_6dof.py --mode simulate --tilt-deg 35
python3 -I scripts/demo/demo_showcase_6dof.py --write-example config/local/showcase-input.local.json
python3 -I scripts/demo/demo_showcase_6dof.py --mode simulate --pose-json config/local/showcase-input.local.json
pytest tests/test_smooth_trajectory.py
```

35° 예제는 25° 클램프 및 재검증 필요 표기를 확인하는 합성 사례다. 출력은
`config/local/showcase6dof-<UTC시각>.json`에 0600 권한으로 저장되며 기존 파일을
덮어쓰지 않는다. 입력·모델 식별자·참조 pose/속도/가속도·관절 해·검사 한계·이벤트를
포함한다. exit 0은 **가상 순서 완주**, exit 2는 실패다.

입력 파일에는 `schema`, `grasp`, `seed_deg`, `flange_to_tcp`, `object_width_m`가
필수다. `--write-example`의 seed/TCP/물체 좌표는 전부 합성값이다. 실제 설정으로
복사하지 않는다. 선택적으로 `joint_limits_deg` 및 세 항목
`envelope_vertices_tcp_m`, `clearance_planes`, `clearance_margin_m`를 함께 제공한다.

### RViz 모델 재생 — 실행 가이드, 이 환경에서는 미실행

ROS Jazzy·DSR description 패키지를 source한 **격리된 가상 세션**에서 모든
터미널에 같은 비운영 `ROS_DOMAIN_ID`를 지정한다. 예시 번호 73은 현장의 사용
여부를 확인하고 선택할 값이다. DSR controller나 joint_state_publisher_gui를
함께 실행하지 않는다.

```bash
export ROS_DOMAIN_ID=73
ros2 run robot_state_publisher robot_state_publisher --ros-args \
  -p robot_description:="$(xacro "$(ros2 pkg prefix dsr_description2)/share/dsr_description2/xacro/m0609.urdf.xacro" color:=blue simple:=true)" \
  -r joint_states:=/showcase/joint_states
```

다른 터미널에서 `rviz2`를 열어 Fixed Frame을 `base_link`로, RobotModel의
description을 `/robot_description`으로, Path를 `/showcase/path`로 설정한다.
그리고 같은 domain에서 다음을 실행한다.

```bash
python3 scripts/demo/demo_showcase_6dof.py --mode rviz --tilt-deg 20
```

`/showcase/joint_states`는 **모델 계산값**이다. `/joint_states`나 실물 telemetry에
덮어쓰지 않는다. 이 모드는 참조 시간에 맞춰 샘플을 재생하지만 Python 스케줄러의
실시간성을 보증하지 않는다. 모델의 손목 회전, 80 mm 경사 직선, base +Z 50 mm 인양,
인양 완료 뒤 회전 순서를 확인한다. RG2·물체 동역학은 이 모델에 없다.

### DSR emulator — 실행 가이드, 이 환경에서는 미실행

운영 bringup과 분리한 세션에서 설치된 fork/commit을 기록하고,
[공식 virtual RViz launch](https://github.com/DoosanRobotics/doosan-robot2/blob/816ecb5d1c2599303eaf9540216afa03552f80ad/dsr_bringup2/launch/dsr_bringup2_rviz.launch.py)의
인자를 확인한다. 다음은 loopback emulator 예제다.

```bash
export ROS_DOMAIN_ID=73
ros2 launch dsr_bringup2 dsr_bringup2_rviz.launch.py \
  name:=showcase mode:=virtual model:=m0609 color:=blue host:=127.0.0.1 rt_host:=127.0.0.1
```

가상 제어기가 이미 유효한 seed에서 정지해 있어야 한다. 시연기는 서보·홈·복구를
자동 수행하지 않는다. 시작 q가 모두 0이면 J5/전체-J 검사에서 거절하는 것이
정상이다. 가상 제어기 설정/교시에서만 비특이 seed를 준비하고, 현재 관절과 실제
가상 active-TCP 설정을 입력 JSON에 명시한다. FK 모델 불일치를 통과시키려고
허용 오차를 키우지 않는다.

```bash
ros2 service list -t
ros2 service call /showcase/dsr_controller2/system/get_robot_system dsr_msgs2/srv/GetRobotSystem '{}'
ros2 service call /showcase/dsr_controller2/aux_control/get_current_posj dsr_msgs2/srv/GetCurrentPosj '{}'
ros2 service call /showcase/dsr_controller2/tcp/get_current_tcp dsr_msgs2/srv/GetCurrentTcp '{}'
python3 scripts/demo/demo_showcase_6dof.py --mode dsr-virtual \
  --pose-json config/local/showcase-input.local.json \
  --service-prefix /showcase/dsr_controller2
```

실제 service prefix는 첫 명령의 조회 결과와 일치시킨다. 가상 로봇 코드 1만 허용한다.
실물 0·unknown·서비스 실패는 모션 전 차단한다. 모델과 vendor IK/FK의 모든 구간
검사를 완료한 뒤 첫 모션을 보낸다. 실제 RG2에는 어떤 명령도 전송하지 않는다.

저장된 참조와 `VIRTUAL_SAMPLE`을 비교해 waypoint 통과 오차, spline 오버슈트,
최대 관절 속도, phase 경계 정지, 이벤트 순서를 확인한다. `VIRTUAL_SAMPLE`의
monotonic 시각은 서비스 조회 후 수신 시각이며 제어기 내부 동기 시각이 아니다.
따라서 7차 참조의 jerk가 제어기에 그대로 재현됐다는 증거로 사용할 수 없다.

## 6. 실행 증적과 남은 검증

로컬 Python 3.12에서 실행한 결과:

```text
ruff check: All checks passed!
pytest tests/test_smooth_trajectory.py
75 passed
```

18° 합성 기본 예제는 272개 참조 표본을 검사했다. 최소 전체-J 특잇값 하한은
약 0.2385, 최소 손목 행렬식 절댓값은 약 0.7699였다. 이 수치는 공개 nominal
모델의 **합성 시나리오** 결과다. 실제 로봇·센서·DSR emulator·RViz 실행 결과가 아니다.

테스트는 Tool Z 직선·각도 클램프·쿼터니언 부호·yaw twin·정확한 ZYZ 변환,
중앙 차분으로 검산한 전체 Jacobian, 손목 및 팔꿈치 특이점, 관절 한계·속도,
잘못된 TCP·IK 실패, PRE_CLOSE/VERIFY 실패, 실물 모드 거절, 가상 응답 유실의
정지 요청, STANDBY 반복의 도착 오판 방지, 기존 증적 덮어쓰기 금지를 포함한다.

남은 실물 통합 항목은 교정 모델/동적 패드 모델, 그리퍼의 실제 완료·파지 확인,
활성 TCP와 세션 독점, 물체 포함 전신 충돌, 제어기 연속 보간/제동, 현장 승인 및
계측 증적이다. 이 PR은 그 항목을 완료로 표시하거나 v1.0.0 인수 판정을 하지 않는다.
