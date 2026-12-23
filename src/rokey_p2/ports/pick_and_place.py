"""Ports the Pick & Place use case depends on (ADR 0004).

Implementations of geometry live in `rokey_p2_task`. The web plane holds
`RosMotionExecutor`, which names `/rokey/task/execute_motion_stage` and never
`MoveLine`.
"""

from dataclasses import dataclass
from typing import Protocol

from rokey_p2.domain.pick_and_place import GraspCandidate, MotionStage, PickTarget
from rokey_p2.ports.robot import CommandResult


@dataclass(frozen=True, slots=True)
class GraspPlan:
    """Planner reply: candidates plus the service `message` when the list is empty.

    `GetGraspCandidates.srv` carries `success`, `message`, and `candidates`.
    An empty candidate list is still the fail-closed answer; `message` is the
    vision node's reason (depth quality, expired frame) and must reach
    `last_error_message` instead of being dropped at the adapter.
    """

    candidates: tuple[GraspCandidate, ...]
    message: str = ""


class GraspPlanner(Protocol):
    """`/rokey/vision/get_grasp_candidates` behind a port.

    Returns candidates quality-descending, in the camera frame. Zero matches or
    an ambiguous label are an empty candidate list, never an arbitrary pick.
    """

    async def candidates(self, target: PickTarget, *, max_age_ms: float) -> GraspPlan: ...


class MotionExecutor(Protocol):
    """One `move_line` per call. The adapter derives the base-frame pose from the
    candidate and the stage (pre-grasp offset, lift height, place pose) and
    picks `sol_space`; the use case only says *which* pose comes next.

    `CommandResult.ok` means the device finished the motion (ADR 0004 decision 1),
    not that the request left.
    """

    async def move_line(
        self,
        *,
        command_id: str,
        candidate: GraspCandidate,
        stage: MotionStage,
        speed_ratio: float,
        accel_ratio: float,
        timeout_ms: int,
        grasp_z_offset_m: float,
    ) -> CommandResult: ...


@dataclass(frozen=True, slots=True)
class GripperResult:
    ok: bool
    message: str
    width_m: float | None = None
    """Measured opening after the command; None when the device gave no feedback."""

    planned_width_m: float | None = None
    """The opening the caller asked for, so a screen can put the two side by
    side. None where nothing planned one — no such path exists today
    (`GripperCommand` has no caller outside tests, queue 47), and a gate for a
    path that does not exist would be scaffold.

    **Asked for, not reached.** The gripper's opening quantises in 10 mm steps
    — `'450'` and `'500'` both land at 46.6 mm — and that gap is systematic and
    **unmeasured**. `width_matches` can therefore be reporting the quantisation
    rather than a bad grasp; `false` does not by itself mean the grasp was
    wrong. Whether this should carry the reachable width once the offset is
    measured is a contract decision, not a quiet correction."""

    width_matches: bool | None = None
    """Planned against measured, or **None when no tolerance is configured**.

    None, not False. "They disagree" and "nobody judged" are different things
    to tell an operator, and the second is the default until the grasp geometry
    states a tolerance. This layer can say None; `GripperCommand.srv` cannot,
    so it carries `has_width_verdict` alongside."""

    grip_detected: bool = False
    """Whether the gripper is **holding something**, as observed — never inferred.

    Not the same question as `ok` (the command went through) or `width_m is not
    None` (a number came back). An empty close reads 10.2~10.5 mm on this
    gripper, so a width alone says the fingers stopped, not that anything is
    between them ([#432](https://github.com/jaebeom/ROKEY_P2_B2/pull/432) §2-g).

    The device-side judgment is `gripper.py`'s: the grip bit **and** an opening
    wider than an empty close plus a measured margin. This field carries that
    verdict across the port; before it existed the verdict was produced and
    then dropped here, and the use case fell back to `width_m is not None` —
    which an empty hand passes.

    Defaults to False so an adapter that does not set it reports "not
    established" rather than "held". The safe direction is releasing an object
    we are holding, not lifting an empty hand and reporting success.
    """


