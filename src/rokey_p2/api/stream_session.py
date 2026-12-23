"""Stream cookie issuance: web-api signs, the stream gateway verifies with the shared secret.

The cookie is HttpOnly, SameSite=Strict and scoped to /stream so it never reaches
the API routes; query-string tickets are forbidden (docs/architecture/web-ros.md §9-2).
"""

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from rokey_p2.api.auth import OperatorAuthError

COOKIE_NAME = "rokey_stream"
COOKIE_PATH = "/stream"


@dataclass(frozen=True, slots=True)
class StreamSession:
    value: str
    expires_at: datetime
    max_age_seconds: int


def _sign(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


@dataclass(frozen=True, slots=True)
class StreamSessionIssuer:
    secret: str | None = field(repr=False)
    max_age_seconds: int = 300
    secure: bool = True
    clock: Callable[[], float] = field(default=time.time)

    def issue(self) -> StreamSession:
        if not self.secret:
            raise OperatorAuthError(
                status=503,
                kind="unconfigured",
                message="stream cookie secret is not configured",
            )
        expires = int(self.clock()) + self.max_age_seconds
        payload = f"{expires}.{secrets.token_urlsafe(16)}"
        return StreamSession(
            value=f"{payload}.{_sign(self.secret, payload)}",
            expires_at=datetime.fromtimestamp(expires, UTC),
            max_age_seconds=self.max_age_seconds,
        )

    def verify(self, value: str) -> bool:
        """Stateless check the stream gateway runs with the same secret."""
        if not self.secret:
            return False
        expires_text, first_dot, rest = value.partition(".")
        nonce, second_dot, signature = rest.partition(".")
        if not (first_dot and second_dot and nonce):
            return False
        if not (expires_text.isascii() and expires_text.isdigit()):
            return False
        expected = _sign(self.secret, f"{expires_text}.{nonce}").encode("ascii")
        try:
            provided = signature.encode("utf-8")
        except UnicodeEncodeError:
            return False
        if not hmac.compare_digest(provided, expected):
            return False
        return int(expires_text) > self.clock()
