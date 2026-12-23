"""Admit a 3D map scan, publish runtime progress, count observed clusters."""

from __future__ import annotations

import logging
from collections.abc import Callable

from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.ports.scan_3d_map import Scan3dMap
from rokey_p2.schemas.robot import DetectionArrayResponse

LOGGER = logging.getLogger("rokey_p2.scan_3d_map")

TASK_PREFIX = "scan_3d_map:"
SCANNING_MESSAGE = "scanning_3d_map"
GEOMETRY_LABEL_PREFIX = "geometry:object_"


def complete_message(object_count: int) -> str:
    return f"3D 맵핑 완료 ({object_count}개 오브제 발견)"


def mapped_object_count(array: DetectionArrayResponse | None) -> int:
    """Count class-agnostic mapped blobs only. YOLO labels are not N."""

    if array is None:
        return 0
    return sum(1 for item in array.detections if item.label.startswith(GEOMETRY_LABEL_PREFIX))


class Scan3dMapUseCase:
    """Trigger the scan port and park the runtime when it finishes or fails."""

    def __init__(
        self,
        *,
        scanner: Scan3dMap,
        runtime: RuntimeStateStore,
        detections: Callable[[], DetectionArrayResponse | None] | None = None,
    ) -> None:
        self._scanner = scanner
        self._store = runtime
        self._detections = detections

    async def run(self, *, request_id: str) -> None:
        task_id = f"{TASK_PREFIX}{request_id}"
        await self._store.mark_running(task_id=task_id, step=None, message=SCANNING_MESSAGE)
        try:
            outcome = await self._scanner.run()
        except Exception:
            LOGGER.exception("scan_3d_map %s crashed", task_id)
            await self._store.mark_failed(message="scan_3d_map failed")
            raise
        if not outcome.ok:
            detail = outcome.message.strip() or "scan_3d_map refused"
            if not outcome.started:
                # Nothing moved, so the cell is in the state the operator left
                # it in. Latching `failed` here costs a 「런타임 중지」 before the
                # next click and that is what happened on 09-10 21:35: one press
                # of 「3D 맵핑 스캔」 with no worker up locked the grasp practice.
                await self._store.mark_idle(message=detail)
                return
            await self._store.mark_failed(message=detail)
            return
        count = outcome.object_count
        if count is None:
            observed = self._detections() if self._detections is not None else None
            count = mapped_object_count(observed)
        await self._store.mark_idle(message=complete_message(count))
