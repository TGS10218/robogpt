# 두산 M0609 + OnRobot RG2 — 우리가 확인한 값만

> **이 문서는 카탈로그가 아닙니다.** 저장소 코드·교육 원본(`docs/reference/`)·
> 우리 실행 기록에서 **직접 확인한 값만** 적습니다. 확인하지 못한 값은
> **「미확인 — 튜터 질의」**로 두고 [`m16-tutor-questions.md`](../operations/m16-tutor-questions.md)
> 에 질문을 올립니다. 추측으로 채우지 않습니다 — 실기에서 틀리면 로봇이 움직입니다.
>
> 값마다 출처를 답니다. 출처 없는 줄은 이 문서에 두지 않습니다.

## 1. 장비

| 항목 | 값 | 출처 |
| --- | --- | --- |
| 로봇 | 두산 **M0609** | [`study/corecode.md`](../study/corecode.md) §4 · [`architecture/web-ros.md`](../architecture/web-ros.md) §1-1·§2-1 |
| 그리퍼 | **OnRobot RG2** — 전기식 2-핑거 | [DAY0 Ch.03](../reference/DAY0-course-overview/README.md) |
| 그리퍼 통신 | **Modbus TCP/IP** (로봇 컨트롤러 경유) | DAY0 Ch.03 |
| bringup 패키지 | `m0609_rg2_bringup` | [`web-ros.md`](../architecture/web-ros.md) §5 · [작전 계획](../planning/operation-plan-2026-09-04.md) §3 M6 |
| 자유도 · 가반하중 · 리치 | **6축 · 6 kg · 900 mm** | §1-1 |

### 1-1. M0609 제원 — 제조사 웹 User Manual V3.2.0 (2026-09-06 20:15 임재범이 열어 복사)

출처: `https://manual.doosanrobotics.com/en/user-manual/3.2.0/1-m-h-series/m0609` (User manual V3.2.0 · en ·
「Manipulator › M0609」). 하드웨어 제원이라 컨트롤러 SW 2.12 계열과 무관하게 쓴다. **구판 Installation
Manual v2.1 은 반복정밀도 ±0.05 mm · 중량 32 kg · 커넥터 1414229 · 설치 Floor/Ceiling/Wall 로 다르다**(리서치
(클로드) 09-06 20:05 인용, 미열람) — 아래 값은 V3.2.0 기준이고, 발표에 쓸 때 「User Manual V3.2.0」을 같이 적는다.

| 분류 | 항목 | 값 |
| --- | --- | --- |
| 성능 | 축 수 | 6 |
| 성능 | 가반하중 | 6 kg |
| 성능 | 최대 반경 | 900 mm |
| 성능 | TCP 속도 | 1 m/s |
| 성능 | 반복 정밀도 | ± 0.03 mm |
| 관절 | J1 · J2 범위/속도 | ±360° / 150°/s |
| 관절 | J3 범위/속도 | ±150° / 180°/s |
| 관절 | J4 · J5 · J6 범위/속도 | ±360° / 225°/s |
| 환경 | 동작 온도 · 보관 온도 · 습도 | 0~45 °C · −5~50 °C · 20~80 % |
| 툴 플랜지 | Digital I/O X1 · X2 | IN 3ch / OUT 3ch 각각 |
| 툴 플랜지 | 전원 · 커넥터 | DC 24 V / 최대 3 A · 1424229 female (PHOENIX) |
| 본체 | 중량 · 설치 · 보호 등급 · 소음 | 27 kg · 임의 방향 · IP54 · < 65 dB |

RG2(약 0.78 kg, §2) + 공구는 가반 6 kg 안. 작업대 배치는 900 mm 반경 안인지 SOP §3-2 배치도로 확인한다.

## 2. RG2 사양 — 확인된 것

| 항목 | 값 | 출처 |
| --- | --- | --- |
| 스트로크(개구폭) | **0 ~ 110 mm** | [DAY0 Ch.03 §1](../reference/DAY0-course-overview/README.md) |
| 조정 분해능 | **0.1 mm** | 같은 곳 |
| 가반하중 (Force-Fit) | **2.0 kg** | 같은 곳 |
| 가반하중 (Form-Fit) | **5.0 kg** | 같은 곳 |
| 파지력 | **3 ~ 40 N** | [DAY0 Ch.03 §1](../reference/DAY0-course-overview/README.md) (`README.md:226`) · 교육 드라이버 [`onrobot.py:23`](../reference/DAY1-corecode/Calibration_Tutorial/onrobot.py) `max_force = 400` (0.1 N 단위) |

