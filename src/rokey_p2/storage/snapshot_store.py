"""Write one JPEG to disk. No HTTP route — serving needs a spec PR.

The MJPEG buffer lives in stream-gateway, not web-api. This store only persists
bytes a getter already has. Missing bytes are skipped, not invented.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

_SAFE_STEM = re.compile(r"[^A-Za-z0-9._-]+")


def safe_stem(raw: str) -> str:
    cleaned = _SAFE_STEM.sub("_", raw).strip("._")
    return cleaned[:80] or "snapshot"


class SnapshotStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> SnapshotStore | None:
        raw = (os.getenv("ROKEY_ROBOGPT_SNAPSHOT_DIR") or "").strip()
        if raw == "":
            return None
        return cls(Path(raw))

    def save(self, stem: str, jpeg: bytes) -> Path:
        if not jpeg.startswith(b"\xff\xd8"):
            raise ValueError("payload is not a JPEG")
        path = self._directory / f"{safe_stem(stem)}.jpg"
        with self._lock:
            self._directory.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(jpeg)
            tmp.replace(path)
        return path
