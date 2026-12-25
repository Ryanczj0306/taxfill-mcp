"""estimate_refund and the facts about the people on a return that no document shows (read 2026-12-23).

Every household is worked by hand first; the comment beside it is that working, from the Instructions for Form 1040 of its
year ("i1040gi"), the IRS publications and the Code. The Tax Table prints the tax at the middle of each row of $50 (rows of
$25 below $3,000), and the EIC Table the credit at the middle of each row of $50."""
from __future__ import annotations

from datetime import date

import pytest

from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.knowledge import load_knowledge
from taxfill_core.scenarios import _apply_overrides
from taxfill_core.schemas.profile import (
    Answer,
    Dependent,
    Household,
    Identity,
    Immigration,
    IncomeDocument,
    Profile,
    Provenance,
    ResidencePeriod,
    ResidencyFacts,
    Spouse,
    StateFootprintYear,
    VisaPeriod,
)

US = Provenance.user_stated()


def _ans(v):
    return Answer(value=v, provenance=US)


def _given(facts):
    return {k: _ans(v) for k, v in facts.items()}


def _child(born, ssn=True, **more):
    return Dependent(name="Kid", relationship="child", dob=date.fromisoformat(born), has_ssn=ssn, provenance=US, **more)


def _spouse(born="1990-06-01", **more):
    return Spouse(name=_ans("Sam Test"), us_person=_ans(True), dob=_ans(date.fromisoformat(born)),
                  tax_id=_ans("123-45-6780"), **_given(more))


def _nonresident_spouse():
    """On an F-2 visa since August 2024: those days do not count toward U.S. residency."""
    return Spouse(name=_ans("Sam Test"), us_person=_ans(False), immigration=Immigration(visa_timeline=[
        VisaPeriod(status="F-2", start=date(2024, 8, 1), provenance=US)]),
        residency_facts=ResidencyFacts(days_in_us={2023: _ans(0), 2024: _ans(140), 2025: _ans(330)}))


def _filer(status, *children, born="1990-06-01", spouse=None, me=(), **household):
    """A U.S. citizen with an SSN; ``me`` is what the profile says about the filer, ``household`` about the household."""
    return Profile(
        identity=Identity(name=_ans("Dec Test"), dob=_ans(date.fromisoformat(born)) if born else None,
                          **_given({"us_person": True, "tax_id": "123-45-6789"} | dict(me))),
        household=Household(filing_status=_ans(status) if status else None, dependents=list(children), spouse=spouse,
                            **_given({"marital_status": "married" if spouse else "unmarried"} | household)))


def _living_in(profile, year, *states):
    """The profile with a home in each of these states, one after the other."""
    lived = [ResidencePeriod(state=state, start=date(year, 1 + 6 * i, 1), provenance=US) for i, state in enumerate(states)]
    return profile.model_copy(update={"state_footprint": {year: StateFootprintYear(lived=lived)}})


def _estimate(profile, year, **income):
    return estimate_refund(profile, year, IncomeSnapshot(**income))


def _figures(est):
    return est.low, est.point, est.high


def _amount(est, slot):
    return sum(line.amount for line in est.composition if line.slot == slot)


def _says(est, *words):
    return any(all(w in text for w in words) for text in [*est.assumptions, *est.what_would_change_it])


CLAIMABLE = {"claimed_as_dependent": True}
SUPPORTED = {"income_under_limit": True, "paid_most_support": True}  # what makes a parent or a grown child a dependent


# ── C1: somebody else can claim the filer ────────────────────────────────────
def test_every_year_has_the_deduction_of_a_dependent_and_the_amount_of_form_8615():
    """Rev. Procs. 2018-57 to 2025-32, sec. 3 or 4, "Dependent", and line 2 of each year's Form 8615, which is twice the least
    deduction (IRC 1(g)(4)(A)(ii))."""
    amounts = {}
    for year in range(2019, 2027):
        credits = load_knowledge("federal", year).credits
        rule = credits.dependent_standard_deduction
        amounts[year] = (rule["least"], rule["added_to_earned_income"])
        assert credits.child_unearned_income["over"] == 2 * rule["least"]
    assert amounts == {2019: (1100, 350), 2020: (1100, 350), 2021: (1100, 350), 2022: (1150, 400), 2023: (1250, 400),
                       2024: (1300, 450), 2025: (1350, 450), 2026: (1350, 450)}


@pytest.mark.parametrize("year, born, income, deduction, refund", [
    # Hand case rw08: 19 years old, wages 5,200, 260 withheld. 5,200 + 450 = 5,650; no tax; no EIC at 19. 260 back.
    (2025, "2006-08-08", dict(wages=5_200, federal_withholding=260), 5_650, 260),
    # Hand case rw09: 17, wages 850, 40 withheld. 850 + 450 = 1,300 is less than the least amount of 1,350. 40 back.
    (2025, "2008-02-25", dict(wages=850, federal_withholding=40), 1_350, 40),
    # Hand case rw11: 19, wages 6,000, interest 1,100, 180 withheld. 6,450; taxable 650; tax 66 (row 650-675). 114 back.
    (2025, "2006-05-29", dict(wages=6_000, interest=1_100, federal_withholding=180), 6_450, 114),
    # Hand case e13: 19, wages 6,200, interest 700, 180 withheld. 6,650; taxable 250; tax 26 (row 250-275). 154 back.
    (2026, "2007-06-10", dict(wages=6_200, interest=700, federal_withholding=180), 6_650, 154),
    # Pub. 501 (2025), p. 24, Example 1: 16, interest 780, wages 150: deduction 1,350, so no tax on 930.
    (2025, "2009-01-15", dict(wages=150, interest=780), 1_350, 0),
    # Before 2025 with that year's amounts: 19 in 2022, wages 3,000, interest 900. 3,000 + 400 = 3,400; taxable 500; tax 51
    # (row 500-525: 512.50 x 10%). 200 withheld, 149 back.
    (2022, "2003-02-01", dict(wages=3_000, interest=900, federal_withholding=200), 3_400, 149),
])
def test_a_filer_somebody_can_claim_takes_the_deduction_of_a_dependent(year, born, income, deduction, refund):
    est = _estimate(_filer("single", born=born, me=CLAIMABLE), year, **income)
    assert _figures(est) == (refund, refund, refund)
    assert _amount(est, "deduction") == -deduction and _amount(est, "eitc") == 0


def test_on_two_separate_returns_each_person_has_their_own_answer():
    """Pub. 501 (2025), p. 24, Example 2: 22 years old, married, separate return, interest 1,500, wages 3,800: a deduction of
    4,250. Taxable 1,050, tax 106 (row 1,050-1,075). The spouse: wages 20,000 less 15,750, taxable 4,250, tax 428, 900
    withheld, 472 back. Together 366. With the answer about the spouse instead: 5,300 less 15,750 is no tax, and 20,000 +
    450 is more than 15,750, so nothing changes for the spouse: 472."""
    income = dict(wages=3_800, interest=1_500, spouse=IncomeSnapshot(wages=20_000, federal_withholding=900))
    mine = _estimate(_filer("married_filing_separately", born="2003-03-15", spouse=_spouse("2003-05-01"), me=CLAIMABLE),
                     2025, **income)
    assert mine.point == 366 and _amount(mine, "deduction") == -4_250
    theirs = _estimate(_filer("married_filing_separately", spouse=_spouse("2003-05-01", **CLAIMABLE)), 2025, **income)
    assert theirs.point == 472 and _amount(theirs, "deduction") == -15_750


