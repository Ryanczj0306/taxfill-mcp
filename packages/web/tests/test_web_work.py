"""Long work on the running server: a page that is closed, several files at once, Ctrl+C. All of it on one event loop, as
in real use, so the server here listens on a socket. People and files are invented."""
from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

import pytest
from test_web_launch import CODE, _call

from taxfill_core.read_return import FiledReturn, ReadProblem
from taxfill_web.app import create_app
from taxfill_web.launch import Server
from taxfill_web.routes import filed as routes
from taxfill_web.work import MAX_WAITING

SLOW, QUICK = b"%PDF-1.7 slow", b"%PDF-1.7 quick"


class Reader:
    """In the place of ``read_return``. A slow file is read until somebody stops it."""

    def __init__(self) -> None:
        self.lock, self.now, self.most, self.began, self.stopped = threading.Lock(), 0, 0, 0, 0

    def __call__(self, data: bytes, year: int, *, stop: threading.Event) -> FiledReturn:
        with self.lock:
            self.now += 1
            self.began += 1
            self.most = max(self.most, self.now)
        if b"slow" in data and stop.wait(20):
            self.stopped += 1
        with self.lock:
            self.now -= 1
        return FiledReturn(ok=False, problems=[ReadProblem(code="scanned", blocking=True)])


class Running:
    """The app on a real socket. ``send`` leaves the connection open, as a page does that waits for its answer."""

    def __init__(self, port: int, token: str) -> None:
        self.port = port
        self.head = {"Origin": f"http://127.0.0.1:{port}", "X-TaxFill": "1"}
        signed_in, opened = _call(port, "POST", "/api/session", {"token": token}, **self.head)
        self.head |= {"Cookie": signed_in.getheader("Set-Cookie").split(";")[0], "X-TaxFill-Key": json.loads(opened)["key"]}
        self.id = json.loads(self.call("POST", "/api/returns", {"year": 2025, "kind": "checkup"})[1])["id"]

    def call(self, method: str, path: str, body=None) -> tuple[int, bytes]:
        response, data = _call(self.port, method, path, body, **self.head)
        return response.status, data

    def send(self, path: str, body: bytes, kind: str, *, part: float = 1.0, method: str = "POST") -> socket.socket:
        head = "".join(f"{k}: {v}\r\n" for k, v in {
            **self.head, "Host": f"127.0.0.1:{self.port}", "Content-Type": kind, "Content-Length": len(body)}.items())
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=30)
        sock.sendall(f"{method} {path} HTTP/1.1\r\n{head}\r\n".encode() + body[: int(len(body) * part)])
        return sock

    def upload(self, pdf: bytes, **more) -> socket.socket:
        body = b"--x\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.pdf\"\r\n\r\n" + pdf + b"\r\n--x--\r\n"
        return self.send(f"/api/returns/{self.id}/filed/import", body, "multipart/form-data; boundary=x", **more)


def answer(sock: socket.socket) -> tuple[int, str]:
    data = b""
    while b"}}" not in data and (chunk := sock.recv(65536)):
        data += chunk
    sock.close()
    return int(data.split()[1]), json.loads(data.partition(b"\r\n\r\n")[2])["error"]["code"]


