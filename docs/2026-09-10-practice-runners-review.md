# T-QA 시연·큐 31 E-Stop 가시성 러너

기준: main `6e3663d9ad89bef7b07e83f7c5c9785a9171f6d4`의 계약·구현을 대조했다. 이후 main `efedbed76ca8725b656c2c717663c472ebf045cf`의 변경은 프론트엔드뿐이며 아래 HTTP·ROS 계약은 같다. 이 변경은 독립 스크립트·오프라인 테스트·이 문서만 추가한다. 운영 코드, IDL, 설정, 파지 기하를 수정하지 않는다.

## 입력 지시문을 실제 계약에 맞춘 부분

| 지시문 | 확인된 계약과 구현 |
| --- | --- |
| POST /api/tokens로 운영자 토큰 발급 | 해당 경로가 없다. 기존 환경의 토큰을 `ROKEY_OPERATOR_TOKEN`으로 읽어 `X-Operator-Token` 헤더에 넣는다. 토큰을 생성하거나 출력하지 않는다. |
| GET /api/telemetry 또는 /ws/telemetry | 두 경로가 없다. 실제 경로는 `/api/ws/telemetry`이다. |
| WebSocket을 100ms 폴링 | 서버 푸시는 2Hz다. WS로 검출을 받고, 기존 `GET /api/runtime`·`GET /api/robot` 캐시를 100ms 목표 주기로 추가 관측한다. 서버 주기는 바꾸지 않는다. 짧은 단계는 놓칠 수 있어 관측 누락을 그대로 기록한다. |
| 6=SAFE_OFF | 3=SAFE_OFF, 6=EMERGENCY_STOP이다. 상태 3을 상태 6으로 치환하지 않는다. |
| /dsr01/robot_state를 50Hz 모니터링 | 이 토픽이 존재한다고 전제하지 않는다. `GET /api/robot` 캐시만 읽는다. `RosRobotControl.snapshot() → link.snapshot()`이며 이 요청은 DSR 상태 조회 서비스를 직접 호출하지 않는다. |
| 50Hz로 정확한 물리 반응시간 측정 | 50Hz는 클라이언트 조회 목표다. 소스 갱신·중복 표본·왕복 지연을 분리하고, 독립 버튼 시각이 없으면 물리 입력 지연을 미측정으로 둔다. |
| urllib, asyncio/websockets, aiohttp는 표준 라이브러리 | websockets·aiohttp는 외부 패키지다. 두 러너는 Python 3.12 표준 라이브러리만 사용한다. |
| 코드가 T-QA와 v1.0.0 블로커를 닫는다 | 코드는 실기 증적을 수집한다. T-QA는 T-REACH 실기 성공에, A~D는 펜던트·터미널 원문과 사람 판정에 의존한다. 자동 완료·태그 생성은 하지 않는다. |

근거: [인증](../src/rokey_p2/api/auth.py), [API 경로](../src/rokey_p2/api/app.py), [2Hz broadcaster](../src/rokey_p2/api/telemetry.py), [웹 실습 계약 §4](contracts/web-practice.md), [ROS 캐시 어댑터](../src/rokey_p2/adapters/ros/robot.py), [큐 31](planning/operation-plan-2026-09-04.md), [0907 시험 A~D §4](planning/project-0907.md), [동결 창](planning/freeze-dummy-hold-2026-09-10.md).

## 1. 시연 E2E

구현: [run_e2e_practice_demo.py](../scripts/run_e2e_practice_demo.py).

실행 모드는 반드시 지정한다. `--dry-run`은 네트워크와 로봇에 접속하지 않는다. `--execute`는 기존 제품 경로로 파지 요청 한 번과 종료 요청 한 번을 보낸다. 재시도, 다음 물체 파지, 물체 해제, 서보 복구는 수행하지 않는다.

```bash
python3 -I scripts/run_e2e_practice_demo.py --dry-run
```

현장에서는 기존 배포 환경과 운영자 토큰을 사용한다. 아래 환경변수의 값은 현장에서 주입하고 Git에 넣지 않는다. `PRACTICE_API_ORIGIN`은 API의 http(s) origin, `DEPLOYED_API_REF`는 실제 배포한 API 소스 ref다. 인증이 꺼진 서버에서도 러너는 운영자 토큰 없이 실행하지 않는다.

