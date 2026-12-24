"""Build events and publish them to every backend instance through Redis.

One Redis message is a JSON list of envelopes:
  type
  staff_frame            the finished text for staff sockets, or null
  visitor_frame          the finished text for the visitor's sockets, or null if it is staff only
  inbox_id               a staff socket gets the event only if it can access this inbox
  conversation_id
  assignee_id
  audience               "inbox": every staff member with access
                         "watchers": the assignee and staff who have the conversation open
                         "admins": the watchers and every admin
                         "user": only the staff member in `user_id`

The frames are written once here, so the other instances only pass the text on.
"""
import json
import logging
import uuid

from redis.exceptions import RedisError
from sqlalchemy import Row

from app.core.batching import Batcher
from app.core.config import get_settings
from app.core.redis import redis
from app.models import Conversation, Message
from app.schemas.staff import ConversationBase, MessageOut
from app.schemas.widget import VisitorMessageOut

log = logging.getLogger(__name__)

_RESYNC = json.dumps({"type": "resync"})
_some_not_sent = False


async def _send_events(groups: list[list[str]]) -> list[bool]:
    """Returns for each group whether it was sent."""
    global _some_not_sent
    events = [event for group in groups for event in group]
    if _some_not_sent:
        events.append(_RESYNC)
    try:
        await redis.publish(get_settings().event_channel, f"[{','.join(events)}]")
        _some_not_sent = False
    except RedisError as error:
        # Nothing is lost: the data is already committed. Once Redis answers again, every client is
        # told to fetch what it missed.
        log.warning("Redis unavailable (%s), live events not sent", error)
        _some_not_sent = True
    return [not _some_not_sent] * len(groups)


_send_together = Batcher(_send_events)


async def _publish(*envelopes: dict) -> None:
    """Return once the events have been sent, in this order."""
    if await _send_together([json.dumps(envelope) for envelope in envelopes]):
        for envelope in envelopes:
            log.debug("Published %s, conversation %s", envelope["type"], envelope.get("conversation_id"))


async def retry_resync() -> None:
    """Called every few seconds, in case no other event follows the ones that were not sent."""
    if _some_not_sent:
        await _publish()


def _frame(type_: str, data: dict | None) -> str | None:
    return None if data is None else json.dumps({"type": type_, "data": data})


def _envelope(conversation: Conversation | Row, type_: str, data: dict | None, audience: str,
              visitor_data: dict | None = None) -> dict:
    return {
        "type": type_, "staff_frame": _frame(type_, data), "visitor_frame": _frame(type_, visitor_data),
        "audience": audience, "inbox_id": str(conversation.inbox_id),
        "conversation_id": str(conversation.id),
        "assignee_id": str(conversation.assignee_id) if conversation.assignee_id else None,
    }


def _message_envelope(conversation: Conversation | Row, message: Message) -> dict:
    data = MessageOut.model_validate(message).model_dump(mode="json")
    visitor_data = None
    if message.kind == "message":
        visitor_data = VisitorMessageOut.model_validate(message).model_dump(mode="json")
    return _envelope(conversation, "message.created", data, "watchers", visitor_data)


def _update(conversation: Conversation, *new_rows: Message, audience: str) -> list[dict]:
    """The new state of a conversation, and the timeline rows that came with the change.

    Everyone gets the same event, so it has no unread count: that is different for each person.
    """
    data = ConversationBase.model_validate(conversation).model_dump(mode="json")
    return [_envelope(conversation, "conversation.updated", data, audience),
            *(_message_envelope(conversation, row) for row in new_rows)]


async def conversation_updated(conversation: Conversation, *new_rows: Message) -> None:
    await _publish(*_update(conversation, *new_rows, audience="inbox"))


async def conversations_assigned(assigned: list[tuple[Conversation, Message]]) -> None:
    """Chats that round robin gave to an agent, all in one call.

    Only that agent and the admins hear of it at once. With 50 agents and 20 new chats per second,
    telling the whole team would be 1,000 events per second, more than all chat messages together.
    """
    await _publish(*(envelope for conversation, event in assigned
                     for envelope in _update(conversation, event, audience="admins")))


async def conversation_read(conversation: Conversation, user_id: uuid.UUID, seq: int) -> None:
    """For the other tabs and devices of the person who read it."""
    data = {"conversation_id": str(conversation.id), "read_seq": seq}
    await _publish({**_envelope(conversation, "conversation.read", data, "user"), "user_id": str(user_id)})


async def message_created(conversation: Conversation | Row, *messages: Message) -> None:
    await _publish(*(_message_envelope(conversation, message) for message in messages))


async def visitor_status(conversation: Conversation) -> None:
    await _publish(_envelope(conversation, "conversation.status", None, "watchers",
                             {"status": conversation.status}))


async def typing(*, conversation_id: uuid.UUID, inbox_id: uuid.UUID, assignee_id: uuid.UUID | None,
                 is_typing: bool, staff_name: str | None = None) -> None:
    """Never stored. A staff name means a staff member is typing, otherwise it is the visitor."""
    data = {"conversation_id": str(conversation_id), "is_typing": is_typing, "name": staff_name}
    await _publish({
        "type": "typing", "staff_frame": _frame("typing", data), "audience": "watchers",
        "visitor_frame": _frame("typing", {"is_typing": is_typing}) if staff_name else None,
        "inbox_id": str(inbox_id), "conversation_id": str(conversation_id),
        "assignee_id": str(assignee_id) if assignee_id else None,
    })


async def access_changed(user_id: uuid.UUID) -> None:
    """Tell every instance to reload this user's permissions from the database."""
    await _publish({"type": "access.changed", "user_id": str(user_id)})
