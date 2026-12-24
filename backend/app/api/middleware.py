import logging
import time
from urllib.parse import quote

from starlette.datastructures import MutableHeaders
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)

WIDGET_PREFIX = "/api/widget/"
HEALTH_PATH = "/api/health"
SLOW_SECONDS = 1


class WidgetCorsMiddleware:
    """CORS for the widget API, whose allowed origins differ per inbox.

    A preflight carries no widget key, so it cannot be judged and is always answered. The real
    request is checked in check_origin(); only then does the response get a CORS header.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(WIDGET_PREFIX):
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        if scope["method"] == "OPTIONS" and b"origin" in headers:
            await Response(status_code=204, headers={
                "Access-Control-Allow-Origin": headers[b"origin"].decode("latin-1"),
                "Access-Control-Allow-Methods": "GET, POST",
                "Access-Control-Allow-Headers": "Authorization, Content-Type",
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            })(scope, receive, send)
            return

        state = scope.setdefault("state", {})

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                response_headers.append("Vary", "Origin")
                if origin := state.get("cors_origin"):
                    response_headers["Access-Control-Allow-Origin"] = origin
            await send(message)

        await self.app(scope, receive, send_with_cors)


class RequestLogMiddleware:
    """Writes one line per HTTP request: what was asked, the answer and how long it took.

    Slow requests and server errors are warnings, so they are easy to find. Work that goes on in the
    background after the answer is not counted, because nobody waits for it. The query string is left
    out, because it can hold personal data. quote() keeps a line break in the address from starting a
    line that looks like one of ours.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status, answered = 500, None  # stays like this if the code fails before it answers

        async def send_and_note(message: Message) -> None:
            nonlocal status, answered
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)
            answered = time.perf_counter()

        try:
            await self.app(scope, receive, send_and_note)
        finally:
            seconds = (answered or time.perf_counter()) - started
            if status >= 500 or seconds > SLOW_SECONDS:
                level = logging.WARNING
            elif scope["path"] == HEALTH_PATH:  # Docker asks every few seconds
                level = logging.DEBUG
            else:
                level = logging.INFO
            log.log(level, "%s %.200s %d in %.0f ms",
                    scope["method"], quote(scope["path"]), status, seconds * 1000)
