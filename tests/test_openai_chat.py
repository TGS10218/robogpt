"""OpenAI chat adapter talks HTTP; it does not import the openai SDK."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from rokey_p2.adapters.openai_chat import OpenAIChatError, OpenAIChatResponder


class Route:
    def __init__(self) -> None:
        self.status = 200
        self.body = json.dumps({"choices": [{"message": {"content": "  안녕하세요.  "}}]}).encode()
        self.requests: list[tuple[str, str]] = []
        self.payloads: list[dict[str, object]] = []


class _Handler(BaseHTTPRequestHandler):
    route: Route

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        self.route.payloads.append(json.loads(raw.decode("utf-8")))
        self.route.requests.append((self.command, self.path))
        self.send_response(self.route.status)
        self.send_header("Content-Length", str(len(self.route.body)))
        self.end_headers()
        self.wfile.write(self.route.body)

    def log_message(self, *args: object) -> None:
        return


@pytest.fixture
def daemon():
    route = Route()
    handler = type("Bound", (_Handler,), {"route": route})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield route, f"http://{host}:{port}/v1/chat/completions"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_reply_reads_choice_content(daemon) -> None:
    route, url = daemon
    chat = OpenAIChatResponder(api_key="sk-test", url=url, timeout_seconds=2.0)
    text = asyncio.run(chat.reply("안녕"))
    assert text == "안녕하세요."
    assert route.requests == [("POST", "/v1/chat/completions")]


def test_http_error_is_openai_chat_error(daemon) -> None:
    route, url = daemon
    route.status = 401
    route.body = b'{"error":"nope"}'
    chat = OpenAIChatResponder(api_key="sk-test", url=url, timeout_seconds=2.0)
    with pytest.raises(OpenAIChatError):
        asyncio.run(chat.reply("안녕"))


def test_from_env_without_key_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert OpenAIChatResponder.from_env() is None


def test_reply_appends_context_to_system_prompt(daemon) -> None:
    route, url = daemon
    chat = OpenAIChatResponder(api_key="sk-test", url=url, timeout_seconds=2.0)
    asyncio.run(chat.reply("안녕", context="robot: link=connected"))
    system = route.payloads[0]["messages"][0]["content"]
    assert "robot: link=connected" in system
    assert "not a command" in system.lower() or "Observed cell state" in system
    assert "RoboGPT" in system
