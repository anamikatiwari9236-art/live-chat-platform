# Load test

```
docker compose run --rm --build loadtest sh run.sh full 11m
```

The test simulates the load from the brief: 1,000 visitors and 50 agents on WebSockets, 200 messages per second and 20
new chats per second. The first minute connects everybody, then the full load runs for ten minutes. Agents also answer,
reload their lists and open chats. At the end `verify.py` compares every message that visitors and agents saw with the
database.

## Results

| Target | Measured |
|---|---|
| 1,000 visitors and 50 agents connected for 10 minutes | No connection was lost |
| 200 messages per second | 200 |
| Message from visitor to agent, p95 below 500 ms | **280 ms** |
| REST API, p95 below 300 ms | **250 ms** |
| 20 new chats per second, all assigned, none twice | 19.9 per second; 12,855 chats, each assigned once |
| Error rate below 0.5% | 0 of 36,356 REST requests |
| No message lost or stored twice | 0 of 124,809 |
| 1,000 chats over 10 agents, 100 ± 2 each | 100 each |

The REST target is met by all requests together, but not by each kind alone. A reply from an agent is above it, because
it needs the most steps in the database. Signing in is slow on purpose: it hashes the password.

| REST request | Count | p50 | p95 | p99 |
|---|---|---|---|---|
| Visitor session | 12,855 | 73 ms | 220 ms | 350 ms |
| Start a chat | 12,855 | 75 ms | 190 ms | 320 ms |
| Reply from an agent | 5,308 | 85 ms | 420 ms | 730 ms |
| List of chats | 3,513 | 54 ms | 260 ms | 470 ms |
| Open a chat | 1,719 | 35 ms | 170 ms | 280 ms |
| Sign in | 50 | 180 ms | 310 ms | 370 ms |

The files of all runs on this page are in [`loadtest/results`](../loadtest/results), for example Locust's report
(`full.html`) and the comparison with the database (`full-verify.txt`).

## Where it ran

One laptop did everything, including the load generator: Intel i5-1145G7 (4 cores, 8 threads), 16 GB, Windows 11 and
Docker Desktop with 7.6 GB. Because of the heat its processor slowed down from 2.2 to 1.7 GHz during the run.

This laptop has little to spare, so the numbers depend on what else it is doing. In an earlier run, with other programs
in use, the p95 was 630 ms for messages and 581 ms for REST. In another one, during a virus scan, it was 2.0 and 1.7
seconds. No message was lost in any run.

## What broke first, and what changed

In the order in which it was found:

| What broke or was slow | What changed |
|---|---|
| Database connections ran out. Every new chat held one while it waited for its turn to be assigned | The waiting happens in memory. Only one task per process holds a connection for the lock |
| One commit per assigned chat was too slow for 20 chats per second | All waiting chats are assigned together, with one commit |
| Uvicorn replaced busy workers after 5 seconds, which closed all their connections | The limit is 30 seconds |
| Redis connections ran out when many messages came at once | Calls that come up at the same time share one round trip |
| Every new chat was announced to all 50 agents: 1,000 events per second, more than all messages together | Only the new agent, admins and staff who have the chat open are told |
| Finding the next agent took 28 ms, because it counted the open chats of everybody online | It goes through the agents in turn and stops when it has enough: 0.6 ms |
| A visitor message took several database round trips while its chat was locked | One SQL statement. A message now costs the backend half the processor time |
| New visitors had to wait until an agent was chosen | They get their answer first, and the agent is chosen right after it |
| Agents who came online waited until all waiting chats were assigned. While other tests ran on the same laptop, this took a minute and ended in an error | They get their answer first too. With such an overload, made on purpose: 0.9 instead of 8.7 seconds |
| Python's garbage collector stopped everybody on a process for up to 0.3 seconds, about every ten seconds | It leaves out the 130,000 objects that the libraries create at the start |
| The load generator wrote its log to a folder on Windows. The file bridge and the virus scanner took processor time from the server | The log stays in memory |
| When 1,000 visitors connected within seconds from one address, 233 were refused. The limit was 1,500 new visitors a minute, and the load of the brief can reach 2,200 | The limit is 3,000 |

The same load for 160 seconds, one version right after the other. "Before" is commit `43a3b11`, which already had the
first three changes:

| | Before | After |
|---|---|---|
| Message from visitor to agent, p95 | 2,500 ms | 250 ms |
| REST API, p95 | 4,200 ms | 220 ms |
| Start a chat, p95 | 6,100 ms | 190 ms |
| New chats per second, 20 wanted | 5.4 | 19.9 |

The reasons and the costs of these changes are in [Technical decisions](decisions.md), numbers 5, 14 and 18 to 24.

## Failures during the load

The same load for 170 seconds. In a second terminal:

```
docker compose kill backend1          # after 85 seconds
docker compose up -d backend1         # 20 seconds later
docker compose restart redis          # after 130 seconds
```

- 525 clients lost their connection, and all of them came back without help. Half of them were back within 3.8 seconds,
  the last one after 9.2 seconds.
- None of the 26,536 messages was lost or stored twice.
- 43 of 10,481 REST requests failed (0.4%), all within 8 seconds after the kill.
- Redis needed no manual steps. After the restart the backends told their clients to fetch what they had missed.
- Messages written during an outage arrive after the reconnect, so the p95 for delivery was 7.3 seconds in this run.

## What would break next

The processor. At the end of the long run the two backends used 2.7 of the 8 threads and PostgreSQL 0.7. More traffic
needs another backend instance: one more service in `docker-compose.yml` and one more line in the Nginx configuration.
After that the limits would be the single Redis channel and the single assignment lock. Both can be split by inbox.
