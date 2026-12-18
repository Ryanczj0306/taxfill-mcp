"""P1-09b (P-041): calc op schedule_d, Schedule D (Form 1040) for TY2023-2026 (2026 a rehearsal).

Every expected figure is worked by hand from the printed Schedule D lines (quoted in taxfill_core/schedule_d.py and
the sched_d packs) and the acceptance cases of docs/dev/P1-09-INVESTMENT.md (S2, S3). The Form 8949 pages are passed
as the contract fixes them (calc op form_8949 is not imported). All names and numbers are fictitious.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from taxfill_core import calc
from taxfill_core.calc import capital_loss_limitation, tax_with_preferential_rates
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.knowledge import provisional_marker
from taxfill_core.schedule_d import schedule_d
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import relations, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS = {y: load_pack(REPO_ROOT / f"formpacks/federal/{y}/sched_d/pack.yaml") for y in (2023, 2024, 2025, 2026)}
MFS = "married_filing_separately"
NO = "No number is given here."


def _passes(year: int, lines: dict) -> None:
    money = {k: v for k, v in lines.items() if not isinstance(v, bool)}
    checks = relations(PACKS[year], money)
    assert checks and all(c.status == "PASS" for c in checks), [c.detail for c in checks if c.status != "PASS"]


def _refused(match: str, **kwargs):
    with pytest.raises(ValueError, match=match) as info:
        schedule_d(**kwargs)
    message = str(info.value)
    assert message.startswith("schedule_d REFUSED:") and message.endswith(NO), message
    return message


# ── Acceptance case S2 (TY2025, married filing separately) ────────────────────────────────────────────────────────
# The Form 8949 pages and the Exception 1 totals exactly as the contract's S2 table routes the 18 lots:
#   box A page 1: T3-T13, 11 lots x (900 - 1,000) = d 9,900, e 11,000; T3, T4 code W 100 each = g 200; h -900.
#   box A page 2: T14 = d 900, e 1,000, g 0, h -100.
#   box E: T17 = d 3,000, e 9,000, h -6,000.      box F: T18 (zero basis, explicit) = d 500, e 0, h 500.
#   line 1a: T1 5,000.40 / 4,800.10, T2 1,000.00 / 1,500.00, T16 900.00 / 1,000.00 -> d 6,900.40, e 7,300.10.
#   line 8a: T15 900.00 / 700.00.
S2_PAGES = [
    {"box": "A", "d": 9_900, "e": 11_000, "g": 200, "h": -900, "transaction_ids": [f"T{i}" for i in range(3, 14)],
     "codes": ["W"], "source": "Fictional Brokerage 1099-B 2025, acct ..0001"},
    {"box": "A", "d": 900, "e": 1_000, "g": 0, "h": -100, "transaction_ids": ["T14"], "codes": [],
     "source": "Fictional Brokerage 1099-B 2025, acct ..0001"},
    {"box": "E", "d": 3_000, "e": 9_000, "g": 0, "h": -6_000, "transaction_ids": ["T17"], "codes": [],
     "source": "Fictional Brokerage 1099-B 2025, acct ..0001"},
    {"box": "F", "d": 500, "e": 0, "g": 0, "h": 500, "transaction_ids": ["T18"], "codes": [],
     "source": "gift records, ZERO shares"},
]
S2_DIRECT = {"1a": {"d": "6,900.40", "e": "$7,300.10", "transaction_ids": ["T1", "T2", "T16"]},
             "8a": {"d": "900.00", "e": "700.00", "transaction_ids": ["T15"]}}
S2_DISTRIBUTIONS = [{"amount": "300.00", "source": "Fictional Index Fund 1099-DIV 2025, box 2a"}]
S2_CARRYOVER = {"short_term": 500, "long_term": 0, "source": "2024 Capital Loss Carryover Worksheet, lines 8 and 13"}


def _s2(**over):
    kwargs = dict(year=2025, filing_status=MFS, qof_disposed=False, form_8949_pages=S2_PAGES, direct=S2_DIRECT,
                  capital_gain_distributions=S2_DISTRIBUTIONS, carryover=S2_CARRYOVER, has_qualified_dividends=False,
                  taxable_income_before_capital_loss=40_000)
    kwargs.update(over)
    return schedule_d(**kwargs)


def test_s2_every_line_of_the_table():
    r = _s2()
    assert r.lines == {
        "qof.no": True,
        # 1a: 6,900.40 -> 6,900; 7,300.10 -> 7,300; h = 6,900 - 7,300 = -400 (no column (g) on line 1a).
        "1a.d": 6_900, "1a.e": 7_300, "1a.h": -400,
        # 1b: the two box A pages: d 9,900 + 900, e 11,000 + 1,000, g 200 + 0, h -900 + -100.
        "1b.d": 10_800, "1b.e": 12_000, "1b.g": 200, "1b.h": -1_000,
        "6": 500,
        # 7 = -400 + -1,000 - 500 (line 6 entered positive, subtracted).
        "7": -1_900,
        "8a.d": 900, "8a.e": 700, "8a.h": 200,
        "9.d": 3_000, "9.e": 9_000, "9.h": -6_000,
        "10.d": 500, "10.e": 0, "10.h": 500,
        "13": 300,
        # 15 = 200 - 6,000 + 500 + 300 - 0.
        "15": -5_000,
        # 16 = -1,900 + -5,000.
        "16": -6_900,
        # 21 = the smaller of 6,900 and $1,500 (married filing separately), entered positive.
        "21": 1_500,
        "22.no": True,
    }
    assert list(r.lines) == [k for k in (f.line for f in PACKS[2025].fields) if k in r.lines]  # the face's order
    assert r.independent == {k: v for k, v in r.lines.items() if not isinstance(v, bool)}
    assert r.destinations == {"f1040.capital_gain": -1_500}
    assert (r.net_short_term, r.net_long_term, r.net_capital, r.deduction) == (-1_900, -5_000, -6_900, 1_500)
    assert r.schedule_d_required is True
    assert r.tax_computation.worksheet is None and r.tax_computation.tax_with_preferential_rates is None
    assert "Form 1040 line 7a -$1,500" in r.work
    _passes(2025, r.lines)


def test_s2_sources_carry_every_id():
    r = _s2()
    assert r.sources == {
        "1a": ["T1", "T2", "T16"], "8a": ["T15"], "1b": [f"T{i}" for i in range(3, 15)], "9": ["T17"], "10": ["T18"],
        "6": ["2024 Capital Loss Carryover Worksheet, lines 8 and 13"],
        "13": ["Fictional Index Fund 1099-DIV 2025, box 2a"],
    }


def test_s2_the_carryover_to_2026_is_400_short_and_5000_long():
    r = _s2()
    c = r.carryover_to_next_year
    # Worksheet: 1 = 40,000 - 1,500 = 38,500; 2 = 1,500; 3 = 40,000; 4 = 1,500; 5 = 1,900 (line 7 loss); 6 = 0
    # (line 15 is a loss); 7 = 1,500; 8 = 1,900 - 1,500 = 400. 9 = 5,000; 10 = 0; 11 = max(0, 1,500 - 1,900) = 0;
    # 12 = 0; 13 = 5,000.
    assert (c.to_year, c.short_term, c.long_term, c.taxable_income, c.loss_absorbed) == (2026, 400, 5_000, 38_500, 1_500)
    assert c.worksheet_lines["8"].startswith("$400") and c.worksheet_lines["13"].startswith("$5,000")
    # The same worksheet as calc op capital_loss_limitation (lines 1a-5 = -1,400 before the carryover).
    direct = capital_loss_limitation(-1_400, -5_000, 40_000, MFS, 2025, short_term_carryover_in=500)
    assert (direct.short_term_carryover, direct.long_term_carryover) == (400, 5_000)
    assert any("2026 Instructions for Schedule D" in x and "DRAFT" in x for x in r.confirm)
    assert any("$1,500" in x and "separate return" in x for x in r.confirm)


def test_s2_single_instead_of_separate_takes_3000_and_carries_3900_long():
    r = _s2(filing_status="single")
    # 21 = smaller of 6,900 and 3,000. Worksheet: 4 = 3,000; 5 = 1,900; 8 = max(0, 1,900 - 3,000) = 0;
    # 11 = 3,000 - 1,900 = 1,100; 12 = 1,100; 13 = 5,000 - 1,100 = 3,900.
    assert (r.lines["21"], r.destinations["f1040.capital_gain"]) == (3_000, -3_000)
    assert (r.carryover_to_next_year.short_term, r.carryover_to_next_year.long_term) == (0, 3_900)


@pytest.mark.parametrize("status,loss,expected", [
    (MFS, 6_900, 1_500), ("single", 6_900, 3_000), ("married_filing_jointly", 6_900, 3_000),
    ("head_of_household", 6_900, 3_000), ("qualifying_surviving_spouse", 6_900, 3_000),
    (MFS, 1_200, 1_200), ("single", 1_200, 1_200), (MFS, 1_500, 1_500), ("single", 3_000, 3_000),
])
def test_line_21_is_the_smaller_of_the_loss_and_the_cap(status, loss, expected):
    r = schedule_d(2025, status, qof_disposed=False, direct={"8a": {"d": 1_000, "e": 1_000 + loss,
                                                                    "source": "Sample Broker 1099-B, long-term total"}},
                   has_qualified_dividends=False)
    assert (r.lines["16"], r.lines["21"], r.destinations["f1040.capital_gain"]) == (-loss, expected, -expected)
    assert r.deduction == expected
    _passes(2025, r.lines)


def test_s2_fills_the_2025_blank_and_verifies_with_the_recompute(tmp_path):
    r = _s2()
    pack = PACKS[2025]
    blank = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if blank is None:
        pytest.skip(f"the 2025 Schedule D blank is not cached — warm it with fetch_blank({pack.source_url})")
    values = {"name": "Riley Q. Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / "sched_d_2025.pdf"
    fill_form(pack, values, blank, out)
    report = verify_form(pack, out, expected=values, independent=r.independent)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails
    assert {c.line for c in report.recompute if c.status == "PASS"} == set(r.independent)
    assert all(c.status == "PASS" for c in report.relations), [c.detail for c in report.relations]


def test_the_recompute_catches_a_hand_figured_line_21(tmp_path):
    # The walkthrough's arithmetic: the $3,000 single cap on a separate return, with 16 and 7a left consistent.
    r = _s2()
    pack = PACKS[2025]
    blank = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if blank is None:
        pytest.skip("the 2025 Schedule D blank is not cached")
    out = tmp_path / "sched_d_wrong.pdf"
    fill_form(pack, {"name": "Riley Q. Example", "identifying_number": "999881234", **r.lines, "21": 3_000}, blank,
              out)
    report = verify_form(pack, out, independent=r.independent)
    assert not report.ok
    assert [c.line for c in report.recompute if c.status == "FAIL"] == ["21"]


# ── Acceptance case S3 (TY2026 rehearsal, cross-year) ─────────────────────────────────────────────────────────────


def _s3(**over):
    s2 = _s2()
    carry = s2.carryover_to_next_year
    kwargs = dict(year=2026, filing_status="single", qof_disposed=False,
                  direct={"8a": {"d": 2_000, "e": 1_200, "transaction_ids": ["U1"]}},
                  carryover={"short_term": carry.short_term, "long_term": carry.long_term,
                             "source": "2025 Capital Loss Carryover Worksheet (calc schedule_d S2)"},
                  has_qualified_dividends=False)
    kwargs.update(over)
    return schedule_d(**kwargs)


def test_s3_the_2025_carryover_enters_2026_lines_6_and_14():
    r = _s3()
    # 8a h = 2,000 - 1,200 = 800; 7 = -400 (line 6 alone); 15 = 800 - 5,000 = -4,200; 16 = -4,600;
    # 21 = smaller of 4,600 and 3,000 (single) = 3,000; Form 1040 line 7a = -3,000.
    assert r.lines == {"qof.no": True, "6": 400, "7": -400, "8a.d": 2_000, "8a.e": 1_200, "8a.h": 800, "14": 5_000,
                       "15": -4_200, "16": -4_600, "21": 3_000, "22.no": True}
    assert r.destinations == {"f1040.capital_gain": -3_000}
    assert r.sources == {"8a": ["U1"], "6": ["2025 Capital Loss Carryover Worksheet (calc schedule_d S2)"],
                         "14": ["2025 Capital Loss Carryover Worksheet (calc schedule_d S2)"]}
    _passes(2026, r.lines)


def test_s3_is_a_rehearsal_and_names_the_2026_form_8949_draft():
    r = _s3()
    assert provisional_marker("federal", 2026) is not None          # calc's server stamps `provisional` off this
    assert any("Form 8949 for 2026 is only a DRAFT" in x and "f8949--dft.pdf" in x for x in r.confirm)
    assert any("REHEARSAL" in x and "i1040sd--dft.pdf" in x for x in r.confirm)
    assert any("irs-dft/i1040sd--dft.pdf" in c.url for c in r.citations)
    assert "Form 1040 line 7a -$3,000" in r.work


def test_s3_carryover_to_2027_is_not_given_without_its_worksheet():
    # No taxable income: the worksheet cannot run.
    r = _s3()
    assert r.carryover_to_next_year is None
    assert any("taxable_income_before_capital_loss" in x for x in r.confirm) or any(
        "_CAPITAL_LOSS_VERIFIED_REVISIONS" in x for x in r.confirm)
    # With it: only once calc lists 2026 among the verified worksheet revisions.
    r = _s3(taxable_income_before_capital_loss=20_000)
    if 2026 in calc._CAPITAL_LOSS_VERIFIED_REVISIONS:
        # 1 = 17,000; 4 = 3,000; 5 = 400; 8 = max(0, 400 - 3,000) = 0; 9 = 4,200; 11 = 3,000 - 400 = 2,600;
        # 13 = 4,200 - 2,600 = 1,600.
        assert (r.carryover_to_next_year.short_term, r.carryover_to_next_year.long_term) == (0, 1_600)
    else:
        assert r.carryover_to_next_year is None
        assert any("_CAPITAL_LOSS_VERIFIED_REVISIONS" in x and "2027" in x for x in r.confirm)


def test_s3_fills_the_2026_blank_in_rehearsal(tmp_path):
    r = _s3()
    pack = PACKS[2026]
    blank = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if blank is None:
        pytest.skip("the 2026 Schedule D blank is not cached")
    values = {"name": "Riley Q. Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / "sched_d_2026.pdf"
    fill_form(pack, values, blank, out, rehearsal=True)
    report = verify_form(pack, out, expected=values, independent=r.independent, rehearsal=True)
    assert report.ok, [c.detail for section in (report.assertions, report.relations, report.recompute)
                       for c in section if c.status == "FAIL"]


# ── Part III's paths ──────────────────────────────────────────────────────────────────────────────────────────────


def _gain(**over):
    # 1a: 3,000 - 3,500 = -500; 8a: 10,000 - 4,000 = 6,000; 13 = 250. 7 = -500; 15 = 6,250; 16 = 5,750.
    kwargs = dict(year=2025, filing_status="single", qof_disposed=False,
                  direct={"1a": {"d": 3_000, "e": 3_500, "transaction_ids": ["G1"]},
                          "8a": {"d": 10_000, "e": 4_000, "transaction_ids": ["G2"]}},
                  capital_gain_distributions=[{"amount": 250, "source": "Example Growth Fund 1099-DIV, box 2a"}])
    kwargs.update(over)
    return schedule_d(**kwargs)


def test_a_gain_with_line_17_yes_and_line_20_yes_hands_off_to_the_preferential_rates():
    r = _gain(form_4952_filed=False)
    assert (r.lines["7"], r.lines["15"], r.lines["16"]) == (-500, 6_250, 5_750)
    assert r.lines["17.yes"] is True and r.lines["20.yes"] is True
    assert not {"18", "19", "21", "22.yes", "22.no", "17.no", "20.no"} & set(r.lines)
    assert r.destinations == {"f1040.capital_gain": 5_750}
    assert r.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    args = r.tax_computation.tax_with_preferential_rates
    assert args == {"net_long_term_gain": 6_250, "net_short_term_gain": -500, "filing_status": "single", "year": 2025}
    # The worksheet's line 3 is the smaller of lines 15 and 16 (5,750); with 1,000 of qualified dividends the
    # preferential income is 6,750.
    tax = tax_with_preferential_rates(taxable_income=80_000, qualified_dividends=1_000, **args)
    assert tax.preferential_income == 6_750
    assert (r.carryover_to_next_year.short_term, r.carryover_to_next_year.long_term) == (0, 0)
    assert r.deduction == 0
    _passes(2025, r.lines)


def test_line_20_no_when_form_4952_is_filed_sends_to_the_schedule_d_tax_worksheet():
    r = _gain(form_4952_filed=True)
    assert r.lines["17.yes"] is True and r.lines["20.no"] is True
    assert r.tax_computation.worksheet == "schedule_d_tax_worksheet"
    assert r.tax_computation.tax_with_preferential_rates is None
    assert any("no calc op computes" in x for x in r.confirm)


def test_line_20_no_only_for_form_4952_names_the_line_4g_condition():
    r = _gain(form_4952_filed=True)
    assert any("only because Form 4952 is filed" in x and "line 4g" in x for x in r.confirm)
    # With a line 18 amount the note does not apply.
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[COLLECTIBLE_PAGE], rate_28_gain=3_000,
                   form_4952_filed=True)
    assert not any("only because Form 4952 is filed" in x for x in r.confirm)


def test_distributions_alone_with_form_4952_go_to_the_schedule_d_tax_worksheet():
    r = schedule_d(2025, "single", qof_disposed=False, form_4952_filed=True,
                   capital_gain_distributions=[{"amount": 400, "source": "Fund One 1099-DIV"}])
    assert r.schedule_d_required is False and r.tax_computation.worksheet == "schedule_d_tax_worksheet"
    assert "even if you don't need to file Schedule D" in r.tax_computation.reason


def test_line_20_reached_without_its_answer_is_refused():
    _refused("form_4952_filed", **dict(year=2025, filing_status="single", qof_disposed=False,
                                       direct={"8a": {"d": 10_000, "e": 4_000, "transaction_ids": ["G2"]}}))


def test_line_17_no_goes_to_line_22():
    # 7 = 5,000 - 1,000 = 4,000; 15 = 1,000 - 3,000 = -2,000; 16 = 2,000, a gain, but 15 is a loss: 17 No.
    r = schedule_d(2025, "single", qof_disposed=False, has_qualified_dividends=True,
                   direct={"1a": {"d": 5_000, "e": 1_000, "transaction_ids": ["N1"]},
                           "8a": {"d": 1_000, "e": 3_000, "transaction_ids": ["N2"]}})
    assert r.lines["17.no"] is True and r.lines["22.yes"] is True and "20.yes" not in r.lines
    assert r.destinations == {"f1040.capital_gain": 2_000}
    # QDCG line 3: the smaller of 15 and 16 is a loss, so -0-.
    args = r.tax_computation.tax_with_preferential_rates
    assert r.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    assert tax_with_preferential_rates(taxable_income=50_000, qualified_dividends=700, **args).preferential_income == 700


def test_line_16_zero_skips_17_to_21_and_enters_zero():
    # 1a: 1,000 - 1,500 = -500; 8a: 2,500 - 2,000 = 500; 16 = 0.
    r = schedule_d(2025, "single", qof_disposed=False, has_qualified_dividends=True,
                   direct={"1a": {"d": 1_000, "e": 1_500, "transaction_ids": ["Z1"]},
                           "8a": {"d": 2_500, "e": 2_000, "transaction_ids": ["Z2"]}})
    assert r.lines["16"] == 0 and r.destinations == {"f1040.capital_gain": 0}
    assert not {"17.yes", "17.no", "18", "19", "20.yes", "20.no", "21"} & set(r.lines)
    assert r.lines["22.yes"] is True
    assert r.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    assert "$0" in r.work and "-0-" in r.work
    assert r.carryover_to_next_year.short_term == r.carryover_to_next_year.long_term == 0
    _passes(2025, r.lines)


def test_line_22_reached_without_its_answer_is_refused():
    _refused("has_qualified_dividends", year=2025, filing_status="single", qof_disposed=False,
             direct={"8a": {"d": 1_000, "e": 3_000, "transaction_ids": ["L1"]}})


# ── Lines 18 and 19 ───────────────────────────────────────────────────────────────────────────────────────────────


COLLECTIBLE_PAGE = {"box": "D", "d": 8_000, "e": 5_000, "g": 0, "h": 3_000, "transaction_ids": ["C1"], "codes": ["C"]}


def test_line_18_needed_and_missing_is_refused():
    msg = _refused("line 18", year=2025, filing_status="single", qof_disposed=False,
                   form_8949_pages=[COLLECTIBLE_PAGE], form_4952_filed=False)
    assert "code C" in msg and "rate_28_gain" in msg


def test_codes_as_one_string_are_read_letter_by_letter():
    # Form 8949 column (f) lists several codes in one cell ("CW"); a code Q on a Part II page is a 1202 exclusion.
    for codes in ("CW", ["Q"], "q"):
        page = {**COLLECTIBLE_PAGE, "codes": codes}
        _refused("line 18", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[page],
                 form_4952_filed=False)
    # The same codes on a Part I (short-term) page are not 28% rate gain.
    short = {**COLLECTIBLE_PAGE, "box": "A", "codes": "C"}
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[short], has_qualified_dividends=False,
                   direct={"8a": {"d": 100, "e": 50, "transaction_ids": ["S9"]}}, form_4952_filed=False)
    assert r.lines["17.yes"] is True and "18" not in r.lines


def test_line_18_given_goes_on_the_face_and_line_20_is_no():
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[COLLECTIBLE_PAGE], rate_28_gain=3_000,
                   form_4952_filed=False)
    # 8b: d 8,000, e 5,000, h 3,000; 15 = 16 = 3,000; 17 Yes; 18 = 3,000 -> 20 No.
    assert (r.lines["8b.h"], r.lines["15"], r.lines["16"], r.lines["18"]) == (3_000, 3_000, 3_000, 3_000)
    assert r.lines["20.no"] is True and r.tax_computation.worksheet == "schedule_d_tax_worksheet"
    assert r.sources["18"] == ["rate_28_gain (28% Rate Gain Worksheet line 7)"]
    _passes(2025, r.lines)


@pytest.mark.parametrize("box,field,line", [("2d", "collectibles_28", "line 18"), ("2c", "section_1202", "line 18"),
                                            ("2b", "unrecaptured_1250", "line 19")])
def test_a_1099_div_box_2b_2c_2d_amount_needs_its_line(box, field, line):
    dist = [{"amount": 900, "source": "Sample REIT 1099-DIV, boxes 2a/2b-2d", field: 400}]
    msg = _refused(line, year=2025, filing_status="single", qof_disposed=False, capital_gain_distributions=dist,
                   form_4952_filed=False)
    assert f"box {box}" in msg
    r = schedule_d(2025, "single", qof_disposed=False, capital_gain_distributions=dist, form_4952_filed=False,
                   rate_28_gain=0, unrecaptured_1250_gain=400 if field == "unrecaptured_1250" else 0)
    assert r.lines["13"] == 900 and r.schedule_d_required is True      # Exception 1 fails on a 2b-2d amount
    assert r.lines.get("19", 0) == (400 if field == "unrecaptured_1250" else 0)
    assert r.tax_computation.worksheet == ("schedule_d_tax_worksheet" if field == "unrecaptured_1250"
                                           else "qualified_dividends_and_capital_gain")


def test_a_schedule_k1_long_term_gain_needs_lines_18_and_19_answered():
    k1 = [{"line": "12", "amount": 2_500, "source": "Example Partners LP Schedule K-1 (Form 1065), box 9a"}]
    msg = _refused("line 18", year=2025, filing_status="single", qof_disposed=False, k1=k1, form_4952_filed=False)
    assert "line 19" in msg and "Schedule K-1" in msg
    r = schedule_d(2025, "single", qof_disposed=False, k1=k1, form_4952_filed=False, rate_28_gain=0,
                   unrecaptured_1250_gain=0)
    assert (r.lines["12"], r.lines["15"], r.lines["20.yes"]) == (2_500, 2_500, True)


def test_line_18_is_not_asked_when_line_17_is_no():
    # A collectibles LOSS: 15 = -1,000; 16 = 4,000 - 1,000 = 3,000 a gain; 17 No; 18-21 skipped.
    page = {**COLLECTIBLE_PAGE, "d": 4_000, "e": 5_000, "h": -1_000}
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[page], has_qualified_dividends=False,
                   direct={"1a": {"d": 6_000, "e": 2_000, "transaction_ids": ["S1"]}}, rate_28_gain=500)
    assert r.lines["17.no"] is True and "18" not in r.lines
    assert any("not entered" in x for x in r.confirm)


def test_pages_without_codes_leave_line_18_blank_with_a_confirm_entry():
    page = {k: v for k, v in COLLECTIBLE_PAGE.items() if k != "codes"}
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[page], form_4952_filed=False)
    assert "18" not in r.lines and r.lines["20.yes"] is True
    assert any("code C" in x and "rate_28_gain" in x for x in r.confirm)
    assert any("section 1250" in x for x in r.confirm)


# ── Multi-page and multi-box rows; the totals key of calc op form_8949's pages ────────────────────────────────────


def test_box_a_and_box_g_both_total_on_line_1b_and_every_page_adds():
    pages = [{"box": "A", "d": 1_100, "e": 1_000, "g": 0, "h": 100, "transaction_ids": ["A1"]},
             {"box": "A", "d": 2_200, "e": 2_500, "g": 50, "h": -250, "transaction_ids": ["A2"]},
             {"part": "I", "box": "G", "totals": {"d": 700, "e": 900, "g": 0, "h": -200}, "transaction_ids": ["DA1"],
              "page_of_box": 1, "pages_of_box": 1}]
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=pages, has_qualified_dividends=False)
    # 1b: d 1,100 + 2,200 + 700 = 4,000; e 1,000 + 2,500 + 900 = 4,400; g 50; h 100 - 250 - 200 = -350.
    assert {k: r.lines[k] for k in ("1b.d", "1b.e", "1b.g", "1b.h")} == {"1b.d": 4_000, "1b.e": 4_400, "1b.g": 50,
                                                                         "1b.h": -350}
    assert r.sources["1b"] == ["A1", "A2", "DA1"]
    _passes(2025, r.lines)


def test_other_forms_and_schedules_k1_enter_lines_4_5_11_12():
    r = schedule_d(2025, "married_filing_jointly", qof_disposed=False, has_qualified_dividends=False,
                   other_forms=[{"line": "4", "form": "6781", "amount": "-1,200.40", "source": "Form 6781 line 8"},
                                {"line": "11", "form": "Form 6781", "amount": "-1,800.60", "source": "Form 6781 line 9"},
                                {"line": "11", "form": 4797, "amount": 500, "source": "Form 4797 Part I"}],
                   k1=[{"line": "5", "amount": 300.25, "source": "Example S Corp K-1 box 7"},
                       {"line": "12", "amount": -900, "source": "Example S Corp K-1 box 8a"}])
    # 4 = -1,200.40 -> -1,200; 5 = 300; 7 = -900. 11 = -1,800.60 + 500 = -1,300.60 -> -1,301; 12 = -900;
    # 15 = -2,201; 16 = -3,101; 21 = 3,000.
    assert (r.lines["4"], r.lines["5"], r.lines["7"], r.lines["11"], r.lines["12"], r.lines["15"]) == (
        -1_200, 300, -900, -1_301, -900, -2_201)
    assert (r.lines["16"], r.lines["21"]) == (-3_101, 3_000)
    _passes(2025, r.lines)


# ── Schedule D not required (Form 1040 instructions, Exception 1) ─────────────────────────────────────────────────


def test_capital_gain_distributions_alone_need_no_schedule_d():
    r = schedule_d(2025, "single", qof_disposed=False, form_4952_filed=False,
                   capital_gain_distributions=[{"amount": "120.30", "source": "Fund One 1099-DIV"},
                                               {"amount": "79.80", "source": "Fund Two 1099-DIV"}])
    # 13 = 120.30 + 79.80 = 200.10 -> 200 (added with cents, rounded once).
    assert r.schedule_d_required is False and r.lines["13"] == 200
    assert r.destinations == {"f1040.capital_gain": 200}
    assert r.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    assert any("Schedule D is NOT required" in x and "Schedule D not required" in x for x in r.confirm)


def test_distributions_plus_a_carryover_need_schedule_d():
    r = schedule_d(2025, "single", qof_disposed=False, has_qualified_dividends=False,
                   capital_gain_distributions=[{"amount": 200, "source": "Fund One 1099-DIV"}],
                   carryover={"short_term": 0, "long_term": 1_000, "source": "2024 worksheet"})
    assert r.schedule_d_required is True and (r.lines["15"], r.lines["21"]) == (-800, 800)


# ── TY2023 / TY2024 ───────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year", [2023, 2024])
def test_2023_2024_name_form_1040_line_7(year):
    r = schedule_d(year, "single", qof_disposed=False, form_4952_filed=False,
                   direct={"8a": {"d": 5_000, "e": 2_000, "transaction_ids": ["Y1"]}})
    assert r.destinations == {"f1040.capital_gain": 3_000}
    assert "Form 1040 line 7 $3,000" in r.work and "line 7a" not in r.work
    _passes(year, r.lines)
    loss = schedule_d(year, MFS, qof_disposed=False, has_qualified_dividends=False,
                      direct={"8a": {"d": 1_000, "e": 4_000, "transaction_ids": ["Y2"]}})
    assert "Form 1040 line 7 -$1,500" in loss.work and loss.lines["21"] == 1_500
    assert any("irs-prior/i1040sd--%d.pdf" % year in c.url for c in loss.citations)


def test_2023_carryover_uses_the_2024_worksheet():
    r = schedule_d(2023, "single", qof_disposed=False, has_qualified_dividends=False,
                   taxable_income_before_capital_loss=1_000,
                   direct={"1a": {"d": 1_000, "e": 6_000, "transaction_ids": ["Y3"]}})
    # 7 = 16 = -5,000; 21 = 3,000. Worksheet: 1 = 1,000 - 3,000 = -2,000; 3 = max(0, -2,000 + 3,000) = 1,000;
    # 4 = 1,000; 5 = 5,000; 8 = 4,000 (only 1,000 of the pool was used: taxable income ran out).
    assert (r.carryover_to_next_year.short_term, r.carryover_to_next_year.long_term) == (4_000, 0)
    assert r.carryover_to_next_year.taxable_income == -2_000
    assert not any("DRAFT" in x for x in r.confirm)


@pytest.mark.parametrize("box", ["G", "H", "I", "J", "K", "L"])
def test_2024_has_no_digital_asset_boxes(box):
    page = {"box": box, "d": 100, "e": 50, "g": 0, "h": 50, "transaction_ids": ["DA9"]}
    msg = _refused("prints only boxes A-F", year=2024, filing_status="single", qof_disposed=False,
                   form_8949_pages=[page], form_4952_filed=False, has_qualified_dividends=False)
    assert f"box {box}" in msg


# ── Anomalies (each REFUSED, no number) ───────────────────────────────────────────────────────────────────────────


def test_qof_disposed_missing_is_refused():
    kwargs = dict(year=2025, filing_status="single", direct={"8a": {"d": 1, "e": 0, "transaction_ids": ["Q0"]}},
                  form_4952_filed=False)
    _refused("qof_disposed is required", **kwargs)
    _refused("qof_disposed must be true or false", qof_disposed="no", **kwargs)


def test_t1_on_a_form_8949_page_and_in_line_1a_is_double_counting():
    page = {"box": "A", "d": 5_000, "e": 4_800, "g": 0, "h": 200, "transaction_ids": ["T1"]}
    msg = _refused("double counting", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[page],
                   direct=S2_DIRECT, has_qualified_dividends=False)
    assert "'T1'" in msg


def test_the_same_id_on_two_pages_is_double_counting():
    pages = [{"box": "E", "d": 3_000, "e": 9_000, "g": 0, "h": -6_000, "transaction_ids": ["T17"]},
             {"box": "E", "d": 3_000, "e": 9_000, "g": 0, "h": -6_000, "transaction_ids": ["T17"]}]
    _refused("double counting", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=pages,
             has_qualified_dividends=False)


def test_a_reimported_statement_total_is_refused_unless_both_are_marked_distinct():
    page = {"box": "B", "d": 2_000, "e": 2_600, "g": 0, "h": -600, "source": "Example Broker 1099-B summary, box B"}
    _refused("re-imported", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[page, page],
             has_qualified_dividends=False)
    dist = {"amount": 75, "source": "Fund One 1099-DIV"}
    _refused("re-imported", year=2025, filing_status="single", qof_disposed=False,
             capital_gain_distributions=[dist, dist], form_4952_filed=False)
    marked = {**page, "distinct": True}
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[marked, marked], has_qualified_dividends=False)
    assert (r.lines["2.d"], r.lines["2.h"]) == (4_000, -1_200)
    _refused("re-imported", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[marked, page],
             has_qualified_dividends=False)


@pytest.mark.parametrize("page,match", [
    ({"box": "A", "d": 900, "e": 1_000, "g": 0, "h": 100}, r"\(h\) 100 is not"),
    ({"box": "A", "d": "900.40", "e": 1_000, "g": 0, "h": -100}, "has cents"),
    ({"box": "Z", "d": 900, "e": 1_000, "g": 0, "h": -100}, "not a Form 8949 box"),
    ({"box": "A", "d": -900, "e": 1_000, "g": 0, "h": -1_900}, "cannot be negative"),
    ({"box": "A", "d": 900, "h": -100}, "missing"),
    ({"box": "D", "part": "I", "d": 900, "e": 1_000, "g": 0, "h": -100}, "Part II box"),
    ({"box": "A", "proceeds": 900, "d": 900, "e": 1_000, "h": -100}, "unknown keys"),
    ({"box": "A", "d": True, "e": 1_000, "h": -100}, "must be a number"),
    ({"box": "A", "d": "NaN", "e": 1_000, "h": -100}, "not a well-formed amount: 'NaN'"),
    ({"box": "A", "d": 900, "totals": {"d": 900, "e": 1_000, "g": 0, "h": -100}}, "not both"),
    ({"box": "A", "d": 900, "e": 1_000, "h": -100, "transaction_ids": "T1"}, "list of transaction ids"),
])
def test_a_bad_form_8949_page_is_refused(page, match):
    _refused(match, year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[page],
             has_qualified_dividends=False)


@pytest.mark.parametrize("direct,match", [
    ({"1a": {"d": 100, "e": 50, "g": 5, "transaction_ids": ["X"]}}, "no column"),
    ({"1a": {"d": 100, "e": 50}}, "provenance"),
    ({"1a": {"d": "100.40", "e": "50.10", "h": 51, "source": "s"}}, r"is not d 100 - e 50 = 50"),
    ({"1b": {"d": 100, "e": 50, "source": "s"}}, "only '1a' and '8a'"),
    ({"8a": {"d": 100, "e": -50, "source": "s"}}, "cannot be negative"),
])
def test_a_bad_line_1a_or_8a_total_is_refused(direct, match):
    _refused(match, year=2025, filing_status="single", qof_disposed=False, direct=direct, form_4952_filed=False,
             has_qualified_dividends=False)


def test_a_negative_carryover_is_refused():
    _refused("negative carryover", year=2025, filing_status="single", qof_disposed=False,
             carryover={"short_term": -500, "long_term": 0, "source": "2024 worksheet"}, has_qualified_dividends=False)


def test_a_1040_nr_filer_is_refused():
    _refused("Form 1040-NR", year=2025, filing_status="single", qof_disposed=False, nonresident_alien=True,
             direct={"8a": {"d": 1, "e": 0, "transaction_ids": ["NR1"]}})


@pytest.mark.parametrize("other,match", [
    ({"line": "4", "form": "4797", "amount": 100, "source": "s"}, "does not go on Schedule D line 4"),
    ({"line": "11", "form": "6252", "amount": -100, "source": "s"}, "cannot be negative"),
    ({"line": "7", "form": "6252", "amount": 100, "source": "s"}, "'4' \\(short-term\\) or '11'"),
    ({"line": "11", "form": "2439", "amount": 100}, "needs its source"),
])
def test_a_bad_other_form_is_refused(other, match):
    _refused(match, year=2025, filing_status="single", qof_disposed=False, other_forms=[other],
             form_4952_filed=False, rate_28_gain=0, unrecaptured_1250_gain=0, has_qualified_dividends=False)


def test_a_box_2d_amount_above_box_2a_is_refused():
    _refused("between 0 and box 2a", year=2025, filing_status="single", qof_disposed=False, form_4952_filed=False,
             capital_gain_distributions=[{"amount": 100, "collectibles_28": 150, "source": "Fund One 1099-DIV"}])


def test_qof_yes_without_a_form_8949_page_is_refused():
    _refused("attach Form 8949", year=2025, filing_status="single", qof_disposed=True, form_4952_filed=False,
             direct={"8a": {"d": 1_000, "e": 400, "transaction_ids": ["QOF1"]}})


def test_qof_yes_with_its_page_checks_the_yes_box():
    page = {"box": "D", "d": 1_000, "e": 400, "g": 0, "h": 600, "transaction_ids": ["QOF1"], "codes": ["Z"]}
    r = schedule_d(2025, "single", qof_disposed=True, form_8949_pages=[page], form_4952_filed=False)
    assert r.lines["qof.yes"] is True and "qof.no" not in r.lines
    assert any("Form 8997" in x for x in r.confirm)


def test_nothing_to_report_and_unsupported_years_are_refused():
    _refused("nothing was passed", year=2025, filing_status="single", qof_disposed=False)
    _refused("TY2023-2026 only", year=2022, filing_status="single", qof_disposed=False,
             direct={"8a": {"d": 1, "e": 0, "transaction_ids": ["OLD"]}})
    with pytest.raises(ValueError, match="unknown filing_status"):
        schedule_d(2025, "married", qof_disposed=False)


def test_a_negative_line_18_is_refused():
    _refused("worksheet's last line", year=2025, filing_status="single", qof_disposed=False,
             form_8949_pages=[COLLECTIBLE_PAGE], rate_28_gain=-5, form_4952_filed=False)


def test_identical_lots_on_two_pages_with_their_ids_are_not_a_reimport():
    # Two box A pages whose totals happen to match, each with its own transaction ids, from one statement.
    pages = [{"box": "A", "d": 900, "e": 1_000, "g": 0, "h": -100, "transaction_ids": ["P1"], "source": "Same 1099-B"},
             {"box": "A", "d": 900, "e": 1_000, "g": 0, "h": -100, "transaction_ids": ["P2"], "source": "Same 1099-B"}]
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=pages, has_qualified_dividends=False)
    assert r.lines["1b.h"] == -200


# ── Review fixes (the P1-09b adversarial review and cross-checks, as the lead decided them) ───────────────────────────
# SD-1 .. SD-7 are the review's findings; "carryover dump", "page year" and "amount strings" are the cross-checks'.

SDTW_4952_CLAUSE = "if you file Form 4952 and you have an amount on line 4g, even if you don't need to file Schedule D"
# Line 16 a loss (1,000 - 3,000 = -2,000), and line 17 No (7 = 4,000, 15 = -1,000, 16 = 3,000): both reach line 22.
LINE_22_PATHS = [{"8a": {"d": 1_000, "e": 3_000, "source": "Sample Bank 01 1099-B, long-term total"}},
                 {"1a": {"d": 5_000, "e": 1_000, "source": "Sample Bank 01 1099-B, short-term total"},
                  "8a": {"d": 1_000, "e": 2_000, "source": "Sample Bank 01 1099-B, long-term total"}}]


@pytest.mark.parametrize("direct", LINE_22_PATHS)
def test_sd1_line_22_yes_with_form_4952_filed_goes_to_the_schedule_d_tax_worksheet(direct):
    r = schedule_d(2025, "single", qof_disposed=False, direct=direct, has_qualified_dividends=True,
                   form_4952_filed=True, taxable_income_before_capital_loss=50_000)
    assert r.lines["22.yes"] is True and not {"20.yes", "20.no"} & set(r.lines)
    assert r.tax_computation.worksheet == "schedule_d_tax_worksheet"
    assert r.tax_computation.tax_with_preferential_rates is None
    assert "Form 4952" in r.tax_computation.reason and SDTW_4952_CLAUSE in r.tax_computation.reason
    # The line 4g condition is the filer's to confirm (otherwise the heading's 'Otherwise' sends it back to QDCG).
    assert any("only because Form 4952 is filed" in x and "line 4g" in x and "'Otherwise'" in x for x in r.confirm)
    assert any("no calc op computes" in x and "Line 22 is Yes" in x for x in r.confirm)
    assert not any(x.startswith("Figure the tax") for x in r.confirm)          # no tax_with_preferential_rates hand-off


@pytest.mark.parametrize("direct", LINE_22_PATHS)
def test_sd1_line_22_yes_without_a_form_4952_answer_keeps_qdcg_and_quotes_the_line_4g_clause(direct):
    r = schedule_d(2025, "single", qof_disposed=False, direct=direct, has_qualified_dividends=True)
    assert r.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    assert r.tax_computation.tax_with_preferential_rates is not None
    [note] = [x for x in r.confirm if "form_4952_filed was not passed" in x]
    assert SDTW_4952_CLAUSE in note and "Instructions for Schedule D (2025), Schedule D Tax Worksheet" in note
    # Answered No: the Qualified Dividends and Capital Gain Tax Worksheet, with no Form 4952 note.
    r = schedule_d(2025, "single", qof_disposed=False, direct=direct, has_qualified_dividends=True,
                   form_4952_filed=False)
    assert r.tax_computation.worksheet == "qualified_dividends_and_capital_gain"
    assert not any("4952" in x for x in r.confirm)


def test_sd1_line_22_no_is_the_regular_tax_whatever_form_4952_says():
    # The worksheet heading's Exception: line 15 or 16 zero or less and no qualified dividends -> neither worksheet.
    r = schedule_d(2025, "single", qof_disposed=False, direct=LINE_22_PATHS[0], has_qualified_dividends=False,
                   form_4952_filed=True)
    assert r.lines["22.no"] is True and r.tax_computation.worksheet is None


DISTRIBUTION_ONLY = [{"amount": "400.00", "source": "Sample Fund 01 1099-DIV, box 2a"}]


@pytest.mark.parametrize("given", [{"rate_28_gain": 0, "unrecaptured_1250_gain": 150},
                                   {"rate_28_gain": 150, "unrecaptured_1250_gain": 0},
                                   {"rate_28_gain": 150}])
def test_sd2_a_line_18_or_19_amount_rules_out_schedule_d_not_required(given):
    r = schedule_d(2025, "single", qof_disposed=False, capital_gain_distributions=DISTRIBUTION_ONLY,
                   form_4952_filed=False, **given)
    line = "18" if given.get("rate_28_gain") else "19"
    assert r.lines[line] == 150 and r.lines["20.no"] is True
    assert r.schedule_d_required is True
    assert not any("Schedule D is NOT required" in x for x in r.confirm)
    [why] = [x for x in r.confirm if x.startswith("Schedule D is required although")]
    assert f"line {line} $150" in why and "box 2b, 2c or 2d" in why and "condition 2" in why
    assert r.tax_computation.worksheet == "schedule_d_tax_worksheet"
    # Form 4952 is not filed, so the reason does not name it.
    assert "4952" not in r.tax_computation.reason


def test_sd2_zero_worksheet_amounts_keep_schedule_d_not_required():
    r = schedule_d(2025, "single", qof_disposed=False, capital_gain_distributions=DISTRIBUTION_ONLY,
                   form_4952_filed=False, rate_28_gain=0, unrecaptured_1250_gain=0)
    assert r.schedule_d_required is False and "18" not in r.lines and "19" not in r.lines


def test_sd2_the_schedule_d_tax_worksheet_reason_names_form_4952_only_when_it_is_filed():
    filed = schedule_d(2025, "single", qof_disposed=False, capital_gain_distributions=DISTRIBUTION_ONLY,
                       form_4952_filed=True)
    assert filed.schedule_d_required is False and SDTW_4952_CLAUSE in filed.tax_computation.reason
    # Line 18 above zero (no Form 4952): the worksheet is reached through line 18, and the reason says nothing of 4952.
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[COLLECTIBLE_PAGE], rate_28_gain=3_000,
                   form_4952_filed=False)
    assert r.tax_computation.worksheet == "schedule_d_tax_worksheet" and "4952" not in r.tax_computation.reason


K1_SOURCE = "Example LP Schedule K-1 (Form 1065) 2025, boxes 8 and 9a"


def test_sd3_one_schedule_k1_with_equal_short_and_long_term_amounts_is_two_entries():
    r = schedule_d(2025, "single", qof_disposed=False, rate_28_gain=0, unrecaptured_1250_gain=0, form_4952_filed=False,
                   k1=[{"line": "5", "amount": 700, "source": K1_SOURCE},
                       {"line": "12", "amount": 700, "source": K1_SOURCE}])
    # 5 = 700 -> 7 = 700; 12 = 700 -> 15 = 700; 16 = 1,400.
    assert (r.lines["5"], r.lines["12"], r.lines["7"], r.lines["15"], r.lines["16"]) == (700, 700, 700, 700, 1_400)
    assert r.sources["5"] == r.sources["12"] == [K1_SOURCE]
    # The same line twice is still a re-import.
    _refused("re-imported", year=2025, filing_status="single", qof_disposed=False, rate_28_gain=0,
             unrecaptured_1250_gain=0, form_4952_filed=False,
             k1=[{"line": "12", "amount": 700, "source": K1_SOURCE},
                 {"line": "12", "amount": 700, "source": K1_SOURCE}])


def test_sd3_the_same_statement_on_two_destinations_is_not_a_reimport():
    # Form 4684's short-term and long-term results, equal by chance (lines 4 and 11).
    form_4684 = "Form 4684 (2025), Section B"
    r = schedule_d(2025, "single", qof_disposed=False, rate_28_gain=0, unrecaptured_1250_gain=0, form_4952_filed=False,
                   other_forms=[{"line": "4", "form": "4684", "amount": 250, "source": form_4684},
                                {"line": "11", "form": "4684", "amount": 250, "source": form_4684}])
    assert (r.lines["4"], r.lines["11"], r.lines["16"]) == (250, 250, 500)
    # A box B and a box E statement total with the same source and amounts: two boxes, two rows (2 and 9).
    summary = "Sample Bank 01 1099-B summary"
    pages = [{"box": "B", "d": 2_000, "e": 2_600, "g": 0, "h": -600, "source": summary},
             {"box": "E", "d": 2_000, "e": 2_600, "g": 0, "h": -600, "source": summary}]
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=pages, has_qualified_dividends=False)
    assert (r.lines["2.h"], r.lines["9.h"], r.lines["16"]) == (-600, -600, -1_200)


@pytest.mark.parametrize("box,line", [("A", "1a"), ("G", "1a"), ("D", "8a"), ("J", "8a")])
def test_sd3_one_statement_total_as_a_basis_reported_page_and_as_line_1a_8a_is_a_reimport(box, line):
    """Lead review (2026-12-17): box A/G and line 1a (D/J and 8a) take the same sales, so the key joins them."""
    summary = "Sample Bank 01 1099-B summary, basis reported"
    page = {"box": box, "d": 2_000, "e": 1_800, "g": 0, "h": 200, "source": summary}
    total = {"d": 2_000, "e": 1_800, "source": summary}
    _refused("re-imported", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[page],
             direct={line: total}, has_qualified_dividends=False, form_4952_filed=False)
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[{**page, "distinct": True}],
                   direct={line: {**total, "distinct": True}}, has_qualified_dividends=False, form_4952_filed=False)
    assert r.lines["16"] == 400


def test_sd4_line_20_is_no_without_form_4952_when_line_18_or_19_is_above_zero():
    page = {"box": "F", "d": 5_000, "e": 1_000, "g": 0, "h": 4_000, "codes": ["C"], "transaction_ids": ["X1"]}
    r = schedule_d(2025, "single", qof_disposed=False, form_8949_pages=[page], rate_28_gain=4_000,
                   unrecaptured_1250_gain=0)
    assert (r.lines["18"], r.lines["20.no"]) == (4_000, True) and "20.yes" not in r.lines
    assert r.tax_computation.worksheet == "schedule_d_tax_worksheet"
    assert r.inputs["form_4952_filed"] is None and "Form 4952 not asked" in r.work
    assert not any("only because Form 4952" in x for x in r.confirm)
    # Line 19 above zero (a 1099-DIV box 2b amount), Form 4952 not passed: No as well.
    dist = [{"amount": 400, "unrecaptured_1250": 150, "source": "Sample REIT 1099-DIV, boxes 2a and 2b"}]
    r = schedule_d(2025, "single", qof_disposed=False, capital_gain_distributions=dist, rate_28_gain=0,
                   unrecaptured_1250_gain=150)
    assert (r.lines["19"], r.lines["20.no"]) == (150, True)


def test_sd4_line_20_with_18_and_19_both_zero_still_needs_form_4952():
    msg = _refused("form_4952_filed", year=2025, filing_status="single", qof_disposed=False,
                   form_8949_pages=[COLLECTIBLE_PAGE], rate_28_gain=0, unrecaptured_1250_gain=0)
    assert "both zero or blank" in msg


@pytest.mark.parametrize("year,capital,box_text,key", [
    (2023, "7", "check its 'Schedule D not required' box, printed on line 7 itself", "7.not_required"),
    (2024, "7", "check its 'Schedule D not required' box, printed on line 7 itself", "7.not_required"),
    (2025, "7a", "check the 'Schedule D not required' box on line 7b, printed beside it", "7b.schedule_d_not_required"),
    (2026, "7a", "check the 'Schedule D not required' box on line 7b, printed beside it", "7b.schedule_d_not_required"),
])
def test_sd5_the_not_required_confirm_names_the_box_where_each_years_form_1040_prints_it(year, capital, box_text, key):
    r = schedule_d(year, "single", qof_disposed=False, form_4952_filed=False,
                   capital_gain_distributions=[{"amount": "250.00", "source": "Sample Fund 01 1099-DIV"}])
    [note] = [x for x in r.confirm if "Schedule D is NOT required" in x]
    assert f"Enter $250 on Form 1040 line {capital} and {box_text}" in note and f"'{key}'" in note
    # The key named is the year's own f1040 pack checkbox.
    f1040 = load_pack(REPO_ROOT / f"formpacks/federal/{year}/f1040/pack.yaml")
    assert any(f.line == key and f.type == "checkbox" for f in f1040.fields)


def test_sd6_a_page_with_cents_is_refused_as_this_ops_whole_dollar_convention():
    page = {"box": "A", "d": "1000.40", "e": "900.15", "g": 0, "h": "100.25", "transaction_ids": ["L1"]}
    msg = _refused("has cents", year=2025, filing_status="single", qof_disposed=False, form_8949_pages=[page],
                   has_qualified_dividends=False)
    assert "this op takes Form 8949 pages kept in whole dollars" in msg
    assert "The IRS also allows a Form 8949 kept in cents" in msg and "which this op does not take" in msg
    assert "so it is a whole number" not in msg


def test_sd7_a_carryover_into_a_draft_only_year_asks_for_a_re_verify():
    r = _s2()                                                   # 2025 -> 2026: the 2026 instructions are a DRAFT
    assert 2026 in calc._CAPITAL_LOSS_DRAFT_ONLY
    assert "read only on the IRS DRAFT" in r.carryover_to_next_year.basis
    assert "i1040sd--dft.pdf" in r.carryover_to_next_year.basis
    assert any("2026 Instructions for Schedule D, posted only as a DRAFT" in x and "Re-verify" in x for x in r.confirm)


def test_sd7_a_carryover_into_a_year_whose_instructions_are_not_posted_asks_for_a_re_verify():
    r = _s3(taxable_income_before_capital_loss=20_000)          # 2026 -> 2027: no 2027 instructions
    assert 2026 in calc._CAPITAL_LOSS_VERIFIED_REVISIONS and 2027 not in calc._CAPITAL_LOSS_VERIFIED_REVISIONS
    c = r.carryover_to_next_year
    assert (c.to_year, c.short_term, c.long_term) == (2027, 0, 1_600)
    assert "2027 Instructions for Schedule D, which are not posted" in c.basis
    assert any("2027 Instructions for Schedule D, which are not posted" in x and "Re-verify" in x for x in r.confirm)


def test_sd7_a_carryover_into_a_final_year_needs_no_re_verify(monkeypatch):
    r = schedule_d(2023, "single", qof_disposed=False, has_qualified_dividends=False,
                   taxable_income_before_capital_loss=1_000,
                   direct={"1a": {"d": 1_000, "e": 6_000, "transaction_ids": ["Y3"]}})
    assert "read on the final revision, i1040sd--2024.pdf" in r.carryover_to_next_year.basis
    assert not any("Re-verify" in x for x in r.confirm)
    # The rule follows calc's tables, not a typed year: list the 2024 revision as draft-only and the same call asks.
    monkeypatch.setitem(calc._CAPITAL_LOSS_DRAFT_ONLY, 2024, ("https://www.irs.gov/pub/irs-dft/example.pdf", "Jan 1"))
    r = schedule_d(2023, "single", qof_disposed=False, has_qualified_dividends=False,
                   taxable_income_before_capital_loss=1_000,
                   direct={"1a": {"d": 1_000, "e": 6_000, "transaction_ids": ["Y3"]}})
    assert any("2024 Instructions for Schedule D, posted only as a DRAFT" in x for x in r.confirm)


@pytest.mark.parametrize("mode", ["python", "json"])
def test_carryover_dump_last_years_carryover_to_next_year_passes_straight_back_in(mode):
    s2 = _s2()
    dumped = s2.carryover_to_next_year.model_dump(mode=mode)
    r = _s3(carryover=dumped)
    # The same S3 lines as the typed-in carryover {400, 5,000}.
    assert r.lines == _s3().lines
    source = "calc schedule_d carryover_to_next_year from TY2025: " + s2.carryover_to_next_year.basis
    assert r.sources["6"] == r.sources["14"] == [source]
    assert r.inputs["carryover"] == {"short_term": 400, "long_term": 5_000, "source": source}


def test_carryover_dump_for_another_year_or_with_unknown_keys_is_refused():
    dumped = _s2().carryover_to_next_year.model_dump()          # to_year 2026
    msg = _refused("wrong year", year=2025, filing_status=MFS, qof_disposed=False, carryover=dumped,
                   direct=S2_DIRECT, has_qualified_dividends=False)
    assert "TY2026" in msg and "TY2025" in msg
    _refused("unknown keys", year=2026, filing_status="single", qof_disposed=False,
             carryover={**dumped, "source": "typed"},
             direct={"8a": {"d": 2_000, "e": 1_200, "transaction_ids": ["U1"]}}, has_qualified_dividends=False)
    _refused("to_year must be a tax year", year=2026, filing_status="single", qof_disposed=False,
             carryover={**dumped, "to_year": True}, has_qualified_dividends=False)


def test_page_year_a_page_or_total_from_another_tax_year_is_refused():
    page = {**S2_PAGES[2], "year": 2024}
    msg = _refused("a TY2024 Form 8949 page on a TY2025 Schedule D", year=2025, filing_status=MFS, qof_disposed=False,
                   form_8949_pages=[page], has_qualified_dividends=False)
    assert "form_8949_pages[0]" in msg
    _refused("TY2024 line 8a total on a TY2025 Schedule D", year=2025, filing_status=MFS, qof_disposed=False,
             direct={"8a": {**S2_DIRECT["8a"], "year": 2024}}, has_qualified_dividends=False)
    _refused("must be the tax year", year=2025, filing_status=MFS, qof_disposed=False,
             form_8949_pages=[{**S2_PAGES[2], "year": "last"}], has_qualified_dividends=False)


def test_page_year_this_years_stamp_is_accepted():
    pages = [{**p, "year": 2025} for p in S2_PAGES]
    direct = {line: {**entry, "year": 2025} for line, entry in S2_DIRECT.items()}
    assert _s2(form_8949_pages=pages, direct=direct).lines == _s2().lines


BAD_AMOUNTS = ["1.234,56", "12,34.50", "1e3", "$ 1,234.56", "(1,234)", "1,23.00", "12,34", "1,2345", ".50", "5."]


@pytest.mark.parametrize("bad", BAD_AMOUNTS)
@pytest.mark.parametrize("where", ["page", "direct", "other_forms", "k1", "distribution", "box_2b", "carryover",
                                   "rate_28_gain", "taxable_income"])
def test_amount_strings_that_are_not_well_formed_are_refused_everywhere(bad, where):
    base = dict(year=2025, filing_status="single", qof_disposed=False, has_qualified_dividends=False,
                form_4952_filed=False, rate_28_gain=0, unrecaptured_1250_gain=0,
                direct={"8a": {"d": 100, "e": 50, "transaction_ids": ["A1"]}})
    name, over = {
        "page": ("form_8949_pages[0].e", {"form_8949_pages": [{"box": "A", "d": 900, "e": bad, "h": -100,
                                                               "transaction_ids": ["P1"]}]}),
        "direct": ("direct['1a'].d", {"direct": {"1a": {"d": bad, "e": 50, "transaction_ids": ["D1"]}}}),
        "other_forms": ("other_forms[0].amount", {"other_forms": [{"line": "4", "form": "6781", "amount": bad,
                                                                   "source": "Form 6781 line 8"}]}),
        "k1": ("k1[0].amount", {"k1": [{"line": "5", "amount": bad, "source": "Example S Corp K-1 box 7"}]}),
        "distribution": ("capital_gain_distributions[0].amount",
                         {"capital_gain_distributions": [{"amount": bad, "source": "Fund One 1099-DIV"}]}),
        "box_2b": ("capital_gain_distributions[0].unrecaptured_1250",
                   {"capital_gain_distributions": [{"amount": 9_000, "unrecaptured_1250": bad,
                                                    "source": "Fund One 1099-DIV"}]}),
        "carryover": ("carryover.long_term", {"carryover": {"short_term": 0, "long_term": bad, "source": "2024 ws"}}),
        "rate_28_gain": ("rate_28_gain", {"rate_28_gain": bad}),
        "taxable_income": ("taxable_income_before_capital_loss", {"taxable_income_before_capital_loss": bad}),
    }[where]
    msg = _refused("is not a well-formed amount", **{**base, **over})
    assert (f"{name} is not a well-formed amount: '{bad}' (digits, optional comma thousands groups, a dot before "
            f"cents, e.g. 1,234.56)") in msg


@pytest.mark.parametrize("good,expected", [("1,234.56", 1_235), ("$1,234.56", 1_235), (" 1,234.56 ", 1_235),
                                           ("1234.49", 1_234), ("12,345,678", 12_345_678), ("0", 0), ("$7", 7)])
def test_amount_strings_that_are_well_formed_are_read(good, expected):
    r = schedule_d(2025, "single", qof_disposed=False, has_qualified_dividends=False, form_4952_filed=False,
                   rate_28_gain=0, unrecaptured_1250_gain=0,
                   other_forms=[{"line": "11", "form": "4684", "amount": good, "source": "Form 4684 Section B"}])
    assert r.lines["11"] == expected
    loss = schedule_d(2025, "single", qof_disposed=False, has_qualified_dividends=False,
                      k1=[{"line": "12", "amount": f"-{good.strip()}", "source": "Example S Corp K-1 box 8a"}])
    assert loss.lines["12"] == -expected


@pytest.mark.parametrize("value,match", [(True, "must be a number"), ("NaN", "well-formed"), ("-Infinity", "well-formed"),
                                         (float("nan"), "finite"), (float("inf"), "finite"), ([1], "must be a number")])
def test_amount_bools_nan_and_infinities_stay_refused(value, match):
    _refused(match, year=2025, filing_status="single", qof_disposed=False, has_qualified_dividends=False,
             k1=[{"line": "5", "amount": value, "source": "Example S Corp K-1 box 7"}])


def test_amount_numbers_are_read_as_before():
    r = schedule_d(2025, "single", qof_disposed=False, has_qualified_dividends=True, form_4952_filed=False,
                   k1=[{"line": "5", "amount": 300.25, "source": "K-1 A"}, {"line": "5", "amount": Decimal("99.80"),
                                                                            "source": "K-1 B"},
                       {"line": "5", "amount": -1_000, "source": "K-1 C"}])
    # 300.25 + 99.80 - 1,000 = -599.95 -> -600.
    assert r.lines["5"] == -600
