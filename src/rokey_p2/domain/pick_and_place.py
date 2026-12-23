"""Pick & Place value objects (ADR 0004).

The web plane never carries coordinates: a request names a *target*
(`detection_id` or `label`) and who chose it. That is ADR 0004 decision 1, and
it is why `PickTarget` has no pose fields: a schema that could carry a pose
would let the allowlist be bypassed by filling one in.

Grasp candidates arrive in the camera frame as quaternion poses. Turning them
into robot-base `posx` and choosing `sol_space` happens on the ROS side, never
here and never in the use case — `src/rokey_p2/` does not know `MoveLine`.

    That last sentence was carried over from `feature/pse` as "CI invariant",
    but there is no such invariant: `grep MoveLine scripts/ci/` finds nothing.
    It is pinned by `tests/test_pnp_domain.py` instead, which is where a claim
    about this package belongs anyway. Adding a rule to the shared
    architecture checker is a change to a file this work does not own.
"""

import math
from enum import StrEnum

from pydantic import Field, model_validator

from rokey_p2.domain.models import FrozenModel

Quaternion = tuple[float, float, float, float]
Point3 = tuple[float, float, float]


# RG2 spec 3–40 N (docs/hardware/doosan-m0609-rg2.md §2). Config `grip_force_n`
# is the reject band and the WS observation of the *request*, not a vendor
# command (#605 ⓑ). Out of band is refused, never clamped.
RG2_MIN_FORCE_N = 3.0
RG2_MAX_FORCE_N = 40.0


def refuse_grip_force_n(force_n: float) -> str | None:
    """Why this force may not proceed, or None when it is inside 3–40 N."""

    if not math.isfinite(force_n):
        return "grip_force_n is not finite"
    if not (RG2_MIN_FORCE_N <= force_n <= RG2_MAX_FORCE_N):
        return "grip_force_n is outside 3–40"
    return None


class TargetChooser(StrEnum):
    """Who picked the object — decides whether approval is needed (decision 3)."""

    OPERATOR = "operator"
    AUTOMATIC = "automatic"


class PickTarget(FrozenModel):
    """What to pick. Deliberately no pose fields."""

    detection_id: str = Field(default="", max_length=128)
    label: str = Field(default="", max_length=64)
    chosen_by: TargetChooser

    @property
    def is_empty(self) -> bool:
        return not self.detection_id and not self.label

    def describe(self) -> str:
        return self.detection_id or self.label


class GraspCandidate(FrozenModel):
    """Provider-neutral grasp hypothesis from GetGraspCandidates.

    Mirrors `GraspCandidate.msg` including ``semantic_part`` and the
    camera-frame support contact. Pose stays domain-only on the WS view:
    ``position_m`` / ``orientation_xyzw`` / ``support_surface_point_m`` are
    not web JSON fields.
    """

    frame_id: str = Field(min_length=1, max_length=64)
    stamp_sec: int = Field(default=0, ge=0)
    stamp_nanosec: int = Field(default=0, ge=0, le=999_999_999)
    """Copied from `header.stamp`. `(0, 0)` is unset: conversion must refuse it
    rather than inventing a TCP for an untimed pose (eye-in-hand)."""

    detection_id: str = Field(default="", max_length=128)
    label: str = Field(default="", max_length=64)
    position_m: Point3
    orientation_xyzw: Quaternion
    width_m: float = Field(ge=0.0)
    quality: float = Field(ge=0.0, le=1.0)
    strategy: str = Field(default="", max_length=64)
    semantic_part: str = Field(default="", max_length=64)
    has_support_surface: bool = False
    support_surface_point_m: Point3 = (0.0, 0.0, 0.0)
    """Camera optical frame. ``(0, 0, 0)`` when ``has_support_surface`` is
    false. Worker owns the base_link transform; this package does not."""


class MotionProfile(StrEnum):
    """How APPROACH, PRE_CLOSE, and DESCEND are scheduled.

    Wire values of optional POST ``motion_profile``. Not a pose, not
    ``chosen_by``. ``safe`` is the verified stop-then-preclose path
    (SAFE_STEP). ``fly_in`` overlaps PRE_CLOSE with APPROACH travel
    (CONTINUOUS_FLY_IN). It does not add a MoveLine blend radius — the
    ``.srv`` has none — and DESCEND still lands at ``grasp_z_offset_m=0.0``.
    """

    SAFE = "safe"
    FLY_IN = "fly_in"


class MotionStage(StrEnum):
    """Which pose the adapter derives from a candidate for one `move_line`."""

    PRE_GRASP = "pre_grasp"
    GRASP = "grasp"
    LIFT = "lift"
    PLACE_ABOVE = "place_above"
    PLACE = "place"
    RETRACT = "retract"


class PickAndPlaceStep(StrEnum):
    PLAN = "plan"
    APPROACH = "approach"
    PRE_CLOSE = "pre_close"
    DESCEND = "descend"
    GRIP = "grip"
    LIFT = "lift"
    TRANSFER = "transfer"
    RELEASE = "release"
    RETRACT = "retract"
    HOME = "home"
    DONE = "done"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


STEP_ORDER: tuple[PickAndPlaceStep, ...] = (
    PickAndPlaceStep.PLAN,
    PickAndPlaceStep.APPROACH,
    PickAndPlaceStep.DESCEND,
    PickAndPlaceStep.GRIP,
    PickAndPlaceStep.LIFT,
    PickAndPlaceStep.TRANSFER,
    PickAndPlaceStep.RELEASE,
    PickAndPlaceStep.RETRACT,
    PickAndPlaceStep.HOME,
    PickAndPlaceStep.DONE,
)
"""Numbering for `RuntimeSnapshot.step` (decision 5): index in this tuple.

HOME (8) was inserted on 09-10 for the place scenario, which moved DONE to 9.
`web/frontend/components/PickPlaceProgress.tsx` and
`docs/contracts/web-practice.md` §4-2 carry the same table."""


