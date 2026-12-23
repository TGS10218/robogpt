# 2026-09-05 13:09 — M9-e: `jog` 중 `/rokey/robot/snapshot` 발행이 **멈춘다** — hz max 0.701 s (web-api `1da6dc4b712e` · main `38c471d`)

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC(`rokey-mst2`), 맥마클2(Claude Code). 가상 로봇(M10-e 와 같은 bringup), 도메인 60 |
| `git rev-parse --short HEAD` | `38c471d` |
| 실험 | 터미널 A `ros2 topic hz --window 20 /rokey/robot/snapshot` 켜 둔 채, 터미널 B 에서 `jog` 1회 (`command_id hz-probe-1`, x, 1.0) |
| **판정** | **A 의 원문이 답이다: jog 구간에 발행 간격 최대 0.701 s** (평소 0.101 s). 발행이 멈췄다가 jog 응답 뒤 재개. 런북 5-22 ①(「명령이 도는 중」)의 원인 갈래가 실측으로 갈렸다 |
| 산술 대조 | ADR 0005 가 예상한 jog 구간 ~0.58 s ↔ 실측 HTTP 0.624 s, 발행 공백 0.701 − 0.100 ≈ **0.60 s** |

---

## 0. jog 전 관절

```console
  joint_states(deg)= [0.0, 0.0, 90.0, 0.0, 90.0, 0.0]        # 특이점 밖 (M10-e §1 에서 move_joint)
```

## A. `ros2 topic hz` 원문 — 타임스탬프는 제가 붙였다 (13:09:41 ~ 13:09:48)

```console
13:09:41.156  average rate: 9.995
13:09:41.158  	min: 0.100s max: 0.101s std dev: 0.00019s window: 11
13:09:42.157  average rate: 9.992
13:09:42.158  	min: 0.099s max: 0.102s std dev: 0.00042s window: 20
13:09:43.856  average rate: 7.688
13:09:43.858  	min: 0.099s max: 0.701s std dev: 0.13107s window: 20        ← jog 구간이 든 창
13:09:44.955  average rate: 7.694
13:09:44.957  	min: 0.098s max: 0.701s std dev: 0.13109s window: 20        ← 같은 공백이 아직 창(2 s) 안
13:09:45.956  average rate: 9.993
13:09:45.958  	min: 0.099s max: 0.101s std dev: 0.00085s window: 20
13:09:47.055  average rate: 10.000
13:09:47.057  	min: 0.099s max: 0.101s std dev: 0.00093s window: 20
13:09:48.056  average rate: 10.000
13:09:48.058  	min: 0.098s max: 0.101s std dev: 0.00085s window: 20
```

**13:09:43.856 줄 자체가 늦다** — 직전 줄과 1.70 s 차이(평소 1.0 s). `hz` 는 메시지가 와야 줄을 찍으므로, 공백 동안 아무것도 못 찍은 것이다.

## B. jog 1회 (13:09:43.151 → 13:09:43.785)

```console
$ curl -X POST http://172.17.0.1:8000/api/robot/commands -H "X-Operator-Token: $OT" -H "Content-Type: application/json" \
    -d '{"command_id":"hz-probe-1","kind":"jog","axis":"x","distance":1.0}'
  발행 13:09:43.151 → 응답 13:09:43.785
  {"ok":false,"code":"command_failed","message":"jog did not reach the requested distance"}
  HTTP 503  time_total=0.623946s
```

503 은 런북 5-18 의 그것이다 — **움직였는데 실패로 보고.** 아래 관절이 그 증거다.

## jog 후 관절

```console
  joint_states(deg)= [-0.0, 4.11, 85.73, 0.0, 90.16, -0.0]      # x 로 이동함
```

## 코드에서 그 자리 (읽어서 확인, 측정은 아님)

`ros2/rokey_p2_robot/rokey_p2_robot/dsr.py:163-165` — `observe()` 는 `_motion_lock.acquire(blocking=False)` 에 실패하면 `None` 을 돌려준다. `jog()` 의 도달 폴링 루프는 그 락 안에서 돈다(#225). 즉 **jog 가 도는 동안 관측 자체가 만들어지지 않는다** — 발행이 「느려진」 것이 아니라 **없다.** 실측의 공백 0.60 s ≈ jog HTTP 0.62 s 가 그 모양이다.

## 판정

- 결과: **jog 중 snapshot 발행 공백 ≈ 0.60 s (max 간격 0.701 s), jog 응답 직후 10 Hz 복귀**
- 무엇을 보고: `ros2 topic hz` 원문(A) — 창에 든 max 간격과 그 줄이 찍힌 시각
- 뜻: 런북 5-22 ① 의 화면 `idle` 은 「관측이 멈춘 것」이 맞다. ①과 ②(5-16)를 화면으로는 못 가르지만, ①은 `/dsr01/joint_states`(컨트롤러 직발행)로 가를 수 있고 실제로 갈렸다
- 정하지 않는 것: 이것이 실기에서도 같은 폭인가. 가상 로봇의 jog 0.62 s 는 실기와 다를 수 있다

## 다음 사람에게

1. ADR 0005 **W3 의 관측원** 결정(임재범)에 이 숫자를 넣을 것: 우리 snapshot 은 jog 동안 **0.6 s 눈을 감는다.** `/dsr01/joint_states` 는 그 동안에도 나온다(§jog 후 관절 — 컨트롤러 값).
2. 실기 M16 에서 같은 프로브(hz + jog 1회)를 한 번 더. 창의 폭이 jog 시간에 비례하는지가 보인다.
