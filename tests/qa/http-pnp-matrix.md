# T-QA-MATRIX — 1단계 HTTP 본문 행렬

기록 시각: 2026-09-08. 기준 트리: `origin/main` `12648ef`
(`#563` 머지. **`#564` `562292a` 이후** — 운영자 클릭 본문은 `detection_id` 만).

1단계 HTTP 정본은 [`docs/contracts/web-practice.md`](../../docs/contracts/web-practice.md)
§2 이다. 이 파일은 그 절의 네 `code` 와 202/422/401 본문이 **지금 main 에
어디 있는지**만 적는다. 팔이 집혔다는 주장은 없다.

`#556` 의 성공 200 은 1단계 계약이 아니다. OpenAPI 는 아직 `"200"` 이다.
`{label}` 단독은 **`#564` 가 Pydantic 에서 거절**한다. `shared/types.ts` 유니온에
남은 `{label}` 은 T-SHARED-ALIGN 이고, 런타임 계약으로 승격하지 않는다.

## 1. 네 `code` + 202/422/401

거절 본문(P&P 핸들러): `{ "ok": false, "code": <열거>, "message": <string> }`.

| 항목 | 1단계 계약 | main 런타임 `12648ef` (`562292a` 이후) | `tests/` (구현 세션) | 이 폴더 |
| --- | --- | --- | --- | --- |
| `pnp_unwired` | 503, 위 본문 | 있음. [`pick_and_place_http.py`](../../src/rokey_p2/api/pick_and_place_http.py) `:22` `:55` | 있음. `test_unwired_composition_is_503_not_404` · `test_pick_and_place_route_exists_and_stays_unwired_in_the_default_app` | [`test_http_pnp_matrix.py`](test_http_pnp_matrix.py) |
| `detection_unknown` | 404 | 있음. [`detection_registry.py`](../../src/rokey_p2/application/detection_registry.py) `:46` → HTTP `:42` | 있음. `test_an_unknown_id_is_404` (본문 `code` 까지) | 같음 |
| `detection_expired` | 409 | 있음. 같은 파일 `:50` → HTTP `:40` | 있음. `test_an_expired_id_is_409` | 같음 |
| `pnp_busy` | 409. message 둘: `runtime is not idle` / `a pick and place request is already in flight` | 있음. HTTP `:68-76` | 있음. 런타임 비-idle · `inflight=True` 각각. **잡기만 성공 뒤 RUNNING 재클릭은 HTTP 테스트 없음** — 유스케이스만 `test_runtime_state_progress_writes_task_id_step_and_message` (`status=running`, `message=done`) | 시나리오: idle 아님. **inflight 이면서 idle**: `test_inflight_click_is_pnp_busy_with_the_other_message` |
| 202 `{task_id}` | `ok` 없음. `pick_and_place:` + hex | 있음. HTTP `:97` · [`app.py`](../../src/rokey_p2/api/app.py) `:269-271` | 있음. 상태 202 · `task_id` 접두어. **`ok` 부재는 미검사** | `ok` 부재까지 |
| 401 | `{ok:false, auth, message}`, **`code` 없음** | 있음. [`app.py`](../../src/rokey_p2/api/app.py) `:142-144` | 경로 401은 있음(`test_pick_and_place_route_exists_…`). **본문 `auth`/`ok`/`code` 부재는 P&P 에서 미검사** (다른 라우트는 `auth==required` 만) | 본문 모양 |
| 422 | FastAPI `detail` 배열. P&P `code` 열거 **아님**. `label` 단독·extra 키·빈 `detection_id` | 있음. [`pick_and_place.py`](../../src/rokey_p2/schemas/pick_and_place.py) `:21` `detection_id` 만 (`extra` 금지) | 있음. `test_label_only_body_is_422_not_404` · `chosen_by`·좌표 422. **`detail` 키는 미검사** | `detail` 있고 `code` 없음. `test_label_only_is_422` |

`shared/openapi.yaml:190` 은 성공을 **"200"** 으로 적는다. 런타임은 202 이다.
`shared/types.ts:153` 은 아직 `{label}` 유니온이다.
`tests/test_shared_http_contract.py` 는 그 `label` 을 **요구**한다. 셋 다
런타임과 갈린다 — T-SHARED-ALIGN. `#564` 가 닫은 것은 Pydantic 쪽이다.

## 2. `label` 단독 → 422 (`#564` 가 닫음)

1단계 계약(web-practice §2-2): 요청 필드는 `detection_id` **뿐**. `label` 을
보내면 **422**.

`562292a` (`#564`) 이후 지금 main:

1. [`PickAndPlaceRequest`](../../src/rokey_p2/schemas/pick_and_place.py) `:21` 은
   `detection_id` 만 있다. `label` 필드는 없다. extra 키는 거절.
2. `{ "label": "hammer" }` 는 스키마에서 `ValidationError` → HTTP **422**
   `detail`. 레지스트리 `resolve("")` 까지 가지 않는다.
3. 옛 관측(스키마 통과 후 404 `detection_unknown`)은 **회귀로 다시 요구하지
   않는다.**

QA 고정: `test_label_only_is_422`. 백엔드에도
`test_label_only_body_is_422_not_404` 가 있다.

## 3. 시나리오 (소프트웨어. 실기 아님)

계약 순서(web-practice §4-2 · §8 · TASK `T-REACH`/`T-STOP` 과 같음):

1. 운영자 클릭 → `POST /api/tasks/pick_and_place` `{detection_id}` → **202**
   `{task_id}`.
2. 진행은 HTTP가 아니라 런타임 스냅샷. 1단계 잡기만 성공이면 `step=4`
   `message=lift` 를 지나 `step=8` `message=done`, **`status=running` 유지**.
3. 같은 창에서 다시 클릭 → **409 `pnp_busy`** (`runtime is not idle`).
4. `POST /api/runtime/stop` → 관측 `status=idle`. stop 의 200 만으로 섰다고
   말하지 않는다(ADR 0005).

`tests/` 에 이 네 칸을 **한 HTTP 흐름으로** 잇는 테스트는 없다. 유스케이스
스텁이 lift→done 을 런타임에 기록하고, 재클릭·stop·idle 을 HTTP 로 잇는
검사가 [`test_http_pnp_matrix.py`](test_http_pnp_matrix.py) 에 있다.
스텁이 모션 어댑터를 부르지 않으므로 **집힘을 증명하지 않는다.**
