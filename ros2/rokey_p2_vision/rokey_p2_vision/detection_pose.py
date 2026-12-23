"""`GetDetectionPose` decisions, without rclpy: which detection, which frame, how fresh.

`pose.py` already turns a bbox plus depth into a point. What was missing is
everything around that call, and each piece exists to stop a specific way of
answering confidently with the wrong number.

**One detection or none.** The `.srv` says it: "zero matches or two or more
matches are success=false — do not pick an instance arbitrarily". Two bolts on
the bench and a request for "bolt" is a question the caller has to narrow with
`detection_id`; answering with the first one sends the gripper to whichever the
detector happened to list first.

**Depth from the same frame as the detection.** Colour and aligned depth arrive
as separate messages. Pairing the newest of each would combine a bbox from one
instant with distances from another, which reads as a plausible point exactly
when the scene is moving — the moment it matters. Frames are cached by stamp
and only an exact match answers.

**A stale frame is refused, not scaled down.** `max_age_ms` is the caller's
budget; the node has its own default for `0`. An old pose is not a slightly
worse pose, it is a position the object has already left.

**`depth_scale` has no default here.** RFC 0001 §depth: it is not in
`CameraInfo`, and 0.001 must not be assumed. Without the parameter the service
answers `success=false` rather than returning metres that are silently
millimetres, or the reverse.
"""

from __future__ import annotations

import copy
import math
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_MAX_AGE_MS = 200.0
"""Freshness budget when the request asks for 0.

RFC 0001 §2-4 budgets 150-200ms for the whole capture-to-response path. This is
the upper end of that, not a new number: a pose older than the pipeline's own
budget cannot be part of a fresh answer.
"""

FRAME_CACHE_SIZE = 8
"""How many stamps to keep. Small on purpose.

At ~30Hz this is a quarter second — enough that a request arriving right after
a frame still finds it, far too little to answer from a frame the caller would
consider old. A large cache would turn "the stamps matched" into an
accident rather than evidence that the two messages describe one instant.
"""

CLICK_LOOKBACK_S = 3.0
"""Click window the *depth* cache is sized for, in seconds.

`DetectionRegistry` sizes itself from `ROKEY_DETECTION_TTL_SECONDS` because a
detection array is cheap. Aligned depth is not: a 60 s TTL would be gigabytes.
The node therefore keeps a fixed window. PLAN freshness must not be widened
past this number, or the request passes stale-checks and then misses the cache.
"""

CLICK_LOOKBACK_HZ = 30.0
"""Published rate used to turn `CLICK_LOOKBACK_S` into a frame count.

Same number as `detection_registry._DETECTION_HZ`. The two packages cannot
import each other (vision image vs web-api image); a coupling test pins them.
"""

CLICK_LOOKBACK_SLACK_FRAMES = 30
"""One extra second so TTL expiry at 3 s wins over frame-count eviction at 30 Hz."""


def click_lookback_frames(
    window_s: float = CLICK_LOOKBACK_S,
    *,
    hz: float = CLICK_LOOKBACK_HZ,
    slack_frames: int = CLICK_LOOKBACK_SLACK_FRAMES,
) -> int:
    """How many stamps keep `window_s` the tighter bound at `hz`."""

    if not math.isfinite(window_s) or window_s <= 0.0:
        raise ValueError("window_s must be a positive finite number")
    if not math.isfinite(hz) or hz <= 0.0:
        raise ValueError("hz must be a positive finite number")
    if slack_frames < 0:
        raise ValueError("slack_frames must be non-negative")
    return max(1, math.ceil(window_s * hz) + slack_frames)


CLICK_LOOKBACK_FRAMES = click_lookback_frames()
"""How many detection+depth stamps the *node* keeps for a click.

`FRAME_CACHE_SIZE` stays 8: GetDetectionPose's unit tests still pin that span.
The node constructs `FrameCache(size=CLICK_LOOKBACK_FRAMES)` so a click can
reopen a frame from the 3 s window. This is `ceil(3 s × 30 Hz) + 30` slack —
the same formula `frames_to_cover_ttl` uses — not a second copy of a hardcoded
90 that drifted from the registry.
"""


