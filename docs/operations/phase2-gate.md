# Phase 2 게이트 — 돌리기 전에 읽을 것

[roadmap](../planning/roadmap.md) Phase 2의 Gate는 **골든 회귀 통과 + 브라우저에서
bag 재생 영상이 MJPEG로 표시**입니다. bag은 이미 마스터 PC에 있고 freeze·hand-eye가
와도 이 두 가지가 바로 도는 것은 아닙니다. 이 문서는 **무엇이 남아 있는지**를 먼저 적어,
게이트를 돌리려다 원인을 찾는 데 시간을 쓰지 않게 합니다.

판정 기준·스키마는 [`tests/fixtures/README.md`](../../tests/fixtures/README.md),
현장 채집 절차는 [`archive/0903-morning.md`](archive/0903-morning.md)입니다. 여기서
다시 정하지 않습니다.

## 요약

| 완료 판정 | 상태 | 막고 있는 것 |
| --- | --- | --- |
| ① 골든 회귀 exit 0 | **막힘 — 남은 것은 실기 작업뿐** | 저장소 쪽 선행 작업은 끝남. 마스터 PC 에서 새 가중치를 볼륨에 넣고 재빌드한 뒤 골든을 뽑는 것이 남음 |
| ② 브라우저 MJPEG | **종결** | 없음 — 2026-09-03 19:01 브라우저 육안 확인 완료 |
| ③ p95 지연·VRAM peak | **막힘** | ①에 의존. 재는 방법은 아래 §③. 실측은 골든 채집 이후 마스터 PC |

freeze 파일과 hand-eye YAML은 위 셋 중 **어느 것도 열지 않습니다.** 각각이 여는
것은 맨 아래 「도착한 산출물로 할 일」에 적었습니다.

## ② 브라우저 MJPEG — 통과

마스터PC(클로드)가 세 번에 걸쳐 실측했습니다. 전체 명령·출력 원문은
[14:42](../../inbox/주제/마스터PC-작업기록/2026-09-03_1442_bag재생-MJPEG-브라우저-판정2.md) →
[16:25](../../inbox/주제/마스터PC-작업기록/2026-09-03_1625_bag재생-MJPEG-브라우저-판정2-재시도.md) →
[17:02](../../inbox/주제/마스터PC-작업기록/2026-09-03_1702_판정2-최종확인-API_BIND_HOST.md).

| 항목 | 14:42 | 16:25 | 17:02 |
| --- | --- | --- | --- |
| republish로 CompressedImage 생성 | 통과 29.9 Hz | 통과 30.0 Hz | 통과 30.2 Hz |
| 관측 도메인(160) 도달 | 통과 | 통과 | 통과 |
| 게이트웨이 MJPEG 서빙 | 통과 136/5초 | 통과 152/5초 | 통과 |
| 관측 도메인 분리 | 통과 | 통과 | 통과 (105 → **1** → 121) |
| 프론트 프록시 `/stream` | 미통과 | 통과 | 통과 |
| `/api/stream-session` (same-origin) | — | 미통과 500 | **통과 200** |
| end-to-end 쿠키 흐름 | — | — | **통과 151/5초** |
| `web-api` healthcheck | — | — | **healthy, 실패 0회** |
| 브라우저 육안 | 미통과 | 미통과 | 미확인 (도구 부재) |

**판정 근거**: 브라우저가 실제로 밟는 두 요청을 그 순서대로, 쿠키를 수동
주입하지 않고 `curl -c`/`-b` 로 주고받아 재현했습니다. 200 → 200 이고 5초에
151프레임(31 MB), 꺼낸 프레임이 `1280x720 RGB` 로 디코드되며 평균 밝기
112/110/101 이라 검은 화면이 아닙니다.

`compose.yaml:106`이 `ROKEY_OPERATOR_AUTH_ENABLED: "1"` 을 리터럴로 지정하므로
**운영자 인증이 켜진 상태에서 통과한 것**입니다. `.env` 로는 이 값을 끄지 못합니다.

관측 평면 분리도 이번에는 게이트웨이 직접이 아니라 **프론트 프록시**로 셌습니다.
릴레이를 멈추면 프록시 프레임이 8초에 1장(캐시 슬롯)으로 떨어지고 관측 도메인은
0건인데, 제어 도메인은 30.0 Hz 로 계속 발행됩니다.

### 육안 확인 — 2026-09-03 19:01, 종결

BDK 가 실제 브라우저 화면을 캡처했습니다:
[`2026-09-03_phase2_관제화면-MJPEG-영상.png`](../../inbox/주제/마일스톤-스크린샷/2026-09-03_phase2_관제화면-MJPEG-영상.png)
(커밋 `fc52371`, 규칙은 [`마일스톤-스크린샷`](../../inbox/주제/마일스톤-스크린샷/README.md)).

화면에서 확인되는 것:

- 카메라 패널에 bag 재생 영상이 **레터박스로 렌더**됩니다. 두산 티치펜던트와
  비상정지 버튼이 찍힌 실제 프레임이라 검은 화면·플레이스홀더가 아닙니다.
