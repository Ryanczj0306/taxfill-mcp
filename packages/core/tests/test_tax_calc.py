"""Golden tests for the deterministic tax-math engine (calc.py, M1).

All fixtures are synthetic or transcribed from PUBLISHED official IRS
documents; no real taxpayer data. Tests run fully offline: the documents
below were fetched and transcribed at development time, and the published
values are hardcoded here as golden fixtures.

Sources (verified against the official PDFs):

* 2023 Tax Table & Tax Computation Worksheet:
  https://www.irs.gov/pub/irs-prior/i1040tt--2023.pdf
  ("1040 and 1040-SR TAX AND EARNED INCOME CREDIT TABLES", Cat. No. 24327A)
* 2023 rate schedules & standard deduction: Rev. Proc. 2022-38,
  https://www.irs.gov/pub/irs-drop/rp-22-38.pdf (Sections 3.01 and 3.15)
* 2023 Schedule SE: https://www.irs.gov/pub/irs-prior/f1040sse--2023.pdf
* 2023 Schedule 8812 (CTC/ODC/ACTC) and its instructions:
  https://www.irs.gov/pub/irs-prior/f1040s8--2023.pdf; 2021 ARPA rules from
  the 2021 Schedule 8812 instructions (i1040s8--2021.pdf)
* EITC parameters: Rev. Proc. 2022-38 Section 3.06 (2023) and the per-year
  Rev. Procs. cited in knowledge/federal/<year>.yaml (2021 as amended by
  ARPA: Rev. Proc. 2021-23 Section 4)
* IRA pro-rata / Roth conversions (Phase I, I1 — pitfall P-009): Form 8606,
  every revision 2019-2025 (https://www.irs.gov/pub/irs-prior/f8606--<year>.pdf)
  and the 2025 instructions (i8606--2025.pdf); IRC 408(d)(2) and IRC 1411(c)(5)
  from uscode.house.gov (title 26 sections 408 and 1411, prelim edition);
  Notice 2008-30 (https://www.irs.gov/pub/irs-drop/n-08-30.pdf); Notice 2014-54
  (n-14-54.pdf); Pub 590-A Table 1-5 + ch. 2 and Pub 590-B ch. 1
  (p590a.pdf / p590b.pdf). The 2026 figures the conversion tests use come from
  knowledge/federal/2026.yaml (Rev. Proc. 2025-32).
* HSAs (Phase I, I2): Form 8889, every revision 2019-2025
  (https://www.irs.gov/pub/irs-prior/f8889--<year>.pdf) and the 2025
  instructions (i8889--2025.pdf); Publication 969 (2025)
  (https://www.irs.gov/pub/irs-pdf/p969.pdf), whose three worked examples
  (the two last-month-rule examples and the Medicare proration) are reproduced
  to the cent below; IRC 223 and IRC 4973 from uscode.house.gov (title 26,
  prelim edition); Rev. Rul. 2004-45
  (https://www.irs.gov/pub/irs-drop/rr-04-45.pdf) for the health-FSA/HRA
  mutual exclusion, including a spouse's; Rev. Proc. 2025-19
  (https://www.irs.gov/pub/irs-drop/rp-25-19.pdf) for the 2026 amounts.
* Equity comp + capital losses (Phase I, I3): IRC 421, 422, 423, 1211, 1212,
  1222, 151 and 3121 from uscode.house.gov (title 26, prelim edition);
  Publication 525 (2025) (https://www.irs.gov/pub/irs-pdf/p525.pdf), whose
  Examples 10 and 11 — the same ESPP facts with a qualifying and a disqualifying
  sale — are reproduced to the dollar below; Publication 550 (2025)
  (https://www.irs.gov/pub/irs-pdf/p550.pdf) chapter 4, whose Bob-and-Shelly
  carryover example is likewise reproduced; Form 3922 and Form 3921 (both Rev.
  April 2025) for the box layouts; Form 8949 (2025) and its instructions
  (f8949.pdf / i8949.pdf) for the box legend, the code-B rule and the Worksheet
  for Basis Adjustments in Column (g); Schedule D (Form 1040) for 2023, 2024 and
  2025 plus the Capital Loss Carryover Worksheet in the 2022-2025 instructions
  (f1040sd--<year>.pdf / i1040sd--<year>.pdf), all fetched 2026-08-26.
* Foreign tax credit + the IRC 904(j) de-minimis election (Phase I, I4 —
  pitfall P-011): IRC 901, 903 and 904 from uscode.house.gov (title 26, prelim
  edition), read verbatim for 904(a), 904(c), 904(j)(1), 904(j)(2) and
  904(j)(3)(A)-(D); Form 1116 (2023)
  (https://www.irs.gov/pub/irs-prior/f1116--2023.pdf, sha256
  980ff23906dbdc835ada4ed833c376d41015bff021e542a5f862194156c25151) and its
  instructions (i1116--2023.pdf), whose "Election To Claim the Foreign Tax
  Credit Without Filing Form 1116" section is the source for every condition,
  the two-way carryover forfeiture and the how-to-elect sentence; the same
  instructions for tax years 2019-2025 (i1116--<year>.pdf, all HTTP 200), each
  independently confirmed to carry the identical "$300 ($600 if married filing a
  joint return)" test, the estates-and-trusts exclusion and the carryover
  forfeiture — the two-pass verification behind the year-invariant figures in
  knowledge/federal/<year>.yaml credits.foreign_tax_credit. All fetched
  2026-08-27.

Rule from docs/dev/DEV_PLAN.md section 10: if the implementation disagrees with
ANY published row below, the implementation is wrong — fix it, never the
fixture.
"""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from taxfill_core.calc import (
    HsaDeductionResult,
    additional_medicare_tax,
    capital_loss_limitation,
    child_tax_credit,
    dependent_care_credit,
    education_credits,
    eitc,
    espp_disposition,
    excess_ss,
    foreign_tax_credit_election,
    hsa_deduction,
    ira_pro_rata,
    irs_round,
    niit,
    presence_days,
    presence_days_by_year,
    ptc_annual,
    ptc_monthly,
    roth_conversion,
    se_tax,
    standard_deduction,
    state_tax,
    student_loan_interest_deduction,
    tax_from_taxable_income,
    tax_with_preferential_rates,
    taxable_social_security,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"

TAX_TABLE_URL = "https://www.irs.gov/pub/irs-prior/i1040tt--2023.pdf"


# ---------------------------------------------------------------------------
# Tax Table golden rows (published values, all four statuses)
# ---------------------------------------------------------------------------

# Rows transcribed verbatim from the official 2023 Tax Table PDF
# (https://www.irs.gov/pub/irs-prior/i1040tt--2023.pdf). Tuple layout:
#   (at_least, but_less_than, single, mfj, mfs, hoh)
# i.e. "row: at least X but less than Y" with the four published
# 'Your tax is' columns. Comments give the booklet page the row appears on.
GOLDEN_ROWS = [
    # --- page 3: the published bottom-row structure ---
    (0, 5, 0, 0, 0, 0),
    (5, 15, 1, 1, 1, 1),
    (15, 25, 2, 2, 2, 2),
    (25, 50, 4, 4, 4, 4),  # first $25-wide row; midpoint 37.50 -> 3.75 -> 4
    (50, 75, 6, 6, 6, 6),  # midpoint 62.50 -> 6.25 -> 6 (nearest, NOT ceil)
    (975, 1000, 99, 99, 99, 99),
    (2975, 3000, 299, 299, 299, 299),  # last $25-wide row
    # --- page 4: $50-wide rows start at 3,000 ---
    (3000, 3050, 303, 303, 303, 303),  # midpoint 3,025 -> 302.50 -> 303 (half rounds UP)
    (11950, 12000, 1217, 1198, 1217, 1198),
    # --- page 5: HoH crosses 10% -> 12% at 15,700 ---
    (15700, 15750, 1667, 1573, 1667, 1573),
    # --- page 3 sample table: "find the $25,300-25,350 income line ...
    #     married filing jointly ... $2,599" (the booklet's worked example) ---
    (25300, 25350, 2819, 2599, 2819, 2725),
    # --- page 10 ---
    (57000, 57050, 7853, 6403, 7853, 6529),
    (60000, 60050, 8513, 6763, 8513, 6907),  # HoH: 6,868 + 22% x 175 = 6,906.50 -> 6,907
    # --- page 14: near the $100,000 table ceiling ---
    (95000, 95050, 16213, 11521, 16213, 14607),  # MFJ: 10,294 + 22% x 5,575 = 11,520.50 -> 11,521
    (97000, 97050, 16686, 11961, 16686, 15080),
    (99950, 100000, 17394, 12610, 17394, 15788),  # the table's last row
]

STATUS_COLUMN = {
    "single": 2,
    "married_filing_jointly": 3,
    "married_filing_separately": 4,
    "head_of_household": 5,
}


def _row_id(row):
    return f"{row[0]}-{row[1]}"


@pytest.mark.parametrize("status", list(STATUS_COLUMN))
@pytest.mark.parametrize("row", GOLDEN_ROWS, ids=_row_id)
def test_golden_tax_table_rows(row, status):
    expected = row[STATUS_COLUMN[status]]
    result = tax_from_taxable_income(row[0], status, year=2023, knowledge_dir=KNOWLEDGE_DIR)
    assert result.tax == expected
    assert result.method == "tax_table"
    assert result.citation.url == TAX_TABLE_URL
    assert result.inputs["table_row"] == {"at_least": row[0], "but_less_than": row[1]}


@pytest.mark.parametrize("status", list(STATUS_COLUMN))
@pytest.mark.parametrize("row", GOLDEN_ROWS, ids=_row_id)
def test_golden_rows_hold_across_the_whole_row(row, status):
    # The published tax applies to EVERY income in [at_least, but_less_than):
    # probe just below the row's exclusive upper bound.
    expected = row[STATUS_COLUMN[status]]
    just_below_upper = Decimal(row[1]) - Decimal("0.01")
    result = tax_from_taxable_income(just_below_upper, status, year=2023, knowledge_dir=KNOWLEDGE_DIR)
    assert result.tax == expected
    assert result.inputs["table_row"] == {"at_least": row[0], "but_less_than": row[1]}


def test_booklet_worked_example_verbatim():
    # Tax Table page 3: "Their taxable income on Form 1040, line 15, is
    # $25,300. First, they find the $25,300-25,350 taxable income line ...
    # married filing jointly ... $2,599."
    result = tax_from_taxable_income(25300, "married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert result.tax == 2599
    assert result.method == "tax_table"
    assert "25,300" in result.work and "25,350" in result.work


def test_qualifying_surviving_spouse_uses_mfj_column():
    # Footnote on the published MFJ column: "* This column must also be used
    # by a qualifying surviving spouse."
    qss = tax_from_taxable_income(25300, "qualifying_surviving_spouse", knowledge_dir=KNOWLEDGE_DIR)
    assert qss.tax == 2599
    assert "married-filing-jointly column" in qss.work


def test_work_shows_bracket_math_and_rounding():
    result = tax_from_taxable_income(60000, "head_of_household", knowledge_dir=KNOWLEDGE_DIR)
    # HoH row 60,000-60,050: schedule at midpoint 60,025 =
    # 6,868 + 22% x (60,025 - 59,850) = 6,906.50 -> 6,907.
    assert result.exact_tax == Decimal("6906.50")
    assert result.tax == 6907
    assert "$60,025.00" in result.work  # the midpoint
    assert "22% x" in result.work  # the bracket rate
    assert "$6,907" in result.work  # the rounded result


def test_tax_table_scope_caveat_is_documented():
    # Regression (scope overstatement): docs used to call the Tax Table
    # "mandatory below $100,000" without qualification. The booklet's own
    # line 16 caution ("See the instructions for line 16 to see if you must
    # use the Tax Table below to figure your tax") exists because qualified
    # dividends / capital gains, Schedule D worksheet, Form 8615, and FEIE
    # situations compute line 16 from a DIFFERENT worksheet even below
    # $100,000. Both the engine docstring and the knowledge pack must carry
    # the caveat so an agent never applies tax_from_taxable_income to
    # preferential-rate income.
    doc = (tax_from_taxable_income.__doc__ or "").lower()
    assert "qualified dividends" in doc
    assert "out of scope" in doc
    assert "even below $100,000" in doc
    pack_text = (KNOWLEDGE_DIR / "federal" / "2023.yaml").read_text(encoding="utf-8").lower()
    assert "qualified dividends" in pack_text
    assert "out of scope" in pack_text


# ---------------------------------------------------------------------------
# The $100,000 boundary and the schedule (Tax Computation Worksheet) region
# ---------------------------------------------------------------------------


def test_just_below_100k_uses_tax_table():
    result = tax_from_taxable_income(Decimal("99999.99"), "single", knowledge_dir=KNOWLEDGE_DIR)
    assert result.method == "tax_table"
    assert result.tax == 17394  # published row 99,950-100,000


def test_exactly_100k_uses_schedule():
    # Tax Table page 14: "$100,000 or over — use the Tax Computation
    # Worksheet". Single at exactly 100,000:
    #   16,290 + 24% x (100,000 - 95,375) = 16,290 + 1,110 = 17,400
    # Worksheet check: 0.24 x 100,000 - 6,600.00 = 17,400.
    result = tax_from_taxable_income(100000, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert result.method == "schedule"
    assert result.tax == 17400
    assert result.citation.url == "https://www.irs.gov/pub/irs-drop/rp-22-38.pdf"


@pytest.mark.parametrize(
    ("status", "income", "expected"),
    [
        # Hand-derived from Rev. Proc. 2022-38 Section 3.01 bracket math; each
        # cross-checked against the 2023 Tax Computation Worksheet (b)x-(d) form.
        # MFJ 100,000: 10,294 + 22% x (100,000 - 89,450) = 12,615
        #   (worksheet: 0.22 x 100,000 - 9,385.00 = 12,615)
        ("married_filing_jointly", 100000, 12615),
        # HoH 100,000: 14,678 + 24% x (100,000 - 95,350) = 15,794
        #   (worksheet: 0.24 x 100,000 - 8,206.00 = 15,794)
        ("head_of_household", 100000, 15794),
        # MFS 100,000: same schedule as single below 231,250 -> 17,400
        ("married_filing_separately", 100000, 17400),
        # Single 250,000: 52,832 + 35% x (250,000 - 231,250) = 59,394.50 -> 59,395
        #   (worksheet: 0.35 x 250,000 - 28,105.50 = 59,394.50; 50 cents rounds UP)
        ("single", 250000, 59395),
        # Single 600,000: 174,238.25 + 37% x (600,000 - 578,125) = 182,332.00
        ("single", 600000, 182332),
        # MFJ 1,000,000: 186,601.50 + 37% x (1,000,000 - 693,750) = 299,914.00
        ("married_filing_jointly", 1000000, 299914),
        # Published bracket bases from Rev. Proc. 2022-38 land exactly at the
        # bracket tops ("$B plus R% of the excess over $O" with zero excess
        # evaluated from the bracket BELOW the boundary):
        # MFJ 190,750 -> $32,580 (Table 1); 364,200 -> $74,208; 462,500 -> $105,664
        ("married_filing_jointly", 190750, 32580),
        ("married_filing_jointly", 364200, 74208),
        ("married_filing_jointly", 462500, 105664),
        # MFJ 693,750 -> $186,601.50 rounds to 186,602 (50 cents UP)
        ("married_filing_jointly", 693750, 186602),
        # Single 578,125 -> $174,238.25 rounds DOWN to 174,238 (under 50 cents)
        ("single", 578125, 174238),
        # MFS 346,875 -> $93,300.75 rounds UP to 93,301
        ("married_filing_separately", 346875, 93301),
        # HoH 578,100 -> $172,623.50 rounds UP to 172,624
        ("head_of_household", 578100, 172624),
    ],
)
def test_schedule_region_hand_derived(status, income, expected):
    result = tax_from_taxable_income(income, status, knowledge_dir=KNOWLEDGE_DIR)
    assert result.method == "schedule"
    assert result.tax == expected


def test_schedule_exact_tax_keeps_cents():
    result = tax_from_taxable_income(250000, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert result.exact_tax == Decimal("59394.50")
    assert "$59,394.50" in result.work


# ---------------------------------------------------------------------------
# tax_from_taxable_income input validation
# ---------------------------------------------------------------------------


def test_zero_income_is_the_zero_row():
    result = tax_from_taxable_income(0, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert result.tax == 0
    assert result.method == "tax_table"


def test_negative_income_rejected_prescriptively():
    with pytest.raises(ValueError, match=r"cannot be negative.*pass 0"):
        tax_from_taxable_income(-1, "single", knowledge_dir=KNOWLEDGE_DIR)


def test_unknown_filing_status_lists_the_valid_ones():
    with pytest.raises(ValueError, match=r"unknown filing_status.*qualifying_surviving_spouse"):
        tax_from_taxable_income(50000, "married", knowledge_dir=KNOWLEDGE_DIR)


def test_unshipped_year_names_path_and_protocol():
    with pytest.raises(FileNotFoundError, match=r"2099\.yaml.*freshness protocol"):
        tax_from_taxable_income(50000, "single", year=2099, knowledge_dir=KNOWLEDGE_DIR)


def test_string_and_float_money_inputs_accepted():
    assert tax_from_taxable_income("25,300", "single", knowledge_dir=KNOWLEDGE_DIR).tax == 2819
    assert tax_from_taxable_income(25300.0, "single", knowledge_dir=KNOWLEDGE_DIR).tax == 2819


def test_default_knowledge_dir_resolves_source_checkout():
    assert tax_from_taxable_income(25300, "single").tax == 2819


# ---------------------------------------------------------------------------
# irs_round
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (0, 0),
        (0.49, 0),  # under 50 cents drops
        (0.50, 1),  # exactly 50 cents rounds UP
        (1.49, 1),
        (1.50, 2),
        (2.50, 3),  # NOT banker's rounding (banker's would give 2)
        (Decimal("6.25"), 6),
        (Decimal("302.50"), 303),
        ("1,234.50", 1235),
        ("$2.50", 3),
        (17400, 17400),
        (-1.49, -1),
        (-1.50, -2),  # magnitude rounds up for negatives too
    ],
)
def test_irs_round(amount, expected):
    assert irs_round(amount) == expected


def test_irs_round_rejects_nan_and_garbage():
    with pytest.raises(ValueError, match="finite"):
        irs_round(float("nan"))
    with pytest.raises(ValueError, match="not a number"):
        irs_round("twelve dollars")
    with pytest.raises(TypeError):
        irs_round(None)


# ---------------------------------------------------------------------------
# Standard deduction (Rev. Proc. 2022-38, Section 3.15)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("single", 13850),
        ("married_filing_jointly", 27700),
        ("married_filing_separately", 13850),
        ("head_of_household", 20800),
        ("qualifying_surviving_spouse", 27700),  # uses the MFJ amount
    ],
)
def test_standard_deduction_base_amounts(status, expected):
    result = standard_deduction(status, knowledge_dir=KNOWLEDGE_DIR)
    assert result.amount == expected
    assert "2022-38" in result.citation.source


@pytest.mark.parametrize(
    ("status", "age_65_plus", "blind", "expected"),
    [
        # Unmarried, not a surviving spouse: $1,850 per condition.
        ("single", 1, 0, 13850 + 1850),
        ("single", 1, 1, 13850 + 2 * 1850),
        ("head_of_household", 0, 1, 20800 + 1850),
        # Married (and surviving spouse): $1,500 per condition per person.
        ("married_filing_jointly", 2, 1, 27700 + 3 * 1500),
        ("married_filing_jointly", 2, 2, 27700 + 4 * 1500),
        ("married_filing_separately", 1, 0, 13850 + 1500),
        ("qualifying_surviving_spouse", 1, 0, 27700 + 1500),
    ],
)
def test_standard_deduction_aged_blind_additions(status, age_65_plus, blind, expected):
    result = standard_deduction(status, age_65_plus=age_65_plus, blind=blind, knowledge_dir=KNOWLEDGE_DIR)
    assert result.amount == expected
    assert result.inputs["age_65_plus"] == age_65_plus
    assert result.work  # derivation present


def test_standard_deduction_count_validation():
    with pytest.raises(ValueError, match="between 0 and 1"):
        standard_deduction("single", age_65_plus=2, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="between 0 and 2"):
        standard_deduction("married_filing_jointly", blind=3, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="between 0 and"):
        standard_deduction("single", blind=-1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(TypeError, match="must be an int"):
        standard_deduction("single", age_65_plus=True, knowledge_dir=KNOWLEDGE_DIR)


def test_standard_deduction_qss_caps_at_one_box_per_condition():
    # Regression: a qualifying surviving spouse files WITHOUT a spouse, so
    # only the taxpayer's own Age/Blindness boxes exist. The published chart
    # (2023 Form 1040 instructions, line 12, 'Standard Deduction Chart for
    # People Who Were Born Before January 2, 1959, or Were Blind', page 34)
    # tops out at 2 boxes total for QSS ($30,700); spouse boxes are reserved
    # for married filing jointly / separately (chart footnote). The engine
    # previously accepted 2 per condition (up to 4 boxes = $33,700, an
    # amount the chart does not allow).
    with pytest.raises(ValueError, match="between 0 and 1"):
        standard_deduction("qualifying_surviving_spouse", age_65_plus=2, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="between 0 and 1"):
        standard_deduction("qualifying_surviving_spouse", blind=2, knowledge_dir=KNOWLEDGE_DIR)


@pytest.mark.parametrize(
    ("status", "age_65_plus", "blind", "chart_amount"),
    [
        # Every maximum-boxes row of the published chart (2023 Form 1040
        # instructions, line 12 chart, page 34) — the chart's printed totals
        # pin both the per-condition addition and the box caps.
        ("single", 1, 1, 17550),
        ("married_filing_jointly", 2, 2, 33700),
        ("qualifying_surviving_spouse", 1, 1, 30700),
        ("married_filing_separately", 2, 2, 19850),
        ("head_of_household", 1, 1, 24500),
    ],
)
def test_standard_deduction_matches_published_chart_maximums(status, age_65_plus, blind, chart_amount):
    result = standard_deduction(status, age_65_plus=age_65_plus, blind=blind, knowledge_dir=KNOWLEDGE_DIR)
    assert result.amount == chart_amount


# ---------------------------------------------------------------------------
# SE tax (2023 Schedule SE, Part I)
# ---------------------------------------------------------------------------

SE_URL = "https://www.irs.gov/pub/irs-prior/f1040sse--2023.pdf"


def test_se_tax_typical_profit():
    # Hand-derived per the Schedule SE line sequence:
    #   4a: 50,000 x 0.9235 = 46,175.00
    #   10: 46,175.00 x 0.124 = 5,725.70
    #   11: 46,175.00 x 0.029 = 1,339.075 -> 1,339.08 (cents, half up)
    #   12: 7,064.78 -> 7,065
    #   13: half of the WHOLE-DOLLAR line 12 (7,065 x 0.50 = 3,532.50) -> 3,533 (half up),
    #       NOT half of the cents-level line 12 — a filer works the form line-by-line.
    result = se_tax(50000, knowledge_dir=KNOWLEDGE_DIR)
    assert result.net_earnings == Decimal("46175.00")
    assert result.ss_portion == Decimal("5725.70")
    assert result.medicare_portion == Decimal("1339.08")
    assert result.se_tax == 7065
    assert result.deduction_half == 3533
    assert result.citation.url == SE_URL
    assert "92.35" in result.work or "0.9235" in result.work


def test_se_tax_above_wage_base_caps_ss_not_medicare():
    # 200,000 x 0.9235 = 184,700.00 net earnings (> 160,200 wage base)
    #   10: 160,200 x 0.124 = 19,864.80 (capped)
    #   11: 184,700 x 0.029 = 5,356.30 (uncapped)
    #   12: 25,221.10 -> 25,221    13: 12,610.55 -> 12,611
    result = se_tax(200000, knowledge_dir=KNOWLEDGE_DIR)
    assert result.net_earnings == Decimal("184700.00")
    assert result.ss_portion == Decimal("19864.80")
    assert result.medicare_portion == Decimal("5356.30")
    assert result.se_tax == 25221
    assert result.deduction_half == 12611
    assert "wage base" in result.work


def test_se_tax_below_threshold_after_factor():
    # The classic gotcha: a $400 profit is BELOW the threshold because the
    # threshold applies to line 4a (400 x 0.9235 = 369.40 < 400).
    result = se_tax(400, knowledge_dir=KNOWLEDGE_DIR)
    assert result.se_tax == 0
    assert result.deduction_half == 0
    assert result.net_earnings == Decimal("369.40")
    assert "$400" in result.work


def test_se_tax_threshold_boundary():
    # 433 x 0.9235 = 399.8755 -> 399.88 < 400: no SE tax.
    assert se_tax(433, knowledge_dir=KNOWLEDGE_DIR).se_tax == 0
    # 434 x 0.9235 = 400.799 -> 400.80 >= 400: SE tax due.
    #   10: 400.80 x 0.124 = 49.6992 -> 49.70
    #   11: 400.80 x 0.029 = 11.6232 -> 11.62
    #   12: 61.32 -> 61    13: 30.66 -> 31
    result = se_tax(434, knowledge_dir=KNOWLEDGE_DIR)
    assert result.net_earnings == Decimal("400.80")
    assert result.se_tax == 61
    assert result.deduction_half == 31


def test_se_tax_zero_and_negative_profit():
    # Line 4a: a zero-or-negative line 3 carries down unchanged (no factor).
    for profit in (0, -500):
        result = se_tax(profit, knowledge_dir=KNOWLEDGE_DIR)
        assert result.se_tax == 0
        assert result.deduction_half == 0
        assert result.net_earnings == Decimal(profit)


# ---------------------------------------------------------------------------
# Presence days (I-94-style ranges)
# ---------------------------------------------------------------------------


def test_presence_inclusive_endpoints():
    # Arrival Jan 1, departure Jan 10: both partial days count -> 10 days.
    assert presence_days([(date(2023, 1, 1), date(2023, 1, 10))]) == 10


def test_presence_same_day_counts_one():
    assert presence_days([(date(2023, 6, 15), date(2023, 6, 15))]) == 1


def test_presence_overlapping_ranges_merge():
    periods = [(date(2023, 1, 1), date(2023, 1, 10)), (date(2023, 1, 5), date(2023, 1, 15))]
    assert presence_days(periods) == 15


def test_presence_duplicate_ranges_count_once():
    periods = [(date(2023, 1, 1), date(2023, 1, 10))] * 3
    assert presence_days(periods) == 10


def test_presence_adjacent_ranges():
    periods = [(date(2023, 1, 1), date(2023, 1, 5)), (date(2023, 1, 6), date(2023, 1, 10))]
    assert presence_days(periods) == 10


def test_presence_accepts_iso_strings_and_datetimes():
    assert presence_days([("2023-01-01", "2023-01-10")]) == 10
    # A timestamped arrival still counts as presence on that day.
    assert presence_days([(datetime(2023, 1, 1, 23, 50), datetime(2023, 1, 2, 0, 10))]) == 2


def test_presence_empty_input():
    assert presence_days([]) == 0
    assert presence_days_by_year([]) == {}


def test_presence_by_year_splits_at_new_year():
    periods = [(date(2022, 12, 20), date(2023, 1, 10))]
    assert presence_days_by_year(periods) == {2022: 12, 2023: 10}
    assert presence_days(periods) == 22


def test_presence_leap_year_february():
    assert presence_days([(date(2024, 2, 1), date(2024, 2, 29))]) == 29


def test_presence_by_year_sums_to_total_with_messy_overlaps():
    periods = [
        ("2021-11-01", "2022-02-15"),
        ("2022-02-10", "2022-03-01"),  # overlaps the first
        ("2022-12-31", "2024-01-01"),  # spans two new years
        ("2023-06-01", "2023-06-01"),  # inside the previous range
    ]
    by_year = presence_days_by_year(periods)
    assert set(by_year) == {2021, 2022, 2023, 2024}
    assert by_year[2021] == 61  # Nov 1 - Dec 31, 2021
    assert by_year[2023] == 365  # all of 2023
    assert by_year[2024] == 1
    assert sum(by_year.values()) == presence_days(periods)


def test_presence_start_after_end_rejected():
    with pytest.raises(ValueError, match="swap"):
        presence_days([(date(2023, 1, 10), date(2023, 1, 1))])


def test_presence_malformed_period_rejected():
    with pytest.raises(ValueError, match=r"\(start_date, end_date\) pair"):
        presence_days([date(2023, 1, 1)])  # not a pair
    with pytest.raises(ValueError, match="ISO format"):
        presence_days([("01/05/2023", "01/10/2023")])  # not ISO
    with pytest.raises(TypeError, match="datetime.date"):
        presence_days([(20230101, 20230110)])


# ---------------------------------------------------------------------------
# Additional Medicare Tax (Form 8959) — thresholds statutory since 2013:
# $250,000 MFJ / $125,000 MFS / $200,000 single, HoH, AND qualifying surviving
# spouse (Topic 560). Hand-derived per the Form 8959 line sequence.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("wages", "status", "expected"),
    [
        (300_000, "single", 900),                       # 0.9% x 100,000
        (300_000, "married_filing_jointly", 450),       # 0.9% x 50,000
        (130_000, "married_filing_separately", 45),     # 0.9% x 5,000
        (220_000, "head_of_household", 180),            # 0.9% x 20,000
        (200_000, "single", 0),                         # at the threshold -> no excess
        (50_000, "single", 0),
    ],
)
def test_additional_medicare_wages_only(wages, status, expected):
    result = additional_medicare_tax(wages, status, 2023, knowledge_dir=KNOWLEDGE_DIR)
    assert result.additional_medicare_tax == expected
    assert result.se_portion == Decimal("0.00")
    assert result.citation.url.startswith("https://www.irs.gov/")


def test_additional_medicare_qss_uses_the_200k_bucket_not_mfj():
    # Form 8959 groups qualifying surviving spouse with single/HoH at $200,000 —
    # NOT with MFJ at $250,000 (that grouping belongs to Form 8960). An MFJ alias
    # here would understate the tax by 0.9% x 50,000 = $450.
    qss = additional_medicare_tax(260_000, "qualifying_surviving_spouse", 2023, knowledge_dir=KNOWLEDGE_DIR)
    assert qss.threshold == 200_000
    assert qss.additional_medicare_tax == 540      # 0.9% x 60,000
    mfj = additional_medicare_tax(260_000, "married_filing_jointly", 2023, knowledge_dir=KNOWLEDGE_DIR)
    assert mfj.additional_medicare_tax == 90       # 0.9% x 10,000 — must differ


def test_additional_medicare_se_component_uses_wage_reduced_threshold():
    # Form 8959 Part II: wages 150,000 leave a reduced threshold of 50,000; SE net
    # earnings = 100,000 x 0.9235 = 92,350; excess 42,350 x 0.9% = 381.15 -> 381 (each line whole dollars).
    result = additional_medicare_tax(150_000, "single", 2023, se_net_profit=100_000, knowledge_dir=KNOWLEDGE_DIR)
    assert result.wage_portion == Decimal("0.00")
    assert result.se_portion == Decimal("381")
    assert result.additional_medicare_tax == 381


def test_additional_medicare_wages_and_se_both_bite():
    # Wages 250,000 single: Part I = 0.9% x 50,000 = 450.00. Reduced threshold 0;
    # SE net earnings = 50,000 x 0.9235 = 46,175; Part II = 0.9% x 46,175 = 415.575
    # -> line 13 = 416 (each Form 8959 line in whole dollars); total 450 + 416 = 866.
    result = additional_medicare_tax(250_000, "single", 2023, se_net_profit=50_000, knowledge_dir=KNOWLEDGE_DIR)
    assert result.wage_portion == Decimal("450.00")
    assert result.se_portion == Decimal("416")
    assert result.additional_medicare_tax == 866


def test_additional_medicare_se_below_schedule_se_minimum_has_no_se_component():
    # Net earnings 400 x 0.9235 = 369.40 < $400 -> no Schedule SE, no Part II.
    result = additional_medicare_tax(210_000, "single", 2023, se_net_profit=400, knowledge_dir=KNOWLEDGE_DIR)
    assert result.se_portion == Decimal("0.00")
    assert result.additional_medicare_tax == 90    # wages-only: 0.9% x 10,000


def test_additional_medicare_negative_wages_rejected():
    with pytest.raises(ValueError, match="medicare_wages"):
        additional_medicare_tax(-1, "single", 2023, knowledge_dir=KNOWLEDGE_DIR)


def test_additional_medicare_unknown_status_prescriptive():
    with pytest.raises(ValueError, match="unknown filing_status"):
        additional_medicare_tax(300_000, "widowed", 2023, knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Net Investment Income Tax (Form 8960) — 3.8% of the LESSER of net investment
# income or the MAGI excess. MAGI thresholds statutory: $250,000 MFJ AND QSS /
# $125,000 MFS / $200,000 single, HoH (Topic 559).
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nii", "magi", "status", "expected"),
    [
        (50_000, 250_000, "single", 1_900),            # excess 50,000; base = min = 50,000
        (30_000, 260_000, "married_filing_jointly", 380),  # excess 10,000 binds
        (20_000, 130_000, "married_filing_separately", 190),  # excess 5,000 binds
        (10_000, 190_000, "single", 0),                # below the MAGI threshold
        (0, 400_000, "single", 0),                     # no investment income
    ],
)
def test_niit_lesser_of_rule(nii, magi, status, expected):
    result = niit(nii, magi, status, 2023, knowledge_dir=KNOWLEDGE_DIR)
    assert result.niit == expected
    assert result.citation.url.startswith("https://www.irs.gov/")


def test_niit_qss_uses_the_mfj_250k_bucket():
    # Form 8960 groups qualifying surviving spouse WITH MFJ at $250,000 — the
    # opposite bucketing from Form 8959. A single/$200,000 alias here would
    # overstate NIIT by 3.8% x 50,000 = $1,900.
    qss = niit(30_000, 260_000, "qualifying_surviving_spouse", 2023, knowledge_dir=KNOWLEDGE_DIR)
    assert qss.threshold == 250_000
    assert qss.niit == 380
    single = niit(30_000, 260_000, "single", 2023, knowledge_dir=KNOWLEDGE_DIR)
    assert single.niit == 1_140                        # excess 60,000 > NII -> base 30,000


def test_niit_investment_loss_is_floored_at_zero():
    assert niit(-5_000, 300_000, "single", 2023, knowledge_dir=KNOWLEDGE_DIR).niit == 0


@pytest.mark.parametrize("year", [2019, 2020, 2021, 2022, 2023, 2024])
def test_surtax_blocks_ship_for_every_supported_year(year):
    # The thresholds are statutory (not indexed) — identical for every year we ship.
    am = additional_medicare_tax(250_000, "single", year, knowledge_dir=KNOWLEDGE_DIR)
    assert am.additional_medicare_tax == 450
    ni = niit(10_000, 210_000, "single", year, knowledge_dir=KNOWLEDGE_DIR)
    assert ni.niit == 380


@pytest.mark.parametrize("year", [2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026])
def test_the_qss_surtax_asymmetry_holds_for_every_shipped_year(year):
    """The check that would have caught a live defect (found 2026-08-26).

    Forms 8959 and 8960 bucket a qualifying surviving spouse DIFFERENTLY — 8959
    with single/HoH at $200,000, 8960 with MFJ at $250,000 — which is the entire
    reason the schema makes all five statuses explicit instead of aliasing QSS to
    the MFJ column. knowledge/federal/2026.yaml carried niit QSS = $200,000, the
    only shipped year that did, evidently copied from the
    additional_medicare_tax block sitting immediately above it. The pre-existing
    QSS test ran on 2023 only and the year sweep above never touched QSS, so
    nothing saw it: a 2026 QSS filer's NIIT was overstated by up to
    3.8% x $50,000 = $1,900.

    Two independent primary sources fix the value: IRC 1411(b)(1) ("in the case
    of a taxpayer making a joint return under section 6013 or a surviving spouse
    (as defined in section 2(a)), $250,000") and the Instructions for Form 8960
    (2025), whose Line 14 threshold table prints "Qualifying surviving spouse
    $250,000". Both directions are pinned below, so neither block can drift into
    the other's bucket again.
    """
    ni = niit(60_000, 260_000, "qualifying_surviving_spouse", year, knowledge_dir=KNOWLEDGE_DIR)
    assert ni.threshold == 250_000, f"federal {year} niit QSS threshold drifted"
    assert ni.niit == 380                                   # 3.8% x (260,000 - 250,000)
    am = additional_medicare_tax(260_000, "qualifying_surviving_spouse", year, knowledge_dir=KNOWLEDGE_DIR)
    assert am.threshold == 200_000, f"federal {year} Form 8959 QSS threshold drifted"
    assert am.additional_medicare_tax == 540                # 0.9% x (260,000 - 200,000)


# ---------------------------------------------------------------------------
# Schedule SE lines 8a-9 — W-2 social security wages consume the wage base first
# ---------------------------------------------------------------------------


def test_se_tax_w2_wages_reduce_the_ss_base():
    # 2023 base $160,200. Wages $140,000 leave $20,200 of base; SE net earnings
    # 40,000 x 0.9235 = 36,940. Line 10 = 12.4% x 20,200 = 2,504.80;
    # line 11 = 2.9% x 36,940 = 1,071.26; line 12 = 3,576.06 -> 3,576;
    # line 13 = 50% x 3,576 = 1,788.
    r = se_tax(40_000, 2023, knowledge_dir=KNOWLEDGE_DIR, w2_ss_wages=140_000)
    assert r.ss_portion == Decimal("2504.80")
    assert r.medicare_portion == Decimal("1071.26")
    assert r.se_tax == 3576
    assert r.deduction_half == 1788
    assert "8a-9" in r.work


def test_se_tax_wages_at_or_over_the_base_zero_the_ss_portion_not_medicare():
    # Wages already at the 2023 base: NO social security portion on the side gig;
    # Medicare (uncapped) still applies. 30,000 x 0.9235 = 27,705;
    # line 11 = 2.9% x 27,705 = 803.445 -> 803.45 -> line 12 rounds to 803.
    r = se_tax(30_000, 2023, knowledge_dir=KNOWLEDGE_DIR, w2_ss_wages=160_200)
    assert r.ss_portion == Decimal("0.00")
    assert r.medicare_portion == Decimal("803.45")
    assert r.se_tax == 803


def test_se_tax_without_wages_unchanged():
    # Golden regression: the no-wages path must be identical to the pre-8a behavior.
    assert se_tax(50_000, knowledge_dir=KNOWLEDGE_DIR).se_tax == 7065
    assert se_tax(50_000, knowledge_dir=KNOWLEDGE_DIR, w2_ss_wages=0).se_tax == 7065


def test_se_tax_negative_w2_wages_rejected():
    with pytest.raises(ValueError, match="w2_ss_wages"):
        se_tax(50_000, knowledge_dir=KNOWLEDGE_DIR, w2_ss_wages=-1)


# ---------------------------------------------------------------------------
# Qualified Dividends and Capital Gain Tax Worksheet (Phase F) — hand-derived
# per the 2023 worksheet lines 1-25 and Rev. Proc. 2022-38 section 3.03
# breakpoints (single: 0% up to 44,625; 15% up to 492,300; 20% above).
# ---------------------------------------------------------------------------


def test_qdcgt_ordinary_income_fills_the_zero_band_first():
    # Single 2023, taxable 60,000 with 10,000 QD -> ordinary part 50,000.
    # The worksheet stacks ordinary income BELOW preferential income:
    #   line 7 = min(60,000, 44,625) = 44,625; line 8 = min(50,000, 44,625) = 44,625
    #   line 9 (0%) = 44,625 - 44,625 = 0  (the 0% band is fully consumed by ordinary income)
    #   line 17 (15%) = 10,000 -> line 18 = 1,500
    #   line 22 = tax(50,000) = table row 50,000-50,050, midpoint 50,025:
    #             5,147 + 22% x 5,300 = 6,313
    #   line 23 = 1,500 + 6,313 = 7,813; line 24 = tax(60,000) = 8,513 (published row)
    #   line 25 = min = 7,813
    r = tax_with_preferential_rates(60_000, 10_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.amount_at_0pct == Decimal("0.00")
    assert r.amount_at_15pct == Decimal("10000.00")
    assert r.amount_at_20pct == Decimal("0.00")
    assert r.tax_on_ordinary_part == 6313
    assert r.all_ordinary_tax == 8513
    assert r.tax == 7813
    assert r.citation.url == "https://www.irs.gov/pub/irs-drop/rp-22-38.pdf"


def test_qdcgt_zero_band_absorbs_all_preferential_income():
    # Single 2023, taxable 40,000 with 10,000 QD -> ordinary part 30,000.
    # Zero-band room above the ordinary part: min(40,000, 44,625) - 30,000 = 10,000 >= QD,
    # so ALL the preferential income is taxed at 0% and the total equals tax(30,000):
    #   tax(30,000) = row 30,000-30,050, midpoint 30,025: 1,100 + 12% x 19,025 = 3,383.
    r = tax_with_preferential_rates(40_000, 10_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.amount_at_0pct == Decimal("10000.00")
    assert r.amount_at_15pct == Decimal("0.00")
    assert r.tax == 3383
    assert r.tax == tax_from_taxable_income(30_000, "single", knowledge_dir=KNOWLEDGE_DIR).tax


def test_qdcgt_short_term_loss_offsets_long_term_gain():
    # Net capital gain = max(0, LT 10,000 + min(ST -4,000, 0)) = 6,000; + QD 2,000 = 8,000
    # preferential. Taxable 50,000 -> ordinary part 42,000.
    #   line 9 (0%) = 44,625 - 42,000 = 2,625
    #   line 17 (15%) = min(8,000 - 2,625, 50,000 - (42,000 + 2,625)) = 5,375 -> 806.25 -> 806
    #   line 22 = tax(42,000) = midpoint 42,025: 1,100 + 12% x 31,025 = 4,823
    #   line 23 = 806 + 4,823 = 5,629 < line 24 = tax(50,000) = 6,313
    r = tax_with_preferential_rates(50_000, 2_000, 10_000, -4_000, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.preferential_income == Decimal("8000.00")
    assert r.amount_at_0pct == Decimal("2625.00")
    assert r.amount_at_15pct == Decimal("5375.00")
    assert r.tax == 5629


def test_qdcgt_long_term_loss_leaves_qd_only():
    # A net LT LOSS offsets nothing preferential (Schedule D line 16 smaller-of, floor 0):
    # preferential = QD only, even with an ST gain (ST gain is ordinary income).
    r = tax_with_preferential_rates(50_000, 5_000, -5_000, 3_000, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.preferential_income == Decimal("5000.00")
    assert r.ordinary_part == Decimal("45000.00")


def test_qdcgt_20_percent_band():
    # Single 2023, taxable 600,000 with 200,000 QD -> ordinary part 400,000.
    #   0% band fully consumed (400,000 > 44,625) -> line 9 = 0
    #   15% band: line 14 = min(600,000, 492,300); line 16 = 492,300 - 400,000 = 92,300
    #     -> line 18 = 13,845
    #   20%: 200,000 - 92,300 = 107,700 -> line 21 = 21,540
    #   line 22 = tax(400,000) = 52,832 + 35% x 168,750 = 111,894.50 -> 111,895
    #   line 23 = 13,845 + 21,540 + 111,895 = 147,280 < line 24 = tax(600,000) = 182,332
    r = tax_with_preferential_rates(600_000, 200_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.amount_at_0pct == Decimal("0.00")
    assert r.amount_at_15pct == Decimal("92300.00")
    assert r.amount_at_20pct == Decimal("107700.00")
    assert r.tax_on_ordinary_part == 111895
    assert r.all_ordinary_tax == 182332
    assert r.tax == 147280


def test_qdcgt_clamps_preferential_to_taxable_income():
    # QD can exceed taxable income (deductions); line 10 clamps: preferential = 30,000,
    # ordinary part 0, all of it inside the 44,625 zero band -> tax 0.
    r = tax_with_preferential_rates(30_000, 50_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.preferential_income == Decimal("30000.00")
    assert r.ordinary_part == Decimal("0.00")
    assert r.tax == 0


@pytest.mark.parametrize(
    ("taxable", "qd", "lt", "st"),
    [
        (60_000, 10_000, 0, 0),
        (40_000, 10_000, 0, 0),
        (50_000, 2_000, 10_000, -4_000),
        (50_000, 5_000, -5_000, 3_000),   # LT loss + ST gain -> QD only
        (50_000, 0, -3_000, 8_000),       # LT loss + ST gain, no QD -> nothing preferential
        (100_000, 0, 20_000, 0),
        (600_000, 200_000, 0, 0),
        (25_000, 25_000, 0, 0),
        (0, 0, 0, 0),
    ],
)
def test_qdcgt_never_exceeds_the_all_ordinary_tax(taxable, qd, lt, st):
    # Worksheet line 25 is the SMALLER of the worksheet tax and the ordinary tax,
    # so the result can never exceed tax_from_taxable_income on the same income.
    r = tax_with_preferential_rates(taxable, qd, lt, st, "single", knowledge_dir=KNOWLEDGE_DIR)
    ordinary = tax_from_taxable_income(taxable, "single", knowledge_dir=KNOWLEDGE_DIR).tax
    assert r.all_ordinary_tax == ordinary
    assert r.tax <= ordinary


def test_qdcgt_qss_uses_the_explicit_qss_breakpoints():
    # capital_gains_brackets carries qualifying_surviving_spouse EXPLICITLY (grouped
    # with MFJ in every Rev. Proc. section 3.03): zero-band up to 89,250 for 2023.
    qss = tax_with_preferential_rates(
        80_000, 20_000, filing_status="qualifying_surviving_spouse", knowledge_dir=KNOWLEDGE_DIR
    )
    # ordinary part 60,000; zero-band room = min(80,000, 89,250) - 60,000 = 20,000 >= QD
    assert qss.amount_at_0pct == Decimal("20000.00")
    assert qss.tax == tax_from_taxable_income(60_000, "qualifying_surviving_spouse", knowledge_dir=KNOWLEDGE_DIR).tax


def test_qdcgt_rejects_negative_qd_and_negative_taxable_income():
    with pytest.raises(ValueError, match="qualified_dividends"):
        tax_with_preferential_rates(50_000, -1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="taxable_income"):
        tax_with_preferential_rates(-1, 0, knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Taxable Social Security benefits (Phase F) — hand-derived per the 2023
# Social Security Benefits Worksheet (statutory IRC 86(c) thresholds).
# ---------------------------------------------------------------------------


def test_taxable_ss_classic_50_85_mix():
    # Single, benefits 20,000, other income 30,000:
    #   line 2 = 10,000; provisional (line 7) = 40,000; base 25,000 -> line 9 = 15,000
    #   line 10 gap = 9,000 -> line 11 = 6,000; line 12 = 9,000; line 13 = 4,500
    #   line 14 = min(10,000, 4,500) = 4,500; line 15 = 85% x 6,000 = 5,100
    #   line 16 = 9,600 < line 17 = 17,000 -> taxable 9,600
    r = taxable_social_security(20_000, 30_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.provisional_income == Decimal("40000.00")
    assert r.base_amount == 25_000
    assert r.adjusted_base_amount == 34_000
    assert r.taxable_benefits == 9_600


def test_taxable_ss_below_the_base_amount_is_zero():
    # Single, benefits 10,000, other 10,000: provisional 15,000 < 25,000 -> nothing taxable.
    r = taxable_social_security(10_000, 10_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.taxable_benefits == 0
    assert "NO benefits are taxable" in r.work


def test_taxable_ss_85_percent_cap_binds_at_high_income():
    # Single, benefits 20,000, other 100,000: provisional 110,000; line 16 = 4,500 + 85% x 76,000
    # = 69,100, capped at line 17 = 85% x 20,000 = 17,000.
    r = taxable_social_security(20_000, 100_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.taxable_benefits == 17_000


def test_taxable_ss_mfj_mid_tier_50_percent_band():
    # MFJ, benefits 12,000, other 30,000: line 2 = 6,000; provisional 36,000; base 32,000
    #   line 9 = 4,000 (within the 12,000 gap) -> line 11 = 0; line 13 = 2,000
    #   line 14 = min(6,000, 2,000) = 2,000; line 16 = 2,000 < line 17 = 10,200 -> 2,000
    r = taxable_social_security(12_000, 30_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert r.base_amount == 32_000
    assert r.taxable_benefits == 2_000


def test_taxable_ss_tax_exempt_interest_counts_in_provisional_income():
    # Same MFJ case but 4,000 tax-exempt interest pushes provisional to 40,000:
    #   line 9 = 8,000 -> line 13 = 4,000; line 14 = min(6,000, 4,000) = 4,000 -> taxable 4,000
    r = taxable_social_security(
        12_000, 30_000, tax_exempt_interest=4_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR
    )
    assert r.provisional_income == Decimal("40000.00")
    assert r.taxable_benefits == 4_000


def test_taxable_ss_mfs_lived_with_spouse_85_percent_path():
    # MFS who lived WITH the spouse: both thresholds $0; taxable =
    # min(85% x provisional, 85% x benefits). Benefits 10,000, other 20,000:
    # provisional 25,000 -> min(21,250, 8,500) = 8,500 (benefits cap binds).
    r = taxable_social_security(
        10_000, 20_000, filing_status="married_filing_separately",
        mfs_lived_with_spouse=True, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.base_amount == 0 and r.adjusted_base_amount == 0
    assert r.taxable_benefits == 8_500
    # Benefits 20,000, other 2,000: provisional 12,000 -> min(10,200, 17,000) = 10,200
    # (the provisional-income side binds).
    r2 = taxable_social_security(
        20_000, 2_000, filing_status="married_filing_separately",
        mfs_lived_with_spouse=True, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r2.taxable_benefits == 10_200


def test_taxable_ss_mfs_lived_apart_all_year_uses_single_thresholds():
    r = taxable_social_security(
        20_000, 30_000, filing_status="married_filing_separately",
        mfs_lived_with_spouse=False, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.base_amount == 25_000
    assert r.taxable_benefits == 9_600  # identical to the single case
    assert "lived apart" in r.work


def test_taxable_ss_mfs_flag_rejected_for_other_statuses():
    with pytest.raises(ValueError, match="mfs_lived_with_spouse"):
        taxable_social_security(10_000, 10_000, filing_status="single",
                                mfs_lived_with_spouse=True, knowledge_dir=KNOWLEDGE_DIR)


def test_taxable_ss_unknown_status_prescriptive():
    with pytest.raises(ValueError, match="unknown filing_status"):
        taxable_social_security(10_000, 10_000, filing_status="widowed", knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Excess social security withholding credit (Phase F) — 2023 per-person max
# 9,932.40 (6.2% x 160,200), multiple employers only.
# ---------------------------------------------------------------------------


def test_excess_ss_two_employers():
    # 6,000 + 6,000 = 12,000 counted vs the 9,932.40 max -> 2,067.60 -> 2,068.
    r = excess_ss([6_000, 6_000], knowledge_dir=KNOWLEDGE_DIR)
    assert r.max_withholding == Decimal("9932.40")
    assert r.counted_total == Decimal("12000.00")
    assert r.credit == 2068


def test_excess_ss_single_employer_gets_no_credit_even_when_over_withheld():
    # A single employer's over-withholding is recovered FROM THE EMPLOYER, never on the return.
    r = excess_ss([12_000], knowledge_dir=KNOWLEDGE_DIR)
    assert r.credit == 0
    assert "employer" in r.work and "Form 843" in r.work
    # A single employer under the max: still no credit, different explanation.
    r2 = excess_ss([5_000], knowledge_dir=KNOWLEDGE_DIR)
    assert r2.credit == 0
    assert "MULTIPLE employers" in r2.work


def test_excess_ss_entry_over_the_max_is_clipped_and_flagged():
    # Employer #1 withheld 10,000 > 9,932.40: only the max counts toward the credit
    # (the rest is an employer error); credit = 9,932.40 + 5,000 - 9,932.40 = 5,000.
    r = excess_ss([10_000, 5_000], knowledge_dir=KNOWLEDGE_DIR)
    assert r.counted_total == Decimal("14932.40")
    assert r.credit == 5000
    assert "employer error" in r.work and "#1" in r.work


def test_excess_ss_input_validation():
    with pytest.raises(TypeError, match="list"):
        excess_ss(6_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match=r"withheld_by_employer\[1\]"):
        excess_ss([6_000, -1], knowledge_dir=KNOWLEDGE_DIR)
    assert excess_ss([], knowledge_dir=KNOWLEDGE_DIR).credit == 0


# ---------------------------------------------------------------------------
# Student loan interest deduction (Phase F) — 2023: cap 2,500; single phase-out
# 75,000-90,000 (Rev. Proc. 2022-38 section 3.30); MFS barred by rule.
# ---------------------------------------------------------------------------


def test_sli_below_phaseout_full_capped_deduction():
    r = student_loan_interest_deduction(3_000, 70_000, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.tentative == Decimal("2500.00")
    assert r.reduction == Decimal("0.00")
    assert r.deduction == 2500


def test_sli_midpoint_of_the_phaseout_halves():
    # MAGI 82,500 is the exact midpoint of 75,000-90,000: reduction = 2,500 x 7,500/15,000 = 1,250.
    r = student_loan_interest_deduction(3_000, 82_500, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.reduction == Decimal("1250.00")
    assert r.deduction == 1250


def test_sli_phaseout_applies_to_the_tentative_not_the_flat_cap():
    # Pub 970's own example shape: interest 1,000 (< cap) at the midpoint -> reduction 500.
    r = student_loan_interest_deduction(1_000, 82_500, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.tentative == Decimal("1000.00")
    assert r.deduction == 500


def test_sli_fully_phased_out_at_the_end():
    assert student_loan_interest_deduction(3_000, 90_000, "single", knowledge_dir=KNOWLEDGE_DIR).deduction == 0
    assert student_loan_interest_deduction(3_000, 200_000, "single", knowledge_dir=KNOWLEDGE_DIR).deduction == 0


def test_sli_mfs_is_zero_by_rule_not_an_error():
    r = student_loan_interest_deduction(3_000, 50_000, "married_filing_separately", knowledge_dir=KNOWLEDGE_DIR)
    assert r.deduction == 0
    assert "221(e)(2)" in r.work and "rule" in r.work


def test_sli_qss_uses_the_lower_range_and_unknown_status_rejected():
    # QSS phases out on the single/HoH range (75,000-90,000), NOT the MFJ range.
    r = student_loan_interest_deduction(3_000, 82_500, "qualifying_surviving_spouse", knowledge_dir=KNOWLEDGE_DIR)
    assert r.deduction == 1250
    with pytest.raises(ValueError, match="unknown filing_status"):
        student_loan_interest_deduction(3_000, 50_000, "married", knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Education credits (Phase F) — Form 8863: AOTC 100% of first 2,000 + 25% of
# next 2,000 per student (40% refundable); LLC 20% of up to 10,000 per return;
# 2023 phase-out 80,000-90,000 (160,000-180,000 MFJ); MFS barred.
# ---------------------------------------------------------------------------


def test_education_aotc_per_student_math():
    # Student 1 (4,000): 2,000 + 25% x 2,000 = 2,500; student 2 (1,000): 100% x 1,000 = 1,000.
    r = education_credits([4_000, 1_000], magi=50_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.aotc_total == 3500
    assert r.aotc_refundable == 1400  # 40% of the post-phase-out AOTC
    assert r.llc_amount == 0
    assert r.total_credit == 3500
    assert "student 1" in r.work and "student 2" in r.work


def test_education_aotc_expenses_above_4000_still_cap_at_2500():
    r = education_credits([10_000], magi=50_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.aotc_total == 2500


def test_education_llc_is_20_percent_per_return():
    r = education_credits([], llc_expenses=8_000, magi=50_000, filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.llc_amount == 1600
    assert r.aotc_total == 0 and r.aotc_refundable == 0
    assert r.total_credit == 1600
    # Per-return cap: 25,000 of expenses still yields 20% x 10,000 = 2,000.
    assert education_credits([], llc_expenses=25_000, magi=50_000, filing_status="single",
                             knowledge_dir=KNOWLEDGE_DIR).llc_amount == 2000


def test_education_phaseout_midpoint_halves_both_credits():
    # Single MAGI 85,000 = midpoint of 80,000-90,000 for BOTH credits in 2023:
    # AOTC 2,500 -> 1,250 (refundable 500); LLC 1,600 -> 800.
    r = education_credits([4_000], llc_expenses=8_000, magi=85_000, filing_status="single",
                          knowledge_dir=KNOWLEDGE_DIR)
    assert r.aotc_total == 1250
    assert r.aotc_refundable == 500
    assert r.llc_amount == 800
    assert r.total_credit == 2050


def test_education_fully_phased_out_and_mfj_range():
    assert education_credits([4_000], magi=90_000, filing_status="single",
                             knowledge_dir=KNOWLEDGE_DIR).total_credit == 0
    # MFJ uses 160,000-180,000: MAGI 90,000 is NOT phased out on a joint return.
    r = education_credits([4_000], magi=90_000, filing_status="married_filing_jointly",
                          knowledge_dir=KNOWLEDGE_DIR)
    assert r.aotc_total == 2500


def test_education_mfs_gets_neither_credit_by_rule():
    r = education_credits([4_000], llc_expenses=8_000, magi=50_000,
                          filing_status="married_filing_separately", knowledge_dir=KNOWLEDGE_DIR)
    assert r.total_credit == 0 and r.aotc_total == 0 and r.aotc_refundable == 0 and r.llc_amount == 0
    assert "NEITHER" in r.work and "rule" in r.work


def test_education_input_validation():
    with pytest.raises(TypeError, match="list"):
        education_credits(4_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match=r"aotc_expenses_per_student\[0\]"):
        education_credits([-1], knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        education_credits([4_000], filing_status="widowed", knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Premium Tax Credit, annual method (Phase F) — Form 8962 for 2023: FPL from
# the 2022 guidelines (13,590 for a household of 1, contiguous states), the
# ARPA/IRA applicable-figure table, Table 5 repayment limitation.
# ---------------------------------------------------------------------------


def test_ptc_200_percent_fpl_golden():
    # Income 27,180 = exactly 2 x 13,590 -> line 5 = 200 -> figure 0.0200
    #   contribution = 27,180 x 0.02 = 543.60 -> 544
    #   PTC = min(premiums 7,000, SLCSP 6,000 - 544 = 5,456) = 5,456; no APTC -> net PTC 5,456.
    r = ptc_annual(27_180, 1, 7_000, 6_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_amount == 13_590
    assert r.fpl_pct == 200
    assert r.applicable_figure == Decimal("0.0200")
    assert r.contribution == 544
    assert r.ptc == 5456
    assert r.net_ptc == 5456
    assert r.repayment == 0


def test_ptc_applicable_figure_interpolation_checkpoints():
    # IRS Table 2 checkpoints the interpolation must reproduce exactly (round HALF UP
    # to 4 decimals on the INTEGER percentage): 349 -> 0.0723, 399 -> 0.0848.
    r349 = ptc_annual(47_500, 1, 6_000, 6_000, knowledge_dir=KNOWLEDGE_DIR)  # 47,500/13,590 = 349.52 -> 349
    assert r349.fpl_pct == 349
    assert r349.applicable_figure == Decimal("0.0723")
    r399 = ptc_annual(54_300, 1, 6_000, 6_000, knowledge_dir=KNOWLEDGE_DIR)  # 54,300/13,590 = 399.55 -> 399
    assert r399.fpl_pct == 399
    assert r399.applicable_figure == Decimal("0.0848")


def test_ptc_line5_truncates_never_rounds():
    # 54,359/13,590 x 100 = 399.99...: Worksheet 2 says drop the decimals -> 399, not 400.
    r = ptc_annual(54_359, 1, 6_000, 6_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 399
    assert r.applicable_figure == Decimal("0.0848")
    # Exactly 400% stays 400 (the literal 401 entry is only for OVER 400%).
    assert ptc_annual(54_360, 1, 6_000, 6_000, knowledge_dir=KNOWLEDGE_DIR).fpl_pct == 400


def test_ptc_repayment_capped_below_200_percent_single():
    # Income 20,000 (147% FPL): figure 0.0000, contribution 0, PTC = min(2,000, 3,000) = 2,000.
    # APTC 5,000 -> excess 3,000, Table 5 single cap below 200% = 350 -> repayment 350.
    r = ptc_annual(20_000, 1, 2_000, 3_000, annual_aptc=5_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 147
    assert r.applicable_figure == Decimal("0.0000")
    assert r.ptc == 2000
    assert r.net_ptc == 0
    assert r.repayment == 350


def test_ptc_repayment_cap_other_statuses_column():
    # MFJ (any non-single status) uses the higher Table 5 column: 700 below 200% FPL.
    r = ptc_annual(25_000, 2, 2_000, 3_000, annual_aptc=5_000,
                   filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 136
    assert r.repayment == 700


def test_ptc_over_400_percent_enters_401_and_repays_in_full():
    # 60,000/13,590 = 441% -> line 5 is literally 401; figure 0.0850 (NO eligibility cliff);
    # contribution = 60,000 x 0.085 = 5,100 > SLCSP 4,000 -> PTC 0; but the repayment
    # LIMITATION vanishes at 400%+ -> the full 3,000 APTC is repaid.
    r = ptc_annual(60_000, 1, 7_000, 4_000, annual_aptc=3_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 401
    assert r.applicable_figure == Decimal("0.0850")
    assert r.contribution == 5100
    assert r.ptc == 0
    assert r.repayment == 3000


def test_ptc_mfs_denied_by_rule_full_aptc_excess_capped():
    # IRC 36B(c)(1)(C): a married-filing-separately filer without relief is NOT an
    # applicable taxpayer. Income 20,000 (147% FPL) would compute PTC 5,000; instead
    # line 24 = 0, net PTC = 0, and the FULL 4,000 APTC is excess — capped by the
    # Table 5 'other' column below 200% FPL = 700.
    r = ptc_annual(20_000, 1, 6_000, 5_000, annual_aptc=4_000,
                   filing_status="married_filing_separately", knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 147
    assert r.ptc == 0
    assert r.net_ptc == 0
    assert r.repayment == 700
    # The work trail explains the rule AND the relief exception.
    assert "36B(c)(1)(C)" in r.work
    assert "relief" in r.work
    assert r.inputs["mfs_relief_exception"] is False


def test_ptc_mfs_relief_exception_restores_the_computation():
    # The domestic-abuse/spousal-abandonment relief (Form 8962 'relief' checkbox):
    # figure 0.0000 -> contribution 0 -> PTC = min(6,000, 5,000) = 5,000; APTC 4,000
    # -> net PTC 1,000 — exactly the pre-gate computation, with the relief noted.
    r = ptc_annual(20_000, 1, 6_000, 5_000, annual_aptc=4_000,
                   filing_status="married_filing_separately", mfs_relief_exception=True,
                   knowledge_dir=KNOWLEDGE_DIR)
    assert r.ptc == 5_000
    assert r.net_ptc == 1_000
    assert r.repayment == 0
    assert "relief" in r.work
    assert r.inputs["mfs_relief_exception"] is True


def test_ptc_mfs_denied_repayment_uncapped_at_400_percent():
    # The MFS denial is still subject to Table 5, which VANISHES at 400%+ FPL:
    # the whole APTC is repaid (mirrors the over-400 rule for other statuses).
    r = ptc_annual(60_000, 1, 7_000, 4_000, annual_aptc=3_000,
                   filing_status="married_filing_separately", knowledge_dir=KNOWLEDGE_DIR)
    assert r.ptc == 0
    assert r.repayment == 3_000


def test_ptc_mfs_relief_flag_rejected_for_other_statuses():
    # Mirrors taxable_social_security's mfs_lived_with_spouse contract.
    with pytest.raises(ValueError, match="mfs_relief_exception"):
        ptc_annual(20_000, 1, 6_000, 5_000, filing_status="single",
                   mfs_relief_exception=True, knowledge_dir=KNOWLEDGE_DIR)


def test_ptc_below_100_fpl_without_aptc_is_zero():
    # 13,000 / 13,590 = 95% FPL with NO APTC: the estimated-income safe harbor cannot
    # apply (it requires APTC paid), so the filer is not an applicable taxpayer
    # (IRC 36B(c)(1)(A)) and line 24 is $0 — not the 5,000 the table would give.
    r = ptc_annual(13_000, 1, 6_000, 5_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 95
    assert r.ptc == 0
    assert r.net_ptc == 0
    assert r.repayment == 0
    assert "below 100%" in r.work
    assert "safe harbor" in r.work


def test_ptc_below_100_fpl_with_aptc_computes_with_caveat():
    # APTC was paid, so the estimated-income safe harbor can apply: keep the
    # computation (figure 0.0000 -> PTC = min(6,000, 5,000) = 5,000; net 2,000)
    # but spell out the eligibility caveat in the work trail.
    r = ptc_annual(13_000, 1, 6_000, 5_000, annual_aptc=3_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 95
    assert r.ptc == 5_000
    assert r.net_ptc == 2_000
    assert "CAVEAT" in r.work
    assert "safe harbor" in r.work


def test_ptc_alaska_table_and_large_household():
    # Alaska household of 1: FPL 16,990; income 33,980 = 200% -> contribution 680 (679.60 up).
    ak = ptc_annual(33_980, 1, 7_000, 6_000, state="alaska", knowledge_dir=KNOWLEDGE_DIR)
    assert ak.fpl_amount == 16_990
    assert ak.contribution == 680
    # Household of 10 (contiguous): 46,630 + 2 x 4,720 = 56,070.
    big = ptc_annual(56_070, 10, 7_000, 6_000, knowledge_dir=KNOWLEDGE_DIR)
    assert big.fpl_amount == 56_070
    assert big.fpl_pct == 100


def test_ptc_input_validation():
    with pytest.raises(ValueError, match="state"):
        ptc_annual(27_180, 1, 7_000, 6_000, state="guam", knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="household_size"):
        ptc_annual(27_180, 0, 7_000, 6_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        ptc_annual(27_180, 1, 7_000, 6_000, filing_status="widowed", knowledge_dir=KNOWLEDGE_DIR)


def test_ptc_unshipped_year_error_is_prescriptive():
    with pytest.raises(ValueError, match=r"no tax\.ptc block.*2023"):
        ptc_annual(27_180, 1, 7_000, 6_000, year=2019, knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Premium Tax Credit, MONTHLY method (Phase G3) — Form 8962 lines 12-23 grid:
# 8b = round(8a/12); per covered month (d) = max(0, SLCSP - 8b), (e) =
# min(premium, (d)); line 24 = sum of (e); the SAME IRC 36B(c)(1) gates and
# Table 5 limitation as the annual method.
# ---------------------------------------------------------------------------


def test_ptc_monthly_uniform_year_equals_annual_golden():
    # GOLDEN equivalence: with 12 uniform months and line 8a divisible by 12 the
    # monthly grid must reproduce the annual method exactly. MFJ household of 2,
    # income 36,620 = exactly 2 x 18,310 -> line 5 = 200 -> figure 0.0200;
    #   8a = 36,620 x 0.02 = 732.40 -> 732; 8b = 732/12 = 61 (no rounding drift).
    #   Per month: (d) = 500 - 61 = 439; (e) = min(600, 439) = 439; line 24 = 12 x 439 = 5,268.
    #   Line 25 = 12 x 300 = 3,600 -> net PTC 1,668.
    monthly = [{"premium": 600, "slcsp": 500, "aptc": 300}] * 12
    m = ptc_monthly(36_620, 2, monthly, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    a = ptc_annual(36_620, 2, 7_200, 6_000, 3_600, filing_status="married_filing_jointly",
                   knowledge_dir=KNOWLEDGE_DIR)
    assert m.fpl_amount == a.fpl_amount == 18_310
    assert m.fpl_pct == a.fpl_pct == 200
    assert m.applicable_figure == a.applicable_figure == Decimal("0.0200")
    assert m.contribution == a.contribution == 732
    assert m.monthly_contribution == 61
    assert m.months_covered == 12
    assert m.ptc == a.ptc == 5_268
    assert m.net_ptc == a.net_ptc == 1_668
    assert m.repayment == a.repayment == 0
    assert "monthly method" in m.work and "line 8b" in m.work


def test_ptc_monthly_part_year_seven_months_hand_derived():
    # Hand-derived part-year case (the common 1095-A shape): coverage Jan-Jul only.
    # Income 27,180 (200% FPL): 8a = 543.60 -> 544; 8b = 544/12 = 45.33 -> 45.
    # Per covered month: (d) = 420 - 45 = 375; (e) = min(450, 375) = 375; line 24 = 7 x 375 = 2,625.
    # Line 25 = 7 x 380 = 2,660 -> excess 35, under the Table 5 single cap (900) -> repay 35.
    monthly = [{"premium": 450, "slcsp": 420, "aptc": 380}] * 7 + [{}] * 5
    r = ptc_monthly(27_180, 1, monthly, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 200
    assert r.contribution == 544
    assert r.monthly_contribution == 45
    assert r.months_covered == 7
    assert r.ptc == 2_625
    assert r.net_ptc == 0
    assert r.repayment == 35
    # The work trail shows the grid month by month, only for covered months.
    assert "Jul" in r.work and "Aug" not in r.work


def test_ptc_monthly_part_year_repayment_capped():
    # 5 covered months at 147% FPL (figure 0.0000, 8b = 0): PTC = 5 x min(300, 280) = 1,400;
    # APTC = 5 x 700 = 3,500 -> excess 2,100, capped by Table 5 single below 200% = 350.
    monthly = [{"premium": 300, "slcsp": 280, "aptc": 700}] * 5 + [{}] * 7
    r = ptc_monthly(20_000, 1, monthly, knowledge_dir=KNOWLEDGE_DIR)
    assert r.fpl_pct == 147
    assert r.monthly_contribution == 0
    assert r.months_covered == 5
    assert r.ptc == 1_400
    assert r.net_ptc == 0
    assert r.repayment == 350


def test_ptc_monthly_inherits_mfs_gate_and_relief():
    # The IRC 36B(c)(1)(C) MFS denial applies to the monthly method identically:
    # PTC 0, full APTC (3,500) excess, capped by the Table 5 'other' column (700).
    monthly = [{"premium": 300, "slcsp": 280, "aptc": 700}] * 5 + [{}] * 7
    denied = ptc_monthly(20_000, 1, monthly, filing_status="married_filing_separately",
                         knowledge_dir=KNOWLEDGE_DIR)
    assert denied.ptc == 0
    assert denied.net_ptc == 0
    assert denied.repayment == 700
    assert "36B(c)(1)(C)" in denied.work and "relief" in denied.work
    assert denied.inputs["mfs_relief_exception"] is False
    # The relief exception restores the monthly computation: PTC 1,400, APTC 500 -> net 900.
    relief_rows = [{"premium": 300, "slcsp": 280, "aptc": 100}] * 5 + [{}] * 7
    relief = ptc_monthly(20_000, 1, relief_rows, filing_status="married_filing_separately",
                         mfs_relief_exception=True, knowledge_dir=KNOWLEDGE_DIR)
    assert relief.ptc == 1_400
    assert relief.net_ptc == 900
    assert relief.repayment == 0
    assert "relief" in relief.work


def test_ptc_monthly_inherits_below_100_fpl_gates():
    # 13,000 / 13,590 = 95% FPL. No APTC -> not an applicable taxpayer, PTC $0.
    no_aptc = ptc_monthly(13_000, 1, [{"premium": 500, "slcsp": 420}] * 12, knowledge_dir=KNOWLEDGE_DIR)
    assert no_aptc.fpl_pct == 95
    assert no_aptc.ptc == 0 and no_aptc.net_ptc == 0 and no_aptc.repayment == 0
    assert "below 100%" in no_aptc.work and "safe harbor" in no_aptc.work
    # With APTC the estimated-income safe harbor can apply: compute, with the caveat.
    with_aptc = ptc_monthly(13_000, 1, [{"premium": 500, "slcsp": 420, "aptc": 250}] * 12,
                            knowledge_dir=KNOWLEDGE_DIR)
    assert with_aptc.ptc == 5_040  # 12 x min(500, 420 - 0)
    assert with_aptc.net_ptc == 2_040
    assert "CAVEAT" in with_aptc.work and "safe harbor" in with_aptc.work


def test_ptc_monthly_annual_aptc_cross_check():
    monthly = [{"premium": 450, "slcsp": 420, "aptc": 380}] * 7 + [{}] * 5
    # Consistent 1095-A line 33C passes and changes nothing.
    ok = ptc_monthly(27_180, 1, monthly, annual_aptc=2_660, knowledge_dir=KNOWLEDGE_DIR)
    assert ok.repayment == 35
    # A mismatched total is rejected prescriptively (never silently preferred).
    with pytest.raises(ValueError, match=r"annual_aptc.*33C"):
        ptc_monthly(27_180, 1, monthly, annual_aptc=2_000, knowledge_dir=KNOWLEDGE_DIR)
    # With NO monthly APTC breakdown, the annual total stands in as line 25.
    no_breakdown = [{"premium": 450, "slcsp": 420}] * 7 + [{}] * 5
    used = ptc_monthly(27_180, 1, no_breakdown, annual_aptc=2_660, knowledge_dir=KNOWLEDGE_DIR)
    assert used.repayment == 35
    assert "used as the line 25 total" in used.work


def test_ptc_monthly_input_validation():
    row = {"premium": 450, "slcsp": 420, "aptc": 380}
    with pytest.raises(TypeError, match="list of 12"):
        ptc_monthly(27_180, 1, row, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="EXACTLY 12"):
        ptc_monthly(27_180, 1, [row] * 7, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(TypeError, match=r"monthly\[3\] \(April\)"):
        ptc_monthly(27_180, 1, [row] * 3 + [420] + [row] * 8, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match=r"unknown key.*premiums"):
        ptc_monthly(27_180, 1, [{"premiums": 450}] + [{}] * 11, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match=r"monthly\[0\]\.slcsp must be >= 0"):
        ptc_monthly(27_180, 1, [{"slcsp": -1}] + [{}] * 11, knowledge_dir=KNOWLEDGE_DIR)
    # The shared gates fire with the annual method's exact messages.
    with pytest.raises(ValueError, match="household_size"):
        ptc_monthly(27_180, 0, [row] * 12, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="state"):
        ptc_monthly(27_180, 1, [row] * 12, state="guam", knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="mfs_relief_exception"):
        ptc_monthly(27_180, 1, [row] * 12, filing_status="single",
                    mfs_relief_exception=True, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match=r"no tax\.ptc block"):
        ptc_monthly(27_180, 1, [row] * 12, year=2019, knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Phase F ops across every supported year: the five statutory/indexed ops ship
# for 2019-2024 (capital-gains breakpoints DIFFER per year — Rev. Procs
# 2018-57 .. 2023-34); the PTC block exists only for 2023-2024.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("year", "expected_qdcgt", "expected_excess"),
    [
        # QDCGT spot: single, taxable 41,000 ALL qualified dividends. The slice above
        # that year's zero-rate breakpoint is taxed at 15% (ordinary part is 0):
        #   2019: breakpoint 39,375 -> 1,625 x 15% = 243.75 -> 244
        #   2020: 40,000 -> 1,000 x 15% = 150      2021: 40,400 -> 600 x 15% = 90
        #   2022: 41,675 / 2023: 44,625 / 2024: 47,025 -> all at 0% -> tax 0
        # excess_ss spot: [6,000, 6,000] vs that year's per-person max (6.2% x wage base):
        #   2019: 12,000 - 8,239.80 -> 3,760   2020: - 8,537.40 -> 3,463
        #   2021: - 8,853.60 -> 3,146          2022: - 9,114.00 -> 2,886
        #   2023: - 9,932.40 -> 2,068          2024: - 10,453.20 -> 1,547
        (2019, 244, 3760),
        (2020, 150, 3463),
        (2021, 90, 3146),
        (2022, 0, 2886),
        (2023, 0, 2068),
        (2024, 0, 1547),
    ],
)
def test_phase_f_ops_ship_for_every_supported_year(year, expected_qdcgt, expected_excess):
    qd = tax_with_preferential_rates(41_000, 41_000, filing_status="single", year=year, knowledge_dir=KNOWLEDGE_DIR)
    assert qd.tax == expected_qdcgt
    assert excess_ss([6_000, 6_000], year=year, knowledge_dir=KNOWLEDGE_DIR).credit == expected_excess
    # Statutory IRC 86(c) thresholds: identical result in every year.
    assert taxable_social_security(20_000, 30_000, filing_status="single", year=year,
                                   knowledge_dir=KNOWLEDGE_DIR).taxable_benefits == 9_600
    # SLI: MAGI 0 is below every year's phase-out start -> the full 2,500 cap.
    assert student_loan_interest_deduction(3_000, 0, "single", year=year,
                                           knowledge_dir=KNOWLEDGE_DIR).deduction == 2500
    # AOTC: statutory formula, identical in every year at low MAGI.
    assert education_credits([4_000], magi=0, filing_status="single", year=year,
                             knowledge_dir=KNOWLEDGE_DIR).aotc_total == 2500
    # PTC ships only for 2023/2024 (ARPA table extended by IRA sec. 12001(a)).
    if year in (2023, 2024):
        assert ptc_annual(30_000, 1, 6_000, 5_000, year=year, knowledge_dir=KNOWLEDGE_DIR).ptc >= 0
    else:
        with pytest.raises(ValueError, match=r"no tax\.ptc block"):
            ptc_annual(30_000, 1, 6_000, 5_000, year=year, knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Child tax credit / ODC / ACTC (Schedule 8812) — 2023: $2,000 per qualifying
# child + $500 ODC, phase-out $50 per $1,000 (or fraction) of MAGI over
# 400,000 MFJ / 200,000 other, ACTC capped at $1,600/child and 15% of earned
# income over $2,500. 2021 uses the ARPA expanded two-tier fully-refundable
# rules. Parameters from the cited credits blocks; goldens hand-derived.
# ---------------------------------------------------------------------------


def test_ctc_mfj_two_kids_nonrefundable_path():
    # Wages 95,000 MFJ: taxable 67,300, table tax 7,639 comfortably exceeds the
    # 4,000 credit, so it is used in full nonrefundably and no ACTC remains.
    tax = tax_from_taxable_income(
        95_000 - standard_deduction("married_filing_jointly", 2023, knowledge_dir=KNOWLEDGE_DIR).amount,
        "married_filing_jointly", 2023, knowledge_dir=KNOWLEDGE_DIR,
    ).tax
    assert tax == 7_639
    r = child_tax_credit(2, 0, magi=95_000, income_tax_before_credits=tax, earned_income=95_000,
                         filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert r.ctc_odc_total == 4_000
    assert r.phaseout_reduction == 0
    assert r.credit_after_phaseout == 4_000
    assert r.nonrefundable_used == 4_000  # Form 1040 line 19
    assert r.actc_refundable == 0  # nothing left over for line 28
    assert r.fully_refundable is False
    assert "line 8" in r.work and "line 12" in r.work and "line 14" in r.work
    assert r.citation.url.startswith("https://www.irs.gov/")


def test_ctc_phaseout_rounds_the_excess_up_to_the_next_1000():
    # Line 10: MAGI excess over the threshold rounds UP to the next $1,000 FIRST.
    # MFJ threshold 400,000: excess 10,000 (exact multiple) -> 10 x $50 = $500;
    # excess 10,001 (a $1 fraction into the next band) -> 11 x $50 = $550.
    at = child_tax_credit(2, 0, magi=410_000, income_tax_before_credits=80_000, earned_income=410_000,
                          filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    over = child_tax_credit(2, 0, magi=410_001, income_tax_before_credits=80_000, earned_income=410_001,
                            filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert at.phaseout_reduction == 500
    assert at.credit_after_phaseout == 3_500
    assert over.phaseout_reduction == 550
    assert over.credit_after_phaseout == 3_450
    # At the threshold exactly there is no reduction at all.
    assert child_tax_credit(2, 0, magi=400_000, income_tax_before_credits=80_000, earned_income=400_000,
                            filing_status="married_filing_jointly",
                            knowledge_dir=KNOWLEDGE_DIR).phaseout_reduction == 0


def test_ctc_fully_phased_out_stops_the_form():
    # MFJ MAGI 480,000: reduction 80 x $50 = 4,000 wipes the whole line 8 -> the
    # form says stop; no CTC, ODC, or ACTC.
    r = child_tax_credit(2, 0, magi=480_000, income_tax_before_credits=100_000, earned_income=480_000,
                         filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert r.credit_after_phaseout == 0
    assert r.nonrefundable_used == 0 and r.actc_refundable == 0
    assert "stop" in r.work


def test_ctc_odc_only_never_refunds():
    # Two ITIN dependents: $1,000 of ODC offsets tax but can never become ACTC.
    r = child_tax_credit(0, 2, magi=50_000, income_tax_before_credits=5_000, earned_income=50_000,
                         filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.ctc_odc_total == 1_000
    assert r.nonrefundable_used == 1_000
    assert r.actc_refundable == 0
    assert "ODC never refunds" in r.work
    # With zero tax the ODC is simply lost — still no refund.
    lost = child_tax_credit(0, 2, magi=50_000, income_tax_before_credits=0, earned_income=50_000,
                            filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert lost.nonrefundable_used == 0 and lost.actc_refundable == 0


def test_ctc_actc_low_income_15_percent_rule_then_per_child_cap():
    # Tax 0, 2 qualifying children: leftover 4,000; per-child cap 2 x 1,600 = 3,200.
    # Earned 20,000 -> 15% x 17,500 = 2,625 binds (the 15% rule).
    r = child_tax_credit(2, 0, magi=20_000, income_tax_before_credits=0, earned_income=20_000,
                         filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.nonrefundable_used == 0
    assert r.actc_refundable == 2_625
    assert r.actc_cap_per_child == 1_600
    # Earned 30,000 -> 15% x 27,500 = 4,125, so the 3,200 per-child cap binds instead.
    capped = child_tax_credit(2, 0, magi=30_000, income_tax_before_credits=0, earned_income=30_000,
                              filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert capped.actc_refundable == 3_200


def test_ctc_partial_tax_absorption_leaves_the_rest_for_actc():
    # HOH wages 22,000: taxable 1,200 -> tax 121; line 14 = 121, leftover 3,879;
    # cap 3,200; 15% x 19,500 = 2,925 binds -> ACTC 2,925.
    tax = tax_from_taxable_income(
        22_000 - standard_deduction("head_of_household", 2023, knowledge_dir=KNOWLEDGE_DIR).amount,
        "head_of_household", 2023, knowledge_dir=KNOWLEDGE_DIR,
    ).tax
    assert tax == 121
    r = child_tax_credit(2, 0, magi=22_000, income_tax_before_credits=tax, earned_income=22_000,
                         filing_status="head_of_household", knowledge_dir=KNOWLEDGE_DIR)
    assert r.nonrefundable_used == 121
    assert r.actc_refundable == 2_925


def test_ctc_earned_income_at_or_below_2500_gives_no_actc():
    r = child_tax_credit(1, 0, magi=2_500, income_tax_before_credits=0, earned_income=2_500,
                         filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.actc_refundable == 0
    assert r.credit_after_phaseout == 2_000  # the credit exists, it just cannot refund


def test_ctc_three_plus_children_part_ii_b_caveat_is_flagged():
    # 3 QCs, tax 0, earned 10,000: line 20 = 1,125 < line 17 -> Part II-B (the
    # social-security-taxes alternative) could only INCREASE the ACTC; the op
    # must disclose that it is not modeled.
    r = child_tax_credit(3, 0, magi=10_000, income_tax_before_credits=0, earned_income=10_000,
                         filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.actc_refundable == 1_125
    assert "Part II-B" in r.work
    # With 2 children the caveat never appears (Part II-B needs 3+).
    two = child_tax_credit(2, 0, magi=10_000, income_tax_before_credits=0, earned_income=10_000,
                           filing_status="single", knowledge_dir=KNOWLEDGE_DIR)
    assert "Part II-B" not in two.work


def test_ctc_2021_arpa_under_6_two_tier_phaseout():
    # MFJ, 2 kids (1 under 6), MAGI 160,000: expanded 3,600 + 3,000 = 6,600
    # (base 4,000, increase 2,600); tier 1 trims min(50 x 10, cap 12,500, 2,600)
    # = 500; no tier 2 (below 400,000) -> 6,100, ALL of it refundable (no ODC).
    r = child_tax_credit(2, 0, magi=160_000, income_tax_before_credits=5_000, earned_income=160_000,
                         filing_status="married_filing_jointly", year=2021, children_under_6=1,
                         knowledge_dir=KNOWLEDGE_DIR)
    assert r.ctc_odc_total == 6_600
    assert r.phaseout_reduction == 500
    assert r.credit_after_phaseout == 6_100
    assert r.nonrefundable_used == 0  # no ODC part; the CTC itself never touches line 19
    assert r.actc_refundable == 6_100
    assert r.fully_refundable is True
    assert "FULLY REFUNDABLE" in r.work and "abode" in r.work


def test_ctc_2021_arpa_qss_tier1_cap_binds():
    # The 2021 Line 5 Worksheet caps the first-tier reduction per status; QSS's
    # cap is only 2,500 (its SECOND tier groups with 'all other' at 200,000).
    # QSS, 2 kids under 6, MAGI 220,000: raw tier 1 = 50 x 70 = 3,500, capped at
    # 2,500 (< the 3,200 increase); tier 2 over 200,000 = 50 x 20 = 1,000.
    r = child_tax_credit(2, 0, magi=220_000, income_tax_before_credits=30_000, earned_income=220_000,
                         filing_status="qualifying_surviving_spouse", year=2021, children_under_6=2,
                         knowledge_dir=KNOWLEDGE_DIR)
    assert r.ctc_odc_total == 7_200
    assert r.phaseout_reduction == 2_500 + 1_000
    assert r.credit_after_phaseout == 3_700
    assert r.actc_refundable == 3_700


def test_ctc_2021_arpa_odc_part_stays_nonrefundable():
    # Same ARPA family plus one ODC dependent: the 500 ODC is preserved FIRST
    # (line 14a) and offsets tax nonrefundably; the CTC remainder is the RCTC.
    r = child_tax_credit(2, 1, magi=160_000, income_tax_before_credits=5_000, earned_income=160_000,
                         filing_status="married_filing_jointly", year=2021, children_under_6=1,
                         knowledge_dir=KNOWLEDGE_DIR)
    assert r.credit_after_phaseout == 6_600
    assert r.nonrefundable_used == 500
    assert r.actc_refundable == 6_100
    # With zero tax the ODC part is lost, never refunded — even in 2021.
    zero_tax = child_tax_credit(2, 1, magi=160_000, income_tax_before_credits=0, earned_income=160_000,
                                filing_status="married_filing_jointly", year=2021, children_under_6=1,
                                knowledge_dir=KNOWLEDGE_DIR)
    assert zero_tax.nonrefundable_used == 0
    assert zero_tax.actc_refundable == 6_100


@pytest.mark.parametrize(
    ("year", "expected_actc", "expected_fully_refundable"),
    [
        # Single, 1 qualifying child (6+), earned = MAGI = 20,000, tax 0.
        # Non-ARPA years: ACTC = min(2,000 leftover, that year's per-child cap,
        # 15% x 17,500 = 2,625) — the cap binds: 1,400 / 1,400 / 1,500 / 1,600 / 1,700.
        # 2021 (ARPA): $3,000 credit, no phase-out at this income, FULLY refundable.
        (2019, 1_400, False),
        (2020, 1_400, False),
        (2021, 3_000, True),
        (2022, 1_500, False),
        (2023, 1_600, False),
        (2024, 1_700, False),
    ],
)
def test_ctc_ships_for_every_supported_year(year, expected_actc, expected_fully_refundable):
    r = child_tax_credit(1, 0, magi=20_000, income_tax_before_credits=0, earned_income=20_000,
                         filing_status="single", year=year, knowledge_dir=KNOWLEDGE_DIR)
    assert r.nonrefundable_used == 0
    assert r.actc_refundable == expected_actc
    assert r.fully_refundable is expected_fully_refundable
    assert r.citation.url.startswith("https://www.irs.gov/")


def test_ctc_input_validation():
    with pytest.raises(TypeError, match="qualifying_children_ssn"):
        child_tax_credit(True, 0, 50_000, 5_000, 50_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="other_dependents"):
        child_tax_credit(1, -1, 50_000, 5_000, 50_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="children_under_6.*cannot exceed"):
        child_tax_credit(1, 0, 50_000, 5_000, 50_000, children_under_6=2, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="income_tax_before_credits"):
        child_tax_credit(1, 0, 50_000, -1, 50_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="earned_income"):
        child_tax_credit(1, 0, 50_000, 5_000, -1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        child_tax_credit(1, 0, 50_000, 5_000, 50_000, filing_status="married", knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Earned income tax credit — 2023 (Rev. Proc. 2022-38 section 3.06): 1 child
# max 3,995 over earned-income amount 11,750; phase-out (other) 21,560-46,560,
# (MFJ) 28,120-53,120; investment income limit 11,000; MFS barred by rule.
# Goldens hand-derived from the Rev. Proc. formula.
# ---------------------------------------------------------------------------


def test_eitc_one_child_phase_in_plateau_phase_out():
    # The printed 2023 EIC Table, single with one child. Phase-in: the $6,000-$6,050 row, 0.34 x the $6,025
    # midpoint = 2,048.50 -> $2,049.
    lo = eitc(6_000, 6_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert lo.eitc == 2_049 and lo.phase == "in" and lo.disqualified_reason is None
    # Plateau: earned past 11,750, AGI below the 21,560 phase-out start.
    mid = eitc(15_000, 15_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert mid.eitc == 3_995 and mid.phase == "plateau"
    # Phase-out: the $30,000-$30,050 row prints $2,642 — the 2023 table phases out from 0.34 x 11,750 = 3,995.00
    # less 0.1598 x (30,025 - 21,560) (the old ratio, 3,995/25,000 per dollar, gave 2,646).
    hi = eitc(30_000, 30_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert hi.eitc == 2_642 and hi.phase == "out"
    assert hi.citation.url.startswith("https://www.irs.gov/")


def test_eitc_phases_out_on_the_greater_of_agi_or_earned_income():
    # Same 2,642 whichever side is higher — EIC Worksheet A keeps the smaller of the two table lookups.
    assert eitc(15_000, 30_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR).eitc == 2_642
    assert eitc(30_000, 15_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR).eitc == 2_642
    assert eitc(15_000, 30_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR).phase == "out"


def test_eitc_mfj_uses_the_higher_thresholds_and_qss_does_not():
    # MFJ phase-out starts at 28,120: the printed MFJ column, $30,000-$30,050, is $3,691.
    mfj = eitc(30_000, 30_000, 1, "married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert mfj.eitc == 3_691
    # A qualifying surviving spouse uses the OTHER column (the EIC table groups
    # single/HoH/QSS), NOT the MFJ column — no aliasing here.
    qss = eitc(30_000, 30_000, 1, "qualifying_surviving_spouse", knowledge_dir=KNOWLEDGE_DIR)
    assert qss.eitc == 2_642


def test_eitc_zero_children_and_three_plus_share_columns():
    # Childless plateau: max 600 at earned = the 7,840 earned-income amount.
    assert eitc(7_840, 7_840, 0, "single", knowledge_dir=KNOWLEDGE_DIR).eitc == 600
    # 4 and 5 children both use the '3+' column: plateau max 7,430.
    assert eitc(17_000, 17_000, 4, "single", knowledge_dir=KNOWLEDGE_DIR).eitc == 7_430
    assert eitc(17_000, 17_000, 5, "single", knowledge_dir=KNOWLEDGE_DIR).eitc == 7_430


def test_eitc_complete_phaseout_is_zero_but_not_disqualified():
    r = eitc(46_560, 46_560, 1, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.eitc == 0
    assert r.phase == "out"
    assert r.disqualified_reason is None


def test_eitc_investment_income_gate():
    # A dollar over the 11,000 limit denies the credit ENTIRELY (Pub 596 Rule 6).
    over = eitc(15_000, 15_000, 1, "single", investment_income=11_001, knowledge_dir=KNOWLEDGE_DIR)
    assert over.eitc == 0 and over.phase is None
    assert "11,000" in over.disqualified_reason
    assert "Rule 6" in over.work
    # AT the limit the credit still computes.
    assert eitc(15_000, 15_000, 1, "single", investment_income=11_000,
                knowledge_dir=KNOWLEDGE_DIR).eitc == 3_995


def test_eitc_mfs_gate_notes_the_narrow_post_2021_exception():
    r = eitc(15_000, 15_000, 1, "married_filing_separately", knowledge_dir=KNOWLEDGE_DIR)
    assert r.eitc == 0 and r.phase is None
    assert "married filing separately" in r.disqualified_reason
    # Pub. L. 117-2, sec. 9623 ("Credit allowed in case of certain separated spouses"); sec. 9622 is the credit without a child.
    assert "exception" in r.work and "ARPA section 9623" in r.work and "last 6 months" in r.work


def test_eitc_requires_positive_earned_income():
    r = eitc(0, 15_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert r.eitc == 0 and r.phase is None
    assert "earned income" in r.disqualified_reason


def test_eitc_work_names_the_eic_table_band():
    r = eitc(30_000, 30_000, 1, "single", knowledge_dir=KNOWLEDGE_DIR)
    assert "The EIC Table's" in r.work and "$30,000-$30,050 band" in r.work and "cells" in r.work


@pytest.mark.parametrize(
    ("year", "expected_max"),
    [
        # 1-child plateau at earned = AGI = 15,000 (over every year's earned-income
        # amount, under every year's phase-out start): the Rev. Proc. maximums.
        (2019, 3_526),
        (2020, 3_584),
        (2021, 3_618),
        (2022, 3_733),
        (2023, 3_995),
        (2024, 4_213),
    ],
)
def test_eitc_ships_for_every_supported_year(year, expected_max):
    r = eitc(15_000, 15_000, 1, "single", year=year, knowledge_dir=KNOWLEDGE_DIR)
    assert r.eitc == expected_max
    assert r.phase == "plateau"


def test_eitc_2021_arpa_childless_expansion():
    # ARPA (Rev. Proc. 2021-23 section 4) raised the 2021 childless maximum to
    # 1,502 (never 2020-45's 543) and the investment limit to 10,000.
    r = eitc(9_820, 9_820, 0, "single", year=2021, knowledge_dir=KNOWLEDGE_DIR)
    assert r.eitc == 1_502 and r.phase == "plateau"
    assert eitc(9_820, 9_820, 0, "single", year=2021, investment_income=10_001,
                knowledge_dir=KNOWLEDGE_DIR).eitc == 0


def test_eitc_input_validation():
    with pytest.raises(ValueError, match="qualifying_children"):
        eitc(15_000, 15_000, -1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(TypeError, match="qualifying_children"):
        eitc(15_000, 15_000, True, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="investment_income"):
        eitc(15_000, 15_000, 1, investment_income=-1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        eitc(15_000, 15_000, 1, "widowed", knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# Cross-checks against the estimator: the standalone ops must reproduce the
# adversarially-reviewed estimate_refund credit lines for identical inputs
# (estimate_refund imported read-only; its knowledge-pack math is the oracle).
# ---------------------------------------------------------------------------


def _family_profile(marital, status, dependents, hoh=False):
    from taxfill_core.schemas.profile import Answer, Dependent, Household, Profile, Provenance

    us = Provenance.user_stated()
    return Profile(household=Household(
        marital_status=Answer(value=marital, provenance=us),
        filing_status=Answer(value=status, provenance=us),
        hoh_qualifying_person=Answer(value=True, provenance=us) if hoh else None,
        dependents=[Dependent(name=n, relationship="child", dob=dob, has_ssn=True, provenance=us)
                    for n, dob in dependents],
    ))


def test_ctc_matches_estimate_refund_nonrefundable_family():
    from taxfill_core.estimate import IncomeSnapshot, estimate_refund

    profile = _family_profile("married", "married_filing_jointly",
                              [("Kid A", date(2016, 4, 1)), ("Kid B", date(2019, 9, 15))])
    est = estimate_refund(profile, 2023, IncomeSnapshot(wages=95_000, federal_withholding=10_000),
                          knowledge_dir=KNOWLEDGE_DIR)
    labels = {c.label: c.amount for c in est.composition}
    r = child_tax_credit(2, 0, magi=95_000, income_tax_before_credits=labels["Income tax"],
                         earned_income=95_000, filing_status="married_filing_jointly",
                         knowledge_dir=KNOWLEDGE_DIR)
    assert labels["Less: child tax credit / credit for other dependents (nonrefundable)"] == -r.nonrefundable_used
    assert r.nonrefundable_used == 4_000
    assert "Less: additional child tax credit (refundable)" not in labels


def test_ctc_and_eitc_match_estimate_refund_low_income_family():
    from taxfill_core.estimate import IncomeSnapshot, estimate_refund

    wages = 22_000
    profile = _family_profile("unmarried", "head_of_household",
                              [("Kid A", date(2016, 4, 1)), ("Kid B", date(2019, 9, 15))], hoh=True)
    est = estimate_refund(profile, 2023, IncomeSnapshot(wages=wages, federal_withholding=500),
                          knowledge_dir=KNOWLEDGE_DIR)
    labels = {c.label: c.amount for c in est.composition}
    tax = labels["Income tax"]
    r = child_tax_credit(2, 0, magi=wages, income_tax_before_credits=tax, earned_income=wages,
                         filing_status="head_of_household", knowledge_dir=KNOWLEDGE_DIR)
    assert labels["Less: child tax credit / credit for other dependents (nonrefundable)"] == -r.nonrefundable_used
    assert labels["Less: additional child tax credit (refundable)"] == -r.actc_refundable
    e = eitc(wages, wages, 2, "head_of_household", knowledge_dir=KNOWLEDGE_DIR)
    assert labels["Less: earned income tax credit (refundable, EIC Table)"] == -e.eitc
    assert e.eitc == 6_506  # the 2023 EIC Table, $22,000-$22,050, two children (the old ratio gave 6,511)


def test_ctc_2021_arpa_matches_estimate_refund():
    from taxfill_core.estimate import IncomeSnapshot, estimate_refund

    # Ages at end of 2021: born 2016 -> 5 (under 6, $3,600); born 2013 -> 8 ($3,000).
    profile = _family_profile("married", "married_filing_jointly",
                              [("Kid A", date(2016, 4, 1)), ("Kid B", date(2013, 9, 15))])
    est = estimate_refund(profile, 2021, IncomeSnapshot(wages=160_000, federal_withholding=20_000),
                          knowledge_dir=KNOWLEDGE_DIR)
    labels = {c.label: c.amount for c in est.composition}
    r = child_tax_credit(2, 0, magi=160_000, income_tax_before_credits=labels["Income tax"],
                         earned_income=160_000, filing_status="married_filing_jointly", year=2021,
                         children_under_6=1, knowledge_dir=KNOWLEDGE_DIR)
    assert labels["Less: child tax credit (2021 — fully refundable)"] == -r.actc_refundable
    assert r.actc_refundable == 6_100


# ---------------------------------------------------------------------------
# Child & dependent care credit (Form 2441 -> Schedule 3 line 2) — Phase G, G2.
# Golden values from the researched/verified per-year table: the f2441 line 8
# decimal tables (i2441/f2441, 2019-2024; the 2021 i2441 Phaseout Schedule,
# p. 6) and IRC 21 — every bracket checkpoint below is a published table row.
# ---------------------------------------------------------------------------


def test_dependent_care_low_agi_35_percent():
    # 2023, AGI $0-15,000 bracket -> .35; one qualifying person caps expenses at $3,000.
    r = dependent_care_credit(3_600, 1, 30_000, agi=14_000, year=2023, knowledge_dir=KNOWLEDGE_DIR)
    assert r.allowed_expenses == 3_000
    assert r.applicable_percentage == Decimal("0.35")
    assert r.credit == 1_050
    assert r.refundable is False
    assert "Credit Limit Worksheet" in r.work           # nonrefundable-limited-by-tax disclosure
    assert "provider's name, address, and TIN" in r.work
    assert r.citation.url == "https://www.irs.gov/pub/irs-prior/i2441--2023.pdf"


def test_dependent_care_high_agi_20_percent_floor():
    # "43,000 — No limit = .20" (2023 form line 8 table); two-or-more cap $6,000.
    r = dependent_care_credit(9_000, 2, 80_000, agi=95_000, year=2023, knowledge_dir=KNOWLEDGE_DIR)
    assert r.allowed_expenses == 6_000
    assert r.applicable_percentage == Decimal("0.20")
    assert r.credit == 1_200


@pytest.mark.parametrize(
    ("agi", "pct"),
    [
        (15_000, "0.35"),   # boundary keeps the higher rate (over-X-but-not-over-Y)
        (15_001, "0.34"),   # one dollar over -> or-fraction-thereof rounds UP
        (29_000, "0.28"),   # published row 27,000-29,000 = .28
        (43_000, "0.21"),   # published row 41,000-43,000 = .21 (exactly 43,000 stays .21)
        (43_001, "0.20"),   # over 43,000 -> the .20 floor
    ],
)
def test_dependent_care_percentage_slide_published_rows(agi, pct):
    r = dependent_care_credit(3_000, 1, 50_000, agi=agi, year=2023, knowledge_dir=KNOWLEDGE_DIR)
    assert r.applicable_percentage == Decimal(pct)


def test_dependent_care_2021_arpa_50_percent_and_refundable():
    # 2021 ARPA: caps $8,000/$16,000, 50% at AGI <= $125,000, refundable (abode test).
    r = dependent_care_credit(
        20_000, 2, 60_000, spouse_earned_income=50_000, agi=120_000,
        filing_status="married_filing_jointly", year=2021, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.allowed_expenses == 16_000
    assert r.applicable_percentage == Decimal("0.50")
    assert r.credit == 8_000
    assert r.refundable is True
    assert "principal place of abode" in r.work         # the line B test is caller judgment
    assert "line B" in r.work


@pytest.mark.parametrize(
    ("agi", "pct"),
    [
        (125_000, "0.50"),  # "$125,000 or less" keeps .50
        (150_000, "0.37"),  # 149,000-151,000 row of the 2021 Phaseout Schedule
        (183_000, "0.21"),  # 181,000-183,000 = .21 (boundary keeps the higher rate)
        (183_001, "0.20"),  # the .20 plateau begins
        (400_000, "0.20"),  # plateau holds through 400,000
        (410_000, "0.15"),  # second slide: 408,000-410,000 = .15
        (438_000, "0.01"),  # 436,000-438,000 = .01 — exactly 438,000 is 19 increments
        (438_001, "0.00"),  # "438,000 — No limit = .00" (the or-fraction rule's 20th step)
        (500_000, "0.00"),
    ],
)
def test_dependent_care_2021_dual_slide_published_rows(agi, pct):
    r = dependent_care_credit(8_000, 1, 999_999, agi=agi, year=2021, knowledge_dir=KNOWLEDGE_DIR)
    assert r.applicable_percentage == Decimal(pct)


def test_dependent_care_2021_zero_point_gives_no_credit_and_not_refundable():
    r = dependent_care_credit(8_000, 1, 999_999, agi=440_000, year=2021, knowledge_dir=KNOWLEDGE_DIR)
    assert r.credit == 0
    assert r.refundable is False  # a $0 credit is never flagged refundable


def test_dependent_care_employer_benefit_offset():
    # W-2 box 10 benefits reduce BOTH the cap (line 29) and the countable
    # expenses (line 30): $6,000 expenses, $5,000 benefits -> $1,000 base.
    r = dependent_care_credit(
        6_000, 2, 40_000, spouse_earned_income=40_000, agi=90_000,
        filing_status="married_filing_jointly", year=2023, employer_benefits=5_000,
        knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.allowed_expenses == 1_000
    assert r.credit == 200  # 20% x 1,000
    assert "box 10" in r.work and "lines 24+25" in r.work  # the offset approximation is disclosed


def test_dependent_care_mfj_spouse_earned_income_limitation():
    # Line 6 is the SMALLEST of line 3/4/5 — the low-earning spouse binds.
    r = dependent_care_credit(
        6_000, 2, 50_000, spouse_earned_income=2_500, agi=60_000,
        filing_status="married_filing_jointly", year=2023, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.allowed_expenses == 2_500
    assert r.credit == 500  # 20% x 2,500


def test_dependent_care_mfj_requires_spouse_earned_income():
    with pytest.raises(ValueError) as exc:
        dependent_care_credit(
            6_000, 2, 50_000, agi=60_000, filing_status="married_filing_jointly",
            year=2023, knowledge_dir=KNOWLEDGE_DIR,
        )
    msg = str(exc.value)
    assert "spouse_earned_income" in msg
    # The deemed-income rule is named so a student/disabled-spouse case is not a dead end.
    assert "$250" in msg and "$500" in msg
    assert "judgment" in msg


def test_dependent_care_mfs_gate():
    r = dependent_care_credit(
        3_000, 1, 30_000, agi=20_000, filing_status="married_filing_separately",
        year=2023, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.credit == 0 and r.allowed_expenses == 0
    assert "married persons must file a joint return" in r.work
    # All three treated-as-unmarried conditions are quoted.
    assert "last 6 months" in r.work
    assert "main home" in r.work
    assert "more than half the cost" in r.work


def test_dependent_care_earned_income_limitation_own_earnings():
    # A single filer's own earned income binds when below the capped expenses.
    r = dependent_care_credit(3_000, 1, 1_200, agi=1_200, year=2023, knowledge_dir=KNOWLEDGE_DIR)
    assert r.allowed_expenses == 1_200
    assert r.credit == 420  # 35% x 1,200
    # The deemed $250/$500 student/disabled rule is quoted as agent judgment.
    assert "$250 per month" in r.work and "judgment" in r.work


@pytest.mark.parametrize(
    ("year", "cap_one", "cap_two", "max_pct"),
    [
        (2019, 3_000, 6_000, "0.35"),
        (2020, 3_000, 6_000, "0.35"),
        (2021, 8_000, 16_000, "0.50"),
        (2022, 3_000, 6_000, "0.35"),
        (2023, 3_000, 6_000, "0.35"),
        (2024, 3_000, 6_000, "0.35"),
    ],
)
def test_dependent_care_ships_for_every_supported_year(year, cap_one, cap_two, max_pct):
    one = dependent_care_credit(99_999, 1, 99_999, agi=0, year=year, knowledge_dir=KNOWLEDGE_DIR)
    two = dependent_care_credit(99_999, 2, 99_999, agi=0, year=year, knowledge_dir=KNOWLEDGE_DIR)
    assert one.allowed_expenses == cap_one
    assert two.allowed_expenses == cap_two
    assert one.applicable_percentage == Decimal(max_pct)
    assert one.citation.url == f"https://www.irs.gov/pub/irs-prior/i2441--{year}.pdf"


def test_dependent_care_missing_block_error_is_prescriptive(tmp_path):
    # A pack without tax.dependent_care must refuse with the exact fix.
    import yaml

    raw = yaml.safe_load((KNOWLEDGE_DIR / "federal" / "2023.yaml").read_text())
    del raw["tax"]["dependent_care"]
    fed = tmp_path / "federal"
    fed.mkdir()
    (fed / "2023.yaml").write_text(yaml.dump(raw, sort_keys=False))
    with pytest.raises(ValueError, match=r"tax\.dependent_care") as exc:
        dependent_care_credit(3_000, 1, 30_000, agi=20_000, year=2023, knowledge_dir=tmp_path)
    assert "Form 2441" in str(exc.value)


def test_dependent_care_input_validation():
    with pytest.raises(ValueError, match="qualifying_persons must be >= 1"):
        dependent_care_credit(3_000, 0, 30_000, agi=20_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="expenses must be >= 0"):
        dependent_care_credit(-1, 1, 30_000, agi=20_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="earned_income must be >= 0"):
        dependent_care_credit(3_000, 1, -5, agi=20_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="employer_benefits must be >= 0"):
        dependent_care_credit(3_000, 1, 30_000, agi=20_000, employer_benefits=-1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        dependent_care_credit(3_000, 1, 30_000, agi=20_000, filing_status="widowed", knowledge_dir=KNOWLEDGE_DIR)


# ---------------------------------------------------------------------------
# state_tax (Phase G item G4 — the flat-rate state income-tax line)
# ---------------------------------------------------------------------------
# Goldens are HAND-DERIVED from the verified 2023 state DOR data (rates and
# exemption/deduction amounts quoted in each state pack's tax block):
#   tax = irs_round(max(0, base - exemptions - standard deduction) x flat rate)


def test_state_tax_il_golden_single_one_exemption():
    # (50,000 - 2,425) x 0.0495 = 47,575 x 0.0495 = 2,354.9625 -> 2,355.
    r = state_tax("il", 50_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 2_355
    assert r.base_after_exemptions == 47_575
    assert r.rate == Decimal("0.0495")
    assert r.base_kind == "federal_agi"
    assert "IL-1040 Line 12" in r.work and "4.95%" in r.work
    # IDOR moved the 2023 IL-1040 instructions to its taxarchive host (2026-12-21, freshness issue #3)
    assert r.citation.url.startswith("https://taxarchive.illinois.gov/") and "/2023/" in r.citation.url
    # The base the CALLER must supply is documented in the work (fed AGI +/- IL mods).
    assert "federal AGI" in r.work


def test_state_tax_il_mfj_both_exemptions():
    # (80,000 - 2 x 2,425) x 0.0495 = 75,150 x 0.0495 = 3,719.925 -> 3,720.
    r = state_tax(
        "il", 80_000, exemptions_count=2, filing_status="married_filing_jointly",
        knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.tax == 3_720
    assert r.base_after_exemptions == 75_150


def test_state_tax_il_dependents_are_refused_as_unverified():
    # IL's per-dependent amount (Line 10d via Schedule IL-E/EIC) was NOT independently
    # verified, so the pack ships no 'dependent' amount — never a silent $0.
    with pytest.raises(ValueError) as exc:
        state_tax("il", 50_000, exemptions_count=1, dependents_count=1, knowledge_dir=KNOWLEDGE_DIR)
    msg = str(exc.value)
    assert "dependent" in msg and "IL 2023" in msg
    # The IL work string surfaces the unshipped-dependent disclosure from the pack notes.
    r = state_tax("il", 50_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert "Schedule IL-E/EIC" in r.work and "not independently verified" in r.work


def test_state_tax_pa_no_exemption_flat_multiply():
    # PA: 61,000 x 0.0307 = 1,872.70 -> 1,873 — the op multiplies the supplied
    # eight-class PA base only (no exemptions, no standard deduction).
    r = state_tax("pa", 61_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 1_873
    assert r.base_after_exemptions == 61_000
    assert r.rate == Decimal("0.0307")
    assert r.base_kind == "state_gross_income"
    assert "eight" in r.work and "loss in one class" in r.work.lower()
    assert "no exemptions or standard deduction" in r.work
    assert "pa.gov" in r.citation.url


def test_state_tax_pa_rejects_exemption_counts():
    with pytest.raises(ValueError, match="no 'personal' exemption"):
        state_tax("pa", 61_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="no 'dependent' exemption"):
        state_tax("pa", 61_000, dependents_count=2, knowledge_dir=KNOWLEDGE_DIR)


def test_state_tax_in_golden_with_dependent():
    # (50,000 - 1,000 personal - 1,000 dependent) x 0.0315 = 48,000 x 0.0315 = 1,512.
    r = state_tax("in", 50_000, exemptions_count=1, dependents_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 1_512
    assert r.base_after_exemptions == 48_000
    assert r.rate == Decimal("0.0315")
    # County add-on taxes are disclosed as not modeled (prescriptive work note).
    assert "COUNTY" in r.work or "county" in r.work
    # The verifier's first-year $3,000 mechanics are quoted as a note, not encoded.
    assert "could have been claimed" in r.work
    assert "forms.in.gov" in r.citation.url


def test_state_tax_mi_golden_exemptions_apply_to_dependents_too():
    # MI: taxpayer, spouse, and dependents all take the same $5,400 (line 9a):
    # (60,000 - 3 x 5,400) x 0.0405 = 43,800 x 0.0405 = 1,773.90 -> 1,774.
    r = state_tax(
        "mi", 60_000, exemptions_count=2, dependents_count=1,
        filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.tax == 1_774
    assert r.base_after_exemptions == 43_800
    assert r.rate == Decimal("0.0405")
    # The one-year-only rate caveat ships in the pack notes and reaches the work.
    assert "ONE-YEAR" in r.work
    assert "michigan.gov" in r.citation.url


def test_state_tax_nc_standard_deduction_by_status():
    # Single: (50,000 - 12,750) x 0.0475 = 37,250 x 0.0475 = 1,769.375 -> 1,769.
    r = state_tax("nc", 50_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 1_769
    assert r.base_after_exemptions == 37_250
    # MFJ: (80,000 - 25,500) x 0.0475 = 54,500 x 0.0475 = 2,588.75 -> 2,589.
    mfj = state_tax("nc", 80_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert mfj.tax == 2_589
    # HoH: (50,000 - 19,125) x 0.0475 = 30,875 x 0.0475 = 1,466.5625 -> 1,467.
    hoh = state_tax("nc", 50_000, filing_status="head_of_household", knowledge_dir=KNOWLEDGE_DIR)
    assert hoh.tax == 1_467
    # The AGI-tiered child deduction is NOT a per-dependent exemption here.
    with pytest.raises(ValueError, match="child deduction"):
        state_tax("nc", 50_000, dependents_count=2, knowledge_dir=KNOWLEDGE_DIR)
    assert "child deduction" in r.work.lower()
    assert "ncdor.gov" in r.citation.url


def test_state_tax_nc_qss_uses_the_mfj_column():
    qss = state_tax("nc", 80_000, filing_status="qualifying_surviving_spouse", knowledge_dir=KNOWLEDGE_DIR)
    mfj = state_tax("nc", 80_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert qss.tax == mfj.tax == 2_589
    assert "married-filing-jointly column" in qss.work


def test_state_tax_co_matches_the_booklet_tax_table_row():
    # The 2023 CO booklet tax table row $30,700-$30,800 prints $1,353 — exactly
    # 4.4% of the $30,750 midpoint: 30,750 x 0.044 = 1,353.00 -> 1,353.
    r = state_tax("co", 30_750, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 1_353
    assert r.base_after_exemptions == 30_750
    assert r.rate == Decimal("0.044")
    assert r.base_kind == "federal_taxable_income"
    # The caller supplies federal TAXABLE income (not AGI) — documented in the work,
    # along with the booklet-table rounding caveat.
    assert "TAXABLE income" in r.work
    assert "tax table" in r.work
    assert "tax.colorado.gov" in r.citation.url


def test_state_tax_ky_one_standard_deduction_even_mfj():
    # KY: ONE $2,980 standard deduction per return, NOT doubled for a joint return:
    # (50,000 - 2,980) x 0.045 = 47,020 x 0.045 = 2,115.90 -> 2,116 for both statuses.
    single = state_tax("ky", 50_000, knowledge_dir=KNOWLEDGE_DIR)
    mfj = state_tax("ky", 50_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert single.tax == mfj.tax == 2_116
    assert single.base_after_exemptions == 47_020
    assert single.rate == Decimal("0.045")
    assert "ONE $2,980" in single.work or "NOT doubled" in single.work
    # The unverified KY personal credits / family size credit are disclosed as not shipped.
    assert "Family Size Tax Credit" in single.work
    assert "revenue.ky.gov" in single.citation.url


def test_state_tax_az_standard_deduction_and_verifier_exemption_lines():
    # AZ single: (50,000 - 13,850) x 0.025 = 36,150 x 0.025 = 903.75 -> 904.
    r = state_tax("az", 50_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 904
    assert r.base_after_exemptions == 36_150
    assert r.rate == Decimal("0.025")
    # MFJ: (100,000 - 27,700) x 0.025 = 72,300 x 0.025 = 1,807.50 -> 1,808.
    mfj = state_tax("az", 100_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert mfj.tax == 1_808
    # The VERIFIER's corrected Form 140 line 38-41 exemptions ship as data and are
    # disclosed (not applied): age 65+ $2,100 / blind $1,500 / other $2,300 /
    # qualifying parent-grandparent $10,000.
    for needle in ("$2,100", "$1,500", "$2,300", "$10,000", "Line 38", "Line 41"):
        assert needle in r.work, needle
    # Dependents are the Line 49 CREDIT in AZ, never a base exemption.
    with pytest.raises(ValueError, match="no 'dependent' exemption"):
        state_tax("az", 50_000, dependents_count=1, knowledge_dir=KNOWLEDGE_DIR)
    # AZ has no personal exemption either.
    with pytest.raises(ValueError, match="no 'personal' exemption"):
        state_tax("az", 50_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert "Dependent Tax Credit" in r.work
    assert "azdor.gov" in r.citation.url


def test_state_tax_base_never_goes_negative():
    # Exemptions + deduction above the base clamp to $0, never negative tax.
    r = state_tax("il", 2_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 0 and r.base_after_exemptions == 0
    assert "clamped to $0" in r.work
    nc = state_tax("nc", 10_000, knowledge_dir=KNOWLEDGE_DIR)
    assert nc.tax == 0 and nc.base_after_exemptions == 0


def test_state_tax_unknown_state_lists_the_supported_ones():
    # TX has no income tax and no pack; the error must list the shipped flat states.
    with pytest.raises(ValueError) as exc:
        state_tax("tx", 50_000, knowledge_dir=KNOWLEDGE_DIR)
    msg = str(exc.value)
    for code in ("az", "co", "il", "in", "ky", "mi", "nc", "pa"):
        assert code in msg
    assert "get_sources" in msg


def test_state_tax_state_without_block_is_refused_prescriptively(tmp_path):
    # Every real 2023 pack now ships a block, so the refusal path is proven
    # with a synthetic pack that has none — same prescriptive error shape.
    d = tmp_path / "states" / "zx"
    d.mkdir(parents=True)
    (d / "2023.yaml").write_text(
        "jurisdiction: states/zx\ntax_year: 2023\nincome_tax: true\n"
        "conforms_to_federal_treaties: true\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as exc:
        state_tax("zx", 50_000, knowledge_dir=tmp_path)
    msg = str(exc.value)
    assert "'zx'" in msg
    assert "never invent" in msg


def test_state_tax_input_validation():
    with pytest.raises(ValueError, match="exemptions_count must be >= 0"):
        state_tax("il", 50_000, exemptions_count=-1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(TypeError, match="dependents_count"):
        state_tax("in", 50_000, dependents_count=True, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        state_tax("nc", 50_000, filing_status="married", knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="not a number"):
        state_tax("pa", "lots", knowledge_dir=KNOWLEDGE_DIR)


def test_state_tax_accepts_string_and_float_money():
    assert state_tax("pa", "61,000", knowledge_dir=KNOWLEDGE_DIR).tax == 1_873
    assert state_tax("pa", 61_000.00, knowledge_dir=KNOWLEDGE_DIR).tax == 1_873
    assert state_tax("PA", 61_000, knowledge_dir=KNOWLEDGE_DIR).tax == 1_873  # case-insensitive


# ── G4 second tranche: the graduated-bracket engine (synthetic schedules) ──
# Real-state goldens live below the synthetic block; these prove the marginal
# math itself with a made-up two-letter state so no live data is involved.

SYNTHETIC_GRADUATED_YAML = """\
jurisdiction: states/zz
tax_year: 2023
income_tax: true
conforms_to_federal_treaties: true
tax:
  citation:
    source: "Synthetic engine fixture (not a real state)"
    url: https://www.irs.gov/
  base: federal_agi
  tax_line: "ZZ-1 Line 9 (synthetic)"
  brackets:
    single: &zz_single
      - {over: 0, but_not_over: 10000, rate: 0.02}
      - {over: 10000, but_not_over: 50000, rate: 0.04}
      - {over: 50000, but_not_over: null, rate: 0.06}
    married_filing_separately: *zz_single
    head_of_household:
      - {over: 0, but_not_over: 15000, rate: 0.02}
      - {over: 15000, but_not_over: 75000, rate: 0.04}
      - {over: 75000, but_not_over: null, rate: 0.06}
    married_filing_jointly:
      - {over: 0, but_not_over: 20000, rate: 0.02}
      - {over: 20000, but_not_over: 100000, rate: 0.04}
      - {over: 100000, but_not_over: null, rate: 0.06}
  exemptions:
    personal: {amount: 1000, note: "ZZ-1 Line 6 (synthetic)"}
    dependent: {amount: 500, note: "ZZ-1 Line 7 (synthetic)"}
  standard_deduction:
    single: 4000
    married_filing_jointly: 8000
    married_filing_separately: 4000
    head_of_household: 6000
  notes:
    - "Synthetic pack for engine tests only."
"""

SYNTHETIC_ZERO_FLOOR_YAML = """\
jurisdiction: states/zy
tax_year: 2023
income_tax: true
conforms_to_federal_treaties: true
tax:
  citation:
    source: "Synthetic zero-floor fixture (Ohio/Mississippi shape)"
    url: https://www.irs.gov/
  base: state_taxable_income
  tax_line: "ZY-1 Line 3 (synthetic)"
  brackets:
    single: &zy_all
      - {over: 0, but_not_over: 26050, rate: 0}
      - {over: 26050, but_not_over: null, rate: 0.0275}
    married_filing_jointly: *zy_all
    married_filing_separately: *zy_all
    head_of_household: *zy_all
"""


@pytest.fixture()
def synthetic_state_dir(tmp_path):
    for code, text in (("zz", SYNTHETIC_GRADUATED_YAML), ("zy", SYNTHETIC_ZERO_FLOOR_YAML)):
        d = tmp_path / "states" / code
        d.mkdir(parents=True)
        (d / "2023.yaml").write_text(text, encoding="utf-8")
    return tmp_path


def test_state_tax_graduated_marginal_math(synthetic_state_dir):
    # single, 1 exemption: base_after = 60,000 - 1,000 - 4,000 std = 55,000;
    # tax = 2% x 10,000 + 4% x 40,000 + 6% x 5,000 = 200 + 1,600 + 300 = 2,100.
    r = state_tax("zz", 60_000, exemptions_count=1, knowledge_dir=synthetic_state_dir)
    assert r.tax == 2_100
    assert r.base_after_exemptions == 55_000
    assert r.rate is None
    assert r.rate_structure == "graduated"
    assert r.marginal_rate == Decimal("0.06")
    assert r.base_kind == "federal_agi"
    # Every bracket's contribution shows in the work, plus the schedule used.
    assert "[single schedule]" in r.work
    assert "$200.00" in r.work and "$1,600.00" in r.work and "$300.00" in r.work


def test_state_tax_graduated_uses_the_status_schedule(synthetic_state_dir):
    # MFJ same inputs: base_after = 60,000 - 2,000 - 8,000 = 50,000;
    # tax = 2% x 20,000 + 4% x 30,000 = 400 + 1,200 = 1,600 — a different schedule,
    # not a doubling of the single result.
    r = state_tax(
        "zz", 60_000, exemptions_count=2, filing_status="married_filing_jointly",
        knowledge_dir=synthetic_state_dir,
    )
    assert r.tax == 1_600
    assert r.base_after_exemptions == 50_000
    assert r.marginal_rate == Decimal("0.04")
    # Qualifying surviving spouse resolves to the MFJ schedule (same math).
    qss = state_tax(
        "zz", 60_000, exemptions_count=2, filing_status="qualifying_surviving_spouse",
        knowledge_dir=synthetic_state_dir,
    )
    assert qss.tax == 1_600
    assert "married_filing_jointly" in qss.work


def test_state_tax_graduated_rounds_half_up(synthetic_state_dir):
    # base_after = 10,011 (no exemptions/std? single std 4,000 applies):
    # pick base 14,011 -> base_after 10,011; tax = 200 + 4% x 11 = 200.44 -> 200;
    # base 14,014 -> base_after 10,014; tax = 200 + 0.56 = 200.56 -> 201.
    assert state_tax("zz", 14_011, knowledge_dir=synthetic_state_dir).tax == 200
    assert state_tax("zz", 14_014, knowledge_dir=synthetic_state_dir).tax == 201


def test_state_tax_graduated_zero_floor(synthetic_state_dir):
    # Ohio/Mississippi shape: 0% to $26,050 then 2.75%.
    # 30,000: (30,000 - 26,050) x 2.75% = 3,950 x 0.0275 = 108.625 -> 109.
    r = state_tax("zy", 30_000, knowledge_dir=synthetic_state_dir)
    assert r.tax == 109
    assert r.marginal_rate == Decimal("0.0275")
    assert r.base_kind == "state_taxable_income"
    # Below the floor: $0 tax, marginal rate is the floor's 0%.
    low = state_tax("zy", 20_000, knowledge_dir=synthetic_state_dir)
    assert low.tax == 0
    assert low.marginal_rate == Decimal("0")


def test_state_tax_graduated_dependent_exemptions_apply(synthetic_state_dir):
    # base_after = 30,000 - 1,000 - 2 x 500 - 4,000 = 24,000;
    # tax = 200 + 4% x 14,000 = 200 + 560 = 760.
    r = state_tax("zz", 30_000, exemptions_count=1, dependents_count=2, knowledge_dir=synthetic_state_dir)
    assert r.tax == 760
    assert r.base_after_exemptions == 24_000


def test_state_tax_flat_result_carries_the_new_structure_fields():
    # The flat path is unchanged math-wise but now reports structure + marginal rate.
    r = state_tax("il", 50_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert r.rate_structure == "flat"
    assert r.marginal_rate == r.rate == Decimal("0.0495")


# ── G4 second tranche: real-state graduated goldens (two-pass verified data) ──
# One row per shipped test vector from the verified 2023 packs (verification
# pass 2026-07-24: every figure checked against the official state 2023
# instructions; every vector recomputed by hand AND through the engine by
# scripts/assemble_state_tax_blocks.py before the yaml was written). Rows tied
# to printed booklet tax-table rows / worked examples are noted in the packs.
GRADUATED_GOLDENS = [
    # (state, taxable_base, filing_status, exemptions_count, dependents_count,
    #  expected base_after_exemptions, expected tax)
    ('al', 2_000, 'single', 0, 0, 2_000, 70),
    ('al', 3_050, 'single', 0, 0, 3_050, 113),
    ('al', 23_350, 'married_filing_jointly', 0, 0, 23_350, 1_088),
    ('al', 50_000, 'head_of_household', 0, 0, 50_000, 2_460),
    ('al', 150_000, 'married_filing_separately', 0, 0, 150_000, 7_460),
    ('ar', 30_000, 'single', 0, 0, 27_660, 703),
    ('ar', 60_000, 'married_filing_jointly', 0, 0, 55_320, 2_003),
    ('ar', 12_000, 'single', 0, 0, 9_660, 87),
    ('ar', 20_000, 'head_of_household', 0, 0, 17_660, 328),
    ('ar', 91_940, 'married_filing_separately', 0, 0, 89_600, 3_614),
    ('ca', 150_000, 'single', 0, 0, 144_637, 10_104),
    ('ca', 800_000, 'married_filing_jointly', 0, 0, 789_274, 67_618),
    ('ca', 60_000, 'head_of_household', 0, 0, 49_274, 777),
    ('ca', 1_000_000, 'married_filing_separately', 0, 0, 994_637, 104_330),
    ('dc', 85_000, 'single', 0, 0, 71_150, 4_448),
    ('dc', 500_000, 'married_filing_jointly', 0, 0, 472_300, 40_213),
    ('dc', 60_000, 'married_filing_separately', 0, 0, 46_150, 2_600),
    ('dc', 45_000, 'head_of_household', 0, 0, 24_200, 1_252),
    ('dc', 1_200_000, 'single', 0, 0, 1_186_150, 111_536),
    ('de', 75_000, 'single', 0, 0, 71_750, 3_719),
    ('de', 130_000, 'married_filing_jointly', 0, 0, 123_500, 7_135),
    ('de', 30_000, 'married_filing_separately', 0, 0, 26_750, 1_098),
    ('de', 18_000, 'head_of_household', 0, 0, 14_750, 489),
    ('de', 4_000, 'single', 0, 0, 750, 0),
    ('ga', 13_225, 'single', 0, 0, 5_125, 138),
    ('ga', 92_378, 'married_filing_jointly', 0, 0, 77_878, 4_243),
    ('ga', 60_000, 'single', 0, 0, 51_900, 2_812),
    ('ga', 30_000, 'married_filing_separately', 0, 1, 19_750, 1_018),
    ('ga', 16_600, 'head_of_household', 0, 1, 5_500, 130),
    ('id', 60_000, 'single', 0, 0, 46_150, 2_416),
    ('id', 100_000, 'married_filing_jointly', 0, 0, 72_300, 3_673),
    ('id', 25_000, 'head_of_household', 0, 0, 4_200, 0),
    ('id', 18_589, 'single', 0, 0, 4_739, 15),
    ('id', 40_000, 'married_filing_separately', 0, 0, 26_150, 1_256),
    ('ks', 50_750, 'single', 1, 0, 45_000, 2_108),
    ('ks', 130_000, 'married_filing_jointly', 2, 2, 113_000, 5_526),
    ('ks', 40_000, 'head_of_household', 2, 1, 27_250, 1_108),
    ('ks', 20_000, 'married_filing_separately', 1, 0, 13_750, 426),
    ('ks', 10_000, 'married_filing_jointly', 2, 0, 0, 0),
    ('la', 16_125, 'single', 0, 0, 16_125, 275),
    ('la', 32_125, 'married_filing_jointly', 0, 0, 32_125, 545),
    ('la', 50_875, 'head_of_household', 0, 0, 50_875, 1_414),
    ('la', 11_125, 'single', 0, 2, 9_125, 86),
    ('la', 150_000, 'married_filing_jointly', 0, 2, 148_000, 4_961),
    ('md', 50_000, 'single', 0, 0, 50_000, 2_323),
    ('md', 140_000, 'single', 0, 0, 140_000, 6_735),
    ('md', 300_000, 'married_filing_separately', 0, 0, 300_000, 15_635),
    ('md', 200_000, 'married_filing_jointly', 0, 0, 200_000, 9_635),
    ('md', 350_000, 'head_of_household', 0, 0, 350_000, 17_948),
    ('me', 50_000, 'single', 1, 0, 31_450, 1_890),
    ('me', 160_000, 'married_filing_jointly', 2, 0, 122_900, 7_857),
    ('me', 30_000, 'head_of_household', 1, 0, 4_500, 261),
    ('me', 60_000, 'married_filing_separately', 1, 0, 41_450, 2_565),
    ('me', 30_800, 'single', 1, 0, 12_250, 711),
    ('mn', 150_000, 'single', 0, 0, 136_175, 9_217),
    ('mn', 130_000, 'married_filing_jointly', 0, 2, 92_750, 5_670),
    ('mn', 200_000, 'married_filing_separately', 0, 0, 186_175, 14_053),
    ('mn', 130_000, 'head_of_household', 0, 1, 104_400, 6_563),
    ('mo', 3_090, 'single', 0, 0, 3_090, 41),
    ('mo', 12_000, 'head_of_household', 0, 0, 12_000, 411),
    ('mo', 60_000, 'married_filing_jointly', 0, 0, 60_000, 2_787),
    ('mo', 1_000, 'married_filing_separately', 0, 0, 1_000, 0),
    ('ms', 50_000, 'single', 0, 0, 41_700, 1_585),
    ('ms', 100_000, 'married_filing_jointly', 0, 2, 80_400, 3_520),
    ('ms', 15_000, 'head_of_household', 0, 1, 2_100, 0),
    ('ms', 19_310, 'single', 0, 0, 11_010, 51),
    ('ms', 40_000, 'married_filing_separately', 0, 0, 31_700, 1_085),
    ('mt', 25_000, 'single', 0, 0, 25_000, 1_032),
    ('mt', 60_000, 'married_filing_jointly', 0, 0, 60_000, 3_394),
    ('mt', 12_000, 'head_of_household', 0, 0, 12_000, 284),
    ('mt', 15_500, 'married_filing_separately', 0, 0, 15_500, 449),
    ('mt', 3_000, 'single', 0, 0, 3_000, 30),
    ('nd', 30_000, 'single', 0, 0, 30_000, 0),
    ('nd', 90_375, 'married_filing_jointly', 0, 0, 90_375, 305),
    ('nd', 150_000, 'single', 0, 0, 150_000, 2_053),
    ('nd', 300_000, 'single', 0, 0, 300_000, 5_385),
    ('nd', 400_000, 'married_filing_jointly', 0, 0, 400_000, 7_029),
    ('nd', 275_000, 'head_of_household', 0, 0, 275_000, 4_328),
    ('nd', 200_000, 'married_filing_separately', 0, 0, 200_000, 3_515),
    ('ne', 60_000, 'single', 0, 0, 52_100, 2_506),
    ('ne', 120_000, 'married_filing_jointly', 0, 0, 104_200, 5_011),
    ('ne', 50_000, 'head_of_household', 0, 0, 38_400, 1_319),
    ('ne', 30_000, 'married_filing_separately', 0, 0, 22_100, 737),
    ('ne', 10_000, 'single', 0, 0, 2_100, 52),
    ('nj', 60_000, 'single', 1, 0, 59_000, 1_767),
    ('nj', 155_000, 'married_filing_jointly', 2, 2, 150_000, 5_513),
    ('nj', 77_500, 'head_of_household', 1, 1, 75_000, 1_470),
    ('nj', 40_000, 'married_filing_separately', 1, 0, 39_000, 683),
    ('nj', 1_200_000, 'single', 1, 0, 1_199_000, 95_966),
    ('ny', 50_000, 'single', 0, 0, 42_000, 2_145),
    ('ny', 100_000, 'married_filing_jointly', 0, 2, 81_950, 4_175),
    ('ny', 300_000, 'head_of_household', 0, 1, 287_800, 16_638),
    ('ny', 1_500_000, 'married_filing_separately', 0, 0, 1_492_000, 111_407),
    ('oh', 20_000, 'single', 0, 0, 20_000, 0),
    ('oh', 60_000, 'married_filing_jointly', 0, 0, 60_000, 934),
    ('oh', 110_000, 'single', 0, 0, 110_000, 2_402),
    ('oh', 200_000, 'head_of_household', 0, 0, 200_000, 5_774),
    ('ok', 50_000, 'single', 1, 0, 42_650, 1_837),
    ('ok', 10_000, 'married_filing_separately', 1, 0, 2_650, 16),
    ('ok', 20_000, 'head_of_household', 1, 1, 8_650, 103),
    ('ok', 130_000, 'married_filing_jointly', 2, 2, 113_300, 5_027),
    ('or', 80_710, 'married_filing_jointly', 0, 0, 75_500, 6_036),
    ('or', 152_605, 'single', 0, 0, 150_000, 13_128),
    ('or', 304_195, 'head_of_household', 0, 0, 300_000, 26_255),
    ('or', 10_605, 'married_filing_separately', 0, 0, 8_000, 459),
    ('ri', 60_000, 'single', 1, 0, 45_300, 1_699),
    ('ri', 95_000, 'married_filing_separately', 1, 0, 80_275, 3_079),
    ('ri', 150_000, 'married_filing_jointly', 2, 2, 111_150, 4_545),
    ('ri', 220_000, 'head_of_household', 1, 2, 190_850, 8_627),
    ('va', 60_000, 'single', 1, 0, 51_070, 2_679),
    ('va', 120_000, 'married_filing_jointly', 2, 2, 100_280, 5_509),
    ('va', 13_000, 'married_filing_separately', 1, 0, 4_070, 92),
    ('va', 40_000, 'head_of_household', 1, 1, 30_140, 1_476),
    ('va', 25_000, 'single', 1, 0, 16_070, 674),
    ('vt', 105_750, 'married_filing_jointly', 2, 0, 82_000, 2_947),
    ('vt', 261_850, 'single', 1, 0, 250_000, 16_659),
    ('vt', 125_100, 'head_of_household', 1, 2, 100_000, 4_622),
    ('vt', 131_850, 'married_filing_separately', 1, 0, 120_000, 6_970),
    ('vt', 41_850, 'single', 1, 0, 30_000, 1_005),
    ('wi', 150_000, 'single', 0, 0, 150_000, 7_577),
    ('wi', 500_000, 'married_filing_jointly', 0, 0, 500_000, 28_222),
    ('wi', 250_000, 'married_filing_separately', 0, 0, 250_000, 14_111),
    ('wi', 20_050, 'head_of_household', 0, 0, 20_050, 758),
    ('wv', 52_000, 'single', 1, 0, 50_000, 1_712),
    ('wv', 90_000, 'married_filing_jointly', 2, 2, 82_000, 3_310),
    ('wv', 35_000, 'married_filing_separately', 1, 1, 31_000, 1_143),
    ('wv', 20_000, 'head_of_household', 1, 1, 16_000, 425),
    ('wv', 11_000, 'single', 1, 0, 9_000, 212),]


@pytest.mark.parametrize(
    "code,base,status,n_ex,n_dep,expected_base_after,expected_tax",
    GRADUATED_GOLDENS,
    ids=[f"{r[0]}-{r[1]}-{r[2]}" for r in GRADUATED_GOLDENS],
)
def test_state_tax_graduated_golden(code, base, status, n_ex, n_dep, expected_base_after, expected_tax):
    r = state_tax(
        code, base, exemptions_count=n_ex, dependents_count=n_dep,
        filing_status=status, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.base_after_exemptions == expected_base_after
    assert r.tax == expected_tax
    assert r.rate_structure == "graduated"
    assert r.rate is None


def test_state_tax_credit_exemption_states_refuse_counts():
    # OR/NE/CA-style states give per-person CREDITS, not income exemptions —
    # the packs ship no 'personal' key and the engine refuses nonzero counts
    # (never a silent $0). ME ships 'personal' but its dependents get a CREDIT.
    with pytest.raises(ValueError, match="no 'personal' exemption"):
        state_tax("or", 50_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="no 'personal' exemption"):
        state_tax("ne", 50_000, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="no 'dependent' exemption"):
        state_tax("me", 50_000, exemptions_count=1, dependents_count=1, knowledge_dir=KNOWLEDGE_DIR)


def test_state_tax_oh_discloses_the_360_69_schedule_jump():
    # Ohio's published 2023 schedule is discontinuous ($360.69 at $26,050) —
    # marginal math can't reproduce it, so the pack's CRITICAL note (quoted in
    # the work) tells the caller exactly how the filed form differs.
    r = state_tax("oh", 60_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.tax == 934  # engine marginal math
    assert "360.69" in r.work and "BELOW the form's printed schedule" in r.work


def test_state_tax_ny_discloses_the_recapture_worksheet_mandate():
    # Above $107,650 NYAGI the filed form must use the benefit-recapture
    # worksheets — plain bracket math is WRONG there, and the work says so.
    r = state_tax("ny", 300_000, filing_status="head_of_household", dependents_count=1, knowledge_dir=KNOWLEDGE_DIR)
    assert "107,650" in r.work
    assert r.tax == 16_638


def test_state_tax_la_exemption_is_inside_the_zero_floor():
    # Louisiana's $4,500/$9,000 combined personal exemption-standard deduction
    # is BUILT INTO the zero-rate floor of the printed tables — exemptions_count
    # must be 0, and the head-of-household floor is the $9,000 one.
    r = state_tax("la", 16_125, knowledge_dir=KNOWLEDGE_DIR)
    assert r.base_after_exemptions == 16_125  # nothing subtracted off the top
    assert r.tax == 275
    hoh = state_tax("la", 50_875, filing_status="head_of_household", knowledge_dir=KNOWLEDGE_DIR)
    assert hoh.tax == 1_414
    with pytest.raises(ValueError, match="no 'personal' exemption"):
        state_tax("la", 16_125, exemptions_count=1, knowledge_dir=KNOWLEDGE_DIR)


# ── Cross-year state goldens (TY2024 / TY2025 cohorts) ──
# The 2023 GRADUATED_GOLDENS above cover the first cohort. These rows anchor the
# LATER years, and every one is auditable from the comment: flat-state rows are
# rate x base_after arithmetic (eight are exact .50 half-up ties), and the
# graduated rows are official worked examples or printed-table reproductions
# named in each pack's citation/notes. Rates move nearly every year — IN
# 3.15 -> 3.05 -> 3.00, MI's one-year 4.05 dip back to 4.25, KY 4.5 -> 4.0,
# GA 5.39 -> 5.19, LA/IA newly flat — so these rows are the year-to-year
# regression net for calc.state_tax's data-driven year lookup.
CROSS_YEAR_GOLDENS = [
    # (state, year, taxable_base, filing_status, exemptions_count, dependents_count,
    #  expected base_after_exemptions, expected tax)
    ('pa', 2024, 45_000, 'single', 0, 0, 45_000, 1_382),  # 45,000 x 3.07% = 1,381.50 -> 1,382 (.50 tie); PA has no SD/exemptions
    ('pa', 2025, 45_000, 'single', 0, 0, 45_000, 1_382),  # same rate 3.07% -> 1,382
    ('il', 2024, 51_000, 'single', 0, 0, 51_000, 2_525),  # 51,000 x 4.95% = 2,524.50 -> 2,525 (.50 tie)
    ('il', 2025, 51_000, 'single', 0, 0, 51_000, 2_525),  # rate held at 4.95% -> 2,525
    ('in', 2024, 50_000, 'single', 0, 0, 50_000, 1_525),  # 50,000 x 3.05% = 1,525 exactly
    ('in', 2025, 16_750, 'single', 0, 0, 16_750, 503),  # 16,750 x 3.00% = 502.50 -> 503 (.50 tie)
    ('mi', 2024, 72_600, 'single', 0, 0, 72_600, 3_086),  # 72,600 x 4.25% = 3,085.50 -> 3,086 (.50 tie)
    ('mi', 2025, 72_600, 'single', 0, 0, 72_600, 3_086),  # rate held 4.25% -> 3,086
    ('ky', 2024, 53_160, 'single', 0, 0, 50_000, 2_000),  # 53,160 - 3,160 one-per-return SD = 50,000 x 4% = 2,000
    ('az', 2024, 64_600, 'single', 0, 0, 50_000, 1_250),  # 64,600 - 14,600 federal-tracking SD = 50,000 x 2.5% = 1,250
    ('ut', 2023, 50_000, 'single', 0, 0, 50_000, 2_325),  # 50,000 x 4.65% = 2,325 (credit state: no SD/exemptions)
    ('ut', 2024, 50_000, 'single', 0, 0, 50_000, 2_275),  # 50,000 x 4.55% = 2,275
    ('ma', 2024, 54_400, 'single', 0, 0, 50_000, 2_500),  # 54,400 - 4,400 exemption = 50,000 x 5% = 2,500
    ('ga', 2024, 62_000, 'single', 0, 0, 50_000, 2_695),  # 62,000 - 12,000 SD = 50,000 x 5.39% = 2,695
    ('ga', 2025, 62_000, 'single', 0, 0, 50_000, 2_595),  # 62,000 - 12,000 SD = 50,000 x 5.19% = 2,595
    ('ia', 2025, 50_000, 'single', 0, 0, 50_000, 1_900),  # 50,000 x 3.8% flat (SF 2442) = 1,900
    ('la', 2025, 50_000, 'single', 0, 0, 37_500, 1_125),  # 50,000 - 12,500 SD = 37,500 x 3% = 1,125
    ('mt', 2024, 50_000, 'single', 0, 0, 50_000, 2_704),  # booklet's own worked example: 50,000 -> 2,704
    ('co', 2024, 30_850, 'single', 0, 0, 30_850, 1_311),  # reproduces the printed DR 0104 tax-table row
    ('nd', 2024, 100_000, 'single', 0, 0, 100_000, 1_031),  # 0%/1.95%/2.5% re-indexed schedule
    ('oh', 2024, 87_450, 'single', 0, 0, 87_450, 1_689),  # 0% floor to 26,050 then 2.75%: 1,688.50 -> 1,689 (.50 tie)
    ('wi', 2024, 29_380, 'single', 0, 0, 29_380, 1_171),  # re-indexed schedule: 1,170.50 -> 1,171 (.50 tie)
    ('vt', 2024, 96_850, 'married_filing_jointly', 0, 0, 82_000, 2_814),  # booklet example base 82,000 after 14,850 SD; exact math 2,813.625 -> 2,814 (printed 2,813, $1 constant divergence)
    ('ms', 2025, 50_000, 'single', 0, 0, 41_700, 1_395),  # 0% first 10,000 then 4.4% (HB 531 phase-in)
    ('nc', 2025, 53_350, 'married_filing_separately', 0, 0, 40_600, 1_726),  # 53,350 - 12,750 MFS SD = 40,600 x 4.25% = 1,725.50 -> 1,726 (.50 tie)
    ('az', 2025, 65_750, 'single', 0, 0, 50_000, 1_250),  # 65,750 - 15,750 OBBBA-tracking SD = 50,000 x 2.5% = 1,250
    ('co', 2025, 49_950, 'single', 0, 0, 49_950, 2_198),  # rate BACK to 4.4%: reproduces the printed 2025 table row $49,900-$50,000 -> $2,198
    ('ky', 2025, 103_270, 'married_filing_jointly', 0, 0, 100_000, 4_000),  # ONE $3,270 SD per return (never doubled) x 4% = 4,000
    ('ut', 2025, 45_100, 'single', 0, 0, 45_100, 2_030),  # HB 106 cut 4.55 -> 4.5%: 45,100 x 4.5% = 2,029.50 -> 2,030 (.50 tie); credit state, no SD
    ('ma', 2025, 60_000, 'head_of_household', 0, 2, 51_200, 2_560),  # 60,000 - 6,800 line 2a HoH exemption - 2 x 1,000 dependents = 51,200 x 5% = 2,560
]


@pytest.mark.parametrize(
    "code,year,base,status,n_ex,n_dep,expected_base_after,expected_tax",
    CROSS_YEAR_GOLDENS,
    ids=[f"{r[0]}-{r[1]}-{r[2]}" for r in CROSS_YEAR_GOLDENS],
)
def test_state_tax_cross_year_golden(
    code, year, base, status, n_ex, n_dep, expected_base_after, expected_tax
):
    r = state_tax(
        code, base, year=year, exemptions_count=n_ex, dependents_count=n_dep,
        filing_status=status, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.base_after_exemptions == expected_base_after
    assert r.tax == expected_tax
    # The op must report the year's OWN citation, never a neighbouring year's.
    assert str(year) in r.citation.source or str(year) in r.citation.url


def test_state_tax_rate_progression_across_years():
    # The scheduled cuts are real data, not copy-forward: assert the engine sees a
    # DIFFERENT rate per year for the states that legislated changes.
    def rate(code, year):
        return state_tax(code, 10_000, year=year, knowledge_dir=KNOWLEDGE_DIR).rate

    assert rate("in", 2023) > rate("in", 2024) > rate("in", 2025)      # 3.15 -> 3.05 -> 3.00
    assert rate("mi", 2023) < rate("mi", 2024) == rate("mi", 2025)     # 4.05 was one-year only
    assert rate("ky", 2023) > rate("ky", 2024)                          # 4.5 -> 4.0
    assert rate("ga", 2024) > rate("ga", 2025)                          # 5.39 -> 5.19 (HB 111)
    assert rate("ut", 2023) > rate("ut", 2024)                          # 4.65 -> 4.55 (SB 69)
    assert rate("pa", 2023) == rate("pa", 2024) == rate("pa", 2025)     # 3.07 unmoved since 2004


# ---------------------------------------------------------------------------
# IRA pro-rata + Roth conversion (Phase I, I1 — pitfall P-009)
#
# Every fixture below is either a printed Form 8606 line rule or a figure from
# the demo worked examples (demo numbers; evals scenario s runs the same
# fixtures). They are the acceptance criteria: if the engine disagrees with
# one, the engine is wrong (dev plan section 10) — none of them was bent to fit.
# ---------------------------------------------------------------------------


def test_ira_pro_rata_reproduces_the_polluted_pool_backdoor():
    # THE demo case (P-009, demo numbers): a $42,000 all-pretax traditional IRA
    # plus a $6,000 nondeductible contribution, converting $6,000. Form 8606
    # (2026 numbering, identical to 2025's): line 3 = 6,000 + 0; line 5 = 6,000
    # (the NUMERATOR); line 6 = 42,000 (what is left in the pool at Dec 31, AFTER
    # the conversion left it); line 8 = 6,000; line 9 = 6 + 7 + 8 = 48,000 (the
    # DENOMINATOR — the conversion is added back); line 10 = 0.125; line 11 =
    # 750 nontaxable; line 18 = 5,250 TAXABLE; line 14 = 5,250 basis carried.
    r = ira_pro_rata(
        dec31_total_value=42_000,
        amount_converted=6_000,
        nondeductible_contributions_this_year=6_000,
        year=2026,
    )
    assert r.taxable_conversion == 5_250
    assert r.nontaxable_conversion == 750
    assert r.basis_carryforward == 5_250
    assert r.basis_applied == 750
    assert (r.numerator, r.denominator) == (6_000, 48_000)
    assert r.nontaxable_ratio == Decimal("0.125")
    assert r.ratio_as_filed == Decimal("0.125")
    # At a 32% marginal rate that is $1,680 of tax.
    assert irs_round(Decimal(r.taxable_conversion) * Decimal("0.32")) == 1_680
    assert r.form_8606_lines["9"] == "$48,000"
    assert r.citation.source.startswith("IRC 408(d)(2)")


def test_ira_pro_rata_denominator_adds_the_conversion_back():
    # The single most-botched detail. Same $37,500 of total IRA money either way:
    # converting more moves dollars from line 6 to line 8 and leaves line 9 — and
    # therefore the ratio — completely unchanged.
    small = ira_pro_rata(30_000, 7_500, nondeductible_contributions_this_year=7_500, year=2026)
    large = ira_pro_rata(22_500, 15_000, nondeductible_contributions_this_year=7_500, year=2026)
    assert small.denominator == large.denominator == 37_500
    assert small.nontaxable_ratio == large.nontaxable_ratio == Decimal("0.2")
    # The nontaxable DOLLARS scale with the conversion, but the ratio never moves,
    # so a bigger conversion cannot dilute the pretax share.
    assert (small.nontaxable_conversion, small.taxable_conversion) == (1_500, 6_000)
    assert (large.nontaxable_conversion, large.taxable_conversion) == (3_000, 12_000)
    assert "ADDS THE CONVERSION BACK" in small.work


def test_ira_pro_rata_ten_year_backdoor_against_a_polluted_pool():
    # The demo's ten-year number: iterating the same $6,000 backdoor for ten
    # years against a $42,000 pretax pool totals ~$9,904 of tax at 32% that a
    # clean pool would never have owed. Each year's line 14 becomes the next
    # year's line 2, which is exactly how the basis crawls up and the
    # nontaxable share grows year by year.
    basis, taxable_total = 0, 0
    for _ in range(10):
        y = ira_pro_rata(
            dec31_total_value=42_000,
            amount_converted=6_000,
            nondeductible_contributions_this_year=6_000,
            nondeductible_basis_carryforward=basis,
            year=2026,
        )
        taxable_total += y.taxable_conversion
        basis = y.basis_carryforward
    assert taxable_total == 30_950                       # whole-dollar line 18s summed
    tax = Decimal(taxable_total) * Decimal("0.32")
    assert irs_round(tax) == 9_904
    # A clean pool over the same ten years owes nothing at all.
    clean = sum(
        ira_pro_rata(0, 6_000, nondeductible_contributions_this_year=6_000, year=2026).taxable_conversion
        for _ in range(10)
    )
    assert clean == 0


def test_ira_pro_rata_clean_pool_is_fully_nontaxable():
    # The whole point of the plan_to_roth_ira path: with nothing left in any
    # traditional IRA at Dec 31, line 9 == line 5 and the form's own cap ("If the
    # result is 1.000 or more, enter '1.000'") makes the conversion tax free.
    r = ira_pro_rata(0, 7_500, nondeductible_contributions_this_year=7_500, year=2026)
    assert r.ratio_as_filed == Decimal("1.000")
    assert r.taxable_conversion == 0
    assert r.nontaxable_conversion == 7_500
    assert r.basis_carryforward == 0


def test_ira_pro_rata_ratio_is_capped_at_one_when_basis_exceeds_the_pool():
    # Basis can exceed the pool after a market drop. The form caps line 10 at
    # 1.000, so the distribution is fully nontaxable and the unused basis stays on
    # line 14 — it never produces a negative taxable amount.
    r = ira_pro_rata(1_000, 4_000, nondeductible_basis_carryforward=10_000, year=2025)
    assert r.nontaxable_ratio == Decimal("1")
    assert r.ratio_as_filed == Decimal("1.000")
    assert (r.taxable_conversion, r.nontaxable_conversion) == (0, 4_000)
    assert r.basis_carryforward == 6_000                  # 10,000 - 4,000 applied


def test_ira_pro_rata_line_4_is_out_of_the_ratio_but_still_carries_forward():
    # Instructions, Line 4: contributions made Jan 1-Apr 15 of the FOLLOWING year
    # "aren't included in figuring the nontaxable part of any distributions you
    # received" — line 5 drops them — while line 14 = line 3 - line 13 keeps them
    # as basis for next year.
    with_late = ira_pro_rata(
        30_000, 7_500,
        nondeductible_contributions_this_year=7_500,
        contributions_made_after_year_end=7_500,
        year=2025,
    )
    assert with_late.numerator == 0                       # line 5 = 3 - 4 = 0
    assert with_late.taxable_conversion == 7_500          # nothing shelters it this year
    assert with_late.basis_carryforward == 7_500          # but the basis survives
    assert "aren't included in figuring the nontaxable part" in with_late.work


def test_ira_pro_rata_other_distributions_get_their_own_lines():
    # Line 7 money is pro-rated by the SAME ratio (line 12), lands on lines
    # 15a/15c, and carries the form's printed under-59-1/2 warning.
    r = ira_pro_rata(30_000, 7_500, other_distributions=2_500,
                     nondeductible_contributions_this_year=7_500, year=2025)
    assert r.denominator == 40_000                        # 30,000 + 2,500 + 7,500
    assert r.nontaxable_ratio == Decimal("0.1875")
    assert r.nontaxable_conversion == irs_round(Decimal("7500") * Decimal("0.1875"))   # 1,406
    assert r.nontaxable_other_distributions == irs_round(Decimal("2500") * Decimal("0.1875"))  # 469
    assert r.taxable_other_distributions == 2_500 - 469
    assert r.taxable_total == r.taxable_conversion + r.taxable_other_distributions
    assert "additional 10% tax on the amount on line 15c" in r.work


def test_ira_pro_rata_discloses_when_a_three_place_ratio_would_differ():
    # The form permits "a decimal rounded to at least 3 places"; this op divides
    # exactly, so it must say when a filer entering exactly 3 places would land on
    # a different line 11. 8,500/37,500 = 0.226666... vs 0.227 -> $3 apart.
    r = ira_pro_rata(30_000, 7_500, nondeductible_contributions_this_year=7_500,
                     nondeductible_basis_carryforward=1_000, year=2025)
    assert r.ratio_as_filed == Decimal("0.227")
    assert "Entering exactly 3 places instead" in r.work
    assert "$3 difference" in r.work


@pytest.mark.parametrize("year", [2019, 2020, 2021, 2022, 2023, 2024, 2025])
def test_ira_pro_rata_line_numbering_is_identical_on_every_read_revision(year):
    # Part I lines 1-14 and Part II lines 16-18 were read off each of these
    # blanks (f8606--<year>.pdf); only the wording moved. Same inputs must give
    # the same answer, and each year cites its OWN revision.
    r = ira_pro_rata(30_000, 7_500, nondeductible_contributions_this_year=7_500, year=year)
    assert (r.taxable_conversion, r.nontaxable_conversion, r.basis_carryforward) == (6_000, 1_500, 6_000)
    urls = [c.url for c in r.citations]
    assert f"https://www.irs.gov/pub/irs-prior/f8606--{year}.pdf" in urls
    assert "YEAR NOTE" not in r.work


def test_ira_pro_rata_unpublished_year_cites_the_newest_revision_it_read():
    # 2026's Form 8606 does not exist yet (irs.gov/pub/irs-prior/f8606--2026.pdf
    # is a 404), so the op must quote the 2025 revision AND say so rather than
    # inventing a citation URL.
    r = ira_pro_rata(30_000, 7_500, nondeductible_contributions_this_year=7_500, year=2026)
    urls = [c.url for c in r.citations]
    assert "https://www.irs.gov/pub/irs-prior/f8606--2025.pdf" in urls
    assert not any("f8606--2026" in u for u in urls)
    assert "YEAR NOTE" in r.work and "Re-verify" in r.work


def test_ira_pro_rata_refuses_pre_2019_revisions():
    # The instructions' Total Basis Chart proves the renumbering: a pre-2001 form
    # carries basis on line 12, not line 14.
    with pytest.raises(ValueError, match="renumber the lines"):
        ira_pro_rata(30_000, 7_500, year=2015)


def test_ira_pro_rata_refuses_a_year_with_no_distribution_and_no_conversion():
    # The form's own routing: "No -> Enter the amount from line 3 on line 14. Do
    # not complete the rest of Part I" — there is no ratio to compute.
    with pytest.raises(ValueError, match="nothing left the pool"):
        ira_pro_rata(30_000, nondeductible_contributions_this_year=7_500, year=2025)


def test_ira_pro_rata_input_validation():
    with pytest.raises(ValueError, match="must be >= 0"):
        ira_pro_rata(-1, 7_500, year=2025)
    with pytest.raises(ValueError, match="cannot exceed"):
        ira_pro_rata(30_000, 7_500, nondeductible_contributions_this_year=1_000,
                     contributions_made_after_year_end=2_000, year=2025)
    # Money strings and floats normalize like every other op.
    assert ira_pro_rata("30,000", "$7,500.00", nondeductible_contributions_this_year=7500.0,
                        year=2025).taxable_conversion == 6_000


def test_roth_conversion_plan_path_is_fully_taxable_and_skips_pro_rata():
    # THE demo case (P-009, demo numbers): a married couple filing jointly rolls
    # a $38,000 all-pretax old-plan balance DIRECTLY to a Roth IRA. Notice
    # 2008-30 A-1 makes the whole pretax amount includible; IRC 408(d)(2)
    # pro-rata never reaches it. 2026 joint figures: taxable income 203,800
    # sits in the 22% bracket whose top is 211,400 -> 7,600 of headroom, so
    # 30,400 spills into 24% (whose top, 403,550, leaves 161,750 after). MAGI
    # 236,000 -> 274,000 crosses the $250,000 IRC 1411 threshold: with $4,200 of
    # net investment income the NIIT is 3.8% x min(4,200, 24,000) = $160.
    r = roth_conversion(
        "plan_to_roth_ira", 38_000,
        taxable_income_before=203_800, magi_before=236_000,
        filing_status="married_filing_jointly", year=2026, net_investment_income=4_200,
        knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.taxable_amount == 38_000
    assert r.nontaxable_amount == 0
    assert r.pro_rata is None
    assert (r.marginal_rate_before, r.marginal_rate_after) == (Decimal("0.22"), Decimal("0.24"))
    assert r.bracket_top_before == 211_400
    assert r.headroom_before == 7_600
    assert r.headroom_after == 161_750
    assert r.spill_into_higher_brackets == 30_400
    assert [(s.rate, s.amount) for s in r.bracket_slices] == [(Decimal("0.22"), 7_600), (Decimal("0.24"), 30_400)]
    assert r.incremental_income_tax == 8_968              # 1,672 + 7,296
    assert (r.magi_before, r.magi_after) == (236_000, 274_000)
    assert r.niit_threshold == 250_000
    assert (r.niit_before, r.niit_after, r.niit_from_conversion) == (0, 160, 160)
    assert r.crosses_niit_threshold is True
    assert r.total_incremental_tax == 9_128
    assert "PRO-RATA DOES NOT APPLY" in r.work
    assert "https://www.irs.gov/pub/irs-drop/n-08-30.pdf" == r.citation.url


def test_roth_conversion_plan_path_leaves_future_backdoors_untaxed():
    # The whole reason the plan path exists. Rolling the old plan straight to a
    # Roth IRA never touches Form 8606 line 6, so a later $6,000 backdoor against
    # the resulting CLEAN pool is fully non-taxable — the same $6,000 against the
    # polluted $42,000 pool would have been $5,250 of income (demo: MAGI 262,000).
    clean = roth_conversion(
        "traditional_ira_to_roth", 6_000,
        taxable_income_before=245_900, magi_before=262_000,
        filing_status="single", year=2026,
        dec31_total_value=0, nondeductible_contributions_this_year=6_000,
        net_investment_income=6_400, knowledge_dir=KNOWLEDGE_DIR,
    )
    assert clean.taxable_amount == 0
    assert clean.nontaxable_amount == 6_000
    assert clean.pro_rata is not None and clean.pro_rata.ratio_as_filed == Decimal("1.000")
    assert clean.incremental_income_tax == 0
    assert clean.niit_from_conversion == 0                 # MAGI does not move at all
    assert clean.magi_after == clean.magi_before == 262_000


def test_roth_conversion_ira_path_delegates_to_ira_pro_rata():
    # Same polluted pool, priced through the conversion op: taxable 5,250 and, in
    # the 32% bracket with 10,325 of headroom, exactly $1,680 of federal tax.
    r = roth_conversion(
        "traditional_ira_to_roth", 6_000,
        taxable_income_before=245_900, magi_before=262_000,
        filing_status="single", year=2026,
        dec31_total_value=42_000, nondeductible_contributions_this_year=6_000,
        knowledge_dir=KNOWLEDGE_DIR,
    )
    assert r.taxable_amount == 5_250
    assert r.nontaxable_amount == 750
    assert r.pro_rata is not None
    assert r.pro_rata.basis_carryforward == 5_250
    assert r.pro_rata.denominator == 48_000
    assert r.incremental_income_tax == 1_680
    assert r.spill_into_higher_brackets == 0
    # No spill: the conversion stays inside the 32% bracket (top 256,225).
    assert r.marginal_rate_before == r.marginal_rate_after == Decimal("0.32")
    assert r.headroom_after == 5_075                        # 256,225 - 251,150
    assert r.citation.source.startswith("IRC 408(d)(2)")
    assert "IRC 408(d)(2) pro-rata" in r.pro_rata.work


def test_roth_conversion_refuses_to_conflate_the_two_paths():
    # The op exists to stop this exact confusion, so it fails closed in BOTH
    # directions rather than quietly ignoring the wrong-path arguments.
    with pytest.raises(ValueError, match="unknown source"):
        roth_conversion("rollover", 10_000, 100_000, 100_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="conflation this op exists to prevent"):
        roth_conversion("plan_to_roth_ira", 10_000, 100_000, 100_000, year=2026,
                        dec31_total_value=50_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="needs dec31_total_value"):
        roth_conversion("traditional_ira_to_roth", 10_000, 100_000, 100_000, year=2026,
                        knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="applies only to source='plan_to_roth_ira'"):
        roth_conversion("traditional_ira_to_roth", 10_000, 100_000, 100_000, year=2026,
                        dec31_total_value=0, plan_after_tax_basis=1_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="exceeds the amount rolled over"):
        roth_conversion("plan_to_roth_ira", 10_000, 100_000, 100_000, year=2026,
                        plan_after_tax_basis=11_000, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="amount must be > 0"):
        roth_conversion("plan_to_roth_ira", 0, 100_000, 100_000, year=2026, knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(ValueError, match="unknown filing_status"):
        roth_conversion("plan_to_roth_ira", 1_000, 100_000, 100_000, filing_status="mfj",
                        year=2026, knowledge_dir=KNOWLEDGE_DIR)


def test_roth_conversion_plan_after_tax_basis_comes_off_the_top():
    # A plan holding after-tax money: box 5 of the 1099-R is the after-tax slice
    # the PLAN allocated to this rollover (Notice 2014-54 section III/IV), and only
    # the rest is includible. This is NOT the IRA ratio — no pool is consulted.
    r = roth_conversion("plan_to_roth_ira", 38_000, 203_800, 236_000,
                        filing_status="married_filing_jointly", year=2026, plan_after_tax_basis=9_500,
                        knowledge_dir=KNOWLEDGE_DIR)
    assert (r.taxable_amount, r.nontaxable_amount) == (28_500, 9_500)
    assert r.pro_rata is None
    assert r.magi_after == 236_000 + 28_500               # only the taxable part enters AGI
    assert "1099-R" in r.work


def test_roth_conversion_spill_is_split_bracket_by_bracket():
    # A conversion big enough to cross two bracket walls: the slices must sum to
    # the rate schedule's own delta, and the spill must be everything above the
    # starting bracket's top.
    r = roth_conversion("plan_to_roth_ira", 300_000, 203_800, 236_000,
                        filing_status="married_filing_jointly", year=2026, net_investment_income=50_000,
                        knowledge_dir=KNOWLEDGE_DIR)
    assert [(s.rate, s.amount) for s in r.bracket_slices] == [
        (Decimal("0.22"), 7_600),       # to the top of the joint 22% bracket (211,400)
        (Decimal("0.24"), 192_150),     # 211,400 -> 403,550
        (Decimal("0.32"), 100_250),     # 403,550 -> 503,800
    ]
    assert sum(s.amount for s in r.bracket_slices) == 300_000
    assert r.spill_into_higher_brackets == 300_000 - 7_600
    assert r.marginal_rate_after == Decimal("0.32")
    assert irs_round(sum(s.tax for s in r.bracket_slices)) == r.incremental_income_tax
    # Independent check against the shipped rate schedule.
    before = tax_from_taxable_income(203_800, "married_filing_jointly", 2026, knowledge_dir=KNOWLEDGE_DIR)
    after = tax_from_taxable_income(503_800, "married_filing_jointly", 2026, knowledge_dir=KNOWLEDGE_DIR)
    assert after.tax - before.tax == r.incremental_income_tax


def test_roth_conversion_top_bracket_has_no_headroom_to_report():
    r = roth_conversion("plan_to_roth_ira", 50_000, 700_000, 720_000,
                        filing_status="single", year=2026, knowledge_dir=KNOWLEDGE_DIR)
    assert r.bracket_top_before is None
    assert r.headroom_before is None and r.headroom_after is None
    assert r.spill_into_higher_brackets == 0
    assert "the TOP bracket" in r.work


def test_roth_conversion_income_is_never_itself_net_investment_income():
    # IRC 1411(c)(5): a distribution from a 401(a)/403(a)/403(b)/408/408A/457(b)
    # plan is excluded from net investment income. So a filer with NO other
    # investment income pays $0 of NIIT on any size conversion — the 3.8% only
    # ever bites the OTHER income the higher MAGI drags over the threshold.
    none = roth_conversion("plan_to_roth_ira", 500_000, 203_800, 236_000,
                           filing_status="married_filing_jointly", year=2026, net_investment_income=0,
                           knowledge_dir=KNOWLEDGE_DIR)
    assert none.magi_after == 736_000 and none.crosses_niit_threshold is True
    assert (none.niit_before, none.niit_after, none.niit_from_conversion) == (0, 0, 0)
    some = roth_conversion("plan_to_roth_ira", 500_000, 203_800, 236_000,
                           filing_status="married_filing_jointly", year=2026, net_investment_income=4_200,
                           knowledge_dir=KNOWLEDGE_DIR)
    assert some.niit_from_conversion == irs_round(Decimal("4200") * Decimal("0.038"))   # 160
    assert "1411(c)(5)" in some.work
    assert any("/s1411/" in c.url for c in some.citations)


def test_roth_conversion_work_carries_the_withholding_and_irreversibility_warnings():
    plan = roth_conversion("plan_to_roth_ira", 38_000, 203_800, 236_000,
                           filing_status="married_filing_jointly", year=2026, knowledge_dir=KNOWLEDGE_DIR)
    ira = roth_conversion("traditional_ira_to_roth", 6_000, 245_900, 262_000,
                          filing_status="single", year=2026, dec31_total_value=42_000,
                          nondeductible_contributions_this_year=6_000, knowledge_dir=KNOWLEDGE_DIR)
    for r in (plan, ira):
        assert "WITHHOLDING — PAY FROM OUTSIDE FUNDS" in r.work
        assert "including an amount equal to the tax withheld" in r.work
        assert "No recharacterizations of conversions made in 2018 or later" in r.work
        assert "5-year clock" in r.work
        assert any("p590a" in c.url for c in r.citations)
    # Each path names its OWN withholding regime, from its own authority.
    assert "20% mandatory withholding" in plan.work and "60-day (indirect) rollover" in plan.work
    assert "10% rate on nonperiodic payments" in ira.work and "LINE 7" in ira.work


def test_roth_conversion_mfj_uses_the_joint_schedule_and_the_250k_niit_threshold():
    r = roth_conversion("plan_to_roth_ira", 60_000, 158_000, 210_000,
                        filing_status="married_filing_jointly", year=2026,
                        net_investment_income=20_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.niit_threshold == 250_000                     # Form 8960 groups MFJ at 250,000
    assert r.magi_after == 270_000
    assert r.crosses_niit_threshold is True
    assert r.niit_from_conversion == irs_round(Decimal("20000") * Decimal("0.038"))   # 760
    # The joint bracket is wider than single's, so the same taxable income sits lower.
    single = roth_conversion("plan_to_roth_ira", 60_000, 158_000, 210_000,
                             filing_status="single", year=2026, net_investment_income=20_000,
                             knowledge_dir=KNOWLEDGE_DIR)
    assert r.marginal_rate_before < single.marginal_rate_before
    assert single.niit_threshold == 200_000                # the single-filer IRC 1411 threshold


def test_roth_conversion_qss_alias_resolves_like_the_neighbouring_ops():
    # Form 8960 buckets qualifying surviving spouse WITH MFJ at $250,000 while the
    # rate schedules have no QSS column — _resolve_filing_status maps it to MFJ and
    # the work says so, exactly as marginal_dollar_savings does.
    r = roth_conversion("plan_to_roth_ira", 38_000, 203_800, 240_000,
                        filing_status="qualifying_surviving_spouse", year=2026,
                        net_investment_income=4_200, knowledge_dir=KNOWLEDGE_DIR)
    assert r.niit_threshold == 250_000
    assert "married-filing-jointly column" in r.work


# ---------------------------------------------------------------------------
# hsa_deduction (Phase I, I2) — Form 8889 / IRC 223
#
# The three numeric fixtures below are the IRS's OWN worked examples from
# Publication 969 (2025), reproduced to the cent. Rule from DEV_PLAN section 10:
# if the implementation disagrees with a published row, the implementation is
# wrong.
# ---------------------------------------------------------------------------


def test_hsa_deduction_reproduces_pub969_last_month_rule_example_1():
    # Pub 969 (2025), Example 1: "You, age 53, become an eligible individual on
    # December 1, 2025. You have family HDHP coverage on that date. Under the
    # last-month rule, you contribute $8,550 to your HSA." The published
    # worksheet: -0- for January-November, $8,550.00 for December, total
    # $8,550.00, "Limitation. Divide the total by 12  $712.50".
    r = hsa_deduction(monthly_coverage=["none"] * 11 + ["family"], year=2025,
                      personal_contributions=8_550, knowledge_dir=KNOWLEDGE_DIR)
    assert r.prorated_limit == Decimal("712.50")
    assert r.annual_limit_exact == Decimal("8550")      # the greater of the two, per Pub 969
    assert r.limit_basis == "last_month_rule" and r.last_month_rule_applied is True
    assert r.months_eligible == 1
    assert r.deduction == 8_550 and r.excess_personal_contributions == 0
    # "You would include $7,837.50 ($8,550.00 - $712.50) in your gross income on
    # your 2026 tax return. Also, a 10% additional tax applies to this amount."
    assert r.at_risk_if_testing_period_fails == irs_round(Decimal("7837.50"))
    failed = hsa_deduction(monthly_coverage=["none"] * 11 + ["family"], year=2025,
                           personal_contributions=8_550, testing_period_failed=True,
                           knowledge_dir=KNOWLEDGE_DIR)
    assert failed.form_8889_lines["18"] == "$7,837.50"
    assert failed.form_8889_lines["20"] == "$7,837.50"
    assert failed.form_8889_lines["21"] == "$783.75"     # 10% of the inclusion
    assert failed.recapture_additional_tax == irs_round(Decimal("783.75"))


def test_hsa_deduction_reproduces_pub969_last_month_rule_example_2():
    # Pub 969 (2025), Example 2: self-only from January 1, family from
    # November 1, $8,550 contributed. Published worksheet: $4,300.00 for
    # January-October, $8,550.00 for November and December, "Total for all
    # months $60,100.00", "Limitation. Divide the total by 12  $5,008.33",
    # and the inclusion "$3,541.67".
    r = hsa_deduction(monthly_coverage=["self_only"] * 10 + ["family"] * 2, year=2025,
                      personal_contributions=8_550, testing_period_failed=True,
                      knowledge_dir=KNOWLEDGE_DIR)
    assert r.monthly_limits[:10] == ["$4,300.00"] * 10
    assert r.monthly_limits[10:] == ["$8,550.00"] * 2
    assert r.prorated_limit == Decimal("5008.33")
    assert "$60,100.00" in r.work                       # the published "Total for all months"
    assert r.annual_limit_exact == Decimal("8550")
    assert r.form_8889_lines["18"] == "$3,541.67"
    # Eligible all 12 months, so the DEDUCTION is unaffected — only the extra
    # room the last-month rule bought is at risk.
    assert r.months_eligible == 12 and r.deduction == 8_550


def test_hsa_deduction_reproduces_pub969_medicare_proration_example():
    # Pub 969 (2025): "You turned age 65 in July 2025 and enrolled in Medicare.
    # You had an HDHP with self-only coverage and are eligible for an additional
    # contribution of $1,000. Your contribution limit is $2,650 ($5,300 x 6 / 12)."
    r = hsa_deduction(monthly_coverage=["self_only"] * 12, year=2025, age_55_plus=True,
                      medicare_start_month=7, personal_contributions=2_650,
                      knowledge_dir=KNOWLEDGE_DIR)
    assert r.monthly_limits[:6] == ["$5,300.00"] * 6    # $4,300 tier + the $1,000 catch-up
    assert r.monthly_limits[6:] == ["$0.00"] * 6        # IRC 223(b)(7)
    assert r.prorated_limit == Decimal("2650.00") and r.annual_limit == 2_650
    assert r.months_eligible == 6 and r.deduction == 2_650
    assert r.catch_up_on_line == "3" and r.catch_up_amount == 500
    # Medicare kills December, so there is no last-month rule and no testing period.
    assert r.last_month_rule_applied is False and r.testing_period is None
    assert "223(b)(7)" in r.work and "RETROACTIVE" in r.work


def test_hsa_deduction_prorates_month_by_month_and_december_decides():
    # IRC 223(b)(1)-(2): the limit is the SUM OF MONTHLY LIMITATIONS, each 1/12
    # of the tier amount for the coverage held on the FIRST DAY of the month.
    # Six months of 2026 self-only coverage is $4,400 x 6/12 = $2,200 — but only
    # while December is NOT one of them. The same six months moved to the end of
    # the year hand the filer the whole $4,400 under 223(b)(8)(A).
    first_half = hsa_deduction(monthly_coverage=["self_only"] * 6 + ["none"] * 6, year=2026,
                               personal_contributions=4_400, knowledge_dir=KNOWLEDGE_DIR)
    assert first_half.prorated_limit == Decimal("2200.00")
    assert first_half.annual_limit == 2_200 and first_half.limit_basis == "monthly_proration"
    assert first_half.last_month_rule_applied is False and first_half.testing_period is None
    assert first_half.deduction == 2_200
    assert first_half.excess_personal_contributions == 2_200      # the other half is excess
    assert first_half.excise_per_year == irs_round(Decimal("2200") * Decimal("0.06"))   # 132

    second_half = hsa_deduction("self_only", months_eligible=6, year=2026,
                                personal_contributions=4_400, knowledge_dir=KNOWLEDGE_DIR)
    assert second_half.prorated_limit == Decimal("2200.00")       # the same six months
    assert second_half.annual_limit == 4_400                      # but December is covered
    assert second_half.limit_basis == "last_month_rule"
    assert second_half.deduction == 4_400 and second_half.excess_personal_contributions == 0


def test_hsa_deduction_last_month_rule_makes_the_testing_period_visible():
    r = hsa_deduction("family", months_eligible=1, year=2026,
                      personal_contributions=8_750, knowledge_dir=KNOWLEDGE_DIR)
    assert r.testing_period == {
        "begins": "December 1, 2026",
        "ends": "December 31, 2027",
        "length_months": "13",
        "authority": "IRC 223(b)(8)(B)(iii)",
        "failure_cost": r.testing_period["failure_cost"],
    }
    assert "13 months" in r.work and "December 1, 2026 through December 31, 2027" in r.work
    assert "10 percent of the amount of such increase" in r.work
    # The safe alternative is stated, not implied.
    assert "Contributing no more than $729.17" in r.work
    assert r.at_risk_if_testing_period_fails == irs_round(Decimal("8750") - Decimal("729.17"))
    assert any("/s223/" in c.url for c in r.citations)


def test_hsa_deduction_employer_money_reduces_the_deduction_it_is_not_a_second_one():
    # The most common HSA filing error: W-2 box 12 code W deducted AGAIN on
    # Schedule 1. i8889 line 9 is "Employer contributions (including employee
    # payroll contributions through a cafeteria plan)"; line 2 excludes them.
    same_dollars_all_payroll = hsa_deduction("self_only", year=2026, employer_contributions=4_400,
                                             knowledge_dir=KNOWLEDGE_DIR)
    same_dollars_all_direct = hsa_deduction("self_only", year=2026, personal_contributions=4_400,
                                            knowledge_dir=KNOWLEDGE_DIR)
    assert same_dollars_all_payroll.deduction == 0        # already out of box 1 — nothing left to deduct
    assert same_dollars_all_direct.deduction == 4_400
    assert same_dollars_all_payroll.employer_contributions_excluded == 4_400
    # Neither is an excess: the limit is the same $4,400 either way.
    assert same_dollars_all_payroll.excess_employer_contributions == 0
    assert same_dollars_all_direct.excess_personal_contributions == 0

    mixed = hsa_deduction("self_only", year=2026, personal_contributions=2_000,
                          employer_contributions=3_000, knowledge_dir=KNOWLEDGE_DIR)
    assert mixed.form_8889_lines["12"] == "$1,400.00"     # 4,400 - 3,000
    assert mixed.deduction == 1_400                       # min(line 2 2,000, line 12 1,400)
    assert mixed.excess_personal_contributions == 600     # line 2 - line 13
    for r in (same_dollars_all_payroll, mixed):
        assert "THE DOUBLE-COUNT TRAP" in r.work
        assert "box 12 code W" in r.work
        assert "not included on line 2" in r.work


def test_hsa_line_2_counts_the_year_the_money_is_for_not_the_day_it_was_paid():
    """Form 5498-SA counts by the day of payment, Form 8889 by the year the money is for.

    Instructions for Form 8889 (2025), Line 2: "Also, include amounts contributed for 2025 made in 2026 by the
    unextended deadline for filing your 2025 federal income tax return, April 15, 2026." Instructions for Forms
    1099-SA and 5498-SA (2025), Box 2: "Include any contribution made in 2025 for 2024."
    """
    # (who paid, the year it was paid, the year it is for, dollars), by hand; self-only all year, limit 4,300.
    paid = [("self", 2025, 2024, 500), ("self", 2025, 2025, 900), ("self", 2026, 2025, 700),
            ("payroll", 2025, 2025, 1_200), ("employer", 2025, 2024, 150), ("employer", 2026, 2025, 250)]

    def total(who=None, made=None, meant=None):
        return sum(n for w, m, f, n in paid if (who is None or w in who) and made in (None, m) and meant in (None, f))

    box_2, box_3, code_w = total(made=2025), total(made=2026), total(("payroll", "employer"), made=2025)
    assert (box_2, box_3, code_w) == (2_750, 950, 1_350)
    # The Employer Contribution Worksheet: code W, less what was for 2024, plus what was paid in 2026 for 2025.
    line_9 = code_w - total(("employer",), 2025, 2024) + total(("employer",), 2026, 2025)
    assert line_9 == 1_450
    # The rule of the texts: box 2, less what it holds for 2024 (by anyone), plus box 3, less the employer's part.
    line_2 = box_2 - total(made=2025, meant=2024) + box_3 - line_9
    assert line_2 == 1_600 == total(("self",), meant=2025)

    r = hsa_deduction("self_only", year=2025, personal_contributions=line_2, employer_contributions=line_9,
                      knowledge_dir=KNOWLEDGE_DIR)
    assert (r.form_8889_lines["2"], r.form_8889_lines["9"]) == ("$1,600.00", "$1,450.00")
    assert r.deduction == 1_600 and r.form_8889_lines["12"] == "$2,850.00"        # 4,300 - 1,450
    # What the texts said before, box 2 less code W, deducts the $500 of 2024 again and leaves out the $700.
    assert box_2 - code_w == 1_400

    for step in ("line 2 = box 2", "less the part of box 2 paid this year for last year", "plus box 3",
                 "less the employer's part for this year (line 9)", "less any qualified HSA funding distribution"):
        assert step in r.work, step
    assert "less the code-W amount" not in r.work
    # Its work names no year of its own: "made in 2025 for 2024" stood in the work of a 2026 return.
    for year in (2025, 2026):
        work = hsa_deduction("self_only", year=year, knowledge_dir=KNOWLEDGE_DIR).work
        said = work[work.index("LINE 2 IS NOT FORM 5498-SA BOX 2"):work.index("So line 2 = box 2")]
        assert "also when it was for the year before" in said and "20" not in said, year
    assert "Employer Contribution Worksheet" in r.work
    assert "amounts contributed for 2025 made in 2026" in next(c.source for c in r.citations if "i8889" in (c.url or ""))
    # The input that the worksheet moves says so where it is described.
    said = HsaDeductionResult.model_fields["employer_contributions_excluded"].description
    assert "Employer Contribution Worksheet" in said


def test_hsa_deduction_refuses_a_general_purpose_fsa_and_names_the_spouses():
    """P-010: the FSA that silently disqualifies an HSA, including a SPOUSE's.

    Nothing on Form 8889's printed face asks about an FSA — line 1 asks only for
    the HDHP coverage tier — so a filer with a disqualifying general-purpose FSA
    fills the form out "correctly" and still owes the IRC 4973 6%-per-year excise
    on every dollar contributed for a disqualified month. The op refuses rather
    than returning a confidently wrong limit, because only the caller knows which
    months overlapped.
    """
    with pytest.raises(ValueError) as e:
        hsa_deduction("family", year=2026, health_fsa="general_purpose", knowledge_dir=KNOWLEDGE_DIR)
    msg = str(e.value)
    assert "Rev. Rul. 2004-45" in msg
    assert "sponsored by the employer of the individual's SPOUSE" in msg
    assert "monthly_coverage" in msg and "months_eligible" in msg      # the fix, not just the law
    assert "223(c)(1)(B)(iii)" in msg                                   # the grace-period carve-out
    # The two arrangements that do NOT disqualify are accepted and said so.
    for kind, situation in (("limited_purpose", "Situation 2"), ("post_deductible", "Situation 4")):
        ok = hsa_deduction("family", year=2026, health_fsa=kind, knowledge_dir=KNOWLEDGE_DIR)
        assert ok.annual_limit == 8_750
        assert f"Rev. Rul. 2004-45 {situation} holds does NOT disqualify" in ok.work
    # Even with no FSA at all the gate is stated — it is the silent disqualifier.
    plain = hsa_deduction("family", year=2026, knowledge_dir=KNOWLEDGE_DIR)
    assert "OTHER-COVERAGE GATE" in plain.work and "SPOUSE" in plain.work
    assert any("rr-04-45" in c.url for c in plain.citations)


def test_hsa_deduction_catch_up_is_per_person_and_picks_its_own_line():
    # i8889 Line 3 note: a married filer with family coverage AT ANY TIME in the
    # year figures the additional contribution amount on LINE 7, never line 3 —
    # because 223(b)(5)(B) divides the family limit "without regard to any
    # additional contribution amount under paragraph (3)".
    single = hsa_deduction("self_only", year=2026, age_55_plus=True,
                           personal_contributions=5_400, knowledge_dir=KNOWLEDGE_DIR)
    assert single.catch_up_on_line == "3" and single.catch_up_amount == 1_000
    assert single.annual_limit == 5_400 and single.deduction == 5_400
    assert single.form_8889_lines["7"] == "$0.00"

    married = hsa_deduction("family", year=2026, age_55_plus=True, married=True,
                            personal_contributions=9_750, knowledge_dir=KNOWLEDGE_DIR)
    assert married.catch_up_on_line == "7" and married.catch_up_amount == 1_000
    assert married.form_8889_lines["3"] == "$8,750.00" and married.form_8889_lines["7"] == "$1,000.00"
    assert married.form_8889_lines["8"] == "$9,750.00" and married.deduction == 9_750
    # $1,000 is statutory (IRC 223(b)(3)(B) "2009 and thereafter"), per PERSON,
    # and a couple needs two accounts to take it twice.
    assert "223(b)(3)(B)" in married.work and "TWO HSAs" in married.work
    assert "$10,750" in married.work and "You can't have a joint HSA" in married.work


def test_hsa_deduction_splits_one_family_limit_between_two_hsas():
    # IRC 223(b)(5)(B)(ii): the family limit "shall be divided equally between
    # them unless they agree on a different division".
    equal = hsa_deduction("family", year=2026, age_55_plus=True, married=True,
                          spouse_has_separate_hsa=True, personal_contributions=5_375,
                          knowledge_dir=KNOWLEDGE_DIR)
    assert equal.form_8889_lines["5"] == "$8,750.00" and equal.form_8889_lines["6"] == "$4,375.00"
    assert equal.form_8889_lines["7"] == "$1,000.00"      # NOT halved — 223(b)(5)(B) excludes it
    assert equal.form_8889_lines["8"] == "$5,375.00" and equal.deduction == 5_375

    agreed = hsa_deduction("family", year=2026, age_55_plus=True, married=True,
                           spouse_has_separate_hsa=True, your_share_of_family_limit=8_750,
                           personal_contributions=9_750, knowledge_dir=KNOWLEDGE_DIR)
    assert agreed.form_8889_lines["6"] == "$8,750.00" and agreed.deduction == 9_750
    assert "split by agreement" in agreed.work

    # A spouse with no HSA of their own takes no share.
    sole = hsa_deduction("family", year=2026, married=True, personal_contributions=8_750,
                         knowledge_dir=KNOWLEDGE_DIR)
    assert sole.deduction == 8_750 and "the spouse has no separate HSA" in sole.work


def test_hsa_deduction_recapture_is_measured_against_the_redetermined_limit():
    # i8889 line 18 is "the excess of the amount contributed over the
    # REDETERMINED amount" — and the redetermination has to run the whole
    # chain, not just line 3: the spouse split and the line 7 catch-up (whose
    # month count drops back to the real family months) both move with it.
    r = hsa_deduction(monthly_coverage=["none"] * 6 + ["self_only"] * 3 + ["family"] * 3,
                      year=2026, age_55_plus=True, married=True, spouse_has_separate_hsa=True,
                      personal_contributions=3_000, employer_contributions=2_000,
                      testing_period_failed=True, knowledge_dir=KNOWLEDGE_DIR)
    # Chart: 6 x $0 + 3 x $4,400 + 3 x $8,750 = $39,450 / 12 = $3,287.50.
    assert r.prorated_limit == Decimal("3287.50")
    # Filed chain: line 3 $8,750 -> line 6 $4,375 + line 7 $1,000 (12/12 under
    # 223(b)(8)(A)(ii), December being family) = line 8 $5,375.
    assert r.form_8889_lines["8"] == "$5,375.00"
    # Redetermined chain: $3,287.50 / 2 = $1,643.75 + $1,000 x 3/12 = $1,893.75.
    # Contributed $3,000 + $2,000 = $5,000 -> $3,106.25 recaptured.
    assert r.form_8889_lines["18"] == "$3,106.25"
    assert r.recapture_income == irs_round(Decimal("3106.25"))
    assert r.recapture_additional_tax == irs_round(Decimal("310.625"))
    # A flag with nothing at risk recaptures nothing, and says so.
    none_at_risk = hsa_deduction("family", year=2026, personal_contributions=8_750,
                                 testing_period_failed=True, knowledge_dir=KNOWLEDGE_DIR)
    assert none_at_risk.recapture_income == 0
    assert "TESTING-PERIOD FLAG WITH NOTHING AT RISK" in none_at_risk.work


def test_hsa_deduction_excess_contributions_carry_the_6_percent_excise():
    # IRC 4973(a): 6% "for each taxable year", on BOTH kinds of excess.
    mine = hsa_deduction("self_only", year=2026, personal_contributions=6_000,
                         knowledge_dir=KNOWLEDGE_DIR)
    assert mine.deduction == 4_400 and mine.excess_personal_contributions == 1_600
    assert mine.excise_per_year == 96                      # 6% of 1,600

    theirs = hsa_deduction("self_only", year=2026, employer_contributions=6_000,
                           knowledge_dir=KNOWLEDGE_DIR)
    assert theirs.deduction == 0 and theirs.excess_employer_contributions == 1_600
    assert theirs.excise_per_year == 96
    assert 'report it as "Other income"' in theirs.work

    # The line 10 funding distribution comes off the line 8 limitation FIRST
    # when the employer excess is measured (i8889, Excess Employer Contributions).
    both = hsa_deduction("self_only", year=2026, employer_contributions=4_000,
                         qualified_hsa_funding_distribution=1_000, knowledge_dir=KNOWLEDGE_DIR)
    assert both.excess_employer_contributions == 600       # 4,000 over (4,400 - 1,000)

    for r in (mine, theirs, both):
        if r.excise_per_year:
            assert "IRC 4973(a) charges 6%" in r.work
            assert "due date INCLUDING extensions" in r.work
            assert "301.9100-2" in r.work
            assert "Form 5329 Part VII" in r.work


def test_hsa_deduction_fica_saving_is_never_765_percent_above_the_wage_base():
    # The repo's own correction, applied here at the use site: a cafeteria-plan
    # dollar avoids the FULL 7.65% only BELOW the social security wage base.
    # 2026 pack: wage base $184,500, Additional Medicare withholding at $200,000.
    low = hsa_deduction("self_only", year=2026, personal_contributions=4_400,
                        wages=90_000, knowledge_dir=KNOWLEDGE_DIR)
    mid = hsa_deduction("self_only", year=2026, personal_contributions=4_400,
                        wages=190_000, knowledge_dir=KNOWLEDGE_DIR)
    high = hsa_deduction("self_only", year=2026, personal_contributions=4_400,
                         wages=300_000, knowledge_dir=KNOWLEDGE_DIR)
    assert low.fica_saving_forgone == Decimal("4400") * Decimal("0.0765")
    assert mid.fica_saving_forgone == Decimal("4400") * Decimal("0.0145")
    assert high.fica_saving_forgone == Decimal("4400") * Decimal("0.0235")
    assert "7.65%" in low.fica_tier
    assert "NOT 7.65%" in mid.fica_tier and "NOT 7.65%" in high.fica_tier
    assert "1.45% + Additional Medicare 0.9% = 2.35%" in high.fica_tier
    # The joint-return caveat: the 0.9% is WITHHELD at $200,000 with no
    # filing-status test, but the Form 8959 tax is measured at $250,000 MFJ.
    assert "Form 8959" in high.work and "$250,000" in high.work
    # No wages passed = no payroll comparison invented.
    silent = hsa_deduction("self_only", year=2026, personal_contributions=4_400,
                           knowledge_dir=KNOWLEDGE_DIR)
    assert silent.fica_saving_forgone is None and silent.fica_tier is None
    assert "PAYROLL vs DIRECT" not in silent.work


def test_hsa_deduction_part_ii_distributions_and_the_20_percent_tax():
    r = hsa_deduction("self_only", year=2026, distributions_total=5_000,
                      distributions_rolled_over=500, qualified_medical_expenses=3_000,
                      knowledge_dir=KNOWLEDGE_DIR)
    assert r.form_8889_lines["14c"] == "$4,500.00"
    assert r.taxable_distributions == 1_500                        # line 16
    assert r.distributions_additional_tax == 300                   # 20% of 1,500
    # JF6b: the 2026 draft Schedule 2 prints the HSA tax on 13c (it was 17c through 2025).
    assert f"Schedule 1 Part I line {form_line(2026, 'sched1.hsa_distributions')}" in r.work
    assert f"Schedule 2 Part II line {form_line(2026, 'sched2.hsa_distribution_tax')}" in r.work
    assert form_line_entry(2026, "sched2.hsa_distribution_tax").line == "13c"
    assert "223(f)(4)(A)" in r.work and "P.L. 111-148" in r.work
    # The exceptions (death, disability, 65) carve out of the 20%, not the income.
    excepted = hsa_deduction("self_only", year=2026, distributions_total=5_000,
                             distributions_rolled_over=500, qualified_medical_expenses=3_000,
                             distributions_excepted_from_20_percent=1_500,
                             knowledge_dir=KNOWLEDGE_DIR)
    assert excepted.taxable_distributions == 1_500 and excepted.distributions_additional_tax == 0
    # A filer who passes nothing is told the filing obligation anyway.
    none = hsa_deduction("self_only", year=2026, knowledge_dir=KNOWLEDGE_DIR)
    assert none.taxable_distributions == 0
    assert "you must file Form 8889" in none.work


def test_hsa_deduction_denies_the_deduction_to_a_dependent():
    # IRC 223(b)(6) / Pub 969: "If another taxpayer is entitled to claim you as a
    # dependent, you can't claim a deduction for an HSA contribution."
    r = hsa_deduction("self_only", year=2026, personal_contributions=4_400,
                      claimed_as_dependent_by_another=True, knowledge_dir=KNOWLEDGE_DIR)
    assert r.deduction == 0
    assert r.excess_personal_contributions == 4_400 and r.excise_per_year == 264
    assert "223(b)(6)" in r.work and "exemption amount is zero" in r.work


def test_hsa_deduction_cites_the_years_own_form_and_flags_an_unpublished_one():
    published = hsa_deduction("self_only", year=2025, knowledge_dir=KNOWLEDGE_DIR)
    form = next(c for c in published.citations if "f8889" in c.url)
    assert form.url == "https://www.irs.gov/pub/irs-prior/f8889--2025.pdf"
    assert "Form 8889 (2025)" in form.source
    assert "YEAR NOTE" not in published.work
    # 2026's revision had not published: quote the newest one actually read, and say so.
    projected = hsa_deduction("self_only", year=2026, knowledge_dir=KNOWLEDGE_DIR)
    form26 = next(c for c in projected.citations if "f8889" in c.url)
    assert form26.url == "https://www.irs.gov/pub/irs-prior/f8889--2025.pdf"
    assert "RE-VERIFY against the 2026 form" in form26.source
    assert "YEAR NOTE" in projected.work
    # The dollar limits are the PACK's, and the citation is the pack's own.
    assert projected.citation.url == "https://www.irs.gov/pub/irs-drop/rp-25-19.pdf"
    assert projected.annual_limit == 4_400                      # Rev. Proc. 2025-19 section 2.01(1)
    assert hsa_deduction("family", year=2026, knowledge_dir=KNOWLEDGE_DIR).annual_limit == 8_750


def test_hsa_deduction_refuses_a_year_with_no_hsa_figures():
    with pytest.raises(ValueError) as e:
        hsa_deduction("self_only", year=2024, knowledge_dir=KNOWLEDGE_DIR)
    assert "contribution_limits" in str(e.value) and "HSA revenue procedure" in str(e.value)


def test_hsa_deduction_scope_disclosure_names_what_it_does_not_model():
    r = hsa_deduction("self_only", year=2026, knowledge_dir=KNOWLEDGE_DIR)
    for left_out in ("whether the plan IS an HDHP", "Form 8853", "Form 5329 Part VII",
                     "deemed distributions", "death-of-account-beneficiary",
                     "qualified medical expense", "once per lifetime"):
        assert left_out in r.work, left_out


@pytest.mark.parametrize(
    "kwargs, fragment",
    [
        ({}, "pass EITHER coverage"),
        ({"coverage": "self_only", "monthly_coverage": ["none"] * 12}, "pass EITHER coverage"),
        ({"coverage": "none"}, "coverage must be 'self_only' or 'family'"),
        ({"monthly_coverage": ["none"] * 11}, "EXACTLY 12 entries"),
        ({"monthly_coverage": ["none"] * 11 + ["hdhp"]}, "December"),
        ({"monthly_coverage": ["none"] * 12, "months_eligible": 3}, "two spellings of the same input"),
        ({"coverage": "self_only", "months_eligible": 13}, "int from 0 to 12"),
        ({"coverage": "self_only", "medicare_start_month": 0}, "month number 1-12"),
        ({"coverage": "self_only", "health_fsa": "dental"}, "health_fsa must be one of"),
        ({"coverage": "self_only", "personal_contributions": -1}, "must be >= 0"),
        ({"coverage": "self_only", "your_share_of_family_limit": 1_000}, "only has meaning when married=True"),
        ({"coverage": "family", "married": True, "spouse_has_separate_hsa": True,
          "your_share_of_family_limit": 99_999}, "must be between 0 and the line 5 limit"),
        ({"coverage": "self_only", "distributions_total": 100, "distributions_rolled_over": 200},
         "cannot exceed distributions_total"),
        ({"coverage": "self_only", "distributions_total": 100,
          "distributions_excepted_from_20_percent": 200}, "exceeds line 16"),
        ({"coverage": "self_only", "funding_distribution_testing_period_failed": True},
         "nothing to recapture"),
    ],
)
def test_hsa_deduction_input_validation(kwargs, fragment):
    with pytest.raises(ValueError) as e:
        hsa_deduction(year=2026, knowledge_dir=KNOWLEDGE_DIR, **kwargs)
    assert fragment in str(e.value)


def test_hsa_deduction_discloses_the_married_mixed_coverage_catch_up_corner():
    # A corner the instructions create and never work an example for: the Line 3
    # note sends a married filer's whole catch-up to line 7, and line 7's own
    # worksheet counts only FAMILY months — so this filer's six SELF-ONLY
    # eligible months earn no catch-up at all, where an unmarried filer's would.
    # Modelled as written and flagged, not smoothed over.
    r = hsa_deduction(monthly_coverage=["self_only"] * 6 + ["family"] * 3 + ["none"] * 3,
                      year=2026, age_55_plus=True, married=True, knowledge_dir=KNOWLEDGE_DIR)
    assert r.months_eligible == 9 and r.catch_up_on_line == "7"
    assert r.form_8889_lines["7"] == "$250.00"           # $1,000 x 3 family months / 12
    assert "6 SELF-ONLY eligible month(s) here contribute nothing" in r.work
    assert "worth a second look" in r.work
    # The same year, unmarried: the catch-up rides line 3 and every eligible
    # month earns 1/12 of it.
    unmarried = hsa_deduction(monthly_coverage=["self_only"] * 6 + ["family"] * 3 + ["none"] * 3,
                              year=2026, age_55_plus=True, knowledge_dir=KNOWLEDGE_DIR)
    assert unmarried.catch_up_on_line == "3" and unmarried.catch_up_amount == 750


def test_hsa_deduction_with_no_eligible_month_gives_no_room_at_all():
    r = hsa_deduction(monthly_coverage=["none"] * 12, year=2026,
                      personal_contributions=1_000, knowledge_dir=KNOWLEDGE_DIR)
    assert r.months_eligible == 0 and r.annual_limit == 0 and r.deduction == 0
    assert r.excess_personal_contributions == 1_000 and r.excise_per_year == 60
    assert r.last_month_rule_applied is False and r.testing_period is None

def test_form_8889_line_1_december_override_runs_one_way_only():
    """Regression, Phase I2 2026-08-26: a self-only December must not override a family year.

    i8889 Line 1 says "check the box for the plan that was in effect for a longer
    period", then adds ONE override: "If, on the first day of the last month of
    your tax year ... you had family coverage, check the 'family' box." There is
    no matching sentence for a self-only December, but the code applied December
    in BOTH directions, so ten family months plus two self-only printed
    "Self-only".
    """
    ten_family = hsa_deduction(monthly_coverage=["family"] * 10 + ["self_only"] * 2, year=2025)
    assert ten_family.form_8889_lines["1"] == "Family"
    # The override itself still works: a family December beats a self-only majority.
    family_december = hsa_deduction(monthly_coverage=["self_only"] * 11 + ["family"], year=2025)
    assert family_december.form_8889_lines["1"] == "Family"
    # And with no family month anywhere, the longer period decides.
    all_self_only = hsa_deduction(monthly_coverage=["self_only"] * 12, year=2025)
    assert all_self_only.form_8889_lines["1"] == "Self-only"


def test_additional_medicare_tier_starts_above_the_threshold_not_at_it():
    """Regression, Phase I2: Pub 15 withholds on wages "in excess of" the threshold.

    Wages of exactly $200,000 are still Medicare-only (1.45%); the 2.35% tier
    begins at the first dollar above. The code used a strict `<`, which put the
    boundary dollar one tier too high.
    """
    at_threshold = hsa_deduction(coverage="self_only", year=2025, personal_contributions=4000, wages=200_000)
    assert "Additional Medicare" not in at_threshold.fica_tier
    assert "only Medicare" in at_threshold.fica_tier
    above = hsa_deduction(coverage="self_only", year=2025, personal_contributions=4000, wages=200_001)
    assert "Additional Medicare" in above.fica_tier


def test_months_eligible_shorthand_promotes_its_year_end_assumption():
    """Regression, Phase I2: the shorthand's placement is not neutral.

    `months_eligible=N` puts the months at the END of the year, which is what
    triggers the last-month rule and can DOUBLE the deduction relative to the same
    count of months earlier in the year. A caller reading only `deduction` has to
    be able to see that, so it is promoted out of `work`.
    """
    shorthand = hsa_deduction(coverage="self_only", months_eligible=6, year=2026, personal_contributions=4400)
    explicit_first_half = hsa_deduction(
        monthly_coverage=["self_only"] * 6 + ["none"] * 6, year=2026, personal_contributions=4400
    )
    assert shorthand.deduction == 4400 and shorthand.limit_basis == "last_month_rule"
    assert explicit_first_half.deduction == 2200
    assert shorthand.input_assumptions and "LAST 6 month" in shorthand.input_assumptions[0]



# ---------------------------------------------------------------------------
# ESPP dispositions (Phase I, I3) — IRC 421 / 423, Form 3922, Form 8949.
#
# The two Publication 525 (2025) worked examples are the same facts sold at two
# different times, which is exactly the pair the op exists to keep apart:
#   Example 10 (QUALIFYING)   -> $200 wages, $800 capital gain
#   Example 11 (DISQUALIFYING) -> $300 wages, $700 capital gain
# Dates below are chosen to reproduce each example's stated intervals: granted,
# exercised 18 months later, then sold 14 months after that (Example 10) or 6
# months after that (Example 11).
# ---------------------------------------------------------------------------

_PUB525_EXAMPLE_10 = dict(
    shares=100,
    grant_date="2022-03-01",
    purchase_date="2023-09-01",   # 18 months after grant
    sale_date="2024-11-01",       # 14 months after exercise
    grant_date_fmv_per_share=22,  # "at a time when the stock had a value of $22 a share"
    purchase_date_fmv_per_share=23,
    purchase_price_per_share=20,  # "to buy 100 shares ... for $20 a share"
    sale_price_per_share=30,
)


def test_pub525_example_10_qualifying_disposition_to_the_dollar():
    """Pub 525 Example 10: wages $200 (the GRANT-date discount), capital gain $800.

    The published table is: selling price $3,000, purchase price $2,000, gain
    $1,000, "Amount reported as wages [($22 x 100 shares) - $2,000]" = $200,
    capital gain $800. Note WHICH price the wages come off: $22 is the
    grant-date FMV, not the $23 exercise-date FMV.
    """
    r = espp_disposition(**_PUB525_EXAMPLE_10)
    assert r.disposition_type == "qualifying"
    assert r.ordinary_income == 200
    assert r.capital_gain_or_loss == 800
    assert r.capital_gain_character == "long_term"
    assert r.proceeds == 3_000 and r.amount_paid == 2_000
    assert r.corrected_basis == 2_200


def test_pub525_example_11_disqualifying_disposition_to_the_dollar():
    """Pub 525 Example 11: the SAME facts sold 6 months after exercise.

    "you must report $300 as wages and $700 as capital gain": wages are
    [($23 x 100 shares) - $2,000], the EXERCISE-date spread, and the capital
    gain is $3,000 - ($2,000 + $300).
    """
    facts = dict(_PUB525_EXAMPLE_10, sale_date="2024-03-01")  # 6 months after exercise
    r = espp_disposition(**facts)
    assert r.disposition_type == "disqualifying"
    assert r.ordinary_income == 300
    assert r.capital_gain_or_loss == 700
    assert r.capital_gain_character == "short_term"
    assert r.corrected_basis == 2_300


def test_the_two_dispositions_use_different_prices_on_identical_facts():
    """The whole point of the op: same lot, same sale price, two different
    ordinary-income figures because one reads the GRANT-date FMV and the other
    the EXERCISE-date FMV."""
    qualifying = espp_disposition(**_PUB525_EXAMPLE_10)
    disqualifying = espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_date="2024-03-01"))
    assert qualifying.ordinary_income != disqualifying.ordinary_income
    # And the total is invariant: what is not ordinary is capital, both ways.
    assert qualifying.ordinary_income + qualifying.capital_gain_or_loss == 1_000
    assert disqualifying.ordinary_income + disqualifying.capital_gain_or_loss == 1_000


def test_holding_period_boundary_is_STRICTLY_more_than_two_years():
    """IRC 423(a)(1): 'no disposition ... within 2 years after the date of the
    granting of the option nor within 1 year after the transfer'. Pub 525 puts
    it as "don't sell the stock until the END of the later of" the two periods,
    so a sale ON the anniversary is still disqualifying."""
    on_the_day = espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_date="2024-09-01"))
    assert on_the_day.disposition_type == "disqualifying"   # exactly 1 year after purchase
    one_day_later = espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_date="2024-09-02"))
    assert one_day_later.disposition_type == "qualifying"
    # ... and the same date decides the capital-gain holding period, because
    # Pub 525's holding period "begins on the day after you exercise the option".
    assert on_the_day.capital_gain_character == "short_term"
    assert one_day_later.capital_gain_character == "long_term"


def test_a_qualifying_sale_at_a_loss_recognises_zero_ordinary_income():
    """Pub 525: "If you have a loss from the sale, it's a capital loss, and you
    don't have any ordinary income." IRC 423(c)(1) is the binding branch — the
    lesser-of collapses to zero when the sale price is at or below what you
    paid. This is the case people most often botch."""
    r = espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_price_per_share=18))
    assert r.disposition_type == "qualifying"
    assert r.ordinary_income == 0
    assert r.capital_gain_or_loss == -200          # $1,800 proceeds - $2,000 paid
    assert r.corrected_basis == 2_000              # no ordinary income to add
    assert r.basis_adjustment == 0                 # so the 1099-B is already right
    assert r.form_8949["(f) code"].startswith("(leave blank")


def test_a_disqualifying_sale_below_the_purchase_fmv_still_recognises_the_full_spread():
    """Pub 525: "This ordinary income isn't limited to your gain from the sale of
    the stock." Sold at $21 — below the $23 exercise-date FMV — the filer still
    reports the whole $300 as wages and takes a capital LOSS."""
    r = espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_date="2024-03-01", sale_price_per_share=21))
    assert r.disposition_type == "disqualifying"
    assert r.ordinary_income == 300                # ($23 - $20) x 100, sale price irrelevant
    assert r.corrected_basis == 2_300
    assert r.capital_gain_or_loss == -200          # $2,100 proceeds - $2,300 basis
    assert "isn't limited to your gain" in r.work


def test_the_basis_correction_is_the_1099b_double_taxation_fix():
    """Instructions for Form 8949: for compensatory options granted after 2013
    the reported basis "won't reflect any amount you included in income".
    Filing it unadjusted taxes the discount twice; the op names the dollars."""
    r = espp_disposition(**_PUB525_EXAMPLE_10)
    assert r.broker_reported_basis == 2_000        # defaulted to the discounted price paid
    assert r.corrected_basis == 2_200
    assert r.basis_adjustment == 200
    assert r.double_taxed_if_uncorrected == 200
    # Uncorrected, the filer would report $1,000 of capital gain on top of $200
    # of wages: $200 more income than the transaction produced.
    assert (r.proceeds - r.broker_reported_basis) - r.capital_gain_or_loss == 200
    assert any("BOX 1e WAS NOT SUPPLIED" in a for a in r.input_assumptions)


def test_code_b_takes_the_reported_basis_branch_when_basis_went_to_the_irs():
    """Form 8949's own Note: 'If you checked Box A or Box G above but the basis
    reported to the IRS was incorrect, enter in column (e) the basis as reported
    to the IRS' — and correct it in column (g), per the Worksheet for Basis
    Adjustments (line 2 larger than line 1 -> a NEGATIVE column (g))."""
    r = espp_disposition(**_PUB525_EXAMPLE_10)
    assert r.form_8949["box"].startswith("D — Long-term")
    assert r.form_8949["(e) cost or other basis"] == "$2,000"     # the WRONG basis, left in place
    assert r.form_8949["(f) code"] == "B"
    assert r.form_8949["(g) adjustment"] == "($200)"              # parenthesised negative
    assert r.form_8949["(h) gain or (loss)"] == "$800"


def test_code_b_takes_the_correct_basis_branch_when_basis_was_not_reported():
    """The other half of the same table row: box B/E means the correct basis goes
    straight into column (e) and column (g) is -0-. Column (h) is identical."""
    r = espp_disposition(**_PUB525_EXAMPLE_10, broker_reported_basis_to_irs=False)
    assert r.form_8949["box"].startswith("E — Long-term")
    assert r.form_8949["(e) cost or other basis"] == "$2,200"     # the CORRECT basis
    assert r.form_8949["(f) code"] == "B"
    assert r.form_8949["(g) adjustment"] == "$0"
    assert r.form_8949["(h) gain or (loss)"] == "$800"


def test_an_overstated_broker_basis_flips_the_adjustment_positive():
    """The Worksheet for Basis Adjustments runs both ways: 'If line 1 is larger
    than line 2, subtract line 2 from line 1 ... in column (g) as a positive
    number.'"""
    r = espp_disposition(**_PUB525_EXAMPLE_10, broker_reported_basis=2_500)
    assert r.basis_adjustment == -300
    assert r.double_taxed_if_uncorrected == 0
    assert r.form_8949["(g) adjustment"] == "$300"
    assert r.form_8949["(h) gain or (loss)"] == "$800"            # unchanged: (d) - (e) + (g)


def test_the_lookback_uses_form_3922_box_8_not_the_price_paid():
    """IRC 423(c): 'If the option price is not fixed or determinable at the time
    the option is granted ... the option price shall be determined as if the
    option were exercised at such time' — which is what box 8 reports.

    Grant-date FMV $100, exercise-date FMV $60, 15% off the LOWER, so the price
    paid is $51 and box 8 is $85. The qualifying discount is $100 - $85 = $15,
    NOT $100 - $51 = $49. Getting that wrong overstates the wages 3.3x.
    """
    facts = dict(
        shares=100, grant_date="2022-01-03", purchase_date="2022-06-30", sale_date="2024-06-01",
        grant_date_fmv_per_share=100, purchase_date_fmv_per_share=60,
        purchase_price_per_share=51, sale_price_per_share=120,
    )
    r = espp_disposition(**facts, grant_date_exercise_price_per_share=85)
    assert r.lookback_applied is True
    assert r.disposition_type == "qualifying"
    assert r.grant_date_option_price == Decimal("85.00")
    assert r.ordinary_income == 1_500              # 100 sh x ($100 - $85)
    assert r.corrected_basis == 6_600              # $5,100 paid + $1,500
    assert r.capital_gain_or_loss == 5_400
    assert r.discount_percentage == Decimal("0.1500")


def test_a_lookback_price_with_no_box_8_is_refused_not_guessed():
    """A price below 85% of the GRANT-date FMV cannot come from a fixed grant-date
    price under IRC 423(b)(6) — only a lookback produces it. Silently using box 5
    would treble the ordinary income, so the op refuses and says which box to
    fetch."""
    facts = dict(
        shares=100, grant_date="2022-01-03", purchase_date="2022-06-30", sale_date="2024-06-01",
        grant_date_fmv_per_share=100, purchase_date_fmv_per_share=60,
        purchase_price_per_share=51, sale_price_per_share=120,
    )
    with pytest.raises(ValueError, match="box 8"):
        espp_disposition(**facts)


def test_a_price_below_the_423b6_floor_is_not_a_section_423_plan():
    """IRC 423(b)(6): the option price may be no less than the LESSER of 85% of
    the grant-date FMV and 85% of the exercise-date FMV. Below that, 423(c) does
    not apply at all."""
    with pytest.raises(ValueError, match="423\\(b\\)\\(6\\)"):
        espp_disposition(
            shares=100, grant_date="2022-01-03", purchase_date="2022-06-30", sale_date="2024-06-01",
            grant_date_fmv_per_share=100, purchase_date_fmv_per_share=100,
            purchase_price_per_share=80, sale_price_per_share=120,
        )


def test_a_missing_box_8_is_promoted_into_input_assumptions_when_it_could_matter():
    """Detection cannot be complete — a 10%-discount lookback on a stock that
    barely moved still clears the 85%-of-grant-FMV test — so the residual risk is
    PROMOTED out of `work` whenever the disposition is qualifying and the two
    FMVs differ."""
    r = espp_disposition(**_PUB525_EXAMPLE_10)     # grant FMV $22, exercise FMV $23
    assert any("BOX 8 WAS NOT SUPPLIED" in a for a in r.input_assumptions)
    # Not raised when box 8 cannot change the answer: a disqualifying disposition
    # never reads it.
    disq = espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_date="2024-03-01"))
    assert not any("BOX 8 WAS NOT SUPPLIED" in a for a in disq.input_assumptions)


def test_no_withholding_and_no_fica_on_espp_compensation_is_stated():
    """IRC 423(c) and 421(b) both end 'No amount shall be required to be deducted
    and withheld under chapter 24', and IRC 3121(a)(22) keeps the same
    remuneration out of FICA wages. The income arrives with zero tax prepaid."""
    r = espp_disposition(**_PUB525_EXAMPLE_10)
    assert "NOTHING IS WITHHELD ON IT" in r.work
    assert "3121(a)(22)" in r.work
    sale_year = date.fromisoformat(_PUB525_EXAMPLE_10["sale_date"]).year
    assert f"Schedule 1 line {form_line(sale_year, 'sched1.stock_options')}" in r.work   # JF6b
    urls = {c.url for c in r.citations}
    assert any("/s3121/" in u for u in urls)


def test_a_nonstatutory_option_is_refused_rather_than_run_through_423():
    """IRC 423(a)(2) / Pub 525: fail the employment window and 'your option is a
    nonstatutory stock option', taxed at EXERCISE under section 83 — neither
    branch of this op applies."""
    with pytest.raises(ValueError, match="nonstatutory"):
        espp_disposition(**_PUB525_EXAMPLE_10, employed_through_exercise=False)


def test_espp_op_does_not_pretend_to_model_isos_or_wash_sales():
    r = espp_disposition(**_PUB525_EXAMPLE_10)
    joined = " ".join(r.not_modeled)
    assert "AMT" in joined and "6251" in joined and "422(c)(2)" in joined
    assert "83(b)" in joined and "RSU" in joined and "1091" in joined


def test_fractional_espp_shares_are_accepted():
    """Pub 525 Example 9: an ESPP buys shares out of whole payroll dollars
    ($240 / $20 = 12 shares), so a fractional count is normal, not a misread."""
    r = espp_disposition(
        shares="12.3456", grant_date="2022-03-01", purchase_date="2023-09-01",
        sale_date="2024-03-01", grant_date_fmv_per_share=22,
        purchase_date_fmv_per_share=23, purchase_price_per_share=20, sale_price_per_share=30,
    )
    assert r.ordinary_income == 37          # 12.3456 sh x $3.00 = $37.04 -> $37
    assert r.amount_paid == 247             # 12.3456 sh x $20 = $246.912 -> $247
    assert r.corrected_basis == 284


def test_espp_dates_must_run_grant_then_purchase_then_sale():
    with pytest.raises(ValueError, match="grant_date <= purchase_date <= sale_date"):
        espp_disposition(**dict(_PUB525_EXAMPLE_10, sale_date="2022-01-01"))


# ---------------------------------------------------------------------------
# Capital-loss limitation and carryover (Phase I, I3) — IRC 1211(b) / 1212(b)
# and the Schedule D Capital Loss Carryover Worksheet.
# ---------------------------------------------------------------------------


def test_pub550_bob_and_shelly_carryover_example():
    """Pub 550 (2025), chapter 4: "Bob and Shelly sold securities in 2025. The
    sales resulted in a capital loss of $7,000 ... Their taxable income was
    $26,000. On their joint 2025 return, they can deduct $3,000. The unused part
    of the loss, $4,000 ($7,000 - $3,000), can be carried over to 2026."

    $26,000 is the FILED taxable income, i.e. worksheet line 1 — already net of
    the $3,000 — so the op's pre-deduction input is $29,000.
    """
    r = capital_loss_limitation(
        short_term=0, long_term=-7_000, taxable_income_before_capital_loss=29_000,
        filing_status="married_filing_jointly", year=2025,
    )
    assert r.deduction == 3_000
    assert r.years[0].taxable_income_after_deduction == 26_000     # ties to Pub 550's $26,000
    assert r.long_term_carryover == 4_000
    assert r.short_term_carryover == 0
    assert r.total_carryover == 4_000


def test_pub550_second_case_a_small_loss_leaves_no_carryover():
    """"If their capital loss had been $2,000, their capital loss deduction would
    have been $2,000. They would have no carryover.\""""
    r = capital_loss_limitation(
        short_term=0, long_term=-2_000, taxable_income_before_capital_loss=28_000,
        filing_status="married_filing_jointly", year=2025,
    )
    assert r.deduction == 2_000 and r.total_carryover == 0
    assert r.years_to_exhaust == 1


def test_mfs_takes_the_1500_cap():
    """IRC 1211(b)(1): '$3,000 ($1,500 in the case of a married individual filing
    a separate return)'."""
    joint = capital_loss_limitation(short_term=-10_000, long_term=0,
                                    taxable_income_before_capital_loss=90_000,
                                    filing_status="married_filing_jointly", year=2025)
    separate = capital_loss_limitation(short_term=-10_000, long_term=0,
                                       taxable_income_before_capital_loss=90_000,
                                       filing_status="married_filing_separately", year=2025)
    assert joint.deduction_cap == 3_000 and joint.deduction == 3_000
    assert separate.deduction_cap == 1_500 and separate.deduction == 1_500
    assert separate.short_term_carryover == 8_500


def test_taxable_income_shrinks_what_the_loss_BUYS_not_the_deduction():
    """The worksheet subtlety, and it runs the opposite way to intuition.

    IRC 1212(b)(2)(A) treats as a short-term capital gain 'the lesser of- (i) the
    amount allowed for the taxable year under ... section 1211(b), or (ii) the
    adjusted taxable income'. Schedule D line 21 still says $3,000; worksheet
    line 4 says $1,000; so the carryover is $9,000, not $7,000. A low-income year
    keeps MORE carryover, not less.
    """
    r = capital_loss_limitation(short_term=-10_000, long_term=0,
                                taxable_income_before_capital_loss=1_000, year=2025)
    assert r.deduction == 3_000                    # the form entry is unreduced
    assert r.loss_absorbed == 1_000                # worksheet line 4
    assert r.deduction_not_absorbed == 2_000
    assert r.short_term_carryover == 9_000         # NOT $7,000
    assert r.worksheet_lines["4"] == "$1,000"
    assert any("TAXABLE INCOME CAPPED WHAT THE LOSS BOUGHT" in a for a in r.input_assumptions)


def test_negative_taxable_income_is_kept_negative_by_the_worksheet():
    """Worksheet line 1: 'If the amount would have been a loss if you could enter a
    negative number on that line, enclose the amount in parentheses'; Pub 550:
    'If your deductions are more than your gross income for the tax year, use
    your negative taxable income'. Line 3 then floors at zero, so NOTHING of the
    loss is consumed."""
    r = capital_loss_limitation(short_term=-10_000, long_term=0,
                                taxable_income_before_capital_loss=-5_000, year=2025)
    assert r.deduction == 3_000
    assert r.years[0].taxable_income_after_deduction == -8_000
    assert r.worksheet_lines["3"] == "$0"
    assert r.loss_absorbed == 0
    assert r.short_term_carryover == 10_000        # the whole loss survives


def test_character_is_preserved_and_short_term_is_used_first():
    """IRC 1212(b)(1)(A)/(B) keep each half its own character, and Pub 550: 'Use
    short-term losses first ... even if you incurred them after a long-term
    capital loss.' Worksheet line 11 ('Subtract line 5 from line 4') is what
    makes only the LEFTOVER deemed gain reach the long-term loss."""
    r = capital_loss_limitation(short_term=-1_000, long_term=-9_000,
                                taxable_income_before_capital_loss=100_000, year=2025)
    assert r.deduction == 3_000
    # $1,000 of the deemed short-term gain kills the short-term loss; the other
    # $2,000 reaches the long-term one.
    assert r.short_term_carryover == 0
    assert r.long_term_carryover == 7_000
    assert r.worksheet_lines["11"] == "$2,000"
    assert "Use short-term losses first" in r.work


def test_short_and_long_net_separately_before_they_net_against_each_other():
    """IRC 1222 and Schedule D's shape: line 7 and line 15 are computed on their
    own, and only line 16 combines them. A short-term GAIN inside a long-term
    loss year changes the character of what carries forward."""
    r = capital_loss_limitation(short_term=4_000, long_term=-12_000,
                                taxable_income_before_capital_loss=100_000, year=2025)
    assert r.net_short_term == 4_000 and r.net_long_term == -12_000
    assert r.net_capital == -8_000 and r.deduction == 3_000
    assert r.short_term_carryover == 0
    # Worksheet line 10 puts the short-term GAIN against the long-term loss, on
    # top of line 11's leftover deemed gain: $4,000 + $3,000 = $7,000 absorbed.
    assert r.worksheet_lines["10"] == "$4,000"
    assert r.long_term_carryover == 5_000


def test_a_net_gain_produces_no_deduction_and_no_carryover():
    r = capital_loss_limitation(short_term=-2_000, long_term=9_000,
                                taxable_income_before_capital_loss=100_000, year=2025)
    assert r.net_capital == 7_000 and r.deduction == 0 and r.total_carryover == 0
    assert "NOT a loss" in r.work


def test_a_carryover_survives_a_multi_year_round_trip():
    """The acceptance criterion for I3: a carryover has to survive being rolled
    forward, with its character intact at every step, and the chain has to thread
    it itself."""
    r = capital_loss_limitation(
        short_term=-12_000, long_term=-4_000, taxable_income_before_capital_loss=150_000, year=2023,
        following_years=[
            {"short_term": 0, "long_term": 0, "taxable_income_before_capital_loss": 150_000},
            {"short_term": 5_000, "long_term": 0, "taxable_income_before_capital_loss": 150_000},
            {"short_term": 0, "long_term": 0, "taxable_income_before_capital_loss": 150_000},
        ],
    )
    assert [y.year for y in r.years] == [2023, 2024, 2025, 2026]
    # Year 1: $3,000 deducted, $9,000 ST + $4,000 LT out.
    assert (r.years[0].short_term_carryover_out, r.years[0].long_term_carryover_out) == (9_000, 4_000)
    # Year 2: the carryover IS the loss; short-term still goes first.
    assert (r.years[1].net_short_term, r.years[1].net_long_term) == (-9_000, -4_000)
    assert (r.years[1].short_term_carryover_out, r.years[1].long_term_carryover_out) == (6_000, 4_000)
    # Year 3: a $5,000 short-term gain lands on Schedule D line 1a and is netted
    # against the line 6 carryover first (IRC 1222), leaving $1,000 short-term.
    assert r.years[2].net_short_term == -1_000
    assert (r.years[2].short_term_carryover_out, r.years[2].long_term_carryover_out) == (0, 2_000)
    # Year 4 finishes it: only $2,000 of long-term loss is left, so the deduction
    # is $2,000, not $3,000.
    assert r.years[3].deduction == 2_000
    assert r.final_short_term_carryover == 0 and r.final_long_term_carryover == 0
    assert r.years_to_exhaust == 4
    # Every dollar is accounted for: $16,000 of loss, deducted across four years.
    assert sum(y.deduction for y in r.years) == 16_000 - 5_000


def test_the_chain_refuses_hand_entered_carryovers_and_backwards_years():
    """Re-entering the carryovers by hand is how the short/long split gets lost,
    and IRC 1212(b)(1) only ever carries to 'the succeeding taxable year'."""
    with pytest.raises(ValueError, match="unknown key"):
        capital_loss_limitation(
            short_term=-9_000, long_term=0, taxable_income_before_capital_loss=100_000, year=2024,
            following_years=[{"short_term": 0, "long_term": 0,
                              "taxable_income_before_capital_loss": 100_000,
                              "short_term_carryover_in": 6_000}],
        )
    with pytest.raises(ValueError, match="must be LATER"):
        capital_loss_limitation(
            short_term=-9_000, long_term=0, taxable_income_before_capital_loss=100_000, year=2024,
            following_years=[{"short_term": 0, "long_term": 0,
                              "taxable_income_before_capital_loss": 100_000, "year": 2023}],
        )


def test_a_filing_status_change_in_the_chain_is_disclosed():
    """Pub 550: 'if you and your spouse once filed a joint return and are now
    filing separate returns, any capital loss carryover from the joint return can
    be deducted only on the return of the spouse who actually had the loss.'"""
    r = capital_loss_limitation(
        short_term=-20_000, long_term=0, taxable_income_before_capital_loss=150_000,
        filing_status="married_filing_jointly", year=2024,
        following_years=[{"short_term": 0, "long_term": 0,
                          "taxable_income_before_capital_loss": 90_000,
                          "filing_status": "married_filing_separately"}],
    )
    assert r.years[1].deduction_cap == 1_500 and r.years[1].deduction == 1_500
    assert any("the spouse who actually had the loss" in a for a in r.input_assumptions)


def test_schedule_d_line_21_destination_moves_with_the_year():
    """Read off the faces: f1040sd--2023/2024 print 'Form 1040, 1040-SR, or
    1040-NR, line 7'; the 2025 face prints 'line 7a' after TY2025 split line 7."""
    older = capital_loss_limitation(short_term=-5_000, long_term=0,
                                    taxable_income_before_capital_loss=90_000, year=2024)
    newer = capital_loss_limitation(short_term=-5_000, long_term=0,
                                    taxable_income_before_capital_loss=90_000, year=2025)
    assert older.schedule_d_lines["21"].endswith("Form 1040 line 7")
    assert newer.schedule_d_lines["21"].endswith("Form 1040 line 7a")


def test_years_before_the_verified_worksheet_revisions_are_refused():
    with pytest.raises(ValueError, match="does not support 2021"):
        capital_loss_limitation(short_term=-5_000, long_term=0,
                                taxable_income_before_capital_loss=90_000, year=2021)


def test_a_future_year_says_it_is_quoting_the_newest_revision_read():
    r = capital_loss_limitation(short_term=-5_000, long_term=0,
                                taxable_income_before_capital_loss=90_000, year=2027)
    form = [c for c in r.citations if "f1040sd" in c.url][0]
    assert "had not published" in form.source and "RE-VERIFY" in form.source


def test_the_section_151_addback_divergence_is_disclosed_not_silently_resolved():
    """IRC 1212(b)(2)(B)(ii) names 'the deduction allowed for such year under
    section 151'; the printed worksheet adds back only the 1211(b) amount,
    because 151(d)(5)(A) makes the exemption zero after 2017. P.L. 119-21's
    151(d)(5)(C) senior deduction reopens the gap, so it is stated."""
    r = capital_loss_limitation(short_term=-5_000, long_term=0,
                                taxable_income_before_capital_loss=90_000, year=2025)
    note = [a for a in r.input_assumptions if "SECTION 151 ADD-BACK" in a]
    assert note and "151(d)(5)(C)" in note[0] and "$6,000" in note[0]
    assert any("/s151/" in c.url for c in r.citations)


def test_espp_capital_loss_hands_off_to_the_limitation_op():
    """The two I3 ops are one workflow: a disqualifying ESPP sale at a loss
    produces ordinary income AND a capital loss, and the loss then goes through
    IRC 1211(b) rather than offsetting the wages."""
    sale = espp_disposition(
        shares=1_000, grant_date="2023-01-03", purchase_date="2023-06-30", sale_date="2023-08-01",
        grant_date_fmv_per_share=50, purchase_date_fmv_per_share=40,
        purchase_price_per_share=34, sale_price_per_share=25,
        grant_date_exercise_price_per_share="42.50",   # 85% of the $50 grant-date FMV
    )
    assert sale.disposition_type == "disqualifying"
    assert sale.ordinary_income == 6_000            # 1,000 sh x ($40 - $34)
    assert sale.capital_gain_or_loss == -15_000     # $25,000 - $40,000 basis
    assert sale.capital_gain_character == "short_term"
    assert "capital_loss_limitation" in sale.work
    limited = capital_loss_limitation(
        short_term=sale.capital_gain_or_loss, long_term=0,
        taxable_income_before_capital_loss=200_000, year=2023,
    )
    # $6,000 of phantom wages, and only $3,000 a year of the loss comes back.
    assert limited.deduction == 3_000 and limited.short_term_carryover == 12_000


def test_zero_discount_and_zero_spread_edges_are_named_not_just_zeroed():
    """Two ways the ordinary income legitimately comes out at zero, each with the
    text that says why — a bare 0 is not an answer a filer can act on.

    (a) No grant-date discount: IRC 423(c) only reaches an option priced at
    'less than 100 percent of the fair market value ... at the time such option
    was granted', so a qualifying disposition of an at-the-money purchase is all
    capital gain. (b) A fixed-price plan on a stock that fell more than the
    discount: Pub 525 measures only 'the amount by which the stock's FMV when
    you exercised the option exceeded the option price'.
    """
    at_the_money = espp_disposition(
        shares=10, grant_date="2021-01-04", purchase_date="2021-06-30", sale_date="2024-01-04",
        grant_date_fmv_per_share=50, purchase_date_fmv_per_share=80,
        purchase_price_per_share=50, sale_price_per_share=90,
    )
    assert at_the_money.disposition_type == "qualifying"
    assert at_the_money.ordinary_income == 0 and at_the_money.capital_gain_or_loss == 400
    assert "no grant-date discount" in at_the_money.work

    stock_fell = espp_disposition(
        shares=10, grant_date="2023-01-04", purchase_date="2023-06-30", sale_date="2023-08-01",
        grant_date_fmv_per_share=50, purchase_date_fmv_per_share=40,
        purchase_price_per_share="42.50", sale_price_per_share=38,   # 85% of the $50 grant FMV
    )
    assert stock_fell.disposition_type == "disqualifying"
    assert stock_fell.ordinary_income == 0            # $40 exercise FMV did not exceed $42.50 paid
    assert stock_fell.capital_gain_or_loss == -45     # $380 proceeds - $425 basis
    assert "spread is ZERO" in stock_fell.work

def test_the_box_8_mirror_gap_is_disclosed_and_does_not_break_pub525_example_10():
    """Phase I3 adversarial review, 2026-08-26 — and the fix that was REVERTED.

    The 85%-of-grant guard catches a lookback on a stock that FELL. The mirror case
    cannot be caught: a plan priced at 85% of the EXERCISE-date FMV on a stock that
    ROSE pays more than 85% of the grant FMV, so box 8 would be 85% x grant FMV
    rather than box 5 and the 423(c)(2) discount is larger.

    A REFUSAL on that shape was implemented and then reverted, because the condition
    that catches it (purchase FMV above grant FMV, price above the grant floor) also
    describes Publication 525's OWN Example 10 — which the IRS resolves as a
    fixed-at-grant price. Form 3922 box 8 is the only discriminator, so the honest
    behaviour is the IRS default plus a promoted note. This test pins both halves.
    """
    # The IRS's own worked example must keep its answer.
    ex10 = espp_disposition(**_PUB525_EXAMPLE_10)
    assert ex10.ordinary_income == 200
    assert any("READ BOX 8" in a for a in ex10.input_assumptions)

    # The ambiguous shape: same default, same promoted warning naming BOTH readings.
    ambiguous = espp_disposition(
        shares=100, grant_date="2022-03-01", purchase_date="2023-09-01", sale_date="2024-11-01",
        grant_date_fmv_per_share=20, purchase_date_fmv_per_share=30,
        purchase_price_per_share="25.50", sale_price_per_share=40,
    )
    note = next(a for a in ambiguous.input_assumptions if "READ BOX 8" in a)
    assert "$17.00" in note and "$3.00" in note      # the exercise-date-priced reading

    # Supplying box 8 settles it, and the note goes away.
    settled = espp_disposition(
        shares=100, grant_date="2022-03-01", purchase_date="2023-09-01", sale_date="2024-11-01",
        grant_date_fmv_per_share=20, purchase_date_fmv_per_share=30,
        purchase_price_per_share="25.50", sale_price_per_share=40,
        grant_date_exercise_price_per_share=17,
    )
    assert settled.ordinary_income == 300           # (20 - 17) x 100
    assert not any("READ BOX 8" in a for a in settled.input_assumptions)



# ---------------------------------------------------------------------------
# Foreign tax credit — the IRC 904(j) de-minimis election (Phase I, I4; P-011)
#
# Both sides of the branch: the election path (no Form 1116, one line on
# Schedule 3) and the Form 1116 path, plus every condition that flips between
# them. The dollar test is statutory, so the figures below are the STATUTE's,
# not the engine's: 904(j)(2)(B) reads "does not exceed $300 ($600 in the case
# of a joint return)".
# ---------------------------------------------------------------------------

# The case this whole tranche exists for: one total-international index fund,
# foreign tax withheld at source and reported in Form 1099-DIV box 7.
_INDEX_FUND = {
    "all_foreign_income_passive": True,
    "all_reported_on_payee_statement": True,
    "year": 2023,
}


def test_the_index_fund_filer_needs_no_form_1116():
    """P-011, the election side: $412 of 1099-DIV box 7 tax on a joint return."""
    r = foreign_tax_credit_election(412, filing_status="married_filing_jointly",
                                    regular_tax=18400, **_INDEX_FUND)
    assert r.form_1116_required is False
    assert r.election_available is True and r.election_made is True
    assert r.route == "schedule_3_election"
    assert r.de_minimis_limit == 600          # IRC 904(j)(2)(B), joint return
    assert r.creditable_foreign_taxes == 412
    assert r.headroom == 188
    assert r.failed_conditions == []
    # "the smaller of (a) your total foreign tax, or (b) your regular tax"
    assert r.credit_on_schedule_3 == 412
    assert r.credit_lost_to_regular_tax_cap == 0
    assert r.schedule_3_line == "Schedule 3 (Form 1040), Part I, line 1"
    # No Form 1116 route, so no category box is proposed.
    assert r.form_1116_category_box is None


def test_the_same_taxes_on_a_single_return_do_need_form_1116():
    """The $300/$600 split IS the branch: identical facts, different status."""
    r = foreign_tax_credit_election(412, filing_status="single",
                                    regular_tax=18400, **_INDEX_FUND)
    assert r.form_1116_required is True
    assert r.election_available is False
    assert r.route == "form_1116"
    assert r.de_minimis_limit == 300
    assert r.headroom == -112                 # over by $112
    assert r.failed_conditions == ["IRC 904(j)(2)(B)"]
    # No election, so nothing lands on Schedule 3 from this op.
    assert r.credit_on_schedule_3 is None
    assert r.credit_lost_to_regular_tax_cap is None
    # On the Form 1116 route the passive facts do settle the category box.
    assert "box c" in (r.form_1116_category_box or "")
    assert r.form_1116_pack_key == "formpacks/federal/2023/f1116"


def test_exactly_at_the_limit_is_inside_it():
    """904(j)(2)(B) says 'does not exceed', so $300.00 and $600.00 still elect."""
    at_300 = foreign_tax_credit_election(300, filing_status="single", **_INDEX_FUND)
    assert at_300.election_available is True and at_300.headroom == 0
    at_600 = foreign_tax_credit_election(600, filing_status="married_filing_jointly", **_INDEX_FUND)
    assert at_600.election_available is True and at_600.headroom == 0
    over = foreign_tax_credit_election(301, filing_status="single", **_INDEX_FUND)
    assert over.election_available is False and over.failed_conditions == ["IRC 904(j)(2)(B)"]


def test_only_a_joint_return_gets_600_and_a_surviving_spouse_does_not():
    """The trap the filing-status COLUMN hides.

    calc's _resolve_filing_status maps qualifying_surviving_spouse onto the
    married_filing_jointly RATE column, which is right for rates and WRONG here:
    904(j)(2)(B) conditions the $600 on "the case of a joint return", and a
    surviving spouse merely borrows the joint rate schedule (IRC 1(a)(2) via
    2(a)) without filing a joint return. Married filing separately is not a
    joint return either.
    """
    limits = {
        "married_filing_jointly": 600,
        "qualifying_surviving_spouse": 300,
        "married_filing_separately": 300,
        "head_of_household": 300,
        "single": 300,
    }
    for status, expected in limits.items():
        r = foreign_tax_credit_election(250, filing_status=status, **_INDEX_FUND)
        assert r.de_minimis_limit == expected, f"{status} -> {r.de_minimis_limit}"
    qss = foreign_tax_credit_election(450, filing_status="qualifying_surviving_spouse", **_INDEX_FUND)
    assert qss.form_1116_required is True
    assert "does not file a joint return" in qss.limit_basis


def test_the_limits_are_year_invariant_across_every_shipped_pack():
    """904(j) carries no inflation-adjustment provision (P.L. 105-34, 1997), and
    each year's own Instructions for Form 1116 restate the same two figures — so
    every year pack that ships the block ships $300/$600."""
    for year in (2019, 2020, 2021, 2022, 2023, 2024, 2025):
        single = foreign_tax_credit_election(1, filing_status="single",
                                             all_foreign_income_passive=True,
                                             all_reported_on_payee_statement=True, year=year)
        joint = foreign_tax_credit_election(1, filing_status="married_filing_jointly",
                                            all_foreign_income_passive=True,
                                            all_reported_on_payee_statement=True, year=year)
        assert (single.de_minimis_limit, joint.de_minimis_limit) == (300, 600), year
        assert f"i1116--{year}.pdf" in " ".join(c.url for c in single.citations)


def test_one_non_passive_dollar_kills_the_election_however_small_the_tax():
    """904(j)(2)(A): 'the ENTIRE amount of such individual's gross income ...
    from sources without the United States consists of qualified passive
    income'. $12 of tax does not save a return with foreign wages in it."""
    r = foreign_tax_credit_election(12, all_foreign_income_passive=False,
                                    all_reported_on_payee_statement=True, year=2023)
    assert r.form_1116_required is True
    assert r.failed_conditions == ["IRC 904(j)(2)(A) with 904(j)(3)(A)"]
    assert r.headroom == 288          # comfortably under the ceiling, and irrelevant


def test_tax_with_no_payee_statement_fails_even_when_passive_and_tiny():
    """904(j)(3)(A) and (B) both require the item to be 'shown on a payee
    statement furnished to the individual' — the foreign-bank-account case."""
    r = foreign_tax_credit_election(40, all_foreign_income_passive=True,
                                    all_reported_on_payee_statement=False, year=2023)
    assert r.form_1116_required is True
    assert r.failed_conditions == ["IRC 904(j)(3)(A) and (B), payee statement per 904(j)(3)(C)/6724(d)(2)"]


def test_estates_and_trusts_cannot_elect_at_all():
    """904(j)(3)(D): 'This subsection shall not apply to any estate or trust.'"""
    for entity in ("estate", "trust"):
        r = foreign_tax_credit_election(50, entity=entity, **_INDEX_FUND)
        assert r.form_1116_required is True
        assert r.failed_conditions == ["IRC 904(j)(3)(D)"]
        assert entity in r.conditions[3].detail
    with pytest.raises(ValueError, match="unknown entity"):
        foreign_tax_credit_election(50, entity="partnership", **_INDEX_FUND)


def test_availability_and_election_are_reported_separately():
    """904(j)(2)(C) is the taxpayer's own act, so a filer who QUALIFIES may still
    choose Form 1116 — the right call when there is an excess credit to carry."""
    r = foreign_tax_credit_election(250, elect=False, filing_status="single",
                                    excess_credit_if_form_1116=80, **_INDEX_FUND)
    assert r.election_available is True
    assert r.election_made is False
    assert r.form_1116_required is True and r.route == "form_1116"
    # failed_conditions covers the ELIGIBILITY conditions only, so it stays empty:
    # nothing about this return failed, the filer simply declined. The 904(j)(2)(C)
    # row records the choice, and the work string spells out why it is defensible.
    assert r.failed_conditions == []
    assert r.conditions[-1].statute == "IRC 904(j)(2)(C)" and r.conditions[-1].met is False
    assert "excess credit worth carrying" in r.conditions[-1].detail
    assert "The election was AVAILABLE and you declined it" in r.work
    # The forfeiture is still sized, because that is what the choice turns on.
    assert r.election_costs[0].startswith("CONCRETE COST HERE: $80 of excess credit")


def test_the_election_is_never_presented_as_free():
    """904(j)(1)(B) and (C) forfeit the 904(c) carryover in BOTH directions, and
    election_costs is populated on the ELECTING path too."""
    r = foreign_tax_credit_election(120, filing_status="single", **_INDEX_FUND)
    assert r.route == "schedule_3_election"
    costs = " ".join(r.election_costs)
    assert "904(j)(1)(B)" in costs and "904(j)(1)(C)" in costs
    assert "1-year carryback and 10-year carryforward is forfeited" in costs
    assert "901(k)" in costs                      # creditability is not waived
    assert "line 12 of Form 1116" in costs        # nor is the line-12 reduction
    # and a concrete forfeiture is promoted to the front when the caller can size it
    sized = foreign_tax_credit_election(120, filing_status="single",
                                        excess_credit_if_form_1116=95, **_INDEX_FUND)
    assert sized.election_costs[0].startswith("CONCRETE COST HERE: $95 of excess credit")


def test_foreign_tax_above_regular_tax_is_lost_permanently_under_the_election():
    """The election's own cap is 'the smaller of (a) your total foreign tax, or
    (b) your regular tax', and 904(j)(1)(B) then blocks carrying the remainder —
    so the excess is not deferred, it is gone."""
    r = foreign_tax_credit_election(280, filing_status="single", regular_tax=200, **_INDEX_FUND)
    assert r.route == "schedule_3_election"
    assert r.credit_on_schedule_3 == 200
    assert r.credit_lost_to_regular_tax_cap == 80
    assert r.election_costs[0].startswith("CONCRETE COST HERE: regular tax is smaller")
    assert "$80" in r.election_costs[0] and "unrecoverable in any other year" in r.election_costs[0]
    assert "is LOST" in r.work


def test_the_line_12_reduction_applies_before_the_dollar_test():
    """The reduction can pull a return back UNDER the ceiling — and the ORDER that
    makes that true is this op's reasoned reading, not a quoted rule.

    Reworded 2026-08-27: the assertion used to look for a string that called the
    order "the order the Instructions set". It is not — the Instructions sentence
    ("You are still required to reduce the taxes available for credit by any amount
    you would have entered on line 12 of Form 1116") sits under "If you make this
    election, the following rules apply", among the CONSEQUENCES of electing. The
    behaviour is unchanged and rests on 904(j)(2)'s word "creditable"; what changed
    is that the op no longer claims a source said so, and now reports BOTH bases
    whenever they disagree. See
    test_the_904j_ordering_is_labelled_an_interpretation_and_shows_both_verdicts.
    """
    over = foreign_tax_credit_election(340, filing_status="single", **_INDEX_FUND)
    assert over.election_available is False
    under = foreign_tax_credit_election(340, reduction_in_foreign_taxes=60,
                                        filing_status="single", **_INDEX_FUND)
    assert under.creditable_foreign_taxes == 280 and under.election_available is True
    note = next(a for a in under.input_assumptions if "ORDERING" in a)
    assert "NOT A QUOTED RULE" in note
    assert "THE TWO DISAGREE" in note        # gross 340 fails, net 280 passes
    # Form 1116 line 12's box is printed inside parentheses and takes the POSITIVE amount.
    with pytest.raises(ValueError, match="printed inside parentheses"):
        foreign_tax_credit_election(340, reduction_in_foreign_taxes=-60, **_INDEX_FUND)


def test_the_two_judgment_facts_are_refused_rather_than_guessed():
    """Defaulting either condition silently decides the election, so neither has
    a default — the roth_conversion `source` lesson."""
    with pytest.raises(ValueError, match=r"all_foreign_income_passive is required"):
        foreign_tax_credit_election(100, year=2023)
    with pytest.raises(ValueError, match=r"all_reported_on_payee_statement is required"):
        foreign_tax_credit_election(100, all_foreign_income_passive=True, year=2023)
    # Both messages have to name the law AND the way out.
    try:
        foreign_tax_credit_election(100, year=2023)
    except ValueError as exc:
        assert "904(j)(2)(A)" in str(exc) and "foreign wages" in str(exc)
    try:
        foreign_tax_credit_election(100, all_foreign_income_passive=True, year=2023)
    except ValueError as exc:
        assert "6724(d)(2)" in str(exc) and "1099-DIV" in str(exc)


def test_the_payee_statements_are_those_of_the_year():
    """Instructions for Form 1116, page 1. 2019 and 2020: "Form 1099-DIV, Form 1099-INT, Schedule K-1 (Form 1041), Schedule K-1
    (Form 1065), Schedule K-1 (Form 1120-S), or similar substitute statements"; from 2021: "... Schedule K-3 (Form 1065),
    Schedule K-3 (Form 1120-S), ..."."""
    for year in range(2019, 2027):
        schedule = "K-1" if year < 2021 else "K-3"
        other = "K-3" if year < 2021 else "K-1"
        named = f"Schedule K-1 (Form 1041), Schedule {schedule} (Form 1065), Schedule {schedule} (Form 1120-S)"
        with pytest.raises(ValueError) as refused:
            foreign_tax_credit_election(100, all_foreign_income_passive=True, year=year)
        assert named in str(refused.value) and f"{other} (Form 1065)" not in str(refused.value), year
        done = foreign_tax_credit_election(100, all_foreign_income_passive=True, all_reported_on_payee_statement=True, year=year)
        (said,) = [c.detail for c in done.conditions if "payee statement" in c.condition]
        assert f"{schedule} (1065) / {schedule} (1120-S)" in said, year


def test_a_year_without_the_ftc_block_says_what_to_add(planning_year, synthetic_provisional_pack):
    # JT0b: the block stripped from a scratch copy, whatever the planning pack ships (2026 gained it in JT1d).
    with pytest.raises(ValueError, match=r"credits\.foreign_tax_credit\.de_minimis_election"):
        foreign_tax_credit_election(100, all_foreign_income_passive=True, all_reported_on_payee_statement=True,
                                    year=planning_year, knowledge_dir=synthetic_provisional_pack(["credits"]))


def test_bad_amounts_and_statuses_are_refused_prescriptively():
    with pytest.raises(ValueError, match="creditable_foreign_taxes must be zero or more"):
        foreign_tax_credit_election(-5, **_INDEX_FUND)
    with pytest.raises(ValueError, match="unknown filing_status"):
        foreign_tax_credit_election(100, filing_status="mfj", **_INDEX_FUND)
    with pytest.raises(ValueError, match="regular_tax must be zero or more"):
        foreign_tax_credit_election(100, regular_tax=-1, **_INDEX_FUND)


def test_the_work_string_carries_every_condition_and_the_statute():
    r = foreign_tax_credit_election(412, filing_status="married_filing_jointly",
                                    regular_tax=18400, **_INDEX_FUND)
    for statute in ("904(j)(2)(A)", "904(j)(3)(A)", "904(j)(2)(B)", "904(j)(3)(D)", "904(j)(2)(C)"):
        assert statute in r.work, statute
    assert "NO FORM 1116" in r.work
    assert "Schedule 3 (Form 1040), Part I, line 1" in r.work
    assert r.citation.url.startswith("https://uscode.house.gov/")
    assert "does not exceed $300 ($600 in the case of a joint return)" in r.citation.source
    urls = [c.url for c in r.citations]
    assert any("/s904/" in u for u in urls) and any("/s901/" in u for u in urls)
    assert any("f1116--2023.pdf" in u for u in urls) and any("i1116--2023.pdf" in u for u in urls)
    # What the op does NOT decide is stated, so silence is never a clean bill.
    blob = " ".join(r.not_modeled)
    assert "904(a) limitation fraction" in blob and "Form 8689" in blob and "906" in blob

def test_the_904j_ordering_is_labelled_an_interpretation_and_shows_both_verdicts():
    """Phase I4 adversarial review, 2026-08-27: the op claimed an order its source does not set.

    ``reduction_in_foreign_taxes`` (Form 1116 line 12) is subtracted BEFORE the
    $300/$600 test, and the op used to call that "the order the Instructions set".
    It is not: the quoted sentence sits under "If you make this election, the
    following rules apply", i.e. among the CONSEQUENCES of electing. The reading
    still has a statutory basis — 904(j)(2) tests "creditable" taxes and a tax line
    12 removes was never creditable — but it is TAXPAYER-FAVOURABLE, so when the two
    bases disagree the op must say so instead of asserting a rule.
    """
    # Gross $320 fails the $300 test; net of a $40 line-12 reduction it passes.
    disagreeing = foreign_tax_credit_election(
        creditable_foreign_taxes=320, reduction_in_foreign_taxes=40,
        all_foreign_income_passive=True, all_reported_on_payee_statement=True, year=2025,
    )
    note = next(a for a in disagreeing.input_assumptions if "ORDERING" in a)
    assert "NOT A QUOTED RULE" in note
    assert "$280.00" in note and "$320.00" in note          # both bases are shown
    assert "THE TWO DISAGREE" in note                        # and the conflict is called out
    assert "904(j)(2)" in note                               # with the statutory basis for the choice

    # When the order cannot change the outcome, the note says that instead of alarming.
    agreeing = foreign_tax_credit_election(
        creditable_foreign_taxes=200, reduction_in_foreign_taxes=40,
        all_foreign_income_passive=True, all_reported_on_payee_statement=True, year=2025,
    )
    calm = next(a for a in agreeing.input_assumptions if "ORDERING" in a)
    assert "does not change the outcome here" in calm


def test_the_election_op_defaults_to_a_year_it_can_actually_answer():
    """Phase I4 review: the default year was 2026, the one year with no 904(j) block.

    knowledge/federal/2026.yaml is `provisional: planning_only` and ships no
    credits.foreign_tax_credit block, so calling the op with its own documented
    defaults ALWAYS raised. And form_1116_pack_key was unconditional interpolation,
    so 2019-2022 named a pack that does not exist.
    """
    ok = foreign_tax_credit_election(
        creditable_foreign_taxes=250, all_foreign_income_passive=True,
        all_reported_on_payee_statement=True,
    )
    assert ok.election_available is True
    assert ok.form_1116_pack_key == "formpacks/federal/2025/f1116"
    for year in (2019, 2020, 2021, 2022):
        early = foreign_tax_credit_election(
            creditable_foreign_taxes=250, all_foreign_income_passive=True,
            all_reported_on_payee_statement=True, year=year,
        )
        assert early.form_1116_pack_key is None, year



# ── JF4: the FICA tiers read W-2 boxes 3 + 7 and 5; the safe harbor reads the statute's inputs ──
from taxfill_core.calc import estimated_tax_safe_harbor, magi_ladder, marginal_dollar_savings  # noqa: E402,I001
from taxfill_core.knowledge import form_line, form_line_entry  # noqa: E402


def test_jf4_the_marginal_tier_reads_box_3_against_the_base_and_box_5_against_the_threshold():
    # Head of household 2026: boxes 3 + 7 at or above the $184,500 base, so SS is capped either way;
    # the 0.9% turns on box 5 against the $200,000 Form 8959 threshold.
    over = marginal_dollar_savings(150_000, filing_status="head_of_household", year=2026,
                                   ss_wages=185_000, medicare_wages=215_000)
    under = marginal_dollar_savings(150_000, filing_status="head_of_household", year=2026,
                                    ss_wages=185_000, medicare_wages=190_000)
    hsa = {r.bucket: r for r in over.rows}["hsa_payroll"]
    assert hsa.fica_saving == Decimal("0.0235")
    assert {r.bucket: r for r in under.rows}["hsa_payroll"].fica_saving == Decimal("0.0145")
    assert "stood in" not in over.fica_tier
    # The one-figure input still works, and says which boxes it stood in for.
    legacy = marginal_dollar_savings(150_000, 190_000, "head_of_household", 2026)
    assert "stood in for W-2 boxes 3 + 7 and box 5" in legacy.fica_tier
    with pytest.raises(ValueError, match="ss_wages and medicare_wages"):
        marginal_dollar_savings(150_000, filing_status="single", year=2026)


def test_jf4_hsa_payroll_half_keys_the_tier_on_the_filing_status_threshold():
    # MFJ: $230,000 of box 5 is over the status-blind $200,000 WITHHOLDING threshold but under the
    # $250,000 joint TAX threshold — the dollar saves Medicare 1.45% only.
    joint = hsa_deduction("family", year=2026, personal_contributions=8_000, ss_wages=230_000,
                          medicare_wages=230_000, filing_status="married_filing_jointly", knowledge_dir=KNOWLEDGE_DIR)
    assert joint.fica_saving_forgone == Decimal("8000") * Decimal("0.0145")
    assert "married_filing_jointly Form 8959 threshold of $250,000" in joint.fica_tier
    # No filing status: the old withholding-threshold tier, which names itself an upper bound.
    blind = hsa_deduction("family", year=2026, personal_contributions=8_000, ss_wages=230_000,
                          medicare_wages=230_000, knowledge_dir=KNOWLEDGE_DIR)
    assert blind.fica_saving_forgone == Decimal("8000") * Decimal("0.0235") and "UPPER BOUND" in blind.fica_tier


def test_jf4_magi_ladder_measures_the_8959_row_on_box_5():
    r = magi_ladder(180_000, "single", 2025, medicare_wages=205_000)
    row = next(x for x in r.rows if x.test.startswith("Additional Medicare Tax"))
    assert row.magi_used == 205_000 and row.position == "above" and "standing in" not in row.definition
    legacy = magi_ladder(180_000, "single", 2025, wages=195_000)
    row = next(x for x in legacy.rows if x.test.startswith("Additional Medicare Tax"))
    assert row.magi_used == 195_000 and "standing in for W-2 box 5" in row.definition


def test_jf4_the_safe_harbor_counts_the_excess_ss_credit_as_withholding():
    # IRC 31(b)(1): the credit is "considered an amount withheld at source".
    r = estimated_tax_safe_harbor(32_000, 26_000, "single", 2026, excess_ss_credit=900)
    assert r.inputs["excess_ss_credit"] == 900
    assert "expected withholding $26,900" in r.work and "31(b)(1)" in r.work


def test_jf4_refundable_credits_and_withheld_additional_medicare_come_off_the_tax():
    # IRC 6654(f)(4): the tax is net of the part IV credits other than section 31's.
    r = estimated_tax_safe_harbor(32_000, 20_000, "single", 2026, refundable_credits=2_500)
    assert r.current_year_prong == round(0.90 * 29_500)
    # IRC 6654(m): the Additional Medicare Tax counts "(to the extent not withheld)".
    m = estimated_tax_safe_harbor(32_000, 20_000, "single", 2026, additional_medicare_withheld=540)
    assert m.current_year_prong == round(0.90 * (32_000 - 540)) and "6654(m)" in m.work


def test_jf4_the_work_cites_ratable_deeming_and_reads_the_prior_lines_off_that_years_face():
    r = estimated_tax_safe_harbor(32_000, 26_000, "single", 2026)
    assert "6654(g)(1)" in r.work and "an equal part of such amount shall be deemed paid on each due date" in r.work
    # 2026's prior year is 2025, whose Form 1040 moved AGI to line 11a.
    assert f"line {form_line(2025, 'f1040.agi')} AGI" in r.work and form_line(2025, "f1040.agi") == "11a"
    assert form_line(2024, "f1040.agi") == "11" and form_line(2019, "f1040.total_tax") == "16"


def test_jf4_safe_harbor_inputs_come_off_the_estimate_ledger():
    from taxfill_core.estimate import IncomeSnapshot, estimate_refund, safe_harbor_inputs_from_estimate  # noqa: PLC0415
    from taxfill_core.schemas.profile import Answer, Household, Profile, Provenance  # noqa: PLC0415
    us = Provenance.user_stated()
    profile = Profile(household=Household(filing_status=Answer(value="single", provenance=us),
                                          marital_status=Answer(value="unmarried", provenance=us)))
    income = IncomeSnapshot(wages=260_000, federal_withholding=55_000, medicare_wages=260_000,
                            medicare_tax_withheld=[4_310], ss_withheld_by_employer=[7_000, 6_000])
    est = estimate_refund(profile, 2025, income)
    inputs = safe_harbor_inputs_from_estimate(est)
    total = next(ln.amount for ln in est.composition if ln.slot == "total_tax")
    assert inputs["projected_tax"] == total and inputs["expected_withholding"] == 55_000
    assert inputs["additional_medicare_withheld"] == 540 and inputs["excess_ss_credit"] > 0
    assert inputs["refundable_credits"] == 0
    r = estimated_tax_safe_harbor(**inputs, filing_status="single", year=2025)
    assert r.inputs["additional_medicare_withheld"] == 540


def test_f2_estimated_payments_stay_out_of_the_safe_harbor_withholding():
    # F2 repro: 1040-ES payments folded into federal_withholding were deemed paid ratably and shrank the
    # 6654(e)(1) $1,000 balance (measured after section 31 withholding only).
    from taxfill_core.estimate import (  # noqa: PLC0415
        IncomeSnapshot,
        W2Facts,
        estimate_refund,
        safe_harbor_inputs_from_estimate,
    )
    from taxfill_core.schemas.profile import Answer, Household, Profile, Provenance  # noqa: PLC0415
    us = Provenance.user_stated()
    profile = Profile(household=Household(filing_status=Answer(value="single", provenance=us),
                                          marital_status=Answer(value="unmarried", provenance=us)))
    w2 = W2Facts(employer="Demo Corp", box1=70_000, box2=4_000, box3=70_000, box4=4_340, box5=70_000,
                 box6=1_015)
    split = estimate_refund(profile, 2025, IncomeSnapshot(w2s=[w2], estimated_payments=8_000))
    legacy = estimate_refund(profile, 2025, IncomeSnapshot(w2s=[w2], federal_withholding=12_000))
    assert (split.low, split.point, split.high) == (legacy.low, legacy.point, legacy.high)
    inputs = safe_harbor_inputs_from_estimate(split)
    assert inputs["expected_withholding"] == 4_000 and "estimated_payments" not in inputs
    assert inputs["projected_tax"] - inputs["expected_withholding"] >= 1_000
    r = estimated_tax_safe_harbor(**inputs, filing_status="single", year=2025)
    assert r.estimated_payments_required is True
    folded = estimated_tax_safe_harbor(**safe_harbor_inputs_from_estimate(legacy), filing_status="single", year=2025)
    assert folded.estimated_payments_required is False


def test_jf4_the_prior_year_prong_is_net_of_that_years_refundable_credits():
    # The 2025 Instructions for Form 2210: "To figure your 2024 tax, first add the amounts listed in (1)
    # below, then subtract from that total amount the refundable credits listed in (2)".
    r = estimated_tax_safe_harbor(40_000, 20_000, "single", 2025, prior_year_agi=120_000,
                                  prior_year_total_tax=25_000, prior_year_refundable_credits=3_000)
    assert r.prior_year_prong == 22_000 and "subtract from that total amount the refundable credits" in r.work


# ── JT1a: PTC 2026 — the 400% cliff returns (Rev. Proc. 2025-25; OBBBA §71305) ──


def test_jt1a_the_2026_table_is_rev_proc_2025_25_with_a_bounded_top_band():
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    ptc = load_knowledge("federal", 2026).tax.ptc
    assert [(b.fpl_pct_at_least, b.fpl_pct_less_than, str(b.initial), str(b.final))
            for b in ptc.applicable_percentage_table] == [
        (0, 133, "0.0210", "0.0210"), (133, 150, "0.0314", "0.0419"), (150, 200, "0.0419", "0.0660"),
        (200, 250, "0.0660", "0.0844"), (250, 300, "0.0844", "0.0996"), (300, 401, "0.0996", "0.0996")]
    assert ptc.no_400_pct_cliff is False and ptc.repayment_limitation == []
    # The 2025 HHS guidelines (FR Doc. 2025-01377) back line 4.
    fpl = ptc.federal_poverty_line
    assert (fpl.guidelines_year, fpl.contiguous_48_and_dc.household_size[1], fpl.contiguous_48_and_dc.per_additional_person,
            fpl.alaska.household_size[1], fpl.hawaii.household_size[1]) == (2025, 15_650, 5_500, 19_550, 17_990)


@pytest.mark.parametrize("income, fpl_pct, ptc", [
    (62_444, 399, 1_781),   # 62,444 / 15,650 = 399.0%: 9.96% x 62,444 = 6,219 -> 8,000 - 6,219
    (62_600, 400, 1_765),   # exactly 400%: "not more than 400%" keeps the 9.96% figure
    (62_601, 401, 0),       # 400.006%: MORE than 400% -> 401 -> not eligible
])
def test_jt1a_399_400_401_percent_fpl(income, fpl_pct, ptc):
    r = ptc_annual(income, 1, 7_000, 8_000, annual_aptc=0, year=2026)
    assert (r.fpl_pct, r.ptc) == (fpl_pct, ptc)
    if fpl_pct == 401:
        assert r.applicable_figure is None and r.contribution is None
        assert "not eligible" in r.work


def test_jt1a_the_401_test_reads_the_untruncated_income():
    # Worksheet 2 asks whether line 1 is MORE than 400% of the FPL before any truncation: 400.006% is 401.
    r = ptc_annual(62_601, 1, 7_000, 8_000, year=2026)
    assert r.fpl_pct == 401 and r.ptc == 0
    # 2025 had no cliff, so the same reading priced at the open top band's 8.5%.
    r25 = ptc_annual(60_241, 1, 7_000, 8_000, year=2025)   # 60,241 / 15,060 = 400.006%
    assert r25.fpl_pct == 401 and r25.applicable_figure == Decimal("0.0850")


def test_jt1a_every_2026_repayment_is_uncapped():
    # 25,000 / 15,650 = 159%: in 2025 a single filer below 200% repaid at most $375; in 2026 the whole excess.
    r = ptc_annual(25_000, 1, 7_000, 6_000, annual_aptc=6_000, year=2026)
    assert r.repayment == 6_000 - r.ptc > 375
    assert "NO repayment limitation" in r.work and "Rev. Proc. 2025-32" in r.work
    over = ptc_annual(70_000, 1, 7_000, 6_000, annual_aptc=3_000, year=2026)
    assert (over.ptc, over.repayment) == (0, 3_000)


def test_jt1a_the_monthly_method_over_the_cliff():
    m = ptc_monthly(70_000, 1, monthly=[{"premium": 500, "slcsp": 500, "aptc": 250}] * 12, year=2026)
    assert (m.ptc, m.repayment, m.monthly_contribution, m.months_covered) == (0, 3_000, None, 12)


def test_jt1a_the_schema_pairs_the_cliff_with_the_top_band():
    from taxfill_core.knowledge import PtcParams, load_knowledge  # noqa: PLC0415

    data = load_knowledge("federal", 2026).tax.ptc.model_dump()
    with pytest.raises(ValueError, match="bounded"):
        PtcParams.model_validate({**data, "applicable_percentage_table": [
            *data["applicable_percentage_table"][:-1], {**data["applicable_percentage_table"][-1], "fpl_pct_less_than": None}]})
    open_2025 = load_knowledge("federal", 2025).tax.ptc.model_dump()
    with pytest.raises(ValueError, match="no upper bound"):
        PtcParams.model_validate({**open_2025, "applicable_percentage_table": [
            *open_2025["applicable_percentage_table"][:-1],
            {**open_2025["applicable_percentage_table"][-1], "fpl_pct_less_than": 500}]})


# ── JT1b: dependent care 2026 — the status-keyed second leg (IRC 21(a)(2) as amended) ──

# The draft 2026 Instructions for Form 2441, "2026 Phaseout Schedule": (over, but not over, decimal) per column.
_JT1B_JOINT = [(0, 15_000, "0.50")] + [(15_000 + 2_000 * k, 17_000 + 2_000 * k, f"0.{49 - k}") for k in range(14)] + [
    (43_000, 150_000, "0.35")] + [(150_000 + 4_000 * k, 154_000 + 4_000 * k, f"0.{34 - k}") for k in range(14)] + [
    (206_000, None, "0.20")]
_JT1B_OTHER = [(0, 15_000, "0.50")] + [(15_000 + 2_000 * k, 17_000 + 2_000 * k, f"0.{49 - k}") for k in range(14)] + [
    (43_000, 75_000, "0.35")] + [(75_000 + 2_000 * k, 77_000 + 2_000 * k, f"0.{34 - k}") for k in range(14)] + [
    (103_000, None, "0.20")]


def test_jt1b_the_goldens_are_the_drafts_rows():
    # A few rows read straight off the printed schedule, so the generated lists cannot drift from it.
    assert _JT1B_JOINT[15] == (43_000, 150_000, "0.35") and _JT1B_JOINT[16] == (150_000, 154_000, "0.34")
    assert _JT1B_JOINT[-2] == (202_000, 206_000, "0.21") and _JT1B_OTHER[-2] == (101_000, 103_000, "0.21")
    assert _JT1B_OTHER[16] == (75_000, 77_000, "0.34")


@pytest.mark.parametrize("status, rows", [("married_filing_jointly", _JT1B_JOINT), ("head_of_household", _JT1B_OTHER),
                                          ("single", _JT1B_OTHER)])
def test_jt1b_every_row_of_the_2026_phaseout_schedule(status, rows):
    for over, not_over, decimal in rows:
        for agi in ([over + 1] if not_over is None else [over + 1, not_over]):
            r = dependent_care_credit(3_000, 1, 200_000, spouse_earned_income=200_000, agi=agi,
                                      filing_status=status, year=2026)
            assert r.applicable_percentage == Decimal(decimal), (status, agi, r.applicable_percentage, decimal)


def test_jt1b_the_2026_block_and_the_exclusion():
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    dc = load_knowledge("federal", 2026).tax.dependent_care
    assert [(leg.starts_above_agi, str(leg.from_rate), str(leg.to_rate), leg.per_agi_step, leg.applies_to)
            for leg in dc.phase_downs] == [(15_000, "0.50", "0.35", 2_000, "all"),
                                           (150_000, "0.35", "0.20", 4_000, "joint"),
                                           (75_000, "0.35", "0.20", 2_000, "non_joint")]
    assert (dc.dependent_care_benefits.exclusion_max, dc.dependent_care_benefits.exclusion_max_mfs) == (7_500, 3_750)
    assert (dc.expense_cap.one_qualifying_person, dc.expense_cap.two_or_more_qualifying_persons) == (3_000, 6_000)
    # 2025 keeps its one leg and $5,000: no year borrows the other's slide.
    d25 = load_knowledge("federal", 2025).tax.dependent_care
    assert [leg.applies_to for leg in d25.phase_downs] == ["all"] and d25.dependent_care_benefits.exclusion_max == 5_000


def test_jt1b_a_joint_and_a_single_return_part_at_75000():
    joint = dependent_care_credit(6_000, 2, 200_000, spouse_earned_income=200_000, agi=90_000,
                                  filing_status="married_filing_jointly", year=2026)
    single = dependent_care_credit(6_000, 2, 200_000, agi=90_000, filing_status="single", year=2026)
    assert (joint.applicable_percentage, joint.credit) == (Decimal("0.35"), 2_100)
    assert (single.applicable_percentage, single.credit) == (Decimal("0.27"), 1_620)


# ── Phase J JT1d: the 2026 credits block (Rev. Proc. 2025-32 §§4.05-4.06) ──

# Rev. Proc. 2025-32 §4.06(1), transcribed: (earned income amount, maximum credit, threshold phaseout MFJ, completed
# MFJ, threshold other, completed other) for none / one / two / three or more qualifying children.
_JT1D_EITC = {
    "0": (8_680, 664, 18_140, 26_820, 10_860, 19_540),
    "1": (13_020, 4_427, 31_160, 58_863, 23_890, 51_593),
    "2": (18_290, 7_316, 31_160, 65_899, 23_890, 58_629),
    "3+": (18_290, 8_231, 31_160, 70_244, 23_890, 62_974),
}
# IRC 32(b)(1): (credit percentage, phaseout percentage).
_JT1D_PCT = {"0": ("0.0765", "0.0765"), "1": ("0.34", "0.1598"), "2": ("0.40", "0.2106"), "3+": ("0.45", "0.2106")}


def test_jt1d_the_2026_credits_block_is_rev_proc_2025_32():
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    pack = load_knowledge("federal", 2026)
    ctc = pack.credits.child_tax_credit
    assert (ctc["per_qualifying_child"], ctc["additional_ctc_refundable_cap_per_child"],
            ctc["credit_for_other_dependents"]) == (2_200, 1_700, 500)
    assert ctc["magi_phaseout_threshold"]["married_filing_jointly"] == 400_000
    assert {v for k, v in ctc["magi_phaseout_threshold"].items() if k != "married_filing_jointly"} == {200_000}
    assert ctc["qualifying_child_age_test"] == "under age 17 at the end of 2026"
    eitc_cfg = pack.credits.earned_income_tax_credit
    assert eitc_cfg["investment_income_limit"] == 12_200
    for n, row in _JT1D_EITC.items():
        got = eitc_cfg["by_qualifying_children"][n]
        assert (got["earned_income_amount"], got["max_credit"], got["phaseout_begins_mfj"], got["phaseout_complete_mfj"],
                got["phaseout_begins_other"], got["phaseout_complete_other"]) == row, n
    ftc = pack.credits.foreign_tax_credit["de_minimis_election"]["creditable_foreign_taxes_limit"]
    assert (ftc["joint_return"], ftc["other"]) == (600, 300)       # IRC 904(j)(2)(B), not indexed
    assert "credits" not in pack.provisional.blocks_deliberately_absent


@pytest.mark.parametrize("n", sorted(_JT1D_EITC))
def test_jt1d_the_eitc_table_agrees_with_irc_32b(n):
    # The only 2026 EITC source is the revenue procedure, so the table is checked against the statute's own
    # arithmetic: maximum = earned income amount x credit percentage; completed = threshold + maximum / phaseout %.
    earned, maximum, begins_mfj, complete_mfj, begins, complete = _JT1D_EITC[n]
    credit_pct, phaseout_pct = (Decimal(x) for x in _JT1D_PCT[n])
    assert irs_round(earned * credit_pct) == maximum
    for b, c in ((begins, complete), (begins_mfj, complete_mfj)):
        assert abs(b + Decimal(maximum) / phaseout_pct - c) <= 1, (n, b, c)


def test_jt1d_the_2026_ops_price_the_credits():
    ctc = child_tax_credit(2, 1, 90_000, 3_000, 90_000, "married_filing_jointly", 2026)
    assert (ctc.ctc_odc_total, ctc.nonrefundable_used, ctc.actc_refundable, ctc.actc_cap_per_child) == (4_900, 3_000, 1_900, 1_700)
    # Phase-out: $50 per $1,000 or fraction over $200,000 (single) — $200,001 is one step.
    assert child_tax_credit(1, 0, 200_001, 10_000, 200_001, "single", 2026).phaseout_reduction == 50
    assert eitc(18_290, 18_290, 2, "single", 2026).eitc == 7_316               # the plateau
    assert eitc(20_000, 20_000, 0, "single", 2026).eitc == 0                    # past 19,540
    over = eitc(20_000, 20_000, 1, "single", 2026, investment_income=12_201)
    assert over.eitc == 0 and "$12,200" in over.disqualified_reason


# ── The EITC is the EIC Table (2019-2026; found by the JT1d second pass, 2026-09-27) ──
# Cells read off each year's printed EIC Table — (year, band start, children key, MFJ column?, printed credit) —
# chosen where the old ratio approximation missed by $1, plus the kink bands that print the maximum.
_EIC_TABLE_CELLS = [
    (2019, 8_700, "0", False, 524), (2021, 11_650, "0", False, 1_493), (2021, 30_000, "1", False, 1_939),
    (2023, 22_000, "2", False, 6_506), (2023, 30_000, "1", False, 2_642), (2023, 28_000, "2", False, 5_242),
    (2025, 6_400, "0", False, 492), (2025, 10_850, "0", False, 629), (2025, 10_850, "0", True, 649),
    (2025, 30_450, "1", False, 3_189),
    (2026, 6_400, "0", True, 492), (2026, 10_850, "0", False, 664), (2026, 18_250, "2", False, 7_316),
    (2026, 18_250, "3+", True, 8_231), (2026, 31_150, "1", True, 4_427), (2026, 31_150, "2", False, 5_782),
]


@pytest.mark.parametrize(("year", "lo", "key", "mfj", "printed"), _EIC_TABLE_CELLS)
def test_the_eitc_is_the_eic_table(year, lo, key, mfj, printed):
    n = {"0": 0, "1": 1, "2": 2, "3+": 3}[key]
    status = "married_filing_jointly" if mfj else "single"
    for amount in (lo, lo + 25, lo + 49):                     # anywhere in the $50 band
        assert eitc(amount, amount, n, status, year).eitc == printed, (year, lo, key, mfj, amount)


# Under the table, for the band in which the credit ends — (children, MFJ column?, at least, but less than, credit): "If the
# amount you are looking up from the worksheet is at least $50,400 but less than $50,434, ... your credit is $3. If the amount
# ... is $50,434 or more, ... you can't take the credit." Instructions for Form 1040: 2019 pp. 48-54, 2020 pp. 51-56, 2021
# pp. 50-56, 2022 pp. 48-55, 2023 pp. 49-57, 2024 pp. 49-56, 2025 pp. 52-60; Publication 1040 (2026) pp. 19-27. The table of
# 2019 prints $0 for its other two such bands (46,700, two children; 55,950, three, joint) and has no note for them.
_EIC_TABLE_NOTES = {
    2019: [(0, False, 15_550, 15_570, 1), (0, True, 21_350, 21_370, 1), (1, False, 41_050, 41_094, 3),
           (1, True, 46_850, 46_884, 3), (2, True, 52_450, 52_493, 5), (3, False, 50_150, 50_162, 1)],
    2020: [(0, False, 15_800, 15_820, 1), (0, True, 21_700, 21_710, 0), (1, False, 41_750, 41_756, 0),
           (1, True, 47_600, 47_646, 4), (2, False, 47_400, 47_440, 4), (2, True, 53_300, 53_330, 3),
           (3, False, 50_950, 50_954, 0), (3, True, 56_800, 56_844, 5)],
    2021: [(0, False, 21_400, 21_430, 2), (0, True, 27_350, 27_380, 2), (1, False, 42_150, 42_158, 1),
           (1, True, 48_100, 48_108, 1), (2, False, 47_900, 47_915, 2), (2, True, 53_850, 53_865, 2),
           (3, False, 51_450, 51_464, 2), (3, True, 57_400, 57_414, 2)],
    2022: [(0, False, 16_450, 16_480, 1), (0, True, 22_600, 22_610, 0), (1, False, 43_450, 43_492, 3),
           (1, True, 49_600, 49_622, 2), (2, False, 49_350, 49_399, 5), (2, True, 55_500, 55_529, 3),
           (3, False, 53_050, 53_057, 1), (3, True, 59_150, 59_187, 4)],
    2023: [(0, False, 17_600, 17_640, 2), (0, True, 24_200, 24_210, 0), (1, False, 46_550, 46_560, 1),
           (1, True, 53_100, 53_120, 2), (2, False, 52_900, 52_918, 2), (2, True, 59_450, 59_478, 3),
           (3, False, 56_800, 56_838, 4), (3, True, 63_350, 63_398, 5)],
    2024: [(0, False, 18_550, 18_591, 2), (0, True, 25_500, 25_511, 0), (1, False, 49_050, 49_084, 3),
           (1, True, 56_000, 56_004, 0), (2, False, 55_750, 55_768, 2), (2, True, 62_650, 62_688, 4),
           (3, False, 59_850, 59_899, 5), (3, True, 66_800, 66_819, 2)],
    2025: [(0, False, 19_100, 19_104, 0), (0, True, 26_200, 26_214, 1), (1, False, 50_400, 50_434, 3),
           (1, True, 57_550, 57_554, 0), (2, False, 57_300, 57_310, 1), (2, True, 64_400, 64_430, 3),
           (3, False, 61_550, 61_555, 1), (3, True, 68_650, 68_675, 3)],
    2026: [(0, False, 19_500, 19_540, 2), (0, True, 26_800, 26_820, 1), (1, False, 51_550, 51_593, 3),
           (1, True, 58_850, 58_863, 1), (2, False, 58_600, 58_629, 3), (2, True, 65_850, 65_899, 5),
           (3, False, 62_950, 62_974, 2), (3, True, 70_200, 70_244, 5)],
}
_NOTE_CASES = [(year, *note) for year, notes in _EIC_TABLE_NOTES.items() for note in notes]


@pytest.mark.parametrize(("year", "n", "mfj", "first", "end", "credit"), _NOTE_CASES)
def test_the_band_in_which_the_credit_ends_gives_the_note(year, n, mfj, first, end, credit):
    status = "married_filing_jointly" if mfj else "single"

    def due(earned, agi=None):
        return eitc(earned, earned if agi is None else agi, n, status, year)
    assert [due(x).eitc for x in (first, end - 1, f"{end - 1}.99", end, end + 1, first + 49, first + 50)] == [credit] * 3 + [0] * 4
    assert due(first - 1).eitc > credit
    # EIC Worksheet A: the adjusted gross income is looked up too, and the smaller counts.
    assert due(first - 3_000, first).eitc == credit and due(first - 3_000, end).eitc == 0
    assert due(first, first - 3_000).eitc == credit
    told = f"The credit ends at ${end:,}: the last band, ${first:,}-${end:,}, is priced at its midpoint too"
    assert told in due(first).work and "The credit ends at" not in due(first - 1).work


def test_the_estimate_reads_the_same_notes():
    from taxfill_core.estimate import _eitc_amount  # noqa: PLC0415
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    cfg = load_knowledge("federal", 2025).credits.earned_income_tax_credit
    assert [_eitc_amount(cfg, "head_of_household", x, Decimal(x), 1) for x in (50_410, 50_434)] == [3, 0]


def test_the_notes_are_all_there():
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    ends = {(year, n, mfj, row[f"phaseout_complete_{'mfj' if mfj else 'other'}"])
            for year in range(2019, 2027) for mfj in (False, True)
            for n, row in enumerate(load_knowledge("federal", year).credits.earned_income_tax_credit["by_qualifying_children"].values())}
    noted = {(year, n, mfj, end) for year, n, mfj, _, end, _ in _NOTE_CASES}
    assert noted <= ends and ends - noted == {(2019, 2, False, 46_703), (2019, 3, True, 55_952)}
    assert [eitc(x, x, 2, "single", 2019).eitc for x in (46_699, 46_700, 46_702, 46_703)] == [6, 0, 0, 0]
    assert [eitc(x, x, 3, "married_filing_jointly", 2019).eitc for x in (55_949, 55_950, 55_951, 55_952)] == [6, 0, 0, 0]
    assert "(the table gives it in a note, or as $0)" in eitc(46_700, 46_700, 2, "single", 2019).work


def test_every_year_carries_the_eic_table_rule():
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    for year in range(2019, 2027):
        cfg = load_knowledge("federal", year).credits.earned_income_tax_credit
        table = cfg["eic_table"]
        assert table["band_width"] == 50 and table["phaseout_from"] in ("rounded_maximum", "unrounded_maximum")
        assert table["phaseout_from"] == ("unrounded_maximum" if year <= 2023 else "rounded_maximum")
        assert "cells" in table["verified"] and table["source_url"].startswith("https://www.irs.gov/pub/")
        for key, row in cfg["by_qualifying_children"].items():
            expected = {"0": ("0.153" if year == 2021 else "0.0765",) * 2, "1": ("0.34", "0.1598"),
                        "2": ("0.40", "0.2106"), "3+": ("0.45", "0.2106")}[key]
            assert (row["credit_rate"], row["phaseout_rate"]) == expected, (year, key)
            # The printed maximum is the credit rate times the earned income amount, rounded (IRC 32(b)).
            assert irs_round(Decimal(row["credit_rate"]) * row["earned_income_amount"]) == row["max_credit"], (year, key)


def test_worksheet_a_takes_the_smaller_of_the_two_lookups():
    # AGI over the threshold and above earned income: the table on AGI is the smaller (EIC Worksheet A).
    r = eitc(20_000, 30_000, 1, "single", 2026)
    assert r.eitc == eitc(30_000, 30_000, 1, "single", 2026).eitc < eitc(20_000, 20_000, 1, "single", 2026).eitc
    assert r.phase == "out" and "EIC Worksheet A" in r.work
    # AGI below the threshold is never looked up.
    assert eitc(20_000, 21_000, 1, "single", 2026).eitc == 4_427


@pytest.mark.network
@pytest.mark.parametrize("year", list(range(2019, 2027)))
def test_every_cell_of_the_printed_eic_table(year):
    """Re-read the year's printed EIC Table and price every cell (the 2026 row re-downloads the draft, so a newer
    draft or the final i1040gi's table is checked the day it posts)."""
    import re  # noqa: PLC0415

    from pypdf import PdfReader  # noqa: PLC0415

    from taxfill_core.fetch import OfflineFetchError, fetch_blank  # noqa: PLC0415
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    cfg = load_knowledge("federal", year).credits.earned_income_tax_credit
    url = cfg["eic_table"]["source_url"]
    try:
        pdf = fetch_blank(url, force="irs-dft" in url)
    except OfflineFetchError as exc:
        pytest.skip(str(exc))
    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf)).pages)
    text = text[text.index(f"{year} Earned Income Credit (EIC)"):]
    num = r"(\d{1,3}(?:,\d{3})*|0)"
    rows = [[int(x.replace(",", "")) for x in m.groups()]
            for m in (re.fullmatch(r"\s*" + r"\s+".join([num] * 10) + r"\s*", line) for line in text.splitlines()) if m]
    assert len(rows) > 1_000
    from taxfill_core.calc import eic_table_amount  # noqa: PLC0415

    columns = [(key, mfj) for mfj in (False, True) for key in ("0", "1", "2", "3+")]
    bad = [(lo, key, mfj, printed)
           for lo, _hi, *cells in rows
           for (key, mfj), printed in zip(columns, cells)
           if eic_table_amount(Decimal(lo), cfg["by_qualifying_children"][key], mfj, cfg["eic_table"]) != printed]
    assert bad == [], f"{len(bad)} cells differ, e.g. {bad[:5]}"
    said = re.findall(r"at least \$([\d,]+) but less than \$([\d,]+), and you have (no|one|two|three) .*?your credit (?:is )?\$(\d+)",
                      re.sub(r"\s+", " ", text))
    printed_notes = {(("no", "one", "two", "three").index(n), *(int(x.replace(",", "")) for x in (first, end, credit)))
                     for first, end, n, credit in said}
    assert printed_notes == {(n, first, end, credit) for n, _, first, end, credit in _EIC_TABLE_NOTES[year]}


# ── Phase J JT2a: the 2026 Tax Table pass, SALT, the §68 screen, student loan interest, taxable Social Security ──

# Cells of the DRAFT Pub 1040 (2026) Tax Table (Aug 28, 2026) at the row-width edges: (at least, single, MFJ, MFS,
# HOH). All 8,248 of its cells agreed with the engine on 2026-09-27.
_JT2A_TAX_TABLE = [
    (0, 0, 0, 0, 0), (5, 1, 1, 1, 1), (15, 2, 2, 2, 2), (25, 4, 4, 4, 4), (50, 6, 6, 6, 6),
    (2_975, 299, 299, 299, 299), (3_000, 303, 303, 303, 303), (12_450, 1_249, 1_248, 1_249, 1_248),
    (24_800, 2_731, 2_483, 2_731, 2_625), (50_400, 5_806, 5_555, 5_806, 5_697),
    (99_950, 16_707, 11_501, 16_707, 14_896),
]


@pytest.mark.parametrize("row", _JT2A_TAX_TABLE)
def test_jt2a_the_2026_tax_table_edges(row):
    lo, *cells = row
    for status, printed in zip(("single", "married_filing_jointly", "married_filing_separately",
                                "head_of_household"), cells):
        assert tax_from_taxable_income(lo, status, 2026).tax == printed, (lo, status)


def test_jt2a_the_2026_blocks_and_their_passes():
    from taxfill_core.knowledge import load_knowledge  # noqa: PLC0415

    pack = load_knowledge("federal", 2026)
    assert pack.tax.salt_cap == {**pack.tax.salt_cap, "cap": 40_400, "cap_mfs": 20_200}
    assert pack.tax.salt_cap["phase_down"]["magi_threshold"] == 505_000
    lim = pack.tax.itemized_limitation
    assert (lim["reduction_numerator"], lim["reduction_denominator"], lim["schedule_a_screen_over"]) == (2, 37, 384_350)
    passes = {b for p in pack.provisional.second_passes for b in p.verified_blocks}
    assert {"tax_table.row_bands", "taxable_social_security", "salt_cap"} <= passes
    assert not {"taxable_social_security", "student_loan_interest"} & set(pack.provisional.blocks_deliberately_absent)


def test_jt2a_every_prior_year_block_is_present_or_declared_absent(planning_year):
    # The discipline: a planning pack either carries each block the year before carried, or declares it absent —
    # the 2026 pack once shipped without salt_cap and said nothing.
    import yaml  # noqa: PLC0415

    from taxfill_core.datadir import knowledge_dir  # noqa: PLC0415

    base = knowledge_dir() / "federal"
    prev = yaml.safe_load((base / f"{planning_year - 1}.yaml").read_text(encoding="utf-8"))
    cur = yaml.safe_load((base / f"{planning_year}.yaml").read_text(encoding="utf-8"))
    absent = set(cur["provisional"].get("blocks_deliberately_absent", []))
    skip = {"jurisdiction", "tax_year", "provisional", "effective_law_changes", "form_lines"}
    missing = [k for k in prev if k not in skip and k not in cur and k not in absent]
    missing += [f"tax.{k}" for k in prev["tax"] if k not in cur["tax"] and k not in absent]
    assert missing == [], f"{planning_year} neither carries nor declares absent: {missing}"


def test_jt2a_2026_student_loan_interest_and_social_security():
    assert student_loan_interest_deduction(2_500, 85_000, "single", 2026).deduction == 2_500
    assert student_loan_interest_deduction(2_500, 92_500, "single", 2026).deduction == 1_250      # halfway
    assert student_loan_interest_deduction(2_500, 190_000, "married_filing_jointly", 2026).deduction == 1_250
    assert student_loan_interest_deduction(2_500, 205_000, "married_filing_jointly", 2026).deduction == 0
    # IRC 86: $24,000 of benefits, $20,000 of other income -> provisional income $32,000, $7,000 over $25,000,
    # half of it: $3,500.
    assert taxable_social_security(24_000, 20_000, filing_status="single", year=2026).taxable_benefits == 3_500
