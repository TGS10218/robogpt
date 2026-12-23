"""T-ROBOGPT-QA-FINAL — 파지 기준 스냅샷. 구현을 고치지 않는다.

``GET /api/snapshots`` 는 규격에 없다. 디스크 ``SnapshotStore`` 와
프론트 오버레이 박스(x/y/width/height)만 잠근다.
"""

from __future__ import annotations

from pathlib import Path

from harness import make_client
from robogpt_contract import (
    JPEG_MAGIC,
    SHARED_OPENAPI,
    SHARED_TYPES,
    SNAPSHOT_CARD_FRONTEND,
    SNAPSHOT_HTTP_PREFIX,
    SNAPSHOT_STORE,
    STREAM_FRAME,
    WORKSPACE_FRONTEND,
)

from rokey_p2.adapters.fake import FakeRobotControl
from rokey_p2.storage.snapshot_store import SnapshotStore, safe_stem


def test_snapshot_http_path_is_not_invented() -> None:
    types = SHARED_TYPES.read_text(encoding="utf-8")
    openapi = SHARED_OPENAPI.read_text(encoding="utf-8")
    assert SNAPSHOT_HTTP_PREFIX.rstrip("/") not in types
    assert "/api/snapshots" not in openapi
    web = make_client(robot=FakeRobotControl())
    reply = web.get("/api/snapshots/task_1789034.jpg")
    assert reply.status_code == 404


def test_snapshot_store_writes_jpeg(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    path = store.save("pick_and_place:deadbeef", b"\xff\xd8\xff\xd9")
    assert path.suffix == ".jpg"
    assert path.read_bytes().startswith(JPEG_MAGIC)
    assert safe_stem("pick_and_place:deadbeef") == "pick_and_place_deadbeef"


def test_snapshot_store_rejects_non_jpeg(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    try:
        store.save("x", b"not-jpeg")
    except ValueError:
        return
    raise AssertionError("non-jpeg must be refused")


def test_snapshot_card_draws_overlay_box_not_target_uv() -> None:
    text = SNAPSHOT_CARD_FRONTEND.read_text(encoding="utf-8")
    assert "gpt-snapshot-bbox" in text
    assert "gpt-snapshot-crosshair" in text
    assert "box.x" in text and "box.width" in text
    props = text.split("interface SnapshotCardProps", 1)[1].split("}", 1)[0]
    assert "target_uv" not in props
    assert "imageSrc" in props
    assert "box" in props


def test_stream_frame_freezes_mjpeg_without_snapshot_http() -> None:
    text = STREAM_FRAME.read_text(encoding="utf-8")
    assert "overlayBoxFromDetections" in text
    assert "captureStreamFrame" in text
    assert "/api/snapshots" in text
    assert "호출하지 않는다" in text or "규격에 없어서" in text
    workspace = WORKSPACE_FRONTEND.read_text(encoding="utf-8")
    assert "captureStreamFrame" in workspace or "captureFrame" in workspace
    store = SNAPSHOT_STORE.read_text(encoding="utf-8")
    assert "No HTTP route" in store or "serving needs a spec PR" in store
