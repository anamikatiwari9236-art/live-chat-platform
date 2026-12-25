"""Create the inbox and agents for a load test."""
import os
import sys
import uuid

import requests

HOST = os.environ.get("TARGET", "http://nginx")
ORIGIN = "http://loadtest.local"
AGENT_PASSWORD = "loadtest-password-1"


def admin_session() -> requests.Session:
    session = requests.Session()
    email = os.environ["ADMIN_EMAIL"]
    login = session.post(f"{HOST}/api/auth/login", json={"email": email, "password": os.environ["ADMIN_PASSWORD"]})
    if login.status_code == 401:
        sys.exit(f"Cannot sign in as {email}. If this password was changed in the app, "
                 "put the new one into .env as ADMIN_PASSWORD.")
    login.raise_for_status()
    session.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return session


def create(agent_count: int = 0) -> dict:
    """A new inbox and new agents every run, so results never mix with earlier runs."""
    run = uuid.uuid4().hex[:8]
    admin = admin_session()
    inbox = admin.post(f"{HOST}/api/inboxes", json={
        "name": f"Load test {run}", "website_url": ORIGIN, "allowed_origins": [ORIGIN]})
    inbox.raise_for_status()
    data = {"run": run, "inbox_id": inbox.json()["id"], "widget_key": inbox.json()["widget_key"],
            "admin_auth": admin.headers["Authorization"]}
    data["agents"] = [create_agent(data, f"Load agent {i}") for i in range(agent_count)]
    return data


def create_agent(data: dict, name: str) -> str:
    """Create an agent with access to the inbox of this run and return the email address."""
    email = f"load-{data['run']}-{uuid.uuid4().hex[:12]}@example.com"
    requests.post(f"{HOST}/api/agents", headers={"Authorization": data["admin_auth"]}, json={
        "email": email, "name": name, "password": AGENT_PASSWORD,
        "inbox_ids": [data["inbox_id"]], "max_open_chats": 10000,
    }).raise_for_status()
    return email
