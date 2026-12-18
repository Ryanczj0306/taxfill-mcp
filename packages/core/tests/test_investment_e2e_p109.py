"""P1-09b (P-041) end to end: calc form_8949 -> calc schedule_d -> fill_form on the cached IRS blanks -> verify_form ->
verify_filing, and calc schedule_b -> fill -> verify_filing with Form 1040 lines 2b / 3b.

The acceptance cases are docs/dev/P1-09-INVESTMENT.md's S1, S2 and S3, with the lead's decisions: S2's T5-T14 carry
``exception_1: false`` so they stay on Form 8949 box A (D1); code W with -0- in column (g) is accepted (D2); the 2025
carryover rests on the 2026 DRAFT Schedule D instructions (D3); S3 passes ``has_qualified_dividends: false`` (D4);
TY2026 is a rehearsal (D5).

The rules these tests lean on, as printed by the IRS:

* Form 8949 (2025), Part I line 2: "Enter each total here and include on your Schedule D, line 1b (if Box A or Box G
  above is checked), line 2 (if Box B or Box H above is checked), or line 3 (if Box C or Box I above is checked)";
  2023-2024: "line 1b (if Box A above is checked) ...". Column (h): "Subtract column (e) from column (d) and combine
  the result with column (g)".
* Schedule D (2025), line 21: "If line 16 is a loss, enter here and on Form 1040, 1040-SR, or 1040-NR, line 7a, the
  smaller of: The loss on line 16; or ($3,000), or if married filing separately, ($1,500)" (line 7 in 2023-2024).
* Instructions for Schedule D (2025), Lines 1a and 8a: "the aggregate totals from any transactions (except sales of
  collectibles) for which: You received a Form 1099-B ... that shows basis was reported to the IRS and doesn't show
  any adjustments"; Rounding Off to Whole Dollars: "include cents when adding the amounts and round off only the
  total".
* Pub 550, holding period: "begin counting on the date after the day you acquired the property".
* Instructions for Schedule B: separate statements "using the same format as lines 1 and 5 ... Put your name and
  social security number (SSN) on the statements".
* Pub 550 (2025), Holding Period: "Your holding period for substantially identical stock or securities you acquire in
  a wash sale includes the period you held the old stock or securities"; Qualified Dividends: "The amount in Form
  1099-DIV, box 1b is already included in box 1a".
* Instructions for Form 8949 (2025), filing jointly: "You and your spouse may list your transactions on separate forms
  or you may combine them. However, you must include on your Schedule D the totals from all Forms 8949 for both you
  and your spouse" (two identical pages can be two sets of sales, so a repeated page is counted with a caution).

Every payer, security, name and amount below is fictitious; expected figures are worked by hand in the comments. The
Form 1040 of each filing is carried only as far as its taxable income (line 15): the tax lines are outside this chain
and stay blank (no relation of the pack reads them as anything but 0).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import pytest

from taxfill_core import calc
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.form_8949 import form_8949
from taxfill_core.knowledge import ProvisionalPackError, form_line, form_line_entry, provisional_marker
from taxfill_core.schedule_b import schedule_b
from taxfill_core.schedule_d import schedule_d
from taxfill_core.schemas.formpack import FormPack, load_pack
from taxfill_core.verify import FilingItem, verify_filing, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
MFS = "married_filing_separately"
NO_NUMBER = "No number is given here."
# A fictitious filer. The SSN is written as digits: the Form 1040 and Form 8949 packs write it digits-only, Schedule D
# and Schedule B write it as given, and verify_filing's identity check compares an SSN line by its 9 digits (E1 also
# fills it dashed).
NAME, SSN = "Avery Example", "999881234"
IDENTITY = {"name": NAME, "identifying_number": SSN}
_STATUS_BOX = {"single": "single", MFS: "mfs", "married_filing_jointly": "mfj", "head_of_household": "hoh"}
_SECTIONS = ("assertions", "relations", "recompute", "clipping", "checkboxes", "identity", "cross_form")


# ── builders ──────────────────────────────────────────────────────────────────────────────────────────────────────


@lru_cache(maxsize=None)
def _pack(year: int, form: str) -> FormPack:
    return load_pack(REPO_ROOT / f"formpacks/federal/{year}/{form}/pack.yaml")


def _blank(pack: FormPack) -> Path:
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {pack.form} {pack.tax_year} blank is not in TAXFILL_BLANKS_CACHE — warm it with "
                    f"fetch_blank({pack.source_url})")
    return path


def lot(tid: str, description: str, acquired: str, sold: str, proceeds, basis, *, reported_on: str = "1099-B",
        basis_reported: bool | None = True, **extra) -> dict:
    """One sale as a Form 1099-B row reads (or a sale on no statement with reported_on "none")."""
    tx = {"id": tid, "source": f"Sample Brokerage 1099-B, acct ..0001, {tid}", "description": description,
          "date_acquired": acquired, "date_sold": sold, "proceeds": proceeds, "cost_basis": basis,
          "reported_on": reported_on}
    if reported_on != "none":
        tx["basis_reported_to_irs"] = basis_reported
    tx.update(extra)
    return tx


def s2_transactions() -> list[dict]:
    """Acceptance case S2 (TY2025), with T5-T14 kept on Form 8949 box A by exception_1: false (decision D1)."""
    txs = [lot("T1", "50 sh FICT", "2025-01-10", "2025-03-05", "5,000.40", "4800.10"),
           lot("T2", "20 sh EXMP", "2025-02-01", "2025-06-30", "1000.00", "1500.00")]
    for k in range(3, 15):
        tx = lot(f"T{k}", "10 sh SAME", f"2025-02-{k:02d}", "2025-08-15", "900.00", "1000.00")
        if k in (3, 4):
            tx["adjustments"] = [{"code": "W", "amount": 100}]
        else:
            tx["exception_1"] = False
        txs.append(tx)
    return txs + [
        lot("T15", "10 sh SAME", "2024-08-14", "2025-08-15", "900.00", "700.00"),
        lot("T16", "10 sh SAME", "2024-08-15", "2025-08-15", "900.00", "1000.00", reported_term="short"),
        lot("T17", "100 sh OLDCO", "VARIOUS", "2025-11-20", "3000.00", "9000.00", basis_reported=False, term="long"),
        lot("T18", "Gifted shares ZERO", "2010-05-01", "2025-12-01", "500.00", 0, reported_on="none",
            source="Gift letter from a fictional donor"),
    ]


S2_DISTRIBUTIONS = [{"amount": "300.00", "source": "Fictional Index Fund 1099-DIV 2025, box 2a"}]
S2_CARRYOVER = {"short_term": 500, "long_term": 0, "source": "2024 Capital Loss Carryover Worksheet, lines 8 and 13"}


def _s2_schedule_d(r8, carryover: dict = S2_CARRYOVER):
    return schedule_d(2025, MFS, qof_disposed=False, **r8.schedule_d_input,
                      capital_gain_distributions=S2_DISTRIBUTIONS, carryover=carryover,
                      has_qualified_dividends=False, taxable_income_before_capital_loss=40_000)


def _line(year: int, role: str) -> str:
    """A Form 1040 line's pack key, from the year's form_lines registry (P-015: no line typed for a role)."""
    return form_line_entry(year, f"f1040.{role}").line


def _wages_for(year: int, status: str, before_capital_loss: int, other_income: int = 0) -> int:
    """Wages that put the taxable income before the capital loss deduction at `before_capital_loss` under the
    standard deduction (calc op standard_deduction)."""
    return before_capital_loss + int(calc.standard_deduction(status, year).amount) - other_income


def _form_1040(year: int, status: str, *, wages: int, capital_gain: int = 0, interest: int = 0, dividends: int = 0,
               qualified: int = 0, tax_exempt: int = 0, digital_assets: bool = False) -> dict:
    """A Form 1040 as far as line 15. 1z = 1a; 9 = 1z + 2b + 3b + the capital gain line; AGI = 9; 14 = the standard
    deduction; 15 = max(0, AGI - 14) (the pack's own relations)."""
    std = int(calc.standard_deduction(status, year).amount)
    total = wages + interest + dividends + capital_gain
    lines: dict = {"name.first": "Avery", "name.last": "Example", "identifying_number": SSN,
                   f"filing_status.{_STATUS_BOX[status]}": True,
                   "digital_assets.yes" if digital_assets else "digital_assets.no": True,
                   _line(year, "wages"): wages, "1z": wages, "9": total, _line(year, "agi"): total,
                   _line(year, "deduction"): std, "14": std, _line(year, "taxable_income"): max(0, total - std)}
    if "11b" in {f.line for f in _pack(year, "f1040").fields}:
        lines["11b"] = total                              # 2025-2026: "11b == 11a"
    for role, amount in (("capital_gain", capital_gain), ("taxable_interest", interest),
                         ("ordinary_dividends", dividends), ("qualified_dividends", qualified),
                         ("tax_exempt_interest", tax_exempt)):
        if amount:
            lines[_line(year, role)] = amount
    return lines


def _fill(tmp_path: Path, key: str, pack: FormPack, values: dict, *, rehearsal: bool = False) -> FilingItem:
    out = tmp_path / f"{key}_{pack.tax_year}.pdf"
    fill_form(pack, values, _blank(pack), out, rehearsal=rehearsal)
    return FilingItem(form_key=key, pack=pack, pdf_path=out)


def _fill_copies(tmp_path: Path, year: int, r8, *, rehearsal: bool = False) -> tuple[list[FilingItem], dict]:
    """Every Form 8949 copy of a form_8949 result filled on the year's blank, and its recompute set."""
    items, independent = [], {}
    for copy in r8.copies:
        items.append(_fill(tmp_path, copy.form_key, _pack(year, "f8949"), {**IDENTITY, **copy.lines},
                           rehearsal=rehearsal))
        independent[copy.form_key] = copy.independent
    return items, independent


def _fails(report) -> list[str]:
    return [f"[{name}] {getattr(c, 'detail', c)}" for name in _SECTIONS for c in getattr(report, name)
            if c.status == "FAIL"]


def _investment(report, items: list[FilingItem]) -> dict[str, str]:
    """The cross_form checks verify_filing's investment chain adds (every one that is not a pack cross_form rule)."""
    pack_rules = {rule for item in items for rule in item.pack.cross_form}
    return {c.relation: c.status for c in report.cross_form if c.relation not in pack_rules}


def _row_checks(year: int, rows: dict[str, str]) -> set[str]:
    """The relation strings of Schedule D rows fed by Form 8949 (row -> part), with the year's box letters."""
    letters = {"1b": "A", "2": "B", "3": "C", "8b": "D", "9": "E", "10": "F"}
    digital = {"A": "G", "B": "H", "C": "I", "D": "J", "E": "K", "F": "L"}
    out = set()
    for row, part in rows.items():
        box = letters[row] if year < 2025 else f"{letters[row]}|{digital[letters[row]]}"
        out |= {f"sched_d.{row}.{c} == sum(f8949[{box}].{part}.2.{c})" for c in "degh"}
    return out


def _capital_gain_check(year: int) -> str:
    key = _line(year, "capital_gain")
    return f"f1040.{key} == (sched_d.16 if sched_d.16 > 0; -|sched_d.21| if sched_d.16 < 0; 0 if sched_d.16 == 0)"


def _verify_each(item: FilingItem, values: dict, independent: dict | None, *, rehearsal: bool = False) -> None:
    report = verify_form(item.pack, item.pdf_path, expected=values, independent=independent, rehearsal=rehearsal)
    assert report.ok, _fails(report)
    if independent:
        assert {c.line for c in report.recompute if c.status == "PASS"} == set(independent)


# ── E1: acceptance case S2, TY2025 married filing separately, on the real blanks ─────────────────────────────────


@pytest.fixture(scope="module")
def e1(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("e1")
    r8 = form_8949(2025, s2_transactions())
    sd = _s2_schedule_d(r8)
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    sched_d = _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines})
    independent["sched_d"] = sd.independent
    f1040_values = _form_1040(2025, MFS, wages=_wages_for(2025, MFS, 40_000),
                              capital_gain=sd.destinations["f1040.capital_gain"])
    f1040 = _fill(tmp_path, "f1040", _pack(2025, "f1040"), f1040_values)
    return {"r8": r8, "sd": sd, "copies": copies, "sched_d": sched_d, "f1040": f1040, "f1040_values": f1040_values,
            "independent": independent}


