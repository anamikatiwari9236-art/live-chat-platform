# Architecture

## Components

```mermaid
flowchart LR
  site["Customer website<br/>widget.js"] -->|HTTP + WebSocket| nginx
  dash["Dashboard<br/>(React)"] -->|HTTP + WebSocket| nginx
  nginx["Nginx<br/>load balancer"] --> b1["Backend 1<br/>FastAPI"]
  nginx --> b2["Backend 2<br/>FastAPI"]
  b1 & b2 --> pg[("PostgreSQL<br/>source of truth")]
  b1 & b2 <-->|"events, presence,<br/>rate limits"| redis[("Redis")]
  b1 & b2 -->|jobs| redis
  redis --> worker["Celery worker"]
  worker --> pg
  worker -->|SMTP| mail["Mailpit"]
```

The backend is a modular monolith. Routes (`api`) handle input and authentication, `services` hold the rules and own
the transactions, `realtime` moves events. Both instances run the same code and keep no state that matters: any
request can go to either one. Each instance runs two worker processes, because one Python process can use only one CPU
core. To the rest of the system a second process is the same as another instance.

## How a message reaches an agent on another instance

```mermaid
sequenceDiagram
  participant V as Visitor
  participant B1 as Backend 1
  participant PG as PostgreSQL
  participant R as Redis
  participant B2 as Backend 2
  participant A as Agent
  V->>B1: message.send (client_id, body)
  B1->>PG: lock conversation, next seq, insert, commit
  B1->>R: publish message.created
  B1-->>V: message.ack
  R-->>B1: event
  R-->>B2: event
  B2->>B2: which local sockets may see it?
  B2-->>A: message.created
```

1. The message is **committed before it is acknowledged**. An acknowledgement therefore means "stored".
2. Every instance receives every event from one Redis channel and passes it to its own sockets. The hub checks inbox
   access for each staff socket on every event.
3. The visitor gets a separate payload without staff ids. Notes and activity events have no visitor payload at all.

## Reliability

Redis Pub/Sub does not store messages, so live delivery alone can lose an event. Recovery comes from PostgreSQL.

| Failure | What happens |
|---|---|
| Visitor loses the network | The widget keeps unsent messages in an outbox in `localStorage`, reconnects with backoff and asks for everything after the last `seq` it has |
| Acknowledgement is lost | The widget sends again with the same `client_id`. A unique constraint means it is stored once and acknowledged again |
| A backend instance dies | Its clients reconnect through Nginx to the other one and catch up the same way |
| Redis restarts | Each instance subscribes again and tells its clients to resync. Rate limits are skipped meanwhile; transcripts wait in the database |
| Events arrive out of order | Clients sort by `seq` and ignore a `seq` they already have |

The guarantee is: **sent at least once, stored exactly once, shown once**. We do not claim exactly-once delivery over
the network.

## Round robin

An assignment takes a PostgreSQL advisory lock that both instances share, so only one happens at a time.

1. A new conversation is saved as open and unassigned: it is waiting. The visitor gets an answer now, and the next steps
   follow in the background.
2. Take the lock. Read the waiting conversations, oldest first, and the online agents who are below their limit.
3. For each conversation choose, among the agents with access to its inbox, the one who was assigned a chat longest ago,
   and give them the next number from a sequence.
4. Commit once for the whole batch. This releases the lock.
5. Tell the new agents and the admins, with one Redis call for the whole batch.

With no eligible agent the conversation keeps waiting. The queue is processed again when an agent comes online, a chat
ends, access changes, and every 10 seconds as a safety net, for example when an instance stops right after step 1.
An agent who comes online, resolves or transfers a chat gets the answer first, like the visitor in step 1.
Assigning in batches matters because each commit has to reach the disk: one commit per chat while holding the lock was
too slow for 20 chats per second. A process that finds the lock taken looks at the queue again 50 ms later. By then the
other process has usually assigned its chats too. Transfers, status changes and access changes take the same lock first
and do wait for it, so a chat cannot be handed to an agent who is being removed.

**Cost:** only one batch is assigned at a time in the whole system. A much larger system would use one lock per inbox.

## Security

| Threat | Protection |
|---|---|
| Agent reaches admin functions or another inbox | Role and access are read from the database on every request, and for every live event |
| Visitor reads another visitor's chat | The signed token names the visitor; every query filters by it; a foreign id gives 404 |
| Widget used on another website | The server compares `Origin` with the inbox allowlist for HTTP and WebSocket |
| Password guessing | Argon2, lockout after 5 failures, limits per IP, same answer for unknown emails |
| Misuse of "Forgot password?" | The link holds a signed token that works once, for 30 minutes, and never reaches a log. The answer is the same for unknown emails and takes the same time. One address gets at most 5 emails per hour |
| Script injection | React escaping, `textContent` in the widget, Content-Security-Policy |
| SQL injection | Queries are built with SQLAlchemy parameters only |
| Broken input | Every field has a type and a maximum length, unknown fields are refused. Text that PostgreSQL cannot store (NUL, half an emoji) gets a 422 instead of an error 500. A refusal never repeats the value that was sent, which may be a password |
| Stolen session | Tokens expire; a new password or deactivating an agent ends their sessions and sockets |
| Flooding | Redis limits per visitor and IP, frame limit per socket, bounded send queues |
