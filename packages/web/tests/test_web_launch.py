"""The real server, once, over a socket."""
from __future__ import annotations

import http.client
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

import taxfill_core
from taxfill_core.datadir import data_root
from taxfill_web import launch

CODE = "import sys; from taxfill_web.launch import run; run(sys.argv[1], open_browser=False)"


@pytest.fixture
def server(tmp_path):
    log = tmp_path / "stderr.txt"
    with log.open("wb") as err:
        process = subprocess.Popen([sys.executable, "-c", CODE, str(tmp_path / "ws")], stdout=subprocess.PIPE, stderr=err,
                                   text=True, encoding="utf-8", env={**os.environ, "FORWARDED_ALLOW_IPS": "*"})
    try:
        url = None
        for line in process.stdout:
            url = re.search(r"http://127\.0\.0\.1:(\d+)/#t=(\S+)", line)
            if url:
                break
        assert url, log.read_text(encoding="utf-8")
        yield int(url[1]), url[2], log, process
    finally:
        process.terminate()
        process.wait(timeout=15)
        process.stdout.close()


def _call(port, method, path, body=None, **headers):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request(method, path, body=None if body is None else json.dumps(body),
                       headers={"Content-Type": "application/json", **headers})
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response, data


def _raw(port, request: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=30) as sock:
        sock.sendall(request)
        data = b""
        while chunk := sock.recv(65536):
            data += chunk
        return data


def test_the_real_server(server, tmp_path):
    port, token, log, process = server
    write = {"Origin": f"http://127.0.0.1:{port}", "X-TaxFill": "1"}
    page, _ = _call(port, "GET", "/")
    assert page.status in (200, 503) and page.getheader("Content-Security-Policy")
    assert page.getheader("Server") is None
    assert _call(port, "GET", "/api/app")[0].status == 401
    assert _call(port, "GET", "/", Host="evil.example")[0].status == 403
    assert _call(port, "GET", "/api/app", **{"X-Forwarded-Host": "evil.example"})[0].status == 401

    signed_in, opened = _call(port, "POST", "/api/session", {"token": token}, **write)
    assert signed_in.status == 200
    cookie = {"Cookie": signed_in.getheader("Set-Cookie").split(";")[0], "X-TaxFill-Key": json.loads(opened)["key"]}
    assert _call(port, "POST", "/api/session", {"token": token}, **write)[0].status == 401
    created, data = _call(port, "POST", "/api/returns", {"year": 2025, "kind": "new"}, **write, **cookie)
    assert created.status == 201 and json.loads(data)["return_id"] == "default"
    assert (tmp_path / "ws" / "2025" / "meta.json").is_file()
    assert _call(port, "GET", "/api/practice", **cookie)[0].status == 200

    host = f"Host: 127.0.0.1:{port}\r\n".encode()
    upgrade = _raw(port, b"GET /api/app HTTP/1.1\r\n" + host + b"Connection: Upgrade, close\r\nUpgrade: websocket\r\n"
                   b"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n")
    assert upgrade.startswith(b"HTTP/1.1 400") and b"upgrade_refused" in upgrade
    for path in (b"/../../../../etc/passwd", b"/%2e%2e/%2e%2e/%2e%2e/etc/passwd", b"/..%2f..%2fpyproject.toml"):
        answer = _raw(port, b"GET " + path + b" HTTP/1.1\r\n" + host + b"Connection: close\r\n\r\n")
        assert answer.startswith(b"HTTP/1.1 404") and b"root:" not in answer and b"[project]" not in answer

    # Loopback only: the machine's other addresses do not answer.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # sends nothing; it only picks the outgoing address
            other = probe.getsockname()[0]
        except OSError:
            other = "127.0.0.1"
    if not other.startswith("127."):
        with pytest.raises(OSError):
            socket.create_connection((other, port), timeout=2).close()

    process.terminate()
    assert process.wait(timeout=15) is not None
    printed = process.stdout.read() + log.read_text(encoding="utf-8")
    assert token not in printed and "GET" not in printed and "/api/" not in printed  # no access log


