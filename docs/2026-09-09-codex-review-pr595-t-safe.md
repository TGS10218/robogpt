# PR #595 모션·기구학 Audit 및 T-SAFE 투입 조건

| 항목 | 근거 / 판정 |
| --- | --- |
| 검토 대상 | [PR #595](https://github.com/jaebeom/ROKEY_P2_B2/pull/595), 이미 머지됨 |
| 원 PR head | `7684feb2b072cf3fa4643b6fffcca618b4b1138f` |
| 최초 검토 main | `82174539f228d57e9b4b00b59e67ff2bf1309f7e` |
| 최종 통합 기준 main | `4c4ed8cc47f597b88ee895b22d35a78ace7e24f8` (#608·#609·#612·#613·#617 및 실기 기록 포함) |
| 범위 | 선닫힘, 패드 돌출 보정, 손목 특이점 방어, 파지력 관측 격리 |
| 구현 진입점 | 계획 문서의 `_attempt`에 해당하는 실제 메서드는 `PickAndPlaceUseCase._execute` |
| 투입 판정 | **조건 미충족 시 NO-GO. 소프트웨어 검증은 실기 안전 인증이 아니다.** |
| 미수행 | 로봇 구동, 하드웨어 정지 거리 측정, 실제 DH/URDF 기반 전체 경로 IK·충돌 검증 |

파지 상태 머신의 정본은 [파지 계약 §4 및 합의된 §9](../inbox/주제/웹-ROS-통합-아키텍처/파지-계약-설계.md)다.
이 문서는 이번 변경의 근거·실행 계약 차이·검증 한계를 기록한다. 작업 도중 #397이 main에
반영되었으며, 최종 파지 결과 불명은 그 계약대로 추가 동작 없이 FAILED로 끝낸다. 읽기 전용
후퇴 안전 검증과 재질의 재시도는 아직 구현되지 않았으므로 결과 불명을 자동 복구하지 않는다.
최초 실기는 `attempt_budget: 1`로 제한하고 실패 후 새 관측으로 다시 시작한다. 승인 위치와
PLAN별 TF 캐시 등 #397의 나머지 실행 계약은 이 변경이 구현 완료했다고 주장하지 않는다.

## 1. 발견 사항과 수정

| 위험 | 확인한 코드 | 수정 결과 |
| --- | --- | --- |
| 열린 패드로 DESCEND | `_execute`: APPROACH 직후 DESCEND | PRE_CLOSE 완료 및 실측 폭 여유 확인 후 DESCEND |
| 패드 돌출 미보정 | `stage_pose("grasp")`가 입력 위치 그대로 사용 | task worker에서 tool +Z 돌출의 반대 방향으로 TCP 보정 |
| 기동 전 idle을 그리퍼 완료로 오인 | 명령 직후 cached BUSY=0으로 `_wait_not_busy` 종료 가능 | 명령 이전 상태 폐기; 명령 후 BUSY 관측→해제 요구 |
| J5 누락이 정상 속도 | `wrist_speed_scale(None)`이 1.0 | 누락·비유한·금지 영역은 예외→전송 전 실패 |
| 잠금 안 추가 DSR 조회 | `_wrist_scaled_limits`의 동기 `get_current_posj` | node가 검사한 동일 관절 샘플을 driver에 전달; 추가 조회 제거 |
| 경로 중 특이점/관측 단절 | 전송 전에만 J5 검사 | 이동 중 신선도·J5 경계·샘플 사이 경계 통과 감시; 실패 시 stop 요청 |
| 실패 직후 다음 모션 | APPROACH 실패가 다른 후보 재시도로 이어짐 | APPROACH·DESCEND 실패는 작업 종료; PRE_CLOSE 실패도 재시도 없음 |
| 낮은 요청 속도의 상향 | stage 최소값 및 driver의 `max(..., 1.0)` | 잘못된 낮은 요청은 거절될 값으로 유지; driver 최저 속도 강제 제거 |
| 힘의 의미·물리 배관 혼동 | 진단값/추정값과 실제 적용값 구분 필요 | #608의 관측 의미 유지; hardware `move_gripper`는 폭 인자만 받음 |

정지 API 성공은 정지 요청의 성공이다. `_abandon`은 이제 `halt requested, standstill not
confirmed`로 보고한다. 실제 정지를 입증하거나 안전 등급 정지를 대체한다는 뜻이 아니다.
stop 요청 실패는 별도 실패 메시지를 유지한다. 정지·E-stop 경로에 그리퍼 열기를 추가하지 않았다.

## 2. 실행 순서와 폭·깊이 수식

실제 실행은 `APPROACH → PRE_CLOSE → DESCEND → GRIP → VERIFY → LIFT`다.
`BeforeLiftVerifier`가 최종 close의 성공·실측 폭·holding 판정·명시적인 폭 불일치를
검사한다. 기존 `AfterLiftVerifier`는 LIFT 후 새 관측으로 별도 수행한다. LIFT 전 피드백을
LIFT 후 관측으로 재사용하지 않는다. ROS adapter의 읽기 전용 관측은 아직 `None`이므로
실기에서 LIFT 후 검증은 여전히 수행되지 않는 한계가 있다. 이를 성공 판정으로 표기하지 않는다.

PRE_CLOSE는 팔의 `MotionStage`가 아니라 그리퍼 단계다. 기존 WS 숫자 계약을 유지하기 위해
`PRE_CLOSE`는 APPROACH의 번호 1, `VERIFY`는 GRIP의 번호 3으로 보고하고 메시지로 구분한다.
LIFT=4, DONE=8은 유지한다. PRE_CLOSE의 `grip_detected=False`는 정상일 수 있다. 물체는 아직
접촉하지 않아야 하므로, 이 단계의 허용 조건은 holding bit가 아니라 실측 개방 폭이다.

### 2.1 선닫힘 여유

추정 물체 폭을 `w`, 양쪽 합산 여유를 `M`, 개방 폭 허용 오차를 `εg`라고 하면:

```text
w_pre = w + M
M ≥ εw + 2 εc + 2 c + εg
0 < εg < M
w_pre ≤ gripper_stroke_max
```

`εw`: 물체 전체 폭 추정 오차 상한, `εc`: 중심 위치의 한쪽 오차 상한,
`c`: 패드 한쪽당 필요한 비접촉 간격. 모두 현장 측정·형상 확인으로 정한다.
코드의 `pre_close_margin_m`이 M, `pre_close_tolerance_m`이 εg다.
이 두 설정만으로 εw·εc·c가 측정되었다고 판정하지는 않는다.

실측 `w_measured`가 유한하고 `|w_measured − w_pre| ≤ εg`이며
`w < w_measured ≤ stroke_max`일 때만 하강한다. 설정 여유는 전체 폭 기준이며, 한쪽당
M을 더해 두 배로 적용하지 않는다. stroke를 넘으면 자르거나 최대 폭으로 대체하지 않고 거절한다.
양자화 보정값은 만들어 넣지 않는다. PRE_CLOSE 실패 시 DESCEND·open·RETRACT·후보 재시도를 하지 않는다.

### 2.2 39.3 mm의 기준과 부호

[실측 원기록 §3–5](../inbox/주제/마스터PC-작업기록/2026-09-08_1700_잡기실습-파지조준-6회실패와-그것을-푸는-것.md)의
39.3 mm는 **완전 열림에서 완전 닫힘까지의 전체 패드 쓸림**이다. 물체 높이 18–28 mm보다
크므로 열린 채 하강 후 닫는 방식은 패드가 테이블을 누를 수 있다.
선닫힘 후 최종 파지까지의 잔여 쓸림을 무조건 39.3 mm라고 가정해서도 안 된다.

base 프레임 후보 TCP 위치 `p_ref`, 파지 방향의 회전 `R`, tool +Z 단위 벡터 `u=R(0,0,1)`,
후보 기준 대비 실제 패드 돌출 증가량 `δ`에 대해:

```text
p_descend = p_ref − δ u
z_descend = z_ref − δ u_z
p_approach = p_descend − approach_offset u
p_lift = p_approach
```

수직 하향 tool이면 `u_z=−1`이므로 **39.3 mm 돌출은 TCP base z를 39.3 mm 높이는 보정**이다.
`z -= 39.3 mm`를 전역 적용하는 코드는 반대 방향으로 더 내려가므로 금지한다. 기울어진 tool은
x·y에도 보정이 생긴다. mm→m 변환 후 `δ=0.0393`을 사용한다.

`pad_extension_m`은 이 δ이며, task worker가 정확한 TF 시각으로 base 변환한 뒤 한 번만
적용한다. APPROACH·DESCEND·LIFT·RETRACT가 같은 보정 기준을 사용한다. 보정된 TCP 목표는
기존 MoveLine workspace 검사 대상이다. 다만 **TCP의 workspace 포함은 패드 전체의 무충돌을
보증하지 않는다.** 실제 패드 최저점·물체·테이블·주변 장애물의 swept volume을 별도 확인해야 한다.

후보가 이미 닫힌 패드 기준으로 생성되었다면 전체 쓸림을 다시 더하지 않는다.
폭별 돌출을 `ℓ(w)`라 할 때 잔여 쓸림은 `ℓ(w_final)−ℓ(w_pre)`다. 원기록의 폭 간 선형
근사는 연속 기구학 캘리브레이션이 아니다. `δ`의 기준이 불명확하거나 패드 최저점과 TF가
맞지 않으면 **NO-GO**다. 실측의 TCP가 패드 아래인 배치도 있으므로 TCP z만 보고 바닥 충돌을
판정하지 않는다. 39.3 mm는 테스트와 수식의 근거이며, 출처 없는 live 기본값으로 넣지 않았다.

### 2.3 완료 판정과 설정 호환성

그리퍼는 명령 후 BUSY 진입과 해제를 모두 관측해야 한다. 명령 이전 값과 기동 전 idle은
완료가 아니다. BUSY를 관측하지 못한 무동작 명령도 보수적으로 시간 초과 처리한다.
기존 최대 160회×50 ms=8초 polling 예산을 늘리거나 줄이지 않았다. vendor 서비스 호출 지연과
스케줄링까지 포함한 hard real-time 8초 상한을 보장하는 것은 아니다.
현재 vendor status에는 명령 ID가 없으므로 외부 동시 명령과 DDS 지연 큐까지 구별하는 보장은 없다.
최초 실기는 단일 제어 세션·단일 vendor command 발행원으로 제한한다.

새 필수 설정 세 개는 배포 YAML에 `null`로 남는다:

```yaml
pre_close_margin_m: null
pre_close_tolerance_m: null
pad_extension_m: null
```

현장 측정 후 `config/local/pick_and_place.local.yaml`에만 기입한다. `null`·누락은 구성 거절이다.
`ExecuteMotionStage.srv`에는 `has_pad_extension`과 `pad_extension_m`이 추가되었다.
API와 task worker가 동일 인터페이스로 함께 재빌드되어야 한다. 새 API는 구형 request 타입을
전송 전에 거절하고, 새 worker는 `has_pad_extension=False` 요청을 거절한다.
ROS 인터페이스 빌드 및 배포 조합 검증은 마스터 PC 측 검증 항목이다.

## 3. 손목 특이점 수학 Audit

### 3.1 검증 가능한 것과 검증할 수 없는 것

이상적인 구형 Z–Y–Z 손목의 각속도 Jacobian은 다음과 같다. 각 열은 J4·J5·J6 축의 방향이다.

```text
Jω = [[0, −sin(q4), cos(q4) sin(q5)],
      [0,  cos(q4), sin(q4) sin(q5)],
      [1,        0,         cos(q5)]]

det(Jω) = −sin(q5)
eigenvalues(Jωᵀ Jω) = {1, 1+|cos(q5)|, 1−|cos(q5)|}
σ_min = sqrt(1−|cos(q5)|)
κ₂ = sqrt((1+|cos(q5)|)/(1−|cos(q5)|))
```

| \|J5\| | \|det Jω\| | σ_min | 조건수 κ₂ |
| ---: | ---: | ---: | ---: |
| 15° | 0.258819 | 0.184592 | 7.596 |
| 5° | 0.087156 | 0.061687 | 22.904 |
| 2° | 0.034899 | 0.024681 | 57.290 |
| 0.1° | 0.001745 | 0.001234 | 1145.915 |
| 0° | 0 | 0 | 무한대 |

J5=0 또는 kπ에서 J4·J6 축이 일치/반대 정렬되고 한 각속도 방향을 잃는다.
`ωr=cos(q4)ωx+sin(q4)ωy`라고 쓰면 `q̇6=ωr/sin(q5)`,
`q̇4=ωz−cos(q5)q̇6`다. 일반적인 ωr≠0에서 발산하는 축은 **J4·J6**다.
ωr=0인 특정 순간에 해가 존재해도 경로 전체의 유한 속도·가속도·연속 branch가 보장되지는 않는다.

위 식은 실제 M0609의 6×6 Jacobian 계산 결과가 아니다. 이 스냅샷에는 사용 가능한 것으로
검증된 전체 DH/URDF·실기 TCP·payload·경로 IK 결과가 없으므로, 어깨/팔꿈치 특이점이나
실제 전체 경로의 조작성은 인증할 수 없다. 전체 Jacobian에서는 길이와 각도 단위가 섞이므로
정규화 없이 작은 determinant 하나를 임계값과 비교해서는 안 된다. 확인된 모델과 단위 가중치로
SVD의 σ_min 및 실제 관절 한계를 함께 검사해야 한다.
근거: [Modern Robotics: singularities](https://modernrobotics.northwestern.edu/nu-gm-book-resource/5-3-singularities/),
[manipulability](https://modernrobotics.northwestern.edu/nu-gm-book-resource/5-4-manipulability/).

### 3.2 기존 감속 식의 한계와 수정

허용 영역에서는 `s=min(1, |sin(J5)|/sin(15°))`로 vel·acc를 낮춘다.
`|sin(J5)| ≤ sin(2°)`는 감속값 0으로 전송하지 않고 즉시 거절한다. 허용 영역의 s는
양수이므로 이 식 자체가 zero-speed 대기를 만들지는 않는다. 또 이 값은 전송 시 한 번 정해지는
배율이지 이동 중 갱신되는 제어기나 DLS가 아니다.

따라서 시작점 J5=20°, 종점 J5=−20°는 둘 다 시작점 게이트를 통과해도 중간에 0을 지난다.
연속 제어라 해도 `s→0`으로만 해결하면 경계에 점근 접근하며 완료하지 못할 수 있다.
관절 가속도는 `J⁻¹(ẋ̇−J̇q̇)`에도 좌우되므로 Cartesian acc 배율만으로 발산을 막았다고
할 수 없다. 기존 잠금의 재진입 데드락을 입증한 것은 아니나, 잠금 안의 추가 동기 DSR 조회는
대기 시간을 늘리고 관측을 굶길 수 있어 제거했다. vendor `amovel` 호출 자체의 bounded return은
이 코드만으로 보장하지 않는다.

구현한 방어는 다음과 같다:

```text
전송 전: 관절 샘플 누락/오래됨/비유한 또는 J5 금지 영역 → 거절, amovel 없음
이동 중: 샘플 단절/오래됨/금지 영역 → stop 요청, 완료 아님
이동 중: 연속 관절 표기의 서로 다른 kπ 구간으로 점프 → stop 요청, 완료 아님
stop 실패: stop 실패를 따로 보고, 다음 후보 접근 없음
```

샘플 사이 경계 통과 감시는 이미 지난 경계를 알아채는 방어다. 예방적 경로 검증의 대체가 아니다.
같은 구간으로 돌아오는 샘플 사이 왕복도 검출을 보장하지 못한다.

### 3.3 실기에 필요한 통과/우회 조건

**오늘 적용하는 정책은 특이점을 자동 통과시키지 않는 것이다.** 아래는 경로 검증 계층에 필요한
허용 조건이며, 현재 코드에 존재하지 않는 IK 검증을 구현 완료로 주장하는 코드가 아니다.

```python
if not calibrated_model or not validated_continuous_joint_path:
    refuse("singularity-safe path is not established")
elif min_path_sigma <= sigma_limit or violates_joint_velocity_or_acceleration:
    refuse("choose another validated orientation / joint-space route")
elif min_path_wrist_clearance <= stopping_margin:
    refuse("insufficient stopping margin")
else:
    execute_with_fresh_joint_monitor_and_controller_limits()
```

정지 여유의 보수적 필요조건은, 모든 각도·시간 단위를 맞추어:

```text
stopping_margin ≥ J5_speed_bound × (detection_delay_bound + stop_latency_bound)
                  + braking_travel_bound + model_and_encoder_uncertainty
```

2° 상수는 이 조건을 만족한다고 실측된 값이 아니다. 데이터 최대 간격만으로 stop latency나
제동 거리를 대신하지 않는다. 전체 경로의 충분한 여유가 확인된 시작 자세·파지 방향만 사용한다.
불허 경로는 충분한 공간에서 검증된 관절 공간 경유 자세나 다른 파지 방향으로 **다시 계획**한다.
그 자리에서 같은 `movel` 재전송, 임의 J4/J6 jog, 에러 후 자동 모드 변경으로 탈출하지 않는다.

Doosan의 `DR_AVOID`, `DR_TASK_STOP`, `DR_VAR_VEL`은 서로 다른 경로/속도 정책이다.
현재 컨트롤러 버전과 활성 설정을 읽어 확인해야 하며 이 패치는 설정을 자동 변경하지 않는다.
[공식 V3.2.2 set_singularity_handling](https://manual.doosanrobotics.com/en/programming-manual/3.2.2/publish/set_singularity_handling-mode)을
실제 설치 버전과 대조한다. 특히 자동 회피에 따른 경로 변화는 주변 충돌 검사 없이 허용하지 않는다.

## 4. 파지력 정책 ⓑ

마찰원 `sqrt(f_t1²+f_t2²) ≤ μ F_n`에서 수직·대칭·미끄럼 없는 두 손가락을 가정하면
손가락당 최소 법선력은 `F_n,min = m(g+a)/(2μ)`다. 회전 모멘트·비대칭 접촉·진동·마찰 변화까지
포함한 안전 파지력 인증식은 아니다. 손가락당 힘과 vendor의 총 파지력 정의도 같다고 가정하지 않는다.

`min_grip_force_n`은 관측용 계산이다. 유효 결과를 `minimum_normal_force_per_finger_n`으로
로그에 남기고 `applied_force_n=unknown policy=telemetry_only`를 함께 기록한다.
mass·μ가 없는 실기 경로에 추정 기본값을 주입하지 않았다. 범위 밖 값은 기존처럼 거절하며 clamp하지 않는다.

`grip_force_n`은 3–40 N 범위의 진단 입력이며 실제 힘 설정이 아니다. 내부
`Rg2Hardware.move_gripper(width_register)`에서 force 인자를 제거하여 계산값·설정값이
물리 명령으로 넘어갈 경로를 차단했다. vendor에는 폭 문자열만 전송한다.
WS `force_n`은 #608 계약에 따라 설정 기준값 또는 유효한 마찰 추정값이다. 실제 적용 힘의
read-back이 아니며, 로그에는 적용 힘을 unknown으로 기록한다. 마스터 PC의 기존 vendor `rgfr`는
별도 상태로 남는다. 그 값을 이 패치가 설정하거나 읽어 확인했다고 보고하지 않는다.

### 4.1 동시 머지 #606과의 통합

작업 중 main에 [#606](https://github.com/jaebeom/ROKEY_P2_B2/pull/606)이 머지되었다.
2 Hz telemetry와 stale REST 거절 변경 및 테스트를 유지했다. 이후 #608이 `force_n`의 의미를
설정 기준값/마찰 추정값으로 확정했으므로 최종 통합에서는 그 의미와 `observed_grip_force_n`
함수를 유지했다. 실제 힘은 이 필드에서 추론하지 않는다. 최초 브랜치의 실제 힘 null 해석을
그대로 덮어쓰지 않고 새 계약에 맞췄다. `cone_force_n`은 관측만 바꾸고 close의 진단 인자는
설정 기준값을 유지한다. 하드웨어는 어느 쪽 힘도 받지 않는다.

### 4.2 동시 머지 #603·#397·#602와의 통합

PR 생성 시 main에 #603(선닫힘), #397(ADR 개정), #602(QA)가 추가되어 충돌이 발생했다.
ADR·파지 계약 및 QA 추가 파일은 그대로 유지했다. #603과 겹친 실행 코드는 아래처럼
의도적으로 교체했으며, 설정/포트가 자동 호환된다고 주장하지 않는다.

| #603의 계약 | 이 패치의 대체 계약 / 이유 |
| --- | --- |
| `pre_close_ratio`, stroke까지 clamp | `pre_close_margin_m` + `pre_close_tolerance_m`; 여유 부족을 clamp로 숨기지 않고 거절 |
| `gripper_pad_z_offset_m`, `grasp_z_offset_m` | `pad_extension_m` + 명시 여부 필드; 보정 기준을 확정하고 모든 pick-side pose를 일관되게 보정 |
| `Gripper.preclose` | `Gripper.pre_close`; 명령 성공 외 실측 개방 폭 판정 필요 |
| PRE_CLOSE/DESCEND 실패 후 open·재시도 | 상태 불명에서 추가 동작하지 않고 FAILED |
| 최종 grip 불명 후 open·후퇴·기존 후보 재사용 | #397 §4에 따라 추가 동작 없이 FAILED; 안전 후퇴 입증 전 재시도 없음 |

**로컬 overlay를 명시적으로 마이그레이션하고 양쪽 ROS 이미지를 함께 재빌드해야 한다.**
옛 ratio를 단일 고정 margin으로 자동 환산하지 않는다. 대상 폭에 따라 필요한 여유가 달라진다.
옛 pad offset도 기준 확인 없이 새 필드로 복사하지 않는다. #603의 옛 필드/동작 기대 테스트는
새 여유·보정·무동작 실패 계약 테스트로 대체했다. #602 QA와 #606 telemetry 변경은 유지했다.

### 4.3 #608·#609·#612·#613·#617 및 실제 T-SAFE 기록

추가 main 변경도 대조했다. #608의 3–40 N 선행 거절과 관측 전용 cone 입력, #609의 Web→worker→WS
루프백 검증, #612의 폭 0 후보 거절, #617의 TF cache 60초 설정을 보존했다.
#613의 전체 개폐 두 점에 기반한 선형 offset 자동 계산은 이 패치에서는 검증된
`pad_extension_m` 설정으로 대체한다. **설정 마이그레이션을 요구하는 설계 변경**이다.
연속 폭별 기구학을 검증한 값으로 오인하거나 적용 기준을 혼합하지 않기 위해서다.

12:00 투입은 계획만 남은 상태가 아니다. 최신 [실기 원기록](../inbox/주제/마스터PC-작업기록/2026-09-09_1200_T-SAFE-R1-R4-실기.md)에
R1~R4 실패와 R5 보류 조건이 기록되어 있다. 이 세션이 실기를 수행한 것은 아니다.
파지점 장축 방향 변동과 손목의 180° 대칭/J6 누적 회전 문제도 남아 있다. 이 패치는 그 두 문제를
해결했다고 주장하지 않는다. 현재 R5는 홈에서 x·y·z·폭의 반복 관측 수렴을 확인해야 하며,
자가 관측 전역 Δz 추가로 우회하지 않는다. 이번 변경도 기본값이나 로봇에 자동 투입하지 않는다.

## 5. 검증 및 남은 투입 게이트

최종 통합 로컬 결과: **537 passed, 1 skipped**. skip은 `rclpy` 미설치로 실행하지 못한 기존 ROS
통합 검사다. Starlette/AnyIO의 기존 API 사용에 대한 deprecation warning 1개가 있다.
Ruff lint·format 및 아키텍처 불변식 검사와 `git diff --check`를 통과했다.
대상 테스트는 선닫힘 순서·실패 후 무하강,
폭 여유·stroke 한계, 하향/기울어진 tool의 39.3 mm 보정, 구형 ROS 인터페이스 거절,
BUSY 기동 지연, 전송 전 관절 누락, 이동 중 stale/특이점/경계 통과, stop 실패,
최종 파지 검증과 기존 LIFT 후 검증, force 로그·폭 전용 hardware 호출을 포함한다.
이상적인 ZYZ 손목의 determinant 식도 여러 각도에서 검산한다.

로컬에는 해당 main의 관련 파일 스냅샷을 구성했다. 전체 리포지토리 pytest·문서 링크·컨테이너
빌드 통과는 원격 CI로 별도 확인해야 하며 부분 스냅샷의 통과를 전체 통과라고 부르지 않는다.
ROS를 소싱하거나 로봇을 구동하지 않았다. 실기 gate와 전체 CI가 끝나기 전 draft를 유지한다.

특히 [#391](https://github.com/jaebeom/ROKEY_P2_B2/issues/391)의 완료 보고 이후 82–116 ms 미기동
구간 때문에 `STATE_STANDBY(1)`만으로 정지·완료·다음 명령 허용을 확정하지 않는다.
관절의 실제 기동→정착 관측을 확인한다. 이번 BUSY 보강 또한 이 구분을 그리퍼에 적용한 것이다.

## 6. T-SAFE: 최초 1회 기동의 현장 체크포인트 5개

1. **단일 제어·정지:** 중복 node/명령 발행원 없음, E-stop 접근 가능, STANDBY 뒤 실제 기동→정착 로그 확인.
2. **좌표·패드:** base/tool 방향·m/mm·TCP 기준 일치, 39.3 mm 보정 부호/중복 없음, 패드 최저점의 바닥 여유 확인.
3. **선닫힘:** APPROACH에서 BUSY 1→0, 실측 폭이 물체보다 넓고 허용 오차 내, 그 뒤에만 DESCEND 확인.
4. **특이점:** 경로 전체 J5/IK 여유와 정지 거리 확인, 관절 샘플 신선, 튐·경고·단절이면 즉시 중단.
5. **파지·힘:** GRIP→VERIFY→LIFT 순서, 빈손/폭 불일치면 LIFT 금지, 계산 힘은 로그만·실제 힘 미관측 표시 확인.

하나라도 확인되지 않으면 해당 실기 실행은 NO-GO다. 코드나 기본값을 바꿔 gate를 우회하지 않는다.

## 7. 아키 적용 판정 (09-09)

결정: 임재범(09-09) 「권고대로 진행」. §1~§6은 감사 원문이고 이 절만 적용 결과다.

**[#611](https://github.com/jaebeom/ROKEY_P2_B2/pull/611)은 통째로 머지하지 않고 닫았다.** 그 PR은 `#603`의 `pre_close_ratio`와 `#613`의 폭별 패드 선형식을 `pre_close_margin_m`·`pad_extension_m: null`로 갈아끼운다. 로컬 YAML이 비면 P&P가 전부 거절되고, `#626`이 만진 워커·`poses.py`와도 겹친다. CI 초록은 실기 GO가 아니다 — 위 표의 투입 판정이 그대로다.

다음 실기 카드는 **§6 다섯 줄**이다. 코드 없이 NO-GO를 유지한다.

잘라 옮긴 코드는 두 줄이다. 둘 다 「없는 관측을 성공으로 읽지 않는다」. [#631](https://github.com/jaebeom/ROKEY_P2_B2/pull/631)으로 `main`에 들어갔다.

| 항목 | 이유 | PR |
| --- | --- | --- |
| 그리퍼 BUSY 상승 에지 | `_wait_not_busy`가 명령 직후 캐시된 `BUSY=0`을 완료로 본다 | [#631](https://github.com/jaebeom/ROKEY_P2_B2/pull/631) |
| 손목 배율에 검사한 관절을 넘긴다 | `wrist_speed_scale(None)`이 1.0이고, 잠금 안 `get_current_posj`가 그 `None`을 만들 수 있다 | [#631](https://github.com/jaebeom/ROKEY_P2_B2/pull/631) |

넣지 않는 것:

- 이동 중 J5 재감시 — 큐 55. **ⓐ로 닫힘**(임재범 전결 09-09): 전송 직전 1회 + 이동 중 육안 E-Stop. ⓑ 코드는 넣지 않는다. 동결 뒤 ⓑ는 새 문항.
- `pre_close_ratio` → `pre_close_margin_m` 교체, `pad_extension_m: null`, `ExecuteMotionStage.srv` 확장
- 자가 관측 Δz, `grasp_z_offset_m`에 자루 15 mm — 큐 56
- J6 ±180° — 이미 [#626](https://github.com/jaebeom/ROKEY_P2_B2/pull/626)

감사 문서 이관은 [#630](https://github.com/jaebeom/ROKEY_P2_B2/pull/630). 비전 [#627](https://github.com/jaebeom/ROKEY_P2_B2/pull/627)(40 mm 핸들 인셋)은 T-SAFE와 묶지 않고 따로 본다.
