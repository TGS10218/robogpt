"""Typed failures that keep provider errors distinct from normal decisions."""

from enum import StrEnum


class PipelineErrorCode(StrEnum):
    INPUT_UNAVAILABLE = "input_unavailable"
    VISION_UNAVAILABLE = "vision_unavailable"
    LLM_UNAVAILABLE = "llm_unavailable"
    STT_UNAVAILABLE = "stt_unavailable"
    INTENT_UNAVAILABLE = "intent_unavailable"
    INVALID_OUTPUT = "invalid_output"
    POLICY_REJECTED = "policy_rejected"


class PipelineError(RuntimeError):
    def __init__(self, code: PipelineErrorCode, stage: str, message: str) -> None:
        self.code = code
        self.stage = stage
        self.detail = message
        super().__init__(f"{stage}: {code.value}: {message}")
