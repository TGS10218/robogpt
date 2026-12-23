"""Contract tests for the pre-round preflight.

The preflight runs on the one machine with a real robot, before people stand
next to it. Two of its promises are the kind that a comment cannot keep, so
they are pinned here: it never commands motion, and it never identifies a
process with the two forms that misfired on 09-09.

It also pins how the script reads a number out of printed text. `[0-9.]+$`
dropped the minus sign and split `1e-05` into `05`, which turned a closed
gripper service into a green gate — the exact shape of false success this
repo keeps re-finding.

The rest is behaviour: a stubbed environment where every gate can be made to
pass or fail one at a time, so a green run means the gates were exercised
rather than skipped.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "preflight.sh"

#: Motion verbs that would move the arm. `home` is the one §9 step this file
#: deliberately leaves to a person (AGENTS.md 「마스터(클로드)」).
MOTION_MARKERS = (
    '"kind": "home"',
    "'kind': 'home'",
    "kind=home",
    "/api/robot/commands",
    "move_line",
    "move_joint",
    "MoveJoint",
    "MoveLine",
    "servo_off",
    "emergency_stop",
)

#: Process-identification forms that lied in both directions on 09-09.
BANNED_PROCESS_FORMS = ("pkill -f", "pgrep -f", "pgrep -x", "pkill -9")


def test_the_preflight_never_commands_robot_motion() -> None:
    """A preflight that can move the arm is a different, human-gated thing."""

    source = SCRIPT.read_text(encoding="utf-8")
    body = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))

    for marker in MOTION_MARKERS:
        assert marker not in body, f"preflight would command motion: {marker}"


def test_the_preflight_does_not_use_the_process_forms_that_lied() -> None:
    """`pkill -f` killed this repo's own shell three times on 09-09.

    `pgrep -x` truncates `comm` at 15 characters and reported live nodes as
    gone. Both are banned outright; the one allowed form is a `ps` pipe with a
    character class (lessons master-pc.md §I-2).
    """

    source = SCRIPT.read_text(encoding="utf-8")
    body = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))

    for form in BANNED_PROCESS_FORMS:
        assert form not in body, f"preflight uses a banned process form: {form}"

    assert "ps -eo" in body, "preflight must identify processes with a ps pipe"


def test_the_preflight_is_read_only_without_fix() -> None:
    """Every state-changing command sits behind the --fix branch.

    Without this, a bare run on a shared machine could restart a container or
    kill a node while another session is mid-round.
    """

    source = SCRIPT.read_text(encoding="utf-8")
    changing = ("--kill", "docker compose", "pull --ff-only")

    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or not any(verb in stripped for verb in changing):
            continue
        # Each such line must be inside a FIX branch: the script guards them
        # with `if [ "$FIX" = "1" ]`, so the literal must appear after one.
        assert "$FIX" in source[: source.index(line) + len(line)], (
            f"state-changing command not behind --fix: {stripped}"
        )


def _helper_defs() -> str:
    """The two value-reading helpers, lifted out of the script to be called.

    They are one-liners on purpose: a test can source them without running the
    script, which shells out to ros2 the moment it is executed.
    """

    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    defs = [line for line in lines if line.startswith(("number() {", "nonpositive() {"))]
    assert len(defs) == 2, "preflight must define number() and nonpositive() as one-liners"
    return "\n".join(defs)


def _bash(script: str, argument: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", f"{_helper_defs()}\n{script}", "_", argument],
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize(
    "printed",
    ["-0.005", "1e-05", "-1.5e-3", "0.0", "0.123"],
    ids=["negative", "exponent", "negative-exponent", "zero", "plain"],
)
def test_the_value_reader_keeps_the_sign_and_the_exponent(printed: str) -> None:
    """What `ros2 param get` printed is what the gate must read.

    Measured on the master PC 09-10: `[0-9.]+$` gave `0.005` for `-0.005`,
    `05` for `1e-05` and `3` for `-1.5e-3`. Only the last shape survived.
    """

    result = _bash('printf "%s\\n" "Double value is: $1" | number', printed)

    assert result.stdout.strip() == printed


@pytest.mark.parametrize(
    "value, blocked",
    [
        ("-0.005", True),
        ("-1.5e-3", True),
        ("0.0", True),
        ("", True),
        ("1e-05", False),
        ("0.123", False),
    ],
)
def test_nonpositive_matches_the_nodes_own_contract(value: str, blocked: bool) -> None:
    """`_grip_thresholds` closes the service on `value <= 0.0`, sign included.

    A string comparison cannot do this: `1e-05` is positive and `-1.5e-3` is
    not, and neither is spelled the way a `case` arm can match.
    """

    assert (_bash('nonpositive "$1"', value).returncode == 0) is blocked


@pytest.fixture
def stub_env(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A PATH where ros2/docker/python3 are stubs the test controls.

    The real preflight shells out; the point of stubbing is that each gate can
    be flipped on its own. `git` stays real — it runs against a scratch repo.
    """

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    state = tmp_path / "state"
    state.mkdir()

    (bin_dir / "ros2").write_text(
        "#!/usr/bin/env bash\n"
        f'state="{state}"\n'
        'case "$1 $2" in\n'
        '  "node list") cat "$state/nodes" ;;\n'
        '  "param get") grep -m1 "^$4=" "$state/params" | sed "s/.*=/Double value is: /" ;;\n'
        '  "topic hz") echo "average rate: $(cat "$state/hz")" ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    (bin_dir / "docker").write_text(
        "#!/usr/bin/env bash\n"
        f'state="{state}"\n'
        'if [ "$1" = "inspect" ]; then\n'
        '  case "$3" in\n'
        "    *Status*) echo running ;;\n"
        '    *StartedAt*) cat "$state/api_started" ;;\n'
        "  esac\n"
        "fi\n",
        encoding="utf-8",
    )
    for name in ("ros2", "docker"):
        (bin_dir / name).chmod(0o755)

    (state / "nodes").write_text("/robot_control_node\n/detection_node\n", encoding="utf-8")
    (state / "params").write_text(
        "gripper_empty_hand_width_m=0.0105\n"
        "gripper_grip_margin_m=0.002\n"
        "gripper_width_tolerance_m=0.0\n",
        encoding="utf-8",
    )
    (state / "hz").write_text("100.0\n", encoding="utf-8")
    (state / "api_started").write_text("2099-01-01T00:00:00Z\n", encoding="utf-8")

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    return state, env


