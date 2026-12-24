"""Wrong values in estimate_refund and compare_scenarios that are older than the Schedule 3-A rule, found by the reviews
of 2026-12-23 (docs/CHANGELOG.md): the filer's own number and age for the earned income and child tax credits, the business
income deduction, and the scenario walk. Fictional households; every figure is worked by hand beside its test.
"""
from __future__ import annotations

from datetime import date

import pytest

from taxfill_core.estimate import IncomeSnapshot, _valid_ssn, estimate_refund
from taxfill_core.qbi import qbi_deduction
from taxfill_core.scenarios import compare_scenarios
from taxfill_core.schemas.profile import Answer, Dependent, Household, Identity, Profile, Provenance, Spouse

US = Provenance.user_stated()
ITIN = "999-88-1234"    # starts with 9


def _ans(v):
    return Answer(value=v, provenance=US)


def _child(born: str, ssn: bool | None = True) -> Dependent:
    return Dependent(name="Child", relationship="child", dob=date.fromisoformat(born), has_ssn=ssn, provenance=US)


def _filer(status: str = "single", *children: Dependent, born: str | None = "1990-06-01", tax_id: str | None = None,
           spouse: Spouse | None = None) -> Profile:
    """A U.S. citizen, so Schedule 3-A holds nothing back."""
    return Profile(
        household=Household(
            marital_status=_ans("married" if spouse is not None else "unmarried"), filing_status=_ans(status),
            hoh_qualifying_person=_ans(True) if status == "head_of_household" else None, dependents=list(children),
            spouse=spouse),
        identity=Identity(us_person=_ans(True), dob=_ans(date.fromisoformat(born)) if born else None,
                          tax_id=_ans(tax_id) if tax_id else None))


def _amount(est, slot: str) -> int:
    return sum(c.amount for c in est.composition if c.slot == slot)


def _says(est, words: str) -> bool:
    return any(words in a for a in est.assumptions)


# ── the filer's own number: IRC 32(c)(1)(E), 32(m), 24(h)(7) ─────────────────


@pytest.mark.parametrize("year,right,child_credits", [
    # By hand, head of household, one child, wages 30,000, 500 withheld. The child tax credit asks for the filer's SSN from
    # 2025. 2024: tax on 8,100 = 813, paid by the credit of 2,000, and 1,187 on top. 2025: tax on 6,375 = 638 less the $500
    # credit for other dependents. 2026: tax on 5,850 = 588 less 500.
    (2024, 500 + 1_187, (-813, -1_187)), (2025, 500 - 138, (-500, 0)), (2026, 500 - 88, (-500, 0))])
def test_a_filer_with_an_itin_gets_neither_credit(year, right, child_credits):
    # Was: 5,323 for 2025, with 3,261 of earned income credit.
    income = IncomeSnapshot(wages=30_000, federal_withholding=500)
    est = estimate_refund(_filer("head_of_household", _child("2020-05-19"), tax_id=ITIN), year, income)
    assert est.point == right and _amount(est, "eitc") == 0
    assert (_amount(est, "ctc_odc_nonrefundable"), _amount(est, "actc_refundable")) == child_credits
    assert _says(est, "No earned income credit: it needs a Social Security number valid for work")
    assert _says(est, "Each child counts for the $500 credit for other dependents instead") == (year >= 2025)
    # With an SSN, or no number on record, the credits are counted. The second answer says what it assumes.
    known = estimate_refund(_filer("head_of_household", _child("2020-05-19")), year,
                            income.model_copy(update={"education_ssn_taxpayer": True}))
    blank = estimate_refund(_filer("head_of_household", _child("2020-05-19")), year, income)
    assert known.point == blank.point > right + 2_000 and not _says(known, "No tax ID is recorded")
    assert _says(blank, "No tax ID is recorded (identity.tax_id), so this estimate assumes Social Security numbers")


def test_a_spouse_with_an_itin_ends_the_earned_income_credit_of_the_joint_return_only():
    # By hand, 2026, wages 30,000 under the 32,200 deduction, one child: ACTC 1,700, and EIC 4,427 only with two SSNs.
    income = IncomeSnapshot(wages=30_000, federal_withholding=1_500, education_ssn_taxpayer=True)

    def point(spouse_id: str | None, own: bool = True):
        profile = _filer("married_filing_jointly", _child("2019-02-02"),
                         spouse=Spouse(us_person=_ans(True), tax_id=_ans(spouse_id) if spouse_id else None))
        return estimate_refund(profile, 2026, income.model_copy(update={"education_ssn_taxpayer": own}))

    est = point(ITIN)
    assert (est.low, est.point, est.high) == (3_200,) * 3                       # was 7,627
    assert _says(est, "No earned income credit on the joint return") and _says(est, "The recorded tax ID of your spouse")
    est = point(None)
    assert est.point == 7_627 and _says(est, "No tax ID is recorded (household.spouse.tax_id)")
    est = point(ITIN, own=False)                                                # neither spouse has one: no child tax credit
    assert est.point == 1_500 and _amount(est, "actc_refundable") == 0
    # The answer given beside the income counts too when the spouse has an income snapshot. Was: lost there.
    said = income.model_copy(update={"education_ssn_spouse": False, "spouse": IncomeSnapshot()})
    est = estimate_refund(_filer("married_filing_jointly", _child("2019-02-02"), spouse=Spouse(us_person=_ans(True))), 2026, said)
    assert est.point == 3_200