class Gripper(Protocol):
    async def open(self) -> GripperResult: ...

    async def preclose(self, *, width_m: float, force_n: float) -> GripperResult:
        """Position the fingers during APPROACH, before DESCEND; no hold verdict.

        ``force_n`` is the same 3–40 N criterion as ``close``. The hardware
        adapter steps ``'i'``/``'d'`` onto the 2.5 N grid (5 N, 20 N, …).
        """
        ...

    async def close(self, *, width_m: float, force_n: float) -> GripperResult:
        """Close to `width_m`.

        ``force_n`` is the 3–40 N command (config / friction-cone
        observation). ``OnRobotGripper`` steps ``'i'``/``'d'`` to the nearest
        2.5 N grid value — 5 N and 20 N land exactly. The node stamps it on
        ``GripperCommand.srv`` so the 3–40 N reject still fires.

        The width is here because the reply has to carry what was *planned*
        next to what was *measured*, and until now nothing told the gripper
        what the plan was: the use case had the candidate's width and dropped
        it. A reply that echoes a width it was never given would be echoing
        its own guess.

        """
        ...

    async def observe(self) -> GripperResult | None:
        """Read opening and grip bit without commanding open or close.

        ``None`` means this adapter cannot read without moving. GripperCommand.srv
        has no status mode yet. The use case must skip after-lift verify
        rather than treat ``None`` as an empty hand.
        """
        ...


@dataclass(frozen=True, slots=True)
class GraspVerifyRequest:
    """What the after-lift verifier is allowed to see. No pose on this DTO."""

    detection_id: str
    stamp_sec: int
    stamp_nanosec: int
    planned_width_m: float
    measured_width_m: float | None
    grip_detected: bool
    """Observed hold bit after LIFT (from ``Gripper.observe``, not from the
    close that happened before the lift)."""
    width_matches: bool | None
    """``None`` = no tolerance configured. Do not emit ``width_mismatch``."""
    observation_stale: bool
    """Vision adapter: frame too old, or lookup would need Time(0). Gripper-only
    fakes leave this False."""


@dataclass(frozen=True, slots=True)
class GraspVerifyResult:
    ok: bool
    code: str
    """``""`` if ok. Otherwise a ``GraspVerifyCode`` value."""
    message: str


class GraspVerifier(Protocol):
    """Called after LIFT motion returns ok.

    Failure does **not** try the next candidate (the object may still be held).
    Failure is **not** emergency_stop. Unwired: do not inject this port — the
    use case skips the call. A missing injection is not ``verify_unwired`` on
    the wire.
    """

    async def after_lift(self, request: GraspVerifyRequest) -> GraspVerifyResult: ...


class RobotStateProbe(Protocol):
    """ADR 0004 block ③: `connected·idle` is not servo-on.

    True only when `system/get_robot_state` answers `STATE_STANDBY`. Any failure
    to ask is False — the gate is fail-closed.
    """

    async def servo_on(self) -> bool: ...


class ReviewGate(Protocol):
    """Approval for targets a person has not yet confirmed (decision 3).

    Reuses the existing `/api/review-queue`; this port only hides the item
    schema from the use case.
    """

    async def request(self, *, target: PickTarget, summary: str, reasons: tuple[str, ...]) -> str:
        """Submit and return the review item id."""
        ...


class ProgressSink(Protocol):
    """Where step transitions go. In-process this is `RuntimeStateStore`;
    from the worker it is whatever carries the same fields to web-api (decision 5).
    """

    async def running(self, *, task_id: str, step: int, message: str) -> None: ...

    async def failed(self, *, task_id: str, message: str) -> None: ...

    async def parked(self, *, task_id: str, message: str) -> None:
        """The task is waiting on a person (review queue); the runtime is free again."""
        ...

    async def finished(self, *, task_id: str, message: str) -> None:
        """The run ended on its own (DONE); the runtime is free again.

        Not a stop and not a park. Until 09-10 a finished run left the runtime
        `running`, so the next click and `home` answered 409 and the only way out
        was 「런타임 중지」, which took the perception worker down with it.
        """
        ...
