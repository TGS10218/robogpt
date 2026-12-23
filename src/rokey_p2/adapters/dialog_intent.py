"""Keyword first, optional tool-draft extractor second.

OpenAI (or a test double) may propose an action only when the keyword path
returned ``unknown``. The proposal is still an ``IntentDraft``; policy decides.
Tool HTTP failures keep the keyword draft so a greeting does not become 503.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from rokey_p2.domain.voice import IntentDraft, VoiceTraceContext, VoiceTranscript
from rokey_p2.ports.speech import IntentExtractor

LOGGER = logging.getLogger("rokey_p2.adapters.dialog_intent")


@dataclass(frozen=True, slots=True)
class KeywordThenToolsExtractor:
    keyword: IntentExtractor
    tools: IntentExtractor | None = None

    async def extract(
        self, transcript: VoiceTranscript, *, trace: VoiceTraceContext
    ) -> IntentDraft:
        draft = await self.keyword.extract(transcript, trace=trace)
        if self.tools is None or draft.action != "unknown":
            return draft
        try:
            return await self.tools.extract(transcript, trace=trace)
        except Exception:
            LOGGER.info("tool intent extractor failed; keeping keyword unknown")
            return draft
