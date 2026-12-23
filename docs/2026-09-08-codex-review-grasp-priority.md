# 잡아서 놓기 실습 우선 — 현황과 요청 거절 시 상태 보존

결정: 임재범(2026-09-08) — 자체 파지·놓기 실습을 최우선, 웹 자동 실행 UI 디자인을 그다음으로 두고 개선 PR 작성 요청.
검토 기준: main `6084ed60466f2f2d56393b25d0f6b8ca76778cf0`.

## 작전(클로드) 인수 요점

**현장 실습을 계속하고, 이 PR은 실행 중인 작업의 관측 상태가 다른 요청 때문에
덮이는 결함을 수정한다.** UI 변경은 별도 PR로 검토한다. 디자인 때문에 이 수정이나
실습이 기다릴 필요가 없다.

| 구분 | 코드에서 확인한 상태 | 다음 작업 |
| --- | --- | --- |
| 잡기→들기→이동→놓기 상태 머신 | [PickAndPlaceUseCase](../src/rokey_p2/application/pick_and_place.py)에 구현됨. 빈손 close 및 open 실패를 검사 | 실제 장비 어댑터·실행 소유자에 연결 |
| 직선 이동·좌표 변환 | [robot_control_node](../ros2/rokey_p2_robot/rokey_p2_robot/robot_control_node.py), [grasp_to_base](../scripts/grasp_to_base.py)가 존재 | 관측 stamp의 후보→base 변환→단계별 이동을 동일 실행 경로로 연결 |
| 파지 포트 | [ports/pick_and_place](../src/rokey_p2/ports/pick_and_place.py)의 planner·motion·gripper·probe는 Protocol, 현재 확인한 구현은 fake | worker 안 실제 구현과 중지/lifecycle 연결이 핵심 |
| 웹 실행 | [app.py](../src/rokey_p2/api/app.py)에 파지 시작 라우트 없음. [pickPlace.ts](../web/frontend/lib/pickPlace.ts)의 기본 클라이언트는 unavailable | 실제 실행 경로가 연결된 다음 인증된 시작 API 결선 |
| 웹 선택·표시 | 카메라 검출 선택과 파지 후보 패널은 존재 | 카메라·선택·단계 표시를 한 화면에 배치하는 별도 UI PR |

**상태 머신이 있다는 것과 자동 파지가 실기에서 끝까지 돈다는 것은 다르다.**
이 검토는 저장소 코드 확인이며 실제 장비 배포·성공 횟수를 확인한 기록이 아니다.
기존 실측과 계획 문서의 오래된 대기 문장을 현재 상태로 재사용하지 않는다.
분석 도구 PR #509는 이미 병합됐으며 실습의 보조 자료다.

## 이번 결함과 수정

기존 흐름은 새 요청이 `_gate()`에서 거절되면 `_fail()`을 불렀다.
`RuntimeStateProgress.failed()`는 현재 runtime에 `mark_failed()`를 호출한다.
따라서 **A가 물체를 들고 이동 중일 때 B 요청이 busy로 거절되면 A의 상태·메시지가
FAILED로 바뀐다.** A의 모션을 멈춘 것도 아닌데 관측만 실패로 바뀌는 문제다.
중지 중 상태와 기존 놓기 실패 이유도 덮을 수 있다.

수정 후에는 PLAN에 진입하기 전의 입력·게이트 거절을 **그 요청의 반환값**에만
담는다. 기존 runtime의 task_id·step·status·message·revision은 그대로다.
PLAN 이후 실제 실패는 기존처럼 progress에 보고한다. 로봇 명령·재시도·정지 순서는
바꾸지 않는다.

기존 테스트는 수집만 하는 FakeProgressSink라 실제 상태 덮어쓰기를 잡지 못했다.
추가 테스트는 RuntimeStateProgress와 RuntimeStateStore를 직접 연결해 running,
stopping, failed 각각에 정상/빈 대상 요청을 넣고 전체 snapshot 보존을 확인한다.

```text
$ python -m pytest tests/test_pick_and_place.py
.........................................                                [100%]
41 passed in 0.18s
$ python -m ruff check src/rokey_p2/application/pick_and_place.py tests/test_pick_and_place.py
All checks passed!
```

이 수정은 **거절된 요청의 상태 오염**을 해결한다. 두 요청이 동시에 IDLE을 읽는
입장 경합까지 해결했다고 주장하지 않는다. 시작 API/worker 연결 시 기존 실행 소유권과
원자적 접수 처리를 함께 검증해야 한다.

## 실습을 늦추지 않는 다음 순서

1. 진행 중인 물리 파지·놓기 회차를 계속한다. 이 PR을 위해 추가 모션을 만들지 않는다.
2. 개발(클로드)은 실제 planner·motion·gripper·probe를 worker에 연결한다. 후보의 관측
   stamp, 놓을 위치와 후퇴 위치의 설정 소유자, 실패 시 기존 정지 경로를 확인한다.
   좌표 변환 스크립트 출력만으로 자동 실행 연결 완료라고 적지 않는다.
3. 그 실행 경로 위에 operator 인증 시작 API를 연결한다. 브라우저는 대상 ID만 전달하고,
   동시에 두 실행이 들어오지 않는지, 중지 중 새 접수가 실행을 만들지 않는지 검증한다.
4. 웹 UI의 시작 핸들러를 연결한다. 선택 소실·후보 실패·미연결 버튼을 실제 실행으로
   바꾸지 않는다. UI 디자인 PR 자체는 2~3의 완료를 요구하지 않는다.

기존 [잡기 실습 계획](planning/grasp-practice-plan-2026-09-08.md)의 한 번 확인 후 웹
연동으로 넘어가는 방향을 유지한다. 새 성공률 측정·트래커·음성 제어·추가 문서 합의를
이 순서 앞에 넣지 않는다. 공개 PR #538은 비전 후보의 테이블 제거를 다루므로 이 PR의
변경 파일과 겹치지 않는다(검토 시점 기준).

검토 인수: [review-handoff](process/review-handoff.md). 전체 회귀는 PR CI에서 확인하며,
로컬 41개는 fake 기반 테스트다. 실제 로봇·카메라에 명령을 보내지 않았다.
