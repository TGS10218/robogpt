# 문서 안내

에이전트 공통 규칙은 저장소 루트 [`AGENTS.md`](../AGENTS.md)가 SSOT입니다.
Claude Code 읽기 순서와 리뷰 절차는 [`CLAUDE.md`](../CLAUDE.md)입니다.

루트 [`README.md`](../README.md)에 종류별 디렉터리 트리가 있습니다.
아래는 같은 계층의 읽는 순서와 용도입니다.

## 읽는 순서

| 순서 | 문서 | 용도 |
| --- | --- | --- |
| 0-b | [planning/0906-pm-project.md](planning/0906-pm-project.md) | **0906-pm 프로젝트** — 도착 스크럼(오전 결과)·오후 작전 순서·착수 조건·예상·저녁 보고 카드 |
| 0-a | [planning/project-0906.md](planning/project-0906.md) | **9/6 프로젝트** — 학습장 하루 계획: 팀원 오전 체크리스트(M13·M14·M16 관측)·역할·임재범 브리핑 카드 |
| 0-c | [planning/grasp-practice-plan-2026-09-08.md](planning/grasp-practice-plan-2026-09-08.md) | **잡기 실습 계획** — 실습(트랙 A)과 시연 목표(트랙 B)를 가른 순서·게이트·시연 범위 |
| 0 | [planning/milestones.md](planning/milestones.md) | **마일스톤 현황판** — M0~M19·태그·Phase 를 한 표로. 우리가 지금 어디인지 먼저 여기서 |
| 1 | [planning/project-brief.md](planning/project-brief.md) | 구현 전에 답해야 할 제품·장비 질문 |
| 1-a | [planning/project-proposal.md](planning/project-proposal.md) | 단계형 프로젝트 제안 — 한 문장 목표·6단계 사다리·3.5단계 컨베이어(4인 합의 전) |
| 2 | [architecture/overview.md](architecture/overview.md) | 계층, 데이터 흐름, 실패 원칙 |
| 2-1 | [hardware/doosan-m0609-rg2.md](hardware/doosan-m0609-rg2.md) | 로봇·그리퍼에서 **확인된 값과 미확인 값**. DSR 서비스·`posx` ZYZ 규약·정지 경로 |
| 2-2 | [hardware/doosan-robot2-source.md](hardware/doosan-robot2-source.md) | 두산 `doosan-robot2` jazzy 소스 참고 사본(`~/reference`, 업스트림 `816ecb5`)과 포크 3줄 차이 · 서비스/토픽 이름 · 정지(`move_stop` 래퍼 부재)·`jog`·상태·알람·복구·기동 시퀀스의 파일:줄 색인 |
| 3 | [policy/evaluation.md](policy/evaluation.md) | golden set과 품질 지표 |
| 4 | [policy/security-data.md](policy/security-data.md) | 비밀·미디어·개인정보 기준 |
| 5 | [transfer-p1/p1-manifest.md](transfer-p1/p1-manifest.md) | P1에서 선택 이전한 것과 제외한 것 |
| 6 | [transfer-p1/p1-lessons.md](transfer-p1/p1-lessons.md) | P1 문제와 P2 예방 설계·회귀 테스트 |
| 7 | [architecture/web-robot-control.md](architecture/web-robot-control.md) | 웹 로봇 관제 상태·API·구현 순서 |
| 8 | [architecture/ros2-workspace.md](architecture/ros2-workspace.md) | ROS2 패키지 골격과 노드·토픽 경계 |
| 8-a | [architecture/infrastructure-topology.md](architecture/infrastructure-topology.md) | **인프라 토폴로지** — 마스터 PC 에 실제로 무엇이 어디서 도는가: 장비 연결·호스트 워크스페이스 셋·컨테이너 일곱·도메인 60/160·포트·클릭 한 번의 호출 사슬·설정과 실측값의 자리. 각 절에 「다시 재는 법」 명령 |
| 9 | [process/review-handoff.md](process/review-handoff.md) | Claude Code 검토 순서와 핵심 질문 |
| 9-a | [`process/agent-devops-2026-09-07.md`](process/agent-devops-2026-09-07.md) | 09-06 밤 문서 감염 사고의 분해와 그 결과 생긴 규범 — 승격·인용 검증·티어·문서 분류. 임재범 결정 다섯은 §4 |
| 10 | [insight/](insight/README.md) | 교육 자료의 P2 관점 정리 — 파이프라인·캘리브레이션·인식·실행·환경·이전 목록 |
| 11 | [process/ponytail-audit-2026-08-28.md](process/ponytail-audit-2026-08-28.md) | 최초 최소화 감사 결과와 보호 경계 |
| 11-e | [audit/](audit/README.md) | **감사 기록** — 원격 코드 대조·재현. 실기 GO가 아님. E2E 파지 정합성(`0eb0ed7`) |
| 11-a | [lessons/0904.md](lessons/0904.md) | 09-04 레슨런 — 그날의 사고와 재발 방지 규칙 |
| 11-b | [lessons/0905.md](lessons/0905.md) | 09-05 레슨런 — `v0.5.0` 전후의 사고와 재발 방지 규칙 |
| 11-d | [lessons/0906.md](lessons/0906.md) | 09-06 레슨런 — 학습장 현장일: 무인 가동·`initial_reset`·교육장 스크립트 즉시 이동·estop 경로·실기 `jog` 503·정정 PR 중복 · 매뉴얼↔소스(§20) · 밤 구간 §21~§43(세션 넷) |
| 11-c | [lessons/master-pc.md](lessons/master-pc.md) | 마스터 PC 작업기록 52건을 한 표로 훑은 레슨런 색인 — 함정 98행, 되풀이된 것 다섯, 원인 미확정 목록 |
| 12 | [operations/master-pc-spec.md](operations/master-pc-spec.md) | 교육장 마스터 PC 관측 사양 (배포 확정 아님) |
| 12-a | [operations/field-sop.md](operations/field-sop.md) | 현장 하드웨어 세팅·실측 행동 계획서 — 공구 배치(M13)·자 실측(M14)·실로봇(M16) R&R·트러블슈팅 |

