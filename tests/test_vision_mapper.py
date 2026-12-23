"""Contract tests for the ROS-independent YOLO26 detection mapper."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

MAPPER_PATH = (
    Path(__file__).resolve().parents[1]
    / "ros2"
    / "rokey_p2_vision"
    / "rokey_p2_vision"
    / "mapper.py"
)
SPEC = importlib.util.spec_from_file_location("rokey_p2_vision.mapper", MAPPER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load mapper module from {MAPPER_PATH}")
MAPPER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MAPPER)
map_detections = MAPPER.map_detections

FRAME = {
    "gain": 0.5,
    "pad_x": 0.0,
    "pad_y": 140.0,
    "frame_width": 1280,
    "frame_height": 720,
    "names": ["person", "hammer"],
    "allowlist": ["hammer", "person"],
    "min_confidence": 0.5,
    "stamp_sec": 1_756_800_000,
    "stamp_nanosec": 123_456_789,
}


def test_reverses_letterbox_against_original_non_square_frame_and_uses_model_names() -> None:
    detections = map_detections(
        [[160.0, 230.0, 480.0, 410.0, 0.9, 0.0]],
        **FRAME,
    )

    assert detections == [
        {
            "detection_id": "1756800000.123456789:0",
            "label": "person",
            "confidence": 0.9,
            "x": 0.25,
            "y": 0.25,
            "width": 0.5,
            "height": 0.5,
            "has_position": False,
        }
    ]


def test_allowlist_filters_labels_after_names_lookup() -> None:
    detections = map_detections(
        [
            [160.0, 230.0, 480.0, 410.0, 0.9, 0.0],
            [200.0, 250.0, 300.0, 350.0, 0.8, 1.0],
        ],
        **(FRAME | {"allowlist": ["hammer"]}),
    )

    assert [item["label"] for item in detections] == ["hammer"]
    assert detections[0]["detection_id"] == "1756800000.123456789:0"


def test_clips_confidence_and_drops_threshold_and_padding_rows() -> None:
    detections = map_detections(
        [
            [160.0, 230.0, 480.0, 410.0, 1.4, 1.0],
            [160.0, 230.0, 480.0, 410.0, 0.5, 1.0],
            [160.0, 230.0, 480.0, 410.0, 0.499, 1.0],
            [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            [160.0, 230.0, 480.0, 410.0, -0.1, 1.0],
        ],
        **FRAME,
    )

    assert [item["confidence"] for item in detections] == [1.0, 0.5]
    assert [item["detection_id"] for item in detections] == [
        "1756800000.123456789:0",
        "1756800000.123456789:1",
    ]


def test_drops_only_invalid_or_fully_padded_boxes_and_keeps_positive_area() -> None:
    detections = map_detections(
        [
            [100.0, 230.0, 200.0, 330.0, 0.9, 1.0],
            [300.0, 230.0, 200.0, 330.0, 0.9, 1.0],
            [100.0, 330.0, 200.0, 330.0, 0.9, 1.0],
            [100.0, 20.0, 200.0, 100.0, 0.9, 1.0],
            [100.0, 100.0, 200.0, 190.0, 0.9, 1.0],
        ],
        **FRAME,
    )

    assert [item["detection_id"] for item in detections] == [
        "1756800000.123456789:0",
        "1756800000.123456789:1",
    ]
    assert detections[1]["y"] == 0.0
    assert detections[1]["height"] == pytest.approx(100.0 / 720.0)
    assert all(item["width"] > 0.0 and item["height"] > 0.0 for item in detections)


def test_normalizes_top_left_coordinates_and_clamps_to_frame() -> None:
    detections = map_detections(
        [[-50.0, 130.0, 700.0, 540.0, 0.75, 1.0]],
        **FRAME,
    )

    assert detections[0]["x"] == 0.0
    assert detections[0]["y"] == 0.0
    assert detections[0]["width"] == 1.0
    assert detections[0]["height"] == 1.0


def test_detection_ids_use_unpadded_filtered_indexes_and_remain_unique() -> None:
    rows = [[10.0, 150.0, 20.0, 160.0, 0.9, 1.0] for _ in range(101)]

    detections = map_detections(rows, **FRAME)
    ids = [item["detection_id"] for item in detections]

    assert ids[0] == "1756800000.123456789:0"
    assert ids[99] == "1756800000.123456789:99"
    assert ids[100] == "1756800000.123456789:100"
    assert len(ids) == len(set(ids))
    assert all(len(detection_id) <= 128 for detection_id in ids)


def test_rejects_transposed_export_without_guessing_axes() -> None:
    transposed_rows = [[0.0] * 300 for _ in range(6)]

    with pytest.raises(ValueError, match=r"shape \(N, 6\)"):
        map_detections(transposed_rows, **FRAME)


def test_rejects_negative_class_ids_instead_of_indexing_from_the_end() -> None:
    with pytest.raises(ValueError, match="class_id must be a non-negative integer"):
        map_detections(
            [[160.0, 230.0, 480.0, 410.0, 0.9, -1.0]],
            **FRAME,
        )


def test_accepts_an_empty_n_by_six_array_shape() -> None:
    class EmptyRows:
        shape = (0, 6)

        def __iter__(self):
            return iter(())

    assert map_detections(EmptyRows(), **FRAME) == []
