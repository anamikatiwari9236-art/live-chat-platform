"""Choosing a new password with a link that is sent by email."""
import asyncio
import os
import re
from unittest.mock import AsyncMock

import pytest
import redis
from fastapi import HTTPException

from app import worker
from app.api.auth import forgot_password
from app.core import ratelimit
from app.core.config import get_settings
from app.schemas.staff import ForgotPasswordIn
from tests.helpers import AGENT_PASSWORD, close_code

NEW_PASSWORD = "a-better-password-1"


async def ask(api, email: str, **options):
    return await api.call("POST", "/auth/forgot-password", json={"email": email}, **options)


async def choose(api, token: str, password: str = NEW_PASSWORD, **options):
    return await api.call("POST", "/auth/reset-password", json={"token": token, "password": password}, **options)


async def login(api, email: str, password: str) -> int:
    return (await api.call("POST", "/auth/login", json={"email": email, "password": password})).status_code


@pytest.fixture
def link_for(outbox):
    """Lets the worker send the email, and returns the token from the link in it."""
    def send(email: str) -> str:
        assert worker.send_password_reset.apply(args=[email]).get() == "sent"
        assert outbox[-1]["To"] == email
        address = re.escape(get_settings().public_api_url)
        return re.search(address + r"/reset-password#(\S+)", outbox[-1].get_content())[1]
    return send


async def test_asking_puts_the_job_on_the_broker(api):
    await ask(api, "Admin@Test.dev", expect=202)
    jobs = redis.Redis.from_url(os.environ["CELERY_BROKER_URL"], decode_responses=True).lrange("celery", 0, -1)
    assert len(jobs) == 1 and "admin@test.dev" in jobs[0]


async def test_nobody_learns_who_has_an_account(api, outbox):
    agent = await api.agent("Bob")
    await api.call("PATCH", f"/agents/{agent.id}", api.admin.token, json={"is_active": False}, expect=200)
    answers = [await ask(api, email) for email in ("admin@test.dev", "ghost@test.dev", agent.email)]
    assert {(a.status_code, a.text) for a in answers} == {(202, answers[0].text)}
    for email in ("ghost@test.dev", agent.email):
        assert worker.send_password_reset.apply(args=[email]).get() == "no account"
    assert outbox == []


async def test_a_link_sets_a_new_password_once(api, link_for, server_log):
    agent = await api.agent("Bob")
    token = link_for(agent.email)
    await choose(api, token, expect=204)
    assert await login(api, agent.email, AGENT_PASSWORD) == 401
    assert await login(api, agent.email, NEW_PASSWORD) == 200
    again = await choose(api, token, "yet-another-password", expect=400)
    assert "already used" in again.json()["detail"]
    assert await login(api, agent.email, NEW_PASSWORD) == 200
    log = server_log.read_text()
    assert token not in log and NEW_PASSWORD not in log


async def test_a_link_used_twice_at_the_same_moment_works_once(api, link_for):
    token = link_for("admin@test.dev")
    answers = await asyncio.gather(*(choose(api, token, f"password-number-{i}", on=i % 2) for i in range(6)))
    assert sorted(a.status_code for a in answers) == [204] + [400] * 5


async def test_a_new_password_ends_all_sessions(api, link_for):
    agent = await api.agent("Bob")
    async with api.staff_socket(agent, on=1) as socket:
        await choose(api, link_for(agent.email), expect=204)
        assert await close_code(socket) == 4401
    await api.call("GET", "/me", agent.token, expect=401)


@pytest.mark.parametrize("change", [
    {"password": "set-by-the-admin-1"}, {"is_active": False}, {"email": "new-address@test.dev"},
])
async def test_a_link_stops_working_when_an_admin_changes_the_account(api, link_for, change):
    agent = await api.agent("Bob")
    token = link_for(agent.email)
    await api.call("PATCH", f"/agents/{agent.id}", api.admin.token, json=change, expect=200)
    await choose(api, token, expect=400)


async def test_a_link_expires(api, link_for, monkeypatch):
    monkeypatch.setattr(get_settings(), "password_reset_minutes", -1)
    await choose(api, link_for("admin@test.dev"), expect=400)


async def test_a_link_is_not_a_session_and_a_session_is_not_a_link(api, link_for):
    await api.call("GET", "/me", link_for("admin@test.dev"), expect=401)
    for token in (api.admin.token, "garbage", ""):
        await choose(api, token, expect=400)


async def test_a_refused_password_does_not_use_up_the_link(api, link_for):
    token = link_for("admin@test.dev")
    await choose(api, token, "too-short", expect=422)
    await choose(api, token, expect=204)


async def test_a_new_password_ends_the_lock_after_wrong_ones(api, link_for):
    agent = await api.agent("Bob")
    assert [await login(api, agent.email, "wrong") for _ in range(6)] == [401] * 5 + [429]
    await choose(api, link_for(agent.email), expect=204)
    assert await login(api, agent.email, NEW_PASSWORD) == 200


async def test_nobody_can_fill_a_mailbox(api):
    for email in ("admin@test.dev", "ghost@test.dev"):  # the same for an address without an account
        answers = [await ask(api, email, on=i % 2) for i in range(6)]
        assert [a.status_code for a in answers] == [202] * 5 + [429]
        assert "retry-after" in answers[-1].headers


async def test_the_email_is_tried_again_after_a_failure(api, outbox):
    outbox.failures = 2
    worker.send_password_reset.apply(args=["admin@test.dev"])
    assert len(outbox) == 1


async def test_the_backend_can_send_the_link_without_a_worker(api, outbox, monkeypatch):
    """On Vercel there is no Celery worker, and the person who asked waits meanwhile."""
    monkeypatch.setattr(worker.celery_app.conf, "task_always_eager", True)
    monkeypatch.setattr(ratelimit, "enforce", AsyncMock())
    outbox.failures = 1
    for emails in (0, 1):  # the first one fails and is not tried again at once
        await forgot_password(ForgotPasswordIn(email="admin@test.dev"), "192.0.2.1")
        assert len(outbox) == emails


async def test_a_broken_queue_is_said_openly(monkeypatch):
    """For every address, so this does not tell who has an account either."""
    def broken(email):
        raise ConnectionError("no broker")

    monkeypatch.setattr(ratelimit, "enforce", AsyncMock())
    monkeypatch.setattr(worker.send_password_reset, "delay", broken)
    with pytest.raises(HTTPException) as refused:
        await forgot_password(ForgotPasswordIn(email="ghost@test.dev"), "192.0.2.1")
    assert refused.value.status_code == 503
