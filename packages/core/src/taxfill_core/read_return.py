"""Read a filed 2025 federal return back as form lines, or take the lines a person types.

Three ways in, one result (:class:`FiledReturn`):

- :func:`filed_from_entries`: the person types key lines (:data:`KEY_LINES`), checked against the form pack.
- :func:`read_return`: a PDF, read in a separate process with a time limit and size, page and memory caps.
- :func:`combine`: several results (the return and its schedules in separate files) as one.

What a PDF is read from. The form, its year and the page come from the words printed at the top and bottom of each
page, never from the file name. The values come from the fields, page by page: joining PDFs gives fields of different
forms the same name, or renames them, so a value is taken from the widget that stands where the official blank has
the line's box, and a name and a position that disagree leave the line unread. A page with a text layer and no fields
(a printed or flattened copy) is read by position: the page is laid over the official blank, everything the blank
prints is taken away, and what is left belongs to the line whose box holds it. That needs a page that matches the
blank's layout almost exactly, checks every value against the ink on the rendered page, and marks each one
``confirm``. Position reading and renamed fields need the blank in the local cache; nothing here downloads.

What never comes back: names, addresses, tax IDs, bank numbers, phone numbers, employer and payer names. Only money
lines, checkboxes and a short list of text lines with a fixed shape (:func:`_text_shape`) are returned; an amount box
that holds an ID, or words, is listed as ``unread`` and its content is dropped. Problems are codes with form keys, page
numbers and line names, never content.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import signal
import stat
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.countries import is_countries
from taxfill_core.datadir import data_root, user_path
from taxfill_core.fetch import cached_blank_path, default_cache_dir
from taxfill_core.form_8949 import _CODES_2023_2025 as COLUMN_F_CODES  # private: the one list of the codes
from taxfill_core.line_boxes import LineBox, LineBoxError, Rect, federal_pack, line_boxes, shown_box, view_box
from taxfill_core.schemas.formpack import FormPack, PackField
from taxfill_core.verify import (
    _checkbox_member_selected,
    _inherited,
    _lookup_raw,
    _pdf_text,
    _widget_qualified_name,
    normalize_on_disk,
    parse_money,
    qualified_field_name,
)

__all__ = [
    "BLOCKING_CODES",
    "COUNT_LINES",
    "KEY_LINES",
    "NOTICE_CODES",
    "PARENTHESES_LINES",
    "READABLE_FORMS",
    "FiledBox",
    "FiledForm",
    "FiledLine",
    "FiledReturn",
    "KeyLine",
    "ReadProblem",
    "combine",
    "filed_from_entries",
    "read_return",
    "read_return_bytes",
]

SUPPORTED_YEARS = RETURN_YEARS
MAIN_FORMS = {"f1040": "1040", "f1040nr": "1040-NR"}

# Limits on one file. A complete return with its schedules and worksheets is well under each.
MAX_BYTES = 30 * 1024 * 1024
MAX_PAGES = 200
MAX_WIDGETS = 20_000
MAX_CHARS = 60_000  # characters on one page; a dense IRS page has about 7,000
TIME_LIMIT = 30.0
MEMORY_MB = 1024
_MAX_ANSWER = 8 * 1024 * 1024
_OUT_OF_MEMORY = 77  # the worker's exit status when it passed its memory cap

BLOCKING_CODES = frozenset({
    "file_missing",          # no regular file there
    "not_a_pdf",
    "damaged",               # a PDF that cannot be parsed
    "encrypted",             # it needs a password
    "too_big",               # params: limit_mb
    "too_many_pages",        # params: limit
    "too_complex",           # one page holds more text or fields than any form does
    "too_slow",              # the reader passed its time limit
    "too_much_memory",
    "reader_failed",         # the reader process died
    "year_not_supported",    # params: year
    "needs_adobe",           # an XFA-only file: a "Please wait" page outside Adobe Reader
    "scanned",               # pictures of pages, no usable text
    "transcript",            # an IRS transcript, not a return
    "draft",                 # params: form, page
    "other_year",            # params: year (the year printed)
    "amended_return",        # Form 1040-X
    "form_not_supported",    # params: form (1040-SR, 1040-SS, 1040-PR)
    "layout_unknown",        # a return, but its pages are not the IRS layout
    "blank_needed",          # params: forms; put their official blanks in the cache and read again
    "not_a_return",
    "two_returns",           # params: forms; two different main forms in one file (or in the files combined)
    "empty_form",            # the official form with nothing entered
    # filed_from_entries
    "unknown_form",
    "unknown_line",          # params: line
    "not_an_amount",         # params: line
    "amount_too_large",      # params: line; nine digits or more, the length of a tax ID
    "unknown_filing_status",
    "nothing_entered",
})
NOTICE_CODES = frozenset({
    "main_form_missing",     # schedules only
    "page_missing",          # params: form, page
    "several_copies",        # params: form, count; the others are in FiledReturn.copies
    "needs_confirmation",    # params: form, pages; read by position
    "lines_unread",          # params: form, count; FiledForm.unread names them
    "filing_status_missing",
    "filing_status_several",
    "form_not_read",         # params: form; a printed form name this module has no reading for
    "other_year_pages",      # params: year, pages
    "pages_not_recognised",  # params: pages
    "pages_not_read",        # params: form, pages, why: a layout or a blank this module needs
    "typed_over_form",       # params: form, page; a comment, drawing or text box lies over lines
    "linked_fields",         # params: form, count; joining the PDFs tied fields of one name together: confirm them
    "cents",                 # params: form, count; amounts written with cents, rounded in `amount`
    "not_calendar_year",     # the return names another tax year's dates at the top
    "attachments_not_read",
    "scripts_not_run",
})


class ReadProblem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    params: dict[str, str | int | list[str] | list[int]] = Field(default_factory=dict)
    blocking: bool


class FiledLine(BaseModel):
    """One line as filed. A money line that is empty on the form has ``raw`` "" and no ``amount``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    raw: str
    amount: int | None = Field(default=None, description="Whole dollars, rounded; None for an empty or a text line.")
    page: int | None = Field(default=None, description="1-based page of the PDF read; None when typed.")
    how: Literal["field", "position", "typed"]
    confirm: bool = Field(default=False, description="Read by position, or from a field that joining PDFs tied to "
                          "another form's: show it to the person before using it.")