```bash
python3 -I scripts/run_e2e_practice_demo.py \
  --execute \
  --base-url "$PRACTICE_API_ORIGIN" \
  --operator-name "임재범" \
  --server-ref "$DEPLOYED_API_REF" \
  --label screwdriver
```

같은 label이 두 개 이상 보이면 거절한다. 화면에서 고른 정확한 ID로 실행하려면 `--label` 대신 `--detection-id "$SELECTED_DETECTION_ID"`를 사용한다. 런타임은 idle, 로봇 관측은 connected·정지·STANDBY(1), observed_at은 유효해야 시작한다. 작업자·배포 ref·계측 스크립트 SHA-256을 기록한다. 배포 ref는 작업자 입력이며 서버가 증명한 버전이라고 표현하지 않는다.

실행 순서:

1. 기존 토큰으로 인증된 runtime·robot 관측을 검사한다.
2. 인증된 WS에서 해당 물체의 detection_id를 선택한다.
3. `POST /api/tasks/pick_and_place {"detection_id": ...}`를 한 번 전송한다. 202와 task_id를 확인한다.
4. 같은 task_id의 관측만 수용한다. `runtime.step`과 `message`가 일치할 때 PLAN(0), APPROACH(1), DESCEND(2), GRIP(3), LIFT(4), DONE(8)을 출력한다.
5. DONE과 정지 관측 뒤 작업자가 물체가 손에 남아 있음을 확인하고 `HELD`를 입력한다. 입력 대기는 기본 30초이며 미확인도 실패로 남긴 뒤 정지를 요청한다.
6. 기존 `POST /api/runtime/stop`을 한 번 요청한다. HTTP 200만으로 완료하지 않고 이후 관측된 runtime idle과 fresh·connected robot의 idle/stopped를 확인한다.

중간 단계가 짧아 표본에 잡히지 않으면 `steps_not_sampled`에 남긴다. PLAN을 202 응답으로 합성하지 않는다. T-REACH의 최소 증적에 필요한 LIFT(4)가 관측되지 않았으면 DONE이 보여도 `passed=false`다. `passed=true`는 이 러너의 관측·육안 확인·정지 조건 충족이며 전체 제품 인수나 로봇 안전 인증을 뜻하지 않는다.

401·409 등 명시적으로 거절된 파지 요청은 재전송하지 않으며 다른 작업을 중단하지 않는다. 접수 응답 유실처럼 실행 여부가 불명확하거나 실행 중 WS 단절·실패가 발생하면 정지 요청 한 번을 시도한다. 정지 응답 실패 또는 idle 미관측은 `STOP_UNCONFIRMED`로 남는다. 해당 실패를 성공으로 덮거나 복구 명령을 자동 실행하지 않는다.

100ms는 스크립트 관측 목표이며 HTTP 지연에 따라 실제 간격이 늘어난다. `--max-age-s` 기본 2초는 이 도구의 관측 유효성 상한이고 서버의 독립적인 명령 신선도 게이트를 완화하지 않는다. 긴급 정지 기능을 대신하는 실시간 제어 루프가 아니다.

기록은 기본 `config/local/tqa-<UTC>.jsonl`에 새 파일로 저장한다. `--output`으로 변경할 수 있다. 기존 파일을 덮어쓰지 않고 권한은 소유자 전용(0600)이다. 응답 헤더·토큰·요청 URL은 로그에 넣지 않는다. 관측 원문에는 현장 정보가 포함될 수 있으므로 생성 기록은 운영 자료로 관리한다.

## 2. E-Stop 가시성 계측

구현: [estop_visibility_runner.py](../scripts/measure/estop_visibility_runner.py).

이 러너의 HTTP 동작은 `GET /api/robot`뿐이다. ROS 노드 실행·종료, DSR 서비스 직접 폴링, 모션, 소프트웨어 E-Stop, 안전 복구를 실행하지 않는다. 0907 A~D는 **실모션 없는 시험**이며 관측 중 `motion=moving`이 나오면 마지막 표본을 저장하고 수집을 중단한다.

```bash
python3 -I scripts/measure/estop_visibility_runner.py --dry-run

python3 -I scripts/measure/estop_visibility_runner.py \
  --observe \
  --base-url "$PRACTICE_API_ORIGIN" \
  --case A \
  --duration-s 90 \
  --operator-name "한현준" \
  --approved-by "임재범" \
  --source-ref "$DEPLOYED_API_REF" \
  --output-prefix config/local/queue31-A
```

