"""What the check of the corrections of December 24 and 25 to estimate_refund still found (2026-12-25).

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_facts_dec23 import US, _amount, _child, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.estimate import IncomeSnapshot
from taxfill_core.intake import intake_checklist
from taxfill_core.schemas.profile import Dependent

AT_WORK = dict(wages=60_000, federal_withholding=6_000)


# ── widowed in the year itself ───────────────────────────────────────────────
def _widowed(*children, status=None, **household):
    return _filer(status, *children, spouse=_spouse(), marital_status="widowed", **household)


@pytest.mark.parametrize("year, children, separate, joint", [
    # 2025. Separately 60,000 - 15,750 = 44,250 at 5,075: 925 back; jointly 28,500 (row 28,500-28,550) at 2,385 + 12% x 4,675
    # = 2,946: 3,054 back. The child brings 2,200 on either return.
    (2025, (), 925, 3_054), (2025, (_child("2015-05-05"),), 3_125, 5_254),
    # 2019. 47,800 (row 47,800-47,850): 4,543 + 22% x 8,350 = 6,380; jointly 35,600: 1,940 + 12% x 16,225 = 3,887. 2,000 for the
    # child.
    (2019, (_child("2015-05-05"),), 1_620, 4_113),
])
def test_a_recorded_year_of_death_is_not_asked_for(year, children, separate, joint):
    # IRC 6013(a)(2): a joint return for the year in which the spouse died, unless the survivor married again in it.
    est = _estimate(_widowed(*children, spouse_death_year=year), year, **AT_WORK)
    assert _figures(est) == (separate, joint, joint)
    assert _says(est, f"Your spouse died in {year}", "if you did not marry again", f"${joint:,}", f"${separate:,}",
                 "household.filing_status")
    assert not _says(est, "is not recorded (household.spouse_death_year)") and not _says(est, "a death in an earlier year")


def test_the_year_of_death_with_the_income_of_the_spouse():
    # 80,000 together: 48,500 (row 48,500-48,550) at 2,385 + 12% x 24,675 = 5,346, 8,000 withheld: 2,654 back.
    est = _estimate(_widowed(spouse_death_year=2025), 2025, **AT_WORK, spouse=IncomeSnapshot(wages=20_000, federal_withholding=2_000))
    assert est.point == 2_654 and _says(est, "Your spouse died in 2025", "It comes to a refund of about $2,654")
    assert not _says(est, "On your income alone")


def test_a_year_of_death_that_is_open_is_still_asked_for():
    est = _estimate(_widowed(), 2025, **AT_WORK)
    assert _says(est, "is not recorded (household.spouse_death_year)", "That is only if you did not marry again")


# ── a foster child does not make a qualifying surviving spouse ───────────────
def _foster(what="foster child", **more):
    return Dependent(name="Dep", relationship=what, dob=date(2015, 1, 1), has_ssn=True, lived_with_you=True, provenance=US, **more)


@pytest.mark.parametrize("what", ["foster child", "foster_child", "foster son", "Foster daughter", "foster"])
def test_a_confirmed_surviving_spouse_with_a_foster_child_only(what):
    # Instructions for Form 1040 (2025), Qualifying Surviving Spouse, item 2: "a child or stepchild (not a foster child)"; IRC
    # 2(a)(1)(B)(i). As confirmed: 28,500 at 2,946 less 2,200: 5,254 back. Head of household: 36,375 at 4,025 less 2,200: 4,175.
    est = _estimate(_widowed(_foster(what), status="qualifying_surviving_spouse", spouse_death_year=2024), 2025, **AT_WORK)
    assert est.point == 5_254
    for notes in (est.assumptions, est.what_would_change_it):
        assert notes[0].startswith("CHECK YOUR FILING STATUS") and "a foster child does not open this status" in notes[0]
        assert "$4,175 as head of household" in notes[0] and "$3,125 as single" in notes[0]


@pytest.mark.parametrize("child", [_child("2015-01-01", lived_with_you=True), _foster("stepchild"), _foster("daughter")])
def test_a_child_or_stepchild_opens_that_status(child):
    est = _estimate(_widowed(child, status="qualifying_surviving_spouse", spouse_death_year=2024), 2025, **AT_WORK)
    assert _figures(est) == (5_254,) * 3 and not _says(est, "CHECK YOUR FILING STATUS")


@pytest.mark.parametrize("what", ["foster child", "grandchild", "nephew"])
@pytest.mark.parametrize("home, point, status", [(True, 4_175, "head_of_household"), (None, 3_125, "single")])
def test_without_a_child_of_your_own_that_status_is_not_offered(what, home, point, status):
    # No status confirmed: single 5,075 less 2,200: 3,125 back; head of household 4,175.
    facts = {} if home is None else {"maintained_home_for_dependent_child": home}
    est = _estimate(_widowed(_foster(what), spouse_death_year=2024, **facts), 2025, **AT_WORK)
    assert _figures(est) == (3_125, point, 4_175) and est.filing_status_used == status
    assert not _says(est, "qualifying surviving spouse")


def test_the_intake_suggests_head_of_household_with_a_foster_child():
    for child, words in ((_foster(), "you likely file as head of household"), (_foster("child"), "as a qualifying surviving spouse")):
        asked = intake_checklist(_widowed(child, spouse_death_year=2024, maintained_home_for_dependent_child=True), tax_year=2025)
        question = next(q for q in asked.next_questions if q.id == "household.filing_status")
        assert words in question.prompt


# ── box 6 of a Form W-2 without box 5 ────────────────────────────────────────
def _job(**boxes):
    return dict(employer="First Test Co", box1=60_000, box2=6_000) | boxes


NOT_CREDITED = "Only box 5 tells whether that is Additional Medicare Tax, so this estimate credits none of it"


@pytest.mark.parametrize("year, refund", [(2025, 925), (2022, 26)])
@pytest.mark.parametrize("boxes, told", [
    # 1,160 is 1.45% of 80,000, the ordinary tax. It shows in box 3, or in box 1 with the 20,000 that went into a 401(k).
    (dict(box3=80_000, box4=4_960), False), (dict(box12=[dict(code="D", amount=20_000)]), False), ({}, True),
])
def test_medicare_tax_on_pay_that_box_1_leaves_out_does_not_come_back(year, refund, boxes, told):
    # 2025: 44,250 at 5,075. 2022: 60,000 - 12,950 = 47,050 (row 47,050-47,100): 4,807.50 + 22% x 5,300 = 5,973.50, so 5,974.
    est = _estimate(_filer("single"), year, w2s=[_job(box6=1_160, **boxes)])
    assert _figures(est) == (refund,) * 3 and _says(est, NOT_CREDITED, "$1,160", "$60,000") == told
    assert _figures(_estimate(_filer("single"), year, w2s=[_job(box5=80_000, box6=1_160, **boxes)])) == (refund,) * 3


def test_what_box_6_tells_of_a_pay_above_200_000_is_in_the_range():
    # 230,000 of pay, 50,000 withheld: 214,250 at 40,199 + 32% x 16,950 = 45,623, and 0.9% x 30,000 = 270. Box 6 of 3,605 is
    # 1.45% x 230,000 = 3,335 and those 270, which the employer had to withhold (IRC 3102(f)(1)). Of 245,000 it is 3,957.50.
    for box5, box6 in ((230_000, 3_605), (245_000, 3_957.50)):
        form = _job(box1=230_000, box2=50_000, box6=box6)
        est = _estimate(_filer("single"), 2025, w2s=[form])
        assert _figures(est) == (4_107, 4_107, 4_377) and _says(est, "is given without box 5", "$270 higher")
        assert not _says(est, NOT_CREDITED) and _amount(est, "additional_medicare_withholding") == 0
        assert _figures(_estimate(_filer("single"), 2025, w2s=[form | dict(box5=box5)])) == (4_377,) * 3


def test_box_6_can_also_show_more_additional_medicare_tax():
    # Two jobs of 150,000 with 20,000 each in a 401(k): 284,250 at 57,231 + 35% x 33,725 = 69,035, of 70,000 withheld; 2 x 10,540
    # less 10,918.20 of Social Security tax back. On box 1 0.9% x 100,000 = 900, on the pay behind box 6 0.9% x 140,000 = 1,260.
    forms = [_job(employer=name, box1=150_000, box2=35_000, box3=170_000, box4=10_540, box6=2_465) for name in ("One Co", "Two Co")]
    est = _estimate(_filer("single"), 2025, w2s=forms)
    assert _figures(est) == (9_867, 10_227, 10_227) and _says(est, "is given without box 5", "$360 lower")
    assert _figures(_estimate(_filer("single"), 2025, w2s=[f | dict(box5=170_000) for f in forms])) == (9_867,) * 3


# ── a dependent counted as a U.S. citizen, national or resident ──────────────
def _child_of_10(ssn=True, lived=True, us=None, what="child", born=date(2015, 5, 5)):
    return Dependent(name="Kid", relationship=what, dob=born, has_ssn=ssn, lived_with_you=lived, provenance=US,
                     is_us_citizen_national_or_resident=us)


COUNTED = "as a U.S. citizen, national or resident, because"


@pytest.mark.parametrize("person, more, point, without, why", [
    # Head of household, 2025: 36,375 at 4,025. 2,200 for the child: 4,175 back, without it 1,975 (IRC 152(b)(3)(A)).
    (dict(), {}, 4_175, 1_975, "a Social Security number valid for work"),
    # Without a number 500, in the home of the filer.
    (dict(ssn=False), {}, 2_475, 1_975, "a home with you for more than half of the year"),
    (dict(ssn=False, what="mother", born=date(1950, 5, 5)), {}, 2_475, 1_975, "a home with you for more than half of the year"),
    # 3,000 for the child's care bring 20%, 600. A child who is no dependent brings that credit neither (IRC 21(b)(1)(A)).
    (dict(), dict(dependent_care_expenses=3_000, dependent_care_persons=1), 4_775, 1_975, "a Social Security number"),
])
def test_what_speaks_for_the_status_of_a_dependent_is_told(person, more, point, without, why):
    est = _estimate(_filer("head_of_household", _child_of_10(**person)), 2025, **AT_WORK, **more)
    assert _figures(est) == (point,) * 3 and _says(est, COUNTED, why, "is_us_citizen_national_or_resident", f"${without:,}")
    assert any(COUNTED in text for text in est.what_would_change_it)
    # The figure it names is the one with that answer, and with an answer nothing is taken for granted.
    for us, figure in ((False, without), (True, point)):
        est = _estimate(_filer("head_of_household", _child_of_10(**person, us=us)), 2025, **AT_WORK, **more)
        assert est.point == figure and not _says(est, COUNTED)


def test_the_earned_income_credit_stays_with_a_child_who_is_no_resident():
    # 20,000 of pay, 500 withheld: no tax; 15% x 17,500 = 2,625, at most 1,700 refunded; 4,328 of earned income credit.
    est = _estimate(_filer("head_of_household", _child_of_10()), 2025, wages=20_000, federal_withholding=500)
    assert est.point == 6_528 and _says(est, COUNTED, "$4,828")


def test_care_for_a_child_whose_status_is_open_is_in_the_range_both_ways():
    # As above, and neither a number nor a home speaks for the child: 500 and 600, or nothing.
    child = _child_of_10(ssn=False, lived=None)
    est = _estimate(_filer("head_of_household", child), 2025, **AT_WORK, dependent_care_expenses=3_000, dependent_care_persons=1)
    assert _figures(est) == (1_975, 3_075, 3_075) and _says(est, "For a dependent that is not recorded", "$1,975")
