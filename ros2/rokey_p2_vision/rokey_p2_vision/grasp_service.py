"""`GetGraspCandidates` without rclpy: build the region, map the hypotheses.

The node owns the service and the frames; everything it has to *decide* is
here, so it can be tested without a ROS graph. `propose_grasps` itself decides
nothing about which detection or which frame — it says so in its own docstring
("does not select instances, check stamps, or truncate") — and this module is
the part that does.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from rokey_p2_vision.grasp import propose_grasps
from rokey_p2_vision.grasp.types import GraspHypothesis, GraspRegion

STRATEGY_V1 = "geometry-1d-pca-rg2"
"""The tag `GetGraspCandidates.srv` names for this planner's v1 output. Kept
next to the mapping so the string in the reply and the string in the contract
move together."""

DEFAULT_MAX_CANDIDATES = 5
"""What `max_candidates = 0` means. The `.srv` says 0 takes the server default
without fixing a number; the use case tries candidates in order and gives up on
its own budget, so this only bounds one reply."""


def region_for(
    detection: Any,
    *,
    depth: object,
    intrinsics: Mapping[str, Any],
    depth_scale: float,
) -> GraspRegion:
    """One detection plus the depth captured with it.

    The bbox fields are read flat off `Detection.msg` — the same read
    `bbox_of` does for the pose service, and for the same reason: there is no
    nested `bbox`, and a fake that invents one passes CI and fails in the
    container.
    """

    return GraspRegion(
        label=str(detection.label),
        x=float(detection.x),
        y=float(detection.y),
        width=float(detection.width),
        height=float(detection.height),
        depth=depth,
        depth_scale=float(depth_scale),
        fx=float(intrinsics["fx"]),
        fy=float(intrinsics["fy"]),
        cx=float(intrinsics["cx"]),
        cy=float(intrinsics["cy"]),
        image_width=int(intrinsics["width"]),
        image_height=int(intrinsics["height"]),
    )


@dataclass(frozen=True, slots=True)
class GraspPlan:
    """What the planner found, and what fits in the reply.

    `found` is the count **before** the cut. Returning only the kept list would
    make `trace` unable to say anything true about truncation: the reply would
    report `found = returned` whether or not anything was dropped, and a caller
    tuning `max_candidates` would see no difference between "that is all there
    is" and "there were more".
    """

    found: int
    candidates: list[GraspHypothesis]


def plan(region: GraspRegion, *, max_candidates: int) -> GraspPlan:
    """Hypotheses for one region, best first, cut to what the caller asked for.

    `propose_grasps` already sorts by quality and does not truncate. A request
    for more than it found is not an error — it gets what there is.

    ``detection_node`` (and the bag harness) still call ``grasp.table_remove``
    on the depth image. ``propose_grasps`` also strips a dominant ROI
    support plane when a raised cluster remains, so table Z cannot mix
    into grasp height if the full-frame step found no overlapping plane.
    """

    limit = int(max_candidates) if int(max_candidates) > 0 else DEFAULT_MAX_CANDIDATES
    found = list(propose_grasps(region))
    return GraspPlan(found=len(found), candidates=found[:limit])


def fill_candidate(
    candidate: Any,
    hypothesis: GraspHypothesis,
    *,
    header: Any,
    detection: Any,
    support_surface_point: tuple[float, float, float] | None = None,
) -> Any:
    """One `GraspHypothesis` onto one `GraspCandidate` message.

    The header is the **detection frame's**, not now: these coordinates were
    measured in that capture, and the adapter looks the transform up at that
    stamp (ADR 0004 revision ⑦). Stamping the reply with the current time would
    hand the arm a pose to resolve against a moment that never held it.

    `semantic_part` stays empty: this planner does not produce one, and a
    guessed part name would read as an observation.

    `support_surface_point` is already in the camera optical frame — the node
    projected it. Missing support (`table=none`) is `(0, 0, 0)` and
    `has_support_surface=false`, not a refusal. This mapper does not import TF.
    """

    candidate.header = header
    candidate.detection_id = str(detection.detection_id)
    candidate.label = str(detection.label)
    candidate.pose.position.x = float(hypothesis.xyz[0])
    candidate.pose.position.y = float(hypothesis.xyz[1])
    candidate.pose.position.z = float(hypothesis.xyz[2])
    candidate.pose.orientation.x = float(hypothesis.xyzw[0])
    candidate.pose.orientation.y = float(hypothesis.xyzw[1])
    candidate.pose.orientation.z = float(hypothesis.xyzw[2])
    candidate.pose.orientation.w = float(hypothesis.xyzw[3])
    candidate.width = float(hypothesis.width_m)
    candidate.quality = float(hypothesis.quality)
    candidate.strategy = STRATEGY_V1
    candidate.semantic_part = ""
    if support_surface_point is None:
        candidate.has_support_surface = False
        candidate.support_surface_point.x = 0.0
        candidate.support_surface_point.y = 0.0
        candidate.support_surface_point.z = 0.0
    else:
        candidate.has_support_surface = True
        candidate.support_surface_point.x = float(support_surface_point[0])
        candidate.support_surface_point.y = float(support_surface_point[1])
        candidate.support_surface_point.z = float(support_surface_point[2])
    return candidate


def no_candidate_message(detection: Any, region: GraspRegion) -> str:
    """Why an empty list is a refusal and not an empty success.

    `propose_grasps` returns `[]` for "the depth in this ROI does not support a
    grasp" — too few points, no graspable segment. That is a real answer about
    this object, and the `.srv` says zero matches are `success=false`: a caller
    that got `success=true` with nothing in it would have to guess whether the
    planner ran at all.
    """

    return (
        f"no graspable segment in {str(detection.label)!r} "
        f"({region.width:.3f}x{region.height:.3f} of frame)"
    )


def truncation_trace(found: int, returned: int, max_candidates: int) -> str:
    """What the reply left out, for the `trace` field."""

    asked = int(max_candidates) if int(max_candidates) > 0 else DEFAULT_MAX_CANDIDATES
    return f"strategy={STRATEGY_V1} found={found} returned={returned} limit={asked}"
