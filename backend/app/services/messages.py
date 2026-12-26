"""Send and read messages."""
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.errors import conflict, forbidden, not_found
from app.models import Conversation, Message, User
from app.realtime import events
from app.services import reads
from app.services.access import inbox_filter
from app.services.timeline import add_event, add_note, add_reply

log = logging.getLogger(__name__)
PAGE_SIZE = 200


async def _find_sent(db: AsyncSession, conversation_id: uuid.UUID, sender_type: str,
                     client_id: uuid.UUID) -> Message | None:
    return await db.scalar(select(Message).where(
        Message.conversation_id == conversation_id,
        Message.sender_type == sender_type,
        Message.client_id == client_id,
    ))


# The busiest statement in the system. The UPDATE checks ownership and status, locks the row and
# takes the next seq; the INSERT uses that seq. PostgreSQL runs both or neither, so if the INSERT
# hits the unique client_id, the seq is given back too. The values are bound parameters.
_STORE_VISITOR_MESSAGE = text("""
    WITH conversation AS (
        UPDATE conversations
           SET last_seq = last_seq + 1, unread_visitor = 0, last_message_preview = :preview,
               last_activity_at = :now, updated_at = :now
         WHERE id = :conversation_id AND visitor_id = :visitor_id AND status <> 'resolved'
        RETURNING id, inbox_id, assignee_id, visitor_name, last_seq
    ), message AS (
        INSERT INTO messages (id, conversation_id, seq, kind, sender_type, sender_name, body,
                              client_id, created_at)
        SELECT :message_id, id, last_seq, 'message', 'visitor', visitor_name, :body, :client_id, :now
          FROM conversation
    )
    SELECT * FROM conversation
""")


async def send_as_visitor(db: AsyncSession, visitor_id: uuid.UUID, conversation_id: uuid.UUID,
                          body: str, client_id: uuid.UUID) -> Message:
    """Store a visitor message, then announce it. A retry returns the row already stored."""
    message = Message(
        id=uuid.uuid4(), conversation_id=conversation_id, kind="message", sender_type="visitor",
        body=body, client_id=client_id, created_at=datetime.now(timezone.utc),
    )
    try:
        conversation = (await db.execute(_STORE_VISITOR_MESSAGE, {
            "message_id": message.id, "conversation_id": conversation_id, "visitor_id": visitor_id,
            "body": body, "preview": body[:120], "client_id": client_id, "now": message.created_at,
        })).one_or_none()
        await db.commit()
    except IntegrityError:
        await db.rollback()
        conversation = None
    if conversation:
        message.seq, message.sender_name = conversation.last_seq, conversation.visitor_name
        log.debug("Stored message %d of conversation %s", message.seq, conversation_id)
    else:  # a retry, a conversation that has ended, or not theirs
        conversation = await db.scalar(select(Conversation).where(
            Conversation.id == conversation_id, Conversation.visitor_id == visitor_id
        ))
        if conversation is None:
            raise not_found("Conversation")
        message = await _find_sent(db, conversation_id, "visitor", client_id)
        if message is None:
            raise conflict("This conversation has ended")
        log.debug("Message %d of conversation %s was sent again, not stored twice", message.seq, conversation_id)
    # Also announced on a retry: the first attempt may have died between commit and publish.
    await events.message_created(conversation, message)
    return message


async def send_as_staff(db: AsyncSession, user: User, conversation_id: uuid.UUID, body: str,
                        client_id: uuid.UUID, kind: str) -> Message:
    """Store a reply or an internal note, then announce it. A retry returns the row already stored.

    Everybody with access to the inbox may reply. When another person takes over, the timeline says so.
    """
    conversation = await get_for_staff(db, user, conversation_id, lock=True)
    message = await _find_sent(db, conversation_id, "staff", client_id)
    new_rows = []
    if message is None:
        if kind == "note":
            message = add_note(db, conversation, user, body, client_id)
        else:
            if conversation.status == "resolved":
                raise conflict("Reopen the conversation before replying")
            expected = conversation.last_replier_id or conversation.assignee_id
            if expected and expected != user.id:
                new_rows.append(add_event(
                    db, conversation, "replier_changed", f"{user.name} started replying", user
                ))
            conversation.last_replier_id = user.id
            message = add_reply(db, conversation, user, body, client_id)
            await reads.move_position(db, user, conversation.id, message.seq)
    await db.commit()
    log.debug("Stored message %d of conversation %s", message.seq, conversation_id)
    await events.message_created(conversation, *new_rows, message)
    return message


async def get_for_staff(db: AsyncSession, user: User, conversation_id: uuid.UUID,
                        lock: bool = False) -> Conversation:
    """Load a conversation, or raise 404 if it is missing and 403 if the user has no access."""
    query = (
        select(Conversation, inbox_filter(user, Conversation.inbox_id))
        .where(Conversation.id == conversation_id)
        .options(
            joinedload(Conversation.inbox),
            joinedload(Conversation.assignee),
            joinedload(Conversation.visitor),
            reads.with_unread(user),
        )
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update(of=Conversation)
    found = (await db.execute(query)).one_or_none()
    if found is None:
        raise not_found("Conversation")
    conversation, has_access = found
    if not has_access:
        raise forbidden("You do not have access to this inbox")
    return conversation


async def list_messages(db: AsyncSession, conversation_id: uuid.UUID, after: int,
                        visitor_view: bool) -> list[Message]:
    """One page in order. Callers check access first; visitors never get notes or events."""
    query = select(Message).where(Message.conversation_id == conversation_id, Message.seq > after)
    if visitor_view:
        query = query.where(Message.kind == "message")
    return list(await db.scalars(query.order_by(Message.seq).limit(PAGE_SIZE)))
