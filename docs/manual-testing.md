# Manual testing guide

Follows the checks in the assignment brief. Start the stack first with `docker compose up --build`.

| Open | Address |
|---|---|
| Dashboard | http://localhost:8088 |
| Demo website (allowed) | http://localhost:8092 |
| Demo website (blocked origin) | http://localhost:8093 |
| Emails | http://localhost:8025 |
| API | http://localhost:8088/api/docs |

Each browser tab has its own sign-in, so an admin and several agents can be open side by side in different tabs.
To act as a second visitor, open the demo website in a private window.

## 1. Set up

1. Sign in as `admin@example.com` / `ChangeMe-Admin-1`.
2. **Agents → New agent**: create Asha, Ben and Chen, each with access to "Demo website".
3. **Inboxes → New inbox**: create a second inbox, "Shop B", with website and allowed origin `https://shop-b.example`.
4. Sign in as each agent in a new tab. Set the status (bottom left) to **Online** for Asha.
5. As admin, look at **Overview**: it shows waiting chats, open chats and who is online.

## 2. Widget and pre-chat form

| Do | Expect |
|---|---|
| Open the demo website and click **Chat** | The form asks for a name and email |
| Submit it empty | Each required field shows an error |
| Fill it in, start the chat and send a message | The message appears for Asha within a moment |
| As admin, open **Inboxes → Demo website → Pre-chat form**: add a dropdown field, move it up, save the form. Open the demo website in a private window | The new field is there, in the new place, without rebuilding anything |
| Turn the form off and save. Use a new private window | The widget goes straight to the message box |
| Open http://localhost:8093 | No chat button. The browser console shows the refused request |
| In **Settings**, turn off **Chat is enabled** and save. Use a new private window | No chat button, so no new chat can start. Turn it on again afterwards |

## 3. Live chat

| Do | Expect |
|---|---|
| Make the browser window as narrow as a phone | Dashboard and widget fit, nothing scrolls sideways |
| Type in the widget without sending | "is typing…" in the agent's view |
| Close the widget panel, then reply as the agent | An unread number on the chat button |
| Reload the demo website | The conversation is still there, nothing is repeated |
| In the browser's developer tools set the network to Offline, send a message, then go back online | "Reconnecting…", the message is pale, then it is delivered once |
| Send `<script>alert(1)</script>` as a message and as the name in the form | Shown as plain text on both sides |
| As admin, open Asha's chat and reply | The visitor and Asha see it at once. The timeline says "Admin started replying" |
| Send more than 20 messages within 10 seconds | Sending slows down. Nothing is lost |

## 4. Assignment, queue and transfer

| Do | Expect |
|---|---|
| Set Asha, Ben and Chen online and start 3 chats from separate private sessions | One each |
| Set everyone offline and start a chat | It stays under **Unassigned** |
| Set Ben online | The waiting chat is assigned to Ben |
| As Ben, click **Transfer** on the right, pick Chen and add an internal note | Both dashboards update. The timeline shows the transfer and the note; the visitor sees neither |
| Look at the transfer list for this chat | Only staff with access to the inbox are offered |
| Transfer it to the admin | Works the same way |

For 30 chats over 3 agents and for simultaneous chats on both instances, use the automated tests in section 7.

### Unread numbers

| Do | Expect |
|---|---|
| As Asha, open one chat. Send messages in another chat of hers | A number next to that chat, in the menu and in the title of the tab |
| Open that chat | It starts at the line "New messages", and the numbers go away |
| Reload the page | The numbers stay as they were |
| As admin, open a chat with unread messages of Asha | The number goes away for the admin only. Asha still sees hers |
| Keep a chat open as Asha, switch to another browser tab and send a message as the visitor | It counts as unread until Asha comes back to the tab |
| Open the same chat in two tabs of one agent | Reading it in one tab clears the number in the other |

### Reports

| Do | Expect |
|---|---|
| As a visitor, send a message in a new chat. Reply as the agent after about 20 seconds. As admin, open **Reports** | The chat counts for that agent, with a first response time of about 20 seconds |
| Add an internal note in a chat nobody has answered | "Answered" does not change: the visitor cannot see a note |
| Choose **30 days** | The same numbers for a longer period |

### Canned replies

| Do | Expect |
|---|---|
| As admin, open **Canned replies → New reply** and write one with the title "Opening hours" | It is in the list |
| Write another one with the same title | The form says that the title is taken |
| As Asha, open a chat, type "Hello" and click the lightning button next to the reply box. Pick "Opening hours" | The text stands behind "Hello". Nothing is sent until Asha clicks **Send** |
| Look at Asha's menu | No page for canned replies: only admins write them |

## 5. Permissions

1. As admin, give Chen access to "Shop B" only. Chen's list no longer shows chats of the demo website, immediately.
2. As Ben, copy the address of an open chat and open it in Chen's tab. The page says there is no access.
3. In the API page, call `POST /api/auth/login` as Ben, copy `access_token`, click **Authorize** and paste it. Then call
   `GET /api/agents`: the answer is 403.
4. As admin, open **Agents**, click **⋯** next to Ben, then **Deactivate**. Ben is signed out at once.
5. Enter a wrong password 5 times. The account is locked for 5 minutes, even with the right password.

### Forgotten password

| Do | Expect |
|---|---|
| On the sign-in page click **Forgot password?**, enter Asha's email address and open the link in Mailpit | A page to choose a new password |
| Save a new password while Asha is signed in elsewhere | Asha is signed out there at once. Only the new password works, also if the account was locked |
| Open the same link again and save another password | The page says that the link was already used |
| Ask for a link for an address without an account | The same page as before, and no email in Mailpit |
| Ask 6 times for the same address | The sixth time is refused |

## 6. Resolve, email and failures

| Do | Expect |
|---|---|
| Resolve a chat whose form had an email address | The widget says the chat has ended. One email in Mailpit, without notes or events |
| Reopen it from the dashboard | The visitor can write again |
| `docker compose stop mailpit`, resolve a chat, wait a few seconds, `docker compose start mailpit` | The email arrives after a retry |
| `docker compose kill backend1` during a chat | The chat goes on through the other instance. Bring it back with `docker compose up -d backend1` |
| `docker compose restart redis` during a chat | Live updates pause briefly and continue without any manual step |

## 7. Automated checks

```
docker compose run --rm tests                                              # everything
docker compose run --rm tests pytest -v tests/test_assignment.py           # round robin, queue, concurrency
docker compose run --rm tests pytest -v tests/test_transfer.py
docker compose run --rm tests pytest -v tests/test_inbox_access.py tests/test_auth.py
docker compose run --rm tests pytest -v tests/test_widget.py               # origins, form, visitor isolation
docker compose run --rm tests pytest -v tests/test_messaging.py            # two instances, retries, reconnect
docker compose run --rm tests pytest -v tests/test_canned_replies.py tests/test_password_reset.py
docker compose run --rm loadtest python fairness.py                        # 1,000 chats over 10 agents
```

The fairness check and the load test create their own inbox, agents and chats in the running app. To return to an empty
system, run `docker compose down -v`, which deletes all data, and start again.
