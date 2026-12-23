"""When a motion is over, judged from joint positions. No rclpy.

ADR 0005 「W3 채택」 (2026-09-05 13:35, 임재범) settled *what* to wait for and
*what to watch*: not the call returning (W1), not a target being reached (W2),
but **movement stopping**, seen in `/dsr01/joint_states` `position` — the
controller's own publication, which does not pass through our `observe()` or
the adapter's revision cache.

This module is that judgment with the ROS parts removed. The node feeds it
samples; it answers one of five states and never guesses.

Why "no movement yet" is not "arrived"
    `amovel` returns before the arm starts, and the arm keeps standing still
    for a while after. Feeding those samples to a plain "positions stopped
    changing" rule declares the motion finished **before it began** — the same
    false completion `move_home` produced in #479, rebuilt in W3's shape. So
    the watcher will not settle until it has seen the arm move at least once,
    and never seeing it move is its own failure (`never_moved`), not success.

Why a single sample cannot decide this
    **Adjacent samples do not separate a moving arm from a stopped one.** The
    09-08 W3 recordings measured both sides over 55 minutes:

        stationary, adjacent difference   max  0.000148026°  (J4, 778/330,809)
        moving 0.379 °/s, adjacent diff   min  0.000000065°

    The moving *minimum* is smaller than the stationary *maximum*, so no
    per-sample threshold exists that gets both right. The cause is sample
    jitter: intervals ran 1.89~18.23 ms, and a short interval during motion
    produces a near-zero step.

    An earlier reading of a 341.9 s window found adjacent positions
    bit-identical in 34,191 of 34,193 pairs and concluded "changed at all"
    would do. **That window was too short.** The J4 toggle is one fixed
    quantum, and over 55 minutes it appears every 4.2 s — 40x more often than
    that window suggested. The conclusion was drawn from a quiet stretch, not a
    quiet signal.

Why movement is measured from an anchor
    Each sample is compared with **the last position the arm was judged to have
    moved to**, not with the sample before it, and not with a sample a fixed
    window back. Three rules were tried; only this one survives both facts.

        adjacent, exact        `current != previous`
                               **A stopped arm rings.** The first supervised
                               `move_line` logged 252 changes over 5.1 s of
                               decay, and an exact comparison never clears one
                               — the verdict came 5.1 s late (5.4 s of travel
                               reported as 10.6 s). That is the failure this
                               judgment meets every time it runs.
                               A parked arm shows the same shape more slowly:
                               781 gaps, median 20 ms, 89.2% under 200 ms,
                               longest cluster 3390 ms, so it reads as "still
                               moving" for up to 3.59 s. Widening the window
                               makes both worse: a longer window swallows more
                               of a cluster.

        adjacent, thresholded  Kills the toggles, and goes blind to slow
                               motion: 0.010 °/s covers 0.0010° in 100 ms,
                               under a 0.002° threshold, so a **moving** arm
                               reads as arrived. That failure the exact
                               comparison never had.

        window, cumulative     Better, but the same blind spot one octave down:
                               accumulation stops at the window edge, so
                               anything slower than threshold ÷ window duration
                               is still invisible. A 200 ms window hides
                               0.010 °/s.

        anchor, cumulative     Noise never accumulates — a toggle is one
                               quantum from the anchor however often it flips.
                               Motion does, so nothing is lost to clustering
                               and nothing to the window edge. This is the one
                               implemented.

    **"The last sample looks the same" and "the arm is where it was" are
    different questions.** Only the second one is safe to answer "arrived" to.

There is still a floor, and it is not a bug in the comparison
    Whatever the shape, declaring "stopped" means waiting `T` and requiring
    less than `Δ` of travel in it — so **any motion slower than `Δ / T` is
    indistinguishable from stopped over that horizon.** Anchoring does not
    remove this; it only stops noise from eating into `T`.

        settle window   Δ = 0.002°      Δ = 0.000148° (the noise limit)
          100 ms          0.0200 °/s      0.00148 °/s
          200 ms          0.0100 °/s      0.00074 °/s
          500 ms          0.0040 °/s      0.00030 °/s
        1000 ms           0.0020 °/s      0.00015 °/s

    `slowest_detectable` computes it for whatever pair is configured, and the
    settle message carries the number, because **the value that decides whether
    a creeping arm reads as arrived should not have to be worked out from two
    other parameters.** Choose the pair so this sits below the slowest motion
    the arm can be commanded to make; the floor cannot go under the noise
    column without the toggles coming back.

    For scale, measured: over 100 ms a stationary arm covers at most 0.000148°
    and the slowest motion tested (0.379 °/s) covers 0.022499°. That 152x is
    comfort about the *tested* speeds, not about the floor.

Why the window counts samples and not seconds
    If the publisher stops, `position` stops changing, and a rule that waits a
    wall-clock duration calls that "arrived" — the failure ADR 0005 warns about
    twice. So settling is counted in samples actually received, and a gap wider
    than the stream's measured worst is `stream_stale`, which is a refusal, not
    an arrival. Measured 09-08 over 341.9 s: gaps min 6.7, median 10.0, 99 %
    10.1, **max 13.3 ms** (a 40 s slice of the same bag gave 12.3 — the wider
    window is the one to use, and that recording was still being written when
    it was read, so the worst may grow).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum


class MotionState(StrEnum):
    WAITING = "waiting"
    """Command sent, the arm has not moved yet. Not a failure: the arm took
    0.42 s to start on `home` (M9-d) and this budget is the caller's."""

    MOVING = "moving"
    NEVER_MOVED = "never_moved"
    """The start budget passed with no change on any joint. The command did not
    take, and reporting that as an arrival is the #479 failure."""

    SETTLED = "settled"
    TIMED_OUT = "timed_out"
    STREAM_STALE = "stream_stale"
    """A gap wider than the stream's worst. The arm may be anywhere; what is
    known is that we stopped being told."""


