# CLAUDE.md

Claude Code는 이 저장소에서 **검토자 우선(Reviewer-first)**으로 동작합니다.
구현 요청을 받더라도 먼저 변경 범위와 아키텍처 경계를 확인합니다.

규범의 SSOT는 [`AGENTS.md`](AGENTS.md)이며, 이 문서는 Claude Code용 읽기 순서와
리뷰 절차만 보완합니다.

## 먼저 읽을 문서

경로는 **마크다운 링크로** 적습니다. 백틱으로만 적은 경로는 대상이 사라져도 CI
링크 검사가 잡지 못합니다([`AGENTS.md`](AGENTS.md) 「링크 검사가 못 보는 것」).

1. [`AGENTS.md`](AGENTS.md) — 저장소 공통 규칙과 Ponytail 사다리
2. [`README.md`](README.md)
3. [`docs/planning/milestones.md`](docs/planning/milestones.md) — **지금 어디까지
   왔는가.** 태그·단계·수치를 문서나 티켓에 쓸 때는 기억이 아니라 이 표에서
   복사합니다([레슨런 09-05](docs/lessons/0905.md) §15-4)
4. [`docs/architecture/overview.md`](docs/architecture/overview.md)
5. [`docs/transfer-p1/p1-manifest.md`](docs/transfer-p1/p1-manifest.md)
6. [`docs/process/review-handoff.md`](docs/process/review-handoff.md)
7. 변경 대상과 가장 가까운 테스트

텍스트 파일을 먼저 읽고, PDF·이미지·영상은 시각 정보 자체가 필요한 경우에만
후순위로 확인합니다.

## 쓰기 전에 — 이 문서를 내가 고쳐도 되는가

세션이 여럿이라 같은 파일에 절이 둘 생깁니다(2026-09-05 저녁 레슨런 §15 가 두
세션에서 따로 쓰였습니다). **문서를 고치기 전에 소유자를 먼저 봅니다** —
[`AGENTS.md`](AGENTS.md) 「소급은 문서의 소유자만 씁니다」의 표입니다.

- 소유자가 아니면 고치지 않고 **후보를 한 줄로 보고**합니다(파일·절·한 줄 요지).
- 경로를 옮기거나 이름을 바꾸는 변경은 [`AGENTS.md`](AGENTS.md) 「경로를 옮기는
  PR」을 따릅니다 — 이동과 문장을 한 PR에 섞지 않습니다.
- 결정이 필요하면 스스로 정하지 않습니다. **전결과 4인 합의를 가르는 기준**은
  [`AGENTS.md`](AGENTS.md) 「결정 절차」이고, 애매하면 권고 하나를 붙여
  작전(클로드)를 거쳐 임재범에게 올립니다. 엔지니어링 미결정은
  [작전 계획 §2-1 결정 큐](docs/planning/operation-plan-2026-09-04.md)에,
  미확정 **제품 요구사항**은
  [`docs/planning/project-brief.md`](docs/planning/project-brief.md) 결정표에
  둡니다.
- 4인 합의 전에는 계약 문장을 본문에 쓰지 않고 `> [!WARNING]` 블록에
  **`4인 합의 대기`** 로 표시한 제안으로만 둡니다.
- **직접 확인하지 못한 주장은 사실로 승격하지 않습니다.** 남의 결론을 내 문서로
  옮길 때 원문을 봅니다. 못 봤으면 같은 `> [!WARNING]` 블록에 **`원문 미확인`** 으로
  두고 누가 읽은 것인지 적습니다. 인용 검증 네 단계와 **티어별 증적 요구**(1 문서 ·
  2 가상 · 3 실기 · 4 안전)는 [`AGENTS.md`](AGENTS.md) 「주장과 증거」입니다.
- **이미 결정된 주제에 대해 지시문·판단·권고를 내기 전에 그 결정 행을 `grep` 합니다 —
  기억으로 답하지 않습니다.** 특히 **내가 오늘 쓴 것일수록** 그렇습니다. 방금 쓴 것은
  「안다」고 착각해서 확인을 건너뛰게 되고, 대화가 길어지면 내가 쓴 문장이 맥락에서
  밀려납니다. 09-07 에 이것으로 세 번 틀렸고 **셋 다 `grep` 한 번이면 잡혔습니다**
  ([레슨런 0907](docs/lessons/0907.md) §11). 로봇 안전·정지·권한·배포 주제는 예외 없습니다.
