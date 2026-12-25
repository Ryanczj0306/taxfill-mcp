"""What the check of the corrections of December 24 and 25 to estimate_refund still found (2026-12-25).

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50."""
from __future__ import annotations

import pytest
from test_estimate_facts_dec23 import _child, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.estimate import IncomeSnapshot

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
