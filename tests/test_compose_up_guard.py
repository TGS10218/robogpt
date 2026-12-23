"""compose-up.sh XOR 가드 계약 테스트.

가드는 웹 composition 과 로봇 드라이버의 조합에 대한 유일한 방어선이다:
compose는 활성 profile을 컨테이너 env에 주입하지 않고, 정적 린터는 docstring에서
이 검사를 범위 밖으로 선언한다. 그래서 가드는 compose의 dotenv 규칙(따옴표 제거,
인라인 주석 절단, CRLF 정규화, export 접두사)과 같은 값으로 판정해야 한다 —
표기가 다르게 읽히면 위험 조합(fake 웹 + 실기 드라이버)이 그대로 기동된다.

`ROBOT_STACK=host` 는 "로봇 스택이 호스트에서 이미 돌고 있다"는 선언이라
`main_ros` 를 `--profile real` 없이 허용하는 유일한 길이다(M9 경로). 그 선언이
거짓이면 실 어댑터 웹이 없는 드라이버를 향해 뜨므로, 이 파일의 절반은 그 선언을
**아무 데서나 켤 수 없게** 하는 검사다.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "compose-up.sh"


def run_guard(
    tmp_path: Path,
    *args: str,
    env_text: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    (tmp_path / "scripts").mkdir(exist_ok=True)
    script = tmp_path / "scripts" / "compose-up.sh"
    shutil.copy(SCRIPT, script)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    docker = fake_bin / "docker"
    docker.write_text('#!/bin/sh\nprintf \'%s\' "$*" > "$DOCKER_ARGS_FILE"\n', encoding="utf-8")
    docker.chmod(0o755)
    if env_text is not None:
        (tmp_path / ".env").write_bytes(env_text.encode("utf-8"))
    env = os.environ.copy()
    for key in (
        "ROKEY_COMPOSITION",
        "COMPOSE_PROFILES",
        "COMPOSE_FILE",
        "COMPOSE_ENV_FILES",
        "ROBOT_STACK",
    ):
        env.pop(key, None)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    args_file = tmp_path / "docker-args"
    env["DOCKER_ARGS_FILE"] = str(args_file)
    if extra_env:
        env.update(extra_env)
    result = subprocess.run(
        ["bash", str(script), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    return result, args_file


def test_blocks_double_quoted_main_ros_without_real_profile(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path, env_text='ROKEY_COMPOSITION="main_ros"\n')
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_single_quoted_main_ros_without_real_profile(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path, env_text="ROKEY_COMPOSITION='main_ros'\n")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_inline_comment_main_ros_without_real_profile(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path, env_text="ROKEY_COMPOSITION=main_ros  # lab\n")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_crlf_main_ros_without_real_profile(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path, env_text="ROKEY_COMPOSITION=main_ros\r\n")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_export_prefix_main_ros_without_real_profile(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path, env_text="export ROKEY_COMPOSITION=main_ros\n")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_quoted_compose_profiles_real_with_fake_composition(tmp_path: Path) -> None:
    # 이 조합(fake 웹 + 실기 드라이버)이 가드가 존재하는 이유다.
    result, args_file = run_guard(
        tmp_path, env_text='COMPOSE_PROFILES="real"\nROKEY_COMPOSITION=main\n'
    )
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_profile_flag_without_main_ros(tmp_path: Path) -> None:
    result, args_file = run_guard(
        tmp_path, "--profile", "real", env_text="ROKEY_COMPOSITION=main\n"
    )
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_env_file_flag_passthrough(tmp_path: Path) -> None:
    # --env-file은 compose가 읽는 env를 ./.env와 분리시켜 가드를 우회하게 한다.
    result, args_file = run_guard(tmp_path, "--env-file", "other.env")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_project_directory_flag_passthrough(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path, "--project-directory=/elsewhere")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


# compose는 '*'(전 프로필 활성)와 쉼표 분할 + 토큰별 공백 trim으로 real을 켠다 —
# 가드가 이 표기들을 놓치면 fake 웹 + 실기 드라이버 조합이 기동된다.
@pytest.mark.parametrize(
    "args",
    [
        ("--profile", "*"),
        ("--profile=*",),
        ("--profile", "foo", "--profile", "*"),
        ("--profile", "foo", "--profile", "real"),
    ],
)
def test_blocks_profile_wildcard_and_repeats_without_main_ros(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    result, args_file = run_guard(tmp_path, *args, env_text="ROKEY_COMPOSITION=main\n")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


@pytest.mark.parametrize(
    "profiles",
    ["*", "foo, real", "real ,foo", '"real "', '" real"', '"*"'],
)
def test_blocks_compose_profiles_notations_with_fake_composition(
    tmp_path: Path, profiles: str
) -> None:
    result, args_file = run_guard(
        tmp_path, env_text=f"COMPOSE_PROFILES={profiles}\nROKEY_COMPOSITION=main\n"
    )
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_blocks_compose_profiles_wildcard_from_os_env(tmp_path: Path) -> None:
    result, args_file = run_guard(
        tmp_path,
        env_text="ROKEY_COMPOSITION=main\n",
        extra_env={"COMPOSE_PROFILES": "*"},
    )
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


# compose 정의·env 파일을 가드가 본 것과 분리시키는 나머지 경로도 전부 거부한다.
@pytest.mark.parametrize(
    "args",
    [("-f", "evil.yaml"), ("-fevil.yaml",), ("--file", "evil.yaml"), ("--file=evil.yaml",)],
)
def test_blocks_compose_file_flags(tmp_path: Path, args: tuple[str, ...]) -> None:
    result, args_file = run_guard(tmp_path, *args)
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


@pytest.mark.parametrize("variable", ["COMPOSE_FILE", "COMPOSE_ENV_FILES"])
def test_blocks_compose_file_env_vars_from_os_env(tmp_path: Path, variable: str) -> None:
    result, args_file = run_guard(tmp_path, extra_env={variable: "other"})
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


@pytest.mark.parametrize("variable", ["COMPOSE_FILE", "COMPOSE_ENV_FILES"])
def test_blocks_compose_file_env_vars_from_env_file(tmp_path: Path, variable: str) -> None:
    result, args_file = run_guard(tmp_path, env_text=f"{variable}=other\n")
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_allows_profile_wildcard_with_main_ros(tmp_path: Path) -> None:
    # 교육장 전 프로필 기동: '*'는 real을 포함하므로 main_ros와 함께면 XOR 충족.
    # '*' 판정이 뒤집히면 차단 테스트는 초록인 채 이 기동만 깨진다 — 허용 계약으로 고정.
    result, args_file = run_guard(
        tmp_path, "--profile", "*", env_text="ROKEY_COMPOSITION=main_ros\n"
    )
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose --profile * up -d"


def test_allows_comma_joined_profile_flag_like_compose(tmp_path: Path) -> None:
    # compose CLI는 --profile 값을 쉼표 분할하지 않는다 — 'real,other'는 이름이
    # 'real,other'인 (존재하지 않는) 프로필이라 robot-driver를 켜지 못한다.
    # 가드도 같은 의미론을 유지한다: 우회가 아니므로 허용.
    result, args_file = run_guard(tmp_path, "--profile=real,other")
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose --profile=real,other up -d"


def test_allows_fake_stack_by_default(tmp_path: Path) -> None:
    result, args_file = run_guard(tmp_path)
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose up -d"


def test_allows_camera_profile_with_fake_composition(tmp_path: Path) -> None:
    # camera 단독은 robot-driver 를 켜지 않으므로 XOR 의 real 이 아니다.
    result, args_file = run_guard(tmp_path, "--profile", "camera")
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose --profile camera up -d"


def test_camera_profile_does_not_count_as_real_for_main_ros(tmp_path: Path) -> None:
    result, args_file = run_guard(
        tmp_path, "--profile", "camera", env_text="ROKEY_COMPOSITION=main_ros\n"
    )
    assert result.returncode == 2, result.stderr
    assert not args_file.exists()


def test_allows_real_profile_with_quoted_main_ros(tmp_path: Path) -> None:
    result, args_file = run_guard(
        tmp_path, "--profile", "real", env_text='ROKEY_COMPOSITION="main_ros"  # lab\n'
    )
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose --profile real up -d"


def test_os_env_overrides_env_file_like_compose(tmp_path: Path) -> None:
    result, args_file = run_guard(
        tmp_path,
        env_text="ROKEY_COMPOSITION=main_ros\n",
        extra_env={"ROKEY_COMPOSITION": "main"},
    )
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose up -d"


# --- ROBOT_STACK=host — 호스트 bringup 경로 (M9) ------------------------------


def test_allows_host_stack_with_main_ros_and_no_profile(tmp_path: Path) -> None:
    """M9 가 쓰는 경로. robot-driver 없이 실 어댑터 웹만 뜬다."""

    result, args_file = run_guard(
        tmp_path, env_text="ROKEY_COMPOSITION=main_ros\nROBOT_STACK=host\n"
    )
    assert result.returncode == 0, result.stderr
    assert args_file.read_text(encoding="utf-8") == "compose up -d"


def test_host_stack_does_not_activate_the_real_profile(tmp_path: Path) -> None:
    """robot-driver 는 profiles: ["real"] 뒤에 있고 이 경로는 그것을 켜지 않는다.

    compose.yaml 을 고치지 않고도 드라이버가 안 뜨는 이유가 이것이다 — 가드가
    프로필을 대신 켜 주면 그 근거가 사라진다.
    """

    result, args_file = run_guard(
        tmp_path, env_text="ROKEY_COMPOSITION=main_ros\nROBOT_STACK=host\n"
    )
    assert result.returncode == 0, result.stderr
    assert "real" not in args_file.read_text(encoding="utf-8")


def test_host_stack_from_os_env_also_works(tmp_path: Path) -> None:
    result, _ = run_guard(
        tmp_path,
        env_text="ROKEY_COMPOSITION=main_ros\n",
        extra_env={"ROBOT_STACK": "host"},
    )
    assert result.returncode == 0, result.stderr


def test_blocks_host_stack_with_the_real_profile(tmp_path: Path) -> None:
    """호스트 bringup 과 robot-driver 컨테이너가 같은 로봇을 잡는다."""

    result, _ = run_guard(
        tmp_path,
        "--profile",
        "real",
        env_text="ROKEY_COMPOSITION=main_ros\nROBOT_STACK=host\n",
    )
    assert result.returncode == 2
    assert "함께 쓸 수 없습니다" in result.stderr


def test_blocks_host_stack_with_the_real_profile_from_compose_profiles(
    tmp_path: Path,
) -> None:
    result, _ = run_guard(
        tmp_path,
        env_text="ROKEY_COMPOSITION=main_ros\nROBOT_STACK=host\nCOMPOSE_PROFILES=real\n",
    )
    assert result.returncode == 2


def test_blocks_host_stack_with_a_fake_composition(tmp_path: Path) -> None:
    """호스트에 로봇이 도는데 웹은 fake — 승인 게이트가 없는 실기다."""

    result, _ = run_guard(tmp_path, env_text="ROBOT_STACK=host\n")
    assert result.returncode == 2
    assert "main_ros" in result.stderr


@pytest.mark.parametrize("value", ["hots", "Host", "HOST", "container", "1", "true"])
def test_blocks_an_unrecognised_robot_stack_instead_of_defaulting(
    tmp_path: Path, value: str
) -> None:
    """오타를 compose 로 떨어뜨리면 호스트 로봇 + fake 웹이 조용히 뜬다."""

    result, _ = run_guard(tmp_path, env_text=f"ROKEY_COMPOSITION=main_ros\nROBOT_STACK={value}\n")
    assert result.returncode == 2
    assert "compose 또는 host" in result.stderr


def test_host_stack_respects_the_dotenv_quoting_rules(tmp_path: Path) -> None:
    # 같은 정규화를 쓰지 않으면 `ROBOT_STACK="host"` 가 host 로 안 읽혀
    # main_ros 가 거부된다 — 반대로 새는 방향은 아니지만 표기가 갈리면 안 된다.
    result, _ = run_guard(
        tmp_path,
        env_text='ROKEY_COMPOSITION=main_ros\nexport ROBOT_STACK="host"  # M9\n',
    )
    assert result.returncode == 0, result.stderr


def test_default_stack_still_requires_the_real_profile_for_main_ros(
    tmp_path: Path,
) -> None:
    """ROBOT_STACK 을 안 쓰면 기존 규칙 그대로다."""

    result, _ = run_guard(tmp_path, env_text="ROKEY_COMPOSITION=main_ros\n")
    assert result.returncode == 2
    assert "ROBOT_STACK=host" in result.stderr


def test_explicit_compose_stack_behaves_like_the_default(tmp_path: Path) -> None:
    result, _ = run_guard(tmp_path, env_text="ROKEY_COMPOSITION=main_ros\nROBOT_STACK=compose\n")
    assert result.returncode == 2


def test_host_stack_does_not_loosen_the_fake_web_plus_driver_block(tmp_path: Path) -> None:
    """새 경로가 원래 막던 조합을 열어 주지 않는지."""

    result, _ = run_guard(tmp_path, "--profile", "real", env_text="ROBOT_STACK=compose\n")
    assert result.returncode == 2
    assert "fake 웹 + 실기 드라이버" in result.stderr
