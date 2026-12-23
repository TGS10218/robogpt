"""Camera-optical pose → robot base via Doosan TCP and the hand-eye YAML.

What this converts
    From: ``camera_color_optical_frame`` (metres, quaternion ``x,y,z,w``).
    Through: Doosan TCP — YAML ``gripper``, ``get_current_posx``.
    To: ``base_link`` (metres, quaternion ``x,y,z,w``).

    ``p_base = T_base←tcp · T_tcp←camera · p_cam``

    ``T_tcp←camera`` is ``config/calibration/handeye_gripper2camera.yaml``
    (``frames: gripper->camera``, millimetres). ``T_base←tcp`` is the six
    numbers ``get_current_posx`` returns (mm, ZYZ degrees). This module does
    not read ``/tf`` and does not open the controller; the caller passes the
    posx tuple.

Why it exists
    The live P&P worker composes TCP × YAML here. ``/tf`` is not this path.
    YAML ``gripper`` is TCP and ``/tf`` ``tool0`` is the flange — composing
    this on top of a TF lookup applies the tool offset twice (queue 53).

When posx must be taken
    ``get_current_posx`` is the TCP *now*. ``PosxHistory.nearest`` picks the
    sample whose ``observed_at`` is closest to the grasp ``header.stamp``
    (same ROS-time axis as ``Image.header.stamp``). A gap above
    ``CAPTURE_POSX_WINDOW_S`` is refused. ``FrozenPosx`` then holds that
    six-tuple for later stages of the same stamp. Remaking camera→base with
    execute-time posx after the arm has moved is the wrong multiply.
"""

from __future__ import annotations

import math
import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

CAMERA_FRAME = "camera_color_optical_frame"
TCP_FRAME = "tcp"
BASE_FRAME = "base_link"
YAML_FRAMES = "gripper->camera"
YAML_MOUNT = "eye-in-hand"

MM_TO_M = 0.001
_ORTHO_TOLERANCE = 1e-4
_DET_TOLERANCE = 1e-3
_UNIT_TOLERANCE = 0.05

_ROW = re.compile(r"^-\s*\[([^\]]+)\]\s*$")
Rot3 = tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]


@dataclass(frozen=True, slots=True)
class Rigid:
    """``child`` expressed in ``parent``: ``p_parent = R p_child + t`` (metres)."""

    parent_frame: str
    child_frame: str
    rotation: Rot3
    translation_m: tuple[float, float, float]


