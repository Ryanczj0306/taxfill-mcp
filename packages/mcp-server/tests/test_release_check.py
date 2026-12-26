"""Offline tests for scripts/release_check.py (JO2), the maintainer's one-pass release pre-flight.

Modelled on test_release_smoke.py: each check runs on synthetic inputs (version drift, a CHANGELOG without its
section, a manifest the MCPB 0.4 schema refuses, a bundle that would pack a stray file, a tracked secret or
non-synthetic SSN, fake wheels and sdists with and without a LICENSE), the real checkout passes with ``--no-build``,
the build path runs against a recording fake runner (never a real ``uv build``), and a static guard holds the
script to read-only commands: it must never upload, publish, push, tag, or call npx, twine or gh.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import io
import json
import re
import socket
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "release_check.py"


def _load():
    spec = importlib.util.spec_from_file_location("release_check", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


rc = _load()
MANIFEST = json.loads((REPO / rc.BUNDLE / "manifest.json").read_text(encoding="utf-8"))
PINNED = {t["name"] for t in MANIFEST["tools"]}
OPS = list(dict.fromkeys(re.findall(r'if op == "([a-z0-9_]+)"',
                                    (REPO / "packages/mcp-server/src/taxfill_mcp/server.py").read_text())))
# built at run time so this file never carries a non-synthetic SSN-shaped literal (the tracked-files check reads it)
NOT_SYNTHETIC = "-".join(("123", "45", "6781"))


# ── versions and the CHANGELOG ───────────────────────────────────────────────


def test_the_real_version_sites_are_all_fifteen_and_agree():
    sites = rc.version_sites(REPO)
    assert len(sites) == 15, sites
    assert {"taxfill_core.__version__", "taxfill_mcp.__version__", "taxfill_web.__version__", "uv.lock taxfill-core",
            "uv.lock taxfill-mcp", "uv.lock taxfill-web"} <= set(sites)
    assert len(set(sites.values())) == 1, sites


def test_check_versions_passes_warns_and_fails():
    ok = {"a": "0.1.0", "b": "0.1.0"}
    assert [r.status for r in rc.check_versions(ok)] == ["PASS"]
    [drift] = rc.check_versions({"a": "0.1.0", "uv.lock taxfill-mcp": "0.0.9"})
    assert drift.status == "FAIL" and "uv.lock taxfill-mcp: 0.0.9" in drift.detail
    [dev] = rc.check_versions({"a": "0.1.1.dev0"})
    assert dev.status == "WARN" and "never uploaded" in dev.detail
    assert [r.status for r in rc.check_versions(ok, "v0.1.0")] == ["PASS", "PASS"]
    assert rc.check_versions(ok, "v0.2.0")[1].status == "FAIL"
    assert rc.check_versions({"a": "0.1.1.dev0"}, "v0.1.1.dev0")[1].status == "FAIL"


CHANGELOG = """# Changelog

## [Unreleased]

Nothing yet.

## [0.2.0]{date}

### Added

- **A thing.** It works.

## [0.1.0] - 2026-01-02

