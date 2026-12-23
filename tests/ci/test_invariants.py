from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECKER_PATH = ROOT / "scripts" / "ci" / "check_architecture_invariants.py"
HOST_SETUP = ROOT / "scripts" / "host-setup.sh"


def load_checker():
    spec = importlib.util.spec_from_file_location("check_architecture_invariants", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def valid_compose() -> str:
    return """
services:
  frontend:
    command: node server.js
  web-api:
    environment:
      RMW_IMPLEMENTATION: rmw_cyclonedds_cpp
      ROS_DOMAIN_ID: "63"
      ROS_AUTOMATIC_DISCOVERY_RANGE: LOCALHOST
    command: uvicorn rokey_p2.api.main:app --host 127.0.0.1 --port 8000 --workers 1
  camera:
    environment:
      - ROS_DOMAIN_ID=63
      - ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
    command: ros2 run realsense2_camera realsense2_camera_node
"""


def valid_gateway() -> str:
    return """
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage


class StreamGateway(Node):
    def __init__(self) -> None:
        super().__init__("stream_gateway")
        self.create_subscription(CompressedImage, "/camera/compressed", self._on_frame, 1)

    def _on_frame(self, msg: CompressedImage) -> None:
        del msg
"""


def test_compose_accepts_localhost_lock_and_single_worker(tmp_path: Path) -> None:
    path = write(tmp_path / "docker-compose.yml", valid_compose())
    assert checker.check_compose_file(path) == []


def test_compose_rejects_privileged_service(tmp_path: Path) -> None:
    path = write(
        tmp_path / "docker-compose.yml",
        """
services:
  dds-sysctl:
    privileged: true
    command: sysctl -w net.core.rmem_max=67108864
""",
    )
    violations = checker.check_compose_file(path)
    assert any("privileged" in item for item in violations)


def test_compose_rejects_ros_service_without_discovery_lock(tmp_path: Path) -> None:
    path = write(
        tmp_path / "docker-compose.yml",
        """
services:
  web-api:
    environment:
      ROS_DOMAIN_ID: "63"
      RMW_IMPLEMENTATION: rmw_cyclonedds_cpp
    command: uvicorn rokey_p2.api.main:app --workers 1
""",
    )
    violations = checker.check_compose_file(path)
    assert any("ROS_AUTOMATIC_DISCOVERY_RANGE" in item for item in violations)


def test_compose_rejects_ros_localhost_only_as_discovery_lock(tmp_path: Path) -> None:
    path = write(
        tmp_path / "docker-compose.yml",
        """
services:
  vision:
    environment:
      ROS_LOCALHOST_ONLY: "1"
    command: ros2 run rokey_p2_vision detection_node
""",
    )
    violations = checker.check_compose_file(path)
    assert any("ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST" in item for item in violations)


def test_compose_rejects_uvicorn_workers_greater_than_one(tmp_path: Path) -> None:
    path = write(
        tmp_path / "docker-compose.yml",
        """
services:
  web-api:
    environment:
      ROS_AUTOMATIC_DISCOVERY_RANGE: LOCALHOST
    command: uvicorn rokey_p2.api.main:app --workers 2
""",
    )
    violations = checker.check_compose_file(path)
    assert any("workers=2" in item for item in violations)


def test_compose_rejects_uvicorn_workers_env(tmp_path: Path) -> None:
    path = write(
        tmp_path / "docker-compose.yml",
        """
services:
  web-api:
    environment:
      ROS_AUTOMATIC_DISCOVERY_RANGE: LOCALHOST
      UVICORN_WORKERS: "4"
    command: uvicorn rokey_p2.api.main:app
""",
    )
    violations = checker.check_compose_file(path)
    assert any("workers=4" in item for item in violations)


def test_compose_ignores_non_ros_frontend(tmp_path: Path) -> None:
    path = write(
        tmp_path / "docker-compose.yml",
        """
services:
  frontend:
    command: node server.js
""",
    )
    assert checker.check_compose_file(path) == []


def test_compose_resolves_yaml_anchors(tmp_path: Path) -> None:
    path = write(
        tmp_path / "compose.yaml",
        """
x-ros-common: &ros-common
  environment: &ros-env
    RMW_IMPLEMENTATION: rmw_cyclonedds_cpp
    ROS_DOMAIN_ID: "63"
    ROS_AUTOMATIC_DISCOVERY_RANGE: LOCALHOST
services:
  stream-gateway:
    <<: *ros-common
    command: python -m stream_gateway
""",
    )
    assert checker.check_compose_file(path) == []


def test_gateway_accepts_subscription_only(tmp_path: Path) -> None:
    path = write(tmp_path / "gateway.py", valid_gateway())
    assert checker.check_stream_gateway(path) == []


def test_gateway_rejects_create_publisher(tmp_path: Path) -> None:
    path = write(
        tmp_path / "gateway.py",
        valid_gateway()
        + """
    def _bad(self) -> None:
        self.create_publisher(CompressedImage, "/cmd", 10)
""",
    )
    violations = checker.check_stream_gateway(path)
    assert any("create_publisher" in item for item in violations)


def test_gateway_rejects_create_client(tmp_path: Path) -> None:
    source = """
class StreamGateway:
    def connect(self, node) -> None:
        node.create_client(object, "/robot_control_node/emergency_stop")
"""
    violations = checker.check_stream_gateway_source(source, source_name="gateway.py")
    assert any("create_client" in item for item in violations)


def test_gateway_rejects_getattr_publisher_bypass() -> None:
    source = """
def connect(node) -> None:
    getattr(node, "create_publisher")(object, "/cmd", 10)
"""
    violations = checker.check_stream_gateway_source(source, source_name="bypass.py")
    assert any("create_publisher" in item for item in violations)


@pytest.mark.parametrize(
    "source",
    [
        "import subprocess\n",
        "from subprocess import run\n",
        "import os\nos.system('ros2 service call /robot_control_node/emergency_stop')\n",
        "from os import system\nsystem('id')\n",
        "import ctypes\n",
        "import importlib\n",
        "from importlib import import_module\n",
    ],
)
def test_gateway_rejects_dangerous_modules(source: str) -> None:
    violations = checker.check_stream_gateway_source(source, source_name="danger.py")
    assert violations != []


def test_cli_fails_on_violations(tmp_path: Path) -> None:
    compose = write(
        tmp_path / "docker-compose.yml",
        """
services:
  web-api:
    privileged: true
    environment:
      ROS_DOMAIN_ID: "1"
""",
    )
    gateway = write(
        tmp_path / "gw.py",
        "import subprocess\n",
    )
    result = subprocess.run(
        [
            sys.executable,
            str(CHECKER_PATH),
            "--compose",
            str(compose),
            "--gateway",
            str(gateway),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "privileged" in result.stderr
    assert "subprocess" in result.stderr


def test_cli_passes_valid_tree(tmp_path: Path) -> None:
    compose = write(tmp_path / "docker-compose.yml", valid_compose())
    gateway = write(tmp_path / "gw.py", valid_gateway())
    result = subprocess.run(
        [
            sys.executable,
            str(CHECKER_PATH),
            "--compose",
            str(compose),
            "--gateway",
            str(gateway),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_cli_skips_missing_default_compose_and_gateway(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(CHECKER_PATH), "--root", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "skip: compose.yaml not present" in result.stdout
    assert "skip: services/stream_gateway not present" in result.stdout


def test_cli_explicit_compose_missing_fails(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(CHECKER_PATH),
            "--compose",
            str(tmp_path / "compose.yaml"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "compose file not found" in result.stderr


def test_cli_explicit_gateway_missing_fails(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(CHECKER_PATH),
            "--gateway",
            str(tmp_path / "services" / "stream_gateway"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "stream-gateway path not found" in result.stderr


def test_default_compose_fails_on_missing_phase0_artifacts(tmp_path: Path) -> None:
    write(tmp_path / "compose.yaml", valid_compose())
    result = subprocess.run(
        [sys.executable, str(CHECKER_PATH), "--root", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "docker/api.Dockerfile" in result.stderr
    assert "src/rokey_p2/api/main_ros.py" in result.stderr
    assert "config/cyclonedds/cyclonedds.xml" in result.stderr
    assert "docker/socket-proxy/haproxy.cfg" in result.stderr
    assert "skip: services/stream_gateway not present" in result.stdout


def test_default_compose_passes_when_phase0_artifacts_exist(tmp_path: Path) -> None:
    write(tmp_path / "compose.yaml", valid_compose())
    for relative in checker.PHASE0_COMPOSE_ARTIFACTS:
        write(tmp_path / relative, "# phase-0 fixture\n")
    result = subprocess.run(
        [sys.executable, str(CHECKER_PATH), "--root", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    # The artifact list now names the stream package sources, so writing every
    # artifact also creates services/stream_gateway — and the AST lint runs on
    # the fixture instead of being skipped.
    assert "skip:" not in result.stdout


def test_cli_current_repo_passes_with_nothing_skipped() -> None:
    # Phase 0 landed compose.yaml and the stream package landed
    # services/stream_gateway, so both checks now run for real on this repo:
    # the compose isolation checks with the PHASE0_COMPOSE_ARTIFACTS fail-fast,
    # and the stream-gateway AST lint. Neither may go back to being skipped —
    # a skip is silent, and a silent lint is not a lint.
    result = subprocess.run(
        [sys.executable, str(CHECKER_PATH), "--root", str(ROOT)],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "skip:" not in result.stdout


def test_repo_camera_service_is_gated_by_camera_and_real_profiles() -> None:
    # 기본 `compose up` 이 /dev/video-rs-* 를 bind 하면 카메라 없는 PC 에서 실패한다.
    # camera 는 robot-driver 와 같이 real 에만 묶지 않는다: Phase 4a 카메라 단독은
    # --profile camera 로 켜고, --profile real 은 카메라+드라이버를 함께 켠다.
    parsed = checker.parse_yaml_document((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    services = parsed["services"]
    assert isinstance(services, dict)
    camera = services["camera"]
    driver = services["robot-driver"]
    assert isinstance(camera, dict)
    assert isinstance(driver, dict)
    assert camera["profiles"] == '["camera", "real"]'
    assert driver["profiles"] == '["real"]'
    devices = camera["devices"]
    assert isinstance(devices, list)
    assert {"/dev/video-rs-color": "/dev/video-rs-color"} in devices
    assert {"/dev/video-rs-depth": "/dev/video-rs-depth"} in devices


def test_realsense_does_not_compete_with_the_robot_urdf_for_camera_tf() -> None:
    """The recorded 09-08 graph found two owners for four camera static edges.

    The robot URDF already supplies the connected eye-in-hand chain through
    ``camera_color_optical_frame``. RealSense defaults ``publish_tf`` to true,
    which added the same edges from device extrinsics; one differed by
    0.6703 degrees and tf2 selected whichever arrived last. With driver TF
    disabled there is no second transform to disagree in position or rotation.
    """

    parsed = checker.parse_yaml_document(
        (ROOT / "config/camera/d435i.yaml").read_text(encoding="utf-8")
    )
    assert isinstance(parsed, dict)
    parameters = parsed["/**"]["ros__parameters"]
    assert isinstance(parameters, dict)
    assert parameters["publish_tf"] is False
    assert float(parameters["tf_publish_rate"]) == 0.0


WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", "[::]", "*", ""})


def _compose_services() -> dict[object, object]:
    parsed = checker.parse_yaml_document((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    services = parsed["services"]
    assert isinstance(services, dict)
    return services


def _substitution_default(value: str) -> str:
    """`${VAR:-기본값}` 이면 기본값을. .env 오버라이드는 여기서 못 본다."""
    text = value.strip().strip('"').strip("'")
    if text.startswith("${") and ":-" in text:
        return text.split(":-", 1)[1].rstrip("}")
    return text


def test_repo_stream_gateway_never_binds_a_wildcard_address() -> None:
    """`stream-gateway` 는 network_mode: host 다 — 0.0.0.0 은 교육장 공유 LAN 을 연다.

    2026-09-03 에 127.0.0.1 에서 docker0 게이트웨이 주소로 넓혔다. frontend 는
    bridge 라 host.docker.internal 로 프록시하는데 그 이름은 호스트 루프백이
    아니라 브리지 게이트웨이로 풀려서, 루프백 바인드로는 브라우저까지 닿지
    않았다(판정 ②).

    넓힌 것은 거기까지다. 주소를 바꾸는 것 자체는 막지 않는다 — 기계마다
    게이트웨이가 다를 수 있다. 와일드카드로 나가는 것만 막는다.
    """
    gateway = _compose_services()["stream-gateway"]
    assert isinstance(gateway, dict)
    environment = gateway["environment"]
    assert isinstance(environment, dict)

    bind = _substitution_default(str(environment["STREAM_BIND"]))
    host, separator, port = bind.rpartition(":")
    assert separator and port.isdigit(), f"STREAM_BIND 는 host:port 여야 합니다: {bind!r}"
    assert host not in WILDCARD_HOSTS, (
        f"stream-gateway 가 와일드카드에 바인드합니다: {host!r} — "
        "network_mode: host 라 교육장 공유 LAN 에 그대로 열립니다"
    )


def test_repo_snap_solve_defaults_on_in_vision_and_web_api() -> None:
    """`.env` 만 고치면 재기동 뒤에도 빈 값이다 — compose 가 주입해야 한다.

    vision 은 `detection_node` 의 `ROKEY_SNAP_SOLVE`, web-api 는 PLAN
    `max_age_ms` 를 클릭 창으로 넓히지 않는 같은 플래그. 기본 1.
    """

    services = _compose_services()
    for name in ("vision", "web-api"):
        service = services[name]
        assert isinstance(service, dict), name
        environment = service["environment"]
        assert isinstance(environment, dict), name
        raw = str(environment["ROKEY_SNAP_SOLVE"])
        assert _substitution_default(raw) == "1", f"{name}: {raw!r}"


def test_repo_web_api_never_binds_a_wildcard_address() -> None:
    """`web-api` 도 network_mode: host 다. 게이트웨이와 같은 이유로 같은 제약이다.

    판정 ② 재시도(마스터PC(클로드), 2026-09-03 16:25)에서 STREAM_BIND 를 고치자 원인이
    8081 에서 8000 으로 옮겨갔다. frontend 의 rewrite 두 개가 같은 방식으로
    host.docker.internal 을 부르는데 8081 만 도달 가능한 주소에 묶여 있었다.
    POST /api/stream-session 이 500 이 되어 쿠키가 없고, /stream 이 401 이 된다.

    healthcheck 도 같은 주소를 써야 한다. 바인드만 옮기고 healthcheck 를
    loopback 에 두면 컨테이너가 영원히 unhealthy 다.
    """
    api = _compose_services()["web-api"]
    assert isinstance(api, dict)

    command = str(api["command"])
    match = re.search(r"--host\s+(\S+)", command)
    assert match is not None, f"web-api command 에 --host 가 없습니다: {command!r}"
    host = _substitution_default(match.group(1))
    assert host not in WILDCARD_HOSTS, (
        f"web-api 가 와일드카드에 바인드합니다: {host!r} — "
        "network_mode: host 라 교육장 공유 LAN 에 그대로 열립니다"
    )

    healthcheck = api["healthcheck"]
    assert isinstance(healthcheck, dict)
    probe = str(healthcheck["test"])
    assert host in probe, (
        f"healthcheck 가 바인드 주소({host})를 쓰지 않습니다 — 컨테이너가 "
        f"영원히 unhealthy 가 됩니다: {probe!r}"
    )


def test_host_setup_script_contract() -> None:
    text = HOST_SETUP.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text
    assert "67108864" in text
    assert "teardown" in text
    assert "rmem_default=" not in text
    assert "99-rokey-realsense.rules" in text
    assert "control --reload-rules" in text
    assert '"${UDEVADM}" trigger' in text


def test_realsense_udev_symlinks_match_compose_camera_devices() -> None:
    rules = (ROOT / "config/udev/99-rokey-realsense.rules").read_text(encoding="utf-8")
    parsed = checker.parse_yaml_document((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    camera = parsed["services"]["camera"]
    assert isinstance(camera, dict)
    devices = camera["devices"]
    assert isinstance(devices, list)
    host_names: set[str] = set()
    for mapping in devices:
        assert isinstance(mapping, dict)
        for host, container in mapping.items():
            assert str(host).startswith("/dev/")
            assert host == container
            host_names.add(str(host).removeprefix("/dev/"))
    symlink_names = set(re.findall(r'SYMLINK\+="([^"]+)"', rules))
    assert symlink_names == host_names
    assert symlink_names == {"video-rs-color", "video-rs-depth"}
    # ATTR{name} is identical on every D435i node (v4l2 truncates at 31 chars),
    # so the symlinks must key on the USB interface instead. #212 M11-b.
    symlink_lines = [line for line in rules.splitlines() if "SYMLINK+=" in line]
    assert len(symlink_lines) == 2
    for line in symlink_lines:
        assert 'ENV{ID_VENDOR_ID}=="8086"' in line
        assert 'ENV{ID_MODEL_ID}=="0b3a"' in line
        assert 'ATTR{index}=="0"' in line
        assert "ATTR{name}" not in line
        # udev satisfies every ATTRS{} in one rule from a single parent, and
        # idVendor/idProduct (usb_device) and bInterfaceNumber (usb_interface)
        # are different parents -- an ATTRS form matches nothing at all. The ban
        # is on the whole family, not just bInterfaceNumber: any ATTRS{} added
        # back to these lines drags them into the same-parent rule again. T11.
        assert "ATTRS{" not in line
    (color_line,) = [x for x in symlink_lines if 'SYMLINK+="video-rs-color"' in x]
    (depth_line,) = [x for x in symlink_lines if 'SYMLINK+="video-rs-depth"' in x]
    assert 'ENV{ID_USB_INTERFACE_NUM}=="03"' in color_line
    assert 'ENV{ID_USB_INTERFACE_NUM}=="00"' in depth_line
    assert "Apache License, Version 2.0" in rules
    assert "##Version=1.1##" in rules


def _run_host_setup(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["ROKEY_SYSCTL_FILE_RMEM_MAX"] = str(tmp_path / "rmem_max")
    env["ROKEY_SYSCTL_BACKUP"] = str(tmp_path / "backup")
    dest_dir = tmp_path / "udev"
    dest_dir.mkdir(exist_ok=True)
    env["ROKEY_UDEV_RULES_DEST"] = str(dest_dir / "99-rokey-realsense.rules")
    fake = tmp_path / "fake-udevadm"
    log = tmp_path / "udevadm.log"
    fake.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\nexit 0\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    env["ROKEY_UDEVADM"] = str(fake)
    return subprocess.run(
        ["bash", str(HOST_SETUP), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
    )


def test_host_setup_raises_rmem_max_only_when_below_64mb(tmp_path: Path) -> None:
    rmem_file = tmp_path / "rmem_max"
    rmem_file.write_text("212992\n", encoding="utf-8")
    result = _run_host_setup(tmp_path)
    assert result.returncode == 0, result.stderr
    assert rmem_file.read_text(encoding="utf-8").strip() == "67108864"
    assert (tmp_path / "backup").read_text(encoding="utf-8").strip() == "212992"
    assert "rmem_default was not modified" in result.stdout


def test_host_setup_leaves_large_enough_rmem_max_unchanged(tmp_path: Path) -> None:
    rmem_file = tmp_path / "rmem_max"
    rmem_file.write_text("134217728\n", encoding="utf-8")
    result = _run_host_setup(tmp_path)
    assert result.returncode == 0, result.stderr
    assert rmem_file.read_text(encoding="utf-8").strip() == "134217728"
    assert not (tmp_path / "backup").exists()


def test_host_setup_teardown_restores_backup(tmp_path: Path) -> None:
    rmem_file = tmp_path / "rmem_max"
    rmem_file.write_text("4096\n", encoding="utf-8")
    setup = _run_host_setup(tmp_path)
    assert setup.returncode == 0, setup.stderr
    teardown = _run_host_setup(tmp_path, "teardown")
    assert teardown.returncode == 0, teardown.stderr
    assert rmem_file.read_text(encoding="utf-8").strip() == "4096"
    assert not (tmp_path / "backup").exists()


def test_host_setup_copies_udev_rules_and_reloads(tmp_path: Path) -> None:
    rmem_file = tmp_path / "rmem_max"
    rmem_file.write_text("134217728\n", encoding="utf-8")
    result = _run_host_setup(tmp_path)
    assert result.returncode == 0, result.stderr
    dest = tmp_path / "udev" / "99-rokey-realsense.rules"
    src = ROOT / "config/udev/99-rokey-realsense.rules"
    assert dest.read_text(encoding="utf-8") == src.read_text(encoding="utf-8")
    log = (tmp_path / "udevadm.log").read_text(encoding="utf-8")
    assert "control --reload-rules" in log
    assert "trigger" in log.splitlines()


def test_host_setup_teardown_does_not_remove_udev_rules(tmp_path: Path) -> None:
    (tmp_path / "rmem_max").write_text("4096\n", encoding="utf-8")
    setup = _run_host_setup(tmp_path)
    assert setup.returncode == 0, setup.stderr
    dest = tmp_path / "udev" / "99-rokey-realsense.rules"
    assert dest.is_file()
    teardown = _run_host_setup(tmp_path, "teardown")
    assert teardown.returncode == 0, teardown.stderr
    assert dest.is_file()
    assert dest.read_text(encoding="utf-8") == (
        ROOT / "config/udev/99-rokey-realsense.rules"
    ).read_text(encoding="utf-8")


def test_stream_namespace_portions_must_not_become_regular_packages(tmp_path: Path) -> None:
    # An __init__.py in either portion turns rokey_p2_stream into a regular
    # package and the other half stops importing — silently. The Dockerfile
    # comment was the only guard before this check.
    portion = tmp_path / "services" / "stream_relay" / "rokey_p2_stream"
    portion.mkdir(parents=True)
    write(portion / "relay.py", "x = 1\n")

    assert checker.check_stream_namespace_package(tmp_path) == []

    write(portion / "__init__.py", "")
    violations = checker.check_stream_namespace_package(tmp_path)

    assert len(violations) == 1
    assert "services/stream_relay/rokey_p2_stream/__init__.py must not exist" in violations[0]


def test_repo_stream_portions_are_namespace_packages() -> None:
    assert checker.check_stream_namespace_package(ROOT) == []


def test_repo_stream_services_both_mount_the_topic_allowlist() -> None:
    # Both rokey_p2_stream roles read config/stream_topics.yaml at startup: the
    # relay to know what to bridge, the gateway to know what to serve. The
    # gateway shipped without the mount once and died on FileNotFoundError
    # before serving a frame, which `docker compose config` renders happily.
    parsed = checker.parse_yaml_document((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    services = parsed["services"]
    assert isinstance(services, dict)
    # The stdlib parser splits a bind on its first ':' — same shape the camera
    # device assertion above relies on.
    mount = {"./config/stream_topics.yaml": "/etc/rokey/stream_topics.yaml:ro"}

    for name in ("stream-relay", "stream-gateway"):
        service = services[name]
        assert isinstance(service, dict), name
        volumes = service["volumes"]
        assert isinstance(volumes, list), name
        assert mount in volumes, f"{name} must mount the topic allowlist"