@pytest.mark.parametrize("year, born, income, low, point, words", [
    # Hand case e13 without the answer: 16,100 leaves no tax, 180 back; as a dependent 154 (above).
    (2026, "2007-06-10", dict(wages=6_200, interest=700, federal_withholding=180), 154, 180, "$6,650 instead of $16,100"),
    # 2021: 20 years old, wages 9,000, interest 1,000, 300 withheld. The EIC without a child starts at 19 that year: 9,025 x
    # 15.3% = 1,381, so 1,681 back. A dependent has none: 10,000 less 9,350 is 650, tax 66, 234 back.
    (2021, "2001-03-15", dict(wages=9_000, interest=1_000, federal_withholding=300), 234, 1_681,
     "$9,350 instead of $12,550 and you cannot take the earned income credit"),
])
def test_a_young_filer_without_the_answer_gets_both_figures(year, born, income, low, point, words):
    est = _estimate(_filer("single", born=born), year, **income)
    assert _figures(est) == (low, point, point)
    assert _says(est, "claim you as a dependent", "identity.claimed_as_dependent", words, f"a refund of about ${low:,}")


@pytest.mark.parametrize("profile", [
    _filer("single", born="2001-12-31"),                                            # 24 at the end of 2025
    _filer("single", born="2005-03-15", me={"claimed_as_dependent": False}),        # nobody can
    _filer("head_of_household", _child("2024-05-05"), born="2005-03-15"),           # a child of one's own
])
def test_nobody_else_is_asked_whether_they_can_be_claimed(profile):
    est = _estimate(profile, 2025, wages=6_000, interest=1_100, federal_withholding=180)
    assert est.low == est.point == est.high and not _says(est, "claimed_as_dependent")


def test_only_somebody_who_is_claimed_loses_the_education_credit_and_the_student_loan_interest():
    """Hand case rw10: 20 years old, wages 21,400, 900 withheld, 600 of student loan interest, 9,000 of tuition. The deduction
    is 15,750 either way (21,400 + 450 is more). Claimed by her parents: taxable 5,650, tax 568, 332 back. Not claimed: AGI
    20,800, taxable 5,050, tax 508, paid by the credit, so all 900 come back before any refundable part."""
    est = _estimate(_filer("single", born="2005-03-15", me=CLAIMABLE), 2025, wages=21_400, federal_withholding=900,
                    student_loan_interest_paid=600, aotc_qualified_expenses=[4_000])
    assert est.low == 332 and est.point >= 900 and _amount(est, "income_tax") == 508
    assert _says(est, "somebody does claim you", "the student loan interest deduction or the education credit",
                 "a refund of about $332")


def test_a_claimed_student_of_2026_has_no_education_credit_either():
    """2026, with the Social Security numbers that IRC 25A(g)(1) asks for since that year. 20 years old, wages 21,400, 900
    withheld, 4,000 of tuition. 21,400 - 16,100 = 5,300, tax 533 (row 5,300-5,350). Claimed: 367 back."""
    est = _estimate(_filer("single", born="2006-03-15", me=CLAIMABLE), 2026, wages=21_400, federal_withholding=900,
                    aotc_qualified_expenses=[4_000], aotc_students_ssn_ok=[True])
    assert est.low == 367 and est.point >= 900 and _says(est, "you cannot take the education credit", "about $367")


@pytest.mark.parametrize("me, point, first", [
    # 20 years old, interest 10,000, no pay. As a dependent: 10,000 - 1,350 = 8,650, tax 868 (row 8,650-8,700). Form 8615
    # (2025) with parents at 37%: line 5 is 10,000 - 2,700 = 7,300, taxed 2,701; the other 1,350 at the own rate 136; 2,837.
    (CLAIMABLE, -868, "The point uses your own rate"),
    # Without the answer the point has the whole deduction and no tax; the low end has both, a dependent and the parents' rate.
    ({}, 0, "owing about $868"),
])
def test_investment_income_of_a_young_filer_can_follow_the_parents_rate(me, point, first):
    est = _estimate(_filer("single", born="2005-03-15", me=me), 2025, interest=10_000)
    assert _figures(est) == (-2_837, point, point)
    assert _says(est, first) and _says(est, "Form 8615", "$2,700", "full-time student", "owing about $2,837")


def test_the_parents_rate_goes_for_everybody_under_18_and_for_nobody_from_24_on():
    """17 years old, not a dependent, wages 20,000, qualified dividends 6,000, 900 withheld. Taxable 10,250, of which 4,250
    is ordinary: 428; the dividends at 0%. 472 back. With parents in the highest bracket 3,300 of the dividends are taxed at
    20%, 660: owing 188. Born on January 1, 2002, a person counts as 24 at the end of 2025 (Instructions for Form 8615)."""
    income = dict(wages=20_000, dividends=6_000, qualified_dividends=6_000, federal_withholding=900)
    young = _estimate(_filer("single", born="2008-03-15", me={"claimed_as_dependent": False}), 2025, **income)
    assert _figures(young) == (-188, 472, 472) and _says(young, "Form 8615", "everybody under 18")
    grown = _estimate(_filer("single", born="2002-01-01", me={"claimed_as_dependent": False}), 2025, **income)
    assert _figures(grown) == (472, 472, 472) and not _says(grown, "Form 8615")


def test_somebody_who_can_be_claimed_has_no_credit_for_dependents_of_their_own():
    """A mother of 17 who lives with her parents, a child of 10 months, wages 8,000, 100 withheld (i1040gi 2025 pp. 19 and
    41). Her deduction is 8,450; no tax; 100 back. If her parents had no return to file, the child would count: EIC with one
    child 2,729 (row 8,000-8,050) and the refundable child tax credit, (8,000 - 2,500) x 15% = 825. 3,654."""
    est = _estimate(_filer("head_of_household", _child("2025-02-01"), born="2008-03-01", me=CLAIMABLE), 2025,
                    wages=8_000, federal_withholding=100)
    assert _figures(est) == (100, 100, 3_654)
    assert _says(est, "no earned income credit and no credit for your own dependents", "does not have to file a 2025 return",
                 "a refund of about $3,654")


def test_a_taxable_scholarship_raises_the_deduction_of_a_dependent():
    """20 years old, wages 5,000, other income 6,000, 300 withheld. As income beyond pay: 5,450 off, taxable 5,550, tax 558,
    258 owed. As a taxable scholarship it is earned (the worksheet's footnote): 11,450 off, no tax, 300 back."""
    est = _estimate(_filer("single", born="2005-03-15", me=CLAIMABLE), 2025, wages=5_000, other_income=6_000,
                    federal_withholding=300)
    assert (est.point, est.high) == (-258, 300) and _says(est, "$6,000 is a taxable scholarship", "a refund of about $300")


def test_nobody_can_claim_a_person_who_files_a_joint_return():
    """i1040gi (2025) line 12a: a person on a joint return can be claimed only "if you file the joint return only to claim a
    refund of withheld income tax". Wages 9,000, interest 3,000, 400 withheld: 31,500 off, 400 back. On such a return 9,450
    off, taxable 2,550, tax 256 (row 2,550-2,575), 144 back."""
    est = _estimate(_filer("married_filing_jointly", born="2003-03-15", spouse=_spouse("2003-05-01"), me=CLAIMABLE), 2025,
                    wages=9_000, interest=3_000, federal_withholding=400)
    assert _figures(est) == (144, 400, 400) and _amount(est, "deduction") == -31_500
    assert _says(est, "Nobody can once you file a joint return", "a refund of about $144")