@dataclass(frozen=True, slots=True)
class Stamp:
    """A ROS time as a hashable key. Stamp 0 is not an observation."""

    sec: int
    nanosec: int

    @property
    def nanoseconds(self) -> int:
        return self.sec * 1_000_000_000 + self.nanosec

    @property
    def is_unset(self) -> bool:
        return self.sec == 0 and self.nanosec == 0


@dataclass(frozen=True, slots=True)
class DepthFrame:
    """Aligned depth and the colour intrinsics that describe the same instant."""

    depth: Any
    intrinsics: Mapping[str, Any]


class FrameCache:
    """Depth and CameraInfo, matched by exact stamp.

    Two messages carrying the same stamp came from one capture. Anything looser
    — nearest stamp, newest of each — pairs a bbox with distances measured at
    another instant, and the error grows with how fast the scene is moving.
    """

    __slots__ = ("_depth", "_info", "_size")

    def __init__(self, size: int = FRAME_CACHE_SIZE) -> None:
        self._size = size
        self._depth: OrderedDict[Stamp, Any] = OrderedDict()
        self._info: OrderedDict[Stamp, Mapping[str, Any]] = OrderedDict()

    def put_depth(self, stamp: Stamp, depth: Any) -> None:
        _remember(self._depth, stamp, depth, self._size)

    def put_camera_info(self, stamp: Stamp, intrinsics: Mapping[str, Any]) -> None:
        _remember(self._info, stamp, intrinsics, self._size)

    def get(self, stamp: Stamp) -> DepthFrame | None:
        """Both halves of one capture, or None if either is missing."""

        depth = self._depth.get(stamp)
        intrinsics = self._info.get(stamp)
        if depth is None or intrinsics is None:
            return None
        return DepthFrame(depth=depth, intrinsics=intrinsics)

    def lock_stamp(self, stamp: Stamp) -> DepthFrame | None:
        """Deep-copy one capture so later puts cannot mutate the plan."""

        frame = self.get(stamp)
        if frame is None:
            return None
        depth = frame.depth
        copied = depth.copy() if hasattr(depth, "copy") else copy.deepcopy(depth)
        return DepthFrame(depth=copied, intrinsics=dict(frame.intrinsics))

    def __len__(self) -> int:
        return len(self._depth)


class DetectionHistory:
    """Published DetectionArray messages, keyed by the capture stamp.

    A click names `{sec}.{nanosec:09d}:{index}`. Looking only at the latest
    array misses every id from a frame that has already been replaced.
    """

    __slots__ = ("_frames", "_size")

    def __init__(self, size: int = CLICK_LOOKBACK_FRAMES) -> None:
        self._size = size
        self._frames: OrderedDict[Stamp, Any] = OrderedDict()

    def put(self, stamp: Stamp, array: Any) -> None:
        if stamp.is_unset:
            return
        self._frames[stamp] = array
        self._frames.move_to_end(stamp)
        while len(self._frames) > self._size:
            self._frames.popitem(last=False)

    def get(self, stamp: Stamp) -> Any | None:
        return self._frames.get(stamp)

    def __len__(self) -> int:
        return len(self._frames)


def stamp_from_detection_id(detection_id: str) -> Stamp | None:
    """Parse mapper.py's `{sec}.{nanosec:09d}:{index}`. None if it does not match."""

    wanted = detection_id.strip()
    if ":" not in wanted:
        return None
    stamp_part, _, index_part = wanted.rpartition(":")
    if not index_part.isdigit() or "." not in stamp_part:
        return None
    sec_s, _, nano_s = stamp_part.partition(".")
    if not sec_s.isdigit() or not nano_s.isdigit() or len(nano_s) != 9:
        return None
    stamp = Stamp(int(sec_s), int(nano_s))
    if stamp.is_unset:
        return None
    return stamp


