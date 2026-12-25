"""The second round of corrections to estimate_refund (2026-12-23), residents' figures. Fictional households; every figure is
worked by hand beside its test, from the official text that is named there, before the code was run.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
import yaml
from test_dec23_estimate_fixes import _amount, _ans, _child, _filer, _says
from test_estimate_facts_dec23 import SUPPORTED, _living_in

from taxfill_core.datadir import knowledge_dir
from taxfill_core.estimate import IncomeSnapshot, W2Facts, estimate_refund
from taxfill_core.schemas.profile import (
    Dependent, Household, Identity, Immigration, Profile, Provenance, ResidencyFacts, Spouse, VisaPeriod,
)

HOH, JOINT, SEPARATE = "head_of_household", "married_filing_jointly", "married_filing_separately"
SSN, ITIN = "123-45-6789", "999-88-1234"
CHILD, SECOND = _child("2016-05-05"), _child("2018-01-01")


def _spouse(**facts) -> Spouse:
    return Spouse(**{"us_person": _ans(True), "dob": _ans(date(1990, 6, 1)), **facts})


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


# ── dependent care benefits, W-2 box 10: IRC 129(a)(2), (b)(1); Form 2441 Part III, Form 1040 line 1e ──


def _with_care(wages: int, withheld: int, box10: int, cost: int = 0, spouse: IncomeSnapshot | None = None, **more) -> IncomeSnapshot:
    return IncomeSnapshot(w2s=[W2Facts(employer="First Corp", box1=wages, box2=withheld, box10=box10)], spouse=spouse,
                          dependent_care_expenses=cost, dependent_care_persons=2 if cost else 0, **more)


@pytest.mark.parametrize("year,box10,taxed,refund", [
    # Joint, two children, 12,000 of care, pay 100,000 + 80,000, 20,000 withheld, box 10 on the form of each spouse.
    # 2025, 5,000 each: line 21 is 5,000, so 5,000 is income. 185,000 - 31,500 = 153,500, tax 11,157 + 22% x 56,550 = 23,598;
    # credits 4,400 and 20% x (6,000 - 5,000) = 200. Was 1,902.
    (2025, 5_000, 5_000, 20_000 - (23_598 - 4_600)),
    # 2026: the limit is 7,500 (IRC 129(a)(2)(A) as amended). 182,500 - 32,200 = 150,300, tax 11,600 + 22% x 49,500 = 22,490;
    # no care credit, 6,000 - 7,500 is below zero. Was 2,460.
    (2026, 5_000, 2_500, 20_000 - (22_490 - 4_400)),
    # 2021: the limit is 10,500 (129(a)(2)(D)). 181,500 - 25,100 = 156,400, tax 9,328 + 22% x 75,350 = 25,905; child tax credit
    # 7,200 less 5% x 32,000 = 5,600; care credit 21% x (12,000 - 10,500) = 315. Was 125.
    (2021, 6_000, 1_500, 20_000 - (25_905 - 5_600 - 315)),
    # 2021, 5,000 each: all of it stays untaxed. Tax 25,575, credits 5,700 and 22% x 2,000 = 440. As before.
    (2021, 5_000, 0, 20_000 - (25_575 - 5_700 - 440)),
])
def test_benefits_over_the_limit_of_the_year_are_income(year, box10, taxed, refund):
    income = _with_care(100_000, 12_000, box10, 12_000, spouse=_with_care(80_000, 8_000, box10))
    est = estimate_refund(_filer(JOINT, CHILD, SECOND, spouse=_spouse()), year, income)
    assert (_amount(est, "taxed_care_benefits"), est.low, est.point, est.high) == (taxed, refund, refund, refund)
    assert _says(est, f"${taxed:,} of the ${2 * box10:,} that employers paid for dependent care (W-2 box 10) is taxed") is bool(taxed)


def test_separate_returns_have_half_the_limit_each():
    # Line 21: "$2,500 if married filing separately". The same couple: 102,500 - 15,750 = 86,750, tax 14,005 less 4,400; the
    # spouse 82,500 - 15,750 = 66,750, tax 9,605. 20,000 - 9,605 - 9,605 = 790. Was 1,890.
    income = _with_care(100_000, 12_000, 5_000, 12_000, spouse=_with_care(80_000, 8_000, 5_000))
    est = estimate_refund(_filer("married_filing_separately", CHILD, SECOND, spouse=_spouse()), 2025, income)
    assert est.point == 790
    assert _says(est, "On your spouse's separate return, $2,500 of the $5,000 that employers paid for dependent care")


def test_benefits_over_the_care_cost_are_income_unless_they_were_not_received():
    # Line 20 is "the smallest of line 17, 18, or 19", line 17 "the smaller of line 15 or 16"; line 14 takes off what was
    # "forfeited or carried forward". Head of household, one child, pay 60,000, 5,000 withheld, box 10 5,000, cost 3,000: 2,000
    # is income. 62,000 - 23,625 = 38,375, tax 4,265 less 2,200: 2,935. If only 3,000 was received: tax 4,025, 3,175. Was 3,175.
    profile = _filer(HOH, CHILD)
    est = estimate_refund(profile, 2025, _with_care(60_000, 5_000, 5_000, 3_000))
    assert (est.low, est.point, est.high) == (2_935, 2_935, 3_175)
    assert _says(est, "is not income and the result is $240 higher: record only what you received (dependent_care_benefits)")
    got = estimate_refund(profile, 2025, _with_care(60_000, 5_000, 5_000, 3_000, dependent_care_benefits=3_000))
    assert (got.low, got.point, got.high) == (3_175,) * 3 and not _says(got, "is taxed as income")


def test_taxed_benefits_are_earned_income():
    # Form 1040 line 1e is part of line 1z, which the EIC and Schedule 8812 worksheets start from. Pay 8,000, box 10 3,000, cost
    # 1,000: earned income 10,000. EIC Table 10,000-10,050 = 3,409; 15% x 7,500 = 1,125. Was 2,729 + 825 = 3,554, which is
    # right if the 2,000 was not received: here the other reading lowers the refund.
    est = estimate_refund(_filer(HOH, CHILD), 2025, _with_care(8_000, 0, 3_000, 1_000))
    assert (est.low, est.point, est.high) == (3_554, 3_409 + 1_125, 4_534)
    assert _says(est, "the result is $980 lower: record only what you received")


def test_benefits_over_the_lower_earned_income_are_income():
    # Lines 18 to 20. Pay 100,000 and 3,000, 10,000 withheld, box 10 5,000, cost 6,000 for two: 2,000 is income. 105,000 -
    # 31,500 = 73,500, tax 8,346; care credit 20% x the smallest of 6,000 - 3,000, 102,000 and 3,000 = 600. Was 6,494.
    profile = _filer(JOINT, CHILD, SECOND, spouse=_spouse())
    est = estimate_refund(profile, 2025, _with_care(100_000, 10_000, 5_000, 6_000, spouse=IncomeSnapshot(wages=3_000)))
    assert est.point == 10_000 - (8_346 - 600 - 4_400) == 6_654 and _says(est, "the spouse who earned less earned $3,000")
    # One figure for both: the point takes it that both earned enough (5,000 untaxed, 103,000 - 31,500 = 71,500, tax 8,106,
    # credit 200); the low end that one earned nothing (108,000 - 31,500 = 76,500, tax 8,706, no credit).
    both = estimate_refund(profile, 2025, _with_care(103_000, 10_000, 5_000, 6_000))
    assert (both.low, both.point, both.high) == (10_000 - 4_306, 10_000 - 3_506, 10_000 - 3_506)
    assert _says(both, "BOTH spouses have earned income") and _says(both, "the result is $800 lower")


def test_benefits_without_a_known_care_cost_have_both_figures():
    # The head of household above without the cost: 5,000 untaxed is 3,175; all of it taxed is 65,000 - 23,625 = 41,375, tax
    # 4,625 less 2,200, so 2,575.
    est = estimate_refund(_filer(HOH, CHILD), 2025, _with_care(60_000, 5_000, 5_000))
    assert (est.low, est.point, est.high) == (2_575, 3_175, 3_175)
    for field in ("dependent_care_expenses", "dependent_care_persons"):
        assert any("$600 lower" in line and field in line for line in est.what_would_change_it)


def test_two_open_facts_together_count_for_both_ends():
    # Separate return, the spouse's amounts not given, four children, pay 37,002, dividends 4,600, box 10 of 5,000 for care of 3,000.
    # Taxed benefits raise the tax, and as earned income the refunded child credit too. The point, 2,500 taxed: 28,352, tax 3,167;
    # of 8,800 the credit refunds 15% x (39,502 - 2,500) = 5,550, with 500 withheld 6,050. The spouse earned nothing, 5,000 taxed:
    # tax 3,467, the 5,333 left, 5,833. Only 3,000 received, 500 taxed: tax 2,927, 15% x 35,002 = 5,250, 5,750. Both, 3,000 taxed:
    # tax 3,227, the 5,573 left, 6,073. If the spouse itemizes there is no standard deduction. The lowest is that with a spouse who
    # earned nothing: 46,602, tax 5,357, the 3,443 left, 3,943.
    children = [_child(born) for born in ("2025-06-15", "2015-06-15", "2015-06-15", "2024-06-15")]
    est = estimate_refund(_filer("married_filing_separately", *children, spouse=_spouse()), 2025,
                          _with_care(37_002, 500, 5_000, 3_000, dividends=4_600, qualified_dividends=0))
    assert (est.low, est.point, est.high) == (3_943, 6_050, 6_073)
    for alone in ("$217 lower", "$300 lower"):
        assert any(alone in line for line in est.what_would_change_it)


def test_box_10_above_the_limit_of_one_plan_is_in_box_1_already():
    # Line 12: "don't include amounts reported in box 10 that exceed your plan's exclusion and are therefore reported as wages
    # in box 1". Box 10 of 6,000 on one form counts as 5,000. Cost 6,000 for two people: 3,175 and a care credit of 20% x
    # (6,000 - 5,000) = 200. Was 3,175.
    est = estimate_refund(_filer(HOH, CHILD), 2025, _with_care(60_000, 5_000, 6_000, 6_000))
    assert est.point == 3_375 and not _says(est, "is taxed as income")


def test_a_pack_without_the_limit_names_the_benefits(tmp_path):
    source = knowledge_dir() / "federal" / "2025.yaml"
    pack = yaml.safe_load(source.read_text(encoding="utf-8"))
    del pack["tax"]["dependent_care"]
    (tmp_path / "federal").mkdir()
    (tmp_path / "federal" / "2025.yaml").write_text(yaml.dump(pack, sort_keys=False), encoding="utf-8")
    est = estimate_refund(_filer(HOH, CHILD), 2025, _with_care(60_000, 5_000, 5_000), knowledge_dir=tmp_path)
    assert est.point == 3_175 and _says(est, "carries no limit for them")
    assert [(b.block, b.direction) for b in est.missing_blocks] == [("tax.dependent_care", "overstates_refund")]


# ── who is a dependent, and who can be a child: IRC 152(b)(3), (c)(2), (d)(2); Instructions for Schedule 8812, p. 2 ──


def _relative(relationship: str, born: str | None = "1955-03-03", ssn: bool | None = None, us: bool | None = None) -> Dependent:
    return Dependent(name="Relative", relationship=relationship, dob=born and date.fromisoformat(born), has_ssn=ssn,
                     is_us_citizen_national_or_resident=us, provenance=Provenance.user_stated(), **SUPPORTED)


@pytest.mark.parametrize("year,withheld,refund", [
    # Single, pay 60,000. 2025: 44,250, Tax Table 1,192.50 + 12% x 32,350 = 5,075. 2019: 47,800, 4,543 + 22% x 8,350 = 6,380.
    # 2026: 43,900, 1,240 + 12% x 31,525 = 5,023. The credit of 500 was counted: 1,425, 1,120 and 1,477.
    (2025, 6_000, 925), (2019, 7_000, 620), (2026, 6_000, 977),
])
def test_somebody_without_u_s_status_brings_no_credit(year, withheld, refund):
    # Schedule 8812 instructions (2025), p. 2: the credit is for a person who "was a U.S. citizen, U.S. national, or U.S.
    # resident alien"; a child who lives in Mexico "qualifies as your dependent", but "You can't use the child to claim the ODC".
    income = IncomeSnapshot(wages=60_000, federal_withholding=withheld)
    est = estimate_refund(_filer("single", _relative("parent", ssn=False, us=False)), year, income)
    assert (est.low, est.point, est.high) == (refund,) * 3
    assert _says(est, "One dependent is recorded as not a U.S. citizen, national or resident, so no credit is counted")
    asked = estimate_refund(_filer("single", _relative("parent", ssn=False)), year, income)
    assert asked.point == refund + 500 and not _says(asked, "citizen, national or resident")


def test_somebody_without_u_s_status_is_not_in_the_household_of_the_premium_credit():
    # Form 8962 (2025): 30,000 is 199% of 15,060 for one person, so 0.0196 x 30,000 = 588; credit 5,000 - 588 = 4,412, less
    # 4,000 paid in advance = 412. Tax on 14,250 = 1,475. 2,000 - 1,475 + 412 = 937. With a household of two (146% of 20,440,
    # nothing to contribute) and the credit of 500 it was 2,025.
    income = IncomeSnapshot(wages=30_000, federal_withholding=2_000, aca_premiums=5_000, aca_slcsp=5_000, aca_aptc=4_000)
    est = estimate_refund(_filer("single", _relative("parent", us=False)), 2025, income)
    assert est.point == 937 and _says(est, "the premium tax credit's household is worked without that person")
    assert estimate_refund(_filer("single", _relative("parent", us=True)), 2025, income).point == 2_025


def test_a_cousin_is_no_qualifying_child_and_counts_only_in_the_household():
    # IRC 152(c)(2) lists a child, a brother or sister and their descendants; Pub 501 (2025), p. 18: "Your cousin must live with
    # you all year as a member of your household". Single, pay 30,000, 3,000 withheld, a cousin of 13 with a Social Security
    # number: tax 1,475 less 500 = 975, so 2,025, and 1,525 if the cousin lived elsewhere. Was 6,986, with a child tax credit
    # and an earned income credit, which stay for a nephew.
    income = IncomeSnapshot(wages=30_000, federal_withholding=3_000)
    est = estimate_refund(_filer("single", _relative("cousin", "2012-04-04", True)), 2025, income)
    assert (est.low, est.point, est.high) == (1_525, 2_025, 2_025)
    assert any("member of your household" in line and "the result is $500 lower" in line for line in est.what_would_change_it)
    nephew = estimate_refund(_filer("single", _relative("nephew", "2012-04-04", True)), 2025, income)
    assert (nephew.low, nephew.point) == (6_986, 6_986) and not _says(nephew, "member of your household")


@pytest.mark.parametrize("relationship", ["Mother", "step-father", "grandparent", "aunt", "mother in law"])
def test_a_relative_who_cannot_be_a_child_needs_no_date_of_birth(relationship):
    # The credit for other dependents asks for no age. 60,000 as above: 925 + 500. Was 925 with "no date of birth on file".
    est = estimate_refund(_filer("single", _relative(relationship, born=None, us=True)), 2025, IncomeSnapshot(
        wages=60_000, federal_withholding=6_000))
    assert (est.low, est.point, est.high) == (1_425,) * 3
    assert not _says(est, "date of birth on file") and not _says(est, "children under 19 only")


@pytest.mark.parametrize("dependent,open_status", [
    # Pub 501 (2025), Table 4: a relative who "isn't related to you in one of the ways listed" is "not a qualifying person" (IRC
    # 2(b)(3)(B)(i)), nor is one you "can't claim ... as a dependent"; a child is one "whether or not the child meets the citizen
    # or resident test".
    (_relative("cousin"), False), (_relative("parent"), True), (_relative("parent", us=False), False),
    (_relative("child", "2016-05-05", us=False), True),
])
def test_who_keeps_head_of_household_in_the_range(dependent, open_status):
    profile = _filer("single", dependent)
    profile.household.filing_status = None
    est = estimate_refund(profile, 2025, IncomeSnapshot(wages=60_000, federal_withholding=6_000))
    assert est.filing_status_used == "single"
    assert (est.high > est.point) is open_status is _says(est, "head_of_household")


# ── tips and overtime need the Social Security number of whoever earned them: IRC 224(e), 225(d) ─────────────────────


@pytest.mark.parametrize("year,extra_pay,with_number,without", [
    # Schedule 1-A (2025), Parts II and III: "You and/or your spouse who received qualified tips must have a valid social security
    # number to claim the deduction." Single, pay 60,000, 6,000 withheld. 2025: 44,250, tax 5,075, refund 925; less 5,000:
    # 39,250, Tax Table 1,192.50 + 12% x 27,350 = 4,475, refund 1,525. 2026: 43,900, 5,023, 977; 38,900, 1,240 + 12% x 26,525 =
    # 4,423, 1,577.
    (2025, {"qualified_overtime_premium": 5_000}, 1_525, 925), (2025, {"qualified_tips": 5_000}, 1_525, 925),
    (2026, {"qualified_overtime_premium": 5_000}, 1_577, 977),
    # Interest on a car loan asks for no number (IRC 163(h)(4)): 44,250 - 2,000 = 42,250, 1,192.50 + 12% x 30,350 = 4,835.
    (2025, {"car_loan_interest": 2_000}, 1_165, 1_165),
    # Before 2025 there is no such deduction: 60,000 - 14,600 = 45,400, 1,160 + 12% x 33,825 = 5,219.
    (2024, {"qualified_overtime_premium": 5_000}, 781, 781),
])
def test_tips_and_overtime_need_a_social_security_number(year, extra_pay, with_number, without):
    income = IncomeSnapshot(wages=60_000, federal_withholding=6_000, **extra_pay)
    own = estimate_refund(_filer("single", tax_id=SSN), year, income)
    itin = estimate_refund(_filer("single", tax_id=ITIN), year, income)
    assert (own.low, own.point, own.high) == (with_number,) * 3
    assert (itin.low, itin.point, itin.high) == (without,) * 3
    assert _says(itin, "No deduction for your tips or overtime") is (with_number != without)
    assert not _says(own, "tips or overtime") and not _says(own, "No tax ID is recorded")
    # Without a recorded number the deduction counts, like the credits, and the answer names it.
    asked = estimate_refund(_filer("single"), year, income)
    assert asked.point == with_number
    assert _says(asked, "needed for the deduction for tips and overtime") is (with_number != without)


def test_each_spouse_needs_the_number_for_the_own_tips_and_overtime():
    # 2025, joint, 100,000 of pay, 8,000 withheld; tips of 10,000 earned with a number, overtime of 4,000 with an ITIN. 68,500 -
    # 10,000 = 58,500: 2,385 + 12% x 34,675 = 6,546, refund 1,454. Both counted (54,500, 6,066): 1,934, the figure before.
    # Neither (68,500, 7,746): 254.
    filer, spouse = _spouse(tax_id=_ans(SSN)), _spouse(tax_id=_ans(ITIN))
    tips = IncomeSnapshot(wages=60_000, federal_withholding=5_000, qualified_tips=10_000)
    overtime = IncomeSnapshot(wages=40_000, federal_withholding=3_000, qualified_overtime_premium=4_000)

    def joint(own, own_id, theirs, their_id):
        return estimate_refund(_filer(JOINT, tax_id=own_id, spouse=their_id), 2025,
                               own.model_copy(update={"spouse": theirs}))

    est = joint(tips, SSN, overtime, spouse)
    assert (est.low, est.point, est.high) == (1_454,) * 3
    assert _says(est, "No deduction for your spouse's tips or overtime")
    turned = joint(overtime, ITIN, tips, filer)
    assert turned.point == 1_454 and _says(turned, "No deduction for your tips or overtime")
    both = joint(overtime, ITIN, tips, spouse)
    assert both.point == 254 and _says(both, "No deduction for your and your spouse's tips or overtime")
    # The spouse whose number is not recorded has no tips and no overtime: nothing to say.
    assert not _says(joint(tips, SSN, IncomeSnapshot(wages=40_000), _spouse()), "tips and overtime")


def test_a_couple_in_one_amount_with_one_itin_has_both_figures():
    # The household above without who earned what: 1,934 if the spouse with the number earned all of it, 254 if the other did.
    income = IncomeSnapshot(wages=100_000, federal_withholding=8_000, qualified_tips=10_000, qualified_overtime_premium=4_000)
    est = estimate_refund(_filer(JOINT, tax_id=SSN, spouse=_spouse(tax_id=_ans(ITIN))), 2025, income)
    assert (est.low, est.point, est.high) == (254, 1_934, 1_934)
    assert any("up to $1,680 lower" in line and "income.spouse" in line for line in est.what_would_change_it)
    neither = estimate_refund(_filer(JOINT, tax_id=ITIN, spouse=_spouse(tax_id=_ans(ITIN))), 2025, income)
    assert (neither.low, neither.point, neither.high) == (254,) * 3


def test_a_head_of_household_still_married_has_no_deduction_for_overtime():
    # IRC 225(e): "If the taxpayer is a married individual (within the meaning of section 7703), this section shall apply only if
    # the taxpayer and the taxpayer's spouse file a joint return"; a nonresident spouse makes the filer unmarried for the
    # filing status only (IRC 2(b)(2)(B)). 2025, one child, pay 60,000, 4,000 withheld: 36,375, 1,700 + 12% x 19,375 = 4,025, less
    # 2,200 = 1,825, refund 2,175. Unmarried, 31,375: 3,425 less 2,200, refund 2,775, the figure of both before.
    income = IncomeSnapshot(wages=60_000, federal_withholding=4_000, qualified_overtime_premium=5_000)
    child = _relative("child", "2016-05-05", True)
    student = VisaPeriod(status="F-1", start=date(2023, 8, 20), end=None, provenance=Provenance.user_stated())
    nonresident = Spouse(us_person=_ans(False), immigration=Immigration(visa_timeline=[student]), residency_facts=ResidencyFacts(
        days_in_us={y: _ans(days) for y, days in {2023: 134, 2024: 330, 2025: 330}.items()}))
    est = estimate_refund(_filer(HOH, child, tax_id=SSN, spouse=nonresident), 2025, income)
    assert est.point == 2_175 and _says(est, "IRC 224(f)")
    assert estimate_refund(_filer(HOH, child, tax_id=SSN), 2025, income).point == 2_775


# ── Form 8959, the line for self-employment income: one spouse's loss does not cut the other's profit ────────────────


@pytest.mark.parametrize("year,own,spouse,tax", [
    # Form 8959 (2025) line 8: "Self-employment income from Schedule SE (Form 1040), Part I, line 6. If you had a loss, enter
    # -0-"; instructions: "Combine amounts from this line if you have multiple Schedules SE." 2026: line 13. 300,000 x 92.35% =
    # 277,050, over 250,000 by 27,050, x 0.9% = 243. Was 0: 200,000 x 92.35% stays below the limit.
    (2025, 300_000, -100_000, 243), (2025, -100_000, 300_000, 243), (2019, 300_000, -100_000, 243), (2026, 300_000, -100_000, 243),
    # Two profits are added, as before. 420 x 92.35% = 388 is under 400 and owes no self-employment tax, so it has no Schedule
    # SE: 280,000 x 92.35% = 258,580, 8,580 x 0.9% = 77. Was 81.
    (2025, 150_000, 150_000, 243), (2025, 280_000, 420, 77),
])
def test_a_loss_of_one_spouse_does_not_lower_the_additional_medicare_tax_of_the_other(year, own, spouse, tax):
    couple = _filer(JOINT, tax_id=SSN, spouse=_spouse(tax_id=_ans("123-45-6780")))
    est = estimate_refund(couple, year, IncomeSnapshot(self_employment_net=own, spouse=IncomeSnapshot(self_employment_net=spouse)))
    assert _amount(est, "additional_medicare_tax") == tax
    if (year, abs(own) + abs(spouse)) == (2025, 400_000):
        # The whole return: self-employment tax 176,100 x 12.4% + 277,050 x 2.9% = 29,871, half 14,936; 200,000 - 14,936 = 185,064,
        # less 31,500 = 153,564, less 20% of it for the business = 122,851; tax 11,157 + 22% x 25,901 = 16,855.
        assert (est.low, est.point, est.high) == (-(16_855 + 29_871 + 243),) * 3


def test_medicare_tax_withheld_is_added_up_with_its_cents():
    # Instructions for Form 1040 (2025), Rounding Off Dollars: "include cents when adding the amounts and round off only the
    # total." Pay 30,035 and 20,035, box 6 435.51 and 290.51: Form 8959 line 19 is 726, line 21 is 50,070 x 1.45% = 726, so no
    # Additional Medicare Tax was withheld. Form by form it was 436 + 291, one dollar too much. Single: 34,320, tax 3,881, refund
    # 1,119. Joint, one form each: 18,570, tax 1,858, refund 3,142.
    first, second = (W2Facts(employer=name, box1=pay, box2=withheld, box3=pay, box5=pay, box6=box6) for name, pay, withheld, box6 in (
        ("First Corp", 30_035, 3_000, "435.51"), ("Second LLC", 20_035, 2_000, "290.51")))
    single = estimate_refund(_filer("single", tax_id=SSN), 2025, IncomeSnapshot(w2s=[first, second]))
    joint = estimate_refund(_filer(JOINT, tax_id=SSN, spouse=_spouse(tax_id=_ans("123-45-6780"))), 2025,
                            IncomeSnapshot(w2s=[first], spouse=IncomeSnapshot(w2s=[second])))
    assert (single.point, joint.point) == (5_000 - 3_881, 5_000 - 1_858)
    assert not _amount(single, "additional_medicare_withholding") and not _amount(joint, "additional_medicare_withholding")


# ── 65 or older: Form 1040 line 12d and the Standard Deduction Chart, IRC 63(f), Schedule 1-A Part V ────────────────


@pytest.mark.parametrize("year,born,point", [
    # Instructions for Form 1040 (2025), line 12d: "If you or your spouse (if you are married and filing a joint return) were
    # born before January 2, 1961 ... check the appropriate box(es)". Single, 60,000 and 6,000 withheld. Chart, one box: 17,750;
    # senior deduction 6,000 (SSN recorded). 36,250, tax 4,115. Born one day later: 60,000 - 15,750 = 44,250, tax 5,075.
    (2025, "1955-03-01", 1_885), (2025, "1961-01-01", 1_885), (2025, "1961-01-02", 925),
    # 2026: 16,100 + 2,050 + 6,000 leaves 35,850, tax 4,057; 43,900, tax 5,023.
    (2026, "1962-01-01", 1_943), (2026, "1962-01-02", 977),
    # Before 2025 there is no senior deduction. 2024: 14,600 + 1,950, 43,450, tax 4,985; 45,400, tax 5,219.
    (2024, "1960-01-01", 1_015), (2024, "1960-01-02", 781),
    # 2019 (1,000 more withheld): 12,200 + 1,650, 46,150, tax 6,017; 47,800, tax 6,380.
    (2019, "1955-01-01", 983), (2019, "1955-01-02", 620),
])
def test_the_standard_deduction_is_higher_from_65_on(year, born, point):
    income = IncomeSnapshot(wages=60_000, federal_withholding=7_000 if year == 2019 else 6_000)
    est = estimate_refund(_filer(born=born, tax_id=SSN), year, income)
    assert (est.low, est.point, est.high) == (point,) * 3
    assert _says(est, "with the additional amount for age 65 or older") == (point not in (925, 977, 781, 620))
    # The age counts for the comparison too. 2025: 16,500 itemized beats 15,750 (43,500, tax 4,985), never 17,750.
    if year == 2025:
        itemized = estimate_refund(_filer(born=born, tax_id=SSN), year, income.model_copy(update={"itemized_deductions": 16_500}))
        assert itemized.point == (1_015 if point == 925 else 1_885)


@pytest.mark.parametrize("year,you,spouse,point", [
    # Joint, 60,000 and 6,000 withheld. 2025: 31,500 + 1,600 and 6,000 for each spouse of 65. One: 20,900, tax 2,093. Both: 13,300,
    # tax 1,333. None: 28,500, tax 2,946. 2023: 27,700 + 1,500, 30,800, tax 3,259; both 29,300, tax 3,079.
    (2025, "1990-06-01", "1958-01-01", 3_907), (2025, "1955-03-01", "1958-01-01", 4_667), (2025, "1990-06-01", "1991-01-01", 3_054),
    (2023, "1990-06-01", "1958-01-01", 2_741), (2023, "1955-03-01", "1958-01-01", 2_921),
])
def test_each_spouse_of_65_counts_on_a_joint_return(year, you, spouse, point):
    couple = _filer(JOINT, born=you, tax_id=SSN, spouse=_spouse(dob=_ans(date.fromisoformat(spouse)), tax_id=_ans("123-45-6780")))
    est = estimate_refund(couple, year, IncomeSnapshot(wages=60_000, federal_withholding=6_000))
    assert (est.low, est.point, est.high) == (point,) * 3


def test_the_spouse_s_age_on_a_separate_return_and_for_a_head_of_household():
    # Line 12d: "If you are married filing separately, you can check the appropriate box(es) on line 12d if your spouse had no
    # income, isn't filing a return, and can't be claimed as a dependent on another person's return"; "Don't check any boxes for
    # your spouse if your filing status is head of household." No senior deduction on a separate return (Schedule 1-A Part V).
    income = IncomeSnapshot(wages=60_000, federal_withholding=6_000)

    def figures(status, own, *children, **amounts):
        couple = _filer(status, *children, born=own, tax_id=SSN, spouse=_spouse(dob=_ans(date(1955, 3, 1)), tax_id=_ans("123-45-6780")))
        est = estimate_refund(couple, 2025, income.model_copy(update=amounts))
        return est, (est.low, est.point, est.high)

    # Own box 15,750 + 1,600: 42,650, tax 4,883. With the box of a spouse without income: 41,050, tax 4,691.
    assert figures(SEPARATE, "1955-03-01", spouse=IncomeSnapshot(wages=1))[1] == (1_117,) * 3
    assert figures(SEPARATE, "1955-03-01", spouse=IncomeSnapshot())[1] == (1_309,) * 3
    # The spouse's amounts are not told: 44,250, tax 5,075; one box at the high end, and at the low end no standard deduction,
    # because the spouse itemizes: 60,000, tax 8,120.
    est, range_ = figures(SEPARATE, "1990-06-01")
    assert range_ == (-2_120, 925, 1_117) and any("$192 higher" in line and "income.spouse" in line for line in est.what_would_change_it)
    # Head of household, one child: 60,000 - 23,625 = 36,375, tax 4,025 less 2,200, whatever the spouse's age.
    assert figures(HOH, "1990-06-01", CHILD)[1] == (4_175,) * 3
    # The filer's own: 23,625 + 2,000 + 6,000 leaves 28,375, tax 3,065 less 2,200.
    assert figures(HOH, "1955-03-01", CHILD)[1] == (5_135,) * 3


@pytest.mark.parametrize("born,low,high", [
    # Line 12d, Death of spouse: "If your spouse was born before January 2, 1961, but died in 2025 before reaching age 65, don't check
    # the box"; "A person is considered to reach age 65 on the day before the person's 65th birthday." The day of death is not
    # recorded. The filer is 70: 20,900 without the spouse's box and 13,300 with it (above).
    ("1960-07-01", 3_907, 4_667), ("1961-01-01", 3_907, 4_667), ("1960-01-01", 4_667, 4_667), ("1961-01-02", 3_907, 3_907),
])
def test_a_spouse_who_died_in_the_year_of_the_65th_birthday(born, low, high):
    widow = _filer(JOINT, born="1955-03-01", tax_id=SSN, spouse=_spouse(dob=_ans(date.fromisoformat(born)), tax_id=_ans("123-45-6780")))
    widow.household.marital_status, widow.household.spouse_death_year = _ans("widowed"), _ans(2025)
    est = estimate_refund(widow, 2025, IncomeSnapshot(wages=60_000, federal_withholding=6_000))
    assert (est.low, est.point, est.high) == (low, low, high)
    assert _says(est, "Your spouse died in the year of the 65th birthday") == (low != high)


def test_a_date_of_birth_that_is_not_recorded_leaves_both_figures_open():
    income = IncomeSnapshot(wages=60_000, federal_withholding=6_000)
    est = estimate_refund(_filer(born=None, tax_id=SSN), 2025, income)
    assert (est.low, est.point, est.high) == (925, 925, 1_885)
    assert any("(identity.dob)" in line and "before January 2, 1961, the result is $960 higher" in line
               for line in est.what_would_change_it)
    # A couple: only the spouse's date is missing. One box and one senior deduction, 3,907 against 3,054.
    couple = estimate_refund(_filer(JOINT, tax_id=SSN, spouse=_spouse(dob=None, tax_id=_ans("123-45-6780"))), 2025, income)
    assert (couple.low, couple.point, couple.high) == (3_054, 3_054, 3_907)
    assert _says(couple, "for your spouse (household.spouse.dob)")
    # The other way: from 65 on there is no EIC without a child (IRC 32(c)(1)(A)(ii)(II)). 9,000 of pay: 649 (EIC Table).
    est = estimate_refund(_filer(born=None, tax_id=SSN), 2025, IncomeSnapshot(wages=9_000, federal_withholding=100))
    assert (est.low, est.point, est.high) == (100, 749, 749) and _says(est, "the result is $649 lower")
    # What the caller said about the age stands where no date does.
    assert estimate_refund(_filer(born=None, tax_id=SSN), 2025, income.model_copy(update={"senior_taxpayer": True})).high == 1_885


def test_the_state_tax_comparison_quotes_the_standard_deduction_of_the_return():
    # 2026, single, 250,000, state tax 17,000. At 67: 16,100 + 2,050 = 18,150, more than the state tax (the senior deduction is
    # phased out at 175,000). 231,850: 41,024 + 32% x 30,075 = 50,648. Under 65: 233,900, tax 51,304; itemized 17,000: 51,016.
    # Box 6: 1.45% of the pay, and 0.9% above 200,000, the Additional Medicare Tax of 450 to the dollar.
    income = IncomeSnapshot(w2s=[W2Facts(box1=250_000, box2=50_000, box5=250_000, box6=4_075, box17=17_000)])
    old, young = (estimate_refund(_filer(born=born, tax_id=SSN), 2026, income) for born in ("1959-03-01", "1990-06-01"))
    assert (old.low, old.point, old.high) == (-648,) * 3 and old.itemizing_comparison.standard_deduction == 18_150
    assert (young.point, young.high) == (-1_304, -1_016) and young.itemizing_comparison.standard_deduction == 16_100


@pytest.mark.parametrize("year,without_number,with_itin", [
    # Schedule 1-A (2025) line 36a: "If you have a valid social security number (see instructions) and were born before January 2,
    # 1961"; IRC 151(d)(5)(C)(iv). Single, born 1955, 60,000 and 6,000 withheld. 2025: with the 6,000 as above 1,885; without it
    # 60,000 - 17,750 = 42,250, tax 4,835. 2026: 1,943 as above; 41,850, tax 4,777. 2024 has no senior deduction: 1,015.
    (2025, 1_885, 1_165), (2026, 1_943, 1_223), (2024, 1_015, 1_015),
])
def test_the_senior_deduction_counts_until_the_number_is_known_to_be_missing(year, without_number, with_itin):
    income = IncomeSnapshot(wages=60_000, federal_withholding=6_000)
    unrecorded, itin = (estimate_refund(_filer(born="1955-03-01", tax_id=number), year, income) for number in (None, ITIN))
    assert (unrecorded.low, unrecorded.point, unrecorded.high) == (without_number,) * 3
    assert (itin.low, itin.point, itin.high) == (with_itin,) * 3
    # Was 1,165 without a word where no number is recorded.
    words = "They are needed for the deduction for people of 65 or older"
    assert _says(unrecorded, words) == (year != 2024) and not _says(itin, words)


def test_no_word_on_the_number_where_the_senior_deduction_lowers_nothing():
    # 12,000 of pay is less than the 17,750 standard deduction, so nothing is left for the 6,000.
    est = estimate_refund(_filer(born="1955-03-01"), 2025, IncomeSnapshot(wages=12_000, federal_withholding=100))
    assert est.point == 100 and not _says(est, "the deduction for people of 65 or older")


def test_each_spouse_needs_the_number_for_the_senior_deduction():
    # Joint, both 65 or older, one ITIN, the other number not recorded: 31,500 + 3,200 + 6,000 leaves 19,300, tax 1,933.
    couple = _filer(JOINT, born="1955-03-01", spouse=_spouse(dob=_ans(date(1958, 1, 1)), tax_id=_ans(ITIN)))
    est = estimate_refund(couple, 2025, IncomeSnapshot(wages=60_000, federal_withholding=6_000))
    assert (est.low, est.point, est.high) == (4_067,) * 3
    assert _says(est, "No tax ID is recorded (identity.tax_id)") and _says(est, "the deduction for people of 65 or older")
    # Neither the date nor the number is recorded: the sentence on the age names both conditions.
    est = estimate_refund(_filer(born=None), 2025, IncomeSnapshot(wages=60_000, federal_withholding=6_000))
    assert (est.low, est.point, est.high) == (925, 925, 1_885)
    assert _says(est, "before January 2, 1961 and have a Social Security number valid for work, the result is $960 higher")


# ── the limit on itemized deductions from 2026: IRC 68, the Itemized Deduction Worksheet (Schedule A, line 18) ───────


@pytest.mark.parametrize("year,status,wages,itemized,deduction,owed", [
    # Draft Instructions for Schedule A (2026), Dec 8, 2026, p. 14: line 5 "$768,700 if married filing jointly", $640,600 single; line 7
    # "the smaller of line 1 or line 6"; line 8 "Multiply line 7 by 5.4% (0.054)". Pub. 505 (2026), Worksheet 2-6, the same. Joint,
    # 900,000 less 60,000: over by 131,300; 5.4% x 60,000 = 3,240. 843,240, tax 234,163; Additional Medicare Tax 5,850. Was 1,198 less.
    (2026, JOINT, 900_000, 60_000, 56_760, 234_163 + 5_850),
    # Over by 100 only: 5. 768,800 - 59,995 = 708,805, tax 185,620; 0.9% x 518,800 = 4,669. At the amount itself: nothing.
    (2026, JOINT, 768_800, 60_000, 59_995, 185_620 + 4_669), (2026, JOINT, 768_700, 60_000, 60_000, None),
    # Single, 700,000: over by 59,400, less than the 100,000: 3,208. 603,208, tax 179,892; 4,500.
    (2026, "single", 700_000, 100_000, 96_792, 179_892 + 4_500),
    # 17,000 - 918 = 16,082 is less than the standard deduction of 16,100: 683,900, tax 209,000.
    (2026, "single", 700_000, 17_000, 16_100, 209_000 + 4_500),
    # 2025 has no such limit.
    (2025, JOINT, 900_000, 60_000, 60_000, None),
])
def test_itemized_deductions_are_cut_from_2026_over_the_amount_of_the_status(year, status, wages, itemized, deduction, owed):
    couple = {"spouse": _spouse()} if status == JOINT else {}
    est = estimate_refund(_filer(status, **couple), year, IncomeSnapshot(wages=wages, itemized_deductions=itemized))
    # Box 6 is not given: the high end takes it that one employer withheld 0.9% of the pay above 200,000.
    assert -_amount(est, "deduction") == deduction and est.low == est.point == est.high - round(0.009 * (wages - 200_000))
    if owed:
        assert est.point == -owed
    cut = itemized - deduction if deduction != 16_100 else 0
    assert _says(est, "IRC 68") == bool(cut) and _says(est, f"Your itemized deductions count ${cut:,} less") == bool(cut)
    assert not _says(est, "not posted")


def test_the_limit_on_itemized_deductions_of_a_separate_return():
    # The spouse's own return: 500,000 is 115,650 over 384,350; 5.4% x 50,000 = 2,700. 452,700, tax 128,581; Additional Medicare Tax
    # 3,375. The filer's: 100,000 - 5,000, tax 15,618, no limit.
    income = IncomeSnapshot(wages=100_000, itemized_deductions=5_000, federal_withholding=200_000,
                            spouse=IncomeSnapshot(wages=500_000, itemized_deductions=50_000))
    est = estimate_refund(_filer(SEPARATE, spouse=_spouse()), 2026, income)
    assert est.point == 200_000 - 15_618 - 128_581 - 3_375 == 52_426
    assert _says(est, "On the separate return your spouse's itemized deductions count $2,700 less")
    assert _says(est, "over $384,350 (the amount for married filing separately)")


def test_the_limit_on_itemized_deductions_of_a_nonresident():
    # Draft Instructions for Form 1040-NR (2026), Dec 10, 2026, p. 47, Itemized Deductions Worksheet, Line 9: the same steps.
    student = Profile(
        identity=Identity(us_person=_ans(False), dob=_ans(date(1990, 6, 1)), tax_id=_ans(SSN)),
        immigration=Immigration(visa_timeline=[VisaPeriod(status="F-1", start=date(2025, 8, 1), provenance=Provenance.user_stated())]),
        residency_facts=ResidencyFacts(days_in_us={2025: _ans(150), 2026: _ans(340)}),
        household=Household(marital_status=_ans("unmarried"), filing_status=_ans("single")))
    est = estimate_refund(student, 2026, IncomeSnapshot(wages=700_000, medicare_wages=0, itemized_deductions=100_000))
    assert est.federal_return == "1040-NR" and (est.low, est.point, est.high) == (-179_892,) * 3


# ── the repayment of advance premium credit comes before the credits: Schedule 2 Part I, Form 1040 lines 17 and 18 ──


@pytest.mark.parametrize("year,wages,refund", [
    # Schedule 2 (2025) line 1a "Excess advance premium tax credit repayment", line 3 to Form 1040 line 17; line 18 "Add lines 16
    # and 17"; line 22 "Subtract line 21 from line 18". Head of household with a parent, 1,000 withheld, credit of 500. Benchmark
    # 6,000, advance 7,500, income under 150% of the poverty line: nothing to pay oneself, 1,500 too much, at most 750 back (Form
    # 8962 Table 5). 2025: 27,000 - 23,625 = 3,375, tax 338; 338 + 750 - 500 = 588. Was a refund of 250.
    (2025, 27_000, 1_000 - 588),
    # 2024: 25,000 - 21,900 = 3,100, tax 313; 313 + 750 - 500 = 563. Was 250.
    (2024, 25_000, 1_000 - 563),
])
def test_the_credits_also_pay_the_repayment_of_advance_premium_credit(year, wages, refund):
    income = IncomeSnapshot(wages=wages, federal_withholding=1_000, aca_premiums=6_000, aca_slcsp=6_000, aca_aptc=7_500)
    est = estimate_refund(_filer(HOH, _relative("mother", us=True)), year, income)
    assert (_amount(est, "aptc_repayment"), _amount(est, "ctc_odc_nonrefundable")) == (750, -500)
    assert (est.low, est.point, est.high) == (refund,) * 3


def test_a_repayment_leaves_less_of_the_child_tax_credit_to_the_refundable_part():
    # 2026, two children, 30,000 of pay: 5,850, tax 588. 30,000 is 112.6% of 26,650: 2.10% of it, 630, is one's own; the credit is
    # 10,000 - 630 = 9,370 and 12,370 was paid in advance: 3,000 back, no cap from 2026. Schedule 8812, Credit Limit Worksheet A,
    # line 1 "the amount from line 18": 3,588 of the 4,400 pay it all, 812 are refunded. EIC: 7,316 - 21.06% x (30,025 - 23,890) =
    # 6,024. Was 7,424.
    income = IncomeSnapshot(wages=30_000, federal_withholding=1_000, aca_premiums=14_000, aca_slcsp=10_000, aca_aptc=12_370)
    est = estimate_refund(_filer(HOH, CHILD, SECOND), 2026, income)
    assert (_amount(est, "aptc_repayment"), _amount(est, "ctc_odc_nonrefundable"), _amount(est, "actc_refundable")) == (
        3_000, -3_588, -812)
    assert est.point == 1_000 + 812 + 6_024 == 7_836


def test_a_roommate_counts_in_the_premium_credit_as_for_the_credit_of_500():
    # 2025, single, 40,000 of pay: 24,250, tax 2,675. With the roommate as a dependent a household of two: 195% of 20,440, 1.80%, 720
    # one's own, premium credit 5,280. Alone: 265% of 15,060, 4.60%, 1,840, premium credit 4,160, and no 500.
    income = IncomeSnapshot(wages=40_000, federal_withholding=3_000, aca_premiums=6_000, aca_slcsp=6_000)
    est = estimate_refund(_living_in(_filer("single", _relative("roommate")), 2025, "CA"), 2025, income)
    assert (est.low, est.point, est.high) == (3_000 - 2_675 + 4_160, *(3_000 - 2_175 + 5_280,) * 2) == (4_485, 6_105, 6_105)


# ── three or more children: Schedule 8812 Part II-B (2019 and 2020: Part II), IRC 24(d)(1)(B)(ii) ───────────────────

THIRD = _child("2019-03-03")


@pytest.mark.parametrize("year,interest", [(2019, 3_700), (2022, 10_400), (2025, 12_300), (2026, 12_300)])
def test_payroll_tax_can_carry_the_refunded_child_credit_of_three_children(year, interest):
    # Schedule 8812 (2025) line 21 "Withheld social security, Medicare ... taxes from Form(s) W-2, boxes 4 and 6", line 24 the EIC, line
    # 26 "Enter the larger of line 20 or line 25". Head of household, pay 4,000, too much interest for an EIC, no tax. Line 20:
    # 15% x 1,500 = 225. Line 21: 248 + 58 = 306. Was 225.
    form = W2Facts(box1=4_000, box3=4_000, box4=248, box5=4_000, box6=58)
    three = _filer(HOH, CHILD, SECOND, THIRD)
    est = estimate_refund(three, year, IncomeSnapshot(w2s=[form], interest=interest))
    assert (est.low, est.point, est.high) == (306,) * 3
    # Two children: "Otherwise, skip Part II-B".
    assert estimate_refund(_filer(HOH, CHILD, SECOND), year, IncomeSnapshot(w2s=[form], interest=interest)).point == 225
    # The boxes are not given: 7.65% of 4,000 at the high end.
    est = estimate_refund(three, year, IncomeSnapshot(wages=4_000, interest=interest))
    assert (est.low, est.point, est.high) == (225, 225, 306)
    assert _says(est, "Social Security and Medicare tax taken from your pay") and _says(est, "the result is $81 higher")
    # Nor on a form that was given without them. A form that shows no such tax is an answer.
    est = estimate_refund(three, year, IncomeSnapshot(w2s=[W2Facts(box1=4_000)], interest=interest))
    assert (est.low, est.point, est.high) == (225, 225, 306)
    est = estimate_refund(three, year, IncomeSnapshot(w2s=[W2Facts(box1=4_000, box4=0, box6=0)], interest=interest))
    assert (est.low, est.point, est.high) == (225,) * 3


@pytest.mark.parametrize("year", [2019, 2025])
def test_half_of_the_self_employment_tax_counts_as_payroll_tax(year):
    # Line 22: Schedule 1 line 15 (IRC 24(d)(2)(A)(ii): "50 percent of the taxes imposed by section 1401"). Separate return, so no
    # EIC; profit 5,000: 4,617.50 x 15.3% = 706, half 353. 15% x (5,000 - 353 - 2,500) = 322. Was 322 - 706.
    est = estimate_refund(_filer(SEPARATE, CHILD, SECOND, THIRD, spouse=_spouse()), year, IncomeSnapshot(self_employment_net=5_000))
    assert (est.low, est.point, est.high) == (353 - 706,) * 3


def test_the_earned_income_credit_comes_off_the_payroll_tax():
    # Line 24. 2025, pay 80,000 and a business loss of 70,000: earned income 10,000, EIC Table 4,511, no tax. Line 20: 1,125. Line 25:
    # 4,960 + 1,160 - 4,511 = 1,609. Was 5,636.
    form = W2Facts(box1=80_000, box3=80_000, box4=4_960, box5=80_000, box6=1_160)
    est = estimate_refund(_filer(HOH, CHILD, SECOND, THIRD), 2025, IncomeSnapshot(w2s=[form], self_employment_net=-70_000))
    assert (_amount(est, "eitc"), _amount(est, "actc_refundable")) == (-4_511, -1_609) and est.point == est.low == 6_120
    slots = [line.slot for line in est.composition]
    assert slots.index("actc_refundable") < slots.index("eitc")


# ── open amounts in the range: Form 8863 line 7 (IRC 25A(i), 1(g)), the foreign tax credit without Form 1116 (IRC 904(j)) ──


@pytest.mark.parametrize("year,born,wages,low,point,words", [
    # Instructions for Form 8863 (2025), line 7: no refunded part for a filer who was "Over age 18 and under age 24 at the end of
    # 2025 and a full-time student" with earned income "less than one-half of your support", a parent alive, no joint return.
    # Single, 1,000 withheld, 4,000 of expenses: credit 2,500, 1,000 of it refunded. 20,000 - 15,750 = 4,250, tax 428, paid by the
    # rest: 2,000. Without the refunded part: 1,000.
    (2025, "2002-06-01", 20_000, 1_000, 2_000, "you were a full-time student, you earned less than half"),
    # Instructions for Form 8615 (2025): born on January 1, 2002 counts as 24 at the end of 2025.
    (2025, "2002-01-02", 20_000, 1_000, 2_000, "you were a full-time student"), (2025, "2002-01-01", 20_000, 2_000, 2_000, None),
    # At 18 nobody asks for a full-time student, under 18 nobody for the support.
    (2025, "2007-06-01", 20_000, 1_000, 2_000, "It is not refunded if you earned less than half of your own support and a parent"),
    (2025, "2008-01-02", 20_000, 1_000, 2_000, "It is not refunded if a parent of yours was alive"),
    # 2019: 20,000 - 12,200 = 7,800, tax 783, less than 1,500: the same figures. 2026: 3,900, tax 393.
    (2019, "1996-06-01", 20_000, 1_000, 2_000, "full-time student"), (2019, "1996-01-01", 20_000, 2_000, 2_000, None),
    (2026, "2003-06-01", 20_000, 1_000, 2_000, "full-time student"),
    # 40,000 - 15,750 = 24,250, tax 2,675: the whole credit of 2,500 lowers the tax, refunded or not. 1,000 - 175 = 825.
    (2025, "2002-06-01", 40_000, 825, 825, None),
])
def test_the_refunded_education_credit_of_a_filer_under_24_is_open(year, born, wages, low, point, words):
    income = IncomeSnapshot(wages=wages, federal_withholding=1_000, aotc_qualified_expenses=[4_000], aotc_students_ssn_ok=[True])
    # Nobody can claim this person: on the return of one who is claimed there is no education credit (IRC 25A(g)(3)).
    person = _filer(born=born, tax_id=SSN)
    person.identity.claimed_as_dependent = _ans(False)
    est = estimate_refund(person, year, income)
    assert (est.low, est.point, est.high) == (low, point, point)
    assert _says(est, "Form 8863, line 7") == (words is not None) and (words is None or _says(est, words))
    assert not words or _says(est, "the result is $1,000 lower")


def test_the_refunded_education_credit_on_a_joint_return_and_without_a_date_of_birth():
    # Joint, 36,000 - 31,500 = 4,500, tax 453: 2,000 whatever the age ("You're not filing a joint return" is a condition).
    income = IncomeSnapshot(wages=36_000, federal_withholding=1_000, aotc_qualified_expenses=[4_000])
    couple = _filer(JOINT, born="2003-06-01", spouse=_spouse(dob=_ans(date(2003, 7, 1))))
    est = estimate_refund(couple, 2025, income)
    assert (est.low, est.point, est.high) == (2_000,) * 3 and not _says(est, "line 7")
    # Nobody recorded the age: single, 20,000 as above, and 65 or older would change nothing but the tax the credit pays.
    est = estimate_refund(_filer(born=None), 2025, income.model_copy(update={"wages": 20_000}))
    assert (est.low, est.point) == (1_000, 2_000) and _says(est, "(record identity.dob)")


@pytest.mark.parametrize("year,status,paid,by", [
    # Instructions for Form 1040 (2025), Schedule 3 line 1: no Form 1116 if "The total of your foreign taxes wasn't more than $300
    # (not more than $600 if married filing jointly)" and the other conditions are met; "the smaller of (a) your total foreign
    # taxes, or (b)" the tax. IRC 904(j)(2)(B), the same in every year.
    (2025, "single", "120", 120), (2025, "single", "300", 300), (2025, "single", "300.40", 0), (2025, JOINT, "600", 600),
    (2025, JOINT, "601", 0), (2019, "single", "120", 120), (2026, "single", "300", 300),
])
def test_a_small_foreign_tax_is_in_the_high_end(year, status, paid, by):
    couple = {"spouse": _spouse()} if status == JOINT else {}
    income = IncomeSnapshot(wages=60_000, dividends=3_000, qualified_dividends=0, federal_withholding=6_000)
    plain = estimate_refund(_filer(status, **couple), year, income).point
    est = estimate_refund(_filer(status, **couple), year, income.model_copy(update={"foreign_tax_paid": Decimal(paid)}))
    assert (est.low, est.point, est.high) == (plain, plain, plain + by)
    assert _says(est, f"needs no Form 1116 and the result is ${by:,} higher") == bool(by)
    assert _says(est, "NOT ESTIMATED — the foreign tax credit") == (not by)
    if (year, status) == (2025, "single"):   # 63,000 - 15,750 = 47,250, tax 5,435
        assert plain == 6_000 - 5_435


def test_the_foreign_tax_credit_comes_before_the_child_tax_credit():
    # Schedule 8812, Credit Limit Worksheet A takes Schedule 3 line 1 off the tax. 2025, head of household, one child, 30,000 of pay:
    # tax 638; 1,562 refunded, with 100 of foreign tax 1,662, still under 1,700. EIC 4,328 - 15.98% x (30,025 - 23,350) = 3,261.
    income = IncomeSnapshot(wages=30_000, federal_withholding=500, foreign_tax_paid=Decimal(100))
    est = estimate_refund(_filer(HOH, CHILD), 2025, income)
    assert (est.low, est.point, est.high) == (5_323, 5_323, 5_423) and 5_323 == 500 + 1_562 + 3_261
    # No tax, no credit: 10,000 of pay, single at 35 with the EIC of 649 (EIC Table).
    est = estimate_refund(_filer(), 2025, IncomeSnapshot(wages=10_000, foreign_tax_paid=Decimal(100)))
    assert (est.low, est.point, est.high) == (649,) * 3 and _says(est, "$100 of foreign tax that you entered does not change")