def test_a_person_somebody_can_claim_gets_no_premium_tax_credit():
    """Instructions for Form 8962 (2025), Who Can Take the PTC. 20 years old, wages 20,000, 600 withheld, advance payments
    3,000: tax 428 and 375 paid back (Table 5, single, below 200% of the poverty line): 203 owed. Claimed by a parent, whose
    Form 8962 settles the plan: 172 back."""
    est = _estimate(_filer("single", born="2005-03-15", me=CLAIMABLE), 2025, wages=20_000, federal_withholding=600,
                    aca_premiums=5_000, aca_slcsp=5_200, aca_aptc=3_000)
    assert _figures(est) == (-203, -203, 172) and _amount(est, "net_ptc") == 0
    assert _says(est, "Marketplace", "no premium tax credit") and _says(est, "settled on that person's return")


# ── C2: the child lived with the filer ───────────────────────────────────────
ELSEWHERE = dict(lived_with_you=False)


@pytest.mark.parametrize("year, child, income, low, point, eic", [
    # Single, wages 30,000, 1,000 withheld, a child of 10 (i1040gi 2025 p. 41, Step 3: "Who lived with you in the United States
    # for more than half of 2025"). Taxable 14,250, tax 1,475 (row 14,250-14,300); child tax credit 1,475, and 725 of it
    # refunded: 1,725. EIC with one child: 4,328 - 15.98% x (30,025 - 23,350) = 3,261, together 4,986.
    (2025, dict(lived_with_you=True), dict(wages=30_000, federal_withholding=1_000), 4_986, 4_986, 3_261),
    # The child lived with the other parent, who signed Form 8332: 1,725. Without the form: 1,000 - 1,475 = -475.
    (2025, ELSEWHERE, dict(wages=30_000, federal_withholding=1_000), -475, 1_725, 0),
    # 2022: taxable 17,050, tax 1,844; credit 2,000, 156 of it refunded: 1,156. Without the form: 1,000 - 1,844 = -844.
    (2022, ELSEWHERE, dict(wages=30_000, federal_withholding=1_000), -844, 1_156, 0),
    # Wages 10,000: no tax; 15% x 7,500 = 1,125 of the child tax credit. The filer is 35 and has no qualifying child: the EIC
    # without a child, 649 (p. 42, Step 4). 1,774; without the form 649.
    (2025, ELSEWHERE, dict(wages=10_000), 649, 1_774, 649),
])
def test_only_a_child_who_lived_with_the_filer_counts_for_the_earned_income_credit(year, child, income, low, point, eic):
    est = _estimate(_filer("single", _child("2015-06-15", **child)), year, **income)
    assert _figures(est) == (low, point, point) and _amount(est, "eitc") == -eic
    assert _says(est, f"did not live with you for more than half of {year}", "no earned income credit", "Form 8332") == (
        child is ELSEWHERE)
    assert not _says(est, "That is not recorded (household.dependents, lived_with_you)")


def test_the_condition_is_said_with_the_earned_income_credit_and_only_there():
    child = _child("2015-06-15")
    est = _estimate(_filer("single", child), 2025, wages=30_000, federal_withholding=1_000)
    assert _figures(est) == (4_986, 4_986, 4_986)
    assert _says(est, "The earned income credit ($3,261 here) counts a child only if the child lived with you in the United "
                      "States for more than half of 2025")
    assert not _says(_estimate(_filer("single", child), 2025, wages=95_000), "lived with you in the United States")


def test_the_credit_for_a_child_elsewhere_needs_the_other_parents_form():
    """Wages 95,000, no EIC to lose. Taxable 79,250, tax 12,355 (79,275 x 22% - 5,085.50); 15,000 withheld: 4,845 back with
    the credit of 2,200, 2,645 without."""
    est = _estimate(_filer("single", _child("2015-06-15", **ELSEWHERE)), 2025, wages=95_000, federal_withholding=15_000)
    assert _figures(est) == (2_645, 4_845, 4_845)
    assert _says(est, "only if that parent signs Form 8332 for 2025", "a refund of about $2,645")
    assert not _says(est, "brings you no earned income credit")


def test_a_child_who_lived_elsewhere_opens_no_head_of_household():
    """i1040gi (2025) p. 14, Test 2: a home "in which you lived and in which one of the following also lived for more than half
    of the year". A parent of the filer may live elsewhere (Test 1)."""
    income = dict(wages=30_000, federal_withholding=1_000)
    for dependent, names in ((_child("2015-06-15"), True), (_child("2015-06-15", **ELSEWHERE), False),
                             (_child("1955-06-15", **ELSEWHERE).model_copy(update={"relationship": "parent"}), True)):
        est = _estimate(_filer(None, dependent), 2025, **income)
        assert _says(est, "head_of_household") == names, dependent


# ── C3: students and disabled children in the earned income credit ───────────
STUDENT = dict(lived_with_you=True, full_time_student=True)
DISABLED = dict(lived_with_you=True, permanently_disabled=True)
OLDER_CHILDREN = "this estimate counts children under 19 only"


@pytest.mark.parametrize("year, born, child, income, point, eic", [
    # A student of 20 (i1040gi 2025 p. 41, Step 3; Pub. 596 (2025) p. 11). Head of household, wages 25,000, 500 withheld:
    # taxable 1,375, tax 139, paid by the credit for other dependents; EIC with one child 4,328 - 15.98% x (25,025 - 23,350)
    # = 4,060. 4,560.
    (2025, "1980-06-01", _child("2005-03-01", **STUDENT), 25_000, 4_560, 4_060),
    # 2026, wages 30,000, 1,000 withheld: taxable 5,850, tax 588 less 500; EIC 4,427 - 15.98% x (30,025 - 23,890) = 3,447.
    (2026, "1980-06-01", _child("2006-02-02", **STUDENT), 30_000, 4_359, 3_447),
    # 2019: taxable 6,650, tax 668 less 500; EIC 3,526 - 15.98% x (25,025 - 19,030) = 2,568. 500 - 168 + 2,568 = 2,900.
    (2019, "1980-06-01", _child("1999-03-01", **STUDENT), 25_000, 2_900, 2_568),
    # Permanently and totally disabled: any age, here 40.
    (2025, "1965-06-01", _child("1985-03-01", **DISABLED), 25_000, 4_560, 4_060),
    # 24 at the end of the year is too old for a student.
    (2025, "1980-06-01", _child("2001-03-01", **STUDENT, **SUPPORTED, permanently_disabled=False), 25_000, 500, 0),
    # Neither a student nor disabled.
    (2025, "1980-06-01", _child("2005-03-01", lived_with_you=True, full_time_student=False, permanently_disabled=False, **SUPPORTED),
     25_000, 500, 0),
])
def test_a_student_under_24_and_a_disabled_child_count_for_the_earned_income_credit(year, born, child, income, point, eic):
    est = _estimate(_filer("head_of_household", child, born=born), year, wages=income,
                    federal_withholding=1_000 if year == 2026 else 500)
    assert _figures(est) == (point,) * 3 and _amount(est, "eitc") == -eic
    assert not _says(est, OLDER_CHILDREN)