def wait_for(what, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


@pytest.fixture
def reader(monkeypatch):
    found = Reader()
    monkeypatch.setattr(routes, "read_return", found)
    return found


@contextlib.contextmanager
def serving(root: Path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        port = sock.getsockname()[1]
        server = Server(create_app(root, "a-token", port=port))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            yield Running(port, "a-token"), server, thread
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive()


# ── a page that is closed ────────────────────────────────────────────────────
def test_an_import_ends_with_the_page_that_asked(tmp_path, reader, capfd):
    with serving(tmp_path / "ws") as (app, _, _):
        for _ in range(3):
            closed = app.upload(SLOW)
            time.sleep(0.05)
            closed.close()
        began = time.monotonic()
        assert answer(app.upload(QUICK)) == (422, "pdf_no_text")
        assert time.monotonic() - began < 5
        wait_for(lambda: reader.now == 0)
        assert reader.stopped == reader.began - 1 and reader.most == 1
        # Closed in the middle of sending the file: no work at all, and no message about it.
        app.upload(b"%PDF" + b"x" * 500_000, part=0.5).close()
        time.sleep(0.2)
        assert app.call("GET", "/api/settings")[0] == 200
    assert capfd.readouterr().err == ""


def test_a_few_files_wait_and_nothing_else_does(tmp_path, reader):
    with serving(tmp_path / "ws") as (app, server, _):
        first = app.upload(SLOW)
        wait_for(lambda: reader.now == 1)
        others = [app.upload(QUICK) for _ in range(MAX_WAITING)]
        wait_for(lambda: len(server.config.app.state.reading._jobs) == 1 + MAX_WAITING)
        assert [answer(app.upload(QUICK)) for _ in range(40)] == [(503, "too_busy")] * 40
        began = time.monotonic()
        assert app.call("GET", "/api/settings")[0] == app.call("GET", f"/api/returns/{app.id}/filed")[0] == 200
        assert time.monotonic() - began < 10 and reader.began == 1  # the slow file takes 20
        first.close()
        assert [answer(sock) for sock in others] == [(422, "pdf_no_text")] * MAX_WAITING
        assert reader.most == 1 and answer(app.upload(QUICK)) == (422, "pdf_no_text")


def test_a_download_ends_with_the_page_that_asked(tmp_path, monkeypatch):
    asked, go = [], threading.Event()

    def fetch(pack, *, timeout):
        asked.append(pack.form)
        go.wait(20)

    monkeypatch.setattr(routes, "fetch_pack_blank", fetch)
    monkeypatch.setattr(routes, "cached_blank_path", lambda url, digest: None)
    with serving(tmp_path / "ws") as (app, server, _):
        cancelled = app.send("/api/blanks", json.dumps({"forms": ["f1040", "sched_1", "sched_2"]}).encode(), "application/json")
        wait_for(lambda: asked)
        cancelled.close()
        wait_for(lambda: not server.config.app.state.downloading._jobs)
        go.set()
        time.sleep(0.2)
        assert len(asked) == 1                                      # the other forms were never asked for
        assert app.call("POST", "/api/blanks", {"forms": ["sched_3"]})[0] == 503 and len(asked) == 2


# ── the end of the app ───────────────────────────────────────────────────────
def test_the_app_ends_while_files_are_read_and_wait(tmp_path, reader, monkeypatch, capfd):
    monkeypatch.setattr(routes, "fetch_pack_blank", lambda pack, timeout: time.sleep(30))
    with serving(tmp_path / "ws") as (app, server, thread):
        waiting = [app.upload(SLOW) for _ in range(3)]
        waiting.append(app.send("/api/blanks", b'{"forms": ["f1040"]}', "application/json"))
        wait_for(lambda: reader.now == 1)
        began = time.monotonic()
        server.should_exit = True
        thread.join(10)
        assert not thread.is_alive() and time.monotonic() - began < 9  # not one of them was waited for
        for sock in waiting:
            sock.close()
    assert reader.now == 0 and reader.stopped == 1 and capfd.readouterr().err == ""


def busy() -> bytes:
    """A small file that keeps the reader at work for its whole time: 190 pages, each of 30 million drawing steps."""
    pack = zlib.compressobj(9)
    parts = [pack.compress(b"BT /F1 9 Tf 40 765 Td (Form 1040 \\(2025\\)) Tj ET ")]
    parts += [pack.compress(b"q Q " * 262_144) for _ in range(60)]
    content = b"".join([*parts, pack.flush()])
    body = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[%s]/Count 190>>" % b" ".join(b"%d 0 R" % (4 + i) for i in range(190)),
            b"<</Length %d/Filter/FlateDecode>>stream\n" % len(content) + content + b"\nendstream"]
    body += [b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 3 0 R/Resources<</Font<</F1<</Type/Font/Subtype/Type1"
             b"/BaseFont/Helvetica>>>>>>>>"] * 190
    out, offsets = b"%PDF-1.7\n", []
    for number, part in enumerate(body, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + part + b"\nendobj\n"
    size = len(body) + 1
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % size + b"".join(b"%010d 00000 n \n" % o for o in offsets) + \
        b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (size, len(out))


@pytest.mark.skipif(os.name != "posix", reason="a signal, and ps")
def test_ctrl_c_ends_a_real_read_at_once(tmp_path):
    """The whole of it: the real reader process on a file that would take it half a minute."""
    def readers() -> list[str]:
        rows = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=True).stdout.splitlines()
        return [pid for pid, parent in map(str.split, rows) if parent == str(process.pid)]

    log = tmp_path / "stderr.txt"
    with log.open("wb") as err:
        process = subprocess.Popen([sys.executable, "-c", CODE, str(tmp_path / "ws")], stdout=subprocess.PIPE, stderr=err,
                                   text=True, encoding="utf-8")
    try:
        url = next(found for line in process.stdout if (found := re.search(r"http://127\.0\.0\.1:(\d+)/#t=(\S+)", line)))
        app = Running(int(url[1]), url[2])
        page = app.upload(busy())
        wait_for(readers, 10)
        time.sleep(1.0)
        reading = readers()
        assert reading, "the file was read too quickly to show anything"
        began = time.monotonic()
        process.send_signal(signal.SIGINT)
        process.wait(timeout=20)
        assert time.monotonic() - began < 3
        page.close()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=15)
        process.stdout.close()
    assert log.read_text(encoding="utf-8") == ""
    for pid in reading:
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid), 0)
