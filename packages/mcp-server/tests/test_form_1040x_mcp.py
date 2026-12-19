"""calc form_1040x through the MCP tools and the `taxfill call` CLI (JX1, P-042).

The op is tested line by line in packages/core/tests/test_form_1040x.py and its verify checks in
test_amended_verify.py; this file holds the wiring: `calc` dispatches the op and returns clean JSON over the SDK's
in-memory client, `calc(op="describe")` serves its notes, a refusal comes back as the tool's error result with its
"REFUSED" text unchanged, the result's `manifest_item` is a valid file_and_pay / filing_summary item, and the
`taxfill call calc` gateway returns the same result from a shell. Every name and amount is fictitious.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

from mcp.shared.memory import create_connected_server_and_client_session as connect

from taxfill_mcp.server import mcp

NO_NUMBER = "No number is given here."

# TY2025, single: a Form 1099-INT of 1,800 left off the original (refund 2,245, received in full).
ORIGINAL = {"form": "1040", "filing_status": "single", "dual_status": False, "lines": {
    "11a": 64_000, "12e": 15_750, "15": 48_250, "18": 5_555, "22": 5_555, "24": 5_555, "25d": 7_800, "33": 7_800,
    "34": 2_245, "35a": 2_245}}
CORRECTED = {"form": "1040", "filing_status": "single", "dual_status": False, "lines": {
    "11a": 65_800, "12e": 15_750, "15": 50_050, "18": 5_931, "22": 5_931, "24": 5_931, "25d": 7_800, "33": 7_800}}
ARGS = {"year": 2025, "original": ORIGINAL, "corrected": CORRECTED, "payments": {"refund_received": 2_245}}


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


def test_calc_dispatches_form_1040x_and_returns_its_lines():
    out = _data(_call("calc", {"op": "form_1040x", "args": ARGS}))
    lines = out["lines"]
    assert (lines["1.original"], lines["1.net_change"], lines["1"]) == (64_000, 1_800, 65_800)
    # 17 = 7,800; 18 = the original overpayment 2,245; 19 = 5,555; 20 = 5,931 - 5,555 = 376 owed.
    assert (lines["17"], lines["18"], lines["19"], lines["20"]) == (7_800, 2_245, 5_555, 376)
    assert out["bottom_line"] == -376 and "provisional" not in out
    assert out["manifest_item"] == {"form": "1040-X", "tax_year": 2025, "bottom_line": -376, "amended": True,
                                    "attached_forms": ["1040"]}
    assert out["inputs"]["year"] == 2025 and out["independent"]["20"] == 376


def test_the_manifest_item_goes_to_file_and_pay_and_filing_summary():
    item = {**_data(_call("calc", {"op": "form_1040x", "args": ARGS}))["manifest_item"], "state": "TN"}
    paid = _data(_call("file_and_pay", {"manifest": [item]}))["returns"][0]
    assert paid["mailing_address"].endswith("Kansas City, MO 64999-0052")
    assert any("21 calendar days from the date of notice and demand" in p for p in paid["payment"])
    summary = _data(_call("filing_summary", {"manifest": [item]}))["items"][0]
    assert summary["headline"] == "Federal 2025, amended (Form 1040-X): you owe $376 more"


def test_describe_serves_the_ops_notes():
    out = _data(_call("calc", {"op": "describe", "args": {"op": "form_1040x"}}))
    assert out["op"] == "form_1040x" and out["args"].startswith("{year, original: {form, filing_status, dual_status")
    assert "REFUSES, with no number" in out["text"] and "previously_adjusted" in out["text"]


def test_a_refusal_passes_through_unchanged():
    nr = {**ARGS, "original": {**ORIGINAL, "form": "1040-NR"}, "corrected": {**CORRECTED, "form": "1040-NR"}}
    result = _call("calc", {"op": "form_1040x", "args": nr})
    assert result.isError is True
    text = result.content[0].text
    assert "form_1040x REFUSED" in text and NO_NUMBER in text and "takes args" not in text
    assert "Don't enter any other information on page 1" in text
    missing = _call("calc", {"op": "form_1040x", "args": {**ARGS, "corrected": {
        k: v for k, v in CORRECTED.items() if k != "dual_status"}}})
    assert missing.isError is True and "dual_status" in missing.content[0].text
    wrong = _call("calc", {"op": "form_1040x", "args": {**ARGS, "amended_year": 2025}})
    assert wrong.isError is True and "takes args {year, original:" in wrong.content[0].text


def test_taxfill_call_calc_runs_the_op_from_a_shell(tmp_path):
    env = {**os.environ, "TAXFILL_WORKSPACE": str(tmp_path / "ws"), "TAXFILL_BLANKS_CACHE": str(tmp_path / "blanks")}
    proc = subprocess.run(
        [sys.executable, "-m", "taxfill_mcp.cli", "call", "calc", "--stdin"],
        input=json.dumps({"op": "form_1040x", "args": ARGS}), capture_output=True, text=True, env=env, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["bottom_line"] == -376 and out["lines"]["20"] == 376
    refused = subprocess.run(
        [sys.executable, "-m", "taxfill_mcp.cli", "call", "calc", json.dumps({"op": "form_1040x", "args": {
            **ARGS, "year": 2026}})], capture_output=True, text=True, env=env, timeout=120,
    )
    assert refused.returncode == 1 and "REFUSED" in refused.stderr and NO_NUMBER in refused.stderr
