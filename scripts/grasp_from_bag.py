#!/usr/bin/env python3
"""A1 등 마스터 PC bag 한 프레임을 ``propose_grasps`` 에 넣는다.

``detection_node`` 배선이 아니다. ROS 그래프를 띄우지 않고 rosbag2 를
오프라인으로 읽어, 골든 JSON 의 bbox 와 같은 ``header.stamp`` 의 aligned
depth + color CameraInfo 로 ``GraspRegion`` 을 만든다. 짝이 없으면 가장
가까운 프레임을 고르지 않는다 — 노드 캐시와 같은 정확 일치다.

bag 은 저장소에 없다. 마스터 PC ``~/rokey_bags/`` 와
``tests/fixtures/README.md`` 「수집한 bag」 표의 sha256 이 신원이다.
``depth_scale`` 은 CameraInfo 에 없으므로 CLI 로 넘긴다. 0.001 을 기본값으로
두지 않는다.

사용 (마스터 PC, ROS Jazzy sourced, 도메인 번호 불필요)::

    python3 scripts/grasp_from_bag.py \\
      --bag ~/rokey_bags/rokey_p2_phase15_tools_A1_20260903_2025 \\
      --golden tests/fixtures/golden/replay_1788434747_206459717.json \\
      --depth-scale 0.001 \\
      --label hammer

골든 디렉터리(A1 8장)::

    python3 scripts/grasp_from_bag.py \\
      --bag ~/rokey_bags/rokey_p2_phase15_tools_A1_20260903_2025 \\
      --golden tests/fixtures/golden \\
      --depth-scale 0.001

``--label`` 을 빼면 각 프레임의 검출을 전부 돌린다. 미리보기는 메모리에만
만든다. 검색 ROI 와 그림은 검출 bbox 그대로다. 오버레이는 1등 파지만.
``--out`` 은 PNG 를 쓰지 않는다.
터미널 ``faces=`` / ``split=`` 이 면 분리 여부다. PNG 밝기는 높이다.
세그먼트는 region-grow occupancy 를 높이(가까운 쪽)로 밝게 칠하고, 피스는
그랩이 쓰는 top-down 볼록 조각이다. git 에 넣지 않는다.

기본으로 전체 프레임 sequential RANSAC 이 수평 지지면 하나를 고르고, bbox
ROI 에서 그 평면 위 ``τ`` 보다 확실히 솟은 픽셀을 씨로 삼아, ``keep`` 과
``τ`` 사이의 얇은 연결만 남긴 뒤 ``propose_grasps`` 를 부른다. 픽셀마다
``|d|≤τ`` 로 지우면 A1 스패너 손잡이처럼 테이블에 붙은 얇은 물체가 잘린다.
전처리는 ``grasp/table_remove.py`` 다. ``geometry.py`` 는 그대로다. 겹치는
지지면이 없으면 이 하네스는 ``[]`` 이다. 끄려면 ``--no-table-remove``.

실기 ``GetGraspCandidates`` 는 같은 모듈을 ``propose_grasps`` 직전에 부른다.
지지면이 없으면 원본 depth 로 진행한다. 채택 값은
``tests/fixtures/README.md`` §5.
"""

from __future__ import annotations

import argparse
import array
import importlib.util
import json
import math
import struct
import sys
import time
import zlib
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
GRASP_DIR = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "grasp"
GEOMETRY_PATH = GRASP_DIR / "geometry.py"

# detection_node.py / replay_bag.py 와 같은 이름. 테스트가 세 파일을 대조한다.
ALIGNED_DEPTH_TOPIC = "/camera/camera/aligned_depth_to_color/image_raw"
COLOR_CAMERA_INFO_TOPIC = "/camera/camera/color/camera_info"
COLOR_IMAGE_TOPIC = "/camera/camera/color/image_raw"

DEPTH_ENCODINGS = frozenset({"16uc1", "mono16"})
# Rank-1 only. Lower ranks stacked on the same cell look like a star.
MAX_DRAW = 1
TIP_MARKER_PX = 6
FALLBACK_PREVIEW_Z_M = 0.4
STAGE_COLORS = (
    (56, 196, 92),
    (232, 148, 36),
    (72, 124, 228),
    (214, 84, 168),
    (32, 186, 186),
    (196, 208, 48),
    (228, 88, 64),
    (148, 96, 224),
)


def _load_grasp() -> tuple[Any, Any]:
    parent_name = "rokey_p2_vision"
    pkg_name = "rokey_p2_vision.grasp"
    parent = sys.modules.get(parent_name)
    if parent is None:
        parent = ModuleType(parent_name)
        parent.__path__ = [str(GRASP_DIR.parent)]
        sys.modules[parent_name] = parent
    pkg = sys.modules.get(pkg_name)
    if pkg is None:
        pkg = ModuleType(pkg_name)
        pkg.__path__ = [str(GRASP_DIR)]
        pkg.__file__ = str(GRASP_DIR / "__init__.py")
        sys.modules[pkg_name] = pkg
    types_name = f"{pkg_name}.types"
    if types_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(types_name, GRASP_DIR / "types.py")
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load grasp types")
        module = importlib.util.module_from_spec(spec)
        sys.modules[types_name] = module
        spec.loader.exec_module(module)
    geo_name = f"{pkg_name}.geometry"
    if geo_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(geo_name, GEOMETRY_PATH)
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load grasp geometry")
        module = importlib.util.module_from_spec(spec)
        sys.modules[geo_name] = module
        spec.loader.exec_module(module)
    types_mod = sys.modules[types_name]
    return sys.modules[geo_name].propose_grasps, types_mod.GraspRegion


def _load_table_remove() -> Any:
    name = "rokey_p2_vision.grasp.table_remove"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location(name, GRASP_DIR / "table_remove.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load grasp table_remove")
    module = importlib.util.module_from_spec(spec)
    module.__package__ = "rokey_p2_vision.grasp"
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


propose_grasps, GraspRegion = _load_grasp()
GEO = sys.modules["rokey_p2_vision.grasp.geometry"]
TABLE = _load_table_remove()
SupportPlane = TABLE.SupportPlane
TableRemoval = TABLE.TableRemoval
TABLE_VOXEL_M = TABLE.TABLE_VOXEL_M
TABLE_TAU_M = TABLE.TABLE_TAU_M
TABLE_KEEP_M = TABLE.TABLE_KEEP_M
roi_pixel_rect = TABLE.roi_pixel_rect
sequential_support_planes = TABLE.sequential_support_planes
apply_table_removal = TABLE.apply_table_removal
format_table_report = TABLE.format_table_report


