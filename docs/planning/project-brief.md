# P2 구현 전 결정표

현재 골격은 아래 답을 가정하지 않습니다. 팀 합의 후 체크하고 ADR 링크를 추가합니다.

| 영역 | 결정 질문 | 상태 |
| --- | --- | --- |
| 문제 | 사용자가 해결하려는 한 문장 문제는 무엇인가? | 미정 |
| 출력 | 시스템이 내놓는 판정·설명·행동의 정확한 계약은? | 미정 |
| Vision 입력 | 카메라 종류, 이미지/영상, 해상도, FPS, 거리 조건은? | **확정** — RealSense **D435i**, RGB 화각 **69°×42°**, 카메라~작업대 **0.34 m**(M14 실측) → 시야 약 47×26 cm. 라이브 **30 Hz**([field-sop](../operations/field-sop.md) §3, [milestones](milestones.md) M11-f) |
| Vision 모델 | 로컬/클라우드, 탐지/분류/OCR 중 무엇인가? | **확정** — 로컬 검출 **YOLO26**, `model_version` **`ba841bc0b9bd+pt`**(`imgsz` 960, 클래스 7). 신원은 [`models/MANIFEST.md`](../../models/MANIFEST.md) 가 소유. 근거 [`rfc/0001-yolo26-vision-engine.md`](../rfc/0001-yolo26-vision-engine.md) |
| LLM | 용도, provider, 모델, 응답 시간·비용 상한은? | 미정 |
| 안전 | 자동 실행 가능한 행동과 사람 승인이 필요한 행동은? | 미정 |
| 데이터 | 수집 근거, 보존 기간, 비식별화와 삭제 절차는? | 미정 |
| 평가 | golden set, 핵심 지표, 허용 임계값은? | 미정 |
| 웹 | FastAPI 기반에서 필요한 사용자·화면·API·인증 운영 수준은? | 기반 확정·상세 미정. **시연 화면은 새로 만들지 않고 있는 다섯 판을 대본에 맞춰 쓴다** — 빈칸 셋(로봇 상태 표시·jog 존치·P&P 대상 선택)은 아래 「시연 화면 요구 목록」, 월 12:00 · 수 12:00 결정 뒤 채움 |
| 저장 | 이력·미디어·추적 데이터를 어디에 얼마나 보존할까? | 미정 |
| 배포 | OS, CPU/GPU, 네트워크, 오프라인 요구는? | **이번 과정은 확정** — 교육장 **마스터 PC 한 대**가 실기 단일 지점(로봇·RealSense·GPU·bag). 사양·관측은 [`master-pc-spec.md`](../operations/master-pc-spec.md). **제품 배포 대상은 미정** |
| 로봇 | P2 launch, ROS topic/service, gripper, 안전 정지 확인 방식은? | **장비 확정** — 두산 **M0609** + OnRobot **RG2**, bringup `m0609_rg2_bringup`. 확인된 값·DSR 서비스·정지 경로는 [`hardware/doosan-m0609-rg2.md`](../hardware/doosan-m0609-rg2.md). **안전 정지 확인 방식은 미정** — 물리 브레이크가 [튜터 질의 1번](../operations/m16-tutor-questions.md)이고 [ADR 0005](../adr/0005-stop-failure-branches.md) 는 초안 |
| provider 재시도 | 멱등 provider 호출의 재시도 횟수·timeout은? | 미정. application은 성공을 합성하지 않음. 횟수는 adapter/ADR |
| bag 재생 reliability | 실기 D435i는 RELIABLE 발행(2026-09-03, `ros2 topic info -v /camera/camera/color/image_raw`). `config/bag_qos_override.yaml`은 재생을 `best_effort`로 두어 실기보다 엄격하다. RELIABLE 구독자는 실기에서 되고 재생에서만 실패(거짓 경보). 재생을 실기에 맞출지(`reliable`) 엄격한 쪽을 유지할지(`best_effort`) | 미정. **값은 바꾸지 않음** |
| 게이트 ③ 합격 규칙 | p95 또는 VRAM peak가 예산(신선도 150~200ms, VRAM 8GB)을 넘으면 Phase 2 게이트 실패인가, 측정만 하고 ADR만 여는가. 재는 방법은 [`phase2-gate.md`](../operations/phase2-gate.md) §③. **예산 숫자는 바꾸지 않음** | 이번 주는 측정·기록만. 예산(신선도 150~200ms, VRAM 8GB) 초과는 ADR 안건이며 게이트 실패로 두지 않는다 ([작전 계획](operation-plan-2026-09-04.md) §2, 2026-09-04) |

확정 사항: 주사위 과제는 제외하고, 웹 기반 로봇 상태 관찰·수동 제어·안전 정지는 P2 공통 기반으로 재사용합니다.

## 첫 vertical slice 완료 조건

1. 한 개의 대표 입력이 Vision evidence로 변환됩니다.
2. LLM은 지정 스키마의 draft만 반환합니다.
3. policy가 자동 승인 또는 `needs_review`를 결정합니다.
4. 동일 fixture를 fake와 실제 adapter 계약 테스트에 사용합니다.
5. 모델·프롬프트·데이터·전처리·스키마 버전을 결과와 함께 남깁니다.

