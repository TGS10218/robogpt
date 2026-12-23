# 모델 MANIFEST

가중치 파일 자체는 Git에 넣지 않습니다(`.gitignore`의 `*.pt`·`models/*`).
대신 **어떤 파일이었는지**를 여기 기록합니다. 검출 결과가 이상할 때
"그때 그 모델이 맞나"를 되짚는 유일한 근거입니다.

## 계약

`DetectionArray`가 싣는 두 문자열이 이 표에서 나옵니다
([RFC 0001](../docs/rfc/0001-yolo26-vision-engine.md) §2-1).

| 필드 | 만드는 법 |
| --- | --- |
| `source_model` | 모델 계열 이름. 예: `yolo26n` |
| `model_version` | `<가중치 sha256 앞 12자>` + `+` + `<export 형식>` |

export 형식은 **점을 뺀 확장자**입니다 — `pt`, `onnx`. `.pt`가 아닙니다.
구분자 `+` 다음에 점이 또 오면 읽기 어렵고, 값 자체는 같은 것을 가리킵니다.

`model_version`에 학습 태그(`tools_yolo26n` 같은 run 이름)만 쓰지 않습니다.
같은 이름으로 다시 학습하면 구분이 사라집니다.

## 현재 항목

| 항목 | 값 |
| --- | --- |
| `source_model` | `yolo26m` |
| `model_version` | `b0ae9cdda140+pt` |
| 가중치 파일명 | `best.pt` |
| 가중치 sha256 (앞 12자) | `b0ae9cdda140` |
| export 형식 | `pt` |
| 데이터셋 버전 | `data_0909` (**원문 미확인** — 체크포인트 `train_args.data` 가 `/content/dataset/data_0909/data.yaml`. Roboflow 프로젝트·버전은 학습한 사람만 안다) |
| 클래스 수 | 7 |

sha256 전체: `b0ae9cdda140f5915bc114ab5754c205dae38af75210e2f8335187d9b72a0478`

> **살아 있는 확인 — 컨테이너를 안 열어도 된다**(감사관 09-08 05:3x).
> **`/rokey/detections` 가 나오고 있으면, 실린 `.pt` 의 sha256 앞 12자는 위 값이 맞다.**
>
> | 고리 | 근거 |
> | --- | --- |
> | 파라미터가 이 값을 선언한다 | `ros2/rokey_p2_bringup/config/default.yaml:30` — `model_version: b0ae9cdda140+pt` |
> | 해시가 다르면 **적재를 거부**한다 | `detection_node.py:104-108` → `publish_gate.py:79-101` |
> | 모델이 없으면 **한 프레임도 발행 안 한다** | `detection_node.py:329-330` (`if self._model is None: return`) |
> | 그 호출이 `__init__` 에 있다는 것은 검사가 잠근다 | `tests/test_vision_publish_gate.py:244-247` (AST) |
>
> **그러므로 토픽이 살아 있다는 사실 자체가 모델 신원의 증거다** — `docker exec` 로 해시를 다시
> 뜰 필요가 없다. **반대로 토픽이 조용하면 「카메라가 죽었나」 말고 「가중치가 거부됐나」도 후보다**
> (거부는 `refusing the weights: …` 로 노드 로그에 남는다).
>
> **한계**: 이것이 증명하는 것은 **파일과 파라미터가 서로 맞는다**는 것이다. 둘을 **같이** 바꾸면
> 검사는 통과한다. 그 경우를 막는 것은 이 문서(위 sha256 원문)이지 런타임이 아니다.
(131,264,639 bytes). 앞 12자만으로 `model_version`을 만들지만, 대조는 전체로
합니다. 2026-09-10 20:0x 에 `models` 볼륨을 교체하고 **컨테이너 안에서 64자
전부** 대조했습니다 — 앞 12자만 보고 넘어가지 않았습니다.

**131 MB 인 이유**: 이 파일은 추론용으로 깎은 가중치가 아니라 **학습
체크포인트**입니다. `optimizer`·`scaler`·`ema` 가 함께 들어 있습니다
(`torch.load` 키: `best_fitness · date · docs · ema · epoch · git · license ·
model · modelopt · optimizer · scaler · train_args · train_metrics ·
train_results · updates · version`). `model` 키는 `None` 이고 **`ema` 가 실제
가중치**입니다 — ultralytics 는 `ema` 를 먼저 쓰므로 `YOLO(path)` 가 그대로
`DetectionModel`(21.78 M 파라미터, `yolo26m.yaml`, `nc=7`)을 싣습니다.
**깎아서 sha256 을 바꾸지 않았습니다** — 파일의 신원이 sha256 이고, 올라온
파일 그대로가 지금 실린 파일입니다.

데이터셋 버전 칸이 `tool_v1`에서 Roboflow 좌표로 바뀌었습니다. 팀 안에서
부르는 이름은 되짚을 수 있는 식별자가 아니라는 아래 「데이터셋 계보」의
설명을 칸 자체에 반영한 것입니다.

클래스 목록 — **순서가 계약입니다.** 모델은 인덱스를 내고, 이 순서로 이름을
붙입니다. 순서가 틀리면 오류 없이 물체 이름이 바뀝니다.

```
0 bolt
1 hammer
2 monkeyspanner
3 nail
4 pliers
5 screwdriver
6 wrench
```

클래스 문자열은 학습 `names` 계약이라 바꾸지 않습니다. 교육장에 놓은 물체는
**플라스틱 토이 공구**입니다. `hammer` 가 실제 망치라는 뜻이 아닙니다.

