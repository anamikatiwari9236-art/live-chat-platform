"""Round-robin assignment and the waiting queue.

Rule: any transaction that changes who owns a conversation calls lock_assignments() first,
before it locks any row. One order everywhere means no double assignment and no deadlock.
"""
import uuid

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models import Conversation, Inbox, InboxAgent, Message, User
from app.models.user import assignment_seq
from app.realtime import events
from app.services.timeline import add_event

ASSIGNMENT_LOCK = 72_01
QUEUE_BATCH = 50


async def lock_assignments(db: AsyncSession) -> None:
    """Wait for our turn. PostgreSQL releases the lock when the transaction ends."""
    await db.execute(select(func.pg_advisory_xact_lock(ASSIGNMENT_LOCK)))


async def pick_agent(db: AsyncSession, inbox_id: uuid.UUID) -> User | None:
    """The eligible agent who was assigned a chat longest ago. Needs the assignment lock."""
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
    return await db.scalar(
        select(User)
        .where(
            User.role == "agent",
            User.is_active,
            User.availability == "online",
            has_access,
            open_chats < User.max_open_chats,
        )
        .order_by(User.last_assigned_no, User.created_at, User.id)
        .limit(1)
        .execution_options(populate_existing=True)
    )


async def assign_next(db: AsyncSession, conversation: Conversation) -> Message | None:
    """Assign to the next agent, or leave the conversation queued. Needs the assignment lock."""
    agent = await pick_agent(db, conversation.inbox_id)
    if agent is None:
        return None
    agent.last_assigned_no = await db.scalar(select(assignment_seq.next_value()))
    conversation.assignee = agent
    event = add_event(db, conversation, "assigned", f"Assigned to {agent.name} automatically")
    await db.flush()
    return event


async def _assign_batch(db: AsyncSession) -> list[tuple[Conversation, Message]]:
    assigned: list[tuple[Conversation, Message]] = []
    inboxes_without_agents: set[uuid.UUID] = set()
    while len(assigned) < QUEUE_BATCH:
        conversation = await db.scalar(
            select(Conversation)
            .join(Inbox)
            .where(
                Conversation.status == "open",
                Conversation.assignee_id.is_(None),
                Inbox.auto_assign,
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
            assigned.append((conversation, event))
    return assigned


async def process_queue() -> None:
    """Assign waiting conversations, oldest first, until no eligible agent is left.

    Called after anything that may free capacity, and by a periodic sweep as a safety net.
    """
    while True:
        async with SessionLocal() as db, db.begin():
            await lock_assignments(db)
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
