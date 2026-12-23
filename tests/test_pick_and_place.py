"""ADR 0004 follow-up 6: the Pick & Place state machine, with fakes only."""

import asyncio

import pytest

from rokey_p2.adapters.fake import (
    FakeGraspPlanner,
    FakeGripper,
    FakeMotionExecutor,
    FakeProgressSink,
    FakeReviewGate,
    FakeRobotControl,
    FakeRobotStateProbe,
)
from rokey_p2.application.pick_and_place import (
    TASK_PREFIX,
    AfterLiftVerifier,
    ParkWithoutQueue,
    PickAndPlaceUseCase,
    RuntimeStateProgress,
    SnapshotStandbyProbe,
    _measured_preclose_width_m,
    _preclose_clears_object,
    _preclose_width,
    _squeeze_width_m,
)
from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.domain.pick_and_place import (
    STEP_ORDER,
    GraspCandidate,
    MotionProfile,
    MotionStage,
    PickAndPlaceConfig,
    PickAndPlaceStep,
    PickTarget,
    TargetChooser,
    step_number,
)
from rokey_p2.domain.robot import (
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.ports.pick_and_place import GraspVerifyRequest, GripperResult
from rokey_p2.ports.robot import CommandResult

CONFIG = PickAndPlaceConfig(
    pre_grasp_offset_mm=100.0,
    pre_close_ratio=1.5,
    attempt_budget=2,
    speed_ratio=0.2,
    accel_ratio=0.2,
    max_age_ms=200.0,
    rg2_stroke_max_m=0.110,
    grip_force_n=20.0,
    motion_timeout_ms=20_000,
    # Where PLACE_ABOVE and PLACE go. A test value: the file ships `null` and
    # the rig has not decided (queue 46).
    place_pose_mm=(350.0, -100.0, 50.0),
    place_above_mm=30.0,
)

CONNECTED = RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.IDLE)

HAPPY_STAGES = [
    MotionStage.PRE_GRASP,
    MotionStage.GRASP,
    MotionStage.LIFT,
    MotionStage.PLACE_ABOVE,
    MotionStage.PLACE,
    MotionStage.RETRACT,
]


def candidate(
    detection_id: str,
    *,
    width_m: float = 0.04,
    quality: float = 0.9,
    strategy: str = "geometry-1d-pca-rg2",
    semantic_part: str = "",
    stamp_sec: int = 17,
    stamp_nanosec: int = 5,
) -> GraspCandidate:
    return GraspCandidate(
        frame_id="camera_color_optical_frame",
        stamp_sec=stamp_sec,
        stamp_nanosec=stamp_nanosec,
        detection_id=detection_id,
        label="bolt",
        position_m=(0.01, 0.02, 0.35),
        orientation_xyzw=(0.0, 0.0, 0.0, 1.0),
        width_m=width_m,
        quality=quality,
        strategy=strategy,
        semantic_part=semantic_part,
    )


def operator_target(detection_id: str = "det-1") -> PickTarget:
    return PickTarget(detection_id=detection_id, chosen_by=TargetChooser.OPERATOR)


class Harness:
    def __init__(
        self,
        *,
        candidates: list[tuple[GraspCandidate, ...]] | None = None,
        robot: RobotSnapshot = CONNECTED,
        standby: bool = True,
        runtime: RuntimeStateStore | None = None,
        config: PickAndPlaceConfig | None = None,
        cone_force_n: float | str | None = None,
    ) -> None:
        self.planner = FakeGraspPlanner(
            candidates_by_call=candidates if candidates is not None else [(candidate("det-1"),)]
        )
        self.motion = FakeMotionExecutor()
        self.gripper = FakeGripper()
        self.probe = FakeRobotStateProbe(standby=standby)
        self.review = FakeReviewGate()
        self.progress = FakeProgressSink()
        self.runtime = runtime or RuntimeStateStore()
        self.robot = FakeRobotControl(observed=robot)
        self.use_case = PickAndPlaceUseCase(
            config=config or CONFIG,
            planner=self.planner,
            motion=self.motion,
            gripper=self.gripper,
            probe=self.probe,
            review=self.review,
            progress=self.progress,
            robot=self.robot,
            runtime=self.runtime,
            cone_force_n=cone_force_n,
            id_factory=lambda: "req",
        )

    def run(self, target: PickTarget, **kwargs):
        return asyncio.run(self.use_case.run(target, **kwargs))

    def running_steps(self) -> list[str]:
        return [message for kind, _, _, message in self.progress.events if kind == "running"]


GRASP_ONLY = CONFIG.model_copy(update={"place_pose_mm": None})
WITH_HOME = CONFIG.model_copy(update={"home_after_place": True})


def test_grasp_observation_carries_the_chosen_candidate() -> None:
    planned = candidate("det-1", width_m=0.032, strategy="pca", semantic_part="handle")
    h = Harness(candidates=[(planned,)])

    h.run(operator_target())

    snap = h.use_case.grasp_snapshot()
    assert snap.status == "ready"
    assert snap.attempt == 1
    assert snap.force_n == CONFIG.grip_force_n
    assert snap.chosen is not None
    assert snap.chosen.width_m == 0.032
    assert snap.chosen.strategy == "pca"
    assert snap.chosen.semantic_part == "handle"
    dumped = snap.chosen.model_dump()
    assert "pose" not in dumped
    assert "position_m" not in dumped
    assert "orientation_xyzw" not in dumped


def test_close_uses_overlay_force_not_a_friction_cone() -> None:
    """#595 min_grip_force_n must not reach Gripper.close / move_gripper."""

    from pathlib import Path

    h = Harness()
    h.run(operator_target())
    assert "preclose:0.060" in h.gripper.calls
    assert h.gripper.calls.count("close:0.000") == 1
    assert "close:0.029" in h.gripper.calls
    assert h.gripper.requested_force_n == [
        CONFIG.grip_force_n,
        5.0,
        CONFIG.grip_force_n,
    ]
    assert h.gripper.vendor_force_n == [None, None, None]
    assert h.use_case.grasp_snapshot().force_n == CONFIG.grip_force_n

    root = Path(__file__).resolve().parents[1] / "src" / "rokey_p2"
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "min_grip_force_n" not in text, path
        if path.name != "pick_and_place.py":
            assert "grasp_force" not in text, path


