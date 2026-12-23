# Golden fixture rules

이 폴더에는 합성 또는 비식별 소형 샘플과 기대 JSON만 둡니다.

- 원본 개인정보·고객 데이터·내부 경로 금지
- 샘플별 출처와 사용 권한 기록
- 입력 SHA-256, 라벨 스키마, 전처리 버전 기록
- 수정 시 기존 결과와 비교 가능한 변경 사유 기록
- 대용량 데이터셋은 Git 밖의 버전 관리 저장소를 사용하고 manifest만 커밋

실행 절차와 담당 배정은 [`docs/operations/phase1-5-runbook.md`](../../docs/operations/phase1-5-runbook.md)입니다.
아래는 그 런북이 만들어 내는 산출물의 **계약**입니다.

## 1. rosbag 최소 토픽 (v0.3.0 Gate 입력)

네임스페이스는 래퍼 버전에 따라 `/camera/camera` 또는 `/camera`입니다. 녹화 전
`ros2 topic list`로 실제 이름을 확인하고 이 목록만 고칩니다
([`web-ros.md`](../../docs/architecture/web-ros.md) §2-2).

| 토픽 | 타입 | 필수 |
| --- | --- | --- |
| `/camera/camera/color/image_raw` | `sensor_msgs/msg/Image` | 필수 |
| `/camera/camera/color/camera_info` | `sensor_msgs/msg/CameraInfo` | 필수 |
| `/camera/camera/aligned_depth_to_color/image_raw` | `sensor_msgs/msg/Image` (uint16, mm) | 필수 |
| `/camera/camera/aligned_depth_to_color/camera_info` | `sensor_msgs/msg/CameraInfo` | 필수 |
| `/tf_static` | `tf2_msgs/msg/TFMessage` | 권장 |
| 구 yolo-detection 검출 토픽 | (있으면) | 권장 — 파리티 대조 |

**aligned 는 선택이 아닙니다.** `config/camera/d435i.yaml`이 color `1280x720`,
depth `848x480`, `align_depth.enable: true`입니다. bbox는 컬러 프레임 정규화라
네이티브 `/camera/camera/depth/image_rect_raw`(848×480)에 씌우면 다른 픽셀을 읽고,
color `CameraInfo`와 곱하면 intrinsics까지 틀립니다. 네이티브만 녹음해 오면 Phase 2의
카메라 좌표 3D Gate를 오프라인에서 검증할 수 없습니다.

**QoS.** `--qos-profile-overrides-path`로 이미지 토픽을 `best_effort` + `keep_last`로
맞춰 녹화합니다([`config/bag_qos_override.yaml`](../../config/bag_qos_override.yaml)이
정본).

이 문서는 한때 "이미지 토픽은 BEST_EFFORT로 발행된다"고 적고 있었는데 **실기
D435i는 RELIABLE로 발행합니다**(2026-09-03 20:18 실측). 그래서 이 카메라에서는
`ros2 bag record` 기본 RELIABLE 구독이 그냥 매칭되고, 오버라이드 없이도 녹음이
됩니다. 그래도 오버라이드를 쓰는 이유는 래퍼·프로파일에 따라 BEST_EFFORT로
발행하는 구성이 있기 때문입니다. 그때는 오버라이드 없이 **조용히 0건**이
녹음됩니다. 값을 그대로 둘지는
[`project-brief.md`](../../docs/planning/project-brief.md) 「bag 재생 reliability」
결정 항목입니다.

`depth_scale`은 `CameraInfo`에 없습니다. 노드 파라미터나 메타에서 출처를 밝혀
기록하고 `0.001`을 추측으로 쓰지 않습니다.

**떠나기 전 확인** (되돌릴 수 없음): `ros2 bag info`로 필수 4개 토픽이 전부
`Count > 0`이어야 하고, color와 aligned_depth의 count가 비슷해야 합니다. 한쪽만 0이면
QoS 불일치이므로 그 자리에서 재녹화합니다. 절차는 런북 §B-1입니다.

bag은 `.gitignore`입니다. `config/camera/d435i.yaml`은 변경 금지입니다 — 바꾸면
hand-eye와 depth가 무효입니다.

### 수집한 bag

