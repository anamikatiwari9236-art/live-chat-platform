"""Periodic work done by every instance. Each step is safe to run on several instances at once."""
import asyncio
import logging
import time
import uuid

from redis.exceptions import RedisError
from sqlalchemy import update

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.redis import redis
from app.models import User
from app.realtime import events
from app.realtime.hub import hub
from app.services.assignment import process_queue
from app.services.transcripts import requeue_stale_transcripts

log = logging.getLogger(__name__)
PRESENCE_KEY = "presence:staff"  # sorted set: user id -> time last seen connected
INTERVAL = 10


async def touch_presence(user_ids: set[str]) -> None:
    if user_ids:
        await redis.zadd(PRESENCE_KEY, {user_id: time.time() for user_id in user_ids})


async def expire_presence() -> None:
    """Set staff offline once their last socket has been gone for a while."""
    cutoff = time.time() - get_settings().agent_offline_after_seconds
    for user_id in await redis.zrangebyscore(PRESENCE_KEY, 0, cutoff):
        if not await redis.zrem(PRESENCE_KEY, user_id):
            continue  # another instance is handling this user
        async with SessionLocal() as db:
            await db.execute(update(User).where(User.id == uuid.UUID(user_id)).values(availability="offline"))
            await db.commit()
        await events.access_changed(uuid.UUID(user_id))


async def run_periodic_tasks() -> None:
    while True:
        await asyncio.sleep(INTERVAL)
        try:
            hub.close_expired()
            await events.retry_resync()
            await process_queue()
            await requeue_stale_transcripts()
            await touch_presence({c.user_id for c in hub.staff})
            await expire_presence()
        except RedisError:
            log.warning("Redis unavailable, presence not updated")
        except Exception:
            log.exception("Periodic task failed")
