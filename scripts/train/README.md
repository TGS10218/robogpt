# 도구 YOLO 재학습

2026-09-03 실기 채집으로 밝혀진 문제를 고치기 위한 재학습 절차입니다.
근거 기록: [`2026-09-03_2049`](../../inbox/주제/마스터PC-작업기록/2026-09-03_2049_도구-bag-채집과-크기-임계-규명.md)

## 문제

기존 가중치 `427567a671c3+pt` 는 자기 test 셋에서 mAP50-95 **0.99** 지만
교육장 작업대 시야(플라스틱 토이 공구)에서는 배치에 따라 **0~6개**만
잡습니다. 도메인 시프트가 아니라 **물체 크기**가 원인입니다.

| 물체 크기(bbox 대각) | 결과 |
| --- | --- |
| 586px | `hammer` 0.984 |
| 410px | `hammer` 0.395 |
| 그 아래 | 전부 오검출 |

학습셋 1,512장이 전부 "한 장에 도구 하나, 크게"라 작은 물체를 본 적이
없습니다. 교육장 작업대 시야에서 플라스틱 토이 공구는 150~350px 입니다.
클래스 문자열(`hammer` 등)은 학습 `names` 계약이며 철제 공구라는 뜻이
아닙니다.

## 준비

`~/corecode/yolo_train` 이 컨테이너의 `/yolo_train` 으로 마운트돼야 합니다.

```
/yolo_train/
  dataset_modified/     기존 Roboflow p2b2_final v1 (train 1512 / valid 144)
  wide_val/             실기 D435i 교육장 작업대 시야 4장 (플라스틱 토이 공구)  ← 라벨 필요
    images/  A1~A4 .png
    labels/  A1~A4 .txt   (비어 있음 — 사람이 채운다)
  data_tools_wide.yaml
  Fruits/weights/yolo26n.pt
```

### 라벨링 — 28박스

각 A 촬영이 **완전히 정적**이라 배치당 한 프레임만 라벨링하면 그 bag 전체를
대표합니다. 4장 × 7박스 = **28박스**입니다.

- 형식: YOLO txt (`class_id cx cy w h`, 0~1 정규화)
- class_id 순서는 `models/MANIFEST.md` 와 동일:
  `0 bolt, 1 hammer, 2 monkeyspanner, 3 nail, 4 pliers, 5 screwdriver, 6 wrench`
  (교육장 물체는 플라스틱 토이 공구. 클래스 이름은 바꾸지 않습니다)
- **박스는 공구 실루엣에 맞게. 그림자는 제외합니다** — 조명이 바뀌면
  그림자가 달라져 비교가 흔들립니다
- 헷갈리는 쌍: `bolt`(나사산 있음) ↔ `nail`(매끈),
  `wrench`(링 두 개 고정) ↔ `monkeyspanner`(턱 조절식)

## 실행

```bash
python3 scripts/train/train_tools_yolo.py --data /yolo_train/data_tools_wide.yaml \
    --git-sha "$(git rev-parse --short HEAD)"
```

`--git-sha` 를 빠뜨리면 스크립트가 **시작하지 않습니다.** 컨테이너에는
저장소의 `.git` 이 없어 `git rev-parse` 가 실패하고, 그대로 넘어가면
`identity.json` 의 `git_sha` 가 비어 나온 가중치가 어느 구성으로 만들어졌는지
되짚을 수 없습니다(2026-09-03 `tools_yolo26n_merged` 가 그렇게 `"unknown"` 을
남겼습니다). `docker run -e ROKEY_GIT_SHA=...` 로 넘겨도 됩니다.

기존 run 과 달라지는 설정은 스크립트 docstring 에 이유와 함께 적혀 있습니다
(`scale` 0.5→0.9, `close_mosaic` 10→0, `multi_scale` 0→0.5, `degrees` 0→15).
`--scale`(기본 0.9)과 `--multi-scale`(기본 0.5)로 덮어쓸 수 있습니다. 기본값은 지금과 같습니다.
R-1 1차 진단 런(M7)은 `--scale 0.0 --multi-scale 0.0` 입니다. 다른 증강 값은 바꾸지 않습니다.

**증강을 켜는 것만으로는 부족합니다.** 이전 run 도 `mosaic=1.0`,
`scale=0.5` 였습니다. 축소 폭과 mosaic 유지 구간이 핵심입니다.

## 끝나고

스크립트가 `identity.json` 을 남깁니다.

1. `models/MANIFEST.md` 의 `model_version` 갱신
2. `ros2/rokey_p2_bringup/config/default.yaml` 의 `model_version` 도 같이
   (`tests/ci/test_model_manifest.py` 가 둘을 맞춥니다)
3. 가중치를 `models` 볼륨에 넣고 **컨테이너 안에서** sha256 재확인
4. 골든 재생성 — `model_version` 이 바뀌면 기존 골든은 무효입니다

## 판정 기준

`bolt` 로 잡으십시오. 7개 중 가장 작아 가장 먼저 무너집니다.
근접 촬영에서조차 0.264 였습니다. **`bolt` 가 넘으면 나머지는 따라옵니다.**
