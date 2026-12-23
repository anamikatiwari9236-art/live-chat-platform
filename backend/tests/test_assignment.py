import asyncio
from collections import Counter

from tests.helpers import Chat


async def start_many(api, inbox, count) -> list[Chat]:
    """Start chats at the same time, alternating between the two instances."""
    tokens = await asyncio.gather(*(api.visitor(inbox, on=i % 2) for i in range(count)))
    started = await asyncio.gather(*(api.start(t, on=i % 2) for i, t in enumerate(tokens)))
    return [Chat(token, chat["id"]) for token, chat in zip(tokens, started)]


async def owners(api, chats) -> list[str | None]:
    return [await api.assignee(chat.id) for chat in chats]


async def test_thirty_simultaneous_chats_give_ten_each(api):
    inbox = await api.inbox()
    for name in ("Bob", "Cat", "Dan"):
        await api.agent(name, inbox)
    chats = await start_many(api, inbox, 30)
    assert Counter(await owners(api, chats)) == {"Bob": 10, "Cat": 10, "Dan": 10}
    for chat in chats:
        events = [m for m in await api.timeline(chat.id) if m["event_type"] == "assigned"]
        assert len(events) == 1


async def test_two_chats_at_the_same_instant_get_different_agents(api):
    inbox = await api.inbox()
    await api.agent("Bob", inbox)
    await api.agent("Cat", inbox)
    for _ in range(5):
        assert set(await owners(api, await start_many(api, inbox, 2))) == {"Bob", "Cat"}


async def test_only_eligible_agents_are_chosen(api):
    inbox, other = await api.inbox("A"), await api.inbox("B")
    await api.agent("Eligible", inbox)
    await api.agent("Elsewhere", other)
    await api.agent("Offline", inbox, online=False)
    await api.availability(await api.agent("Busy", inbox), "busy")
    assert set(await owners(api, await start_many(api, inbox, 4))) == {"Eligible"}


async def test_full_agent_is_skipped_and_queue_moves_when_a_chat_ends(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox, max_open_chats=1)
    first, second, third = [await api.chat(inbox) for _ in range(3)]
    assert await owners(api, [first, second, third]) == ["Bob", None, None]
    await api.set_status(bob, first.id, "resolved", expect=200)
    assert await owners(api, [second, third]) == ["Bob", None]  # oldest first


async def test_limit_holds_under_concurrency(api):
    inbox = await api.inbox()
    await api.agent("Bob", inbox, max_open_chats=3)
    await api.agent("Cat", inbox, max_open_chats=3)
    assert Counter(await owners(api, await start_many(api, inbox, 12))) == {"Bob": 3, "Cat": 3, None: 6}


async def test_queue_is_assigned_when_agents_come_online(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox, online=False)
    cat = await api.agent("Cat", inbox, online=False)
    chats = await start_many(api, inbox, 6)
    assert set(await owners(api, chats)) == {None}
    # Both at once on different instances: each chat must still be assigned exactly once.
    await asyncio.gather(*(
        api.call("PUT", "/me/availability", s.token, on=i, json={"availability": "online"}, expect=200)
        for i, s in enumerate((bob, cat))
    ))
    assert None not in await owners(api, chats)
    for chat in chats:
        assert [m["event_type"] for m in await api.timeline(chat.id)] == ["assigned"]


async def test_auto_assignment_can_be_turned_off_and_on(api):
    inbox = await api.inbox(auto_assign=False)
    await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    assert await api.assignee(chat.id) is None
    settings = {k: inbox[k] for k in ("name", "website_url", "allowed_origins")}
    await api.call("PUT", f"/inboxes/{inbox['id']}", api.admin.token, json={**settings, "auto_assign": True}, expect=200)
    assert await api.assignee(chat.id) == "Bob"


async def test_double_click_starts_one_conversation(api):
    token = await api.visitor(await api.inbox())
    results = await asyncio.gather(*(api.start(token, on=i % 2) for i in range(6)))
    assert len({r["id"] for r in results}) == 1
