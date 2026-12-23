"""docs/audit F1–F7 E2E 파지 정합성 — 재현·계약.

구현·모션·비전 비즈니스 로직은 고치지 않는다. 실기·live API·ros2 service call 없음.
ROS 의존 함수는 ast로 그대로 추출한다 (`docs/audit/e2e-grasp-repro.py` 과 같은 방식).

미해소 결함은 ``pytest.mark.xfail(strict=True)`` 로 잠근다. CI ``test`` 잡에
실패를 심으면 이 파일이 머지되지 못하고, 구현 PR 이 테스트를 고칠 기회도
없다. 구현이 결함을 닫으면 XPASS 로 다시 빨강이 되고, 그때 xfail 을 뗀다.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import inspect
import math
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from harness import ROOT, make_client
from pydantic import ValidationError

from rokey_p2.adapters.fake import FakeRobotControl
from rokey_p2.schemas.pick_and_place import PickAndPlaceRequest
from rokey_p2.schemas.robot import RobotCommandRequest

ROBOT_SRC = ROOT / "ros2" / "rokey_p2_robot"
TASK_SRC = ROOT / "ros2" / "rokey_p2_task"
for _pkg in (ROBOT_SRC, TASK_SRC):
    if str(_pkg) not in sys.path:
        sys.path.insert(0, str(_pkg))

from rokey_p2_robot import tcp_handeye  # noqa: E402
from rokey_p2_robot.dispatch import (  # noqa: E402
    IncomingCommand,
    MoveLineRequest,
    WorkspaceBox,
    move_line_problem,
)
from rokey_p2_robot.dsr import DsrDriver  # noqa: E402
from rokey_p2_robot.wrist import wrist_singularity_problem  # noqa: E402
from rokey_p2_task.tool_frame_approach import keep_grasp_orientation  # noqa: E402

CAPTURE_POSX_WINDOW_S = tcp_handeye.CAPTURE_POSX_WINDOW_S
FrozenPosx = tcp_handeye.FrozenPosx
PosxHistory = tcp_handeye.PosxHistory
Rigid = tcp_handeye.Rigid
freeze_capture_posx = tcp_handeye.freeze_capture_posx
_unit_xyzw = tcp_handeye._unit_xyzw
camera_pose_to_base = tcp_handeye.camera_pose_to_base
HAND_EYE_CAMERA = tcp_handeye.CAMERA_FRAME
HAND_EYE_TCP = tcp_handeye.TCP_FRAME

F1_MAX_ERROR_DEG = 0.25
"""Audit F1 lock: live ZYZ split may not rewrite attitude by more than 0.25°.

