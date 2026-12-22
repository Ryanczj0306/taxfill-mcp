"""The real server, once, over a socket."""
from __future__ import annotations

import http.client
import json
import os
import queue
import re
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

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
