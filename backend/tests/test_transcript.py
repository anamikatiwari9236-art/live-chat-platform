import os
import ssl
import uuid
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from unittest import mock

import pytest
import redis

from app import worker
from app.services.transcripts import enqueue_transcript


@pytest.fixture
def outbox(monkeypatch):
    """Replaces the mail server. Set outbox.failures to make the next sends fail."""
    class Outbox(list):
        failures = 0

    box = Outbox()

    def deliver(email):
        if box.failures:
            box.failures -= 1
            raise ConnectionRefusedError("mail server down")
        box.append(email)

    monkeypatch.setattr(worker, "deliver", deliver)
    return box


async def resolved_chat(api, sql) -> str:
    """A resolved chat with an email address; returns the transcript id."""
    inbox = await api.inbox()
    form = await api.call("PUT", f"/inboxes/{inbox['id']}/prechat-form", api.admin.token, expect=200,
                          json={"enabled": True, "fields": [{"label": "Email", "type": "email"}]})
    chat = await api.chat(inbox, {form.json()["fields"][0]["id"]: "v@test.dev"})
    await api.reply(api.admin, chat.id, "Your order shipped", expect=201)
    await api.reply(api.admin, chat.id, "difficult customer", json={"kind": "note"}, expect=201)
    await api.set_status(api.admin, chat.id, "resolved", expect=200)
    rows = sql("SELECT id FROM transcripts WHERE conversation_id = %s", chat.id)
    assert len(rows) == 1
    return str(rows[0][0])


async def test_resolving_puts_the_job_on_the_broker(api, sql):
    """Uses the real broker: a failed enqueue is only logged, so nothing else would notice."""
    transcript_id = await resolved_chat(api, sql)
    jobs = redis.Redis.from_url(os.environ["CELERY_BROKER_URL"], decode_responses=True).lrange("celery", 0, -1)
    assert len(jobs) == 1 and transcript_id in jobs[0]


async def test_transcript_is_sent_once_without_internal_notes(api, sql, outbox):
    transcript_id = await resolved_chat(api, sql)
    assert worker.send_transcript.apply(args=[transcript_id]).get() == "sent"
    assert worker.send_transcript.apply(args=[transcript_id]).get() == "already handled"
    assert len(outbox) == 1
    text = outbox[0].get_content()
    assert outbox[0]["To"] == "v@test.dev" and "Your order shipped" in text
    assert parsedate_to_datetime(outbox[0]["Date"])
    assert "difficult customer" not in text and "resolved the conversation" not in text


async def test_transcript_is_retried_after_a_failure(api, sql, outbox):
    transcript_id = await resolved_chat(api, sql)
    outbox.failures = 2
    worker.send_transcript.apply(args=[transcript_id])
    assert len(outbox) == 1
    assert sql("SELECT status, attempts FROM transcripts") == [("sent", 3)]


async def test_transcript_gives_up_eventually(api, sql, outbox, caplog):
    transcript_id = await resolved_chat(api, sql)
    outbox.failures = 100
    worker.send_transcript.apply(args=[transcript_id])
    assert outbox == []
    assert sql("SELECT status, attempts FROM transcripts") == [("failed", 6)]
    assert f"Transcript {transcript_id} given up after 6 attempts" in caplog.text


async def test_the_backend_can_send_without_a_worker(api, sql, outbox, monkeypatch):
    """On Vercel there is no Celery worker. A failed email waits for the sweep instead of being tried again at once."""
    monkeypatch.setattr(worker.celery_app.conf, "task_always_eager", True)
    transcript_id = uuid.UUID(await resolved_chat(api, sql))
    outbox.failures = 1
    await enqueue_transcript(transcript_id)
    assert sql("SELECT status, attempts FROM transcripts") == [("pending", 1)]
    await enqueue_transcript(transcript_id)
    assert sql("SELECT status, attempts FROM transcripts") == [("sent", 2)] and len(outbox) == 1


async def test_no_transcript_without_an_email(api, sql):
    chat = await api.chat(await api.inbox())
    await api.set_status(api.admin, chat.id, "resolved", expect=200)
    assert sql("SELECT count(*) FROM transcripts") == [(0,)]


def test_the_password_is_sent_only_after_checking_the_mail_server():
    """Without a context, starttls() accepts any certificate, also one of an impostor."""
    with mock.patch.object(worker.smtplib, "SMTP") as smtp, \
            mock.patch.multiple(worker.settings, smtp_user="shop", smtp_password="secret"):
        worker.deliver(EmailMessage())
    server = smtp.return_value.__enter__.return_value
    assert [name for name, _, _ in server.method_calls] == ["starttls", "login", "send_message"]
    context = server.starttls.call_args.kwargs["context"]
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
