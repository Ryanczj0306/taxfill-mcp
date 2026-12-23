"""A filed 2025 federal return against the person's own facts: what differs, why, and what the law still leaves open.

    result = checkup(filed, checkup_facts(ws), history)
    draft = amendment_draft(result, filed, history)

``filed`` is what :mod:`taxfill_core.read_return` read or the person typed. ``facts`` is a :class:`ReturnFacts` or,
from a workspace, a :class:`CheckupFacts`, which also carries what is known when the calculator refuses: the form, the
documents, Social Security and Medicare tax and the deadlines are checked without a recomputation. ``history`` is what
happened to the return afterwards (when it was filed, paid, refunded, changed), which only the person knows.

Codes and figures, no sentences. Every code is in one of the ``*_CODES`` sets. Nothing here says a return should be
amended: a difference has a direction and a rule, whoever it favours. The filed figures are never corrected.

How a difference is explained (:class:`_Trace`): the filed amounts are put through the same steps as the computed ones.
A line that is what its own inputs make it follows from them; a line that is not is a cause of its own.

Read 2026-12-22: Pub. 17 (2025) p. 18, Amended Returns and Claims for Refund; Instructions for Form 1040-X (Rev.
December 2025) p. 3, When To File; IRC 6511(a) and (b)(2), 6513(a) to (c); Pub. 519 (2025) pp. 61-62; Instructions for
Form 1040 (2025) pp. 23-26 and 39; Instructions for Form 1040-NR (2025) pp. 17, 19 and 22; Form 1042-S (2025)."""
from __future__ import annotations

import functools
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core import calc
from taxfill_core.calc import fica_principal_status, irs_round
from taxfill_core.compute import nonresident, residence
from taxfill_core.compute.engine import YEARS, compute_return, law, money
from taxfill_core.compute.facts import facts_from_workspace
from taxfill_core.compute.models import (
    STATUS_OF_BOX,
    ComputedReturn,
    FactDocument,
    FilingStatus,
    Line,
    OutOfScope,
    Outcome,
    Problem,
    Ref,
    Residency,
    ReturnFacts,
    Source,
)
from taxfill_core.compute.w2 import same_name
from taxfill_core.discovery import load_form_pack
from taxfill_core.entered_documents import EnteredDocumentError, list_documents
from taxfill_core.extract import DOC_SPECS
# Private in core: the last day of a refund claim, with IRC 7503's weekend rule.
from taxfill_core.file_and_pay import _plus_years, _refund_window_expiry
from taxfill_core.form_1040x import form_1040x
from taxfill_core.form_1040x_nr import amend_1040nr
from taxfill_core.knowledge import Citation
from taxfill_core.read_return import PARENTHESES_LINES, FiledForm, FiledReturn
from taxfill_core.schemas.formpack import split_relation_guard
from taxfill_core.schedule_a import salt_limit
from taxfill_core.schemas.profile import Profile
from taxfill_core.verify import evaluate_expression
from taxfill_core.workspace import Workspace

__all__ = [
    "AMENDMENT_CODES", "CHECKUP_PROBLEMS", "DEADLINE_CODES", "DOCUMENT_CHECKS", "DOCUMENT_CODES", "DOCUMENT_HINTS", "FICA_CODES", "FICA_CONDITIONS",
    "FICA_REPAID", "FICA_ROUTE", "FORM_CODES", "FORM_CONDITIONS", "REASON_CODES", "TOTAL_CODES", "TOTAL_NOTES", "UNABLE_CODES",
    "AmendmentDraft", "ArithmeticCheck", "Checkup", "CheckupFacts", "Deadline", "DocumentCheck", "FicaCheck", "FicaFinding", "FicaPart",
    "FilingHistory", "FormCheck", "IrsAdjusted", "LineDiff", "Reason", "ReturnTotals", "TaxPayment", "Totals", "Unable",
    "amendment_draft", "checkup", "checkup_facts",
]

# ── codes ────────────────────────────────────────────────────────────────────
# Beside compute/codes.py PROBLEM_CODES: why a return is not worked again.
CHECKUP_PROBLEMS = frozenset({
    "joint_statement_unknown",  # a joint return, a spouse who was no resident all year: did the choice go with it?
})
FORM_CODES = frozenset({
    "same_form",
    "other_form",               # the facts lead to the other of 1040 and 1040-NR
    "dual_status_statement",    # Form 1040 is right and a Form 1040-NR goes with it as a statement
    "filed_form_unknown",
    "residency_not_settled",    # FormCheck.problems says what is open
    "joint_statement_unknown",  # as in CHECKUP_PROBLEMS: no form is expected before that is known
    "joint_choice_not_covered",  # the section 6013 choice makes both residents; such a return is not judged here
})
FORM_CONDITIONS = frozenset({
    "joint_return_without_statement",   # a spouse was no resident all year, and the return had no section 6013 statement
    "joint_return_of_two_nonresidents",  # neither spouse was a citizen or resident: no choice opens a joint return
    "first_year_choice_not_recorded",   # the choice would make a nonresident year a dual-status one
    "first_year_choice_too_early",      # sent before the day of FormCheck.test_met_on, which the choice has to wait for
    "no_standard_deduction_nonresident",  # Form 1040 for a nonresident year, and nothing shows that it itemized
    "other_filing_status",              # than the facts lead to, even where no amount changes
})
DOCUMENT_CHECKS = ("wages", "tax_exempt_interest", "interest", "qualified_dividends", "dividends", "withheld_w2",
                   "withheld_1099", "withheld_other")
DOCUMENT_CODES = frozenset({
    "matches",                  # within the rounding of each document
    "return_lower",             # the documents show more than the line
    "return_higher",            # the line shows more than the documents
    "line_not_read",            # params: lines
    "document_box_missing",     # params: document_id, box
})
DOCUMENT_HINTS = frozenset({
    "one_document_left_out",    # params: documents, each of which alone explains the difference
    "one_document_twice",       # params: documents
    "other_box_used",           # params: boxes; the line is the total of these boxes instead
    "no_document_entered",
})
REASON_CODES = frozenset({
    "follows",                  # caused_by names the causes; params checked false: not worked again from them
    "documents_differ",         # params: documents, boxes
    *DOCUMENT_HINTS,            # beside documents_differ
    "rounding",                 # within the rounding of each document
    "answers_differ",           # params: questions
    "not_in_facts",             # an amount on the return that no document and no answer explains
    "not_taxed_here",           # params: documents, boxes; entered income that this form does not tax
    "belongs_on_form",          # params: documents, boxes, form, lines; entered income that goes there instead
    "person_not_counted",       # params: questions; for each dependent who does not count, the answer that decided it
    "state_tax_limit",          # params: limit; Schedule A line 5e is the smaller of line 5d and that
    "no_standard_deduction_split_year",
    "no_standard_deduction_nonresident",
    "arithmetic",               # params: expected, relation; the return's own lines do not add up to it
    "not_carried",              # params: expected, form, line; the amount of another form came over differently
    "schedule_not_on_return",   # the line is blank and that schedule was not with the return. params: form, line, and
                                # what its amount comes from: documents, boxes, questions, and about, a name for it or None
    "schedule_not_given",       # params: form; the line has an amount whose schedule was not read or typed
    "lines_not_given",          # params: lines; an amount on one of them could explain it
    "filing_status_differs",    # params: filed, expected
    "tax_from_rate_schedule",   # params: expected; the Tax Table is required below $100,000
    "tax_lookup_differs",       # params: expected
    "age_or_blindness",         # the standard deduction with another number of those boxes; params: expected
    "itemized_on_return",
    "standard_deduction_differs",
    "credit_not_claimed",
    "penalty_not_figured",      # line 38, which the calculator leaves out
    "persons_choice",           # line 36
    "amount_differs",           # params: op
})
FICA_CODES = frozenset({
    "withheld_while_exempt",
    "nothing_withheld",         # boxes 4 and 6 are empty or 0, as they should be for the exempt time
    "split_needed",             # params: periods; exempt for part of the work: pay statements show the tax of that part
    "split_over_boxes",         # the part given is more than boxes 4 and 6
    "resident_not_exempt",
    "family_not_exempt",        # an F-2, J-2, M-2 or Q-3 family member's own pay is not exempt
    "status_not_exempt",        # no F, J, M or Q period of the person's own in the time worked
    "document_box_missing",     # params: box
})
FICA_CONDITIONS = frozenset({
    "work_fits_the_visa",               # "performed to carry out the purpose for which the student was admitted"
    "other_exemptions_not_checked",     # school employment, totalization agreements, H-2A
    "additional_medicare_on_return",    # that part of box 6 comes back on Form 8959, never on Form 843
    "excess_social_security_on_return",  # the return may already take part of box 4 as a credit
})
FICA_ROUTE = ("ask_employer_first", "form_843_with_form_8316")
FICA_REPAID = ("keep_the_letter",)  # instead of the route: all of it came back already
DEADLINE_CODES = frozenset({
    "return_due", "extended_due",
    "refund_claim",             # three years from filing
    "refund_claim_prepaid",     # a late return: withholding and estimated tax drop out of reach earlier
    "refund_claim_payment",     # two years from a payment, when that is later; amount_limit
    "fica_claim",
    "interest_from",            # tax still to pay: interest runs from the due date
})
TOTAL_CODES = frozenset({"no_difference", "in_your_favour", "in_the_irs_favour"})
TOTAL_NOTES = frozenset({
    "refund_not_arrived",       # params: amount, which the return as filed or as changed still brings
    "bill_includes_refund",     # params: refund; why the amount due on that paper is not total tax less total payments
    "bill_includes_payments",   # params: paid; the same, for tax paid with the return
    "bill_not_explained",       # neither of the two
    "already_changed_by_irs",   # the IRS has made the change: its total tax and total payments are the recomputed ones
    "already_amended",          # the same, by the person's own Form 1040-X
    "claim_time_passed",        # the difference is in the person's favour, and no claim can bring it back any more
    "claim_limited",            # params: limit, the most a claim can still bring back, and less than the difference
})
UNABLE_CODES = frozenset({
    "filed_return_not_read",            # params: codes
    "main_form_missing",
    "year_differs",
    "not_recomputed",                   # Checkup.problems says why
    "other_form_not_compared",          # line by line: the recomputation is on the other form
    "form_not_given",                   # params: form; computed, and not among the filed forms
    "statement_not_compared",           # the Form 1040-NR of a split year, a statement, was not among them
    "form_not_recomputed",              # params: form; filed, and not in the recomputation
    "several_copies",                   # params: form
    "documents_incomplete",             # a document is missing, not entered or damaged
    "document_kind_not_compared",       # params: document_id, document_kind
    "income_code_not_compared",         # params: document_id, income_code
    "statutory_wages_not_compared",     # params: document_id
    "nonresident_interest_not_compared",  # params: document_id
    "dual_status_amounts_not_compared",
    "document_owner_not_compared",      # params: document_id
    "filing_status_unknown",
    "fica_not_settled",                 # residency is open
    "fica_spouse_not_checked",          # params: document_id
    "filed_date_unknown", "filed_date_impossible", "extension_unknown", "due_date_depends_on_wages",
    "filed_just_after_due",             # params: filed_on, due; the day it was sent counts, not the day it was accepted
    "special_claim_periods_not_considered",
    "totals_not_read",                  # params: lines
    "payment_with_return_unknown", "refund_received_unknown", "refund_difference_unexplained",
    "refund_offset_unclear",            # part went to another debt, and the refund was changed too: of which amount?
    "payment_date_impossible",          # params: paid_on
    "adjusted_figures_missing",         # total tax and total payments after the change
    "later_changes_unknown",            # whether the IRS or an amendment changed the return since
})
AMENDMENT_CODES = frozenset({
    "filed_return_not_read", "not_recomputed", "nothing_to_correct", "dual_status_not_covered",
    "residency_result_missing", "filing_status_unknown",
    "line_not_given",                   # params: form, line
    "line_not_confirmed",               # params: form, line
    "original_arithmetic",              # params: form, line
    "amended_before_unknown", "irs_change_unknown", "adjusted_columns_missing", "adjusted_return_not_covered",
    "already_changed",                  # by the IRS or an amendment, to the very totals worked out here
    "joint_to_separate_not_covered",
    "joint_return_not_open",            # the joint return as filed was not open to the couple (FormCheck.conditions)
    "spouse_return_unknown", "payment_with_return_unknown", "refund_received_unknown", "refund_difference_unexplained",
    "refund_offset_unclear",
    "applied_overpayment_over",         # the amount applied to next year is more than the corrected overpayment
    "engine_refused",                   # detail holds the op's own words
})