def stamp_ns(sec: object, nanosec: object) -> int:
    """header.stamp 를 정수 나노초로. 필드가 없으면 ValueError."""

    try:
        seconds = int(sec)
        nano = int(nanosec)
    except (TypeError, ValueError) as exc:
        raise ValueError("stamp sec/nanosec must be integers") from exc
    if nano < 0 or nano >= 1_000_000_000:
        raise ValueError(f"stamp nanosec out of range: {nano}")
    return seconds * 1_000_000_000 + nano


def stamp_from_mapping(stamp: object) -> int:
    if not isinstance(stamp, Mapping):
        raise ValueError("stamp must be an object with sec and nanosec")
    return stamp_ns(stamp.get("sec"), stamp.get("nanosec"))


def format_stamp_ns(value: int) -> str:
    seconds, nano = divmod(value, 1_000_000_000)
    return f"{seconds}.{nano:09d}"


def as_bytes(data: object) -> bytes:
    """sensor_msgs/Image.data. Jazzy cdr 역직렬화는 array.array('B') 를 준다."""

    if isinstance(data, (bytes, bytearray)):
        return bytes(data)
    if isinstance(data, memoryview):
        return data.tobytes()
    if isinstance(data, array.array):
        return data.tobytes()
    if isinstance(data, list):
        return bytes(data)
    raise ValueError(f"Image.data must be bytes-like, got {type(data).__name__}")


def decode_uint16_depth(
    *,
    height: int,
    width: int,
    encoding: str,
    step: int,
    is_bigendian: object,
    data: object,
) -> list[list[int]]:
    """sensor_msgs/Image uint16 depth → row-major nested lists. numpy 없음."""

    if height <= 0 or width <= 0:
        raise ValueError("Image height and width must be positive")
    kind = encoding.strip().lower()
    if kind not in DEPTH_ENCODINGS:
        raise ValueError(f"unsupported depth encoding {encoding!r}; expected 16UC1 or mono16")
    payload = as_bytes(data)
    row_step = width * 2 if step <= 0 else int(step)
    if row_step < width * 2:
        raise ValueError(f"Image.step {row_step} is smaller than width*2")
    needed = height * row_step
    if len(payload) < needed:
        raise ValueError(f"Image.data is {len(payload)} bytes, need {needed}")
    endian = ">" if bool(is_bigendian) else "<"
    rows: list[list[int]] = []
    for row in range(height):
        offset = row * row_step
        rows.append(list(struct.unpack_from(f"{endian}{width}H", payload, offset)))
    return rows


def decode_color_rgb(
    *,
    height: int,
    width: int,
    encoding: str,
    step: int,
    data: object,
) -> bytearray:
    """sensor_msgs/Image color → packed RGB8. numpy/cv2 없음."""

    if height <= 0 or width <= 0:
        raise ValueError("Image height and width must be positive")
    kind = encoding.strip().lower()
    payload = as_bytes(data)
    if kind in {"rgb8", "bgr8"}:
        channels = 3
        swap_bgr = kind == "bgr8"
    elif kind == "rgba8":
        channels = 4
        swap_bgr = False
    else:
        raise ValueError(f"unsupported color encoding {encoding!r}; expected rgb8, bgr8, or rgba8")
    row_step = width * channels if step <= 0 else int(step)
    if row_step < width * channels:
        raise ValueError(f"Image.step {row_step} is smaller than width*{channels}")
    needed = height * row_step
    if len(payload) < needed:
        raise ValueError(f"Image.data is {len(payload)} bytes, need {needed}")
    out = bytearray(height * width * 3)
    for row in range(height):
        src = row * row_step
        dst = row * width * 3
        for col in range(width):
            i = src + col * channels
            o = dst + col * 3
            if swap_bgr:
                out[o], out[o + 1], out[o + 2] = payload[i + 2], payload[i + 1], payload[i]
            else:
                out[o], out[o + 1], out[o + 2] = payload[i], payload[i + 1], payload[i + 2]
    return out


class RgbFrame(NamedTuple):
    rgb: bytearray
    width: int
    height: int


def crop_box(
    detection: Mapping[str, Any], *, image_width: int, image_height: int
) -> tuple[int, int, int, int]:
    """검출 bbox 를 이미지 안으로 자른다. 패딩 없음 — 검색 ROI."""

    left, top, right, bottom = bbox_pixels(
        detection, image_width=image_width, image_height=image_height
    )
    left = min(max(left, 0), image_width)
    right = min(max(right, 0), image_width)
    top = min(max(top, 0), image_height)
    bottom = min(max(bottom, 0), image_height)
    if left >= right or top >= bottom:
        raise SystemExit("detection bbox 가 비어 있습니다")
    return left, top, right, bottom


def preview_pad_px(*, fx: float, fy: float, z_m: float) -> tuple[int, int]:
    """Finger tips sit at width/2 + thickness/2. Pad for RG2 max opening."""

    offset_m = float(GEO.GRIPPER_MAX_APERTURE_M) / 2.0 + float(GEO.FINGER_THICKNESS_M) / 2.0
    z = max(float(z_m), 1e-6)
    return (
        int(math.ceil(offset_m * float(fx) / z)) + TIP_MARKER_PX,
        int(math.ceil(offset_m * float(fy) / z)) + TIP_MARKER_PX,
    )


