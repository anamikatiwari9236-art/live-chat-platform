from tests.helpers import ORIGIN


async def test_transfer_updates_both_dashboards_and_timeline(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    cat = await api.agent("Cat", inbox)
    async with api.staff_socket(bob, on=0) as bob_socket, api.staff_socket(cat, on=1) as cat_socket:
        await api.transfer(bob, chat.id, cat, note="Needs a refund", expect=200)
        for socket in (bob_socket, cat_socket):
            update = await socket.wait_for("conversation.updated", id=chat.id)
            assert update["assignee"]["name"] == "Cat"
        assert (await cat_socket.wait_for("message.created", kind="note"))["body"] == "Needs a refund"
    event, note = (await api.timeline(chat.id))[-2:]
    assert (event["event_type"], event["body"]) == ("transferred", "Bob transferred from Bob to Cat")
    assert (note["kind"], note["sender_name"]) == ("note", "Bob")


async def test_transfer_to_admin(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    await api.transfer(bob, chat.id, api.admin, expect=200)
    assert await api.assignee(chat.id) == "Ada Admin"


async def test_transfer_to_someone_without_access_is_rejected(api):
    inbox = await api.inbox("A")
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    outsider = await api.agent("Out", await api.inbox("B"))
    response = await api.transfer(bob, chat.id, outsider, expect=400)
    assert "does not have access" in response.json()["detail"]
    assert await api.assignee(chat.id) == "Bob"
    targets = (await api.call("GET", f"/conversations/{chat.id}/transfer-targets", bob.token, expect=200)).json()
    assert {t["name"] for t in targets} == {"Bob", "Ada Admin"}


async def test_transfer_to_inactive_agent_is_rejected(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    gone = await api.agent("Gone", inbox)
    await api.call("PATCH", f"/agents/{gone.id}", api.admin.token, json={"is_active": False}, expect=200)
    await api.transfer(bob, chat.id, gone, expect=404)


async def test_resolve_and_reopen(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor:
        await api.set_status(bob, chat.id, "resolved", expect=200)
        await visitor.wait_for("conversation.status", status="resolved")
    await api.reply(bob, chat.id, "too late", expect=409)
    await api.set_status(bob, chat.id, "resolved", expect=200)  # repeated: no second event
    await api.set_status(bob, chat.id, "open", expect=200)
    assert [m["event_type"] for m in await api.timeline(chat.id)] == ["assigned", "resolved", "reopened"]


async def test_cannot_reopen_when_visitor_started_a_newer_chat(api):
    inbox = await api.inbox()
    chat = await api.chat(inbox)
    await api.set_status(api.admin, chat.id, "resolved", expect=200)
    newer = await api.start(chat.token)
    assert newer["id"] != chat.id
    await api.set_status(api.admin, chat.id, "open", expect=409)


async def test_visitor_cannot_write_to_a_resolved_chat(api):
    chat = await api.chat(await api.inbox())
    await api.set_status(api.admin, chat.id, "resolved", expect=200)
    await api.call("POST", f"/widget/conversations/{chat.id}/messages", chat.token, origin=ORIGIN,
                   json={"client_id": chat.id, "body": "hi"}, expect=409)
