# 인식 — Vision과 음성은 초안만 만든다

교육 데모는 “망치를 위치 1에 놔 줘”를 듣고 화면에서 망치를 찾습니다.
여기서 망치는 학습 클래스 `hammer`이고, 교육장 물체는 **플라스틱 토이
공구**입니다. 축은 두 개입니다. 보이면 `Evidence`, 들으면 intent draft.
둘 다 장비를 직접 움직이면 안 됩니다.

## Vision: 박스에서 Evidence로

YOLO 학습 파이프라인 자체는 표준입니다.

```text
사전학습 가중치 → 버전 있는 데이터셋 → train → best 가중치 → predict
```

팀이 말로 설명할 수 있어야 하는 것:

- epoch / batch / imgsz의 트레이드오프
- confidence와 NMS
- mAP, precision, recall — “학습됐다”의 근거
- train/val/test 분리와 과적합 징후

Roboflow에서 `project.version(N)`으로 받는 이유는 P2의
`TraceContext.dataset_version`과 같습니다. “어떤 데이터로 학습한 모델인가”가
결과에 붙지 않으면 비교가 불가능합니다.

### adapter 밖으로 나가면 안 되는 것

ultralytics `Results` 객체, OpenCV 이미지, 파일 경로. P2 Vision port는
`AssetRef`를 받아 `Evidence[]`만 반환합니다. 박스·클래스·confidence는
스키마 필드입니다. 아키텍처 테스트가 이 누출을 이미 막습니다.

학습은 런타임이 아닙니다. 저장소에는 가중치가 아니라 데이터 버전과
config가 남습니다.

### 실습 코드에서 본 혼선

`YOLO_SIMPLE/train.py`는 비표준 가중치명(`yolov8n-det.pt`)에 세그멘테이션
데이터 경로(`datasets_seg`)를 detection 학습과 섞습니다. 태스크
(detect/segment)와 모델·데이터가 한 줄에 맞는지가 실습보다 중요한
점검입니다.

교육 후반의 YOLO-World / YOLOE는 프롬프트로 클래스를 바꿉니다. 유연성은
있지만, 열린 어휘를 곧장 실행 허용 목록으로 쓰면 안 됩니다. 검출 클래스
후보는 policy의 allowlist와 음성 쪽 대상 목록과 **같은 집합**이어야
합니다. 프롬프트가 그 집합을 조용히 넓히면 안 됩니다.

## 음성: 로컬 게이트, 클라우드 전사, 구조화 추출

3단은 비용·프라이버시 때문에 나뉜 설계입니다.

```text
상시 로컬 웨이크워드 (경량 TFLite)
        ↓ 통과 후에만
고정 길이 STT (클라우드 Whisper)
        ↓
LLM 키워드 추출
```

오디오 기본값은 16 kHz, int16, mono입니다. 장치 선택과 파형 확인 도구가
없으면 모델 튜닝을 할 수 없습니다. 웨이크워드 임계값(실습은 confidence
0.3)은 현장 소음에서 다시 잡습니다. 오탐과 미탐의 교환입니다.

고정 5초 녹음은 말이 길면 잘리고 짧으면 침묵을 보냅니다. 개선은 VAD로
끝점을 잡는 쪽이지만, 그 전에 STT 실패를 성공 텍스트로 바꾸지 않는 것이
먼저입니다.

### 자유 텍스트 파싱이 깨지는 방식

`keyword_extraction.py`는 GPT-4o 응답을 `/`로 나누고, 조각이 2개가 아니면
`None`을 반환합니다. 모델이 괄호·한글·JSON을 조금만 섞어도 전체가
사라집니다. 추출인데 `temperature=0.5`이고, 도구 목록에 목적지(`pos1`)가
섞여 있습니다.

이것이 P2가 Pydantic 스키마와 `PipelineError`를 택한 이유입니다.

- LLM 출력은 `DecisionDraft`(또는 음성용 intent draft)로만 받는다.
- 형식 위반·미지 evidence 인용은 명시적 실패다.
- allowlist 정책이 최종 수용을 결정한다.
- 프롬프트도 코드처럼 버전(`prompt_version`)을 붙인다.

`class_embeddings.json`은 발화 어휘와 검출 클래스를 가깝게 붙이는 힌트입니다.
유사도는 증거가 아니라 매칭 후보입니다. 없는 클래스를 만들어 내면 실패입니다.

실습의 다른 결함은 adapter로 숨기기 전에 고칠 패턴입니다.

- `MicController.record_audio()`가 메서드 안에서 새 컨트롤러를 또 만든다.
- 장치 인덱스, 임계값, 녹음 길이가 코드에 박혀 있다.

## 두 축을 한 판정으로 모을 때

교육 시나리오의 행복한 경로는 이렇습니다.

1. 음성이 `hammer`와 `pos1`을 추출한다.
2. YOLO가 `hammer` 박스를 낸다.
3. depth와 캘리브레이션이 베이스 좌표를 낸다.
4. 로봇이 집는다.

P2에서 같은 경로의 실패 모드는 정상 판정이 되면 안 됩니다.

| 실패 | 교육 코드의 경향 | P2 |
| --- | --- | --- |
| LLM이 형식 위반 | `None` / 경고 | `PipelineError` |
| 장면에 물체 없음 | 빈 결과로 진행할 여지 | evidence 없음 → `needs_review` |
| 없는 evidence 인용 | 검사 없음 | policy가 실패 |
| provider 타임아웃 | 예외 없이 멈추거나 무시 | 단계·코드가 있는 오류 |
| 열린 어휘가 새 공구를 만듦 | 프롬프트 유추 규칙 | allowlist 밖이면 거부 |

모델 선택은 아직 `docs/planning/project-brief.md`의 질문입니다. 이 문서가 고정하는 것은
**출력이 스키마를 통과하기 전에는 실행 계층에 닿지 않는다**는 점입니다.

실행 계층의 제약과 정지는 [execution.md](execution.md)입니다.
