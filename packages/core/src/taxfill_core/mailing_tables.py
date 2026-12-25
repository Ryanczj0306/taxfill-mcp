"""Where-to-file tables of Form 4868, Form 1040-ES and Form 1040-ES (NR), tax years 2023 to 2026.

Each table was read on 2026-12-23 from the form of its own year at irs.gov/pub/irs-prior, by text and by picture: Form
4868 on page 4, Form 1040-ES on page 5 (2026: page 7), Form 1040-ES (NR) on page 3 (2026: page 5). A year without an
entry here was not read: ``file_and_pay`` then gives no address and says where the year's own form prints it. The tables
change from year to year (California's 1040-ES box was in Cincinnati until 2025 and is in Charlotte for 2026), so none
is ever carried to another year.
"""
from __future__ import annotations

from typing import NamedTuple

__all__ = ["ES_FORMS", "ES_NR_FORMS", "F4868_FORMS", "EstimatedTaxForm", "ExtensionForm", "place"]


def _states(names: str) -> tuple[str, ...]:
    return tuple(n.strip() for n in names.split(","))


_FOREIGN_NAMES = frozenset({
    "pr", "puerto rico", "as", "american samoa", "aa", "ae", "ap", "apo", "fpo", "apo/fpo", "foreign",
    "foreign country", "a foreign country", "foreign address", "abroad",
})
_GUAM_VI_NAMES = frozenset({"gu", "guam", "vi", "usvi", "u.s. virgin islands", "us virgin islands", "virgin islands"})


def place(state: str) -> str:
    """'foreign' for a place the tables' foreign row names, 'guam_vi' for Guam and the U.S. Virgin Islands (their row
    depends on bona fide residence), 'state' for everything else."""
    name = " ".join(state.split()).casefold()
    return "foreign" if name in _FOREIGN_NAMES else "guam_vi" if name in _GUAM_VI_NAMES else "state"


# ── Form 4868 ─────────────────────────────────────────────────────────────────


class _Pair(NamedTuple):
    with_payment: str
    no_payment: str


class ExtensionForm(NamedTuple):
    states: dict[str, _Pair]
    foreign: _Pair          # the "A foreign country, American Samoa, or Puerto Rico, ..." row
    estate_nr: _Pair        # "All foreign estate and trust Form 1040-NR filers"
    nr: _Pair               # "All other Form 1040-NR and 1040-SS filers"
    due: str                # when it is due, as page 2 prints it
    june: str               # the later date for people abroad and for Form 1040-NR without wages
    october: str
    checks_printed: bool    # page 3 has "Pay by Check or Money Order" (the 2025 and 2026 forms do not)


_CHARLOTTE_1302 = "Internal Revenue Service, P.O. Box 1302, Charlotte, NC 28201-1302"
_CHARLOTTE_1303 = "Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303"
_LOUISVILLE_4868 = "Internal Revenue Service, P.O. Box 931300, Louisville, KY 40293-1300"
_CINCINNATI_4868 = "Internal Revenue Service, P.O. Box 802503, Cincinnati, OH 45280-2503"
_CENTER = "Department of the Treasury, Internal Revenue Service Center, "
_AUSTIN = _CENTER + "Austin, TX 73301-0045"
_AUSTIN_0215 = _CENTER + "Austin, TX 73301-0215"
_KANSAS_CITY = _CENTER + "Kansas City, MO 64999-0045"
_OGDEN = _CENTER + "Ogden, UT 84201-0045"

_SOUTH = _states("Alabama, Florida, Georgia, Louisiana, Mississippi, North Carolina, South Carolina, Tennessee, Texas")
_WEST = _states(
    "Alaska, California, Colorado, Hawaii, Idaho, Kansas, Michigan, Montana, Nebraska, Nevada, North Dakota, Ohio, "
    "Oregon, South Dakota, Utah, Washington, Wyoming")
