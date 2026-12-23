"""HTTP transport for POST /api/tasks/scan_3d_map."""

from pydantic import Field

from rokey_p2.schemas.robot import TransportModel


class Scan3dMapRequest(TransportModel):
    """Empty body. Extra keys (coordinates, detection_id) are forbidden."""


class Scan3dMapAccepted(TransportModel):
    """Admission result. Progress is RuntimeSnapshot, not this body."""

    task_id: str = Field(min_length=1, max_length=128)