- "스트림 세션 쿠키가 발급되었습니다 (300초)" — `POST /api/stream-session` 200.
- 승인 큐가 "대기 중인 검토 항목이 없습니다" — `/api/review-queue` 200.
  9-02 캡처에서 이 둘이 함께 404 였던 것과 대비됩니다.

`<img>` 가 multipart 를 그리는 것까지 확인됐으므로 **판정 ②는 종결입니다.**

**실기 카메라 MJPEG 판정은 아직 다시 돌리지 않았습니다.** ②의 종결은 bag 재생
기준입니다.

실기 D435i 이미지 토픽은 **RELIABLE**로 발행합니다. 2026-09-03 채집 실측
(`config/camera/d435i.yaml` 그대로):

```console
$ ros2 topic info -v /camera/camera/color/image_raw
Node name: camera
Endpoint type: PUBLISHER
  Reliability: RELIABLE
  History (Depth): KEEP_LAST (1)
  Durability: VOLATILE
```

근거: [`2026-09-03_2049`](../../inbox/주제/마스터PC-작업기록/2026-09-03_2049_도구-bag-채집과-크기-임계-규명.md).
따라서 `qos_overrides` 없는 republish(기본 RELIABLE 구독)는 **실기에서는
매칭**됩니다. 0건은 bag를 `best_effort`로 재생할 때의 증상입니다 — **bag 재생
쪽이 더 엄격**하고, 여기서 통과한 것이 실기에서 QoS 때문에 깨지지는 않습니다.

### 기동 전 점검 — 작업트리 브랜치

마스터 PC 는 여러 세션이 같은 작업트리를 공유합니다. 17:02 작업에서 하마터면
낡은 `compose.yaml` 로 기동할 뻔했습니다.

```bash
git branch --show-current
git diff origin/main -- compose.yaml
```

### 앞선 진단이 틀렸습니다

이 문서는 원인을 "채집한 bag에 `compressed` 토픽이 없다"로 적고 있었습니다.
**토픽이 없는 것은 맞지만 그게 빈 화면의 원인이 아니었습니다.** 실제 원인은 둘입니다.

**① `republish`는 positional 인자를 무시합니다.** 설치본은
`ros-jazzy-image-transport 5.1.8`이고 `--help`가 없습니다(플래그를 무시하고 노드를
띄운 뒤 멈추지 않습니다). `in_transport`/`out_transport`를 **파라미터로** 줘야 합니다.
positional로 주면 `out_transport`가 빈 값이 되어 theora·zstd·PNG까지 전부
인코딩합니다.

**② 빈 화면의 진짜 원인은 QoS 비호환입니다.** `republish`는 RELIABLE로 구독하는데
QoS 오버라이드가 bag을 BEST_EFFORT로 만들면 매칭되지 않아 **에러도 로그도 없이
0건**이 됩니다.

> **정정(2026-09-03 20:18 실측).** 이 문단은 "실기 D435i도 BEST_EFFORT로 발행하므로
> 실기에서도 그대로 재현된다"고 적고 있었습니다. **사실이 아닙니다** — 실기는
> **RELIABLE**로 발행하고(`realsense2_camera` v4.58.1 + `config/camera/d435i.yaml`),
> RELIABLE 발행자는 RELIABLE 구독자와도 매칭됩니다. 이 0건은 **bag 재생만의
> 증상**입니다. 실기에서는 `qos_overrides` 없는 republish 도 붙습니다.

### 통한 명령

```bash
ros2 run image_transport republish \
  --ros-args -p in_transport:=raw -p out_transport:=compressed \
  -r in:=/camera/camera/color/image_raw \
  -r out/compressed:=/camera/camera/color/image_raw/compressed \
  -p "qos_overrides./camera/camera/color/image_raw.subscription.reliability:=best_effort"
```

제어 도메인에서 돌립니다. 릴레이가 관측 도메인으로 넘기므로 평면 분리는 그대로입니다.

bag 재생은 **정본 QoS 오버라이드**로 겁니다. 홈 디렉토리 사본을 쓰지 마세요 —
값이 갈라진 적이 있습니다(2026-09-03, `reliable` 사본이 돌아다녔습니다).

```bash
ros2 bag play <bag> \
  --qos-profile-overrides-path ~/ROKEY_P2_B2/config/bag_qos_override.yaml --loop
```

지금 정본 오버라이드는 재생을 `best_effort`로 발행합니다. 예전 근거는
"**실기보다 쉬운 조건**이라 실기에서만 터질 불일치를 놓친다"였습니다. 실기가
RELIABLE인 것이 확인되면서 **그 논리는 뒤집혔습니다.** `reliable` 재생은
실기와 같은 조건이고, `best_effort` 재생은 실기보다 **엄격**합니다.
RELIABLE 구독자는 실기에서 매칭되고 재생에서만 실패합니다(거짓 경보).

정본을 `best_effort`로 두는 이유: BEST_EFFORT 발행자는 BEST_EFFORT 구독자하고만
매칭되므로 재생 단계에서 RELIABLE 구독 컴포넌트를 걸러냅니다. 여기서 통과하면
실기에서도 통과합니다 — 거짓 통과는 없고 거짓 경보만 가능합니다. 래퍼·프로파일에
따라 BEST_EFFORT로 발행하는 구성도 있으므로 엄격한 쪽을 기본으로 둡니다.
**값은 바꾸지 않습니다.**

