"""The finished Mac app: what is in it, and its service without anything else of this computer. No window opens.

It takes the app out of the dmg, as a person does. TAXFILL_DIST names the folder with both (default: desktop/build/dist).
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import desktop_build as build
import pytest

DESKTOP = Path(__file__).resolve().parents[1]
REPO = DESKTOP.parent
DIST = Path(os.environ.get("TAXFILL_DIST") or DESKTOP / "build/dist")
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="a Mac app")

# Nothing of a developer can be read: this checkout and the rest of the home folder, Homebrew, other Pythons, Xcode.
HIDDEN = [REPO, pwd.getpwuid(os.getuid()).pw_dir, "/opt/homebrew", "/usr/local", "/Library/Frameworks/Python.framework",
          "/Library/Developer", "/Applications/Xcode.app"]


def run(*command: object, **more) -> str:
    return subprocess.run(list(map(str, command)), capture_output=True, text=True, check=True, **more).stdout


def content(app: Path) -> dict[str, str]:
    return {str(f.relative_to(app)): os.readlink(f) if f.is_symlink() else
            hashlib.sha256(f.read_bytes()).hexdigest() + oct(f.stat().st_mode) if f.is_file() else "folder"
            for f in app.rglob("*")}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    """The app, copied out of the dmg. In the end it must be what it was."""
    folder = tmp_path_factory.mktemp("mac")
    dmg, = DIST.glob("TaxFill-*.dmg")
    run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", folder / "dmg", dmg)
    try:
        assert sorted(f.name for f in (folder / "dmg").iterdir() if not f.name.startswith(".")) == [
            "Applications", "TaxFill.app", "使用说明 Guide.html"]
        assert os.readlink(folder / "dmg/Applications") == "/Applications"
        assert (folder / "dmg/使用说明 Guide.html").read_text(encoding="utf-8") == build.guide(REPO)
        shutil.copytree(folder / "dmg/TaxFill.app", folder / "TaxFill.app", symlinks=True)
    finally:
        run("hdiutil", "detach", folder / "dmg")
    before = content(folder / "TaxFill.app")
    yield folder / "TaxFill.app"
    assert content(folder / "TaxFill.app") == before, "the app wrote into itself"
    run("codesign", "--verify", "--deep", "--strict", folder / "TaxFill.app")


@pytest.fixture
def alone(app, tmp_path):
    """How to start a program with an empty environment, a new home and no sight of HIDDEN; `args` starts the app's Python."""
    rules = "".join(f'(deny file-read* file-write* (subpath "{Path(p).resolve()}"))' for p in HIDDEN)
    home = tmp_path / "home"
    home.mkdir()
    sandbox = ["/usr/bin/sandbox-exec", "-p", f"(version 1)(allow default){rules}"]
    return {"sandbox": sandbox, "args": [*sandbox, str(app / "Contents/Resources/python/bin/python3"), "-I", "-B"],
            "more": {"cwd": home, "env": {"HOME": str(home), "CFFIXED_USER_HOME": str(home), "TMPDIR": str(tmp_path)}}}


# ── what is in it ────────────────────────────────────────────────────────────


def test_every_program_file_is_signed_and_needs_only_this_kind_of_mac(app):
    programs = build.mach_o_files(app)
    assert {"TaxFill", "python3", "libpdfium.dylib"} <= {f.name for f in programs}
    for file in programs:
        run("codesign", "--verify", "--strict", file)
        assert run("lipo", "-archs", file).split() == ["arm64"], file
        oldest = re.search(r"(?:minos|version) (\d+)\.(\d+)", run("vtool", "-show-build", file))
        assert tuple(map(int, oldest.groups())) <= tuple(map(int, build.MACOS.split("."))), file
        needs = {line.split()[0] for line in run("otool", "-L", file).splitlines()[1:]}
        needs -= set(run("otool", "-D", file).splitlines()[1:])  # its own name, which a library lists too
        foreign = [n for n in needs if not n.startswith(("/usr/lib/", "/System/Library/"))]
        assert not foreign, (file, foreign)


