# 2026-09-05 14:27 — T22 DoD: camera 이미지에 `frame_health.py` — **healthy, `age=0.027s … ok`** (camera `f69ce862f5e3`(#250 head `fb4714c`) · vision `73db175d212b` · main `f4663b1`)

| 항목 | 값 |
| --- | --- |
| 실행 | 마스터 PC(`rokey-mst2`), 맥마클2(Claude Code). 부관 지시(14:30) — 원클 #250 본문의 DoD 블록 그대로 |
| 빌드 출처 | **#250 head `fb4714c`** 를 임시 detached worktree 로 받아 **`docker compose -p rokey_p2_b2`** 로 같은 프로젝트에 구움(PRE = POST). 마스터 작업트리는 `main f4663b1` 그대로. `.env` 는 사본을 worktree 에 넣었다가 지움 |
| **판정** | **통과 — #250 머지 조건 충족.** 재생성 20초 뒤 `Up (healthy)`, 검사 로그 `frame_health: /camera/camera/color/image_raw age=0.027s max-age=3s ok`(exit 0), 45초 뒤 `age=0.028s ok`, failing 0. **`stale` 없음** |
| 뜻 | stamp 가 **시스템 시각 도메인**이라는 [M11-f](2026-09-05_1313_M11f-camera-프레임.md) WARN 의 전제가 실기에서 맞다 — 나이 27~28 ms. 값(`--max-age 3`)은 건드리지 않았다 |
| 이미지 | camera `3753eecda0d0`(09-02 16:24) → **`f69ce862f5e3`**(09-05 14:27, `/opt/rokey/frame_health.py` 5,233 bytes). 옛것은 `rokey_p2_b2-camera:0902-1624` 태그로 보존 |
| 건드리지 않은 것 | `vision`·`web-api`·stream(재생성은 camera 뿐) → `depth_scale` 런타임 주입 0.001 유지 |

---

## 1. 빌드 — #250 브랜치, 같은 프로젝트 이름

`main` 에 아직 없는 코드로 굽는 방법: worktree 를 #250 에 두고 `-p rokey_p2_b2` 를 준다. 이름을 안 주면 compose 가 디렉터리 이름으로 딴 프로젝트를 만들어 **다른 이미지·다른 컨테이너**가 생긴다.

```console
$ git worktree add --detach <임시> origin/claude/t22-frame-health && cp .env <임시>/.env
PRE  worktree fb4714c (#250 head)  master main f4663b1
$ docker compose -p rokey_p2_b2 --profile camera build camera
  build exit=0  14:27:18
POST worktree fb4714c
  camera: 3753eecda0d0 → f69ce862f5e3
$ docker run --rm --entrypoint bash rokey_p2_b2-camera:latest -lc 'ls -l /opt/rokey/frame_health.py'
-rw-rw-r-- 1 root root 5233 Sep  5 05:27 /opt/rokey/frame_health.py
```

## 2. 재생성과 판정 — 본문 블록 그대로

```console
$ docker compose -p rokey_p2_b2 --profile camera up -d camera
   Container rokey_p2_b2-camera-1 Recreated → Started        # dds-check 는 통과 뒤 Exited
$ sleep 20 && docker compose --profile camera ps camera
  rokey_p2_b2-camera-1   rokey_p2_b2-camera   camera   Up 20 seconds (healthy)
$ docker inspect rokey_p2_b2-camera-1 --format '{{json .State.Health.Log}}' | python3 -m json.tool | tail -20
[
    {
        "Start": "2026-09-05T14:27:45.224355854+09:00",
        "End": "2026-09-05T14:27:45.858914818+09:00",
        "ExitCode": 0,
        "Output": "frame_health: /camera/camera/color/image_raw age=0.027s max-age=3s ok\n"
    }
]
(45초 뒤)  status=healthy failing=0
  14:28:00 exit=0 frame_health: /camera/camera/color/image_raw age=0.028s max-age=3s ok
```

검사 한 번에 0.63 s(Start→End) — `rclpy` 초기화와 첫 메시지 대기가 그 안에 든다.

## 3. 재생성 뒤 스택

```console
$ ros2 topic hz /camera/camera/color/image_raw (5초)   → average rate: 29.977
$ ros2 topic hz /rokey/detections (5초)                → average rate: 29.961
$ ros2 param get /detection_node depth_scale           → 0.001                # vision 무변경
$ docker compose --profile camera ps
  camera   Up About a minute (healthy)   web-api  Up 25 minutes (healthy)   vision  Up 25 minutes
```

## 판정

- 결과: **healthy, `age=0.027s ok` — #250 머지 조건 충족.** 원문은 [#250 코멘트](https://github.com/jaebeom/ROKEY_P2_B2/pull/250)에도 같은 내용
- 무엇을 보고: `docker compose ps` 의 `(healthy)`, `State.Health.Log` 원문 둘, 재생성 뒤 hz
- 정하지 않는 것: 카메라가 실제로 멈췄을 때 이 검사가 `stale` 로 잡는가(미시험 — 케이블을 뽑을 수단이 없다)

## 다음 사람에게

1. #250 이 머지되면 `main` 의 `camera.Dockerfile` 과 떠 있는 이미지(`f69ce862f5e3`)가 같은 코드다. 그 전에 `main` 에서 `--profile camera build` 를 치면 **다시 `frame_health.py` 없는 이미지**가 된다 — 머지 뒤에만 굽는다.
2. `main` 에 없는 브랜치로 이미지를 굽는 방법은 §1 — `-p rokey_p2_b2` 를 빼먹으면 딴 프로젝트가 생긴다.
