"""calc ops first_year_choice, dual_status_return and amend_1040nr through the MCP tools and `taxfill call` (P-045).

The ops are tested in packages/core/tests/test_first_year_choice.py, test_dual_status.py and test_form_1040x_nr.py;
this file holds the wiring: `calc` dispatches each op, `describe` serves its notes, a refusal comes back unchanged,
the manifest items are valid file_and_pay items, and `taxfill call calc` gives the same result. All facts synthetic.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

from mcp.shared.memory import create_connected_server_and_client_session as connect

from taxfill_mcp.server import mcp

VISA = [{"status": "F-1", "sub_status": "student", "start": "2021-08-15", "end": "2025-09-30"},
        {"status": "H-1B", "sub_status": "employment", "start": "2025-10-01", "end": None}]
FYC = {"year": 2025, "visa_periods": VISA, "days_by_year": {"2021": 139, "2022": 365, "2023": 365, "2024": 366,
                                                            "2025": 365},
       "presence": [{"arrive": "2025-01-01", "depart": None}], "prior_year_resident": False,
       "prior_year_choice": False, "first_us_entry": "2021-08-15", "following_year_days": 365}
WAGES = [{"label": "Example Widgets LLC W-2", "box1": 96_000, "box2": 10_800,
          "nonresident_period": {"wages": 72_000, "withholding": 8_100},
          "resident_period": {"wages": 24_000, "withholding": 2_700}}]
NR_LINES = {"1a": 61_000, "1z": 61_000, "9": 61_000, "11a": 61_000, "11b": 61_000, "15": 61_000, "16": 8_340,
            "18": 8_340, "22": 8_340, "24": 8_340, "25a": 9_000, "25d": 9_000, "33": 9_000, "34": 660, "35a": 660}
NR_FIXED = {"1a": 62_000, "1z": 62_000, "9": 62_000, "11a": 62_000, "11b": 62_000, "15": 62_000, "16": 8_560,
            "18": 8_560, "22": 8_560, "24": 8_560, "25a": 9_150, "25d": 9_150, "33": 9_150, "34": 590, "35a": 590}
AMEND = {"year": 2025, "original": {"form": "1040-NR", "filing_status": "single", "dual_status": False,
                                    "lines": NR_LINES},
         "corrected": {"form": "1040-NR", "filing_status": "single", "dual_status": False, "lines": NR_FIXED},
         "payments": {"refund_received": 660}}


def _call(name: str, args: dict):
    async def go():
        async with connect(mcp) as client:
            return await client.call_tool(name, args)

    return asyncio.run(go())


def _data(result) -> dict:
    assert result.isError is not True, result.content[0].text
    if result.structuredContent is not None:
        return result.structuredContent.get("result", result.structuredContent)
    return json.loads(result.content[0].text)


def test_first_year_choice_then_the_dual_status_return_through_calc():
    fyc = _data(_call("calc", {"op": "first_year_choice", "args": FYC}))
    assert (fyc["status"], fyc["elected"], fyc["residency_starting_date"]) == ("available", False, "2025-10-01")
    elected = _data(_call("calc", {"op": "first_year_choice", "args": {**FYC, "elect": True}}))
    assert elected["elected"] is True
    dual = _data(_call("calc", {"op": "dual_status_return", "args": {
        "year": 2025, "direction": "arrival", "change_date": "2025-10-01", "residency_basis": "first_year_choice",
        "filing_status": "single", "wages": WAGES, "first_year_choice": elected}}))
    assert dual["bottom_line"] == -5_240 and dual["return_document"]["label"] == "Dual Status Return"
    paid = _data(_call("file_and_pay", {"manifest": [{**dual["manifest_item"], "state": "TX"}]}))["returns"][0]
    assert any("PREPARED by calc op dual_status_return" in n for n in paid["notes"])
    refused = _call("calc", {"op": "dual_status_return", "args": {
        "year": 2025, "direction": "arrival", "change_date": "2025-10-01", "residency_basis": "first_year_choice",
        "filing_status": "single", "wages": WAGES, "first_year_choice": fyc}})
    assert refused.isError is True and "dual_status_return REFUSED" in refused.content[0].text


def test_amend_1040nr_through_calc_and_file_and_pay():
    out = _data(_call("calc", {"op": "amend_1040nr", "args": AMEND}))
    assert out["printable_1040x"].keys() == {"explanation"} and out["bottom_line"] == -70
    assert out["printable_corrected"]["values"]["special_processing.other_text"] == "Amended"
    paid = _data(_call("file_and_pay", {"manifest": [{**out["manifest_item"], "state": "TX"}]}))["returns"][0]
    assert "Austin" in paid["mailing_address"]
    refused = _call("calc", {"op": "amend_1040nr", "args": {**AMEND, "efile": True}})
    assert refused.isError is True and "No number is given here." in refused.content[0].text


def test_describe_serves_each_ops_notes():
    for op, needle in (("first_year_choice", "elect"), ("dual_status_return", "Dual Status"),
                       ("amend_1040nr", "review_only")):
        out = _data(_call("calc", {"op": "describe", "args": {"op": op}}))
        assert out["op"] == op and needle in out["args"] + out["text"], op


def test_taxfill_call_calc_runs_the_ops_from_a_shell(tmp_path):
    env = {**os.environ, "TAXFILL_WORKSPACE": str(tmp_path / "ws"), "TAXFILL_BLANKS_CACHE": str(tmp_path / "blanks")}
    for payload, key, want in (({"op": "amend_1040nr", "args": AMEND}, "bottom_line", -70),
                               ({"op": "first_year_choice", "args": FYC}, "status", "available")):
        proc = subprocess.run([sys.executable, "-m", "taxfill_mcp.cli", "call", "calc", "--stdin"],
                              input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=120)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)[key] == want
