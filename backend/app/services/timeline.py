"""Append rows to a conversation timeline. The caller must hold the conversation row lock."""
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message, User


def _append(db: AsyncSession, conversation: Conversation, **values) -> Message:
    # last_seq is read under the row lock, so numbers are gapless and in commit order.
    conversation.last_seq += 1
    now = datetime.now(timezone.utc)
    message = Message(
        id=uuid.uuid4(), conversation_id=conversation.id, seq=conversation.last_seq,
        created_at=now, **values,
    )
    db.add(message)
    return message


def add_event(
    db: AsyncSession, conversation: Conversation, event_type: str, body: str, actor: User | None = None
) -> Message:
    """Record a staff-only system event."""
    return _append(
        db, conversation, kind="event", sender_type="system", event_type=event_type, body=body,
        sender_id=actor.id if actor else None, sender_name=actor.name if actor else "",
    )


def add_note(db: AsyncSession, conversation: Conversation, author: User, body: str,
             client_id: uuid.UUID | None = None) -> Message:
    return _append(
        db, conversation, kind="note", sender_type="staff", sender_id=author.id,
        sender_name=author.name, body=body, client_id=client_id,
    )


def add_message(db: AsyncSession, conversation: Conversation, body: str, client_id: uuid.UUID,
                author: User | None = None) -> Message:
    """Add a chat message. Without an author it comes from the visitor."""
    message = _append(
        db, conversation, kind="message", body=body, client_id=client_id,
        sender_type="staff" if author else "visitor",
        sender_id=author.id if author else None,
        sender_name=author.name if author else conversation.visitor_name,
    )
    conversation.last_message_preview = body[:120]
    conversation.last_activity_at = message.created_at
    if author:
        conversation.unread_visitor += 1
        conversation.unread_staff = 0
    else:
        conversation.unread_staff += 1
        conversation.unread_visitor = 0
    return message
