"""Shared dependencies: who is calling, and may they do this?"""
import logging
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_autocommit_db, get_db
from app.core.errors import forbidden
from app.core.security import read_staff_token, read_visitor_token
from app.models import Inbox, User, Visitor

log = logging.getLogger(__name__)

Db = Annotated[AsyncSession, Depends(get_db)]
# For routes where every write is one statement. Do not use it where two writes belong together.
AutocommitDb = Annotated[AsyncSession, Depends(get_autocommit_db)]
_bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def unauthorized() -> HTTPException:
    return HTTPException(401, "Not authenticated", {"WWW-Authenticate": "Bearer"})


def client_ip(headers, client) -> str:
    """Nginx sets X-Real-IP and overwrites any value the client sent."""
    return (headers.get("x-real-ip") or (client.host if client else "unknown"))[:45]


async def user_from_token(db: AsyncSession, token: str) -> tuple[User, dict] | None:
    """Role and status come from the database, never from the token."""
    claims = read_staff_token(token)
    if claims is None:
        return None
    user = await db.get(User, uuid.UUID(claims["sub"]))
    if user is None or not user.is_active or user.token_version != claims.get("ver"):
        return None
    return user, claims


async def current_user(db: Db, credentials: Credentials) -> User:
    found = await user_from_token(db, credentials.credentials) if credentials else None
    if found is None:
        raise unauthorized()
    return found[0]


CurrentUser = Annotated[User, Depends(current_user)]


async def require_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise forbidden("Admins only")
    return user


def origin_allowed(inbox: Inbox, origin: str | None) -> bool:
    allowed = origin is not None and origin.lower() in inbox.allowed_origins
    if not allowed:
        log.warning("Widget refused: %.200r is not an allowed origin of inbox %r", origin, inbox.name)
    return allowed


def check_origin(request: Request, inbox: Inbox) -> None:
    """Reject the request itself. CORS headers alone would only hide the response."""
    origin = request.headers.get("origin")
    if not origin_allowed(inbox, origin):
        raise forbidden("This website is not allowed to use this widget")
    request.state.cors_origin = origin  # read by WidgetCorsMiddleware


@dataclass
class VisitorSession:
    visitor: Visitor
    inbox: Inbox


async def visitor_from_token(db: AsyncSession, token: str) -> tuple[VisitorSession, dict] | None:
    claims = read_visitor_token(token)
    if claims is None:
        return None
    row = (await db.execute(
        select(Visitor, Inbox).join(Inbox, Inbox.id == Visitor.inbox_id)
        .where(Visitor.id == uuid.UUID(claims["sub"]))
    )).one_or_none()
    if row is None or str(row.Inbox.id) != claims.get("inbox"):
        return None
    return VisitorSession(row.Visitor, row.Inbox), claims


async def current_visitor(request: Request, db: AutocommitDb, credentials: Credentials) -> VisitorSession:
    found = await visitor_from_token(db, credentials.credentials) if credentials else None
    if found is None:
        raise unauthorized()
    check_origin(request, found[0].inbox)
    return found[0]


CurrentVisitor = Annotated[VisitorSession, Depends(current_visitor)]
