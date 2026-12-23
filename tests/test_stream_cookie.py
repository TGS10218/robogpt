"""The signing and verifying halves live in different images. Keep them equal."""

import pytest
from rokey_p2_stream.cookie import COOKIE_NAME, CookieVerifier, cookie_from_header
from rokey_p2_stream.gateway import authorize

from rokey_p2.api.stream_session import COOKIE_NAME as API_COOKIE_NAME
from rokey_p2.api.stream_session import StreamSessionIssuer

SECRET = "stream-secret"
NOW = 1_000.0


def pair(*, secret: str = SECRET, max_age: int = 300) -> tuple[StreamSessionIssuer, CookieVerifier]:
    issuer = StreamSessionIssuer(secret=secret, max_age_seconds=max_age, clock=lambda: NOW)
    verifier = CookieVerifier(secret=secret, clock=lambda: NOW)
    return issuer, verifier


def test_both_halves_agree_on_the_cookie_name() -> None:
    assert COOKIE_NAME == API_COOKIE_NAME


def test_gateway_accepts_what_web_api_issued() -> None:
    issuer, verifier = pair()

    assert verifier.verify(issuer.issue().value)


def test_the_two_implementations_return_the_same_verdict() -> None:
    # The real drift guard: whatever web-api's own verifier says, the gateway's
    # says too. A divergence here means the stream is open or broken.
    issuer, verifier = pair()
    valid = issuer.issue().value
    candidates = [
        valid,
        valid[:-1] + ("0" if valid.endswith("1") else "1"),  # tampered signature
        valid.replace(".", "", 1),
        "",
        "..",
        "not-a-cookie",
        "abc.nonce.signature",
        f"{int(NOW) - 1}.nonce.signature",  # expired shape
        valid.upper(),
    ]

    for candidate in candidates:
        assert verifier.verify(candidate) is issuer.verify(candidate), candidate


def test_expiry_is_enforced_by_the_gateway_too() -> None:
    issuer = StreamSessionIssuer(secret=SECRET, max_age_seconds=60, clock=lambda: NOW)
    value = issuer.issue().value
    expired = CookieVerifier(secret=SECRET, clock=lambda: NOW + 61)
    still_valid = CookieVerifier(secret=SECRET, clock=lambda: NOW + 59)

    assert still_valid.verify(value)
    assert not expired.verify(value)


def test_a_different_secret_never_verifies() -> None:
    issuer, _ = pair()
    other = CookieVerifier(secret="other-secret", clock=lambda: NOW)

    assert not other.verify(issuer.issue().value)


def test_missing_secret_denies_instead_of_allowing() -> None:
    issuer, _ = pair()
    unconfigured = CookieVerifier(secret=None, clock=lambda: NOW)

    assert not unconfigured.verify(issuer.issue().value)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (f"{COOKIE_NAME}=abc", "abc"),
        (f"other=1; {COOKIE_NAME}=abc", "abc"),
        (f"  {COOKIE_NAME}=abc ; other=2", "abc"),
        ("other=1", None),
        ("", None),
        (f"{COOKIE_NAME}", None),
    ],
)
def test_cookie_header_parsing(header: str, expected: str | None) -> None:
    assert cookie_from_header(header) == expected


def test_authorize_requires_the_cookie_and_never_a_query_ticket() -> None:
    # §9-2: a ticket in a URL leaks through logs, history and Referer. The
    # gateway reads the Cookie header and nothing else.
    issuer, verifier = pair()
    value = issuer.issue().value

    assert authorize(f"{COOKIE_NAME}={value}", verifier)
    assert not authorize(None, verifier)
    assert not authorize("", verifier)
    assert not authorize(f"ticket={value}", verifier)
    assert not authorize(f"{COOKIE_NAME}=tampered", verifier)
