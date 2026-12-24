"""The log has to help when something goes wrong, and must not hold secrets or what people write."""
import asyncio
import logging
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api import middleware
from app.api.middleware import RequestLogMiddleware
from app.core.db import engine
from tests.helpers import ORIGIN


@pytest.fixture
def written(server_log):
    async def wait_for(*parts: str) -> str:
        """The first line with all these parts. An answer can arrive just before its line is written."""
        async with asyncio.timeout(5):
            while True:
                for line in server_log.read_text().splitlines():
                    if all(part in line for part in parts):
                        return line
                await asyncio.sleep(0.05)
    return wait_for


async def test_a_request_is_logged_without_its_query(api, server_log, written):
    page, secret = uuid.uuid4().hex, uuid.uuid4().hex
    await api.call("GET", f"/{page}?key={secret}", expect=404)
    line = await written(page)
    assert " INFO app.api.middleware: GET " in line and " 404 in " in line and line.endswith(" ms")
    assert secret not in server_log.read_text()


async def test_an_address_cannot_start_a_false_line(api, server_log, written):
    false_line = f"FALSE-{uuid.uuid4().hex}"
    await api.call("GET", f"/x%0A{false_line}", expect=404)
    assert "x%0AFALSE" in await written(false_line)
    assert f"\n{false_line}" not in server_log.read_text()


async def test_a_request_that_crashes_is_a_warning(caplog):
    async def crash(scope, receive, send):
        raise RuntimeError("bug")

    caplog.set_level(logging.INFO)
    with pytest.raises(RuntimeError):
        await RequestLogMiddleware(crash)({"type": "http", "method": "GET", "path": "/api/x"}, None, None)
    assert [(r.levelname, r.message[:14]) for r in caplog.records] == [("WARNING", "GET /api/x 500")]


async def test_work_after_the_answer_is_not_part_of_the_request_time(caplog, monkeypatch):
    async def answer_then_work(scope, receive, send):
        await send({"type": "http.response.start", "status": 201})
        await send({"type": "http.response.body"})
        await asyncio.sleep(0.2)

    async def send(message):
        pass

    caplog.set_level(logging.INFO)
    monkeypatch.setattr(middleware, "SLOW_SECONDS", 0.1)
    await RequestLogMiddleware(answer_then_work)({"type": "http", "method": "POST", "path": "/api/x"}, None, send)
    assert [(r.levelname, r.message[:15]) for r in caplog.records] == [("INFO", "POST /api/x 201")]


async def test_failed_sign_ins_are_logged_without_the_password(api, server_log, written):
    email, password = f"{uuid.uuid4().hex}@test.dev", f"guess-{uuid.uuid4().hex}"
    for _ in range(6):
        await api.call("POST", "/auth/login", json={"email": email, "password": password})
    assert " WARNING " in await written("Sign-in failed", email)
    assert " WARNING " in await written("Sign-in refused", email)
    assert password not in server_log.read_text()


async def test_a_refused_website_is_logged(api, written):
    inbox = await api.inbox(f"Shop {uuid.uuid4().hex}")
    await api.call("GET", "/widget/config", params={"key": inbox["widget_key"]}, origin="https://evil.test", expect=403)
    assert "'https://evil.test' is not an allowed origin" in await written("WARNING", inbox["name"])


async def test_a_flood_is_logged_once(api, server_log, written):
    chat = await api.chat(await api.inbox())
    before = server_log.read_text().count("Rate limit message reached")
    answers = [await api.call("POST", f"/widget/conversations/{chat.id}/messages", chat.token, origin=ORIGIN,
                              json={"client_id": str(uuid.uuid4()), "body": "hi"}) for _ in range(24)]
    assert [a.status_code for a in answers].count(429) >= 2
    await written("Rate limit message reached")
    assert server_log.read_text().count("Rate limit message reached") == before + 1


async def test_a_database_error_does_not_show_the_values(api):
    with pytest.raises(DBAPIError) as caught:
        async with engine.connect() as db:
            await db.execute(text("SELECT 1 / 0, CAST(:body AS text)"), {"body": "private words"})
    await engine.dispose()
    assert "division by zero" in str(caught.value) and "private words" not in str(caught.value)


async def test_debug_shows_the_way_of_a_message_but_not_its_text(api, server_log, written):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    words, client_id = f"private-{uuid.uuid4().hex}", str(uuid.uuid4())
    async with api.staff_socket(bob, on=1) as staff, api.visitor_socket(chat, on=0) as visitor:
        await visitor.say(words, client_id)
        await visitor.say(words, client_id)
        await staff.wait_for("message.created", conversation_id=chat.id, body=words)
    await written("Assigned conversation", chat.id, "'Bob'")
    await written("Visitor connected", chat.id)
    await written("Staff connected", bob.id)
    await written("Stored message", chat.id)
    await written("sent again, not stored twice", chat.id)
    await written("Published message.created", chat.id)
    await written("Received message.created", chat.id, "sent to 1 staff and 0 visitor sockets")  # instance 2
    await written("Received message.created", chat.id, "sent to 0 staff and 1 visitor sockets")  # instance 1
    log = server_log.read_text()
    for secret in (words, chat.token, bob.token, "--- Logging error ---"):
        assert secret not in log