`ROKEY_VIEW_TOKEN`이 있으면 그것을 쓰고, 없으면 `ROKEY_OPERATOR_TOKEN`을 사용한다. `--approved-by`는 현장에서 이미 받은 승인을 기록하는 입력이며 이 옵션을 적는 행위 자체가 승인을 대신하지 않는다. C는 튜터 입회, D는 튜터 허용이라는 [0907 §4](planning/project-0907.md)의 조건을 유지한다. 버튼 조작·SIGINT·복구는 해당 절차 담당자가 별도로 수행한다.

각 시험은 `--case A/B/C/D`로 구분하고 서로 다른 출력 prefix를 쓴다. 한 번의 수집이 나머지 세 시험을 실행했다고 기록하지 않는다. Markdown의 A~D 표는 전체 항목을 포함하고 해당 시험만 수집 대상으로 표시한다. `--terminal-evidence`와 `--pendant-evidence`로 원문 파일 식별자를 기록할 수 있다.

출력:

- `<prefix>.jsonl`: 요청·수신 monotonic ns, UTC, RTT, robot 원문, 신선도, 오류, 메타데이터.
- `<prefix>.md`: 실제 조회율·중복률·상태 전이, A~D 원문 증적 표, 미첨부 항목.
- 종료 코드 0: 유효한 관측을 포함한 수집 완료. **A~D 통과를 뜻하지 않는다.**
- 종료 코드 2: 인증/입력/수집 오류, 유효 관측 없음, 중단, 예상 밖 모션 등. 가능한 원시 기록과 보고서는 남긴다.

50Hz 조회에 새 스냅샷이 10Hz로 들어오면 중복 응답을 새 관측으로 세지 않는다. HTTP가 느리면 밀린 요청을 몰아서 보내지 않는다. revision 역행은 노드 재기동 경계로 보고 그 이전 STANDBY를 이후 E-Stop과 연결하지 않는다. null·stale·단절은 전이 증거가 아니다. 6을 처음 받은 채로 시작한 시험을 1→6으로 보고하지 않는다.

### 버튼 시각과 측정 가능한 지연

물리 버튼 엣지의 독립 시각 없이 HTTP 표본만으로 버튼을 누른 시각을 복원할 수 없다. 기본 보고서의 `button_to_web_visible_interval_ms`와 `physical_stopping_time_ms`는 null이다.

별도 계측기가 **동일 호스트·동일 부팅의 CLOCK_MONOTONIC**으로 버튼 엣지를 기록할 수 있으면 다음을 먼저 확인한다.

```bash
python3 -I scripts/measure/estop_visibility_runner.py --clock-info
```

계측기는 아래 형식의 JSON을 원자적으로 기록한다. 수치는 형식 예시이며 실측값이 아니다. `clock_domain`은 위 출력과 같아야 하고, `uncertainty_ms`는 동기화·이벤트 감지 오차의 실제 근거가 있어야 한다. 마커 파일은 수집 종료 후 읽으므로 측정 도중 외부 기록기가 생성할 수 있다.

```json
{
  "event": "button_pressed",
  "source": "external_button_edge",
  "clock_domain": "동일 호스트에서 확인한 도메인",
  "monotonic_ns": 123456789000000,
  "uncertainty_ms": 0.2,
  "evidence": "외부 엣지 기록 원문과 시계 오차 계측 파일"
}
```

현장 수집 명령에 `--button-marker config/local/button-edge.json`을 더한다. 다른 호스트 시계, 단순 wall-clock 시각, 출처·오차 없는 마커는 거절한다. 키보드 입력은 `source=operator_keypress`로 구분하며 버튼 지연으로 승격하지 않는다.

$$
\Delta_{\mathrm{visible}} =
t_{\mathrm{first\ HTTP\ state6\ receive}} - t_{\mathrm{button\ edge}}
$$

외부 버튼 엣지의 시각 오차가 ±ε이면 출력 구간은 $[\max(0,\Delta_{\mathrm{visible}}-\epsilon),\Delta_{\mathrm{visible}}+\epsilon]$이다. 이는 버튼부터 **웹 API 캐시가 6으로 관측될 때까지의 지연**이며 제어기 내부 반응, 관절 정지, 브레이크 체결, STO 성립 시간은 아니다. HTTP 관측 이후 브레이크 상태까지 추론하지 않는다. 마지막 non-6 응답과 첫 6 응답의 수신 간격도 물리 반응시간의 상한으로 쓰지 않는다.

