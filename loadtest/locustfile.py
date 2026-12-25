"""Load test: 1,000 visitors on WebSockets, 50 agents, 200 messages/s, 20 new chats/s.

Visitors follow the same protocol as widget.js: one message in flight, resend until acknowledged,
reconnect with backoff. Every acknowledged and every delivered message is written to out/, and
verify.py compares both with the database afterwards.
"""
import json
import os
import random
import time
import uuid
from pathlib import Path

import gevent
import websocket
from locust import HttpUser, between, constant_throughput, events, stats, task
from locust.runners import MasterRunner, WorkerRunner

import setup_data

VISITORS = int(os.environ.get("VISITORS", 1000))
AGENTS = int(os.environ.get("AGENTS", 50))
MESSAGES_PER_SECOND = float(os.environ.get("MESSAGES_PER_SECOND", 200))
NEW_CHATS_PER_SECOND = int(os.environ.get("NEW_CHATS_PER_SECOND", 20))
# Extra chats start after the visitors have connected; connecting already creates 20 per second.
RAMP_SECONDS = float(os.environ.get("RAMP_SECONDS", 55))
# Nothing new is sent at the very end, so messages on their way can arrive before the agents leave.
# After that, a message that never reached its agent is a real failure.
QUIET_SECONDS = 10

OUT = Path("out")
WS_URL = setup_data.HOST.replace("http", "ws")
data: dict = {}
started_at = time.time()
logs = {}


def record(kind: str, line: str) -> None:
    if kind not in logs:
        logs[kind] = open(OUT / f"{kind}-{os.getpid()}.txt", "w", buffering=1)
    logs[kind].write(line + "\n")


def report(name: str, seconds: float, error: Exception | None = None) -> None:
    events.request.fire(request_type="WS", name=name, response_time=seconds * 1000,
                        response_length=0, exception=error)


@events.init.add_listener
def on_init(environment, **_):
    if isinstance(environment.runner, WorkerRunner):
        environment.runner.register_message("data", lambda msg, **_: data.update(msg.data), concurrent=False)


@events.test_start.add_listener
def on_start(environment, **_):
    global started_at
    started_at = time.time()
    if isinstance(environment.runner, WorkerRunner):
        return
    data.update(setup_data.create())
    # Sent to the workers with the rest: only the main process knows how long the run is.
    data["stops_at"] = time.time() + (environment.parsed_options.run_time or float("inf")) - QUIET_SECONDS
    (OUT / "run.json").write_text(json.dumps({"inbox_id": data["inbox_id"]}))
    if isinstance(environment.runner, MasterRunner):
        environment.runner.send_message("data", data)


@events.quitting.add_listener
def on_quitting(environment, **_):
    """Locust's own total also contains the WebSocket times, but the target is for REST alone."""
    if isinstance(environment.runner, WorkerRunner):
        return
    rest = stats.StatsEntry(environment.stats, "all REST requests", "")
    for entry in environment.stats.entries.values():
        if entry.method != "WS":
            rest.extend(entry)
    rest_ms = [round(rest.get_response_time_percentile(p)) for p in (0.5, 0.95, 0.99)]
    (OUT / "run.json").write_text(json.dumps({"inbox_id": data["inbox_id"], "rest_ms": rest_ms}))
    # Locust closes its result files while the task that writes them still runs, which often ends in an error.
    # So this task may write once more, and then it sleeps longer than the program runs.
    stats.CSV_STATS_INTERVAL_SEC = 60
    gevent.sleep(1.5)


class SocketUser(HttpUser):
    abstract = True
    host = setup_data.HOST
    ws = None
    path = ""

    def connect(self) -> None:
        """Keep trying until connected, like a real client."""
        delay = 0.5
        while True:
            start = time.time()
            try:
                ws = websocket.create_connection(WS_URL + self.path, origin=setup_data.ORIGIN, timeout=60)
                ws.send(json.dumps(self.auth_frame()))
                frame = json.loads(ws.recv())
                if frame["type"] != "ready":
                    raise ConnectionError(f"expected ready, got {frame['type']}")
                self.ws = ws
                report(f"connect {self.path}", time.time() - start)
                return
            except (OSError, ValueError, websocket.WebSocketException) as error:
                record("reconnect_errors", f"{time.time()} {error!r}")
                gevent.sleep(delay * random.uniform(0.5, 1))
                delay = min(delay * 2, 10)

    def read_forever(self) -> None:
        while True:
            try:
                text = self.ws.recv()
                if not text:
                    raise ConnectionError("closed")
            except (OSError, websocket.WebSocketException):
                lost_at = time.time()
                record("disconnects", f"{lost_at}")
                self.connect()
                record("reconnects", f"{time.time() - lost_at:.2f}")
                self.on_reconnect()
                continue
            frame = json.loads(text)
            self.on_frame(frame["type"], frame["data"])

    def ping_forever(self) -> None:
        while True:
            gevent.sleep(25)
            self.send({"type": "ping"})

    def send(self, frame: dict) -> None:
        try:
            self.ws.send(json.dumps(frame))
        except (OSError, websocket.WebSocketException):
            pass  # the reader notices the closed socket and reconnects

    def start_socket(self) -> None:
        self.connect()
        self.greenlets = [gevent.spawn(self.read_forever), gevent.spawn(self.ping_forever)]

    def on_stop(self):
        gevent.killall(getattr(self, "greenlets", []))
        if self.ws:
            self.ws.close()

    def on_reconnect(self) -> None:
        pass