이 순서의 근거는 학습이 **실제로 읽은** `data.yaml`의 `names:`입니다. 사람이
옮겨 적은 값이 아니라 마스터 PC에서 컨테이너 안의 파일을 직접 읽은 것입니다
(`inbox/주제/마스터PC-작업기록/2026-09-03_1517_YOLO26-가중치-신원수집.md`).

이번 재학습이 읽은 구성은 저장소 안에 있습니다 —
[`scripts/train/data_tools_wide.yaml`](../scripts/train/data_tools_wide.yaml).
그 파일의 `names`와 `nc`를 위 블록과 묶는 것이
`tests/ci/test_model_manifest.py`이고, 실제로 나온 `.pt` 안의 이름은
`m.names`로 다시 확인해야 합니다(아래 「아직 확인되지 않은 것」).

### 학습 설정

값의 출처는 **체크포인트 안의 `train_args`** 입니다(`args.yaml`·`results.csv`
는 아직 안 받았습니다). 사람이 옮겨 적은 값이 아니라 `torch.load` 로 읽은 것입니다.

| 항목 | 값 |
| --- | --- |
| task | `detect` |
| 아키텍처 | `yolo26m.yaml`, `scale: m`, **21.78 M 파라미터** (`ema.yaml` / `ema.parameters()`) |
| 베이스 모델 | `train_args.model` = `/content/drive/MyDrive/best.pt` — **원문 미확인**. 우리 `ba841bc0b9bd+pt` 가 아니다(그건 `yolo26n`) |
| `imgsz` | `640` |
| epochs | 200 (설정값). **체크포인트는 `epoch: 105`** — 200 회를 끝낸 파일이 아니다 |
| batch | `8` |
| `scale` | `0.5` — 직전 항목은 `0.0` |
| `multi_scale` | `0.0` — 직전 항목과 같음 |
| 학습 run | **미확인** — Colab(`/content/…`)에서 돌았고 run 디렉터리가 이 기계에 없다 |
| 학습 지표(체크포인트 `train_metrics`) | mAP50 `0.995` · mAP50-95 `0.9742` · P `0.9959` · R `0.9972` · `fitness` `0.97423` |
| 학습 날짜 | `2026-09-10T06:20:46Z` (= 15:20 KST) |
| ultralytics | `8.4.146` |

> [!WARNING]
> **`train_metrics` 는 학습 쪽 숫자입니다.** 그 값으로 채택을 판정하지 않습니다 —
> 판정은 아래 「평가 세트」의 `data_test_0907` 대조입니다.
> 학습 run 과 데이터셋 원본이 이 기계에 없어서 **재현은 지금 불가능**합니다.

ultralytics·torch가 [`docker/vision.Dockerfile`](../docker/vision.Dockerfile)의
핀과 **같습니다.** 같은 `rokey_p2_b2-vision` 이미지에서 학습했고, 그 핀은
`427567a671c3+pt` 때 학습 컨테이너 안에서 직접 확인한 값입니다.

`imgsz`가 640에서 960으로 바뀐 것이 이번 갱신에서 **코드를 건드리는 유일한
항목**입니다. 추론도 960이어야 합니다 —
`ros2/rokey_p2_vision/rokey_p2_vision/letterbox.py`의 `DEFAULT_IMGSZ`이 그
값이고, `tests/ci/test_model_manifest.py`가 이 칸과 그 상수를 묶습니다.
갈라지면 오류 없이 작은 물체만 사라집니다 — 이번 재학습이 고치려던 바로 그
증상입니다.

**아직 안 온 값이 두 칸 있습니다.** `args.yaml` 과 `results.csv` 를 받으면
채웁니다. 추측해서 적지 않습니다 — 이 파일은 되짚는 근거지 요약이 아닙니다.

### 어디에 있나

학습 원본은 마스터 PC(로봇이 붙은 교육장 PC)의 학습 run 디렉토리입니다.

```
~/corecode/yolo_train/runs/tools_yolo26n_noscale/weights/best.pt
```

절대 경로를 적지 않는 것은 `AGENTS.md`의 개인 경로 규칙 때문이고, 실용적인
이유도 같습니다 — 경로는 기계마다 다르고 **파일의 신원은 sha256입니다.**

추론이 읽는 자리는 그 원본이 아니라 **`vision` 컨테이너 안의 `/models/best.pt`**
입니다. `compose.yaml`이 named volume `models`를 `/models`에 마운트하고,
`default.yaml`의 `model_path`가 그 안을 가리킵니다. 두 파일이 갈라지면
`tests/ci/test_model_manifest.py`가 막습니다.

**새 가중치는 아직 그 자리에 없습니다.** 아래는 직전 가중치
(`427567a671c3+pt`)를 마스터PC(클로드)가 컨테이너 안에서 직접 확인한 기록입니다
(`inbox/주제/마스터PC-작업기록/2026-09-03_1915_가중치-배선과-런타임-QoS-판정.md`).
같은 확인을 새 파일로 다시 하면 이 블록을 바꿉니다.

```console
$ docker compose exec vision ls -la /models/best.pt
-rw-r--r-- 1 root root 5374277 Sep  3 06:35 /models/best.pt
$ docker compose exec vision sha256sum /models/best.pt
427567a671c3b123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db  /models/best.pt
```

그래서 이 파일이 머지된 시점과 볼륨 교체 시점 사이에는 **노드가 적재를
거부합니다.** 볼륨의 `427567a671c3...`과 여기 적힌 `5a99f93d4e9a...`가 다르기
때문입니다. 그것이 의도한 동작입니다 — 640으로 학습된 가중치를 960 파이프라인에
태우느니 안 도는 편이 낫습니다. 새 `best.pt`를 볼륨에 넣으면 풀립니다.

