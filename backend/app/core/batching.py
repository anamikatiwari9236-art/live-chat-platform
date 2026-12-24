"""Share one network round trip between tasks that want the same thing at the same time."""
import asyncio
from collections.abc import Awaitable, Callable


class Batcher[Item, Result]:
    """Collects items from many tasks and sends them together.

    While one batch is on its way, new items wait and form the next one. With little traffic
    nothing waits. Under load the batches grow, so a burst costs a few round trips instead of
    hundreds, and it needs one connection instead of one per task.
    """

    def __init__(self, send: Callable[[list[Item]], Awaitable[list[Result]]]):
        self._send = send  # returns one result per item, in the same order
        self._waiting: list[tuple[Item, asyncio.Future[Result]]] = []
        self._sender: asyncio.Task | None = None

    async def __call__(self, item: Item) -> Result:
        result = asyncio.get_running_loop().create_future()
        self._waiting.append((item, result))
        if self._sender is None:
            # A task of its own: when a caller is cancelled, the items of the others still go out.
            self._sender = asyncio.create_task(self._send_all())
        return await result

    async def _send_all(self) -> None:
        try:
            while self._waiting:
                batch, self._waiting = self._waiting, []
                try:
                    results = await self._send([item for item, _ in batch])
                except Exception as error:
                    for _, result in batch:
                        if not result.done():  # done means that its caller was cancelled
                            result.set_exception(error)
                else:
                    for (_, result), value in zip(batch, results, strict=True):
                        if not result.done():
                            result.set_result(value)
        finally:
            self._sender = None
