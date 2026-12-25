import asyncio
import gc
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text

from app.api import agents, auth, canned_replies, conversations, inboxes, reports, widget, ws
from app.api.deps import Db
from app.api.middleware import RequestLogMiddleware, WidgetCorsMiddleware
from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import invalid_input
from app.core.logs import setup_logging
from app.core.redis import redis
from app.realtime.background import run_periodic_tasks
from app.realtime.hub import hub

setup_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # The libraries bring about 130,000 objects that stay as long as the process runs. Leave them out
    # of garbage collection and collect less often: every full collection stops all users of this
    # process, under load for a quarter of a second.
    gc.collect()
    gc.freeze()
    gc.set_threshold(10_000, 10, 10)
    tasks = [asyncio.create_task(hub.listen()), asyncio.create_task(run_periodic_tasks())]
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await redis.aclose()
    await engine.dispose()


app = FastAPI(title="Live Chat API", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(WidgetCorsMiddleware)
app.add_middleware(RequestLogMiddleware)  # added last, so it is the outermost and sees everything
app.add_exception_handler(RequestValidationError, invalid_input)
for module in (auth, agents, inboxes, conversations, canned_replies, reports, widget):
    app.include_router(module.router, prefix="/api")
app.include_router(ws.router)


@app.get("/api/health", tags=["health"])
async def health(db: Db, response: Response):
    """Ready when the database answers. Redis is not required to serve requests."""
    await db.execute(text("SELECT 1"))
    response.headers["X-Instance"] = get_settings().instance_name
    return {"status": "ok"}
