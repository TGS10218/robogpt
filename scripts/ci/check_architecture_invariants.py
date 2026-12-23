#!/usr/bin/env python3
"""Fail CI when compose or stream-gateway violates control-plane isolation.

Skip / fail policy
    Default paths (no --compose / --gateway): if compose.yaml or
    services/stream_gateway is not in the tree yet, that check is skipped
    and a `skip:` line is printed to stdout. Missing files are not a
    failure until Phase 0 lands them. Both are present now, so nothing is
    skipped on this repo and tests/ci/test_invariants.py holds it that way.

    Explicit --compose / --gateway: a missing path is a failure. Tests and
    targeted CI jobs use this so a typo cannot silently skip.

    When default compose.yaml exists, also fail-fast on the architecture
    contract files that `docker compose config` does not check (build
    context Dockerfiles, CycloneDDS/camera/stream configs, main_ros.py,
    and the frontend build context's npm manifests).
    Those paths are listed in PHASE0_COMPOSE_ARTIFACTS.

YAML subset parser
    This job is stdlib-only: GitHub `ci.yml` has no Docker daemon, so
    `docker compose config --format json` cannot be the merge oracle.
    parse_yaml_document covers mappings, lists, anchors, and `<<` merges
    for the Compose subset we lint. A later CI job may add compose-config
    snapshots once compose.yaml and Docker-in-CI exist.

Out of scope
    `(--profile real) XOR (ROKEY_COMPOSITION=main_ros)` cannot be checked
    here: Compose does not inject the active profile into container env.
    That guard belongs in a compose-up wrapper, not this static linter.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

WRITE_NODE_METHODS = frozenset({"create_publisher", "create_client"})
FORBIDDEN_MODULES = frozenset({"subprocess", "ctypes", "importlib"})
FORBIDDEN_OS_CALLS = frozenset({"system", "popen"})
ROS_ENV_PREFIXES = ("ROS_", "RMW_", "CYCLONEDDS_")
ROS_COMMAND_MARKERS = ("ros2", "rclpy", "rmw_cyclonedds")
KNOWN_ROS_SERVICES = frozenset(
    {
        "camera",
        "vision",
        "robot-driver",
        "web-api",
        "stream-relay",
        "stream-gateway",
        "stream_gateway",
    }
)
COMPOSE_FILENAMES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yaml",
    "compose.yml",
)
GATEWAY_DIRNAMES = ("services/stream_gateway", "services/stream-gateway")
# Architecture §3/§5 + implementation-plan Phase 0 contract files.
# `docker compose config` does not verify that these exist on disk.
PHASE0_COMPOSE_ARTIFACTS = (
    "docker/camera.Dockerfile",
    "docker/vision.Dockerfile",
    "docker/robot.Dockerfile",
    "docker/api.Dockerfile",
    "docker/stream.Dockerfile",
    "docker/frontend.Dockerfile",
    "docker/task.Dockerfile",
    "docker/ros-entrypoint.sh",
    "config/cyclonedds/cyclonedds.xml",
    "config/camera/d435i.yaml",
    "config/stream_topics.yaml",
    "src/rokey_p2/api/main_ros.py",
    "docker/socket-proxy/haproxy.cfg",
    # frontend build context (`build.context: ./web/frontend`). Compose renders
    # a missing context without complaint and frontend.Dockerfile then dies at
    # `COPY package.json package-lock.json` / `npm ci`. Naming both manifests
    # covers the directory too: neither can exist without it.
    "web/frontend/package.json",
    "web/frontend/package-lock.json",
    # stream image build context: docker/stream.Dockerfile COPYs both halves of
    # the rokey_p2_stream namespace package. A missing one renders fine and then
    # dies at `python3 -m rokey_p2_stream.<role>` inside the container.
    "services/stream_gateway/rokey_p2_stream/gateway.py",
    "services/stream_relay/rokey_p2_stream/relay.py",
)
WORKERS_RE = re.compile(r"--workers(?:=|\s+)(\d+)")
LOCALHOST_RANGE = "LOCALHOST"
LOCALHOST_LOCK_ENV = "ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST"

_TRUTHY = {"true", "yes", "on"}
_FALSEY = {"false", "no", "off"}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def check_compose_file(path: Path) -> list[str]:
    if not path.is_file():
        return [f"compose file not found: {path}"]
    return check_compose_text(path.read_text(encoding="utf-8"), source=str(path))


def check_compose_text(text: str, *, source: str = "compose") -> list[str]:
    try:
        parsed = parse_yaml_document(text)
    except YamlParseError as exc:
        return [f"{source}: {exc}"]
    if not isinstance(parsed, dict):
        return [f"{source}: compose root must be a mapping"]
    services = parsed.get("services")
    if not isinstance(services, dict):
        return [f"{source}: missing services mapping"]

    violations: list[str] = []
    for name, spec in services.items():
        if spec is None:
            spec = {}
        if not isinstance(spec, dict):
            violations.append(f"{source}: service {name!r} must be a mapping")
            continue
        if _is_privileged(spec.get("privileged")):
            violations.append(f"{source}: service {name!r} sets privileged: true")
        workers = _uvicorn_workers(spec)
        if workers is not None and workers > 1:
            violations.append(
                f"{source}: service {name!r} sets uvicorn workers={workers} (must be 1)"
            )
        if _is_ros_service(name, spec) and not _has_localhost_lock(spec):
            violations.append(f"{source}: ROS service {name!r} missing {LOCALHOST_LOCK_ENV}")
    return violations


def check_stream_gateway(path: Path) -> list[str]:
    if path.is_file():
        files = [path]
    elif path.is_dir():
        files = sorted(path.rglob("*.py"))
    else:
        return [f"stream-gateway path not found: {path}"]
    violations: list[str] = []
    for file in files:
        violations.extend(
            check_stream_gateway_source(file.read_text(encoding="utf-8"), source_name=str(file))
        )
    return violations


def check_stream_gateway_source(source: str, *, source_name: str = "stream-gateway") -> list[str]:
    label = source_name
    try:
        tree = ast.parse(source, filename=label)
    except SyntaxError as exc:
        return [f"{label}: syntax error: {exc.msg}"]

    violations: list[str] = []
    aliases = _import_aliases(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in FORBIDDEN_MODULES:
                    violations.append(f"{label}:{node.lineno}: import of forbidden module {root}")
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root = node.module.split(".", 1)[0]
                if root in FORBIDDEN_MODULES:
                    violations.append(f"{label}:{node.lineno}: import of forbidden module {root}")
        elif isinstance(node, ast.Call):
            violations.extend(_call_violations(node, aliases, label))
    return violations


def _call_violations(node: ast.Call, aliases: dict[str, str], label: str) -> list[str]:
    found: list[str] = []
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr in WRITE_NODE_METHODS:
        found.append(f"{label}:{node.lineno}: {func.attr}() is not allowed in stream-gateway")
    elif isinstance(func, ast.Name) and func.id in WRITE_NODE_METHODS:
        found.append(f"{label}:{node.lineno}: {func.id}() is not allowed in stream-gateway")
    elif isinstance(func, ast.Attribute) and func.attr in FORBIDDEN_OS_CALLS:
        owner = func.value
        if isinstance(owner, ast.Name) and aliases.get(owner.id) == "os":
            found.append(
                f"{label}:{node.lineno}: os.{func.attr}() is not allowed in stream-gateway"
            )
    elif isinstance(func, ast.Name) and aliases.get(func.id) in {
        f"os.{name}" for name in FORBIDDEN_OS_CALLS
    }:
        found.append(f"{label}:{node.lineno}: {func.id}() is not allowed in stream-gateway")
    if isinstance(func, ast.Name) and func.id == "getattr":
        for arg in node.args[1:2]:
            if isinstance(arg, ast.Constant) and arg.value in WRITE_NODE_METHODS:
                found.append(
                    f"{label}:{node.lineno}: getattr(..., {arg.value!r}) is not allowed "
                    "in stream-gateway"
                )
    return found


def _import_aliases(tree: ast.AST) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split(".", 1)[0]] = alias.name.split(".", 1)[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".", 1)[0]
            for alias in node.names:
                local = alias.asname or alias.name
                aliases[local] = f"{root}.{alias.name}" if root == "os" else root
    return aliases


def _is_privileged(value: object) -> bool:
    if value is True:
        return True
    if isinstance(value, str) and value.strip().lower() in _TRUTHY:
        return True
    return False


def _environment_items(spec: dict[object, object]) -> dict[str, str]:
    raw = spec.get("environment")
    items: dict[str, str] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            items[str(key)] = "" if value is None else str(value)
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, str):
                continue
            if "=" in entry:
                key, value = entry.split("=", 1)
                items[key] = value
            else:
                items[entry] = ""
    return items


def _joined_process_text(spec: dict[object, object]) -> str:
    parts: list[str] = []
    for key in ("command", "entrypoint"):
        value = spec.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return " ".join(parts)


def _is_ros_service(name: str, spec: dict[object, object]) -> bool:
    if name in KNOWN_ROS_SERVICES:
        return True
    env = _environment_items(spec)
    if any(key.startswith(ROS_ENV_PREFIXES) for key in env):
        return True
    command = _joined_process_text(spec).lower()
    return any(marker in command for marker in ROS_COMMAND_MARKERS)


def _has_localhost_lock(spec: dict[object, object]) -> bool:
    env = _environment_items(spec)
    range_value = env.get("ROS_AUTOMATIC_DISCOVERY_RANGE", "").strip().upper()
    return range_value == LOCALHOST_RANGE


def _uvicorn_workers(spec: dict[object, object]) -> int | None:
    env = _environment_items(spec)
    raw_env = env.get("UVICORN_WORKERS")
    if raw_env is not None and raw_env.strip().isdigit():
        return int(raw_env.strip())
    match = WORKERS_RE.search(_joined_process_text(spec))
    if match:
        return int(match.group(1))
    return None


class YamlParseError(ValueError):
    pass


def parse_yaml_document(text: str) -> object:
    """Parse the Compose YAML subset this checker needs (stdlib, no Docker)."""
    lines = list(_yaml_lines(text))
    anchors: dict[str, object] = {}
    value, index = _parse_value(lines, 0, 0, anchors)
    if index < len(lines):
        raise YamlParseError(f"unexpected content at line {lines[index][0]}")
    return value


def _yaml_lines(text: str) -> Iterator[tuple[int, int, str]]:
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw:
            raise YamlParseError(f"tabs are not allowed at line {lineno}")
        stripped = raw.split("#", 1)[0].rstrip()
        if not stripped:
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        yield lineno, indent, stripped.lstrip(" ")


def _parse_value(
    lines: list[tuple[int, int, str]],
    index: int,
    min_indent: int,
    anchors: dict[str, object],
) -> tuple[object, int]:
    if index >= len(lines):
        return None, index
    _, indent, content = lines[index]
    if indent < min_indent:
        return None, index
    if content.startswith("- "):
        return _parse_list(lines, index, indent, anchors)
    return _parse_mapping(lines, index, indent, anchors)


def _parse_mapping(
    lines: list[tuple[int, int, str]],
    index: int,
    indent: int,
    anchors: dict[str, object],
) -> tuple[dict[object, object], int]:
    mapping: dict[object, object] = {}
    while index < len(lines):
        lineno, line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise YamlParseError(f"unexpected indent at line {lineno}")
        if content.startswith("- "):
            raise YamlParseError(f"sequence item in mapping at line {lineno}")
        key, rest, anchor_name = _split_key(content, lineno)
        index += 1
        if rest is None:
            if index < len(lines) and lines[index][1] > indent:
                value, index = _parse_value(lines, index, indent + 1, anchors)
            else:
                value = None
        else:
            value = _parse_scalar(rest, lineno)
        if anchor_name is not None:
            anchors[anchor_name] = value
        if key == "<<":
            merged = _resolve_merge(value, anchors, lineno)
            mapping = {**merged, **mapping}
        else:
            mapping[key] = value
    return mapping, index


def _parse_list(
    lines: list[tuple[int, int, str]],
    index: int,
    indent: int,
    anchors: dict[str, object],
) -> tuple[list[object], int]:
    items: list[object] = []
    while index < len(lines):
        lineno, line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise YamlParseError(f"unexpected indent at line {lineno}")
        if not content.startswith("- "):
            break
        item_text = content[2:]
        index += 1
        if item_text == "" or item_text.endswith(":"):
            if index < len(lines) and lines[index][1] > indent:
                value, index = _parse_value(lines, index, indent + 1, anchors)
            else:
                value = None
            if item_text.endswith(":"):
                key = item_text[:-1].strip()
                value = {key: value}
        elif ":" in item_text and not item_text.startswith(("'", '"')):
            nested, _ = _parse_mapping(
                [(lineno, indent + 2, item_text)],
                0,
                indent + 2,
                anchors,
            )
            if index < len(lines) and lines[index][1] > indent:
                extra, index = _parse_mapping(lines, index, lines[index][1], anchors)
                nested.update(extra)
            value = nested
        else:
            value = _parse_scalar(item_text, lineno)
        items.append(value)
    return items, index


def _split_key(content: str, lineno: int) -> tuple[str, str | None, str | None]:
    if content.startswith("<<:"):
        rest = content[3:].strip()
        return "<<", rest or None, None
    match = re.match(r"^([^:]+?):\s*(.*)$", content)
    if not match:
        raise YamlParseError(f"expected key: value at line {lineno}")
    key = match.group(1).strip()
    rest = match.group(2).strip()
    anchor_name = None
    if rest.startswith("&"):
        parts = rest.split(None, 1)
        anchor_name = parts[0][1:]
        rest = parts[1] if len(parts) > 1 else ""
    if rest in {"", "|", ">"}:
        return key, None, anchor_name
    return key, rest, anchor_name


def _parse_scalar(raw: str, lineno: int) -> object:
    if raw.startswith("*"):
        return {"__alias__": raw[1:]}
    if raw.startswith("&"):
        raise YamlParseError(f"unsupported inline anchor at line {lineno}")
    if (raw.startswith('"') and raw.endswith('"')) or (raw.startswith("'") and raw.endswith("'")):
        return raw[1:-1]
    lowered = raw.lower()
    if lowered in _TRUTHY:
        return True
    if lowered in _FALSEY:
        return False
    if lowered in {"null", "~"}:
        return None
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return raw


def _resolve_merge(value: object, anchors: dict[str, object], lineno: int) -> dict[object, object]:
    alias = _alias_name(value)
    if alias is None:
        raise YamlParseError(f"merge key must reference an anchor at line {lineno}")
    if alias not in anchors:
        raise YamlParseError(f"unknown anchor {alias!r} at line {lineno}")
    merged = anchors[alias]
    if not isinstance(merged, dict):
        raise YamlParseError(f"anchor {alias!r} is not a mapping at line {lineno}")
    return dict(merged)


def _alias_name(value: object) -> str | None:
    if isinstance(value, dict) and set(value) == {"__alias__"}:
        name = value["__alias__"]
        return str(name)
    if isinstance(value, str) and value.startswith("*"):
        return value[1:]
    return None


def default_compose_path(root: Path) -> Path | None:
    for name in COMPOSE_FILENAMES:
        candidate = root / name
        if candidate.is_file():
            return candidate
    return None


def default_gateway_path(root: Path) -> Path | None:
    for name in GATEWAY_DIRNAMES:
        candidate = root / name
        if candidate.exists():
            return candidate
    return None


# The two rokey_p2_stream portions are one PEP 420 namespace package split
# across directories (docker/stream.Dockerfile explains why). An __init__.py in
# either one turns it into a regular package and the other half disappears at
# import time — with no error, just a missing module. The Dockerfile comment was
# the only thing guarding that; this makes it mechanical.
STREAM_NAMESPACE_PORTIONS = (
    "services/stream_gateway/rokey_p2_stream",
    "services/stream_relay/rokey_p2_stream",
)


def check_stream_namespace_package(root: Path) -> list[str]:
    violations: list[str] = []
    for relative in STREAM_NAMESPACE_PORTIONS:
        portion = root / relative
        if not portion.is_dir():
            continue
        if (portion / "__init__.py").exists():
            violations.append(
                f"{relative}/__init__.py must not exist: rokey_p2_stream is a PEP 420 "
                "namespace package split across two directories, and a regular package "
                "here hides the other portion at import time"
            )
    return violations


def check_phase0_artifacts(root: Path) -> list[str]:
    violations: list[str] = []
    for relative in PHASE0_COMPOSE_ARTIFACTS:
        path = root / relative
        if not path.is_file():
            violations.append(
                f"{root}: compose-referenced artifact missing: {relative} "
                "(docker compose config does not check build-context files)"
            )
    return violations


def collect_violations(
    *,
    compose: Path | None = None,
    gateway: Path | None = None,
    root: Path | None = None,
) -> list[str]:
    report, _skips = collect_report(compose=compose, gateway=gateway, root=root)
    return report


def collect_report(
    *,
    compose: Path | None = None,
    gateway: Path | None = None,
    root: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Inspect compose/gateway paths.

    A supplied compose/gateway path is always inspected (missing file fails).
    An omitted path uses the default under root; absence is a skip, not a
    failure. Phase 0 artifact fail-fast runs only when compose is discovered
    at the default path — targeted `--compose` checks do not require the
    rest of the Phase 0 tree.
    """
    base = root or repo_root()
    violations: list[str] = []
    skips: list[str] = []

    if compose is not None:
        violations.extend(check_compose_file(compose))
    else:
        compose_path = default_compose_path(base)
        if compose_path is None:
            skips.append(
                f"skip: compose.yaml not present under {base}; "
                "compose isolation checks and Phase 0 compose-referenced "
                "artifacts are skipped"
            )
        else:
            violations.extend(check_compose_file(compose_path))
            violations.extend(check_phase0_artifacts(base))

    violations.extend(check_stream_namespace_package(base))
    if gateway is not None:
        violations.extend(check_stream_gateway(gateway))
    else:
        gateway_path = default_gateway_path(base)
        if gateway_path is None:
            skips.append(
                f"skip: services/stream_gateway not present under {base}; "
                "stream-gateway AST checks are skipped"
            )
        else:
            violations.extend(check_stream_gateway(gateway_path))
    return violations, skips


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--compose",
        type=Path,
        help="compose file to inspect (missing file fails; omit to skip if absent)",
    )
    parser.add_argument(
        "--gateway",
        type=Path,
        help="stream-gateway file or directory (missing path fails; omit to skip if absent)",
    )
    parser.add_argument("--root", type=Path, default=None, help="repository root for defaults")
    args = parser.parse_args(argv)
    violations, skips = collect_report(
        compose=args.compose,
        gateway=args.gateway,
        root=args.root,
    )
    for item in skips:
        print(item)
    if not violations:
        return 0
    for item in violations:
        print(item, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
