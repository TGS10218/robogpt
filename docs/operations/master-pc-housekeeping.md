# 마스터 PC 홈 디렉토리 정리 계획

> **2026-09-04 19:15 에 실행됐습니다** — M0-홈, `mv` 만, 삭제 0건
> ([현황 §7-4](master-pc-status.md) ·
> [M0-홈 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_1915_M0-홈-정리.md)).
> **단 `~/rokey_p2_ws` 는 옮기지 않았고 앞으로도 옮기지 않습니다** — §2.
> 아래 §1 의 선행 조건은 그때 충족돼 있던 것이고, §3~§6 은 실행된 내용의
> 기록입니다. 되돌릴 일이 있으면 `~/archive/2026-09-03/` 에서 되돌립니다.

작성: 2026-09-03. 조사 근거는
[`2026-09-03_2049`](../../inbox/주제/마스터PC-작업기록/2026-09-03_2049_도구-bag-채집과-크기-임계-규명.md)
이후의 홈 디렉토리 실측입니다.

## 1. 선행 조건 — 언제 실행하나

세 가지가 **모두** 끝난 뒤입니다. 하나라도 남아 있으면 실행하지 마십시오.

| # | 조건 | 왜 |
| --- | --- | --- |
| 1 | **재학습 완료 + `model_version` 확정** | 학습 컨테이너가 `~/corecode/yolo_train` 을 마운트한 채 돕니다. 이동하면 학습이 깨집니다 |
| 2 | ~~QoS 문서 정정 PR 머지~~ | **✅ 해소됨** — #103 등으로 운영 문서(`phase2-gate.md`·`phase1-5-runbook.md`·`bag_qos_override.yaml`)의 홈 경로 참조가 사라졌습니다. 남은 참조는 작업 기록 5건뿐이고 **그건 당시 사실의 기록이라 고치면 안 됩니다** |
| 3 | **진행 중인 작업 없음** | 정리 중에 무언가 깨지면 **정리 탓인지 그 작업 탓인지 구분할 수 없습니다.** 판정처럼 중요한 결과를 내는 중이라면 끝나고 하십시오 |

> **조건 3은 2026-09-04 에 고쳤습니다.** 원래 "골든 채집 완료"라고 적었는데
> 근거가 `~/rokey_bags/` 였습니다. 그런데 **이 계획은 `~/rokey_bags` 를 옮기지
> 않습니다**(§2 의 "절대 옮기지 않는 것"에 있습니다). 골든 채집과 이 계획은
> 겹치는 파일이 하나도 없어 조건이 성립하지 않았습니다. 과하게 잡은 조건은
> 다음 사람에게 "rokey_bags 를 옮기면 안 되나 보다"로 잘못 읽힙니다.

2026-09-04 기준 **조건 1·2 는 충족**됐습니다(재학습 완료, `model_version`
`5a99f93d4e9a+pt`; 학습 컨테이너는 `--rm` 으로 제거됨). 남은 것은 조건 3
하나이고, 지금은 판정 ① 지시문이 진행 중입니다.

`~/corecode/yolo_train` 은 `yolo-detection` 컨테이너가 계속 마운트하지만
**이 계획은 그 디렉토리도 옮기지 않습니다.** 마운트 때문에 막히는 항목은
없습니다.

## 2. 절대 옮기지 않는 것

실행 중 컨테이너가 호스트 경로로 바인드하고 있습니다. `docker inspect` 로
확인한 값입니다.

```
~/corecode/yolo_train                    학습 컨테이너 + yolo-detection
~/ROKEY_P2_B2/                           compose 6개 서비스 전부
~/cobot2_ws/src/cobot2/yolo_container    yolo-detection
~/.config/cyclonedds/cyclonedds.xml      ROS DDS 설정
~/rokey_bags/  (40G)                     채집 bag. 기록에 경로가 박혀 있음
```

**하나는 컨테이너 마운트가 아니라 위 명령에 안 잡힙니다.**