def test_happy_path_moves_through_every_stage_in_order() -> None:
    h = Harness()

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 1
    assert outcome.task_id == TASK_PREFIX + "req"
    assert h.motion.stages == HAPPY_STAGES
    assert h.gripper.calls == ["preclose:0.060", "close:0.000", "close:0.029", "open"]
    assert h.running_steps() == [
        "plan",
        "approach",
        "pre_close",
        "descend",
        "grip",
        "lift",
        "transfer",
        "transfer",
        "release",
        "retract",
        "done",
    ]
    assert h.review.requests == []


def test_preclose_width_uses_the_configured_ratio() -> None:
    assert _preclose_width(0.040, ratio=1.5, stroke_max_m=0.110) == pytest.approx(0.060)


def test_preclose_width_never_opens_less_than_twelve_mm_past_the_target() -> None:
    """09-09: +5 mm left 1 mm effective. Same z succeeded at +12 mm (#641)."""

    assert _preclose_width(0.018, ratio=1.5, stroke_max_m=0.110) == pytest.approx(0.030)


def test_preclose_width_rejects_zero() -> None:
    with pytest.raises(ValueError, match="positive"):
        _preclose_width(0.0, ratio=1.5, stroke_max_m=0.110)


def test_squeeze_width_is_one_millimetre_tighter_than_the_probe() -> None:
    assert _squeeze_width_m(0.032) == pytest.approx(0.031)
    assert isinstance(_squeeze_width_m(0.001), str)
    assert isinstance(_squeeze_width_m(None), str)


def test_grip_probes_to_zero_then_squeezes_one_mm() -> None:
    """A too-wide vision opening must not be the close target."""

    h = Harness(candidates=[(candidate("wide", width_m=0.055),)])
    h.gripper.close_results = [
        GripperResult(True, "probe", width_m=0.032, grip_detected=True),
        GripperResult(True, "squeeze", width_m=0.031, grip_detected=True),
    ]

    outcome = h.run(operator_target())

    assert outcome.ok
    assert [c for c in h.gripper.calls if c.startswith("close")] == [
        "close:0.000",
        "close:0.031",
    ]
    assert h.gripper.requested_force_n[1:] == [5.0, CONFIG.grip_force_n]
    assert "close:0.055" not in h.gripper.calls


def test_worker_does_not_add_pad_clearance_or_a_virtual_pad_model() -> None:
    """09-09 contact probe: s(w)+3 mm as DESCEND back-off lifted the pads into air."""

    from pathlib import Path

    source = Path("src/rokey_p2/application/pick_and_place.py").read_text(encoding="utf-8")
    assert "_PAD_CLEARANCE_M" not in source
    assert "_preclose_pad_z_offset_m" not in source
    assert "39.3" not in source
    # Lesson 0909 §12: grep the callers. DESCEND is the only assignment in
    # `_execute`, and it is 0.0 — not pad travel, not a handle radius.
    execute = source.split("async def _execute", 1)[1].split("async def _move", 1)[0]
    assert execute.count("grasp_z_offset_m=") == 1
    assert "grasp_z_offset_m=0.0" in execute


def test_zero_target_width_is_refused_before_approach() -> None:
    h = Harness(candidates=[(candidate("unknown-width", width_m=0.0),)])

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert "refused before APPROACH" in outcome.message
    assert h.motion.calls == []
    assert h.gripper.calls == []


def test_preclose_happens_before_descend_without_offsetting_its_target(caplog) -> None:
    h = Harness(candidates=[(candidate("thin", width_m=0.018),)])

    with caplog.at_level("INFO", logger="rokey_p2.pick_and_place"):
        outcome = h.run(operator_target())

    assert outcome.ok
    assert h.gripper.calls[:3] == ["preclose:0.030", "close:0.000", "close:0.029"]
    assert h.motion.stages[:2] == [MotionStage.PRE_GRASP, MotionStage.GRASP]
    assert h.motion.grasp_z_offsets_m[0] == 0.0
    # DESCEND aims at the grasp point. The old linear model backed off 30-40 mm
    # here, and the pads rose with the TCP (09-09 contact probe).
    assert h.motion.grasp_z_offsets_m[1] == 0.0
    assert "PRE_CLOSE enter" in caplog.text
    assert "PRE_CLOSE complete" in caplog.text
    assert "measured_width_m=" in caplog.text


def test_preclose_overlaps_approach_then_descend_waits() -> None:
    """HTTP fly_in: fingers close during APPROACH. Not a blended MoveLine."""

    import time

    h = Harness(candidates=[(candidate("thin", width_m=0.018),)], config=GRASP_ONLY)
    inner_motion = h.motion
    inner_gripper = h.gripper
    marks: list[tuple[str, float]] = []

    class DelayedMotion:
        async def move_line(self, **kwargs):
            if kwargs["stage"] is MotionStage.PRE_GRASP:
                marks.append(("approach_start", time.perf_counter()))
                await asyncio.sleep(0.04)
                marks.append(("approach_end", time.perf_counter()))
            return await inner_motion.move_line(**kwargs)

        @property
        def stages(self):
            return inner_motion.stages

    class DelayedGripper:
        async def preclose(self, **kwargs):
            marks.append(("preclose_start", time.perf_counter()))
            await asyncio.sleep(0.04)
            marks.append(("preclose_end", time.perf_counter()))
            return await inner_gripper.preclose(**kwargs)

        async def open(self, **kwargs):
            return await inner_gripper.open(**kwargs)

        async def close(self, **kwargs):
            return await inner_gripper.close(**kwargs)

        async def observe(self):
            return await inner_gripper.observe()

        @property
        def calls(self):
            return inner_gripper.calls

    h.use_case.motion = DelayedMotion()
    h.use_case.gripper = DelayedGripper()

    assert h.run(operator_target(), motion_profile=MotionProfile.FLY_IN).ok
    events = {name: t for name, t in marks}
    assert events["preclose_start"] < events["approach_end"]
    assert events["approach_start"] < events["preclose_end"]
    assert inner_motion.stages[:2] == [MotionStage.PRE_GRASP, MotionStage.GRASP]
    assert inner_gripper.calls[:3] == ["preclose:0.030", "close:0.000", "close:0.029"]


