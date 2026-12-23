"""`/tf` lookup for camera-frame poses. Pure math first, rclpy only at the bottom.

Why `/tf` and not the hand-eye YAML
    `config/calibration/handeye_gripper2camera.yaml` is a real operating asset
    and it is **not read on this path**. Its `gripper` is the Doosan TCP, 240.0
    mm past the flange, while `/tf`'s `tool0` is the flange — the two differ by
    exactly that offset. `/tf` already publishes `base_link` to
    `camera_color_optical_frame` directly, so nothing has to be composed, and
    on 09-08 the two agreed to **1.2 mm** (queue 53), inside the `tf2_echo`
    rounding bound plus calibration residual. Composing the YAML on top would
    apply that 240 mm twice.

    A note to the same effect sits next to the YAML, because "the calibration
    is not wired into any code" reads like a defect until someone knows this.

Why the stamp and never `Time(0)`
    The camera is mounted on the arm. `base_link -> camera_color_optical_frame`
    is therefore a different transform at every instant, and asking for "the
    latest" resolves a pose measured at T against wherever the arm is *now* —
    vibration and latency land straight in the coordinates
    (CLAUDE.md review priority 11, ADR 0004 revision ⑦, grasp contract §9-3).

**What the frame check cannot catch**
    `MoveLine.srv` refuses a `frame_id` that is not the base frame, and that
    check reads a **name**. A pose whose frame is correctly named and whose
    numbers are expressed against a different reference passes it. That is not
    hypothetical: the 3.2x discrepancy chased on 09-08 had every name right and
    the reference frame wrong (TCP against flange). Names are the cheap half of
    this problem; nothing in this module verifies that a frame means what it is
    called.
"""

from __future__ import annotations

import importlib
import math
from dataclasses import dataclass
from typing import Any

from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.ports.transform import Point3, PoseInFrame, Quaternion, Transform

BASE_FRAME = "base_link"
CAMERA_FRAME = "camera_color_optical_frame"
"""Measured on the rig 09-08, no namespace prefix. Constants rather than
parameters because a wrong frame name here is a silent wrong answer, not a
configuration choice — and the pair has to match what `/tf` actually carries."""

STAGE = "transform"

_UNIT_TOLERANCE = 0.05


def rotate(quaternion: Quaternion, point: Point3) -> Point3:
    """`q * (0, p) * q^-1`, written out.

    Order is `(x, y, z, w)` — the ROS order. A `(w, x, y, z)` quaternion fed
    here is still a unit quaternion and still rotates something, just not what
    the caller meant, and no assertion downstream can tell.
    """

    x, y, z, w = quaternion
    px, py, pz = point
    # t = 2 * (q_vec x p)
    tx = 2.0 * (y * pz - z * py)
    ty = 2.0 * (z * px - x * pz)
    tz = 2.0 * (x * py - y * px)
    return (
        px + w * tx + (y * tz - z * ty),
        py + w * ty + (z * tx - x * tz),
        pz + w * tz + (x * ty - y * tx),
    )


def multiply(left: Quaternion, right: Quaternion) -> Quaternion:
    """Hamilton product, `(x, y, z, w)` order. `left` is applied after `right`."""

    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return (
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
        lw * rw - lx * rx - ly * ry - lz * rz,
    )


def apply(transform: Transform, pose: PoseInFrame) -> PoseInFrame:
    """`pose`, expressed in `transform.frame_id`. Refuses a mismatch.

    The frame check is `transform.child_frame_id == pose.frame_id`: this
    transform describes that child, and applying it to a pose from a different
    frame produces a number with no meaning and no symptom.
    """

    problem = _refusal(transform, pose)
    if problem is not None:
        raise PipelineError(PipelineErrorCode.INVALID_OUTPUT, STAGE, problem)
    rotated = rotate(transform.rotation_xyzw, pose.position_m)
    moved = tuple(rotated[i] + transform.translation_m[i] for i in range(3))
    return PoseInFrame(
        frame_id=transform.frame_id,
        stamp_sec=pose.stamp_sec,
        stamp_nanosec=pose.stamp_nanosec,
        position_m=(moved[0], moved[1], moved[2]),
        orientation_xyzw=multiply(transform.rotation_xyzw, pose.orientation_xyzw),
    )