class FiledBox(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checked: bool
    page: int | None = None
    how: Literal["field", "position", "typed"]
    confirm: bool = False


class FiledForm(BaseModel):
    """One copy of one form."""

    model_config = ConfigDict(extra="forbid")

    lines: dict[str, FiledLine] = Field(default_factory=dict)
    boxes: dict[str, FiledBox] = Field(default_factory=dict)
    unread: list[str] = Field(default_factory=list, description="Lines whose content is not known: never a zero.")
    pages: list[int] = Field(default_factory=list)


class FiledReturn(BaseModel):
    """What was filed, as far as it could be read. ``ok`` False: ``problems`` says why and nothing else is given."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    form: Literal["1040", "1040-NR"] | None = None
    year: int | None = None
    filing_status: Literal["single", "mfj", "mfs", "hoh", "qss", "estate", "trust"] | None = None
    forms: dict[str, FiledForm] = Field(default_factory=dict)
    copies: dict[str, list[FiledForm]] = Field(
        default_factory=dict, description="Further copies of a form with other content (a second Form 8949)."
    )
    problems: list[ReadProblem] = Field(default_factory=list)


def _problem(code: str, **params: Any) -> ReadProblem:
    assert code in BLOCKING_CODES or code in NOTICE_CODES, code
    return ReadProblem(code=code, params=params, blocking=code in BLOCKING_CODES)


class _Refused(Exception):
    def __init__(self, code: str, **params: Any):
        super().__init__(code)
        self.problem = _problem(code, **params)


def _refusal(*problems: ReadProblem) -> FiledReturn:
    return FiledReturn(ok=False, problems=list(problems))


# ── which lines matter ───────────────────────────────────────────────────────


class KeyLine(NamedTuple):
    line: str
    label: str       # words printed on the 2025 face (checked against the blanks by the tests)
    first: bool      # ask for it first; the others only when the person has an amount there


def _keys(*rows: tuple[str, str, bool]) -> tuple[KeyLine, ...]:
    return tuple(KeyLine(*row) for row in rows)


# The lines a first comparison needs and those an amendment draft starts from (checkup.py), per form, in the order
# printed. Labels are the 2025 faces' own words.
KEY_LINES: Mapping[str, tuple[KeyLine, ...]] = {
    "f1040": _keys(
        ("1a", "Total amount from Form(s) W-2, box 1", True),
        ("2b", "Taxable interest", False),
        ("3a", "Qualified dividends", False),
        ("3b", "Ordinary dividends", False),
        ("7a", "Capital gain or (loss)", False),
        ("8", "Additional income from Schedule 1, line 10", False),
        ("9", "This is your total income", True),
        ("10", "Adjustments to income from Schedule 1, line 26", False),
        ("11a", "This is your adjusted gross income", True),
        ("12e", "Standard deduction or itemized deductions", True),
        ("13a", "Qualified business income deduction", False),
        ("13b", "Additional deductions from Schedule 1-A, line 38", False),
        ("15", "This is your taxable income", True),
        ("16", "Tax (see instructions)", True),
        ("17", "Amount from Schedule 2, line 3", False),
        ("18", "Add lines 16 and 17", False),
        ("19", "Child tax credit or credit for other dependents", False),
        ("20", "Amount from Schedule 3, line 8", False),
        ("21", "Add lines 19 and 20", False),
        ("22", "Subtract line 21 from line 18", False),
        ("23", "Other taxes, including self-employment tax", False),
        ("24", "This is your total tax", True),
        ("25a", "Form(s) W-2", True),
        ("25b", "Form(s) 1099", False),
        ("25c", "Other forms", False),
        ("25d", "Add lines 25a through 25c", True),
        ("26", "2025 estimated tax payments and amount applied from 2024 return", False),
        ("27a", "Earned income credit (EIC)", False),
        ("28", "Additional child tax credit (ACTC)", False),
        ("29", "American opportunity credit", False),
        ("30", "Refundable adoption credit from Form 8839, line 13", False),
        ("31", "Amount from Schedule 3, line 15", False),
        ("32", "These are your total other payments and refundable credits", False),
        ("33", "These are your total payments", True),
        ("34", "This is the amount you overpaid", True),
        ("35a", "Amount of line 34 you want refunded to you", False),
        ("36", "Amount of line 34 you want applied to your 2026 estimated tax", False),
        ("37", "This is the amount you owe", True),
        ("38", "Estimated tax penalty", False),
    ),
    "f1040nr": _keys(
        ("1a", "Total amount from Form(s) W-2, box 1", True),
        ("1k", "Total income exempt by a treaty from Schedule OI (Form 1040-NR)", True),
        ("2b", "Taxable interest", False),
        ("3b", "Ordinary dividends", False),
        ("7a", "Capital gain or (loss)", False),
        ("8", "Additional income from Schedule 1 (Form 1040), line 10", False),
        ("9", "This is your total effectively connected income", True),
        ("10", "Adjustments to income from Schedule 1 (Form 1040), line 26", False),
        ("11a", "This is your adjusted gross income", True),
        ("12", "Itemized deductions", True),
        ("13a", "Qualified business income deduction", False),
        ("13c", "Additional deductions from Schedule 1-A, line 38", False),
        ("14", "Add lines 12 through 13c", False),
        ("15", "This is your taxable income", True),
        ("16", "Tax (see instructions)", True),
        ("17", "Amount from Schedule 2 (Form 1040), line 3", False),
        ("19", "Child tax credit or credit for other dependents", False),
        ("20", "Amount from Schedule 3 (Form 1040), line 8", False),
        ("21", "Add lines 19 and 20", False),
        ("23a", "Tax on income not effectively connected with a U.S. trade or business", True),
        ("23b", "Other taxes, including self-employment tax", False),
        ("23c", "Transportation tax", False),
        ("24", "This is your total tax", True),
        ("25a", "Form(s) W-2", True),
        ("25b", "Form(s) 1099", False),
        ("25d", "Add lines 25a through 25c", True),
        ("25e", "Form(s) 8805", False),
        ("25f", "Form(s) 8288-A", False),
        ("25g", "Form(s) 1042-S", True),
        ("26", "2025 estimated tax payments and amount applied from 2024 return", False),
        ("31", "Amount from Schedule 3 (Form 1040), line 15", False),
        ("32", "These are your total other payments and refundable credits", False),
        ("33", "These are your total payments", True),
        ("34", "This is the amount you overpaid", True),
        ("35a", "Amount of line 34 you want refunded to you", False),
        ("36", "Amount of line 34 you want applied to your 2026 estimated tax", False),
        ("37", "This is the amount you owe", True),
        ("38", "Estimated tax penalty", False),
    ),
    "sched_1": _keys(
        ("3", "Business income or (loss)", False),
        ("7", "Unemployment compensation", False),
        ("8z", "Other income. List type and amount", False),
        ("10", "Enter here and on Form 1040, 1040-SR, or 1040-NR, line 8", True),
        ("20", "IRA deduction", False),
        ("21", "Student loan interest deduction", False),
        ("26", "These are your adjustments to income", True),
    ),
    "sched_1a": _keys(("38", "Enter here and on Form 1040 or 1040-SR, line 13b", True),),
    "sched_2": _keys(
        ("3", "Add lines 1z and 2", True),
        ("4", "Self-employment tax", False),
        ("11", "Additional Medicare Tax", False),
        ("12", "Net investment income tax", False),
        ("21", "These are your total other taxes", True),
    ),
    "sched_3": _keys(
        ("1", "Foreign tax credit", False),
        ("3", "Education credits from Form 8863, line 19", False),
        ("8", "Add lines 1 through 4, 5a, 5b, and 7", True),
        ("9", "Net premium tax credit", False),
        ("10", "Amount paid with request for extension to file", False),
        ("11", "Excess social security and tier 1 RRTA tax withheld", False),
        ("12", "Credit for federal tax on fuels", False),
        ("14", "Add lines 13a through 13z", False),
        ("15", "Add lines 9 through 12 and 14", True),
    ),
    "sched_a": _keys(
        ("4", "Subtract line 3 from line 1", False),
        ("5a", "State and local income taxes or general sales taxes", False),
        ("5e", "Enter the smaller of line 5d", True),
        ("7", "Add lines 5e and 6", True),
        ("10", "Add lines 8e and 9", True),
        ("14", "Add lines 11 through 13", True),
        ("17", "Add the amounts in the far right column for lines 4 through 16", True),
    ),
    "sched_a_nr": _keys(
        ("1a", "State and local income taxes", True),
        ("1b", "Enter the smaller of line 1a", True),
        ("5", "Add lines 2 through 4", False),
        ("8", "Add the amounts in the far right column for lines 1b through 7", True),
    ),
    "sched_b": _keys(
        ("2", "Add the amounts on line 1", False),
        ("4", "Subtract line 3 from line 2", True),
        ("6", "Add the amounts on line 5", True),
    ),
    "sched_d": _keys(
        ("7", "Net short-term capital gain or (loss)", True),
        ("13", "Capital gain distributions", False),
        ("15", "Net long-term capital gain or (loss)", True),
        ("16", "Combine lines 7 and 15 and enter the result", True),
        ("21", "If line 16 is a loss", False),
    ),
    "sched_nec": _keys(
        ("9a", "Capital gain from line 18 below", False),
        ("9c", "Capital gain from line 18 below", False),
        ("13a", "Add lines 1a through 12 in columns (a) through (d)", True),
        ("13b", "Add lines 1a through 12 in columns (a) through (d)", True),
        ("13c", "Add lines 1a through 12 in columns (a) through (d)", True),
        ("13d", "Add lines 1a through 12 in columns (a) through (d)", False),
        ("15", "Tax on income not effectively connected with a U.S. trade or business", True),
        ("18", "Capital gain", False),
    ),
    "sched_oi": _keys(("1e", "Total. Enter this amount on Form 1040-NR, line 1k", True),),
    "sched_8812": _keys(
        ("14", "This is your child tax credit and credit for other dependents", True),
        ("27", "This is your additional child tax credit", True),
    ),
    "f8949": _keys(
        ("short_term.2.d", "Totals. Add the amounts in columns (d), (e), (g), and (h)", True),
        ("short_term.2.e", "Totals. Add the amounts in columns (d), (e), (g), and (h)", True),
        ("short_term.2.g", "Totals. Add the amounts in columns (d), (e), (g), and (h)", False),
        ("short_term.2.h", "Totals. Add the amounts in columns (d), (e), (g), and (h)", True),
        ("long_term.2.d", "Totals. Add the amounts in columns (d), (e), (g), and (h)", True),
        ("long_term.2.e", "Totals. Add the amounts in columns (d), (e), (g), and (h)", True),
        ("long_term.2.g", "Totals. Add the amounts in columns (d), (e), (g), and (h)", False),
        ("long_term.2.h", "Totals. Add the amounts in columns (d), (e), (g), and (h)", True),
    ),
    "f8959": _keys(
        ("18", "Total Additional Medicare Tax", True),
        ("24", "Total Additional Medicare Tax withholding", True),
    ),
    "f8960": _keys(
        ("8", "Total investment income", True),
        ("17", "Net investment income tax for individuals", True),
    ),
    "f8995": _keys(
        ("6", "Qualified REIT dividends and publicly traded partnership", False),
        ("15", "Qualified business income deduction", True),
    ),
    "f8843": (),
}

READABLE_FORMS = tuple(KEY_LINES)

# Lines whose box is printed inside parentheses on the 2025 faces: the number in it is a loss or a subtraction whether
# or not the filer wrote a sign. ``amount`` keeps the sign as written; compare these by size.
PARENTHESES_LINES: Mapping[str, frozenset[str]] = {
    "sched_1": frozenset({"8a", "8d", "8s"}),
    "sched_d": frozenset({"6", "14", "21"}),
    "sched_nec": frozenset({"17f"}),
    "f8995": frozenset({"3", "7", "16", "17"}),
}

# Boxes among the money lines that hold a count, of children or of steps of $1,000, and no dollars.
COUNT_LINES: Mapping[str, frozenset[str]] = {
    "sched_1a": frozenset({"11", "19", "28"}),
    "sched_8812": frozenset({"4", "6", "16b.num_children"}),
}

# The checkbox names of both returns and the calculator's names, as FiledReturn.filing_status has them.
_STATUS = {
    "single": "single", "mfj": "mfj", "mfs": "mfs", "hoh": "hoh", "qss": "qss",
    "married_filing_jointly": "mfj", "head_of_household": "hoh",
    "married_filing_separately": "mfs", "qualifying_surviving_spouse": "qss", "estate": "estate", "trust": "trust",
}


# ── what a value may look like ───────────────────────────────────────────────

_AMOUNT = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{0,2})?"
_AMOUNT_RE = re.compile(rf"-?\$? ?{_AMOUNT}|-?\$? ?\({_AMOUNT}\)|\(\$? ?{_AMOUNT}\)|\$? ?-{_AMOUNT}")
_ZERO_RE = re.compile(r"[-–—]\s?0\s?[-–—]")  # "enter -0-", as the forms print it
_ID_DIGITS = 9  # an SSN, an ITIN, an EIN or a routing number

_COUNT = re.compile(r"[0-9]{1,3}(?: ?days?)?", re.I)
_RATE = re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,3})? ?%?")
_CODES = re.compile(r"[A-Z](?:[A-Z, ]{0,6}[A-Z])?")
_ARTICLE = re.compile(r"[0-9]{1,2}[A-Za-z]?(?: ?\([0-9A-Za-z]{1,3}\)){0,4}")
_DATED = re.compile(r"[0-9]{1,4}(?:([/.-])[0-9]{1,2}(?:\1[0-9]{2,4})?|/[0-9]{4})|[0-9]{8}")
_DATE_FORMATS = ("%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%m/%Y", "%m%d%Y", "%Y%m%d")
# The visa classes a person can hold (8 U.S.C. 1101(a)(15); 22 CFR 41.12), and the words that stand with one.
_VISA = re.compile(
    r"(?:A-?[123]|B-?[12]|B-?1/B-?2|C-?[1-4]|D|E-?[123]|F-?[123]|G-?[1-5]|H-?1B1?|H-?2[ABR]|H-?[34]|I|J-?[12]|K-?[1-4]"
    r"|L-?1[AB]?|L-?2|M-?[123]|N-?[89]|O-?[123]|P-?[1-4]S?|Q-?[12]|R-?[12]|S-?[567]|T-?[1-6]|TN|TD|U-?[1-5]|V-?[123]"
    r"|W-?[BT]|F|H|J|L|M|O|P|Q)", re.I)
_STATUS_WORDS = frozenset(
    "asylee asylum cpt daca dependent exchange green card holder lawful no none nonimmigrant opt parole parolee "
    "permanent professor protected refugee researcher resident scholar status stem student teacher temporary tps trainee "
    "u.s. us visa visitor waiver".split())


def _is_date(text: str) -> bool:
    """A real day, or a month with a day or a year. Eight digits are a day only when the calendar has it."""
    if not _DATED.fullmatch(text):
        return False
    text = re.sub(r"[.-]", "/", text)
    if re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}", text):
        text += "/2024"  # a leap year: Form 1040-NR, Schedule OI, item G asks for mm/dd
    for shape in _DATE_FORMATS:
        try:
            if 1900 <= datetime.strptime(text, shape).year <= 2099:
                return True
        except ValueError:
            continue
    return False


def _is_sale_date(text: str) -> bool:
    """Form 8949, columns (b) and (c): a day, or the two words its Instructions allow."""
    return _is_date(text) or text.casefold() in ("various", "inherited")


def _is_count(text: str) -> bool:
    return bool(_COUNT.fullmatch(text)) and int(re.sub(r"[^0-9]", "", text)) <= 366


def _is_codes(text: str) -> bool:
    """Form 8949, column (f): the letters of its Instructions, each once, in alphabetical order."""
    letters = re.sub(r"[, ]", "", text)
    return bool(_CODES.fullmatch(text)) and list(letters) == sorted(set(letters)) and set(letters) <= COLUMN_F_CODES


def _is_status(text: str) -> bool:
    """A visa type or an immigration status, with a day beside it or without."""
    seen = False
    for word in re.split(r"[ ,;()]+", text.strip(" ,;()")):
        if _VISA.fullmatch(word) or word.casefold() in _STATUS_WORDS or word.casefold() == "n/a":
            seen = True
        elif not _is_date(word):
            return False
    return seen


_ID_SHAPE = re.compile(r"[0-9]{3}[- ]?[0-9]{2}[- ]?[0-9]{4}|[0-9]{2}-[0-9]{7}")

# The only text lines returned, and what each may say. Words come from closed lists: a name fits any open shape. A line
# that is not here is never returned at all.
_TEXT_LINES: Mapping[str, tuple[tuple[str, Callable[[str], object]], ...]] = {
    "sched_oi": (
        (r"[ab]|treaty_[0-9]\.country", is_countries),
        (r"e", _is_status),
        (r"g\.visit_[0-9]\.(?:entered|departed)", _is_date),
        (r"h\.20[0-9]{2}|treaty_[0-9]\.months_claimed", _is_count),
        (r"treaty_[0-9]\.article", _ARTICLE.fullmatch),
    ),
    "sched_nec": ((r"[de]\.rate", _RATE.fullmatch), (r"16\.row[0-9]\.[bc]", _is_sale_date)),
    "sched_1": ((r"2b|19c", _is_date),),
    "f8949": ((r"\w+\.1\.row[0-9]+\.[bc]", _is_sale_date), (r"\w+\.1\.row[0-9]+\.f", _is_codes)),
    "f8843": (
        (r"1[ab]|7\.20[0-9]{2}|11\.20[0-9]{2}", _is_status),
        (r"2|3a", is_countries),
        (r"4a\.20[0-9]{2}|4b", _is_count),
    ),
}
_ID_LINE = re.compile(r"(?:^|[._])(?:identifying_number|ssn|ein)$|^35[bd]$|^19b$")
_NAME_LINE = re.compile(r"name")


def _text_shape(form_key: str, line: str) -> Callable[[str], object] | None:
    return next((fits for pattern, fits in _TEXT_LINES.get(form_key, ()) if re.fullmatch(pattern, line)), None)


def _returnable(form_key: str, field_: PackField) -> bool:
    return field_.type != "text" or _text_shape(form_key, field_.line) is not None


@dataclass
class _Private:
    """The file's own IDs and names, kept in memory to recognise them where they do not belong."""

    numbers: set[str] = field(default_factory=set)
    words: set[str] = field(default_factory=set)

    def learn(self, line: str, raw: str) -> None:
        if _ID_LINE.search(line):
            digits = re.sub(r"\D", "", raw)
            if len(digits) >= 6:
                self.numbers.add(digits)
        elif _NAME_LINE.search(line):
            self.words.update(w.casefold() for w in re.findall(r"[^\W\d_]{2,}", raw))


def _amount(pack_field: PackField, raw: str, private: _Private) -> tuple[int, bool] | None:
    """(whole dollars, written with cents), or None for anything that is not plainly an amount."""
    text = raw.strip()
    if _ZERO_RE.fullmatch(text):
        return 0, False
    if not _AMOUNT_RE.fullmatch(text):
        return None
    whole = re.sub(r"\D", "", text.split(".")[0])
    if len(whole) >= _ID_DIGITS or whole in private.numbers:
        return None
    exact = parse_money(text)
    if exact is None:
        return None
    rounded = parse_money(normalize_on_disk(pack_field, text))
    return int(rounded), exact != exact.to_integral_value()  # type: ignore[arg-type]


def _text(form_key: str, line: str, raw: str, private: _Private) -> str | None:
    text = " ".join(raw.split())
    fits = _text_shape(form_key, line)
    if fits is None or _ID_SHAPE.search(text) or not fits(text):
        return None
    if private.words & {w.casefold() for w in re.findall(r"[^\W\d_]{2,}", text)}:
        return None
    return text


# ── what a page says it is ───────────────────────────────────────────────────


class _Char(NamedTuple):
    ch: str
    box: Rect      # tight box, user space
    turn: int      # quarter turns of the baseline, counter-clockwise
    spaced: bool = False  # a space stands before it in the file's text


@dataclass
class _Page:
    number: int                 # 1-based
    chars: list[_Char]
    shown: Rect
    rotation: int
    has_image: bool
    hidden_text: bool = False
    form: str | None = None     # a form key
    form_page: int = 0
    year: int = 0
    names: list[tuple[str, int]] = field(default_factory=list)  # printed names with no reading: (name, year)

    @property
    def compact(self) -> str:
        return "".join(c.ch for c in self.chars)


_DASHES = str.maketrans({c: "-" for c in "‐‑‒–—―−\xad"})
_FORM_RE = re.compile(r"form([0-9]{3,5}(?:-[a-z]{1,3}){0,2})\((?:rev\.[^()]{0,12}?)?(20[0-9]{2})\)")
_SCHEDULE_RE = re.compile(r"schedule(1-a|3-a|[0-9]{4}|nec|oi|se|eic|[0-9a-z])\(form1040(-nr)?\)\(?(20[0-9]{2})\)?")
_FORMS = {"1040": "f1040", "1040-nr": "f1040nr", "8949": "f8949", "8959": "f8959", "8960": "f8960", "8995": "f8995", "8843": "f8843"}
_SCHEDULES = {
    ("1", False): "sched_1", ("1-a", False): "sched_1a", ("2", False): "sched_2", ("3", False): "sched_3",
    ("a", False): "sched_a", ("a", True): "sched_a_nr", ("b", False): "sched_b", ("d", False): "sched_d",
    ("nec", True): "sched_nec", ("oi", True): "sched_oi", ("8812", False): "sched_8812",
}
_HEAD = 0.17          # the share of the page that holds a form's title block
_BELOW_FOOTER = 0.03  # the share of a page's characters that may stand below its footer line
_DRAFT_RE = re.compile(r"draft-|draftasof|irsdraft|useonlydraft|notforfiling|donotfile|notfiling-grade")
_TRANSCRIPT_RE = re.compile(r"taxreturntranscript|accounttranscript|recordofaccount|wageandincometranscript"
                            r"|containssensitivetaxpayerdata")
_RETURN_TITLES = ("individualincometaxreturn", "nonresidentalienincometaxreturn")


def _read_page(number: int, page: Any) -> _Page:
    """The page's visible characters (folded, no spaces) with their boxes, in the file's order."""
    import ctypes
    import math

    import pypdfium2.raw as raw

    left, bottom, right, top = page.get_mediabox()
    crop = page.get_cropbox()
    shown = (max(left, crop[0]), max(bottom, crop[1]), min(right, crop[2]), min(top, crop[3]))
    if not (shown[2] > shown[0] and shown[3] > shown[1]):
        shown = (left, bottom, right, top)
    if not (shown[2] - shown[0] > 10 and shown[3] - shown[1] > 10):
        raise _Refused("damaged")
    out = _Page(number, [], shown, page.get_rotation(), has_image=False)
    text = page.get_textpage()
    try:
        count = text.count_chars()
        if count > MAX_CHARS:
            raise _Refused("too_complex")
        visible: dict[int, bool] = {}
        spaced = False
        for i in range(count):
            if raw.FPDFText_IsGenerated(text.raw, i) == 1:
                spaced = True
                continue
            code = raw.FPDFText_GetUnicode(text.raw, i)
            ch = chr(code) if 0x20 < code < 0x110000 else " "
            if ch.isspace():
                spaced = True
                continue
            handle = raw.FPDFText_GetTextObject(text.raw, i)
            if handle:
                key = ctypes.cast(handle, ctypes.c_void_p).value
                if key not in visible:
                    visible[key] = raw.FPDFTextObj_GetTextRenderMode(handle) != raw.FPDF_TEXTRENDERMODE_INVISIBLE
                if not visible[key]:
                    out.hidden_text = True
                    continue
            angle = raw.FPDFText_GetCharAngle(text.raw, i)
            turn = (-round(math.degrees(angle) / 90.0)) % 4 if angle >= 0 else 0
            x0, y0, x1, y1 = text.get_charbox(i)
            folded = ch.translate(_DASHES).casefold()
            out.chars.append(_Char(folded if len(folded) == 1 else ch, (x0, y0, x1, y1), turn, spaced))
            spaced = False
    finally:
        text.close()
    if len(out.chars) < 400 or out.hidden_text:
        area = (shown[2] - shown[0]) * (shown[3] - shown[1])
        for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
            a, b, c, d = item.get_bounds()
            if (c - a) * (d - b) > 0.5 * area:
                out.has_image = True
                break
    return out


def _identify(page: _Page) -> None:
    """Set the page's form, page number and year from its title block and footer."""
    text = page.compact
    upright = 90 * _dominant(page.chars)  # the way the words read, whatever /Rotate says
    tops = [view_box(c.box, page.shown, upright)[1] for c in page.chars]
    foot = sorted(tops)[-max(1, int(_BELOW_FOOTER * len(tops)))] - 0.01 if tops else 1.0

    def titled(index: int) -> bool:
        return tops[index] < _HEAD or tops[index] >= foot

    found: list[tuple[str | None, str, int]] = []
    for match in _SCHEDULE_RE.finditer(text):
        if titled(match.start()):
            name, nr, year = match[1], bool(match[2]), int(match[3])
            shown = f"Schedule {name.upper()} (Form 1040{'-NR' if nr else ''})"
            found.append((_SCHEDULES.get((name, nr)), shown, year))
    if not found:
        for match in _FORM_RE.finditer(text):
            if titled(match.start()):
                found.append((_FORMS.get(match[1]), f"Form {match[1].upper()}", int(match[2])))
    keys = {(key, name, year) for key, name, year in found}
    if len(keys) != 1:
        page.names = [(name, year) for _, name, year in keys]
        return
    key, name, year = keys.pop()
    if key is None:
        page.names = [(name, year)]
        return
    number = re.search(r"page([1-9])(?![0-9])", "".join(c.ch for c, top in zip(page.chars, tops) if top < _HEAD))
    page.form, page.year, page.form_page = key, year, int(number[1]) if number else 1


# ── fields ───────────────────────────────────────────────────────────────────


@dataclass
class _Field:
    """One widget of the file."""

    name: str
    kind: str                   # /Tx, /Btn, ...
    view: Rect                  # shares of the page shown
    value: str
    on_state: str | None
    shows: str | None           # /AS
    hidden: bool
    tied: bool = False          # see _mark_tied


_PLAIN_ANNOTATIONS = frozenset({"/Widget", "/Link", "/Popup", "/Text", "/Highlight", "/Underline", "/PrinterMark"})


def _page_fields(page: Any, frame: tuple[Rect, int], room: int) -> tuple[list[_Field], list[Rect]]:
    """The page's widgets, and the areas other annotations cover (typed text, drawings, stamps)."""
    fields: list[_Field] = []
    covers: list[Rect] = []
    annotations = page.get("/Annots")
    for ref in annotations.get_object() if annotations is not None else []:
        annot = ref.get_object()
        rect = annot.get("/Rect") if hasattr(annot, "get") else None
        if rect is None or len(rect) != 4:
            continue
        a, b, c, d = (float(v) for v in rect)
        view = view_box((min(a, c), min(b, d), max(a, c), max(b, d)), *frame)
        subtype = annot.get("/Subtype")
        if subtype != "/Widget":
            if subtype not in _PLAIN_ANNOTATIONS:
                covers.append(view)
            continue
        if len(fields) >= room:
            raise _Refused("too_complex")
        value = _inherited(annot, "/V")
        value = value.get_object() if hasattr(value, "get_object") else value
        states: list[str] = []
        look = annot.get("/AP")
        normal = look.get_object().get("/N") if look is not None else None
        normal = normal.get_object() if normal is not None else None
        if hasattr(normal, "keys") and not hasattr(normal, "get_data"):
            states = [str(k) for k in normal.keys() if str(k) != "/Off"]
        shows = annot.get("/AS")
        fields.append(_Field(
            name=_widget_qualified_name(annot), kind=str(_inherited(annot, "/FT") or ""), view=view,
            value="" if value is None else _pdf_text(value) if isinstance(value, (str, bytes)) else "\x00",
            on_state=states[0] if len(states) == 1 else None, shows=None if shows is None else str(shows),
            hidden=bool(int(annot.get("/F") or 0) & 2),
        ))
    return fields, covers


def _mark_tied(sheets: Sequence[tuple[_Page, Sequence[_Field]]]) -> None:
    """Mark the fields that share one name across pages in a file where every such group holds one value.

    macOS (Preview, PDFKit) joins two forms that both have a ``c2_1[0]`` and gives every widget of that name the first
    one's state, so a box checked on Form 1040 comes out checked on Schedule 1. Nothing in the file tells the change
    from a true value; one group with two values shows that the joining program did not tie them.
    """
    for kind in ("/Btn", "/Tx"):
        groups: dict[tuple[str, str | None], list[tuple[object, _Field]]] = {}
        for page, fields in sheets:
            # A second copy of one page repeats its text by right; its checkboxes are tied all the same.
            where = page.number if kind == "/Btn" else (page.form, page.form_page)
            for item in fields:
                if item.kind == kind:
                    groups.setdefault((item.name, item.on_state), []).append((where, item))
        shared = [g for g in groups.values() if len({where for where, _ in g}) > 1]
        states = [{(i.value, i.shows) for _, i in g} for g in shared]
        if any(len(s) > 1 for s in states) or (kind == "/Tx" and not any(v for s in states for v, _ in s)):
            continue
        for group in shared:
            for _, item in group:
                item.tied = True


_RENAMED = re.compile(r"(\[[0-9]+\])[^.\[\]]*$")


def _tail(name: str) -> str:
    """The part of a field name from its page on, without what a program adds after an index (``f1_01[0]_2``)."""
    parts = [_RENAMED.sub(r"\1", p) for p in name.split(".")]
    for i, part in enumerate(parts):
        at = re.search(r"Page[0-9]+\[0\]$", part)
        if at:
            return ".".join([at[0], *parts[i + 1:]])
    return parts[-1]


_NEAR = 0.004  # a share of the page: about 2.4 pt across and 3.2 pt down


def _same_place(a: Rect, b: Rect) -> bool:
    return all(abs(x - y) <= _NEAR for x, y in zip(a, b))


def _edges(box: LineBox) -> list[Rect]:
    return [(r.left, r.top, r.left + r.width, r.top + r.height) for r in box.rects]


@lru_cache(maxsize=64)
def _boxes_on_disk(form_key: str, year: int) -> dict[str, LineBox]:
    return line_boxes(form_key, year, download=False)


def _official_boxes(form_key: str, year: int) -> dict[str, LineBox] | None:
    """The blank's boxes when the pinned blank is cached; never a download. That a blank is missing is not remembered."""
    try:
        return _boxes_on_disk(form_key, year)
    except LineBoxError:
        return None


_PAGE_OF = re.compile(r"Page([0-9]+)\[0\]")


def _lines_of_page(pack: FormPack, number: int) -> list[PackField]:
    """The pack's lines on one page (every 2025 pack read here names the page in its field paths)."""
    return [f for f in pack.fields if (m := _PAGE_OF.search(f.field)) and int(m[1]) == number]


@dataclass
class _Found:
    """What one page gave: raw values by line, checkboxes, and the lines that could not be settled."""

    raw: dict[str, str] = field(default_factory=dict)
    boxes: dict[str, bool] = field(default_factory=dict)
    unread: set[str] = field(default_factory=set)
    doubt: set[str] = field(default_factory=set)
    how: Literal["field", "position"] = "field"


def _match_fields(form_key: str, year: int, page: _Page, fields: Sequence[_Field]) -> dict[str, _Field | None] | None:
    """The widget of every line on the page; None for a line whose name and place disagree or that has no widget.

    Returns None when the page's fields are not this form's (a printed copy with a signature field), and refuses with
    ``blank_needed`` when only the official blank could tell.
    """
    pack = federal_pack(form_key, year)
    lines = _lines_of_page(pack, page.form_page)
    by_tail: dict[str, list[_Field]] = {}
    for item in fields:
        by_tail.setdefault(_tail(item.name), []).append(item)

    def own(line: PackField, items: Iterable[_Field]) -> list[_Field]:
        if line.type != "checkbox":
            return [i for i in items if i.kind == "/Tx"]
        want = (line.on_state or "/1").lstrip("/")
        return [i for i in items if i.kind == "/Btn" and (i.on_state or "/" + want).lstrip("/") == want]

    named = {f.line: own(f, by_tail.get(_tail(qualified_field_name(pack, f)), ())) for f in lines}
    hits = sum(1 for items in named.values() if items)
    official = _official_boxes(form_key, year)
    if official is None:
        if hits >= 0.8 * len(lines):
            return {line: items[0] if len(items) == 1 else None for line, items in named.items()}
        if len(fields) >= 0.5 * len(lines):
            raise _Refused("blank_needed", forms=[form_key])
        return None
    placed: dict[str, list[_Field]] = {}
    for f in lines:
        spots = _edges(official[f.line]) if f.line in official else []
        kind = "/Btn" if f.type == "checkbox" else "/Tx"
        placed[f.line] = [i for i in fields if i.kind == kind and any(_same_place(i.view, s) for s in spots)]
    at_home = sum(1 for items in placed.values() if items)
    if at_home >= 0.8 * len(lines):
        # A name that points elsewhere is a second opinion only when the file kept the form's names.
        names_kept = hits >= 0.8 * len(lines)
        out: dict[str, _Field | None] = {}
        for f in lines:
            there = placed[f.line]
            agreed = [i for i in there if not names_kept or any(i is n for n in named[f.line])]
            out[f.line] = agreed[0] if len(there) == 1 and len(agreed) == 1 else None
        return out
    if hits >= 0.8 * len(lines):  # the official names on a page that was scaled or shifted
        return {line: items[0] if len(items) == 1 else None for line, items in named.items()}
    if len(fields) >= 0.5 * len(lines):
        raise _Refused("layout_unknown")
    return None


def _box_state(item: _Field) -> bool | None:
    """Checked, not checked, or None when the stored value and the look the page shows disagree."""
    on = (item.on_state or "").lstrip("/")
    value = item.value.lstrip("/")
    looks = None if item.shows is None else item.shows.lstrip("/").casefold() not in ("off", "")
    if not item.value:
        return bool(looks)
    says = value.casefold() != "off" and (not on or value.casefold() == on.casefold())
    return says if looks is None or looks == says else None


def _from_fields(form_key: str, year: int, page: _Page, matched: Mapping[str, _Field | None],
                 covers: Sequence[Rect]) -> _Found:
    pack = federal_pack(form_key, year)
    found = _Found()
    dump: dict[str, str] = {}
    lines = {f.line: f for f in _lines_of_page(pack, page.form_page)}
    for line, f in lines.items():
        item = matched.get(line)
        covered = item is not None and any(_overlap(item.view, c) for c in covers)
        if item is None or covered or (item.hidden and item.value.strip()) or item.value == "\x00":
            found.unread.add(line)
            continue
        if item.tied:
            found.doubt.add(line)
        name = qualified_field_name(pack, f)
        if f.type == "checkbox":
            state = _box_state(item)
            if state is None:
                found.unread.add(line)
            elif state:
                dump[name] = f.on_state or "/1"
            else:
                dump.setdefault(name, "/Off")
        else:
            dump[name] = item.value
    # From here on the page reads like a dump of the official form, under the official names.
    for line, f in lines.items():
        if line in found.unread:
            continue
        if f.type == "checkbox":
            found.boxes[line] = _checkbox_member_selected(pack, f, dump)
        else:
            found.raw[line] = _lookup_raw(pack, f, dump) or ""
    return found


def _overlap(a: Rect, b: Rect, slack: float = 0.0015) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > slack and min(a[3], b[3]) - max(a[1], b[1]) > slack


# ── reading by position ──────────────────────────────────────────────────────


@dataclass
class _Fit:
    """How the page lies over the blank: page = scale * blank + shift, in the page text's reading frame."""

    ax: float
    bx: float
    ay: float
    by: float
    turn: int

    def to_page(self, rect: Rect) -> Rect:
        """A rectangle of the blank, in the page's user space."""
        from taxfill_core.anchor import _rotate_box

        return _rotate_box((4 - self.turn) % 4, self.ax * rect[0] + self.bx, self.ay * rect[1] + self.by,
                           self.ax * rect[2] + self.bx, self.ay * rect[3] + self.by)

    def to_blank(self, rect: Rect) -> Rect:
        from taxfill_core.anchor import _rotate_box

        x0, y0, x1, y1 = _rotate_box(self.turn, *rect)
        return ((x0 - self.bx) / self.ax, (y0 - self.by) / self.ay, (x1 - self.bx) / self.ax,
                (y1 - self.by) / self.ay)


_MIN_ANCHORS = 25      # words found once on both pages, to lay one over the other
_COVER = 0.97          # the share of the blank's characters that must be found in place
_IN_PLACE = 1.5        # pt


def _slope(pairs: list[tuple[float, float]]) -> tuple[float, float] | None:
    pairs = sorted(pairs)
    half = len(pairs) // 2
    slopes = [(pairs[i + half][1] - pairs[i][1]) / (pairs[i + half][0] - pairs[i][0]) for i in range(half)
              if pairs[i + half][0] - pairs[i][0] > 60]
    if len(slopes) < 8:
        return None
    a = statistics.median(slopes)
    return a, statistics.median(y - a * x for x, y in pairs)


def _dominant(chars: Sequence[_Char]) -> int:
    turns = Counter(c.turn for c in chars)
    return turns.most_common(1)[0][0] if turns else 0


def _fit(blank_words: Sequence[tuple[str, Rect]], page_words: Sequence[tuple[str, Rect]], turn: int) -> _Fit | None:
    def once(words: Sequence[tuple[str, Rect]]) -> dict[str, Rect]:
        seen = Counter(w for w, _ in words)
        return {w: r for w, r in words if len(w) >= 3 and seen[w] == 1}

    ours, theirs = once(blank_words), once(page_words)
    both = [w for w in ours if w in theirs]
    if len(both) < _MIN_ANCHORS:
        return None
    x = _slope([(ours[w][0], theirs[w][0]) for w in both])
    y = _slope([(ours[w][1], theirs[w][1]) for w in both])
    if x is None or y is None or not 0.5 < x[0] < 2 or abs(x[0] / y[0] - 1) > 0.02:
        return None
    return _Fit(x[0], x[1], y[0], y[1], turn)


def _words(pdfium_page: Any, turn: int) -> list[tuple[str, Rect]]:
    from taxfill_core.anchor import _page_words, _rotate_box

    words, _ = _page_words(pdfium_page, 1)
    return [(w.text, _rotate_box(turn, w.run.x0, w.run.y0, w.run.x1, w.run.y1)) for w in words]


def _entered(blank: _Page, page: _Page, fit: _Fit) -> list[_Char] | None:
    """The page's characters that the blank does not print, in the blank's points; None when the layouts differ."""
    grid: dict[tuple[str, int, int], list[int]] = {}
    for i, c in enumerate(blank.chars):
        grid.setdefault((c.ch, int(c.box[0] // 3), int(c.box[1] // 3)), []).append(i)
    boxes = [fit.to_blank(c.box) for c in page.chars]
    pairs: list[tuple[float, int, int]] = []
    for j, (c, box) in enumerate(zip(page.chars, boxes)):
        gx, gy = int(box[0] // 3), int(box[1] // 3)
        for i in (i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in grid.get((c.ch, gx + dx, gy + dy), ())):
            away = max(abs(p - q) for p, q in zip(blank.chars[i].box, box))
            if away <= _IN_PLACE:
                pairs.append((away, i, j))
    # One printed character accounts for one on the page: a typed period beside a leader dot is still typed.
    printed: set[int] = set()
    known: set[int] = set()
    for _, i, j in sorted(pairs):
        if i not in printed and j not in known:
            printed.add(i)
            known.add(j)
    if len(printed) < _COVER * len(blank.chars):
        return None
    return [_Char(c.ch, box, (c.turn - fit.turn) % 4, c.spaced)
            for j, (c, box) in enumerate(zip(page.chars, boxes)) if j not in known]


class _Ink:
    """Dark pixels on a rendered page."""

    SCALE = 2.0
    _DARK = bytes(1 if v < 150 else 0 for v in range(256))

    def __init__(self, page: Any, info: _Page, annotations: bool):
        w, h = info.shown[2] - info.shown[0], info.shown[3] - info.shown[1]
        if w * h > 4_000_000:  # 2000 x 2000 pt: no form page is near this size
            raise _Refused("too_complex")
        bitmap = page.render(scale=self.SCALE, grayscale=True, draw_annots=annotations, may_draw_forms=False)
        self.width, self.height, self.stride = bitmap.width, bitmap.height, bitmap.stride
        self.dark = bytes(bitmap.buffer).translate(self._DARK)
        self.info = info

    def count(self, rect: Rect) -> tuple[int, int]:
        """(dark pixels, pixels) of a user-space rectangle."""
        a, b, c, d = view_box(rect, self.info.shown, self.info.rotation)
        x0, x1 = max(0, round(a * self.width)), min(self.width, round(c * self.width))
        y0, y1 = max(0, round(b * self.height)), min(self.height, round(d * self.height))
        if x1 <= x0 or y1 <= y0:
            return 0, 0
        return (sum(self.dark[y * self.stride + x0:y * self.stride + x1].count(1) for y in range(y0, y1)),
                (x1 - x0) * (y1 - y0))


def _inset(rect: Rect, by: float) -> Rect:
    return rect[0] + by, rect[1] + by, rect[2] - by, rect[3] - by


def _grow(rect: Rect, by: float) -> Rect:
    return _inset(rect, -by)


_GAP = 0.75  # of a digit's height: the widest gap inside one amount (Courier sets a comma that far from a digit)


def _string(chars: Sequence[_Char], words: bool = False) -> str | None:
    """The characters of one box as a line of text; None when they do not stand on one line or overlap. Words keep the
    file's own spaces; an amount gets one only where its digits stand apart on the page."""
    row = sorted(chars, key=lambda c: c.box[0])
    height = max(c.box[3] - c.box[1] for c in row)
    middle = statistics.median((c.box[1] + c.box[3]) / 2 for c in row if c.ch not in ".,-'")\
        if any(c.ch not in ".,-'" for c in row) else (row[0].box[1] + row[0].box[3]) / 2
    out = ""
    for i, c in enumerate(row):
        if c.turn != 0 or abs((c.box[1] + c.box[3]) / 2 - middle) > 0.75 * height:
            return None
        if i:
            gap = c.box[0] - row[i - 1].box[2]
            if gap < -0.35 * height:
                return None
            if c.spaced if words else gap > _GAP * height:
                out += " "
        out += c.ch
    return out


def _blank_page(form_key: str, year: int, number: int) -> tuple[_Page, list[tuple[str, Rect]], _Ink] | None:
    """One page of the cached official blank: its characters, words and ink. None, and not remembered, without the blank."""
    pack = federal_pack(form_key, year)
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    return None if path is None else _page_on_disk(path, number)


@lru_cache(maxsize=8)
def _page_on_disk(path: Path, number: int) -> tuple[_Page, list[tuple[str, Rect]], _Ink]:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(path))
    try:
        page = document[number - 1]
        info = _read_page(number, page)
        return info, _words(page, 0), _Ink(page, info, annotations=False)
    finally:
        document.close()


def _lay_over(form_key: str, year: int, page: _Page, pdfium_page: Any) -> tuple[_Fit, list[_Char]] | str:
    """The fit and the entered characters, or the code that says why there is none."""
    blank = _blank_page(form_key, year, page.form_page)
    if blank is None:
        return "blank_needed"
    turn = _dominant(page.chars)
    fit = _fit(blank[1], _words(pdfium_page, turn), turn)
    extra = _entered(blank[0], page, fit) if fit is not None else None
    return "layout_unknown" if fit is None or extra is None else (fit, extra)


def _in_boxes(boxes: Mapping[str, LineBox], number: int, extra: Sequence[_Char]
              ) -> tuple[dict[str, list[_Char]], set[str]]:
    """Entered characters by line, and the lines that share one or that a character runs out of."""
    rects = [(line, r.pdf) for line, box in boxes.items() if box.page == number for r in box.rects]
    inside: dict[str, list[_Char]] = {}
    unsure: set[str] = set()
    loose: list[_Char] = []
    placed: list[tuple[_Char, set[str]]] = []
    for c in extra:
        middle, width = (c.box[1] + c.box[3]) / 2, max(c.box[2] - c.box[0], 0.1)
        homes = {line for line, r in rects if r[1] <= middle <= r[3]
                 and min(c.box[2], r[2]) - max(c.box[0], r[0]) >= 0.2 * width}
        homes = homes or {line for line, r in rects if r[1] - 1 <= middle <= r[3] + 1
                          and r[0] - 1 <= (c.box[0] + c.box[2]) / 2 <= r[2] + 1}
        placed.append((c, homes))
        if not homes:
            loose.append(c)
        elif len(homes) > 1:
            unsure |= homes
        for line in homes:
            inside.setdefault(line, []).append(c)
    # One run of characters across two boxes ("1,607,405" that starts in the column before) belongs to neither.
    placed.sort(key=lambda p: p[0].box[0])
    for i, (c, homes) in enumerate(placed):
        for d, others in placed[i + 1:]:
            height = max(c.box[3] - c.box[1], d.box[3] - d.box[1], 5.0)
            if d.box[0] - c.box[2] > 15:
                break
            if d.box[0] - c.box[2] > _GAP * height:
                continue
            if homes != others and abs(d.box[1] - c.box[1]) < 0.5 * height:
                unsure |= homes | others
    for c in loose:  # a value wider than its box, or beside it: which line it belongs to is a guess
        y = (c.box[1] + c.box[3]) / 2
        for line, r in rects:
            if r[1] - 1 <= y <= r[3] + 1 and r[0] - 7 <= c.box[2] and c.box[0] <= r[2] + 7:
                unsure.add(line)
    return inside, unsure


def _by_position(form_key: str, year: int, page: _Page, pdfium_page: Any, fit: _Fit, extra: Sequence[_Char],
                 covers: Sequence[Rect]) -> _Found:
    boxes = _official_boxes(form_key, year) or {}
    blank = _blank_page(form_key, year, page.form_page)
    assert blank is not None
    pack = federal_pack(form_key, year)
    found = _Found(how="position")
    inside, unsure = _in_boxes(boxes, page.form_page, extra)
    ink = _Ink(pdfium_page, page, annotations=True)
    for f in _lines_of_page(pack, page.form_page):
        if f.line not in boxes:
            found.unread.add(f.line)
            continue
        rect = boxes[f.line].rects[0].pdf
        view = view_box(fit.to_page(rect), page.shown, page.rotation)
        if any(_overlap(view, c) for c in covers):
            found.unread.add(f.line)
            continue
        chars = inside.get(f.line, [])
        if f.type == "checkbox":
            inner = _inset(rect, 0.18 * min(rect[2] - rect[0], rect[3] - rect[1]))
            dark, size = ink.count(fit.to_page(inner))
            printed, _ = blank[2].count(inner)
            share = (dark - printed) / size if size else 0.0
            if share >= 0.08 and f.line not in unsure:
                found.boxes[f.line] = True
            elif share <= 0.015 and not chars and f.line not in unsure:
                found.boxes[f.line] = False
            else:
                found.unread.add(f.line)
            continue
        inner = _inset(rect, 1.5)
        dark, printed = ink.count(fit.to_page(inner))[0], blank[2].count(inner)[0]
        if not chars:
            if f.line in unsure or dark - printed >= 14:  # something is drawn there that is not text
                found.unread.add(f.line)
            else:
                found.raw[f.line] = ""
            continue
        text = _string(chars, words=f.type == "text")
        if text is None or f.line in unsure or dark - printed < 4 * len([c for c in chars if c.ch not in ".,-"]):
            found.unread.add(f.line)
        else:
            found.raw[f.line] = text
    return found


# ── one file ─────────────────────────────────────────────────────────────────


def _read_form_page(form_key: str, year: int, page: _Page, pdfium_page: Any, fields: Sequence[_Field],
                    covers: Sequence[Rect]) -> _Found:
    matched = _match_fields(form_key, year, page, fields) if fields else None
    if matched is None:
        if page.has_image:
            raise _Refused("scanned")
        laid = _lay_over(form_key, year, page, pdfium_page)
        if isinstance(laid, str):
            raise _Refused(laid, **({"forms": [form_key]} if laid == "blank_needed" else {}))
        return _by_position(form_key, year, page, pdfium_page, *laid, covers)
    found = _from_fields(form_key, year, page, matched, covers)
    # Text painted under the fields (typed onto a print, or values flattened below empty fields).
    laid = _lay_over(form_key, year, page, pdfium_page)
    if isinstance(laid, str):
        return found
    inside, _ = _in_boxes(_official_boxes(form_key, year) or {}, page.form_page, laid[1])
    if not inside:
        return found
    if not any(v.strip() for v in found.raw.values()) and not any(found.boxes.values()):
        return _by_position(form_key, year, page, pdfium_page, *laid, covers)
    for line, chars in inside.items():
        text = _string(chars)
        if line in found.boxes or (text or "").replace(" ", "") != found.raw.get(line, "").replace(" ", "").casefold():
            found.raw.pop(line, None)
            found.boxes.pop(line, None)
            found.unread.add(line)
    return found


@dataclass
class _Copy:
    pages: dict[int, tuple[_Page, _Found | None]] = field(default_factory=dict)


def _form_of(form_key: str, year: int, copy: _Copy, private: _Private, problems: list[ReadProblem]) -> FiledForm:
    pack = federal_pack(form_key, year)
    out = FiledForm(pages=sorted(p.number for p, _ in copy.pages.values()))
    cents, tied, guessed = 0, 0, []
    for number in sorted({int(m[1]) for f in pack.fields if (m := _PAGE_OF.search(f.field))}):
        lines = [f for f in _lines_of_page(pack, number) if _returnable(form_key, f)]
        page, found = copy.pages.get(number, (None, None))
        if page is None or found is None:
            if page is None:
                problems.append(_problem("page_missing", form=form_key, page=number))
            out.unread.extend(f.line for f in lines)
            continue
        by_place = found.how == "position"
        if by_place:
            guessed.append(page.number)
        for f in lines:
            doubt = f.line in found.doubt
            tied += doubt
            about = {"page": page.number, "how": found.how, "confirm": by_place or doubt}
            if f.line in found.boxes:
                out.boxes[f.line] = FiledBox(checked=found.boxes[f.line], **about)
                continue
            raw = found.raw.get(f.line)
            if raw is None:
                out.unread.append(f.line)
            elif not raw.strip():
                out.lines[f.line] = FiledLine(raw="", **about)
            elif f.type == "money":
                amount = _amount(f, raw, private)
                if amount is None:
                    out.unread.append(f.line)
                else:
                    cents += amount[1]
                    out.lines[f.line] = FiledLine(raw=raw.strip(), amount=amount[0], **about)
            else:
                text = _text(form_key, f.line, raw.upper() if by_place else raw, private)
                if text is None:
                    out.unread.append(f.line)
                else:
                    out.lines[f.line] = FiledLine(raw=text, **about)
    if guessed:
        problems.append(_problem("needs_confirmation", form=form_key, pages=guessed))
    if tied:
        problems.append(_problem("linked_fields", form=form_key, count=tied))
    if out.unread:
        problems.append(_problem("lines_unread", form=form_key, count=len(out.unread)))
    if cents:
        problems.append(_problem("cents", form=form_key, count=cents))
    return out


def _has_content(form: FiledForm) -> bool:
    return any(x.raw for x in form.lines.values()) or any(b.checked for b in form.boxes.values())


def _known(form: FiledForm) -> dict[str, object]:
    return {**{k: v.raw.casefold() if v.amount is None else v.amount for k, v in form.lines.items()},
            **{k: v.checked for k, v in form.boxes.items()}}


def _same_copy(a: FiledForm, b: FiledForm) -> bool:
    """Two readings of one form: nothing known in both differs ("1,234" and "1234" are one amount)."""
    ours, theirs = _known(a), _known(b)
    both = ours.keys() & theirs.keys()
    return bool(both) and all(ours[k] == theirs[k] for k in both)


def _status_of(form: FiledForm, problems: list[ReadProblem]) -> str | None:
    options = {k: b for k, b in form.boxes.items() if k.startswith("filing_status.") and k.split(".", 1)[1] in _STATUS}
    checked = [k for k, b in options.items() if b.checked]
    if len(checked) == 1 and not any(k.startswith("filing_status.") and k.split(".", 1)[1] in _STATUS
                                     for k in form.unread):
        return _STATUS[checked[0].split(".", 1)[1]]
    problems.append(_problem("filing_status_several" if len(checked) > 1 else "filing_status_missing"))
    return None


# The document scripts every IRS form carries (Adobe's version alerts), by the length of their text.
_IRS_SCRIPT_LENGTHS = frozenset({902, 1363, 1197, 1169})


def _extras(reader: Any) -> list[ReadProblem]:
    """Notices for scripts and attached files. Neither is ever run or opened."""
    from taxfill_core.packbuild import action_script

    root = reader.trailer["/Root"].get_object()
    names = root.get("/Names")
    names = names.get_object() if names is not None else {}
    scripts = "/OpenAction" in root and "/JavaScript" in str(root["/OpenAction"].get_object())
    scripts = scripts or "/AA" in root
    tree = names.get("/JavaScript")
    if tree is not None and not scripts:
        entries = tree.get_object().get("/Names")
        entries = entries.get_object() if entries is not None else None
        scripts = entries is None or any(
            len(action_script(entries[i])) not in _IRS_SCRIPT_LENGTHS for i in range(1, min(len(entries), 40), 2))
    out = [_problem("scripts_not_run")] if scripts else []
    if "/EmbeddedFiles" in names or "/Collection" in root:
        out.append(_problem("attachments_not_read"))
    return out


def _no_form(pages: Sequence[_Page], year: int) -> _Refused:
    """Why a file with no readable page of the year is refused."""
    text = "".join(p.compact for p in pages[:6])
    if _TRANSCRIPT_RE.search(text):
        return _Refused("transcript")
    if "pleasewait" in text and "eventuallyreplaced" in text:
        return _Refused("needs_adobe")
    years = Counter(p.year for p in pages if p.form in MAIN_FORMS) or Counter(p.year for p in pages if p.form)
    if years:
        return _Refused("other_year", year=years.most_common(1)[0][0])
    pictures = sum(1 for p in pages if p.has_image or not p.chars)
    if pictures * 2 >= len(pages):
        return _Refused("scanned")
    if any(title in text for title in _RETURN_TITLES) and not any(p.names for p in pages):
        return _Refused("layout_unknown")
    return _Refused("not_a_return")


_OTHER_MAIN = {"Form 1040-SR": "1040-SR", "Form 1040-SS": "1040-SS", "Form 1040-PR": "1040-PR"}


def _read(data: bytes, year: int) -> FiledReturn:
    import io

    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from pypdf import PdfReader

    if year not in SUPPORTED_YEARS:
        raise _Refused("year_not_supported", year=int(year))
    if b"%PDF-" not in data[:1024]:
        raise _Refused("not_a_pdf")
    if len(data) > MAX_BYTES:
        raise _Refused("too_big", limit_mb=MAX_BYTES // 2**20)
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise _Refused("encrypted" if "password" in str(exc).casefold() else "damaged") from None
    try:
        if not len(document):
            raise _Refused("damaged")
        if len(document) > MAX_PAGES:
            raise _Refused("too_many_pages", limit=MAX_PAGES)
        pages: list[_Page] = []
        for number in range(1, len(document) + 1):
            page = document[number - 1]
            pages.append(_read_page(number, page))
            _identify(pages[-1])
            page.close()
        problems: list[ReadProblem] = []
        ours = [p for p in pages if p.form and p.year == year]
        for p in ours:
            if _DRAFT_RE.search(p.compact):
                raise _Refused("draft", form=p.form, page=p.number)
        printed = {(name, y) for p in pages for name, y in p.names}
        if any(name == "Form 1040-X" for name, _ in printed):
            raise _Refused("amended_return")
        others = [name for name, y in sorted(printed) if y == year and name in _OTHER_MAIN]
        if others and not any(p.form in MAIN_FORMS for p in ours):
            raise _Refused("form_not_supported", form=_OTHER_MAIN[others[0]])
        if not ours:
            raise _no_form(pages, year)

        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:  # it opened without a password: only printing or copying is restricted
            plain = io.BytesIO()
            document.save(plain, flags=raw.FPDF_REMOVE_SECURITY)
            reader = PdfReader(plain)
        try:
            problems += _extras(reader)
        except Exception:  # noqa: BLE001 - a malformed name tree; the pages may still be sound
            problems.append(_problem("scripts_not_run"))
        late = {p.year for p in pages if p.form and p.year != year}
        for y in sorted(late):
            problems.append(_problem("other_year_pages", year=y,
                                     pages=[p.number for p in pages if p.form and p.year == y]))
        for name in sorted({name for name, _ in printed}):
            problems.append(_problem("form_not_read", form=name))
        strange = [p.number for p in pages if not p.form and not p.names]
        if strange:
            problems.append(_problem("pages_not_recognised", pages=strange))

        copies: dict[str, list[_Copy]] = {}
        sheets: list[tuple[_Page, list[_Field], list[Rect]]] = []
        room = MAX_WIDGETS
        failed: dict[tuple[str, str], list[int]] = {}
        for p in ours:
            form_key = str(p.form)
            if not _lines_of_page(federal_pack(form_key, year), p.form_page):
                continue  # instructions printed with the form
            sheet = reader.pages[p.number - 1]
            fields, covers = _page_fields(sheet, (shown_box(sheet), int(sheet.rotation)), room)
            room -= len(fields)
            sheets.append((p, fields, covers))
        _mark_tied([(p, fields) for p, fields, _ in sheets])
        for p, fields, covers in sheets:
            form_key = str(p.form)
            page = document[p.number - 1]
            try:
                found = _read_form_page(form_key, year, p, page, fields, covers)
            except _Refused as exc:
                if exc.problem.code not in ("blank_needed", "layout_unknown", "scanned"):
                    raise
                found = None
                failed.setdefault((form_key, exc.problem.code), []).append(p.number)
            finally:
                page.close()
            if covers and found is not None and found.unread:
                problems.append(_problem("typed_over_form", form=form_key, page=p.number))
            row = copies.setdefault(form_key, [_Copy()])
            if p.form_page in row[-1].pages:
                row.append(_Copy())
            row[-1].pages[p.form_page] = (p, found)
        return _assemble(copies, failed, year, problems)
    finally:
        document.close()


def _assemble(copies: Mapping[str, list[_Copy]], failed: Mapping[tuple[str, str], list[int]], year: int,
              problems: list[ReadProblem]) -> FiledReturn:
    blanks = sorted({key for key, code in failed if code == "blank_needed"})
    if blanks:  # the caller can fix this one: say so before anything half-read is shown
        raise _Refused("blank_needed", forms=blanks)
    everything = [page for row in copies.values() for copy in row for page in copy.pages.values()]
    if not any(found is not None for _, found in everything):
        raise _Refused("scanned" if all(code == "scanned" for _, code in failed) else "layout_unknown")
    for key in MAIN_FORMS:
        if key in copies and not any(found for copy in copies[key] for _, found in copy.pages.values()):
            raise _Refused(next(code for (k, code) in failed if k == key))
    for (key, why), numbers in sorted(failed.items()):
        problems.append(_problem("pages_not_read", form=key, pages=numbers, why=why))

    private = _Private()
    other_dates = False
    for key, row in copies.items():
        texts = {f.line for f in federal_pack(key, year).fields if f.type == "text"}
        for copy in row:
            for _, found in copy.pages.values():
                for line, raw in found.raw.items() if found else ():
                    if line in texts and raw.strip():
                        private.learn(line, raw)
                        other_dates |= line.startswith(("fiscal_year.", "other_tax_year.", "tax_period."))
    if other_dates:
        problems.append(_problem("not_calendar_year"))

    forms: dict[str, FiledForm] = {}
    more: dict[str, list[FiledForm]] = {}
    for key, row in copies.items():
        kept: list[tuple[FiledForm, list[ReadProblem]]] = []
        for copy in row:
            notes: list[ReadProblem] = []
            form = _form_of(key, year, copy, private, notes)
            twin = next((i for i, (other, _) in enumerate(kept) if _same_copy(form, other)), None)
            if twin is None:
                kept.append((form, notes))
            elif len(form.unread) < len(kept[twin][0].unread):
                kept[twin] = (form, notes)
        kept = [k for k in kept if _has_content(k[0])] or kept
        if len(kept) > 1:
            if key in MAIN_FORMS:
                raise _Refused("two_returns", forms=[key])
            problems.append(_problem("several_copies", form=key, count=len(kept)))
            more[key] = [form for form, _ in kept[1:]]
        forms[key] = kept[0][0]
        problems += [note for _, notes in kept for note in notes]
    mains = [key for key in MAIN_FORMS if key in forms and _has_content(forms[key])]
    if len(mains) > 1:
        raise _Refused("two_returns", forms=mains)
    if not any(_has_content(form) for form in forms.values()):
        raise _Refused("empty_form")
    status = None
    if mains:
        status = _status_of(forms[mains[0]], problems)
    else:
        problems.append(_problem("main_form_missing"))
        for key in MAIN_FORMS:
            forms.pop(key, None)
    return FiledReturn(ok=True, form=MAIN_FORMS[mains[0]] if mains else None, year=year, filing_status=status,
                       forms=forms, copies=more, problems=problems)


def read_return_bytes(data: bytes, year: int = 2025) -> FiledReturn:
    """Read a PDF in THIS process. Only for a file this program made; :func:`read_return` is the way in for a file a
    person gives, because a hostile PDF can hang or crash the parsers."""
    noisy = [logging.getLogger("pypdf"), logging.getLogger("pypdfium2")]
    levels = [log.level for log in noisy]
    for log in noisy:  # a parser's warning can quote the file
        log.setLevel(logging.CRITICAL + 1)
    try:
        return _read(data, year)
    except _Refused as exc:
        return _refusal(exc.problem)
    except MemoryError:
        return _refusal(_problem("too_much_memory"))
    except Exception:  # noqa: BLE001 - every parser error means the same to the person, and its text may quote the file
        return _refusal(_problem("damaged"))
    finally:
        for log, level in zip(noisy, levels):
            log.setLevel(level)


# ── the separate process ─────────────────────────────────────────────────────


def _peak_mb() -> float:
    """The most memory this program has held. On Linux ``ru_maxrss`` does not say that: it is kept over execve, so a
    child begins at the peak of the program that started it (getrusage(2), NOTES). VmHWM belongs to the child alone."""
    try:
        with open("/proc/self/status", "rb") as status:
            return next(int(line.split()[1]) for line in status if line.startswith(b"VmHWM:")) / 2**10
    except (OSError, StopIteration, ValueError):
        pass  # no /proc: macOS
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 2**20 if sys.platform == "darwin" else peak / 2**10


def _limit_self(seconds: float, memory_mb: int, parent: int) -> None:
    """Caps the operating system holds the worker to, and a watch on its memory (macOS ignores RLIMIT_AS) and on the program
    that waits for it: however that one ended, nobody wants the answer any more."""
    try:
        import resource
    except ImportError:  # Windows: the parent's clock is the only limit
        return
    hard = memory_mb * 2**20
    wanted = [(resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CPU, int(seconds) + 2)]
    if sys.platform != "darwin":
        wanted.append((resource.RLIMIT_AS, 2 * hard))

    def check() -> None:
        if _peak_mb() > memory_mb:
            os._exit(_OUT_OF_MEMORY)
        if os.getppid() != parent:
            os._exit(0)

    def watch() -> None:
        while True:
            check()
            time.sleep(0.02)

    # The watch before the caps: under a small RLIMIT_AS there is no room left for a thread's stack.
    check()
    threading.Thread(target=watch, daemon=True).start()
    for what, limit in wanted:
        try:
            resource.setrlimit(what, (limit, limit))
        except (ValueError, OSError):
            pass


def _worker(year: int, seconds: float, memory_mb: int, parent: int) -> None:
    """Read one PDF from standard input and write a FiledReturn as JSON to standard output."""
    logging.disable(logging.CRITICAL)
    _limit_self(seconds, memory_mb, parent)
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    result = _refusal(_problem("too_big", limit_mb=MAX_BYTES // 2**20)) if len(data) > MAX_BYTES else \
        read_return_bytes(data, year)
    sys.stdout.buffer.write(result.model_dump_json().encode())
    sys.stdout.flush()
    os._exit(0)  # skip the parsers' teardown


_START = ("import json,sys;a=json.loads(sys.argv[1]);sys.path[:0]=a[0];"
          "from taxfill_core.read_return import _worker;_worker(*a[1:])")


def _feed(process: subprocess.Popen, data: bytes) -> None:
    """Give the worker the file through its standard input. A worker that died, or was killed, takes no more of it."""
    with contextlib.suppress(OSError, ValueError):
        process.stdin.write(data)
    with contextlib.suppress(OSError, ValueError):
        process.stdin.close()


def read_return(pdf: str | Path | bytes, year: int = 2025, *, timeout: float = TIME_LIMIT, memory_mb: int = MEMORY_MB,
                stop: threading.Event | None = None) -> FiledReturn:
    """Read a filed return from a PDF, in a separate process. Never raises for what the file holds: a file that cannot
    be read gives ``ok`` False with a code of :data:`BLOCKING_CODES`.

    ``pdf`` is a path, or the bytes of the file: those go to the worker through a pipe and never touch the disk. The
    worker gets the open file, not its path; it has no environment but where the data and the cached blanks are,
    may write no file, and is killed at ``timeout`` seconds or ``memory_mb`` of memory. Another thread can set ``stop``
    when nobody waits for the answer any more: the worker is killed then, and what comes back means nothing.
    """
    data = pdf if isinstance(pdf, bytes) else None
    if data is not None:
        if len(data) > MAX_BYTES:
            return _refusal(_problem("too_big", limit_mb=MAX_BYTES // 2**20))
        handle: Any = contextlib.nullcontext(subprocess.PIPE)
    else:
        path = user_path(pdf)
        try:
            about = path.stat()
            if not stat.S_ISREG(about.st_mode):
                return _refusal(_problem("file_missing"))
            if about.st_size > MAX_BYTES:
                return _refusal(_problem("too_big", limit_mb=MAX_BYTES // 2**20))
            handle = path.open("rb")
        except OSError:
            return _refusal(_problem("file_missing"))
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR", "TEMP")}
    env["TAXFILL_BLANKS_CACHE"] = str(default_cache_dir())
    env["TAXFILL_DATA_DIR"] = str(data_root())
    arguments = json.dumps([[p for p in sys.path if p], int(year), float(timeout), int(memory_mb), os.getpid()])
    with handle as source:
        process = subprocess.Popen(  # noqa: S603 - this interpreter, fixed code
            [sys.executable, "-I", "-B", "-c", _START, arguments], stdin=source, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, start_new_session=os.name == "posix",
        )
    if data is not None:
        threading.Thread(target=_feed, args=(process, data), daemon=True).start()
    answer: list[bytes] = []
    taker = threading.Thread(target=lambda: answer.append(process.stdout.read(_MAX_ANSWER + 1)), daemon=True)
    taker.start()
    end = time.monotonic() + timeout
    while taker.is_alive() and (left := end - time.monotonic()) > 0 and not (stop is not None and stop.is_set()):
        taker.join(left if stop is None else min(left, 0.05))
    late = taker.is_alive()
    if not late:
        try:
            process.wait(2)
        except subprocess.TimeoutExpired:
            late = True
    if late:
        process.kill()
        process.wait()
        taker.join(2)
    process.stdout.close()
    if late:
        return _refusal(_problem("too_slow"))
    code = process.returncode
    if code == _OUT_OF_MEMORY:
        return _refusal(_problem("too_much_memory"))
    if hasattr(signal, "SIGXCPU") and code == -signal.SIGXCPU:
        return _refusal(_problem("too_slow"))
    if code != 0 or not answer or len(answer[0]) > _MAX_ANSWER:
        return _refusal(_problem("reader_failed"))
    try:
        return FiledReturn.model_validate_json(answer[0])
    except ValidationError:
        return _refusal(_problem("reader_failed"))


# ── typed lines, and several results as one ──────────────────────────────────


def _form_key(form: str) -> str | None:
    if form in KEY_LINES:
        return form
    return next((key for key, name in MAIN_FORMS.items() if name == form.strip().upper()), None)


def filed_from_entries(form: str, entries: Mapping[str, object], *, year: int = 2025,
                       filing_status: str | None = None) -> FiledReturn:
    """The lines a person typed from their copy, checked against the form pack.

    ``form`` is "1040", "1040-NR" or a key of :data:`KEY_LINES` (``sched_nec``); use :func:`combine` for a return with
    schedules. ``filing_status`` takes "mfj" or "married_filing_jointly". A value is an amount as printed ("1,234", "(500)", "-0-") or a number; None or "" means "not given" and
    the line stays in ``unread``, never a zero. Every wrong entry is reported at once, by line name only.
    """
    key = _form_key(form)
    if key is None:
        return _refusal(_problem("unknown_form"))
    if year not in SUPPORTED_YEARS:
        return _refusal(_problem("year_not_supported", year=int(year)))
    money = {f.line: f for f in federal_pack(key, year).fields if f.type == "money"}
    wrong: list[ReadProblem] = []
    lines: dict[str, FiledLine] = {}
    cents = 0
    for line, value in entries.items():
        if line not in money:
            # The name itself came from the caller: repeat it only when it looks like a line.
            wrong.append(_problem("unknown_line", line=line if re.fullmatch(r"[0-9a-z_.]{1,24}", str(line)) and
                                  not re.search(r"[0-9]{5}", str(line)) else "?"))
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
            wrong.append(_problem("not_an_amount", line=line))
            continue
        text = value.strip() if isinstance(value, str) else format(Decimal(str(value)), "f")
        if len(re.sub(r"\D", "", text.split(".")[0])) >= _ID_DIGITS:
            wrong.append(_problem("amount_too_large", line=line))
            continue
        amount = _amount(money[line], text, _Private())
        if amount is None:
            wrong.append(_problem("not_an_amount", line=line))
            continue
        cents += amount[1]
        lines[line] = FiledLine(raw=text, amount=amount[0], how="typed")
    filing_status = _STATUS.get(filing_status, filing_status) if filing_status is not None else None
    if filing_status is not None and (key not in MAIN_FORMS or not _status_fits(key, year, filing_status)):
        wrong.append(_problem("unknown_filing_status"))
    if not lines and not wrong:
        wrong.append(_problem("nothing_entered"))
    if wrong:
        return _refusal(*wrong)
    problems = [_problem("cents", form=key, count=cents)] if cents else []
    if key not in MAIN_FORMS:
        problems.append(_problem("main_form_missing"))
    elif filing_status is None:
        problems.append(_problem("filing_status_missing"))
    return FiledReturn(
        ok=True, form=MAIN_FORMS.get(key), year=year, filing_status=filing_status, problems=problems,
        forms={key: FiledForm(lines=lines, unread=[line for line in money if line not in lines])},
    )


def _status_fits(key: str, year: int, status: str) -> bool:
    options = {f.line.split(".", 1)[1] for f in federal_pack(key, year).fields
               if f.type == "checkbox" and f.line.startswith("filing_status.")}
    return status in {_STATUS[o] for o in options if o in _STATUS}


def combine(parts: Sequence[FiledReturn]) -> FiledReturn:
    """Several readings as one return: the main form and its schedules in separate files, or typed form by form.

    A part that was refused refuses the whole (nothing is dropped in silence). Two main forms with different content
    are ``two_returns``; a second copy of a schedule goes to ``copies``.
    """
    blocked = [p for part in parts for p in part.problems if p.blocking]
    if blocked or not parts:
        return _refusal(*(blocked or [_problem("nothing_entered")]))
    if len({part.year for part in parts}) > 1:
        return _refusal(_problem("other_year", year=next(p.year for p in parts if p.year != parts[0].year)))
    gathered: dict[str, list[FiledForm]] = {}
    for part in parts:
        for key, form in [*part.forms.items(), *((k, f) for k, row in part.copies.items() for f in row)]:
            row = gathered.setdefault(key, [])
            twin = next((i for i, other in enumerate(row) if _same_copy(form, other)), None)
            if twin is None:
                row.append(form)
            elif len(form.unread) < len(row[twin].unread):
                row[twin] = form
    mains = [key for key in MAIN_FORMS if key in gathered]
    if len(mains) > 1 or any(len(gathered[key]) > 1 for key in mains):
        return _refusal(_problem("two_returns", forms=mains))
    about_whole = {"main_form_missing", "several_copies"}
    problems: list[ReadProblem] = []
    for problem in (p for part in parts for p in part.problems if p.code not in about_whole):
        if problem not in problems:
            problems.append(problem)
    problems += [_problem("several_copies", form=key, count=len(row)) for key, row in gathered.items() if len(row) > 1]
    if not mains:
        problems.append(_problem("main_form_missing"))
    main = next((part for part in parts if part.form is not None), None)
    return FiledReturn(
        ok=True, form=main.form if main else None, year=parts[0].year,
        filing_status=next((part.filing_status for part in parts if part.filing_status), None),
        forms={key: row[0] for key, row in gathered.items()},
        copies={key: row[1:] for key, row in gathered.items() if len(row) > 1}, problems=problems,
    )
