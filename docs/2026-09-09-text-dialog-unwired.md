# 2026-09-09 — 텍스트 실습(「드라이버 잡아줘」)이 지금 불가능한 이유

> **의견서입니다. 규범이 아닙니다.** 인용은 전부 `f12fd19` 기준 `파일:줄` 이고, 이 문서가
> 새로 정한 것은 없습니다. 작성: 마스터(클로드3), 2026-09-09 18:2x, 임재범 지시.
> 판단이 필요한 항목은 §6 에 모았고 결정은 임재범·4인 합의입니다.

## 결론

**고장이 아니라 미배선입니다.** `POST /api/dialog/turns` 는 존재하고 인증도 걸려 있지만,
실기 구성(`main_ros`)이 **의도 추출기와 정책을 넘기지 않아** 매 호출이 `503 dialog_unwired`
로 끝납니다. 그리고 넘길 **실제 추출기 자체가 아직 없습니다** — 있는 것은 테스트용 fake 하나뿐입니다.

그래서 「텍스트를 쳐서 OpenAI 로 잡게 한다」는 **띄울 프로세스를 못 찾은 문제가 아니라
만들지 않은 조각의 문제**입니다.

## 1. 무엇이 이미 있나

| 있는 것 | 어디 |
| --- | --- |
| 텍스트 턴 엔드포인트 | [`api/app.py:285-287`](../src/rokey_p2/api/app.py) — `POST /api/dialog/turns`, 운영자 토큰 필요 |
| 턴 처리 로직 | [`api/dialog_http.py`](../src/rokey_p2/api/dialog_http.py) — `submit_dialog_turn` |
| 추출기·정책 포트(계약) | [`ports/speech.py`](../src/rokey_p2/ports/speech.py) `IntentExtractor` · [`domain/policy.py:52`](../src/rokey_p2/domain/policy.py) `VoiceIntentPolicy` |
| 최종 의도 계약 | [`msg/VoiceIntent.msg`](../ros2/rokey_p2_interfaces/msg/VoiceIntent.msg) — `action` + `slot_names`/`slot_values` + `confidence` + `status` |
| 오케스트레이션 | [`application/voice_pipeline.py`](../src/rokey_p2/application/voice_pipeline.py) — STT → 추출 → 정책, 단계별 실패까지 |
| STT 단계 | [#620](https://github.com/jaebeom/ROKEY_P2_B2/pull/620) — `rokey_p2_voice/stt_node.py`(OpenAI Whisper, `api_key_env` 기본값 `OPENAI_API_KEY`) |
| 결정론적 한국어 사전 | [#620](https://github.com/jaebeom/ROKEY_P2_B2/pull/620) — `rokey_p2_voice/lexicon.py` |

**「드라이버 잡아줘 → 행동: 잡기 / 대상: screwdriver」 라는 목표 형태는 이미 계약으로 있습니다.**
`VoiceIntent.msg` 의 `action` + `slots` 가 그 모양입니다.

## 2. 무엇이 없나 — 증거 사슬

```
api/app.py:116        dialog: DialogBinding | None = None,
api/app.py:126        dlg = dialog if dialog is not None else DialogBinding()
api/main_ros.py       dialog 참조 0건  (:277 create_app( 호출에 dialog 인자 없음)
api/dialog_http.py:39 """Filled by a test (or a later composition).
                         Fake/main_ros leave it empty."""
api/dialog_http.py:41 extractor: IntentExtractor | None = None
api/dialog_http.py:42 policy: VoiceIntentPolicy | None = None
api/dialog_http.py:61 if extractor is None or policy is None:
api/dialog_http.py:62     return 503, {"ok": False, "code": CODE_UNWIRED, ...}
```

실기 구성이 `dialog` 를 안 넘기므로 `DialogBinding()` 이 **빈 채로** 만들어지고, 첫 검사에서
바로 503 이 나갑니다. **코드 주석이 이 상태를 의도된 것으로 적고 있습니다** — 「Fake/main_ros
leave it empty」.

그리고 넘길 물건이 없습니다:

```
$ git grep -ln "IntentExtractor" -- src/rokey_p2/adapters
src/rokey_p2/adapters/__init__.py
src/rokey_p2/adapters/fake.py        ← :69 class FakeIntentExtractor
```

**실제 provider 어댑터는 0건입니다.** `adapters/` 에 OpenAI 를 부르는 코드가 없습니다
(STT 쪽은 `rokey_p2_voice/stt_node.py` 가 ROS 노드로 따로 부릅니다).

## 3. #620 이 채운 것과 남긴 것

#620 은 **음성 앞단**을 채웠습니다. 남긴 빈칸이 무엇인지도 계약 안에 적어 두었습니다 —
[`msg/VoiceTranscript.msg`](../ros2/rokey_p2_interfaces/msg/VoiceTranscript.msg) 원문:

> SENTINEL: empty arrays mean "no alias in the table appeared in this text".
> They do NOT mean "no tool was mentioned" — paraphrases such as `못 내리찍는 거`
> are intentionally absent from the table and **must still be resolved by the
> intent extractor**.

즉 **직접 호명**(「드라이버」·「망치」)은 `lexicon.py` 의 표가 LLM 없이 처리하고,
**의역·기능 서술**(「돌려서 볼트 조이는 거」·「못 내리찍는 거」)은 **추출기 몫으로 남겨 둔 것**입니다.
임재범이 요구한 「추정」이 정확히 그 자리입니다.

`lexicon.py` 가 표로 막아 둔 함정 둘도 그대로 유효합니다 — `몽키스패너` 가 `스패너` 로
잘못 잡히는 것(최장일치), `못` 이 부정 부사라 `못 줘` 가 `nail` 로 잡히는 것(1음절 별칭 금지).

## 4. 화면 문구가 두 상태를 못 가릅니다

오늘 오후 웹 화면에 `dialog_unwired — 대화가 이 구성에 연결되지 않았습니다` 가 떴습니다.
문장 자체는 정확하지만, 운영자에게는 **「연결이 끊겼다(고장났다)」**로 읽힙니다.
실제 뜻은 **「처음부터 연결된 적이 없다(미구현)」**입니다.

같은 화면의 다른 줄들(`홈으로 이동`, `운영자 확인 대기`)과 나란히 놓이면 더 그렇습니다 —
그중 둘은 실제 고장이었고(브라우저 토큰 401 로 Home 잠김) 하나는 미구현인데, **화면이 그 셋을
같은 톤으로 보여 줍니다.** 오늘 그 화면 한 장에서 원인을 세 갈래로 나누는 데 시간이 들었습니다.

**이건 코드 결함이 아니라 문구 문제입니다.** [#634](https://github.com/jaebeom/ROKEY_P2_B2/pull/634)
가 「MJPEG 와 검출 상자는 다른 전선」을 화면에 적은 것과 같은 계열의 보완이 필요해 보입니다.

## 5. 배선해도 첫 동작은 「자동 실행」이 아닙니다

미리 적어 둡니다. 추출기를 붙여도 **모든 의도가 승인 큐로 갑니다.**

```
domain/policy.py:55  "The allowlist stays empty until the team fixes the project
                      task, so every extracted intent routes to human review by default."
domain/policy.py:59  allowed_actions: frozenset[str] = frozenset()
domain/policy.py:78  elif draft.action not in self.allowed_actions:
```

`allowed_actions` 가 비어 있으므로 어떤 `action` 도 통과하지 못합니다.
**배선 직후 「텍스트를 쳤는데 needs_review 로만 간다」가 나오면 고장이 아니라 설계입니다.**

이건 [`CLAUDE.md`](../CLAUDE.md) 의 경계와 같은 말입니다 — **「최종 판정은 `DecisionPolicy` 가
담당하며 LLM 은 `DecisionDraft` 만 생성」.** 추출기는 「드라이버라고 결정」하는 게 아니라
「드라이버로 보인다 + 확신도 + 근거」를 내고, 판정은 정책이 합니다. 추정이 빗나갔을 때
로봇이 엉뚱한 것을 집지 않게 하는 장치입니다.

## 6. 남은 일과 결정 항목

**구현(개발 몫, 계약 변경 없음)**
1. **실제 `IntentExtractor` 어댑터** — `ports/speech.py` 의 Protocol 을 만족하고 `IntentDraft`
   (`transcript_id` · `action` · `slots` · `confidence` · `reasons`)를 냅니다.
   대상 라벨은 **검출기의 `class_allowlist` 안에서만** 고르게 묶습니다 — 비전이 만들 수 없는
   라벨을 내면 그 뒤 단계가 전부 헛돕니다(`lexicon.py` 가 `unknown_alias_labels` 로 같은 처리를 합니다).
2. **`main_ros.py` 컴포지션 배선** — `create_app(..., dialog=DialogBinding(extractor=…, policy=…))`.

**결정(임재범 · 4인 합의)**
3. **`allowed_actions` 를 열 것인가.** 열지 않으면 텍스트 실습은 「승인 큐에 뜨는 것까지」가
   완성입니다. 여는 범위(예: `pick` 하나만)와 `minimum_confidence`(현재 0.75)는
   **로봇을 움직이는 문턱**이라 이 문서가 정하지 않습니다.
4. **의역 추정의 확신도 정책.** 「돌려서 볼트 조이는 거」처럼 표에 없는 서술은 본질적으로
   추정입니다. 낮은 확신도를 실어 `needs_review` 로 보내는 것이 안전한 기본값으로 보이지만,
   그 값 역시 결정 항목입니다.

## 7. 그 사이 할 수 있는 것

**웹에서 검출 상자를 클릭하는 경로는 지금도 됩니다.** 텍스트 → 의도 변환만 빠진 것이므로,
「드라이버 잡아줘」를 사람이 읽고 해당 상자를 클릭하는 방식으로 붙여 두면 실습 ①과 ②를
같은 창에서 이어 볼 수 있습니다.

## 8. 이 문서가 확인하지 않은 것

- **`stt_node` 를 실제로 띄워 보지 않았습니다.** 음성 경로가 도는지는 미확인이고, 이 문서는
  **텍스트 경로만** 다룹니다.
- `voice_node.wake_word` 가 TODO 빈 문자열인 것은 음성 경로 항목입니다. 텍스트 턴에는
  안 걸립니다 — `dialog_http.py` 에 wake 관련 코드가 **0건**입니다.
- OpenAI 호출의 지연·요금·실패율은 재지 않았습니다. 어댑터가 생긴 뒤의 항목입니다.
