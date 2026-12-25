# Security check

The running app was scanned with OWASP ZAP 2.17.1 on 25 December 2026. ZAP attacked all addresses of the staff API as
the admin and again without a login, the widget API as a visitor, then the dashboard and the demo website. These are the
results after the fixes below.

| Scan | Rules passed | Warnings | Failed | High findings |
|---|---|---|---|---|
| Staff API, signed in as the admin | 117 | 4 | 0 | 0 |
| Staff API, without a login | 120 | 1 | 0 | 0 |
| Widget API, as a visitor | 120 | 1 | 0 | 0 |
| Dashboard | 141 | 2 | 0 | 0 |
| Demo website | 137 | 6 | 0 | 0 |

`pip-audit` and `npm audit` know no vulnerabilities in the Python and JavaScript packages that are used.

## Found and fixed

- **A NUL character in a text field ended in an error 500**, because PostgreSQL cannot store it. Further requests, with
  odd values in every field, showed the same for half an emoji. No data leaked, but the server should refuse such text
  and not fail. Now one check in the base class of all input models answers 422.
- **A refusal repeated the value that was sent**, for example a password that is too short. It no longer does.
- **The demo website could be shown in a frame of another website.** It now sends the headers against that.

`backend/tests/test_bad_input.py` keeps the first two from coming back.

## Warnings that stay

| Warning | Why |
|---|---|
| Site only uses HTTP | TLS belongs in front of Nginx in a real deployment, see the README |
| Script from another server, without an integrity checksum | That is how the widget works. A checksum in the snippet would break the chat on every customer website with each new version of `widget.js` |
| No Content-Security-Policy and Permissions-Policy on the demo website | It stands for the website of a customer. The dashboard sends both, with strict rules |
| A private IP address in an answer | It is the address of the visitor, which staff may see. Behind Docker on one computer it is a private one |
| SQL code in an answer | An earlier test had used `DROP TABLE users` as the name of an inbox and of a canned reply. It was stored and shown as plain text |
| Unexpected content type | Unknown addresses outside `/api` show the dashboard page, as usual for an app with client-side routes |
| No Cross-Origin-Embedder-Policy and -Opener-Policy | They separate a page from others that it opens or loads. The dashboard loads nothing from other servers and opens other websites with `noopener`, which has the same effect |

## Repeat it

With the app running, about three minutes each:

```
docker run --rm --network livechat_internal ghcr.io/zaproxy/zaproxy:stable zap-api-scan.py -t http://nginx/api/openapi.json -f openapi
docker run --rm --network livechat_internal ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t http://nginx/
```

The first command attacks the API and leaves test data behind, so use an empty copy of the app.
