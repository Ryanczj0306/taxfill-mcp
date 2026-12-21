"""P-045 audit (2026-12-21) through the MCP server: the synthetic Texas OPT -> H-1B (October 1) control end to end —
residency, intake_checklist, calc first_year_choice / dual_status_return, filing_summary and file_and_pay — keeps the
bounded truth: Form 1040-NR without the choice, the choice only on the user's elect=true, the dual-status return on
paper with the signed statement and the wait for the 2026 test; a dual-status year outside the op's bounds is refused
with the bound named. Synthetic facts only ("Kai Example", "Alex Sample"); no blank, no network.
"""

from __future__ import annotations

import asyncio
import json

from mcp.shared.memory import create_connected_server_and_client_session as connect

from taxfill_mcp.server import mcp

US = {"kind": "user_stated"}
VISA = [{"status": "F-1", "sub_status": "student", "start": "2021-08-15", "end": "2025-05-31"},
        {"status": "F-1", "sub_status": "opt", "start": "2025-06-01", "end": "2025-09-30"},
        {"status": "H-1B", "sub_status": "employment", "start": "2025-10-01", "end": None}]
DAYS = {"2021": 139, "2022": 365, "2023": 365, "2024": 366, "2025": 365}
WAGES = [{"label": "Example Widgets LLC W-2", "box1": 96_000, "box2": 10_800,
          "nonresident_period": {"wages": 72_000, "withholding": 8_100},
          "resident_period": {"wages": 24_000, "withholding": 2_700}}]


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
    if result.isError:
        return {"error": " ".join(getattr(block, "text", "") for block in result.content)}
    return _data(result)


def _fyc_args(**extra):
    return {"op": "first_year_choice", "args": {
        "year": 2025, "visa_periods": VISA, "days_by_year": DAYS, "presence": [{"arrive": "2025-01-01", "depart": None}],
        "prior_year_resident": False, "prior_year_choice": False, "first_us_entry": "2021-08-15", **extra}}


def test_mcp_texas_opt_to_h1b_control_from_residency_to_the_paper_checklist():
    res = _call("residency", {"visa_periods": VISA, "days_by_year": DAYS, "target_year": 2025,
                              "first_us_entry": "2021-08-15", "prior_year_resident": False,
                              "following_year_days": 365})
    assert (res["classification"], res["return_form"], res["spt"]["days_current_year"]) == ("nonresident", "1040-NR",
                                                                                            92)
    assert res["first_year_choice"]["available"] is True and "NEVER elects" in res["first_year_choice"][
        "unsupported_reason"]
    available = _call("calc", _fyc_args(following_year_days=365))
    assert (available["status"], available["elected"]) == ("available", False)
    # The unelected result cannot drive the dual-status return.
    refused = _call("calc", {"op": "dual_status_return", "args": {
        "year": 2025, "direction": "arrival", "change_date": "2025-10-01", "residency_basis": "first_year_choice",
        "filing_status": "single", "wages": WAGES, "first_year_choice": available}})
    assert "error" in refused and "REFUSED" in json.dumps(refused)
    elected = _call("calc", _fyc_args(following_year_days=365, elect=True))
    assert elected["elected"] is True
    dual = _call("calc", {"op": "dual_status_return", "args": {
        "year": 2025, "direction": "arrival", "change_date": "2025-10-01", "residency_basis": "first_year_choice",
        "filing_status": "single", "wages": WAGES, "first_year_choice": elected}})
    assert dual["bottom_line"] == -5_240 and dual["manifest_item"]["first_year_choice"] is True
    item = {**dual["manifest_item"], "state": "TX"}
    fp = _call("file_and_pay", {"manifest": [item]})
    ret = fp["returns"][0]
    assert ret["notes"][0].startswith("PREPARED by calc op dual_status_return")
    assert any(a.startswith("ATTACH THE SIGNED FIRST-YEAR CHOICE STATEMENT") for a in ret["assemble"])
    assert ret["deadlines"][0].startswith("First-Year Choice timing — Pub. 519 (2025) p. 11: \"You cannot file Form "
                                          "1040 or 1040-SR or the statement until you meet the substantial presence "
                                          "test for 2026.")
    assert "P.O. Box 1303, Charlotte, NC 28201-1303" in ret["mailing_address"]
    fs = _call("filing_summary", {"manifest": [item]})
    assert fs["items"][0]["notes"][0].startswith("Dual-status 2025 return PREPARED by calc op dual_status_return")


def _profile(docs):
    a = lambda v: {"value": v, "provenance": US}  # noqa: E731
    return {
        "identity": {"name": a("Alex Sample"), "tax_id": a("999-88-0202"), "us_person": a(False),
                     "mailing_address": a("1 Sample Way, Austin, TX 78701")},
        "household": {"marital_status": a("unmarried"), "no_other_taxpayers": a(True), "filing_status": a("single")},
        "immigration": {"visa_timeline": [{"status": "H-1B", "start": "2025-03-01", "provenance": US}]},
        "residency_facts": {"days_in_us": {"2023": a(0), "2024": a(0), "2025": a(306)},
                            "first_day_present": {"2025": a("2025-03-01")}},
        "income_documents": [{"kind": k, "status": s, "provenance": US} for k, s in docs],
    }


def test_mcp_intake_routes_a_dual_status_year_to_the_op_or_refuses_with_the_bound():
    inside = _call("intake_checklist", {"profile": _profile([("W-2", "have")]), "tax_year": 2025})
    assert "residency.dual_status_return" in inside["ready_to_fill_blockers"] and inside["ready_to_fill"] is False
    q = next(q for q in inside["next_questions"] if q["id"] == "residency.dual_status_return")
    assert "paystub" in q["prompt"] and "cannot e-file" in q["why"]
    outside = _call("intake_checklist", {"profile": _profile([("W-2", "have"), ("1099-DIV", "have")]),
                                         "tax_year": 2025})
    assert "residency.dual_status_unsupported" in outside["ready_to_fill_blockers"]
    handoff = next(q for q in outside["next_questions"] if q["id"] == "residency.dual_status_handoff")
    assert "1099-DIV" in handoff["prompt"]
    est = _call("estimate_refund", {"profile": _profile([("W-2", "have"), ("1099-DIV", "have")]), "year": 2025,
                                    "income": {"wages": 60_000, "federal_withholding": 8_000, "dividends": 90}})
    assert est["federal_return"] == "dual_status"
    assert est["residency_caveat"].startswith("NOT SUPPORTED: full-year approximation")