S2_INVESTMENT_CHECKS = _row_checks(2025, {"1b": "short_term", "9": "long_term", "10": "long_term"}) | {
    _capital_gain_check(2025), "sched_d.21 == min(-sched_d.16, 1500)"}


def test_e1_s2_numbers_from_form_8949_through_schedule_d(e1):
    r8, sd = e1["r8"], e1["sd"]
    # Box A page 1 (T3-T13): d 11 x 900 = 9,900; e 11,000; g W 100 x 2 = 200; h 2 x 0 + 9 x -100 = -900.
    # Box A page 2 (T14): d 900, e 1,000, h -100. Box E (T17): 3,000 - 9,000 = -6,000. Box F (T18): 500 - 0 = 500.
    assert [(p.box, p.page_of_box, p.form_key, p.transaction_ids, p.totals) for p in r8.pages] == [
        ("A", 1, "f8949", [f"T{k}" for k in range(3, 14)], {"d": 9_900, "e": 11_000, "g": 200, "h": -900}),
        ("A", 2, "f8949_2", ["T14"], {"d": 900, "e": 1_000, "g": 0, "h": -100}),
        ("E", 1, "f8949", ["T17"], {"d": 3_000, "e": 9_000, "g": 0, "h": -6_000}),
        ("F", 1, "f8949_2", ["T18"], {"d": 500, "e": 0, "g": 0, "h": 500}),
    ]
    assert [(c.form_key, c.short_term_box, c.long_term_box) for c in r8.copies] == [("f8949", "A", "E"),
                                                                                 ("f8949_2", "A", "F")]
    assert r8.exception_1_ids == ["T1", "T2", "T15", "T16"]
    assert any(c.startswith("T18: cost basis 0") for c in r8.confirm)
    # D1 splits the short-term Exception 1 lots: T1, T2, T16 on line 1a, T5-T14 kept on box A. The face's line 1a
    # speaks of "all" of them, the instructions of "any transactions": a confirm names both sets.
    (split,) = [c for c in r8.confirm if c.startswith("Exception 1 split")]
    assert split.startswith("Exception 1 split (short-term): T1, T2, T16 on Schedule D line 1a, while T5, T6, T7, T8, "
                            "T9, T10, T11, T12, T13, T14, also eligible")
    assert "the aggregate totals from any transactions (except sales of collectibles)" in split
    # Every Schedule D input carries the tax year it was built for.
    assert {p["year"] for p in r8.schedule_d_input["form_8949_pages"]} == {2025}
    assert {t["year"] for t in r8.schedule_d_input["direct"].values()} == {2025}
    assert sd.lines == {
        "qof.no": True,
        # 1a (T1, T2, T16): 5,000.40 + 1,000 + 900 = 6,900.40 -> 6,900; 4,800.10 + 1,500 + 1,000 = 7,300.10 -> 7,300.
        "1a.d": 6_900, "1a.e": 7_300, "1a.h": -400,
        "1b.d": 10_800, "1b.e": 12_000, "1b.g": 200, "1b.h": -1_000,
        "6": 500, "7": -1_900,                                # -400 - 1,000 - 500
        "8a.d": 900, "8a.e": 700, "8a.h": 200,               # T15: sold the day after the anniversary
        "9.d": 3_000, "9.e": 9_000, "9.h": -6_000, "10.d": 500, "10.e": 0, "10.h": 500,
        "13": 300, "15": -5_000,                              # 200 - 6,000 + 500 + 300
        "16": -6_900, "21": 1_500,                            # the separate-return cap, entered positive
        "22.no": True,
    }
    assert sd.destinations == {"f1040.capital_gain": -1_500}
    carry = sd.carryover_to_next_year
    # Worksheet: 1 = 40,000 - 1,500 = 38,500; 4 = 1,500; 5 = 1,900; 8 = 400. 9 = 5,000; 11 = 0; 13 = 5,000.
    assert (carry.to_year, carry.short_term, carry.long_term, carry.taxable_income) == (2026, 400, 5_000, 38_500)


def test_e1_each_form_verifies_alone_with_its_ops_independent(e1):
    for copy, item in zip(e1["r8"].copies, e1["copies"], strict=True):
        _verify_each(item, {**IDENTITY, **copy.lines}, copy.independent)
    _verify_each(e1["sched_d"], {**IDENTITY, **e1["sd"].lines}, e1["sd"].independent)
    _verify_each(e1["f1040"], e1["f1040_values"], None)


def test_e1_verify_filing_passes_with_every_investment_check(e1):
    items = [*e1["copies"], e1["sched_d"], e1["f1040"]]
    report = verify_filing(items, independent=e1["independent"])
    assert report.ok, _fails(report)
    # The contract: "The S2 filing ... emits 14 investment checks, all PASS: rows 1b, 9 and 10 in four columns, line
    # 21 (min(-sched_d.16, 1500)) and line 7a."
    assert _investment(report, items) == dict.fromkeys(S2_INVESTMENT_CHECKS, "PASS")
    assert len(S2_INVESTMENT_CHECKS) == 14
    (line_7a,) = [c for c in report.cross_form if c.relation == _capital_gain_check(2025)]
    assert (line_7a.lhs, line_7a.rhs) == (-1_500, -1_500)
    # Box A gets both copies' pages: 9,900 + 900.
    row_1b = next(c for c in report.cross_form if c.relation.startswith("sched_d.1b.d "))
    assert "f8949 box A 9900" in row_1b.detail and "f8949_2 box A 900" in row_1b.detail
    # The 1040's line 15 is the worksheet's line 1.
    assert e1["f1040_values"][_line(2025, "taxable_income")] == e1["sd"].carryover_to_next_year.taxable_income


def test_e1_s2_under_the_call_default_moves_t5_t14_to_line_1a_and_lines_7_on_hold(tmp_path):
    # D1: with no per-lot opt-out every eligible lot takes Exception 1. 1a (T1, T2, T5-T14, T16): d 6,900.40 + 10 x
    # 900 = 15,900.40 -> 15,900; e 7,300.10 + 10 x 1,000 = 17,300.10 -> 17,300; h -1,400. Box A keeps T3-T4 on one
    # page: d 1,800, e 2,000, g 200, h 0. 7 = -1,400 + 0 - 500 = -1,900, as in the table.
    txs = [{k: v for k, v in tx.items() if k != "exception_1"} for tx in s2_transactions()]
    r8 = form_8949(2025, txs)
    assert r8.schedule_d_input["direct"]["1a"] == {
        "year": 2025, "d": 15_900, "e": 17_300,
        "transaction_ids": ["T1", "T2", *(f"T{k}" for k in range(5, 15)), "T16"]}
    # No eligible lot stays on Form 8949 (T3 and T4 carry code W), so no Exception 1 split confirm.
    assert not any(c.startswith("Exception 1 split") for c in r8.confirm)
    assert [(p.box, p.transaction_ids, p.totals) for p in r8.pages if p.part == "I"] == [
        ("A", ["T3", "T4"], {"d": 1_800, "e": 2_000, "g": 200, "h": 0})]
    assert [(c.form_key, c.short_term_box, c.long_term_box) for c in r8.copies] == [("f8949", "A", "E"),
                                                                                 ("f8949_2", None, "F")]
    sd = _s2_schedule_d(r8)
    assert (sd.lines["1a.h"], sd.lines["1b.d"], sd.lines["1b.g"], sd.lines.get("1b.h", 0)) == (-1_400, 1_800, 200, 0)
    table = _s2_schedule_d(form_8949(2025, s2_transactions()))
    assert {k: sd.lines.get(k) for k in ("6", "7", "8a.h", "9.h", "10.h", "13", "15", "16", "21", "22.no")} == {
        k: table.lines.get(k) for k in ("6", "7", "8a.h", "9.h", "10.h", "13", "15", "16", "21", "22.no")}
    assert sd.destinations == table.destinations
    assert (sd.carryover_to_next_year.short_term, sd.carryover_to_next_year.long_term) == (400, 5_000)
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    items = [*copies, _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines}),
             _fill(tmp_path, "f1040", _pack(2025, "f1040"),
                   _form_1040(2025, MFS, wages=_wages_for(2025, MFS, 40_000), capital_gain=-1_500))]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent})
    assert report.ok, _fails(report)
    assert _investment(report, items) == dict.fromkeys(S2_INVESTMENT_CHECKS, "PASS")


def test_e1_dropping_the_second_copy_fails_rows_1b_and_10(e1):
    items = [e1["copies"][0], e1["sched_d"], e1["f1040"]]
    report = verify_filing(items, independent={k: v for k, v in e1["independent"].items() if k != "f8949_2"})
    failed = {r for r, s in _investment(report, items).items() if s == "FAIL"}
    # 1b: 10,800 / 12,000 / -1,000 against copy 1's 9,900 / 11,000 / -900 (g 200 both); 10: 500 against nothing.
    assert failed == {"sched_d.1b.d == sum(f8949[A|G].short_term.2.d)", "sched_d.1b.e == sum(f8949[A|G].short_term.2.e)",
                      "sched_d.1b.h == sum(f8949[A|G].short_term.2.h)", "sched_d.10.d == sum(f8949[F|L].long_term.2.d)",
                      "sched_d.10.h == sum(f8949[F|L].long_term.2.h)"}
    assert not report.ok


def test_e1_a_form_1040_claiming_3000_fails_the_capital_gain_line(e1, tmp_path):
    # The $3,000 cap of the other statuses on the 1040 only; the 1040 is consistent with itself (9, 11a, 15 follow).
    wrong = _form_1040(2025, MFS, wages=_wages_for(2025, MFS, 40_000), capital_gain=-3_000)
    items = [*e1["copies"], e1["sched_d"], _fill(tmp_path, "f1040", _pack(2025, "f1040"), wrong)]
    report = verify_filing(items, independent=e1["independent"])
    assert {r for r, s in _investment(report, items).items() if s == "FAIL"} == {_capital_gain_check(2025)}
    (check,) = [c for c in report.cross_form if c.relation == _capital_gain_check(2025)]
    assert (check.lhs, check.rhs) == (-3_000, -1_500) and check.form_key == "f1040"
    assert _fails(report) == [f"[cross_form] {check.detail}"]       # the 1040 is consistent with itself