@pytest.mark.parametrize("recorded,ssn", [
    (ITIN, False), ("999881234", False), ("9XX-XX-1234", False), ("NRA", False), ("none", False),
    # A masked or cut number does not say which one it is.
    ("XXX-XX-1234", None), ("***-**-1234", None), ("1234", None), ("", None), (None, None)])
def test_a_recorded_number_is_an_itin_or_not_known(recorded, ssn):
    assert _valid_ssn(_ans(recorded) if recorded is not None else None) is ssn


# ── the age without a qualifying child: IRC 32(c)(1)(A)(ii)(II), 32(n) ───────


@pytest.mark.parametrize("year,credit", [(2023, 600), (2024, 632), (2025, 649), (2026, 664)])
def test_without_a_child_the_earned_income_credit_is_for_filers_of_25_to_64(year, credit):
    # Single, wages 9,000, 100 withheld: the plateau of the EIC Table without a child, and no tax.
    income = IncomeSnapshot(wages=9_000, federal_withholding=100)

    def est(born, **more):
        return estimate_refund(_filer(born=born, **more), year, income)

    # The instructions' own dates: born on January 1 is 25, or not yet 65, for the year that ended the day before.
    for born in (f"{year - 64}-01-01", f"{year - 24}-01-01", f"{year - 40}-06-01"):
        assert est(born).point == 100 + credit, born
    for born in (f"{year - 65}-12-31", f"{year - 24}-01-02", f"{year - 24}-06-01"):   # was paid at any age
        assert est(born).point == 100 and _says(est(born), "No recorded date of birth is within those ages"), born
    unknown = est(None)
    assert unknown.point == 100 + credit and _says(unknown, f"(${credit:,} here) is counted, but without a qualifying")
    assert _says(unknown, "Record identity.dob before you count on it.")
    # On a joint return one spouse of that age is enough.
    for spouse_born, amount in ((f"{year - 40}-06-01", credit), (f"{year - 70}-06-01", 0)):
        joint = est(f"{year - 70}-06-01", status="married_filing_jointly",
                    spouse=Spouse(us_person=_ans(True), dob=_ans(date.fromisoformat(spouse_born))))
        assert -_amount(joint, "eitc") == amount


def test_2021_had_ages_of_its_own():
    # IRC 32(n): from 19, for a student from 24 (born before January 2, 1998), and no upper age. 9,025 x 15.3% = 1,381.
    income = IncomeSnapshot(wages=9_000, federal_withholding=100)
    for born, credit, words in (("1950-06-01", 1_381, None), ("1998-01-01", 1_381, None),
                                ("2001-06-01", 1_381, "At 19 to 23 do not count on it if you were a student."),
                                ("2003-06-01", 0, "No recorded date of birth is within those ages")):
        est = estimate_refund(_filer(born=born), 2021, income)
        assert -_amount(est, "eitc") == credit, born
        assert _says(est, "without a qualifying child the 2021 credit starts at age 19") == bool(words)
        assert words is None or _says(est, words)


def test_an_older_child_who_could_count_is_named():
    # The note hung on a label ("formula approximation") that no year has printed since the packs carry the EIC Table.
    income = IncomeSnapshot(wages=24_000, federal_withholding=900)
    named = "this estimate counts children under 19 only"
    for second, on in ((_child("2007-02-02"), True), (_child("2007-02-02", ssn=None), True),
                       (_child("2007-02-02", ssn=False), False), (_child("2013-02-02"), False)):
        assert _says(estimate_refund(_filer("head_of_household", _child("2015-02-02"), second), 2026, income), named) == on
    # Nothing to gain at this income: nothing to say.
    est = estimate_refund(_filer("head_of_household", _child("2015-02-02"), _child("2007-02-02")), 2026,
                          IncomeSnapshot(wages=95_000))
    assert not _says(est, named)


def test_a_range_with_the_separate_return_says_that_it_has_no_earned_income_credit():
    # IRC 32(d): a joint return only, or the separated spouses of (2)(B). This note hung on the same dead label.
    profile = _filer("married_filing_jointly", _child("2015-02-02"), spouse=Spouse(us_person=_ans(True)))
    income = IncomeSnapshot(wages=24_000, federal_withholding=900)
    named = "The earned income credit is never counted on the married-filing-separately return here"
    assert not _says(estimate_refund(profile, 2026, income), named)
    profile.household.filing_status = None
    assert _says(estimate_refund(profile, 2026, income), named)


# ── the qualified business income deduction: IRC 199A, Form 8995 (2025) ──────