원문 증적은 [0907 §4](planning/project-0907.md)의 시각·터미널 A/B/C·펜던트·웹 표에 맞춘다. `3014`·`7122`의 유무/param, 복구 서비스 응답과 실제 STANDBY, 사진·영상은 HTTP 캐시에서 생성할 수 없으므로 미첨부 상태로 남긴다. 보고서는 이를 자동으로 정상/통과로 바꾸지 않는다.

## 3. 오프라인 검증

[37개 회귀 테스트](../tests/test_practice_runners.py)를 표준 라이브러리 unittest로 실행했다. 운영 노드·ROS·실기 API 접속은 0이다.

```bash
python3 -I tests/test_practice_runners.py
```

검증 결과: **37 tests / OK**. 포함한 검증:

- 실제 loopback HTTP + WebSocket 서버에서 **2Hz WS·100ms HTTP**로 202→같은 task_id→LIFT→DONE→정지→idle.
- 401·409, 중복 label, null/stale robot 상태, 다른 task_id의 DONE, needs_review/failed.
- 접수 응답 유실·WS 단절 후 단 한 번의 cleanup, 정지 200 뒤 idle 부재, 정지 503.
- WS 부분 프레임·분할 텍스트·ping/pong·클라이언트 masking·크기 제한.
- 중복 스냅샷, SAFE_OFF(3) 오인 방지, 시작부터 6, revision 재기동, 모순된 캐시.
- 버튼 시계 도메인 불일치·NaN 거절, 키보드 마커의 물리 지연 승격 방지.
- 두 dry-run에서 socket 연결을 금지해도 정상 종료.
- 관측 중 예상 밖 모션은 마지막 표본 보존 후 수집 중단.

시연 dry-run:

```text
PLAN (0) -> APPROACH (1) -> DESCEND (2) -> GRIP (3) -> LIFT (4) -> DONE (8)
passed=true, held_confirmed=true [synthetic], idle_observed=true
```

E-Stop dry-run:

```text
11 HTTP samples / 3 unique snapshots / 8 duplicates
target=50Hz, synthetic actual=50Hz, unique snapshot interval p95=100ms
connected STANDBY(1) -> EMERGENCY_STOP(6)
last non-6 to first-6 receive interval=20ms
button latency=null, physical stopping time=null, A~D acceptance=NOT_ASSESSED
```

이 숫자는 합성 fixture의 결과다. 현장 50Hz 달성·물리 반응·파지 성공률을 측정한 값이 아니다. Ruff 검사와 두 스크립트의 외부 import 0건도 확인했다. 수집 지연 통계는 유효한 시간 간격이 없으면 Hz를 계산하지 않는다.

## 4. 인수·후속 기록 경계

`TASK.md`의 T-QA, 큐 31, v1.0.0 태그를 이 PR에서 완료 처리하지 않는다. T-REBUILD·T-COLCON·T-REACH 이후 실제 웹 경로 1회와 A~D 원문이 남아야 해당 담당자가 판정할 수 있다. 1단계의 `place_pose_mm=null`, 물체를 든 상태의 DONE, 정지 후 managed worker가 내려가는 기존 동작도 변경하지 않는다. idle 복구가 서보 ON·물체 해제·다음 시연 준비 완료를 뜻하지 않는다.

새 레슨런 후보: 자문 지시의 경로·상태 enum·샘플링 주기를 원문과 대조하지 않으면, 존재하지 않는 인증 API와 상태 6=SAFE_OFF를 테스트가 오히려 정답으로 고정할 수 있다. 관측 빈도와 원천 취득 빈도, 웹 가시성과 물리 정지시간을 별도로 기록한다. 소유자가 있는 레슨런·작전 계획은 수정하지 않았다.

WebSocket 구현은 [RFC 6455의 handshake·framing·control frame 규칙](https://www.rfc-editor.org/rfc/rfc6455)을 따른다. 확장 압축·binary 메시지는 협상하지 않으며 지원하지 않는 프레임을 정상 텔레메트리로 해석하지 않는다.