def _refusal(transform: Transform, pose: PoseInFrame) -> str | None:
    if pose.stamp_sec == 0 and pose.stamp_nanosec == 0:
        return "pose has no stamp; with the camera on the arm an instant is required"
    if transform.child_frame_id != pose.frame_id:
        return (
            f"transform describes {transform.child_frame_id!r} but the pose is in {pose.frame_id!r}"
        )
    for name, values in (
        ("position_m", pose.position_m),
        ("orientation_xyzw", pose.orientation_xyzw),
        ("translation_m", transform.translation_m),
        ("rotation_xyzw", transform.rotation_xyzw),
    ):
        if not all(math.isfinite(value) for value in values):
            return f"{name} carries a non-finite value"
    for name, quaternion in (
        ("pose orientation", pose.orientation_xyzw),
        ("transform rotation", transform.rotation_xyzw),
    ):
        norm = math.sqrt(sum(value * value for value in quaternion))
        if abs(norm - 1.0) > _UNIT_TOLERANCE:
            # Not normalised for the caller: this far off is a wrong quantity,
            # and scaling it would hide that.
            return f"{name} is not a unit quaternion (norm {norm:.4f})"
    return None


@dataclass(frozen=True, slots=True)
class TransformRuntime:
    """Injectable bindings around tf2. Built only inside `load_transform_runtime`."""

    buffer: Any
    listener: Any
    time_type: type[Any]
    duration_type: type[Any]
    exceptions: tuple[type[BaseException], ...]


def load_transform_runtime(node: Any, *, cache_seconds: float = 10.0) -> TransformRuntime:
    """Import tf2 only here. `tf2_ros` is not a project dependency.

    It ships with the ROS installation and is absent from the virtualenv CI
    runs in, so every rule above is a pure function and this is the only place
    that cannot be imported by a test.
    """

    tf2_ros = importlib.import_module("tf2_ros")
    rclpy_time = importlib.import_module("rclpy.time")
    rclpy_duration = importlib.import_module("rclpy.duration")

    buffer = tf2_ros.Buffer(cache_time=rclpy_duration.Duration(seconds=cache_seconds))
    return TransformRuntime(
        buffer=buffer,
        listener=tf2_ros.TransformListener(buffer, node),
        time_type=rclpy_time.Time,
        duration_type=rclpy_duration.Duration,
        exceptions=(
            tf2_ros.LookupException,
            tf2_ros.ConnectivityException,
            tf2_ros.ExtrapolationException,
            tf2_ros.TransformException,
        ),
    )


@dataclass(slots=True)
class RosPoseTransformer:
    """`PoseTransformer` over tf2. The lookup is the whole implementation."""

    runtime: TransformRuntime
    base_frame: str = BASE_FRAME
    timeout_s: float = 0.1
    """How long to wait for a transform that has not arrived yet. Small on
    purpose: this sits in a request path, and waiting longer for a transform
    that is late does not make the pose fresher."""

    async def to_base_frame(self, pose: PoseInFrame) -> PoseInFrame:
        transform = self._lookup(pose)
        return apply(transform, pose)

    def _lookup(self, pose: PoseInFrame) -> Transform:
        stamp = self.runtime.time_type(seconds=pose.stamp_sec, nanoseconds=pose.stamp_nanosec)
        if pose.stamp_sec == 0 and pose.stamp_nanosec == 0:
            # Guarded here as well as in `apply`: reaching tf2 with a zero stamp
            # asks it for the *latest* transform, which is the one answer that
            # must never be returned for an arm-mounted camera.
            raise PipelineError(
                PipelineErrorCode.INVALID_OUTPUT,
                STAGE,
                "pose has no stamp; tf2 would answer with the latest transform",
            )
        try:
            message = self.runtime.buffer.lookup_transform(
                self.base_frame,
                pose.frame_id,
                stamp,
                timeout=self.runtime.duration_type(seconds=self.timeout_s),
            )
        except self.runtime.exceptions as error:
            # Fail closed. There is no "use the newest instead": that would
            # answer with the arm's current position for a pose measured
            # earlier, and the result looks like an ordinary coordinate.
            raise PipelineError(
                PipelineErrorCode.INPUT_UNAVAILABLE,
                STAGE,
                f"no transform {self.base_frame} <- {pose.frame_id} at "
                f"{pose.stamp_sec}.{pose.stamp_nanosec:09d}: {error}",
            ) from error
        return transform_from_message(message)


def transform_from_message(message: Any) -> Transform:
    """`geometry_msgs/TransformStamped` to our value type, read flatly."""

    translation = message.transform.translation
    rotation = message.transform.rotation
    return Transform(
        frame_id=str(message.header.frame_id),
        child_frame_id=str(message.child_frame_id),
        translation_m=(float(translation.x), float(translation.y), float(translation.z)),
        rotation_xyzw=(
            float(rotation.x),
            float(rotation.y),
            float(rotation.z),
            float(rotation.w),
        ),
    )