def start_chat(user: HttpUser) -> tuple[str, str]:
    origin = {"Origin": setup_data.ORIGIN}
    while True:
        session = user.client.post("/api/widget/sessions", json={"widget_key": data["widget_key"]}, headers=origin)
        if session.ok:
            token = session.json()["token"]
            chat = user.client.post("/api/widget/conversations", json={"answers": {}},
                                    headers={**origin, "Authorization": f"Bearer {token}"})
            if chat.ok:
                record("started", chat.json()["id"])
                return token, chat.json()["id"]
        gevent.sleep(1)


class Visitor(SocketUser):
    # No fixed_count: Locust starts the fixed users first, so agents are online before visitors.
    path = "/ws/visitor"
    wait_time = constant_throughput(MESSAGES_PER_SECOND / VISITORS)

    def auth_frame(self) -> dict:
        return {"type": "auth", "token": self.token, "conversation_id": self.conversation_id, "after": self.last_seq}

    def on_start(self):
        self.last_seq, self.pending = 0, None
        self.token, self.conversation_id = start_chat(self)
        self.start_socket()
        gevent.sleep(random.uniform(0, VISITORS / MESSAGES_PER_SECOND))

    def on_frame(self, type_: str, frame: dict) -> None:
        if type_ in ("message.ack", "message.created"):
            self.last_seq = max(self.last_seq, frame["seq"])
        if type_ == "message.ack" and self.pending and frame["client_id"] == self.pending["client_id"]:
            report("message acknowledged", time.time() - self.sent_at)
            record("acked", frame["id"])
            self.pending = None
        elif type_ == "message.error":
            report("message acknowledged", 0, RuntimeError(frame["code"]))

    def on_reconnect(self) -> None:
        if self.pending:
            self.send(self.pending)

    @task
    def send_message(self):
        if self.pending:
            if time.time() - self.last_try > 10:
                self.last_try = time.time()
                self.send(self.pending)
            return
        if time.time() > data["stops_at"]:
            return
        self.sent_at = self.last_try = time.time()
        self.pending = {"type": "message.send", "client_id": str(uuid.uuid4()), "body": f"load {self.sent_at:.4f}"}
        self.send(self.pending)


class Agent(SocketUser):
    """Reads messages of assigned chats, answers some and refreshes the conversation list."""
    fixed_count = AGENTS
    path = "/ws/staff"
    wait_time = between(2, 4)

    def auth_frame(self) -> dict:
        return {"type": "auth", "token": self.token}

    def on_start(self):
        email = setup_data.create_agent(data, "Load agent")
        login = self.client.post("/api/auth/login", json={
            "email": email, "password": setup_data.AGENT_PASSWORD}).json()
        self.token, self.user_id = login["access_token"], login["user"]["id"]
        self.client.headers["Authorization"] = f"Bearer {self.token}"
        self.chats: dict[str, int] = {}  # conversation id -> last seq seen
        self.assigned: set[str] = set()  # not the same: a message can arrive before the news of the new chat
        self.seen: set[str] = set()
        self.start_socket()
        self.client.put("/api/me/availability", json={"availability": "online"})

    def on_frame(self, type_: str, frame: dict) -> None:
        if type_ == "conversation.updated" and frame["assignee"] and frame["assignee"]["id"] == self.user_id:
            is_new = frame["id"] not in self.assigned
            self.assigned.add(frame["id"])
            self.chats.setdefault(frame["id"], 0)
            if is_new and frame["last_message_preview"]:  # written before an agent was found
                gevent.spawn(self.fetch, frame["id"], 0, True)
        elif type_ == "message.created" and frame["sender_type"] == "visitor":
            self.on_message(frame, live=True)
        elif type_ == "resync":
            gevent.spawn(self.on_reconnect)

    def on_message(self, message: dict, live: bool) -> None:
        chat = message["conversation_id"]
        self.chats[chat] = max(self.chats.get(chat, 0), message["seq"])
        if message["id"] in self.seen:
            return
        self.seen.add(message["id"])
        record("delivered", message["id"])
        if live:
            report("delivery visitor to agent", time.time() - float(message["body"].split()[1]))

    def on_reconnect(self) -> None:
        """Fetch what was missed, like the dashboard does."""
        for chat, last in list(self.chats.items()):
            self.fetch(chat, max(0, last - 20), live=False)

    def fetch(self, chat: str, after: int, live: bool) -> None:
        rows = self.client.get(f"/api/conversations/{chat}/messages?after={after}",
                               name="/api/conversations/[id]/messages")
        if rows.ok:
            for row in rows.json():
                if row["sender_type"] == "visitor":
                    self.on_message(row, live)

    @task(3)
    def reply(self):
        if self.chats:
            chat = random.choice(list(self.chats))
            self.client.post(f"/api/conversations/{chat}/messages", name="/api/conversations/[id]/messages",
                             json={"client_id": str(uuid.uuid4()), "body": "Thanks, looking into it"})

    @task(2)
    def list_chats(self):
        self.client.get("/api/conversations?view=mine&status=open")

    @task(1)
    def open_chat(self):
        if self.chats:
            self.client.get(f"/api/conversations/{random.choice(list(self.chats))}", name="/api/conversations/[id]")


class NewChat(HttpUser):
    """Starts one chat per second and leaves it open."""
    fixed_count = NEW_CHATS_PER_SECOND
    host = setup_data.HOST
    wait_time = constant_throughput(1)

    @task
    def open_new_chat(self):
        if started_at + RAMP_SECONDS < time.time() < data["stops_at"]:
            start_chat(self)
