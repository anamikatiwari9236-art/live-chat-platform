"""Sockets connected to this instance, and delivery of events coming from Redis."""
import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict

from fastapi import WebSocket
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import User
from app.services.access import accessible_inbox_ids

log = logging.getLogger(__name__)
QUEUE_SIZE = 1000


class Connection:
    """A socket with its own send queue, so one slow client cannot delay the others."""

    def __init__(self, websocket: WebSocket, expires_at: float):
        self.websocket = websocket
        self.expires_at = expires_at
        self._queue: asyncio.Queue[str] = asyncio.Queue(QUEUE_SIZE)
        self._writer = asyncio.create_task(self._write())
        self._closing: asyncio.Task | None = None

    def send(self, type_: str, data: dict | None = None) -> None:
        self.send_text(json.dumps({"type": type_, "data": data or {}}))

    def send_text(self, text: str) -> None:
        try:
            self._queue.put_nowait(text)
        except asyncio.QueueFull:
            # Too slow: disconnect. The client reconnects and catches up from the database.
            self.close(1013, "client too slow")

    def close(self, code: int, reason: str) -> None:
        if self._closing is None:
            self._closing = asyncio.create_task(self._close(code, reason))

    async def _close(self, code: int, reason: str) -> None:
        self._writer.cancel()
        try:
            await asyncio.wait_for(self.websocket.close(code, reason), 5)
        except Exception:  # the socket is already gone
            pass

    async def _write(self) -> None:
        try:
            while True:
                await self.websocket.send_text(await self._queue.get())
        except Exception:  # the reader sees the disconnect and cleans up
            pass

    def stop(self) -> None:
        self._writer.cancel()


class VisitorConnection(Connection):
    def __init__(self, websocket: WebSocket, expires_at: float, conversation_id: uuid.UUID):
        super().__init__(websocket, expires_at)
        self.conversation_id = str(conversation_id)


class StaffConnection(Connection):
    def __init__(self, websocket: WebSocket, expires_at: float, user: User,
                 inbox_ids: set[uuid.UUID] | None):
        super().__init__(websocket, expires_at)
        self.user_id = str(user.id)
        self.token_version = user.token_version
        self.watching: set[str] = set()
        self.set_access(user, inbox_ids)

    def set_access(self, user: User, inbox_ids: set[uuid.UUID] | None) -> None:
        self.user_name = user.name
        self.is_admin = user.is_admin
        self.inbox_ids = None if inbox_ids is None else {str(i) for i in inbox_ids}

    def wants(self, event: dict) -> bool:
        """Inbox access is checked for every event, whatever the client subscribed to."""
        if self.inbox_ids is not None and event["inbox_id"] not in self.inbox_ids:
            return False
        if event["audience"] == "user":
            return event["user_id"] == self.user_id
        return (
            event["audience"] == "inbox"
            or (event["audience"] == "admins" and self.is_admin)
            or event["assignee_id"] == self.user_id
            or event["conversation_id"] in self.watching
        )


class Hub:
    def __init__(self):
        self.staff: set[StaffConnection] = set()
        self.visitors: dict[str, set[VisitorConnection]] = defaultdict(set)

    def add(self, connection: Connection) -> None:
        if isinstance(connection, VisitorConnection):
            self.visitors[connection.conversation_id].add(connection)
            log.debug("Visitor connected, conversation %s", connection.conversation_id)
        else:
            self.staff.add(connection)
            log.debug("Staff connected, user %s", connection.user_id)

    def remove(self, connection: Connection) -> None:
        connection.stop()
        if isinstance(connection, VisitorConnection):
            sockets = self.visitors.get(connection.conversation_id)
            if sockets:
                sockets.discard(connection)
                if not sockets:
                    del self.visitors[connection.conversation_id]
            log.debug("Visitor disconnected, conversation %s", connection.conversation_id)
        else:
            self.staff.discard(connection)
            log.debug("Staff disconnected, user %s", connection.user_id)

    def all_connections(self) -> list[Connection]:
        return [*self.staff, *(c for group in self.visitors.values() for c in group)]

    def deliver(self, event: dict) -> None:
        staff, visitors = [], []
        if event["staff_frame"]:
            staff = [connection for connection in self.staff if connection.wants(event)]
        if event["visitor_frame"]:
            visitors = list(self.visitors.get(event["conversation_id"], ()))
        for connection in staff:
            connection.send_text(event["staff_frame"])
        for connection in visitors:
            connection.send_text(event["visitor_frame"])
        log.debug("Received %s, conversation %s: sent to %d staff and %d visitor sockets",
                  event["type"], event["conversation_id"], len(staff), len(visitors))

    async def reload_access(self, user_id: str | None = None) -> None:
        """Refresh permissions of connected staff; disconnect anyone no longer allowed in."""
        for connection in list(self.staff):
            if user_id and connection.user_id != user_id:
                continue
            async with SessionLocal() as db:
                user = await db.get(User, uuid.UUID(connection.user_id))
                if not user or not user.is_active or user.token_version != connection.token_version:
                    connection.close(4401, "signed out")
                    continue
                connection.set_access(user, await accessible_inbox_ids(db, user))
            connection.send("access.changed")

    async def listen(self) -> None:
        """Read the Redis channel forever.

        Redis confirms every subscription. Any confirmation after the first means the link was
        lost for a while, so clients are told to fetch what they may have missed.
        """
        subscribed_before = False
        while True:
            client = Redis.from_url(get_settings().redis_url, decode_responses=True,
                                    socket_connect_timeout=2, health_check_interval=10)
            try:
                async with client.pubsub() as pubsub:
                    await pubsub.subscribe(get_settings().event_channel)
                    while True:
                        message = await pubsub.get_message(timeout=5)
                        if message is None:
                            continue
                        if message["type"] == "subscribe":
                            if subscribed_before:
                                await self.resync()
                            subscribed_before = True
                        elif message["type"] == "message":
                            for event in json.loads(message["data"]):
                                await self._handle(event)
            except (RedisError, OSError) as error:
                log.warning("Redis subscription lost (%s), reconnecting", error)
            except Exception:
                log.exception("Event listener failed, restarting")
            finally:
                await client.aclose()
            await asyncio.sleep(0.5)

    async def _handle(self, event: dict) -> None:
        if event["type"] == "access.changed":
            await self.reload_access(event["user_id"])
        elif event["type"] == "resync":
            await self.resync()
        else:
            self.deliver(event)

    async def resync(self) -> None:
        log.info("Live events may have been missed, asking clients to resync")
        await self.reload_access()
        for connection in self.all_connections():
            connection.send("resync")

    def close_expired(self) -> None:
        now = time.time()
        for connection in self.all_connections():
            if connection.expires_at < now:
                connection.close(4401, "session expired")


hub = Hub()
