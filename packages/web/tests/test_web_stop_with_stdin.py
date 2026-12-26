"""`taxfill web --stop-with-stdin`, as real processes: nothing is left running, however the program that started it ends."""
from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import sys
import threading
import time

import pytest
from test_web_work import Running, busy, wait_for

pytest.importorskip("taxfill_mcp.cli")
pytestmark = pytest.mark.skipif(os.name != "posix", reason="signals, and ps")

# The command itself, with two pieces of work that do not listen to anybody: a download, and a change of the settings.
SERVICE = """
import sys, time
from taxfill_web.routes import filed
from taxfill_web.store import Settings
from taxfill_mcp.cli import main
def stuck(*_, **__):
    print("stuck", file=sys.stderr, flush=True)
    time.sleep(60)
filed.cached_blank_path = lambda url, digest: None
filed.fetch_pack_blank = Settings.save = stuck
sys.exit(main(sys.argv[1:]))
"""
# A program that starts it and never says goodbye.
SHELL = """
import subprocess, sys, time
service = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE)
print("service", service.pid, flush=True)
time.sleep(600)
"""


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    rows = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
    return bool(rows.strip()) and not rows.strip().startswith("Z")


def children(pid: int) -> list[int]:
    rows = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=True).stdout.splitlines()
    return [int(child) for child, parent in map(str.split, rows) if parent == str(pid)]


@pytest.fixture
def begin(tmp_path):
    """Starts the service, by itself or under a shell: the process started, the service's pid, and the page's side of it."""
    started, pids = [], []

    def begin(*options: str, shell: bool = False):
        command = [sys.executable, "-c", SERVICE, "--root", str(tmp_path / "ws"), "web", "--no-browser", *options]
        with (tmp_path / "stderr.txt").open("wb") as err:
            process = subprocess.Popen([sys.executable, "-c", SHELL, *command] if shell else command, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8")
        started.append(process)
        # A service that says nothing is ended, and with it the wait for its next line.
        limit = threading.Timer(30, lambda: [os.kill(pid, signal.SIGKILL) for pid in {process.pid, *pids} if alive(pid)])
        limit.start()
        pid = int(process.stdout.readline().split()[1]) if shell else process.pid
        pids.append(pid)
        # The exact form and place of the address, which a program that starts this reads.
        said = [process.stdout.readline(), process.stdout.readline()]
        limit.cancel()
        address = re.fullmatch(r"  http://127\.0\.0\.1:(\d+)/#t=([A-Za-z0-9_-]{43})\n", said[1])
        assert address, said
        return process, pid, Running(int(address[1]), address[2]), address[2]

    yield begin
    for pid in pids:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
    for process in started:
        process.kill()
        process.wait(timeout=15)
        process.stdin.close()
        process.stdout.close()


def at_work(app: Running, pid: int, log) -> list[int]:
    """A real file at the real reader, and two requests that never end."""
    app.pages = [app.upload(busy()), app.send("/api/blanks", b'{"forms": ["f1040"]}', "application/json"),
                 app.send("/api/settings", b'{"language": "zh"}', "application/json", method="PUT")]
    wait_for(lambda: children(pid) and log.read_text(encoding="utf-8").count("stuck") == 2, 15)
    time.sleep(1.0)  # the reader is past its imports
    reading = children(pid)
    assert reading, "the file was read too quickly to show anything"
    return reading


def gone_within(seconds: float, *pids: int) -> None:
    end = time.monotonic() + seconds
    while left := [pid for pid in pids if alive(pid)]:
        assert time.monotonic() < end, f"{len(left)} of {len(pids)} still running"
        time.sleep(0.02)


def test_it_ends_when_stdin_closes(begin, tmp_path):
    process, pid, app, token = begin("--stop-with-stdin")
    process.stdin.write("what is written there means nothing\n")
    process.stdin.flush()
    time.sleep(0.3)
    assert app.call("GET", "/api/settings")[0] == 200
    process.stdin.close()
    gone_within(1, pid)
    assert process.wait(timeout=5) == 0 and token not in process.stdout.read()
    assert (tmp_path / "stderr.txt").read_text(encoding="utf-8") == ""


def test_it_ends_with_its_reader_while_everything_is_at_work(begin, tmp_path):
    process, pid, app, _ = begin("--stop-with-stdin")
    reading = at_work(app, pid, tmp_path / "stderr.txt")
    process.stdin.close()
    gone_within(1, pid, *reading)


def test_it_ends_when_the_program_that_started_it_is_killed(begin, tmp_path):
    shell, pid, app, _ = begin("--stop-with-stdin", shell=True)
    reading = at_work(app, pid, tmp_path / "stderr.txt")
    shell.send_signal(signal.SIGKILL)
    gone_within(1, pid, *reading)


def test_the_reader_does_not_outlive_a_service_that_is_killed(begin, tmp_path):
    _, pid, app, _ = begin()
    reading = at_work(app, pid, tmp_path / "stderr.txt")
    os.kill(pid, signal.SIGKILL)
    gone_within(1, *reading)


def test_without_the_option_stdin_means_nothing(begin):
    process, pid, app, _ = begin()
    process.stdin.close()
    time.sleep(1.5)
    assert alive(pid) and app.call("GET", "/api/settings")[0] == 200