| bag | sha256 | 보관 위치 | 채집일 | 비고 |
| --- | --- | --- | --- | --- |
| `rokey_p2_phase15_20260902_1913` | `8d560dcb1dd42efa3c0a40213dc2665d6fcd2755261dc8e93f7a6b63d92c4213` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-02 | 9.7s, 1.3G. 필수 4토픽 각 292 |
| `rokey_p2_phase15_scene2_1914` | `7f9d289e20bbf7a54771f90b54e1ac78f0a6455f3a53a541cd1e884e7217e999` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-02 | 92.2s, 12G. 장면 다양성용. depth 2763 / color 2764 |
| `rokey_p2_phase15_tools_20260903_2018` | `5f8e5bb9fd79ab5961de1903a2b3f1af1fcad85babc58a2e310b11a0f382896e` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **A** 59.658s, 7.7G. 필수 4토픽 각 1789. 기준 촬영 — 60초 내내 정적입니다(t=0 vs t=48 평균차 3.9) |
| `rokey_p2_phase15_tools_A1_20260903_2025` | `917d0dc8452e94923ac6abf3af7ee34a00d15640eda33583ad5807cd8633c4f2` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **A** 19.641s, 2.6G. 필수 4토픽 각 589. 배치 1 |
| `rokey_p2_phase15_tools_A2_20260903_2027` | `ea5cb4b7b67dcae9dd945668e17e573c7ce1f849103fb997c5252e7d9dc6ab11` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **A** 19.668s, 2.6G. 필수 4토픽 각 590. 배치 2 |
| `rokey_p2_phase15_tools_A3_20260903_2030` | `781c85ceae1c454c7c72691d43b178648002ec779001106b6f9b5eb057083081` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **A** 19.630s, 2.6G. 필수 4토픽 각 589. 배치 3 |
| `rokey_p2_phase15_single_bolt1_2035` | `e3a998a2c87344f037933f83958cf5fd3240e6def163ca74b605b78ff1ee1618` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **B** 14.655s, 1.9G. 필수 4토픽 각 440. `bolt` 세로 |
| `rokey_p2_phase15_single_bolt2_2037` | `849704190e905cb962412784f986d1c3d423da8a6a29bb10d92e134ac2cb64a0` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **B** 14.677s, 1.9G. 필수 4토픽 각 440. `bolt` 가로 |
| `rokey_p2_phase15_single_nail1_2038` | `f0237287c80d32b934b7307341f518a9b4857984456504b3027e61a569864538` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **B** 14.672s, 1.9G. `nail` 세로. **color 439, 나머지 3토픽 440** — 종료 시점에 한 프레임 덜 들어온 것이고 QoS 불일치가 아닙니다(불일치면 0건입니다). 재녹화하지 않았습니다 |
| `rokey_p2_phase15_single_nail2_2040` | `7610c00fe1f3fdce86b9dc01db2a4464bff3449ff6a536cf499b46eff4cfa16f` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **B** 14.660s, 1.9G. 필수 4토픽 각 440. `nail` 대각 |
| `rokey_p2_phase15_single_hammer1_2042` | `6589109cbf47a5696566e8e753aabf26ae51d2a2ffd7da3855fe1bda30446c91` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **B** 14.654s, 1.9G. 필수 4토픽 각 440. `hammer` 머리 위 |
| `rokey_p2_phase15_single_hammer2_2044` | `9a9ac136e877a15f65c9606c385c0e4cc09b0f9eae0ffbd88a6554bfb8eee63b` | 교육장 마스터 PC `~/rokey_bags/` | 2026-09-03 | **B** 14.675s, 1.9G. 필수 4토픽 각 440. `hammer` 머리 아래 |