def test_nothing_that_the_service_does_not_need(app):
    python = app / "Contents/Resources/python"
    assert [f.name for f in (python / "bin").iterdir()] == ["python3"]
    assert [f.name for f in (python / "lib").iterdir()] == ["python3.12"]
    names = {f.name for f in python.rglob("*")}
    assert not names & {"pip", "ensurepip", "idlelib", "tkinter", "test", "include", "mcp", "direct_url.json", "RECORD"}
    sources = [f for f in python.rglob("*.py")]
    assert len(sources) > 1000
    assert not [f for f in sources if not (f.parent / f"__pycache__/{f.stem}.cpython-312.pyc").is_file()]


def test_nobody_else_can_change_a_file_of_the_app(app):
    assert not [f for f in [app, *app.rglob("*")] if not f.is_symlink() and f.stat().st_mode & 0o022]
    assert not list(app.rglob(".lock"))


def test_no_path_of_the_computer_that_built_it(app):
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    own = [str(p).encode() for p in {REPO, DIST.resolve().parent, home} - {build.RUNNER}]
    assert not [f for f in build.files_of(app) if any(p in f.read_bytes() for p in own)]


def test_the_licenses_of_everything(app):
    text = (app / "Contents/Resources/THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    packages = {i.name.removesuffix(".dist-info").replace("-", " ") for i in app.rglob("*.dist-info")}
    locked = re.findall(r"^([\w-]+)==(\S+)(?! ; sys_platform)", (DESKTOP / "requirements.lock").read_text(encoding="utf-8"), re.M)
    assert packages == {f"{name.replace('-', '_')} {version}" for name, version in locked if name != "colorama"}
    for line in (*packages, "react-dom - ", "tauri ", "pyo3 ", "objc2 ", "the standard library of Rust",
                 "openssl-3 (inside Python)", "sqlite (inside Python)", "Mozilla Public License Version 2.0"):
        assert re.search(rf"^{re.escape(line)}", text, re.M), line


# ── the service, alone ───────────────────────────────────────────────────────


def test_the_service_answers_and_ends_with_its_stdin(app, alone, tmp_path):
    service = subprocess.Popen([*alone["args"], "-m", "taxfill_mcp.cli", "web", "--no-browser", "--stop-with-stdin"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **alone["more"])
    try:
        found = next(filter(None, (re.search(r"http://127\.0\.0\.1:(\d+)/#t=(\S+)", line) for line in service.stdout)), None)
        assert found, service.stderr.read()
        port, token = int(found[1]), found[2]
        write = {"Origin": f"http://127.0.0.1:{port}", "X-TaxFill": "1", "Content-Type": "application/json"}

        def call(method, path, body=None, headers=None):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            connection.request(method, path, body and json.dumps(body), headers or {})
            answer = connection.getresponse()
            return answer, answer.read()

        page, html = call("GET", "/")
        assert page.status == 200
        for name in re.findall(r'(?:src|href)="(/[^"]+)"', html.decode()):
            assert call("GET", name)[0].status == 200, name
        opened, data = call("POST", "/api/session", {"token": token}, write)
        assert opened.status == 200
        session = {"Cookie": opened.getheader("Set-Cookie").split(";")[0], "X-TaxFill-Key": json.loads(data)["key"]}
        assert call("POST", "/api/returns", {"year": 2025, "kind": "new"}, write | session)[0].status == 201
        assert call("GET", "/api/practice", headers=session)[0].status == 200
        listed = json.loads(call("GET", "/api/notices", headers=session)[1])["text"]
        assert listed == (app / "Contents/Resources/THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
        begun = time.monotonic()
        service.stdin.close()
        service.wait(timeout=5)
        assert time.monotonic() - begun < 5
        assert (tmp_path / "home/taxfill-workspace/2025/meta.json").is_file()
        assert service.stderr.read() == ""
    finally:
        service.kill()
        service.wait()


# ── the whole app, without a window or a Dock icon ───────────────────────────


def services(app: Path) -> list[int]:
    found = subprocess.run(["pgrep", "-f", str(app / "Contents/Resources/python/bin/python3")], capture_output=True, text=True)
    return [int(pid) for pid in found.stdout.split()]


def wait_until(ready, seconds: float) -> None:
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.02)


@pytest.fixture
def testing(app, alone, tmp_path):
    """The app in its self-test, at the moment when its page has saved a file: the shell, the service and the page all work. In
    the end nobody can read the address with the token in what it said, and it has kept nothing of the page."""
    assert services(app) == []
    begin = [*alone["sandbox"], str(app / "Contents/MacOS/TaxFill"), "--self-test"]
    with (tmp_path / "said").open("w") as said:
        shell = subprocess.Popen([*begin, str(tmp_path / "out")], stdout=said, stderr=said, **alone["more"])
    try:
        wait_until(lambda: (tmp_path / "out/Downloads/TaxFill self-test.pdf").exists() or shell.poll() is not None, 90)
        assert shell.poll() is None and len(services(app)) == 1, (tmp_path / "said").read_text()
        yield shell, begin
    finally:
        shell.kill()
        shell.wait()
    assert not re.search(r"#t=|127\.0\.0\.1", (tmp_path / "said").read_text())
    kept = {str(f.relative_to(tmp_path / "home")) for f in (tmp_path / "home").rglob("*") if not f.is_dir()}
    # The rules of WebKit itself, the same for every app; no cookie, no storage, no page.
    kept = {name for name in kept if not name.startswith("Library/WebKit/org.taxfill.desktop/ContentRuleLists/")}
    assert kept <= {f"Library/Caches/org.taxfill.desktop/{name}" for name in ("open.lock", "open.sock")}


def test_the_app_passes_its_own_test_and_a_second_start_starts_no_service(app, alone, testing, tmp_path):
    shell, begin = testing
    second = subprocess.run([*begin, str(tmp_path / "second")], capture_output=True, text=True, timeout=20, **alone["more"])
    assert second.returncode == 1 and not list((tmp_path / "second").iterdir())
    assert shell.poll() is None and len(services(app)) == 1
    assert shell.wait(timeout=160) == 0, (tmp_path / "said").read_text()
    wait_until(lambda: not services(app), 5)
    result = json.loads((tmp_path / "out/result.json").read_text(encoding="utf-8"))
    assert result["ok"] is True and len(result["checks"]) == 21


def test_the_service_ends_with_a_shell_that_is_killed(app, testing):
    shell, _ = testing
    shell.send_signal(signal.SIGKILL)
    wait_until(lambda: not services(app), 5)


def test_the_shell_notices_that_the_service_is_gone(app, testing, tmp_path):
    shell, _ = testing
    os.kill(services(app)[0], signal.SIGKILL)
    assert shell.wait(timeout=10) == 1
    assert "stopped" in json.loads((tmp_path / "out/result.json").read_text(encoding="utf-8"))["error"]
    assert services(app) == []


# ── PDF files ────────────────────────────────────────────────────────────────


OFFLINE = """
import sqlite3, ssl, sys, zoneinfo
from pathlib import Path
from taxfill_core.read_return import read_return
from taxfill_core.render import render_pdf
pdf = Path(sys.argv[1])
assert sqlite3.connect(":memory:").execute("select 1").fetchone() == (1,)
assert zoneinfo.ZoneInfo("America/New_York").key and ssl.create_default_context()
page, = render_pdf(pdf, pdf.parent / "pages")
assert next((pdf.parent / "pages").iterdir()).read_bytes().startswith(b"\\x89PNG")
print([problem.code for problem in read_return(pdf, 2025).problems])  # by a second process of this Python
"""


def test_it_reads_and_draws_a_pdf(alone, tmp_path):
    pdf = shutil.copy2(REPO / "docs/samples/w2_2025_synthetic.pdf", tmp_path / "in.pdf")
    assert run(*alone["args"], "-c", OFFLINE, pdf, **alone["more"]).strip() == "['not_a_return']"


ONLINE = """
import os, ssl, sys
from taxfill_core.fetch import fetch_pack_blank
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import read_return
os.environ["TAXFILL_BLANKS_CACHE"] = sys.argv[1]
form = read_return(fetch_pack_blank(federal_pack("f1040", 2025), sys.argv[1]), 2025)
print([problem.code for problem in form.problems], os.environ.get("SSL_CERT_FILE", ssl.get_default_verify_paths().cafile))
"""


@pytest.mark.network
def test_it_fetches_a_form_from_irs_gov_with_its_own_certificates(alone, tmp_path):
    said = run(*alone["args"], "-c", ONLINE, tmp_path / "blanks", **alone["more"])
    assert said.startswith("['empty_form'] ") and said.strip().endswith("/certifi/cacert.pem"), said
