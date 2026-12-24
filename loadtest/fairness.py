"""Round-robin fairness: 1,000 chats over 10 online agents must give 100 +/- 2 each."""
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

import setup_data

CHATS, AGENTS = 1000, 10
HOST = setup_data.HOST
run = setup_data.create(AGENTS)
for email in run["agents"]:
    login = requests.post(f"{HOST}/api/auth/login", json={"email": email, "password": setup_data.AGENT_PASSWORD})
    requests.put(f"{HOST}/api/me/availability", json={"availability": "online"},
                 headers={"Authorization": f"Bearer {login.json()['access_token']}"}).raise_for_status()


def start_chat(_) -> str:
    headers = {"Origin": setup_data.ORIGIN}
    session = requests.post(f"{HOST}/api/widget/sessions", json={"widget_key": run["widget_key"]}, headers=headers)
    session.raise_for_status()
    headers["Authorization"] = f"Bearer {session.json()['token']}"
    chat = requests.post(f"{HOST}/api/widget/conversations", json={"answers": {}}, headers=headers)
    chat.raise_for_status()
    return chat.json()["id"]


with ThreadPoolExecutor(20) as pool:
    ids = list(pool.map(start_chat, range(CHATS)))

admin = setup_data.admin_session()


def owner(chat_id: str) -> str:
    for _ in range(20):  # the agent is chosen after the visitor has got an answer
        if assignee := admin.get(f"{HOST}/api/conversations/{chat_id}").json()["assignee"]:
            return assignee["name"]
        time.sleep(0.5)
    return "unassigned"


with ThreadPoolExecutor(20) as pool:
    counts = Counter(pool.map(owner, ids))
for name, count in sorted(counts.items()):
    print(f"{name:20} {count}")
ok = len(counts) == AGENTS and all(98 <= c <= 102 for c in counts.values())
print("RESULT:", "OK" if ok else "FAILED")
sys.exit(not ok)