- **조사·설계를 시작하기 전에 [레슨런 키워드 색인](docs/lessons/README.md)에서
  키워드 하나를 골라 그 절만 읽습니다.** 새로 재려는 값을 우리가 이미 잰 적이
  있습니다([레슨런 0906](docs/lessons/0906.md) §23).

## 현재 상태 파악 (마스터 PC 관련 작업이면 먼저)

**마스터 PC 에서 켠 세션이면 첫 명령은 시작 선언입니다** — `whoami; hostname;
git -C ~/ROKEY_P2_B2 log --oneline -1` 을 찍고, 작업자 이름과 세션 이름
(마스터(클로드) / 마스터(클로드2))을 작업 기록 첫 표에 적습니다. 팀원 넷이 같은
기계를 쓰므로 누가 앉았는지 모르는 기록은 판정 근거가 못 됩니다. 이어서
`ros2 node list`·`docker ps` 로 남이 띄운 것을 확인합니다([`AGENTS.md`](AGENTS.md)
「마스터(클로드)」).

로봇·RealSense·GPU·bag은 **마스터 PC에만** 있습니다. 원격 세션과 노트북에서는
ROS를 띄울 수도, bag을 재생할 수도, 이미지를 빌드할 수도 없습니다. 그래서
"그게 됐던가"의 답은 커밋이 아니라 아래 두 곳에만 있습니다.

- [`docs/operations/master-pc-status.md`](docs/operations/master-pc-status.md)
  — **현황.** 커밋에 남지 않는 대화형 작업의 결과. 현재 `model_version`,
  판정 상태, 열려 있는 것, 되돌림 지점. **이 문서부터 읽으면 중복 조사를
  안 합니다.** 파일 이름에 날짜가 없습니다 — **이것이 항상 현황**입니다.
  날짜별 경위는 같은 폴더의 `archive/MMDD-status.md` 이고
  **지난 날짜의 모델 서술은 그날의 사실**입니다.
- [`docs/operations/master-pc-runbook.md`](docs/operations/master-pc-runbook.md)
  — 이 기계에서 **무엇을 어떻게 하는가.** 되풀이되는 절차와 함정입니다.
  기계를 직접 만질 때만 필요합니다.
- [`inbox/주제/마스터PC-작업기록/`](inbox/주제/마스터PC-작업기록/README.md)
  — 개별 작업의 명령과 출력 원문. 위 문서가 요약이고 이쪽이 근거입니다.
  필요한 판정 하나만 골라 읽고 폴더 전체를 훑지 않습니다.

- [`docs/hardware/doosan-robot2-source.md`](docs/hardware/doosan-robot2-source.md)
  — **두산 드라이버 소스 감사.** 마스터 PC 에 업스트림 클론이 상주합니다:
  **`/home/rokey/reference/doosan-robot2-jazzy`**(`DoosanRobotics/doosan-robot2`
  `jazzy` @`816ecb5`), 빌드본은 `~/cobot2_ws/src/doosan-robot2`(포크, 3줄 차이).
  **「드라이버가 실제로 무엇을 하는가」는 매뉴얼이 아니라 이 문서와 그 클론이
  답합니다** — 둘은 어긋날 수 있고(예: `stop_mode` 0), 어긋나면 그 자체가 안건입니다.
  인용은 반드시 `파일:줄 @816ecb5` 로 — 업스트림이 갱신되면 줄이 밀립니다.
  하드웨어 사양·정지 범주·알람 뜻은 제조사 매뉴얼 쪽인
  [`docs/hardware/doosan-m0609-rg2.md`](docs/hardware/doosan-m0609-rg2.md) §7 입니다.

가중치·데이터셋 파일 자체는 저장소에 없습니다(정책). sha256만 있습니다.

## Ponytail 검토

- [`AGENTS.md`](AGENTS.md)의 Ponytail full 사다리를 구현과 리뷰에 적용합니다.
- 기존 코드·표준 라이브러리·현재 의존성으로 해결할 수 있는지 먼저 확인합니다.
- 요청하지 않은 추상화와 미래용 scaffold는 결함 후보로 지적합니다.
- 복잡도를 줄이더라도 검증, 보안, 오류 처리, 접근성, 하드웨어 안전, 상태 잠금,
  telemetry 분리와 계약 테스트는 제거하지 않습니다.

