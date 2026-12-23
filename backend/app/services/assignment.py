"""Round-robin assignment and the waiting queue.

Rule: any transaction that changes who owns a conversation runs inside assignment_lock(), which
is taken before any row is locked. One order everywhere means no double assignment and no deadlock.
"""
import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models import Conversation, Inbox, InboxAgent, Message, User
from app.models.user import assignment_seq
from app.realtime import events
from app.services.timeline import add_event

ASSIGNMENT_LOCK = 72_01
# Small, so that new chats get their turn while a long queue is being worked off.
QUEUE_BATCH = 10

_local_turn = asyncio.Lock()


@asynccontextmanager
async def assignment_lock(db: AsyncSession) -> AsyncIterator[None]:
    """Run the block as one transaction while no other assignment happens on any instance.

    The PostgreSQL lock works across instances. Callers on this instance first line up in memory,
    so only one of them holds a database connection while waiting; otherwise a burst of new chats
    would use up the connection pool and stall every other request.
    """
    await db.commit()  # only reads so far: hand the connection back while we wait
    async with _local_turn:
        await db.execute(select(func.pg_advisory_xact_lock(ASSIGNMENT_LOCK)))
        try:
            yield
        except BaseException:
            await db.rollback()
            raise
        await db.commit()


async def take_next_agent(db: AsyncSession, inbox_id: uuid.UUID) -> User | None:
    """Pick the eligible agent who was assigned a chat longest ago and move them to the back.

    One statement, to keep the time under the assignment lock short.
    """
    open_chats = (
        select(func.count())
        .where(Conversation.assignee_id == User.id, Conversation.status == "open")
        .correlate(User)
        .scalar_subquery()
    )
    has_access = or_(
        User.all_inboxes,
        exists().where(InboxAgent.user_id == User.id, InboxAgent.inbox_id == inbox_id),
    )
    longest_waiting = (
        select(User.id)
        .where(
            User.role == "agent",
            User.is_active,
            User.availability == "online",
            has_access,
            open_chats < User.max_open_chats,
        )
        .order_by(User.last_assigned_no, User.created_at, User.id)
        .limit(1)
        .scalar_subquery()
    )
    return await db.scalar(
        update(User)
        .where(User.id == longest_waiting)
        .values(last_assigned_no=assignment_seq.next_value())
        .returning(User)
        .execution_options(synchronize_session=False, populate_existing=True)
    )


async def assign_next(db: AsyncSession, conversation: Conversation) -> Message | None:
    """Assign to the next agent, or leave the conversation queued. Needs the assignment lock."""
    agent = await take_next_agent(db, conversation.inbox_id)
    if agent is None:
        return None
    conversation.assignee = agent
    return add_event(db, conversation, "assigned", f"Assigned to {agent.name} automatically")


def _is_waiting():
    return (Conversation.status == "open", Conversation.assignee_id.is_(None), Inbox.auto_assign)


async def _assign_batch(db: AsyncSession) -> list[tuple[Conversation, Message]]:
    assigned: list[tuple[Conversation, Message]] = []
    inboxes_without_agents: set[uuid.UUID] = set()
    while len(assigned) < QUEUE_BATCH:
        conversation = await db.scalar(
            select(Conversation)
            .join(Inbox)
            .where(
                *_is_waiting(),
                Conversation.inbox_id.not_in(inboxes_without_agents),
            )
            .order_by(Conversation.created_at)
            .limit(1)
            .options(joinedload(Conversation.inbox))
            .with_for_update(of=Conversation)
        )
        if conversation is None:
            break
        conversation.assignee = None  # known from the query; avoids a lazy load
        event = await assign_next(db, conversation)
        if event is None:
            inboxes_without_agents.add(conversation.inbox_id)
        else:
            await db.flush()
            assigned.append((conversation, event))
    return assigned


async def process_queue() -> None:
    """Assign waiting conversations, oldest first, until no eligible agent is left.

    Called after anything that may free capacity, and by a periodic sweep as a safety net.
    """
    async with SessionLocal() as db:
        while True:
            # Usually nobody is waiting, and then there is no need to queue for the lock.
            if not await db.scalar(select(exists(select(Conversation.id).join(Inbox).where(*_is_waiting())))):
                return
            async with assignment_lock(db):
                assigned = await _assign_batch(db)
            for conversation, event in assigned:
                await events.conversation_updated(conversation)
                await events.message_created(conversation, event)
            if len(assigned) < QUEUE_BATCH:
                return


async def release_conversations(
    db: AsyncSession, user: User, inbox_ids_kept: set[uuid.UUID] | None = frozenset()
) -> list[tuple[Conversation, Message]]:
    """Put a user's unresolved chats back in the queue, except in inboxes they keep.

    Needs the assignment lock. `inbox_ids_kept=None` means the user keeps every inbox.
    """
    if inbox_ids_kept is None:
        return []
    conversations = await db.scalars(
        select(Conversation)
        .where(
            Conversation.assignee_id == user.id,
            Conversation.status != "resolved",
            Conversation.inbox_id.not_in(inbox_ids_kept),
        )
        .options(joinedload(Conversation.inbox), joinedload(Conversation.assignee))
        .with_for_update(of=Conversation)
    )
    released = []
    for conversation in conversations.all():
        conversation.assignee = None
        event = add_event(db, conversation, "unassigned", f"Unassigned from {user.name}")
        released.append((conversation, event))
    await db.flush()
    return released
