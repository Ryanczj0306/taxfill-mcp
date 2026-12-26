#!/usr/bin/env python
"""Offline release pre-flight: every check a maintainer can run before the tag push, in one pass (JO2).

It never publishes, uploads, tags, pushes or opens anything on GitHub, and it never goes online: the only commands
it runs are ``git ls-files`` / ``git status`` (read-only) and ``uv build --offline`` into a temporary directory
outside the checkout. The irreversible steps stay the user's (docs/dev/PUBLISHING.md step 4). What it checks:

- ``versions``: the twelve version sites (the three pyprojects and ``__version__`` attributes, the core pins of the
  server and the web app, the server's taxfill-web pin, the bundle manifest, the bundle pyproject's version and its
  taxfill-mcp pin) and uv.lock's three workspace entries agree; a
  ``.dev`` or ``+local`` version is a WARN (never uploaded). With ``--tag vX.Y.Z`` the tag must name that version.
- ``changelog``: docs/CHANGELOG.md opens with ``## [Unreleased]`` and holds the version's section. Undated is a WARN
  (the release commit dates it); with ``--tag`` it must be dated and non-empty (scripts/release_notes.py's rule).
- ``manifest``: packages/mcp-server/bundle/manifest.json against an offline emulation of the MCPB 0.4 schema that
  ``@anthropic-ai/mcpb`` 2.1.2 ships (dist/mcpb-manifest-v0.4.schema.json: the required and allowed keys at each
  level, ``server.type``, the platform names, URI fields); the entry point exists; the tool names equal the running
  server's and the set test_server_e2e.py pins; the calc entry equals scripts/sync_bundle_manifest.py's; no
  description ends mid-sentence (a dangling ``+``, ``,`` or ``:``); ``runtimes.python`` equals the bundle pyproject.
- ``bundle-files``: the files ``mcpb pack`` would put in taxfill.mcpb (its built-in exclude list plus
  .mcpbignore, emulated) are exactly manifest.json, pyproject.toml and src/server.py, as CI requires.
- ``tracked-files``: no workspace path, no secret-shaped file name, binaries only the synthetic allowlist, and every
  SSN/ITIN-shaped value in tracked text (dashed anywhere; undashed or space-separated after an identifier key such
  as ``ssn``, ``tax_id`` or ``identifying_number``) is in the synthetic 999-88-xxxx range or on the explicit list
  of placeholders in ``SSN_PLACEHOLDERS``. A leading 9 alone is not enough: ITINs are issued in the 9xx area.
- ``clean-tree``: WARN when the working tree has uncommitted changes (the build reads the working tree).
- ``build`` + ``dists``: the three packages built offline from a copy of the tracked files and of the web app's built
  page, which git ignores: without the page the build FAILs, and one older than its sources is a ``web-page`` WARN.
  SKIP when uv is missing or the build backend is not in uv's cache; ``--dist DIR`` checks dists built elsewhere;
  ``--no-build`` skips both. Checked:
  one wheel and one sdist per package, the core wheel's ``_data`` equal to the checkout's knowledge/ and formpacks/
  byte for byte, no PDF in a wheel, the server and web wheels' files equal to the tracked package source (the web
  wheel's also hold the built page, every file it names and their licenses, and no frontend source), both console scripts, the
  METADATA pins (taxfill-core==version, the web extra, mcp below 2), License-Expression MIT, Requires-Python, the
  root LICENSE in each wheel's dist-info and each sdist, no repo-only ``bundle/`` or ``frontend/`` and no PDF beyond
  the synthetic test fixtures in an sdist.

Every line reads ``PASS|WARN|FAIL|SKIP <check> — detail``, then ``release-ready: yes|no``. Exit 0 when nothing
FAILs (with ``--strict``, nothing WARNs either), 1 on a FAIL, 2 on a usage error or a path that is not a checkout.

    uv run python scripts/release_check.py                 # everything, building the dists offline
    uv run python scripts/release_check.py --no-build      # skip the build (the dist checks SKIP)
    uv run python scripts/release_check.py --dist dist/    # check dists built elsewhere
    uv run python scripts/release_check.py --tag v0.1.0    # release day: the tag and a dated CHANGELOG section
    uv run python scripts/release_check.py --json          # machine-readable

It complements, and does not replace, CI's packaging job and release.yml's build job: the installed-wheel smoke
(scripts/release_smoke.py in a clean venv), ``twine check`` and ``mcpb validate`` / ``mcpb pack`` need a download and
run there.
"""
from __future__ import annotations

import argparse
import ast
import asyncio
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
PACKAGES = (("taxfill-core", "taxfill_core", "packages/core"), ("taxfill-mcp", "taxfill_mcp", "packages/mcp-server"),
            ("taxfill-web", "taxfill_web", "packages/web"))
PAGE_NOTICES = "notices-page.txt"  # taxfill_web.notices reads it
WEB_STATIC = Path("packages") / "web" / "src" / "taxfill_web" / "static"  # git-ignored; `npm run build` writes it
WEB_FRONTEND = "packages/web/frontend/"
BUILD_PAGE = "run `npm ci && npm run build` in packages/web/frontend"
BUNDLE = Path("packages") / "mcp-server" / "bundle"
E2E_TEST = Path("packages") / "mcp-server" / "tests" / "test_server_e2e.py"

