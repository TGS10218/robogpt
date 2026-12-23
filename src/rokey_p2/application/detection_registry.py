"""Keep a `detection_id` resolvable for as long as a person's click takes.

Why this exists
    `detection_id` is `"<sec>.<nanosec>:<index>"` (`mapper.py`) — a **stamp and a
    row number inside one frame**, not a name for an object. Detection publishes
    at about 29 Hz, so any id stops existing roughly 34 ms after it appears,
    while a click reaching `POST` takes hundreds. Without something holding the
    frames, a request naming an id would fail every time, for every object —
    not only for the flickering ones.

    This is the smallest thing that closes that gap: the arrays the web plane
    already receives, kept for a stated window, indexed by id.

**The id still means what it meant.** It is a row address that is *resolvable*
for a while — it is not an object identity, and two ids from different frames
naming the same wrench are still two ids. Do not read it as a tracker handle.

Fail-closed, on purpose
    An id that is unknown or past the window is **refused**. It is never
    answered with the nearest or the newest detection. Substituting one turns
    "the operator picked this" into "the system picked something like it", and
    `chosen_by=OPERATOR` — which skips the approval queue — would then be
    resting on a guess.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from rokey_p2.schemas.robot import DetectionArrayResponse, DetectionResponse


class DetectionLookupError(LookupError):
    """The id names nothing this registry can still answer for."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


CODE_UNKNOWN = "detection_unknown"
"""No frame in the window carried that id — a typo, a restart, or an id from
before the window."""

CODE_EXPIRED = "detection_expired"
"""The id was seen, and the window has since passed it. Retryable by clicking
again: the object is still there, the row address is not."""

_DETECTION_HZ = 30.0
"""Published rate of `/rokey/detections` on this rig (M13b ~29.9 Hz)."""

_CAPACITY_SLACK_FRAMES = 30
"""One extra second so TTL expiry wins over eviction."""


def frames_to_cover_ttl(ttl_s: float) -> int:
    """How many frames keep `ttl_s` the tighter bound at `_DETECTION_HZ`.

    For a 3 s TTL this is 120 frames (90 at 30 Hz plus one second of slack).
    09-09 web clicks came back `detection_unknown` while
    `ROKEY_DETECTION_TTL_SECONDS` was 60 and capacity was a hardcoded 90 —
    TTL decides *registry* freshness; this must not quietly become the
    tighter of the two (#641). Aligned depth on the vision node is a
    different budget (`CLICK_LOOKBACK_S`); PLAN `max_age_ms` is capped there.
    """

    if not math.isfinite(ttl_s) or ttl_s <= 0.0:
        raise ValueError("ttl_s must be a positive finite number")
    return max(1, math.ceil(ttl_s * _DETECTION_HZ) + _CAPACITY_SLACK_FRAMES)


@dataclass(frozen=True, slots=True)
class ResolvedDetection:
    """One detection, with the frame it came from and how old that frame is."""

    detection: DetectionResponse
    array: DetectionArrayResponse
    age_s: float


@dataclass(slots=True)
class DetectionRegistry:
    """The last few detection frames, addressable by `detection_id`.

    `ttl_s` has **no default**. How long a click takes to arrive is a measured
    property of this system, not a number to pick here — the same reason
    `PickAndPlaceConfig` ships without defaults. The composition root states it
    or the feature does not run.

    Age is measured against **this process's own clock**, taken when the frame
    arrived. Not the header stamp: that is the camera's clock, and comparing it
    to ours is the mismatch the grasp contract refuses to judge across. What
    this window answers is "did the click come soon after the frame", and both
    ends of that are ours.
    """

    ttl_s: float
    capacity: int | None = None
    """**Frames**, not detections. `None` sizes the buffer from `ttl_s` so
    the TTL stays the tighter bound.

    Counting ids instead would make the window depend on how many objects the
    camera sees: at k detections per frame it would hold `capacity / k` frames,
    so three objects on the desk (k ≈ 3.7 measured on 09-08) would shrink a
    three-second window to under one. The TTL decides freshness; this only
    bounds memory, and it must not quietly become the tighter of the two."""

    clock: Callable[[], float] = time.monotonic
    _frames: OrderedDict[int, tuple[DetectionArrayResponse, float]] = field(
        default_factory=OrderedDict, init=False
    )
    _index: dict[str, int] = field(default_factory=dict, init=False)
    _next_key: int = field(default=0, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    """`remember` runs on the ROS executor thread and `resolve` on an API
    thread. Without this, `forget_expired` iterating while a frame arrives is
    `RuntimeError: dictionary changed size during iteration`."""

    def __post_init__(self) -> None:
        if self.capacity is None:
            self.capacity = frames_to_cover_ttl(self.ttl_s)
        elif self.capacity < 1:
            raise ValueError("capacity must be a positive number of frames")

    def remember(self, array: DetectionArrayResponse) -> None:
        """Take one published frame. Called from wherever detections arrive."""

        arrived = self.clock()
        with self._lock:
            key = self._next_key
            self._next_key += 1
            self._frames[key] = (array, arrived)
            for detection in array.detections:
                self._index[detection.detection_id] = key
            while len(self._frames) > self.capacity:
                evicted, _ = self._frames.popitem(last=False)
                self._drop_index_for(evicted)

    def _drop_index_for(self, key: int) -> None:
        """Forget the ids of one frame — but not ones a later frame re-used.

        Two frames can carry the same id only if the stamp repeats, which the
        source does not do; the guard costs nothing and keeps eviction from
        deleting a live entry if it ever does.
        """

        stale = [item for item, owner in self._index.items() if owner == key]
        for item in stale:
            del self._index[item]

    def resolve(self, detection_id: str) -> ResolvedDetection:
        """The detection that id named, or raise. Never a substitute."""

        with self._lock:
            key = self._index.get(detection_id)
            entry = None if key is None else self._frames.get(key)
        if entry is None:
            raise DetectionLookupError(
                CODE_UNKNOWN, f"no observed detection {detection_id!r} is on record"
            )
        array, arrived = entry
        age_s = self.clock() - arrived
        if age_s > self.ttl_s:
            # Not "use the newest instead": the operator pointed at a thing on a
            # frame, and a different frame's row is a different claim.
            raise DetectionLookupError(
                CODE_EXPIRED,
                f"detection {detection_id!r} is {age_s:.3f}s old, past the {self.ttl_s:g}s window",
            )
        for detection in array.detections:
            if detection.detection_id == detection_id:
                return ResolvedDetection(detection=detection, array=array, age_s=age_s)
        raise DetectionLookupError(  # pragma: no cover - index and frame cannot disagree
            CODE_UNKNOWN, f"frame no longer carries {detection_id!r}"
        )

    def forget_expired(self) -> int:
        """Drop what the window has passed. Returns how many went.

        Nothing depends on this being called — `resolve` checks age itself — but
        a long-running process should not keep frames nobody can use.
        """

        now = self.clock()
        with self._lock:
            expired = [
                key for key, (_, arrived) in self._frames.items() if now - arrived > self.ttl_s
            ]
            for key in expired:
                del self._frames[key]
                self._drop_index_for(key)
        return len(expired)
