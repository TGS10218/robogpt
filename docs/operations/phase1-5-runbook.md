# Phase 1.5 현장 런북 — 교육장

> 계약은 [`tests/fixtures/README.md`](../../tests/fixtures/README.md)와
> [`roadmap.md`](../planning/roadmap.md) Phase 1.5가 소유합니다. 충돌하면 그쪽이 이깁니다.
>
> 이 단계 산출물이 없으면 Phase 2가 멈춥니다. 그중 hand-eye는 **유실 시 물리
> 재캘리브레이션뿐**입니다.
>
> 교육장 접근은 주중 상시이므로 하루에 몰아칠 필요는 없습니다. 제약은 방문 횟수가
> 아니라 **로봇 점유 창**입니다 ([`roadmap.md`](../planning/roadmap.md) Phase 1.5).
> 예외는 §D의 레거시 freeze — 기한이 "누가 그 컨테이너를 만지기 전"입니다.

## 0. 순서와 담당

네 항목 중 **A(hand-eye)만 로봇이 필요**하고 나머지는 카메라만으로 됩니다. 로봇은
공유 자원이라 점유 창이 먼저 닫힙니다. **A를 먼저** 끝내고 B–D를 돌립니다.

| # | 항목 | 담당 | 로봇 | 카메라 | 되돌리기 |
| --- | --- | --- | --- | --- | --- |
| A | hand-eye 채집 → YAML | **한현준** | 필요 | 필요 | **불가** |
| B | rosbag 녹화 | 카메라 담당 | 불필요 | 필요 | 불가 |
| C | 골든 검출 JSON | 비전 담당 | 불필요 | 필요 | 불가 |
| D | 레거시 freeze | 누구든 | 불필요 | 불필요 | 어려움 |

오프라인·실기 연결이 필요한 작업은 한현준에게 갑니다. PC에서 되는 일(비교기, 조회
토큰, 문서)은 방문 중에 하지 않습니다.

먼저 토픽 실명을 확인하고 아래 전부에 그대로 씁니다. 래퍼 버전에 따라 `/camera`일 수
있습니다.

```bash
ros2 topic list | grep -E 'color|depth|camera_info'
```

## A. hand-eye — 한현준, 로봇 점유 창 최우선

캘리브레이션 자체는 교육 자료 절차(`docs/reference/DAY1-corecode/Calibration_Tutorial/`)를
따릅니다. 산출물은 4×4 동차행렬 `T_gripper2camera.npy`입니다.

변환 스크립트는 계산하지 않고 **저장소 계약 형식으로 옮기기만** 합니다. 4×4 여부,
마지막 행 `[0,0,0,1]`, 회전 블록 직교성, `det(R)=1`을 검사해서 수렴 실패한 행렬을
거릅니다.

```bash
# vision 컨테이너 안 (numpy 필요)
cd /path/to/ROKEY_P2_B2

python3 scripts/handeye_npy_to_yaml.py T_gripper2camera.npy \
    --mount eye-in-hand \
    --samples 20 \
    --translation-units millimeter \
    --residual-mm 0.8 \
    --out config/calibration/handeye_gripper2camera.yaml
```

출력에서 `det(R) = 1.000000000`을 확인합니다. 검사에 걸리면 **exit 2**로 멈추고 YAML을
쓰지 않습니다 — 행렬이 나쁜 것이므로 다음 로봇 점유 창에서 다시 채집합니다.

`--translation-units`는 필수이고 기본값이 없습니다. 평행이동 크기가 라벨과 어긋나면
(미터라면서 10m를 넘거나, 밀리미터라면서 1mm에 못 미치면) 같은 exit 2로 멈춥니다.
회전은 `det(R)`로 검사하면서 단위만 사람이 적는 대로 믿으면, 라벨 하나가 틀렸을 때
좌표가 1000배 어긋난 채로 조용히 흘러갑니다.

`--residual-mm`은 선택입니다. 채집 시 잔차를 기록하지 못했으면 **생략**하세요 —
`residual_mm: unrecorded`로 남습니다. **추측값을 넣지 마세요.** 빈 값이나 0은 나중에
실측치로 오해됩니다.

그다음 YAML의 `source_npy_location: TODO`를 레포 밖 보관 위치로 채우고 커밋합니다.

```bash
# 원시 npy는 커밋하지 않는다 — sha256 은 YAML 안에 이미 있다
git add config/calibration/handeye_gripper2camera.yaml
git commit -m "feat: Phase 1.5 hand-eye 실측 결과 (메타 포함 YAML)"
```

**금지**: 원시 `.npy` 커밋, 내부 IP·로봇 좌표 커밋, 실측 파일을 더미 행렬로 덮기,
`config/camera/d435i.yaml` 변경(방금 딴 hand-eye가 그 자리에서 무효가 됩니다).

## B. rosbag 녹화

이미지 토픽 발행 QoS는 카메라·래퍼에 따라 다릅니다. 2026-09-03 실기 D435i
실측(`config/camera/d435i.yaml` 그대로)은 **RELIABLE**입니다.

```console
$ ros2 topic info -v /camera/camera/color/image_raw
Node name: camera
Endpoint type: PUBLISHER
  Reliability: RELIABLE
  History (Depth): KEEP_LAST (1)
  Durability: VOLATILE
```

근거: [`2026-09-03_2049`](../../inbox/주제/마스터PC-작업기록/2026-09-03_2049_도구-bag-채집과-크기-임계-규명.md).
이 발행자면 `ros2 bag record` 기본 RELIABLE 구독은 오버라이드 없이도 매칭됩니다.
**오버라이드가 불필요하다는 뜻이 아닙니다.** BEST_EFFORT로 발행하는 구성에서는
매칭 실패 시 **조용히 0건**이 녹음됩니다. 이 카메라에서 오버라이드를 켜 둔
녹화는 RELIABLE 제공 ≥ BEST_EFFORT 요청이라 유효합니다. 정본은 오버라이드를
그대로 겁니다.

