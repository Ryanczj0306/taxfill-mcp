"""What the last check of the corrected estimate_refund found (2026-12-25).

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50."""
from __future__ import annotations

import pytest
from test_estimate_checked_dec25 import NO_TREATY, _alien, _alien_spouse, _days, _stay
from test_estimate_facts_dec23 import _amount, _ans, _child, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.estimate import IncomeSnapshot
from taxfill_core.schemas.profile import ResidencyFacts

# ── the couple does not make the choice, and there is a home for a child ─────
def _abroad():
    """Never in the U.S.: a nonresident without any visa history."""
    return _alien_spouse(days=_days(y2022=0, y2023=0, y2024=0, y2025=0))


def _arrived():
    """In H-4 status since March 2025: a nonresident for the first two months."""
    return _alien_spouse(_stay("H-4", "2025-03-01"), days=_days(y2023=0, y2024=0, y2025=306))


def _choice(answer, spouse, *children, **household):
    profile = _filer(household.pop("status", None), *children or [_child("2018-05-05", lived_with_you=True)], spouse=spouse,
                     marital_status="married", **household)
    return profile if answer is None else profile.model_copy(
        update={"residency_facts": ResidencyFacts(section_6013_election=_ans(answer))})


@pytest.mark.parametrize("spouse", [_abroad, _arrived])
@pytest.mark.parametrize("wages, withheld, head, separate", [
    # 2025. Head of household: 90,000 - 23,625 = 66,375 (row 66,350-66,400): 1,700 + 5,742 + 22% x 1,525 = 7,778. Separately
    # 74,250 (row 74,250-74,300): 5,578.50 + 22% x 25,800 = 11,255. The child brings 2,200 on either.
    (90_000, 9_000, 3_422, -55),
    # 36,375 (row 36,350-36,400): 1,700 + 12% x 19,375 = 4,025. Separately 44,250: 1,192.50 + 12% x 32,350 = 5,075.
    (60_000, 6_000, 4_175, 3_125),
])
def test_declining_the_choice_does_not_lower_the_estimate_of_a_head_of_household(spouse, wages, withheld, head, separate):
    # Pub. 501 (2025), Nonresident alien spouse: "You are considered unmarried for head of household purposes if your spouse was
    # a nonresident alien at any time during the year and you don't choose to treat your nonresident spouse as a resident alien."
    income = dict(wages=wages, federal_withholding=withheld)
    for answer in (None, False):
        est = _estimate(_choice(answer, spouse(), hoh_qualifying_person=True), 2025, **income)
        assert (est.point, est.filing_status_used) == (head, "head_of_household")
        assert {c.status: c.bottom_line for c in est.comparison.candidates}["married_filing_separately"] == separate
    assert est.low <= separate and est.high == head and not _says(est, "joint return gives")
    assert "married_filing_jointly" not in {c.status for c in est.comparison.candidates}


def test_after_a_decline_a_spouse_of_unknown_residency_is_the_nonresident_for_your_status_too():
    # The spouse's 5,000 of pay on a Form 1040-NR (row 5,000-5,050): 503 owed. With head of household 4,175 - 503 = 3,672; the
    # separate return, 3,125 - 503 = 2,622, stays the low end.
    income = dict(wages=60_000, federal_withholding=6_000, spouse=IncomeSnapshot(wages=5_000))
    est = _estimate(_choice(False, _alien_spouse(), hoh_qualifying_person=True), 2025, **income)
    assert (est.low, est.point, est.filing_status_used) == (2_622, 3_672, "head_of_household")
    assert _says(est, "If your spouse is in fact a U.S. resident")


def test_the_same_where_nobody_recorded_your_own_status():
    # The estimate is that of a citizen or resident, so the declined choice makes the spouse the nonresident. 75,000 - 23,625 =
    # 51,375: 1,700 + 12% x 34,375 = 5,825 less 2,200, of 7,000 withheld. Separately 59,250: 5,578.50 + 22% x 10,800 = 7,955.
    for spouse in (_alien_spouse(), _abroad()):
        profile = _choice(False, spouse, hoh_qualifying_person=True)
        profile = profile.model_copy(update={"identity": profile.identity.model_copy(update={"us_person": None})})
        est = _estimate(profile, 2025, wages=75_000, federal_withholding=7_000)
        assert (est.point, est.filing_status_used) == (3_375, "head_of_household")
        assert {c.status: c.bottom_line for c in est.comparison.candidates}["married_filing_separately"] == 1_245
        assert _says(est, "identity.us_person", "This is the result of a citizen or resident")


