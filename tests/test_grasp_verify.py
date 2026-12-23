"""After-lift diagnosis codes. Vision geometry is not in this helper."""

from dataclasses import fields
from pathlib import Path

from rokey_p2.domain.pick_and_place import GraspVerifyCode, diagnose_after_lift
from rokey_p2.ports.pick_and_place import GraspVerifier, GraspVerifyRequest

ROOT = Path(__file__).resolve().parents[1]


def test_held_with_no_width_verdict_is_ok() -> None:
    ok, code, message = diagnose_after_lift(
        grip_detected=True, width_matches=None, observation_stale=False
    )
    assert ok is True
    assert code == ""
    assert message == ""


def test_empty_gripper_after_lift() -> None:
    ok, code, _ = diagnose_after_lift(
        grip_detected=False, width_matches=None, observation_stale=False
    )
    assert ok is False
    assert code == GraspVerifyCode.EMPTY_GRIPPER_AFTER_LIFT


def test_width_mismatch_only_when_judged() -> None:
    ok, code, _ = diagnose_after_lift(
        grip_detected=True, width_matches=False, observation_stale=False
    )
    assert ok is False
    assert code == GraspVerifyCode.WIDTH_MISMATCH
    still_ok, still_code, _ = diagnose_after_lift(
        grip_detected=True, width_matches=None, observation_stale=False
    )
    assert still_ok is True
    assert still_code == ""


def test_stale_observation_wins() -> None:
    ok, code, _ = diagnose_after_lift(
        grip_detected=True, width_matches=False, observation_stale=True
    )
    assert ok is False
    assert code == GraspVerifyCode.VERIFY_STALE


def test_codes_are_the_wire_strings() -> None:
    assert GraspVerifyCode.EMPTY_GRIPPER_AFTER_LIFT == "empty_gripper_after_lift"
    assert GraspVerifyCode.WIDTH_MISMATCH == "width_mismatch"
    assert GraspVerifyCode.VERIFY_STALE == "verify_stale"


def test_verifier_request_has_no_pose() -> None:
    names = {item.name for item in fields(GraspVerifyRequest)}
    assert "pose" not in names
    assert "position_m" not in names
    assert "posx" not in names
    assert "observation_stale" in names
    assert hasattr(GraspVerifier, "after_lift")


def test_ports_file_names_the_protocol_for_grep() -> None:
    ports = (ROOT / "src" / "rokey_p2" / "ports" / "pick_and_place.py").read_text(encoding="utf-8")
    domain = (ROOT / "src" / "rokey_p2" / "domain" / "pick_and_place.py").read_text(
        encoding="utf-8"
    )
    assert "class GraspVerifier" in ports
    assert "async def observe" in ports
    assert "async def after_lift" in ports
    assert "empty_gripper_after_lift" in domain
    assert "width_mismatch" in domain
    assert "verify_stale" in domain
