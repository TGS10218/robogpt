# 통신 계약 SSOT 정렬 — 세션 하달 (09-09)

> 상태: **역할 초안. 지금 붙이는 글이 아니다.** 스크린샷 세션 이름과 1:1 인
> 붙여넣기는
> [`interface-ssot-paste-2026-09-10.md`](interface-ssot-paste-2026-09-10.md)
> (`09-10 00:15`). 개별 기능 추가를 멈추고, 이미 잠긴
> `rokey_p2_interfaces` 를 모든 오버레이에 맞춘다. IDL 을 다시 설계하지
> 않는다.
>
> 작성: 커서(배경 에이전트 — 아키 · 작전 겸임). 시각: 2026-09-09 23:58 KST.
> 정본 인덱스: [`docs/architecture/system_interfaces.md`](../architecture/system_interfaces.md).
> `main` 기준 **`eabc854`**. 북마크는 머지 뒤 GitHub blob.
>
> 직전 창 [`operation-window-2026-09-09-t-reach.md`](operation-window-2026-09-09-t-reach.md)
> 의 **배포(재빌드)** 는 그대로다. 이 파일이 그 창을 취소하지 않는다.
> T-REACH 실기 1회와 오버레이 `source` 는 같은 기계에서 직렬이다.

**작전(클로드) 펜스는 없다** — 받을 세션이 없다. 그 일은 이 파일이 한다.

## 0. 한 줄

세 서비스의 `.srv` 는 `main` 에 있다. foxglove 경고는 **미소싱**이다.
필드를 보태거나 Mock 으로 갈아끼우지 않는다. colcon 은 마스터 PC,
IDL 변경 PR 동결은 머전, 웹 타입은 프론이 `shared/types.ts` 만 본다.

## 1. 하지 말 것 (모든 수신자)

- `ros2/rokey_p2_interfaces/` 의 `.msg`/`.srv` 필드 추가·삭제·이름 변경
- `has_pad_extension` / `pad_extension_m` / `pose_camera` / `approach_pose` 부활
- 브라우저에서 ROS 서비스 호출(rosbridge `call_service` · Foxglove 을 관제 경로로)
- `~/ROKEY_P2_B2` · `~/cobot2_ws` · `~/rokey_p2_ws` 경로 `mv`
- `compose.yaml` 에 foxglove 서비스 추가(4인 합의 대기)
- 자루 15 mm 를 `grasp_z_offset_m` 에 더하기(큐 56)
- T-REACH 배포 창에 새 기능 PR

---

## 2. 수신자 블록

전달자는 자기 제목만 스크롤해 붙인다. 헤더가 없는 문장은 임재범의 것이다.

### ▣ 머전에게

```
[커서(Grok) → 커서(배경 에이전트 — 머전) | 전달: 임재범 | T-IFACE-FREEZE | 09-09 23:58]

목표
  rokey_p2_interfaces 필드를 바꾸는 PR 을 머지 큐에서 멈춘다. 정본은 이미
  origin/main 의 ros2/rokey_p2_interfaces 와 tests/test_ros_interfaces.py 다.

제약
  colcon 을 이 세션에서 돌리지 마라. 마스터 PC 가 아니다.
  190개 후보 브랜치 머지를 재개하지 마라. IDL 무관 PR 도 T-REACH 배포가
  닫히기 전에는 큐 순서 밖이다. 태그는 사람.

입출력
  입력: 열린 PR 의 ros2/rokey_p2_interfaces/** diff.
  출력: 필드 추가/삭제/개명 PR 목록 한 표(번호·한 줄). 없으면 「0건」과
  검색한 ref.

DoD
  1. tests/test_ros_interfaces.py 의 EXECUTE_MOTION_STAGE_REQUEST 등 세 목록이
     origin/main 과 이 인덱스 §2 가 같다.
  2. .srv 를 고친 열린 PR 이 있으면 머지하지 않고 임재범에게 한 줄.
  3. CI 빨강·충돌·큐 순서 밖이면 머지하지 않는다(AGENTS.md 역할 승계).
```

### ▣ 맥마클에게