**볼륨은 Git에 없습니다.** 다른 PC에서는 같은 복사를 다시 해야 하고,
`docker compose down -v`를 하면 사라집니다. 복사 전에는 노드가 죽지 않고
거부 사유를 로그에 남긴 뒤 구독하지 않습니다 — `model_path`가 비어 있던
때와 같은 무동작 기동입니다.

`detection_node`가 기동할 때 이것을 실제로 대조합니다. `model_path`의 파일을
sha256으로 재서 `model_version`의 앞 12자와 다르면 **적재를 거부하고 구독하지
않습니다**(`publish_gate.weights_block_reason`). 같은 경로에 다른 `.pt`를
놓아도 노드는 옛 `model_version`으로 계속 발행하지 않습니다 — 골든 픽스처는
그것을 만든 가중치하고만 비교할 수 있기 때문입니다.

### 출처

- `5a99f93d4e9a+pt` 값 제출: 마스터PC(클로드), 2026-09-03 재학습 완료 보고.
  `runs/tools_yolo26n_merged/weights/identity.json` 원문 기준
- 직전 `427567a671c3+pt` 값 최초 제출: 박성은, 2026-09-03
  (`inbox/개인/박성은/memo`, PR #75·#77)
- 직전 값 실측 확인: 마스터 PC Claude Code, 2026-09-03 15:17
  (`inbox/주제/마스터PC-작업기록/2026-09-03_1517_YOLO26-가중치-신원수집.md`)

`identity.json`의 `git_sha`가 `"unknown"`입니다. 학습 컨테이너에 저장소의
`.git`이 없어 `git rev-parse`가 실패했고, 당시 스크립트가 그 예외를 삼켰습니다.
스크립트는 PR #106에서 고쳤고(못 찾으면 학습을 시작하지 않습니다), **이미 나온
이 가중치에는 소급되지 않습니다.**

**실제 커밋은 `0196c1f`입니다.** 추정이 아니라 reflog로 확정한 값입니다 —
학습 시작(`args.yaml` mtime 21:56:58)이 HEAD가 `0196c1f`이던 구간
(21:21:50~22:19:44) 안에 있습니다
(`inbox/주제/마스터PC-작업기록/2026-09-04_0117_재학습-판정-bolt-통과-nail-붕괴.md`).

### 이 학습 런이 공식 기준입니다

2026-09-03 21:50 이후에 돈 런(`runs/tools_yolo26n_merged`)을 Phase 2 골든 회귀의
기준으로 확정합니다. 임재범 결정, 2026-09-03.

**이것은 "이 모델이 좋다"는 판정이 아닙니다.** 저장소가 어느 가중치에 맞춰
설정돼 있는지를 정하는 것뿐입니다.

**그리고 배포 시야 성능은 이제 쟀고, 결과가 부분입니다.** 아래 「배포 시야
판정」을 반드시 같이 읽으십시오 — `nail`이 0.000입니다. 이 절이 「공식
기준」이라고 적힌 것은 **저장소 설정의 기준**이라는 뜻이지 이 모델로
확정한다는 뜻이 아닙니다. 구 모델로 되돌리는 선택지가 아직 열려 있습니다.

### 배포 시야 판정 — 현재 항목 `ba841bc0b9bd+pt` (2026-09-04 15:09)

숫자는 여기 옮기지 않습니다. 원문과 클래스별 표는
[M7 결과 기록](../inbox/주제/마스터PC-작업기록/2026-09-04_1509_M7-R1-1차결과.md)
에 있고, 설계와 판정 규칙은
[M7 시작 기록](../inbox/주제/마스터PC-작업기록/2026-09-04_1259_M7-R1-1차-진단런.md)
에 런 **이전에** 적혀 있습니다.

요지만 적습니다. `wide_val` 전체 mAP50 **0.642 → 0.775**, `nail` Recall
**0.0 → 0.893**, 근접 `single_nail2` bag 이 **9/9 `nail`**. 구 항목이 `nail` 을
`hammer` 로 부르던 현상이 사라졌습니다. **`wrench` 는 Recall 0.0 그대로입니다**
— 구 항목에서도 0.0 이었고 이번 학습이 만든 퇴행이 아닙니다.

`min_confidence` 는 0.5 그대로이고 낮추지 않았습니다.

### 평가 세트 — 현재 항목 `b0ae9cdda140+pt` × `data_test_0907` (2026-09-10 20:0x)

**채택 판정의 근거입니다.** T26 과 **같은 세트·같은 도구**(`m.val()` 기본값,
`min_confidence`·NMS·`max_det` 미변경)로 셋을 나란히 쟀습니다. 대조군으로 직전
항목을 다시 돌렸고 **09-07 기록값을 그대로 재현**했습니다(0.962 / 0.855 /
0.898 / 0.917 → 0.9620 / 0.8542 / 0.8996 / 0.9155). 재현이 맞으니 나머지 두 줄도
같은 자에서 잰 값입니다.

| 모델 | `imgsz` | mAP50 | mAP50-95 | P | R |
| --- | --- | --- | --- | --- | --- |
| 직전 `ba841bc0b9bd+pt` (`yolo26n`) | 960 | 0.9620 | 0.8542 | 0.8996 | 0.9155 |
| **현재 `b0ae9cdda140+pt` (`yolo26m`)** | **640** | **0.9948** | 0.8988 | **0.9897** | **0.9778** |
| 현재 `b0ae9cdda140+pt` (`yolo26m`) | 960 | 0.9924 | **0.9036** | 0.9566 | 0.9672 |

**T26 이 지목한 약점이 풀립니다.** `wrench` 는 182 인스턴스 중 39(21 %)이고 직전
항목의 전체 값을 끌어내리던 클래스였습니다 — Recall `0.641` → **`0.889`**(640),
mAP50 `0.781` → **`0.994`**. `screwdriver` 도 `0.833` → `1.000` 입니다.

**640 을 고른 이유.** 학습 `imgsz` 가 640 이고, 이 저장소는 추론 `imgsz` 를 학습값에
묶습니다(`tests/ci/test_model_manifest.py::test_inference_imgsz_matches_the_training_imgsz`).
960 으로 돌리면 mAP50-95 가 0.005 높지만 `monkeyspanner` Recall 이 `0.989` →
`0.870` 으로 떨어지고, 무엇보다 **학습과 추론 크기가 갈라집니다** — 이 문서가
960 을 도입할 때 적은 금지 사항이 그것입니다(「640으로 학습된 가중치를 960
파이프라인에 태우느니 안 도는 편이 낫습니다」).

**960 이던 이유가 사라진 것은 아닙니다.** 960 은 `yolo26n` 이 작은 물체에서
무너져서 올린 값입니다. 지금은 모델이 `yolo26n`(2.4 M) → `yolo26m`(21.78 M)으로
바뀌었고 640 에서 `bolt`·`nail` Recall 이 `1.000`·`0.966` 입니다. **같은 크기에서
다른 모델이라 그 근거가 그대로 옮겨오지 않습니다** — 스마트폰 세트의 값이고
D435i 라이브가 아니라는 T26 의 한계는 여기에도 그대로 붙습니다.

추론 속도(RTX 4060 Laptop, 1280×720 더미 20회 평균):

| 모델 | `imgsz` | ms/frame | VRAM peak |
| --- | --- | --- | --- |
| 직전 `yolo26n` | 960 | 7.7 | 71 MiB |
| **현재 `yolo26m`** | **640** | **9.4** | 166 MiB |
| 현재 `yolo26m` | 960 | 17.9 | 218 MiB |

30 Hz 프레임 예산 33 ms 안입니다.

### 골든 재채집과 **실기 도메인에서의 불일치** (2026-09-10 20:2x)

골든 8장은 A1 bag(`rokey_p2_phase15_tools_A1_20260903_2025`, D435i 1280×720)을
`--skip 30 --max-frames 0` 으로 재생해 **같은 stamp 8개**로 다시 뽑았습니다
(M3 절차, `--expect-model-version b0ae9cdda140+pt`). 559 프레임 수집, 빈 프레임 0.
프레임을 옮기지 않았으므로 **차이는 모델뿐입니다.**

> [!WARNING]
> **같은 프레임에서 두 모델이 다른 것을 봅니다.** 스마트폰 세트의 개선과 방향이
> 다르므로 여기 적습니다 — `data_test_0907` 은 스마트폰 2048×1536 이고 A1 은
> **실기 D435i** 입니다.
>
> | | 직전 `ba841bc0b9bd+pt` @960 | 현재 `b0ae9cdda140+pt` @640 |
> | --- | --- | --- |
> | 박스 수(8장 합계) | 32 | **40** |
> | 라벨 집합 | `bolt` · `hammer` · `monkeyspanner` · `pliers` | `hammer` · `pliers` · **`wrench`** |
>
> 한 프레임(`1788434750.208682861`)을 같은 전처리로 갈라 보면:
>
> | 모델 | `imgsz` | 박스 |
> | --- | --- | --- |
> | 직전 | 960 | `bolt` 0.922 (71×144) · `hammer` 0.963 · `pliers` 0.929 |
> | 현재 | 640 | `hammer` 0.961 · `pliers` 0.949 · `pliers` 0.815 (234×432) · `wrench` 0.908 (363×88) · `wrench` 0.723 (165×62) |
> | 현재 | 960 | 같은 5개 (`imgsz` 효과가 아니다) |
>
> **읽을 것 셋.** ① 직전 모델이 conf 0.92 로 잡던 **작은 `bolt`(71×144)를 현재
> 모델은 못 잡습니다.** ② 직전이 `monkeyspanner` 로 부른 것을 현재는 `wrench`
> 로 부릅니다 — `data_test_0907` 에서 `wrench` 가 크게 오른 것과 같은 방향이라
> **데이터셋 `data_0909` 의 라벨 정의가 바뀐 것이 후보**입니다(원문 미확인).
> ③ 960 에서도 같으므로 `imgsz` 선택의 문제가 아닙니다.
>
> **A1 장면에는 정답 라벨이 없습니다.** 그래서 이 표는 「어느 쪽이 맞다」가
> 아니라 **「두 모델이 실기 도메인에서 다르게 본다」** 는 관측입니다. 판정에
> 쓰려면 D435i 프레임에 라벨을 붙인 세트가 필요하고 그것은 아직 없습니다
> (「아직 확인되지 않은 것」에 넣습니다).
>
> 되돌림은 한 번의 복사입니다 — 직전 가중치는
> `~/Dev/reference/models_backup/best_ba841bc0b9bd_old-0910.pt`(sha256 대조 완료),
> 이미지는 `rokey_p2_b2-vision:pre-yolo26m-0910`.

### 평가 세트(T26) — 현재 항목 `ba841bc0b9bd+pt` × `data_test_0907` (2026-09-07 09:49)

**이것은 배포 시야 판정이 아닙니다.** 박성은이 스마트폰으로 찍어 라벨링한 58장(Roboflow
`p2b2_add2` v2, zip 지문 `62c26ec759cd`, 182 인스턴스)으로 동결 모델을 한 번 잰 것이고,
숫자는 **D435i 라이브 성능이 아닙니다**. 판정 숫자는 위 `wide_val` 그대로입니다. 원문과
클래스별 표, 실패 두 번의 원문은
[T26 기록](../inbox/주제/마스터PC-작업기록/2026-09-07_0949_T26-평가세트-0907-wrench편중.md)에 있습니다.

| 세트 | 장수 · 인스턴스 | mAP50 | mAP50-95 | P | R |
| --- | --- | --- | --- | --- | --- |
| `data_test_0907` test | 58 · 182 | **0.962** | **0.855** | 0.898 | 0.917 |

읽을 때 감안할 것 둘. **① `wrench` 편중** — `wrench` 가 182 중 39(21 %)로 가장 많고 `wrench` 만
Recall 0.628(mAP50 0.781)이어서 전체 값이 `wrench` 한 클래스에 끌려 내려갔습니다. 나머지 6종은
mAP50 0.986~0.995 입니다. `wrench` 약점은 `wide_val` 에서 이미 Recall 0.0 으로 알려진 것이고,
이 세트에서 0.628 인 것은 「실기보다는 잡는다」는 단서일 뿐입니다. **② 도메인** — 스마트폰
2048×1536, 실기 D435i 1280×720 이 아닙니다. 낮게 나와도, 높게 나와도 **재학습 결정의 근거가
아닙니다**(동결).

`min_confidence`·NMS·`max_det` 는 건드리지 않았고 `m.val()` 기본값입니다. 지정본이었던
`data_test_0905`(`wrench` 40)는 라벨 1개가 어긋나 돌리지 않았습니다 — 차이는 기록 §0.

### 배포 시야 판정 — 직전 항목 `5a99f93d4e9a+pt` (2026-09-04 01:17)

`wide_val` test split(실기 작업 시야 4장, 클래스당 4 인스턴스)으로 구·신
모델을 같은 지표로 쟀습니다. 원문은
`inbox/주제/마스터PC-작업기록/2026-09-04_0117_재학습-판정-bolt-통과-nail-붕괴.md`
입니다.

| | 구 `427567a6` @640 | 구 @960 | 신 `5a99f93d` @960 |
| --- | --- | --- | --- |
| mAP50 | 0.498 | 0.575 | **0.642** |
| mAP50-95 | 0.451 | 0.520 | **0.555** |
| Precision | 0.632 | 0.738 | **0.802** |
| Recall | 0.380 | 0.461 | 0.482 |

클래스별 mAP50 (960 대 960):

| 클래스 | 구 | 신 | Δ |
| --- | --- | --- | --- |
| `bolt` | 0.745 | **0.995** | +0.250 |
| `pliers` | 0.245 | 0.995 | +0.750 |
| `hammer` | 0.495 | 0.945 | +0.450 |
| `screwdriver` | 0.459 | 0.788 | +0.329 |
| `monkeyspanner` | 0.589 | 0.526 | −0.063 |
| `wrench` | 0.745 | 0.245 | −0.500 |
| `nail` | 0.745 | **0.000** | **−0.745** |

**판정 기준이던 `bolt`는 통과했습니다.** 근접 촬영에서 구 모델이 아예 검출하지
못하던 것(빈 리스트)이 0.939가 됐습니다. 크기 임계를 겨냥한 재학습이 그 지점에서
먹혔습니다.

**근접 퇴행이 없다는 것은 단일 물체 근접 촬영 기준입니다** — `hammer`
0.984 → 0.986. 축소 증강(`scale 0.9`, `multi_scale 0.5`)이 큰 물체를 해치지
않았다는 뜻이고, 작업대 시야로 일반화되지 않습니다.

**작업대 시야(A1)에서는 두 모델이 서로 다른 것을 봅니다.**

| 모델 | A1 검출 |
| --- | --- |
| 구 @640 | `pliers` 0.963, `monkeyspanner` 0.936, `screwdriver` 0.924, `pliers` 0.717 |
| 신 @960 | `bolt` 0.972, `hammer` 0.955, `pliers` 0.941, `hammer` 0.822 |

A1에는 도구가 7개 있는데 **둘 다 4개만** 냅니다. 그리고 그 4개의 라벨이
겹치지 않습니다 — 둘 다 맞을 수는 없습니다. 어느 쪽이 맞는지는 `wide_val`
라벨(`--assign` 네 줄)로 판정되며 위 클래스별 표가 그 판정 결과입니다.
**"근접이 괜찮다"를 "배포 시야가 괜찮다"로 읽지 마십시오.**

**그런데 `nail`의 Recall이 0.000입니다.** 못 잡는 게 아니라 `hammer`로
부릅니다 — 근접 bag에서도 `nail` 0.963이던 것이 `hammer` 0.577로 나옵니다.
test split과 근접 bag 양쪽에서 재현되므로 표본 노이즈로 보기 어렵습니다.
클래스 불균형은 배제됐습니다(`nail` 487개, 12.9%).

**표본이 작습니다 — 클래스당 4 인스턴스입니다.** `nail` R=0.000은 "4개 중
0개"라는 뜻이고 클래스별 순위를 이 숫자로 확정하면 안 됩니다. `wrench`
퇴행(0.745 → 0.245)은 특히 그렇습니다. `nail`만 근접 재현이라는 독립 증거가
있습니다.

**미해결: `nail` 오인의 원인.** 남은 후보는 새 데이터셋의 `nail` 라벨 품질,
`nail`/`hammer` 시각적 유사성(둘 다 자루+머리 구조), 증강(`degrees 15`,
`scale 0.9`)이 못을 망치 비율로 만드는 경우입니다.

**구 모델은 그대로 있습니다** — `~/corecode/yolo_train/runs/tools_yolo26n/weights/best.pt`,
sha256 `427567a671c3b123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db`.
되돌리는 비용은 볼륨 `cp` 한 번과 이 파일을 되돌리는 PR 하나입니다.

**어느 모델로 갈지는 임재범 결정입니다.** 에이전트가 정하지 않습니다.

직전 기준이던 15:17 런(`runs/tools_yolo26n`, `427567a671c3+pt`)을 대체합니다.
그 가중치는 자기 test 셋에서 mAP50-95 0.99였지만 교육장 작업대 시야에서는
물체 크기가 410px 아래로 내려가면 무너졌습니다. 학습셋 1,512장이 전부 "한 장에
도구 하나, 크게"였던 것이 원인이고, 그것을 고치려고 데이터셋과 `imgsz`를
바꾼 결과가 이 런입니다
(`inbox/주제/마스터PC-작업기록/2026-09-03_2049_도구-bag-채집과-크기-임계-규명.md`).

같은 이름으로 다시 돌리면 조용히 덮어씁니다. `train_tools_yolo.py`가
`model.train(..., exist_ok=True)`를 부르기 때문입니다. 실제로 21:50에 중단된
`tools_yolo26n_small` 런은 `best.pt`만 남고 `identity.json`이 없습니다 —
**`identity.json`이 없는 런은 신원이 없으므로 이 표에 올릴 수 없습니다.**

**다른 학습본이 나오면 sha256이 달라집니다.** 그때는 이 파일을 덮어쓰지 말고
맨 아래 이력 표에 한 줄을 더합니다.

## 데이터셋 계보

| 항목 | 값 |
| --- | --- |
| Roboflow project | `p2b2_add` |
| Roboflow version | `1` |
| Roboflow workspace | `pcpcsm2-naver-com` |
| 라이선스 | CC BY 4.0 |
| 배포 zip sha256 (앞 12자) | `becbf723cceb` |
| train/val 경로 | 컨테이너 `/yolo_train/dataset_merged/` |
| test 경로 | 컨테이너 `/yolo_train/wide_val/` — 실기 D435i 4장 |

되짚을 수 있는 식별자는 위 Roboflow 좌표와 zip 지문입니다. 팀 안에서 부르는
이름(`tool_v1` 같은)은 식별자가 아닙니다. workspace 는 직전 `p2b2_final` 과
같고, zip 은 `~/Downloads/dataset_merged.zip` (133M) 입니다.

세 칸의 출처는 이렇습니다. workspace 와 라이선스는 export zip 안
`dataset/data.yaml` 의 `roboflow:` 블록과 `README.dataset.txt` 에 그대로 적혀
있습니다 — Roboflow 화면을 열 필요가 없습니다. zip 지문은 마스터 PC 에서
`sha256sum ~/Downloads/dataset_merged.zip` 으로 뽑았습니다. 전체 값:
`becbf723ccebc75f2f1196439ae697fe84b61daec53237f0a909562f87668d92`
(139,038,829 bytes).

**이 zip은 Roboflow export 원본이 아니라 재포장본입니다.** 안에
`merge_datasets.py`·`seg_to_bbox.py`가 함께 들어 있고, 이미지는 export 시각
(12:39)인데 라벨 `.txt`는 21:44로 로컬에서 다시 만든 것입니다. 이 칸은 학습이
실제로 읽은 파일의 지문을 적는 자리이므로 이 값이 맞습니다 — 직전 행의
`338c8f095e1b`도 재포장본 `dataset_modified.zip`의 지문이었고, 두 파일을 이 PC에서
대조해 그 값이 지금도 일치함을 확인했습니다. Roboflow 원본 export의 지문이 따로
필요하면 재다운로드가 필요하며, 같은 버전이라도 바이트가 같다는 보장은 없습니다.

**이 데이터셋은 Roboflow Universe에 공개돼 있습니다** —
`https://universe.roboflow.com/pcpcsm2-naver-com/p2b2_add`, 라이선스 `CC BY 4.0`.
무료 플랜이 공개 프로젝트만 지원하기 때문이며 **의도된 상태입니다**(임재범 확인).
사고로 새어 나간 것이 아닙니다. 따라오는 두 가지만 기억하면 됩니다 — 교육장에서
촬영한 원본 이미지가 인터넷에서 열람 가능하고, CC BY 4.0이라 이 데이터를 쓴
결과물에는 출처 표시가 따릅니다.

직전 `p2b2_final` v1 대비 무엇이 달라졌는지는
[`scripts/train/data_tools_wide.yaml`](../scripts/train/data_tools_wide.yaml)
머리말에 있습니다 — 이미지 1,512 → 3,225장, 다중 객체 이미지 0 → 307장,
해상도 720×1280 세로 → 1280×720 가로(D435i와 동일), 물체 크기 중앙값
522px → 323px.

test split은 Roboflow가 아니라 **실기에서 채집한 4장**입니다. 배포 시야 성능을
잴 유일한 수단이라 train 에 넣지 않습니다. 라벨은
`scripts/train/label_from_color.py`로 만들었고, 그 `--assign` 네 줄이 없으면
28박스를 재현할 수 없습니다 — 마스터PC(클로드)가 커밋하기로 했습니다.

### 직전 데이터셋 (`427567a671c3+pt` 기준)

| 항목 | 값 |
| --- | --- |
| Roboflow workspace | `pcpcsm2-naver-com` |
| Roboflow project | `p2b2_final` |
| Roboflow version | `1` |
| 라이선스 | CC BY 4.0 |
| 배포 zip sha256 (앞 12자) | `338c8f095e1b` |
| 학습이 읽은 경로 | 컨테이너 `/yolo_train/dataset_modified/data.yaml` |

Roboflow export를 한현준이 라벨 `.txt` 형식만 통일한 것이 `dataset_modified`이며,
클래스 순서는 원본과 동일합니다(박성은 확인). zip 지문 전체:
`338c8f095e1b2c12cfda71ae303de57628963148a6cbef872c93324d03737e10`.
마스터 PC의 `~/Downloads`에 사본 3개가 있는데 셋 다 이 값이라 같은 파일입니다.

## letterbox 규약 (확정)

직접 letterbox 한다. ultralytics `predict()`에 원본 프레임을 넣지 않는다.

`_infer`가 `imgsz=640` 정사각으로 letterbox한 **numpy/BGR 이미지**를 넣고,
나온 `boxes.xyxy`를 letterbox 좌표계로 본다. `gain`/`pad`는 그 전처리가 계산한
값이다. `map_detections`가 원본 좌표로 되돌린다.

이미 640×640이면 ultralytics 8.4.146의 내부 letterbox는 항등이다
(`gain=1`, pad 0). 640은 stride 32의 배수라 `auto` 값과 무관하게 그렇다.
그래서 출력 좌표가 우리 letterbox 공간과 같다. 이 가정은 `predict`에
**numpy 이미지**를 넣을 때만 성립한다. `torch.Tensor`를 넣으면
전처리(letterbox·BGR→RGB)를 건너뛴다.

식은 tag `v8.4.137` `ultralytics/data/augment.py` `LetterBox.get_params`
(`center=True`, `auto=False`, `scaleup=True`)이다. `rect=false`라
`predictor.pre_transform`이 `auto=False`를 넘긴다. 구현은
`ros2/rokey_p2_vision/rokey_p2_vision/letterbox.py`. D435i 1280×720은
`gain=0.5`, `pad_x=0`, `pad_y=140`이다.

**이 세 숫자가 `imgsz`와 함께 움직인다.** 960이던 때는 `gain=0.75`, `pad_y=210`
이었다. 그래서 `imgsz`가 바뀌면 그 전에 뽑은 골든은 무효다 — 같은 프레임이
모델에 다른 크기로 들어가므로 박스가 달라진다. 두 값의 차이는 작지 않다:
교육장 작업대의 도구 150~350px이 640에서는 75~175px로, 960에서는 112~262px로
들어간다.

항등(`gain=1`, `pad=0,0`)을 골든에 박지 않는다. `.onnx`/`.engine`으로 바꿔도
같은 전처리 경로를 쓰기 위해서다.

## 확인된 것 — 런타임 대조 1회 통과 (`427567a671c3+pt`)

2026-09-03 19:15에 마스터 PC가 `model_path`를 켜고 기동했고, 이 파일이 그때
주장하던 값들이 실기에서 처음으로 검사를 받았습니다. **아래는 직전 가중치의
결과이고, 현재 항목의 `5a99f93d4e9a+pt`는 아직 같은 검사를 받지 않았습니다.**
경로가 검사한 것은 값이 아니라 배선이므로 이 절은 그대로 둡니다 — 같은 배선을
새 가중치로 다시 통과해야 합니다.

| 주장 | 실기 결과 |
| --- | --- |
| sha256이 `model_version`의 앞 12자와 맞는다 | 거부 로그 없음 — 적재됨 |
| 클래스 7개, 위 순서 | `m.names` = `{0: 'bolt', 1: 'hammer', 2: 'monkeyspanner', 3: 'nail', 4: 'pliers', 5: 'screwdriver', 6: 'wrench'}` — **순서까지 일치** |
| `source_model`·`model_version`을 싣는다 | `/rokey/detections`에 `yolo26n` / `427567a671c3+pt`로 나옴 |

클래스 순서는 지금까지 Roboflow `data.yaml`을 옮겨 적은 값이었고 `.pt` 안을
직접 본 사람이 없었습니다. 한 번 6개를 틀린 적이 있어(PR #76→#78) 가장 위험한
항목이었는데, **이제 `.pt`에서 직접 확인됐습니다.**

## 아직 확인되지 않은 것

- **실기 도메인(D435i) 라벨 세트가 없다.** `data_test_0907` 은 스마트폰
  2048×1536 이고, A1 bag 은 라벨이 없다. 그래서 `b0ae9cdda140+pt` 가 A1 장면에서
  작은 `bolt` 를 놓치고 `monkeyspanner` 를 `wrench` 로 부르는 것이 **개선인지
  퇴행인지 이 저장소의 자료로는 판정할 수 없다**(위 골든 절 경고).
- **`data_0909` 의 원문**(Roboflow 프로젝트·버전·클래스 정의)과 학습 run 이
  이 기계에 없다. 라벨 정의가 바뀌었는지는 학습한 사람만 답할 수 있다.

`5a99f93d4e9a+pt`에 대해 아래가 비어 있습니다. 이 파일은 그 값들을
**받으면 채우고, 받기 전에는 비워 둡니다.**

| 무엇 | 상태 |
| --- | --- |
| 컨테이너 안 sha256 | ✅ 2026-09-04 09:52 확인 — 아래 |
| `.pt` 안의 클래스 이름·순서 | ✅ 2026-09-04 09:52 확인 — 아래 |
| `args.yaml`의 batch, `results.csv` 행 수 | ✅ `batch: 8`, 151행 = 헤더 + 150 epoch |
| `nail` 오인의 원인 | ✅ **축소 증강.** M7 이 `scale`·`multi_scale` 을 0 으로 두고 확증했다 — [M7 결과](../inbox/주제/마스터PC-작업기록/2026-09-04_1509_M7-R1-1차결과.md) |

배포 시야 성능은 위 「배포 시야 판정」에, `git_sha`는 `0196c1f`로 확정돼
있습니다.

### 컨테이너 안 실측 (M1, 2026-09-04)

`models` 볼륨을 `runs/tools_yolo26n_merged/weights/best.pt`로 교체한 뒤
**컨테이너 안에서** 직접 잰 값입니다. 호스트에서 잰 값이 아닙니다.

```console
$ docker compose exec vision sha256sum /models/best.pt
5a99f93d4e9a020dda7e98f8c255b310424cf0da28bafe59c5d2770d475cf527  /models/best.pt

$ docker compose exec vision ls -la /models/best.pt
-rw-r--r-- 1 root root 5419269 Sep  3 15:44 /models/best.pt

$ docker compose exec vision python3 -c "from ultralytics import YOLO; m=YOLO('/models/best.pt'); print(m.names)"
{0: 'bolt', 1: 'hammer', 2: 'monkeyspanner', 3: 'nail', 4: 'pliers', 5: 'screwdriver', 6: 'wrench'}
```

**sha256 64자 전부 일치**하고 **7 클래스가 위 「클래스 목록」 순서와
같습니다.** 교체 전 볼륨에는 `427567a671c3...`(5,374,277 bytes)가 있었습니다.

### `nail` 오인 — 라벨 문제가 아닙니다

[2026-09-04 09:22 기록](../inbox/주제/마스터PC-작업기록/2026-09-04_0922_nail-오인-원인규명.md)
에 원문이 있습니다. 요지만 옮깁니다.

- 학습셋 이미지 10장에서 **10/10 `nail` 정답**. `hammer`가 같이 있는 4장에서도
  `hammer` 0.97~0.98 과 `nail` 0.90~0.92 가 서로 안 바뀌고 나옵니다
- 라벨 박스를 눈으로 봐도 못에 정확히 맞고 서로 바뀌지 않았습니다
- `nail` 487개(12.9%)로 수도 부족하지 않습니다

**모델은 `nail`을 압니다. 학습 분포 밖에서만 못 찾습니다.** 데이터셋을 고칠
일이 아니므로 Roboflow 라벨 재점검은 불필요합니다.

남은 가설은 증강입니다 — `nail` 종횡비의 80.3%가 `hammer`의 10~90% 구간 안에
들고 `hammer`가 약 2.5배 큽니다(360x313 대 123x152). `scale 0.9` 축소 증강이
망치를 못 크기로 만들면 크기로도 갈리지 않습니다. **검증하지 않았습니다** —
재학습은 임재범 결정입니다.

**아래 두 칸은 볼륨 교체를 해야 채워집니다.** 2026-09-04 01:17 기준 볼륨의
`/models/best.pt`는 아직 구 가중치(`427567a671c3+pt`)입니다 — 마스터PC(클로드)가
`nail` 숫자 때문에 배선을 보류했습니다. 그래서 **지금 기동하면 노드가 적재를
거부합니다**(이 파일이 주장하는 sha256과 볼륨의 파일이 다릅니다). 의도한
fail-closed이고, 어느 모델로 갈지 정해지면 풀립니다.

**참인 검출을 본 적이 없습니다.** 19:15 확인은 `scene2` bag으로 했고 그 장면에는
7개 클래스 플라스틱 토이 공구가 하나도 없어서 45초 1,324개 메시지가 전부
`detections: []` 였습니다. 파이프라인이 도는 것과 박스가 맞는 것은 다른 주장입니다.
`min_confidence: 0.5`가 적절한지도 그때 봅니다 — **낮춰서 맞추지 않습니다.**

`depth_scale`은 `CameraInfo`에 없다. `0.001`을 추측으로 쓰지 않는다.

## 새 항목을 추가할 때

이 파일을 덮어쓰지 말고 「현재 항목」을 갱신하고 이전 값을 아래에 남깁니다.
골든 회귀가 깨졌을 때 "언제부터 다른 모델이었나"를 보는 자리입니다.

| 날짜 | `model_version` | 데이터셋 | 바뀐 이유 |
| --- | --- | --- | --- |
| 2026-09-03 | `427567a671c3+pt` | `p2b2_final` v1 | 최초 등록 |
| 2026-09-03 | `5a99f93d4e9a+pt` | `p2b2_add` v1 | 작은 물체 재학습. 직전 가중치가 물체 대각 410px 아래에서 무너졌다. `imgsz` 640 → 960 동반 |
| 2026-09-04 | `ba841bc0b9bd+pt` | `p2b2_add` v1 | R-1 1차 진단 런(M7). 축소 증강 `scale` 0.9 → 0.0, `multi_scale` 0.5 → 0.0. **`imgsz` 는 960 그대로** — letterbox 규약과 골든 무효 조건은 바뀌지 않는다. 데이터셋도 그대로다 |
| 2026-09-10 | `b0ae9cdda140+pt` | `data_0909` (원문 미확인) | 아키텍처 교체 `yolo26n` → **`yolo26m`**(2.4 M → 21.78 M). 마스터 PC 운영자가 Colab 에서 학습해 올린 체크포인트. **`imgsz` 960 → 640 동반** — 학습값이 640 이라 추론도 640 이고, **골든 8장은 무효라 다시 뽑았다.** 판정 근거는 위 `data_test_0907` 세 줄 |

`imgsz`가 바뀐 줄에서는 **골든이 무효입니다.** letterbox `gain`/`pad`가 달라져
같은 프레임이 모델에 다른 크기로 들어가기 때문입니다. 회귀가 깨졌을 때 이 표에서
`imgsz` 동반 변경이 있는 줄을 먼저 보십시오.