def test_fly_in_mode_finishes_preclose_before_approach() -> None:
    """YAML/ROKEY_FLY_IN: no gripper dwell after APPROACH. DESCEND still waits W3."""

    import time

    fly = GRASP_ONLY.model_copy(update={"fly_in_mode": True})
    h = Harness(candidates=[(candidate("thin", width_m=0.018),)], config=fly)
    inner_motion = h.motion
    inner_gripper = h.gripper
    marks: list[tuple[str, float]] = []

    class DelayedMotion:
        async def move_line(self, **kwargs):
            if kwargs["stage"] is MotionStage.PRE_GRASP:
                marks.append(("approach_start", time.perf_counter()))
                await asyncio.sleep(0.02)
                marks.append(("approach_end", time.perf_counter()))
            return await inner_motion.move_line(**kwargs)

        @property
        def stages(self):
            return inner_motion.stages

        @property
        def grasp_z_offsets_m(self):
            return inner_motion.grasp_z_offsets_m

    class DelayedGripper:
        async def preclose(self, **kwargs):
            marks.append(("preclose_start", time.perf_counter()))
            await asyncio.sleep(0.02)
            marks.append(("preclose_end", time.perf_counter()))
            return await inner_gripper.preclose(**kwargs)

        async def open(self, **kwargs):
            return await inner_gripper.open(**kwargs)

        async def close(self, **kwargs):
            return await inner_gripper.close(**kwargs)

        async def observe(self):
            return await inner_gripper.observe()

        @property
        def calls(self):
            return inner_gripper.calls

    h.use_case.motion = DelayedMotion()
    h.use_case.gripper = DelayedGripper()

    assert h.run(operator_target()).ok
    events = {name: t for name, t in marks}
    assert events["preclose_end"] <= events["approach_start"]
    assert inner_motion.stages[:2] == [MotionStage.PRE_GRASP, MotionStage.GRASP]
    assert inner_motion.grasp_z_offsets_m[1] == 0.0
    assert inner_gripper.calls[:3] == ["preclose:0.030", "close:0.000", "close:0.029"]


def test_fly_in_does_not_flatten_descend_or_invent_a_blend_radius() -> None:
    from pathlib import Path

    source = Path("src/rokey_p2/application/pick_and_place.py").read_text(encoding="utf-8")
    worker = Path("ros2/rokey_p2_task/rokey_p2_task/worker.py").read_text(encoding="utf-8")
    assert "vertical_world_approach" not in source
    assert "vertical_world_approach" not in worker
    assert "blend_radius" not in source
    assert "fly_in_mode" in source


def test_measured_preclose_width_does_not_move_descend() -> None:
    h = Harness(candidates=[(candidate("thin", width_m=0.018),)])
    h.gripper.echo_commanded_preclose_width = False
    h.gripper.preclose_result = GripperResult(True, "fake pre-close", width_m=0.060)

    assert h.run(operator_target()).ok
    assert h.motion.grasp_z_offsets_m[1] == 0.0


def test_unmeasured_preclose_never_descends() -> None:
    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.echo_commanded_preclose_width = False
    h.gripper.preclose_result = GripperResult(True, "no feedback")

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert h.motion.stages == [MotionStage.PRE_GRASP]
    assert h.gripper.calls == ["preclose:0.060", "open"]
    reasons = " ".join(h.review.requests[-1][2])
    assert "no measured width" in reasons
    assert "no measured width" in h.use_case.grasp_snapshot().last_error_message


def test_non_positive_measured_preclose_never_descends() -> None:
    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.echo_commanded_preclose_width = False
    h.gripper.preclose_result = GripperResult(True, "empty reading", width_m=0.0)

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert h.motion.stages == [MotionStage.PRE_GRASP]
    assert h.gripper.calls == ["preclose:0.060", "open"]
    reasons = " ".join(h.review.requests[-1][2])
    assert "positive finite" in reasons
    assert "positive finite" in h.use_case.grasp_snapshot().last_error_message


def test_preclose_narrower_than_the_object_never_descends() -> None:
    """Audit F4: 40 mm object with 5 mm measured opening must not DESCEND."""

    h = Harness(candidates=[(candidate("wide", width_m=0.040),)])
    h.gripper.echo_commanded_preclose_width = False
    h.gripper.preclose_result = GripperResult(True, "too narrow", width_m=0.005)

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert h.motion.stages == [MotionStage.PRE_GRASP]
    assert MotionStage.GRASP not in h.motion.stages
    assert h.gripper.calls == ["preclose:0.060", "open"]
    reasons = " ".join(h.review.requests[-1][2])
    assert "narrower than the object" in reasons
    assert "narrower than the object" in h.use_case.grasp_snapshot().last_error_message


def test_preclose_clears_object_helper() -> None:
    _preclose_clears_object(measured_m=0.060, object_width_m=0.040)
    with pytest.raises(ValueError, match="narrower than the object"):
        _preclose_clears_object(measured_m=0.005, object_width_m=0.040)


def test_descend_failure_retreats_along_the_approach_axis() -> None:
    """Wrist/workspace refuse on DESCEND: open, then tool−Z RETRACT, not LIFT."""

    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.motion.fail_at = {(2, MotionStage.GRASP)}

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 2
    assert h.motion.stages[:3] == [
        MotionStage.PRE_GRASP,
        MotionStage.GRASP,
        MotionStage.RETRACT,
    ]
    assert h.motion.stages[3] is MotionStage.PRE_GRASP
    assert h.motion.calls[0][2] == "a" and h.motion.calls[3][2] == "b"
    assert "open" in h.gripper.calls
    assert MotionStage.LIFT not in h.motion.stages[:3]


def test_measured_preclose_width_helper_refuses_absent_and_non_finite() -> None:
    with pytest.raises(ValueError, match="no measured width"):
        _measured_preclose_width_m(GripperResult(True, "ok"))
    with pytest.raises(ValueError, match="positive finite"):
        _measured_preclose_width_m(GripperResult(True, "ok", width_m=float("nan")))
    assert _measured_preclose_width_m(GripperResult(True, "ok", width_m=0.06)) == pytest.approx(
        0.06
    )


def test_preclose_command_precedes_descend_motion() -> None:
    timeline: list[str] = []

    class OrderedMotion(FakeMotionExecutor):
        async def move_line(self, **kwargs):  # type: ignore[override]
            timeline.append(f"move:{kwargs['stage'].value}")
            return await super().move_line(**kwargs)

    class OrderedGripper(FakeGripper):
        async def preclose(self, *, width_m: float, force_n: float) -> GripperResult:
            timeline.append("gripper:pre_close")
            return await super().preclose(width_m=width_m, force_n=force_n)

    h = Harness()
    h.motion = OrderedMotion()
    h.gripper = OrderedGripper()
    h.use_case.motion = h.motion
    h.use_case.gripper = h.gripper

    assert h.run(operator_target()).ok
    assert timeline.index("move:pre_grasp") < timeline.index("gripper:pre_close")
    assert timeline.index("gripper:pre_close") < timeline.index("move:grasp")


