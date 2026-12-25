# Requirement checklist

Taken from the assignment brief. "Where" names the module that owns the requirement.

| # | Requirement | Where |
|---|---|---|
| 1 | Admin and Agent roles, email + password login, argon2, JWT, seeded admin | `api/auth.py`, `core/security.py`, `bootstrap.py` |
| 2 | Create, edit, enable, disable inboxes; origins, greeting, colour, auto-assign, public key, snippet | `api/inboxes.py`, dashboard Inboxes page |
| 3 | Pre-chat form: toggle, add, remove, reorder, edit; server-side validation | `services/prechat.py` |
| 4 | Agents: add, edit, deactivate, delete; per-inbox or all-inbox access; online/busy/offline | `api/agents.py`, `services/access.py` |
| 5 | Round robin with max open chats, queue, safe across two instances | `services/assignment.py` |
| 6 | Transfer to an agent or admin, optional note, target must have access | `services/conversations.py` |
| 7 | Real-time chat, persist before ack, ordered history, typing, unread, resume | `services/messages.py`, `realtime/` |
| 8 | Conversation list filters, conversation view, open/pending/resolved, reopen | `api/conversations.py`, dashboard |
| 9 | Staff-only timeline events, one per change | `services/timeline.py` |
| 10 | Transcript email in a worker, with retries, not sent twice | `worker.py` |
| 11 | Load targets, instance kill, Redis restart, fairness 100 +/- 2 | `loadtest/`, results in `docs/load-test.md` |
| 12 | Origin allowlist, visitor isolation, WS auth, XSS, rate limits, lockout, UUIDs | `api/deps.py`, `core/ratelimit.py`, widget |
| + | Optional extra: reports page with chats per agent and first response time | `services/reports.py`, dashboard Reports page |
| + | Optional extra: canned replies | `api/canned_replies.py`, dashboard Canned replies page and reply box |
| + | Not in the brief: a forgotten password is replaced with a link by email | `api/auth.py`, `worker.py`, dashboard sign-in page |