# ── the sources ──────────────────────────────────────────────────────────────
_I1040 = "https://www.irs.gov/pub/irs-prior/i1040gi--2025.pdf"
_I1040NR = "https://www.irs.gov/pub/irs-prior/i1040nr--2025.pdf"
_P519 = "https://www.irs.gov/pub/irs-prior/p519--2025.pdf"
_CITE_1040 = {
    name: Citation(source=f"Instructions for Form 1040 (2025), {where}", url=_I1040) for name, where in {
        "wages": "Line 1a, pp. 23-24", "tax_exempt_interest": "Line 2a, p. 25", "interest": "Line 2b, p. 25",
        "qualified_dividends": "Line 3a, p. 25", "dividends": "Line 3b, p. 26", "withheld_w2": "Line 25a, p. 39",
        "withheld_1099": "Line 25b, p. 39", "withheld_other": "Line 25c, p. 39",
    }.items()}
_CITE_NR = {
    name: Citation(source=f"Instructions for Form 1040-NR (2025), {where}", url=_I1040NR) for name, where in {
        "wages": "Line 1a, p. 17, and Line 1k, p. 19", "withheld_w2": "Line 25a, p. 22",
        "withheld_1099": "Line 25b, p. 22", "withheld_other": "Line 25g, p. 22",
        "interest": "Schedule NEC, line 2", "dividends": "Schedule NEC, line 1",
    }.items()}
_CITE_FORM = Citation(
    source="IRS Pub. 519 (2025), chs. 1 and 6: residents file Form 1040, nonresidents Form 1040-NR, and a dual-status "
           "year that ends as a resident is a Form 1040 with a Form 1040-NR statement", url=_P519)
_CITE_JOINT = Citation(
    source='Instructions for Form 1040 (2025), Filing Status, Nonresident aliens and dual-status aliens, p. 13: "Generally, '
           'a married couple can\'t file a joint return if either spouse is a nonresident alien at any time during the year"; '
           'IRS Pub. 519 (2025), ch. 1, Nonresident Spouse Treated as a Resident and Choosing Resident Alien Status; IRC '
           '6013(g) and (h)', url=_I1040)
_CITE_FICA = Citation(
    source="IRS Pub. 519 (2025), ch. 8, Students and Exchange Visitors and Refund of Taxes Withheld in Error, pp. 61-62; "
           "IRC 3121(b)(19)", url=_P519)
_CITE_STANDARD = Citation(
    source='IRS Pub. 519 (2025), ch. 6, Restrictions for Dual-Status Taxpayers: "You cannot use the standard deduction allowed '
           'on Form 1040 or 1040-SR", and ch. 5, Standard Deduction', url=_P519)
_CITE_CHOICE = Citation(
    source='IRS Pub. 519 (2025), ch. 1, First-Year Choice: "You cannot file Form 1040 or 1040-SR or the statement until you '
           'meet the substantial presence test for 2026"', url=_P519)
_CITE_INTEREST = Citation(
    source='IRS Pub. 17 (2025), ch. 1, p. 16: "Interest is charged on tax you don\'t pay by the due date of your return. '
           'Interest is charged even if you get an extension of time for filing."',
    url="https://www.irs.gov/pub/irs-prior/p17--2025.pdf")
_CITE_CORRECT = Citation(
    source='IRS Pub. 17 (2025), Amended Returns and Claims for Refund, p. 18: "You should correct your return if, after '
           'you have filed it, you find that: 1. You didn\'t report some income, 2. You claimed deductions or credits '
           'you shouldn\'t have claimed, 3. You didn\'t claim deductions or credits you could have claimed, or 4. You '
           'should have claimed a different filing status."',
    url="https://www.irs.gov/pub/irs-prior/p17--2025.pdf")
_CITE_WINDOW = Citation(
    source="Instructions for Form 1040-X (Rev. December 2025), When To File, p. 3; IRC 6511(a) and (b)(2), 6513(a) and "
           "(b), 7503", url="https://www.irs.gov/pub/irs-pdf/i1040x.pdf")
_CITE_FICA_WINDOW = Citation(
    source="IRC 6511(a) and 6513(c): Social Security and Medicare tax of a year, returned and paid before April 15 of "
           "the next year, counts as returned and paid on that April 15",
    url="https://www.govinfo.gov/content/pkg/USCODE-2023-title26/html/USCODE-2023-title26-subtitleF-chap66-subchapB-sec6513.htm")


# ── what it takes ────────────────────────────────────────────────────────────
class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Period(_Model):
    start: date
    end: date | None = None
    name: str = Field(description="A visa status, or the employer.")


class CheckupFacts(_Model):
    """Everything known, whether or not it is enough to compute the return."""

    year: int
    facts: ReturnFacts | None = None
    problems: list[Problem] = Field(default_factory=list, description="Why ``facts`` is None.")
    residency: Residency | None = None
    residency_problems: list[Problem] = Field(default_factory=list)
    documents: list[FactDocument] = Field(default_factory=list)
    documents_damaged: bool = False
    statuses: list[Period] = Field(default_factory=list)
    jobs: list[Period] = Field(default_factory=list)
    spouse: Literal["resident", "dual_status", "nonresident"] | None = Field(
        default=None, description="The spouse's own residency, without any choice; None: not married, or not known.")
    choice_continues: bool = Field(
        default=False, description="An earlier year's choice to treat both spouses as residents matters in this year.")
    first_year_choice: Literal["make", "do_not_make"] | None = Field(
        default=None, description="As recorded, also while a question keeps ``facts`` empty.")


class TaxPayment(_Model):
    """Tax paid for the year beside withholding and what the return already counts, without penalty or interest."""

    kind: Literal["with_return", "after_filing"]
    amount: int = Field(gt=0)
    paid_on: date


class IrsAdjusted(_Model):
    """The return as the IRS notice, or an earlier amendment, left it. Only total tax and total payments are counted with.
    The amount due on such a paper (line 20 of Form 1040-X, the bill of a CP2000) also takes back the refund that was sent
    before, so it is no balance of the return: it is kept to explain that (:func:`_bill`)."""

    total_tax: int | None = None
    total_payments: int | None = Field(default=None, description="Line 33 after the change, without tax paid with the "
                                                                 "return or later.")
    overpaid: int | None = Field(default=None, ge=0, description="As that paper says.")
    owed: int | None = Field(default=None, ge=0, description="As that paper says.")
    columns: dict[str, int] | None = Field(
        default=None, description="Column A of Form 1040-X, lines 1 to 15, as adjusted: form_1040x's previously_adjusted. "
                                  "Its line 18 is worked out from the refund.")


class FicaPart(_Model):
    """From the pay statements: the tax withheld on pay for the exempt part of the year only."""

    social_security: Decimal = Field(ge=0)
    medicare: Decimal = Field(ge=0)


class FilingHistory(_Model):
    """What only the person knows. None is "not answered" everywhere; [] is "nothing was paid"."""

    filed_on: date | None = None
    extended: bool | None = Field(default=None, description="An extension of time to file was in effect.")
    payments: list[TaxPayment] | None = None
    refund_received: int | None = Field(default=None, ge=0, description="Without interest; 0 when none came.")
    refund_difference: Literal["treasury_offset", "not_yet_issued"] | None = None
    irs_changed: bool | None = None
    irs_adjusted: IrsAdjusted | None = None
    amended_before: bool | None = None
    spouse_filed: bool | None = Field(default=None, description="The spouse filed an own return for the year.")
    joint_statement: bool | None = Field(
        default=None, description="The joint return had the signed statement that both spouses choose to be treated as U.S. "
                                  "residents: IRC 6013(g) or (h). Counts where FormCheck.statement is true.")
    fica_parts: dict[str, FicaPart] = Field(default_factory=dict, description="By document id.")
    fica_repaid: dict[str, Decimal] = Field(default_factory=dict, description="Given back by the employer, by document.")


# ── what it gives ────────────────────────────────────────────────────────────
class Unable(_Model):
    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class FormCheck(_Model):
    code: str
    filed: Literal["1040", "1040-NR"] | None
    expected: Literal["1040", "1040-NR"] | None
    residency: str | None = None
    conditions: list[str] = Field(default_factory=list)
    filed_status: FilingStatus | None = None
    expected_status: FilingStatus | None = Field(default=None, description="None: the facts are not complete.")
    problems: list[Problem] = Field(default_factory=list)
    statement: bool = Field(default=False, description="Whether the section 6013 statement was with the return decides here.")
    test_met_on: date | None = Field(default=None, description="No return with the First-Year Choice before this day.")
    citations: list[Citation] = Field(default_factory=lambda: [_CITE_FORM])


class Hint(_Model):
    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class DocumentCheck(_Model):
    check: str = Field(description="One of DOCUMENT_CHECKS.")
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    lines: list[Ref] = Field(description="Added together; line 24 of Form 8959 is taken off line 25c.")
    boxes: list[Ref]
    not_entered: list[Ref] = Field(default_factory=list, description="Boxes left out, counted as blank.")
    as_filed: int | None = None
    documents: Decimal | None = Field(default=None, description="The boxes added with their cents.")
    difference: Decimal | None = Field(default=None, description="Documents less as filed, the direction of every difference here.")
    hints: list[Hint] = Field(default_factory=list)
    confirm: bool = Field(default=False, description="A line was read by position: confirm it first.")
    citations: list[Citation] = Field(default_factory=list)


class ArithmeticCheck(_Model):
    """A printed calculation the filed lines do not satisfy. Only where every line of it is known."""

    form: str
    line: str
    as_filed: int
    expected: int
    relation: str
    confirm: bool = False


class Reason(_Model):
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    caused_by: list[Ref] = Field(default_factory=list, description="The lines this one follows from.")


class LineDiff(_Model):
    form: str
    line: str
    as_filed: int
    recomputed: int
    difference: int = Field(description="Recomputed less as filed.")
    reasons: list[Reason]
    source: Source | None = Field(default=None, description="None: the recomputed line is blank.")
    confirm: bool = False


class FicaFinding(_Model):
    document_id: str
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    exempt: list[Period] = Field(default_factory=list, description="The exempt part of the time worked.")
    social_security: Decimal | None = None
    medicare: Decimal | None = None
    additional_medicare: Decimal | None = Field(default=None, description="Left out of ``amount``.")
    repaid: Decimal = Decimal(0)
    amount: Decimal | None = Field(default=None, description="To ask back; None unless code is withheld_while_exempt.")
    at_most: Decimal | None = Field(default=None, description="Boxes 4 and 6 together, when the part is not known.")
    conditions: list[str] = Field(default_factory=list)


class FicaCheck(_Model):
    """Its own money, outside the income tax difference."""

    findings: list[FicaFinding] = Field(default_factory=list)
    amount: Decimal | None = Field(default=None, description="None while a finding is open.")
    route: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=lambda: [_CITE_FICA])