```
[커서(Grok) → 마스터(클로드N) | 전달: 임재범 | T-IFACE-OVERLAY | 09-09 23:58]

목표
  foxglove_bridge 가 띄워지는 같은 오버레이에 rokey_p2_interfaces 를 빌드하고
  source 해서 Failed to add service 경고 0건을 로그 원문으로 남긴다.

제약
  경로 mv 금지. main 작업트리 고정. 임시 시험은 git worktree add.
  남이 띄운 노드를 죽이지 마라 — 시작 선언 뒤 ros2 node list · docker ps.
  IDL 소스를 고치지 마라. 이미 main 에 있다.
  실기 모션은 이 티켓의 DoD 가 아니다(T-REACH 입회).

입출력
  입력: ~/ROKEY_P2_B2 의 ros2/rokey_p2_interfaces @ 이 창의 main.
  출력: inbox/주제/마스터PC-작업기록/ 기록. 명령·출력 원문, 커밋, ROS_DOMAIN_ID.
  colcon 은 ~/rokey_p2_ws (런북). cobot2_ws 만 소싱한 셸에서 foxglove 를
  재실행해 「됐다」고 하지 마라.

DoD
  1. whoami; hostname; git -C ~/ROKEY_P2_B2 log --oneline -1 을 기록 첫 표에.
  2. colcon build --base-paths ~/ROKEY_P2_B2/ros2 --packages-select rokey_p2_interfaces
     exit 0. 필요하면 의존 노드(rokey_p2_vision · rokey_p2_task · rokey_p2_robot)도
     같은 워크스페이스.
  3. 그 셸에서 source install/setup.bash 뒤
     ros2 pkg prefix rokey_p2_interfaces 가 그 install 을 가리킨다.
  4. ros2 interface show 세 서비스 필드가 인덱스 §2 와 같다.
  5. foxglove_bridge 재실행 로그에 package 'rokey_p2_interfaces' not found 0건.
  6. 실패는 실패한 채로 남긴다. 우회는 레슨런 후보.
```

### ▣ 브릿에게

```
[커서(Grok) → 커서(배경 에이전트 — 브릿) | 전달: 임재범 | T-IFACE-BRIDGE | 09-09 23:58]

목표
  오버레이 source 뒤 foxglove_bridge 바인딩을 검증하는 절차만 적고, 웹 브릿지
  와이어를 바꾸지 않는다.

제약
  shared/bridge-types.ts 가 Foxglove 경로를 정하지 않는다. 새 HTTP 경로 0.
  rosbridge / WebRTC / gRPC 를 추가하지 마라.
  compose.yaml 에 foxglove 를 넣지 마라(4인 합의 대기).
  src/ · web/ 의 관제 경로를 Foxglove WS 로 바꾸지 마라.

입출력
  입력: docs/architecture/system_interfaces.md §3.
  출력: 검증 체크리스트(명령·기대 로그). 마스터가 돌릴 수 있는 것. 이 세션은
  마스터 PC 가 아니면 로그 원문을 발명하지 마라.

DoD
  1. 제품 브릿지는 여전히 WS /api/ws/telemetry + MJPEG /stream.
  2. foxglove 검증 항목: 세 서비스 타입 로드, /tf · /robot_description,
     커스텀 /rokey/detections 가 같은 오버레이에서 열리는지.
  3. Failed to add service 가 남으면 IDL 을 고치지 말고 source 순서를 의심.
```

### ▣ 3D에게

```
[커서(Grok) → 커서(배경 에이전트 — 3D) | 전달: 임재범 | T-IFACE-3D | 09-09 23:58]

목표
  Foxglove 3D 는 URDF/TF 시각화로 유지한다. 새 토픽·서비스를 계약에 올리지
  않는다.

제약
  GetGraspCandidates 응답에 approach_pose 를 넣지 마라.
  네이티브 depth/image_rect_raw 를 그랩 ROI 로 쓰지 마라.
  캘리브레이션 실값을 Git 에 넣지 마라.

DoD
  1. 뷰어가 쓰는 토픽이 인덱스 §3-2 안에 있거나 표준 메시지다.
  2. 커스텀 메시지가 안 열리면 3D 세션이 .msg 를 고치지 않고 브릿/마스터의
     오버레이 티켓으로 돌린다.
```

### ▣ 백엔에게

```
[커서(Grok) → 커서(배경 에이전트 — 백엔) | 전달: 임재범 | T-IFACE-BE | 09-09 23:58]

목표
  확정된 srv 를 소비하는 어댑터 필드가 잠금 목록과 같은지 점검한다. Mock 으로
  필드를 빼거나 보태지 않는다.

제약
  수정 허용: src/rokey_p2/, tests/(tests/qa 제외), services/.
  shared/ 규격 변경 금지. ros2/rokey_p2_interfaces 금지.
  POST /api/tasks/pick_and_place 본문은 {detection_id} 만.
  ExecuteMotionStage 이외의 모션 이름을 web-api 가 부르지 않는다.

입출력
  입력: src/rokey_p2/adapters/ros/pick_and_place.py 의
  GRASP_CANDIDATES_SERVICE · EXECUTE_MOTION_STAGE_SERVICE.
  출력: 어긋난 필드가 있으면 한 줄 보고(파일:줄). 없으면 「잠금과 0건 차이」.
  고칠 곳이 잠금 .srv 쪽이면 코드를 맞추지 말고 아키텍트에 제안.

DoD
  1. 어댑터가 보내는 ExecuteMotionStage 요청에 grasp_z_offset_m 이 있다.
     자루 15 mm 를 넣지 않는다.
  2. stamp (0,0) 을 보내지 않는다.
  3. E-Stop/jog 는 기존 allowlist. 새 kind 없음.
```

