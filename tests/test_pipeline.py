import asyncio

import pytest

from rokey_p2.adapters.fake import FakeLLMProvider, FakeVisionProvider
from rokey_p2.application.pipeline import InspectionPipeline
from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.domain.models import (
    AssetRef,
    DecisionDraft,
    DecisionStatus,
    Evidence,
    TraceContext,
)
from rokey_p2.domain.policy import DecisionPolicy


def asset() -> AssetRef:
    return AssetRef(
        asset_id="sample-001",
        sha256="a" * 64,
        media_type="image",
        source_uri="file:///private/sample-001.png",
    )


def trace() -> TraceContext:
    return TraceContext(
        request_id="request-001",
        dataset_version="golden-001",
        preprocessing_version="pre-001",
        vision_model="fake-vision",
        vision_model_version="1",
        llm_model="fake-llm",
        llm_model_version="1",
        prompt_version="prompt-001",
    )


def evidence() -> Evidence:
    return Evidence(
        evidence_id="ev-001",
        kind="object",
        value="target",
        confidence=0.95,
        source_model="fake-vision",
        model_version="1",
    )


def run_pipeline(
    vision: FakeVisionProvider,
    llm: FakeLLMProvider,
    *,
    minimum_confidence: float = 0.75,
):
    pipeline = InspectionPipeline(
        vision=vision,
        llm=llm,
        policy=DecisionPolicy(minimum_confidence=minimum_confidence),
    )
    return asyncio.run(pipeline.run(asset(), trace=trace()))


def test_accepts_valid_grounded_draft() -> None:
    item = evidence()
    result = run_pipeline(
        FakeVisionProvider(evidence=(item,)),
        FakeLLMProvider(
            draft=DecisionDraft(
                summary="target detected",
                evidence_ids=(item.evidence_id,),
                confidence=0.9,
            )
        ),
    )

    assert result.decision.status is DecisionStatus.ACCEPTED
    assert result.evidence == (item,)


def test_empty_evidence_requires_review() -> None:
    result = run_pipeline(
        FakeVisionProvider(),
        FakeLLMProvider(draft=DecisionDraft(summary="nothing detected", confidence=0.99)),
    )

    assert result.decision.status is DecisionStatus.NEEDS_REVIEW
    assert "vision evidence is empty" in result.decision.reasons


def test_low_confidence_requires_review() -> None:
    item = evidence()
    result = run_pipeline(
        FakeVisionProvider(evidence=(item,)),
        FakeLLMProvider(
            draft=DecisionDraft(
                summary="uncertain target",
                evidence_ids=(item.evidence_id,),
                confidence=0.4,
            )
        ),
    )

    assert result.decision.status is DecisionStatus.NEEDS_REVIEW


def test_unknown_evidence_reference_fails_closed() -> None:
    with pytest.raises(PipelineError) as caught:
        run_pipeline(
            FakeVisionProvider(evidence=(evidence(),)),
            FakeLLMProvider(
                draft=DecisionDraft(
                    summary="unsupported",
                    evidence_ids=("missing",),
                    confidence=0.9,
                )
            ),
        )

    assert caught.value.code is PipelineErrorCode.INVALID_OUTPUT


def test_provider_failure_is_not_a_normal_decision() -> None:
    with pytest.raises(PipelineError) as caught:
        run_pipeline(
            FakeVisionProvider(error=TimeoutError("provider timeout")),
            FakeLLMProvider(draft=DecisionDraft(summary="unused", confidence=0.0)),
        )

    assert caught.value.code is PipelineErrorCode.VISION_UNAVAILABLE
    assert caught.value.stage == "vision"