## 종류

| 종류 | 디렉터리 | 내용 |
| --- | --- | --- |
| 설계 | [`architecture/`](architecture/overview.md) | 계층 불변 조건, 웹-ROS 2평면, 관제 API, ROS2 골격 |
| 계획 | [`planning/`](planning/milestones.md) | 마일스톤 현황판, 작전 계획·결정 큐, 프로젝트 제안, 제품 미결정, Phase·릴리즈 |
| 정책 | [`policy/`](policy/security-data.md) | 보안·데이터, 평가 지표 |
| 이전 | [`transfer-p1/`](transfer-p1/p1-manifest.md) | P1 계승 범위와 반면교사 |
| 절차 | [`process/`](process/review-handoff.md) | 검토 인수, inbox 규칙, 감사, 코드 검토 |
| 감사 | [`audit/`](audit/README.md) | 원격 코드 대조·재현 기록 (실기 GO 아님) |
| 현장 | [`operations/`](operations/master-pc-spec.md) | 교육장 관측 사양 |
| 레슨런 | [`lessons/`](lessons/0905.md) | 우리 사고에서 뽑은 규칙 |
| 교육 노트 | [`study/`](study/corecode.md) | 강의 요약 |
| 결정 | [`adr/`](adr/0001-web-robot-control-foundation.md) | 승인된 ADR |
| 초안 | [`rfc/`](rfc/0001-yolo26-vision-engine.md) | 확정 전 RFC |
| P2 재해석 | [`insight/`](insight/README.md) | 교육 자료를 계약 관점으로 다시 씀 |
| 원본 | [`reference/`](reference/README.md) | 교육 실습 자료 (로컬) |

협업 자료: [`process/inbox.md`](process/inbox.md) — 팀 자료를 올리는 위치, 주제 폴더 운영,
허용 형식과 정식 문서로 옮기는 기준

학습 자료: [`insight/`](insight/README.md) — `docs/reference`와 교육 노트를
P2 계약·이전 목록 기준으로 다시 쓴 정리. 원본보다 여기를 먼저 읽습니다.

