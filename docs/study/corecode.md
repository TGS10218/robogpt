# corecode 레슨런 — 팀이 알아야 할 개념과 스터디 가이드

P2 관점의 재구성은 [`docs/insight/`](../insight/README.md)에 있습니다. 이 문서는
원본 실습 패키지에 가까운 요약입니다.

`docs/reference/DAY1-corecode/`에 올라온 실습 패키지(캘리브레이션, 음성 처리, 객체
검출, 로봇 제어)를 읽고 정리한 문서입니다. 각 모듈의 핵심 개념, 코드에서 발견한
주의점, P2 아키텍처와의 연결점을 담습니다. 원본 코드는 레퍼런스일 뿐이며 P2에
그대로 복사하지 않습니다 — 반드시 ports/adapters 경계에 맞춰 다시 작성합니다.

## 전체 그림

corecode는 P2에서 만들 파이프라인의 하드웨어 실습판입니다.

```text
음성(웨이크워드 → STT → 키워드 추출)      ┐
                                          ├→ 대상·목적지 결정 → 좌표 변환 → 로봇 모션(pick & place)
카메라(YOLO 검출 → 픽셀+depth → 3D 좌표)  ┘
        ↑ 이 변환의 정확도를 만드는 것이 hand-eye 캘리브레이션
```

P2 저장소의 `Vision provider → Evidence → LLM → DecisionDraft → Policy gate`
구조에서, corecode의 각 모듈은 **adapter 후보**입니다. 아래 매핑을 기억하세요.

