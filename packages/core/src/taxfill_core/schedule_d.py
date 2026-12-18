"""Schedule D (Form 1040), Capital Gains and Losses, the whole form (Phase K P1-09b).

``schedule_d`` is the calc op for walkthrough finding P1-09's last figures: the Schedule D totals were the agent's own
arithmetic. The op takes the Form 8949 page totals (each page's line 2, as calc op ``form_8949`` returns them in
``schedule_d_input``), the Exception 1 totals for lines 1a / 8a, the other forms' and Schedules K-1's results, the
Form 1099-DIV capital gain distributions and last year's carryover, and works the face in whole dollars for TY2023-2026
(TY2026 a rehearsal: its face is final, its instructions only a draft). Interface: docs/dev/P1-09-INVESTMENT.md, "Op
schedule_d". Read 2026-12-17 off the faces (irs-prior/f1040sd--<year>.pdf) and the instructions (irs-prior/
i1040sd--2023/2024/2025.pdf; 2026: irs-dft/i1040sd--dft.pdf, dated Dec 2, 2026; irs-prior/i1040sd--2026.pdf is not
posted). The line numbers below are those of the pdftotext -layout extracts the job read
(irstxt/sd2025.txt, irstxt/irs-prior_i1040sd--2025.txt, irstxt/irs-dft_i1040sd--dft.txt).

* Rows. 2023-2024 faces: "1b Totals for all transactions reported on Form(s) 8949 with Box A checked" (2 Box B, 3 Box
  C, 8b Box D, 9 Box E, 10 Box F). 2025-2026 faces (sd2025.txt:28-33, 53-58): "with Box A or Box G checked", "Box B or
  Box H", "Box C or Box I", "Box D or Box J", "Box E or Box K", "Box F or Box L". A box the year's form does not print
  is REFUSED. Each row is the total of EVERY page with that box checked; each page must satisfy the column (h) head,
  "Subtract column (e) from column (d) and combine the result with column (g)" (sd2025.txt:16-20). This op takes
  pages kept in whole dollars, each row rounded as calc op form_8949 builds them, so a page total with cents is
  REFUSED: the op's convention, not an IRS rule (the IRS also allows cents: "You can round off cents to whole dollars
  on Form 8949. If you do round to whole dollars, round all amounts", irs-prior_i8949--2025.txt:191-192). A page or a
  line 1a/8a total may carry the ``year`` calc op form_8949 stamps on it; a year other than the call's is REFUSED.
* Lines 1a / 8a (i1040sd--2025 layout 835-851): "the aggregate totals from any transactions (except sales of
  collectibles) for which: You received a Form 1099-B or Form 1099-DA (or substitute statement) that shows basis was
  reported to the IRS and doesn't show any adjustments ... If you choose to report these transactions on lines 1a and
  8a, don't report them on Form 8949" (2023-2024: Form 1099-B only). "Subtract the cost or other basis in column (e)
  from the proceeds (sales price) in column (d)": no column (g) (its cell is shaded and unmapped in the pack). The lots
  are added with cents and each column rounded once ("If you have to add two or more amounts to figure the amount to
  enter on a line, include cents when adding the amounts and round off only the total", Rounding Off to Whole
  Dollars, layout 766-779), then h = d - e.
* The same transaction id twice anywhere (two pages, a page and line 1a/8a) is double counting and REFUSED; so is the
  same non-empty source on two entries with the same amounts bound for the same place (a re-imported statement)
  unless BOTH carry ``distinct: true`` (the flag is this op's, not the contract's: reported as a spec deviation). The
  place is the destination line (a page's box, '1a' / '8a', an other form's or Schedule K-1's line 4, 5, 11 or 12,
  line 13 for a distribution), so one Schedule K-1 with the same amount on lines 5 and 12 is two entries.
* Line 4 "Short-term gain from Form 6252 and short-term gain or (loss) from Forms 4684, 6781, and 8824"; line 11 "Gain
  from Form 4797, Part I; long-term gain from Forms 2439 and 6252; and long-term gain or (loss) from Forms 4684, 6781,
  and 8824" (sd2025.txt:34, 59-60): the forms are named, and a "gain" form (6252, 4797, 2439) may not be negative.
  Lines 5 / 12: Schedule(s) K-1, signed. Their results are inputs: no other form is computed here.
* Line 13 (i1040sd--2025 layout 123-135, Capital Gain Distributions): "Enter on Schedule D, line 13, the total capital
  gain distributions paid to you during the year ... This amount is shown in box 2a of Form 1099-DIV. If there is an
  amount in box 2b, include that amount on line 11 of the Unrecaptured Section 1250 Gain Worksheet ... If there is an
  amount in box 2c, see Exclusion of Gain on Qualified Small Business (QSB) Stock ... If there is an amount in box 2d,
  include that amount on line 4 of the 28% Rate Gain Worksheet". Boxes 2b-2d are parts of 2a, so none may exceed it.
* Lines 6 and 14 are printed inside parentheses (sd2025.txt:36-37, 63-64): "Enter the amount, if any, from line 8 [13]
  of your Capital Loss Carryover Worksheet". They are entered POSITIVE and subtracted; a negative carryover is
  REFUSED. Line 7 "Combine lines 1a through 6 in column (h)", line 15 "Combine lines 8a through 14", line 16 "Combine
  lines 7 and 15" (sd2025.txt:38, 65, 72), which the pack's relations check (2025: "7 == ... - max(6, -6)").
* Part III's skip paths (sd2025.txt:74-111): line 16 a gain goes to the Form 1040 capital gain line (form_lines
  f1040.capital_gain: line 7 in 2023-2024, 7a from 2025) and on to line 17; a loss skips lines 17-20, goes to line 21
  and "Also be sure to complete line 22"; zero skips lines 17-21, enters -0- on the Form 1040 line and goes to line 22.
  Line 17 "Are lines 15 and 16 both gains?" No: "Skip lines 18 through 21, and go to line 22". Line 20 "Are lines 18
  and 19 both zero or blank and you are not filing Form 4952?" Yes: the Qualified Dividends and Capital Gain Tax
  Worksheet; No: "Complete the Schedule D Tax Worksheet in the instructions"; both: "Don't complete lines 21 and 22
  below". Line 22 "Do you have qualified dividends on Form 1040, 1040-SR, or 1040-NR, line 3a?" Yes: that worksheet.
  The answers are the pack's checkbox keys (qof.yes/qof.no, 17.yes/17.no, 20.yes/20.no, 22.yes/22.no). Line 20 is No
  whatever ``form_4952_filed`` says when line 18 or 19 is above zero; only with both zero or blank is a missing
  ``form_4952_filed`` REFUSED. Line 22 reached without ``has_qualified_dividends`` is REFUSED. Line 22 Yes with
  ``form_4952_filed`` true goes to the Schedule D Tax Worksheet (its heading below: "or if you file Form 4952 and you
  have an amount on line 4g, even if you don't need to file Schedule D"), with a confirm entry for the line 4g
  condition; with ``form_4952_filed`` not passed it stays with the Qualified Dividends and Capital Gain Tax Worksheet
  and a confirm entry quotes that clause.
* Line 21 (sd2025.txt:98-104): "the smaller of: The loss on line 16; or ($3,000), or if married filing separately,
  ($1,500)" with "Note: When figuring which amount is smaller, treat both amounts as positive numbers". Entered
  POSITIVE (printed parentheses); the Form 1040 line takes it as a negative number. The limits are calc.py's IRC
  1211(b) constants (statutory, never indexed).
* Line 18 (layout 862-873; 2026 draft layout 980-990): "If you checked 'Yes' on line 17, complete the 28% Rate Gain
  Worksheet ... if either of the following applies ... You reported in Part II of Form 8949 a section 1202 exclusion
  ... You reported in Part II of Form 8949 a collectibles gain or (loss)" (Form 8949 column (f) codes Q and C); the
  worksheet's lines 3-4 also take Forms 4684, 6252, 6781, 8824, 1099-DIV box 2d, Form 2439 box 1d and Schedules K-1.
  Line 19 (layout 930-949): section 1250 property, installment payments for it, a Schedule K-1 or a Form 1099-DIV /
  2439 that "reports 'unrecaptured section 1250 gain'", a partnership interest that owned section 1250 property. This
  op works neither worksheet: ``rate_28_gain`` (worksheet line 7) and ``unrecaptured_1250_gain`` (worksheet line 18)
  are inputs. When line 17 is Yes and a named source is present (a code C or Q on a Part II page, a box 2b/2c/2d
  amount) or one that can carry such gain (a line 11 Form 2439/4684/4797/6252/6781/8824, a line 12 Schedule K-1), the
  missing input is REFUSED; pass 0 when the worksheet gives none. A Part II page whose codes were not passed, and the
  Form 8949 sales the line 19 list names (a partnership interest, depreciated real property), are confirm entries.
* The Schedule D Tax Worksheet's heading (layout 1073-1080): "Complete this worksheet only if line 18 or line 19 of
  Schedule D is more than zero and lines 15 and 16 of Schedule D are gains or if you file Form 4952 and you have an
  amount on line 4g ... Otherwise, complete the Qualified Dividends and Capital Gain Tax Worksheet". No op computes it.
  The third line of the Qualified Dividends and Capital Gain Tax Worksheet (in the 2025 instructions for the Form
  1040 tax line, read from irs-prior/i1040gi--2025.pdf): "Are you filing Schedule D? Yes. Enter the smaller of line 15 or line 16 of Schedule D. If either line 15 or line 16 is blank
  or a loss, enter -0-" — exactly calc.tax_with_preferential_rates(net_long_term_gain=line 15,
  net_short_term_gain=line 7), whose max(0, LT + min(ST, 0)) is that smaller-of floored at zero.
* Carryover to next year (layout 789-820; the 2026 draft's worksheet, layout 902-937, reads the same line for line):
  calc.capital_loss_limitation works it (worksheet lines 1-13, IRC 1212(b)), for a year calc lists among
  ``_CAPITAL_LOSS_VERIFIED_REVISIONS``. It needs ``taxable_income_before_capital_loss``; without it the carryover is
  None with a confirm entry. Line 16 not a loss: "Otherwise, you don't have any carryovers". The worksheet that
  carries a year-Y loss is printed in the Y+1 instructions: when those were read only on a draft
  (calc._CAPITAL_LOSS_DRAFT_ONLY) or are not posted (Y+1 not in calc._CAPITAL_LOSS_VERIFIED_REVISIONS), the basis
  says which and a confirm entry asks for a re-verify. The ``carryover`` argument also takes last year's
  ``carryover_to_next_year`` as it came back (CapitalLossCarryover.model_dump()), when its ``to_year`` is this year.
* Schedule D not required (Instructions for Form 1040, Line 7 (2023-2024) / Line 7a (2025; the 2026 draft reads the
  same)): "Exception 1. You don't have to file Form 8949 or Schedule D if you aren't deferring any capital gain by
  investing in a qualified opportunity fund and both of the following apply. 1. You have no capital losses, and your
  only capital gains are capital gain distributions from Form(s) 1099-DIV, box 2a (or substitute statements); and 2.
  None of the Form(s) 1099-DIV (or substitute statements) have an amount in box 2b (unrecaptured section 1250 gain),
  box 2c (section 1202 gain), or box 2d (collectibles (28%) gain)". Only that path sets ``schedule_d_required`` False;
  a ``rate_28_gain`` or ``unrecaptured_1250_gain`` above zero rules it out (with distributions alone it can only come
  from a box 2b-2d amount). The confirm entry names the "Schedule D not required" box where the year's Form 1040
  prints it, read off the f1040 pack (beside the capital gain line from 2025, on that line itself in 2023-2024).
* The header question "Did you dispose of any investment(s) in a qualified opportunity fund during the tax year? ...
  If 'Yes,' attach Form 8949" (sd2025.txt:12-13) is never guessed: ``qof_disposed`` is required, and Yes without a
  Form 8949 page is REFUSED. A Form 1040-NR filer is REFUSED (its own capital-gain rules are not worked here).
* Amounts: a number, or a string that after strip() is digits with optional comma thousands groups and a dot before
  cents, an optional leading '-' and '$' ("1,234.56", "$1,234.56", "-$1,200.40"). Anything else ('1.234,56',
  '12,34.50', '1e3', '$ 1,234.56', '(1,234)') is REFUSED as not a well-formed amount, never guessed; so are bools,
  NaN and infinities.

Every Form 1040 line named in text comes from the year's ``form_lines`` (P-015); Schedule D's own lines are its pack
keys, so ``lines`` goes to ``fill_form(form="sched_d")`` as it is and ``independent`` (every money line filled) is
verify_form's recompute.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation, FormLineError, form_line, form_line_entry, load_knowledge

OP = "schedule_d"
FORM_KEY = "sched_d"
_MFS = "married_filing_separately"
_STATUSES = ("single", "married_filing_jointly", "married_filing_separately", "head_of_household",
             "qualifying_surviving_spouse")
_YEARS = (2023, 2024, 2025, 2026)
_FIRST_DIGITAL_YEAR = 2025          # the 2025 faces add boxes G-L (Form 1099-DA)
# Form 8949 box -> Schedule D row ("Totals for all transactions reported on Form(s) 8949 with Box A or Box G checked").
_ROW_OF_BOX = {"A": "1b", "G": "1b", "B": "2", "H": "2", "C": "3", "I": "3",
               "D": "8b", "J": "8b", "E": "9", "K": "9", "F": "10", "L": "10"}
_LONG_BOXES = frozenset("DEFJKL")
_SHORT_ROWS = ("1a", "1b", "2", "3")
_LONG_ROWS = ("8a", "8b", "9", "10")
# The forms each line's printed text names (sd2025.txt:34, 59-60).
_OTHER_FORMS = {"4": ("6252", "4684", "6781", "8824"), "11": ("4797", "2439", "6252", "4684", "6781", "8824")}
_GAIN_ONLY = {"6252": "gain from Form 6252", "4797": "Gain from Form 4797, Part I", "2439": "gain from Forms 2439"}
_MAY_CARRY_28 = frozenset({"2439", "4684", "6252", "6781", "8824"})   # 28% Rate Gain Worksheet lines 3-4
_MAY_CARRY_1250 = frozenset({"2439", "4797", "6252"})                 # Unrecaptured Section 1250 Gain Worksheet 1-11
_PAGE_KEYS = frozenset({"box", "d", "e", "g", "h", "totals", "transaction_ids", "source", "codes", "part",
                        "page_of_box", "pages_of_box", "form_key", "distinct", "year"})
_DIRECT_KEYS = frozenset({"d", "e", "h", "transaction_ids", "source", "distinct", "year"})
_OTHER_KEYS = frozenset({"line", "form", "amount", "source", "distinct"})
_K1_KEYS = frozenset({"line", "amount", "source", "distinct"})
_DIST_KEYS = frozenset({"amount", "source", "unrecaptured_1250", "section_1202", "collectibles_28", "distinct"})
_CARRYOVER_KEYS = frozenset({"short_term", "long_term", "source"})
_QDCG = "qualified_dividends_and_capital_gain"
_SDTW = "schedule_d_tax_worksheet"
# A string amount, after strip(): digits with optional comma thousands groups, a dot before cents, an optional leading
# '-' and '$'. '1.234,56', '12,34.50', '1e3', '$ 1,234.56' and '(1,234)' do not match and are refused, never guessed.
_AMOUNT_RE = re.compile(r"^-?\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$")
# The Schedule D Tax Worksheet's heading, verbatim (irstxt/irs-prior_i1040sd--2025.txt:1073-1075; the same words in
# irs-prior_i1040sd--2023.txt:1076-1078, irs-prior_i1040sd--2024.txt:1078-1080 and the 2026 draft,
# irs-dft_i1040sd--dft.txt:1214-1216). The Form 4952 clause is on line 1074 of the 2025 extract.
_SDTW_HEADING = ("Complete this worksheet only if line 18 or line 19 of Schedule D is more than zero and lines 15 and "
                 "16 of Schedule D are gains or if you file Form 4952 and you have an amount on line 4g, even if you "
                 "don't need to file Schedule D. Otherwise, complete the Qualified Dividends and Capital Gain Tax "
                 "Worksheet")
_SDTW_4952_CLAUSE = "if you file Form 4952 and you have an amount on line 4g, even if you don't need to file Schedule D"


class TaxComputation(BaseModel):
    """Which worksheet figures the tax on the Form 1040 tax line, as Schedule D's Part III sends it."""

    model_config = ConfigDict(extra="forbid")

    worksheet: str | None = Field(description="'qualified_dividends_and_capital_gain' (line 20 Yes, or line 22 Yes "
                                              "without Form 4952, or Schedule D not required), "
                                              "'schedule_d_tax_worksheet' (line 20 No, or line 22 Yes with "
                                              "form_4952_filed true; no calc op computes it), or None (the regular "
                                              "tax).")
    tax_with_preferential_rates: dict[str, Any] | None = Field(
        default=None,
        description="With the Qualified Dividends and Capital Gain Tax Worksheet: the Schedule D arguments of calc "
                    "op tax_with_preferential_rates (net_long_term_gain = line 15, net_short_term_gain = line 7, "
                    "filing_status, year). The caller adds taxable_income and qualified_dividends.")
    reason: str


