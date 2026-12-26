"""`taxfill web`: a thin, lazy door to the taxfill-web package. The app itself is tested in packages/web/tests."""
from __future__ import annotations

import subprocess
import sys

import pytest
from taxfill_mcp.cli import DEFAULT_ROOT, main
from taxfill_web import launch


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(launch, "run", lambda root, *, open_browser, stop_with_stdin: calls.append(
        (str(root), open_browser, *(["stdin"] if stop_with_stdin else []))))
    return calls


def test_web_starts_on_the_typed_root(started, tmp_path, monkeypatch):
    assert main(["--root", str(tmp_path / "ws"), "web"]) == 0
    assert main(["--root", str(tmp_path / "ws"), "web", "--no-browser"]) == 0
    assert main(["--root", str(tmp_path / "ws"), "web", "--no-browser", "--stop-with-stdin"]) == 0
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert main(["--root=~/taxes", "web"]) == 0
    assert main(["web"]) == 0
    assert started == [(str(tmp_path / "ws"), True), (str(tmp_path / "ws"), False),
                       (str(tmp_path / "ws"), False, "stdin"), (str(tmp_path / "taxes"), True),
                       (DEFAULT_ROOT, True)]


def test_web_has_no_option_for_a_host_or_a_port(started, capsys):
    for option in ("--host", "--port"):
        with pytest.raises(SystemExit) as exc:
            main(["web", option, "0.0.0.0"])
        assert exc.value.code == 2 and option in capsys.readouterr().err
    assert started == []


@pytest.mark.parametrize("missing", ["taxfill_web", "taxfill_web.launch"])
def test_without_the_package_it_says_how_to_install_it(missing, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, missing, None)  # what an import of a package that is not there meets
    if missing == "taxfill_web":
        monkeypatch.delitem(sys.modules, "taxfill_web.launch")
    assert main(["web"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "taxfill-mcp[web]" in err and "uv sync" in err and "Traceback" not in err


def test_the_cli_and_the_server_never_load_the_web_packages(tmp_path):
    code = ("import sys, taxfill_mcp.cli, taxfill_mcp.server\n"
            f"taxfill_mcp.cli.main(['--root', {str(tmp_path)!r}, 'status', '2025'])\n"
            "sys.exit(any(m in sys.modules for m in ('taxfill_web', 'fastapi')))")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0 and "No workspace" in proc.stdout, proc.stderr
