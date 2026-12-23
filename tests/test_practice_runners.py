"""Offline acceptance tests for the independent demo and visibility runners.

All network tests bind loopback ephemeral ports. No ROS imports or live provider.
Can also run directly: python3 -I tests/test_practice_runners.py
"""

from __future__ import annotations

import base64
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import socket
import struct
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


demo = load_script("practice_demo", "scripts/run_e2e_practice_demo.py")
estop = load_script("visibility", "scripts/measure/estop_visibility_runner.py")


class DemoCycleTests(unittest.TestCase):
    def cycle(self, api=None, stream=None, confirmation=True):
        api = api or demo.DryRunApi()
        stream = stream or demo.DryRunStream(api)
        args = demo.parser().parse_args(["--dry-run"])
        args.operator_name, args.label = "test", "synthetic"
        args.stop_timeout_s = args.timeout_s = args.ws_timeout_s = 0.05
        with tempfile.TemporaryDirectory() as directory:
            journal = demo.Journal(Path(directory) / "trace.jsonl", simulated=True)
            with patch.object(demo, "POLL_S", 0.0001), contextlib.redirect_stdout(io.StringIO()):
                result = demo.run_cycle(api, stream, args, journal, lambda _: confirmation)
            journal.close()
            rows = [
                json.loads(line)
                for line in (Path(directory) / "trace.jsonl").read_text().splitlines()
            ]
        return result, api.posts, rows

    def test_observed_cycle_sends_one_grasp_and_one_stop(self):
        result, posts, rows = self.cycle()
        self.assertTrue(result["passed"])
        self.assertEqual(result["steps_observed"], [0, 1, 2, 3, 4, 9])
        self.assertEqual([p[1] for p in posts], ["/api/tasks/pick_and_place", "/api/runtime/stop"])
        self.assertEqual(posts[0][2], {"detection_id": "synthetic-detection"})
        self.assertTrue(rows[-1]["idle_observed"])

    def test_busy_preflight_never_stops_existing_work(self):
        api = demo.DryRunApi()
        api.index, api.task_id = 1, "someone-else"
        result, posts, _ = self.cycle(api)
        self.assertFalse(result["passed"])
        self.assertEqual(posts, [])

    def test_missing_visual_confirmation_still_stops(self):
        result, posts, _ = self.cycle(confirmation=False)
        self.assertFalse(result["passed"])
        self.assertTrue(result["idle_observed"])
        self.assertEqual(len(posts), 2)

    def test_rejected_grasp_is_not_retried_or_stopped(self):
        class Rejected(demo.DryRunApi):
            def request(self, method, path, body=None, **kwargs):
                self.posts.append((method, path, body))
                return 409, {"code": "pnp_busy"}

        result, posts, _ = self.cycle(Rejected())
        self.assertFalse(result["passed"])
        self.assertEqual(len(posts), 1)

    def test_uncertain_acceptance_transport_failure_gets_one_cleanup_stop(self):
        class LostReply(demo.DryRunApi):
            def request(self, method, path, body=None, **kwargs):
                response = super().request(method, path, body, **kwargs)
                if path == "/api/tasks/pick_and_place":
                    raise demo.DemoError("acceptance reply lost")
                return response

        result, posts, _ = self.cycle(LostReply())
        self.assertFalse(result["passed"])
        self.assertTrue(result["idle_observed"])
        self.assertEqual(len(posts), 2)

    def test_ws_failure_after_acceptance_gets_cleanup(self):
        api = demo.DryRunApi()

        class Disconnected(demo.DryRunStream):
            def read(self, timeout_s):
                if self.api.task_id:
                    raise demo.DemoError("WebSocket disconnected")
                return super().read(timeout_s)

        result, posts, _ = self.cycle(api, Disconnected(api))
        self.assertFalse(result["passed"])
        self.assertTrue(result["idle_observed"])
        self.assertEqual(len(posts), 2)

    def test_done_without_lift_is_incomplete_not_success(self):
        class SkipLift(demo.DryRunApi):
            def get(self, path):
                result = super().get(path)
                if path == "/api/runtime" and result["step"] == 4:
                    result.update(step=9, message="done")
                return result

        result, posts, _ = self.cycle(SkipLift())
        self.assertFalse(result["passed"])
        self.assertIn(4, result["steps_not_sampled"])
        self.assertTrue(result["idle_observed"])
        self.assertEqual(len(posts), 2)

    def test_wrong_task_done_cannot_pass(self):
        class WrongTask(demo.DryRunApi):
            def get(self, path):
                result = super().get(path)
                if path == "/api/runtime" and result["step"] == 9 and not self.stopped:
                    result["task_id"] = "old-task"
                return result

        result, _, _ = self.cycle(WrongTask())
        self.assertFalse(result["passed"])
        self.assertFalse(result["done_observed"])

    def test_needs_review_and_runtime_failure_do_not_pass(self):
        for status in ("idle", "failed"):
            with self.subTest(status=status):

                class Failed(demo.DryRunApi):
                    def get(self, path, failure_status=status):
                        result = super().get(path)
                        if path == "/api/runtime" and self.task_id and not self.stopped:
                            result.update(
                                status=failure_status, message="needs_review: no candidate"
                            )
                        return result

                result, posts, _ = self.cycle(Failed())
                self.assertFalse(result["passed"])
                self.assertEqual(len(posts), 2)

    def test_stop_200_is_not_observed_idle(self):
        class Stuck(demo.DryRunApi):
            def request(self, method, path, body=None, **kwargs):
                response = super().request(method, path, body, **kwargs)
                if path == "/api/runtime/stop":
                    self.stopped = False
                return response

        result, posts, _ = self.cycle(Stuck())
        self.assertFalse(result["passed"])
        self.assertFalse(result["idle_observed"])
        self.assertIn("STOP_UNCONFIRMED", result["error"])
        self.assertEqual(len(posts), 2)

    def test_stop_failure_is_not_retried(self):
        class StopFailed(demo.DryRunApi):
            def request(self, method, path, body=None, **kwargs):
                response = super().request(method, path, body, **kwargs)
                if path == "/api/runtime/stop":
                    return 503, {"ok": False, "code": "stop_failed"}
                return response

        result, posts, _ = self.cycle(StopFailed())
        self.assertFalse(result["passed"])
        self.assertIn("STOP_UNCONFIRMED", result["error"])
        self.assertEqual(len(posts), 2)

    def test_stale_preflight_no_commands(self):
        api = demo.DryRunApi()
        with patch.object(
            api,
            "robot",
            return_value={
                **api.robot(),
                "observed_at": (datetime.now(UTC) - timedelta(seconds=10)).isoformat(),
            },
        ):
            result, posts, _ = self.cycle(api)
        self.assertFalse(result["passed"])
        self.assertEqual(posts, [])

    def test_duplicate_target_requires_explicit_id(self):
        message = {
            "detections": {
                "detections": [
                    {"detection_id": "one", "label": "hammer"},
                    {"detection_id": "two", "label": "hammer"},
                ]
            }
        }
        with self.assertRaises(demo.DemoError):
            demo.choose_detection(message, detection_id=None, label="hammer")
        self.assertEqual(demo.choose_detection(message, detection_id="two", label=None), "two")

    def test_unobserved_robot_state_rejected(self):
        robot = demo.DryRunApi().robot()
        for value in (None, True, "1"):
            with self.subTest(value=value), self.assertRaises(demo.DemoError):
                demo.robot_observation({**robot, "robot_state": value}, 2.0)

    def test_origin_rejects_credentials_and_queries(self):
        for value in (
            "file:///tmp/token",
            "http://user:secret@localhost",
            "http://localhost/?token=x",
        ):
            with self.subTest(value=value), self.assertRaises(demo.DemoError):
                demo.origin(value)


