"""What two independent checks of estimate_refund found (2026-12-24): residents, and the estimate beside the calculator.

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50, the EIC Table the credit at the
middle of each row of $50."""
from __future__ import annotations

import pytest
from test_estimate_facts_dec23 import _amount, _child, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.estimate import W2Facts


def _w2(pay, withheld=0, *, box6=None, box5=None, employer="Mill"):
    """A Form W-2 with 1.45% in box 6, unless the test gives another amount."""
    box5 = pay if box5 is None else box5
    return W2Facts(employer=employer, box1=pay, box2=withheld, box3=min(box5, 100_000), box4=min(box5, 100_000) * 62 / 1000,
                   box5=box5, box6=round(box5 * 0.0145, 2) if box6 is None else box6)


def _forms(est):
    return " ".join(est.roadmap.returns_and_forms)


# ── Form 8959: the credit for Medicare tax withheld above 1.45% ──────────────
@pytest.mark.parametrize("year, status, pay, withheld, box6, tax, extra, refund", [
    # Form 8959 (2019), lines 19 to 22: 3,605 - 1.45% x 230,000 (3,335) = 270. 230,000 - 12,200 = 217,800: 46,628.50 + 35% x
    # 13,700 = 51,423.50. The additional tax: 0.9% x 30,000 = 270.
    (2019, "single", 230_000, 48_000, 3_605, 51_424, 270, -3_424),
    # 2020, a couple under its $250,000: no additional tax, but one employer withheld 0.9% of 10,000 = 90. 210,000 - 24,800 =
    # 185,200: 29,211 + 24% x 14,150 = 32,607.
    (2020, "married_filing_jointly", 210_000, 30_000, 3_135, 32_607, 0, -2_517),
    # 2022: 4,075 - 3,625 = 450. 250,000 - 12,950 = 237,050: 49,335.50 + 35% x 21,100 = 56,720.50. 0.9% x 50,000 = 450.
    (2022, "single", 250_000, 50_000, 4_075, 56_721, 450, -6_721),
])
def test_medicare_tax_withheld_above_the_regular_rate_is_credited_in_every_year(
    year, status, pay, withheld, box6, tax, extra, refund,
):
    spouse = _spouse() if status.startswith("married") else None
    est = _estimate(_filer(status, spouse=spouse), year, w2s=[_w2(pay, withheld, box6=box6)])
    assert _figures(est) == (refund,) * 3
    assert _amount(est, "income_tax") == tax and _amount(est, "additional_medicare_tax") == extra
    assert not _says(est, "Medicare", "NOT ESTIMATED")


def test_the_child_tax_credit_and_the_medicare_credit_of_2021():
    # Head of household, a child of 9, one job: 232,000 - 18,800 = 213,200: 46,385 + 35% x 3,800 = 47,715. Schedule 8812: the
    # $2,000 credit less 5% of 32,000 is 400. Form 8959: 0.9% x 32,000 = 288 of tax and 288 withheld (3,652 - 3,364).
    est = _estimate(_filer("head_of_household", _child("2012-02-02", lived_with_you=True)), 2021,
                    w2s=[_w2(232_000, 45_000, box6=3_652)])
    assert _figures(est) == (-2_315,) * 3
