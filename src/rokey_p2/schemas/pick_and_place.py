"""HTTP transport for Pick & Place admission (ADR 0004 decision 3).

The operator click names a ``detection_id``. It does not carry a pose, a
label, or ``chosen_by`` — the route stamps OPERATOR so a client cannot
declare its own request approved. Domain ``PickTarget.label`` is the
automatic path, not this DTO.

Optional ``motion_profile`` selects SAFE_STEP vs CONTINUOUS_FLY_IN.
Omitted means ``safe``. Coordinates still do not ride this field.
"""

from typing import Literal

from pydantic import Field

from rokey_p2.domain.pick_and_place import MotionProfile
from rokey_p2.schemas.robot import TransportModel

MotionProfileWire = Literal["safe", "fly_in"]


class PickAndPlaceRequest(TransportModel):
    """Body of POST /api/tasks/pick_and_place.

    ``detection_id`` is required. ``motion_profile`` is optional and defaults
    to ``safe``. Extra fields (``label``, ``chosen_by``, coordinates) are
    forbidden.
    """

    detection_id: str = Field(min_length=1, max_length=128)
    motion_profile: MotionProfileWire = MotionProfile.SAFE.value


class PickAndPlaceAccepted(TransportModel):
    """Admission result. Progress is RuntimeSnapshot, not this body."""

    task_id: str = Field(min_length=1, max_length=128)
