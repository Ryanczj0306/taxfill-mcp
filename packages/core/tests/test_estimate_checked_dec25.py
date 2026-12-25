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
from taxfill_core.schemas.profile import Dependent, Immigration, ResidencyFacts, Spouse, VisaPeriod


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


# ── a confirmed status that the record speaks against ────────────────────────
def _widowed(status, died, *children, **more):
    return _filer(status, *children, born="1985-06-01", marital_status="widowed", spouse_death_year=died, **more)


def _dependent(what, born, **more):
    return Dependent(name="Dep", relationship=what, dob=date.fromisoformat(born), has_ssn=True, provenance=US, **more)


HOME = {"lived_with_you": True}
_AWAY = _dependent("child", "2014-03-01", lived_with_you=False)


@pytest.mark.parametrize("profile, point, words", [
    # 50,000 of pay, 3,000 withheld, 2025. Single: 34,250 at 1,192.50 + 12% x 22,350 = 3,874.50, so 3,875: 875 owed. Jointly:
    # 18,500 at 1,853 (row 18,500-18,550: 10% x 18,525 = 1,852.50): 1,147 back.
    (_filer("married_filing_jointly", born="1985-06-01"), 1_147, ("unmarried", "owing about $875 as single")),
    (_filer("single", born="1985-06-01", marital_status="married"), -875, ("married", "$1,147 as married filing jointly")),
    # A child of 11 who lived elsewhere: the credit of 2,200 with Form 8332, but no household status. Single: 1,325 back.
    (_filer("head_of_household", _AWAY, born="1985-06-01"), None, ("nobody in your list", "$1,325 as single")),
    (_filer("qualifying_surviving_spouse", _AWAY, born="1985-06-01", marital_status="widowed"), None,
     ("is your child", "$1,325 as single")),
    # A cousin opens no household status either (IRC 2(b)(3)(B)): single, with the 500 for a dependent: 375 owed.
    (_filer("head_of_household", _dependent("cousin", "2014-03-01", **HOME), born="1985-06-01"), None,
     ("nobody in your list", "owing about $375 as single")),
    # A child of 7 at home, the spouse died in 2021: the two years after the death are over (IRC 2(a)(1)(A)). Head of household:
    # 26,375 at 1,700 + 12% x 9,375 = 2,825 (row 26,350-26,400), less 2,200: 625, and an earned income credit of 65: 2,440.
    # Single: 3,875 less 2,200: 1,325, and 65: 1,390.
    (_widowed("qualifying_surviving_spouse", 2021, _child("2018-03-01", **HOME)), 3_412,
     ("died in 2021", "$1,390 as single", "$2,440 as head of household")),
    # She died in 2025: a joint return, 1,853 less 1,853, 347 of the child credit refunded, and an earned income credit of
    # 1,203: 4,550.
    (_widowed("qualifying_surviving_spouse", 2025, _child("2018-03-01", **HOME)), 3_412,
     ("died in 2025", "$4,550 as married filing jointly")),
])
def test_a_confirmed_status_that_does_not_fit_the_record_is_named(profile, point, words):
    est = _estimate(profile, 2025, wages=50_000, federal_withholding=3_000)
    assert point is None or est.point == point
    for notes in (est.assumptions, est.what_would_change_it):
        assert notes[0].startswith("CHECK YOUR FILING STATUS") and all(w in notes[0] for w in words)


@pytest.mark.parametrize("profile", [
    _filer("head_of_household"),   # nobody is listed yet
    _filer("head_of_household", _AWAY, hoh_qualifying_person=True),
    _filer("head_of_household", _dependent("mother", "1950-01-01", lived_with_you=False)),   # a parent may live elsewhere
    _filer("head_of_household", _child("2014-03-01"), spouse=_spouse()),   # living apart is not recorded
    _filer("married_filing_jointly", marital_status="widowed"),   # the year of the death is not recorded
    _widowed("married_filing_jointly", 2025),
    _widowed("qualifying_surviving_spouse", 2024, _child("2018-03-01", **HOME)),
    _alien("India", _stay("F-1", "2023-08-20"), days=_days(y2023=134, y2024=366, y2025=365), spouse=_spouse(),
           children=[_child("2018-03-01", **HOME)], spouses_lived_apart_all_year=True, hoh_qualifying_person=True),
])
def test_what_is_only_not_recorded_speaks_against_no_status(profile):
    assert not _says(_estimate(profile, 2025, wages=50_000, federal_withholding=3_000), "CHECK YOUR FILING STATUS")


