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
