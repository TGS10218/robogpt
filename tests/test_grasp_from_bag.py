"""오프라인 bag → propose_grasps 하네스의 순수 부분.

``scripts/grasp_from_bag.py`` 의 rosbag2 읽기는 여기서 호출하지 않는다.
CI 에 bag 과 rclpy 가 없다. 실제 A1 재생은 마스터 PC 가 첫 실행이다.
"""

from __future__ import annotations

import array
import ast
import importlib.util
import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "fixtures" / "golden" / "replay_1788434747_206459717.json"


def load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"rokey_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


grasp_bag = load_script("grasp_from_bag")
replay = load_script("replay_bag")


def test_topics_match_replay_and_detection_node() -> None:
    node_path = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_node.py"
    source = node_path.read_text(encoding="utf-8")
    assert grasp_bag.ALIGNED_DEPTH_TOPIC == replay.ALIGNED_DEPTH_TOPIC
    assert grasp_bag.COLOR_CAMERA_INFO_TOPIC == replay.COLOR_INFO_TOPIC
    assert grasp_bag.COLOR_IMAGE_TOPIC == replay.COLOR_IMAGE_TOPIC
    assert f'ALIGNED_DEPTH_TOPIC = "{grasp_bag.ALIGNED_DEPTH_TOPIC}"' in source
    assert f'COLOR_CAMERA_INFO_TOPIC = "{grasp_bag.COLOR_CAMERA_INFO_TOPIC}"' in source