## 시연 화면 요구 목록 (09-06 초안, 결정 뒤 확정)

> [!WARNING]
> **4인 합의 대기.** 아래는 계약이 아니라 제안입니다. 빈칸 A·B 는 월 12:00 결정
> (큐 28·31, [작전 계획 §2-1](operation-plan-2026-09-04.md)), 빈칸 C 는 수 12:00
> P&P 판정 뒤에 채웁니다. 그 전에는 화면을 만들지도 고치지도 않습니다.

**원칙 둘.** ① 화면은 시연을 보여 주는 창이지 **로봇이 멈췄다는 근거가 아닙니다**
(현장 SOP [§5-3](../operations/field-sop.md) 「화면 `idle` 은 근거 아님」, 결정 큐 27 —
`POST /api/runtime/stop` 은 runtime 이 IDLE 이면 로봇에 닿지 않음). ② **새 화면·새
토픽·새 스키마를 만들지 않습니다.** 웹에 이미 있는 판 다섯 —
`CameraStream`·`RobotSnapshotPanel`·`RobotCommandPanel`·`ReviewQueue`·`TelemetryStatus`
(`web/frontend/components/`) — 를 발표 대본 순서로 쓰고, 진행 상태는 기존
`RuntimeSnapshot` 의 `task_id`/`step`/`message` 로 보입니다(ADR 0004 결정 5).

발표 선은 [작전 계획 §6](operation-plan-2026-09-04.md) 의 넷을 그대로 씁니다.

| 대본 단계 (§6) | 화면에 보여야 하는 것 | 지금 있는 것 | 빈칸 |
| --- | --- | --- | --- |
| 안전선 — bag 재생 | 녹화 영상 + 검출 박스 **4종만**(`bolt`·`hammer`·`pliers`·`screwdriver`, 4인 합의 ①) · 승인 큐에서 `accepted` 가 재시작 뒤 `needs_reconfirm` 으로 내려가는 장면 | `CameraStream`·`ReviewQueue` — `v0.4.0` 에서 통과 | 없음 |
| 도달선 — 라이브 카메라 | 라이브 스트림 30 Hz · 검출 박스 · 3D 좌표(카메라 좌표계 z 까지, M14) | `CameraStream` + `TelemetryStatus`(glass-to-glass p95 59.7 ms, `v0.6.0`) | 없음. 베이스 좌표계 값은 `GetDetectionPose` ② 구현 뒤라 이번 발표 화면에 넣지 않음 |
| 도달선+ — 실로봇 home / estop | `link=connected` · `motion` · TCP/관절 값 · **로봇이 E-Stop·SAFE_OFF 인지** · `emergency_stop` 버튼(전용 경로) | `RobotSnapshotPanel`(link·motion·tcp·joints·observed_at) · `RobotCommandPanel`(`home`·`jog`·`emergency_stop`, 전송 중 잠금) | **A** 로봇 상태 필드 — 지금 `RobotSnapshot` 에 없음(큐 31, 물리 E-Stop 을 화면이 못 봄). 필드 추가는 4인 합의(ADR 0003 표). **09-07 결정으로 용도가 하나 늘었습니다** — 「콕핏 작동 중 웹 알람 + 알람 확인 버튼」(임재범 전결, 작전 계획 §2)의 관측 근거가 이 필드의 `robot_state` 4 TEACHING 입니다. 즉 A 는 E-Stop 가시성과 콕핏 알람 **둘의 전제**입니다. **B** `jog` 버튼 — 실기 503(큐 28). 수동 모드 전환이면 유지, 시연 제외면 **대본에서만 빼고 코드는 두는 것** |
| 강등 시연 — 운영자 정지 | `POST /api/runtime/stop` 뒤 `vision` 이 멈춰 **스트림이 끊기는 화면** 과 `TelemetryStatus` 끊김 표시 | 있음 — [작전 계획 §2 `MANAGED_WORKER` 행](operation-plan-2026-09-04.md) 이 이 화면을 대본에 넣으라고 했음 | 없음. 단 runtime 태스크가 도는 중에만 성립(큐 27) — 대본에 「태스크 시작 뒤 정지」 순서를 박을 것 |
| 도전 — P&P 1회 | 대상 하나를 고르고(좌표가 아니라 `detection_id`/`label`, ADR 0004 결정 1) · 승인(`review_queue`, 결정 3) · 진행 `step`/`message` · 실기 영상 | `ReviewQueue` 와 `RuntimeSnapshot` 필드는 있음. 대상 선택 UI 없음 | **C** 대상 선택 — 수 12:00 판정 뒤. 좌표 입력 폼은 어떤 결정에서도 만들지 않음 |

**하지 않는 것.** 좌표 입력 폼 · 화면을 정지 근거로 쓰는 문구("화면이 idle 이므로 안전")
· 성공률 숫자(1회는 통계가 아님, §6) · 시연 대상 밖 3종이 시야에 들어가는 배치.

**결정 뒤 순서.** 월 오후 A·B 채움 → 이 표 확정(WARNING 해제) → 이원호 대본이 표 순서를
따름 → 코드가 필요한 건 A 하나뿐(필드 하나 + 판 한 줄)이라 개발(클로드) 티켓 하나. C 는
수요일 뒤.
