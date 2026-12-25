# Database schema

The schema is defined in `backend/app/models` and created by Alembic (`backend/migrations`). All ids are UUIDs.

```mermaid
erDiagram
  users ||--o{ inbox_agents : "has access through"
  inboxes ||--o{ inbox_agents : ""
  inboxes ||--o{ prechat_fields : "form"
  inboxes ||--o{ visitors : ""
  inboxes ||--o{ conversations : ""
  visitors ||--o{ conversations : ""
  users |o--o{ conversations : "assigned to"
  conversations ||--o{ messages : "timeline"
  conversations ||--o{ transcripts : ""
  conversations ||--o{ conversation_reads : ""
  users ||--o{ conversation_reads : "has read up to"

  users {
    uuid id PK
    string email UK
    string password_hash
    string role "admin, agent"
    bool is_active
    bool all_inboxes
    string availability "online, busy, offline"
    int max_open_chats
    int token_version "raised to end sessions"
    bigint last_assigned_no "round-robin position"
  }
  inboxes {
    uuid id PK
    string name
    string website_url
    string[] allowed_origins
    string greeting
    string theme_color
    bool auto_assign
    bool is_enabled
    string widget_key UK
    bool prechat_enabled
  }
  inbox_agents {
    uuid inbox_id PK, FK
    uuid user_id PK, FK
  }
  prechat_fields {
    uuid id PK
    uuid inbox_id FK
    int position
    string label
    string type
    bool required
    text[] options
  }
  visitors {
    uuid id PK
    uuid inbox_id FK
    string user_agent
    string page_url
    string ip
  }
  conversations {
    uuid id PK
    uuid inbox_id FK
    uuid visitor_id FK
    uuid assignee_id FK "null means queued"
    string status "open, pending, resolved"
    jsonb prechat_answers "snapshot"
    string visitor_name
    string visitor_email
    int last_seq
    datetime last_activity_at
    int unread_visitor
    uuid last_replier_id FK
    int resolution_no
  }
  messages {
    uuid id PK
    uuid conversation_id FK
    int seq
    string kind "message, note, event"
    string sender_type "visitor, staff, system"
    uuid sender_id FK
    string sender_name "kept if the agent is deleted"
    string event_type
    text body
    uuid client_id
  }
  conversation_reads {
    uuid conversation_id PK, FK
    uuid user_id PK, FK
    int read_seq
  }
  canned_replies {
    uuid id PK
    string title UK
    text body
  }
  transcripts {
    uuid id PK
    uuid conversation_id FK
    int resolution_no
    int up_to_seq
    string to_email
    string status "pending, sent, failed"
    int attempts
    datetime queued_at
    datetime sent_at
  }
```

## Constraints that protect correctness

| Constraint | Prevents |
|---|---|
| `messages (conversation_id, seq)` unique | Two rows in the same place of a timeline |
| `messages (conversation_id, sender_type, client_id)` unique | A retried message stored twice |
| `conversations (visitor_id)` unique where not resolved | Two active chats for one visitor |
| `transcripts (conversation_id, resolution_no)` unique | Two transcripts for one resolution |
| `canned_replies (title)` unique | Two canned replies that nobody can tell apart |
| Check constraints on role, status, kind, type | Values the code does not know |

## Indexes

| Index | Query |
|---|---|
| `conversations (assignee_id)` where open | Open chats per agent during assignment |
| `conversations (created_at)` where open and unassigned | The queue, oldest first |
| `conversations (inbox_id / assignee_id, last_activity_at)` and `(last_activity_at)` | Conversation lists |
| `messages (conversation_id, seq)` | History, "everything after N" and unread counts |
| `transcripts (queued_at)` where pending | Sweep for jobs that were lost |

## Choices

- **Transfers and activity are timeline rows**, because they are only read as part of the timeline.
- **Pre-chat answers are a snapshot** with label and type, so editing the form does not change old conversations.
- **Unread counts are not stored.** Each staff member has a read position per conversation, and the count is the number of visitor messages after it.
- **Roles are a column**, not a table: there are two fixed roles.
- **Links for a new password have no table.** They are signed tokens that end when `token_version` changes, see decision 26.
- **Deleting an agent** keeps their messages: `sender_id` becomes null and `sender_name` remains.