# @anthropic-ai/mcpb 2.1.2, dist/mcpb-manifest-v0.4.schema.json (read 2026-12-19 from the npm package; the same CLI
# version ci.yml and release.yml pin): the keys each level allows, and the ones it requires.
MANIFEST_KEYS = {
    "$schema", "dxt_version", "manifest_version", "name", "display_name", "version", "description",
    "long_description", "author", "repository", "homepage", "documentation", "support", "icon", "icons",
    "screenshots", "localization", "server", "tools", "tools_generated", "prompts", "prompts_generated", "keywords",
    "license", "privacy_policies", "compatibility", "user_config", "_meta",
}
MANIFEST_REQUIRED = {"name", "version", "description", "author", "server"}
AUTHOR_KEYS, AUTHOR_REQUIRED = {"name", "email", "url"}, {"name"}
SERVER_KEYS = SERVER_REQUIRED = {"type", "entry_point", "mcp_config"}
SERVER_TYPES = {"python", "node", "binary", "uv"}
MCP_CONFIG_KEYS, MCP_CONFIG_REQUIRED = {"command", "args", "env", "platform_overrides"}, {"command"}
TOOL_KEYS, TOOL_REQUIRED = {"name", "description"}, {"name"}
COMPATIBILITY_KEYS = {"claude_desktop", "platforms", "runtimes"}
PLATFORMS = {"darwin", "win32", "linux"}
RUNTIME_KEYS = {"python", "node"}
URI_FIELDS = ("homepage", "documentation", "support")
# @anthropic-ai/mcpb 2.1.2, dist/node/files.js EXCLUDE_PATTERNS: what `mcpb pack` always leaves out
MCPB_EXCLUDES = (
    ".DS_Store", "Thumbs.db", ".gitignore", ".git", ".mcpbignore", "*.log", ".env*", ".npm", ".npmrc", ".yarnrc",
    ".yarn", ".eslintrc", ".editorconfig", ".prettierrc", ".prettierignore", ".eslintignore", ".nycrc", ".babelrc",
    ".pnp.*", "node_modules/.cache", "node_modules/.bin", "*.map", ".env.local", ".env.*.local", "npm-debug.log*",
    "yarn-debug.log*", "yarn-error.log*", "package-lock.json", "yarn.lock", "*.mcpb", "*.d.ts", "*.tsbuildinfo",
    "tsconfig.json",
)
BUNDLE_FILES = {"manifest.json", "pyproject.toml", "src/server.py"}  # ci.yml's packed-list check
DANGLING = ("+", ",", ":", "—", "(")

# Tracked binaries: synthetic only (CONTRIBUTING's PII rule; official blanks are never committed).
BINARY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".heic", ".tif", ".tiff", ".bmp", ".webp", ".zip"}
BINARY_ALLOWLIST = {
    "docs/samples/w2_2025_synthetic.pdf", "docs/samples/w2_2025_synthetic.png",
    "desktop/shell/icons/icon.png",  # drawn from icon.svg beside it
    "packages/core/tests/fixtures/pack_path_golden/demo_acroform.pdf",
    "packages/core/tests/fixtures/pack_path_golden/demo_print.pdf",
}
SDIST_PDF_ALLOWLIST = {"tests/fixtures/pack_path_golden/demo_acroform.pdf",
                       "tests/fixtures/pack_path_golden/demo_print.pdf"}
SECRET_NAME = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|credentials(?:\.[a-z]+)?|\.netrc|\.pypirc)$"
    r"|\.(?:pem|key|p12|pfx|keystore|jks)$",
    re.IGNORECASE,
)
SSN_SHAPE = re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])")
# The same number written undashed or with spaces ("123456789", "123 45 6789": taxfill_core.redact masks all three
# shapes) right after an identifier key (`"ssn": "..."`, `spouse_ssn=`, `tax_id: ...`, `identifying_number`,
# `recipient_tin`, `itin`). Only next to a key: a bare nine-digit run is a dollar amount or a reference as often.
KEYED_TIN = re.compile(
    r"(?i)(?<![a-z0-9])(?:ssn|tax_?id|itin|identifying_number|tin)(?![a-z0-9_])[\"']?\s*[:=]?\s*[^\d\n]{0,12}?"
    r"(?<![\d-])(\d{3}) ?(\d{2}) ?(\d{4})(?![\d-])")
# Synthetic identifiers a tracked file may carry. An explicit list, not "anything starting with 9": ITINs are issued
# in the 9xx area, so a 9xx number is not synthetic by its first digit (ONB-2). 999-88-xxxx is the project's
# synthetic range (CONTRIBUTING's PII rule); everything else is a value that already appears in a test on purpose.
SYNTHETIC_SSN_PREFIXES = ("999-88-",)
SSN_PLACEHOLDERS = {
    "000-00-0000", "123-45-6789",  # the documented placeholders
    "123-45-6780",  # 123-45-6789's spouse twin in the state overlay tests (test_ct1040_overlay.py and five more)
    "111-11-1111",  # test_verify.py: a second identifying_number that must differ from 000000000
    "999-00-1234", "999-00-1111",  # test_extract.py / test_intake.py / test_schedule_a_p109.py: a payee or partner TIN
    "900-70-0000",  # test_education_2026.py / test_estimate.py: the ITIN-range placeholder
    "912-34-5678",  # test_estimate.py: an ITIN-shaped filer (no SSN)
}