class CapitalLossCarryover(BaseModel):
    """The Capital Loss Carryover Worksheet (lines 1-13) for next year's Schedule D lines 6 and 14."""

    model_config = ConfigDict(extra="forbid")

    to_year: int
    short_term: int = Field(description="Worksheet line 8 -> next year's Schedule D line 6 (a positive amount).")
    long_term: int = Field(description="Worksheet line 13 -> next year's Schedule D line 14 (a positive amount).")
    taxable_income_before_capital_loss: int | None = Field(
        default=None, description="The taxable income passed, with the line 21 deduction NOT yet subtracted.")
    taxable_income: int | None = Field(
        default=None, description="Worksheet line 1: the Form 1040 taxable income as filed (form_lines "
                                  "f1040.taxable_income), which may be negative.")
    loss_absorbed: int = Field(default=0, description="Worksheet line 4: the part of the loss this year used up.")
    worksheet_lines: dict[str, str] = Field(default_factory=dict)
    basis: str


class ScheduleDResult(BaseModel):
    """Result of :func:`schedule_d`: Schedule D (Form 1040), every line filled."""

    model_config = ConfigDict(extra="forbid")

    lines: dict[str, int | bool] = Field(description="Every line to fill, keyed by the sched_d pack's own keys (the "
                                                     "money lines and the Yes/No boxes). Pass to fill_form(form="
                                                     "'sched_d') with the name and identifying_number.")
    independent: dict[str, int] = Field(description="The money lines: verify_form's `independent` for the sched_d "
                                                    "pack (the recompute).")
    destinations: dict[str, int] = Field(description="f1040.capital_gain: line 16 when a gain, minus line 21 when a "
                                                     "loss, 0 when zero.")
    net_short_term: int = Field(description="Line 7.")
    net_long_term: int = Field(description="Line 15.")
    net_capital: int = Field(description="Line 16.")
    deduction: int = Field(description="Line 21 as a positive amount (0 when line 16 is not a loss).")
    tax_computation: TaxComputation
    carryover_to_next_year: CapitalLossCarryover | None = Field(
        description="Next year's lines 6 and 14; None when it cannot be worked here (see `confirm`).")
    sources: dict[str, list[str]] = Field(description="Per input line, the transaction ids or sources it adds.")
    schedule_d_required: bool = Field(description="False only under the Form 1040 instructions' Exception 1 "
                                                  "(capital gain distributions alone, no box 2b-2d amount).")
    confirm: list[str] = Field(default_factory=list, description="Facts the filer must confirm before filing.")
    inputs: dict[str, Any]
    work: str
    citation: Citation
    citations: list[Citation]


