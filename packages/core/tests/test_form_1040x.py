"""JX1 (P-042): calc op form_1040x, the Form 1040-X (Rev. December 2025) lines 1-23 from the original and corrected
returns.

The rules are the Instructions for Form 1040-X (Rev. December 2025), irs.gov/pub/irs-pdf/i1040x.pdf, quoted in the
module docstring: Column A/B/C (p. 7), Line 5 (p. 8), Lines 12-16 (p. 9), Lines 18-23 (p. 10), the paper procedure
for Form 1040-NR (p. 2). Every name and amount is fictitious; the Form 1040 amounts are worked by hand in the comments
(the tax amounts are the 2025 Tax Table figures the persona's estimate gave: $5,555 on $48,250 and $5,931 on $50,050,
single).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from taxfill_core.form_1040x import _ROLES, form_1040x
from taxfill_core.knowledge import form_line_entry
from taxfill_core.schemas.formpack import MONEY_PARENTHESES, load_pack
from taxfill_core.verify import qualified_field_name, render_money, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]

# The Form 1040 pack keys each test reads, pinned per year (the op itself reads them off form_lines).
KEYS = {
    2025: {"agi": "11a", "ded": "12e", "qbi": "13a", "s1a": "13b", "ti": "15", "tax": "18", "cred": "21",
           "after": "22", "other": "23", "total": "24", "wh": "25d", "est": "26", "eic": "27a", "actc": "28",
           "aotc": "29", "adopt": "30", "oth": "31", "pay": "33", "over": "34", "refund": "35a", "applied": "36",
           "owed": "37", "pen": "38"},
    2024: {"agi": "11", "ded": "12", "qbi": "13", "ti": "15", "tax": "18", "cred": "21", "after": "22",
           "other": "23", "total": "24", "wh": "25d", "est": "26", "eic": "27", "actc": "28", "aotc": "29",
           "oth": "31", "pay": "33", "over": "34", "refund": "35a", "applied": "36", "owed": "37", "pen": "38"},
}
KEYS[2023] = dict(KEYS[2024])


def _sched3(**amounts: int) -> dict[str, int]:
    """Schedule 3 Part II by pack key, passed as l<key> (l9, l10, l13z): 14 = 13a..13z, 15 = 9 + 10 + 11 + 12 + 14."""
    s3 = {key.removeprefix("l"): value for key, value in amounts.items()}
    s3["14"] = sum(v for k, v in s3.items() if k.startswith("13"))
    s3["15"] = sum(s3.get(k, 0) for k in ("9", "10", "11", "12", "14"))
    return s3


def _return(year: int = 2025, *, agi: int, ded: int = 15_750, tax: int, qbi: int = 0, s1a: int = 0, cred: int = 0,
            other: int = 0, wh: int = 0, est: int = 0, eic: int = 0, actc: int = 0, aotc: int = 0, adopt: int = 0,
            sched3: dict | None = None, applied: int = 0, pen: int = 0, form: str = "1040",
            status: str = "single", dual: bool = False, bottom: bool = True) -> dict:
    """A Form 1040 whose own arithmetic holds (the face's lines 15, 22, 24, 33, 34, 35a/36, 37)."""
    k = KEYS[year]
    lines = {k["agi"]: agi, k["ded"]: ded, k["ti"]: max(0, agi - ded - qbi - s1a), k["tax"]: tax,
             k["after"]: max(0, tax - cred), k["wh"]: wh}
    if qbi:
        lines[k["qbi"]] = qbi
    if s1a:
        lines[k["s1a"]] = s1a
    if cred:
        lines[k["cred"]] = cred
    if other:
        lines[k["other"]] = other
    lines[k["total"]] = lines[k["after"]] + other
    for key, amount in (("est", est), ("eic", eic), ("actc", actc), ("aotc", aotc), ("adopt", adopt)):
        if amount:
            lines[k[key]] = amount
    s3_total = (sched3 or {}).get("15", 0)
    if s3_total:
        lines[k["oth"]] = s3_total
    lines[k["pay"]] = wh + est + eic + actc + aotc + adopt + s3_total
    if bottom:
        over = max(0, lines[k["pay"]] - lines[k["total"]])
        owed = max(0, lines[k["total"]] - lines[k["pay"]] + pen)
        for key, amount in (("over", over), ("owed", owed), ("pen", pen), ("applied", applied),
                            ("refund", max(0, over - pen) - applied)):
            if amount:
                lines[k[key]] = amount
    ret = {"form": form, "filing_status": status, "dual_status": dual, "lines": lines}
    if sched3:
        ret["schedule_3"] = sched3
    return ret


# ── the persona: Drew Example, TN, W-2 only, TY2025, original refund $2,245 received ─────────────────────────────────

# Original: AGI 64,000 - 15,750 = 48,250 taxable; tax 5,555; withheld 7,800; overpaid 7,800 - 5,555 = 2,245 refunded.
ORIGINAL = _return(agi=64_000, tax=5_555, wh=7_800)
# The missed Form 1099-INT of 1,800: AGI 65,800, taxable 50,050, tax 5,931.
MISSED_INT = _return(agi=65_800, tax=5_931, wh=7_800)
# The Form W-2c: box 2 7,800 -> 8,400.
W2C = _return(agi=64_000, tax=5_555, wh=8_400)
RECEIVED = {"refund_received": 2_245}


def test_persona_missed_interest_owes_376():
    r = form_1040x(2025, ORIGINAL, MISSED_INT, payments=RECEIVED)
    assert r.lines == {
        "amended_year": "2025", "filing_status.single": True,
        "1.original": 64_000, "1.net_change": 1_800, "1": 65_800,
        "2.original": 15_750, "2": 15_750,
        "3.original": 48_250, "3.net_change": 1_800, "3": 50_050,
        "5.original": 48_250, "5.net_change": 1_800, "5": 50_050,
        "6.original": 5_555, "6.net_change": 376, "6": 5_931,
        "8.original": 5_555, "8.net_change": 376, "8": 5_931,
        "11.original": 5_555, "11.net_change": 376, "11": 5_931,
        "12.original": 7_800, "12": 7_800,
        # 17 = 12C 7,800 + 16 0; 18 = the original overpayment 2,245; 19 = 5,555; 20 = 5,931 - 5,555 = 376.
        "17": 7_800, "18": 2_245, "19": 5_555, "20": 376,
    }
    assert (r.amount_owed, r.overpaid, r.refund, r.bottom_line) == (376, 0, 0, -376)
    # The 1040-X settles exactly the difference between the two returns' bottom lines (2,245 - 1,869).
    assert r.amount_owed - r.overpaid == 2_245 - 1_869
    assert r.manifest_item == {"form": "1040-X", "tax_year": 2025, "bottom_line": -376, "amended": True,
                               "attached_forms": ["1040"]}
    assert set(r.independent) == {key for key, v in r.lines.items() if isinstance(v, int) and not isinstance(v, bool)}
    assert r.explanation_points[0] == "1040-X line 1 (Adjusted gross income): $64,000 -> $65,800 (+$1,800)"
    assert any("Pass tax_method" in note for note in r.confirm)
    assert any("interest on taxes not paid" in note for note in r.confirm)


def test_persona_w2c_further_refund_600():
    r = form_1040x(2025, ORIGINAL, W2C, payments=RECEIVED)
    assert (r.lines["12.original"], r.lines["12.net_change"], r.lines["12"]) == (7_800, 600, 8_400)
    assert (r.lines["17"], r.lines["18"], r.lines["19"]) == (8_400, 2_245, 6_155)
    assert (r.lines["21"], r.lines["22"], r.bottom_line) == (600, 600, 600)
    assert "20" not in r.lines and "23" not in r.lines
    assert "1.net_change" not in r.lines and r.lines["1"] == r.lines["1.original"] == 64_000
    assert any("sent separately" in note for note in r.confirm)


def test_tx_filer_missed_1099_int_owes_the_tax_difference():
    # TX, W-2 40,000 + a missed 1099-INT of 1,200. Original: 24,250 taxable, tax 2,672, withheld 2,972: refund 300.
    original = _return(agi=40_000, tax=2_672, wh=2_972)
    corrected = _return(agi=41_200, tax=2_816, wh=2_972)
    r = form_1040x(2025, original, corrected, payments={"refund_received": 300})
    assert r.amount_owed == 2_816 - 2_672 == 144
    assert r.lines["18"] == 300 and r.lines["19"] == 2_972 - 300


def test_schedule_1a_tips_refund_split_between_lines_22_and_23():
    # 2025: the corrected return adds 4,000 of tips on Schedule 1-A (1040 line 13b): taxable 48,250 -> 44,250.
    original = _return(agi=64_000, tax=5_555, wh=7_800)
    corrected = _return(agi=64_000, s1a=4_000, tax=4_675, wh=7_800)
    r = form_1040x(2025, original, corrected, payments=RECEIVED, apply_to_estimated_tax=500,
                   estimated_tax_year=2026)
    assert (r.lines["4b.original"], r.lines["4b.net_change"], r.lines["4b"]) == (0, 4_000, 4_000)
    assert (r.lines["5.original"], r.lines["5.net_change"], r.lines["5"]) == (48_250, -4_000, 44_250)
    # 17 = 7,800; 19 = 7,800 - 2,245 = 5,555; 21 = 5,555 - 4,675 = 880 = 22 380 + 23 500.
    assert (r.lines["21"], r.lines["22"], r.lines["23"], r.lines["23.estimated_tax_year"]) == (880, 380, 500, "2026")
    assert r.bottom_line == 380 and r.applied_to_estimated_tax == 500 and r.estimated_tax_year == 2026
    assert r.manifest_item["applied_to_estimated_tax"] == 500
    assert any("No interest will be paid on this amount" in note for note in r.confirm)


def test_line_23_is_checked():
    corrected = _return(agi=64_000, s1a=4_000, tax=4_675, wh=7_800)
    with pytest.raises(ValueError, match="more than the overpayment on 1040-X line 21"):
        form_1040x(2025, ORIGINAL, corrected, payments=RECEIVED, apply_to_estimated_tax=900, estimated_tax_year=2026)
    with pytest.raises(ValueError, match="needs estimated_tax_year"):
        form_1040x(2025, ORIGINAL, corrected, payments=RECEIVED, apply_to_estimated_tax=100)
    with pytest.raises(ValueError, match="not after the amended year"):
        form_1040x(2025, ORIGINAL, corrected, payments=RECEIVED, apply_to_estimated_tax=100, estimated_tax_year=2025)


def test_original_balance_paid_with_a_penalty_counts_the_tax_only():
    # Original: tax 5,555, withheld 4,155 -> 1,400 tax due + a 100 penalty = 1,500 on line 37 (the i1040x example).
    original = _return(agi=64_000, tax=5_555, wh=4_155, pen=100)
    assert original["lines"]["37"] == 1_500
    corrected = _return(agi=65_800, tax=5_931, wh=4_155)
    with pytest.raises(ValueError, match="pass payments.paid_with_original"):
        form_1040x(2025, original, corrected)
    with pytest.raises(ValueError, match="more than the tax the original return showed due"):
        form_1040x(2025, original, corrected, payments={"paid_with_original": 1_500})
    r = form_1040x(2025, original, corrected, payments={"paid_with_original": 1_400})
    # 16 = 1,400; 17 = 4,155 + 1,400 = 5,555; 18 = 0; 19 = 5,555; 20 = 5,931 - 5,555 = 376.
    assert (r.lines["16"], r.lines["17"], r.lines["18"], r.lines["20"]) == (1_400, 5_555, 0, 376)
    assert r.line_16 == {"extension_payment": 0, "paid_with_original": 1_400, "paid_after_filing": 0}


def test_a_penalty_larger_than_the_overpayment_is_a_consistent_original():
    # i1040gi Line 38: "If the penalty is more than the overpayment on line 34, enter -0- on lines 35a and 36. Then,
    # subtract line 34 from line 38 and enter the result on line 37." Overpaid 100, penalty 150 -> 37 = 50.
    original = _return(agi=64_000, tax=5_555, wh=5_655, pen=150)
    assert (original["lines"]["34"], original["lines"]["37"]) == (100, 50) and "35a" not in original["lines"]
    corrected = _return(agi=64_000, tax=5_555, wh=6_255)
    r = form_1040x(2025, original, corrected)
    assert r.lines["18"] == 100 and r.overpaid == 6_255 - 100 - 5_555 == 600


def test_extension_payment_goes_to_line_16_not_line_15():
    s3 = _sched3(l9=0, l10=2_000)
    original = _return(agi=64_000, tax=5_555, wh=4_000, sched3=s3)
    corrected = _return(agi=65_800, tax=5_931, wh=4_000, sched3=s3)
    r = form_1040x(2025, original, corrected, payments={"refund_received": 445})
    assert r.lines["16"] == 2_000 and "15" not in r.lines
    # 17 = 4,000 + 2,000; 18 = 445; 19 = 5,555; 20 = 376.
    assert (r.lines["17"], r.lines["18"], r.lines["20"]) == (6_000, 445, 376)
    with pytest.raises(ValueError, match="is not the corrected return's Schedule 3 line 10"):
        form_1040x(2025, original, corrected, payments={"refund_received": 445, "paid_with_extension": 1_500})
    with pytest.raises(ValueError, match="the payment was made once"):
        form_1040x(2025, _return(agi=64_000, tax=5_555, wh=6_000), corrected, payments={"refund_received": 445})


def test_excess_social_security_joins_line_12():
    s3 = _sched3(l11=300)
    original = _return(agi=64_000, tax=5_555, wh=7_800, sched3=s3)
    corrected = _return(agi=65_800, tax=5_931, wh=7_800, sched3=s3)
    r = form_1040x(2025, original, corrected, payments={"refund_received": 2_545})
    assert r.lines["12.original"] == r.lines["12"] == 8_100 and "15" not in r.lines
    assert r.columns[11].correct_from == "Form 1040 line 25d + Schedule 3 line 11"


def test_negative_line_19_adds_to_line_11():
    # Original: tax 1,000, withheld 7,800 -> 6,800 refunded. W-2c lowers withholding to 5,000.
    original = _return(agi=24_000, tax=1_000, wh=7_800)
    corrected = _return(agi=24_000, tax=1_000, wh=5_000)
    r = form_1040x(2025, original, corrected, payments={"refund_received": 6_800})
    assert r.line_19 == r.lines["19"] == 5_000 - 6_800 == -1_800
    assert r.amount_owed == r.lines["11"] + 1_800 == 2_800
    assert any("printed (1,800)" in note for note in r.sign_notes)


def test_original_line_36_applied_counts_in_line_18():
    original = _return(agi=64_000, tax=5_555, wh=7_800, applied=1_000)
    assert (original["lines"]["35a"], original["lines"]["36"]) == (1_245, 1_000)
    r = form_1040x(2025, original, MISSED_INT, payments={"refund_received": 1_245})
    assert r.lines["18"] == 2_245 and r.amount_owed == 376
    assert any("can't reverse that election" in note for note in r.confirm)


@pytest.mark.parametrize("difference", ["treasury_offset", "not_yet_issued"])
def test_a_refund_that_differed_needs_a_reason(difference):
    original = _return(agi=24_000, tax=1_000, wh=1_300)        # refund 300
    corrected = _return(agi=25_000, tax=1_100, wh=1_300)
    with pytest.raises(ValueError, match="Say why with payments.refund_difference"):
        form_1040x(2025, original, corrected, payments={"refund_received": 250})
    received = 250 if difference == "treasury_offset" else 0
    r = form_1040x(2025, original, corrected, payments={"refund_received": received, "refund_difference": difference})
    assert r.lines["18"] == 300 and r.amount_owed == 100
    with pytest.raises(ValueError, match="needs previously_adjusted"):
        form_1040x(2025, original, corrected,
                   payments={"refund_received": 250, "refund_difference": "irs_adjustment"})
    with pytest.raises(ValueError, match="pass payments.refund_received"):
        form_1040x(2025, original, corrected)
    with pytest.raises(ValueError, match="Don't include interest you received on any refund"):
        form_1040x(2025, original, corrected, payments={"refund_received": 312})


def test_previously_adjusted_column_a_and_line_18():
    original = _return(agi=24_000, tax=1_000, wh=1_300)        # refund 300
    corrected = _return(agi=26_000, tax=1_200, wh=1_300)
    with pytest.raises(ValueError, match="You previously amended that return"):
        form_1040x(2025, original, corrected, payments={"refund_received": 300}, previously_amended=True)
    # An earlier amendment raised AGI to 25,000 (tax 1,100) and was paid: column A shows it, 18 stays 300.
    adjusted = {"1": 25_000, "2": 15_750, "4a": 0, "4b": 0, "6": 1_100, "7": 0, "10": 0, "12": 1_300, "13": 0,
                "14": 0, "15": 0, "18": 300}
    with pytest.raises(ValueError, match="previously_adjusted is missing"):
        form_1040x(2025, original, corrected, payments={"refund_received": 300}, previously_amended=True,
                   previously_adjusted={k: v for k, v in adjusted.items() if k != "18"})
    r = form_1040x(2025, original, corrected, payments={"refund_received": 300, "paid_after_filing": 100},
                   previously_amended=True, previously_adjusted=adjusted)
    assert (r.lines["1.original"], r.lines["1.net_change"], r.lines["1"]) == (25_000, 1_000, 26_000)
    assert (r.lines["11.original"], r.lines["11"]) == (1_100, 1_200)
    # 16 = 100 paid with the earlier amendment; 17 = 1,400; 19 = 1,100; 20 = 1,200 - 1,100 = 100.
    assert (r.lines["16"], r.lines["17"], r.lines["19"], r.lines["20"]) == (100, 1_400, 1_100, 100)
    assert r.columns[0].original_from == "previously_adjusted"


def test_2024_qbi_is_line_4a_and_a_schedule_1a_amount_is_refused():
    original = _return(2024, agi=80_000, ded=14_600, qbi=2_000, tax=8_000, wh=9_000)
    corrected = _return(2024, agi=82_000, ded=14_600, qbi=2_400, tax=8_352, wh=9_000)
    r = form_1040x(2024, original, corrected, payments={"refund_received": 1_000})
    assert (r.lines["4a.original"], r.lines["4a.net_change"], r.lines["4a"]) == (2_000, 400, 2_400)
    assert not any(key.startswith("4b") for key in r.lines)
    bad = _return(2024, agi=82_000, ded=14_600, qbi=2_400, tax=8_352, wh=9_000)
    bad["lines"]["13b"] = 500
    with pytest.raises(ValueError, match="Schedule 1-A and these deductions were introduced in 2025"):
        form_1040x(2024, original, bad, payments={"refund_received": 1_000})


def test_2023_works_on_its_own_keys():
    original = _return(2023, agi=50_000, ded=13_850, tax=4_000, wh=4_500, aotc=1_000)
    corrected = _return(2023, agi=50_000, ded=13_850, tax=4_000, wh=4_500, aotc=0)
    r = form_1040x(2023, original, corrected, payments={"refund_received": 1_500})
    assert (r.lines["15.original"], r.lines["15.net_change"], r.lines["15"]) == (1_000, -1_000, 0)
    assert r.lines["15.form_8863"] is True and r.amount_owed == 1_000
    assert r.citations[2].url.endswith("i1040gi--2023.pdf")


@pytest.mark.parametrize("year", [2026, 2022, 2019])
def test_years_outside_2023_2025_are_refused(year):
    with pytest.raises(ValueError, match="form_1040x REFUSED"):
        form_1040x(year, ORIGINAL, MISSED_INT, payments=RECEIVED)


def test_bool_year_is_a_type_error():
    with pytest.raises(ValueError, match="year must be an int"):
        form_1040x(True, ORIGINAL, MISSED_INT)


def test_f1_opt_to_h1b_1040nr_gets_the_paper_procedure():
    # F-1 OPT to H-1B on Oct 1, 2025, the fifth calendar year as an exempt student: a nonresident all year, Form 1040-NR.
    nr = _return(agi=60_000, ded=0, tax=8_000, wh=9_000, form="1040-NR")
    nr_corrected = _return(agi=61_000, ded=0, tax=8_220, wh=9_000, form="1040-NR")
    with pytest.raises(ValueError, match="Don't enter any other information on page 1") as exc:
        form_1040x(2025, nr, nr_corrected, payments={"refund_received": 1_000})
    assert "No number is given here." in str(exc.value)
    resident = _return(agi=61_000, tax=7_100, wh=9_000)
    with pytest.raises(ValueError, match="the original return is Form 1040-NR and the correct return Form 1040"):
        form_1040x(2025, nr, resident, payments={"refund_received": 1_000})
    dual = dict(resident, dual_status=True)
    with pytest.raises(ValueError, match="dual-status return"):
        form_1040x(2025, ORIGINAL, dual, payments=RECEIVED)


@pytest.mark.parametrize("missing", ["form", "filing_status", "dual_status"])
def test_form_status_and_dual_status_are_required(missing):
    corrected = {k: v for k, v in MISSED_INT.items() if k != missing}
    with pytest.raises(ValueError, match=f"corrected.{missing} is required"):
        form_1040x(2025, ORIGINAL, corrected, payments=RECEIVED)


def test_filing_status_changes_between_spouses_are_refused():
    mfj = _return(agi=64_000, ded=31_500, tax=3_515, wh=7_800, status="married_filing_jointly")
    mfs = _return(agi=64_000, tax=5_555, wh=7_800, status="married_filing_separately")
    with pytest.raises(ValueError, match="can't change your filing status from married filing jointly"):
        form_1040x(2025, mfj, mfs, payments={"refund_received": mfj["lines"]["35a"]})
    with pytest.raises(ValueError, match="spouse's payments and overpayment are not inputs"):
        form_1040x(2025, mfs, mfj, payments={"refund_received": 2_245})
    hoh = _return(agi=64_000, ded=23_625, tax=4_500, wh=7_800, status="head_of_household")
    r = form_1040x(2025, ORIGINAL, hoh, payments=RECEIVED)
    assert r.lines["filing_status.hoh"] is True and "filing_status.single" not in r.lines


def test_an_inconsistent_original_is_refused():
    bad = _return(agi=64_000, tax=5_555, wh=7_800)
    bad["lines"]["34"] = 2_345
    with pytest.raises(ValueError, match="the original return's own arithmetic does not hold"):
        form_1040x(2025, bad, MISSED_INT, payments=RECEIVED)
    bad = _return(agi=65_800, tax=5_931, wh=7_800)
    bad["lines"]["15"] = 50_000
    with pytest.raises(ValueError, match="corrected return's own arithmetic does not hold: Form 1040 line 15"):
        form_1040x(2025, ORIGINAL, bad, payments=RECEIVED)
    bad = _return(agi=65_800, tax=5_931, wh=7_800)
    bad["lines"]["25a"] = 7_000                                # 25d == sum(25a..25c) with all three given
    bad["lines"]["25b"] = 0
    bad["lines"]["25c"] = 0
    with pytest.raises(ValueError, match="'25d == sum"):
        form_1040x(2025, ORIGINAL, bad, payments=RECEIVED)


def test_line_5_column_a_is_the_actual_taxable_income():
    # The i1040x p. 8 example: a $1,000 loss shown as $0, then $2,000 more income -> (1,000) / 2,000 / 1,000.
    original = _return(agi=14_750, tax=0, wh=500)
    corrected = _return(agi=16_750, tax=100, wh=500)
    r = form_1040x(2025, original, corrected, payments={"refund_received": 500})
    assert (r.lines["5.original"], r.lines["5.net_change"], r.lines["5"]) == (-1_000, 2_000, 1_000)
    assert (r.lines["3.original"], r.lines["3"]) == (-1_000, 1_000)
    assert any("actual taxable income" in note for note in r.sign_notes)


def test_cents_negative_and_foreign_keys_are_refused():
    cents = _return(agi=65_800, tax=5_931, wh=7_800)
    cents["lines"]["25d"] = 7_800.5
    with pytest.raises(ValueError, match="has cents"):
        form_1040x(2025, ORIGINAL, cents, payments=RECEIVED)
    wrong_year = _return(agi=65_800, tax=5_931, wh=7_800)
    wrong_year["lines"]["11"] = 65_800
    with pytest.raises(ValueError, match="key '11' is not a (money )?line of the 2025 Form 1040"):
        form_1040x(2025, ORIGINAL, wrong_year, payments=RECEIVED)
    negative = _return(agi=65_800, tax=5_931, wh=7_800)
    negative["lines"]["26"] = -5
    with pytest.raises(ValueError, match="never below zero"):
        form_1040x(2025, ORIGINAL, negative, payments=RECEIVED)
    missing = _return(agi=65_800, tax=5_931, wh=7_800)
    del missing["lines"]["24"]
    with pytest.raises(ValueError, match="is missing Form 1040 line 24"):
        form_1040x(2025, ORIGINAL, missing, payments=RECEIVED)


@pytest.mark.parametrize("flag", ["nol_carryback", "general_business_credit_carryback"])
def test_carrybacks_are_refused(flag):
    with pytest.raises(ValueError, match="Carryback"):
        form_1040x(2025, ORIGINAL, MISSED_INT, payments=RECEIVED, **{flag: True})


def test_schedule_3_lines_13c_13d_and_a_bare_line_31_are_refused():
    s3 = _sched3(l13c=400)
    corrected = _return(agi=65_800, tax=5_931, wh=7_800, sched3=s3)
    with pytest.raises(ValueError, match="elective payment election amount"):
        form_1040x(2025, ORIGINAL, corrected, payments=RECEIVED)
    bare = _return(agi=65_800, tax=5_931, wh=7_400, sched3=_sched3(l12=400))
    del bare["schedule_3"]
    with pytest.raises(ValueError, match="no schedule_3 was passed"):
        form_1040x(2025, ORIGINAL, bare, payments=RECEIVED)


def test_line_15_boxes_and_other_specify():
    original = _return(agi=64_000, tax=5_555, wh=7_800)
    corrected = _return(agi=64_000, tax=5_555, wh=7_800, adopt=1_000,
                        sched3=_sched3(l9=200, l13z=50) | {"13z.type": "Example credit"})
    r = form_1040x(2025, original, corrected, payments=RECEIVED, tax_method="Table")
    assert (r.lines["15.original"], r.lines["15.net_change"], r.lines["15"]) == (0, 1_250, 1_250)
    assert r.lines["15.form_8962"] is True and r.lines["15.other"] is True
    assert r.lines["15.other_specify"] == "Form 8839; Example credit"
    assert r.lines["6.method"] == "Table" and r.overpaid == 1_250
    with pytest.raises(ValueError, match="tax_method must be one of"):
        form_1040x(2025, original, corrected, payments=RECEIVED, tax_method="table")


def test_replay_returns_the_same_result():
    for args in (dict(year=2025, original=ORIGINAL, corrected=MISSED_INT, payments=RECEIVED),
                 dict(year=2025, original=ORIGINAL, corrected=_return(agi=64_000, s1a=4_000, tax=4_675, wh=7_800),
                      payments=RECEIVED, apply_to_estimated_tax="500", estimated_tax_year=2026)):
        r = form_1040x(**args)
        assert form_1040x(**r.inputs) == r


def test_every_key_the_op_reads_is_recorded_for_its_years():
    for year in (2023, 2024, 2025):
        for role in _ROLES:
            form_line_entry(year, role)   # raises FormLineError when a key was not read off that year's face


# ── round trip: the lines as fill_form would write them pass verify_form; a changed cell FAILs ─────────────────────

def _dump(pack, lines: dict) -> dict[str, str]:
    by_line = {f.line: f for f in pack.fields}
    dump: dict[str, str] = {}
    for line, value in lines.items():
        field = by_line[line]
        name = qualified_field_name(pack, field)
        if field.type == "checkbox":
            dump[name] = (field.on_state or "/1") if value else "/Off"
        elif field.type == "money":
            dump[name] = render_money(value, parentheses=field.format == MONEY_PARENTHESES)
        else:
            dump[name] = str(value)
    return dump


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_round_trip_through_verify_form(year):
    ded = 15_750 if year == 2025 else 13_850 if year == 2023 else 14_600
    original = _return(year, agi=24_000, ded=ded, tax=1_000, wh=7_800)
    corrected = _return(year, agi=24_000, ded=ded, tax=1_000, wh=5_000)      # line 19 negative
    r = form_1040x(year, original, corrected, payments={"refund_received": 6_800})
    pack = load_pack(REPO_ROOT / f"formpacks/federal/{year}/f1040x/pack.yaml")
    dump = _dump(pack, r.lines)
    by_line = {f.line: f for f in pack.fields}
    assert dump[qualified_field_name(pack, by_line["19"])] == "(1800)"
    assert dump[qualified_field_name(pack, by_line["12.net_change"])] == "(2800)"
    report = verify_form(pack, dump, independent=r.independent)
    assert report.ok, [c.detail for section in (report.relations, report.recompute) for c in section
                       if c.status == "FAIL"]
    assert verify_form(pack, dump, expected=r.lines, independent=r.independent).ok
    for line, value in (("11", "1001"), ("12.net_change", "(2700)"), ("12", "5100"), ("20", "2799"), ("18", "6900")):
        mutated = dict(dump)
        mutated[qualified_field_name(pack, by_line[line])] = value
        assert not verify_form(pack, mutated, independent=r.independent).ok, line
    # A minus sign where the face wants parentheses: the same number, so only the expected-rendering diff sees it.
    minus = dict(dump)
    minus[qualified_field_name(pack, by_line["19"])] = "-1800"
    assert verify_form(pack, minus, independent=r.independent).ok
    assert not verify_form(pack, minus, expected=r.lines, independent=r.independent).ok