판정은 헬프가 아니라 아래 두 명령으로 합니다.

```bash
ros2 topic hz /camera/camera/color/image_raw/compressed   # 0이면 republish가 안 붙은 것
ros2 topic echo --no-arr /camera/camera/color/image_raw/compressed --once  # format 이 jpeg 인지
```

`format`에 `jpeg`/`jpg`가 없으면 `frames.py`가 프레임을 버립니다.

### 스트림 경로는 그날까지 한 번도 뜬 적이 없었습니다

`stream-relay`/`stream-gateway` 이미지가 `rokey_p2_stream` 패키지 생성 커밋보다
**5시간 38분 먼저** 빌드돼 22시간째 `ModuleNotFoundError` 크래시 루프였습니다.
마스터PC(클로드)가 세 이미지를 재빌드했고(`down -v` 없이 `build` + `up -d`) named volume
`rokey_p2_b2_data`는 보존됐습니다.

다른 PC에서 재현할 때 **이미지 빌드 시각과 패키지 커밋 시각을 먼저 대조**하십시오.
낡은 빌드는 증상이 QoS·쿠키 문제와 구별되지 않습니다.

`/api/stream-session`은 **지금** 정상입니다 — 토큰 없이 401, 토큰과 함께 200,
GET은 405(POST 전용).

**전날의 404는 낡은 빌드였을 가능성이 큽니다.** 근거가 둘입니다.

- 9-02 관제 화면 캡처에서 `/api/stream-session`과 `/api/review-queue`가 **둘 다**
  404였습니다. 라우팅 오타 하나면 한 엔드포인트만 죽습니다. 둘이 같이 죽었다는
  것은 web-api가 그 라우트들이 생기기 전 이미지로 돌고 있었다는 뜻입니다.
  둘은 같은 커밋 `451f70b`(9-02 14:29 KST)에서 들어왔습니다.
- **라우트가 등록돼 있었다면 토큰 없는 호출은 401이지 404가 아닙니다.** 지금
  실측이 그렇습니다. 404는 인증 실패로 설명되지 않습니다.

그 사이 #86이 `command`를 바꿔 컨테이너가 재생성됐고, 17:02 기록에
`web-api Up 2 minutes (healthy)`로 찍혀 있습니다.

오늘 정상인 것과 어제 404가 낡은 빌드가 아니었던 것은 **다른 주장**입니다.
어제 이미지로 다시 재보지 않는 한 후자는 확인할 수 없고(그 이미지는 이미
남아 있지 않습니다 — web-api 이미지가 하나뿐이고 dangling도 없습니다),
지금 정황은 반대를 가리킵니다.

**그러므로 404를 봤다면 먼저 이미지를 의심하십시오.** 이 문서는 한때 그
반대로 적혀 있었고, 다음 사람을 잘못된 방향으로 보냈을 문장이었습니다.

### 바인드 주소 — 두 서비스 모두 고쳤습니다

`web-api`와 `stream-gateway`는 둘 다 `network_mode: host`인데 loopback 에 묶여
있었습니다. frontend 는 bridge 컨테이너라 `host.docker.internal`로 프록시하고,
그 이름은 호스트 루프백이 아니라 브리지 게이트웨이로 풀립니다. **프록시로만
접근하라면서 프록시가 닿을 수 없는 주소에 묶여 있었습니다.**

`0.0.0.0`은 답이 아닙니다. `network_mode: host`라 교육장 공유 LAN 까지 열립니다.
docker0 게이트웨이 주소에만 붙여 둘을 모두 만족시킵니다.

| 서비스 | 전 | 후 |
| --- | --- | --- |
| `stream-gateway` | `STREAM_BIND: "127.0.0.1:8081"` | `"${STREAM_BIND:-172.17.0.1:8081}"` |
| `web-api` | `--host 127.0.0.1` | `--host ${API_BIND_HOST:-172.17.0.1}` |

`web-api`는 **healthcheck 도 같은 주소를 써야 합니다.** 바인드만 옮기고
healthcheck 를 loopback 에 두면 컨테이너가 영원히 unhealthy 입니다.

`tests/ci/test_invariants.py`가 두 서비스 모두 와일드카드로 나가는 것을 막고,
`web-api`는 healthcheck 가 바인드 주소를 쓰는지도 검사합니다. 주소를 **바꾸는
것 자체**는 막지 않습니다 — 기계마다 게이트웨이가 다를 수 있습니다.

`stream-gateway`만 고쳤던 1차 시도에서는 원인이 8081 에서 8000 으로 옮겨갔을
뿐이었습니다. `POST /api/stream-session`이 프록시 단계에서 500 이 되어 쿠키가
발급되지 않고, `/stream`이 401 을 냅니다. 브라우저에는 빈 화면과 "스트림 세션을
발급하지 못했습니다"가 뜹니다. **8081 만 고치고 확인하면 같은 증상을 다시 봅니다.**

마스터 PC에서 재시도할 때 **그 기계의 host-gateway 주소가 정말 `172.17.0.1`인지
먼저 확인**하십시오. Docker 기본값일 뿐이고 데몬 설정에 따라 다릅니다. 다르면
`compose.yaml`이 아니라 `.env`의 `STREAM_BIND`·`API_BIND_HOST`로 덮어씁니다.

