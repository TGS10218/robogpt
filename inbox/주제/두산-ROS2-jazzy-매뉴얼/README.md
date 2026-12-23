# 두산 ROS 2 (jazzy) 공식 매뉴얼 — 튜터 확인 사이트

| 항목 | 값 |
| --- | --- |
| 사이트 | https://doosanrobotics.github.io/doosan-robotics-ros-manual/jazzy/ (페이지 제목 「ROS2 Manual Guide v1.0」) |
| 확인 | **튜터 확인**(09-07 12:3x, 한현준). 지금까지 쓰던 PDF 「ROS Manual v1.13(2021, ROS 1)」과 달리 **jazzy `doosan-robot2` 의 서비스 이름·타입이 그대로** 나온다 |
| 이 폴더의 규칙 | 페이지 내용은 **원문 우선**으로 옮기고, 마스터 PC 빌드(`~/cobot2_ws/src/doosan-robot2 @816ecb5`)의 `srv`·`DRFC.py` 와 대조한 줄을 따로 적는다. 페이지가 우리 컨트롤러(DRCF 2.12.1)와 다를 수 있으므로 **어느 쪽이 실제 동작인지는 실기로만 정한다** |

## 파일

| 파일 | 무엇 |
| --- | --- |
| [system-services.md](system-services.md) | 「System Services」 14개 서비스 요약 + enum 표 + 우리 빌드 대조 + **09-07 실기 확인 원문**(`servo_off 3` → `get_robot_state` 3 → `set_robot_control 3`) |

## 왜 지금 이 폴더인가

09-06 에 웹 비상정지가 로봇을 세우지 못했고([P1 대비 원인](../robot-stop-미동작/P1대비-원인.md)), 09-07 오전까지 우리는 `motion/move_stop` 만 보고 있었다. 튜터가 확인해 준 이 사이트의 **System Services** 에서 `servo_off`(정지 유형 지정) · `get_robot_state` · `set_robot_control`(서보 온 복구) 세 서비스를 찾았고, 한현준이 실기에서 세 단계를 성공시켰다. 그 원문이 [system-services.md §3](system-services.md) 이다.
