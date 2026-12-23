"""P3-S 측정 스크립트 — 합성 입력만. 실기 값·live API 에 연결하지 않는다."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import math
import socketserver
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import uvicorn

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.main import FAKE_OBSERVED
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import (
    ControlErrorCode,
    RobotControlPolicy,
    RobotControlService,
)
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import RobotCommand, RobotCommandKind
from rokey_p2.ports.robot import CommandResult

ROOT = Path(__file__).resolve().parents[1]
MEASURE = ROOT / "scripts" / "measure"
LATENCY_PATH = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "latency.py"


def load_script(name: str):
    path = MEASURE / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_latency():
    spec = importlib.util.spec_from_file_location("rokey_p2_vision.latency", LATENCY_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


p95 = load_script("processing_p95")
estop = load_script("estop_entry")
g2g = load_script("glass_to_glass")
frame_loss = load_script("frame_loss")
latency = load_latency()


def load_replay_bag():
    path = ROOT / "scripts" / "replay_bag.py"
    spec = importlib.util.spec_from_file_location("replay_bag", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


replay = load_replay_bag()


class TestProcessingP95:
    def test_parser_accepts_the_ssot_line_from_latency_py(self) -> None:
        line = latency.latency_log_line(
            processing_ms=33.4,
            dropped_total=7,
            stamp_sec=1788344170,
            stamp_nanosec=123456789,
        )
        assert line.startswith(f"{p95.LOG_PREFIX} ")
        samples, skipped, dropped = p95.parse_latency_log([line])
        assert samples == pytest.approx([33.4])
        assert skipped == 0
        assert dropped == 7

    def test_ros_logger_prefix_does_not_hide_the_payload(self) -> None:
        line = (
            "[INFO] [1756950000.123456789] [detection_node]: "
            "rokey_latency processing_ms=12.500 dropped_total=3 stamp=1.000000005"
        )
        samples, skipped, dropped = p95.parse_latency_log([line])
        assert samples == pytest.approx([12.5])
        assert skipped == 0
        assert dropped == 3

    def test_clock_skip_warning_is_counted_and_not_filled_with_zero(self) -> None:
        lines = [
            "rokey_latency processing_ms=10.000 dropped_total=0 stamp=1.000000000",
            "latency log skipped: 끝이 시작보다 앞섭니다 — 시계가 거꾸로 갔습니다",
            "rokey_latency processing_ms=11.000 dropped_total=1 stamp=2.000000000",
        ]
        samples, skipped, dropped = p95.parse_latency_log(lines)
        assert samples == pytest.approx([10.0, 11.0])
        assert skipped == 1
        assert 0.0 not in samples
        assert dropped == 1

    def test_busy_drop_log_is_not_a_sample(self) -> None:
        lines = [
            "dropping frame: busy",
            "rokey_latency processing_ms=8.000 dropped_total=4 stamp=1.000000000",
        ]
        samples, skipped, dropped = p95.parse_latency_log(lines)
        assert samples == pytest.approx([8.0])
        assert skipped == 0
        assert dropped == 4

    def test_p95_uses_gate_index_without_interpolation(self) -> None:
        samples = [float(value) for value in range(1, 21)]
        assert p95.p95_of(samples) == 19.0
        assert math.ceil(0.95 * 20) - 1 == 18
        assert sorted(samples)[18] == 19.0

    def test_warmup_discards_the_prefix_and_records_the_count(self) -> None:
        samples = [100.0, 90.0, 10.0, 11.0, 12.0]
        payload = p95.summarize(samples, warmup=2, skipped_clock=0, dropped_total=5)
        assert payload["warmup_discarded"] == 2
        assert payload["n"] == 3
        assert payload["p95_ms"] == pytest.approx(12.0)
        assert payload["dropped_total"] == 5
        assert payload["k"] == math.ceil(0.95 * 3) - 1

    def test_empty_after_warmup_has_no_number(self) -> None:
        payload = p95.summarize([1.0], warmup=1, skipped_clock=2, dropped_total=0)
        assert payload["n"] == 0
        assert payload["p95_ms"] is None
        assert payload["k"] is None
        assert payload["skipped_clock"] == 2

    def test_cli_prints_one_json_line(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        log = tmp_path / "node.log"
        log.write_text(
            "rokey_latency processing_ms=20.000 dropped_total=0 stamp=1.000000000\n"
            "rokey_latency processing_ms=21.000 dropped_total=2 stamp=2.000000000\n",
            encoding="utf-8",
        )
        assert p95.main([str(log), "--warmup", "0"]) == 0
        out = capsys.readouterr().out.strip()
        assert out.count("\n") == 0
        payload = json.loads(out)
        assert payload["metric"] == "processing_p95"
        assert payload["n"] == 2
        assert payload["dropped_total"] == 2
        assert payload["p95_ms"] == pytest.approx(21.0)


class TestEstopEntry:
    def test_immediate_409_is_the_fast_reject_not_a_waited_success(self) -> None:
        assert estop.immediate_409([200, 409], [250.0, 3.0]) is True
        assert estop.immediate_409([200, 200], [250.0, 251.0]) is False
        assert estop.immediate_409([200, 409], [5.0, 250.0]) is False

    def test_response_code_reads_json_code_and_does_not_invent(self) -> None:
        assert estop.response_code(b'{"ok":false,"code":"motion_in_flight"}') == "motion_in_flight"
        assert estop.response_code(b'{"ok":true}') is None
        assert estop.response_code(b"not-json") is None

    def test_blocking_jogs_yield_immediate_409_and_fast_estop(self) -> None:
        payload = _measure_against_fake_server(block_seconds=0.3)
        assert payload["metric"] == "estop_entry"
        assert sorted(payload["jog_statuses"]) == [200, 409]
        assert payload["immediate_409"] is True
        assert ControlErrorCode.MOTION_IN_FLIGHT.value in payload["jog_codes"]
        assert payload["emergency_stop_status"] == 200
        assert payload["runtime_stop_status"] == 200
        # 절대 ms 는 CI 러너에서 flake. 순서·상태만 계약이고 상한은 넉넉히.
        assert payload["emergency_stop_ms"] < 1000
        assert payload["runtime_stop_ms"] < 1000
        assert min(payload["jog_ms"]) < max(payload["jog_ms"])
        # 첫 jog 송신이 0. estop·runtime/stop 은 그 뒤에 보냈다는 기록이 남는다.
        assert min(payload["jog_issued_at_ms"]) == pytest.approx(0.0)
        assert payload["emergency_stop_issued_at_ms"] > min(payload["jog_issued_at_ms"])
        assert payload["runtime_stop_issued_at_ms"] > min(payload["jog_issued_at_ms"])

    def test_script_against_the_app_gets_motion_slot_409(self) -> None:
        """장난감 HTTP 가 아니라 MotionSlot 이 409 를 내는지. 핸들러의 sleep 은 이벤트
        루프를 양보해야 한다 — ``time.sleep`` 이면 두 번째 jog 가 기다렸다가 200 이다.
        """

        payload = _measure_against_app(block_seconds=0.3)
        assert payload["metric"] == "estop_entry"
        assert sorted(payload["jog_statuses"]) == [200, 409]
        assert payload["immediate_409"] is True
        assert payload["jog_codes"][payload["jog_statuses"].index(409)] == (
            ControlErrorCode.MOTION_IN_FLIGHT.value
        )
        assert payload["emergency_stop_status"] == 200
        assert payload["runtime_stop_status"] == 200

    def test_command_bodies_match_robot_http_contract(self) -> None:
        """스크립트가 보내는 본문이 앱 스키마와 같고, 헤더 이름이 auth.HEADER 다."""
        from rokey_p2.api.auth import HEADER
        from rokey_p2.application.runtime_lifecycle import RUNTIME_STOP_BUDGET_SECONDS
        from rokey_p2.ports.robot import EMERGENCY_STOP_BUDGET_SECONDS
        from rokey_p2.schemas.robot import RobotCommandRequest

        RobotCommandRequest.model_validate(estop.jog_command("jog-0"))
        RobotCommandRequest.model_validate(estop.emergency_stop_command())
        assert HEADER == "X-Operator-Token"
        assert estop.OPERATOR_HEADER == HEADER
        assert estop.ADAPTER_ESTOP_BUDGET_S == EMERGENCY_STOP_BUDGET_SECONDS
        assert estop.RUNTIME_STOP_BUDGET_S == RUNTIME_STOP_BUDGET_SECONDS

    def test_json_carries_the_two_adr_budgets(self) -> None:
        payload = _measure_against_fake_server(block_seconds=0.3)
        assert payload["adapter_estop_budget_s"] == 2.0
        assert payload["runtime_stop_budget_s"] == 30.0
        assert payload["emergency_stop_within_adapter_budget"] is True
        assert payload["runtime_stop_within_sequence_budget"] is True

    def test_default_is_jog_and_only_blocking_kind_is_added_to_the_keys(self) -> None:
        """기본값이 jog 이고, 기존 기록이 인용하는 키는 하나도 바뀌지 않는다.

        `blocking_kind` 하나만 늘어난다 — 그 키로 어떤 kind 로 쟀는지 판별한다.
        """

        legacy_keys = {
            "metric",
            "runtime_stop_ms",
            "runtime_stop_status",
            "runtime_stop_issued_at_ms",
            "emergency_stop_ms",
            "emergency_stop_status",
            "emergency_stop_issued_at_ms",
            "jog_statuses",
            "jog_ms",
            "jog_issued_at_ms",
            "jog_codes",
            "immediate_409",
            "adapter_estop_budget_s",
            "runtime_stop_budget_s",
            "emergency_stop_within_adapter_budget",
            "runtime_stop_within_sequence_budget",
        }
        payload = _measure_against_fake_server(block_seconds=0.3)
        assert set(payload) - legacy_keys == {"blocking_kind"}
        assert legacy_keys - set(payload) == set()
        assert payload["blocking_kind"] == "jog"

    def test_home_path_reaches_the_same_immediate_409_verdict(self) -> None:
        """DoD 4 — 지연 fake 로 home 이 슬롯을 잡아도 판정이 같다.

        판정 로직은 그대로다. 블로킹 명령의 종류만 갈아끼운다. 실기·가상 로봇에
        의존하지 않는다.
        """

        payload = _measure_against_app(block_seconds=0.3, blocking_kind="home")
        assert payload["blocking_kind"] == "home"
        assert sorted(payload["jog_statuses"]) == [200, 409]
        assert payload["immediate_409"] is True
        assert payload["jog_codes"][payload["jog_statuses"].index(409)] == (
            ControlErrorCode.MOTION_IN_FLIGHT.value
        )
        assert payload["emergency_stop_status"] == 200
        assert payload["runtime_stop_status"] == 200

    def test_home_body_is_allowlisted_and_carries_no_jog_fields(self) -> None:
        """home 은 axis·distance 를 받지 않는다. 새 kind 를 만들지도 않는다."""

        from rokey_p2.application.robot_control import SERIALIZED_KINDS
        from rokey_p2.schemas.robot import RobotCommandRequest

        body = estop.blocking_command("home", "home-0")
        RobotCommandRequest.model_validate(body)
        assert body["kind"] == "home"
        assert "axis" not in body
        assert "distance" not in body
        assert estop.blocking_command("jog", "jog-0") == estop.jog_command("jog-0")
        # 스크립트가 고를 수 있는 둘은 슬롯을 잡는 그 둘과 같아야 한다.
        assert set(estop.BLOCKING_KINDS) == {kind.value for kind in SERIALIZED_KINDS}
        with pytest.raises(ValueError):
            estop.blocking_command("stop", "stop-0")

    def test_cli_blocking_kind_defaults_to_jog_and_accepts_home(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        seen: list[str] = []

        def fake_measure(base_url: str, **kwargs: object) -> dict[str, object]:
            del base_url
            seen.append(str(kwargs["blocking_kind"]))
            return {"metric": "estop_entry", "blocking_kind": kwargs["blocking_kind"]}

        monkeypatch.setattr(estop, "measure", fake_measure)
        assert estop.main([]) == 0
        assert estop.main(["--blocking-kind", "home"]) == 0
        assert seen == ["jog", "home"]
        capsys.readouterr()
        # allowlist 밖 kind 는 argparse 에서 걸린다 — 스크립트가 계약을 넓히지 않는다.
        with pytest.raises(SystemExit):
            estop.main(["--blocking-kind", "stop"])
        capsys.readouterr()

    def test_measure_rejects_a_kind_outside_the_two(self) -> None:
        with pytest.raises(ValueError):
            estop.measure("http://127.0.0.1:1", operator_token=None, timeout=0.1, blocking_kind="x")


class TestGlassToGlass:
    def test_jsonl_delay_is_receive_minus_watermark(self) -> None:
        lines = [
            '{"watermark":"1.000000000","received":"1.020000000"}',
            '{"watermark":"2.000000000","received":"2.005000000"}',
        ]
        delays, skipped_clock, skipped_format = g2g.parse_events(lines)
        assert delays == pytest.approx([20.0, 5.0])
        assert skipped_clock == 0
        assert skipped_format == 0

    def test_clock_regression_is_skipped_not_zero(self) -> None:
        lines = [
            '{"watermark":"2.000000000","received":"1.000000000"}',
            '{"watermark":"1.000000000","received":"1.010000000"}',
        ]
        delays, skipped_clock, skipped_format = g2g.parse_events(lines)
        assert delays == pytest.approx([10.0])
        assert skipped_clock == 1
        assert skipped_format == 0

    def test_malformed_stamp_is_not_a_delay(self) -> None:
        lines = [
            "not-json",
            '{"watermark":"1.5","received":"1.000000000"}',
            '{"watermark":"1.000000000","received":"1.001000000"}',
        ]
        delays, skipped_clock, skipped_format = g2g.parse_events(lines)
        assert delays == pytest.approx([1.0])
        assert skipped_format == 2
        assert skipped_clock == 0

    def test_jpeg_com_watermark_roundtrip(self) -> None:
        frame = g2g.encode_watermark_jpeg("10.000000005")
        received = 10 * 1_000_000_000 + 5 + 40_000_000
        delays, skipped_clock, missing = g2g.delays_from_jpegs([(frame, received)])
        assert missing == 0
        assert skipped_clock == 0
        assert delays == pytest.approx([40.0])

    def test_missing_watermark_is_counted_not_filled(self) -> None:
        delays, skipped_clock, missing = g2g.delays_from_jpegs(
            [(b"\xff\xd8\xff\xd9", 1_000_000_000)]
        )
        assert delays == []
        assert missing == 1
        assert skipped_clock == 0

    def test_cli_prints_one_json_line(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        events = tmp_path / "events.jsonl"
        events.write_text(
            '{"watermark":"1.000000000","received":"1.150000000"}\n',
            encoding="utf-8",
        )
        assert g2g.main([str(events)]) == 0
        out = capsys.readouterr().out.strip()
        assert out.count("\n") == 0
        payload = json.loads(out)
        assert payload["metric"] == "glass_to_glass"
        assert payload["n"] == 1
        assert payload["p95_ms"] == pytest.approx(150.0)

    def test_p95_formula_matches_processing_script(self) -> None:
        samples = [float(value) for value in range(1, 21)]
        assert g2g.p95_of(samples) == p95.p95_of(samples)

    def test_jpeg_com_texts_walks_from_soi_and_ignores_entropy_ff_fe(self) -> None:
        comment = b"rokey_g2g stamp=1.000000000"
        length = len(comment) + 2
        header = b"\xff\xd8" + b"\xff\xfe" + length.to_bytes(2, "big") + comment
        entropy = b"\xff\xda" + b"\xff\xfe\x00\x10" + b"not-a-comment!!" + b"\xff\xd9"
        assert g2g.jpeg_com_texts(entropy) == []
        texts = g2g.jpeg_com_texts(header + entropy)
        assert texts == ["rokey_g2g stamp=1.000000000"]

    def test_live_url_posts_session_and_reads_mjpeg(self) -> None:
        frame = g2g.encode_watermark_jpeg("10.000000000")
        payload = _live_against_fake_stream([frame], max_frames=1)
        assert payload["metric"] == "glass_to_glass"
        assert payload["n"] == 1
        assert payload["missing_watermark"] == 0
        assert payload["p95_ms"] is not None


def _mjpeg_part(data: bytes) -> bytes:
    header = (
        f"--rokeyframe\r\nContent-Type: image/jpeg\r\nContent-Length: {len(data)}\r\n\r\n"
    ).encode("ascii")
    return header + data + b"\r\n"


class _FakeRobotHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        del format, args

    def _send(self, status: int, body: dict[str, object]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length) if length else b""
        path = self.path.split("?", 1)[0]
        if path == "/api/runtime/stop":
            self._send(200, {"ok": True, "code": "stopped"})
            return
        if path != "/api/robot/commands":
            self._send(404, {"ok": False})
            return
        body = json.loads(raw) if raw else {}
        if body.get("kind") == "emergency_stop":
            self._send(200, {"ok": True})
            return
        if body.get("kind") != self.server.blocking_kind:
            self._send(422, {"ok": False})
            return
        with self.server.state_lock:
            if self.server.jogs_in_flight >= 1:
                self._send(409, {"ok": False, "code": ControlErrorCode.MOTION_IN_FLIGHT.value})
                return
            self.server.jogs_in_flight += 1
        try:
            time.sleep(self.server.block_seconds)
            self._send(200, {"ok": True})
        finally:
            with self.server.state_lock:
                self.server.jogs_in_flight -= 1


class _FakeRobotServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    block_seconds: float
    blocking_kind: str
    jogs_in_flight: int
    state_lock: threading.Lock

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]) -> None:
        super().__init__(address, handler)
        self.block_seconds = 0.3
        self.blocking_kind = "jog"
        self.jogs_in_flight = 0
        self.state_lock = threading.Lock()


def _measure_against_fake_server(
    *, block_seconds: float, blocking_kind: str = "jog"
) -> dict[str, object]:
    server = _FakeRobotServer(("127.0.0.1", 0), _FakeRobotHandler)
    server.block_seconds = block_seconds
    server.blocking_kind = blocking_kind
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        return estop.measure(
            f"http://{host}:{port}",
            operator_token=None,
            timeout=5.0,
            blocking_kind=blocking_kind,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


@dataclass(slots=True)
class _SlowJogRobot(FakeRobotControl):
    """블로킹 kind 만 이벤트 루프를 양보한다. 슬롯이 점유된 동안 두 번째 요청이 들어온다.

    ``home`` 이 실기에서 완료를 기다리지 않고 반환한다는 것(T8)과 별개로, 여기서는
    슬롯이 잡혀 있는 창을 만들기 위해 fake 를 늦춘다. 이 지연은 측정 스크립트가
    아니라 fake 의 성질이고, 스크립트는 응답으로 완료를 판정하지 않는다.
    """

    block_seconds: float = 0.3
    blocking_kind: RobotCommandKind = RobotCommandKind.JOG

    async def execute(self, command: RobotCommand) -> CommandResult:
        self.commands.append(command)
        if command.kind is self.blocking_kind:
            await asyncio.sleep(self.block_seconds)
        return self.result


def _app_with_slow_jog(*, block_seconds: float, blocking_kind: str = "jog"):
    state = RuntimeStateStore()
    robot = _SlowJogRobot(
        observed=FAKE_OBSERVED,
        block_seconds=block_seconds,
        blocking_kind=RobotCommandKind(blocking_kind),
    )
    control = RobotControlService(
        runtime=state,
        robot=robot,
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=False, token="unused")
    return create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=False, token="unused", operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
    )


def _measure_against_app(*, block_seconds: float, blocking_kind: str = "jog") -> dict[str, object]:
    config = uvicorn.Config(
        _app_with_slow_jog(block_seconds=block_seconds, blocking_kind=blocking_kind),
        host="127.0.0.1",
        port=0,
        log_level="error",
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5.0
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("measure app server did not start")
        time.sleep(0.01)
    try:
        port = int(server.servers[0].sockets[0].getsockname()[1])
        return estop.measure(
            f"http://127.0.0.1:{port}",
            operator_token=None,
            timeout=5.0,
            blocking_kind=blocking_kind,
        )
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


class _FakeStreamHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        del format, args

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path != "/api/stream-session":
            self.send_error(404)
            return
        body = b'{"ok":true,"cookie":"rokey_stream"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header(
            "Set-Cookie",
            "rokey_stream=test-cookie; Path=/stream; HttpOnly; SameSite=strict",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path != "/stream/camera.camera.color.image_raw.compressed":
            self.send_error(404)
            return
        cookie = self.headers.get("Cookie", "")
        if "rokey_stream=test-cookie" not in cookie:
            self.send_error(401)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=rokeyframe")
        self.end_headers()
        for frame in self.server.frames:
            self.wfile.write(_mjpeg_part(frame))
            self.wfile.flush()


class _FakeStreamServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    frames: list[bytes]

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]) -> None:
        super().__init__(address, handler)
        self.frames = []


def _live_against_fake_stream(frames: list[bytes], *, max_frames: int) -> dict[str, object]:
    server = _FakeStreamServer(("127.0.0.1", 0), _FakeStreamHandler)
    server.frames = frames
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        pairs = g2g.collect_live_jpegs(
            f"http://{host}:{port}",
            operator_token=None,
            stream_path="/stream/camera.camera.color.image_raw.compressed",
            max_frames=max_frames,
            timeout=5.0,
        )
        delays, skipped_clock, missing = g2g.delays_from_jpegs(pairs)
        return g2g.summarize(
            delays,
            skipped_clock=skipped_clock,
            skipped_format=0,
            missing_watermark=missing,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


class TestFrameLoss:
    def test_m4_prime_style_summary_counts_lost_in_node(self) -> None:
        counts = dict.fromkeys(replay.COUNT_TOPICS, 589)
        counts[replay.DETECTIONS_TOPIC] = 511
        summary = replay.format_topic_counts(counts)
        payload = frame_loss.report(summary, "")
        assert payload["color_received"] == 589
        assert payload["depth_received"] == 589
        assert payload["camera_info_received"] == 1178
        assert payload["detections"] == 511
        assert payload["latency_lines"] == 0
        assert payload["lost_in_node"] == 78

    def test_topic_map_covers_replay_bag_count_topics(self) -> None:
        assert set(frame_loss.TOPIC_TO_FIELD) == set(replay.COUNT_TOPICS)
        assert frame_loss.LOG_PREFIX == p95.LOG_PREFIX
        assert frame_loss.LINE_PATTERN.pattern == p95.LINE_PATTERN.pattern
        assert frame_loss.SKIP_MARKER == p95.SKIP_MARKER

    def test_missing_topics_are_zero_and_lost_is_not_clamped(self) -> None:
        summary = "토픽 수신 요약\n  /rokey/detections: 3\n"
        payload = frame_loss.report(summary, "")
        assert payload["color_received"] == 0
        assert payload["depth_received"] == 0
        assert payload["camera_info_received"] == 0
        assert payload["detections"] == 3
        assert payload["lost_in_node"] == -3

    def test_last_summary_block_wins(self) -> None:
        text = (
            "토픽 수신 요약\n"
            "  /camera/camera/color/image_raw: 10\n"
            "  /rokey/detections: 10\n"
            "다른 출력\n"
            "토픽 수신 요약\n"
            "  /camera/camera/color/image_raw: 589\n"
            "  /rokey/detections: 511\n"
        )
        payload = frame_loss.report(text, "")
        assert payload["color_received"] == 589
        assert payload["detections"] == 511
        assert payload["lost_in_node"] == 78

    def test_latency_lines_match_p95_samples_not_skips(self) -> None:
        lines = [
            "[INFO] [1756950000.123456789] [detection_node]: "
            "rokey_latency processing_ms=12.500 dropped_total=3 stamp=1.000000005",
            "latency log skipped: 끝이 시작보다 앞섭니다 — 시계가 거꾸로 갔습니다",
            "dropping frame: busy",
            "rokey_latency processing_ms=8.000 dropped_total=4 stamp=1.000000000",
        ]
        samples, skipped, dropped = p95.parse_latency_log(lines)
        assert len(samples) == 2
        assert skipped == 1
        assert dropped == 4
        payload = frame_loss.report("", "\n".join(lines) + "\n")
        assert payload["latency_lines"] == 2

    def test_cli_prints_one_json_line(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        summary = tmp_path / "summary.txt"
        logs = tmp_path / "vision.log"
        summary.write_text(
            replay.format_topic_counts(
                {
                    replay.COLOR_IMAGE_TOPIC: 589,
                    replay.ALIGNED_DEPTH_TOPIC: 589,
                    replay.COLOR_INFO_TOPIC: 589,
                    replay.ALIGNED_INFO_TOPIC: 589,
                    replay.DETECTIONS_TOPIC: 511,
                }
            ),
            encoding="utf-8",
        )
        logs.write_text(
            "rokey_latency processing_ms=20.000 dropped_total=0 stamp=1.000000000\n"
            "latency log skipped: clock\n"
            "rokey_latency processing_ms=21.000 dropped_total=2 stamp=2.000000000\n",
            encoding="utf-8",
        )
        assert frame_loss.main([str(summary), str(logs)]) == 0
        out = capsys.readouterr().out.strip()
        assert out.count("\n") == 0
        payload = json.loads(out)
        assert list(payload) == [
            "color_received",
            "depth_received",
            "camera_info_received",
            "detections",
            "latency_lines",
            "lost_in_node",
        ]
        assert payload == {
            "color_received": 589,
            "depth_received": 589,
            "camera_info_received": 1178,
            "detections": 511,
            "latency_lines": 2,
            "lost_in_node": 78,
        }


def test_scripts_do_not_import_rclpy() -> None:
    for name in ("processing_p95", "estop_entry", "glass_to_glass", "frame_loss"):
        source = (MEASURE / f"{name}.py").read_text(encoding="utf-8")
        assert "rclpy" not in source
        assert "detection_node" not in source