def _synthetic_ssn(value: str) -> bool:
    """Whether a dashed ``ddd-dd-dddd`` value is one the tracked files may carry."""
    return value.startswith(SYNTHETIC_SSN_PREFIXES) or value in SSN_PLACEHOLDERS


def ssn_shaped_values(text: str) -> set[str]:
    """Every SSN/ITIN-shaped value in ``text`` as ``ddd-dd-dddd``: each dashed one, and each undashed or
    space-separated one written after an identifier key."""
    return set(SSN_SHAPE.findall(text)) | {"-".join(m.groups()) for m in KEYED_TIN.finditer(text)}

# What `uv build --offline` prints when a build dependency is not in uv's cache (no network allowed).
OFFLINE_MISS = re.compile(r"network (?:connectivity )?(?:is|was) disabled|offline|not found in the cache", re.I)

Runner = Callable[..., subprocess.CompletedProcess]


@dataclass
class Result:
    status: str  # PASS | WARN | FAIL | SKIP
    check: str
    detail: str


def _display(path: Path | str) -> str:
    """A path for printed output: the home folder as ``~`` (the output is meant to be pasteable in an issue)."""
    text, home = str(path), str(Path.home()).rstrip(os.sep)
    if home and (text == home or text.startswith(home + os.sep)):
        return "~" + text[len(home):]
    return text


def _sibling(name: str):
    """A sibling script as a module (release_notes, release_smoke, sync_bundle_manifest), loaded from this
    directory without putting scripts/ on sys.path; reused if a test already loaded the same file."""
    path = SCRIPTS / f"{name}.py"
    mod = sys.modules.get(name)
    if mod is not None and Path(getattr(mod, "__file__", "") or "").resolve() == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ── versions and the CHANGELOG ───────────────────────────────────────────────


def _version_attr(path: Path) -> str | None:
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "__version__" for t in node.targets):
            return ast.literal_eval(node.value)
    return None


def version_sites(repo: Path) -> dict[str, str]:
    """All twelve version sites plus uv.lock's three workspace entries, as {label: version}."""
    sites = dict(_sibling("release_notes").version_sites(repo))  # the nine release_notes.py checks
    for dist, module, root in PACKAGES:
        init = repo / root / "src" / module / "__init__.py"
        sites[f"{module}.__version__"] = _version_attr(init) or "(none)"
    lock = repo / "uv.lock"
    if lock.is_file():
        entries = {p.get("name"): p.get("version") for p in tomllib.loads(lock.read_text(encoding="utf-8"))
                   .get("package", [])}
        for dist, _module, _root in PACKAGES:
            sites[f"uv.lock {dist}"] = entries.get(dist) or "(none)"
    else:
        sites["uv.lock"] = "(missing)"
    return sites


def check_versions(sites: dict[str, str], tag: str | None = None) -> list[Result]:
    values = set(sites.values())
    if len(values) != 1:
        lines = "; ".join(f"{k}: {v}" for k, v in sites.items())
        return [Result("FAIL", "versions", f"the version sites disagree (bump them together, then `uv lock`; "
                                           f"docs/dev/PUBLISHING.md step 1): {lines}")]
    version = values.pop()
    out = []
    public = _sibling("release_notes").PUBLIC_VERSION
    if public.match(version):
        out.append(Result("PASS", "versions", f"{len(sites)} sites agree on {version} (uv.lock included)"))
    else:
        out.append(Result("WARN", "versions", f"{len(sites)} sites agree on {version}, which is not a public "
                                              f"release version (a .dev or +local build is never uploaded)"))
    if tag is not None:
        if tag == f"v{version}" and public.match(version):
            out.append(Result("PASS", "release-tag", f"{tag} names the version every site carries"))
        else:
            out.append(Result("FAIL", "release-tag", f"{tag!r} does not release this tree: the sites carry {version!r}"
                                                     f" (expected 'v{version}', a public version)"))
    return out


def check_changelog(text: str, version: str, tag: str | None = None) -> Result:
    notes = _sibling("release_notes")
    headings = list(notes.HEADING.finditer(text))
    if not headings or headings[0].group("version") != "Unreleased":
        return Result("FAIL", "changelog", "docs/CHANGELOG.md must open with '## [Unreleased]'")
    found = [m for m in headings if m.group("version") == version]
    if len(found) != 1:
        return Result("FAIL", "changelog", f"docs/CHANGELOG.md needs exactly one '## [{version}] ...' section, "
                                           f"found {len(found)}")
    try:
        date, body = notes.section_notes(text, version)
    except notes.ReleaseError as exc:
        if tag is not None:
            return Result("FAIL", "changelog", str(exc))
        return Result("WARN", "changelog", f"the {version} section is not dated yet; the release commit sets "
                                           f"'## [{version}] - YYYY-MM-DD' (docs/dev/PUBLISHING.md step 1)")
    return Result("PASS", "changelog", f"the {version} section is dated {date} ({len(body.splitlines())} lines)")


# ── the .mcpb bundle ─────────────────────────────────────────────────────────


def _keys(where: str, value: object, allowed: set[str], required: set[str]) -> list[str]:
    if not isinstance(value, dict):
        return [f"{where} must be an object"]
    out = []
    if missing := sorted(required - set(value)):
        out.append(f"{where} lacks required {missing}")
    if extra := sorted(set(value) - allowed):
        out.append(f"{where} has keys the 0.4 schema refuses: {extra}")
    return out


