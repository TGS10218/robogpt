"""Port that starts the workcell 3D map scan. The task worker owns the motion."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Scan3dMapOutcome:
    """What the scan service established. ``object_count`` is None when the
    worker did not count clusters — the use case then counts observed
    ``geometry:object_*`` detections. It never invents N.
    """

    ok: bool
    message: str = ""
    object_count: int | None = None
    started: bool = True
    """False only when the request never reached a server, so **nothing moved.**

    A scan that was never started is a refusal, not an unknown state: the arm
    got no command, so the runtime must not latch `failed` and lock the next
    click (09-10 21:35 실기 — 「3D 맵핑 스캔」 한 번으로 클릭 실습이 잠겼다).
    Anything else — a worker that answered "no", a reply that never came —
    keeps the default True: the scan may have moved the arm and only the
    operator can say the cell is safe.
    """


class Scan3dMap(Protocol):
    """One scan run. Failure is not a completed map."""

    async def run(self) -> Scan3dMapOutcome: ...
