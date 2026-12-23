"""The second round of corrections to estimate_refund (2026-12-23), residents' figures. Fictional households; every figure is
worked by hand beside its test, from the official text that is named there, before the code was run.
"""
from __future__ import annotations

import pytest
from test_dec23_estimate_fixes import _amount, _ans, _child, _filer, _says

from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.schemas.profile import Spouse

HOH, JOINT = "head_of_household", "married_filing_jointly"
CHILD, SECOND = _child("2016-05-05"), _child("2018-01-01")


def _spouse(**facts) -> Spouse:
    return Spouse(us_person=_ans(True), **facts)


# ── earned income: IRC 32(c)(2)(A), EIC Worksheet B, the Earned Income Worksheet of Schedule 8812, Form 2441 line 4 ──


@pytest.mark.parametrize("year", [2019, 2025, 2026])
def test_a_business_loss_lowers_earned_income(year):
    # Instructions for Form 1040 (2025), EIC Worksheet B, p. 47: line 2b "any net profit or (loss)", line 4b "Combine lines
    # 1e, 2c, 3, and 4a"; Treas. Reg. 1.32-2(c)(2): "Earned income is reduced by any net loss in earnings from
    # self-employment." Head of household, one child, wages 14,000, loss 6,000, 300 withheld. Earned income 8,000: EIC Table
    # 8,000-8,050 = 2,729; additional child tax credit 15% x (8,000 - 2,500) = 825; no tax. Was 6,328 for 2025.
    income = IncomeSnapshot(wages=14_000, self_employment_net=-6_000, federal_withholding=300)
    est = estimate_refund(_filer(HOH, CHILD), year, income)
    assert (_amount(est, "eitc"), _amount(est, "actc_refundable")) == (-2_729, -825)
    assert est.point == 300 + 2_729 + 825 == 3_854
    assert not _says(est, "approximated as W-2 wages")
    # A loss as large as the pay leaves no earned income, and neither credit ("If line 4b is zero or less, STOP").
    assert estimate_refund(_filer(HOH, CHILD), year, income.model_copy(update={"wages": 6_000})).point == 300


def test_half_of_the_self_employment_tax_comes_off_the_profit():
    # Worksheet B line 1d (Schedule SE line 13); Schedule 8812 worksheet line 5. Profit 10,000: 9,235 x 15.3% = 1,413, half
    # 707. Earned income 9,293: EIC Table 9,250-9,300, one child = 3,154; 15% x 6,793 = 1,019. Was 2,734.
    est = estimate_refund(_filer(HOH, CHILD), 2025, IncomeSnapshot(self_employment_net=10_000))
    assert est.point == 3_154 + 1_019 - 1_413 == 2_760


def test_treaty_exempt_pay_is_not_earned_income():
    # IRC 32(c)(2)(A)(i): pay counts "only if such amounts are includible in gross income"; Instructions for Schedule 8812
    # (2025), Line 18a: "Income excluded under a tax treaty is also excluded". Wages 12,000, of them 5,000 exempt: 7,000. EIC
    # Table 7,000-7,050 = 2,389; 15% x 4,500 = 675. Was 5,714.
    income = IncomeSnapshot(wages=12_000, treaty_exempt_income=5_000, federal_withholding=200)
    assert estimate_refund(_filer(HOH, CHILD), 2025, income).point == 200 + 2_389 + 675 == 3_264


def test_a_joint_return_adds_up_both_spouses_before_the_floor():
    # Worksheet B: "If you are married filing a joint return, include your spouse's amounts, if any, with yours". Wages
    # 30,000, the spouse's loss 10,000, two children: earned income 20,000. EIC Table, joint, 20,000-20,050 = 7,152; 15% x
    # 17,500 = 2,625, under 2 x 1,700. Was 11,552.
    income = IncomeSnapshot(wages=30_000, federal_withholding=1_000, spouse=IncomeSnapshot(self_employment_net=-10_000))
    est = estimate_refund(_filer(JOINT, CHILD, SECOND, spouse=_spouse()), 2025, income)
    assert est.point == 1_000 + 7_152 + 2_625 == 10_777


@pytest.mark.parametrize("spouse,credit,point", [
    # Profit 4,000: 3,694 x 15.3% = 565, half 283; line 5 = 3,717, 20% of it 743. AGI 93,717 less 31,500 and 743 (IRC 199A)
    # = 61,474, tax 6,900 - 743 - 4,400 + 565 = 2,322. Was a credit of 739.
    (IncomeSnapshot(self_employment_net=4_000), 743, 5_000 - 2_322),
    # Wages 5,000 and a loss of 3,000: line 5 = 2,000, 20% of it 400. AGI 92,000, taxable 60,500, tax 6,786 - 400 - 4,400 =
    # 1,986. Was a credit of 1,000.
    (IncomeSnapshot(wages=5_000, self_employment_net=-3_000), 400, 5_000 - 1_986),
    # A loss larger than the pay: zero, and no credit. AGI 87,000, taxable 55,500, tax 6,186 - 4,400 = 1,786.
    (IncomeSnapshot(wages=2_000, self_employment_net=-5_000), 0, 5_000 - 1_786),
])
def test_form_2441_takes_the_earned_income_of_each_spouse(spouse, credit, point):
    # Instructions for Form 2441 (2025), Lines 4 and 5: "figure your and your spouse's earned income separately", Schedule SE
    # line 3 "minus any deduction you claim on Schedule 1 (Form 1040), line 15", and "You must reduce your earned income by
    # any loss from self-employment." Joint, two children, 6,000 of care, wages 90,000 of the other spouse, 5,000 withheld.
    income = IncomeSnapshot(wages=90_000, federal_withholding=5_000, dependent_care_expenses=6_000,
                            dependent_care_persons=2, spouse=spouse)
    est = estimate_refund(_filer(JOINT, CHILD, SECOND, spouse=_spouse()), 2025, income)
    assert (-_amount(est, "dependent_care_credit_nonrefundable"), est.point) == (credit, point)
    assert _says(est, "one spouse shows NO earned income") == (credit == 0)
