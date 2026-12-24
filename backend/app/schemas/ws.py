"""Frames a client may send over a WebSocket."""
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.schemas.staff import Body, MessageBody


class VisitorAuth(Body):
    type: Literal["auth"]
    token: str = Field(max_length=2000)
    conversation_id: uuid.UUID
    after: int = Field(default=0, ge=0, le=2**31 - 1)


class StaffAuth(Body):
    type: Literal["auth"]
    token: str = Field(max_length=2000)


class Ping(Body):
    type: Literal["ping"]


class SendMessage(Body):
    type: Literal["message.send"]
    client_id: uuid.UUID
    body: MessageBody


class _MessageId(BaseModel):
    type: Literal["message.send"]
    client_id: uuid.UUID


def message_id(text: str) -> str | None:
    """The client_id of a message that is not valid, so that its sender can stop repeating it."""
    try:
        return str(_MessageId.model_validate_json(text).client_id)
    except ValidationError:
        return None


class VisitorTyping(Body):
    type: Literal["typing"]
    is_typing: bool


class MarkRead(Body):
    type: Literal["read"]


class Sync(Body):
    type: Literal["sync"]
    after: int = Field(ge=0, le=2**31 - 1)


class Subscribe(Body):
    type: Literal["subscribe"]
    conversation_id: uuid.UUID


class Unsubscribe(Body):
    type: Literal["unsubscribe"]
    conversation_id: uuid.UUID


class StaffTyping(Body):
    type: Literal["typing"]
    conversation_id: uuid.UUID
    is_typing: bool


visitor_frame = TypeAdapter(
    Annotated[Ping | SendMessage | VisitorTyping | MarkRead | Sync, Field(discriminator="type")]
)
staff_frame = TypeAdapter(
    Annotated[Ping | Subscribe | Unsubscribe | StaffTyping, Field(discriminator="type")]
)
