"""JSON file of RoboGPT threads. Lives on the web-api host (master PC volume)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

MAX_BYTES = 1_000_000


class DialogConversationStore:
    """Sync file IO. The API layer reaches it through ``asyncio.to_thread``."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, object]:
        with self._lock:
            if not self._path.is_file():
                return {"conversations": []}
            raw = self._path.read_bytes()
            if len(raw) > MAX_BYTES:
                raise ValueError("dialog store is larger than 1 MB")
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("dialog store is not an object")
            return parsed

    def save(self, document: dict[str, object]) -> None:
        encoded = json.dumps(document, ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_BYTES:
            raise ValueError("dialog store is larger than 1 MB")
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(self._path.suffix + ".tmp")
            tmp.write_bytes(encoded)
            tmp.replace(self._path)


class MemoryDialogConversationStore:
    def __init__(self) -> None:
        self._document: dict[str, object] = {"conversations": []}

    def load(self) -> dict[str, object]:
        return dict(self._document)

    def save(self, document: dict[str, object]) -> None:
        self._document = dict(document)
