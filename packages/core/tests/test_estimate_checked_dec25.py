"""What two more independent checks of estimate_refund found (2026-12-25): nonresidents, and a reader of the whole answer.

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50, the EIC Table the credit at the
middle of each row of $50."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_facts_dec23 import US, _amount, _ans, _child, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.estimate import IncomeSnapshot, W2Facts
from taxfill_core.estimate_nra import single_while_married
from taxfill_core.schemas.profile import Immigration, ResidencyFacts, Spouse, VisaPeriod


def _stay(status, start, end=None, doing=None):
    return VisaPeriod(status=status, sub_status=doing, start=date.fromisoformat(start),
                      end=date.fromisoformat(end) if end else None, provenance=US)


def _days(**counts):
    """_days(y2025=300): the days in the U.S. of each year."""
    return ResidencyFacts(days_in_us={int(y[1:]): _ans(n) for y, n in counts.items()})


def _alien(country="China", *stays, days=None, status="single", children=(), spouse=None, me=(), born="1996-01-01",
           **household):
    """Somebody who is neither a citizen nor a green card holder, with an SSN, born in 1996."""
    profile = _filer(status, *children, born=born, spouse=spouse, **household,
                     me={"us_person": False, "citizenship_country": country, "qualified_alien_status": "none_of_these"} | dict(me))
    return profile.model_copy(update={"immigration": Immigration(visa_timeline=list(stays)) if stays else None,
                                      "residency_facts": days})


def _alien_spouse(*stays, days=None, **facts):
    return Spouse(name=_ans("Sam Test"), us_person=_ans(False), dob=_ans(date(1990, 6, 1)), residency_facts=days,
                  immigration=Immigration(visa_timeline=list(stays)) if stays else None, **{k: _ans(v) for k, v in facts.items()})


NO_TREATY = {"treaty_exempt_income": 0}


# ── what the residency engine cannot read is said in plain words ─────────────
def test_a_j1_student_is_read_from_what_the_person_did():
    # 2025, in J-1 status since August 2023, wages 20,000, 1,500 withheld. A student's days do not count for five years: a
    # Form 1040-NR without the standard deduction. 20,000 (row 20,000-20,050): 1,192.50 + 12% x 8,100 = 2,164.50, so 2,165.
    income, days = dict(wages=20_000, federal_withholding=1_500, **NO_TREATY), _days(y2023=140, y2024=366, y2025=365)
    est = _estimate(_alien("Brazil", _stay("J-1", "2023-08-14", doing="student"), days=days), 2025, **income)
    assert _figures(est) == (-665,) * 3 and est.federal_return == "1040-NR"
    assert _figures(_estimate(_alien("Brazil", _stay("J-1 student", "2023-08-14"), days=days), 2025, **income)) == (-665,) * 3
    # Without it the answer turns on the kind of program, and that is what is asked for.
    bare = _estimate(_alien("Brazil", _stay("J-1", "2023-08-14"), days=days), 2025, **income)
    assert bare.low == -665 < bare.high
    assert _says(bare, "whether your J-1 status was that of a student or of a teacher, researcher or trainee", "DS-2019")
    assert not _says(bare, "what is wrong or left out")


@pytest.mark.parametrize("stays, days, words", [
    ([_stay("OPT", "2023-06-01")], _days(y2023=214, y2024=366, y2025=365), ("the status behind 'OPT'", "'F-1 OPT'")),
    ([_stay("F-1", "2024-01-10")], _days(y2023=45, y2024=357, y2025=365),
     ("your U.S. status in 2023, with its dates", "45 days in the U.S. are recorded for 2023 and no status")),
])
def test_what_is_wrong_in_the_visa_history_is_named(stays, days, words):
    est = _estimate(_alien("Brazil", *stays, days=days), 2025, wages=20_000, federal_withholding=1_500, **NO_TREATY)
    assert _says(est, "RESIDENCY NOT DETERMINED", *words) and not _says(est, "what is wrong or left out")


# ── few days settle the residency without any status ─────────────────────────
def test_somebody_who_was_hardly_here_is_a_nonresident_without_a_visa_history():
    # Dividends of 5,000 from the United States, 30% withheld: Schedule NEC taxes them at 30% (no treaty with Brazil). 0.
    income = dict(dividends=5_000, federal_withholding=1_500)
    for days in (_days(y2025=0), _days(y2025=30, y2024=366, y2023=365), _days(y2025=100, y2024=100, y2023=100)):
        # IRC 7701(b)(3)(A): fewer than 31 days in the year, or 100 + 33 1/3 + 16 2/3 = 150, under 183: whatever the status was.
        est = _estimate(_alien("Brazil", days=days), 2025, **income)
        assert _figures(est) == (0, 0, 0) and est.federal_return == "1040-NR"
    # 122 + 40 2/3 + 20 1/3 = 183 meets the test unless days are exempt: open.
    est = _estimate(_alien("Brazil", days=_days(y2025=122, y2024=122, y2023=122)), 2025, **income)
    assert est.low == 0 < est.high and _says(est, "immigration.visa_timeline")
    # The years without a count can have 366 and 365 days: 100 + 122 + 60 5/6 is over 183.
    assert _estimate(_alien("Brazil", days=_days(y2025=100)), 2025, **income).high > 0


def test_a_spouse_who_was_never_here_is_a_nonresident_without_a_visa_history():
    # A citizen with 60,000 of pay and 7,000 withheld on a separate return: 44,250 at 5,075, 1,925 back. The spouse's Form
    # 1040-NR: 2,000 of dividends at 30%, or at 10% where a treaty with the spouse's country, which nobody knows, says so.
    est = _estimate(_filer("married_filing_separately", spouse=_alien_spouse(days=_days(y2025=0))), 2025,
                    wages=60_000, federal_withholding=7_000, spouse=IncomeSnapshot(dividends=2_000))
    assert _figures(est) == (1_325, 1_325, 1_725) and not _says(est, "own visa timeline")


def test_the_joint_choice_makes_a_resident_of_somebody_who_was_never_here():
    # The couple chose to be taxed as residents: 60,000 - 31,500 = 28,500, row 28,500-28,550: 2,385 + 12% x 4,675 = 2,946.
    couple = _filer("married_filing_jointly", spouse=_spouse(), me={"us_person": False}).model_copy(update={
        "residency_facts": ResidencyFacts(days_in_us={2025: _ans(0)}, section_6013_election=_ans(True))})
    est = _estimate(couple, 2025, wages=60_000, federal_withholding=7_000)
    assert est.point == 4_054 and est.federal_return == "1040"


# ── a joint return that needs a choice nobody made ───────────────────────────
@pytest.mark.parametrize("spouse", [
    _alien_spouse(days=_days(y2025=0)),
    _alien_spouse(_stay("F-2", "2024-08-01"), days=_days(y2023=0, y2024=140, y2025=330)),
    _alien_spouse(_stay("H-1B", "2025-06-10"), days=_days(y2023=0, y2024=0, y2025=200)),   # a nonresident until June
])
def test_a_joint_return_with_a_nonresident_is_not_the_estimate_until_it_is_chosen(spouse):
    # IRC 6013(a)(1), (g). A citizen, 60,000 of pay, 7,000 withheld. Separately 44,250 at 5,075: 1,925 back. Jointly 28,500, row
    # 28,500-28,550: 2,385 + 12% x 4,675 = 2,946: 4,054 back.
    income = dict(wages=60_000, federal_withholding=7_000)
    est = _estimate(_filer(None, spouse=spouse), 2025, **income)
    assert est.filing_status_used == "married_filing_separately" and (est.point, est.high) == (1_925, 4_054)
    assert _says(est, "residency_facts.section_6013_election", "the joint return gives a refund of about $4,054")
    # A child at home, more than half of its cost paid: head of household, 36,375 at 1,700 + 2,325 less 2,200 for the child.
    kid = _child("2016-05-05", lived_with_you=True)
    est = _estimate(_filer(None, kid, spouse=spouse, hoh_qualifying_person=True), 2025, **income)
    assert est.filing_status_used == "head_of_household" and (est.point, est.high) == (5_175, 6_254)


def test_a_spouse_who_may_be_a_resident_leaves_the_joint_return_first():
    est = _estimate(_filer(None, spouse=_alien_spouse()), 2025, wages=60_000, federal_withholding=7_000)
    assert (est.filing_status_used, est.point) == ("married_filing_jointly", 4_054)


# ── married, on Form 1040-NR, and single by the instructions ─────────────────
@pytest.mark.parametrize("country, more, statuses, figures", [
    # Instructions for Form 1040-NR (2025), p. 17. 60,000 of pay, 4,000 of it an overtime premium, 7,000 withheld, 3,000 paid for
    # the care of one child. Separately: no overtime deduction; 60,000 at 5,578.50 + 22% x 11,550 = 8,120 less
    # 2,200 for the child: 1,080 back. As single: 56,000 at 7,240, less 2,200 and 20% of 3,000: 2,560 back.
    ("Canada", {}, ("married_filing_separately", "single"), (1_080, 1_080, 2_560)),
    ("Canada", dict(hoh_qualifying_person=True), ("single", "married_filing_separately"), (1_680, 2_560, 2_560)),
    # (With the home paid for, the separate return has the 600 for the care too: 1,680.)
    # Not for a resident of Brazil, who has no credit for the child either: 1,120 to pay, or 520 with the 600.
    ("Brazil", {}, None, (-1_120, -1_120, -520)),
])
def test_a_married_nonresident_who_lives_apart_with_a_child_can_be_single(country, more, statuses, figures):
    spouse = _alien_spouse(_stay("F-2", "2023-08-20"), days=_days(y2023=134, y2024=366, y2025=365), tax_id="123-45-6780")
    me = _alien(country, _stay("F-1", "2023-08-20", doing="student"), days=_days(y2023=134, y2024=366, y2025=365), status=None,
                children=[_child("2016-05-05", lived_with_you=True)], spouse=spouse, spouses_lived_apart_all_year=True, **more)
    income = dict(wages=60_000, federal_withholding=7_000, qualified_overtime_premium=4_000, dependent_care_expenses=3_000,
                  dependent_care_persons=1, **NO_TREATY)
    est = _estimate(me, 2025, **income)
    assert _figures(est) == figures and _says(est, "as single") == (statuses is not None)
    if statuses is not None:
        assert tuple(c.status for c in est.comparison.candidates) == statuses
        # With the spouse's own amounts: that return, 10,000 of pay on Form 1040-NR, stands beside yours.
        both = _estimate(me, 2025, spouse=IncomeSnapshot(wages=10_000, **NO_TREATY), **income)
        spouse_tax = _estimate(_alien("Brazil", _stay("F-1", "2023-08-20"), days=_days(y2023=134, y2024=366, y2025=365)), 2025,
                               wages=10_000, **NO_TREATY).point
        assert both.point == est.point + spouse_tax


def test_from_which_year_a_married_student_from_india_can_be_single():
    # The instructions of 2019 name Canada, Mexico, South Korea and U.S. nationals; those of 2020 add Article 21(2) with India.
    me = _alien("India", _stay("F-1", "2018-08-20"))
    assert [single_while_married(me, year, split_year=False) for year in (2019, 2020, 2026)] == [False, True, True]
    assert not single_while_married(me, 2025, split_year=True)


# ── words for students and exchange visitors ─────────────────────────────────
F5 = _days(y2020=0, y2021=0, y2022=130, y2023=365, y2024=366, y2025=365)


def _w2(pay):
    return W2Facts(employer="Lab", box1=pay, box2=0, box3=pay, box4=pay * 62 / 1000, box5=pay, box6=pay * 145 / 10_000)


def test_a_spouse_whose_history_begins_with_a_work_permission_is_asked_for_the_time_before_it():
    spouse = _alien_spouse(_stay("F-1", "2023-06-20", doing="opt"), days=_days(y2023=195, y2024=366, y2025=365))
    me = _alien("Brazil", _stay("F-1", "2022-08-20", doing="student"), days=F5, status=None, spouse=spouse)
    est = _estimate(me, 2025, wages=60_000, federal_withholding=7_000, spouse=IncomeSnapshot(wages=45_000), **NO_TREATY)
    assert _says(est, "The SPOUSE's own nonresident classification may be WRONG", "leaves out earlier U.S. time",
                 "a permission to work that only follows studies here", "household.spouse.immigration.visa_timeline")
    assert not _says(est, "have no entry")   # every count is there


@pytest.mark.parametrize("stays, days, yes, no", [
    # H-1B until April, a student after it: only the tax since May was wrong (IRC 3121(b)(19)).
    ([_stay("H-1B", "2025-01-02", "2025-04-30"), _stay("F-1", "2025-05-01")], _days(y2023=0, y2024=0, y2025=360),
     ("The tax on pay for work in H-1B status was owed", "since your change to F-1 on 2025-05-01"), "The claim would recover"),
    # A student until June, H-1B after it, a resident from July: the time as a nonresident has the exemption (Pub. 519, p. 61).
    ([_stay("F-1", "2022-08-20", "2025-06-30"), _stay("H-1B", "2025-07-01")], F5,
     ("only for the F-1 part of 2025", "after your change to H-1B on 2025-07-01 is OWED"), "The claim would recover"),
    # A student all year: all of it.
    ([_stay("F-1", "2022-08-20")], F5, ("The claim would recover the $2,295",), "was owed"),
])
def test_social_security_tax_was_wrong_only_for_the_time_with_the_exemption(stays, days, yes, no):
    est = _estimate(_alien("Kenya", *stays, days=days), 2025, w2s=[_w2(30_000)], **NO_TREATY)
    assert _says(est, *yes) and not _says(est, "FICA-EXEMPT", no)


def test_a_teachers_exempt_pay_is_held_to_the_article_for_teachers():
    # The treaty with China, Art. 19: three years, no limit of an amount. The 5,000 a year of Art. 20(c) are a student's.
    income = dict(wages=12_000, treaty_exempt_income=38_000, treaty_exempt_on_1042s=38_000)
    teacher = _alien("China", _stay("J-1 researcher", "2024-02-10"), days=_days(y2023=0, y2024=325, y2025=365))
    est = _estimate(teacher, 2025, **income)
    assert _says(est, "$38,000 is entered as treaty-exempt", "up to 3 years", "Art. 19") and not _says(est, "student-wage limit")
    # The fourth year of the stay: the time is over.
    late = _alien("China", _stay("J-1 researcher", "2021-02-10"), days=_days(y2021=325, y2022=365, y2023=365, y2024=366, y2025=365))
    assert _says(_estimate(late, 2025, **income), "seems to be over", "February 10, 2021")
    student = _alien("China", _stay("F-1", "2024-02-10"), days=_days(y2023=0, y2024=325, y2025=365))
    assert _says(_estimate(student, 2025, **income), "EXCEEDS the china student-wage limit")


# ── child care on the separate return of somebody who lives apart ────────────
@pytest.mark.parametrize("care, point, high", [
    # 50,000 of pay, 4,000 withheld, a child of 7 at home, apart all year: 34,250 at 3,875 less 2,200, and an earned income credit of
    # 65 (row 50,000-50,050) as separated spouses: 2,390 back. Care of 3,000: 20% of it, if you paid for more than half of the home.
    (dict(dependent_care_expenses=3_000, dependent_care_persons=1), 2_390, 2_990),
    # Benefits of 5,000 from the employer for care of 5,000: 2,500 is taxed (36,750 at 4,175) and the earned income credit is
    # over: 2,025. As an unmarried person all 5,000 stay untaxed: 2,390. The cost beyond them is nothing, so no credit.
    (dict(dependent_care_benefits=5_000, dependent_care_expenses=5_000, dependent_care_persons=1), 2_025, 2_390),
])
def test_form_2441_treats_a_parent_who_lives_apart_as_unmarried(care, point, high):
    # IRC 21(e)(4); Instructions for Form 2441 (2025), Married Persons Filing Separately.
    kid = _child("2018-05-05", lived_with_you=True)
    income = dict(wages=50_000, federal_withholding=4_000, spouse=IncomeSnapshot(wages=30_000, federal_withholding=1_605), **care)
    # The spouse: 14,250 at 1,472 (row 14,250-14,300: 1,192.50 + 12% x 2,350 = 1,474.50, so 1,475), 130 back.
    apart = dict(spouse=_spouse(), spouses_lived_apart_all_year=True)
    est = _estimate(_filer("married_filing_separately", kid, **apart), 2025, **income)
    assert (est.point, est.high) == (point + 130, high + 130) and _says(est, "Form 2441", "household.hoh_qualifying_person")
    est = _estimate(_filer("married_filing_separately", kid, hoh_qualifying_person=True, **apart), 2025, **income)
    assert est.point == high + 130 and not _says(est, "more than half of what the home cost")
    est = _estimate(_filer("married_filing_separately", kid, hoh_qualifying_person=False, **apart), 2025, **income)
    assert (est.point, est.high) == (point + 130,) * 2


def test_no_child_care_credit_is_explained_by_the_benefits_that_cover_the_cost():
    income = dict(wages=60_000, federal_withholding=5_000, dependent_care_benefits=3_000, dependent_care_expenses=2_000,
                  dependent_care_persons=1)
    est = _estimate(_filer("single", _child("2018-05-05", lived_with_you=True)), 2025, **income)
    assert _says(est, "already covered, untaxed, all of the cost that can count") and not _says(est, "expense-cap limitations")


# ── Schedule 1-A of a nonresident ────────────────────────────────────────────
def test_a_nonresident_does_not_deduct_the_interest_on_a_car_loan():
    # Instructions for Form 1040-NR (2025), p. 34: "Generally, nonresident aliens are not eligible". 61,000 at 5,578.50 + 22% x
    # 12,550 = 8,339.50, so 8,340; 8,500 withheld. With 2,000 of it off the income it was 7,900.
    me = _alien("Brazil", _stay("F-1", "2022-08-20"), days=F5)
    income = dict(wages=61_000, federal_withholding=8_500, car_loan_interest=2_000, **NO_TREATY)
    est = _estimate(me, 2025, **income)
    assert _figures(est) == (160,) * 3 and _says(est, "car loan is not deducted on Form 1040-NR")
    # The draft for 2026 sends nonresidents to the rules for everybody: 59,000 at 1,240 + 12% x 38,000 + 22% x 8,625 = 7,697.50,
    # so 7,698 and 802 back; 61,000 at 8,137.50, so 8,138 and 362 back.
    me.residency_facts.days_in_us[2026] = _ans(365)
    est = _estimate(me, 2026, **income)
    assert _figures(est) == (362, 802, 802) and _says(est, "The draft for 2026 no longer says so")


def test_no_schedule_1_a_where_nothing_is_connected_with_a_us_business():
    # Never here, 70 years old, 12,000 of social security, 30% of 85% withheld: Schedule NEC alone.
    me = _alien("Philippines", days=_days(y2025=0), born="1955-03-03")
    est = _estimate(me, 2025, social_security_benefits=12_000, federal_withholding=3_060)
    assert _figures(est) == (0, 0, 0) and _amount(est, "schedule_1a_deductions") == 0 and not _says(est, "Schedule 1-A")