def test_e1_the_same_copy_attached_twice_is_counted_with_a_caution_and_fails_the_schedule_d_rows(e1):
    # Review V1: a page that repeats another row for row is not proof of a re-import (E5's confirmed identical lots,
    # each spouse's own Form 8949), so the repeat is SKIPPED with a caution and COUNTED; the Schedule D row decides.
    again = FilingItem(form_key="f8949_3", pack=_pack(2025, "f8949"), pdf_path=e1["copies"][0].pdf_path)
    items = [*e1["copies"], again, e1["sched_d"], e1["f1040"]]
    report = verify_filing(items, independent=e1["independent"])
    checks = _investment(report, items)
    repeats = {"f8949_3.short_term != f8949.short_term", "f8949_3.long_term != f8949.long_term"}
    assert {r: checks[r] for r in repeats} == dict.fromkeys(repeats, "SKIPPED")
    (repeat,) = [c for c in report.cross_form if c.relation == "f8949_3.short_term != f8949.short_term"]
    assert "counted toward Schedule D line 1b" in repeat.detail and "CONFIRM at review" in repeat.detail
    assert "may be the same statement attached twice" in repeat.detail
    # Copy f8949 (box A page 1 and box E) counted twice: 1b d 9,900 + 900 + 9,900 = 20,700 against 10,800, e 23,000
    # against 12,000, g 400 against 200, h -1,900 against -1,000; 9 d 6,000 / e 18,000 / h -12,000 against the half,
    # 9.g 0 == 0. Row 10 (box F, copy f8949_2 only), line 21 and line 7a still tie.
    fails = {r for r, s in checks.items() if s == "FAIL"}
    assert fails == {f"sched_d.1b.{c} == sum(f8949[A|G].short_term.2.{c})" for c in "degh"} | {
        f"sched_d.9.{c} == sum(f8949[E|K].long_term.2.{c})" for c in "deh"}
    assert all(checks[r] == "PASS" for r in S2_INVESTMENT_CHECKS - fails)
    row_1b = next(c for c in report.cross_form if c.relation.startswith("sched_d.1b.d "))
    assert (row_1b.lhs, row_1b.rhs) == (10_800, 20_700) and "f8949_3 box A 9900" in row_1b.detail
    assert not report.ok


def test_e1_an_ssn_written_with_dashes_on_every_form_is_one_identity(e1, tmp_path):
    # Formerly a strict xfail: the f8949 and f1040 packs write '999-88-1234' as '999881234' (format ssn_digits_only)
    # and sched_d as typed, and the identity check compared the strings. It now compares an SSN line by its 9 digits.
    dashed = {"name": NAME, "identifying_number": "999-88-1234"}
    copies = [_fill(tmp_path, c.form_key, _pack(2025, "f8949"), {**dashed, **c.lines}) for c in e1["r8"].copies]
    sched_d = _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**dashed, **e1["sd"].lines})
    f1040 = _fill(tmp_path, "f1040", _pack(2025, "f1040"), {**e1["f1040_values"], "identifying_number": "999-88-1234"})
    report = verify_filing([*copies, sched_d, f1040], independent=e1["independent"])
    assert [c.detail for c in report.identity if c.status == "FAIL"] == []
    (ssn,) = [c for c in report.identity if c.field == "identifying_number"]
    assert ssn.status == "PASS" and "(compared as SSN digits: spaces and hyphens ignored)" in ssn.detail
    assert (ssn.values["f8949"], ssn.values["sched_d"], ssn.values["f1040"]) == ("999881234", "999-88-1234",
                                                                                 "999881234")
    assert report.ok, _fails(report)
    # A different number is still a different filer.
    (tmp_path / "other").mkdir()
    other = _fill(tmp_path / "other", "sched_d", _pack(2025, "sched_d"),
                  {"name": NAME, "identifying_number": "999-88-1235", **e1["sd"].lines})
    report = verify_filing([*copies, other, f1040], independent=e1["independent"])
    assert [c.status for c in report.identity if c.field == "identifying_number"] == ["FAIL"]


# ── E2: a TY2024 loss carried into TY2025 (S2) and TY2026 (S3, rehearsal) ─────────────────────────────────────────


def ty2024_transactions() -> list[dict]:
    """A TY2024 return on every box A-F whose carryover to 2025 is exactly S2's (short-term 500, long-term 0)."""
    # Box A: 15 lots of 10 sh ALPHA, 700.40 -> 700 each against 1,000: h -300 each, -4,500 (14 rows + 1 row).
    txs = [lot(f"A{k:02d}", "10 sh ALPHA", f"2024-01-{k + 1:02d}", "2024-07-01", "700.40", "1000.00")
           for k in range(1, 16)]
    return txs + [
        lot("B1", "5 sh BETA", "2024-02-01", "2024-05-01", "1500.00", "2000.00", basis_reported=False),     # -500
        lot("C1", "3 sh GAMMA (private sale)", "2024-03-01", "2024-04-01", "1000.00", "2000.00",
            reported_on="none"),                                                                         # -1,000
        lot("D1", "20 sh DELTA", "2020-06-01", "2024-08-01", "9000.00", "4000.00"),                       # +5,000
        lot("E1", "8 sh EPSILON", "2019-01-01", "2024-09-01", "2000.00", "1500.00", basis_reported=False),  # +500
        lot("F1", "Inherited ZETA", "INHERITED", "2024-10-01", "1000.00", "2500.00", reported_on="none"),  # -1,500
    ]


@pytest.fixture(scope="module")
def chain():
    r8_2024 = form_8949(2024, ty2024_transactions(), exception_1=False)
    sd_2024 = schedule_d(2024, MFS, qof_disposed=False, **r8_2024.schedule_d_input, has_qualified_dividends=False,
                         taxable_income_before_capital_loss=40_000)
    # Each year's carryover_to_next_year goes straight back in as the next year's `carryover`, as it came back.
    c24 = sd_2024.carryover_to_next_year
    r8_2025 = form_8949(2025, s2_transactions())
    sd_2025 = _s2_schedule_d(r8_2025, carryover=c24.model_dump())
    c25 = sd_2025.carryover_to_next_year
    r8_2026 = form_8949(2026, [lot("S3", "10 sh FICT26", "2023-05-01", "2026-03-02", 2000, 1200)])
    sd_2026 = schedule_d(2026, "single", qof_disposed=False, **r8_2026.schedule_d_input, carryover=c25.model_dump(),
                         has_qualified_dividends=False, taxable_income_before_capital_loss=20_000)
    return {"r8_2024": r8_2024, "sd_2024": sd_2024, "r8_2025": r8_2025, "sd_2025": sd_2025, "r8_2026": r8_2026,
            "sd_2026": sd_2026}


def test_e2_ty2024_pages_of_14_on_boxes_a_to_f(chain):
    r8 = chain["r8_2024"]
    assert r8.rows_per_page == 14
    # Box A: rows 1-14 d 14 x 700 = 9,800, e 14,000, h -4,200; row 15 d 700, e 1,000, h -300. Each row rounds alone:
    # the 15 proceeds add to 10,506.00 with cents, the page totals to 9,800 + 700 = 10,500.
    assert [(p.part, p.box, p.page_of_box, p.pages_of_box, p.form_key, len(p.transaction_ids), p.totals)
            for p in r8.pages] == [
        ("I", "A", 1, 2, "f8949", 14, {"d": 9_800, "e": 14_000, "g": 0, "h": -4_200}),
        ("I", "A", 2, 2, "f8949_2", 1, {"d": 700, "e": 1_000, "g": 0, "h": -300}),
        ("I", "B", 1, 1, "f8949_3", 1, {"d": 1_500, "e": 2_000, "g": 0, "h": -500}),
        ("I", "C", 1, 1, "f8949_4", 1, {"d": 1_000, "e": 2_000, "g": 0, "h": -1_000}),
        ("II", "D", 1, 1, "f8949", 1, {"d": 9_000, "e": 4_000, "g": 0, "h": 5_000}),
        ("II", "E", 1, 1, "f8949_2", 1, {"d": 2_000, "e": 1_500, "g": 0, "h": 500}),
        ("II", "F", 1, 1, "f8949_3", 1, {"d": 1_000, "e": 2_500, "g": 0, "h": -1_500}),
    ]
    assert [(c.form_key, c.short_term_box, c.long_term_box) for c in r8.copies] == [
        ("f8949", "A", "D"), ("f8949_2", "A", "E"), ("f8949_3", "B", "F"), ("f8949_4", "C", None)]
    assert r8.copies[0].lines["short_term.1.row14.a"] == "10 sh ALPHA"
    assert r8.copies[2].lines["long_term.1.row01.b"] == "INHERITED"


def test_e2_ty2024_schedule_d_and_its_carryover_are_s2s(chain):
    sd = chain["sd_2024"]
    # 7 = -4,500 - 500 - 1,000 = -6,000; 15 = 5,000 + 500 - 1,500 = 4,000; 16 = -2,000; 21 = 1,500 (separate).
    assert {k: sd.lines[k] for k in ("1b.h", "2.h", "3.h", "7", "8b.h", "9.h", "10.h", "15", "16", "21")} == {
        "1b.h": -4_500, "2.h": -500, "3.h": -1_000, "7": -6_000, "8b.h": 5_000, "9.h": 500, "10.h": -1_500,
        "15": 4_000, "16": -2_000, "21": 1_500}
    assert sd.lines["1b.d"] == 10_500                      # the pages as entered, not 10,506 with cents
    assert sd.destinations == {"f1040.capital_gain": -1_500}
    assert form_line(2024, "f1040.capital_gain") == "7"
    # Worksheet: 1 = 38,500; 4 = 1,500; 5 = 6,000; 6 = 4,000 (line 15 gain); 7 = 5,500; 8 = 6,000 - 5,500 = 500.
    # Line 15 is not a loss: 9-13 are 0.
    c = sd.carryover_to_next_year
    assert (c.to_year, c.short_term, c.long_term, c.taxable_income) == (2025, 500, 0, 38_500)
    assert (c.short_term, c.long_term) == (S2_CARRYOVER["short_term"], S2_CARRYOVER["long_term"])


def test_e2_ty2024_filing_verifies_on_the_2024_blanks(chain, tmp_path):
    r8, sd = chain["r8_2024"], chain["sd_2024"]
    copies, independent = _fill_copies(tmp_path, 2024, r8)
    for copy, item in zip(r8.copies, copies, strict=True):
        _verify_each(item, {**IDENTITY, **copy.lines}, copy.independent)
    sched_d = _fill(tmp_path, "sched_d", _pack(2024, "sched_d"), {**IDENTITY, **sd.lines})
    f1040_values = _form_1040(2024, MFS, wages=_wages_for(2024, MFS, 40_000),
                              capital_gain=sd.destinations["f1040.capital_gain"])
    assert f1040_values["7"] == -1_500 and f1040_values["15"] == sd.carryover_to_next_year.taxable_income
    items = [*copies, sched_d, _fill(tmp_path, "f1040", _pack(2024, "f1040"), f1040_values)]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent})
    assert report.ok, _fails(report)
    rows = {"1b": "short_term", "2": "short_term", "3": "short_term", "8b": "long_term", "9": "long_term",
            "10": "long_term"}
    assert _investment(report, items) == dict.fromkeys(
        _row_checks(2024, rows) | {_capital_gain_check(2024), "sched_d.21 == min(-sched_d.16, 1500)"}, "PASS")


