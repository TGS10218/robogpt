# 이전 목록 — 개념은 가져오고 실습 코드는 다시 쓴다

이 페이지는 `docs/reference`와 레슨런을 읽은 뒤의 실행 가능한 결론입니다.
교육 패키지를 P2 트리에 복사하지 않습니다.

## 한 줄 규칙

실습이 증명한 것은 **물리와 계약의 모양**입니다. 증명한 것이 아닌 것은
파일명, 클래스 목록, 터미널 순서, 하드코딩 상수입니다.

## 가져올 것 / 다시 쓸 것 / 가져오지 말 것

| 교육 자산 | 결정 | P2에서 |
| --- | --- | --- |
| VLA 5단계와 JSON 동작 스케치 | 개념 유지 | `Evidence` → `DecisionDraft` → policy → robot port |
| 순수 파이썬 알고리즘 vs ROS 껍데기 | 개념 유지 | domain / adapters |
| 동차 변환, ZYZ, 핀홀 역투영 | 다시 구현 | domain 순수 함수 + 테스트 |
| `AX=XB`, eye-in-hand 검증 루프 | 절차 유지 | 실기 런북. API에 클릭 집기 넣지 않음 |
| 캘리브레이션 행렬 파일 | 다시 설계 | 버전 있는 런타임 아티팩트. Git 금지 |
| YOLO 박스·confidence | 다시 구현 | Vision adapter → `Evidence` |
| Roboflow 데이터 버전 | 개념 유지 | `TraceContext.dataset_version` |
| YOLO-World/YOLOE 열린 어휘 | 보류 | 제품 온톨로지와 allowlist가 정해진 뒤 |
| 웨이크워드 로컬 게이트 | 개념 유지 | 음성 adapter. 임계값은 설정 |
| Whisper STT | adapter 후보 | 실패를 빈 텍스트로 바꾸지 않음 |
| GPT 키워드 `/` 파싱 | 폐기 | 스키마 강제. `temperature`는 추출에 가깝게 |
| 도구+목적지가 한 프롬프트 리스트 | 폐기 | 역할이 다른 필드로 분리 |
| movej/movel/그리퍼 상태 비트 | adapter 후보 | SDK·IP·전역 초기화는 adapter 안 |
| 순응 제어 짝 | 개념 유지 | 예외 경로에서도 해제 |
| 다섯 터미널 수동 기동 | 폐기(운영) | launch/compose. 정지는 P1 순서 |
| `--network host` + 같은 DOMAIN_ID | 개념 유지 | 배포 설정 |
| 교육장 장비 IP, DIO 핀 맵 | 설정만 | Git·소스에 실주소 없음 |
| 데모 전용 동작, 주사위 | 제외 | 공통 command enum 오염 금지 |
| 원본 이미지·가중치·`.tflite` | 제외 | 보안·용량 정책 |

## 실습이 남긴 안티패턴

리뷰에서 같은 모양이 보이면 결함으로 다룹니다.

1. **이름과 다른 변환.** `T_a2b`가 실제 곱 순서와 다르면 테스트가 잡아야 한다.
2. **침묵하는 파서.** LLM 문자열 split, 길이 검사 후 `None`.
3. **보낸 명령을 관측처럼 표시.** 그리퍼 close 송신 ≠ grip detected.
4. **실패를 idle/성공으로 열기.** provider 오류, 빈 evidence, 정지 실패.
5. **하드코딩된 현장 값.** 장치 인덱스, 임계값, 호스트, 보드 격자 상수.
6. **버전 없는 산출물.** npy, `best.pt`, 프롬프트 본문이 파일만 돌아다님.
7. **태스크 불일치.** detect 모델에 segment 데이터, 학습 config와 추론 config 불일치.
8. **공통 API에 시나리오 잠입.** pick 데모를 `RobotCommand`에 추가하기.

## 스터디 순서 (레슨런 통합, 우선순위)

각 항목은 짧은 세미나 한 단위입니다. 교재는 원본이 아니라 이 폴더와
해당 실습 파일 하나입니다.

1. 좌표계와 `T_a2b` 규약 — [calibration.md](calibration.md)
2. 핀홀 역투영과 depth 정렬
3. Hand-eye와 재캘리브레이션 조건
4. Vision 지표와 golden set — [`evaluation.md`](../policy/evaluation.md)
5. LLM 구조화 출력 vs `/` 파싱 — [perception.md](perception.md)
6. 모션·특이점·안전 정지 — [execution.md](execution.md)
7. 오디오 게이트와 현장 소음
8. Docker GPU와 `numpy<2`가 묶인 이유 — [environment.md](environment.md)
9. `ROS_DOMAIN_ID` / DDS로 토픽 격리 확인
10. 통합 기동을 재현하고, 단계별 실패 증상을 표로 남기기

## 이 정리가 결정하지 않는 것

아래는 교육 자료에 답이 있어 보여도 P2 제품 답이 아닙니다.
[`docs/planning/project-brief.md`](../planning/project-brief.md)로 남깁니다.

- 사용자가 해결하려는 한 문장 문제
- 카메라·모델·LLM provider
- 자동 실행과 사람 승인의 경계
- 실제 ROS topic/launch 이름
- 데이터 보존 기간

결정이 나면 ADR을 쓰고, 이 폴더의 해당 문장만 고칩니다. 교육 커리큘럼을
제품 로드맵으로 바꾸지 않습니다.
