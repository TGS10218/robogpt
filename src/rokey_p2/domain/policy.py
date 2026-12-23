"""Deterministic policy gate for untrusted model output."""

from collections.abc import Sequence
from dataclasses import dataclass

from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.models import Decision, DecisionDraft, DecisionStatus, Evidence
from rokey_p2.domain.voice import IntentDraft, VoiceIntent, VoiceTranscript


@dataclass(frozen=True, slots=True)
class DecisionPolicy:
    minimum_confidence: float = 0.75

    def __post_init__(self) -> None:
        if not 0.0 <= self.minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence must be between 0 and 1")

    def finalize(self, draft: DecisionDraft, evidence: Sequence[Evidence]) -> Decision:
        known_ids = {item.evidence_id for item in evidence}
        referenced_ids = set(draft.evidence_ids)
        unknown_ids = sorted(referenced_ids - known_ids)
        if unknown_ids:
            raise PipelineError(
                PipelineErrorCode.INVALID_OUTPUT,
                "policy",
                f"draft referenced unknown evidence IDs: {', '.join(unknown_ids)}",
            )

        reasons = list(draft.reasons)
        if not evidence:
            reasons.append("vision evidence is empty")
            status = DecisionStatus.NEEDS_REVIEW
        elif draft.confidence < self.minimum_confidence:
            reasons.append(
                f"confidence {draft.confidence:.3f} is below {self.minimum_confidence:.3f}"
            )
            status = DecisionStatus.NEEDS_REVIEW
        else:
            status = DecisionStatus.ACCEPTED

        return Decision(
            status=status,
            summary=draft.summary,
            evidence_ids=draft.evidence_ids,
            confidence=draft.confidence,
            reasons=tuple(reasons),
        )


@dataclass(frozen=True, slots=True)
class VoiceIntentPolicy:
    """Auto-accept only allowlisted actions grounded in the actual transcript.

    The allowlist stays empty until the team fixes the project task, so every
    extracted intent routes to human review by default.
    """

    allowed_actions: frozenset[str] = frozenset()
    minimum_confidence: float = 0.75

    def __post_init__(self) -> None:
        if not 0.0 <= self.minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence must be between 0 and 1")

    def finalize(self, draft: IntentDraft, transcript: VoiceTranscript) -> VoiceIntent:
        if draft.transcript_id != transcript.transcript_id:
            raise PipelineError(
                PipelineErrorCode.INVALID_OUTPUT,
                "intent_policy",
                "draft referenced a transcript that was not produced by this run",
            )

        reasons = list(draft.reasons)
        if not transcript.text.strip():
            reasons.append("transcript is empty")
            status = DecisionStatus.NEEDS_REVIEW
        elif draft.action not in self.allowed_actions:
            reasons.append(f"action '{draft.action}' is not in the allowlist")
            status = DecisionStatus.NEEDS_REVIEW
        elif draft.confidence < self.minimum_confidence:
            reasons.append(
                f"confidence {draft.confidence:.3f} is below {self.minimum_confidence:.3f}"
            )
            status = DecisionStatus.NEEDS_REVIEW
        else:
            status = DecisionStatus.ACCEPTED

        return VoiceIntent(
            status=status,
            action=draft.action,
            slots=draft.slots,
            transcript_id=draft.transcript_id,
            confidence=draft.confidence,
            reasons=tuple(reasons),
        )
