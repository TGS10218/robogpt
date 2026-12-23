"""`docker/vision.Dockerfile` 의 pip 핀이 freeze 스냅샷과 같은지 검사한다.

Phase 1.5 에서 구 `yolo-detection` 컨테이너를 `pip freeze` 로 떠 놓은 것이
`docker/vision.lock.txt` 다. Dockerfile 이 그것과 다른 버전을 박으면 우리가
빌드하는 이미지는 실제로 돌던 스택이 아니고, **골든 회귀가 코드 변경 없이
깨진다.** 원인이 코드인지 스택인지 구분되지 않는 게 제일 비싸다.

이미지를 빌드하지 않고 텍스트만 대조하므로 CI 에서 밀리초 안에 끝난다. 빌드
시점 검증(`importlib.metadata` assert)은 Dockerfile 안에 따로 있고, 이 테스트는
그 assert 자체가 핀과 어긋나는 것까지 본다.

apt 패키지는 검사하지 않는다. Dockerfile 이 의도적으로 하드 핀하지 않기
때문이다 — 이유는 그 파일 주석에 있다.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "docker" / "vision.Dockerfile"
LOCKFILE = ROOT / "docker" / "vision.lock.txt"
PACKAGE_XML = ROOT / "ros2" / "rokey_p2_vision" / "package.xml"

# 스냅샷과 맞춰야 하는 직접 설치 대상. nvidia-*, polars, matplotlib 등은
# torch/ultralytics 가 끌어오므로 여기 없다 — 넷을 고정하면 따라 고정된다.
DIRECT_INSTALLS = frozenset({"numpy", "opencv-python", "torch", "torchvision", "ultralytics"})
ROS_RUNTIME_DEPENDENCIES = frozenset({"rclpy", "sensor_msgs", "cv_bridge", "rokey_p2_interfaces"})

PIN = re.compile(r"(?<![\w.-])([A-Za-z][A-Za-z0-9_.-]*)==([A-Za-z0-9_.+!-]+)")


def _code_lines(text: str) -> list[str]:
    """주석 줄을 뺀다. 주석에는 일부러 넣지 않은 패키지가 == 형태로 적혀 있다."""
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


def dockerfile_pins() -> dict[str, str]:
    lines = _code_lines(DOCKERFILE.read_text(encoding="utf-8"))
    found: dict[str, str] = {}
    for line in lines:
        for name, pinned in PIN.findall(line):
            if name in DIRECT_INSTALLS:
                found[name] = pinned
    return found


def lock_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for line in LOCKFILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "==" not in stripped:
            continue
        name, _, pinned = stripped.partition("==")
        versions[name.strip()] = pinned.strip()
    return versions


def build_assert_expectations() -> dict[str, str]:
    """Dockerfile 의 빌드 시점 assert 가 기대하는 배포판 버전."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    body = text.split("expected = {", 1)
    assert len(body) == 2, "빌드 시점 assert 의 expected 딕셔너리를 찾지 못했습니다"
    block = body[1].split("}", 1)[0]
    return dict(re.findall(r"'([A-Za-z0-9_.-]+)'\s*:\s*'([A-Za-z0-9_.+!-]+)'", block))


def test_every_direct_install_is_pinned_exactly() -> None:
    """범위 핀이 되살아나면 여기서 걸린다.

    "ultralytics<9" 같은 범위는 빌드 시점마다 다른 스택을 만든다. 그러면 회귀가
    깨졌을 때 코드 때문인지 스택 때문인지 구분할 수 없다.
    """
    pins = dockerfile_pins()
    assert set(pins) == DIRECT_INSTALLS, f"핀이 빠졌거나 늘었습니다: {sorted(pins)}"

    lines = _code_lines(DOCKERFILE.read_text(encoding="utf-8"))
    install_lines = [line for line in lines if "pip install" in line or "==" in line]
    for name in DIRECT_INSTALLS:
        for line in install_lines:
            for operator in ("<", ">", "~="):
                assert f"{name}{operator}" not in line, f"{name} 에 범위 핀: {line.strip()}"


def test_dockerfile_pins_match_the_freeze_snapshot() -> None:
    """핀과 lock 이 어긋나면 실제로 돌던 조합이 아닌 이미지를 빌드하게 된다.

    torch/torchvision 은 lock 에 `+cu128` 로컬 버전이 붙는다. cu128 인덱스를
    쓰면 pip 이 붙이는 값이라 Dockerfile 핀에는 없다 — 그건 어긋난 게 아니다.
    """
    pins = dockerfile_pins()
    locked = lock_versions()
    for name, pinned in sorted(pins.items()):
        assert name in locked, f"{name} 이 vision.lock.txt 에 없습니다"
        actual = locked[name]
        matches = actual == pinned or actual.startswith(f"{pinned}+")
        assert matches, f"{name}: Dockerfile {pinned} vs lock {actual}"


def test_build_time_assert_matches_the_pins_and_the_lock() -> None:
    """assert 가 핀과 따로 놀면 빌드가 통과하면서 다른 스택이 나온다."""
    expectations = build_assert_expectations()
    assert set(expectations) == DIRECT_INSTALLS, (
        f"빌드 assert 대상이 직접 설치 목록과 다릅니다: {sorted(expectations)}"
    )

    locked = lock_versions()
    for name, expected in sorted(expectations.items()):
        assert expected == locked[name], f"{name}: 빌드 assert {expected} vs lock {locked[name]}"

    pins = dockerfile_pins()
    for name, pinned in sorted(pins.items()):
        expected = expectations[name]
        matches = expected == pinned or expected.startswith(f"{pinned}+")
        assert matches, f"{name}: 핀 {pinned} vs 빌드 assert {expected}"


def test_snapshot_only_packages_are_not_silently_installed() -> None:
    """레거시에 있었지만 일부러 안 넣은 것이 슬쩍 들어오는 걸 막는다.

    cuda-toolkit 계열은 torch cu128 휠이 들고 오는 nvidia-* 런타임과 겹치고
    이미지만 불린다. 넣어야 할 근거가 생기면 주석과 함께 넣고 이 목록에서 뺀다.
    """
    deliberately_absent = ("cuda-toolkit", "cuda-bindings", "cuda-pathfinder")
    locked = lock_versions()
    lines = _code_lines(DOCKERFILE.read_text(encoding="utf-8"))
    for name in deliberately_absent:
        assert name in locked, f"{name} 이 스냅샷에 없습니다 — 이 테스트의 전제가 낡았습니다"
        for line in lines:
            assert name not in line, f"{name} 이 주석 밖에서 설치되고 있습니다: {line.strip()}"


def test_vision_ros_runtime_dependencies_are_declared() -> None:
    root = ET.parse(PACKAGE_XML).getroot()
    declared = {element.text for element in root.findall("depend")}
    assert ROS_RUNTIME_DEPENDENCIES <= declared