def ws_frame(payload: bytes, opcode=1, fin=True):
    first = opcode | (0x80 if fin else 0)
    if len(payload) < 126:
        return bytes((first, len(payload))) + payload
    if len(payload) < 65_536:
        return bytes((first, 126)) + struct.pack("!H", len(payload)) + payload
    return bytes((first, 127)) + struct.pack("!Q", len(payload)) + payload


class WebSocketFrameTests(unittest.TestCase):
    def setUp(self):
        client, self.peer = socket.socketpair()
        client.settimeout(1)
        self.peer.settimeout(1)
        self.client = demo.TelemetrySocket.__new__(demo.TelemetrySocket)
        self.client.sock = client
        self.client.buffer = bytearray()
        self.client.fragments = None

    def tearDown(self):
        self.client.close()
        self.peer.close()

    def test_partial_frame_survives_timeout(self):
        frame = ws_frame(b'{"revision":1}')
        self.peer.sendall(frame[:5])
        self.assertIsNone(self.client.read(0.005))
        self.peer.sendall(frame[5:])
        self.assertEqual(self.client.read(0.1), {"revision": 1})

    def test_fragmented_text_with_ping_and_masked_pong(self):
        self.peer.sendall(
            ws_frame(b'{"rev', fin=False)
            + ws_frame(b"x", opcode=9)
            + ws_frame(b'ision":2}', opcode=0)
        )
        self.assertEqual(self.client.read(0.1), {"revision": 2})
        pong = self.peer.recv(100)
        self.assertEqual(pong[0], 0x8A)
        self.assertEqual(pong[1], 0x81)
        self.assertEqual(pong[6] ^ pong[2], ord("x"))

    def test_extended_text_frame(self):
        expected = {"detail": "x" * 200}
        self.peer.sendall(ws_frame(json.dumps(expected).encode()))
        self.assertEqual(self.client.read(0.1), expected)

    def test_close_binary_and_server_mask_are_rejected(self):
        for frame in (ws_frame(b"", opcode=8), ws_frame(b"x", opcode=2), b"\x81\x80"):
            with self.subTest(frame=frame):
                self.client.buffer.clear()
                self.client.fragments = None
                self.peer.sendall(frame)
                with self.assertRaises(demo.DemoError):
                    self.client.read(0.1)

    def test_oversize_frame_rejected_without_allocating_payload(self):
        self.peer.sendall(b"\x81\x7f" + struct.pack("!Q", demo.MAX_MESSAGE + 1))
        with self.assertRaises(demo.DemoError):
            self.client.read(0.1)