def _run(env: dict[str, str], repo: Path) -> subprocess.CompletedProcess[str]:
    env = dict(env)
    env["ROKEY_REPO"] = str(repo)
    return subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
    )


def _failure_count(stdout: str) -> int:
    """How many gates the run marked 실패. The stub has no containers, so the
    absolute number is noise — the change across two runs is the signal."""

    return len(re.findall(r"^  \[실패\] ", stdout, flags=re.MULTILINE))


@pytest.fixture
def scratch_repo(tmp_path: Path) -> Path:
    """A real git repo on `main`, clean, with no remote to fall behind."""

    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(REPO / "scripts" / "ros_orphans.py", repo / "scripts" / "ros_orphans.py")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x"],
        check=True,
    )
    return repo


def test_a_branch_that_is_not_main_fails_the_repo_gate(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """Runbook 1-1: compose and bringup read this tree, so the branch matters."""

    _, env = stub_env
    subprocess.run(["git", "-C", str(scratch_repo), "checkout", "-qb", "sidequest"], check=True)

    result = _run(env, scratch_repo)

    assert "작업트리가 main 이 아니다" in result.stdout
    assert result.returncode == 1


def test_duplicate_node_names_fail_the_bringup_gate(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """The 09-09 shape: a reparented twin holding the same name."""

    state, env = stub_env
    (state / "nodes").write_text(
        "/robot_control_node\n/joint_state_publisher\n/joint_state_publisher\n", encoding="utf-8"
    )

    result = _run(env, scratch_repo)

    assert "노드 이름이 겹친다" in result.stdout
    assert "/joint_state_publisher" in result.stdout
    assert result.returncode == 1


def test_missing_service_opening_thresholds_fail_but_tolerance_only_warns(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """The three gripper values are not one thing.

    `empty`/`margin` at 0 close the gripper service
    (`robot_control_node.py:1169-1186`). `tolerance` at 0 only means nobody
    judges the grasp (`:1203-1214`, #548) — a warning, not a stop. The first
    version of this script failed the run for the second case.
    """

    state, env = stub_env
    (state / "params").write_text(
        "gripper_empty_hand_width_m=0.0\n"
        "gripper_grip_margin_m=0.002\n"
        "gripper_width_tolerance_m=0.0\n",
        encoding="utf-8",
    )

    result = _run(env, scratch_repo)

    assert "그리퍼 서비스가 닫혀 있다" in result.stdout
    assert "gripper_empty_hand_width_m" in result.stdout
    assert "판정을 아무도 판정" not in result.stdout  # tolerance stays a warning
    assert "[주의] gripper_width_tolerance_m" in result.stdout


def test_a_tolerance_only_gap_does_not_by_itself_fail(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """Live 09-09 16:xx state: two injected, tolerance 0. Not a blocker."""

    _, env = stub_env

    result = _run(env, scratch_repo)

    assert "그리퍼 서비스를 여는 임계값 둘이 주입돼 있다" in result.stdout
    assert "[주의] gripper_width_tolerance_m" in result.stdout


def test_a_negative_service_threshold_fails_instead_of_passing(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """A negative margin closes the gripper service just as 0 does.

    The regression this pins: the gate read `-0.005` as `0.005`, found it
    neither empty nor zero, and printed 「임계값 둘이 주입돼 있다」 while the
    node was refusing every grip.
    """

    state, env = stub_env
    baseline = _failure_count(_run(env, scratch_repo).stdout)

    (state / "params").write_text(
        "gripper_empty_hand_width_m=0.0105\n"
        "gripper_grip_margin_m=-0.005\n"
        "gripper_width_tolerance_m=0.0\n",
        encoding="utf-8",
    )
    result = _run(env, scratch_repo)

    assert "그리퍼 서비스가 닫혀 있다" in result.stdout
    assert "gripper_grip_margin_m" in result.stdout
    assert "그리퍼 서비스를 여는 임계값 둘이 주입돼 있다" not in result.stdout
    # The stub environment has no containers, so the run was already red. What
    # this pins is that the gripper gate itself flipped pass -> fail.
    assert _failure_count(result.stdout) == baseline + 1
    assert result.returncode == 1


def test_an_exponent_tolerance_is_printed_as_the_node_reported_it(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """A person reads this number and decides. It was printed as `05`."""

    state, env = stub_env
    (state / "params").write_text(
        "gripper_empty_hand_width_m=0.0105\n"
        "gripper_grip_margin_m=0.002\n"
        "gripper_width_tolerance_m=1e-05\n",
        encoding="utf-8",
    )

    result = _run(env, scratch_repo)

    assert "gripper_width_tolerance_m = 1e-05 (판정 활성)" in result.stdout


def test_a_negative_tolerance_warns_rather_than_reading_as_active(
    stub_env: tuple[Path, dict[str, str]], scratch_repo: Path
) -> None:
    """Tolerance keeps its warning level, but a negative is not 「판정 활성」."""

    state, env = stub_env
    (state / "params").write_text(
        "gripper_empty_hand_width_m=0.0105\n"
        "gripper_grip_margin_m=0.002\n"
        "gripper_width_tolerance_m=-0.001\n",
        encoding="utf-8",
    )

    result = _run(env, scratch_repo)

    assert "[주의] gripper_width_tolerance_m 이 -0.001" in result.stdout
    assert "판정 활성" not in result.stdout