def test_does_not_import_ros_or_numpy_at_module_level() -> None:
    source = (ROOT / "scripts" / "grasp_from_bag.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {"rclpy", "rosbag2_py", "sensor_msgs", "numpy", "cv2", "cv_bridge"}
    for node in tree.body:
        names: set[str] = set()
        if isinstance(node, ast.Import):
            names = {alias.name.split(".", 1)[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = {node.module.split(".", 1)[0]}
        assert names.isdisjoint(forbidden)


def test_parse_args_accepts_out_directory() -> None:
    args = grasp_bag.parse_args(
        [
            "--bag",
            "/tmp/missing-bag",
            "--golden",
            str(GOLDEN),
            "--depth-scale",
            "0.001",
            "--out",
            "/tmp/grasp-a1-hammer",
        ]
    )
    assert args.out == Path("/tmp/grasp-a1-hammer")


def test_depth_scale_is_required() -> None:
    with pytest.raises(SystemExit):
        grasp_bag.parse_args(
            [
                "--bag",
                "/tmp/missing-bag",
                "--golden",
                str(GOLDEN),
            ]
        )
    with pytest.raises(SystemExit):
        grasp_bag.parse_args(
            [
                "--bag",
                "/tmp/missing-bag",
                "--golden",
                str(GOLDEN),
            ]
        )


def test_require_depth_scale_refuses_zero_and_non_finite() -> None:
    with pytest.raises(SystemExit, match="positive"):
        grasp_bag.require_depth_scale(0.0)
    with pytest.raises(SystemExit, match="positive"):
        grasp_bag.require_depth_scale(float("nan"))
    assert grasp_bag.require_depth_scale(0.001) == pytest.approx(0.001)


def test_decode_uint16_little_endian_row_major() -> None:
    width, height = 3, 2
    values = [10, 20, 30, 40, 50, 60]
    payload = struct.pack("<6H", *values)
    depth = grasp_bag.decode_uint16_depth(
        height=height,
        width=width,
        encoding="16UC1",
        step=width * 2,
        is_bigendian=0,
        data=payload,
    )
    assert depth == [[10, 20, 30], [40, 50, 60]]


def test_decode_uint16_accepts_ros_array_b() -> None:
    values = [10, 20, 30, 40, 50, 60]
    payload = array.array("B", struct.pack("<6H", *values))
    depth = grasp_bag.decode_uint16_depth(
        height=2,
        width=3,
        encoding="16UC1",
        step=6,
        is_bigendian=0,
        data=payload,
    )
    assert depth == [[10, 20, 30], [40, 50, 60]]


def test_decode_uint16_rejects_float_encoding() -> None:
    with pytest.raises(ValueError, match="32FC1"):
        grasp_bag.decode_uint16_depth(
            height=1,
            width=1,
            encoding="32FC1",
            step=4,
            is_bigendian=0,
            data=b"\x00\x00\x00\x00",
        )


def test_decode_respects_row_padding() -> None:
    payload = struct.pack("<HH", 7, 8) + b"\xff\xff" + struct.pack("<HH", 9, 10) + b"\xff\xff"
    depth = grasp_bag.decode_uint16_depth(
        height=2,
        width=2,
        encoding="mono16",
        step=6,
        is_bigendian=False,
        data=payload,
    )
    assert depth == [[7, 8], [9, 10]]


def test_stamp_roundtrip() -> None:
    value = grasp_bag.stamp_from_mapping({"sec": 1788434747, "nanosec": 206459717})
    assert grasp_bag.format_stamp_ns(value) == "1788434747.206459717"


def test_pick_detections_label_must_be_unique() -> None:
    frame = {
        "detections": [
            {
                "detection_id": "a:0",
                "label": "hammer",
                "x": 0.1,
                "y": 0.1,
                "width": 0.2,
                "height": 0.2,
            },
            {
                "detection_id": "a:1",
                "label": "hammer",
                "x": 0.3,
                "y": 0.3,
                "width": 0.2,
                "height": 0.2,
            },
        ]
    }
    with pytest.raises(SystemExit, match="detection-id"):
        grasp_bag.pick_detections(frame, detection_id="", label="hammer")


def test_pick_detections_id_wins() -> None:
    frame = json.loads(GOLDEN.read_text(encoding="utf-8"))
    picked = grasp_bag.pick_detections(frame, detection_id="1788434747.206459717:0", label="pliers")
    assert len(picked) == 1
    assert picked[0]["label"] == "hammer"


def test_committed_golden_stamp_is_parseable() -> None:
    frame = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert grasp_bag.stamp_from_mapping(frame["stamp"]) == grasp_bag.stamp_ns(1788434747, 206459717)
    assert frame["image_size"] == {"width": 1280, "height": 720}


def test_region_from_decoded_depth_yields_hypotheses() -> None:
    width, height = 80, 60
    fx = fy = 200.0
    raw = 400
    payload = bytearray(height * width * 2)
    for row in range(20, 40):
        for col in range(20, 50):
            struct.pack_into("<H", payload, (row * width + col) * 2, raw)
    depth = grasp_bag.decode_uint16_depth(
        height=height,
        width=width,
        encoding="16UC1",
        step=width * 2,
        is_bigendian=0,
        data=bytes(payload),
    )
    region = grasp_bag.region_from_detection(
        {
            "label": "hammer",
            "x": 20 / width,
            "y": 20 / height,
            "width": 30 / width,
            "height": 20 / height,
        },
        depth=depth,
        intrinsics={
            "fx": fx,
            "fy": fy,
            "cx": width / 2.0,
            "cy": height / 2.0,
            "width": width,
            "height": height,
        },
        depth_scale=0.001,
    )
    hypotheses = grasp_bag.propose_grasps(region)
    assert hypotheses
    assert hypotheses[0].xyz[2] == pytest.approx(0.4 + 0.0298 / 2.0, abs=0.02)


def test_intrinsics_from_k_matches_camera_info_layout() -> None:
    k = [615.0, 0.0, 640.0, 0.0, 616.0, 360.0, 0.0, 0.0, 1.0]
    values = grasp_bag.intrinsics_from_k(k, width=1280, height=720)
    assert values["fx"] == pytest.approx(615.0)
    assert values["fy"] == pytest.approx(616.0)
    assert values["cx"] == pytest.approx(640.0)
    assert values["cy"] == pytest.approx(360.0)
    assert values["width"] == 1280
    assert values["height"] == 720


def test_decode_color_rgb8_and_bgr8() -> None:
    payload = bytes([10, 20, 30, 40, 50, 60])
    rgb = grasp_bag.decode_color_rgb(height=1, width=2, encoding="rgb8", step=6, data=payload)
    assert rgb == bytearray([10, 20, 30, 40, 50, 60])
    bgr = grasp_bag.decode_color_rgb(height=1, width=2, encoding="bgr8", step=6, data=payload)
    assert bgr == bytearray([30, 20, 10, 60, 50, 40])


def test_bbox_pixels_from_normalized() -> None:
    box = grasp_bag.bbox_pixels(
        {"x": 0.5, "y": 0.25, "width": 0.25, "height": 0.5},
        image_width=1280,
        image_height=720,
    )
    assert box == (640, 180, 960, 540)


def test_list_golden_paths_file_and_directory(tmp_path: Path) -> None:
    golden_dir = ROOT / "tests" / "fixtures" / "golden"
    files = grasp_bag.list_golden_paths(golden_dir)
    assert len(files) == 8
    assert files == tuple(sorted(golden_dir.glob("replay_*.json")))
    assert grasp_bag.list_golden_paths(GOLDEN) == (GOLDEN,)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="replay_"):
        grasp_bag.list_golden_paths(empty)
    with pytest.raises(SystemExit, match="없습니다"):
        grasp_bag.list_golden_paths(tmp_path / "missing.json")


def test_load_jobs_rejects_detection_id_with_directory() -> None:
    golden_dir = ROOT / "tests" / "fixtures" / "golden"
    paths = grasp_bag.list_golden_paths(golden_dir)
    with pytest.raises(SystemExit, match="detection-id"):
        grasp_bag.load_jobs(paths, detection_id="x", label="")
    jobs = grasp_bag.load_jobs(paths, detection_id="", label="")
    assert len(jobs) == 8
    # 커밋된 골든의 검출 총수. 모델을 바꾸면 이 수가 바뀐다 — `ba841bc0b9bd+pt`
    # (yolo26n) 때는 32 였고 `b0ae9cdda140+pt`(yolo26m) 에서 40 이다
    # (tests/fixtures/README.md 「커밋된 골든」).
    assert sum(len(dets) for _p, _f, _s, dets in jobs) == 40


def test_file_stem_sanitizes_detection_id() -> None:
    assert grasp_bag.file_stem("hammer", "1788434747.206459717:0") == (
        "hammer-1788434747_206459717_0"
    )


def test_grasp_stage_layers_on_synthetic_plane() -> None:
    width, height = 80, 60
    raw = 400
    depth = [
        [raw if 20 <= r < 40 and 20 <= c < 50 else 0 for c in range(width)] for r in range(height)
    ]
    detection = {
        "label": "hammer",
        "x": 20 / width,
        "y": 20 / height,
        "width": 30 / width,
        "height": 20 / height,
    }
    region = grasp_bag.region_from_detection(
        detection,
        depth=depth,
        intrinsics={
            "fx": 200.0,
            "fy": 200.0,
            "cx": width / 2.0,
            "cy": height / 2.0,
            "width": width,
            "height": height,
        },
        depth_scale=0.001,
    )
    cloud, segments, pieces = grasp_bag.grasp_stage_layers(region)
    assert cloud
    assert segments
    assert pieces
    assert sum(len(group) for group in segments) <= len(cloud)
    report = "\n".join(
        grasp_bag.format_split_report(
            cloud,
            segments,
            pieces,
            detection=detection,
            intrinsics={
                "fx": 200.0,
                "fy": 200.0,
                "cx": width / 2.0,
                "cy": height / 2.0,
                "width": width,
                "height": height,
            },
            hypotheses=grasp_bag.propose_grasps(region),
        )
    )
    assert "faces=1" in report
    assert "split=no" in report


def test_format_split_report_two_heights() -> None:
    cloud = [
        (float(x) * 0.01, float(y) * 0.01, z)
        for z in (0.35, 0.40)
        for x in range(8)
        for y in range(8)
    ]
    low = list(range(64))
    high = list(range(64, 128))
    lines = grasp_bag.format_split_report(
        cloud,
        [low, high],
        [low, high],
        detection={"x": 0.2, "y": 0.2, "width": 0.4, "height": 0.4},
        intrinsics={
            "fx": 200.0,
            "fy": 200.0,
            "cx": 40.0,
            "cy": 30.0,
            "width": 80,
            "height": 60,
        },
        hypotheses=(),
    )
    text = "\n".join(lines)
    assert "faces=2" in text
    assert "split=z" in text


def test_crop_box_matches_normalized_bbox() -> None:
    box = grasp_bag.crop_box(
        {"x": 0.5, "y": 0.25, "width": 0.25, "height": 0.5},
        image_width=1280,
        image_height=720,
    )
    assert box == (640, 180, 960, 540)


def test_preview_crop_box_pads_and_stays_inside_the_frame() -> None:
    detection = {"x": 0.5, "y": 0.25, "width": 0.25, "height": 0.5}
    tight = grasp_bag.crop_box(detection, image_width=1280, image_height=720)
    padded = grasp_bag.preview_crop_box(
        detection, image_width=1280, image_height=720, pad_x=40, pad_y=20
    )
    assert padded[0] == tight[0] - 40
    assert padded[1] == tight[1] - 20
    assert padded[2] == tight[2] + 40
    assert padded[3] == tight[3] + 20
    edge = grasp_bag.preview_crop_box(
        {"x": 0.0, "y": 0.0, "width": 0.1, "height": 0.1},
        image_width=100,
        image_height=80,
        pad_x=500,
        pad_y=500,
    )
    assert edge == (0, 0, 100, 80)


def test_overlay_draws_only_rank_one() -> None:
    assert grasp_bag.MAX_DRAW == 1


def test_depth_false_color_near_is_brighter_than_far() -> None:
    span = (350, 450)
    near = grasp_bag.depth_false_color(350, span)
    far = grasp_bag.depth_false_color(450, span)
    missing = grasp_bag.depth_false_color(0, span)
    assert sum(near) > sum(far)
    assert near[0] > far[0]
    assert missing[0] < 40


def test_render_preview_encodes_png_in_memory(tmp_path: Path) -> None:
    width, height = 16, 12
    color = bytearray(width * height * 3)
    depth = [
        [400 if 4 <= r < 8 and 4 <= c < 12 else 0 for c in range(width)] for r in range(height)
    ]
    detection = {"x": 0.25, "y": 0.33, "width": 0.5, "height": 0.33, "label": "hammer"}
    intrinsics = {
        "fx": 40.0,
        "fy": 40.0,
        "cx": 8.0,
        "cy": 6.0,
        "width": width,
        "height": height,
    }
    region = grasp_bag.region_from_detection(
        detection,
        depth=depth,
        intrinsics=intrinsics,
        depth_scale=0.001,
    )
    hypotheses = grasp_bag.propose_grasps(region)
    color_frame, depth_frame = grasp_bag.render_preview(
        color_rgb=color,
        depth=depth,
        detection=detection,
        hypotheses=hypotheses,
        intrinsics=intrinsics,
        depth_scale=0.001,
    )
    color_png = grasp_bag.encode_png(color_frame.width, color_frame.height, color_frame.rgb)
    depth_png = grasp_bag.encode_png(depth_frame.width, depth_frame.height, depth_frame.rgb)
    assert color_png[:8] == b"\x89PNG\r\n\x1a\n"
    assert depth_png[:8] == b"\x89PNG\r\n\x1a\n"
    assert (color_frame.width, color_frame.height) == (width, height)
    tight = grasp_bag.crop_box(detection, image_width=width, image_height=height)
    assert (depth_frame.width, depth_frame.height) == (tight[2] - tight[0], tight[3] - tight[1])
    assert list(tmp_path.iterdir()) == []


def test_render_debug_set_stays_in_memory(tmp_path: Path) -> None:
    width, height = 80, 60
    color = bytearray(width * height * 3)
    depth = [
        [400 if 20 <= r < 40 and 20 <= c < 50 else 0 for c in range(width)] for r in range(height)
    ]
    detection = {
        "x": 20 / width,
        "y": 20 / height,
        "width": 30 / width,
        "height": 20 / height,
        "label": "hammer",
        "detection_id": "t:0",
    }
    intrinsics = {
        "fx": 200.0,
        "fy": 200.0,
        "cx": width / 2.0,
        "cy": height / 2.0,
        "width": width,
        "height": height,
    }
    region = grasp_bag.region_from_detection(
        detection, depth=depth, intrinsics=intrinsics, depth_scale=0.001
    )
    hypotheses = grasp_bag.propose_grasps(region)
    frames = grasp_bag.render_debug_set(
        color_rgb=color,
        depth=depth,
        detection=detection,
        region=region,
        hypotheses=hypotheses,
        intrinsics=intrinsics,
    )
    assert set(frames) == {"color", "depth", "segments", "pieces"}
    assert (frames["color"].width, frames["color"].height) == (width, height)
    tight = grasp_bag.crop_box(detection, image_width=width, image_height=height)
    for suffix in ("depth", "segments", "pieces"):
        assert (frames[suffix].width, frames[suffix].height) == (
            tight[2] - tight[0],
            tight[3] - tight[1],
        )
        png = grasp_bag.encode_png(frames[suffix].width, frames[suffix].height, frames[suffix].rgb)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert list(tmp_path.iterdir()) == []


def _table_object_scene(
    *, width: int = 80, height: int = 80, table_raw: int = 400, object_raw: int = 360
) -> tuple[list[list[int]], dict[str, float | int], dict[str, float | str], dict[str, float | str]]:
    """Table fills the frame; object top is 40 mm closer. Object ~24×24 px so
    the remaining cloud stays above ``MIN_SEGMENT_POINTS`` after 5 mm voxels.
    """

    depth = [[table_raw for _ in range(width)] for _ in range(height)]
    for row in range(28, 52):
        for col in range(28, 52):
            depth[row][col] = object_raw
    intrinsics: dict[str, float | int] = {
        "fx": 200.0,
        "fy": 200.0,
        "cx": width / 2.0,
        "cy": height / 2.0,
        "width": width,
        "height": height,
    }
    loose = {
        "label": "hammer",
        "x": 16 / width,
        "y": 16 / height,
        "width": 48 / width,
        "height": 48 / height,
    }
    tight = {
        "label": "hammer",
        "x": 28 / width,
        "y": 28 / height,
        "width": 24 / width,
        "height": 24 / height,
    }
    return depth, intrinsics, loose, tight


def test_parse_args_accepts_voxel_m() -> None:
    args = grasp_bag.parse_args(
        [
            "--bag",
            "/tmp/missing-bag",
            "--golden",
            str(GOLDEN),
            "--depth-scale",
            "0.001",
            "--voxel-m",
            "0.003",
        ]
    )
    assert args.voxel_m == 0.003
    with pytest.raises(SystemExit, match="voxel-m"):
        grasp_bag.require_voxel_m(0.0)
    args = grasp_bag.parse_args(
        [
            "--bag",
            "/tmp/missing-bag",
            "--golden",
            str(GOLDEN),
            "--depth-scale",
            "0.001",
            "--no-table-remove",
        ]
    )
    assert args.no_table_remove is True


def test_table_removal_does_not_mutate_source_depth() -> None:
    depth, intrinsics, loose, _tight = _table_object_scene()
    before = [row[:] for row in depth]
    removal = grasp_bag.apply_table_removal(
        depth,
        loose,
        depth_scale=0.001,
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
        image_width=int(intrinsics["width"]),
        image_height=int(intrinsics["height"]),
    )
    assert depth == before
    assert removal.support is not None
    assert removal.removed > 0
    assert removal.depth != before


def test_table_removal_loose_bbox_stops_grasping_the_roi_box() -> None:
    depth, intrinsics, loose, _tight = _table_object_scene()
    removal = grasp_bag.apply_table_removal(
        depth,
        loose,
        depth_scale=0.001,
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
        image_width=int(intrinsics["width"]),
        image_height=int(intrinsics["height"]),
    )
    assert removal.support is not None
    assert removal.support.origin[2] == pytest.approx(0.4, abs=0.01)
    assert removal.removed > 0
    left, top, right, bottom = grasp_bag.roi_pixel_rect(
        loose, image_width=int(intrinsics["width"]), image_height=int(intrinsics["height"])
    )
    remaining = [
        removal.depth[row][col]
        for row in range(top, bottom)
        for col in range(left, right)
        if removal.depth[row][col] > 0
    ]
    assert remaining
    assert set(remaining) == {360}

    region_after = grasp_bag.region_from_detection(
        loose, depth=removal.depth, intrinsics=intrinsics, depth_scale=0.001
    )
    after = grasp_bag.propose_grasps(region_after)
    assert after
    assert after[0].xyz[2] == pytest.approx(0.36 + 0.0298 / 2.0, abs=0.03)
    short = grasp_bag.bbox_short_m(loose, intrinsics=intrinsics, z_m=float(after[0].xyz[2]))
    assert after[0].width_m < short * 0.7
    report = "\n".join(grasp_bag.format_table_report(removal))
    assert "table=ok" in report


def test_thin_handle_between_raised_heads_survives_table_removal() -> None:
    # A1 monkeyspanner: box ends sit ~10 mm above the mat, the flat handle
    # only ~3 mm. Per-pixel |d|≤5 mm zeroed the handle and left two islands.
    width, height = 80, 80
    table_raw, head_raw, bar_raw, speckle_raw = 400, 390, 397, 397
    depth = [[table_raw for _ in range(width)] for _ in range(height)]
    for row in range(36, 44):
        for col in range(18, 28):
            depth[row][col] = head_raw
        for col in range(52, 62):
            depth[row][col] = head_raw
    for row in range(39, 42):
        for col in range(28, 52):
            depth[row][col] = bar_raw
    for row in range(8, 12):
        for col in range(8, 12):
            depth[row][col] = speckle_raw
    detection = {
        "label": "monkeyspanner",
        "x": 6 / width,
        "y": 6 / height,
        "width": 62 / width,
        "height": 50 / height,
    }
    removal = grasp_bag.apply_table_removal(
        depth,
        detection,
        depth_scale=0.001,
        fx=200.0,
        fy=200.0,
        cx=float(width) / 2.0,
        cy=float(height) / 2.0,
        image_width=width,
        image_height=height,
    )
    assert removal.support is not None
    left, top, right, bottom = grasp_bag.roi_pixel_rect(
        detection, image_width=width, image_height=height
    )
    remaining = {
        removal.depth[row][col]
        for row in range(top, bottom)
        for col in range(left, right)
        if removal.depth[row][col] > 0
    }
    assert remaining == {head_raw, bar_raw}
    assert removal.depth[40][40] == bar_raw
    assert removal.depth[10][10] == 0
    report = "\n".join(grasp_bag.format_table_report(removal))
    assert "keep=2 mm" in report


def test_table_removal_tight_bbox_finds_table_via_ring() -> None:
    depth, intrinsics, _loose, tight = _table_object_scene()
    removal = grasp_bag.apply_table_removal(
        depth,
        tight,
        depth_scale=0.001,
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
        image_width=int(intrinsics["width"]),
        image_height=int(intrinsics["height"]),
    )
    assert removal.support is not None
    assert removal.removed >= 0
    region = grasp_bag.region_from_detection(
        tight, depth=removal.depth, intrinsics=intrinsics, depth_scale=0.001
    )
    hypotheses = grasp_bag.propose_grasps(region)
    assert hypotheses
    assert hypotheses[0].xyz[2] == pytest.approx(0.36 + 0.0298 / 2.0, abs=0.03)


def test_table_removal_fail_closed_without_horizontal_support() -> None:
    width, height = 80, 80
    depth = [[0 for _ in range(width)] for _ in range(height)]
    depth[40][40] = 400
    detection = {
        "label": "hammer",
        "x": 0.4,
        "y": 0.4,
        "width": 0.2,
        "height": 0.2,
    }
    removal = grasp_bag.apply_table_removal(
        depth,
        detection,
        depth_scale=0.001,
        fx=200.0,
        fy=200.0,
        cx=40.0,
        cy=40.0,
        image_width=width,
        image_height=height,
    )
    assert removal.support is None
    assert removal.removed == 0
    report = "\n".join(grasp_bag.format_table_report(removal))
    assert "table=none" in report
    assert "fail-closed" in report
