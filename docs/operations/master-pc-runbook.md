# 마스터 PC 작업 런북

이 기계에서 **무엇을 어떻게 하는가**를 적습니다. 무엇이 일어났는가는
[작업기록](../../inbox/주제/마스터PC-작업기록/README.md) README 표에 원문으로
있고, 이 문서는 거기서 **되풀이되는 것만** 뽑았습니다.

> 2026-09-03~04 이틀 동안 같은 종류의 사고를 **낡은 빌드 4회, 브랜치
> 체크아웃 3회** 겪었습니다. 아래 절차는 전부 그 대가로 생겼습니다.
> 「왜」를 지운 채로는 지켜지지 않으므로 근거 기록을 링크로 붙였습니다.

## 0. 이 기계가 무엇인가

로봇·RealSense·GPU·채집한 bag이 붙어 있는 **유일한 기계**입니다. 원격
세션과 개인 노트북에서는 ROS를 띄울 수도, bag을 재생할 수도, 이미지를
빌드할 수도 없습니다. **"그게 됐던가"의 답이 커밋이 아니라 이 기계의
기록에만 있는 이유**가 그것입니다.

사양은 [`master-pc-spec.md`](master-pc-spec.md), 날짜별 경위는
[`archive/0903-status.md`](archive/0903-status.md).

---

## 1. 손대기 전에 — 세 줄

무엇을 하든 먼저 찍습니다. **셋 다 조용히 틀리는 종류**라 나중에 원인을
가릴 수 없습니다.

```bash
git branch --show-current                  # main 이 아니면 멈춘다
echo "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-미설정}"
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
```

### 1-1. 작업트리는 `main` 고정

**이 기계에서 `git checkout <브랜치>` 를 하지 않습니다.** `compose-up.sh`·
`docker compose build` 가 전부 작업트리를 읽으므로, 브랜치를 옮기면
**화면은 멀쩡히 뜨는데 기준만 조용히 예전 것이 됩니다.**

`git config pull.ff only` 가 걸려 있어 갈라지면 pull이 거부됩니다.
**checkout은 막지 못합니다 — 정책으로만 막혀 있습니다.**

확인이 필요하면 개인 PC나 임시 worktree에서 합니다.

> 근거: [01:30 사고](../../inbox/주제/마스터PC-작업기록/2026-09-04_0130_브랜치-체크아웃-사고와-기록-방식-확정.md).
> `docs/agents-writing-style` 에 체크아웃된 채 기동할 뻔했고, 그 브랜치의
> `compose.yaml` 은 PR #86 이전이었습니다.

### 1-2. `ROS_DOMAIN_ID` 는 그래프를 가릅니다

번호는 기계가 아니라 **어느 DDS 그래프에 붙느냐**입니다. 배정표는
[`web-ros.md` §4-1](../architecture/web-ros.md).

- **`60`** — 마스터 PC compose 스택. 측정·판정이 도는 그래프
- **`61~64`** — 개인 작업. **어느 기계에서 하든** 자기 번호

개인 작업을 `60`으로 띄우면 그 노드가 측정 그래프에 들어갑니다.
`60`이 필요한 작업(M8/M9)은 개인 세션이 아니라 마스터 PC 큐로 띄웁니다.

### 1-3. GPU에 남의 것이 없는지

측정 전에 **다른 compute 프로세스가 있으면 재지 않습니다.**

`detection_node`(약 264 MiB, 유휴)는 스택 본체라 예외입니다. 그 외가
보이면 정체부터 확인하십시오 — 2026-09-04에 **마스터PC(클로드) 자신의 고아
컨테이너가 2시간 14분** GPU를 물고 있었습니다.

> **백그라운드로 GPU 작업을 돌렸으면 끝났는지 확인하십시오.** `--rm` 은
> 프로세스가 끝나야 지웁니다. 멈춘 채 살아 있으면 컨테이너도 남습니다.
> 근거: [M5a](../../inbox/주제/마스터PC-작업기록/2026-09-04_1055_M5a-VRAM-peak.md) §1.

---

## 2. 기록하는 법 — 임시 worktree

세 제약이 동시에 걸립니다: 브랜치를 파지 않는다 / `main`에 직접 push하지
않는다 / 기록은 남겨야 한다.

**위험한 것은 브랜치의 존재가 아니라 작업트리의 체크아웃**이므로, 커밋을
다른 작업트리에서 만듭니다.

```bash
W=/tmp/rec_wt
git fetch origin main
git worktree add --detach "$W" origin/main
# 기록 파일을 $W 안에 쓴다
cd "$W" && git add ... && git commit ...
git push origin HEAD:refs/heads/docs/masterpc-<이름>-<날짜>
cd ~/ROKEY_P2_B2 && git worktree remove --force "$W"
```

`--detach` 라 로컬 브랜치 참조도 만들지 않습니다. 마스터 작업트리는
`main` 에서 움직이지 않습니다.