### 스트림 경로의 타입 계약 (변경 금지)

스트림 경로는 **`sensor_msgs/msg/CompressedImage` 전용**입니다. 네 곳이 같은 계약입니다.

- [`config/stream_topics.yaml`](../../config/stream_topics.yaml)의 allowlist 한 줄
- `topics.py`의 `ALLOWED_TYPES`가 `{sensor_msgs/msg/CompressedImage}` 하나
- `relay.py`가 `CompressedImage`로만 구독
- `frames.py`가 JPEG가 아니면 버림 (재인코딩하지 않는 것이 설계입니다)

`stream_topics.yaml`에 raw `Image`를 추가하는 것은 **답이 아닙니다** — 게이트웨이가
JPEG 재인코딩을 하지 않는 것은 성능이 아니라 설계 결정이고, allowlist 타입을 넓히면
관측 평면의 계약이 바뀝니다.

## ① 골든 회귀 — 저장소는 준비됐고 실기 작업만 남았다

[`detection_node.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py)의
`_load_model`과 `_infer`는 직접 letterbox + YOLO `predict`로 배선됐고,
`model_path`는 `/models/best.pt`로 켜져 있다.

### 2026-09-03 19:15 실기 확인 — 여기까지 통과

마스터PC(클로드)가 가중치를 `models` 볼륨에 넣고 기동했습니다. 원문은
`inbox/주제/마스터PC-작업기록/2026-09-03_1915_가중치-배선과-런타임-QoS-판정.md`
입니다.

| 항목 | 결과 |
| --- | --- |
| 컨테이너 경로 | `/models/best.pt` — `ls -la`로 확인, sha256 완전 일치 |
| #96 sha256 대조 | 거부 로그 없음 (정상 적재) |
| 클래스 이름 | `.pt`의 `names` 7개가 MANIFEST와 **순서까지 일치** |
| 런타임 QoS | `detection_node`가 BEST_EFFORT + KEEP_LAST(1) + VOLATILE로 구독 |
| `/rokey/detections` | 29.9 Hz, `source_model`·`model_version` 채워짐 |

런타임 QoS는 18:37 재빌드 때 모델이 없어 구독을 안 해서 확인할 수 없었던
항목입니다. 낡은 빌드였다면 RELIABLE로 구독해 BEST_EFFORT 발행자와 매칭되지
않아 **0건**이 됐을 조건이라, 이 관측 자체가 재빌드가 먹혔다는 증거입니다.

### 19:20 에 막고 있던 것 — 해소됨

`scene2` bag 45초, 1,324개 메시지가 **전부 `detections: []`** 이었습니다. 일부가
아니라 전부입니다. 프레임을 직접 꺼내 보니 두산 티치펜던트·책상·케이블만
있고 7개 클래스(bolt·hammer·monkeyspanner·nail·pliers·screwdriver·wrench)에
해당하는 물체가 화면에 없었습니다. 클래스 문자열은 학습 `names` 계약이고,
교육장에 놓는 대상은 **플라스틱 토이 공구**입니다.

**검출 0건은 고장이 아니라 올바른 관측이었습니다.** 없는 것을 없다고 한
것입니다. `min_confidence`를 낮춰서 나오게 만들지 않았습니다.

**20:49 에 도구가 찍힌 bag 10건을 채집했습니다** — 신원은
[`tests/fixtures/README.md`](../../tests/fixtures/README.md) 「수집한 bag」 표에
sha256 으로 있습니다. A 촬영 4건이 교육장 작업대 시야(골든 후보), B 촬영 6건이
단일 근접(재학습·진단용)입니다.

그 채집에서 **검출 실패의 원인이 도메인 시프트가 아니라 물체 크기**임이
밝혀졌습니다(대각 586px → `hammer` 0.984, 410px → 0.395, 그 아래 전부 오검출).
그래서 재학습했고 그 결과가 `5a99f93d4e9a+pt` 입니다.

### 남은 것 — 실기 작업 네 줄

| 단계 | 어디서 |
| --- | --- |
| **어느 모델로 갈지 결정** | **임재범** — 아래 |
| `models` 볼륨을 그 가중치로 교체 | 마스터 PC |
| vision 이미지 재빌드 (`imgsz` 960 반영본) | 마스터 PC |
| `--max-frames 0`, 앞쪽을 버리고 골든 채집 → `tests/fixtures/golden/` 커밋 | 마스터 PC |
| `compare_detections.py` 로 회귀, exit 0 | 마스터 PC |

**저장소 쪽에 남은 일은 없습니다.** 다만 첫 줄이 실기 작업이 아니라 **결정**
입니다.

#### 컨테이너에서 돌려야 합니다 — 명령은 런북에

채집(`dump_golden.py`)과 회귀 재생(`replay_bag.py`)은 **호스트에서 돌지
않습니다.** 명령 전문과 빠뜨리기 쉬운 것들은
[`master-pc-runbook.md` §4](master-pc-runbook.md) 에 있습니다 — 두 벌로
두면 한쪽만 고쳐지고, 컨테이너 이름이 `vision` 으로 바뀌었을 때 실제로
두 곳을 함께 고쳐야 했습니다.

**이 게이트가 그 실행에 요구하는 것만 여기 적습니다.**

| 요구 | 왜 |
| --- | --- |
| `--max-frames 0` | 부분 구간으로 ①·③ 을 판정하지 않습니다 |
| `--expect-model-version <MANIFEST 의 model_version>` | 어느 가중치로 낸 결과인지 기록에 남깁니다. 값의 SSOT 는 `models/MANIFEST.md` |
| 아래 「첫 재생은 버립니다」 | 2회차부터가 판정 대상입니다 |

#### 노드 기동 뒤 **첫 재생은 버립니다** — 채집·회귀·측정 모두

`detection_node` 를 새로 띄웠으면 A1 을 한 번 돌려 **버리고**, 두 번째 재생부터
채집·회귀·측정을 합니다. [런북 §4](master-pc-runbook.md) 의 명령을 그대로 두 번
돌리되, **첫 번째의 `--out-dir` 만 따로 주어** 버릴 출력이 본 실행과 섞이지 않게
합니다.

이유는 실측입니다. 2026-09-04 에 손실이 난 재생은 **전부 첫 재생**이었고
(첫 재생 일곱 중 여섯 — 11:16 하나만 예외), **두 번째 이후 재생은 하나도
잃지 않았습니다.** 같은 A1 이 같은 노드에서 1회차 516, 4회차 589 였습니다
([M4d 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_1531_M4d-프레임손실-AB.md)
§6~§8).

- 첫 재생으로 **골든을 뽑으면** 손실이 든 창에서 뽑은 골든이 됩니다
- 첫 재생으로 **회귀를 돌리면** 실측 창이 좁아져 `누락` 위험이 커집니다
- 첫 재생으로 **재면**(p95·VRAM) 그 숫자가 정상 상태의 값이 아닙니다

> **버릴 장수를 숫자로 정하지 마십시오.** 양이 일정하지 않습니다 — 첫 재생
> 손실이 78 · 73 · 74 · 73 · 73 이었는데 M4'' 1회차는 **20** 이었습니다.
> 버리는 것은 **프레임 몇 장이 아니라 재생 한 회차**입니다. 채집에만 쓰는
> `--skip` 과는 다른 축이고, `--skip` 은 지금 값 그대로 둡니다.

**이미 잰 숫자를 다시 뽑으라는 뜻이 아닙니다.** 앞으로의 절차 규칙입니다.
지난 측정이 이 손실에 오염됐는지는 **그 기록의 프레임 수가 스스로 말해 줍니다**
— 손실이 있었으면 589 가 안 나옵니다. 예로
[M5b](../../inbox/주제/마스터PC-작업기록/2026-09-04_1126_M5b-처리지연-p95.md)
는 `rokey_latency` 589줄에 drop 0 이고 재생 전 이미 2,918줄을 처리한 뒤였으므로
**그 측정은 다시 하지 않아도 됩니다.**

> **그렇다고 M5b 의 숫자가 지금 값인 것은 아닙니다.** 그것은 그 시점 모델의
> 측정이고, 모델이 바뀌면 p95 도 바뀝니다. 게이트 ③ 이 쓸 값은 §③ 이 정한
> 방법으로 **채택 모델에서** 잰 것입니다. 지금 어느 모델이고 어디까지 왔는지는
> `models/MANIFEST.md` 와 [작업기록](../../inbox/주제/마스터PC-작업기록/README.md)
> 에서 읽으십시오 — 이 문서 맨 위 요약표는 **게이트 판정**이지 그날의 최신
> 실측이 아닙니다. 이 절은 「그 측정을 믿어도 되는가」만 답합니다.

**원인은 아직 모릅니다.** 구독(D2 — 꺼도 516), 코드(M4f — `#151` 이전 소스로
구운 이미지에서도 516), 하네스(color 는 다섯 실행 모두 589)가 전부 배제됐고
남은 후보는 저장소 밖입니다. 그래서 이것은 원인을 고친 규칙이 아니라 **관측된
성질을 피해 가는 절차**입니다. 원인이 밝혀지면 이 절이 먼저 바뀝니다.

