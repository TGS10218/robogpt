"""Real `ProcessSupervisor` over the docker-socket-proxy.

Until now the only implementation was `FakeProcessSupervisor`, and ADR 0002
forbade wiring it into the real composition root because it reports a stop it
never performed. `main_ros.py` refusing to start was the safer of the two
available answers. This is the third answer.

**Three calls, no more.** `docker/socket-proxy/haproxy.cfg` allows
`GET /containers/{id}/json`, `POST /containers/{id}/stop`, and
`POST /containers/{id}/start`. Everything else is 403 at the proxy. That
whitelist is the security boundary, and this module is written to stay
inside it — no listing, no exec, no kill. If a future need appears, the
proxy config is the thing to review, not this file. Start is only for
the compose ``robot-driver`` name; it is not a host ``ros2 launch``.

**Nothing here turns a failure into a success.** A refused connection, a
timeout, a 403 from the proxy, a 5xx from the daemon: all of them are
`CommandResult(False, ...)`. A supervisor that guesses "probably stopped" is
worse than none, because `RuntimeLifecycle` only publishes idle after this
returns ok, and idle is a claim that the robot is safe.

`http.client` rather than `requests` or `docker`: two endpoints over loopback
need no dependency, and the SDK would pull a socket client that can reach far
more of the API than the proxy allows.

Deliberately sync. `ProcessSupervisor` is sync by ADR 0002 decision 2, and
`RuntimeLifecycle` reaches it through `asyncio.to_thread` after estop has
already returned.
"""

from __future__ import annotations

import http.client
import json
import urllib.parse
from dataclasses import dataclass

from rokey_p2.ports.robot import CommandResult

INSPECT_PATH = "/containers/{name}/json"
STOP_PATH = "/containers/{name}/stop"
START_PATH = "/containers/{name}/start"

DEFAULT_TIMEOUT_SECONDS = 20.0
"""How long to wait on one proxy call.

Longer than Docker's own default stop grace (10s), so this client does not give
up while the daemon is still doing exactly what it was asked; short enough to
stay inside the safe-stop sequence budget, so the specific diagnosis
("the daemon did not answer") survives instead of being swallowed by the
sequence timeout.
"""

_STOP_SUCCESS = {204, 304}
"""204 stopped it. 304 means it was already stopped — the asked-for state."""

_START_SUCCESS = {204, 304}
"""204 started it. 304 means it was already running — the asked-for state."""


class DockerHostError(ValueError):
    """`DOCKER_HOST` is missing or not a form this adapter can use."""


def parse_docker_host(value: str) -> tuple[str, int]:
    """`tcp://127.0.0.1:2375` to (host, port). No default is guessed.

    A wrong address here would send container-stop requests somewhere nobody
    reviewed, so an unset or unexpected value raises rather than falling back.
    `unix://` is refused on purpose: compose deliberately does not mount
    `docker.sock` into this container, and accepting the scheme would invite
    someone to try.
    """

    text = (value or "").strip()
    if not text:
        raise DockerHostError("DOCKER_HOST is empty; the socket proxy address is required")
    if not text.startswith("tcp://"):
        raise DockerHostError(
            f"DOCKER_HOST must be tcp://host:port through the socket proxy, got {text!r}"
        )
    parsed = urllib.parse.urlsplit(text)
    if parsed.hostname is None or parsed.port is None:
        raise DockerHostError(f"DOCKER_HOST is missing a host or port: {text!r}")
    return parsed.hostname, parsed.port


@dataclass(frozen=True, slots=True)
class DockerProcessSupervisor:
    """Stop and inspect one managed container through the proxy."""

    host: str
    port: int
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_docker_host(
        cls, value: str, *, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ) -> DockerProcessSupervisor:
        host, port = parse_docker_host(value)
        return cls(host=host, port=port, timeout_seconds=timeout_seconds)

    # -- ProcessSupervisor ---------------------------------------------------

    def is_managed_running(self, name: str) -> bool:
        """Whether the container is up, as the daemon reports it.

        False on any error, and that is the safe direction: `RuntimeLifecycle`
        reads a False as "not managed by this server" and stops without
        publishing idle. Returning True on an unreachable daemon would send it
        on to `stop`, and a stop we cannot confirm is the failure mode this
        whole path exists to avoid.
        """

        status, body = self._request("GET", INSPECT_PATH.format(name=_quote(name)))
        if status != 200:
            return False
        try:
            payload = json.loads(body)
        except (ValueError, TypeError):
            return False
        if not isinstance(payload, dict):
            # A JSON array parses fine and then has no `.get`. An exception
            # escaping here would surface as a 500 instead of a safe-stop
            # outcome, so shape is checked rather than assumed.
            return False
        state = payload.get("State")
        if not isinstance(state, dict):
            return False
        return state.get("Running") is True

    def stop(self, name: str) -> CommandResult:
        """Stop the container. Only the daemon's own success counts."""

        status, body = self._request("POST", STOP_PATH.format(name=_quote(name)))
        if status in _STOP_SUCCESS:
            return CommandResult(True, f"{name} stopped")
        if status == 0:
            return CommandResult(False, f"docker proxy unreachable: {body}")
        if status == 403:
            return CommandResult(
                False,
                f"docker proxy refused {STOP_PATH.format(name=name)} — "
                "the haproxy whitelist does not allow it",
            )
        if status == 404:
            return CommandResult(False, f"no such container: {name}")
        return CommandResult(False, f"docker returned {status}: {_short(body)}")

    def container_state(self, name: str) -> str:
        """``running``, ``stopped``, or ``missing``. Errors are missing."""

        status, body = self._request("GET", INSPECT_PATH.format(name=_quote(name)))
        if status == 404:
            return "missing"
        if status != 200:
            return "missing"
        try:
            payload = json.loads(body)
        except (ValueError, TypeError):
            return "missing"
        if not isinstance(payload, dict):
            return "missing"
        state = payload.get("State")
        if not isinstance(state, dict):
            return "missing"
        if state.get("Running") is True:
            return "running"
        return "stopped"

    def start(self, name: str) -> CommandResult:
        """Start the container. Only the daemon's own success counts."""

        status, body = self._request("POST", START_PATH.format(name=_quote(name)))
        if status in _START_SUCCESS:
            return CommandResult(True, f"{name} started")
        if status == 0:
            return CommandResult(False, f"docker proxy unreachable: {body}")
        if status == 403:
            return CommandResult(
                False,
                f"docker proxy refused {START_PATH.format(name=name)} — "
                "the haproxy whitelist does not allow it",
            )
        if status == 404:
            return CommandResult(False, f"no such container: {name}")
        return CommandResult(False, f"docker returned {status}: {_short(body)}")

    # -- transport -----------------------------------------------------------

    def _request(self, method: str, path: str) -> tuple[int, str]:
        """One call. Status 0 with the reason means the call never landed.

        Transport failure is reported as data rather than raised: every caller
        here has to turn it into a `CommandResult` or a False anyway, and an
        exception crossing `asyncio.to_thread` would surface as a 500 instead
        of the safe-stop outcome the operator needs to read.
        """

        connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout_seconds)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            body = response.read().decode("utf-8", errors="replace")
            return response.status, body
        except (OSError, http.client.HTTPException) as error:
            return 0, f"{type(error).__name__}: {error}"
        finally:
            connection.close()


def _quote(name: str) -> str:
    return urllib.parse.quote(name, safe="")


def _short(body: str) -> str:
    text = " ".join(body.split())
    return text[:200]
