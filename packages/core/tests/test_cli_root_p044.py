"""P-044: `taxfill --root X call <tool>` writes the workspace under X.

Before the fix the `call` gateway never read --root: `TAXFILL_WORKSPACE=A taxfill --root B call workspace_save ...`
wrote the SSN-bearing profile.json under A, and `taxfill --root B status` / `purge` then could not find it. Every
workspace below is a temp folder (a --root is always given, so the server's own default root is never touched);
demo values only (packages/mcp-server/tests/test_cli_root.py covers the rest of the gateway's root handling).
"""
from __future__ import annotations

import json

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
    with X as its workspace (as a server started with TAXFILL_WORKSPACE=X), for that call only. A synthetic DEMO-1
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