def step_number(step: PickAndPlaceStep) -> int:
    if step is PickAndPlaceStep.PRE_CLOSE:
        # PRE_CLOSE is a gripper action during APPROACH. Keep the existing
        # RuntimeSnapshot integer contract stable while its message names the
        # new transition.
        return STEP_ORDER.index(PickAndPlaceStep.APPROACH)
    return STEP_ORDER.index(step)


class PickAndPlaceConfig(FrozenModel):
    """Values that live in `config/`, not in code (decision 4). No defaults on purpose."""

    pre_grasp_offset_mm: float = Field(gt=0.0)
    pre_close_ratio: float = Field(gt=1.0)
    attempt_budget: int = Field(ge=1)
    speed_ratio: float = Field(gt=0.0, le=1.0)
    accel_ratio: float = Field(gt=0.0, le=1.0)
    max_age_ms: float = Field(gt=0.0)
    rg2_stroke_max_m: float = Field(gt=0.0)
    grip_force_n: float = Field(ge=RG2_MIN_FORCE_N, le=RG2_MAX_FORCE_N)
    """Reject band and WS `grasp.force_n` (설정값). Not sent to `move_gripper`."""
    motion_timeout_ms: int = Field(gt=0)
    fly_in_mode: bool = False
    """Process-level PRE_CLOSE-before-APPROACH when ``run()`` has no HTTP profile.

    Web POST uses ``motion_profile`` instead (``safe`` default, ``fly_in``
    overlap). ``ROKEY_FLY_IN=1`` sets this after YAML load. DESCEND still
    waits for a stopped arm; this flag does not add a blend radius."""
    place_pose_mm: Point3 | None
    """Where the object goes, in the robot base frame, millimetres.

    `MotionStage` has named `PLACE_ABOVE` and `PLACE` since ADR 0004 and
    `PickAndPlaceUseCase._execute` calls both when this is set. **None means
    grasp-only** (PLAN → LIFT, then DONE): the 09-08 reach line is click →
    the arm grasps, and inventing a place coordinate is how a number nobody
    chose reached the arm. The key must still be present in the YAML; `null`
    is the value, not a missing key.

    Position only. The tool orientation for placing is **not** here: the
    obvious behaviour is to keep the orientation the object was grasped with,
    and a separate placing orientation is a decision nobody has made. If the
    team wants one it is another field, not a longer tuple — six numbers where
    three were expected is the kind of thing that reads as valid.

    `config/pick_and_place.yaml` carries `null` until the rig says otherwise
    (queue 46; 09-08 placed at [350, -100, 50] and that is a candidate, not a
    decision)."""
    place_above_mm: float | None = None
    """How far above `place_pose_mm` PLACE_ABOVE sits, along base +Z, millimetres.

    The arm transfers to that point first and descends the last stretch under
    the place speed law (worker `stage_limits`). Required and positive when
    `place_pose_mm` is set; ignored when grasp-only. 09-10: the operator parks
    the gripper over the plate, that pose is PLACE_ABOVE, and the file holds
    PLACE = parked pose lowered by this amount."""
    home_after_place: bool = False
    """After RETRACT, send the allowlist `home` command and wait for STANDBY
    before DONE. Only meaningful with a place pose: grasp-only ends holding."""

    @model_validator(mode="after")
    def validate_place(self) -> "PickAndPlaceConfig":
        if self.place_pose_mm is not None:
            above = self.place_above_mm
            if above is None or not math.isfinite(above) or above <= 0.0:
                raise ValueError(
                    "place_above_mm must be a positive number when place_pose_mm is set"
                )
        return self


class PickAndPlaceOutcome(FrozenModel):
    task_id: str = Field(min_length=1, max_length=128)
    step: PickAndPlaceStep
    message: str = Field(default="", max_length=1_000)
    attempts: int = Field(default=0, ge=0)
    review_item_id: str | None = Field(default=None, max_length=128)

    @property
    def ok(self) -> bool:
        return self.step is PickAndPlaceStep.DONE


class GraspVerifyCode(StrEnum):
    """After-lift diagnosis. Wire `GraspObservation.last_error_code`.

    Not a RobotCommandKind. Not an HTTP path. Empty string on the wire means
    no error, not a fourth code.
    """

    EMPTY_GRIPPER_AFTER_LIFT = "empty_gripper_after_lift"
    WIDTH_MISMATCH = "width_mismatch"
    VERIFY_STALE = "verify_stale"


def diagnose_after_lift(
    *,
    grip_detected: bool,
    width_matches: bool | None,
    observation_stale: bool,
) -> tuple[bool, str, str]:
    """Map an after-lift observation to (ok, code, message).

    `width_matches is None` means nobody judged — that is not a mismatch.
    `observation_stale` is the vision adapter's verdict that the frame is too
    old or that a Time(0) lookup would be required. This helper does not look
    up TF.
    """

    if observation_stale:
        return (
            False,
            GraspVerifyCode.VERIFY_STALE.value,
            "after-lift observation is stale; Time(0) TF lookup is forbidden",
        )
    if not grip_detected:
        return (
            False,
            GraspVerifyCode.EMPTY_GRIPPER_AFTER_LIFT.value,
            "gripper not holding after lift",
        )
    if width_matches is False:
        return (
            False,
            GraspVerifyCode.WIDTH_MISMATCH.value,
            "planned and measured width disagree",
        )
    return True, "", ""
