"""Sharing round trips, and what happens when a shared round trip fails."""
import asyncio
import json
import uuid

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.batching import Batcher
from app.realtime import events


async def test_tasks_share_round_trips_and_get_their_own_result():
    batches = []

    async def send(items):
        batches.append(items)
        await asyncio.sleep(0.01)
        return [item * 2 for item in items]

    double = Batcher(send)
    first = asyncio.create_task(double(100))
    await asyncio.sleep(0.005)  # the first batch is on its way
    assert await asyncio.gather(*(double(i) for i in range(50))) == [i * 2 for i in range(50)]
    assert await first == 200
    assert batches == [[100], list(range(50))]  # the rest waited for the first and went together


async def test_a_failure_reaches_everyone_in_the_batch_and_the_next_one_works():
    broken = True

    async def send(items):
        await asyncio.sleep(0)
        if broken:
            raise OSError("down")
        return items

    echo = Batcher(send)
    results = await asyncio.gather(*(echo(i) for i in range(5)), return_exceptions=True)
    assert [type(r) for r in results] == [OSError] * 5
    broken = False
    assert await echo("again") == "again"


async def test_a_cancelled_task_does_not_take_the_others_down():
    batches = []

    async def send(items):
        batches.append(items)
        await asyncio.sleep(0.01)
        return items

    echo = Batcher(send)
    leaves, stays = asyncio.create_task(echo("leaves")), asyncio.create_task(echo("stays"))
    await asyncio.sleep(0.005)
    leaves.cancel()
    assert await asyncio.wait_for(stays, 1) == "stays"
    with pytest.raises(asyncio.CancelledError):
        await leaves
    assert await asyncio.wait_for(echo("next"), 1) == "next"
    assert batches == [["leaves", "stays"], ["next"]]


async def test_clients_are_told_to_resync_after_events_could_not_be_sent(monkeypatch):
    sent, down = [], True

    async def publish(_channel, text):
        if down:
            raise RedisConnectionError("down")
        sent.append([event["type"] for event in json.loads(text)])

    monkeypatch.setattr(events.redis, "publish", publish)
    await events.access_changed(uuid.uuid4())  # does not raise: the data is already committed
    await events.retry_resync()
    down = False
    await events.retry_resync()
    await events.retry_resync()
    assert sent == [["resync"]]  # announced once