def test_preclose_failure_never_descends() -> None:
    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.preclose_result = GripperResult(False, "position command refused")

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert h.motion.stages == [MotionStage.PRE_GRASP]
    assert h.gripper.calls == ["preclose:0.060", "open"]


def test_preclose_failure_with_failed_reopen_stops_without_retry() -> None:
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.gripper.preclose_result = GripperResult(False, "position command refused")
    h.gripper.open_result = GripperResult(False, "open command refused")

    outcome = h.run(operator_target())

    assert not outcome.ok and outcome.attempts == 1
    assert h.gripper.calls == ["preclose:0.060", "open"]
    assert "did not reopen" in outcome.message


def test_null_place_stops_after_lift_and_does_not_open_the_gripper() -> None:
    """Step 1 is grasp-only. Inventing a place coordinate is how 09-08 happened."""

    h = Harness(config=GRASP_ONLY)

    outcome = h.run(operator_target())

    assert outcome.ok
    assert h.motion.stages == [MotionStage.PRE_GRASP, MotionStage.GRASP, MotionStage.LIFT]
    assert h.gripper.calls == ["preclose:0.060", "close:0.000", "close:0.029"]
    assert "transfer" not in h.running_steps()
    assert "release" not in h.running_steps()
    assert h.running_steps()[-1] == "done"


def test_step_numbers_follow_the_documented_order() -> None:
    h = Harness()
    h.run(operator_target())

    numbers = [step for kind, _, step, _ in h.progress.events if kind == "running"]
    assert numbers == sorted(numbers)
    assert numbers[0] == step_number(PickAndPlaceStep.PLAN) == 0
    assert numbers[-1] == step_number(PickAndPlaceStep.DONE) == len(STEP_ORDER) - 1


def test_command_ids_are_unique_and_carry_the_task_id() -> None:
    h = Harness()
    h.run(operator_target())

    ids = [command_id for command_id, _, _ in h.motion.calls]
    assert len(set(ids)) == len(ids)
    assert all(command_id.startswith(TASK_PREFIX + "req:1:") for command_id in ids)


def test_config_carries_into_every_move_line() -> None:
    calls: list[dict] = []

    class Recording(FakeMotionExecutor):
        async def move_line(self, **kwargs):  # type: ignore[override]
            calls.append(kwargs)
            return await super().move_line(**kwargs)

    h = Harness()
    h.motion = Recording()
    h.use_case.motion = h.motion
    h.run(operator_target())

    assert calls and all(
        c["speed_ratio"] == 0.2 and c["accel_ratio"] == 0.2 and c["timeout_ms"] == 20_000
        for c in calls
    )


# -- gates -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("robot", "standby", "reason"),
    [
        (RobotSnapshot(link=RobotLinkStatus.DISCONNECTED), True, "not connected"),
        (RobotSnapshot(link=RobotLinkStatus.STALE), True, "stale"),
        (
            RobotSnapshot(link=RobotLinkStatus.CONNECTED, motion=RobotMotionStatus.MOVING),
            True,
            "moving",
        ),
        (CONNECTED, False, "servo"),
    ],
)
def test_gate_refuses_without_any_motion(robot: RobotSnapshot, standby: bool, reason: str) -> None:
    h = Harness(robot=robot, standby=standby)

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert reason in outcome.message
    assert h.motion.calls == [] and h.gripper.calls == [] and h.planner.calls == []
    assert h.progress.events == []


def test_gate_refuses_when_runtime_is_busy() -> None:
    runtime = RuntimeStateStore()
    asyncio.run(runtime.mark_running(task_id="other"))
    h = Harness(runtime=runtime)

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED and "not idle" in outcome.message
    assert h.motion.calls == []


@pytest.mark.parametrize(
    "status", [RuntimeStatus.RUNNING, RuntimeStatus.STOPPING, RuntimeStatus.FAILED]
)
@pytest.mark.parametrize("empty_target", [False, True])
def test_refused_request_preserves_the_existing_task(status, empty_target) -> None:
    async def scenario():
        runtime = RuntimeStateStore()
        await runtime.mark_running(task_id="pick_and_place:active", step=4, message="lift")
        if status is RuntimeStatus.STOPPING:
            await runtime.mark_stopping(message="operator requested stop")
        elif status is RuntimeStatus.FAILED:
            await runtime.mark_failed(message="release failed; object may be held")
        before = await runtime.snapshot()
        h = Harness(runtime=runtime)
        # The old fake sink only collected events, hiding the actual overwrite.
        h.use_case.progress = RuntimeStateProgress(runtime)
        target = PickTarget(chosen_by=TargetChooser.OPERATOR) if empty_target else operator_target()
        outcome = await h.use_case.run(target, request_id="rejected")
        assert not outcome.ok and outcome.task_id == "pick_and_place:rejected"
        assert await runtime.snapshot() == before  # includes revision, step and failure reason
        assert h.planner.calls == [] and h.motion.calls == [] and h.gripper.calls == []

    asyncio.run(scenario())


def test_disconnected_admission_does_not_publish_a_task_failure() -> None:
    async def scenario():
        h = Harness(robot=RobotSnapshot(link=RobotLinkStatus.DISCONNECTED))
        h.use_case.progress = RuntimeStateProgress(h.runtime)
        before = await h.runtime.snapshot()
        outcome = await h.use_case.run(operator_target())
        assert not outcome.ok
        assert await h.runtime.snapshot() == before

    asyncio.run(scenario())


def test_servo_probe_is_asked_every_run() -> None:
    h = Harness()
    h.run(operator_target())
    assert h.probe.calls == 1


def test_empty_target_is_refused_before_touching_anything() -> None:
    h = Harness()
    outcome = h.run(PickTarget(chosen_by=TargetChooser.OPERATOR))
    assert outcome.step is PickAndPlaceStep.FAILED
    assert h.probe.calls == 0 and h.planner.calls == []


# -- PLAN --------------------------------------------------------------------


def test_candidates_wider_than_rg2_stroke_are_dropped() -> None:
    wide = candidate("wide", width_m=0.15, quality=0.99)
    narrow = candidate("narrow", width_m=0.04, quality=0.5)
    h = Harness(candidates=[(wide, narrow)])

    outcome = h.run(operator_target())

    assert outcome.ok
    assert {det for _, _, det in h.motion.calls} == {"narrow"}


def test_no_feasible_candidate_fails_without_motion() -> None:
    h = Harness(candidates=[(candidate("wide", width_m=0.2),)])

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert "refused before APPROACH" in outcome.message
    assert h.motion.calls == []
    snap = h.use_case.grasp_snapshot()
    assert snap.status == "empty"
    assert snap.chosen is None
    assert snap.last_error_code == "no_feasible_candidate"
    assert "refused before APPROACH" in snap.last_error_message


