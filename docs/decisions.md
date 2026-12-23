# Technical decisions

Each entry gives the choice, the reason, and what it costs.

1. **PostgreSQL is the source of truth; Redis only carries notifications.** A message is committed before it is acknowledged or published. If Redis loses an event, clients fetch what they missed by sequence number.
2. **Every timeline row has a per-conversation `seq`.** It is allocated while the conversation row is locked, so commit order equals `seq` order and "give me everything after N" can never skip a row. Cost: writes within one conversation are serialised, which is what a chat needs anyway.
3. **Clients generate a `client_id` UUID per message.** A retry with the same id returns the stored row. This gives at-least-once sending with exactly-once *storage*. We do not claim exactly-once delivery: clients drop repeats by `seq`.
4. **One Redis channel for all events.** Each instance receives every event and delivers it to its own sockets. Simple to reason about and ample for 2 instances; with dozens of instances, split into a channel per inbox.
5. **Assignment is serialised by one PostgreSQL advisory lock.** Picking an agent reads several rows (availability, access, open count), so locking a single row is not enough. The next agent is the eligible one assigned longest ago. New chats are saved first and then assigned in batches, so many chats share one commit. The brief suggests Redis for assignment state; PostgreSQL is used so that a Redis restart cannot lose or corrupt it, and so assignment commits together with the conversation.
6. **Availability is stored in PostgreSQL; liveness is a Redis heartbeat.** An agent who chose "online" is switched to offline 60 seconds after their last socket disappears.
7. **The transcript row is an outbox.** It is inserted in the same transaction as "resolved", so a Redis outage cannot lose the email. A sweeper re-queues rows that are still pending.
8. **Staff permissions are read from the database on every request**, not from the JWT. Deactivating an agent or changing access takes effect at once. Cost: one indexed query per request.
9. **Rate limits fail open.** If Redis is down, chats continue without throttling. Availability was preferred over strictness for a short outage.
10. **WebSocket tokens travel in the first frame, not the URL**, so they do not end up in access logs.
11. **Transfers and activity live in the message timeline**, not in separate tables. They are only ever read as part of the timeline.
12. **The dashboard has its own small design system instead of a UI library.** Colours, type, spacing and radius are CSS variables in `dashboard/src/styles.css`; buttons, fields, dialogs, tabs, toasts and empty states are shared in `components/ui.jsx`. It follows Material Design 3 ideas (tonal colours, separate panes, clear hierarchy) with its own look: a dark teal and coral palette, and a speech-bubble corner on icons, messages and the chat button. The two small charts are plain HTML in `components/charts.jsx`, and the Figtree font is served by the app. The widget uses the visitor's system font, so customer websites download nothing extra.
13. **The admin overview is built from existing endpoints.** It needed no backend change. Chat counts are exact up to 500, the most the API returns at once, and then show "500+".
