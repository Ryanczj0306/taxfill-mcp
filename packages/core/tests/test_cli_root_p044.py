"""P-044: `taxfill --root X call <tool>` writes the workspace under X.

Before the fix the `call` gateway never read --root: `TAXFILL_WORKSPACE=A taxfill --root B call workspace_save ...`
wrote the SSN-bearing profile.json under A, and `taxfill --root B status` / `purge` then could not find it. Every
workspace below is a temp folder (a --root is always given, so the server's own default root is never touched);
demo values only (packages/mcp-server/tests/test_cli_root.py covers the rest of the gateway's root handling).
"""
from __future__ import annotations

import json

import pytest

# Imported at collection, under the real environment, as test_home_paths.py explains: both modules freeze their
# default workspace root at import time.
import taxfill_mcp.cli  # noqa: F401
import taxfill_mcp.server  # noqa: F401
from taxfill_mcp.cli import main


def test_p044_call_writes_the_workspace_under_the_root_the_user_typed(tmp_path, monkeypatch, capsys):
    env_root, typed_root = tmp_path / "env-root", tmp_path / "typed-root"
    monkeypatch.setenv("TAXFILL_WORKSPACE", str(env_root))
    monkeypatch.chdir(tmp_path)

    profile = {"identity": {"name": {"value": "Avery Example", "provenance": {"kind": "user_stated"}}}}
    assert main(["--root", str(typed_root), "call", "workspace_save",
                 json.dumps({"year": 2025, "profile": profile})]) == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["root"] == str(typed_root / "2025") and saved["has_profile"] is True
    assert (typed_root / "2025" / "profile.json").is_file()
    assert not env_root.exists()  # P-044: the profile no longer lands under the environment's root

    # What one command wrote, the others find under the same --root.
    assert main(["--root", str(typed_root), "call", "workspace_load", '{"year": 2025}']) == 0
    assert json.loads(capsys.readouterr().out)["profile"] == profile
    assert main(["--root", str(typed_root), "status", "2025"]) == 0
    assert "profile: yes" in capsys.readouterr().out
    assert main(["--root", str(typed_root), "purge", "2025", "--yes"]) == 0
    assert not (typed_root / "2025").exists()


def test_p044_call_keeps_an_unmapped_local_blank_under_the_root_and_purge_removes_it(tmp_path, monkeypatch, capsys):
    """ONB-3 (the review of the P-044 fix): tools that take no `root` keep files in the workspace too. fetch_blank's
    `local_blank` (form='unmapped') stores the blank and its record under <workspace>/<year>/unmapped_blanks, and
    get_form_map reads them back, through the server's import-time workspace root; `taxfill --root X call` left that
    root alone, so the blank landed under TAXFILL_WORKSPACE and `taxfill --root X purge` missed it. The call now runs
    with X as its workspace, for that call only (the blank cache stays put: the next test). A synthetic DEMO-1
    blank, an example.gov URL: no download, no person."""
    import os
    from pathlib import Path

    import taxfill_mcp.server as server
    from pdf_fixtures import make_demo_return

    env_root, typed_root = tmp_path / "env-root", tmp_path / "typed-root"
    monkeypatch.setenv("TAXFILL_WORKSPACE", str(env_root))
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(server, "WORKSPACE_ROOT", str(env_root))  # the server's default, as if started under env-root
    monkeypatch.chdir(tmp_path)
    blank = make_demo_return(tmp_path / "saved" / "demo-1.pdf", form="DEMO-1", year="2025",
                             fields=[{"name": "wages", "x": 400, "y": 600, "width": 120, "height": 14}],
                             texts=[(1, 72, 604, "1  Wages, salaries, tips", 9)])
    where = {"form": "unmapped", "year": 2025, "jurisdiction": "states/sd",
             "source_url": "https://www.tax.example.gov/forms/2025/demo-1.pdf"}

    assert main(["--root", str(typed_root), "call", "fetch_blank",
                 json.dumps({**where, "form_title": "DEMO-1", "local_blank": str(blank)})]) == 0
    fetched = json.loads(capsys.readouterr().out)
    stored = Path(fetched["path"])
    assert stored.parent == typed_root / "2025" / "unmapped_blanks" and stored.is_file()
    assert sorted(p.name for p in stored.parent.iterdir()) == sorted([stored.name, stored.with_suffix(".json").name])
    assert not env_root.exists() and not (tmp_path / "cache").exists()  # nothing outside the typed root

    # the reader finds it under the same --root; the environment and the server's default are back afterwards
    described = {**where, "blank_sha256": fetched["sha256"]}
    assert main(["--root", str(typed_root), "call", "get_form_map", json.dumps(described)]) == 0, \
        capsys.readouterr().err
    assert "wages" in json.dumps(json.loads(capsys.readouterr().out))
    assert os.environ["TAXFILL_WORKSPACE"] == str(env_root) and server.WORKSPACE_ROOT == str(env_root)
    assert main(["call", "get_form_map", json.dumps(described)]) == 1  # no --root: the default, where it is not
    capsys.readouterr()

    assert main(["--root", str(typed_root), "purge", "2025", "--yes"]) == 0
    assert not stored.exists() and not (typed_root / "2025").exists()
    assert not env_root.exists()

    # a folder of the year's name that taxfill did not write (no meta.json, no unmapped_blanks) is never wiped
    (typed_root / "2024").mkdir(parents=True)
    (typed_root / "2024" / "notes.txt").write_text("not taxfill's")
    capsys.readouterr()
    assert main(["--root", str(typed_root), "purge", "2024", "--yes"]) == 0
    assert "No workspace for 2024" in capsys.readouterr().out and (typed_root / "2024" / "notes.txt").is_file()