class Deadline(_Model):
    code: str
    date: date
    passed: bool
    params: dict[str, Any] = Field(default_factory=dict)
    amount_limit: int | None = Field(default=None, description="The most a claim by then can bring back.")
    citations: list[Citation] = Field(default_factory=list)


class ReturnTotals(_Model):
    total_tax: int | None = None
    total_payments: int | None = None
    overpaid: int = 0
    applied: int = Field(default=0, description="Of the overpayment, applied to next year.")
    owed: int = 0
    penalty: int = Field(default=0, description="Estimated tax penalty: inside ``owed``, or taken out of the refund.")
    outcome: Outcome


class Totals(_Model):
    """Four separate amounts (ADR-0003). Federal income tax only; no penalty or interest for later."""

    federal_only: Literal[True] = True
    as_filed: ReturnTotals | None = None
    assumed_blank: list[str] = Field(default_factory=list, description="Lines not given and taken as blank here.")
    irs_adjusted: ReturnTotals | None = None
    recomputed: ReturnTotals | None = None
    paid: int | None = Field(default=None, description="Tax paid with the return and since.")
    refund_received: int | None = None
    difference: int | None = Field(default=None, description="Recomputed less as filed (or as adjusted); + to you.")
    code: str | None = Field(default=None, description="One of TOTAL_CODES.")
    still_open: int | None = Field(default=None, description="+ further refund, - tax still to pay, after the payments made "
                                                             "and the refund that was sent. One that has not come is in it.")
    direction: Literal["pay", "claim"] | None = Field(
        default=None, description="What the difference leaves to do: pay tax that interest runs on, or claim money back in "
                                  "time. None: neither.")
    notes: list[Hint] = Field(default_factory=list, description="Codes of TOTAL_NOTES.")
    citations: list[Citation] = Field(default_factory=list)


class Checkup(_Model):
    year: int
    form_check: FormCheck
    document_checks: list[DocumentCheck] = Field(default_factory=list)
    arithmetic: list[ArithmeticCheck] = Field(default_factory=list)
    arithmetic_checked: int = Field(default=0, description="Printed calculations whose every line was given.")
    line_diffs: list[LineDiff] = Field(default_factory=list)
    fica: FicaCheck
    deadlines: list[Deadline] = Field(default_factory=list)
    totals: Totals
    computed: ComputedReturn | None = None
    problems: list[Problem] = Field(default_factory=list, description="Why there is no recomputation.")
    unable: list[Unable] = Field(default_factory=list)
    residency: Residency | None = None


class AmendmentDraft(_Model):
    """Not advice to amend. ``result`` is the calc op's own (Form1040XResult or AmendNRResult), or None with every
    missing fact in ``missing``."""

    op: Literal["form_1040x", "amend_1040nr"] | None = None
    form: Literal["1040", "1040-NR"] | None = Field(default=None, description="The main form of the new figures.")
    switch: bool = Field(default=False, description="Another main form was filed. Both ways go through amend_1040nr.")
    result: Any = None
    missing: list[Unable] = Field(default_factory=list)
    detail: str | None = Field(default=None, description="With engine_refused: the op's words, for a log.")


class _Unables(list):
    def say(self, code: str, **params: Any) -> None:
        found = Unable(code=code, params=params)
        if found not in self:
            self.append(found)


# ── the facts of a workspace ─────────────────────────────────────────────────
def checkup_facts(ws: Workspace, *, today: date | None = None) -> CheckupFacts:
    """:func:`facts_from_workspace`, and beside it everything a check can use when the return cannot be computed."""
    today = today or date.today()
    with ws.locked():
        result = facts_from_workspace(ws, today=today)
        out = CheckupFacts(year=ws.year, facts=result.facts, problems=result.problems)
        if ws.year not in YEARS or today <= date(ws.year, 12, 31):
            return out
        profile = Profile.model_validate(ws.load_profile() or {})
        interview = ws.load_interview() or {}
        out.residency, out.residency_problems, _ = residence.settle(profile, interview, ws.year, today)
        out.spouse = residence.spouse_residency(profile, interview, ws.year)
        out.choice_continues = residence.choice_continues(profile, interview, ws.year, out.residency)
        choice = (interview.get("return_answers") or {}).get("taxpayer.first_year_choice")
        out.first_year_choice = choice if choice in ("make", "do_not_make") else None
        try:
            out.documents = [FactDocument(id=d.id, kind=d.kind, owner=d.owner, payer=d.payer, boxes=d.boxes)
                             for d in list_documents(ws)]
        except EnteredDocumentError:
            out.documents_damaged = True
    if profile.immigration is not None:
        out.statuses = [Period(start=p.start, end=p.end, name=p.status) for p in profile.immigration.visa_timeline]
    first = date(ws.year, 1, 1)
    out.jobs = [Period(start=j.start or first, end=j.end, name=j.employer) for j in profile.employment.get(ws.year, ())]
    return out


def _given(facts: ReturnFacts | CheckupFacts) -> CheckupFacts:
    if isinstance(facts, CheckupFacts):
        return facts
    result = facts.residency.result or {}
    periods = (result.get("inputs") or {}).get("visa_periods") or []
    return CheckupFacts(
        year=facts.year, facts=facts, residency=facts.residency, documents=facts.documents,
        statuses=[Period(start=p["start"], end=p.get("end"), name=p["status"]) for p in periods],
        first_year_choice=facts.answers.get("taxpayer.first_year_choice"))


# ── the filed lines ──────────────────────────────────────────────────────────
_MAIN = {"1040": "f1040", "1040-NR": "f1040nr"}
_NEGATIVE_INSIDE = frozenset({"sched_1"})  # the pack adds these lines with their sign; the others subtract the size


_COPY = re.compile(r"(f[0-9]+)_[0-9]{1,2}")  # the calculator's further copies: f8949_2, never sched_2


@functools.lru_cache(maxsize=64)
def _pack(form: str, year: int) -> Any:
    copy = _COPY.fullmatch(form)
    return load_form_pack(copy[1] if copy else form, year, "federal")


def _signed(form: str, line: str, amount: int) -> int:
    """A box printed inside ( ) as the pack's arithmetic wants it, however the filer wrote the sign."""
    if line in PARENTHESES_LINES.get(form, ()):
        return -abs(amount) if form in _NEGATIVE_INSIDE else abs(amount)
    return amount


class _Filed:
    """Money lines of the filed forms. ``get`` gives None for a line that is not known, 0 for one read as blank."""

    def __init__(self, filed: FiledReturn, year: int):
        self.forms = filed.forms if filed.ok else {}
        self.cents = {p.params.get("form") for p in filed.problems if p.code == "cents"}
        self.year = year

    def get(self, form: str, line: str) -> int | None:
        found = self.forms.get(form)
        if found is None or line in found.unread or line not in found.lines:
            return None
        entry = found.lines[line]
        if entry.amount is None:
            return 0 if not entry.raw.strip() else None
        return _signed(form, line, entry.amount)

    def confirm(self, form: str, *lines: str) -> bool:
        found = self.forms.get(form) or FiledForm()
        return any(found.lines[name].confirm for name in lines if name in found.lines)

    def money_lines(self, form: str) -> list[str]:
        return [f.line for f in _pack(form, self.year).fields if f.type == "money"]


# ── arithmetic, and the graph behind a difference ────────────────────────────
class _Names(dict):
    """Which lines an expression asks for."""

    def __init__(self, values: Mapping[str, int] = {}):
        super().__init__(values)
        self.asked: list[str] = []

    def get(self, key, default=None):
        if key not in self.asked:
            self.asked.append(key)
        return super().get(key, default)


@functools.lru_cache(maxsize=4096)
def _relation(form: str, year: int, line: str) -> tuple[str, str, tuple[str, ...]] | None:
    """(the printed relation, the expression for this line, the lines it reads)."""
    pack = _pack(form, year)
    names = frozenset(f.line for f in pack.fields)
    for relation in pack.relations:
        equation, guard = split_relation_guard(relation)
        left, _, expr = (part.strip() for part in equation.partition("=="))
        if guard is not None:
            continue
        if left != line:
            first, plus, other = left.partition(" + ")
            if not plus or first != line or " " in other:
                continue
            expr = f"{expr} - {other}"  # "35a + 36 == ...": the refund is what is not applied
        read = _Names()
        try:
            evaluate_expression(expr, read, names)
        except ArithmeticError:
            continue
        return relation, expr, tuple(read.asked)
    return None


def _evaluate(form: str, year: int, expr: str, values: Mapping[str, int]) -> int:
    names = frozenset(f.line for f in _pack(form, year).fields)
    return irs_round(evaluate_expression(expr, dict(values), names))


def _slack(filed: _Filed, form: str, count: int) -> int:
    """Lines written with cents were rounded one by one, so a sum of them can be off."""
    return (count + 1) // 2 if form in filed.cents else 0


def _arithmetic(filed: _Filed) -> tuple[list[ArithmeticCheck], int]:
    """The printed calculations that do not hold, and how many had every line given."""
    out, checked = [], 0
    for form in filed.forms:
        if form == "f1040nr" and "f1040" in filed.forms:  # a dual-status statement: its totals are on Form 1040
            continue
        for line in filed.money_lines(form):
            found, amount = _relation(form, filed.year, line), filed.get(form, line)
            if found is None or amount is None:
                continue
            relation, expr, reads = found
            values = {name: filed.get(form, name) for name in reads}
            if any(v is None for v in values.values()):
                continue
            expected, checked = _evaluate(form, filed.year, expr, values), checked + 1
            if abs(expected - amount) > _slack(filed, form, len(reads)):
                out.append(ArithmeticCheck(form=form, line=line, as_filed=amount, expected=expected, relation=relation,
                                           confirm=filed.confirm(form, line, *reads)))
    return out, checked


_Node = tuple[str, str]


