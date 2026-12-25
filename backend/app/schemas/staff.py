"""Request and response bodies for the staff API."""
import re
import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator,
)
from pydantic_core import PydanticCustomError

from app.core.config import get_settings

Role = Literal["admin", "agent"]
Availability = Literal["online", "busy", "offline"]
Status = Literal["open", "pending", "resolved"]
FieldType = Literal["text", "email", "phone", "dropdown", "textarea"]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
MessageBody = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=get_settings().max_message_length)
]


def normalise_origin(value: str) -> str:
    """Accept exactly scheme://host[:port], the form browsers send in the Origin header."""
    parts = urlsplit(value.strip().lower().rstrip("/"))
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("must look like https://example.com")
    if parts.path or parts.query or parts.fragment or parts.username or "*" in parts.netloc:
        raise ValueError("must contain only a scheme, host and optional port")
    default_port = {"http": 80, "https": 443}[parts.scheme]
    if parts.port and parts.port != default_port:
        return f"{parts.scheme}://{parts.hostname}:{parts.port}"
    return f"{parts.scheme}://{parts.hostname}"


def _http_url(value: str) -> str:
    if not re.match(r"^https?://[^\s/]+", value):
        raise ValueError("must start with http:// or https://")
    return value


def storable(value):
    """Refuse text that PostgreSQL cannot store: the NUL character and half an emoji."""
    if isinstance(value, dict):
        storable(list(value.values()))
    elif isinstance(value, list):
        for item in value:
            storable(item)
    elif isinstance(value, str) and re.search("[\x00\ud800-\udfff]", value):
        raise PydanticCustomError("not_storable", "contains a character that cannot be saved")
    return value


class Body(BaseModel):
    """Unknown fields are rejected, so extra keys such as "role" cannot slip through."""
    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def check_text(cls, value):
        return storable(value)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth and users ---

class LoginIn(Body):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ForgotPasswordIn(Body):
    email: Email


class ResetPasswordIn(Body):
    token: Annotated[str, StringConstraints(max_length=1000)]  # from the link in the email
    password: Password


class UserOut(Out):
    id: uuid.UUID
    email: str
    name: str
    role: Role
    is_active: bool
    all_inboxes: bool
    availability: Availability
    max_open_chats: int


class MeOut(UserOut):
    """The signed-in user, plus what the dashboard has to know about this installation."""
    max_message_length: int = Field(default_factory=lambda: get_settings().max_message_length)
    sends_transcripts: bool = Field(default_factory=lambda: bool(get_settings().smtp_host))


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: MeOut


class AvailabilityIn(Body):
    availability: Availability


class AgentCreate(Body):
    email: Email
    name: Name
    password: Password
    role: Role = "agent"
    all_inboxes: bool = False
    inbox_ids: list[uuid.UUID] = Field(default=[], max_length=500)
    max_open_chats: int = Field(default_factory=lambda: get_settings().default_max_open_chats, ge=1, le=10000)


class AgentUpdate(Body):
    """Only the fields that are sent are changed."""
    email: Email | None = None
    name: Name | None = None
    password: Password | None = None
    is_active: bool | None = None
    all_inboxes: bool | None = None
    inbox_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    max_open_chats: int | None = Field(default=None, ge=1, le=10000)


class AgentOut(UserOut):
    inbox_ids: list[uuid.UUID]


class StaffRef(Out):
    id: uuid.UUID
    name: str
    role: Role
    availability: Availability


# --- inboxes ---

class InboxIn(Body):
    name: Name
    website_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500), AfterValidator(_http_url)]
    allowed_origins: list[Annotated[str, AfterValidator(normalise_origin)]] = Field(min_length=1, max_length=50)
    greeting: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = "Hi! How can we help?"
    theme_color: Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")] = "#1f6feb"
    auto_assign: bool = True
    is_enabled: bool = True


class InboxRef(Out):
    id: uuid.UUID
    name: str


class InboxOut(Out):
    id: uuid.UUID
    name: str
    website_url: str
    allowed_origins: list[str]
    greeting: str
    theme_color: str
    auto_assign: bool
    is_enabled: bool
    widget_key: str
    prechat_enabled: bool
    snippet: str


class PrechatFieldIn(Body):
    # Sent for fields that already exist, so their id stays the same after an edit.
    id: uuid.UUID | None = None
    label: Name
    type: FieldType
    required: bool = False
    options: list[Name] = Field(default=[], max_length=50)

    @model_validator(mode="after")
    def check_options(self):
        if self.type == "dropdown" and not self.options:
            raise ValueError("a dropdown needs at least one option")
        if self.type != "dropdown":
            self.options = []
        return self


class PrechatFormIn(Body):
    """The whole form. Fields are stored in the order given."""
    enabled: bool
    fields: list[PrechatFieldIn] = Field(max_length=30)


class PrechatFieldOut(Out):
    id: uuid.UUID
    label: str
    type: FieldType
    required: bool
    options: list[str]


class PrechatFormOut(BaseModel):
    enabled: bool
    fields: list[PrechatFieldOut]


# --- conversations ---

class ConversationBase(Out):
    id: uuid.UUID
    inbox: InboxRef
    status: Status
    assignee: StaffRef | None
    visitor_name: str
    visitor_email: str | None
    last_message_preview: str
    last_activity_at: datetime
    last_seq: int
    created_at: datetime


class ConversationOut(ConversationBase):
    unread_staff: int  # visitor messages the person asking has not read


class VisitorOut(Out):
    id: uuid.UUID
    user_agent: str
    page_url: str
    ip: str
    created_at: datetime


class ConversationDetail(ConversationOut):
    prechat_answers: list[dict]
    visitor: VisitorOut


class MessageOut(Out):
    id: uuid.UUID
    conversation_id: uuid.UUID
    seq: int
    kind: Literal["message", "note", "event"]
    sender_type: Literal["visitor", "staff", "system"]
    sender_id: uuid.UUID | None
    sender_name: str
    event_type: str | None
    body: str
    created_at: datetime


class ReadIn(Body):
    seq: int = Field(ge=0, le=2**31 - 1)  # the last timeline row that was on the screen


class MessageIn(Body):
    client_id: uuid.UUID
    body: MessageBody


class StaffMessageIn(MessageIn):
    kind: Literal["message", "note"] = "message"


class TransferIn(Body):
    target_id: uuid.UUID
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class StatusIn(Body):
    status: Status


# --- canned replies ---

class CannedReplyIn(Body):
    title: Name
    body: MessageBody  # the same limits as a message, so it can always be sent


class CannedReplyOut(Out):
    id: uuid.UUID
    title: str
    body: str


# --- reports ---

class AgentReport(Out):
    id: uuid.UUID
    name: str
    chats: int  # assigned to this person now
    answered: int  # chats in which this person gave the first reply
    first_response_seconds: float | None  # the median of those, None if there are none


class ReportOut(Out):
    days: int
    chats: int
    resolved: int
    unassigned: int
    answered: int
    first_response_seconds: float | None
    agents: list[AgentReport]
