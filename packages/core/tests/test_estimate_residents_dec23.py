"""The second round of corrections to estimate_refund (2026-12-23), residents' figures. Fictional households; every figure is
worked by hand beside its test, from the official text that is named there, before the code was run.
"""
from __future__ import annotations

import pytest
from test_dec23_estimate_fixes import _amount, _ans, _child, _filer, _says

from taxfill_core.estimate import IncomeSnapshot, W2Facts, estimate_refund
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


# ── social security withheld twice: IRC 6413(c)(1), Instructions for Form 1040, Schedule 3, excess social security ──


def _form(employer: str, box6: int = 1_637) -> W2Facts:
    return W2Facts(employer=employer, box1=112_903, box2=22_500, box3=112_903, box4=7_000, box5=112_903, box6=box6)


@pytest.mark.parametrize("first,second,low,point", [
    ("Same Corp", "Same Corp", 719, 719),
    ("Same Corp", " SAME  corp.", 719, 719),
    ("First Corp", "Second Corp", 3_801, 3_801),
    ("", "", 719, 3_801),
    ("First Corp", "", 719, 3_801),
])
def test_two_forms_of_one_employer_bring_no_excess_credit(first, second, low, point):
    # Instructions for Form 1040 (2025), Schedule 3 line 11: the credit is for a person who "had more than one employer"; "if
    # any one employer withheld more than $10,918.20, you can't claim the excess on your return. The employer should adjust
    # the tax for you. If the employer doesn't adjust the overcollection, you can file a claim for refund using Form 843."
    # Single, pay 225,806 less 15,750 = 210,056, tax 40,199 + 32% x 12,756 = 44,281; Additional Medicare Tax 0.9% x 25,806 =
    # 232, withheld as well (box 6 of 3,506 less 1.45% x 225,806 = 3,274). 45,000 + 232 - 44,281 - 232 = 719. Two employers:
    # 14,000 - 10,918.20 = 3,082 more. Was 3,801 for one employer.
    est = estimate_refund(_filer("single"), 2025, IncomeSnapshot(w2s=[_form(first), _form(second, 1_869)]))
    assert (est.low, est.point, est.high) == (low, point, point)
    one, open_ = low == point == 719, low != point
    assert _says(est, "Same Corp withheld $3,082 more of your Social Security tax (W-2 box 4) than the 2025 limit of "
                      "$10,918.20") is one
    assert _says(est, "Form 843") is one
    assert _says(est, "the result is $3,082 lower. Record the employer of each form") is open_


@pytest.mark.parametrize("year,box4,over,limit", [
    # 5,000 + 5,000 of one employer is 1,760.20 over 8,239.80; with 1,000 of another one the credit is 8,239.80 + 1,000 -
    # 8,239.80. 2026: 7,000 + 7,000 is 2,561 over 11,439.
    (2019, 5_000, "$1,760", "$8,239.80"), (2026, 7_000, "$2,561", "$11,439.00"),
])
def test_what_one_employer_took_too_much_stays_out_of_the_credit(year, box4, over, limit):
    forms = [W2Facts(employer=name, box1=60_000, box4=tax) for name, tax in (
        ("Same Corp", box4), ("Same Corp", box4), ("Other Corp", 1_000))]
    est = estimate_refund(_filer("single"), year, IncomeSnapshot(w2s=forms))
    assert _amount(est, "excess_ss_credit") == -1_000 and est.low == est.point
    assert _says(est, f"withheld {over} more of your Social Security tax (W-2 box 4) than the {year} limit of {limit}")


def test_a_list_typed_beside_the_forms_may_be_per_form_or_per_employer():
    forms = [_form("Same Corp"), _form("Same Corp", 1_869)]
    for box4, box6 in (([7_000, 7_000], [1_637, 1_869]), ([14_000], [3_506])):
        income = IncomeSnapshot(w2s=forms, ss_withheld_by_employer=box4, medicare_tax_withheld=box6)
        assert estimate_refund(_filer("single"), 2025, income).point == 719
    with pytest.raises(ValueError, match="the W-2 facts and the aggregates disagree"):
        IncomeSnapshot(w2s=forms, ss_withheld_by_employer=[7_000])


def test_the_social_security_limit_of_a_couple_is_per_person():
    # "Figure this amount separately for you and your spouse." Joint, 225,806 less 31,500 = 194,306, tax 11,157 + 22% x 97,356
    # = 32,575, so 45,000 - 32,575 = 12,425. Each spouse has one employer, the same one: no credit. The same pay without
    # saying whose it is: the point takes one person with two employers (3,082 more), the low end two people.
    profile = _filer(JOINT, spouse=_spouse())
    own = estimate_refund(profile, 2025, IncomeSnapshot(
        w2s=[_form("Same Corp")], spouse=IncomeSnapshot(w2s=[_form("Same Corp")])))
    assert (own.low, own.point, own.high) == (12_425,) * 3 and not _says(own, "Social Security tax (W-2 box 4)")
    both = estimate_refund(profile, 2025, IncomeSnapshot(w2s=[_form("First Corp"), _form("Second Corp")]))
    assert (both.low, both.point, both.high) == (12_425, 15_507, 15_507)
    assert _says(both, "if some of the forms are your spouse's, the result is up to $3,082 lower")


def test_a_couple_is_not_refused_for_its_cents_or_for_one_spouse_without_forms():
    # "include cents when adding the amounts and round off only the total" (Instructions for Form 1040): 60,000.40 + 50,000.40
    # = 110,001, less 31,500 = 78,501, Tax Table 2,385 + 12% x 54,675 = 8,946; 5,000.40 + 4,000.40 = 9,001 withheld, so 55.
    # With one spouse's amounts typed in whole dollars: 110,000 and 9,000, the same row of the table, so 54. Was an error.
    profile = _filer(JOINT, spouse=_spouse())
    mine = W2Facts(employer="First Corp", box1="60000.40", box2="5000.40", box3="60000.40", box5="60000.40")
    hers = W2Facts(employer="Second Corp", box1="50000.40", box2="4000.40", box3="50000.40", box5="50000.40")
    for spouse, refund in ((IncomeSnapshot(w2s=[hers]), 55), (IncomeSnapshot(wages=50_000, federal_withholding=4_000), 54)):
        assert estimate_refund(profile, 2025, IncomeSnapshot(w2s=[mine], spouse=spouse)).point == refund
