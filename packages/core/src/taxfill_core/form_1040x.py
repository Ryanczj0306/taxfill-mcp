"""Form 1040-X (Rev. December 2025), Amended U.S. Individual Income Tax Return, lines 1-23 (JX1, P-042).

``form_1040x`` is the calc op for the amended return's arithmetic, which used to be the agent's own: columns A / B / C
of lines 1-15 and the bottom section (lines 16-23). It takes the ORIGINAL return as filed and the CORRECTED return,
each as that year's Form 1040 lines keyed by the year's f1040 pack keys (plus its Schedule 3 lines keyed by the
sched_3 pack keys), the payment history, and the filer's choices, for TY2023-2025. Every year is figured on the Rev.
December 2025 face (the f1040x packs for 2023 and 2024 pin that blank and keep line 4b empty by a year rule). TY2026
is REFUSED: its 1040-X is the Rev. December 2026 draft, laid out differently. Years before 2023 have no f1040x pack.

Sources, read 2026-12-19: the face, irs.gov/pub/irs-prior/f1040x--2025.pdf; the Instructions for Form 1040-X (Rev.
December 2025), irs.gov/pub/irs-pdf/i1040x.pdf ("i1040x", page numbers as printed); the Instructions for Form 1040 for
the year amended (the estimated tax penalty line). Every Form 1040 and Schedule 3 line named in text comes from the
year's ``form_lines`` (P-015), so the crosswalk below names form_lines keys, not printed numbers.

* Column A (i1040x p. 7): "Enter the amounts from your original return, unless any of the following apply. 1. You
  previously amended that return. 2. You were audited and changes were made to your originally filed return. 3. You
  received a notice from the IRS advising they made changes to your return. In any of these cases, column A needs to
  reflect the amount to which your originally filed return was adjusted." Column A comes from ``original`` unless
  ``previously_adjusted`` gives it; ``previously_amended`` true (case 1) or an IRS change to the refund (cases 2-3)
  without ``previously_adjusted`` is REFUSED: the adjusted figures are on the filer's papers, never guessed here.
* Column B: "Enter the net increase or decrease for each line that you are changing." Column C: "Add the increase in
  column B to the amount in column A, or Subtract the decrease in column B from the amount in column A. For any item
  you don't change, enter the amount from column A in column C." Here C is the corrected return and B = C - A.
* Crosswalk (1040-X line <- form_lines key; each key's printed line is read off that year's face):
  1 <- f1040.agi; 2 <- f1040.deduction; 3 = 1 - 2 ("Subtract line 2 from line 1", not floored);
  4a <- f1040.qbi_deduction; 4b <- f1040.sched_1a (2025 only: "Schedule 1-A and these deductions were introduced in
  2025", i1040x p. 8; a 2023/2024 amount is REFUSED); 5 = taxable income (below); 6 <- f1040.tax_before_credits;
  7 <- f1040.nonrefundable_credits ("Enter your total nonrefundable credits in column A", p. 8);
  8 = max(0, 6 - 7) (= f1040.tax_after_credits, checked); 10 <- f1040.other_taxes ("the amount you reported on the
  line for total other taxes from Schedule 2", p. 9); 11 = 8 + 10 (= f1040.total_tax, checked);
  12 <- f1040.withholding + sched3.excess_ss ("any federal income tax withheld and any excess social security and
  tier 1 RRTA tax withheld (SS/RRTA)", p. 9); 13 <- f1040.estimated_payments ("Also include any of your prior year's
  overpayment that you elected to apply", p. 9); 14 <- f1040.eic; 15 <- f1040.actc + f1040.aotc +
  f1040.adoption_credit (2025) + sched3.premium_tax_credit + sched3.fuel_tax_credit + sched3.other_payments_total
  ("the total of the refundable credits from Schedule 8812 (Form 1040), Form 8863, the recovery rebate (as
  applicable), and Schedule 3 (Form 1040)", p. 9): the corrected return's Schedule 3 total minus its extension
  payment and its excess SS/RRTA, which go to 1040-X lines 16 and 12. Line 15's boxes: "Check as applicable the boxes
  for Schedule 8812 (Form 1040), and Forms 2439, 4136, 8885, 8863, and 8962" and "in the blank area after "other
  (specify)," list all of your refundable credits for which there is not a checkbox. Include the form number for the
  credit if there is one." A box is checked for a credit in column A or C (this op's reading of "as applicable").
  "Other (specify)" names the section 1341 credit (form_lines sched3.section_1341_credit) and the other refundable
  credits' write-in, every 13z text field of that year's sched_3 pack joined (2024 prints it on two rows, 13z.type
  and 13z.type_continued). Schedule 3's elective payment election amount and deferred net 965 tax (sched_3 keys 13c,
  13d) are REFUSED: this op does not place them.
* Line 5 (p. 8): "If the taxable income on the return you are amending is $0 and you have made changes on [this
  form's] line 1, 2, or 4b, enter on line 5, column A, the actual taxable income instead of $0. Enclose a negative
  amount in parentheses. The amounts in columns A and B can be less than zero. However, if the result for column C is
  zero or less, you must enter -0- in column C." Column A is then 3 - 4a - 4b and column B the change in that amount;
  otherwise column A is max(0, 3 - 4a - 4b), the face's "Subtract the total of lines 4a and 4b from line 3". A
  ``previously_adjusted['5']`` that is neither (as the rule applies) is REFUSED (TX1040X-4).
* Line 6's method (p. 8): "Indicate the method(s) you used to figure the tax entered on line 6": Table, TCW, Sch D,
  Sch J, QDCGTW, FEITW, F8615 (``tax_method``; any other text is REFUSED).
* Line 16 (p. 9): "Any amount paid with your request for an extension on Form 4868 ... or Form 2350 ... but don't
  include the convenience fee you were charged" (the corrected return's sched3.extension_payment, which must match
  the original's: an extension payment the original left out, or a change in it, is REFUSED with what to do, since
  whether the IRS already credited it when it processed the original is not an input) and "The amount you paid with your original return, regardless of method. Also include any
  additional payments you made after it was filed. However, don't include payments of interest or penalties, or the
  convenience fee you were charged." The tax paid with the original is at most the original's f1040.amount_owed less
  its f1040.es_penalty ("You sent a check for $1,500 with your original return, reflecting a payment of $1,400 in
  taxes and a $100 estimated tax penalty. When completing Form 1040-X, enter $1,400 on line 16"). An original return
  with tax due and no ``paid_with_original`` is REFUSED (asked, never assumed).
* Line 17 (face): "Total payments. Add lines 12 through 15, column C, and line 16".
* Line 18 (p. 10): "Enter the overpayment from your original return. If your original return was changed by the IRS
  and the result was an additional overpayment of tax, also include that amount on line 18. Don't include interest
  you received on any refund. Any additional refund you are entitled to on Form 1040-X will be sent separately from
  any refund you haven't yet received from your original return." Line 18 is the original's f1040.overpaid (the
  refund, the amount applied to next year and any penalty taken out of it), or ``previously_adjusted['18']``. A
  refund received that differs from the original's f1040.refund is REFUSED unless ``refund_difference`` says why:
  'treasury_offset' (an offset for past-due debts: line 18 stays the original overpayment) or 'not_yet_issued'
  (the instructions above), or 'irs_adjustment' with ``previously_adjusted``.
* Lines 19-23 (face; p. 10): 19 = 17 - 18 ("If line 18 is larger than line 17, line 19 will be negative. You will owe
  additional tax. To figure the amount owed, treat the amount on line 19 as positive and add it to the amount on line
  11. Enter the result on line 20."); 20 = max(0, 11C - 19); 21 = max(0, 19 - 11C); 23 = ``apply_to_estimated_tax``
  ("Enter on line 23 the amount, if any, from line 21 you want applied to your estimated tax for next year. Also enter
  that tax year in the space provided. No interest will be paid on this amount."), at most line 21, with
  ``estimated_tax_year`` after the amended year; 22 = 21 - 23. An original election to apply an overpayment stays:
  "If you elected to apply any part of an overpayment on your original return to your next year's estimated tax, you
  can't reverse that election on your amended return" (p. 10).
* REFUSED with the paper procedure: either return a Form 1040-NR (or a switch between Form 1040 and Form 1040-NR).
  i1040x p. 2, Resident and nonresident aliens: "If you are filing Form 1040-X on paper to amend Form 1040-NR, or to
  file the correct return, do the following. Enter your name, current address, and social security number (SSN) or
  individual taxpayer identification number (ITIN) on the front of Form 1040-X. Don't enter any other information on
  page 1. Also don't complete Part I on page 2 of Form 1040-X. Enter in Part II-Explanation of Changes the reason you
  are filing Form 1040-X. Complete a new or corrected return (Form 1040, 1040-SR, 1040-NR, etc.). Across the top of
  the new or corrected return, write "Amended." Attach the new or corrected return to the back of Form 1040-X." A
  dual-status return is REFUSED too (this op's limit, not an IRS rule: its lines are not one Form 1040's).
* Filing status (i1040x p. 6, Amended Return Filing Status, and p. 7; Pub. 501 (2025) pp. 6 and 8). A joint return to
  any other status (married filing separately, head of household, single, qualifying surviving spouse) is REFUSED: "In
  general, you can't change your filing status from a joint return to separate returns after the due date of the
  original return." (p. 6; the face: "Caution: In general, you can't change your filing status from married filing
  jointly to married filing separately after the return due date."). The cases where a joint return does give way are
  not worked here (no input for them), and the refusal names them: a change by the due date; Pub. 501 p. 8's Exception,
  "A personal representative for a decedent can change from a joint return elected by the surviving spouse to a separate
  return for the decedent"; and Pub. 501 p. 6, Annulled marriages: "If you obtain a court decree of annulment, which
  holds that no valid marriage ever existed, you are considered unmarried even if you filed joint returns for earlier
  years. File amended returns (Form(s) 1040-X) claiming single or head of household status for all tax years that are
  affected by the annulment and not closed by the statute of limitations for filing a tax return." A separate return to
  a joint return ("A separate return includes a return filed by you or your spouse claiming married filing separately,
  single, or head of household filing status", Pub. 501 p. 8), and qualifying surviving spouse to a joint return (not in
  that definition: this op gates it the same, its own limit), needs ``spouse_filed_original`` (never assumed): column B
  "combine[s] the amounts from your spouse's return as originally filed (or as previously adjusted) ... If your spouse
  didn't file an original return, include your spouse's income, deductions, credits, other taxes, etc., in the amounts
  you enter in column B." (p. 7, step 2). With false, the corrected joint return is column C, column A and lines 16 and
  18 are the filer's own original return's, and the confirm notes give p. 6's name order and Part II reason and p. 7's
  "Both of you must sign". With true it is REFUSED: the spouse's original return, payments and overpayment would enter
  column B and lines 16 and 18, and they are not inputs here (this op's limit; without them the spouse's withholding
  enters line 17 through column C while line 18 holds only the filer's overpayment, so a refund the spouse already
  received would be paid again).
* REFUSED as well: a net
  operating loss or general business credit carryback (the face's line 1 and line 7 boxes; i1040x p. 4, Loss or
  credit carryback: "Write or type "Carryback Claim" at the top of page 1", with the computations p. 5 lists
  attached: not worked here); a
  missing required line, a line with cents (this op's whole-dollar convention), a negative amount on a line that is
  never negative, a key that is not the year's own pack key, and a return whose own arithmetic does not hold (its
  taxable income, total tax and total payments; on the original also the overpayment, amount owed and refund lines,
  with the estimated tax penalty rule of the year's Form 1040 instructions). The f1040 pack's other relations are
  checked when every line they name was passed.

The result's ``lines`` go to fill_form(form="f1040x") with the name, address and identifying number; ``independent``
(every money line filled) is verify_form's recompute, and the f1040x relations check C = A + B on each line.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation, FormLineError, form_line, form_line_entry, load_knowledge

OP = "form_1040x"
FORM_KEY = "f1040x"
REVISION = "Rev. December 2025"
# The years figured on the Rev. December 2025 face (verify's 1040-X chart and line 5 checks read it too).
YEARS = (2023, 2024, 2025)
_NR = "1040-NR"
_FORMS = ("1040", "1040-SR", _NR)
_STATUS_BOX = {
    "single": "single",
    "married_filing_jointly": "mfj",
    "married_filing_separately": "mfs",
    "head_of_household": "hoh",
    "qualifying_surviving_spouse": "qss",
}
_JOINT = "married_filing_jointly"
# i1040x p. 8, Line 6: the codes to enter on the dotted line.
_METHODS = ("Table", "TCW", "Sch D", "Sch J", "QDCGTW", "FEITW", "F8615")
_RETURN_KEYS = frozenset({"form", "filing_status", "dual_status", "lines", "schedule_3", "source"})
_PAYMENT_KEYS = frozenset({"paid_with_extension", "paid_with_original", "paid_after_filing", "refund_received",
                           "refund_difference"})
_REFUND_DIFFERENCES = ("treasury_offset", "not_yet_issued", "irs_adjustment")
_ADJUSTED_LINES = ("1", "2", "4a", "4b", "6", "7", "10", "12", "13", "14", "15")
_ADJUSTED_KEYS = frozenset({*_ADJUSTED_LINES, "5", "18", "source"})
_SCHED3_WRITE_IN = "13z."  # the sched_3 pack's 13z write-in text fields: 13z.type (and 2024's 13z.type_continued)
_SCHED3_REFUSED = {"13c": "elective payment election amount", "13d": "deferred amount of net 965 tax liability"}
_COLUMN_LINES = ("1", "2", "3", "4a", "4b", "5", "6", "7", "8", "10", "11", "12", "13", "14", "15")
# 1040-X line -> the form_lines keys whose amounts it adds (a key without a line that year adds 0).
CROSSWALK: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("1", ("f1040.agi",)),
    ("2", ("f1040.deduction",)),
    ("4a", ("f1040.qbi_deduction",)),
    ("4b", ("f1040.sched_1a",)),
    ("6", ("f1040.tax_before_credits",)),
    ("7", ("f1040.nonrefundable_credits",)),
    ("10", ("f1040.other_taxes",)),
    ("12", ("f1040.withholding", "sched3.excess_ss")),
    ("13", ("f1040.estimated_payments",)),
    ("14", ("f1040.eic",)),
    ("15", ("f1040.actc", "f1040.aotc", "f1040.adoption_credit", "sched3.premium_tax_credit",
            "sched3.fuel_tax_credit", "sched3.other_payments_total")),
)
# Lines whose amount is never below zero on the face (the AGI line may be).
_NON_NEGATIVE = ("f1040.deduction", "f1040.qbi_deduction", "f1040.sched_1a", "f1040.taxable_income",
                 "f1040.tax_before_credits", "f1040.nonrefundable_credits", "f1040.tax_after_credits",
                 "f1040.other_taxes", "f1040.total_tax", "f1040.withholding", "f1040.estimated_payments",
                 "f1040.eic", "f1040.actc", "f1040.aotc", "f1040.adoption_credit", "f1040.other_payments",
                 "f1040.total_payments", "f1040.overpaid", "f1040.refund", "f1040.applied_to_estimated_tax",
                 "f1040.amount_owed", "f1040.es_penalty")
_REQUIRED = ("f1040.agi", "f1040.deduction", "f1040.taxable_income", "f1040.tax_before_credits", "f1040.total_tax",
             "f1040.total_payments")
# Every key the op reads, checked against the year's registry before any number is figured.
_ROLES = tuple(sorted({*(r for _, roles in CROSSWALK for r in roles), *_NON_NEGATIVE, *_REQUIRED,
                       "sched3.extension_payment", "sched3.total_payments", "sched3.section_1341_credit"}))
# The 1040-X face's own captions (Rev. 12-2025), for Part II.
_LABELS = {
    "1": "Adjusted gross income", "2": "Itemized deductions or standard deduction", "3": "Subtract line 2 from line 1",
    "4a": "Qualified business income deduction",
    "4b": "Deductions for tips, overtime, car loan interest, and seniors from Schedule 1-A",
    "5": "Taxable income", "6": "Tax", "7": "Nonrefundable credits", "8": "Subtract line 7 from line 6",
    "10": "Other taxes", "11": "Total tax",
    "12": "Federal income tax withheld and excess social security and tier 1 RRTA tax withheld",
    "13": "Estimated tax payments, including amount applied from prior year's return",
    "14": "Earned income credit (EIC)", "15": "Refundable credits",
}
# A string amount, after strip(): digits with optional comma thousands groups, a dot before cents, an optional leading
# '-' and '$' (the schedule_d / form_8949 rule). Anything else is refused, never guessed.
_AMOUNT_RE = re.compile(r"^-?\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$")
# i1040x p. 2, Resident and nonresident aliens, verbatim.
_PAPER_PROCEDURE = (
    "\"If you are filing Form 1040-X on paper to amend Form 1040-NR, or to file the correct return, do the following. "
    "Enter your name, current address, and social security number (SSN) or individual taxpayer identification number "
    "(ITIN) on the front of Form 1040-X. Don't enter any other information on page 1. Also don't complete Part I on "
    "page 2 of Form 1040-X. Enter in Part II-Explanation of Changes the reason you are filing Form 1040-X. Complete a "
    "new or corrected return (Form 1040, 1040-SR, 1040-NR, etc.). Across the top of the new or corrected return, "
    "write \"Amended.\" Attach the new or corrected return to the back of Form 1040-X.\" (Instructions for Form 1040-X "
    "(Rev. December 2025), Resident and nonresident aliens, p. 2)"
)
# Pub. 501 (2025), p. 8, Separate Returns After Joint Return, Exception, and p. 6, Annulled marriages, verbatim.
_PERSONAL_REPRESENTATIVE = (
    "\"A personal representative for a decedent can change from a joint return elected by the surviving spouse to a "
    "separate return for the decedent. The personal representative has 1 year from the due date (including "
    "extensions) of the return to make the change.\" (Pub. 501 (2025), Separate Returns After Joint Return, "
    "Exception, p. 8)"
)
_ANNULMENT = (
    "\"If you obtain a court decree of annulment, which holds that no valid marriage ever existed, you are considered "
    "unmarried even if you filed joint returns for earlier years. File amended returns (Form(s) 1040-X) claiming "
    "single or head of household status for all tax years that are affected by the annulment and not closed by the "
    "statute of limitations for filing a tax return.\" (Pub. 501 (2025), Annulled marriages, p. 6)"
)
# Pub. 501 (2025), p. 8, Joint Return After Separate Returns, verbatim.
_SEPARATE_RETURN = (
    "\"A separate return includes a return filed by you or your spouse claiming married filing separately, single, or "
    "head of household filing status\" (Pub. 501 (2025), Joint Return After Separate Returns, p. 8)"
)
# i1040x p. 7, You are changing from a separate to a joint return, step 2, verbatim.
_SPOUSE_STEP_2 = (
    "\"To determine the amounts to enter in column B, combine the amounts from your spouse's return as originally filed "
    "(or as previously adjusted) with any other changes you or your spouse is making. If your spouse didn't file an "
    "original return, include your spouse's income, deductions, credits, other taxes, etc., in the amounts you enter "
    "in column B.\" (Instructions for Form 1040-X (Rev. December 2025), You are changing from a separate to a joint "
    "return, p. 7)"
)
_I1040X_URL = "https://www.irs.gov/pub/irs-pdf/i1040x.pdf"
_FACE_URL = "https://www.irs.gov/pub/irs-prior/f1040x--2025.pdf"
_P501_URL = "https://www.irs.gov/pub/irs-pdf/p501.pdf"


class Form1040XColumn(BaseModel):
    """One three-column line of the 1040-X (lines 1-15)."""

    model_config = ConfigDict(extra="forbid")

    line: str
    label: str
    original: int = Field(description="Column A: the original return, or as previously adjusted.")
    net_change: int = Field(description="Column B: the increase or (decrease).")
    correct: int = Field(description="Column C: the corrected return.")
    original_from: str
    correct_from: str


class Form1040XResult(BaseModel):
    """Result of :func:`form_1040x`: the 1040-X (Rev. December 2025) lines 1-23 for one amended year."""

    model_config = ConfigDict(extra="forbid")

    year: int
    revision: str
    lines: dict[str, int | str | bool] = Field(
        description="Every line to fill, keyed by the f1040x pack's own keys: '<n>.original' (A), '<n>.net_change' "
                    "(B), '<n>' (C) for lines 1-15, lines 16-23, 'amended_year', the filing-status box, '6.method', "
                    "line 15's boxes, '23.estimated_tax_year'. Pass to fill_form(form='f1040x') with the name, "
                    "address and identifying_number. Negative amounts print in parentheses.")
    independent: dict[str, int] = Field(description="The money lines: verify_form's `independent` for the f1040x pack.")
    columns: list[Form1040XColumn]
    line_16: dict[str, int] = Field(description="extension_payment + paid_with_original + paid_after_filing.")
    total_payments: int = Field(description="Line 17.")
    original_overpayment: int = Field(description="Line 18.")
    line_19: int = Field(description="Line 17 - line 18, may be negative.")
    amount_owed: int = Field(description="Line 20.")
    overpaid: int = Field(description="Line 21.")
    refund: int = Field(description="Line 22.")
    applied_to_estimated_tax: int = Field(description="Line 23.")
    estimated_tax_year: int | None
    bottom_line: int = Field(description="+line 22 (a further refund), -line 20 (owed), else 0: the manifest's "
                                         "bottom_line.")
    manifest_item: dict[str, Any] = Field(description="A Form 1040-X item for filing_summary / file_and_pay; add "
                                                      "'state' (where you live now) for the mailing address.")
    explanation_points: list[str] = Field(description="The changed lines, for Part II (Explanation of Changes).")
    sign_notes: list[str]
    confirm: list[str] = Field(default_factory=list, description="Facts the filer must confirm before filing.")
    inputs: dict[str, Any]
    work: str
    citation: Citation
    citations: list[Citation]


def _refuse(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text} No number is given here.")


def _whole(value: Any, name: str) -> int:
    """A money input in whole dollars: an int, an integral Decimal / float, or a strictly formed string."""
    if isinstance(value, bool) or value is None:
        raise _refuse(f"{name} must be a number, got {value!r}.")
    if isinstance(value, str):
        text = value.strip()
        if not _AMOUNT_RE.match(text):
            raise _refuse(f"{name} is not a well-formed amount: '{value}' (digits, optional comma thousands groups, "
                          f"e.g. 1,234).")
        number = Decimal(text.replace("$", "").replace(",", ""))
    else:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise _refuse(f"{name} must be a number, got {value!r}.") from None
    if not number.is_finite():
        raise _refuse(f"{name} must be a finite number, got {value!r}.")
    if number != number.to_integral_value():
        raise _refuse(f"{name} = {value!r} has cents: this op takes the returns' lines in whole dollars (its "
                      f"convention), as the lines were entered on the return. Pass each line as filed, in whole "
                      f"dollars.")
    return int(number)


def _fmt(n: int) -> str:
    return f"-${-n:,}" if n < 0 else f"${n:,}"


def _pack(year: int, form_key: str) -> Any:
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / form_key / "pack.yaml"
    if not path.is_file():
        raise _refuse(f"no {form_key} pack ships for {year}, so its lines have no keys.")
    return load_pack(path)


def _line(k: Any, role: str) -> str | None:
    """The bare designator of a form_lines key that year (None: the year's face has no such line)."""
    return form_line_entry(k, role).line


def _f1040(k: Any, role: str) -> str:
    return f"Form 1040 line {form_line(k, role)}"


def _sched3(k: Any, role: str) -> str:
    return f"Schedule 3 line {form_line(k, role)}"


def _named(k: Any, role: str) -> str:
    return _sched3(k, role) if role.startswith("sched3.") else _f1040(k, role)


def _instructions_1040(year: int) -> Citation:
    return Citation(source=f"Instructions for Form 1040 ({year}): Line 37 Amount You Owe; Line 38 Estimated Tax "
                           f"Penalty ('Lines 35a, 36, and 38 must equal line 34')",
                    url=f"https://www.irs.gov/pub/irs-prior/i1040gi--{year}.pdf")


def _parse_return(raw: Any, name: str, year: int, k: Any, f1040_pack: Any, sched3_pack: Any) -> dict[str, Any]:
    """One return: form, filing status and dual status (all required), its Form 1040 lines and Schedule 3 lines."""
    if not isinstance(raw, dict):
        raise _refuse(f"{name} must be an object {{form, filing_status, dual_status, lines, schedule_3?, source?}}, "
                      f"got {type(raw).__name__}.")
    unknown = sorted(set(raw) - _RETURN_KEYS)
    if unknown:
        raise _refuse(f"{name} has unknown keys {unknown}: it takes form, filing_status, dual_status, lines (the Form "
                      f"1040 lines by the {year} f1040 pack's keys), schedule_3 (by the sched_3 pack's keys) and "
                      f"source.")
    form = raw.get("form")
    if not isinstance(form, str) or form.strip().upper().removeprefix("FORM ").strip() not in _FORMS:
        raise _refuse(f"{name}.form is required: '1040', '1040-SR' or '1040-NR' (got {form!r}). Which return was "
                      f"(or should be) filed is never assumed.")
    form = form.strip().upper().removeprefix("FORM ").strip()
    status = raw.get("filing_status")
    if status not in _STATUS_BOX:
        raise _refuse(f"{name}.filing_status is required: one of {', '.join(_STATUS_BOX)} (got {status!r}).")
    dual = raw.get("dual_status")
    if not isinstance(dual, bool):
        raise _refuse(f"{name}.dual_status is required: true or false (got {dual!r}). Residency is never assumed "
                      f"from a visa or a form name.")
    source = raw.get("source")
    if source is not None and not isinstance(source, str):
        raise _refuse(f"{name}.source must be text, got {source!r}.")
    lines_raw = raw.get("lines")
    if not isinstance(lines_raw, dict) or not lines_raw:
        raise _refuse(f"{name}.lines is required: the {year} Form 1040 money lines keyed by the f1040 pack's keys "
                      f"(e.g. '{_line(k, 'f1040.agi')}' for adjusted gross income).")
    by_line = {f.line: f for f in f1040_pack.fields}
    lines: dict[str, int] = {}
    for key, value in lines_raw.items():
        field = by_line.get(key)
        if field is None or field.type != "money":
            if year < 2025 and key == "13b":
                raise _refuse(f"{name}.lines has '13b' (the 2025 Schedule 1-A deductions) on a {year} return: "
                              f"\"Schedule 1-A and these deductions were introduced in 2025\" (Instructions for Form "
                              f"1040-X (Rev. December 2025), Line 4b, p. 8), so 1040-X line 4b stays empty for "
                              f"{year}.")
            what = "not a money line" if field is not None else "not a line"
            raise _refuse(f"{name}.lines key '{key}' is {what} of the {year} Form 1040 (f1040 pack {year}): pass the "
                          f"money lines only, by that year's own keys (e.g. '{_line(k, 'f1040.agi')}' for adjusted "
                          f"gross income, '{_line(k, 'f1040.deduction')}' for the deduction).")
        amount = _whole(value, f"{name}.lines['{key}']")
        if field.reserved and amount != 0:
            raise _refuse(f"{name}.lines['{key}'] = {amount}: that line is \"Reserved for future use\" on the {year} "
                          f"Form 1040 and stays empty.")
        lines[key] = amount
    missing = [role for role in _REQUIRED if _line(k, role) not in lines]
    if missing:
        raise _refuse(f"{name}.lines is missing {', '.join(_f1040(k, r) for r in missing)} (pack keys "
                      f"{[_line(k, r) for r in missing]}): pass each, 0 when the line is blank.")
    for role in _NON_NEGATIVE:
        key = _line(k, role)
        if key is not None and lines.get(key, 0) < 0:
            raise _refuse(f"{name}: {_f1040(k, role)} is {lines[key]}, but that line is never below zero.")
    sched_raw = raw.get("schedule_3") or {}
    if not isinstance(sched_raw, dict):
        raise _refuse(f"{name}.schedule_3 must be an object keyed by the {year} sched_3 pack's keys.")
    s3_by_line = {f.line: f for f in sched3_pack.fields}
    write_in = _write_in_keys(sched3_pack)
    schedule_3: dict[str, int | str] = {}
    for key, value in sched_raw.items():
        if key in write_in:
            if not isinstance(value, str):
                raise _refuse(f"{name}.schedule_3['{key}'] is the write-in text of the other refundable credits, got "
                              f"{value!r}.")
            schedule_3[key] = value.strip()
            continue
        field = s3_by_line.get(key)
        if field is None or field.type != "money":
            raise _refuse(f"{name}.schedule_3 key '{key}' is not a money line of the {year} Schedule 3 (sched_3 pack "
                          f"{year}); keys are that pack's own, e.g. '{_line(k, 'sched3.extension_payment')}' for the "
                          f"amount paid with a request for an extension to file.")
        amount = _whole(value, f"{name}.schedule_3['{key}']")
        if amount < 0:
            raise _refuse(f"{name}.schedule_3['{key}'] is {amount}: Schedule 3's Part II amounts are never negative.")
        if key in _SCHED3_REFUSED and amount:
            raise _refuse(f"{name}.schedule_3 carries the {_SCHED3_REFUSED[key]} (sched_3 key '{key}'), {_fmt(amount)}: "
                          f"this op does not place it on the 1040-X (it is not a credit the 1040-X instructions list "
                          f"for line 15). Figure the 1040-X by hand from the Instructions for Form 1040-X and verify "
                          f"it with verify_form.")
        schedule_3[key] = amount
    return {"form": form, "filing_status": status, "dual_status": dual, "lines": lines, "schedule_3": schedule_3,
            "source": source}


def _write_in_keys(sched3_pack: Any) -> tuple[str, ...]:
    """The year's sched_3 pack keys of the other refundable credits' write-in, in printed order (TX1040X-6)."""
    return tuple(f.line for f in sched3_pack.fields if f.line.startswith(_SCHED3_WRITE_IN) and f.type == "text")


def _write_in(ret: dict[str, Any], keys: tuple[str, ...]) -> str:
    """Line 13z's write-in as printed: its text fields joined in order."""
    return " ".join(text for key in keys if isinstance(text := ret["schedule_3"].get(key), str) and text)


def _amount_of(ret: dict[str, Any], k: Any, role: str) -> int:
    """The amount of one form_lines key on a return; blank (or no such line that year) is 0."""
    key = _line(k, role)
    if key is None:
        return 0
    store = ret["schedule_3"] if role.startswith("sched3.") else ret["lines"]
    value = store.get(key, 0)
    return value if isinstance(value, int) else 0


def _check_return(ret: dict[str, Any], name: str, year: int, k: Any, f1040_pack: Any, sched3_pack: Any,
                  original: bool) -> None:
    """The return's own arithmetic, blanks as zero; REFUSED with every failure listed."""
    from taxfill_core.verify import relations  # noqa: PLC0415

    def a(role: str) -> int:
        return _amount_of(ret, k, role)

    failures: list[str] = []
    actual_ti = a("f1040.agi") - a("f1040.deduction") - a("f1040.qbi_deduction") - a("f1040.sched_1a")
    if a("f1040.taxable_income") != max(0, actual_ti):
        parts = " - ".join(_f1040(k, r) for r in ("f1040.agi", "f1040.deduction", "f1040.qbi_deduction")
                           if _line(k, r) is not None)
        if _line(k, "f1040.sched_1a") is not None:
            parts += f" - {_f1040(k, 'f1040.sched_1a')}"
        failures.append(f"{_f1040(k, 'f1040.taxable_income')} is {_fmt(a('f1040.taxable_income'))}, not "
                        f"max(0, {parts}) = {_fmt(max(0, actual_ti))}")
    after_credits = max(0, a("f1040.tax_before_credits") - a("f1040.nonrefundable_credits"))
    if a("f1040.tax_after_credits") != after_credits:
        failures.append(f"{_f1040(k, 'f1040.tax_after_credits')} is {_fmt(a('f1040.tax_after_credits'))}, not "
                        f"max(0, {_f1040(k, 'f1040.tax_before_credits')} - "
                        f"{_f1040(k, 'f1040.nonrefundable_credits')}) = {_fmt(after_credits)}")
    total_tax = a("f1040.tax_after_credits") + a("f1040.other_taxes")
    if a("f1040.total_tax") != total_tax:
        failures.append(f"{_f1040(k, 'f1040.total_tax')} is {_fmt(a('f1040.total_tax'))}, not "
                        f"{_f1040(k, 'f1040.tax_after_credits')} + {_f1040(k, 'f1040.other_taxes')} = "
                        f"{_fmt(total_tax)}")
    pay_roles = ("f1040.withholding", "f1040.estimated_payments", "f1040.eic", "f1040.actc", "f1040.aotc",
                 "f1040.adoption_credit", "f1040.other_payments")
    payments = sum(a(r) for r in pay_roles)
    if a("f1040.total_payments") != payments:
        named = " + ".join(_f1040(k, r) for r in pay_roles if _line(k, r) is not None)
        failures.append(f"{_f1040(k, 'f1040.total_payments')} is {_fmt(a('f1040.total_payments'))}, not "
                        f"{named} = {_fmt(payments)}")
    s3_total = a("sched3.total_payments")
    if a("f1040.other_payments") and not ret["schedule_3"]:
        raise _refuse(f"{name}: {_f1040(k, 'f1040.other_payments')} is {_fmt(a('f1040.other_payments'))} but no "
                      f"schedule_3 was passed: that amount comes from Schedule 3, whose lines are split across "
                      f"1040-X lines 12, 15 and 16. Pass {name}.schedule_3 keyed by the {year} sched_3 pack's keys.")
    if ret["schedule_3"] and a("f1040.other_payments") != s3_total:
        failures.append(f"{_f1040(k, 'f1040.other_payments')} is {_fmt(a('f1040.other_payments'))}, not "
                        f"{_sched3(k, 'sched3.total_payments')} {_fmt(s3_total)}")
    s3_roles = ("sched3.premium_tax_credit", "sched3.extension_payment", "sched3.excess_ss", "sched3.fuel_tax_credit",
                "sched3.other_payments_total")
    if ret["schedule_3"] and s3_total != sum(a(r) for r in s3_roles):
        failures.append(f"{_sched3(k, 'sched3.total_payments')} is {_fmt(s3_total)}, not "
                        f"{' + '.join(_sched3(k, r) for r in s3_roles)} = {_fmt(sum(a(r) for r in s3_roles))}")
    if original:
        overpaid = max(0, a("f1040.total_payments") - a("f1040.total_tax"))
        owed = max(0, a("f1040.total_tax") - a("f1040.total_payments") + a("f1040.es_penalty"))
        if a("f1040.overpaid") != overpaid:
            failures.append(f"{_f1040(k, 'f1040.overpaid')} is {_fmt(a('f1040.overpaid'))}, not "
                            f"max(0, {_f1040(k, 'f1040.total_payments')} - {_f1040(k, 'f1040.total_tax')}) = "
                            f"{_fmt(overpaid)}")
        if a("f1040.amount_owed") != owed:
            failures.append(f"{_f1040(k, 'f1040.amount_owed')} is {_fmt(a('f1040.amount_owed'))}, not "
                            f"max(0, {_f1040(k, 'f1040.total_tax')} - {_f1040(k, 'f1040.total_payments')} + "
                            f"{_f1040(k, 'f1040.es_penalty')}) = {_fmt(owed)}")
        kept = a("f1040.refund") + a("f1040.applied_to_estimated_tax")
        if kept != max(0, a("f1040.overpaid") - a("f1040.es_penalty")):
            failures.append(f"{_f1040(k, 'f1040.refund')} + {_f1040(k, 'f1040.applied_to_estimated_tax')} is "
                            f"{_fmt(kept)}, not max(0, {_f1040(k, 'f1040.overpaid')} - "
                            f"{_f1040(k, 'f1040.es_penalty')}) = "
                            f"{_fmt(max(0, a('f1040.overpaid') - a('f1040.es_penalty')))} (the instructions' Line 38: "
                            f"\"Lines 35a, 36, and 38 must equal line 34\")")
    # The packs' other relations, where every line they name was passed (a blank there may be the filer's choice).
    for pack, values in ((f1040_pack, ret["lines"]),
                         (sched3_pack, {key: v for key, v in ret["schedule_3"].items() if isinstance(v, int)})):
        if pack is sched3_pack and not values:
            continue
        for check in relations(pack, values):
            if check.status == "FAIL" and not check.blank_as_zero:
                failures.append(f"the {pack.form} relation '{check.relation}' fails ({check.detail})")
    if failures:
        raise _refuse(f"the {name} return's own arithmetic does not hold: " + "; ".join(dict.fromkeys(failures))
                      + f". Pass the {name} return's lines exactly as on the return (whole dollars), or correct them.")


def _parse_payments(raw: Any) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise _refuse(f"payments must be an object {{{', '.join(sorted(_PAYMENT_KEYS))}}}, got {type(raw).__name__}.")
    unknown = sorted(set(raw) - _PAYMENT_KEYS)
    if unknown:
        raise _refuse(f"payments has unknown keys {unknown}; it takes {', '.join(sorted(_PAYMENT_KEYS))}.")
    out: dict[str, Any] = {}
    for key in ("paid_with_extension", "paid_with_original", "paid_after_filing", "refund_received"):
        value = raw.get(key)
        if value is None:
            out[key] = None
            continue
        amount = _whole(value, f"payments.{key}")
        if amount < 0:
            raise _refuse(f"payments.{key} is {amount}: a payment or a refund is never negative.")
        out[key] = amount
    difference = raw.get("refund_difference")
    if difference is not None and difference not in _REFUND_DIFFERENCES:
        raise _refuse(f"payments.refund_difference must be one of {', '.join(_REFUND_DIFFERENCES)}, got "
                      f"{difference!r}.")
    out["refund_difference"] = difference
    return out


def _parse_adjusted(raw: Any, year: int) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _refuse("previously_adjusted must be an object keyed by 1040-X line ('1', '2', '4a', ..., '15', '18').")
    unknown = sorted(set(raw) - _ADJUSTED_KEYS)
    if unknown:
        raise _refuse(f"previously_adjusted has unknown keys {unknown}: it takes the column A amounts of 1040-X lines "
                      f"{', '.join(_ADJUSTED_LINES)} (and optionally 5), the line 18 overpayment as adjusted ('18'), "
                      f"and source.")
    needed = [line for line in (*_ADJUSTED_LINES, "18") if line not in raw and not (line == "4b" and year < 2025)]
    if needed:
        raise _refuse(f"previously_adjusted is missing {needed}: column A must show every amount as previously "
                      f"adjusted (\"column A needs to reflect the amount to which your originally filed return was "
                      f"adjusted\", Instructions for Form 1040-X, Column A, p. 7), and line 18 the overpayment as "
                      f"adjusted. Copy them from the notice, the audit report or the earlier 1040-X as processed.")
    out: dict[str, Any] = {}
    for key in (*_ADJUSTED_LINES, "5", "18"):
        if key not in raw:
            continue
        amount = _whole(raw[key], f"previously_adjusted['{key}']")
        if amount < 0 and key not in ("1", "5"):
            raise _refuse(f"previously_adjusted['{key}'] is {amount}: only lines 1 and 5 of column A may be below "
                          f"zero.")
        out[key] = amount
    if year < 2025 and out.get("4b"):
        raise _refuse(f"previously_adjusted['4b'] = {out['4b']} on a {year} return: \"Schedule 1-A and these "
                      f"deductions were introduced in 2025\" (Instructions for Form 1040-X, Line 4b, p. 8).")
    source = raw.get("source")
    if source is not None and not isinstance(source, str):
        raise _refuse(f"previously_adjusted.source must be text, got {source!r}.")
    out["source"] = source
    return out


def _status_text(status: str) -> str:
    return status.replace("_", " ")


def _status_change(original: str, corrected: str, spouse_filed_original: Any, year: int) -> list[str]:
    """The filing-status change rules (i1040x pp. 6-7, Pub. 501 pp. 6 and 8; TX1040X-1): confirm notes, or REFUSED."""
    if spouse_filed_original is not None and not isinstance(spouse_filed_original, bool):
        raise _refuse(f"spouse_filed_original must be true or false, got {spouse_filed_original!r}.")
    change = f"{_status_text(original)} to {_status_text(corrected)}"
    if original == _JOINT and corrected != _JOINT:
        raise _refuse(
            f"{change} is a change from a joint return to a separate return: \"In general, you can't change your "
            f"filing status from a joint return to separate returns after the due date of the original return.\" "
            f"(Instructions for Form 1040-X (Rev. December 2025), Amended Return Filing Status, p. 6; the face: "
            f"\"Caution: In general, you can't change your filing status from married filing jointly to married "
            f"filing separately after the return due date.\") This op works none of the cases where a joint return "
            f"does give way (it has no input for them): a change made by the original's due date; a personal "
            f"representative's change for a decedent, {_PERSONAL_REPRESENTATIVE}; and an annulment, "
            f"{_ANNULMENT}. Figure such a 1040-X from the Instructions for Form 1040-X and Pub. 501 and verify it "
            f"with verify_form.")
    separate_to_joint = original != _JOINT and corrected == _JOINT
    if spouse_filed_original is not None and not separate_to_joint:
        raise _refuse(f"spouse_filed_original is set, but {change} is not a change from a separate return to a joint "
                      f"return: pass it only for that change.")
    if not separate_to_joint:
        return []
    what = (f"{change} is a change from a separate return to a joint return ({_SEPARATE_RETURN})"
            if original != "qualifying_surviving_spouse" else
            f"{change} is a change to a joint return from qualifying surviving spouse, a status Pub. 501's separate "
            f"return ({_SEPARATE_RETURN}) does not list; this op gates it as it gates a change from a separate return "
            f"(its own limit, not an IRS rule)")
    if spouse_filed_original is None:
        raise _refuse(f"{what}. Column B then depends on the spouse's own {year} return: {_SPOUSE_STEP_2}. Pass "
                      f"spouse_filed_original: whether the spouse filed an original {year} return (it is never "
                      f"assumed).")
    if spouse_filed_original:
        raise _refuse(
            f"{what}, and the spouse filed an original {year} return: {_SPOUSE_STEP_2}. That return's amounts, and the "
            f"tax the spouse paid with it and its overpayment (refunded or applied), are not inputs of this op (its "
            f"limit; on a joint 1040-X this op reads \"The amount you paid with your original return\" (Line 16, p. "
            f"9) and \"the overpayment from your original return\" (Line 18, p. 10) as both spouses'). Figured without "
            f"them, the spouse's withholding would enter line 17 through column C while line 18 holds only the filer's "
            f"overpayment, so a refund the spouse already received would be paid again. Figure the 1040-X from the "
            f"Instructions for Form 1040-X (p. 7, You are changing from a separate to a joint return, steps 1-4) and "
            f"verify it with verify_form.")
    return [
        f"{what}, and the spouse did not file an original {year} return: the corrected joint return (column C) "
        f"carries the spouse's income, deductions, credits, other taxes and payments, so column B includes them "
        f"(\"If your spouse didn't file an original return, include your spouse's income, deductions, credits, other "
        f"taxes, etc., in the amounts you enter in column B\", p. 7); column A and lines 16 and 18 are the filer's "
        f"own original return's. Confirm the spouse filed no {year} return.",
        "\"If you are changing from a separate to a joint return and your spouse didn't file an original return, "
        "enter your name and SSN first\" (Name, Current Address, and Social Security Number (SSN), p. 6); \"in Part "
        "II of Form 1040-X, you should enter 'Changing the filing status' as a reason for amending your Form 1040 or "
        "1040-SR\" (p. 6); \"Both of you must sign and date Form 1040-X.\" (p. 7, step 4)",
        "\"If you file a joint return, both you and your spouse (or former spouse) are generally responsible for the "
        "tax and interest or penalties due on the return.\" (Changing from a separate to a joint return, p. 6)",
    ]


def _extension_mismatch(k: Any, original: int, corrected: int) -> str:
    """The refusal for an extension payment that differs between the two returns (TX1040X-6): the case and what to do."""
    line = _sched3(k, "sched3.extension_payment")
    if corrected > original:
        case = (f"the corrected return adds {_fmt(corrected - original)} of extension payment that the original "
                f"return did not claim (a Form 4868 or Form 2350 payment left off the original, or, on a change to a "
                f"joint return, a payment with the spouse's extension request)")
    else:
        case = (f"the corrected return claims {_fmt(original - corrected)} less extension payment than the original "
                f"(a payment is made once, before the original is filed: the corrected return shows the amount "
                f"actually paid, and an original that overstated it is corrected as the IRS adjusted it)")
    return (f"{line} (amount paid with request for extension to file) is {_fmt(original)} on the original and "
            f"{_fmt(corrected)} on the corrected return: {case}. Line 16 counts \"Any amount paid with your request "
            f"for an extension on Form 4868 ... or Form 2350\" (Instructions for Form 1040-X, Line 16, p. 9), and "
            f"whether the IRS already credited that payment when it processed the original return is not an input of "
            f"this op, so it gives no number rather than count the payment twice or not at all. What to do: look the "
            f"payment up on the IRS account transcript or notice. If the IRS credited it (a notice, or a refund or "
            f"balance due that differed from the return), pass previously_adjusted from the notice (column A and line "
            f"18 as adjusted) with payments.refund_difference 'irs_adjustment' when the refund changed. If it was "
            f"never credited, figure lines 16-23 by hand from the Instructions for Form 1040-X and verify the 1040-X "
            f"with verify_form.")


def _line_5_mismatch(given: int, a5: int, actual: int, actual_rule: bool) -> str:
    """The refusal for a previously_adjusted['5'] that is not column A's own line 3 - 4a - 4b (TX1040X-4)."""
    rule = ("the actual taxable income, since it is below zero and line 1, 2 or 4b changes" if actual_rule else
            f"max(0, {_fmt(actual)}): \"Taxable income. Subtract the total of lines 4a and 4b from line 3\" (the face, "
            f"line 5)")
    return (f"previously_adjusted['5'] is {_fmt(given)}, but column A line 5 follows from column A's own lines: line 3 "
            f"- line 4a - line 4b = {_fmt(actual)}, so line 5 is {_fmt(a5)} ({rule}; \"If the taxable income on the "
            f"return you are amending is $0 and you have made changes on [this form's] line 1, 2, or 4b, enter on line "
            f"5, column A, the actual taxable income instead of $0\", Instructions for Form 1040-X, Line 5, p. 8). "
            f"Check previously_adjusted's lines 1, 2, 4a and 4b against the notice or the earlier 1040-X as processed, "
            f"or leave '5' out (it is figured from them).")


def form_1040x(
    year: int,
    original: dict[str, Any],
    corrected: dict[str, Any],
    payments: dict[str, Any] | None = None,
    apply_to_estimated_tax: Any = 0,
    estimated_tax_year: int | None = None,
    tax_method: str | None = None,
    previously_adjusted: dict[str, Any] | None = None,
    previously_amended: bool = False,
    nol_carryback: bool = False,
    general_business_credit_carryback: bool = False,
    knowledge_dir: str | Path | None = None,
    spouse_filed_original: bool | None = None,
) -> Form1040XResult:
    """Form 1040-X (Rev. December 2025), lines 1-23. See the module docstring for the rules and their sources.

    Args:
        original / corrected: {form: '1040' | '1040-SR' | '1040-NR', filing_status, dual_status (all required),
            lines: the year's Form 1040 money lines by f1040 pack key (agi, deduction, taxable income, tax, total tax
            and total payments required; blank lines may be left out), schedule_3?: Part II by sched_3 pack key (and
            line 13z's write-in text: '13z.type', and in 2024 '13z.type_continued'), source?}. The original as filed;
            the corrected as it will be attached.
        payments: {paid_with_extension? (must equal Schedule 3's extension payment), paid_with_original (tax paid
            with the original, no penalty/interest/fees; required when the original showed tax due),
            paid_after_filing? (more tax paid since), refund_received (required when the original claimed a refund),
            refund_difference? ('treasury_offset' | 'not_yet_issued' | 'irs_adjustment')}.
        apply_to_estimated_tax / estimated_tax_year: line 23 and its year (after ``year``).
        tax_method: line 6's method code. previously_adjusted: column A lines 1-15 and line 18 as previously
            adjusted (required with ``previously_amended`` or an 'irs_adjustment').
        nol_carryback / general_business_credit_carryback: the face's line 1 / line 7 boxes (REFUSED when true).
        spouse_filed_original: required for a change from a separate return (married filing separately, head of
            household or single, Pub. 501 p. 8) or from qualifying surviving spouse (this op's own limit) to married
            filing jointly, and only then: false (the spouse did not file an original return) is figured; true is
            REFUSED (the spouse's original return is not an input). A change from married filing jointly to any
            other status is REFUSED (i1040x p. 6).
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int tax year, got {year!r}")
    if year == 2026:
        raise _refuse("a TY2026 amendment uses the Rev. December 2026 Form 1040-X, posted only as a draft with a "
                      "different layout; this op figures the Rev. December 2025 face for TY2023-2025.")
    if year not in YEARS:
        raise _refuse(f"Form 1040-X is figured for TY2023-2025 only (the f1040x packs on the Rev. December 2025 "
                      f"face); {year} is outside.")
    for flag, name, box in ((previously_amended, "previously_amended", None),
                            (nol_carryback, "nol_carryback", "1"), (general_business_credit_carryback,
                                                                    "general_business_credit_carryback", "7")):
        if not isinstance(flag, bool):
            raise _refuse(f"{name} must be true or false, got {flag!r}.")
        if flag and box:
            raise _refuse(f"{name}: a carryback claim (the box on 1040-X line {box}) is filed with \"Carryback "
                          f"Claim\" written at the top of page 1 and its computations attached (Instructions for Form "
                          f"1040-X (Rev. December 2025), Loss or credit carryback, p. 4; Carryback claim, p. 5), or "
                          f"on Form 1045; this op does not work a carryback.")
    try:
        k = load_knowledge("federal", year, base_dir=knowledge_dir)
        for role in _ROLES:
            form_line_entry(k, role)  # every key the op reads is recorded for the year (P-015)
    except FileNotFoundError:
        raise _refuse(f"there is no federal knowledge pack for {year}.") from None
    except FormLineError as exc:
        raise _refuse(str(exc)) from None
    f1040_pack = _pack(year, "f1040")
    sched3_pack = _pack(year, "sched_3")
    face_keys = {f.line for f in _pack(year, FORM_KEY).fields}

    orig = _parse_return(original, "original", year, k, f1040_pack, sched3_pack)
    corr = _parse_return(corrected, "corrected", year, k, f1040_pack, sched3_pack)
    if _NR in (orig["form"], corr["form"]):
        switch = orig["form"] != corr["form"]
        what = (f"the original return is Form {orig['form']} and the correct return Form {corr['form']}" if switch
                else "the return amended is a Form 1040-NR")
        raise _refuse(f"{what}. On a paper 1040-X the instructions give no amounts on page 1: {_PAPER_PROCEDURE}. "
                      f"(\"If you are electronically filing Form 1040-X to amend Form 1040-NR, you must complete the "
                      f"Form 1040-X in its entirety\", which this op does not do.) Fill only the name, address and "
                      f"identifying number on the 1040-X, write the explanation in Part II, and verify the new "
                      f"return with verify_form. For TY2025, calc op amend_1040nr prepares this paper procedure "
                      f"(the corrected return marked \"Amended\", the review-only comparison and the payment "
                      f"reconciliation).")
    if orig["dual_status"] or corr["dual_status"]:
        raise _refuse(f"a dual-status return (part of the year a resident, part a nonresident) is not one Form 1040's "
                      f"lines, which this op takes (its limit, not an IRS rule). Where the amended or the correct "
                      f"return is a Form 1040-NR, the paper procedure applies: {_PAPER_PROCEDURE}.")
    status_notes = _status_change(orig["filing_status"], corr["filing_status"], spouse_filed_original, year)
    _check_return(orig, "original", year, k, f1040_pack, sched3_pack, original=True)
    _check_return(corr, "corrected", year, k, f1040_pack, sched3_pack, original=False)

    pay = _parse_payments(payments)
    adjusted = _parse_adjusted(previously_adjusted, year)

    def o(role: str) -> int:
        return _amount_of(orig, k, role)

    def c(role: str) -> int:
        return _amount_of(corr, k, role)

    confirm: list[str] = list(status_notes)
    # Line 16: the extension payment, the tax paid with the original, the tax paid since.
    extension = c("sched3.extension_payment")
    if o("sched3.extension_payment") != extension and adjusted is None:
        raise _refuse(_extension_mismatch(k, o("sched3.extension_payment"), extension))
    if pay["paid_with_extension"] is not None and pay["paid_with_extension"] != extension:
        raise _refuse(f"payments.paid_with_extension {_fmt(pay['paid_with_extension'])} is not the corrected "
                      f"return's {_sched3(k, 'sched3.extension_payment')} {_fmt(extension)}: the 1040-X counts the "
                      f"extension payment once, as that line shows it. Make them agree.")
    tax_due = max(0, o("f1040.amount_owed") - o("f1040.es_penalty"))
    paid_with_original = pay["paid_with_original"]
    if tax_due and paid_with_original is None:
        raise _refuse(f"the original return showed {_fmt(o('f1040.amount_owed'))} owed ({_f1040(k, 'f1040.amount_owed')}"
                      f", of which {_fmt(tax_due)} tax): pass payments.paid_with_original, the tax paid with the "
                      f"original return (\"The amount you paid with your original return, regardless of method ... "
                      f"don't include payments of interest or penalties, or the convenience fee\", Instructions for "
                      f"Form 1040-X, Line 16, p. 9); 0 when nothing was paid.")
    paid_with_original = paid_with_original or 0
    if paid_with_original > tax_due:
        raise _refuse(f"payments.paid_with_original {_fmt(paid_with_original)} is more than the tax the original "
                      f"return showed due ({_f1040(k, 'f1040.amount_owed')} less the {_f1040(k, 'f1040.es_penalty')} "
                      f"penalty = {_fmt(tax_due)}): line 16 takes the tax paid with the original, not the penalty, "
                      f"interest or fees (\"enter $1,400 on line 16 (the check sent with the original return minus "
                      f"the $100 penalty)\", p. 9). Pass any later tax payment as paid_after_filing.")
    paid_after = pay["paid_after_filing"] or 0
    line16 = extension + paid_with_original + paid_after
    if tax_due > paid_with_original:
        confirm.append(f"The original return's balance of {_fmt(tax_due)} tax was paid only {_fmt(paid_with_original)} "
                       f"with the return: line 16 counts any tax paid since only through payments.paid_after_filing "
                       f"(\"Also include any additional payments you made after it was filed\", p. 9).")

    # Line 18: the original overpayment, or as adjusted; the refund actually received must square with it.
    refund_claimed = o("f1040.refund")
    received = pay["refund_received"]
    difference = pay["refund_difference"]
    if refund_claimed and received is None:
        raise _refuse(f"the original return claimed a refund of {_fmt(refund_claimed)} ({_f1040(k, 'f1040.refund')}): "
                      f"pass payments.refund_received, the refund actually received without interest (0 if none has "
                      f"come), so a refund that differed is not missed.")
    if difference == "irs_adjustment" and adjusted is None:
        raise _refuse("payments.refund_difference 'irs_adjustment' needs previously_adjusted: column A then shows the "
                      "return as the IRS adjusted it (\"column A needs to reflect the amount to which your originally "
                      "filed return was adjusted\", Instructions for Form 1040-X, Column A, p. 7) and line 18 includes "
                      "\"an additional overpayment of tax\" from the change (Line 18, p. 10). Copy them from the "
                      "notice.")
    if previously_amended and adjusted is None:
        raise _refuse("previously_amended: \"You previously amended that return ... column A needs to reflect the "
                      "amount to which your originally filed return was adjusted\" (Instructions for Form 1040-X, "
                      "Column A, p. 7). Pass previously_adjusted: column A lines 1-15 as the earlier amendment left "
                      "them and line 18 as adjusted, from the earlier 1040-X as the IRS processed it.")
    received_value = received or 0
    if received is not None and received_value != refund_claimed and difference is None:
        if received_value > refund_claimed:
            raise _refuse(f"payments.refund_received {_fmt(received_value)} is more than the refund the original "
                          f"claimed ({_f1040(k, 'f1040.refund')} {_fmt(refund_claimed)}). Interest is not counted "
                          f"(\"Don't include interest you received on any refund\", Line 18, p. 10): pass the refund "
                          f"without interest. If the IRS changed the return, pass refund_difference 'irs_adjustment' "
                          f"with previously_adjusted.")
        raise _refuse(f"payments.refund_received {_fmt(received_value)} is not the refund the original claimed "
                      f"({_f1040(k, 'f1040.refund')} {_fmt(refund_claimed)}). Say why with payments."
                      f"refund_difference: 'treasury_offset' (part or all went to a past-due debt), 'not_yet_issued' "
                      f"(it has not come yet), or 'irs_adjustment' (the IRS changed the return: pass "
                      f"previously_adjusted from the notice).")
    if difference in ("treasury_offset", "not_yet_issued") and received_value > refund_claimed:
        raise _refuse(f"payments.refund_difference '{difference}' explains a refund smaller than claimed, but "
                      f"refund_received {_fmt(received_value)} is more than {_fmt(refund_claimed)}.")
    if difference is not None and received is not None and received_value == refund_claimed and difference != \
            "irs_adjustment":
        raise _refuse(f"payments.refund_difference '{difference}' is set, but refund_received equals the refund "
                      f"claimed ({_fmt(refund_claimed)}): drop refund_difference.")
    line18 = adjusted["18"] if adjusted is not None else o("f1040.overpaid")
    if difference == "not_yet_issued":
        confirm.append("Line 18 counts the original overpayment although the refund has not come: \"Any additional "
                       "refund you are entitled to on Form 1040-X will be sent separately from any refund you haven't "
                       "yet received from your original return.\" (Line 18, p. 10)")
    if difference == "treasury_offset":
        confirm.append(f"Line 18 is the original overpayment ({_f1040(k, 'f1040.overpaid')}), not the part of the "
                       f"refund left after the offset (this op's reading of \"Enter the overpayment from your "
                       f"original return\", Line 18, p. 10).")
    if o("f1040.applied_to_estimated_tax"):
        confirm.append(f"The original return applied {_fmt(o('f1040.applied_to_estimated_tax'))} to next year's "
                       f"estimated tax ({_f1040(k, 'f1040.applied_to_estimated_tax')}); it is part of line 18 and "
                       f"stays applied: \"If you elected to apply any part of an overpayment on your original return "
                       f"to your next year's estimated tax, you can't reverse that election on your amended return.\" "
                       f"(Line 20, p. 10)")

    # Columns A / B / C.
    a_vals: dict[str, int] = {}
    c_vals: dict[str, int] = {}
    sources_a: dict[str, str] = {}
    sources_c: dict[str, str] = {}
    for line, roles in CROSSWALK:
        present = [r for r in roles if _line(k, r) is not None]
        c_vals[line] = sum(c(r) for r in present)
        sources_c[line] = " + ".join(_named(k, r) for r in present) or "none (no such line this year)"
        if adjusted is not None:
            a_vals[line] = adjusted.get(line, 0)
            sources_a[line] = "previously_adjusted"
        else:
            a_vals[line] = sum(o(r) for r in present)
            sources_a[line] = sources_c[line] + " (original)"
    for vals in (a_vals, c_vals):
        vals["3"] = vals["1"] - vals["2"]
        vals["8"] = max(0, vals["6"] - vals["7"])
        vals["11"] = vals["8"] + vals["10"]
    c_actual = c_vals["3"] - c_vals["4a"] - c_vals["4b"]
    a_actual = a_vals["3"] - a_vals["4a"] - a_vals["4b"]
    changed_125 = any(c_vals[n] != a_vals[n] for n in ("1", "2", "4b"))
    # Line 5 (p. 8): the actual (negative) taxable income when the return amended shows $0 and 1, 2 or 4b change.
    actual_rule = a_actual < 0 and changed_125
    a5 = a_actual if actual_rule else max(0, a_actual)
    if adjusted is not None and "5" in adjusted and adjusted["5"] != a5:
        raise _refuse(_line_5_mismatch(adjusted["5"], a5, a_actual, actual_rule))
    a_vals["5"] = a5
    c_vals["5"] = max(0, c_actual)
    b5 = (c_actual if actual_rule else c_vals["5"]) - a5
    for line, role in (("8", "f1040.tax_after_credits"), ("11", "f1040.total_tax")):
        sources_c[line] = _f1040(k, role)
        sources_a[line] = "previously_adjusted" if adjusted is not None else f"{_f1040(k, role)} (original)"
    sources_c["3"] = "line 1 - line 2"
    sources_a["3"] = sources_c["3"]
    sources_c["5"] = _f1040(k, "f1040.taxable_income")
    sources_a["5"] = ("previously_adjusted" if adjusted is not None and "5" in adjusted
                      else "the actual taxable income (line 3 - line 4a - line 4b), Line 5, p. 8" if actual_rule
                      else f"{_f1040(k, 'f1040.taxable_income')} (original)")
    columns: list[Form1040XColumn] = []
    lines: dict[str, int | str | bool] = {"amended_year": str(year),
                                          f"filing_status.{_STATUS_BOX[corr['filing_status']]}": True}
    explanation: list[str] = []
    for line in _COLUMN_LINES:
        a_amt, c_amt = a_vals[line], c_vals[line]
        b_amt = b5 if line == "5" else c_amt - a_amt
        columns.append(Form1040XColumn(line=line, label=_LABELS[line], original=a_amt, net_change=b_amt,
                                       correct=c_amt, original_from=sources_a[line], correct_from=sources_c[line]))
        if not (a_amt or b_amt or c_amt):
            continue
        lines[f"{line}.original"] = a_amt
        if b_amt:
            lines[f"{line}.net_change"] = b_amt
            explanation.append(f"1040-X line {line} ({_LABELS[line]}): {_fmt(a_amt)} -> {_fmt(c_amt)} "
                               f"({'+' if b_amt > 0 else '-'}{_fmt(abs(b_amt))})")
        lines[line] = c_amt

    # Lines 17-23.
    line17 = c_vals["12"] + c_vals["13"] + c_vals["14"] + c_vals["15"] + line16
    line19 = line17 - line18
    line20 = max(0, c_vals["11"] - line19)
    line21 = max(0, line19 - c_vals["11"])
    applied = _whole(apply_to_estimated_tax if apply_to_estimated_tax is not None else 0, "apply_to_estimated_tax")
    if applied < 0:
        raise _refuse(f"apply_to_estimated_tax is {applied}: line 23 is never negative.")
    if applied > line21:
        raise _refuse(f"apply_to_estimated_tax {_fmt(applied)} is more than the overpayment on 1040-X line 21 "
                      f"({_fmt(line21)}): line 23 is \"the amount, if any, from line 21 you want applied to your "
                      f"estimated tax for next year\" (Line 23, p. 10).")
    if estimated_tax_year is not None and (isinstance(estimated_tax_year, bool)
                                           or not isinstance(estimated_tax_year, int)):
        raise _refuse(f"estimated_tax_year must be an int year, got {estimated_tax_year!r}.")
    if applied and estimated_tax_year is None:
        raise _refuse("apply_to_estimated_tax needs estimated_tax_year: \"Also enter that tax year in the space "
                      "provided.\" (Line 23, p. 10)")
    if applied and estimated_tax_year <= year:
        raise _refuse(f"estimated_tax_year {estimated_tax_year} is not after the amended year {year}: line 23 "
                      f"applies the overpayment to \"your estimated tax for next year\" (Line 23, p. 10).")
    if not applied and estimated_tax_year is not None:
        raise _refuse("estimated_tax_year is set but apply_to_estimated_tax is 0: pass both or neither.")
    line22 = line21 - applied
    if tax_method is not None and tax_method not in _METHODS:
        raise _refuse(f"tax_method must be one of {', '.join(_METHODS)} (the codes Instructions for Form 1040-X, "
                      f"Line 6, p. 8 lists), got {tax_method!r}.")
    if tax_method is not None:
        lines["6.method"] = tax_method
    elif c_vals["6"] != a_vals["6"]:
        confirm.append(f"1040-X line 6 changes: enter the method(s) used to figure the tax on its dotted line "
                       f"({', '.join(_METHODS)}; Line 6, p. 8). Pass tax_method.")

    # Line 15's boxes and other (specify).
    def either(role: str) -> bool:
        return bool(_line(k, role) is not None and (o(role) or c(role)))

    for box, role in (("15.schedule_8812", "f1040.actc"), ("15.form_8863", "f1040.aotc"),
                      ("15.form_8962", "sched3.premium_tax_credit"), ("15.form_4136", "sched3.fuel_tax_credit")):
        if either(role):
            lines[box] = True
    s3_13a = max(orig["schedule_3"].get("13a", 0), corr["schedule_3"].get("13a", 0))
    if s3_13a:
        lines["15.form_2439"] = True
    specify: list[str] = []
    if either("f1040.adoption_credit"):
        specify.append("Form 8839")
    if either("sched3.section_1341_credit"):
        specify.append("Section 1341 credit")
    if orig["schedule_3"].get("13z") or corr["schedule_3"].get("13z"):
        write_in = _write_in_keys(sched3_pack)
        specify.append(_write_in(corr, write_in) or _write_in(orig, write_in) or "other refundable credits")
    if specify:
        lines["15.other"] = True
        lines["15.other_specify"] = "; ".join(specify)

    for key, amount in (("16", line16), ("17", line17), ("18", line18), ("19", line19), ("20", line20),
                        ("21", line21), ("22", line22), ("23", applied)):
        if amount or key in ("17", "18", "19"):
            lines[key] = amount
    if applied:
        lines["23.estimated_tax_year"] = str(estimated_tax_year)
    unknown = sorted(key for key in lines if key not in face_keys)
    if unknown:  # a pack-authoring guard: every key the op writes is the f1040x pack's
        raise _refuse(f"the f1040x pack for {year} has no keys {unknown}.")
    independent = {key: value for key, value in lines.items()
                   if isinstance(value, int) and not isinstance(value, bool)}
    bottom_line = line22 if line22 > 0 else -line20 if line20 > 0 else 0

    # Notes for the filer.
    sign_notes = ["\"Note. Show any negative numbers (losses or decreases) in column A, B, or C in parentheses.\" "
                  "(Columns A Through C, p. 7): fill_form writes them so on lines 1-15 and line 19."]
    if line19 < 0:
        sign_notes.append(f"1040-X line 19 is {_fmt(line19)}, printed ({-line19:,}): \"If line 18 is larger than "
                          f"line 17, line 19 will be negative. You will owe additional tax.\" (Line 19, p. 10)")
    if actual_rule:
        sign_notes.append(f"1040-X line 5 column A is the actual taxable income {_fmt(a5)}, not $0: \"If the taxable "
                          f"income on the return you are amending is $0 and you have made changes on [this form's] "
                          f"line 1, 2, or 4b, enter on line 5, column A, the actual taxable income instead of $0.\" "
                          f"(Line 5, p. 8)")
    if line20:
        confirm.append("\"The IRS will charge you interest on taxes not paid by their due date, even if you had an "
                       "extension of time to file.\" (Interest and Penalties, p. 3)")
    if line22:
        confirm.append("\"The refund amount on line 22 will be sent separately from any refund you claimed on your "
                       "original return (see Line 18, earlier). We will figure any interest and include it in your "
                       "refund.\" (Line 22, p. 10)")
    if applied:
        confirm.append(f"{_fmt(applied)} goes to {estimated_tax_year} estimated tax: \"No interest will be paid on "
                       f"this amount.\" and \"You can't change your election to apply part or all of the overpayment "
                       f"on line 21 to next year's estimated tax.\" (Line 23, p. 10)")
    confirm.append("Attach the corrected return: \"You must: Attach a completed Form 1040, 1040-SR, or 1040-NR, with "
                   "your changes, for the return year entered below\" (the face). Part I (dependents) is completed "
                   "only \"to change any information relating to your dependents\"; this op does not fill it. Part II "
                   "explains each change (explanation_points).")
    if not explanation:
        confirm.append("No amount on lines 1-15 changes: \"You are only changing information\" (p. 6) or a payment "
                       "change only; say what changed in Part II.")

    manifest_item: dict[str, Any] = {"form": "1040-X", "tax_year": year, "bottom_line": bottom_line, "amended": True,
                                     "attached_forms": [corr["form"]]}
    if applied:
        manifest_item["applied_to_estimated_tax"] = applied
    inputs = {
        "year": year,
        "original": {key: orig[key] for key in ("form", "filing_status", "dual_status", "lines", "schedule_3", "source")},
        "corrected": {key: corr[key] for key in ("form", "filing_status", "dual_status", "lines", "schedule_3",
                                                 "source")},
        "payments": pay,
        "apply_to_estimated_tax": applied,
        "estimated_tax_year": estimated_tax_year,
        "tax_method": tax_method,
        "previously_adjusted": adjusted,
        "previously_amended": previously_amended,
        "nol_carryback": nol_carryback,
        "general_business_credit_carryback": general_business_credit_carryback,
        "spouse_filed_original": spouse_filed_original,
    }
    work = (
        f"Columns: C from the corrected {year} Form {corr['form']}, A from "
        f"{'previously_adjusted' if adjusted is not None else 'the original as filed'}, B = C - A"
        f"{' (line 5: the change in actual taxable income)' if actual_rule else ''}. "
        f"Line 16 = {_fmt(extension)} extension payment + {_fmt(paid_with_original)} tax paid with the original + "
        f"{_fmt(paid_after)} tax paid after = {_fmt(line16)}. Line 17 = 12C {_fmt(c_vals['12'])} + 13C "
        f"{_fmt(c_vals['13'])} + 14C {_fmt(c_vals['14'])} + 15C {_fmt(c_vals['15'])} + 16 {_fmt(line16)} = "
        f"{_fmt(line17)}. Line 18 = {_fmt(line18)} "
        f"({'as previously adjusted' if adjusted is not None else _f1040(k, 'f1040.overpaid') + ' of the original'}"
        f"). Line 19 = {_fmt(line17)} - {_fmt(line18)} = {_fmt(line19)}. 11C = {_fmt(c_vals['11'])}: line 20 = "
        f"{_fmt(line20)}, line 21 = {_fmt(line21)}, line 23 = {_fmt(applied)}, line 22 = {_fmt(line22)}."
    )
    face = Citation(source=f"Form 1040-X ({REVISION}), Amended U.S. Individual Income Tax Return, lines 1-23",
                    url=_FACE_URL)
    instructions = Citation(source=f"Instructions for Form 1040-X ({REVISION}): Resident and nonresident aliens (p. "
                                   f"2); Interest and Penalties (p. 3); Amended Return Filing Status (p. 6); Columns A "
                                   f"Through C (p. 7); Lines 1-15 (pp. 7-9); Line 16 (p. 9); Lines 18-23 (p. 10)",
                            url=_I1040X_URL)
    return Form1040XResult(
        year=year,
        revision=REVISION,
        lines=lines,
        independent=independent,
        columns=columns,
        line_16={"extension_payment": extension, "paid_with_original": paid_with_original,
                 "paid_after_filing": paid_after},
        total_payments=line17,
        original_overpayment=line18,
        line_19=line19,
        amount_owed=line20,
        overpaid=line21,
        refund=line22,
        applied_to_estimated_tax=applied,
        estimated_tax_year=estimated_tax_year if applied else None,
        bottom_line=bottom_line,
        manifest_item=manifest_item,
        explanation_points=explanation,
        sign_notes=sign_notes,
        confirm=confirm,
        inputs=inputs,
        work=work,
        citation=face,
        citations=[face, instructions, _instructions_1040(year), *([Citation(
            source="Pub. 501 (2025), Dependents, Standard Deduction, and Filing Information: Joint Return After "
                   "Separate Returns; Separate Returns After Joint Return (p. 8)", url=_P501_URL)] if status_notes
            else [])],
    )
