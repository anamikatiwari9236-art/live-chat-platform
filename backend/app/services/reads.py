"""Unread counts for staff.

Every staff member has their own read position in every conversation. The unread count is never
stored: it is the number of visitor messages after that position, so it cannot drift.
"""
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import with_expression

from app.models import Conversation, ConversationRead, Message, User


def with_unread(user: User):
    """Query option that fills `Conversation.unread_staff` for this user."""
    position = (
        select(ConversationRead.read_seq)
        .where(ConversationRead.conversation_id == Conversation.id, ConversationRead.user_id == user.id)
        .correlate(Conversation)
        .scalar_subquery()
    )
    unread = (
        select(func.count())
        .where(
            Message.conversation_id == Conversation.id,
            Message.sender_type == "visitor",
            Message.seq > func.coalesce(position, 0),
        )
        .correlate(Conversation)
        .scalar_subquery()
    )
    return with_expression(Conversation.unread_staff, unread)


async def move_position(db: AsyncSession, user: User, conversation_id: uuid.UUID, seq: int) -> bool:
    """Move the read position forward, never back. Returns whether it moved. The caller commits."""
    new = insert(ConversationRead).values(conversation_id=conversation_id, user_id=user.id, read_seq=seq)
    moved = await db.scalar(
        new.on_conflict_do_update(
            index_elements=[ConversationRead.conversation_id, ConversationRead.user_id],
            set_={"read_seq": new.excluded.read_seq},
            where=ConversationRead.read_seq < new.excluded.read_seq,
        ).returning(ConversationRead.read_seq)
    )
    return moved is not None
