"""Numbers for the reports page. They cover the conversations that started in the chosen period.

First response time is the time from the visitor's first message to the first reply after it.
Notes do not count, because the visitor never sees them. The median is used and not the average:
one chat that waited all night would make the average much worse than what visitors normally see.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Conversation, Message, User


def _first_replies(period: tuple):
    """One row per answered conversation: who replied first, and after how many seconds."""
    question, reply = aliased(Message), aliased(Message)
    asked = (
        select(question.seq, question.created_at)
        .where(question.conversation_id == Conversation.id, question.sender_type == "visitor")
        .order_by(question.seq).limit(1).lateral("asked")
    )
    answered = (
        select(reply.sender_id, reply.created_at)
        .where(reply.conversation_id == Conversation.id, reply.sender_type == "staff",
               reply.kind == "message", reply.seq > asked.c.seq)
        .order_by(reply.seq).limit(1).lateral("answered")
    )
    seconds = func.extract("epoch", answered.c.created_at - asked.c.created_at)
    return (
        select(answered.c.sender_id, seconds.label("seconds"))
        .select_from(Conversation).join(asked, true()).join(answered, true())
        .where(*period)
        .subquery("first_replies")
    )


async def build_report(db: AsyncSession, days: int) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    # A conversation that started in the period was also active in it, and that column has an index.
    period = (Conversation.last_activity_at >= since, Conversation.created_at >= since)
    replies = _first_replies(period)
    numbers = (func.count().label("answered"),
               func.percentile_cont(0.5).within_group(replies.c.seconds).label("first_response_seconds"))

    owned = {row.assignee_id: row for row in await db.execute(
        select(Conversation.assignee_id, func.count().label("chats"),
               func.count().filter(Conversation.status == "resolved").label("resolved"))
        .where(*period).group_by(Conversation.assignee_id)
    )}
    total = (await db.execute(select(*numbers).select_from(replies))).one()
    answered = {row.sender_id: row for row in await db.execute(
        select(replies.c.sender_id, *numbers).group_by(replies.c.sender_id)
    )}

    people = await db.scalars(select(User).order_by(User.name))
    return {
        "days": days,
        "chats": sum(row.chats for row in owned.values()),
        "resolved": sum(row.resolved for row in owned.values()),
        "unassigned": owned[None].chats if None in owned else 0,
        "answered": total.answered,
        "first_response_seconds": total.first_response_seconds,
        "agents": [
            {
                "id": user.id, "name": user.name,
                "chats": owned[user.id].chats if user.id in owned else 0,
                "answered": answered[user.id].answered if user.id in answered else 0,
                "first_response_seconds":
                    answered[user.id].first_response_seconds if user.id in answered else None,
            }
            for user in people
            # Active agents always, everybody else only if they worked in this period.
            if (user.role == "agent" and user.is_active) or user.id in owned or user.id in answered
        ],
    }
