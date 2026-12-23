"""Voice-to-intent orchestration with explicit stage failures."""

from dataclasses import dataclass

from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.policy import VoiceIntentPolicy
from rokey_p2.domain.voice import AudioRef, VoicePipelineResult, VoiceTraceContext
from rokey_p2.ports.speech import IntentExtractor, SpeechToText


@dataclass(slots=True)
class VoiceCommandPipeline:
    stt: SpeechToText
    extractor: IntentExtractor
    policy: VoiceIntentPolicy

    async def run(self, audio: AudioRef, *, trace: VoiceTraceContext) -> VoicePipelineResult:
        try:
            transcript = await self.stt.transcribe(audio, trace=trace)
        except PipelineError:
            raise
        except Exception as exc:
            raise PipelineError(
                PipelineErrorCode.STT_UNAVAILABLE,
                "stt",
                type(exc).__name__,
            ) from exc

        try:
            draft = await self.extractor.extract(transcript, trace=trace)
        except PipelineError:
            raise
        except Exception as exc:
            raise PipelineError(
                PipelineErrorCode.INTENT_UNAVAILABLE,
                "intent",
                type(exc).__name__,
            ) from exc

        intent = self.policy.finalize(draft, transcript)
        return VoicePipelineResult(
            asset_id=audio.asset_id,
            transcript=transcript,
            intent=intent,
            trace=trace,
        )