@dataclass(frozen=True, slots=True)
class StopWindow:
    """How long "not moving" has to last, and what a live stream looks like.

    **No defaults.** `settled_samples` is the width of the displacement window
    in samples — at ~10 ms spacing, 20 samples is 200 ms. It is not a count of
    consecutive unchanged samples any more; see the module docstring for why
    per-sample comparison was abandoned. The composition root states it or
    `move_line` does not run — the same rule as `depth_scale` and
    `GripThresholds`.

    `max_gap_s` belongs to the stream, not to this file, so the caller states
    it too.

    **13.3 ms is an observation, not a threshold.** It is the widest gap seen
    in one 341.9 s recording, and setting the parameter to exactly that leaves
    no room at all: one DDS or scheduler hiccup at 14 ms trips `stream_stale`
    during a perfectly normal move. Then the refusal path — which stops the arm
    — becomes the ordinary path rather than the exception. Pick a value above
    the measurement with margin for the jitter this stream has not been
    measured for; the number here is what the stream *did*, not what it may do.
    """

    settled_samples: int
    max_gap_s: float
    max_displacement: float
    """How far a joint may travel across the window and still count as stopped.

    **Same unit as the samples** — `/dsr01/joint_states` publishes radians, so
    this is radians. The measurements below are in degrees because that is how
    they were recorded; the node converts once, where the parameter is read.

    What 09-08 measured (`inbox/주제/마스터PC-작업기록/`
    `2026-09-08_1413_W3-모션4회-정지시험-감속-Δ실측.md`):

        T_stop                58 ms at a 2e-4°/sample threshold
                              98 ms if the threshold drops to the noise floor
                              — T_stop is a function of the threshold, not a
                              constant. 58 ms is the 2e-4 figure
        stationary floor      0.000148026° (J4), one fixed quantum, 778 times
                              in 330,809 pairs — 4.24 s apart on average. The
                              *shortest* interval between two of them has not
                              been extracted, so how close together they can
                              land is still unknown
        moving 0.379 °/s      0.022499° per 100 ms, minimum
        suggested threshold   0.002° per 100 ms — 13x over the floor, 11x under
                              the slowest motion tested
        sample gap, MOVING    median 9.99, min 1.89, max 18.23 ms (2,700)
        dead time             102 ms, request to first joint movement, timed
                              inside an rclpy client (15:13). An earlier 549 ms
                              was mostly `ros2 service call` starting up and
                              was withdrawn rather than written down
        slowest joint         0.2815 °/s (J4) at the minimum commandable
                              speed_ratio 0.05 — 28.2x above the floor a 20
                              sample / 0.002° pair produces

    **`max_gap_s` takes the 18.23 ms figure, not the 13.3 ms one.** 13.3 came
    from a *parked* recording, and this parameter guards a *move* — the arm
    running is when the stream is busiest and the gaps widest. Sizing a
    motion-time guard from stationary data is how a guard trips on the ordinary
    case, and the ordinary case here ends in a MoveStop.

    **What the pair does not cover, and it is the path a move actually takes:
    after the arm stops, it rings.** The first supervised `move_line` logged
    252 position changes over **5.1 s** of decay, 0.000098~0.000239°, with the
    gaps between them widening 10 → 20 → 40 → 90 → 220 ms. An exact comparison
    never clears that, so the verdict landed 5.1 s late — 5.4 s of travel
    reported as 10.6 s. A 0.002° threshold sits **8.4x above the ring** and
    clears it in about 50 ms.

    That ring, not the idle clustering measured over 55 parked minutes, is what
    this judgment meets in service. The two are different arms: one had been
    standing for the better part of an hour, the other had just stopped moving.
    The parked analysis was withdrawn by the person who ran it for exactly that
    reason, and it is kept here because knowing which of the two a number came
    from is the whole difference between the figures above.

    It also means a caller's `timeout_ms` has to budget **travel plus
    settling**, not travel alone.

    No default, like the other two: the numbers above are what this arm did on
    one day at one speed, not a constant of the system. Their source is
    `ros2/rokey_p2_bringup/config/default.yaml`, which carries the same figures
    next to the values themselves.
    """

    def slowest_detectable(self, sample_period_s: float) -> float:
        """Motion slower than this reads as stopped, in units per second.

        `max_displacement / (settled_samples * sample_period_s)`. Same unit as
        the samples, so radians per second when fed `/dsr01/joint_states`.

        Exposed rather than left implicit: it is the number that decides
        whether a creeping arm is reported as arrived, and it is not either
        parameter — it is their ratio.
        """

        if sample_period_s <= 0.0:
            raise ValueError("sample_period_s must be positive")
        return self.max_displacement / (self.settled_samples * sample_period_s)

    def __post_init__(self) -> None:
        if self.settled_samples < 1:
            raise ValueError("settled_samples must be at least 1")
        if not (self.max_gap_s > 0.0):
            raise ValueError("max_gap_s must be positive")
        if not (self.max_displacement > 0.0):
            # Zero would mean "any quantisation toggle is movement", which the
            # 55-minute recording shows happening every 4.2 s while parked.
            raise ValueError("max_displacement must be positive")


