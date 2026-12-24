"""Chats per agent and first response time."""
import uuid

import pytest

from tests.helpers import ORIGIN


async def ask(api, chat) -> None:
    await api.call("POST", f"/widget/conversations/{chat.id}/messages", chat.token, origin=ORIGIN, expect=201,
                   json={"client_id": str(uuid.uuid4()), "body": "Hello?"})


@pytest.fixture
def answered_after(sql):
    """Move the replies of the staff in one chat, so that they come this long after the first question."""
    def move(chat, seconds: int) -> None:
        sql("UPDATE messages SET created_at = %s * interval '1 second' + (SELECT min(created_at) FROM messages"
            " WHERE conversation_id = %s AND sender_type = 'visitor')"
            " WHERE conversation_id = %s AND sender_type = 'staff' AND kind = 'message'", seconds, chat.id, chat.id)
    return move


async def report(api, days: int = 7) -> dict:
    return (await api.call("GET", "/reports", api.admin.token, params={"days": days}, expect=200)).json()


async def test_chats_and_first_replies_per_agent(api, answered_after):
    inbox = await api.inbox()
    bob, _ = await api.agent("Bob", inbox), await api.agent("Cat", inbox)
    quick, silent, slow = [await api.chat(inbox) for _ in range(3)]  # round robin: Bob, Cat, Bob
    for chat in (quick, silent, slow):
        await ask(api, chat)
    await api.reply(bob, quick.id, "Hi", expect=201)
    await api.reply(bob, slow.id, "difficult customer", json={"kind": "note"}, expect=201)  # not an answer
    await api.reply(api.admin, slow.id, "Hi", expect=201)
    await api.set_status(bob, quick.id, "resolved", expect=200)
    answered_after(quick, 10)
    answered_after(slow, 60)

    result = await report(api)
    assert {k: v for k, v in result.items() if k != "agents"} == {
        "days": 7, "chats": 3, "resolved": 1, "unassigned": 0, "answered": 2, "first_response_seconds": 35}
    assert [(a["name"], a["chats"], a["answered"], a["first_response_seconds"]) for a in result["agents"]] == [
        ("Ada Admin", 0, 1, 60), ("Bob", 2, 1, 10), ("Cat", 1, 0, None)]


async def test_a_greeting_before_the_question_is_not_an_answer(api, answered_after):
    inbox = await api.inbox()
    bob = await api.agent("Bob", inbox)
    chat = await api.chat(inbox)
    await api.reply(bob, chat.id, "Welcome!", expect=201)
    await ask(api, chat)
    assert (await report(api))["answered"] == 0
    await api.reply(bob, chat.id, "Here is the answer", expect=201)
    answered_after(chat, 20)
    assert (await report(api))["first_response_seconds"] == 20


async def test_only_chats_that_started_in_the_period_count(api, sql):
    chat = await api.chat(await api.inbox())
    await ask(api, chat)
    sql("UPDATE conversations SET created_at = now() - interval '8 days' WHERE id = %s", chat.id)
    assert [(await report(api, days))["chats"] for days in (7, 30)] == [0, 1]
    assert (await report(api, 30))["unassigned"] == 1


async def test_an_empty_system_has_an_empty_report(api):
    assert await report(api) == {"days": 7, "chats": 0, "resolved": 0, "unassigned": 0, "answered": 0,
                                 "first_response_seconds": None, "agents": []}
    await api.call("GET", "/reports", api.admin.token, params={"days": 1000}, expect=422)
