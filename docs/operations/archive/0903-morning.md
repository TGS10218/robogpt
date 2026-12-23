# 2026-09-03 오전 — 도착하자마자 할 것

> 절차의 전문은 [`phase1_5-runbook.md`](../phase1-5-runbook.md)에 있습니다.
> 이 문서는 **내일 아침 한 번**을 위한 순서표라 짧게만 적습니다.
> 충돌하면 런북과 [`roadmap.md`](../../planning/roadmap.md)가 이깁니다.

도착 09:30 기준.

**2026-09-03 갱신 — 전제 두 개가 바뀌었습니다.**

- **마스터 PC가 곧 로봇이 붙은 교육장 PC입니다.** bag은 이미 그 PC의
  `~/rokey_bags/`에 있어 반출할 필요가 없습니다. 2번은 옮기는 작업이 아니라
  유실 대비 USB 백업입니다.
- **4번(골든 JSON)은 오늘 돌지 않습니다.** 가중치가 없어 `/rokey/detections`에
  아무것도 흐르지 않습니다. 막고 있는 것은 현장 사정이 아니므로 교육장에서
  서둘러 시도할 이유가 없습니다. 근거와 열릴 조건은 §4와
  [`phase2-gate.md`](../phase2-gate.md)에 있습니다.

## 0. 순서 요약

| 순서 | 항목 | 로봇 | 걸리는 시간 | 이게 여는 것 |
| --- | --- | --- | --- | --- |
| 1 | 레거시 freeze | 불필요 | ~10분 | `vision.Dockerfile` 성문화 |
| 2 | bag USB 백업 | 불필요 | 복사 시간 | 유실 대비 — bag은 **이미 제자리** |
| 3 | hand-eye YAML | **필요** | ~5분 | Phase 4a 좌표 변환 |
| 4 | 골든 JSON 채집 | 불필요 | — | **오늘 불가** — 가중치 미도착 (§4) |

**1번을 제일 먼저** 하는 이유는 시간이 짧아서가 아닙니다. 유일하게 **기한이
걸린 항목**이라서입니다 — 누가 `yolo-detection` 컨테이너에 손대는 순간 스냅샷이
원본이 아니게 됩니다. 아침에 아무도 안 만졌을 때가 가장 안전합니다.

---

## 1. 레거시 freeze — 컨테이너를 만지기 전에

```bash
cd <레포 경로>

docker inspect yolo-detection > docker/legacy-inspect.json
docker exec yolo-detection pip freeze > docker/vision.lock.txt
docker exec yolo-detection dpkg -l > docker/legacy-apt.txt
docker diff yolo-detection > docker/legacy-diff.txt
```

`docker/legacy-inspect.json`에는 **구 컨테이너의 실제 `ROS_DOMAIN_ID`와
마운트**가 들어 있습니다. 롤백 근거라서 이 파일이 제일 중요합니다.

확인:

```bash
wc -l docker/vision.lock.txt docker/legacy-apt.txt
grep -c . docker/legacy-diff.txt
```

`vision.lock.txt`가 비어 있으면 컨테이너 이름이 다른 것입니다 —
`docker ps --format '{{.Names}}'`로 실명을 먼저 확인하세요.

> `docker compose down -v`를 쓰지 마세요. 승인 이력이 사라집니다.

**마운트 밖 변경분 회수**는 오늘 안 해도 됩니다. 위 네 파일만 있으면 무엇이
바뀌었는지 알 수 있고, 회수는 그 목록을 보고 나중에 합니다.

---

## 2. bag USB 백업 — 13.3GB

**옮기는 작업이 아닙니다.** 마스터 PC가 곧 로봇이 붙은 교육장 PC이고, bag은
이미 그 PC의 `~/rokey_bags/`에 있습니다
([`tests/fixtures/README.md`](../../../tests/fixtures/README.md) §1 보관 위치,
[`lab-master-pc.md`](../master-pc-spec.md)). Phase 2 게이트는 그 자리에서 돌므로
반출해야 열리는 것은 없습니다. USB는 **유실 대비 사본**입니다.

교육장 공유 LAN으로 13.3GB를 밀지 마세요.

