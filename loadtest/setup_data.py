"""Create the load-test inbox and agents. Called once by the Locust master before users start."""
import os
import uuid

import requests

HOST = os.environ.get("TARGET", "http://nginx")
ORIGIN = "http://loadtest.local"
AGENT_PASSWORD = "loadtest-password-1"


def admin_session() -> requests.Session:
    session = requests.Session()
    login = session.post(f"{HOST}/api/auth/login", json={
        "email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]})
    login.raise_for_status()
    session.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return session


def create(agent_count: int) -> dict:
    """A new inbox and new agents every run, so results never mix with earlier runs."""
    run = uuid.uuid4().hex[:8]
    admin = admin_session()
    inbox = admin.post(f"{HOST}/api/inboxes", json={
        "name": f"Load test {run}", "website_url": ORIGIN, "allowed_origins": [ORIGIN]})
    inbox.raise_for_status()
    emails = []
    for i in range(agent_count):
        email = f"load-{run}-{i}@example.com"
        admin.post(f"{HOST}/api/agents", json={
            "email": email, "name": f"Load agent {i}", "password": AGENT_PASSWORD,
            "inbox_ids": [inbox.json()["id"]], "max_open_chats": 10000,
        }).raise_for_status()
        emails.append(email)
    return {"inbox_id": inbox.json()["id"], "widget_key": inbox.json()["widget_key"], "agents": emails}
