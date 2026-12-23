# 2026-09-03 마스터 PC 상태 — 대화형 작업 인수

> 장비 사양은 [`lab-master-pc.md`](../master-pc-spec.md)에 있습니다.
> 이 문서는 **커밋에 남지 않는 대화형 작업의 결과**만 적습니다.
> 커밋·PR로 이미 추적되는 내용은 중복해서 넣지 않습니다.

기록 시각: 2026-09-03 15:40 KST — **16:05 갱신**(판정 ② 결과, `model_version` 확정, 브랜치 백업).
**19:20 갱신**: 판정 ② 브라우저 육안 확인 완료(종결), 가중치 배선과 런타임 QoS 통과.

> **이 문서는 19:20 시점의 스냅샷입니다.** 그 뒤 21:50에 재학습이 돌아
> `model_version`이 `427567a671c3+pt` → `5a99f93d4e9a+pt`, `imgsz`가 640 → 960
> 으로 바뀌었습니다. 아래 §0·§1의 모델 값은 **그때의 측정 기록**이지 현재
> 값이 아닙니다. 현재 값은 [`models/MANIFEST.md`](../../../models/MANIFEST.md)에
> 있습니다.

> **낡았습니다 — 현황은 [`master-pc-status.md`](../master-pc-status.md)
> 입니다.** 아래 `model_version` 서술(`427567a671c3+pt`·`5a99f93d4e9a+pt`)은
> 09-03 시점의 사실이고, 현재 값은 `ba841bc0b9bd+pt` 입니다.
>
> **이 문서는 2026-09-03 의 경위 기록입니다.** 이 기계에서 *무엇을 어떻게
> 하는가* 는 [`master-pc-runbook.md`](../master-pc-runbook.md) 로 옮겼습니다 —
> 작업기록 23건에서 되풀이되는 절차와 함정만 뽑은 문서입니다.

## 0. 요약

| 항목 | 상태 | git에 있나 |
| --- | --- | --- |
| YOLO 도구 7클래스 학습 | **완료** | ❌ 가중치는 이 PC에만 (manifest만 아래) |
| `model_version` 확정 | `427567a671c3+pt` | ✅ 아래 §1 |
| Phase 2 판정 ② (브라우저 MJPEG) | **종결** — 19:01 브라우저 육안 확인 완료 | ✅ 작업기록 4건 + 스크린샷 |
| 가중치 배선 (`model_path`) | **완료** — 컨테이너 `/models/best.pt` | ✅ `default.yaml`, 아래 §10 |
| 런타임 QoS (`detection_node` 구독) | **통과** — BEST_EFFORT + KEEP_LAST(1) | ✅ 작업기록 19:15 |
| Phase 2 판정 ① (골든 회귀) | **막힘** — 대상 물체가 찍힌 bag이 없음 | ✅ 아래 §10 |
| pytest ROS 플러그인 충돌 | 해결 | ✅ 이 커밋 |
| git 원격 접근 | 복구 (deploy key 유지) | ❌ 로컬 SSH 설정 |
| 미푸시 로컬 브랜치 | 4개 → **2개** (BDK 2개 푸시 완료) | 아래 §4 |

---

## 1. YOLO 학습 완료 — 가중치가 이 PC에만 있습니다

Phase 2를 막고 있던 가중치가 나왔습니다. **파일은 커밋되지 않았습니다.**
`tests/fixtures/README.md`의 "대용량 데이터셋은 Git 밖, manifest만 커밋"
규칙에 따라 아래를 manifest로 둡니다.

### 데이터셋

| 항목 | 값 |
| --- | --- |
| 출처 | Roboflow `pcpcsm2-naver-com/p2b2_final` **version 1** |
| 라이선스 | CC BY 4.0 |
| 클래스 (7) | `bolt` `hammer` `monkeyspanner` `nail` `pliers` `screwdriver` `wrench` |
| split | train 1512 / valid 144 / test 72 |
| 로컬 위치 | `~/corecode/yolo_train/dataset_modified` |

클래스 순서는 `data.yaml`의 `names` 순서이며 **인덱스가 계약**입니다.
매퍼 쪽에서 이름이 아니라 순서를 기준으로 맞춰야 합니다.

### 학습

| 항목 | 값 |
| --- | --- |
| 베이스 | `yolo26n.pt` (`~/corecode/yolo_train/Fruits/weights/`) |
| epochs / imgsz / batch | 100 / 640 / 16 |
| device / seed | GPU 0 (RTX 4060) / 0 |
| 소요 | 약 18.5분 (1106.8s) |
| 실행 | Docker 컨테이너, 마운트 `/yolo_train` |

### 산출 가중치

| 항목 | 값 |
| --- | --- |
| 경로 | `~/corecode/yolo_train/runs/tools_yolo26n/weights/best.pt` |
| 크기 | 5,374,277 bytes |
| SHA-256 | `427567a671c3b123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db` |
| 소유자 | `root` (컨테이너 산출물 — 호스트에서 읽으려면 권한 조정 필요) |
| **`model_version`** | **`427567a671c3+pt`** (sha256 앞 12자 + export 형식) |
| export 형식 | `pt` — `.onnx` / `.engine` 없음 |

