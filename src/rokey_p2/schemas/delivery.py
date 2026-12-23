"""Schemas for delivery API requests and responses."""

from rokey_p2.domain.delivery import (
    DEFAULT_PULL_THRESHOLD_N,
    DEFAULT_STANDOFF_DISTANCE_M,
    DEFAULT_TILT_DEG,
    DeliveryRequest,
    DeliveryState,
    DeliveryStatus,
    DeliveryStep,
    PersonLocation,
)
from rokey_p2.domain.models import FrozenModel


class DeliveryStartRequest(FrozenModel):
    """Payload to initiate an object delivery task."""

    target_item: str
    standoff_m: float = DEFAULT_STANDOFF_DISTANCE_M
    tilt_deg: float = DEFAULT_TILT_DEG
    pull_threshold_n: float = DEFAULT_PULL_THRESHOLD_N

    def to_domain(self) -> DeliveryRequest:
        return DeliveryRequest(
            target_item=self.target_item,
            standoff_m=self.standoff_m,
            tilt_deg=self.tilt_deg,
            pull_threshold_n=self.pull_threshold_n,
        )


class DeliveryStatusResponse(FrozenModel):
    """Current state of the delivery task."""

    status: DeliveryStatus
    step: DeliveryStep
    target_item: str
    error_message: str = ""
    person_location: PersonLocation | None = None

    @classmethod
    def from_domain(cls, state: DeliveryState) -> "DeliveryStatusResponse":
        return cls(
            status=state.status,
            step=state.step,
            target_item=state.target_item,
            error_message=state.error_message,
            person_location=state.person_location,
        )