def array_for_grasp_request(
    *,
    detection_id: str,
    last: Any | None,
    history: DetectionHistory,
) -> tuple[Any | None, str]:
    """The DetectionArray the grasp request names, or None and why not.

    A `detection_id` is a row in a *specific* frame. Label-only requests still
    use the latest published array.
    """

    wanted = detection_id.strip()
    if wanted:
        stamp = stamp_from_detection_id(wanted)
        if stamp is None:
            return None, f"detection_id {wanted!r} is not a stamp:index address"
        array = history.get(stamp)
        if array is None:
            return (
                None,
                f"no DetectionArray stamped {stamp.sec}.{stamp.nanosec:09d} is still cached",
            )
        return array, ""
    if last is None:
        return None, "no DetectionArray has been published yet"
    return last, ""


def _clicked_detection(detection_id: str, lookback: Any) -> Any | None:
    wanted = detection_id.strip()
    for det in getattr(lookback, "detections", ()):
        if str(getattr(det, "detection_id", "") or "") == wanted:
            return det
    return None


def _latest_id_for_clicked_label(
    *,
    detection_id: str,
    last: Any,
    history: DetectionHistory,
) -> tuple[str | None, str]:
    """Click-id → label on the cached click frame → unique same-label id on ``last``.

    Snap still plans on the latest RGB-D. Index remapping is forbidden: two
    detections swapping order would send the other object (audit F2). Empty
    ``detection_id`` is not a click. Zero or two-plus label matches refuse.
    """

    wanted = detection_id.strip()
    named = stamp_from_detection_id(wanted)
    if named is None:
        return None, f"detection_id {wanted!r} is not a stamp:index address"
    lookback = history.get(named)
    if lookback is None:
        return (
            None,
            f"no DetectionArray stamped {named.sec}.{named.nanosec:09d} is still cached",
        )
    clicked = _clicked_detection(wanted, lookback)
    if clicked is None:
        return None, f"clicked detection_id {wanted!r} is not in the cached frame"
    label = str(getattr(clicked, "label", "") or "")
    if not label:
        return None, "clicked detection has no label; cannot remap onto the latest frame"
    matches = [
        det
        for det in getattr(last, "detections", ())
        if str(getattr(det, "label", "") or "") == label
    ]
    if len(matches) != 1:
        return (
            None,
            f"snap lock has {len(matches)} detections labelled {label!r}; need exactly one",
        )
    new_id = str(getattr(matches[0], "detection_id", "") or "")
    if not new_id:
        return None, f"latest detection labelled {label!r} has no detection_id"
    return new_id, ""


def array_for_snap_grasp(
    *,
    detection_id: str,
    last: Any | None,
    history: DetectionHistory,
) -> tuple[Any | None, str]:
    """Latest published array, identified by the clicked **label**, not index.

    A click id is ``stamp:index`` on a past frame. Snap plans on the locked
    latest capture so bbox and depth stay one stamp. The click frame in
    ``history`` supplies the label; ``last`` must contain exactly one row
    with that label.
    """

    if last is None:
        return None, "no DetectionArray has been published yet"
    wanted = detection_id.strip()
    if not wanted:
        return last, ""
    _, why = _latest_id_for_clicked_label(detection_id=wanted, last=last, history=history)
    if why:
        return None, why
    return last, ""


def snap_select_id(detection_id: str, last: Any, history: DetectionHistory) -> tuple[str, str]:
    """The latest ``detection_id`` for the clicked label, or ``("", why)``.

    Index remapping is forbidden (audit F2). Zero or two-plus matches in
    ``last`` are a refusal, not a guess. A failed lookup does not fall back
    to the click id — that id names a previous stamp.
    """

    wanted = detection_id.strip()
    if not wanted:
        return "", ""
    new_id, why = _latest_id_for_clicked_label(detection_id=wanted, last=last, history=history)
    if why:
        return "", why
    return new_id or "", why


def _remember(store: OrderedDict[Stamp, Any], stamp: Stamp, value: Any, size: int) -> None:
    if stamp.is_unset:
        # A zero stamp cannot be matched against anything, and keeping it would
        # let two unrelated messages "agree".
        return
    store[stamp] = value
    store.move_to_end(stamp)
    while len(store) > size:
        store.popitem(last=False)


