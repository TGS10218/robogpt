# docs/reference — 로컬 전용 참고자료 공간

학습 자료, 실습 패키지, 튜토리얼 코드를 AI 검토·정리용으로 내려놓는
공간입니다. 로컬에서 추가하는 파일은 `.gitignore`(`docs/reference/**`)로
무시됩니다. 단, GitHub 웹 업로드는 gitignore를 우회해 직접 커밋되므로,
웹으로 올린 자료는 추적 상태로 남습니다.

디렉토리 이름은 `DAY<차수>-<내용>` 형식을 사용합니다. 과정 전체를 아우르는
자료는 `DAY0-`으로 시작합니다.

- `DAY0-course-overview/` — 10일 커리큘럼 통합 강의자료
- `DAY1-corecode/` — 실습 코드 (캘리브레이션·음성·YOLO·모션 제어)
- `DAY1-environment-setup/` — 1일차 강의 노트 (환경·Docker·ROS2·통합 실행)
- `DAY2-vision-ai-robot/` — 검출·STT·LLM 연계와 강화학습 이론 (README 단일본)
- `DAY3-computer-vision/` — CV 태스크·모델 계열·트래킹 이론 (README 단일본)

AI 에이전트는 이 디렉토리를 통째로 읽지 않습니다. 먼저
[`docs/insight/`](../insight/README.md)의 P2 관점 정리를 보고, 원본에 가까운
숫자가 필요하면 교육 노트(`docs/study/corecode.md`, `docs/study/day01.md`)을
연 뒤, 그래도 부족할 때만 원본 파일 하나를 고릅니다 (CLAUDE.md·AGENTS.md 지침 참조).
`images/`, `downloads/`(zip·pdf), `data/` 캡처 이미지, `*.npy`, `*.pyc`, `*.tflite` 는
열지 않습니다.

## 사용 방법

1. 참고자료를 이 폴더 아래에 그대로 복사합니다. 형식 제한 없음 (코드, 노트북, 이미지, 모델 파일 등).
2. AI에게 경로와 원하는 작업을 알려줍니다.

```text
docs/reference/DAY1-corecode/Calibration_Tutorial/ 읽고 핸드-아이 캘리브레이션 흐름 정리해줘
```

## 왜 커밋하지 않는가

- 강의·실습 자료는 재배포 라이선스가 불분명할 수 있습니다.
- 모델 가중치, 노트북, 원본 미디어는 저장소 용량과 리뷰 부담을 키웁니다.
- 팀과 공유할 결과물(요약, 정리 문서)은 `inbox/` 또는 `docs/`에 추적 가능한
  형식(`.md`, `.pdf` 등)으로 별도 저장합니다.

주의: 원격(클라우드) 세션의 컨테이너는 세션 종료 시 회수되므로, 여기 올린
자료는 세션이 끝나면 사라집니다. 원본은 항상 로컬에 보관하세요.