| corecode 모듈 | P2에서의 위치 |
| --- | --- |
| YOLO 검출 | `ports/vision.py`를 구현하는 Vision adapter |
| STT + 키워드 추출 | 음성 입력 계약(PR #5의 STT/IntentExtractor ports)의 adapter |
| 키워드 추출 LLM | `DecisionDraft`를 만드는 LLM adapter — 최종 판정은 여전히 `DecisionPolicy` |
| 캘리브레이션 행렬, 좌표 변환 | domain 유틸 + adapter 구성값 (버전 추적 대상) |
| 로봇 모션(movej/movel), 그리퍼 | `ports/robot.py` 뒤의 ROS/Doosan adapter |

---

## 1. Hand-Eye 캘리브레이션 (Calibration_Tutorial)

### 알아야 할 개념

- **동차 변환 행렬(4×4)**: 회전 R(3×3)과 병진 t(3×1)를 한 행렬로 묶어 좌표계
  간 변환을 곱셈으로 합성합니다. `T_base2cam = T_base2gripper @ T_gripper2cam`
  처럼 체인으로 연결하는 것이 이 실습의 전부입니다.
- **오일러 각 규약**: 두산 로봇의 posx는 **ZYZ 오일러 각(도 단위)** 입니다.
  `Rotation.from_euler('ZYZ', [rx, ry, rz], degrees=True)`. ZYX(roll-pitch-yaw)로
  잘못 해석하면 회전이 전부 틀어집니다. 로봇 벤더마다 규약이 다르다는 것이
  가장 흔한 함정입니다.
- **카메라 내부 파라미터(intrinsics)**: fx, fy(초점거리), ppx, ppy(주점).
  체커보드 다수 촬영 → `cv2.calibrateCamera`로 추정. 픽셀 (u,v)와 depth z에서
  카메라 좌표를 복원하는 핀홀 역투영이 여기서 나옵니다:
  `x = (u - ppx) * z / fx`, `y = (v - ppy) * z / fy`.
- **PnP(Perspective-n-Point)**: 체커보드 코너의 3D-2D 대응으로 카메라↔보드
  상대 자세를 구하는 것(`cv2.solvePnP` + `cv2.Rodrigues`).
- **Hand-Eye 문제(AX=XB)**: 로봇 자세 변화 A와 카메라가 본 보드 자세 변화 B로
  미지의 고정 변환 X(그리퍼↔카메라)를 푸는 문제. OpenCV
  `cv2.calibrateHandEye(method=CALIB_HAND_EYE_PARK)`가 표준 해법입니다.
  eye-in-hand(카메라가 그리퍼에 부착)와 eye-to-hand(카메라 고정)는 입력에
  넣는 변환의 방향이 다릅니다 — 두 스크립트(`handeye_calibration.py` /
  `eye2hand_calibration.py`)를 비교해 보면 역행렬을 취하는 위치가 다릅니다.
- **재투영 오차(reprojection error)**: 캘리브레이션 품질 지표. `test.py`가
  이미지별 오차를 픽셀 단위로 출력합니다. 수치 없이 "잘 된 것 같다"로 넘어가지
  않는 것이 원칙입니다.
- **검증 루프**: `verify.py` — 클릭한 픽셀 → depth 조회 → 카메라 좌표 →
  `T_base2cam` 변환 → 로봇이 실제로 그 지점을 집는지 확인. 캘리브레이션은
  이 물리적 검증까지 끝나야 완료입니다.

### 코드에서 발견한 주의점 (재사용 시 반드시 수정)

- `find_checkerboard_pose()`의 objp 생성에 `square_size` 인자 대신 상수 `25`가
  하드코딩되어 있습니다(두 스크립트 공통). 보드 사각형 크기가 25mm가 아니면
  결과가 조용히 틀어집니다.
- 체커보드 크기가 스크립트마다 다릅니다(10×7 vs 8×6). 실제 사용하는 보드에
  맞는지 항상 확인해야 합니다.
- 변수명이 실제 변환 방향과 어긋난 곳이 있습니다
  (`T_gripper2base = T_base2gripper` 같은 재할당). 좌표계 코드는
  `T_a2b`가 "a 좌표를 b 좌표로"인지 팀 규약을 먼저 정하고, 이름과 실체가
  일치하는지 리뷰에서 확인해야 합니다.
- 캘리브레이션 산출물(`T_gripper2camera.npy`)은 **툴(TCP) 길이가 바뀌면
  무효**가 됩니다. `update_tool_offset.py`가 Z 오프셋만 보정하는 유틸인데,
  이는 회전이 동일할 때만 유효한 근사입니다. 그리퍼·툴 교체 시 재캘리브레이션이
  원칙입니다.
- `data_recording.py`는 로봇 좌표를 파일명으로 써서 이미지-포즈 쌍을
  관리합니다. 파일명 파싱에 의존하지 말고 `calibrate_data.json`처럼 명시적
  메타데이터를 신뢰하는 습관이 안전합니다.

### P2 연결점

- 캘리브레이션 행렬은 모델 가중치와 같은 **버전 추적 대상**입니다
  (`docs/policy/evaluation.md`의 추적 원칙). 어떤 로봇·툴·카메라 조합에서 언제
  계산했는지 메타데이터 없이 npy만 돌아다니면 사고가 납니다.
- 픽셀→3D→base 좌표 변환은 provider와 무관한 순수 수학이므로 P2에서는
  domain 계층에 두고 단위 테스트로 고정할 수 있습니다.

---

## 2. 음성 파이프라인 (VoiceProcessing)

### 알아야 할 개념

- **3단 구조**: 웨이크워드 감지(로컬, 상시) → STT(클라우드, 웨이크 후 5초) →
  키워드 추출(LLM). 상시 클라우드 STT는 비용·프라이버시 문제가 있어, 경량
  TFLite 모델(openWakeWord, "Hello Rokey")로 로컬에서 게이트를 거는 설계입니다.
- **오디오 기본기**: 16kHz 샘플레이트, int16, mono가 음성 인식의 사실상 표준
  입력입니다. 장치 선택(`audio_device.py`), 파형 확인(`mic_test.py`)처럼
  하드웨어 디버깅 도구를 먼저 갖추는 것이 실습의 교훈입니다.
- **웨이크워드 임계값**: confidence 0.3 초과 시 감지로 처리합니다. 임계값은
  오탐(false accept)과 미탐(false reject)의 트레이드오프이며, 데모 환경
  소음에서 반드시 재튜닝해야 하는 값입니다.
- **STT**: OpenAI Whisper API(`whisper-1`)에 5초 고정 녹음을 전송합니다.
  고정 길이 녹음은 단순하지만 말이 길면 잘리고 짧으면 침묵을 보냅니다.
  (개선 방향: VAD 기반 종료 감지.)
- **LLM 키워드 추출**: GPT-4o에 프롬프트로 `[도구들 / 목적지들]` 형식을
  강제하고 문자열 파싱합니다. few-shot 예시와 유추 규칙("못 박는 것"→hammer)이
  들어간 전형적인 구조화 추출 프롬프트입니다.
- `class_embeddings.json`(drill/hammer/pliers/screwdriver/wrench)은 클래스명
  임베딩으로, 발화 어휘와 검출 클래스를 유사도로 매칭하는 용도입니다.

### 코드에서 발견한 주의점

- **자유 텍스트 파싱은 깨집니다.** `extract_keyword()`는 LLM 응답을 `/`로
  split해서 길이가 2가 아니면 `None`을 반환합니다. LLM이 형식을 조금만 어겨도
  전체가 무너지는 구조입니다. P2가 **Pydantic 스키마 강제 + 실패 시
  `PipelineError`** 를 택한 이유가 정확히 이것입니다.
- 추출 작업인데 `temperature=0.5`로 되어 있습니다. 결정적 추출에는 0에
  가깝게 두는 것이 맞습니다.
- 도구 리스트에 `pos1~pos3`(목적지)이 "도구 리스트"로 함께 들어가 있는 등
  프롬프트 자체의 역할 구분이 흐립니다. 프롬프트도 코드처럼 리뷰 대상입니다.
- `MicController.record_audio()`가 메서드 내부에서 새 `MicController`를 또
  생성합니다 — 자기 자신의 stream을 쓰지 않는 버그성 구조입니다.
- 하드코딩 상수: `device_index=10`, 웨이크 임계값 0.3, 녹음 5초. 전부
  환경마다 달라지는 값이므로 설정으로 빼야 합니다.

### P2 연결점

- 이 파이프라인은 PR #5에서 만든 음성 계약(SpeechToText / IntentExtractor
  ports, `IntentDraft` → `VoiceIntentPolicy`)의 실물 adapter 후보입니다.
  **LLM 추출 결과는 draft일 뿐이고, allowlist 정책이 최종 수용을 결정**하는
  구조를 그대로 유지합니다.
