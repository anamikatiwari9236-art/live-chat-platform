"""Celery worker: emails a transcript when a conversation is resolved, and links for a new password."""
import logging
import smtplib
import ssl
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from functools import lru_cache

from celery import Celery
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_reset_token
from app.models import Conversation, Inbox, Message, Transcript, User

log = logging.getLogger(__name__)
settings = get_settings()
celery_app = Celery("livechat", broker=settings.celery_broker_url)
celery_app.conf.update(
    task_ignore_result=True,
    task_always_eager=settings.celery_task_always_eager,
    task_acks_late=True,  # a job is redelivered if the worker dies while running it
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 600, "socket_timeout": 5, "socket_connect_timeout": 2},
    task_publish_retry_policy={"max_retries": 1, "interval_start": 0.1},
)


@lru_cache
def _engine():
    return create_engine(settings.database_url, pool_pre_ping=True, pool_size=2, hide_parameters=True)


def build_email(to: str, subject: str, lines: list[str], message_id: uuid.UUID | str) -> EmailMessage:
    email = EmailMessage()
    # Collapse whitespace: a line break in a header value is not allowed.
    email["Subject"] = " ".join(subject.split())
    email["From"] = settings.smtp_from
    email["To"] = to
    email["Date"] = datetime.now(timezone.utc)
    email["Message-ID"] = f"<{message_id}@livechat>"  # the same for every attempt
    email.set_content("\n".join(lines))
    return email


def transcript_email(transcript: Transcript, inbox_name: str, messages: list[Message]) -> EmailMessage:
    lines = [f"Here is a copy of your conversation with {inbox_name}.", ""]
    for m in messages:
        lines.append(f"[{m.created_at:%Y-%m-%d %H:%M} UTC] {m.sender_name or 'Support'}: {m.body}")
    return build_email(transcript.to_email, f"Your conversation with {inbox_name}", lines, transcript.id)


def deliver(email: EmailMessage) -> None:
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_user:
            # Without a context, Python accepts any certificate, also one of an impostor.
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(email)


@celery_app.task(bind=True, max_retries=None)
def send_transcript(self, transcript_id: str) -> str:
    """Send one transcript at most once per resolution.

    The row stays locked while sending, so a second copy of the job skips it. The remaining
    risk is a crash after the mail server accepts the email and before the commit.
    """
    with Session(_engine()) as db:
        transcript = db.scalar(
            select(Transcript)
            .where(Transcript.id == uuid.UUID(transcript_id), Transcript.status == "pending")
            .with_for_update(skip_locked=True)
        )
        if transcript is None:
            return "already handled"
        conversation = db.get(Conversation, transcript.conversation_id)
        inbox = db.get(Inbox, conversation.inbox_id)
        messages = list(db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id, Message.kind == "message",
                   Message.seq <= transcript.up_to_seq)
            .order_by(Message.seq)
        ))
        transcript.attempts += 1
        try:
            deliver(transcript_email(transcript, inbox.name, messages))
        except (OSError, smtplib.SMTPException) as error:
            transcript.last_error = str(error)[:500]
            attempts = transcript.attempts
            if attempts >= settings.transcript_max_attempts:
                transcript.status = "failed"
                db.commit()
                log.error("Transcript %s given up after %d attempts: %s", transcript_id, attempts, error)
                return "failed"
            db.commit()
            if celery_app.conf.task_always_eager:  # nobody can wait here; the sweep tries again
                log.warning("Transcript %s not sent, attempt %d: %s", transcript_id, attempts, error)
                return "pending"
            raise self.retry(exc=error, countdown=min(5 * 2 ** (attempts - 1), 300))
        transcript.status = "sent"
        transcript.sent_at = datetime.now(timezone.utc)
        transcript.last_error = ""
        db.commit()
        return "sent"


@celery_app.task(bind=True, max_retries=3, default_retry_delay=10)
def send_password_reset(self, email: str) -> str:
    """Email a link for choosing a new password, if the address has an active account.

    Unlike a transcript, the job is not stored first: if it gets lost, the person asks again.
    """
    with Session(_engine()) as db:
        user = db.scalar(select(User).where(User.email == email, User.is_active))
    if user is None:
        log.info("No password link for %s: no active account", email)
        return "no account"
    # The address comes from the settings. The one in the request could be forged, and the link
    # would then lead to a stranger. What follows the # is never sent to a server or logged.
    link = f"{settings.public_api_url}/reset-password#{create_reset_token(user.email, user.token_version)}"
    lines = [
        f"Hello {user.name},", "",
        "Someone asked for a new password for your Live Chat account. To choose one, open this link:", "",
        link, "",
        f"It works once, for {settings.password_reset_minutes} minutes.",
        "If it was not you, ignore this email. Your password stays the same.",
    ]
    try:
        deliver(build_email(user.email, "Choose a new password", lines, self.request.id))
    except (OSError, smtplib.SMTPException) as error:
        log.warning("Password link for %s not sent: %s", email, error)
        if celery_app.conf.task_always_eager:  # nobody can wait here; the person asks again
            return "not sent"
        raise self.retry(exc=error)
    return "sent"
