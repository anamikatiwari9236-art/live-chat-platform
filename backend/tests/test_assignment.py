import asyncio
from collections import Counter

import psycopg

from app.services.assignment import ASSIGNMENT_LOCK
from tests.conftest import DB_DSN
from tests.helpers import ORIGIN, Chat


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
    await api.availability(api.admin, "online")  # admins never get chats automatically
    assert set(await owners(api, await start_many(api, inbox, 4))) == {"Eligible"}


async def test_full_agent_is_skipped_and_queue_moves_when_a_chat_ends(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox, max_open_chats=1)
    first, second, third = [await api.chat(inbox) for _ in range(3)]
    assert await owners(api, [first, second, third]) == ["Bob", None, None]
    await api.set_status(bob, first.id, "resolved", expect=200)
    assert await owners(api, [second, third]) == ["Bob", None]  # oldest first


async def test_a_long_queue_does_not_hold_up_another_inbox(api, sql):
    busy, quiet = await api.inbox("Busy"), await api.inbox("Quiet")
    # More than one batch of older chats, for an agent who can only take one of them.
    sql("WITH v AS (INSERT INTO visitors (id, inbox_id, user_agent, page_url, ip)"
        " SELECT gen_random_uuid(), %s, '', '', '' FROM generate_series(1, 120) RETURNING id, inbox_id)"
        " INSERT INTO conversations (id, inbox_id, visitor_id, status, prechat_answers, visitor_name, last_seq,"
        " last_message_preview, unread_visitor, resolution_no, created_at)"
        " SELECT gen_random_uuid(), inbox_id, id, 'open', '[]', 'Visitor', 0, '', 0, 0, now() - interval '1 hour'"
        " FROM v", busy["id"])
    await api.agent("Cat", quiet, online=False)
    await api.agent("Bob", busy, max_open_chats=1)
    waiting = await api.chat(quiet)
    assert await api.assignee(waiting.id) is None
    await api.agent("Dan", quiet)
    assert await api.assignee(waiting.id) == "Dan"
    assert sql("SELECT count(*) FROM conversations WHERE assignee_id IS NOT NULL") == [(2,)]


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
    await api.queue_processed()
    assert None not in await owners(api, chats)
    for chat in chats:
        assert [m["event_type"] for m in await api.timeline(chat.id)] == ["assigned"]


async def test_an_automatic_assignment_is_announced_to_the_new_agent_and_admins_only(api):
    inbox = await api.inbox()
    bob, cat = await api.agent("Bob", inbox), await api.agent("Cat", inbox, online=False)
    async with api.staff_socket(bob) as bobs, api.staff_socket(cat, on=1) as cats, \
            api.staff_socket(api.admin, on=1) as admins:
        chat = await api.chat(inbox)
        for socket in (bobs, admins):
            assert (await socket.wait_for("conversation.updated", id=chat.id))["assignee"]["name"] == "Bob"
        await api.availability(bob, "busy")
        waiting = await api.chat(inbox)  # no agent can take it, so the whole team hears of it
        updates = [f["data"]["id"] for f in await cats.drain() if f["type"] == "conversation.updated"]
        assert updates == [waiting.id]


async def test_a_visitor_does_not_wait_for_the_assignment(api):
    inbox = await api.inbox()
    await api.agent("Bob", inbox)
    token = await api.visitor(inbox)
    with psycopg.connect(DB_DSN) as slow_assignment:
        slow_assignment.execute("SELECT pg_advisory_xact_lock(%s)", [ASSIGNMENT_LOCK])
        chat = (await api.call("POST", "/widget/conversations", token, origin=ORIGIN, json={"answers": {}},
                               expect=201)).json()
        assert await api.assignee(chat["id"]) is None
    await api.queue_processed()
    assert await api.assignee(chat["id"]) == "Bob"


async def test_an_agent_who_comes_online_does_not_wait_for_the_assignment(api):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox, online=False)
    chat = await api.chat(inbox)
    with psycopg.connect(DB_DSN) as slow_assignment:
        slow_assignment.execute("SELECT pg_advisory_xact_lock(%s)", [ASSIGNMENT_LOCK])
        await api.call("PUT", "/me/availability", bob.token, json={"availability": "online"}, expect=200)
        assert await api.assignee(chat.id) is None
    await api.queue_processed()
    assert await api.assignee(chat.id) == "Bob"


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