#### 왜 결정이 필요한가 — `nail` 이 0.000 이다

2026-09-04 01:17 배포 시야 판정에서 재학습본(`5a99f93d4e9a+pt`)이 전체로는
개선됐지만(mAP50 0.575 → 0.642, 같은 960 기준) **`nail` 의 Recall 이
0.000** 입니다. 못 잡는 게 아니라 `hammer` 로 부르고, 그 오인이 근접 bag
에서도 재현됩니다. 판정 기준이던 `bolt` 는 통과했습니다(0.745 → 0.995,
근접에서 미검출 → 0.939). 숫자와 근거는
[`models/MANIFEST.md`](../../models/MANIFEST.md) 「배포 시야 판정」에 있습니다.

마스터PC(클로드)가 이 숫자 때문에 볼륨 교체를 **의도적으로 보류**했습니다.
`/models/best.pt` 는 아직 구 가중치(`427567a671c3+pt`)이고, 저장소는 이미
새 가중치를 주장하므로 지금 기동하면 노드가 적재를 거부합니다 — 의도한
fail-closed 입니다.

**판정 ① 자체는 어느 모델이든 성립합니다.** 골든은 정답표가 아니라 회귀
기준선이라 모델 품질과 독립입니다
([`docs/policy/evaluation.md`](../policy/evaluation.md)). 다만 나중에 모델을
바꾸면 그 골든은 무효가 되므로, 결정을 먼저 하는 편이 채집을 두 번 하지
않습니다.

