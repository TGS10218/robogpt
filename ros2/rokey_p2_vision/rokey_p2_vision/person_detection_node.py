"""Person detection node with upper torso depth sampling and 3D base transformation.

Key characteristics:
1. Target: Human upper torso (chest, shoulders, head) observed in front of robot bench.
2. Horizontal Center Lock: Gate tracking person during joint 5 scanning.
   |u_center - cx| / width < 0.10
   0.15 * height < v_center < 0.85 * height
   Accepts bottom-truncated bounding boxes (y_max >= height - 5).
3. Upper Torso Depth Sampling:
   Avoids zero-depth / reflections on hair and jawline by targeting chest:
   u_sample = (x_min + x_max) / 2
   v_sample = y_min + 0.55 * (y_max - y_min)
   Samples median positive depth in 11x11 patch (valid range 0.4m ~ 3.5m).
4. 3D Deprojection & Base Transform:
   Camera frame: Xc = (u - cx)*Z / fx, Yc = (v - cy)*Z / fy, Zc = Z
   Base frame: T_base2cam = T_base2gripper @ T_gripper2cam
   Uses Doosan ZYZ Euler angles for robot TCP.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import median
from typing import Any

# Default 4x4 hand-eye matrix from Phase 1.5 calibration (gripper -> camera)
# Translation unit: millimeter (must be divided by 1000 for meters).
DEFAULT_HANDEYE_MATRIX: list[list[float]] = [
    [-0.999902522, 0.011656584, 0.007685725, 32.429811751],
    [-0.011566935, -0.999865728, 0.011607423, 77.169499275],
    [0.007819996, 0.011517391, 0.999903094, -212.829098763],
    [0.000000000, 0.000000000, 0.000000000, 1.000000000],
]


# ============================================================================
# Pure geometry & mathematical transformation utilities (ROS-independent)
# ============================================================================


def normalize_bbox(bbox: Mapping[str, float]) -> tuple[float, float, float, float]:
    """Extract (x_min, y_min, x_max, y_max) from bbox mapping.

    Supports both:
    - {'x_min': ..., 'y_min': ..., 'x_max': ..., 'y_max': ...}
    - {'x': ..., 'y': ..., 'width': ..., 'height': ...}
    """
    if "x_min" in bbox and "y_min" in bbox and "x_max" in bbox and "y_max" in bbox:
        return (
            float(bbox["x_min"]),
            float(bbox["y_min"]),
            float(bbox["x_max"]),
            float(bbox["y_max"]),
        )
    if "x" in bbox and "y" in bbox and "width" in bbox and "height" in bbox:
        x = float(bbox["x"])
        y = float(bbox["y"])
        w = float(bbox["width"])
        h = float(bbox["height"])
        return (x, y, x + w, y + h)
    raise ValueError(f"Unrecognized bbox format: {bbox}")


def is_torso_center_locked(
    bbox: Mapping[str, float],
    frame_width: int,
    frame_height: int,
    cx: float | None = None,
    *,
    horizontal_tolerance_ratio: float = 0.10,
    vertical_min_ratio: float = 0.15,
    vertical_max_ratio: float = 0.85,
) -> bool:
    """Evaluate whether the person's upper torso is locked in the horizontal center.

    Conditions:
    1. Horizontal Center Lock: |u_center - cx| / width < 0.10
    2. Vertical Valid FOV: 0.15 * height < v_center < 0.85 * height
    3. Bottom truncation (y_max >= height - 5) is accepted as normal upper-torso detection.
    """
    if frame_width <= 0 or frame_height <= 0:
        return False

    x_min, y_min, x_max, y_max = normalize_bbox(bbox)
    if x_max <= x_min or y_max <= y_min:
        return False

    if cx is None:
        cx = frame_width / 2.0

    u_center = (x_min + x_max) / 2.0
    v_center = (y_min + y_max) / 2.0

    # Horizontal center alignment gate
    h_diff = abs(u_center - cx)
    if (h_diff / float(frame_width)) >= horizontal_tolerance_ratio:
        return False

    # Vertical FOV bound gate
    if not (vertical_min_ratio * frame_height < v_center < vertical_max_ratio * frame_height):
        return False

    return True


def get_upper_torso_sample_coords(bbox: Mapping[str, float]) -> tuple[float, float]:
    """Calculate the representative sampling pixel (u, v) on the upper torso (chest).

    u_sample = (x_min + x_max) / 2
    v_sample = y_min + 0.55 * (y_max - y_min)
    """
    x_min, y_min, x_max, y_max = normalize_bbox(bbox)
    u_sample = (x_min + x_max) / 2.0
    v_sample = y_min + 0.55 * (y_max - y_min)
    return (u_sample, v_sample)


def sample_upper_torso_depth(
    depth: Any,
    bbox: Mapping[str, float],
    *,
    depth_scale: float = 0.001,
    patch_size: int = 11,
    min_valid_m: float = 0.4,
    max_valid_m: float = 3.5,
) -> float | None:
    """Sample the median depth (in metres) from an N x N patch on the upper torso.

    Excludes 0 (invalid / missing IR depth), negative values, and non-finite numbers.
    Returns None if no valid samples exist or if the median falls outside [min_valid_m, max_valid_m].
    """
    u_sample, v_sample = get_upper_torso_sample_coords(bbox)
    u_int = int(round(u_sample))
    v_int = int(round(v_sample))

    half = patch_size // 2

    # Determine frame dimensions from nested sequence or numpy array
    if hasattr(depth, "shape"):
        h, w = int(depth.shape[0]), int(depth.shape[1])
    else:
        h = len(depth)
        w = len(depth[0]) if h > 0 else 0

    if h == 0 or w == 0:
        return None

    top = max(0, v_int - half)
    bottom = min(h, v_int + half + 1)
    left = max(0, u_int - half)
    right = min(w, u_int + half + 1)

    if top >= bottom or left >= right:
        return None

    valid_samples: list[float] = []

    # Array path (if numpy ndarray)
    if hasattr(depth, "__array__"):
        try:
            import numpy as np

            roi = np.asarray(depth)[top:bottom, left:right]
            finite_mask = np.isfinite(roi)
            positive_mask = roi > 0
            valid = roi[finite_mask & positive_mask]
            if valid.size == 0:
                return None
            z_median_raw = float(np.median(valid))
            z_m = z_median_raw * depth_scale
            if min_valid_m <= z_m <= max_valid_m:
                return z_m
            return None
        except Exception:
            pass

    # Generic sequence fallback
    for row_idx in range(top, bottom):
        row = depth[row_idx]
        for col_idx in range(left, right):
            val = row[col_idx]
            try:
                fval = float(val)
                if math.isfinite(fval) and fval > 0.0:
                    valid_samples.append(fval)
            except (TypeError, ValueError):
                continue

    if not valid_samples:
        return None

    z_median_raw = median(valid_samples)
    z_m = z_median_raw * depth_scale

    if min_valid_m <= z_m <= max_valid_m:
        return z_m
    return None


def deproject_pixel_to_camera(
    u: float,
    v: float,
    z: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
) -> tuple[float, float, float]:
    """Deproject 2D pixel (u, v) and depth z (in metres) into camera frame (Xc, Yc, Zc)."""
    if fx <= 0.0 or fy <= 0.0:
        raise ValueError(f"Focal lengths fx, fy must be positive (got {fx}, {fy})")
    xc = (u - cx) * z / fx
    yc = (v - cy) * z / fy
    zc = z
    return (xc, yc, zc)


def zyz_euler_to_rotation_matrix(
    rx_deg: float,
    ry_deg: float,
    rz_deg: float,
) -> list[list[float]]:
    """Convert Doosan ZYZ Euler angles (in degrees) to 3x3 rotation matrix.

    R = Rz(rx) @ Ry(ry) @ Rz(rz)
    Uses pure standard library math for zero external dependency in CI.
    """
    a = math.radians(rx_deg)
    b = math.radians(ry_deg)
    c = math.radians(rz_deg)

    ca = math.cos(a)
    sa = math.sin(a)
    cb = math.cos(b)
    sb = math.sin(b)
    cc = math.cos(c)
    sc = math.sin(c)

    return [
        [
            ca * cb * cc - sa * sc,
            -ca * cb * sc - sa * cc,
            ca * sb,
        ],
        [
            sa * cb * cc + ca * sc,
            -sa * cb * sc + ca * cc,
            sa * sb,
        ],
        [
            -sb * cc,
            sb * sc,
            cb,
        ],
    ]


def mat4_multiply(
    a: Sequence[Sequence[float]],
    b: Sequence[Sequence[float]],
) -> list[list[float]]:
    """Multiply two 4x4 homogeneous transformation matrices."""
    res = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            res[i][j] = sum(a[i][k] * b[k][j] for k in range(4))
    return res


def transform_point_4x4(
    matrix_4x4: Sequence[Sequence[float]],
    point_3d: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Apply 4x4 homogeneous matrix to a 3D point [x, y, z]."""
    x, y, z = point_3d
    v = [x, y, z, 1.0]
    res = [sum(matrix_4x4[i][k] * v[k] for k in range(4)) for i in range(3)]
    w = sum(matrix_4x4[3][k] * v[k] for k in range(4))
    if abs(w - 1.0) > 1e-6 and w != 0:
        return (res[0] / w, res[1] / w, res[2] / w)
    return (res[0], res[1], res[2])


