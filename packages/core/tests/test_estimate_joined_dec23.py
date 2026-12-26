"""Households that need two of the corrections of 2026-12-23 at once, from different parts of the estimate. Everybody is
fictional; each figure is worked by hand beside its test, from the texts that the tests of the single corrections name."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_facts_dec23 import (
    SUPPORTED,
    _amount,
    _ans,
    _child,
    _estimate,
    _figures,
    _filer,
    _nonresident_spouse,
    _says,
    _spouse,
)
from test_estimate_nonresidents_dec23 import CHILD, nonresident

from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.schemas.profile import Dependent, Provenance


def _relation(word, **facts):
    return Dependent(name="Lee", relationship=word, dob="1960-04-04", provenance=Provenance.user_stated(), **facts)


def test_seventy_and_blind():
    # Two boxes on line 12d: 15,750 + 2 x 2,000 = 19,750, and 6,000 on Schedule 1-A. 60,000 - 25,750 = 34,250, tax 1,192.50 +
    # 12% x 22,350 = 3,874.50, so 3,875. 5,000 withheld.
    est = _estimate(_filer("single", born="1955-03-03", me={"blind": True}), 2025, wages=60_000, federal_withholding=5_000)
    assert _amount(est, "deduction") == -19_750 and _figures(est) == (1_125,) * 3
    assert _says(est, "with the additional amount for age 65 or older and for blindness).")


def test_an_idle_spouse_who_is_blind_counts_on_the_separate_return_unless_somebody_can_claim_that_spouse():
    # Line 12d: "if your spouse had no income, isn't filing a return, and can't be claimed as a dependent". One box of 1,600:
    # 42,650, tax 4,883, 117 back. Without the box 75 owed.
    def figures(**spouse):
        profile = _filer("married_filing_separately", spouse=_spouse(blind=True, **spouse))
        return _figures(estimate_refund(profile, 2025, IncomeSnapshot(
            wages=60_000, federal_withholding=5_000, spouse=IncomeSnapshot())))
    assert figures() == (117,) * 3
    assert figures(claimed_as_dependent=True) == (-75,) * 3


def test_a_business_loss_and_a_child_of_twenty_who_studies():
    # Earned income 14,000 - 6,000 = 8,000: EIC Table, one child, 2,729. The $500 credit finds no tax. 300 withheld.
    income = dict(wages=14_000, self_employment_net=-6_000, federal_withholding=300)
    student = _child("2005-05-05", lived_with_you=True, full_time_student=True)
    assert _figures(_estimate(_filer("head_of_household", student), 2025, **income)) == (3_029,) * 3
    # Nobody said whether the child studies: this credit is in the high end only, and the point has the one of a filer of 25 to
    # 64 without a child, 7.65% x 8,025 = 614.
    asked = _child("2005-05-05", lived_with_you=True)
    assert _figures(_estimate(_filer("head_of_household", asked), 2025, **income)) == (914, 914, 3_029)


@pytest.mark.parametrize("relationship, lived, figures", [
    # Single, wages 30,000, 2,000 withheld: taxable 14,250, tax 1,192.50 + 282 = 1,474.50, so 1,475: 525 back, 1,025 with the
    # $500 credit. A cousin is a dependent only as a member of the household all year (IRC 152(d)(2)(H)): "more than half of
    # the year" (lived_with_you) does not settle that, "no" does. A mother may live elsewhere, without any Form 8332.
    ("cousin", True, (525, 1_025, 1_025)), ("cousin", None, (525, 1_025, 1_025)), ("cousin", False, (525,) * 3),
    ("mother", False, (1_025,) * 3), ("mother", None, (1_025,) * 3),
])
def test_where_a_dependent_lived_is_read_with_the_relationship(relationship, lived, figures):
    person = _relation(relationship, lived_with_you=lived, **SUPPORTED, is_us_citizen_national_or_resident=True)
    est = _estimate(_filer("single", person), 2025, wages=30_000, federal_withholding=2_000)
    assert _figures(est) == figures
    assert not _says(est, "8332") and not _says(est, "children under 19 only")


def test_an_education_credit_pays_the_advance_premium_credit_of_a_student_somebody_can_claim():
    # 16,200 + 450 is over 15,750, the most: taxable 450, tax 46. No premium credit for a person somebody can claim (IRC
    # 36B(c)(1)(D)): the advance payments come back, at 107% of the poverty line at most 375. Form 8863: 2,500, of it 1,000
    # refunded, and the other 1,500 pay 46 + 375. 100 + 1,000. On the return of one who is claimed: 100 - 46, no credit, and
    # the insurance is settled on the other return.
    est = _estimate(_filer("single", born="2003-06-01", me={"claimed_as_dependent": True}), 2025, wages=16_200,
                    federal_withholding=100, aotc_qualified_expenses=[4_000], aotc_students_ssn_ok=[True],
                    aca_premiums=5_000, aca_slcsp=5_000, aca_aptc=3_000)
    assert _figures(est) == (54, 1_100, 1_100)


@pytest.mark.parametrize("on_1042s, figures", [
    # Head of household, one child, wages 12,000, 200 withheld, 5,000 of exempt pay. Inside the wages: earned income 7,000,
    # 2,389 + 675. On Form 1042-S, which box 1 leaves out: 12,000, 34% x 12,025 = 4,088.50, so 4,089, and 15% x 9,500 = 1,425.
    (0, (3_264,) * 3), (5_000, (5_714,) * 3), (None, (3_264, 3_264, 5_714)),
])
def test_exempt_pay_on_form_1042s_lowers_no_earned_income(on_1042s, figures):
    est = _estimate(_filer("head_of_household", _child("2016-05-05", lived_with_you=True)), 2025, wages=12_000,
                    treaty_exempt_income=5_000, treaty_exempt_on_1042s=on_1042s, federal_withholding=200)
    assert _figures(est) == figures


def test_the_profit_of_a_nonresident_spouse_is_whole_on_form_2441():
    # Separate returns, 4,000 in box 10, care cost 5,000. The spouse's profit of 2,000 bears no self-employment tax (IRC
    # 1402(b)), so 2,000 is the lower earned income and stays untaxed, 2,000 is income. 62,000 - 15,750 = 46,250, tax 1,192.50 +
    # 4,122 = 5,314.50, so 5,315: 2,685 back. The spouse: 2,000 less 20% of it (IRC 199A), 1,600, tax 161.
    est = estimate_refund(
        _filer("married_filing_separately", spouse=_nonresident_spouse().model_copy(update={"dob": _ans(date(1991, 2, 2))})), 2025,
        IncomeSnapshot(wages=60_000, federal_withholding=8_000, dependent_care_benefits=4_000, dependent_care_expenses=5_000,
                       dependent_care_persons=1, spouse=IncomeSnapshot(self_employment_net=2_000)))
    assert est.point == 2_685 - 161


def test_a_child_from_mexico_who_lived_with_the_other_parent():
    # Form 1040-NR, wages 30,000, 3,000 withheld: tax 3,365, and the credit of 2,200 needs Form 8332 (IRC 152(e)).
    child = {**CHILD, "lived_with_you": False}
    est = estimate_refund(nonresident("Mexico", children=[child]), 2025, IncomeSnapshot(wages=30_000, federal_withholding=3_000))
    assert _figures(est) == (-365, 1_835, 1_835) and _says(est, "Form 8332")
