"""P1-09b (P-041): calc op schedule_b, Schedule B (Form 1040) for TY2023-2026.

Every expected figure is worked by hand from the printed Schedule B lines ("Add the amounts on line 1", "Subtract line
3 from line 2", "Add the amounts on line 5") and the Instructions for Schedule B (quoted in taxfill_core/schedule_b.py).
All names, payers and numbers are fictitious.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from decimal import Decimal
from pathlib import Path

import pytest

from taxfill_core import schedule_b as sb_module
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.knowledge import form_line
from taxfill_core.schedule_b import schedule_b
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import relations, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
YEARS = (2023, 2024, 2025, 2026)
PACKS = {y: load_pack(REPO_ROOT / f"formpacks/federal/{y}/sched_b/pack.yaml") for y in YEARS}
NO_FOREIGN = {"has_interest_or_signature_authority": False}

# ── acceptance case S1 (docs/dev/P1-09-INVESTMENT.md) ─────────────────────────────────────────────────────────────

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


def _call(**changes):
    return schedule_b(**{**S1, **changes})


def test_s1_every_number_in_the_acceptance_table():
    r = schedule_b(**S1)
    lines = r.lines
    # Row capacity 14 (the 2025 pack); 3 subtotal-block rows (Subtotal + 2 kinds) leave 11, so 17 payers do not fit:
    # rows 1-10 are payers, row 11 "See attached statement".
    rows = [(lines[f"interest_{n}.payer"], lines[f"interest_{n}.amount"]) for n in range(1, 15)]
    assert rows == [
        ("First Fictional Bank", 1_235),                              # 1,234.56 -> 1,235 (rounded on its own)
        ("Example Credit Union", 90),                                 # 89.50 -> 90 (half rounds away from zero)
        ("Treasury Direct (fictional, series EE redeemed)", 400),
        *[(f"Sample Bank {i:02d}", 10) for i in range(1, 8)],         # seven of the ten-dollar banks
        ("See attached statement", 70),                               # Sample Bank 08-14: 7 x 10
        ("Subtotal", 1_865),                                          # 1,235 + 90 + 400 + 70 + 70
        ("Nominee Distribution", -200),
        ("Accrued Interest", -34),                                    # 34.49 -> 34
    ]
    (stmt,) = r.statements
    assert (stmt.line, stmt.face_row, stmt.total) == ("1", "interest_11.payer", 70)
    assert [(row.text, row.amount) for row in stmt.rows] == [(f"Sample Bank {i:02d}", 10) for i in range(8, 15)]
    assert [row.source for row in stmt.rows] == [f"Sample Bank {i:02d} 1099-INT 2025, box 1" for i in range(8, 15)]
    assert stmt.text.startswith("[NAME]  [SSN]\nSchedule B (Form 1040) 2025\nPart I, line 1 (continued)")
    assert "Sample Bank 14    $10" in stmt.text and stmt.text.endswith("$70")
    # 2 = 1,865 - 200 - 34 = 1,631; 3 = 150; 4 = 1,631 - 150 = 1,481.
    assert (lines["2"], lines["3"], lines["4"]) == (1_631, 150, 1_481)
    # 5: 1,500.75 -> 1,501; 250.25 -> 250; 99.50 -> 100. 6 = 1,851.
    assert [(lines[f"dividend_{n}.payer"], lines[f"dividend_{n}.amount"]) for n in (1, 2, 3)] == [
        ("Fictional Index Fund", 1_501), ("Sample REIT", 250), ("Example Co", 100)]
    assert "dividend_4.payer" not in lines and lines["6"] == 1_851
    # Part III: Yes / Yes / Canada / No.
    assert (lines["7a.yes"], lines["7a.no"], lines["7a.fincen.yes"], lines["7a.fincen.no"]) == (True, False, True, False)
    assert (lines["7b"], lines["8.yes"], lines["8.no"]) == ("Canada", False, True)
    assert "7b.continued" not in lines
    # Form 1040: 2a = 300.00 - 20.00 = 280 (never on Schedule B); 3a = 1,200.00 + 0 + 99.50 = 1,299.50 -> 1,300.
    assert r.destinations == {"f1040.taxable_interest": 1_481, "f1040.ordinary_dividends": 1_851,
                              "f1040.tax_exempt_interest": 280, "f1040.qualified_dividends": 1_300}
    assert (r.taxable_interest, r.ordinary_dividends, r.tax_exempt_interest, r.qualified_dividends) == (
        1_481, 1_851, 280, 1_300)
    assert not any(v == 280 for k, v in lines.items() if not isinstance(v, bool))
    assert r.independent == {k: v for k, v in lines.items() if isinstance(v, int) and not isinstance(v, bool)}
    assert {"interest_14.amount", "dividend_3.amount", "2", "3", "4", "6"} <= set(r.independent)
    assert r.schedule_b_required and r.part_iii_required
    assert r.rows_per_part == {"interest": 14, "dividends": 15}
    # The pack's own relation, the only one the grammar can state: 4 == 2 - 3.
    checks = relations(PACKS[2025], {k: v for k, v in lines.items() if k in ("2", "3", "4", "6")})
    assert [c.relation for c in checks if c.status == "PASS"] == ["4 == 2 - 3"]


def test_s1_sources_are_carried_through():
    r = schedule_b(**S1)
    assert r.sources["interest_11.amount"] == [f"Sample Bank {i:02d} 1099-INT 2025, box 1" for i in range(8, 15)]
    assert r.sources["interest_13.amount"] == ["First Fictional Bank 1099-INT 2025: part held for a fictional sibling"]
    assert len(r.sources["interest_12.amount"]) == 17
    assert r.sources["f1040.tax_exempt_interest"] == ["Fictional Muni Fund 1099-INT 2025, box 8",
                                                     "Fictional Muni Fund 1099-INT 2025, box 13"]
    assert r.sources["f1040.qualified_dividends"] == ["Fictional Index Fund 1099-DIV 2025", "Example Co 1099-DIV 2025"]
    assert r.sources["3"] == ["Form 8815"]
    assert [row["source"] for row in r.inputs["interest"]][:2] == [S1_INTEREST[0]["source"], S1_INTEREST[1]["source"]]


def test_s1_work_and_citations_name_the_years_lines():
    r = schedule_b(**S1)
    assert f"line 4 = $1,481, to Form 1040 or 1040-SR, line {form_line(2025, 'f1040.taxable_interest')}" in r.work
    assert "$1,299.50, added with cents and rounded once: $1,300 on Form 1040 line 3a" in r.work
    assert "Tax-exempt interest $300.00 less amortized premium $20.00 = $280 on Form 1040 line 2a" in r.work
    urls = [c.url for c in r.citations]
    assert "https://www.irs.gov/pub/irs-prior/f1040sb--2025.pdf" in urls
    assert "https://www.irs.gov/pub/irs-prior/i1040sb--2025.pdf" in urls
    assert "https://www.irs.gov/pub/irs-prior/f8815--2025.pdf" in urls
    assert r.citation.url == "https://www.irs.gov/pub/irs-prior/i1040sb--2025.pdf"


# ── layout without overflow, rounding ─────────────────────────────────────────────────────────────────────────────


def test_no_overflow_no_subtractions():
    r = schedule_b(
        year=2024,
        interest=[{"payer": f"Fictional Savings {i}", "amount": f"{i}00.40", "source": f"FS{i} 1099-INT"}
                  for i in range(1, 15)],
        foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # 14 payers fill the 14 rows exactly: 100.40 -> 100, ..., 1,400.40 -> 1,400. Line 2 = 100 x (1 + ... + 14) = 10,500.
    assert [r.lines[f"interest_{n}.amount"] for n in range(1, 15)] == [100 * n for n in range(1, 15)]
    assert r.lines["interest_14.payer"] == "Fictional Savings 14"
    assert r.statements == [] and (r.lines["2"], r.lines["4"]) == (10_500, 10_500) and "3" not in r.lines
    assert not any(k.startswith("dividend_") or k == "6" for k in r.lines)
    assert "7a.fincen.yes" not in r.lines and "7b" not in r.lines
    assert r.destinations["f1040.ordinary_dividends"] == 0
    checks = relations(PACKS[2024], {"2": r.lines["2"], "4": r.lines["4"]})
    assert all(c.status == "PASS" for c in checks)


def test_one_payer_too_many_goes_to_a_statement_of_two():
    r = schedule_b(
        year=2025,
        interest=[{"payer": f"Fictional Savings {i}", "amount": 10, "source": f"FS{i}"} for i in range(1, 16)],
        foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # 15 payers, no subtractions: 13 rows, row 14 "See attached statement" for payers 14 and 15 (20).
    assert r.lines["interest_13.payer"] == "Fictional Savings 13"
    assert (r.lines["interest_14.payer"], r.lines["interest_14.amount"]) == ("See attached statement", 20)
    assert [row.text for row in r.statements[0].rows] == ["Fictional Savings 14", "Fictional Savings 15"]
    assert r.lines["2"] == 150


def test_each_row_is_rounded_on_its_own_and_the_lines_add_the_rows():
    r = schedule_b(
        year=2025,
        interest=[{"payer": f"Fictional Payer {i}", "amount": "0.50", "source": f"P{i}"} for i in range(3)],
        dividends=[{"payer": f"Fictional Fund {i}", "amount": "0.50", "qualified": "0.50", "source": f"F{i}"}
                   for i in range(3)],
        foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # Each 0.50 row -> 1; line 2 = 3 (not 1.50 -> 2). Qualified dividends add with cents: 1.50 -> 2.
    assert (r.lines["2"], r.lines["4"], r.lines["6"], r.qualified_dividends) == (3, 3, 3, 2)
    assert not r.schedule_b_required and any("Schedule B is not required" in c for c in r.confirm)


# ── who must file ─────────────────────────────────────────────────────────────────────────────────────────────────


def _reasons(**kw):
    return schedule_b(year=2025, filing_status="single", foreign_accounts=NO_FOREIGN, foreign_trust=False,
                      **kw).schedule_b_reasons


@pytest.mark.parametrize("kw,start", [
    ({"interest": [{"payer": "Fictional Bank", "amount": "1500.49", "source": "s"}]}, None),   # line 4 = 1,500
    ({"interest": [{"payer": "Fictional Bank", "amount": "1500.50", "source": "s"}]}, "You had over $1,500"),
    ({"dividends": [{"payer": "Fictional Fund", "amount": 1_501, "qualified": 0, "source": "s"}]}, "You had over"),
    ({"interest": [{"payer": "Fictional Buyer [BUYER SSN] [BUYER ADDRESS]", "amount": 50, "source": "s",
                    "seller_financed": True, "buyer_identified": True}]}, "You received interest from a seller"),
    ({"interest": [{"payer": "Fictional Bank", "amount": 50, "source": "s"}],
      "interest_adjustments": [{"kind": "accrued_interest", "amount": 5}]}, "You have accrued interest from a bond"),
    ({"interest": [{"payer": "Fictional Bank", "amount": 50, "source": "s"}],
      "interest_adjustments": [{"kind": "oid", "amount": 5, "payer": "Fictional Bank"}]},
     "You are reporting original issue discount"),
    ({"interest": [{"payer": "Fictional Bank", "amount": 50, "source": "s"}],
      "interest_adjustments": [{"kind": "abp", "amount": 5, "payer": "Fictional Bank"}]},
     "You are reporting interest income of less"),
    ({"interest": [{"payer": "Fictional Bank", "amount": 50, "source": "s"}],
      "excludable_savings_bond_interest": 20}, "You are claiming the exclusion of interest from series EE"),
    ({"dividends": [{"payer": "Fictional Fund", "amount": 50, "qualified": 0, "source": "s"}],
      "dividend_adjustments": [{"kind": "nominee", "amount": 5, "qualified": 0}]}, "You received interest or ordinary"),
])
def test_every_bullet_of_who_must_file(kw, start):
    reasons = _reasons(**kw)
    if start is None:
        assert reasons == []
    else:
        assert len(reasons) == 1 and reasons[0].startswith(start)


def test_a_foreign_account_or_trust_requires_schedule_b_and_part_iii():
    for fa, trust in ((NO_FOREIGN, True), ({"has_interest_or_signature_authority": True,
                                            "fincen_114_required": False}, False)):
        r = schedule_b(year=2025, foreign_accounts=fa, foreign_trust=trust)
        assert r.schedule_b_reasons == [sb_module._WHO_MUST_FILE["foreign"]] and r.part_iii_required
    assert not schedule_b(year=2025, foreign_accounts=NO_FOREIGN, foreign_trust=False).part_iii_required


# ── line 3: Form 8815 ─────────────────────────────────────────────────────────────────────────────────────────────


def test_form_8815_on_a_separate_return_is_refused():
    with pytest.raises(ValueError, match=r"^schedule_b REFUSED: line 3 on a separate return.*any status except married "
                                         r"filing separately.*No number is given here\.$"):
        _call(filing_status="married_filing_separately")
    # The same separate return without line 3 is computed, and Form 8815 is cited.
    r = _call(filing_status="married_filing_separately", excludable_savings_bond_interest=None)
    assert (r.lines["2"], r.lines["4"]) == (1_631, 1_631) and "3" not in r.lines
    assert any("f8815--2025" in c.url for c in r.citations)


def test_line_3_needs_a_filing_status_and_cannot_pass_line_2():
    with pytest.raises(ValueError, match=r"REFUSED: line 3 .* needs filing_status"):
        _call(filing_status=None)
    with pytest.raises(ValueError, match=r"REFUSED: line 3 \(\$1,632\) is more than line 2 \(\$1,631\)"):
        _call(excludable_savings_bond_interest="1631.50")
    assert _call(excludable_savings_bond_interest=1_631).lines["4"] == 0
    with pytest.raises(ValueError, match="REFUSED: excludable_savings_bond_interest is -1"):
        _call(excludable_savings_bond_interest=-1)
    r = _call(excludable_savings_bond_interest={"amount": 150, "source": "Form 8815 (fictional), final line"})
    assert r.sources["3"] == ["Form 8815 (fictional), final line"]


def test_2026_cites_the_separate_form_8815_instructions():
    r = _call(year=2026)
    assert any(c.url == "https://www.irs.gov/pub/irs-prior/i8815--2026.pdf" for c in r.citations)


# ── Part III ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("fa,trust,message", [
    (None, False, r"REFUSED: foreign_accounts is missing.*Part III is never guessed"),
    ({}, False, r"REFUSED: foreign_accounts.has_interest_or_signature_authority is missing"),
    ({"has_interest_or_signature_authority": None}, False, r"REFUSED: .*has_interest_or_signature_authority is missing"),
    ({"has_interest_or_signature_authority": True}, False, r"REFUSED: line 7a is \"Yes\" but fincen_114_required is "
                                                           r"missing"),
    ({"has_interest_or_signature_authority": True, "fincen_114_required": True}, False,
     r"REFUSED: FinCEN Form 114 is required but no country is given"),
    ({"has_interest_or_signature_authority": True, "fincen_114_required": True, "countries": ["  "]}, False,
     r"REFUSED: FinCEN Form 114 is required but no country is given"),
    ({"has_interest_or_signature_authority": False, "fincen_114_required": True}, False,
     r"REFUSED: fincen_114_required is true but line 7a's answer is \"No\""),
    ({"has_interest_or_signature_authority": False, "countries": ["Canada"]}, False,
     r"REFUSED: countries \(Canada\) are given but line 7a's answer is \"No\""),
    (NO_FOREIGN, None, r"REFUSED: foreign_trust is missing.*During 2025, did you receive a distribution"),
])
def test_every_part_iii_refusal(fa, trust, message):
    with pytest.raises(ValueError, match=message) as err:
        _call(foreign_accounts=fa, foreign_trust=trust)
    assert str(err.value).startswith("schedule_b REFUSED: ") and str(err.value).endswith("No number is given here.")


@pytest.mark.parametrize("fa,trust", [
    ({"has_interest_or_signature_authority": "yes"}, False),
    ({"has_interest_or_signature_authority": True, "fincen_114_required": "no"}, False),
    ({"has_interest_or_signature_authority": False, "bank": "x"}, False),
    (NO_FOREIGN, "no"),
    ("no", False),
])
def test_part_iii_answers_are_booleans(fa, trust):
    with pytest.raises(ValueError, match="true or false|unknown keys|must be a mapping"):
        _call(foreign_accounts=fa, foreign_trust=trust)


def test_part_iii_conditional_lines():
    # 7a No: the FinCEN question and 7b stay blank; the confirm spells out what a financial account is.
    r = _call(foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert (r.lines["7a.yes"], r.lines["7a.no"]) == (False, True)
    assert not {"7a.fincen.yes", "7a.fincen.no", "7b", "7b.continued"} & set(r.lines)
    assert any(c.startswith("Line 7a \"No\"") and "pooled fund" in c for c in r.confirm)
    # 7a Yes, FinCEN No: the countries are not listed on 7b (it is only for FinCEN filers).
    r = _call(foreign_accounts={"has_interest_or_signature_authority": True, "fincen_114_required": False,
                                "countries": "Canada"}, foreign_trust=False)
    assert (r.lines["7a.fincen.yes"], r.lines["7a.fincen.no"]) == (False, True) and "7b" not in r.lines
    assert any("exceeds $10,000 at any time during 2025" in c and "Canada is not listed" in c for c in r.confirm)
    assert any("Form 8938" in c for c in r.confirm)


@pytest.mark.parametrize("year,due,penalty", [(2023, "March 15, 2024", "$10,000"), (2024, "March 17, 2025", "$10,000"),
                                              (2025, "March 16, 2026", "$10,000"), (2026, "March 15, 2027", "$16,536")])
def test_foreign_trust_and_fbar_notes_carry_the_years_figures(year, due, penalty):
    r = _call(year=year, foreign_trust=True)
    assert (r.lines["8.yes"], r.lines["8.no"]) == (True, False)
    trust = next(c for c in r.confirm if c.startswith("Line 8 \"Yes\""))
    assert f"due on {due}, for a calendar year trust" in trust and "Form 3520" in trust
    assert "a loan of cash or marketable securities is generally considered to be a distribution" in trust
    fbar = next(c for c in r.confirm if c.startswith("FinCEN Form 114 is filed electronically"))
    assert f"civil penalty up to {penalty}" in fbar
    assert ("subject to adjustment for inflation" in fbar) == (year == 2026)


def _cached(year: int) -> Path:
    pack = PACKS[year]
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} Schedule B blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


COUNTRIES = ["Canada", "Mexico", "France", "Germany", "Japan", "Australia", "New Zealand", "Ireland", "Portugal",
             "Spain", "Italy", "Norway", "Sweden", "Finland", "Denmark", "Netherlands", "Belgium", "Switzerland",
             "Austria", "Singapore", "South Africa", "Argentina", "Chile", "Brazil", "Uruguay", "Iceland"]


def test_7b_countries_fill_two_lines_then_a_statement():
    _cached(2025)
    fa = {"has_interest_or_signature_authority": True, "fincen_114_required": True}
    few = _call(foreign_accounts={**fa, "countries": ["Canada", "Mexico", "canada"]})
    assert few.lines["7b"] == "Canada, Mexico" and "7b.continued" not in few.lines   # a repeated country once
    many = _call(foreign_accounts={**fa, "countries": COUNTRIES})
    first = many.lines["7b"].split(", ")
    assert many.lines["7b.continued"] == "See attached statement"
    (stmt,) = [s for s in many.statements if s.line == "7b"]
    assert stmt.face_row == "7b.continued" and stmt.total is None
    assert first + [row.text for row in stmt.rows] == COUNTRIES and len(first) >= 3
    assert stmt.text.splitlines()[:3] == ["[NAME]  [SSN]", "Schedule B (Form 1040) 2025",
                                          "Part III, line 7b (continued): foreign country(ies) where the financial "
                                          "account(s) is (are) located"]
    # A list that fits both lines takes the second line and no statement.
    fits = _call(foreign_accounts={**fa, "countries": COUNTRIES[:12]})
    assert fits.lines["7b"].split(", ") + fits.lines["7b.continued"].split(", ") == COUNTRIES[:12]
    assert not [s for s in fits.statements if s.line == "7b"]


def test_without_the_blank_nothing_is_measured_and_confirm_says_so(monkeypatch):
    monkeypatch.setattr(sb_module, "_boxes", lambda *a, **k: None)
    r = _call(foreign_accounts={"has_interest_or_signature_authority": True, "fincen_114_required": True,
                                "countries": COUNTRIES[:12]})
    assert r.lines["7b"] == ", ".join(COUNTRIES[:12]) and "7b.continued" not in r.lines
    assert any("blank is not cached" in c for c in r.confirm)


def test_a_payer_name_wider_than_its_box_is_flagged():
    _cached(2025)
    long_name = "Fictional Very Long Regional Savings and Loan Association of the Example Valley, Trust Department"
    r = schedule_b(year=2025, interest=[{"payer": long_name, "amount": 5, "source": "s"}], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)
    assert any(c.startswith(f"interest_1.payer \"{long_name}\" is wider than its box") for c in r.confirm)


# ── seller-financed mortgage interest ─────────────────────────────────────────────────────────────────────────────


def test_seller_financed_interest_is_listed_first_and_needs_the_buyer():
    seller = {"payer": "Fictional Buyer, [BUYER SSN], [BUYER ADDRESS]", "amount": "600.25", "source": "fictional note",
              "seller_financed": True, "buyer_identified": True}
    r = _call(interest=[*S1_INTEREST[:3], seller], interest_adjustments=None, excludable_savings_bond_interest=None)
    assert (r.lines["interest_1.payer"], r.lines["interest_1.amount"]) == (seller["payer"], 600)
    assert [r.lines[f"interest_{n}.payer"] for n in (2, 3, 4)] == [row["payer"] for row in S1_INTEREST[:3]]
    # 2 = 600 + 1,235 + 90 + 400 = 2,325.
    assert r.lines["2"] == 2_325
    assert any("$50 penalty" in c for c in r.confirm)
    assert any(x.startswith("You received interest from a seller-financed mortgage") for x in r.schedule_b_reasons)
    missing = {k: v for k, v in seller.items() if k != "buyer_identified"}
    for bad in (missing, {**seller, "buyer_identified": False}):
        with pytest.raises(ValueError, match=r"REFUSED: interest\[3\] \(Fictional Buyer.*without buyer_identified"):
            _call(interest=[*S1_INTEREST[:3], bad])


# ── subtractions ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_every_interest_kind_in_the_instructions_order():
    r = schedule_b(
        year=2023,
        interest=[{"payer": "Fictional Brokerage", "amount": "5000.00", "source": "1099-INT"},
                  {"payer": "Fictional OID Bank", "amount": "800.00", "source": "1099-OID"}],
        interest_adjustments=[{"kind": "abp", "amount": "40.40", "payer": "Fictional Brokerage"},
                              {"kind": "oid", "amount": "100.10", "payer": "Fictional OID Bank"},
                              {"kind": "nominee", "amount": "300.00"}, {"kind": "accrued_interest", "amount": "25.25"},
                              {"kind": "nominee", "amount": "200.50"}],
        foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # Rows: 2 payers, Subtotal 5,800, then one row a kind: Nominee 300.00 + 200.50 = 500.50 -> 501; Accrued 25.25 -> 25;
    # OID 100.10 -> 100; ABP 40.40 -> 40. Line 2 = 5,800 - 501 - 25 - 100 - 40 = 5,134.
    assert [(r.lines[f"interest_{n}.payer"], r.lines[f"interest_{n}.amount"]) for n in range(3, 8)] == [
        ("Subtotal", 5_800), ("Nominee Distribution", -501), ("Accrued Interest", -25), ("OID Adjustment", -100),
        ("ABP Adjustment", -40)]
    assert r.lines["2"] == 5_134 and "interest_8.payer" not in r.lines
    # 2023's own words for a payer's net figure.
    assert any("no reduction of the amount of OID income reported to you by the payer may be needed" in c
               for c in r.confirm)
    assert any("payer is needed\" on Schedule B" in c for c in r.confirm)
    r25 = schedule_b(year=2025, interest=[{"payer": "Fictional OID Bank", "amount": 800, "source": "s"}],
                     interest_adjustments=[{"kind": "oid", "amount": 100, "payer": "Fictional OID Bank"}],
                     foreign_accounts=NO_FOREIGN,
                     foreign_trust=False)
    assert any("by the payer is permitted\" on Schedule B" in c for c in r25.confirm)


def test_subtractions_larger_than_the_subtotal_are_refused():
    one = [{"payer": "Fictional Bank", "amount": "100.00", "source": "s"}]
    with pytest.raises(ValueError, match=r"REFUSED: the subtractions under line 1 \(\$101\) are more than the subtotal"):
        schedule_b(year=2025, interest=one, interest_adjustments=[{"kind": "nominee", "amount": "100.50"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    with pytest.raises(ValueError, match=r"REFUSED: the subtractions under line 1"):
        schedule_b(year=2025, interest_adjustments=[{"kind": "accrued_interest", "amount": 1}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # Cents count too: 100.00 less 100.40 rounds to 100 - 100, but subtracts more than was listed.
    with pytest.raises(ValueError, match=r"REFUSED: the subtractions under line 1"):
        schedule_b(year=2025, interest=one, interest_adjustments=[{"kind": "nominee", "amount": "100.40"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    with pytest.raises(ValueError, match=r"REFUSED: the subtractions naming First Fictional Bank \(\$1,300.00\) are more "
                                         r"than that payer's amount listed \(\$1,234.56\)"):
        _call(interest_adjustments=[{"kind": "nominee", "amount": 1_300, "payer": "first  fictional bank"}])
    with pytest.raises(ValueError, match=r"REFUSED: interest_adjustments\[0\] names payer 'Nowhere Bank', which is not on "
                                         r"line 1"):
        _call(interest_adjustments=[{"kind": "nominee", "amount": 1, "payer": "Nowhere Bank"}])


def test_dividends_received_as_a_nominee():
    divs = [{"payer": "Fictional Growth Fund", "amount": "2400.60", "qualified": "2000.20", "source": "1099-DIV G"},
            {"payer": "Example Utility", "amount": "300.00", "qualified": "300.00", "source": "1099-DIV U"}]
    r = schedule_b(year=2025, filing_status="married_filing_jointly", dividends=divs,
                   dividend_adjustments=[{"kind": "nominee", "amount": "600.15", "qualified": "500.05",
                                          "payer": "Fictional Growth Fund", "source": "held for a fictional parent"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # Rows 2,401 and 300; Subtotal 2,701; Nominee Distribution 600.15 -> -600; line 6 = 2,101.
    assert [(r.lines[f"dividend_{n}.payer"], r.lines[f"dividend_{n}.amount"]) for n in range(1, 5)] == [
        ("Fictional Growth Fund", 2_401), ("Example Utility", 300), ("Subtotal", 2_701), ("Nominee Distribution", -600)]
    assert r.lines["6"] == 2_101 and r.destinations["f1040.ordinary_dividends"] == 2_101
    # Qualified: 2,000.20 + 300.00 - 500.05 = 1,800.15 -> 1,800 (Pub 550: a nominee's qualified dividends stay off 3a).
    assert r.qualified_dividends == 1_800
    assert any("Form 1099-DIV (unless the owner is your spouse)" in c for c in r.confirm)
    assert any("p550--2025" in c.url for c in r.citations)
    assert r.sources["dividend_4.amount"] == ["held for a fictional parent"]
    with pytest.raises(ValueError, match=r"REFUSED: dividend_adjustments\[0\] .* does not say how much of it is "
                                         r"qualified"):
        schedule_b(year=2025, dividends=divs, dividend_adjustments=[{"kind": "nominee", "amount": 100}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    with pytest.raises(ValueError, match=r"REFUSED: the qualified dividends received as a nominee from Example Utility"):
        schedule_b(year=2025, dividends=[*divs[:1], {**divs[1], "qualified": 0}],
                   dividend_adjustments=[{"kind": "nominee", "amount": 100, "qualified": 50, "payer": "Example Utility"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    with pytest.raises(ValueError, match=r"REFUSED: dividends\[0\] .*qualified dividends \$2,500.00 are more than"):
        schedule_b(year=2025, dividends=[{**divs[0], "qualified": 2_500}], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)
    with pytest.raises(ValueError, match="kind must be one of nominee"):
        schedule_b(year=2025, dividends=divs, dividend_adjustments=[{"kind": "abp", "amount": 1, "qualified": 0}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)


def test_a_dividend_without_its_qualified_amount_reads_zero_with_a_confirm():
    r = schedule_b(year=2025, dividends=[{"payer": "Fictional Fund", "amount": 900, "source": "s"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert r.qualified_dividends == 0
    assert any("No qualified amount (Form 1099-DIV box 1b) was given for Fictional Fund" in c for c in r.confirm)


def test_sixteen_dividend_payers_overflow_line_5():
    r = schedule_b(year=2026, dividends=[{"payer": f"Fictional Fund {i:02d}", "amount": "25.49", "qualified": 0,
                                          "source": f"F{i}"} for i in range(1, 17)],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # 15 rows: 14 payers (25.49 -> 25), row 15 "See attached statement" for funds 15-16 (50). Line 6 = 16 x 25 = 400.
    assert r.lines["dividend_14.payer"] == "Fictional Fund 14"
    assert (r.lines["dividend_15.payer"], r.lines["dividend_15.amount"], r.lines["6"]) == ("See attached statement",
                                                                                          50, 400)
    assert r.statements[0].line == "5" and "Part II, line 5 (continued): ordinary dividends" in r.statements[0].text


# ── tax-exempt interest ───────────────────────────────────────────────────────────────────────────────────────────


def test_tax_exempt_interest_goes_to_form_1040_only():
    r = schedule_b(year=2024, tax_exempt_interest=[
        {"payer": "Fictional Muni Fund", "amount": "120.30", "source": "1099-DIV box 12"},
        {"payer": "Example County Bond", "amount": "80.30", "source": "1099-INT box 8"}],
        tax_exempt_adjustments=[{"kind": "bond_premium", "amount": "10.10"},
                                {"kind": "acquisition_premium", "amount": "0.10"}],
        foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # 120.30 + 80.30 - 10.10 - 0.10 = 190.40 -> 190, rounded once; no Schedule B line, no reason to file it.
    assert r.destinations["f1040.tax_exempt_interest"] == 190
    assert not any(k.startswith("interest_") or k in ("2", "4") for k in r.lines) and not r.schedule_b_required
    note = next(c for c in r.confirm if c.startswith("Tax-exempt interest"))
    assert "box 9 of Form 1099-INT" in note and "market discount on a tax-exempt bond" in note
    r23 = schedule_b(year=2023, tax_exempt_interest=[{"payer": "Fictional Muni Fund", "amount": 5, "source": "s"}],
                     foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert "market discount" not in next(c for c in r23.confirm if c.startswith("Tax-exempt interest"))
    with pytest.raises(ValueError, match=r"REFUSED: the amortized premium \(\$200.70\) is more than the tax-exempt"):
        schedule_b(year=2024, tax_exempt_interest=[{"payer": "Example County Bond", "amount": "200.60", "source": "s"}],
                   tax_exempt_adjustments=[{"kind": "bond_premium", "amount": "200.70"}], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)


# ── re-imports and bad rows ───────────────────────────────────────────────────────────────────────────────────────


def test_identical_rows_are_refused_unless_both_are_marked_separate():
    row = {"payer": "Fictional Bank", "amount": "55.00", "source": "Fictional Bank 1099-INT 2025"}
    with pytest.raises(ValueError, match=r"REFUSED: interest\[0\] and interest\[1\] are identical .*pass "
                                         r"allow_identical=true on both rows"):
        schedule_b(year=2025, interest=[row, dict(row)], foreign_accounts=NO_FOREIGN, foreign_trust=False)
    with pytest.raises(ValueError, match="are identical"):
        schedule_b(year=2025, interest=[{**row, "allow_identical": True}, dict(row)], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)
    ok = schedule_b(year=2025, interest=[{**row, "allow_identical": True}, {**row, "allow_identical": True}],
                    foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert ok.lines["2"] == 110 and any("allow_identical" in c for c in ok.confirm)
    # A different source (a second 1099-INT) is a separate payment: no flag needed.
    two = schedule_b(year=2025, interest=[row, {**row, "source": "Fictional Bank 1099-INT 2025 (corrected)"}],
                     foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert two.lines["2"] == 110
    div = {"payer": "Fictional Fund", "amount": 10, "qualified": 5, "source": "s"}
    with pytest.raises(ValueError, match=r"dividends\[0\] and dividends\[1\] are identical"):
        schedule_b(year=2025, dividends=[div, dict(div)], foreign_accounts=NO_FOREIGN, foreign_trust=False)
    te = {"payer": "Fictional Muni", "amount": 10, "source": "s"}
    with pytest.raises(ValueError, match=r"tax_exempt_interest\[0\] and tax_exempt_interest\[1\] are identical"):
        schedule_b(year=2025, tax_exempt_interest=[te, dict(te)], foreign_accounts=NO_FOREIGN, foreign_trust=False)


@pytest.mark.parametrize("rows,message", [
    ([{"payer": "", "amount": 5, "source": "s"}], r"REFUSED: interest\[0\] has no payer name"),
    ([{"amount": 5, "source": "s"}], r"REFUSED: interest\[0\] has no payer name"),
    ([{"payer": "Fictional Bank", "amount": 5}], r"REFUSED: interest\[0\] \(Fictional Bank\) has no source"),
    ([{"payer": "Fictional Bank", "amount": "-5.00", "source": "s"}], r"REFUSED: interest\[0\].amount is '-5.00', a "
                                                                      r"negative amount"),
    ([{"payer": "Fictional Bank", "amount": True, "source": "s"}], r"must be a number"),
    ([{"payer": "Fictional Bank", "amount": "NaN", "source": "s"}], r"is not a well-formed amount: 'NaN'"),
    ([{"payer": "Fictional Bank", "amount": float("nan"), "source": "s"}], r"must be a finite number"),
    ([{"payer": "Fictional Bank", "amount": float("inf"), "source": "s"}], r"must be a finite number"),
    ([{"payer": "Fictional Bank", "source": "s"}], r"needs an 'amount'"),
    ([{"payer": "Fictional Bank", "amount": 5, "source": "s", "box": 1}], r"unknown keys"),
])
def test_bad_interest_rows(rows, message):
    with pytest.raises(ValueError, match=message):
        schedule_b(year=2025, interest=rows, foreign_accounts=NO_FOREIGN, foreign_trust=False)


def test_negative_subtractions_and_dividends_are_refused():
    with pytest.raises(ValueError, match=r"REFUSED: interest_adjustments\[0\].amount is -5"):
        _call(interest_adjustments=[{"kind": "nominee", "amount": -5}])
    with pytest.raises(ValueError, match=r"REFUSED: dividends\[0\].qualified is -1"):
        schedule_b(year=2025, dividends=[{"payer": "F", "amount": 5, "qualified": -1, "source": "s"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    with pytest.raises(ValueError, match="kind must be one of nominee, accrued_interest, oid, abp, "
                                         "savings_bond_previously_reported, frozen_deposits, got 'early_withdrawal'"):
        _call(interest_adjustments=[{"kind": "early_withdrawal", "amount": 5}])


def test_years_and_statuses_outside_the_op():
    with pytest.raises(ValueError, match=r"REFUSED: the op ships for TY2023-2026.*2022 was not"):
        _call(year=2022)
    with pytest.raises(ValueError, match="unknown filing_status"):
        _call(filing_status="joint")
    with pytest.raises(ValueError, match="year must be an int"):
        _call(year="2025")


# ── every year: the pack's rows, the face's lines ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year", YEARS)
def test_year_coverage_reads_the_row_capacity_off_each_pack(year):
    pack = PACKS[year]
    payer_rows = {f.line for f in pack.fields if re.fullmatch(r"interest_\d+\.payer", f.line)}
    dividend_rows = {f.line for f in pack.fields if re.fullmatch(r"dividend_\d+\.payer", f.line)}
    r = _call(year=year)
    assert r.rows_per_part == {"interest": len(payer_rows), "dividends": len(dividend_rows)} == {"interest": 14,
                                                                                                 "dividends": 15}
    assert (r.lines["2"], r.lines["4"], r.lines["6"], r.lines["interest_11.amount"]) == (1_631, 1_481, 1_851, 70)
    assert set(r.lines) <= {f.line for f in pack.fields}
    assert r.citations[0].url == f"https://www.irs.gov/pub/irs-prior/f1040sb--{year}.pdf"
    assert r.citations[1].url == f"https://www.irs.gov/pub/irs-prior/i1040sb--{year}.pdf"
    assert f"Form 1040 or 1040-SR, line {form_line(year, 'f1040.ordinary_dividends')}" in r.work
    assert ("TY2026" in " ".join(r.confirm)) == (year == 2026)
    nominee = next(c for c in r.confirm if c.startswith("Interest received as a nominee"))
    assert ("Form 1099-OID, as applicable" in nominee) == (year == 2026)


def test_the_capacity_follows_the_pack_not_a_typed_number(monkeypatch):
    real = sb_module._load_pack

    def fewer_rows(year):
        pack = real(year)
        keep = [f for f in pack.fields if not re.fullmatch(r"interest_1[0-4]\.(payer|amount)", f.line)]
        return pack.model_copy(update={"fields": keep})

    monkeypatch.setattr(sb_module, "_load_pack", fewer_rows)
    monkeypatch.setattr(sb_module, "_boxes", lambda *a, **k: None)
    r = _call()
    # 9 rows: 9 - 3 (subtotal block) - 1 = 5 payer rows, row 6 the statement (12 payers: 120).
    assert r.rows_per_part["interest"] == 9
    assert (r.lines["interest_6.payer"], r.lines["interest_6.amount"]) == ("See attached statement", 120)
    assert r.lines["interest_7.amount"] == 1_865 and r.lines["2"] == 1_631


# ── fill -> verify_form with the recompute (the cached blanks) ────────────────────────────────────────────────────


def _fill_and_verify(year: int, r, tmp_path, *, rehearsal: bool = False):
    values = {"name": "Avery Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / f"sched_b_{year}.pdf"
    fill_form(PACKS[year], values, _cached(year), out, rehearsal=rehearsal)
    return verify_form(PACKS[year], out, expected=values, independent=r.independent, rehearsal=rehearsal)


def test_s1_fills_the_2025_blank_and_verifies_with_the_recompute(tmp_path):
    r = schedule_b(**S1)
    report = _fill_and_verify(2025, r, tmp_path)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails
    assert {c.line for c in report.recompute if c.status == "PASS"} == set(r.independent)
    assert any(c.relation == "4 == 2 - 3" and c.status == "PASS" for c in report.relations)


def test_the_recompute_catches_a_hand_added_line_2(tmp_path):
    # The walkthrough's arithmetic: line 2 added from the cents (1,630.17 -> 1,630), not the rows as entered.
    r = schedule_b(**S1)
    wrong = {**r.lines, "2": 1_630, "4": 1_480}
    out = tmp_path / "sched_b_wrong.pdf"
    fill_form(PACKS[2025], {"name": "Avery Example", "identifying_number": "999-88-1234", **wrong}, _cached(2025), out)
    report = verify_form(PACKS[2025], out, independent=r.independent)
    assert not report.ok
    assert sorted(c.line for c in report.recompute if c.status == "FAIL") == ["2", "4"]


def test_2026_rehearsal_fill(tmp_path):
    r = _call(year=2026, foreign_trust=True)
    report = _fill_and_verify(2026, r, tmp_path, rehearsal=True)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails


# ── P-015: no typed Form 1040 line in the module's text ───────────────────────────────────────────────────────────


def _guard():
    spec = importlib.util.spec_from_file_location("_p015_guard_for_schedule_b",
                                                  Path(__file__).with_name("test_form_lines.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_p015_schedule_b_types_no_form_1040_line():
    guard = _guard()
    path = Path(sb_module.__file__)
    source = path.read_text(encoding="utf-8")
    assert guard.line_literals("schedule_b.py", source) == {}
    assert guard._form_line_rebindings(source) == []
    ast.parse(source)


def test_decimal_throughout_no_float():
    # A float amount is read through its decimal text, never with binary arithmetic.
    r = schedule_b(year=2025, interest=[{"payer": "Fictional Bank", "amount": 0.1 + 0.2, "source": "s"}],
                   dividends=[{"payer": "Fictional Fund", "amount": "1.005", "qualified": "1.005", "source": "s"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert r.inputs["interest"][0]["amount"] == str(Decimal(str(0.1 + 0.2)))
    assert (r.lines["2"], r.lines["6"], r.qualified_dividends) == (0, 1, 1)


# ── review fixes (P1-09b adversarial review SB-1 .. SB-8, strict amounts, tax-exempt payer) ──────────────────────


def _divs(**kw):
    return schedule_b(year=2025, foreign_accounts=NO_FOREIGN, foreign_trust=False, **kw)


def test_sb1_a_nominee_split_that_leaves_qualified_above_ordinary_is_refused_per_payer_and_on_the_totals():
    fully = [{"payer": "Sample Index Fund", "amount": "2000.00", "qualified": "2000.00", "source": "1099-DIV"}]
    nominee = {"kind": "nominee", "amount": "1000.00", "qualified": 0, "source": "held for [NAME]"}
    # Named payer: the nominee's non-qualified 1,000.00 against the payer's non-qualified 0.00 (box 1a = box 1b).
    with pytest.raises(ValueError, match=r"^schedule_b REFUSED: the nominee's non-qualified part from Sample Index Fund, "
                                         r"\$1,000\.00 \(amount \$1,000\.00 less qualified \$0\.00\), is more than that "
                                         r"payer's non-qualified dividends, \$0\.00 .*\"The amount in Form 1099-DIV, box "
                                         r"1b is already included in box 1a\".*\"Qualified dividends you received as a "
                                         r"nominee\".*No number is given here\.$"):
        _divs(dividends=fully, dividend_adjustments=[{**nominee, "payer": "Sample Index Fund"}])
    # No payer named: the same test on the totals.
    with pytest.raises(ValueError, match=r"REFUSED: the nominee rows' non-qualified part, \$1,000\.00 .* more than the "
                                         r"non-qualified dividends listed, \$0\.00 .*already included in box 1a"):
        _divs(dividends=fully, dividend_adjustments=[nominee])
    # Two payers, one named: the named payer's own split is tested, not the pool.
    two = [*fully, {"payer": "Sample REIT", "amount": "1000.00", "qualified": 0, "source": "1099-DIV REIT"}]
    with pytest.raises(ValueError, match=r"non-qualified part from Sample Index Fund"):
        _divs(dividends=two, dividend_adjustments=[{**nominee, "payer": "Sample Index Fund"}])
    # The same nominee against the REIT (non-qualified 1,000.00) is a true split: 3a 2,000 <= 3b 2,000.
    ok = _divs(dividends=two, dividend_adjustments=[{**nominee, "payer": "Sample REIT"}])
    assert (ok.lines["6"], ok.qualified_dividends) == (2_000, 2_000)
    # A qualified part above the payer's qualified dividends quotes Pub 550 too.
    with pytest.raises(ValueError, match=r"qualified dividends received as a nominee from Sample REIT .*already included "
                                         r"in box 1a"):
        _divs(dividends=two, dividend_adjustments=[{**nominee, "qualified": 1, "payer": "Sample REIT"}])


def test_sb2_qualified_dividends_are_capped_at_line_6_when_rounding_alone_puts_them_above():
    r = _divs(dividends=[{"payer": "Sample Brokerage 01", "amount": "100.30", "qualified": "100.30", "source": "B01"},
                         {"payer": "Sample Brokerage 02", "amount": "1,500.30", "qualified": "1,500.30", "source": "B02"}])
    # Rows 100 + 1,500 = line 6 1,600; qualified 1,600.60 rounds once to 1,601, capped at 1,600.
    assert (r.lines["6"], r.qualified_dividends, r.destinations["f1040.qualified_dividends"]) == (1_600, 1_600, 1_600)
    (note,) = [c for c in r.confirm if c.startswith("Qualified dividends $1,600.60")]
    assert "rounded once, are $1,601, above line 6 ($1,600) only because each line 5 row is rounded on its own" in note
    assert f"Form 1040 line {form_line(2025, 'f1040.qualified_dividends')} is entered as $1,600, line 6" in note
    assert "already included in box 1a" in note and "e-file treats qualified dividends above ordinary" in note
    assert "$1,601, capped at line 6, $1,600, on Form 1040 line" in r.work
    three = _divs(dividends=[{"payer": f"Sample Fund {i:02d}", "amount": "100.49", "qualified": "100.49",
                              "source": f"F{i}"} for i in range(1, 4)])
    assert (three.lines["6"], three.qualified_dividends) == (300, 300)
    # The nominee row rounds once and keeps its cents: 2,000 - 1,001 = 999; qualified 999.50 -> 1,000, capped at 999.
    nom = _divs(dividends=[{"payer": "Sample Fund 01", "amount": "2000.00", "qualified": "2000.00", "source": "F1"}],
                dividend_adjustments=[{"kind": "nominee", "amount": "1000.50", "qualified": "1000.50",
                                       "payer": "Sample Fund 01", "source": "held for [NAME]"}])
    assert (nom.lines["6"], nom.qualified_dividends) == (999, 999)
    # Not capped when the rounding does not put it above: S1's 1,300 against 1,851 has no such entry.
    assert not any(c.startswith("Qualified dividends $") for c in schedule_b(**S1).confirm)


def test_sb3_line_3_above_line_2_by_rounding_alone_is_capped_and_with_cents_still_refused():
    two = [{"payer": f"Sample Bank 0{i}", "amount": "100.49", "source": f"Sample Bank 0{i} 1099-INT, box 3"}
           for i in (1, 2)]
    r = schedule_b(year=2025, filing_status="single", interest=two, excludable_savings_bond_interest="200.98",
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # Line 2 = 100 + 100 = 200; line 3 200.98 -> 201, within line 2's 200.98 with cents: entered as 200, line 4 0.
    assert (r.lines["2"], r.lines["3"], r.lines["4"]) == (200, 200, 0)
    (note,) = [c for c in r.confirm if c.startswith("Line 3 is entered as")]
    assert "$200, line 2, not $201" in note and "the $1 difference comes only from rounding each line 1 row" in note
    assert relations(PACKS[2025], {k: r.lines[k] for k in ("2", "3", "4")})[0].status == "PASS"
    # Above line 2 with cents too: still refused, the cents in the message.
    with pytest.raises(ValueError, match=r"REFUSED: line 3 \(\$201\) is more than line 2 \(\$200\); with cents, "
                                         r"\$201\.00 against \$200\.98"):
        schedule_b(year=2025, filing_status="single", interest=two, excludable_savings_bond_interest=201,
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)


def test_sb3_subtraction_rows_above_the_subtotal_by_rounding_alone_are_capped_largest_first():
    two = [{"payer": f"Sample Bank 0{i}", "amount": "100.49", "source": f"Sample Bank 0{i} 1099-INT"} for i in (1, 2)]
    r = schedule_b(year=2025, interest=two, foreign_accounts=NO_FOREIGN, foreign_trust=False,
                   interest_adjustments=[{"kind": "nominee", "amount": "100.49", "payer": f"Sample Bank 0{i}"}
                                         for i in (1, 2)])
    # Subtotal 200 (rows rounded each); Nominee Distribution 200.98 -> 201, capped at 200; line 2 = 0.
    assert [r.lines[f"interest_{n}.amount"] for n in (3, 4)] == [200, -200] and r.lines["2"] == 0
    (note,) = [c for c in r.confirm if c.startswith("Line 1's subtraction rows")]
    assert "came to $201, $1 more than the \"Subtotal\" $200, only because each payer row is rounded on its own" in note
    assert "\"Nominee Distribution\" is entered as -$200, not -$201; line 2 is $0" in note
    # Two kinds, an excess of 2: the largest (Nominee 100.60 -> 101) takes it all.
    three = [{"payer": f"Sample Bank 0{i}", "amount": "50.40", "source": f"B{i}"} for i in (1, 2, 3)]
    r = schedule_b(year=2025, interest=three, foreign_accounts=NO_FOREIGN, foreign_trust=False,
                   interest_adjustments=[{"kind": "nominee", "amount": "100.60"},
                                         {"kind": "accrued_interest", "amount": "50.60"}])
    assert [(r.lines[f"interest_{n}.payer"], r.lines[f"interest_{n}.amount"]) for n in (4, 5, 6)] == [
        ("Subtotal", 150), ("Nominee Distribution", -99), ("Accrued Interest", -51)]
    assert r.lines["2"] == 0 and any("$2 more than the \"Subtotal\" $150" in c for c in r.confirm)
    # Line 5 the same: two rows of 100.49 all held as a nominee.
    d = _divs(dividends=[{"payer": f"Sample Fund 0{i}", "amount": "100.49", "qualified": 0, "source": f"F{i}"}
                         for i in (1, 2)],
              dividend_adjustments=[{"kind": "nominee", "amount": "200.98", "qualified": 0}])
    assert (d.lines["dividend_4.amount"], d.lines["6"]) == (-200, 0)
    assert any(c.startswith("Line 5's subtraction rows") and "line 6 is $0" in c for c in d.confirm)
    # With cents the excess is the input's: still refused (100.49 + 100.49 = 200.98 < 201.00).
    with pytest.raises(ValueError, match=r"REFUSED: the subtractions under line 1 \(\$201\) are more than the subtotal "
                                         r"of the interest listed \(\$200\); with cents, \$201\.00 against \$200\.98"):
        schedule_b(year=2025, interest=two, interest_adjustments=[{"kind": "nominee", "amount": 201}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)


def test_sb4_oid_and_abp_must_name_their_payer_and_an_abp_above_its_interest_quotes_pub_550():
    rows = [{"payer": "Sample Bank 01", "amount": "500.00", "source": "Sample Bank 01 1099-INT, box 1"},
            {"payer": "Sample Bond Broker", "amount": "100.00", "source": "Sample Bond Broker 1099-INT, box 1"}]
    for kind, label in (("abp", "ABP Adjustment"), ("oid", "OID Adjustment")):
        with pytest.raises(ValueError, match=rf"^schedule_b REFUSED: interest_adjustments\[0\] \(\"{label}\"\) names no "
                                             rf"payer.*permitted on Schedule B for the bond"):
            schedule_b(year=2025, interest=rows, interest_adjustments=[{"kind": kind, "amount": "10.00"}],
                       foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # The review's case: an ABP of 150 against the bond's 100 is no longer taken from Sample Bank 01's 500.
    with pytest.raises(ValueError, match=r"REFUSED: the ABP Adjustment naming Sample Bond Broker \(\$150\.00\) is more "
                                         r"than that payer's interest listed \(\$100\.00\).*Bond premium amortization "
                                         r"more than interest.*you can include the difference in Other Itemized "
                                         r"Deductions on Schedule A \(Form 1040\)"):
        schedule_b(year=2025, interest=rows, foreign_accounts=NO_FOREIGN, foreign_trust=False,
                   interest_adjustments=[{"kind": "abp", "amount": "150.00", "payer": "Sample Bond Broker"}])
    r = schedule_b(year=2025, interest=rows, foreign_accounts=NO_FOREIGN, foreign_trust=False,
                   interest_adjustments=[{"kind": "abp", "amount": "100.00", "payer": "sample bond broker"}])
    assert r.lines["2"] == 500
    assert any(c.startswith("\"ABP Adjustment\"") and "Other Itemized Deductions on Schedule A" in c for c in r.confirm)
    assert any("Bond premium amortization more than interest" in c.source and "p550--2025" in c.url
               for c in r.citations)


def test_sb5_pub_550_savings_bond_previously_reported_and_frozen_deposits_follow_the_four_kinds():
    # Pub 550 (2025) Example 1: line 1 $413.60, "U.S. Savings Bond Interest Previously Reported" $406.40.
    r = schedule_b(year=2025, interest=[{"payer": "Sample Savings Bank", "amount": "413.60",
                                         "source": "Sample Savings Bank 1099-INT 2025, box 3"}],
                   interest_adjustments=[{"kind": "savings_bond_previously_reported", "amount": "406.40"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert [(r.lines[f"interest_{n}.payer"], r.lines[f"interest_{n}.amount"]) for n in (1, 2, 3)] == [
        ("Sample Savings Bank", 414), ("Subtotal", 414), ("U.S. Savings Bond Interest Previously Reported", -406)]
    assert r.lines["2"] == 8 and r.lines["4"] == 8           # 414 - 406, the rows as entered
    # Not a bullet of who must file, but Pub 550 lays it out on Schedule B, so it is required (lead review 2026-12-17:
    # the flag and the advice to attach it agree).
    assert r.schedule_b_required and not any(c.startswith("Schedule B is not required") for c in r.confirm)
    assert r.schedule_b_reasons == [
        "Pub 550 (not a bullet of the instructions' list) lays out \"U.S. Savings Bond Interest Previously Reported\" "
        "on Schedule B: the full Form 1099-INT amount on line 1 and the subtraction below the subtotal, so Schedule B "
        "shows why line 4 ($8) is below the Form 1099-INT amount."]
    assert any("amounts previously reported or interest accrued before you received the bond" in c for c in r.confirm)
    assert any("U.S. savings bond interest previously reported" in c.source and "p550--2025" in c.url
               for c in r.citations)
    # All six kinds: the instructions' four in their order, then Pub 550's two.
    r = schedule_b(year=2024, interest=[{"payer": "Sample Brokerage", "amount": "5000.00", "source": "1099-INT"},
                                        {"payer": "Sample OID Bank", "amount": "800.00", "source": "1099-OID"}],
                   interest_adjustments=[{"kind": "frozen_deposits", "amount": "60.00"},
                                         {"kind": "savings_bond_previously_reported", "amount": "50.00"},
                                         {"kind": "abp", "amount": "40.00", "payer": "Sample Brokerage"},
                                         {"kind": "oid", "amount": "30.00", "payer": "Sample OID Bank"},
                                         {"kind": "accrued_interest", "amount": "20.00"},
                                         {"kind": "nominee", "amount": "10.00"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert [r.lines[f"interest_{n}.payer"] for n in range(3, 10)] == [
        "Subtotal", "Nominee Distribution", "Accrued Interest", "OID Adjustment", "ABP Adjustment",
        "U.S. Savings Bond Interest Previously Reported", "Frozen Deposits"]
    assert r.lines["2"] == 5_800 - 210
    assert any(c.startswith("\"Frozen Deposits\"") and "could not withdraw at the end of 2024" in c for c in r.confirm)
    assert not any("wider than its box" in c for c in r.confirm)   # the labels fit (when the blank is cached)


@pytest.mark.parametrize("call", [
    *[{"interest": [{"payer": "Sample Bank 01", "amount": 100, "source": "s"}],
       "interest_adjustments": [{"kind": kind, "amount": zero, "payer": "Sample Bank 01"}]}
      for kind in ("nominee", "accrued_interest", "oid", "abp", "savings_bond_previously_reported", "frozen_deposits")
      for zero in (0, "0.00")],
    {"dividends": [{"payer": "Sample Fund 01", "amount": 100, "qualified": 0, "source": "s"}],
     "dividend_adjustments": [{"kind": "nominee", "amount": 0, "qualified": 0}]},
    {"tax_exempt_interest": [{"payer": "Sample Muni", "amount": 100, "source": "s"}],
     "tax_exempt_adjustments": [{"kind": "bond_premium", "amount": "0"}]},
])
def test_sb6_a_zero_adjustment_is_refused(call):
    with pytest.raises(ValueError, match=r"^schedule_b REFUSED: (interest|dividend|tax_exempt)_adjustments\[0\] .*has an "
                                         r"amount of 0.*Leave the entry out\. No number is given here\.$"):
        schedule_b(year=2025, foreign_accounts=NO_FOREIGN, foreign_trust=False, **call)


def test_sb7_a_cached_blank_that_cannot_be_measured_is_told_from_one_not_cached(monkeypatch, tmp_path):
    bad = tmp_path / "not_a_pdf.pdf"
    bad.write_bytes(b"not a PDF")
    monkeypatch.setattr("taxfill_core.fetch.cached_blank_path", lambda *a, **k: bad)
    monkeypatch.setattr(sb_module, "_MEASURED", {})
    r = _call(foreign_accounts={"has_interest_or_signature_authority": True, "fincen_114_required": True,
                                "countries": COUNTRIES[:12]})
    (note,) = [c for c in r.confirm if c.startswith("The 2025 Schedule B blank")]
    assert note.startswith("The 2025 Schedule B blank is cached but could not be measured (") and "fetch_blank" not in note
    assert r.lines["7b"] == ", ".join(COUNTRIES[:12])              # nothing measured: every country on 7b's first line
    assert any(isinstance(v, sb_module._Unmeasured) for v in sb_module._MEASURED.values())   # the failure is kept


def test_sb8_inputs_echo_what_was_given_and_replay_to_the_same_result():
    seller = {"payer": "Fictional Buyer, [BUYER SSN], [BUYER ADDRESS]", "amount": "600.25", "source": "fictional note",
              "seller_financed": True, "buyer_identified": True}
    te = {"payer": "Sample Muni", "amount": "10.00", "source": "1099-INT box 8", "allow_identical": True}
    call = {**S1, "interest": [*S1_INTEREST[:3], seller],
            "excludable_savings_bond_interest": {"amount": "150.40", "source": "Form 8815 (fictional) line 14"},
            "tax_exempt_interest": [te, dict(te)],
            "dividend_adjustments": [{"kind": "nominee", "amount": "100.00", "qualified": "50.00",
                                      "payer": "Fictional Index Fund"}]}
    r = schedule_b(**call)
    assert r.inputs["excludable_savings_bond_interest"] == {"amount": "150.40",
                                                            "source": "Form 8815 (fictional) line 14"}
    assert r.inputs["interest"][3]["buyer_identified"] is True and r.inputs["interest"][0]["buyer_identified"] is False
    assert [row["allow_identical"] for row in r.inputs["tax_exempt_interest"]] == [True, True]
    assert r.inputs["interest_adjustments"] == [
        {"kind": "nominee", "amount": "200.00", "payer": "First Fictional Bank",
         "source": "First Fictional Bank 1099-INT 2025: part held for a fictional sibling"},
        {"kind": "accrued_interest", "amount": "34.49", "payer": None,
         "source": "Fictional trade confirmation, accrued interest paid"}]
    assert r.inputs["dividend_adjustments"] == [{"kind": "nominee", "amount": "100.00", "qualified": "50.00",
                                                 "payer": "Fictional Index Fund", "source": None}]
    assert r.inputs["tax_exempt_adjustments"] == [{"kind": "bond_premium", "amount": "20.00",
                                                   "source": "Fictional Muni Fund 1099-INT 2025, box 13"}]
    replay = schedule_b(**r.inputs)
    assert (replay.lines, replay.destinations, replay.inputs) == (r.lines, r.destinations, r.inputs)


@pytest.mark.parametrize("bad", ["1.234,56", "12,34.50", "1e3", "$ 1,234.56", "(1,234)", "1,23.00", "12,34", "",
                                 ".50", "1,2,3,4"])
def test_amount_strings_must_be_well_formed(bad):
    with pytest.raises(ValueError, match=r"^interest\[0\]\.amount is not a well-formed amount: '" + re.escape(bad)
                                         + r"' \(digits, optional comma thousands groups, a dot before cents, e\.g\. "
                                         r"1,234\.56\)$"):
        schedule_b(year=2025, interest=[{"payer": "Sample Bank 01", "amount": bad, "source": "s"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)


def test_amount_strings_well_formed_ones_and_every_amount_field_use_the_one_rule():
    good = {" $1,234.56 ": 1_235, "1234.5": 1_235, "1,234": 1_234, "$12": 12, "999": 999}
    for text, dollars in good.items():
        r = schedule_b(year=2025, interest=[{"payer": "Sample Bank 01", "amount": text, "source": "s"}],
                       foreign_accounts=NO_FOREIGN, foreign_trust=False)
        assert r.lines["2"] == dollars, text
    for value in (True, float("nan"), float("-inf"), Decimal("NaN")):
        with pytest.raises(ValueError, match="must be a number|must be a finite number"):
            schedule_b(year=2025, interest=[{"payer": "Sample Bank 01", "amount": value, "source": "s"}],
                       foreign_accounts=NO_FOREIGN, foreign_trust=False)
    for kw, name in (({"excludable_savings_bond_interest": "1e2"}, "excludable_savings_bond_interest"),
                     ({"dividends": [{"payer": "F", "amount": "10", "qualified": "1.0,0", "source": "s"}]},
                      r"dividends\[0\]\.qualified"),
                     ({"interest_adjustments": [{"kind": "nominee", "amount": "1,00"}]},
                      r"interest_adjustments\[0\]\.amount"),
                     ({"tax_exempt_adjustments": [{"kind": "bond_premium", "amount": "2e1"}]},
                      r"tax_exempt_adjustments\[0\]\.amount")):
        with pytest.raises(ValueError, match=rf"^{name} is not a well-formed amount"):
            _call(**kw)


def test_a_tax_exempt_row_may_omit_its_payer_but_not_its_source():
    r = schedule_b(year=2025, tax_exempt_interest=[{"amount": "100.00", "source": "Sample Muni 1099-INT 2025, box 8"}],
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert r.destinations["f1040.tax_exempt_interest"] == 100 and r.inputs["tax_exempt_interest"][0]["payer"] is None
    with pytest.raises(ValueError, match=r"REFUSED: tax_exempt_interest\[0\] \(no payer\) has no source"):
        schedule_b(year=2025, tax_exempt_interest=[{"amount": "100.00"}], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)
    with pytest.raises(ValueError, match=r"tax_exempt_interest\[0\] and tax_exempt_interest\[1\] are identical \(no "
                                         r"payer, \$100\.00"):
        schedule_b(year=2025, tax_exempt_interest=[{"amount": "100.00", "source": "s"}] * 2,
                   foreign_accounts=NO_FOREIGN, foreign_trust=False)
    # Line 1's rows still need their payer.
    with pytest.raises(ValueError, match=r"REFUSED: interest\[0\] has no payer name"):
        schedule_b(year=2025, interest=[{"amount": "1.00", "source": "s"}], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)