def _refuse(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text} No number is given here.")


def _amount(value: Any, name: str) -> Decimal:
    """A money input: an int, Decimal or finite float as it is, or a strictly formed string (``_AMOUNT_RE``)."""
    if isinstance(value, bool) or value is None:
        raise _refuse(f"{name} must be a number, got {value!r}.")
    if isinstance(value, str):
        text = value.strip()
        if not _AMOUNT_RE.match(text):      # 'NaN' and 'Infinity' as text too: the same rule as form_8949 / schedule_b
            raise _refuse(f"{name} is not a well-formed amount: '{value}' (digits, optional comma thousands groups, "
                          f"a dot before cents, e.g. 1,234.56).")
        number = Decimal(text.replace("$", "").replace(",", ""))
    else:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise _refuse(f"{name} must be a number, got {value!r}.") from None
    if not number.is_finite():
        raise _refuse(f"{name} must be a finite number, got {value!r}.")
    return number


def _dollars(value: Decimal | int) -> int:
    """IRS whole-dollar rounding: 50 cents or more rounds away from zero."""
    from taxfill_core.verify import irs_round  # noqa: PLC0415

    return irs_round(value)


def _whole(value: Any, name: str) -> int:
    """A Form 8949 page total, in whole dollars: this op's convention (the IRS also allows a Form 8949 in cents)."""
    amount = _amount(value, name)
    if amount != amount.to_integral_value():
        # irs-prior_i8949--2025.txt:191-192 (2023: :167-168; 2024: :154-155), Rounding Off to Whole Dollars: "You can
        # round off cents to whole dollars on Form 8949. If you do round to whole dollars, round all amounts."
        raise _refuse(f"{name} = {value!r} has cents: this op takes Form 8949 pages kept in whole dollars, each row "
                      f"rounded as calc op form_8949 builds them (its schedule_d_input). The IRS also allows a Form "
                      f"8949 kept in cents ('You can round off cents to whole dollars on Form 8949', Instructions for "
                      f"Form 8949, Rounding Off to Whole Dollars), which this op does not take: pass the pages calc "
                      f"op form_8949 returns.")
    return int(amount)


def _same_year(entry: dict[str, Any], name: str, year: int, what: str) -> None:
    """A page or a line 1a/8a total stamped with its tax year (calc op form_8949 emits ``year``) must be this year's."""
    stamped = entry.get("year")
    if stamped is None:
        return
    if isinstance(stamped, bool) or not isinstance(stamped, (int, str)) or not str(stamped).strip().isdigit():
        raise _refuse(f"{name}.year must be the tax year the page was built for, got {stamped!r}.")
    if int(str(stamped).strip()) != year:
        raise _refuse(f"{name} is a TY{int(str(stamped).strip())} {what} on a TY{year} Schedule D: pass the "
                      f"{year} pages and totals (calc op form_8949 for {year}).")


def _fmt(n: int) -> str:
    return f"-${-n:,}" if n < 0 else f"${n:,}"


def _bool_or_none(value: Any, name: str) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    raise _refuse(f"{name} must be true or false, got {value!r}.")


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _ids(value: Any, name: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise _refuse(f"{name} must be a list of transaction ids, got {value!r}.")
    out = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise _refuse(f"{name} has an empty or non-text id {item!r}.")
        out.append(item.strip())
    return out


def _codes(value: Any, name: str) -> frozenset[str] | None:
    """Form 8949 column (f) codes on a page (None: not passed)."""
    if value is None:
        return None
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, (list, tuple, set, frozenset)):
        raise _refuse(f"{name} must be a list of Form 8949 column (f) codes, got {value!r}.")
    out: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise _refuse(f"{name} must be a list of Form 8949 column (f) codes, got {value!r}.")
        out.update(ch for ch in item.upper() if ch.isalpha())
    return frozenset(out)


def _pack_keys(year: int) -> tuple[str, ...]:
    """The year's sched_d pack line keys, in printed order."""
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / FORM_KEY / "pack.yaml"
    if not path.is_file():
        raise _refuse(f"no Schedule D pack ships for {year}, so its lines have no keys.")
    return tuple(f.line for f in load_pack(path).fields)


def _schedule_d_instructions(year: int) -> Citation:
    if year == 2026:
        return Citation(source="Instructions for Schedule D (Form 1040) (2026) — DRAFT, dated Dec 2, 2026 (no final "
                               "posted 2026-12-17): Lines 1a and 8a; Capital Gain Distributions; Lines 18, 19, 21; "
                               "Capital Loss Carryover Worksheet; Schedule D Tax Worksheet",
                        url="https://www.irs.gov/pub/irs-dft/i1040sd--dft.pdf")
    return Citation(source=f"Instructions for Schedule D (Form 1040) ({year}): Lines 1a and 8a; Capital Gain "
                           f"Distributions; Lines 18, 19, 21; Capital Loss Carryover Worksheet; Schedule D Tax "
                           f"Worksheet; Rounding Off to Whole Dollars",
                    url=f"https://www.irs.gov/pub/irs-prior/i1040sd--{year}.pdf")


def _form_1040_instructions(year: int, capital_line: str) -> Citation:
    title = f"Instructions for Form 1040 ({year})" + (" — DRAFT (no final posted 2026-12-17)" if year == 2026 else "")
    return Citation(source=f"{title}: Line {capital_line} Capital Gain or (Loss), Exception 1 ('You don't have to "
                           f"file Form 8949 or Schedule D ...'); Qualified Dividends and Capital Gain Tax Worksheet",
                    url=("https://www.irs.gov/pub/irs-dft/i1040gi--dft.pdf" if year == 2026
                         else f"https://www.irs.gov/pub/irs-prior/i1040gi--{year}.pdf"))


def _only_because_4952(lead: str) -> str:
    """The confirm entry for a Schedule D Tax Worksheet reached only through Form 4952 (its line 4g clause)."""
    return (f"{lead} only because Form 4952 is filed. The Schedule D Tax Worksheet's heading applies it when 'you file "
            f"Form 4952 and you have an amount on line 4g'; with nothing on that Form 4952 line, the heading's "
            f"'Otherwise' sends the tax to the Qualified Dividends and Capital Gain Tax Worksheet (calc op "
            f"tax_with_preferential_rates, with line 15 and line 7 as its Schedule D arguments).")


def _sdtw_by_hand(lead: str, pack: Any, year: int) -> str:
    """The confirm entry that the Schedule D Tax Worksheet is the filer's to work: no calc op computes it."""
    return (f"{lead}, so the tax on Form 1040 line {form_line(pack, 'f1040.tax')} comes from the Schedule D Tax "
            f"Worksheet (28% and 25% rate gain), which no calc op computes: work it from the Instructions for Schedule "
            f"D ({year}). Its heading: '{_SDTW_HEADING}'.")


def _not_required_box(pack: Any, year: int) -> str:
    """How to check Form 1040's "Schedule D not required" box, where the year's face prints it.

    Read off the year's f1040 pack (no line number typed here, P-015): the box's key is '<line>.<...not_required>'.
    The 2023 and 2024 faces print it on the capital gain line itself, "7 Capital gain or (loss). Attach Schedule D if
    required. If not required, check here" (irstxt/f1040_2023.txt:65, f1040_2024.txt:67); the 2025 and 2026 faces
    split it off beside that line, "7a Capital gain or (loss). Attach Schedule D if required" / "b Check if: Schedule
    D not required" (irstxt/f1040_2025.txt:77-78, f1040_2026.txt:81-82).
    """
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / "f1040" / "pack.yaml"
    keys = ([f.line for f in load_pack(path).fields
             if f.type == "checkbox" and f.line.partition(".")[2].endswith("not_required")] if path.is_file() else [])
    if not keys:
        return (f"check the 'Schedule D not required' box the Form 1040 prints with line "
                f"{form_line(pack, 'f1040.capital_gain')} (no {year} f1040 pack maps it: find it on the face)")
    box_line = keys[0].partition(".")[0]
    if box_line == form_line_entry(pack, "f1040.capital_gain").line:
        return (f"check its 'Schedule D not required' box, printed on line {form_line(pack, 'f1040.capital_gain')} "
                f"itself (the face: 'If not required, check here'; fill_form key '{keys[0]}')")
    return (f"check the 'Schedule D not required' box on line {box_line}, printed beside it (the face: 'Check if: "
            f"Schedule D not required'; fill_form key '{keys[0]}')")


def _distinct(entry: dict[str, Any], name: str) -> bool:
    return bool(_bool_or_none(entry.get("distinct"), f"{name}.distinct"))