```
~/rokey_p2_ws/                           M9 호스트 ROS 워크스페이스
```

2026-09-04 M9 전제로 `56069f7` 로 다시 지었고 `robot_control_node` 가 그
안에 있습니다. **옮기면 M9 재개가 깨집니다.** 09-03 조사 때는 `src` 없는
잔해였고 §4 에 아카이브 대상으로 올라 있었는데, 그 뒤 사실이 바뀌었습니다
([M0-홈 기록 §2](../../inbox/주제/마스터PC-작업기록/2026-09-04_1915_M0-홈-정리.md)).

**실행 전에 `docker ps` 로 다시 확인하십시오.** 위 목록은 2026-09-03 기준이고
컨테이너 구성이 바뀌면 달라집니다.

```bash
for c in $(docker ps --format '{{.Names}}'); do
  docker inspect "$c" --format '{{.Name}}: {{range .Mounts}}{{if eq .Type "bind"}}{{.Source}} {{end}}{{end}}'
done
```

## 3. `~/datasets/` 로 옮길 것

학습 자산이 `~/Downloads/` 에 있습니다. **브라우저가 언제든 지우는 자리라
학습 입력을 두면 안 됩니다.**

| 지금 위치 | 크기 | 무엇 |
| --- | --- | --- |
| `~/Downloads/dataset_merged.zip` | 133M | Roboflow `p2b2_add` v1 원본 |
| `~/Downloads/dataset_modified.zip` | 59M | Roboflow `p2b2_final` v1 원본 |
| `~/Downloads/Fruits.zip` | 112M | 베이스 가중치 `yolo26n.pt` 출처 |
| `~/tools_label_frames/` | 3.6M | 검증셋 원본 4장 (bag 에서 추출). **저장소 참조 있음 — 아래 §5** |

## 4. `~/archive/2026-09-03/` 로 옮길 것

**지우지 않습니다. 이동만 합니다.**

| 항목 | 크기 | 왜 필요 없나 |
| --- | --- | --- |
| `~/legacy_diff.txt`, `~/legacy_inspect.json` | 3.2M | 저장소 `docker/` 에 이미 있음 |
| `~/handoffJAE0903pm15.md` | 10K | PR #74 로 저장소 반영됨 |
| `~/install/`, `~/log/` | 680K | 홈 루트에 잘못 생성된 colcon 산출물 |
| ~~`~/rokey_p2_ws/`~~ | 17M | **→ §2 로 이동.** 09-03 에는 `src` 없는 잔해였으나 09-04 에 M9 워크스페이스로 다시 지어졌습니다. **옮기지 않습니다** |
| `~/ROKEY_P2_B2.empty/` | 16M | `.git` + `.venv` 껍데기 |
| `~/myenv/` | 18M | 용도 불명 venv. 저장소는 자체 `.venv` 사용 |
| `~/Downloads/dataset_modified/` | 82M | `~/corecode/yolo_train/` 에 사본 있음 |
| `~/Downloads/{cobot2,corecode,corecode_backup,install_bash}.zip` | 15M | 설치 시점 백업 |

`~/myenv` 와 `~/ROKEY_P2_B2.empty` 는 **용도를 확인하지 못했습니다.**
아카이브는 되돌릴 수 있으니 옮기되, 옮긴 뒤 무언가 깨지면 되돌리십시오.

## 5. 함께 처리할 것 (조건 2 해소됨 — 이제 가능)

| 항목 | 처리 |
| --- | --- |
| `~/rokey_qos_override.yaml` | 아카이브 |
| `~/temp/bag_qos.yaml` | 아카이브 |

작업 기록(`inbox/주제/마스터PC-작업기록/` 5건)의 홈 경로 참조는 **그대로
둡니다.** 그때 실제로 그 경로를 썼다는 기록이고, 고치면 사실이 아니게 됩니다.

### `~/tools_label_frames` — 이동과 문서 갱신을 같은 PR 에