def test_the_range_holds_the_credit_for_a_child_of_19_to_23_of_whom_nothing_is_recorded():
    """The first household above without the answers: 500, and 4,560 if the child was a student. Two of them: EIC with two
    children 7,152 - 21.06% x 1,675 = 6,799, together 7,299. Beside a child of 10, who brings 1,700 of refunded child tax
    credit and the EIC of 4,060: 6,260, and 8,999 with two in the EIC."""
    home = dict(lived_with_you=True, **SUPPORTED)
    income = dict(wages=25_000, federal_withholding=500)
    for children, point, high in (([_child("2005-03-01", **home)], 500, 4_560),
                                  ([_child("2004-03-01", **home), _child("2005-03-01", **home)], 500, 7_299),
                                  ([_child("2015-03-01", **home), _child("2005-03-01", **home)], 6_260, 8_999)):
        est = _estimate(_filer("head_of_household", *children, born="1980-06-01"), 2025, **income)
        assert _figures(est) == (point, point, high)
        assert _says(est, OLDER_CHILDREN, "of 19 to 23", "full_time_student or permanently_disabled",
                     f"a refund of about ${high:,}")
    # From 24 on only a disabled child counts, and most dependents of that age are parents: words, no figure.
    est = _estimate(_filer("head_of_household", _child("1985-03-01", **home), born="1960-06-01"), 2025, **income)
    assert _figures(est) == (500, 500, 500) and _says(est, OLDER_CHILDREN, "the credit is larger than here")


def test_the_child_has_to_be_younger_than_a_filer():
    """Pub. 596 (2025), p. 12, Examples 2 and 3: a sibling of 23, a student. Both spouses 21: no qualifying child. One spouse
    25: a qualifying child, though the filer is 21. Wages 25,000 on a joint return: no tax, EIC with one child 4,328."""
    sibling, income = _child("2002-03-01", **STUDENT), dict(wages=25_000, federal_withholding=500)
    for spouse, refund in (("2004-02-05", 500), ("2000-01-05", 4_828)):
        est = _estimate(_filer("married_filing_jointly", sibling, born="2004-01-05", spouse=_spouse(spouse)), 2025, **income)
        assert est.point == est.high == refund


# ── C4: the earned income credit of separated spouses ────────────────────────
NOTHING = IncomeSnapshot()   # a spouse without income, who itemizes nothing
APART = dict(spouses_lived_apart_all_year=True)
NOT_COUNTED = "The earned income credit is not counted on the married-filing-separately return here"


@pytest.mark.parametrize("year, wages, withheld, point, eic", [
    # Separate return, apart all year, a child of 10 at home (i1040gi 2025 p. 44, "Special rule for separated spouses").
    # Taxable 9,250, tax 928; child tax credit 928, and 1,272 of it refunded; EIC with one child 4,060. 500 + 1,272 + 4,060.
    (2025, 25_000, 500, 5_832, 4_060),
    # 2026: taxable 8,900, tax 893, refunded child tax credit 1,307, EIC 4,427 - 15.98% x (25,025 - 23,890) = 4,246.
    (2026, 25_000, 1_000, 6_553, 4_246),
    # 2021, the first year of the rule: taxable 12,450, tax 1,298, child tax credit 3,000, all of it refundable, EIC 3,618 -
    # 15.98% x (25,025 - 19,520) = 2,738. 500 - 1,298 + 3,000 + 2,738.
    (2021, 25_000, 500, 4_940, 2_738),
    # 2020: a joint return only. Taxable 12,600, tax 1,318; credit 2,000, 682 of it refunded. 1,182.
    (2020, 25_000, 500, 1_182, 0),
])
def test_separated_spouses_have_the_earned_income_credit_from_2021_on(year, wages, withheld, point, eic):
    est = _estimate(_filer("married_filing_separately", _child("2015-06-15", lived_with_you=True), spouse=_spouse(), **APART),
                    year, wages=wages, federal_withholding=withheld, spouse=NOTHING)
    assert _figures(est) == (point,) * 3 and _amount(est, "eitc") == -eic
    assert not _says(est, NOT_COUNTED)


@pytest.mark.parametrize("home, household", [
    ({}, {}), (dict(lived_with_you=True), {}), ({}, APART),
    (dict(lived_with_you=True), dict(spouses_lived_apart_all_year=False)),   # the last six months are enough
])
def test_a_separate_return_names_the_credit_it_would_have_after_a_separation(home, household):
    """The first household above, and one of the two answers missing: 500 + 1,272 = 1,772. The words name the 5,832."""
    est = _estimate(_filer("married_filing_separately", _child("2015-06-15", **home), spouse=_spouse(), **household), 2025,
                    wages=25_000, federal_withholding=500, spouse=NOTHING)
    assert _figures(est) == (1_772,) * 3 and _amount(est, "eitc") == 0
    assert _says(est, NOT_COUNTED, "the estimate comes to a refund of about $5,832")


def test_nobody_else_hears_of_separated_spouses():
    income = dict(wages=25_000, federal_withholding=500)
    for children in ([], [_child("2015-06-15", lived_with_you=False)]):
        est = _estimate(_filer("married_filing_separately", *children, spouse=_spouse(), **APART), 2025, **income)
        assert est.high == est.point and _amount(est, "eitc") == 0 and not _says(est, NOT_COUNTED)
    # No credit at this income either way.
    est = _estimate(_filer("married_filing_separately", _child("2015-06-15"), spouse=_spouse()), 2025, wages=95_000)
    assert est.high == est.point and not _says(est, NOT_COUNTED)


def test_a_head_of_household_with_a_nonresident_spouse_has_the_credit_as_a_separated_spouse():
    """Pub. 519 (2025), ch. 5: unmarried for the status, still married for the EIC, but for the separated-spouse rule. Head of
    household, wages 25,000: taxable 1,375, tax 139; child tax credit 139 + 1,700; EIC 4,060. 500 + 1,700 + 4,060 = 6,260,
    without the EIC 2,200."""
    child, income = _child("2015-06-15", lived_with_you=True), dict(wages=25_000, federal_withholding=500)
    est = _estimate(_filer("head_of_household", child, spouse=_nonresident_spouse(), **APART), 2025, **income)
    assert _figures(est) == (6_260,) * 3
    est = _estimate(_filer("head_of_household", child, spouse=_nonresident_spouse()), 2025, **income)
    assert est.point == 2_200 and _says(est, "not counted on the head-of-household return here", "about $6,260")
    both = _estimate(_filer(None, child, spouse=_nonresident_spouse()), 2025, **income)
    assert _says(both, "on the married-filing-separately and head-of-household returns here", "$5,832 (married-filing-separately)",
                 "$6,260 (head-of-household)")


