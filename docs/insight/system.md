# 시스템 한 장 — 교육 VLA를 P2 계약으로 읽기

교육 과정의 공식 주제는 음성으로 물체를 집어 옮기는 협동 로봇
어시스턴트입니다. 자료가 쓰는 이름인 VLA(Vision-Language-Action)는
모델 하나가 전부 하는 구조가 아닙니다. 다섯 단계가 이미 나뉘어 있고,
P2는 그 나눔을 스키마와 정책으로 고정합니다.

## 교육 단계와 P2 대응

교육 자료의 통합 파이프라인은 대략 이 순서입니다.

```text
웨이크워드 → STT → 키워드 추출
                ↓
         대상·목적지 (텍스트)
                ↓
YOLO 박스 + depth → 카메라 3D → hand-eye 변환 → 베이스 좌표
                ↓
         movej/movel + 그리퍼
```

같은 흐름을 P2 계약으로 바꾸면 아래가 됩니다. 화살표의 **출력 타입**이
핵심입니다.

| 교육 자료의 VLA 단계 | 교육 산출물 | P2 계약 | 최종 권한 |
| --- | --- | --- | --- |
| Natural Language | Whisper 텍스트 | STT adapter → 텍스트 입력 | 없음. 입력을 신뢰하지 않음 |
| Semantic Parsing | `[도구 / 위치]` 문자열 | LLM → `DecisionDraft` | `DecisionPolicy` |
| Scene Understanding | YOLO 박스·클래스 | Vision → `Evidence[]` | 스키마 검증. SDK 객체는 adapter 안 |
| Task Planning | JSON 예시 `pick_and_place` | 결정론적 정책 + allowlist | 사람 검토(`needs_review`) 가능 |
| Robot Execution | 스크립트의 movej/movel | `RobotControl` port | 안전 정지 lifecycle이 선행 |

교육 자료도 로봇 명령을 자유 문장이 아니라 JSON 형태로 적습니다.

```json
{
  "action": "pick_and_place",
  "object": { "color": "red", "type": "object" },
  "target": { "position": "right" }
}
```

이 예시가 P2에 주는 교훈은 필드 이름이 아니라 **실행 계층이 문장을
해석하지 않는다**는 점입니다. LLM은 초안만 만들고, 없는 물체를 지어내면
실패하며, 실제 모션은 별도 port가 담당합니다.

## 교육 코드가 이미 보여 주는 것과, 빠뜨린 것

보여 주는 것:

- 알고리즘(캘리브레이션, STT, YOLO)은 ROS 없이 파이썬으로 먼저 돈다.
- 통합 실행에서는 그 알고리즘이 ROS 노드·컨테이너로 포장된다.
- 검출 결과는 서비스 계약(`od_msg` 계열)으로 로봇 제어에 넘어간다.

빠뜨린 것 — P2가 메우는 구멍:

- 형식 위반을 `None`과 `print`로 삼키면 정상처럼 보인다.
- 학습 가중치·캘리브레이션 행렬·프롬프트에 버전이 없다.
- 다섯 터미널을 사람이 켜는 동안 안전 정지 순서가 없다.
- 화면이나 로그가 “방금 보낸 명령”을 로봇 상태로 착각할 수 있다.

P2의 불변 조건은 [`docs/architecture/overview.md`](../architecture/overview.md)에 있습니다.
요지만 반복하면, Vision은 `Evidence[]`, LLM은 `DecisionDraft`,
최종 수용은 `DecisionPolicy`, 실패는 `PipelineError`입니다.

## 10일 커리큘럼을 구현 순서로 읽기

과정은 하드웨어 → 좌표 → 검출 → 모션 → 음성 → 통합 시연입니다.
P2 저장소는 반대 방향에서 이미 시작합니다. 계약과 안전이 먼저 있고,
실제 카메라·모델·ROS는 `docs/planning/project-brief.md`가 채워진 뒤에 adapter로
붙습니다.

| 과정 일차의 의도 | P2에서 같은 일을 하는 위치 | 지금 하면 안 되는 일 |
| --- | --- | --- |
| 통신·장비 확인 | composition root의 설정 주입, 헬스 체크 | 코드에 장비 주소 하드코딩 |
| Hand-eye | domain 좌표 변환 + 버전 있는 산출물 | npy 파일을 저장소에 커밋 |
| YOLO 학습 | 오프라인 학습, `TraceContext`에 데이터·모델 버전 | 런타임에 학습, 가중치를 Git에 |
| DRL 모션 | `ports/robot.py` 뒤의 adapter | 공통 API에 데모 전용 동작 추가 |
| 웨이크워드·STT·LLM | 음성 port + 스키마 강제 | `/` split으로 의도 파싱 |
| 5터미널 통합 | launch/compose + 안전 정지 순서 | 수동 기동을 운영 절차로 고정 |

## 제품으로 아직 확정하지 않은 것

교육 데모는 공구를 집는 이야기입니다. 교육장에 놓은 검출 대상은
**플라스틱 토이 공구**이며, 클래스 이름(`hammer` 등)이 철제 공구라는
뜻은 아닙니다. P2 제품의 한 문장 문제, 카메라, 모델, 자동 실행 범위는
아직 미정입니다. 이 폴더의 매핑은 **경계를 어디에 둘지**를 고정하지,
공구 목록이나 YOLO 버전을 고정하지 않습니다.

다음으로 좌표 변환이 깨지면 나머지 AI가 전부 틀린 이유를
[calibration.md](calibration.md)에서 다룹니다.