`posx._same_rotation` uses this geodesic. The 2° Euler window that used to
emit (90, 179, 90) for (0, 179, 0) is 1.414° — above this gate.
"""

AUDIT = ROOT / "docs" / "audit" / "e2e-grasp-0eb0ed7.md"
POSX_PY = ROBOT_SRC / "rokey_p2_robot" / "posx.py"
WORKER_PY = TASK_SRC / "rokey_p2_task" / "worker.py"
DETECTION_POSE_PY = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_pose.py"
USECASE_PY = ROOT / "src" / "rokey_p2" / "application" / "pick_and_place.py"
ADAPTER_PY = ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "pick_and_place.py"
PREFLIGHT = ROOT / "scripts" / "preflight.sh"
NODE_PY = ROBOT_SRC / "rokey_p2_robot" / "robot_control_node.py"
MOVE_LINE_SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "MoveLine.srv"
EXECUTE_SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "ExecuteMotionStage.srv"
GRIPPER_SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "GripperCommand.srv"

_IDENTITY_R = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
_WIDE_BOX = WorkspaceBox(min_m=(-2.0, -2.0, -2.0), max_m=(2.0, 2.0, 2.0))
_BASE = "base_link"


def _load(path: Path, name: str):
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        pytest.fail(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _vision():
    return _load(DETECTION_POSE_PY, "qa_audit_detection_pose")


def _extract(path: Path, name: str, extras: dict | None = None):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(
        child
        for child in ast.walk(tree)
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == name
    )
    namespace: dict = {"math": math, **(extras or {})}
    source = "from __future__ import annotations\n" + ast.unparse(node)
    exec(compile(source, str(path), "exec"), namespace)
    return namespace[name]


def _fn_source(path: Path, name: str) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(
        child
        for child in ast.walk(tree)
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == name
    )
    return ast.unparse(node)


def quat_zyz(alpha: float, beta: float, gamma: float) -> tuple[float, float, float, float]:
    """R = Rz(α) Ry(β) Rz(γ), xyzw. Same construction as docs/audit/e2e-grasp-repro.py."""

    a, b, c = (math.radians(value) / 2 for value in (alpha, beta, gamma))
    return (
        -math.sin(b) * math.sin(a - c),
        math.sin(b) * math.cos(a - c),
        math.cos(b) * math.sin(a + c),
        math.cos(b) * math.cos(a + c),
    )


def _geodesic_deg(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
) -> float:
    dot = min(1.0, abs(sum(a * b for a, b in zip(left, right, strict=True))))
    return math.degrees(2.0 * math.acos(dot))


def _srv_request_fields(path: Path) -> frozenset[str]:
    request, _sep, _response = path.read_text(encoding="utf-8").partition("---")
    names: list[str] = []
    for raw in request.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or "=" in line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            names.append(parts[-1])
    return frozenset(names)


def _move_line(
    *,
    frame_id: str = _BASE,
    stamp_sec: int = 1,
    stamp_nanosec: int = 0,
    position_m: tuple[float, float, float] = (0.4, 0.0, 0.1),
    orientation_xyzw: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0),
    speed_ratio: float = 0.2,
    accel_ratio: float = 0.2,
    timeout_ms: int = 12_000,
) -> MoveLineRequest:
    return MoveLineRequest(
        frame_id=frame_id,
        stamp_sec=stamp_sec,
        stamp_nanosec=stamp_nanosec,
        position_m=position_m,
        orientation_xyzw=orientation_xyzw,
        speed_ratio=speed_ratio,
        accel_ratio=accel_ratio,
        timeout_ms=timeout_ms,
    )


def test_audit_document_names_f1_through_f7() -> None:
    text = AUDIT.read_text(encoding="utf-8")
    for tag in ("F1", "F2", "F3", "F4", "F5", "F6", "F7"):
        assert tag in text, tag


class _ExecuteResponse:
    def __init__(self) -> None:
        self.success = True
        self.message = ""


class _PoseStamped:
    def __init__(self) -> None:
        self.header = NS(frame_id="", stamp=NS(sec=0, nanosec=0))
        self.pose = NS(
            position=NS(x=0.0, y=0.0, z=0.0),
            orientation=NS(x=0.0, y=0.0, z=0.0, w=1.0),
        )


class _MoveLineRequest:
    pass


class _MoveProbe:
    """Records whether ExecuteMotionStage reached the MoveLine client."""

    def __init__(self) -> None:
        self.ready_checks = 0
        self.calls: list[object] = []

    def service_is_ready(self) -> bool:
        self.ready_checks += 1
        return True

    def call_async(self, request: object) -> NS:
        self.calls.append(request)
        return NS(done=lambda: True, result=lambda: NS(success=True, message="moved"))


def _on_execute():
    return _extract(
        WORKER_PY,
        "_on_execute",
        {
            "ExecuteMotionStage": NS(Response=_ExecuteResponse),
            "BASE_FRAME": "base_link",
            "CAMERA_FRAME": "camera_color_optical_frame",
            "MOVE_LINE_SERVICE": "/robot_control_node/move_line",
            "keep_grasp_orientation": lambda q: q,
            "derive_pick_pose": lambda *_a, **_k: ((0.4, 0.0, 0.1), (0.0, 0.0, 0.0, 1.0)),
            "shortest_parallel_orientation": lambda _now, target: target,
            "ratios_for_stage": lambda *_a, **_k: (0.2, 0.2),
            "MoveLine": NS(Request=_MoveLineRequest),
            "PoseStamped": _PoseStamped,
            "time": time,
        },
    )


def _execute_motion_stage(*, stamp_sec: int, stamp_nanosec: int) -> tuple[NS, _MoveProbe]:
    """Run the worker execute handler without rclpy. MoveLine is a probe."""

    probe = _MoveProbe()
    worker = NS(_move=probe, _current_tool_orientation=lambda: (0.0, 0.0, 0.0, 1.0))
    request = NS(
        stamp=NS(sec=stamp_sec, nanosec=stamp_nanosec),
        timeout_ms=12_000,
        frame_id="base_link",
        pose=NS(
            position=NS(x=0.4, y=0.0, z=0.1),
            orientation=NS(x=0.0, y=0.0, z=0.0, w=1.0),
        ),
        stage="pre_grasp",
        speed_ratio=0.2,
        accel_ratio=0.2,
        pre_grasp_offset_m=0.0,
        grasp_z_offset_m=0.0,
    )
    answer = _on_execute()(worker, request, None)
    return answer, probe


def _det(detection_id: str, label: str) -> NS:
    return NS(detection_id=detection_id, label=label)


def test_f1_zyz_near_pi_must_preserve_attitude() -> None:
    """β≈179° 유효 자세를 live γ=90°에 맞춰 다시 나누면 회전이 바뀌면 안 된다.

    잠금은 ``nearest_zyz_degrees`` 단독이 아니라 실제 호출 경로
    ``to_posx(..., (0, 180, 90))`` 이다. 오차 0.25°를 넘기면 거절(다른 분할을
    쓰지 않거나 예외)이어야 한다.
    """

    posx = _load(POSX_PY, "qa_audit_posx")
    desired = quat_zyz(0.0, 179.0, 0.0)
    rewritten = quat_zyz(90.0, 179.0, 90.0)
    assert _geodesic_deg(desired, rewritten) > F1_MAX_ERROR_DEG
    sent = posx.to_posx((0.4, 0.0, 0.1), desired, (0.0, 180.0, 90.0))
    assert sent[:3] == [400.0, 0.0, 100.0]
    returned = quat_zyz(*sent[3:])
    error_deg = _geodesic_deg(desired, returned)
    assert error_deg <= F1_MAX_ERROR_DEG, (
        f"F1: to_posx live split rewrote attitude by {error_deg:.6f} deg "
        f"(limit {F1_MAX_ERROR_DEG}°, sent ZYZ {sent[3:]})"
    )
    assert sent[3:] != pytest.approx((90.0, 179.0, 90.0), abs=0.5), (
        f"F1: live split emitted the audit counterexample {sent[3:]}"
    )


def test_f1_nearest_zyz_also_stays_within_quarter_degree() -> None:
    """Same counterexample through ``nearest_zyz_degrees`` — not a different contract."""

    posx = _load(POSX_PY, "qa_audit_posx")
    desired = quat_zyz(0.0, 179.0, 0.0)
    sent = posx.nearest_zyz_degrees(desired, (0.0, 180.0, 90.0))
    error_deg = _geodesic_deg(desired, quat_zyz(*sent))
    assert error_deg <= F1_MAX_ERROR_DEG, (
        f"F1: nearest_zyz_degrees rewrote attitude by {error_deg:.6f} deg, sent {sent}"
    )


def test_f2_snap_must_not_remap_click_id_by_array_index() -> None:
    """옛 [망치, 드라이버] 인덱스 0을 최신 [드라이버, 망치]에 그대로 쓰면 물체가 바뀐다."""

    vision = _vision()
    older = NS(
        detections=[
            _det("100.000000000:0", "hammer"),
            _det("100.000000000:1", "screwdriver"),
        ]
    )
    latest = NS(
        detections=[
            _det("101.000000000:0", "screwdriver"),
            _det("101.000000000:1", "hammer"),
        ]
    )
    history = vision.DetectionHistory(size=4)
    history.put(vision.Stamp(100, 0), older)
    history.put(vision.Stamp(101, 0), latest)
    selected, why_snap = vision.snap_select_id("100.000000000:0", latest, history)
    assert why_snap == ""
    assert selected == "101.000000000:1", (
        f"F2: snap index rewrite selected {selected!r} "
        f"(clicked hammer at old index 0, latest[0] is screwdriver)"
    )
    array, why = vision.array_for_snap_grasp(
        detection_id="100.000000000:0", last=latest, history=history
    )
    assert why == ""
    assert array is latest


def test_f2_snap_refuses_duplicate_label_instead_of_old_id_or_wrong_index() -> None:
    """최신 프레임에 클릭 라벨이 2개면 옛 ID를 유지하거나 인덱스를 찍지 않고 실패한다."""

    vision = _vision()
    clicked = "100.000000000:0"
    older = NS(detections=[_det(clicked, "hammer")])
    latest = NS(
        detections=[
            _det("101.000000000:0", "hammer"),
            _det("101.000000000:1", "hammer"),
        ]
    )
    history = vision.DetectionHistory(size=4)
    history.put(vision.Stamp(100, 0), older)
    new_id, why = vision._latest_id_for_clicked_label(
        detection_id=clicked, last=latest, history=history
    )
    assert new_id is None, f"F2: duplicate label remapped to {new_id!r}"
    assert "exactly one" in why
    array, array_why = vision.array_for_snap_grasp(
        detection_id=clicked, last=latest, history=history
    )
    assert array is None
    assert "exactly one" in array_why
    selected, why_snap = vision.snap_select_id(clicked, latest, history)
    assert selected == ""
    assert "exactly one" in why_snap


def test_f2_snap_refuses_missing_label_instead_of_old_id_or_wrong_index() -> None:
    """최신 프레임에 클릭 라벨이 0개면 옛 ID를 유지하거나 다른 물체를 찍지 않고 실패한다."""

    vision = _vision()
    clicked = "100.000000000:0"
    older = NS(detections=[_det(clicked, "hammer")])
    latest = NS(detections=[_det("101.000000000:0", "screwdriver")])
    history = vision.DetectionHistory(size=4)
    history.put(vision.Stamp(100, 0), older)
    new_id, why = vision._latest_id_for_clicked_label(
        detection_id=clicked, last=latest, history=history
    )
    assert new_id is None, f"F2: missing label remapped to {new_id!r}"
    assert "exactly one" in why
    array, array_why = vision.array_for_snap_grasp(
        detection_id=clicked, last=latest, history=history
    )
    assert array is None
    assert "exactly one" in array_why
    selected, why_snap = vision.snap_select_id(clicked, latest, history)
    assert selected == ""
    assert "exactly one" in why_snap


def test_f3_frozen_posx_must_not_pair_later_live_tcp_with_capture_stamp() -> None:
    """촬영 stamp 키에 이후 live TCP를 저장하면 Δp가 그대로 좌표 오차가 된다."""

    history = PosxHistory()
    history.put((1, 0), (0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    history.put((2, 0), (10.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    capture = history.nearest(1, 0)
    frozen = FrozenPosx().for_stamp(1, 0, capture)
    identity = Rigid(HAND_EYE_TCP, HAND_EYE_CAMERA, _IDENTITY_R, (0.0, 0.0, 0.0))
    point = (0.0, 0.0, 0.5)
    quat = (0.0, 0.0, 0.0, 1.0)
    at_capture = camera_pose_to_base(
        point, quat, tcp_posx=(0.0, 0.0, 0.0, 0.0, 0.0, 0.0), gripper_from_camera=identity
    )[0]
    actual = camera_pose_to_base(point, quat, tcp_posx=frozen, gripper_from_camera=identity)[0]
    error_mm = math.dist(at_capture, actual) * 1000.0
    assert error_mm < 0.01, (
        f"F3: freeze bound a later live TCP to the capture stamp ({error_mm:.6f} mm error)"
    )
    unstamped = PosxHistory()
    unstamped.put((0, 0), (10.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match="stamp"):
        unstamped.nearest(1, 0)


def test_f3_snapshot_handler_must_keep_observation_time() -> None:
    source = _fn_source(WORKER_PY, "_on_snapshot")
    assert "observed_at" in source, (
        "F3: _on_snapshot stores TCP six-tuple without the snapshot observed_at"
    )
    assert "_posx_history.put" in source


def test_f3_execute_refuses_stamp_zero_without_driving_hardware() -> None:
    """stamp (0,0) 은 MoveLine 전에 실패한다. HTTP 422 가 아니라 ROS success=false."""

    answer, probe = _execute_motion_stage(stamp_sec=0, stamp_nanosec=0)
    assert answer.success is False
    assert "stamp" in answer.message
    assert probe.calls == []
    assert probe.ready_checks == 0


def test_f3_capture_posx_must_sit_within_one_second_of_the_stamp() -> None:
    """촬영 stamp와 TCP ``observed_at`` 이 1초를 넘으면 그 TCP를 쓰지 않는다.

    ExecuteMotionStage 의 wall-clock 나이는 이 게이트가 아니다. camera→base
    는 ``PosxHistory.nearest`` / ``freeze_capture_posx`` 가 고른 posx 다
    (``CAPTURE_POSX_WINDOW_S``, #723). base_link Execute 는 이 창을 타지 않는다.
    """

    assert CAPTURE_POSX_WINDOW_S == pytest.approx(1.0)
    history = PosxHistory()
    at_capture = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    two_seconds_later = (10.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    history.put((1, 0), at_capture)
    history.put((3, 0), two_seconds_later)
    matched = history.nearest(1, 0)
    assert matched == at_capture
    with pytest.raises(ValueError, match="no stamped TCP"):
        history.nearest(5, 0)
    frozen = FrozenPosx()
    held = freeze_capture_posx(frozen, history, 1, 0)
    assert held == at_capture
    with pytest.raises(ValueError, match="no stamped TCP"):
        freeze_capture_posx(FrozenPosx(), history, 5, 0)


def test_f4_preclose_measured_width_must_clear_target_opening() -> None:
    """40 mm 후보에 실측 5 mm는 DESCEND 전에 거절돼야 한다.

    실측 유한성만 보는 ``_measured_preclose_width_m`` 이 아니라, 물체 폭과
    비교하는 게이트가 있어야 한다. 그 함수에 target 인자를 끼워 넣는 호출은
    계약이 아니다.
    """

    tree = ast.parse(USECASE_PY.read_text(encoding="utf-8"))
    names = {
        child.name
        for child in ast.walk(tree)
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert "_preclose_clears_object" in names, (
        "F4: no clearance helper; measured width is accepted if it is positive"
    )
    clears = _extract(USECASE_PY, "_preclose_clears_object")
    with pytest.raises(ValueError, match="narrower"):
        clears(measured_m=0.005, object_width_m=0.040)


@pytest.mark.xfail(strict=True, reason="audit F5 preflight GO skips workspace/hand-eye/P&P")
def test_f5_preflight_must_gate_workspace_handeye_and_pnp_config() -> None:
    script = PREFLIGHT.read_text(encoding="utf-8").lower()
    missing = [
        token for token in ("workspace_bounds", "handeye", "pick_and_place") if token not in script
    ]
    assert not missing, f"F5: preflight GO does not inspect {missing}"


@pytest.mark.xfail(
    strict=True,
    reason="audit F6 start-only J5; path IK is #611 / 큐 55, not a comment grep",
)
def test_f6_move_line_must_recheck_j5_along_path_not_start_only() -> None:
    start = (0.0, 0.0, 0.0, 0.0, math.radians(20.0), 0.0)
    middle = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert wrist_singularity_problem(start) is None
    assert wrist_singularity_problem(middle) is not None
    source = NODE_PY.read_text(encoding="utf-8")
    begin = source.index("def _run_move_line")
    nxt = source.find("\n    def ", begin + 1)
    body = source[begin:nxt]
    loop = body[body.find("while ") :] if "while " in body else ""
    assert "wrist_singularity_problem" in loop, (
        "F6: J5 gate is not inside the motion-watch loop; "
        "start-only 20°→0°→−20° is not a path proof"
    )


def test_f7_ros_gripper_observe_is_none_while_srv_has_no_status() -> None:
    """GripperCommand.srv 에 status 모드가 없다. 가짜 폭을 합성하지 않는다."""

    observe = _extract(ADAPTER_PY, "observe")
    result = asyncio.run(observe(NS()))
    assert result is None
    request_fields = _srv_request_fields(GRIPPER_SRV)
    assert "mode" in request_fields
    assert "status" not in {name.lower() for name in request_fields}


@pytest.mark.xfail(strict=True, reason="audit F7 after-lift skips when observe() is None")
def test_f7_after_lift_must_not_skip_when_observe_returns_none() -> None:
    source = _fn_source(USECASE_PY, "_verify_after_lift")
    skipped = (
        "observed is None" in source and "return" in source.split("observed is None", 1)[-1][:120]
    )
    assert not skipped, "F7: _verify_after_lift returns without a verdict when observe() is None"


def test_vision_tf_quaternion_zero_and_nan_are_refused() -> None:
    zero = keep_grasp_orientation((0.0, 0.0, 0.0, 0.0))
    nan = keep_grasp_orientation((math.nan, 0.0, 0.0, 1.0))
    assert isinstance(zero, str), zero
    assert isinstance(nan, str), nan
    with pytest.raises(ValueError):
        _unit_xyzw("camera orientation", (0.0, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError):
        _unit_xyzw("camera orientation", (math.nan, 0.0, 0.0, 1.0))
    problem = move_line_problem(
        _move_line(orientation_xyzw=(0.0, 0.0, 0.0, 0.0)),
        base_frame=_BASE,
        workspace=_WIDE_BOX,
    )
    assert problem is not None and "quaternion" in problem


def test_unstamped_move_line_and_freeze_are_refused() -> None:
    problem = move_line_problem(
        _move_line(stamp_sec=0, stamp_nanosec=0),
        base_frame=_BASE,
        workspace=_WIDE_BOX,
    )
    assert problem is not None and "stamp" in problem
    with pytest.raises(ValueError, match="stamp"):
        FrozenPosx().for_stamp(0, 0, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    worker = WORKER_PY.read_text(encoding="utf-8")
    assert "request.stamp.sec == 0" in worker
    assert "request.stamp.nanosec == 0" in worker


def test_frame_mismatch_camera_metres_are_not_base_metres() -> None:
    problem = move_line_problem(
        _move_line(frame_id="camera_color_optical_frame"),
        base_frame=_BASE,
        workspace=_WIDE_BOX,
    )
    assert problem is not None
    assert "frame" in problem
    worker = _fn_source(WORKER_PY, "_on_execute")
    assert "neither" in worker and "CAMERA_FRAME" in worker and "BASE_FRAME" in worker


def test_http_and_domain_commands_forbid_arbitrary_keys() -> None:
    with pytest.raises(ValidationError):
        RobotCommandRequest.model_validate(
            {
                "command_id": "cmd-1",
                "kind": "stop",
                "posx": [400.0, 0.0, 100.0, 0.0, 180.0, 0.0],
            }
        )
    with pytest.raises(ValidationError):
        PickAndPlaceRequest.model_validate(
            {"detection_id": "17.000000005:0", "chosen_by": "operator"}
        )
    web = make_client(robot=FakeRobotControl())
    robot_reply = web.post(
        "/api/robot/commands",
        json={
            "command_id": "cmd-1",
            "kind": "stop",
            "movej": [0, 0, 0, 0, 0, 0],
        },
    )
    assert robot_reply.status_code == 422
    pnp_reply = web.post(
        "/api/tasks/pick_and_place",
        json={"detection_id": "17.000000005:0", "sol_space": 2},
    )
    assert pnp_reply.status_code == 422


def test_doosan_service_request_closed_field_set() -> None:
    move_fields = _srv_request_fields(MOVE_LINE_SRV)
    execute_fields = _srv_request_fields(EXECUTE_SRV)
    gripper_fields = _srv_request_fields(GRIPPER_SRV)
    assert move_fields == frozenset(
        {
            "target",
            "speed_ratio",
            "accel_ratio",
            "timeout_ms",
            "has_surface_floor",
            "surface_floor_m",
        }
    )
    assert execute_fields == frozenset(
        {
            "command_id",
            "stage",
            "frame_id",
            "stamp",
            "pose",
            "speed_ratio",
            "accel_ratio",
            "timeout_ms",
            "pre_grasp_offset_m",
            "grasp_z_offset_m",
            "has_support_surface",
            "support_surface_point",
        }
    )
    assert gripper_fields == frozenset({"mode", "width_m", "force_n"})
    sample = _move_line()
    payload = {name: getattr(sample, name) for name in MoveLineRequest.__dataclass_fields__}
    with pytest.raises(TypeError):
        MoveLineRequest(**payload, posx=[0.0] * 6)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        IncomingCommand(command_id="c", kind="stop", script="movel")
    assert not any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in inspect.signature(DsrDriver.send_move_line).parameters.values()
    )
    adapter = ADAPTER_PY.read_text(encoding="utf-8")
    assigned = set()
    in_move = False
    for line in adapter.splitlines():
        if "def move_line" in line:
            in_move = True
            continue
        if in_move and line.startswith("    async def "):
            break
        if in_move and "request." in line:
            name = line.split("request.", 1)[1].split("=", 1)[0].strip().split(".", 1)[0]
            assigned.add(name)
    assert assigned <= execute_fields
