"""Inbox access rules. Every permission check on an inbox goes through this module."""
import uuid

from sqlalchemy import ColumnElement, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Inbox, InboxAgent, User


def inbox_filter(user: User, inbox_id_column) -> ColumnElement[bool]:
    """SQL condition limiting a query to the inboxes `user` can access."""
    if user.is_admin or user.all_inboxes:
        return true()
    return inbox_id_column.in_(select(InboxAgent.inbox_id).where(InboxAgent.user_id == user.id))


async def can_access(db: AsyncSession, user: User, inbox_id: uuid.UUID) -> bool:
    query = select(Inbox.id).where(Inbox.id == inbox_id, inbox_filter(user, Inbox.id))
    return await db.scalar(query) is not None


async def accessible_inbox_ids(db: AsyncSession, user: User) -> set[uuid.UUID] | None:
    """The inboxes a user can access; None means all of them, including future ones."""
    if user.is_admin or user.all_inboxes:
        return None
    return set(await db.scalars(select(InboxAgent.inbox_id).where(InboxAgent.user_id == user.id)))
