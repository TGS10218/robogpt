"""Real ProcessSupervisor over a fake Docker daemon.

A real HTTP server on a loopback port, not a mocked `http.client`. The thing
worth testing is what happens when the daemon answers badly or not at all, and
a mock that returns whatever it was told to return cannot fail the way a socket
fails.

The rule every test here checks one way or another: **a stop this adapter could
not confirm is a failed stop.** `RuntimeLifecycle` publishes idle only after
`stop()` returns ok, and idle is a claim the robot is safe. ADR 0002 refused to
wire `FakeProcessSupervisor` into the real root for exactly this reason, so an
implementation that guesses would be worse than the refusal it replaces.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from rokey_p2.adapters.docker.supervisor import (
    DEFAULT_TIMEOUT_SECONDS,
    START_PATH,
    DockerHostError,
    DockerProcessSupervisor,
    parse_docker_host,
)


class Route:
    """One canned answer, plus a record of what was asked for."""

    def __init__(self) -> None:
        self.status = 200
        self.body = b"{}"
        self.delay = 0.0
        self.requests: list[tuple[str, str]] = []


class _Handler(BaseHTTPRequestHandler):
    route: Route

    def _answer(self) -> None:
        self.route.requests.append((self.command, self.path))
        if self.route.delay:
            import time

            time.sleep(self.route.delay)
        self.send_response(self.route.status)
        self.send_header("Content-Length", str(len(self.route.body)))
        self.end_headers()
        if self.route.body:
            self.wfile.write(self.route.body)

    do_GET = _answer
    do_POST = _answer

    def log_message(self, *args: object) -> None:  # keep the test output clean
        return


@pytest.fixture
def daemon():
    """A fake Docker daemon on a loopback port, torn down with the test."""

    route = Route()
    handler = type("BoundHandler", (_Handler,), {"route": route})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield route, DockerProcessSupervisor(host=host, port=port, timeout_seconds=2.0)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def running_body(running: bool) -> bytes:
    return json.dumps({"State": {"Running": running, "Status": "running"}}).encode()


class TestParseDockerHost:
    def test_reads_the_compose_value(self):
        assert parse_docker_host("tcp://127.0.0.1:2375") == ("127.0.0.1", 2375)

    @pytest.mark.parametrize(
        "value",
        ["", "   ", "127.0.0.1:2375", "http://127.0.0.1:2375", "tcp://127.0.0.1", "tcp://"],
    )
    def test_anything_else_raises_rather_than_defaulting(self, value):
        # A guessed address would send container-stop requests somewhere nobody
        # reviewed. There is no safe default to fall back to.
        with pytest.raises(DockerHostError):
            parse_docker_host(value)

    def test_a_unix_socket_is_refused_on_purpose(self):
        # compose deliberately does not mount docker.sock into web-api.
        with pytest.raises(DockerHostError):
            parse_docker_host("unix:///var/run/docker.sock")

    def test_from_docker_host_builds_a_supervisor(self):
        supervisor = DockerProcessSupervisor.from_docker_host("tcp://127.0.0.1:2375")
        assert (supervisor.host, supervisor.port) == ("127.0.0.1", 2375)
        assert supervisor.timeout_seconds == DEFAULT_TIMEOUT_SECONDS


class TestIsManagedRunning:
    def test_a_running_container_reads_true(self, daemon):
        route, supervisor = daemon
        route.body = running_body(True)
        assert supervisor.is_managed_running("task") is True
        assert route.requests == [("GET", "/containers/task/json")]

    def test_a_stopped_container_reads_false(self, daemon):
        route, supervisor = daemon
        route.body = running_body(False)
        assert supervisor.is_managed_running("task") is False

    @pytest.mark.parametrize("status", [403, 404, 500, 502])
    def test_any_error_status_reads_false(self, daemon, status):
        route, supervisor = daemon
        route.status = status
        route.body = b'{"message":"nope"}'
        assert supervisor.is_managed_running("task") is False

    @pytest.mark.parametrize(
        "body", [b"not json", b"[]", b'{"State": "running"}', b'{"State": {}}', b"{}"]
    )
    def test_an_unreadable_body_reads_false(self, daemon, body):
        route, supervisor = daemon
        route.body = body
        assert supervisor.is_managed_running("task") is False

    def test_running_must_be_exactly_true(self, daemon):
        # Docker sends a real bool. A truthy string would be someone else's API.
        route, supervisor = daemon
        route.body = json.dumps({"State": {"Running": "true"}}).encode()
        assert supervisor.is_managed_running("task") is False

    def test_an_unreachable_daemon_reads_false_not_true(self):
        # False sends RuntimeLifecycle to "not managed", which stops without
        # publishing idle. True would send it on to stop a container we cannot
        # even see.
        supervisor = DockerProcessSupervisor(host="127.0.0.1", port=1, timeout_seconds=0.2)
        assert supervisor.is_managed_running("task") is False

    def test_the_container_name_is_quoted(self, daemon):
        route, supervisor = daemon
        route.body = running_body(True)
        supervisor.is_managed_running("rokey/task 1")
        assert route.requests == [("GET", "/containers/rokey%2Ftask%201/json")]


class TestContainerState:
    def test_running_and_stopped_are_not_missing(self, daemon):
        route, supervisor = daemon
        route.body = running_body(True)
        assert supervisor.container_state("robot-driver") == "running"
        route.body = running_body(False)
        assert supervisor.container_state("robot-driver") == "stopped"

    def test_404_is_missing_not_stopped(self, daemon):
        route, supervisor = daemon
        route.status = 404
        route.body = b'{"message":"No such container"}'
        assert supervisor.container_state("robot-driver") == "missing"


class TestStop:
    def test_204_is_a_stop(self, daemon):
        route, supervisor = daemon
        route.status = 204
        route.body = b""
        result = supervisor.stop("task")
        assert result.ok is True
        assert route.requests == [("POST", "/containers/task/stop")]

    def test_304_already_stopped_is_the_asked_for_state(self, daemon):
        route, supervisor = daemon
        route.status = 304
        route.body = b""
        assert supervisor.stop("task").ok is True

    def test_404_is_a_failure_naming_the_container(self, daemon):
        route, supervisor = daemon
        route.status = 404
        route.body = b'{"message":"No such container"}'
        result = supervisor.stop("task")
        assert result.ok is False
        assert "task" in result.message

    def test_403_says_the_proxy_refused_not_that_docker_did(self, daemon):
        # The whitelist is the likeliest cause of a 403 and the operator needs
        # to be sent to haproxy.cfg, not to the daemon.
        route, supervisor = daemon
        route.status = 403
        route.body = b""
        result = supervisor.stop("task")
        assert result.ok is False
        assert "whitelist" in result.message

    @pytest.mark.parametrize("status", [500, 502, 503])
    def test_a_server_error_is_a_failure_carrying_the_body(self, daemon, status):
        route, supervisor = daemon
        route.status = status
        route.body = b'{"message":"daemon is unwell"}'
        result = supervisor.stop("task")
        assert result.ok is False
        assert str(status) in result.message
        assert "daemon is unwell" in result.message

    def test_an_unreachable_daemon_is_a_failure_not_a_stop(self):
        supervisor = DockerProcessSupervisor(host="127.0.0.1", port=1, timeout_seconds=0.2)
        result = supervisor.stop("task")
        assert result.ok is False
        assert "unreachable" in result.message

    def test_a_daemon_that_never_answers_is_a_failure_not_a_stop(self, daemon):
        route, supervisor = daemon
        route.delay = 5.0  # longer than the 2.0s timeout this fixture uses
        result = supervisor.stop("task")
        assert result.ok is False
        assert "unreachable" in result.message

    def test_a_long_error_body_is_truncated(self, daemon):
        route, supervisor = daemon
        route.status = 500
        route.body = b"x" * 5_000
        assert len(supervisor.stop("task").message) < 400


class TestStart:
    def test_204_is_a_start(self, daemon):
        route, supervisor = daemon
        route.status = 204
        route.body = b""
        result = supervisor.start("robot-driver")
        assert result.ok is True
        assert route.requests == [("POST", "/containers/robot-driver/start")]


class TestStaysInsideTheProxyWhitelist:
    """`docker/socket-proxy/haproxy.cfg` allows three shapes. Only three are used."""

    def test_only_the_three_allowed_paths_are_ever_requested(self, daemon):
        route, supervisor = daemon
        route.body = running_body(True)
        supervisor.is_managed_running("task")
        route.status = 204
        route.body = b""
        supervisor.stop("task")
        supervisor.start("task")

        assert route.requests == [
            ("GET", "/containers/task/json"),
            ("POST", "/containers/task/stop"),
            ("POST", "/containers/task/start"),
        ]

    def test_the_module_names_no_other_docker_endpoint(self):
        from pathlib import Path

        source = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "rokey_p2"
            / "adapters"
            / "docker"
            / "supervisor.py"
        ).read_text(encoding="utf-8")
        for forbidden in ("/containers/json", "/exec", "/kill", "/images"):
            assert forbidden not in source
        assert START_PATH in source

    def test_the_paths_match_the_haproxy_regexes(self):
        import re
        from pathlib import Path

        from rokey_p2.adapters.docker.supervisor import INSPECT_PATH, START_PATH, STOP_PATH

        config = (
            Path(__file__).resolve().parents[1] / "docker" / "socket-proxy" / "haproxy.cfg"
        ).read_text(encoding="utf-8")
        inspect_re = _acl_regex(config, "path_inspect")
        stop_re = _acl_regex(config, "path_stop")
        start_re = _acl_regex(config, "path_start")

        assert re.match(inspect_re, INSPECT_PATH.format(name="task"))
        assert re.match(stop_re, STOP_PATH.format(name="task"))
        assert re.match(start_re, START_PATH.format(name="robot-driver"))
        assert not re.match(inspect_re, STOP_PATH.format(name="task"))
        assert not re.match(stop_re, START_PATH.format(name="task"))


def _acl_regex(config: str, acl_name: str) -> str:
    for line in config.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0] == "acl" and parts[1] == acl_name:
            return parts[3]
    raise AssertionError(f"haproxy.cfg has no acl named {acl_name}")


class TestTimeoutBudget:
    def test_the_default_outlasts_dockers_own_stop_grace(self):
        # Docker's default SIGTERM grace before SIGKILL is 10s. Giving up
        # sooner would report a failure while the daemon is doing exactly what
        # it was asked.
        assert DEFAULT_TIMEOUT_SECONDS > 10.0

    def test_the_default_fits_inside_the_safe_stop_sequence(self):
        # RuntimeLifecycle budgets 30s for the whole sequence, of which the
        # estop step may take 2s. A client that outlasted the rest would lose
        # its specific diagnosis to the sequence timeout.
        assert DEFAULT_TIMEOUT_SECONDS < 30.0 - 2.0
