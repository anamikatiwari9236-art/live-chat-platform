"""Build events and publish them to every backend instance through Redis.

Envelope on the channel:
  type, data             what a staff client receives
  visitor_data           what the visitor receives, or null if it is staff only
  inbox_id               a staff socket gets the event only if it can access this inbox
  conversation_id
  audience               "inbox": every staff member with access
                         "watchers": the assignee and staff who have the conversation open
                         "user": only the staff member in `user_id`
"""
import json
import logging
import uuid

from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.redis import redis
from app.models import Conversation, Message
from app.schemas.staff import ConversationBase, MessageOut
from app.schemas.widget import VisitorMessageOut

log = logging.getLogger(__name__)


async def _publish(envelope: dict) -> None:
    try:
        await redis.publish(get_settings().event_channel, json.dumps(envelope))
        log.debug("Published %s, conversation %s", envelope["type"], envelope.get("conversation_id"))
    except RedisError:
        # The data is already committed. Clients fetch it when the hub announces a resync.
        log.warning("Redis unavailable, live event %s not sent", envelope["type"])


def _envelope(conversation: Conversation, type_: str, data: dict | None, audience: str,
              visitor_data: dict | None = None) -> dict:
    return {
        "type": type_, "data": data, "visitor_data": visitor_data, "audience": audience,
        "inbox_id": str(conversation.inbox_id), "conversation_id": str(conversation.id),
        "assignee_id": str(conversation.assignee_id) if conversation.assignee_id else None,
    }


async def conversation_updated(conversation: Conversation) -> None:
    """Everyone gets the same event, so it has no unread count: that is different for each person."""
    data = ConversationBase.model_validate(conversation).model_dump(mode="json")
    await _publish(_envelope(conversation, "conversation.updated", data, "inbox"))


async def conversation_read(conversation: Conversation, user_id: uuid.UUID, seq: int) -> None:
    """For the other tabs and devices of the person who read it."""
    data = {"conversation_id": str(conversation.id), "read_seq": seq}
    await _publish({**_envelope(conversation, "conversation.read", data, "user"), "user_id": str(user_id)})


async def message_created(conversation: Conversation, message: Message) -> None:
    data = MessageOut.model_validate(message).model_dump(mode="json")
    visitor_data = None
    if message.kind == "message":
        visitor_data = VisitorMessageOut.model_validate(message).model_dump(mode="json")
    await _publish(_envelope(conversation, "message.created", data, "watchers", visitor_data))


async def visitor_status(conversation: Conversation) -> None:
    await _publish(_envelope(conversation, "conversation.status", None, "watchers",
                             {"status": conversation.status}))


async def typing(*, conversation_id: uuid.UUID, inbox_id: uuid.UUID, assignee_id: uuid.UUID | None,
                 is_typing: bool, staff_name: str | None = None) -> None:
    """Never stored. A staff name means a staff member is typing, otherwise it is the visitor."""
    data = {"conversation_id": str(conversation_id), "is_typing": is_typing, "name": staff_name}
    await _publish({
        "type": "typing", "data": data, "audience": "watchers",
        "visitor_data": {"is_typing": is_typing} if staff_name else None,
        "inbox_id": str(inbox_id), "conversation_id": str(conversation_id),
        "assignee_id": str(assignee_id) if assignee_id else None,
    })


async def access_changed(user_id: uuid.UUID) -> None:
    """Tell every instance to reload this user's permissions from the database."""
    await _publish({"type": "access.changed", "user_id": str(user_id)})