def test_e2_the_2024_carryover_enters_2025_lines_6_and_14(chain):
    sd = chain["sd_2025"]
    # The TY2024 worksheet's 500 / 0 is S2's carryover: line 6 = 500, line 14 blank, every S2 line unchanged.
    assert (sd.lines["6"], "14" in sd.lines, sd.lines["7"], sd.lines["15"], sd.lines["16"], sd.lines["21"]) == (
        500, False, -1_900, -5_000, -6_900, 1_500)
    # The source is derived from the carryover passed back: its year and its worksheet basis (read on the final 2025
    # instructions).
    c24 = chain["sd_2024"].carryover_to_next_year
    assert c24.basis.endswith("read on the final revision, i1040sd--2025.pdf.")
    assert sd.sources["6"] == [f"calc schedule_d carryover_to_next_year from TY2024: {c24.basis}"]
    assert sd.inputs["carryover"] == {"short_term": 500, "long_term": 0, "source": sd.sources["6"][0]}
    c = sd.carryover_to_next_year
    assert (c.to_year, c.short_term, c.long_term) == (2026, 400, 5_000)
    assert c.basis.endswith("which were read only on the IRS DRAFT at https://www.irs.gov/pub/irs-dft/i1040sd--dft.pdf, "
                            "dated Dec 2, 2026: not final.")
    # D3: the 2025 -> 2026 worksheet was read only on the DRAFT 2026 instructions, in the confirm and (once calc lists
    # 2026) in the worksheet's citation.
    assert any("DRAFT" in x and "irs-dft/i1040sd--dft.pdf" in x and "Dec 2, 2026" in x for x in sd.confirm)
    if 2026 in calc._CAPITAL_LOSS_VERIFIED_REVISIONS:
        assert any("read on the DRAFT 2026 instructions" in c.source and "i1040sd--dft.pdf" in c.source
                   and "Dec 2, 2026" in c.source for c in sd.citations)


def test_e2_the_2025_carryover_enters_the_2026_rehearsal(chain):
    sd = chain["sd_2026"]
    # S3: 8a 2,000 - 1,200 = 800; 6 = 400 -> 7 = -400; 14 = 5,000 -> 15 = 800 - 5,000 = -4,200; 16 = -4,600;
    # 21 = min(4,600, 3,000) = 3,000 (single); Form 1040 line 7a = -3,000.
    assert sd.lines == {"qof.no": True, "6": 400, "7": -400, "8a.d": 2_000, "8a.e": 1_200, "8a.h": 800,
                        "14": 5_000, "15": -4_200, "16": -4_600, "21": 3_000, "22.no": True}
    assert sd.destinations == {"f1040.capital_gain": -3_000}
    assert chain["r8_2026"].schedule_d_input == {"direct": {"8a": {"year": 2026, "d": 2_000, "e": 1_200,
                                                                   "transaction_ids": ["S3"]}}}
    c25 = chain["sd_2025"].carryover_to_next_year
    assert sd.sources["6"] == sd.sources["14"] == [f"calc schedule_d carryover_to_next_year from TY2025: {c25.basis}"]
    # A rehearsal: the knowledge pack is provisional and both the draft instructions and the draft 8949 are named.
    assert provisional_marker("federal", 2026) is not None
    assert any("REHEARSAL" in x and "i1040sd--dft.pdf" in x for x in sd.confirm)
    assert any("Form 8949 for 2026 is only a DRAFT" in x and "f8949--dft.pdf" in x for x in sd.confirm)
    assert chain["r8_2026"].confirm[0].startswith("REHEARSAL ONLY: the 2026 Form 8949 is the IRS DRAFT")
    c = sd.carryover_to_next_year
    if 2026 in calc._CAPITAL_LOSS_VERIFIED_REVISIONS:
        # Worksheet: 1 = 20,000 - 3,000 = 17,000; 4 = 3,000; 5 = 400; 6 = 0; 7 = 3,000; 8 = 0; 9 = 4,200; 10 = 0;
        # 11 = 3,000 - 400 = 2,600; 12 = 2,600; 13 = 4,200 - 2,600 = 1,600.
        assert (c.to_year, c.short_term, c.long_term, c.taxable_income) == (2027, 0, 1_600, 17_000)
        # No 2027 instructions exist: the citation says the worksheet is quoted and must be re-verified.
        assert any("2027 instructions, which had not published" in x.source and "RE-VERIFY" in x.source
                   for x in sd.citations)
        # Review SD-7: the 2027 instructions are not posted, so a confirm asks for a re-verify too.
        assert any(x.startswith("The worksheet that carries a 2026 loss into 2027 is printed in the 2027 Instructions "
                                "for Schedule D, which are not posted") and "Re-verify" in x for x in sd.confirm)
        assert "which are not posted" in c.basis
    else:
        assert c is None
        assert any("_CAPITAL_LOSS_VERIFIED_REVISIONS" in x and "2027" in x for x in sd.confirm)


def test_e2_ty2026_rehearsal_filing_verifies_only_in_rehearsal(chain, tmp_path):
    sd = chain["sd_2026"]
    sched_d = _fill(tmp_path, "sched_d", _pack(2026, "sched_d"), {**IDENTITY, **sd.lines}, rehearsal=True)
    f1040_values = _form_1040(2026, "single", wages=_wages_for(2026, "single", 20_000),
                              capital_gain=sd.destinations["f1040.capital_gain"])
    f1040 = _fill(tmp_path, "f1040", _pack(2026, "f1040"), f1040_values, rehearsal=True)
    items = [sched_d, f1040]
    with pytest.raises(ProvisionalPackError, match="planning_only"):
        verify_filing(items)
    report = verify_filing(items, independent={"sched_d": sd.independent}, rehearsal=True)
    assert report.ok, _fails(report)
    assert _investment(report, items) == {_capital_gain_check(2026): "PASS",
                                          "sched_d.21 == min(-sched_d.16, 3000)": "PASS"}
    if sd.carryover_to_next_year is not None:
        assert f1040_values[_line(2026, "taxable_income")] == sd.carryover_to_next_year.taxable_income


def test_e2_a_2024_copy_in_a_2025_filing_fails_the_tax_year_check(chain, e1, tmp_path):
    (old,), _ = _fill_copies(tmp_path, 2024, form_8949(2024, [lot("Z1", "10 sh ALPHA", "2024-01-02", "2024-07-01",
                                                                   "700.00", "1000.00")], exception_1=False))
    old = FilingItem(form_key="f8949_3", pack=old.pack, pdf_path=old.pdf_path)
    items = [*e1["copies"], old, e1["sched_d"], e1["f1040"]]
    report = verify_filing(items)
    (year,) = [c for c in report.cross_form if c.relation == "f8949_3.tax_year == sched_d.tax_year"]
    assert year.status == "FAIL" and "2024" in year.detail
    # Not counted: the 2025 rows still tie to the two 2025 copies.
    assert _investment(report, items)["sched_d.1b.d == sum(f8949[A|G].short_term.2.d)"] == "PASS"
    assert not report.ok


def test_e2_another_years_pages_totals_or_carryover_are_refused_before_any_paper(chain):
    # calc form_8949 stamps each schedule_d_input entry with its year, and a carryover_to_next_year carries to_year:
    # schedule_d refuses either on the wrong year, so the mix-up never reaches the paper (where only verify_filing's
    # tax_year check would see it).
    with pytest.raises(ValueError, match=r"^schedule_d REFUSED: form_8949_pages\[0\] is a TY2024 Form 8949 page on "
                                         r"a TY2025 Schedule D") as info:
        schedule_d(2025, MFS, qof_disposed=False, **chain["r8_2024"].schedule_d_input, has_qualified_dividends=False)
    assert str(info.value).endswith(NO_NUMBER)
    with pytest.raises(ValueError, match=r"^schedule_d REFUSED: direct\['8a'\] is a TY2026 line 8a total on a TY2025 "
                                         r"Schedule D") as info:
        schedule_d(2025, MFS, qof_disposed=False, **chain["r8_2026"].schedule_d_input, has_qualified_dividends=False)
    assert str(info.value).endswith(NO_NUMBER)
    # TY2024's carryover (to_year 2025) passed to the TY2026 return skips a year.
    with pytest.raises(ValueError, match=r"^schedule_d REFUSED: carryover is a carryover_to_next_year for TY2025 "
                                         r"\(worked on a TY2024 Schedule D\), not for TY2026: wrong year") as info:
        schedule_d(2026, "single", qof_disposed=False, **chain["r8_2026"].schedule_d_input,
                   carryover=chain["sd_2024"].carryover_to_next_year.model_dump(), has_qualified_dividends=False)
    assert str(info.value).endswith(NO_NUMBER)
    # The same year's entries pass as they came back (the chain fixture runs them).
    assert {p["year"] for p in chain["r8_2024"].schedule_d_input["form_8949_pages"]} == {2024}


# ── E3: thirty box A lots, more than one page ──────────────────────────────────────────────────────────────────────


def _thirty_lots(year: int) -> list[dict]:
    # Lot k: proceeds (900 + k).49 -> 900 + k; basis 1,000; h = k - 100. One description, a date per lot.
    return [lot(f"M{k:02d}", "10 sh MULTI", f"{year}-01-{k:02d}", f"{year}-11-02", f"{900 + k}.49", "1000.00")
            for k in range(1, 31)]


# 2025, 11 rows: k 1-11 d 9,900 + 66 = 9,966; k 12-22 d 9,900 + 187 = 10,087; k 23-30 d 7,200 + 212 = 7,412.
# 2024, 14 rows: k 1-14 d 12,600 + 105 = 12,705; k 15-28 d 12,600 + 301 = 12,901; k 29-30 d 1,800 + 59 = 1,859.
# Both add to d 27,465, e 30,000, h -2,535 (27,479.70 with cents: each row is rounded on its own). 2026 (the draft
# face, a rehearsal) prints 2025's 11 rows.
_ELEVEN = [(11, {"d": 9_966, "e": 11_000, "g": 0, "h": -1_034}), (11, {"d": 10_087, "e": 11_000, "g": 0, "h": -913}),
           (8, {"d": 7_412, "e": 8_000, "g": 0, "h": -588})]
E3_PAGES = {
    2025: _ELEVEN,
    2024: [(14, {"d": 12_705, "e": 14_000, "g": 0, "h": -1_295}),
           (14, {"d": 12_901, "e": 14_000, "g": 0, "h": -1_099}), (2, {"d": 1_859, "e": 2_000, "g": 0, "h": -141})],
    2026: _ELEVEN,
}
E3_PAGES[2023] = E3_PAGES[2024]                           # 2023 prints 14 rows too


@pytest.mark.parametrize("year", [2025, 2024, 2026, 2023])
def test_e3_thirty_box_a_lots_fill_three_pages_and_line_1b_adds_them_all(year, tmp_path):
    # The calc half runs for every year; the fill skips when the year's blank is not cached (the 2023 Form 8949).
    rehearsal = year == 2026
    r8 = form_8949(year, _thirty_lots(year), exception_1=False)
    assert [(len(p.transaction_ids), p.totals) for p in r8.pages] == E3_PAGES[year]
    assert [(p.box, p.page_of_box, p.pages_of_box, p.form_key) for p in r8.pages] == [
        ("A", n, 3, key) for n, key in ((1, "f8949"), (2, "f8949_2"), (3, "f8949_3"))]
    assert [c.long_term_box for c in r8.copies] == [None, None, None]
    sd = schedule_d(year, "single", qof_disposed=False, **r8.schedule_d_input, has_qualified_dividends=False,
                    taxable_income_before_capital_loss=30_000)
    for column in "degh":
        assert sd.lines.get(f"1b.{column}", 0) == sum(c.independent.get(f"short_term.2.{column}", 0)
                                                      for c in r8.copies)
    assert (sd.lines["1b.d"], sd.lines["1b.e"], sd.lines["1b.h"]) == (27_465, 30_000, -2_535)
    # 7 = 16 = -2,535; 21 = 2,535 (below the 3,000 cap); the Form 1040 capital gain line -2,535.
    assert (sd.lines["16"], sd.lines["21"], sd.destinations["f1040.capital_gain"]) == (-2_535, 2_535, -2_535)
    copies, independent = _fill_copies(tmp_path, year, r8, rehearsal=rehearsal)
    items = [*copies, _fill(tmp_path, "sched_d", _pack(year, "sched_d"), {**IDENTITY, **sd.lines}, rehearsal=rehearsal),
             _fill(tmp_path, "f1040", _pack(year, "f1040"),
                   _form_1040(year, "single", wages=_wages_for(year, "single", 30_000), capital_gain=-2_535),
                   rehearsal=rehearsal)]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent}, rehearsal=rehearsal)
    assert report.ok, _fails(report)
    assert _investment(report, items) == dict.fromkeys(
        _row_checks(year, {"1b": "short_term"}) | {_capital_gain_check(year), "sched_d.21 == min(-sched_d.16, 3000)"},
        "PASS")
    row_1b = next(c for c in report.cross_form if c.relation.startswith("sched_d.1b.d "))
    pages = E3_PAGES[year]
    assert (f"f8949 box A {pages[0][1]['d']} + f8949_2 box A {pages[1][1]['d']} + f8949_3 box A {pages[2][1]['d']}"
            in row_1b.detail)


