"""Password hashing and the three kinds of signed token (staff, password reset and visitor)."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

# OWASP's recommended Argon2id settings. The library defaults need about 5 times the CPU, so a
# team signing in at nine o'clock would slow down every chat.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
# Checked when the email is unknown, so the response takes as long as for a real account.
_DUMMY_HASH = _hasher.hash("no-such-user")


def hash_password(password: str) -> str:
    """Blocking. Request handlers use hash_password_async."""
    return _hasher.hash(password)


async def hash_password_async(password: str) -> str:
    """Argon2 is deliberately slow, so it runs in a thread and does not block the event loop."""
    return await asyncio.to_thread(hash_password, password)


def _verify(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


async def verify_password(password: str, password_hash: str | None) -> bool:
    ok = await asyncio.to_thread(_verify, password, password_hash or _DUMMY_HASH)
    return ok and password_hash is not None


def _encode(claims: dict, secret: str, lifetime: timedelta) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({**claims, "iat": now, "exp": now + lifetime}, secret, algorithm="HS256")


def _decode(token: str, secret: str, audience: str) -> dict | None:
    try:
        return jwt.decode(
            token, secret, algorithms=["HS256"], audience=audience,
            options={"require": ["exp", "sub", "aud"]},
        )
    except jwt.PyJWTError:
        return None


def create_staff_token(user_id: uuid.UUID, token_version: int) -> str:
    s = get_settings()
    return _encode(
        {"sub": str(user_id), "ver": token_version, "aud": "staff"},
        s.jwt_secret, timedelta(minutes=s.access_token_minutes),
    )


def read_staff_token(token: str) -> dict | None:
    return _decode(token, get_settings().jwt_secret, "staff")


def create_reset_token(email: str, token_version: int) -> str:
    """Goes into the link of a "forgot password" email. It proves that its holder can read that
    mailbox. A new password raises the version, so every link works at most once."""
    s = get_settings()
    return _encode(
        {"sub": email, "ver": token_version, "aud": "password-reset"},
        s.jwt_secret, timedelta(minutes=s.password_reset_minutes),
    )


def read_reset_token(token: str) -> dict | None:
    return _decode(token, get_settings().jwt_secret, "password-reset")


def create_visitor_token(visitor_id: uuid.UUID, inbox_id: uuid.UUID) -> str:
    s = get_settings()
    return _encode(
        {"sub": str(visitor_id), "inbox": str(inbox_id), "aud": "visitor"},
        s.visitor_token_secret, timedelta(days=s.visitor_token_days),
    )


def read_visitor_token(token: str) -> dict | None:
    return _decode(token, get_settings().visitor_token_secret, "visitor")
