# RoboGPT 지시문 정본 대조와 대화 실행 표시 검토

대상: `T-ROBOGPT-VLM-ORCHESTRATOR-FINAL`. 이 문서는 구현 완료 선언이 아니라, 지시문의 전제와 실제 저장소를 대조한 결과 및 이번 수정 범위다.

## 1. 기준과 결론

- 저장소: [jaebeom/ROKEY_P2_B2](https://github.com/jaebeom/ROKEY_P2_B2).
- 최초 확인: [a2cdca37 — #742 머지](https://github.com/jaebeom/ROKEY_P2_B2/commit/a2cdca37ffcfc71f28ffbe128cb1320f962f14bf).
- 구현 검증 중 [#747](https://github.com/jaebeom/ROKEY_P2_B2/pull/747), [#746](https://github.com/jaebeom/ROKEY_P2_B2/pull/746)이 머지되어, 최종 수정은 [a8af3543](https://github.com/jaebeom/ROKEY_P2_B2/commit/a8af3543231e09ab59661f2253a236e350980348) 위에 적용했다.
- 아래 정본 대조의 코드 기준은 `a8af3543`이다. #742의 테스트 파일은 두 기준 사이에 바뀌지 않았다.
- PR 생성 직전 main에 [#745](https://github.com/jaebeom/ROKEY_P2_B2/pull/745) `5463baa0`가 추가됐다. 전달 기능의 변경 파일은 이번 frontend·검토 문서 변경과 겹치지 않는다. 로컬 검증 기준은 계속 `a8af3543`이며 통합 결과는 PR CI에서 별도로 확인한다.
- 마스터 PC와 실장비에는 접근하거나 명령을 보내지 않았다. 소스는 GitHub의 커밋 고정 파일과 blob SHA를 확인하여 로컬 검증에 사용했다. 로컬 작업 공간을 마스터 PC의 `~/ROKEY_P2_B2`라고 간주하지 않았다.

**지시문에 적힌 12개 xfail은 최종 #742의 계약이 아니다.** 현재 QA는 `/api/dialog/turns`와 4종 실행 정책을 잠근다. 신규 `/api/chat/agent`, 스냅샷 HTTP, 추가 티어 DTO를 만들면서 이 assert들을 그대로 모두 통과시키는 것은 불가능하다.

## 2. 브랜치와 커밋 이력

[#742 커밋 목록](https://github.com/jaebeom/ROKEY_P2_B2/pull/742/commits)을 확인하면 계약이 바뀐 시점이 구분된다.

| 커밋 | 실제 변경 |
| --- | --- |
| `95cf37d5` | 최초 RoboGPT QA 초안. 새 HTTP·티어 DTO·JPEG 계약과 구현 대기 xfail |
| `a84979d7` | 머지 게이트 반려 뒤 현행 `dialog/turns`, `assistant_text`, CSS notice, 브라우저 박스로 계약을 다시 고정 |
| `5731922f` | 테스트 모듈 basename 충돌을 피하려고 QA 로거 파일을 `test_robogpt_log_contract.py`로 변경 |
| `a2cdca37` | 최종 #742가 main에 머지됨 |

안전 기능의 이력도 PR 번호와 기능 존재를 분리해서 읽어야 한다.

- [#718](https://github.com/jaebeom/ROKEY_P2_B2/pull/718)은 `c97e7cfe`로 머지됐다.
- [#727](https://github.com/jaebeom/ROKEY_P2_B2/pull/727)은 **closed, merged=false**다. 따라서 “#727 머지 베이스라인”이라는 표현은 틀린다.
- main에는 관측 지지면 관련 [#730](https://github.com/jaebeom/ROKEY_P2_B2/pull/730) `51f42f7e`, [#737](https://github.com/jaebeom/ROKEY_P2_B2/pull/737) `2b3db22b`, 상자 회피 정점·4코너 스캔 [#736](https://github.com/jaebeom/ROKEY_P2_B2/pull/736) `d0344fea`가 있다. #727 미머지를 기능 미구현으로 읽어서는 안 된다.

## 3. 지시문과 실제 계약

| 항목 | 지시문 | 현재 정본 |
| --- | --- | --- |
| 백엔드 경로 | `services/api/` | [src/rokey_p2/api](../src/rokey_p2/api/) |
| 앱 등록·조립 | `services/api/main.py` | [app.py](../src/rokey_p2/api/app.py)의 `create_app`, 실기 조립은 [main_ros.py](../src/rokey_p2/api/main_ros.py)의 `build_app` |
| 실행 구성 | 하나의 main | [main.py](../src/rokey_p2/api/main.py)는 fake, 대화 미배선 503. `main_ros`가 실제 서비스 주입 |
| 배포 ROS | Humble | [api.Dockerfile](../docker/api.Dockerfile)은 `ros:jazzy-ros-base`. 현장 호스트 버전까지 확인한 것은 아님 |
| 대화 HTTP | `/api/chat/agent` | `POST /api/dialog/turns`, 요청은 `{text}`만, `X-Operator-Token` 인증 |
| Function Calling | SDK `client.chat.completions.create` | [openai_tools.py](../src/rokey_p2/adapters/openai_tools.py)와 [openai_chat.py](../src/rokey_p2/adapters/openai_chat.py)의 `urllib` Chat Completions |
| Mock 경계 | SDK 클라이언트 fixture | `draft_from_tool_body`, loopback HTTP 및 `urllib.request.urlopen` 차단 |
| Tool 인자 | LLM이 `detection_id` 지정 | `object_name`만. 서버가 관측된 검출 ID를 결합 |
| 실행 정책 | 6종 자동 디스패치 | Tool 6종 등록, production allowlist는 `pick`, `stop`, `home`, `status`. `scan`, `jog`는 `needs_review` |
| 조그 DTO | `distance_mm`, command ID 없음 | [RobotCommandRequest](../src/rokey_p2/schemas/robot.py)의 `command_id`, `kind`, `axis`, `distance`, `speed_ratio`. 지시문의 JSON 그대로는 계약 불일치 |
| 1티어·TTS | `tier1_messages`, `spoken_notification` | `assistant_text` + `[data-notice="tier1"]` CSS + 브라우저 TTS |
| JPEG HTTP | `GET /api/snapshots/{id}.jpg` 200 | 이 경로는 404여야 함. [SnapshotStore](../src/rokey_p2/storage/snapshot_store.py)는 디스크 저장만 담당 |
| JPEG 검사 | 3바이트 magic과 디코딩 가능한 더미 | 현행 저장소와 QA는 `FF D8` 접두사만 검사. QA의 `FF D8 FF D9` 4바이트를 디코딩 가능한 이미지 증거로 삼을 수 없음 |
| 스냅샷 UI | 서버 URL·`target_uv` | [streamFrame.ts](../web/frontend/lib/streamFrame.ts)로 요청 전 브라우저 프레임 동결, 정규화 검출 박스와 십자선 |
| 로그 | `ROBOGPT_LOG_DIR`, `session_id`, 비동기 저장 | [RoboGPTLogger](../src/rokey_p2/storage/robogpt_logger.py), `ROKEY_ROBOGPT_LOG_DIR`, `turn_id`, 동기 파일 I/O |
| QA 실행 파일 | `tests/qa/test_robogpt_logger.py` | [tests/qa/test_robogpt_log_contract.py](../tests/qa/test_robogpt_log_contract.py) |
| QA 기준 수 | 38 passed를 만들어야 함 | 수정 전부터 29 passed / 0 xfailed. 이번 변경에서도 유지 |

실제 프론트 요청 경로는 [pages/index.tsx](../web/frontend/pages/index.tsx) → [RoboGptWorkspace](../web/frontend/components/RoboGptWorkspace.tsx) → [httpDialogTurns.submit](../web/frontend/lib/dialogTurn.ts) → [app.py](../src/rokey_p2/api/app.py)의 `/api/dialog/turns` → [submit_dialog_turn](../src/rokey_p2/api/dialog_http.py)다.

6종 Tool 등록은 실제 실행 허가와 다르다. #747은 수락된 `scan`을 기존 `admit_scan_3d_map`으로 보낼 수 있게 했지만, production 정책에는 여전히 `scan`이 없다. `jog`에는 디스패처의 별도 자동 실행 거절도 있다.

## 4. 실제 assert 확인

다음은 테스트에서 확인한 구체적인 조건이다. 테스트 전체는 [에이전트](../tests/qa/test_robogpt_agent.py), [스냅샷](../tests/qa/test_robogpt_snapshot.py), [알림](../tests/qa/test_robogpt_notifications.py), [상수](../tests/qa/robogpt_contract.py)에 있다.

```python
assert MAIN_ROS_DIALOG_ACTIONS == frozenset({"pick", "stop", "home", "status"})
assert "jog" not in MAIN_ROS_DIALOG_ACTIONS
assert "scan" not in MAIN_ROS_DIALOG_ACTIONS
assert "detection_id" not in props
assert "object_name" in props
```

`test_chat_agent_http_path_is_not_invented`는 세 agent 후보 경로의 POST가 404인지 검사한다. `test_snapshot_http_path_is_not_invented`는 스냅샷 GET의 404와 shared 계약 부재를 검사한다. 알림 테스트는 다음 키가 shared 타입과 OpenAPI에 **없어야 한다**고 검사한다.

```python
{"tier1_messages", "spoken_notification", "snapshot_url", "snapshot_meta", "target_uv"}
```

또한 `test_empty_detections_do_not_grasp`는 의도 상태가 `accepted`여도 파지가 시작되지 않는 경우를 명시적으로 허용한다. **`intent_status=accepted`는 실행 접수나 완료의 증거가 아니다.**

## 5. 이번 수정과 재현

처음 확인한 `a2cdca37`에는 백엔드 `action="pick"`과 프론트 `"pick_and_place"` 비교의 불일치가 있었다. 이 부분과 “팔을 움직이지 않습니다” 문구는 검증 중 머지된 #746에서 이미 수정됐다. 같은 변경을 다시 올리지 않고 `a8af3543`에 남은 다음 문제만 수정한다.

1. **시작하지 않은 파지에 스냅샷이 붙는다.** #746은 action 이름만 검사하므로 빈 검출·runtime 거절·검토 대기에도 파지 프레임을 표시한다. 이제 의도 승인과 서버의 `pick_and_place admitted` 사유가 함께 있을 때만 붙인다.
2. **발화 fallback이 검토·미실행을 시작으로 바꾼다.** `assistant_text`가 없을 때 검토 대기 `jog`를 “조그 이동합니다”, 미접수 `pick`을 “작업을 시작하겠습니다”로 읽을 수 있다. 검토 또는 파지 미접수 문장으로 바꾼다.
3. **토큰 문자열만으로 연결과 6종 활성 상태를 주장한다.** 기존 `apiConnected={operatorToken.trim() !== ""}`은 서버 상태를 관측하지 않는다. 이제 `hasOperatorToken`과 `data-token-ready`로 의미를 맞추고, 배지는 “운영자 토큰 입력됨”만 표시한다. 실제 로봇 링크는 기존 관측 화면에서 확인한다.

수정한 제품 소스의 전체 내용은 다음 파일에 있다.

- [dialogNotice.ts](../web/frontend/lib/dialogNotice.ts)
- [RoboGptWorkspace.tsx](../web/frontend/components/RoboGptWorkspace.tsx)
- [ChatView.tsx](../web/frontend/components/RoboGPT/ChatView.tsx)
- [control.css](../web/frontend/styles/control.css)

회귀 검증은 실제 백엔드의 `action="pick"`, `pick_and_place admitted` 응답 형태를 사용한다. 정상 접수 때 카드·TTS·스냅샷이 나오고, 빈 검출·busy·검토 대기 때 스냅샷이 붙지 않으며, 프론트가 별도 파지 API를 중복 호출하지 않는지 확인한다.

사유 문자열은 [백엔드 디스패처](../src/rokey_p2/api/dialog_http.py)가 만들고 [기존 서비스 테스트](../tests/test_dialog_turns.py)가 검사하는 값이다. 새 와이어 키를 추가하지 않고 이를 재사용했다. 향후 별도 실행 결과 DTO가 정해지면 사유 문자열 의존을 그 필드로 함께 이전해야 한다. 이 판정은 작업 완료나 실제 물체 집힘을 뜻하지 않는다.

## 6. 여전히 완료되지 않은 사용자 요구

| 요구 | 실제 상태와 필요한 후속 작업 |
| --- | --- |
| 신규 agent HTTP·티어 DTO·snapshot URL | 현재 #742와 충돌한다. [shared/types.ts](../shared/types.ts), [shared/openapi.yaml](../shared/openapi.yaml), Pydantic, 클라이언트, QA를 함께 개정하는 계약 변경이 필요하다. 새 경로를 기존 계약의 단순 구현 누락으로 다루지 않는다. |
| 6종 자동 실행 | 현재 정책은 4종. 스캔 허용과 조그 자동 실행은 각 상태·거리·동시 실행·정지 게이트 및 명령 단위와 함께 별도 변경해야 한다. 프롬프트나 allowlist 한 줄만으로 해결하지 않는다. |
| 서버 JPEG 캡처·서빙 | `main_ros`에 `jpeg_getter`가 주입되지 않는다. MJPEG 버퍼는 별도 stream-gateway 프로세스에 있다. 프레임 전달 경계·시각·검출과의 대응·권한·보관 정책을 먼저 정의해야 한다. |
| 파지 기준 이미지 증거 | 현재 화면 이미지는 대화 요청 전 브라우저 캡처다. 실제 PLAN의 `freeze_capture_posx`와 동기화됐다는 보장이 없다. 기본 overlay가 첫 검출이나 이전 강조 검출을 고를 수도 있어 실제 파지 대상의 증거로 주장하지 않는다. |
| 유효한 fallback JPEG | 테스트 fixture라면 디코딩 가능한 합성 JPEG로 검증해야 한다. 실제 관측이 없는데 운영 응답에서 더미를 실제 캡처처럼 내보내지 않는다. |
| 마스터 PC 로그 영구 보존 | 기본 경로는 `data/robogpt_logs`. [api.Dockerfile](../docker/api.Dockerfile)의 작업 디렉터리는 `/opt/rokey`, [compose.yaml](../compose.yaml)의 영속 볼륨은 `/data`다. 현재 Compose는 로그 env를 전달하지 않으므로 기본 로그가 컨테이너 쓰기 계층에 남을 수 있다. 명시적인 `/data/robogpt_logs` 설정 또는 호스트 바인드가 필요하다. |
| 비동기·세션 단위 로그 | logger는 동기 I/O이며 요청에 session ID가 없다. 환경변수 별칭, 실패 시 기록 정책, 비동기 쓰기와 세션 연결 계약이 별도 필요하다. |
| LLM 응답과 실행 결과 일치 | `_assistant_text`는 비어 있지 않은 chat 응답을 실행 결과 fallback보다 우선한다. 실행 거절을 잘못 설명하는 응답도 반환할 수 있다. 실제 실행 상태 문장의 우선권과 실패 경로 테스트가 필요하다. |

이번 수정은 위 신규 백엔드 기능을 구현한 것으로 보고하지 않는다. 요청한 `services/api/`의 네 파일은 정본에 없으므로 그 이름으로 소스를 출력하면 실제 앱에 연결되지 않는 구현을 만들어 내는 셈이다. 대응하는 현재 전체 백엔드 소스는 [dialog_http.py](../src/rokey_p2/api/dialog_http.py), [snapshot_store.py](../src/rokey_p2/storage/snapshot_store.py), [robogpt_logger.py](../src/rokey_p2/storage/robogpt_logger.py), [app.py](../src/rokey_p2/api/app.py)이며, 실행 주입점 [main_ros.py](../src/rokey_p2/api/main_ros.py)도 함께 읽어야 한다.

## 7. 후속 구현 지시문 정정안

> `a8af3543` 이상에서 실제 작업 기준 SHA를 기록한다. #742는 29개 통과 계약이며 신규 엔드포인트 대기 테스트가 아니다. 대화 진입점은 `/api/dialog/turns`, 구현은 `src/rokey_p2/api/dialog_http.py`, 실기 조립은 `main_ros.py`다. #746·#747과 중복 구현하지 않는다. 우선 현재 계약 안에서 실행 사실을 잘못 표시하는 결함을 수정한다. 신규 API·6종 자동 실행·서버 스냅샷·세션 로그는 §6의 계약 차이를 명시한 후속 변경으로 나누고, shared·Pydantic·실제 프론트 호출·QA를 같은 기준으로 갱신한다. 기존 로봇 제어 서비스와 파지 유스케이스의 게이트를 재사용하고 임의 스크립트·좌표 생성 경로는 추가하지 않는다. WorkspaceBox, 지지면 대체, 캡처 시점 posx×YAML 변환은 별도 변경 없이 유지한다.

완료 기준은 현재 계약의 테스트를 실제로 실행한 결과와 새 기능의 검증을 분리하여 적는다. `38 passed`라는 목표 숫자에 맞추려고 테스트를 만들거나 원래 assert를 몰래 약화하지 않는다. 소프트웨어의 작업 접수, 실제 모션, 파지 성공은 각각의 증거로 판정한다.

## 8. 검증 기록

실행 출력은 [검증 로그](audit/2026-09-10-robogpt-validation.txt)에 첨부한다. 이 변경은 frontend 표시와 그 회귀 테스트만 수정하며 backend·shared·QA·ROS 안전 경로는 수정하지 않는다. 전체 Python 테스트 스위트와 실기 E2E 완료를 주장하지 않는다.

| 검사 | 결과 |
| --- | --- |
| `pytest tests/qa/test_robogpt_*.py` | 29 passed / 0 xfailed |
| 대화·OpenAI 어댑터·로그·대화 저장·main_ros 관련 Python 6파일 | 82 passed |
| `pytest tests/qa/test_workspace_gate.py` | 5 passed. AST 및 지지면 대체 게이트 |
| 프론트 전체 Vitest | 57 files / 431 passed |
| TypeScript `tsc --noEmit` | exit 0 |
| `ruff check .` | All checks passed |
| `ruff format --check .` | 310 files already formatted |
| `python scripts/ci/check_architecture_invariants.py` | exit 0, skip 없음 |

Python 실행의 Starlette/AnyIO deprecation warning과 Vite CJS deprecation warning은 남아 있다. 테스트 실패는 아니다. 최초 지시문의 로거 테스트 파일 경로로 실행하면 `file or directory not found`로 exit 4가 발생한다.

## 9. 레슨런 후보와 범위

- 원인: 같은 PR의 초기 커밋과 최종 머지본을 같은 계약으로 간주하면 서로 반대인 assert를 “미구현”으로 오판한다. 규칙: 지시문에 최종 merge SHA와 assert를 함께 고정한다.
- 원인: 프론트 fixture의 action을 프론트 구현에 맞추면 실제 백엔드의 다른 action 값이 검증되지 않는다. 규칙: 서버 응답과 동일한 값으로 정상·거절 경로를 모두 렌더한다.
- 원인: 등록 Tool 수, allowlist 수, 실제 연결, 작업 접수는 서로 다른 상태다. 규칙: 관측 또는 실행 결과 없이 토큰·의도만으로 상태를 승격하지 않는다.
- 로컬 검증 과정에서 재사용 Python 실행 링크가 끊겨 있었고, 최초 프론트 소스 복원에 `shared/bridge-types.ts`가 누락되어 수집이 실패했다. 기존 설치 의존성을 사용하고 해당 커밋의 누락 원본을 복원해 재검증했다. 최종 검증에 이 초기 환경 실패를 제품 결함으로 합산하지 않았다.
- 새 회귀 테스트의 사유 배열을 두 줄로 바꾸면서 단일 DOM 조회가 실패했다. 실제 복수 알림의 내용과 순서를 검사하도록 수정했다.

소급 내역: #742의 세 커밋과 #718·#727 상태, main에 들어온 #730·#737·#736 및 작업 중 도착한 #746·#747을 확인했다. 마스터 PC의 사라진 출력이나 실측값은 복원하지 않았다. 레슨런 공용 문서는 소유자가 반영할 후보로만 남긴다.
