"""Reports. Admins only."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import Db, require_admin
from app.schemas.staff import ReportOut
from app.services.reports import build_report

router = APIRouter(prefix="/reports", tags=["reports"], dependencies=[Depends(require_admin)])


@router.get("", response_model=ReportOut)
async def get_report(db: Db, days: Annotated[int, Query(ge=1, le=90)] = 7):
    """Chats per agent and first response time for conversations of the last `days` days."""
    return await build_report(db, days)