def _parse_pages(raw: Any, year: int) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise _refuse(f"form_8949_pages must be a list of page totals, got {type(raw).__name__}.")
    allowed = "ABCDEFGHIJKL" if year >= _FIRST_DIGITAL_YEAR else "ABCDEF"
    pages = []
    for i, page in enumerate(raw):
        name = f"form_8949_pages[{i}]"
        if not isinstance(page, dict):
            raise _refuse(f"{name} must be a mapping {{box, d, e, g, h, transaction_ids?, source?, codes?}}, got "
                          f"{page!r}.")
        unknown = set(page) - _PAGE_KEYS
        if unknown:
            raise _refuse(f"{name} has unknown keys {sorted(unknown)}; a page is {{box, d, e, g, h, transaction_ids?, "
                          f"source?, codes?, year?}}.")
        _same_year(page, name, year, "Form 8949 page")
        box = _text(page.get("box")).upper()
        if box not in _ROW_OF_BOX:
            raise _refuse(f"{name}.box {page.get('box')!r} is not a Form 8949 box (A-F, and G-L from TY2025).")
        if box not in allowed:
            raise _refuse(f"{name} is a box {box} page, but the {year} Form 8949 prints only boxes A-F (boxes G-L, "
                          f"Form 1099-DA digital assets, first appear on the 2025 form) and the {year} Schedule D line "
                          f"{_ROW_OF_BOX[box]} reads 'with Box {chr(ord(box) - 6)} checked'.")
        part = page.get("part")
        if part is not None:
            long_box = box in _LONG_BOXES
            if str(part).strip().upper() not in (("II", "2") if long_box else ("I", "1")):
                raise _refuse(f"{name}: box {box} is a Part {'II' if long_box else 'I'} box, but the page says part "
                              f"{part!r}.")
        totals = page.get("totals")
        if totals is not None:
            if not isinstance(totals, dict) or any(k in page for k in ("d", "e", "g", "h")):
                raise _refuse(f"{name}: pass the page's totals either as d, e, g, h or as totals {{d, e, g, h}}, not "
                              f"both.")
            src = totals
        else:
            src = page
        missing = [k for k in ("d", "e", "h") if src.get(k) is None]
        if missing:
            raise _refuse(f"{name} is missing {missing}: each Form 8949 page's line 2 totals columns (d), (e), (g) "
                          f"and (h).")
        d = _whole(src["d"], f"{name}.d")
        e = _whole(src["e"], f"{name}.e")
        g = _whole(src.get("g") if src.get("g") is not None else 0, f"{name}.g")
        h = _whole(src["h"], f"{name}.h")
        if d < 0 or e < 0:
            raise _refuse(f"{name}: proceeds (d) {d} and cost (e) {e} cannot be negative.")
        if h != d - e + g:
            raise _refuse(f"{name} (box {box}): column (h) {h} is not (d) {d} - (e) {e} + (g) {g} = {d - e + g} (the "
                          f"column (h) head: 'Subtract column (e) from column (d) and combine the result with column "
                          f"(g)'). Fix the page before it reaches Schedule D.")
        ids = _ids(page.get("transaction_ids"), f"{name}.transaction_ids")
        source = _text(page.get("source"))
        pages.append({"name": name, "box": box, "row": _ROW_OF_BOX[box], "d": d, "e": e, "g": g, "h": h, "ids": ids,
                      "source": source, "codes": _codes(page.get("codes"), f"{name}.codes"),
                      "distinct": _distinct(page, name),
                      "label": ids or [source or name]})
    return pages