```bash
# 마스터 PC(= 교육장 PC)에서
cp -r ~/rokey_bags/rokey_p2_phase15_20260902_1913 /media/<USB>/
cp -r ~/rokey_bags/rokey_p2_phase15_scene2_1914   /media/<USB>/
sync
```

**사본이 성한지 대조합니다.** sha256은 이미
[`tests/fixtures/README.md`](../../../tests/fixtures/README.md)에 기록돼 있습니다.
원본이 아니라 **USB 쪽**을 검사하는 것입니다 — 큰 파일 복사는 조용히 깨집니다.

```bash
cd /media/<USB>
sha256sum rokey_p2_phase15_20260902_1913/*.mcap
sha256sum rokey_p2_phase15_scene2_1914/*.mcap
```

기록된 값과 다르면 **사본이 깨진 것**이므로 다시 복사합니다. 원본을 지우고
USB만 남기지 마세요.

원본 쪽은 `ros2 bag info`로 한 번 확인해 둡니다.

```bash
ros2 bag info ~/rokey_bags/rokey_p2_phase15_20260902_1913
```

필수 4토픽의 message count가 전부 0이 아니어야 합니다.

---

## 3. hand-eye YAML — 로봇 점유 창

**로봇이 필요한 유일한 항목**이라 점유 창이 열리면 바로 합니다.
`.npy`는 이미 채집돼 있습니다(USB).

```bash
cd <레포 경로>

python3 scripts/handeye_npy_to_yaml.py <경로>/T_gripper2camera.npy \
    --mount eye-in-hand \
    --samples <채집 샘플 수> \
    --translation-units millimeter \
    --out config/calibration/handeye_gripper2camera.yaml
```

- `--translation-units`는 **필수**이고 기본값이 없습니다. `.npy`의 평행이동이
  밀리미터인지 미터인지 적습니다. 크기가 라벨과 어긋나면 **exit 2**로 멈춥니다 —
  밀리미터 값에 `meter`를 붙이면 나중에 로봇 좌표가 1000배 어긋나고, 회전은
  멀쩡해서 눈으로 안 잡힙니다.
- 출력에서 `det(R) = 1.000000000`을 확인합니다.
- 검사에 걸리면 **exit 2**로 멈추고 YAML을 쓰지 않습니다. 행렬이 나쁜
  것이므로 그 자리에서 다시 채집합니다 — 나중에 고칠 수 없습니다.
- 잔차를 기록하지 못했으면 `--residual-mm`을 **생략**하세요.
  `residual_mm: unrecorded`로 남습니다. **추측값을 넣지 마세요.**
- 원시 `.npy`는 커밋하지 않습니다. 스크립트가 sha256만 남깁니다.

---

## 4. 골든 검출 JSON — 카메라만

대표 프레임 5~10장. 스키마와 판정 기준은
[`tests/fixtures/README.md`](../../../tests/fixtures/README.md) §2·§3입니다.

비교기(`scripts/compare_detections.py`)는 이미 들어와 있어서, 골든이 생기는
순간 회귀 검사가 돕니다.

> **오늘은 이 항목이 돌지 않습니다.** `/rokey/detections`에 아무것도 흐르지
> 않아서입니다. 확인한 지점 셋:
>
> | 확인 지점 | 상태 |
> | --- | --- |
> | [`ros2/rokey_p2_bringup/config/default.yaml`](../../../ros2/rokey_p2_bringup/config/default.yaml) | `model_path: ""` — TODO 플레이스홀더 |
> | `models/` (compose가 named volume 로 기대) | 없음 |
> | `detection_node._load_model` / `_infer` | 둘 다 `NotImplementedError` |
>
> 열려면 **가중치와 클래스 목록**(경로·sha256·데이터셋 버전·클래스 목록 4종),
> **전처리 letterbox 규약**(`gain`·`pad_x`·`pad_y` — 추론 구현과 같이 와야 하고,
> 임의로 정하면 모든 박스가 조용히 밀립니다), **`depth_scale` 출처**가 같이 와야
> 합니다. 자세한 것은 [`phase2-gate.md`](../phase2-gate.md) 판정 ①입니다.
>
> `replay_bag.py`는 검출 0건이면 **실패합니다.** 빈 골든 JSON은 비교기를 무조건
> 통과시켜 회귀 검사를 영구히 무력화하므로 그게 맞는 동작입니다. 지금 돌리면
> 골든이 만들어지지 않고 멈춥니다.

