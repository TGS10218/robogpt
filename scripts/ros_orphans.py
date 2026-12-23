#!/usr/bin/env python3
"""Find ROS node processes that outlived the launch that started them.

Killing a bringup with a pattern leaves its children alive: they are reparented
to init/user-systemd and keep their node names in the graph. The next bringup
then registers the same names twice, and on 2026-09-09 the survivor held
``/dsr01/dsr_api`` so ``robot_control_node`` deadlocked in ``_bind_dsr()``
(T-SAFE record §2-3, reproduced twice). ``ros2 node list`` shows the duplicate
but not which process to kill.

Three rules decide, and **all three must hold** before a process is called
stale. Each one exists because the cheap version of it was wrong on this rig:

1. *Another live process runs the same node executable.* A lone process is
   never stale — the harm being prevented is a name collision, and one process
   cannot collide with itself.
2. *This one is older.* The newest is what the operator just started.
3. *Its parent is no longer a ROS launcher.* A child of a live ``ros2 launch``
   belongs to that launch even when an older twin exists; the reparented one
   is the leftover.

Candidates are fenced to executables under known ROS install roots, so nothing
outside the robot stack can be selected however the rules fall.

Reporting is the default. ``--check`` exits non-zero when anything is stale, so
it can gate a bringup. ``--kill`` terminates the listed PIDs — explicit PIDs
only, never a pattern: ``pkill -f`` matched this repo's own tool shell three
times on 09-09, and ``pgrep -x`` misses a node whose ``comm`` is truncated at
15 characters. An empty kill list is reported as such and never as success
(lessons master-pc.md §I-1, §I-2).
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

#: Executables under these roots may be selected. Anything else is out of scope
#: whatever the rules say — a fence, not a heuristic.
ROS_ROOTS = (
    "/opt/ros/",
    "/opt/rokey_ws/",
    "/rokey_p2_ws/",
    "/cobot2_ws/",
)

#: argv[0] values that launch nodes rather than being one. A ``ros2 run``
#: wrapper carries the node name in its arguments but is not the node, so it is
#: never a kill candidate; it is still read, to tell whether a parent is alive.
LAUNCHER_NAMES = frozenset({"ros2"})

#: Interpreters to look past when naming the executable.
INTERPRETERS = frozenset({"python", "python3", "python3.12", "env"})

TERM_GRACE_S = 5.0
POLL_S = 0.1


@dataclass(frozen=True)
class Process:
    """One process, as much as classification needs. No /proc access here."""

    pid: int
    ppid: int
    start_ticks: int
    argv: tuple[str, ...]

    @property
    def node_key(self) -> str | None:
        """Basename of the executable, looking past an interpreter.

        ``None`` when the process is not a ROS node executable: an interpreter
        with no script, a launcher, or a path outside :data:`ROS_ROOTS`.
        """

        return node_key(self.argv)


def node_key(argv: tuple[str, ...] | list[str]) -> str | None:
    """The node executable's basename, or None when this is not a node."""

    tokens = [token for token in argv if token and not token.startswith("-")]
    if not tokens:
        return None
    index = 0
    if Path(tokens[0]).name in INTERPRETERS:
        index = 1
        if index >= len(tokens):
            return None
    path = tokens[index]
    name = Path(path).name
    if name in LAUNCHER_NAMES or name in INTERPRETERS:
        return None
    if not any(root in path for root in ROS_ROOTS):
        return None
    return name


def is_launcher(process: Process) -> bool:
    """True when this process launches nodes (``ros2 launch`` / ``ros2 run``)."""

    tokens = [token for token in process.argv if token and not token.startswith("-")]
    if not tokens:
        return False
    index = 1 if Path(tokens[0]).name in INTERPRETERS else 0
    if index >= len(tokens):
        return False
    return Path(tokens[index]).name in LAUNCHER_NAMES