class _Rule(BaseModel):
    """How a line comes from other lines. ``work`` None: known to depend on them, not worked again."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    kind: Literal["relation", "carry", "tax", "step", "limit", "opaque"]
    inputs: list[_Node]
    work: Callable[[list[int]], int] | None = None
    text: str = ""


# What a schedule is for, where its name does not say so: the line that brings the amount on.
_ABOUT = {("sched_1", "21"): "student_loan_interest", ("sched_3", "11"): "excess_social_security",
          ("f8959", "7"): "additional_medicare_tax", ("f8960", "17"): "net_investment_income_tax"}


class _Trace:
    """Walks both returns line by line. For every line: the recomputed amount, and the filed one, or where the line was
    not given the amount its own inputs make. A line is a cause when its filed amount is not what its inputs make.
    ``split``: a dual-status year."""

    def __init__(self, filed: _Filed, computed: ComputedReturn, status: FilingStatus | None,
                 checks: list[DocumentCheck], facts: ReturnFacts, split: bool):
        self.filed, self.computed, self.status, self.facts, self.split = filed, computed, status, facts, split
        self.checks = {(r.form, r.line): c for c in checks if len(c.lines) == 1 for r in c.lines}
        self.main = _MAIN[computed.form]
        self._rules: dict[_Node, _Rule | None] = {}
        self._amounts: dict[_Node, int] = {}
        self._own: dict[_Node, list[Reason]] = {}

    # the two amounts
    def line(self, node: _Node) -> Line | None:
        return self.computed.forms.get(node[0], {}).get(node[1])

    def not_due(self, node: _Node) -> Source | None:
        """What decides that a line, or its whole form, stays blank. None: the calculator never works on it."""
        lines = self.computed.not_due.get(node[0], {})
        return None if self.line(node) is not None else lines.get(node[1], lines.get("*"))

    def right(self, node: _Node) -> int:
        found = self.line(node)
        return 0 if found is None else _signed(*node, found.amount)

    def known(self, node: _Node) -> bool:
        return self.filed.get(*node) is not None

    def amount(self, node: _Node) -> int:
        if node not in self._amounts:
            given = self.filed.get(*node)
            if given is None:
                worked = self.worked(node)
                given = self.right(node) if worked is None else worked
            self._amounts[node] = given
        return self._amounts[node]

    def differs(self, node: _Node) -> bool:
        return self.amount(node) != self.right(node)

    # the graph
    def rule(self, node: _Node) -> _Rule | None:
        if node not in self._rules:
            self._rules[node] = self._find_rule(node)
        return self._rules[node]

    def _find_rule(self, node: _Node) -> _Rule | None:
        form, name = node
        year = self.computed.year
        printed = _relation(form, year, name)
        if printed is not None and name not in printed[2]:  # "5e == min(5e, 5d, 40000)" is a limit, not a calculation
            relation, expr, reads = printed
            return _Rule(kind="relation", inputs=[(form, r) for r in reads], text=relation,
                         work=lambda v: _evaluate(form, year, expr, dict(zip(reads, v))))
        if node == ("sched_a", "5e"):
            return _Rule(kind="limit", inputs=[(form, "5d"), ("f1040", "11b")],
                         work=lambda v: min(max(0, v[0]), self._state_tax_limit(v[1])))
        found = self.line(node)
        if found is None:
            if form == self.main:  # "8 == sched_1.10"
                for relation in _pack(form, year).cross_form:
                    left, _, right = (part.strip() for part in relation.partition("=="))
                    if left == name:
                        other, _, line = right.partition(".")
                        return _Rule(kind="carry", inputs=[(other, line)], work=lambda v: v[0], text=relation)
        source = found.source if found is not None else self.not_due(node)
        if source is None:
            return None
        inputs = [(r.form, r.line) for r in source.inputs if r.form and r.line]
        if not inputs:
            return None
        if source.op == "copy" and len(inputs) == 1:
            return _Rule(kind="carry", inputs=inputs, work=lambda v: v[0])
        if source.op in ("tax_table", "tax_schedule") and len(inputs) == 1:
            return _Rule(kind="tax", inputs=inputs, work=lambda v: self._tax(v[0], self.computed.filing_status))
        if source.op == "subtract" and len(inputs) == 2:
            return _Rule(kind="step", inputs=inputs, work=lambda v: v[0] - v[1])
        return _Rule(kind="opaque", inputs=inputs)

    def _state_tax_limit(self, income: int) -> int:
        return salt_limit(law(self.computed.year).tax.salt_cap, income, self.computed.filing_status)[0]

    def _tax(self, income: int, status: str) -> int:
        return calc.tax_from_taxable_income(max(0, income), status, self.computed.year).tax

    def worked(self, node: _Node) -> int | None:
        """The line as its own inputs make it, with the filed amounts."""
        rule = self.rule(node)
        if rule is None or rule.work is None:
            return None
        return rule.work([self.amount(i) for i in rule.inputs])

    def roots(self, node: _Node) -> list[_Node]:
        """The filed lines a difference on ``node`` starts at."""
        out: list[_Node] = []
        if not self.differs(node):
            return out
        if self.own(node):
            out.append(node)
        out += [r for r in self.behind(node) if r not in out]
        return out

    def behind(self, node: _Node) -> list[_Node]:
        """The causes that reach the line through its inputs."""
        rule = self.rule(node)
        if rule is None or (rule.work is not None and self.worked(node) == self.right(node)):
            return []
        out: list[_Node] = []
        for i in rule.inputs:
            out += [r for r in self.roots(i) if r not in out]
        return out

    # why a line is a cause of its own
    def own(self, node: _Node) -> list[Reason]:
        if node not in self._own:
            self._own[node] = self._find_own(node) if self.known(node) and self.differs(node) else []
        return self._own[node]

    def _find_own(self, node: _Node) -> list[Reason]:
        form, name = node
        rule, amount = self.rule(node), self.amount(node)
        if form == self.main and name in ("36", "38"):
            return [Reason(code="persons_choice" if name == "36" else "penalty_not_figured")]
        if (node == ("f1040", "12e") and self.split or node == ("f1040nr", "12")) and (
                amount in _standard_amounts(self.computed.year)):
            line = self.line(node)
            if line is None or line.source.op != "standard_deduction":
                return [self._no_standard_deduction()]
        if rule is None:
            return self._leaf(node)
        if rule.work is None:
            blank = self.not_due(node)
            if blank is None and amount == 0 and self.line(node).source.op == "eic_table":
                return [Reason(code="credit_not_claimed")]
            if any(self.differs(i) for i in rule.inputs):
                return []
            if blank is not None:
                away = next((f for f, _ in rule.inputs if f != form and f not in self.filed.forms), None)
                return [Reason(code="schedule_not_given", params={"form": away})] if away else self._leaf(node)
            if self.line(node).source.op == "standard_deduction":  # a dependent's, from line 1z
                return [self._deduction(node)]
            return [Reason(code="amount_differs", params={"op": self.line(node).source.op})]
        expected = self.worked(node)
        if abs(amount - expected) <= (_slack(self.filed, form, len(rule.inputs)) if rule.kind == "relation" else 0):
            return []
        assumed = [i for i in rule.inputs if not self.known(i)]
        if rule.kind == "carry" and assumed:
            other = rule.inputs[0][0]
            if other in self.filed.forms:
                return [Reason(code="lines_not_given", params={"lines": [_name(i) for i in assumed]})]
            if amount == 0:
                return [Reason(code="schedule_not_on_return", params={
                    "form": other, "line": rule.inputs[0][1], **self._origin(rule.inputs[0])})]
            return [Reason(code="schedule_not_given", params={"form": other})]
        if rule.kind == "tax" and self.status not in (None, self.computed.filing_status):
            if self._tax(self.amount(rule.inputs[0]), self.status) == amount:
                return [self._status_reason()]
        if assumed:
            return [Reason(code="lines_not_given", params={"lines": [_name(i) for i in assumed]})]
        if rule.kind == "carry":
            return [Reason(code="not_carried", params={"expected": expected, "form": rule.inputs[0][0],
                                                       "line": rule.inputs[0][1]})]
        if rule.kind == "limit":
            return [Reason(code="state_tax_limit", params={"limit": self._state_tax_limit(self.amount(rule.inputs[1]))})]
        if rule.kind == "tax":
            return [Reason(code="tax_from_rate_schedule" if self._by_schedule(node, rule) else "tax_lookup_differs",
                           params={"expected": expected})]
        return [Reason(code="arithmetic", params={"expected": expected, "relation": rule.text})]

    def _status_reason(self) -> Reason:
        return Reason(code="filing_status_differs", params={"filed": self.status, "expected": self.computed.filing_status})

    def _by_schedule(self, node: _Node, rule: _Rule) -> bool:
        year, income = self.computed.year, max(0, self.amount(rule.inputs[0]))
        tax = law(year).tax
        if income >= tax.tax_table.applies_below:
            return False
        status = self.computed.filing_status  # a surviving spouse uses the joint brackets
        status = "married_filing_jointly" if status == "qualifying_surviving_spouse" else status
        rates = calc._schedule_tax(Decimal(income), tax.rate_schedules.schedules[status])
        return irs_round(rates[0]) == self.amount(node)

    def _origin(self, node: _Node) -> dict[str, Any]:
        """What the amount of a computed schedule comes from: the documents and answers behind it, and what it is about.
        The main form is left out: a credit is held against the whole tax, which would name every document."""
        todo, seen, read, about = [node], set(), [], None
        while todo:
            here = todo.pop(0)
            found = self.line(here)
            if here in seen or found is None or not found.amount or here[0] == self.main:
                continue
            seen.add(here)
            about = about or _ABOUT.get(here)
            read += found.source.inputs
            todo += [(r.form, r.line) for r in found.source.inputs if r.form and r.line]
        return {**_papers(read), "questions": list(dict.fromkeys(r.question for r in read if r.question)), "about": about}

    def _leaf(self, node: _Node) -> list[Reason]:
        found, amount = self.line(node), self.amount(node)
        source = found.source if found is not None else self.not_due(node)
        if source is None:
            return [Reason(code="not_in_facts")]
        if source.op == "not_taxed":
            return [self._elsewhere(source)]
        if node in (("sched_8812", "4"), ("sched_8812", "6")):
            return [self._counted(source, amount > self.right(node))]
        if source.op == "not_due":
            return [self._not_due(source)]
        if source.op == "standard_deduction":
            return [self._deduction(node)]
        if source.kind == "answer":
            return [Reason(code="answers_differ", params={"questions": [r.question for r in source.inputs if r.question]})]
        if source.op == "sum_boxes":
            read, check = [r for r in source.inputs if r.document_id], self.checks.get(node)
            if check is not None and check.code == "matches":
                return [Reason(code="rounding")]
            hints = check.hints if check is not None else []
            return [Reason(code="documents_differ", params=_papers(read)), *(Reason(code=h.code, params=h.params) for h in hints)]
        if amount == 0 and source.op in ("excess_social_security", "eic_table"):
            return [Reason(code="credit_not_claimed")]
        return [Reason(code="amount_differs", params={"op": source.op})]

    def _not_due(self, source: Source) -> Reason:
        """Claimed, though every line it rests on is right: the answers or the documents leave nothing to claim."""
        questions = [r.question for r in source.inputs if r.question]
        if questions:
            return Reason(code="answers_differ", params={"questions": questions})
        if any(r.document_id for r in source.inputs):
            return Reason(code="documents_differ", params=_papers(source.inputs))
        return Reason(code="amount_differs", params={"op": source.op})

    def _elsewhere(self, source: Source) -> Reason:
        """Income of a document that has no place on this line: the line where it stands now, or that it is not taxed."""
        there = [(form, name) for form, lines in self.computed.forms.items() if form != self.main
                 for name, found in lines.items() if any(r in found.source.inputs for r in source.inputs)]
        if not there:
            return Reason(code="not_taxed_here", params=_papers(source.inputs))
        form = there[0][0]
        return Reason(code="belongs_on_form", params={**_papers(source.inputs), "form": form,
                                                      "lines": [name for f, name in there if f == form]})

    def _counted(self, source: Source, more: bool) -> Reason:
        """A number of dependents. The return has ``more``: those who do not count, each by the answer that decided it. It
        has fewer: what puts the others on this line, or that they are dependents at all."""
        questions = [r.question for r in source.inputs if r.question]
        heads = {q for q in questions if q.endswith((".can_be_claimed", ".lived_with_you"))}
        counted = {q.partition(".")[0] for q in heads}
        left_out = [q for q in questions if q.startswith("dependent_") and q.partition(".")[0] not in counted]
        if more and left_out:
            return Reason(code="person_not_counted", params={"questions": left_out})
        mine = [q for q in questions if q not in left_out]
        return Reason(code="answers_differ", params={"questions": [q for q in mine if q not in heads] or mine})

    def _no_standard_deduction(self) -> Reason:
        if self.split:
            return Reason(code="no_standard_deduction_split_year")
        if nonresident.offer(self.facts) == "standard":  # a student from India, who can claim it by the treaty
            return Reason(code="answers_differ", params={"questions": ["taxpayer.treaty_standard_deduction"]})
        return Reason(code="no_standard_deduction_nonresident")

    def _deduction(self, node: _Node) -> Reason:
        year, amount = self.computed.year, self.amount(node)
        attached = self.filed.get("sched_a", "17")
        if attached and attached == amount:
            return Reason(code="itemized_on_return")
        mine = self.computed.filing_status
        if self.status not in (None, mine) and amount in _deductions(self.status, year):
            return self._status_reason()
        claimed = {"12a.you_dependent", "12a.spouse_dependent"} & set(self.computed.boxes.get("f1040", ()))
        if amount in _deductions(mine, year) and not claimed:
            return Reason(code="age_or_blindness", params={"expected": self.right(node)})
        return Reason(code="standard_deduction_differs", params={"expected": self.right(node)})

    # the list
    def diffs(self, unable: _Unables) -> list[LineDiff]:
        reached = self._reached()
        out = []
        for form in dict.fromkeys([self.main, *self.computed.forms, *self.filed.forms]):
            copy = _COPY.fullmatch(form)
            if copy:  # which copy answers to which is not known
                unable.say("several_copies", form=copy[1])
                continue
            if form not in self.filed.forms:
                if form == "f1040nr" and self.main == "f1040":  # a statement: no figure of the return comes from it
                    unable.say("statement_not_compared")
                else:
                    unable.say("form_not_given", form=form)
                continue
            if form not in self.computed.forms and form not in reached:
                if any(self.filed.get(form, n) for n in self.filed.money_lines(form)):
                    unable.say("form_not_recomputed", form=form)
                continue
            for name in self.filed.money_lines(form):
                node = (form, name)
                if not self.known(node) or not self.differs(node):
                    continue
                reasons, causes = list(self.own(node)), self.behind(node)
                if causes:
                    rule = self.rule(node)
                    reasons.append(Reason(code="follows", params={} if rule.work is not None else {"checked": False},
                                          caused_by=[Ref(form=f, line=n) for f, n in causes]))
                found = self.line(node)
                if not reasons:  # inside the slack of lines written with cents
                    reasons = [Reason(code="rounding")]
                out.append(LineDiff(
                    form=form, line=name, as_filed=self.amount(node), recomputed=self.right(node),
                    difference=self.right(node) - self.amount(node),
                    source=found.source if found else self.not_due(node),
                    reasons=reasons, confirm=self.filed.confirm(form, name)))
        return out

    def _reached(self) -> set[str]:
        """The forms whose amounts flow into the main form."""
        todo, seen = [(self.main, n) for n in self.filed.money_lines(self.main)], set()
        while todo:
            node = todo.pop()
            if node in seen:
                continue
            seen.add(node)
            rule = self.rule(node)
            todo += rule.inputs if rule is not None else []
        return {form for form, _ in seen}


def _name(node: _Node) -> dict[str, str]:
    return {"form": node[0], "line": node[1]}


def _papers(refs: Iterable[Ref]) -> dict[str, list[str]]:
    read = [r for r in refs if r.document_id]
    return {"documents": list(dict.fromkeys(r.document_id for r in read)), "boxes": list(dict.fromkeys(r.box for r in read))}


@functools.lru_cache(maxsize=16)
def _deductions(status: str, year: int) -> frozenset[int]:
    """The standard deduction with every number of age and blindness boxes one status can have."""
    most = 2 if status in ("married_filing_jointly", "married_filing_separately") else 1
    return frozenset(calc.standard_deduction(status, year, a, b).amount for a in range(most + 1) for b in range(most + 1))


def _standard_amounts(year: int) -> frozenset[int]:
    return frozenset().union(*(_deductions(status, year) for status in STATUS_OF_BOX.values()))


# ── the form ─────────────────────────────────────────────────────────────────
def _status(facts: CheckupFacts) -> str | None:
    """The residency status the return is made under. A nonresident who makes the First-Year Choice has a dual-status
    year, Form 1040 with a statement (Pub. 519 (2025) pp. 10-11), also while a question of the return is still open, but
    not once the calculator has found that the choice cannot be made."""
    status = facts.residency.status if facts.residency is not None else None
    said = facts.first_year_choice or (facts.facts.answers.get("taxpayer.first_year_choice") if facts.facts else None)
    if status == "nonresident" and said == "make" and not any(
            p.code == "first_year_choice_not_available" for p in facts.problems):
        return "dual_status"
    return status


def _joint(filed: FiledReturn, facts: CheckupFacts) -> residence.JointReturn | None:
    """On what terms a joint Form 1040 was open to this couple. None: another return, or not known."""
    if not filed.ok or filed.form != "1040" or STATUS_OF_BOX.get(filed.filing_status or "") != "married_filing_jointly":
        return None
    return residence.joint_return(facts.residency, facts.spouse, facts.first_year_choice)


def _both_residents(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory) -> bool:
    """Both spouses are treated as residents all year, by the choice of an earlier year or of this return."""
    joint = _joint(filed, facts)
    if facts.choice_continues and (joint is not None or _status(facts) != "resident"):
        return True
    return bool(history.joint_statement) and joint == "needs_choice"


def _not_judged(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory) -> Problem | None:
    """Why the return is not worked again although its own facts would allow it."""
    if _both_residents(filed, facts, history):
        return Problem(code="section_6013_election_not_covered", kind="out_of_scope")
    if facts.residency is not None and history.joint_statement is None and _joint(filed, facts) == "needs_choice":
        return Problem(code="joint_statement_unknown", kind="missing")
    return None


def _india_standard(computed: ComputedReturn | None) -> bool:
    """The new Form 1040-NR has the standard deduction, which only the treaty with India gives to a nonresident."""
    line = computed.forms["f1040nr"].get("12") if computed is not None and computed.form == "1040-NR" else None
    return line is not None and line.source.op == "standard_deduction"


def _form_check(filed: FiledReturn, lines: _Filed, facts: CheckupFacts, history: FilingHistory,
                computed: ComputedReturn | None) -> FormCheck:
    residency, form = facts.residency, filed.form if filed.ok else None
    was = STATUS_OF_BOX.get(filed.filing_status or "") if filed.ok else None
    is_ = facts.facts.filing_status if facts.facts is not None else None
    joint = _joint(filed, facts)
    if (stopped := _not_judged(filed, facts, history)) is not None:
        unknown = stopped.code == "joint_statement_unknown"
        return FormCheck(code="joint_statement_unknown" if unknown else "joint_choice_not_covered", filed=form, expected=None,
                         filed_status=was, statement=joint == "needs_choice" and not facts.choice_continues,
                         citations=[_CITE_JOINT])
    if residency is None:
        return FormCheck(code="residency_not_settled", filed=form, expected=None, filed_status=was, expected_status=is_,
                         problems=facts.residency_problems or facts.problems)
    status, met_on = _status(facts), residency.next_year_test_met_on
    expected = "1040-NR" if status == "nonresident" else "1040"
    conditions: list[str] = []  # the weightiest first
    cites = [_CITE_FORM]
    if joint in ("needs_choice", "not_open"):
        conditions.append("joint_return_without_statement" if joint == "needs_choice" else "joint_return_of_two_nonresidents")
        cites.append(_CITE_JOINT)
    # With the First-Year Choice, Form 1040 would be the form: made, or open and neither made nor turned down.
    open_ = ((residency.result or {}).get("first_year_choice") or {}).get("available") and facts.first_year_choice is None
    if form == "1040" and residency.status == "nonresident" and (status == "dual_status" or open_):
        early = met_on is not None and history.filed_on is not None and history.filed_on < met_on
        if early or open_:
            conditions.append("first_year_choice_too_early" if early else "first_year_choice_not_recorded")
            cites.append(_CITE_CHOICE)
    deduction = lines.get("f1040", "12e")
    if form == "1040" and expected == "1040-NR" and not _india_standard(computed) and (
            deduction is None or deduction not in (0, lines.get("sched_a", "17"))):
        conditions.append("no_standard_deduction_nonresident")
        cites.append(_CITE_STANDARD)
    if None not in (was, is_) and was != is_:
        conditions.append("other_filing_status")
    code = ("filed_form_unknown" if form is None else "other_form" if form != expected else
            "dual_status_statement" if status == "dual_status" else "same_form")
    return FormCheck(code=code, filed=form, expected=expected, residency=status, filed_status=was, expected_status=is_,
                     conditions=conditions, statement=joint == "needs_choice", citations=cites,
                     test_met_on=met_on if "first_year_choice_too_early" in conditions else None)


# ── the documents ────────────────────────────────────────────────────────────
# Form 1042-S (2025), box 1: the income codes with one place on the return whoever received them.
_DIVIDEND_CODES = frozenset({"06", "07", "08", "34", "40", "52", "53", "56"})
_INTEREST_CODES = frozenset({"01", "02", "04", "05", "30", "31", "33", "51", "54"})
_EXEMPT_BY_TREATY = "04"            # box 3a
_NOT_EXEMPT = frozenset({"", "00"})
# Kinds with no line of their own here and nothing a return would leave out.
_SILENT_KINDS = frozenset({"paystub", "1095-B", "1095-C"})
_WITHHELD_1099 = {"SSA-1099": "6"}  # box 4 on every other Form 1099
_OTHER_BOXES = {
    "wages": (("3",), ("5",), ("16",)),
    "withheld_w2": (("17",), ("4",), ("6",), ("4", "6"), ("2", "17"), ("2", "4"), ("2", "6"), ("2", "4", "6"),
                    ("2", "4", "6", "17")),
}


class _Row:
    """One comparison: lines (added, or taken off) against boxes."""

    def __init__(self, check: str, lines: Iterable[_Node], less: Iterable[_Node] = ()):
        self.check, self.lines, self.less = check, list(lines), list(less)
        self.boxes: list[tuple[FactDocument, str, Decimal]] = []
        self.blank: list[tuple[FactDocument, str]] = []
        self.missing: list[tuple[FactDocument, str]] = []

    def add(self, document: FactDocument, box: str) -> None:
        amount = money(document, box)
        if amount is not None:
            self.boxes.append((document, box, amount))
        elif any(b.key == box and b.required for b in DOC_SPECS[document.kind].boxes):
            self.missing.append((document, box))
        else:
            self.blank.append((document, box))


def _code(document: FactDocument, box: str) -> str:
    raw = document.boxes.get(box)
    text = raw.strip() if isinstance(raw, str) else ""
    return text.zfill(2) if text.isdigit() else text


def _document_checks(filed: _Filed, form: str, status: FilingStatus | None, facts: CheckupFacts, split: bool,
                     unable: _Unables) -> list[DocumentCheck]:
    main, nonresident = _MAIN[form], form == "1040-NR"
    nec = [("sched_nec", f"{row}.{column}") for row in ("1a", "1b", "1c") for column in "abcde"]
    nec_interest = [("sched_nec", f"{row}.{column}") for row in ("2a", "2b", "2c") for column in "abcde"]
    rows = {
        "wages": _Row("wages", [(main, "1a"), (main, "1k")] if nonresident else [(main, "1a")]),
        "tax_exempt_interest": _Row("tax_exempt_interest", [(main, "2a")]),
        "interest": _Row("interest", [(main, "2b"), *(nec_interest if nonresident else ())]),
        "qualified_dividends": _Row("qualified_dividends", [(main, "3a")]),
        "dividends": _Row("dividends", [(main, "3b"), *(nec if nonresident else ())]),
        "withheld_w2": _Row("withheld_w2", [(main, "25a")]),
        "withheld_1099": _Row("withheld_1099", [(main, "25b")]),
        "withheld_other": _Row("withheld_other", [(main, "25g")]) if nonresident else
        _Row("withheld_other", [(main, "25c")], less=[("f8959", "24")]),
    }
    skip: set[str] = {"tax_exempt_interest", "qualified_dividends"} if nonresident else set()
    if split:  # income of the nonresident part is taxed by its own rules, so a year's total is no measure
        skip |= {"tax_exempt_interest", "interest", "qualified_dividends", "dividends"}
        if any(d.kind in ("1099-INT", "1099-DIV", "1042-S") for d in facts.documents):
            unable.say("dual_status_amounts_not_compared")
    joint = status == "married_filing_jointly"
    for d in facts.documents:
        if d.kind in _SILENT_KINDS:
            continue
        if d.owner != "taxpayer" and not joint:
            unable.say("document_owner_not_compared", document_id=d.id)
            continue
        _place(d, rows, skip, nonresident, unable)
    if facts.documents_damaged or any(
            p.code in ("document_missing", "document_not_entered", "document_damaged") for p in facts.problems):
        unable.say("documents_incomplete")
    cite = _CITE_NR if nonresident else _CITE_1040
    out = [_compare(rows[name], filed, facts.documents, cite[name]) for name in DOCUMENT_CHECKS if name not in skip]
    return [c for c in out if c is not None]


def _place(d: FactDocument, rows: dict[str, _Row], skip: set[str], nonresident: bool, unable: _Unables) -> None:
    if d.kind == "W-2":
        if d.boxes.get("13_statutory"):  # Schedule C, not line 1a
            unable.say("statutory_wages_not_compared", document_id=d.id)
        else:
            rows["wages"].add(d, "1")
        rows["withheld_w2"].add(d, "2")
    elif d.kind == "1099-INT":
        rows["withheld_1099"].add(d, "4")
        if nonresident:  # bank interest is not taxed and not reported unless connected with a business
            unable.say("nonresident_interest_not_compared", document_id=d.id)
            skip.add("interest")
        else:
            rows["interest"].add(d, "1")
            rows["interest"].add(d, "3")
            rows["tax_exempt_interest"].add(d, "8")
    elif d.kind == "1099-DIV":
        rows["withheld_1099"].add(d, "4")
        rows["dividends"].add(d, "1a")
        rows["qualified_dividends"].add(d, "1b")
        rows["tax_exempt_interest"].add(d, "12")
    elif d.kind == "1042-S":
        rows["withheld_other"].add(d, "7a")
        code, exempt = _code(d, "1"), _code(d, "3a")
        if exempt == _EXEMPT_BY_TREATY and nonresident:
            rows["wages"].add(d, "2")  # line 1k holds every treaty-exempt amount, wages of a Form W-2 included
        elif exempt in _NOT_EXEMPT and code in _DIVIDEND_CODES:
            rows["dividends"].add(d, "2")
        elif exempt in _NOT_EXEMPT and code in _INTEREST_CODES:
            rows["interest"].add(d, "2")
        else:
            unable.say("income_code_not_compared", document_id=d.id, income_code=code)
    else:
        if d.kind == "W-2G":
            rows["withheld_1099" if nonresident else "withheld_other"].add(d, "4")
        elif "1099" in d.kind:
            box = _WITHHELD_1099.get(d.kind, "4")
            if any(b.key == box for b in DOC_SPECS[d.kind].boxes):
                rows["withheld_1099"].add(d, box)
        unable.say("document_kind_not_compared", document_id=d.id, document_kind=d.kind)


def _compare(row: _Row, filed: _Filed, documents: list[FactDocument], cite: Citation) -> DocumentCheck | None:
    amounts: dict[_Node, int | None] = {n: filed.get(*n) for n in (*row.lines, *row.less)}
    for node in amounts:  # a schedule that was not with the return, when the main form says it carries nothing
        carried = {"sched_nec": ("f1040nr", "23a")}.get(node[0])
        if amounts[node] is None and node[0] not in filed.forms and carried and filed.get(*carried) == 0:
            amounts[node] = 0
    main = [n for n in row.lines if n[0] != "sched_nec"]
    if row.less and amounts[row.less[0]] is None and "f8959" not in filed.forms:
        # Form 8959 was not given: line 25c can only be seen to be too small
        total = sum((a for _, _, a in row.boxes), Decimal(0))
        if (amounts[main[0]] or 0) <= total:
            amounts[row.less[0]] = 0
    given = [a for a in amounts.values() if a]
    if not row.boxes and not row.missing and not given:
        return None
    shown = [n for n in row.lines if n[0] != "sched_nec" or amounts[n]]  # of Schedule NEC's cells, the filled ones
    base: dict[str, Any] = {
        "check": row.check, "citations": [cite], "lines": [Ref(form=f, line=n) for f, n in [*shown, *row.less]],
        "boxes": [Ref(document_id=d.id, box=b) for d, b, _ in row.boxes],
        "not_entered": [Ref(document_id=d.id, box=b) for d, b in row.blank],
        "confirm": any(filed.confirm(f, n) for f, n in amounts),
    }
    total = sum((a for _, _, a in row.boxes), Decimal(0))
    unread = [n for n, a in amounts.items() if a is None]
    as_filed = None if unread else sum(amounts[n] or 0 for n in row.lines) - sum(amounts[n] or 0 for n in row.less)
    if row.missing:
        d, name = row.missing[0]
        return DocumentCheck(**base, code="document_box_missing", params={"document_id": d.id, "box": name}, as_filed=as_filed)
    if unread:
        return DocumentCheck(**base, code="line_not_read", params={"lines": [_name(n) for n in unread]}, documents=total)
    difference = total - as_filed
    slack = Decimal(max(1, len(row.boxes), len(given))) / 2  # each amount may have been rounded by itself
    code = "matches" if abs(difference) <= slack else "return_lower" if difference > 0 else "return_higher"
    hints = [] if code == "matches" else _hints(row, documents, Decimal(as_filed), total, slack)
    return DocumentCheck(**base, code=code, as_filed=as_filed, documents=total, difference=difference, hints=hints)


def _hints(row: _Row, documents: list[FactDocument], as_filed: Decimal, total: Decimal, slack: Decimal) -> list[Hint]:
    """What would explain the difference to the dollar. Each is a possibility, so all that fit are named."""
    if not row.boxes:
        return [Hint(code="no_document_entered")]
    if as_filed == 0:  # nothing on the line: that is the whole of it
        return []
    out = []
    each: dict[str, Decimal] = {}
    for d, _, amount in row.boxes:
        each[d.id] = each.get(d.id, Decimal(0)) + amount
    for code, sign in (("one_document_left_out", -1), ("one_document_twice", 1)):
        fits = [i for i, a in each.items() if a and abs(total + sign * a - as_filed) <= slack]
        if fits:
            out.append(Hint(code=code, params={"documents": fits}))
    used = {d.id for d, _, _ in row.boxes}
    for boxes in _OTHER_BOXES.get(row.check, ()):
        other = [money(d, b) for d in documents if d.id in used and d.kind == "W-2" for b in boxes]
        if any(other) and None not in other and abs(sum(other, Decimal(0)) - as_filed) <= slack:
            out.append(Hint(code="other_box_used", params={"boxes": list(boxes)}))
    return out


# ── Social Security and Medicare tax ─────────────────────────────────────────
def _days(start: date, end: date | None, year: int) -> set[int]:
    first, last = date(year, 1, 1), date(year, 12, 31)
    return set(range(max(start, first).toordinal(), min(end or last, last).toordinal() + 1))


def _spans(days: set[int], name: str) -> list[Period]:
    out: list[Period] = []
    for day in sorted(days):
        when = date.fromordinal(day)
        if out and out[-1].end == when - timedelta(days=1):
            out[-1].end = when
        else:
            out.append(Period(start=when, end=when, name=name))
    return out


def _fica(facts: CheckupFacts, history: FilingHistory, on_return: bool, unable: _Unables) -> FicaCheck:
    """Boxes 4 and 6 against the visa timeline. The exemption is a nonresident's, for the own F, J, M or Q status. Empty
    boxes show no tax held back, which is how the Form W-2 of someone who owes none looks."""
    out = FicaCheck()
    w2s = [d for d in facts.documents if d.kind == "W-2"]
    residency, year = facts.residency, facts.year
    if not w2s or residency is not None and residency.citizen:
        return out
    if residency is None or (residency.result is not None and residency.result.get("definitive") is False) or (
            residency.status == "dual_status" and residency.starting_date is None):
        if any(money(d, b) for d in w2s for b in ("4", "6")):
            unable.say("fica_not_settled")
        return out
    whole = _days(date(year, 1, 1), None, year)
    nonresident = {"nonresident": whole, "resident": set()}.get(residency.status)
    if nonresident is None:
        nonresident = {d for d in whole if d < residency.starting_date.toordinal()}
    held: dict[str, set[int]] = {}
    own, family, visit = set(), set(), set()
    for p in facts.statuses:
        days = _days(p.start, p.end, year)
        if fica_principal_status(p.name):
            held.setdefault(p.name, set()).update(days & nonresident)
            own |= days
        elif calc.FICA_DEPENDANT_STATUS_RE.match(p.name.strip().upper()):
            family |= days
        elif calc._visitor_status(p.name):
            visit |= days
    if not own and not family:  # never a student or exchange visitor this year, nor in the family of one
        return out
    began = min(p.start for p in facts.statuses).toordinal()
    exempt = own & nonresident
    # A visit is no time worked, and neither is the time before the first status. Any other day counts against it.
    idle = (visit & nonresident) | {d for d in whole if d < began}
    for d in w2s:
        taxed = money(d, "4") or money(d, "6")
        if d.owner != "taxpayer":
            if taxed:
                unable.say("fica_spouse_not_checked", document_id=d.id)
            continue
        jobs = [_days(j.start, j.end, year) for j in facts.jobs if d.payer and same_name(j.name) == same_name(d.payer)]
        worked = (set().union(*jobs) if jobs else whole) - idle
        if worked & exempt:
            out.findings.append(_fica_finding(d, worked, exempt, held, history, on_return, year) if taxed else
                                FicaFinding(document_id=d.id, code="nothing_withheld"))
        elif taxed:  # with the status in that time, it is residency that ends the exemption
            code = "resident_not_exempt" if worked & own else "family_not_exempt" if worked & family else "status_not_exempt"
            out.findings.append(FicaFinding(document_id=d.id, code=code, conditions=["other_exemptions_not_checked"]))
    back = [f for f in out.findings if f.code == "withheld_while_exempt"]
    if any(f.amount for f in back):
        out.route = list(FICA_ROUTE)
    elif back:
        out.route = list(FICA_REPAID)
    if out.findings and not any(f.code in ("split_needed", "split_over_boxes", "document_box_missing") for f in out.findings):
        out.amount = sum((f.amount or Decimal(0) for f in back), Decimal(0))
    return out


def _fica_finding(d: FactDocument, worked: set[int], exempt: set[int], held: dict[str, set[int]],
                  history: FilingHistory, on_return: bool, year: int) -> FicaFinding:
    social, medicare = money(d, "4"), money(d, "6")
    mine = worked & exempt
    spans = [span for name, days in held.items() for span in _spans(days & mine, name)]
    base: dict[str, Any] = {"document_id": d.id, "exempt": sorted(spans, key=lambda s: s.start)}
    for box, amount in (("4", social), ("6", medicare)):
        if amount is None:
            return FicaFinding(**base, code="document_box_missing", params={"box": box})
    rule = law(year).tax.employee_social_security
    top = rule.additional_medicare_withholding_threshold
    wages, extra = money(d, "5"), Decimal(0)
    if wages is None and medicare > rule.medicare_rate * top:
        return FicaFinding(**base, code="document_box_missing", params={"box": "5"})
    if wages is not None and wages > top:
        extra = min(medicare, (rule.additional_medicare_withholding_rate * (wages - top)).quantize(Decimal("0.01")))
    conditions = ["work_fits_the_visa"]
    if extra:
        conditions.append("additional_medicare_on_return")
    if on_return:
        conditions.append("excess_social_security_on_return")
    part = history.fica_parts.get(d.id)
    if mine != worked and part is None:
        periods = [{"start": s.start.isoformat(), "end": s.end.isoformat()} for s in _spans(mine, "") if s.end]
        return FicaFinding(**base, code="split_needed", conditions=conditions, at_most=social + medicare - extra,
                           params={"periods": periods})
    if mine != worked:
        if part.social_security > social or part.medicare > medicare - extra:
            return FicaFinding(**base, code="split_over_boxes", at_most=social + medicare - extra)
        social, medicare = part.social_security, part.medicare
    else:
        medicare -= extra
    repaid = history.fica_repaid.get(d.id, Decimal(0))
    return FicaFinding(**base, code="withheld_while_exempt", social_security=social, medicare=medicare, repaid=repaid,
                       additional_medicare=extra or None, conditions=conditions,
                       amount=max(Decimal(0), social + medicare - repaid))


# ── deadlines ────────────────────────────────────────────────────────────────
# Pub. 17 (2025), ch. 1, Filing late: an electronically filed return is on time when "the authorized electronic return
# transmitter postmarks the transmission by the due date", and the IRS says some days later that it was accepted. A filing
# date no further than this behind the due date may be that later day.
_ACCEPTED_AFTER = timedelta(days=5)


def first_payment_day(year: int) -> date:
    """Tax cannot be paid with a return, or after it, before the year is over."""
    return date(year + 1, 1, 1)


def _claimable(deadlines: list[Deadline], history: FilingHistory, year: int, today: date) -> int | None:
    """The most a claim made today can bring back: IRC 6511(b)(2). None: no limit, or the filing date is not known."""
    when = {d.code: d for d in reversed(deadlines)}
    claim, prepaid = when.get("refund_claim"), when.get("refund_claim_prepaid")
    if claim is None or not (claim.passed or prepaid is not None and prepaid.passed):
        return None
    limit = law(year).deadlines.refund_statute_of_limitations
    due = when["return_due"].date

    def counts(paid_on: date) -> bool:
        paid = max(paid_on, due).isoformat()  # tax paid early is paid on the due date: IRC 6513(a)
        if claim.passed:  # (B): the two years before the claim
            return today <= calc._roll_7503(date.fromisoformat(_plus_years(paid, limit.years_from_payment)))
        extension = when["extended_due"].date - due if history.extended else timedelta(0)
        return today <= date.fromisoformat(_plus_years(paid, limit.years_from_filing)) + extension  # (A)

    return sum(p.amount for p in history.payments or () if first_payment_day(year) <= p.paid_on <= today and counts(p.paid_on))


def _deadlines(filed: _Filed, form: str | None, history: FilingHistory, fica: FicaCheck, year: int, today: date,
               unable: _Unables) -> list[Deadline]:
    known = law(year).deadlines
    limit = known.refund_statute_of_limitations
    due = date.fromisoformat(known.filing_due_date)
    cite = known.citation_1040nr if form == "1040-NR" else known.citation
    cite = cite if isinstance(cite, Citation) else Citation.model_validate(cite)
    later = False
    if form == "1040-NR":  # due June 15 without wages that income tax was withheld from (p. 12)
        wages = [filed.get("f1040nr", n) for n in ("1a", "25a")]
        if None in wages and not any(wages):
            unable.say("due_date_depends_on_wages")
        elif not any(wages):
            due, later = date.fromisoformat(known.nonwage_1040nr_due_date), True
    due, extended, _, _ = calc._return_due_date(year, override=due)
    out: list[Deadline] = []

    def add(code: str, when: date, cites: list[Citation], limit: int | None = None, **params: Any) -> None:
        out.append(Deadline(code=code, date=when, passed=today > when, params=params, amount_limit=limit, citations=cites))

    add("return_due", due, [cite])
    add("extended_due", extended, [cite])
    if any(f.code == "split_needed" or f.amount for f in fica.findings):  # nothing is left to claim once it was all repaid
        add("fica_claim", date.fromisoformat(_refund_window_expiry(year, known.filing_due_date, limit.years_from_filing)),
            [_CITE_FICA_WINDOW])
    filed_on = history.filed_on
    if filed_on is None:
        unable.say("filed_date_unknown")
        return out
    if filed_on <= date(year, 12, 31) or filed_on > today:
        unable.say("filed_date_impossible")
        return out
    unable.say("special_claim_periods_not_considered")  # disaster, disability, bad debts, foreign tax credit
    # An early return counts as filed on the due date; one filed under an extension, on the day it came in.
    start = max(filed_on, due)
    claim = calc._roll_7503(date.fromisoformat(_plus_years(start.isoformat(), limit.years_from_filing)))
    if not later and start == due:
        claim = date.fromisoformat(_refund_window_expiry(year, known.filing_due_date, limit.years_from_filing))
    add("refund_claim", claim, [_CITE_WINDOW], counted_from=start.isoformat())
    if due < filed_on <= due + _ACCEPTED_AFTER and not history.extended:
        unable.say("filed_just_after_due", filed_on=filed_on.isoformat(), due=due.isoformat())
    if filed_on > due:
        if history.extended is None:
            unable.say("extension_unknown")
        elif not history.extended or filed_on > extended:
            # IRC 6511(b)(2)(A): only tax paid within 3 years, plus the extension, before the claim comes back, and
            # 6513(b) dates withholding and estimated tax at the due date. Not rolled past a weekend: the safe reading.
            reach = extended if history.extended else due
            prepaid = date.fromisoformat(_plus_years(reach.isoformat(), limit.years_from_filing))
            if prepaid < claim:
                add("refund_claim_prepaid", prepaid, [_CITE_WINDOW])
    paid = []
    for payment in sorted(history.payments or (), key=lambda p: p.paid_on):
        if first_payment_day(year) <= payment.paid_on <= today:
            paid.append(payment)
        else:
            unable.say("payment_date_impossible", paid_on=payment.paid_on.isoformat())
    for payment in paid:
        last = calc._roll_7503(date.fromisoformat(_plus_years(payment.paid_on.isoformat(), limit.years_from_payment)))
        if last > claim and not any(d.code == "refund_claim_payment" and d.date == last for d in out):
            within = sum(p.amount for p in paid if p.paid_on >= payment.paid_on)
            add("refund_claim_payment", last, [_CITE_WINDOW], limit=within, counted_from=payment.paid_on.isoformat())
    return out


# ── the four amounts ─────────────────────────────────────────────────────────
def _outcome(net: int) -> Outcome:
    return Outcome(kind="refund" if net > 0 else "owed" if net < 0 else "even", amount=abs(net))


def _as_filed(filed: _Filed, main: str, unable: _Unables) -> tuple[ReturnTotals | None, list[str]]:
    """Lines 34 to 38. Someone who types one of lines 34 and 37 has the other blank; what is taken so is named."""
    got = {n: filed.get(main, n) for n in ("24", "33", "34", "36", "37", "38")}
    if got["34"] is None and got["37"] is None:
        unable.say("totals_not_read", lines=["34", "37"])
        return None, []
    if (got["34"] is None and not got["37"]) or (got["37"] is None and not got["34"]):
        unable.say("totals_not_read", lines=[n for n in ("34", "37") if got[n] is None])
        return None, []
    blank = [n for n in ("34", "36", "37", "38") if got[n] is None]
    over, owed = got["34"] or 0, got["37"] or 0
    return ReturnTotals(
        total_tax=got["24"], total_payments=got["33"], overpaid=over, applied=got["36"] or 0, owed=owed,
        penalty=got["38"] or 0, outcome=_outcome(over - owed)), blank


def _changed(history: FilingHistory) -> ReturnTotals | None:
    """The return as the IRS or an amendment left it, from its total tax and total payments alone."""
    paper = history.irs_adjusted
    if paper is None or None in (paper.total_tax, paper.total_payments) or (
            history.irs_changed is False and history.amended_before is False):
        return None
    net = paper.total_payments - paper.total_tax
    return ReturnTotals(total_tax=paper.total_tax, total_payments=paper.total_payments, overpaid=max(0, net),
                        owed=max(0, -net), outcome=_outcome(net))


class _Refund(_Model):
    """What became of the refund."""

    kept: int = 0           # lines 36 and 38: the overpayment the original return used itself
    sent: int = 0           # left the IRS: received, or used for another debt
    awaited: int = 0        # not issued yet
    open: str | None = None  # the code of what is not known


def _paid(history: FilingHistory, *kinds: str) -> int:
    return sum(p.amount for p in history.payments or () if p.kind in (kinds or ("with_return", "after_filing")))


def _refund(first: ReturnTotals, changed: ReturnTotals | None, history: FilingHistory) -> _Refund:
    """The refund of the return as filed, or as changed: the IRS can change a return before the refund goes out or after,
    and before or after more tax was paid. Any of these amounts explains itself; another one needs a reason."""
    kept = first.applied + min(first.penalty, max(0, first.overpaid - first.applied))
    usual = [max(0, first.overpaid - kept)]
    if changed is not None:
        net = changed.total_payments - changed.total_tax - kept
        usual += [max(0, net + paid) for paid in (0, _paid(history, "with_return"), _paid(history))]
    received, why = history.refund_received, history.refund_difference
    if received is None:
        return _Refund(kept=kept, open="refund_received_unknown" if any(usual) else None)
    if why == "not_yet_issued" and received < max(usual):
        return _Refund(kept=kept, sent=received, awaited=max(0, usual[-1] - received))
    if why == "treasury_offset" and (larger := {a for a in usual if a > received}):
        if len(larger) > 1:
            return _Refund(kept=kept, open="refund_offset_unclear")
        return _Refund(kept=kept, sent=larger.pop())
    return _Refund(kept=kept, sent=received, open=None if received in usual else "refund_difference_unexplained")


def _bill(changed: ReturnTotals, refund: _Refund, history: FilingHistory) -> Hint | None:
    """Why the outcome on the paper is not its total payments less its total tax: it settles what went back and forth
    before. Form 1040-X lines 16 to 21 print that calculation, and a CP2000 bill works the same way."""
    paper = history.irs_adjusted
    if paper is None or (paper.overpaid is None and paper.owed is None):
        return None
    net, said = changed.overpaid - changed.owed, (paper.overpaid or 0) - (paper.owed or 0)
    back, paid = refund.sent + refund.awaited + refund.kept, _paid(history, "with_return")
    if said == net:
        return None
    if back and said in (net - back, net - back + paid):
        return Hint(code="bill_includes_refund", params={"refund": back})
    if paid and said == net + paid:
        return Hint(code="bill_includes_payments", params={"paid": paid})
    return Hint(code="bill_not_explained")


def _totals(filed: _Filed, form: str | None, computed: ComputedReturn | None, history: FilingHistory,
            claimable: int | None, unable: _Unables) -> Totals:
    out = Totals(refund_received=history.refund_received, citations=[_CITE_CORRECT, _CITE_WINDOW])
    if form is not None:
        out.as_filed, out.assumed_blank = _as_filed(filed, _MAIN[form], unable)
    if history.payments is not None:
        out.paid = _paid(history)
    changed = out.irs_adjusted = _changed(history)
    unknown = changed is None and bool(history.irs_changed or history.amended_before)
    if unknown:
        unable.say("adjusted_figures_missing")
    if computed is not None:
        lines = {n: line.amount for n, line in computed.forms[_MAIN[computed.form]].items()}
        net = lines.get("33", 0) - lines.get("24", 0)
        out.recomputed = ReturnTotals(
            total_tax=lines.get("24", 0), total_payments=lines.get("33", 0), overpaid=max(0, net), owed=max(0, -net),
            outcome=_outcome(net))
    refund = _Refund() if out.as_filed is None else _refund(out.as_filed, changed, history)
    if refund.awaited:
        out.notes.append(Hint(code="refund_not_arrived", params={"amount": refund.awaited}))
    if changed is not None and out.as_filed is not None and refund.open is None and (bill := _bill(changed, refund, history)):
        out.notes.append(bill)
    before = changed or out.as_filed
    if before is None or out.recomputed is None or unknown:
        return out
    net = out.recomputed.overpaid - out.recomputed.owed
    was = before.overpaid - max(0, before.owed - before.penalty)  # "Lines 35a, 36, and 38 must equal line 34"
    out.difference = net - was
    out.code = ("no_difference" if out.difference == 0 else
                "in_your_favour" if out.difference > 0 else "in_the_irs_favour")
    if changed is not None and (changed.total_tax, changed.total_payments) == (
            out.recomputed.total_tax, out.recomputed.total_payments):
        out.notes.append(Hint(code="already_changed_by_irs" if history.irs_changed else "already_amended"))
    if out.difference > 0 and claimable is not None and claimable < out.difference:
        out.notes.append(Hint(code="claim_limited", params={"limit": claimable}) if claimable else Hint(code="claim_time_passed"))
    # Form 1040-X lines 16 to 21: all tax paid, less the refund sent and what the return used itself, against the tax.
    settled = out.as_filed is not None
    if changed is None and None in (history.irs_changed, history.amended_before):
        unable.say("later_changes_unknown")
        settled = False
    if history.payments is None and was - refund.sent - refund.kept < 0:
        unable.say("payment_with_return_unknown")
        settled = False
    if refund.open is not None:
        unable.say(refund.open)
        settled = False
    if settled:
        out.still_open = net + _paid(history) - refund.sent - refund.kept
    return out


# ── the checkup ──────────────────────────────────────────────────────────────
def checkup(filed: FiledReturn, facts: ReturnFacts | CheckupFacts, history: FilingHistory | None = None, *,
            today: date | None = None) -> Checkup:
    """Everything that can be checked. What cannot is in ``unable``, never left out in silence."""
    given, history, today = _given(facts), history or FilingHistory(), today or date.today()
    unable = _Unables()
    year = given.year
    readable = filed.ok and filed.year == year and year in YEARS
    if not filed.ok:
        unable.say("filed_return_not_read", codes=[p.code for p in filed.problems if p.blocking])
    elif not readable:
        unable.say("year_differs")
    elif filed.form is None:
        unable.say("main_form_missing")
    lines = _Filed(filed if readable else FiledReturn(ok=False), year)
    form = filed.form if readable else None
    status = STATUS_OF_BOX.get(filed.filing_status or "") if readable else None
    for key in filed.copies if readable else ():
        unable.say("several_copies", form=key)

    compared = filed if readable else FiledReturn(ok=False)
    computed, problems = None, list(given.problems)
    stopped = _not_judged(compared, given, history)
    if stopped is not None:
        problems = [stopped]
    elif given.facts is not None:
        try:
            computed = compute_return(given.facts)
        except OutOfScope as exc:
            problems = exc.problems
    if computed is None:
        unable.say("not_recomputed")
    if form is not None and status is None:
        unable.say("filing_status_unknown")

    checks: list[DocumentCheck] = []
    if form is not None:
        split = _status(given) == "dual_status" and not _both_residents(compared, given, history)
        checks = _document_checks(lines, form, status or (given.facts.filing_status if given.facts else None), given, split, unable)
    diffs: list[LineDiff] = []
    if computed is not None and form is not None:
        if computed.form != form:
            unable.say("other_form_not_compared")
        else:
            diffs = _Trace(lines, computed, status, checks, given.facts, _status(given) == "dual_status").diffs(unable)
    on_return = bool(lines.get("sched_3", "11"))
    arithmetic, checked = _arithmetic(lines)
    fica = _fica(given, history, on_return, unable) if year in YEARS else FicaCheck()
    deadlines = _deadlines(lines, form, history, fica, year, today, unable) if year in YEARS else []
    claimable = _claimable(deadlines, history, year, today) if year in YEARS else None
    totals = _totals(lines, form, computed, history, claimable, unable)
    rest = totals.difference if totals.still_open is None else totals.still_open
    if rest is not None and rest < 0:
        totals.direction = "pay"
    elif rest and totals.code == "in_your_favour" and claimable != 0:
        totals.direction = "claim"
    if totals.direction == "pay" and (due := next((d for d in deadlines if d.code == "return_due"), None)) is not None:
        deadlines.insert(deadlines.index(due) + 1, due.model_copy(update={"code": "interest_from", "citations": [_CITE_INTEREST]}))
    return Checkup(
        year=year, form_check=_form_check(compared, lines, given, history, computed), document_checks=checks,
        arithmetic=arithmetic, arithmetic_checked=checked, line_diffs=diffs, fica=fica,
        deadlines=deadlines, totals=totals, computed=computed,
        problems=problems if computed is None else [], unable=list(unable), residency=given.residency)


# ── an amendment, if the person wants one ────────────────────────────────────
# Form 1040 lines that reach Form 1040-X or decide its lines 16 and 18; the rest of the return is not needed.
_X_LINES = {
    "f1040": ("11a", "12e", "13a", "13b", "15", "16", "17", "18", "21", "22", "23", "24", "25d", "26", "27a", "28", "29",
              "30", "31", "32", "33", "34", "35a", "36", "37", "38"),
    "f1040nr": ("11a", "14", "15", "16", "21", "23a", "23b", "23c", "24", "25d", "25e", "25f", "25g", "26", "32", "33",
                "34", "35a", "36", "37", "38"),
}
_S3_LINES = ("9", "10", "11", "12", "14", "15")


def amendment_draft(result: Checkup, filed: FiledReturn, history: FilingHistory | None = None) -> AmendmentDraft:
    """The checkup's figures on Form 1040-X, or through the paper procedure of Form 1040-NR. The person asks for it:
    a difference alone never leads here."""
    history, out, missing = history or FilingHistory(), AmendmentDraft(), _Unables()
    computed = result.computed
    if not filed.ok or filed.form is None or filed.year != result.year:
        missing.say("filed_return_not_read")
    if computed is None:
        missing.say("not_recomputed")
    if missing:
        out.missing = list(missing)
        return out
    out.op = "form_1040x" if filed.form == computed.form == "1040" else "amend_1040nr"
    out.form, out.switch = computed.form, filed.form != computed.form
    if any(n.code.startswith("already_") for n in result.totals.notes):  # its totals are the ones worked out here
        out.missing = [Unable(code="already_changed")]
        return out
    residency = result.residency
    if result.form_check.residency == "dual_status":  # by the days or by the First-Year Choice
        missing.say("dual_status_not_covered")
    if filed.filing_status not in STATUS_OF_BOX:
        missing.say("filing_status_unknown")
    if not out.switch and not result.line_diffs and STATUS_OF_BOX.get(filed.filing_status or "") == computed.filing_status:
        missing.say("nothing_to_correct")
    if history.amended_before is None:
        missing.say("amended_before_unknown")
    if history.irs_changed is None:
        missing.say("irs_change_unknown")
    adjusted = bool(history.amended_before or history.irs_changed)
    columns = history.irs_adjusted.columns if history.irs_adjusted else None
    if adjusted and out.op == "amend_1040nr":
        missing.say("adjusted_return_not_covered")
    elif adjusted and columns is None:
        missing.say("adjusted_columns_missing")
    if out.switch and (residency is None or residency.result is None):
        missing.say("residency_result_missing")
    was, is_ = STATUS_OF_BOX.get(filed.filing_status or ""), computed.filing_status
    if was == "married_filing_jointly" and is_ != was:
        closed = {"joint_return_without_statement", "joint_return_of_two_nonresidents"} & set(result.form_check.conditions)
        missing.say("joint_return_not_open" if closed else "joint_to_separate_not_covered")
    to_joint = was is not None and was != is_ == "married_filing_jointly"
    if to_joint and history.spouse_filed is None:
        missing.say("spouse_return_unknown")

    lines, main = _Filed(filed, result.year), _MAIN[filed.form]
    original = _original(lines, main, _X_LINES[main], missing)
    if out.switch and main == "f1040":  # stands beside line 14 of Form 1040-NR; nobody is asked for a printed sum
        original["14"] = sum(original.get(n, 0) for n in ("12e", "13a", "13b"))
    third = _original(lines, "sched_3", _S3_LINES, missing) if main == "f1040" and original.get("31") else {}
    for check in result.arithmetic:
        if check.form in (main, "sched_3"):
            missing.say("original_arithmetic", form=check.form, line=check.line)
    corrected = {n: line.amount for n, line in computed.forms[_MAIN[computed.form]].items()}
    applied = original.get("36", 0)
    if applied:  # the election stays (Instructions for Form 1040-X, Line 20, p. 10)
        if applied > corrected.get("34", 0):
            missing.say("applied_overpayment_over")
        corrected |= {"36": applied, "35a": corrected.get("34", 0) - applied}
    payments = _payments(original, history, adjusted, missing)
    if adjusted and columns is not None and result.totals.as_filed is not None:
        # Line 18: "Enter the overpayment from your original return", with any more the change brought (p. 10). It is what
        # left the IRS, or will still, whatever the papers say.
        refund = _refund(result.totals.as_filed, _changed(history), history)
        columns = {**columns, "18": refund.sent + refund.awaited + refund.kept}
        if refund.open is not None:
            missing.say(refund.open)
    if missing:
        out.missing = list(missing)
        return out
    dual = {"dual_status": False}
    before = {"form": filed.form, "filing_status": was, "lines": original, **dual}
    after = {"form": computed.form, "filing_status": is_, "lines": corrected, **dual}
    try:
        if out.op == "form_1040x":
            schedule = {n: line.amount for n, line in computed.forms.get("sched_3", {}).items()}
            method = {"tax_table": "Table", "tax_schedule": "TCW"}.get(computed.forms["f1040"]["16"].source.op)
            out.result = form_1040x(
                result.year, {**before, "schedule_3": third}, {**after, "schedule_3": schedule}, payments,
                tax_method=method if original["16"] != corrected["16"] else None, previously_adjusted=columns if adjusted else None,
                previously_amended=bool(history.amended_before), spouse_filed_original=history.spouse_filed if to_joint else None)
        else:
            out.result = amend_1040nr(
                result.year, before, after, payments, residency=residency.result if residency else None,
                india_treaty_standard_deduction=_india_standard(computed),
                original_filed_date=history.filed_on.isoformat() if history.filed_on else None)
    except ValueError as exc:
        out.missing, out.detail = [Unable(code="engine_refused")], str(exc)
    return out


def _original(lines: _Filed, form: str, wanted: tuple[str, ...], missing: _Unables) -> dict[str, int]:
    """The lines as filed. One that is not known, or not confirmed, is asked for; a blank one is left out."""
    out: dict[str, int] = {}
    for name in wanted:
        amount = lines.get(form, name)
        if amount is None:
            missing.say("line_not_given", form=form, line=name)
        elif lines.confirm(form, name):
            missing.say("line_not_confirmed", form=form, line=name)
        else:
            out[name] = amount
    return out


def _payments(original: dict[str, int], history: FilingHistory, adjusted: bool, missing: _Unables) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if original.get("37", 0) > original.get("38", 0) and history.payments is None:
        missing.say("payment_with_return_unknown")
    for payment in history.payments or ():
        key = {"with_return": "paid_with_original", "after_filing": "paid_after_filing"}[payment.kind]
        out[key] = out.get(key, 0) + payment.amount
    if original.get("37") and history.payments is not None:
        out.setdefault("paid_with_original", 0)
    refund = original.get("35a", 0)
    if refund:
        if history.refund_received is None:
            missing.say("refund_received_unknown")
        else:
            out["refund_received"] = history.refund_received
            if adjusted:  # line 18 is as adjusted, and :func:`_refund` has judged the amount
                out["refund_difference"] = "irs_adjustment"
            elif history.refund_received != refund:
                if history.refund_difference is None or history.refund_received > refund:
                    missing.say("refund_difference_unexplained")
                else:
                    out["refund_difference"] = history.refund_difference
    return out
