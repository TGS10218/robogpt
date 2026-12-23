# 데이터 계약 — 웹 실습 1단계 (클릭 → 계획 → 잡기)

FE 와 BE 가 **같은 글**을 보고 구현합니다. 필드명·타입·널·에러 코드가
이 파일에 없으면 그 필드는 계약이 아닙니다.

구현 출처는 커밋이 아니라 **지금 트리의 스키마 파일**입니다. 어긋나면
**결함**이고, 코드를 이 문서 §2 에 맞춥니다. 숫자를 여기서 짓지 않습니다.

[`shared/types.ts`](../../shared/types.ts) 나 화면 로컬 타입이 이 문서와 갈리면
**이 문서가 이깁니다.** [`shared/web-practice.d.ts`](../../shared/web-practice.d.ts)
는 옮김이지 정본이 아닙니다. OpenAPI 옮김은
[`shared/openapi.yaml`](../../shared/openapi.yaml) 입니다.

OPERATOR 요청 DTO 는 [#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564)
(Pydantic) 와 [#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568)
(`types.ts` · OpenAPI 성공 `"202"`) 로 `detection_id` 를 받고, 선택
`motion_profile` (`safe` 기본) 을 받습니다.
`{label}` 단독은 422 입니다. 다음 일은
[다음 계획](../planning/web-click-grasp-next.md) 입니다.

| 층 | 정본 파일 |
| --- | --- |
| HTTP 요청/202 | [`src/rokey_p2/schemas/pick_and_place.py`](../../src/rokey_p2/schemas/pick_and_place.py) |
| HTTP 시작 거절 | [`src/rokey_p2/api/pick_and_place_http.py`](../../src/rokey_p2/api/pick_and_place_http.py) |
| 인증 | [`src/rokey_p2/api/auth.py`](../../src/rokey_p2/api/auth.py) |
| WS 봉투 | [`src/rokey_p2/api/telemetry.py`](../../src/rokey_p2/api/telemetry.py) |
| 런타임 스냅샷 | [`src/rokey_p2/application/runtime_state.py`](../../src/rokey_p2/application/runtime_state.py) |
| 로봇 스냅샷 | [`src/rokey_p2/domain/robot.py`](../../src/rokey_p2/domain/robot.py) |
| 검출 HTTP/ROS 거울 | [`src/rokey_p2/schemas/robot.py`](../../src/rokey_p2/schemas/robot.py) · [`ros2/rokey_p2_interfaces/msg/Detection.msg`](../../ros2/rokey_p2_interfaces/msg/Detection.msg) |
| 스텝 번호 | [`src/rokey_p2/domain/pick_and_place.py`](../../src/rokey_p2/domain/pick_and_place.py) `STEP_ORDER` |
| 프론트 호출 | [`web/frontend/lib/pickPlace.ts`](../../web/frontend/lib/pickPlace.ts) |
| 와이어 타입 (옮김) | [`shared/web-practice.d.ts`](../../shared/web-practice.d.ts) |
| 파지 관측 · 대화 턴 | [`shared/types.ts`](../../shared/types.ts) `GraspObservation` · `DialogTurnRequest` |
| 세 층 인덱스 (HTTP·ROS·Foxglove) | [`docs/architecture/system_interfaces.md`](../architecture/system_interfaces.md) |
| 태스크 보드 | [`TASK.md`](../../TASK.md) |

태스크 분할·소프트웨어 사슬 감사는
[`docs/planning/web-click-grasp-step1.md`](../planning/web-click-grasp-step1.md) 와
[`TASK.md`](../../TASK.md) 입니다. ADR 실행 모델은
[ADR 0004](../adr/0004-pick-and-place-execution-model.md) 입니다.

## 0. 범위

**1단계가 공유하는 것.** 운영자 클릭으로 집을 때 FE 가 보내고 받는 HTTP,
같은 세션의 WS 관측, 그 관측의 `detection_id`.

**1단계가 공유하지 않는 것.** 좌표, `chosen_by`, 파지 pose, `MoveLine` 목표.
FE 는 이것들을 **표현할 수 있는 필드가 없습니다.** 있으면 422 입니다.

**이 경로의 DB.** 운영자 클릭은 `review_queue` 에 행을 만들지 않습니다
(`chosen_by=OPERATOR`, `ParkWithoutQueue` 는 AUTOMATIC 소진·주차 전용).
아래 §7.

## 1. 식별자

### 1-1. `detection_id`

| | |
| --- | --- |
| JSON 타입 | string |
| 널 | **불가**. HTTP 요청에서 빈 문자열도 불가(`min_length=1`) |
| 길이 | 1..128 |
| 형식 | `{sec}.{nanosec:09d}:{index}` — 한 프레임 안의 행 주소. 물체 추적 ID 가 아님 |
| 예 | `17.000000005:0` |
| 시계 | 헤더 stamp. 레지스트리 나이는 **web-api 프로세스 시계**(프레임 도착 시각) |

같은 물체가 다음 프레임에서 다른 id 를 가집니다. 만료된 id 를 가까운 검출로
바꾸지 않습니다.

### 1-2. `task_id`

| | |
| --- | --- |
| JSON 타입 | string |
| 널 | 202 본문에서 **불가** |
| 길이 | 1..128 |
| 형식 | `pick_and_place:` + `uuid.uuid4().hex` (32 자리 소문자 hex) |
| 상관 | `RuntimeSnapshot.task_id` 와 같게 맞춥니다. 프론트 진행 UI 는 이 접두어로 P&P 를 가립니다 |

## 2. HTTP — `POST /api/tasks/pick_and_place`

브라우저 경로는 `/api/tasks/pick_and_place` 입니다. Next 는
[`web/frontend/next.config.js`](../../web/frontend/next.config.js) 에서
`/api/:path*` 를 `http://host.docker.internal:8000/api/:path*` 로 다시 씁니다.
페이지 `pages/api` 프록시는 없습니다.

### 2-1. 인증

| | |
| --- | --- |
| 게이트 | `operator_only` |
| 헤더 이름 | `X-Operator-Token` |
| 헤더 값 | string. 비교는 `hmac.compare_digest`. URL 에 넣지 않음 |

인증 실패 본문은 P&P 거절 본문과 **다릅니다.** `code` 필드가 없습니다.

| HTTP | `ok` | `auth` | `message` | `code` |
| ---: | --- | --- | --- | --- |
| 401 | `false` | `"required"` | `"a valid operator token is required"` | **없음** |
| 503 | `false` | `"unconfigured"` | `"operator authentication is enabled but no token is configured"` | **없음** |

인증이 꺼져 있으면(`enabled=false`) 헤더 없이 통과합니다. 배포에서는 켜집니다.

### 2-2. 요청 DTO — `PickAndPlaceRequest`

JSON object. **unknown key 금지** (`extra=forbid`). 비유한 float 금지.

| 필드 | JSON 타입 | 널 | 제약 | 비고 |
| --- | --- | --- | --- | --- |
| `detection_id` | string | 불가 | 1..128 | §1-1. 필수 |
| `motion_profile` | string | 가능(생략) | `safe` \| `fly_in` | 생략 = `safe` (SAFE_STEP). `fly_in` = CONTINUOUS_FLY_IN. 좌표가 아니다 |

`safe` 는 APPROACH 정지 → PRE_CLOSE → DESCEND(`grasp_z_offset_m=0.0`) → GRIP.
`fly_in` 은 PRE_CLOSE 를 APPROACH 비행과 겹친다. DESCEND 는 둘 다 끝난 뒤이고
여전히 0.0 mm 안착. `MoveLine.srv` 에 blend radius 를 보태지 않는다.
대화(label) 경로는 항상 `safe`. YAML `fly_in_mode` / `ROKEY_FLY_IN` 은 HTTP
필드가 아니다.

**없는 필드(보내면 422).** `chosen_by`, `position_m`, `pose`, `label`,
`speed_ratio`, `command_id`, 좌표 일체. `chosen_by=OPERATOR` 는 이 라우트에
들어왔다는 **경로의 성질**이고 서버가 찍습니다. 클라이언트가 선언하지 않습니다.

본문 없음 · `detection_id` 누락 · 빈 문자열 · `motion_profile` 이 열거 밖 → 422.

### 2-3. 성공 202 — `PickAndPlaceAccepted`

| 필드 | JSON 타입 | 널 | 제약 |
| --- | --- | --- | --- |
| `task_id` | string | 불가 | 1..128, §1-2 |

**`ok` 필드는 없습니다.** 성공은 HTTP 상태 202 로만 읽습니다. 팔이 집혔다는
뜻이 아닙니다. 집은 것은 WS `runtime` 으로만 봅니다.

### 2-4. 거절 — 공통 본문

P&P 핸들러가 만든 거절:

```
{ "ok": false, "code": <string>, "message": <string> }
```

| 필드 | JSON 타입 | 널 |
| --- | --- | --- |
| `ok` | boolean | 불가, 항상 `false` |
| `code` | string | 불가, 아래 열거만 |
| `message` | string | 불가. 운영자 번역 대상이지 기계 분기가 아님. 분기는 `code` |

### 2-5. 에러 코드 열거

| `code` | HTTP | 언제 | 재시도 |
| --- | ---: | --- | --- |
| `pnp_unwired` | 503 | `use_case` 또는 `registry` 가 없음. fake 조성의 정직한 503. TTL 미설정·YAML 미완·`.srv` 로드 실패도 이 길로 남을 수 있음 | 배포·오버레이를 고친 뒤 |
| `detection_unknown` | 404 | 창 안의 어떤 프레임도 그 id 를 모른 적 없음 | id 를 다시 찍음. **다른 검출로 치환 금지** |
| `detection_expired` | 409 | 그 id 는 있었으나 TTL 창을 지남 | 화면의 **지금** 상자를 다시 클릭 |
| `pnp_busy` | 409 | `RuntimeSnapshot.status != idle` **또는** 이 바인딩에 이미 in-flight 태스크 | 정지 후 `idle` 관측. 1단계 성공 뒤에도 RUNNING 이라 같은 코드 |

같은 HTTP 409 에 코드가 둘입니다. FE 는 HTTP 만으로 만료와 바쁨을 가르지 말고
`code` 를 읽습니다.

`pnp_busy` 의 `message` 두 값(관측용, 분기 금지):

- `"runtime is not idle"`
- `"a pick and place request is already in flight"`

### 2-6. 422 본문 (스키마 위반)

FastAPI `RequestValidationError` **기본값**. 이 저장소가 감싸지 않습니다.
P&P `code` 열거에 **없습니다.**

관측된 계약은 **HTTP 422** 뿐입니다. 본문 예(FastAPI 기본, 필드 고정 아님):

| 필드 | JSON 타입 | 널 | 뜻 |
| --- | --- | --- | --- |
| `detail` | array | 불가 | 항목마다 `type`, `loc`, `msg`, `input` |

FE 는 `body.detail` 을 문자열로 보여 줍니다
([`web/frontend/lib/api.ts`](../../web/frontend/lib/api.ts)). `code` 로 분기하지
않습니다.

### 2-7. 시작 이후의 실패

202 를 낸 뒤 유스케이스가 게이트·PLAN·모션에서 실패하면 **그 HTTP 응답을
고치지 않습니다.** 이미 보낸 202 는 철회되지 않습니다. 실패는
`RuntimeSnapshot.status=failed` 와 `message` 로만 갑니다. FE 는 WS 를 구독해야
합니다.

게이트 거절 문구(런타임 `message`, HTTP `code` 아님):

| `message` (string, 널 불가) |
| --- |
| `runtime is not idle` |
| `robot telemetry is stale` |
| `robot is not connected` |
| `robot is already moving` |
| `servo is not on (get_robot_state != STANDBY)` |

서보 온 판정은 `RobotSnapshot.robot_state == 1` (`STATE_STANDBY`). `null` 은
서보 온이 아닙니다.

## 3. HTTP — 실습이 같이 쓰는 인접 라우트

클릭 한 번이 이 둘 없이 끝나지 않습니다.

### 3-1. `GET /api/runtime`

| | |
| --- | --- |
| 인증 | view (`X-View-Token` 또는 `X-Operator-Token`) |
| 본문 | `RuntimeSnapshot` §4-1 |

### 3-2. `POST /api/runtime/stop`

잡기만 성공 뒤 런타임은 **RUNNING** 입니다. 다음 클릭을 열려면 이 라우트가
필요합니다.

| | |
| --- | --- |
| 인증 | operator, `X-Operator-Token` |
| 요청 본문 | **없음** |

응답 본문:

| 필드 | JSON 타입 | 널 | 값 |
| --- | --- | --- | --- |
| `ok` | boolean | 불가 | `true` 는 `stopped` 또는 `already_idle` 뿐 |
| `code` | string | 불가 | 아래 열거 |
| `message` | string | 불가 | |
| `worker_stopped` | boolean | 불가 | |
| `task_id` | string \| null | 가능 | |
| `step` | number \| null | 가능 | integer ≥ 0 또는 JSON null |

| `code` | HTTP | `ok` |
| --- | ---: | --- |
| `stopped` | 200 | true |
| `already_idle` | 200 | true |
| `emergency_stop_failed` | 503 | false |
| `unmanaged_worker` | 409 | false |
| `worker_stop_failed` | 503 | false |
| `stop_timeout` | 503 | false |

**200 은 「팔이 섰다」가 아닙니다.** 화면은 관측이 idle 로 바뀐 뒤에만 완료로
읽습니다(ADR 0005).

### 3-3. 웹소켓 `GET /api/ws/telemetry` (업그레이드)

| | |
| --- | --- |
| 경로 | `/api/ws/telemetry` |
| 브라우저 헤더 | WebSocket 은 `X-View-Token` 을 못 보냄 |
| 첫 프레임 | 헤더 인증 실패 시, accept 뒤 JSON `{"type":"auth","view_token":...}` 또는 `operator_token`. 침묵·잘못된 토큰 → close **1008** |
| 쿼리 티켓 | **금지** |
| 푸시 | `TelemetryMessage` §4. `revision` 은 증가만. 클라이언트는 역행 drop |

### 3-4. `POST /api/dialog/turns` (텍스트 대화. 팔이 아님)

사다리 2단계 입력. **이 HTTP 200 본문이 집힘 결과가 아니다.** 클릭 경로는
여전히 §2 (`detection_id` 필수, `motion_profile` 생략 시 `safe`). `main_ros` 는 키워드 추출기 + `pick` allowlist 를
넣고, 정책이 `accepted` 이고 object 슬롯이 있으면 **같은** P&P 유스케이스에
label 로 적재한다. 새 HTTP 경로는 없다. fake `main` 은 계속 503
`dialog_unwired`.

| | |
| --- | --- |
| 인증 | operator, `X-Operator-Token` |
| 성공 | **200** `DialogTurnResponse` |
| 요청 | `{ "text": <string> }` 만. `additionalProperties: false` |
| 금지 키 | `detection_id`, `chosen_by`, `label`, 좌표, `audio` |

`text` 는 1..2000자. 공백만이면 422.

성공 본문:

| 필드 | JSON 타입 | 널 |
| --- | --- | --- |
| `turn_id` | string | 불가 |
| `transcript_id` | string | 불가 |
| `text` | string | 불가. 접수된 텍스트. 실패를 빈 칸으로 지우지 않음 |
| `intent_status` | string | 불가. `accepted` \| `needs_review` |
| `action` | string | 불가 |
| `slots` | array `{name,value}` | 불가. 빈 배열 가능 |
| `reasons` | string[] | 불가 |
| `confidence` | number | 불가. 0..1 |
| `review_item_id` | string \| null | 가능 |

`VoiceIntentPolicy.allowed_actions` 기본값이 빈 집합이면 `intent_status` 는
`needs_review` 가 정답이다. 프론트는 `accepted` 여도 이 응답으로
`pick_and_place` 를 자동 호출하지 않는다.

거절: 401 인증, 422 스키마, 503 `code=dialog_unwired` (유스케이스 미연결).
오디오·TTS 는 이 계약에 없다.

## 4. WS · JSON 관측 DTO

푸시 주기 기본은 0.5 s 입니다(조성 인자). 검출 토픽 30 Hz 가 아닙니다.

### 4-1. `RuntimeSnapshot`

| 필드 | JSON 타입 | 널 | 제약 | 뜻 |
| --- | --- | --- | --- | --- |
| `status` | string | 불가 | `idle` \| `running` \| `stopping` \| `failed` | |
| `task_id` | string \| null | 가능 | 1..128 또는 JSON null | P&P 는 §1-2 형식 |
| `step` | number \| null | 가능 | integer ≥ 0 또는 JSON null | `STEP_ORDER` **인덱스**. 아래 표 |
| `message` | string | 불가 | 0..1000 | 진행 중에는 스텝 **영문 값**(예 `"lift"`). 실패 시 게이트/원인 문구 |
| `revision` | number | 불가 | integer ≥ 0 | 스냅샷 세대 |

`status=failed` 로 바꿀 때 `task_id` 와 `step` 은 **직전 값을 유지**합니다
(`mark_failed` 가 `_transition`).

성공(DONE): `_report(DONE)` 뒤 `finished` 가 `status=idle`, `step=9`(`done`),
`message="done"` 을 남깁니다(#704, 09-10). 잡기만(`place_pose_mm` null)이면 LIFT 뒤 바로
DONE 이고 물체는 든 채입니다. 놓기가 설정되면 TRANSFER → RELEASE → RETRACT → (HOME) 뒤 DONE.

### 4-2. `RuntimeSnapshot.step` ↔ 스텝 이름

`STEP_ORDER` 인덱스입니다. FE
[`PickPlaceProgress`](../../web/frontend/components/PickPlaceProgress.tsx) 와
같아야 합니다.

| `step` | `message` (진행 중) | 1단계에서 실행되는가 |
| ---: | --- | --- |
| 0 | `plan` | 예 |
| 1 | `approach` | 예 (`pre_grasp`) |
| 2 | `descend` | 예 (`grasp`) |
| 3 | `grip` | 예 |
| 4 | `lift` | 예 |
| 5 | `transfer` | **아니오** (`place_pose_mm` null 이면 LIFT 뒤 DONE) |
| 6 | `release` | 아니오 |
| 7 | `retract` | 그립 실패 후퇴와, 놓기 뒤 물러남. 성공 잡기만 경로에는 없음 |
| 8 | `home` | 아니오. `home_after_place: true` 일 때 RETRACT 뒤 allowlist `home` 을 보내고 STANDBY 를 기다림 |
| 9 | `done` | 예. 보고 뒤 `finished` 가 `status=idle` 로 내림(#704) |

`needs_review` · `failed` 는 이 배열에 **없습니다.** 주차는
`status=idle`, `message` 가 `needs_review:` 로 시작. 실패는 `status=failed`.

프론트가 `message === STEPS[step][0]` 일 때만 그 칸을 현재 단계로 그립니다.
추측으로 칸을 채우지 않습니다.

### 4-3. `RobotSnapshot` (JSON)

| 필드 | JSON 타입 | 널 | 제약 |
| --- | --- | --- | --- |
| `link` | string | 불가 | `disconnected` \| `connected` \| `stale` \| `error` |
| `motion` | string | 불가 | `unknown` \| `idle` \| `moving` \| `stopped` |
| `robot_state` | number \| null | 가능 | integer 0..15, 또는 JSON null(미관측) |
| `tcp_mm_deg` | number[6] \| null | 가능 | mm·deg. 마지막 명령이 아님 |
| `joints_deg` | number[6] \| null | 가능 | |
| `observed_at` | string \| null | 가능 | ISO-8601. JSON 직렬화된 datetime |
| `revision` | number | 불가 | integer ≥ 0 |
| `detail` | string | 불가 | 0..1000 |

시작 게이트: `link === "connected"` 이고 `motion !== "moving"`.
`stale` 은 연결이 아닙니다.

### 4-4. `TelemetryMessage`

| 필드 | JSON 타입 | 널 | 제약 |
| --- | --- | --- | --- |
| `revision` | number | 불가 | integer ≥ 1, 증가만 |
| `runtime` | object | **불가** | §4-1 |
| `robot` | object | **불가** | §4-3 |
| `detections` | object \| null | 가능 | JSON null = 아직 한 번도 관측 없음. 빈 배열은 「모델이 0개」 |
| `grasp` | object \| null | 가능 | **키 부재와 JSON null 은 둘 다 `absent`.** 구 서버와 호환. `empty`/`ready` 는 객체 §4-5 |

프론트 타입 [`TelemetryPayload`](../../web/frontend/lib/telemetry.ts) 는
`runtime`/`robot` 을 optional 로 두었습니다. **와이어는 둘 다 항상 있습니다.**
FE 는 부재를 UI 상태로 쓰지, 계약의 기본값으로 쓰지 않습니다.
`grasp` 키를 파서가 버리면 파지 결과 칸이 영원히 빈 칸이다.

키 부재와 JSON `null` 은 `absent` 이다. **객체인데 §4-5 가 아니면** 파서는
봉투 전체를 거절한다 (`parseTelemetryPayload` → `null`). `detections` 와
같다. 훅은 그 프레임을 적용하지 않고 **직전 스냅샷을 유지**한다. grasp 키만
빼고 `runtime` 을 적용하지 않는다 — 칸이 `absent` 로 보이고 `revision` 이
소비된다.

### 4-5. `GraspObservation`

좌표·pose·posx 없다. `width_m` 은 RG2 필요 개구폭(m)이지 Detection 박스 폭이
아니다.

| 필드 | JSON 타입 | 널 | 제약 |
| --- | --- | --- | --- |
| `status` | string | 불가 | `absent` \| `empty` \| `ready` |
| `attempt` | number | 불가 | integer ≥ 0. `absent` 이면 0 |
| `attempt_budget` | number | 불가 | integer ≥ 0 |
| `force_n` | number \| null | 가능 | 유스케이스 미연결이면 JSON null |
| `last_error_code` | string | 불가 | 없으면 `""`. FE 분기는 이 코드 |
| `last_error_message` | string | 불가 | 사람이 읽는 문장. 분기 금지. `no_feasible_candidate` 이고 비전이 거절하면 `GetGraspCandidates.message`(depth 품질, 프레임 만료)를 그대로 담는다. 노드는 후보를 줬는데 폭·stamp 게이트가 전부 걷어내면 그 게이트가 몇 개를 거절했는지 적는다 — 노드 문장을 되풀이하지 않는다. 화면은 이 코드에서만 그 문장을 보여 한국어 코드 카피로 덮지 않는다 |
| `chosen` | object \| null | 가능 | `ready` 가 아니면 JSON null |

`chosen` (`GraspChosen`):

| 필드 | JSON 타입 | 널 |
| --- | --- | --- |
| `detection_id` | string | 불가 |
| `label` | string | 불가. 시작 본문에 복사 금지 |
| `strategy` | string | 불가 |
| `width_m` | number | 불가. ≥ 0, 미터 |
| `quality` | number | 불가. 0..1 |
| `semantic_part` | string | 불가. 빈 문자열이면 화면은 행을 숨김 |

`absent` = 아직 PLAN 전. `empty` = PLAN 했고 후보 0. `ready` = 이번 시도
후보. 「안 물어봤다」와 「못 잡는다」를 한 칸에 두지 않는다.

`last_error_code` 닫힌 집합 (빈 문자열 = 오류 없음). **새 HTTP 경로가
아닙니다.** FE 는 message 가 아니라 이 코드로 가릅니다. 여기 없는 코드는
코드 문자열을 그대로 보여 주고 집힘으로 읽지 않습니다.

| 코드 | 언제 |
| --- | --- |
| `no_feasible_candidate` | PLAN, 후보 0. 비전이 거절하면 `last_error_message` 가 서비스 `message`. 폭·stamp 게이트가 전부 걷어내면 게이트 문장 |
| `missing_detection_id` | 후보에 id 없음 |
| `attempt_budget_exhausted` | 시도 예산 소진 |
| `empty_gripper_after_lift` | LIFT 뒤 그리퍼가 안 쥐고 있음 |
| `width_mismatch` | 공차가 **설정된** 뒤에 계획 폭과 관측 폭이 다름. 공차 없음(`width_matches` JSON 없음 / 도메인 `None`)은 이 코드가 **아님** |
| `verify_stale` | LIFT 뒤 관측이 오래됐거나 Time(0) TF 조회가 필요 |

LIFT 뒤 검증 포트는 §5-5. 장면 DTO·open-vocab 코드는 이 표에 없습니다.


### 4-6. `TelemetryDetections` / `TelemetryDetection`

배열 헤더:

| 필드 | JSON 타입 | 널 | 제약 |
| --- | --- | --- | --- |
| `header.stamp.sec` | number | 불가 | integer ≥ 0 |
| `header.stamp.nanosec` | number | 불가 | integer 0..999999999 |
| `header.frame_id` | string | 불가 | 0..256 |
| `source_model` | string | 불가 | 1..128 |
| `model_version` | string | 불가 | 1..128 |
| `detections` | array | 불가 | 원소의 `detection_id` 는 배열 안 유일 |

원소:

| 필드 | JSON 타입 | 널 | 제약 |
| --- | --- | --- | --- |
| `detection_id` | string | 불가 | 1..128, §1-1 |
| `label` | string | 불가 | 1..128 |
| `confidence` | number | 불가 | 0.0..1.0 finite |
| `x` | number | 불가 | 0.0..1.0, 박스 좌상단 정규화 |
| `y` | number | 불가 | 0.0..1.0 |
| `width` | number | 불가 | (0.0, 1.0] |
| `height` | number | 불가 | (0.0, 1.0] |
| `has_position` | boolean | 불가 | |
| `position` | object \| (생략) | `has_position=false` 이면 **키 자체가 없음**. `true` 이면 `{x,y,z}` number 세 개, 카메라 프레임 m | 추측 좌표 금지 |

ROS `Detection.position` 은 항상 있지만 `has_position=false` 이면 무효입니다.
WS 는 그 무효값을 보내지 않습니다.

## 5. 내부 ROS 계약 (FE 가 부르지 않음)

웹 평면이 이 이름을 적거나 호출하면 ADR 0004 / `tests/test_pnp_domain.py`
위반입니다. BE worker 와 비전 노드의 경계입니다.

### 5-1. `GetGraspCandidates`

서비스 요청:

| 필드 | 타입 | 널 | 비고 |
| --- | --- | --- | --- |
| `detection_id` | string | 빈 문자열이면 `label` 폴백 | 0 또는 2+ 라벨 매치는 `success=false` |
| `label` | string | 빈 문자열 가능 | |
| `max_age_ms` | float32 | 불가 | YAML `max_age_ms`. 클릭 창이 더 크면 로더가 넓힘 |
| `max_candidates` | uint8 | 불가 | 0 이면 서버 기본 |

응답:

| 필드 | 타입 | 널 |
| --- | --- | --- |
| `success` | bool | 불가 |
| `message` | string | 불가 |
| `candidates` | `GraspCandidate[]` | 불가, quality 내림차순 |
| `trace` | string | 불가 |

`GraspCandidate` (메시지):

| 필드 | 타입 | 널 | 비고 |
| --- | --- | --- | --- |
| `header.stamp` | time | 불가 | `(0,0)` 이면 TF 조회 **전** 거절 |
| `header.frame_id` | string | 불가 | 기본 카메라 프레임 |
| `detection_id` | string | 빈 문자열 가능 | |
| `label` | string | 빈 문자열 가능 | |
| `pose` | Pose | 불가 | quaternion. posx/ZYZ 아님 |
| `width` | float32 | 불가 | **미터**, RG2 개방. 박스 정규화 폭 아님 |
| `quality` | float32 | 불가 | |
| `strategy` | string | 불가 | v1 `"geometry-1d-pca-rg2"` |
| `semantic_part` | string | 불가 | |

도메인 `GraspCandidate.width_m` 과 그리퍼 `GripperCommand.width_m` 은 같은
이름·같은 단위(m)이지만 **역할이 다릅니다** — 후보는 「필요한 개방」,
명령은 「시킬 개방」. 정규화 박스 `Detection.width` 와 혼동하지 않습니다.

### 5-2. `/rokey/task/execute_motion_stage` — `ExecuteMotionStage.srv`

web-api 의 `RosMotionExecutor` 가 부르는 **유일한** 모션 이름입니다.

요청:

| 필드 | 타입 | 널 | 비고 |
| --- | --- | --- | --- |
| `command_id` | string | 불가 | `{task_id}:{attempt}:{stage}` |
| `stage` | string | 불가 | `pre_grasp` \| `grasp` \| `lift` \| `place_above` \| `place` \| `retract` |
| `frame_id` | string | 불가 | 후보 헤더 |
| `stamp` | Time | 불가 | `(0,0)` 거절 |
| `pose` | Pose | 불가 | 카메라(또는 후보) 프레임. worker 가 base 로 변환 |
| `speed_ratio` | float32 | 불가 | YAML. 노드 대역 0.05~0.5 와 유스케이스 `le=1.0` 이 갈릴 수 있음 — **숫자를 여기서 정하지 않음** |
| `accel_ratio` | float32 | 불가 | 위와 같음 |
| `timeout_ms` | uint32 | 불가 | 0 거절(MoveLine 쪽) |
| `pre_grasp_offset_m` | float32 | 불가 | YAML mm 를 m 로 환산한 값 |
| `grasp_z_offset_m` | float32 | 불가 | GRASP 목표를 접촉면에서 패드 Z 만큼 후퇴. `.srv` 잠금 필드. 자루 15 mm 를 여기 더하지 않음(큐 56) |
| `has_support_surface` | bool | 불가 | 후보 지지면 접촉. false 는 관측 없음이지 HTTP 필드가 아님 |
| `support_surface_point` | Point | 불가 | 카메라 광학. 웹 JSON 에 안 나옴. worker 가 MoveLine 바닥으로 변환 |

응답:

| 필드 | 타입 | 널 |
| --- | --- | --- |
| `success` | bool | 불가. 장비 실행 완료 |
| `message` | string | 불가 |

1단계에서 `place` / `place_above` 는 worker 가
`place is not configured (grasp-only)` 로 거절합니다.

### 5-3. `GripperCommand.srv`

web-api `RosGripper` → `/robot_control_node/gripper_command`.

요청:

| 필드 | 타입 | 널 | 비고 |
| --- | --- | --- | --- |
| `mode` | string | 불가 | `"open"` \| `"close"` |
| `width_m` | float32 | 불가 | `open` + `0.0` 은 전개. 「0 mm 로 닫기」가 아님 |
| `force_n` | float32 | 불가 | `open` 에서 무시. `close` 는 YAML `grip_force_n` |

응답 판단 게이트 — **bool 하나로 두 뜻을 싣지 않습니다:**

| 필드 | 타입 | 널 | `false`/`0` 의 뜻 |
| --- | --- | --- | --- |
| `success` | bool | 불가 | 명령 경로 실패 |
| `planned_width_m` | float32 | 불가 | 요청 에코 |
| `has_measured_width` | bool | 불가 | false = 읽지 못함. `final_width_m=0` 을 닫힘으로 읽지 말 것 |
| `final_width_m` | float32 | 불가 | `has_measured_width` 가 true 일 때만 관측 |
| `grip_detected` | bool | 불가 | false = **미확정**. 빈 손이 증명된 것이 아님 |
| `has_width_verdict` | bool | 불가 | false = 공차 미설정, 판정 안 함 |
| `width_matches` | bool | 불가 | `has_width_verdict` 없이 읽지 말 것 |

### 5-4. `MoveLine.srv`

호출자: `rokey_p2_task` worker **뿐**. 필드 표는 서비스 헤더가 정본입니다.
웹 평면은 이 이름을 코드에 적지 않습니다.

### 5-5. LIFT 뒤 검증 (`GraspVerifier`)

웹이 부르지 않습니다. HTTP 경로 없음. OpenAPI 에 키를 더하지 않습니다.
유스케이스가 LIFT 모션 `ok` 뒤에 부릅니다.

포트는 [`ports/pick_and_place.py`](../../src/rokey_p2/ports/pick_and_place.py)
`GraspVerifier.after_lift` · `Gripper.observe` 입니다. 진단 함수는
[`domain/pick_and_place.py`](../../src/rokey_p2/domain/pick_and_place.py)
`diagnose_after_lift` 입니다. 코드 문자열은 §4-5 표와
[`shared/types.ts`](../../shared/types.ts) `GRASP_ERROR_CODES` 가 같습니다.

| | |
| --- | --- |
| 입력 | `detection_id`, 후보 stamp, 계획/관측 폭, `grip_detected`, `width_matches` (`None` 가능), `observation_stale` |
| 금지 입력 | pose, posx, `Time(0)` 조회 결과로 만든 좌표 |
| `ok=true` | `code=""` . LIFT 성공을 집힘 HTTP 202 로 바꾸지 않음 |
| `ok=false` | 다음 후보로 접근하지 않음. `emergency_stop` 이 아님. `last_error_code` 에 §4-5 코드 |
| 포트 미주입 | 지금과 같이 검증을 **건너뜀**. 와이어에 `verify_unwired` 를 만들지 않음 |
| `Gripper.observe() is None` | 어댑터가 재조회를 못 함 (`GripperCommand.srv` 에 status 모드 없음). 빈 손으로 읽지 말 것. 검증 건너뜀 |

LIFT **전** 닫기 직후 `width_matches is False` 면, 오늘 `_grip_refusal` 과 같이
회복 가능으로 다음 후보를 본다. 그때 `last_error_code` 는 `width_mismatch`.
같은 코드라도 LIFT 뒤 검증 실패는 회복 불가이다.

`width_matches is None` 은 공차가 안 실린 것이다. `width_mismatch` 로 만들지
않는다. `observation_stale` 이 참이면 다른 두 진단보다 `verify_stale` 이 이긴다.

> [!WARNING]
> **4인 합의 대기** — `GripperCommand.srv` 에 status/observe 모드를 더하는 것,
> `VerifyGrasp.srv` 신설, 검증 실패 뒤 다음 후보 재시도, 장면 기하 DTO,
> open-vocab 실행 allowlist. 이 절이 그 다섯을 계약으로 올리지 않습니다.

## 6. 구성 값 (HTTP 가 아님)

FE 가 보내지 않습니다. 없으면 유스케이스 생성이 거절되고 라우트는 503
`pnp_unwired` 로 남을 수 있습니다.

| 키 | 위치 | 널 허용 | 1단계 |
| --- | --- | --- | --- |
| `ROKEY_DETECTION_TTL_SECONDS` | env | 비면 레지스트리 없음 | 필수(값 자체는 Git 에 안 넣음) |
| `speed_ratio` | YAML | Git 은 `null` → 거절 | 로컬 오버레이 |
| `accel_ratio` | YAML | 위와 같음 | 로컬 |
| `grip_force_n` | YAML | 위와 같음 | 로컬 · 큐 47 |
| `place_pose_mm` | YAML | **`null` 이 1단계 계약** | 키는 있어야 함. 값 `null` |
| `workspace_bounds_mm` | YAML | `null` 이면 노드가 move_line 전면 거절 | 로컬 |
| `width_tolerance_m` | YAML | `null` 이면 폭 판정 안 함 | 큐 47 |
| `max_age_ms` | YAML | 불가(채워져 있음) | 클릭 창이 더 크면 `with_click_window` |
| `pre_grasp_offset_mm` | YAML | 불가 | |
| `attempt_budget` | YAML | 불가 | |
| `rg2_stroke_max_m` | YAML | 불가 | 후보 `width_m` 컷 |
| `motion_timeout_ms` | YAML | 불가 | |

로컬 파일: `config/local/pick_and_place.local.yaml` (Git 금지).
환경 `ROKEY_PICK_AND_PLACE_CONFIG` 가 있으면 그 경로가 이깁니다.

## 7. DB 스키마

운영자 클릭 1단계 **전용 테이블은 없습니다.** 파지 대상·pose·task_id 를
SQLite 에 쓰지 않습니다.

web-api 가 여는 SQLite 는 승인 큐와 규칙뿐입니다
([`src/rokey_p2/storage/sqlite.py`](../../src/rokey_p2/storage/sqlite.py)).
1단계 클릭은 여기를 타지 않습니다.

### 7-1. `review_queue` (AUTOMATIC · 승인 경로. 1단계 클릭 아님)

| 컬럼 | SQLite | 널 | JSON/도메인 |
| --- | --- | --- | --- |
| `item_id` | TEXT PK | 불가 | string |
| `status` | TEXT | 불가 | `needs_review` \| `needs_reconfirm` \| `accepted` \| `executed` \| `rejected` |
| `command` | TEXT | 불가 | `RobotCommand` JSON. **P&P 타깃은 네 kind 가 아니라서 이 칸에 못 탐** |
| `source` | TEXT | 불가 | string |
| `summary` | TEXT | 불가 | string |
| `reasons` | TEXT | 불가 | JSON array of string |
| `created_at` | TEXT | 불가 | UTC ISO-8601 |
| `updated_at` | TEXT | 불가 | UTC ISO-8601 |
| `last_error` | TEXT | 가능 | string \| null |
| `execution_message` | TEXT | 가능 | string \| null |

인덱스: `(status, created_at, item_id)`.

### 7-2. `rules`

| 컬럼 | SQLite | 널 |
| --- | --- | --- |
| `rule_id` | TEXT PK | 불가 |
| `kind` | TEXT | 불가 |
| `content` | TEXT | 불가 |
| `source` | TEXT | 불가 |
| `enabled` | INTEGER | 불가, 0/1 |
| `created_at` | TEXT | 불가, UTC ISO-8601 |
| `updated_at` | TEXT | 불가, UTC ISO-8601 |

저널: WAL. 프로세스 단일 writer (`--workers 1`).

## 8. FE 가 지키면 되는 호출 순서

1. WS 로 `detections[]` 를 그린다. `detection_id` 를 상자에 붙인다.
2. 운영자가 상자를 고른다. 선택 상태는 프레임마다 `reconcileSelection` —
   사라진 상자를 좌표로 다른 상자에 이어붙이지 않는다.
3. `POST /api/tasks/pick_and_place` `{detection_id, motion_profile?}` + `X-Operator-Token`.
   `motion_profile` 생략은 `safe`.
4. 202 의 `task_id` 를 로컬 낙관 상태로 쓰지 않는다. WS `runtime.task_id` 가
   같은 문자열일 때만 진행 UI 를 연다.
5. `runtime.status=running` 이고 `message`/`step` 이 §4-2 와 일치할 때만
   칸을 현재로 표시한다.
6. 성공 뒤 다음 클릭이 409 `pnp_busy` 이면 버그가 아니라 계약이다.
   `POST /api/runtime/stop` 후 **관측 idle** 을 기다린다.

## 9. 미결정 (계약 문장 금지)

> [!WARNING]
> **4인 합의 대기** — 아래는 필드가 아니라 열린 문항입니다. 기본값을 지어
> 스키마에 넣지 않습니다.

- `place_pose_mm` 의 실측 세 수 (큐 46)
- 잡기만 성공 뒤 `status` 를 idle 로 내릴지 (지금은 running)
- compose `task-worker` 프로세스와 `MANAGED_WORKER` 변경
- `width_tolerance_m` · 그리퍼 힘 (큐 47)
- YAML `speed_ratio` 상한(≤1.0)과 노드 대역(0.05~0.5)을 한 숫자로 맞출지
