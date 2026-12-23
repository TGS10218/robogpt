"""Pick & Place state machine (ADR 0004, follow-up 6).

PLAN → APPROACH∥PRE_CLOSE → DESCEND → GRIP → LIFT → TRANSFER → RELEASE → RETRACT → (HOME) → DONE.

What this class does *not* do, on purpose:

- convert camera poses to robot-base posx or choose `sol_space` — the
  `MotionExecutor` adapter does (decision 1, CI invariant);
- stop the robot — stopping is one of the three stop tiers outside this
  process (ADR 0004 block ②); a stop shows up here as a failed `move_line`;
- own numbers — every threshold comes from `PickAndPlaceConfig` (decision 4);
- invent a progress channel — steps go through `ProgressSink` into the
  existing `RuntimeSnapshot` fields (decision 5).
"""

import asyncio
import logging
import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, NoReturn

from rokey_p2.application.detection_registry import (
    CODE_EXPIRED,
    DetectionLookupError,
    DetectionRegistry,
)
from rokey_p2.application.robot_control import ControlError, ControlErrorCode
from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.domain.pick_and_place import (
    GraspCandidate,
    GraspVerifyCode,
    MotionProfile,
    MotionStage,
    PickAndPlaceConfig,
    PickAndPlaceOutcome,
    PickAndPlaceStep,
    PickTarget,
    TargetChooser,
    diagnose_after_lift,
    refuse_grip_force_n,
    step_number,
)
from rokey_p2.domain.robot import (
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
)
from rokey_p2.ports.pick_and_place import (
    GraspPlanner,
    GraspVerifier,
    GraspVerifyRequest,
    GraspVerifyResult,
    Gripper,
    GripperResult,
    MotionExecutor,
    ProgressSink,
    ReviewGate,
    RobotStateProbe,
)
from rokey_p2.ports.robot import RobotControl
from rokey_p2.schemas.grasp import GraspChosenView, GraspObservationMessage, absent_grasp

TASK_PREFIX = "pick_and_place:"
"""`RuntimeSnapshot.task_id` = `pick_and_place:<request id>` (decision 5)."""

LOGGER = logging.getLogger("rokey_p2.pick_and_place")

_HOME_POLL_S = 0.2
_HOME_SETTLED_POLLS = 3
_HOME_MIN_WAIT_S = 1.0
"""After `home`'s result, wait until the standby probe has held for three polls
and at least a second has passed. The node answers `home` when `move_home` is
accepted, not when the arm stops (M9-d 09-04: reply 0.014 s, travel 4.3 s; the
09-08 slot gap put the early report 0.40–1.46 s ahead of the motion's end), so
a DONE published on the result alone would show 완료 while the arm is still
moving."""

_PREOPEN_MARGIN_M = 0.012
"""09-09 T-SAFE: planned width + 5 mm left 1 mm effective (gripper opens
2.5–3 mm short). Same z 54.6 mm failed at +5 mm and succeeded at +12 mm.
Product path used ``width * ratio``; thin objects then got only +5 mm (#641)."""

_PROBE_TARGET_WIDTH_M = 0.0
"""GRIP first close: as far as the force allows. Not the vision width.

A too-wide candidate opening stops the fingers in air at that width.
Closing toward 0 keeps moving until contact or an empty close."""

_PROBE_FORCE_N = 5.0
"""5 N probe. On the RG2 2.5 N grid (M17: 14× ``'d'`` from 40 N). Not 3 N."""

_SQUEEZE_TIGHTER_M = 0.001
"""Second close: 1 mm tighter than the probe reading, at config grip_force_n."""


def observed_grip_force_n(
    *,
    criterion_n: float,
    cone_n: float | str | None = None,
) -> float:
    """WS ``grasp.force_n``: requested / friction-cone observation.

    Config ``grip_force_n`` is the 3–40 N reject band. A finite cone inside
    that band is what the payload records; out-of-band cone stays in the log
    and the criterion is what the wire keeps. Close itself commands that
    criterion through ``Gripper.close`` (probe 5 N, then squeeze).
    """

    refused = refuse_grip_force_n(criterion_n)
    if refused is not None:
        raise ValueError(refused)
    if isinstance(cone_n, float) and refuse_grip_force_n(cone_n) is None:
        LOGGER.info("friction-cone grip force (observation only, not commanded): %s", cone_n)
        return cone_n
    if cone_n is not None:
        LOGGER.info("friction-cone grip force (observation only, not commanded): %s", cone_n)
    return criterion_n


