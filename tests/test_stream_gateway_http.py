"""stream-gateway HTTP 핸들러 계약. CI 에는 aiohttp 가 없다.

aiohttp 는 stream 이미지(`docker/stream.Dockerfile`)의 의존성이고 web-api
(FastAPI) 스택이 아니다. `pyproject.toml` 에 넣지 않는다. 이 파일은
importorskip 으로 CI 에서 통째로 skip 된다.

실행: `pytest tests/test_stream_gateway_http.py`
compose-up 불필요. ScriptedBuffer 가 프레임을 즉시 돌려 FRAME_TIMEOUT 을 기다리지 않는다.
JSON 요청 바디는 이 프로세스에 없다 — GET /healthz 와 GET /stream/<slug> 만 받는다.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from rokey_p2_stream.cookie import COOKIE_NAME, CookieVerifier
from rokey_p2_stream.frames import CONTENT_TYPE, Frame, mjpeg_part
from rokey_p2_stream.gateway import FRAME_TIMEOUT_SECONDS, FrameStore, build_app
from rokey_p2_stream.topics import StreamTopic

from rokey_p2.api.stream_session import StreamSessionIssuer

pytest.importorskip("aiohttp", exc_type=ImportError)

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

SECRET = "stream-secret"
NOW = 1_000.0
COLOR = StreamTopic(
    name="/camera/camera/color/image_raw/compressed",
    type="sensor_msgs/msg/CompressedImage",
)


class ScriptedBuffer:
    """wait_for_next 가 즉시 반환한다. FRAME_TIMEOUT_SECONDS 를 실제로 기다리지 않는다."""

    def __init__(self, frames: list[Frame | None]) -> None:
        self._frames = list(frames)
        self.after_values: list[int] = []

    def wait_for_next(self, after: int, timeout: float) -> Frame | None:
        self.after_values.append(after)
        assert timeout == FRAME_TIMEOUT_SECONDS
        if not self._frames:
            return None
        return self._frames.pop(0)


class StoreWithScript(FrameStore):
    def __init__(self, buffer: ScriptedBuffer) -> None:
        super().__init__((COLOR,))
        self._scripted = buffer

    def get(self, slug: str) -> ScriptedBuffer | None:  # type: ignore[override]
        if slug == COLOR.slug:
            return self._scripted
        return None


def _verifier(*, clock: float = NOW) -> CookieVerifier:
    return CookieVerifier(secret=SECRET, clock=lambda: clock)


def _valid_cookie() -> str:
    return StreamSessionIssuer(secret=SECRET, max_age_seconds=300, clock=lambda: NOW).issue().value


def _cookie_header(value: str) -> dict[str, str]:
    return {"Cookie": f"{COOKIE_NAME}={value}"}


def _store() -> FrameStore:
    return FrameStore((COLOR,))


def _run(coro):
    return asyncio.run(asyncio.wait_for(coro, timeout=1.0))


async def _request(
    store: FrameStore,
    verifier: CookieVerifier,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    app = build_app(store, verifier)
    async with TestClient(TestServer(app)) as client:
        response = await client.request(method, path, headers=headers)
        body = await response.read()
        header_map = {key: value for key, value in response.headers.items()}
        return response.status, header_map, body


def test_healthz_reports_ok_and_store_slugs() -> None:
    store = _store()

    async def scenario() -> None:
        status, _, body = await _request(store, _verifier(), "GET", "/healthz")
        payload = json.loads(body)
        assert status == 200
        assert payload == {"ok": True, "topics": list(store.slugs())}

    _run(scenario())


def test_stream_without_cookie_is_401_without_www_authenticate() -> None:
    async def scenario() -> None:
        status, headers, body = await _request(
            _store(), _verifier(), "GET", f"/stream/{COLOR.slug}"
        )
        payload = json.loads(body)
        assert status == 401
        assert payload == {"ok": False, "auth": "required"}
        assert "WWW-Authenticate" not in headers
        assert not any(name.lower() == "www-authenticate" for name in headers)

    _run(scenario())


def test_stream_forged_cookie_is_401() -> None:
    async def scenario() -> None:
        status, _, body = await _request(
            _store(),
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header("not-a-real-cookie"),
        )
        assert status == 401
        assert json.loads(body) == {"ok": False, "auth": "required"}

    _run(scenario())


def test_stream_expired_cookie_is_401() -> None:
    cookie = _valid_cookie()

    async def scenario() -> None:
        status, _, body = await _request(
            _store(),
            _verifier(clock=NOW + 10_000),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header(cookie),
        )
        assert status == 401
        assert json.loads(body) == {"ok": False, "auth": "required"}

    _run(scenario())


def test_missing_cookie_is_401_even_for_an_unknown_slug() -> None:
    """인증이 슬러그 조회보다 먼저다. 404 는 토픽 존재를 누설한다."""

    async def scenario() -> None:
        status, _, body = await _request(_store(), _verifier(), "GET", "/stream/does.not.exist")
        assert status == 401
        assert json.loads(body) == {"ok": False, "auth": "required"}

    _run(scenario())


def test_valid_cookie_unknown_slug_is_404() -> None:
    async def scenario() -> None:
        status, _, body = await _request(
            _store(),
            _verifier(),
            "GET",
            "/stream/does.not.exist",
            headers=_cookie_header(_valid_cookie()),
        )
        assert status == 404
        assert json.loads(body) == {"ok": False, "error": "unknown topic"}

    _run(scenario())


def test_valid_cookie_known_slug_is_mjpeg_no_store() -> None:
    store = StoreWithScript(ScriptedBuffer([None]))

    async def scenario() -> None:
        status, headers, _body = await _request(
            store,
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header(_valid_cookie()),
        )
        assert status == 200
        assert headers["Content-Type"] == CONTENT_TYPE
        assert headers["Cache-Control"] == "no-store"

    _run(scenario())


def test_stream_writes_two_mjpeg_parts_in_order() -> None:
    first = Frame(data=b"jpeg-one", sequence=1)
    second = Frame(data=b"jpeg-two", sequence=2)
    buffer = ScriptedBuffer([first, second, None])
    store = StoreWithScript(buffer)

    async def scenario() -> None:
        status, _, body = await _request(
            store,
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header(_valid_cookie()),
        )
        assert status == 200
        assert body == mjpeg_part(first.data) + mjpeg_part(second.data)

    _run(scenario())


def test_seen_advances_to_frame_sequence_so_the_same_frame_is_not_resent() -> None:
    frame = Frame(data=b"only-once", sequence=7)
    buffer = ScriptedBuffer([frame, None])
    store = StoreWithScript(buffer)

    async def scenario() -> None:
        status, _, body = await _request(
            store,
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header(_valid_cookie()),
        )
        assert status == 200
        assert body == mjpeg_part(frame.data)
        assert buffer.after_values == [0, frame.sequence]

    _run(scenario())


def test_wait_timeout_ends_the_response_without_500() -> None:
    store = StoreWithScript(ScriptedBuffer([None]))

    async def scenario() -> None:
        status, _, body = await _request(
            store,
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header(_valid_cookie()),
        )
        assert status == 200
        assert body == b""

    _run(scenario())


def test_empty_cookie_value_is_401() -> None:
    async def scenario() -> None:
        status, headers, body = await _request(
            _store(),
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers=_cookie_header(""),
        )
        assert status == 401
        assert json.loads(body) == {"ok": False, "auth": "required"}
        assert "WWW-Authenticate" not in headers

    _run(scenario())


def test_wrong_cookie_name_is_401() -> None:
    async def scenario() -> None:
        status, _, body = await _request(
            _store(),
            _verifier(),
            "GET",
            f"/stream/{COLOR.slug}",
            headers={"Cookie": f"session={_valid_cookie()}"},
        )
        assert status == 401
        assert json.loads(body) == {"ok": False, "auth": "required"}

    _run(scenario())


@pytest.mark.parametrize("method", ["POST", "PUT"])
@pytest.mark.parametrize("path", ["/healthz", f"/stream/{COLOR.slug}"])
def test_non_get_on_registered_routes_is_405(method: str, path: str) -> None:
    """add_get only. The router rejects the method before authorize."""

    async def scenario() -> None:
        status, headers, body = await _request(_store(), _verifier(), method, path)
        assert status == 405
        assert "json" not in headers.get("Content-Type", "").lower()
        assert b"unknown topic" not in body
        assert b"auth" not in body

    _run(scenario())


def test_unknown_path_is_404_and_does_not_name_topics() -> None:
    async def scenario() -> None:
        status, _, body = await _request(
            _store(),
            _verifier(),
            "GET",
            "/no-such-route",
            headers=_cookie_header(_valid_cookie()),
        )
        assert status == 404
        assert b"unknown topic" not in body

    _run(scenario())