def classify(processes: list[Process]) -> tuple[list[Process], list[Process]]:
    """Split node processes into ``(stale, current)``.

    Only processes that pass all three rules land in ``stale``. Everything the
    fence admits but the rules spare is ``current``, so a caller can print what
    was considered rather than only what was chosen.
    """

    launcher_pids = {process.pid for process in processes if is_launcher(process)}

    candidates = [process for process in processes if process.node_key is not None]
    groups: dict[str, list[Process]] = {}
    for process in candidates:
        key = process.node_key
        assert key is not None
        groups.setdefault(key, []).append(process)

    stale: list[Process] = []
    current: list[Process] = []
    for group in groups.values():
        if len(group) < 2:
            current.extend(group)
            continue
        newest = max(process.start_ticks for process in group)
        for process in group:
            older = process.start_ticks < newest
            # "Parent is gone" is not `ppid not in processes`: a reparented
            # child gets pid 1 or the user systemd, and those are alive. What
            # marks the leftover is that nothing launching it is its parent.
            parent_launches = process.ppid in launcher_pids
            if older and not parent_launches:
                stale.append(process)
            else:
                current.append(process)
    stale.sort(key=lambda process: process.pid)
    current.sort(key=lambda process: process.pid)
    return stale, current


def read_processes(proc_root: str = "/proc") -> list[Process]:
    """Read every readable process. ``/proc`` directly — no ``ps`` parsing.

    A process that exits mid-scan is skipped rather than raising: the scan is a
    snapshot, and a disappearing PID is one fewer thing to worry about.
    """

    processes: list[Process] = []
    for entry in os.listdir(proc_root):
        if not entry.isdigit():
            continue
        pid = int(entry)
        base = Path(proc_root) / entry
        try:
            raw = (base / "cmdline").read_bytes()
            stat = (base / "stat").read_text()
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        argv = tuple(part for part in raw.decode("utf-8", "replace").split("\0") if part)
        if not argv:
            continue
        # `comm` may contain spaces and parentheses; fields after the last ')'
        # are positional (proc(5)): ppid is 2nd, starttime 20th.
        try:
            tail = stat[stat.rindex(")") + 1 :].split()
            ppid = int(tail[1])
            start_ticks = int(tail[19])
        except (ValueError, IndexError):
            continue
        processes.append(Process(pid=pid, ppid=ppid, start_ticks=start_ticks, argv=argv))
    return processes


def _format(process: Process) -> str:
    return f"  pid {process.pid:>7}  ppid {process.ppid:>7}  {' '.join(process.argv)[:88]}"


def _terminate(stale: list[Process]) -> int:
    """SIGTERM, bounded wait, then SIGKILL what remains. Returns exit status."""

    if not stale:
        # An empty list here means --kill ran with nothing to kill. Say so; do
        # not print a success line that reads like a cleanup happened (§I-1).
        print("kill: nothing was stale, so nothing was signalled")
        return 0

    for process in stale:
        try:
            os.kill(process.pid, signal.SIGTERM)
            print(f"kill: SIGTERM -> {process.pid}")
        except ProcessLookupError:
            print(f"kill: {process.pid} already gone")
        except PermissionError:
            print(f"kill: {process.pid} refused (not ours)")

    deadline = time.monotonic() + TERM_GRACE_S
    while time.monotonic() < deadline:
        if not any(Path(f"/proc/{process.pid}").exists() for process in stale):
            break
        time.sleep(POLL_S)

    survivors = [process for process in stale if Path(f"/proc/{process.pid}").exists()]
    for process in survivors:
        try:
            os.kill(process.pid, signal.SIGKILL)
            print(f"kill: SIGKILL -> {process.pid}")
        except ProcessLookupError:
            pass
        except PermissionError:
            print(f"kill: {process.pid} refused (not ours)")

    time.sleep(POLL_S)
    left = [process for process in stale if Path(f"/proc/{process.pid}").exists()]
    if left:
        print(f"kill: FAILED, still alive: {[process.pid for process in left]}")
        return 1
    print(f"kill: cleared {len(stale)} process(es)")
    print("verify next: ros2 node list  (no name should appear twice)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 when anything is stale (gate a bringup with this)",
    )
    parser.add_argument(
        "--kill",
        action="store_true",
        help="SIGTERM then SIGKILL the stale PIDs (explicit PIDs only)",
    )
    args = parser.parse_args(argv)

    stale, current = classify(read_processes())

    print(f"node processes under ROS roots: {len(stale) + len(current)}")
    if current:
        print("current:")
        for process in current:
            print(_format(process))
    if stale:
        print(f"STALE ({len(stale)}) — older twin, parent is not a live launcher:")
        for process in stale:
            print(_format(process))
    else:
        print("stale: none")

    if args.kill:
        return _terminate(stale)
    if args.check:
        return 1 if stale else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