# ── E4: the same stock, different lots ─────────────────────────────────────────────────────────────────────────────


def _same_stock_lots() -> list[dict]:
    # One description, one sale date (2025-09-15), 900 proceeds and 1,000 basis on every lot; only the acquisition
    # date differs (and L5 carries a wash sale).
    return [
        lot("L1", "10 sh SAMECO", "2023-03-01", "2025-09-15", 900, 1000),             # long
        lot("L2", "10 sh SAMECO", "2024-09-14", "2025-09-15", 900, 1000),             # long: the day after
        lot("L3", "10 sh SAMECO", "2024-09-15", "2025-09-15", 900, 1000),             # short: exactly one year
        lot("L4", "10 sh SAMECO", "2025-01-10", "2025-09-15", 900, 1000),             # short
        lot("L5", "10 sh SAMECO", "2025-08-20", "2025-09-15", 900, 1000,
            adjustments=[{"code": "W", "amount": 100}]),                              # short, loss disallowed
    ]


def test_e4_same_stock_lots_are_not_duplicates_and_each_lands_in_its_part():
    r8 = form_8949(2025, _same_stock_lots(), exception_1=False)
    route = {t.id: (t.term, t.route, t.box, t.form_key, t.codes) for t in r8.transactions}
    assert route == {"L1": ("long", "form_8949", "D", "f8949", ""), "L2": ("long", "form_8949", "D", "f8949", ""),
                     "L3": ("short", "form_8949", "A", "f8949", ""), "L4": ("short", "form_8949", "A", "f8949", ""),
                     "L5": ("short", "form_8949", "A", "f8949", "W")}
    w_row = next(t for t in r8.transactions if t.id == "L5")
    # (h) = 900 - 1,000 + 100 = 0: the wash sale takes the loss away and never makes a gain.
    assert w_row.columns == {"d": 900, "e": 1_000, "g": 100, "h": 0} and w_row.columns["h"] <= 0
    (part_i, part_ii) = r8.pages
    assert (part_i.box, part_i.transaction_ids, part_i.codes, part_i.totals) == (
        "A", ["L3", "L4", "L5"], ["W"], {"d": 2_700, "e": 3_000, "g": 100, "h": -200})
    assert (part_ii.box, part_ii.transaction_ids, part_ii.totals) == (
        "D", ["L1", "L2"], {"d": 1_800, "e": 2_000, "g": 0, "h": -200})
    # Under the call default, the four lots without a code take Exception 1 (L3, L4 -> 1a; L1, L2 -> 8a); the W lot
    # cannot ("doesn't show any adjustments") and stays on box A.
    default = form_8949(2025, _same_stock_lots())
    assert default.schedule_d_input["direct"] == {
        "1a": {"year": 2025, "d": 1_800, "e": 2_000, "transaction_ids": ["L3", "L4"]},
        "8a": {"year": 2025, "d": 1_800, "e": 2_000, "transaction_ids": ["L1", "L2"]}}
    assert [p.transaction_ids for p in default.pages] == [["L5"]]
    sd = schedule_d(2025, "single", qof_disposed=False, **r8.schedule_d_input, has_qualified_dividends=False)
    # 1b h -200, 8b h -200; 16 = -400; 21 = 400.
    assert (sd.lines["1b.g"], sd.lines["1b.h"], sd.lines["8b.h"], sd.lines["16"], sd.lines["21"]) == (
        100, -200, -200, -400, 400)


def test_e4_the_exactly_one_year_lot_the_broker_calls_long_is_refused_until_term_short_then_takes_code_t():
    # L3 is held exactly one year (short by its dates), but its 1099-B box 2 says long. Box 2 may be right (a tacked
    # holding period, Pub 550) or wrong (code T), so the op does not guess (review F8949-1): it refuses and names both
    # ways out.
    lots = _same_stock_lots()
    lots[2]["reported_term"] = "long"
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction L3: reported_term says long-term \(box 2 "
                                         r"of the Form 1099-B\), but the dates .* give short-term") as info:
        form_8949(2025, lots)
    assert "holding_period_start" in str(info.value) and 'pass term "short"' in str(info.value)
    assert str(info.value).endswith(NO_NUMBER)
    # The filer's records say box 2 is wrong: term "short" -> Part I, box A, code T, column (g) -0-.
    lots[2]["term"] = "short"
    r8 = form_8949(2025, lots)
    l3 = next(t for t in r8.transactions if t.id == "L3")
    assert (l3.term, l3.route, l3.box, l3.codes, l3.columns) == (
        "short", "form_8949", "A", "T", {"d": 900, "e": 1_000, "g": 0, "h": -100})
    assert any(c.startswith("L3: the statement's box 2 says long-term") for c in r8.confirm)
    assert "L3" not in r8.exception_1_ids


# A wash sale and its replacement (fictitious). WS1: bought 2023-06-01, sold 2025-03-03 at a $200 loss, all of it
# disallowed (code W 200) because WS2 was bought 2025-03-20; WS2's basis carries the $200 (1,000 + 200 = 1,200). WS2's
# holding period "includes the period you held the old stock or securities" (Pub 550): the 641 days WS1 was held
# (2023-06-01 to 2025-03-03) counted back from 2025-03-20 start it on 2023-06-18, so WS2, sold 2025-11-14, is
# long-term, as its box 2 says, though column (b) prints 03/20/2025.
WS_BASIS = "wash-sale replacement for WS1 (10 sh WASHCO bought 2023-06-01, sold at a loss 2025-03-03)"


def _wash_sale_lots(**replacement) -> list[dict]:
    return [lot("WS1", "10 sh WASHCO", "2023-06-01", "2025-03-03", "800.00", "1000.00",
                adjustments=[{"code": "W", "amount": 200}]),
            lot("WS2", "10 sh WASHCO", "2025-03-20", "2025-11-14", "1500.00", "1200.00", reported_term="long",
                **replacement)]


def test_e4_a_wash_sale_replacement_with_holding_period_start_lands_in_part_ii_without_code_t(tmp_path):
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction WS2: reported_term says long-term"):
        form_8949(2025, _wash_sale_lots(exception_1=False))         # the dates alone say short: not guessed
    r8 = form_8949(2025, _wash_sale_lots(exception_1=False, holding_period_start="2023-06-18",
                                         holding_period_basis=WS_BASIS))
    route = {t.id: (t.term, t.box, t.row, t.codes, t.columns) for t in r8.transactions}
    assert route == {"WS1": ("long", "D", "long_term.1.row01", "W", {"d": 800, "e": 1_000, "g": 200, "h": 0}),
                     "WS2": ("long", "D", "long_term.1.row02", "", {"d": 1_500, "e": 1_200, "h": 300})}
    (page,) = r8.pages
    assert (page.part, page.box, page.codes, page.totals) == ("II", "D", ["W"],
                                                              {"d": 2_300, "e": 2_200, "g": 200, "h": 300})
    (copy,) = r8.copies
    assert (copy.lines["long_term.1.row02.b"], copy.lines["long_term.1.row02.c"]) == ("03/20/2025", "11/14/2025")
    assert "long_term.1.row02.f" not in copy.lines                  # no code T: box 2 is right
    (tacked,) = [c for c in r8.confirm if c.startswith("WS2: the holding period runs from holding_period_start")]
    assert "Pub. 550 (2025), chapter 4, for a wash sale" in tacked
    assert ("Your holding period for substantially identical stock or securities you acquire in a wash sale "
            "includes the period you held the old stock or securities.") in tacked
    assert r8.inputs["transactions"][1]["holding_period_start"] == "2023-06-18"
    # Under the call default the same lot is long-term too: Schedule D line 8a (Exception 1), never Part I.
    default = form_8949(2025, _wash_sale_lots(holding_period_start="2023-06-18", holding_period_basis=WS_BASIS))
    assert default.schedule_d_input["direct"] == {"8a": {"year": 2025, "d": 1_500, "e": 1_200,
                                                         "transaction_ids": ["WS2"]}}
    # Schedule D: 8b d 2,300, e 2,200, g 200, h 300; 15 = 16 = 300, a gain; 17 Yes; 20 Yes (no 18 / 19, no Form 4952).
    sd = schedule_d(2025, "single", qof_disposed=False, **r8.schedule_d_input, form_4952_filed=False)
    assert sd.lines == {"qof.no": True, "7": 0, "8b.d": 2_300, "8b.e": 2_200, "8b.g": 200, "8b.h": 300, "15": 300,
                        "16": 300, "17.yes": True, "20.yes": True}
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    _verify_each(copies[0], {**IDENTITY, **copy.lines}, copy.independent)
    items = [*copies, _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines}),
             _fill(tmp_path, "f1040", _pack(2025, "f1040"), _form_1040(2025, "single", wages=40_000, capital_gain=300))]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent})
    assert report.ok, _fails(report)
    assert _investment(report, items) == dict.fromkeys(
        _row_checks(2025, {"8b": "long_term"}) | {_capital_gain_check(2025), "sched_d.21 == 0 when sched_d.16 >= 0"},
        "PASS")


def test_e4_a_wash_sale_above_the_loss_is_refused():
    lots = _same_stock_lots()
    lots[4]["adjustments"] = [{"code": "W", "amount": 150}]
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: .*code W \$150 is more than the row's loss") as info:
        form_8949(2025, lots)
    assert str(info.value).endswith(NO_NUMBER)


# ── E4b: codes, signed column (g), digital-asset boxes and a gain, on paper ──────────────────────────────────────


def _coded_and_digital_lots() -> list[dict]:
    return [
        # Box A, W with -0- (D2): "If no part of the loss is a nondeductible loss from a wash sale transaction, enter
        # -0- in column (g)": d 900, e 1,000, g 0, h -100.
        lot("W0", "10 sh WZERO", "2025-01-02", "2025-03-03", 900, 1000, adjustments=[{"code": "W", "amount": 0}]),
        # Box B, E (selling expenses, a negative adjustment): g -25.60 -> -26; h 1,000 - 800 - 26 = 174.
        lot("E1", "10 sh FEES", "2025-01-02", "2025-03-04", 1000, 800, basis_reported=False,
            adjustments=[{"code": "E", "amount": "-25.60"}]),
        # Box G and box J (Form 1099-DA, basis reported), kept on Form 8949: 1,200 - 1,500 = -300; 5,000 - 1,500 =
        # 3,500.
        lot("G1", "0.5 FICTCOIN", "2025-01-02", "2025-03-05", 1200, 1500, reported_on="1099-DA", exception_1=False),
        lot("J1", "2 FICTCOIN", "2023-01-02", "2025-03-05", 5000, 1500, reported_on="1099-DA", exception_1=False),
        # Box D: 9,000 - 3,000 = 6,000.
        lot("D1", "10 sh LONGGAIN", "2020-01-02", "2025-04-05", 9000, 3000, exception_1=False),
    ]


