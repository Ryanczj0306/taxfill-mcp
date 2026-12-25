"""TY2025 federal audit regressions (docs/dev/TY2025_AUDIT.md). Synthetic facts only; offline.

Covers: F-1 OPT -> H-1B on October 1 vs staying on STEM OPT (residency), FICA kept distinct from the
income-tax residency answer (incl. the §6013(g)/(h) election), refund windows for an original / late /
amended (1040-X) return, and TY2025 estimated-tax installments with an applied overpayment.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from taxfill_core.calc import employee_fica
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.penalty import underpayment_penalty
from taxfill_core.residency import classify

TODAY = date(2026, 12, 17)

# ── Residency: F-1 (OPT) -> H-1B on 2025-10-01 in the 5th exempt calendar year ──────────────────
# First entry 2021-08-15: 2021, 2022, 2023, 2024 are exempt student years #1-#4; 2025 is #5, exempt only
# while on F-1 (Jan 1 - Sep 30 = 273 days), so at most 365 - 273 = 92 days can count.
_OCT1_5TH_YEAR = [
    {"status": "F-1", "start": "2021-08-15", "end": "2024-06-30"},
    {"status": "F-1 OPT", "start": "2024-07-01", "end": "2025-09-30"},
    {"status": "H-1B", "start": "2025-10-01", "end": None},
]
_OCT1_5TH_DAYS = {2021: 130, 2022: 300, 2023: 320, 2024: 330, 2025: 340}


def test_f1_opt_to_h1b_oct1_in_fifth_exempt_year_is_a_definitive_nonresident():
    r = classify(_OCT1_5TH_YEAR, _OCT1_5TH_DAYS, 2025)
    assert 2025 in r.exempt_years.partially_exempt_years
    assert r.exempt_years.exempt_period_days[2025] == 273
    assert r.spt.days_current_year == 92            # min(340 reported, 92 non-exempt calendar days)
    assert r.spt.days_first_preceding_year == 0     # 2024 fully exempt
    assert r.spt.days_second_preceding_year == 0    # 2023 fully exempt
    assert not r.spt.meets_spt
    assert r.classification == "nonresident"
    assert any("definitive" in reason for reason in r.reasons)
    assert not r.nonresident_may_flip


def test_section_6013_election_changes_income_tax_residency_but_not_fica():
    r = classify(_OCT1_5TH_YEAR, _OCT1_5TH_DAYS, 2025, section_6013_election=True)
    assert r.classification == "resident"
    assert r.classification_without_election == "nonresident"
    fica = employee_fica(
        [
            {"label": "F-1 OPT Jan-Sep", "wages": 60000, "fica_exempt": True, "visa_status": "F-1 OPT"},
            {"label": "H-1B Oct-Dec", "wages": 30000, "fica_exempt": False, "visa_status": "H-1B"},
        ],
        year=2025,
        residency_classification=r.classification_without_election,
    )
    assert fica.social_security == Decimal("1860.00")   # 6.2% x 30,000 (H-1B months only)
    assert fica.medicare == Decimal("435.00")           # 1.45% x 30,000
    assert fica.segments[0].social_security == Decimal("0.00")


# ── Residency: exemption used up before 2025 (first entry 2019) -> resident all year ────────────
_OCT1_POST_LIMIT = [
    {"status": "F-1", "start": "2019-08-20", "end": "2024-05-15"},
    {"status": "F-1 STEM OPT", "start": "2024-05-16", "end": "2025-09-30"},
    {"status": "H-1B", "start": "2025-10-01", "end": None},
]
_OCT1_POST_LIMIT_DAYS = {2019: 120, 2020: 250, 2021: 300, 2022: 310, 2023: 320, 2024: 340, 2025: 350}


def test_stem_opt_after_five_exempt_years_is_resident_and_oct1_change_does_not_split():
    r = classify(_OCT1_POST_LIMIT, _OCT1_POST_LIMIT_DAYS, 2025)
    assert r.exempt_years.fully_exempt_years == [2019, 2020, 2021, 2022, 2023]
    assert r.classification == "resident"
    assert any("does not split the year" in reason for reason in r.reasons)


def test_resident_stem_opt_wages_cannot_claim_the_fjmq_fica_exemption():
    with pytest.raises(ValueError, match="NONRESIDENT"):
        employee_fica(
            [{"label": "STEM OPT", "wages": 70000, "fica_exempt": True, "visa_status": "F-1 STEM OPT"}],
            year=2025,
            residency_classification="resident",
        )


def test_stem_opt_all_2025_in_fifth_exempt_year_stays_nonresident_and_fica_exempt():
    periods = [
        {"status": "F-1", "start": "2021-08-15", "end": "2024-06-30"},
        {"status": "F-1 STEM OPT", "start": "2024-07-01", "end": None},
    ]
    r = classify(periods, _OCT1_5TH_DAYS, 2025)
    assert 2025 in r.exempt_years.fully_exempt_years
    assert r.classification == "nonresident"
    fica = employee_fica(
        [{"label": "STEM OPT", "wages": 90000, "fica_exempt": True, "visa_status": "F-1 STEM OPT"}],
        year=2025, residency_classification=r.classification,
    )
    assert fica.total_fica == Decimal("0.00")


def test_ty2025_wage_base_caps_social_security_per_employer():
    fica = employee_fica([{"label": "H-1B", "wages": 200000, "fica_exempt": False}], year=2025)
    assert fica.social_security == Decimal("10918.20")   # 6.2% x 176,100


# ── Refund windows: original vs late vs amended ─────────────────────────────────────────────────
def _ret(**kw):
    return file_and_pay([FilingManifestItem(**kw)], today=TODAY).returns[0]


def test_ty2025_original_refund_window_runs_to_tuesday_april_17_2029():
    r = _ret(form="1040", tax_year=2025, bottom_line=1200, state="Texas", direct_deposit=True)
    assert any("2029-04-17" in d for d in r.deadlines), r.deadlines


@pytest.mark.parametrize("year,expiry,wrong", [(2022, "2026-04-15", "2026-04-18"), (2021, "2025-04-15", "2025-04-18")])
def test_late_original_refund_window_ignores_weekend_shift_like_the_1040x_path(year, expiry, wrong):
    # F1 regression: the original-return checklist used the weekend-shifted due date (April 18), three days
    # past the window the Form 1040-X checklist (and the IRS's "considered filed on April 15") gives.
    orig = _ret(form="1040", tax_year=year, bottom_line=900, state="Texas", direct_deposit=True)
    assert any(expiry in d for d in orig.deadlines), orig.deadlines
    assert not any(wrong in d for d in orig.deadlines), orig.deadlines
    amended = _ret(form="1040-X", tax_year=year, bottom_line=900, state="Texas", attached_forms=["1040"])
    assert any(expiry in d for d in amended.deadlines), amended.deadlines


def test_filing_summary_closes_a_weekend_shifted_window_on_april_15():
    from taxfill_core.filing_summary import filing_summary

    item = FilingManifestItem(form="1040", tax_year=2022, bottom_line=900, direct_deposit=True)
    on_17th = filing_summary([item], today=date(2026, 4, 16)).items[0]
    assert "CLOSED ~2026-04-15" in on_17th.deadline_status, on_17th.deadline_status
    on_15th = filing_summary([item], today=date(2026, 4, 15)).items[0]
    assert "open until ~2026-04-15" in on_15th.deadline_status, on_15th.deadline_status


def test_refund_window_ending_on_a_weekend_or_holiday_rolls_under_irc_7503():
    # Review of the F1 fix: 2029-04-15 is a Sunday and Monday 2029-04-16 DC Emancipation Day, so a TY2025 claim
    # filed Tuesday 2029-04-17 is timely (IRC 7503).
    from taxfill_core.filing_summary import filing_summary

    item = FilingManifestItem(form="1040", tax_year=2025, bottom_line=900, direct_deposit=True)
    on_17th = filing_summary([item], today=date(2029, 4, 17)).items[0]
    assert "open until ~2029-04-17" in on_17th.deadline_status, on_17th.deadline_status
    on_18th = filing_summary([item], today=date(2029, 4, 18)).items[0]
    assert "CLOSED ~2029-04-17" in on_18th.deadline_status, on_18th.deadline_status
    amended = FilingManifestItem(form="1040-X", tax_year=2025, bottom_line=900, attached_forms=["1040"])
    assert "~2029-04-17" in filing_summary([amended], today=date(2029, 4, 17)).items[0].deadline_status


def test_postponed_due_date_still_moves_the_original_refund_window():
    r = _ret(form="1040", tax_year=2020, bottom_line=500, state="Texas", direct_deposit=True)
    # Notice 2023-21: a claim by then reaches the tax withheld. A return that was filed by April 15 has its own window.
    assert any("2024-05-17" in d and "its own window ended on 2024-04-15" in d for d in r.deadlines), r.deadlines
    assert not any("a postponed due date does" in d for d in r.deadlines)


def test_the_window_of_a_nonresident_without_wages():
    """Due, and counted as filed, on June 15 (IRC 6072(c), 6513(a)): 2029-06-15 is a Friday, two months after the other day."""
    from taxfill_core.filing_summary import filing_summary

    r = _ret(form="1040-NR", tax_year=2025, bottom_line=400, state="Texas", direct_deposit=True)
    assert any("2029-04-17" in d and "2029-06-15" in d for d in r.deadlines), r.deadlines
    assert not any("2029-06-15" in d for d in _ret(form="1040", tax_year=2025, bottom_line=400, state="Texas").deadlines)
    nr = FilingManifestItem(form="1040-NR", tax_year=2025, bottom_line=400, direct_deposit=True)
    x = FilingManifestItem(form="1040-X", tax_year=2025, bottom_line=400, attached_forms=["1040-NR"])
    said = {(item.form, day.month): filing_summary([item], today=day).items[0].deadline_status
            for item in (nr, x) for day in (date(2029, 4, 1), date(2029, 5, 1), date(2029, 7, 1))}
    assert all("2029-06-15" in text for text in said.values()), said
    assert "CLOSED" in said["1040-NR", 7] and "CLOSED" not in said["1040-NR", 5] + said["1040-NR", 4]
    assert all("closed ~2029-04-17" in said["1040-X", month] for month in (5, 7)) and "closed" not in said["1040-X", 4]


@pytest.mark.parametrize("year, end", [(2021, "2025-04-15"), (2022, "2026-04-15"), (2023, "2027-04-15"), (2024, "2028-04-18"), (2025, "2029-04-17")])
def test_june_15_is_never_the_window_of_a_corrected_form_1040(year, end):
    """IRC 6072(c) gives June 15 only to nonresident aliens without wages subject to withholding. In 2028 April 15 is a Saturday
    and Emancipation Day is kept on Monday the 17th."""
    from taxfill_core.filing_summary import filing_summary

    day = date.fromisoformat(end)
    for original in (None, "1040-NR"):
        item = FilingManifestItem(form="1040-X", tax_year=year, bottom_line=500, attached_forms=["1040"], original_form=original)
        for today in (day, day + timedelta(days=1), day + timedelta(days=70)):
            brief = filing_summary([item], today=today).items[0].deadline_status
            paper = next(d for d in file_and_pay([item], today=today).returns[0].deadlines if d.startswith("Refund claim window"))
            assert "June 15" not in brief + paper and end in brief and f"run to {end} " in paper
            assert (f"closed ~{end}" in brief) == ("has passed" in paper) == (today > day)
    # No return named: the warning stays, June is only the exception.
    bare = FilingManifestItem(form="1040-X", tax_year=year, bottom_line=500)
    brief = filing_summary([bare], today=day + timedelta(days=1)).items[0].deadline_status
    assert f"closed ~{end}" in brief and "Form 1040-NR with no wages" in brief


def test_ty2025_1040x_refund_is_paper_check_and_window_open():
    r = _ret(form="1040-X", tax_year=2025, bottom_line=400, state="Texas", attached_forms=["1040"],
             direct_deposit=True)
    assert "further refund of $400" in r.bottom_line
    assert any("2029-04-17" in d for d in r.deadlines)
    assert not any("has passed" in d for d in r.deadlines)
    assert any("paper Form 1040-X cannot request it" in n for n in r.notes)


def test_ty2025_1040x_balance_already_paid_online_has_no_check_step():
    r = _ret(form="1040-X", tax_year=2025, bottom_line=-300, state="Texas", attached_forms=["1040"],
             paid_online=True)
    assert any("already paid electronically" in p for p in r.payment)
    assert not any("loose in the envelope" in a for a in r.assemble)


# ── Estimated tax: TY2025 installments, applied overpayment dated the first due date ───────────
def test_ty2025_overpayment_applied_and_timely_installments_owe_no_penalty():
    payments = [{"date": d, "amount": 2000} for d in ("2025-04-15", "2025-06-15", "2025-09-15", "2026-01-15")]
    r = underpayment_penalty(required_annual_payment=8000, payments=payments, year=2025)
    assert [row.paid_by_due_date for row in r.installments] == [2000, 2000, 2000, 2000]
    assert r.penalty == Decimal("0.00")


@pytest.mark.parametrize("tax, withheld, paid, prior_overpayment, available, due, extra_refund", [
    (8_000, 10_000, 0, 1_500, 8_500, 0, 500),  # only the increment, even before the first refund arrives
    (8_000, 7_000, 1_000, 0, 8_000, 0, 0),    # already paid the original balance
    (1_000, 500, 0, 700, -200, 1_200, 0),      # IRS i1040x line 19 can be negative
])
def test_2025_amendment_settles_only_the_difference(tax, withheld, paid, prior_overpayment, available, due, extra_refund):
    from pathlib import Path

    from taxfill_core.schemas.formpack import load_pack
    from taxfill_core.verify import relations

    pack = load_pack(Path(__file__).resolve().parents[3] / "formpacks/federal/2025/f1040x/pack.yaml")
    # JX1: the pack checks the columns too (C = A + B), so the unchanged tax and withholding fill column A as well.
    amounts = {"6": tax, "8": tax, "11": tax, "12": withheld, "16": paid, "17": withheld + paid,
               "18": prior_overpayment, "19": available, "20": due, "21": extra_refund, "22": extra_refund,
               "6.original": tax, "8.original": tax, "11.original": tax, "12.original": withheld}
    assert all(c.status == "PASS" for c in relations(pack, amounts))
    bad = {**amounts, "21": extra_refund + 1}
    assert any(c.status == "FAIL" and c.relation.startswith("21 ==") for c in relations(pack, bad))
