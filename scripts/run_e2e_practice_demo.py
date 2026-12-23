#!/usr/bin/env python3
"""One observed click-grasp-stop cycle; Python 3.12 standard library only.

Uses existing X-Operator-Token and /api/ws/telemetry, NOT a token-issuance API.
No motion is sent without --execute. --dry-run never connects to a server.
The 100 ms HTTP observer does not change the server's 2 Hz WS cadence.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import select
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

OPERATOR_HEADER = "X-Operator-Token"
WS_PATH = "/api/ws/telemetry"
POLL_S = 0.1
MAX_MESSAGE = 1_048_576
STEPS = {
    0: "plan",
    1: "approach",
    2: "descend",
    3: "grip",
    4: "lift",
    9: "done",
}  # STEP_ORDER: HOME=8, DONE=9 (09-10)


class DemoError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward the operator token to a different origin.


def origin(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
        or any(ord(c) < 33 for c in value)
    ):
        raise DemoError("base URL must be an http(s) origin without credentials, path or query")
    return value.rstrip("/")


def json_object(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise DemoError("response is not valid JSON") from exc
    if not isinstance(data, dict):
        raise DemoError("response must be a JSON object")
    return data


class HttpApi:
    def __init__(self, base_url: str, token: str, timeout_s: float = 2.0):
        self.base = origin(base_url)
        if not token or not token.isascii() or any(ord(c) < 33 for c in token):
            raise DemoError("ROKEY_OPERATOR_TOKEN must contain a nonempty ASCII token")
        self.token = token
        self.timeout_s = timeout_s
        # Explicit direct connection: environment proxies must not receive the token.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method: str, path: str, body=None, *, timeout_s=None):
        request = urllib.request.Request(
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                OPERATOR_HEADER: self.token,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with self.opener.open(
                request, timeout=self.timeout_s if timeout_s is None else timeout_s
            ) as response:
                raw = response.read(MAX_MESSAGE + 1)
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw = exc.read(MAX_MESSAGE + 1)
            exc.close()
        except (OSError, urllib.error.URLError) as exc:
            # Do not print URLs, request headers, or server-returned credential text.
            raise DemoError(f"{method} {path}: transport failure ({type(exc).__name__})") from exc
        if len(raw) > MAX_MESSAGE:
            raise DemoError("HTTP response exceeds 1 MiB")
        return status, json_object(raw)

    def get(self, path: str):
        status, payload = self.request("GET", path)
        if status != 200:
            raise DemoError(f"GET {path}: HTTP {status}")
        return payload


class TelemetrySocket:
    """Small RFC 6455 JSON client: TLS, masking, fragmentation, ping/pong.

    Compression and binary messages are not negotiated. Partial frames are
    retained across poll timeouts. This client never reconnects or sends commands.
    """

    def __init__(self, base_url: str, token: str, timeout_s: float = 2.0):
        url = urllib.parse.urlsplit(origin(base_url))
        self.buffer = bytearray()
        self.fragments: bytearray | None = None
        port = url.port or (443 if url.scheme == "https" else 80)
        self.sock = socket.create_connection((url.hostname, port), timeout=timeout_s)
        try:
            if url.scheme == "https":
                self.sock = ssl.create_default_context().wrap_socket(
                    self.sock, server_hostname=url.hostname
                )
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            self.sock.sendall(
                (
                    f"GET {WS_PATH} HTTP/1.1\r\nHost: {url.netloc}\r\n"
                    f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                    f"{OPERATOR_HEADER}: {token}\r\n\r\n"
                ).encode("ascii")
            )
            deadline = time.monotonic() + timeout_s
            while b"\r\n\r\n" not in self.buffer:
                if len(self.buffer) > 16_384:
                    raise DemoError("oversize WebSocket handshake")
                self.sock.settimeout(max(0.001, deadline - time.monotonic()))
                self._receive()
                if time.monotonic() > deadline:
                    raise DemoError("WebSocket handshake timed out")
            head, tail = self.buffer.split(b"\r\n\r\n", 1)
            self.buffer = bytearray(tail)
            lines = head.decode("latin1").split("\r\n")
            headers = {}
            for line in lines[1:]:
                name, value = line.split(":", 1)
                headers[name.lower()] = value.strip()
            expected = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            ).decode()
            if (
                lines[0].split()[1] != "101"
                or headers.get("sec-websocket-accept") != expected
                or headers.get("upgrade", "").lower() != "websocket"
                or "upgrade"
                not in {part.strip() for part in headers.get("connection", "").lower().split(",")}
                or "sec-websocket-extensions" in headers
                or "sec-websocket-protocol" in headers
            ):
                raise DemoError("WebSocket upgrade rejected")
            self.sock.settimeout(timeout_s)
        except BaseException:
            self.sock.close()
            raise

    def _receive(self):
        chunk = self.sock.recv(16_384)
        if not chunk:
            raise DemoError("WebSocket disconnected")
        self.buffer.extend(chunk)

    def _control(self, opcode: int, payload: bytes):
        mask = os.urandom(4)
        encoded = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        self.sock.sendall(bytes((0x80 | opcode, 0x80 | len(payload))) + mask + encoded)

    def read(self, timeout_s: float):
        deadline = time.monotonic() + max(0.0, timeout_s)
        while True:
            frame = self._frame()
            if frame is not None:
                fin, opcode, payload = frame
                if opcode == 8:
                    raise DemoError("WebSocket closed by server")
                if opcode == 9:
                    self._control(10, payload)
                    continue
                if opcode == 10:
                    continue
                if opcode == 1 and self.fragments is None:
                    self.fragments = bytearray()
                elif opcode != 0 or self.fragments is None:
                    raise DemoError("unsupported WebSocket message sequence")
                self.fragments.extend(payload)
                if len(self.fragments) > MAX_MESSAGE:
                    raise DemoError("WebSocket message exceeds 1 MiB")
                if fin:
                    message = bytes(self.fragments)
                    self.fragments = None
                    return json_object(message)
                continue
            remaining = deadline - time.monotonic()
            pending = isinstance(self.sock, ssl.SSLSocket) and self.sock.pending() > 0
            if not pending:
                if remaining <= 0 or not select.select([self.sock], [], [], remaining)[0]:
                    return None
            self._receive()

    def _frame(self):
        if len(self.buffer) < 2:
            return None
        first, second = self.buffer[:2]
        fin, opcode = bool(first & 0x80), first & 0x0F
        if first & 0x70 or second & 0x80:
            raise DemoError("invalid RSV/mask in server WebSocket frame")
        length, offset = second & 0x7F, 2
        if length in {126, 127}:
            size = 2 if length == 126 else 8
            if len(self.buffer) < 2 + size:
                return None
            length = int.from_bytes(self.buffer[2 : 2 + size], "big")
            if length < (126 if size == 2 else 65_536):
                raise DemoError("non-minimal WebSocket length encoding")
            offset += size
        if length > MAX_MESSAGE or (opcode >= 8 and (not fin or length > 125)):
            raise DemoError("invalid WebSocket frame length")
        if len(self.buffer) < offset + length:
            return None
        payload = bytes(self.buffer[offset : offset + length])
        del self.buffer[: offset + length]
        return fin, opcode, payload

    def close(self):
        self.sock.close()


def robot_observation(robot, max_age_s: float):
    if not isinstance(robot, dict) or robot.get("link") != "connected":
        raise DemoError("robot observation is not connected")
    if robot.get("motion") not in {"idle", "stopped", "moving"}:
        raise DemoError("robot motion is unknown")
    if type(robot.get("robot_state")) is not int:
        raise DemoError("robot_state is unobserved")
    try:
        stamp = datetime.fromisoformat(robot["observed_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("timezone missing")
        age = (datetime.now(UTC) - stamp).total_seconds()
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise DemoError("robot observed_at is invalid") from exc
    if not -0.1 <= age <= max_age_s:
        raise DemoError("robot observation is stale or clock is inconsistent")


class Journal:
    def __init__(self, path: Path, *, simulated: bool):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self.file = os.fdopen(fd, "w", encoding="utf-8")
        self.start = time.monotonic()
        self.simulated = simulated

    def emit(self, event: str, **data):
        row = {
            "event": event,
            "elapsed_s": round(time.monotonic() - self.start, 6),
            "utc": datetime.now(UTC).isoformat(),
            "simulated": self.simulated,
            **data,
        }
        self.file.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        self.file.flush()

    def close(self):
        self.file.close()


def choose_detection(message, *, detection_id: str | None, label: str | None):
    array = message.get("detections")
    if array is None:
        return None
    if not isinstance(array, dict) or not isinstance(array.get("detections"), list):
        raise DemoError("malformed detection array")
    items = array["detections"]
    selected = [
        item
        for item in items
        if isinstance(item, dict)
        and (
            item.get("detection_id") == detection_id if detection_id else item.get("label") == label
        )
    ]
    if len(selected) > 1:
        raise DemoError("multiple matching detections; select one explicit --detection-id")
    if not selected:
        return None
    value = selected[0].get("detection_id")
    if not isinstance(value, str) or not 1 <= len(value) <= 128:
        raise DemoError("invalid detection_id")
    return value


def confirm_held(timeout_s: float) -> bool:
    print("육안으로 물체가 손에 남아 있음을 확인한 뒤 HELD 입력: ", end="", flush=True)
    readable, _, _ = select.select([sys.stdin], [], [], timeout_s)
    return bool(readable) and sys.stdin.readline().strip() == "HELD"


def run_cycle(api, stream, args, journal: Journal, confirmation=confirm_held):
    selected = None
    task_id = None
    possibly_started = False
    result = {
        "passed": False,
        "steps_observed": [],
        "done_observed": False,
        "held_confirmed": False,
        "idle_observed": False,
    }
    error = None
    last_revision = -1
    ws_revision = -1
    last_ws = time.monotonic()
    seen = set()

    def consume(message):
        nonlocal ws_revision, last_ws
        revision = message.get("revision")
        if type(revision) is not int or revision <= ws_revision:
            raise DemoError("WS revision did not advance")
        ws_revision, last_ws = revision, time.monotonic()
        journal.emit("telemetry", payload=message)

    def observe(runtime, robot):
        nonlocal last_revision
        robot_observation(robot, args.max_age_s)
        if robot["robot_state"] not in {1, 2}:
            raise DemoError(f"robot entered stop/unsupported state {robot['robot_state']}")
        if not isinstance(runtime, dict):
            raise DemoError("malformed runtime")
        revision = runtime.get("revision")
        if type(revision) is not int or revision < last_revision:
            raise DemoError("runtime revision regressed")
        last_revision = revision
        if runtime.get("task_id") != task_id:
            raise DemoError("runtime task_id does not match the accepted task")
        status, step, message = runtime.get("status"), runtime.get("step"), runtime.get("message")
        if not isinstance(message, str):
            raise DemoError("runtime message must be text")
        if status != "running":
            raise DemoError(f"task no longer running (status={status!r}); not a successful grasp")
        if type(step) is not int:
            raise DemoError("runtime step is unobserved")
        if step in {5, 6}:
            raise DemoError("transfer/release is outside this grasp-only demo")
        key = (revision, step, message)
        if key not in seen:
            seen.add(key)
            journal.emit("runtime_observation", runtime=runtime, robot=robot)
            if step in STEPS and message == STEPS[step]:
                if step not in result["steps_observed"]:
                    result["steps_observed"].append(step)
                print(
                    f"+{time.monotonic() - journal.start:7.2f}s | "
                    f"{STEPS[step].upper():8s} ({step}) | motion={robot['motion']}"
                )
        return step == 9 and message == "done" and robot["motion"] in {"idle", "stopped"}

    try:
        initial = api.get("/api/runtime")
        robot = api.get("/api/robot")
        robot_observation(robot, args.max_age_s)
        if initial.get("status") != "idle" or robot["motion"] not in {"idle", "stopped"}:
            raise DemoError("preflight requires an idle runtime and stationary observation")
        if robot["robot_state"] != 1:
            raise DemoError("preflight requires observed STANDBY(1)")
        journal.emit(
            "preflight",
            runtime=initial,
            robot=robot,
            operator=args.operator_name,
            server_ref=args.server_ref,
            script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        )
        deadline = time.monotonic() + args.timeout_s
        while selected is None and time.monotonic() < deadline:
            message = stream.read(POLL_S)
            if message is not None:
                consume(message)
                robot_observation(message.get("robot"), args.max_age_s)
                selected = choose_detection(
                    message, detection_id=args.detection_id, label=args.label
                )
            if time.monotonic() - last_ws > args.ws_timeout_s:
                raise DemoError("no fresh WS telemetry")
        if selected is None:
            raise DemoError("no matching observed detection before timeout")

        # Recheck ownership immediately before the sole non-idempotent grasp POST.
        if api.get("/api/runtime").get("status") != "idle":
            raise DemoError("runtime became busy before submission")
        possibly_started = True
        status, accepted = api.request(
            "POST", "/api/tasks/pick_and_place", {"detection_id": selected}
        )
        if 400 <= status < 500:
            possibly_started = False  # Rejected request; never stop somebody else's task.
        if status != 202 or not isinstance(accepted.get("task_id"), str):
            raise DemoError(f"grasp was not accepted: HTTP {status}")
        task_id = accepted["task_id"]
        if not task_id:
            raise DemoError("accepted task_id is empty")
        journal.emit("accepted", task_id=task_id, detection_id=selected, http_status=status)
        deadline = time.monotonic() + args.timeout_s
        next_poll = time.monotonic()
        while time.monotonic() < deadline:
            message = stream.read(max(0.0, min(POLL_S, next_poll - time.monotonic())))
            if message is not None:
                consume(message)
            if time.monotonic() - last_ws > args.ws_timeout_s:
                raise DemoError("WS telemetry stopped during motion")
            if time.monotonic() < next_poll:
                continue
            next_poll = time.monotonic() + POLL_S
            runtime = api.get("/api/runtime")
            robot = api.get("/api/robot")
            if observe(runtime, robot):
                result["done_observed"] = True
                break
        if not result["done_observed"]:
            raise DemoError("DONE observation timed out")
        result["held_confirmed"] = confirmation(args.confirm_timeout_s)
        journal.emit(
            "held_confirmation",
            confirmed=result["held_confirmed"],
            evidence="synthetic" if args.dry_run else "operator_visual",
        )
        if not result["held_confirmed"]:
            raise DemoError("operator did not confirm retained object")
        if 4 not in result["steps_observed"]:
            raise DemoError("DONE seen, but LIFT(4) was not sampled; trace incomplete")
    except (DemoError, OSError, ValueError, KeyboardInterrupt) as exc:
        error = str(exc) if isinstance(exc, DemoError) else type(exc).__name__
        journal.emit("cycle_error", reason=error)
    finally:
        if possibly_started:
            # Exactly one stop request; never retry a motion or a stop automatically.
            try:
                status, stop = api.request("POST", "/api/runtime/stop", timeout_s=35.0)
                journal.emit("stop_response", http_status=status, payload=stop)
                if (
                    status != 200
                    or stop.get("ok") is not True
                    or stop.get("code") not in {"stopped", "already_idle"}
                ):
                    raise DemoError(f"runtime stop was not confirmed: HTTP {status}")
                deadline = time.monotonic() + args.stop_timeout_s
                while time.monotonic() < deadline:
                    runtime, robot = api.get("/api/runtime"), api.get("/api/robot")
                    journal.emit("stop_observation", runtime=runtime, robot=robot)
                    robot_observation(robot, args.max_age_s)
                    if runtime.get("status") == "idle" and robot["motion"] in {"idle", "stopped"}:
                        result["idle_observed"] = True
                        print("IDLE 확인 | 물체 자동 해제·다음 파지·서보 복구는 수행하지 않음")
                        break
                    time.sleep(POLL_S)
                if not result["idle_observed"]:
                    raise DemoError("HTTP stop returned, but observed idle did not follow")
            except (DemoError, OSError, ValueError, KeyboardInterrupt) as exc:
                stop_error = str(exc) if isinstance(exc, DemoError) else type(exc).__name__
                error = f"{error + '; ' if error else ''}STOP_UNCONFIRMED: {stop_error}"
                journal.emit("stop_unconfirmed", reason=stop_error)
        result["error"] = error
        result["task_id"] = task_id
        result["steps_not_sampled"] = [s for s in STEPS if s not in result["steps_observed"]]
        result["passed"] = (
            error is None
            and result["done_observed"]
            and result["held_confirmed"]
            and result["idle_observed"]
        )
        journal.emit("summary", **result)
    return result


class DryRunApi:
    """Deterministic synthetic observations, not a hardware-success simulator."""

    def __init__(self):
        self.index = -1
        self.stopped = False
        self.posts = []
        self.task_id = None

    def robot(self):
        return {
            "link": "connected",
            "motion": "idle",
            "robot_state": 1,
            "observed_at": datetime.now(UTC).isoformat(),
            "revision": self.index + 2,
            "tcp_mm_deg": None,
            "joints_deg": None,
            "detail": "SYNTHETIC",
        }

    def runtime(self):
        step = None if self.index < 0 else [0, 1, 2, 3, 4, 9][min(self.index, 5)]
        return {
            "status": "idle" if self.index < 0 or self.stopped else "running",
            "task_id": self.task_id,
            "step": step,
            "message": "ready" if step is None else STEPS[step],
            "revision": self.index + 2 + int(self.stopped),
        }

    def get(self, path):
        if path == "/api/robot":
            return self.robot()
        result = self.runtime()
        if self.task_id is not None and not self.stopped:
            self.index = min(self.index + 1, 5)
        return result

    def request(self, method, path, body=None, *, timeout_s=None):
        self.posts.append((method, path, body))
        if path == "/api/tasks/pick_and_place":
            self.index, self.task_id = 0, "synthetic-task"
            return 202, {"ok": True, "task_id": self.task_id}
        self.stopped = True
        return 200, {"ok": True, "code": "stopped", "worker_stopped": True}


class DryRunStream:
    def __init__(self, api):
        self.api, self.revision = api, 0

    def read(self, timeout_s):
        time.sleep(min(timeout_s, 0.01))
        self.revision += 1
        return {
            "revision": self.revision,
            "runtime": self.api.runtime(),
            "robot": self.api.robot(),
            "grasp": None,
            "detections": {
                "detections": [{"detection_id": "synthetic-detection", "label": "synthetic"}]
            },
        }

    def close(self):
        pass


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true", help="send one grasp and its cleanup stop")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    target = p.add_mutually_exclusive_group()
    target.add_argument("--detection-id")
    target.add_argument("--label")
    p.add_argument("--operator-name")
    p.add_argument(
        "--server-ref", default="UNRECORDED", help="operator-recorded deployed API commit"
    )
    p.add_argument("--timeout-s", type=float, default=120.0)
    p.add_argument("--stop-timeout-s", type=float, default=10.0)
    p.add_argument("--confirm-timeout-s", type=float, default=30.0)
    p.add_argument("--ws-timeout-s", type=float, default=3.0)
    p.add_argument("--max-age-s", type=float, default=2.0)
    p.add_argument("--output", type=Path, default=None, help="new JSONL file; never overwritten")
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    for name in ("timeout_s", "stop_timeout_s", "confirm_timeout_s", "ws_timeout_s", "max_age_s"):
        value = getattr(args, name)
        if not math.isfinite(value) or value <= 0:
            p.error(f"{name} must be positive and finite")
    if args.execute and (not args.operator_name or not (args.detection_id or args.label)):
        p.error("--execute requires --operator-name and an explicit target selector")
    if args.dry_run:
        args.label, args.detection_id, args.operator_name = "synthetic", None, "SIMULATED"
    output = args.output or Path("config/local") / (
        "tqa-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".jsonl"
    )
    journal = None
    stream = None
    try:
        journal = Journal(output, simulated=args.dry_run)
        if args.dry_run:
            print("DRY RUN — 합성 입력, 네트워크·로봇 연결 0")
            api = DryRunApi()
            stream = DryRunStream(api)
        else:
            api = HttpApi(args.base_url, os.environ.get("ROKEY_OPERATOR_TOKEN", ""))
            stream = TelemetrySocket(api.base, api.token)
        result = run_cycle(
            api,
            stream,
            args,
            journal,
            (lambda _: True) if args.dry_run else confirm_held,
        )
        print(json.dumps(result, ensure_ascii=False))
        print(f"기록: {output}")
        return 0 if result["passed"] else 2
    except (DemoError, OSError, ValueError) as exc:
        print(str(exc) if isinstance(exc, DemoError) else type(exc).__name__, file=sys.stderr)
        return 2
    finally:
        if stream is not None:
            stream.close()
        if journal is not None:
            journal.close()


if __name__ == "__main__":
    raise SystemExit(main())