@pytest.mark.parametrize("facts, status", [
    ({}, "married_filing_separately"), ({"hoh_qualifying_person": False}, "married_filing_separately"),
    ({"hoh_qualifying_person": True, "status": "married_filing_separately"}, "married_filing_separately"),
])
def test_without_the_home_or_with_a_confirmed_separate_return_that_return_stays(facts, status):
    est = _estimate(_choice(False, _abroad(), **facts), 2025, wages=60_000, federal_withholding=6_000)
    assert (est.point, est.filing_status_used) == (3_125, status)


# ── a Form W-2 without box 5: what its other boxes show ──────────────────────
def _w2(employer, box1, box2, deferred=0, code="D", **boxes):
    return dict(employer=employer, box1=box1, box2=box2, **boxes) | (
        {"box12": [dict(code=code, amount=deferred)]} if deferred else {})


def _joint():
    return _filer("married_filing_jointly", spouse=_spouse(), marital_status="married")


ASKS = "nter box 5 of every form (w2s)"


@pytest.mark.parametrize("deferred, boxes, tax", [
    # Medicare wages are 163,500 and 153,500: 0.9% x (317,000 - 250,000) = 603. Box 12 shows it, or box 3, or both.
    (23_500, (dict(box3=163_500), dict(box3=153_500)), 603), (23_500, ({}, {}), 603),
    (0, (dict(box3=163_500), dict(box3=153_500)), 603), (23_500, (dict(box5=163_500), dict(box5=153_500)), 603),
    # Nothing shows more than box 1: 0.9% x 20,000.
    (0, ({}, {}), 180),
])
def test_the_medicare_wages_of_a_couple_include_what_went_into_a_401k(deferred, boxes, tax):
    # Instructions for Form 8959 (2025), line 1 (box 5 of all forms, both spouses); IRC 3121(v)(1)(A). 2025: 238,500 at 35,302 +
    # 24% x 31,800 = 42,934, of 44,000 withheld.
    mine, theirs = (_w2(name, pay, 22_000, deferred, **more) for name, pay, more in zip(
        ("First Test Co", "Second Test Co"), (140_000, 130_000), boxes))
    est = _estimate(_joint(), 2025, w2s=[mine], spouse=IncomeSnapshot(w2s=[theirs]))
    assert est.point == 44_000 - 42_934 - tax == -_amount(est, "additional_medicare_tax") + 1_066
    assert _says(est, ASKS) == ("box5" not in boxes[0])
    assert _says(est, "the pay that the other boxes show") == (tax == 603 and "box5" not in boxes[0])


def test_one_form_of_a_couple_with_a_deferral_in_2024():
    # 240,800 at 34,337 + 24% x 39,750 = 43,877, of 45,000 withheld. 0.9% x (150,000 + 130,000 - 250,000) = 270.
    mine = _w2("First Test Co", 140_000, 23_000, 10_000, box3=150_000, box4=9_300)
    theirs = _w2("Second Test Co", 130_000, 22_000, box3=130_000, box4=8_060, box5=130_000, box6=1_885)
    est = _estimate(_joint(), 2024, w2s=[mine], spouse=IncomeSnapshot(w2s=[theirs]))
    assert est.point == 853 and _amount(est, "additional_medicare_tax") == 270 and _says(est, ASKS)


@pytest.mark.parametrize("code, tax", [
    *((code, 225) for code in ("D", "E", "F", "G", "S", "d")),   # 0.9% x (225,000 - 200,000)
    *((code, 45) for code in ("AA", "BB", "EE", "H", "W", "DD")),   # in box 1 already, or no pay for either tax
])
def test_two_jobs_of_one_person_and_every_code_of_a_deferral(code, tax):
    # 189,250 at 17,651 + 24% x 85,900 = 38,267, of 36,900 withheld. The 6.2% of both jobs comes back at the high end only.
    forms = [_w2("First Test Co", 110_000, 19_800, 20_000, code), _w2("Second Test Co", 95_000, 17_100)]
    est = _estimate(_filer("single"), 2025, w2s=forms)
    assert est.low == est.point == 36_900 - 38_267 - tax and _amount(est, "additional_medicare_tax") == tax