def test_vision_refusal_message_reaches_last_error_message() -> None:
    h = Harness(candidates=[()])
    h.planner.refusal_message = "depth 품질 부족"

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert outcome.message == "depth 품질 부족"
    snap = h.use_case.grasp_snapshot()
    assert snap.status == "empty"
    assert snap.last_error_code == "no_feasible_candidate"
    assert snap.last_error_message == "depth 품질 부족"
    assert h.motion.calls == []


def test_filtered_candidates_do_not_use_a_stale_refusal_message() -> None:
    h = Harness(candidates=[(candidate("wide", width_m=0.2),)])
    h.planner.refusal_message = "depth 품질 부족"

    outcome = h.run(operator_target())

    assert "refused before APPROACH" in outcome.message
    assert "depth 품질 부족" not in outcome.message
    assert "refused before APPROACH" in h.use_case.grasp_snapshot().last_error_message


def test_candidates_dropped_by_the_width_gate_say_so() -> None:
    """The node answered; this side removed them. Repeating the node's silence
    would point the operator at the wrong component."""

    h = Harness(candidates=[(candidate("wide", width_m=0.2),)])

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert "refused before APPROACH" in outcome.message
    assert h.review.requests == []


def test_unstamped_candidates_are_dropped_before_approach() -> None:
    """`(0, 0)` is unset, not 1970. Fake motion does not know that."""

    unstamped = candidate("no-stamp", stamp_sec=0, stamp_nanosec=0)
    stamped = candidate("stamped", quality=0.4)
    h = Harness(candidates=[(unstamped, stamped)])

    outcome = h.run(operator_target())

    assert outcome.ok
    assert {det for _, _, det in h.motion.calls} == {"stamped"}


def test_only_unstamped_candidates_fail_without_motion() -> None:
    h = Harness(candidates=[(candidate("no-stamp", stamp_sec=0, stamp_nanosec=0),)])

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert "refused before APPROACH" in outcome.message
    assert h.motion.calls == []
    assert h.gripper.calls == []


def test_plan_passes_max_age_from_config() -> None:
    h = Harness()
    h.run(operator_target())
    assert h.planner.calls[0][1] == CONFIG.max_age_ms


# -- approval (decision 3) ---------------------------------------------------


def test_automatic_target_is_parked_in_review_without_motion() -> None:
    h = Harness()
    target = PickTarget(label="bolt", chosen_by=TargetChooser.AUTOMATIC)

    outcome = h.run(target)

    assert outcome.step is PickAndPlaceStep.NEEDS_REVIEW
    assert outcome.review_item_id == "review-1"
    assert h.motion.calls == [] and h.gripper.calls == []
    assert h.review.requests[0][0] == target
    assert h.progress.events[-1] == ("parked", TASK_PREFIX + "req", None, "needs_review:review-1")


def test_operator_target_needs_no_approval() -> None:
    h = Harness()
    h.run(operator_target())
    assert h.review.requests == []


def test_approved_reentry_replans_from_fresh_observation() -> None:
    first = (candidate("old"),)
    second = (candidate("new"),)
    h = Harness(candidates=[first, second])
    target = PickTarget(label="bolt", chosen_by=TargetChooser.AUTOMATIC)

    parked = h.run(target)
    assert parked.step is PickAndPlaceStep.NEEDS_REVIEW

    outcome = h.run(target, approved=True)

    assert outcome.ok
    assert len(h.planner.calls) == 2
    assert {det for _, _, det in h.motion.calls} == {"new"}


# -- retry budget (decision 4) -----------------------------------------------


def test_failed_approach_retries_with_next_candidate() -> None:
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.motion.fail_at = {(1, MotionStage.PRE_GRASP)}

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 2
    assert h.motion.calls[0][2] == "a" and h.motion.calls[1][2] == "b"
    assert h.motion.calls[1][0].startswith(TASK_PREFIX + "req:2:")


def test_budget_exhausted_parks_in_review() -> None:
    h = Harness(candidates=[(candidate("a"), candidate("b"), candidate("c"))])
    h.motion.fail_at = {(1, MotionStage.PRE_GRASP), (2, MotionStage.PRE_GRASP)}

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.NEEDS_REVIEW and outcome.attempts == 2
    assert len(h.motion.calls) == 2  # budget 2, third candidate never tried
    assert "attempt budget exhausted" in h.review.requests[0][1]
    snap = h.use_case.grasp_snapshot()
    assert snap.status == "ready"
    assert snap.last_error_code == "attempt_budget_exhausted"
    assert snap.chosen is not None
    assert snap.chosen.detection_id == "b"


def test_grip_without_width_feedback_lets_go_and_retries() -> None:
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.gripper.close_results = [
        GripperResult(True, "closed but no feedback", width_m=None),
        GripperResult(True, "closed", width_m=0.03, grip_detected=True),
    ]

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 2
    assert h.gripper.calls[:5] == [
        "preclose:0.060",
        "close:0.000",
        "open",
        "preclose:0.060",
        "close:0.000",
    ]
    # attempt 1: pre_grasp, grasp, retract ; attempt 2: full happy path
    assert h.motion.stages[:3] == [MotionStage.PRE_GRASP, MotionStage.GRASP, MotionStage.RETRACT]
    assert h.motion.stages[3:] == HAPPY_STAGES


def test_failure_with_object_possibly_held_does_not_retry() -> None:
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.motion.fail_at = {(3, MotionStage.LIFT)}

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED and outcome.attempts == 1
    assert "lift" in outcome.message
    assert len(h.motion.calls) == 3
    assert h.review.requests == []
    snap = h.use_case.grasp_snapshot()
    assert snap.chosen is not None
    assert snap.chosen.detection_id == "a"


def test_failed_retract_after_bad_grip_stops_everything() -> None:
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.gripper.close_results = [GripperResult(False, "no object", width_m=None)]
    h.motion.fail_at = {(3, MotionStage.RETRACT)}

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert len(h.motion.calls) == 3


# -- decision 5: RuntimeSnapshot is the progress channel ---------------------


def test_runtime_state_progress_writes_task_id_step_and_message() -> None:
    store = RuntimeStateStore()
    h = Harness(runtime=store)
    h.use_case.progress = RuntimeStateProgress(store)

    outcome = h.run(operator_target())

    snapshot = asyncio.run(store.snapshot())
    assert outcome.ok
    # A finished run releases the runtime: IDLE, with step DONE and message
    # "done" left in place so the screen can render 완료 (PickPlaceProgress).
    assert snapshot.status is RuntimeStatus.IDLE
    assert snapshot.task_id == TASK_PREFIX + "req"
    assert snapshot.step == step_number(PickAndPlaceStep.DONE)
    assert snapshot.message == "done"


