"""Pydantic v2 schemas mirroring the ROS2 and HTTP robot-control contracts."""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rokey_p2.domain.models import FrozenModel
from rokey_p2.domain.robot import JogAxis, RobotCommand, RobotCommandKind


class TransportModel(BaseModel):
    """Strict transport value object; unknown keys and non-finite floats fail closed."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class TimeResponse(TransportModel):
    sec: int = Field(ge=0)
    nanosec: int = Field(ge=0, le=999_999_999)

    @classmethod
    def from_ros(cls, message: Any) -> "TimeResponse":
        return cls(sec=message.sec, nanosec=message.nanosec)


class HeaderResponse(TransportModel):
    stamp: TimeResponse
    frame_id: str = Field(max_length=256)

    @classmethod
    def from_ros(cls, message: Any) -> "HeaderResponse":
        return cls(stamp=TimeResponse.from_ros(message.stamp), frame_id=message.frame_id)


class PointResponse(TransportModel):
    x: float
    y: float
    z: float

    @classmethod
    def from_ros(cls, message: Any) -> "PointResponse":
        return cls(x=message.x, y=message.y, z=message.z)


class DetectionResponse(TransportModel):
    """One-to-one mapping of rokey_p2_interfaces/msg/Detection."""

    detection_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0.0, le=1.0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)
    has_position: bool
    position: PointResponse

    @classmethod
    def from_ros(cls, message: Any) -> "DetectionResponse":
        return cls(
            detection_id=message.detection_id,
            label=message.label,
            confidence=message.confidence,
            x=message.x,
            y=message.y,
            width=message.width,
            height=message.height,
            has_position=message.has_position,
            position=PointResponse.from_ros(message.position),
        )


class DetectionArrayResponse(TransportModel):
    """One-to-one mapping of rokey_p2_interfaces/msg/DetectionArray."""

    header: HeaderResponse
    source_model: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=128)
    detections: tuple[DetectionResponse, ...] = ()

    @model_validator(mode="after")
    def validate_unique_detection_ids(self) -> "DetectionArrayResponse":
        ids = [item.detection_id for item in self.detections]
        if len(set(ids)) != len(ids):
            raise ValueError("detection_id must be unique within a DetectionArray")
        return self

    @classmethod
    def from_ros(cls, message: Any) -> "DetectionArrayResponse":
        return cls(
            header=HeaderResponse.from_ros(message.header),
            source_model=message.source_model,
            model_version=message.model_version,
            detections=tuple(DetectionResponse.from_ros(item) for item in message.detections),
        )


class VoiceIntentStatus(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"


class VoiceIntentResponse(TransportModel):
    """One-to-one mapping of rokey_p2_interfaces/msg/VoiceIntent."""

    header: HeaderResponse
    transcript_id: str = Field(min_length=1, max_length=128)
    transcript: str = Field(max_length=2_000)
    action: str = Field(min_length=1, max_length=64)
    slot_names: tuple[str, ...] = ()
    slot_values: tuple[str, ...] = ()
    confidence: float = Field(ge=0.0, le=1.0)
    status: VoiceIntentStatus

    @model_validator(mode="after")
    def validate_slots(self) -> "VoiceIntentResponse":
        if len(self.slot_names) != len(self.slot_values):
            raise ValueError("slot_names and slot_values must have the same length")
        return self

    @classmethod
    def from_ros(cls, message: Any) -> "VoiceIntentResponse":
        return cls(
            header=HeaderResponse.from_ros(message.header),
            transcript_id=message.transcript_id,
            transcript=message.transcript,
            action=message.action,
            slot_names=tuple(message.slot_names),
            slot_values=tuple(message.slot_values),
            confidence=message.confidence,
            status=message.status,
        )


class RobotCommandRequest(FrozenModel):
    """Strict HTTP request mapped to the provider-neutral RobotCommand.

    Field names match rokey_p2_interfaces/msg/RobotCommand (command_id, kind,
    axis, distance, speed_ratio). The ROS message uses empty axis / 0.0
    distance instead of JSON parameter blobs.
    """

    command_id: str = Field(min_length=1, max_length=128)
    kind: RobotCommandKind
    axis: JogAxis | None = None
    distance: float | None = Field(default=None, ge=-10.0, le=10.0)
    speed_ratio: float = Field(default=0.2, ge=0.05, le=0.5)

    @model_validator(mode="after")
    def validate_shape(self) -> "RobotCommandRequest":
        RobotCommand.model_validate(self.model_dump())
        return self

    def to_domain(self) -> RobotCommand:
        return RobotCommand.model_validate(self.model_dump())


class RobotCommandResponse(TransportModel):
    ok: Literal[True] = True
    command_id: str = Field(min_length=1, max_length=128)
    message: str = Field(max_length=1_000)