def _uri(text: object) -> bool:
    return isinstance(text, str) and re.match(r"^[a-z][a-z0-9+.-]*://[^\s/]+", text) is not None


def check_manifest(manifest: dict, bundle_dir: Path, *, runtime_tools: set[str] | None, pinned: set[str],
                   ops: list[str], requires_python: str | None) -> list[str]:
    """Problems with the bundle manifest (empty = fine). ``runtime_tools`` None = not observed (the caller says so)."""
    out = _keys("manifest", manifest, MANIFEST_KEYS, MANIFEST_REQUIRED)
    if not isinstance(manifest, dict):
        return out
    if manifest.get("manifest_version") != "0.4":
        out.append(f"manifest_version is {manifest.get('manifest_version')!r}; the uv runtime needs '0.4'")
    for key in ("name", "version", "description"):
        if not isinstance(manifest.get(key), str) or not manifest.get(key, "").strip():
            out.append(f"{key} must be a non-empty string")
    out += _keys("author", manifest.get("author", {}), AUTHOR_KEYS, AUTHOR_REQUIRED)
    for key in URI_FIELDS:
        if key in manifest and not _uri(manifest[key]):
            out.append(f"{key} must be a URI, got {manifest[key]!r}")
    server = manifest.get("server", {})
    out += _keys("server", server, SERVER_KEYS, SERVER_REQUIRED)
    if isinstance(server, dict):
        if server.get("type") not in SERVER_TYPES:
            out.append(f"server.type {server.get('type')!r} is not one of {sorted(SERVER_TYPES)}")
        entry = server.get("entry_point")
        if not isinstance(entry, str) or not (bundle_dir / entry).is_file():
            out.append(f"server.entry_point {entry!r} is not a file in the bundle")
        config = server.get("mcp_config", {})
        out += _keys("server.mcp_config", config, MCP_CONFIG_KEYS, MCP_CONFIG_REQUIRED)
        if isinstance(config, dict):
            if not isinstance(config.get("command"), str):
                out.append("server.mcp_config.command must be a string")
            args = config.get("args", [])
            if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                out.append("server.mcp_config.args must be a list of strings")
            env = config.get("env", {})
            if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
                out.append("server.mcp_config.env must map names to strings")
    tools = manifest.get("tools", [])
    names: list[str] = []
    if not isinstance(tools, list):
        out.append("tools must be a list")
        tools = []
    for i, tool in enumerate(tools):
        out += _keys(f"tools[{i}]", tool, TOOL_KEYS, TOOL_REQUIRED)
        if isinstance(tool, dict):
            names.append(tool.get("name"))
            desc = tool.get("description", "")
            if not isinstance(desc, str):
                out.append(f"tools[{i}] ({tool.get('name')}) description must be a string")
            elif desc.rstrip().endswith(DANGLING):
                out.append(f"the {tool.get('name')} description ends mid-sentence: ...{desc.rstrip()[-40:]!r}")
    for key in ("description", "long_description"):
        text = manifest.get(key)
        if isinstance(text, str) and text.rstrip().endswith(DANGLING):
            out.append(f"{key} ends mid-sentence: ...{text.rstrip()[-40:]!r}")
    if len(names) != len(set(names)):
        out.append(f"duplicate tool names: {sorted({n for n in names if names.count(n) > 1})}")
    listed = set(names)
    if listed != pinned:
        out.append(f"manifest tools != the set test_server_e2e.py pins: missing {sorted(pinned - listed)}, "
                   f"extra {sorted(listed - pinned)}")
    if runtime_tools is not None and listed != runtime_tools:
        out.append(f"manifest tools != the running server's: missing {sorted(runtime_tools - listed)}, "
                   f"extra {sorted(listed - runtime_tools)}")
    calc = next((t.get("description") for t in tools if isinstance(t, dict) and t.get("name") == "calc"), None)
    want = _sibling("sync_bundle_manifest").calc_description(ops)
    if calc != want:
        out.append("the calc entry is stale: run `uv run python scripts/sync_bundle_manifest.py --write`")
    compat = manifest.get("compatibility", {})
    out += _keys("compatibility", compat, COMPATIBILITY_KEYS, set())
    if isinstance(compat, dict):
        if bad := sorted(set(compat.get("platforms", [])) - PLATFORMS):
            out.append(f"compatibility.platforms has unknown names {bad}")
        runtimes = compat.get("runtimes", {})
        out += _keys("compatibility.runtimes", runtimes, RUNTIME_KEYS, set())
        if requires_python is not None and isinstance(runtimes, dict) and runtimes.get("python") != requires_python:
            out.append(f"compatibility.runtimes.python {runtimes.get('python')!r} != the bundle pyproject's "
                       f"requires-python {requires_python!r}")
    return out


def _ignored(rel: str, is_dir: bool, patterns: list[str]) -> bool:
    """One path against gitignore-style patterns, the subset `mcpb pack` (the npm `ignore` package) needs here:
    a bare name or glob matches any path component; a trailing '/' matches directories only; an inner '/' anchors
    the pattern to the bundle root."""
    parts = rel.split("/")
    for raw in patterns:
        dir_only = raw.endswith("/")
        pattern = raw.rstrip("/").lstrip("/")
        if "/" in pattern:
            if fnmatch.fnmatchcase(rel, pattern) or rel.startswith(pattern + "/"):
                return True
            continue
        candidates = parts if not dir_only else (parts if is_dir else parts[:-1])
        if any(fnmatch.fnmatchcase(part, pattern) for part in candidates):
            return True
    return False