`model_version` 규약 근거는 `docs/rfc/0001-yolo26-vision-engine.md:149`
("MANIFEST의 가중치 id (sha256 12자 + export 형식)")이며, 픽스처 예시는
`tests/test_detection_comparator.py`의 `"deadbeef0123+onnx"`입니다.

### 학습 툴체인 — 추론 컨테이너 핀과 일치

| 항목 | 학습 컨테이너 | `docker/vision.Dockerfile` 핀 |
| --- | --- | --- |
| ultralytics | `8.4.137` | `8.4.137` |
| torch | `2.11.0+cu128` | `2.11.0+cu128` |

일치하므로 **학습 쪽이 낮아 추론 컨테이너가 가중치를 못 읽는 위험은 없습니다.**
호스트에는 ultralytics가 설치돼 있지 않으므로 이 비교는 반드시 학습 컨테이너
(`yolo-detection`, 마운트 `~/corecode/yolo_train -> /yolo_train`) 안에서 해야
합니다. 호스트에서 확인하면 근거가 되지 않습니다.

### 성능

valid (144장) · test (72장), 둘 다 `mAP50 0.995`:

| split | P | R | mAP50 | mAP50-95 |
| --- | --- | --- | --- | --- |
| valid | 0.993 | 0.992 | 0.995 | 0.991 |
| test | 0.987 | 0.989 | 0.995 | 0.993 |

test 클래스별:

| class | n | P | R | mAP50 | mAP50-95 |
| --- | --- | --- | --- | --- | --- |
| bolt | 14 | 0.983 | 1.000 | 0.995 | 0.995 |
| hammer | 12 | 1.000 | 0.946 | 0.995 | 0.995 |
| monkeyspanner | 12 | 1.000 | 0.979 | 0.995 | 0.979 |
| nail | 10 | 0.995 | 1.000 | 0.995 | 0.995 |
| pliers | 7 | 0.968 | 1.000 | 0.995 | 0.995 |
| screwdriver | 9 | 0.981 | 1.000 | 0.995 | 0.995 |
| wrench | 8 | 0.979 | 1.000 | 0.995 | 0.995 |

추론 속도 5.8ms/장 (전처리 1.9ms 별도, RTX 4060).

**이 수치는 그대로 믿으면 안 됩니다.** test split이 72장이고 클래스당
7~14장입니다. 거의 모든 항목이 `mAP50-95 0.995`로 붙어 있는 것은 실력이
아니라 **train/valid/test가 같은 촬영 세션에서 나뉜 결과**로 보는 편이
안전합니다. 교육장 실사 프레임에 대한 일반화는 별도로 확인해야 하며,
골든 회귀 Gate의 판정 기준을 이 숫자로 잡으면 안 됩니다.

다만 **증강 누수는 실측으로 배제했습니다.** Roboflow가 원본 1장당 3배 증강을
했으므로 증강본이 train/valid에 갈려 들어가면 지표가 부풀려집니다. 파일명
규칙(`<원본>.rf.<hash>.jpg`)으로 원본 stem 교집합을 셌습니다.

```
train 원본 stem: 504
valid 원본 stem: 144
교집합(양쪽에 등장한 원본): 0
```

split이 증강 **전에** 이뤄졌습니다. 따라서 위 수치를 의심해야 하는 이유는
누수가 아니라 **촬영 세션이 하나뿐인 것**으로 좁혀집니다.

### 다음에 필요한 것

- 가중치를 Git 밖 공유 저장소에 올리고 위 SHA-256으로 대조
- `docs/rfc/0001-yolo26-vision-engine.md`의 모델 버전 칸 갱신
- bag 프레임 대상 파리티 대조 (구 `yolo-detection` 검출과 비교)

---

## 2. pytest가 ROS 플러그인을 물어 수집 실패 — 해결

교육장 PC는 `.bashrc`가 ROS Jazzy를 source하므로 `PYTHONPATH`에
`/opt/ros/jazzy`가 끼어들고, pytest가 거기 있는 `pytest11` 플러그인을
autoload합니다 (`launch_testing` → `lark` 부재로 수집 실패).

이 venv는 ROS-free(`include-system-site-packages=false`)이고 테스트도
`rclpy`를 쓰지 않으므로 `pyproject.toml`에서 두 플러그인만 이름으로
차단했습니다. 플러그인이 없는 CI에서는 no-op입니다(검증됨).

---

## 3. git 원격 접근 복구 — 로컬 설정, 커밋 대상 아님

리포 deploy key가 삭제되어 fetch·push가 모두 끊겼습니다. 새 키를 등록해
복구했고, 읽기·쓰기 모두 확인했습니다.

