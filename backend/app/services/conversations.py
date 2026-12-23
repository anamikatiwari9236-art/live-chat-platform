"""Conversation lifecycle: start, transfer, change status, mark read."""
import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.errors import bad_request, conflict, not_found
from app.models import Conversation, Inbox, Transcript, User, Visitor
from app.realtime import events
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
                             answers: list[dict]) -> Conversation:
    """Save the conversation, then assign it. Repeating the call returns the active conversation."""
    is_active = (Conversation.visitor_id == visitor.id, Conversation.status != "resolved")
    if existing := await _find(db, *is_active):
        return existing
    name, email = visitor_identity(answers)
    conversation_id = uuid.uuid4()
    db.add(Conversation(
        id=conversation_id, inbox_id=inbox.id, visitor_id=visitor.id, status="open",
        prechat_answers=answers, visitor_name=name, visitor_email=email,
    ))
    try:
        await db.commit()
    except IntegrityError:  # a second click got there first: the unique index allows one
        await db.rollback()
        return await _find(db, *is_active)
    if inbox.auto_assign:
        await process_queue()
    conversation = await _find(db, Conversation.id == conversation_id)
    if conversation.assignee is None:  # otherwise the assignment has already announced it
        await events.conversation_updated(conversation)
    return conversation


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
    await events.conversation_updated(conversation)
    for row in rows:
        await events.message_created(conversation, row)
    await process_queue()  # the previous owner may have room again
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
            if conversation.visitor_email:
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
    await events.conversation_updated(conversation)
    await events.message_created(conversation, event)
    await events.visitor_status(conversation)
    if transcript:
        await enqueue_transcript(transcript.id)
    await process_queue()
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