## docs/reference 참고자료 — 토큰 절약 지침

`docs/reference/`는 교육 실습 자료 원본 보관소입니다. 질문에 답할 때는
[`docs/insight/`](docs/insight/README.md)를 먼저 읽고, 원본에 가까운 숫자·절차가
필요하면 아래 교육 노트를, 그래도 부족할 때만 해당 원본 파일 하나를 고릅니다.
디렉토리 전체를 훑어 읽지 않습니다.

- `docs/insight/`: 교육 자료를 P2 계약·이전 목록으로 다시 쓴 정리
- `docs/reference/DAY0-course-overview/`: 과정 전체 통합 강의자료(README.md 단일 문서) — 10일 커리큘럼, 네트워크/DIO 구성, RealSense D435i 스펙, Modbus 이론(RTU/TCP 비교·상태 비트), Eye-in-Hand 체인룰 수식, YOLOv11·Roboflow·YOLO-World/YOLOE, 음성 파이프라인, 통합 아키텍처 다이어그램
- `docs/reference/DAY1-corecode/`: 실습 코드 4모듈 — hand-eye 캘리브레이션(OpenCV·RealSense·두산 posx), 음성 파이프라인(openWakeWord·Whisper·GPT-4o 키워드 추출), YOLO 학습/추론, 두산 모션 제어 노트북(movej/movel·힘제어·OnRobot RG2 Modbus). 요약: `docs/study/corecode.md`
- `docs/reference/DAY1-environment-setup/`: 교육 사이트 크롤링본(1일차, README.md 단일 통합본) — 네트워크·환경 구축, Docker/NVIDIA Toolkit 컨테이너 구성, ROS2 Jazzy/CycloneDDS 설정, 캘리브레이션·음성·pick&place 통합 실행 절차. 요약: `docs/study/day01.md`
- `docs/reference/DAY2-vision-ai-robot/`: 검출·STT·LLM 연계와 강화학습 이론 (README.md 단일본). insight 전용 문서는 없음
- `docs/reference/DAY3-computer-vision/`: CV 태스크·모델 계열·트래킹 이론 (README.md 단일본). insight 전용 문서는 없음
- `images/`, `downloads/`(zip·pdf), `data/` 캡처 이미지, `*.npy`, `*.pyc`, `*.tflite`는 열지 않습니다.

## 작업자별 세션 가이드

팀원 개인 작업이나 특정 산출물(발표자료·브리핑 대본 등)을 다룰 때 에이전트가 참고할 세부 가이드는 공통 불변 규칙과 분리하여 개인 공간에 둡니다.

- 이원호 님 발표자료·브리핑·비기술 산출물 작업: [`inbox/개인/이원호/에이전트-가이드.md`](inbox/개인/이원호/에이전트-가이드.md) 참조.
- 작전 자리(대화에서는 「작전장교」·「부관」)로 불렸을 때: **09-09 부터 이 자리는 커서(Grok)이 겸한다.** 수신 `작전(클로드)` 펜스는 쓰지 않는다. 형식은 [`AGENTS.md`](AGENTS.md) 「지시문」. **코드를 쓰지 않고**, 지시문은 수신자 제목(`### ▣ 맥마클2에게`, 전달자가 부르는 이름) 아래 헤더 한 줄(`[커서(Grok) → 마스터(클로드2) | 전달: <전달자> | T번호 | 시각]`)로 시작하며, 결정은 권고 하나와 함께 임재범에게 올립니다. 헤더가 없는 문장은 전달자의 지시입니다.
- 머지 대행을 지명받은 개발(클로드) 세션: 커서(Grok) 비활성(09-05) 뒤 머지는 임재범이 직접 하거나 지명한 개발(클로드)가 대행합니다. 조건과 기록 형식은 [`AGENTS.md`](AGENTS.md) 「역할 승계」. 조건 밖(CI 빨강·충돌·큐 순서 밖)이면 머지하지 않고 임재범에게 한 줄 보고합니다.

