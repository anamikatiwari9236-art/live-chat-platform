"""Public API used by widget.js. Every route checks the Origin header against the inbox."""
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import AfterValidator
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import AutocommitDb, CurrentVisitor, check_origin, client_ip
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import forbidden, not_found
from app.core.security import create_visitor_token
from app.models import Conversation, Inbox, PrechatField, Visitor
from app.schemas.staff import MessageIn, PrechatFieldOut, storable
from app.schemas.widget import (
    SessionIn, SessionOut, StartConversationIn, VisitorConversationOut, VisitorMessageOut, WidgetConfigOut,
)
from app.services import messages
from app.services.conversations import find_agent, start_conversation
from app.services.prechat import PrechatError, validate_answers

router = APIRouter(prefix="/widget", tags=["widget"])


async def _inbox_by_key(db: AutocommitDb, request: Request, widget_key: str, *options) -> Inbox:
    inbox = await db.scalar(select(Inbox).where(Inbox.widget_key == widget_key).options(*options))
    if inbox is None:
        raise not_found("Widget")
    check_origin(request, inbox)
    return inbox


def _check_enabled(inbox: Inbox) -> None:
    if not inbox.is_enabled:
        raise forbidden("This chat is currently disabled")


@router.get("/config", response_model=WidgetConfigOut)
async def get_config(request: Request, db: AutocommitDb,
                     key: Annotated[str, Query(max_length=64), AfterValidator(storable)]):
    inbox = await _inbox_by_key(db, request, key, selectinload(Inbox.fields))
    fields = inbox.fields if inbox.prechat_enabled else []
    return WidgetConfigOut(
        enabled=inbox.is_enabled, name=inbox.name, greeting=inbox.greeting,
        theme_color=inbox.theme_color, prechat_enabled=inbox.prechat_enabled,
        max_message_length=get_settings().max_message_length,
        fields=[PrechatFieldOut.model_validate(f) for f in fields],
    )


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def create_session(body: SessionIn, request: Request, db: AutocommitDb):
    """Create an anonymous visitor and return their signed token."""
    ip = client_ip(request.headers, request.client)
    await ratelimit.enforce("session", ip, get_settings().sessions_per_minute_per_ip, 60)
    inbox = await _inbox_by_key(db, request, body.widget_key)
    _check_enabled(inbox)
    visitor = Visitor(
        id=uuid.uuid4(), inbox_id=inbox.id, ip=ip, page_url=body.page_url,
        user_agent=request.headers.get("user-agent", "")[:300],
    )
    db.add(visitor)
    await db.commit()
    return SessionOut(token=create_visitor_token(visitor.id, inbox.id), visitor_id=visitor.id)


@router.post("/conversations", response_model=VisitorConversationOut, status_code=201)
async def create_conversation(body: StartConversationIn, session: CurrentVisitor, db: AutocommitDb,
                              after_answer: BackgroundTasks):
    """Start a chat. If the visitor already has an active one, that one is returned."""
    _check_enabled(session.inbox)
    fields: list[PrechatField] = []
    if session.inbox.prechat_enabled:
        fields = list(await db.scalars(
            select(PrechatField).where(PrechatField.inbox_id == session.inbox.id).order_by(PrechatField.position)
        ))
    try:
        answers = validate_answers(fields, body.answers)
    except PrechatError as error:
        raise HTTPException(422, {"message": str(error), "fields": error.errors}) from None
    conversation, is_new = await start_conversation(db, session.inbox, session.visitor, answers)
    if is_new:
        after_answer.add_task(find_agent, conversation.id)
    return conversation


async def _own_conversation(db: AutocommitDb, session: CurrentVisitor, conversation_id: uuid.UUID) -> Conversation:
    """404 for someone else's conversation, so ids cannot be probed."""
    conversation = await db.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.visitor_id == session.visitor.id
    ))
    if conversation is None:
        raise not_found("Conversation")
    return conversation


@router.get("/conversations/{conversation_id}", response_model=VisitorConversationOut)
async def get_conversation(conversation_id: uuid.UUID, session: CurrentVisitor, db: AutocommitDb):
    return await _own_conversation(db, session, conversation_id)


@router.get("/conversations/{conversation_id}/messages", response_model=list[VisitorMessageOut])
async def get_messages(conversation_id: uuid.UUID, session: CurrentVisitor, db: AutocommitDb,
                       after: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0):
    await _own_conversation(db, session, conversation_id)
    return await messages.list_messages(db, conversation_id, after, visitor_view=True)


@router.post("/conversations/{conversation_id}/messages", response_model=VisitorMessageOut, status_code=201)
async def send_message(conversation_id: uuid.UUID, body: MessageIn, session: CurrentVisitor, db: AutocommitDb):
    """HTTP alternative to sending over the WebSocket, with the same limits."""
    limit = get_settings().messages_per_10s_per_visitor
    await ratelimit.enforce("message", str(session.visitor.id), limit, 10)
    return await messages.send_as_visitor(db, session.visitor.id, conversation_id, body.body, body.client_id)
