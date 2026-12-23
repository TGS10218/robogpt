"""Release point for the worker, read from the overlay web-api already uses.

`ExecuteMotionStage.srv` carries the *candidate* pose and no place fields (IDL
frozen 09-10), and the web plane must not send coordinates the operator did not
choose (ADR 0004 decision 1). So PLACE lives in
`config/local/pick_and_place.local.yaml` — the file `pnp_config` reads for
`place_pose_mm` — and this module reads the same two keys with a parser shaped
like `pnp_config.parse_pick_and_place_mapping`. Standard library only; the
worker cannot import `rokey_p2`.

Read per request on purpose: moving the plate is an edit here, not a worker
restart. A missing or malformed value is a refusal, never a default.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

Point3 = tuple[float, float, float]

BLOCK_KEY = "pick_and_place:"
PLACE_POSE_KEY = "place_pose_mm"
PLACE_ABOVE_KEY = "place_above_mm"


@dataclass(frozen=True, slots=True)
class PlaceConfig:
    """Metres. `position_m` None means grasp-only."""

    position_m: Point3 | None
    above_m: float


def _scalar(value: str) -> object:
    if value == "" or value in {"null", "~", "Null", "NULL"}:
        return None
    if value in {"true", "True"}:
        return True
    if value in {"false", "False"}:
        return False
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        return [_scalar(item.strip()) for item in inner.split(",")] if inner else []
    if value.startswith(("'", '"')) and len(value) >= 2 and value[0] == value[-1]:
        return value[1:-1]
    try:
        if any(marker in value for marker in (".", "e", "E")):
            return float(value)
        return int(value)
    except ValueError:
        return value


def parse_mapping(text: str) -> dict[str, object]:
    """The `pick_and_place:` mapping as scalars, or raise."""

    values: dict[str, object] = {}
    in_block = False
    for raw in text.splitlines():
        stripped = raw.split("#", 1)[0].rstrip()
        if not stripped.strip():
            continue
        if not in_block:
            if stripped.strip() == BLOCK_KEY:
                in_block = True
            continue
        if len(raw) - len(raw.lstrip(" ")) == 0:
            break
        if ":" not in stripped:
            raise ValueError(f"line is not a mapping entry: {stripped.strip()!r}")
        key, _, remainder = stripped.strip().partition(":")
        values[key.strip()] = _scalar(remainder.strip())
    if not in_block:
        raise ValueError(f"no {BLOCK_KEY} mapping")
    return values


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def read_place(path: Path) -> PlaceConfig:
    """`place_pose_mm` / `place_above_mm` from the overlay, in metres.

    `place_pose_mm: null` is grasp-only. A set pose without a positive
    `place_above_mm` is an error: the transfer would have no approach height.
    """

    values = parse_mapping(path.read_text(encoding="utf-8"))
    raw_pose = values.get(PLACE_POSE_KEY)
    if raw_pose is None:
        return PlaceConfig(position_m=None, above_m=0.0)
    if not isinstance(raw_pose, list) or len(raw_pose) != 3:
        raise ValueError(f"{PLACE_POSE_KEY} must be [x, y, z] in millimetres")
    coords = [_number(item) for item in raw_pose]
    if any(item is None for item in coords):
        raise ValueError(f"{PLACE_POSE_KEY} must be three numbers")
    above = _number(values.get(PLACE_ABOVE_KEY))
    if above is None or not above > 0.0:
        raise ValueError(
            f"{PLACE_ABOVE_KEY} must be a positive number when {PLACE_POSE_KEY} is set"
        )
    x, y, z = coords
    return PlaceConfig(
        position_m=(x / 1000.0, y / 1000.0, z / 1000.0),  # type: ignore[operator]
        above_m=above / 1000.0,
    )
