"""Contract tests for the stale-ROS-node scan.

The scan decides what gets killed on the one machine with a real robot, so the
tests pin the *refusals* as hard as the selections. Every case below is either
the 2026-09-09 graph as it actually stood, or a shape that would make the naive
version of a rule delete something it must not.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ros_orphans.py"

JSP = "/opt/ros/jazzy/lib/joint_state_publisher/joint_state_publisher"
RSP = "/opt/ros/jazzy/lib/robot_state_publisher/robot_state_publisher"
CONTROL = "/home/rokey/rokey_p2_ws/install/rokey_p2_robot/lib/rokey_p2_robot/robot_control_node"
ROS2 = "/opt/ros/jazzy/bin/ros2"
USER_SYSTEMD = 2581


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ros_orphans", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ros_orphans"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def orphans() -> ModuleType:
    return _load()


def _process(module: ModuleType, pid: int, ppid: int, ticks: int, *argv: str):
    return module.Process(pid=pid, ppid=ppid, start_ticks=ticks, argv=tuple(argv))


def _graph_2026_09_09(module: ModuleType) -> list:
    """The graph this script was written for.

    14:46 bringup was killed with a pattern; its two publishers were reparented
    to user systemd and stayed. 15:48 brought up a second set under a live
    ``ros2 launch``. ``ros2 node list`` showed each name twice.
    """

    return [
        # The reparenting target must be in the table. Leaving it out is how
        # the first version of this fixture hid a real bug: the rule had been
        # written as "the parent pid is gone", which is never true on a live
        # machine because user systemd is alive. The live run caught it; these
        # tests did not (lessons cross-checks.md — a sample can hide the error).
        _process(module, USER_SYSTEMD, 1, 1, "/usr/lib/systemd/systemd", "--user"),
        _process(module, 996410, 1, 5000, "/usr/bin/python3", ROS2, "launch", "m0609_rg2_bringup"),
        _process(module, 932243, USER_SYSTEMD, 4000, "/usr/bin/python3", JSP),
        _process(module, 932244, USER_SYSTEMD, 4000, RSP, "--ros-args"),
        _process(module, 996436, 996410, 5001, "/usr/bin/python3", JSP),
        _process(module, 996437, 996410, 5001, RSP, "--ros-args"),
    ]


def test_the_two_reparented_publishers_are_the_only_stale_ones(orphans: ModuleType) -> None:
    stale, current = orphans.classify(_graph_2026_09_09(orphans))

    assert [process.pid for process in stale] == [932243, 932244]
    assert 996436 in [process.pid for process in current]
    assert 996437 in [process.pid for process in current]


def test_a_lone_node_is_never_stale_however_old(orphans: ModuleType) -> None:
    """One process cannot collide with itself, so age and parent do not matter."""

    processes = [_process(orphans, 700, USER_SYSTEMD, 1, "/usr/bin/python3", JSP)]

    stale, current = orphans.classify(processes)

    assert stale == []
    assert [process.pid for process in current] == [700]


def test_an_older_twin_under_a_live_launch_is_spared(orphans: ModuleType) -> None:
    """Two launches running on purpose (e.g. an isolated domain) is not a leak.

    Age alone would delete a node whose launch is still holding it.
    """

    processes = [
        _process(orphans, 100, 1, 10, "/usr/bin/python3", ROS2, "launch", "a"),
        _process(orphans, 200, 1, 20, "/usr/bin/python3", ROS2, "launch", "b"),
        _process(orphans, 101, 100, 11, "/usr/bin/python3", JSP),
        _process(orphans, 201, 200, 21, "/usr/bin/python3", JSP),
    ]

    stale, _ = orphans.classify(processes)

    assert stale == []


def test_the_newest_is_never_selected(orphans: ModuleType) -> None:
    """Even reparented, the newest process is what the operator just started."""

    processes = [
        _process(orphans, 300, USER_SYSTEMD, 10, "/usr/bin/python3", JSP),
        _process(orphans, 400, USER_SYSTEMD, 20, "/usr/bin/python3", JSP),
    ]

    stale, current = orphans.classify(processes)

    assert [process.pid for process in stale] == [300]
    assert [process.pid for process in current] == [400]


def test_a_ros2_run_wrapper_is_not_a_kill_candidate(orphans: ModuleType) -> None:
    """``ros2 run X Y`` carries the node name but is not the node.

    Keying on the wrapper would group unrelated nodes under ``ros2`` and could
    select a live wrapper whose node is running fine.
    """

    wrapper = _process(
        orphans,
        997072,
        1,
        100,
        "/usr/bin/python3",
        ROS2,
        "run",
        "rokey_p2_robot",
        "robot_control_node",
    )

    assert orphans.node_key(wrapper.argv) is None
    assert orphans.is_launcher(wrapper) is True

    stale, _ = orphans.classify([wrapper, _process(orphans, 997093, 997072, 101, CONTROL)])

    assert stale == []


def test_processes_outside_ros_roots_are_never_candidates(orphans: ModuleType) -> None:
    """The fence holds even when every rule would otherwise fire."""

    processes = [
        _process(
            orphans,
            10,
            USER_SYSTEMD,
            1,
            "/usr/bin/python3",
            "/home/rokey/mine/joint_state_publisher",
        ),
        _process(
            orphans,
            11,
            USER_SYSTEMD,
            2,
            "/usr/bin/python3",
            "/home/rokey/mine/joint_state_publisher",
        ),
    ]

    stale, current = orphans.classify(processes)

    assert stale == []
    assert current == []


def test_a_reparented_child_is_stale_even_though_its_new_parent_is_alive(
    orphans: ModuleType,
) -> None:
    """The live-machine case: ppid is user systemd, which is very much running.

    A rule phrased as "the parent pid is gone" passes every synthetic graph
    that omits systemd and then selects nothing on the real robot.
    """

    processes = [
        _process(orphans, USER_SYSTEMD, 1, 1, "/usr/lib/systemd/systemd", "--user"),
        _process(orphans, 500, USER_SYSTEMD, 10, "/usr/bin/python3", JSP),
        _process(orphans, 600, 1, 20, "/usr/bin/python3", ROS2, "launch", "b"),
        _process(orphans, 601, 600, 21, "/usr/bin/python3", JSP),
    ]

    stale, current = orphans.classify(processes)

    assert [process.pid for process in stale] == [500]
    assert [process.pid for process in current] == [601]


def test_node_key_looks_past_the_interpreter_and_keeps_the_executable(orphans: ModuleType) -> None:
    assert orphans.node_key(("/usr/bin/python3", JSP)) == "joint_state_publisher"
    assert orphans.node_key((RSP, "--ros-args", "-r", "__ns:=/dsr01")) == "robot_state_publisher"
    assert orphans.node_key((CONTROL,)) == "robot_control_node"
    assert orphans.node_key(("/usr/bin/python3",)) is None
    assert orphans.node_key(()) is None


def test_read_processes_sees_this_very_test_run(orphans: ModuleType) -> None:
    """The /proc reader is real, not a stub — it must find our own pid."""

    import os

    pids = {process.pid for process in orphans.read_processes()}

    assert os.getpid() in pids


def test_kill_reports_an_empty_list_as_such_and_not_as_a_cleanup(
    orphans: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """09-09: an empty kill list read as success left a robot powered 6m25s."""

    status = orphans._terminate([])
    printed = capsys.readouterr().out

    assert status == 0
    assert "nothing was stale" in printed
    assert "cleared" not in printed


def test_check_exits_nonzero_only_when_something_is_stale(
    orphans: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(orphans, "read_processes", lambda: _graph_2026_09_09(orphans))
    assert orphans.main(["--check"]) == 1
    assert orphans.main([]) == 0

    monkeypatch.setattr(orphans, "read_processes", list)
    assert orphans.main(["--check"]) == 0