def _preclose_width(
    target_width_m: float,
    *,
    ratio: float,
    stroke_max_m: float,
) -> float:
    """Open at least ``target + 12 mm``, and not less than ``target * ratio``."""

    if target_width_m <= 0.0:
        raise ValueError("target grasp width must be positive")
    return min(
        stroke_max_m,
        max(target_width_m * ratio, target_width_m + _PREOPEN_MARGIN_M),
    )


def _squeeze_width_m(probe_width_m: float | None) -> float | str:
    """Opening for the 20 N close, or why it must not run."""

    if probe_width_m is None or not math.isfinite(probe_width_m):
        return "gripper gave no width feedback"
    target = probe_width_m - _SQUEEZE_TIGHTER_M
    if target <= 0.0:
        return f"probe width {probe_width_m * 1000:.1f} mm is too small to squeeze"
    return target


def _measured_preclose_width_m(positioned: GripperResult) -> float:
    """Opening after pre-close, or refuse. Commanded width is not a substitute.

    DESCEND does not consume this number as a Z offset. It still gates the
    descent: pads narrower than the object would hit it on the way down.
    """

    measured = positioned.width_m
    if measured is None:
        raise ValueError("pre-close returned no measured width")
    if not math.isfinite(measured) or measured <= 0.0:
        raise ValueError("pre-close measured width must be a positive finite number")
    return measured


def _preclose_clears_object(*, measured_m: float, object_width_m: float) -> None:
    """Refuse DESCEND when the pads are not wider than the object (audit F4).

    Does not invent extra millimetres. The +12 mm command floor already lives
    in ``_preclose_width``; this only compares the two measured/planned widths
    the pipeline already has.
    """

    if measured_m < object_width_m:
        raise ValueError(
            f"pre-close measured {measured_m * 1000:.1f} mm is narrower than "
            f"the object {object_width_m * 1000:.1f} mm"
        )


class _StepFailed(Exception):
    """A port said no. `recoverable` = nothing is in the gripper yet, so the next
    candidate may be tried; otherwise the object may be held and we stop."""

    def __init__(self, step: PickAndPlaceStep, message: str, *, recoverable: bool) -> None:
        self.step = step
        self.message = message
        self.recoverable = recoverable
        super().__init__(f"{step.value}: {message}")


def _grip_refusal(grip: GripperResult) -> str | None:
    """Why this close did not end holding the object, or None.

    Three different things, told apart because the operator acts on them
    differently: the command failed, no measurement came back, or the fingers
    closed on nothing.

    **The last one is why this function exists.** The judgment used to be
    `grip.width_m is None`, and an empty close returns 10.2~10.5 mm — not None.
    So an empty hand passed GRIP and the arm went on to LIFT and TRANSFER,
    reporting success the whole way. `gripper.py` had already been fixed to
    stop exactly that at the device (`grip bit` **and** wider than an empty
    close); the verdict simply had nowhere to travel, because `GripperResult`
    did not carry it.
    """

    if not grip.ok:
        return grip.message
    if grip.width_m is None:
        return "gripper gave no width feedback"
    if not grip.grip_detected:
        return f"gripper closed to {grip.width_m * 1000:.1f} mm with nothing held"
    return None


@dataclass(slots=True)
class RuntimeStateProgress:
    """`ProgressSink` for the in-process case: writes straight into the store."""

    store: RuntimeStateStore

    async def running(self, *, task_id: str, step: int, message: str) -> None:
        await self.store.mark_running(task_id=task_id, step=step, message=message)

    async def failed(self, *, task_id: str, message: str) -> None:
        await self.store.mark_failed(message=message)

    async def parked(self, *, task_id: str, message: str) -> None:
        await self.store.mark_idle(message=message)

    async def finished(self, *, task_id: str, message: str) -> None:
        await self.store.mark_idle(message=message)


@dataclass(slots=True)
class SnapshotStandbyProbe:
    """`RobotStateProbe` from the snapshot the web plane already caches.

    ADR 0004 revision ③: the worker must not call DSR `get_robot_state`
    itself. `#390` already carries `robot_state` on `RobotSnapshot`. None or
    any value other than `STATE_STANDBY` (1) is not ready.
    """

    robot: RobotControl
    standby: int = 1

    async def servo_on(self) -> bool:
        snapshot = await self.robot.snapshot()
        return snapshot.robot_state == self.standby