_NORTHEAST = _states(
    "Connecticut, Delaware, District of Columbia, Illinois, Indiana, Iowa, Kentucky, Maine, Maryland, Massachusetts, "
    "Minnesota, Missouri, New Hampshire, New Jersey, New York, Rhode Island, Vermont, Virginia, West Virginia, "
    "Wisconsin")

# The 2023 and the 2024 form print the same state rows; so do the 2025 and the 2026 form.
_F4868_2023_2024 = {
    **dict.fromkeys(_SOUTH, _Pair(_CHARLOTTE_1302, _AUSTIN)),
    **dict.fromkeys(("Arizona", "New Mexico"), _Pair(_CINCINNATI_4868, _AUSTIN)),
    **dict.fromkeys(_NORTHEAST, _Pair(_LOUISVILLE_4868, _KANSAS_CITY)),
    **dict.fromkeys(_WEST, _Pair(_CINCINNATI_4868, _OGDEN)),
    **dict.fromkeys(("Arkansas", "Oklahoma"), _Pair(_LOUISVILLE_4868, _AUSTIN)),
    "Pennsylvania": _Pair(_CINCINNATI_4868, _KANSAS_CITY),
}
_F4868_2025_2026 = {
    **dict.fromkeys(_SOUTH, _Pair(_CHARLOTTE_1302, _AUSTIN)),
    **dict.fromkeys(("Arizona", "Arkansas", "New Mexico", "Oklahoma"), _Pair(_LOUISVILLE_4868, _AUSTIN)),
    **dict.fromkeys((*_NORTHEAST, "Pennsylvania"), _Pair(_LOUISVILLE_4868, _KANSAS_CITY)),
    **dict.fromkeys(_WEST, _Pair(_LOUISVILLE_4868, _OGDEN)),
}
_USA_1303 = _Pair(_CHARLOTTE_1303 + " USA", _AUSTIN_0215 + " USA")
_ESTATE_NR = _Pair(_CHARLOTTE_1303 + " USA", _KANSAS_CITY + " USA")

F4868_FORMS: dict[int, ExtensionForm] = {
    # 2023 alone sends "All other Form 1040-NR and 1040-SS filers" to box 1302 and to 73301-0045, and prints its
    # foreign row without "USA".
    2023: ExtensionForm(
        _F4868_2023_2024, _Pair(_CHARLOTTE_1303, _AUSTIN_0215), _ESTATE_NR,
        _Pair(_CHARLOTTE_1302 + " USA", _AUSTIN + " USA"),
        "April 15, 2024 (April 17, 2024, if you live in Maine or Massachusetts)", "June 17, 2024", "October 15, 2024",
        True),
    2024: ExtensionForm(_F4868_2023_2024, _USA_1303, _ESTATE_NR, _USA_1303,
                        "April 15, 2025", "June 16, 2025", "October 15, 2025", True),
    2025: ExtensionForm(_F4868_2025_2026, _USA_1303, _ESTATE_NR, _USA_1303,
                        "April 15, 2026, for most people", "June 15, 2026", "October 15, 2026", False),
    2026: ExtensionForm(_F4868_2025_2026, _USA_1303, _ESTATE_NR, _USA_1303,
                        "April 15, 2027, for most people", "June 15, 2027", "October 15, 2027", False),
}

# ── Forms 1040-ES and 1040-ES (NR) ────────────────────────────────────────────


class EstimatedTaxForm(NamedTuple):
    states: dict[str, str]          # empty on Form 1040-ES (NR), which prints one address
    foreign: str
    due: tuple[str, str, str, str]  # ISO dates of vouchers 1 to 4, as the vouchers print them
    file_by: str                    # file and pay the whole balance by then: no January payment
    farm_file_by: str               # farmers and fishers: file and pay by then instead of paying estimated tax
    address_page: str
    how_page: str                   # payee, what to write, no cash, no staples, $100 million
    dates_page: str
    voucher_pages: str


