"""T-QA-MAX — WorkspaceBox 대체(Override) 원칙 · AST 가드.

09-10: 스펀지 받침을 치웠는데 정적 10 mm 바닥이 관측 0 mm 를 이기고
z=0.0026 m 파지를 거절했다. 관측 지지면이 정적 치구를 **대체**해야 한다
(둘의 max 가 아니고, 관측을 무시하는 것도 아니다).

구현을 고치지 않는다. 실기·live API·ros2 service call 없음.
관측은 `MoveLine.has_surface_floor` / `surface_floor_m`(base_link Z)으로
나른다. 정적 치구는 `WorkspaceBox.surface_floor_m` 이고, 요청에 관측이
있으면 그것을 대체한다. `replace()` 는 치구 파라미터를 다시 박는 경로의
잠금으로 남긴다.
"""

from __future__ import annotations

import ast
import sys
from dataclasses import replace

import pytest
from harness import ROOT

ROBOT_PKG = ROOT / "ros2" / "rokey_p2_robot"
if str(ROBOT_PKG) not in sys.path:
    sys.path.insert(0, str(ROBOT_PKG))

from rokey_p2_robot.dispatch import (  # noqa: E402
    MoveLineRequest,
    WorkspaceBox,
    move_line_problem,
)

DISPATCH_PY = ROBOT_PKG / "rokey_p2_robot" / "dispatch.py"

# tests/test_move_line.py TestTheWorkspaceGate 와 같은 도달 상자.
ENVELOPE_MIN_M = (0.10, -0.60, -0.02)
ENVELOPE_MAX_M = (0.80, 0.60, 0.90)
SPONGE_FLOOR_M = 0.010
OBSERVED_BARE_M = 0.000
STAIR_FLOOR_M = 0.050
# 09-10 실측 목표: 스펀지 10 mm 보다 7.4 mm 아래.
GRASP_Z_M = 0.0026
STAIR_BELOW_M = 0.045
TARGET_XY = (0.40, 0.0)
BASE = "base_link"

_SUPPORT_TOKENS = ("work-surface", "observed support", "support plane", "fixture limit")


def _sponge_box() -> WorkspaceBox:
    return WorkspaceBox(min_m=ENVELOPE_MIN_M, max_m=ENVELOPE_MAX_M, surface_floor_m=SPONGE_FLOOR_M)


def _pose(z_m: float) -> tuple[float, float, float]:
    return (TARGET_XY[0], TARGET_XY[1], z_m)


def _request(
    z_m: float,
    *,
    has_surface_floor: bool = False,
    surface_floor_m: float = 0.0,
) -> MoveLineRequest:
    return MoveLineRequest(
        frame_id=BASE,
        stamp_sec=1788,
        stamp_nanosec=500,
        position_m=_pose(z_m),
        orientation_xyzw=(0.0, 0.0, 0.0, 1.0),
        speed_ratio=0.2,
        accel_ratio=0.2,
        timeout_ms=8000,
        has_surface_floor=has_surface_floor,
        surface_floor_m=surface_floor_m,
    )


def _names_support_plane(message: str) -> bool:
    lower = message.lower()
    return any(token in lower for token in _SUPPORT_TOKENS)


def _workspace_box_class() -> ast.ClassDef:
    source = DISPATCH_PY.read_text(encoding="utf-8")
    return next(
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ClassDef) and node.name == "WorkspaceBox"
    )


def test_workspace_box_does_not_call_min_max_or_clamp() -> None:
    """A call would quietly repair the target. Walk Call nodes, not the text —
    the class docstring names those words on purpose.
    """

    box = _workspace_box_class()
    called = {
        child.func.id
        for child in ast.walk(box)
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
    }
    assert not called & {"min", "max", "clamp"}, (
        f"the box repairs the target instead of refusing it: {called}"
    )


def test_static_ten_mm_sponge_refuses_the_09_10_bare_grasp() -> None:
    """Without the override the 09-10 failure is still the static 10 mm floor."""

    box = _sponge_box()
    assert box.z_floor_m == pytest.approx(SPONGE_FLOOR_M)
    refusal = box.outside(_pose(GRASP_Z_M))
    assert refusal is not None
    assert _names_support_plane(refusal)
    problem = move_line_problem(_request(GRASP_Z_M), base_frame=BASE, workspace=box)
    assert problem is not None
    assert "outside the configured workspace" in problem


def test_observed_zero_replaces_static_ten_mm_not_the_max_of_both() -> None:
    """Live plane at 0.000 injected onto a 10 mm static fixture.

    The final floor must be the observation, not 10 mm. max(static, observed)
    would keep the sponge and recreate 09-10. Constructing a new box with the
    observed value as the fixture still models a parameter rewrite; the
    production path is the per-request argument on the same 10 mm box.
    """

    static = _sponge_box()
    observed = replace(static, surface_floor_m=OBSERVED_BARE_M)
    assert observed.z_floor_m == pytest.approx(OBSERVED_BARE_M)
    assert observed.z_floor_m != pytest.approx(SPONGE_FLOOR_M)
    assert observed.outside(_pose(GRASP_Z_M)) is None
    assert move_line_problem(_request(GRASP_Z_M), base_frame=BASE, workspace=observed) is None
    assert static.outside(_pose(GRASP_Z_M), observed_surface_floor_m=OBSERVED_BARE_M) is None
    assert (
        move_line_problem(
            _request(GRASP_Z_M, has_surface_floor=True, surface_floor_m=OBSERVED_BARE_M),
            base_frame=BASE,
            workspace=static,
        )
        is None
    )


def test_numeric_zero_is_an_observation_not_an_unset_floor() -> None:
    """0.000 m is 'the table is the floor'. None is 'no fixture stated'."""

    zero = replace(_sponge_box(), surface_floor_m=0.0)
    unset = WorkspaceBox(min_m=ENVELOPE_MIN_M, max_m=ENVELOPE_MAX_M, surface_floor_m=None)
    assert zero.z_floor_m == pytest.approx(0.0)
    assert unset.z_floor_m == pytest.approx(ENVELOPE_MIN_M[2])
    assert zero.z_floor_m != unset.z_floor_m


def test_observed_stair_refuses_targets_at_or_below_45_mm_as_support_plane() -> None:
    """관측 0.050 m. z≤0.045 m 은 도달 범위(-20 mm)가 아니라 지지면 사유로 거절."""

    observed = replace(_sponge_box(), surface_floor_m=STAIR_FLOOR_M)
    assert observed.z_floor_m == pytest.approx(STAIR_FLOOR_M)
    for z_m in (STAIR_BELOW_M, 0.000, GRASP_Z_M):
        refusal = observed.outside(_pose(z_m))
        assert refusal is not None, f"z={z_m} m must be refused on a 50 mm stair"
        assert _names_support_plane(refusal), refusal
        assert "reach envelope would allow" in refusal
        problem = move_line_problem(_request(z_m), base_frame=BASE, workspace=observed)
        assert problem is not None
        assert _names_support_plane(problem)
        # 도달 범위 후퇴로 읽히면 안 된다 — 단독 사유가 envelope minimum 이면 실패.
        assert "below the reach envelope minimum" not in problem
    assert observed.outside(_pose(STAIR_FLOOR_M)) is None
    assert observed.outside(_pose(STAIR_FLOOR_M + 0.001)) is None
