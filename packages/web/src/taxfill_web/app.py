"""``create_app``: the routes, the built page, and the security layer around both."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from starlette.routing import Match

from taxfill_core.datadir import user_path
from taxfill_web import errors
from taxfill_web.errors import ApiError
from taxfill_web.history import History
from taxfill_web.library import Library
from taxfill_web.packets import Packets
from taxfill_web.routes import app as app_routes
from taxfill_web.routes import checkup, documents, filed, forms, history, interview, practice, returns, session, settings, states
from taxfill_web.security import SecurityMiddleware, Session
from taxfill_web.store import Settings
from taxfill_web.work import LongWork

STATIC_DIR = Path(__file__).resolve().parent / "static"
_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
# Named here, not read from the system: a Windows registry can call .js text/plain, and nosniff would then block it.
_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
    ".jpg": "image/jpeg", ".webp": "image/webp", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json",
}
_NOT_BUILT = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>TaxFill</title></head>
<body>
<h1>The TaxFill page has not been built</h1>
<p>The server is running, but its page is missing. In a checkout, build it in packages/web/frontend with
<code>npm ci</code> and <code>npm run build</code>, then reload.</p>
<p lang="zh">服务已启动，但网页尚未构建。请在 packages/web/frontend 中运行 <code>npm ci</code> 和
<code>npm run build</code>，然后刷新本页。</p>
</body>
</html>
"""
_MOVED = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>TaxFill</title></head>
<body>
<h1 lang="zh">TaxFill 打开以后，它的位置变了，或者换成了另一个版本</h1>
<p lang="zh">请退出 TaxFill，再重新打开。之前已经保存的内容都还在。</p>
<h1>TaxFill was moved or replaced while it was open</h1>
<p>Quit TaxFill and open it again. What you had saved is still there.</p>
</body>
</html>
"""


def _static_file(static_dir: Path, path: str) -> Path | None:
    """The built file for a URL path, or None. The path arrives percent-decoded."""
    parts = path.split("/")
    if any(part.startswith(".") or not part or set(part) & set("\\:\0") for part in parts):
        return None
    try:
        found = static_dir.joinpath(*parts).resolve()
        return found if found.is_relative_to(static_dir.resolve()) and found.is_file() else None
    except (OSError, ValueError):
        return None


def create_app(root: Path, token: str, *, port: int, static_dir: Path = STATIC_DIR,
               today: Callable[[], date] = date.today) -> FastAPI:
    """The app for one workspace, one launch token and one port. ``static_dir`` and ``today`` are for tests."""
    root = user_path(root)
    app = FastAPI(title="TaxFill", docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.state.root = root
    app.state.session = Session(token, port)
    app.state.library = Library(root)
    app.state.settings = Settings(root)
    app.state.today = today
    app.state.static_dir = static_dir
    app.state.reading, app.state.downloading, app.state.printing = LongWork(), LongWork(), LongWork()
    app.state.packets, app.state.history = Packets(), History(app.state.library)
    app.state.library.clear_work()
    errors.install(app)
    app.add_middleware(SecurityMiddleware, session=app.state.session, port=port)
    for area in (session, app_routes, returns, interview, documents, filed, checkup, forms, states, history, settings, practice):
        app.include_router(area.router)
    api_routes = list(app.router.routes)

    @app.api_route("/api", methods=_METHODS)
    @app.api_route("/api/{rest:path}", methods=_METHODS)
    def unknown_api(request: Request) -> Response:
        known = any(route.matches(request.scope)[0] is Match.PARTIAL for route in api_routes)
        raise ApiError(405, "method_not_allowed") if known else ApiError(404, "not_found")

    @app.get("/{path:path}")
    def page(path: str) -> Response:
        path = path.rstrip("/") or "index.html"
        found = _static_file(static_dir, path)
        if found is None and any(part.startswith(".") or not part for part in path.split("/")):
            raise ApiError(404, "not_found")
        if found is None and ("." not in path.rsplit("/", 1)[-1] or path == "index.html"):
            found = _static_file(static_dir, "index.html")
            if found is None:
                return HTMLResponse(_MOVED if errors.moved() else _NOT_BUILT, status_code=503)
        if found is None:
            raise ApiError(404, "not_found")
        return Response(found.read_bytes(), headers={
            "Content-Type": _TYPES.get(found.suffix.lower(), "application/octet-stream")})

    return app
