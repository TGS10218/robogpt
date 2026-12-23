"""Domain contracts and deterministic decision policy."""

from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.models import (
    AssetRef,
    BoundingBox,
    Decision,
    DecisionDraft,
    DecisionStatus,
    Evidence,
    PipelineResult,
    TraceContext,
)
from rokey_p2.domain.policy import DecisionPolicy, VoiceIntentPolicy
from rokey_p2.domain.review import ReviewDecision, ReviewItem, ReviewStatus, Rule
from rokey_p2.domain.robot import (
    JogAxis,
    RobotCommand,
    RobotCommandKind,
    RobotLinkStatus,
    RobotMotionStatus,
    RobotSnapshot,
)
from rokey_p2.domain.voice import (
    AudioRef,
    IntentDraft,
    IntentSlot,
    VoiceIntent,
    VoicePipelineResult,
    VoiceTraceContext,
    VoiceTranscript,
)

__all__ = [
    "AssetRef",
    "AudioRef",
    "BoundingBox",
    "Decision",
    "DecisionDraft",
    "DecisionPolicy",
    "DecisionStatus",
    "Evidence",
    "IntentDraft",
    "IntentSlot",
    "PipelineError",
    "PipelineErrorCode",
    "PipelineResult",
    "JogAxis",
    "ReviewDecision",
    "ReviewItem",
    "ReviewStatus",
    "RobotCommand",
    "RobotCommandKind",
    "RobotLinkStatus",
    "RobotMotionStatus",
    "RobotSnapshot",
    "Rule",
    "TraceContext",
    "VoiceIntent",
    "VoiceIntentPolicy",
    "VoicePipelineResult",
    "VoiceTraceContext",
    "VoiceTranscript",
]
