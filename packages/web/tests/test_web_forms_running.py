"""The forms on the running server: several pages at once, a page that is closed, a queue. People and numbers are invented."""
from __future__ import annotations

import http.client
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from forms_client import PERSONAL, SECRETS, working
from test_web_forms import forms
from test_web_work import answer, serving, wait_for

from taxfill_core import packet_pdf
from taxfill_web.errors import ApiError
from taxfill_web.packets import on_paper
from taxfill_web.work import MAX_WAITING


def test_nothing_is_typeset_for_a_page_that_is_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(packet_pdf, "typeset", lambda *a, **k: pytest.fail("typeset"))
    stop = threading.Event()
    stop.set()
    with pytest.raises(ApiError) as error:
        on_paper(None, None, tmp_path, stop)
    assert error.value.code == "too_busy" and MAX_WAITING == 3  # so many may wait, as the contract says


@pytest.fixture
def slow(monkeypatch):
    """Typesetting that waits for ``go``, and how often it began."""
    began, go, real = [], threading.Event(), packet_pdf.typeset

    def typeset(packet, personal=None, **kwargs):
        began.append(packet.goal)
        assert go.wait(20)
        return real(packet, personal, **kwargs)

    monkeypatch.setattr(packet_pdf, "typeset", typeset)
    yield began, go
    go.set()


@pytest.fixture
def story(tmp_path):
    story = working(tmp_path / "ws")
    forms(story)  # skipped without the blanks
    return story


def path(story, rest: str) -> str:
    return f"/api/returns/{story.id}/{rest}"


def test_two_pages_wait_for_one_typesetting(story, tmp_path, slow):
    began, go = slow
    with serving(tmp_path / "ws") as (app, server, _), ThreadPoolExecutor(3) as pool:
        both = [pool.submit(app.call, "GET", path(story, "forms")) for _ in range(2)]
        wait_for(lambda: began and len(server.config.app.state.printing._jobs) == 2)
        # Nothing that needs no paper waits: an answer, the figures, another program's lock on the year.
        assert app.call("GET", path(story, "calculation"))[0] == app.call("GET", path(story, "interview"))[0] == 200
        assert not both[0].done()
        go.set()
        first, second = (json.loads(f.result(20)[1]) for f in both)
        assert first == second and began == ["file"]
        picture = app.call("GET", path(story, f"forms/f1040/1?figures={first['figures']}"))
        assert picture[0] == 200 and picture[1].startswith(b"\x89PNG") and began == ["file"]


def test_a_page_that_is_closed_does_not_hold_the_queue(story, tmp_path, slow, capfd):
    began, go = slow
    body = json.dumps({"goal": "file", "foreign": False, "paid_online": False, "deposit": False}).encode()
    with serving(tmp_path / "ws") as (app, server, _):
        jobs = server.config.app.state.printing._jobs
        waiting = [app.send(path(story, "filing-steps"), body, "application/json")]
        wait_for(lambda: began)
        waiting += [app.send(path(story, "filing-steps"), body, "application/json") for _ in range(MAX_WAITING)]
        wait_for(lambda: len(jobs) == 1 + MAX_WAITING)
        assert answer(app.send(path(story, "filing-steps"), body, "application/json")) == (503, "too_busy")
        assert app.call("GET", "/api/settings")[0] == 200
        for sock in waiting:
            sock.close()
        wait_for(lambda: not jobs)
        go.set()
        status, data = app.call("GET", path(story, "forms"))
        # The first was made for a page that had gone, and is kept: it is what this one asked for.
        assert status == 200 and began == ["file"] and json.loads(data)["sheets"]
    assert capfd.readouterr().err == ""
    assert not list((tmp_path / "ws").rglob(".work*"))


def test_an_export_nobody_waits_for_leaves_nothing(story, tmp_path, slow, capfd):
    began, go = slow
    go.set()
    with serving(tmp_path / "ws") as (app, server, _):
        view = json.loads(app.call("GET", path(story, "forms"))[1])
        body = json.dumps({"goal": "file", "personal": PERSONAL, "acknowledged": [], "revision": view["revision"]}).encode()
        go.clear()
        closed = app.send(path(story, "export"), body, "application/json")
        wait_for(lambda: len(began) == 2)
        closed.close()
        wait_for(lambda: not server.config.app.state.printing._jobs)
        go.set()
        with packet_pdf.LOCK:  # until the thread that nobody waits for has ended
            assert not list((tmp_path / "ws").rglob(".work*"))
        events = json.loads(app.call("GET", "/api/history")[1])
        assert "exported" not in {e["code"] for row in events for e in row["events"]}
    files = [p.read_bytes() for p in (tmp_path / "ws").rglob("*") if p.is_file()]
    said = "".join(capfd.readouterr())
    assert not [s for s in SECRETS if s in said or any(s.encode() in data for data in files)]


def test_the_server_ends_while_forms_are_made(story, tmp_path, slow):
    began, _ = slow
    with serving(tmp_path / "ws") as (app, server, thread):
        sock = app.send(path(story, "filing-steps"), b'{"goal":"file","foreign":false,"paid_online":false,"deposit":false}',
                        "application/json")
        wait_for(lambda: began)
        at = time.monotonic()
        server.should_exit = True
        thread.join(8)
        assert not thread.is_alive() and time.monotonic() - at < 8
        sock.close()


def test_a_file_over_the_wire(story, tmp_path):
    with serving(tmp_path / "ws") as (app, _, _):
        view = json.loads(app.call("GET", path(story, "forms"))[1])
        connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=30)
        connection.request("POST", path(story, "export"), json.dumps(
            {"goal": "file", "personal": PERSONAL, "acknowledged": [{"code": "signature", "params": view["by_hand"][0]["params"]}], "revision": view["revision"]}),
            {**app.head, "Content-Type": "application/json"})
        response = connection.getresponse()
        data = response.read()
        connection.close()
    assert response.status == 200 and data.startswith(b"%PDF") and int(response.getheader("Content-Length")) == len(data)
    assert "Zyzzyva" not in str(response.getheaders()) and response.getheader("Cache-Control") == "no-store"
