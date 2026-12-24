"""Request and response bodies for the public widget API."""
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.staff import Body, Out, PrechatFieldOut, Status


class WidgetConfigOut(BaseModel):
    enabled: bool
    name: str
    greeting: str
    theme_color: str
    prechat_enabled: bool
    max_message_length: int
    fields: list[PrechatFieldOut]


class SessionIn(Body):
    widget_key: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    page_url: Annotated[str, StringConstraints(max_length=1000)] = ""


class SessionOut(BaseModel):
    token: str
    visitor_id: uuid.UUID


class StartConversationIn(Body):
    """Answers keyed by form field id."""
    answers: dict[uuid.UUID, Annotated[str, StringConstraints(max_length=2000)]] = Field(
        default={}, max_length=30
    )


class VisitorConversationOut(Out):
    id: uuid.UUID
    status: Status


class VisitorMessageOut(Out):
    """What a visitor may see: no staff ids, notes or events."""
    id: uuid.UUID
    seq: int
    sender_type: Literal["visitor", "staff"]
    sender_name: str
    body: str
    created_at: datetime
