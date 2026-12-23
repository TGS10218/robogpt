"""Product telemetry WS is server-push only.

``shared/bridge-types.ts`` ``FORBIDDEN_BRIDGE_OPS`` names strings that must
not be treated as telemetry or as robot commands. This module only classifies
a parsed JSON object. Closing the socket is the HTTP layer's job.
"""

from __future__ import annotations

import json
from typing import Any

# Keep in lockstep with ``FORBIDDEN_BRIDGE_OPS`` in shared/bridge-types.ts
# (scripts/ci/check_bridge_contract.py).
FORBIDDEN_BRIDGE_OPS = frozenset(
    {
        "advertise",
        "publish",
        "call_service",
        "subscribe",
        "unsubscribe",
        "op",
        "webrtc-offer",
        "rosbridge",
    }
)


def payload_carries_forbidden_bridge_ops(payload: object) -> bool:
    return isinstance(payload, dict) and any(key in payload for key in FORBIDDEN_BRIDGE_OPS)


def websocket_json_payload(message: dict[str, Any]) -> object | None:
    """Parsed JSON from a Starlette ``receive`` dict, or None if it is not JSON."""
    if message.get("type") != "websocket.receive":
        return None
    raw = message.get("text")
    if raw is None:
        data = message.get("bytes")
        if not data:
            return None
        try:
            raw = data.decode("utf-8")
        except UnicodeDecodeError:
            return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None