오버라이드 파일은 저장소에 있습니다. **여기서 새로 만들지 마세요** — 홈
디렉토리에 사본이 흩어져 값이 갈라진 적이 있습니다(2026-09-03).

```bash
# 정본: config/bag_qos_override.yaml (녹화·재생 공용)
QOS=~/ROKEY_P2_B2/config/bag_qos_override.yaml
```

```bash
ros2 bag record \
    --qos-profile-overrides-path "$QOS" \
    -o rokey_p2_phase15_$(date +%Y%m%d_%H%M) \
    /camera/camera/color/image_raw \
    /camera/camera/color/camera_info \
    /camera/camera/aligned_depth_to_color/image_raw \
    /camera/camera/aligned_depth_to_color/camera_info \
    /tf_static
```

대표 장면을 30–60초 담고 `Ctrl+C`로 끝냅니다.

**aligned 는 선택이 아닙니다.** color `1280x720` / depth `848x480` /
`align_depth.enable: true`이므로, 네이티브 `depth/image_rect_raw`만 녹음해 오면 컬러
bbox와 격자가 달라 Phase 2의 3D Gate를 오프라인 검증할 수 없습니다.

## B-1. 녹화 직후 검증 — 카메라가 떠 있는 동안에 하세요

```bash
ros2 bag info rokey_p2_phase15_*
```

| 확인 | 통과 조건 |
| --- | --- |
| 필수 4개 토픽이 목록에 있는가 | color image / color camera_info / aligned_depth image / aligned_depth camera_info |
| 각 `Count` | **전부 > 0**. 하나라도 0이면 QoS 불일치 → 오버라이드 고쳐 재녹화 |
| color vs aligned_depth Count | 비슷해야 함. 한쪽만 급감하면 정렬 스트림 미발행 |
| `Duration` | 의도한 길이와 일치 |

재생까지 확인하면 더 안전합니다.

```bash
ros2 bag play rokey_p2_phase15_* --loop &
ros2 topic hz /camera/camera/aligned_depth_to_color/image_raw
```

bag은 `.gitignore`입니다. sha256과 보관 위치를 `tests/fixtures/README.md`의 표에 적습니다.

```bash
sha256sum rokey_p2_phase15_*/*.mcap
```

## C. 골든 검출 JSON 5–10장

스키마와 판정 기준은 [`tests/fixtures/README.md`](../../tests/fixtures/README.md) §2–3입니다.
`Detection.msg`와 1:1이고 **원본 이미지는 커밋하지 않습니다.**

구 yolo-detection이 돌고 있으면 그 출력을 그대로 받습니다.

```bash
# 검출 토픽 실명 확인 후
ros2 topic echo --once <검출_토픽> > /tmp/golden_raw_01.txt
```

`SrvDepthPosition` 계열 서비스가 있으면 같은 프레임의 응답도 함께 받습니다.

```bash
ros2 service list | grep -i depth
ros2 service call <서비스명> <타입> "{...}"
```

받은 값을 §2 스키마로 옮겨 `tests/fixtures/golden_<장면>_01.json`으로 저장합니다.
bbox는 **원본 컬러 프레임 정규화**입니다 — letterbox된 640 좌표를 넣지 않습니다.
`has_position=false`면 `position`을 `0,0,0`으로 채우지 않습니다.

```bash
git add tests/fixtures/golden_*.json
git commit -m "feat: Phase 1.5 골든 검출 JSON (대표 프레임 N장)"
```

## D. 레거시 freeze

```bash
docker inspect <legacy_container> > /tmp/legacy_inspect.json
docker diff <legacy_container>   > /tmp/legacy_diff.txt
docker exec <legacy_container> pip freeze  > docker/vision.lock.txt
docker exec <legacy_container> dpkg -l     > /tmp/legacy_dpkg.txt
```

`docker/vision.lock.txt`만 커밋합니다 — Phase 2의 `vision.Dockerfile` pin 대조에 씁니다.
나머지는 마운트 밖 변경분 회수 근거로 보관합니다.

**아직 `docker rm` 하지 않습니다.** 레거시 폐기는 Phase 4b이고 아카이브
(`docker commit` + `docker save` + sha256)가 먼저입니다.

## 5. Gate 와 태그

Phase 1.5 Gate는 "bag 재생으로 토픽이 재현되고, **골든 JSON·캘리브레이션 YAML이 레포에
커밋됨**"입니다.

**A(hand-eye)가 없으면 `v0.3.0` 태그를 찍지 않습니다.** bag과 골든만 확보한 상태는 Gate
미통과이고, 태그는 되돌리지 않는 표식입니다(`roadmap.md` 릴리즈 규칙). 로봇 점유가 막혀
A만 남았다면 그것만 위한 짧은 2차 방문이 답이지 태그 완화가 아닙니다.

## 6. 현장에서 하지 않는 것

- 조회 토큰 전환(`GET /api/runtime`·`GET /api/robot`) — PC 작업, v0.2.1
- 골든 비교기 구현 — PC 작업, RFC 0001 토픽·QoS 확정 뒤
- 로봇 쓰기 어댑터·`main_ros` 실배선 — Phase 3 / v0.5.0 (ADR 0003은 승인됐지만 구현은 Phase 3)
- `compose down -v` — 승인 이력이 지워집니다
- `config/camera/d435i.yaml` 실값 변경 — hand-eye·depth 무효