GUAM_ES = "Department of Revenue and Taxation, Government of Guam, P.O. Box 23607, GMF, GU 96921"
VIRGIN_ISLANDS_ES = (
    "Virgin Islands Bureau of Internal Revenue, 6115 Estate Smith Bay, Suite 225, St. Thomas, VI 00802")
_CHARLOTTE_1300 = "Internal Revenue Service, P.O. Box 1300, Charlotte, NC 28201-1300"
_LOUISVILLE_ES = "Internal Revenue Service, P.O. Box 931100, Louisville, KY 40293-1100"
_CINCINNATI_ES = "Internal Revenue Service, P.O. Box 802502, Cincinnati, OH 45280-2502"

_ES_LOUISVILLE = dict.fromkeys((*_NORTHEAST, "Arkansas", "Oklahoma"), _LOUISVILLE_ES)
_ES_SOUTH = (*_SOUTH, "Arizona", "New Mexico")
_ES_WEST = (*_WEST, "Pennsylvania")
_ES_2023_2025 = {
    **dict.fromkeys(_ES_SOUTH, _CHARLOTTE_1300), **_ES_LOUISVILLE, **dict.fromkeys(_ES_WEST, _CINCINNATI_ES)}
# The table of the form as corrected in February 2026 (irs.gov, "Correction to the mailing addresses in the 2026 Form
# 1040-ES"): the Cincinnati box is gone.
_ES_2026 = {**dict.fromkeys((*_ES_SOUTH, *_ES_WEST), _CHARLOTTE_1300), **_ES_LOUISVILLE}

_ES_DUE = {
    2023: (("2023-04-18", "2023-06-15", "2023-09-15", "2024-01-16"), "January 31, 2024", "March 1, 2024"),
    2024: (("2024-04-15", "2024-06-17", "2024-09-16", "2025-01-15"), "January 31, 2025", "March 3, 2025"),
    2025: (("2025-04-15", "2025-06-16", "2025-09-15", "2026-01-15"), "February 2, 2026", "March 2, 2026"),
    2026: (("2026-04-15", "2026-06-15", "2026-09-15", "2027-01-15"), "February 1, 2027", "March 1, 2027"),
}
ES_FORMS: dict[int, EstimatedTaxForm] = {
    2023: EstimatedTaxForm(_ES_2023_2025, _CHARLOTTE_1303, *_ES_DUE[2023], "p. 5", "p. 4", "p. 3", "pp. 9 and 11"),
    2024: EstimatedTaxForm(_ES_2023_2025, _CHARLOTTE_1303, *_ES_DUE[2024], "p. 5", "pp. 4-5", "p. 3", "pp. 10 and 11"),
    2025: EstimatedTaxForm(_ES_2023_2025, _CHARLOTTE_1303, *_ES_DUE[2025], "p. 5", "p. 4", "p. 3", "pp. 10 and 11"),
    2026: EstimatedTaxForm(_ES_2026, _CHARLOTTE_1303, *_ES_DUE[2026], "p. 7", "p. 6", "p. 5", "pp. 14 and 15"),
}
ES_NR_FORMS: dict[int, EstimatedTaxForm] = {
    2023: EstimatedTaxForm({}, _CHARLOTTE_1303 + " U.S.A.", *_ES_DUE[2023], "p. 3", "p. 3", "p. 2", "pp. 9 and 11"),
    2024: EstimatedTaxForm({}, _CHARLOTTE_1303 + " U.S.A.", *_ES_DUE[2024], "p. 3", "p. 3", "p. 2", "pp. 9 and 11"),
    2025: EstimatedTaxForm({}, _CHARLOTTE_1303 + " U.S.A.", *_ES_DUE[2025], "p. 3", "p. 3", "p. 2", "pp. 9 and 11"),
    2026: EstimatedTaxForm({}, _CHARLOTTE_1303 + " USA", *_ES_DUE[2026], "p. 5", "p. 5", "pp. 3-4",
                           "pp. 9 and 11"),
}
