"""calc form_8949, schedule_b and schedule_d through the MCP tools, as an agent calls them (Phase K P1-09b).

Walkthrough finding P1-09: the Schedule B and Schedule D totals were the agent's own arithmetic. The three ops are
tested line by line in packages/core/tests (test_form_8949_p109.py, test_schedule_b_p109.py,
test_schedule_d_p109.py); this file holds the MCP wiring: each op is dispatched by `calc` and comes back as clean
JSON over the SDK's in-memory client, a TY2026 result carries the `provisional` stamp and a TY2025 one does not, a
refusal comes back as the tool's error result with its "REFUSED" text, and verify_filing ties the chain together
(TY2025 passes; TY2026, a planning-only year, is refused at the MCP layer, which has no rehearsal switch).

Inputs are the acceptance cases S1, S2 and S3 of docs/dev/P1-09-INVESTMENT.md. Every name and number is fictitious;
the name is the [NAME] placeholder and the SSN a never-issued 9xx-area number.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from mcp.shared.memory import create_connected_server_and_client_session as connect

from taxfill_core.datadir import formpacks_dir
from taxfill_core.fetch import cached_blank_path
from taxfill_core.schemas.formpack import load_pack
from taxfill_mcp.server import mcp

MFS = "married_filing_separately"
# Form 8949's identifying-number field is digits-only (format ssn_digits_only), so an "[SSN]" placeholder writes
# nothing there and verify_filing's identity check fails on the blank. The number is a never-issued 9xx-area one,
# written digits-only as in the core tests (a dashed one also verifies: the identity check compares an SSN line by
# its 9 digits, since the sched_b / sched_d packs write it as typed and Form 8949 digits-only).
IDENTITY = {"name": "[NAME]", "identifying_number": "999881234"}
NO_NUMBER = "No number is given here."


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


def _calc(op: str, args: dict) -> dict:
    return _data(_call("calc", {"op": op, "args": args}))


def _error_text(op: str, args: dict) -> str:
    result = _call("calc", {"op": op, "args": args})
    assert result.isError is True, f"calc {op} should have refused"
    return result.content[0].text


# ── acceptance case S2 (TY2025, married filing separately) ────────────────────────────────────────────────────────


def _lot(tid: str, acquired: str, proceeds, basis, *, sold: str = "2025-08-15", desc: str = "10 sh SAME",
         reported_on: str = "1099-B", basis_reported: bool = True, **extra) -> dict:
    tx = {"id": tid, "source": f"Fictional Brokerage 1099-B, acct ..0001, {tid}", "description": desc,
          "date_acquired": acquired, "date_sold": sold, "proceeds": proceeds, "cost_basis": basis,
          "reported_on": reported_on}
    if reported_on != "none":
        tx["basis_reported_to_irs"] = basis_reported
    tx.update(extra)
    return tx


def s2_transactions() -> list[dict]:
    """S2 as tabled: T3-T14 on Form 8949 box A, so T5-T14 opt out of Exception 1 row by row (lead decision D1)."""
    txs = [_lot("T1", "2025-01-10", "5,000.40", "4800.10", sold="2025-03-05", desc="50 sh FICT"),
           _lot("T2", "2025-02-01", "1000.00", "1500.00", sold="2025-06-30", desc="20 sh EXMP")]
    for k in range(3, 15):
        tx = _lot(f"T{k}", f"2025-02-{k:02d}", "900.00", "1000.00")
        if k in (3, 4):
            tx["adjustments"] = [{"code": "W", "amount": 100}]
        else:
            tx["exception_1"] = False
        txs.append(tx)
    txs += [_lot("T15", "2024-08-14", "900.00", "700.00"),
            _lot("T16", "2024-08-15", "900.00", "1000.00", reported_term="short"),
            _lot("T17", "VARIOUS", "3000.00", "9000.00", sold="2025-11-20", desc="100 sh OLDCO", basis_reported=False,
                 term="long"),
            _lot("T18", "2010-05-01", "500.00", 0, sold="2025-12-01", desc="Gifted shares ZERO", reported_on="none",
                 source="Gift letter from a fictional donor")]
    return txs


def s2_schedule_d_args(f8949: dict) -> dict:
    return {"year": 2025, "filing_status": MFS, "qof_disposed": False, **f8949["schedule_d_input"],
            "capital_gain_distributions": [{"amount": "300.00", "source": "Fictional Index Fund 1099-DIV 2025, box 2a"}],
            "carryover": {"short_term": 500, "long_term": 0,
                          "source": "2024 Capital Loss Carryover Worksheet, lines 8 and 13"},
            "has_qualified_dividends": False, "taxable_income_before_capital_loss": 40_000}


def test_form_8949_s2_comes_back_as_pages_copies_and_schedule_d_input():
    out = _calc("form_8949", {"year": 2025, "transactions": s2_transactions()})
    assert "provisional" not in out
    assert out["rows_per_page"] == 11
    pages = [(p["part"], p["box"], p["page_of_box"], p["form_key"], p["totals"]) for p in out["pages"]]
    assert pages == [
        ("I", "A", 1, "f8949", {"d": 9_900, "e": 11_000, "g": 200, "h": -900}),
        ("I", "A", 2, "f8949_2", {"d": 900, "e": 1_000, "g": 0, "h": -100}),
        ("II", "E", 1, "f8949", {"d": 3_000, "e": 9_000, "g": 0, "h": -6_000}),
        ("II", "F", 1, "f8949_2", {"d": 500, "e": 0, "g": 0, "h": 500}),
    ]
    copies = {c["form_key"]: c for c in out["copies"]}
    assert [(k, c["short_term_box"], c["long_term_box"]) for k, c in copies.items()] == [
        ("f8949", "A", "E"), ("f8949_2", "A", "F")]
    for copy in copies.values():          # fill-ready: the pack's keys, and verify's recompute keyed the same way
        assert copy["lines"] and copy["independent"]
        assert set(copy["independent"]) <= set(copy["lines"])
    assert copies["f8949"]["lines"]["short_term.box.a"] is True
    assert copies["f8949"]["independent"]["short_term.2.g"] == 200
    assert sorted(out["exception_1_ids"]) == ["T1", "T15", "T16", "T2"]
    direct = out["schedule_d_input"]["direct"]
    assert (direct["1a"]["d"], direct["1a"]["e"]) == (6_900, 7_300) and (direct["8a"]["d"], direct["8a"]["e"]) == (900, 700)
    assert any(x.startswith("T18: cost basis 0") for x in out["confirm"])   # the explicit zero basis is confirmed
    assert any("add name and identifying_number" in x for x in out["confirm"])


def test_schedule_d_s2_takes_form_8949s_schedule_d_input_as_is():
    f8949 = _calc("form_8949", {"year": 2025, "transactions": s2_transactions()})
    out = _calc("schedule_d", s2_schedule_d_args(f8949))
    assert "provisional" not in out
    lines = out["lines"]
    assert (lines["1a.d"], lines["1a.e"], lines["1a.h"]) == (6_900, 7_300, -400)
    assert (lines["1b.d"], lines["1b.e"], lines["1b.g"], lines["1b.h"]) == (10_800, 12_000, 200, -1_000)
    assert (lines["6"], lines["7"]) == (500, -1_900)
    assert (lines["8a.h"], lines["9.h"], lines["10.h"], lines["13"]) == (200, -6_000, 500, 300)
    assert (lines["15"], lines["16"], lines["21"]) == (-5_000, -6_900, 1_500)      # line 21 entered positive (MFS cap)
    assert lines["22.no"] is True and lines["qof.no"] is True
    assert out["destinations"] == {"f1040.capital_gain": -1_500}
    assert set(out["independent"]) <= set(lines)
    carry = out["carryover_to_next_year"]
    assert (carry["to_year"], carry["short_term"], carry["long_term"]) == (2026, 400, 5_000)
    assert out["tax_computation"]["worksheet"] is None
    # The 2025 -> 2026 worksheet was read only on the DRAFT 2026 instructions: the result says so (decision D3).
    assert any("DRAFT" in x and "2026" in x for x in out["confirm"])


# ── acceptance case S1 (Schedule B, TY2025, single) ───────────────────────────────────────────────────────────────

S1_INTEREST = [
    {"payer": "First Fictional Bank", "amount": "1,234.56", "source": "First Fictional Bank 1099-INT 2025, box 1"},
    {"payer": "Example Credit Union", "amount": 89.50, "source": "Example Credit Union 1099-INT 2025, box 1"},
    {"payer": "Treasury Direct (fictional, series EE redeemed)", "amount": "400.00",
     "source": "Treasury Direct (fictional) 1099-INT 2025, box 3"},
] + [{"payer": f"Sample Bank {i:02d}", "amount": "10.00", "source": f"Sample Bank {i:02d} 1099-INT 2025, box 1"}
     for i in range(1, 15)]
S1 = {
    "year": 2025, "filing_status": "single", "interest": S1_INTEREST,
    "interest_adjustments": [
        {"kind": "nominee", "amount": "200.00", "payer": "First Fictional Bank",
         "source": "First Fictional Bank 1099-INT 2025: part held for a fictional sibling"},
        {"kind": "accrued_interest", "amount": "34.49", "source": "Fictional trade confirmation, accrued interest paid"},
    ],
    "excludable_savings_bond_interest": 150,
    "tax_exempt_interest": [{"payer": "Fictional Muni Fund", "amount": "300.00",
                             "source": "Fictional Muni Fund 1099-INT 2025, box 8"}],
    "tax_exempt_adjustments": [{"kind": "bond_premium", "amount": "20.00",
                                "source": "Fictional Muni Fund 1099-INT 2025, box 13"}],
    "dividends": [
        {"payer": "Fictional Index Fund", "amount": "1500.75", "qualified": "1200.00",
         "source": "Fictional Index Fund 1099-DIV 2025"},
        {"payer": "Sample REIT", "amount": "250.25", "qualified": 0, "source": "Sample REIT 1099-DIV 2025"},
        {"payer": "Example Co", "amount": "99.50", "qualified": "99.50", "source": "Example Co 1099-DIV 2025"},
    ],
    "foreign_accounts": {"has_interest_or_signature_authority": True, "fincen_114_required": True,
                         "countries": ["Canada"]},
    "foreign_trust": False,
}


def test_schedule_b_s1_comes_back_with_lines_statements_and_destinations():
    out = _calc("schedule_b", S1)
    assert "provisional" not in out
    lines = out["lines"]
    assert (lines["2"], lines["3"], lines["4"], lines["6"]) == (1_631, 150, 1_481, 1_851)
    assert lines["interest_11.payer"] == "See attached statement" and lines["interest_11.amount"] == 70
    assert (lines["interest_12.payer"], lines["interest_12.amount"]) == ("Subtotal", 1_865)
    assert (lines["interest_13.payer"], lines["interest_13.amount"]) == ("Nominee Distribution", -200)
    assert lines["7a.yes"] is True and lines["7a.fincen.yes"] is True and lines["7b"] == "Canada"
    assert lines["8.no"] is True
    assert out["destinations"] == {"f1040.taxable_interest": 1_481, "f1040.ordinary_dividends": 1_851,
                                   "f1040.tax_exempt_interest": 280, "f1040.qualified_dividends": 1_300}
    [statement] = out["statements"]
    assert statement["line"] == "1" and statement["total"] == 70 and len(statement["rows"]) == 7
    assert statement["text"].startswith("[NAME]")
    assert set(out["independent"]) <= set(lines)
    assert out["schedule_b_required"] is True and out["part_iii_required"] is True


# ── TY2026: projection-grade, stamped ─────────────────────────────────────────────────────────────────────────────

U1 = {"id": "U1", "source": "Fictional Brokerage 1099-B 2026, acct ..0001, U1", "description": "10 sh SAME",
      "date_acquired": "2023-05-01", "date_sold": "2026-03-02", "proceeds": 2_000, "cost_basis": 1_200,
      "reported_on": "1099-B", "basis_reported_to_irs": True}


def _s3_args(**over) -> dict:
    """S3: S2's carryover into a 2026 single return with one box D lot (2,000 / 1,200). The 2025 result's
    carryover_to_next_year goes back in as `carryover` exactly as the JSON came back."""
    s2 = _calc("schedule_d", s2_schedule_d_args(_calc("form_8949", {"year": 2025, "transactions": s2_transactions()})))
    args = {"year": 2026, "filing_status": "single", "qof_disposed": False,
            "direct": {"8a": {"d": 2_000, "e": 1_200, "transaction_ids": ["U1"]}},
            "carryover": s2["carryover_to_next_year"],
            "has_qualified_dividends": False}
    args.update(over)
    return args


def test_s3_a_2026_schedule_d_carries_the_provisional_stamp():
    out = _calc("schedule_d", _s3_args())
    lines = out["lines"]
    assert (lines["6"], lines["7"], lines["8a.h"], lines["14"], lines["15"], lines["16"], lines["21"]) == (
        400, -400, 800, 5_000, -4_200, -4_600, 3_000)
    assert out["destinations"] == {"f1040.capital_gain": -3_000}
    assert out["provisional"]["status"] == "planning_only"
    assert "PROJECTION-GRADE ONLY" in out["provisional"]["meaning"]
    assert any("Form 8949 for 2026 is only a DRAFT" in x for x in out["confirm"])
    # The carryover passed straight back names its own provenance: last year's result and its worksheet basis.
    assert out["sources"]["6"] == out["sources"]["14"]
    assert out["sources"]["6"][0].startswith("calc schedule_d carryover_to_next_year from TY2025: ")


def test_a_carryover_for_another_year_or_a_page_from_another_year_is_refused_over_mcp():
    f8949 = _calc("form_8949", {"year": 2025, "transactions": s2_transactions()})
    assert {p["year"] for p in f8949["schedule_d_input"]["form_8949_pages"]} == {2025}
    s2 = _calc("schedule_d", s2_schedule_d_args(f8949))
    # S2's carryover (to_year 2026) on a 2025 return, and S2's 2025 pages on a 2026 return.
    text = _error_text("schedule_d", {**s2_schedule_d_args(f8949), "carryover": s2["carryover_to_next_year"]})
    assert "carryover is a carryover_to_next_year for TY2026" in text and "wrong year" in text and NO_NUMBER in text
    text = _error_text("schedule_d", {**_s3_args(), "form_8949_pages": f8949["schedule_d_input"]["form_8949_pages"],
                                      "direct": None})
    assert "is a TY2025 Form 8949 page on a TY2026 Schedule D" in text and NO_NUMBER in text


def test_s3_the_2027_carryover_is_worked_once_2026_is_a_verified_revision():
    # Decision D3: the 2026 face is final, so the worksheet runs for a 2026 loss (1 = 17,000; 4 = 3,000; 5 = 400;
    # 8 = 0; 9 = 4,200; 11 = 2,600; 13 = 1,600), its citation saying the 2027 instructions are not published.
    out = _calc("schedule_d", _s3_args(taxable_income_before_capital_loss=20_000))
    carry = out["carryover_to_next_year"]
    assert (carry["to_year"], carry["short_term"], carry["long_term"]) == (2027, 0, 1_600)
    [worksheet] = [c["source"] for c in out["citations"]
                   if c["source"].startswith("Schedule D (Form 1040) (2026): ") and "Carryover Worksheet" in c["source"]]
    assert "2027 instructions, which had not published" in worksheet and "RE-VERIFY" in worksheet
    assert "the 2026 instructions only as the IRS DRAFT" in worksheet


@pytest.mark.parametrize("op, args", [
    ("form_8949", {"year": 2026, "transactions": [U1]}),
    ("schedule_b", {**S1, "year": 2026, "interest": S1_INTEREST[:2], "interest_adjustments": None,
                    "excludable_savings_bond_interest": None}),
])
def test_a_2026_call_is_stamped_and_the_same_call_for_2025_is_not(op, args):
    stamped = _calc(op, args)
    assert stamped["provisional"]["status"] == "planning_only"
    plain = _calc(op, {**args, "year": 2025, **({"transactions": [{**U1, "date_sold": "2025-03-02"}]}
                                               if op == "form_8949" else {})})
    assert "provisional" not in plain


# ── refusals travel as the tool's error result ────────────────────────────────────────────────────────────────────


def test_each_ops_refusal_is_a_tool_error_with_its_refused_text():
    no_basis = [{k: v for k, v in tx.items() if k != "cost_basis"} if tx["id"] == "T17" else tx
                for tx in s2_transactions()]
    text = _error_text("form_8949", {"year": 2025, "transactions": no_basis})
    assert "form_8949 REFUSED" in text and "T17" in text and NO_NUMBER in text
    text = _error_text("schedule_b", {k: v for k, v in S1.items() if k != "foreign_accounts"})
    assert "schedule_b REFUSED" in text and "foreign_accounts" in text and NO_NUMBER in text
    args = s2_schedule_d_args(_calc("form_8949", {"year": 2025, "transactions": s2_transactions()}))
    del args["qof_disposed"]
    text = _error_text("schedule_d", args)
    assert "schedule_d REFUSED" in text and "qof_disposed" in text and NO_NUMBER in text


@pytest.mark.parametrize("op, args, name", [
    ("form_8949", {"year": 2025, "transactions": [{**U1, "date_sold": "2025-03-02", "proceeds": "1.234,56"}]},
     "proceeds"),
    ("schedule_b", {**S1, "interest": [{**S1_INTEREST[0], "amount": "1.234,56"}], "interest_adjustments": None},
     "interest[0].amount"),
    ("schedule_d", {"year": 2025, "filing_status": "single", "qof_disposed": False, "form_4952_filed": False,
                    "direct": {"8a": {"d": "1.234,56", "e": 0, "transaction_ids": ["U1"]}}}, "direct['8a'].d"),
])
def test_an_amount_string_with_a_second_reading_is_a_tool_error_in_each_op(op, args, name):
    # '1.234,56' (a decimal comma) would read as 1.23456 or 1,234.56: each op refuses it, naming the field.
    text = _error_text(op, args)
    assert (f"{name} is not a well-formed amount: '1.234,56' (digits, optional comma thousands groups, a dot before "
            f"cents, e.g. 1,234.56)") in text


def test_a_tacked_holding_period_over_mcp_and_the_box_2_mismatch_it_answers():
    # A wash-sale replacement bought 2025-03-20 and sold 2025-11-14, box 2 long: refused on the dates alone, long-term
    # with holding_period_start (the old shares' 641 days counted back), Part II, no code T, both keys echoed.
    lot = {**U1, "id": "WS2", "source": "Fictional Brokerage 1099-B 2025, acct ..0001, WS2",
           "date_acquired": "2025-03-20", "date_sold": "2025-11-14", "proceeds": "1500.00", "cost_basis": "1200.00",
           "reported_term": "long", "exception_1": False}
    text = _error_text("form_8949", {"year": 2025, "transactions": [lot]})
    assert "reported_term says long-term" in text and "holding_period_start" in text and 'term "short"' in text
    out = _calc("form_8949", {"year": 2025, "transactions": [
        {**lot, "holding_period_start": "2023-06-18",
         "holding_period_basis": "wash-sale replacement for 10 sh SAME bought 2023-06-01, sold 2025-03-03"}]})
    [tx] = out["transactions"]
    assert (tx["term"], tx["box"], tx["codes"]) == ("long", "D", "")
    assert out["copies"][0]["lines"]["long_term.1.row01.b"] == "03/20/2025"
    assert out["inputs"]["transactions"][0]["holding_period_start"] == "2023-06-18"
    assert any(x.startswith("WS2: the holding period runs from holding_period_start 2023-06-18") and "wash sale" in x
               for x in out["confirm"])


def test_a_wrong_argument_names_the_ops_argument_list():
    text = _error_text("schedule_d", {"year": 2025, "filing_status": "single", "qof": False})
    assert "unexpected keyword argument 'qof'" in text and "takes args {year, filing_status, qof_disposed" in text


@pytest.mark.parametrize("op, words", [
    ("form_8949", ("exception_1", "allow_identical", "schedule_d_input", "copies", "REFUSES", "holding_period_start",
                   "holding_period_basis", "well-formed")),
    ("schedule_b", ("foreign_accounts", "foreign_trust", "statements", "destinations", "REFUSES",
                    "savings_bond_previously_reported", "frozen_deposits", "well-formed")),
    ("schedule_d", ("qof_disposed", "form_8949_pages", "carryover_to_next_year", "POSITIVE", "REFUSES", "year?",
                    "well-formed")),
])
def test_describe_gives_each_ops_arguments_and_notes(op, words):
    out = _calc("describe", {"op": op})
    assert out["op"] == op and out["args"].startswith("{year")
    assert all(w in out["text"] for w in words), [w for w in words if w not in out["text"]]


# ── verify_filing: the chain over MCP ─────────────────────────────────────────────────────────────────────────────


def _blank(form: str, year: int) -> Path:
    pack = load_pack(formpacks_dir() / "federal" / str(year) / form / "pack.yaml")
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} {form} blank is not cached (fetch_blank warms it); this file never downloads")
    return path


def test_verify_filing_passes_the_2025_s2_chain_with_every_form_8949_copy_as_its_own_item(tmp_path):
    for form in ("f8949", "sched_d"):
        _blank(form, 2025)
    f8949 = _calc("form_8949", {"year": 2025, "transactions": s2_transactions()})
    sched_d = _calc("schedule_d", s2_schedule_d_args(f8949))
    items, independent = [], {}
    for copy in f8949["copies"]:
        out = str(tmp_path / f"{copy['form_key']}.pdf")
        _data(_call("fill_form", {"form": "f8949", "year": 2025, "values": {**IDENTITY, **copy["lines"]},
                                  "out_path": out}))
        items.append({"form": "f8949", "year": 2025, "pdf_path": out, "form_key": copy["form_key"]})
        independent[copy["form_key"]] = copy["independent"]
    out = str(tmp_path / "sched_d.pdf")
    _data(_call("fill_form", {"form": "sched_d", "year": 2025, "values": {**IDENTITY, **sched_d["lines"]},
                              "out_path": out}))
    items.append({"form": "sched_d", "year": 2025, "pdf_path": out})
    independent["sched_d"] = sched_d["independent"]

    report = _data(_call("verify_filing", {"items": items, "independent": independent}))
    sections = report["sections"]
    assert report["ok"] is True, {k: v["failures"] for k, v in sections.items() if v.get("failures")}
    assert sections["recompute"]["checked"] > 0 and sections["recompute"]["failed"] == 0
    assert sections["cross_form"]["checked"] > 0 and sections["cross_form"]["failed"] == 0
    # No Form 1040 in this filing: its capital gain line is not checked, and the report says so.
    assert any(s.startswith("sched_d") for s in sections["cross_form"].get("skipped", []))

    # A Schedule D figured without the second copy's page no longer ties to the Form 8949 items.
    short = {**s2_schedule_d_args(f8949)}
    short["form_8949_pages"] = [p for p in short["form_8949_pages"] if "T14" not in p["transaction_ids"]]
    wrong = _calc("schedule_d", short)
    out = str(tmp_path / "sched_d_short.pdf")
    _data(_call("fill_form", {"form": "sched_d", "year": 2025, "values": {**IDENTITY, **wrong["lines"]},
                              "out_path": out}))
    bad = _data(_call("verify_filing", {"items": [*items[:-1], {"form": "sched_d", "year": 2025, "pdf_path": out}]}))
    assert bad["ok"] is False
    assert any("1b" in f for f in bad["sections"]["cross_form"]["failures"])


def test_verify_filing_refuses_a_2026_investment_filing_outside_rehearsal(tmp_path):
    from taxfill_core.filler import fill_form as core_fill  # noqa: PLC0415
    from taxfill_core.verify import FilingItem, verify_filing as core_verify_filing  # noqa: PLC0415

    f8949 = _calc("form_8949", {"year": 2026, "transactions": [U1], "exception_1": False})
    [copy] = f8949["copies"]
    sched_d = _calc("schedule_d", _s3_args(form_8949_pages=f8949["schedule_d_input"]["form_8949_pages"], direct=None))
    assert f8949["provisional"]["status"] == sched_d["provisional"]["status"] == "planning_only"
    # fill_form refuses 2026 at the MCP layer as well, so the PDFs are written as a rehearsal through the core.
    filled = []
    for form, values in (("f8949", copy["lines"]), ("sched_d", sched_d["lines"])):
        pack = load_pack(formpacks_dir() / "federal" / "2026" / form / "pack.yaml")
        out = tmp_path / f"{form}_2026.pdf"
        core_fill(pack, {**IDENTITY, **values}, _blank(form, 2026), out, rehearsal=True)
        filled.append((form, pack, out))
    items = [{"form": form, "year": 2026, "pdf_path": str(out)} for form, _, out in filled]
    independent = {"f8949": copy["independent"], "sched_d": sched_d["independent"]}

    result = _call("verify_filing", {"items": items, "independent": independent})
    assert result.isError is True
    text = result.content[0].text
    assert "refusing to verify a filing" in text and "'planning_only'" in text and "PROJECTIONS only" in text

    # The same PDFs verify as a rehearsal in the core (never offered over MCP): the refusal is the year's gate.
    report = core_verify_filing([FilingItem(form_key=form, pack=pack, pdf_path=out, values={})
                                 for form, pack, out in filled], independent=independent, rehearsal=True)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping,
                                      report.checkboxes, report.identity, report.cross_form)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails
