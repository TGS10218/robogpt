"""Deterministic providers for local development and CI."""

import threading
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from rokey_p2.domain.models import AssetRef, DecisionDraft, Evidence, TraceContext
from rokey_p2.domain.pick_and_place import GraspCandidate, MotionStage, PickTarget
from rokey_p2.domain.review import ReviewItem, ReviewStatus, Rule
from rokey_p2.domain.robot import RobotCommand, RobotSnapshot
from rokey_p2.domain.voice import AudioRef, IntentDraft, VoiceTraceContext, VoiceTranscript
from rokey_p2.ports.pick_and_place import GraspPlan, GripperResult
from rokey_p2.ports.robot import CommandResult
from rokey_p2.ports.scan_3d_map import Scan3dMapOutcome


@dataclass(frozen=True, slots=True)
class FakeVisionProvider:
    evidence: tuple[Evidence, ...] = ()
    error: Exception | None = None

    async def analyze(
        self,
        asset: AssetRef,
        *,
        trace: TraceContext,
    ) -> Sequence[Evidence]:
        del asset, trace
        if self.error is not None:
            raise self.error
        return self.evidence


@dataclass(frozen=True, slots=True)
class FakeLLMProvider:
    draft: DecisionDraft
    error: Exception | None = None

    async def draft_decision(
        self,
        evidence: Sequence[Evidence],
        *,
        trace: TraceContext,
    ) -> DecisionDraft:
        del evidence, trace
        if self.error is not None:
            raise self.error
        return self.draft


@dataclass(frozen=True, slots=True)
class FakeSpeechToText:
    transcript: VoiceTranscript
    error: Exception | None = None

    async def transcribe(
        self,
        audio: AudioRef,
        *,
        trace: VoiceTraceContext,
    ) -> VoiceTranscript:
        del audio, trace
        if self.error is not None:
            raise self.error
        return self.transcript


@dataclass(frozen=True, slots=True)
class FakeIntentExtractor:
    draft: IntentDraft
    error: Exception | None = None

    async def extract(
        self,
        transcript: VoiceTranscript,
        *,
        trace: VoiceTraceContext,
    ) -> IntentDraft:
        del transcript, trace
        if self.error is not None:
            raise self.error
        return self.draft


@dataclass(frozen=True, slots=True)
class FakeChatResponder:
    text: str = "fake chat"

    async def reply(self, text: str, *, context: str = "") -> str:
        del text, context
        return self.text


@dataclass(slots=True)
class FakeRobotSafety:
    result: CommandResult = CommandResult(True, "fake emergency stop")
    calls: int = 0

    async def emergency_stop(self) -> CommandResult:
        self.calls += 1
        return self.result


@dataclass(slots=True)
class FakeProcessSupervisor:
    running: bool = False
    stop_result: CommandResult = CommandResult(True, "fake worker stopped")
    calls: list[str] | None = None

    def __post_init__(self) -> None:
        if self.calls is None:
            self.calls = []

    def is_managed_running(self, name: str) -> bool:
        assert self.calls is not None
        self.calls.append(f"alive:{name}")
        return self.running

    def stop(self, name: str) -> CommandResult:
        assert self.calls is not None
        self.calls.append(f"stop:{name}")
        if self.stop_result.ok:
            self.running = False
        return self.stop_result


@dataclass(slots=True)
class FakeScan3dMap:
    """In-process scan stand-in. Does not move an arm."""

    outcome: Scan3dMapOutcome = field(default_factory=lambda: Scan3dMapOutcome(ok=True))
    calls: int = 0

    async def run(self) -> Scan3dMapOutcome:
        self.calls += 1
        return self.outcome


@dataclass(slots=True)
class FakeContainerPower:
    """Compose robot-driver stand-in. ``missing`` is host-owned bringup."""

    state_name: str = "missing"
    start_result: CommandResult = CommandResult(True, "fake bringup started")
    stop_result: CommandResult = CommandResult(True, "fake bringup stopped")
    calls: list[str] | None = None

    def __post_init__(self) -> None:
        if self.calls is None:
            self.calls = []

    def container_state(self, name: str) -> str:
        assert self.calls is not None
        self.calls.append(f"state:{name}")
        return self.state_name

    def start(self, name: str) -> CommandResult:
        assert self.calls is not None
        self.calls.append(f"start:{name}")
        if self.start_result.ok:
            self.state_name = "running"
        return self.start_result

    def stop(self, name: str) -> CommandResult:
        assert self.calls is not None
        self.calls.append(f"stop:{name}")
        if self.stop_result.ok:
            self.state_name = "stopped"
        return self.stop_result


@dataclass(slots=True)
class FakeRobotControl:
    observed: RobotSnapshot = RobotSnapshot()
    result: CommandResult = CommandResult(True, "fake command accepted")
    commands: list[RobotCommand] = field(default_factory=list)

    async def snapshot(self) -> RobotSnapshot:
        return self.observed

    async def execute(self, command: RobotCommand) -> CommandResult:
        self.commands.append(command)
        return self.result


@dataclass(slots=True)
class FakeReviewQueueRepository:
    """In-memory queue honouring the same transition contract as the SQLite adapter."""

    items: dict[str, ReviewItem] = field(default_factory=dict)
    prepared: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def prepare(self) -> None:
        self.prepared = True

    def add(self, item: ReviewItem) -> None:
        with self.lock:
            if item.item_id in self.items:
                raise ValueError(f"review item {item.item_id!r} already exists")
            self.items[item.item_id] = item

    def get(self, item_id: str) -> ReviewItem | None:
        with self.lock:
            return self.items.get(item_id)

    def list(self, statuses: Collection[ReviewStatus] | None = None) -> tuple[ReviewItem, ...]:
        with self.lock:
            selected = [
                item for item in self.items.values() if statuses is None or item.status in statuses
            ]
        selected.sort(key=lambda item: (item.created_at, item.item_id))
        return tuple(selected)

    def transition(
        self,
        item_id: str,
        *,
        expected: Collection[ReviewStatus],
        to: ReviewStatus,
        updated_at: datetime,
        last_error: str | None = None,
        execution_message: str | None = None,
    ) -> ReviewItem | None:
        with self.lock:
            current = self.items.get(item_id)
            if current is None or current.status not in expected:
                return None
            updated = current.model_copy(
                update={
                    "status": to,
                    "updated_at": updated_at,
                    "last_error": last_error,
                    "execution_message": execution_message,
                }
            )
            self.items[item_id] = updated
            return updated

    def demote_accepted(self, *, updated_at: datetime, note: str) -> int:
        count = 0
        with self.lock:
            for item_id, item in list(self.items.items()):
                if item.status is ReviewStatus.ACCEPTED:
                    self.items[item_id] = item.model_copy(
                        update={
                            "status": ReviewStatus.NEEDS_RECONFIRM,
                            "updated_at": updated_at,
                            "last_error": note,
                        }
                    )
                    count += 1
        return count


@dataclass(slots=True)
class FakeRulesRepository:
    rules: dict[str, Rule] = field(default_factory=dict)
    prepared: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def prepare(self) -> None:
        self.prepared = True

    def add(self, rule: Rule) -> None:
        with self.lock:
            if rule.rule_id in self.rules:
                raise ValueError(f"rule {rule.rule_id!r} already exists")
            self.rules[rule.rule_id] = rule

    def list(self) -> tuple[Rule, ...]:
        with self.lock:
            rules = list(self.rules.values())
        return tuple(sorted(rules, key=lambda rule: (rule.created_at, rule.rule_id)))


# -- Pick & Place (ADR 0004 follow-up 6) ---------------------------------------


@dataclass(slots=True)
class FakeGraspPlanner:
    candidates_by_call: list[tuple[GraspCandidate, ...]] = field(default_factory=list)
    """One tuple per call; the last one repeats once the list runs out."""
    calls: list[tuple[PickTarget, float]] = field(default_factory=list)
    refusal_message: str = ""
    """Copied onto GraspPlan.message when this call returns no candidates."""

    async def candidates(self, target: PickTarget, *, max_age_ms: float) -> GraspPlan:
        self.calls.append((target, max_age_ms))
        if not self.candidates_by_call:
            return GraspPlan((), self.refusal_message)
        index = min(len(self.calls), len(self.candidates_by_call)) - 1
        items = self.candidates_by_call[index]
        if not items:
            return GraspPlan((), self.refusal_message)
        return GraspPlan(items, "")


@dataclass(slots=True)
class FakeMotionExecutor:
    fail_at: set[tuple[int, MotionStage]] = field(default_factory=set)
    """(1-based call index, stage) pairs that answer ok=False."""
    calls: list[tuple[str, MotionStage, str]] = field(default_factory=list)
    """(command_id, stage, candidate.detection_id) in call order."""
    grasp_z_offsets_m: list[float] = field(default_factory=list)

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
    ) -> CommandResult:
        del speed_ratio, accel_ratio, timeout_ms
        self.calls.append((command_id, stage, candidate.detection_id))
        self.grasp_z_offsets_m.append(grasp_z_offset_m)
        if (len(self.calls), stage) in self.fail_at:
            return CommandResult(False, f"fake move_line refused ({stage.value})")
        return CommandResult(True, f"fake move_line done ({stage.value})")

    @property
    def stages(self) -> list[MotionStage]:
        return [stage for _, stage, _ in self.calls]


@dataclass(slots=True)
class FakeGripper:
    preclose_result: GripperResult = GripperResult(True, "fake pre-close")
    echo_commanded_preclose_width: bool = True
    """When True and ``preclose_result.width_m`` is None, echo the command."""
    close_results: list[GripperResult] = field(default_factory=list)
    """Answers for successive `close` calls; the last one repeats."""
    open_result: GripperResult = GripperResult(True, "fake open", width_m=0.11)
    """`grip_detected` stays False here on purpose: an open gripper holds
    nothing, and a fake that reported otherwise would let a release-then-check
    bug through."""
    observations: list[GripperResult | None] = field(default_factory=list)
    """Queued `observe` replies. Empty → last close, or None if never closed."""
    calls: list[str] = field(default_factory=list)
    requested_force_n: list[float] = field(default_factory=list)
    """Close-path criterion. Not what a vendor driver would receive."""
    vendor_force_n: list[float | None] = field(default_factory=list)
    """Always None: #605 ⓑ does not send force to move_gripper."""
    _last_close: GripperResult | None = field(default=None, init=False)

    async def open(self) -> GripperResult:
        self.calls.append("open")
        return self.open_result

    async def preclose(self, *, width_m: float, force_n: float) -> GripperResult:
        self.requested_force_n.append(force_n)
        self.vendor_force_n.append(None)
        self.calls.append(f"preclose:{width_m:.3f}")
        result = self.preclose_result
        if self.echo_commanded_preclose_width and result.ok and result.width_m is None:
            return GripperResult(
                True,
                result.message,
                width_m=width_m,
                planned_width_m=width_m,
            )
        return result

    async def close(self, *, width_m: float, force_n: float) -> GripperResult:
        self.requested_force_n.append(force_n)
        self.vendor_force_n.append(None)
        self.calls.append(f"close:{width_m:.3f}")
        closes = sum(1 for c in self.calls if c.startswith("close"))
        if not self.close_results:
            # A successful close **holds** something. Leaving `grip_detected`
            # at its False default here would make the fake's happy path a
            # failure the real device does not have — the fake and the real
            # provider have to answer the same contract (review priority 4).
            result = GripperResult(
                True,
                "fake close",
                width_m=0.03,
                grip_detected=True,
                planned_width_m=width_m,
            )
        else:
            result = self.close_results[min(closes, len(self.close_results)) - 1]
        self._last_close = result
        return result

    async def observe(self) -> GripperResult | None:
        """Read without commanding. Does not call open, close, or motion."""

        self.calls.append("observe")
        if self.observations:
            return self.observations.pop(0)
        return self._last_close


@dataclass(slots=True)
class FakeRobotStateProbe:
    standby: bool = True
    calls: int = 0

    async def servo_on(self) -> bool:
        self.calls += 1
        return self.standby


@dataclass(slots=True)
class FakeReviewGate:
    requests: list[tuple[PickTarget, str, tuple[str, ...]]] = field(default_factory=list)

    async def request(self, *, target: PickTarget, summary: str, reasons: tuple[str, ...]) -> str:
        self.requests.append((target, summary, reasons))
        return f"review-{len(self.requests)}"


@dataclass(slots=True)
class FakeProgressSink:
    events: list[tuple[str, str, int | None, str]] = field(default_factory=list)
    """(kind, task_id, step, message)."""

    async def running(self, *, task_id: str, step: int, message: str) -> None:
        self.events.append(("running", task_id, step, message))

    async def failed(self, *, task_id: str, message: str) -> None:
        self.events.append(("failed", task_id, None, message))

    async def parked(self, *, task_id: str, message: str) -> None:
        self.events.append(("parked", task_id, None, message))

    async def finished(self, *, task_id: str, message: str) -> None:
        self.events.append(("finished", task_id, None, message))