`--skip` 은 **골든 채집에만** 씁니다. 회귀 재생에 같이 걸면 상쇄돼 거짓 회귀가
납니다 — skip 은 *수신한* 프레임을 세지 bag 내용에 정렬하지 않기 때문입니다
(`scripts/replay_bag.py` docstring).

**값은 여기서 정하지 않습니다.** 버려야 할 앞쪽 프레임 수는 발견 경쟁에 달려
있고 그 창은 실행마다 다릅니다. 실기에서 고르되, 재는 방법은 이렇습니다 —
`--skip 0` 으로 한 번 돌려 앞쪽 몇 프레임이 비는지 보고, 그보다 넉넉한 값을
씁니다. 너무 크면 `run_replay` 가 "skip 이 너무 큽니다" 로 exit 1 하니 조용히
틀리지는 않습니다.

`scripts/dump_golden.py`는 채집 전체의 검출이 0건이면 파일을 하나도 쓰지 않고
멈춥니다. 그게 맞는 동작입니다 — 빈 골든은 회귀 검사를 영구히 무력화합니다.
(프레임 하나의 `detections`가 `[]`인 것은 다른 사건이고, 그 구분은 #97이
넣었습니다 — 빈 배열은 골든으로 쓰고, actual 파일이 아예 없으면 회귀입니다.)

`--expect-model-version` 은 **채집 명령에 직접 적어야** 겁니다. 기본값이
`None` 이라 빼면 쓰기 전 대조가 아예 돌지 않고, 어느 모델이 낸 것인지 확인되지
않은 골든이 정상으로 보이는 채로 만들어집니다. 커밋된 뒤에는
`tests/ci/test_model_manifest.py` 가 MANIFEST 와 다른 것을 잡지만, 그건 채집을
다시 하라는 뜻이라 채집 시점에 거는 편이 한 번 덜 돕니다. 값은
[`models/MANIFEST.md`](../../models/MANIFEST.md) 「현재 항목」의
`model_version` 이고, `scripts/dump_golden.py` 와 `scripts/replay_bag.py`
양쪽에 있습니다.

### 도착한 것

가중치·클래스 목록·데이터셋은 확정됐습니다. 값은
[`models/MANIFEST.md`](../../models/MANIFEST.md)가 SSOT이고, `default.yaml`이
같은 값을 들고 있는지는 `tests/ci/test_model_manifest.py`가 잠급니다.

| 항목 | 값 |
| --- | --- |
| `model_version` | MANIFEST 「현재 항목」 |
| 클래스 | 7개, 인덱스 순서가 계약 |
| `imgsz` / `rect` | MANIFEST 「학습 설정」 / `false` |
| ultralytics / torch | `8.4.137` / `2.11.0+cu128` — `vision.Dockerfile` 핀과 동일 |

**값을 여기 복제하지 않습니다.** 2026-09-03 재학습으로 `model_version`이
`427567a671c3+pt` → `5a99f93d4e9a+pt`, `imgsz`가 640 → 960으로 바뀌었는데 이
표가 옛 값을 들고 있었습니다. 같은 일이 다시 생기지 않도록 MANIFEST를 가리키게
바꿉니다.

가중치는 마스터 PC의 학습 run 디렉토리에만 있고 소유자가 `root`입니다(컨테이너
산출물). 호스트에서 읽으려면 권한 조정이 필요합니다.

**학습 지표를 골든 판정 기준으로 쓰지 마십시오.** test split이 72장이고 거의 모든
항목이 `mAP50-95 0.995`입니다. 증강 누수는 실측으로 배제됐지만(원본 stem 교집합 0)
train/valid/test가 **같은 촬영 세션**에서 갈렸습니다. 교육장 실사 프레임 일반화는
별개입니다.

### letterbox 규약 — 직접 계산으로 확정

근거와 식은 [`models/MANIFEST.md`](../../models/MANIFEST.md) 「letterbox 규약」.
`letterbox.py`가 ultralytics 8.4.137 `LetterBox.get_params`를 옮겼고,
`tests/test_vision_letterbox.py`가 그 값으로 `map_detections` 왕복을 잠근다.

### `depth_scale`

`CameraInfo`에 없습니다. `0.001`을 추측으로 쓰지 말고 채집 메타나 노드
파라미터에서 출처를 밝혀 기록합니다(`tests/fixtures/README.md` §1).

## ③ p95 지연·VRAM peak

①이 열려야 측정 대상이 생깁니다. 예산은 신선도 150~200ms, VRAM 8GB이고, 위협할
때만 `cpuset` 고정이나 모델 티어링을 ADR로 엽니다. **측정 전에 ADR을 열지 않습니다.
예산을 이 문서에서 바꾸지 않습니다.**

합격 규칙(이 숫자를 넘으면 게이트 실패인지, 측정만 하고 ADR만 여는지는)
[`project-brief.md`](../planning/project-brief.md) 「게이트 ③ 합격 규칙」입니다.
에이전트가 정하지 않습니다.