**우리 쪽 그리퍼 계약**은 DSR API 가 아니라 우리 노드 서비스입니다.

| 서비스 | 형 | 비고 |
| --- | --- | --- |
| `/robot_control_node/gripper/command` | `rokey_p2_interfaces/srv/GripperCommand` — `{mode, width_m, force_n}` → `{success, final_width_m, grip_detected}` | `grip_detected` 는 **실측 피드백만**. 명령에서 추측하지 않습니다 ([`web-ros.md`](../architecture/web-ros.md) §2-2) |

`force_n` 의 검사 범위는 우리 노드가 가집니다 —
[`gripper.py`](../../ros2/rokey_p2_robot/rokey_p2_robot/gripper.py)
`RG2_MIN_FORCE_N = 3.0` (22행) · `RG2_MAX_FORCE_N = 40.0` (23행),
레지스터 눈금 0.1 N (`_FORCE_TO_REGISTER = 10`, 27행).
`close` 에서 **3~40 N 밖이면 거부**합니다 (102–106행, `_reject`).

**하한 3 N 도 검사합니다.** 큐 21(09-06 4인 합의)로 [#301](https://github.com/jaebeom/ROKEY_P2_B2/pull/301)
에서 들어갔고 마스터 PC 설치본에도 있습니다(09-08 04:5x 확인,
[`master-pc-status.md`](../operations/master-pc-status.md)). 상한과 **똑같이 거부**이고
절삭(clamp)하지 않습니다 — 하한 아래는 그리퍼 거동이 규정되지 않기 때문입니다
(`gripper.py:19-21` 주석 · 파지 계약 §9-7).

> **다만 이 검사에 도달하는 경로가 아직 없습니다**(큐 47). `Rg2Hardware` 는 `gripper.py:33` 의
> `Protocol` 뿐이라 구현이 저장소에 0개이고, `handle_gripper_command` 를 부르는 곳은 **테스트뿐**입니다.
> **배포돼 있으나 아직 작동하지 않습니다.** 이 문단은 「노드가 무엇을 검사하는가」이지
> 「지금 그 검사가 도는가」가 아닙니다.

### 2-1. 폭 단위가 입력과 출력에서 다릅니다 — 구현 전에 보십시오

큐 47 의 ⓐ·ⓑ 어느 쪽으로 가든 `Rg2Hardware` 를 새로 구현하게 됩니다. 그때 걸릴 자리입니다.

| 방향 | 코드 | 단위 |
| --- | --- | --- |
| 입력 `move_gripper(width_register, …)` | `gripper.py:73` `round(width_m * _WIDTH_TO_REGISTER)`, `_WIDTH_TO_REGISTER = 10_000` | **0.1 mm** (본 표 「조정 분해능」과 같음) |
| 출력 `get_width()` | `gripper.py:91` `float(width_mm) / 1000.0` | **mm** |

**실행으로 확인했습니다.** 구현체만 둘로 바꾸고 나머지는 저장소 코드 그대로 `handle_gripper_command` 를 부른 결과입니다
(`close` · `width_m 0.030` · `force_n 20`):

| `get_width` 단위 | 실제 폭 | `final_width_m` | 보고된 값 | `grip_detected` | `success` |
| --- | --- | --- | --- | --- | --- |
| **mm**(맞는 구현) | 30.0 mm | 0.0300 | 30.0 mm | True | True |
| **mm**(맞는 구현) | 10.5 mm | 0.0105 | 10.5 mm | True | True |
| **0.1 mm**(틀린 구현) | 30.0 mm | 0.3000 | **300.0 mm** | True | True |
| **0.1 mm**(틀린 구현) | 10.5 mm | 0.1050 | **105.0 mm** | True | True |

**넷 다 `success=True` 이고 `grip_detected` 도 그대로입니다.**

■ **그리고 위험한 줄은 300 mm 가 아니라 105 mm 입니다**

300 mm 는 **스트로크 0~110 mm 밖**이라 범위 검사 하나로 잡힙니다.
그런데 **빈 손 10.5 mm 는 105 mm 로 읽히고, 그것은 범위 안이며 완전 열림(110.6 mm)에 가깝습니다.**
**말이 되는 값이라 아무 검사에도 안 걸립니다.**

**그러면 D-GRIP 판정이 뒤집힙니다.** 판정식은 「`grip == 1` **그리고** `width >` 빈 손 하한」이고 그 하한은 **12.5~13 mm** 입니다
(빈 손 10.5 + 여유 2 mm). **틀린 단위에서는 빈 손이 105 mm 로 오므로 하한을 한참 넘습니다** —
**빈 손을 「물었다」로 판정합니다. D-GRIP 이 고치려던 바로 그 결함입니다.**

■ **검증점 하나면 갈립니다** — 구현체가 **알려진 폭**(완전 열림 **110.6 mm** 또는 빈 손 **10.5 mm**)을
**그 값 그대로** 돌려주는지 한 번 보는 것. 단위가 어긋나면 그 하나에서 걸립니다.

**같은 폭인데 눈금이 10 배 다릅니다.** 그리고 `Protocol` 선언(`gripper.py:38` `def get_width(self) -> float | None`)에
단위가 적혀 있지 않습니다. 0.1 mm 를 돌려주는 구현을 끼우면 `final_width_m` 이 **10 배**로 나가고,
`grip_detected` 는 정상으로 보이므로 **테스트가 아니라 현장에서 드러납니다**.

## 3. 좌표·자세 규약

- **`posx` 는 ZYZ 오일러 각(도 단위)입니다.**
  `Rotation.from_euler('ZYZ', [rx, ry, rz], degrees=True)`.
  **ZYX(roll-pitch-yaw)로 읽으면 자세가 틀립니다** —
  [`study/corecode.md`](../study/corecode.md) §2 가 이 함정을 따로 적어 둔 자리입니다.
- **`movej` 는 관절 공간**이라 특이점이 없고, **`movel` 은 작업 공간**이라 역기구학
  다중해(solution index)를 함께 봐야 합니다 (`corecode.md` §4).
  M9-d 에서 **가상 로봇 기동 자세(관절 전부 0)가 특이점**이라 task-space `jog` 가
  거부된 것이 이 이야기의 실제 사례입니다
  ([M9-d 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_2120_M9d-특이점-이탈-home실측-splitbrain.md)).

## 4. DSR ROS 2 인터페이스 — **우리가 실제로 쓴 것만**

DSR 은 이보다 훨씬 많은 서비스를 광고합니다. 아래는 우리 기록에 호출·관측이
남은 것뿐입니다.

| 이름 | 형 | 어디서 썼나 |
| --- | --- | --- |
| `/dsr01/dsr_controller2/motion/move_joint` | `dsr_msgs2/srv/MoveJoint` | 특이점 이탈용 자세 이동. **allowlist 를 늘리지 않고** DSR 자체 서비스로 했습니다 (M9-d·M10 기록) |
| `/dsr01/dsr_controller2/motion/move_home` | — | bringup 이 광고하는 것을 관측 |
| `/dsr01/dsr_controller2/system/get_robot_mode` · `set_robot_mode` | `dsr_msgs2/srv/GetRobotMode` · `SetRobotMode` | 로봇 모드 확인 |
| `/dsr01/joint_states` | `sensor_msgs/JointState` | **DSR 컨트롤러가 직접 발행**합니다 — 우리 노드의 `observe()` 도 어댑터 `revision` 캐시도 거치지 않습니다. 가상 bringup 실측 **100 Hz** ([ADR 0005](../adr/0005-stop-failure-branches.md) W3 행) |

```bash
# 가상 bringup (마스터 PC 호스트. 컨테이너 아님 — robot.Dockerfile 에 DSR 이 없습니다)
ros2 launch m0609_rg2_bringup bringup.launch.py mode:=virtual rviz:=false
```

## 5. 정지 경로

**웹 관제의 정지는 DSR 서비스를 직접 부르지 않습니다.** 우리 노드를 거칩니다.

| 경로 | 형 | 비고 |
| --- | --- | --- |
| `/robot_control_node/emergency_stop` | `std_srvs/Trigger` | `web-api` 의 `RobotSafety` 어댑터가 호출 ([`web-ros.md`](../architecture/web-ros.md) §2-2) |

- **`emergency_stop` 은 모션 슬롯을 통과하지 않는 별도 레인**입니다
  (ADR 0002 결정 4). 정지가 자기가 세우려는 모션을 기다리면 쓸모가 없습니다.
- **`estop` 은 실제 정지 경로가 성공했을 때만 `success=true`** 입니다 — 전달을
  실행으로 보고하지 않습니다 (ADR 0003 결정 2).
- **그래서 이 노드 아래가 미확인입니다.** 통신이 끊기거나 노드가 죽었을 때
  로봇·드라이버가 **물리 브레이크를 체결하는지**는 확인된 적이 없습니다 —
  [튜터 질의 1번](../operations/m16-tutor-questions.md#1-통신-먹통노드-무응답-시-물리-브레이크-최우선).
  그 답 전까지 [ADR 0005](../adr/0005-stop-failure-branches.md) 는 초안입니다.
- **드라이버 쪽 정지 경로에서 확인된 것 셋**(원격(클로드) 09-06 소스 감사,
  `816ecb5` = 빌드본 `31750d6`) — `move_stop_cb`(`dsr_controller2.cpp:750-753`)가
  **로그를 한 줄도 안 찍는다**(`movej_cb:433` 은 무조건 찍고, `move_home_cb:825`
  는 `#define _DEBUG_DSR_CTL 0`(`dsr_controller2.hpp:240`)으로 꺼져 있다) ·
  `stop_mode` **범위 검사가 없다**(`:752` 가 `int32` 를 그대로 캐스팅) ·
  `move_stop` 만 **별도 콜백 그룹**(`:2387`·`:2435`, 실제 선점 여부는 실행기 종류에
  달려 미확인).

## 6. 미확인 목록 (튜터 질의로 올림)

| 값 | 왜 필요한가 |
| --- | --- |
| ~~M0609 자유도 · 가반하중 · 리치~~ | **09-06 닫힘** — §1-1 (웹 User Manual V3.2.0) |
| M0609 제원 **버전 주의** | 웹 매뉴얼 3.2.0 M0609 페이지(리서치 인용·미열람): 6 kg · 900 mm · TCP 1 m/s · ±0.03 mm · 27 kg · IP54 · J1/J2 ±360°·150°/s · J3 ±150°·180°/s · J4~J6 ±360°·225°/s. **구판 Installation Manual v2.1 은 ±0.05 mm · 32 kg · 커넥터 품번 다름** — 채우기 전에 우리 세대·SW 버전에 맞는 페이지를 열고, 표에 매뉴얼 버전·URL 을 같이 적는다 |
| 통신 두절 시 물리 브레이크 | [질의 1번](../operations/m16-tutor-questions.md) — 정지 실패 갈래 설계가 여기 달려 있음 |
| 「로그 및 알람 코드 정의서」 | API Manual V1.32 §3.2.3 이 코드 설명을 이 별도 문서로 넘긴다(`DRSC.h` enum). 알람 1020·7122 의 공식 설명은 여기에만 있음. 공개 자료실 목록에 없음 — 튜터·두산 지원 요청 |

M0609 세 값은 제조사 페이지(두산 M0609 제품 페이지
`https://www.doosanrobotics.com/en/product-solutions/product/m-series/m0609/` ·
`manual.doosanrobotics.com`)를 열어 읽은 뒤 채웁니다. 2026-09-05 원격 세션에서는
doosanrobotics.com · manual.doosanrobotics.com · robodk.com 이 프록시로 열리지 않아
채우지 못했습니다. 저장소 안의 「약 900 mm」(`scripts/handeye_npy_to_yaml.py` 주석)와
발표자료 초안의 6축·6 kg·900 mm 는 출처가 달려 있지 않아 옮기지 않았습니다.

## 7. 제조사 문서 인용 — 정지·상태·알람 (2026-09-06 저녁, 작전(클로드))

> [!WARNING]
> **버전 주의 (2026-09-07 11:5x 추가).** 아래 인용은 전부 **V2.12.3** 이고, **우리 기체의
> 컨트롤러는 2.12.1** 입니다 — 한현준이 펜던트 시스템 정보에서 확인했고 09-06 launch
> 원문 `GF02120100` 과 일치합니다. **같은 세대가 아닙니다.**
>
> 실제로 이 차이가 판단을 하나 뒤집었습니다. 「`stop_mode` 0 은 예약값」이라는 서술은
> **API Manual V1.32 p.38 하나뿐**이고, 기체와 같은 세대의 **DRL Programming Manual
> 2.12.1** 은 `DR_QSTOP_STO` 를 「Quick stop (Stop Category 1 without STO)」로 적어
> 우리 빌드의 `MoveStop.srv` 주석과 **글자까지 같습니다.** 즉 어젯밤 「매뉴얼과 소스가
> 어긋난다」로 본 것은 **세대가 다른 문서를 비교한 결과**였습니다(레슨런 [0907](../lessons/0907.md) §4).
>
> **아래 인용을 결정 근거로 쓸 때는 그 항목이 2.12.1 에서도 같은지 먼저 보십시오.**
> 하드웨어 사양·정지 범주 실측치처럼 판이 바뀌어도 안 변하는 것과, 값·enum·API 서술처럼
> 바뀔 수 있는 것을 갈라야 합니다.

**출처 원본**: 두산로보틱스 자료실 `https://robotlab.doosanrobotics.com` (Online Manual Center, 매뉴얼 카드에서
시리즈 M-SERIES · 버전 선택 · 언어 선택 뒤 다운로드). 2026-09-06 19:15~19:33 임재범이 받아 구글 드라이브
`내 드라이브/dsr docs` 에 둠. 저장소에는 넣지 않는다(외부 저작물). 아래 표의 **파일명이 인용 단위**이고, 각
절의 「출처」는 그 파일의 절 번호·쪽 번호다. 쪽 번호는 PDF 하단 인쇄 쪽수(EN·KR 이 다르면 둘 다 적음).
텍스트는 PyMuPDF 로 추출해 읽었고, 원본을 못 연 것은 범위를 적었다.

| 파일명(드라이브 `dsr docs`) | 문서 | 버전 | 읽은 범위 |
| --- | --- | --- | --- |
| `external_Doosan_Robotics_Programming_Manual_V2.12.3_EN.pdf` · `_KR.pdf` | Programming Manual (DRL) | V2.12.3 | 전체 653 쪽(EN 기준) |
| **웹** https://v2-manual.scroll.site/ko/v2-programming-manual/2.12.1/publish | Programming Manual (DRL) **웹판** | **V2.12.1 — 기체와 같은 판**(펜던트 확인 09-07 11:45, 한현준) | 전체(웹). `stop(st_mode)` 원문은 [튜터 질의 §8-3](../operations/m16-tutor-questions.md) — 정지·상태 인용은 이 판으로 재확인할 것 |
| `external_Doosan_Robotics_User_Manual_V2.12.3_EN (MH-Series).pdf` · `_KR (MH-Series).pdf` | User Manual (M/H-Series) | V2.12.3 | **드라이브 텍스트 변환본 1~79 쪽(PART 1 안전 매뉴얼)만** — 원본 26 MB 는 세션 한도로 미개봉 |
| `일반비_Doosan_Robotics_API_Manual_V1.32_v1.32_KR 1.pdf` | API Manual (DRFL) | V1.32 | 전체 378 쪽 |
| `Doosan_Robotics_ROS_Manual_ver1.13_20211020A(Kor.).pdf` | ROS Manual | v1.13 (2021-10-20, 본문 표기 v1.11, ROS 1 kinetic/melodic) | 전체 386 쪽 — 서비스 뜻은 같되 이름·타입은 마스터 PC 의 doosan-robot2(jazzy) `srv` 가 기준 |
| `Doosan_Robotics_Reference_Manual_V2.10_v2.2_KR.pdf` | Reference Manual | V2.10 | 텍스트 변환본 앞부분(목차)만 — 워크셀·컨베이어 내용, 이 절과 무관 |
| `Doosan Robotics - V2.12.4 SW 배포 노트 (국문).pdf` · `일반비_V3.6 SW 배포 노트-20260501.pdf` | SW 배포 노트 | V2.12.4 · V3.6 | 전체 — 이 절의 값과 무관 |

우리 컨트롤러의 실제 SW 버전은 미확인(펜던트 설정 → 시스템 정보, 09-07 아침 확인 항목). 펜던트 UI 가 2.x
계열이라 V2.12.3 문서를 골랐다.

**웹 원문(사람이 여는 경로, 원격 세션은 프록시 차단 — 09-06 20:05 리서치(클로드) 인용, 이 세션 미열람)**:
`https://manual.doosanrobotics.com/` (웹 매뉴얼 센터, 버전 3.2.0~3.7.0·언어가 URL 경로 — 쪽 번호 대신
**URL 로 인용**) · `https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/` (ROS 2 jazzy 토픽·서비스
정의, Humble→Jazzy QoS 변경 노트 포함) · `https://manual.doosanrobotics.com/en/api/1.32/Publish/` (API V1.32
웹판, 절 번호 동일) · `https://github.com/doosan-robotics/doosan-robot2` jazzy 브랜치 `dsr_msgs2/msg`·`srv` (1차
근거 — 마스터 PC 워크스페이스에 이미 있음). 인용할 땐 「문서 · 버전 · URL」 셋을 같이 적는다 — 세대별로 값이
다르다(§6 M0609 제원 주의).

### 7-1. 정지 모드 (`stop(st_mode)` / `MoveStop.srv` `stop_mode`)

| 값 | 상수 | 뜻 | 출처 | 우리 코드 |
| --- | --- | --- | --- | --- |
| 0 | `STOP_TYPE_QUICK_STO` / `DR_QSTOP_STO` | **「내부 예약 사용」·「reserved」** | API §3.1.20 p.38 · ROS `MoveStop.srv` p.82 | `dsr.py` `_DR_QSTOP_STO = 0` → **`emergency_stop` 이 예약값을 보낸다** |
| 1 | `STOP_TYPE_QUICK` / `DR_QSTOP` | 빠른 정지(모션 궤적 유지), 정지 범주 2 | 같은 곳 · Programming §2.5.5 p.138 | P1 `m0609_*` 가 쓴 값 |
| 2 | `STOP_TYPE_SLOW` / `DR_SSTOP` | 느린 정지(최대 감속의 약 1.5 배) | 〃 | `dsr.py` `_DR_SSTOP = 2` (웹 `stop`) |
| 3 | `STOP_TYPE_HOLD` = `EMERGENCY` / `DR_HOLD` | 감속 없이 즉시(긴급 정지) | API p.39 · Programming p.138 | 미사용 |

**출처** — API Manual V1.32 §3.1.20 `enum.STOP_TYPE` p.38~39 · ROS Manual v1.13 §7.2.17 `MoveStop.srv` p.82 · §7.10.2 `DrlStop.srv` p.172 · Programming Manual V2.12.3 §2.5.5 `stop(st_mode)` p.138~140.
Programming Manual p.138 원문: 「`DR_QSTOP_STO`·`DR_QSTOP` 은 정지 범주 1·2 에 대응하지만 **토크 오프
같은 후속 동작과는 연결되지 않는다**」 — 소프트웨어 정지는 어느 모드든 서보를 끄지 않는다. ROS p.82:
「E-stop 을 제외한 모든 Stop 모드는 현재 수행 중인 구간의 모션을 정지」.

**소스는 값 `0` 을 「예약」으로 적지 않습니다 — 매뉴얼과 어긋납니다.** jazzy
`dsr_common2/include/DRFC.h:425` 는 `STOP_TYPE_QUICK_STO = 0` 으로 이름을 주고,
저장소의 `dsr_msgs2/srv/MoveStop.srv` 주석은 `DR_QSTOP_STO(0) : Quick stop (Stop
Category 1 without STO(Safe Torque Off)` 입니다. **어느 쪽이 컨트롤러의 실제
동작인지는 저장소로 못 가립니다** — `_stop()` 구현체는 바이너리(`libDRFL`)입니다.
`STOP_TYPE_HOLD`(3)와 `STOP_TYPE_EMERGENCY` 는 **같은 값**입니다(`DRFC.h:429-430`).
확인: 원격(클로드) 09-06, 업스트림 `816ecb5` 와 빌드본 `31750d6` 양쪽에서 같은 줄.

### 7-2. 로봇 상태 (`enum.ROBOT_STATE`, `get_robot_state()`, `RobotState.msg`)

| 값 | 상태 | 뜻 |
| --- | --- | --- |
| 1 | `STATE_STANDBY` | 지령 대기 |
| 2 | `STATE_MOVING` | 동작 중 |
| 3 | `STATE_SAFE_OFF` | **서보 오프**(제어 정지 뒤 모터·브레이크 전원 차단) |
| 5 | `STATE_SAFE_STOP` | 안전 정지(제어 정지만) |
| 6 | `STATE_EMERGENCY_STOP` | **비상 정지 — E/M 버튼**으로 어느 상태에서든 진입 |
| 7 | `STATE_HOMMING` | 홈밍(하드웨어 정렬) |
| 8 | `STATE_RECOVERY` | 복구 모드 |

**출처** — API Manual V1.32 §2.2.5 「로봇 운용 상태」·§2.2.6 「로봇 상태 천이」 p.26~27 · ROS Manual v1.13 §7.1.1 `RobotState.msg` p.42(: `robot_state`·`robot_state_str`·`homming_completed`·`drl_stopped`·`disconnected`) · §12.1.9 `get_robot_state()` p.364. 우리 `observe()` 는 이 값을 읽지 않는다(작전 계획 큐 31).

### 7-3. 알람·로그 (`OnLogAlarm` `level`/`group`/`index`)

| 필드 | 값 | 뜻 |
| --- | --- | --- |
| `level` | 1 / 2 / 3 | 정보 / 경고(로봇 정지) / 오류(안전·장치 오류 정지) |
| `group` | 1 / 2 / 3 / 4 / 5 | 하위 제어기 프레임워크 / 알고리즘 / GUI / 인버터 / **안전 보드(Safety Controller)** |
| `index` | 코드 | 설명은 「로그 및 알람 코드 정의서」 별도 문서(§6) |

**출처** — API Manual V1.32 §3.2.1 `LOG_LEVEL` · §3.2.2 `LOG_GROUP` · §3.2.3 `LOG_CODE` p.50, §3.3.7 `TOnLogAlarmCB` p.56. 09-06 의 `level 1 / group 1 / index 1020` = 정보·프레임워크·1020(펜던트 「Homing 모드
완료」), 펜던트 `[5.7122]` = 안전 보드 그룹·코드 7122(「STO Relay Fault」, param 1:1 · 2:1). **7122 는 E-Stop 누름(17:50:00)이 아니라 E-Stop 상태에서 외부 제어가 끊긴 직후(17:52:24)에 기록됐다** — 「정상 E-Stop 이벤트」로 단정하지 않는다(작전 계획 큐 31).

### 7-4. M0609 정지 범주 0 (제조사 실측)

**출처** — User Manual V2.12.3 §1.16.3 「M0609 정지분류(Stop Category)」, EN p.64 · KR p.66(두 판 숫자 일치), 표 「Stop Category 0」. 확장·속도·가반 100 % 기준: J1 0.133 rad / 92 ms ·
J2 0.171 rad / 305 ms · J3 0.122 rad / 113 ms. 정지 범주 1 은 그래프(수치 없음).

### 7-4b. 물리 E-Stop 의 정지 모드 기본값

User Manual V2.12.3 §1.10.2 「Safety-rated Stop Function」 p.24: E-Stop(펜던트 버튼·TBSFT EM 단자)은 「설정된
Safety Stop Mode 에 따라 STO 또는 SS1」로 걸리며, **기본값은 SS1(Safe Stop 1 = 정지 범주 1: 최대 감속 뒤
전원 차단)**. 선택지는 STO 와 SS1 뿐. 우리 로봇이 기본값 그대로인지는 미확인([튜터 질의 6-9](../operations/m16-tutor-questions.md)).

### 7-5. 코드에 닿는 것 (결정 뒤 개발(클로드) 티켓, 이 문서는 값만)

- `dsr.py` `_DR_QSTOP_STO = 0` → 예약값. estop 모드 1 로(작전 계획 큐 32 와 한 티켓, ADR 0002 결정 4·0005 S5 문구 동반).
- `_halt` 의 `move_stop` 은 래퍼에 없음 → `MoveStop` 서비스 클라이언트 직접 호출(큐 32).
- 관측에 `robot_state`(3·6) 추가 — `RobotState` 토픽 구독 또는 `get_robot_state`(큐 31, msg 필드는 4인 합의).
- `estop_entry.py` 응답 본문·진입 시점(큐 29).

