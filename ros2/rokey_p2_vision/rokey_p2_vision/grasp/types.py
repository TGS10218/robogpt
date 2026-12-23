"""ROS-independent grasp proposal types.

This module is the call contract between ``detection_node`` (Track A) and the
geometry implementation (Track B). It must not import rclpy, sensor_msgs, or
ultralytics. Hardware numbers for the D435i, RG2, or M0609 do not belong here:
aligned depth size and ``depth_scale`` come from the caller, RG2 stroke limits
belong in geometry, and Doosan ``posx``/ZYZ conversion belongs in the robot
adapter.

``propose_grasps`` lives in ``geometry.py``. An empty list means no candidates,
not a fabricated pose at the camera origin.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GraspRegion:
    """One detection ROI plus the aligned depth that shares its frame.

    ``x``, ``y``, ``width``, and ``height`` are normalized top-left bbox fields
    identical to ``Detection``. ``depth`` is the aligned-to-color uint16 image
    (same ``(image_height, image_width)`` as the color frame, not native
    848x480 depth). ``depth_scale`` converts those units to metres and has no
    default: D435i often uses millimetres (0.001) but the value is not guessed
    here. Intrinsics are the color-frame ``CameraInfo``.
    """

    label: str
    x: float
    y: float
    width: float
    height: float
    depth: object
    depth_scale: float
    fx: float
    fy: float
    cx: float
    cy: float
    image_width: int
    image_height: int


@dataclass(frozen=True, slots=True)
class GraspHypothesis:
    """One grasp pose in the camera color optical frame.

    ``xyz`` is metres. ``xyzw`` is a unit quaternion (x, y, z, w), not Doosan
    ``posx``/ZYZ. ``width_m`` is the required RG2 opening in metres, not the
    detection bbox width. ``detection_id``, ``strategy``, and ``header.stamp``
    are filled by the node when mapping onto ``GraspCandidate``.
    """

    xyz: tuple[float, float, float]
    xyzw: tuple[float, float, float, float]
    width_m: float
    quality: float