이 절이 재는 것은 **detection_node 한 장의 처리 지연**과 **vision이 붙은 GPU의
VRAM peak**입니다. roadmap의 파지 후보 p95는 `GetGraspCandidates`가 붙은 뒤의
별 측정입니다 — Phase 2 런타임에 그 서비스가 없습니다.

`_infer`가 `predict(..., conf=0.0)`으로 부르고 신뢰도 게이트는
`map_detections(min_confidence=...)`이 담당합니다(의도된 설계). 그래서 NMS 가
엔진 `max_det`까지 도는 비용이 p95 에 들어갑니다. 코드는 `max_det`를 넘기지
않습니다. RFC는 e2e 기본 300이라고 적었고, 측정 기록에 실제 엔진 값을 남깁니다.
300을 여기서 확정하지 않습니다.

역투영은 이미 측정해 뒀습니다 — 한 변 50% bbox에서 루프 141.9ms, 배열 3.05ms. 배열
경로가 기본이라 역투영이 예산을 먹는 문제는 닫혀 있습니다.

### 무엇이 다른가 — 신선도와 처리 지연

RFC 0001 §2-4 신선도는 `now − DetectionArray.header.stamp`이고, 그 stamp는
카메라 이미지 stamp의 복사입니다(`detection_node.py`). Python `time.time()`과
빼지 않습니다.

Phase 2 실측은 bag 재생이고, 지금까지의 `ros2 bag play`는 `use_sim_time`을
켜지 않았습니다. 그 상태에서 `now − header.stamp`는 녹화 시각과 벽시계의
차이입니다. 추론 시간이 아닙니다. 라이브 카메라의 신선도 게이트와 같은 숫자를
bag에서 얻으려면 시계를 맞춰야 하고, 그건 이 정의가 아닙니다.

게이트 ③의 p95는 그래서 **처리 지연**입니다. 신선도 예산과 같은 자로 비교하는
숫자이고, 신선도 게이트 자체를 bag에서 재현한 값은 아닙니다.

### p95 시작·끝점

| | 값 | 아닌 것 |
| --- | --- | --- |
| 시작 | `detection_node._on_image`가 프레임을 **처리하기로 한 순간**의 ROS 시간 (`_busy`가 아니어서 콜백이 추론에 들어간 시각) | 카메라 `header.stamp` (bag에서 처리 지연이 아님). 구독 큐에 도착만 하고 `_busy`로 버린 시각 |
| 끝 | 같은 콜백에서 `DetectionArray`를 `publish` 하기 **직전**의 ROS 시간 | 다른 노드·`ros2 topic echo`가 메시지를 받은 시각. BEST_EFFORT KeepLast(1) 구독자는 중간 값을 조용히 잃습니다 |

한 샘플 = 발행된 프레임 하나. `_busy`로 버린 프레임은 지연 표본에 넣지 않습니다
— 발행이 없습니다. drop 수는 따로 적습니다. 지금 노드의 `"dropping frame: busy"`
로그는 5초 throttle이라 **횟수를 세는 데 쓸 수 없습니다.**

`DetectionArray.header.stamp`는 카메라 stamp 복사라, 발행된 메시지 두 필드를
빼서 처리 지연을 만들 수 없습니다. 시작과 끝이 노드 안의 시계여야 합니다.

### 표본

| 항목 | 값 |
| --- | --- |
| bag | `tests/fixtures/README.md` 「수집한 bag」의 **A1** (`rokey_p2_phase15_tools_A1_20260903_2025`). 골든 후보(작업대 시야). sha256은 그 표가 SSOT |
| 아닌 bag | `scene2` — 도구 없음, NMS 부하가 배포 시야가 아님. B 촬영 — 근접, 골든이 아님. `tools_2018` — 60초 정적이라 재현용 예비이지 기본 표본이 아님 |
| 재생 | 게이트 ①과 같은 정본 `config/bag_qos_override.yaml`. `--loop` 없음 (한 바퀴). `use_sim_time` 없음 |
| 워밍업 | CUDA 첫 프레임은 안정 구간보다 클 수 있다. **몇 장인지는 미확인.** 첫 측정에서 앞쪽이 나머지보다 뚜렷이 큰 구간을 버리고, 버린 장수를 기록한다. 미리 30을 정하지 않는다 |
| 표본 수 | 워밍업을 뺀 **발행 프레임 전부**. A1 color는 589프레임(19.641s)이고, 발행 수는 그보다 적거나 같다(drop). 더 짧은 부분 구간으로 p95를 말하지 않는다 |
| p95 계산 | 워밍업 제외 n개 지연을 오름차순으로 정렬해 `x[k]`, `k = ceil(0.95 * n) - 1` (0부터, 범위 `[0, n-1]`). n=0이면 숫자가 없다. 보간하지 않는다 |

`--skip`은 골든 채집 전용입니다. 이 측정에 쓰지 않습니다.

### VRAM

