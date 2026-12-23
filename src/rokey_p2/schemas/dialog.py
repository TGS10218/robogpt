"""HTTP transport for POST /api/dialog/turns.

A 200 body is an intent observation, not a grasp. Extra keys (detection_id,
chosen_by, coordinates, audio) are forbidden on the request.
"""

from typing import Literal

from pydantic import Field

from rokey_p2.schemas.robot import TransportModel


class DialogTurnRequest(TransportModel):
    """Body of POST /api/dialog/turns. ``text`` only."""

    text: str = Field(min_length=1, max_length=2000)


class DialogIntentSlot(TransportModel):
    name: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=256)


class DialogTurnResponse(TransportModel):
    turn_id: str = Field(min_length=1, max_length=128)
    transcript_id: str = Field(min_length=1, max_length=128)
    text: str = Field(max_length=2000)
    intent_status: Literal["accepted", "needs_review"]
    action: str = Field(min_length=1, max_length=64)
    slots: list[DialogIntentSlot]
    reasons: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    review_item_id: str | None = Field(default=None, max_length=128)
    assistant_text: str = Field(default="", max_length=8000)


class DialogConversationLine(TransportModel):
    id: str = Field(min_length=1, max_length=128)
    role: Literal["operator", "assistant"]
    text: str = Field(max_length=8000)


class DialogConversationItem(TransportModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(max_length=200)
    updated_at: int = Field(ge=0)
    lines: list[DialogConversationLine]


class DialogConversationsDocument(TransportModel):
    conversations: list[DialogConversationItem] = Field(max_length=50)