**끝나고 작업트리에 산출물을 남기지 마십시오.** 임시 worktree에서 커밋한
파일의 사본이 원본 트리에 untracked로 남으면, 나중에 그 파일이 `main`으로
들어올 때 **pull이 거부됩니다**([M4](../../inbox/주제/마스터PC-작업기록/2026-09-04_1230_M4-회귀.md) §1).

### 파괴적 git 명령은 조건과 한 명령으로

확인하고 나서 실행하면 **그 사이에 바뀝니다.** 실제로 당했습니다.

```bash
[ "$(git branch --show-current)" = "main" ] && \
[ "$(git status --porcelain | grep -v '^??' | wc -l)" = "0" ] && \
git reset --hard origin/main
```

> 근거: 2026-09-04 11:04:57에 사람이 `main → feature/pse` 로 체크아웃한
> 직후 `reset --hard` 가 실행돼 **남의 브랜치를 옮겼습니다.**
> `origin/feature/pse` 에 사본이 있어서만 복구됐습니다.

---

## 3. 이미지를 굽는 법

`vision` 은 `config/` 를 마운트하지 않고 **이미지에 굽습니다.**
`default.yaml`·`letterbox.py` 를 고치면 **반드시 재빌드**해야 반영됩니다.
`detection_node.depth_scale: 0.001` 도 여기 해당합니다 — **`vision` 재빌드 뒤에만
삽니다.** 런타임 주입은 `vision` 재시작마다 사라집니다(M15b, 결정 큐 11 「박는다」 09-05 18:00).

### 빌드 전후 지문을 대조합니다

빌드 중에 브랜치가 바뀌면 그 이미지는 무효입니다. 그걸로 골든을 뽑으면
되돌리기 어렵습니다.

```bash
echo "PRE  $(git branch --show-current) $(git rev-parse --short HEAD)"
docker compose build vision
echo "POST $(git branch --show-current) $(git rev-parse --short HEAD)"
# 둘이 같아야 유효. 다르면 이미지를 버리고 다시 굽는다
```

### 완료 조건

```bash
docker image inspect rokey_p2_b2-vision --format '{{.Id}}{{"\n"}}{{.Created}}'
git log -1 --format='%ad' --date=iso-strict
docker logs vision 2>&1 | grep -c 'refusing the weights'    # 0 이어야 한다
```

**이미지 생성 시각이 최신 커밋보다 뒤여야 합니다.** 이 확인을 넣는 이유는
같은 사고를 **오늘만 네 번** 겪었기 때문입니다.

### 컨테이너 이름이 `vision` 입니다

