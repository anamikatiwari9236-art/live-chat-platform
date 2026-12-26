"""Sign-in, password reset, and what signed-in people see and set about themselves."""
import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import select, update

from app.api.deps import CurrentUser, Db, client_ip
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import bad_request
from app.core.security import create_staff_token, hash_password_async, read_reset_token, verify_password
from app.models import Inbox, User
from app.realtime import events
from app.schemas.staff import (
    AvailabilityIn, ForgotPasswordIn, InboxRef, LoginIn, LoginOut, MeOut, ResetPasswordIn,
)
from app.services.access import inbox_filter
from app.services.assignment import process_queue
from app.worker import send_password_reset

router = APIRouter(tags=["auth"])
log = logging.getLogger(__name__)


async def limited_ip(request: Request) -> str:
    """The address of the caller. All routes that work without signing in share one limit."""
    ip = client_ip(request.headers, request.client)
    await ratelimit.enforce("login", ip, get_settings().login_per_minute_per_ip, 60)
    return ip


LimitedIp = Annotated[str, Depends(limited_ip)]


@router.post("/auth/login", response_model=LoginOut)
async def login(body: LoginIn, ip: LimitedIp, db: Db):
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


@router.post("/auth/forgot-password", status_code=202)
async def forgot_password(body: ForgotPasswordIn, ip: LimitedIp):
    """Ask for an email with a link. Only the worker looks for the account, so neither the answer
    nor the time it takes tells a stranger who has one."""
    await ratelimit.enforce(
        "password-email", body.email, get_settings().password_emails_per_hour, 3600,
        "You asked for this address several times. Look for the email, or try again in an hour.",
    )
    try:
        await asyncio.to_thread(send_password_reset.delay, body.email)
    except Exception:  # Celery raises different errors per broker problem
        log.warning("Could not queue a password link for %s", body.email)
        raise HTTPException(503, "Emails cannot be sent right now, please try again later") from None
    log.info("Password link asked for %s from %s", body.email, ip)


@router.post("/auth/reset-password", status_code=204)
async def reset_password(body: ResetPasswordIn, ip: LimitedIp, db: Db):
    """Set a new password with the token from the link. This ends all sessions of the account."""
    claims = read_reset_token(body.token)
    user_id = None
    if claims:
        # One statement checks and changes the version, so a link never works twice, not even
        # when it is used twice at the same moment.
        user_id = await db.scalar(
            update(User)
            .where(User.email == claims["sub"], User.token_version == claims["ver"], User.is_active)
            .values(password_hash=await hash_password_async(body.password), token_version=User.token_version + 1)
            .returning(User.id)
        )
        await db.commit()
    if user_id is None:
        log.warning("Password link refused from %s", ip)
        raise bad_request("This link has expired or was already used. Please ask for a new one.")
    await events.access_changed(user_id)
    await ratelimit.clear_login_failures(claims["sub"], ip)
    log.info("%s chose a new password from %s", claims["sub"], ip)


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser):
    return user


@router.get("/me/inboxes", response_model=list[InboxRef])
async def my_inboxes(user: CurrentUser, db: Db):
    """Names of the inboxes the caller can access, for filters."""
    return (await db.scalars(select(Inbox).where(inbox_filter(user, Inbox.id)).order_by(Inbox.name))).all()


@router.put("/me/availability", response_model=MeOut)
async def set_availability(body: AvailabilityIn, user: CurrentUser, db: Db, after_answer: BackgroundTasks):
    user.availability = body.availability
    await db.commit()
    await events.access_changed(user.id)
    if body.availability == "online":
        after_answer.add_task(process_queue)
    return user
