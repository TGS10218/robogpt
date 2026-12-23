# 단계별 구현 계획과 릴리즈

> 상태: **합의**. 기준 문서 [`web-ros.md`](../architecture/web-ros.md)의
> 구현 순서를 정의합니다. 계약은 [`adr/`](../adr/)가 소유하고 이 문서는 순서만 정합니다 —
> 충돌하면 ADR이 이깁니다. 초안(단계형 프로세스 제안)을 레포 실상과 대조해 4가지를 보정했습니다:
> ① Phase 0 축소(인터페이스 대부분 기존재) + CI 정책 결정 분리
> ② **Phase 1.5 신설 — 교육장 데이터 수집** (없으면 Phase 2가 실제로 멈춤)
> ③ 스트리밍 평면 구현을 교육장(Phase 4)에서 홈 단계로 앞당김
> ④ Phase 4를 4a(카메라)/4b(로봇)로 분할 + 레거시 폐기 안전 체크리스트 명시
>
> **지금 어디 (09-10 18:4x KST)**: Phase 0·1·1.5·2·3·4a **완료**, **4b 진행 중**.
> 마지막 태그 **`v0.8.0`** (`e1c3ffe`, 09-08 23:02 KST, 임재범). `v0.9.0` 행은 없다.
> Release: https://github.com/jaebeom/ROKEY_P2_B2/releases/tag/v0.8.0
> `main` HEAD **`2606b37`**. `v0.8.0` 이후 first-parent **137** 커밋.
> 웹 클릭 잡기 **소프트웨어 사슬은 `main`**. **집힘이 아니다.** `v1.0.0` 은 안 찍는다.
>
> **09-10 체크 재확인.** 남은 `- [ ]` 일곱을 코드·작업기록과 대조했다.
> **올릴 수 있는 것은 큐 31의 코드 반뿐**이다(`#390`). 아래 여섯은 근거가 없어
> `[x]` 로 올리지 않는다 — 올리면 `v1.0.0` Gate 가 닫힌 것처럼 읽힌다.
>
> | 항목 | 결과 | 근거 |
> | --- | --- | --- |
> | `GetDetectionPose` ② 베이스 좌표 | `[ ]` 유지 | `.srv` 는 카메라 `Detection` 만. 파지 변환은 worker |
> | SIGTERM → estop 만 | `[ ]` 유지 | `create_app` 수명 훅이 `lifecycle.stop()` 을 안 부름. 미실측 |
> | 라이브 vs 골든 IoU | `[ ]` 유지 | 작업기록 0건. bag 회귀와 별개 |
> | E-Stop 관측 **코드** | **`[x]`** | `#390` · `has_robot_state` / `robot_state` |
> | E-Stop 시험 A~D | `[ ]` 유지 | 버섯 버튼 회차 0. Gate 는 여기 |
> | 웹 클릭 **집힘** E2E | `[ ]` 유지 | 09-10 12:47 기록 0회 |
> | 레거시 `docker commit`+`save` | `[ ]` 유지 | 아카이브 파일·sha256 없음 |
>
> [#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641) 은 `main` (`b47c8a6`).
> 수직 접근·벌림 +12 mm 는 [#642](https://github.com/jaebeom/ROKEY_P2_B2/pull/642) 로
> 제품 경로에 있다. 09-09 저녁 실습 4/4 를 웹 클릭 집힘으로 올리지 않는다.
>
> **09-09 실기.** 오전 T-SAFE R1~R4 실패, R5 보류
> ([1200 기록](../../inbox/주제/마스터PC-작업기록/2026-09-09_1200_T-SAFE-R1-R4-실기.md)).
> 저녁 교정 후 실습 **0/10 → 4/4** — 주범은 파지 알고리즘이 아니라
> 카메라 장착 **21 mm**. 원문은
> [#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641)
> (`main`). **웹 클릭 E2E 가 아니다.** URDF 는
> `ROKEY-SPARK/m0609_rg2_integration` (이 저장소 패치 첨부).
> 웹 16:00 미관측은 ROS 30 Hz 와 갈렸다
> ([기록](../../inbox/주제/마스터PC-작업기록/2026-09-09_1600_웹-미관측-고아노드-그리퍼-오프셋.md)).
> 19:00 기록은 그 세션의 미관측을 **토큰/origin/탭**으로 적는다. 16:00 스테일
> 조건과 같이 둘 수 있다. 상자는 WS `detections` 이지 MJPEG 픽셀이 아니다
> ([#634](https://github.com/jaebeom/ROKEY_P2_B2/pull/634)).
>
> 마스터 PC 현황 문서의 마지막 갱신은 **09-07** — 오늘 이미지가 `2606b37` 를
> 담는지는 그 파일로 단정하지 않는다.
>
> **09-07 에 4b Gate 의 절반이 닫혔다.** 09-06 에 「깨졌다」고 적었던 전제 — **소프트웨어 정지가
> 컨트롤러에 닿지 않는다** — 가 오늘 복구됐다. 큐 32 결정(임재범 12:1x) → 구현·머지(#359·#364) →
> 마스터 PC 재빌드·재기동(14:27·14:44) → **실기 다섯 회차**로 확인했다: 모션 중 웹 「정지」가 팔을
> **53 ms · 0.152°** 에 세우고, 강제 정지 레인(Trigger → `MoveStop(1)`)도 **51 ms · 0.174°** 로 같은 급이다
> (ADR 0002 결정 4 의 첫 실측). 고속에서도 선다 — 16.6°/s 에서 **62 ms · 0.494°**.
>
> **아직 안 닫힌 절반**: **물리 E-Stop 실기 가시성**(큐 31). 관측 **코드**는
> 09-08 [#390](https://github.com/jaebeom/ROKEY_P2_B2/pull/390) — `observe()` 가
> `get_robot_state` 를 읽고 웹은 6 = `EMERGENCY_STOP` 을 표시한다.
> 「폴링 미구현 · 필드 합의 대기」는 그 이후 거짓이다.
> 7122·E-Stop 가시성 시험 A~D 는 **아직 한 회차도 못 했다**.
>
> **그래서 정지 보증은 여전히 사람 + 물리 E-Stop 이다**(SOP §5). 「팔이 선다」와 「우리가 그것을
> 본다」는 다른 문제이고, 오늘 닫힌 것은 앞쪽뿐이다.
>
> 단계별 상태의 SSOT 는 [`milestones.md`](milestones.md) 이고 어긋나면 그쪽이 이깁니다.
> 이 문서의 체크 표시는 Phase 단위 요약입니다.

## 전체 흐름

```mermaid
flowchart LR
    P0["Phase 0<br/>계약·린트 기반<br/>(PC, ~반나절)"]
    P1["Phase 1<br/>웹 제어 평면 + 영속화<br/>(PC, fake)"]
    P15["Phase 1.5<br/>교육장 데이터 수집<br/>(실기, 로봇 점유 창)"]
    P2["Phase 2<br/>vision 컨테이너화<br/>+ 오프라인 회귀 + 스트림 평면<br/>(PC)"]
    P3["Phase 3<br/>adapters/ros + 가상 로봇<br/>estop 선점 검증 (PC)"]
    P4A["Phase 4a<br/>카메라 실기 결합<br/>(교육장, 로봇 불필요)"]
    P4B["Phase 4b<br/>로봇 E2E + 레거시 폐기<br/>(교육장 실기)"]
    P0 --> P1 --> P2 --> P3 --> P4A --> P4B
    P15 -.->|rosbag·골든·hand-eye| P2
    P1 -.->|병행 가능| P15
```

Phase 0~3은 하드웨어 없이 개인 PC에서 완결됩니다. Phase 1.5는 Phase 1과 병행
가능합니다(선후 무관, Phase 2 전에만).

**교육장 접근은 주중 상시입니다** (2026-09-02 확인). 초안은 "1회 ~1시간 방문"을
전제했지만 팀은 월–금 매일 옵니다. 실제 제약은 방문 횟수가 아니라 **로봇 점유 창**과
**카메라 점유**입니다. 그러니 실기 항목을 하루에 몰아칠 이유가 없고, 잔차가 나쁜
hand-eye를 그 자리에서 무리하게 확정할 이유도 없습니다 — 다음 점유 창에서 다시 뜹니다.

다만 방문 횟수와 무관하게 기한이 있는 항목이 하나 있습니다. **레거시 컨테이너
freeze**는 "다음 방문 전"이 아니라 "**누가 `yolo-detection` 컨테이너를 만지기 전**"이
기한입니다. 재시작·삭제되면 그 스냅샷은 다시 뜰 수 없습니다.

---

## Phase 0 — 공통 계약·아키텍처 린트 기반 (PC, ~반나절)

`rokey_p2_interfaces`(DetectionArray, VoiceIntent)는 이미 main에 존재하므로 실제 작업은 작다:

- [x] `GetDetectionPose.srv` 추가 (기준 문서 §2-2의 확정 계약)
- [x] `tests/test_architecture.py` `glob` → `rglob` 보정 + `services/stream_gateway`
      쓰기 금지 AST 린트 추가 (기준 문서 §6)
- [x] `compose.yaml`·`config/cyclonedds/cyclonedds.xml`·`.env.example` 실물화
      (기준 문서 §3 스켈레톤 그대로) + CI에 `docker compose config` 렌더 검사
- [x] **compose 참조 산출물 fail-fast 검사** (검증에서 확인: `docker compose config`는
      build context 파일 존재를 검사하지 않음): Dockerfile 6종, `config/` 3종,
      `src/rokey_p2/api/main_ros.py`, `docker/socket-proxy/haproxy.cfg` 존재를 CI에서
      렌더 전에 확인 — 없으면 명확한 exit code로 실패
- [x] `scripts/compose-up.sh` wrapper — `(--profile real) XOR (ROKEY_COMPOSITION=main_ros)`
      검사 (Compose는 활성 profile을 컨테이너 env에 주입하지 않아 entrypoint 검사 불가)

**결정 (v0.1.0)**: colcon 빌드는 로컬 게이트로 유지합니다. "CI는 ROS 없이 ruff+pytest만,
colcon은 로컬"(`docs/architecture/ros2-workspace.md`) 정책을 바꾸지 않으며, 근거는 아래 "Phase 0에서
주의할 것"의 마지막 항목, 실행 절차는 `docs/process/review-handoff.md`의 로컬 검증입니다.

**Gate**: 인터페이스 colcon 빌드 성공(로컬 또는 CI) + 아키텍처 린트 통과 +
`docker compose config` 양 프로파일(real 유/무) 렌더 성공.

## Phase 1 — 웹 제어 평면 + 영속화 (PC, fake 환경)

ROS 없이 `ROKEY_COMPOSITION=main`(fake adapter)으로 **Next.js ↔ FastAPI ↔ 정책
게이트 ↔ SQLite** 전 구간을 완성한다.

- [x] 신규 라우트: `GET /api/review-queue`, `POST /api/review-queue`(운영자 투입),
      `POST /api/review-queue/{id}/decision`, `GET /api/rules`,
      `POST /api/stream-session`(쿠키), `WS /api/ws/telemetry`(revision)
      — telemetry bbox는 Phase 2에서 같은 WS 엔벨로프 `detections`로 합류.
      투입 라우트는 Gate 재현에
      필요한 최소치이고, 큐 생산자(자동 enqueue) 결정은 열려 있음
- [x] 조회 토큰 도입 — `GET /api/rules`, `WS /api/ws/telemetry`에 이어
      `GET /api/runtime`·`GET /api/robot`도 `view_only`로 전환(`#51`).
      `tests/test_api.py`의 공개 조회 계약도 401로 바꿨고, `GET /api/health`만
      무인증으로 남는다. 조회 토큰은 `operator_only` 라우트를 열지 않는다
- [x] 승인 큐·규칙 저장소: 표준 라이브러리 `sqlite3` + WAL (기준 문서 §9-3) —
      재시작 시 `accepted` → `needs_reconfirm` 강등, 자동 resume 금지
- [x] frontend: same-origin rewrites(`host.docker.internal`), 명령 버튼 활성화는
      backend 응답 기준(§2-3 UI 규율) — `web/frontend` + CI `frontend` 잡

**Gate**: 브라우저에서 allowlist 명령 허용/422 차단, 승인 큐 승인→실행이
`RobotControlService.execute` 경유, **컨테이너 재시작 후 `needs_reconfirm` 강등 확인**.

curl Gate는 2026-09-02 마스터 PC fake 스택에서 통과했다 (`v0.2.0` / `7a4532a`).
`home` 200, `roll_dice` 422, 운영자 투입→승인 `executed`, 재시작 시 `accepted`만
`needs_reconfirm`(`needs_review` 유지). UI는 allowlist kind만 보내므로 422는 curl이다.
`GET /api/runtime`·`GET /api/robot` 조회 토큰은 `#51`에서 걸었다. 브라우저 409는
아직 재현하지 않았다 — curl로만 봤다. host 네트워크
`web-api`는 `127.0.0.1:8000`이라 Portainer Edge `0.0.0.0:8000`과 동시에 뜨지 않는다.

## Phase 1.5 — 교육장 데이터 수집 (실기, 로봇 점유 창) — **완료 (`v0.3.0` → `v0.4.1` 재채집)**

**Phase 2의 입력 데이터는 실물 카메라·로봇 없이는 만들 수 없다.** 마이그레이션
1~3단계(기준 문서 §7)를 이 방문에서 처리한다:

- [x] 구 yolo-detection 가동 상태에서 **rosbag 기록**: color/depth/camera_info
      (bag은 gitignore, sha256·보관 위치를 `tests/fixtures/README.md`에 기록)
      — 12건 채집, sha256 기록됨. 도구가 찍힌 10건이 2026-09-03 20:49 에 추가됐다
- [x] **골든 검출 JSON 채집**: 대표 이미지의 클래스·bbox·confidence·
      SrvDepthPosition 응답 → `tests/fixtures/` 커밋
      — **완료.** 09-04 M3 에서 8장(`--skip 30`, 589 프레임·검출 1,849) 채집
      → #141 → **`v0.3.0`(`5913fa5`)**. 같은 날 모델을 `ba841bc0b9bd+pt` 로 바꾸고
      골든을 **다시 채집**(#176) → 회귀 8/8 → **`v0.4.1`(`6f4bf52`)**. 계약은
      `tests/fixtures/README.md` 가 소유
- [x] **hand-eye 캘리브레이션 npy → 메타데이터 포함 YAML** 변환 →
      `config/calibration/` 커밋 (유실 시 물리 재캘리브레이션뿐 — 최우선)
      — `config/calibration/handeye_gripper2camera.yaml`
- [x] 레거시 동결: `docker inspect`/`pip freeze`/`dpkg -l`/`docker diff` 기록,
      마운트 밖 변경분 회수, `sudo chown -R` 정리 (§7의 1·3단계)
      — `docker/legacy-inspect.json`, `docker/legacy-apt.txt`,
      `docker/vision.lock.txt`. **`docker diff` 기록은 `main` 에 없다** —
      `origin/work/hhj` 에만 있고 머지된 적이 없다

**Gate**: bag 재생으로 로컬에서 토픽이 재현되고, 골든 JSON·캘리브레이션 YAML이 레포에 커밋됨.
**4개 중 4개 완료 (09-04).** 되돌림 지점은 `v0.4.0`(구 모델 골든·회귀).

## Phase 2 — vision 컨테이너화 + 오프라인 회귀 + 스트림 평면 (PC) — **완료 (`v0.4.1`)**

- [x] `docker/vision.Dockerfile` 성문화 (Phase 1.5의 freeze 스냅샷과 대조, 빌드 시
      버전 assert) — `docker exec` 설치 패턴 폐기
      — 범위 핀을 `vision.lock.txt` 실측값으로 바꾸고 `importlib.metadata` 로
      빌드 시점에 대조한다. 핀·lock·빌드 assert 세 곳이 어긋나면
      `tests/ci/test_vision_pins.py` 가 이미지를 빌드하지 않고 CI 에서 잡는다.
      이미지 빌드는 마스터 PC 에서 여러 번 검증됐다(M2 #143·#144, 재빌드 `71ec78e`,
      09-05 `606a2b39c6a4`)
- [x] `WS /api/ws/telemetry`에 관측 검출 합류 — 미관측은 `detections: null`,
      빈 배열은 "모델이 0건". `has_position=false`면 `position` 생략.
      fake composition은 getter를 넣지 않음. ROS `last_detections` 배선은
      Phase 3 `main_ros`
- [x] bag 재생 → 골든 JSON 회귀: 비교기를 코드로 커밋, 허용오차 명시
      (클래스 집합 일치, bbox IoU ≥ 0.95, confidence 차 ≤ 0.02)
      — `compare_detections.py` 8/8 exit 0 (#157·#161 → **`v0.4.0`**), 모델 교체 후
      재채집·재회귀 8/8 (#176·#179 → **`v0.4.1`**)
- [x] `GetDetectionPose` ① 카메라 좌표계 3D(depth+intrinsics) — 구현(P3-D), 라이브에서
      `success=True`, z 0.341 m (09-05 M14). **bag 으로는 검증할 수 없다**(stamp 가 녹화
      시각, 작전 계획 §2) — 라이브 전용. 자 대조는 09-06 M14
- [ ] `GetDetectionPose` ② 서비스가 베이스 좌표를 돌려준다 — **미구현.** 현행
      [`GetDetectionPose.srv`](../../ros2/rokey_p2_interfaces/srv/GetDetectionPose.srv)
      는 카메라 프레임 `Detection` 만. hand-eye YAML 을 이 서비스가 읽지 않는다
- [x] 파지 경로의 베이스 변환 — `RosPoseTransformer.to_base_frame` 이 `/tf` 를
      **관측 stamp** 에 조회한다 ([`transform.py`](../../src/rokey_p2/adapters/ros/transform.py),
      [#518](https://github.com/jaebeom/ROKEY_P2_B2/pull/518)). YAML 행렬을 읽지 않는다
      (`gripper` TCP vs `/tf` `tool0` 240 mm — 합성하면 그 오프셋이 두 번 들어간다).
      `Time(0)` 금지. 주체·시점은 파지 계약 §9-3(09-06 채택). **GetDetectionPose ② 가
      닫힌 것이 아니다**
- [x] **스트림 평면을 여기서 구현** (③ 보정): `stream-relay`(도메인 브리지) +
      `stream-gateway`(MJPEG, 쿠키) — bag 재생 입력으로 로봇 없이 개발·검증,
      glass-to-glass 사전 측정까지
      — 코드는 `services/stream_{gateway,relay}/rokey_p2_stream/`에 있고
      allowlist·drop-oldest·쿠키 계약은 테스트로 잠갔다. **bag 재생으로 브라우저에
      실제 프레임이 뜨는 것은 2026-09-03 19:01 에 확인됐다**(육안 캡처,
      `inbox/주제/마일스톤-스크린샷/`). glass-to-glass 는 라이브에서 **p95 59.7/60.3 ms**
      (09-05 M15b, #247 → `v0.6.0`)
- [x] **리소스 실측** — 검출 처리 지연 p95 **19.338 ms**, VRAM peak **287 MiB**(신 모델,
      #179). 예산(신선도 150~200 ms, VRAM 8 GB) 안이라 `cpuset`·모델 티어링 ADR 은 열지
      않는다. 파지 후보 산출 지연은 `GetGraspCandidates` 배선(트랙 A) 뒤에 잰다

**Gate**: 골든 회귀 통과 + 브라우저에서 bag 재생 영상이 MJPEG로 표시(관측 도메인 분리 확인).
**통과 (09-04).** 회귀 8/8 → `v0.4.0`, 모델 교체 뒤 재회귀 8/8 → `v0.4.1`. MJPEG 는 09-03
19:01 육안 확인. 그날의 측정과 단서는 [`phase2-gate.md`](../operations/phase2-gate.md).
`GetDetectionPose` ②(서비스가 베이스를 돌려줌)만 다음 Phase 로 넘어갔다.
파지 경로의 `/tf` 변환은 09-08 [#518](https://github.com/jaebeom/ROKEY_P2_B2/pull/518) 이 닫았다.

## Phase 3 — adapters/ros + 가상 로봇 + estop 선점 (PC) — **완료 (`v0.5.0`)**

- [x] **`mode:=virtual` bringup** — 컨테이너가 아니라 **호스트**에서 뜬다(`robot.Dockerfile`
      에 DSR 없음). 도메인 64 스모크 → 도메인 60 노드 11개, ERROR 0 (M6 #147, M8 09-04 밤)
- [x] `adapters/ros/robot.py`·`vision.py` + `api/main_ros.py` — `web-api` 가 `main_ros` 로
      돌고 웹 → 가상 로봇 home/jog/stop 통합 스모크 통과 (M9, #204). 계약 테스트는 fake 와
      같은 fixture
- [x] **estop 선점 검증** — 블로킹 모션 in-flight 중 `POST /api/runtime/stop` 즉시 진입,
      동시 JOG 409, 어댑터 estop 4.033 ms (M10 #227 → **`v0.5.0`**). `--blocking-kind home`
      은 `[200, 200]` — `MotionSlot` 이 어댑터 호출 반환 시점에 풀리기 때문이며 퇴행 아님
      (M10-e #239)
- [x] SIGTERM 시 컨테이너가 `stop_grace_period`(30s) 안에 종료 — M10-d
      `docker compose stop web-api` **0.54 s**, `Exited (0)`
      ([기록 §3-d](../../inbox/주제/마스터PC-작업기록/2026-09-05_0010_M10-estop-선점-실측.md)).
      가상 로봇. **이 숫자가 실팔 estop 이 아니다**(같은 기록 §4: 어댑터 ms 는 HTTP 왕복)
- [ ] SIGTERM 이 estop 만 부르는지 — **미실측.** `lifecycle.stop()` 은
      `POST /api/runtime/stop` 이 탄다. `create_app` 수명 종료 훅은 그것을 부르지 않는다.
      실기 정지는 09-07 웹 `stop`/`MoveStop` 경로로 쟀다(아래 4b)
- [x] `(--profile real) XOR (main_ros)` entrypoint 가드 — 구현(P3-R0). 실기 프로파일 전환은
      Phase 4b

**Gate**: 가상 로봇에서 웹 명령 실행·비상 정지 100%, estop 선점 테스트 통과.
**통과 (09-05 00:10, `v0.5.0` = `b5eacd6`).** 태그 본문이 범위를 한정한다 — 「제어 평면의
선점 계약이 코드에서 성립한다. 정지가 실기에서 듣는다는 뜻이 아니다.」 그 공백은 M16.
**09-06 실기 결과**: 그 단서가 현실이 됐다 — `v0.5.0` 의 estop 선점은 fake 의 `move_stop` 위에서 성립했고, 실기
래퍼(`DSR_ROBOT2.py`)엔 `move_stop` 이 없어 `_halt` 는 조그 정지만 보낸다([작업기록 2115](../../inbox/주제/마스터PC-작업기록/2026-09-06_2115_두산-워크스페이스-원문-1차-원라이너.md)).
ADR 0005 의 「`move_stop` 호출됨」 전제도 fake 에서만 참. Phase 3 의 「완료」는 **계약·선점 구조**에 한하고, 정지
경로는 4b 에서 다시 만든다(큐 30·32).

## Phase 4a — 카메라 실기 결합 (교육장, 로봇 점유 불필요) — **완료 (`v0.6.0`)**

- [x] RealSense 장치 패스스루(udev 심링크 `video-rs-color`·`video-rs-depth`), `rs-enumerate-devices`
      게이트 — 통과 (M11 #228·#239). **USB2 오삽입 fail-closed 는 미시험**(수단 없음, M11-g)
- [x] 프레임 stamp healthcheck — `frame_health.py`, camera `healthy` (T22 #250·#254).
      `hardware_reset` 워치독 실동작은 **미확인**
- [x] live 카메라 공구 4종 검출 — M13 09-06 은 3/4(`bolt` 0/900). M13b 09-07 2차:
      bolt/hammer/pliers **900/900**, screwdriver **892/900**(1차는 드라이버 471/900,
      180° 뒤). 판정: **4종 시연 가능**, 스크루드라이버는 방향 의존
      ([기록](../../inbox/주제/마스터PC-작업기록/2026-09-07_1156_M13b-4종검출-방향의존.md))
- [x] live `GetDetectionPose` 자 대조 — M14 09-06, `depth_scale` 0.001 자릿수 통과,
      중심 화소 z 최대 1 mm
      ([기록](../../inbox/주제/마스터PC-작업기록/2026-09-06_1236_M14-자실측-중심화소z-대조.md)).
      결정 25 현행 유지. **베이스 좌표 실측이 아니다**(서비스는 카메라 프레임)
- [ ] live 추론 vs 골든 JSON IoU 파리티 — bag 회귀(Phase 2 `[x]`)와 별개. 09-08 기준
      라이브 IoU 대조 **미실행**
- [x] glass-to-glass ≤ 200 ms — **p95 59.7/60.3 ms** (M15b #247 → **`v0.6.0`** = `9a4eaae`)

**Gate**: live 영상·검출·3D 좌표가 대시보드에서 확인되고 지연 예산 내.
**통과 (09-05 14:2x, `v0.6.0`).** 3D 좌표는 카메라 좌표계 z 까지(M14 부분 성립).
자 대조는 09-06 M14, 공구 4종 시연 가능은 09-07 M13b. 라이브 vs 골든 JSON IoU 는 미실행.

## Phase 4b — 로봇 E2E + 레거시 폐기 (교육장 실기) — **진행 중**

- [x] `mode:=real` bringup 관측(M16-0, 09-06 10:xx) → 실모션 b 변형(09-06 15:40 승인): **`home`·`stop` 동작
      확인**, `jog` 는 2/2 실패(503·자세 불변, 큐 28 — **자동 모드 가설은 09-06 밤 소스로 폐기**: `jog_cb :730-735` 에 모드 검사 없음). estop 소요(ms) **미측정**
- [x] **정지 경로 재작업 — 09-07 닫힘.** 큐 32 결정(임재범 12:1x) → 구현 [#359](https://github.com/jaebeom/ROKEY_P2_B2/pull/359)·[#364](https://github.com/jaebeom/ROKEY_P2_B2/pull/364) 머지 →
      마스터 PC `rokey_p2_ws` 재빌드(14:27) + `robot_control_node` 재기동(14:44) → **실기 5회차**.
      **09-06 까지 웹 정지는 로봇에 닿지도 않았다**(`_halt` → `jog(…,0)`). 지금은 닿고, 모션 중인 팔을 세운다.

      | 회차 | 경로 | 명령 시각 속도 | 정지 시간 | 정지 거리 |
      | --- | --- | --- | --- | --- |
      | F-1 | 정지 상태 `stop` | — | 응답 왕복 3.4 ms **(팔 정지 상태에서 — 이동 중엔 122~142 ms)** | 관절 불변 |
      | F-2 | `stop` → `MoveStop(2)` | 7.71°/s | **53 ms** | 0.152° |
      | F-2e | 강제 정지 → `MoveStop(1)` | 7.43°/s | **51 ms** | 0.174° |
      | F-2b | `stop` → `MoveStop(2)` | 16.55°/s | **62 ms** | 0.494° |
      | F-2be | 강제 정지 → `MoveStop(1)` | 15.30°/s | **60 ms** | 0.453° |

      **딸려 온 것 넷.** ⑴ **Trigger 레인이 모션 콜백 뒤에 줄 서지 않는다** — [ADR 0002](../adr/0002-control-plane-execution-model.md) 결정 4(estop 전용 lane)의 **첫 실측**이다.
      ⑵ **`MoveStop` 은 `stop_mode` 1 과 2 가 같게 동작한다**(두 속도 모두 한 샘플 안) → 큐 41 의 「값」 물음이 값으로 닫혔고, **남은 입력은 G-2 하나**다.
      ⑶ **응답은 다섯 회차 모두 관절이 선 뒤에 왔다**(+62~80 ms) → 「응답 = 정지」 금지의 숫자 근거.
      ⑷ **정지 거리는 속도보다 빠르게 는다**(네 점 지수 ≈ 1.43), 시간은 거의 안 는다(2.1 배 속도에 1.17 배).
      → **정지 거리로 시연 속도를 정한다**(큐 36 의 값 근거). 원문은 [#372](https://github.com/jaebeom/ROKEY_P2_B2/pull/372).

      **남은 것**: ② 관측(`robot_state`) 은 **아래 별도 줄** — **코드는 09-08 [#390](https://github.com/jaebeom/ROKEY_P2_B2/pull/390)**. 실기 A~D 는 0회 · ③ `jog` 는 원인 미확정이라 **시연 대본에서 제외**(큐 28 — 09-07 에 가설 셋이 전부 철회됐다: 연속 클릭·자동 모드·권한 미보유)
      · ④ `estop_entry.py` 응답 본문·진입 지연 · ⑤ ADR 0002 결정 4·0005 S5 문구 정정
- [x] **웹 클릭 → PLAN → 잡기 소프트웨어 사슬 — 09-08 `main`.**
      [`MoveLine.srv`](https://github.com/jaebeom/ROKEY_P2_B2/pull/510) · 유스케이스·워커·HTTP 입장
      ([#561](https://github.com/jaebeom/ROKEY_P2_B2/pull/561)) · OPERATOR DTO `detection_id` 만
      ([#564](https://github.com/jaebeom/ROKEY_P2_B2/pull/564)·[#568](https://github.com/jaebeom/ROKEY_P2_B2/pull/568)) ·
      화면 거절 `code`·1단계 칸([#565](https://github.com/jaebeom/ROKEY_P2_B2/pull/565)).
      클릭 선택 유지·프론트 이미지 빌드([#572](https://github.com/jaebeom/ROKEY_P2_B2/pull/572), `v0.8.0` **뒤** `main`).
      **한정**: 코드와 CI. **웹 클릭 실기 0회.** 계산 파지점 0회
      ([17:00 기록](../../inbox/주제/마스터PC-작업기록/2026-09-08_1700_잡기실습-파지조준-6회실패와-그것을-푸는-것.md)).
      worker 는 compose 서비스가 아님(`ros2 run rokey_p2_task pick_and_place_worker`).
      Git YAML `speed_ratio`·`accel_ratio`·`grip_force_n`·`workspace_bounds_mm` 는 `null` — 없으면 거절이 정답.
- [x] **E-Stop 관측 코드 (큐 31 코드 반).**
      09-08 [`#390`](https://github.com/jaebeom/ROKEY_P2_B2/pull/390) 으로 `main`.
      `observe()` 가 `get_robot_state` 를 읽고
      [`RobotSnapshot.msg`](../../ros2/rokey_p2_interfaces/msg/RobotSnapshot.msg) 의
      `has_robot_state` / `robot_state` 를 싣는다. 웹은 6 = `EMERGENCY_STOP` 을
      **표시할 필드**를 갖는다. 콕핏 TEACHING 잠금은
      [`#555`](https://github.com/jaebeom/ROKEY_P2_B2/pull/555).
      **이 상자는 코드다.** 버섯 버튼 Gate 는 아래 A~D 줄. 큐 43은 그대로다.
- [ ] **관측이 E-Stop 을 본다(큐 31 Gate) — `v1.0.0` 블로커 ①.**
      **09-07 16:03 에 확증된 것**은 그 시각의 콜백 경로가 비어 있었다는 것이다
      (`ROBOT_STATE`·`OnLogAlarm`·`Access control` 각 0줄, [#379](https://github.com/jaebeom/ROKEY_P2_B2/pull/379)).
      **물리 E-Stop 가시성 시험 A~D 는 그 뒤에도 0회** — 필드가 전선에 있는 것과
      버섯 버튼을 눌렀을 때 웹이 6 을 보인다는 것은 다르다. Gate 는 후자다.
      RT 토픽으로 재기동 없이 켜기는 09-07 E-1 로 불가(큐 34 ⓒ′).
- [x] 웹 정지·홈 → 실로봇 — 09-07 정지 경로(위 표, 51~62 ms). 홈은 M16 09-06.
      `estop 지연 ≤ 1 s` 는 이 실측으로 충족
- [x] 웹 그리퍼 열기/닫기 실로봇 — M17 09-07
      ([#432](https://github.com/jaebeom/ROKEY_P2_B2/pull/432)). 닫기 폭 회귀는 같은 날 16:11 수정
- [ ] E2E: 웹 클릭 잡기 → 실로봇 **집힘** — 09-10 기준 **0회**
      ([12:47 기록](../../inbox/주제/마스터PC-작업기록/2026-09-10_1247_잡기-기동-불가-런타임-failed-잠김-진단-복구.md)).
      소프트웨어 사슬은 위 `[x]` 줄. 09-09 오전 T-SAFE R1~R4 실패는 웹 클릭이 아니다
      ([1200 기록](../../inbox/주제/마스터PC-작업기록/2026-09-09_1200_T-SAFE-R1-R4-실기.md)).
      저녁 실습 4/4([#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641), `main`) 도
      웹 클릭이 아니다. 수직 접근·벌림 +12 mm 는 이후
      [#642](https://github.com/jaebeom/ROKEY_P2_B2/pull/642) 로 제품 경로에 있다.
      Pick 시퀀스는 도전 항목(작전 계획 §6)
- [ ] 7122·E-Stop 가시성 시험 A~D — **09-10 현재 0회.** 09-07 실기 창은 정지 실측(F 계열)에
      쓰였고, `#390` 이후에도 버섯 버튼 회차는 작업기록에 없다.
- [x] 레거시 롤백 리허설 1회 — M18 T29, 09-05 17:36, 1분 25초: 레거시 `exec`+리맵 기동·서비스 응답·`docker stop`·`vision` 복구.
      단서: 레거시 모델은 클래스 5개, 검출 실패를 `[0,0,0]` 으로 돌려줌
- [x] 레거시 3세션 연속 무사고 — 09-07 임재범 결정으로 충족 처리. 정의는 아래 절
      (1세션 = 하루 `vision` 가동, 09-05~07)
- [ ] 레거시 아카이브 — `docker commit` + `docker save` + sha256.
      **로봇이 필요 없고 아직 안 했다.** `docker rm` 은 아카이브 **후에만**, 이번 주 안 함 (Gate 밖)

**Gate**: 실기 통합 시나리오 무사고 완주 + **소프트웨어 정지가 컨트롤러에 닿고 E-Stop 을 관측이 본다**(큐 31·32 닫힘) + 롤백 경로 입증 + 레거시 아카이브 완료.

**09-10 18:4x 기준 Gate 넷의 상태**

| Gate 항목 | 상태 |
| --- | --- |
| **소프트웨어 정지가 컨트롤러에 닿는다**(큐 32) | ✅ **09-07 닫힘** — 결정 → 구현(#359·#364) → 배포 → 실기 5회차 |
| **E-Stop 을 관측이 본다**(큐 31) | ❌ **코드는 `#390`. 실기 A~D 0회** — 전선에 필드가 있는 것과 버섯 버튼 회차는 다르다 |
| 롤백 경로 입증 | ✅ M18 리허설 (09-05 17:36, 1분 25초) |
| 레거시 아카이브 완료 | ⏳ **아직 안 했을 뿐.** **3세션 무사고는 09-07 17:4x 에 충족 처리됐다**(1세션 = 하루 가동, 09-05~07). 남은 것은 `docker commit`+`docker save`+sha256 — 로봇이 필요 없다. **「이번 주 안 함」으로 정한 것은 그 다음 단계인 `docker rm`(삭제)이고 Gate 밖이다** |

> [!IMPORTANT]
> **09-07 17:2x 정정 — 「레거시 때문에 `v1.0.0` 을 이번 주 못 찍는다」는 틀렸다**(임재범 지적).
> 문서 전체에서 「이번 주 안 함」으로 정한 것은 **`docker rm`(삭제) 하나**이고, 출처는 M18 비고 한 줄이다.
> **Gate 가 요구하는 것은 「아카이브」이고 그것은 `docker rm` 의 앞 단계다** — 체크리스트가
> 「아카이브 및 sha256 기록 **후에만** `docker rm`」으로 갈라 놓았는데 내가 둘을 같은 것으로 읽었다.
> **아카이브는 로봇이 필요 없고 아직 안 했을 뿐이다.**

**`v1.0.0` 의 진짜 블로커는 큐 31(E-Stop **실기** 가시성)과 웹 클릭 집힘 0회다.** 레거시가 아니다. 저녁 실습 4/4 는 웹 클릭이 아니다.
폴링·스냅샷 필드·화면 표시는 `#390`·`#555` 로 코드에 있다. Gate 가 요구하는 것은
**버섯 버튼을 눌렀을 때 웹이 `robot_state` 6 을 본 회차**다. M17 open/close 실측은
09-07 에 닫힘. 아카이브는 로봇 없이 되고 `docker rm`(이번 주 안 함)은 Gate 밖이다.
**웹 클릭으로 집히는지는 09-10 기준 0회.** 저녁 실습 4/4 는 그 조건이 아니다.

**「3세션 무사고」 정의 — 09-07 17:4x 임재범 결정으로 닫혔다.** 「세션」이 어디에도 정의돼
있지 않아 판정할 수 없었다. **채택: 「1세션 = 하루의 `vision` 컨테이너 정상 가동」.**
**09-05·09-06·09-07 사흘 무사고로 충족 처리**한다 — 근거는 그 사흘의 검출 기록
(M12·M13·M13b·T26). 전환(레거시 → `vision`)은 09-04 에 이미 됐으므로 카운트는 그다음 날부터다.

그와 별개로 **「정지가 실기에서 듣는다」(시연의 안전 전제)와 「레거시 아카이브」(정리 작업)가
한 태그에 묶여 있어 오늘 큰 것이 닫혔는데 태그로는 변화가 없어 보였다** — 그래서 `v0.7.0` 을
끊었다(아래 릴리즈 표). 그 판단은 위 정정과 무관하게 유효하다.

---

## 요약표

| 단계 | 장소 | 하드웨어 | 핵심 Gate |
| --- | --- | --- | --- |
| 0 | PC | 없음 | 계약 빌드 + 린트 + compose config |
| 1 | PC | 없음 | fake 환경 웹 관제·승인 큐·`needs_reconfirm` 강등 |
| **1.5** | **교육장 (상시, 로봇 점유 창 제약)** | 카메라·(캘리브레이션은 로봇) | rosbag·골든 JSON·hand-eye YAML 커밋 |
| 2 | PC | 없음 | 골든 회귀(IoU≥0.95) + MJPEG 스트림(bag) |
| 3 | PC | 없음 | 가상 로봇 명령·estop 선점 100% |
| 4a | 교육장 | 카메라 | live 파리티 + glass-to-glass ≤200ms |
| 4b | 교육장 | 로봇+카메라 | E2E 완주 + ~~정지 경로 재작업(큐 32)~~ **09-07 닫힘** + ~~estop ≤1s~~ **51~62 ms 실측** + **웹 클릭 코드 사슬 09-08 `main`(실기 0회)** + **E-Stop 관측 코드 `#390` / 실기 A~D 0회** + 그리퍼(M17 open/close 09-07 완료) + 레거시 아카이브(남음 · `docker rm` 은 Gate 밖) |

## 릴리즈

GitHub Release는 "데모할 수 있는 스냅샷"입니다. PR마다 만들지 않고, **단계 Gate가
통과한 `main`에 태그를 답니다.** 태그를 찍은 뒤에는 고치지 않습니다 — 수정은 다음
패치 번호입니다.

| 릴리즈 | 단계 | 상태 | 들어가는 것 | Gate |
| --- | --- | --- | --- | --- |
| **v0.0.1** | Phase 0 이전 | 태그 | 계약 기준선 — ADR 0001·0002, 아키텍처·roadmap 문서, fake 구성으로 도는 웹 제어 평면(정책 게이트·운영자 토큰·안전 정지 lifecycle), ROS 관측 어댑터와 전송 스키마, CI 린터와 아키텍처 불변식 | `ruff` + `pytest` + 불변식 (린터만 — colcon·compose는 아직 대상 없음) |
| **v0.1.0** | Phase 0 | 태그 | 관측 게이트웨이·전송 스키마(이미 `main`), `RobotCommand.msg`·`GetDetectionPose`·`GetGraspCandidates`·`GripperCommand`, `detection_id`, compose 골격과 그 부속 파일 일괄, fail-closed `main_ros.py` | colcon + 린터 + `docker compose config` |
| **v0.2.0** | Phase 1 | 태그 | fake 웹, 승인 큐 SQLite, 조회 토큰, async 로봇 포트(ADR 0002 결정 2) | 브라우저에서 422/409, 재시작 후 `needs_reconfirm` |
| **v0.3.0** | Phase 1.5 | 태그 | rosbag·골든 JSON·hand-eye YAML (교육장 실기) | bag 재생 + 레포에 메타 커밋 |
| **v0.4.0** | Phase 2 | 태그 (+ `v0.4.1` 모델 채택) | vision 이미지, 골든 회귀, MJPEG 스트림(bag) | IoU ≥ 0.95 회귀 + 브라우저 영상 |
| **v0.5.0** | Phase 3 | 태그 | estop 전용 경로, 모션 큐 409, 명령 발행 경로, 가상 로봇, 파지 use case | ADR 0002 계약 테스트 전항 + 가상 로봇 estop 선점 |
| **v0.6.0** | Phase 4a | 태그 | live 카메라 | live 파리티 + glass-to-glass ≤ 200ms |
| ~~**v0.6.1**~~ | Phase 4a 후속 | **안 찍음 — `v0.7.0` 이 흡수(09-07)** | `v0.6.0` 뒤 코드 18파일 — 텔레메트리 WS 첫 프레임 인증(T36 #92) · `force_n` 하한 3 N 거부(결정 21) · `frame_health.py`(T22) · `depth_scale`·`initial_reset`·bag QoS 설정 3건 | 새 Gate 가 아니라 4a 범위의 수정이라 **패치 번호**. **실기 회귀(M13b·M19) 뒤에** 찍는다 — 텔레메트리 WS 와 파지 거부가 실기에서 확인돼야 함 |
| **v0.7.0** | **Phase 4b 중간** | **태그 (09-07)** | `v0.6.0` 뒤 코드 23파일(+1403/−111) — 정지·비상정지를 컨트롤러 `MoveStop` `call_async` 로(#359), 비상정지 원시 명령 선택 `estop_primitive`·상태 판정·보류 감시(#364, 기본값 `move_stop`), 웹 라벨 「강제 정지」+「진짜 비상은 빨간 물리 버튼」 상시 표기(#368), 그리고 `v0.6.1` 후보였던 4a 후속(T36 WS 첫 프레임 인증 · `force_n` 하한 3 N · `frame_health.py` · 설정 3건)을 흡수 | **Phase Gate 가 아니라 중간 스냅샷** — 이 저장소에서 처음이다. 근거는 실기 5회차(51~62 ms). **한정**: 「정지가 실기에서 듣는다」이지 「E-Stop 을 관측이 본다」가 아니다 |
| **v0.8.0** | **Phase 4b 중간 2** | **태그 (09-08 23:02 KST)** | `v0.7.0` 이후 first-parent 189 커밋(`e1c3ffe`, [#570](https://github.com/jaebeom/ROKEY_P2_B2/pull/570)). `MoveLine.srv`(#510) · 클릭→잡기 사슬(#561) · OPERATOR `{detection_id}`(#564·#568) · 화면 `code`·1단계 칸(#565) | **Phase Gate 아님.** `v0.7.0` 과 같은 중간 스냅샷. **한정**: 「소프트웨어 사슬이 이 커밋에 있다」이지 「웹에서 클릭해서 집는다」가 아니다. [#572](https://github.com/jaebeom/ROKEY_P2_B2/pull/572) 는 태그 **뒤** `main` |
| **v1.0.0** | Phase 4b | **미착수 — 09-10 에도 안 찍음** | 실기 E2E(웹 클릭 집힘 1회), E-Stop **실기** 가시성(큐 31 A~D), 레거시 아카이브 | E2E 완주 + 버섯 버튼 회차에서 웹이 `robot_state` 6 을 봄 + 레거시 아카이브. **코드 `#390` 만으로는 안 닫힘.** M17 open/close 는 09-07 에 닫힘. `docker rm` 은 Gate 밖 |

각 단계의 M 번호별 상태는 [`milestones.md`](milestones.md) 가 소유합니다 — 어긋나면 그쪽이 이깁니다.

`v0.0.1`은 Phase 0 **이전**의 스냅샷입니다. 로봇도 카메라도 compose도 없지만
계약(ADR 0001·0002)과 fake 구성 API는 이 시점에 확정돼 있어서, 되돌아올 기준점이
됩니다. Phase 4b 전까지는 전부 `0.x`입니다. 별도 CHANGELOG 파일은 두지 않고 Release 본문이
그 역할을 합니다 — **되는 것 / 안 되는 것 / 실행 방법** 세 줄이면 됩니다.

`v0.1.0`은 Phase 0 Gate(로컬 colcon·불변식·compose 양 프로파일 렌더 + CI)를 통과한
`88d1d47`(PR #24 머지)에 2026-09-02 태그했습니다.

`v0.2.0`은 Phase 1 curl Gate(home 200 · allowlist 422 · 승인 큐 실행 · `accepted`
재시작 강등)를 통과한 `7a4532a`(PR #42 머지)에 2026-09-02 태그했습니다.
Release: https://github.com/jaebeom/ROKEY_P2_B2/releases/tag/v0.2.0

### 태그 이력 (09-10 18:4x KST 재확인)

`git ls-remote --tags origin` · `gh release list`. Latest 릴리즈는 **`v0.8.0`**.
`v0.9.0` · `v1.0.0` 태그는 없다.

| 태그 | 커밋 | 날짜 | 무엇 |
| --- | --- | --- | --- |
| `v0.1.0` | `88d1d47` | 09-02 | Phase 0 Gate |
| `v0.2.0` | `7a4532a` | 09-02 | Phase 1 curl Gate |
| `v0.3.0` | `5913fa5` | 09-04 | 골든 8장 채집 (#141) |
| `v0.4.0` | `e280e52` | 09-04 | 회귀 8/8 exit 0 (#161) — **되돌림 지점** |
| `v0.4.1` | `6f4bf52` | 09-04 | 모델 `ba841bc0b9bd+pt` 채택, 재채집·재회귀 8/8 (#176·#179) |
| `v0.5.0` | `b5eacd6` | 09-05 | 제어 평면 선점 계약 — 코드에서 성립 (M10) |
| `v0.6.0` | `9a4eaae` | 09-05 | 라이브 D435i → 검출 → 스트림 → 웹, g2g p95 ≈ 60 ms (M15b) |
| `v0.7.0` | `02631e2` | 09-07 | **실기에서 소프트웨어 정지가 듣는다** — 모션 중 53 ms · 0.152°, 강제 정지 레인 51 ms. Phase 4b 중간 |
| `v0.8.0` | `e1c3ffe` | 09-08 | **웹 클릭 잡기 소프트웨어 사슬이 main 에 있다.** 집힘이 아니다. Phase 4b 중간 2 |
| `v1.0.0` | — | — | Phase 4b: 실기 E2E + **E-Stop 실기 가시성**(큐 31 A~D) + 레거시 아카이브 |

09-03~09-04 의 「골든 JSON 하나가 남았다」 경위(모델 결정 → 볼륨 교체 → 재빌드 → 채집 →
회귀)는 [작전 계획 §3 D-7 결과표](operation-plan-2026-09-04.md)와
[`models/MANIFEST.md`](../../models/MANIFEST.md)에 있다. 단계별 상태는
[`milestones.md`](milestones.md) 가 소유한다.

### 다음 릴리즈 조건 (09-10 확인)

태그는 임재범이 단다. 에이전트는 밀지 않는다.

| 후보 | 지금 | 조건 |
| --- | --- | --- |
| **`v1.0.0`** | **찍지 않음** | 웹 클릭 집힘 **1회**(작업기록) · 물리 E-Stop 시험 A~D에서 웹이 `robot_state` 6 · 레거시 `docker commit`+`save`+sha256. 셋 다 09-10 미충족. 저녁 실습 4/4([#641](https://github.com/jaebeom/ROKEY_P2_B2/pull/641)) 는 첫 칸이 아니다. `#390` 코드만으로 큐 31 을 닫지 않는다 |
| **`v0.9.0`** | **행이 없다** | 중간 스냅샷이 필요하면 임재범이 번호를 정한다. 이 문서가 먼저 만들지 않는다. `v0.7.0`·`v0.8.0` 과 같이 **중간 스냅샷**이면 Phase Gate 가 아니다 |
| **동결 시각의 태그** | 목 09-10 14:00 (작전 계획 D-1 「최종 태그」) | 계획 시각은 지났다. **`v1.0.0` 은 위 셋이 안 차서 못 찍는다.** 안 찍고 `v0.8.0` 을 발표 기준으로 두는 것도 전결. 이 HEAD(`2606b37`)는 14:00 이후 머지를 포함한다 |

09-10 `main` 에 있고 `v0.8.0` 트리에 없는 것(중간 스냅샷을 찍을 때 본문에 쓸 범위, first-parent 137):
클릭 TTL·수직 접근 `#642` · `#641` 교정 기록 · posx×hand-eye `#660` · HTTP `motion_profile` `#687` ·
키워드 pick `#658` · 감사 F1–F7 테스트 `#713` · RG2 probe-then-squeeze `#706`.
**집힘이라고 쓰지 않는다.**

### 릴리즈 태깅 검토 (09-08 22:4x) — 결과 (23:02 찍힘)

작전 계획 §7-9: **태그는 임재범이 단다. 에이전트는 밀지 않는다.**
태그 본문은 측정 범위·범위 밖·추적 위치를 같이 적는다([레슨런 0905](../lessons/0905.md) §3).
대상 커밋에는 그 주장의 **근거와 단서가 둘 다** 있어야 한다(같은 절 §12).

| 후보 | 판정 | 근거 |
| --- | --- | --- |
| **`v1.0.0`** | **지금 찍지 않음** | 4b Gate: E-Stop **실기** A~D **0회**(코드 `#390` 은 있음). 웹 클릭 실기 **0회**. 레거시 아카이브 **미완료**. `v0.8.0` 태그 본문이 이미 「웹에서 클릭해서 집는다」를 불성립으로 적음 |
| **`v0.8.0`** | **찍힘 `e1c3ffe` (09-08 23:02 KST, 임재범)** | 권고 그대로. first-parent **189** 커밋(`v0.7.0`→`e1c3ffe`). 태그 주석이 성립/불성립을 가른다. GitHub 본문: https://github.com/jaebeom/ROKEY_P2_B2/releases/tag/v0.8.0 |
| **검토 본문(#571)과 태그 대상** | **태그는 `#570` 머지(`e1c3ffe`). `#571` 은 태그 뒤** | 검토는 「이 PR 머지 뒤에 찍으라」고 적었고, 실제 태그는 그 전 커밋이다. **17:00 단서는 태그 트리에 있다**(#544). 검토 표 자체는 `git checkout v0.8.0` 에 없다 — `v0.6.0` 의 M15b 기록 구멍과 같은 종류, 단서는 반대(실패 기록이 트리에 있음) |

태그 주석 원문:

```
Phase 4b 중간 2: 웹 클릭 잡기 소프트웨어 사슬이 main 에 있다.

성립: POST /api/tasks/pick_and_place 는 {detection_id} 만, 성공 202, {label} 422.
MoveLine.srv · pick_and_place_worker · 화면 클릭 경로.

불성립: 웹에서 클릭해서 집는다. 계산 파지점(09-08 17:00 기록 0회).
E-Stop 을 관측이 본다. 마스터 PC 이미지가 이 커밋을 담는다.

추적: docs/planning/roadmap.md 릴리즈 표 · docs/planning/web-click-grasp-next.md
```

릴리즈 본문은 태그 메시지보다 많이 주장하지 않습니다. 형식은 `v0.7.0` 과 같습니다 — **되는 것 / 안 되는 것 / 실행 방법**.

태그는 임재범이 찍는다(에이전트는 밀지 않는다, `AGENTS.md`). 일반 형식:

```bash
git checkout main && git pull origin main
git tag -a v0.1.0 -m "Phase 0: interfaces and compose skeleton"
git push origin v0.1.0
```

그다음 GitHub → Releases → Draft a new release에서 그 태그를 고릅니다.

### Phase 0에서 주의할 것

- **compose는 부속 파일과 한 PR에** 넣습니다. `scripts/ci/check_architecture_invariants.py`의
  `PHASE0_COMPOSE_ARTIFACTS`가 `compose.yaml`이 생기는 순간 Dockerfile·cyclonedds.xml·
  `config/camera/d435i.yaml`·`config/stream_topics.yaml`·`haproxy.cfg`·`main_ros.py`의
  존재를 전부 fail-fast합니다. 쪼개면 CI가 깨집니다.
- **`main_ros.py`는 import 시 실패하는 stub**으로 둡니다. uvicorn이 `app`을 import하므로
  파일만 두면 되지 않고, 그렇다고 `FakeProcessSupervisor`를 배선하면 worker 정지 성공을
  거짓 보고합니다 (ADR 0002 미결정 3). 실 `ProcessSupervisor`가 생기기 전에는 fail-closed가
  맞습니다.
- **`detection_id`를 지금 넣습니다.** `GetDetectionPose`와 `GetGraspCandidates`가 `label`로
  대상을 지정하므로, 같은 클래스 물체가 2개면 어느 것을 집을지 표현할 수 없습니다.
  나중에 붙이면 인터페이스를 다시 컴파일합니다.
- **ROS 인터페이스 패키지 설정**: 새 msg/srv는 `ros2/rokey_p2_interfaces/CMakeLists.txt`의
  `rosidl_generate_interfaces` 목록에 한 줄씩 추가해야 생성됩니다. 파일만 넣으면 빌드되지
  않습니다. (Python 쪽 `pyproject.toml`은 `where = ["src"]` 자동 탐색이라 손댈 것이 없습니다.)
- **colcon은 아직 CI에 넣지 않습니다.** 그러면 v0.1.0 Gate의 colcon 항목은 사람이 로컬에서
  재현하는 단계이고, 깨진 `.msg`가 `main`에 들어올 수 있습니다. 누락이 아니라 결정으로
  기록해 둡니다 — ros:jazzy 잡의 비용이 지금 단계의 이득보다 큽니다.

## 이 계획이 다루지 않는 것 (의도적 후순위)

- **컨베이어(3.5단계)**: 튜터 하드웨어 확인 대기 — 확인되면 Phase 4b 이후 슬롯
  ([`project-proposal.md`](project-proposal.md) 「3.5단계」)
- **voice 파이프라인**: STT 노드·`VoiceTranscript` 는
  [#620](https://github.com/jaebeom/ROKEY_P2_B2/pull/620) 으로 `main`. fake 대화는
  503 `dialog_unwired`. `main_ros` 는 키워드 `pick` → P&P 큐
  ([#658](https://github.com/jaebeom/ROKEY_P2_B2/pull/658)). 사다리 2단계(말로 시키면)
  전체 결합은 발표 창의 구현 PR 아님
- **파지 계약(GraspCandidate/GripperControl/PickAndPlaceUseCase 상태 머신)**:
  부록 [`파지-계약-설계.md`](../../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md)로 확정.
  v1 구현체는 한현준 기하 1D (`strategy = "geometry-1d-pca-rg2"`). Phase 3에 결합 —
  Pick&Place는 allowlist가 아니라 별도 use case + 동일 정책 게이트(기준 문서 §2-3)
