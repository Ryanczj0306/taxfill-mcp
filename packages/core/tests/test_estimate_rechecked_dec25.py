"""What the check of the corrections of December 24 and 25 to estimate_refund still found (2026-12-25).

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_facts_dec23 import US, _child, _estimate, _figures, _filer, _says, _spouse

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