def test_e4b_codes_digital_assets_and_a_gain_round_trip_through_the_2025_blanks(tmp_path):
    r8 = form_8949(2025, _coded_and_digital_lots())
    # Part I in face box order A, B, G; Part II D, J. Copy n pairs the n-th Part I page with the n-th Part II page.
    assert [(p.box, p.form_key, p.codes, p.totals) for p in r8.pages] == [
        ("A", "f8949", ["W"], {"d": 900, "e": 1_000, "g": 0, "h": -100}),
        ("B", "f8949_2", ["E"], {"d": 1_000, "e": 800, "g": -26, "h": 174}),
        ("G", "f8949_3", [], {"d": 1_200, "e": 1_500, "g": 0, "h": -300}),
        ("D", "f8949", [], {"d": 9_000, "e": 3_000, "g": 0, "h": 6_000}),
        ("J", "f8949_2", [], {"d": 5_000, "e": 1_500, "g": 0, "h": 3_500}),
    ]
    assert r8.copies[0].lines["short_term.1.row01.f"] == "W" and r8.copies[0].lines["short_term.1.row01.g"] == 0
    assert any(c.startswith("W0: code W with -0- in column (g)") for c in r8.confirm)
    assert any(c.startswith("G1, J1: box G/J") for c in r8.confirm)
    # Schedule D: 1b = A + G: d 2,100, e 2,500, h -400; 2 = B: g -26, h 174; 7 = -226. 8b = D + J: d 14,000,
    # e 4,500, h 9,500; 13 = 100; 15 = 9,600; 16 = 9,374, a gain: 17 Yes (15 and 16 both gains), 20 Yes (no 18/19,
    # no Form 4952), lines 21 and 22 not completed.
    sd = schedule_d(2025, "single", qof_disposed=False, **r8.schedule_d_input, form_4952_filed=False,
                    capital_gain_distributions=[{"amount": 100, "source": "Sample Fund 1099-DIV 2025, box 2a"}])
    assert sd.lines == {"qof.no": True, "1b.d": 2_100, "1b.e": 2_500, "1b.h": -400, "2.d": 1_000, "2.e": 800,
                        "2.g": -26, "2.h": 174, "7": -226, "8b.d": 14_000, "8b.e": 4_500, "8b.h": 9_500, "13": 100,
                        "15": 9_600, "16": 9_374, "17.yes": True, "20.yes": True}
    assert sd.destinations == {"f1040.capital_gain": 9_374}
    assert sd.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    for copy, item in zip(r8.copies, copies, strict=True):
        _verify_each(item, {**IDENTITY, **copy.lines}, copy.independent)
    items = [*copies, _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines}),
             _fill(tmp_path, "f1040", _pack(2025, "f1040"),
                   _form_1040(2025, "single", wages=60_000, capital_gain=9_374, digital_assets=True))]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent})
    assert report.ok, _fails(report)
    rows = {"1b": "short_term", "2": "short_term", "8b": "long_term"}
    assert _investment(report, items) == dict.fromkeys(
        _row_checks(2025, rows) | {_capital_gain_check(2025), "sched_d.21 == 0 when sched_d.16 >= 0"}, "PASS")
    row_1b_h = next(c for c in report.cross_form if c.relation.startswith("sched_d.1b.h "))
    assert "f8949 box A -100 + f8949_3 box G -300" in row_1b_h.detail
    assert next(c for c in report.cross_form if c.relation.startswith("sched_d.2.g ")).lhs == -26


# ── E5: a statement imported twice ─────────────────────────────────────────────────────────────────────────────────


def test_e5_the_same_1099_b_lot_twice_is_refused_unless_both_are_confirmed():
    sale = lot("R1", "25 sh REPEAT", "2025-02-03", "2025-06-02", "2,500.00", "2000.00")
    again = {**sale, "id": "R1-second-download", "source": "Sample Brokerage 1099-B (downloaded again)"}
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: .*are identical") as info:
        form_8949(2025, [sale, again])
    assert str(info.value).endswith(NO_NUMBER)
    with pytest.raises(ValueError, match=r"are identical"):              # one confirmation is not enough
        form_8949(2025, [{**sale, "allow_identical": True}, again])
    both = form_8949(2025, [{**sale, "allow_identical": True}, {**again, "allow_identical": True}])
    assert both.schedule_d_input["direct"] == {"1a": {"year": 2025, "d": 5_000, "e": 4_000,
                                                      "transaction_ids": ["R1", "R1-second-download"]}}


def test_e5_schedule_d_refuses_a_lot_both_on_a_page_and_in_line_1a():
    r8 = form_8949(2025, s2_transactions())
    pages = r8.schedule_d_input["form_8949_pages"]
    direct = {**r8.schedule_d_input["direct"]}
    direct["1a"] = {**direct["1a"], "transaction_ids": [*direct["1a"]["transaction_ids"], "T3"]}   # T3 is on page 1
    with pytest.raises(ValueError, match=r"^schedule_d REFUSED: .*double counting") as info:
        schedule_d(2025, MFS, qof_disposed=False, form_8949_pages=pages, direct=direct, has_qualified_dividends=False)
    assert "'T3'" in str(info.value) and str(info.value).endswith(NO_NUMBER)


def test_e5_schedule_d_refuses_the_same_statement_total_twice_unless_distinct():
    total = {"box": "B", "d": 2_000, "e": 2_600, "g": 0, "h": -600, "source": "Sample Brokerage 1099-B summary, box B"}
    with pytest.raises(ValueError, match=r"^schedule_d REFUSED: .*re-imported") as info:
        schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[total, total], has_qualified_dividends=False)
    assert str(info.value).endswith(NO_NUMBER)
    marked = {**total, "distinct": True}
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[marked, marked], has_qualified_dividends=False)
    assert (r.lines["2.d"], r.lines["2.e"], r.lines["2.h"]) == (4_000, 5_200, -1_200)


K1_SOURCE = "Sample Partners LP Schedule K-1 (Form 1065) 2025"


def test_e5_one_k1_with_equal_amounts_on_lines_5_and_12_is_two_entries_and_verifies(tmp_path):
    # Review SD-3: one Schedule K-1 whose net short-term and net long-term results are equal goes on line 5 ("Net
    # short-term gain or (loss) from partnerships, S corporations, estates, and trusts from Schedule(s) K-1") and line
    # 12 (the long-term one). Same source, same amount, different lines: not a re-import. The same line twice still is.
    k1 = [{"line": "5", "amount": "-1,200.00", "source": K1_SOURCE},
          {"line": "12", "amount": "-1,200.00", "source": K1_SOURCE}]
    with pytest.raises(ValueError, match=r"^schedule_d REFUSED: k1\[0\] and k1\[1\] carry the same source") as info:
        schedule_d(2025, "single", qof_disposed=False, k1=[k1[0], k1[0]], has_qualified_dividends=False)
    assert str(info.value).endswith(NO_NUMBER)
    # 7 = -1,200; 15 = -1,200; 16 = -2,400; 21 = 2,400 (below the 3,000 cap); Form 1040 line 7a -2,400. Worksheet:
    # 1 = 30,000 - 2,400 = 27,600; the whole loss is deducted, so nothing carries.
    sd = schedule_d(2025, "single", qof_disposed=False, k1=k1, has_qualified_dividends=False,
                    taxable_income_before_capital_loss=30_000)
    assert sd.lines == {"qof.no": True, "5": -1_200, "7": -1_200, "12": -1_200, "15": -1_200, "16": -2_400,
                        "21": 2_400, "22.no": True}
    assert sd.sources == {"5": [K1_SOURCE], "12": [K1_SOURCE]}
    assert sd.destinations == {"f1040.capital_gain": -2_400}
    carry = sd.carryover_to_next_year
    assert (carry.short_term, carry.long_term, carry.taxable_income) == (0, 0, 27_600)
    sched_d = _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines})
    _verify_each(sched_d, {**IDENTITY, **sd.lines}, sd.independent)
    f1040_values = _form_1040(2025, "single", wages=_wages_for(2025, "single", 30_000), capital_gain=-2_400)
    assert f1040_values[_line(2025, "taxable_income")] == carry.taxable_income
    items = [sched_d, _fill(tmp_path, "f1040", _pack(2025, "f1040"), f1040_values)]
    report = verify_filing(items, independent={"sched_d": sd.independent})
    assert report.ok, _fails(report)
    # No Form 8949 and every Form 8949 row blank: only the capital gain line and the line 21 cap are checked.
    assert _investment(report, items) == {_capital_gain_check(2025): "PASS",
                                          "sched_d.21 == min(-sched_d.16, 3000)": "PASS"}


def test_e5_confirmed_identical_lots_on_two_identical_pages_verify(tmp_path):
    # Formerly a strict xfail: verify_filing FAILed and dropped the second of two identical pages that calc form_8949
    # itself laid out from 22 lots the filer confirmed with allow_identical. Now (review V1) the repeat is SKIPPED with
    # a caution and counted, so Schedule D line 2 ties to both pages and the filing passes.
    lots = [lot(f"I{k:02d}", "10 sh TWIN", "2025-02-03", "2025-06-02", "900.00", "1000.00", basis_reported=False,
                allow_identical=True, source=f"Sample Brokerage 1099-B 2025, row {k}") for k in range(1, 23)]
    r8 = form_8949(2025, lots)
    assert [(p.box, p.totals) for p in r8.pages] == [("B", {"d": 9_900, "e": 11_000, "g": 0, "h": -1_100})] * 2
    sd = schedule_d(2025, "single", qof_disposed=False, **r8.schedule_d_input, has_qualified_dividends=False)
    assert (sd.lines["2.d"], sd.lines["2.h"], sd.lines["21"]) == (19_800, -2_200, 2_200)
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    items = [*copies, _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines}),
             _fill(tmp_path, "f1040", _pack(2025, "f1040"),
                   _form_1040(2025, "single", wages=_wages_for(2025, "single", 30_000), capital_gain=-2_200))]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent})
    assert report.ok, _fails(report)
    checks = _investment(report, items)
    assert checks == {**dict.fromkeys(_row_checks(2025, {"2": "short_term"}) | {
        _capital_gain_check(2025), "sched_d.21 == min(-sched_d.16, 3000)"}, "PASS"),
        "f8949_2.short_term != f8949.short_term": "SKIPPED"}
    (repeat,) = [c for c in report.cross_form if c.relation == "f8949_2.short_term != f8949.short_term"]
    assert "counted toward Schedule D line 2" in repeat.detail and "allow_identical" in repeat.detail
    row_2 = next(c for c in report.cross_form if c.relation.startswith("sched_d.2.d "))
    assert (row_2.lhs, row_2.rhs) == (19_800, 19_800)
    assert "f8949 box B 9900" in row_2.detail and "f8949_2 box B 9900" in row_2.detail


# ── E6: a married-filing-separately loss ───────────────────────────────────────────────────────────────────────────


def _mfs_loss():
    # Box B: 1,000 - 6,000 = -5,000; 7 = 16 = -5,000.
    r8 = form_8949(2025, [lot("V1", "60 sh VOLATILE", "2025-01-06", "2025-04-01", "1000.00", "6000.00",
                              basis_reported=False)])
    return r8, lambda status: schedule_d(2025, status, qof_disposed=False, **r8.schedule_d_input,
                                         has_qualified_dividends=False, taxable_income_before_capital_loss=30_000)


