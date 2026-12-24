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

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, joinedload

from app.core.db import AutocommitSession, SessionLocal
from app.models import Conversation, Inbox, InboxAgent, Message, User
from app.models.user import assignment_seq
from app.realtime import events
from app.services.timeline import add_event

log = logging.getLogger(__name__)

ASSIGNMENT_LOCK = 72_01
QUEUE_BATCH = 100
LOOK_AGAIN = 0.05  # seconds
WAITING = (Conversation.status == "open", Conversation.assignee_id.is_(None), Inbox.auto_assign)

_local_turn = asyncio.Lock()
_pass_running = asyncio.Lock()
_next_pass: asyncio.Task | None = None


@asynccontextmanager
async def assignment_lock(db: AsyncSession, wait: bool = True) -> AsyncIterator[bool]:
    """Run the block as one transaction while no other assignment happens on any instance.

    The PostgreSQL lock works across instances. Callers on this instance first line up in memory,
    so only one of them holds a database connection while waiting; otherwise a burst of new chats
    would use up the connection pool and stall every other request.

    With `wait=False` the block gets False when another process has the lock, and must not assign.
    """
    await db.commit()  # only reads so far: hand the connection back while we wait
    async with _local_turn:
        take = func.pg_advisory_xact_lock if wait else func.pg_try_advisory_xact_lock
        taken = await db.scalar(select(take(ASSIGNMENT_LOCK)))
        try:
            yield wait or taken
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


async def _count_waiting(db: AsyncSession) -> dict[uuid.UUID, int]:
    """Inbox id -> number of waiting conversations."""
    rows = await db.execute(
        select(Conversation.inbox_id, func.count()).join(Inbox).where(*WAITING)
        .group_by(Conversation.inbox_id)
    )
    return {inbox_id: count for inbox_id, count in rows}


async def _load_candidates(db: AsyncSession, inbox_ids: Iterable[uuid.UUID], limit: int) -> list[Candidate]:
    """For each inbox, the next `limit` agents in turn who have room for another chat.

    The inner query puts the agents in order and the outer one counts their open chats. PostgreSQL
    stops as soon as it has found enough agents, so it does not count the chats of the whole team.
    """
    found: dict[uuid.UUID, Candidate] = {}
    for inbox_id in inbox_ids:
        is_member = exists().where(InboxAgent.user_id == User.id, InboxAgent.inbox_id == inbox_id)
        in_turn = (
            select(User)
            .where(User.role == "agent", User.is_active, User.availability == "online",
                   or_(User.all_inboxes, is_member))
            .order_by(User.last_assigned_no, User.created_at, User.id)
            .subquery()
        )
        agent = aliased(User, in_turn)
        open_chats = (
            select(func.count())
            .where(Conversation.assignee_id == agent.id, Conversation.status == "open")
            .scalar_subquery()
        )
        rows = await db.execute(
            select(agent, open_chats)
            .where(open_chats < agent.max_open_chats)
            .order_by(agent.last_assigned_no, agent.created_at, agent.id)
            .limit(limit)
            .execution_options(populate_existing=True)
        )
        for user, count in rows:
            found.setdefault(user.id, Candidate(user, count, set())).inbox_ids.add(inbox_id)
    return list(found.values())


async def _load_waiting(
    db: AsyncSession, inbox_ids: set[uuid.UUID], limit: int
) -> list[tuple[Conversation, int]]:
    """The oldest waiting conversations in these inboxes, each with a new round-robin number."""
    rows = await db.execute(
        select(Conversation, assignment_seq.next_value())
        .join(Inbox)
        .where(*WAITING, Conversation.inbox_id.in_(inbox_ids))
        .order_by(Conversation.created_at)
        .limit(limit)
        .options(joinedload(Conversation.inbox), joinedload(Conversation.assignee))
        .with_for_update(of=Conversation)
    )
    return [(conversation, number) for conversation, number in rows]


async def _assign_batch(
    db: AsyncSession, inbox_ids: Iterable[uuid.UUID], limit: int
) -> list[tuple[Conversation, Message]]:
    """Assign up to `limit` conversations waiting in these inboxes.

    Needs the assignment lock: it is what keeps the numbers read here true until the commit.
    """
    candidates = await _load_candidates(db, inbox_ids, limit)
    if not candidates:
        return []
    # Leave out inboxes nobody can serve, or their old conversations would fill every batch.
    served = set().union(*(c.inbox_ids for c in candidates))
    assigned = []
    for conversation, number in await _load_waiting(db, served, limit):
        choice = next_agent(candidates, conversation.inbox_id)
        if choice is None:
            continue
        choice.open_chats += 1
        choice.user.last_assigned_no = number
        conversation.assignee = choice.user
        event = add_event(db, conversation, "assigned", f"Assigned to {choice.user.name} automatically")
        assigned.append((conversation, event))
    return assigned


async def _run_pass() -> set[uuid.UUID]:
    global _next_pass
    done = set()
    try:
        async with _pass_running:
            _next_pass = None  # we read the queue from here on, so later callers need another pass
            while True:
                async with AutocommitSession() as db:
                    counts = await _count_waiting(db)
                if not counts:  # perhaps another process assigned our conversations with its own
                    return done
                total = sum(counts.values())
                async with SessionLocal() as db, assignment_lock(db, wait=False) as our_turn:
                    assigned = await _assign_batch(db, counts, min(total, QUEUE_BATCH)) if our_turn else []
                if not our_turn:
                    # Another process is assigning, and most likely takes ours as well. Waiting for the
                    # lock would only make a queue of processes that then find nothing left to do.
                    await asyncio.sleep(LOOK_AGAIN)
                    continue
                for conversation, _ in assigned:
                    log.debug("Assigned conversation %s to %r", conversation.id, conversation.assignee.name)
                    done.add(conversation.id)
                if assigned:
                    await events.conversations_assigned(assigned)
                if not assigned or total <= QUEUE_BATCH:
                    return done
    finally:
        if _next_pass is asyncio.current_task():  # cancelled before it started
            _next_pass = None


async def process_queue() -> set[uuid.UUID]:
    """Assign waiting conversations, oldest first, until no eligible agent is left.

    Returns the conversations it assigned. Another process may have assigned more.

    Call it after committing anything that adds a conversation or frees capacity. Callers that
    arrive while a pass is running share the next one, which sees all of their changes.
    """
    global _next_pass
    if _next_pass is None:
        _next_pass = asyncio.create_task(_run_pass())
    return await asyncio.shield(_next_pass)  # one caller disconnecting must not cancel it for the others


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
