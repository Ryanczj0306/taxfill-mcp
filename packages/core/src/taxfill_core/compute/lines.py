"""The lines whose number is another one on another year's form, by name.

A part writes a moved line by its name here ("total_tax") and every other line by its printed number ("16").
:class:`~taxfill_core.compute.sheet.Sheet` puts the year's number in its place, in the recorded inputs too. A name is made
of words, so it is never taken for a number.

A row has one number for each year from 2025 on, and the last one goes on holding; a year whose form moves the line again
adds a number. None: that year's form has no such line (``Sheet.prints``). A sum that only some years print is worked by
``Sheet.derive`` on the way to the line that reads it. A part whose layout changed, and not only its numbers, writes the
lines of the new layout by their numbers behind that question.

Compared with the form packs, and with ``form_lines`` in the year's knowledge, by test_compute_lines.py. Read off the
faces 2026-12-23: Forms 1040, 1040-NR and 8959, Schedules 1-A and 2 (2025 and 2026); Schedule A and Schedule A
(Form 1040-NR) (2025, and the drafts for 2026)."""
from __future__ import annotations

import re

__all__ = ["LINES", "STEPS", "count_lines", "form_of", "not_every_year", "printed"]

_FIRST = 2025
_COPY = re.compile(r"^(f[0-9]+)_[0-9]{1,2}$")  # f8949_2; sched_2 is a form of its own


def _part(part: str, names: tuple[str, ...], *years: str) -> dict[str, tuple[str, ...]]:
    return {f"{part}_{name}": tuple(row) for name, *row in zip(names, *(y.split() for y in years), strict=True)}


STEPS = ("total", "capped", "income", "threshold", "over", "thousands", "cut", "left")  # Schedule 1-A Parts II, III, IV
_BOTH = {  # Forms 1040 and 1040-NR
    "total_tax": ("24", "24a"),
    "tax_with_land_sale": (None, "24c"),   # and an instalment of Form 1062, line 24b
    "credits": ("32", "32a"),              # refundable credits and Schedule 3's payments
    "credits_held_back": (None, "32b"),    # from Schedule 3-A
    "credits_paid": (None, "32c"),
}
LINES: dict[str, dict[str, tuple[str | None, ...]]] = {
    "f1040": {
        **_BOTH,
        "gifts": (None, "12f"),            # gifts of money without itemizing
        "schedule_1a": ("13b", "13a"),
        "business_income": ("13a", "13b"),  # Form 8995
        "child_credit_income": ("11a", "11b"),  # the line Schedule 8812 line 1 names; both are the adjusted gross income
    },
    "f1040nr": {
        **_BOTH,
        "deduction": ("12", "12a"),        # Schedule A (Form 1040-NR), or the standard deduction of a student from India
        "gifts": (None, "12b"),
        "schedule_1a": ("13c", "13a"),
        "child_credit_income": ("11a", "11b"),
    },
    "sched_1a": {
        **_part("tips", STEPS, "6 7 8 9 10 11 12 13", "8 9 10 11 12 13 14 15"),
        **_part("overtime", STEPS, "14c 15 16 17 18 19 20 21", "20 21 22 23 24 25 26 27"),
        **_part("car", STEPS, "23 24 25 26 27 28 29 30", "29 30 31 32 33 34 35 36"),
        **_part("seniors", ("income", "threshold", "over", "cut", "each", "you", "spouse", "left"),
                "31 32 33 34 35 36a 36b 37", "37 38 39 40 41 42a 42b 43"),
        "car_first": ("22a.iii", "28a.iii"),  # the interest of the first vehicle
        "total": ("38", "44"),
    },
    "sched_2": {
        "medicare_on_wages": ("11", "17b"),    # Additional Medicare Tax. From 2026 on line 11 has only that of self-employment
        "net_investment": ("12", "6"),
        "uncollected": ("13", "17c"),          # Social Security and Medicare tax, Form W-2 box 12, codes A, B, M and N
        "nec": ("17o", "13o"),                 # Schedule NEC beside a Form 1040, in a year with a change of status
        "other_additional": ("18", "14"),      # and the other lines of its list
        "income_taxes": (None, "15"),          # Section A
        "taxes_on_pay": (None, "17d"),
        "employment_taxes": (None, "20"),      # Section B, which the refundable credits do not offset: Schedule 3-A line 4
    },
    "f8959": {"for_schedule_2": ("18", "12")},  # of wages; the total of all three parts until 2025
    "sched_a": {"gifts": ("14", "15"), "total": ("17", "18")},
    "sched_a_nr": {"gifts": ("5", "6"), "total": ("8", "9")},
}
_COUNTS = {  # "Divide line 12 by $1,000", "Number of qualifying children", and the children behind "x $1,700"
    "sched_1a": ("tips_thousands", "overtime_thousands", "car_thousands"),
    "sched_8812": ("4", "6", "16b.num_children"),
}


def form_of(form: str) -> str:
    """``f8949_2`` is the second copy of a form that is filed more than once."""
    return _COPY.sub(r"\1", form)


def printed(form: str, name: str, year: int) -> str | None:
    """The number on the year's form. Any name that has no row is the number itself."""
    row = LINES.get(form_of(form), {}).get(name)
    return name if row is None else row[min(year - _FIRST, len(row) - 1)]


def count_lines(form: str, year: int) -> frozenset[str]:
    """Boxes among the money lines that hold a count, of children or of steps of $1,000, and no dollars. Of 2025 it is
    ``read_return.COUNT_LINES``."""
    return frozenset(n for name in _COUNTS.get(form_of(form), ()) if (n := printed(form, name, year)))


def not_every_year(form: str, year: int) -> frozenset[str]:
    """The numbers of the lines that the year's form has and another year's has not."""
    return frozenset(n for name, row in LINES.get(form_of(form), {}).items() if None in row and (n := printed(form, name, year)))