**계정 전역 SSH key를 쓰지 않고 리포 단위 deploy key를 유지하기로
결정했습니다.** 이 PC는 교육장 공용이고 키에 passphrase가 없습니다. 계정
key는 유출 시 피해가 계정의 모든 리포로 번지지만, deploy key는 이 리포
하나로 묶입니다. 편의보다 blast radius 축소를 택했습니다.

키와 `~/.ssh/config`는 이 PC에만 있고 커밋하지 않습니다. 같은 증상이 다른
PC에서 나면 **등록된 키 지문과 `ssh -vT`가 실제로 제시하는 지문을 대조**하는
것부터 하세요. 이번 원인이 정확히 그 불일치였습니다 — 키는 멀쩡했고
`~/.ssh/config`가 등록되지 않은 다른 키를 가리키고 있었습니다.

---

## 4. 원격에 없는 로컬 브랜치 — 4개 → 2개 → **0개 (해소됨)**

이 PC에만 있고 push되지 않았습니다. 각 브랜치의 파일이 원격 51개 브랜치
어디에 존재하는지 대조한 결과, **4개 모두 원격에 없는 고유 내용을 들고
있습니다.** PC가 고장나면 그대로 사라집니다.

> **16:51 해소.** 남아 있던 2개를 그대로 push 했습니다(rebase·squash 없음,
> 커밋 해시 동일). **유실 위험은 사라졌습니다.** PR은 열지 않았습니다 —
> 소유자가 정할 일입니다. 기록:
> [`2026-09-03_1651`](../../../inbox/주제/마스터PC-작업기록/2026-09-03_1651_브랜치-push와-legacy-inspect-정본판정.md)

| 브랜치 | 작성자 | 고유 내용 | 원격 상태 |
| --- | --- | --- | --- |
| ~~`docs/phase2-gate2-handoff`~~ | BDK | bag 재생 MJPEG 검증 핸드오프 | **해소** — 폴더 규칙에 맞춰 재작성 후 `docs/masterpc-worklog`로 푸시 |
| ~~`docs/tutor-briefing-script`~~ | BDK | 튜터·타팀 브리핑 대본, 교수 브리핑 노트 (526줄) | **해소** — `907301a` 그대로 push |
| ~~`feature/lwh`~~ | TGS10218 | 통합 아키텍처 설계 검토제안기술서 | **해소** — 원격에 올라옴 |
| ~~`work/hhj`~~ | barlide | `docker/legacy-diff.txt` (3.1MB, 39,990줄) | **해소** — `1761193` 그대로 push. worktree 유지 |

`work/hhj`는 4개 파일 중 3개가 이미 다른 사람 커밋(`f94e9d7`)으로 main에
들어갔습니다. 남은 고유분은 `legacy-diff.txt` 하나이고,
`legacy-inspect.json`의 "로컬본과 main본이 다르다"는 16:51에 조사했습니다 —
**내용 충돌이 아니었습니다.** 아래 참조.

`work/hhj`는 `.claude/worktrees/hhj`에 worktree로 붙어 있습니다. 지우려면
worktree를 먼저 떼야 합니다.

### `docker/legacy-inspect.json` — 정본 문제가 아니었습니다 (16:51 조사)

비교 대상이 셋이었고, 정규화(키 정렬 + 배열 정렬) 후 비교 결과입니다.

| 관계 | 차이의 성격 |
| --- | --- |
| `work/hhj` ↔ 작업트리 사본 | **없음.** `Mounts` 배열 순서만 다름 (`docker inspect`는 순서가 불안정) |
| `work/hhj` ↔ `origin/main` | `origin/main`이 홈 경로·호스트명을 마스킹한 판본 |

다른 키는 `HostConfig.Binds`, `Mounts[].Source`, `Config.Hostname` 셋뿐이고
값의 차이는 전부 마스킹 여부입니다. 이미지·커맨드·환경변수·네트워크·디바이스에는
차이가 없습니다. `work/hhj` 본에 마스킹만 적용하면 `origin/main` 본과
바이트 단위로 같아집니다(검증됨).

**즉 "어느 감사 결과가 맞나"가 아니라 "원문을 저장소에 남길 것인가"입니다.**
폴더 README와 `AGENTS.md`의 데이터 규칙은 개인 홈 경로·호스트명을 커밋하지
않게 되어 있고, `work/hhj`는 그 규칙 이전 커밋으로 보입니다. **어느 쪽을
채택할지는 정하지 않았습니다** — barlide 확인이 필요합니다.

### 판단이 필요한 것 (남은 것만)

- `docker/legacy-inspect.json` — 원문본(`work/hhj`)을 남길지 (barlide)
- `docker/legacy-diff.txt` — 3.1MB/39,990줄. `origin/main`에 없어 비교 대상이
  없습니다. **마스킹 안 된 경로가 들어 있는지 `grep`으로 확인해야 합니다**