def preview_z_m(
    depth: list[list[int]],
    box: tuple[int, int, int, int],
    *,
    hypotheses: Sequence[Any],
    depth_scale: float | None,
) -> float:
    if hypotheses:
        z = float(hypotheses[0].xyz[2])
        if z > 1e-6:
            return z
    left, top, right, bottom = box
    rows = len(depth)
    values = [
        depth[row][col]
        for row in range(top, bottom)
        for col in range(left, right)
        if 0 <= row < rows and 0 <= col < len(depth[row]) and depth[row][col] > 0
    ]
    if values and depth_scale is not None and depth_scale > 0.0:
        values.sort()
        return values[len(values) // 2] * float(depth_scale)
    return FALLBACK_PREVIEW_Z_M


def preview_crop_box(
    detection: Mapping[str, Any],
    *,
    image_width: int,
    image_height: int,
    pad_x: int,
    pad_y: int,
) -> tuple[int, int, int, int]:
    left, top, right, bottom = crop_box(
        detection, image_width=image_width, image_height=image_height
    )
    pad_x = max(0, int(pad_x))
    pad_y = max(0, int(pad_y))
    left = max(0, left - pad_x)
    top = max(0, top - pad_y)
    right = min(image_width, right + pad_x)
    bottom = min(image_height, bottom + pad_y)
    if left >= right or top >= bottom:
        raise SystemExit("padded preview crop is empty")
    return left, top, right, bottom


def roi_raw_span(depth: list[list[int]], box: tuple[int, int, int, int]) -> tuple[int, int] | None:
    left, top, right, bottom = box
    values = [
        depth[row][col]
        for row in range(top, bottom)
        for col in range(left, right)
        if depth[row][col] > 0
    ]
    if not values:
        return None
    values.sort()
    lo = values[(len(values) * 2) // 100]
    hi = values[(len(values) * 98) // 100]
    if hi <= lo:
        hi = lo + 1
    return lo, hi


def depth_false_color(raw: int, span: tuple[int, int] | None) -> tuple[int, int, int]:
    """ROI 안 min–max. 가까울수록 밝고 노랗다 — 테이블과 물체가 갈린다."""

    if raw <= 0:
        return (16, 16, 20)
    if span is None:
        tone = 70 + min(170, raw // 4)
        return (tone, tone, tone + 8)
    lo, hi = span
    t = (raw - lo) / float(hi - lo)
    t = min(1.0, max(0.0, t))
    # 0 = near (object), 1 = far (table)
    if t < 0.5:
        u = t * 2.0
        return (
            int(255 + (32 - 255) * u),
            int(232 + (186 - 232) * u),
            int(72 + (186 - 72) * u),
        )
    u = (t - 0.5) * 2.0
    return (
        int(32 + (28 - 32) * u),
        int(186 + (40 - 186) * u),
        int(186 + (88 - 186) * u),
    )


def render_roi_depth_rgb(
    depth: list[list[int]],
    box: tuple[int, int, int, int],
    *,
    span_box: tuple[int, int, int, int] | None = None,
) -> tuple[bytearray, int, int]:
    left, top, right, bottom = box
    crop_w = right - left
    crop_h = bottom - top
    span = roi_raw_span(depth, span_box if span_box is not None else box)
    rgb = bytearray(crop_w * crop_h * 3)
    for row in range(crop_h):
        src_row = depth[top + row]
        dst = row * crop_w * 3
        for col in range(crop_w):
            color = depth_false_color(src_row[left + col], span)
            i = dst + col * 3
            rgb[i], rgb[i + 1], rgb[i + 2] = color
    return rgb, crop_w, crop_h


def encode_png(width: int, height: int, rgb: bytearray) -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(tag + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 3
    for row in range(height):
        raw.append(0)
        raw.extend(rgb[row * stride : (row + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def write_png(path: Path, width: int, height: int, rgb: bytearray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_png(width, height, rgb))


def _put(
    rgb: bytearray, width: int, height: int, x: int, y: int, color: tuple[int, int, int]
) -> None:
    if not (0 <= x < width and 0 <= y < height):
        return
    i = (y * width + x) * 3
    rgb[i], rgb[i + 1], rgb[i + 2] = color


def _disk(
    rgb: bytearray,
    width: int,
    height: int,
    cx: int,
    cy: int,
    radius: int,
    color: tuple[int, int, int],
) -> None:
    r2 = radius * radius
    for y in range(cy - radius, cy + radius + 1):
        for x in range(cx - radius, cx + radius + 1):
            if (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r2:
                _put(rgb, width, height, x, y, color)


def _line(
    rgb: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
    thickness: int,
) -> None:
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        _disk(rgb, width, height, x, y, thickness, color)
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy


def _quat_rotate(
    xyzw: tuple[float, float, float, float], vec: tuple[float, float, float]
) -> tuple[float, float, float]:
    x, y, z, w = xyzw
    vx, vy, vz = vec
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def _offset(
    origin: tuple[float, float, float], axis: tuple[float, float, float], metres: float
) -> tuple[float, float, float]:
    return (
        origin[0] + axis[0] * metres,
        origin[1] + axis[1] * metres,
        origin[2] + axis[2] * metres,
    )


def project_uv(
    xyz: tuple[float, float, float], *, fx: float, fy: float, cx: float, cy: float
) -> tuple[float, float] | None:
    x, y, z = xyz
    if z <= 0.0:
        return None
    return fx * x / z + cx, fy * y / z + cy


def bbox_pixels(
    detection: Mapping[str, Any], *, image_width: int, image_height: int
) -> tuple[int, int, int, int]:
    left = int(round(float(detection["x"]) * image_width))
    top = int(round(float(detection["y"]) * image_height))
    right = int(round((float(detection["x"]) + float(detection["width"])) * image_width))
    bottom = int(round((float(detection["y"]) + float(detection["height"])) * image_height))
    return left, top, right, bottom


def _rect(rgb: bytearray, width: int, height: int, box: tuple[int, int, int, int]) -> None:
    left, top, right, bottom = box
    _line(rgb, width, height, left, top, right, top, (255, 220, 70), 1)
    _line(rgb, width, height, right, top, right, bottom, (255, 220, 70), 1)
    _line(rgb, width, height, right, bottom, left, bottom, (255, 220, 70), 1)
    _line(rgb, width, height, left, bottom, left, top, (255, 220, 70), 1)


def _blend_put(
    rgb: bytearray,
    width: int,
    height: int,
    x: int,
    y: int,
    color: tuple[int, int, int],
    alpha: int,
) -> None:
    if not (0 <= x < width and 0 <= y < height):
        return
    i = (y * width + x) * 3
    inv = 255 - alpha
    rgb[i] = (rgb[i] * inv + color[0] * alpha) // 255
    rgb[i + 1] = (rgb[i + 1] * inv + color[1] * alpha) // 255
    rgb[i + 2] = (rgb[i + 2] * inv + color[2] * alpha) // 255


def overlay_grasps(
    rgb: bytearray,
    *,
    image_width: int,
    image_height: int,
    detection: Mapping[str, Any],
    hypotheses: Sequence[Any],
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    origin: tuple[int, int] = (0, 0),
    frame_width: int | None = None,
    frame_height: int | None = None,
) -> None:
    ox, oy = origin
    full_w = image_width if frame_width is None else frame_width
    full_h = image_height if frame_height is None else frame_height
    box = bbox_pixels(detection, image_width=full_w, image_height=full_h)
    _rect(
        rgb,
        image_width,
        image_height,
        (box[0] - ox, box[1] - oy, box[2] - ox, box[3] - oy),
    )
    finger_r = float(GEO.FINGER_THICKNESS_M)
    for rank, hyp in enumerate(hypotheses[:MAX_DRAW], start=1):
        close = _quat_rotate(hyp.xyzw, (1.0, 0.0, 0.0))
        major = _quat_rotate(hyp.xyzw, (0.0, 1.0, 0.0))
        half = hyp.width_m / 2.0
        left = project_uv(_offset(hyp.xyz, close, -half), fx=fx, fy=fy, cx=cx, cy=cy)
        right = project_uv(_offset(hyp.xyz, close, half), fx=fx, fy=fy, cx=cx, cy=cy)
        center = project_uv(hyp.xyz, fx=fx, fy=fy, cx=cx, cy=cy)
        a0 = project_uv(_offset(hyp.xyz, major, -0.008), fx=fx, fy=fy, cx=cx, cy=cy)
        a1 = project_uv(_offset(hyp.xyz, major, 0.008), fx=fx, fy=fy, cx=cx, cy=cy)
        if None in (left, right, center, a0, a1):
            continue

        def px(uv: tuple[float, float]) -> tuple[int, int]:
            return int(round(uv[0])) - ox, int(round(uv[1])) - oy

        cyan = (80, 220, 255) if rank == 1 else (40, 140, 180)
        magenta = (255, 90, 180) if rank == 1 else (160, 50, 110)
        yellow = (255, 220, 70) if rank == 1 else (200, 140, 40)
        _line(rgb, image_width, image_height, *px(left), *px(right), cyan, 2 if rank == 1 else 1)
        _line(rgb, image_width, image_height, *px(a0), *px(a1), magenta, 2 if rank == 1 else 1)
        _disk(rgb, image_width, image_height, *px(center), 5 if rank == 1 else 3, yellow)
        if rank == 1:
            tip_l = project_uv(
                _offset(hyp.xyz, close, -(half + finger_r / 2.0)), fx=fx, fy=fy, cx=cx, cy=cy
            )
            tip_r = project_uv(
                _offset(hyp.xyz, close, half + finger_r / 2.0), fx=fx, fy=fy, cx=cx, cy=cy
            )
            if tip_l is not None:
                _disk(rgb, image_width, image_height, *px(tip_l), TIP_MARKER_PX, (250, 250, 255))
            if tip_r is not None:
                _disk(rgb, image_width, image_height, *px(tip_r), TIP_MARKER_PX, (250, 250, 255))


def _z_weight(z: float, z_near: float, z_far: float) -> float:
    span = z_far - z_near
    if span < 1e-4:
        return 1.0
    t = min(1.0, max(0.0, (z - z_near) / span))
    return 1.0 - 0.7 * t


def _paint_filled_groups(
    rgb: bytearray,
    *,
    image_width: int,
    image_height: int,
    origin: tuple[int, int],
    cloud: Sequence[Any],
    groups: Sequence[Sequence[int]],
    fx: float,
    fy: float,
    cx: float,
    cy: float,
) -> None:
    """occupancy 칸을 채운다. 가까운 점(물체)이 더 불투명해서 실루엣이 난다."""

    leaf = float(GEO.VOXEL_LEAF_M)
    zs = [cloud[i][2] for group in groups for i in group if cloud[i][2] > 1e-6]
    if not zs:
        zs = [point[2] for point in cloud if point[2] > 1e-6]
    if not zs:
        return
    z_near = min(zs)
    z_far = max(zs)
    ox, oy = origin
    for group_i, indices in enumerate(groups):
        if not indices:
            continue
        hue = STAGE_COLORS[group_i % len(STAGE_COLORS)]
        points = [cloud[i] for i in indices]
        cell_zs: dict[tuple[int, int], list[float]] = {}
        for point in points:
            cell_zs.setdefault(GEO._xy_cell(point), []).append(point[2])
        for cell in GEO._segment_occupancy(points):
            zlist = cell_zs.get(cell)
            z = sum(zlist) / len(zlist) if zlist else (z_near + z_far) / 2.0
            col_i, row_i = cell
            corners = (
                (col_i * leaf, row_i * leaf, z),
                ((col_i + 1) * leaf, row_i * leaf, z),
                ((col_i + 1) * leaf, (row_i + 1) * leaf, z),
                (col_i * leaf, (row_i + 1) * leaf, z),
            )
            uvs = [project_uv(corner, fx=fx, fy=fy, cx=cx, cy=cy) for corner in corners]
            if any(uv is None for uv in uvs):
                continue
            us = [uv[0] for uv in uvs if uv is not None]
            vs = [uv[1] for uv in uvs if uv is not None]
            u0 = int(math.floor(min(us))) - ox
            u1 = int(math.ceil(max(us))) - ox
            v0 = int(math.floor(min(vs))) - oy
            v1 = int(math.ceil(max(vs))) - oy
            weight = _z_weight(z, z_near, z_far)
            color = (
                min(255, int(hue[0] * weight + 36 * (1.0 - weight))),
                min(255, int(hue[1] * weight + 36 * (1.0 - weight))),
                min(255, int(hue[2] * weight + 40 * (1.0 - weight))),
            )
            alpha = 50 + int(170 * weight)
            for py in range(v0, v1 + 1):
                for px in range(u0, u1 + 1):
                    _blend_put(rgb, image_width, image_height, px, py, color, alpha)


def render_roi_view(
    *,
    depth: list[list[int]],
    detection: Mapping[str, Any],
    hypotheses: Sequence[Any],
    intrinsics: Mapping[str, float | int],
    cloud: Sequence[Any] = (),
    groups: Sequence[Sequence[int]] = (),
    depth_scale: float | None = None,
) -> RgbFrame:
    del depth_scale
    frame_w = int(intrinsics["width"])
    frame_h = int(intrinsics["height"])
    box = crop_box(detection, image_width=frame_w, image_height=frame_h)
    rgb, crop_w, crop_h = render_roi_depth_rgb(depth, box)
    if cloud and groups:
        _paint_filled_groups(
            rgb,
            image_width=crop_w,
            image_height=crop_h,
            origin=(box[0], box[1]),
            cloud=cloud,
            groups=groups,
            fx=float(intrinsics["fx"]),
            fy=float(intrinsics["fy"]),
            cx=float(intrinsics["cx"]),
            cy=float(intrinsics["cy"]),
        )
    overlay_grasps(
        rgb,
        image_width=crop_w,
        image_height=crop_h,
        detection=detection,
        hypotheses=hypotheses,
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
        origin=(box[0], box[1]),
        frame_width=frame_w,
        frame_height=frame_h,
    )
    return RgbFrame(rgb, crop_w, crop_h)


def render_preview(
    *,
    color_rgb: bytearray,
    depth: list[list[int]],
    detection: Mapping[str, Any],
    hypotheses: Sequence[Any],
    intrinsics: Mapping[str, float | int],
    depth_scale: float | None = None,
) -> tuple[RgbFrame, RgbFrame]:
    width = int(intrinsics["width"])
    height = int(intrinsics["height"])
    if len(color_rgb) != width * height * 3:
        raise SystemExit("color 프레임 크기가 CameraInfo 와 다릅니다")
    color = bytearray(color_rgb)
    overlay_grasps(
        color,
        image_width=width,
        image_height=height,
        detection=detection,
        hypotheses=hypotheses,
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
    )
    depth_frame = render_roi_view(
        depth=depth,
        detection=detection,
        hypotheses=hypotheses,
        intrinsics=intrinsics,
        depth_scale=depth_scale,
    )
    return RgbFrame(color, width, height), depth_frame


def intrinsics_from_k(k: Sequence[object], *, width: int, height: int) -> dict[str, float | int]:
    """CameraInfo.k 3x3 row-major. detection_pose.intrinsics_from_camera_info 와 동일."""

    if len(k) < 6:
        raise ValueError("CameraInfo.k must have 9 entries (need indices 0,2,4,5)")
    return {
        "fx": float(k[0]),
        "fy": float(k[4]),
        "cx": float(k[2]),
        "cy": float(k[5]),
        "width": int(width),
        "height": int(height),
    }


def load_golden_frame(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"golden JSON 이 없습니다: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"golden JSON 이 아닙니다: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit(f"golden JSON 최상위는 object 여야 합니다: {path}")
    return payload


def list_golden_paths(golden: Path) -> tuple[Path, ...]:
    """한 JSON 이거나 ``replay_*.json`` 디렉터리. 재귀하지 않는다."""

    path = golden.expanduser()
    if path.is_file():
        return (path,)
    if path.is_dir():
        found = tuple(sorted(item for item in path.glob("replay_*.json") if item.is_file()))
        if not found:
            raise SystemExit(f"no replay_*.json in {path}")
        return found
    raise SystemExit(f"golden JSON 이 없습니다: {path}")


def file_stem(label: str, detection_id: str) -> str:
    raw = f"{label}-{detection_id}" if detection_id else label
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in raw)
    return cleaned or "grasp"


def grasp_stage_layers(region: Any) -> tuple[list[Any], list[list[int]], list[list[int]]]:
    """propose_grasps 와 같은 중간 단계. 옆면 세그먼트는 pieces 에서 뺀다."""

    cloud = GEO._roi_cloud(region)
    if cloud is None:
        return [], [], []
    sampled = GEO._voxel_downsample(cloud, GEO.VOXEL_LEAF_M)
    if len(sampled) < GEO.MIN_SEGMENT_POINTS:
        return sampled, [], []
    normals = GEO._estimate_normals(sampled, GEO.NORMAL_K)
    segments = GEO._region_grow(sampled, normals)
    whole_com = GEO._centroid(sampled)
    if whole_com is not None:
        segments = GEO._order_groups_by_com(sampled, segments, whole_com)
    pieces: list[list[int]] = []
    for indices in segments:
        segment = [sampled[i] for i in indices]
        centroid, axes = GEO._pca(segment)
        if axes is None or centroid is None:
            continue
        normal = axes[0]
        if abs(normal[2]) < GEO.TOPDOWN_MIN_ABS_NZ:
            continue
        decomposed, _cuts = GEO._convex_decompose_xy(sampled, indices)
        if whole_com is not None:
            decomposed = GEO._order_groups_by_com(sampled, decomposed, whole_com)
        pieces.extend(decomposed)
    return sampled, segments, pieces


def face_records(cloud: Sequence[Any], segments: Sequence[Sequence[int]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, indices in enumerate(segments):
        points = [cloud[i] for i in indices]
        zs = [point[2] for point in points if point[2] > 1e-6]
        if not zs:
            continue
        _, axes = GEO._pca(points)
        abs_nz = abs(axes[0][2]) if axes is not None else float("nan")
        topdown = axes is not None and abs(axes[0][2]) >= GEO.TOPDOWN_MIN_ABS_NZ
        zs_sorted = sorted(zs)
        rows.append(
            {
                "index": index,
                "n": len(indices),
                "z_min": min(zs),
                "z_max": max(zs),
                "z_med": zs_sorted[len(zs_sorted) // 2],
                "abs_nz": abs_nz,
                "topdown": topdown,
            }
        )
    return rows


def bbox_short_m(
    detection: Mapping[str, Any],
    *,
    intrinsics: Mapping[str, float | int],
    z_m: float,
) -> float:
    if z_m <= 1e-6:
        return 0.0
    left, top, right, bottom = crop_box(
        detection,
        image_width=int(intrinsics["width"]),
        image_height=int(intrinsics["height"]),
    )
    span_x = (right - left) * z_m / float(intrinsics["fx"])
    span_y = (bottom - top) * z_m / float(intrinsics["fy"])
    return min(span_x, span_y)


def format_split_report(
    cloud: Sequence[Any],
    segments: Sequence[Sequence[int]],
    pieces: Sequence[Sequence[int]],
    *,
    detection: Mapping[str, Any],
    intrinsics: Mapping[str, float | int],
    hypotheses: Sequence[Any],
) -> list[str]:
    """테이블/사물 라벨이 아니라 region-grow 면이 몇 개인지. PNG 밝기는 높이다."""

    rows = face_records(cloud, segments)
    if not rows:
        return ["    faces=0 — no region-grow face"]
    z0 = min(row["z_min"] for row in rows)
    z1 = max(row["z_max"] for row in rows)
    kept = sum(1 for row in rows if row["topdown"])
    lines = [
        f"    faces={len(rows)} grown, {kept} top-down, pieces={len(pieces)}; "
        f"z={z0:.3f}..{z1:.3f} m (Δ{(z1 - z0) * 1000:.0f} mm)"
    ]
    if len(rows) == 1:
        lines.append("    split=no — one face; table and object were not separated by normals")
    else:
        meds = sorted(row["z_med"] for row in rows)
        gap = meds[-1] - meds[0]
        if gap >= 0.015:
            lines.append(
                f"    split=z — {len(rows)} faces, median-z gap {gap * 1000:.0f} mm "
                "(heights differ; not a table/object label)"
            )
        else:
            lines.append(
                f"    split=normal — {len(rows)} faces, median-z gap {gap * 1000:.0f} mm "
                "(similar height, different orientation)"
            )
    for row in rows:
        flag = "top-down" if row["topdown"] else "side-drop"
        nz = row["abs_nz"]
        nz_text = f"{nz:.2f}" if nz == nz else "nan"
        lines.append(
            f"    face {row['index']} n={row['n']} |nz|={nz_text} "
            f"z={row['z_min']:.3f}..{row['z_max']:.3f} m {flag}"
        )
    z_ref = rows[0]["z_med"]
    if hypotheses:
        z_ref = float(hypotheses[0].xyz[2])
    short = bbox_short_m(detection, intrinsics=intrinsics, z_m=z_ref)
    if hypotheses and short > 0.0:
        width = float(hypotheses[0].width_m)
        if abs(width - short) / short <= 0.15:
            lines.append(
                f"    width_m={width:.4f} ≈ bbox short {short:.4f} m "
                "— grasp spans the ROI box, not an object thickness"
            )
        else:
            lines.append(
                f"    width_m={width:.4f} vs bbox short {short:.4f} m — opening is not the ROI box"
            )
    return lines


def render_stage_views(
    *,
    depth: list[list[int]],
    detection: Mapping[str, Any],
    region: Any,
    hypotheses: Sequence[Any],
    intrinsics: Mapping[str, float | int],
    layers: tuple[list[Any], list[list[int]], list[list[int]]] | None = None,
) -> tuple[RgbFrame, RgbFrame]:
    if layers is None:
        cloud, segment_groups, piece_groups = grasp_stage_layers(region)
    else:
        cloud, segment_groups, piece_groups = layers
    depth_scale = float(getattr(region, "depth_scale", 0.0) or 0.0) or None
    segments = render_roi_view(
        depth=depth,
        detection=detection,
        hypotheses=(),
        intrinsics=intrinsics,
        cloud=cloud,
        groups=segment_groups,
        depth_scale=depth_scale,
    )
    pieces = render_roi_view(
        depth=depth,
        detection=detection,
        hypotheses=hypotheses,
        intrinsics=intrinsics,
        cloud=cloud,
        groups=piece_groups,
        depth_scale=depth_scale,
    )
    return segments, pieces


def render_debug_set(
    *,
    color_rgb: bytearray,
    depth: list[list[int]],
    detection: Mapping[str, Any],
    region: Any,
    hypotheses: Sequence[Any],
    intrinsics: Mapping[str, float | int],
    layers: tuple[list[Any], list[list[int]], list[list[int]]] | None = None,
) -> dict[str, RgbFrame]:
    depth_scale = float(getattr(region, "depth_scale", 0.0) or 0.0) or None
    color_frame, depth_frame = render_preview(
        color_rgb=color_rgb,
        depth=depth,
        detection=detection,
        hypotheses=hypotheses,
        intrinsics=intrinsics,
        depth_scale=depth_scale,
    )
    segments, pieces = render_stage_views(
        depth=depth,
        detection=detection,
        region=region,
        hypotheses=hypotheses,
        intrinsics=intrinsics,
        layers=layers,
    )
    return {
        "color": color_frame,
        "depth": depth_frame,
        "segments": segments,
        "pieces": pieces,
    }


class GraspPreviewItem(NamedTuple):
    """One detection's plan plus the padded rank-1 pieces overlay. No files."""

    frame_name: str
    stamp_ns: int
    label: str
    det_id: str
    detection: Mapping[str, Any]
    hypotheses: tuple[Any, ...]
    elapsed_s: float
    removal: Any
    layers: tuple[list[Any], list[list[int]], list[list[int]]]
    pieces: RgbFrame
    intrinsics: Mapping[str, float | int]


def iter_preview_items(
    *,
    bag: Path,
    golden: Path,
    depth_scale: float,
    label: str = "",
    detection_id: str = "",
    table_remove: bool = True,
    voxel_m: float | None = None,
) -> Iterator[GraspPreviewItem]:
    """Run table-remove + propose_grasps and yield in-memory overlays."""

    scale = require_depth_scale(depth_scale)
    leaf = TABLE_VOXEL_M if voxel_m is None else voxel_m
    leaf = require_voxel_m(leaf)
    GEO.VOXEL_LEAF_M = leaf
    golden_paths = list_golden_paths(golden)
    jobs = load_jobs(golden_paths, detection_id=detection_id, label=label)
    stamps = tuple(target_ns for _path, _frame, target_ns, _dets in jobs)
    frames = read_aligned_frames(bag, stamps, need_color=False)
    for path, frame, target_ns, detections in jobs:
        depth, intrinsics, _color_rgb = frames[target_ns]
        image_size = frame.get("image_size")
        if isinstance(image_size, Mapping):
            golden_w = int(image_size.get("width", 0))
            golden_h = int(image_size.get("height", 0))
            if (golden_w, golden_h) != (intrinsics["width"], intrinsics["height"]):
                raise SystemExit(
                    "golden image_size "
                    f"{golden_w}x{golden_h} 와 CameraInfo "
                    f"{intrinsics['width']}x{intrinsics['height']} 가 다릅니다 ({path})"
                )
        fx = float(intrinsics["fx"])
        fy = float(intrinsics["fy"])
        cx = float(intrinsics["cx"])
        cy = float(intrinsics["cy"])
        image_width = int(intrinsics["width"])
        image_height = int(intrinsics["height"])
        frame_planes: list[SupportPlane] | None = None
        if table_remove:
            frame_planes = sequential_support_planes(
                depth,
                depth_scale=scale,
                fx=fx,
                fy=fy,
                cx=cx,
                cy=cy,
                voxel_m=leaf,
            )
        for detection in detections:
            work_depth = depth
            removal: TableRemoval | None = None
            if table_remove:
                removal = apply_table_removal(
                    depth,
                    detection,
                    depth_scale=scale,
                    fx=fx,
                    fy=fy,
                    cx=cx,
                    cy=cy,
                    image_width=image_width,
                    image_height=image_height,
                    planes=frame_planes,
                    voxel_m=leaf,
                )
            if removal is not None and removal.support is None:
                region = region_from_detection(
                    detection, depth=depth, intrinsics=intrinsics, depth_scale=scale
                )
                layers: tuple[list[Any], list[list[int]], list[list[int]]] = ([], [], [])
                hypotheses: list[Any] = []
                elapsed = 0.0
            else:
                if removal is not None:
                    work_depth = removal.depth
                region = region_from_detection(
                    detection, depth=work_depth, intrinsics=intrinsics, depth_scale=scale
                )
                layers = grasp_stage_layers(region)
                started = time.perf_counter()
                hypotheses = propose_grasps(region)
                elapsed = time.perf_counter() - started
            _segments, pieces = render_stage_views(
                depth=work_depth,
                detection=detection,
                region=region,
                hypotheses=hypotheses,
                intrinsics=intrinsics,
                layers=layers,
            )
            yield GraspPreviewItem(
                frame_name=path.name,
                stamp_ns=int(target_ns),
                label=str(detection.get("label", "")),
                det_id=str(detection.get("detection_id", "")),
                detection=detection,
                hypotheses=tuple(hypotheses),
                elapsed_s=elapsed,
                removal=removal,
                layers=layers,
                pieces=pieces,
                intrinsics=intrinsics,
            )


def pick_detections(
    frame: Mapping[str, Any], *, detection_id: str, label: str
) -> list[Mapping[str, Any]]:
    """골든 프레임에서 돌릴 검출. 노드 ``select_detection`` 과 같은 유일성."""

    raw = frame.get("detections")
    if not isinstance(raw, list) or not raw:
        raise SystemExit("golden 프레임에 detections 가 없습니다")
    items = [item for item in raw if isinstance(item, Mapping)]
    wanted_id = detection_id.strip()
    wanted_label = label.strip()
    if wanted_id:
        matches = [item for item in items if str(item.get("detection_id", "")) == wanted_id]
        if not matches:
            raise SystemExit(f"no detection with detection_id {wanted_id!r}")
        if len(matches) > 1:
            raise SystemExit(f"detection_id {wanted_id!r} is not unique")
        return matches
    if wanted_label:
        matches = [item for item in items if str(item.get("label", "")) == wanted_label]
        if not matches:
            raise SystemExit(f"no detection labelled {wanted_label!r}")
        if len(matches) > 1:
            raise SystemExit(
                f"{len(matches)} detections labelled {wanted_label!r}; "
                "narrow the request with --detection-id"
            )
        return matches
    return items


def require_depth_scale(value: float) -> float:
    if not math.isfinite(value) or value <= 0.0:
        raise SystemExit("depth_scale must be a positive finite number")
    return value


def require_voxel_m(value: float) -> float:
    if not math.isfinite(value) or value <= 0.0:
        raise SystemExit("voxel-m must be a positive finite number")
    return value


def region_from_detection(
    detection: Mapping[str, Any],
    *,
    depth: list[list[int]],
    intrinsics: Mapping[str, float | int],
    depth_scale: float,
) -> Any:
    image_width = int(intrinsics["width"])
    image_height = int(intrinsics["height"])
    if len(depth) != image_height or any(len(row) != image_width for row in depth):
        raise SystemExit("depth dimensions must match CameraInfo height and width")
    return GraspRegion(
        label=str(detection.get("label", "")),
        x=float(detection["x"]),
        y=float(detection["y"]),
        width=float(detection["width"]),
        height=float(detection["height"]),
        depth=depth,
        depth_scale=depth_scale,
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
        image_width=image_width,
        image_height=image_height,
    )


def format_hypothesis(index: int, item: Any) -> str:
    xyz = item.xyz
    xyzw = item.xyzw
    return (
        f"  {index} quality={item.quality:.4f} width_m={item.width_m:.4f} "
        f"xyz=({xyz[0]:.4f},{xyz[1]:.4f},{xyz[2]:.4f}) "
        f"xyzw=({xyzw[0]:.4f},{xyzw[1]:.4f},{xyzw[2]:.4f},{xyzw[3]:.4f})"
    )


def resolve_bag_uri(path: Path) -> tuple[str, str]:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        raise SystemExit(f"bag 경로가 없습니다: {resolved}")
    if resolved.is_file():
        if resolved.suffix != ".mcap":
            raise SystemExit(f"bag 파일이 mcap 이 아닙니다: {resolved}")
        bag_dir = resolved.parent
        if (bag_dir / "metadata.yaml").is_file():
            return str(bag_dir), "mcap"
        return str(resolved), "mcap"
    meta = resolved / "metadata.yaml"
    storage = "mcap"
    if meta.is_file():
        for line in meta.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("storage_identifier:"):
                storage = stripped.split(":", 1)[1].strip().strip("'\"") or storage
                break
    return str(resolved), storage


def _header_stamp_ns(message: Any) -> int:
    stamp = message.header.stamp
    return stamp_ns(stamp.sec, stamp.nanosec)


def _decode_aligned(
    depth_msg: Any, info_msg: Any, color_msg: Any | None
) -> tuple[list[list[int]], dict[str, float | int], bytearray | None]:
    depth = decode_uint16_depth(
        height=int(depth_msg.height),
        width=int(depth_msg.width),
        encoding=str(depth_msg.encoding),
        step=int(depth_msg.step),
        is_bigendian=depth_msg.is_bigendian,
        data=depth_msg.data,
    )
    intrinsics = intrinsics_from_k(
        list(info_msg.k), width=int(info_msg.width), height=int(info_msg.height)
    )
    color_rgb = None
    if color_msg is not None:
        color_rgb = decode_color_rgb(
            height=int(color_msg.height),
            width=int(color_msg.width),
            encoding=str(color_msg.encoding),
            step=int(color_msg.step),
            data=color_msg.data,
        )
    return depth, intrinsics, color_rgb


def read_aligned_frames(
    bag: Path, target_ns: Sequence[int], *, need_color: bool = False
) -> dict[int, tuple[list[list[int]], dict[str, float | int], bytearray | None]]:
    """Exact header.stamp match for every stamp. 한 번만 순회한다.

    rosbag2_py 는 여기서만 import.
    """

    wanted = set(int(stamp) for stamp in target_ns)
    if not wanted:
        raise SystemExit("golden stamp 가 없습니다")

    from rclpy.serialization import deserialize_message
    from rosbag2_py import ConverterOptions, SequentialReader, StorageOptions
    from rosidl_runtime_py.utilities import get_message

    uri, storage_id = resolve_bag_uri(bag)
    reader = SequentialReader()
    reader.open(
        StorageOptions(uri=uri, storage_id=storage_id),
        ConverterOptions(
            input_serialization_format="cdr",
            output_serialization_format="cdr",
        ),
    )
    type_map = {topic.name: topic.type for topic in reader.get_all_topics_and_types()}
    required = [ALIGNED_DEPTH_TOPIC, COLOR_CAMERA_INFO_TOPIC]
    if need_color:
        required.append(COLOR_IMAGE_TOPIC)
    missing = [name for name in required if name not in type_map]
    if missing:
        raise SystemExit(
            "bag 에 필요한 토픽이 없습니다: "
            + ", ".join(missing)
            + f" (있는 토픽 {len(type_map)}개)"
        )
    depth_type = get_message(type_map[ALIGNED_DEPTH_TOPIC])
    info_type = get_message(type_map[COLOR_CAMERA_INFO_TOPIC])
    color_type = get_message(type_map[COLOR_IMAGE_TOPIC]) if need_color else None
    depth_msgs: dict[int, Any] = {}
    info_msgs: dict[int, Any] = {}
    color_msgs: dict[int, Any] = {}
    depth_seen = 0
    info_seen = 0
    color_seen = 0

    def _complete(stamp: int) -> bool:
        if stamp not in depth_msgs or stamp not in info_msgs:
            return False
        return (not need_color) or stamp in color_msgs

    while reader.has_next():
        topic, data, _log_time = reader.read_next()
        if topic == ALIGNED_DEPTH_TOPIC:
            message = deserialize_message(data, depth_type)
            depth_seen += 1
            stamp = _header_stamp_ns(message)
            if stamp in wanted:
                depth_msgs[stamp] = message
        elif topic == COLOR_CAMERA_INFO_TOPIC:
            message = deserialize_message(data, info_type)
            info_seen += 1
            stamp = _header_stamp_ns(message)
            if stamp in wanted:
                info_msgs[stamp] = message
        elif need_color and topic == COLOR_IMAGE_TOPIC:
            message = deserialize_message(data, color_type)
            color_seen += 1
            stamp = _header_stamp_ns(message)
            if stamp in wanted:
                color_msgs[stamp] = message
        if wanted and all(_complete(stamp) for stamp in wanted):
            break

    missing_lines: list[str] = []
    for stamp in sorted(wanted):
        stamp_text = format_stamp_ns(stamp)
        if stamp not in depth_msgs:
            missing_lines.append(
                f"aligned depth header.stamp {stamp_text} 이 bag 에 없습니다 "
                f"(depth 메시지 {depth_seen}건). 가장 가까운 프레임으로 대체하지 않습니다"
            )
        if stamp not in info_msgs:
            missing_lines.append(
                f"color CameraInfo header.stamp {stamp_text} 이 bag 에 없습니다 "
                f"(camera_info 메시지 {info_seen}건). 최신 CameraInfo 로 대체하지 않습니다"
            )
        if need_color and stamp not in color_msgs:
            missing_lines.append(
                f"color image header.stamp {stamp_text} 이 bag 에 없습니다 "
                f"(color 메시지 {color_seen}건). 가장 가까운 프레임으로 대체하지 않습니다"
            )
    if missing_lines:
        raise SystemExit("\n".join(missing_lines))
    return {
        stamp: _decode_aligned(
            depth_msgs[stamp],
            info_msgs[stamp],
            color_msgs.get(stamp) if need_color else None,
        )
        for stamp in wanted
    }


def read_aligned_frame(
    bag: Path, target_ns: int, *, need_color: bool = False
) -> tuple[list[list[int]], dict[str, float | int], bytearray | None]:
    frames = read_aligned_frames(bag, (target_ns,), need_color=need_color)
    return frames[int(target_ns)]


def load_jobs(
    golden_paths: Sequence[Path], *, detection_id: str, label: str
) -> list[tuple[Path, dict[str, Any], int, list[Mapping[str, Any]]]]:
    if detection_id.strip() and len(golden_paths) > 1:
        raise SystemExit("--detection-id 는 골든 파일 하나와만 씁니다")
    jobs: list[tuple[Path, dict[str, Any], int, list[Mapping[str, Any]]]] = []
    for path in golden_paths:
        frame = load_golden_frame(path)
        try:
            target_ns = stamp_from_mapping(frame.get("stamp"))
        except ValueError as exc:
            raise SystemExit(f"golden stamp 가 없습니다 ({path}): {exc}") from exc
        try:
            detections = pick_detections(frame, detection_id=detection_id, label=label)
        except SystemExit as exc:
            raise SystemExit(f"{path.name}: {exc}") from exc
        jobs.append((path, frame, target_ns, detections))
    return jobs


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bag",
        type=Path,
        required=True,
        help="rosbag2 디렉터리 또는 mcap. 저장소에 없음 — 마스터 PC 경로",
    )
    parser.add_argument(
        "--golden",
        type=Path,
        required=True,
        help="골든 Detection JSON 한 파일, 또는 replay_*.json 이 있는 디렉터리",
    )
    parser.add_argument(
        "--depth-scale",
        type=float,
        required=True,
        help="uint16 depth × 이 값 = metres. CameraInfo 에 없음. 추측하지 않음",
    )
    parser.add_argument(
        "--label",
        default="",
        help="한 라벨. 디렉터리면 각 프레임에서 그 라벨. 같은 라벨이 둘이면 --detection-id",
    )
    parser.add_argument(
        "--detection-id",
        default="",
        help="골든 detection_id 하나. 골든 파일이 둘 이상이면 쓰지 않음",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="호환용. PNG 를 쓰지 않는다. 미리보기는 메모리에만 만든다",
    )
    parser.add_argument(
        "--no-table-remove",
        action="store_true",
        help="하네스 책상 제거를 끄고 bbox ROI 를 그대로 propose_grasps 에 넣는다",
    )
    parser.add_argument(
        "--voxel-m",
        type=float,
        default=TABLE_VOXEL_M,
        help="하네스·propose_grasps 복셀 리프(m). geometry.py 파일은 안 바꿈. 기본 0.005",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    voxel_m = require_voxel_m(args.voxel_m)
    print(f"bag: {args.bag}")
    print(f"golden: {args.golden}")
    print(f"depth_scale={require_depth_scale(args.depth_scale)}")
    print(f"voxel_m={voxel_m} (harness process only; geometry.py file unchanged)")
    print(
        "table_remove="
        + (
            "off (--no-table-remove)"
            if args.no_table_remove
            else "on (table_remove.py, not geometry.py)"
        )
    )
    last_frame = None
    for item in iter_preview_items(
        bag=args.bag,
        golden=args.golden,
        depth_scale=args.depth_scale,
        label=args.label,
        detection_id=args.detection_id,
        table_remove=not args.no_table_remove,
        voxel_m=args.voxel_m,
    ):
        if item.frame_name != last_frame:
            print(
                f"frame {item.frame_name} stamp={format_stamp_ns(item.stamp_ns)} (exact header.stamp)"
            )
            print(
                f"  depth: {item.intrinsics['width']}x{item.intrinsics['height']} "
                f"fx={float(item.intrinsics['fx']):.3f} fy={float(item.intrinsics['fy']):.3f}"
            )
            last_frame = item.frame_name
        detection = item.detection
        print(
            f"  detection {item.label} {item.det_id} "
            f"bbox=({detection['x']:.4f},{detection['y']:.4f},"
            f"{detection['width']:.4f},{detection['height']:.4f}) "
            f"hypotheses={len(item.hypotheses)} in {item.elapsed_s:.3f}s"
        )
        if item.removal is not None:
            for line in format_table_report(item.removal):
                print(line)
        for line in format_split_report(
            item.layers[0],
            item.layers[1],
            item.layers[2],
            detection=detection,
            intrinsics=item.intrinsics,
            hypotheses=item.hypotheses,
        ):
            print(line)
        for index, hyp in enumerate(item.hypotheses, start=1):
            print(format_hypothesis(index, hyp))
        if not item.hypotheses:
            print("    (empty list — no fabricated pose)")
        print(
            f"    preview pieces={item.pieces.width}x{item.pieces.height} in memory (not written)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
