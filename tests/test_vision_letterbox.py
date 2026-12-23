"""Letterbox geometry and the mapper round-trip. No ultralytics, cv_bridge, or rclpy."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VISION = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision"
LETTERBOX_PATH = VISION / "letterbox.py"
MAPPER_PATH = VISION / "mapper.py"
NODE_PATH = VISION / "detection_node.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LETTERBOX = _load(LETTERBOX_PATH, "rokey_p2_vision.letterbox")
MAPPER = _load(MAPPER_PATH, "rokey_p2_vision.mapper")
letterbox_params = LETTERBOX.letterbox_params
DEFAULT_IMGSZ = LETTERBOX.DEFAULT_IMGSZ
map_detections = MAPPER.map_detections

NAMES = ["bolt", "hammer", "monkeyspanner", "nail", "pliers", "screwdriver", "wrench"]
STAMP = {"stamp_sec": 1_756_800_000, "stamp_nanosec": 123_456_789}


def _top_level_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _function(tree: ast.AST, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"missing function {name}")


def _nested_import_roots(function: ast.FunctionDef) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


@pytest.mark.parametrize(
    ("width", "height", "gain", "pad_x", "pad_y"),
    [
        (1280, 720, 0.5, 0, 140),
        (720, 1280, 0.5, 140, 0),
        (800, 800, 0.8, 0, 0),
        (640, 640, 1.0, 0, 0),
    ],
)
def test_letterbox_params_for_wide_tall_square_and_imgsz(
    width: int, height: int, gain: float, pad_x: int, pad_y: int
) -> None:
    fitted = letterbox_params(width, height, DEFAULT_IMGSZ)
    assert fitted.gain == pytest.approx(gain)
    assert fitted.pad_x == pad_x
    assert fitted.pad_y == pad_y
    assert fitted.unpadded_width + fitted.pad_x + fitted.pad_right == DEFAULT_IMGSZ
    assert fitted.unpadded_height + fitted.pad_y + fitted.pad_bottom == DEFAULT_IMGSZ


@pytest.mark.parametrize(
    ("width", "height"),
    [
        (1280, 720),
        (720, 1280),
        (800, 800),
        (640, 640),
        (637, 640),
        (640, 637),
        (639, 640),
        (641, 480),
        # Odd leftovers at DEFAULT_IMGSZ=640: 637x640 scales to 637, an odd
        # remainder, so it is the live case again. The 960-era pair is kept so
        # the property still holds if the size moves back.
        (957, 960),
        (960, 957),
        (1, 1),
    ],
)
def test_letterbox_padded_size_is_always_imgsz(width: int, height: int) -> None:
    """Odd leftovers must still land on a square imgsz.

    `round(pad)` on both sides turns 637x640 into 641 at DEFAULT_IMGSZ (and
    957x960 into 961 at 960), breaking the predict()-on-already-square
    identity this node relies on.
    """

    fitted = letterbox_params(width, height, DEFAULT_IMGSZ)
    assert fitted.unpadded_width + fitted.pad_x + fitted.pad_right == DEFAULT_IMGSZ
    assert fitted.unpadded_height + fitted.pad_y + fitted.pad_bottom == DEFAULT_IMGSZ


@pytest.mark.parametrize(("imgsz", "short_side"), [(640, 637), (960, 957)])
def test_letterbox_splits_an_odd_pixel_remainder_as_ultralytics_does(
    imgsz: int, short_side: int
) -> None:
    """The split must be (1, 2), never round() on both sides.

    imgsz is a parameter, not DEFAULT_IMGSZ: which frame shapes leave an odd
    remainder depends on the size. 637x640 leaves one at 640 but not at 960
    (it scales to an even 956), so pinning this to DEFAULT_IMGSZ would have
    quietly stopped testing the split when the size moved to 960.
    """

    fitted = letterbox_params(short_side, imgsz, imgsz)
    assert (fitted.unpadded_width, fitted.pad_x, fitted.pad_right) == (short_side, 1, 2)
    fitted = letterbox_params(imgsz, short_side, imgsz)
    assert (fitted.unpadded_height, fitted.pad_y, fitted.pad_bottom) == (short_side, 1, 2)


def test_letterbox_params_for_the_deployed_d435i_frame() -> None:
    """The geometry the goldens are captured under. If it moves they are void."""

    fitted = letterbox_params(1280, 720, DEFAULT_IMGSZ)
    assert (fitted.gain, fitted.pad_x, fitted.pad_y) == (0.5, 0, 140)


def test_letterbox_params_explain_the_mapper_fixture_numbers() -> None:
    """Where test_vision_mapper's FRAME (gain 0.5, pad_y 140) came from.

    `map_detections` takes gain/pad as arguments, so it is imgsz-agnostic. The
    fixture was written on the 640 geometry, which is the deployed size again
    since `b0ae9cdda140+pt` (yolo26m, trained at 640). Kept as its own test
    because the fixture must not follow `DEFAULT_IMGSZ` — it pins the inverse
    transform, not the deployed size.
    """

    fitted = letterbox_params(1280, 720, 640)
    assert (fitted.gain, fitted.pad_x, fitted.pad_y) == (0.5, 0, 140)


def test_the_960_geometry_stays_recorded_for_the_previous_model() -> None:
    """`ba841bc0b9bd+pt` ran at 960. Its golden set is void under 640.

    Kept so "were the goldens taken at this size" stays answerable from the
    tests after the size moved (models/MANIFEST.md 「새 항목을 추가할 때」).
    """

    fitted = letterbox_params(1280, 720, 960)
    assert (fitted.gain, fitted.pad_x, fitted.pad_y) == (0.75, 0, 210)


def test_letterbox_then_mapper_restores_a_known_box() -> None:
    frame_width, frame_height = 1280, 720
    fitted = letterbox_params(frame_width, frame_height, DEFAULT_IMGSZ)
    original = (320.0, 180.0, 960.0, 540.0)
    letterboxed = [
        original[0] * fitted.gain + fitted.pad_x,
        original[1] * fitted.gain + fitted.pad_y,
        original[2] * fitted.gain + fitted.pad_x,
        original[3] * fitted.gain + fitted.pad_y,
        0.9,
        0.0,
    ]
    detections = map_detections(
        [letterboxed],
        gain=fitted.gain,
        pad_x=float(fitted.pad_x),
        pad_y=float(fitted.pad_y),
        frame_width=frame_width,
        frame_height=frame_height,
        names=NAMES,
        allowlist=NAMES,
        min_confidence=0.5,
        **STAMP,
    )
    assert len(detections) == 1
    assert detections[0]["label"] == "bolt"
    assert detections[0]["x"] == pytest.approx(original[0] / frame_width)
    assert detections[0]["y"] == pytest.approx(original[1] / frame_height)
    assert detections[0]["width"] == pytest.approx((original[2] - original[0]) / frame_width)
    assert detections[0]["height"] == pytest.approx((original[3] - original[1]) / frame_height)


@pytest.mark.parametrize(
    ("width", "height", "box"),
    [
        (720, 1280, (90.0, 320.0, 540.0, 960.0)),
        (800, 800, (100.0, 200.0, 500.0, 600.0)),
        (640, 640, (80.0, 120.0, 400.0, 360.0)),
    ],
)
def test_letterbox_mapper_round_trip_on_the_other_shapes(
    width: int, height: int, box: tuple[float, float, float, float]
) -> None:
    fitted = letterbox_params(width, height, DEFAULT_IMGSZ)
    letterboxed = [
        box[0] * fitted.gain + fitted.pad_x,
        box[1] * fitted.gain + fitted.pad_y,
        box[2] * fitted.gain + fitted.pad_x,
        box[3] * fitted.gain + fitted.pad_y,
        0.9,
        1.0,
    ]
    detections = map_detections(
        [letterboxed],
        gain=fitted.gain,
        pad_x=float(fitted.pad_x),
        pad_y=float(fitted.pad_y),
        frame_width=width,
        frame_height=height,
        names=NAMES,
        allowlist=NAMES,
        min_confidence=0.5,
        **STAMP,
    )
    assert detections[0]["x"] == pytest.approx(box[0] / width)
    assert detections[0]["y"] == pytest.approx(box[1] / height)
    assert detections[0]["width"] == pytest.approx((box[2] - box[0]) / width)
    assert detections[0]["height"] == pytest.approx((box[3] - box[1]) / height)


def test_letterbox_module_stays_free_of_vision_stack_imports() -> None:
    roots = _top_level_roots(LETTERBOX_PATH)
    assert not roots & {"cv2", "cv_bridge", "numpy", "torch", "ultralytics"}


def test_detection_node_does_not_import_ultralytics_or_cv_bridge_at_module_level() -> None:
    roots = _top_level_roots(NODE_PATH)
    assert "ultralytics" not in roots
    assert "cv_bridge" not in roots
    assert "cv2" not in roots


def test_load_model_imports_ultralytics_lazily() -> None:
    load_model = _function(ast.parse(NODE_PATH.read_text(encoding="utf-8")), "_load_model")
    assert "ultralytics" in _nested_import_roots(load_model)
    assert "cv_bridge" not in _nested_import_roots(load_model)


def test_infer_imports_cv_bridge_lazily_and_uses_letterbox_params() -> None:
    tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
    infer = _function(tree, "_infer")
    nested = _nested_import_roots(infer)
    assert "cv_bridge" in nested
    assert "cv2" in nested
    assert "ultralytics" not in nested
    names = {child.id for child in ast.walk(infer) if isinstance(child, ast.Name)}
    names.update(child.attr for child in ast.walk(infer) if isinstance(child, ast.Attribute))
    assert "letterbox_params" in names
    assert "predict" in names
    assert "map_detections" not in names