def packed_files(bundle_dir: Path) -> set[str]:
    """What `mcpb pack` would put in the bundle: every file under it less MCPB_EXCLUDES and .mcpbignore."""
    ignore = bundle_dir / ".mcpbignore"
    patterns = list(MCPB_EXCLUDES)
    if ignore.is_file():
        patterns += [ln.strip() for ln in ignore.read_text(encoding="utf-8").splitlines()
                     if ln.strip() and not ln.strip().startswith("#")]
    out = set()
    for path in sorted(bundle_dir.rglob("*")):
        rel = path.relative_to(bundle_dir).as_posix()
        if path.is_file() and not _ignored(rel, False, patterns):
            out.add(rel)
    return out


def check_bundle_files(packed: set[str]) -> Result:
    if packed == BUNDLE_FILES:
        return Result("PASS", "bundle-files", f"mcpb pack would ship exactly {sorted(packed)}")
    return Result("FAIL", "bundle-files", f"mcpb pack would ship {sorted(packed)}, CI wants {sorted(BUNDLE_FILES)}: "
                                          f"extra {sorted(packed - BUNDLE_FILES)}, missing {sorted(BUNDLE_FILES - packed)}"
                                          " (add the extras to packages/mcp-server/bundle/.mcpbignore)")


# ── tracked files ────────────────────────────────────────────────────────────


def check_tracked_files(paths: list[str], read: Callable[[str], bytes]) -> list[str]:
    out = []
    for rel in paths:
        parts = rel.split("/")
        if "taxfill-workspace" in parts:
            out.append(f"{rel}: a taxfill workspace path is tracked (it holds a person's documents)")
        if SECRET_NAME.search(rel):
            out.append(f"{rel}: a secret-shaped file name is tracked")
        if Path(rel).suffix.lower() in BINARY_SUFFIXES and rel not in BINARY_ALLOWLIST:
            out.append(f"{rel}: a binary outside the synthetic allowlist (official blanks are never committed; "
                       f"a scan of a real document never is)")
    for rel in paths:
        if Path(rel).suffix.lower() in BINARY_SUFFIXES:
            continue
        try:
            data = read(rel)
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        bad = sorted(m for m in ssn_shaped_values(text) if not _synthetic_ssn(m))
        if bad:
            masked = ", ".join(f"{m[:3]}-xx-{m[-2:]}" for m in bad[:5])  # never echo a whole number
            out.append(f"{rel}: SSN-shaped value(s) outside the synthetic ranges ({masked}); use 999-88-xxxx")
    return out


# ── dists ────────────────────────────────────────────────────────────────────


