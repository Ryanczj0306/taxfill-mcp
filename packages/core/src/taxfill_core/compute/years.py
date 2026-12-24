"""The tax years the calculator works for: one list.

``RETURN_YEARS``: the year's law, forms and instructions are final here, so its figures are those of a return that can be
sent. Only such a year is read from a filed return and compared (read_return.py, checkup.py). ``ESTIMATE_YEARS``: some of
it is a draft or not posted yet, or the year is not over; the same rules work it and every figure is an estimate. A year
moves from the second list to the first when the IRS has posted the rest.

A new year needs its form packs, its ``knowledge/federal/<year>.yaml`` with ``return_sources``, its column in lines.py, and
hand-worked cases (ADR-0003)."""
__all__ = ["ESTIMATE_YEARS", "RETURN_YEARS", "corrected"]

RETURN_YEARS = (2025,)
ESTIMATE_YEARS = (2026,)
_KEPT = (2025,)


def corrected(year: int) -> bool:
    """Whether a year has the corrections that would move answers already given for 2025: the last row of the EIC Table
    (shared.earned_income_credit), the cents of two excesses of Social Security tax (shared.excess_social_security), a couple's
    main home (scopes/resident_common.py) and deductions beside a negative income (deductions._itemize). The texts of 2025 say
    the same, so with ``_KEPT`` empty this function can go."""
    return year not in _KEPT
