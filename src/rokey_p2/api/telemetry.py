"""Push loop behind WS /api/ws/telemetry: observed state only, monotonic revision.

Cadence matches ``shared/bridge-types.ts``: one ``TelemetryPayload`` every
``TELEMETRY_INTERVAL_SECONDS`` (2 Hz). DetectionArray at 30 Hz is cached and
sampled here — it is not forwarded topic-by-topic.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any

from pydantic import Field, model_serializer, model_validator

from rokey_p2.application.robot_control import RobotControlService
from rokey_p2.application.runtime_state import RuntimeSnapshot, RuntimeStateStore
from rokey_p2.domain.robot import RobotSnapshot
from rokey_p2.schemas.grasp import GraspObservationMessage, absent_grasp
from rokey_p2.schemas.robot import (
    DetectionArrayResponse,
    DetectionResponse,
    HeaderResponse,
    PointResponse,
    TransportModel,
)

TELEMETRY_INTERVAL_SECONDS = 0.5
TELEMETRY_HZ = 2

ObservedDetections = Callable[[], DetectionArrayResponse | None]
ObservedGrasp = Callable[[], GraspObservationMessage | None]


class TelemetryDetection(TransportModel):
    """WS view of one Detection. ``position`` is omitted when ``has_position`` is false."""

    detection_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0.0, le=1.0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)
    has_position: bool
    position: PointResponse | None = None

    @model_validator(mode="after")
    def require_position_when_flagged(self) -> TelemetryDetection:
        if self.has_position and self.position is None:
            raise ValueError("position is required when has_position is true")
        return self

    @model_serializer(mode="wrap")
    def omit_unobserved_position(self, serializer: Any) -> dict[str, Any]:
        payload = serializer(self)
        if self.has_position is False:
            payload.pop("position", None)
        return payload

    @classmethod
    def from_observed(cls, item: DetectionResponse) -> TelemetryDetection:
        return cls(
            detection_id=item.detection_id,
            label=item.label,
            confidence=item.confidence,
            x=item.x,
            y=item.y,
            width=item.width,
            height=item.height,
            has_position=item.has_position,
            position=item.position if item.has_position else None,
        )


class TelemetryDetections(TransportModel):
    """Latest cached DetectionArray, sampled at the telemetry cadence — not 30 Hz."""

    header: HeaderResponse
    source_model: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=128)
    detections: tuple[TelemetryDetection, ...] = ()

    @model_validator(mode="after")
    def validate_unique_detection_ids(self) -> TelemetryDetections:
        ids = [item.detection_id for item in self.detections]
        if len(set(ids)) != len(ids):
            raise ValueError("detection_id must be unique within a DetectionArray")
        return self

    @classmethod
    def from_observed(cls, array: DetectionArrayResponse) -> TelemetryDetections:
        return cls(
            header=array.header,
            source_model=array.source_model,
            model_version=array.model_version,
            detections=tuple(TelemetryDetection.from_observed(item) for item in array.detections),
        )


class TelemetryMessage(TransportModel):
    """One push. ``revision`` only ever grows, so clients drop anything that regresses.

    ``detections`` is null when nothing has been observed. An empty detections
    list with source_model set is a real array ("the model saw nothing"), not
    the same as no observation.

    ``grasp`` is always an object. Unwired and pre-PLAN are ``status=absent``,
    not a missing key. Do not dump with ``exclude_none``: that would drop
    ``grasp`` and other null fields the contract keeps.
    """

    revision: int = Field(ge=1)
    runtime: RuntimeSnapshot
    robot: RobotSnapshot
    detections: TelemetryDetections | None = None
    grasp: GraspObservationMessage | None = None

    def as_json(self) -> dict[str, Any]:
        """Named seam for the WS dump. Same as ``model_dump(mode="json")``.

        It does not apply extra policy such as ``exclude_none``; null runtime
        fields and the grasp object stay in the envelope because ``model_dump``
        keeps them.
        """
        return self.model_dump(mode="json")


class TelemetryBroadcaster:
    """Samples runtime, observed robot, and optional detections at a fixed cadence."""

    def __init__(
        self,
        *,
        state: RuntimeStateStore,
        control: RobotControlService,
        interval_seconds: float = TELEMETRY_INTERVAL_SECONDS,
        detections_getter: ObservedDetections | None = None,
        grasp_getter: ObservedGrasp | None = None,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        if detections_getter is not None and not callable(detections_getter):
            # `None` means "no detections source"; anything else must be the
            # callable this samples every tick. Without this check, handing the
            # *value* of a getter instead of the getter reads as a configured
            # source and reports `detections: null` forever, silently.
            raise TypeError("detections_getter must be callable")
        if grasp_getter is not None and not callable(grasp_getter):
            raise TypeError("grasp_getter must be callable")
        self._state = state
        self._control = control
        self._interval = interval_seconds
        self._detections_getter = detections_getter
        self._grasp_getter = grasp_getter
        self._revision = 0

    async def next_message(self) -> TelemetryMessage:
        runtime = await self._state.snapshot()
        robot = await self._control.snapshot()
        observed = self._detections_getter() if self._detections_getter is not None else None
        detections = TelemetryDetections.from_observed(observed) if observed is not None else None
        observed_grasp = self._grasp_getter() if self._grasp_getter is not None else None
        grasp = observed_grasp if observed_grasp is not None else absent_grasp()
        self._revision += 1
        return TelemetryMessage(
            revision=self._revision,
            runtime=runtime,
            robot=robot,
            detections=detections,
            grasp=grasp,
        )

    async def messages(self) -> AsyncIterator[TelemetryMessage]:
        while True:
            yield await self.next_message()
            await asyncio.sleep(self._interval)