def _metadata(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in text.split("\n\n", 1)[0].splitlines():
        if ": " in line and not line.startswith(" "):
            key, value = line.split(": ", 1)
            out.setdefault(key, []).append(value.strip())
    return out


def check_page(where: str, names: set[str], read: Callable[[str], bytes], static: str) -> list[str]:
    """Problems with the built page under ``static`` in an archive: index.html, every file it names, and the licenses of
    the npm packages in them."""
    index = f"{static}index.html"
    if index not in names:
        return [f"{where} has no built page ({index}): {BUILD_PAGE}, then build again"]
    named = re.findall(r'(?:src|href)="/([^"]+)"', read(index).decode("utf-8", "replace"))
    out = [f"{where}'s page names {name}, which is not in it" for name in named if static + name not in names]
    out += [f"{where}'s page names no {kind} file: it is not a build" for kind in (".js", ".css")
            if not any(name.endswith(kind) for name in named)]
    listed = read(static + PAGE_NOTICES).decode("utf-8", "replace") if static + PAGE_NOTICES in names else ""
    missing = [name for name in ("react-dom", "tailwindcss") if f"## {name} - " not in listed]
    if missing:
        out.append(f"{where} lacks the licenses of the packages in its page ({static}{PAGE_NOTICES}: no {missing})")
    return out


def check_dists(dist_dir: Path, *, version: str, data: dict[str, str], mcp_sources: set[str], web_sources: set[str],
                license_bytes: bytes) -> list[str]:
    """Problems with the wheels and sdists in ``dist_dir`` (empty = fine). ``data`` is release_smoke.data_digests of
    the checkout; ``mcp_sources`` and ``web_sources`` the tracked files under packages/mcp-server/src
    (``taxfill_mcp/...``) and packages/web/src (``taxfill_web/...``)."""
    out = []
    for dist, module, _root in PACKAGES:
        wheels = sorted(dist_dir.glob(f"{module}-*.whl"))
        sdists = sorted(dist_dir.glob(f"{module}-*.tar.gz"))
        if len(wheels) != 1 or len(sdists) != 1:
            out.append(f"expected one {module} wheel and one sdist in {_display(dist_dir)}, found "
                       f"{[p.name for p in wheels + sdists]}")
            continue
        wheel, sdist = wheels[0], sdists[0]
        if not wheel.name.startswith(f"{module}-{version}-"):
            out.append(f"{wheel.name} is not version {version}")
        with zipfile.ZipFile(wheel) as z:
            names = z.namelist()
            info = f"{module}-{version}.dist-info"
            if pdfs := [n for n in names if n.lower().endswith(".pdf")]:
                out.append(f"{wheel.name} carries PDF(s) {pdfs[:5]}: blanks are fetched at runtime, never shipped")
            meta_name = f"{info}/METADATA"
            meta = _metadata(z.read(meta_name).decode("utf-8")) if meta_name in names else {}
            if not meta:
                out.append(f"{wheel.name} has no {meta_name}")
            if meta.get("Version") != [version]:
                out.append(f"{wheel.name} METADATA Version {meta.get('Version')} != {version}")
            if meta.get("License-Expression") != ["MIT"]:
                out.append(f"{wheel.name} METADATA License-Expression {meta.get('License-Expression')} != ['MIT']")
            if meta.get("Requires-Python") != [">=3.11"]:
                out.append(f"{wheel.name} METADATA Requires-Python {meta.get('Requires-Python')} != ['>=3.11']")
            if meta.get("Description-Content-Type") != ["text/markdown"]:
                out.append(f"{wheel.name} METADATA Description-Content-Type is not text/markdown")
            lic = [n for n in names if n.startswith(f"{info}/licenses/") and Path(n).name.startswith("LICEN")]
            if not lic:
                out.append(f"{wheel.name} carries no LICENSE in {info}/licenses/ (copy the root LICENSE into "
                           f"{_root}/; hatchling picks up LICEN[CS]E* from the package root)")
            elif any(z.read(n) != license_bytes for n in lic):
                out.append(f"{wheel.name}'s LICENSE differs from the root LICENSE")
            if module == "taxfill_core":
                prefix = "taxfill_core/_data/"
                staged = {n[len(prefix):]: hashlib.sha256(z.read(n)).hexdigest()
                          for n in names if n.startswith(prefix) and not n.endswith("/")}
                out += [f"{wheel.name}: {p}" for p in _sibling("release_smoke").check_data_files(data, staged)]
            else:
                files = {n for n in names if not n.startswith(info) and not n.endswith("/")}
                sources = mcp_sources if module == "taxfill_mcp" else web_sources
                if module == "taxfill_web":
                    static = "taxfill_web/static/"
                    out += check_page(wheel.name, files, z.read, static)
                    files = {n for n in files if not n.startswith(static)}
                if files != sources:
                    out.append(f"{wheel.name} files != the tracked package source: extra {sorted(files - sources)}"
                               f", missing {sorted(sources - files)}")
                requires = meta.get("Requires-Dist", [])
                if f"taxfill-core=={version}" not in requires:
                    out.append(f"{wheel.name} does not pin taxfill-core=={version}: {requires}")
            if module == "taxfill_mcp":
                web_req = [r.replace("'", '"').replace(" ", "") for r in requires if re.match(r"taxfill-web\b", r)]
                if web_req != [f'taxfill-web=={version};extra=="web"']:
                    out.append(f"{wheel.name} must require taxfill-web=={version} for the web extra only, "
                               f"found {web_req}")
                mcp_req = [r for r in requires if re.match(r"mcp\b", r)]
                if len(mcp_req) != 1 or "<2" not in mcp_req[0].replace(" ", ""):
                    out.append(f"{wheel.name} must cap mcp below 2 (FastMCP is a 1.x module), found {mcp_req}")
                ep_name = f"{info}/entry_points.txt"
                eps = z.read(ep_name).decode("utf-8") if ep_name in names else ""
                for script, target in (("taxfill", "taxfill_mcp.cli:main"), ("taxfill-mcp", "taxfill_mcp.server:main")):
                    if not re.search(rf"^{re.escape(script)}\s*=\s*{re.escape(target)}\s*$", eps, re.M):
                        out.append(f"{wheel.name} lacks the console script {script} = {target}")
        with tarfile.open(sdist, "r:gz") as tar:
            members = {m.name.split("/", 1)[1]: m for m in tar.getmembers() if "/" in m.name and m.isfile()}
            if "LICENSE" not in members:
                out.append(f"{sdist.name} carries no LICENSE")
            elif tar.extractfile(members["LICENSE"]).read() != license_bytes:
                out.append(f"{sdist.name}'s LICENSE differs from the root LICENSE")
            if module == "taxfill_web":
                out += check_page(sdist.name, set(members), lambda n: tar.extractfile(members[n]).read(),
                                  "src/taxfill_web/static/")
            pdfs = sorted(p for p in members if p.lower().endswith(".pdf") and p not in SDIST_PDF_ALLOWLIST)
            if pdfs:
                out.append(f"{sdist.name} carries PDF(s) beyond the synthetic test fixtures: {pdfs[:5]}")
    out += _sibling("release_smoke").check_sdists(_sibling("release_smoke").sdist_members(dist_dir))
    return out


def _run(argv: list[str], cwd: Path, *, run: Runner = subprocess.run, env: dict | None = None,
         timeout: int = 600) -> subprocess.CompletedProcess:
    """The one place a command runs. Only `git ls-files`, `git status` and `uv build --offline` / `uv --version` come
    through here (test_release_check.py holds the module to that)."""
    return run(argv, cwd=str(cwd), capture_output=True, text=True, env=env, timeout=timeout)


def tracked_files(repo: Path, run: Runner = subprocess.run) -> list[str] | None:
    proc = _run(["git", "ls-files", "-z"], repo, run=run)
    if proc.returncode != 0:
        return None
    return [p for p in proc.stdout.split("\0") if p]


def build_dists(repo: Path, out_dir: Path, files: list[str], *, run: Runner = subprocess.run,
                which: Callable[[str], str | None] = shutil.which) -> Result:
    """Build the packages with `uv build --offline` from a copy of the tracked files (the core build hook writes
    into its source tree, so never in the checkout) and of the web app's built page, which git ignores: without it
    taxfill-web's own build hook stops the build. SKIP when uv is missing or a build dependency is not cached."""
    uv = which("uv")
    if not uv:
        return Result("SKIP", "build", "uv is not on PATH (https://docs.astral.sh/uv/getting-started/installation/)"
                                       "; pass --dist DIR to check dists built elsewhere")
    version = _run(["uv", "--version"], repo, run=run, timeout=30)
    with tempfile.TemporaryDirectory(prefix="taxfill-release-check-") as tmp:
        src = Path(tmp) / "src"
        for rel in files:
            source = repo / rel
            if source.is_file():
                dest = src / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        if (repo / WEB_STATIC).is_dir():
            shutil.copytree(repo / WEB_STATIC, src / WEB_STATIC, dirs_exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "TAXFILL_DATA_DIR")}
        for dist, _module, _root in PACKAGES:
            proc = _run(["uv", "build", "--offline", "--package", dist, "--out-dir", str(out_dir),
                         "--python", sys.executable], src, run=run, env=env)
            if proc.returncode != 0:
                tail = " ".join((proc.stderr or proc.stdout or "").split())[-400:]
                if OFFLINE_MISS.search(proc.stderr or "") or OFFLINE_MISS.search(proc.stdout or ""):
                    return Result("SKIP", "build", f"{dist}: a build dependency is not in uv's cache and this check "
                                                   f"never downloads ({tail}); build online yourself and pass --dist")
                return Result("FAIL", "build", f"uv build --offline --package {dist} failed: {tail}")
    uv_version = (version.stdout or "").strip() or "uv"
    return Result("PASS", "build", f"the {len(PACKAGES)} packages built offline from {len(files)} tracked files "
                                   f"({uv_version})")


