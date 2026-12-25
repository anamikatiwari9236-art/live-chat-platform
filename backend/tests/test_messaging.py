import asyncio
import json
import os
import uuid
from unittest.mock import Mock

import redis

from app.realtime.hub import Hub
from tests.helpers import ORIGIN


async def test_messages_cross_instances_both_ways(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat, on=0) as visitor, api.staff_socket(bob, on=1) as staff:
        await visitor.say("<b>hello</b>")
        incoming = await staff.wait_for("message.created", kind="message")
        assert incoming["body"] == "<b>hello</b>"
        await api.reply(bob, chat.id, "hi there", on=1, expect=201)
        assert (await visitor.wait_for("message.created", sender_type="staff"))["body"] == "hi there"


async def test_admin_reply_in_an_agents_chat_is_saved_and_live(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor, api.staff_socket(bob, on=1) as staff:
        await api.reply(api.admin, chat.id, "admin here", expect=201)
        await visitor.wait_for("message.created", body="admin here")
        await staff.wait_for("message.created", body="admin here")


async def test_retry_with_same_client_id_is_stored_once(api):
    inbox = await api.inbox()
    chat = await api.chat(inbox)
    client_id = str(uuid.uuid4())
    async with api.visitor_socket(chat) as visitor:
        first = await visitor.say("once", client_id)
    async with api.visitor_socket(chat, on=1) as visitor:  # reconnected to the other instance
        assert (await visitor.say("once", client_id))["id"] == first["id"]
    path = f"/widget/conversations/{chat.id}/messages"
    await asyncio.gather(*(
        api.call("POST", path, chat.token, origin=ORIGIN, on=i % 2, expect=201,
                 json={"client_id": client_id, "body": "once"}) for i in range(8)
    ))
    assert len([m for m in await api.timeline(chat.id) if m["kind"] == "message"]) == 1


async def test_reconnect_returns_exactly_what_was_missed(api):
    chat = await api.chat(await api.inbox())
    async with api.visitor_socket(chat) as visitor:
        seen = (await visitor.say("before"))["seq"]
    for text in ("one", "two"):
        await api.reply(api.admin, chat.id, text, expect=201)
    first = {"token": chat.token, "conversation_id": chat.id, "after": seen}
    async with api.raw_socket("/ws/visitor", first, on=1, origin=ORIGIN) as visitor:
        assert (await visitor.wait_for("ready"))["unread"] == 2
        sync = await visitor.wait_for("messages.sync")
    assert [m["body"] for m in sync["messages"]] == ["one", "two"]


async def test_everyone_is_asked_to_resync_when_events_were_missed(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor, api.staff_socket(bob, on=1) as staff:
        # What an instance sends after it could not publish something.
        with redis.Redis.from_url(os.environ["REDIS_URL"]) as client:
            client.publish(os.environ["EVENT_CHANNEL"], json.dumps([{"type": "resync"}]))
        await visitor.wait_for("resync")
        await staff.wait_for("resync")


async def test_clients_connected_before_the_first_subscription_are_asked_to_resync():
    """A server accepts clients before Redis has confirmed its subscription, even while Redis is down."""
    hub, sent = Hub(), asyncio.Queue()
    hub.visitors["chat"].add(Mock(send=sent.put_nowait))
    listener = asyncio.create_task(hub.listen())
    try:
        assert await asyncio.wait_for(sent.get(), 5) == "resync"
    finally:
        listener.cancel()
        await asyncio.gather(listener, return_exceptions=True)


async def test_long_history_is_sent_in_ordered_pages(api, sql):
    chat = await api.chat(await api.inbox())
    sql("INSERT INTO messages (id, conversation_id, seq, kind, sender_type, sender_name, body)"
        " SELECT gen_random_uuid(), %s, n, 'message', 'visitor', 'V', n::text FROM generate_series(1, 450) n", chat.id)
    seqs = []
    async with api.visitor_socket(chat) as visitor:
        while True:
            page = await visitor.wait_for("messages.sync")
            seqs += [m["seq"] for m in page["messages"]]
            if not page["has_more"]:
                break
    assert seqs == list(range(1, 451))


async def test_concurrent_writers_get_gapless_sequence(api):
    chat = await api.chat(await api.inbox())
    await asyncio.gather(*(
        api.reply(api.admin, chat.id, str(i), on=i % 2, expect=201) for i in range(30)
    ))
    assert [m["seq"] for m in await api.timeline(chat.id)] == list(range(1, 31))


async def test_one_event_when_a_different_person_replies(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    for staff in (bob, bob, api.admin, api.admin, bob):
        await api.reply(staff, chat.id, "text", expect=201)
    changes = [m["body"] for m in await api.timeline(chat.id) if m["event_type"] == "replier_changed"]
    assert changes == ["Ada Admin started replying", "Bob started replying"]


async def test_flooding_visitor_is_throttled(api):
    chat = await api.chat(await api.inbox())
    outcomes = []
    async with api.visitor_socket(chat) as visitor:
        for i in range(60):
            await visitor.send("message.send", client_id=str(uuid.uuid4()), body=str(i))
        async with asyncio.timeout(30):  # every message gets an answer
            while len(outcomes) < 60:
                outcomes += [f for f in await visitor.drain(0.5) if f["type"] in ("message.ack", "message.error")]
    refused = [f["data"]["code"] for f in outcomes if f["type"] == "message.error"]
    assert refused and set(refused) == {"rate_limited"}
    assert len(await api.timeline(chat.id)) == 60 - len(refused)  # what was refused is not stored


async def test_bad_frames_are_refused_without_dropping_the_socket(api):
    chat = await api.chat(await api.inbox())
    async with api.visitor_socket(chat) as visitor:
        await visitor.ws.send("not json")
        await visitor.wait_for("error")
        for body in ("", "   ", "x" * 4001, "nul\x00", "half an emoji \ud83d"):
            client_id = str(uuid.uuid4())
            await visitor.send("message.send", client_id=client_id, body=body)
            refusal = await visitor.wait_for("message.error", client_id=client_id)
            assert refusal["retry"] is False  # otherwise the widget would send it for ever
        await visitor.send("subscribe", conversation_id=str(uuid.uuid4()))
        await visitor.wait_for("error")
        await visitor.say("still works 👍")


async def test_typing(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor, api.staff_socket(bob, on=1) as staff:
        await visitor.send("typing", is_typing=True)
        await staff.wait_for("typing", is_typing=True)
        await staff.send("typing", conversation_id=chat.id, is_typing=True)
        assert "name" not in await visitor.wait_for("typing")
