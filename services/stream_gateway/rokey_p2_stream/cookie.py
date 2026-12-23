"""Stream cookie verification — the gateway half of the shared-secret contract.

web-api signs (`rokey_p2.api.stream_session.StreamSessionIssuer.issue`), the
gateway verifies. The two live in different images, so this is a deliberate
second implementation rather than a shared import: the stream image does not
install the control-plane package, and making it do so would put FastAPI and the
robot ports one import away from the observation plane.

The cost of a second implementation is drift, so `tests/test_stream_cookie.py`
cross-checks both against the same tokens. If that test fails, the two halves
disagree and the stream is either open or broken — never silently either.

Query-string tickets are not accepted here at all (§9-2): a ticket in a URL
leaks through logs, history and Referer. The cookie is the only credential.
"""

import hashlib
import hmac
import time
from collections.abc import Callable
from dataclasses import dataclass, field

COOKIE_NAME = "rokey_stream"


def _sign(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


@dataclass(frozen=True, slots=True)
class CookieVerifier:
    secret: str | None = field(repr=False)
    clock: Callable[[], float] = field(default=time.time)

    def verify(self, value: str) -> bool:
        """Stateless check of `<expires>.<nonce>.<hmac>`. No secret means no access."""

        if not self.secret:
            return False
        expires_text, first_dot, rest = value.partition(".")
        nonce, second_dot, signature = rest.partition(".")
        if not (first_dot and second_dot and nonce):
            return False
        if not (expires_text.isascii() and expires_text.isdigit()):
            return False
        expected = _sign(self.secret, f"{expires_text}.{nonce}").encode("ascii")
        if not hmac.compare_digest(signature.encode("utf-8"), expected):
            return False
        return int(expires_text) > self.clock()


def cookie_from_header(header: str) -> str | None:
    """Pull the stream cookie out of a raw `Cookie:` header value."""

    for part in header.split(";"):
        name, separator, value = part.strip().partition("=")
        if separator and name == COOKIE_NAME:
            return value
    return None
