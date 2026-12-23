"""Refuse to publish DetectionArray values the web-api gateway cannot store.

`DetectionArrayResponse.source_model` and `model_version` require min_length=1.
ROS string parameters default to empty, so copying them onto the message would
publish a payload the FastAPI gateway then drops on ValidationError. The
gateway already logs that drop. This module keeps the node from emitting the
message.

An empty name is not a model. Do not fill `stub` / `unknown` / `unwired`.

The same idea covers the weights file. `model_version` is a launch parameter, so
nothing stops it from describing a different `.pt` than the one on disk — and
golden fixtures are only comparable against the weights that produced them.
`models/MANIFEST.md` already settles the rule: "경로는 기계마다 다르고 파일의
신원은 sha256입니다." `weights_block_reason` enforces that at load time.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

# `<sha256 앞 12자>+<export 형식>`, the shape models/MANIFEST.md fixes. The
# export half is not decoration: the same weights exported to onnx can score
# differently, and the golden fixtures record `model_version` verbatim.
MODEL_VERSION = re.compile(r"(?P<digest>[0-9a-f]{12})\+(?P<export>[a-z0-9]+)")


def allowlist_labels(raw: Sequence[object]) -> list[str]:
    """Drop the empty strings ROS uses as a stand-in for an empty array."""

    return [str(name) for name in raw if name]


def trace_block_reason(source_model: str, model_version: str) -> str | None:
    """Why this array must not be published, or None if the gateway can store it."""

    if not source_model.strip():
        return "source_model is empty"
    if not model_version.strip():
        return "model_version is empty"
    return None


def startup_warnings(
    *,
    model_path: str,
    source_model: str,
    model_version: str,
    labels: Sequence[str],
) -> tuple[str, ...]:
    """Operator-facing notes for empty launch parameters. Logged once at init."""

    notes: list[str] = []
    if not model_path:
        notes.append("model_path is empty; running without a model and publishing nothing")
    if not source_model.strip():
        notes.append(
            "source_model is empty; DetectionArray would be dropped by the web-api gateway"
        )
    if not model_version.strip():
        notes.append(
            "model_version is empty; DetectionArray would be dropped by the web-api gateway"
        )
    if not labels:
        notes.append("class_allowlist is empty; every detection box would be dropped")
    return tuple(notes)


def weights_digest(path: str | Path) -> str:
    """Full sha256 hex of the weights file. `model_version` carries its first 12."""

    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def weights_block_reason(*, digest: str, model_version: str) -> str | None:
    """Why this file is not the model `model_version` names, or None if it is.

    Catches the swap `model_path` cannot: a different `.pt` left at the same
    path. The node would keep publishing under the old `model_version`, and the
    golden regression would compare fixtures against a model that never made
    them. Loading is refused rather than warned about — a wrong model is not a
    degraded model, it is a different claim.
    """

    parsed = MODEL_VERSION.fullmatch(model_version)
    if parsed is None:
        return (
            f"model_version {model_version!r} is not <12-character sha256 prefix>+"
            "<export format>; see models/MANIFEST.md"
        )
    expected = parsed["digest"]
    if not digest.startswith(expected):
        return (
            f"weights sha256 starts with {digest[:12]}, but model_version claims "
            f"{expected}; see models/MANIFEST.md"
        )
    return None


def unreachable_labels(
    *,
    model_names: Mapping[int, str] | Sequence[str],
    allowlist: Collection[str],
) -> tuple[str, ...]:
    """Allowlist entries this model can never emit, in allowlist order.

    A subset allowlist is legal — publishing only `hammer` is a valid choice.
    An entry the model does not know is different: every box of that class is
    dropped with no error, which reads as "the model never sees it". One
    misspelling (`monkey_spanner` for `monkeyspanner`) is enough.
    """

    known = set(model_names.values()) if isinstance(model_names, Mapping) else set(model_names)
    return tuple(label for label in allowlist if label not in known)