### ▣ 두로에게

```
[커서(Grok) → 커서(배경 에이전트 — 두로) | 전달: 임재범 | T-IFACE-DSR | 09-09 23:58]

목표
  세 foxglove 서비스의 서버가 두로 노드가 아님을 전제로, MoveLine ·
  GripperCommand · emergency_stop 응답이 예외 없이 리턴하는지 점검한다.

제약
  GetDetectionPose / GetGraspCandidates / ExecuteMotionStage 서버를
  robot_control_node 로 옮기지 마라. 앞의 둘은 detection_node, 셋째는
  pick_and_place_worker.
  MoveLine.srv · GripperCommand.srv 필드를 이 창에서 바꾸지 마라.
  정지 실패 로그가 노드를 죽이지 않게 한다(CLAUDE.md 리뷰 10 · #380).

DoD
  1. /robot_control_node/emergency_stop 은 std_srvs/Trigger 이고 실패해도
     응답을 만든다. idle 로 위장하지 않는다.
  2. gripper_command 응답의 게이트 필드(has_measured_width 등)를 빼지 않는다.
  3. 새 서비스 이름을 발명하지 않는다.
```

### ▣ 프론에게

```
[커서(Grok) → 커서(배경 에이전트 — 프론) | 전달: 임재범 | T-IFACE-FE | 09-09 23:58]

목표
  대시보드 :3000 페이로드가 shared/types.ts 와 100% 같은지 점검한다.
  ROS srv 필드를 화면에 복제하지 않는다.

제약
  수정 허용: web/frontend/ 만. shared/ 복제해 키를 늘리지 마라.
  ExecuteMotionStage / GetDetectionPose / GetGraspCandidates 를 import 하거나
  호출하지 마라. 클릭은 POST /api/tasks/pick_and_place {detection_id}.
  pose · posx · chosen_by · label 본문 금지.

DoD
  1. web/frontend 가 shared/types.ts 의 PickAndPlaceRequest · TelemetryPayload ·
     GraspChosen.width_m 만 쓴다. GraspChosen 에 pose 없음.
  2. types/control.ts 사본에 규격 밖 키를 더하지 않는다. 옮기는 일은 이 점검
     범위에서 키를 늘리지 않는 한 허용(TASK.md).
  3. Foxglove WS :8765 를 화면 관제 소켓으로 쓰지 않는다.
```

### ▣ QA에게

```
[커서(Grok) → 커서(배경 에이전트 — QA) | 전달: 임재범 | T-IFACE-QA | 09-09 23:58]

목표
  규격을 어기면 실패하는 시나리오를 tests/qa 에 적는다. 구현을 고쳐 초록으로
  만들지 않는다. 실기·live API 에 연결하지 않는다.

제약
  수정 허용: tests/qa/ 만. shared/ · src/ · ros2/ 금지.
  ros2 service call 원문은 마스터가 돌린 로그의 인용이지, 이 세션이 로봇에
  붙는 명령이 아니다. 하드웨어 marker 를 만들지 마라.

입출력
  입력: 인덱스 §4 의 가상 모드 기준과 web-practice.md.
  출력: tests/qa 시나리오. 최소:
    - 세 서비스 이름이 계약과 같은지(문자열)
    - stamp 0 ExecuteMotionStage 는 거절이 정답
    - POST pick_and_place 에 pose 가 있으면 422
    - 프론트가 세 ROS 서비스 경로를 호출하면 실패

DoD
  1. 실패하는 테스트가 먼저다. 구현 세션이 받는다.
  2. foxglove WARN 0건은 마스터 로그 증적(티어 2)이지 pytest 가 로봇에
     붙어서 확인하는 항목이 아니다. 로그 파일이 없으면 「미관측」으로 남겨라.
```

---

## 3. 선후

```
아키 인덱스 PR (이 파일 + system_interfaces.md)
  ├─ 머전: IDL 변경 PR 동결 표
  ├─ 프론 / 백엔 / 두로 / QA: 규격 밖 필드 0건 점검 (코드는 잠금과 다를 때만)
  └─ 마스터 T-IFACE-OVERLAY ──┬─ 브릿 검증 절차 실행
                              └─ 3D 뷰어 재확인
T-REACH 배포(재빌드)와 오버레이 colcon 은 같은 기계 · 한 세션 큐.
```

## 4. 통과 기준 (창)

- 인덱스 머지 뒤 구현 세션이 `.srv` 를 고친 PR 을 새로 열지 않는다.
- 마스터 로그에 foxglove `Failed to add service` 0건 **또는** 실패 원문
  (우회 금지).
- 웹 클릭 1회(T-REACH)는 이 창의 보너스이지 Foxglove `service call` 로
  대체하지 않는다.
