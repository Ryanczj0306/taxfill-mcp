"""What stands in front of every route: Host, Origin, the session cookie, the X-TaxFill header, a body cap, the
response headers, and a last catch so that no exception text leaves the process.

Any page the user has open can send requests to 127.0.0.1. The Host check stops DNS rebinding, the Origin and header
checks stop cross-site writes, and the cookie and the session key stop other programs that do not hold the launch token.
The key exists because a browser sends a 127.0.0.1 cookie to every port of it, so any local server could collect one.
"""
from __future__ import annotations

import hmac
import re
import secrets
import threading
from collections.abc import Callable

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from taxfill_web.errors import error_response, log_internal, moved

MAX_BODY = 1024 * 1024
MAX_PDF_MB = 20
# The one route that takes a file. The PDF and the few lines a browser puts around it.
UPLOAD = re.compile(r"/api/returns/[^/]+/filed/import")
MAX_UPLOAD = MAX_PDF_MB * 1024 * 1024 + 16 * 1024
KEY_HEADER = "x-taxfill-key"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; "
       "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
RESPONSE_HEADERS = {
    "Content-Security-Policy": CSP,
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _same(given: str, expected: str) -> bool:
    # Bytes, because compare_digest refuses non-ASCII text; "replace", because JSON can carry a lone surrogate.
    return hmac.compare_digest(given.encode("utf-8", "replace"), expected.encode("utf-8"))


class Session:
    """The launch token, good for one exchange, and the cookie and key it was exchanged for."""

    def __init__(self, token: str, port: int) -> None:
        if not token:
            raise ValueError("a launch token is required")
        # Browsers share cookies between the ports of one host, so the port is in the name.
        self.cookie_name = f"taxfill_session_{port}"
        self._token: str | None = token
        self._cookie: str | None = None
        self._key: str | None = None
        self.on_open: Callable[[], None] = lambda: None  # called once, when the token has been used
        self._lock = threading.Lock()

    def exchange(self, token: str) -> tuple[str, str] | None:
        """The new cookie and key, or None for a wrong or used token. A wrong guess does not use the token up."""
        with self._lock:
            if self._token is None or not _same(token, self._token):
                return None
            self._token = None
            self._cookie, self._key = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.on_open()
        return self._cookie, self._key

    def accepts(self, cookie_headers: list[str], keys: list[str]) -> bool:
        if self._cookie is None or self._key is None or len(keys) != 1 or not _same(keys[0], self._key):
            return False
        pairs = (part.strip().partition("=") for header in cookie_headers for part in header.split(";"))
        return any(name == self.cookie_name and _same(value, self._cookie) for name, _, value in pairs)


class _BodyTooLarge(Exception):
    pass


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, *, session: Session, port: int, max_body: int = MAX_BODY) -> None:
        self.app, self.session, self.max_body = app, session, max_body
        self.host = f"127.0.0.1:{port}"
        self.origin = f"http://{self.host}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = instead = False

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in RESPONSE_HEADERS.items():
                    headers[name] = value
            await send(message)

        async def true_send(message: Message) -> None:
            """No false cause ("the disk is full") when the request failed because the app is not there any more."""
            nonlocal instead
            if message["type"] == "http.response.start" and message["status"] >= 400 and scope["path"].startswith("/api/"):
                instead = moved()
            if not instead:
                await guarded_send(message)

        headers: dict[str, list[str]] = {}
        for name, value in scope["headers"]:
            headers.setdefault(name.decode("latin-1").lower(), []).append(value.decode("latin-1"))
        refusal = self._refusal(scope, headers)
        if refusal is not None:
            await error_response(*refusal)(scope, receive, guarded_send)
            return
        upload = scope["method"] == "POST" and UPLOAD.fullmatch(scope["path"]) is not None
        try:
            replay = await self._read_body(headers, receive, MAX_UPLOAD if upload else self.max_body)
            if replay is None:  # the page was closed while it sent this: nothing is done, and nobody is there to be told
                return
        except _BodyTooLarge:
            response = (error_response(413, "pdf_too_large", {"limit_mb": MAX_PDF_MB}) if upload
                        else error_response(413, "body_too_large"))
            response.headers["Connection"] = "close"  # the rest of the body is not read
            await response(scope, receive, guarded_send)
            return
        try:
            await self.app(scope, replay, true_send)
        except Exception as exc:  # noqa: BLE001 - the server would print the traceback, message included
            log_internal(exc)
            if not started:
                await error_response(*((503, "app_moved") if moved() else (500, "internal")))(scope, receive, guarded_send)
            return
        if instead:
            await error_response(503, "app_moved")(scope, receive, guarded_send)

    def _refusal(self, scope: Scope, headers: dict[str, list[str]]) -> tuple[int, str] | None:
        if headers.get("host") != [self.host]:
            return 403, "host_forbidden"
        if "upgrade" in headers:
            return 400, "upgrade_refused"
        reading = scope["method"] == "GET"
        origin = headers.get("origin")
        # A browser sends no Origin with a plain same-origin GET; one that names another origin is refused all the same.
        if origin != [self.origin] and not (reading and origin is None):
            return 403, "origin_forbidden"
        if not reading and headers.get("x-taxfill") != ["1"]:
            return 403, "header_required"
        path = scope["path"]
        is_api = path == "/api" or path.startswith("/api/")
        exempt = path == "/api/session" and scope["method"] == "POST"
        if is_api and not exempt and not self.session.accepts(headers.get("cookie", []),
                                                                   headers.get(KEY_HEADER, [])):
            return 401, "session_required"
        return None

    async def _read_body(self, headers: dict[str, list[str]], receive: Receive, limit: int) -> Receive | None:
        """The whole body, read here so that the cap holds with or without a Content-Length. None: the client went away."""
        for value in headers.get("content-length", []):
            if not value.isdecimal() or int(value[:20]) > limit:
                raise _BodyTooLarge
        body = bytearray()
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return None
            body += message.get("body", b"")
            if len(body) > limit:
                raise _BodyTooLarge
            more = message.get("more_body", False)
        return _replay({"type": "http.request", "body": bytes(body), "more_body": False}, receive)


def _replay(first: Message, receive: Receive) -> Receive:
    pending: list[Message] = [first]

    async def replay() -> Message:
        return pending.pop() if pending else await receive()

    return replay
