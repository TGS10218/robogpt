"""HTTP start of pick-and-place. `chosen_by` is a property of this route."""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from dataclasses import dataclass, field

from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding
from rokey_p2.application.detection_registry import (
    CODE_EXPIRED,
    CODE_UNKNOWN,
    DetectionLookupError,
    DetectionRegistry,
)
from rokey_p2.application.pick_and_place import PickAndPlaceUseCase
from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.domain.pick_and_place import (
    MotionProfile,
    PickAndPlaceConfig,
    PickTarget,
    TargetChooser,
)
from rokey_p2.ports.robot import CommandResult

LOGGER = logging.getLogger("rokey_p2.api.pick_and_place")

CODE_UNWIRED = "pnp_unwired"
CODE_BUSY = "pnp_busy"


@dataclass(slots=True)
class PickAndPlaceBinding:
    """Filled by `main_ros` after the ROS node exists. Fake composition leaves it empty."""

    use_case: PickAndPlaceUseCase | None = None
    registry: DetectionRegistry | None = None
    config: PickAndPlaceConfig | None = None
    refusal: str = "pick and place is not wired"
    inflight: bool = False
    tasks: set[asyncio.Task[None]] = field(default_factory=set)
    loop: asyncio.AbstractEventLoop | None = None
    """The loop the tasks run on. `PickAndPlaceTaskSupervisor.stop` is called from
    a worker thread and must schedule cancellation onto this loop."""


@dataclass(slots=True)
class PickAndPlaceTaskSupervisor:
    """`ProcessSupervisor` over the pick-and-place runs this server itself started.

    The safe-stop sequence (ADR 0002; P1 order estop → managed worker check →
    worker stop → idle) stops "the managed worker": the thing that would keep
    commanding motion after the emergency stop. In `main_ros` that is not a
    container.     It is the `PickAndPlaceUseCase` coroutine in `PickAndPlaceBinding.tasks`
    (and the 3D map scan task, when that binding is attached), running in this
    very process. The `vision` container only looks; it was the stop target
    until 09-10 and every 「런타임 중지」 took perception down with it
    (socket-proxy log: `POST /containers/vision/stop` at 14:31 and 15:21).

    Sync on purpose (ADR 0002 decision 2): `RuntimeLifecycle` calls it through
    `asyncio.to_thread`, so cancellation is handed to the loop with
    `call_soon_threadsafe` and awaited on a `threading.Event`. A run that does
    not unwind within `timeout_seconds` is reported as a failed stop, and the
    lifecycle then publishes `failed`, not `idle`.
    """

    binding: PickAndPlaceBinding
    scan: Scan3dMapBinding | None = None
    timeout_seconds: float = 10.0

    def is_managed_running(self, name: str) -> bool:
        # The runner is this process: if this method executes, the runner is up.
        # Whether a run is in flight is `stop`'s business, and "no run" is a
        # successful stop, not an unmanaged worker.
        del name
        return True

    def stop(self, name: str) -> CommandResult:
        tasks = [task for task in self.binding.tasks if not task.done()]
        if self.scan is not None:
            tasks.extend(task for task in self.scan.tasks if not task.done())
        if not tasks:
            return CommandResult(True, f"{name}: no pick and place run in flight")
        loop = self.binding.loop
        if (loop is None or loop.is_closed()) and self.scan is not None:
            loop = self.scan.loop
        if loop is None or loop.is_closed():
            return CommandResult(False, f"{name}: event loop unavailable; cannot cancel the run")
        done = threading.Event()

        def cancel_on_loop() -> None:
            for task in tasks:
                task.cancel()
            gathered = asyncio.gather(*tasks, return_exceptions=True)
            gathered.add_done_callback(lambda _future: done.set())

        loop.call_soon_threadsafe(cancel_on_loop)
        if not done.wait(self.timeout_seconds):
            return CommandResult(
                False,
                f"{name}: {len(tasks)} run(s) did not stop within {self.timeout_seconds:g}s",
            )
        return CommandResult(True, f"{name}: cancelled {len(tasks)} run(s)")


def http_status_for_lookup(error: DetectionLookupError) -> int:
    if error.code == CODE_EXPIRED:
        return 409
    if error.code == CODE_UNKNOWN:
        return 404
    return 404


async def start_operator_grasp(
    binding: PickAndPlaceBinding,
    *,
    detection_id: str,
    runtime: RuntimeStateStore,
    motion_profile: MotionProfile = MotionProfile.SAFE,
) -> tuple[int, dict[str, object]]:
    """Admit one operator click, or explain why not. Never takes `chosen_by` from the body."""

    if binding.use_case is None or binding.registry is None:
        return 503, {"ok": False, "code": CODE_UNWIRED, "message": binding.refusal}

    try:
        binding.registry.resolve(detection_id)
    except DetectionLookupError as error:
        return http_status_for_lookup(error), {
            "ok": False,
            "code": error.code,
            "message": error.detail,
        }

    return await admit_pick_and_place(
        binding,
        target=PickTarget(detection_id=detection_id, chosen_by=TargetChooser.OPERATOR),
        runtime=runtime,
        motion_profile=motion_profile,
    )


async def start_label_grasp(
    binding: PickAndPlaceBinding,
    *,
    label: str,
    runtime: RuntimeStateStore,
) -> tuple[int, dict[str, object]]:
    """Admit one operator-text pick by class label. No new HTTP path."""

    if binding.use_case is None:
        return 503, {"ok": False, "code": CODE_UNWIRED, "message": binding.refusal}
    stripped = label.strip()
    if not stripped:
        return 422, {"ok": False, "code": "empty_label", "message": "label is empty"}
    return await admit_pick_and_place(
        binding,
        target=PickTarget(label=stripped, chosen_by=TargetChooser.OPERATOR),
        runtime=runtime,
        motion_profile=MotionProfile.SAFE,
    )


async def admit_pick_and_place(
    binding: PickAndPlaceBinding,
    *,
    target: PickTarget,
    runtime: RuntimeStateStore,
    motion_profile: MotionProfile = MotionProfile.SAFE,
) -> tuple[int, dict[str, object]]:
    """Queue one use-case run. Caller has already authorised the target."""

    if binding.use_case is None:
        return 503, {"ok": False, "code": CODE_UNWIRED, "message": binding.refusal}

    snapshot = await runtime.snapshot()
    if snapshot.status is not RuntimeStatus.IDLE:
        return 409, {
            "ok": False,
            "code": CODE_BUSY,
            "message": "runtime is not idle",
        }
    if binding.inflight:
        return 409, {
            "ok": False,
            "code": CODE_BUSY,
            "message": "a pick and place request is already in flight",
        }

    binding.inflight = True
    binding.loop = asyncio.get_running_loop()
    request_id = uuid.uuid4().hex
    task_id = f"pick_and_place:{request_id}"
    use_case = binding.use_case

    async def run() -> None:
        try:
            await use_case.run(target, request_id=request_id, motion_profile=motion_profile)
        except Exception:
            LOGGER.exception("pick and place task %s crashed", task_id)
        finally:
            binding.inflight = False

    task = asyncio.create_task(run(), name=task_id)
    binding.tasks.add(task)
    task.add_done_callback(binding.tasks.discard)
    return 202, {"task_id": task_id}