def check_page_age(repo: Path, files: list[str]) -> list[Result]:
    """A WARN when a tracked frontend source is newer than the built page that would ship. By file time, so a fresh
    checkout can warn without cause; building again settles it."""
    index = repo / WEB_STATIC / "index.html"
    if not index.is_file():
        return []  # the build says so
    built = index.stat().st_mtime
    newer = [f for f in files if f.startswith(WEB_FRONTEND) and (repo / f).is_file()
             and (repo / f).stat().st_mtime > built]
    if newer:
        return [Result("WARN", "web-page", f"{len(newer)} frontend file(s) changed after the page was built "
                                           f"({newer[0]}, ...): {BUILD_PAGE}")]
    return [Result("PASS", "web-page", "the built page is newer than every frontend source")]


# ── the run ──────────────────────────────────────────────────────────────────


def _runtime_tools(repo: Path) -> tuple[set[str] | None, str]:
    try:
        import taxfill_mcp.server as server
    except Exception as exc:  # report, never crash the pre-flight
        return None, f"taxfill_mcp does not import ({type(exc).__name__})"
    where = Path(server.__file__).resolve()
    if not where.is_relative_to(repo.resolve()):
        return None, f"the importable taxfill_mcp is not this checkout's ({_display(where)})"
    return {t.name for t in asyncio.run(server.mcp.list_tools())}, ""


