# 평가 전략

Vision·LLM 기능은 데모 몇 건의 성공보다 재현 가능한 평가 집합을 먼저 만듭니다.

| 계층 | 기본 CI | 별도 평가 작업 |
| --- | --- | --- |
| 스키마·정책 | 모든 PR에서 실행 | 동일 |
| fake provider | 모든 PR에서 결정론적으로 실행 | 동일 |
| 실제 provider 계약 | mock 응답으로 실행 | 필요 시 샌드박스 호출 |
| golden dataset | 작은 비식별 subset | 전체 버전 dataset |
| 지연·비용 | 실행하지 않음 | 모델·버전별 기록 |

## 최소 지표

- Vision: 클래스별 precision/recall/F1 또는 task에 맞는 IoU·OCR 정확도
- LLM: schema 유효률, evidence 인용 정확도, unsupported claim 비율
- End-to-end: 자동 수용 정확도, `needs_review` 비율, 치명 오류의 fail-closed 비율
- 운영: p50/p95 지연, 요청당 비용, provider 오류율

모든 결과에는 dataset, preprocessing, model, prompt, schema 버전을 붙입니다. 모델이 바뀌면 같은 golden set으로 이전 버전과 비교하고, 임계값 변경은 별도 PR과 근거를 요구합니다.
