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
request can go to either one.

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

1. Take the lock.
2. Find active agents who are online, can access the inbox and are below their limit.
3. Choose the one who was assigned a chat longest ago, and give them the next number from a sequence.
4. Commit. This releases the lock.

With no eligible agent the conversation stays open and unassigned: that is the queue. It is processed oldest first when
an agent comes online, a chat ends, access changes, and every 10 seconds as a safety net. Transfers, status changes and
access changes take the same lock first, so a chat cannot be handed to an agent who is being removed.

**Cost:** assignments happen one after another. That suits the required 20 per second; a much larger system would use
one lock per inbox.

## Security

| Threat | Protection |
|---|---|
| Agent reaches admin functions or another inbox | Role and access are read from the database on every request, and for every live event |
| Visitor reads another visitor's chat | The signed token names the visitor; every query filters by it; a foreign id gives 404 |
| Widget used on another website | The server compares `Origin` with the inbox allowlist for HTTP and WebSocket |
| Password guessing | Argon2, lockout after 5 failures, limits per IP, same answer for unknown emails |
| Script injection | React escaping, `textContent` in the widget, Content-Security-Policy |
| SQL injection | Queries are built with SQLAlchemy parameters only |
| Stolen session | Tokens expire; changing a password or deactivating an agent ends their sessions and sockets |
| Flooding | Redis limits per visitor and IP, frame limit per socket, bounded send queues |