2026-09-03 채집분은 **성격이 둘로 갈립니다.** 비고의 **A**/**B** 가 그것입니다.

- **A — 7개 클래스 동시, 교육장 작업대 시야** (4개). 골든 후보입니다. 배포
  환경과 같은 화각이라 회귀 기준선을 여기서 뽑습니다. 작업대 물체는 **플라스틱
  토이 공구**이고 `hammer` 같은 이름은 학습 `names` 계약입니다.
- **B — 단일 도구 근접** (6개). 재학습·진단용입니다. 학습셋이 "한 장에 도구
  하나"라 그 분포에 맞춰 찍은 것이고, 작업 시야가 아니라 골든으로 쓰지 않습니다.

전부 `--qos-profile-overrides-path`로 [`config/bag_qos_override.yaml`](../../config/bag_qos_override.yaml)을
걸어 녹화했고, bag 안에서 필수 4토픽 Count 가 동일합니다(`single_nail1` 만 예외 —
비고 참조). 채집 원문은
`inbox/주제/마스터PC-작업기록/2026-09-03_2049_도구-bag-채집과-크기-임계-규명.md`
입니다.

> 그 기록은 제목과 판정에 "9개"라고 적었는데 **sha256·Duration 이 붙은 bag 은
> 10개**입니다(§4 의 4개 + §5 의 6개). 기준 60초 촬영을 따로 센 것으로 보입니다.
> 여기에는 신원이 확인된 10개를 전부 적습니다.

위 표의 bag 은 전부 `mcap`, ROS Jazzy, `align_depth.enable: true`로 뜬
`realsense2_camera` v4.58.1(LibRealSense v2.58.1)에서 채집했습니다. 프로파일은
`config/camera/d435i.yaml`과 같은 color `1280x720x30` / depth `848x480x30`입니다.
`/camera/camera/extrinsics/depth_to_color`
(`realsense2_camera_msgs/msg/Extrinsics`)도 각 1건 포함돼 있습니다 — transient_local이라
1건이 정상입니다.

채집 당시 `camera` compose 서비스는 쓰지 못했습니다. 그때는
`/dev/video-rs-color`·`/dev/video-rs-depth` udev 규칙이 저장소에 없어
호스트에서 `rs_launch.py`를 직접 띄웠습니다. 규칙은 이제
`config/udev/99-rokey-realsense.rules` 이고 `scripts/host-setup.sh` 가 설치합니다.
호스트 확인은 `ls -l /dev/video-rs-*` 이고, 안 맞으면 `udevadm info -a -n /dev/videoN` 으로
`ATTR{name}` 을 읽습니다. 실기 확인은 월요일 M11(마스터PC(클로드)).

## 2. 골든 검출 JSON 스키마

`Detection.msg`와 1:1입니다 ([`rfc/0001`](../../docs/rfc/0001-yolo26-vision-engine.md) §4-1).
대표 프레임 5–10장을 이 폴더에 커밋합니다. **원본 이미지는 커밋하지 않습니다.**

```json
{
  "frame_id": "<bag 내 식별자>",
  "stamp": {"sec": 0, "nanosec": 0},
  "image_size": {"width": 1280, "height": 720},
  "source_model": "yolo26m",
  "model_version": "<가중치 sha256 앞 12자>+<export 형식>",
  "detections": [
    {
      "detection_id": "1756800000.123456789:0",
      "label": "hammer",
      "confidence": 0.91,
      "x": 0.312,
      "y": 0.455,
      "width": 0.104,
      "height": 0.207,
      "has_position": true,
      "position": {"x": 0.021, "y": -0.004, "z": 0.412}
    }
  ]
}
```

| 필드 | 계약 |
| --- | --- |
| `stamp` | 컬러 이미지 stamp를 그대로 복사. 추론 시각이 아님 |
| `image_size` | 정규화 분모. **원본 컬러 프레임**이지 letterbox된 `imgsz`가 아님 |
| `detection_id` | 배열 안에서 유일, 길이 ≤ 128, 빈 값 금지. 중복·공백이면 그 프레임은 골든으로 쓰지 않음 |
| `label` | 모델 `names[class_id]` 결과 문자열. allowlist 순서를 class_id로 쓰지 않음. `hammer` 같은 값은 학습 계약이며 교육장 물체는 플라스틱 토이 공구다 |
| `x, y, width, height` | top-left 정규화 `[0,1]`, `width/height > 0` |
| `has_position` | `false`면 `position`은 비교 대상이 아님. `0,0,0`을 채우지 않음 |
| `position` | 카메라 광학 프레임, meter. `has_position=false`면 **키를 생략**한다 — `null`을 넣지 않는다. `Detection.msg`의 `geometry_msgs/Point`에는 null이 없어서 `null`은 메시지로 되돌아가지 못한다 |

### 커밋된 골든 (현재)

| 항목 | 값 |
| --- | --- |
| `model_version` | **`b0ae9cdda140+pt`** |
| `source_model` | `yolo26m` |
| 출처 bag | `rokey_p2_phase15_tools_A1_20260903_2025` (A 촬영, 배치 1) |
| 장수 · 검출 | **8장 · 40건**, 빈 프레임 0 |
| 채집 인자 | `--skip 30`, `--max-frames 0`, `--expect-model-version b0ae9cdda140+pt` |
| 선정 | **직전 골든과 같은 stamp 8개**. 프레임을 옮기지 않았으므로 직전 판(`ba841bc0b9bd+pt`, 8장·32건)과의 차이는 모델뿐이다 |
| `imgsz` | **640** — `ba841bc0b9bd+pt` 는 960 이었다. **letterbox 기하가 달라 옛 골든은 이 크기에서 무효다**(`models/MANIFEST.md` 「새 항목을 추가할 때」) |

**`model_version` 이 `models/MANIFEST.md` 와 다르면 CI 가 막습니다**
(`tests/ci/test_model_manifest.py::test_committed_golden_was_made_by_the_model_the_manifest_declares`).
모델을 바꾸면 골든도 같은 커밋에서 다시 뽑아야 합니다 — 옛 골든과 새 모델의
비교는 회귀가 아니라 무의미한 비교입니다.

**골든은 A1 한 bag 에서만 뽑습니다.** 비교기가 골든 쪽을 순회하므로, 골든에
A2·A3 프레임이 섞이면 회귀 재생도 그 bag 들을 같이 돌려야 하고 그러지 않으면
`누락` 으로 실패합니다.

## 3. 비교기 판정 기준

[`roadmap.md`](../../docs/planning/roadmap.md) Phase 2 Gate와 같습니다.

1. **라벨 집합 일치** — `set(golden.labels) == set(actual.labels)`. allowlist 밖 박스는
   이미 drop되어 있어야 합니다.
2. **같은 라벨끼리 매칭 후 `IoU >= 0.95`** — 매칭은 헝가리안 또는 그리디.
3. **`|Δconfidence| <= 0.02`**
4. **3D (선택)** — 골든에서 `has_position == true`인 샘플만. 오차 한도는 골든 채집
   시점에 이 파일에 명시합니다.

비교하지 않는 것: `stamp`와 `detection_id` (bag 재생마다 달라짐).

Phase 2 판정 ①은 디렉터리 비교다. **골든 쪽을 기준으로 순회한다.** 실측
디렉터리를 돌면 골든에만 있는 프레임이 순회 대상이 아니라 누락이 안 보인다.

```bash
python scripts/compare_detections.py <골든디렉터리> <실측디렉터리>
```

짝은 파일명이다 (`replay_{sec}_{nsec}.json`, `dump_golden.py`가 stamp로 짓는
이름). 골든에 있고 실측에 없는 프레임은 회귀(exit 1)다. 실측에만 있는 프레임은
보고하고 통과를 막지 않는다 — 골든은 대표 5–10장이라 실측 dump가 더 많은
stamp를 가질 수 있다.

실측 재생은 `replay_bag.py --max-frames 0` 으로 돌린다(bag 끝까지). 골든은
대표 5–10장이고 비교기가 골든 쪽을 순회하므로, 실측 창이 더 넓어야 짝이
빠지지 않는다. 둘 다 기본값 10으로 끊으면 discovery 경합으로 시작 stamp 가
실행마다 달라져, 회귀가 아닌데 `프레임 파일이 없습니다` 가 난다.

골든은 bag 맨 앞 프레임에서 뽑지 않는다. 이미지 토픽이 BEST_EFFORT +
VOLATILE 이라 `rosbag2_player` 가 `detection_node` 를 발견하기 전에 발행된
프레임은 사라지고, 그 창은 실행마다 다르다. 앞을 빼 두면 실측의 시작이
조금 늦어도 골든 stamp 가 실측 창 안에 남는다.

**노드 기동 뒤 첫 재생은 버린다 — 채집도 회귀도.** 앞 문단이 *한 재생 안에서*
어디를 쓰느냐라면, 이것은 *몇 번째 재생을* 쓰느냐다. 2026-09-04 관측에서 첫
재생만 프레임을 잃었고 손실량은 일정하지 않았다. 절차와 근거는
[`phase2-gate.md` §①](../../docs/operations/phase2-gate.md) 「노드 기동 뒤 첫
재생은 버립니다」에 있다 — 여기 복제하지 않는다.

파일 두 개를 넘기는 사용법은 그대로다. 없는 파일 경로는 입력 계약 위반
(exit 2)이다. 오타를 회귀로 읽으면 채집 당일에 모델을 의심하게 된다.
파일 하나의 `detections: []` 는 그 프레임의 주장이고 통과할 수 있다.
디렉터리의 골든 프레임이 **전부** `[]` 이면 exit 2 다 — `dump_golden` 이
그런 골든을 쓰지 않는 것과 같은 이유이고, 공백 exit 0 은 판정 ①을
통과로 읽힌다.

| exit | 의미 |
| --- | --- |
| 0 | 골든 프레임이 전부 통과 |
| 1 | 회귀 (IoU·라벨·디렉터리 모드에서 골든 프레임 누락) |
| 2 | 입력 계약 위반 (스키마, `detection_id` 중복·공백, 경로가 없거나 파일/디렉터리 혼용, 파일 단위에서 actual 없음, 빈 골든 디렉터리, 골든 프레임에 검출이 하나도 없음) |

마지막 줄 요약: `비교 N 통과 N 회귀 N 누락 N` (실측에만 있는 파일이 있으면 `실측만 N`).

임계값 완화는 별도 PR과 근거가 필요합니다
([`evaluation.md`](../../docs/policy/evaluation.md)).

## 4. hand-eye YAML

`config/calibration/`에 커밋합니다. 변환은
[`scripts/handeye_npy_to_yaml.py`](../../scripts/handeye_npy_to_yaml.py)가 하며,
캘리브레이션을 계산하지 않고 형식 변환과 검사만 합니다 — 4×4, 마지막 행 `[0,0,0,1]`,
회전 블록 직교, `det(R)=1`. 원시 `.npy`는 커밋하지 않고 sha256과 보관 위치만 남깁니다.

## 5. 그랩 기하 — bag 한 프레임 (오프라인)

합성 2D 실루엣 테스트(`tests/test_grasp_geometry.py`)는 카메라를 모릅니다.
실측 aligned depth 로 `propose_grasps` 를 두드릴 때는 마스터 PC 의 bag 을
**재생하지 않고** 읽습니다. DDS 그래프(도메인 60)에 붙지 않습니다.

기본으로 전체 프레임 sequential RANSAC 이 수평 지지면 하나를 고르고,
bbox ROI 에서 평면 위 **τ(5 mm)보다 솟은 픽셀을 씨**로 삼아 **keep(2 mm)
이상**인 얇은 연결만 남긴 뒤 `propose_grasps` 를 부릅니다. 픽셀마다
`|d|≤5 mm` 로 지우면 스패너 손잡이처럼 테이블에 붙은 얇은 물체가
잘립니다. 전처리는 [`table_remove.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/table_remove.py)
이고 [`geometry.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py)
는 그대로입니다. 이 하네스에서 겹치는 지지면이 없으면 `[]` 입니다. 끄려면
`--no-table-remove`. 복셀만 바꿔 보려면 `--voxel-m 0.003` (기본 0.005).
`geometry.py` 파일은 안 바뀌고 그 프로세스만 리프를 바꿉니다.

```bash
# ROS Jazzy sourced. venv 가 아니라 rosbag2_py 가 있는 python3.
# A1 골든 8장 × 라벨 4개. bag 은 한 번만 읽는다. DDS 불필요.
python3 scripts/grasp_from_bag.py \
  --bag ~/rokey_bags/rokey_p2_phase15_tools_A1_20260903_2025 \
  --golden tests/fixtures/golden \
  --depth-scale 0.001 \
  --out /tmp/grasp-a1-all
```

한 프레임·한 라벨만 보려면 `--golden` 에 JSON 파일을, `--label hammer` 를 붙입니다.

`--out` 은 디렉터리 경로가 필요합니다. `--out --bag` 처럼 값 없이 치면 다음 인자를 경로로 먹습니다. PNG 는 골든 stem 폴더 아래 네 장입니다. **color 만 전체 프레임**이고, depth·세그먼트·피스는 검출 bbox ROI 입니다.

| 파일 | 내용 |
| --- | --- |
| `*-color.png` | 전체 color 프레임 + bbox + 상위 8 그랩 |
| `*-depth.png` | ROI depth (가까운 쪽을 밝게) + 같은 그랩 |
| `*-segments.png` | ROI. region-grow occupancy. 가까울수록 진하게 — 옆면도 남긴다 |
| `*-pieces.png` | ROI. 그랩이 쓰는 top-down 볼록 조각 + 그랩 |

PNG 는 git 에 넣지 않습니다. 원본 카메라 프레임입니다.

- 골든 JSON 의 `stamp` 와 depth·color `CameraInfo` 의 `header.stamp` 가 **같아야**
  합니다. 가장 가까운 프레임으로 대체하지 않습니다 (`detection_node` 캐시와 동일).
- 터미널 `table=` 이 책상 제거 결과다. 하네스에서 `table=none` 은 지지면이
  없어 후보를 만들지 않은 것이다. 실기 `GetGraspCandidates` 는 같은 토큰을
  `trace` 에 남기고, 원본 depth 로 `plan` 한다. `faces=` / `split=` 은 그
  다음 region-grow 면이다. `split=no` 는 테이블과 사물을 다른 면으로 안
  가른 것이다. PNG 의 밝기는 높이지, 라벨이 아니다.
  `width_m ≈ bbox short` 이면 손잡이가 아니라 ROI 상자를 집은 것이다.
- `--depth-scale` 은 필수입니다. CameraInfo 에 없고, 스크립트가 0.001 을
  기본값으로 넣지 않습니다. 채택 값은 vision `default.yaml` 의 구운 값입니다.
- bbox 는 골든 검출이고, 깊이 픽셀은 bag 입니다. 원본 bag·depth 덤프는 git 에
  넣지 않습니다.
- [`scripts/grasp_from_bag.py`](../../scripts/grasp_from_bag.py) 는
  [`detection_node`](../../ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py) 의
  `GetGraspCandidates` 가 아닙니다. bag 을 읽고 PNG 를 남길 뿐, 토픽을 발행하지
  않습니다.

### 실기 `GetGraspCandidates` 테이블 제거

씨·keep 테이블 제거는
[`table_remove.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/table_remove.py)
공유 모듈입니다. 하네스와
[`detection_node.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/detection_node.py)
`_on_get_grasp_candidates` 가 같이 import 합니다.
[`geometry.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/geometry.py) 의
`propose_grasps` 에는 없습니다. `geometry.py` 가 하는 조각 합치기
(`_merge_axial_pieces`) 는 이미 남은 점구름을 볼록 조각으로 나눌 때의 끝 토막
처리이고, 테이블에 붙어 depth 가 0 으로 지워진 손잡이는 거기까지 오지 않습니다.

넣을 위치는 stamp 가 맞은 뒤, `region_for` / `plan` 앞입니다.

1. **`header.stamp` 당 한 번** 전체 depth 로 수평 지지면을 찾는다
   (`sequential_support_planes`). bbox 안에서만 맞추면 스패너처럼 얇은 물체를
   책상으로 오인하기 쉽습니다.
2. **요청된 bbox 안에서만** τ(5 mm) 위 픽셀을 씨로, keep(2 mm)~τ 는 씨에
   4-연결일 때만 남긴다 (`subtract_support_from_roi`).
3. 그 depth 로 `propose_grasps` 를 부른다.

| 항목 | 채택 |
| --- | --- |
| `GetGraspCandidates` 에서 테이블 제거 | **필수.** 게이트 통과 뒤, `region_for` 앞 |
| 겹치는 지지면이 없을 때 | 실기는 **원본 depth 로 진행** (`trace` 에 `table=none`). 하네스는 계속 fail-closed `[]` |
| 전처리 코드 위치 | [`table_remove.py`](../../ros2/rokey_p2_vision/rokey_p2_vision/grasp/table_remove.py). `geometry.py` 에 넣지 않음 |
| 평면 추정 범위 | 전체 프레임 |
| 평면 캐시 | `header.stamp` 당 1회. 같은 캡처의 다른 라벨은 평면을 재사용 |
| τ / keep | 시험값 5 mm / 2 mm. 밀리미터는 잠긴 규격이 아님 |

> **결정: 임재범 전결(2026-09-08).** 위 「채택」이 그 결정이고, 앞서 이 절에 있던
> 합의 대기 표기는 이 결정으로 닫혔습니다. **「겹치는 지지면이 없을 때」는
> 실기가 원본 depth 로 진행하고 하네스는 `[]` 로 닫습니다** — 두 쪽이 다르다는 것이
> 채택된 내용이며, 그 전 회차의 권고(양쪽 다 `[]`)와는 다릅니다.

`detection_node` 는 YOLO 와 그랩이 같은 스레드라, 매 서비스마다 전체 RANSAC 을
다시 하면 검출이 더 밀립니다. 그래서 평면만 stamp 로 캐시합니다.

## 6. 작성 경계

| 산출물 | 담당 |
| --- | --- |
| 비교기 시그니처 + 합성 픽스처 계약 테스트 | Cursor Grok |
| 허용오차 의미론·매칭 정책·지각 판단 | 비전 오너 |
| bag·골든 JSON·hand-eye YAML 실측 채집 | [`phase1-5-runbook.md`](../../docs/operations/phase1-5-runbook.md) |
| bag 한 프레임 → `propose_grasps` 오프라인 스크립트 | 한현준 (트랙 B). 실측 실행은 마스터 PC |

비교기 착수는 RFC 0001의 토픽·QoS 확정 뒤입니다 — 픽스처 모양이 그 매핑에 의존합니다.
합성 픽스처가 실측 골든을 대체하지 않습니다.