- older
"""


def test_check_changelog():
    undated, dated = CHANGELOG.format(date=" - Unreleased"), CHANGELOG.format(date=" - 2026-12-31")
    assert rc.check_changelog(undated, "0.2.0").status == "WARN"
    assert rc.check_changelog(undated, "0.2.0", tag="v0.2.0").status == "FAIL"
    assert rc.check_changelog(dated, "0.2.0", tag="v0.2.0").status == "PASS"
    assert rc.check_changelog(dated, "0.3.0").status == "FAIL"
    first_not_unreleased = dated.replace("## [Unreleased]\n\nNothing yet.\n\n", "")
    assert "must open with" in rc.check_changelog(first_not_unreleased, "0.2.0").detail


# ── the bundle manifest ──────────────────────────────────────────────────────


def _manifest_problems(manifest: dict, bundle_dir: Path | None = None, **kw) -> list[str]:
    args = {"runtime_tools": PINNED, "pinned": PINNED, "ops": OPS, "requires_python": ">=3.11"} | kw
    return rc.check_manifest(manifest, bundle_dir or REPO / rc.BUNDLE, **args)


def test_the_real_manifest_passes_the_schema_emulation():
    assert _manifest_problems(MANIFEST) == []


@pytest.mark.parametrize(("mutate", "expected"), [
    (lambda m: m.pop("author"), "lacks required ['author']"),
    (lambda m: m.update(permissions={}), "refuses: ['permissions']"),
    (lambda m: m.update(manifest_version="0.3"), "needs '0.4'"),
    (lambda m: m["author"].update(company="x"), "author has keys"),
    (lambda m: m.update(homepage="github.com/x"), "homepage must be a URI"),
    (lambda m: m["server"].update(type="docker"), "server.type 'docker'"),
    (lambda m: m["server"].update(entry_point="src/missing.py"), "is not a file in the bundle"),
    (lambda m: m["server"]["mcp_config"].update(args=["run", 3]), "args must be a list of strings"),
    (lambda m: m["server"]["mcp_config"].update(cwd="."), "server.mcp_config has keys"),
    (lambda m: m["tools"][0].update(input_schema={}), "tools[0] has keys"),
    (lambda m: m["tools"][1].update(description="Return one pack's line +"), "ends mid-sentence"),
    (lambda m: m.update(long_description="Helps with a return,"), "long_description ends mid-sentence"),
    (lambda m: m["tools"].append(dict(m["tools"][0])), "duplicate tool names"),
    (lambda m: m["tools"].pop(), "missing ['hand_fill_worksheet']"),
    (lambda m: m["compatibility"].update(platforms=["darwin", "freebsd"]), "unknown names ['freebsd']"),
    (lambda m: m["compatibility"]["runtimes"].update(python=">=3.10"), "!= the bundle pyproject's"),
    (lambda m: next(t for t in m["tools"] if t["name"] == "calc").update(description="tax math"), "calc entry"),
])
def test_check_manifest_names_each_schema_or_sync_problem(mutate, expected):
    manifest = copy.deepcopy(MANIFEST)
    mutate(manifest)
    problems = _manifest_problems(manifest)
    assert any(expected in p for p in problems), problems


def test_check_manifest_compares_the_running_server_only_when_observed():
    assert _manifest_problems(MANIFEST, runtime_tools=None) == []
    problems = _manifest_problems(MANIFEST, runtime_tools=PINNED - {"calc"})
    assert any("running server's" in p and "extra ['calc']" in p for p in problems), problems


def test_the_verify_form_entry_was_cut_off_before_jo2():
    """The regression the dangling-description rule exists for: the manifest's verify_form entry used to stop at
    'relation math +' (half of the docstring's first sentence)."""
    manifest = copy.deepcopy(MANIFEST)
    next(t for t in manifest["tools"] if t["name"] == "verify_form")["description"] = (
        "Verify a filled form against its pack (form='unmapped': against its blank): assertions, relation math +")
    assert any("verify_form description ends mid-sentence" in p for p in _manifest_problems(manifest))


def _bundle(root: Path, extra: dict[str, str]) -> Path:
    for rel, text in {"manifest.json": "{}", "pyproject.toml": "", "src/server.py": "", ".mcpbignore":
                      "# recipe\nREADME.md\n.venv/\nuv.lock\n__pycache__/\n", **extra}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def test_packed_files_emulates_mcpb_pack(tmp_path):
    bundle = _bundle(tmp_path / "bundle", {
        "README.md": "", ".venv/bin/python": "", "uv.lock": "", "src/__pycache__/server.cpython-311.pyc": "",
        ".DS_Store": "", "debug.log": "", ".env.local": "", "old.mcpb": "",
    })
    assert rc.packed_files(bundle) == rc.BUNDLE_FILES
    assert rc.check_bundle_files(rc.packed_files(bundle)).status == "PASS"
    (bundle / "notes.txt").write_text("stray", encoding="utf-8")
    result = rc.check_bundle_files(rc.packed_files(bundle))
    assert result.status == "FAIL" and "extra ['notes.txt']" in result.detail and ".mcpbignore" in result.detail


def test_the_real_bundle_packs_exactly_the_three_files_ci_checks():
    assert rc.packed_files(REPO / rc.BUNDLE) == {"manifest.json", "pyproject.toml", "src/server.py"}


# ── tracked files ────────────────────────────────────────────────────────────


def test_check_tracked_files_flags_private_files_binaries_and_real_looking_ssns():
    texts = {
        "docs/a.md": f"Spouse {NOT_SYNTHETIC} on the form",
        "docs/b.md": "999-88-0425, 999-00-1234, 900-70-0000, 000-00-0000, 123-45-6789; phone 555-123-4567",
        "packages/x.py": "EIN 12-3456789; date 2025-04-15",
    }
    paths = [*texts, "taxfill-workspace/2025/profile.json", "config/.env", "keys/id_ed25519", "certs/server.pem",
             "docs/scan.pdf", "docs/samples/w2_2025_synthetic.pdf"]
    problems = rc.check_tracked_files(paths, lambda rel: texts.get(rel, "").encode())
    joined = "\n".join(problems)
    assert len(problems) == 6, joined
    for needle in ("taxfill-workspace/2025/profile.json: a taxfill workspace path", "config/.env: a secret-shaped",
                   "keys/id_ed25519: a secret-shaped", "certs/server.pem: a secret-shaped",
                   "docs/scan.pdf: a binary outside the synthetic allowlist", "docs/a.md: SSN-shaped"):
        assert needle in joined, needle
    assert NOT_SYNTHETIC not in joined, "the check must not echo the number it found"
    assert "123-xx-81" in joined


def _n(*groups: str, sep: str = "-") -> str:
    """A number built at run time, so this file never carries it as a literal (the tracked-files check reads it)."""
    return sep.join(groups)


def test_an_itin_shaped_number_is_not_synthetic_by_its_leading_9():
    """ONB-2: ITINs are issued in the 9xx area, so "starts with 9" let a real ITIN through. Only 999-88-xxxx and the
    explicit placeholders pass."""
    itin = _n("912", "78", "1234")
    texts = {"docs/itin.md": f"ITIN {itin}", "docs/ok.md": "999-88-0001, 999-88-9999 and 912-34-5678"}
    problems = rc.check_tracked_files(list(texts), lambda rel: texts[rel].encode())
    assert len(problems) == 1 and problems[0].startswith("docs/itin.md: SSN-shaped"), problems
    assert "912-xx-34" in problems[0] and itin not in problems[0]
    assert rc._synthetic_ssn("999-88-1234") and not rc._synthetic_ssn(_n("999", "87", "1234"))
    assert not rc._synthetic_ssn(_n("900", "71", "0000"))  # a listed placeholder's neighbour is not listed


def test_undashed_and_spaced_numbers_next_to_an_identifier_key_are_scanned():
    """ONB-2: the undashed and the space-separated spelling are the same number (taxfill_core.redact masks all
    three shapes), and a JSON fixture often writes a tax id without dashes. A nine-digit amount with no identifier
    key before it is left alone."""
    texts = {
        "fixtures/a.json": json.dumps({"ssn": _n("123", "45", "6788", sep=""), "tax_id": _n("123", "45", "6787", sep=" ")}),
        "tests/b.py": f'spouse_ssn="{_n("912", "78", "1235", sep="")}"\nrecipient_tin = "{_n("123", "45", "6786", sep="")}"',
        "docs/c.yaml": f"identifying_number: {_n('123', '45', '6785', sep='')}\nitin: '{_n('912', '70', '1236', sep='')}'",
        "tests/ok.py": 'VALUES = {"ssn": "999880507", "identifying_number": "999 88 0512", "tax_id": "000000000",\n'
                       '          "recipient_tin": "123456789", "wages": "' + _n("123", "45", "6784", sep="") + '"}',
    }
    problems = rc.check_tracked_files(list(texts), lambda rel: texts[rel].encode())
    joined = "\n".join(problems)
    assert [p.split(":")[0] for p in problems] == ["fixtures/a.json", "tests/b.py", "docs/c.yaml"], joined
    for masked in ("123-xx-88", "123-xx-87", "912-xx-35", "123-xx-86", "123-xx-85", "912-xx-36"):
        assert masked in joined, masked
    assert "6788" not in joined and "6787" not in joined, "the check must not echo the number it found"
    assert rc.ssn_shaped_values('{"employee_ssn": "999881234", "amount": 123456789}') == {"999-88-1234"}


def test_the_real_tracked_files_pass():
    files = rc.tracked_files(REPO)
    assert files and "README.md" in files
    assert rc.check_tracked_files(files, lambda rel: (REPO / rel).read_bytes()) == []


# ── dists, on fake archives ──────────────────────────────────────────────────

LICENSE = b"MIT License\n\nCopyright (c) 2026 example\n"
DATA = {"knowledge/federal/2025.yaml": b"tax_year: 2025\n", "formpacks/federal/2025/f1040/pack.yaml": b"form: 1040\n"}
MCP_SOURCES = {"taxfill_mcp/__init__.py", "taxfill_mcp/cli.py", "taxfill_mcp/server.py"}
WEB_SOURCES = {"taxfill_web/__init__.py", "taxfill_web/app.py"}
PAGE = {"index.html": b'<link href="/assets/a.css"><script src="/assets/a.js"></script>', "assets/a.js": b"1",
        "assets/a.css": b"b{}", "notices-page.txt": b"## react-dom - 19 (MIT)\n\n## tailwindcss - 4 (MIT)\n"}
WEB_EXTRA = "taxfill-web==0.1.0; extra == 'web'"
ENTRY_POINTS = "[console_scripts]\ntaxfill = taxfill_mcp.cli:main\ntaxfill-mcp = taxfill_mcp.server:main\n"


def _meta(name: str, *requires: str) -> str:
    lines = ["Metadata-Version: 2.4", f"Name: {name}", "Version: 0.1.0", "License-Expression: MIT",
             "License-File: LICENSE", "Requires-Python: >=3.11", *(f"Requires-Dist: {r}" for r in requires),
             "Description-Content-Type: text/markdown"]
    return "\n".join(lines) + "\n\n# readme\n"


def _wheel(dist: Path, module: str, files: dict[str, bytes]) -> None:
    dist.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dist / f"{module}-0.1.0-py3-none-any.whl", "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


def _sdist(dist: Path, module: str, members: dict[str, bytes]) -> None:
    dist.mkdir(parents=True, exist_ok=True)
    with tarfile.open(dist / f"{module}-0.1.0.tar.gz", "w:gz") as tar:
        for member, data in members.items():
            info = tarfile.TarInfo(f"{module}-0.1.0/{member}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


INFO_W = "taxfill_web-0.1.0.dist-info"
WEB = {**{f: b"" for f in WEB_SOURCES}, **{f"taxfill_web/static/{k}": v for k, v in PAGE.items()},
       f"{INFO_W}/METADATA": _meta("taxfill-web", "fastapi", "taxfill-core==0.1.0").encode(),
       f"{INFO_W}/licenses/LICENSE": LICENSE}
WEB_SDIST = {"LICENSE": LICENSE, "pyproject.toml": b"", **{f"src/taxfill_web/static/{k}": v for k, v in PAGE.items()}}


def _good_dist(dist: Path, *, core=None, mcp=None, web=None, core_sdist=None, mcp_sdist=None, web_sdist=None) -> Path:
    info_c, info_m = "taxfill_core-0.1.0.dist-info", "taxfill_mcp-0.1.0.dist-info"
    _wheel(dist, "taxfill_core", core if core is not None else {
        "taxfill_core/__init__.py": b"", **{f"taxfill_core/_data/{k}": v for k, v in DATA.items()},
        f"{info_c}/METADATA": _meta("taxfill-core", "pydantic>=2").encode(), f"{info_c}/licenses/LICENSE": LICENSE})
    _wheel(dist, "taxfill_mcp", mcp if mcp is not None else {
        **{f: b"" for f in MCP_SOURCES}, f"{info_m}/entry_points.txt": ENTRY_POINTS.encode(),
        f"{info_m}/METADATA": _meta("taxfill-mcp", "mcp<2,>=1.2", "taxfill-core==0.1.0", WEB_EXTRA).encode(),
        f"{info_m}/licenses/LICENSE": LICENSE})
    _wheel(dist, "taxfill_web", WEB if web is None else web)
    _sdist(dist, "taxfill_web", WEB_SDIST if web_sdist is None else web_sdist)
    _sdist(dist, "taxfill_core", core_sdist if core_sdist is not None else {
        "LICENSE": LICENSE, "pyproject.toml": b"", "tests/fixtures/pack_path_golden/demo_print.pdf": b"%PDF"})
    _sdist(dist, "taxfill_mcp", mcp_sdist if mcp_sdist is not None else {"LICENSE": LICENSE, "pyproject.toml": b""})
    return dist


def _dist_problems(dist: Path) -> list[str]:
    data = {k: hashlib.sha256(v).hexdigest() for k, v in DATA.items()}
    return rc.check_dists(dist, version="0.1.0", data=data, mcp_sources=MCP_SOURCES, web_sources=WEB_SOURCES,
                          license_bytes=LICENSE)


def test_check_dists_passes_a_good_set(tmp_path):
    assert _dist_problems(_good_dist(tmp_path / "dist")) == []


def _without(files: dict, *drop: str) -> dict:
    return {k: v for k, v in files.items() if not any(k.endswith(d) for d in drop)}


def test_check_dists_names_each_packaging_problem(tmp_path):
    info_c, info_m = "taxfill_core-0.1.0.dist-info", "taxfill_mcp-0.1.0.dist-info"
    core = {"taxfill_core/__init__.py": b"", **{f"taxfill_core/_data/{k}": v for k, v in DATA.items()},
            f"{info_c}/METADATA": _meta("taxfill-core").encode(), f"{info_c}/licenses/LICENSE": LICENSE}
    mcp = {**{f: b"" for f in MCP_SOURCES}, f"{info_m}/entry_points.txt": ENTRY_POINTS.encode(),
           f"{info_m}/METADATA": _meta("taxfill-mcp", "mcp<2,>=1.2", "taxfill-core==0.1.0", WEB_EXTRA).encode(),
           f"{info_m}/licenses/LICENSE": LICENSE}
    cases = {
        "no LICENSE in taxfill_core-0.1.0.dist-info/licenses/": dict(core=_without(core, "LICENSE")),
        "LICENSE differs from the root LICENSE": dict(mcp={**mcp, f"{info_m}/licenses/LICENSE": b"other"}),
        "carries PDF(s) ['taxfill_core/_data/f1040.pdf']": dict(core={**core, "taxfill_core/_data/f1040.pdf": b"%PDF"}),
        "differ from the checkout (stale staging)": dict(core={**core, "taxfill_core/_data/knowledge/federal/2025.yaml":
                                                               b"tax_year: 2024\n"}),
        "lacks the console script taxfill-mcp": dict(mcp={**mcp, f"{info_m}/entry_points.txt":
                                                          b"[console_scripts]\ntaxfill = taxfill_mcp.cli:main\n"}),
        "must cap mcp below 2": dict(mcp={**mcp, f"{info_m}/METADATA":
                                          _meta("taxfill-mcp", "mcp>=1.2", "taxfill-core==0.1.0").encode()}),
        "does not pin taxfill-core==0.1.0": dict(mcp={**mcp, f"{info_m}/METADATA":
                                                      _meta("taxfill-mcp", "mcp<2", "taxfill-core>=0.1").encode()}),
        "extra ['taxfill_mcp/scratch.py']": dict(mcp={**mcp, "taxfill_mcp/scratch.py": b""}),
        "taxfill_mcp-0.1.0.tar.gz carries no LICENSE": dict(mcp_sdist={"pyproject.toml": b""}),
        "carries repo-only files": dict(mcp_sdist={"LICENSE": LICENSE, "bundle/manifest.json": b"{}"}),
        "beyond the synthetic test fixtures: ['tests/f1040.pdf']": dict(core_sdist={"LICENSE": LICENSE,
                                                                                    "tests/f1040.pdf": b"%PDF"}),
        "whl has no built page": dict(web={k: v for k, v in WEB.items() if "/static/" not in k}),
        "whl's page names assets/a.js, which is not in it": dict(web=_without(WEB, "a.js")),
        "whl lacks the licenses of the packages in its page": dict(web=_without(WEB, "notices-page.txt")),
        "notices-page.txt: no ['tailwindcss']": dict(web={**WEB, "taxfill_web/static/notices-page.txt": b"## react-dom - 1"}),
        "tar.gz lacks the licenses": dict(web_sdist=_without(WEB_SDIST, "notices-page.txt")),
        "whl's page names no .js file": dict(web={**WEB, "taxfill_web/static/index.html": b"<h1>hi</h1>"}),
        "extra ['taxfill_web/frontend/src/app.tsx']": dict(web={**WEB, "taxfill_web/frontend/src/app.tsx": b""}),
        "missing ['taxfill_web/app.py']": dict(web=_without(WEB, "app.py")),
        "tar.gz has no built page": dict(web_sdist={"LICENSE": LICENSE}),
        "taxfill_web-0.1.0.tar.gz carries repo-only files": dict(web_sdist={**WEB_SDIST, "frontend/package.json": b"{}"}),
        "taxfill_web-0.1.0-py3-none-any.whl does not pin taxfill-core": dict(web={
            **WEB, f"{INFO_W}/METADATA": _meta("taxfill-web", "fastapi").encode()}),
        "for the web extra only, found ['taxfill-web==0.1.0']": dict(mcp={**mcp, f"{info_m}/METADATA": _meta(
            "taxfill-mcp", "mcp<2", "taxfill-core==0.1.0", "taxfill-web==0.1.0").encode()}),
        "for the web extra only, found []": dict(mcp={**mcp, f"{info_m}/METADATA": _meta(
            "taxfill-mcp", "mcp<2", "taxfill-core==0.1.0").encode()}),
    }
    for i, (needle, kw) in enumerate(cases.items()):
        problems = _dist_problems(_good_dist(tmp_path / f"d{i}", **kw))
        assert any(needle in p for p in problems), (needle, problems)


def test_check_dists_wants_exactly_one_of_each(tmp_path):
    dist = _good_dist(tmp_path / "dist")
    (dist / "taxfill_mcp-0.1.0-py3-none-any.whl").rename(dist / "taxfill_mcp-0.0.9-py3-none-any.whl")
    _wheel(dist, "taxfill_mcp", {"taxfill_mcp/__init__.py": b""})
    assert any("expected one taxfill_mcp wheel and one sdist" in p for p in _dist_problems(dist))


# ── the build, through a recording fake runner (never a real uv build) ───────


class _Runner:
    def __init__(self, *, fail: str | None = None):
        self.calls: list[tuple[list[str], str]] = []
        self.fail = fail

    def __call__(self, argv, cwd=None, **kw):
        self.calls.append((list(argv), cwd))
        if argv[:2] == ["uv", "build"]:
            assert (Path(cwd) / "packages" / "a.py").is_file(), "uv build must run in the copied tree"
            assert not Path(cwd).is_relative_to(REPO), "never build inside the checkout"
            if self.fail:
                return subprocess.CompletedProcess(argv, 2, "", self.fail)
        return subprocess.CompletedProcess(argv, 0, "uv 0.0.0\n" if argv[1] == "--version" else "", "")


def _tiny(tmp_path) -> tuple[Path, list[str]]:
    repo = tmp_path / "repo"
    (repo / "packages").mkdir(parents=True)
    (repo / "packages" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "README.md").write_text("# r\n", encoding="utf-8")
    return repo, ["README.md", "packages/a.py", "deleted-but-listed.txt"]


def test_build_dists_builds_offline_in_a_copy(tmp_path):
    repo, files = _tiny(tmp_path)
    runner = _Runner()
    result = rc.build_dists(repo, tmp_path / "out", files, run=runner, which=lambda _: "/usr/bin/uv")
    assert result.status == "PASS", result
    builds = [argv for argv, _ in runner.calls if argv[:2] == ["uv", "build"]]
    assert [argv[argv.index("--package") + 1] for argv in builds] == [
        "taxfill-core", "taxfill-mcp", "taxfill-web"]
    assert all("--offline" in argv and argv[argv.index("--out-dir") + 1] == str(tmp_path / "out") for argv in builds)


def test_build_dists_skips_without_uv_or_a_cached_backend_and_fails_otherwise(tmp_path):
    repo, files = _tiny(tmp_path)
    assert rc.build_dists(repo, tmp_path / "o", files, run=_Runner(), which=lambda _: None).status == "SKIP"
    offline = _Runner(fail="error: Failed to resolve requirements: hatchling was not found in the cache\n"
                           "hint: Packages were unavailable because the network was disabled.")
    skipped = rc.build_dists(repo, tmp_path / "o", files, run=offline, which=lambda _: "uv")
    assert skipped.status == "SKIP" and "never downloads" in skipped.detail
    broken = rc.build_dists(repo, tmp_path / "o", files, run=_Runner(fail="ValueError: bad pyproject"),
                            which=lambda _: "uv")
    assert broken.status == "FAIL" and "bad pyproject" in broken.detail


def test_build_dists_takes_the_built_page_along(tmp_path):
    """git ignores static/, so the copy of the tracked files alone would build a web app with no page."""
    repo, files = _tiny(tmp_path)
    seen = []

    def runner(argv, cwd=None, **kw):
        if argv[:2] == ["uv", "build"]:
            seen.append((Path(cwd) / rc.WEB_STATIC / "index.html").is_file())
        return subprocess.CompletedProcess(argv, 0, "", "")
    rc.build_dists(repo, tmp_path / "out", files, run=runner, which=lambda _: "uv")
    (repo / rc.WEB_STATIC).mkdir(parents=True)
    (repo / rc.WEB_STATIC / "index.html").write_text("page", encoding="utf-8")
    rc.build_dists(repo, tmp_path / "out", files, run=runner, which=lambda _: "uv")
    assert seen == [False] * 3 + [True] * 3


def test_a_page_older_than_its_sources_is_a_warning(tmp_path):
    page, source = tmp_path / rc.WEB_STATIC / "index.html", tmp_path / rc.WEB_FRONTEND / "src" / "app.tsx"
    files = [f"{rc.WEB_FRONTEND}src/app.tsx"]
    assert rc.check_page_age(tmp_path, files) == []  # no page at all: the build fails on it
    for path in (page, source):
        path.parent.mkdir(parents=True)
        path.write_text("x", encoding="utf-8")
    rc.os.utime(source, (1000, 1000))
    rc.os.utime(page, (2000, 2000))
    assert [r.status for r in rc.check_page_age(tmp_path, files)] == ["PASS"]
    rc.os.utime(source, (3000, 3000))
    [warned] = rc.check_page_age(tmp_path, files)
    assert warned.status == "WARN" and "src/app.tsx" in warned.detail and "npm run build" in warned.detail


@pytest.mark.parametrize("page", [{}, {"index.html": PAGE["index.html"]}, PAGE])
def test_the_web_build_hook_refuses_a_missing_or_partial_page(tmp_path, monkeypatch, page):
    """packages/web/hatch_build.py, with hatchling's base class stubbed (hatchling is a build dependency only)."""
    module = type(sys)("hatchling.builders.hooks.plugin.interface")
    module.BuildHookInterface = object
    for name in ("hatchling", "hatchling.builders", "hatchling.builders.hooks", "hatchling.builders.hooks.plugin"):
        monkeypatch.setitem(sys.modules, name, type(sys)(name))
    monkeypatch.setitem(sys.modules, module.__name__, module)
    spec = importlib.util.spec_from_file_location("web_hatch_build", REPO / "packages" / "web" / "hatch_build.py")
    hook_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook_module)
    hook = hook_module.CustomBuildHook()
    hook.root = str(tmp_path)
    for name, data in page.items():
        path = tmp_path / "src" / "taxfill_web" / "static" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    hook.initialize("editable", {})  # `uv sync` works without Node
    if page == PAGE:
        hook.initialize("standard", {})
    else:
        with pytest.raises(RuntimeError, match="page is not built"):
            hook.initialize("standard", {})


def test_main_with_a_fake_runner_reports_the_built_dists(capsys):
    """The default path (build, then check the dists), with the runner faked: the build writes nothing, so the
    dist check reports the empty output directory and the pre-flight is not release-ready."""
    def runner(argv, cwd=None, **kw):
        if argv[:2] == ["git", "ls-files"]:
            return subprocess.run(argv, cwd=cwd, **kw)
        return subprocess.CompletedProcess(argv, 0, "", "")
    assert rc.main([], run=runner, which=lambda _: "uv") == 1
    out = capsys.readouterr().out
    assert "PASS build — the 3 packages built offline" in out
    assert "FAIL dists — expected one taxfill_core wheel and one sdist" in out
    assert out.rstrip().splitlines()[-1].startswith("release-ready: no")


# ── the real checkout, end to end, offline ───────────────────────────────────


def test_the_real_checkout_passes_without_a_build(monkeypatch, capsys):
    def no_network(*a, **k):
        raise AssertionError("release_check must never open a network connection")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    assert rc.main(["--no-build"]) == 0, capsys.readouterr().out
    out = capsys.readouterr().out
    lines = out.rstrip().splitlines()
    assert all(re.match(r"^(PASS|WARN|FAIL|SKIP) [a-z-]+ — ", line) for line in lines[:-1]), out
    assert not any(line.startswith("FAIL") for line in lines), out
    for check in ("versions", "changelog", "manifest", "bundle-files", "tracked-files", "build", "dists"):
        assert any(f" {check} — " in line for line in lines), check
    assert lines[-1].startswith("release-ready: yes") and "not checked here: build, dists" in lines[-1]
    assert str(Path.home()) not in out


def test_json_output_and_strict(capsys):
    assert rc.main(["--no-build", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["release_check"] == 1 and report["ready"] is True
    assert {r["status"] for r in report["results"]} <= {"PASS", "WARN", "SKIP"}
    warned = [r for r in report["results"] if r["status"] == "WARN"]
    assert rc.main(["--no-build", "--strict"]) == (1 if warned else 0)


def test_display_shortens_only_the_home_folder(monkeypatch, tmp_path):
    home = tmp_path / "avery"
    monkeypatch.setattr(rc.Path, "home", classmethod(lambda cls: home))
    assert rc._display(home) == "~"
    assert rc._display(home / "dist") == "~/dist".replace("/", rc.os.sep)
    assert rc._display(f"{home}x/dist") == f"{home}x/dist"  # a sibling folder that shares the prefix stays whole
    assert rc._display("/opt/dist") == "/opt/dist"


def test_summary_readiness():
    R = rc.Result
    assert rc.summary([R("PASS", "a", ""), R("WARN", "b", "")], strict=False) == (True, "release-ready: yes (1 warning(s))")
    assert rc.summary([R("PASS", "a", ""), R("WARN", "b", "")], strict=True)[0] is False
    ready, line = rc.summary([R("FAIL", "a", ""), R("SKIP", "dists", "")], strict=False)
    assert not ready and line == "release-ready: no (1 FAIL)"


def test_usage_errors_exit_2(tmp_path):
    with pytest.raises(SystemExit) as exc:
        rc.main(["--repo", str(tmp_path), "--no-build"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        rc.main(["--no-build", "--dist", str(tmp_path)])
    assert exc.value.code == 2


# ── it never publishes: a static guard over the script's source ─────────────

FORBIDDEN = re.compile(r"\b(?:upload|publish|npx|twine)\b|\bgit\s+(?:push|tag)\b|\bgh\s|\bgh$", re.IGNORECASE)
ALLOWED_COMMANDS = {("git", "ls-files"), ("git", "status"), ("uv", "--version"), ("uv", "build")}


def _docstring_nodes(tree: ast.Module) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def test_the_script_runs_only_read_only_commands_and_never_publishes():
    source = SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source)
    docstrings = _docstring_nodes(tree)
    strings = [n.value for n in ast.walk(tree)
               if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]
    hits = [s for s in strings if FORBIDDEN.search(s) or s.strip().lower() in {"push", "tag", "release", "upload"}]
    assert not hits, f"release_check.py names a publishing command: {hits}"
    # every command goes through _run with a literal argv, and only the read-only ones
    commands = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        owner = getattr(func.value, "id", "") if isinstance(func, ast.Attribute) else ""
        assert not (owner in {"subprocess", "os"} and name in {"run", "Popen", "call", "check_call", "check_output",
                                                                 "system", "popen", "execv", "execvp", "spawnv"}), (
            f"line {node.lineno}: run commands through _run(), not {owner}.{name}")
        if name == "_run":
            argv = node.args[0]
            assert isinstance(argv, ast.List) and all(isinstance(e, ast.Constant) for e in argv.elts[:2]), node.lineno
            head = (argv.elts[0].value, argv.elts[1].value)
            commands.append(head)
            if head == ("uv", "build"):
                assert any(isinstance(e, ast.Constant) and e.value == "--offline" for e in argv.elts), node.lineno
    assert set(commands) == ALLOWED_COMMANDS, commands
