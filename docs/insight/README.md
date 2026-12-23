# docs/insight — 교육 자료를 P2 관점으로 다시 쓴 정리

`docs/reference/` 원본과 기존 교육 노트(`docs/study/corecode.md`,
`docs/study/day01.md`)을 읽고, **과정 일차가 아니라 시스템이 실제로
나뉘는 경계**로 재구성한 문서입니다. 강의 슬라이드를 다시 옮긴 것이
아니라, P2에서 무엇을 계약으로 남기고 무엇을 다시 쓸지를 적습니다.

원본은 로컬 참고자료입니다. 여기 문서는 Git에 추적합니다.

## 원본과의 관계

| 원본 | 기존 교육 노트 | 이 폴더에서 다루는 것 |
| --- | --- | --- |
| `docs/reference/DAY0-course-overview/` | (없음, README 단일본) | 10일 커리큘럼을 P2 파이프라인 계약으로 재해석 |
| `docs/reference/DAY1-corecode/` | [`docs/study/corecode.md`](../study/corecode.md) | 캘리브레이션·비전·음성·모션의 함정과 adapter 경계 |
| `docs/reference/DAY1-environment-setup/` | [`docs/study/day01.md`](../study/day01.md) | 네트워크·Docker·ROS2를 composition 문제로 재해석 |
| `docs/reference/DAY2-vision-ai-robot/` | (없음, README 단일본) | 검출·음성·LLM 이론. P2 계약은 [perception.md](perception.md) |
| `docs/reference/DAY3-computer-vision/` | (없음, README 단일본) | CV 태스크·트래킹 이론. 제품 온톨로지로 단정하지 않음 |

교육 노트는 원본에 가까운 요약입니다. insight는 그 위에 **판단**을 얹습니다.
숫자·함수명·레지스터가 필요하면 교육 노트를 보고, 그래도 부족할 때만 원본
파일 하나를 엽니다. `images/`, `downloads/`, `data/`, 가중치·바이너리는
열지 않습니다.

## 읽는 순서

1. [system.md](system.md) — 교육 파이프라인이 P2 계약과 어디서 같고 어디서 다른지
2. [calibration.md](calibration.md) — 픽셀이 로봇 좌표가 되는 수학과 검증 단위
3. [coordinate-transform.md](coordinate-transform.md) — 실습 곱셈과 `/tf` 조회. **실습 때 변환은 이미 끝나 있었다.** 로컬 URDF 를 고쳐 다시 시험한 것은 낭비
4. [perception.md](perception.md) — Vision evidence와 음성 intent는 draft일 뿐
5. [execution.md](execution.md) — 모션·그리퍼·allowlist·안전 정지
6. [environment.md](environment.md) — 다섯 터미널이 곧 배포 경계
7. [transfer.md](transfer.md) — 가져올 것 / 다시 쓸 것 / 가져오지 말 것

구현 전에 제품 질문이 남아 있으면 [`docs/planning/project-brief.md`](../planning/project-brief.md)가
우선입니다. 교육 데모 시나리오를 P2 제품으로 단정하지 않습니다.

## 이 정리에서 의도적으로 뺀 것

- 교육장 장비 IP, 개인 홈 경로, API 키 예시
- 설치 스크립트·다운로드 링크·슬라이드 이미지
- 과정 전용 클래스명(공구 목록)을 제품 온톨로지로 고정하는 문장
- corecode를 P2에 복사해도 된다는 암시

교육 코드는 하드웨어를 만져 보는 실습판입니다. P2 코드는
`ports`/`adapters` 경계에 맞춰 다시 작성합니다.