def test_e6_mfs_caps_the_loss_at_1500_and_carries_the_rest():
    _, sd_for = _mfs_loss()
    mfs, single = sd_for(MFS), sd_for("single")
    # Separate: 21 = min(5,000, 1,500) = 1,500. Worksheet: 1 = 28,500; 4 = 1,500; 5 = 5,000; 7 = 1,500; 8 = 3,500.
    assert (mfs.lines["16"], mfs.lines["21"], mfs.destinations["f1040.capital_gain"]) == (-5_000, 1_500, -1_500)
    assert (mfs.carryover_to_next_year.short_term, mfs.carryover_to_next_year.long_term) == (3_500, 0)
    assert any("$1,500" in x and "separate return" in x for x in mfs.confirm)
    # Any other status: 21 = 3,000; 8 = 5,000 - 3,000 = 2,000.
    assert (single.lines["21"], single.carryover_to_next_year.short_term) == (3_000, 2_000)


def test_e6_a_separate_return_claiming_3000_fails_verify_filing(tmp_path):
    r8, sd_for = _mfs_loss()
    sd = sd_for(MFS)
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    wages = _wages_for(2025, MFS, 30_000)
    good = [*copies, _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines}),
            _fill(tmp_path, "f1040", _pack(2025, "f1040"), _form_1040(2025, MFS, wages=wages, capital_gain=-1_500))]
    independent["sched_d"] = sd.independent
    report = verify_filing(good, independent=independent)
    assert report.ok, _fails(report)
    assert _investment(report, good)["sched_d.21 == min(-sched_d.16, 1500)"] == "PASS"
    # The other statuses' $3,000 on line 21, carried to the 1040 consistently (line 7a agrees with line 21).
    claimed = tmp_path / "claims"
    claimed.mkdir()
    wrong = [*copies, _fill(claimed, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines, "21": 3_000}),
             _fill(claimed, "f1040", _pack(2025, "f1040"), _form_1040(2025, MFS, wages=wages, capital_gain=-3_000))]
    report = verify_filing(wrong, independent=independent)
    assert not report.ok
    checks = _investment(report, wrong)
    assert {r for r, s in checks.items() if s == "FAIL"} == {"sched_d.21 == min(-sched_d.16, 1500)"}
    assert checks[_capital_gain_check(2025)] == "PASS"
    (cap,) = [c for c in report.cross_form if c.relation == "sched_d.21 == min(-sched_d.16, 1500)"]
    assert (cap.lhs, cap.rhs) == (3_000, 1_500) and "married filing separately" in cap.detail
    assert [c.line for c in report.recompute if c.status == "FAIL"] == ["sched_d: 21"]


# ── E7: anomalous inputs, each refused with no number ─────────────────────────────────────────────────────────────


def _one(year: int = 2025, **changes) -> tuple[int, list[dict]]:
    """(year, [one lot X1]) for form_8949(*_one(...)): 900 proceeds, 1,000 basis, held two months inside `year`."""
    kw = {"acquired": f"{year}-01-02", "sold": f"{year}-03-03", "proceeds": 900, "basis": 1000, **changes}
    return year, [lot("X1", "10 sh ODD", kw.pop("acquired"), kw.pop("sold"), kw.pop("proceeds"), kw.pop("basis"),
                      **kw)]


NO_FOREIGN = {"has_interest_or_signature_authority": False}
ONE_PAYER = [{"payer": "Sample Bank 01", "amount": "10.00", "source": "Sample Bank 01 1099-INT 2025, box 1"}]
ONE_TOTAL = {"8a": {"d": 1_000, "e": 500, "transaction_ids": ["Q0"]}}


@pytest.mark.parametrize("call, match", [
    (lambda: form_8949(*_one(basis=None)), r"^form_8949 REFUSED: no cost basis for transaction\(s\) \['X1'\]"),
    (lambda: form_8949(*_one(acquired="2025-05-01", sold="2025-03-03")),
     r"^form_8949 REFUSED: transaction X1: acquired 2025-05-01 after it was sold 2025-03-03"),
    (lambda: form_8949(*_one(proceeds="-1.00")), r"^form_8949 REFUSED: .*proceeds cannot be negative"),
    (lambda: form_8949(*_one(adjustments=[{"code": "K", "amount": 1}])),
     r"^form_8949 REFUSED: .*code 'K' is not in the 2025 column \(f\) table"),
    # The strings 'NaN' and '-Infinity' are not well-formed amounts (strict amount strings); a float NaN or infinity
    # is a number that is not finite.
    (lambda: form_8949(*_one(proceeds="NaN")),
     r"^form_8949 REFUSED: .*proceeds is not a well-formed amount: 'NaN' \(digits, optional comma thousands groups"),
    (lambda: form_8949(*_one(proceeds=float("nan"))), r"^form_8949 REFUSED: .*proceeds must be a finite number"),
    (lambda: form_8949(*_one(proceeds=float("inf"))), r"^form_8949 REFUSED: .*proceeds must be a finite number"),
    (lambda: form_8949(*_one(basis="-Infinity")),
     r"^form_8949 REFUSED: .*cost_basis is not a well-formed amount: '-Infinity'"),
    (lambda: form_8949(*_one(basis=True)), r"^form_8949 REFUSED: .*cost_basis must be a number, got True"),
    (lambda: form_8949(*_one(year=2022)), r"^form_8949 REFUSED: no Form 8949 pack ships for 2022"),
    (lambda: form_8949(*_one(acquired="2020-01-02", adjustments=[{"code": "C", "amount": 0}], exception_1=True)),
     r"^form_8949 REFUSED: .*exception_1 is true, but Exception 1 covers only"),
    (lambda: schedule_b(2025, interest=ONE_PAYER, foreign_trust=False),
     r"^schedule_b REFUSED: foreign_accounts is missing"),
    (lambda: schedule_b(2025, interest=ONE_PAYER, foreign_accounts=NO_FOREIGN),
     r"^schedule_b REFUSED: foreign_trust is missing"),
    (lambda: schedule_b(2025, interest=ONE_PAYER, foreign_accounts={"has_interest_or_signature_authority": True},
                        foreign_trust=False), r"^schedule_b REFUSED: line 7a is \"Yes\" but fincen_114_required"),
    (lambda: schedule_b(2022, interest=ONE_PAYER, foreign_accounts=NO_FOREIGN, foreign_trust=False),
     r"^schedule_b REFUSED: the op ships for TY2023-2026"),
    (lambda: schedule_d(2025, "single", direct=ONE_TOTAL, form_4952_filed=False),
     r"^schedule_d REFUSED: qof_disposed is required"),
    (lambda: schedule_d(2022, "single", qof_disposed=False, direct=ONE_TOTAL, form_4952_filed=False),
     r"^schedule_d REFUSED: Schedule D is worked for TY2023-2026 only"),
    (lambda: schedule_d(2025, "single", qof_disposed=False, direct={"8a": {"d": "inf", "e": 500,
                                                                          "transaction_ids": ["Q0"]}},
                        form_4952_filed=False), r"^schedule_d REFUSED: direct\['8a'\]\.d is not a well-formed amount: 'inf'"),
    (lambda: schedule_d(2025, "single", qof_disposed=False, direct=ONE_TOTAL, form_4952_filed=False,
                        carryover={"short_term": "NaN", "long_term": 0, "source": "x"}),
     r"^schedule_d REFUSED: carryover\.short_term is not a well-formed amount: 'NaN'"),
    (lambda: schedule_d(2025, "single", qof_disposed=False, direct={"8a": {"d": True, "e": 500,
                                                                          "transaction_ids": ["Q0"]}},
                        form_4952_filed=False), r"^schedule_d REFUSED: direct\['8a'\]\.d must be a number, got True"),
], ids=["basis-null", "sold-before-acquired", "negative-proceeds", "unknown-code", "nan-string", "nan-float", "inf",
        "minus-infinity-string", "bool", "ty2022-8949", "exception-1-collectible", "schedb-no-foreign-accounts",
        "schedb-no-foreign-trust",
        "schedb-no-fincen-answer", "ty2022-schedb", "schedd-no-qof", "ty2022-schedd", "schedd-inf", "schedd-nan",
        "schedd-bool"])
def test_e7_anomalies_are_refused_with_no_number(call, match):
    with pytest.raises(ValueError, match=match) as info:
        call()
    assert str(info.value).endswith(NO_NUMBER), str(info.value)


@pytest.mark.parametrize("amount, match", [
    ("NaN", r"^interest\[0\]\.amount is not a well-formed amount: 'NaN' \(digits, optional comma thousands groups"),
    (float("nan"), r"^interest\[0\]\.amount must be a finite number"),
    (float("inf"), r"^interest\[0\]\.amount must be a finite number"),
    (True, r"^interest\[0\]\.amount must be a number, not True"),
])
def test_e7_schedule_b_malformed_amounts_raise_its_documented_error(amount, match):
    # schedule_b documents a plain ValueError (no REFUSED prefix) for malformed input; still no number is produced.
    with pytest.raises(ValueError, match=match):
        schedule_b(2025, interest=[{**ONE_PAYER[0], "amount": amount}], foreign_accounts=NO_FOREIGN,
                   foreign_trust=False)


WELL_FORMED = "^-?\\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\\.[0-9]+)?$"   # the one rule the three ops share


@pytest.mark.parametrize("text", ["1.234,56", "12,34.50", "1e3", "$ 1,234.56", "(1,234)", "0,500", "\uff11\uff12\uff13",
                                  "NaN"])
@pytest.mark.parametrize("op", ["form_8949", "schedule_b", "schedule_d"])
def test_e7_strict_amount_strings_are_refused_alike_by_the_three_ops(op, text):
    # Each of these strings has a second reading (a decimal comma, a broken group, an exponent, a space after the
    # dollar sign, accounting parentheses), so none is guessed: every op names the field and the value.
    calls = {
        "form_8949": lambda: form_8949(*_one(proceeds=text)),
        "schedule_b": lambda: schedule_b(2025, interest=[{**ONE_PAYER[0], "amount": text}],
                                         foreign_accounts=NO_FOREIGN, foreign_trust=False),
        "schedule_d": lambda: schedule_d(2025, "single", qof_disposed=False, form_4952_filed=False,
                                         direct={"8a": {"d": text, "e": 500, "transaction_ids": ["Q0"]}}),
    }
    name = {"form_8949": "proceeds", "schedule_b": r"interest\[0\]\.amount", "schedule_d": r"direct\['8a'\]\.d"}[op]
    prefix = "" if op == "schedule_b" else f"{op} REFUSED: .*"
    message = (rf"{name} is not a well-formed amount: '{re.escape(text)}' \(digits, optional comma thousands groups, "
               r"a dot before cents, e\.g\. 1,234\.56\)")
    with pytest.raises(ValueError, match=rf"^{prefix}{message}") as info:
        calls[op]()
    if op != "schedule_b":
        assert str(info.value).endswith(NO_NUMBER)


@pytest.mark.parametrize("text, value", [("1,234.56", 1_235), ("$1,234.56", 1_235), ("  1234.50 ", 1_235),
                                         ("1,234,567", 1_234_567)])