# ── what the dependent, or the filer, is to somebody ─────────────────────────
@pytest.mark.parametrize("what", [None, "other_relative"])
def test_a_dependent_of_whom_nobody_said_what_they_are(what):
    # 14,000 of pay, 1,400 withheld, single, 12 years old, at home. A child: 15% x 11,500 = 1,725, at most 1,700, and an earned
    # income credit of 4,328 (row 12,730 to the plateau's end): 7,428. A cousin: no tax to take 500 from, and the credit without
    # a child: 7.65% x (19,104 - 14,025) = 389 (row 14,000-14,050): 1,789.
    est = _estimate(_filer("single", _dependent(what, "2013-06-01", **HOME), born="1985-06-01"), 2025,
                    wages=14_000, federal_withholding=1_400)
    assert _figures(est) == (1_789, 7_428, 7_428) and _says(est, "household.dependents, relationship", "$1,789")
    est = _estimate(_filer("single", _child("2013-06-01", **HOME), born="1985-06-01"), 2025, wages=14_000,
                    federal_withholding=1_400)
    assert _figures(est) == (7_428,) * 3


def test_a_filer_without_a_birth_date_hears_what_a_parents_claim_would_do():
    # 2022, interest of 3,000 and nothing else. As a dependent: 3,000 - 1,150 = 1,850 at 186 (row 1,850-1,875); 700 above
    # 2,300 at 37% and 1,150 at 10% (row 1,150-1,175: 116) = 375.
    est = _estimate(_filer("single", born=None), 2022, interest=3_000)
    assert _figures(est) == (0, 0, 0)
    assert any("identity.claimed_as_dependent" in t and "owing about $375" in t for t in est.what_would_change_it)
    assert not _says(_estimate(_filer("single", born="1985-06-01"), 2022, interest=3_000), "claimed_as_dependent")
    # Nor somebody with a child: nobody claims that person in the usual case.
    assert not _says(_estimate(_filer("single", _child("2015-06-01", **HOME), born=None), 2022, interest=3_000),
                     "claimed_as_dependent")
    assert not _says(_estimate(_filer("single", born=None), 2022, wages=60_000, federal_withholding=9_000), "claimed_as_dependent")


def test_a_citizen_of_another_country_who_did_not_answer_the_first_question():
    # 30,000 of pay, 3,000 withheld. Resident: 14,250 at 1,475: 1,525. Nonresident: 30,000 at 3,365 (row 30,000-30,050): 365 owed.
    def citizen_of(country):
        me = _filer("single", me={"citizenship_country": country} if country else {})
        return me.model_copy(update={"identity": me.identity.model_copy(update={"us_person": None})})

    income = dict(wages=30_000, federal_withholding=3_000, **NO_TREATY)
    est = _estimate(citizen_of("China"), 2025, **income)
    assert (est.low, est.point) == (-365, 1_525) and est.federal_return == "undetermined"
    assert _says(est, "citizen of another country", "Record identity.us_person")
    for profile in (citizen_of("United States"), citizen_of("U.S.A."), citizen_of(None)):   # or no citizenship at all
        est = _estimate(profile, 2025, **income)
        assert _figures(est) == (1_525,) * 3 and est.federal_return == "undetermined"


# ── Form 8615 for 2019 ───────────────────────────────────────────────────────
@pytest.mark.parametrize("born, income, low, point", [
    # Instructions for Form 8615 (Rev. 01-2020), 2019 Line 7 Tax Computation Worksheet. Interest of 6,000 at 16: deduction 1,100,
    # taxable 4,900, of it 3,800 above 2,200 and 1,100 not. 10% up to 1,100 + 2,600 = 3,700: 370; 24% x 1,200 = 288: 658. The
    # filer's own rate: 493 (row 4,900-4,950).
    ("2003-06-01", dict(interest=6_000), -658, -493),
    # Interest of 20,000: taxable 18,900, 1,100 of it below. 370; 24% x 6,700 = 1,608; 35% x 3,450 = 1,207.50; 37% x 5,050 =
    # 1,868.50: 5,054. Own rate: 970 + 12% x 9,225 = 2,077.
    ("2003-06-01", dict(interest=20_000), -5_054, -2_077),
    # Qualified dividends of 6,000: 0% up to 1,100 + 2,650 = 3,750, then 15% x 1,150 = 172.50. Own rate: 0%.
    ("2003-06-01", dict(dividends=6_000, qualified_dividends=6_000), -173, 0),
])
def test_in_2019_a_young_persons_income_is_taxed_like_a_trusts(born, income, low, point):
    est = _estimate(_filer("single", born=born, me={"claimed_as_dependent": True}), 2019, **income)
    assert _figures(est) == (low, point, point)
    assert _says(est, "rates for estates and trusts", "You can choose your parents' rate")