@pytest.mark.skipif(os.name == "nt", reason="Windows does not let the folder of a running program be moved")
def test_an_app_that_is_moved_while_it_is_open_says_so(tmp_path):
    """The service goes on, and finds neither its rules nor its page. It must not blame the disk, or speak to a developer."""
    app = tmp_path / "Downloads" / "app"
    for package in (taxfill_core, launch):
        source = Path(package.__file__).parent
        shutil.copytree(source, app / source.name, ignore=shutil.ignore_patterns("__pycache__", "_data", "static"))
    for name in ("knowledge", "formpacks"):
        shutil.copytree(data_root() / name, app / "taxfill_core/_data" / name)
    (app / "taxfill_web/static").mkdir()
    (app / "taxfill_web/static/index.html").write_text("the page", encoding="utf-8")
    process = subprocess.Popen([sys.executable, "-B", "-c", f"import sys; sys.path.insert(0, {str(app)!r}); {CODE}", str(tmp_path / "ws")],
                               stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        port, token = re.search(r":(\d+)/#t=(\S+)", process.stdout.readline() + process.stdout.readline()).groups()
        head = {"Origin": f"http://127.0.0.1:{port}", "X-TaxFill": "1"}
        signed_in, opened = _call(port, "POST", "/api/session", {"token": token}, **head)
        head |= {"Cookie": signed_in.getheader("Set-Cookie").split(";")[0], "X-TaxFill-Key": json.loads(opened)["key"]}
        assert _call(port, "GET", "/", **head)[1] == b"the page"
        assert _call(port, "PUT", "/api/settings", {"language": "zh"}, **head)[0].status == 200

        app.rename(tmp_path / "app")
        for method, path, body in (("GET", "/api/app", None), ("GET", "/api/practice", None),
                                   ("POST", "/api/returns", {"year": 2025, "kind": "new"})):
            answer, data = _call(port, method, path, body, **head)
            assert (answer.status, json.loads(data)) == (503, {"error": {"code": "app_moved", "params": {}}}), path
        page, text = _call(port, "GET", "/", **head)
        assert page.status == 503 and b"Quit TaxFill and open it again" in text and "请退出 TaxFill".encode() in text and b"npm" not in text
        assert _call(port, "GET", "/api/returns", **head)[0].status == 200  # what it can still do, it does
        assert _call(port, "DELETE", "/api/data", **head)[0].status == 204 and not (tmp_path / "ws").exists()

        shutil.copytree(tmp_path / "app", app)  # another copy in its place
        assert json.loads(_call(port, "GET", "/api/nothing", **head)[1])["error"]["code"] == "app_moved"
    finally:
        process.kill()
        process.wait(timeout=15)
        process.stdout.close()


def test_the_browser_gets_a_private_file_and_never_the_token(tmp_path, monkeypatch, capsys):
    """Other users can read a command's arguments, and on some systems the browser is started by a command."""
    opened, seen = queue.Queue(), []
    monkeypatch.setattr(launch.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(launch.webbrowser, "open", opened.put)

    def serve_until_stopped(server, sockets):
        assert sockets[0].getsockname()[0] == "127.0.0.1"
        url = opened.get(timeout=10)
        address = re.search(r"http://\S+", capsys.readouterr().out)[0]
        token = address.partition("#t=")[2]
        assert url.startswith("file:") and token and token not in url
        page = Path(url2pathname(urlsplit(url).path))
        assert f'content="0;url={address}"' in page.read_text(encoding="utf-8")
        if os.name != "nt":
            assert (page.stat().st_mode & 0o777, page.parent.stat().st_mode & 0o777) == (0o600, 0o700)
        if not seen:  # the first time the token is used: the file goes at once, not at the end
            assert server.config.app.state.session.exchange(token)
            assert not page.parent.exists()
        seen.append(page)
        raise KeyboardInterrupt

    monkeypatch.setattr(launch.uvicorn.Server, "run", serve_until_stopped)
    launch.run(tmp_path / "ws")
    launch.run(tmp_path / "ws")
    assert len(seen) == 2 and not seen[1].parent.exists()  # never used: removed when the server stops
    monkeypatch.setattr(launch.uvicorn.Server, "run", lambda *_, **__: None)
    launch.run(tmp_path / "ws", open_browser=False)
    with pytest.raises(queue.Empty):
        opened.get(timeout=0.2)
    assert list(tmp_path.iterdir()) == []
