"""Vision-to-LLM orchestration with explicit stage failures."""

from dataclasses import dataclass

from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.models import AssetRef, PipelineResult, TraceContext
from rokey_p2.domain.policy import DecisionPolicy
from rokey_p2.ports.llm import LLMProvider
from rokey_p2.ports.vision import VisionProvider


@dataclass(slots=True)
class InspectionPipeline:
    vision: VisionProvider
    llm: LLMProvider
    policy: DecisionPolicy

    async def run(self, asset: AssetRef, *, trace: TraceContext) -> PipelineResult:
        try:
            evidence = tuple(await self.vision.analyze(asset, trace=trace))
        except PipelineError:
            raise
        except Exception as exc:
            raise PipelineError(
                PipelineErrorCode.VISION_UNAVAILABLE,
                "vision",
                type(exc).__name__,
            ) from exc

        evidence_ids = [item.evidence_id for item in evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise PipelineError(
                PipelineErrorCode.INVALID_OUTPUT,
                "vision",
                "duplicate evidence IDs",
            )

        try:
            draft = await self.llm.draft_decision(evidence, trace=trace)
        except PipelineError:
            raise
        except Exception as exc:
            raise PipelineError(
                PipelineErrorCode.LLM_UNAVAILABLE,
                "llm",
                type(exc).__name__,
            ) from exc

        decision = self.policy.finalize(draft, evidence)
        return PipelineResult(
            asset_id=asset.asset_id,
            evidence=evidence,
            decision=decision,
            trace=trace,
        )
