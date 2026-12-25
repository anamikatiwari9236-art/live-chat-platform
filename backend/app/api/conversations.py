"""Conversations for staff. Every route checks inbox access in the service layer."""
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db
from app.core.errors import forbidden
from app.models import Conversation, InboxAgent, User
from app.schemas.staff import (
    ConversationDetail, ConversationOut, MessageOut, ReadIn, StaffMessageIn, StaffRef, Status, StatusIn,
    TransferIn,
)
from app.services import conversations as service
from app.services import messages
from app.services.access import can_access, inbox_filter
from app.services.assignment import process_queue
from app.services.reads import with_unread

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    user: CurrentUser,
    db: Db,
    view: Literal["mine", "unassigned", "all"] = "all",
    inbox_id: uuid.UUID | None = None,
    status: Status | None = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
):
    """Newest activity first. For the next page pass the last item's `last_activity_at` as `before`."""
    if inbox_id and not await can_access(db, user, inbox_id):
        raise forbidden("You do not have access to this inbox")
    query = select(Conversation).where(inbox_filter(user, Conversation.inbox_id))
    if view == "mine":
        query = query.where(Conversation.assignee_id == user.id)
    elif view == "unassigned":
        query = query.where(Conversation.assignee_id.is_(None))
    if inbox_id:
        query = query.where(Conversation.inbox_id == inbox_id)
    if status:
        query = query.where(Conversation.status == status)
    if before:
        query = query.where(Conversation.last_activity_at < before)
    query = query.order_by(Conversation.last_activity_at.desc()).limit(limit).options(
        joinedload(Conversation.inbox), joinedload(Conversation.assignee), with_unread(user)
    )
    return (await db.scalars(query)).all()


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: Db):
    return await messages.get_for_staff(db, user, conversation_id)


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def get_messages(conversation_id: uuid.UUID, user: CurrentUser, db: Db,
                       after: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0):
    """Up to 200 timeline rows with seq greater than `after`, in order."""
    await messages.get_for_staff(db, user, conversation_id)
    return await messages.list_messages(db, conversation_id, after, visitor_view=False)


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=201)
async def send_message(conversation_id: uuid.UUID, body: StaffMessageIn, user: CurrentUser, db: Db):
    """Reply to the visitor, or add an internal note. Safe to retry with the same client_id."""
    return await messages.send_as_staff(db, user, conversation_id, body.body, body.client_id, body.kind)


@router.get("/{conversation_id}/transfer-targets", response_model=list[StaffRef])
async def transfer_targets(conversation_id: uuid.UUID, user: CurrentUser, db: Db):
    """Active staff who can access this conversation's inbox."""
    conversation = await messages.get_for_staff(db, user, conversation_id)
    members = select(InboxAgent.user_id).where(InboxAgent.inbox_id == conversation.inbox_id)
    return (await db.scalars(
        select(User)
        .where(User.is_active, or_(User.role == "admin", User.all_inboxes, User.id.in_(members)))
        .order_by(User.name)
    )).all()


async def _changed(db: AsyncSession, user: User, conversation_id: uuid.UUID,
                   after_answer: BackgroundTasks) -> Conversation:
    """The conversation after a change. Its agent may have room again, so the queue is looked at
    after the answer."""
    after_answer.add_task(process_queue)
    conversation = await messages.get_for_staff(db, user, conversation_id)
    await db.commit()  # hands the connection back, so it is not held during that work
    return conversation


@router.post("/{conversation_id}/transfer", response_model=ConversationOut)
async def transfer(conversation_id: uuid.UUID, body: TransferIn, user: CurrentUser, db: Db,
                   after_answer: BackgroundTasks):
    """Assign or transfer to another staff member, or to yourself."""
    await service.transfer(db, user, conversation_id, body.target_id, body.note)
    return await _changed(db, user, conversation_id, after_answer)


@router.put("/{conversation_id}/status", response_model=ConversationOut)
async def set_status(conversation_id: uuid.UUID, body: StatusIn, user: CurrentUser, db: Db,
                     after_answer: BackgroundTasks):
    await service.set_status(db, user, conversation_id, body.status)
    return await _changed(db, user, conversation_id, after_answer)


@router.post("/{conversation_id}/read", status_code=204)
async def mark_read(conversation_id: uuid.UUID, user: CurrentUser, db: Db, body: ReadIn | None = None):
    """Mark as read for you only. Send the last `seq` you showed, so a message that arrives at the
    same moment stays unread. Without a body everything is marked as read."""
    await service.mark_read_by_staff(db, user, conversation_id, body.seq if body else None)
