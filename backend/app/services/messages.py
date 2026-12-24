"""Send and read messages."""
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.errors import conflict, forbidden, not_found
from app.models import Conversation, Message, User
from app.realtime import events
from app.services import reads
from app.services.access import can_access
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


async def send_as_visitor(db: AsyncSession, visitor_id: uuid.UUID, conversation_id: uuid.UUID,
                          body: str, client_id: uuid.UUID) -> Message:
    """Store a visitor message, then announce it. A retry returns the row already stored.

    This is the busiest path in the system, so it takes two statements. The UPDATE checks
    ownership and status, locks the row and takes the next seq. If the INSERT then hits the unique
    client_id, the rollback also gives the seq back.
    """
    now = datetime.now(timezone.utc)
    is_own = (Conversation.id == conversation_id, Conversation.visitor_id == visitor_id)
    conversation = await db.scalar(
        update(Conversation)
        .where(*is_own, Conversation.status != "resolved")
        .values(last_seq=Conversation.last_seq + 1, unread_visitor=0,
                last_message_preview=body[:120], last_activity_at=now)
        .returning(Conversation)
        .execution_options(synchronize_session=False)
    )
    message = None
    if conversation:
        message = Message(
            id=uuid.uuid4(), conversation_id=conversation_id, seq=conversation.last_seq, kind="message",
            sender_type="visitor", sender_name=conversation.visitor_name, body=body,
            client_id=client_id, created_at=now,
        )
        db.add(message)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            message = None
        else:
            log.debug("Stored message %d of conversation %s", message.seq, conversation_id)
    if message is None:  # a retry, a conversation that has ended, or not theirs
        conversation = await db.scalar(select(Conversation).where(*is_own))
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
    conversation = await get_for_staff(db, user, conversation_id, lock=True)
    message = await _find_sent(db, conversation_id, "staff", client_id)
    new_replier_event = None
    if message is None:
        if kind == "note":
            message = add_note(db, conversation, user, body, client_id)
        else:
            if conversation.status == "resolved":
                raise conflict("Reopen the conversation before replying")
            expected = conversation.last_replier_id or conversation.assignee_id
            if expected and expected != user.id:
                new_replier_event = add_event(
                    db, conversation, "replier_changed", f"{user.name} started replying", user
                )
            conversation.last_replier_id = user.id
            message = add_reply(db, conversation, user, body, client_id)
            await reads.move_position(db, user, conversation.id, message.seq)
    await db.commit()
    log.debug("Stored message %d of conversation %s", message.seq, conversation_id)
    if new_replier_event:
        await events.message_created(conversation, new_replier_event)
    await events.message_created(conversation, message)
    return message


async def get_for_staff(db: AsyncSession, user: User, conversation_id: uuid.UUID,
                        lock: bool = False) -> Conversation:
    """Load a conversation, or raise 404 if it is missing and 403 if the user has no access."""
    query = (
        select(Conversation)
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
    conversation = await db.scalar(query)
    if conversation is None:
        raise not_found("Conversation")
    if not await can_access(db, user, conversation.inbox_id):
        raise forbidden("You do not have access to this inbox")
    return conversation


async def list_messages(db: AsyncSession, conversation_id: uuid.UUID, after: int,
                        visitor_view: bool) -> list[Message]:
    """One page in order. Callers check access first; visitors never get notes or events."""
    query = select(Message).where(Message.conversation_id == conversation_id, Message.seq > after)
    if visitor_view:
        query = query.where(Message.kind == "message")
    return list(await db.scalars(query.order_by(Message.seq).limit(PAGE_SIZE)))