def camera_pose_to_base(
    position_m: tuple[float, float, float],
    orientation_xyzw: tuple[float, float, float, float],
    *,
    tcp_posx: Sequence[float],
    gripper_from_camera: Rigid,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    """Camera-optical pose in, ``base_link`` pose out.

    ``tcp_posx`` is ``get_current_posx``: ``[x_mm, y_mm, z_mm, rz1, ry, rz2]``.
    """

    _require_finite("camera position", position_m)
    q_cam = _unit_xyzw("camera orientation", orientation_xyzw)
    if gripper_from_camera.parent_frame != TCP_FRAME:
        raise ValueError(
            f"hand-eye parent is {gripper_from_camera.parent_frame!r}, not {TCP_FRAME}"
        )
    if gripper_from_camera.child_frame != CAMERA_FRAME:
        raise ValueError(
            f"hand-eye child is {gripper_from_camera.child_frame!r}, not {CAMERA_FRAME}"
        )
    base_from_tcp = rigid_from_posx(tcp_posx)
    base_from_camera = compose(base_from_tcp, gripper_from_camera)
    position_base = _plus(
        _matvec(base_from_camera.rotation, position_m),
        base_from_camera.translation_m,
    )
    q_base_from_cam = _matrix_to_xyzw(base_from_camera.rotation)
    return position_base, _multiply(q_base_from_cam, q_cam)


def tcp_orientation_xyzw(
    tcp_posx: Sequence[float],
) -> tuple[float, float, float, float]:
    """TCP attitude as ``(x, y, z, w)``. Same ZYZ as ``get_current_posx``."""

    return _matrix_to_xyzw(rigid_from_posx(tcp_posx).rotation)


class FrozenPosx:
    """TCP six-tuple frozen per observation stamp.

    The first call for a stamp stores ``live``. Later calls return that
    snapshot even if the arm has moved. ``live`` must already be the TCP
    whose ``observed_at`` matches the observation (``PosxHistory.nearest``).
    Camera→base must not freeze execute-time posx under the capture stamp.
    """

    def __init__(self) -> None:
        self._held: dict[tuple[int, int], tuple[float, float, float, float, float, float]] = {}

    def get(
        self, stamp_sec: int, stamp_nanosec: int
    ) -> tuple[float, float, float, float, float, float] | None:
        """Held six-tuple, or None. Does not look at live posx."""

        if stamp_sec == 0 and stamp_nanosec == 0:
            return None
        return self._held.get((int(stamp_sec), int(stamp_nanosec)))

    def for_stamp(
        self,
        stamp_sec: int,
        stamp_nanosec: int,
        live: Sequence[float] | None,
    ) -> tuple[float, float, float, float, float, float]:
        if stamp_sec == 0 and stamp_nanosec == 0:
            raise ValueError("stamp (0, 0) is not an observation")
        key = (int(stamp_sec), int(stamp_nanosec))
        held = self._held.get(key)
        if held is not None:
            return held
        if live is None:
            raise ValueError("no TCP posx to freeze for this stamp")
        values = tuple(float(item) for item in live)
        if len(values) != 6:
            raise ValueError(f"posx must be six numbers, got {len(values)}")
        if not all(math.isfinite(item) for item in values):
            raise ValueError("posx carries a non-finite value")
        frozen = (
            values[0],
            values[1],
            values[2],
            values[3],
            values[4],
            values[5],
        )
        self._held[key] = frozen
        return frozen


CAPTURE_POSX_WINDOW_S = 1.0
"""How far ``observed_at`` may sit from the grasp stamp.

Matching tolerance, not buffer lifetime. History keeps 90 samples (~9 s at
the 10 Hz snapshot timer) so a click-window stamp still finds its own TCP.
A gap above this window is fail-closed. Snapshots without a time are not
stored. Camera→base stays posx×YAML; this only picks *which* posx.
"""


class PosxHistory:
    """Stamped TCP samples. Unstamped snapshots never enter the buffer."""

    def __init__(self, size: int = 90) -> None:
        if size < 1:
            raise ValueError("size must be a positive number of samples")
        self._size = size
        self._samples: OrderedDict[
            tuple[int, int], tuple[float, float, float, float, float, float]
        ] = OrderedDict()

    def put(
        self,
        observed_at: tuple[int, int],
        posx: Sequence[float],
    ) -> None:
        sec, nanosec = int(observed_at[0]), int(observed_at[1])
        if sec == 0 and nanosec == 0:
            return
        values = tuple(float(item) for item in posx)
        if len(values) != 6 or not all(math.isfinite(item) for item in values):
            return
        key = (sec, nanosec)
        self._samples[key] = (
            values[0],
            values[1],
            values[2],
            values[3],
            values[4],
            values[5],
        )
        self._samples.move_to_end(key)
        while len(self._samples) > self._size:
            self._samples.popitem(last=False)

    def nearest(
        self,
        stamp_sec: int,
        stamp_nanosec: int,
        *,
        window_s: float = CAPTURE_POSX_WINDOW_S,
    ) -> tuple[float, float, float, float, float, float]:
        if stamp_sec == 0 and stamp_nanosec == 0:
            raise ValueError("stamp (0, 0) is not an observation")
        if not math.isfinite(window_s) or window_s <= 0.0:
            raise ValueError("window_s must be a positive finite number")
        target = int(stamp_sec) * 1_000_000_000 + int(stamp_nanosec)
        limit = int(window_s * 1_000_000_000)
        best: tuple[float, float, float, float, float, float] | None = None
        best_age = limit + 1
        for (sec, nanosec), posx in self._samples.items():
            age = abs((sec * 1_000_000_000 + nanosec) - target)
            if age < best_age:
                best_age = age
                best = posx
        if best is None or best_age > limit:
            raise ValueError(
                f"no stamped TCP snapshot within {window_s:g} s of {stamp_sec}.{stamp_nanosec:09d}"
            )
        return best


def freeze_capture_posx(
    frozen: FrozenPosx,
    history: PosxHistory,
    stamp_sec: int,
    stamp_nanosec: int,
    *,
    window_s: float = CAPTURE_POSX_WINDOW_S,
) -> tuple[float, float, float, float, float, float]:
    """Reuse a held TCP, else ``history.nearest``. Never binds live posx."""

    held = frozen.get(stamp_sec, stamp_nanosec)
    if held is not None:
        return held
    nearest = history.nearest(stamp_sec, stamp_nanosec, window_s=window_s)
    return frozen.for_stamp(stamp_sec, stamp_nanosec, nearest)


def rigid_from_posx(posx: Sequence[float]) -> Rigid:
    """``T_base←tcp`` from a Doosan ``posx`` six-tuple."""

    values = tuple(float(item) for item in posx)
    if len(values) != 6:
        raise ValueError(f"posx must be six numbers, got {len(values)}")
    if not all(math.isfinite(item) for item in values):
        raise ValueError("posx carries a non-finite value")
    rotation = _zyz_matrix(values[3], values[4], values[5])
    translation_m = (values[0] * MM_TO_M, values[1] * MM_TO_M, values[2] * MM_TO_M)
    return Rigid(
        parent_frame=BASE_FRAME,
        child_frame=TCP_FRAME,
        rotation=rotation,
        translation_m=translation_m,
    )


def load_gripper_from_camera(path: Path) -> Rigid:
    """Read YAML ``T_tcp←camera``. Metres. Does not guess units or frames."""

    text = path.read_text(encoding="utf-8")
    frames = _scalar(text, "frames")
    mount = _scalar(text, "mount")
    units = _scalar(text, "translation")
    if frames != YAML_FRAMES:
        raise ValueError(f"hand-eye frames are {frames!r}; this path is {YAML_FRAMES}")
    if mount != YAML_MOUNT:
        raise ValueError(f"hand-eye mount is {mount!r}; this path is {YAML_MOUNT}")
    if units not in {"millimeter", "meter"}:
        raise ValueError(f"hand-eye translation units are {units!r}")
    matrix = _matrix_4x4(text)
    rotation = (matrix[0][:3], matrix[1][:3], matrix[2][:3])
    _require_rotation(rotation)
    raw_t = (matrix[0][3], matrix[1][3], matrix[2][3])
    scale = MM_TO_M if units == "millimeter" else 1.0
    translation_m = (raw_t[0] * scale, raw_t[1] * scale, raw_t[2] * scale)
    return Rigid(
        parent_frame=TCP_FRAME,
        child_frame=CAMERA_FRAME,
        rotation=rotation,
        translation_m=translation_m,
    )


def compose(parent: Rigid, child: Rigid) -> Rigid:
    """``T_a←c = T_a←b · T_b←c``. Frames must meet at ``b``."""

    if parent.child_frame != child.parent_frame:
        raise ValueError(
            f"cannot compose {parent.parent_frame}←{parent.child_frame} with "
            f"{child.parent_frame}←{child.child_frame}"
        )
    rotation = _matmul(parent.rotation, child.rotation)
    translation_m = _plus(_matvec(parent.rotation, child.translation_m), parent.translation_m)
    return Rigid(
        parent_frame=parent.parent_frame,
        child_frame=child.child_frame,
        rotation=rotation,
        translation_m=translation_m,
    )


def _zyz_matrix(alpha_deg: float, beta_deg: float, gamma_deg: float) -> Rot3:
    """``R = Rz(α) Ry(β) Rz(γ)``. Same reconstruction ``tests/test_move_line.py`` pins."""

    a, b, c = (math.radians(float(angle)) for angle in (alpha_deg, beta_deg, gamma_deg))
    ca, sa = math.cos(a), math.sin(a)
    cb, sb = math.cos(b), math.sin(b)
    cg, sg = math.cos(c), math.sin(c)
    return (
        (ca * cb * cg - sa * sg, -ca * cb * sg - sa * cg, ca * sb),
        (sa * cb * cg + ca * sg, -sa * cb * sg + ca * cg, sa * sb),
        (-sb * cg, sb * sg, cb),
    )


def _require_rotation(rotation: Rot3) -> None:
    identity = _matmul(rotation, _transpose(rotation))
    for i in range(3):
        for j in range(3):
            expected = 1.0 if i == j else 0.0
            if abs(identity[i][j] - expected) > _ORTHO_TOLERANCE:
                raise ValueError("hand-eye rotation block is not orthogonal")
    det = _det3(rotation)
    if abs(det - 1.0) > _DET_TOLERANCE:
        raise ValueError(f"hand-eye det(R) = {det:.6f} (must be 1)")


def _matrix_4x4(text: str) -> tuple[tuple[float, float, float, float], ...]:
    rows: list[tuple[float, float, float, float]] = []
    in_matrix = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("matrix_4x4:"):
            in_matrix = True
            continue
        if not in_matrix:
            continue
        match = _ROW.match(stripped)
        if match is None:
            if stripped.startswith("#") or stripped == "":
                continue
            break
        cells = tuple(float(part.strip()) for part in match.group(1).split(","))
        if len(cells) != 4:
            raise ValueError(f"hand-eye matrix row is not 4-wide: {stripped}")
        rows.append(cells)
        if len(rows) == 4:
            break
    if len(rows) != 4:
        raise ValueError("hand-eye YAML is missing a 4x4 matrix")
    if rows[3] != (0.0, 0.0, 0.0, 1.0):
        bottom = rows[3]
        if not all(abs(bottom[i] - (0.0, 0.0, 0.0, 1.0)[i]) < 1e-6 for i in range(4)):
            raise ValueError("hand-eye last row is not [0, 0, 0, 1]")
    return tuple(rows)


def _scalar(text: str, key: str) -> str:
    prefix = f"{key}:"
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith(prefix):
            value = stripped.split(":", 1)[1].strip()
            if value:
                return value
    raise ValueError(f"hand-eye YAML has no {key}")


def _unit_xyzw(
    name: str, xyzw: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    _require_finite(name, xyzw)
    norm = math.sqrt(sum(value * value for value in xyzw))
    if abs(norm - 1.0) > _UNIT_TOLERANCE:
        raise ValueError(f"{name} is not a unit quaternion (norm {norm:.4f})")
    return (xyzw[0] / norm, xyzw[1] / norm, xyzw[2] / norm, xyzw[3] / norm)


def _require_finite(name: str, values: Sequence[float]) -> None:
    if not all(math.isfinite(float(value)) for value in values):
        raise ValueError(f"{name} carries a non-finite value")


def _matmul(left: Rot3, right: Rot3) -> Rot3:
    return tuple(
        tuple(sum(left[i][k] * right[k][j] for k in range(3)) for j in range(3)) for i in range(3)
    )


def _matvec(
    rotation: tuple[tuple[float, float, float], ...], point: tuple[float, float, float]
) -> tuple[float, float, float]:
    return tuple(sum(rotation[i][j] * point[j] for j in range(3)) for i in range(3))


def _plus(
    left: tuple[float, float, float], right: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (left[0] + right[0], left[1] + right[1], left[2] + right[2])


def _transpose(matrix: Rot3) -> Rot3:
    return tuple(tuple(matrix[j][i] for j in range(3)) for i in range(3))


def _det3(m: tuple[tuple[float, float, float], ...]) -> float:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def _multiply(
    left: tuple[float, float, float, float], right: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    x, y, z, w = (
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
        lw * rw - lx * rx - ly * ry - lz * rz,
    )
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise ValueError("composed orientation is the zero quaternion")
    return (x / norm, y / norm, z / norm, w / norm)


def _matrix_to_xyzw(rotation: Rot3) -> tuple[float, float, float, float]:
    r00, r01, r02 = rotation[0]
    r10, r11, r12 = rotation[1]
    r20, r21, r22 = rotation[2]
    trace = r00 + r11 + r22
    if trace > 0.0:
        s = 0.5 / math.sqrt(trace + 1.0)
        w = 0.25 / s
        x = (r21 - r12) * s
        y = (r02 - r20) * s
        z = (r10 - r01) * s
    elif r00 > r11 and r00 > r22:
        s = 2.0 * math.sqrt(max(0.0, 1.0 + r00 - r11 - r22))
        w = (r21 - r12) / s
        x = 0.25 * s
        y = (r01 + r10) / s
        z = (r02 + r20) / s
    elif r11 > r22:
        s = 2.0 * math.sqrt(max(0.0, 1.0 + r11 - r00 - r22))
        w = (r02 - r20) / s
        x = (r01 + r10) / s
        y = 0.25 * s
        z = (r12 + r21) / s
    else:
        s = 2.0 * math.sqrt(max(0.0, 1.0 + r22 - r00 - r11))
        w = (r10 - r01) / s
        x = (r02 + r20) / s
        y = (r12 + r21) / s
        z = 0.25 * s
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise ValueError("rotation matrix converted to the zero quaternion")
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    if w < 0.0:
        return (-x, -y, -z, -w)
    return (x, y, z, w)
