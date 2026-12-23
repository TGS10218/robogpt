# ROS2 패키지

주제·태스크와 무관한 공통 골격만 담습니다. 설계 배경과 미확정 항목은
[`docs/architecture/ros2-workspace.md`](../docs/architecture/ros2-workspace.md)를 보세요.

| 패키지 | 책임 |
| --- | --- |
| `rokey_p2_interfaces` | 공용 메시지·서비스 (`Detection`, `DetectionArray`, `VoiceIntent`, `RobotCommand`, `GraspCandidate`, `GetDetectionPose`, `GetGraspCandidates`, `GripperCommand`, `MoveLine`, `ExecuteMotionStage`) |
| `rokey_p2_vision` | RealSense 구독 + YOLO 탐지 노드 골격 |
| `rokey_p2_voice` | wake word → STT → 의도 추출 노드 골격 |
| `rokey_p2_robot` | 두산 M0609 제어 + Modbus 그리퍼 노드 골격 |
| `rokey_p2_task` | 클릭·대화 파지 worker (`ExecuteMotionStage` → TF @ stamp → `MoveLine`). compose `task-worker` 또는 호스트 `ros2 run rokey_p2_task pick_and_place_worker` |
| `rokey_p2_bringup` | launch와 공유 파라미터 |

## 빌드 (Ubuntu 24.04, ROS 2 Jazzy)

```bash
mkdir -p ~/ros2_ws/src
cd ~/ros2_ws/src && git clone <this-repo>
cd ~/ros2_ws
colcon build --symlink-install
source install/setup.bash
ros2 launch rokey_p2_bringup bringup.launch.py
```

카메라(RealSense)와 두산 DSR 드라이버는 각자의 패키지로 별도 실행합니다.

골격 상태의 노드는 **가짜 값을 발행하지 않습니다.** 모델·마이크·로봇이
연결되기 전에는 아무것도 발행하지 않거나 명시적 실패를 반환합니다.