def _parse_direct(raw: Any, year: int) -> dict[str, dict[str, Any]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise _refuse(f"direct must be a mapping {{'1a': {{d, e, ...}}, '8a': {{...}}}}, got {raw!r}.")
    unknown = set(raw) - {"1a", "8a"}
    if unknown:
        raise _refuse(f"direct takes only '1a' and '8a' (the totals of transactions not reported on Form 8949), got "
                      f"{sorted(unknown)}; Form 8949 totals go in form_8949_pages by box.")
    out = {}
    for line, entry in raw.items():
        name = f"direct['{line}']"
        if not isinstance(entry, dict):
            raise _refuse(f"{name} must be a mapping {{d, e, transaction_ids? | source}}, got {entry!r}.")
        bad = set(entry) - _DIRECT_KEYS
        if bad:
            extra = (" Line 1a and 8a have no column (g): the face defines them as transactions 'for which you have "
                     "no adjustments'; an adjusted transaction goes on Form 8949." if "g" in bad else "")
            raise _refuse(f"{name} has unknown keys {sorted(bad)}; it is {{d, e, transaction_ids? | source, year?}}."
                          f"{extra}")
        _same_year(entry, name, year, f"line {line} total")
        if entry.get("d") is None or entry.get("e") is None:
            raise _refuse(f"{name} needs d (proceeds) and e (cost or other basis).")
        d_raw, e_raw = _amount(entry["d"], f"{name}.d"), _amount(entry["e"], f"{name}.e")
        if d_raw < 0 or e_raw < 0:
            raise _refuse(f"{name}: proceeds {d_raw} and basis {e_raw} cannot be negative.")
        ids = _ids(entry.get("transaction_ids"), f"{name}.transaction_ids")
        source = _text(entry.get("source"))
        if not ids and not source:
            raise _refuse(f"{name} needs its provenance: transaction_ids (the lots it adds) or source (the statement "
                          f"total it copies).")
        d, e = _dollars(d_raw), _dollars(e_raw)
        h = d - e
        if entry.get("h") is not None:
            given = _amount(entry["h"], f"{name}.h")
            if given != h:
                raise _refuse(f"{name}.h {entry['h']!r} is not d {d} - e {e} = {h}: line {line} adds the lots with "
                              f"cents, rounds each column once, then subtracts (column (h) = (d) - (e)).")
        out[line] = {"name": name, "d": d, "e": e, "h": h, "d_cents": d_raw, "e_cents": e_raw, "ids": ids,
                     "source": source, "distinct": _distinct(entry, name), "label": ids or [source]}
    return out


def _parse_entries(raw: Any, name: str, keys: frozenset[str]) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise _refuse(f"{name} must be a list, got {type(raw).__name__}.")
    out = []
    for i, entry in enumerate(raw):
        label = f"{name}[{i}]"
        if not isinstance(entry, dict):
            raise _refuse(f"{label} must be a mapping, got {entry!r}.")
        bad = set(entry) - keys
        if bad:
            raise _refuse(f"{label} has unknown keys {sorted(bad)}; allowed: {sorted(keys)}.")
        if entry.get("amount") is None:
            raise _refuse(f"{label} needs its amount.")
        source = _text(entry.get("source"))
        if not source:
            raise _refuse(f"{label} needs its source (the form or statement the amount is copied from).")
        out.append({"name": label, "raw": entry, "amount": _amount(entry["amount"], f"{label}.amount"),
                    "source": source, "distinct": _distinct(entry, label)})
    return out


def _carryover_source(carryover: Any, year: int) -> str:
    """Check the ``carryover`` argument's shape and return its source.

    Two shapes: {short_term, long_term, source} (last year's worksheet lines 8 and 13, typed in), or last year's
    ``carryover_to_next_year`` as it came back (CapitalLossCarryover.model_dump()), whose ``to_year`` must be this
    year and whose source is derived from it.
    """
    if isinstance(carryover, dict) and "to_year" in carryover:
        unknown = set(carryover) - set(CapitalLossCarryover.model_fields)
        if unknown:
            raise _refuse(f"carryover has unknown keys {sorted(unknown)}: it is either {{short_term, long_term, "
                          f"source}} or last year's carryover_to_next_year as calc op schedule_d returned it "
                          f"({sorted(CapitalLossCarryover.model_fields)}).")
        to_year = carryover["to_year"]
        if isinstance(to_year, bool) or not isinstance(to_year, (int, str)) or not str(to_year).strip().isdigit():
            raise _refuse(f"carryover.to_year must be a tax year, got {to_year!r}.")
        to_year = int(str(to_year).strip())
        if to_year != year:
            raise _refuse(f"carryover is a carryover_to_next_year for TY{to_year} (worked on a TY{to_year - 1} "
                          f"Schedule D), not for TY{year}: wrong year. Lines 6 and 14 take the carryover of the "
                          f"TY{year - 1} Schedule D.")
        missing = [k for k in ("short_term", "long_term") if carryover.get(k) is None]
        if missing:
            raise _refuse(f"carryover (a carryover_to_next_year) is missing {missing}: its worksheet lines 8 and 13.")
        basis = _text(carryover.get("basis"))
        return f"calc schedule_d carryover_to_next_year from TY{year - 1}" + (f": {basis}" if basis else "")
    if not isinstance(carryover, dict) or set(carryover) - _CARRYOVER_KEYS:
        raise _refuse(f"carryover must be {{short_term, long_term, source}} (last year's Capital Loss Carryover "
                      f"Worksheet lines 8 and 13) or last year's carryover_to_next_year as calc op schedule_d returned "
                      f"it, got {carryover!r}.")
    return _text(carryover.get("source"))


def _double_count(pages: list[dict[str, Any]], direct: dict[str, dict[str, Any]], others: list[dict[str, Any]],
                  k1s: list[dict[str, Any]], dists: list[dict[str, Any]]) -> None:
    seen: dict[str, str] = {}
    for where, ids in [(p["name"], p["ids"]) for p in pages] + [(r["name"], r["ids"]) for r in direct.values()]:
        for tid in ids:
            if tid in seen:
                raise _refuse(f"transaction id {tid!r} is in {seen[tid]} and again in {where}: the same sale counted "
                              f"twice (double counting). A transaction goes on Form 8949 OR in the line 1a/8a total, "
                              f"once.")
            seen[tid] = where
    # A page or a line 1a/8a total WITH transaction ids is told apart by its ids (above); one carrying only a source
    # is a statement total, and the same statement total twice is a re-import. The key holds the destination (a page's
    # box, line 1a / 8a, an other form's or K-1's line, line 13 for a distribution): one Schedule K-1 whose net
    # short-term and net long-term results happen to be equal goes on lines 5 and 12 ("5 Net short-term gain or
    # (loss) from partnerships, S corporations, estates, and trusts from Schedule(s) K-1" / "12 Net long-term ...",
    # sd2025.txt:35, 61), two entries and not one statement twice. A box A / G page and line 1a (box D / J and line 8a)
    # take the same basis-reported sales of one term ("Totals for all short-term transactions reported on Form 1099-B
    # for which basis was reported to the IRS ... However, if you choose to report all these transactions on Form
    # 8949, leave this line blank and go to line 1b"), so one statement total on both is the same sales twice.
    groups: dict[tuple[str, str, tuple[Any, ...]], list[dict[str, Any]]] = {}
    same_sales_as = {"A": "line 1a", "G": "line 1a", "D": "line 8a", "J": "line 8a"}
    for p in pages:
        if p["source"] and not p["ids"]:
            where = same_sales_as.get(str(p["box"]).upper(), f"box {p['box']}")
            groups.setdefault((p["source"].casefold(), where, ("de", p["d"], p["e"])), []).append(p)
    for line, r in direct.items():
        if r["source"] and not r["ids"]:
            groups.setdefault((r["source"].casefold(), f"line {line}", ("de", r["d"], r["e"])), []).append(r)
    for entry in [*others, *k1s]:
        groups.setdefault((entry["source"].casefold(), f"line {entry['line']}", ("amount", entry["amount"])),
                          []).append(entry)
    for entry in dists:
        groups.setdefault((entry["source"].casefold(), "line 13", ("amount", entry["amount"])), []).append(entry)
    for (_source, _where, _sig), entries in groups.items():
        if len(entries) > 1 and not all(x["distinct"] for x in entries):
            raise _refuse(f"{' and '.join(x['name'] for x in entries)} carry the same source "
                          f"{entries[0]['source']!r} and the same amounts: a re-imported statement counts it twice. "
                          f"If they really are separate items, pass distinct=true on each.")


def schedule_d(
    year: int,
    filing_status: str,
    qof_disposed: bool | None = None,
    form_8949_pages: list[dict[str, Any]] | None = None,
    direct: dict[str, dict[str, Any]] | None = None,
    other_forms: list[dict[str, Any]] | None = None,
    k1: list[dict[str, Any]] | None = None,
    capital_gain_distributions: list[dict[str, Any]] | None = None,
    carryover: dict[str, Any] | None = None,
    rate_28_gain: Any = None,
    unrecaptured_1250_gain: Any = None,
    form_4952_filed: bool | None = None,
    has_qualified_dividends: bool | None = None,
    taxable_income_before_capital_loss: Any = None,
    nonresident_alien: bool = False,
    knowledge_dir: str | Path | None = None,
) -> ScheduleDResult:
    """Schedule D (Form 1040), line by line. See the module docstring for the rules and their sources.

    Args:
        qof_disposed: the header question (required).
        form_8949_pages: each Form 8949 page's line 2 totals {box, d, e, g, h, transaction_ids?, source?, codes?,
            year?} (calc op form_8949's schedule_d_input), whole dollars, h = d - e + g; a year must be this one.
        direct: {'1a': {d, e, transaction_ids? | source, year?}, '8a': {...}} — the Exception 1 totals, with cents.
        other_forms: [{line: '4' | '11', form, amount, source}] — Forms 6252, 4684, 6781, 8824, 4797, 2439 results.
        k1: [{line: '5' | '12', amount, source}]. capital_gain_distributions: [{amount (1099-DIV box 2a), source,
            unrecaptured_1250? (2b), section_1202? (2c), collectibles_28? (2d)}].
        carryover: {short_term, long_term, source} — last year's worksheet lines 8 and 13, positive — or last year's
            result.carryover_to_next_year as it came back (its to_year must be this year).
        rate_28_gain / unrecaptured_1250_gain: lines 18 and 19 from their worksheets. form_4952_filed: the line 20
            answer (asked only when lines 18 and 19 are both zero or blank), also read on line 22 Yes for the
            Schedule D Tax Worksheet. has_qualified_dividends: the line 22 answer when the face reaches it.
        taxable_income_before_capital_loss: taxable income without the line 21 deduction, for next year's carryover.
        Any entry may carry distinct=true to say it is not a re-import of another with the same source and amounts.
        Amount strings are digits with optional comma thousands groups and a dot before cents ('1,234.56',
        '$1,234.56'); any other string is refused.
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int tax year, got {year!r}")
    if filing_status not in _STATUSES:
        raise ValueError(f"unknown filing_status {filing_status!r} — use one of: {', '.join(_STATUSES)}")
    if nonresident_alien:
        raise _refuse("a nonresident alien reports capital gains on Form 1040-NR (effectively connected gains on its "
                      "Schedule D; other U.S.-source gains on Schedule NEC at 30% or the treaty rate), a route this "
                      "op does not work.")
    if year not in _YEARS:
        raise _refuse(f"Schedule D is worked for TY2023-2026 only (the shipped sched_d packs); {year} is outside.")
    try:
        pack = load_knowledge("federal", year, base_dir=knowledge_dir)
        for role in ("f1040.capital_gain", "f1040.qualified_dividends", "f1040.taxable_income", "f1040.tax"):
            form_line(pack, role)  # every Form 1040 line the text names is read off the year's face (P-015)
    except FileNotFoundError:
        raise _refuse(f"there is no federal knowledge pack for {year}.") from None
    except FormLineError as exc:
        raise _refuse(str(exc)) from None
    pack_keys = _pack_keys(year)
    qof = _bool_or_none(qof_disposed, "qof_disposed")
    if qof is None:
        raise _refuse("qof_disposed is required: the header question 'Did you dispose of any investment(s) in a "
                      "qualified opportunity fund during the tax year?' is printed for every Schedule D filer and is "
                      "never guessed. Pass true or false.")
    form_4952 = _bool_or_none(form_4952_filed, "form_4952_filed")
    has_qd = _bool_or_none(has_qualified_dividends, "has_qualified_dividends")

    pages = _parse_pages(form_8949_pages, year)
    direct_rows = _parse_direct(direct, year)
    others = _parse_entries(other_forms, "other_forms", _OTHER_KEYS)
    for o in others:
        line = _text(str(o["raw"].get("line", ""))) if o["raw"].get("line") is not None else ""
        form = _text(str(o["raw"].get("form", ""))).upper().replace("FORM", "").strip()
        if line not in _OTHER_FORMS:
            raise _refuse(f"{o['name']}.line must be '4' (short-term) or '11' (long-term), got {o['raw'].get('line')!r}.")
        if form not in _OTHER_FORMS[line]:
            raise _refuse(f"{o['name']}: Form {form or '?'} does not go on Schedule D line {line}; the face names Forms "
                          f"{', '.join(_OTHER_FORMS[line])} there.")
        if form in _GAIN_ONLY and o["amount"] < 0:
            raise _refuse(f"{o['name']}: line {line} takes the {_GAIN_ONLY[form]} (the face prints 'gain', not 'gain or "
                          f"(loss)'), so {o['amount']} cannot be negative.")
        o["line"], o["form"] = line, form
    k1s = _parse_entries(k1, "k1", _K1_KEYS)
    for k in k1s:
        line = str(k["raw"].get("line", "")).strip()
        if line not in ("5", "12"):
            raise _refuse(f"{k['name']}.line must be '5' (net short-term) or '12' (net long-term), got "
                          f"{k['raw'].get('line')!r}.")
        k["line"] = line
    dists = _parse_entries(capital_gain_distributions, "capital_gain_distributions", _DIST_KEYS)
    for dist in dists:
        if dist["amount"] < 0:
            raise _refuse(f"{dist['name']}.amount {dist['amount']} is negative: Form 1099-DIV box 2a is never a loss.")
        for key, box in (("unrecaptured_1250", "2b"), ("section_1202", "2c"), ("collectibles_28", "2d")):
            value = dist["raw"].get(key)
            part = Decimal(0) if value is None else _amount(value, f"{dist['name']}.{key}")
            if part < 0 or part > dist["amount"]:
                raise _refuse(f"{dist['name']}.{key} (box {box}) {part} must be between 0 and box 2a "
                              f"{dist['amount']}: box {box} is part of box 2a.")
            dist[key] = part
    st_co = lt_co = 0
    co_source = ""
    if carryover is not None:
        co_source = _carryover_source(carryover, year)
        st_raw = _amount(carryover.get("short_term", 0), "carryover.short_term")
        lt_raw = _amount(carryover.get("long_term", 0), "carryover.long_term")
        if st_raw < 0 or lt_raw < 0:
            raise _refuse(f"a negative carryover (short_term {st_raw}, long_term {lt_raw}): lines 6 and 14 are printed "
                          f"inside parentheses and take worksheet lines 8 and 13 as POSITIVE amounts ('If zero or "
                          f"less, enter -0-'); a prior-year gain does not carry over.")
        st_co, lt_co = _dollars(st_raw), _dollars(lt_raw)
        if (st_co or lt_co) and not co_source:
            raise _refuse("carryover needs its source (last year's Capital Loss Carryover Worksheet, lines 8 and 13).")
    if not (pages or direct_rows or others or k1s or dists or st_co or lt_co):
        raise _refuse("nothing was passed for Schedule D: no Form 8949 page, line 1a/8a total, other form, Schedule "
                      "K-1, capital gain distribution or carryover.")
    _double_count(pages, direct_rows, others, k1s, dists)
    if qof and not pages:
        raise _refuse("qof_disposed is true, and the face says 'If \"Yes,\" attach Form 8949 and see its instructions "
                      "for additional requirements for reporting your gain or loss', but no Form 8949 page was "
                      "passed (a QOF disposal never goes on line 1a/8a: those totals exclude a 1099-B with the QOF "
                      "box checked).")

    # ── Parts I and II ─────────────────────────────────────────────────────────
    v: dict[str, int] = {}
    lines: dict[str, int | bool] = {}
    sources: dict[str, list[str]] = {}
    parts: list[str] = [f"Schedule D ({year}), {filing_status}."]
    for line, entry in direct_rows.items():
        v[f"{line}.d"], v[f"{line}.e"], v[f"{line}.h"] = entry["d"], entry["e"], entry["h"]
        lines.update({f"{line}.d": entry["d"], f"{line}.e": entry["e"], f"{line}.h": entry["h"]})
        sources[line] = list(entry["label"])
        parts.append(f"Line {line}: d {entry['d_cents']} -> {_fmt(entry['d'])}, e {entry['e_cents']} -> "
                     f"{_fmt(entry['e'])} (added with cents, rounded once), h = {_fmt(entry['h'])}.")
    for row in ("1b", "2", "3", "8b", "9", "10"):
        on_row = [p for p in pages if p["row"] == row]
        if not on_row:
            continue
        for col in ("d", "e", "g", "h"):
            v[f"{row}.{col}"] = sum(p[col] for p in on_row)
            if col != "g" or v[f"{row}.g"]:
                lines[f"{row}.{col}"] = v[f"{row}.{col}"]
        sources[row] = [x for p in on_row for x in p["label"]]
        boxes = "/".join(sorted({p["box"] for p in on_row}))
        parts.append(f"Line {row}: {len(on_row)} Form 8949 page(s), box {boxes}: d {_fmt(v[row + '.d'])}, e "
                     f"{_fmt(v[row + '.e'])}, g {_fmt(v[row + '.g'])}, h {_fmt(v[row + '.h'])}.")

    def total(entries: list[dict[str, Any]], line: str) -> None:
        on_line = [x for x in entries if x["line"] == line]
        if on_line:
            v[line] = _dollars(sum((x["amount"] for x in on_line), Decimal(0)))
            lines[line] = v[line]
            sources[line] = [x["source"] for x in on_line]
            parts.append(f"Line {line}: " + " + ".join(f"{x['amount']} ({x['source']})" for x in on_line)
                         + f" = {_fmt(v[line])}.")

    total(others, "4")
    total(k1s, "5")
    if st_co:
        v["6"] = lines["6"] = st_co
        sources["6"] = [co_source]
    h = {row: v.get(f"{row}.h", 0) for row in (*_SHORT_ROWS, *_LONG_ROWS)}
    v["7"] = h["1a"] + h["1b"] + h["2"] + h["3"] + v.get("4", 0) + v.get("5", 0) - st_co
    lines["7"] = v["7"]
    parts.append(f"Line 6 carryover {_fmt(st_co)} (positive, subtracted); line 7 = "
                 f"{' + '.join(_fmt(h[r]) for r in _SHORT_ROWS)} + {_fmt(v.get('4', 0))} + {_fmt(v.get('5', 0))} - "
                 f"{_fmt(st_co)} = {_fmt(v['7'])}.")
    total(others, "11")
    total(k1s, "12")
    if dists:
        for dist in dists:
            dist["line"] = "13"
        total(dists, "13")
    if lt_co:
        v["14"] = lines["14"] = lt_co
        sources["14"] = [co_source]
    v["15"] = (h["8a"] + h["8b"] + h["9"] + h["10"] + v.get("11", 0) + v.get("12", 0) + v.get("13", 0) - lt_co)
    lines["15"] = v["15"]
    parts.append(f"Line 14 carryover {_fmt(lt_co)}; line 15 = {' + '.join(_fmt(h[r]) for r in _LONG_ROWS)} + "
                 f"{_fmt(v.get('11', 0))} + {_fmt(v.get('12', 0))} + {_fmt(v.get('13', 0))} - {_fmt(lt_co)} = "
                 f"{_fmt(v['15'])}.")

    # ── Part III ───────────────────────────────────────────────────────────────
    from taxfill_core import calc  # noqa: PLC0415

    line7, line15 = v["7"], v["15"]
    line16 = v["16"] = lines["16"] = line7 + line15
    mfs = filing_status == _MFS
    cap = calc._CAPITAL_LOSS_CAP_MFS if mfs else calc._CAPITAL_LOSS_CAP
    line21 = min(-line16, cap) if line16 < 0 else 0
    confirm: list[str] = []
    destination = line16 if line16 > 0 else (-line21 if line16 < 0 else 0)
    line17: bool | None = None
    line20: bool | None = None
    line22: bool | None = None
    line18 = line19 = 0
    given_18 = None if rate_28_gain is None else _dollars(_amount(rate_28_gain, "rate_28_gain"))
    given_19 = None if unrecaptured_1250_gain is None else _dollars(_amount(unrecaptured_1250_gain,
                                                                            "unrecaptured_1250_gain"))
    for value, name in ((given_18, "rate_28_gain"), (given_19, "unrecaptured_1250_gain")):
        if value is not None and value < 0:
            raise _refuse(f"{name} {value} is negative: the worksheet's last line reads 'If zero or less, enter -0-'.")
    if line16 > 0:
        parts.append(f"Line 16 = {_fmt(line7)} + {_fmt(line15)} = {_fmt(line16)}, a gain: Form 1040 line "
                     f"{form_line(pack, 'f1040.capital_gain')} {_fmt(line16)}.")
        line17 = line15 > 0
    elif line16 < 0:
        parts.append(f"Line 16 = {_fmt(line7)} + {_fmt(line15)} = {_fmt(line16)}, a loss: lines 17-20 are skipped; "
                     f"line 21 = the smaller of {_fmt(-line16)} and {_fmt(cap)}"
                     + (" (married filing separately)" if mfs else "")
                     + f" = {_fmt(line21)}, entered positive; Form 1040 line {form_line(pack, 'f1040.capital_gain')} {_fmt(-line21)}.")
    else:
        parts.append(f"Line 16 = {_fmt(line7)} + {_fmt(line15)} = $0: lines 17-21 are skipped and Form 1040 line "
                     f"{form_line(pack, 'f1040.capital_gain')} is -0-.")
    if line17 is True:
        long_pages = [p for p in pages if p["box"] in _LONG_BOXES]
        known_28 = ([f"{p['name']} (box {p['box']}) code {'/'.join(sorted(p['codes'] & {'C', 'Q'}))}"
                     for p in long_pages if p["codes"] and p["codes"] & {"C", "Q"}]
                    + [f"{d['name']} box 2{'c' if d['section_1202'] else 'd'} ({d['source']})"
                       for d in dists if d["collectibles_28"] or d["section_1202"]])
        maybe_28 = ([f"{o['name']} Form {o['form']} ({o['source']})" for o in others
                     if o["line"] == "11" and o["form"] in _MAY_CARRY_28]
                    + [f"{k['name']} Schedule K-1 ({k['source']})" for k in k1s if k["line"] == "12"])
        known_1250 = [f"{d['name']} box 2b ({d['source']})" for d in dists if d["unrecaptured_1250"]]
        maybe_1250 = ([f"{o['name']} Form {o['form']} ({o['source']})" for o in others
                       if o["line"] == "11" and o["form"] in _MAY_CARRY_1250]
                      + [f"{k['name']} Schedule K-1 ({k['source']})" for k in k1s if k["line"] == "12"])
        missing = []
        if given_18 is None and (known_28 or maybe_28):
            missing.append(f"line 18 (rate_28_gain, the 28% Rate Gain Worksheet's line 7): "
                           f"{'; '.join(known_28 + maybe_28)} "
                           + ("is a collectibles or section 1202 item" if known_28 else
                              "can carry collectibles gain (the worksheet's lines 3 and 4)"))
        if given_19 is None and (known_1250 or maybe_1250):
            missing.append(f"line 19 (unrecaptured_1250_gain, the Unrecaptured Section 1250 Gain Worksheet's line "
                           f"18): {'; '.join(known_1250 + maybe_1250)} "
                           + ("reports unrecaptured section 1250 gain" if known_1250 else
                              "can carry unrecaptured section 1250 gain (the line 19 instructions' list)"))
        if missing:
            raise _refuse(f"lines 15 ({_fmt(line15)}) and 16 ({_fmt(line16)}) are both gains, so line 17 is Yes and "
                          f"the face asks for " + " and ".join(missing) + ". This op does not work those worksheets: "
                          "pass the amounts (0 when the worksheet gives none).")
        if given_18 is None and any(p["codes"] is None for p in long_pages):
            confirm.append("Line 18 is blank: no Form 8949 Part II page named a code C (collectibles) or Q (section "
                           "1202 exclusion), but some pages were passed without their codes. Confirm none of their "
                           "sales is a collectible or QSB stock; otherwise pass rate_28_gain.")
        if given_19 is None and long_pages:
            confirm.append("Line 19 is blank: confirm no Form 8949 Part II sale is an interest in a partnership that "
                           "owned section 1250 property or depreciated real property (the Unrecaptured Section 1250 "
                           "Gain Worksheet's lines 10 and 12); otherwise pass unrecaptured_1250_gain.")
        line18, line19 = given_18 or 0, given_19 or 0
        if line18:
            v["18"] = lines["18"] = line18
            sources["18"] = ["rate_28_gain (28% Rate Gain Worksheet line 7)"]
        if line19:
            v["19"] = lines["19"] = line19
            sources["19"] = ["unrecaptured_1250_gain (Unrecaptured Section 1250 Gain Worksheet line 18)"]
        # Line 20 (sd2025.txt:91): "Are lines 18 and 19 both zero or blank and you are not filing Form 4952?" With
        # line 18 or 19 above zero the answer is No whatever Form 4952 says, so the question is asked only when both
        # are zero or blank.
        if line18 or line19:
            line20 = False
            filed_text = ("Form 4952 " + ("filed" if form_4952 else "not filed") if form_4952 is not None else
                          "Form 4952 not asked (line 18 or 19 is above zero, so line 20 is No either way)")
        else:
            if form_4952 is None:
                raise _refuse(f"line 17 is Yes, so line 20 asks 'Are lines 18 and 19 both zero or blank and you are "
                              f"not filing Form 4952?' (line 18 {_fmt(line18)}, line 19 {_fmt(line19)}: both zero or "
                              f"blank, so the answer turns on Form 4952): pass form_4952_filed (true or false).")
            line20 = not form_4952
            filed_text = "Form 4952 " + ("filed" if form_4952 else "not filed")
        parts.append(f"Line 17 Yes (lines 15 and 16 both gains); line 18 {_fmt(line18)}, line 19 {_fmt(line19)}, "
                     f"{filed_text}: line 20 {'Yes' if line20 else 'No'}; lines 21 and 22 are not completed.")
    else:
        if line17 is False:
            parts.append("Line 17 No (line 15 is not a gain): lines 18-21 are skipped.")
        if (given_18 or given_19):
            confirm.append(f"rate_28_gain / unrecaptured_1250_gain were passed, but the face skips lines 18 and 19 "
                           f"here (line 16 {_fmt(line16)}, line 15 {_fmt(line15)}): they are not entered.")
        if has_qd is None:
            raise _refuse(f"line 16 is {_fmt(line16)}"
                          + (" and line 15 is not a gain (line 17 No)" if line17 is False else "")
                          + f", so the face goes to line 22, 'Do you have qualified dividends on Form 1040, 1040-SR, or "
                            f"1040-NR, line {form_line(pack, 'f1040.qualified_dividends')}?': pass has_qualified_dividends (true or false).")
        line22 = has_qd
        parts.append(f"Line 22 {'Yes' if line22 else 'No'}.")
    if line21:
        v["21"] = lines["21"] = line21

    # ── The Yes/No boxes ───────────────────────────────────────────────────────
    lines["qof.yes" if qof else "qof.no"] = True
    if line17 is not None:
        lines["17.yes" if line17 else "17.no"] = True
    if line20 is not None:
        lines["20.yes" if line20 else "20.no"] = True
    if line22 is not None:
        lines["22.yes" if line22 else "22.no"] = True
    unknown_keys = set(lines) - set(pack_keys)
    if unknown_keys:  # an internal error, never a caller's: every key must be the pack's own
        raise RuntimeError(f"schedule_d produced keys the {year} sched_d pack does not map: {sorted(unknown_keys)}")
    lines = {k: lines[k] for k in pack_keys if k in lines}   # the face's order
    independent = {k: val for k, val in lines.items() if not isinstance(val, bool)}

    # ── Exception 1 (Schedule D not required) ──────────────────────────────────
    flagged = [d for d in dists if d["unrecaptured_1250"] or d["section_1202"] or d["collectibles_28"]]
    # A line 18 or 19 amount passed with distributions alone can only come from a Form 1099-DIV box 2b-2d amount
    # (Capital Gain Distributions: box 2b on line 11 of the Unrecaptured Section 1250 Gain Worksheet, box 2d on line 4
    # of the 28% Rate Gain Worksheet, box 2c through the section 1202 exclusion), which Exception 1's condition 2
    # rules out.
    worksheet_gain = [f"line {name} {_fmt(amount)} ({arg})" for name, amount, arg in
                      (("18", given_18, "rate_28_gain"), ("19", given_19, "unrecaptured_1250_gain"))
                      if amount is not None and amount > 0]
    dists_only = bool(dists) and not (pages or direct_rows or others or k1s or st_co or lt_co)
    exception_1 = dists_only and not (flagged or worksheet_gain or qof)
    if exception_1:
        confirm.append(f"Schedule D is NOT required (Instructions for Form 1040, Exception 1): the only capital gains "
                       f"are capital gain distributions from Form 1099-DIV box 2a, with no capital loss and no box "
                       f"2b, 2c or 2d amount. Enter {_fmt(v['13'])} on Form 1040 line "
                       f"{form_line(pack, 'f1040.capital_gain')} and {_not_required_box(pack, year)} — provided no "
                       f"capital gain is being deferred by investing in a qualified opportunity fund.")
    elif dists_only and (flagged or worksheet_gain):
        why = ([f"{'; '.join(d['name'] for d in flagged)} has a box 2b, 2c or 2d amount"] if flagged else []) + (
            [f"{' and '.join(worksheet_gain)} was passed, which with distributions alone can only come from a Form "
             f"1099-DIV box 2b, 2c or 2d amount: confirm the amount against the Form(s) 1099-DIV"]
            if worksheet_gain and not flagged else [])
        confirm.append("Schedule D is required although the only gains are capital gain distributions: "
                       + "; ".join(why) + " (Exception 1, condition 2: 'None of the Form(s) 1099-DIV (or substitute "
                       "statements) have an amount in box 2b (unrecaptured section 1250 gain), box 2c (section 1202 "
                       "gain), or box 2d (collectibles (28%) gain)').")

    # ── Tax computation ────────────────────────────────────────────────────────
    args = {"net_long_term_gain": line15, "net_short_term_gain": line7, "filing_status": filing_status, "year": year}
    if line20 is True and exception_1:
        tax = TaxComputation(worksheet=_QDCG, tax_with_preferential_rates=args,
                             reason="Schedule D not required, with capital gain distributions on Form 1040 line "
                                    f"{form_line(pack, 'f1040.capital_gain')}: the Qualified Dividends and Capital "
                                    "Gain Tax Worksheet (its line 3, 'No. Enter the amount from' that line, which is "
                                    "Schedule D line 15 here).")
    elif line20 is True:
        tax = TaxComputation(worksheet=_QDCG, tax_with_preferential_rates=args,
                             reason="Line 20 Yes: 'Complete the Qualified Dividends and Capital Gain Tax Worksheet "
                                    "in the instructions for' the tax on Form 1040 line "
                                    f"{form_line(pack, 'f1040.tax')}.")
    elif line20 is False:
        tax = TaxComputation(worksheet=_SDTW, reason=f"Line 20 No: 'Complete the Schedule D Tax Worksheet in the "
                                                     f"instructions' for the tax on Form 1040 line "
                                                     f"{form_line(pack, 'f1040.tax')}"
                                                     + (f" (its heading: '{_SDTW_4952_CLAUSE}')."
                                                        if exception_1 and form_4952 is True else "."))
        if not line18 and not line19:
            confirm.append(_only_because_4952("Line 20 is No"))
        confirm.append(_sdtw_by_hand("Line 20 is No", pack, year))
    elif line22 is True and form_4952 is True:
        # The line 22 path never asks about Form 4952, but the worksheet's heading does: "or if you file Form 4952
        # and you have an amount on line 4g, even if you don't need to file Schedule D" (_SDTW_HEADING).
        tax = TaxComputation(worksheet=_SDTW,
                             reason=f"Line 22 Yes (qualified dividends on Form 1040 line "
                                    f"{form_line(pack, 'f1040.qualified_dividends')}) and Form 4952 is filed: the "
                                    f"Schedule D Tax Worksheet's heading applies it '{_SDTW_4952_CLAUSE}', for the tax "
                                    f"on Form 1040 line {form_line(pack, 'f1040.tax')}.")
        confirm.append(_only_because_4952("Line 22 is Yes and the Schedule D Tax Worksheet is used"))
        confirm.append(_sdtw_by_hand("Line 22 is Yes and Form 4952 is filed", pack, year))
    elif line22 is True:
        tax = TaxComputation(worksheet=_QDCG, tax_with_preferential_rates=args,
                             reason=f"Line 22 Yes (qualified dividends on Form 1040 line {form_line(pack, 'f1040.qualified_dividends')}): the Qualified "
                                    "Dividends and Capital Gain Tax Worksheet, whose line 3 is 'the smaller of line 15 "
                                    "or line 16 of Schedule D. If either line 15 or line 16 is blank or a loss, enter "
                                    "-0-'.")
        if form_4952 is None:
            # The heading's Form 4952 clause, irstxt/irs-prior_i1040sd--2025.txt:1074 (_SDTW_HEADING).
            confirm.append(f"Line 22 is Yes, so the tax on Form 1040 line {form_line(pack, 'f1040.tax')} goes to the "
                           f"Qualified Dividends and Capital Gain Tax Worksheet, but form_4952_filed was not passed. "
                           f"The Schedule D Tax "
                           f"Worksheet's heading also applies that worksheet '{_SDTW_4952_CLAUSE}' (Instructions for "
                           f"Schedule D ({year}), Schedule D Tax Worksheet). If you file Form 4952 with an amount on "
                           f"its line 4g, the tax comes from the Schedule D Tax Worksheet instead (no calc op computes "
                           f"it): pass form_4952_filed.")
    else:
        tax = TaxComputation(worksheet=None, reason="Line 22 No: 'Complete the rest of Form 1040, 1040-SR, or "
                                                    "1040-NR' — the regular tax, no capital gain worksheet.")
    if tax.worksheet == _QDCG:
        confirm.append(f"Figure the tax on Form 1040 line {form_line(pack, 'f1040.tax')} with calc op tax_with_preferential_rates "
                       f"(tax_computation.tax_with_preferential_rates plus taxable_income and qualified_dividends) — "
                       f"unless Form 1040 line {form_line(pack, 'f1040.taxable_income')} is zero or less, when neither "
                       f"worksheet is used.")

    # ── Carryover to next year ─────────────────────────────────────────────────
    citations_extra: list[Citation] = []
    ti_in = None if taxable_income_before_capital_loss is None else _dollars(
        _amount(taxable_income_before_capital_loss, "taxable_income_before_capital_loss"))
    carry: CapitalLossCarryover | None
    if line16 >= 0:
        carry = CapitalLossCarryover(to_year=year + 1, short_term=0, long_term=0, taxable_income_before_capital_loss=ti_in,
                                     basis="Line 16 is not a loss: 'Otherwise, you don't have any carryovers' (the "
                                           "Capital Loss Carryover Worksheet's heading).")
    elif year not in calc._CAPITAL_LOSS_VERIFIED_REVISIONS:
        carry = None
        confirm.append(f"Line 16 is a loss of {_fmt(-line16)}, so part of it may carry to {year + 1}, but the "
                       f"worksheet that carries a {year} loss forward is printed in the {year + 1} Instructions for "
                       f"Schedule D, which are not published, and calc's Capital Loss Carryover Worksheet is not yet "
                       f"verified for {year} (calc._CAPITAL_LOSS_VERIFIED_REVISIONS). No carryover is given: work it "
                       f"from the {year + 1} instructions when they post (the {year} draft's worksheet reads like "
                       f"2023-2025's).")
    elif ti_in is None:
        carry = None
        confirm.append(f"Line 16 is a loss of {_fmt(-line16)}"
                       + (f", more than line 21's {_fmt(line21)}, so a carryover to {year + 1} remains"
                          if -line16 > line21 else "")
                       + ": pass taxable_income_before_capital_loss (taxable income without the line 21 deduction) "
                         f"to work the Capital Loss Carryover Worksheet; its line 1 is Form 1040 line {form_line(pack, 'f1040.taxable_income')}, "
                         "kept negative when it would be.")
    else:
        worksheet = calc.capital_loss_limitation(
            short_term=line7 + st_co, long_term=line15 + lt_co, taxable_income_before_capital_loss=ti_in,
            filing_status=filing_status, year=year, short_term_carryover_in=st_co, long_term_carryover_in=lt_co,
            knowledge_dir=knowledge_dir)
        theirs = (worksheet.net_short_term, worksheet.net_long_term, worksheet.deduction)
        if theirs != (line7, line15, line21):  # an internal error: both read the same face
            raise RuntimeError(f"schedule_d and capital_loss_limitation disagree on lines 7/15/21: "
                               f"{(line7, line15, line21)} vs {theirs}")
        row = worksheet.years[0]
        # The worksheet that carries a {year} loss is printed in the {year + 1} instructions: say how those were read.
        nxt = year + 1
        if nxt in calc._CAPITAL_LOSS_DRAFT_ONLY:
            draft_url, dated = calc._CAPITAL_LOSS_DRAFT_ONLY[nxt]
            how_read = f"which were read only on the IRS DRAFT at {draft_url}, dated {dated}: not final"
            confirm.append(f"The worksheet that carries a {year} loss into {nxt} is printed in the {nxt} Instructions "
                           f"for Schedule D, posted only as a DRAFT ({draft_url}, dated {dated}); its lines 1-13 read "
                           f"word for word as the {year} worksheet's (calc._CAPITAL_LOSS_DRAFT_ONLY). Re-verify the "
                           f"carryover against the final {nxt} instructions.")
        elif nxt not in calc._CAPITAL_LOSS_VERIFIED_REVISIONS:
            read = calc._capital_loss_revisions_read()
            how_read = (f"which are not posted: lines 1-13 are quoted from the revisions read, which agree line for "
                        f"line: {read}")
            confirm.append(f"The worksheet that carries a {year} loss into {nxt} is printed in the {nxt} Instructions "
                           f"for Schedule D, which are not posted: the carryover follows lines 1-13 as the revisions "
                           f"read print them ({read}), which agree line for line. Re-verify the carryover against the "
                           f"{nxt} instructions when they post.")
        else:
            how_read = f"read on the final revision, i1040sd--{nxt}.pdf"
        carry = CapitalLossCarryover(
            to_year=nxt, short_term=worksheet.short_term_carryover, long_term=worksheet.long_term_carryover,
            taxable_income_before_capital_loss=ti_in, taxable_income=row.taxable_income_after_deduction,
            loss_absorbed=worksheet.loss_absorbed, worksheet_lines=dict(worksheet.worksheet_lines),
            basis=f"calc.capital_loss_limitation: the Capital Loss Carryover Worksheet that carries a {year} loss "
                  f"into {nxt}, printed in the {nxt} Instructions for Schedule D, {how_read}.")
        citations_extra = list(worksheet.citations)
        parts.append(f"Carryover to {nxt}: worksheet line 1 = {_fmt(ti_in)} - {_fmt(line21)} = "
                     f"{_fmt(row.taxable_income_after_deduction)}; line 4 {_fmt(worksheet.loss_absorbed)}; line 8 "
                     f"short-term {_fmt(worksheet.short_term_carryover)}, line 13 long-term "
                     f"{_fmt(worksheet.long_term_carryover)}.")

    # ── Confirm ────────────────────────────────────────────────────────────────
    if year == 2026:
        confirm.append("TY2026 is a REHEARSAL: the 2026 Schedule D face is final (irs-prior/f1040sd--2026.pdf), but "
                       "its instructions are only a DRAFT (irs-dft/i1040sd--dft.pdf, dated Dec 2, 2026; read "
                       "2026-12-17). Every figure here is projection-grade until the final instructions post.")
        confirm.append("Form 8949 for 2026 is only a DRAFT (irs-dft/f8949--dft.pdf, 'Created 4/1/26'; "
                       "irs-prior/f8949--2026.pdf is not posted): the 2026 lines 1b, 2, 3, 8b, 9 and 10 total its "
                       "pages, and lines 1a and 8a rest on its Exception 1. Re-verify at the final.")
    if qof:
        confirm.append("A QOF investment was disposed of: follow the Form 8949 instructions' additional requirements "
                       "and complete Form 8997 Part III ('Disposal of QOF Investment', Instructions for Schedule D).")
    if direct_rows:
        confirm.append("Lines 1a / 8a take only transactions with a Form 1099-B"
                       + (" or 1099-DA" if year >= _FIRST_DIGITAL_YEAR else "")
                       + " showing basis reported to the IRS, no adjustment in the basis or the type of gain, the "
                         "Ordinary and QOF boxes not checked and no collectibles; anything else goes on Form 8949.")
    if st_co or lt_co:
        confirm.append(f"Lines 6 / 14 ({_fmt(st_co)} / {_fmt(lt_co)}) are last year's Capital Loss Carryover "
                       f"Worksheet lines 8 and 13 ({co_source}): tie them to last year's return.")
        if mfs:
            confirm.append("If you and your spouse once filed a joint return and are filing separate returns, any "
                           "capital loss carryover from the joint return can be deducted only on the return of the "
                           "spouse who actually had the loss (the worksheet's heading).")
    if mfs and line21:
        confirm.append(f"Line 21's limit on a separate return is $1,500 (the face: '($3,000), or if married filing "
                       f"separately, ($1,500)'); {_fmt(-line16 - line21)} of this year's loss is not deducted now.")
    if dists:
        confirm.append("Line 13 takes only the capital gain distributions that belong to you: as a nominee, report "
                       "your share and attach a statement of the full amount (Capital Gain Distributions).")

    inputs = {
        "year": year, "filing_status": filing_status, "qof_disposed": qof,
        "form_8949_pages": [{k: p[k] for k in ("box", "d", "e", "g", "h", "ids", "source")}
                            | {"codes": sorted(p["codes"]) if p["codes"] is not None else None} for p in pages],
        "direct": {line: {"d": str(r["d_cents"]), "e": str(r["e_cents"]), "ids": r["ids"], "source": r["source"]}
                   for line, r in direct_rows.items()},
        "other_forms": [{"line": o["line"], "form": o["form"], "amount": str(o["amount"]), "source": o["source"]}
                        for o in others],
        "k1": [{"line": k["line"], "amount": str(k["amount"]), "source": k["source"]} for k in k1s],
        "capital_gain_distributions": [{"amount": str(d["amount"]), "source": d["source"],
                                        "unrecaptured_1250": str(d["unrecaptured_1250"]),
                                        "section_1202": str(d["section_1202"]),
                                        "collectibles_28": str(d["collectibles_28"])} for d in dists],
        "carryover": {"short_term": st_co, "long_term": lt_co, "source": co_source},
        "rate_28_gain": given_18, "unrecaptured_1250_gain": given_19, "form_4952_filed": form_4952,
        "has_qualified_dividends": has_qd, "taxable_income_before_capital_loss": ti_in,
    }
    parts.append("Whole dollars: each Form 8949 page as totalled, each other line added with cents and rounded once.")
    face = Citation(source=f"Schedule D (Form 1040) {year}, Capital Gains and Losses, Parts I-III",
                    url=f"https://www.irs.gov/pub/irs-prior/f1040sd--{year}.pdf")
    citations = [face, _schedule_d_instructions(year),
                 _form_1040_instructions(year, form_line(pack, "f1040.capital_gain")),
                 *citations_extra]
    return ScheduleDResult(
        lines=lines,
        independent=independent,
        destinations={"f1040.capital_gain": destination},
        net_short_term=line7,
        net_long_term=line15,
        net_capital=line16,
        deduction=line21,
        tax_computation=tax,
        carryover_to_next_year=carry,
        sources=sources,
        schedule_d_required=not exception_1,
        confirm=confirm,
        inputs=inputs,
        work=" ".join(parts),
        citation=face,
        citations=citations,
    )