# ── C5: blindness ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("year, status, me, spouse, income, deduction, refund", [
    # Hand case rw05b: single, 45, blind, wages 60,000, 5,000 withheld. Standard Deduction Chart (i1040gi 2025 p. 35), one
    # box: 17,750. Taxable 42,250, tax 4,835 (row 42,250-42,300). 165 back.
    (2025, "single", {"blind": True}, None, dict(wages=60_000, federal_withholding=5_000), 17_750, 165),
    # Not blind: 15,750, taxable 44,250, tax 5,075. 75 owed.
    (2025, "single", {"blind": False}, None, dict(wages=60_000, federal_withholding=5_000), 15_750, -75),
    # A joint return, the spouse is blind: 31,500 + 1,600. Taxable 26,900, tax 2,385 + 12% x 3,075 = 2,754. 2,246 back.
    (2025, "married_filing_jointly", {}, {"blind": True}, dict(wages=60_000, federal_withholding=5_000), 33_100, 2_246),
    # On a separate return the spouse's blindness counts only "if your spouse had no income, isn't filing a return, and
    # can't be claimed as a dependent" (p. 33, line 12d), and nobody said what the spouse has. The point: 15,750. The high
    # end, one box of 1,600: taxable 42,650, tax 4,883. 117 back. The low end, the spouse itemizes: 60,000, tax 8,120.
    (2025, "married_filing_separately", {}, {"blind": True}, dict(wages=60_000, federal_withholding=5_000), 15_750, -75),
    # 2019 (Rev. Proc. 2018-57, 3.16): 12,200 + 1,650. Taxable 16,150, tax 970 + 12% x 6,475 = 1,747. 253 back.
    (2019, "single", {"blind": True}, None, dict(wages=30_000, federal_withholding=2_000), 13_850, 253),
    # Pub. 501 (2025), Table 8, Example 3: 18, single, blind, the parents can claim her, interest 1,300, wages 2,900. 3,350 is
    # the deduction of a dependent, and the 2,000 for blindness come on top.
    (2025, "single", {"blind": True, **CLAIMABLE}, None, dict(wages=2_900, interest=1_300, federal_withholding=100), 5_350, 100),
])
def test_blindness_raises_the_standard_deduction(year, status, me, spouse, income, deduction, refund):
    born = "2007-03-01" if "claimed_as_dependent" in me else "1980-07-07"
    est = _estimate(_filer(status, born=born, me=me, spouse=None if spouse is None else _spouse(**spouse)), year, **income)
    spouse_open = status == "married_filing_separately"
    low, high = (-3_120, 117) if spouse_open else (refund, refund)
    assert _amount(est, "deduction") == -deduction and _figures(est) == (low, refund, high)
    assert _says(est, "no additional amount for blindness") == (deduction == 15_750)
    assert _says(est, "your spouse's age or blindness raises your standard deduction only if") == spouse_open


# ── C6: the cash tips on a W-2 ───────────────────────────────────────────────
TIPS = "of cash tips"


def _w2(box1: int, box2: int, *, tp: int = 0, box7: int = 0, codes=()) -> dict:
    return dict(box1=box1, box2=box2, box3=box1 - box7, box5=box1, box7=box7, box14b=list(codes),
                box12=[dict(code="TP", amount=tp)] * bool(tp))


@pytest.mark.parametrize("year, w2, amount, point, high", [
    # V1 of the sweep, 2026: taxable 40,000 - 16,100 = 23,900, tax 1,240 + 12% x 11,525 = 2,623: 377 back. All tips qualify:
    # 15,900, tax 1,240 + 12% x 3,525 = 1,663: 1,337 back.
    (2026, _w2(40_000, 3_000, tp=8_000, codes=["102"]), "$8,000", 377, 1_337),
    # 2025, before code TP. Example 1 of the instructions (p. 103): a server uses the $18,000 of box 7. Taxable 32,250, tax
    # 3,635: 365 back. With the deduction 14,250, tax 1,475: 2,525 back.
    (2025, _w2(48_000, 4_000, box7=18_000), "$18,000", 365, 2_525),
])
def test_tips_on_a_w2_are_named_and_not_deducted_unasked(year, w2, amount, point, high):
    est = _estimate(_filer("single"), year, w2s=[w2])
    assert _figures(est) == (point, point, high) and _amount(est, "schedule_1a_deductions") == 0
    assert _says(est, amount, TIPS, "IRS.gov/TippedOccupations", f"a refund of about ${high:,}")
    # Answered: all of them, or none.
    for given, figure in ((int(amount[1:].replace(",", "")), high), (0, point)):
        est = _estimate(_filer("single"), year, w2s=[w2], qualified_tips=given)
        assert _figures(est) == (figure,) * 3 and not _says(est, TIPS)


@pytest.mark.parametrize("year, tax_id, w2", [
    (2024, "123-45-6789", _w2(48_000, 4_000, box7=18_000)),  # no such deduction before 2025
    (2026, "999-88-1234", _w2(40_000, 3_000, tp=8_000)),  # an ITIN: IRC 224(e)
    (2026, "123-45-6789", _w2(40_000, 3_000, tp=8_000, codes=["000"])),  # box 14b: an occupation that is not on the list
    (2026, "123-45-6789", _w2(12_000, 300, tp=3_000)),  # no tax to save
])
def test_nothing_is_said_of_tips_that_cannot_change_the_figure(year, tax_id, w2):
    est = _estimate(_filer("single", me={"tax_id": tax_id}), year, w2s=[w2])
    assert est.low == est.high and not _says(est, TIPS)


def test_the_tips_of_married_people_need_a_joint_return():
    """2026, wages 40,000 and the spouse's 30,000 with 8,000 of tips, 5,000 withheld. Joint: taxable 37,800, tax 2,480 + 12% x
    13,025 = 4,043: 957 back; with the tips 29,800, tax 2,480 + 12% x 5,025 = 3,083: 1,917. IRC 224(f): none separately."""
    own, theirs = _w2(40_000, 3_000), _w2(30_000, 2_000, tp=8_000)
    for income in (dict(w2s=[own, theirs]), dict(w2s=[own], spouse=IncomeSnapshot(w2s=[theirs]))):
        est = _estimate(_filer("married_filing_jointly", spouse=_spouse()), 2026, **income)
        assert _figures(est) == (957, 957, 1_917) and _says(est, "$8,000", TIPS, "a refund of about $1,917")
    est = _estimate(_filer("married_filing_separately", spouse=_spouse()), 2026, w2s=[_w2(40_000, 3_000, tp=8_000)],
                    spouse=NOTHING)
    assert _figures(est) == (377,) * 3 and _says(est, TIPS, "a married couple has to file a joint return")
    assert not _says(est, TIPS, "the estimate comes to")


def test_a_head_of_household_with_a_nonresident_spouse_has_no_schedule_1a_deduction():
    """IRC 224(f) asks for a joint return of whoever is married "within the meaning of section 7703"; IRC 2(b)(2)(B) makes this
    filer unmarried for the status only. 2025: taxable 60,000 - 23,625 = 36,375, tax 1,700 + 12% x 19,375 = 4,025, less 500
    for the grown dependent: 3,525."""
    est = _estimate(_filer("head_of_household", _child("1999-06-15"), spouse=_nonresident_spouse()), 2025, wages=60_000,
                    federal_withholding=5_000, qualified_tips=8_000)
    assert _amount(est, "schedule_1a_deductions") == 0 and est.point == 5_000 - 3_525
    assert _says(est, "no deduction for tips, overtime or an age of 65", "IRC 224(f)")


def test_a_scenario_keeps_the_question_about_tips_open():
    income = IncomeSnapshot(w2s=[_w2(40_000, 3_000, tp=8_000)])
    assert _apply_overrides(income, {"interest": 100}).unjudged_tips(2026) == 8_000
    assert _apply_overrides(income, {"qualified_tips": 0}).unjudged_tips(2026) == 0


# ── C7: what the answer says of the premium tax credit ───────────────────────
INSURED = dict(aca_premiums=6_000, aca_slcsp=6_000, aca_aptc=6_000)
IN_FULL, TABLE_5 = "from tax year 2026 on no limit protects you", "up to the Table 5 cap"


