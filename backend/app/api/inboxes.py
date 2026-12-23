"""Inbox settings and the pre-chat form builder. Admins only."""
import html
import secrets
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import Db, require_admin
from app.core.config import get_settings
from app.core.errors import bad_request, not_found
from app.models import Inbox, PrechatField
from app.schemas.staff import InboxIn, InboxOut, PrechatFieldOut, PrechatFormIn, PrechatFormOut
from app.services.assignment import process_queue

router = APIRouter(prefix="/inboxes", tags=["inboxes"], dependencies=[Depends(require_admin)])


def _to_out(inbox: Inbox) -> InboxOut:
    s = get_settings()
    snippet = (
        f'<script src="{html.escape(s.public_widget_url)}/widget.js" '
        f'data-widget-key="{html.escape(inbox.widget_key)}" '
        f'data-api-url="{html.escape(s.public_api_url)}" async></script>'
    )
    columns = {name: getattr(inbox, name) for name in InboxOut.model_fields if name != "snippet"}
    return InboxOut(**columns, snippet=snippet)


def _form_out(inbox: Inbox) -> PrechatFormOut:
    return PrechatFormOut(enabled=inbox.prechat_enabled,
                          fields=[PrechatFieldOut.model_validate(f) for f in inbox.fields])


async def _get(db: AsyncSession, inbox_id: uuid.UUID, with_fields: bool = False) -> Inbox:
    query = select(Inbox).where(Inbox.id == inbox_id)
    if with_fields:
        query = query.options(selectinload(Inbox.fields)).with_for_update()
    inbox = await db.scalar(query)
    if inbox is None:
        raise not_found("Inbox")
    return inbox


@router.get("", response_model=list[InboxOut])
async def list_inboxes(db: Db):
    return [_to_out(i) for i in await db.scalars(select(Inbox).order_by(Inbox.created_at))]


@router.post("", response_model=InboxOut, status_code=201)
async def create_inbox(body: InboxIn, db: Db):
    inbox = Inbox(id=uuid.uuid4(), widget_key=secrets.token_urlsafe(24), prechat_enabled=False,
                  **body.model_dump())
    db.add(inbox)
    await db.commit()
    return _to_out(inbox)


@router.put("/{inbox_id}", response_model=InboxOut)
async def update_inbox(inbox_id: uuid.UUID, body: InboxIn, db: Db):
    inbox = await _get(db, inbox_id)
    for name, value in body.model_dump().items():
        setattr(inbox, name, value)
    result = _to_out(inbox)
    await db.commit()
    await process_queue()  # auto-assignment may just have been turned on
    return result


@router.get("/{inbox_id}/prechat-form", response_model=PrechatFormOut)
async def get_form(inbox_id: uuid.UUID, db: Db):
    return _form_out(await _get(db, inbox_id, with_fields=True))


@router.put("/{inbox_id}/prechat-form", response_model=PrechatFormOut)
async def save_form(inbox_id: uuid.UUID, body: PrechatFormIn, db: Db):
    """Replace the whole form: adding, removing, reordering and editing are one operation."""
    inbox = await _get(db, inbox_id, with_fields=True)
    existing = {field.id: field for field in inbox.fields}
    sent_ids = [f.id for f in body.fields if f.id]
    if len(sent_ids) != len(set(sent_ids)) or not set(sent_ids) <= existing.keys():
        raise bad_request("A field id is repeated or does not belong to this form")
    fields = []
    for position, item in enumerate(body.fields):
        field = existing.get(item.id) or PrechatField(id=uuid.uuid4())
        field.position = position
        field.label, field.type = item.label, item.type
        field.required, field.options = item.required, item.options
        fields.append(field)
    inbox.fields = fields
    inbox.prechat_enabled = body.enabled
    result = _form_out(inbox)
    await db.commit()
    return result
