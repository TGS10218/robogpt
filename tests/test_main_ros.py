"""main_ros is now wired. What it must never become is the fake root.

The old contract was "refuses to start". That refusal existed because the only
`ProcessSupervisor` was `FakeProcessSupervisor`, which reports a stop it never
performed — ADR 0002 judged no server safer than a server that lies about having
stopped the robot. The adapters exist now, so the refusal is gone and these
tests guard what replaced it:

1. **No fake is assembled here.** The regression that would undo ADR 0002 is a
   `FakeProcessSupervisor` reappearing to make startup easier.
2. **A missing setting still means no server.** The failure moved from "the
   adapters do not exist" to "nobody said where the robot stack is", and both
   end the same way.
3. **Nothing ROS is imported at module scope**, or CI cannot import this file
   at all and the wiring goes unchecked until the master PC.
4. **A robot nobody can see is a 503**, not a command sent hopefully.
5. **Destroy ordering** (ADR 0002 decision 7): after `destroy_node()` a handle
   raises, so a shutdown race is loud rather than a quiet no-op.
"""

from __future__ import annotations

import ast
import asyncio
import functools
import importlib.util
import os
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from rokey_p2.adapters.docker.supervisor import DockerHostError
from rokey_p2.adapters.ros.gateway import NodeDestroyedError, RosGateway
from rokey_p2.adapters.ros.robot import (
    RosRobotControl,
    RosRobotLink,
    RosRobotSafety,
)
from rokey_p2.application.robot_control import ControlError, ControlErrorCode
from rokey_p2.domain.robot import RobotCommand, RobotCommandKind, RobotLinkStatus

MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "rokey_p2" / "api" / "main_ros.py"

REQUIRED_ENV = {
    "DOCKER_HOST": "tcp://127.0.0.1:2375",
    "ROKEY_MOTION_RESULT_TIMEOUT_SECONDS": "5",
    "ROKEY_DB_PATH": ":memory:",
    "STREAM_COOKIE_SECRET": "x" * 32,
    "ROKEY_SNAPSHOT_STALE_AFTER_SECONDS": "3",
}


