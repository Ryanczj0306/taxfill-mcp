"""The whole official family tests in estimate_refund (2026-12-25): who is a dependent, whose, and whom a home is kept up for.

Everybody is fictional. Every figure is worked by hand first, for 2025 where nothing else is said. The household used most earns
60,000 with 6,000 withheld. Single: 44,250 at 5,075, 925 back. Head of household: 36,375 at 4,025, 1,975 back. A child brings
2,200, another dependent 500. Pages are those of the Instructions for Form 1040 (2025)."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_checked_dec25 import NO_TREATY, _alien, _days, _stay
from test_estimate_facts_dec23 import SUPPORTED, US, _amount, _ans, _child, _estimate, _figures, _filer, _nonresident_spouse, _says, _spouse

from taxfill_core.estimate import IncomeSnapshot
from taxfill_core.schemas.profile import Dependent, ResidencyFacts, Spouse

AT_WORK = dict(wages=60_000, federal_withholding=6_000)
HOME = {"lived_with_you": True, "is_us_citizen_national_or_resident": True}
AWAY = HOME | {"lived_with_you": False}
HOH = "head_of_household"


def _kid(born="2015-05-05", **facts):
    return _child(born, **(HOME | facts))


def _person(what, born="1950-05-05", **facts):
    return Dependent(name="Lee", relationship=what, dob=date.fromisoformat(born), has_ssn=True, provenance=US, **(HOME | facts))


def _of(*people, status=None, **household):
    return _estimate(_filer(status, *people, **household), 2025, **AT_WORK)


# ── who is a dependent, and what the person brings ───────────────────────────
@pytest.mark.parametrize("person, figure, words", [
    (_kid(), 4_175, ()),
    # "a resident of Canada or Mexico" can be a dependent (p. 18), and brings neither credit (Schedule 8812). The home stays.
    (_kid(only_resident_of_canada_or_mexico=True), 1_975, ("only lives in Canada or Mexico",)),
    # Form 8332 (p. 20): the child tax credit is the other parent's, head of household stays.
    (_kid(released_to_other_parent=True), 1_975, ("The other parent claims your child by Form 8332",)),
    # Who listed the child first decides nothing (p. 21, "Qualifying child of more than one person").
    (_kid(can_be_claimed=False, who_comes_first="neither"), 4_175, ("Somebody else listed your child", "152(c)(4)")),
])
def test_what_a_child_at_home_brings_a_head_of_household(person, figure, words):
    est = _of(person, status=HOH)
    assert _figures(est) == (figure,) * 3 and (not words or _says(est, *words))


@pytest.mark.parametrize("person, single, head", [
    # The other parent, or a relative with a higher AGI in the same home, has the claim: nothing is left.
    (_kid(can_be_claimed=False, who_comes_first="other_parent_first"), 925, None),
    (_kid(can_be_claimed=False), 925, None),
    # A joint return of the person's own (p. 18, Step 2), and a child who pays most of their own support (p. 17, Step 1).
    (_kid("2006-05-05", joint_return=True, full_time_student=True), 925, None), (_kid("2008-05-05", supports_self=True), 925, None),
    # A qualifying relative (p. 19, Step 4): the income, the support, and the support that several share (Form 2120, p. 21).
    (_person("mother", income_under_limit=False), 925, None),
    (_person("mother", income_under_limit=True, paid_most_support=False), 925, None),
    (_person("mother", income_under_limit=True, paid_most_support=False, multiple_support=True), 1_425, None),
    (_person("mother", **SUPPORTED), 1_425, 2_475),
    # Of relatives who live elsewhere only a father or a mother opens head of household (p. 14, Test 1).
    (_person("mother", lived_with_you=False, **SUPPORTED), 1_425, 2_475),
    (_person("grandmother", lived_with_you=False, **SUPPORTED), 1_425, None),
    (_person("mother", lived_with_you=False, paid_home_cost=False, **SUPPORTED), 1_425, None),
    # A niece of 10 who lived elsewhere is no qualifying child: 500 and not 2,200.
    (_person("niece", "2015-05-05", lived_with_you=False, **SUPPORTED), 1_425, None),
    # A child whom the parents left with the filer is no foster child (p. 17), but a member of the household.
    (_person("foster child", "2015-05-05", placed_by_agency=False, lived_all_year=True, **SUPPORTED), 1_425, None),
    (_person("foster child", "2015-05-05", placed_by_agency=True), 3_125, 4_175),
    # A friend, all year in the home or not (p. 19).
    (_person("friend", lived_all_year=True, **SUPPORTED), 1_425, None), (_person("friend", lived_all_year=False), 925, None),
])
def test_the_whole_test_decides_who_counts(person, single, head):
    est = _of(person)
    assert _figures(est) == (single, single, head or single) and est.filing_status_used == "single"
    assert ("head_of_household" in {c.status for c in est.comparison.candidates}) == (head is not None) if est.comparison else not head
    if single == 925:
        assert _says(est, "Not counted as your dependent: one person, because")


def test_who_comes_first_without_form_8332_is_a_question_about_your_own_child():
    # For a brother or sister a no in can_be_claimed is the answer (p. 21), whatever else is recorded: 925 and not 3,125.
    taken = dict(can_be_claimed=False, who_comes_first="neither")
    assert _figures(_of(_person("sister", "2015-05-05", **taken), status="single")) == (925,) * 3
    pay = dict(wages=30_000, federal_withholding=1_000)
    sister = _filer("single", _person("sister", "2015-05-05", **taken))
    assert _figures(_estimate(sister, 2025, **pay)) == (1_000 - 1_475,) * 3   # and no earned income credit
    # Nor for a stepchild on the return of a stepparent alone, who comes after the child's parents.
    step = _person("stepchild", "2015-05-05", **taken)
    assert _figures(_estimate(_filer("single", step), 2025, **pay)) == (-475,) * 3
    # On a joint return a stepchild is the child of one of the two: 28,500 at 2,946, less 2,200.
    couple = _filer("married_filing_jointly", _person("stepchild", "2015-05-05", **taken), spouse=_spouse())
    assert _figures(_estimate(couple, 2025, **AT_WORK)) == (6_000 - 746,) * 3


@pytest.mark.parametrize("household", [
    # A joint return for the year of the death, and for the year before a death that came before filing (p. 13). Single stays 925.
    dict(marital_status="widowed", spouse_death_year=2025), dict(marital_status="widowed", spouse_death_year=2026),
    dict(marital_status="widowed", spouse_died_on=date(2026, 1, 20)),
])
def test_a_stepchild_on_the_joint_return_of_a_widowed_person(household):
    # The stepchild is the child of one of the two, and somebody else listed them without a right (p. 21): 28,500 at 2,946 less 2,200.
    step = _person("stepchild", "2015-05-05", can_be_claimed=False, who_comes_first="neither")
    for status in (None, "married_filing_jointly"):
        est = _estimate(_filer(status, step, spouse=_spouse(), **household), 2025, **AT_WORK)
        assert (est.point, est.filing_status_used) == (5_254, "married_filing_jointly")
        assert _says(est, "Somebody else listed your child") and not _says(est, "somebody else has the claim")
    # A confirmed joint return says it alone, without a word on the marriage.
    alone = _filer("married_filing_jointly", step, spouse=_spouse())
    alone = alone.model_copy(update={"household": alone.household.model_copy(update={"marital_status": None})})
    assert _figures(_estimate(alone, 2025, **AT_WORK)) == (5_254,) * 3
    # After an earlier death, or on a separate return, the stepparent alone comes after the child's parents (p. 21).
    est = _estimate(_filer(None, step, marital_status="widowed", spouse_death_year=2024), 2025, **AT_WORK)
    assert _figures(est) == (925,) * 3
    separate = _filer("married_filing_separately", step, spouse=_spouse(), **household)
    assert _estimate(separate, 2025, **AT_WORK).high == 925


@pytest.mark.parametrize("what", ["partner's child", "child of partner", "Child of my partner", "girlfriend's son", "friend's daughter",
                                  "godchild", "other", "not related"])
def test_the_child_of_a_partner_is_a_member_of_the_household_only(what):
    # "Son, daughter, stepchild, foster child, brother, sister, ... or a descendant of any of them" (p. 17, Step 1): no such child,
    # so "any other person ... who lived with you all year" (p. 19, Step 4): 500, no child tax credit, no head of household.
    child = _person(what, "2020-05-05", lived_all_year=True, **SUPPORTED)
    assert _figures(_of(child)) == (1_425,) * 3
    # 30,000 of pay, 1,000 withheld: 14,250 at 1,475 less 500, and no earned income credit.
    assert _figures(_estimate(_filer("single", child), 2025, wages=30_000, federal_withholding=1_000)) == (25,) * 3
    assert _figures(_of(child.model_copy(update={"lived_all_year": False}))) == (925,) * 3


@pytest.mark.parametrize("what, single", [
    ("son", 3_125), ("Daughter", 3_125), ("my son", 3_125), ("adopted child", 3_125), ("step-daughter", 3_125), ("wife's son", 3_125),
    ("child of my husband", 3_125), ("grandkid", 3_125), ("half sister", 3_125),
])
def test_the_words_for_a_child_of_the_line_settle_it(what, single):
    assert _figures(_of(_person(what, "2015-05-05"), status="single")) == (single,) * 3


@pytest.mark.parametrize("what", ["other_relative", "relative", "ward", "great-niece", None])
def test_a_word_that_leaves_it_open_is_no_child_by_itself(what):
    # With 500 instead of 2,200 the result is 1,425, and the sentence asks for a word that tells.
    est = _of(_person(what, "2015-05-05"), status="single")
    assert _figures(est) == (1_425, 3_125, 3_125) and _says(est, "household.dependents, relationship", "$1,425")
    assert _says(est, "does not settle it") == (what is not None)


def test_the_child_of_a_partner_who_has_to_file_is_not_yours():
    # IRC 152(d)(1)(D), p. 19: "Who wasn't a qualifying child (see Step 1) of any taxpayer". The answer says so while it is open.
    child = _person("partner's child", "2020-05-05", lived_all_year=True, **SUPPORTED)
    assert _says(_of(child), "the qualifying child of another taxpayer", "can_be_claimed")
    taken = _of(child.model_copy(update={"can_be_claimed": False}))
    assert _figures(taken) == (925,) * 3 and not _says(taken, "the qualifying child of another taxpayer")


def test_a_relative_whose_income_and_support_nobody_recorded_is_open():
    # The person counts, and the range holds the result without them.
    for person in (_person("mother"), _kid("1998-05-05")):
        est = _of(person, status="single")
        assert _figures(est) == (925, 1_425, 1_425)
        assert _says(est, "One dependent is not your qualifying child", "income_under_limit", "paid_most_support", "$925")
    # For a child of 10 at home neither is asked.
    assert _figures(_of(_kid(), status="single")) == (3_125,) * 3


@pytest.mark.parametrize("supports_self", [True, False])
@pytest.mark.parametrize("age", [16, 17, 18])
def test_a_child_with_a_joint_return_of_their_own_brings_nothing_at_any_age(age, supports_self):
    # IRC 152(c)(1)(E) and (b)(2); p. 41, Step 3, "Who isn't filing a joint return for 2025". 30,000 of pay, 2,000 withheld, single:
    # 14,250 at 1,475.
    est = _estimate(_filer(None, _kid(f"{2025 - age}-05-05", joint_return=True, supports_self=supports_self), paid_home_cost=True),
                    2025, wages=30_000, federal_withholding=2_000)
    assert (_figures(est), est.filing_status_used) == ((525,) * 3, "single")


@pytest.mark.parametrize("year, back, owed, credit", [
    # 60,000 of pay, 5,000 withheld. 2025: 36,375 at 4,025 as head of household, 44,250 at 5,075 as single. 2026: 35,850 at 3,951,
    # 43,900 at 5,023. The credit at 20,000 of pay is the maximum: 4,328 for 2025, 4,427 for 2026.
    (2025, 975, -75, 4_328), (2026, 1_049, -23, 4_427),
])
def test_form_8332_does_not_take_head_of_household_from_a_child_who_is_no_citizen(year, back, owed, credit):
    # "A qualifying child of the individual (as defined in section 152(c), determined without regard to section 152(e))": IRC
    # 2(b)(1)(A)(i); p. 14, Test 2, items 2 and 4. The parent who signs the form is the one with whom the child lived (p. 20).
    def told(what="child", spouse=None, **facts):
        lee = _person(what, "2015-05-05", released_to_other_parent=True, **(facts | {"is_us_citizen_national_or_resident": False}))
        return _filer(None, lee, spouse=spouse, paid_home_cost=True)
    pay = dict(wages=60_000, federal_withholding=5_000)
    for profile in (told(), told(can_be_claimed=False), told("stepchild"), told("grandchild"),
                    told(can_be_claimed=False, spouse=_nonresident_spouse())):
        est = _estimate(profile, year, **pay)
        assert (est.point, est.filing_status_used) == (back, HOH)
    # No parent has the claim to a grandchild by that form alone, but a recorded no stands.
    # Nor does a stepparent alone sign it: "parent" is "a biological or adoptive parent" (p. 21), who comes first (IRC 152(c)(4)).
    for other in ("grandchild", "stepchild"):
        est = _estimate(told(other, can_be_claimed=False), year, **pay)
        assert (est.point, est.filing_status_used) == (owed, "single")
    assert _amount(_estimate(told(can_be_claimed=False), year, wages=20_000), "eitc") == -credit
    assert not _amount(_estimate(told("stepchild", can_be_claimed=False), year, wages=20_000), "eitc")


def test_the_earned_income_credit_of_a_child_who_is_no_dependent():
    # 30,000 of pay, 1,000 withheld; the credit with one child 4,328 - 15.98% x (30,025 - 23,350) = 3,261. It stays with the
    # parent at home when the other one has Form 8332 (IRC 32(c)(3)(A), "without regard to ... section 152(e)"): 6,375 at 638.
    pay = dict(wages=30_000, federal_withholding=1_000)
    est = _estimate(_filer(HOH, _kid(released_to_other_parent=True)), 2025, **pay)
    assert _figures(est) == (1_000 - 638 + 3_261,) * 3
    # Nor does it ask who pays for the child ("without regard to paragraph (1)(D)"; p. 41 names no such test). Single: 14,250 at 1,475.
    est = _estimate(_filer("single", _kid("2008-05-05", supports_self=True)), 2025, **pay)
    assert _figures(est) == (1_000 - 1_475 + 3_261,) * 3
    assert _says(est, "A child who is not your dependent can still count for you", "record can_be_claimed false")
    # Somebody else counted the child without a right: the credit stays, and a sentence says so without the word "listed".
    for facts in (dict(supports_self=True), dict(is_us_citizen_national_or_resident=False)):
        est = _estimate(_filer("single", _kid("2008-05-05", can_be_claimed=False, who_comes_first="neither", **facts)), 2025, **pay)
        assert est.point == 1_000 - 1_475 + 3_261 and _says(est, "Somebody else counted your child") and not _says(est, "else listed")
    # Who has no claim to the child has no such credit either (IRC 152(c)(4)).
    assert _figures(_estimate(_filer("single", _kid(can_be_claimed=False)), 2025, **pay)) == (-475,) * 3


@pytest.mark.parametrize("status, without, credit", [
    # 30,000 of pay, 1,000 withheld: 6,375 at 638 as head of household, 14,250 at 1,475 as single. The credit is 3,261.
    (HOH, 1_000 - 638, 3_261), ("single", 1_000 - 1_475, 3_261),
])
def test_a_child_who_is_only_a_resident_of_canada_or_mexico_brings_no_earned_income_credit(status, without, credit):
    # p. 41, Step 3: "Who lived with you in the United States for more than half of 2025" (IRC 32(c)(3)(C)). Who did so is as a rule
    # a resident of the United States (IRC 7701(b)(3)), so the record speaks against it; the range and a sentence keep the case.
    pay = dict(wages=30_000, federal_withholding=1_000)
    for born in ("2015-05-05", "2004-05-05"):   # a child of 10, and a student of 21
        child = _kid(born, only_resident_of_canada_or_mexico=True, full_time_student=True, supports_self=False, joint_return=False)
        est = _estimate(_filer(status, child), 2025, **pay)
        assert _figures(est) == (without, without, without + credit) and _amount(est, "eitc") == 0
        assert _says(est, "in the United States for more than half of 2025", "only_resident_of_canada_or_mexico", f"${without + credit:,}")
    # Without a number for work it is settled, and so it is with a home elsewhere.
    for settled in (_kid(only_resident_of_canada_or_mexico=True).model_copy(update={"has_ssn": False}),
                    _kid(only_resident_of_canada_or_mexico=True, **AWAY)):
        assert _figures(_estimate(_filer("single", settled), 2025, **pay)) == (-475,) * 3
    # A disabled child of 30 likewise.
    child = _kid("1995-05-05", only_resident_of_canada_or_mexico=True, permanently_disabled=True)
    assert _estimate(_filer(status, child), 2025, **pay).point == without


def test_the_care_of_a_child_released_to_the_other_parent():
    # IRC 21(e)(5): the credit is that of the parent with whom the child lived longer. 20% x 3,000 = 600.
    care = dict(dependent_care_expenses=3_000, dependent_care_persons=1)
    est = _estimate(_filer(HOH, _kid("2020-05-05", released_to_other_parent=True)), 2025, **AT_WORK, **care)
    assert _figures(est) == (1_975 + 600,) * 3
    assert _figures(_estimate(_filer("single", _kid("2020-05-05", can_be_claimed=False)), 2025, **AT_WORK, **care)) == (925,) * 3


# ── head of household ────────────────────────────────────────────────────────
def test_the_cost_of_the_home_and_the_people_in_it_make_a_head_of_household():
    for person, point in ((_kid(), 4_175), (_person("mother", **SUPPORTED), 2_475)):
        est = _of(person, paid_home_cost=True)
        assert (est.point, est.filing_status_used) == (point, HOH)
        est = _of(person, paid_home_cost=False)
        assert est.filing_status_used == "single" and est.high == est.point
    # The home of a mother who lives elsewhere.
    est = _of(_person("mother", lived_with_you=False, paid_home_cost=True, **SUPPORTED))
    assert (est.point, est.filing_status_used) == (2_475, HOH)
    # Without a word on where the child lived the status stays open.
    est = _of(_kid(lived_with_you=None), paid_home_cost=True)
    assert (est.point, est.high) == (3_125, 4_175)


@pytest.mark.parametrize("lived, own_home, high", [
    # p. 14. Test 2: more than half the cost of "a home in which you lived", which is a no here. Test 1: of the home that was the
    # parent's "for all of 2025". For a mother who lives with the filer that is the same home; "your parent didn't have to live with
    # you" is for the other mother, whose own home counts.
    (True, None, 1_425), (True, False, 1_425), (False, None, 2_475), (False, False, 1_425), (None, None, 2_475), (None, False, 1_425),
])
def test_a_mother_and_a_home_the_filer_did_not_pay_for(lived, own_home, high):
    est = _of(_person("mother", lived_with_you=lived, paid_home_cost=own_home, **SUPPORTED), paid_home_cost=False)
    assert _figures(est) == (1_425, 1_425, high) and est.filing_status_used == "single"


def test_one_yes_does_not_make_a_head_of_household_against_the_people_listed():
    # The child lived with the other parent (p. 14, Test 2). As single the child brings 2,200 with Form 8332: 3,125, else 925.
    est = _of(_kid(**AWAY), hoh_qualifying_person=True)
    assert (est.low, est.point, est.high, est.filing_status_used) == (925, 3_125, 4_175, "single")
    assert est.assumptions[0].startswith("CHECK YOUR HOUSEHOLD") and _says(est, "household.hoh_qualifying_person", "$4,175")
    # A confirmed status stays, with the note on what fits.
    est = _of(_kid(**AWAY), hoh_qualifying_person=True, status=HOH)
    assert est.point == 4_175 and est.assumptions[0].startswith("CHECK YOUR FILING STATUS")
    # Nothing speaks against the yes: it stays the whole test, also with nobody listed.
    for people in ((_kid(),), (_kid(lived_with_you=None),), ()):
        est = _of(*people, hoh_qualifying_person=True)
        assert est.filing_status_used == HOH and not _says(est, "CHECK YOUR HOUSEHOLD")


# ── the spouse ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("death", [{"spouse_death_year": 2026}, {"spouse_died_on": date(2026, 1, 20)}])
def test_a_spouse_who_died_after_the_year_leaves_you_married_for_it(death):
    # p. 12: "if your spouse died in 2026 before filing a return for 2025, you can file a joint return for 2025". 28,500 at 2,946.
    est = _estimate(_filer(None, spouse=_spouse(), marital_status="widowed", **death), 2025, **AT_WORK)
    assert (est.point, est.filing_status_used) == (3_054, "married_filing_jointly")
    assert _says(est, "Your spouse died in 2026, so you were still married for 2025", "$3,054")
    est = _estimate(_filer("single", spouse=_spouse(), marital_status="widowed", **death), 2025, **AT_WORK)
    assert _says(est, "CHECK YOUR FILING STATUS", "died in 2026", "married for 2025", "$3,054")


@pytest.mark.parametrize("born, died, point", [
    # Born on December 20, 1960: 65 is reached on December 19, 2025 (p. 33). Before that day 31,500 alone: 28,500 at 2,946.
    ("1960-12-20", date(2025, 3, 1), 3_054), ("1960-12-20", date(2025, 12, 18), 3_054),
    # On it 1,600 and the 6,000 for seniors on top: 20,900 (row 20,900-20,950) at 2,093.
    ("1960-12-20", date(2025, 12, 19), 3_907), ("1950-12-20", date(2025, 3, 1), 3_907),
])
def test_the_age_of_a_spouse_who_died_in_the_year(born, died, point):
    profile = _filer("married_filing_jointly", spouse=_spouse(born), marital_status="widowed", spouse_died_on=died)
    assert _figures(_estimate(profile, 2025, **AT_WORK)) == (point,) * 3
    # Without the day both are in the range.
    profile = _filer("married_filing_jointly", spouse=_spouse(born), marital_status="widowed", spouse_death_year=2025)
    est = _estimate(profile, 2025, **AT_WORK)
    assert (est.low, est.high) == ((3_054, 3_907) if born == "1960-12-20" else (3_907, 3_907))


def test_a_declined_choice_beside_a_spouse_of_whom_only_the_name_is_recorded():
    # Pub. 519 (2025), chapter 1, Nonresident Spouse Treated as a Resident: the choice is for a couple with a nonresident in it. The
    # no alone does not make one, so the joint return stays: 75,000 - 31,500 = 43,500 (row 43,500-43,550) at 4,746 of 7,000, and
    # 2,200. With a nonresident spouse there is none: 51,375 (row 51,350-51,400) at 5,825 as head of household.
    def estimate(status=None, choice=False, **spouse):
        profile = _filer(status, _kid(), spouse=Spouse(name=_ans("Sam Test"), **spouse), paid_home_cost=True)
        facts = ResidencyFacts(section_6013_election=_ans(choice)) if choice is not None else None
        return _estimate(profile.model_copy(update={"residency_facts": facts}), 2025, wages=75_000, federal_withholding=7_000)
    for status in (None, "married_filing_jointly"):
        est = estimate(status)
        assert (est.point, est.filing_status_used) == (4_454, "married_filing_jointly")
        other = "$3,375 as head of household" if status is None else "$1,245 as married filing separately"
        assert _says(est, "section_6013_election", "household.spouse.us_person", other)
    assert (estimate(us_person=_ans(False)).point, estimate(us_person=_ans(False)).filing_status_used) == (3_375, HOH)
    # Nothing is open with a spouse recorded as a U.S. person, without the no, or on a separate return.
    for est in (estimate(us_person=_ans(True)), estimate(choice=None), estimate("married_filing_separately")):
        assert not _says(est, "Whether your spouse was one is not recorded")


def test_six_months_apart_are_enough():
    # IRC 7703(b)(3) and 32(d)(2)(B). Separate return, 25,000 of pay, 500 withheld: 9,250 at 928, paid by the child tax credit; 1,272
    # of it are refunded, and the credit with one child is 4,328 - 15.98% x 1,675 = 4,060.
    pay = dict(wages=25_000, federal_withholding=500, spouse=IncomeSnapshot(wages=40_000))

    def eic(**apart):
        est = _estimate(_filer("married_filing_separately", _kid(), spouse=_spouse(), **apart), 2025, **pay)
        return _amount(est, "eitc")
    assert eic(apart_last_six_months=True) == eic(spouses_lived_apart_all_year=True) == -4_060
    assert eic() == eic(apart_last_six_months=False) == 0
    # Together with the home: head of household without a joint return is in the range.
    est = _estimate(_filer(None, _kid(), spouse=_spouse(), apart_last_six_months=True, paid_home_cost=True), 2025, **AT_WORK)
    assert _says(est, "You can file as head of household without your spouse", "$4,175")


QSS = "qualifying_surviving_spouse"
WIDOWED = dict(marital_status="widowed", spouse_death_year=2024)


@pytest.mark.parametrize("child, household, figures, status", [
    # p. 15, item 2: a child "whom you can claim as a dependent or could claim as a dependent except that" the child had too much
    # income or a joint return, or the filer is somebody's dependent. Form 8332 and own support are not on the list (IRC 2(a)(1)(B)).
    (_kid("2008-05-05", released_to_other_parent=True), {}, (925, 1_975, 1_975), HOH),
    (_kid("2008-05-05", supports_self=True), {}, (925,) * 3, "single"),
    # Nor is the support in "except that ... the child had gross income": 30 years old, too much income, supported by others.
    (_kid("1995-05-05", income_under_limit=False, paid_most_support=False), {}, (925,) * 3, "single"),
    # The two exceptions: as that status 28,500 at 2,946, and no credit.
    (_kid("1995-05-05", income_under_limit=False, paid_most_support=True), {}, (925, 3_054, 3_054), QSS),
    (_kid("2006-05-05", full_time_student=True, joint_return=True), {}, (925, 3_054, 3_054), QSS),
    (_kid(), {}, (3_125, 5_254, 5_254), QSS),
    # The one yes to the home of a dependent child does not make a dependent of one who is none.
    (_kid("2008-05-05", supports_self=True), dict(paid_home_cost=None, maintained_home_for_dependent_child=True), (925,) * 3, "single"),
    (_kid("2008-05-05", released_to_other_parent=True), dict(paid_home_cost=None, maintained_home_for_dependent_child=True),
     (925, 1_975, 1_975), HOH),
    # A no to it leaves head of household to a child who is no dependent only for Form 8332.
    (_kid("2008-05-05", released_to_other_parent=True), dict(paid_home_cost=None, maintained_home_for_dependent_child=False),
     (925, 925, 1_975), "single"),
    (_kid(), dict(paid_home_cost=None, maintained_home_for_dependent_child=False), (3_125,) * 3, "single"),
])
def test_which_child_makes_a_qualifying_surviving_spouse(child, household, figures, status):
    facts = {k: v for k, v in (WIDOWED | dict(paid_home_cost=True) | household).items() if v is not None}
    est = _of(child.model_copy(update={"lived_all_year": True}), **facts)
    assert _figures(est) == figures and est.filing_status_used == status
    assert _says(est, "you are a qualifying surviving spouse") is False


@pytest.mark.parametrize("facts, fits", [
    (dict(released_to_other_parent=True), "$1,975 as head of household"), (dict(supports_self=True), "$925 as single"),
])
def test_a_confirmed_surviving_spouse_whose_child_opens_no_such_status(facts, fits):
    est = _of(_kid("2008-05-05", lived_all_year=True, **facts), status=QSS, paid_home_cost=True, **WIDOWED)
    assert est.point == 3_054 and est.assumptions[0].startswith("CHECK YOUR FILING STATUS") and fits in est.assumptions[0]
    assert "a child or stepchild who opens this status" in est.assumptions[0] and "maintained_home" not in est.assumptions[0]
    est = _of(_kid("2008-05-05"), status=QSS, paid_home_cost=False, **WIDOWED)
    assert "household.paid_home_cost" in est.assumptions[0] and "maintained_home" not in est.assumptions[0]


# ── the filer as somebody else's child or dependent ──────────────────────────
def test_a_young_parent_whose_own_parents_need_not_file():
    # 22 years old, a child of 2, 14,000 of pay, 500 withheld. No tax. 1,700 of the child tax credit and 4,328 of the EIC.
    def figures(**me):
        profile = _filer(HOH, _kid("2023-05-05"), born="2003-03-03", me=me)
        return _figures(_estimate(profile, 2025, wages=14_000, federal_withholding=500))
    # IRC 152(b)(1), and p. 18, Step 3: "Check 'No' if the other person isn't required to file, and isn't filing".
    claimable = dict(claimed_as_dependent=True, claimed_on_another_return=False)
    assert figures(**claimable) == (500, 500, 6_528)
    assert figures(**claimable, claimant_has_to_file=False) == (6_528,) * 3
    # Who has to file ends the credit for dependents alone; the 4,328 hang on another question, which is open here.
    assert figures(**claimable, claimant_has_to_file=True) == (500, 500, 4_828)
    # The same for the earned income credit alone (IRC 32(c)(1)(B); p. 42, Step 3, question 6).
    assert figures(eic_child_of_another=True) == (2_200, 2_200, 6_528)
    assert figures(eic_child_of_another=True, eic_other_has_to_file=True) == (2_200,) * 3
    assert figures(eic_child_of_another=True, eic_other_has_to_file=False) == figures() == (6_528,) * 3


@pytest.mark.parametrize("year, kid", [(2025, "2023-05-05"), (2026, "2024-05-05")])
@pytest.mark.parametrize("status", ["single", HOH])
def test_a_young_parent_whom_somebody_can_claim_as_a_relative(year, kid, status):
    # Instructions for Form 1040 (2025), p. 41, Step 3, question 6: with a child it counts only whether the filer is "a qualifying
    # child of another person". Whether somebody can claim them is question 6 of Step 4, "Filers Without a Qualifying Child", p. 42
    # (Pub. 596 (2025), Rule 10, p. 16). 22 years old, no student, 5,000 of pay: 34% x 5,025 = 1,708.50, in both years.
    def estimate(age=22, **me):
        me = dict(claimed_as_dependent=True, claimant_has_to_file=True) | me
        return _estimate(_filer(status, _kid(kid), born=f"{year - age}-03-03", me=me), year, wages=5_000)
    assert _figures(estimate(eic_child_of_another=False)) == _figures(estimate(age=24)) == (1_709,) * 3
    assert _figures(estimate(eic_child_of_another=False, claimed_on_another_return=True)) == (1_709,) * 3
    assert _figures(estimate(eic_child_of_another=True, eic_other_has_to_file=True)) == (0,) * 3
    assert _figures(estimate(eic_child_of_another=True, eic_other_has_to_file=False)) == (1_709,) * 3
    # Not recorded: many filers under 24 live with a parent, so none is counted, and the range and a sentence have it.
    est = estimate()
    assert _figures(est) == (0, 0, 1_709) and _says(est, "identity.eic_child_of_another", "is not recorded", "$1,709")


def test_a_filer_without_a_child_whom_somebody_can_claim_has_no_earned_income_credit():
    # Step 4, question 6, p. 42: nobody's qualifying child, and still no credit. 25 is the first age for it. 5,000 of pay: 0.
    me = dict(claimed_as_dependent=True, claimant_has_to_file=True, eic_child_of_another=False)
    assert _figures(_estimate(_filer("single", born="1999-03-03", me=me), 2025, wages=5_000)) == (0,) * 3


# ── Form 1040-NR ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("citizen, home, figures", [
    # Pub. 519 (2025), chapter 5: residents of Canada and Mexico, whatever the passport. 30,000 without a deduction at 3,365, of
    # 4,000 withheld: 635, and 2,835 with the child.
    ("Brazil", None, (635,) * 3), ("Brazil", "mexico", (2_835,) * 3), ("Canada", "other", (635,) * 3), ("Canada", "canada", (2_835,) * 3),
])
def test_the_home_and_not_the_passport_decides_about_dependents_on_form_1040_nr(citizen, home, figures):
    profile = _alien(citizen, _stay("H-1B", "2025-10-01"), days=_days(y2023=0, y2024=0, y2025=92), children=[_kid()])
    if home is not None:
        facts = profile.residency_facts.model_copy(update={"home_country": _ans(home)})
        profile = profile.model_copy(update={"residency_facts": facts})
    est = _estimate(profile, 2025, wages=30_000, federal_withholding=4_000, **NO_TREATY)
    assert _figures(est) == figures and _says(est, "residency_facts.home_country")


# ── what an amount has to be ─────────────────────────────────────────────────
def test_the_answer_says_what_the_amounts_entered_have_to_be():
    est = _estimate(_filer("single"), 2025, **AT_WORK, student_loan_interest_paid=1_000, capital_gain_long=2_000,
                    qualified_overtime_premium=500)
    assert _says(est, "have to pay back", "Pub. 970") and _says(est, "sold stock from an employer", "box 1e")
    assert _says(est, "the extra half which the FLSA requires for the hours above 40 in a week")
    care = dict(dependent_care_expenses=3_000, dependent_care_persons=1)
    assert _says(_estimate(_filer(HOH, _kid("2020-05-05")), 2025, **AT_WORK, **care), "none of the cost went to your spouse")
    student = _estimate(_filer("single"), 2025, **AT_WORK, aotc_qualified_expenses=[4_000])
    assert _says(student, "a school whose students can get U.S. federal student aid")
    assert not _says(_estimate(_filer("single"), 2025, **AT_WORK), "employer, what Form W-2")
