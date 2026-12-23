"""`docker/api.Dockerfile` 이 web 어댑터가 import 하는 ROS 패키지를 굽는지 검사한다.

M9(2026-09-04 18:30)이 여기서 막혔다. `api.Dockerfile` 에 `ros2/` 를 굽는 단계가
없어 `ROKEY_COMPOSITION=main_ros` 기동이 `ModuleNotFoundError: No module named
'rokey_p2_interfaces'` 로 실패했고, 컨테이너가 exit 3 재시작 루프에 들어가
**웹이 아예 뜨지 않았다.** M9 완료 조건 여섯을 하나도 재지 못했다.

CI 가 이것을 못 잡는다. `compose-render` 잡은 `docker compose config` 로 **렌더만**
하고 이미지를 빌드하지 않는다. 그래서 실기에서 처음 드러났다.

필요한 패키지 목록을 여기 박지 않고 **어댑터 소스에서 뽑는다.** 누가
`load_ros_runtime` 에 `rokey_p2_*` import 를 하나 더 넣으면 Dockerfile 을 같이
고치지 않는 한 이 테스트가 깨진다 — 박아 두면 그 경우를 못 잡는다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADAPTER_DIR = ROOT / "src" / "rokey_p2" / "adapters" / "ros"
DOCKERFILE = ROOT / "docker" / "api.Dockerfile"
ENTRYPOINT = ROOT / "docker" / "ros-entrypoint.sh"
WORKSPACE = "/opt/rokey_ws"


def required_ros_packages() -> set[str]:
    """어댑터가 `importlib.import_module` 로 부르는 `rokey_p2_*` 패키지."""

    found: set[str] = set()
    for source in ADAPTER_DIR.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "import_module" or not node.args:
                continue
            target = node.args[0]
            if isinstance(target, ast.Constant) and isinstance(target.value, str):
                top = target.value.split(".")[0]
                if top.startswith("rokey_p2_"):
                    found.add(top)
    return found


def test_the_adapter_needs_at_least_one_ros_package() -> None:
    """유도가 조용히 빈 집합이 되면 아래 검사가 아무것도 안 본다."""

    assert required_ros_packages(), "어댑터에서 rokey_p2_* import 를 하나도 못 찾았다"


def test_every_needed_package_is_copied_into_the_workspace() -> None:
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    for package in sorted(required_ros_packages()):
        assert f"ros2/{package}/" in dockerfile, (
            f"{package} 를 어댑터가 import 하는데 api.Dockerfile 이 COPY 하지 않는다"
        )
        assert f"{WORKSPACE}/src/{package}/" in dockerfile, (
            f"{package} 가 {WORKSPACE}/src 아래로 들어가지 않는다"
        )


def test_the_workspace_is_actually_built() -> None:
    """COPY 만 하고 colcon build 를 안 하면 import 는 여전히 실패한다."""

    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"colcon\s+build", dockerfile), "api.Dockerfile 에 colcon build 가 없다"
    assert "python3-colcon-common-extensions" in dockerfile, (
        "colcon build 를 쓰는데 python3-colcon-common-extensions 를 설치하지 않는다"
    )


def test_the_entrypoint_sources_the_built_workspace() -> None:
    """빌드만 하고 source 하지 않으면 파이썬이 그 패키지를 못 본다."""

    entrypoint = ENTRYPOINT.read_text(encoding="utf-8")
    assert f"{WORKSPACE}/install/setup.sh" in entrypoint, (
        f"entrypoint 가 {WORKSPACE}/install/setup.sh 를 source 하지 않는다"
    )


def test_the_api_image_does_not_build_the_heavy_packages() -> None:
    """vision·robot 을 같이 구우면 cv_bridge·DSR 의존이 이 이미지로 따라 들어온다."""

    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    needed = required_ros_packages()
    for package in ("rokey_p2_vision", "rokey_p2_robot"):
        if package in needed:
            continue
        assert f"ros2/{package}/" not in dockerfile, (
            f"{package} 는 web-api 가 쓰지 않는데 이미지에 굽고 있다"
        )
    assert "COPY ros2/ " not in dockerfile, (
        "ros2/ 전체를 COPY 하면 안 쓰는 패키지까지 굽는다 — 필요한 것만 COPY 한다"
    )
