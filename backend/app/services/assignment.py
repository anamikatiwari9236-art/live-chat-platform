"""Round-robin assignment and the waiting queue.

Every new conversation is first saved as waiting. process_queue() then assigns all waiting
conversations in one short transaction, so the cost of a commit is shared by the whole batch.

Rule: any transaction that changes who owns a conversation runs inside assignment_lock(), which
is taken before any row is locked. One order everywhere means no double assignment and no deadlock.
"""
import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models import Conversation, Inbox, InboxAgent, Message, User
from app.models.user import assignment_seq
from app.realtime import events
from app.services.timeline import add_event

log = logging.getLogger(__name__)

ASSIGNMENT_LOCK = 72_01
QUEUE_BATCH = 100

_local_turn = asyncio.Lock()
_next_pass: asyncio.Task | None = None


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


@dataclass
class Candidate:
    """An online agent, with the numbers that change while a batch is being assigned."""
    user: User
    open_chats: int
    inbox_ids: set[uuid.UUID]

    def can_take(self, inbox_id: uuid.UUID) -> bool:
        has_access = self.user.all_inboxes or inbox_id in self.inbox_ids
        return has_access and self.open_chats < self.user.max_open_chats


def next_agent(candidates: Iterable[Candidate], inbox_id: uuid.UUID) -> Candidate | None:
    """Round robin: of the agents who can take the chat, the one assigned longest ago."""
    return min(
        (c for c in candidates if c.can_take(inbox_id)),
        key=lambda c: (c.user.last_assigned_no, c.user.created_at, c.user.id),
        default=None,
    )


async def _load_candidates(db: AsyncSession) -> list[Candidate]:
    open_chats = (
        select(func.count())
        .where(Conversation.assignee_id == User.id, Conversation.status == "open")
        .correlate(User)
        .scalar_subquery()
    )
    inbox_ids = (
        select(func.array_agg(InboxAgent.inbox_id))
        .where(InboxAgent.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(User, open_chats, inbox_ids)
        .where(User.role == "agent", User.is_active, User.availability == "online",
               open_chats < User.max_open_chats)
        .execution_options(populate_existing=True)
    )
    return [Candidate(user, count, set(ids or ())) for user, count, ids in rows]


async def _load_waiting(db: AsyncSession, candidates: list[Candidate]) -> list[Conversation]:
    """The oldest waiting conversations in inboxes that somebody can serve."""
    query = (
        select(Conversation)
        .join(Inbox)
        .where(Conversation.status == "open", Conversation.assignee_id.is_(None), Inbox.auto_assign)
        .order_by(Conversation.created_at)
        .limit(QUEUE_BATCH)
        .options(joinedload(Conversation.inbox), joinedload(Conversation.assignee))
        .with_for_update(of=Conversation)
    )
    if not any(c.user.all_inboxes for c in candidates):
        query = query.where(Conversation.inbox_id.in_(set().union(*(c.inbox_ids for c in candidates))))
    return list(await db.scalars(query))


async def _assign_batch(db: AsyncSession) -> tuple[list[tuple[Conversation, Message]], bool]:
    """Assign one batch. Also returns whether there may be more to assign.

    Needs the assignment lock: it is what keeps the numbers read here true until the commit.
    """
    candidates = await _load_candidates(db)
    waiting = await _load_waiting(db, candidates) if candidates else []
    if not waiting:
        return [], False
    numbers = await db.scalars(
        select(assignment_seq.next_value()).select_from(func.generate_series(1, len(waiting)))
    )
    assigned = []
    for conversation, number in zip(waiting, numbers.all()):
        choice = next_agent(candidates, conversation.inbox_id)
        if choice is None:
            continue
        choice.open_chats += 1
        choice.user.last_assigned_no = number
        conversation.assignee = choice.user
        event = add_event(db, conversation, "assigned", f"Assigned to {choice.user.name} automatically")
        assigned.append((conversation, event))
    return assigned, bool(assigned) and len(waiting) == QUEUE_BATCH


async def _run_pass() -> None:
    global _next_pass
    try:
        async with SessionLocal() as db:
            while True:
                async with assignment_lock(db):
                    _next_pass = None  # we read the queue now, so later callers need another pass
                    assigned, more = await _assign_batch(db)
                for conversation, event in assigned:
                    log.debug("Assigned conversation %s to %r", conversation.id, conversation.assignee.name)
                    await events.conversation_updated(conversation)
                    await events.message_created(conversation, event)
                if not more:
                    return
    finally:
        if _next_pass is asyncio.current_task():
            _next_pass = None


async def process_queue() -> None:
    """Assign waiting conversations, oldest first, until no eligible agent is left.

    Call it after committing anything that adds a conversation or frees capacity. Callers that
    arrive while a pass is running share the next one, which sees all of their changes.
    """
    global _next_pass
    if _next_pass is None:
        _next_pass = asyncio.create_task(_run_pass())
    await asyncio.shield(_next_pass)  # one caller disconnecting must not cancel it for the others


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
