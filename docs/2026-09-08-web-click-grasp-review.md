# 웹 클릭 잡기 실습: 코드 검토와 수정

## 목표와 확인 범위

임재범 요청: 상황 파악 → 계획 → 필요한 코드 수정 → PR. 머지는 임재범이 진행한다.
목표는 **카메라 검출 상자 선택 → 잡기 시작 → 집어 들기**다.
놓기, 속도 상향, 캘리브레이션 재설계는 이번 수정 범위가 아니다.

검토 기준은 `b2ce898304c598cb7937e4d6e921f2a00feac8f1`이다.
#561·#564·#565·#566·#568의 소프트웨어 사슬은 이 트리에 있다.
조회 당시 열린 #570은 보드·계약 설명 정정이고, #397은 ADR 변경이다.
이번 PR은 두 PR의 파일을 수정하지 않는다.
마스터 PC의 컨테이너·worker·로컬 설정·실기 성공은 이 환경에서 확인하지 못했다.

## 발견한 결함

### 1. 서버가 보관하는 클릭 관측을 화면이 먼저 버린다

[선택 상태](../web/frontend/lib/selection.ts)의 기존 `live` 선택은 다음 검출 배열에
같은 ID가 없으면 `lost`가 된다. [페이지](../web/frontend/pages/index.tsx)는 배열이
갱신될 때마다 이 함수를 호출했고, 패널은 `lost`이면 시작을 막았다.
ID는 물체 추적 ID가 아니라 프레임의 행 주소이므로 같은 물체도 다음 프레임에서 바뀐다.
ROS 발행 주기와 웹 갱신 주기는 다르다. 계약상 웹 푸시는 기본 0.5초다.

반면 [DetectionRegistry](../src/rokey_p2/application/detection_registry.py)는 클릭 당시
ID를 보관하고, [HTTP 입장](../src/rokey_p2/api/pick_and_place_http.py)에서 TTL을 확인한다.
UI가 그 전에 선택을 지우면 서버의 클릭 창을 사용할 수 없다.

변경 전 실제 페이지와 합성 관측으로 재현한 출력:

```text
FAIL 다음 프레임 뒤에도 클릭 당시 ID만 보내며, 물체 선택 자체는 실행하지 않는다
Error: expect(element).toBeEnabled()
Received element is not enabled
```

### 2. 응답 대기 중 더블클릭이 두 요청을 보낸다

페이지에는 요청 중 잠금이 없었다. 서버의 `inflight` 입장 제한은 있으나,
불필요한 두 번째 요청이 거절되며 첫 요청의 진행과 오류 표시가 섞일 수 있다.

```text
FAIL 응답을 기다리는 중 중복 시작은 막고 런타임 중지는 보낼 수 있다
AssertionError: expected [ { …(2) }, { …(2) } ] to have a length of 1 but got 2
```

### 3. 테스트 통과와 배포 빌드 가능 여부가 달랐다

기존 [Compose](../compose.yaml)의 frontend context는 `web/frontend`뿐이어서
`../../shared`를 이미지에 넣을 수 없었다. [Next 설정](../web/frontend/next.config.js)은
alias만 선언하고 프로젝트 밖 TypeScript 컴파일을 허용하지 않았다.
shared가 있는 로컬에서도 production build가 실패했다:

```text
../../shared/types.ts
Module parse failed: Unexpected token (19:2)
> ] as const;
Import trace for requested module:
../../shared/types.ts
./lib/pickPlace.ts
./pages/index.tsx
```

기존 CI frontend 잡은 Vitest만 실행해 이 실패를 보지 못했다.

## 구현한 보완

1. **클릭 관측을 `captured`로 보관.** 현재 물체를 계속 추적한다는 `live`와 구별한다.
   다음 프레임의 ID·좌표·동일 라벨로 대체하지 않는다. 현재 영상은 계속 갱신되며
   다른 프레임 상자에 선택 표시를 옮기지 않는다. 사용자가 다시 클릭해야 새 ID로 바뀐다.
2. **서버 검증 유지.** 요청 본문은 `{detection_id}`뿐이다. TTL·캐시·후보 검증과
   인증·상태 게이트를 우회하지 않는다. 만료·미등록은 거절 후 재선택한다.
   물체를 옮겼다면 재선택하라는 안내와 선택 지우기를 제공한다.
3. **중복 전송 억제.** 요청 중 즉시 잠그고 원래 선택은 소비한다. 자동 재전송하지 않는다.
   런타임 중지는 독립적으로 호출할 수 있다. WS 연결이 없으면 신규 잡기를 막는다.
4. **202와 관측 분리.** 202는 접수 대기만 만든다. 해당 `task_id`를 관측하기 전에는
   다음 시작을 잠그며, 진행 칸에는 그 작업의 WS 보고만 표시한다. 다른 작업의 DONE을
   현재 요청의 완료로 그리지 않는다. 물체를 든 뒤 RUNNING 유지 계약도 그대로다.
