"""FastAPI app factory; runtime dependencies are injected, not module globals."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated, Any

from fastapi import (
    Depends,
    FastAPI,
    Path,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import JSONResponse

from rokey_p2.api.auth import (
    HEADER,
    VIEW_HEADER,
    OperatorAuthenticator,
    OperatorAuthError,
    ViewAuthenticator,
)
from rokey_p2.api.bridge_ops import (
    payload_carries_forbidden_bridge_ops,
    websocket_json_payload,
)
from rokey_p2.api.delivery_http import DeliveryBinding, get_delivery_status, start_delivery
from rokey_p2.api.dialog_http import DialogBinding, submit_dialog_turn
from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding, start_operator_grasp
from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding, admit_scan_3d_map
from rokey_p2.api.stream_session import COOKIE_NAME, COOKIE_PATH, StreamSessionIssuer
from rokey_p2.api.telemetry import (
    TELEMETRY_INTERVAL_SECONDS,
    ObservedDetections,
    ObservedGrasp,
    TelemetryBroadcaster,
)
from rokey_p2.application.bringup import (
    BringupAction,
    BringupError,
    BringupErrorCode,
    BringupService,
    UnmanagedContainerPower,
)
from rokey_p2.application.review_queue import (
    ReviewQueueError,
    ReviewQueueErrorCode,
    ReviewQueueService,
    RulesService,
)
from rokey_p2.application.robot_control import ControlError, ControlErrorCode, RobotControlService
from rokey_p2.application.runtime_lifecycle import LifecycleCode, RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeSnapshot, RuntimeStateStore
from rokey_p2.domain.pick_and_place import MotionProfile
from rokey_p2.domain.robot import RobotSnapshot
from rokey_p2.ports.robot import ContainerPower
from rokey_p2.schemas.bringup import (
    BringupRequest,
    BringupResponse,
    BringupStatusResponse,
)
from rokey_p2.schemas.delivery import DeliveryStartRequest, DeliveryStatusResponse
from rokey_p2.schemas.dialog import DialogConversationsDocument, DialogTurnRequest
from rokey_p2.schemas.pick_and_place import PickAndPlaceAccepted, PickAndPlaceRequest
from rokey_p2.schemas.review import (
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    ReviewQueueResponse,
    ReviewSubmitRequest,
    ReviewSubmitResponse,
    RulesResponse,
    StreamSessionResponse,
)
from rokey_p2.schemas.robot import RobotCommandRequest, RobotCommandResponse
from rokey_p2.schemas.scan_3d_map import Scan3dMapAccepted, Scan3dMapRequest
from rokey_p2.storage.dialog_conversations import (
    DialogConversationStore,
    MemoryDialogConversationStore,
)

LOGGER = logging.getLogger("rokey_p2.api")

LIFECYCLE_HTTP = {
    LifecycleCode.STOPPED: 200,
    LifecycleCode.ALREADY_IDLE: 200,
    LifecycleCode.EMERGENCY_STOP_FAILED: 503,
    LifecycleCode.UNMANAGED_WORKER: 409,
    LifecycleCode.WORKER_STOP_FAILED: 503,
    LifecycleCode.STOP_TIMEOUT: 503,
}

# Provenance stamped on items this route enqueues. The queue producer question
# (which pipeline may enqueue on its own) stays open — see docs/planning/project-brief.md.
SUBMIT_SOURCE = "operator"

CONTROL_HTTP = {
    ControlErrorCode.RUNTIME_BUSY: 409,
    ControlErrorCode.ROBOT_MOVING: 409,
    ControlErrorCode.MOTION_IN_FLIGHT: 409,
    ControlErrorCode.ROBOT_UNAVAILABLE: 503,
    ControlErrorCode.TELEMETRY_STALE: 503,
    ControlErrorCode.COMMAND_FAILED: 503,
}

BRINGUP_HTTP = {
    BringupErrorCode.NOT_MANAGED: 409,
    BringupErrorCode.HOST_OWNED: 409,
    BringupErrorCode.ALREADY_UP: 409,
    BringupErrorCode.ALREADY_DOWN: 409,
    BringupErrorCode.RUNTIME_BUSY: 409,
    BringupErrorCode.ROBOT_MOVING: 409,
    BringupErrorCode.COMMAND_FAILED: 503,
}

REVIEW_HTTP = {
    ReviewQueueErrorCode.NOT_FOUND: 404,
    ReviewQueueErrorCode.CONFLICT: 409,
}

WS_POLICY_VIOLATION = 1008
AUTH_FRAME_TIMEOUT_SECONDS = 5.0
"""Grace for the first (auth) frame on `/api/ws/telemetry` (#92).

A browser `WebSocket` cannot carry `X-View-Token`, so a socket that fails the
header check is accepted and must present the token in its first JSON frame,
`{"type": "auth", "view_token": ...}` (or `operator_token`). Nothing is pushed
before that check passes; silence, a non-auth frame or a bad token closes the
socket with 1008. The frame grants the view level and nothing more. Query-string
tickets stay forbidden (web-ros.md §8.7-4).
"""


def create_app(
    *,
    state: RuntimeStateStore,
    lifecycle: RuntimeLifecycle,
    control: RobotControlService,
    authenticator: OperatorAuthenticator,
    view_authenticator: ViewAuthenticator,
    review_queue: ReviewQueueService,
    rules: RulesService,
    stream_sessions: StreamSessionIssuer,
    telemetry_interval_seconds: float = TELEMETRY_INTERVAL_SECONDS,
    detections_getter: ObservedDetections | None = None,
    grasp_getter: ObservedGrasp | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
    pick_and_place: PickAndPlaceBinding | None = None,
    scan_3d_map: Scan3dMapBinding | None = None,
    dialog: DialogBinding | None = None,
    container_power: ContainerPower | None = None,
    dialog_store: DialogConversationStore | MemoryDialogConversationStore | None = None,
    delivery: DeliveryBinding | None = None,
) -> FastAPI:
    telemetry = TelemetryBroadcaster(
        state=state,
        control=control,
        interval_seconds=telemetry_interval_seconds,
        detections_getter=detections_getter,
        grasp_getter=grasp_getter,
    )
    pnp = pick_and_place if pick_and_place is not None else PickAndPlaceBinding()
    scan = scan_3d_map if scan_3d_map is not None else Scan3dMapBinding()
    dlg = dialog if dialog is not None else DialogBinding()
    dlv = delivery if delivery is not None else DeliveryBinding()
    bringup = BringupService(
        control=control,
        runtime=state,
        power=container_power if container_power is not None else UnmanagedContainerPower(),
    )
    history = dialog_store if dialog_store is not None else MemoryDialogConversationStore()

    @asynccontextmanager
    async def app_lifespan(app: FastAPI):
        # Storage comes first and fails closed: if the store cannot open or the
        # demotion fails, startup fails and nothing below (a ROS gateway included)
        # ever runs. The hook only demotes; it never re-dispatches a command.
        demoted = await review_queue.startup()
        await rules.startup()
        if demoted:
            LOGGER.warning(
                "demoted %d accepted review item(s) to needs_reconfirm; nothing was resumed",
                demoted,
            )
        if lifespan is None:
            yield
            return
        async with lifespan(app):
            yield

    app = FastAPI(title="ROKEY P2", lifespan=app_lifespan)
    operator_only = [Depends(authenticator.dependency)]
    view_only = [Depends(view_authenticator.dependency)]

    @app.exception_handler(OperatorAuthError)
    async def auth_failed(request: Request, exc: OperatorAuthError) -> JSONResponse:
        del request
        return JSONResponse(
            {"ok": False, "message": exc.message, "auth": exc.kind},
            status_code=exc.status,
        )

    @app.get("/api/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/runtime", dependencies=view_only, response_model=RuntimeSnapshot)
    async def runtime() -> RuntimeSnapshot:
        return await state.snapshot()

    @app.get("/api/robot", dependencies=view_only, response_model=RobotSnapshot)
    async def robot() -> RobotSnapshot:
        return await control.snapshot()

    @app.post(
        "/api/robot/commands",
        dependencies=operator_only,
        response_model=RobotCommandResponse,
    )
    async def robot_command(command: RobotCommandRequest) -> RobotCommandResponse | JSONResponse:
        domain_command = command.to_domain()
        try:
            result = await control.execute(domain_command)
        except ControlError as exc:
            return JSONResponse(
                {"ok": False, "code": exc.code.value, "message": exc.detail},
                status_code=CONTROL_HTTP[exc.code],
            )
        return RobotCommandResponse(
            command_id=domain_command.command_id,
            message=result.message,
        )

    @app.post("/api/runtime/stop", dependencies=operator_only)
    async def stop_runtime() -> JSONResponse:
        outcome = await lifecycle.stop()
        return JSONResponse(
            {
                "ok": outcome.ok,
                "code": outcome.code,
                "message": outcome.message,
                "worker_stopped": outcome.worker_stopped,
                "task_id": outcome.task_id,
                "step": outcome.step,
            },
            status_code=LIFECYCLE_HTTP[outcome.code],
        )

    @app.get("/api/bringup", dependencies=view_only, response_model=BringupStatusResponse)
    async def bringup_status() -> BringupStatusResponse:
        observed = await bringup.snapshot()
        return BringupStatusResponse(
            running=observed.running,
            managed=observed.managed,
            container_running=observed.container_running,
            detail=observed.detail,
        )

    @app.post("/api/bringup", dependencies=operator_only, response_model=None)
    async def bringup_toggle(body: BringupRequest) -> BringupResponse | JSONResponse:
        try:
            result = await bringup.apply(BringupAction(body.action))
        except BringupError as exc:
            return JSONResponse(
                {"ok": False, "code": exc.code.value, "message": exc.detail},
                status_code=BRINGUP_HTTP[exc.code],
            )
        return BringupResponse(action=body.action, message=result.message)

    @app.get(
        "/api/review-queue",
        dependencies=operator_only,
        response_model=ReviewQueueResponse,
    )
    async def review_queue_pending() -> ReviewQueueResponse:
        return ReviewQueueResponse(items=await review_queue.pending())

    @app.post(
        "/api/review-queue",
        dependencies=operator_only,
        response_model=ReviewSubmitResponse,
    )
    async def review_queue_submit(body: ReviewSubmitRequest) -> ReviewSubmitResponse:
        item = await review_queue.submit(
            command=body.command.to_domain(),
            source=SUBMIT_SOURCE,
            summary=body.summary,
            reasons=body.reasons,
        )
        return ReviewSubmitResponse(item=item)

    @app.post(
        "/api/review-queue/{item_id}/decision",
        dependencies=operator_only,
        response_model=ReviewDecisionResponse,
    )
    async def review_queue_decide(
        item_id: Annotated[str, Path(min_length=1, max_length=128)],
        body: ReviewDecisionRequest,
    ) -> ReviewDecisionResponse | JSONResponse:
        try:
            item = await review_queue.decide(item_id, body.decision)
        except ReviewQueueError as exc:
            return JSONResponse(
                {"ok": False, "code": exc.code, "message": exc.detail},
                status_code=REVIEW_HTTP[exc.code],
            )
        except ControlError as exc:
            return JSONResponse(
                {"ok": False, "code": exc.code.value, "message": exc.detail},
                status_code=CONTROL_HTTP[exc.code],
            )
        return ReviewDecisionResponse(item=item)

    @app.get("/api/rules", dependencies=view_only, response_model=RulesResponse)
    async def rules_list() -> RulesResponse:
        return RulesResponse(rules=await rules.list())

    @app.post(
        "/api/stream-session",
        dependencies=operator_only,
        response_model=StreamSessionResponse,
    )
    async def stream_session(response: Response) -> StreamSessionResponse:
        session = stream_sessions.issue()
        response.set_cookie(
            key=COOKIE_NAME,
            value=session.value,
            max_age=session.max_age_seconds,
            path=COOKIE_PATH,
            secure=stream_sessions.secure,
            httponly=True,
            samesite="strict",
        )
        return StreamSessionResponse(
            cookie=COOKIE_NAME,
            expires_at=session.expires_at,
            max_age_seconds=session.max_age_seconds,
        )

    @app.post("/api/tasks/pick_and_place", dependencies=operator_only)
    async def pick_and_place_start(body: PickAndPlaceRequest) -> JSONResponse:
        # Wiring first: an unwired composition is 503 `pnp_unwired`, and that
        # answer must not be shadowed by anything about the worker.
        #
        # Then say which state we found instead of letting the planner speak for it.
        # A safe stop leaves the managed worker down on purpose, and a grasp
        # asked for afterwards came back "no feasible grasp candidate" - true of
        # the candidates, wrong about the cause, because nothing was looking
        # (09-09). This does not start the worker: reviving what the stop
        # stopped would make the stop mean nothing.
        if pnp.use_case is not None and not await lifecycle.perception_running():
            return JSONResponse(
                {
                    "ok": False,
                    "code": "perception_stopped",
                    "message": (
                        "the managed perception worker is stopped, so there is nothing "
                        "to grasp from; start it and try again"
                    ),
                },
                status_code=409,
            )
        if scan.inflight:
            return JSONResponse(
                {
                    "ok": False,
                    "code": "pnp_busy",
                    "message": "a 3D map scan is already in flight",
                },
                status_code=409,
            )
        status, payload = await start_operator_grasp(
            pnp,
            detection_id=body.detection_id,
            runtime=state,
            motion_profile=MotionProfile(body.motion_profile),
        )
        if status == 202:
            accepted = PickAndPlaceAccepted.model_validate(payload)
            return JSONResponse(accepted.model_dump(), status_code=202)
        return JSONResponse(payload, status_code=status)

    @app.post("/api/tasks/scan_3d_map", dependencies=operator_only)
    async def scan_3d_map_start(body: Scan3dMapRequest) -> JSONResponse:
        del body
        if scan.use_case is not None and not await lifecycle.perception_running():
            return JSONResponse(
                {
                    "ok": False,
                    "code": "perception_stopped",
                    "message": (
                        "the managed perception worker is stopped, so there is nothing "
                        "to map from; start it and try again"
                    ),
                },
                status_code=409,
            )
        if pnp.inflight:
            return JSONResponse(
                {
                    "ok": False,
                    "code": "scan_busy",
                    "message": "a pick and place request is already in flight",
                },
                status_code=409,
            )
        status, payload = await admit_scan_3d_map(scan, runtime=state)
        if status == 202:
            accepted = Scan3dMapAccepted.model_validate(payload)
            return JSONResponse(accepted.model_dump(), status_code=202)
        return JSONResponse(payload, status_code=status)

    @app.post("/api/dialog/turns", dependencies=operator_only)
    async def dialog_turn(body: DialogTurnRequest) -> JSONResponse:
        status, payload = await submit_dialog_turn(dlg, text=body.text)
        return JSONResponse(payload, status_code=status)

    @app.get("/api/dialog/conversations", dependencies=operator_only)
    async def dialog_conversations_get() -> JSONResponse:
        try:
            raw = await asyncio.to_thread(history.load)
            document = DialogConversationsDocument.model_validate(raw)
        except Exception as exc:
            return JSONResponse(
                {
                    "ok": False,
                    "code": "dialog_store_failed",
                    "message": str(exc)[:200],
                },
                status_code=503,
            )
        return JSONResponse(document.model_dump())

    @app.put("/api/dialog/conversations", dependencies=operator_only)
    async def dialog_conversations_put(body: DialogConversationsDocument) -> JSONResponse:
        try:
            await asyncio.to_thread(history.save, body.model_dump())
        except Exception as exc:
            return JSONResponse(
                {
                    "ok": False,
                    "code": "dialog_store_failed",
                    "message": str(exc)[:200],
                },
                status_code=503,
            )
        return JSONResponse(body.model_dump())

    @app.post(
        "/api/delivery/start",
        dependencies=operator_only,
    )
    async def delivery_start(request: DeliveryStartRequest) -> JSONResponse:
        status, body = await start_delivery(dlv, request=request, runtime=state)
        return JSONResponse(body, status_code=status)

    @app.get(
        "/api/delivery/status",
        dependencies=view_only,
        response_model=DeliveryStatusResponse,
    )
    async def delivery_status() -> DeliveryStatusResponse:
        return get_delivery_status(dlv)

    @app.websocket("/api/ws/telemetry")
    async def telemetry_stream(websocket: WebSocket) -> None:
        # Header first (curl, tests); a browser cannot send one, so it gets the
        # first-frame path after accept (#92). Either way `check` decides.
        try:
            view_authenticator.check(websocket.headers)
            authenticated = True
        except OperatorAuthError:
            authenticated = False
        await websocket.accept()
        if not authenticated and not await _first_frame_auth_passes(view_authenticator, websocket):
            await websocket.close(code=WS_POLICY_VIOLATION)
            return
        tasks = {
            asyncio.create_task(_push_telemetry(websocket, telemetry)),
            asyncio.create_task(_guard_client_frames(websocket)),
        }
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # Whichever side finished (or the handler itself was cancelled on
            # shutdown), never leave the other task running.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        for task in done:
            error = task.exception()
            if error is not None and not isinstance(error, WebSocketDisconnect):
                raise error

    return app


async def _push_telemetry(websocket: WebSocket, telemetry: TelemetryBroadcaster) -> None:
    async for message in telemetry.messages():
        await websocket.send_json(message.as_json())


async def _first_frame_auth_passes(
    view_authenticator: ViewAuthenticator, websocket: WebSocket
) -> bool:
    """Browsers cannot set headers on a WebSocket: the first frame carries the token."""

    try:
        frame: Any = await asyncio.wait_for(websocket.receive_json(), AUTH_FRAME_TIMEOUT_SECONDS)
    except (TimeoutError, ValueError, KeyError, RuntimeError, WebSocketDisconnect):
        return False
    if not isinstance(frame, dict) or frame.get("type") != "auth":
        return False
    if payload_carries_forbidden_bridge_ops(frame):
        return False
    candidates = ((VIEW_HEADER, frame.get("view_token")), (HEADER, frame.get("operator_token")))
    headers = {name: value for name, value in candidates if isinstance(value, str)}
    try:
        view_authenticator.check(headers)
    except OperatorAuthError:
        return False
    return True


async def _guard_client_frames(websocket: WebSocket) -> None:
    """After auth the client must not send rosbridge/WebRTC ops.

    Contract text says drop the frame. This handler closes 1008 so the frame
    is neither applied as telemetry nor turned into a robot command. Harmless
    JSON is ignored; disconnect ends the loop.
    """
    while True:
        message: dict[str, Any] = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        payload = websocket_json_payload(message)
        if payload_carries_forbidden_bridge_ops(payload):
            await websocket.close(code=WS_POLICY_VIOLATION)
            return