학습 자료: [`study/corecode.md`](study/corecode.md) — `docs/reference/DAY1-corecode`
실습 패키지(캘리브레이션·음성·YOLO·모션 제어)의 교육 노트. 원본에 가까운 요약.

학습 자료: [`study/day01.md`](study/day01.md) — 1일차 스터디
(`docs/reference/DAY1-environment-setup`) 정리: 시스템 통합 구조,
Docker/GPU 컨테이너, ROS2 미들웨어 설정, 통합 실행 절차

학습 자료: [`study/grasp-algorithm.md`](study/grasp-algorithm.md) — 파지 경로를
한 장으로. 노드·토픽·서비스 그림과, 책상 빼기부터 점수까지의 단계. 계약이 아님

학습 자료: [`study/grasp-algorithm-evolution.md`](study/grasp-algorithm-evolution.md)
— 그 경로가 합성 도형·A1 bag·웹 클릭 실패를 거쳐 지금 뼈대+40 mm 가 된 이유.
한현준 세션의 수정 지시와 재현 미리보기. 계약이 아님

학습 자료: [`docs/reference/DAY2-vision-ai-robot/README.md`](reference/DAY2-vision-ai-robot/README.md)
— 검출·STT·LLM 연계 이론. insight 전용 문서는 아직 없음.

학습 자료: [`docs/reference/DAY3-computer-vision/README.md`](reference/DAY3-computer-vision/README.md)
— CV 태스크·모델 계열·트래킹 이론. insight 전용 문서는 아직 없음.

설계 기준: [`architecture/web-ros.md`](architecture/web-ros.md) — 웹-ROS 2평면 통합
아키텍처. 절마다 지위(계약/사실/계획)가 다르며 ADR과 충돌하면 ADR이 우선합니다.

구현 순서: [`planning/roadmap.md`](planning/roadmap.md) — Phase 0–4b와 릴리즈 v0.1.0–v1.0.0의 대응,
단계별 Gate

작전 계획: [`planning/operation-plan-2026-09-04.md`](planning/operation-plan-2026-09-04.md)
— 발표(09-11) 전 마지막 주의 자원 배분·마스터 PC 직렬 큐·일정·동결 규칙. 계약은 ADR·roadmap 이 소유

결정 기록: [`adr/0001-web-robot-control-foundation.md`](adr/0001-web-robot-control-foundation.md)
— 웹 로봇 관제를 P2 공통 기반으로 유지 (승인)

결정 기록: [`adr/0002-control-plane-execution-model.md`](adr/0002-control-plane-execution-model.md)
— 제어 평면 실행 모델 (rclpy × FastAPI). 결정 1~9 (승인)

결정 기록: [`adr/0003-robot-command-observation-contract.md`](adr/0003-robot-command-observation-contract.md)
— 로봇 명령·결과·관측 ROS 계약. `/rokey/robot/command`·`command_result`·`snapshot`,
  estop은 Trigger만, `stop`은 in-flight `home`/`jog`를 거절하지 않음 (승인)

검토 초안: [`rfc/0001-yolo26-vision-engine.md`](rfc/0001-yolo26-vision-engine.md)
— YOLO26 추론 엔진을 `detection_node`에만 두고 FastAPI 코어와 분리하는 Phase 2–3
계획. 계약이 아님. 확정 시 ADR.

검토 안건: [`inbox/주제/비전-그랩-분업/detection_node-YOLO-그랩-분업-안건.md`](../inbox/주제/비전-그랩-분업/detection_node-YOLO-그랩-분업-안건.md)
— `detection_node`의 YOLO(지각)와 그랩 기하를 같은 프로세스·다른 모듈로 나누는
분업 제안. 계약이 아님. 합의 후 구현 문서로 승격.

실행 절차: [`operations/phase1-5-runbook.md`](operations/phase1-5-runbook.md) — 교육장 현장 런북.
담당 배정(로봇 필요 항목은 한현준), 실제 명령, 떠나기 전 검증. 계약은
[`tests/fixtures/README.md`](../tests/fixtures/README.md)가 소유합니다.

결정이 확정되면 `docs/adr/NNNN-title.md` 형식으로 근거와 대안을 기록합니다.
