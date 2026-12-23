# 실행 — 모션은 초안이 아니라 정책 뒤에 있다

교육 노트북은 `movej`/`movel`을 바로 호출합니다. P2 웹 관제는 그 자유도를
허용하지 않습니다. 공통 명령은 allowlist뿐이고, 관측 상태와 보낸 명령은
다른 채널입니다.

## 모션에서 기억할 구분

| 구분 | 의미 | 함정 |
| --- | --- | --- |
| movej | 관절 공간. 특이점이 없음 | 직선이 아님. 중간 궤적이 작업물을 칠 수 있음 |
| movel | 작업 공간 직선 | 역기구학 해가 여러 개. 특이점 가능 |
| 동기 | 호출이 모션 완료까지 막힘 | 단순하지만 정지 반응은 그 안에 묶임 |
| 비동기 (`amovej` 등) | 호출 직후 다음 줄 실행 | 완료 대기 없이 다음 명령을 내면 사고 |

`get_current_posx()`가 solution index를 같이 주는 이유는 “같은 자세의
좌표 표현이 여러 개”이기 때문입니다. 저장된 좌표를 재생할 때 해 번호가
빠지면 팔이 다른 팔꿈치로 접힙니다.

작업 좌표는 손으로 때려 넣지 않습니다. 교육 유틸의 직접 교시와
`get_cur_pos`/`jog`가 좌표를 얻는 공식 경로입니다. P2에서도 교시 산출물은
설정이지 소스 코드가 아닙니다.

## 그리퍼는 명령과 상태 비트다

연결은 두 층입니다.

- Digital IO: 핀 조합으로 열기/닫기. 폭·힘을 정밀하게 못 읽음.
- Modbus TCP: 폭·힘 명령과 상태 레지스터. 실습 `onrobot.py`가 이 맵을 보여 줌.

상태 비트에서 운영에 바로 쓰이는 것:

| 비트 의미 | 왜 폴링하는가 |
| --- | --- |
| Busy | 동작 중에 다음 명령을 넣지 않기 위해 |
| Grip detected | “닫힘 명령을 보냈다”와 “물체를 잡았다”를 구분 |
| 안전 스위치·세이프티 에러 | 무시하고 다음 pick으로 가면 안 됨 |

busy가 꺼질 때까지 기다리는 루프는 실습에 있습니다. P2 adapter는 그
폴링을 숨기고, 스냅샷에는 **관측한 상태**만 올립니다. 마지막 송신 명령을
grip detected처럼 표시하지 않습니다.

DIO 매핑(열기/닫기 폭)은 장비 WebLogic 설정에 있습니다. 코드가 그 매핑을
추측하지 말고, 구성을 주입받습니다. 장비 주소는 composition root의
설정이며 Git에 넣지 않습니다.

## 순응·힘 제어는 짝이다

접촉 작업의 기본 패턴:

```text
task_compliance_ctrl → set_desired_force → check_force_condition
        → release_compliance_ctrl
```

순응을 걸었으면 반드시 해제합니다. 예외 경로에서도 해제가 빠지면 팔이
부드러운 상태로 남습니다. 교육 예제는 예외 처리가 거의 없습니다. P2는
실패 시 idle로 위장하지 않고, 안전 정지 순서를 먼저 탑니다.

`move_periodic` 같은 반복 동작은 데모에는 유용하고 공통 관제 API에는
넣지 않습니다.

## SDK 특성은 adapter 안에만

두산 파이썬 바인딩은 `DR_init` 전역을 import 전에 채워야 합니다.
노드 id, 모델명, 전역 순서 의존은 전형적인 adapter 세부사항입니다.
application과 domain은 이 심볼을 모릅니다.

## P2 관제 경계

웹에서 로봇을 만지는 경로:

```text
UI → FastAPI 스키마·인증 → RobotControlPolicy → RobotControl port
        → ROS/실기 adapter → 관측 스냅샷
```

공통 allowlist는 `home`, `jog`, `stop`, `emergency_stop`입니다.
pick-and-place 데모 동작, 주사위, 임의 스크립트는 이 enum에 추가하지
않습니다. 시나리오가 필요하면 별도 use case가 policy를 거칩니다.

상태는 한 단어로 합치지 않습니다.

| 상태 | 소유 |
| --- | --- |
| 관리 작업 (idle/running/stopping/failed) | runtime store |
| 링크 (connected/stale/…) | adapter 관측 |
| 모션 (idle/moving/…) | adapter 관측 |
| worker 생존 | supervisor 관측 |

정지 순서는 P1에서 계승한 불변 조건입니다.

```text
emergency stop → managed worker 확인 → worker 종료 → idle
```

앞 단계가 실패하면 idle로 열지 않습니다. 화면만 대기처럼 보이면
안 됩니다.

이 실행 계층이 어떤 프로세스 조각 위에 붙는지는
[environment.md](environment.md)입니다.
