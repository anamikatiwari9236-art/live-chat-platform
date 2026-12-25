# Hosting on Vercel

`docker compose up` stays the normal way to run the project. The branch `hosted` adds a public copy on free plans, so
that people can look at the project without installing anything.

| What | Address |
|---|---|
| Dashboard | https://live-chat-support-platform.vercel.app |
| Demo website with the widget | https://acme-plants-demo.vercel.app |
| The same page on an origin that is **not** allowed | https://acme-plants-blocked.vercel.app |

## What replaces what

| `docker compose` | Hosted copy |
|---|---|
| Nginx: routes, security headers, caching | `rewrites` and `headers` in `vercel.json` |
| Two backend containers | The same `backend/Dockerfile`. Vercel decides how many instances run |
| Containers for the dashboard, the widget and the demo website | Static files, built with each deployment |
| PostgreSQL | Neon, free plan, Singapore |
| Redis | Upstash, free plan, Singapore, always encrypted |
| Celery worker | Left out: the backend runs the same Celery job itself |
| Mailpit | A real mail server, here Gmail |

## What is different

- **Transcript emails are real.** They go to the address that the visitor typed in. The backend sends the email before it
  answers the click on **Resolve**, because Vercel may stop a server that has nothing left to answer. This takes about as
  long as the mail server needs, up to 4 seconds in the tests. The visitor and the other agents see "resolved" at once. If
  the mail server refuses the email, the regular sweep tries again every 3 minutes, six times in total.
- **Emails with a link for a new password** are sent the same way, before the answer. So the answer takes longer when the
  address has an account. With `docker compose` nobody can see this difference, because the worker sends the email. If the
  mail server refuses the email, the person has to ask again.
- **A WebSocket lives for at most 5 minutes**, then Vercel closes it. The widget and the dashboard connect again by
  themselves and fetch what they missed, as they do after any lost connection. In a test of 6.5 minutes with 74 messages
  this took 0.4 seconds, and every message arrived once and in order.
- **A server takes new requests for about 5 minutes**, then Vercel starts the next one. The requests of that moment wait
  for it, about 4 seconds in the tests. The others are answered in about 0.2 seconds.
- **The backend sleeps** when nobody has been connected for 5 minutes. The first visit after that takes about 5 seconds.
  The regular tasks sleep too, so a new chat first checks which agents are really there, before one of them gets it.
- **The free plans have monthly limits.** The tightest is memory: Vercel includes 360 GB-hours, and an instance uses
  2 GB for as long as anybody is connected. That is about 180 hours, so close the tabs when you are done. Once a limit is
  used up, the copy stops until enough of the last 30 days has passed. `vercel billing usage` shows the numbers.

The results in [load-test.md](load-test.md) come from Docker Compose on a laptop. The hosted copy was not load tested.

## Deploy a change

Vercel is not connected to GitHub, so a push changes nothing online. With the [Vercel CLI](https://vercel.com/docs/cli),
in the root folder of this branch:

```
vercel login
vercel link --project live-chat-support-platform
vercel deploy --prod
```

If the change contains a new migration, run step 4 below before the deployment. It keeps all data and only adds what is
missing.

`vercel logs --since 15m` shows the log. Vercel keeps it for one hour.

## Set it up from zero

1. Create a project with `vercel project create <name>` and connect the folder with `vercel link`. Add one address for
   each demo website with `vercel domains add <address> <project>`. `vercel.json` recognises them by their names, which
   start with `acme-plants-`.
2. Create the database and the Redis. This also stores their addresses in the project:

   ```
   vercel integration add neon --name livechat-db --billing-plan free_v3 --meta region=sin1 -e production -e development
   vercel integration add upstash/upstash-kv --name livechat-redis --billing-plan free --meta primaryRegion=sin1 -e production -e development
   ```

3. Add these variables, each with `vercel env add <name> --environment production`:

   | Variable | Value |
   |---|---|
   | `JWT_SECRET`, `VISITOR_TOKEN_SECRET` | Two different long random values |
   | `PUBLIC_API_URL`, `PUBLIC_WIDGET_URL` | The address of the dashboard. Links in emails use it too |
   | `PORT` | `8000`, the port of the container |
   | `CELERY_TASK_ALWAYS_EAGER` | `true`: Celery runs the email job inside the backend |
   | `SMTP_HOST`, `SMTP_PORT` | `smtp.gmail.com` and `587`. Vercel blocks port 25. With an empty `SMTP_HOST` the app creates no transcripts |
   | `SMTP_USER`, `SMTP_PASSWORD` | A Gmail address and an [app password](https://support.google.com/accounts/answer/185833) for it. Gmail allows about 500 emails a day |
   | `SMTP_FROM` | `Live Chat Support <the same Gmail address>` |
   | `DB_POOL_SIZE`, `DB_POOL_RECYCLE` | `5` and `240`. Neon goes to sleep after 300 seconds without a query, so no connection gets that old |
   | `SESSIONS_PER_MINUTE_PER_IP`, `LOGIN_PER_MINUTE_PER_IP` | `30` and `20` |

4. Create the tables, the first admin and the demo inbox. This runs once on your own computer. Set `ADMIN_EMAIL`,
   `ADMIN_PASSWORD` and `DEMO_ORIGINS` (the address of the allowed demo website) in your shell first:

   ```
   docker build -t livechat-setup --target runtime backend
   vercel env run -- docker run --rm -e DATABASE_URL_UNPOOLED -e ADMIN_EMAIL -e ADMIN_PASSWORD -e DEMO_ORIGINS livechat-setup python -m app.bootstrap
   ```

5. `vercel deploy --prod`

Services and containers are beta features of Vercel, so their settings may still change.
