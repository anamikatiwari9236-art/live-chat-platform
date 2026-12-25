"""Input that no browser sends gets a clear refusal, never a server error."""
import json
import uuid

import pytest

from tests.helpers import AGENT_PASSWORD, ORIGIN


async def send(api, method, path, body, token=None):
    """httpx refuses to write half an emoji or NaN, so the JSON text is made here."""
    headers = {"Content-Type": "application/json", "Origin": ORIGIN}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return await api.clients[0].request(method, "/api" + path, content=json.dumps(body), headers=headers)


@pytest.mark.parametrize("text", ["a\x00b", "a\ud83db"], ids=["nul", "half-an-emoji"])
async def test_text_that_postgresql_cannot_store(api, text):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    shop = {"name": "Shop", "website_url": ORIGIN, "allowed_origins": [ORIGIN]}
    form = f"/inboxes/{inbox['id']}/prechat-form"
    question = {"label": "Topic", "type": "dropdown", "options": ["Sales"]}
    person = {"email": "eve@test.dev", "name": "Eve", "password": AGENT_PASSWORD}
    as_admin = [
        ("POST", "/inboxes", {**shop, "name": text}),
        ("POST", "/inboxes", {**shop, "greeting": text}),
        ("PUT", f"/inboxes/{inbox['id']}", {**shop, "website_url": f"{ORIGIN}/{text}"}),
        ("PUT", form, {"enabled": True, "fields": [{**question, "label": text}]}),
        ("PUT", form, {"enabled": True, "fields": [{**question, "options": ["Sales", text]}]}),
        ("POST", "/agents", {**person, "name": text}),
        ("POST", "/agents", {**person, "password": text * 5}),
        ("POST", f"/conversations/{chat.id}/messages", {"client_id": str(uuid.uuid4()), "body": text}),
        ("POST", f"/conversations/{chat.id}/transfer", {"target_id": bob.id, "note": text}),
    ]
    as_visitor = [
        ("POST", "/auth/login", {"email": bob.email, "password": text}),
        ("POST", "/widget/sessions", {"widget_key": text}),
        ("POST", "/widget/sessions", {"widget_key": inbox["widget_key"], "page_url": text}),
        ("POST", "/widget/conversations", {"answers": {str(uuid.uuid4()): text}}),
    ]
    answers = {}
    for token, requests in ((api.admin.token, as_admin), (chat.token, as_visitor)):
        for number, (method, path, body) in enumerate(requests):
            response = await send(api, method, path, body, token)
            answers[f"{method} {path} #{number}"] = response.status_code
    assert set(answers.values()) == {422}, answers


async def test_widget_key_in_the_address(api):
    await api.call("GET", "/widget/config?key=a%00b", origin=ORIGIN, expect=422)


async def test_refusal_does_not_repeat_what_was_sent(api):
    """It may be a password, and a number such as NaN cannot be written into an answer at all."""
    person = {"email": "eve@test.dev", "name": "Eve", "password": "too-short", "max_open_chats": float("nan")}
    response = await send(api, "POST", "/agents", person, api.admin.token)
    assert response.status_code == 422
    problems = response.json()["detail"]
    assert [p["loc"] for p in problems] == [["body", "password"], ["body", "max_open_chats"]]
    assert "too-short" not in response.text
