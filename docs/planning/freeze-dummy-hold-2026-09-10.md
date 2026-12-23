# 붙여넣기 창 — 더미를 채우지 말고 배포만 (09-10 00:40)

> **지금 이 파일을 붙인다.** 직전 창
> [`interface-ssot-paste-2026-09-10.md`](interface-ssot-paste-2026-09-10.md)
> (IDL 동결)는 유효하고, **이 파일이 그 위에 우선한다.**
>
> 작성: 커서(배경 에이전트 — 아키 · 작전 겸임). 시각: 2026-09-10 00:40 KST.
> 북마크: PR [#662](https://github.com/jaebeom/ROKEY_P2_B2/pull/662)
> [system_interfaces.md §6 @77fe0b2](https://github.com/jaebeom/ROKEY_P2_B2/blob/77fe0b2/docs/architecture/system_interfaces.md)
> · 로컬 `main` 이 한 칸 뒤면 이 blob.
>
> 한 줄: 모듈은 이미 실배선이다. **제일 시급한 것은 T-REBUILD 이지
> Dockerfile TODO·Fake adapter·`.srv` 가 아니다.** 코드 동결 오늘 14:00.
> `v1.0.0` 은 웹 클릭 집힘 1회 + E-Stop A~D 가 없어서 안 찍힌다.

**카글(아키)-P2B2 에는 붙이지 않는다.**

스크린샷 여덟에게 마스터 PC 재빌드를 시키지 마라. 배포 펜스는 맨 아래
「마스터 PC에 앉은 세션」만.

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

공통 북마크 (각 펜스에 반복):

```
https://github.com/jaebeom/ROKEY_P2_B2/blob/77fe0b2/docs/architecture/system_interfaces.md
(§6 — PR #662. 로컬 main 이 한 칸 뒤면 이 blob.)
```

---

### ▣ 카글(머전)에게

```
[커서(Grok) → 커서(배경 에이전트 — 머전) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  docs/architecture/system_interfaces.md §6 · PR #662
  직전 T-IFACE-FREEZE 도 유지(.srv 필드 변경 PR 머지 금지).

목표
  동결(오늘 14:00) 전까지 기능 PR 머지 큐를 멈춘다. 「더미를 채우는」 PR 을
  특히 멈춘다: robot.Dockerfile DSR COPY, FakeLLM 실배선, GetDetectionPose
  베이스 필드, tcp_handeye 를 worker 에 합성, Foxglove compose 제품화.

제약
  태그 금지(사람). 지명 없는 머지 금지. #662 규격 PR 은 임재범이 연다.
  네 브랜치 cursor/staging-fe-be-9f9b 에서 기능 머지 재개 금지.

입출력
  입력: 열린 PR 제목·diff 한 줄.
  출력: 「채우기」 후보 표. 0건이면 0건과 검색 ref.

DoD
  1. .srv 변경 PR 0건 머지.
  2. §6-3 스켈레톤을 채우는 PR 0건 머지.
  3. T-REBUILD 를 코드 PR 로 대체한 머지 없음.
```

---

### ▣ 가벼운 3d 웹 뷰에게

```
[커서(Grok) → 커서(배경 에이전트 — 3D) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  system_interfaces.md §3 · §6. shared/bridge-types.ts: Foxglove 는 계약이 아니다.

목표
  3D 웹 뷰는 관측 오버레이다. 관제 평면을 만들지 마라.

제약
  rosbridge call_service / ExecuteMotionStage 를 브라우저에서 부르지 마라.
  새 HTTP 경로 0. URDF 가 보인다고 커스텀 .srv 가 열린 것이 아니다(§0).

DoD
  1. 제품 클릭 경로는 여전히 POST /api/tasks/pick_and_place {detection_id}.
  2. Foxglove WARN 을 IDL 티켓으로 올리지 않는다.
```

---

### ▣ 커글(QA)에게

```
[커서(Grok) → 커서(배경 에이전트 — QA) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  system_interfaces.md §6 · shared/openapi.yaml. tests/qa/ 만.

목표
  새 기능 빨강을 만들지 마라. 있는 HTTP 계약이 깨지는지만 본다.
  Foxglove service call 성공을 T-REACH 로 적지 마라.

제약
  src/ web/ services/ shared/ 금지. live 로봇·live API 연결 금지.
  GetDetectionPose 베이스 필드·새 경로를 테스트로 요구하지 마라.

DoD
  1. 실패 테스트가 있으면 기존 경로·상태 코드만.
  2. 보고서 한 줄: 「더미 채우기 요구 0」.
```

---

### ▣ 커글(브릿)에게

```
[커서(Grok) → 커서(배경 에이전트 — 브릿) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  shared/bridge-types.ts · system_interfaces.md §1·§3·§6.

목표
  브릿지 규격을 늘리지 마라. Foxglove/rosbridge/WebRTC 를 제품 전선으로
  올리지 마라.

제약
  새 HTTP 키 0. FORBIDDEN_BRIDGE_OPS 를 풀어 서비스를 부르게 하지 마라.
  robot.Dockerfile 을 브릿지 티켓으로 채우지 마라.

DoD
  1. 브릿지 파일이 Foxglove 경로를 정하지 않은 채 유지.
  2. 기능 브랜치 cursor/ros-web-bridge-contract-66b6 동결. 새 PR 없음.
```

---

### ▣ 커지(3D)에게

```
[커서(Grok) → 커서(배경 에이전트 — 3D) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  system_interfaces.md §6-3 tcp_handeye · transform.py 머리말 · 큐 53.

목표
  카메라 TF 의 주인을 하나 더 만들지 마라. YAML×TCP 라이브러리를 worker
  경로에 합성하지 마라.

제약
  GetDetectionPose.srv 에 베이스 좌표를 넣지 마라. Time(0) TF 조회를
  「최신이라 더 정확」로 바꾸지 마라.
  브랜치 cursor/camera-tf-single-owner-a2c2 기능 추가 중지.

DoD
  1. 라이브 변환 주체는 그대로 worker /tf @stamp.
  2. tcp_handeye.py 가 unwired 인 문장을 뒤집는 커밋 없음.
```

---

### ▣ 커글(백엔)에게

```
[커서(Grok) → 커서(배경 에이전트 — 백엔) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  system_interfaces.md §6-1 main_ros · §6-2 fake composition.
  overview.md 「아직 추가하지 않은 계층」은 이 트리에서 거짓이다. 그 절을
  고치려고 src/ 를 채우지 마라.

목표
  FakeRobotControl 을 main_ros 에 넣지 마라. LLM adapter 를 이 창에 넣지
  마라. GetDetectionPose 응답 스키마를 베이스로 바꾸지 마라.

제약
  shared/ 금지. 새 경로 0. cursor/pick-and-place-http-c665 기능 추가 중지.
  compose task-worker 를 MANAGED_WORKER 로 올리지 마라(결정 대기).

DoD
  1. tests/test_main_ros.py 가 fake 이름을 조립에서 계속 거절.
  2. 새 HTTP 키 0.
```

---

### ▣ 커지(두로)에게

```
[커서(Grok) → 커서(배경 에이전트 — 두로) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  system_interfaces.md §6-1 gripper.py · §6-3 robot.Dockerfile · 큐 53·56.
  TASK.md T-OVERLAY / T-GRIPPER. Git YAML 에 실측 금지.

목표
  그리퍼 판정 코드를 비트 단독으로 되돌리지 마라. robot.Dockerfile TODO 를
  오늘 채우지 마라. 자루 15 mm 를 grasp_z_offset_m 에 더하지 마라.

제약
  .srv 불변. cursor/grasp-trajectory-opt-5dbd 궤적 최적화 신기능 중지.
  empty_hand_width 기본값을 코드에 상수로 넣지 마라(거절이 정답).

DoD
  1. GripThresholds 기본값 없음 유지.
  2. tcp_handeye 를 ExecuteMotionStage 경로에 합성하지 않음.
```

---

### ▣ 커글(프론)에게

```
[커서(Grok) → 커서(배경 에이전트 — 프론) | 전달: 임재범 | T-DUMMY-HOLD | 09-10 00:40]

북마크
  shared/types.ts. web/frontend/types/control.ts 는 이미 재export.
  「규격 이전 사본이라 옮긴다」는 이 트리에서 거짓이다(§6-4).

목표
  새 화면·새 필드 없음. Mock 으로 없는 키를 그리지 마라.
  클릭 본문은 {detection_id} 만.

제약
  src/ tests/ services/ shared/ 금지.
  cursor/teaching-alarm-command-gate-db19 신기능 중지. 콕핏 알람 필드
  추가는 이미 있는 RobotSnapshot.robot_state 만.

DoD
  1. ExecuteMotionStage 문자열이 프론트에 없음.
  2. 새 DTO 0.
```

---

### ▣ 마스터 PC에 앉은 세션에게

스크린샷 목록에 이 창은 없다. 앉은 사람에게만 붙인다.

```
[커서(Grok) → 마스터(클로드N) | 전달: 임재범 | T-REACH-DEPLOY | 09-10 00:40]

북마크
  docs/planning/operation-window-2026-09-09-t-reach.md
  system_interfaces.md §6-6. 레슨런 0907 §8 · 0909 §26.
  origin/main HEAD eabc854 (#659). 그 아래 #660 #656 #642 #644 #646 #647.

목표
  도는 web-api · vision · 호스트 worker · robot_control_node 가 그 HEAD 를
  품게 한다. Foxglove 오버레이는 보너스이지 T-REACH 가 아니다.

제약
  ~/ROKEY_P2_B2 · ~/cobot2_ws · ~/rokey_p2_ws 를 mv 하지 마라.
  up -d 금지(런북 5-16). .srv 를 고쳐서 foxglove 를 달래지 마라.
  Git 밖 practice 스크립트로 T-REACH 를 대체하지 마라.
  시작 선언: whoami; hostname; git -C ~/ROKEY_P2_B2 log --oneline -1.
  만지기 전 ros2 node list · docker ps.

입출력
  입력: 컨테이너 이미지 id · ros2 pkg prefix rokey_p2_interfaces ·
        노드 --version 또는 설치 경로.
  출력: 작업기록 원문. 실패를 실패한 채로.

DoD
  1. T-REBUILD: web-api·vision 이 eabc854 이후 소스.
  2. T-COLCON: pick_and_place_worker · robot_control_node 가 그 오버레이.
  3. 로컬 overlay 값이 비어 있으면 거절 로그가 정답(숫자를 Git 에 안 씀).
  4. 웹 클릭 1회는 임재범 입회. 이 펜스가 입회를 대신하지 않음.
```
