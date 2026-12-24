import logging

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, client_ip
from app.core import ratelimit
from app.core.config import get_settings
from app.core.security import create_staff_token, verify_password
from app.models import Inbox, User
from app.realtime import events
from app.schemas.staff import AvailabilityIn, InboxRef, LoginIn, LoginOut, MeOut
from app.services.access import inbox_filter
from app.services.assignment import process_queue

router = APIRouter(tags=["auth"])
log = logging.getLogger(__name__)


@router.post("/auth/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, db: Db):
    ip = client_ip(request.headers, request.client)
    await ratelimit.enforce("login", ip, get_settings().login_per_minute_per_ip, 60)
    await ratelimit.check_login_lock(body.email, ip)

    user = await db.scalar(select(User).where(User.email == body.email))
    password_ok = await verify_password(body.password, user.password_hash if user else None)
    if not password_ok or not user.is_active:
        await ratelimit.record_login_failure(body.email, ip)
        log.warning("Sign-in failed for %s from %s", body.email, ip)
        raise HTTPException(401, "Wrong email or password")
    await ratelimit.clear_login_failures(body.email, ip)
    log.info("%s signed in from %s", user.email, ip)
    return LoginOut(access_token=create_staff_token(user.id, user.token_version),
                    user=MeOut.model_validate(user))


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser):
    return user


@router.get("/me/inboxes", response_model=list[InboxRef])
async def my_inboxes(user: CurrentUser, db: Db):
    """Names of the inboxes the caller can access, for filters."""
    return (await db.scalars(select(Inbox).where(inbox_filter(user, Inbox.id)).order_by(Inbox.name))).all()


@router.put("/me/availability", response_model=MeOut)
async def set_availability(body: AvailabilityIn, user: CurrentUser, db: Db):
    user.availability = body.availability
    await db.commit()
    await events.access_changed(user.id)
    if body.availability == "online":
        await process_queue()
    return user
