"""Vision provider interface."""

from collections.abc import Sequence
from typing import Protocol

from rokey_p2.domain.models import AssetRef, Evidence, TraceContext


class VisionProvider(Protocol):
    async def analyze(
        self,
        asset: AssetRef,
        *,
        trace: TraceContext,
    ) -> Sequence[Evidence]: ...
