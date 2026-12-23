"""Real composition root selected by ROKEY_COMPOSITION=main_ros.

This module used to be a fail-closed stub. It refused to start because the only
`ProcessSupervisor` was `FakeProcessSupervisor`, which reports a stop it never
performed — and ADR 0002 judged "no server" safer than "a server that lies about
having stopped the robot". The stub was the second-best answer available.

The adapters now exist, so this wires them. **The fakes still do not appear
here.** `rokey_p2.api.main` remains the only place they are assembled, and a
regression that reaches for one is what `tests/test_main_ros.py` watches for.

**Nothing ROS is imported at module scope.** uvicorn imports this file to find
`app`, and CI imports it to check the wiring, neither of which has rclpy. The
gateway loads rclpy inside its lifespan; the robot link is handed the node once
that has started.

**Before the node is attached, and after it detaches, the robot reads as
disconnected.** That is not a placeholder — it is the honest observation, and
`RobotControlPolicy` turns it into a 503 rather than letting a command go to a
robot nobody can see.
"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from rokey_p2.adapters.dialog_intent import KeywordThenToolsExtractor
from rokey_p2.adapters.docker.supervisor import DockerProcessSupervisor
from rokey_p2.adapters.keyword_intent import KeywordIntentExtractor
from rokey_p2.adapters.openai_chat import OpenAIChatResponder
from rokey_p2.adapters.openai_tools import OpenAIToolIntentExtractor
from rokey_p2.adapters.ros.gateway import RosGateway
from rokey_p2.adapters.ros.pick_and_place import (
    RosGraspPlanner,
    RosGripper,
    RosMotionExecutor,
    load_pnp_runtime,
)
from rokey_p2.adapters.ros.robot import (
    RosRobotControl,
    RosRobotLink,
    RosRobotSafety,
    load_robot_runtime,
)
from rokey_p2.adapters.ros.scan_3d_map import RosScan3dMap, load_scan_runtime
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.dialog_http import MAIN_ROS_DIALOG_ACTIONS, DialogBinding
from rokey_p2.api.main import env_flag
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding, PickAndPlaceTaskSupervisor
from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.detection_registry import DetectionRegistry
from rokey_p2.application.pick_and_place import (
    AfterLiftVerifier,
    ParkWithoutQueue,
    PickAndPlaceUseCase,
    RuntimeStateProgress,
    SnapshotStandbyProbe,
)
from rokey_p2.application.pnp_config import (
    apply_runtime_toggles,
    load_pick_and_place_config,
    with_click_window,
)
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.application.scan_3d_map import Scan3dMapUseCase
from rokey_p2.domain.policy import VoiceIntentPolicy
from rokey_p2.storage.dialog_conversations import DialogConversationStore
from rokey_p2.storage.robogpt_logger import RoboGPTLogger
from rokey_p2.storage.snapshot_store import SnapshotStore
from rokey_p2.storage.sqlite import (
    SqliteReviewQueueRepository,
    SqliteRulesRepository,
    SqliteStore,
)

LOGGER = logging.getLogger("rokey_p2.api.main_ros")

MANAGED_WORKER = "vision"
"""The perception container the click admission gate probes (`perception_running`).

