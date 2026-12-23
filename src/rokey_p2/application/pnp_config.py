"""Load `config/pick_and_place.yaml` without inventing the nulls.

PyYAML is not a project dependency. This parser is the subset that file uses:
a top-level mapping, comments, scalars, `null`, and a one-line list of numbers.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from rokey_p2.domain.pick_and_place import PickAndPlaceConfig

DEFAULT_PATH = Path("config/pick_and_place.yaml")
LOCAL_PATH = Path("config/local/pick_and_place.local.yaml")
ENV_PATH = "ROKEY_PICK_AND_PLACE_CONFIG"

# Keys the use case needs before it may move. `place_pose_mm` may be null
# (grasp-only). Node-side keys stay in the file and are not these.
_GRASP_REQUIRED = (
    "pre_grasp_offset_mm",
    "pre_close_ratio",
    "attempt_budget",
    "speed_ratio",
    "accel_ratio",
    "max_age_ms",
    "rg2_stroke_max_m",
    "grip_force_n",
    "motion_timeout_ms",
)


def missing_grasp_keys(values: dict[str, object]) -> tuple[str, ...]:
    """Which grasp-stage keys are still unset. Empty means the config can load."""

    missing = [key for key in _GRASP_REQUIRED if values.get(key) is None]
    return tuple(missing)


CLICK_LOOKBACK_S = 3.0
"""Seconds of aligned-depth history `detection_node` keeps.

Must match `detection_pose.CLICK_LOOKBACK_S`. web-api cannot import that
module. A coupling test pins the two literals.

`ROKEY_DETECTION_TTL_SECONDS` may be longer: detection arrays are cheap,
depth images are not. PLAN `max_age_ms` follows the *depth* window, or a
click that the registry still knows fails as a cache miss on the node.
"""

SNAP_SOLVE_ENV = "ROKEY_SNAP_SOLVE"
FLY_IN_ENV = "ROKEY_FLY_IN"


def env_flag(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def apply_runtime_toggles(config: PickAndPlaceConfig) -> PickAndPlaceConfig:
    """Env flags overlay YAML. Web clicks still use HTTP motion_profile."""

    if env_flag(FLY_IN_ENV) and not config.fly_in_mode:
        return config.model_copy(update={"fly_in_mode": True})
    return config


def with_click_window(config: PickAndPlaceConfig, ttl_s: float) -> PickAndPlaceConfig:
    """Widen PLAN's freshness budget to the click window when that is larger.

    `max_age_ms` in the YAML is the vision pipeline budget (200 ms). A click
    reaching POST takes longer than that, and the detection id names the
    clicked frame. Refusing that frame as stale would make every click fail.
    `ttl_s` is the measured click window (`ROKEY_DETECTION_TTL_SECONDS`); it is
    not invented here.

    The budget is also **capped** at `CLICK_LOOKBACK_S`. Widening to a 60 s
    registry TTL (#641) without a matching depth cache made freshness pass
    and `GetGraspCandidates` then report a missing stamp.

    Snap & Solve (`ROKEY_SNAP_SOLVE`) plans on the latest capture, so this
    function does not widen past the YAML pipeline budget.
    """

    if not (ttl_s > 0.0):
        raise ValueError("ttl_s must be positive")
    if env_flag(SNAP_SOLVE_ENV):
        return config
    ceiling_ms = CLICK_LOOKBACK_S * 1000.0
    wanted_ms = min(ttl_s * 1000.0, ceiling_ms)
    if wanted_ms <= config.max_age_ms:
        if config.max_age_ms <= ceiling_ms:
            return config
        return config.model_copy(update={"max_age_ms": ceiling_ms})
    return config.model_copy(update={"max_age_ms": wanted_ms})


def parse_pick_and_place_mapping(text: str) -> dict[str, object]:
    """The `pick_and_place:` mapping, or raise."""

    values: dict[str, object] = {}
    in_block = False
    for raw in text.splitlines():
        stripped = raw.split("#", 1)[0].rstrip()
        if not stripped.strip():
            continue
        if not in_block:
            if stripped.strip() == "pick_and_place:":
                in_block = True
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            break
        if ":" not in stripped:
            raise ValueError(f"pick_and_place.yaml line is not a mapping entry: {stripped!r}")
        key, _, remainder = stripped.strip().partition(":")
        values[key.strip()] = _scalar(remainder.strip())
    if not in_block:
        raise ValueError("pick_and_place.yaml has no pick_and_place mapping")
    return values


def resolve_pick_and_place_path(path: Path | None = None) -> Path:
    """Explicit path, else the env, else a gitignored local overlay, else shipped."""

    if path is not None:
        return path
    raw = (os.getenv(ENV_PATH) or "").strip()
    if raw:
        return Path(raw)
    if LOCAL_PATH.is_file():
        return LOCAL_PATH
    return DEFAULT_PATH


def load_pick_and_place_config(path: Path | None = None) -> PickAndPlaceConfig:
    """Build the model, or raise. Nulls and zero pre-close sentinels stay refusals."""

    text = resolve_pick_and_place_path(path).read_text(encoding="utf-8")
    values = parse_pick_and_place_mapping(text)
    missing = missing_grasp_keys(values)
    if missing:
        raise ValueError("pick_and_place.yaml still has unset grasp keys: " + ", ".join(missing))
    usable = {key: values[key] for key in PickAndPlaceConfig.model_fields if key in values}
    try:
        loaded = PickAndPlaceConfig(**usable)
    except ValidationError as error:
        raise ValueError(f"pick_and_place.yaml is not a valid config: {error}") from error
    return apply_runtime_toggles(loaded)


def _scalar(value: str) -> object:
    if value == "" or value in {"null", "~", "Null", "NULL"}:
        return None
    if value in {"true", "True"}:
        return True
    if value in {"false", "False"}:
        return False
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_scalar(item.strip()) for item in inner.split(",")]
    if value.startswith(("'", '"')) and len(value) >= 2 and value[0] == value[-1]:
        return value[1:-1]
    try:
        if any(marker in value for marker in (".", "e", "E")):
            return float(value)
        return int(value)
    except ValueError:
        return value
