from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

engine = create_async_engine(
    get_settings().database_url,
    # A fixed number of connections, kept open. Extra work waits a moment for a free one: opening a
    # connection costs far more than a query, and doing that under load makes the load worse.
    pool_size=get_settings().db_pool_size,
    max_overflow=0,
    # No "pre-ping": it would add a round trip to every transaction. After a PostgreSQL restart the
    # first query fails once, and SQLAlchemy then replaces every connection in the pool.
    pool_recycle=get_settings().db_pool_recycle,
    hide_parameters=True,  # or a failed statement would put message texts into the log
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

# For reads and single statements. PostgreSQL makes one statement atomic by itself, so this saves
# the separate BEGIN and ROLLBACK round trips.
AutocommitSession = async_sessionmaker(
    engine.execution_options(isolation_level="AUTOCOMMIT"), expire_on_commit=False
)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    make_session = AutocommitSession if request.method == "GET" else SessionLocal
    async with make_session() as session:
        yield session


async def get_autocommit_db() -> AsyncIterator[AsyncSession]:
    async with AutocommitSession() as session:
        yield session
