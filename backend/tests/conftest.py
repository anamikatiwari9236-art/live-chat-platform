"""Integration test setup.

Tests talk over HTTP and WebSocket to two real server processes that share one database and one
Redis, like production. With pytest-xdist every worker gets its own database, Redis channel and
pair of servers, so test files run in parallel without affecting each other.
"""
import os
import subprocess
import sys
import time

WORKER = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
BASE_DB_URL = os.environ["DATABASE_URL"]
os.environ.update(
    DATABASE_URL=f"{BASE_DB_URL}_{WORKER}",
    REDIS_URL=os.environ["REDIS_URL"].rsplit("/", 1)[0] + f"/{2 + WORKER}",
    CELERY_BROKER_URL=os.environ["REDIS_URL"].rsplit("/", 1)[0] + f"/{8 + WORKER}",
    EVENT_CHANNEL=f"livechat:test:{WORKER}",
    LOGIN_PER_MINUTE_PER_IP="10000",
    LOG_LEVEL="DEBUG",
)

import httpx  # noqa: E402
import psycopg  # noqa: E402
import pytest  # noqa: E402
import redis as redis_sync  # noqa: E402

from app import worker  # noqa: E402
from app.core.security import create_staff_token, hash_password  # noqa: E402
from app.services.assignment import ASSIGNMENT_LOCK  # noqa: E402
from tests.helpers import ADMIN_ID, ADMIN_PASSWORD, Api  # noqa: E402

PORTS = (9100 + WORKER * 2, 9101 + WORKER * 2)
DB_DSN = os.environ["DATABASE_URL"].replace("+psycopg", "")


@pytest.fixture(scope="session")
def server_log(tmp_path_factory):
    """The file that both servers write their log to."""
    return tmp_path_factory.mktemp("servers") / "log.txt"


@pytest.fixture(scope="session")
def servers(server_log):
    name = DB_DSN.rsplit("/", 1)[1]
    with psycopg.connect(DB_DSN.rsplit("/", 1)[0] + "/postgres", autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    log = open(server_log, "w")
    processes = [
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning",
             "--timeout-keep-alive", "75"],
            env={**os.environ, "INSTANCE_NAME": f"test{i}"}, stderr=log,
        )
        for i, port in enumerate(PORTS, 1)
    ]
    try:
        for port in PORTS:
            _wait_until_up(port)
        yield [f"http://127.0.0.1:{port}" for port in PORTS]
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(10)
        log.close()
        if " ERROR " in (text := server_log.read_text()):
            print(text, file=sys.stderr)


def _wait_until_up(port: int) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health").status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.1)
    raise RuntimeError(f"server on port {port} did not start")


@pytest.fixture(scope="session")
def admin_hash():
    return hash_password(ADMIN_PASSWORD)


@pytest.fixture
def sql():
    """Run a statement directly against the test database."""
    def run(statement: str, *params):
        with psycopg.connect(DB_DSN, autocommit=True) as conn:
            cursor = conn.execute(statement, params)
            return cursor.fetchall() if cursor.description else None
    return run


@pytest.fixture
async def api(servers, admin_hash, sql):
    """An empty system with one admin, and a client for both instances."""
    # Under the assignment lock, so it cannot deadlock with the queue sweep of a running server.
    sql(f"DO $$ BEGIN PERFORM pg_advisory_xact_lock({ASSIGNMENT_LOCK});"
        " TRUNCATE users, inboxes, canned_replies CASCADE; END $$")
    for url in ("REDIS_URL", "CELERY_BROKER_URL"):
        redis_sync.Redis.from_url(os.environ[url]).flushdb()
    sql(
        "INSERT INTO users (id, email, name, password_hash, role, is_active, all_inboxes, availability,"
        " max_open_chats, token_version, last_assigned_no)"
        " VALUES (%s, 'admin@test.dev', 'Ada Admin', %s, 'admin', true, true, 'offline', 100, 0, 0)",
        ADMIN_ID, admin_hash,
    )
    async with httpx.AsyncClient(base_url=servers[0], timeout=20) as one, \
            httpx.AsyncClient(base_url=servers[1], timeout=20) as two:
        yield Api([one, two], servers, create_staff_token(ADMIN_ID, 0))


@pytest.fixture
def outbox(monkeypatch):
    """Replaces the mail server. Set outbox.failures to make the next sends fail."""
    class Outbox(list):
        failures = 0

    box = Outbox()

    def deliver(email):
        if box.failures:
            box.failures -= 1
            raise ConnectionRefusedError("mail server down")
        box.append(email)

    monkeypatch.setattr(worker, "deliver", deliver)
    return box
