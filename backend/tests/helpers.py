"""A small client that keeps the tests short and readable."""
import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import websockets

ADMIN_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
ADMIN_PASSWORD = "admin-password-1"
AGENT_PASSWORD = "agent-password-1"
ORIGIN = "https://shop.test"


@dataclass
class Staff:
    id: str
    name: str
    email: str
    token: str


@dataclass
class Chat:
    """A visitor and their conversation."""
    token: str
    id: str


class Socket:
    def __init__(self, ws):
        self.ws = ws

    async def send(self, type_: str, **fields) -> None:
        await self.ws.send(json.dumps({"type": type_, **fields}))

    async def wait_for(self, type_: str, timeout: float = 5, **match) -> dict:
        """Skip frames until one of this type whose data contains `match`."""
        async with asyncio.timeout(timeout):
            while True:
                frame = json.loads(await self.ws.recv())
                if frame["type"] == type_ and all(frame["data"].get(k) == v for k, v in match.items()):
                    return frame["data"]

    async def drain(self, seconds: float = 0.7) -> list[dict]:
        """Everything that arrives within the given time."""
        received = []
        try:
            async with asyncio.timeout(seconds):
                while True:
                    received.append(json.loads(await self.ws.recv()))
        except TimeoutError:
            return received

    async def say(self, body: str, client_id: str | None = None) -> dict:
        client_id = client_id or str(uuid.uuid4())
        await self.send("message.send", client_id=client_id, body=body)
        return await self.wait_for("message.ack", client_id=client_id)


class Api:
    def __init__(self, clients: list[httpx.AsyncClient], urls: list[str], admin_token: str):
        self.clients = clients
        self.urls = urls
        self.admin = Staff(str(ADMIN_ID), "Ada Admin", "admin@test.dev", admin_token)

    async def call(self, method: str, path: str, token: str | None = None, *, on: int = 0,
                   expect: int | None = None, origin: str | None = None, **kwargs) -> httpx.Response:
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if origin:
            headers["Origin"] = origin
        response = await self.clients[on].request(method, "/api" + path, headers=headers, **kwargs)
        if expect is not None:
            assert response.status_code == expect, f"{method} {path}: {response.status_code} {response.text}"
        return response

    # --- set-up ---

    async def inbox(self, name: str = "Shop", **changes) -> dict:
        body = {"name": name, "website_url": ORIGIN, "allowed_origins": [ORIGIN], **changes}
        return (await self.call("POST", "/inboxes", self.admin.token, json=body, expect=201)).json()

    async def agent(self, name: str, *inboxes: dict, online: bool = True, **changes) -> Staff:
        body = {"email": f"{name.lower()}@test.dev", "name": name, "password": AGENT_PASSWORD,
                "inbox_ids": [i["id"] for i in inboxes], **changes}
        created = (await self.call("POST", "/agents", self.admin.token, json=body, expect=201)).json()
        login = await self.call("POST", "/auth/login", expect=200,
                                json={"email": body["email"], "password": AGENT_PASSWORD})
        staff = Staff(created["id"], name, body["email"], login.json()["access_token"])
        if online:
            await self.availability(staff, "online")
        return staff

    async def availability(self, staff: Staff, value: str) -> None:
        await self.call("PUT", "/me/availability", staff.token, json={"availability": value}, expect=200)
        await self.queue_processed()

    async def visitor(self, inbox: dict, on: int = 0) -> str:
        response = await self.call("POST", "/widget/sessions", origin=ORIGIN, on=on, expect=201,
                                   json={"widget_key": inbox["widget_key"]})
        return response.json()["token"]

    async def start(self, token: str, answers: dict | None = None, on: int = 0, expect: int = 201) -> dict:
        chat = (await self.call("POST", "/widget/conversations", token, origin=ORIGIN, on=on,
                                expect=expect, json={"answers": answers or {}})).json()
        await self.queue_processed()
        return chat

    async def queue_processed(self) -> None:
        """The server answers first and gives out the waiting chats after that. Saving an agent does
        this too, and answers only when it is done."""
        await self.call("PATCH", f"/agents/{self.admin.id}", self.admin.token, json={}, expect=200)

    async def chat(self, inbox: dict, answers: dict | None = None, on: int = 0) -> Chat:
        token = await self.visitor(inbox, on)
        return Chat(token, (await self.start(token, answers, on))["id"])

    # --- actions ---

    async def conversation(self, chat_id: str) -> dict:
        return (await self.call("GET", f"/conversations/{chat_id}", self.admin.token, expect=200)).json()

    async def assignee(self, chat_id: str) -> str | None:
        assignee = (await self.conversation(chat_id))["assignee"]
        return assignee and assignee["name"]

    async def timeline(self, chat_id: str) -> list[dict]:
        return (await self.call("GET", f"/conversations/{chat_id}/messages", self.admin.token, expect=200)).json()

    async def reply(self, staff: Staff, chat_id: str, body: str, **kwargs) -> httpx.Response:
        payload = {"client_id": str(uuid.uuid4()), "body": body, **kwargs.pop("json", {})}
        return await self.call("POST", f"/conversations/{chat_id}/messages", staff.token, json=payload, **kwargs)

    async def set_status(self, staff: Staff, chat_id: str, status: str, **kwargs) -> httpx.Response:
        response = await self.call("PUT", f"/conversations/{chat_id}/status", staff.token,
                                   json={"status": status}, **kwargs)
        await self.queue_processed()
        return response

    async def transfer(self, staff: Staff, chat_id: str, target: Staff, note: str = "", **kwargs) -> httpx.Response:
        response = await self.call("POST", f"/conversations/{chat_id}/transfer", staff.token,
                                   json={"target_id": target.id, "note": note}, **kwargs)
        await self.queue_processed()
        return response

    # --- sockets ---

    @asynccontextmanager
    async def raw_socket(self, path: str, first_frame: dict, on: int = 0, origin: str | None = None):
        url = self.urls[on].replace("http", "ws") + path
        async with websockets.connect(url, origin=origin) as ws:
            await ws.send(json.dumps({"type": "auth", **first_frame}))
            yield Socket(ws)

    @asynccontextmanager
    async def staff_socket(self, staff: Staff, on: int = 0):
        async with self.raw_socket("/ws/staff", {"token": staff.token}, on) as socket:
            await socket.wait_for("ready")
            yield socket

    @asynccontextmanager
    async def visitor_socket(self, chat: Chat, on: int = 0, after: int = 0):
        first = {"token": chat.token, "conversation_id": chat.id, "after": after}
        async with self.raw_socket("/ws/visitor", first, on, ORIGIN) as socket:
            await socket.wait_for("ready")
            yield socket


async def close_code(socket: Socket) -> int:
    """Wait for the server to close the socket and return the close code."""
    async with asyncio.timeout(5):
        await socket.ws.wait_closed()
    return socket.ws.close_code
