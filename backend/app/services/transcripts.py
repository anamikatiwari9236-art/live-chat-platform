"""Hand transcript emails to the Celery worker."""
import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.core.db import SessionLocal
from app.models import Transcript
from app.worker import send_transcript

log = logging.getLogger(__name__)


async def enqueue_transcript(transcript_id: uuid.UUID) -> None:
    """Queue the job. On failure the row stays pending and the sweep queues it later."""
    try:
        await asyncio.to_thread(send_transcript.delay, str(transcript_id))
    except Exception:  # Celery raises different errors per broker problem
        log.warning("Could not queue transcript %s, it will be retried", transcript_id)


async def requeue_stale_transcripts() -> None:
    """Queue again anything still pending after the worker's own retries (about 155 s) are over."""
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        # A single UPDATE claims the rows, so two instances never queue the same one.
        ids = await db.scalars(
            update(Transcript)
            .where(Transcript.status == "pending", Transcript.queued_at < now - timedelta(minutes=3))
            .values(queued_at=now)
            .returning(Transcript.id)
        )
        stale = ids.all()
        await db.commit()
    for transcript_id in stale:
        await enqueue_transcript(transcript_id)
