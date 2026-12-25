"""Conversation lifecycle: start, transfer, change status, mark read."""
import uuid

from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import get_settings
from app.core.db import AutocommitSession
from app.core.errors import bad_request, conflict, not_found
from app.models import Conversation, Inbox, Transcript, User, Visitor
from app.realtime import events
from app.realtime.background import expire_presence
from app.services import reads
from app.services.access import can_access
from app.services.assignment import assignment_lock, process_queue
from app.services.messages import get_for_staff
from app.services.prechat import visitor_identity
from app.services.timeline import add_event, add_note
from app.services.transcripts import enqueue_transcript


async def _find(db: AsyncSession, *conditions) -> Conversation | None:
    return await db.scalar(
        select(Conversation)
        .where(*conditions)
        .options(joinedload(Conversation.inbox), joinedload(Conversation.assignee))
        .execution_options(populate_existing=True)
    )


async def start_conversation(db: AsyncSession, inbox: Inbox, visitor: Visitor,
                             answers: list[dict]) -> tuple[Conversation, bool]:
    """Save the conversation as waiting, and say whether it is new.

    Repeating the call returns the active conversation.
    """
    is_active = (Conversation.visitor_id == visitor.id, Conversation.status != "resolved")
    name, email = visitor_identity(answers)
    conversation = Conversation(
        id=uuid.uuid4(), inbox_id=inbox.id, visitor_id=visitor.id, status="open",
        prechat_answers=answers, visitor_name=name, visitor_email=email,
    )
    db.add(conversation)
    try:
        await db.commit()
    except IntegrityError:  # the unique index allows one active conversation: return that one
        await db.rollback()
        return await _find(db, *is_active), False
    return conversation, True


async def find_agent(conversation_id: uuid.UUID) -> None:
    """Assign a new conversation, or tell the team that it is waiting.

    Runs after the visitor has got their answer, which does not depend on it. If this process
    stops before that, the next regular look at the queue finds the conversation.
    """
    try:
        # On Vercel nothing runs while nobody is connected. Agents may have left without being noticed.
        await expire_presence()
    except RedisError:
        pass
    if conversation_id in await process_queue():
        return
    async with AutocommitSession() as db:
        still_waiting = await _find(db, Conversation.id == conversation_id, Conversation.assignee_id.is_(None))
    if still_waiting:  # otherwise another process has assigned and announced it
        await events.conversation_updated(still_waiting)


async def transfer(db: AsyncSession, user: User, conversation_id: uuid.UUID,
                   target_id: uuid.UUID, note: str) -> Conversation:
    """Give the conversation to another staff member. With no current owner it is an assignment."""
    async with assignment_lock(db):
        conversation = await get_for_staff(db, user, conversation_id, lock=True)
        if conversation.status == "resolved":
            raise conflict("Reopen the conversation before transferring it")
        target = await db.get(User, target_id, populate_existing=True)
        if target is None or not target.is_active:
            raise not_found("Staff member")
        if not await can_access(db, target, conversation.inbox_id):
            raise bad_request(f"{target.name} does not have access to this inbox")
        if conversation.assignee_id == target.id:
            raise bad_request(f"The conversation is already assigned to {target.name}")

        previous = conversation.assignee
        if previous:
            kind, text = "transferred", f"{user.name} transferred from {previous.name} to {target.name}"
        else:
            kind, text = "assigned", f"{user.name} assigned to {target.name}"
        conversation.assignee = target
        rows = [add_event(db, conversation, kind, text, user)]
        if note:
            rows.append(add_note(db, conversation, user, note))
    await events.conversation_updated(conversation, *rows)
    return conversation


async def set_status(db: AsyncSession, user: User, conversation_id: uuid.UUID,
                     status: str) -> Conversation:
    transcript = None
    async with assignment_lock(db):
        conversation = await get_for_staff(db, user, conversation_id, lock=True)
        if conversation.status == status:
            return conversation
        if status == "resolved":
            conversation.resolution_no += 1
            event = add_event(db, conversation, "resolved", f"{user.name} resolved the conversation", user)
            if conversation.visitor_email and get_settings().smtp_host:
                transcript = Transcript(
                    id=uuid.uuid4(), conversation_id=conversation.id, to_email=conversation.visitor_email,
                    resolution_no=conversation.resolution_no, up_to_seq=conversation.last_seq,
                )
                db.add(transcript)
        elif conversation.status == "resolved":
            await _check_can_reopen(db, conversation)
            event = add_event(db, conversation, "reopened", f"{user.name} reopened the conversation", user)
        else:
            event = add_event(db, conversation, status, f"{user.name} marked the conversation {status}", user)
        conversation.status = status
    await events.conversation_updated(conversation, event)
    await events.visitor_status(conversation)
    await process_queue()  # already here, because on Vercel the email below is sent before the answer
    if transcript:
        await enqueue_transcript(transcript.id)
    return conversation


async def _check_can_reopen(db: AsyncSession, conversation: Conversation) -> None:
    newer = await db.scalar(select(Conversation.id).where(
        Conversation.visitor_id == conversation.visitor_id, Conversation.status != "resolved"
    ))
    if newer:
        raise conflict("This visitor already has a newer active conversation")
    owner = conversation.assignee
    if owner and not (owner.is_active and await can_access(db, owner, conversation.inbox_id)):
        conversation.assignee = None  # goes back to the queue


async def mark_read_by_staff(db: AsyncSession, user: User, conversation_id: uuid.UUID,
                             seq: int | None) -> None:
    """Record that this person has read up to `seq`, or everything when it is not given."""
    conversation = await get_for_staff(db, user, conversation_id)
    seq = conversation.last_seq if seq is None else min(seq, conversation.last_seq)
    moved = await reads.move_position(db, user, conversation_id, seq)
    await db.commit()
    if moved:
        await events.conversation_read(conversation, user.id, seq)


async def mark_read_by_visitor(db: AsyncSession, conversation_id: uuid.UUID) -> None:
    """Only called for the conversation the visitor's socket was authorised for."""
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id, Conversation.unread_visitor > 0)
        .values(unread_visitor=0)
    )
    await db.commit()