def camera_to_base_point(
    point_cam_m: tuple[float, float, float],
    tcp_mm_deg: Sequence[float],
    handeye_matrix_4x4: Sequence[Sequence[float]] | None = None,
    *,
    handeye_units: str = "millimeter",
) -> tuple[float, float, float]:
    """Transform a 3D point from camera frame to robot base frame in metres.

    tcp_mm_deg: [x_mm, y_mm, z_mm, rx_deg, ry_deg, rz_deg] (Doosan posx format).
    handeye_matrix_4x4: 4x4 transform (gripper -> camera).
    handeye_units: "millimeter" or "meter".
    """
    if len(tcp_mm_deg) < 6:
        raise ValueError(f"tcp_mm_deg must have 6 elements, got {len(tcp_mm_deg)}")

    x_mm, y_mm, z_mm, rx, ry, rz = (float(v) for v in tcp_mm_deg[:6])

    # 1. Base to Gripper (TCP) transformation matrix in metres
    t_base_m = [x_mm / 1000.0, y_mm / 1000.0, z_mm / 1000.0]
    r_base = zyz_euler_to_rotation_matrix(rx, ry, rz)
    t_base2gripper = [
        [r_base[0][0], r_base[0][1], r_base[0][2], t_base_m[0]],
        [r_base[1][0], r_base[1][1], r_base[1][2], t_base_m[1]],
        [r_base[2][0], r_base[2][1], r_base[2][2], t_base_m[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]

    # 2. Gripper to Camera transformation matrix in metres
    he_raw = handeye_matrix_4x4 if handeye_matrix_4x4 is not None else DEFAULT_HANDEYE_MATRIX
    scale = 0.001 if handeye_units == "millimeter" else 1.0

    t_gripper2cam = [
        [
            float(he_raw[0][0]),
            float(he_raw[0][1]),
            float(he_raw[0][2]),
            float(he_raw[0][3]) * scale,
        ],
        [
            float(he_raw[1][0]),
            float(he_raw[1][1]),
            float(he_raw[1][2]),
            float(he_raw[1][3]) * scale,
        ],
        [
            float(he_raw[2][0]),
            float(he_raw[2][1]),
            float(he_raw[2][2]),
            float(he_raw[2][3]) * scale,
        ],
        [0.0, 0.0, 0.0, 1.0],
    ]

    # 3. Chain: T_base2cam = T_base2gripper @ T_gripper2cam
    t_base2cam = mat4_multiply(t_base2gripper, t_gripper2cam)

    # 4. Transform camera point to base frame
    return transform_point_4x4(t_base2cam, point_cam_m)


def load_handeye_matrix_from_yaml(path: str | Path) -> tuple[list[list[float]], str]:
    """Load the 4x4 matrix and units from handeye YAML file without requiring PyYAML."""
    filepath = Path(path)
    if not filepath.is_file():
        raise FileNotFoundError(f"Handeye file not found: {filepath}")

    content = filepath.read_text(encoding="utf-8")
    units = "millimeter"
    matrix: list[list[float]] = []

    in_matrix = False
    for line in content.splitlines():
        line_strip = line.strip()
        if "translation:" in line_strip:
            parts = line_strip.split(":", 1)
            val = parts[1].strip()
            if "meter" in val and "millimeter" not in val:
                units = "meter"
            elif "millimeter" in val:
                units = "millimeter"
        elif "matrix_4x4:" in line_strip:
            in_matrix = True
            continue
        elif in_matrix:
            if line_strip.startswith("- ["):
                # Clean outer '- [' and trailing ']'
                raw = line_strip[3:].rstrip("]").strip()
                tokens = [t.strip() for t in raw.split(",") if t.strip()]
                row = [float(token) for token in tokens]
                if len(row) == 4:
                    matrix.append(row)
                if len(matrix) == 4:
                    in_matrix = False
            elif not line_strip or line_strip.startswith("#"):
                continue
            else:
                in_matrix = False

    if len(matrix) != 4:
        raise ValueError(f"Could not parse 4x4 matrix from {filepath} (got {len(matrix)} rows)")

    return matrix, units


# ============================================================================
# ROS 2 Node Implementation
# ============================================================================

try:
    import rclpy
    from geometry_msgs.msg import PointStamped
    from rclpy.node import Node
    from rclpy.qos import (
        QoSDurabilityPolicy,
        QoSHistoryPolicy,
        QoSProfile,
        QoSReliabilityPolicy,
    )
    from rokey_p2_interfaces.msg import RobotSnapshot
    from sensor_msgs.msg import CameraInfo, Image

    HAVE_ROS = True
except ImportError:
    HAVE_ROS = False
    Node = object  # type: ignore[misc,assignment]


def sensor_qos() -> Any:
    """Standard sensor QoS profile: BEST_EFFORT, keep_last 1, VOLATILE."""
    if not HAVE_ROS:
        return None
    return QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=1,
        durability=QoSDurabilityPolicy.VOLATILE,
    )


class PersonDetectionNode(Node):
    """ROS 2 Node for detecting human upper-torso and publishing 3D base-link position."""

    def __init__(self) -> None:
        if not HAVE_ROS:
            raise RuntimeError("ROS 2 (rclpy) is not available in the current environment")

        super().__init__("person_detection_node")

        self.declare_parameter("camera_topic", "/camera/camera/color/image_raw")
        self.declare_parameter(
            "aligned_depth_topic", "/camera/camera/aligned_depth_to_color/image_raw"
        )
        self.declare_parameter("camera_info_topic", "/camera/camera/color/camera_info")
        self.declare_parameter("snapshot_topic", "/rokey/robot/snapshot")
        self.declare_parameter("person_pose_topic", "/rokey/vision/person_pose")
        self.declare_parameter("model_path", "yolov8n.pt")
        self.declare_parameter("min_confidence", 0.5)
        self.declare_parameter("depth_scale", 0.001)
        self.declare_parameter(
            "handeye_config_path", "config/calibration/handeye_gripper2camera.yaml"
        )

        self._depth_scale = float(self.get_parameter("depth_scale").value)
        self._min_confidence = float(self.get_parameter("min_confidence").value)

        # Handeye calibration matrix
        self._handeye_matrix = DEFAULT_HANDEYE_MATRIX
        self._handeye_units = "millimeter"
        handeye_path = str(self.get_parameter("handeye_config_path").value)
        try:
            mat, units = load_handeye_matrix_from_yaml(handeye_path)
            self._handeye_matrix = mat
            self._handeye_units = units
            self.get_logger().info(
                f"Loaded handeye calibration from {handeye_path} (units: {units})"
            )
        except Exception as err:
            self.get_logger().warn(
                f"Failed to load handeye config from {handeye_path}, using default: {err}"
            )

        # State caches
        self._latest_depth: Any = None
        self._latest_intrinsics: tuple[float, float, float, float] | None = None  # (fx, fy, cx, cy)
        self._latest_tcp_mm_deg: tuple[float, ...] | None = None
        self._last_locked_person_base: tuple[float, float, float] | None = None

        self._model = None
        self._cv_bridge = None
        self._busy = False

        model_path = str(self.get_parameter("model_path").value)
        self._init_detector(model_path)

        qos = sensor_qos()

        # Subscribers
        self.create_subscription(
            Image,
            str(self.get_parameter("aligned_depth_topic").value),
            self._on_depth,
            qos,
        )
        self.create_subscription(
            CameraInfo,
            str(self.get_parameter("camera_info_topic").value),
            self._on_camera_info,
            qos,
        )
        self.create_subscription(
            RobotSnapshot,
            str(self.get_parameter("snapshot_topic").value),
            self._on_snapshot,
            qos,
        )
        self.create_subscription(
            Image,
            str(self.get_parameter("camera_topic").value),
            self._on_image,
            qos,
        )

        # Publisher for detected 3D person position in base_link
        self._person_pose_pub = self.create_publisher(
            PointStamped,
            str(self.get_parameter("person_pose_topic").value),
            qos,
        )

        self.get_logger().info("PersonDetectionNode initialized.")

    def _init_detector(self, model_path: str) -> None:
        """Initialize YOLO detector with fail-safe error handling."""
        try:
            from ultralytics import YOLO

            self._model = YOLO(model_path)
            self.get_logger().info(f"YOLO detector initialized from {model_path}")
        except Exception as exc:
            self.get_logger().warn(
                f"Could not load YOLO model ({model_path}): {exc}. Inference disabled."
            )
            self._model = None

    def _on_snapshot(self, msg: RobotSnapshot) -> None:
        if msg.has_tcp and len(msg.tcp_mm_deg) >= 6:
            self._latest_tcp_mm_deg = tuple(msg.tcp_mm_deg)

    def _on_camera_info(self, msg: CameraInfo) -> None:
        # K = [fx, 0, cx, 0, fy, cy, 0, 0, 1]
        fx = msg.k[0]
        cx = msg.k[2]
        fy = msg.k[4]
        cy = msg.k[5]
        if fx > 0.0 and fy > 0.0:
            self._latest_intrinsics = (float(fx), float(fy), float(cx), float(cy))

    def _on_depth(self, msg: Image) -> None:
        if self._cv_bridge is None:
            from cv_bridge import CvBridge

            self._cv_bridge = CvBridge()
        try:
            self._latest_depth = self._cv_bridge.imgmsg_to_cv2(msg, desired_encoding="passthrough")
        except Exception as exc:
            self.get_logger().error(
                f"Depth frame conversion failed: {exc}", throttle_duration_sec=5.0
            )

    def _on_image(self, msg: Image) -> None:
        if self._model is None or self._busy:
            return

        if self._latest_depth is None or self._latest_intrinsics is None:
            return

        if self._cv_bridge is None:
            from cv_bridge import CvBridge

            self._cv_bridge = CvBridge()

        try:
            self._busy = True
            color_bgr = self._cv_bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")
            self._process_frame(color_bgr, msg.header)
        except Exception as exc:
            self.get_logger().error(f"Error processing frame: {exc}", throttle_duration_sec=5.0)
        finally:
            self._busy = False

    def _process_frame(self, frame_bgr: Any, header: Any) -> None:
        height, width = frame_bgr.shape[:2]
        fx, fy, cx, cy = self._latest_intrinsics  # type: ignore[misc]

        results = self._model(frame_bgr, verbose=False)
        if not results:
            return

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return

        # Filter for person class (COCO class 0) with confidence threshold
        person_candidates = []
        for box in boxes:
            cls_id = int(box.cls[0].item())
            conf = float(box.conf[0].item())
            if cls_id == 0 and conf >= self._min_confidence:
                coords = box.xyxy[0].tolist()  # [x_min, y_min, x_max, y_max]
                person_candidates.append(
                    {
                        "x_min": coords[0],
                        "y_min": coords[1],
                        "x_max": coords[2],
                        "y_max": coords[3],
                        "conf": conf,
                    }
                )

        if not person_candidates:
            return

        # Find center-locked person
        locked_bbox = None
        for candidate in person_candidates:
            if is_torso_center_locked(candidate, width, height, cx=cx):
                locked_bbox = candidate
                break

        if locked_bbox is None:
            return

        # Sample depth on upper torso
        z_m = sample_upper_torso_depth(
            self._latest_depth,
            locked_bbox,
            depth_scale=self._depth_scale,
        )
        if z_m is None:
            return

        u_sample, v_sample = get_upper_torso_sample_coords(locked_bbox)
        point_cam = deproject_pixel_to_camera(u_sample, v_sample, z_m, fx, fy, cx, cy)

        # Base frame transformation (requires TCP pose)
        if self._latest_tcp_mm_deg is None:
            self.get_logger().warn_throttle(
                2.0, "Center lock acquired, but robot TCP pose is not available yet"
            )
            return

        point_base = camera_to_base_point(
            point_cam,
            self._latest_tcp_mm_deg,
            self._handeye_matrix,
            handeye_units=self._handeye_units,
        )
        self._last_locked_person_base = point_base

        # Publish point
        pt_msg = PointStamped()
        pt_msg.header.stamp = header.stamp
        pt_msg.header.frame_id = "base_link"
        pt_msg.point.x = point_base[0]
        pt_msg.point.y = point_base[1]
        pt_msg.point.z = point_base[2]
        self._person_pose_pub.publish(pt_msg)

        self.get_logger().info(
            f"Locked person at base: ({point_base[0]:.3f}, {point_base[1]:.3f}, {point_base[2]:.3f}) m",
            throttle_duration_sec=1.0,
        )

    @property
    def last_locked_person_base(self) -> tuple[float, float, float] | None:
        return self._last_locked_person_base


def main(args: Any = None) -> None:
    if not HAVE_ROS:
        raise SystemExit("rclpy is not installed")
    rclpy.init(args=args)
    node = PersonDetectionNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