def select_detection(
    detections: Iterable[Any],
    *,
    detection_id: str,
    label: str,
    frame_desc: str = "the latest frame",
) -> tuple[Any | None, str]:
    """The one detection this request names, or None and why not.

    `detection_id` wins when given. An empty id falls back to label matching,
    and that fallback is only usable when exactly one detection carries the
    label — the `.srv` is explicit that two matches is a refusal, not a choice.
    """

    items = list(detections)
    wanted_id = detection_id.strip()
    wanted_label = label.strip()

    if wanted_id:
        matches = [item for item in items if str(getattr(item, "detection_id", "")) == wanted_id]
        if not matches:
            return None, f"no detection with detection_id {wanted_id!r} in {frame_desc}"
        if len(matches) > 1:
            # The detector is supposed to make these unique; if it did not, the
            # id no longer identifies anything and guessing would be worse.
            return None, f"detection_id {wanted_id!r} is not unique in {frame_desc}"
        return matches[0], ""

    if not wanted_label:
        return None, "request must carry a detection_id or a label"

    matches = [item for item in items if str(getattr(item, "label", "")) == wanted_label]
    if not matches:
        return None, f"no detection labelled {wanted_label!r} in {frame_desc}"
    if len(matches) > 1:
        return None, (
            f"{len(matches)} detections labelled {wanted_label!r}; "
            "narrow the request with detection_id"
        )
    return matches[0], ""


def freshness_problem(
    *,
    frame: Stamp,
    now_nanoseconds: int,
    max_age_ms: float,
    default_max_age_ms: float = DEFAULT_MAX_AGE_MS,
) -> str | None:
    """Why this frame is too old to answer with, or None if it is fresh enough.

    A negative age — a frame stamped in the future — is refused too. It means
    the clocks disagree, and a pose whose age cannot be computed is not fresh;
    it is unmeasured.
    """

    if frame.is_unset:
        return "frame carries no timestamp"
    if not math.isfinite(max_age_ms) or max_age_ms < 0.0:
        return f"max_age_ms must be a non-negative number, got {max_age_ms}"
    budget = default_max_age_ms if max_age_ms == 0.0 else max_age_ms
    age_ms = (now_nanoseconds - frame.nanoseconds) / 1_000_000
    if age_ms < 0.0:
        return f"frame is stamped {-age_ms:.1f}ms in the future; clocks disagree"
    if age_ms > budget:
        return f"frame is {age_ms:.1f}ms old, past the {budget:.1f}ms budget"
    return None


def bbox_of(detection: Any) -> Mapping[str, float]:
    """The normalized bbox `pose.deproject_detection_pose` expects.

    Read from `Detection.msg`'s **flat** `x`/`y`/`width`/`height`. There is no
    nested `bbox` field; a fake that invents one lets this pass in CI and
    `AttributeError` in the container, where the callback catches `ValueError`
    only and the exception escapes instead of becoming a refusal.
    """

    return {
        "x": float(detection.x),
        "y": float(detection.y),
        "width": float(detection.width),
        "height": float(detection.height),
    }


def positioned_copy(detection: Any, point: tuple[float, float, float]) -> Any:
    """A copy of `detection` carrying the measured point. The original is not touched.

    The detection handed in is the one still held in the node's cache and
    already published on `/rokey/detections`. Filling `position` on it in place
    would retroactively change a message subscribers already read, and the next
    request for a different detection in the same frame would find
    `has_position` already true from someone else's answer.
    """

    answer = copy.deepcopy(detection)
    answer.position.x, answer.position.y, answer.position.z = point
    answer.has_position = True
    return answer


def intrinsics_from_camera_info(message: Any) -> Mapping[str, Any]:
    """CameraInfo to the intrinsics mapping, straight from `k`.

    `k` is the 3x3 row-major projection matrix: fx, cx at 0 and 2, fy, cy at 4
    and 5. Nothing is derived or assumed — a CameraInfo without usable
    intrinsics must fail in `pose.py`, which already refuses non-positive fx/fy,
    rather than be patched up here.
    """

    k = message.k
    return {
        "fx": float(k[0]),
        "fy": float(k[4]),
        "cx": float(k[2]),
        "cy": float(k[5]),
        "width": int(message.width),
        "height": int(message.height),
    }
