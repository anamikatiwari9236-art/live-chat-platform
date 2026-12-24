# WebSocket events

Every frame is JSON with a `type`. Server frames put their content in `data`. The first client frame must be `auth`,
within 10 seconds. Tokens are sent in this frame rather than the URL, so that they do not appear in logs.

Clients send `ping` every 25 seconds; the server closes a socket that is silent for 90 seconds.

## Visitor: `/ws/visitor`

The `Origin` header must be on the inbox's allowlist, and the conversation must belong to the token's visitor.

### Client to server

| Type | Fields | Meaning |
|---|---|---|
| `auth` | `token`, `conversation_id`, `after` | Sign in and get the history after this `seq` |
| `message.send` | `client_id` (UUID), `body` | Send. Safe to repeat with the same `client_id` |
| `sync` | `after` | Ask for messages after this `seq` |
| `typing` | `is_typing` | |
| `read` | | Clear the unread counter |
| `ping` | | |

### Server to client

| Type | Data |
|---|---|
| `ready` | `conversation_id`, `status`, `unread`, `instance` |
| `messages.sync` | `messages` (list of visitor messages), `has_more` |
| `message.created` | a visitor message |
| `message.ack` | `client_id` and the stored message. Sent after the commit |
| `message.error` | `client_id`, `code` (`rate_limited`, `rejected`, `server_error`), `message`, `retry`. Without `retry` the message is never accepted, for example because it is too long |
| `conversation.status` | `status` |
| `typing` | `is_typing` |
| `resync` | Events may have been missed: send `sync` |
| `error` | `code`, `message` for any other frame that is not valid |
| `pong` | |

Visitor message: `id`, `seq`, `sender_type` (`visitor` or `staff`), `sender_name`, `body`, `created_at`.
Notes and activity events are never sent to visitors, so their `seq` values can have gaps.

## Staff: `/ws/staff`

Staff send messages over HTTP; this socket carries live updates.

### Client to server

| Type | Fields | Meaning |
|---|---|---|
| `auth` | `token` | |
| `subscribe` | `conversation_id` | Get the messages of a conversation that is open on screen |
| `unsubscribe` | `conversation_id` | |
| `typing` | `conversation_id`, `is_typing` | |
| `ping` | | |

### Server to client

| Type | Sent to | Data |
|---|---|---|
| `ready` | this socket | `user_id`, `instance` |
| `subscribed` | this socket | `conversation_id` |
| `conversation.updated` | all staff with access to the inbox. After an automatic assignment: the new agent, subscribers and admins | The conversation as in `GET /api/conversations`, without `unread_staff`: that number is different for every person |
| `conversation.read` | the person who read it, in all their tabs | `conversation_id`, `read_seq`: everything up to this message is read |
| `message.created` | the assignee and subscribers | `id`, `conversation_id`, `seq`, `kind`, `sender_type`, `sender_id`, `sender_name`, `event_type`, `body`, `created_at` |
| `typing` | the assignee and subscribers | `conversation_id`, `is_typing`, `name` (null when the visitor is typing) |
| `access.changed` | the affected user | Reload the profile, inboxes and lists |
| `resync` | everyone | Events may have been missed: reload |
| `error` | this socket | `code` (`forbidden`, `invalid_frame`), `message` |
| `pong` | this socket | |

`event_type` is one of `assigned`, `unassigned`, `transferred`, `resolved`, `reopened`, `pending`, `open`, `replier_changed`.

## Close codes

| Code | Meaning | Client should |
|---|---|---|
| 4401 | Not signed in, expired, or access withdrawn | Sign in again |
| 4403 | Origin not allowed | Stop |
| 4404 | No such conversation for this visitor | Forget it |
| 4429 | Too many frames | Reconnect later |
| 1008 | Silent for too long, or a binary frame | Reconnect |
| 1013 | Client reads too slowly | Reconnect |
