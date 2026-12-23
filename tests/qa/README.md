# QA 세션 테스트

이 폴더는 QA 세션만 고칩니다. 백엔드의 `tests/test_*.py` 와 프론트의
`web/frontend/**/*.test.*` 는 각 구현 세션 범위입니다.

- 1단계 HTTP 정본: [`docs/contracts/web-practice.md`](../../docs/contracts/web-practice.md)
  §2. 행렬: [`http-pnp-matrix.md`](http-pnp-matrix.md) (T-QA-MATRIX)
- 하드웨어 없는 E2E 루프백: [`test_e2e_loopback.py`](test_e2e_loopback.py)
  (`bridge.schema.json` · `telemetry_stale` 503)
- T-SAFE 게이트 스모크(실기 없음): [`test_tsafe_smoke.py`](test_tsafe_smoke.py)
  `GET /api/robot` STANDBY · 2 Hz WS · estop 200 · stale 503
- `shared/types.ts` · `shared/openapi.yaml` · [`TASK.md`](../../TASK.md) 는
  세션 잠금 규격이다. OpenAPI `"200"` 과 types 의 `{label}` 유니온은
  1단계가 아니다. Pydantic `{label}` 은 `#564` 가 422 로 닫았다
- 인터페이스 인덱스 잠금: [`test_iface_contract.py`](test_iface_contract.py)
  (세 ROS 이름 · stamp `(0,0)` 명세 거절 · HTTP `pose` 422 · 프론트
  `execute_motion_stage` 금지). Foxglove WARN 0건은 마스터 로그가
  없으면 **미관측**
- 설계 구멍·미잠금 계약: [`test_iface_gaps.py`](test_iface_gaps.py)
  (클릭 창 둘 · 파지점 선택 · 픽=`GetGraspCandidates` · 클릭≠스냅샷 ·
  width 세 뜻 · 자루 15 mm · PRE_CLOSE≠stage · TF 60 s). 클릭 창 둘·장축
  PCA 는 인덱스 §5 미결 문항으로 적혀 있다
- E2E 파지 감사 F1–F7: [`test_audit_e2e_f17.py`](test_audit_e2e_f17.py)
  ([`docs/audit/e2e-grasp-0eb0ed7.md`](../../docs/audit/e2e-grasp-0eb0ed7.md)).
  미해소 결함은 `xfail(strict=True)`. 구현이 닫으면 XPASS → xfail 을 떼고
  정식 Pass. 현행 잠금: F1 `to_posx(..., (0, 180, 90))` 0.25° (`#722`),
  F2 라벨 스냅·중복/부재 거절 (`#722`, `snap_select_id` 는 `(id, why)`),
  F3 stamped `PosxHistory`·stamp 0 ExecuteMotionStage · TCP 매칭 1 s
  (`#723`, wall-clock Execute 나이가 아님). F4 실측 폭 게이트는 `#709`
  이후 현행. F5 preflight · F6 경로 J5 · F7 리프트 후 skip 은 xfail.
  쿼터니언·unstamped·frame mismatch·임의 필드 거절은 이미 있는 게이트다.
  `observe() is None` 은 `GripperCommand.srv` 에 status 가 없어서이다
- 동적 지지면·대체 게이트·상자 회피 Z: [`test_workspace_gate.py`](test_workspace_gate.py)
  · [`test_dynamic_support_plane.py`](test_dynamic_support_plane.py)
  · [`test_arc_trajectory.py`](test_arc_trajectory.py) (T-QA-MAX).
  09-10 스펀지 10 mm 를 관측 0 mm 가 대체하는지, 관측 50 mm 단이
  z≤45 mm 를 지지면 사유로 거절하는지, `WorkspaceBox` AST 가
  `min`/`max`/`clamp` 호출을 안 하는지. 계단 미관측 바인더와 상자 림
  아크 플래너가 없으면 그 두 건만 `xfail` — 구현을 QA 가 만들지 않는다
- 4포인트 3D 맵핑 E2E: [`test_scan_trajectory.py`](test_scan_trajectory.py)
  (T-QA-3DMAP). P1–P4 가 `WorkspaceBox` 안·Z_scan=테이블+350 mm·블렌드
  50 mm 가 직사각형 안에 남는지. 가상 상판+블록 둘 클러스터와
  `geometry:object_1/2`·접점 Z 는 `test_dynamic_support_plane.py`.
  $Z_{apex}=\max(Z_{box\_top}+0.050, Z_{pick}+0.050)$ 는
  `test_arc_trajectory.py`. AST 가드는 스캔 파일에서 다시 호출한다
- 실기 하드웨어·live API에 연결하지 않습니다
- 여기서 난 빨강은 구현 세션이 고칩니다. QA가 `src/` 나 `web/` 을 패치하지 않습니다
- RoboGPT 2.0 계약: [`test_robogpt_agent.py`](test_robogpt_agent.py) ·
  [`test_robogpt_notifications.py`](test_robogpt_notifications.py) ·
  [`test_robogpt_log_contract.py`](test_robogpt_log_contract.py) ·
  [`test_robogpt_snapshot.py`](test_robogpt_snapshot.py) (T-ROBOGPT-QA-FINAL).
  현행 경로는 `POST /api/dialog/turns` · `wakeWord.ts` · CSS
  `data-notice=tier1` · 오버레이 박스다. `/api/chat/agent` 와
  `GET /api/snapshots` 는 규격에 없으므로 404·부재를 잠근다. Mock OpenAI 는
  `draft_from_tool_body` 만. 외부 OpenAI HTTPS 는 `conftest` 가 차단한다.

마스터 PC에서 게이트 스모크(로봇 전원 무관, TestClient):

```bash
pytest tests/qa/test_tsafe_smoke.py
```
