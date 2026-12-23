"""Staff management. Admins only."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, Db, require_admin
from app.core.errors import bad_request, conflict, not_found
from app.core.security import hash_password
from app.models import Inbox, InboxAgent, User
from app.realtime import events
from app.schemas.staff import AgentCreate, AgentOut, AgentUpdate, UserOut
from app.services.access import accessible_inbox_ids
from app.services.assignment import lock_assignments, process_queue, release_conversations

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_admin)])


def _to_out(user: User, inbox_ids: list[uuid.UUID]) -> AgentOut:
    return AgentOut(**UserOut.model_validate(user).model_dump(), inbox_ids=inbox_ids)


async def _set_inboxes(db: AsyncSession, user: User, inbox_ids: list[uuid.UUID]) -> None:
    wanted = set(inbox_ids)
    found = set(await db.scalars(select(Inbox.id).where(Inbox.id.in_(wanted))))
    if found != wanted:
        raise bad_request("One of the inboxes does not exist")
    await db.execute(delete(InboxAgent).where(InboxAgent.user_id == user.id))
    db.add_all(InboxAgent(inbox_id=i, user_id=user.id) for i in wanted)


async def _flush_unique_email(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError:
        raise conflict("Another account already uses this email") from None


async def _announce(user_id: uuid.UUID, released: list) -> None:
    await events.access_changed(user_id)
    for conversation, event in released:
        await events.conversation_updated(conversation)
        await events.message_created(conversation, event)
    await process_queue()


@router.get("", response_model=list[AgentOut])
async def list_agents(db: Db):
    users = (await db.scalars(select(User).order_by(User.role, User.name))).all()
    access: dict[uuid.UUID, list[uuid.UUID]] = {}
    for row in await db.scalars(select(InboxAgent)):
        access.setdefault(row.user_id, []).append(row.inbox_id)
    return [_to_out(user, access.get(user.id, [])) for user in users]


@router.post("", response_model=AgentOut, status_code=201)
async def create_agent(body: AgentCreate, db: Db):
    user = User(
        id=uuid.uuid4(), email=body.email, name=body.name, role=body.role,
        password_hash=hash_password(body.password), all_inboxes=body.all_inboxes or body.role == "admin",
        max_open_chats=body.max_open_chats,
    )
    db.add(user)
    await _flush_unique_email(db)
    await _set_inboxes(db, user, body.inbox_ids)
    await db.commit()
    return _to_out(user, body.inbox_ids)


@router.patch("/{user_id}", response_model=AgentOut)
async def update_agent(user_id: uuid.UUID, body: AgentUpdate, admin: CurrentUser, db: Db):
    await lock_assignments(db)
    user = await db.get(User, user_id, populate_existing=True)
    if user is None:
        raise not_found("Agent")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    inbox_ids = changes.pop("inbox_ids", None)
    password = changes.pop("password", None)
    if user.id == admin.id and changes.get("is_active") is False:
        raise bad_request("You cannot deactivate your own account")

    if password:
        user.password_hash = hash_password(password)
    if password or changes.get("is_active") is False:
        user.token_version += 1  # signs the user out everywhere
    for name, value in changes.items():
        setattr(user, name, value)
    if not user.is_active:
        user.availability = "offline"
    await _flush_unique_email(db)
    if inbox_ids is not None:
        await _set_inboxes(db, user, inbox_ids)
        await db.flush()

    kept = await accessible_inbox_ids(db, user) if user.is_active else set()
    released = await release_conversations(db, user, kept)
    current = await db.scalars(select(InboxAgent.inbox_id).where(InboxAgent.user_id == user.id))
    result = _to_out(user, list(current))
    await db.commit()
    await _announce(user.id, released)
    return result


@router.delete("/{user_id}", status_code=204)
async def delete_agent(user_id: uuid.UUID, admin: CurrentUser, db: Db):
    if user_id == admin.id:
        raise bad_request("You cannot delete your own account")
    await lock_assignments(db)
    user = await db.get(User, user_id, populate_existing=True)
    if user is None:
        raise not_found("Agent")
    released = await release_conversations(db, user)
    await db.execute(delete(User).where(User.id == user.id))
    await db.commit()
    await _announce(user_id, released)