def test_done_releases_the_runtime_for_the_next_click() -> None:
    """Until 09-10 a successful run left the store RUNNING, so the next click and
    `home` answered 409 and the only exit was the safe-stop sequence."""

    store = RuntimeStateStore()
    h = Harness(runtime=store, candidates=[(candidate("a"),), (candidate("b"),)])
    h.use_case.progress = RuntimeStateProgress(store)

    first = h.run(operator_target())
    second = h.run(operator_target())

    assert first.ok and second.ok
    assert len(h.planner.calls) == 2  # the second run passed the IDLE gate
    assert asyncio.run(store.snapshot()).status is RuntimeStatus.IDLE


def test_empty_plan_frees_the_runtime_for_the_next_click() -> None:
    store = RuntimeStateStore()
    h = Harness(runtime=store, candidates=[(), (candidate("det-1"),)])
    h.use_case.progress = RuntimeStateProgress(store)

    first = h.run(operator_target())
    after_plan = asyncio.run(store.snapshot())
    assert not first.ok
    assert first.step is PickAndPlaceStep.FAILED
    assert after_plan.status is RuntimeStatus.IDLE
    assert "no feasible grasp candidate" in after_plan.message
    assert h.use_case.grasp_snapshot().last_error_code == "no_feasible_candidate"

    second = h.run(operator_target())
    assert second.ok
    assert asyncio.run(store.snapshot()).status is RuntimeStatus.IDLE


def test_runtime_state_progress_marks_failed_and_stays_failed() -> None:
    """A failure after the arm moved still latches FAILED. That is the claim
    FAILED exists to make: the robot is somewhere nobody planned."""

    store = RuntimeStateStore()
    h = Harness(runtime=store, candidates=[(candidate("a"),)])
    h.use_case.progress = RuntimeStateProgress(store)
    h.motion.fail_at = {(3, MotionStage.LIFT)}

    h.run(operator_target())

    snapshot = asyncio.run(store.snapshot())
    assert snapshot.status is RuntimeStatus.FAILED
    assert "lift" in snapshot.message


def test_config_has_no_defaults() -> None:
    with pytest.raises(ValueError):
        PickAndPlaceConfig(pre_grasp_offset_mm=100.0)  # type: ignore[call-arg]


# -- 큐 47: 빈 손이 GRIP 을 통과하던 자리 ---------------------------------------


def test_an_empty_close_does_not_pass_grip() -> None:
    """The defect this PR exists for.

    An empty close on this gripper reads 10.2~10.5 mm — a real number, not
    None. The old judgment was `grip.width_m is None`, so an empty hand passed
    GRIP and the arm went on to LIFT, TRANSFER and RELEASE, reporting success
    at every step. `gripper.py` had already been fixed to catch this at the
    device; the verdict had nowhere to travel until `GripperResult` carried it.
    """

    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.close_results = [
        GripperResult(True, "closed", width_m=0.0102, grip_detected=False),
    ]

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert MotionStage.LIFT not in h.motion.stages, "the arm lifted an empty hand"
    assert MotionStage.PLACE not in h.motion.stages
    # The width is in the review item, which is where a person reads it — the
    # outcome message is the budget summary.
    reasons = " ".join(h.review.requests[-1][2])
    assert "10.2 mm" in reasons and "nothing held" in reasons


def test_an_empty_close_lets_go_before_backing_off() -> None:
    # Same recovery as any other failed grip: open, retract, try the next
    # candidate. Leaving the fingers closed would carry a closed gripper into
    # the next approach.
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.gripper.close_results = [
        GripperResult(True, "closed", width_m=0.0105, grip_detected=False),
        GripperResult(True, "closed", width_m=0.032, grip_detected=True),
    ]

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 2
    assert h.gripper.calls[:5] == [
        "preclose:0.060",
        "close:0.000",
        "open",
        "preclose:0.060",
        "close:0.000",
    ]


def test_a_width_alone_is_not_a_grip() -> None:
    # The three refusals are different messages because the operator does
    # something different about each: a failed command, a silent device, and a
    # gripper that closed on air.
    from rokey_p2.application.pick_and_place import _grip_refusal

    assert _grip_refusal(GripperResult(False, "modbus write failed")) == "modbus write failed"
    assert (
        _grip_refusal(GripperResult(True, "ok", width_m=None)) == "gripper gave no width feedback"
    )
    assert "nothing held" in _grip_refusal(
        GripperResult(True, "ok", width_m=0.0103, grip_detected=False)
    )
    assert _grip_refusal(GripperResult(True, "ok", width_m=0.032, grip_detected=True)) is None


def test_grip_detected_defaults_to_not_established() -> None:
    """An adapter that forgets the field reports "no grip", never "held".

    The safe direction is releasing something we are holding, not lifting an
    empty hand and calling it done.
    """

    assert GripperResult(True, "ok", width_m=0.032).grip_detected is False


def test_the_fake_gripper_answers_the_same_contract_as_the_device() -> None:
    # Review priority 4: a fake whose happy path omits `grip_detected` would
    # make every test fail in a way the real device does not, and the reflex
    # would be to loosen the judgment rather than fix the fake.
    fake = FakeGripper()
    result = asyncio.run(fake.close(width_m=0.04, force_n=20.0))
    assert result.grip_detected is True
    assert asyncio.run(fake.open()).grip_detected is False