# ── forms, employers, and the list of what would change the answer ───────────
def test_the_flat_tax_names_schedule_nec():
    me = _alien("Brazil", _stay("F-1", "2023-08-20"), days=_days(y2023=134, y2024=366, y2025=365))
    assert any("Schedule NEC" in f for f in _estimate(
        me, 2025, wages=20_000, federal_withholding=2_200, dividends=1_000, **NO_TREATY).roadmap.returns_and_forms)
    assert not any("Schedule NEC" in f for f in _estimate(
        me, 2025, wages=20_000, federal_withholding=2_200, **NO_TREATY).roadmap.returns_and_forms)


def test_two_forms_of_one_employer_can_be_two_peoples():
    # 7,440 + 6,820 = 14,260, less 6.2% of 176,100 = 10,918.20: 3,341.80.
    forms = [W2Facts(employer="Acme", box1=pay, box2=18_000, box3=pay, box4=tax, box5=pay, box6=pay * 145 // 10_000)
             for pay, tax in ((120_000, 7_440), (110_000, 6_820))]
    est = _estimate(_filer("married_filing_jointly", spouse=_spouse()), 2025, w2s=forms)
    assert _says(est, "$3,342 more Social Security tax", "Form 843", "income.spouse") and _amount(est, "excess_social_security") == 0
    est = _estimate(_filer("single"), 2025, w2s=forms)
    assert _says(est, "Acme withheld $3,342 more of your") and not _says(est, "If they belong to both of you")


def test_every_open_fact_of_the_range_is_in_the_list_of_changes():
    waiter = W2Facts(employer="Blue Diner", box1=38_000, box2=3_200, box3=26_000, box4=2_356, box5=38_000, box6=551, box7=12_000)
    est = _estimate(_filer("single"), 2025, w2s=[waiter])
    assert est.high > est.point and any("cash tips (box 7)" in text for text in est.what_would_change_it)
    est = _estimate(_filer("single", _AWAY, born="1985-06-01"), 2025, wages=50_000, federal_withholding=3_000)
    assert est.low < est.point and any("Form 8332" in text for text in est.what_would_change_it)
    me = _alien("Brazil", _stay("F-1", "2023-08-20"), days=_days(y2023=134, y2024=366, y2025=365))
    est = _estimate(me, 2025, wages=20_000, federal_withholding=2_200, interest=300, **NO_TREATY)
    assert est.high > est.point and any("bank_deposit_interest" in text for text in est.what_would_change_it)


# ── places where a wrong line of code went unnoticed ─────────────────────────
def test_the_age_of_a_spouse_without_income_counts_on_the_other_separate_return():
    # You are 70 and had no income; your spouse, 35, earned 50,000, 4,000 withheld. IRC 63(f)(1)(B): 15,750 + 1,600; 32,650 at
    # 1,192.50 + 12% x 20,750 = 3,682.50, so 3,683: 317. The other way round it is the same.
    for me, spouse, pay in (("1955-06-01", "1985-06-01", "spouse"), ("1985-06-01", "1955-06-01", "me")):
        job = dict(wages=50_000, federal_withholding=4_000)
        income = dict(spouse=IncomeSnapshot(**job)) if pay == "spouse" else dict(spouse=IncomeSnapshot(), **job)
        est = _estimate(_filer("married_filing_separately", born=me, spouse=_spouse(spouse)), 2025, **income)
        assert _figures(est) == (317,) * 3
    # With 200 withheld from the older one, that one files too, and the box is on that return: 34,250 at 3,875, so 125, and 200.
    est = _estimate(_filer("married_filing_separately", born="1985-06-01", spouse=_spouse("1955-06-01")), 2025,
                    wages=50_000, federal_withholding=4_000, spouse=IncomeSnapshot(federal_withholding=200))
    assert _figures(est) == (325,) * 3


@pytest.mark.parametrize("stays, days, high", [
    # A student from India can have the standard deduction and the credits (Pub. 519, chapter 5). 20,000 of pay, 2,000 withheld:
    # 165 owed. As such a student 4,250 at 428, covered by the credit, and 1,700 of it refunded: 3,700. It goes by the year in
    # which the studies began, and not for somebody who left before the year.
    ([_stay("F-1", "2025-08-15")], _days(y2023=0, y2024=0, y2025=130), 3_700),
    ([_stay("F-1", "2021-08-15", "2024-06-30")], _days(y2021=130, y2022=350, y2023=350, y2024=170, y2025=0), -165),
])
def test_a_student_from_india_is_one_in_the_year_itself(stays, days, high):
    me = _alien("India", *stays, days=days, children=[_child("2022-03-01", **HOME)])
    assert _figures(_estimate(me, 2025, wages=20_000, federal_withholding=2_000, **NO_TREATY)) == (-165, -165, high)


def test_the_limits_of_age_for_a_dependent():
    # A brother born on the same day is not younger (IRC 152(c)(3)(A)): no earned income credit, and 500 withheld back.
    brother = _dependent("brother", "2005-06-01", full_time_student=True, permanently_disabled=False, **HOME)
    est = _estimate(_filer("head_of_household", brother, born="2005-06-01", me={"claimed_as_dependent": False}), 2025,
                    wages=20_000, federal_withholding=500)
    assert _figures(est) == (500,) * 3
    # A child of 18 who lived with the other parent: 500 only with Form 8332. 14,250 at 1,475; 1,500 withheld.
    est = _estimate(_filer("single", _dependent("child", "2007-03-01", lived_with_you=False), born="1980-06-01"), 2025,
                    wages=30_000, federal_withholding=1_500)
    assert _figures(est) == (25, 525, 525)


def test_a_nonresident_is_not_asked_who_can_claim_them():
    # IRC 152(b)(3): a nonresident is nobody's dependent. 20,000 less 900 of student loan interest: 19,100 at 2,057.
    me = _alien("Brazil", _stay("F-1", "2023-08-20"), days=_days(y2023=134, y2024=340, y2025=350), born="2004-06-01")
    est = _estimate(me, 2025, wages=20_000, federal_withholding=2_000, student_loan_interest_paid=900, **NO_TREATY)
    assert _figures(est) == (-57,) * 3 and not _says(est, "claimed_as_dependent")


def test_words_that_go_to_the_right_people_only():
    # One status in the answer: its name is not repeated behind the figure for the tips.
    waiter = W2Facts(employer="Blue Diner", box1=38_000, box2=3_200, box3=26_000, box4=2_356, box5=38_000, box6=551, box7=12_000)
    est = _estimate(_filer("single"), 2025, w2s=[waiter])
    assert not _says(est, "cash tips", "(single)")
    # Somebody whom others can claim has no dependents, and is not asked for any.
    est = _estimate(_filer(None, born="2005-06-01", me={"claimed_as_dependent": True}), 2025, wages=9_000, federal_withholding=400)
    assert _figures(est) == (400,) * 3 and not _says(est, "your dependents, if you have any")
    # Below the poverty line without advance payments: no word about advance payments that count as justified.
    est = _estimate(_filer("single", born="1985-06-01"), 2025, wages=12_000, aca_premiums=6_000, aca_slcsp=6_500,
                    federal_withholding=0)
    assert _says(est, "you had no advance payments") and not _says(est, "when the Marketplace granted the advance payments")
    # A single dollar of dividends is an amount too, for somebody who left for good in June.
    me = _alien("Germany", _stay("L-1", "2021-03-10", "2025-06-30"), days=_days(y2021=290, y2022=350, y2023=350, y2024=350, y2025=181))
    assert _says(_estimate(me, 2025, wages=60_000, federal_withholding=9_500, dividends=1), "after you left", "dividends at a flat")
    # A gift is spoken of only where one was entered.
    gift = dict(wages=60_000, federal_withholding=6_000)
    assert _says(_estimate(_filer("single"), 2026, charitable_cash_nonitemizer=300, **gift), "charitable")
    assert not _says(_estimate(_filer("single"), 2026, **gift), "charitable")