아래는 위 셋이 도착한 뒤의 절차입니다. 비전 노드가 `/rokey/detections`를 발행
중인 같은 `ROS_DOMAIN_ID`에서 돌립니다 (QoS 오버라이드는 스크립트가 넣습니다).

**1회차 — 골든을 만든다.** 이 출력이 기준선이 되므로 커밋 전에 눈으로 봅니다.

```bash
python3 scripts/replay_bag.py --bag ~/rokey_bags/rokey_p2_phase15_20260902_1913 --out-dir tests/fixtures
```

나온 JSON은 비교기가 그대로 읽는다. 0건이면 실패하고 빈 파일을 쓰지 않는다.

**2회차 이후 — 회귀를 본다.** `--out-dir`을 반드시 다른 경로로 줍니다.
`tests/fixtures`를 다시 가리키면 골든을 자기 자신으로 덮어써서 회귀 검사가
무조건 통과합니다.

```bash
python3 scripts/replay_bag.py --bag ~/rokey_bags/rokey_p2_phase15_20260902_1913 --out-dir /tmp/actual
for g in tests/fixtures/replay_*.json; do
  python3 scripts/compare_detections.py "$g" "/tmp/actual/$(basename "$g")" || exit 1
done
```

파일명은 `stamp`로만 짓기 때문에 같은 bag이면 두 실행의 이름이 같습니다.
`/tmp/actual`에 짝이 없는 골든이 있으면 그 프레임이 이번 재생에서 안 나온
것이고, 비교기가 아니라 재생 쪽을 먼저 봅니다.

1~3번과 달리 이 항목은 로봇이 필요 없고, 막힌 것도 현장 사정이 아니라 가중치
미도착입니다. **교육장에서 서둘러 할 이유가 없습니다.**

돌아와서 Phase 2 게이트를 돌리기 전에
[`phase2-gate.md`](../phase2-gate.md)를 먼저 읽으십시오. freeze·hand-eye·bag이 다 와도
게이트 세 항목이 바로 도는 것은 아니고, 무엇이 남았는지 거기 적어 뒀습니다.

---

## 관제 화면 404 — 실기와 무관, 5분

어제 화면에서 `/api/stream-session (404)`와 `/api/review-queue (404)`가
찍혔습니다. **401이 아니라 404**라는 게 핵심입니다 — 토큰 문제가 아니라 그
라우트가 등록돼 있지 않다는 뜻이고, 현재 `main`에는 둘 다 있습니다.

즉 **떠 있는 `web-api`가 지금 코드가 아닙니다.** 확인:

```bash
docker compose exec web-api python3 -c \
  "from rokey_p2.api.main import app; print([r.path for r in app.routes])"
```

`/api/stream-session`이 목록에 없으면 이미지가 낡은 것입니다:

```bash
docker compose build web-api
docker compose up -d web-api
```

텔레메트리가 `disconnected`에서 안 넘어가는 것도 같은 원인일 수 있습니다
(WS 라우트가 같은 시기에 들어왔습니다).

---

## 오늘 하지 않을 것

- **화면 디자인 개편** — 데이터가 붙기 전에 레이아웃을 잡으면 두 번 하게
  됩니다. Phase 4a에 합니다.
- **PC에서 되는 일** — 비교기·매퍼·스트림 코드는 이미 `main`에 있습니다.
  현장 시간을 여기 쓰지 않습니다.
- **`config/camera/d435i.yaml` 수정** — 바꾸면 hand-eye와 bag이 함께
  무효가 됩니다.
- **`docker compose down -v`** — 승인 이력이 지워집니다.

---

## 끝나고 남길 것

`inbox/주제/마일스톤-스크린샷/`에 그날 화면을 한 장 남기면 발표 자료가
저절로 쌓입니다. 규칙은 그 폴더의 `README.md`에 있습니다.