@dataclass(slots=True)
class ParkWithoutQueue:
    """`ReviewGate` that does not enqueue a `RobotCommand`.

    P&P targets are not on the web command allowlist, so they cannot ride
    `ReviewItem.command`. Operator click skips this port; attempt-budget
    exhaustion still has to park the runtime without inventing a jog.
    """

    async def request(self, *, target: PickTarget, summary: str, reasons: tuple[str, ...]) -> str:
        del target, reasons
        return f"pnp-park:{summary[:80]}"


class AfterLiftVerifier:
    """Gripper-only after-lift check. Calls ``diagnose_after_lift``. No TF."""

    async def after_lift(self, request: GraspVerifyRequest) -> GraspVerifyResult:
        ok, code, message = diagnose_after_lift(
            grip_detected=request.grip_detected,
            width_matches=request.width_matches,
            observation_stale=request.observation_stale,
        )
        return GraspVerifyResult(ok=ok, code=code, message=message)


@dataclass(slots=True)
class PickAndPlaceUseCase:
    config: PickAndPlaceConfig
    planner: GraspPlanner
    motion: MotionExecutor
    gripper: Gripper
    probe: RobotStateProbe
    review: ReviewGate
    progress: ProgressSink
    robot: RobotControl
    runtime: RuntimeStateStore
    verifier: GraspVerifier | None = None
    cone_force_n: float | str | None = None
    """#595 friction-cone estimate. Observation/log only. Not a gripper command."""
    id_factory: Callable[[], str] = field(default=lambda: uuid.uuid4().hex)
    _grasp: GraspObservationMessage = field(default_factory=absent_grasp, init=False, repr=False)

    def grasp_snapshot(self) -> GraspObservationMessage:
        return self._grasp

    def _set_grasp(
        self,
        *,
        status: Literal["absent", "empty", "ready"],
        attempt: int,
        chosen: GraspChosenView | None,
        last_error_code: str = "",
        last_error_message: str = "",
    ) -> None:
        self._grasp = GraspObservationMessage(
            status=status,
            attempt=attempt,
            attempt_budget=self.config.attempt_budget,
            force_n=observed_grip_force_n(
                criterion_n=self.config.grip_force_n, cone_n=self.cone_force_n
            ),
            last_error_code=last_error_code,
            last_error_message=last_error_message,
            chosen=chosen,
        )

    async def run(
        self,
        target: PickTarget,
        *,
        request_id: str | None = None,
        approved: bool = False,
        motion_profile: MotionProfile | None = None,
    ) -> PickAndPlaceOutcome:
        """Run one request end to end.

        `approved=True` is the re-entry after the review queue accepted this
        target. It does not skip PLAN — decision 4: a request that waited on a
        person re-plans from the latest observation.

        ``motion_profile`` is the HTTP toggle. ``safe`` is sequential
        SAFE_STEP (stop APPROACH, then PRE_CLOSE, then DESCEND). ``fly_in``
        overlaps PRE_CLOSE with APPROACH travel. Omitted here follows
        ``config.fly_in_mode`` (process-level preclose-first) or SAFE_STEP.
        The web route always passes a profile; omitted POST is ``safe``.
        """

        task_id = TASK_PREFIX + (request_id or self.id_factory())
        gate_error = (
            "target names neither detection_id nor label" if target.is_empty else await self._gate()
        )
        if gate_error is not None:
            # This request has not entered PLAN and does not own the runtime.
            # Publishing failed here can overwrite another task's running or
            # stopping state through RuntimeStateProgress. Return the refusal
            # to this caller without changing the observed task.
            return PickAndPlaceOutcome(
                task_id=task_id, step=PickAndPlaceStep.FAILED, message=gate_error
            )

        self._grasp = absent_grasp()
        await self._report(task_id, PickAndPlaceStep.PLAN)
        candidates, planner_message = await self._plan(target)
        if not candidates:
            message = planner_message.strip() or (
                f"no feasible grasp candidate for {target.describe()}"
            )
            self._set_grasp(
                status="empty",
                attempt=0,
                chosen=None,
                last_error_code="no_feasible_candidate",
                last_error_message=message,
            )
            return await self._fail(task_id, message, lock_runtime=False)

        planned = GraspChosenView.from_candidate(candidates[0])
        self._set_grasp(
            status="ready" if planned is not None else "empty",
            attempt=0,
            chosen=planned,
            last_error_code="" if planned is not None else "missing_detection_id",
            last_error_message="" if planned is not None else "grasp candidate has no detection_id",
        )

        if target.chosen_by is TargetChooser.AUTOMATIC and not approved:
            item_id = await self.review.request(
                target=target,
                summary=f"pick_and_place {target.describe()}: {len(candidates)} candidate(s)",
                reasons=("target was not chosen by a person",),
            )
            return await self._park(task_id, item_id, "waiting for approval")

        # Execute, one candidate per attempt, at most `attempt_budget` attempts.
        attempts = 0
        last_error = ""
        for candidate in candidates[: self.config.attempt_budget]:
            attempts += 1
            chosen = GraspChosenView.from_candidate(candidate)
            if chosen is None:
                self._set_grasp(
                    status="empty",
                    attempt=attempts,
                    chosen=None,
                    last_error_code="missing_detection_id",
                    last_error_message="grasp candidate has no detection_id",
                )
            else:
                self._set_grasp(status="ready", attempt=attempts, chosen=chosen)
            LOGGER.info(
                "grasp attempt %s strategy=%s width_m=%s",
                attempts,
                candidate.strategy,
                candidate.width_m,
            )
            try:
                await self._execute(task_id, attempts, candidate, motion_profile)
            except _StepFailed as failure:
                last_error = f"attempt {attempts} {failure}"
                if not failure.recoverable:
                    self._grasp = self._grasp.model_copy(
                        update={"last_error_message": last_error[:1_000]}
                    )
                    return await self._fail(task_id, last_error, attempts=attempts)
                continue
            await self._report(task_id, PickAndPlaceStep.DONE)
            self._grasp = self._grasp.model_copy(
                update={"last_error_code": "", "last_error_message": ""}
            )
            # The run is over, so the runtime goes back to IDLE with step DONE
            # and message "done" (the frontend renders exactly that as 완료).
            # Leaving it RUNNING made the next click and `home` answer 409 and
            # pushed operators to 「런타임 중지」 - an emergency stop plus a
            # worker stop - just to continue (09-10). In grasp-only mode
            # (`place_pose_mm` null) the object is still held at LIFT height.
            # `POST /api/robot/commands` kind `gripper_open` releases it.
            await self.progress.finished(task_id=task_id, message=PickAndPlaceStep.DONE.value)
            return PickAndPlaceOutcome(
                task_id=task_id, step=PickAndPlaceStep.DONE, message="done", attempts=attempts
            )

        item_id = await self.review.request(
            target=target,
            summary=f"pick_and_place {target.describe()}: attempt budget exhausted",
            reasons=(f"{attempts} attempt(s) failed", last_error),
        )
        self._grasp = self._grasp.model_copy(
            update={
                "last_error_code": "attempt_budget_exhausted",
                "last_error_message": last_error[:1_000] or "attempt budget exhausted",
            }
        )
        return await self._park(task_id, item_id, "attempt budget exhausted", attempts=attempts)

    # -- gates and planning -------------------------------------------------

    async def _gate(self) -> str | None:
        """IDLE · CONNECTED · not MOVING · servo ON. Any doubt is a refusal."""

        runtime = await self.runtime.snapshot()
        if runtime.status is not RuntimeStatus.IDLE:
            return "runtime is not idle"
        robot = await self.robot.snapshot()
        if robot.link is RobotLinkStatus.STALE:
            return "robot telemetry is stale"
        if robot.link is not RobotLinkStatus.CONNECTED:
            return "robot is not connected"
        if robot.motion is RobotMotionStatus.MOVING:
            return "robot is already moving"
        force_error = refuse_grip_force_n(self.config.grip_force_n)
        if force_error is not None:
            return force_error
        if not await self.probe.servo_on():
            return "servo is not on (get_robot_state != STANDBY)"
        return None

    async def _plan(self, target: PickTarget) -> tuple[tuple[GraspCandidate, ...], str]:
        plan = await self.planner.candidates(target, max_age_ms=self.config.max_age_ms)
        # Width 0 is the ROS sentinel for "absent". Stamp (0, 0) is unset:
        # there is no observation instant to freeze a TCP against. Both are
        # refused before APPROACH so an attempt is not spent on a move the
        # adapter would reject. Keep the planner's quality order — do not
        # re-rank here.
        feasible = tuple(
            c
            for c in plan.candidates
            if 0.0 < c.width_m <= self.config.rg2_stroke_max_m
            and not (c.stamp_sec == 0 and c.stamp_nanosec == 0)
        )
        if feasible:
            return feasible, ""
        if plan.candidates:
            # The node answered; this layer dropped them. Repeating the node's
            # sentence (or the generic "no feasible") points the operator at
            # vision when the gate here is the reason.
            dropped = len(plan.candidates)
            return (), (
                f"{dropped} candidate(s) refused before APPROACH: width outside "
                f"(0, {self.config.rg2_stroke_max_m:.3f}] m, or an unset stamp"
            )
        return (), plan.message

    # -- one attempt ---------------------------------------------------------

    async def _execute(
        self,
        task_id: str,
        attempt: int,
        candidate: GraspCandidate,
        motion_profile: MotionProfile | None,
    ) -> None:
        commanded_width_m = _preclose_width(
            candidate.width_m,
            ratio=self.config.pre_close_ratio,
            stroke_max_m=self.config.rg2_stroke_max_m,
        )
        LOGGER.info(
            "grasp execute attempt=%s profile=%s fly_in_mode=%s",
            attempt,
            motion_profile.value if motion_profile is not None else "omitted",
            self.config.fly_in_mode,
        )
        LOGGER.info(
            "PRE_CLOSE enter attempt=%s target_width_m=%.6f commanded_width_m=%.6f",
            attempt,
            candidate.width_m,
            commanded_width_m,
        )

        async def abort_preclose(reason: str) -> None:
            released = await self.gripper.open()
            if not released.ok:
                raise _StepFailed(
                    PickAndPlaceStep.PRE_CLOSE,
                    f"the gripper did not reopen after pre-close failed: "
                    f"{released.message}; pre-close had failed because {reason}",
                    recoverable=False,
                )
            raise _StepFailed(
                PickAndPlaceStep.PRE_CLOSE,
                f"pre-close failed: {reason}",
                recoverable=True,
            )

        async def reopen_after_approach(move_error: BaseException) -> None:
            released = await self.gripper.open()
            if not released.ok:
                raise _StepFailed(
                    PickAndPlaceStep.APPROACH,
                    f"the gripper did not reopen after approach failed: "
                    f"{released.message}; approach had failed because {move_error}",
                    recoverable=False,
                ) from move_error
            if isinstance(move_error, _StepFailed):
                raise move_error
            raise _StepFailed(
                PickAndPlaceStep.APPROACH, str(move_error), recoverable=False
            ) from move_error

        if motion_profile is MotionProfile.FLY_IN:
            # CONTINUOUS_FLY_IN: fingers close while APPROACH travels.
            # Never cancel the MoveLine (ADR 0005 W3). Not a blend radius.
            move_outcome, positioned = await asyncio.gather(
                self._move(
                    task_id,
                    attempt,
                    PickAndPlaceStep.APPROACH,
                    MotionStage.PRE_GRASP,
                    candidate,
                ),
                self.gripper.preclose(
                    width_m=commanded_width_m,
                    force_n=self.config.grip_force_n,
                ),
                return_exceptions=True,
            )
            if isinstance(move_outcome, BaseException):
                if isinstance(positioned, GripperResult) and positioned.ok:
                    await reopen_after_approach(move_outcome)
                if isinstance(move_outcome, _StepFailed):
                    raise move_outcome
                raise _StepFailed(
                    PickAndPlaceStep.APPROACH, str(move_outcome), recoverable=False
                ) from move_outcome
            if isinstance(positioned, BaseException):
                await abort_preclose(str(positioned))
                raise
            if not positioned.ok:
                await abort_preclose(positioned.message)
        elif motion_profile is not MotionProfile.SAFE and self.config.fly_in_mode:
            # Process flag (YAML / ROKEY_FLY_IN). Not the HTTP wire.
            # PRE_CLOSE finishes before APPROACH so DESCEND has no gripper dwell.
            positioned = await self.gripper.preclose(
                width_m=commanded_width_m,
                force_n=self.config.grip_force_n,
            )
            if not positioned.ok:
                await abort_preclose(positioned.message)
            try:
                await self._move(
                    task_id,
                    attempt,
                    PickAndPlaceStep.APPROACH,
                    MotionStage.PRE_GRASP,
                    candidate,
                )
            except _StepFailed as move_error:
                await reopen_after_approach(move_error)
        else:
            # SAFE_STEP (HTTP default): stop, then PRE_CLOSE, then DESCEND.
            await self._move(
                task_id, attempt, PickAndPlaceStep.APPROACH, MotionStage.PRE_GRASP, candidate
            )
            positioned = await self.gripper.preclose(
                width_m=commanded_width_m,
                force_n=self.config.grip_force_n,
            )
            if not positioned.ok:
                await abort_preclose(positioned.message)
        try:
            measured_width_m = _measured_preclose_width_m(positioned)
            _preclose_clears_object(measured_m=measured_width_m, object_width_m=candidate.width_m)
        except ValueError as error:
            await abort_preclose(str(error))
            raise
        LOGGER.info(
            "PRE_CLOSE complete attempt=%s commanded_width_m=%.6f measured_width_m=%.6f",
            attempt,
            commanded_width_m,
            measured_width_m,
        )
        await self._report(task_id, PickAndPlaceStep.PRE_CLOSE)

        try:
            # Vision Z_target is the TCP target. Do not add pad-model travel or
            # an unverified clearance; movel must land on the candidate pose.
            # No extra settle sleep between PRE_CLOSE and DESCEND.
            await self._move(
                task_id,
                attempt,
                PickAndPlaceStep.DESCEND,
                MotionStage.GRASP,
                candidate,
                grasp_z_offset_m=0.0,
            )
        except _StepFailed as failure:
            released = await self.gripper.open()
            if not released.ok:
                raise _StepFailed(
                    PickAndPlaceStep.DESCEND,
                    f"the gripper did not reopen after descend failed: "
                    f"{released.message}; descend had failed because {failure}",
                    recoverable=False,
                ) from failure
            # Same tool−Z backup as APPROACH. Do not raise along base +Z
            # (that is LIFT) and do not flatten the grasp quaternion.
            try:
                await self._move(
                    task_id,
                    attempt,
                    PickAndPlaceStep.RETRACT,
                    MotionStage.RETRACT,
                    candidate,
                    recoverable=False,
                )
            except _StepFailed as retreat:
                raise _StepFailed(
                    PickAndPlaceStep.DESCEND,
                    f"the arm did not retreat along the approach axis after "
                    f"descend failed: {retreat}; descend had failed because {failure}",
                    recoverable=False,
                ) from retreat
            raise

        await self._report(task_id, PickAndPlaceStep.GRIP)
        # Vision width is often a few millimetres wide of the object, so a
        # close *to that width* finishes in air. Probe toward 0 at 5 N, then
        # squeeze 1 mm tighter at the configured force. Probe planned-width
        # is 0, so width_matches on that reply is not a grasp verdict.
        probe = await self.gripper.close(
            width_m=_PROBE_TARGET_WIDTH_M,
            force_n=_PROBE_FORCE_N,
        )
        probe_refusal = _grip_refusal(probe)
        if probe_refusal is not None:
            await self._abort_failed_grip(
                task_id,
                attempt,
                candidate,
                refusal=probe_refusal,
                mismatch=False,
            )
        squeeze_width_m = _squeeze_width_m(probe.width_m)
        if isinstance(squeeze_width_m, str):
            await self._abort_failed_grip(
                task_id,
                attempt,
                candidate,
                refusal=squeeze_width_m,
                mismatch=False,
            )
        grip = await self.gripper.close(
            width_m=squeeze_width_m,
            force_n=self.config.grip_force_n,
        )
        refusal = _grip_refusal(grip)
        mismatch = refusal is None and grip.width_matches is False
        if mismatch:
            refusal = "planned and measured width disagree"
        if refusal is not None:
            await self._abort_failed_grip(
                task_id,
                attempt,
                candidate,
                refusal=refusal,
                mismatch=mismatch,
            )

        # From here the object may be in the gripper: no retry with another candidate.
        await self._move(
            task_id, attempt, PickAndPlaceStep.LIFT, MotionStage.LIFT, candidate, recoverable=False
        )

        await self._verify_after_lift(candidate)

        # Grasp-only when nobody has stated a place pose. Inventing one is how
        # a coordinate nobody chose reached the arm (09-08). Transfer while
        # holding, then failing, is worse than stopping after a successful lift.
        if self.config.place_pose_mm is None:
            return

        await self._move(
            task_id,
            attempt,
            PickAndPlaceStep.TRANSFER,
            MotionStage.PLACE_ABOVE,
            candidate,
            recoverable=False,
        )
        await self._move(
            task_id,
            attempt,
            PickAndPlaceStep.TRANSFER,
            MotionStage.PLACE,
            candidate,
            recoverable=False,
        )

        await self._report(task_id, PickAndPlaceStep.RELEASE)
        release = await self.gripper.open()
        if not release.ok:
            raise _StepFailed(PickAndPlaceStep.RELEASE, release.message, recoverable=False)

        await self._move(
            task_id,
            attempt,
            PickAndPlaceStep.RETRACT,
            MotionStage.RETRACT,
            candidate,
            recoverable=False,
        )

        if self.config.home_after_place:
            await self._return_home(task_id, attempt)

    async def _abort_failed_grip(
        self,
        task_id: str,
        attempt: int,
        candidate: GraspCandidate,
        *,
        refusal: str,
        mismatch: bool,
    ) -> NoReturn:
        """Let go and back off, or stop if the fingers will not open (#438)."""

        if mismatch:
            self._grasp = self._grasp.model_copy(
                update={
                    "last_error_code": GraspVerifyCode.WIDTH_MISMATCH.value,
                    "last_error_message": refusal[:1_000],
                }
            )
        released = await self.gripper.open()
        if not released.ok:
            raise _StepFailed(
                PickAndPlaceStep.GRIP,
                f"the gripper did not release after a failed grip: "
                f"{released.message}; the grip had failed because {refusal}",
                recoverable=False,
            )
        await self._move(
            task_id,
            attempt,
            PickAndPlaceStep.RETRACT,
            MotionStage.RETRACT,
            candidate,
            recoverable=False,
        )
        raise _StepFailed(PickAndPlaceStep.GRIP, refusal, recoverable=True)

    async def _return_home(self, task_id: str, attempt: int) -> None:
        """Allowlist `home` after RELEASE·RETRACT, then wait for STANDBY.

        Goes through the `RobotControl` port, not `RobotControlService`: the
        policy gate there refuses while the runtime is RUNNING, and this run is
        why it is running. The command is the same `home` the web button sends
        — no coordinate, no new kind. Both profiles (safe · fly_in) do this the
        same way; there is nothing to overlap with a gripper that is already
        open. Completion is judged with the standby probe the click gate
        already trusts (`robot_state == 1`), not W3: the node does not judge a
        home motion, and the `home` result arrives before the arm stops.
        """

        await self._report(task_id, PickAndPlaceStep.HOME)
        speed = min(max(self.config.speed_ratio, 0.05), 0.5)
        result = await self.robot.execute(
            RobotCommand(
                command_id=f"{task_id}:{attempt}:home",
                kind=RobotCommandKind.HOME,
                speed_ratio=speed,
            )
        )
        if not result.ok:
            raise _StepFailed(PickAndPlaceStep.HOME, result.message, recoverable=False)
        budget_s = self.config.motion_timeout_ms / 1000.0
        loop = asyncio.get_running_loop()
        started = loop.time()
        settled = 0
        while True:
            settled = settled + 1 if await self.probe.servo_on() else 0
            elapsed = loop.time() - started
            if settled >= _HOME_SETTLED_POLLS and elapsed >= _HOME_MIN_WAIT_S:
                return
            if elapsed >= budget_s:
                raise _StepFailed(
                    PickAndPlaceStep.HOME,
                    f"home did not settle to STANDBY within {budget_s:g}s",
                    recoverable=False,
                )
            await asyncio.sleep(_HOME_POLL_S)

    async def _move(
        self,
        task_id: str,
        attempt: int,
        step: PickAndPlaceStep,
        stage: MotionStage,
        candidate: GraspCandidate,
        *,
        recoverable: bool = True,
        grasp_z_offset_m: float = 0.0,
    ) -> None:
        await self._report(task_id, step)
        result = await self.motion.move_line(
            command_id=f"{task_id}:{attempt}:{stage.value}",
            candidate=candidate,
            stage=stage,
            speed_ratio=self.config.speed_ratio,
            accel_ratio=self.config.accel_ratio,
            timeout_ms=self.config.motion_timeout_ms,
            grasp_z_offset_m=grasp_z_offset_m,
        )
        if not result.ok:
            raise _StepFailed(step, result.message, recoverable=recoverable)

    async def _verify_after_lift(self, candidate: GraspCandidate) -> None:
        verifier = self.verifier
        if verifier is None:
            return
        observed = await self.gripper.observe()
        if observed is None:
            return
        result = await verifier.after_lift(
            GraspVerifyRequest(
                detection_id=candidate.detection_id,
                stamp_sec=candidate.stamp_sec,
                stamp_nanosec=candidate.stamp_nanosec,
                planned_width_m=candidate.width_m,
                measured_width_m=observed.width_m,
                grip_detected=observed.grip_detected,
                width_matches=observed.width_matches,
                observation_stale=False,
            )
        )
        if result.ok:
            return
        self._grasp = self._grasp.model_copy(
            update={
                "last_error_code": result.code,
                "last_error_message": result.message[:1_000],
            }
        )
        raise _StepFailed(PickAndPlaceStep.LIFT, result.message, recoverable=False)

    # -- reporting -----------------------------------------------------------

    async def _report(self, task_id: str, step: PickAndPlaceStep) -> None:
        await self.progress.running(task_id=task_id, step=step_number(step), message=step.value)

    async def _fail(
        self, task_id: str, message: str, *, attempts: int = 0, lock_runtime: bool = True
    ) -> PickAndPlaceOutcome:
        # PLAN never moved the arm. `mark_failed` would leave status=failed and
        # the next click would 409 until a stop. Record the reason on grasp and
        # free the runtime the same way review parking does.
        if lock_runtime:
            await self.progress.failed(task_id=task_id, message=message)
        else:
            await self.progress.parked(task_id=task_id, message=message)
        return PickAndPlaceOutcome(
            task_id=task_id, step=PickAndPlaceStep.FAILED, message=message, attempts=attempts
        )

    async def _park(
        self, task_id: str, item_id: str, message: str, *, attempts: int = 0
    ) -> PickAndPlaceOutcome:
        await self.progress.parked(task_id=task_id, message=f"needs_review:{item_id}")
        return PickAndPlaceOutcome(
            task_id=task_id,
            step=PickAndPlaceStep.NEEDS_REVIEW,
            message=message,
            attempts=attempts,
            review_item_id=item_id,
        )