def run_checks(repo: Path, *, tag: str | None = None, build: bool = True, dist: Path | None = None,
               run: Runner = subprocess.run, which: Callable[[str], str | None] = shutil.which) -> list[Result]:
    results: list[Result] = []
    try:
        sites = version_sites(repo)
    except Exception as exc:
        results.append(Result("FAIL", "versions", f"cannot read the version sites: {type(exc).__name__}: {exc}"))
        sites = {}
    results += check_versions(sites, tag) if sites else []
    version = next(iter(sites.values()), "?") if sites else "?"
    changelog = repo / "docs" / "CHANGELOG.md"
    results.append(check_changelog(changelog.read_text(encoding="utf-8"), version, tag) if changelog.is_file()
                   else Result("FAIL", "changelog", "docs/CHANGELOG.md is missing"))

    bundle_dir = repo / BUNDLE
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    bundle_project = tomllib.loads((bundle_dir / "pyproject.toml").read_text(encoding="utf-8")).get("project", {})
    pinned, _literal = _sibling("release_smoke").pinned_tools(repo / E2E_TEST)
    ops = re.findall(r'if op == "([a-z0-9_]+)"',
                     (repo / "packages/mcp-server/src/taxfill_mcp/server.py").read_text(encoding="utf-8"))
    ops = list(dict.fromkeys(ops))
    runtime, why = _runtime_tools(repo)
    problems = check_manifest(manifest, bundle_dir, runtime_tools=runtime, pinned=pinned, ops=ops,
                              requires_python=bundle_project.get("requires-python"))
    if problems:
        results.append(Result("FAIL", "manifest", "; ".join(problems)))
    else:
        results.append(Result("PASS", "manifest", f"MCPB 0.4 keys, {len(pinned)} tools = the pinned set"
                                                  + (" = the running server" if runtime is not None else "")
                                                  + ", calc entry current, no description cut off"))
    if runtime is None:
        results.append(Result("WARN", "manifest", f"the running server's tools were not compared: {why}"))
    results.append(check_bundle_files(packed_files(bundle_dir)))

    files = tracked_files(repo, run)
    if files is None:
        results.append(Result("SKIP", "tracked-files", "git ls-files failed (not a git checkout?)"))
    else:
        bad = check_tracked_files(files, lambda rel: (repo / rel).read_bytes())
        results.append(Result("FAIL", "tracked-files", "; ".join(bad)) if bad else
                       Result("PASS", "tracked-files", f"{len(files)} files: no workspace or secret file, binaries "
                                                       f"only the synthetic allowlist, SSN-shaped strings synthetic"))
        status = _run(["git", "status", "--porcelain"], repo, run=run)
        lines = [ln for ln in (status.stdout or "").splitlines() if ln.strip()]
        untracked = sum(ln.startswith("??") for ln in lines)
        changed = len(lines) - untracked
        results.append(Result("WARN", "clean-tree", f"{changed} uncommitted change(s), {untracked} untracked file(s): "
                                                    f"the build copies the tracked files as they are on disk (untracked "
                                                    f"ones are left out); release from a clean commit") if lines else
                       Result("PASS", "clean-tree", "no uncommitted changes"))

    data = _sibling("release_smoke").data_digests(repo)
    mcp_sources = {f[len("packages/mcp-server/src/"):] for f in (files or [])
                   if f.startswith("packages/mcp-server/src/taxfill_mcp/")}
    web_sources = {f[len("packages/web/src/"):] for f in (files or []) if f.startswith("packages/web/src/taxfill_web/")}
    license_bytes = (repo / "LICENSE").read_bytes()

    def dist_results(where: Path, label: str) -> Result:
        bad = check_dists(where, version=version, data=data, mcp_sources=mcp_sources, web_sources=web_sources,
                          license_bytes=license_bytes)
        return (Result("FAIL", "dists", "; ".join(bad)) if bad else
                Result("PASS", "dists", f"{label}: one wheel + one sdist per package, data byte for byte, the web "
                                        f"page, LICENSE, metadata pins, entry points, no stray PDF"))

    if dist is not None:
        results.append(Result("SKIP", "build", f"--dist given: checking {_display(dist)}"))
        results.append(dist_results(dist, _display(dist)) if dist.is_dir() else
                       Result("FAIL", "dists", f"{_display(dist)} is not a directory"))
    elif not build:
        results.append(Result("SKIP", "build", "--no-build"))
        results.append(Result("SKIP", "dists", "--no-build (pass --dist DIR, or drop --no-build)"))
    elif files is None:
        results.append(Result("SKIP", "build", "no tracked-file list to build from"))
        results.append(Result("SKIP", "dists", "nothing built"))
    else:
        results += check_page_age(repo, files)
        with tempfile.TemporaryDirectory(prefix="taxfill-release-dist-") as out:
            built = build_dists(repo, Path(out), files, run=run, which=which)
            results.append(built)
            results.append(dist_results(Path(out), "built offline") if built.status == "PASS" else
                           Result("SKIP", "dists", "nothing built"))
    return results


def summary(results: list[Result], strict: bool) -> tuple[bool, str]:
    counts = {s: sum(r.status == s for r in results) for s in ("PASS", "WARN", "FAIL", "SKIP")}
    ready = counts["FAIL"] == 0 and not (strict and counts["WARN"])
    skipped = sorted({r.check for r in results if r.status == "SKIP"})
    if ready:
        line = "release-ready: yes" + (f" ({counts['WARN']} warning(s))" if counts["WARN"] else "")
        if skipped:
            line += f" — not checked here: {', '.join(skipped)}"
    else:
        line = f"release-ready: no ({counts['FAIL']} FAIL" + (f", {counts['WARN']} WARN under --strict" if strict
                                                               and counts["WARN"] else "") + ")"
    return ready, line


def main(argv: list[str] | None = None, *, run: Runner = subprocess.run,
         which: Callable[[str], str | None] = shutil.which) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repo", type=Path, default=REPO, help="the checkout to check (default: this one)")
    parser.add_argument("--tag", help="the tag you are about to push, e.g. v0.1.0: also requires a dated CHANGELOG")
    builds = parser.add_mutually_exclusive_group()
    builds.add_argument("--no-build", action="store_true", dest="no_build", help="skip the build and the dist checks")
    builds.add_argument("--dist", type=Path, help="check the wheels and sdists in DIR instead of building them")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument("--strict", action="store_true", help="a WARN fails too")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    if not (repo / E2E_TEST).is_file() or not (repo / BUNDLE / "manifest.json").is_file():
        parser.error(f"{_display(repo)} is not a taxfill-mcp checkout (no {E2E_TEST})")
    results = run_checks(repo, tag=args.tag, build=not args.no_build, dist=args.dist, run=run, which=which)
    ready, line = summary(results, args.strict)
    if args.json:
        print(json.dumps({"release_check": 1, "ready": ready, "summary": line,
                          "results": [asdict(r) for r in results]}, indent=2, ensure_ascii=False))
    else:
        for r in results:
            print(f"{r.status} {r.check} — {r.detail}")
        print(line)
    return 0 if ready else 1


if __name__ == "__main__":
    # never import from scripts/ by sys.path (run as a script, sys.path[0] is this directory); the siblings load
    # through _sibling, and a test that calls main() in-process keeps its own sys.path
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != SCRIPTS]
    raise SystemExit(main())
