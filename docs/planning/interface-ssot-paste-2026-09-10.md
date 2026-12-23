# 붙여넣기 창 — 통신 SSOT 정렬 (09-10 00:15)

> **창 끝.** 지금 붙이는 파일은
> [`freeze-dummy-hold-2026-09-10.md`](freeze-dummy-hold-2026-09-10.md)
> 이다. 이 파일의 IDL 동결 제약은 그 창이 이어 받는다.
>
> 직전 하달
> [`interface-ssot-orchestration-2026-09-09.md`](interface-ssot-orchestration-2026-09-09.md)
> 는 역할 초안이고, **이 파일이 스크린샷 세션 이름과 1:1** 이었다.
>
> 작성: 커서(배경 에이전트 — 아키 · 작전 겸임). 시각: 2026-09-10 00:15 KST.
> 규격 북마크(로컬 `main` 이 아님):
> [system_interfaces.md @37e67a3](https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md)
> · PR [#662](https://github.com/jaebeom/ROKEY_P2_B2/pull/662)
>
> 한 줄: 세 `.srv` 는 `main` 에 잠겨 있다. foxglove `package not found` 는
> 오버레이. **IDL 을 다시 짓지 마라.** 각자 브랜치의 기능 추가를 멈춰라.

**카글(아키)-P2B2 에는 붙이지 않는다.** 그 세션이 이 창을 썼다.

이 목록에 **마스터 PC 세션은 없다.** colcon · foxglove 재실행은 그 자리
(T-IFACE-OVERLAY). 아래 여덟에게 빌드를 시키지 마라.

전달 순서(스크린샷 위→아래, 아키 제외): 머전 → 3d 웹 뷰 → QA → 브릿 →
3D → 백엔 → 두로 → 프론. 한 채팅에 한 제목만.

| 붙여넣을 창 | 저장소 호칭 | 지금 브랜치(참고) |
| --- | --- | --- |
| 카글(머전)-P2B2 | 커서(배경 에이전트 — 머전) | `cursor/staging-fe-be-9f9b` |
| 가벼운 3d 웹 뷰 | 커서(배경 에이전트 — 3D) 웹 뷰어 세션 | 브랜치 없음(관측 오버레이) |
| 커글(QA)-P2B2 | 커서(배경 에이전트 — QA) | `cursor/qa-http-matrix-cfa4` |
| 커글(브릿)-P2B2 | 커서(배경 에이전트 — 브릿) | `cursor/ros-web-bridge-contract-66b6` |
| 커지(3D)-P2B2 | 커서(배경 에이전트 — 3D) | `cursor/camera-tf-single-owner-a2c2` |
| 커글(백엔)-P2B2 | 커서(배경 에이전트 — 백엔) | `cursor/pick-and-place-http-c665` |
| 커지(두로)-P2B2 | 커서(배경 에이전트 — 두로) | `cursor/grasp-trajectory-opt-5dbd` |
| 커글(프론)-P2B2 | 커서(배경 에이전트 — 프론) | `cursor/teaching-alarm-command-gate-db19` |

펜스 밖은 전달자(임재범)의 말이다. 수신자는 **자기 제목 블록만** 지시로 받는다.

---

### ▣ 카글(머전)에게

```
[커서(Grok) → 커서(배경 에이전트 — 머전) | 전달: 임재범 | T-IFACE-FREEZE | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  PR https://github.com/jaebeom/ROKEY_P2_B2/pull/662
  origin/main 만 grep 하고 「규격 없음」으로 멈추지 마라. 인덱스는 이 blob.

목표
  rokey_p2_interfaces 의 .msg/.srv 필드를 바꾸는 PR 을 머지 큐에서 멈춘다.
  정본은 origin/main 의 ros2/rokey_p2_interfaces 와 tests/test_ros_interfaces.py.
  네 브랜치 cursor/staging-fe-be-9f9b 에서 기능 머지를 재개하지 마라.

제약
  colcon 금지(마스터 PC 아님). 태그 금지(사람). CI 빨강·main 충돌·큐 순서 밖이면
  머지하지 마라(AGENTS.md 역할 승계). 지명 없는 머지는 하지 마라.
  has_pad_extension / pad_extension_m / pose_camera / approach_pose 를 넣는 PR
  은 거절.

입출력
  입력: 열린 PR 의 ros2/rokey_p2_interfaces/** diff.
  출력: 필드 추가·삭제·개명 PR 표(번호·한 줄). 0건이면 「0건」과 검색한 ref.

DoD
  1. 잠금 튜플(EXECUTE_MOTION_STAGE_REQUEST 등)이 blob §2 와 같다.
  2. .srv 를 고친 열린 PR 이 있으면 머지하지 않고 임재범에게 한 줄.
  3. #662 와 IDL 무관한 기능 PR 도 이 창에서는 머지하지 않는다.
```

---

### ▣ 가벼운 3d 웹 뷰에게

```
[커서(Grok) → 커서(배경 에이전트 — 3D) | 전달: 임재범 | T-IFACE-WEB3D | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  shared/bridge-types.ts 머리말: Foxglove/rosbridge/WebRTC 경로는 계약이 아니다.

목표
  가벼운 3D 웹 뷰는 관측 오버레이다. :3000 대시보드를 대체하지 않는다.
  URDF·/tf 가 보이면 표준 타입이다. 커스텀 세 서비스가 안 열리면 IDL 을
  고치지 말고 오버레이 source 문제로 보고하라.

제약
  브라우저에서 ros2 서비스 호출 금지(call_service · ExecuteMotionStage 직접).
  compose.yaml 에 foxglove 를 제품 서비스로 넣지 마라(4인 합의 대기).
  새 HTTP 경로 0. shared/types.ts 키 추가 금지.
  ~/ROKEY_P2_B2 · ~/cobot2_ws 경로 mv 금지.
  이 세션은 마스터 PC 가 아니면 foxglove 로그 원문을 발명하지 마라.

입출력
  입력: 인덱스 §3.
  출력: 뷰가 구독하는 토픽 목록이 §3-2 안이거나 표준 메시지인지 한 표.
        계약 밖 토픽을 쓰고 있으면 「뺌」이지 「계약에 올림」이 아니다.

DoD
  1. 관제 소켓은 WS /api/ws/telemetry 유지. 3D 뷰가 명령을 보내지 않음.
  2. /rokey/detections 가 안 그려지면 .msg 를 고치지 않음.
  3. 기능 PR 을 이 창에 새로 열지 않음.
```

---

### ▣ 커글(QA)에게

```
[커서(Grok) → 커서(배경 에이전트 — QA) | 전달: 임재범 | T-IFACE-QA | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/contracts/web-practice.md
  붙여넣기: TASK.md QA 세션 블록.

목표
  규격을 어기면 실패하는 시나리오를 tests/qa 에 적는다. 구현을 고쳐 초록으로
  만들지 마라. 브랜치 cursor/qa-http-matrix-cfa4 의 기능 확장을 멈춰라.

제약
  수정 허용: tests/qa/ 만.
  금지: src/ web/ services/ shared/ ros2/ 매니페스트, tests/qa 밖.
  실기·live API·ros2 service call 을 이 세션이 로봇에 붙이지 마라.
  stamp 0 거절·pose 본문 422 는 문자열이 계약에 있는지로 잠근다.

입출력
  입력: 인덱스 §4, web-practice §2·§5.
  출력: tests/qa 시나리오. 최소 넷:
    - 세 서비스 이름 문자열이 계약과 같음
    - ExecuteMotionStage stamp 0 은 거절이 정답(호출하지 않고 명세로)
    - POST /api/tasks/pick_and_place 에 pose 있으면 422
    - 프론트가 /rokey/task/execute_motion_stage 를 부르면 실패

DoD
  1. 실패하는 테스트가 먼저다. 백엔·프론이 받는다.
  2. foxglove WARN 0건은 마스터 로그(티어 2). 로그 없으면 「미관측」.
  3. 새 HTTP 경로를 테스트에 발명하지 않음.
```

---

### ▣ 커글(브릿)에게

```
[커서(Grok) → 커서(배경 에이전트 — 브릿) | 전달: 임재범 | T-IFACE-BRIDGE | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  shared/bridge-types.ts · shared/bridge.schema.json
  네 브랜치 cursor/ros-web-bridge-contract-66b6 에서 와이어를 더 늘리지 마라.

목표
  제품 브릿지는 FastAPI WS + MJPEG 이다. foxglove_bridge 는 진단 오버레이.
  바인딩 WARN 이 남으면 IDL 이 아니라 source 순서다.

제약
  새 HTTP 경로 0. rosbridge / WebRTC / gRPC 추가 금지.
  compose.yaml 에 foxglove 넣지 마라(4인 합의 대기).
  FORBIDDEN_BRIDGE_OPS(advertise/publish/call_service) 를 열지 마라.
  src/ web/ 의 관제 경로를 Foxglove WS :8765 로 바꾸지 마라.

입출력
  입력: 인덱스 §1·§3, bridge-types.ts.
  출력: 검증 체크리스트(마스터가 돌릴 명령·기대 로그). 이 세션이 마스터 PC
  가 아니면 로그 원문을 만들지 마라.

DoD
  1. 제품 소켓 = /api/ws/telemetry. stale = robot.link. 정지 = POST /api/runtime/stop.
  2. 세 서비스 타입이 안 열리면 .srv 를 고치지 않음.
  3. /tf · /robot_description · /rokey/detections 가 같은 오버레이인지 항목으로만.
```

---

### ▣ 커지(3D)에게

```
[커서(Grok) → 커서(배경 에이전트 — 3D) | 전달: 임재범 | T-IFACE-3D | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  네 브랜치 cursor/camera-tf-single-owner-a2c2 의 TF 소유 변경을 이 창에서
  이어가지 마라. 카메라 체인 실측은 마스터 PC.

목표
  GetGraspCandidates / GetDetectionPose 필드를 바꾸지 않는다.
  그랩 ROI 는 aligned-to-color. depth/image_rect_raw 금지.
  approach_pose 를 응답에 넣지 마라.

제약
  ros2/rokey_p2_interfaces 금지. 캘리브레이션 실값 Git 금지.
  pose_camera 필드 부활 금지. 자루 15 mm 를 grasp_z_offset_m 에 더하지 마라.
  「가벼운 3d 웹 뷰」 세션과 역할이 겹치면 뷰어는 그쪽, 너는 비전·TF 계약만.

입출력
  입력: 인덱스 §2-2·§2-3, Detection.msg · GraspCandidate.msg.
  출력: 네 코드가 잠금 필드 밖으로 키를 쓰는지 한 줄. 없으면 「0건」.

DoD
  1. 커스텀 메시지가 Foxglove 에서 안 열리면 .msg 를 고치지 않고 브릿/마스터로.
  2. header.stamp (0,0) 후보를 만들지 않음.
  3. 이 창에 새 기능 PR 없음.
```

---

### ▣ 커글(백엔)에게

```
[커서(Grok) → 커서(배경 에이전트 — 백엔) | 전달: 임재범 | T-IFACE-BE | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  shared/types.ts · shared/openapi.yaml
  붙여넣기: TASK.md 백엔드 세션 블록.
  브랜치 cursor/pick-and-place-http-c665 에서 규격 밖 필드를 더하지 마라.

목표
  잠긴 srv 를 소비하는 어댑터가 잠금 목록과 같은지 점검한다.
  Mock 으로 필드를 빼거나 보태지 마라. 서버를 다시 만들지 마라 — 이미
  detection_node · pick_and_place_worker 가 있다.

제약
  수정 허용: src/rokey_p2/, tests/(tests/qa 제외), services/.
  금지: web/ shared/(규격 변경) tests/qa/ ros2/rokey_p2_interfaces
  package.json tsconfig.json pyproject.toml.
  POST /api/tasks/pick_and_place 본문 {detection_id} 만. pose·chosen_by·label 없음.
  web-api 가 MoveLine 을 이름하지 않음. ExecuteMotionStage 만.

입출력
  입력: src/rokey_p2/adapters/ros/pick_and_place.py
  GRASP_CANDIDATES_SERVICE · EXECUTE_MOTION_STAGE_SERVICE.
  출력: 어긋난 필드 파일:줄. 없으면 「잠금과 0건 차이」.
  고칠 곳이 .srv 면 코드를 맞추지 말고 아키텍트에 제안.

DoD
  1. ExecuteMotionStage 요청에 grasp_z_offset_m 이 있다. 자루 15 mm 를 넣지 않음.
  2. stamp (0,0) 을 보내지 않음.
  3. E-Stop/jog 는 기존 allowlist. 새 kind 없음.
```

---

### ▣ 커지(두로)에게

```
[커서(Grok) → 커서(배경 에이전트 — 두로) | 전달: 임재범 | T-IFACE-DSR | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  브랜치 cursor/grasp-trajectory-opt-5dbd 의 궤적 최적화를 이 창에서 이어가지
  마라. T-J6-1(#646·#647) 은 main. 다시 쓰지 마라.

목표
  foxglove 세 서비스의 서버는 네 노드가 아니다.
  GetDetectionPose·GetGraspCandidates = detection_node
  ExecuteMotionStage = pick_and_place_worker
  너는 MoveLine · GripperCommand · emergency_stop 응답이 예외 없이 리턴하는지.

제약
  세 서비스를 robot_control_node 로 옮기지 마라.
  MoveLine.srv · GripperCommand.srv 필드를 이 창에서 바꾸지 마라.
  정지 실패 로그가 노드를 죽이지 않게 한다(CLAUDE.md 리뷰 10 · #380).
  경로 mv 금지.

입출력
  입력: ros2/rokey_p2_robot/topics.py 의 EMERGENCY_STOP_SERVICE ·
  MOVE_LINE_SERVICE · GRIPPER_COMMAND_SERVICE.
  출력: 핸들러가 실패 분기에서도 응답 객체를 만드는지 한 줄. 코드 대수술 없음.

DoD
  1. /robot_control_node/emergency_stop 은 std_srvs/Trigger. 실패해도 응답.
     idle 로 위장하지 않음.
  2. gripper_command 게이트 필드(has_measured_width 등)를 빼지 않음.
  3. 새 서비스 이름 발명 없음. 이 창에 궤적 PR 없음.
```

---

### ▣ 커글(프론)에게

```
[커서(Grok) → 커서(배경 에이전트 — 프론) | 전달: 임재범 | T-IFACE-FE | 09-10 00:15]

북마크
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/shared/types.ts
  https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md
  붙여넣기: TASK.md 프론트엔드 세션 블록.
  브랜치 cursor/teaching-alarm-command-gate-db19 의 기능 추가를 멈춰라.
  콕핏 알람 게이트는 이미 결정(임재범 09-07). 이 창에서 키를 늘리지 마라.

목표
  대시보드 :3000 페이로드가 shared/types.ts 와 같다.
  ROS srv 필드를 화면에 복제하지 마라.

제약
  수정 허용: web/frontend/ 만.
  금지: src/ tests/ services/ shared/(규격 변경) package.json tsconfig.json
  pyproject.toml.
  ExecuteMotionStage / GetDetectionPose / GetGraspCandidates 를 import·호출 금지.
  클릭은 POST /api/tasks/pick_and_place {detection_id}.
  pose · posx · chosen_by · label 본문 금지.
  Foxglove WS :8765 를 화면 관제 소켓으로 쓰지 마라.
  types/control.ts 사본에 규격 밖 키를 더하지 마라.

입출력
  입력: shared/types.ts 의 PickAndPlaceRequest · TelemetryPayload · GraspChosen.
  출력: 프론트가 쓰는 키가 types.ts 밖이면 파일:줄. 없으면 「0건」.
  API 가 붙기 전에는 같은 타입의 Mock 으로만 렌더.

DoD
  1. GraspChosen 에 pose 없음. width_m 은 RG2 m.
  2. detections == null 이 미관측. 빈 배열이 아님.
  3. 이 창에 새 화면/경로 PR 없음.
```