@pytest.mark.parametrize("year, status, wages, repaid, point, said, not_said", [
    # Single, wages 40,000, 4,000 withheld. 2025: 265% of 15,060, 4.6% x 40,000 = 1,840 of one's own, credit 4,160, excess
    # 1,840, of which Table 5 takes 975 (200 to 300%). Tax on 24,250: 2,675. 4,000 - 2,675 - 975.
    (2025, "single", 40_000, 975, 350, [], [IN_FULL]),
    # 2026: 255% of 15,650, 8.59% (8.44 + 5/50 x 1.52) x 40,000 = 3,436, credit 2,564, and all 3,436 above it go back
    # (P.L. 119-21, sec. 71305; Form 8962 (2026), line 27). Tax on 23,900: 2,623. 4,000 - 2,623 - 3,436.
    (2026, "single", 40_000, 3_436, -2_059, [IN_FULL], ["above 400%"]),
    # 2026, above 4 x 15,650 = 62,600: no credit. Tax on 53,900: 6,576.
    (2026, "single", 70_000, 6_000, -8_576, [IN_FULL, "above 400%"], []),
    # A separate return has no credit. 2025: 1,950 (Table 5, 265%). 2026 (H3 of the sweep, with 6,000): everything.
    (2025, "married_filing_separately", 40_000, 1_950, -625, [TABLE_5], [IN_FULL]),
    (2026, "married_filing_separately", 40_000, 6_000, -4_623, [IN_FULL], [TABLE_5]),
])
def test_advance_payments_are_repaid_as_the_year_has_it(year, status, wages, repaid, point, said, not_said):
    spouse, theirs = (_spouse(), dict(spouse=NOTHING)) if status != "single" else (None, {})
    est = _estimate(_living_in(_filer(status, spouse=spouse), year, "CA"), year, wages=wages, federal_withholding=4_000, **INSURED,
                    **theirs)
    assert _amount(est, "aptc_repayment") == repaid and _figures(est) == (point,) * 3
    assert all(_says(est, words) for words in said) and not any(_says(est, words) for words in not_said)


def test_an_income_below_the_poverty_line_names_the_exceptions_of_its_year():
    # Instructions for Form 8962: until 2025 an exception for lawfully present aliens, ended by P.L. 119-21, sec. 71302(b).
    for year in (2025, 2026):
        est = _estimate(_filer("single"), year, wages=12_000, **INSURED)
        assert _says(est, "below 100%", "at least 100%") and _says(est, "immigration status") == (year == 2025)
        est = _estimate(_filer("single"), year, wages=12_000, **INSURED | {"aca_aptc": 0})
        assert _says(est, "below 100%", "is $0") and _says(est, "immigration status") == (year == 2025)


def test_a_year_without_the_figures_of_form_8962_says_so_of_itself_only():
    est = _estimate(_filer("single"), 2022, wages=25_000, **INSURED)
    assert _says(est, "NOT computed for 2022", "the 2022 knowledge pack has no Form 8962 figures")


# ── C8: a year whose documents are not all final ─────────────────────────────
def test_a_projection_says_which_documents_of_its_year_are_drafts():
    """The final Pub. 1040 (2026) with the Tax Table was posted on December 2, 2026, Form 1040 on December 1; the instructions
    for Form 1040 are a draft. The words come from the pack's own record."""
    est = _estimate(_filer("single"), 2026, wages=40_000)
    first, meaning = est.assumptions[0], est.provisional["meaning"]
    assert first.startswith("PROJECTION, not an estimate of a filed return: this tool does not prepare the 2026 return yet. ")
    for text in (first, meaning):
        assert "instructions exist only as drafts" in text and "the Tax Table booklet (Pub 1040) are final." in text
        assert "not published" not in text and "Table published" not in text
    assert not _says(_estimate(_filer("single"), 2025, wages=40_000), "does not prepare")


# ── C9: the forms that the figure needs ──────────────────────────────────────
def _forms(est):
    """The names of the forms on the list, without their reasons."""
    return [f.removeprefix("Likely: ").split(" — ")[0].removesuffix(" (Form 1040)") for f in est.roadmap.returns_and_forms]


@pytest.mark.parametrize("year, wages, forms", [
    # A parent with a child at home. The EIC and the refunded child tax credit: Schedule EIC, Schedule 8812 (i1040gi 2025, the
    # EIC worksheets and line 28), and from 2026 Schedule 3-A (draft i1040gi 2026, p. 122).
    (2025, 25_000, ["Schedule EIC", "Schedule 8812"]),
    (2026, 25_000, ["Schedule EIC", "Schedule 8812", "Schedule 3-A"]),
    (2020, 25_000, ["Schedule EIC", "Schedule 8812"]),
    # The credit against the tax alone: a worksheet in the instructions until 2020, Schedule 8812 since 2021.
    (2020, 90_000, []),
    (2022, 90_000, ["Schedule 8812"]),
    (2026, 90_000, ["Schedule 8812"]),
])
def test_the_list_names_the_forms_of_the_childrens_credits(year, wages, forms):
    est = _estimate(_filer("head_of_household", _child("2015-06-15", lived_with_you=True)), year, wages=wages)
    assert _forms(est) == ["Form 1040", *forms]


@pytest.mark.parametrize("year, income, forms", [
    # No child: the EIC is worked out in the instructions; Schedule 3-A from 2026.
    (2025, dict(wages=8_000), []),
    (2026, dict(wages=8_000), ["Schedule 3-A"]),
    (2025, dict(wages=40_000, aotc_qualified_expenses=[4_000]), ["Form 8863"]),
    (2026, dict(wages=40_000, aotc_qualified_expenses=[4_000], aotc_students_ssn_ok=[True]), ["Schedule 3-A", "Form 8863"]),
    (2025, dict(wages=60_000, dependent_care_expenses=3_000, dependent_care_persons=1), ["Form 2441"]),
    (2025, dict(wages=60_000, qualified_tips=5_000), ["Schedule 1-A"]),
    (2025, dict(wages=40_000, **INSURED), ["Form 8962"]),
    (2022, dict(wages=40_000, **INSURED), ["Form 8962"]),
    (2020, dict(wages=40_000, **INSURED), []),
    (2025, dict(wages=250_000), ["Form 8959"]),
    (2025, dict(wages=150_000, interest=80_000), ["Schedule B", "Form 8960"]),
    (2025, dict(wages=60_000, retirement_distributions=[dict(gross=5_000, taxable_amount=5_000, codes="1")]), ["Form 5329"]),
    (2025, dict(wages=60_000, roth_ira_excess=1_000), ["Form 5329"]),
    (2025, dict(wages=60_000), []),
])
def test_the_list_names_the_form_behind_each_credit_and_additional_tax(year, income, forms):
    assert _forms(_estimate(_filer("single"), year, **income)) == ["Form 1040", *forms]


def test_a_nonresident_return_names_them_too():
    """A first H-1B year from October on: 92 days, a nonresident. Form 8959 is attached to Form 1040-NR as well."""
    profile = _filer("single", me={"us_person": False}).model_copy(update={
        "immigration": Immigration(visa_timeline=[VisaPeriod(status="H-1B", start=date(2025, 10, 1), provenance=US)]),
        "residency_facts": ResidencyFacts(days_in_us={2023: _ans(0), 2024: _ans(0), 2025: _ans(92)})})
    assert _forms(_estimate(profile, 2025, wages=250_000)) == ["Form 1040-NR", "Form 8959"]


def test_advance_payments_of_2020_are_not_paid_back():
    # IRS, IR-2021-84: "taxpayers with excess APTC for 2020 are not required to file Form 8962 ... or report" it.
    est = _estimate(_filer("single"), 2020, wages=40_000, **INSURED)
    assert _says(est, "NOT computed for 2020", "it can only raise the refund")
    assert [(m.block, m.direction) for m in est.missing_blocks] == [("tax.ptc", "understates_refund")]


# ── C10: what would change it, only while that is true for this person ───────
def _changes(est, *words):
    return [c for c in est.what_would_change_it if all(w in c for w in words)]