- 푸시된 두 브랜치의 PR·정리 (소유자 BDK / barlide)
- `docker/legacy-inspect.json` 정본 결정 (로컬본과 main본 내용이 다름)

`main`은 고유 커밋이 없어 `origin/main`으로 fast-forward했습니다(`399f7c8`).


---

## 5. Phase 2 판정 ② — 게이트웨이까지 통과, 브라우저에서 막힘

전체 기록은 `inbox/주제/마스터PC-작업기록/2026-09-03_1442_bag재생-MJPEG-브라우저-판정2.md`
(브랜치 `docs/masterpc-worklog`)에 명령과 출력 원문으로 있습니다. 여기서는
**다른 PC에서 재현할 때 반드시 알아야 하는 것만** 적습니다.

| 단계 | 결과 |
| --- | --- |
| republish로 CompressedImage 생성 | 통과 — 29.9 Hz, `format: rgb8; jpeg compressed bgr8` |
| 관측 도메인(160) 도달 | 통과 — 29.8 Hz |
| 게이트웨이 MJPEG 서빙 | 통과 — 136프레임/5초, 1280x720 JPEG |
| 관측 도메인 분리 | 통과 — 릴레이 정지 시 캐시 1장 후 무음, 소스는 29.7 Hz 유지 |
| 브라우저 화면 | **미통과** |

### 재현하려면 알아야 할 것 두 가지

**① `republish`는 positional 인자를 무시합니다.** 설치본은
`ros-jazzy-image-transport 5.1.8`이고 `--help`가 없습니다(플래그를 무시하고
노드를 띄운 뒤 멈추지 않음). `in_transport`/`out_transport`를 **파라미터로**
줘야 합니다. positional로 주면 `out_transport`가 빈 값이 되어 theora·zstd·PNG
까지 전부 인코딩합니다.

**② 빈 화면의 원인은 QoS 비호환입니다.** `compressed` 토픽이 없어서가
아닙니다. `republish`는 RELIABLE로 구독하는데 QoS 오버라이드가 bag을
BEST_EFFORT로 만들면 매칭되지 않아 **에러도 로그도 없이 0건**이 됩니다.
~~실기 D435i도 BEST_EFFORT로 발행하므로 실기에서도 그대로 재현됩니다.~~
**정정(20:18 실측):** 실기는 **RELIABLE**로 발행합니다. 이 0건은 bag 재생만의
증상이고 실기에서는 재현되지 않습니다.

```bash
ros2 run image_transport republish \
  --ros-args -p in_transport:=raw -p out_transport:=compressed \
  -r in:=/camera/camera/color/image_raw \
  -r out/compressed:=/camera/camera/color/image_raw/compressed \
  -p "qos_overrides./camera/camera/color/image_raw.subscription.reliability:=best_effort"
```

`docs/operations/phase2-gate.md`의 명령을 이 형태로 고쳐야 합니다.

### 막고 있던 것 — `STREAM_BIND` (해소됨, PR #81)

> 이 절은 14:42 시점의 진단입니다. PR #81로 수정됐고 16:25 재시도에서
> 해소를 확인했습니다 — §6을 보세요.

```
Failed to proxy http://host.docker.internal:8081/stream/...
Error: connect ECONNREFUSED 172.17.0.1:8081
```

`compose.yaml:159`는 `STREAM_BIND: "127.0.0.1:8081"`, `web-ros.md:403` 주석은
"LAN 직접 노출 금지 — 접근은 same-origin 프록시로만". 그런데 frontend는 bridge
컨테이너라 호스트를 `172.17.0.1`로만 봅니다. **loopback 전용 바인드는 bridge
컨테이너에서 도달할 수 없습니다.** 프록시로만 접근하라면서 프록시가 닿을 수
없는 주소에 묶여 있습니다.

문서화된 보안 경계라 임의로 바꾸지 않았습니다. 팀이 아래 1안(docker0)으로
결정했고 PR #81로 반영됐습니다.