def asyncio_test(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


# `main_ros` raises at import when a required setting is missing — that is the
# fail-closed behaviour under test — so the module is imported once here under a
# valid environment and every settings case calls `build_app()` directly.
#
# Not `importlib.reload`: a reloaded module defines a *new* exception class, so
# `pytest.raises(MainRosNotWiredError)` would miss the one it raises. That bit
# once already.
with mock.patch.dict(os.environ, REQUIRED_ENV, clear=False):
    from rokey_p2.api import main_ros
    from rokey_p2.api.main_ros import MainRosNotWiredError


def build_with(**overrides: str):
    """Build the real root with a controlled environment. Empty string unsets."""

    env = {**REQUIRED_ENV, **overrides}
    with mock.patch.dict(os.environ, env, clear=False):
        for key, value in list(env.items()):
            if value == "":
                os.environ.pop(key, None)
        return main_ros.build_app()


class TestNoFakeIsAssembledHere:
    """The rule ADR 0002 wrote the stub for, kept after the stub is gone."""

    @staticmethod
    def _referenced_names() -> set[str]:
        """Names the code uses — not names the prose mentions.

        The module docstring explains *why* `FakeProcessSupervisor` is not here,
        so a substring search over the file flags its own explanation. What
        matters is whether the name is imported or called.
        """

        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        used: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                used.update(alias.name for alias in node.names)
            elif isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.Attribute):
                used.add(node.attr)
        return used

    def test_no_fake_adapter_is_imported_or_called(self):
        used = self._referenced_names()
        for fake in ("FakeProcessSupervisor", "FakeRobotControl", "FakeRobotSafety"):
            assert fake not in used, f"{fake} must only be assembled in api.main"

    def test_the_fake_module_is_not_imported_at_all(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        modules = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        assert "rokey_p2.adapters.fake" not in modules

    def test_it_imports_the_real_adapters(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        assert {"DockerProcessSupervisor", "RosGateway", "RosRobotControl", "RosRobotSafety"} <= (
            imported
        )
        assert {"RosGraspPlanner", "RosMotionExecutor", "RosGripper"} <= imported
        assert {
            "KeywordIntentExtractor",
            "DialogBinding",
            "VoiceIntentPolicy",
            "OpenAIChatResponder",
        } <= imported

    def test_a_failed_pnp_attach_does_not_kill_the_server(self):
        """Missing ExecuteMotionStage on an old image must leave the route 503."""

        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        attach = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_attach_pick_and_place"
        )
        assert any(isinstance(node, ast.Try) for node in attach.body)

    def test_a_failed_scan_attach_does_not_kill_the_server(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        attach = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_attach_scan_3d_map"
        )
        assert any(isinstance(node, ast.Try) for node in attach.body)

    def test_the_safe_stop_sequence_actually_calls_emergency_stop(self):
        """`main` passes `robot_mode_getter=lambda: False` — its robot is a fake.

        Copying that here would skip `emergency_stop` on a real robot and still
        publish idle, which is the exact claim the safe-stop sequence exists to
        make honestly.
        """

        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        getters = [
            keyword.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            for keyword in node.keywords
            if keyword.arg == "robot_mode_getter"
        ]
        assert len(getters) == 1
        body = getters[0].body  # type: ignore[union-attr]
        assert isinstance(body, ast.Constant) and body.value is True


class TestNoRosImportAtModuleScope:
    def test_ci_can_import_this_file_without_rclpy(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        names: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
        leaked = [n for n in names if n.startswith(("rclpy", "rokey_p2_interfaces", "std_srvs"))]
        assert leaked == []

    def test_the_module_imports_and_exposes_an_app(self):
        assert main_ros.app is not None


class TestAMissingSettingStillMeansNoServer:
    @pytest.mark.parametrize("missing", ["DOCKER_HOST", "ROKEY_MOTION_RESULT_TIMEOUT_SECONDS"])
    def test_startup_refuses_rather_than_guessing(self, missing):
        with pytest.raises(MainRosNotWiredError) as raised:
            build_with(**{missing: ""})
        assert missing in str(raised.value)

    @pytest.mark.parametrize("bad", ["soon", "-1", "0"])
    def test_an_unusable_motion_timeout_refuses(self, bad):
        # ADR 0002 leaves this value undecided, so there is no default to fall
        # back to — a wrong one would be inherited silently by every deployment.
        with pytest.raises(MainRosNotWiredError):
            build_with(ROKEY_MOTION_RESULT_TIMEOUT_SECONDS=bad)

    def test_a_bad_docker_host_refuses(self):
        # The supervisor's own error, not swallowed and re-raised as something
        # vaguer: the operator needs to be sent to DOCKER_HOST, not to this file.
        with pytest.raises(DockerHostError):
            build_with(DOCKER_HOST="unix:///var/run/docker.sock")


class TestAnUnseenRobotIsA503:
    """`RobotControlPolicy` already does this; the wiring must not undo it."""

    @asyncio_test
    async def test_the_link_reads_disconnected_before_it_is_attached(self):
        link = RosRobotLink(
            lambda: pytest.fail("runtime must not load before attach"), stale_after_s=3.0
        )
        snapshot = await RosRobotControl(link=link, result_timeout=1.0).snapshot()
        assert snapshot.link is RobotLinkStatus.DISCONNECTED

    @asyncio_test
    async def test_a_command_to_an_unattached_link_fails_rather_than_publishing(self):
        link = RosRobotLink(
            lambda: pytest.fail("runtime must not load before attach"), stale_after_s=3.0
        )
        result = await RosRobotControl(link=link, result_timeout=1.0).execute(
            RobotCommand(command_id="c1", kind=RobotCommandKind.HOME)
        )
        assert result.ok is False

    @asyncio_test
    async def test_the_policy_turns_a_disconnected_robot_into_robot_unavailable(self):
        from rokey_p2.application.robot_control import (
            RobotControlPolicy,
            RobotControlService,
        )
        from rokey_p2.application.runtime_state import RuntimeStateStore

        link = RosRobotLink(
            lambda: pytest.fail("runtime must not load before attach"), stale_after_s=3.0
        )
        service = RobotControlService(
            runtime=RuntimeStateStore(),
            robot=RosRobotControl(link=link, result_timeout=1.0),
            policy=RobotControlPolicy(),
        )
        with pytest.raises(ControlError) as raised:
            await service.execute(RobotCommand(command_id="c1", kind=RobotCommandKind.HOME))
        assert raised.value.code is ControlErrorCode.ROBOT_UNAVAILABLE

    @asyncio_test
    async def test_emergency_stop_still_reaches_the_lane_and_reports_failure(self):
        # estop bypasses the connection gate (ADR 0002 decision 4). With no link
        # it must still answer, and answer False — never a silent success.
        link = RosRobotLink(
            lambda: pytest.fail("runtime must not load before attach"), stale_after_s=3.0
        )
        result = await RosRobotSafety(link=link).emergency_stop()
        assert result.ok is False


# --- destroy 가드 (ADR 0002 결정 7) -------------------------------------------


class GuardedPublisher:
    """Mirrors rclpy: a handle used after its node is destroyed raises."""

    def __init__(self, node: DestroyableNode) -> None:
        self._node = node
        self.published: list[Any] = []

    def publish(self, message: Any) -> None:
        self._node.assert_alive("publish")
        self.published.append(message)


class GuardedClient:
    def __init__(self, node: DestroyableNode) -> None:
        self._node = node
        self.calls: list[Any] = []

    def service_is_ready(self) -> bool:
        self._node.assert_alive("service_is_ready")
        return True

    def call_async(self, request: Any) -> Any:
        self._node.assert_alive("call_async")
        self.calls.append(request)
        return _NeverFuture()


class _NeverFuture:
    def add_done_callback(self, callback: Any) -> None:
        return


class DestroyableNode:
    """A fake node whose handles refuse work after `destroy_node()`.

    A fake that stayed usable after destroy would let a shutdown-ordering test
    pass while the real system raised `InvalidHandle` in production. The point
    of the guard is that the mistake is loud.
    """

    def __init__(self) -> None:
        self.destroyed = False
        self.publishers: list[GuardedPublisher] = []
        self.clients: list[GuardedClient] = []

    def assert_alive(self, operation: str) -> None:
        if self.destroyed:
            raise NodeDestroyedError(f"{operation} after destroy_node()")

    def create_publisher(self, msg_type: Any, topic: str, qos: Any) -> GuardedPublisher:
        publisher = GuardedPublisher(self)
        self.publishers.append(publisher)
        return publisher

    def create_subscription(self, msg_type: Any, topic: str, callback: Any, qos: Any) -> object:
        return object()

    def create_client(self, srv_type: Any, name: str) -> GuardedClient:
        client = GuardedClient(self)
        self.clients.append(client)
        return client

    def destroy_node(self) -> None:
        self.destroyed = True


class TestDestroyGuard:
    def test_publish_after_destroy_raises_a_custom_exception(self):
        node = DestroyableNode()
        publisher = node.create_publisher(object, "/t", 1)
        publisher.publish("before")
        node.destroy_node()
        with pytest.raises(NodeDestroyedError):
            publisher.publish("after")

    def test_call_async_after_destroy_raises_a_custom_exception(self):
        node = DestroyableNode()
        client = node.create_client(object, "/s")
        client.call_async(object())
        node.destroy_node()
        with pytest.raises(NodeDestroyedError):
            client.call_async(object())

    def test_the_exception_is_not_a_bare_runtime_error_callers_would_swallow(self):
        assert issubclass(NodeDestroyedError, RuntimeError)
        assert NodeDestroyedError is not RuntimeError


class TestGatewayDispatchGate:
    """`stopped` flag plus in-flight counter, not one or the other."""

    def test_dispatch_is_refused_once_stop_has_begun(self):
        gateway = RosGateway()
        gateway.stop()  # never started: returns early but still sets the flag
        assert gateway.stopped is True
        with pytest.raises(NodeDestroyedError):
            with gateway.dispatching():
                pytest.fail("a request entered after shutdown began")

    def test_a_started_gate_admits_requests(self):
        gateway = RosGateway()
        with gateway.dispatching():
            pass

    def test_stop_waits_for_an_in_flight_request(self):
        import threading

        gateway = RosGateway(shutdown_timeout=0.2)
        entered = threading.Event()
        release = threading.Event()
        order: list[str] = []

        def holder() -> None:
            with gateway.dispatching():
                entered.set()
                order.append("in-flight start")
                release.wait(1.0)
                order.append("in-flight end")

        thread = threading.Thread(target=holder)
        thread.start()
        entered.wait(1.0)

        def stopper() -> None:
            gateway.stop()
            order.append("stop returned")

        stop_thread = threading.Thread(target=stopper)
        stop_thread.start()
        release.set()
        thread.join(2.0)
        stop_thread.join(2.0)

        assert order == ["in-flight start", "in-flight end", "stop returned"]

    def test_the_counter_alone_is_not_the_guard(self):
        # Draining without refusing would let a request start during teardown.
        gateway = RosGateway()
        with gateway.dispatching():
            pass
        gateway.stop()
        with pytest.raises(NodeDestroyedError):
            with gateway.dispatching():
                pass


COMPOSE_PATH = Path(__file__).resolve().parents[1] / "compose.yaml"
CHECKER_PATH = (
    Path(__file__).resolve().parents[1] / "scripts" / "ci" / "check_architecture_invariants.py"
)


def _compose_services() -> dict[str, Any]:
    """`compose.yaml` services, read with the CI checker's own parser.

    Not PyYAML: it is not a declared dependency of this repo, and the checker
    already carries a parser for exactly this file.
    """

    spec = importlib.util.spec_from_file_location("check_architecture_invariants", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    parsed = checker.parse_yaml_document(COMPOSE_PATH.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    services = parsed["services"]
    assert isinstance(services, dict)
    return services


class TestTheManagedWorkerNamesARealContainer:
    """The perception probe asks docker for a container by name. The name has two homes.

    `DockerProcessSupervisor` calls `GET /containers/<name>/json` on the socket
    proxy, so `MANAGED_WORKER` is a **container** name, not a compose service
    name. Compose names containers `<project>-<service>-<index>` unless the
    service pins `container_name`, so "vision" resolves only because
    `compose.yaml` pins it — it read as `rokey_p2_b2-vision-1` until #152.

    Since 09-10 the safe-stop sequence no longer stops this container: its
    worker is the in-process pick-and-place run (`TASK_RUNNER`), and `vision`
    is only probed before a click is admitted. When the names drift the probe
    reads a 404 as "perception stopped" and every click is refused with
    `perception_stopped` while the container is in fact up. That is the state
    these tests exist to keep out of the repo.
    """

    def test_compose_pins_the_container_name_the_supervisor_will_ask_for(self) -> None:
        vision = _compose_services()["vision"]
        assert isinstance(vision, dict)
        assert vision.get("container_name") == main_ros.MANAGED_WORKER, (
            "compose.yaml services.vision.container_name must equal "
            f"main_ros.MANAGED_WORKER ({main_ros.MANAGED_WORKER!r}); without the pin "
            "compose names the container <project>-vision-1 and the stop request 404s"
        )

    def test_build_app_hands_that_constant_to_the_lifecycle(self) -> None:
        """Renaming the constant must not be sidestepped by a literal at the call.

        The test above compares compose against `MANAGED_WORKER`. If `build_app`
        passed some other string, compose could agree with a constant nobody
        uses. The container name goes to the *perception* probe; the stop
        target is the in-process runner and must not be a container name.
        """

        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        keywords = {
            keyword.arg: keyword.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            for keyword in node.keywords
            if keyword.arg in {"worker_name", "perception_name"}
        }
        assert set(keywords) == {"worker_name", "perception_name"}
        assert isinstance(keywords["perception_name"], ast.Name)
        assert keywords["perception_name"].id == "MANAGED_WORKER"
        assert isinstance(keywords["worker_name"], ast.Name)
        assert keywords["worker_name"].id == "TASK_RUNNER"
        assert main_ros.TASK_RUNNER != main_ros.MANAGED_WORKER

    def test_task_worker_is_composed_and_is_not_the_estop_stop_target(self) -> None:
        services = _compose_services()
        worker = services["task-worker"]
        vision = services["vision"]
        assert isinstance(worker, dict)
        assert isinstance(vision, dict)
        assert "ros2 run rokey_p2_task pick_and_place_worker" in str(worker["command"])
        assert "handeye_yaml:=" in str(worker["command"])
        assert vision.get("container_name") == main_ros.MANAGED_WORKER
        assert worker.get("container_name") != main_ros.MANAGED_WORKER
