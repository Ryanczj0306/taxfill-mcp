"""`taxfill --root X call <tool>`: the typed root reaches every tool that takes one (P-044).

The regression itself (the profile landing under TAXFILL_WORKSPACE instead of --root) is held by
packages/core/tests/test_cli_root_p044.py. Here: every root-taking tool, an explicit JSON `root` winning, a call with
no --root left untouched, tools without `root` unaffected, and a "~" root. Every workspace is a temp folder; a call
with no --root runs against a fake registry so the server's own default root is never touched. Demo values only.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import taxfill_mcp.cli as cli
import taxfill_mcp.server  # noqa: F401  (freeze the server's default root under the real environment, as test_home_paths does)
from taxfill_mcp.cli import main

PROFILE = {"identity": {"name": {"value": "Avery Example", "provenance": {"kind": "user_stated"}}}}
POSITION = {"topic": "standard deduction", "value": "15750",
            "citation": {"source": "Rev. Proc. 2024-40, section 3.15", "url": "https://www.irs.gov/pub/irs-drop/rp-24-40.pdf"}}


def _call(root: Path, tool: str, args: dict, capsys) -> dict:
    assert main(["--root", str(root), "call", tool, json.dumps(args)]) == 0, capsys.readouterr().err
    return json.loads(capsys.readouterr().out)


def test_every_root_taking_tool_uses_the_typed_root(tmp_path, capsys):
    from taxfill_mcp.server import mcp

    takes_root = sorted(t.name for t in asyncio.run(mcp.list_tools()) if cli._takes_root(t))
    assert takes_root == ["compare_scenarios", "workspace_load", "workspace_reconcile", "workspace_record_position",
                          "workspace_save"]  # a new root-taking tool must be added to this test (P-044)
    root = tmp_path / "taxes"
    assert _call(root, "workspace_save", {"year": 2025, "profile": PROFILE}, capsys)["root"] == str(root / "2025")
    assert _call(root, "workspace_load", {"year": 2025}, capsys)["profile"] == PROFILE
    recorded = _call(root, "workspace_record_position", {"year": 2025, "position": POSITION}, capsys)
    assert recorded["status"]["root"] == str(root / "2025") and recorded["status"]["positions"]["total"] == 1
    reconciled = _call(root, "workspace_reconcile", {"year": 2025}, capsys)
    assert reconciled["reconciliation_path"] == str(root / "2025" / "RECONCILIATION.md")
    _call(root, "compare_scenarios", {
        "year": 2025, "income": {"wages": 50000, "federal_withholding": 5000}, "save_as": "demo-set",
        "scenarios": [{"name": "single", "filing_status": "single"},
                      {"name": "head of household", "filing_status": "head_of_household"}]}, capsys)
    assert (root / "2025" / "scenarios.json").is_file()


def test_an_explicit_json_root_wins_over_the_typed_one(tmp_path, capsys):
    typed, named = tmp_path / "typed", tmp_path / "named"
    saved = _call(typed, "workspace_save", {"year": 2025, "profile": PROFILE, "root": str(named)}, capsys)
    assert saved["root"] == str(named / "2025") and not typed.exists()


def test_a_tilde_root_is_expanded(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(tmp_path)
    assert main(["--root", "~/taxes", "call", "workspace_save", json.dumps({"year": 2025, "profile": PROFILE})]) == 0
    assert json.loads(capsys.readouterr().out)["root"] == str(home / "taxes" / "2025")
    assert not (tmp_path / "~").exists()


def test_a_tool_without_root_is_unaffected(tmp_path, capsys):
    assert main(["--root", str(tmp_path / "taxes"), "call", "list_document_kinds"]) == 0
    assert any(k["kind"] == "W-2" for k in json.loads(capsys.readouterr().out))
    assert not (tmp_path / "taxes").exists()


class _Tool:
    def __init__(self, name: str, props: dict) -> None:
        self.name, self.description, self.inputSchema = name, "", {"properties": props}


class _RecordingMcp:
    """A registry stand-in that records the arguments each call receives."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self):
        return [_Tool("workspace_save", {"year": {}, "profile": {}, "root": {}}), _Tool("list_forms", {"year": {}})]

    async def call_tool(self, name, args):
        self.calls.append((name, dict(args)))
        return ([], {"ok": True})


@pytest.mark.parametrize("argv, expected", [
    (["call", "workspace_save", '{"year": 2025, "profile": {}}'], {"year": 2025, "profile": {}}),  # no --root: as before
    (["--root", "/srv/taxes", "call", "list_forms", '{"year": 2025}'], {"year": 2025}),  # the tool takes no root
], ids=["no-root-typed", "tool-without-root"])
def test_nothing_is_injected_unless_a_root_is_typed_and_taken(monkeypatch, capsys, argv, expected):
    fake = _RecordingMcp()
    monkeypatch.setattr(cli, "_server_mcp", lambda: fake)
    assert main(argv) == 0
    assert fake.calls == [(argv[-2], expected)]