def test_the_busy_budget_covers_the_slowest_measured_close() -> None:
    """`max_busy_reads` and this judgment ship together (작전 문항 3).

    M17 measured a full stroke at 7.0 s at 5 N plus ~0.5 s of dead time. The
    old 40 x 50 ms = 2.0 s would have failed a correct grip as `busy did not
    clear`, and shipping the two separately would have produced exactly that
    for however long they were apart.
    """

    import importlib.util
    import sys
    from pathlib import Path as _Path

    path = (
        _Path(__file__).resolve().parents[1]
        / "ros2"
        / "rokey_p2_robot"
        / "rokey_p2_robot"
        / "gripper.py"
    )
    spec = importlib.util.spec_from_file_location("rokey_p2_robot_gripper", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    assert module.MAX_BUSY_READS * 0.05 >= 7.5


# -- #438: 실패한 파지를 놓지 못하면 다음 후보로 가지 않는다 ---------------------


def test_a_release_that_fails_after_a_bad_grip_stops_the_run() -> None:
    """The comment said "if even that fails, stop here"; the code did not look.

    `await self.gripper.open()` in the failure branch dropped its result, so a
    gripper that would not open still ran RETRACT and then approached the next
    candidate — **while possibly holding the first object.** Same file, twenty
    lines down, the RELEASE path reads its result and stops. Success path
    watched, failure path not (review priority 10).
    """

    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.gripper.close_results = [GripperResult(True, "closed", width_m=0.0102, grip_detected=False)]
    h.gripper.open_result = GripperResult(False, "modbus write failed")

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert h.gripper.calls == [
        "preclose:0.060",
        "close:0.000",
        "open",
    ], "it tried the next candidate anyway"
    assert MotionStage.RETRACT not in h.motion.stages, "it backed off while possibly holding"
    reasons = " ".join(h.review.requests[-1][2]) if h.review.requests else outcome.message
    assert "did not release" in reasons


def test_the_release_failure_leads_the_reason() -> None:
    # Two things went wrong and they are not equally important: a grip that did
    # not take is the ordinary outcome of this branch, and fingers that will
    # not open is what changes what happens next.
    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.close_results = [GripperResult(True, "closed", width_m=0.0102, grip_detected=False)]
    h.gripper.open_result = GripperResult(False, "modbus write failed")

    outcome = h.run(operator_target())

    text = outcome.message
    assert text.index("did not release") < text.index("nothing held")


def test_a_release_that_works_still_retries_the_next_candidate() -> None:
    # The recovery path is unchanged when it actually recovers: let go, back
    # off, try the next candidate.
    h = Harness(candidates=[(candidate("a"), candidate("b"))])
    h.gripper.close_results = [
        GripperResult(True, "closed", width_m=0.0102, grip_detected=False),
        GripperResult(True, "closed", width_m=0.032, grip_detected=True),
    ]

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 2
    assert h.gripper.calls[:5] == [
        "preclose:0.060",
        "close:0.000",
        "open",
        "preclose:0.060",
        "close:0.000",
    ]


def test_snapshot_standby_probe_is_true_only_for_state_one() -> None:
    robot = FakeRobotControl(observed=RobotSnapshot(robot_state=1))
    assert asyncio.run(SnapshotStandbyProbe(robot=robot).servo_on()) is True
    robot.observed = RobotSnapshot(robot_state=None)
    assert asyncio.run(SnapshotStandbyProbe(robot=robot).servo_on()) is False
    robot.observed = RobotSnapshot(robot_state=3)
    assert asyncio.run(SnapshotStandbyProbe(robot=robot).servo_on()) is False


def test_park_without_queue_does_not_invent_a_robot_command() -> None:
    item_id = asyncio.run(
        ParkWithoutQueue().request(
            target=operator_target(),
            summary="attempt budget exhausted",
            reasons=("two failures",),
        )
    )
    assert item_id.startswith("pnp-park:")
    assert "attempt budget" in item_id


# -- BE-3: LIFT 뒤 GraspVerifier ----------------------------------------------


def test_unwired_verifier_skips_observe_and_finishes_after_lift() -> None:
    h = Harness(config=GRASP_ONLY)

    outcome = h.run(operator_target())

    assert outcome.ok
    assert h.use_case.verifier is None
    assert "observe" not in h.gripper.calls
    assert h.use_case.grasp_snapshot().last_error_code == ""


def test_observe_none_skips_verify_and_is_not_an_empty_hand() -> None:
    h = Harness(config=GRASP_ONLY)
    h.use_case.verifier = AfterLiftVerifier()
    h.gripper.observations = [None]

    outcome = h.run(operator_target())

    assert outcome.ok
    assert "observe" in h.gripper.calls
    assert h.use_case.grasp_snapshot().last_error_code == ""
    assert MotionStage.LIFT in h.motion.stages


def test_empty_gripper_after_lift_does_not_try_the_next_candidate() -> None:
    h = Harness(config=GRASP_ONLY, candidates=[(candidate("a"), candidate("b"))])
    h.use_case.verifier = AfterLiftVerifier()
    h.gripper.observations = [
        GripperResult(True, "empty after lift", width_m=0.0102, grip_detected=False),
    ]

    outcome = h.run(operator_target())

    assert not outcome.ok
    snap = h.use_case.grasp_snapshot()
    assert snap.last_error_code == "empty_gripper_after_lift"
    assert [c for c in h.gripper.calls if c.startswith("close")] == ["close:0.000", "close:0.029"]
    assert "b" not in [detection_id for _, _, detection_id in h.motion.calls]
    assert h.robot.commands == []


def test_width_mismatch_after_lift_does_not_try_the_next_candidate() -> None:
    h = Harness(config=GRASP_ONLY, candidates=[(candidate("a"), candidate("b"))])
    h.use_case.verifier = AfterLiftVerifier()
    h.gripper.observations = [
        GripperResult(
            True,
            "held",
            width_m=0.08,
            grip_detected=True,
            width_matches=False,
            planned_width_m=0.04,
        ),
    ]

    outcome = h.run(operator_target())

    assert not outcome.ok
    assert h.use_case.grasp_snapshot().last_error_code == "width_mismatch"
    assert [c for c in h.gripper.calls if c.startswith("close")] == ["close:0.000", "close:0.029"]
    assert h.robot.commands == []


def test_after_lift_stale_wins_over_width_mismatch() -> None:
    result = asyncio.run(
        AfterLiftVerifier().after_lift(
            GraspVerifyRequest(
                detection_id="det-1",
                stamp_sec=17,
                stamp_nanosec=5,
                planned_width_m=0.04,
                measured_width_m=0.08,
                grip_detected=True,
                width_matches=False,
                observation_stale=True,
            )
        )
    )
    assert result.ok is False
    assert result.code == "verify_stale"


def test_pre_lift_width_mismatch_retries_the_next_close() -> None:
    h = Harness(config=GRASP_ONLY, candidates=[(candidate("a"), candidate("b"))])
    h.gripper.close_results = [
        GripperResult(True, "probed", width_m=0.032, grip_detected=True),
        GripperResult(
            True,
            "squeezed",
            width_m=0.040,
            grip_detected=True,
            width_matches=False,
            planned_width_m=0.031,
        ),
        GripperResult(True, "probed", width_m=0.032, grip_detected=True),
        GripperResult(True, "squeezed", width_m=0.031, grip_detected=True),
    ]
    seen: list[str] = []

    class Spy(FakeProgressSink):
        async def running(self, *, task_id: str, step: int, message: str) -> None:
            seen.append(h.use_case.grasp_snapshot().last_error_code)
            await super().running(task_id=task_id, step=step, message=message)

    spy = Spy()
    h.progress = spy
    h.use_case.progress = spy

    outcome = h.run(operator_target())

    assert outcome.ok and outcome.attempts == 2
    assert [c for c in h.gripper.calls if c.startswith("close")] == [
        "close:0.000",
        "close:0.031",
        "close:0.000",
        "close:0.031",
    ]
    assert "width_mismatch" in seen
    assert h.use_case.grasp_snapshot().last_error_code == ""


def test_empty_close_is_not_named_width_mismatch() -> None:
    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.close_results = [
        GripperResult(
            True,
            "closed",
            width_m=0.0102,
            grip_detected=False,
            width_matches=False,
        ),
    ]

    h.run(operator_target())

    assert h.use_case.grasp_snapshot().last_error_code != "width_mismatch"
    assert MotionStage.LIFT not in h.motion.stages


def test_fake_observe_does_not_open_or_close() -> None:
    fake = FakeGripper()
    asyncio.run(fake.close(width_m=0.04, force_n=20.0))
    observed = asyncio.run(fake.observe())
    assert fake.calls == ["close:0.040", "observe"]
    assert observed is not None
    assert observed.grip_detected is True


def test_safe_profile_is_the_default_and_precloses_after_approach() -> None:
    timeline: list[str] = []

    class OrderedMotion(FakeMotionExecutor):
        async def move_line(self, **kwargs):  # type: ignore[override]
            timeline.append(f"move:{kwargs['stage'].value}")
            return await super().move_line(**kwargs)

    class OrderedGripper(FakeGripper):
        async def preclose(self, *, width_m: float, force_n: float) -> GripperResult:
            timeline.append("gripper:pre_close")
            return await super().preclose(width_m=width_m, force_n=force_n)

    h = Harness()
    h.motion = OrderedMotion()
    h.gripper = OrderedGripper()
    h.use_case.motion = h.motion
    h.use_case.gripper = h.gripper

    assert h.run(operator_target()).ok
    assert timeline.index("move:pre_grasp") < timeline.index("gripper:pre_close")
    assert timeline.index("gripper:pre_close") < timeline.index("move:grasp")


def test_fly_in_precloses_while_approach_is_in_flight() -> None:
    order: list[str] = []

    class SlowMotion(FakeMotionExecutor):
        async def move_line(self, **kwargs):  # type: ignore[override]
            order.append(f"start:{kwargs['stage'].value}")
            if kwargs["stage"] is MotionStage.PRE_GRASP:
                await asyncio.sleep(0.05)
            order.append(f"end:{kwargs['stage'].value}")
            return await super().move_line(**kwargs)

    class MarkGripper(FakeGripper):
        async def preclose(self, *, width_m: float, force_n: float) -> GripperResult:
            order.append("preclose")
            return await super().preclose(width_m=width_m, force_n=force_n)

    h = Harness()
    h.motion = SlowMotion()
    h.gripper = MarkGripper()
    h.use_case.motion = h.motion
    h.use_case.gripper = h.gripper

    assert h.run(operator_target(), motion_profile=MotionProfile.FLY_IN).ok
    assert order.index("start:pre_grasp") < order.index("preclose")
    assert order.index("preclose") < order.index("end:pre_grasp")
    assert order.index("end:pre_grasp") < order.index("start:grasp")
    assert h.motion.grasp_z_offsets_m[1] == 0.0


def test_fly_in_preclose_failure_waits_for_approach_and_never_descends() -> None:
    h = Harness(candidates=[(candidate("a"),)])
    h.gripper.preclose_result = GripperResult(False, "position command refused")

    outcome = h.run(operator_target(), motion_profile=MotionProfile.FLY_IN)

    assert not outcome.ok
    assert h.motion.stages == [MotionStage.PRE_GRASP]
    assert h.gripper.calls == ["preclose:0.060", "open"]


# -- place scenario: home after release (09-10) ------------------------------


def test_home_after_place_sends_the_allowlist_home_and_waits_for_standby() -> None:
    """Captured plate pose → PLACE_ABOVE → PLACE → RELEASE → RETRACT → HOME → DONE.

    `home` is the same allowlist command the web button sends, issued through
    the RobotControl port (the policy gate would refuse while RUNNING). DONE
    waits for the standby probe, not for the `home` result alone.
    """

    h = Harness(config=WITH_HOME)

    outcome = h.run(operator_target())

    assert outcome.ok
    assert h.motion.stages == HAPPY_STAGES  # home is not a MotionStage
    assert [command.kind for command in h.robot.commands] == [RobotCommandKind.HOME]
    assert h.robot.commands[0].command_id == TASK_PREFIX + "req:1:home"
    assert h.running_steps()[-3:] == ["retract", "home", "done"]
    assert h.gripper.calls[-1] == "open"  # released before the arm went home
    assert h.probe.calls >= 4  # the gate once, then the standby wait polled


def test_home_is_not_sent_unless_configured() -> None:
    h = Harness()  # CONFIG: place set, home_after_place False

    outcome = h.run(operator_target())

    assert outcome.ok
    assert h.robot.commands == []
    assert "home" not in h.running_steps()


def test_grasp_only_never_homes_even_when_asked() -> None:
    h = Harness(config=GRASP_ONLY.model_copy(update={"home_after_place": True}))

    outcome = h.run(operator_target())

    assert outcome.ok
    assert h.robot.commands == []
    assert h.running_steps()[-2:] == ["lift", "done"]


def test_a_refused_home_after_release_is_final() -> None:
    h = Harness(config=WITH_HOME)
    h.robot.result = CommandResult(False, "another motion command is already in flight")

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert "already in flight" in outcome.message
    assert h.progress.events[-1][0] == "failed"  # object released, arm not home: not idle


def test_a_home_that_never_reaches_standby_is_final() -> None:
    class GateThenMoving:
        calls = 0

        async def servo_on(self) -> bool:
            self.calls += 1
            return self.calls == 1  # STANDBY for the gate, then moving forever

    h = Harness(config=WITH_HOME.model_copy(update={"motion_timeout_ms": 1500}))
    h.use_case.probe = GateThenMoving()

    outcome = h.run(operator_target())

    assert outcome.step is PickAndPlaceStep.FAILED
    assert "did not settle to STANDBY" in outcome.message
    assert [command.kind for command in h.robot.commands] == [RobotCommandKind.HOME]
