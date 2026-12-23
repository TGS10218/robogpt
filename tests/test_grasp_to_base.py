"""The operator bridge — what it prints, and what it refuses to make up.

The tool exists because a person was doing this arithmetic by hand. On 09-08 a
bounding-box centre landed on bare worktop beside a hammer lying diagonally and
the depth there read the table (58.6 mm measured) rather than the handle
(74.6~76.6 mm). The grasp geometry already computes the right z from the ROI
point cloud; nothing carried its answer into the frame the arm works in.

So the risk this file guards is not a crash. It is a number that looks usable
and is not:

- a candidate whose transform failed printed as if it had one;
- provenance the message does not carry, reconstructed here and printed as
  though the service had said it;
- the gripper's closing advance quietly folded into a coordinate.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "grasp_to_base.py"


def load():
    spec = importlib.util.spec_from_file_location("rokey_grasp_to_base", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


BRIDGE = load()
PoseInFrame = sys.modules["rokey_p2.ports.transform"].PoseInFrame


def pose(**overrides) -> object:
    fields = {
        "frame_id": "camera_color_optical_frame",
        "stamp_sec": 1788,
        "stamp_nanosec": 500,
        "position_m": (0.10, -0.02, 0.40),
        "orientation_xyzw": (0.0, 0.0, 0.0, 1.0),
    }
    return PoseInFrame(**{**fields, **overrides})


def candidate(**overrides) -> object:
    fields = {
        "index": 1,
        "detection_id": "17.5:0",
        "label": "hammer",
        "quality": 0.86,
        "width_m": 0.032,
        "strategy": "geometry-1d-pca-rg2",
        "camera": pose(),
        "base": pose(frame_id="base_link", position_m=(0.35, 0.05, 0.0676)),
        "refusal": "",
    }
    return BRIDGE.Candidate(**{**fields, **overrides})


def text(items, **overrides) -> str:
    options = {
        "trace": "strategy=geometry-1d-pca-rg2 found=3",
        "requested": "hammer",
        "base_frame": "base_link",
    }
    return "\n".join(BRIDGE.report(items, **{**options, **overrides}))


class TestItNeverInventsACoordinate:
    def test_a_candidate_whose_transform_failed_prints_no_base_pose(self):
        out = text([candidate(base=None, refusal="no transform at 1788.000000500")])
        assert "UNAVAILABLE" in out
        assert "no transform" in out
        assert "do not send this one" in out

    def test_a_failed_candidate_shows_no_posx_line(self):
        # The posx line is what a person copies. It must not exist for a
        # candidate we could not place in the base frame.
        out = text([candidate(base=None, refusal="lookup failed")])
        assert "posx-ready" not in out

    def test_an_empty_result_says_there_is_nothing_to_send(self):
        out = text([])
        assert "no candidates" in out
        assert "nothing to send" in out


class TestItSaysWhatItDoesNotKnow:
    def test_it_does_not_claim_to_know_how_z_was_derived(self):
        # `GraspCandidate.msg` carries header/pose/width/quality/strategy/
        # semantic_part. Not which surface, not how many points.
        out = text([candidate()])
        assert "NOT in GraspCandidate.msg" in out
        assert "bbox centre pixel" in out

    def test_the_closing_advance_is_shown_and_not_applied(self):
        # 31.3~46.5 mm is a measured property of the gripper, and the approach
        # height has to allow for it. Folding it into z here would hide the
        # assumption inside a coordinate the operator then trusts.
        out = text([candidate()])
        assert "31.3~46.5 mm" in out
        assert "NOT applied" in out
        base_z_mm = 0.0676 * 1000
        assert f"{base_z_mm:.1f}" in out

    def test_one_candidate_is_flagged_as_nothing_to_choose_between(self):
        assert "nothing to choose between" in text([candidate()])
        assert "nothing to choose between" not in text([candidate(), candidate(index=2)])

    def test_the_service_trace_is_passed_through_verbatim(self):
        out = text([candidate()], trace="found=7 returned=3 limit=3")
        assert "found=7 returned=3 limit=3" in out


class TestTheNumbersAPersonCopies:
    def test_the_posx_line_is_millimetres_and_degrees(self):
        out = text([candidate()])
        assert "posx-ready: [350.0, 50.0, 67.6, 0.00, 0.00, 0.00]" in out

    def test_a_quarter_turn_about_z_shows_in_the_first_angle(self):
        half = math.sqrt(0.5)
        turned = candidate(
            base=pose(
                frame_id="base_link",
                position_m=(0.3, 0.0, 0.1),
                orientation_xyzw=(0.0, 0.0, half, half),
            )
        )
        assert "90.00, 0.00, 0.00]" in text([turned])

    def test_both_frames_are_printed_so_the_transform_can_be_checked(self):
        out = text([candidate()])
        assert "camera camera_color_optical_frame" in out
        assert "base_link xyz=" in out

    def test_the_stamp_is_printed_with_the_camera_pose(self):
        # It is the instant the transform was resolved against; a reader
        # checking this tool's arithmetic needs it.
        assert "1788.000000500" in text([candidate()])


class TestTheMessageIsReadFlat:
    def test_it_reads_the_fields_graspcandidate_actually_has(self):
        message = SimpleNamespace(
            header=SimpleNamespace(
                frame_id="camera_color_optical_frame",
                stamp=SimpleNamespace(sec=17, nanosec=42),
            ),
            detection_id="17.5:0",
            label="hammer",
            quality=0.9,
            width=0.032,
            strategy="geometry-1d-pca-rg2",
            pose=SimpleNamespace(
                position=SimpleNamespace(x=0.1, y=-0.02, z=0.4),
                orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
            ),
        )
        built, camera = BRIDGE.candidate_from_message(1, message)
        assert built.width_m == pytest.approx(0.032)
        assert (camera.stamp_sec, camera.stamp_nanosec) == (17, 42)
        assert built.base is None, "the base pose is filled after the lookup, not read off the wire"

    def test_the_fixture_carries_only_real_message_fields(self):
        declared = set()
        path = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "GraspCandidate.msg"
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split("#", 1)[0].strip().split()
            if len(parts) >= 2:
                declared.add(parts[1])
        assert {"header", "pose", "width", "quality", "strategy", "detection_id"} <= declared


class TestItCannotCommandTheArm:
    def test_there_is_no_move_line_client_in_this_file(self):
        """The tool prints; a person decides.

        Adding a client here is not a small edit to this script — it changes
        what the tool is. The test is here so that change cannot be made
        quietly.
        """

        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        # Count the clients it actually creates. A text search for "move_line"
        # finds the docstring above explaining that there is none — the fifth
        # time today a rule's own statement matched a search for breaking it.
        clients = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "create_client"
        ]
        assert len(clients) == 1, "this tool opens exactly one client, and it is the grasp service"
        served = {child.id for child in ast.walk(clients[0]) if isinstance(child, ast.Name)}
        assert "GRASP_CANDIDATES_SERVICE" in served
        assert not any("MoveLine" in name for name in served)

    def test_the_transform_is_resolved_at_each_candidates_own_stamp(self):
        # The camera rides on the arm, and the service call itself takes long
        # enough for the arm to move — "now" is already wrong by the time the
        # reply is parsed.
        source = SCRIPT.read_text(encoding="utf-8")
        assert "to_base_frame(pose)" in source
        assert "Time(0)" not in source

    def test_the_freshness_budget_has_no_default(self):
        source = SCRIPT.read_text(encoding="utf-8")
        block = source[source.index('"--max-age-ms"') : source.index('"--max-candidates"')]
        assert "required=True" in block
        assert "default=" not in block
