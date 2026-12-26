"""Start the app: a free port on 127.0.0.1, a one-time token, and the user's browser."""
from __future__ import annotations

import contextlib
import html
import os
import secrets
import shutil
import socket
import tempfile
import threading
import time
import webbrowser
from functools import partial
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from taxfill_web.app import create_app

HOST = "127.0.0.1"  # not an option: see ADR-0003
_LAST_SECONDS = 0.7  # for work in hand, once stdin has closed; the program has gone within one second


class Server(uvicorn.Server):
    def __init__(self, app: FastAPI) -> None:
        super().__init__(uvicorn.Config(
            app,
            access_log=False, log_level="warning", server_header=False, proxy_headers=False,
            http="h11", ws="none", lifespan="off", timeout_graceful_shutdown=3,
        ))

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        """Ctrl+C also ends a file that is being read, a form that is being downloaded and forms that are typeset."""
        state = self.config.app.state
        for work in (state.reading, state.downloading, state.printing):
            work.stop()
        await super().shutdown(sockets)


def _redirect_file(url: str) -> Path:
    """A page, readable by this user only, that leads to the address. The browser is given this file instead of the
    address, because other users of the computer can read a command's arguments, and the address holds the token."""
    path = Path(tempfile.mkdtemp(prefix="taxfill-")) / "open.html"  # the folder's mode is 0700
    address = html.escape(url, quote=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        fh.write(f'<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8"><title>TaxFill</title>\n'
                 f'<meta http-equiv="refresh" content="0;url={address}"></head>\n'
                 f'<body><a href="{address}">TaxFill</a></body>\n</html>\n')
    return path


def _end_with_stdin(server: Server) -> None:
    """The system closes the other end of stdin however the program that holds it ends, so this ends with it. Work in hand is
    told to stop. What does not is cut off, as by a kill, which the files are written to stand; a PDF reader notices by itself."""
    with contextlib.suppress(OSError):
        while os.read(0, 4096):
            pass
    server.should_exit = True
    time.sleep(_LAST_SECONDS)
    os._exit(0)


def run(root: Path, *, open_browser: bool = True, stop_with_stdin: bool = False) -> None:
    """Serve until Ctrl+C, or also until stdin closes. The address printed works once."""
    token = secrets.token_urlsafe(32)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        sock.listen(128)  # already listening, so a browser that is quicker than the server just waits
        port = sock.getsockname()[1]
        app = create_app(root, token, port=port)
        url = f"http://{HOST}:{port}/#t={token}"
        print(f"TaxFill is running on this computer only. Open this address (it works once):\n  {url}\n"
              "Press Ctrl+C to stop.", flush=True)
        with contextlib.ExitStack() as cleanup:
            if open_browser:
                page = _redirect_file(url)
                remove = partial(shutil.rmtree, page.parent, ignore_errors=True)
                cleanup.callback(remove)
                app.state.session.on_open = remove  # used, so the file has done its work
                threading.Thread(target=webbrowser.open, args=(page.as_uri(),), daemon=True).start()
            server = Server(app)
            if stop_with_stdin:
                threading.Thread(target=_end_with_stdin, args=(server,), daemon=True).start()
            with contextlib.suppress(KeyboardInterrupt):
                server.run(sockets=[sock])
