"""시각화 스크립트는 결과를 받기만 한다. bag · ROS 는 호출하지 않는다."""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    path = ROOT / "scripts" / "view_grasp_preview.py"
    spec = importlib.util.spec_from_file_location("rokey_view_grasp_preview", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


VIEW = load_script()
BAG = VIEW.BAG


def test_does_not_import_ros_at_module_level() -> None:
    source = (ROOT / "scripts" / "view_grasp_preview.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {"rclpy", "rosbag2_py", "sensor_msgs", "numpy", "cv2", "cv_bridge"}
    for node in tree.body:
        names: set[str] = set()
        if isinstance(node, ast.Import):
            names = {alias.name.split(".", 1)[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = {node.module.split(".", 1)[0]}
        assert names.isdisjoint(forbidden)


def _item(label: str, det_id: str, *, n_hyp: int, frame: str = "f.json") -> SimpleNamespace:
    rgb = bytearray(2 * 2 * 3)
    pieces = BAG.RgbFrame(rgb, 2, 2)
    return SimpleNamespace(
        frame_name=frame,
        label=label,
        det_id=det_id,
        hypotheses=(object(),) * n_hyp,
        pieces=pieces,
    )


def test_one_per_label_prefers_a_grasp() -> None:
    items = [
        _item("hammer", "a:0", n_hyp=0, frame="1.json"),
        _item("hammer", "a:1", n_hyp=2, frame="2.json"),
        _item("bolt", "b:0", n_hyp=1, frame="1.json"),
        _item("bolt", "b:1", n_hyp=3, frame="2.json"),
    ]
    picked = VIEW.one_per_label(items)
    assert [item.det_id for item in picked] == ["a:1", "b:0"]


def test_write_item_png_is_opt_in(tmp_path: Path) -> None:
    item = _item("pliers", "t:0", n_hyp=1)
    path = VIEW.write_item_png(item, tmp_path)
    assert path.name == "pliers-t_0-pieces.png"
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    empty = tmp_path / "empty"
    empty.mkdir()
    assert list(empty.iterdir()) == []
