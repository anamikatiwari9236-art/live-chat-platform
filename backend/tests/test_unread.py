"""Unread counts: one read position per person, counted from the messages."""


async def unread(api, staff, chat, on=0) -> int:
    """The same number must be in the list and on the conversation itself."""
    detail = (await api.call("GET", f"/conversations/{chat.id}", staff.token, on=on)).json()["unread_staff"]
    listed = (await api.call("GET", "/conversations", staff.token, on=on)).json()
    assert [c["unread_staff"] for c in listed if c["id"] == chat.id] == [detail]
    return detail


async def read(api, staff, chat, seq=None, **kwargs):
    body = {} if seq is None else {"json": {"seq": seq}}
    await api.call("POST", f"/conversations/{chat.id}/read", staff.token, expect=204, **body, **kwargs)


async def test_each_person_has_their_own_unread_count(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor:
        await visitor.say("one")
        await visitor.say("two")
    assert await unread(api, bob, chat) == await unread(api, api.admin, chat, on=1) == 2
    await read(api, api.admin, chat)
    assert await unread(api, api.admin, chat, on=1) == 0
    assert await unread(api, bob, chat) == 2  # looking over someone's shoulder does not answer the chat


async def test_a_message_that_arrives_while_reading_stays_unread(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor:
        seen = (await visitor.say("on the screen"))["seq"]
        newest = (await visitor.say("not shown yet"))["seq"]
    await read(api, bob, chat, seen)
    assert await unread(api, bob, chat) == 1
    await read(api, bob, chat, newest, on=1)
    await read(api, bob, chat, seen)  # a late request must not move the position back
    assert await unread(api, bob, chat) == 0
    await read(api, bob, chat, 10_000)  # nor can it cover messages that do not exist yet
    async with api.visitor_socket(chat) as visitor:
        await visitor.say("later")
    assert await unread(api, bob, chat) == 1


async def test_only_visitor_messages_count_and_replying_reads(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor:
        await visitor.say("help")
    await api.reply(api.admin, chat.id, "on it", expect=201)
    assert await unread(api, api.admin, chat) == 0
    assert await unread(api, bob, chat) == 1  # the visitor's message, not the reply or the events
    await api.transfer(bob, chat.id, api.admin, "please take over")
    assert await unread(api, bob, chat) == 1


async def test_reading_is_announced_to_the_same_person_only(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    async with api.visitor_socket(chat) as visitor:
        seq = (await visitor.say("hello"))["seq"]
    async with api.staff_socket(bob, on=1) as other_tab, api.staff_socket(api.admin, on=1) as admin:
        await read(api, bob, chat)
        event = await other_tab.wait_for("conversation.read", conversation_id=chat.id)
        assert event["read_seq"] >= seq
        await read(api, bob, chat)  # nothing new was read, so nothing is announced
        assert "conversation.read" not in [frame["type"] for frame in await other_tab.drain()]
        assert "conversation.read" not in [frame["type"] for frame in await admin.drain()]


async def test_reading_needs_access_to_the_inbox(api):
    chat = await api.chat(await api.inbox())
    eve = await api.agent("Eve", await api.inbox("Other"))
    await api.call("POST", f"/conversations/{chat.id}/read", eve.token, expect=403)