Until 09-10 this was also what the safe-stop sequence stopped, so every
「런타임 중지」 took perception down and the next click answered
`perception_stopped`. The stop target is now `TASK_RUNNER`. This stays a
**container** name because `DockerProcessSupervisor` addresses the socket proxy
by it; `compose.yaml` pins `container_name: vision` for that reason.
"""

TASK_RUNNER = "pick_and_place"
"""The managed worker the safe-stop sequence cancels: the pick-and-place run
inside this process (`PickAndPlaceTaskSupervisor`). Not a container, so the
stop leaves `vision`, the task worker and the robot nodes up; only the run
that could keep commanding motion after the estop is cancelled.
"""


class MainRosNotWiredError(RuntimeError):
    """A required setting is missing, so this root refuses to build an app.

    Kept from the stub on purpose. The failure mode it names has moved — from
    "the adapters do not exist" to "the adapters exist but were not told where
    to reach the robot stack" — and both end the same way: no server, rather
    than a server that cannot stop what it starts.
    """


def _required(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise MainRosNotWiredError(
            f"{name} is required by rokey_p2.api.main_ros. "
            "Use ROKEY_COMPOSITION=main for the fake composition root."
        )
    return value


def _motion_result_timeout() -> float:
    """How long a published command may go unanswered before it is a failure.

    ADR 0002 leaves the motion timeout undecided (DSR 실측 후), so there is no
    repo default: the deployment states it. A missing value fails startup rather
    than inheriting a number nobody measured.
    """

    raw = _required("ROKEY_MOTION_RESULT_TIMEOUT_SECONDS")
    try:
        seconds = float(raw)
    except ValueError as error:
        raise MainRosNotWiredError(
            f"ROKEY_MOTION_RESULT_TIMEOUT_SECONDS must be a number, got {raw!r}"
        ) from error
    if seconds <= 0:
        raise MainRosNotWiredError(
            f"ROKEY_MOTION_RESULT_TIMEOUT_SECONDS must be positive, got {seconds}"
        )
    return seconds


def _detection_registry() -> DetectionRegistry | None:
    """The click window, or nothing when nobody has stated it.

    `ROKEY_DETECTION_TTL_SECONDS` has no default. How long a click takes to
    reach `POST` is a measured property of this deployment, and a number picked
    here would decide, unmeasured, when an operator's pick stops counting.
    Unset means the registry is not built and anything that needs it refuses —
    the same shape as `pick_and_place.enabled`.
    """

    raw = (os.getenv("ROKEY_DETECTION_TTL_SECONDS") or "").strip()
    if not raw:
        return None
    ttl = float(raw)
    if ttl <= 0.0:
        raise ValueError("ROKEY_DETECTION_TTL_SECONDS must be positive")
    return DetectionRegistry(ttl_s=ttl)


def _snapshot_stale_after() -> float:
    """How long the robot cache may go unfed before it reads `STALE`.

    No default. The node publishes at 10 Hz, so any sane value is a small
    multiple of 100 ms — but "how long may the screen keep showing the last
    observation as live" is an operating decision, and 09-08 showed what
    happens when the answer is "forever".
    """

    raw = (os.getenv("ROKEY_SNAPSHOT_STALE_AFTER_SECONDS") or "").strip()
    if not raw:
        raise ValueError("ROKEY_SNAPSHOT_STALE_AFTER_SECONDS is required")
    value = float(raw)
    if value <= 0:
        raise ValueError("ROKEY_SNAPSHOT_STALE_AFTER_SECONDS must be positive")
    return value


def _pick_and_place_binding(detections: DetectionRegistry | None) -> PickAndPlaceBinding:
    """Config and registry only. The use case waits for the ROS node."""

    binding = PickAndPlaceBinding(registry=detections)
    if detections is None:
        binding.refusal = "ROKEY_DETECTION_TTL_SECONDS is unset; a click cannot be resolved"
        return binding
    try:
        config = load_pick_and_place_config()
    except (OSError, ValueError) as error:
        binding.refusal = str(error)
        return binding
    binding.config = apply_runtime_toggles(with_click_window(config, detections.ttl_s))
    binding.refusal = "ROS node is not attached yet"
    return binding


def _grasp_from_binding(binding: PickAndPlaceBinding):
    def getter():
        use_case = binding.use_case
        if use_case is None:
            return None
        return use_case.grasp_snapshot()

    return getter


def _attach_pick_and_place(
    binding: PickAndPlaceBinding,
    *,
    node: object,
    robot: RosRobotControl,
    state: RuntimeStateStore,
    control: RobotControlService,
) -> None:
    """Build the use case now that rclpy exists. Leaves the binding unwired on failure."""

    timeout_s = (
        binding.config.motion_timeout_ms / 1000.0
        if binding.config is not None
        else _motion_result_timeout()
    )
    gripper: RosGripper | None = None
    try:
        runtime = load_pnp_runtime(node, call_timeout_s=timeout_s)
        gripper = RosGripper(runtime=runtime)
        # Web `gripper_open` shares this client. Assign before the use case so
        # a leftover hold can still be released if P&P wiring fails later.
        control.gripper = gripper
    except Exception as error:
        # An old interfaces image, a missing .srv, a bad timeout — none of
        # these should take the whole control plane down. The route stays 503.
        LOGGER.exception("pick and place adapters failed to load")
        control.gripper = None
        if binding.config is not None and binding.registry is not None:
            binding.use_case = None
            binding.refusal = f"pick and place adapters failed to load: {error}"
        return
    if binding.config is None or binding.registry is None:
        return
    assert gripper is not None
    try:
        binding.use_case = PickAndPlaceUseCase(
            config=binding.config,
            planner=RosGraspPlanner(runtime=runtime),
            motion=RosMotionExecutor(
                runtime=runtime,
                pre_grasp_offset_m=binding.config.pre_grasp_offset_mm / 1000.0,
            ),
            gripper=gripper,
            probe=SnapshotStandbyProbe(robot=robot),
            review=ParkWithoutQueue(),
            progress=RuntimeStateProgress(state),
            robot=robot,
            runtime=state,
            verifier=AfterLiftVerifier(),
        )
    except Exception as error:
        LOGGER.exception("pick and place adapters failed to load")
        binding.use_case = None
        binding.refusal = f"pick and place adapters failed to load: {error}"
        return
    binding.refusal = "pick and place is wired"


def _attach_scan_3d_map(
    binding: Scan3dMapBinding,
    *,
    node: object,
    state: RuntimeStateStore,
    detections_getter,
    timeout_s: float,
) -> None:
    """Build the scan use case now that rclpy exists. Failure leaves 503."""

    try:
        runtime = load_scan_runtime(node, call_timeout_s=timeout_s)
        binding.use_case = Scan3dMapUseCase(
            scanner=RosScan3dMap(runtime=runtime),
            runtime=state,
            detections=detections_getter,
        )
    except Exception as error:
        LOGGER.exception("scan_3d_map adapters failed to load")
        binding.use_case = None
        binding.refusal = f"scan_3d_map adapters failed to load: {error}"
        return
    binding.refusal = "scan_3d_map is wired"


def build_app() -> FastAPI:
    """Assemble the real root. Called at import; raises rather than degrading."""

    gateway = RosGateway()
    detections = _detection_registry()
    if detections is not None:
        gateway.set_detection_sink(detections.remember)
    link = RosRobotLink(load_robot_runtime, stale_after_s=_snapshot_stale_after())
    state = RuntimeStateStore()
    robot = RosRobotControl(link=link, result_timeout=_motion_result_timeout())
    control = RobotControlService(
        runtime=state,
        robot=robot,
        policy=RobotControlPolicy(),
    )
    pnp = _pick_and_place_binding(detections)
    scan = Scan3dMapBinding()
    docker = DockerProcessSupervisor.from_docker_host(_required("DOCKER_HOST"))
    lifecycle = RuntimeLifecycle(
        state=state,
        robot=RosRobotSafety(link=link),
        # The stop cancels the in-process run; the docker supervisor only
        # answers "is perception up" for the click gate (ADR 0004 §6-3: worker
        # stop must not remove perception or telemetry).
        supervisor=PickAndPlaceTaskSupervisor(binding=pnp, scan=scan),
        # True: this root drives a real robot, so the safe-stop sequence must
        # actually call emergency_stop. `main` passes False because its robot
        # is a fake and calling it would prove nothing.
        robot_mode_getter=lambda: True,
        worker_name=TASK_RUNNER,
        perception_supervisor=docker,
        perception_name=MANAGED_WORKER,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Start ROS, attach the write path to the same node, tear down in order.

        One rclpy context per process (ADR 0002 decision 1), so the link does not
        create a node — it borrows the gateway's. Detach happens before the
        gateway stops, so no publisher outlives the node that owns it.
        """

        async with gateway.lifespan(app):
            node = gateway.node
            if node is None:  # pragma: no cover - start() raises before this
                raise MainRosNotWiredError("ROS gateway started without a node")
            link.attach(node, gate=gateway.dispatching)
            _attach_pick_and_place(pnp, node=node, robot=robot, state=state, control=control)
            scan_timeout_s = (
                pnp.config.motion_timeout_ms / 1000.0
                if pnp.config is not None
                else _motion_result_timeout()
            )
            _attach_scan_3d_map(
                scan,
                node=node,
                state=state,
                detections_getter=gateway.last_detections,
                timeout_s=scan_timeout_s,
            )
            try:
                yield
            finally:
                pnp.use_case = None
                scan.use_case = None
                control.gripper = None
                link.detach()

    authenticator = OperatorAuthenticator(
        enabled=env_flag("ROKEY_OPERATOR_AUTH_ENABLED"),
        token=os.getenv("ROKEY_OPERATOR_TOKEN"),
    )
    store = SqliteStore(os.getenv("ROKEY_DB_PATH", "data/rokey_p2.db"))
    dialog_store = DialogConversationStore(
        Path(os.getenv("ROKEY_DIALOG_STORE", "data/dialog-conversations.json"))
    )
    return create_app(
        state=state,
        lifecycle=lifecycle,
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(
            enabled=env_flag("ROKEY_OPERATOR_AUTH_ENABLED"),
            token=os.getenv("ROKEY_VIEW_TOKEN"),
            operator=authenticator,
        ),
        review_queue=ReviewQueueService(
            repository=SqliteReviewQueueRepository(store), control=control
        ),
        rules=RulesService(repository=SqliteRulesRepository(store)),
        stream_sessions=StreamSessionIssuer(
            secret=os.getenv("STREAM_COOKIE_SECRET"),
            secure=env_flag("STREAM_COOKIE_SECURE", default=True),
        ),
        detections_getter=gateway.last_detections,
        grasp_getter=_grasp_from_binding(pnp),
        lifespan=lifespan,
        pick_and_place=pnp,
        scan_3d_map=scan,
        dialog=DialogBinding(
            extractor=KeywordThenToolsExtractor(
                keyword=KeywordIntentExtractor(),
                tools=OpenAIToolIntentExtractor.from_env(
                    detections_getter=gateway.last_detections,
                    robot_getter=gateway.snapshot,
                ),
            ),
            policy=VoiceIntentPolicy(allowed_actions=MAIN_ROS_DIALOG_ACTIONS),
            pick_and_place=pnp,
            scan_3d_map=scan,
            runtime=state,
            chat=OpenAIChatResponder.from_env(),
            control=control,
            detections_getter=gateway.last_detections,
            logger=RoboGPTLogger(Path(os.getenv("ROKEY_ROBOGPT_LOG_DIR") or "data/robogpt_logs")),
            snapshots=SnapshotStore(
                Path(os.getenv("ROKEY_ROBOGPT_SNAPSHOT_DIR") or "data/robogpt_snapshots")
            ),
        ),
        container_power=docker,
        dialog_store=dialog_store,
    )


app = build_app()