def test_a_deferral_above_200_000_at_one_employer_adds_no_tax():
    # 194,250 at 17,651 + 24% x 90,900 = 39,467, of 40,000 withheld: 533 back, because the employer withholds what is owed above
    # 200,000. Without boxes 5 and 6 the pay above 200,000 is therefore not counted at all.
    form = _w2("First Test Co", 210_000, 40_000, 23_000)
    est = _estimate(_filer("single"), 2025, w2s=[form])
    assert _figures(est) == (533,) * 3 and _says(est, ASKS, "the employer itself withholds")
    assert _figures(_estimate(_filer("single"), 2025, w2s=[form | dict(box5=233_000, box6=3_675.50)])) == (533,) * 3
    # A couple: 208,500 at 35,302 + 24% x 1,800 = 35,734, of 43,200 withheld. Owed 0.9% x 13,000 = 117, withheld 0.9% x 63,000 =
    # 567: the 450 that come back are the high end.
    est = _estimate(_joint(), 2025, w2s=[_w2("First Test Co", 240_000, 43_200, 23_000)], spouse=IncomeSnapshot())
    assert (est.point, est.high) == (7_466, 7_466 + 450)


def test_what_an_employer_withheld_above_200_000_is_not_owed_again_beside_other_forms():
    # A couple of 2025: 315,500 at 35,302 + 24% x 108,800 = 61,414, of 67,000 withheld. Medicare wages 223,000 and 144,000: owed
    # 0.9% x (367,000 - 250,000) = 1,053, of which the first employer withheld 0.9% x 23,000 = 207 (IRC 3102(f)(1)). 5,586 - 846.
    first = _w2("First Test Co", 223_000, 45_000, box3=176_100, box4=10_918.20)
    second = _w2("Second Test Co", 124_000, 22_000, 20_000, box3=144_000, box4=8_928)
    full = [first | dict(box5=223_000, box6=3_440.50), second | dict(box5=144_000, box6=2_088)]
    for mine, theirs in ([first, second], full):
        est = _estimate(_joint(), 2025, w2s=[mine], spouse=IncomeSnapshot(w2s=[theirs]))
        assert _figures(est) == (4_740,) * 3
        assert _says(est, "What one form shows above $200,000 is not counted") == (mine is first)


def test_the_right_total_of_box_5_is_taken():
    # Box 5 has the 23,500 that went into a 401(k): 190,500 + 23,500 (IRC 3121(v)(1)(A)). 174,750 at 17,651 + 24% x 71,400 = 34,787.
    form = _w2("Test Co", 190_500, 40_000, 23_500)
    for typed in ({}, dict(medicare_wages=214_000)):
        assert _figures(_estimate(_filer("single"), 2025, w2s=[form], **typed)) == (5_213,) * 3
    with pytest.raises(ValueError, match="medicare_wages 240000 vs the W-2s' 214000"):
        IncomeSnapshot(w2s=[form], medicare_wages=240_000)


def test_boxes_3_and_7_that_show_less_are_in_the_range():
    # 234,250 at 40,199 + 32% x 36,950 = 52,023, of 55,000 withheld. On box 1 0.9% x 50,000 = 450, on boxes 3 and 7 0.9% x 30,000.
    forms = [_w2("Test Co", 150_000, 33_000, box3=130_000, box7=10_000), _w2("Test Co", 100_000, 22_000, box3=90_000)]
    est = _estimate(_filer("single"), 2025, w2s=forms)
    assert _figures(est) == (2_527, 2_527, 2_707) and _says(est, "Boxes 3 and 7 of a Form W-2 show less pay", "$180 higher")
    # At the wage base of 176,100 they say nothing about the pay above it, and with box 5 there is nothing to ask.
    est = _estimate(_filer("single"), 2025, w2s=[_w2("Test Co", 210_000, 40_000, box3=176_100, box4=10_918.20)])
    assert not _says(est, "show less pay")
    est = _estimate(_filer("single"), 2025, w2s=[f | dict(box5=f["box1"]) for f in forms])
    assert _figures(est) == (2_527,) * 3 and not _says(est, "show less pay")


def test_the_totals_without_forms():
    # 205,000 of pay as above; boxes 3 and 7 together show 225,000, so box 5 is no less.
    pay = dict(wages=205_000, federal_withholding=36_900)
    assert _amount(_estimate(_filer("single"), 2025, **pay, ss_wages=225_000), "additional_medicare_tax") == 225
    assert _amount(_estimate(_filer("single"), 2025, **pay), "additional_medicare_tax") == 45
    # Of a couple each has their own stand-in: 140,000 + 153,500 = 293,500.
    joint = IncomeSnapshot(wages=140_000, spouse=IncomeSnapshot(wages=130_000, ss_wages=153_500)).combined_with_spouse()
    assert joint.medicare_pay == 293_500
    # A total typed with box 1 in place of the missing box is taken as before.
    forms = [_w2("Test Co", 110_000, 19_800, 20_000)]
    for total in (110_000, 130_000):
        snap = IncomeSnapshot(w2s=forms, medicare_wages=total, ss_wages=total)
        assert (snap.medicare_wages, snap.ss_wages) == (130_000, 130_000)
    with pytest.raises(ValueError, match="disagree"):
        IncomeSnapshot(w2s=forms, medicare_wages=120_000)


