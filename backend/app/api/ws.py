"""WebSocket endpoints. The first frame must authenticate; see docs/websocket-events.md."""
import asyncio
import logging
import time
import uuid

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from redis.exceptions import RedisError
from sqlalchemy import Row, and_, select

from app.api.deps import origin_allowed, user_from_token
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import AutocommitSession
from app.core.security import read_visitor_token
from app.models import Conversation, Inbox, Visitor
from app.realtime import events
from app.realtime.background import touch_presence
from app.realtime.hub import Connection, StaffConnection, VisitorConnection, hub
from app.schemas import ws as frames
from app.schemas.widget import VisitorMessageOut
from app.services import messages
from app.services.access import accessible_inbox_ids
from app.services.conversations import mark_read_by_visitor

router = APIRouter()
log = logging.getLogger(__name__)

AUTH_TIMEOUT = 10
IDLE_TIMEOUT = 90  # clients ping every 25 seconds
MAX_FRAMES_PER_10S = 100


async def _read_auth(websocket: WebSocket, model):
    """Wait for the auth frame. Returns None after closing the socket if it is not valid."""
    try:
        text = await asyncio.wait_for(websocket.receive_text(), AUTH_TIMEOUT)
        return model.model_validate_json(text)
    except (TimeoutError, ValidationError, KeyError):
        await websocket.close(4401, "authentication required")
        return None


async def _frames(connection: Connection, adapter):
    """Yield valid frames. Closes sockets that flood or go silent."""
    window_start, count = time.monotonic(), 0
    while True:
        try:
            text = await asyncio.wait_for(connection.websocket.receive_text(), IDLE_TIMEOUT)
        except RuntimeError:  # we closed the socket ourselves
            return
        except (TimeoutError, KeyError):  # silent for too long, or a binary frame
            connection.close(1008, "idle or unsupported frame")
            return
        if time.monotonic() - window_start > 10:
            window_start, count = time.monotonic(), 0
        count += 1
        if count > MAX_FRAMES_PER_10S:
            connection.close(4429, "too many frames")
            return
        try:
            frame = adapter.validate_json(text)
        except ValidationError as error:
            problem = error.errors(include_url=False, include_input=False, include_context=False)[0]
            if client_id := frames.message_id(text):
                reason = problem["msg"]
                if problem["type"] == "string_too_long":
                    reason = f"Your message is too long. The limit is {get_settings().max_message_length} characters."
                elif problem["type"] in ("not_storable", "json_invalid"):  # NUL, or half an emoji
                    reason = "Your message contains a character that cannot be sent."
                connection.send("message.error", {
                    "client_id": client_id, "code": "rejected", "message": reason, "retry": False,
                })
            else:
                connection.send("error", {"code": "invalid_frame", "message": problem["msg"]})
            continue
        if frame.type == "ping":
            connection.send("pong")
        else:
            yield frame


# --- visitors ---

@router.websocket("/ws/visitor")
async def visitor_socket(websocket: WebSocket):
    await websocket.accept()
    connection = None
    try:
        auth = await _read_auth(websocket, frames.VisitorAuth)
        if auth is None:
            return
        claims = read_visitor_token(auth.token)
        chat = claims and await _find_chat(claims, auth.conversation_id)
        if not chat:
            await websocket.close(4401, "invalid session")
            return
        if not origin_allowed(chat.Inbox, websocket.headers.get("origin")):
            await websocket.close(4403, "origin not allowed")
            return
        if chat.id is None:
            await websocket.close(4404, "conversation not found")
            return

        connection = VisitorConnection(websocket, claims["exp"], chat.id)
        # "ready" is queued before registering, so it is always the first frame. Registering before
        # reading history means a message sent in between arrives twice, which the client ignores,
        # instead of never.
        connection.send("ready", {
            "conversation_id": str(chat.id), "status": chat.status,
            "unread": chat.unread_visitor, "instance": get_settings().instance_name,
        })
        hub.add(connection)
        await _send_history(connection, chat.id, auth.after)
        async for frame in _frames(connection, frames.visitor_frame):
            await _on_visitor_frame(connection, chat, frame)
    except WebSocketDisconnect:
        pass
    finally:
        if connection:
            hub.remove(connection)


async def _find_chat(claims: dict, conversation_id: uuid.UUID) -> Row | None:
    """The visitor, their inbox and the conversation in one query.

    None if the visitor is unknown. `id` is None if the conversation is not theirs.
    """
    async with AutocommitSession() as db:
        chat = (await db.execute(
            select(Visitor.id.label("visitor_id"), Inbox,
                   Conversation.id, Conversation.status, Conversation.unread_visitor)
            .join(Inbox, Inbox.id == Visitor.inbox_id)
            .outerjoin(Conversation, and_(Conversation.id == conversation_id,
                                          Conversation.visitor_id == Visitor.id))
            .where(Visitor.id == uuid.UUID(claims["sub"]))
        )).one_or_none()
    # Not a condition in the query: PostgreSQL might then search through all visitors of the inbox.
    return chat if chat and str(chat.Inbox.id) == claims.get("inbox") else None


