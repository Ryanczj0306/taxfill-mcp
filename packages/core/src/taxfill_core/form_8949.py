"""Form 8949, Sales and Other Dispositions of Capital Assets: every row, page and copy (Phase K P1-09b).

``form_8949`` is the calc op for the Form 8949 half of walkthrough finding P1-09 (the Schedule D totals were the
agent's own arithmetic). It routes each sale to a Part, a box and a row, or to Schedule D's Exception 1 lines, works
each row and each page's line 2 totals in whole dollars, splits the rows into as many copies of the form as the boxes
need, and hands Schedule D the exact arguments calc op ``schedule_d`` takes. TY2023-2025 are filing-grade; TY2026 is a
rehearsal on the DRAFT face. Interface: docs/dev/P1-09-INVESTMENT.md, "Op form_8949".

Read 2026-12-17 off the faces (irs-prior/f8949--2023/2024/2025.pdf; irs-dft/f8949--dft.pdf, "Form 8949 (2026)
Created 4/1/26") and the instructions (irs-prior/i8949--2023/2024/2025.pdf), with Schedule D's instructions
(irs-prior/i1040sd--<year>.pdf; for 2026 the draft irs-dft/i1040sd--dft.pdf, "Dec 2, 2026") and Pub. 550 (2025):

* THERE ARE NO 2026 INSTRUCTIONS FOR FORM 8949. irs-prior/i8949--2026.pdf does not exist, and the file at
  irs-dft/i8949--dft.pdf (sha256 357c6bc4...) is titled "2025 Instructions for Form 8949", footer "Oct 15, 2025": the
  TY2025 early-release draft, not a 2026 one. The 2026 draft face prints the 2025 revision's words with the year
  changed (no box, row or line moved). So TY2026 runs on the 2025 FINAL instructions' rules plus the one change the
  2026 draft Schedule D instructions announce: "New Code F. Use Code F to represent the end of the temporary deferral
  period for a QOF. See Form 8949 instructions for additional information." Every 2026 result says so in ``confirm``.
* Boxes. 2023-2024 print three per Part: "(A) Short-term transactions reported on Form(s) 1099-B showing basis was
  reported to the IRS", "(B) ... showing basis wasn't reported to the IRS", "(C) Short-term transactions not reported
  to you on Form 1099-B" (D, E, F the same for long-term). 2025 adds three more per Part (What's New: "New boxes G,
  H, and I for short-term digital asset transactions ... Do not use box C to report short-term digital asset
  transactions"): "(G) Short-term transactions reported on Form(s) 1099-DA showing basis was reported to the IRS",
  "(H) ... 1099-DA showing basis was not reported to the IRS", "(I) Short-term digital asset transactions not reported
  to you on Form 1099-DA or Form 1099-B" (J, K, L long-term), and box C becomes "other than digital asset
  transactions". So a Form 1099-DA before TY2025 is REFUSED, and a digital asset on no statement is box C/F through
  2024, box I/L from 2025. The boxes that exist, their face order and the rows per page (14 through 2024, 11 from
  2025) are read off the year's f8949 pack, never typed.
* Term. i8949: "To figure the holding period, begin counting on the day after you received the property and include
  the day you disposed of it"; Pub. 550 (2025), Holding Period: "If you hold investment property more than 1 year,
  any capital gain or loss is a long-term capital gain or loss. If you hold the property 1 year or less, any capital
  gain or loss is a short-term capital gain or loss. To determine how long you held the investment property, begin
  counting on the date after the day you acquired the property. The day you disposed of the property is part of your
  holding period." So a sale ON the anniversary of the acquisition is short-term and the day after is long-term.
  Inherited property: "report the sale or exchange on Part II ... Enter "INHERITED" in column (b)". Stock bought on
  several dates: "you may report the sale on one row and enter "VARIOUS" in column (b). However, you must still report
  the short-term gain (or loss) on the sale on Part I and the long-term gain (or loss) on Part II", so a VARIOUS row
  needs its ``term``. A February 29 acquisition has no anniversary: sold on February 28 or March 1 of the next year
  the two readings of "1 year" disagree, and so do they for a February 28 acquisition sold on the next leap day (the
  anniversary says long, counting a year from March 1 says short); those sales need an explicit ``term``.
* Tacked holding periods. Column (b) is "the date you acquired the property", but the holding period can start
  earlier. Pub. 550 (2025), Holding Period: "Your holding period for substantially identical stock or securities you
  acquire in a wash sale includes the period you held the old stock or securities"; a gift with the donor's basis,
  "your holding period is considered to have started on the same day the donor's holding period started"; likewise
  a nontaxable trade, a nontaxable stock dividend or spin-off, nontaxable stock rights and a qualified small business
  stock rollover (``_TACKING`` quotes each). ``holding_period_start`` (with ``holding_period_basis``, the reason) moves
  the start of the count, by the same rules, while column (b) keeps ``date_acquired``; a ``confirm`` quotes the rule
  the reason names.
* Columns (b) and (c) print "(Mo., day, yr.)": dates are written MM/DD/YYYY. Column (f): "If more than one code
  applies, enter all the codes that apply in alphabetical order (for example, "BOQ"). Don't separate the codes by a
  space or comma." Column (g): "If you entered more than one code in column (f) on the same row, enter the net
  adjustment in column (g)". Column (h): "First, subtract the cost or other basis in column (e) from the proceeds
  (sales price) in column (d). Then take into account any adjustments in column (g)". Rounding Off to Whole Dollars:
  "If you do round to whole dollars, round all amounts. To round, drop cent amounts under 50 cents and increase cent
  amounts over 49 cents to the next dollar": each row's (d), (e) and (g) are rounded on their own, (h) is figured from
  the rounded columns, and line 2 adds the rows ("Totals. Add the amounts in columns (d), (e), (g), and (h)"). On a
  coded row (g) takes up the rounding difference, with a ``confirm``: an exact (h) of 0 prints 0, and a printed (h)
  of the wrong sign, or nonzero for an exact (h) that rounds to 0, prints the exact (h) rounded.
* The column (f) codes, "How To Complete Form 8949, Columns (f) and (g)" — the same eighteen letters in 2023, 2024 and
  2025 (B C D E H L M N O P Q R S T W X Y Z; 2026 adds F), each with the column (g) entry the table prints:
  B basis shown is incorrect: box B/E/H/K "enter the correct basis in column (e), and enter -0- in column (g)", box
  A/D/G/J the Worksheet for Basis Adjustments ("as a negative number" / "as a positive number"); B corrects the basis
  a Form 1099-B / 1099-DA shows, so it is refused on box C/F/I/L (no such statement); C collectibles "Enter -0- in column (g)"; D accrued market discount, the
  worksheet's "Enter it as a negative amount ... If zero or less, enter -0-"; E selling expenses / option premiums,
  either sign; H main-home exclusion "as a negative number"; L nondeductible loss "as a positive number"; N nominee,
  "As a result of this adjustment, the amount in column (h) should be zero"; O other adjustment, either sign; Q, R, X
  exclusions and postponed gain "as a negative number"; S (Schedule D instructions, section 1244 stock) "enter the
  loss you claimed on Form 4797 for this transaction. Enter it as a positive number"; T type of gain incorrect "enter
  -0- in column (g)"; W wash sale "enter the amount of the nondeductible loss as a positive number in column (g) ...
  If no part of the loss is a nondeductible loss from a wash sale transaction, enter -0- in column (g)". A
  nondeductible or claimed-elsewhere loss (L, S, W) cannot be more than the row's loss. REFUSED as outside this op:
  M (Exception 2 and the special provision's summary rows: "You report multiple transactions on a single row"), P
  (a nonresident alien, foreign trust, estate or corporation selling a partnership interest: Form 1040-NR is out of
  scope), Y and Z (QOF rows: "In column (a), enter only the employer identification number (EIN) of the QOF ... Leave
  columns (c), (d), and (e) blank", not a sale row) and 2026's F (QOF end of deferral; no 2026 Form 8949 instructions
  say how to enter it). A letter not in the year's table is REFUSED.
* T and the 1099-B. "You received a Form 1099-B ... and the type of gain (or loss) shown in box 2 ... is incorrect":
  ``reported_term`` (box 2 as printed) that disagrees with the term the caller states (``term``, or
  ``holding_period_start``) adds code T, amount -0-, on the CORRECT Part. When it disagrees with the dates and the
  caller states neither, the statement may be right (a tacked holding period) or wrong (code T): REFUSED, naming
  both ways out. INHERITED is long-term by rule, so its box 2 "short" takes code T.
* Exception 1 (i8949, Line 1; Schedule D instructions, Lines 1a and 8a): Form 8949 is not required for transactions
  "(other than sales of collectibles) for which: You received a Form 1099-B (or substitute statement) that shows basis
  was reported to the IRS and doesn't show any adjustments in box 1f or 1g; The Ordinary box in box 2 isn't checked;
  You don't need to make any adjustments to the basis or type of gain (or loss) ...; and You aren't electing to defer
  income due to an investment in a QOF". From 2025 the same bullets name "a Form 1099-DA (or substitute statement)
  that shows basis was reported to the IRS and doesn't show any adjustments in box 1h or 1i" and "The Ordinary box in
  box 6 on Form 1099-DA isn't checked", and the Schedule D face's line 1a reads "Totals for all short-term
  transactions reported on Form 1099-B or Form 1099-DA for which basis was reported to the IRS and for which you have
  no adjustments": so a basis-reported 1099-DA lot with no code QUALIFIES from TY2025 (boxes G and J). Those totals
  add the lots with their cents and round once ("If you have to add two or more amounts ... include cents when adding
  the amounts and round off only the total"). The choice is per transaction ("You can report on line 1a ... the
  aggregate totals from any transactions"): ``exception_1`` sets it for the call, a transaction's own ``exception_1``
  overrides it. A term whose eligible lots are split between line 1a / 8a and Form 8949 gets a ``confirm``: the face
  says "if you choose to report all these transactions on Form 8949, leave this line blank".
* Copies. "Complete as many copies of Part I as you need to report all transactions of each type", "Check only one
  box on each Part I", and "Include on your Schedule D the totals from all your Parts I and II": copy n carries the
  n-th Part I page and the n-th Part II page (pages in the face's box order, then page number). Each page's line 2
  goes to the Schedule D row the face names: "line 1b (if Box A or Box G above is checked), line 2 (if Box B or Box H
  above is checked), or line 3 (if Box C or Box I above is checked)"; "line 8b (if Box D or Box J ...), line 9 (if
  Box E or Box K ...), or line 10 (if Box F or Box L ...)". Those Schedule D lines are checked against the year's
  sched_d pack before any text names them.

Facts the op will not guess are REFUSED (a ``ValueError`` starting "form_8949 REFUSED:" with no number): a missing or
null basis (0 is taken, with a ``confirm`` entry, a stronger one on box B/E/H/K where an RSU / ESPP basis left at 0
taxes the wages twice), an amount string not written as digits with optional comma thousands groups and a dot before
the cents ("1,234.56"; "1.234,56", "12,34.50", "1e3", "(1,234)" are refused), a repeated ``id``, a row equal to
another in description, both dates, term, proceeds, basis, reporting and adjustments unless BOTH carry
``allow_identical`` (a statement imported twice), a sale outside ``year``, an acquisition after the sale, negative
proceeds or basis, every code rule above, VARIOUS without ``term``, INHERITED with ``term`` "short", a ``term`` the
dates (or ``holding_period_start``) contradict, a ``reported_term`` the dates contradict with neither ``term`` nor
``holding_period_start``, ``holding_period_start`` after ``date_acquired``, without ``holding_period_basis`` or on a
VARIOUS / INHERITED row, the leap-day ambiguity without ``term``, and a year with no f8949 pack. Identity (name, SSN)
never enters a result: the caller adds it to each copy's ``lines``. Every ``schedule_d_input`` entry carries the
call's ``year``.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation, load_knowledge

FORM_KEY = "f8949"
OP = "form_8949"

# Part -> the pack's key prefix. The face prints Part I "Short-Term" on page 1 and Part II "Long-Term" on page 2.
_PART_PREFIX = {"short": "short_term", "long": "long_term"}
_PART_NAME = {"short": "I", "long": "II"}

# The box each kind of sale takes, by the face's box text (2025 face quoted; 2023-2024 have only A-F):
# (term, reported_on, basis reported to the IRS | digital asset on no statement) -> box letter.
_BOX_FOR: dict[tuple[str, str, bool], str] = {
    ("short", "1099-B", True): "a",    # (A) "reported on Form(s) 1099-B showing basis was reported to the IRS"
    ("short", "1099-B", False): "b",   # (B) "reported on Form(s) 1099-B showing basis was not reported to the IRS"
    ("short", "none", False): "c",     # (C) "other than digital asset transactions, not reported to you on ..."
    ("short", "1099-DA", True): "g",   # (G) "reported on Form(s) 1099-DA showing basis was reported to the IRS"
    ("short", "1099-DA", False): "h",  # (H) "reported on Form(s) 1099-DA showing basis was not reported to the IRS"
    ("short", "none", True): "i",      # (I) "Short-term digital asset transactions not reported to you on ..."
    ("long", "1099-B", True): "d",
    ("long", "1099-B", False): "e",
    ("long", "none", False): "f",
    ("long", "1099-DA", True): "j",
    ("long", "1099-DA", False): "k",
    ("long", "none", True): "l",
}
_BASIS_REPORTED_BOXES = frozenset("adgj")      # the boxes the face's Note sends to Schedule D lines 1a / 8a
_BASIS_NOT_REPORTED_BOXES = frozenset("behk")
_NO_STATEMENT_BOXES = frozenset("cfil")
# The Schedule D row each box's line 2 total goes to, as the f8949 face prints it on its line 2 (see the docstring);
# checked against the year's sched_d pack keys before use. Exception 1 totals go to the two "a" lines.
_SCHED_D_ROW = {"a": "1b", "g": "1b", "b": "2", "h": "2", "c": "3", "i": "3",
                "d": "8b", "j": "8b", "e": "9", "k": "9", "f": "10", "l": "10"}
_SCHED_D_DIRECT = {"short": "1a", "long": "8a"}

# Column (f) codes per year: the IF/THEN table "How To Complete Form 8949, Columns (f) and (g)". Read off
# irs-prior/i8949--2023.pdf pp. 8-10, i8949--2024.pdf pp. 8-10 and i8949--2025.pdf pp. 8-11 (all three print the same
# eighteen letters); 2026 has no Form 8949 instructions, so it is 2025's table plus code F from the 2026 draft
# Schedule D instructions' What's New.
_CODES_2023_2025 = frozenset("BCDEHLMNOPQRSTWXYZ")
_YEAR_CODES: dict[int, frozenset[str]] = {2023: _CODES_2023_2025, 2024: _CODES_2023_2025, 2025: _CODES_2023_2025,
                                          2026: _CODES_2023_2025 | {"F"}}
# How column (g) must read for each code this op takes (the table's "AND..." column, quoted in the docstring).
_SIGN = {
    "B": "basis",          # box B/E/H/K: -0-; box A/D/G/J: the worksheet (either sign); box C/F/I/L: refused
    "C": "zero", "T": "zero",
    "D": "nonpositive",
    "E": "any", "O": "any",
    "H": "negative", "Q": "negative", "R": "negative", "X": "negative",
    "L": "positive", "S": "positive",
    "W": "wash",           # positive, or -0- when none of the 1099-B's box 1g loss is a wash-sale loss
    "N": "nominee",        # column (h) comes to zero
}
_SIGN_WORDS = {
    "zero": "must be 0 (\"enter -0- in column (g)\")",
    "nonpositive": "must be negative or 0 (\"Enter it as a negative amount ... If zero or less, enter -0-\")",
    "negative": "must be a negative number (\"as a negative number (in parentheses) in column (g)\")",
    "positive": "must be a positive number (\"as a positive number in column (g)\")",
}
_OUT_OF_SCOPE = {
    "M": "code M marks a summary row (\"You report multiple transactions on a single row, as described in Exception 2 "
         "or Special provision for certain corporations, partnerships, securities dealers, and other qualified "
         "entities\"); this op reports every transaction on its own row, so pass the transactions themselves",
    "P": "code P is for \"a nonresident alien individual, foreign trust, foreign estate, or foreign corporation who sold "
         "or exchanged an interest in a partnership engaged in a U.S. trade or business\" (Schedule P, Form 1040-NR); "
         "Form 1040-NR filers are outside this op",
    "Y": "code Y reports gain previously deferred in a qualified opportunity fund (\"Put the EIN of the QOF investment "
         "you are selling in column (a)\", box C/I or F/L only, with Form 8997); QOF rows are outside this op",
    "Z": "code Z is a QOF deferral election row (\"In column (a), enter only the employer identification number (EIN) "
         "of the QOF ... Leave columns (c), (d), and (e) blank\"), not a sale; QOF rows are outside this op",
    "F": "code F is new for 2026 (\"Use Code F to represent the end of the temporary deferral period for a QOF. See "
         "Form 8949 instructions for additional information\", draft Instructions for Schedule D (2026)) and no 2026 "
         "Form 8949 instructions are published to say how to enter it; QOF rows are outside this op",
}

# A holding period that starts before column (b)'s date ("tacked"). Pub. 550 (2025), Chapter 4, Holding Period, names the
# cases; each entry is (the case, words in holding_period_basis that name it, the sentences the confirm quotes), read
# off irs-prior/p550--2025.pdf (text layout irs-prior_p550--2025.txt, lines cited per entry). Column (b) still prints
# "the date you acquired the property" (i8949 (2025), Column (b)—Date Acquired).
_TACKING: tuple[tuple[str, tuple[str, ...], str], ...] = (
    # irs-prior_p550--2025.txt:6052-6054 (Holding Period) and :6321-6323 (Wash Sales)
    ("a wash sale", ("wash",),
     "\"Wash sales. Your holding period for substantially identical stock or securities you acquire in a wash sale "
     "includes the period you held the old stock or securities.\" and \"Your holding period for the new stock or "
     "securities includes the holding period of the stock or securities sold.\" Only the old shares' own holding "
     "period is added: holding_period_start is column (b)'s date moved back by the days the old shares were held, so "
     "the days between the old sale and the new purchase do not count."),
    # irs-prior_p550--2025.txt:6017-6023
    ("a gift", ("gift", "donor"),
     "\"Property received as a gift. If you receive a gift of property and your basis is determined by the donor's "
     "adjusted basis, your holding period is considered to have started on the same day the donor's holding period "
     "started. If your basis is determined by the fair market value of the property, your holding period starts on "
     "the day after the date of the gift.\""),
    # irs-prior_p550--2025.txt:6010-6015
    ("a nontaxable trade", ("nontaxable exchange", "nontaxable trade", "tax-free exchange", "like-kind", "like kind",
                            "1031", "merger", "reorganization", "reorganisation"),
     "\"Nontaxable trades. If you acquire investment property in a trade for other investment property and your basis "
     "for the new property is determined, in whole or in part, by your basis in the old property, your holding period "
     "for the new property begins on the day following the date you acquired the old property.\""),
    # irs-prior_p550--2025.txt:6022-6029 (right column)
    ("a stock dividend or spin-off", ("stock dividend", "spin-off", "spinoff", "spin off"),
     "\"Stock dividends. The holding period for stock you received as a taxable stock dividend begins on the date of "
     "distribution. The holding period for new stock you received as a nontaxable stock dividend begins on the same "
     "day as the holding period of the old stock. This rule also applies to stock acquired in a spin-off, which is a "
     "distribution of stock or securities in a controlled corporation.\""),
    # irs-prior_p550--2025.txt:6031-6035 (right column)
    ("nontaxable stock rights", ("stock right", "stock rights", "rights offering", "rights issue"),
     "\"Nontaxable stock rights. Your holding period for nontaxable stock rights includes the holding period of the "
     "underlying stock. The holding period for stock acquired through the exercise of stock rights begins on the date "
     "the right was exercised.\""),
    # irs-prior_p550--2025.txt:6056-6060
    ("a qualified small business stock rollover", ("small business", "qsb", "1045", "1202"),
     "\"Qualified small business stock. Your holding period for stock you acquired in a tax-free rollover of gain from "
     "a sale of qualified small business stock, described later under Gains on Qualified Small Business Stock, "
     "includes the period you held the old stock.\""),
)
# irs-prior_p550--2025.txt:6038-6045: quoted with the gift entry when the lot is a digital asset.
_DIGITAL_GIFT = ("\"Holding period of digital assets received as a gift. Your holding period in virtual currency "
                 "received as a gift includes the time that the virtual currency was held by the person from whom you "
                 "received the gift. However, if you do not have documentation substantiating that person's holding "
                 "period, then your holding period begins the day after you receive the gift.\"")

_INSTRUCTIONS_URL = {
    2023: "https://www.irs.gov/pub/irs-prior/i8949--2023.pdf",
    2024: "https://www.irs.gov/pub/irs-prior/i8949--2024.pdf",
    2025: "https://www.irs.gov/pub/irs-prior/i8949--2025.pdf",
    2026: "https://www.irs.gov/pub/irs-prior/i8949--2025.pdf",       # the rules applied to the 2026 draft face
}
_SCHED_D_INSTRUCTIONS_URL = {
    2023: "https://www.irs.gov/pub/irs-prior/i1040sd--2023.pdf",
    2024: "https://www.irs.gov/pub/irs-prior/i1040sd--2024.pdf",
    2025: "https://www.irs.gov/pub/irs-prior/i1040sd--2025.pdf",
    2026: "https://www.irs.gov/pub/irs-dft/i1040sd--dft.pdf",
}
_DRAFT_I8949_URL = "https://www.irs.gov/pub/irs-dft/i8949--dft.pdf"
_PUB550_URL = "https://www.irs.gov/pub/irs-prior/p550--2025.pdf"

_TX_KEYS = {"id", "source", "description", "date_acquired", "date_sold", "proceeds", "cost_basis", "reported_on",
            "basis_reported_to_irs", "term", "reported_term", "digital_asset", "adjustments", "allow_identical",
            "exception_1", "holding_period_start", "holding_period_basis"}
_REPORTED_ON = {"1099-B": "1099-B", "1099-DA": "1099-DA", "NONE": "none"}
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# An amount given as text: an optional minus and dollar sign, digits either plain or in comma groups of three, and a
# dot before the cents. Anything else is refused, never re-read: "1.234,56" (a decimal comma), "12,34.50" (a broken
# group), "1e3", "$ 1,234.56" and "(1,234)" each have a second reading, and stripping every comma would turn the
# decimal-comma "12,34" (12.34) into 1,234.
_AMOUNT_TEXT = re.compile(r"^-?\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$")
_COLUMNS = ("a", "b", "c", "d", "e", "f", "g", "h")
_MONEY_COLUMNS = ("d", "e", "g", "h")


class Form8949Page(BaseModel):
    """One Part I or Part II page: one box, up to the year's rows per page, and its line 2 totals."""

    model_config = ConfigDict(extra="forbid")

    part: Literal["I", "II"]
    box: str = Field(description="The box checked on this Part, as printed (\"A\" ... \"L\").")
    page_of_box: int
    pages_of_box: int
    form_key: str = Field(description="The copy that carries this page (\"f8949\", \"f8949_2\", ...).")
    transaction_ids: list[str]
    codes: list[str] = Field(description="Every column (f) code on the page, alphabetical.")
    totals: dict[str, int] = Field(description="Line 2: d, e, g, h (g is 0 when no row has an adjustment).")