def needs_halt(state: MotionState) -> bool:
    """Whether an ending leaves the arm moving, so the caller must stop it.

    `amovel` returns before the motion starts and the arm travels to the target
    on its own. So every ending except two means "we stopped being able to
    judge", not "the motion stopped":

    - `SETTLED` — the arm stopped on its own. Nothing to send.
    - `NEVER_MOVED` — it never left the spot. A MoveStop would halt a motion
      that does not exist.

    Written as an explicit set rather than `state is not SETTLED` so that a new
    state added later has to be classified. Defaulting an unclassified ending
    to "no halt needed" is how an arm gets left running.
    """

    if state not in set(MotionState):  # pragma: no cover - StrEnum keeps this closed
        raise ValueError(f"unclassified motion state {state!r}")
    return state not in {MotionState.SETTLED, MotionState.NEVER_MOVED}


@dataclass(slots=True)
class MotionWatcher:
    """Feed it joint positions; ask it whether the motion is over.

    Deliberately not a timer: every transition is driven by a sample, so a test
    plays a recorded frame sequence and a stalled stream is visible as an
    absent sample rather than as a clock the test has to fake.
    """

    window: StopWindow
    start_budget_s: float
    """How long the arm may stand still before the command counts as not taken.
    Also stated by the caller: `home` started in 0.42 s (M9-d) and `movel` at
    the slowest allowed ratio has not been measured."""

    timeout_s: float
    state: MotionState = field(default=MotionState.WAITING, init=False)
    settled_at_s: float | None = field(default=None, init=False)
    detail: str = field(default="", init=False)
    _anchor: tuple[float, ...] | None = field(default=None, init=False)
    """The last position the arm was judged to have moved to.

    Every sample is measured against this, not against the sample before it.
    That is the whole difference: a quantisation toggle stays one quantum from
    the anchor however many times it flips, while a real motion — however slow
    — walks away from it and eventually crosses the threshold."""

    _unmoved: int = field(default=0, init=False)
    _samples: int = field(default=0, init=False)
    _previous_at_s: float | None = field(default=None, init=False)
    _started_at_s: float | None = field(default=None, init=False)

    @property
    def finished(self) -> bool:
        return self.state not in {MotionState.WAITING, MotionState.MOVING}

    def observe(self, positions: Sequence[float], at_s: float) -> MotionState:
        """One `/dsr01/joint_states` sample. Returns the state after it."""

        if self.finished:
            return self.state
        current = tuple(float(value) for value in positions)
        if self._started_at_s is None:
            self._started_at_s = at_s

        if self._previous_at_s is not None:
            gap = at_s - self._previous_at_s
            if gap > self.window.max_gap_s:
                # Not "still settling": between these two samples the arm was
                # unobserved, and an unobserved arm is not a stopped arm.
                return self._end(
                    MotionState.STREAM_STALE,
                    f"joint_states gap {gap * 1000:.1f} ms exceeds the "
                    f"{self.window.max_gap_s * 1000:.1f} ms worst",
                )
        self._previous_at_s = at_s
        self._samples += 1

        if self._anchor is None:
            self._anchor = current
            return self._deadlines(at_s)

        travelled = max(abs(new - old) for old, new in zip(self._anchor, current, strict=False))
        if travelled > self.window.max_displacement:
            # Moved. The anchor follows, so the next comparison measures from
            # where the arm actually is rather than from where it started.
            self._anchor = current
            self.state = MotionState.MOVING
            self._unmoved = 0
            return self._deadlines(at_s)

        if self.state is MotionState.WAITING:
            # Standing still before the first movement is the dead time, not
            # settling. Counting it here is how a watcher reports "arrived"
            # while the arm has not left the spot.
            return self._deadlines(at_s)

        self._unmoved += 1
        if self._unmoved >= self.window.settled_samples:
            self.settled_at_s = at_s
            floor = self.window.slowest_detectable(self._mean_period(at_s))
            return self._end(
                MotionState.SETTLED,
                f"{self._unmoved} samples within {self.window.max_displacement:.3e} "
                f"of the last position the arm moved to; motion under "
                f"{floor:.3e}/s would have looked the same",
            )
        return self._deadlines(at_s)

    def _mean_period(self, at_s: float) -> float:
        """Average spacing of the samples actually received, for the floor.

        Taken from this run rather than assumed: the stream ran 1.89~18.23 ms
        during motion, and a floor computed from a nominal 10 ms would describe
        a stream nobody saw.
        """

        assert self._started_at_s is not None
        elapsed = at_s - self._started_at_s
        return elapsed / self._samples if elapsed > 0.0 and self._samples else 0.01

    def _deadlines(self, at_s: float) -> MotionState:
        assert self._started_at_s is not None
        elapsed = at_s - self._started_at_s
        if self.state is MotionState.WAITING and elapsed > self.start_budget_s:
            return self._end(
                MotionState.NEVER_MOVED,
                f"no joint moved within {self.start_budget_s:g}s of the command",
            )
        if elapsed > self.timeout_s:
            return self._end(MotionState.TIMED_OUT, f"still moving after {self.timeout_s:g}s")
        return self.state

    def _end(self, state: MotionState, detail: str) -> MotionState:
        self.state = state
        self.detail = detail
        return state
