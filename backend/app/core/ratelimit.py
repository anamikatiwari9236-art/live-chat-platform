"""Fixed-window rate limits and login lockout, both stored in Redis."""
import hashlib
import logging

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.core.batching import Batcher
from app.core.config import get_settings
from app.core.redis import redis

log = logging.getLogger(__name__)


async def _increment_all(counters: list[tuple[str, int]]) -> list[int]:
    async with redis.pipeline(transaction=False) as pipe:
        for key, window in counters:
            pipe.incr(key)
            pipe.expire(key, window, nx=True)
        replies = await pipe.execute()
    return replies[::2]  # the new counts, without the replies to EXPIRE


_increment = Batcher(_increment_all)  # takes (key, window in seconds), returns the new count


async def allow(name: str, who: str, limit: int, window: int) -> bool:
    """Return False once `who` exceeds `limit` calls in `window` seconds."""
    try:
        count = await _increment((f"rl:{name}:{who}", window))
    except RedisError as error:
        log.warning("Redis unavailable (%s), rate limit %s not enforced", error, name)
        return True
    if count == limit + 1:  # only the first time, or a flood would fill the log
        log.warning("Rate limit %s reached by %s", name, who)
    return count <= limit


async def enforce(name: str, who: str, limit: int, window: int,
                  message: str = "Too many requests, please slow down") -> None:
    if not await allow(name, who, limit, window):
        raise HTTPException(429, message, {"Retry-After": str(window)})


def _failure_keys(email: str, ip: str) -> dict[str, int]:
    """Key -> failures allowed. The second key catches guessing spread over many IPs."""
    digest = hashlib.sha256(email.encode()).hexdigest()[:32]
    limit = get_settings().login_max_failures
    return {f"login:fail:{digest}:{ip}": limit, f"login:fail:{digest}": limit * 10}


async def check_login_lock(email: str, ip: str) -> None:
    keys = _failure_keys(email, ip)
    try:
        counts = await redis.mget(list(keys))
    except RedisError:
        return
    if any(int(count or 0) >= limit for count, limit in zip(counts, keys.values())):
        log.warning("Sign-in refused for %s from %s: too many failures", email, ip)
        wait = get_settings().login_lock_seconds
        raise HTTPException(429, "Too many failed logins, try again later", {"Retry-After": str(wait)})


async def record_login_failure(email: str, ip: str) -> None:
    try:
        for key in _failure_keys(email, ip):
            await _increment((key, get_settings().login_lock_seconds))
    except RedisError:
        pass


async def clear_login_failures(email: str, ip: str) -> None:
    try:
        await redis.delete(next(iter(_failure_keys(email, ip))))
    except RedisError:
        pass
