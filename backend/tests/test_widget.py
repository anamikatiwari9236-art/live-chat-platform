import pytest

from app.core.config import get_settings
from tests.helpers import ORIGIN, close_code


async def save_form(api, inbox, enabled, *fields):
    response = await api.call("PUT", f"/inboxes/{inbox['id']}/prechat-form", api.admin.token,
                              json={"enabled": enabled, "fields": list(fields)}, expect=200)
    return response.json()["fields"]


async def get_config(api, inbox, origin=ORIGIN, **kwargs):
    return await api.call("GET", f"/widget/config?key={inbox['widget_key']}", origin=origin, **kwargs)


@pytest.mark.parametrize("origin", [None, "null", "https://evil.test", "http://shop.test", "https://shop.test.evil.test"])
async def test_other_origins_are_rejected_by_the_server(api, origin):
    inbox = await api.inbox()
    chat = await api.chat(inbox)
    response = await get_config(api, inbox, origin, expect=403)
    assert "access-control-allow-origin" not in response.headers
    await api.call("POST", "/widget/sessions", origin=origin, json={"widget_key": inbox["widget_key"]}, expect=403)
    await api.call("GET", f"/widget/conversations/{chat.id}", chat.token, origin=origin, expect=403)
    async with api.raw_socket("/ws/visitor", {"token": chat.token, "conversation_id": chat.id}, origin=origin) as s:
        assert await close_code(s) == 4403


async def test_allowed_origin_gets_cors_header(api):
    response = await get_config(api, await api.inbox(), expect=200)
    assert response.headers["access-control-allow-origin"] == ORIGIN


async def test_both_text_boxes_get_the_message_limit_from_the_server(api):
    limit = get_settings().max_message_length
    assert (await get_config(api, await api.inbox(), expect=200)).json()["max_message_length"] == limit
    assert (await api.call("GET", "/me", api.admin.token, expect=200)).json()["max_message_length"] == limit


async def test_disabled_inbox_cannot_start_chats(api):
    inbox = await api.inbox()
    token = await api.visitor(inbox)
    settings = {k: inbox[k] for k in ("name", "website_url", "allowed_origins")}
    await api.call("PUT", f"/inboxes/{inbox['id']}", api.admin.token, json={**settings, "is_enabled": False}, expect=200)
    assert (await get_config(api, inbox)).json()["enabled"] is False
    await api.start(token, expect=403)
    await api.call("POST", "/widget/sessions", origin=ORIGIN, json={"widget_key": inbox["widget_key"]}, expect=403)


async def test_widget_shows_form_changes_at_once(api):
    inbox = await api.inbox()
    name, email = await save_form(api, inbox, True, {"label": "Name", "type": "text", "required": True},
                                  {"label": "Email", "type": "email"})
    topic = {"label": "Topic", "type": "dropdown", "options": ["Sales", "Help"]}
    await save_form(api, inbox, True, topic, {**name, "label": "Full name"})
    fields = (await get_config(api, inbox, on=1)).json()["fields"]
    assert [f["label"] for f in fields] == ["Topic", "Full name"]
    assert fields[1]["id"] == name["id"]
    await save_form(api, inbox, False, topic)
    config = (await get_config(api, inbox)).json()
    assert config["prechat_enabled"] is False and config["fields"] == []


async def test_answers_are_validated_and_shown_to_staff(api):
    inbox = await api.inbox()
    name, email = await save_form(api, inbox, True, {"label": "Name", "type": "text", "required": True},
                                  {"label": "Email", "type": "email"})
    token = await api.visitor(inbox)
    error = (await api.start(token, {email["id"]: "not-an-email"}, expect=422))["detail"]
    assert error["fields"] == {name["id"]: "Name is required", email["id"]: "Email must be a valid email address"}

    markup = "<script>alert(1)</script>"
    chat = await api.start(token, {name["id"]: markup, email["id"]: "v@test.dev"})
    detail = await api.conversation(chat["id"])
    assert detail["prechat_answers"][0] == {"label": "Name", "type": "text", "value": markup}
    assert detail["visitor_email"] == "v@test.dev"


async def test_widget_key_and_visitor_token_open_no_staff_api(api):
    inbox = await api.inbox()
    chat = await api.chat(inbox)
    for token in (inbox["widget_key"], chat.token):
        for path in ("/me", "/conversations", "/agents", "/canned-replies", f"/conversations/{chat.id}"):
            await api.call("GET", path, token, expect=401)
        async with api.raw_socket("/ws/staff", {"token": token}) as socket:
            assert await close_code(socket) == 4401
    await api.call("GET", f"/widget/conversations/{chat.id}", api.admin.token, origin=ORIGIN, expect=401)


async def test_visitor_cannot_reach_another_visitors_chat(api):
    inbox = await api.inbox()
    alice, mallory = await api.chat(inbox), await api.chat(inbox)
    path = f"/widget/conversations/{alice.id}"
    await api.call("GET", path, mallory.token, origin=ORIGIN, expect=404)
    await api.call("GET", path + "/messages", mallory.token, origin=ORIGIN, expect=404)
    await api.call("POST", path + "/messages", mallory.token, origin=ORIGIN, expect=404,
                   json={"client_id": alice.id, "body": "hi"})
    async with api.raw_socket("/ws/visitor", {"token": mallory.token, "conversation_id": alice.id}, origin=ORIGIN) as s:
        assert await close_code(s) == 4404


async def test_visitor_never_sees_events_or_notes(api):
    inbox = await api.inbox()
    await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as socket:
        await api.reply(api.admin, chat.id, "internal", json={"kind": "note"}, expect=201)
        await api.reply(api.admin, chat.id, "public", expect=201)
        frames = await socket.drain()
    assert "public" in str(frames)
    assert "internal" not in str(frames) and "started replying" not in str(frames)
    history = await api.call("GET", f"/widget/conversations/{chat.id}/messages", chat.token, origin=ORIGIN, expect=200)
    assert [m["body"] for m in history.json()] == ["public"]
    assert "sender_id" not in history.json()[0]
