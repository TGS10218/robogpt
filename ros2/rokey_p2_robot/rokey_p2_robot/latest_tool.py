"""Latest ``tool0`` attitude from TF. No DH, no detection stamp.

``posx.py`` stays rclpy-free. This module only talks to a TF buffer; the node
builds ``Time()`` (latest, not ``header.stamp``) the way the worker does for
the parallel-jaw twin (#626). The conversion of that quaternion to ZYZ is
still ``zyz_degrees`` — one function, two sources.
"""

from __future__ import annotations

from typing import Any

# Same flange frame the worker uses (`rokey_p2_task.topics.TOOL_FRAME`).
TOOL_FRAME = "tool0"


def lookup_tool_xyzw(
    buffer: Any,
    *,
    base_frame: str,
    stamp: Any,
    timeout: Any,
) -> tuple[float, float, float, float] | None:
    """``base <- tool0`` at ``stamp``, or None. Absence is not identity."""

    if not base_frame:
        return None
    try:
        message = buffer.lookup_transform(
            base_frame,
            TOOL_FRAME,
            stamp,
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001 - missing live wrist is absence, not IK
        return None
    rotation = message.transform.rotation
    return (
        float(rotation.x),
        float(rotation.y),
        float(rotation.z),
        float(rotation.w),
    )