| 항목 | 값 |
| --- | --- |
| 무엇 | 호스트 `nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv`. **디바이스 전체 used** |
| 누구 것 | RTX 4060 Laptop GPU 한 장([`master-pc-spec.md`](master-pc-spec.md)). 같은 GPU에 다른 compute 프로세스가 있으면 측정하지 않고 목록을 남긴다 (`nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv`) |
| 시점 | 모델 적재 후·첫 프레임 전 used, 그리고 위 bag 재생 동안 used의 **최댓값(peak)**. 게이트 제목이 peak다. 둘 다 기록한다 |
| 아닌 것 | `torch.cuda.max_memory_allocated` — 노드에 지금 없고, 이번 PR도 넣지 않는다. 프로세스만의 값이 필요하면 별건이다 |

컨테이너 안에서 `nvidia-smi`가 되는지는 **미확인**. 되면 호스트와 GPU index·used가
같은지 한 줄만 대조합니다. 예산 8GB는 디바이스 용량이지 프로세스 할당 상한이
아닙니다.

### 기존 도구로 되는가

| 숫자 | `ros2 topic hz` | `ros2 topic delay` | `nvidia-smi` |
| --- | --- | --- | --- |
| 처리 지연 p95 | 안 됨. Hz는 발행률 | 안 됨. `now − header.stamp`는 신선도이고, bag·벽시계에서는 처리 지연이 아님 | 해당 없음 |
| 발행률 | 됨. 부수 기록(Hz ≠ p95) | 해당 없음 | 해당 없음 |
| VRAM peak | 해당 없음 | 해당 없음 | 됨. 위 표 |

p95를 위 시작·끝으로 재려면 노드 안에 시계가 있거나, 그 두 시각을 남기는
측정 코드가 필요합니다. **이 문서는 그 코드를 추가하지 않습니다.** 정의가
먼저고, 스크립트는 별건입니다.

### 같은 수를 다시 얻으려면

아래를 측정 기록에 남깁니다. 값이 여기 표에 없습니다 — 복제하지 않습니다.

- `model_version` · `source_model` · `imgsz` (`models/MANIFEST.md` 「현재 항목」과
  `letterbox.py` `DEFAULT_IMGSZ`)
- bag 이름과 sha256 (`tests/fixtures/README.md`)
- vision 이미지 지문(빌드에 쓴 커밋·태그)
- `min_confidence`, `predict`의 `conf=0.0`, 엔진 `max_det` 실측값
- `config/bag_qos_override.yaml` 그대로. `d435i.yaml`은 읽기만
- 마스터 PC. P/E 코어 스케줄링은 로드맵이 재라고 한 항목이지, `cpuset`을
  지금 고정하지 않습니다

`docker compose down -v`는 금지입니다. 가중치 볼륨과 승인 이력이 사라집니다.

## 도착한 산출물로 할 일

### freeze 4개 파일

`docker/vision.lock.txt`, `docker/legacy-inspect.json`, `docker/legacy-apt.txt`,
`docker/legacy-diff.txt`가 오면 [`docker/vision.Dockerfile`](../../docker/vision.Dockerfile)을
이 스냅샷과 대조해 성문화합니다(roadmap Phase 2 첫 항목). 게이트 ①②③과는 무관하고,
`docker exec` 설치 패턴을 폐기하기 위한 것입니다.

### hand-eye YAML

`config/calibration/handeye_gripper2camera.yaml`이 오면 `det(R) = 1.000000000`을
확인합니다. `scripts/handeye_npy_to_yaml.py`로 변환했다면 그 검사는 변환기가 이미
하고 실패 시 변환을 거부하므로, 파일이 생겼다는 것 자체가 통과했다는 뜻입니다.

hand-eye는 **카메라 좌표 3D를 로봇 베이스로 옮길 때** 필요합니다. Phase 2 게이트가
보는 것은 카메라 좌표까지(`pose.py`)이므로 ①에는 쓰이지 않습니다. roadmap도 로봇
베이스 변환의 실기 확인을 Phase 4a로 미뤄 뒀습니다.

실값이 들어간 파일입니다. 정규화하거나 기본값으로 덮어쓰지 않고, 문서·테스트에는
합성 example만 씁니다([`AGENTS.md`](../../AGENTS.md) 운영 자산 규칙).

### bag

**bag은 이미 제자리에 있습니다.** 마스터 PC가 곧 로봇이 붙은 교육장 PC이고, bag
12건이 모두 그 PC의 `~/rokey_bags/`에 있습니다(`tests/fixtures/README.md` §1).
게이트는 그 자리에서 돌므로 반출이 전제가 아닙니다. USB 사본은 유실 대비이고,
sha256 대조는 **사본이 성한지** 보는 것입니다.

그래서 ②의 republish 경로는 ①과 무관하게 **지금 바로** 시도할 수 있습니다. 검출이
없어도 카메라 영상은 흐르므로 게이트 ②는 가중치를 기다리지 않습니다. 실제로 ②가
먼저 종결됐습니다.

**골든은 20:49 채집분에서 뽑습니다.** 처음 두 bag 은 골든용이 아닙니다 —
`scene2` 는 대상 물체가 없는 것으로 확인됐고, 짧은 쪽은 재생해 본 적이 없습니다.
20:49 채집분 중 **A 촬영**(교육장 작업대 시야)이 골든 후보이고, B 촬영(단일
근접)은 작업 시야가 아니라 골든으로 쓰지 않습니다.
