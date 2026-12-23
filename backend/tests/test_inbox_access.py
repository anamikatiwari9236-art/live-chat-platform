async def test_agent_is_limited_to_their_inboxes(api):
    a, b = await api.inbox("A"), await api.inbox("B")
    agent = await api.agent("Bob", a)
    mine, other = await api.chat(a), await api.chat(b)

    listed = (await api.call("GET", "/conversations", agent.token, expect=200)).json()
    assert [c["id"] for c in listed] == [mine.id]
    await api.call("GET", f"/conversations?inbox_id={b['id']}", agent.token, expect=403)

    path = f"/conversations/{other.id}"
    await api.call("GET", path, agent.token, expect=403)
    await api.call("GET", path + "/messages", agent.token, expect=403)
    await api.call("GET", path + "/transfer-targets", agent.token, expect=403)
    await api.call("POST", path + "/read", agent.token, expect=403)
    await api.reply(agent, other.id, "hi", expect=403)
    await api.set_status(agent, other.id, "resolved", expect=403)
    await api.transfer(agent, other.id, agent, expect=403)


async def test_no_live_events_from_other_inboxes(api):
    a, b = await api.inbox("A"), await api.inbox("B")
    agent = await api.agent("Bob", a, online=False)
    other = await api.chat(b)
    async with api.staff_socket(agent) as socket, api.visitor_socket(other, on=1) as visitor:
        await socket.send("subscribe", conversation_id=other.id)
        assert (await socket.wait_for("error"))["code"] == "forbidden"
        await socket.send("typing", conversation_id=other.id, is_typing=True)
        await visitor.say("secret")
        await api.set_status(api.admin, other.id, "pending", expect=200)
        frames = await socket.drain()
    assert "secret" not in str(frames)
    assert {f["type"] for f in frames} <= {"error"}


async def test_all_inbox_access_includes_new_inboxes(api):
    agent = await api.agent("Bob", all_inboxes=True)
    chat = await api.chat(await api.inbox("Created later"))
    await api.call("GET", f"/conversations/{chat.id}", agent.token, expect=200)
    assert await api.assignee(chat.id) == "Bob"


async def test_losing_access_takes_effect_at_once(api):
    a, b = await api.inbox("A"), await api.inbox("B")
    agent = await api.agent("Bob", a, b)
    chat = await api.chat(a)
    assert await api.assignee(chat.id) == "Bob"
    async with api.staff_socket(agent, on=1) as socket, api.visitor_socket(chat) as visitor:
        await socket.send("subscribe", conversation_id=chat.id)
        await socket.wait_for("subscribed")
        await api.call("PATCH", f"/agents/{agent.id}", api.admin.token,
                       json={"inbox_ids": [b["id"]]}, expect=200)
        await socket.wait_for("access.changed")
        await visitor.say("secret")
        assert "secret" not in str(await socket.drain())
    await api.call("GET", f"/conversations/{chat.id}", agent.token, expect=403)
    assert await api.assignee(chat.id) is None


async def test_deleting_an_agent_requeues_chats_and_keeps_history(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    await api.reply(bob, chat.id, "hello", expect=201)
    await api.agent("Cat", inbox)
    await api.call("DELETE", f"/agents/{bob.id}", api.admin.token, expect=204)
    assert await api.assignee(chat.id) == "Cat"
    reply = next(m for m in await api.timeline(chat.id) if m["kind"] == "message")
    assert reply["sender_name"] == "Bob" and reply["body"] == "hello"


async def test_conversation_filters(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox, max_open_chats=1)
    first, second = await api.chat(inbox), await api.chat(inbox)

    async def ids(query):
        return [c["id"] for c in (await api.call("GET", f"/conversations?{query}", bob.token, expect=200)).json()]

    assert await ids("view=mine") == [first.id]
    assert await ids("view=unassigned") == [second.id]
    assert await ids("view=all") == [second.id, first.id]
    await api.set_status(bob, second.id, "pending", expect=200)
    assert await ids("status=pending") == [second.id]