5. **실습 문구 정정.** 화면 제목을 잡기 실습으로 맞추고, 서버 PLAN 경로에서
   불필요한 ‘후보를 아직 조회하지 않음’ 표시를 설명 문구로 바꾼다.
6. **배포 빌드 복구.** 저장소 루트 context에서 frontend와 shared만 허용하는
   Dockerfile 전용 ignore를 사용한다. 로컬 환경 파일·node_modules·빌드 캐시는 제외한다.
   Next 14의 `externalDir`와 `outputFileTracingRoot`를 설정하고 standalone의
   `web/frontend/server.js`, static, public 경로를 맞춘다.
7. **실제 이미지 검증을 CI에 추가.** frontend 이미지 build 후 네트워크 없는 컨테이너에서
   페이지를 조회한다. 로봇·ROS·운영자 토큰을 사용하지 않는다.

`captured`는 UI 내부 상태 추가이며 HTTP/ROS/shared 스키마 변경이 아니다.
[계약 §8](contracts/web-practice.md)의 ‘다음 프레임과 이어붙이지 않는다’는 원칙은 유지한다.
다만 기존 ‘사라짐=실행 불가’ UI에서 ‘원본 관측 보관+서버 TTL 검증’으로 동작을 보완하므로,
계약 문서 소유자는 #570 이후 §8의 선택 설명에 이 동작을 반영하면 된다.
보드·계약 문서는 이번 PR에서 함께 덮어쓰지 않았다.

## 검증과 한계

- [페이지 통합 테스트](../web/frontend/test/ControlPage.test.tsx): 실제 페이지·카메라 선택·
  패널·HTTP 클라이언트를 렌더하고 합성 telemetry와 fetch만 주입한다.
  프레임 변경, 동일 라벨의 새 ID, 중복 클릭, 독립 정지, 만료/미등록/미배선,
  202와 WS task_id 상관, 연결 끊김을 확인한다.
- 전체 프론트 Vitest, TypeScript가 포함된 `npm run build`, 기존 프록시 검사로 검증한다.
- 로컬 standalone 서버에서 `/`와 HTML에 포함된 JS/CSS 10개가 HTTP 200이었다.
  Docker 실행 파일이 없는 이 환경에서는 Docker 이미지 자체의 실행 검증을 CI에 맡긴다.
- Python 전체 테스트·아키텍처 검사·문서 링크·Compose 렌더는 기존 CI 게이트를 유지한다.
- 합성 UI 테스트와 웹 빌드는 **물리 파지 성공을 증명하지 않는다**.
  실기 조준, 패드 쓸림, worker 배포와 실효 파라미터는 별도 현장 확인이다.

## 실기 창을 늦추지 않는 인계

| 순서 | 담당 | 확인할 것 |
| --- | --- | --- |
| 코드 반영 | 임재범 | PR diff와 CI 확인 후 머지. #397과 무관 |
| 배포 창 | 마스터 PC 작업자 | 진행 중 회차가 끝난 뒤 frontend·web-api·vision에 머지 SHA 반영. 호스트 인터페이스·worker도 같은 계약인지 확인 |
| 실행 준비 | 한현준·마스터 PC 작업자 | 기존 승인된 speed/accel/force·작업공간 실효값, TTL, worker와 서비스 응답 확인. 실값은 로컬에만 유지 |
| 안전선 | 임재범·한현준 | 기존 계획의 사람 좌표 1회 파지 확인. 이 PR을 안전선 통과 증거로 사용하지 않음 |
| 웹 실습 | 운영자·QA | 상자 선택 → 다음 프레임 갱신 확인 → 잡기 시작 → 202 task_id → 같은 작업의 단계 보고 → 실제 집어 들기 확인 |

`place_pose_mm: null`인 1단계를 유지한다. 속도 상향·놓기 설정을 이번 회차의
새 선행 조건으로 추가하지 않는다. 미배선 503을 성공으로 바꾸거나 임의 수치로
메우지 않는다. worker가 없을 때는 구성만으로 항상 503이 나는 것은 아니며,
202 뒤 서비스 호출 실패가 런타임 실패로 보고될 수도 있으므로 양쪽을 확인한다.

## 참고와 후속 후보

- [검토 인계 절차](process/review-handoff.md)
- [클릭 파지 다음 계획](planning/web-click-grasp-next.md)
- [Next.js 14 standalone 문서](https://nextjs.org/docs/14/app/api-reference/next-config-js/output):
  프로젝트 밖 추적 경계와 static/public 수동 복사 근거.
- 레슨런 소유자 전달 후보: 단위 테스트만 통과한 변경이 Docker context와 production
  compiler 경계를 놓쳤다. 앱 페이지 통합 테스트와 이미지 build를 함께 유지해야 한다.

소급 내역: 기준 main의 클릭 선택·중복 전송·production build 결함을 재현했다.
마스터 PC 배포 시각과 실기 결과는 미복원이다.
반영 문서: 이 검토서. 다른 세션의 작업기록·보드·레슨런 원문은 수정하지 않았다.