class PickAndPlaceErrorCode(StrEnum):
    UNAVAILABLE = "pick_and_place_unavailable"
    DETECTION_UNKNOWN = "detection_unknown"
    DETECTION_EXPIRED = "detection_expired"
    INVALID_TARGET = "invalid_target"


class PickAndPlaceError(RuntimeError):
    def __init__(self, code: PickAndPlaceErrorCode, message: str) -> None:
        self.code = code
        self.detail = message
        super().__init__(f"{code.value}: {message}")


# Substrings from PickAndPlaceUseCase._gate / empty-target, mapped to the
# same HTTP codes the rest of the control plane already uses.
_GATE_REFUSALS: tuple[tuple[str, ControlErrorCode], ...] = (
    ("runtime is not idle", ControlErrorCode.RUNTIME_BUSY),
    ("robot telemetry is stale", ControlErrorCode.TELEMETRY_STALE),
    ("robot is not connected", ControlErrorCode.ROBOT_UNAVAILABLE),
    ("robot is already moving", ControlErrorCode.ROBOT_MOVING),
    ("servo is not on", ControlErrorCode.ROBOT_UNAVAILABLE),
)


@dataclass(slots=True)
class PickAndPlaceService:
    """HTTP admission for POST /api/tasks/pick_and_place (ADR 0004 decision 3).

    The route stamps ``chosen_by=OPERATOR``. A ``detection_id`` is resolved
    against the click window or refused — never replaced with a neighbour.
    Composition roots that have not injected a use case refuse; they do not
    invent motion.
    """

    use_case: PickAndPlaceUseCase | None = None
    detections: DetectionRegistry | None = None
    id_factory: Callable[[], str] = field(default=lambda: uuid.uuid4().hex)

    async def start(self, *, detection_id: str = "", label: str = "") -> str:
        if self.use_case is None:
            raise PickAndPlaceError(
                PickAndPlaceErrorCode.UNAVAILABLE,
                "Pick & Place is not wired in this composition",
            )
        if not detection_id and not label:
            raise PickAndPlaceError(
                PickAndPlaceErrorCode.INVALID_TARGET,
                "provide exactly one of detection_id or label",
            )
        if detection_id:
            if self.detections is None:
                raise PickAndPlaceError(
                    PickAndPlaceErrorCode.UNAVAILABLE,
                    "detection registry is not configured; "
                    "operator detection_id cannot be verified",
                )
            try:
                self.detections.resolve(detection_id)
            except DetectionLookupError as exc:
                code = (
                    PickAndPlaceErrorCode.DETECTION_EXPIRED
                    if exc.code == CODE_EXPIRED
                    else PickAndPlaceErrorCode.DETECTION_UNKNOWN
                )
                raise PickAndPlaceError(code, exc.detail) from exc

        target = PickTarget(
            detection_id=detection_id, label=label, chosen_by=TargetChooser.OPERATOR
        )
        request_id = self.id_factory()
        before = await self.use_case.runtime.snapshot()
        outcome = await self.use_case.run(target, request_id=request_id)
        after = await self.use_case.runtime.snapshot()
        if not outcome.ok and after.revision == before.revision:
            _raise_admission_failure(outcome.message)
        return outcome.task_id


def _raise_admission_failure(message: str) -> None:
    for fragment, code in _GATE_REFUSALS:
        if fragment in message:
            raise ControlError(code, message)
    raise PickAndPlaceError(PickAndPlaceErrorCode.INVALID_TARGET, message)