class Form8949Copy(BaseModel):
    """One Form 8949 to file: the n-th Part I page and the n-th Part II page."""

    model_config = ConfigDict(extra="forbid")

    form_key: str = Field(description="\"f8949\" for the first copy, then \"f8949_2\", \"f8949_3\", ...")
    short_term_box: str | None
    long_term_box: str | None
    lines: dict[str, bool | int | str] = Field(
        description="Keyed by the f8949 pack's own line keys: the checked box, the rows (columns f and g only when "
                    "the row has a code) and line 2. Add name and identifying_number, then fill_form(form='f8949')."
    )
    independent: dict[str, int] = Field(description="The money lines filled: verify_form's `independent`.")


class Form8949Transaction(BaseModel):
    """Where one transaction went."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source: str
    term: Literal["short", "long"]
    route: str = Field(description="\"form_8949\", or the Schedule D line its Exception 1 total joins (\"1a\"/\"8a\").")
    box: str | None
    form_key: str | None
    row: str | None = Field(description="The row's pack key prefix, e.g. short_term.1.row03.")
    codes: str = Field(description="Column (f), alphabetical (empty when none).")
    columns: dict[str, int] | None = Field(description="The row's d, e, g (with a code), h in whole dollars.")


class Form8949Result(BaseModel):
    """Result of :func:`form_8949`: every Form 8949 row, page and copy, and Schedule D's inputs."""

    model_config = ConfigDict(extra="forbid")

    year: int
    rows_per_page: int = Field(description="Transaction rows per Part, read off the year's f8949 pack.")
    pages: list[Form8949Page]
    copies: list[Form8949Copy]
    exception_1_ids: list[str] = Field(description="Transactions reported on Schedule D lines 1a / 8a, not Form 8949.")
    schedule_d_input: dict[str, Any] = Field(
        description="{form_8949_pages: [...], direct: {\"1a\": {d, e, transaction_ids}, \"8a\": {...}}}, only the "
                    "non-empty entries: the exact arguments calc op schedule_d takes."
    )
    transactions: list[Form8949Transaction]
    confirm: list[str] = Field(default_factory=list, description="Facts the filer must confirm before filing.")
    inputs: dict[str, Any]
    work: str
    citation: Citation
    citations: list[Citation]


