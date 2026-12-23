"""HTTP handler and binding for object delivery scenario (Track D)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field

from rokey_p2.application.delivery import DeliveryUseCase
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.delivery import DeliveryState, DeliveryStatus
from rokey_p2.schemas.delivery import DeliveryStartRequest, DeliveryStatusResponse

LOGGER = logging.getLogger("rokey_p2.api.delivery")

CODE_UNWIRED = "delivery_unwired"
CODE_BUSY = "delivery_busy"


@dataclass(slots=True)
class DeliveryBinding:
    """Binding filled by main_ros or test harnesses."""

    use_case: DeliveryUseCase | None = None
    refusal: str = "delivery usecase is not wired"
    tasks: set[asyncio.Task[None]] = field(default_factory=set)


async def start_delivery(
    binding: DeliveryBinding,
    *,
    request: DeliveryStartRequest,
    runtime: RuntimeStateStore | None = None,
) -> tuple[int, dict[str, object]]:
    """Start an object delivery task."""
    use_case = binding.use_case
    if use_case is None:
        return 503, {"ok": False, "code": CODE_UNWIRED, "message": binding.refusal}

    # Check if a delivery task is already running
    if use_case.state.status == DeliveryStatus.RUNNING:
        return 409, {
            "ok": False,
            "code": CODE_BUSY,
            "message": "another delivery task is already in flight",
        }

    domain_req = request.to_domain()
    task_id = uuid.uuid4().hex

    if runtime is not None:
        await runtime.mark_running(task_id=f"delivery:{domain_req.target_item}")

    async def _run() -> None:
        try:
            await use_case.execute(domain_req)
        finally:
            if runtime is not None:
                await runtime.mark_idle()

    task = asyncio.create_task(_run(), name=f"delivery_{task_id}")
    binding.tasks.add(task)
    task.add_done_callback(binding.tasks.discard)

    LOGGER.info("Delivery task %s started for item '%s'", task_id, domain_req.target_item)
    return 202, {
        "ok": True,
        "task_id": task_id,
        "target_item": domain_req.target_item,
        "status": DeliveryStatus.RUNNING.value,
    }


def get_delivery_status(binding: DeliveryBinding) -> DeliveryStatusResponse:
    """Get current delivery status."""
    if binding.use_case is None:
        return DeliveryStatusResponse(
            status=DeliveryStatus.IDLE,
            step=DeliveryState().step,
            target_item="",
            error_message="delivery not wired",
        )
    return DeliveryStatusResponse.from_domain(binding.use_case.state)