@pytest.mark.parametrize("born, income, asked", [
    # The credit without a child: 9,000 of wages give 649 of it in 2025 whatever the age, so an open date is asked for.
    (None, dict(wages=9_000), True),
    # A recorded date settles it; so does an income above the limit of the credit (19,104 for a single filer in 2025).
    ("1990-06-01", dict(wages=9_000), False),
    (None, dict(wages=60_000), False),
])
def test_a_date_of_birth_is_asked_for_only_while_it_can_change_the_credit(born, income, asked):
    assert bool(_changes(_estimate(_filer("single", born=born), 2025, **income), "a date of birth for the earned income credit")) is asked


def test_the_low_end_leaves_the_credit_without_a_child_out_while_the_age_is_open():
    def figures(year, **who):
        est = _estimate(_filer("single", **who), year, wages=9_000, federal_withholding=100)
        assert _says(est, "The range also holds the result without it.") == (est.low < est.point)
        return _figures(est)
    # 2025: no tax on 9,000. 100 back, and with the credit of 649 for ages 25 to 64: 749.
    assert figures(2025, born=None) == (100, 749, 749)
    assert figures(2025) == (749, 749, 749)
    # 2021: 15.3% of 9,025 = 1,381 from age 19 on, for a student from 24 on (IRC 32(n)). Whether this person of 20, claimed by
    # nobody, studied is not recorded.
    assert figures(2021, born="2001-06-01", me={"claimed_as_dependent": False}) == (100, 1_481, 1_481)
    assert figures(2021, born="1990-06-01") == (1_481, 1_481, 1_481)


@pytest.mark.parametrize("status, me, income, asked", [
    ("single", {}, dict(wages=60_000), True),
    # IRC 25A(d): no education credit from a modified AGI of 90,000 on (180,000 on a joint return).
    ("single", {}, dict(wages=90_000), False),
    ("married_filing_jointly", {}, dict(wages=170_000), True),
    # IRC 25A(g)(6) and (g)(3): none on a separate return, none for a student who is claimed.
    ("married_filing_separately", {}, dict(wages=60_000), False),
    ("single", {}, dict(wages=60_000, aotc_qualified_expenses=[4_000]), False),
])
def test_tuition_is_asked_for_only_where_a_credit_is_possible(status, me, income, asked):
    spouse = _spouse() if status.startswith("married") else None
    assert bool(_changes(_estimate(_filer(status, spouse=spouse, me=me), 2025, **income), "1098-T")) is asked


def test_a_nonresident_is_not_asked_for_tuition():
    """IRC 25A(g)(7): no education credit for a nonresident alien without an election. A student on an F-1 visa since 2023."""
    profile = _filer("single", me={"us_person": False}).model_copy(update={
        "immigration": Immigration(visa_timeline=[VisaPeriod(status="F-1", start=date(2023, 8, 1), provenance=US)]),
        "residency_facts": ResidencyFacts(days_in_us={2023: _ans(150), 2024: _ans(340), 2025: _ans(340)})})
    est = _estimate(profile, 2025, wages=20_000)
    assert est.federal_return == "1040-NR" and not _changes(est, "1098-T")


def test_nothing_is_asked_for_when_everything_is_answered():
    profile = _filer("single").model_copy(update={"income_documents": [
        IncomeDocument(kind=kind, status="not_applicable", provenance=US) for kind in ("1095-A", "1098-T")]})
    assert _estimate(profile, 2025, wages=60_000, federal_withholding=6_000).what_would_change_it == []


def test_an_open_filing_status_is_a_range_only_with_two_candidates():
    # Unmarried and without dependents: single is the only status, and the range is one number already.
    alone = _estimate(_filer(None), 2025, wages=60_000)
    assert alone.low == alone.high and _says(alone, "single, not confirmed, the only one that fits")
    assert not _says(alone, "range") and _changes(alone, "your dependents, if you have any")
    # No marital status at all: the figure is that of an unmarried person, and the answer says so.
    profile = _filer(None)
    profile.household.marital_status = None
    unknown = _estimate(profile, 2025, wages=60_000)
    assert unknown.point == alone.point and _changes(unknown, "No marital status is recorded", "household.marital_status")
    assert not _says(unknown, "the only one that fits")
    # A child at home: single or head of household. 60,000 less 15,750 is 44,250, tax 5,075, less 2,200: 2,875 owed; less
    # 23,625 it is 36,375, tax 4,025 (1,700 + 12% of 19,375), less 2,200: 1,825 owed.
    parent = _estimate(_filer(None, _child("2015-01-01", lived_with_you=True)), 2025, wages=60_000)
    assert _figures(parent) == (-2_875, -2_875, -1_825)
    assert _changes(parent, "Confirming your filing status narrows the range to one number.")
    assert not _changes(parent, "your dependents, if you have any")


def test_estimated_payments_are_asked_for_with_self_employment_tax_and_not_twice():
    business = dict(self_employment_net=40_000)
    assert _changes(_estimate(_filer("single"), 2025, **business), "estimated payments")
    assert not _changes(_estimate(_filer("single"), 2025, estimated_payments=5_000, **business), "estimated payments")
    assert not _changes(_estimate(_filer("single"), 2025, wages=40_000), "estimated payments")


CITIZEN = {"is_us_citizen_national_or_resident": True}   # without a number and a home it would be an open question


@pytest.mark.parametrize("child, me, figures, said", [
    # 2025, head of household, wages 25,000, 500 withheld: taxable 1,375, tax 139 (row 1,375-1,400), taken by the 500 credit.
    # With an SSN the child of 10 brings 2,200, of it 1,700 refunded, and 4,060 of the earned income credit: 6,260 back.
    (_child("2015-06-15", ssn=None, **CITIZEN), {}, (500, 500, 6_260), ("ONLY because SSN status was not confirmed", "$6,260")),
    # At 17 there is no child tax credit, but the earned income credit: 500 + 4,060.
    (_child("2008-06-15", ssn=None, **CITIZEN), {}, (500, 500, 4_560), ("The earned income credit counts a child only", "$4,560")),
    # A filer with an ITIN gets neither (IRC 24(h)(7) from 2025, 32(m)): the child's number changes nothing, no line.
    (_child("2015-06-15", ssn=None, **CITIZEN), {"tax_id": "900-70-0000"}, (500, 500, 500), None),
])
def test_a_childs_missing_ssn_is_priced_and_said_only_where_it_matters(child, me, figures, said):
    est = _estimate(_filer("head_of_household", child, born="1990-06-01", me=me), 2025, wages=25_000, federal_withholding=500)
    assert _figures(est) == figures
    lines = _changes(est, "has_ssn")
    assert (len(lines) == 1 and all(word in lines[0] for word in said)) if said else not lines
    assert all(line in est.assumptions for line in lines)


def test_a_grown_dependent_without_a_recorded_ssn():
    # Wages 25,000, 500 withheld, as above: 500 back, and 4,560 with the earned income credit for one child.
    def ask(**known):
        est = _estimate(_filer("head_of_household", _child("2005-06-15", ssn=None, **CITIZEN, **SUPPORTED, **known)), 2025,
                        wages=25_000, federal_withholding=500)
        assert _figures(est) == (500, 500, 4_560)
        return [a for a in est.assumptions if "$4,560" in a]
    line, = ask()   # whether the child of 20 studied and has a number are both open: one sentence asks for both
    assert "full_time_student or permanently_disabled, and has_ssn" in line and "with a Social Security number" in line
    line, = ask(full_time_student=True)   # only the number is open
    assert "counts a child only with a work-eligible SSN" in line and "full_time_student" not in line