- corecode처럼 adapter가 직접 print/None으로 실패를 삼키지 않고, 단계·오류
  코드를 담은 `PipelineError`로 올립니다.

---

## 3. 객체 검출 (OD_Tutorial)

### 알아야 할 개념

- **YOLO 학습 파이프라인**: 사전학습 가중치(`yolov8n`) → 커스텀 데이터셋
  (`data.yaml`) → `model.train(cfg=...)` → `runs/detect/.../best.pt` →
  `model.predict(conf=...)`. ultralytics가 대부분을 감춰주지만 팀은 아래
  개념을 언어로 설명할 수 있어야 합니다.
  - epoch / batch / imgsz의 의미와 트레이드오프
  - confidence threshold와 NMS
  - mAP, precision/recall — "학습됐다"의 근거 지표
  - train/val/test 분리와 과적합 징후
- **데이터셋 버전 관리**: Roboflow에서 `project.version(3)`처럼 **버전을
  명시해 다운로드**합니다. "어떤 데이터로 학습한 모델인가"를 재현할 수 있는
  형태 — P2 추적 원칙과 직결됩니다.
- 과정 실습은 기계 공구를 가정하지만, 이 팀 교육장 검출 대상은
  **플라스틱 토이 공구**입니다. 클래스 문자열(`hammer`, `screwdriver`,
  `wrench`)은 학습 `names` 계약이라 음성 파이프라인 어휘와 같고, 철제
  공구라는 뜻은 아닙니다. 음성으로 지시한 물체를 화면에서 찾는
  시나리오의 두 축입니다.

### 코드에서 발견한 주의점

- `YOLO_SIMPLE/train.py`는 `yolov8n-det.pt`라는 비표준 가중치명과
  세그멘테이션용 데이터(`datasets_seg`)를 detection 모델에 섞어 쓰는 등
  실습 흔적이 남아 있습니다. 태스크(detect/segment)와 모델·데이터 조합의
  일관성을 항상 확인하세요.
- API 키는 환경변수로 잘 분리되어 있습니다(`ROBOFLOW_API_KEY`,
  `OPENAI_API_KEY`). 이 상태를 유지해야 하며, `.env`는 절대 커밋하지 않습니다.

### P2 연결점

- YOLO 추론 결과(클래스, 박스, confidence)는 P2의 `Evidence` 스키마로
  구조화되어야 하며, ultralytics `Results` 객체가 adapters 밖으로 새어나가면
  경계 위반입니다(아키텍처 테스트가 이미 이를 막고 있습니다).
- 학습은 CI·런타임과 분리된 오프라인 작업입니다. 저장소에는 가중치가 아니라
  "무엇으로 어떻게 학습했는지"(데이터 버전, config)가 남아야 합니다.

---

## 4. 로봇 모션 제어 (DRL_Tutorial — 두산 M0609)

### 알아야 할 개념

- **movej vs movel**: movej는 관절 공간 제어라 특이점이 없고, movel은 작업
  공간 직선 이동이라 역기구학 해가 여러 개이며 **특이점(singularity)** 이
  발생할 수 있습니다. "같은 자세라도 좌표 표현이 여러 개"라는 점
  (`get_current_posx()`가 solution index를 함께 반환하는 이유)까지 이해해야
  합니다.
- **동기 vs 비동기 모션(movej/amovej)**: 비동기는 호출 직후 다음 코드가
  실행됩니다. 모션 완료를 확인하지 않고 다음 명령을 보내면 사고가 나므로,
  비동기를 쓰면 완료 대기 로직이 반드시 따라와야 합니다.
- **로봇 모드**: 수동(mode 0)/자동(mode 1) 전환은 ROS2 서비스 호출로
  이루어집니다. 웹에서 로봇을 만지는 P2 관제와 직접 연결되는 부분입니다.
