"""What the last check of the corrected estimate_refund found (2026-12-25).

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50."""
from __future__ import annotations

import pytest
from test_estimate_checked_dec25 import _alien_spouse, _days, _stay
from test_estimate_facts_dec23 import _ans, _child, _estimate, _filer, _says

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


@pytest.mark.parametrize("facts, status", [
    ({}, "married_filing_separately"), ({"hoh_qualifying_person": False}, "married_filing_separately"),
    ({"hoh_qualifying_person": True, "status": "married_filing_separately"}, "married_filing_separately"),
])
def test_without_the_home_or_with_a_confirmed_separate_return_that_return_stays(facts, status):
    est = _estimate(_choice(False, _abroad(), **facts), 2025, wages=60_000, federal_withholding=6_000)
    assert (est.point, est.filing_status_used) == (3_125, status)