class WireState:
    def __init__(self):
        self.started = None
        self.stopped = False
        self.requests = []
        self.closed = threading.Event()

    def runtime(self):
        step = None
        if self.started is not None:
            index = min(int((time.monotonic() - self.started) / 0.2), 5)
            step = [0, 1, 2, 3, 4, 9][index]
        return {
            "status": "idle" if self.started is None or self.stopped else "running",
            "task_id": "wire-task" if self.started is not None else None,
            "step": step,
            "message": "ready" if step is None else demo.STEPS[step],
            "revision": 0 if step is None else step + 1 + int(self.stopped),
        }

    def robot(self):
        return demo.DryRunApi().robot()


@contextlib.contextmanager
def loopback_server():
    state = WireState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            return self.headers.get("X-Operator-Token") == "synthetic-token"

        def do_GET(self):
            state.requests.append(("GET", self.path))
            if not self.authorized():
                self.send_json(401, {"auth": "required"})
                return
            if self.path == "/api/runtime":
                self.send_json(200, state.runtime())
            elif self.path == "/api/robot":
                self.send_json(200, state.robot())
            elif self.path == demo.WS_PATH:
                self.protocol_version = "HTTP/1.1"
                self.send_response(101)
                self.send_header("Upgrade", "websocket")
                self.send_header("Connection", "keep-alive,Upgrade")
                accept = base64.b64encode(
                    hashlib.sha1(
                        (
                            self.headers["Sec-WebSocket-Key"]
                            + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
                        ).encode()
                    ).digest()
                ).decode()
                self.send_header("Sec-WebSocket-Accept", accept)
                self.end_headers()
                revision = 0
                while not state.closed.is_set():
                    revision += 1
                    payload = {
                        "revision": revision,
                        "runtime": state.runtime(),
                        "robot": state.robot(),
                        "detections": {
                            "detections": [{"detection_id": "wire-detection", "label": "synthetic"}]
                        },
                    }
                    try:
                        self.wfile.write(ws_frame(json.dumps(payload).encode()))
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        break
                    state.closed.wait(0.5)  # Actual production WS cadence.
                self.close_connection = True
            else:
                self.send_json(404, {})

        def do_POST(self):
            state.requests.append(("POST", self.path))
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else None
            if not self.authorized():
                self.send_json(401, {"auth": "required"})
                return
            if self.path == "/api/tasks/pick_and_place":
                if body != {"detection_id": "wire-detection"}:
                    self.send_json(422, {"code": "wrong_fixture_target"})
                    return
                state.started = time.monotonic()
                self.send_json(202, {"ok": True, "task_id": "wire-task"})
            elif self.path == "/api/runtime/stop":
                state.stopped = True
                self.send_json(200, {"ok": True, "code": "stopped", "worker_stopped": True})
            else:
                self.send_json(404, {})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", state
    finally:
        state.closed.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class LoopbackTests(unittest.TestCase):
    def test_real_http_ws_cycle_with_2hz_push(self):
        with loopback_server() as (base, state), tempfile.TemporaryDirectory() as directory:
            api = demo.HttpApi(base, "synthetic-token")
            stream = demo.TelemetrySocket(base, api.token)
            args = demo.parser().parse_args(["--dry-run"])
            args.operator_name, args.label = "test", "synthetic"
            args.timeout_s = 3.0
            journal = demo.Journal(Path(directory) / "events.jsonl", simulated=True)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    result = demo.run_cycle(api, stream, args, journal, lambda _: True)
            finally:
                journal.close()
                stream.close()
            self.assertTrue(result["passed"], result)
            self.assertEqual(
                [path for method, path in state.requests if method == "POST"],
                ["/api/tasks/pick_and_place", "/api/runtime/stop"],
            )
            self.assertFalse(any("tokens" in path for _, path in state.requests))

    def test_wrong_token_is_denied_without_post(self):
        with loopback_server() as (base, state):
            api = demo.HttpApi(base, "wrong")
            with self.assertRaises(demo.DemoError):
                api.get("/api/runtime")
            self.assertFalse(any(method == "POST" for method, _ in state.requests))

    def test_estop_collector_only_gets_cached_robot(self):
        with loopback_server() as (base, state), patch.dict("os.environ", {}, clear=True):
            api = estop.CachedRobotApi(base, "synthetic-token", 0.1)
            rows = []
            with contextlib.redirect_stdout(io.StringIO()):
                estop.collect(api, 0.08, 2.0, rows.append)
            self.assertGreaterEqual(len(rows), 2)
            self.assertTrue(all(request == ("GET", "/api/robot") for request in state.requests))