| 선택지 | LAN 노출 | 비고 |
| --- | --- | --- |
| `172.17.0.1:8081` (docker0) | 없음 | **채택됨** (PR #81). compose 기본 네트워크가 바뀌면 주소도 바뀜 |
| frontend를 `network_mode: host` | 3000이 열림 | `HOSTNAME=0.0.0.0` |
| `0.0.0.0:8081` | **열림** | "LAN 직접 노출 금지" 위반 |

### 부수적으로 확인된 것

- `stream-relay`/`stream-gateway` 이미지가 `rokey_p2_stream` 패키지 생성 커밋보다
  **5시간 38분 먼저** 빌드돼 22시간째 `ModuleNotFoundError` 크래시 루프였습니다.
  스트림 경로는 한 번도 기동된 적이 없습니다. 세 이미지를 재빌드했고
  (`down -v` 없이 `build` + `up -d`) named volume `rokey_p2_b2_data`는 보존됐습니다.
- `/api/stream-session`은 **오늘 이미지에서** 정상입니다 — 실측은 토큰 없이 401,
  토큰과 함께 200, GET은 405(POST 전용)입니다. **전날 404가 낡은 빌드였는지는
  이 측정으로 알 수 없습니다** (원문은 "낡은 빌드가 아니다"라고 단정했고
  17:20에 정정했습니다). 어제 이미지는 남아 있지 않습니다. 오히려 근거는 낡은
  빌드 쪽을 가리킵니다 — 라우트가 있었다면 토큰 없는 호출은 401이지 404가
  아니고, 같은 커밋의 `/api/review-queue`도 함께 404였습니다.
- 리맵이 틀린 `republish`가 이미 떠 있었습니다(`in:=/camera/color/image_raw`,
  `camera`가 한 번). bag은 `camera`가 두 번입니다. 종료했습니다.

---

## 6. 판정 ② 재시도 (16:25) — `STREAM_BIND`는 풀렸고, 막힘이 web-api로 옮겨감

전체 기록은
`inbox/주제/마스터PC-작업기록/2026-09-03_1625_bag재생-MJPEG-브라우저-판정2-재시도.md`
(브랜치 `docs/phase2-gate2-retry-260903`)에 명령과 출력 원문으로 있습니다.
작업 시점 커밋은 `074ee1a`입니다.

`docker network inspect bridge`와 컨테이너에서 본 `host.docker.internal`이
둘 다 `172.17.0.1`이라 compose 기본값이 그대로 맞습니다. `.env` 오버라이드는
넣지 않았습니다.

| 단계 | 14:42 | 16:25 |
| --- | --- | --- |
| republish로 CompressedImage 생성 | 통과 29.9 Hz | 통과 30.0 Hz |
| 관측 도메인(160) 도달 | 통과 29.8 Hz | 통과 29.8 Hz |
| 게이트웨이 MJPEG 서빙 | 통과 136프레임/5초 | 통과 152프레임/5초 |
| 관측 도메인 분리 | 통과 | 통과 (106 → **1** → 120) |
| 프론트 프록시 `/stream` 도달 | **미통과** | **통과 150프레임/5초** |
| 브라우저 화면 | 미통과 | **미통과 (원인 다름)** |

`ss -ltnp`가 `127.0.0.1:8081` → `172.17.0.1:8081`로 바뀌었고, frontend
컨테이너에서 `host.docker.internal:8081/healthz`가 200을 받습니다.
**`STREAM_BIND` 수정은 의도한 일을 했습니다.**

### 남은 막힘 — 같은 버그가 web-api 포트에 하나 더 있었습니다

```
LISTEN  172.17.0.1:8081   ← 고쳐짐 (STREAM_BIND)
LISTEN   127.0.0.1:8000   ← 남아 있음 (web-api)
```

`web/frontend/next.config.js`의 rewrite 두 개가 **같은 방식으로** 호스트를
부르는데, 8081만 도달 가능한 주소에 묶여 있습니다.

```js
 8:        destination: 'http://host.docker.internal:8000/api/:path*',
17:        destination: 'http://host.docker.internal:8081/stream/:path*',
```

그래서 브라우저에서는 이렇게 됩니다.

```
POST :3000/api/stream-session → HTTP 500   (ECONNREFUSED 172.17.0.1:8000)
GET  :3000/stream/...          → HTTP 401   (쿠키를 못 받았으므로)
```

`RobotCommandPanel.tsx:83-98`이 마운트 시 `/api/stream-session`을 부르고
실패하면 `setStreamReady(false)`로 스트림을 잠급니다. 결과는 **빈 화면 +
"스트림 세션을 발급하지 못했습니다"** 입니다.

쿠키를 수동 주입한 curl로는 프론트를 통해 150프레임/5초가 나옵니다.
**남은 것은 쿠키 발급 경로 하나뿐입니다.**

### 팀 결정이 필요합니다 — `compose.yaml:125`

```yaml
    # LAN 직접 노출 금지: 127.0.0.1 바인드 + workers 1 (rclpy context는 프로세스당 1개)
    command: uvicorn rokey_p2.api.${ROKEY_COMPOSITION:-main}:app --host 127.0.0.1 --port 8000 --workers 1
```

`STREAM_BIND`와 달리 **오버라이드 지점이 없습니다.** 하드코딩이라 기계별
`.env`로 풀 수 없고 compose.yaml을 고쳐야 합니다. `STREAM_BIND`와 같은 성격의
보안 경계 결정이라 임의로 바꾸지 않았습니다.

| 선택지 | LAN 노출 | 비고 |
| --- | --- | --- |
| `--host ${API_BIND_HOST:-127.0.0.1}` | 없음 | 권장. 기본값은 loopback 유지, 교육장 PC만 `.env`로 `172.17.0.1` |
| frontend를 `network_mode: host` | 3000이 열림 | `STREAM_BIND` 때 기각된 선택지 |
| `--host 0.0.0.0` | **열림** | "LAN 직접 노출 금지" 위반 |

**이것만 정해지면 판정 ②는 끝납니다.** 나머지 항목이 전부 통과입니다.

### 스크린샷을 남기지 않은 이유

지시가 "화면이 보이면 스크린샷"이었고 영상이 뜨지 않습니다.
`inbox/주제/마일스톤-스크린샷/`에 추가한 파일은 없습니다.

---

## 7. 현재 이 PC의 런타임 상태 (16:25 기준)

**다음 사람이 이 PC에 앉으면 아래가 이미 돌고 있습니다.**

### 컨테이너

```
docker-socket-proxy   Up 24 hours
frontend              Up 2 hours
stream-gateway        Up 11 minutes   (STREAM_BIND 반영으로 재생성)
stream-relay          Up 7 minutes    (§6 평면 분리 실험으로 stop → start)
vision                Up 11 minutes
web-api               Up 23 hours (healthy)
```

`camera`와 `robot-driver`는 떠 있지 않습니다 — `.env`가
`ROKEY_COMPOSITION=main`이고 profile 없이 기동했습니다. 로봇은 이 작업
내내 건드리지 않았습니다.

### 호스트에서 계속 도는 ROS 프로세스

```
ros2 bag play ~/rokey_bags/rokey_p2_phase15_scene2_1914 \
  --qos-profile-overrides-path ~/ROKEY_P2_B2/config/bag_qos_override.yaml --loop

ros2 run image_transport republish --ros-args \
  -p in_transport:=raw -p out_transport:=compressed \
  -r in:=/camera/camera/color/image_raw \
  -r out/compressed:=/camera/camera/color/image_raw/compressed \
  -p qos_overrides./camera/camera/color/image_raw.subscription.reliability:=best_effort
```

18:40 기준 **scene2 bag(92초)** 이 정본 QoS 오버라이드로 돌고 있습니다.
1913 bag은 18:23 작업에서 종료했습니다.
`--loop`라 **끄기 전까지 계속 30 Hz로 돕니다.** 정리하려면:

```bash
pgrep -af 'bag play|republish'   # PID는 매번 다릅니다
```

이게 돌고 있다는 걸 모르면 "카메라도 없는데 토픽이 왜 흐르지"로 반나절
헤맵니다.

### 로컬 전용 파일 (커밋 안 됨)

| 경로 | 무엇 |
| --- | --- |
| ~~`~/rokey_qos_override.yaml`~~ | **정본이 `config/bag_qos_override.yaml`로 옮겨졌습니다**(18:40). 홈 사본 둘은 정본과 동기화했고 헤더에 그 사실을 적었습니다 |
| `~/corecode/yolo_train/runs/tools_yolo26n/` | 학습 산출물. 소유자 `root` |
| `~/.ssh/id_ed25519_master` | 리포 단위 deploy key (§3) |
| `.env` | 토큰·`ROBOT_IP` 포함. 커밋 금지 |
| `docker/legacy-diff.txt` | untracked. `origin/main`에 없고 `.gitignore`에도 없음 (§4) |

---

## 8. 판정 ② 최종 확인 (17:02) — 전 항목 통과

기록: [`2026-09-03_1702`](../../../inbox/주제/마스터PC-작업기록/2026-09-03_1702_판정2-최종확인-API_BIND_HOST.md).
작업 시점 커밋 `630d1d5` (PR #86 머지 포함).

§6이 팀 판단으로 넘긴 `--host 127.0.0.1` 이 PR #86으로 `API_BIND_HOST` 오버라이드가
됐고, healthcheck 주소도 같이 옮겨갔습니다.

```
LISTEN  172.17.0.1:8000     ← #86
LISTEN  172.17.0.1:8081     ← #81
```

| 항목 | 14:42 | 16:25 | 17:02 |
| --- | --- | --- | --- |
| 게이트웨이 4항목 | 통과 | 통과 | 통과 |
| 프론트 프록시 `/stream` | 미통과 | 통과 | 통과 |
| `/api/stream-session` (same-origin) | — | **500** | **200** |
| end-to-end 쿠키 흐름 | — | — | **통과 151프레임/5초** |
| web-api healthcheck | — | — | **healthy, 실패 0회** |
| 브라우저 육안 확인 | 미통과 | 미통과 | 미확인 (도구 부재) → **19:01 통과** |

브라우저가 실제로 밟는 두 요청을 그 순서대로, 쿠키를 수동 주입하지 않고
쿠키 자로 주고받아 재현했습니다. 꺼낸 프레임은 1280x720 RGB로 디코드되고
평균 밝기 112/110/101이라 빈 화면이 아닙니다.

남은 것은 사람이 브라우저를 열어보는 것 하나였습니다. 이 세션에는 Claude in
Chrome 확장이 연결돼 있지 않아 화면 캡처를 만들 수 없었습니다 — 기능 실패가
아니라 도구 부재입니다.

**19:01에 BDK가 실제 브라우저 화면을 캡처해서 종결됐습니다**
([`2026-09-03_phase2_관제화면-MJPEG-영상.png`](../../../inbox/주제/마일스톤-스크린샷/2026-09-03_phase2_관제화면-MJPEG-영상.png),
커밋 `fc52371`). 카메라 패널에 bag 재생 영상이 레터박스로 렌더되고, 쿠키가
발급되며, 승인 큐가 200을 냅니다. **판정 ②는 끝났습니다.**

### 기동 전 점검 항목이 하나 늘었습니다

`scripts/compose-up.sh` 는 **작업트리의** `compose.yaml` 을 씁니다. 이번에
작업트리가 다른 세션의 브랜치에 있었고 그 `compose.yaml` 은 #86 이전이라,
그대로 기동했으면 낡은 바인드로 돌면서 "#86이 안 먹는다"고 오진할 뻔했습니다.
이 PC는 여러 세션이 같은 작업트리를 공유합니다.

```bash
git branch --show-current
git diff origin/main -- compose.yaml   # 비어 있어야 한다
```

---

## 9. bag QoS 오버라이드 정본화 (18:40)

기록: [`2026-09-03_1840`](../../../inbox/주제/마스터PC-작업기록/2026-09-03_1840_QoS-정본화와-vision-재빌드-후속.md).

같은 목적의 파일이 **세 경로**로 흩어져 값이 갈라져 있었습니다.

| 경로 | 값 | 쓰던 곳 |
| --- | --- | --- |
| `~/rokey_qos_override.yaml` | 둘 다 `best_effort` | 14:42~17:02 재생 |
| `~/temp/bag_qos.yaml` | color `reliable`(→ 나중에 둘 다 `reliable`) | 18:23 재생 |
| `/tmp/bag_qos.yaml` | 둘 다 `best_effort` | `phase1_5-runbook.md` 녹화 절차 |

**정본을 `config/bag_qos_override.yaml`로 저장소에 두었습니다.** 값은
둘 다 `best_effort`입니다.

### 왜 `best_effort`인가

> **정정(20:18 실측).** 아래 문단의 전제가 틀렸습니다 — 실기 D435i는
> **RELIABLE**로 발행합니다. 정정된 근거는
> [`config/bag_qos_override.yaml`](../../../config/bag_qos_override.yaml) 주석과
> [`phase2-gate.md`](../phase2-gate.md)에 있습니다. 결론(정본은 `best_effort`)은
> 그대로이고 이유가 "실기 흉내"에서 "실기보다 엄격"으로 바뀌었습니다.

~~실기 D435i가 BEST_EFFORT로 발행합니다.~~ 녹화 쪽은 `ros2 bag record` 기본 구독이
RELIABLE이라, BEST_EFFORT로 발행하는 구성이라면 매칭 실패로 **조용히 0건**이
녹음됩니다.

재생 쪽 이유가 덜 분명해서 파일 주석에 적어 두었습니다. `reliable`로 재생해도
**흐릅니다** — RELIABLE 발행자는 BEST_EFFORT 구독자와도 매칭되니까요. 그래서
오히려 위험합니다. **실기보다 쉬운 조건**이라, 실기에서만 터질 QoS 불일치를
bag 단계에서 놓칩니다. 실제로 18:23 재생이 그 상태였고, 낡은 `vision` 빌드의
RELIABLE 구독이 우연히 매칭돼 문제가 가려져 있었습니다.

### 한 일

- `config/bag_qos_override.yaml` 신규 (주석에 근거와 republish 구독 오버라이드 병기)
- `phase1_5-runbook.md`의 `cat > /tmp/bag_qos.yaml` heredoc 제거 → 정본 참조
- `phase2-gate.md`에 재생 명령과 "`reliable`로 재생하지 말 것" 경고 추가
- 홈 사본 둘(`~/temp/bag_qos.yaml`, `~/rokey_qos_override.yaml`)을 정본과
  동기화하고 헤더에 "사본이며 정본은 저장소"라고 명시. 원본은 백업했습니다.
- scene2 재생을 정본으로 다시 걸어 실측: **29.9 Hz**,
  발행자·구독자 둘 다 BEST_EFFORT, 프론트 프록시 151프레임/5초

---

## 10. 가중치 배선과 런타임 QoS (19:15)

기록 원문은 `inbox/주제/마스터PC-작업기록/2026-09-03_1915_가중치-배선과-런타임-QoS-판정.md`
입니다(마스터PC(클로드) PR 로 들어옵니다).

### 컨테이너 경로가 정해졌습니다

`compose.yaml`의 named volume `models`가 `/models`에 마운트되고, 가중치는
그 안 **`/models/best.pt`** 입니다. `docker compose exec vision ls -la`로
직접 본 값이고 컨테이너 안 sha256이 기대값과 완전히 일치합니다.

`default.yaml`의 `model_path`를 이 값으로 켰습니다.
`tests/ci/test_model_manifest.py`가 `model_path`가 `compose.yaml`의 vision
마운트 안에 있는지 검사합니다 — 호스트 경로를 붙여 넣으면 노드가 조용히
구독을 안 하는데, 토픽만 보면 "아직 가중치가 없다"와 구별되지 않기 때문입니다.

**볼륨은 이 PC에만 있습니다.** 다른 PC에서는 같은 복사를 다시 해야 하고,
`docker compose down -v`를 하면 사라집니다.

### #96 검사가 처음 실사용됐습니다 — 전부 통과

| 검사 | 결과 |
| --- | --- |
| sha256 대조 | 거부 로그 없음 (정상 적재) |
| `unreachable_labels` 경고 | 없음 |
| `.pt`의 `names` | `{0: 'bolt', 1: 'hammer', 2: 'monkeyspanner', 3: 'nail', 4: 'pliers', 5: 'screwdriver', 6: 'wrench'}` |

클래스 순서를 `.pt` 안에서 직접 본 것은 이번이 처음입니다. 지금까지는
Roboflow `data.yaml`을 옮겨 적은 값이었고 한 번 6개를 틀린 적이 있어
(PR #76→#78) 가장 위험한 항목이었는데, **MANIFEST와 순서까지 일치합니다.**

### 런타임 QoS — 재빌드의 진짜 판정, 통과

```
Node name: detection_node
  Reliability: BEST_EFFORT
  History (Depth): KEEP_LAST (1)
  Durability: VOLATILE
```

18:37 재빌드 때는 모델이 없어 구독 자체를 안 해서 확인할 수 없었던 항목입니다.
`/rokey/detections`가 29.9 Hz로 흐르고 `source_model`·`model_version`이
채워져 나옵니다.

### 그런데 검출이 0건입니다 — 장면에 물체가 없습니다

`scene2` bag 45초, 1,324개 메시지가 **전부** `detections: []` 입니다. 프레임을
직접 꺼내 보니 두산 티치펜던트·책상·케이블만 있고 7개 클래스 물체가 화면에
없습니다. **고장이 아니라 올바른 관측입니다.** `min_confidence`를 낮춰서
나오게 만들지 않습니다.

**판정 ①의 남은 하나는 이제 코드가 아니라 장면입니다** — 플라스틱 토이
공구가 놓인 bag이 필요합니다. 짧은 쪽 bag(`rokey_p2_phase15_20260902_1913`)은 아직 재생해 본 적이
없으니 재채집 전에 그쪽부터 봅니다.

### 기동 전 점검이 또 값을 했습니다

`vision` 이미지가 18:31 빌드라 #87(18:56)·#96(19:06)보다 먼저였습니다. 그대로
`model_path`를 켰으면 `NotImplementedError`로 죽고 "경로가 틀렸나"로 헤맸을
것입니다. **오늘만 네 번째입니다.**

```bash
docker image inspect <img> --format '{{.Created}}'   # 최신 커밋 시각과 대조
```

`vision`은 `config/`를 마운트하지 않고 이미지에 굽습니다 — `default.yaml`을
바꾸면 재빌드해야 반영됩니다.

---

## 11. 미결 — 홈 디렉토리 정리 (조건부 대기)

계획: [`master-pc-housekeeping.md`](../master-pc-housekeeping.md). **아직
실행하지 않았습니다.**

학습 자산이 `~/Downloads/` 에 있고(브라우저가 지우는 자리), 홈 루트에 colcon
산출물과 껍데기 워크스페이스가 쌓였습니다. 옮길 목록과 되돌리는 법은 계획
문서에 있습니다. **지우지 않고 이동만 합니다.**

### 언제 실행하나

| # | 조건 | 상태 |
| --- | --- | --- |
| 1 | 재학습 완료 + `model_version` 확정 | ✅ 해소 — `5a99f93d4e9a+pt`, 학습 컨테이너는 `--rm` 으로 제거됨 |
| 2 | QoS 문서 정정 | ✅ 해소 (#103) |
| 3 | 진행 중인 작업 없음 | ⏳ 대기 — 판정 ① 지시문 진행 중 |

**조건 3만 남았습니다.** 원래 여기 "골든 채집 완료"라고 적었는데 근거가
`~/rokey_bags/` 였고, 계획은 그 디렉토리를 옮기지 않으므로 성립하지 않는
조건이었습니다(2026-09-04 정정).

지금 미루는 이유는 마운트가 아니라 **한 번에 한 가지**입니다. 판정 ① 중에
홈을 뒤집으면 무언가 깨졌을 때 정리 탓인지 파이프라인 탓인지 구분할 수
없습니다. **판정 ① 회귀가 끝난 직후가 적기입니다.**

실행 전 `docker ps` 로 마운트를 다시 확인하는 절차가 계획 문서 §2 에
있습니다.

정리를 미루는 것 자체가 계획 문서 §7 의 레슨 중 하나입니다 — **마운트가
살아 있는 동안 옮기면 조용히 깨집니다.**
