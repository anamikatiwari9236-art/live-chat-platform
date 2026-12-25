"""Canned replies: ready-made answers. Everybody on the team can use them, admins write them."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Db, current_user, require_admin
from app.core.errors import conflict, not_found
from app.models import CannedReply
from app.schemas.staff import CannedReplyIn, CannedReplyOut

router = APIRouter(prefix="/canned-replies", tags=["canned replies"], dependencies=[Depends(current_user)])
admins_only = [Depends(require_admin)]


async def _get(db: AsyncSession, reply_id: uuid.UUID) -> CannedReply:
    """Locks the row, so that a change and a deletion at the same moment cannot collide."""
    reply = await db.get(CannedReply, reply_id, with_for_update=True)
    if reply is None:
        raise not_found("Canned reply")
    return reply


async def _commit_unique_title(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError:
        raise conflict("Another canned reply already has this title") from None


@router.get("", response_model=list[CannedReplyOut])
async def list_replies(db: Db):
    return (await db.scalars(select(CannedReply).order_by(func.lower(CannedReply.title)))).all()


@router.post("", response_model=CannedReplyOut, status_code=201, dependencies=admins_only)
async def create_reply(body: CannedReplyIn, db: Db):
    reply = CannedReply(id=uuid.uuid4(), **body.model_dump())
    db.add(reply)
    await _commit_unique_title(db)
    return reply


@router.put("/{reply_id}", response_model=CannedReplyOut, dependencies=admins_only)
async def update_reply(reply_id: uuid.UUID, body: CannedReplyIn, db: Db):
    reply = await _get(db, reply_id)
    reply.title, reply.body = body.title, body.body
    await _commit_unique_title(db)
    return reply


@router.delete("/{reply_id}", status_code=204, dependencies=admins_only)
async def delete_reply(reply_id: uuid.UUID, db: Db):
    await db.delete(await _get(db, reply_id))
    await db.commit()