def test_e7_well_formed_amount_strings_read_the_same_in_the_three_ops(text, value):
    assert re.fullmatch(WELL_FORMED, text.strip())
    (t,) = form_8949(*_one(proceeds=text, basis=0, reported_on="none", acquired="2010-05-01")).transactions
    assert t.columns["d"] == value
    sb = schedule_b(2025, interest=[{**ONE_PAYER[0], "amount": text}], foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert sb.lines["2"] == value
    sd = schedule_d(2025, "single", qof_disposed=False, form_4952_filed=False,
                    direct={"8a": {"d": text, "e": 0, "transaction_ids": ["Q0"]}})
    assert sd.lines["8a.d"] == value


def test_e7_a_zero_basis_is_taken_with_a_confirm_where_a_missing_one_is_refused():
    r8 = form_8949(*_one(basis=0, reported_on="none", acquired="2010-05-01"))
    (t,) = r8.transactions
    assert (t.box, t.columns) == ("F", {"d": 900, "e": 0, "h": 900})
    assert any(c.startswith("X1: cost basis 0, taken as given") for c in r8.confirm)
    year, (tx,) = _one()
    del tx["cost_basis"]
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: no cost basis"):
        form_8949(year, [tx])


def test_e7_a_collectible_never_takes_exception_1():
    # Code C (collectibles, "Enter -0- in column (g)") keeps the lot on Form 8949 even under the call default.
    r8 = form_8949(*_one(acquired="2020-01-02", adjustments=[{"code": "C", "amount": 0}]))
    (t,) = r8.transactions
    assert (t.route, t.box, t.codes) == ("form_8949", "D", "C") and r8.exception_1_ids == []


# ── E8: Schedule B, acceptance case S1 (TY2025, single) ───────────────────────────────────────────────────────────


S1 = {
    "year": 2025, "filing_status": "single",
    "interest": [
        {"payer": "First Fictional Bank", "amount": "1,234.56", "source": "First Fictional Bank 1099-INT 2025, box 1"},
        {"payer": "Example Credit Union", "amount": "89.50", "source": "Example Credit Union 1099-INT 2025, box 1"},
        {"payer": "Treasury Direct (fictional, series EE redeemed)", "amount": "400.00",
         "source": "Treasury Direct (fictional) 1099-INT 2025, box 3"},
    ] + [{"payer": f"Sample Bank {i:02d}", "amount": "10.00", "source": f"Sample Bank {i:02d} 1099-INT 2025, box 1"}
         for i in range(1, 15)],
    "interest_adjustments": [
        {"kind": "nominee", "amount": "200.00", "payer": "First Fictional Bank",
         "source": "First Fictional Bank 1099-INT 2025: a fictional sibling's share"},
        {"kind": "accrued_interest", "amount": "34.49", "source": "Fictional trade confirmation, accrued interest"},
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


def test_e8_s1_schedule_b_fills_verifies_and_ties_to_form_1040(tmp_path):
    sb = schedule_b(**S1)
    # 2 = 1,865 - 200 - 34 = 1,631; 3 = 150; 4 = 1,481. 6 = 1,501 + 250 + 100 = 1,851. 2a = 300 - 20 = 280;
    # qualified 1,200.00 + 99.50 = 1,299.50 -> 1,300.
    assert (sb.lines["2"], sb.lines["3"], sb.lines["4"], sb.lines["6"]) == (1_631, 150, 1_481, 1_851)
    assert sb.lines["interest_11.payer"] == "See attached statement" and sb.lines["interest_11.amount"] == 70
    assert sb.destinations == {"f1040.taxable_interest": 1_481, "f1040.ordinary_dividends": 1_851,
                               "f1040.tax_exempt_interest": 280, "f1040.qualified_dividends": 1_300}
    # The statement: the seven payers that did not fit, under the placeholders, in the line 1 format.
    (statement,) = sb.statements
    assert (statement.line, statement.face_row, statement.total) == ("1", "interest_11.payer", 70)
    assert [(row.text, row.amount) for row in statement.rows] == [(f"Sample Bank {i:02d}", 10) for i in range(8, 15)]
    assert statement.text.startswith("[NAME]  [SSN]") and statement.text.endswith("$70")
    assert all(f"Sample Bank {i:02d}" in statement.text for i in range(8, 15))
    assert not any(f"Sample Bank {i:02d}" in statement.text for i in range(1, 8))
    assert NAME not in statement.text and SSN not in statement.text
    # Fill the 2025 blank and verify Schedule B alone with the op's independent.
    sched_b_values = {**IDENTITY, **sb.lines}
    sched_b = _fill(tmp_path, "sched_b", _pack(2025, "sched_b"), sched_b_values)
    _verify_each(sched_b, sched_b_values, sb.independent)
    # The filing: Form 1040 lines 2a / 2b / 3a / 3b from the destinations, by form_lines role.
    d = sb.destinations
    f1040_values = _form_1040(2025, "single", wages=50_000, interest=d["f1040.taxable_interest"],
                              dividends=d["f1040.ordinary_dividends"], qualified=d["f1040.qualified_dividends"],
                              tax_exempt=d["f1040.tax_exempt_interest"])
    assert {_line(2025, r): f1040_values[_line(2025, r)] for r in ("tax_exempt_interest", "taxable_interest",
                                                                  "qualified_dividends", "ordinary_dividends")} == {
        "2a": 280, "2b": 1_481, "3a": 1_300, "3b": 1_851}
    items = [sched_b, _fill(tmp_path, "f1040", _pack(2025, "f1040"), f1040_values)]
    report = verify_filing(items, independent={"sched_b": sb.independent})
    assert report.ok, _fails(report)
    ties = {c.relation: (c.status, c.lhs, c.rhs) for c in report.cross_form if c.form_key == "sched_b"}
    assert ties == {"4 == f1040.2b": ("PASS", 1_481, 1_481), "6 == f1040.3b": ("PASS", 1_851, 1_851)}
    # No Schedule D and a blank capital gain line: the investment chain adds nothing.
    assert _investment(report, items) == {}
    # A 1040 that took line 2 (before the Form 8815 exclusion) instead of line 4 fails the tie.
    wrong = _form_1040(2025, "single", wages=50_000, interest=sb.lines["2"], dividends=d["f1040.ordinary_dividends"],
                       qualified=d["f1040.qualified_dividends"], tax_exempt=d["f1040.tax_exempt_interest"])
    other = tmp_path / "wrong"
    other.mkdir()
    report = verify_filing([sched_b, _fill(other, "f1040", _pack(2025, "f1040"), wrong)])
    assert {c.relation: c.status for c in report.cross_form if c.form_key == "sched_b"} == {
        "4 == f1040.2b": "FAIL", "6 == f1040.3b": "PASS"}


def test_e8_schedule_b_and_a_capital_loss_on_one_return(tmp_path):
    # S1's Schedule B with a box B loss on Form 8949 (E6's lot), single: 16 = -5,000, 21 = 3,000. S1 has qualified
    # dividends (1,300 on line 3a), so line 22 is Yes and the tax goes through the Qualified Dividends and Capital Gain
    # Tax Worksheet (line 7 -5,000, line 15 0).
    sb = schedule_b(**S1)
    r8, _ = _mfs_loss()
    sd = schedule_d(2025, "single", qof_disposed=False, **r8.schedule_d_input, has_qualified_dividends=True)
    assert (sd.lines["16"], sd.lines["21"], sd.lines["22.yes"], "22.no" in sd.lines) == (-5_000, 3_000, True, False)
    assert sd.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    assert sd.tax_computation.tax_with_preferential_rates == {"net_long_term_gain": 0, "net_short_term_gain": -5_000,
                                                              "filing_status": "single", "year": 2025}
    d = sb.destinations
    f1040_values = _form_1040(2025, "single", wages=50_000, interest=d["f1040.taxable_interest"],
                              dividends=d["f1040.ordinary_dividends"], qualified=d["f1040.qualified_dividends"],
                              tax_exempt=d["f1040.tax_exempt_interest"], capital_gain=sd.destinations[
                                  "f1040.capital_gain"])
    # 9 = 50,000 + 1,481 + 1,851 - 3,000 = 50,332.
    assert f1040_values["9"] == 50_332
    copies, independent = _fill_copies(tmp_path, 2025, r8)
    items = [*copies, _fill(tmp_path, "sched_d", _pack(2025, "sched_d"), {**IDENTITY, **sd.lines}),
             _fill(tmp_path, "sched_b", _pack(2025, "sched_b"), {**IDENTITY, **sb.lines}),
             _fill(tmp_path, "f1040", _pack(2025, "f1040"), f1040_values)]
    report = verify_filing(items, independent={**independent, "sched_d": sd.independent, "sched_b": sb.independent})
    assert report.ok, _fails(report)
    assert {c.relation: c.status for c in report.cross_form if c.form_key == "sched_b"} == {
        "4 == f1040.2b": "PASS", "6 == f1040.3b": "PASS"}
    assert _investment(report, items) == dict.fromkeys(
        _row_checks(2025, {"2": "short_term"}) | {_capital_gain_check(2025), "sched_d.21 == min(-sched_d.16, 3000)"},
        "PASS")


def test_e8_qualified_dividends_capped_at_line_6_fill_and_tie_to_form_1040_lines_3a_and_3b(tmp_path):
    # Review SB-2: two fully qualified 1099-DIVs, 100.30 and 1,500.30. Line 5 rounds each row (100 + 1,500), so line 6
    # is 1,600; qualified dividends add with cents (1,600.60) and round once to 1,601, a dollar above ordinary
    # dividends only because of rounding. "The amount in Form 1099-DIV, box 1b is already included in box 1a" (Pub
    # 550), so Form 1040 line 3a is entered as 1,600, line 6, with a confirm.
    dividends = [{"payer": "Sample Fund 01", "amount": "100.30", "qualified": "100.30",
                  "source": "Sample Fund 01 1099-DIV 2025, boxes 1a and 1b"},
                 {"payer": "Sample Fund 02", "amount": "1,500.30", "qualified": "1,500.30",
                  "source": "Sample Fund 02 1099-DIV 2025, boxes 1a and 1b"}]
    sb = schedule_b(2025, dividends=dividends, foreign_accounts=NO_FOREIGN, foreign_trust=False)
    assert (sb.lines["dividend_1.amount"], sb.lines["dividend_2.amount"], sb.lines["6"]) == (100, 1_500, 1_600)
    assert sb.qualified_dividends == sb.ordinary_dividends == 1_600
    assert sb.destinations == {"f1040.taxable_interest": 0, "f1040.ordinary_dividends": 1_600,
                               "f1040.tax_exempt_interest": 0, "f1040.qualified_dividends": 1_600}
    (cap,) = [c for c in sb.confirm if c.startswith("Qualified dividends $1,600.60, added with cents and rounded once, "
                                                    "are $1,601, above line 6 ($1,600)")]
    assert f"Form 1040 line {form_line(2025, 'f1040.qualified_dividends')} is entered as $1,600, line 6" in cap
    assert "The amount in Form 1099-DIV, box 1b is already included in box 1a" in cap
    assert "capped at line 6, $1,600" in sb.work
    # Schedule B fills and verifies alone; the Form 1040 takes 3a and 3b from the destinations, by form_lines role.
    sched_b_values = {**IDENTITY, **sb.lines}
    sched_b = _fill(tmp_path, "sched_b", _pack(2025, "sched_b"), sched_b_values)
    _verify_each(sched_b, sched_b_values, sb.independent)
    d = sb.destinations
    f1040_values = _form_1040(2025, "single", wages=50_000, dividends=d["f1040.ordinary_dividends"],
                              qualified=d["f1040.qualified_dividends"])
    assert {_line(2025, r): f1040_values[_line(2025, r)] for r in ("qualified_dividends", "ordinary_dividends")} == {
        "3a": 1_600, "3b": 1_600}
    f1040 = _fill(tmp_path, "f1040", _pack(2025, "f1040"), f1040_values)
    _verify_each(f1040, f1040_values, None)                  # 3a and 3b read back as entered
    report = verify_filing([sched_b, f1040], independent={"sched_b": sb.independent})
    assert report.ok, _fails(report)
    ties = {c.relation: (c.status, c.lhs, c.rhs) for c in report.cross_form if c.form_key == "sched_b"}
    assert ties == {"4 == f1040.2b": ("PASS", 0, 0), "6 == f1040.3b": ("PASS", 1_600, 1_600)}
