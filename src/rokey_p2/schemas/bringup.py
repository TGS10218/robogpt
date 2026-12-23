"""HTTP transport for GET/POST /api/bringup. Not a RobotCommandKind."""

from typing import Literal

from pydantic import Field

from rokey_p2.schemas.robot import TransportModel

BringupActionWire = Literal["on", "off"]


class BringupRequest(TransportModel):
    """Operator toggle. Extra keys (kind, pose, command_id) are 422."""

    action: BringupActionWire


class BringupResponse(TransportModel):
    ok: Literal[True] = True
    action: BringupActionWire
    message: str = Field(min_length=1, max_length=1_000)


class BringupStatusResponse(TransportModel):
    running: bool
    managed: bool
    container_running: bool | None
    detail: str = Field(max_length=1_000)
