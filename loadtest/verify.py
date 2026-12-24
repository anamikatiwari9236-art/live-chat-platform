"""After a run: compare what clients saw with what the database holds."""
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import psycopg

OUT = Path("out")
run = json.loads((OUT / "run.json").read_text())


def read(kind: str) -> list[str]:
    return [line for path in OUT.glob(f"{kind}-*.txt") for line in path.read_text().split("\n") if line]


acked, delivered, started = read("acked"), read("delivered"), read("started")
offline = sorted(float(seconds) for seconds in read("reconnects"))
time.sleep(2)
with psycopg.connect(os.environ["DATABASE_DSN"]) as db:
    stored = {str(r[0]) for r in db.execute(
        "SELECT m.id FROM messages m JOIN conversations c ON c.id = m.conversation_id"
        " WHERE c.inbox_id = %s AND m.sender_type = 'visitor'", [run["inbox_id"]])}
    duplicates = db.execute(
        "SELECT count(*) FROM (SELECT 1 FROM messages m JOIN conversations c ON c.id = m.conversation_id"
        " WHERE c.inbox_id = %s AND m.sender_type = 'visitor'"
        " GROUP BY m.conversation_id, m.body HAVING count(*) > 1) d", [run["inbox_id"]]).fetchone()[0]
    gaps = db.execute(
        "SELECT count(*) FROM (SELECT c.id FROM conversations c JOIN messages m ON m.conversation_id = c.id"
        " WHERE c.inbox_id = %s GROUP BY c.id HAVING max(m.seq) <> count(*)) g", [run["inbox_id"]]).fetchone()[0]
    per_agent = Counter(dict(db.execute(
        "SELECT coalesce(u.email, 'unassigned'), count(*) FROM conversations c LEFT JOIN users u ON u.id = c.assignee_id"
        " WHERE c.inbox_id = %s GROUP BY 1", [run["inbox_id"]]).fetchall()))
    repeated_assignment = db.execute(
        "SELECT count(*) FROM (SELECT 1 FROM messages m JOIN conversations c ON c.id = m.conversation_id"
        " WHERE c.inbox_id = %s AND m.event_type = 'assigned' GROUP BY c.id HAVING count(*) > 1) a",
        [run["inbox_id"]]).fetchone()[0]
    seconds_to_assign = db.execute(
        "SELECT percentile_cont(ARRAY[0.5, 0.95, 1]) WITHIN GROUP (ORDER BY extract(epoch FROM m.created_at - c.created_at))"
        " FROM messages m JOIN conversations c ON c.id = m.conversation_id"
        " WHERE c.inbox_id = %s AND m.event_type = 'assigned'", [run["inbox_id"]]).fetchone()[0]

unassigned = per_agent.pop("unassigned", 0)
results = {
    "all REST requests, ms (p50, p95, p99)": tuple(run["rest_ms"]),
    "conversations started": len(started),
    "conversations unassigned": unassigned,
    "conversations assigned more than once": repeated_assignment,
    "chats per agent (min, max)": (min(per_agent.values(), default=0), max(per_agent.values(), default=0)),
    "seconds until assigned (p50, p95, max)": tuple(round(s, 2) for s in seconds_to_assign or []),
    "messages acknowledged to visitors": len(acked),
    "acknowledged but not stored (lost)": len(set(acked) - stored),
    "acknowledged but never reached the agent": len(set(acked) - set(delivered)),
    "stored twice": duplicates,
    "conversations with a gap in seq": gaps,
    "client disconnects": len(read("disconnects")),
    "clients that came back": len(offline),
    "seconds without connection (median, max)": (offline[len(offline) // 2], offline[-1]) if offline else None,
}
for name, value in results.items():
    print(f"{name:45} {value}")
failed = [unassigned, repeated_assignment, len(set(acked) - stored), len(set(acked) - set(delivered)), duplicates, gaps]
print("\nRESULT:", "FAILED" if any(failed) or not acked else "OK")
sys.exit(bool(any(failed) or not acked))