def test_a_deferral_takes_up_the_wage_base_of_a_profit():
    # Social Security wages 140,000 + 23,500. 12.4% x (176,100 - 163,500) = 1,562.40, and 2.9% x 46,175 = 1,339.08.
    form = _w2("Test Co", 140_000, 25_000, 23_500)
    for more in ({}, dict(box3=163_500, box5=163_500)):
        est = _estimate(_filer("single"), 2025, w2s=[form | more], self_employment_net=50_000)
        assert _amount(est, "se_tax") == 2_901
        assert _says(est, "box 1 stood in for them, with the deferrals of box 12") == (not more)


# ── the family of an exchange visitor is asked about the visitor's program ───
@pytest.mark.parametrize("bare, holder, own", [("J-2", "J-1", "J-2"), ("j2 dependent", "J-1", "J-2"), ("Q-3", "Q-2", "Q-3")])
def test_a_family_member_is_not_asked_for_a_status_they_never_had(bare, holder, own):
    # Pub. 519 (2025), Teachers and trainees: "Also included are immediate family members of exempt teachers and trainees." In the
    # third calendar year a teacher's days count: 14,250 at 1,475, of 2,000 withheld. A student's do not: 30,000 at 3,365.
    income, days = dict(wages=30_000, federal_withholding=2_000, **NO_TREATY), _days(y2023=139, y2024=366, y2025=365)

    def of(status):
        return _estimate(_alien("Japan", _stay(status, "2023-08-15"), days=days), 2025, **income)

    est = of(bare)
    assert (est.low, est.high) == (-1_365, 525)
    asked = f"whether the {holder} holder through whom you have {own} status was a student or a teacher, researcher or trainee"
    assert _says(est, asked, f"'{own} student' or '{own} researcher'") and not _says(est, "'J-1 student'")
    assert _says(est, "DS-2019") == (own == "J-2")
    # Both examples are read, and settle the year.
    assert _figures(of(f"{own} researcher")) == (525,) * 3 and _figures(of(f"{own} student")) == (-1_365,) * 3


def test_the_same_for_a_spouse_and_the_exchange_visitor_is_asked_as_before():
    days = dict(y2023=139, y2024=366, y2025=365)
    est = _estimate(_choice(None, _alien_spouse(_stay("J-2", "2023-08-15"), days=_days(**days))), 2025, wages=60_000)
    assert _says(est, "whether the J-1 holder through whom the spouse has J-2 status was a student", "in the spouse's J-2 status")
    est = _estimate(_choice(None, _alien_spouse(_stay("J-1", "2023-08-15"), days=_days(**days))), 2025, wages=60_000)
    assert _says(est, "whether the spouse's J-1 status was that of a student", "'J-1 student' or 'J-1 researcher'")


# ── a number that is not recorded may exist ──────────────────────────────────
def test_a_spouse_without_a_recorded_number_is_not_sent_for_an_itin():
    # Pub. 519 (2025), Frequently Asked Questions: "If your spouse does not have and is not eligible to get an SSN, they must apply
    # for an individual taxpayer identification number (ITIN)." A J-1 student with a job here has a Social Security number.
    def spouse(**facts):
        return _alien_spouse(_stay("J-1 student", "2024-08-15"), days=_days(y2023=0, y2024=139, y2025=365), **facts)

    record = "No SSN or ITIN is recorded for your spouse. If your spouse has one, record it (household.spouse.tax_id)."
    only = "Only a spouse who has neither and cannot get an SSN applies for an ITIN"
    income = dict(wages=60_000, federal_withholding=6_000, spouse=IncomeSnapshot(wages=12_000, federal_withholding=800))
    nonresident = _alien("Japan", _stay("F-1", "2024-08-15"), days=_days(y2023=0, y2024=139, y2025=365), status=None,
                         spouse=_alien_spouse(), marital_status="married")
    # No answer on the choice, the choice made, and a nonresident whose spouse's residency is not recorded.
    for profile in (_choice(None, spouse()), _choice(True, spouse()), nonresident):
        est = _estimate(profile, 2025, **income)
        assert _says(est, record, only, "Form W-7")
        assert not _says(est, "requires applying for an ITIN") and not _says(est, "has no SSN/ITIN")
    assert not _says(_estimate(_choice(None, spouse(tax_id="123-45-6780")), 2025, **income), record)