옮기면 저장소 세 곳의 참조가 깨집니다. 확인 명령:

```bash
grep -rl 'tools_label_frames' --include='*.md' --include='*.py' . | grep -v docs/reference
```

| 파일 | 처리 |
| --- | --- |
| `scripts/train/label_from_color.py` (사용 예시) | 새 경로로 갱신 |
| `docs/operations/master-pc-housekeeping.md` (이 문서) | 새 경로로 갱신 |
| `inbox/주제/마스터PC-작업기록/2026-09-03_2120_*.md` | **그대로 둡니다** — 당시 사실의 기록입니다 |

작업 기록의 경로는 고치지 마십시오. 그때 그 자리를 썼다는 사실이고, 고치면
기록이 사실이 아니게 됩니다. 같은 원칙이 §5 의 QoS 사본에도 적용됩니다.

## 6. 실행 절차

```bash
# 0. 선행 조건 재확인 — 마운트가 살아 있으면 중단
docker ps --format '{{.Names}}'

mkdir -p ~/datasets ~/archive/2026-09-03

# 1. 데이터셋 (mv — 복사 아님)
mv ~/Downloads/dataset_merged.zip ~/Downloads/dataset_modified.zip \
   ~/Downloads/Fruits.zip ~/datasets/
mv ~/tools_label_frames ~/datasets/

# 2. 아카이브
mv ~/legacy_diff.txt ~/legacy_inspect.json ~/handoffJAE0903pm15.md \
   ~/install ~/log ~/ROKEY_P2_B2.empty ~/myenv \
   ~/Downloads/dataset_modified ~/archive/2026-09-03/
mv ~/Downloads/*.zip ~/archive/2026-09-03/ 2>/dev/null || true

# 3. 검증 — 저장소 테스트와 링크가 살아 있는지
cd ~/ROKEY_P2_B2 && .venv/bin/pytest -q && python3 scripts/ci/check_doc_links.py
```

**되돌리려면** `~/archive/2026-09-03/` 에서 원위치로 `mv` 하면 됩니다.

## 7. 레슨 — 왜 이렇게 흩어졌나

되풀이를 막으려면 원인을 적어 두는 편이 낫습니다.

**학습 입력이 `~/Downloads/` 에 있었습니다.** 데이터셋을 브라우저로 받아
그 자리에서 바로 학습에 썼습니다. 편했지만 브라우저가 지우면 학습을
재현할 수 없습니다. 2026-09-03 학습도 `~/Downloads/dataset_modified` 를
가리키고 있었습니다.

> **받은 자리에서 쓰지 마십시오.** 학습·채집 입력은 `~/datasets/` 처럼
> 목적이 이름에 드러나는 자리로 먼저 옮깁니다.

**빌드 산출물이 홈 루트에 생겼습니다.** `~/install`, `~/log`, `~/rokey_p2_ws`
는 워크스페이스 밖에서 `colcon build` 를 돌린 흔적입니다(`~/rokey_p2_ws` 는
그 뒤 09-04 에 M9 워크스페이스로 다시 지어져 지금은 흔적이 아닙니다 — §2).

> **`colcon build` 는 워크스페이스 안에서만 돌립니다.** 홈 루트에
> `install/`·`log/` 가 보이면 그 신호입니다.

**같은 설정 파일의 사본이 홈에 흩어졌습니다.** QoS 오버라이드가 세 경로로
갈라져 값이 서로 달랐습니다(2026-09-03 18:40 기록). 홈 사본은 버전 관리를
받지 않아 언제 갈라졌는지 알 수 없습니다.

> **설정 정본은 저장소에 둡니다.** 홈에 사본을 만들지 말고 저장소 경로를
> 직접 넘기십시오.

**정리는 작업 중에 하지 않습니다.** 이 계획을 지금 실행하지 않는 이유이기도
합니다. 마운트가 살아 있는 동안 옮기면 조용히 깨집니다.