@pytest.mark.parametrize("layout", ["installed", "checkout", "env"])
def test_p044_a_root_call_keeps_the_blank_cache_it_would_use_without_root(tmp_path, monkeypatch, capsys, layout):
    """The round-2 review of the ONB-3 fix: running a `--root X` call as a server started with TAXFILL_WORKSPACE=X
    also moved an installed package's blank cache, whose default is <workspace>/.cache/blanks (fetch.default_cache_dir
    rule 3), to X/.cache/blanks for that call. A blank already in the default cache was then missed: downloaded again
    into X (or refused offline), and `taxfill --root X purge <year>` left X/.cache behind. The call now pins the cache
    it would use without --root (TAXFILL_BLANKS_CACHE, unless set already) and restores it afterwards.

    Each layout's cache: an installed package (no formpacks/ + pyproject.toml above taxfill_core: rule 3, the default
    workspace's .cache/blanks), a source checkout (rule 2, <checkout>/.cache/blanks) and an explicit
    TAXFILL_BLANKS_CACHE (rule 1). The "download" is a synthetic DEMO-1 blank handed back by a stub of the pack-less
    fetch's downloader, for an example.gov URL: no network, no person."""
    import os
    from pathlib import Path

    import taxfill_core.fetch as fetch
    import taxfill_mcp.server as server
    from pdf_fixtures import make_demo_return

    env_root, typed_root = tmp_path / "env-root", tmp_path / "typed-root"
    monkeypatch.setenv("TAXFILL_WORKSPACE", str(env_root))
    monkeypatch.setattr(server, "WORKSPACE_ROOT", str(env_root))  # the server's default, as if started under env-root
    monkeypatch.chdir(tmp_path)
    if layout == "env":
        cache = tmp_path / "cache"
        monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(cache))
    else:
        monkeypatch.delenv("TAXFILL_BLANKS_CACHE", raising=False)
        if layout == "installed":
            module = tmp_path / "site-packages" / "taxfill_core" / "fetch.py"
            cache = env_root / ".cache" / "blanks"
        else:
            checkout = tmp_path / "checkout"
            (checkout / "formpacks").mkdir(parents=True)
            (checkout / "pyproject.toml").write_text("[project]\nname = 'example'\n")
            module = checkout / "packages" / "core" / "src" / "taxfill_core" / "fetch.py"
            cache = checkout / ".cache" / "blanks"
        monkeypatch.setattr(fetch, "__file__", str(module))  # where default_cache_dir() looks for a checkout
    assert fetch.default_cache_dir() == cache
    saved_cache_env = os.environ.get("TAXFILL_BLANKS_CACHE")

    blank = make_demo_return(tmp_path / "served" / "demo-1.pdf", form="DEMO-1", year="2025",
                             fields=[{"name": "wages", "x": 400, "y": 600, "width": 120, "height": 14}],
                             texts=[(1, 72, 604, "1  Wages, salaries, tips", 9)])
    monkeypatch.setattr(fetch, "_unmapped_download", lambda url, timeout: blank.read_bytes())
    where = {"form": "unmapped", "year": 2025, "jurisdiction": "states/sd",
             "source_url": "https://www.tax.example.gov/forms/2025/demo-1.pdf"}

    def restored() -> bool:
        return (os.environ.get("TAXFILL_BLANKS_CACHE") == saved_cache_env
                and os.environ["TAXFILL_WORKSPACE"] == str(env_root) and server.WORKSPACE_ROOT == str(env_root))

    # 1. fetched without --root: into the default cache
    assert main(["call", "fetch_blank", json.dumps({**where, "form_title": "DEMO-1"})]) == 0, capsys.readouterr().err
    fetched = json.loads(capsys.readouterr().out)
    assert Path(fetched["path"]).parent == cache / "unmapped"
    described = {**where, "blank_sha256": fetched["sha256"]}

    # 2. a --root call finds it there (it used to look in typed-root/.cache/blanks and refuse: not_stored)
    assert main(["--root", str(typed_root), "call", "get_form_map", json.dumps(described)]) == 0, \
        capsys.readouterr().err
    assert "wages" in json.dumps(json.loads(capsys.readouterr().out))
    assert restored()

    # 3. a download in a --root call lands in the same cache, never under the typed root
    assert main(["--root", str(typed_root), "call", "fetch_blank", json.dumps({**where, "form_title": "DEMO-1"})]) == 0
    assert Path(json.loads(capsys.readouterr().out)["path"]) == Path(fetched["path"])
    assert not typed_root.exists()  # nothing of the cache (nor anything else) was written under X
    assert restored()

    # 4. a call that fails restores everything too
    assert main(["--root", str(typed_root), "call", "get_form_map",
                 json.dumps({**described, "blank_sha256": "0" * 64})]) == 1
    capsys.readouterr()
    assert restored() and not typed_root.exists()
