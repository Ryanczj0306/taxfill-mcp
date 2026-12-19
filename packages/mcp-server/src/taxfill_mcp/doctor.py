"""``taxfill doctor``: an offline, read-only check of a taxfill install.

It never goes online and never reads anything about the user: the workspace check looks only at where the
workspace would live and whether that folder can be written (``os.access``), never at what is inside it. It never
lists a folder: the only files it opens are the cached public blank forms, each looked up by its own cache name and
digest-checked (from an installed package that cache is the workspace's ``.cache/blanks``, ONB-7). The
default report shows the home folder as ``~`` so it can be pasted into a bug report; ``--clients`` adds the MCP
client configuration with absolute paths, which carry the home-folder path and are printed with that warning.

Each check is a small function of its inputs (the tests feed them directly); :func:`run_doctor` gathers the inputs
from the running install.
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from taxfill_core.datadir import DATA_DIR_ENV, home_display, user_path

__all__ = [
    "HEADER", "Check", "DoctorReport", "check_python", "check_packages", "check_data", "check_server",
    "check_workspace", "check_blank_cache", "check_uv", "check_network", "install_mode", "launch_command",
    "client_snippets", "cli_words", "taxfill_words", "shell_line", "taxfill_command", "run_doctor", "render_text",
    "to_json",
]

HEADER = "taxfill doctor — offline check; no network, nothing about you is read"
CLIENTS_WARNING = ("The snippets below contain your home-folder path: copy them into your own config, "
                   "do not paste them publicly.")
REPO_URL = "https://github.com/Ryanczj0306/taxfill-mcp"
UV_INSTALL_URL = "https://docs.astral.sh/uv/getting-started/installation/"
REQUIRED_DISTS = ("taxfill-core", "taxfill-mcp", "mcp", "pydantic", "pypdf", "pypdfium2", "PyYAML")
SKILL_FILES = {"claude": "skills/claude/SKILL.md", "codex": "skills/codex/AGENTS.md",
               "copilot": "skills/copilot/instructions.md"}
STATUSES = ("ok", "warn", "fail", "info")


@dataclass
class Check:
    id: str
    status: str  # ok | warn | fail | info
    message: str
    fix: str | None = None


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)
    connect: dict[str, Any] = field(default_factory=dict)
    command: str = "taxfill"  # how this install runs `taxfill` (cli_words), for the lines the report suggests

    @property
    def ok(self) -> bool:
        return not any(c.status == "fail" for c in self.checks)

    def summary(self) -> dict[str, int]:
        return {s: sum(c.status == s for c in self.checks) for s in STATUSES}


def _scrub(text: str) -> str:
    """A message with the home folder shown as ``~`` (an exception's text may carry an absolute path)."""
    home = Path.home()
    for spelling in sorted({str(home), str(home.resolve())}, key=len, reverse=True):
        if spelling not in ("", "/", "."):
            text = re.sub(re.escape(spelling) + r"(?![\w.-])", "~", text)
    return text


def _show(path: str | os.PathLike[str]) -> str:
    """A path for the shareable report: the home folder as ``~`` even when :func:`home_display` cannot relate it
    to home (a symlink under home that resolves outside it, such as a venv's python)."""
    return _scrub(home_display(path))


def _major(version: str | None) -> int | None:
    m = re.match(r"\s*(\d+)", version or "")
    return int(m.group(1)) if m else None


# ── the checks ───────────────────────────────────────────────────────────────────────────────────────────────


def check_python(version_info: Sequence[int], executable: str) -> Check:
    shown = ".".join(str(part) for part in version_info[:3])
    where = _show(executable) if executable else "an unknown interpreter"
    if tuple(version_info[:2]) < (3, 11):
        return Check("python", "fail", f"Python {shown} at {where}: taxfill needs Python 3.11 or newer",
                     "install a newer Python (`uv python install 3.12`), or let uv pick one: `uv sync` in the "
                     "checkout, or `uvx taxfill-mcp`")
    return Check("python", "ok", f"Python {shown} at {where}")


def check_packages(dists: dict[str, str | None], core_attr: str, mcp_attr: str, mcp_requires: list[str] | None,
                   fastmcp_error: str | None) -> list[Check]:
    """``dists``: installed distribution versions (None = not installed); the two ``__version__`` attributes;
    taxfill-mcp's Requires-Dist (None when it is not installed as a distribution); why FastMCP failed to import."""
    out: list[Check] = []
    missing = [name for name in REQUIRED_DISTS[2:] if not dists.get(name)]
    if missing:
        out.append(Check("dependencies", "fail", f"missing: {', '.join(missing)}",
                         "reinstall: `uv sync` in a checkout, or `uvx --refresh taxfill-mcp`"))
    else:
        out.append(Check("dependencies", "ok", ", ".join(f"{n} {dists[n]}" for n in REQUIRED_DISTS[2:])))

    seen = {"taxfill-mcp (module)": mcp_attr, "taxfill-core (module)": core_attr}
    for name in ("taxfill-mcp", "taxfill-core"):
        if dists.get(name):
            seen[f"{name} (installed)"] = dists[name]
    if len(set(seen.values())) > 1:
        out.append(Check("versions", "fail", "versions disagree: " + ", ".join(f"{k} {v}" for k, v in seen.items()),
                         "install matching releases of taxfill-mcp and taxfill-core (`uv sync`, or "
                         "`uvx --refresh taxfill-mcp`)"))
    else:
        how = "installed" if dists.get("taxfill-mcp") else "from source (not installed as a distribution)"
        out.append(Check("versions", "ok", f"taxfill-mcp {mcp_attr} and taxfill-core {core_attr}, {how}"))

    major = _major(dists.get("mcp"))
    capped = mcp_requires is None or any(
        re.match(r"mcp\s*[\[(<>=!~,\s]", req) and re.search(r"<\s*2(?:\.0)*\b", req) for req in mcp_requires)
    if fastmcp_error or (major is not None and major >= 2) or not capped:
        problem = (f"mcp {dists.get('mcp')} is installed, but taxfill needs the 1.x SDK" if major and major >= 2
                   else f"FastMCP does not import: {fastmcp_error}" if fastmcp_error
                   else "taxfill-mcp's requirements do not cap mcp below 2")
        out.append(Check("mcp-sdk", "fail", problem,
                         "pin mcp<2: the server imports FastMCP from the 1.x SDK, renamed in mcp 2.x "
                         "(docs/dev/PUBLISHING.md, the mcp<2 decision)"))
    else:
        out.append(Check("mcp-sdk", "ok", f"mcp {dists.get('mcp')}: FastMCP (1.x) imports"))
    return out


def check_data(root: Path, source: str, *, filing_grade: Callable[[int], bool] | None = None,
               load: Callable[[int], object] | None = None) -> tuple[Check, int | None]:
    """The knowledge/ and formpacks/ trees: present, which federal years, and one knowledge pack loads. Returns the
    check and the newest filing-grade federal year (None when the data is unusable)."""
    shown = f"{source} ({_show(root)})"
    if not ((root / "knowledge").is_dir() and (root / "formpacks").is_dir()):
        return Check("data", "fail", f"{shown}: no knowledge/ and formpacks/ folders there",
                     f"unset {DATA_DIR_ENV}, or point it at a folder that holds knowledge/ and formpacks/; "
                     f"or reinstall taxfill-core"), None
    years = sorted(int(p.stem) for p in (root / "knowledge" / "federal").glob("[0-9][0-9][0-9][0-9].yaml"))
    if not years:
        return Check("data", "fail", f"{shown}: no federal knowledge packs", "reinstall taxfill-core"), None
    if filing_grade is None or load is None:
        from taxfill_core.knowledge import load_knowledge, provisional_marker

        base = root / "knowledge"
        filing_grade = filing_grade or (lambda y: provisional_marker("federal", y, base_dir=base) is None)
        load = load or (lambda y: load_knowledge("federal", y, base_dir=base))
    graded = [y for y in years if filing_grade(y)]
    if not graded:
        return Check("data", "fail", f"{shown}: no filing-grade federal year", "reinstall taxfill-core"), None
    newest = graded[-1]
    try:
        load(newest)
    except Exception as exc:  # a broken pack: say which and why, without the absolute path
        return Check("data", "fail", f"{shown}: the {newest} federal knowledge pack does not load: "
                                     f"{_scrub(str(exc))[:300]}", "reinstall taxfill-core"), None
    packs = len(list((root / "formpacks" / "federal" / str(newest)).glob("*/pack.yaml")))
    later = [y for y in years if y > newest]
    tail = f"; {', '.join(map(str, later))} provisional (planning only)" if later else ""
    return Check("data", "ok", f"{shown}: federal knowledge {years[0]}-{years[-1]}, newest filing-grade year "
                               f"{newest}{tail}; {packs} federal form packs for {newest}"), newest


def check_server(list_tools: Callable[[], list[Any]] | None = None, version: str | None = None) -> Check:
    """The MCP server module imports and registers its tools (the count is read from the registry)."""
    try:
        if list_tools is None:
            import asyncio

            from taxfill_mcp.server import mcp

            tools = asyncio.run(mcp.list_tools())
            version = mcp._mcp_server.version
        else:
            tools = list_tools()
    except Exception as exc:
        return Check("server", "fail", f"the MCP server does not load: {type(exc).__name__}: {_scrub(str(exc))[:300]}",
                     "reinstall (`uv sync`, or `uvx --refresh taxfill-mcp`), then run `taxfill doctor` again")
    if not tools:
        return Check("server", "fail", "the MCP server registers no tools", "reinstall taxfill-mcp")
    return Check("server", "ok", f"the MCP server loads and registers {len(tools)} tools (reports version {version})")


def _nearest_existing(path: Path) -> Path:
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate
    return Path(path.anchor or ".")


def check_workspace(root: Path, source: str, *, access: Callable[[Path, int], bool] = os.access) -> Check:
    """Where the workspace lives and whether it can be written. Only stat and access calls: the folder is never
    listed and none of the user's files in it is read (the blank cache an installed package keeps inside it is
    :func:`check_blank_cache`'s, by name)."""
    try:
        return _check_workspace(root, source, access)
    except OSError as exc:  # e.g. a parent folder that cannot be searched (EACCES from stat)
        return Check("workspace", "fail", f"{_show(root)} ({source}) cannot be checked: {type(exc).__name__}",
                     "set TAXFILL_WORKSPACE (or --root) to a folder you own")


def _check_workspace(root: Path, source: str, access: Callable[[Path, int], bool]) -> Check:
    shown = f"{_show(root)} ({source})"
    if root.exists():
        if not root.is_dir():
            return Check("workspace", "fail", f"{shown} is a file, not a folder",
                         "point TAXFILL_WORKSPACE (or --root) at a folder")
        if not access(root, os.W_OK | os.X_OK):
            return Check("workspace", "fail", f"{shown} is not writable",
                         "make it writable, or set TAXFILL_WORKSPACE to a folder you own")
        return Check("workspace", "ok", f"{shown}: writable; not listed, and none of your files were read")
    parent = _nearest_existing(root)
    if not access(parent, os.W_OK | os.X_OK):
        return Check("workspace", "fail", f"{shown} does not exist and {_show(parent)} is not writable",
                     "set TAXFILL_WORKSPACE to a folder you can write to")
    return Check("workspace", "ok", f"{shown}: not created yet; the first save creates it")


def check_blank_cache(cache: Path, source: str, year: int | None,
                      blanks: list[tuple[str, str, str]] | None = None,
                      cached: Callable[[str, str], bool] | None = None) -> Check:
    """Where the official blank PDFs are cached and how many of ``year``'s pinned federal blanks are there.

    ``blanks``: (form key, source_url, sha256) per federal pack of ``year``. Each blank is looked up at its own
    cache name (digest-checked), never by listing the folder."""
    shown = f"{_show(cache)} ({source})"
    if year is None or not blanks:
        return Check("blank-cache", "info", f"{shown}; no pinned federal blanks to look for")
    if cached is None:
        from taxfill_core.fetch import cached_blank_path

        cached = lambda url, sha: cached_blank_path(url, sha, cache_dir=cache) is not None  # noqa: E731
    have = {key for key, url, sha in blanks if cached(url, sha)}
    where = (f"{shown}: {len(have)} of {len(blanks)} pinned {year} federal blanks cached (public forms, each looked "
             f"up by name and digest-checked)")
    if "f1040" in have or not any(key == "f1040" for key, _, _ in blanks):
        return Check("blank-cache", "ok", where)
    return Check("blank-cache", "info", where + f"; the {year} Form 1040 blank is not cached yet",
                 "nothing to do: the first fill_form downloads it from irs.gov (internet needed once); offline, "
                 "save it in a browser and run `taxfill seed-blank`")


def check_uv(which: Callable[[str], str | None] | None = None, run: Callable[..., Any] | None = None,
             needed: bool = True) -> Check:
    which, run = which or shutil.which, run or subprocess.run
    path = which("uv")
    if path is None:
        if needed:
            return Check("uv", "warn", "uv is not on PATH; the MCP config for this install starts the server with uv",
                         f"install uv: {UV_INSTALL_URL}")
        return Check("uv", "info", "uv is not on PATH (not needed for this install)")
    try:
        done = run([path, "--version"], capture_output=True, text=True, timeout=5)
        version = (done.stdout or "").strip() or "uv (version unknown)"
    except (OSError, subprocess.SubprocessError) as exc:
        return Check("uv", "warn", f"{_show(path)} did not run: {type(exc).__name__}",
                     f"reinstall uv: {UV_INSTALL_URL}")
    return Check("uv", "ok", f"{version} at {_show(path)}")


def check_network() -> Check:
    return Check("network", "info", "not tested: doctor never goes online. taxfill's only download is blank forms "
                                    "from the tax agencies' own sites, on first use of each form")


# ── how this install is launched, and the client snippets ────────────────────────────────────────────────────


def _checkout_of(module_file: Path) -> Path | None:
    """The source checkout ``taxfill_mcp`` runs from (packages/mcp-server/src/taxfill_mcp), if any."""
    parents = Path(module_file).resolve().parents
    if len(parents) > 4:
        repo = parents[4]
        if (repo / "formpacks").is_dir() and (repo / "pyproject.toml").is_file() and (repo / "packages").is_dir():
            return repo
    return None


def install_mode(module_file: Path, prefix: str) -> tuple[str, Path | None]:
    """('checkout', repo) | ('uvx', None) | ('venv', None)."""
    repo = _checkout_of(module_file)
    if repo is not None:
        return "checkout", repo
    parts = Path(prefix).parts
    if "uv" in parts and any(p.startswith(("archive-v", "environments-v")) for p in parts):
        return "uvx", None
    return "venv", None


def launch_command(mode: str, checkout: Path | None, *, uv: str | None, uvx: str | None,
                   executable: str) -> list[str]:
    """The command an MCP client runs to start this install's server (absolute paths where known)."""
    if mode == "checkout" and checkout is not None:
        return [uv or "uv", "run", "--project", str(checkout), "taxfill-mcp"]
    if mode == "uvx":
        return [uvx or "uvx", "taxfill-mcp"]
    bindir = Path(executable).parent
    script = bindir / ("taxfill-mcp.exe" if os.name == "nt" else "taxfill-mcp")
    return [str(script)] if script.exists() else [executable, "-m", "taxfill_mcp.server"]


def cli_words(mode: str, checkout: Path | None, *, cwd: Path | None = None,
              which: Callable[[str], str | None] | None = None, executable: str | None = None) -> list[str]:
    """The words that start the ``taxfill`` command for this install, for a line the user copies (ONB-8).

    A source checkout run through ``uv run`` does not put ``taxfill`` on PATH, so a bare ``taxfill ...`` line fails
    there with "command not found": from inside the checkout it is ``uv run taxfill``, from anywhere else
    ``uv run --project <checkout> taxfill``. uvx is ``uvx --from taxfill-mcp taxfill``. An installed venv is bare
    ``taxfill`` when that is the one on PATH, else its script's path (or ``<python> -m taxfill_mcp.cli``).
    """
    which = which or shutil.which
    if mode == "checkout" and checkout is not None:
        try:
            here, repo = (cwd or Path.cwd()).resolve(), checkout.resolve()
        except OSError:  # a deleted working directory
            here, repo = None, checkout
        if here is not None and (here == repo or repo in here.parents):
            return ["uv", "run", "taxfill"]
        return ["uv", "run", "--project", str(checkout), "taxfill"]
    if mode == "uvx":
        return ["uvx", "--from", "taxfill-mcp", "taxfill"]
    executable = executable or sys.executable
    script = Path(executable).parent / ("taxfill.exe" if os.name == "nt" else "taxfill")
    if script.exists():
        found = which("taxfill")
        try:
            on_path = found is not None and Path(found).resolve() == script.resolve()
        except OSError:
            on_path = False
        return ["taxfill"] if on_path else [str(script)]
    return [executable, "-m", "taxfill_mcp.cli"]


def taxfill_words() -> list[str]:
    """:func:`cli_words` for the running install (its mode from where ``taxfill_mcp`` is imported from)."""
    import taxfill_mcp

    mode, checkout = install_mode(Path(taxfill_mcp.__file__), sys.prefix)
    return cli_words(mode, checkout)


def _under_home(word: str) -> str | None:
    """The rest of the absolute path ``word`` below the home folder (``"."`` for the home folder itself), or None.

    The home folder is matched as :func:`home_display` matches it, by its resolved path: HOME may be a symlink
    (FreeBSD's /home -> /usr/home, a relocated or automounted home), and a path taxfill resolved (the checkout, from
    :func:`_checkout_of`) is then spelled through the link's target, which a plain prefix test against ``HOME`` missed.
    Only the ancestor that is the home folder is compared resolved; the rest of ``word`` is kept as given, so the line
    still runs what ``word`` names (a venv's python is a symlink, and its target would run outside the venv).
    """
    if not os.path.isabs(word):
        return None  # `uv`, `--project`, `taxfill`: never resolved against the working directory
    home = Path.home()
    try:
        real_home = home.resolve()
    except (OSError, RuntimeError):
        real_home = home
    if real_home == Path(real_home.anchor):
        return None  # HOME=/ would turn every path into "~/..." (_scrub skips it too)
    path = Path(word)
    for ancestor in (*reversed(path.parents), path):  # from the root down: the home folder itself, before any link
        if ancestor in (home, real_home):  # to it deeper in the path, so the word keeps its own spelling
            return str(path.relative_to(ancestor))
        try:
            if ancestor.resolve() == real_home:
                return str(path.relative_to(ancestor))
        except (OSError, RuntimeError):  # a symlink loop on the way
            continue
    return None


def shell_line(words: Sequence[str]) -> str:
    """``words`` as one POSIX shell line, the home folder written as ``~`` (shareable, and still runnable: a leading
    ``~/`` stays outside the quotes, so the shell expands it). The home folder is found as :func:`home_display` finds
    it, through a symlinked HOME too, so this line never shows a path the rest of the report prints as ``~``."""
    out = []
    for word in words:
        rest = _under_home(word)
        if rest is None:
            out.append(shlex.quote(word))
        else:
            out.append("~" if rest == "." else "~/" + shlex.quote(rest))
    return " ".join(out)


def taxfill_command(*args: str) -> str:
    """A ready ``taxfill <args>`` line for the running install, e.g. ``uv run taxfill doctor --clients``."""
    return shell_line([*taxfill_words(), *args])


def _toml_str(value: str) -> str:
    """``value`` as a TOML basic string (toml.io v1.0.0, String): a quotation mark and a backslash are escaped,
    and so are the control characters (U+0000 to U+001F, U+007F) as ``\\uXXXX``; every other character is written
    as itself. Not json.dumps: it escapes a character above U+FFFF as a UTF-16 surrogate pair, and TOML requires
    each escape to be a Unicode scalar value, so a path with an emoji or a CJK Extension B character broke the
    Codex snippet (ONB-6)."""
    out = []
    for ch in value:
        if ch in ('"', "\\"):
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def client_snippets(cmd: list[str], *, checkout: Path | None) -> dict[str, Any]:
    """Copy-paste MCP configuration for each client, for the launch command ``cmd``."""
    command, args = cmd[0], cmd[1:]
    if checkout is not None:
        skills = {name: str(checkout / rel) for name, rel in SKILL_FILES.items()}
    else:
        skills = {name: f"{REPO_URL}/blob/main/{rel}" for name, rel in SKILL_FILES.items()}
    return {
        "launch": cmd,
        "claude_code": shlex.join(["claude", "mcp", "add", "--scope", "user", "taxfill", "--", *cmd]),
        "claude_desktop": {"mcpServers": {"taxfill": {"command": command, "args": args}}},
        "codex_toml": (f"[mcp_servers.taxfill]\ncommand = {_toml_str(command)}\n"
                       f"args = [{', '.join(_toml_str(a) for a in args)}]\n"),
        "vscode_copilot": {"mcpServers": {"taxfill": {"type": "stdio", "command": command, "args": args,
                                                       "tools": ["*"]}}},
        "vscode_mcp_json": {"servers": {"taxfill": {"type": "stdio", "command": command, "args": args}}},
        "skills": skills,
    }


# ── running and printing ─────────────────────────────────────────────────────────────────────────────────────


def _dist_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _workspace_source(root_given: bool) -> str:
    from taxfill_core.workspace import WORKSPACE_ROOT_ENV

    if root_given:
        return "--root"
    if os.environ.get(WORKSPACE_ROOT_ENV):
        return WORKSPACE_ROOT_ENV
    if Path("taxfill-workspace").is_dir():
        return "./taxfill-workspace in this folder"
    return "the default"


def _cache_source(cache: Path, checkout: Path | None) -> str:
    from taxfill_core.fetch import CACHE_DIR_ENV

    if os.environ.get(CACHE_DIR_ENV):
        return CACHE_DIR_ENV
    if checkout is not None and cache == checkout / ".cache" / "blanks":
        return "the checkout's .cache/blanks"
    return "the workspace's .cache/blanks"


def _federal_blanks(root: Path, year: int) -> list[tuple[str, str, str]]:
    from taxfill_core.schemas.formpack import load_pack

    out = []
    for path in sorted((root / "formpacks" / "federal" / str(year)).glob("*/pack.yaml")):
        try:
            pack = load_pack(path)
        except Exception:  # a broken pack is the data check's business
            continue
        out.append((path.parent.name, pack.source_url, pack.pdf_sha256))
    return out


def run_doctor(cli_root: str | None, *, root_given: bool = False, clients: bool = False,
               which: Callable[[str], str | None] | None = None, run: Callable[..., Any] | None = None
               ) -> DoctorReport:
    """Every check against the running install. ``cli_root`` is the CLI's --root (``root_given``: it was typed);
    ``which`` / ``run`` default to shutil.which / subprocess.run (looked up at call time, so tests can stub them)."""
    which, run = which or shutil.which, run or subprocess.run
    import taxfill_core
    import taxfill_mcp
    from taxfill_core.datadir import data_root
    from taxfill_core.fetch import default_cache_dir
    from taxfill_core.workspace import default_workspace_root

    report = DoctorReport()
    report.checks.append(check_python(sys.version_info, sys.executable))

    dists = {name: _dist_version(name) for name in REQUIRED_DISTS}
    try:
        requires = metadata.requires("taxfill-mcp")
    except metadata.PackageNotFoundError:
        requires = None
    try:
        from mcp.server.fastmcp import FastMCP  # noqa: F401
        fastmcp_error = None
    except Exception as exc:  # ImportError, or a 2.x stub that raises
        fastmcp_error = f"{type(exc).__name__}: {exc}"
    report.checks += check_packages(dists, taxfill_core.__version__, taxfill_mcp.__version__, requires,
                                    fastmcp_error)

    mode, checkout = install_mode(Path(taxfill_mcp.__file__), sys.prefix)
    data = data_root()
    data_source = (DATA_DIR_ENV if os.environ.get(DATA_DIR_ENV)
                   else "source checkout" if checkout is not None and data == checkout
                   else "installed package")
    data_check, year = check_data(data, data_source)
    report.checks.append(data_check)
    report.checks.append(check_server())

    root = user_path(cli_root) if (root_given and cli_root) else default_workspace_root()
    report.checks.append(check_workspace(root, _workspace_source(root_given)))

    cache = default_cache_dir()
    report.checks.append(check_blank_cache(cache, _cache_source(cache, checkout), year,
                                           _federal_blanks(data, year) if year else None))
    report.checks.append(check_uv(which, run, needed=mode in ("checkout", "uvx")))
    report.checks.append(check_network())
    report.checks.append(Check("install", "info", {
        "checkout": f"source checkout at {_show(checkout) if checkout else '?'}: the MCP client starts "
                    f"the server with `uv run --project <checkout> taxfill-mcp`",
        "uvx": "uvx (the client starts the server with `uvx taxfill-mcp`)",
        "venv": f"installed in {_show(sys.prefix)}",
    }[mode]))

    report.command = shell_line(cli_words(mode, checkout, which=which))
    report.connect = {"install_mode": mode}
    if clients:
        report.connect.update(client_snippets(
            launch_command(mode, checkout, uv=which("uv"), uvx=which("uvx"), executable=sys.executable),
            checkout=checkout))
    else:
        report.connect["next"] = f"{report.command} doctor --clients prints the MCP config for your client"
    return report


def _result_line(report: DoctorReport) -> str:
    s = report.summary()
    if report.ok:
        return f"Result: ready ({s['fail']} problems, {s['warn']} warning{'s' if s['warn'] != 1 else ''})"
    return f"Result: {s['fail']} problem{'s' if s['fail'] != 1 else ''} — fix the [FAIL] lines above, then run " \
           f"`taxfill doctor` again"


def _clients_text(c: dict[str, Any]) -> list[str]:
    def block(obj: Any) -> list[str]:
        return ["    " + line for line in json.dumps(obj, indent=2, ensure_ascii=False).splitlines()]

    lines = ["", "MCP client configuration", CLIENTS_WARNING, "", f"Server command: {shlex.join(c['launch'])}", "",
             "Claude Code (every project):", f"    {c['claude_code']}", "",
             "Claude Desktop / Cowork — merge into claude_desktop_config.json (Settings > Developer > Edit Config), "
             "then restart the app:", *block(c["claude_desktop"]), "",
             "Codex CLI — add to ~/.codex/config.toml (or a trusted project's .codex/config.toml):",
             *["    " + line for line in c["codex_toml"].splitlines()], "",
             "VS Code / GitHub Copilot — ~/.copilot/mcp-config.json (every workspace) or a workspace-root .mcp.json:",
             *block(c["vscode_copilot"]),
             "  only for an existing .vscode/mcp.json: the older \"servers\" format of VS Code's Local harness "
             "(deprecated; to be removed in February 2027):",
             *block(c["vscode_mcp_json"]), "",
             "Workflow instructions (the agent's rules; install them too):",
             f"    Claude: {c['skills']['claude']}  (copy to ~/.claude/skills/taxfill/SKILL.md)",
             f"    Codex:  {c['skills']['codex']}  (copy to ~/.codex/AGENTS.md or the folder you run Codex from)",
             f"    Copilot: {c['skills']['copilot']}  (copy to .github/copilot-instructions.md)"]
    return lines


def render_text(report: DoctorReport) -> str:
    lines = [HEADER, ""]
    for c in report.checks:
        tag = "[FAIL]" if c.status == "fail" else f"[{c.status}]"
        lines.append(f"{tag} {c.id}: {c.message}")
        if c.fix:
            lines.append(f"    fix: {c.fix}")
    if "launch" in report.connect:
        lines += _clients_text(report.connect)
    else:
        lines += ["", f"Next: `{report.command} doctor --clients` prints the MCP config for your client (Claude "
                      f"Code, Claude Desktop, Codex CLI, VS Code); `{report.command} demo` runs a synthetic example "
                      f"offline."]
    lines += ["", _result_line(report)]  # the footer: the last line, under the snippets too
    return "\n".join(lines)


def to_json(report: DoctorReport) -> dict[str, Any]:
    return {"doctor": 1, "ok": report.ok, "summary": report.summary(),
            "checks": [asdict(c) for c in report.checks], "connect": report.connect}
