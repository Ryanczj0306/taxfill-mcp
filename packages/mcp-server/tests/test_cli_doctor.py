"""`taxfill doctor` (JO1): offline, read-only, shareable by default; `--clients` prints the MCP config.

Every workspace and blank cache below is a temp folder; the checks are fed synthetic inputs where a real install
cannot produce the failure (an old Python, an mcp 2.x SDK). The privacy guard makes every listing or read of the
workspace folder raise, so a doctor that looked inside it would fail here, not leak.
"""
from __future__ import annotations

import builtins
import json
import os
import shlex
import socket
import sys
import time
import tomllib
from pathlib import Path

import pytest

import taxfill_mcp.cli as cli
import taxfill_mcp.server as server
from taxfill_mcp import doctor
from taxfill_mcp.cli import main

REPO = Path(__file__).resolve().parents[3]
SENTINEL = "999-88-0000 DOCTOR-SENTINEL Avery Example"


def _pinned_tool_count() -> int:
    import importlib.util

    spec = importlib.util.spec_from_file_location("release_smoke", REPO / "scripts" / "release_smoke.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    names, count = mod.pinned_tools(REPO / "packages" / "mcp-server" / "tests" / "test_server_e2e.py")
    return count or len(names)


@pytest.fixture()
def env(tmp_path, monkeypatch) -> Path:
    """A temp workspace and blank cache; the working directory is a temp folder (no ./taxfill-workspace)."""
    monkeypatch.setenv("TAXFILL_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "blanks"))
    monkeypatch.delenv("TAXFILL_DATA_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture()
def no_network(monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("taxfill doctor/demo opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def _run(capsys, *argv: str) -> tuple[int, str]:
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


# ── the real install ─────────────────────────────────────────────────────────────────────────────────────────


def test_doctor_passes_on_this_install_offline(env, capsys, no_network):
    code, out = _run(capsys, "doctor")
    assert code == 0, out
    assert out.startswith(doctor.HEADER + "\n")
    for line in ("[ok] python:", "[ok] dependencies:", "[ok] versions:", "[ok] mcp-sdk:", "[ok] data:",
                 "[ok] server:", "[ok] workspace:", "[info] network:"):
        assert line in out, out
    assert f"registers {_pinned_tool_count()} tools" in out  # read from the registry, held to the pinned count
    assert "taxfill doctor --clients" in out and "taxfill demo" in out
    # ONB-8: the "Next:" commands run as printed: from this checkout (cwd outside it) `uv run --project ~/... taxfill`
    assert f"Next: `{doctor.taxfill_command('doctor', '--clients')}`" in out
    assert f"`{doctor.taxfill_command('demo')}` runs" in out and "`uv run --project " in out
    assert out.rstrip().splitlines()[-1] == "Result: ready (0 problems, 0 warnings)"  # the footer


def test_doctor_json_shape(env, capsys):
    code, out = _run(capsys, "doctor", "--json")
    report = json.loads(out)
    assert code == 0 and report["doctor"] == 1 and report["ok"] is True
    assert set(report) == {"doctor", "ok", "summary", "checks", "connect"}
    assert set(report["summary"]) == {"ok", "warn", "fail", "info"}
    assert sum(report["summary"].values()) == len(report["checks"])
    assert {c["id"] for c in report["checks"]} >= {"python", "dependencies", "versions", "mcp-sdk", "data", "server",
                                                    "workspace", "blank-cache", "uv", "network", "install"}
    for check in report["checks"]:
        assert set(check) == {"id", "status", "message", "fix"} and check["status"] in doctor.STATUSES
    assert report["connect"]["install_mode"] == "checkout" and "launch" not in report["connect"]


@pytest.mark.parametrize("argv", [["doctor"], ["doctor", "--json"]], ids=["text", "json"])
def test_the_default_report_shows_no_home_path(env, capsys, argv):
    """Shareable in an issue: the home folder is "~" everywhere (the real one: the checkout and the venv live in it)."""
    _, out = _run(capsys, *argv)
    home = str(Path.home())
    assert home not in out and str(Path.home().resolve()) not in out, out
    if str(REPO).startswith(home):
        assert str(Path("~") / REPO.relative_to(home)) in out  # the checkout, shown with "~"


def test_clients_prints_absolute_config_with_the_warning(env, capsys, no_network):
    code, out = _run(capsys, "doctor", "--clients")
    assert code == 0
    assert doctor.CLIENTS_WARNING in out and str(REPO) in out
    assert out.rstrip().splitlines()[-1].startswith("Result: ready")
    for heading in ("Claude Code", "Claude Desktop / Cowork", "Codex CLI", "VS Code / GitHub Copilot", ".vscode/mcp.json",
                    "[mcp_servers.taxfill]", "claude mcp add --scope user taxfill --"):
        assert heading in out, heading
    code, out = _run(capsys, "doctor", "--clients", "--json")
    connect = json.loads(out)["connect"]
    assert connect["launch"][-3:] == ["--project", str(REPO), "taxfill-mcp"]
    assert connect["skills"]["claude"] == str(REPO / "skills" / "claude" / "SKILL.md")


# ── the snippets parse back ──────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("cmd", [
    ["/opt/homebrew/bin/uv", "run", "--project", "/Users/demo/taxfill-mcp", "taxfill-mcp"],
    ["C:\\Users\\Demo User\\uv.exe", "run", "--project", "C:\\Users\\Demo User\\taxfill mcp", "taxfill-mcp"],
    ["uvx", "taxfill-mcp"],
], ids=["posix", "windows-with-spaces", "uvx"])
def test_every_snippet_parses_to_the_same_command(cmd):
    snip = doctor.client_snippets(cmd, checkout=None)
    assert snip["claude_code"].startswith("claude mcp add --scope user taxfill -- ")
    assert shlex.split(snip["claude_code"])[7:] == cmd
    desktop = json.loads(json.dumps(snip["claude_desktop"]))["mcpServers"]["taxfill"]
    assert [desktop["command"], *desktop["args"]] == cmd
    codex = tomllib.loads(snip["codex_toml"])["mcp_servers"]["taxfill"]
    assert [codex["command"], *codex["args"]] == cmd
    # VS Code's documented formats (code.visualstudio.com/docs/copilot/reference/mcp-configuration): the Copilot
    # "mcpServers" object with type stdio and tools ["*"], and the older .vscode/mcp.json "servers" object.
    copilot = snip["vscode_copilot"]["mcpServers"]["taxfill"]
    assert copilot["type"] == "stdio" and copilot["tools"] == ["*"] and [copilot["command"], *copilot["args"]] == cmd
    legacy = snip["vscode_mcp_json"]["servers"]["taxfill"]
    assert legacy["type"] == "stdio" and [legacy["command"], *legacy["args"]] == cmd
    assert snip["skills"]["claude"] == "https://github.com/Ryanczj0306/taxfill-mcp/blob/main/skills/claude/SKILL.md"
    for rel in doctor.SKILL_FILES.values():
        assert (REPO / rel).is_file(), rel  # the GitHub URLs point at files that exist


@pytest.mark.parametrize("folder", [
    "/Users/x/Taxes \N{GRINNING FACE}/taxfill-mcp",  # above U+FFFF: json.dumps wrote a surrogate pair TOML refuses
    "/Users/x/\U00020000/taxfill-mcp",  # CJK Extension B
    "/Users/ana maría/税务 2025/taxfill-mcp",
    '/Users/x/Tax "2025"/taxfill-mcp',
    "C:\\Users\\Demo User\\taxfill-mcp\\",
    "/Users/x/tab\there/bell\x07/del\x7f/nul\x00/nl\n/taxfill-mcp",
], ids=["emoji", "cjk-ext-b", "spaces-accents-cjk", "quotes", "backslashes", "control-chars"])
def test_the_codex_toml_is_valid_for_any_path(folder):
    """ONB-6: TOML basic strings (toml.io v1.0.0, String): "Any Unicode character may be used except those that must
    be escaped: quotation mark, backslash, and the control characters other than tab (U+0000 to U+0008, U+000A to
    U+001F, U+007F)", and "The escape codes must be valid Unicode scalar values." Every path parses back exactly."""
    cmd = ["/opt/homebrew/bin/uv", "run", "--project", folder, "taxfill-mcp"]
    toml = doctor.client_snippets(cmd, checkout=None)["codex_toml"]
    codex = tomllib.loads(toml)["mcp_servers"]["taxfill"]
    assert [codex["command"], *codex["args"]] == cmd
    assert "\\ud8" not in toml.lower()  # no surrogate escape
    for ch in folder:
        if ch.isprintable() and ch not in '"\\':
            assert ch in toml  # written as itself, not escaped
    assert len(toml.splitlines()) == 3  # a newline in a path never breaks a line


def test_the_taxfill_command_each_install_mode_prints(tmp_path):
    """ONB-8: `uv run` does not put `taxfill` on PATH, so a bare `taxfill ...` printed for a source checkout failed with
    "command not found". Each line the CLI suggests starts the way this install runs `taxfill`."""
    inside = REPO / "packages" / "core"
    assert doctor.cli_words("checkout", REPO, cwd=REPO) == ["uv", "run", "taxfill"]
    assert doctor.cli_words("checkout", REPO, cwd=inside) == ["uv", "run", "taxfill"]
    assert doctor.cli_words("checkout", REPO, cwd=tmp_path) == ["uv", "run", "--project", str(REPO), "taxfill"]
    assert doctor.cli_words("uvx", None, which=lambda n: None) == ["uvx", "--from", "taxfill-mcp", "taxfill"]
    bindir = tmp_path / "venv" / "bin"
    bindir.mkdir(parents=True)
    python = str(bindir / "python")
    assert doctor.cli_words("venv", None, executable=python) == [python, "-m", "taxfill_mcp.cli"]  # no script
    script = bindir / ("taxfill.exe" if os.name == "nt" else "taxfill")
    script.write_text("")
    assert doctor.cli_words("venv", None, executable=python, which=lambda n: str(script)) == ["taxfill"]
    assert doctor.cli_words("venv", None, executable=python, which=lambda n: None) == [str(script)]  # not on PATH
    assert doctor.cli_words("venv", None, executable=python, which=lambda n: "/elsewhere/taxfill") == [str(script)]


def test_shell_line_shows_home_as_a_tilde_the_shell_still_expands():
    home = str(Path.home())
    line = doctor.shell_line(["uv", "run", "--project", os.path.join(home, "Tax Tools", "taxfill-mcp"), "taxfill"])
    assert line == "uv run --project ~/'Tax Tools/taxfill-mcp' taxfill" and home not in line
    assert doctor.shell_line(["/opt/x y/taxfill", "call", '{"a": 1}']) == "'/opt/x y/taxfill' call '{\"a\": 1}'"


def _symlinked_home(tmp_path: Path, monkeypatch, target: Path) -> Path:
    """HOME set to a symlink to ``target`` (FreeBSD's /home -> /usr/home, a relocated or automounted home)."""
    link = tmp_path / "home-link"
    link.symlink_to(target, target_is_directory=True)
    monkeypatch.setenv("HOME", str(link))
    assert Path.home() == link and Path.home().resolve() == target.resolve()
    return link


@pytest.mark.skipif(os.name == "nt", reason="HOME and directory symlinks: POSIX")
def test_shell_line_finds_the_home_folder_through_a_symlinked_home(tmp_path, monkeypatch):
    """The round-2 review of ONB-8: with HOME a symlink, the checkout path (resolved by _checkout_of) is spelled
    through the link's target, and shell_line compared it with the raw HOME only, so doctor's `Next:` line and
    connect.next printed the absolute home path while every other line, through home_display, printed `~`. The home
    folder is now matched by its resolved path, as home_display matches it; the line still runs."""
    from taxfill_core.datadir import home_display

    real = tmp_path / "real-home"
    checkout = real / "Tax Tools" / "taxfill-mcp"
    checkout.mkdir(parents=True)
    link = _symlinked_home(tmp_path, monkeypatch, real)
    expected = "uv run --project ~/'Tax Tools/taxfill-mcp' taxfill"
    for spelled in (checkout, link / "Tax Tools" / "taxfill-mcp"):  # the resolved spelling and HOME's own
        assert doctor.shell_line(["uv", "run", "--project", str(spelled), "taxfill"]) == expected
        assert home_display(spelled) == "~/Tax Tools/taxfill-mcp"  # what the rest of the report prints
    assert doctor.shell_line(doctor.cli_words("checkout", checkout, cwd=tmp_path)) == expected
    assert doctor.shell_line([str(real)]) == doctor.shell_line([str(link)]) == "~"
    # it runs: the shell expands ~ to HOME, the link, which is the same folder
    words = [os.path.expanduser(w) for w in shlex.split(expected)]
    assert Path(words[3]).resolve() == checkout.resolve()

    # another link to the home folder, outside it, is the home folder too
    other = tmp_path / "other-link"
    other.symlink_to(real, target_is_directory=True)
    assert doctor.shell_line([str(other / "bin" / "taxfill"), "doctor"]) == "~/bin/taxfill doctor"
    # only the home folder is resolved: a venv's python under it, a symlink to an interpreter outside it, keeps its
    # own path (its target would run outside the venv)
    interpreter = tmp_path / "pythons" / "python3.12"
    interpreter.parent.mkdir()
    interpreter.write_text("")
    venv_python = checkout / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    venv_python.symlink_to(interpreter)
    assert doctor.shell_line([str(venv_python), "-m", "taxfill_mcp.cli"]) == \
        "~/'Tax Tools/taxfill-mcp/.venv/bin/python' -m taxfill_mcp.cli"
    # a relative word is never resolved against the working directory, even inside the home folder
    monkeypatch.chdir(real)
    assert doctor.shell_line(["uv", "run", "taxfill", "doctor"]) == "uv run taxfill doctor"
    # outside the home folder a path is printed as given; HOME=/ turns nothing into ~ (as _scrub)
    assert doctor.shell_line([str(tmp_path / "x y" / "taxfill")]) == shlex.quote(str(tmp_path / "x y" / "taxfill"))
    monkeypatch.setenv("HOME", "/")
    assert doctor.shell_line(["/usr/bin/taxfill"]) == "/usr/bin/taxfill"


@pytest.mark.skipif(os.name == "nt", reason="HOME and directory symlinks: POSIX")
def test_the_default_report_shows_no_home_path_through_a_symlinked_home(env, capsys, monkeypatch):
    """The round-2 review's reproduction: HOME a symlink to a folder that holds this checkout. Every line the default
    report and --json print, the `Next:` line and connect.next included, shows that folder as `~` in both
    spellings, and so do the lines the CLI and the server's terminal hint suggest (demo --steps starts its lines with
    the same command)."""
    home_target = REPO.parent
    if home_target == Path(home_target.anchor):
        pytest.skip("the checkout sits at the filesystem root")
    link = _symlinked_home(env, monkeypatch, home_target)
    spellings = (str(link), str(home_target), str(home_target.resolve()))

    _, text = _run(capsys, "doctor")
    _, raw = _run(capsys, "doctor", "--json")
    _, listing = _run(capsys, "demo", "--list")
    report = json.loads(raw)
    hint = server.tty_hint(doctor.taxfill_command())
    for out in (text, raw, listing, hint):
        assert not any(spelling in out for spelling in spellings), out
    if report["connect"]["install_mode"] == "checkout":  # the Next: commands, shown with ~ and still runnable
        command = f"uv run --project ~/{shlex.quote(REPO.name)} taxfill"
        assert doctor.taxfill_command() == command
        assert f"Next: `{command} doctor --clients`" in text and f"`{command} demo` runs" in text
        assert report["connect"]["next"].startswith(f"{command} doctor --clients ")
        assert f"`{command} doctor`" in hint and f"{command} demo --scenario" in listing


def test_install_mode_and_launch_command(tmp_path):
    mode, checkout = doctor.install_mode(REPO / "packages" / "mcp-server" / "src" / "taxfill_mcp" / "__init__.py",
                                         sys.prefix)
    assert (mode, checkout) == ("checkout", REPO)
    assert doctor.launch_command("checkout", REPO, uv="/x/uv", uvx=None, executable=sys.executable) == [
        "/x/uv", "run", "--project", str(REPO), "taxfill-mcp"]
    site = tmp_path / "lib" / "site-packages" / "taxfill_mcp" / "__init__.py"
    uvx_prefix = str(tmp_path / ".cache" / "uv" / "archive-v0" / "abc123")
    assert doctor.install_mode(site, uvx_prefix) == ("uvx", None)
    assert doctor.launch_command("uvx", None, uv=None, uvx="/x/uvx", executable="") == ["/x/uvx", "taxfill-mcp"]
    assert doctor.install_mode(site, str(tmp_path / "venv")) == ("venv", None)
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    script = tmp_path / "venv" / "bin" / ("taxfill-mcp.exe" if os.name == "nt" else "taxfill-mcp")
    script.write_text("")
    assert doctor.launch_command("venv", None, uv=None, uvx=None,
                                 executable=str(tmp_path / "venv" / "bin" / "python")) == [str(script)]


# ── each failure the checks catch ────────────────────────────────────────────────────────────────────────────

GOOD = {"taxfill-core": "0.1.0", "taxfill-mcp": "0.1.0", "mcp": "1.28.0", "pydantic": "2.13.4", "pypdf": "6.13.2",
        "pypdfium2": "5.9.0", "PyYAML": "6.0.3"}
REQUIRES = ["mcp<2,>=1.2", "taxfill-core==0.1.0"]


def _status(checks, cid):
    return next(c for c in checks if c.id == cid)


def test_python_below_3_11_fails():
    assert doctor.check_python((3, 10, 12), "/usr/bin/python3").status == "fail"
    assert doctor.check_python((3, 11, 0), "/usr/bin/python3").status == "ok"


def test_the_package_checks():
    assert all(c.status == "ok" for c in doctor.check_packages(GOOD, "0.1.0", "0.1.0", REQUIRES, None))
    assert all(c.status == "ok" for c in doctor.check_packages({**GOOD, "taxfill-core": None, "taxfill-mcp": None},
                                                               "0.1.0", "0.1.0", None, None))  # from source
    mismatch = doctor.check_packages({**GOOD, "taxfill-core": "0.2.0"}, "0.2.0", "0.1.0", REQUIRES, None)
    assert _status(mismatch, "versions").status == "fail"
    missing = doctor.check_packages({**GOOD, "pypdfium2": None}, "0.1.0", "0.1.0", REQUIRES, None)
    assert _status(missing, "dependencies").status == "fail" and "pypdfium2" in _status(missing, "dependencies").message
    for dists, requires, error in (({**GOOD, "mcp": "2.3.0"}, REQUIRES, None),
                                   (GOOD, REQUIRES, "ModuleNotFoundError: No module named 'mcp.server.fastmcp'"),
                                   (GOOD, ["mcp>=1.2", "taxfill-core==0.1.0"], None)):
        sdk = _status(doctor.check_packages(dists, "0.1.0", "0.1.0", requires, error), "mcp-sdk")
        assert sdk.status == "fail" and "mcp<2" in sdk.fix, sdk


def test_an_empty_data_dir_fails_the_doctor(env, capsys, monkeypatch):
    empty = env / "empty-data"
    empty.mkdir()
    monkeypatch.setenv("TAXFILL_DATA_DIR", str(empty))
    code, out = _run(capsys, "doctor")
    assert code == 1 and "[FAIL] data: TAXFILL_DATA_DIR" in out and "Result: 1 problem" in out


def test_a_broken_knowledge_pack_fails_the_data_check(tmp_path):
    (tmp_path / "knowledge" / "federal").mkdir(parents=True)
    (tmp_path / "formpacks").mkdir()
    (tmp_path / "knowledge" / "federal" / "2025.yaml").write_text("tax_year: [unclosed\n")
    check, year = doctor.check_data(tmp_path, "TAXFILL_DATA_DIR", filing_grade=lambda y: True,
                                    load=lambda y: (_ for _ in ()).throw(ValueError("bad pack")))
    assert check.status == "fail" and year is None and "does not load" in check.message


def test_the_workspace_check(tmp_path):
    missing = tmp_path / "not-yet" / "ws"
    assert doctor.check_workspace(missing, "TAXFILL_WORKSPACE").status == "ok"  # created on first save
    assert "not created yet" in doctor.check_workspace(missing, "TAXFILL_WORKSPACE").message
    (tmp_path / "file").write_text("x")
    assert doctor.check_workspace(tmp_path / "file", "--root").status == "fail"
    no_write = lambda path, mode: False  # noqa: E731
    assert doctor.check_workspace(tmp_path, "--root", access=no_write).status == "fail"
    assert doctor.check_workspace(missing, "--root", access=no_write).status == "fail"


def test_a_workspace_that_cannot_be_stat_ed_is_a_fail_not_a_crash(tmp_path, monkeypatch):
    def no_search(self, *a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "exists", no_search)
    check = doctor.check_workspace(tmp_path / "locked" / "ws", "TAXFILL_WORKSPACE")
    assert check.status == "fail" and "cannot be checked: PermissionError" in check.message and check.fix


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="POSIX permissions; root can write anywhere")
def test_an_unwritable_root_fails_the_doctor(env, capsys):
    locked = env / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        code, out = _run(capsys, "--root", str(locked), "doctor")
    finally:
        locked.chmod(0o700)
    assert code == 1 and "[FAIL] workspace:" in out and "(--root)" in out and "is not writable" in out


def test_the_blank_cache_check(tmp_path):
    blanks = [("f1040", "https://www.irs.gov/pub/irs-prior/f1040--2025.pdf", "0" * 64),
              ("sched_b", "https://www.irs.gov/pub/irs-prior/f1040sb--2025.pdf", "1" * 64)]
    cold = doctor.check_blank_cache(tmp_path / "c", "TAXFILL_BLANKS_CACHE", 2025, blanks, cached=lambda u, s: False)
    assert cold.status == "info" and "0 of 2" in cold.message and "taxfill seed-blank" in cold.fix
    warm = doctor.check_blank_cache(tmp_path / "c", "TAXFILL_BLANKS_CACHE", 2025, blanks, cached=lambda u, s: True)
    assert warm.status == "ok" and "2 of 2" in warm.message


def test_a_missing_uv_warns_but_the_doctor_still_passes(env, capsys, monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    code, out = _run(capsys, "doctor")
    assert code == 0 and "[warn] uv:" in out and doctor.UV_INSTALL_URL in out
    assert "Result: ready (0 problems, 1 warning)" in out
    assert doctor.check_uv(lambda n: None, needed=False).status == "info"


def test_usage_errors_exit_2(capsys):
    with pytest.raises(SystemExit) as caught:
        main(["doctor", "--bogus"])
    assert caught.value.code == 2


# ── privacy: the workspace is never listed, and none of the user's files in it read ─────────────────────────────


def test_doctor_never_lists_the_workspace_and_opens_only_the_cached_blanks_by_name(env, capsys, monkeypatch,
                                                                                  no_network):
    """ONB-7: with the blank cache inside the workspace (an installed package's default), doctor opens the cached public
    blank forms there, each at its own cache name, to digest-check them: so "its contents were not read" was not
    true. What holds, and what the output and the docs now say: it never lists the workspace and never reads the
    user's files; the only files it opens are the pinned blanks, by name."""
    from taxfill_core.fetch import _cache_path

    root = env / "ws"
    (root / "2025" / "documents").mkdir(parents=True)
    (root / "2025" / "profile.json").write_text(json.dumps({"identity": {"tax_id": SENTINEL}}))
    (root / "2025" / "documents" / "w2.pdf").write_text(SENTINEL)
    cache = root / ".cache" / "blanks"
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(cache))  # a cache inside the workspace
    _, year = doctor.check_data(REPO, "checkout")
    pinned = {_cache_path(cache, url).resolve(): key for key, url, _ in doctor._federal_blanks(REPO, year)}
    planted = next(path for path, key in pinned.items() if key == "f1040")
    cache.mkdir(parents=True)
    planted.write_bytes(b"%PDF-1.7 a stale copy, not the pinned blank")  # opened to hash it; counts as not cached
    resolved = root.resolve()
    opened: set[Path] = set()

    def inside(path) -> Path | None:
        try:
            target = Path(os.fspath(path)).resolve()
            target.relative_to(resolved)
            return target
        except (ValueError, TypeError, OSError):
            return None

    def check_open(target, what: str) -> None:
        hit = inside(target) if not isinstance(target, int) else None
        if hit is None:
            return
        if hit not in pinned:
            raise AssertionError(f"doctor read a file in the workspace: {what}({target!r})")
        opened.add(hit)

    def guard_listing(original):
        def guarded(*args, **kwargs):
            target = args[0] if args else kwargs.get("path", ".")
            if not isinstance(target, int) and inside(target) is not None:
                raise AssertionError(f"doctor listed the workspace: {original.__name__}({target!r})")
            return original(*args, **kwargs)
        return guarded

    def guard_open(original):
        def guarded(*args, **kwargs):
            check_open(args[0] if args else kwargs.get("file"), original.__name__)
            return original(*args, **kwargs)
        return guarded

    for module, name in ((os, "listdir"), (os, "scandir")):
        monkeypatch.setattr(module, name, guard_listing(getattr(module, name)))
    monkeypatch.setattr(builtins, "open", guard_open(builtins.open))
    for name in ("iterdir", "glob", "rglob"):
        original = getattr(Path, name)

        def listing(self, *a, __original=original, **k):
            if inside(self) is not None:
                raise AssertionError(f"doctor listed the workspace: Path.{__original.__name__}({self})")
            return __original(self, *a, **k)
        monkeypatch.setattr(Path, name, listing)
    for name in ("open", "read_text", "read_bytes"):
        original = getattr(Path, name)

        def reading(self, *a, __original=original, **k):
            check_open(self, f"Path.{__original.__name__}")
            return __original(self, *a, **k)
        monkeypatch.setattr(Path, name, reading)

    for argv in (["--root", str(root), "doctor"], ["doctor", "--json"], ["doctor", "--clients"]):
        opened.clear()
        code, out = _run(capsys, *argv)
        assert code == 0, out
        assert "DOCTOR-SENTINEL" not in out and "999-88-0000" not in out
        assert "not listed, and none of your files were read" in out
        assert "looked up by name and digest-checked" in out
        assert opened == {planted}  # the one cached blank on disk, at its own name; nothing else in the workspace
    assert "its contents" not in doctor.render_text(doctor.run_doctor(None, which=lambda _n: None))


# ── --version and the server's terminal hint ─────────────────────────────────────────────────────────────────


def test_version(capsys):
    import taxfill_core
    import taxfill_mcp

    with pytest.raises(SystemExit) as caught:
        main(["--version"])
    assert caught.value.code == 0
    assert capsys.readouterr().out == f"taxfill {taxfill_mcp.__version__} (taxfill-core {taxfill_core.__version__})\n"


class _Stdin:
    def __init__(self, tty: bool) -> None:
        self.tty = tty

    def isatty(self) -> bool:
        return self.tty


@pytest.mark.parametrize("tty", [True, False], ids=["terminal", "mcp-client-pipe"])
def test_the_server_hints_only_in_a_terminal_and_never_on_stdout(monkeypatch, capsys, tty):
    import signal

    ran, handlers = [], []
    monkeypatch.setattr(server.mcp, "run", lambda *a, **k: ran.append(True))
    monkeypatch.setattr(sys, "stdin", _Stdin(tty))
    monkeypatch.setattr(signal, "signal", lambda sig, handler: handlers.append((sig, handler)))
    server.main()
    out, err = capsys.readouterr()
    assert ran == [True] and out == ""  # stdout carries only the protocol
    assert err == (server.tty_hint(doctor.taxfill_command()) + "\n" if tty else "")
    # Ctrl+C quits at once only when a person started it; an MCP client's pipe keeps the default handling
    assert handlers == ([(signal.SIGINT, server._quit_on_ctrl_c)] if tty else [])


def test_the_hint_names_a_quit_key_that_works_and_a_doctor_command_that_runs():
    hint = server.tty_hint("uv run taxfill")
    assert "`uv run taxfill doctor`" in hint and "Ctrl+C" in hint
    assert ("Ctrl+Z then Enter" if os.name == "nt" else "Ctrl+D") in hint


def _server_in_a_terminal(tmp_path):
    """Start the real server module with a pseudo-terminal as its stdin and controlling terminal (a person who ran
    `taxfill-mcp` by hand), stdout and stderr on pipes; return (process, pty master, stderr so far)."""
    import select
    import subprocess

    import taxfill_core
    import taxfill_mcp

    src = os.pathsep.join(str(Path(m.__file__).parents[1]) for m in (taxfill_mcp, taxfill_core))
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [src, os.environ.get("PYTHONPATH")])),
           "TAXFILL_WORKSPACE": str(tmp_path / "ws"), "TAXFILL_BLANKS_CACHE": str(tmp_path / "blanks")}
    # the child takes the pty as its controlling terminal, so a typed ^C raises SIGINT the way a real terminal does
    boot = ("import fcntl, os, sys, termios\n"
            "try:\n    fcntl.ioctl(0, termios.TIOCSCTTY, 0)\n    os.tcsetpgrp(0, os.getpgrp())\n"
            "except OSError:\n    sys.exit(97)\n"
            "from taxfill_mcp.server import main\nmain()\n")
    master, slave = os.openpty()
    proc = subprocess.Popen([sys.executable, "-c", boot], stdin=slave, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env, cwd=tmp_path, start_new_session=True)
    os.close(slave)
    err, deadline = b"", 60
    while b"to quit." not in err and deadline > 0 and proc.poll() is None:
        ready, _, _ = select.select([proc.stderr], [], [], 1)
        deadline -= 1
        if ready:
            err += os.read(proc.stderr.fileno(), 4096)
    if proc.poll() == 97:
        pytest.skip("this host gives a pseudo-terminal no controlling-terminal role")
    assert b"to quit." in err, err.decode(errors="replace")
    time.sleep(2)  # let the stdio transport reach its blocking read on the terminal, where the old hang was
    return proc, master, err


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "openpty"), reason="needs a POSIX pseudo-terminal")
@pytest.mark.parametrize(("key", "code"), [(b"\x03", 130), (b"\x04", 0)], ids=["ctrl-c", "ctrl-d"])
def test_the_quit_keys_the_hint_names_quit_the_real_server(tmp_path, key, code):
    """ONB-1: the hint said "press Ctrl+C to quit", but the stdio reader thread sat in a blocking read() on the
    terminal: one Ctrl+C left the server running with a traceback, a third aborted it ("Fatal Python error:
    _enter_buffered_busy"). Both keys the hint names now end it promptly, and stdout stays empty."""
    import subprocess

    proc, master, err = _server_in_a_terminal(tmp_path)
    try:
        os.write(master, key)  # typed into the terminal: ^C raises SIGINT, ^D ends the input
        try:
            returncode = proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            pytest.fail(f"taxfill-mcp ignored {key!r} for 15 s in a terminal")
        out, rest = proc.communicate(timeout=5)
    finally:
        os.close(master)
    assert returncode == code, (err + rest).decode(errors="replace")
    assert out == b""  # stdout carries only the protocol: nothing here
    assert b"Traceback" not in err + rest and b"Fatal Python error" not in err + rest


def test_the_cli_docstring_and_help_name_every_subcommand(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    help_text = capsys.readouterr().out
    for name in ("doctor", "demo", "status", "reconcile", "purge", "introspect", "seed-blank", "locate", "tools",
                 "call"):
        assert f"taxfill {name}" in cli.__doc__, name
        assert name in help_text, name
    tools_md = (REPO / "docs" / "TOOLS.md").read_text(encoding="utf-8")
    for phrase in ("taxfill doctor", "taxfill demo", "taxfill --version", "--clients", "--steps"):
        assert phrase in tools_md, phrase
