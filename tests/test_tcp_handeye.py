"""Camera optical → TCP YAML → base, without /tf.

Synthetic matrices only. The committed hand-eye YAML is parsed for format
and unit conversion; its cells are not the expected values of any test.
"""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from rokey_p2_robot import posx  # noqa: E402
from rokey_p2_robot import tcp_handeye as H  # noqa: E402

IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
IDENTITY_Q = (0.0, 0.0, 0.0, 1.0)
IDENTITY_POSX = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
COMMITTED = ROOT / "config" / "calibration" / "handeye_gripper2camera.yaml"


def _yaml(tmp_path: Path, *, units: str, tx: float, ty: float, tz: float) -> Path:
    path = tmp_path / "handeye.yaml"
    path.write_text(
        "\n".join(
            [
                "handeye:",
                "  frames: gripper->camera",
                "  mount: eye-in-hand",
                "  units:",
                f"    translation: {units}",
                "    rotation: rotation_matrix",
                "  transform:",
                "    matrix_4x4:",
                f"      - [1.0, 0.0, 0.0, {tx}]",
                f"      - [0.0, 1.0, 0.0, {ty}]",
                f"      - [0.0, 0.0, 1.0, {tz}]",
                "      - [0.0, 0.0, 0.0, 1.0]",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def _identity_handeye() -> H.Rigid:
    return H.Rigid(
        parent_frame=H.TCP_FRAME,
        child_frame=H.CAMERA_FRAME,
        rotation=IDENTITY,
        translation_m=(0.0, 0.0, 0.0),
    )


def test_docstring_names_camera_then_tcp_then_base() -> None:
    text = H.__doc__ or ""
    assert "camera_color_optical_frame" in text
    assert "base_link" in text
    assert "get_current_posx" in text
    assert "p_base = T_base←tcp · T_tcp←camera · p_cam" in text


def test_identity_chain_leaves_the_camera_pose() -> None:
    point = (0.12, -0.04, 0.40)
    half = math.sqrt(0.5)
    quat = (0.0, 0.0, half, half)
    xyz, xyzw = H.camera_pose_to_base(
        point, quat, tcp_posx=IDENTITY_POSX, gripper_from_camera=_identity_handeye()
    )
    assert xyz == pytest.approx(point)
    assert xyzw == pytest.approx(quat)


def test_yaml_millimetres_become_metres(tmp_path: Path) -> None:
    loaded = H.load_gripper_from_camera(
        _yaml(tmp_path, units="millimeter", tx=100.0, ty=0.0, tz=0.0)
    )
    assert loaded.translation_m == pytest.approx((0.1, 0.0, 0.0))
    xyz, _ = H.camera_pose_to_base(
        (0.0, 0.0, 0.0),
        IDENTITY_Q,
        tcp_posx=IDENTITY_POSX,
        gripper_from_camera=loaded,
    )
    assert xyz == pytest.approx((0.1, 0.0, 0.0))


def test_yaml_metres_are_not_scaled_again(tmp_path: Path) -> None:
    loaded = H.load_gripper_from_camera(_yaml(tmp_path, units="meter", tx=0.05, ty=0.0, tz=0.0))
    assert loaded.translation_m == pytest.approx((0.05, 0.0, 0.0))


def test_posx_translation_is_the_tcp_in_base() -> None:
    xyz, _ = H.camera_pose_to_base(
        (0.01, 0.0, 0.0),
        IDENTITY_Q,
        tcp_posx=(500.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        gripper_from_camera=_identity_handeye(),
    )
    assert xyz == pytest.approx((0.51, 0.0, 0.0))


def test_posx_yaw_90_turns_camera_x_onto_base_y() -> None:
    xyz, _ = H.camera_pose_to_base(
        (0.2, 0.0, 0.0),
        IDENTITY_Q,
        tcp_posx=(0.0, 0.0, 0.0, 90.0, 0.0, 0.0),
        gripper_from_camera=_identity_handeye(),
    )
    assert xyz == pytest.approx((0.0, 0.2, 0.0), abs=1e-9)


def test_yaml_then_posx_compose_in_that_order(tmp_path: Path) -> None:
    """Camera origin in TCP is +100 mm x; TCP in base is 90° yaw + 200 mm x."""

    loaded = H.load_gripper_from_camera(
        _yaml(tmp_path, units="millimeter", tx=100.0, ty=0.0, tz=0.0)
    )
    xyz, _ = H.camera_pose_to_base(
        (0.0, 0.0, 0.0),
        IDENTITY_Q,
        tcp_posx=(200.0, 0.0, 0.0, 90.0, 0.0, 0.0),
        gripper_from_camera=loaded,
    )
    # R_z(90) * (0.1, 0, 0) + (0.2, 0, 0) = (0.2, 0.1, 0)
    assert xyz == pytest.approx((0.2, 0.1, 0.0), abs=1e-9)


def test_zyz_from_posx_matches_posx_rotation_matrix() -> None:
    half = math.sqrt(0.5)
    quat = (0.0, 0.0, half, half)
    six = posx.to_posx((0.0, 0.0, 0.0), quat)
    rigid = H.rigid_from_posx(six)
    expected = posx.rotation_matrix(quat)
    for row in range(3):
        assert rigid.rotation[row] == pytest.approx(expected[row], abs=1e-9)


def test_refuses_wrong_yaml_frames(tmp_path: Path) -> None:
    path = _yaml(tmp_path, units="millimeter", tx=0.0, ty=0.0, tz=0.0)
    path.write_text(path.read_text(encoding="utf-8").replace("gripper->camera", "camera->gripper"))
    with pytest.raises(ValueError, match="gripper->camera"):
        H.load_gripper_from_camera(path)


def test_refuses_short_posx() -> None:
    with pytest.raises(ValueError, match="six"):
        H.rigid_from_posx((0.0, 0.0, 0.0, 0.0, 0.0))


def test_committed_yaml_is_metres_not_millimetres() -> None:
    """Format smoke test. Does not lock the measured cells."""

    loaded = H.load_gripper_from_camera(COMMITTED)
    assert loaded.parent_frame == H.TCP_FRAME
    assert loaded.child_frame == H.CAMERA_FRAME
    offset = math.sqrt(sum(value * value for value in loaded.translation_m))
    assert 0.05 < offset < 0.5


def test_frozen_posx_keeps_the_first_six_tuple_for_a_stamp() -> None:
    frozen = H.FrozenPosx()
    first = frozen.for_stamp(17, 42, (10.0, 20.0, 30.0, 1.0, 2.0, 3.0))
    later = frozen.for_stamp(17, 42, (99.0, 99.0, 99.0, 90.0, 0.0, 0.0))
    other = frozen.for_stamp(18, 0, (1.0, 2.0, 3.0, 0.0, 0.0, 0.0))
    assert first == (10.0, 20.0, 30.0, 1.0, 2.0, 3.0)
    assert later == first
    assert other == (1.0, 2.0, 3.0, 0.0, 0.0, 0.0)


def test_frozen_posx_refuses_zero_stamp_and_missing_live() -> None:
    frozen = H.FrozenPosx()
    with pytest.raises(ValueError, match="stamp"):
        frozen.for_stamp(0, 0, IDENTITY_POSX)
    with pytest.raises(ValueError, match="no TCP posx"):
        frozen.for_stamp(1, 0, None)


def test_tcp_orientation_matches_identity_posx() -> None:
    assert H.tcp_orientation_xyzw(IDENTITY_POSX) == pytest.approx(IDENTITY_Q)


def test_worker_converts_with_frozen_posx_not_tf() -> None:
    worker = (ROOT / "ros2" / "rokey_p2_task" / "rokey_p2_task" / "worker.py").read_text(
        encoding="utf-8"
    )
    assert "camera_pose_to_base" in worker
    assert "FrozenPosx" in worker
    assert "tcp_orientation_xyzw" in worker
    assert "lookup_transform" not in worker
    assert "TF_CACHE_S" not in worker
    assert "handeye_yaml" in worker
    execute = worker.split("def _on_execute", 1)[1]
    camera_block = execute.split("def _current_tool_orientation", 1)[0]
    assert "freeze_capture_posx" in camera_block
    assert camera_block.index("freeze_capture_posx") < camera_block.index("camera_pose_to_base")
    assert "self._live_posx" not in camera_block
    assert "PosxHistory" in worker
    assert "freeze_capture_posx" in worker
    assert execute.index("camera_pose_to_base") < execute.index("derive_pick_pose")
    assert execute.index("_current_tool_orientation") < execute.index("MoveLine.Request")
    assert "self._live_posx" in worker.split("def _current_tool_orientation", 1)[1]
    execute = worker.split("def _on_execute", 1)[1]
    assert "has_surface_floor" in execute
    assert "support_surface_point" in execute
    assert 'str(request.stage) == "lift"' in execute
    assert "place_position_m[2]" in execute
    assert execute.count("camera_pose_to_base") >= 2
    assert execute.count("freeze_capture_posx") >= 2
    assert "for_stamp" not in execute
    assert "WorkspaceBox" not in worker
    assert "evaluate_floor" not in worker
    assert "lookup_transform" not in execute


def test_posx_history_ignores_unstamped_samples() -> None:
    history = H.PosxHistory()
    history.put((0, 0), (10.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match="no stamped TCP"):
        history.nearest(1, 0)


def test_posx_history_picks_capture_not_later_live() -> None:
    history = H.PosxHistory()
    history.put((100, 0), (0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    history.put((101, 0), (10.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    capture = history.nearest(100, 0)
    frozen = H.FrozenPosx().for_stamp(100, 0, capture)
    assert frozen == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    drifted = history.nearest(101, 0)
    assert drifted[0] == 10.0


def test_posx_history_refuses_a_gap_above_one_second() -> None:
    """Matching tolerance is 1.0 s. Exactly 1 s is kept; 1 s + 1 ns is not."""

    history = H.PosxHistory()
    history.put((10, 0), IDENTITY_POSX)
    assert H.CAPTURE_POSX_WINDOW_S == pytest.approx(1.0)
    assert history.nearest(11, 0) == IDENTITY_POSX
    with pytest.raises(ValueError, match="within 1"):
        history.nearest(11, 1)


def test_freeze_capture_reuses_held_tcp_when_history_is_empty() -> None:
    """Later stages must not call nearest after APPROACH has aged the buffer."""

    frozen = H.FrozenPosx()
    history = H.PosxHistory()
    history.put((10, 0), (1.0, 2.0, 3.0, 0.0, 0.0, 0.0))
    first = H.freeze_capture_posx(frozen, history, 10, 0)
    assert first == (1.0, 2.0, 3.0, 0.0, 0.0, 0.0)
    empty = H.PosxHistory()
    reused = H.freeze_capture_posx(frozen, empty, 10, 0)
    assert reused == first
    with pytest.raises(ValueError, match="no stamped TCP"):
        H.freeze_capture_posx(H.FrozenPosx(), empty, 10, 0)


def test_freeze_capture_does_not_bind_live_posx_to_a_past_stamp() -> None:
    frozen = H.FrozenPosx()
    history = H.PosxHistory()
    history.put((10, 0), IDENTITY_POSX)
    capture = H.freeze_capture_posx(frozen, history, 10, 0)
    history.put((11, 0), (10.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    assert H.freeze_capture_posx(frozen, history, 10, 0) == capture
    assert capture == IDENTITY_POSX


def test_worker_snapshot_handler_survives_a_message_with_no_observation_time() -> None:
    worker_path = ROOT / "ros2" / "rokey_p2_task" / "rokey_p2_task" / "worker.py"
    tree = ast.parse(worker_path.read_text(encoding="utf-8"))
    node = next(
        child
        for child in ast.walk(tree)
        if isinstance(child, ast.FunctionDef) and child.name == "_on_snapshot"
    )
    namespace: dict = {"math": math}
    exec(
        compile(
            "from __future__ import annotations\n" + ast.unparse(node),
            str(worker_path),
            "exec",
        ),
        namespace,
    )
    on_snapshot = namespace["_on_snapshot"]
    worker = NS(_live_posx=None, _posx_history=H.PosxHistory())
    on_snapshot(worker, NS(has_tcp=True, tcp_mm_deg=IDENTITY_POSX))
    assert worker._live_posx == IDENTITY_POSX
    with pytest.raises(ValueError, match="no stamped TCP"):
        worker._posx_history.nearest(1, 0)
