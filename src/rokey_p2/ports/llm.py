"""LLM provider interface."""

from collections.abc import Sequence
from typing import Protocol

from rokey_p2.domain.models import DecisionDraft, Evidence, TraceContext


class LLMProvider(Protocol):
    async def draft_decision(
        self,
        evidence: Sequence[Evidence],
        *,
        trace: TraceContext,
    ) -> DecisionDraft: ...