def test_separated_spouses_with_a_child_whose_studies_are_open():
    # As for the child of 10 above, but the child of 20 brings 500 against the tax of 928: 500 - 428 = 72 back. As a student
    # the child also gives the separated filer the earned income credit of 4,060: 4,132.
    def ask(**known):
        est = _estimate(_filer("married_filing_separately", _child("2005-06-15", lived_with_you=True, **SUPPORTED, **known), spouse=_spouse(),
                               spouses_lived_apart_all_year=True), 2025, wages=25_000, federal_withholding=500, spouse=NOTHING)
        assert not _says(est, "The exception for separated spouses")   # that they are is recorded
        return _figures(est), _says(est, "full_time_student or permanently_disabled", "$4,132")
    assert ask() == ((72, 72, 4_132), True)
    assert ask(full_time_student=True) == ((4_132, 4_132, 4_132), False)
    assert ask(full_time_student=False, permanently_disabled=False) == ((72, 72, 72), False)


def test_the_line_on_a_childs_ssn_names_only_the_credits_that_it_brings():
    # A brother can claim this filer of 35 (wages 5,000, less than 5,200: a qualifying relative). No credit for a dependent of
    # one's own then (IRC 152(b)(1)), so the child is not "counted for the $500 credit". The earned income credit with a child
    # is open to a filer who is nobody's qualifying child (IRC 32(c)(1)(B)): row 5,000-5,050, 34% of 5,025 = 1,709. Without the
    # number it is the credit without a child, 7.65% of 5,025 = 384 (Instructions for Form 1040 (2025), p. 41, Step 3 question
    # 6). With 100 withheld: 484, and 1,809 with the SSN. High, if the brother need not file: also 15% x 2,500 = 375, 2,184.
    est = _estimate(_filer("single", _child("2024-06-15", ssn=None, **CITIZEN), born="1990-06-01", me={"claimed_as_dependent": True}),
                    2025, wages=5_000, federal_withholding=100)
    assert _figures(est) == (484, 484, 2_184)
    line, = _changes(est, "has_ssn")
    assert "The earned income credit counts a child only" in line and "$1,809" in line and "Other Dependents" not in line

    # Married, separate returns, 2025: no earned income credit (IRC 32(d)(1)). Wages 60,000, 5,000 withheld: 44,250 taxable,
    # tax 5,075, less 500: 425 back; with the SSN less 2,200: 2,125.
    est = _estimate(_filer("married_filing_separately", _child("2015-06-15", ssn=None, **CITIZEN), spouse=_spouse()), 2025,
                    wages=60_000, federal_withholding=5_000, spouse=NOTHING)
    assert _figures(est) == (425, 425, 2_125)
    line, = _changes(est, "has_ssn")
    assert "up to $1,700 more" in line and "$2,125" in line and "earned income credit" not in line

    # The same couple lived apart all year and the child with this filer: the exception for separated spouses (IRC
    # 32(d)(2)(B)) brings the credit too. Wages 25,000, 500 withheld: 928 of tax, less 500: 72 back. With the SSN the tax is
    # gone, 1,272 of the child tax credit refunded, and 4,060 of the earned income credit: 5,832.
    est = _estimate(_filer("married_filing_separately", _child("2015-06-15", ssn=None, lived_with_you=True), spouse=_spouse(),
                           spouses_lived_apart_all_year=True), 2025, wages=25_000, federal_withholding=500, spouse=NOTHING)
    assert _figures(est) == (72, 72, 5_832)
    line, = _changes(est, "has_ssn")
    assert "The earned income credit counts a child only" in line and "$5,832" in line

    # 2021, under 6: 3,600 instead of 500 (IRC 24(i)). Head of household, wages 60,000, 5,000 withheld: 60,000 - 18,800 =
    # 41,200 taxable, tax 1,420 + 12% of (41,225 - 14,200) = 4,663. Back: 5,000 - 4,163 = 837, or 5,000 + 3,600 - 4,663.
    est = _estimate(_filer("head_of_household", _child("2018-06-15", ssn=None, **CITIZEN)), 2021, wages=60_000, federal_withholding=5_000)
    assert _figures(est) == (837, 837, 3_937)
    line, = _changes(est, "has_ssn")
    assert "Child Tax Credit of $3,600 instead (up to $3,100 more" in line and "$3,937" in line


# ── C11: every sentence is true for the person who reads it ──────────────────
def test_the_closing_sentences_do_not_say_that_every_item_changes_the_number():
    # The saver's credit ends at an AGI of 39,500 for a single filer (Form 8880, 2025), so it cannot move this result.
    est = _estimate(_filer("single"), 2025, wages=62_000)
    assert _says(est, "Not modeled in this estimate, even where they apply to you", "saver's credit")
    assert not _says(est, "each could change the number") and not _says(est, "see what could change it")


@pytest.mark.parametrize("year, wages, child, asked", [
    # IRC 21(b)(1)(A): care of a child under 13. The credit only lowers the tax: 24,000 is above the deduction of 23,625.
    (2025, 40_000, _child("2017-03-10"), True),
    (2025, 40_000, _child("2012-03-10"), True),      # 13 during the year: the months before count
    (2025, 40_000, _child("2011-03-10"), False),
    (2025, 40_000, _child("2017-03-10", lived_with_you=False), False),
    (2025, 20_000, _child("2017-03-10"), False),
    (2021, 15_000, _child("2017-03-10"), True),      # 2021 alone: refundable (IRC 21(g)(1))
])
def test_the_cost_of_care_is_asked_for_only_where_the_credit_is_possible(year, wages, child, asked):
    est = _estimate(_filer("head_of_household", child), year, wages=wages)
    assert bool(_changes(est, "dependent_care_expenses")) is asked


def test_a_pensioner_on_a_single_return_reads_nothing_about_separate_returns():
    pension = dict(social_security_benefits=24_000, interest=2_100, federal_withholding=1_500)
    single = _estimate(_filer("single", born="1954-02-02"), 2025, **pension)
    assert _says(single, "Taxable Social Security is computed") and not _says(single, "married-filing-separately")
    separate = _estimate(_filer("married_filing_separately", born="1954-02-02", spouse=_spouse("1956-02-02")), 2025, **pension)
    assert _says(separate, "Taxable Social Security is computed", "household.spouses_lived_apart_all_year")


@pytest.mark.parametrize("income, said", [
    (dict(qualified_tips=5_000), "list of tipped occupations"),
    (dict(qualified_overtime_premium=900), "which the FLSA requires"),
    (dict(car_loan_interest=700), "its VIN"),
])
def test_schedule_1a_names_only_what_nobody_checked(income, said):
    est = _estimate(_filer("single"), 2025, wages=60_000, **income)
    line = next(a for a in est.assumptions if a.startswith("Schedule 1-A deductions"))
    assert said in line and line.count(";") == 0
    # 71 years old: the recorded date of birth and the SSN settle the deduction for people of 65.
    senior = _estimate(_filer("single", born="1954-02-02"), 2025, wages=60_000)
    assert _says(senior, "Schedule 1-A deductions") and not _says(senior, "Not checked")


def test_the_direction_of_an_error_is_right_for_a_person_who_owes():
    # 54,000 of profit in 2026: the pack has no Form 8995 figures, and this person owes.
    est = _estimate(_filer("single"), 2026, self_employment_net=54_000)
    assert est.point < 0 and _says(est, "qualified business income", "or overstates what you owe")
