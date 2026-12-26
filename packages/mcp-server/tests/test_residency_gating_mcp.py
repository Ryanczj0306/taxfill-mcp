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
    # P-045 audit: the TY2025 reason names the one prepared case (calc op dual_status_return) and the hand-off.
    assert mid["unsupported_reason"].startswith("DUAL-STATUS YEAR — not an ordinary Form 1040 or Form 1040-NR")
    assert "calc op dual_status_return prepares a dual-status year ONLY inside these bounds" in mid["unsupported_reason"]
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


def _identity(us_person: bool, lpr_start: str | None = None) -> dict:
    us = {"kind": "user_stated"}
    out = {
        "name": {"value": "Avery Example", "provenance": us},
        "tax_id": {"value": "999-88-0001", "provenance": us},
        "dob": {"value": "1998-04-02", "provenance": us},
        "us_person": {"value": us_person, "provenance": us},
        "mailing_address": {"value": "100 Example Street, San Jose, CA 95113", "provenance": us},
    }
    if lpr_start:
        out["lpr_start"] = {"value": lpr_start, "provenance": us}
    return out


def test_p043_mcp_the_residency_tool_intake_and_estimate_agree_for_a_green_card_year():
    """JR1 review (TR-1, TR-2). Pub 519 (2025) p. 10: "your residency starting date is the first day in the
    calendar year on which you are present in the United States as a lawful permanent resident" — unless the
    prior year was a resident year, which an empty timeline cannot say; and a card that starts after the year is
    not one in it. The residency tool, intake_checklist and estimate_refund give the same unsettled answer."""
    tool = _call("residency", {"visa_periods": [], "days_by_year": {}, "target_year": 2025,
                               "is_lawful_permanent_resident": True, "lpr_start": "2025-06-01"})
    assert (tool["classification"], tool["definitive"]) == ("dual_status_candidate", False)
    mid_year = {"identity": _identity(True, "2025-06-01")}
    cl = _call("intake_checklist", {"profile": mid_year, "tax_year": 2025})
    assert cl["ready_to_fill_blockers"][:2] == ["residency.undetermined", "residency.dual_status_return"]
    assert "immigration.visa_timeline" in [q["id"] for q in cl["next_questions"]]
    income = {"wages": 50_000, "federal_withholding": 6_000}
    est = _call("estimate_refund", {"profile": mid_year, "year": 2025, "income": income})
    assert (est["federal_return"], est["residency_definitive"]) == ("dual_status", False)
    after = {"identity": _identity(True, "2026-02-01"),
             "immigration": {"visa_timeline": [
                 {"status": "F-1", "start": "2020-08-15", "provenance": {"kind": "user_stated"}}]},
             "residency_facts": {"days_in_us": {"2025": {"value": 365, "provenance": {"kind": "user_stated"}}}}}
    cl = _call("intake_checklist", {"profile": after, "tax_year": 2025})
    assert cl["ready_to_fill_blockers"][0] == "residency.undetermined"
    est = _call("estimate_refund", {"profile": after, "year": 2025, "income": income})
    assert (est["federal_return"], est["residency_definitive"]) == ("undetermined", None)
    assert est["low"] < est["high"]


def test_p043_mcp_documented_days_settle_a_recount():
    """JR1 review (TR-6): counts from I-94 travel history (documented_days) are the recount the answer asks for."""
    args = {"visa_periods": [{"status": "H-1B", "start": "2023-01-01"}],
            "days_by_year": {"2023": 120, "2024": 120, "2025": 120}, "target_year": 2025}
    assert _call("residency", args)["definitive"] is False
    settled = _call("residency", {**args, "documented_days": [2023, 2024, 2025]})
    assert (settled["definitive"], settled["return_form"]) == (True, "1040-NR")
    assert settled["inputs"]["documented_days"] == [2023, 2024, 2025]


def test_p043_mcp_intake_checklist_description_names_the_residency_blockers():
    """JR1 review (REG-4): the intake_checklist description says readiness waits on residency."""
    async def go():
        async with connect(mcp) as client:
            return await client.list_tools()

    tool = next(t for t in asyncio.run(go()).tools if t.name == "intake_checklist")
    assert "residency.undetermined" in tool.description and "residency.dual_status_unsupported" in tool.description
    assert "residency.dual_status_return" in tool.description
    assert len(tool.description) <= 4096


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
