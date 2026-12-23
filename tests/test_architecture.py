import ast
import inspect
from pathlib import Path

from rokey_p2.ports.robot import ProcessSupervisor, RobotControl, RobotSafety

SRC = Path(__file__).parents[1] / "src" / "rokey_p2"
PROVIDER_PACKAGES = {
    "aiosqlite",
    "anthropic",
    "cv2",
    "faster_whisper",
    "google",
    "langchain",
    "openai",
    "psycopg",
    "pyaudio",
    "pymongo",
    "rclpy",
    "redis",
    "requests",
    "sounddevice",
    "sqlalchemy",
    "transformers",
    "ultralytics",
    "whisper",
}
# ADR 0002 decision 2 makes these awaitable, so application code awaits them
# directly instead of bridging to a thread. ProcessSupervisor.stop is absent on
# purpose: it stays sync and application still reaches it through to_thread.
ROBOT_PORT_METHODS = frozenset({"emergency_stop", "execute", "snapshot"})


def imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_provider_sdks_do_not_leak_into_core_layers() -> None:
    core_files = [
        path
        for layer in ("domain", "ports", "application", "storage")
        for path in (SRC / layer).rglob("*.py")
    ]
    violations = {
        str(path.relative_to(SRC)): sorted(imported_roots(path) & PROVIDER_PACKAGES)
        for path in core_files
        if imported_roots(path) & PROVIDER_PACKAGES
    }

    assert violations == {}


def test_application_does_not_construct_adapters() -> None:
    violations = []
    for path in (SRC / "application").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "rokey_p2.adapters" in source or "rokey_p2.storage" in source:
            violations.append(str(path.relative_to(SRC)))

    assert violations == []


def test_fastapi_stays_in_api_layer() -> None:
    violations = []
    for layer in ("domain", "ports", "application", "adapters", "storage"):
        for path in (SRC / layer).rglob("*.py"):
            if "fastapi" in imported_roots(path):
                violations.append(str(path.relative_to(SRC)))

    assert violations == []


def test_robot_ports_are_awaitable() -> None:
    """ADR 0002 decision 2: robot ports are async, ProcessSupervisor stays sync."""
    not_awaitable = [
        f"{protocol.__name__}.{name}"
        for protocol, names in (
            (RobotSafety, ("emergency_stop",)),
            (RobotControl, ("snapshot", "execute")),
        )
        for name in names
        if not inspect.iscoroutinefunction(getattr(protocol, name))
    ]
    promoted = [
        f"ProcessSupervisor.{name}"
        for name in ("is_managed_running", "stop")
        if inspect.iscoroutinefunction(getattr(ProcessSupervisor, name))
    ]

    assert not_awaitable == []
    assert promoted == []


def test_application_does_not_wrap_robot_ports_in_to_thread() -> None:
    """ADR 0002 decision 2: the bridge to blocking robot calls belongs to adapters."""
    violations = []
    for path in (SRC / "application").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "to_thread"
                and node.args
                and isinstance(node.args[0], ast.Attribute)
                and node.args[0].attr in ROBOT_PORT_METHODS
            ):
                violations.append(f"{path.relative_to(SRC)}:{node.lineno} {node.args[0].attr}")

    assert violations == []


# ADR 0001: only server liveness is public. Every other HTTP route carries an
# authenticator, and every write route carries the operator one — a view token
# must never open a write. Route-by-route tests in tests/test_api.py check the
# behaviour; this one checks that a NEW route cannot be added without a grade.
PUBLIC_ROUTES = frozenset({"/api/health"})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _auth_grades(route: object) -> set[str]:
    """Names of the authenticator classes that gate a route.

    HTTP routes declare theirs as ``dependencies=``. The websocket route cannot
    (a rejected handshake has to close with a code, not raise), so it calls
    ``check`` in the handler — found here through the closure it captures, and
    only when the body really calls it.
    """
    grades: set[str] = set()
    for dependency in getattr(route, "dependencies", ()):
        bound = getattr(dependency.dependency, "__self__", None)
        if bound is not None:
            grades.add(type(bound).__name__)
    endpoint = getattr(route, "endpoint", None)
    closure = getattr(endpoint, "__closure__", None) or ()
    if closure and ".check(" in inspect.getsource(endpoint):
        for cell in closure:
            name = type(cell.cell_contents).__name__
            if name.endswith("Authenticator"):
                grades.add(name)
    return grades


def _route_label(route: object) -> str:
    methods = getattr(route, "methods", None)
    return f"{sorted(methods)[0] if methods else 'WS'} {route.path}"


def test_every_http_route_declares_an_auth_grade() -> None:
    from test_api import client  # tests/ is on sys.path (pytest prepend import mode)

    web, _ = client(auth_enabled=True)
    ungated = [
        _route_label(route)
        for route in web.app.routes
        if getattr(route, "path", None) is not None
        and route.path.startswith("/api/")
        and route.path not in PUBLIC_ROUTES
        and not _auth_grades(route)
    ]

    assert ungated == []


def test_write_routes_are_not_satisfied_by_a_view_token() -> None:
    from test_api import client  # tests/ is on sys.path (pytest prepend import mode)

    web, _ = client(auth_enabled=True)
    downgraded = [
        _route_label(route)
        for route in web.app.routes
        if getattr(route, "path", None) is not None
        and route.path.startswith("/api/")
        and getattr(route, "methods", set()) & WRITE_METHODS
        and _auth_grades(route) != {"OperatorAuthenticator"}
    ]

    assert downgraded == []
