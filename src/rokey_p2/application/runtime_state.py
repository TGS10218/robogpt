"""Single owner for the observable runtime state."""

import asyncio
from enum import StrEnum

from pydantic import Field

from rokey_p2.domain.models import FrozenModel


class RuntimeStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


class RuntimeSnapshot(FrozenModel):
    status: RuntimeStatus = RuntimeStatus.IDLE
    task_id: str | None = Field(default=None, max_length=128)
    step: int | None = Field(default=None, ge=0)
    message: str = Field(default="ready", max_length=1_000)
    revision: int = Field(default=0, ge=0)


class RuntimeStateStore:
    """Serialize state transitions instead of sharing mutable module globals."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._snapshot = RuntimeSnapshot()

    async def snapshot(self) -> RuntimeSnapshot:
        async with self._lock:
            return self._snapshot

    async def mark_running(
        self,
        *,
        task_id: str,
        step: int | None = None,
        message: str = "running",
    ) -> RuntimeSnapshot:
        return await self._replace(
            status=RuntimeStatus.RUNNING,
            task_id=task_id,
            step=step,
            message=message,
        )

    async def mark_stopping(self, *, message: str = "stopping") -> RuntimeSnapshot:
        return await self._transition(RuntimeStatus.STOPPING, message)

    async def mark_idle(self, *, message: str = "stopped") -> RuntimeSnapshot:
        return await self._transition(RuntimeStatus.IDLE, message)

    async def mark_failed(self, *, message: str) -> RuntimeSnapshot:
        return await self._transition(RuntimeStatus.FAILED, message)

    async def _transition(
        self,
        status: RuntimeStatus,
        message: str,
    ) -> RuntimeSnapshot:
        async with self._lock:
            current = self._snapshot
            self._snapshot = RuntimeSnapshot(
                status=status,
                task_id=current.task_id,
                step=current.step,
                message=message,
                revision=current.revision + 1,
            )
            return self._snapshot

    async def _replace(
        self,
        *,
        status: RuntimeStatus,
        task_id: str | None,
        step: int | None,
        message: str,
    ) -> RuntimeSnapshot:
        async with self._lock:
            self._snapshot = RuntimeSnapshot(
                status=status,
                task_id=task_id,
                step=step,
                message=message,
                revision=self._snapshot.revision + 1,
            )
            return self._snapshot