레거시 컨테이너 감사 덤프는 **grep 대상이지 통독 대상이 아닙니다.** 특정 패키지나
경로를 확인할 때만 `grep`으로 해당 줄을 뽑고, 파일을 통째로 읽지 않습니다.

- `docker/legacy-inspect.json`, `docker/legacy-apt.txt`, `docker/vision.lock.txt`

`docker/legacy-diff.txt`(약 40,000줄)는 **`main` 에 없습니다.** `origin/work/hhj`
의 `1761193` 에만 있고 머지된 적이 없으니 찾지 마십시오.

## 핵심 경계 요약 (상세: AGENTS.md)

- `domain`: Pydantic 외 provider SDK·웹·DB 의존성 금지
- `ports`: Protocol 계약만 정의, 구체 구현 금지
- `application`: ports를 조합하되 adapters를 직접 생성하지 않음
- `api`: FastAPI와 인증을 소유하고 application 결과를 HTTP로만 변환
- `adapters`: 외부 SDK 의존성의 유일한 진입점
- 최종 판정은 `DecisionPolicy`가 담당하며 LLM은 `DecisionDraft`만 생성
- 실패는 `PipelineError`로 명시하고 정상 결과로 대체하지 않음.
  fail-closed와 로봇 안전 정지는 같은 조치가 아님 (`AGENTS.md`)
- runtime 정지는 P1에서 계승한 안전 순서를 바꾸지 않으며 실패 시 idle 미전환
- 웹 로봇 관제는 allowlist 명령만 허용하고 실제 관측값과 전송 명령을 분리
- 주사위·프로젝트 전용 demo는 공통 runtime에 넣지 않음

## 리뷰 우선순위

1. 비밀정보·원본 데이터·개인 경로·내부 IP·실제 캘리브레이션 값이 포함됐는가
2. 출력 스키마와 정책 게이트를 우회하고 LLM 출력을 직접 실행하는가
3. provider 구현이 `domain`/`application`으로 누출되는가
4. fake와 실제 provider의 계약이 달라지는가
5. 모델·프롬프트·데이터·전처리 버전 추적이 누락되는가
6. 테스트가 live API·실기 하드웨어·우연한 모델 응답에 의존하는가
7. P1의 refactor 계약을 옮긴다는 이유로 검사·슬롯·실린지 결합이 다시 들어왔는가
8. 더 작은 기존 해법이 있는데 새 계층·의존성·설정·미사용 fallback을 추가했는가
9. ROS 메시지·서비스 계약에서 `None` 을 표현할 수 없는 필드의 센티넬 규약(예: `width_m <= 0` 의 뜻), 하드웨어 **사양 범위의 상한과 하한**(예: RG2 `force_n` 3~40 N — 상한만 검사하면 하한 밖 값이 그리퍼로 갑니다), 같은 이름의 필드가 두 계약에서 다른 뜻인지(`GraspCandidate.width_m` ↔ `GripperCommand.width_m`), 평행 그리퍼 180° 대칭 처리 주체가 계약에 적혀 있는가, 아니면 구현마다 다르게 해석되는가
10. **안전 경로의 오류 처리 자체가 실패할 수 있는가** — 09-07 16:11:52 에 `robot_control_node` 가 **「정지가 실패했다」는 응답을 로그로 찍다가 죽었습니다**(`log = …info if success else …error` — rclpy 는 호출 지점마다 severity 를 캐시합니다, [#380](https://github.com/jaebeom/ROKEY_P2_B2/pull/380)). **성공 경로에서는 안 나고 실패 경로에서만 나는 결함**이라 정상 시험을 아무리 돌려도 안 잡힙니다. 조건부 로거·조건부 포맷·실패 분기의 문자열 조립처럼 **「실패를 보고하는 코드」를 성공 경로와 같은 눈으로 보고 있는지** 확인합니다.
11. 좌표 변환이 관측 `header.stamp` 시점의 TF 를 조회하는가, 최신 시각(`Time(0)`)을 조회해 진동·지연이 좌표에 섞이게 두는가

리뷰 결과는 재현 방법, 영향 범위, 수정 방향(최소 구현 기준)이 있는 구체적
항목으로 남깁니다. 미확정 제품 요구사항은 결함처럼 단정하지 말고
`docs/planning/project-brief.md`의 결정 항목으로 분리합니다.
