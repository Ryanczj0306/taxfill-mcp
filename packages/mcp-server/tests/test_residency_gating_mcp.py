"""JR1 (P-043) through the MCP server and the CLI: the residency answer says whether it is settled.

The in-memory MCP client calls the real tools; a `taxfill call residency` subprocess runs the same tool
from a shell with a temporary TAXFILL_WORKSPACE. Synthetic facts only ("Avery Example").
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

from mcp.shared.memory import create_connected_server_and_client_session as connect

from taxfill_mcp.server import mcp

TRUNCATED = {
    "visa_periods": [{"status": "F-1 OPT", "start": "2025-01-01", "end": "2025-09-30"},
                     {"status": "H-1B", "start": "2025-10-01"}],
    "days_by_year": {"2025": 365},
    "target_year": 2025,
}


def _data(result):
    if result.structuredContent is not None:
        sc = result.structuredContent
        return sc.get("result", sc)
    for block in result.content:
        text = getattr(block, "text", None)
        if text:
            return json.loads(text)
    return None


def _call(name: str, args: dict):
    async def go():
        async with connect(mcp) as client:
            return await client.call_tool(name, args)

    result = asyncio.run(go())
    assert not result.isError, result.content
    return _data(result)


def test_p043_mcp_a_truncated_timeline_is_not_definitive():
    r = _call("residency", TRUNCATED)
    assert r["classification"] == "nonresident" and r["definitive"] is False
    assert r["return_form"] == "undetermined" and r["nonresident_may_flip"] is True
    assert "immigration.visa_timeline" in r["open_questions"]
    # The new inputs are echoed back.
    echoed = _call("residency", {**TRUNCATED, "first_us_entry": "2021-08-15", "following_year_days": 300})
    assert echoed["inputs"]["first_us_entry"] == "2021-08-15" and echoed["inputs"]["following_year_days"] == 300


def test_p043_mcp_a_green_card_holder_with_f1_history():
    base = {
        "visa_periods": [{"status": "F-1", "start": "2023-08-25", "end": "2025-05-14"}],
        "days_by_year": {"2023": 129, "2024": 366, "2025": 365},
        "target_year": 2025,
        "is_lawful_permanent_resident": True,
    }
    unknown = _call("residency", base)
    assert unknown["classification"] == "resident" and unknown["definitive"] is False
    assert "immigration.lpr_start" in unknown["open_questions"]
    mid = _call("residency", {**base, "lpr_start": "2025-05-15"})
    assert mid["classification"] == "dual_status_candidate" and mid["supported"] is False
    assert mid["unsupported_reason"].startswith("NOT SUPPORTED by taxfill: a dual-status year")
    assert mid["inputs"]["lpr_start"] == "2025-05-15"


def test_p043_mcp_unknown_residency_keeps_ready_to_fill_false():
    profile = {
        "identity": {
            "name": {"value": "Avery Example", "provenance": {"kind": "user_stated"}},
            "tax_id": {"value": "999-88-0001", "provenance": {"kind": "user_stated"}},
            "dob": {"value": "1998-04-02", "provenance": {"kind": "user_stated"}},
            "us_person": {"value": False, "provenance": {"kind": "user_stated"}},
            "mailing_address": {"value": "100 Example Street, San Jose, CA 95113",
                                "provenance": {"kind": "user_stated"}},
        },
        "immigration": {"visa_timeline": [
            {"status": "H-1B", "start": "2025-03-01", "provenance": {"kind": "user_stated"}}]},
    }
    cl = _call("intake_checklist", {"profile": profile, "tax_year": 2025})
    assert cl["ready_to_fill"] is False
    assert cl["ready_to_fill_blockers"][0] == "residency.undetermined"
    est = _call("estimate_refund", {"profile": profile, "year": 2025,
                                    "income": {"wages": 50_000, "federal_withholding": 6_000}})
    assert est["federal_return"] == "undetermined" and est["residency_definitive"] is None
    assert not est["roadmap"]["returns_and_forms"][0].startswith("Form 1040-NR")


def test_p043_cli_taxfill_call_residency_reports_the_open_questions(tmp_path):
    env = dict(os.environ, TAXFILL_WORKSPACE=str(tmp_path / "ws"), TAXFILL_BLANKS_CACHE=str(tmp_path / "blanks"))
    proc = subprocess.run(
        [sys.executable, "-m", "taxfill_mcp.cli", "call", "residency", json.dumps(TRUNCATED)],
        capture_output=True, text=True, env=env, cwd=tmp_path, timeout=120, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    r = json.loads(proc.stdout)
    assert r["definitive"] is False and r["return_form"] == "undetermined"
    assert "immigration.visa_timeline" in r["open_questions"]
