"""HTTP start of a 3D workcell map scan. No coordinates on this route."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field

from rokey_p2.application.runtime_state import RuntimeStateStore, RuntimeStatus
from rokey_p2.application.scan_3d_map import Scan3dMapUseCase

LOGGER = logging.getLogger("rokey_p2.api.scan_3d_map")

CODE_UNWIRED = "scan_unwired"
CODE_BUSY = "scan_busy"


@dataclass(slots=True)
class Scan3dMapBinding:
    """Filled by `main_ros` after the ROS node exists. Fake composition leaves it empty."""

    use_case: Scan3dMapUseCase | None = None
    refusal: str = "3D map scan is not wired"
    inflight: bool = False
    tasks: set[asyncio.Task[None]] = field(default_factory=set)
    loop: asyncio.AbstractEventLoop | None = None


async def admit_scan_3d_map(
    binding: Scan3dMapBinding,
    *,
    runtime: RuntimeStateStore,
) -> tuple[int, dict[str, object]]:
    """Queue one scan. Progress rides RuntimeSnapshot, not the 202 body."""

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
            "message": "a 3D map scan is already in flight",
        }

    binding.inflight = True
    binding.loop = asyncio.get_running_loop()
    request_id = uuid.uuid4().hex
    task_id = f"scan_3d_map:{request_id}"
    use_case = binding.use_case

    async def run() -> None:
        try:
            await use_case.run(request_id=request_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("scan_3d_map task %s crashed", task_id)
        finally:
            binding.inflight = False

    task = asyncio.create_task(run(), name=task_id)
    binding.tasks.add(task)
    task.add_done_callback(binding.tasks.discard)
    return 202, {"task_id": task_id}
