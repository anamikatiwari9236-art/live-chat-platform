# Live Chat Support Platform

A self-hosted live chat platform. A business pastes one script tag into its website; visitors chat with
agents, who receive conversations by round robin and work in a shared dashboard.

Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL, Redis, Celery, React, plain JavaScript widget, Nginx, Docker Compose.

**[Demo video](https://drive.google.com/file/d/18Fps6QQlOKEAGnk0-D-gp37lNUtjkbLu/view?usp=sharing)** (9 minutes): admin setup, the widget
on the demo website, a live chat, round robin, a transfer and the load test.

## Start

You need Docker with Compose. From a fresh clone:

```
docker compose up --build
```

No `.env` file is required. The first start builds the images, runs the migrations, generates token
signing keys and creates the admin account.

| What | Address |
|---|---|
| Dashboard | http://localhost:8088 |
| Demo website with the widget | http://localhost:8092 |
| The same page on an origin that is **not** allowed | http://localhost:8093 |
| API documentation (OpenAPI) | http://localhost:8088/api/docs |
| Mailpit, shows all emails that the app sends | http://localhost:8025 |

**Seeded admin:** `admin@yopmail.com` / `Admin@1234567`. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` before the first
start to use something else. They only count while there is no admin yet.

**Another admin:** sign in and choose **Agents → New agent** with the role **Admin**.

**Forgotten password:** click **Forgot password?** on the sign-in page and open the link in the email, which arrives in
Mailpit. An admin can also set a new password for somebody under **Agents → Edit**.

### Try it in two minutes

1. Sign in to the dashboard as the admin. Under **Agents**, create an agent with access to "Demo website".
2. In a private window, sign in as that agent and set the status to **Online**.
3. Open the demo website, click **Chat**, fill in the form and send a message. It appears in the agent's list.
4. Transfer the chat, reply as the admin, then resolve it and look for the transcript in Mailpit.

## Documents

- [Architecture](docs/architecture.md): components, data flow, how a message reaches another instance
- [Database schema](docs/database.md): ER diagram and indexes
- [WebSocket events](docs/websocket-events.md): every event and payload
- [Technical decisions](docs/decisions.md): what was chosen, why, and the cost
- [Load test](docs/load-test.md): results, what broke first and what changed
- [Security check](docs/security-check.md): results of an OWASP ZAP scan, what was fixed and which warnings stay
- [Requirement checklist](docs/requirements.md)

## Folders

| Folder | Contents |
|---|---|
| `backend/app/api` | HTTP routes and WebSocket endpoints: input, authentication, output |
| `backend/app/services` | Business rules: access, assignment, messages, conversations, form validation, reports |
| `backend/app/realtime` | Redis events, connected sockets, periodic tasks |
| `backend/app/models`, `schemas`, `core` | Tables, request and response bodies, configuration and security |
| `backend/app/worker.py` | Celery jobs for emails: transcripts and links for a new password |
| `backend/migrations` | Alembic migrations |
| `dashboard` | React app; the role decides which pages are shown. `styles.css` holds the design tokens, `components/ui.jsx` and `overlays.jsx` the shared components |
| `widget`, `demo` | `widget.js` and the demo website |
| `infra/nginx` | Load balancer |
| `loadtest` | Locust scenario, result verification, fairness check |

## Tests

```
docker compose run --rm --build tests
```

The suite starts two real server processes on one database and one Redis, and talks to them over HTTP and
WebSocket. It runs in four parallel workers, each with its own database. It does not touch the data of the running app.

## Logs

```
docker compose logs -f backend1 backend2     # requests, warnings and errors
docker compose logs -f worker                # emails
```

| Level | What it shows |
|---|---|
| `INFO` | Every request with its answer and how long it took, who signed in and who chose a new password |
| `WARNING` | Requests that failed or took more than a second, failed and locked sign-ins, refused password links, refused websites, reached rate limits, a lost Redis connection |
| `ERROR` | Unexpected errors with the full trace, and transcripts that could not be sent |
| `DEBUG` | Off by default. The way of each message: stored, published, received by each process, sent to how many sockets |

To follow one message, set `LOG_LEVEL=DEBUG` in `.env`, run `docker compose up -d` and look for the id of the
conversation, which is also in the address of the dashboard page. Message text, passwords, tokens and query strings are
never logged. Email addresses of staff and IP addresses appear with sign-ins and forgotten passwords.

## Load test

With the stack running:

```
docker compose run --rm --build loadtest sh run.sh smoke 90s     # quick check
docker compose run --rm --build loadtest sh run.sh full 11m      # 1,000 visitors held for 10 minutes
docker compose run --rm --build loadtest python fairness.py      # 1,000 chats over 10 agents
```

It signs in as the admin with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. If you changed that password in the app, put the new
one into `.env`.

Results are written to `loadtest/results`. After each run `verify.py` compares every message that clients saw
with the database, to count lost and duplicated messages. The results so far, and what they changed, are in
[docs/load-test.md](docs/load-test.md).

## Configuration

Copy `.env.example` to `.env` to change anything. All values are optional.

| Variable | Default | Meaning |
|---|---|---|
| `APP_PORT`, `DEMO_PORT`, `BLOCKED_DEMO_PORT`, `MAILPIT_PORT` | 8088, 8092, 8093, 8025 | Host ports |
| `PUBLIC_URL` | `http://localhost:8088` | Address used in snippets and emails. Change it together with `APP_PORT` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | `livechat` | Database, reachable only inside the Docker network |
| `JWT_SECRET`, `VISITOR_TOKEN_SECRET` | generated | Token signing keys |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | see above | First admin |
| `BACKEND_WORKERS` | 2 | Processes per backend instance; each can use one CPU core |
| `LOG_LEVEL` | `INFO` | `DEBUG` also logs the way of each message, see [Logs](#logs) |
| `DEFAULT_MAX_OPEN_CHATS` | 500 | Limit for new agents; editable per agent |
| `MAX_MESSAGE_LENGTH` | 4000 | Characters per message |
| `LOGIN_PER_MINUTE_PER_IP` | 100 | Sign-ins and requests for a new password, together |
| `LOGIN_MAX_FAILURES`, `LOGIN_LOCK_SECONDS` | 5, 300 | Lockout after failed logins |
| `PASSWORD_RESET_MINUTES`, `PASSWORD_EMAILS_PER_HOUR` | 30, 5 | How long a link for a new password works, and how many one address gets |
| `SESSIONS_PER_MINUTE_PER_IP` | 3000 | New widget sessions |
| `MESSAGES_PER_10S_PER_VISITOR` | 20 | Visitor messages |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Mailpit | Outgoing email. With a user name, the mail server must offer STARTTLS and have a valid certificate |

For a real deployment, set your own admin email address and passwords, put TLS in front of Nginx and lower the two limits below.

## Assumptions

- **Limits suit the load test.** `DEFAULT_MAX_OPEN_CHATS` and `SESSIONS_PER_MINUTE_PER_IP` are high because the test
  opens thousands of chats from one IP address. Something like 10 and 30 is sensible in production.
- **Only agents receive automatic assignments.** Admins can take a chat or be a transfer target.
- **Only open chats count towards an agent's limit**, not pending ones.
- **A visitor has one active conversation.** After it is resolved they start a new one. Staff can reopen a resolved
  conversation unless the visitor already has a newer one.
- **One transcript per resolution.** Resolving again after reopening sends a new transcript.
- **Disabling an inbox** stops new chats; conversations already running can finish.
- **An agent whose last connection has been gone for 60 seconds** is set to offline.
- **Canned replies belong to the whole team.** Admins write them, all staff can use them in every inbox.

## Deviation from the suggested stack

The brief suggests Redis for assignment state. It is kept in PostgreSQL, so that an assignment commits in the same
transaction as the conversation and a Redis restart cannot lose it. Redis is still used for cross-instance events,
presence, rate limits and the job queue.

## Known gaps

- Of the optional extras, canned replies and the reports page are built. AI bot and attachments are not.
- No refresh tokens. A login lasts 8 hours.
- When an agent goes offline, chats already assigned to them stay with them until someone transfers them.
- New messages in chats that are unassigned or belong to somebody else are pushed only to staff who have that chat
  open. In the lists **Unassigned** and **All** they show up within 5 seconds, like chats that were assigned
  automatically to somebody else.
- No sound and no notifications from the browser; the unread number is also in the title of the tab.
- No search in the conversation list.
- The origin check relies on the `Origin` header. Browsers cannot fake it, but other programs can, so it stops other
  websites and not scripts. Visitor tokens and rate limits cover that case.
- If Redis is down, rate limits and login lockout are not enforced until it returns.
- A transcript could be sent twice if the worker crashes in the moment between the mail server accepting the email and
  the database commit. Both copies would have the same Message-ID.
- PostgreSQL, Redis and Nginx run as single containers, so each is a single point of failure.
