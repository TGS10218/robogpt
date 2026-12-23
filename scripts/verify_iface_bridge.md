# T-IFACE-BRIDGE — 마스터 PC 검증 체크리스트

이 세션(클라우드)은 마스터 PC가 아니다. **로그 원문을 여기에 붙이지 않는다.**
마스터(클로드N)가 아래를 돌리고, 출력은
[`inbox/주제/마스터PC-작업기록/`](../inbox/주제/마스터PC-작업기록/README.md)
형식으로 남긴다.

인덱스: [`system_interfaces.md` @`37e67a3`](https://github.com/jaebeom/ROKEY_P2_B2/blob/37e67a3/docs/architecture/system_interfaces.md) §1·§3.
와이어 정본: [`shared/bridge-types.ts`](../shared/bridge-types.ts).
**새 HTTP 경로·`.srv` 수정·`compose.yaml` 에 foxglove·관제를 `:8765` 로 옮기기는 이 표의 범위가 아니다.**

시작 선언(런북): `whoami; hostname; git -C ~/ROKEY_P2_B2 log --oneline -1` 과
`ros2 node list` · `docker ps`. 작업트리는 `main` 고정.

---

## 0. 두 평면

| 평면 | 무엇을 보는가 | 무엇을 하지 않는가 |
| --- | --- | --- |
| **제품** | Next `:3000` → FastAPI `WS /api/ws/telemetry` + MJPEG `GET /stream/{slug}` | rosbridge `op`, Foxglove `:8765`, WebRTC, `call_service` |
| **진단** | 호스트 `foxglove_bridge` `ws://localhost:8765` (compose 밖, 4인 합의 대기) | 웹 관제 대체, 클릭 파지 성공을 T-REACH 로 읽는 것 |

`FORBIDDEN_BRIDGE_OPS` (`advertise` / `publish` / `call_service` / `subscribe` /
`unsubscribe` / `op` / `webrtc-offer` / `rosbridge`) 를 제품 소켓에 열지 않는다.

---

## 1. 제품 소켓 (DoD 1)

토큰 값을 기록에 적지 않는다. `.env` 에서 이름만 읽는다.

```bash
# 저장소 루트. 값을 echo 하지 말 것.
test -n "${ROKEY_VIEW_TOKEN:-}" || { set -a; . ./.env; set +a; }
test -n "$ROKEY_VIEW_TOKEN" && test -n "$ROKEY_OPERATOR_TOKEN"

export API="${API_BIND_HOST:-172.17.0.1}:8000"
```

### 1-1. 경로와 주기

```bash
# 헤더 인증 → 푸시. 첫 프레임에 type 필드가 있으면 실패(봉투는 TelemetryPayload).
python3 - <<'PY'
import json, os, urllib.request
from websocket import create_connection  # 없으면: python3 -m pip install websocket-client
api = os.environ.get("API", "172.17.0.1:8000")
token = os.environ["ROKEY_VIEW_TOKEN"]
ws = create_connection(
    f"ws://{api}/api/ws/telemetry",
    header=[f"X-View-Token: {token}"],
)
raw = ws.recv()
ws.close()
msg = json.loads(raw)
assert "type" not in msg, msg.keys()
assert "revision" in msg and "runtime" in msg and "robot" in msg
assert msg["robot"]["link"] in {"disconnected", "connected", "stale", "error"}
assert msg["robot"]["link"] != "ok"
print("ok: path=/api/ws/telemetry keys=", sorted(msg.keys()), "link=", msg["robot"]["link"])
PY
```

`websocket-client` 가 없으면 브라우저 관제 화면의 개발자 도구에서
소켓 URL이 **`/api/ws/telemetry`**(same-origin `:3000`) 인지, 푸시 JSON에
`robot.link` 가 있는지만 본다. **`ws://localhost:8765` 가 관제 소켓이면 실패.**

기대: 약 **2 Hz**(0.5 s). 30 Hz DetectionArray 직결이 아니다.

### 1-2. stale = `robot.link`

heartbeat 초 숫자를 웹이 지어 stale 로 그리지 않는다.
서버 필드: `HEARTBEAT_ON_WIRE.field = robot.link`, 값 `"stale"`.
명령 거절: HTTP **503** `telemetry_stale`.

관측이 끊긴 창에서(노드 정지 또는 stale 창 경과):

```bash
curl -sS -o /tmp/stale-cmd.json -w "%{http_code}\n" \
  -H "X-Operator-Token: ${ROKEY_OPERATOR_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"command_id":"qa-stale","kind":"home"}' \
  "http://${API}/api/robot/commands"
python3 -c "import json; b=json.load(open('/tmp/stale-cmd.json')); print(b.get('code'), b.get('ok'))"
```

기대: 본문 `code=telemetry_stale`, 소켓은 열린 채 `robot.link=stale`.
소켓 close 가 emergency_stop 이 아니다.

### 1-3. 정지 = `POST /api/runtime/stop`

```bash
curl -sS -D - -o /tmp/runtime-stop.json \
  -H "X-Operator-Token: ${ROKEY_OPERATOR_TOKEN}" \
  -X POST "http://${API}/api/runtime/stop"
python3 -c "import json; print(json.load(open('/tmp/runtime-stop.json')))"
```

기대: 경로가 `/api/runtime/stop`. HTTP 200 만으로 팔이 섰다고 쓰지 않는다
(ADR 0005). 관측은 같은 WS 의 `robot` / `runtime`.
`ESTOP_ON_WIRE.websocketEvent` 는 `null`.

### 1-4. `FORBIDDEN_BRIDGE_OPS` — 인증 뒤에도 명령이 되지 않음

제품 소켓은 서버 푸시만. 클라가 `op` / `advertise` / `call_service` 를내면
구현은 프레임을 버리고 **close 1008**. REST 없이 모션이 나가면 실패.

`websocket-client` 없이 브라우저 콘솔:

```javascript
// 관제 페이지에서, 이미 연 소켓이 아니라 새 소켓
const ws = new WebSocket(`${location.origin.replace('http','ws')}/api/ws/telemetry`);
ws.onopen = () => ws.send(JSON.stringify({type:'auth', view_token: '…'}));
ws.onmessage = () => {
  ws.send(JSON.stringify({op:'advertise', topic:'/rokey/robot/command'}));
};
ws.onclose = (e) => console.log('close', e.code);
```

기대: `close === 1008`. 팔이 움직이지 않음. `POST /api/robot/commands` 가 아니면
허용 목록 명령이 안 나감.

### 1-5. 규격에 없는 HTTP — 구현하지 않음

[`web-ros.md`](../docs/architecture/web-ros.md) §2-3 표에 `GET /api/camera/snapshot`
이 있다. [`shared/openapi.yaml`](../shared/openapi.yaml) 과 `create_app` 에는 **없다.**
브릿이 경로를 발명하지 않는다. 넣으려면 아키텍트의 `shared/` PR 이 먼저다.

```bash
# 기대: openapi 에 경로 없음. 구현도 없음 → 404 이거나 라우트 없음.
curl -sS -o /dev/null -w "%{http_code}\n" "http://${API}/api/camera/snapshot"
```

---

## 2. 세 서비스 타입 (DoD 2) — `.srv` 를 고치지 않음

WARN `package 'rokey_p2_interfaces' not found` / `Failed to add service` 가
남으면 **IDL이 없는 것이 아니라 source 순서**다. 저장소
`ros2/rokey_p2_interfaces/` 의 세 `.srv` 를 이 회차에서 고치지 않는다.

마스터 PC 오버레이 관례: `~/rokey_p2_ws` (`ros2/` 를 `--base-paths`).
`~/cobot2_ws` 만 소싱한 셸에서는 커스텀 타입이 안 열린다. `mv` 하지 않는다.

```bash
# 잘못된 순서(대조): jazzy 만
source /opt/ros/jazzy/setup.bash
ros2 pkg prefix rokey_p2_interfaces
# 기대: 실패 또는 /opt/ros 아래가 아님. not found 가 여기 원인.

# 맞는 순서
source /opt/ros/jazzy/setup.bash
source ~/rokey_p2_ws/install/setup.bash
ros2 pkg prefix rokey_p2_interfaces
# 기대: ~/rokey_p2_ws/install/rokey_p2_interfaces

ros2 interface show rokey_p2_interfaces/srv/GetDetectionPose
ros2 interface show rokey_p2_interfaces/srv/GetGraspCandidates
ros2 interface show rokey_p2_interfaces/srv/ExecuteMotionStage
```

노드가 떠 있을 때만 타입 문자열이 서비스 이름에 붙는다. 목록이 비면
빌드가 아니라 **advertise 부재**다. `.srv` 를 열지 말고 `ros2 service list` 부터.

```bash
ros2 service list | grep -E 'get_detection_pose|get_grasp_candidates|execute_motion_stage'
ros2 service type /rokey/vision/get_detection_pose
ros2 service type /rokey/vision/get_grasp_candidates
ros2 service type /rokey/task/execute_motion_stage
```

기대 타입 문자열:

- `rokey_p2_interfaces/srv/GetDetectionPose`
- `rokey_p2_interfaces/srv/GetGraspCandidates`
- `rokey_p2_interfaces/srv/ExecuteMotionStage`

세 타입이 안 열리면: (1) prefix, (2) `AMENT_PREFIX_PATH` 에 `rokey_p2_ws`,
(3) `detection_node` / `pick_and_place_worker` 생존. **필드 추가 금지.**

foxglove_bridge 를 이미 띄운 셸이면 **같은 셸에** 위 `source` 두 줄을 맞춘 뒤
프로세스를 다시 띄운다. 기대 로그: 위 not-found / Failed to add service
**0건**. 0이 아니면 원인을 source 순서로 적고 `.srv` 패치를 내지 않는다.

가상 모드 기준 bringup: `mode:=virtual`. Foxglove WARN 0 은 오버레이 검증이지
웹 클릭 실기의 대체 증적이 아니다.

---

## 3. `/tf` · `/robot_description` · `/rokey/detections` (DoD 3)

항목으로만 본다. 토픽을 제품 HTTP 에 추가하지 않는다.

| 토픽 | 타입 패키지 | 같은 오버레이가 필요한가 |
| --- | --- | --- |
| `/robot_description` | `std_msgs/String` | 아니오. `/opt/ros/jazzy` 만으로 타입이 열린다 |
| `/tf` | `tf2_msgs/TFMessage` | 아니오. 표준. 카메라 정적 체인은 이 토픽에 없을 수 있음 |
| `/rokey/detections` | `rokey_p2_interfaces/msg/DetectionArray` | **예.** §2 세 서비스와 **같은** `rokey_p2_interfaces` 오버레이 |

```bash
# jazzy 만 소싱한 셸 vs 오버레이 소싱 셸 — 각각
ros2 topic type /tf
ros2 topic type /robot_description
ros2 topic type /rokey/detections
```

기대:

- 두 셸 모두 `/tf` · `/robot_description` 타입 문자열이 난다(토픽이 발행 중일 때).
- `/rokey/detections` 는 오버레이 없는 셸에서 타입이 안 열리거나 Foxglove 가
  메시지를 못 연다. 세 서비스 WARN 과 **같은 원인**.
- 세 토픽이 Foxglove 3D/이미지에 동시에 그려지는지 여부는 진단 뷰어 설정이다.
  웹 MJPEG 와 WS 상자 오버레이와 **같은 와이어가 아니다.**

`/tf_static` 은 표의 세 이름이 아니다. 값이 realsense·URDF 와 갈릴 수 있음은
별 관측이고 이 DoD 를 바꾸지 않는다.

---

## 4. 이 회차가 하지 않은 것

- `compose.yaml` 에 foxglove 서비스 추가
- `src/` · `web/` 관제 소켓을 `:8765` 로 변경
- `FORBIDDEN_BRIDGE_OPS` 허용 (인증 뒤 `op` 프레임은 close 1008)
- `GET /api/camera/snapshot` 구현 (openapi 에 없음)
- 세 `.srv` 패치
- 이 클라우드 세션의 ROS/Foxglove 로그 원문
