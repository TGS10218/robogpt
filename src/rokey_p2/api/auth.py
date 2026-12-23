"""Operator authentication kept separate from domain and application code."""

import hmac
from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import Request

HEADER = "X-Operator-Token"
VIEW_HEADER = "X-View-Token"


def token_matches(provided: str, expected: str) -> bool:
    """Constant-time comparison that treats any undecodable header value as a mismatch."""
    try:
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
    except UnicodeEncodeError:
        return False


class OperatorAuthError(RuntimeError):
    def __init__(self, *, status: int, kind: str, message: str) -> None:
        self.status = status
        self.kind = kind
        self.message = message
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class OperatorAuthenticator:
    enabled: bool
    token: str | None = field(repr=False)

    def check(self, provided: str | None) -> None:
        if not self.enabled:
            return
        if not self.token:
            raise OperatorAuthError(
                status=503,
                kind="unconfigured",
                message="operator authentication is enabled but no token is configured",
            )
        if provided is None or not token_matches(provided, self.token):
            raise OperatorAuthError(
                status=401,
                kind="required",
                message="a valid operator token is required",
            )

    def dependency(self, request: Request) -> None:
        self.check(request.headers.get(HEADER))


@dataclass(frozen=True, slots=True)
class ViewAuthenticator:
    """Read-only routes: the view token or the operator token satisfies the check.

    Shares the enable switch with operator auth so the explicit local fake mode
    stays open and any authenticated deployment protects every non-health route.
    """

    enabled: bool
    token: str | None = field(repr=False)
    operator: OperatorAuthenticator

    def check(self, headers: Mapping[str, str]) -> None:
        if not self.enabled:
            return
        if not self.token:
            raise OperatorAuthError(
                status=503,
                kind="unconfigured",
                message="view authentication is enabled but no view token is configured",
            )
        view = headers.get(VIEW_HEADER)
        if view is not None and token_matches(view, self.token):
            return
        operator = headers.get(HEADER)
        if (
            operator is not None
            and self.operator.token
            and token_matches(operator, self.operator.token)
        ):
            return
        raise OperatorAuthError(
            status=401,
            kind="required",
            message="a valid view token is required",
        )

    def dependency(self, request: Request) -> None:
        self.check(request.headers)
