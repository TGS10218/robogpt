# 1단계 — 웹 클릭 → 파지 계획 → 파지

티켓 문서. 시연 도달선(임재범 09-08 오후)은
[잡기 실습 계획](grasp-practice-plan-2026-09-08.md) §4 가 정본이고, 이 파일은
그 도달선의 **소프트웨어 사슬**만 적습니다. 숫자는 여기서 지어 넣지 않습니다.

구현 사슬은 [#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561) 로 `main` 에
들어갔습니다. [#558](https://github.com/jaebeom/ROKEY_P2_B2/pull/558) 원 브랜치는
**머지하지 않습니다.** 스키마 후속은
[#558 후속 계획](web-click-grasp-558-followup.md) 에 적혔고, **지금 할 일**은
[다음 계획](web-click-grasp-next.md) 입니다.

## 1. 목표

웹에 보이는 검출 상자를 클릭하면 서버가 파지 후보를 고르고, 팔이 다가가
집는다. 1단계는 **잡기만** 한다. `place_pose_mm` 는 YAML 에서 `null` 이고,
놓을 자리를 지어 넣는 것이 09-08 사고의 형태다.

시연 범위는 임재범 09-08 ⓑ (adapters 포함 모션). PLAN 만 하고 멈추지 않는다.

## 2. 사슬을 잇기 전 `main` (역사)

**그때는 안 됐다.** 조각은 있고 사슬이 없었다. 아래 표는 #561 이전의 공백이다.

| 있는 것 | 없던 것 |
| --- | --- |
| `PickAndPlaceUseCase` PLAN→…→PLACE | `create_app` / `main_ros` 에 안 묶임 |
| 프론트 `PickPlacePanel`, `httpPickAndPlace` | 라우트 없음 → 404, 기본 클라이언트가 호출 안 함 |
| `RosGraspPlanner` | 비전은 **최신 프레임**만 봄. `detection_id` 는 `sec.nanosec:index` 라 한 프레임만 지나도 조회 실패 |
| `FrameCache` 기본 8장 (~267 ms @ 30 Hz) | 클릭은 수백 ms. `DetectionRegistry.capacity` 90 과 안 맞음 |
| `MoveLine.srv` + 노드 서버, `GripperCommand` | 웹 평면이 `MoveLine` 을 부르면 ADR 0004 / `tests/test_pnp_domain.py` 위반 |
| `config/pick_and_place.yaml` | `speed_ratio` · `accel_ratio` · `grip_force_n` 이 `null` → 유스케이스 생성 거절 |
| `ROKEY_DETECTION_TTL_SECONDS` | 비면 레지스트리 없음 → 클릭 경로 거절 |

그래서 이 PR 은 **코드 사슬**을 잇는다. 실기에서 팔이 움직이려면 아래 3절의
로컬 오버레이와 워커 프로세스가 따로 있어야 한다. 숫자를 저장소에 넣지 않는다.

## 3. 이 PR 이 하는 일

- `POST /api/tasks/pick_and_place` `{detection_id}` — 서버가 `chosen_by=OPERATOR`.
  fake 조성은 라우트는 있고 **503**.
- 유스케이스를 web-api 에 둔다. 진행은 기존 `RuntimeStateStore` / WS.
  `place_pose_mm is None` 이면 LIFT 뒤 DONE (그리퍼는 닫힌 채).
- `RosMotionExecutor` 는 `/rokey/task/execute_motion_stage` 만 부른다.
  `src/rokey_p2/` 는 `MoveLine` 과 `/robot_control_node/move_line` 을 이름하지 않는다.
- 새 패키지 `rokey_p2_task`: TF 를 `header.stamp` 에 조회하고 단계 pose 를 만든 뒤
  **여기서만** `MoveLine` 을 부른다. **새 compose 서비스는 없다**
  (`KNOWN_ROS_SERVICES` / PHASE0). 호스트:
  `ros2 run rokey_p2_task pick_and_place_worker`
  web-api 이미지는 `ExecuteMotionStage.srv` 와 `config/pick_and_place.yaml` 을
  구워야 하므로 `docker/api.Dockerfile` 만 손댔다.
- 비전: id 에서 stamp 를 읽어 그 프레임의 depth 로 계획. 노드의
  `FrameCache` / `DetectionHistory` 만 90장. `FRAME_CACHE_SIZE` 기본 8 은 그대로
  (pose 단위 테스트가 span 을 Pinned).
- 프론트: `httpPickAndPlace`, `planOnServer`, 버튼 「잡기 시작」.
  후보 미리보기는 시작 막이가 아니다.

ADR 0004 결정 2 는 유스케이스를 task-worker 프로세스에 두라고 했다. 이 PR 은
진행 채널(`RuntimeSnapshot`)을 이미 웹이 들고 있어서 상태 머신을 web-api 에
두고, 좌표 변환과 `movel` 만 worker 에 둔다. compose `task-worker` 와
`MANAGED_WORKER` 변경은 후속이다. `MANAGED_WORKER` 는 여전히 `vision`.

## 4. 실기에서 아직 막히는 것 (저장소에 숫자를 넣지 않는다)

로컬 오버레이 또는 환경. 값이 없으면 **거절**이 정답이다.

- `ROKEY_DETECTION_TTL_SECONDS` — 클릭 창. 비면 레지스트리 없음.
- `speed_ratio` · `accel_ratio` · `grip_force_n` — YAML `null`. 유스케이스 생성 거절.
  채울 곳은 Git이 아니라 [`config/local/`](../../config/local/README.md)
  `pick_and_place.local.yaml` (로더가 그 파일이 있으면 그걸 읽는다).
- `workspace_bounds_mm` — 노드 쪽. `null` 이면 `move_line` 거절.
- 그리퍼 판정 여유 · `/onrobot/status` 벤더 패치.
- 이미지 재빌드 ([레슨런 0907](../lessons/0907.md) §8): 소스만 바꿔서는 돌고 있는
  web-api · frontend · vision 컨테이너가 안 바뀐다. web-api 는 새
  `ExecuteMotionStage.srv` 를 구워야 하고, vision 은 90장 캐시를 구워야 한다.
- colcon: `rokey_p2_interfaces` (`ExecuteMotionStage.srv`) + `rokey_p2_task` +
  vision 노드(90장 캐시). 호스트 worker:
  `ros2 run rokey_p2_task pick_and_place_worker`
- 성공 뒤 런타임은 **RUNNING** 으로 남는다(물체를 들고 있음). 다음 클릭은 409.
  정지 패널로 idle 이 된 뒤에 다시 고른다.

`MoveLine` 의 speed/accel 대역은 0.05~0.5 다. YAML 에 1.0 을 넣으면 유스케이스는
받아들이고 노드가 거절한다. 그 숫자는 여기서 정하지 않는다.

## 5. 검증

CI: `ruff`, architecture invariants, doc links, `pytest`, frontend `vitest`.
실기 파지는 티어 3 — 이 세션은 마스터 PC 가 아니라서 팔은 안 움직인다.

태스크 보드와 FE/BE 공유 계약은 [`TASK.md`](../../TASK.md) ·
[웹 실습 데이터 계약](../contracts/web-practice.md) ·
[`shared/web-practice.d.ts`](../../shared/web-practice.d.ts) 입니다. 이 파일은
사슬 감사만 유지합니다. 지금 할 일은
[다음 계획](web-click-grasp-next.md) 입니다. `#558` 시점의 머지 금지는
[#558 후속](web-click-grasp-558-followup.md) 기록입니다.