class VisibilityTests(unittest.TestCase):
    def test_duplicates_do_not_inflate_source_rate(self):
        result = estop.analyze(estop.synthetic_rows())
        self.assertEqual(result["sample_count"], 11)
        self.assertEqual(result["unique_snapshots"], 3)
        self.assertEqual(result["duplicate_snapshots"], 8)
        self.assertEqual(result["unique_snapshot_interval_p95_ms"], 100.0)
        self.assertEqual(result["last_non6_to_first6_receive_interval_ms"], 20.0)
        self.assertIsNone(result["physical_stopping_time_ms"])

    def test_safe_off_is_three_not_six(self):
        rows = copy.deepcopy(estop.synthetic_rows())
        for row in rows:
            if row["state"] == 6:
                row["state"], row["state_name"] = 3, "SAFE_OFF"
        self.assertFalse(estop.analyze(rows)["connected_standby_then_emergency_seen"])
        self.assertEqual(estop.STATE_NAMES[6], "EMERGENCY_STOP")

    def test_stale_null_and_disconnected_are_not_transition_proof(self):
        for bad in ("stale", "null", "disconnected"):
            with self.subTest(bad=bad):
                rows = copy.deepcopy(estop.synthetic_rows())
                for row in rows[5:]:
                    row["usable"] = False
                    if bad == "null":
                        row["state"] = None
                    elif bad == "stale":
                        row["fresh"] = False
                    else:
                        row["link"] = "disconnected"
                self.assertFalse(estop.analyze(rows)["connected_standby_then_emergency_seen"])

    def test_starting_in_emergency_is_not_one_to_six(self):
        self.assertFalse(
            estop.analyze(estop.synthetic_rows()[5:])["connected_standby_then_emergency_seen"]
        )

    def test_revision_restart_does_not_bridge_old_standby(self):
        rows = [estop.synthetic_rows()[0], estop.synthetic_rows()[5]]
        rows[0]["revision"] = 50
        result = estop.analyze(rows)
        self.assertEqual(result["revision_regressions"], 1)
        self.assertFalse(result["connected_standby_then_emergency_seen"])

    def test_inconsistent_cache_cannot_be_transition_proof(self):
        rows = [estop.synthetic_rows()[0], copy.deepcopy(estop.synthetic_rows()[0])]
        rows[1]["state"] = 6
        result = estop.analyze(rows)
        self.assertEqual(result["inconsistent_cache_samples"], 1)
        self.assertFalse(result["connected_standby_then_emergency_seen"])

    def marker(self, source="external_button_edge"):
        return {
            "event": "button_pressed",
            "source": source,
            "monotonic_ns": 10_051_000_000,
            "uncertainty_ms": 0.2,
            "clock_domain": "test-clock",
            "evidence": "synthetic-reference",
        }

    def test_external_button_reference_is_visibility_not_stop_time(self):
        result = estop.analyze(estop.synthetic_rows(), self.marker())
        self.assertEqual(result["button_to_web_visible_interval_ms"], [49.8, 50.2])
        self.assertIsNone(result["physical_stopping_time_ms"])
        self.assertEqual(result["a_to_d_acceptance"], "NOT_ASSESSED")

    def test_keyboard_marker_never_claims_physical_latency(self):
        result = estop.analyze(estop.synthetic_rows(), self.marker("operator_keypress"))
        self.assertEqual(result["reference_to_first6_ms"], 50.0)
        self.assertIsNone(result["button_to_web_visible_interval_ms"])

    def test_marker_clock_mismatch_and_nan_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker.json"
            path.write_text(json.dumps(self.marker()))
            with self.assertRaises(estop.MeasurementError):
                estop.load_marker(path, "other-clock")
            marker = self.marker()
            marker["uncertainty_ms"] = float("nan")
            path.write_text(json.dumps(marker))
            with self.assertRaises(estop.MeasurementError):
                estop.load_marker(path, "test-clock")

    def test_observation_freshness_does_not_follow_http_receive_time(self):
        robot = demo.DryRunApi().robot()
        robot["observed_at"] = (datetime.now(UTC) - timedelta(seconds=10)).isoformat()
        verdict = estop.classify_snapshot(robot, 2.0, datetime.now(UTC).isoformat())
        self.assertFalse(verdict["usable"])

    def test_slow_http_does_not_burst_to_catch_up(self):
        class SlowApi:
            def read(self):
                time.sleep(0.025)
                return demo.DryRunApi().robot()

        rows = []
        with contextlib.redirect_stdout(io.StringIO()):
            estop.collect(SlowApi(), 0.08, 2.0, rows.append)
        result = estop.analyze(rows)
        self.assertLess(result["actual_poll_hz"], 50)

    def test_unexpected_motion_retains_last_sample_and_aborts(self):
        class MovingApi:
            def read(self):
                return {**demo.DryRunApi().robot(), "motion": "moving"}

        rows = []
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(estop.MeasurementError):
            estop.collect(MovingApi(), 0.1, 2.0, rows.append)
        self.assertEqual(len(rows), 1)

    def test_dry_run_report_has_a_to_d_and_no_safety_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "estop"
            with (
                patch.object(socket, "create_connection", side_effect=AssertionError("network")),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = estop.main(["--dry-run", "--output-prefix", str(prefix)])
            self.assertEqual(code, 0)
            report = prefix.with_suffix(".md").read_text()
            for case in "ABCD":
                self.assertIn(f"| {case} |", report)
            self.assertIn("NOT_ASSESSED", report)
            self.assertIn("physical_stopping_time_ms | null", report)

    def test_demo_dry_run_never_uses_network(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(socket, "create_connection", side_effect=AssertionError("network")),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = demo.main(["--dry-run", "--output", str(Path(directory) / "demo.jsonl")])
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
