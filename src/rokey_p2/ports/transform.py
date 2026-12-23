"""Camera-frame pose in, robot-base pose out. Protocol only.

Deliberately knows nothing about grasping. A transformer that took a
`GraspCandidate` would tie the frame problem to one producer, and the same
lookup serves anything measured in the camera frame.
"""

from dataclasses import dataclass
from typing import Protocol

Point3 = tuple[float, float, float]
Quaternion = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class PoseInFrame:
    """One pose, the frame it is expressed in, and the instant it was measured.

    The stamp is not decoration. The camera is on the arm (eye-in-hand), so the
    camera-to-base relationship is different at every instant, and a pose
    without the instant it was taken cannot be transformed correctly — only
    plausibly. `stamp_sec == stamp_nanosec == 0` is refused for the same reason
    `MoveLine.srv` refuses it: "unstamped" and 1970 are the same bits.
    """

    frame_id: str
    stamp_sec: int
    stamp_nanosec: int
    position_m: Point3
    orientation_xyzw: Quaternion


@dataclass(frozen=True, slots=True)
class Transform:
    """`child_frame_id` expressed in `frame_id`, as `/tf` publishes it.

    Metres and a unit quaternion — the units `/tf` already uses. The hand-eye
    YAML is millimetres and a rotation matrix and is **not** the source here;
    see `adapters/ros/transform.py` for why that file is not read on this path.
    """

    frame_id: str
    child_frame_id: str
    translation_m: Point3
    rotation_xyzw: Quaternion


class PoseTransformer(Protocol):
    async def to_base_frame(self, pose: PoseInFrame) -> PoseInFrame:
        """The same pose in the robot base frame.

        Raises `PipelineError` when the transform for that instant is not
        available. It never falls back to the newest transform: with the camera
        on the arm, "the latest" is a different pose of the arm, and the error
        that produces is a plausible number rather than a visible failure.
        """
        ...