def _refused(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text} No number is given here.")


def _amount(value: Any, name: str) -> Decimal:
    """A number, or a string written the one way that cannot be misread (see ``_AMOUNT_TEXT``)."""
    if isinstance(value, bool) or value is None:
        raise _refused(f"{name} must be a number, got {value!r}.")
    if isinstance(value, str):
        text = value.strip()
        if not _AMOUNT_TEXT.match(text):
            raise _refused(f"{name} is not a well-formed amount: '{value}' (digits, optional comma thousands "
                           f"groups, a dot before cents, e.g. 1,234.56).")
        value = text.replace(",", "").replace("$", "")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise _refused(f"{name} must be a number, got {value!r}.") from None
    if not number.is_finite():
        raise _refused(f"{name} must be a finite number, got {value!r}.")
    return number


def _dollars(value: Decimal) -> int:
    """IRS whole-dollar rounding: 50 cents or more rounds away from zero."""
    from taxfill_core.verify import irs_round  # noqa: PLC0415

    return irs_round(value)


def _money(value: Decimal | int) -> str:
    v = Decimal(value)
    text = f"{abs(v):,.2f}" if v != v.to_integral_value() else f"{abs(v):,.0f}"
    return f"-${text}" if v < 0 else f"${text}"


def _date(value: Any, name: str, tx: str) -> date:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not _ISO_DATE.match(value.strip()):
        raise _refused(f"transaction {tx}: {name} must be a date written YYYY-MM-DD, got {value!r}.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise _refused(f"transaction {tx}: {name} {value!r} is not a calendar date.") from None


def _mdy(d: date) -> str:
    """Columns (b) and (c) print "(Mo., day, yr.)"."""
    return f"{d.month:02d}/{d.day:02d}/{d.year:04d}"


def _term_from_dates(acquired: date, sold: date) -> str | None:
    """Short or long by Pub. 550's count; None when the leap day makes "more than 1 year" ambiguous."""
    following = acquired.year + 1
    if (acquired.month, acquired.day) == (2, 29):
        if sold in (date(following, 2, 28), date(following, 3, 1)):
            return None
        anniversary = date(following, 2, 28)          # every other sale date reads the same either way
    else:
        if (acquired.month, acquired.day) == (2, 28) and calendar.isleap(following) and sold == date(following, 2, 29):
            return None                                # after the Feb 28 anniversary, but a year from Mar 1 ends Feb 29
        anniversary = acquired.replace(year=following)
    return "long" if sold > anniversary else "short"


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _pack(year: int):
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / FORM_KEY / "pack.yaml"
    if not path.is_file():
        raise _refused(f"no Form 8949 pack ships for {year}, so its boxes, rows and lines have no keys (packs: "
                       f"TY2023-2026).")
    return load_pack(path)


def _sched_d_keys(year: int) -> set[str]:
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / "sched_d" / "pack.yaml"
    if not path.is_file():
        raise _refused(f"no Schedule D pack ships for {year}, so Form 8949's totals have no Schedule D line to go to.")
    return {f.line for f in load_pack(path).fields}


def _layout(pack) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Per Part: the boxes in face order and the row tokens (row01, ...), read off the pack's keys."""
    keys = [f.line for f in pack.fields]
    present = set(keys)
    boxes: dict[str, list[str]] = {}
    rows: dict[str, list[str]] = {}
    for term, prefix in _PART_PREFIX.items():
        boxes[term] = [k.rsplit(".", 1)[1] for k in keys if k.startswith(f"{prefix}.box.")]
        tokens = sorted({k.split(".")[2] for k in keys if k.startswith(f"{prefix}.1.row")})
        rows[term] = tokens
        missing = [f"{prefix}.1.{t}.{c}" for t in tokens for c in _COLUMNS if f"{prefix}.1.{t}.{c}" not in present]
        missing += [f"{prefix}.2.{c}" for c in _MONEY_COLUMNS if f"{prefix}.2.{c}" not in present]
        if not boxes[term] or not tokens or missing:
            raise _refused(f"the {pack.tax_year} f8949 pack does not carry the {prefix} boxes, rows and line 2 keys "
                           f"this op fills (missing: {missing[:4] or 'boxes or rows'}).")
    return boxes, rows


class _Row:
    """One transaction, validated: everything the routing and the arithmetic need."""

    __slots__ = ("id", "source", "description", "acquired", "acquired_text", "sold", "proceeds", "basis",
                 "reported_on", "basis_reported", "digital", "term", "term_note", "reported_term", "adjustments",
                 "allow_identical", "exception_1", "box", "codes", "g_exact", "raw", "hp_start", "hp_basis")


def _printed_g(r: _Row, d: int, e: int) -> tuple[int, str | None]:
    """Column (g) of a coded row in whole dollars, and the confirm when it is not g rounded on its own.

    "If you do round to whole dollars, round all amounts" (i8949, Rounding Off to Whole Dollars), and column (h) is
    "Subtract column (e) from column (d) and combine the result with column (g)": with d, e and g each rounded on its
    own, a row whose exact (h) is 0 can print +1 or -1 (d 900.50, e 1,000.49, W 99.99 -> 901 - 1,000 + 100), a
    deductible dollar on a loss that is wholly disallowed, or a disallowed dollar more than the printed loss. So (g)
    takes the residue: an exact (h) of 0 prints 0 (code N: "the amount in column (h) should be zero"; code L on a
    Form 1099-K: "the amount of the adjustment that will result in $0 as the gain or loss in column (h)"), and a
    printed (h) whose sign is the opposite of the exact (h), or nonzero where the exact (h) rounds to 0, prints the
    exact (h) rounded.
    """
    g_alone = _dollars(r.g_exact)
    h_exact = r.proceeds - r.basis + r.g_exact
    h_alone = d - e + g_alone
    g, why = g_alone, ""
    # Only an amount the row's codes leave free takes the residue. A code whose column (g) is printed as -0- (C, T,
    # B on box B/E/H/K: "enter -0- in column (g)", W of -0-) keeps it, and the printed (g) must keep every sign the
    # row's codes print ("as a negative number", "as a positive number", "If zero or less, enter -0-").
    free = [(c, a) for c, a in r.adjustments
            if not (_SIGN[c] == "zero" or (c == "B" and r.box in _BASIS_NOT_REPORTED_BOXES) or (c == "W" and a == 0))]
    if not free:
        return g_alone, None
    signs = {_SIGN[c] for c, _ in free}
    if h_exact == 0:
        g = e - d
        why = "the exact column (h) is 0, so the printed (h) is 0"
    else:
        h_target = _dollars(h_exact)
        if h_alone * h_exact < 0 or (h_target == 0 and h_alone != 0):
            g = h_target - d + e
            why = (f"the exact column (h) is {_money(h_exact)}, which rounds to {_money(h_target)}, but the columns "
                   f"rounded one by one give {_money(h_alone)}")
    if signs <= {"positive", "wash"} and g <= 0 or signs <= {"negative"} and g >= 0 or signs <= {"nonpositive"} and g > 0:
        return g_alone, None    # the residue would break the code's printed sign: keep (g) rounded on its own
    if g == g_alone:
        return g, None
    return g, (f"{r.id}: column (g) prints {_money(g)}, not {_money(g_alone)} ({_money(r.g_exact)} rounded on its own): "
               f"d {_money(r.proceeds)} -> {_money(d)}, e {_money(r.basis)} -> {_money(e)}, and {why}. The "
               f"instructions round every amount (\"If you do round to whole dollars, round all amounts\") and figure "
               f"column (h) from the printed columns (\"Subtract column (e) from column (d) and combine the result "
               f"with column (g)\"), so column (g) takes up the rounding difference. Confirm the printed row.")


def _tacking_confirm(r: _Row) -> str:
    """The confirm for a row whose term runs from holding_period_start: the Pub. 550 rule its basis names."""
    basis = r.hp_basis.casefold()
    quotes = []
    for case, words, text in _TACKING:     # whole words: "exchange-traded fund" names no nontaxable exchange
        if any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", basis) for w in words):
            quotes.append((case, text + (f" and {_DIGITAL_GIFT}" if case == "a gift" and
                                         (r.digital or r.reported_on == "1099-DA") else "")))
    dates_term = _term_from_dates(r.acquired, r.sold)
    by_dates = (f"the dates alone give {dates_term}-term" if dates_term else
                "the dates alone leave the term open (the leap day)")
    head = (f"{r.id}: the holding period runs from holding_period_start {r.hp_start.isoformat()} ({r.hp_basis}), not "
            f"from column (b)'s {r.acquired.isoformat()}: {r.term}-term, Part {_PART_NAME[r.term]} ({by_dates}). "
            f"Column (b) still prints {_mdy(r.acquired)} (\"the date you acquired the property\").")
    if not quotes:
        return (f"{head} The basis names none of the cases Pub. 550 (2025), Holding Period, lists (wash sales, gifts "
                f"with the donor's basis, nontaxable trades, nontaxable stock dividends and spin-offs, nontaxable "
                f"stock rights, qualified small business stock rollovers): confirm the rule that starts this holding "
                f"period before the acquisition date, and that holding_period_start counts in exactly that earlier "
                f"period.")
    return (f"{head} Pub. 550 (2025), chapter 4, for {' and '.join(c for c, _ in quotes)}: "
            + " Also: ".join(t for _, t in quotes)
            + " Confirm the rule applies and that holding_period_start counts in exactly the earlier holding period.")


def form_8949(
    year: int,
    transactions: list[dict[str, Any]],
    exception_1: bool = True,
    knowledge_dir: str | Path | None = None,
) -> Form8949Result:
    """Form 8949, every row, page and copy. See the module docstring for the rules and their sources.

    Args:
        year: the tax year, 2023-2026 (2026: the DRAFT face, a rehearsal).
        transactions: one mapping per sale: id (unique), source (provenance), description (column (a)),
            date_acquired ("YYYY-MM-DD" | "VARIOUS" | "INHERITED"), date_sold ("YYYY-MM-DD", inside ``year``),
            proceeds (column (d), >= 0), cost_basis (column (e); the key is required, null is refused, 0 is taken),
            reported_on ("1099-B" | "1099-DA" from TY2025 | "none"), basis_reported_to_irs (required with a 1099-B /
            1099-DA: its box 12 / box 2), term? ("short" | "long"; required with VARIOUS), reported_term? (1099-B
            box 2 / 1099-DA box 6 as printed; "ordinary" only with a code O row; one the dates contradict needs
            term or holding_period_start), digital_asset? (a sale on no
            statement: box I/L from TY2025), adjustments? ([{code, amount}], one column (f) letter each),
            allow_identical? (this row really is a separate sale identical to another), exception_1? (this row's
            own Exception 1 choice; default: the call's), holding_period_start? ("YYYY-MM-DD", on or before
            date_acquired: the date a tacked holding period runs from; the term is counted from it and column (b)
            still prints date_acquired) with holding_period_basis (required with it: why, e.g. "wash-sale
            replacement; the old shares were held 200 days", the start then being date_acquired minus 200 days:
            Pub. 550 adds only the period the old shares were held, not the days between the sale and the
            repurchase).
        exception_1: report every qualifying row (box A/D, from TY2025 also G/J, no code) on Schedule D line 1a / 8a
            instead of Form 8949.
        knowledge_dir: the knowledge directory (tests); the op reads the year's federal knowledge pack only to
            refuse a year the repo does not carry.
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise _refused(f"year must be an int tax year, got {year!r}.")
    if not isinstance(exception_1, bool):
        raise _refused(f"exception_1 must be true or false, got {exception_1!r}.")
    try:
        load_knowledge("federal", year, base_dir=knowledge_dir)
    except FileNotFoundError:
        raise _refused(f"no federal knowledge pack for {year}.") from None
    pack = _pack(year)
    if year not in _YEAR_CODES:
        raise _refused(f"the Form 8949 column (f) code table for {year} has not been read (read: "
                       f"{', '.join(map(str, sorted(_YEAR_CODES)))}).")
    codes_for_year = _YEAR_CODES[year]
    boxes, row_tokens = _layout(pack)
    if len(row_tokens["short"]) != len(row_tokens["long"]):
        raise _refused(f"the {year} f8949 pack has {len(row_tokens['short'])} Part I rows and "
                       f"{len(row_tokens['long'])} Part II rows; the op expects the same count on both pages.")
    rows_per_page = len(row_tokens["short"])
    sched_d = _sched_d_keys(year)
    needed = sorted({f"{line}.d" for line in (*_SCHED_D_ROW.values(), *_SCHED_D_DIRECT.values())} - sched_d)
    if needed:
        raise _refused(f"the {year} sched_d pack has no {needed}, so the Form 8949 totals have nowhere to go.")
    draft = pack.source_status == "draft"

    if not isinstance(transactions, (list, tuple)) or not transactions:
        raise _refused("transactions must be a non-empty list, one mapping per sale.")

    # ── validate every transaction ────────────────────────────────────────────────────────────────────────────────
    rows: list[_Row] = []
    seen_ids: Counter[str] = Counter()
    missing_basis: list[str] = []
    confirm: list[str] = []
    for i, tx in enumerate(transactions):
        if not isinstance(tx, dict):
            raise _refused(f"transactions[{i}] must be a mapping, got {tx!r}.")
        unknown = sorted(set(tx) - _TX_KEYS)
        tid = tx.get("id")
        if isinstance(tid, bool) or not isinstance(tid, (str, int)) or not str(tid).strip():
            raise _refused(f"transactions[{i}] needs an id (a string), got {tid!r}.")
        tid = str(tid).strip()
        if unknown:
            raise _refused(f"transaction {tid}: unknown key(s) {unknown}; the keys are {sorted(_TX_KEYS)}.")
        seen_ids[tid] += 1
        if "cost_basis" not in tx or tx["cost_basis"] is None:
            missing_basis.append(tid)
        r = _Row()
        r.raw = tx
        r.id = tid
        rows.append(r)
    repeated = sorted(k for k, n in seen_ids.items() if n > 1)
    if repeated:
        raise _refused(f"transaction id(s) {repeated} appear more than once; each sale needs its own id.")
    if missing_basis:
        raise _refused(f"no cost basis for transaction(s) {missing_basis}. Column (e) is never guessed: pass the basis "
                       f"from the statement or your records (\"If you lost or didn't keep records to determine your "
                       f"basis in securities, contact your broker for help\"); pass 0 only when the basis really is "
                       f"zero.")

    for r in rows:
        tx = r.raw
        tid = r.id
        source = tx.get("source")
        if not isinstance(source, str) or not source.strip():
            raise _refused(f"transaction {tid}: source (where the figures come from, e.g. the 1099-B and its row) "
                           f"is required.")
        r.source = source.strip()
        description = tx.get("description")
        if not isinstance(description, str) or not description.strip():
            raise _refused(f"transaction {tid}: description (column (a), \"Example: 100 sh. XYZ Co.\") is required.")
        r.description = description.strip()
        r.sold = _date(tx.get("date_sold"), "date_sold", tid)
        if r.sold.year != year:
            raise _refused(f"transaction {tid}: sold {r.sold.isoformat()}, outside tax year {year}; report it on "
                           f"that year's return.")
        acquired = tx.get("date_acquired")
        if isinstance(acquired, str) and acquired.strip().upper() in ("VARIOUS", "INHERITED"):
            r.acquired = None
            r.acquired_text = acquired.strip().upper()
        else:
            r.acquired = _date(acquired, "date_acquired", tid)
            r.acquired_text = _mdy(r.acquired)
            if r.acquired > r.sold:
                raise _refused(f"transaction {tid}: acquired {r.acquired.isoformat()} after it was sold "
                               f"{r.sold.isoformat()}. For a short sale column (b) is \"the date you acquired the "
                               f"property delivered to the broker or lender to close the short sale\".")
        r.proceeds = _amount(tx.get("proceeds"), f"transaction {tid}: proceeds")
        if r.proceeds < 0:
            raise _refused(f"transaction {tid}: proceeds cannot be negative (column (d) is the sales price).")
        r.basis = _amount(tx["cost_basis"], f"transaction {tid}: cost_basis")
        if r.basis < 0:
            raise _refused(f"transaction {tid}: cost_basis cannot be negative.")

        reported = tx.get("reported_on")
        key = reported.strip().upper() if isinstance(reported, str) else None
        if key not in _REPORTED_ON:
            raise _refused(f"transaction {tid}: reported_on must be \"1099-B\", \"1099-DA\" or \"none\", got "
                           f"{reported!r} (a sale on a Form 1099-S or 1099-K, or on no statement, is \"none\": the "
                           f"boxes for it are C / F, or I / L for a digital asset from TY2025).")
        r.reported_on = _REPORTED_ON[key]
        digital = tx.get("digital_asset", False)
        if digital is None:
            digital = False
        if not isinstance(digital, bool):
            raise _refused(f"transaction {tid}: digital_asset must be true or false, got {digital!r}.")
        r.digital = digital
        basis_reported = tx.get("basis_reported_to_irs")
        if r.reported_on == "none":
            if basis_reported:
                raise _refused(f"transaction {tid}: basis_reported_to_irs is true but reported_on is \"none\"; basis "
                               f"is reported to the IRS only on a Form 1099-B (box 12) or 1099-DA (box 2).")
            r.basis_reported = False
        else:
            if not isinstance(basis_reported, bool):
                raise _refused(f"transaction {tid}: basis_reported_to_irs (true/false) is required with a Form "
                               f"{r.reported_on}: it decides box A or B (\"for example, if box 12 on Form 1099-B or "
                               f"box 2 on Form 1099-DA isn't checked\"), got {basis_reported!r}.")
            r.basis_reported = basis_reported

        for flag in ("allow_identical", "exception_1"):
            value = tx.get(flag)
            if value is not None and not isinstance(value, bool):
                raise _refused(f"transaction {tid}: {flag} must be true or false, got {value!r}.")
        r.allow_identical = bool(tx.get("allow_identical"))
        r.exception_1 = tx.get("exception_1")

        # ── term ──
        term = tx.get("term")
        if term is not None and term not in ("short", "long"):
            raise _refused(f"transaction {tid}: term must be \"short\" or \"long\", got {term!r}.")
        r.term_note = None
        # A tacked holding period (Pub. 550: a wash sale, a gift, a nontaxable trade, ...; see _TACKING): the term runs
        # from holding_period_start while column (b) keeps date_acquired.
        hp_start_raw, hp_basis = tx.get("holding_period_start"), tx.get("holding_period_basis")
        r.hp_start, r.hp_basis = None, None
        if hp_start_raw is not None:
            if r.acquired is None:
                raise _refused(
                    f"transaction {tid}: holding_period_start with date_acquired {r.acquired_text}. "
                    + ("Inherited property is reported \"on Part II\" whatever the holding period, so there is nothing "
                       "to start earlier." if r.acquired_text == "INHERITED" else
                       "A VARIOUS row has no single holding period: split the lots by holding period and pass each "
                       "block's term."))
            r.hp_start = _date(hp_start_raw, "holding_period_start", tid)
            if r.hp_start > r.acquired:
                raise _refused(
                    f"transaction {tid}: holding_period_start {r.hp_start.isoformat()} is after date_acquired "
                    f"{r.acquired.isoformat()}. A tacked holding period starts on or before the date the property was "
                    f"acquired (Pub. 550: it \"includes the period you held the old stock or securities\").")
            if not isinstance(hp_basis, str) or not hp_basis.strip():
                raise _refused(
                    f"transaction {tid}: holding_period_start needs holding_period_basis: why the holding period "
                    f"starts before date_acquired (a wash-sale replacement, a gift with the donor's basis, a nontaxable "
                    f"trade, a nontaxable stock dividend, spin-off or stock rights, a qualified small business stock "
                    f"rollover), got {hp_basis!r}.")
            r.hp_basis = " ".join(hp_basis.split())
        elif hp_basis is not None:
            raise _refused(f"transaction {tid}: holding_period_basis without holding_period_start; pass the date the "
                           f"holding period starts from, or drop the basis.")
        if r.acquired_text == "VARIOUS":
            if term is None:
                raise _refused(f"transaction {tid}: date_acquired VARIOUS needs term (\"you must still report the "
                               f"short-term gain (or loss) on the sale on Part I and the long-term gain (or loss) on "
                               f"Part II\"): split the lots by holding period first.")
            r.term = term
        elif r.acquired_text == "INHERITED":
            if term == "short":
                raise _refused(f"transaction {tid}: INHERITED with term \"short\"; inherited property is reported "
                               f"\"on Part II\" (\"report the disposition as a long-term gain (or loss) regardless of "
                               f"how long you held the property\").")
            r.term = "long"
        else:
            start = r.hp_start or r.acquired
            # "acquired" names column (b)'s date; "holding period from" names holding_period_start
            span = (f"holding period from {start.isoformat()} ({r.hp_basis}; column (b) {r.acquired.isoformat()}), "
                    f"sold {r.sold.isoformat()}" if r.hp_start else
                    f"acquired {r.acquired.isoformat()}, sold {r.sold.isoformat()}")
            true_term = _term_from_dates(start, r.sold)
            if true_term is None:
                if term is None:
                    raise _refused(
                        f"transaction {tid}: {span}: the leap day leaves \"more than 1 year\" open (Pub. 550: \"begin "
                        f"counting on the date after the day you acquired the property\"), so the term is not read "
                        f"off these dates. Pass term \"short\" or \"long\" as your records support it.")
                r.term = term
                r.term_note = (f"{tid}: {span} — the leap day makes the holding period ambiguous; the term given, "
                               f"{term}, is taken as stated.")
            else:
                if term is not None and term != true_term:
                    tacked = (" A tacked holding period runs from holding_period_start, not column (b); drop "
                              "holding_period_start if the holding period does not include an earlier one."
                              if r.hp_start else "")
                    raise _refused(
                        f"transaction {tid}: term {term!r} contradicts the dates ({span}: {true_term}-term; Pub. "
                        f"550: begin counting the day after acquisition, long-term only when held more than 1 "
                        f"year).{tacked}")
                r.term = true_term

        reported_term = tx.get("reported_term")
        if reported_term is not None:
            if r.reported_on == "none":
                raise _refused(f"transaction {tid}: reported_term is box 2 of a Form 1099-B (box 6 of a 1099-DA); a "
                               f"sale reported on neither has none.")
            if reported_term not in ("short", "long", "ordinary"):
                raise _refused(f"transaction {tid}: reported_term must be \"short\", \"long\" or \"ordinary\", got "
                               f"{reported_term!r}.")
        r.reported_term = reported_term

        # ── adjustments ──
        adjustments = tx.get("adjustments") or []
        if not isinstance(adjustments, (list, tuple)):
            raise _refused(f"transaction {tid}: adjustments must be a list of {{code, amount}}.")
        adj: list[tuple[str, Decimal]] = []
        for j, a in enumerate(adjustments):
            if not isinstance(a, dict) or set(a) - {"code", "amount"} or "code" not in a:
                raise _refused(f"transaction {tid}: adjustments[{j}] must be {{code, amount}}, got {a!r}.")
            code = a["code"]
            if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z]", code.strip()):
                raise _refused(f"transaction {tid}: adjustments[{j}].code must be ONE column (f) letter (one entry "
                               f"per code; column (f) lists them together), got {code!r}.")
            code = code.strip().upper()
            if code not in codes_for_year:
                raise _refused(f"transaction {tid}: code {code!r} is not in the {year} column (f) table "
                               f"({''.join(sorted(codes_for_year))}).")
            if code in _OUT_OF_SCOPE:
                raise _refused(f"transaction {tid}: {_OUT_OF_SCOPE[code]}.")
            if "amount" not in a or a["amount"] is None:
                if _SIGN[code] != "zero":
                    raise _refused(f"transaction {tid}: code {code} needs its column (g) amount.")
                amount = Decimal(0)
            else:
                amount = _amount(a["amount"], f"transaction {tid}: code {code} amount")
            adj.append((code, amount))
        r.adjustments = adj

        # ── box ──
        if r.reported_on == "1099-DA":
            box = _BOX_FOR[(r.term, "1099-DA", r.basis_reported)]
            if box not in boxes[r.term]:
                raise _refused(f"transaction {tid}: a Form 1099-DA on a {year} return. Form 1099-DA and its Form "
                               f"8949 boxes G-L begin with TY2025 (Instructions for Form 8949 (2025), What's New: "
                               f"\"New boxes G, H, and I for short-term digital asset transactions\").")
        elif r.reported_on == "1099-B":
            box = _BOX_FOR[(r.term, "1099-B", r.basis_reported)]
        else:
            box = _BOX_FOR[(r.term, "none", r.digital)]
            if box not in boxes[r.term]:       # before TY2025 a digital asset on no statement is box C / F
                box = _BOX_FOR[(r.term, "none", False)]
        if box not in boxes[r.term]:
            raise _refused(f"transaction {tid}: box {box.upper()} is not on the {year} face.")
        r.box = box

        # ── code T from Form 1099-B box 2 ──
        codes_given = {c for c, _ in adj}
        if reported_term == "ordinary" and "O" not in codes_given:
            raise _refused(f"transaction {tid}: the Ordinary box in box 2 is checked. A taxable contingent payment "
                           f"debt instrument takes code O with the Worksheet for Contingent Payment Debt Instrument "
                           f"Adjustment in Column (g), which this op does not work; pass its result as code O.")
        mismatch = reported_term in ("short", "long") and reported_term != r.term
        box_name = "box 6 of the Form 1099-DA" if r.reported_on == "1099-DA" else "box 2 of the Form 1099-B"
        if "T" in codes_given:
            if r.reported_on == "none":
                raise _refused(f"transaction {tid}: code T says the type of gain on a Form 1099-B / 1099-DA is "
                               f"incorrect; this sale was reported on neither.")
            if reported_term in ("short", "long") and not mismatch:
                raise _refused(f"transaction {tid}: code T, but reported_term {reported_term!r} agrees with the "
                               f"{r.term}-term holding period.")
        elif mismatch and r.acquired is not None and term is None and r.hp_start is None:
            # Column (b) is "the date you acquired the property", and the holding period can start earlier (Pub. 550,
            # _TACKING): a statement whose box 2 disagrees with its own dates is as likely right (a tacked holding
            # period) as wrong (code T). Code T only applies when "the type of gain (or loss) shown in box 2 on Form
            # 1099-B or box 6 on Form 1099-DA is incorrect" (i8949 (2025), code T), so neither is guessed.
            if reported_term == "long":
                tacked = ("If the holding period started before date_acquired (a wash-sale replacement, a gift with "
                          "the donor's basis, a nontaxable trade, a nontaxable stock dividend, spin-off or stock "
                          "rights, a qualified small business stock rollover) and the statement is right, pass "
                          "holding_period_start (YYYY-MM-DD, the date the holding period runs from; for a wash "
                          "sale, date_acquired moved back by the days the old shares were held, not the old "
                          "purchase date) and holding_period_basis (why); column (b) still prints date_acquired.")
            else:
                tacked = (f"A holding_period_start cannot give short-term: a holding period that starts earlier only "
                          f"lengthens it, and the dates already give {r.term}-term (if date_acquired itself is wrong, "
                          f"correct it).")
            raise _refused(
                f"transaction {tid}: reported_term says {reported_term}-term ({box_name}), but the dates (acquired "
                f"{r.acquired.isoformat()}, sold {r.sold.isoformat()}) give {r.term}-term, and the op does not "
                f"guess which is right. {tacked} If the statement's box is wrong, pass term \"{r.term}\" (the "
                f"dates' term) and the row takes code T with -0- in column (g) (\"the type of gain (or loss) shown "
                f"in box 2 on Form 1099-B or box 6 on Form 1099-DA is incorrect\": \"Report the transaction on the "
                f"correct part of Form 8949\").")
        elif mismatch:
            adj.append(("T", Decimal(0)))
            confirm.append(f"{tid}: the statement's box 2 says {reported_term}-term but the holding period is "
                           f"{r.term}-term, so the row is on Part {_PART_NAME[r.term]} with code T and -0- in column "
                           f"(g) (\"Report the transaction on the correct part of Form 8949\").")

        # ── column (g) rules, per code ──
        d_minus_e = r.proceeds - r.basis
        other = sum((amt for c, amt in adj if c not in ("L", "S", "W")), Decimal(0))
        removed_ls = sum((amt for c, amt in adj if c in ("L", "S")), Decimal(0))
        wash = sum((amt for c, amt in adj if c == "W"), Decimal(0))
        for code, amount in adj:
            rule = _SIGN[code]
            if rule == "basis":
                if box in _NO_STATEMENT_BOXES:
                    raise _refused(f"transaction {tid}: code B corrects the basis shown on a Form 1099-B / 1099-DA "
                                   f"(\"the basis shown in box 1e on Form 1099-B or box 1g on Form 1099-DA is "
                                   f"incorrect\"); a box {box.upper()} sale has no such statement: enter the correct "
                                   f"basis in cost_basis.")
                if box in _BASIS_NOT_REPORTED_BOXES and amount != 0:
                    raise _refused(f"transaction {tid}: code B on box {box.upper()}: \"enter the correct basis in "
                                   f"column (e), and enter -0- in column (g)\". Put the corrected basis in cost_basis "
                                   f"and the code B amount at 0.")
            elif rule in _SIGN_WORDS:
                ok = {"zero": amount == 0, "nonpositive": amount <= 0, "negative": amount < 0,
                      "positive": amount > 0}[rule]
                if not ok:
                    raise _refused(f"transaction {tid}: code {code} amount {_money(amount)} {_SIGN_WORDS[rule]}.")
            elif rule == "wash" and amount < 0:
                raise _refused(f"transaction {tid}: code W amount {_money(amount)}: the nondeductible wash-sale loss "
                               f"goes in column (g) \"as a positive number\".")
        if removed_ls and removed_ls > max(Decimal(0), -(d_minus_e + other)):
            raise _refused(f"transaction {tid}: codes L/S remove {_money(removed_ls)} of loss, more than the row's "
                           f"loss after its other adjustments ({_money(max(Decimal(0), -(d_minus_e + other)))}).")
        if "W" in {c for c, _ in adj}:
            loss = max(Decimal(0), -(d_minus_e + other + removed_ls))
            if wash > loss:
                raise _refused(f"transaction {tid}: code W {_money(wash)} is more than the row's loss after its other "
                               f"adjustments ({_money(loss)}: proceeds {_money(r.proceeds)} less basis "
                               f"{_money(r.basis)}); the nondeductible wash-sale loss cannot exceed the loss.")
            if wash == 0:
                confirm.append(f"{tid}: code W with -0- in column (g) (\"If no part of the loss is a nondeductible loss "
                               f"from a wash sale transaction, enter -0- in column (g)\"): when that is less than the "
                               f"statement's box 1g (1099-DA: box 1i), \"attach a statement explaining the "
                               f"difference\".")
        r.g_exact = sum((amt for _, amt in adj), Decimal(0))
        if any(c == "N" for c, _ in adj) and d_minus_e + r.g_exact != 0:
            raise _refused(f"transaction {tid}: code N (nominee) must bring column (h) to zero (\"enter any resulting "
                           f"gain as a negative adjustment ... As a result of this adjustment, the amount in column "
                           f"(h) should be zero\"); the adjustments leave {_money(d_minus_e + r.g_exact)}.")
        r.codes = "".join(sorted({c for c, _ in adj}))
        if r.exception_1 is True and not (box in _BASIS_REPORTED_BOXES and not r.codes):
            raise _refused(
                f"transaction {tid}: exception_1 is true, but Exception 1 covers only a sale \"reported to you on Form "
                f"1099-B or Form 1099-DA ... showing basis was reported to the IRS and for which no adjustments or "
                f"codes are required\"; this one is box {box.upper()}"
                + (f" with code(s) {r.codes}" if r.codes else "") + ".")

    # ── a statement imported twice ────────────────────────────────────────────────────────────────────────────────
    groups: dict[tuple, list[_Row]] = {}
    for r in rows:
        # The term is in the key: a VARIOUS block split into its short Part I row and long Part II row ("you must
        # still report the short-term gain (or loss) on the sale on Part I and the long-term gain (or loss) on Part
        # II") can carry equal amounts and is not one statement row imported twice.
        key = (_norm_text(r.description), r.acquired_text, r.sold, r.proceeds, r.basis, r.reported_on,
               r.basis_reported, r.digital, r.term, tuple(sorted(r.adjustments)))
        groups.setdefault(key, []).append(r)
    dupes = [[x.id for x in g] for g in groups.values() if len(g) > 1 and not all(x.allow_identical for x in g)]
    if dupes:
        raise _refused(f"transactions {dupes} are identical in description, dates, term, proceeds, basis, reporting "
                       f"and adjustments — the same statement imported twice would double every figure. If they "
                       f"really are separate sales, pass allow_identical: true on each of them.")

    # ── route ─────────────────────────────────────────────────────────────────────────────────────────────────────
    direct: dict[str, list[_Row]] = {"short": [], "long": []}
    by_box: dict[tuple[str, str], list[_Row]] = {}
    for r in rows:
        choice = exception_1 if r.exception_1 is None else r.exception_1
        if choice and r.box in _BASIS_REPORTED_BOXES and not r.codes:
            direct[r.term].append(r)
        else:
            by_box.setdefault((r.term, r.box), []).append(r)

    # ── rows, pages ───────────────────────────────────────────────────────────────────────────────────────────────
    pages_by_part: dict[str, list[dict[str, Any]]] = {"short": [], "long": []}
    row_cols: dict[str, dict[str, int]] = {}
    for term in ("short", "long"):
        for box in boxes[term]:
            members = by_box.get((term, box), [])
            if not members:
                continue
            chunks = [members[k:k + rows_per_page] for k in range(0, len(members), rows_per_page)]
            for n, chunk in enumerate(chunks, start=1):
                totals = {"d": 0, "e": 0, "g": 0, "h": 0}
                for r in chunk:
                    d, e = _dollars(r.proceeds), _dollars(r.basis)
                    cols = {"d": d, "e": e}
                    g = 0
                    if r.codes:
                        g, note = _printed_g(r, d, e)
                        if note:
                            confirm.append(note)
                        cols["g"] = g
                    cols["h"] = d - e + g
                    row_cols[r.id] = cols
                    for c in _MONEY_COLUMNS:
                        totals[c] += cols.get(c, 0)
                pages_by_part[term].append({"term": term, "box": box, "page_of_box": n, "pages_of_box": len(chunks),
                                            "rows": chunk, "totals": totals,
                                            "codes": sorted({c for r in chunk for c in r.codes})})

    n_copies = max(len(pages_by_part["short"]), len(pages_by_part["long"]))
    copies: list[Form8949Copy] = []
    pages: list[Form8949Page] = []
    placed: dict[str, tuple[str, str]] = {}
    for i in range(n_copies):
        form_key = FORM_KEY if i == 0 else f"{FORM_KEY}_{i + 1}"
        lines: dict[str, bool | int | str] = {}
        independent: dict[str, int] = {}
        part_boxes: dict[str, str | None] = {"short": None, "long": None}
        for term in ("short", "long"):
            if i >= len(pages_by_part[term]):
                continue
            page = pages_by_part[term][i]
            prefix = _PART_PREFIX[term]
            part_boxes[term] = page["box"].upper()
            lines[f"{prefix}.box.{page['box']}"] = True
            for token, r in zip(row_tokens[term], page["rows"]):
                row_key = f"{prefix}.1.{token}"
                placed[r.id] = (form_key, row_key)
                cols = row_cols[r.id]
                lines[f"{row_key}.a"] = r.description
                lines[f"{row_key}.b"] = r.acquired_text
                lines[f"{row_key}.c"] = _mdy(r.sold)
                lines[f"{row_key}.d"] = cols["d"]
                lines[f"{row_key}.e"] = cols["e"]
                if r.codes:
                    lines[f"{row_key}.f"] = r.codes
                    lines[f"{row_key}.g"] = cols["g"]
                lines[f"{row_key}.h"] = cols["h"]
                for c in _MONEY_COLUMNS:
                    if c in cols:
                        independent[f"{row_key}.{c}"] = cols[c]
            for c in _MONEY_COLUMNS:
                if c == "g" and not page["codes"]:
                    continue
                lines[f"{prefix}.2.{c}"] = page["totals"][c]
                independent[f"{prefix}.2.{c}"] = page["totals"][c]
            pages.append(Form8949Page(
                part=_PART_NAME[term], box=page["box"].upper(), page_of_box=page["page_of_box"],
                pages_of_box=page["pages_of_box"], form_key=form_key, transaction_ids=[r.id for r in page["rows"]],
                codes=page["codes"], totals=dict(page["totals"])))
        copies.append(Form8949Copy(form_key=form_key, short_term_box=part_boxes["short"],
                                   long_term_box=part_boxes["long"], lines=lines, independent=independent))
    # pages in the contract's order: every Part I page (box order, then page), then every Part II page
    pages.sort(key=lambda p: (p.part != "I", boxes["short" if p.part == "I" else "long"].index(p.box.lower()),
                              p.page_of_box))

    # ── Schedule D's arguments ────────────────────────────────────────────────────────────────────────────────────
    # Every entry carries the call's year, so calc schedule_d refuses pages worked for another tax year.
    sd_pages = [{"year": year, "box": p.box, "d": p.totals["d"], "e": p.totals["e"], "g": p.totals["g"],
                 "h": p.totals["h"], "transaction_ids": list(p.transaction_ids), "codes": list(p.codes),
                 "source": f"Form 8949 ({year}) {p.form_key}, Part {p.part}, box {p.box}, page {p.page_of_box} of "
                           f"{p.pages_of_box}"}
                for p in pages]
    sd_direct: dict[str, dict[str, Any]] = {}
    direct_exact: dict[str, tuple[Decimal, Decimal]] = {}
    for term in ("short", "long"):
        if direct[term]:
            dd = sum((r.proceeds for r in direct[term]), Decimal(0))
            ee = sum((r.basis for r in direct[term]), Decimal(0))
            direct_exact[term] = (dd, ee)
            sd_direct[_SCHED_D_DIRECT[term]] = {"year": year, "d": _dollars(dd), "e": _dollars(ee),
                                                "transaction_ids": [r.id for r in direct[term]]}
    schedule_d_input: dict[str, Any] = {}
    if sd_pages:
        schedule_d_input["form_8949_pages"] = sd_pages
    if sd_direct:
        schedule_d_input["direct"] = sd_direct
    direct_ids = {r.id for term in ("short", "long") for r in direct[term]}
    exception_1_ids = [r.id for r in rows if r.id in direct_ids]

    transactions_out: list[Form8949Transaction] = []
    for r in rows:
        if r.id in placed:
            form_key, row_key = placed[r.id]
            transactions_out.append(Form8949Transaction(
                id=r.id, source=r.source, term=r.term, route="form_8949", box=r.box.upper(), form_key=form_key,
                row=row_key, codes=r.codes, columns=row_cols[r.id]))
        else:
            transactions_out.append(Form8949Transaction(
                id=r.id, source=r.source, term=r.term, route=_SCHED_D_DIRECT[r.term], box=r.box.upper(),
                form_key=None, row=None, codes="", columns=None))

    # ── confirm ───────────────────────────────────────────────────────────────────────────────────────────────────
    if draft:
        confirm.insert(0, (
            f"REHEARSAL ONLY: the {year} Form 8949 is the IRS DRAFT ({pack.source_url}, \"Created "
            f"{pack.draft_created}\"); no final {year} revision is posted (irs-prior/f8949--{year}.pdf). There are no "
            f"{year} Instructions for Form 8949 either: irs-dft/i8949--dft.pdf is the 2025 edition's draft (Oct 15, "
            f"2025), so the rules applied are the 2025 instructions' plus the new code F the {year} draft Schedule D "
            f"instructions announce. Re-run when the final form and instructions post; fill_form and verify_form "
            f"take this pack only in rehearsal."))
    zero_reported = [r.id for r in rows if r.basis == 0 and r.box not in _BASIS_NOT_REPORTED_BOXES]
    zero_unreported = [r.id for r in rows if r.basis == 0 and r.box in _BASIS_NOT_REPORTED_BOXES]
    if zero_unreported:
        confirm.append(
            f"{', '.join(zero_unreported)}: cost basis 0 on a box B/E/H/K sale (basis NOT reported to the IRS). Shares "
            f"from an RSU, ESPP or option often show no or $0 basis on the 1099-B although their value was already "
            f"taxed as wages; a 0 left here taxes that income twice. \"Increase your basis by any amount you included "
            f"in income upon grant or exercise of the option\" and, for box B/E/H/K, \"enter the correct basis in "
            f"column (e)\". Confirm the basis really is 0 before filing.")
    if zero_reported:
        confirm.append(
            f"{', '.join(zero_reported)}: cost basis 0, taken as given. Confirm it (gifted property: generally the "
            f"donor's basis; inherited: generally the value at the date of death, Pub. 551); if a statement's "
            f"reported basis is wrong, the instructions use code B rather than a changed column (e) on box A/D/G/J.")
    if direct["short"] or direct["long"]:
        confirm.append(
            f"Exception 1 ({', '.join(exception_1_ids)} on Schedule D line(s) "
            f"{' and '.join(_SCHED_D_DIRECT[t] for t in ('short', 'long') if direct[t])}, not on Form 8949): confirm "
            f"each statement shows basis reported to the IRS and NO adjustment in Form 1099-B box 1f or 1g (1099-DA "
            f"box 1h or 1i), that the Ordinary box and the QOF box are not checked, and that none is a sale of "
            f"collectibles (\"This option applies only to transactions (other than sales of collectibles)\"). Any "
            f"that fails goes on Form 8949 with its code.")
    for term in ("short", "long"):
        # Eligible lots kept on Form 8949 (exception_1 false) beside lots on line 1a / 8a. The face's line 1a / 8a
        # (sd2025.txt:22-27 / 47-52; sd2023.txt and sd2024.txt:24-28 / 49-53, "Form 1099-B" only; 2026 draft
        # irs-prior_f1040sd--2026.txt:22-27 / 47-52) speaks of "all" such transactions; the instructions
        # (irs-prior_i1040sd--2025.txt:839-843; 2023 :848-852, 2024 :828-833, 2026 draft irs-dft_i1040sd--dft.txt:
        # 956-960) of "the aggregate totals from any transactions". The split rests on the latter.
        kept = [r.id for r in rows if r.term == term and r.id not in direct_ids
                and r.box in _BASIS_REPORTED_BOXES and not r.codes]
        if direct[term] and kept:
            a_line, b_line = _SCHED_D_DIRECT[term], {"short": "1b", "long": "8b"}[term]
            confirm.append(
                f"Exception 1 split ({term}-term): {', '.join(r.id for r in direct[term])} on Schedule D line "
                f"{a_line}, while {', '.join(kept)}, also eligible (basis reported to the IRS, no code), are on Form "
                f"8949 because exception_1 is false for them. The face's line {a_line} reads \"Totals for all "
                f"{term}-term transactions reported on Form 1099-B ... However, if you choose to report all these "
                f"transactions on Form 8949, leave this line blank and go to line {b_line}\"; the Schedule D "
                f"instructions let you report on line {a_line} \"the aggregate totals from any transactions (except "
                f"sales of collectibles)\" that qualify. The split relies on the instructions' wording; to follow the "
                f"face's \"all\" instead, pass the same exception_1 for every one of them.")
    for r in rows:
        if r.term_note:
            confirm.append(r.term_note)
        if r.hp_start is not None:
            confirm.append(_tacking_confirm(r))
    collectibles = [r.id for r in rows if "C" in r.codes and r.term == "long"]
    qsb = [r.id for r in rows if "Q" in r.codes and r.term == "long"]
    if collectibles or qsb:
        confirm.append(
            f"{', '.join(collectibles + qsb)}: a collectibles gain or loss (code C) or a section 1202 exclusion (code "
            f"Q) in Part II goes into the 28% Rate Gain Worksheet for Schedule D (its line 18): pass that worksheet's "
            f"result to schedule_d as rate_28_gain.")
    # Covered securities include "A digital asset acquired after 2025" (i8949 (2025), Column (e)). A VARIOUS block can
    # hold lots bought before 2026, and an INHERITED lot's column (b) does not show when the decedent acquired it.
    da_rows = [r for r in rows if r.box in ("g", "j") and (r.acquired is None or r.acquired.year < 2026)]
    if da_rows:
        da_dated = [r.id for r in da_rows if r.acquired is not None]
        da_various = [r.id for r in da_rows if r.acquired_text == "VARIOUS"]
        da_inherited = [r.id for r in da_rows if r.acquired_text == "INHERITED"]
        mixed = len([g for g in (da_dated, da_various, da_inherited) if g]) > 1
        which = []
        if da_dated:
            which.append("acquired before 2026" + (f" ({', '.join(da_dated)})" if mixed else ""))
        if da_various:
            which.append(f"bought on VARIOUS dates, any of them possibly before 2026 ({', '.join(da_various)})")
        if da_inherited:
            which.append(f"INHERITED ({', '.join(da_inherited)}), where the decedent's acquisition governs and "
                         f"column (b) does not show it")
        confirm.append(
            f"{', '.join(r.id for r in da_rows)}: box G/J (Form 1099-DA, basis reported to the IRS) on a digital asset "
            f"{'; '.join(which)}. The instructions list \"A digital asset acquired after 2025\" among covered "
            f"securities; confirm the Form 1099-DA's box 2 really is checked.")
    da_on_1099b = [r.id for r in rows if r.digital and r.reported_on == "1099-B" and "g" in boxes["short"]]
    if da_on_1099b:
        confirm.append(
            f"{', '.join(da_on_1099b)}: a digital asset on a Form 1099-B is routed by the face's box text (box A/B or "
            f"D/E, \"reported on Form(s) 1099-B\"), but the instructions also say \"digital asset transactions should "
            f"be reported using box G, H, or I\" (J, K, L long-term). Check the statement's \"Applicable checkbox on "
            f"Form 8949\" box and confirm the box.")
    if copies:
        confirm.append("Each copy's lines carry no name or SSN: add name and identifying_number (\"Name(s) shown on "
                       "return\") to every copy before fill_form.")

    # ── work ──────────────────────────────────────────────────────────────────────────────────────────────────────
    parts = [f"Form 8949 ({year}{', DRAFT face' if draft else ''}): {rows_per_page} rows per page; Part I boxes "
             f"{', '.join(b.upper() for b in boxes['short'])}, Part II boxes "
             f"{', '.join(b.upper() for b in boxes['long'])} (read off the f8949 pack)."]
    routes = []
    for r in rows:
        where = (f"{placed[r.id][0]} {placed[r.id][1]} (box {r.box.upper()}"
                 + (f", code {r.codes}" if r.codes else "") + ")") if r.id in placed \
            else f"Schedule D line {_SCHED_D_DIRECT[r.term]} (Exception 1)"
        held = f" (holding period from {r.hp_start.isoformat()}, {r.hp_basis})" if r.hp_start else ""
        routes.append(f"{r.id} {r.term}-term{held} -> {where}")
    parts.append("Routing: " + "; ".join(routes) + ".")
    for p in pages:
        t = p.totals
        parts.append(f"Part {p.part} box {p.box} page {p.page_of_box}/{p.pages_of_box} ({p.form_key}): line 2 d "
                     f"{_money(t['d'])}, e {_money(t['e'])}, g {_money(t['g'])}, h {_money(t['h'])} -> Schedule D "
                     f"line {_SCHED_D_ROW[p.box.lower()]}.")
    for term in ("short", "long"):
        if term in direct_exact:
            dd, ee = direct_exact[term]
            line = _SCHED_D_DIRECT[term]
            parts.append(f"Schedule D line {line}: d {_money(dd)} -> {_money(_dollars(dd))}, e {_money(ee)} -> "
                         f"{_money(_dollars(ee))} (the lots added with cents, rounded once), h "
                         f"{_money(_dollars(dd) - _dollars(ee))}.")
    parts.append("Each row's d, e and g rounded on its own; h = d - e + g (a coded row's g takes up the rounding "
                 "difference when its exact h is 0, or when the rounded columns would print h with the wrong sign or "
                 "nonzero for an exact h that rounds to 0); line 2 adds the rows.")

    inputs = {
        "year": year, "exception_1": exception_1,
        "transactions": [{
            "id": r.id, "source": r.source, "description": r.description,
            "date_acquired": r.acquired.isoformat() if r.acquired else r.acquired_text,
            "date_sold": r.sold.isoformat(), "proceeds": str(r.proceeds), "cost_basis": str(r.basis),
            "reported_on": r.reported_on, "basis_reported_to_irs": r.basis_reported if r.reported_on != "none" else None,
            "term": r.term, "reported_term": r.reported_term, "digital_asset": r.digital,
            "adjustments": [{"code": c, "amount": str(a)} for c, a in r.adjustments],
            "allow_identical": r.allow_identical, "exception_1": r.exception_1,
            "holding_period_start": r.hp_start.isoformat() if r.hp_start else None,
            "holding_period_basis": r.hp_basis,
        } for r in rows],
    }
    face = Citation(source=f"Form 8949 ({year}{' DRAFT, Created ' + str(pack.draft_created) if draft else ''}), "
                           f"Parts I and II, boxes and line 2",
                    url=pack.source_url)
    instructions = Citation(
        source=f"Instructions for Form 8949 ({2025 if year == 2026 else year}): Short-Term or Long-Term; Line 1 "
               f"(boxes, Exception 1); Columns (b)-(h); How To Complete Form 8949, Columns (f) and (g)",
        url=_INSTRUCTIONS_URL[year])
    sched_d_text = Citation(
        source=f"Instructions for Schedule D (Form 1040) ({year}{' DRAFT' if year == 2026 else ''}): Lines 1a and "
               f"8a" + ("; What's New, New Code F" if year == 2026 else ""),
        url=_SCHED_D_INSTRUCTIONS_URL[year])
    pub550 = Citation(source="Pub. 550 (2025), Chapter 4, Holding Period", url=_PUB550_URL)
    citations = [face, instructions, sched_d_text, pub550]
    if year == 2026:
        citations.insert(2, Citation(source="Instructions for Form 8949 early-release DRAFT (titled 2025, Oct 15, "
                                            "2025): no 2026 edition is posted", url=_DRAFT_I8949_URL))
    return Form8949Result(
        year=year,
        rows_per_page=rows_per_page,
        pages=pages,
        copies=copies,
        exception_1_ids=exception_1_ids,
        schedule_d_input=schedule_d_input,
        transactions=transactions_out,
        confirm=confirm,
        inputs=inputs,
        work=" ".join(parts),
        citation=instructions,
        citations=citations,
    )