- **그리퍼 두 가지 연결 방식**: Digital IO(핀 2개로 open/close)와
  Modbus TCP(폭·힘 정밀 제어, 상태 레지스터 읽기). `onrobot.py`가 Modbus
  레지스터 맵(force/width/command, status 비트)을 보여주는 좋은 예제입니다.
  안전 스위치·모션 중 플래그를 읽는 `get_status()` 폴링 패턴을 기억하세요.
- **순응 제어와 힘 제어**: `task_compliance_ctrl`(강성 낮출수록 외력에
  부드럽게 반응) → `set_desired_force`(원하는 힘 인가) →
  `check_force_condition`(접촉 감지) → `release_compliance_ctrl`. 표면에
  물체를 놓거나 접촉 작업을 할 때의 기본 패턴입니다. **compliance를 걸었으면
  반드시 해제**해야 하는 짝 구조라는 점이 중요합니다.
- **move_periodic**: 진폭·주기 기반 왕복 운동. 흔들어 털기 같은 반복 동작용.

### 코드에서 발견한 주의점

- `DR_init.__dsr__id/model/node`를 import 전에 설정해야 하는 전역 초기화
  순서 의존이 있습니다. 이런 SDK 특성이야말로 adapter 안에 숨겨야 할
  구현 세부사항입니다.
- 예제들은 예외 처리 없이 모션을 연속 호출합니다. 실제 코드에서는 P1에서
  계승한 안전 순서(안전 정지 → worker 확인 → 종료 → idle)와 실패 시 상태
  잠금 유지 원칙이 우선합니다.

### P2 연결점

- 웹 관제 allowlist(`home`, `jog`, `stop`, `emergency_stop`)의 실제 구현이
  이 DSR API 위에 올라갑니다. corecode의 자유로운 movej/movel 호출과 달리,
  P2에서는 **allowlist 명령만** 서버측 policy를 거쳐 전달됩니다.
- 그리퍼 IP(192.168.1.1), 로봇 host 등 네트워크 상수는 composition root에서
  주입하는 설정입니다. 코드에 박지 않습니다.

---

## 팀 스터디 제안 (우선순위순)

각 항목은 1~2시간 세미나 분량이며, corecode의 해당 파일을 교재로 씁니다.

1. **좌표계와 동차 변환** — `handeye_calibration.py` 앞부분.
   ZYZ 오일러, 4×4 변환 합성, T_a2b 표기 규약 정하기. *팀 전원 필수.*
2. **핀홀 카메라 모델과 역투영** — `verify.py`의 `get_camera_pos()`.
   intrinsics로 픽셀+depth → 3D. 검출 결과를 로봇 좌표로 바꾸는 핵심 수학.
3. **Hand-Eye 캘리브레이션 실무** — AX=XB 개념, eye-in-hand vs eye-to-hand
   차이, 재투영 오차로 품질 판단, 재캘리브레이션이 필요해지는 조건.
4. **YOLO 학습과 평가 지표** — mAP/PR curve/confidence-NMS. "모델이 좋다"를
   숫자로 말하는 법. golden set 전략(`docs/policy/evaluation.md`)과 연결.
5. **LLM 구조화 출력** — `keyword_extraction.py`의 프롬프트를 교재로,
   자유 텍스트 파싱의 실패 모드와 스키마 강제(P2의 DecisionDraft) 비교.
6. **모션 제어와 안전** — movej/movel/특이점, 동기·비동기, 힘 제어 패턴,
   그리고 P1 안전 정지 순서가 왜 그 순서인지.
7. **오디오 파이프라인 기초** — 샘플레이트/장치 선택/웨이크워드 임계값 튜닝.
   데모 현장 소음 대응 계획까지.

## 리뷰 관점 요약 (corecode에서 얻은 교훈)

1. **좌표 변환 코드는 이름과 실체의 일치를 검증하라** — 변수명만 믿으면 안 됨.
2. **캘리브레이션 산출물·데이터셋·프롬프트는 전부 버전 추적 대상** — npy 파일
   하나, Roboflow 버전 번호 하나가 재현성을 결정한다.
3. **LLM 출력은 파싱하지 말고 스키마로 받아라** — 형식 위반은 조용한 오동작이
   아니라 명시적 실패(`PipelineError`)여야 한다.
4. **하드코딩 상수(IP, 디바이스 번호, 임계값)는 설정으로** — composition
   root에서 주입.
5. **하드웨어 작업은 검증 루프까지가 한 단위** — 재투영 오차 수치, 실제
   pick 테스트, 파형 확인 도구 없이 "된 것 같다"로 넘어가지 않는다.