@pytest.mark.parametrize("status,children,income,deduction,point", [
    # Head of household, one child, profit 60,000, 5,000 paid. SE tax 8,478, half 4,239, AGI 55,761, less 23,625 = 32,136:
    # 20% of that is less than 20% of the profit. Tax on 25,709 = 2,747 - 2,200 + 8,478 - 5,000.
    ("head_of_household", 1, IncomeSnapshot(self_employment_net=60_000, estimated_payments=5_000), 6_427, -4_025),
    # Single, wages 90,000 and profit 10,000: 20% x (10,000 - 707) = 1,859. Tax on 81,684 = 12,883, and 1,413 of SE tax.
    ("single", 0, IncomeSnapshot(wages=90_000, self_employment_net=10_000), 1_859, -14_296),
    # Single, profit 30,000 and a long-term gain of 20,000: 20% x (32,130 - 20,000) = 2,426. Of the 29,704 left, 9,704 is
    # ordinary income, taxed 973, and the gain is in the 0% bracket. SE tax 4,239.
    ("single", 0, IncomeSnapshot(self_employment_net=30_000, capital_gain_long=20_000), 2_426, -5_212),
    # The same with 20,000 of qualified dividends: 199A(a)(2)(B) takes the net capital gain "as defined in section 1(h)",
    # which counts them.
    ("single", 0, IncomeSnapshot(self_employment_net=30_000, dividends=20_000, qualified_dividends=20_000),
     2_426, -5_212),
])
def test_the_business_income_deduction_of_2025_is_taken(status, children, income, deduction, point):
    est = estimate_refund(_filer(status, *[_child("2020-05-19")] * children), 2025, income)
    assert -_amount(est, "qbi_deduction") == deduction and est.point == point
    assert sum(c.effect for c in est.composition) == est.point
    assert _says(est, "The qualified business income deduction (IRC 199A) is 20% of the business profit")
    assert any("Form 8995" in f for f in est.roadmap.returns_and_forms)
    # The calc op, which works the printed form, takes the same.
    before = _amount(est, "taxable_income") + deduction
    half = _amount(est, "se_tax") - _amount(est, "se_tax") // 2
    op = qbi_deduction(before, status, 2025, [{"qbi": income.self_employment_net - half}],
                       net_capital_gain=income.capital_gain_long + income.qualified_dividends)
    assert op.deduction == deduction


def test_where_the_business_income_deduction_is_not_taken_the_answer_says_so():
    income = IncomeSnapshot(self_employment_net=60_000, estimated_payments=5_000)
    filer = _filer("head_of_household", _child("2020-05-19"))
    for year in (2023, 2024, 2026):    # no Form 8995 figures in these packs
        est = estimate_refund(filer, year, income)
        assert [(m.block, m.direction) for m in est.missing_blocks] == [("tax.qbi_deduction", "understates_refund")]
        assert _says(est, "NOT ESTIMATED: the qualified business income deduction") and not _amount(est, "qbi_deduction")
    est = estimate_refund(_filer(), 2025, IncomeSnapshot(self_employment_net=260_000))    # over 197,300: Form 8995-A
    assert not _amount(est, "qbi_deduction") and not est.missing_blocks
    assert _says(est, "The qualified business income deduction (IRC 199A) is NOT in this estimate")
    # A loss, or no taxable income, leaves nothing to deduct.
    for nothing in (IncomeSnapshot(wages=60_000, self_employment_net=-5_000), IncomeSnapshot(self_employment_net=8_000)):
        assert not any("199A" in a for a in estimate_refund(_filer(), 2026, nothing).assumptions)


# ── compare_scenarios: a baseline with income_overrides ──────────────────────


def _walk(first: dict, second: dict):
    income = IncomeSnapshot(wages=60_000, federal_withholding=5_000)
    r = compare_scenarios(_filer(), 2026, income, [
        {"name": "first", "filing_status": "single", "income_overrides": first},
        {"name": "second", "filing_status": "single", "income_overrides": second}])
    delta = r.deltas[0]
    assert sum(s.delta for s in delta.input_attribution) == delta.delta == (
        r.outcomes[1].bottom_line - r.outcomes[0].bottom_line)
    return [o.bottom_line for o in r.outcomes], [(s.changed, s.delta) for s in delta.input_attribution]


def test_the_scenario_walk_starts_from_the_baseline_s_own_overrides():
    # By hand, single, 5,000 withheld. Wages 80,000: tax on 63,900 = 8,776. Wages 60,000: tax on 43,900 = 5,023.
    # Was: a crash, "the attribution walk ended at -3776 but the scenario computes -23".
    assert _walk({"wages": 80_000}, {}) == ([-3_776, -23], [("income.wages: 80000 -> 60000", 3_753)])
    assert _walk({"wages": 80_000}, {"wages": 50_000})[1][0][0] == "income.wages: 80000 -> 50000"
    # What both scenarios change alike is no step.
    figures, steps = _walk({"wages": 80_000, "federal_withholding": 9_000}, {"wages": 80_000})
    assert steps == [("income.federal_withholding: 9000 -> 5000", -4_000)]
    # Fields the snapshot checks against each other move together, also when only the baseline has one of them.
    figures, steps = _walk({"interest": 900, "bank_deposit_interest": 900}, {"interest": 100})
    assert len(steps) == 1 and "interest: 900 -> 100; income.bank_deposit_interest: 900 -> 0" in steps[0][0]