async def _send_history(connection: Connection, conversation_id: uuid.UUID, after: int) -> None:
    while True:
        async with AutocommitSession() as db:
            page = await messages.list_messages(db, conversation_id, after, visitor_view=True)
        has_more = len(page) == messages.PAGE_SIZE
        connection.send("messages.sync", {
            "messages": [VisitorMessageOut.model_validate(m).model_dump(mode="json") for m in page],
            "has_more": has_more,
        })
        if not has_more:
            return
        after = page[-1].seq


async def _on_visitor_frame(connection: Connection, chat: Row, frame) -> None:
    if frame.type == "message.send":
        await _on_visitor_message(connection, chat.id, chat.visitor_id, frame)
    elif frame.type == "sync":
        await _send_history(connection, chat.id, frame.after)
    elif frame.type == "read":
        async with AutocommitSession() as db:
            await mark_read_by_visitor(db, chat.id)
    elif frame.type == "typing":
        async with AutocommitSession() as db:  # the assignee may have changed since connecting
            assignee_id = await db.scalar(
                select(Conversation.assignee_id).where(Conversation.id == chat.id)
            )
        await events.typing(conversation_id=chat.id, inbox_id=chat.Inbox.id,
                            assignee_id=assignee_id, is_typing=frame.is_typing)


async def _on_visitor_message(connection: Connection, conversation_id: uuid.UUID,
                              visitor_id: uuid.UUID, frame: frames.SendMessage) -> None:
    client_id = str(frame.client_id)

    def refuse(code: str, message: str, retry: bool) -> None:
        connection.send("message.error", {
            "client_id": client_id, "code": code, "message": message, "retry": retry,
        })

    limit = get_settings().messages_per_10s_per_visitor
    if not await ratelimit.allow("message", str(visitor_id), limit, 10):
        refuse("rate_limited", "You are sending messages too quickly", True)
        return
    try:
        async with AutocommitSession() as db:
            message = await messages.send_as_visitor(db, visitor_id, conversation_id, frame.body, frame.client_id)
    except HTTPException as error:
        refuse("rejected", error.detail, False)
        return
    except Exception:
        log.exception("Could not store a visitor message")
        refuse("server_error", "Message not saved, please retry", True)
        return
    # The message is committed at this point, so the acknowledgement is a real promise.
    connection.send("message.ack", {
        "client_id": client_id, **VisitorMessageOut.model_validate(message).model_dump(mode="json"),
    })


# --- staff ---

@router.websocket("/ws/staff")
async def staff_socket(websocket: WebSocket):
    await websocket.accept()
    connection = None
    try:
        auth = await _read_auth(websocket, frames.StaffAuth)
        if auth is None:
            return
        async with AutocommitSession() as db:
            found = await user_from_token(db, auth.token)
            if found is None:
                await websocket.close(4401, "invalid session")
                return
            user, claims = found
            connection = StaffConnection(websocket, claims["exp"], user, await accessible_inbox_ids(db, user))
        connection.send("ready", {"user_id": connection.user_id, "instance": get_settings().instance_name})
        hub.add(connection)
        # Permissions may have changed between reading them and registering.
        await hub.reload_access(connection.user_id)
        try:
            await touch_presence({connection.user_id})
        except RedisError:
            pass
        async for frame in _frames(connection, frames.staff_frame):
            await _on_staff_frame(connection, frame)
    except WebSocketDisconnect:
        pass
    finally:
        if connection:
            hub.remove(connection)


async def _on_staff_frame(connection: StaffConnection, frame) -> None:
    conversation_id = str(frame.conversation_id)
    if frame.type == "unsubscribe":
        connection.watching.discard(conversation_id)
        return
    async with AutocommitSession() as db:
        conversation = await db.get(Conversation, frame.conversation_id)
    allowed = conversation is not None and (
        connection.inbox_ids is None or str(conversation.inbox_id) in connection.inbox_ids
    )
    if not allowed:
        connection.send("error", {"code": "forbidden", "message": "No access to this conversation",
                                  "conversation_id": conversation_id})
    elif frame.type == "subscribe":
        connection.watching.add(conversation_id)
        connection.send("subscribed", {"conversation_id": conversation_id})
    else:
        await events.typing(
            conversation_id=conversation.id, inbox_id=conversation.inbox_id,
            assignee_id=conversation.assignee_id, is_typing=frame.is_typing, staff_name=connection.user_name,
        )