`compose.yaml` 의 `container_name: vision`(#152) 이후
**`docker logs rokey_p2_b2-vision-1` 은 실패합니다.** `docker logs vision`
입니다. 다른 서비스는 여전히 `rokey_p2_b2-*-1` 형식입니다.

---

## 4. bag 재생 하네스 — 통하는 명령

**호스트에서는 돌지 않습니다.** `/opt/ros/jazzy` 만으로는
`rokey_p2_interfaces` 가 없어 `/rokey/detections` 를 구독할 수 없습니다.
(`~/rokey_p2_ws/install` 에는 있지만 저장소와 별개 빌드라 메시지 정의
일치가 보장되지 않습니다.)

```bash
docker run --rm --network host \
  -v ~/rokey_bags:/bags:ro \
  -v ~/ROKEY_P2_B2/scripts:/scripts:ro \
  -v ~/<출력 디렉터리>:/out \
  -v ~/ROKEY_P2_B2/config/cyclonedds/cyclonedds.xml:/etc/cyclonedds/cyclonedds.xml:ro \
  -e ROS_DOMAIN_ID=60 \
  -e CYCLONEDDS_URI=file:///etc/cyclonedds/cyclonedds.xml \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  --entrypoint bash rokey_p2_b2-vision -lc \
  'source /opt/ros/jazzy/setup.bash && source /opt/rokey_ws/install/setup.bash && \
   python3 /scripts/replay_bag.py --bag /bags/<bag> --out-dir /out \
     --max-frames 0 --expect-model-version <MANIFEST 의 model_version>'
```

**빠뜨리기 쉬운 것 둘입니다.**

- `--entrypoint python3` 로는 안 됩니다. `CYCLONEDDS_URI` 검사는 우회하지만
  **`setup.bash` 도 건너뛰어** `rclpy` 를 못 찾습니다(exit 2)
- `RMW_IMPLEMENTATION` 과 `ROS_AUTOMATIC_DISCOVERY_RANGE` 가 없으면
  **검출 0건**입니다. `cyclonedds.xml` 주석의 "자물쇠 둘"이 그것입니다

`detection_node` 는 하네스가 띄우지 않습니다. compose로 이미 떠 있어야 합니다.

**두 값은 추측하지 말고 도는 노드에서 그대로 읽으십시오.**

```bash
docker inspect vision --format '{{range .Config.Env}}{{println .}}{{end}}' \
  | grep -iE 'ROS|CYCLONE|RMW'
```

> 근거: [M3](../../inbox/주제/마스터PC-작업기록/2026-09-04_1125_M3-골든채집.md) §1,
> [M4' 재빌드·회귀](../../inbox/주제/마스터PC-작업기록/2026-09-04_1252_M4p-재빌드-회귀.md).

---

## 5. 되풀이되는 함정

### 5-1. "안 보인다" 는 고장이 아닐 때가 많습니다

**도메인이 다르면 에러 없이 조용히 아무것도 안 보입니다.** RMW·discovery
env 누락도 **증상이 같습니다.** 둘 다 확인해야 갈립니다.

```bash
echo "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-미설정}"   # 미설정이면 기본 0
ros2 daemon stop && ros2 node list             # CLI 데몬은 도메인별 캐시
```

`ros2 daemon` 이 옛 도메인을 물고 있으면 환경변수만 바꿔도 결과가 안
바뀝니다.

### 5-2. `dropped_total` 로 손실을 판단하지 마십시오

그 카운터는 **노드가 받은 뒤 버린 것**만 셉니다. 애초에 도착하지 않은
프레임은 `0` 으로 나옵니다.

실제 손실은 **bag의 프레임 수와 수집 파일 수를 비교**해야 보입니다.
2026-09-04 M4' 에서 `dropped_total=0` 인데 프레임이 78개 적었습니다.

### 5-3. 같은 bag은 `stamp` 으로 회차를 구분할 수 없습니다

재생할 때마다 stamp가 같습니다. **로그 시각으로만** 갈립니다.

```bash
MARK=$(date -u '+%Y-%m-%dT%H:%M:%S')
# ... 재생 ...
docker logs --since "${MARK}Z" vision | grep rokey_latency
```

### 5-4. 호출 쪽과 정의 쪽을 둘 다 grep 하십시오

`detection_node.py` 에서 `rokey_latency` 를 찾으면 0건입니다. 문자열은
`latency.py` 에 있고 노드는 함수를 부르기만 합니다. **"안 들어갔다"고
오판할 뻔했습니다.**

### 5-5. 사람과 에이전트가 이 작업트리를 공유합니다

2026-09-04 하루에 **세 번** 부딪혔습니다. `pull.ff only` 는 pull만 막고
checkout은 못 막습니다.

긴 작업(빌드→골든→회귀)을 시작하기 전에 **다른 사람이 이 기계를 쓰는지
확인**하십시오. 중간에 브랜치가 바뀌면 잘못된 이미지로 골든을 뽑습니다.

---

### 5-6. 노드 기동 뒤 **첫 재생은 버리십시오**

같은 bag·같은 이미지인데 **노드를 새로 띄운 뒤 첫 재생만 프레임을
잃습니다.** 두 번째부터는 잃지 않습니다.

같은 A1 이 1회차 516·569, 그다음 589 였습니다. **손실 크기는 일정하지
않습니다**(20 ~ 78). 기전은 규명되지 않았습니다.

그래서 **채집·회귀·측정 전부 한 번 돌리고 버린 뒤** 두 번째부터 씁니다.
첫 재생으로 골든을 뽑으면 손실이 든 창에서 뽑는 것이고, 첫 재생으로 회귀를
돌리면 실측 창이 좁아져 `누락` 위험이 커집니다.

> **운영 규칙으로 확정됐습니다**(#185). 절차·관측 횟수·근거는
> [`phase2-gate.md` §①](phase2-gate.md) 「노드 기동 뒤 첫 재생은 버립니다」가
> 소유합니다 — **여기 숫자를 다시 적지 않습니다.** M4d 원문 안에서도 셈이
> 둘이라(§7 「10개 중 9개」, §8 「열둘 중 여섯」), 세 번째 셈을 만들면 어느
> 것이 맞는지 알 수 없게 됩니다.

### 5-7. 측정 중에 다른 것을 켜지 마십시오

처리 지연 p95 를 재면서 0.5초 간격으로 `nvidia-smi` 샘플러를 같이 돌렸더니
**22.794 ms** 가 나왔습니다. 샘플러 없이 다시 재니 **19.338 ms** 였습니다.
**3.5 ms 를 측정 도구가 만들었습니다.**

VRAM 과 지연을 한 번에 재려다 생긴 일입니다. **따로 재십시오.**

### 5-8. 이미지 태그를 재사용하면 이전 이미지가 사라집니다

`docker compose build vision` 은 `rokey_p2_b2-vision:latest` 를 덮습니다.
이전 이미지는 dangling 으로도 남지 않고 **사라집니다.**

2026-09-04 에 `0ec489934e79` 를 그렇게 잃었고, 그 이미지의 동작을 다시
재려고 같은 커밋을 **다시 구워야** 했습니다. 다시 구운 것은 복제가
아닙니다 — 베이스·apt·pip 가 그 사이 바뀔 수 있습니다.

**나중에 되돌아가서 비교할 이미지라면 먼저 별도 태그를 다십시오.**

```bash
docker tag rokey_p2_b2-vision:latest rokey_p2_b2-vision:<커밋 짧은 해시>
```

### 5-9. 새 셸은 `LOCALHOST` 가 아닙니다

`~/.bashrc` 가 ROS env 를 셋 export 하고 있어서 **아무것도 안 해도 도메인
60·CycloneDDS 로 붙습니다.** 그래서 「환경이 이미 맞다」고 착각하기 쉽습니다.

```console
$ bash -lc 'echo $ROS_DOMAIN_ID $RMW_IMPLEMENTATION $ROS_AUTOMATIC_DISCOVERY_RANGE'
60 rmw_cyclonedds_cpp SUBNET
```

**네 번째가 다릅니다.** compose 는 `LOCALHOST` 로 띄우는데 로그인 셸은
`SUBNET` 입니다. 호스트에서 ROS 노드를 띄울 때는 직접 export 하십시오.

```bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
```

XML 이 `lo` 에 묶여 있어 실제 범위는 어차피 좁지만, 저장소가 이것을 **두
번째 자물쇠**로 규정합니다. 호스트만 다르면 나중에 원인 판별이 흐려집니다.

**`~/.bashrc` 를 고쳐 바꾸지 마십시오** — 다른 팀원 세션과 다른 프로젝트가
같은 셸을 씁니다. 셸 단위로만 export 합니다.

`CYCLONEDDS_URI` 가 저장소 파일이 아니라 `~/.config/cyclonedds/cyclonedds.xml`
을 가리키는 것은 **의도된 분리**입니다(`web-ros.md` §4-1). 두 파일의 실질
설정은 같습니다 — 홈 판본을 저장소 판본으로 덮지 마십시오.

### 5-10. 이 세션에서 `sudo` 는 안 됩니다

암호를 요구하고 비대화형이라 넣을 수 없습니다. `NOPASSWD` 항목도 없습니다.

```console
$ sudo -n true
sudo: a password is required
```

**권한 문제가 아니라 입력 경로 문제입니다.** 승인을 받아도 실행되지
않습니다. root 가 필요한 작업(udev 규칙 설치 등)은 **사람에게 한 줄을
넘기십시오.** Claude Code 터미널에서는 `!` 접두사로 실행합니다.

```
! sudo scripts/host-setup.sh setup
```

### 5-11. `rs-enumerate-devices` 는 두 군데서 막힙니다

카메라 이미지에 있지만 **`PATH` 에 없습니다.** `/opt/ros/jazzy/bin` 이라
`setup.bash` 를 먼저 source 해야 합니다. 안 하면
`executable file not found` (exit 127) 입니다.

그리고 **`-v /dev/bus/usb` 만 주면 `No device detected. Is it plugged in?`**
입니다. librealsense 가 v4l2 경로도 쓰므로 `/dev/video*` 와 `/dev/media*` 를
같이 줘야 합니다. **`/dev` 전체를 마운트하지 마십시오** — `compose.yaml`
주석이 다른 USB 장치까지 reset 될 수 있다고 금지합니다.

```bash
docker run --rm \
  --device /dev/video0:/dev/video0 ... --device /dev/media0:/dev/media0 ... \
  --device-cgroup-rule='c 189:* rmw' -v /dev/bus/usb:/dev/bus/usb \
  --entrypoint bash rokey_p2_b2-camera -lc \
  'source /opt/ros/jazzy/setup.bash && rs-enumerate-devices -o'
```

### 5-12. `robot_control_node` 는 pid 가 둘입니다

`ros2 run` 래퍼와 실제 노드가 별도 프로세스입니다. **`kill -INT` 를 래퍼에만
보내면 노드가 그래프에 남습니다.**

```bash
pgrep -af robot_control_node       # 둘 다 나온다
kill -INT <래퍼> <노드>
ros2 node list                     # 사라졌는지 확인
```

`launch` 로 띄운 bringup 은 반대입니다 — `kill -INT` 한 번이면 에뮬레이터
컨테이너까지 회수합니다. **`SIGKILL` 을 쓰면 컨테이너가 남습니다.**

### 5-13. 웹 API 는 `172.17.0.1:8000` 입니다

`compose.yaml:137` 이 `--host ${API_BIND_HOST:-172.17.0.1}` 입니다.
`network_mode: host` 라 `0.0.0.0` 은 교육장 공유 LAN 까지 열리고,
`127.0.0.1` 은 bridge 의 frontend 가 프록시할 때 막힙니다.

**`curl http://127.0.0.1:8000/...` 은 코드 `000` 을 냅니다** — 서버가 죽은
것이 아닙니다.

```bash
curl -s -H "X-View-Token: $VT"     http://172.17.0.1:8000/api/robot
curl -s -H "X-Operator-Token: $OT" http://172.17.0.1:8000/api/robot/commands \
     -H 'Content-Type: application/json' \
     -d '{"command_id":"<필수>","kind":"home"}'
```

`command_id` 는 **필수**입니다. 빠지면 422 이고 로봇에는 아무것도 가지
않습니다.

### 5-14. 가상 로봇의 기동 자세는 특이점입니다

`mode:=virtual` 로 띄우면 관절이 전부 `0.0` 이고, 그 자세에서 컨트롤러가
특이점을 보고합니다.

```console
[WARN] [dsr_controller2]:  param : NOT pass in singular, singluar_value_limit = 0.020769, current_sv = 0.000000
```

**task-space `jog` 가 거기서 시작되지 못합니다.** 거리와 무관하게
`jog did not reach the requested distance` 로 실패하고 `tcp` 가 움직이지
않습니다.

#### 벗어나는 법 — `move_joint` 서비스

`bringup.launch.py --show-args` 에 **초기 자세 인자가 없습니다.** 대신 DSR
자체 서비스로 옮깁니다. **제어 평면 allowlist(`home`·`jog`·`stop`·
`emergency_stop`)가 아니라 시험 준비입니다.**

```bash
ros2 service call /dsr01/dsr_controller2/motion/move_joint dsr_msgs2/srv/MoveJoint \
  "{pos: [0.0, 0.0, 90.0, 0.0, 90.0, 0.0], vel: 30.0, acc: 30.0, time: 0.0, \
    radius: 0.0, mode: 0, blend_type: 0, sync_type: 0}"
```

옮긴 뒤 `grep -c 'NOT pass in singular'` 가 늘지 않으면 벗어난 것입니다.
그 자세에서 `jog` 는 **실제로 움직입니다**(다만 §5-18).

**`home` 이 이미 home 인 상태에서는 0.01초 no-op 입니다.** 왕복을 재려면
먼저 이 서비스로 떼어놓으십시오.

### 5-15. pull 이 untracked 파일에 막히면 **먼저 대조하십시오**

같은 파일이 `main` 에 들어오면 pull 이 거부됩니다.

```console
error: The following untracked working tree files would be overwritten by merge:
	<경로>
```

**지우기 전에 같은 내용인지 확인합니다.** 남의 작업일 수 있습니다.

```bash
diff <(git show origin/main:"<경로>") "<경로>" && rm "<경로>"
```

다르면 지우지 말고 그 사람에게 물어보십시오.

### 5-16. `robot_control_node` 를 재시작하면 `web-api` 도 재시작하십시오

안 하면 **웹이 죽은 노드의 마지막 관측을 계속 내보냅니다.** 오류가 아니라
`link: connected` · `motion: idle` 인 정상 화면이라 눈으로는 못 잡습니다.

가리는 법은 토픽과 웹을 나란히 보는 것입니다.

```bash
ros2 topic echo --once /rokey/robot/snapshot --field revision   # 오르는가
curl -s -H "X-View-Token: $VT" http://172.17.0.1:8000/api/robot  # 같이 오르는가
```

두 값이 갈리면 `docker compose restart web-api` 입니다.

> **`docker compose up -d web-api` 로는 안 풀립니다.** 이미지가 그대로면
> compose 가 컨테이너를 재생성하지 않아 게이트웨이가 죽은 값을 계속
> 들고 있습니다. 2026-09-05 M10 준비에서 `up -d` 를 치고도 웹 2868 /
> 토픽 518 이었습니다. **`restart` 여야 합니다.**

**「영구히 안 붙는다」가 아닙니다.** 게이트웨이는 낮은 `revision` 을 낡은
재발행으로 버리고, 새 카운터가 죽은 값을 넘으면 스스로 회복합니다.
**창의 폭 = 죽은 `revision` ÷ 발행률** 이라 **노드가 오래 살았을수록
길어집니다** — 한 시간 돌던 노드면 창도 약 한 시간입니다. 재시작은 그
창을 건너뛰는 수단입니다.

### 5-17. `ok: true` 가 「로봇이 갔다」는 뜻이 아닙니다

`home` 은 `dsr.py` 에서 **완료를 기다리지 않습니다.** 호출 반환값만 보고
`move_home completed` 를 냅니다. `jog` 에는 도달 폴링 루프가 있고 `home`
에는 없습니다.

**응답 시간을 이동 시간으로 적지 마십시오.** 2026-09-04 실측입니다 —
특이점을 벗어난 자세에서 `home` 이 **0.014초에 `ok`** 를 냈고, 로봇은
**그 뒤 4.3초 동안** 움직였습니다.

```console
{"ok":true,"message":"move_home completed"}   time_total=0.005486s
  t=+0.42s  motion=moving  joints=[0.0, 0.0, 89.6, ...]
  t=+4.76s  motion=idle    joints=[0.0, 0.0,  0.0, ...]
```

**끝났는지 보려면 응답이 아니라 `motion` 이 `idle` 로 돌아오는 것을
보십시오.**

> 그 `idle` 이 거짓일 수 있는 경우가 둘 있습니다 — **5-22**.

### 5-18. `jog` 중에는 웹이 `idle` 로 보입니다

`jog` 가 도는 동안 `revision` 이 멈추고 `motion` 이 `idle` 입니다. 로봇은
실제로 움직이고 있습니다 — 끝난 뒤에 한 번에 반영됩니다.

```console
  t=+0.00s  rev=1414  idle  z=454.6
  t=+0.68s  rev=1415  idle  z=454.6      ← jog 진행 중
  t=+0.92s  rev=1418  idle  z=484.1      ← 끝난 뒤 한 번에
```

`home` 때는 `moving` 이 보입니다. **`jog` 구간에 찍은 화면을 근거로 쓰지
마십시오.**

같은 구간에서 `jog` 는 요청 `1.0` 에 실제 `29.6` 을 움직이고도
`503 jog did not reach the requested distance` 를 냅니다. **움직였는데
실패로 보고합니다.**

### 5-19. `ROKEY_MOTION_RESULT_TIMEOUT_SECONDS` 는 지금 아무것도 지키지 않습니다

`home` 이 0.01초에 응답하므로 **기다리는 구간이 없습니다.** 값을 1초로
낮춰도 발동하지 않습니다(2026-09-04 실측).

**그 값을 근거로 「20초 안에 정지한다」 같은 문장을 쓰지 마십시오.**
값을 정하기 전에 **「무엇을 기다릴 것인가」** 가 먼저입니다.

### 5-20. 속성이 **어디에 있는지**까지 보십시오 — udev `ATTRS{}`

udev 는 한 규칙 안의 `ATTRS{}` 를 **같은 하나의 부모**에서 전부 찾습니다.
값이 존재한다는 것과 **한 규칙에서 같이 쓸 수 있다는 것은 다릅니다.**

```console
$ man 7 udev
       ATTRS{filename}
           ... If multiple ATTRS matches are specified, all of
           them must match on the same device.
```

D435i 실측입니다.

```console
$ udevadm info -a -n /dev/video4 | grep -E 'looking at|ATTR\{index\}|ATTRS\{bInterfaceNumber\}|ATTRS\{idVendor\}'
  looking at device '.../2-2/2-2:1.3/video4linux/video4':
    ATTR{index}=="0"
  looking at parent device '.../2-2/2-2:1.3':
    ATTRS{bInterfaceNumber}=="03"
  looking at parent device '.../2-2':
    ATTRS{idVendor}=="8086"
```

`bInterfaceNumber` 와 `idVendor` 가 **다른 부모**입니다. 둘을 한 규칙에
쓰면 **영원히 안 걸립니다.** 2026-09-04 #214 가 그렇게 되어 심링크가 하나도
생기지 않았습니다.

`ENV{}` 는 장치 자신에 붙으므로 부모 충돌이 없습니다 —
`ENV{ID_VENDOR_ID}`·`ENV{ID_MODEL_ID}`·`ENV{ID_USB_INTERFACE_NUM}`
(`usb_id` 빌트인이 채웁니다).

**`udevadm verify` 통과는 매칭을 보장하지 않습니다.** 문법만 봅니다.
**검증은 `ls -l /dev/video-rs-*` 입니다.**

### 5-21. 측정 스크립트가 무엇을 안 재는지 읽으십시오

`scripts/measure/estop_entry.py` 는 JSON 에 `runtime_stop_budget_s: 30.0`
과 `adapter_estop_budget_s: 2.0` 을 냅니다. **그건 ADR 숫자를 옮겨 적은
것이고 측정값이 아닙니다.** docstring 이 그렇게 명시합니다.

- **SIGTERM 종료 시간은 이 스크립트가 재지 않습니다.** 따로 재십시오
  (`docker compose stop web-api` 소요, 2026-09-05 실측 0.54초)
- **`emergency_stop_ms` 는 HTTP 왕복입니다.** 「어댑터가 로봇을 세웠다」가
  아닙니다 — docstring 이 못박습니다

### 5-22. 화면의 `idle` 을 「로봇이 섰다」로 읽지 마십시오

**5-17 이 「끝났는지 보려면 `motion` 이 `idle` 로 돌아오는 것을 보라」고
적었는데, 그 `idle` 이 거짓일 수 있는 경로가 둘 있습니다**(5-16, 5-18).
둘은 원인이 다른데 **화면에서는 똑같이 보입니다.**

| | 언제 | 화면 | 어디에 적혀 있나 |
| --- | --- | --- | --- |
| ① 명령이 도는 중 | `jog` 실행 구간 | `revision` 이 서고 `motion` 이 `idle` | 5-18 · [M9-d 기록](../../inbox/주제/마스터PC-작업기록/2026-09-04_2120_M9d-특이점-이탈-home실측-splitbrain.md) |
| ② 노드를 재시작한 뒤 | 창(`죽은 revision ÷ 발행률`) 안 | 죽은 인스턴스의 `link: connected` · `motion: idle` | 5-16 |

**둘 다 「관측이 멈춘 것」이지 「로봇이 선 것」이 아닙니다.**

기전은 [ADR 0005 초안](../adr/0005-stop-failure-branches.md)에 적혀 있습니다.
①은 **M9-e(09-05 13:09, [기록](../../inbox/주제/마스터PC-작업기록/2026-09-05_1309_M9e-jog중-snapshot-hz.md))가 실측으로 확정했습니다** — `jog` 구간에
`/rokey/robot/snapshot` 발행이 멈춥니다(간격 최대 0.701초, 평소 0.101초, 응답
뒤 10 Hz 복귀). 원인은 `observe()` 가 `jog` 의 폴링 루프가 쥔 락을 비차단으로
잡다 실패해 그 주기의 발행을 건너뛰는 것입니다. 고칠지 이 수칙으로 둘지는
결정 큐 4번이고, 그 전까지 이 절이 수칙입니다.

#### 무엇으로 확인하나

**②는 가릅니다.** 토픽과 웹의 `revision` 을 나란히 봅니다(5-16 의 명령).
갈리면 창 안입니다.

**①은 그 방법으로 못 가릅니다.** 이 경우는 노드가 발행을 아예 멈추므로
**토픽과 웹이 나란히 멈춰 서로 일치합니다.** 「일치하니 정상」으로 읽힙니다.

**우리 노드를 거치지 않는 값이 하나 있습니다.**

```bash
ros2 topic echo --once /dsr01/joint_states --field position
```

`/dsr01/joint_states` 는 **DSR 컨트롤러가 직접 발행**합니다 —
`/rokey/robot/snapshot` 과 달리 우리 노드의 `observe()` 도, 어댑터의
`revision` 캐시도 거치지 않습니다. **여기서 값이 변하면 로봇은 움직이는
중이고, 웹 화면이 무엇을 보여 주든 상관없습니다.**

> **판정 근거로 쓸 때는 이쪽을 적으십시오.** 「멈춰 있었다」를 웹 화면으로
> 적으면 위 둘 중 어느 것이었는지 나중에 가릴 수 없습니다.

### 5-23. 기동 **전에** 고아 노드를 확인하십시오

bringup 을 패턴으로 죽이면 자식이 살아남아 사용자 systemd 로 재부모화됩니다.
`ros2 node list` 에는 같은 이름이 둘 보이고, 09-09 에는 그 잔재가 `/dsr01/dsr_api`
를 쥐고 있어 `robot_control_node` 가 `_bind_dsr()` 에서 멈췄습니다(2회 재현).
**`ros2 node list` 는 중복을 보여주지만 어느 pid 를 죽여야 하는지는 안 알려줍니다.**

```bash
python3 scripts/ros_orphans.py            # 무엇이 남았나 (읽기만)
python3 scripts/ros_orphans.py --check    # 고아가 있으면 exit 1 — 기동 게이트
python3 scripts/ros_orphans.py --kill     # 그 pid 만 TERM → (5초) → KILL
ros2 node list                            # 같은 이름이 둘이 아닌지 눈으로
```

셋 다 맞을 때만 고릅니다 — ⑴ 같은 노드 실행 파일이 둘 이상 ⑵ 그중 오래된 쪽
⑶ 부모가 살아 있는 `ros2 launch`/`run` 이 아님. 혼자 도는 노드, 살아 있는 launch
의 자식, 가장 최근 것은 **고르지 않습니다.**

**`pkill -f` 로 대신하지 마십시오** — 09-09 에 자기 셸을 세 번 물었습니다(§5-12
와 [레슨런 §I-2](../lessons/master-pc.md)). `pgrep -x` 도 아닙니다(`comm` 15자 절단).
**빈 목록은 성공이 아니라 「죽일 것이 없었다」로 읽습니다**([§I-1](../lessons/master-pc.md)).

### 5-24. 회차 전 점검은 한 줄로 — `scripts/preflight.sh`

09-09 에 회차를 막은 것은 넷 다 로봇 앞단이었습니다 — 8커밋 뒤처진 트리, 고아
노드 이름 충돌, 재기동으로 사라진 그리퍼 임계값, 노드보다 오래된 `web-api`.
넷 다 30초면 보이는데 손으로 확인하다 빠뜨렸습니다.

```bash
scripts/preflight.sh          # 검사만. 아무것도 바꾸지 않는다
scripts/preflight.sh --fix    # 고아 정리 · web-api 재시작 · main fast-forward
```

보는 것: 작업트리가 `main` 인지·`origin/main` 과 같은지·깨끗한지 · 고아 노드 ·
bringup 과 노드 넷의 생존 · **노드 이름 중복** · `param get` 응답(데드락 감별) ·
그리퍼 임계값 · `joint_states`·`detections` 주기 · 컨테이너 · **`web-api` 가
`robot_control_node` 보다 나중에 떴는지**(5-16).

**로봇은 움직이지 않습니다.** [§9 리셋](../../inbox/주제/마스터PC-작업기록/2026-09-09_1200_T-SAFE-R1-R4-실기.md)
의 3단계 `home` 은 통전·이동이라 **사람이 칩니다** — 이 파일이 그 말을 대신하지
않습니다. 통과 뒤에 치십시오.

기본이 읽기 전용인 이유는 이 기계를 여러 세션이 공유하기 때문입니다. 남이 회차
도중일 수 있어서 `--fix` 를 명시할 때만 상태를 바꿉니다.

## 6. 판정할 때

### 측정 대상과 판정 근거를 혼동하지 마십시오

- **`val` 숫자로 성패를 판단하지 않습니다.** 근접 단일 도구 세트라 구
  모델도 0.99였습니다. 판정은 `test` split(실기 작업 시야)입니다
- **골든의 라벨은 정답이 아닙니다.** 회귀 검사가 보는 것은 "같은 입력 →
  같은 출력"이고, `model_version` 이 바뀌면 재생성 대상입니다
- **합격 규칙은 이 문서가 정하지 않습니다.**
  [`project-brief.md`](../planning/project-brief.md) 소관입니다. 측정값만 남깁니다

### 잘못된 경로로 판정하지 마십시오

2026-09-03에 `image_transport` 의 compressed JPEG로 모델을 평가해
**"모델이 동작하지 않는다"** 고 보고했습니다. `detection_node` 가 쓰는 것은
raw 입니다. 같은 프레임을 raw로 재면 결과가 달랐습니다.

> **파이프라인이 실제로 쓰는 경로로 재십시오.**

### 표본 크기를 같이 적으십시오

`wide_val` 은 4장, 클래스당 4개입니다. 배포 시야를 재는 유일한 수단이라
만든 것이지 통계적으로 충분하지 않습니다. **클래스별 순위를 그 숫자로
확정하지 마십시오.**

---

## 7. 레슨런 — 왜 이 절차들이 생겼나

| 무엇 | 몇 번 | 무엇이 바뀌었나 |
| --- | --- | --- |
| 낡은 이미지로 기동 | **4회** | 빌드 전후 지문 대조, 생성 시각 > 커밋 시각 확인 |
| 브랜치 체크아웃 충돌 | **3회** | 작업트리 `main` 고정, 임시 worktree 기록, 조건과 한 명령으로 묶기 |
| 잘못된 경로로 측정 | 1회 | 파이프라인이 쓰는 경로로 재기 |
| 고아 GPU 프로세스 | 1회 | 백그라운드 작업 종료 확인 |
| 과하게 잡은 선행 조건 | 1회 | 조건은 실제로 막는 것만. 틀린 조건은 잘못된 정보다 |
| 기계 기준 오독 | 1회 | 도메인은 그래프를 가른다 |
| 측정 도구가 측정값을 바꿈 | 1회 | VRAM 과 지연을 따로 잰다 (§5-7) |
| 되돌아갈 이미지를 태그 재사용으로 잃음 | 1회 | 비교할 이미지는 먼저 별도 태그 (§5-8) |
| 기록에 출력 세 줄만 옮김 | 1회 | 하네스 「토픽 수신 요약」 전체를 남긴다 |
| 환경이 맞다고 착각 | — | 새 셸은 `LOCALHOST` 가 아니다 (§5-9) |
| 시각을 확인 안 하고 `Created` 를 읽음 | 1회 | 이미지 시각을 읽기 전에 `date` 를 친다 |
| 응답 성공을 동작 완료로 읽음 | — | `ok` 와 「도달」은 다르다 (§5-17) |
| 「잴 수 없다」로 닫음 | 1회 | 수단이 다른 계층에 있었다 — `move_joint` (§5-14) |
| 값만 보고 「맞다」고 단정 | 1회 | 그 값을 **어디서 찾는지**까지 본다 (§5-20) |

공통점이 하나 있습니다. **전부 "에러 없이 조용히 틀리는" 종류입니다.**
화면은 멀쩡하고 명령은 exit 0을 냅니다. 그래서 절차가 "무엇을 확인한다"가
아니라 **"확인과 실행을 분리하지 않는다"** 쪽으로 갔습니다.

점검 항목을 늘리는 것으로는 안 됩니다 — **점검은 잊히고 정책은 안
잊힙니다.** 01:30 사고 때 "기동 전 점검 항목"을 추가했는데, 그것이 틀린
대응이었다는 것을 09:52에 같은 사고를 또 겪고 알았습니다.

---

## 8. 이 기계의 상태

여기 적지 않습니다 — 같은 숫자가 문서 둘에 갈라지면 어느 쪽이 맞는지 알 수
없게 됩니다. 13:00 스냅샷을 적어 뒀다가 15:58 에 모델이 바뀌면서 그 표가
바로 낡았습니다.

**[`master-pc-status.md`](master-pc-status.md)** 를
보십시오. 현재 `model_version`, 이미지 ID, 판정 상태, 열려 있는 것,
되돌림 지점이 거기 있습니다. 미결 항목도 그쪽과
[`master-pc-housekeeping.md`](master-pc-housekeeping.md)(홈 정리)에 있습니다.

이 런북은 **절차**이고 그 문서가 **상태**입니다.
