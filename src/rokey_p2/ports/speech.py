"""Speech-to-text and intent extraction provider interfaces."""

from typing import Protocol

from rokey_p2.domain.voice import AudioRef, IntentDraft, VoiceTraceContext, VoiceTranscript


class SpeechToText(Protocol):
    async def transcribe(
        self,
        audio: AudioRef,
        *,
        trace: VoiceTraceContext,
    ) -> VoiceTranscript: ...


class IntentExtractor(Protocol):
    async def extract(
        self,
        transcript: VoiceTranscript,
        *,
        trace: VoiceTraceContext,
    ) -> IntentDraft: ...


class ChatResponder(Protocol):
    """Plain-text reply for RoboGPT. Output is never a robot command."""

    async def reply(self, text: str, *, context: str = "") -> str: ...
