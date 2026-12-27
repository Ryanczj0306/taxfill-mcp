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

A day depends on facts that can be open (:class:`_Calendar`). It is shown for the reading that makes it earliest, with what
would make it later, and is called over only when it is over in every reading.

Read 2026-12-22: Pub. 17 (2025) p. 18, Amended Returns and Claims for Refund; Instructions for Form 1040-X (Rev.
December 2025) p. 3, When To File; IRC 6511(a) and (b)(2), 6513(a) to (c); Pub. 519 (2025) pp. 61-62; Instructions for
Form 1040 (2025) pp. 23-26 and 39; Instructions for Form 1040-NR (2025) pp. 17, 19 and 22; Form 1042-S (2025).
Read 2026-12-24, for the days: IRC 6072(a) and (c), 6513(b), 7503 and 7508A(a) and (f); 26 CFR 1.6072-1(c), 1.6081-4,
1.6081-5 and 301.7508A-1; Pub. 519 (2025) pp. 48-51; Pub. 54 (12-2025) p. 6; IRM 20.2.5.5, 25.6.1.5 and 25.6.1.8.5."""
from __future__ import annotations

import copy
import functools
import itertools
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core import calc, filed_interest, foreign_papers
from taxfill_core.calc import fica_principal_status, irs_round
from taxfill_core.compute import foreign_interest, joint_choice, nonresident, residence
from taxfill_core.compute.engine import compute_return, law, money, worked_kinds
from taxfill_core.compute.facts import CHOICE, facts_from_workspace, whole_accounts, without_choice
from taxfill_core.compute.household import why_married
from taxfill_core.compute.investments import PAYERS
from taxfill_core.compute.joint_choice import Sent
from taxfill_core.compute.models import (
    STATUS_OF_BOX,
    ComputedReturn,
    FactDocument,
    FilingStatus,
    JointChoice,
    Line,
    OutOfScope,
    Outcome,
    Problem,
    Ref,
    Residency,
    ReturnFacts,
    Source,
)
from taxfill_core.compute.shared import no_state_tax, state_tax_boxes
from taxfill_core.compute.sheet import Sheet
from taxfill_core.compute.w2 import NEW_YORK, WA_CARES, same_name
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.discovery import load_form_pack
from taxfill_core.entered_documents import DOCUMENT_SPECS, EnteredDocumentError, list_documents
from taxfill_core.extract import DOC_SPECS
# Private in core: the last day of a refund claim, with IRC 7503's weekend rule.
from taxfill_core.file_and_pay import _plus_years, _refund_window_anchor, _refund_window_expiry
from taxfill_core.form_1040x import form_1040x
from taxfill_core.form_1040x_nr import amend_1040nr
from taxfill_core.knowledge import Citation
from taxfill_core.presence import counted_to
from taxfill_core.read_return import COUNT_LINES, KEY_LINES, PARENTHESES_LINES, FiledForm, FiledReturn
from taxfill_core.residency_profile import answered
from taxfill_core.schemas.formpack import split_relation_guard
from taxfill_core.schedule_a import salt_limit
from taxfill_core.schedule_b import _OVER as SCHEDULE_B_OVER
from taxfill_core.schemas.profile import Profile
from taxfill_core.verify import evaluate_expression
from taxfill_core.workspace import Workspace

__all__ = [
    "AMENDMENT_CODES", "CHECKUP_PROBLEMS", "CHOICE_CLOSED", "CONNECTION_CODES", "DEADLINE_CODES", "DOCUMENT_CHECKS", "DOCUMENT_CODES", "DOCUMENT_HINTS", "FICA_CODES", "FICA_CONDITIONS",
    "FICA_NOT_CHECKED", "FICA_REPAID", "FICA_ROUTE", "FORM_CODES", "FORM_CONDITIONS", "LATER_CODES", "NOT_COMPARED_CODES", "REASON_CODES", "TOTAL_CODES", "TOTAL_NOTES", "UNABLE_CODES",
    "AmendmentDraft", "ArithmeticCheck", "Checkup", "CheckupFacts", "Deadline", "DocumentCheck", "DueDays", "FicaCheck", "FicaFinding", "FicaPart",
    "FilingHistory", "FormCheck", "IrsAdjusted", "Later", "LineDiff", "NotCompared", "Reason", "ReturnTotals", "TaxPayment", "Totals", "Unable",
    "WithTreaty",
    "amendment_draft", "checkup", "checkup_facts", "claims_on", "due_days", "interest_abroad_in_doubt", "known_facts", "left_after", "return_sent",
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
    "left_before_year_end",     # problems: last_day. A year that residency ends in is not worked here: no form is expected
    "joint_statement_unknown",  # as in CHECKUP_PROBLEMS: no form is expected before that is known
    "joint_choice_not_covered",  # the section 6013 choice makes both residents; such a return is not judged here
})
FORM_CONDITIONS = frozenset({
    "joint_return_without_statement",   # a spouse was no resident all year, and the return had no section 6013 statement
    "joint_choice_closed",              # such a choice was used or ended before, or the spouse died: FormCheck.joint_reasons
    "joint_choice_not_settled",         # it takes a First-Year Choice that was not made in time: joint_choice.REASONS
    "joint_return_of_two_nonresidents",  # neither spouse was a citizen or resident: no choice opens a joint return
    # Form 1040 fits a nonresident only with the First-Year Choice, made on it (residence.choice_sent)
    "first_year_choice_not_recorded",   # nobody has said that this return made it
    "first_year_choice_not_made",       # it was open, and the person says that this return did not make it
    "first_year_choice_too_early",      # sent before the day of FormCheck.test_met_on, which the choice has to wait for
    "first_year_choice_not_open",       # made, and the days do not allow it, or not to this day
    "first_year_choice_day_unknown",    # made: it counts if the return was sent on test_met_on (None: not known) or later
    "no_standard_deduction_nonresident",  # Form 1040 for a nonresident year, and nothing shows that it itemized
    "education_credit_not_open",        # Form 1040 for a nonresident year, with FormCheck.education_credit
    "married_filed_single",             # "Single" is for people who were not married on December 31
    "head_of_household_nonresident",    # not for somebody who was a nonresident at any time of the year
    "other_filing_status",              # than the facts lead to, even where no amount changes
})
# FormCheck.choice_closed: the days that keep the First-Year Choice from somebody who sent Form 1040.
CHOICE_CLOSED = frozenset({
    "days_in_a_row",            # params: days, needed: the longest stay without a break
    "days_to_year_end",         # params: days, needed, window: from the first of 31 days in a row to December 31
    "next_year_test_not_met",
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
    "foreign_pay_on_return",    # params: amount; the line has just this more, the pay for work abroad that was entered as an answer
    "no_document_entered",
})
REASON_CODES = frozenset({
    "follows",                  # caused_by names the causes; params checked false: not worked again from them
    "documents_differ",         # params: documents, boxes
    *DOCUMENT_HINTS,            # beside documents_differ
    "rounding",                 # within the rounding of each document
    "answers_differ",           # params: questions
    "foreign_pay_left_out",     # params: amount, questions; pay for work abroad, which a return by the choice of a couple has too
    "foreign_interest_left_out",    # params: amount, documents; interest of banks abroad that the return does not have
    "same_number_in_dollars",   # params: amount, currency, documents; the return has the foreign number of an entry abroad as dollars
    "half_of_joint_account",    # params: amount, documents; the return has half of the interest of these accounts in both names
    "other_interest_left_out",  # the same of U.S. forms, where interest of banks abroad was entered too
    "not_in_facts",             # an amount on the return that no document and no answer explains
    "not_taxed_here",           # params: documents, boxes; entered income that this form does not tax
    "belongs_on_form",          # params: documents, boxes, form, lines; entered income that goes there instead
    "person_not_counted",       # params: questions; for each dependent who does not count, the answer that decided it
    "state_tax_limit",          # params: limit; Schedule A line 5e (Form 1040-NR: 1b) is the smaller of the line before and that
    "state_tax_limit_old",      # params: limit, old; the return has the limit of the years up to 2024
    "state_tax_limit_reduced",  # params: limit = full - percent of (income - threshold), not below lowest, and with half
                                # (a married person without a joint return) half of that; also over = income - threshold and cut = percent of it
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
    "itemized_over_state_tax_limit",    # params: limit, itemized (with the limit), expected (the standard deduction), and half
    "standard_deduction_larger",    # params: itemized, expected; the return itemizes less than the standard deduction
    "itemized_deduction_larger",    # params: standard, expected; the other way round
    "standard_deduction_differs",
    # Line 12 of Form 1040-NR, for a student from India: Article 21(2) of that treaty gives the standard deduction.
    "treaty_standard_deduction_not_claimed",  # params: answered; the return has it, and nobody claims it here
    "treaty_standard_deduction_not_used",   # params: itemized, expected; the other way round
    "credit_not_claimed",
    "preferential_rates_not_used",  # params: expected, kinds; qualified_dividends or long_term_gain taxed like wages
    # With ``seems`` true in the params, the line itself was not given: another amount is off by just this much.
    "line_left_out",            # params: form, line, amount, and what the amount comes from, as schedule_not_on_return
    "senior_deduction_not_used",    # params: amount, each, people, questions (the birth dates)
    "net_investment_income_tax_missing",  # params: amount, threshold
    # Line 19, or Schedule 8812 line 5. Params: on_return, expected = children x child_amount + others x other_amount - cut
    # (for a high income), at most limit (the tax that is left; None when it does not decide), persons, and used: what the
    # return seems to take for a child instead of child_amount, or None. Higher: with nobody entered here, children is 0.
    "child_credit_lower",
    "child_credit_higher",
    "additional_child_credit_differs",  # line 28, what is paid out of it. Params: on_return, expected, children, used, persons
    "education_credit_not_open",    # params: amount; a year with a nonresident part has none
    # Pay that a treaty exempts, on the lines for it and on line 1a of Form 1040-NR.
    "treaty_amount_not_claimed",    # params: amount, answered; the return has it, and the answer here does not claim it
    "treaty_amount_not_covered",    # params: amount, why (a problem code); no claim for this person is worked here
    "treaty_exemption_not_on_return",  # params: amount; claimed here, and the return does not have it
    "treaty_amount_differs",    # params: expected; both have an amount
    # Schedule NEC. Params: percent (None: another rate), usual, which the new figures use, and kind: dividends, interest,
    # royalties, capital_gains or None.
    "treaty_rate_not_claimed",  # answered too, as above
    "treaty_rate_not_covered",  # nothing is known here about the treaty with that country
    "state_tax_on_exempt_wages",    # params: state_tax, expected, and wages, state_wages: expected = state_tax x wages /
                                # state_wages, or None. The return deducts all of the state tax, the new figures not the part
                                # on wages that a treaty exempts. The instructions give no way to divide it: a reading
    # Shares of an employer. Params: documents, printed (the cost on Form 1099-B), cost (the right one), pay (the part of it that is
    # taxed as pay) and added (the part that is the loss of another sale). The amount is just what it is with the printed cost.
    "share_cost_as_printed",
    # Params: documents, amount (the losses that do not count now) and printed (what box 1g has of them). The amount is just what it is
    # with the wash sales of the broker.
    "wash_sale_not_on_return",
    "share_pay_not_on_return",  # params: amount, documents; Schedule 1 line 8k: pay in shares that no Form W-2 has
    # An entry of Form W-2 that the return deducts and compute/w2.py does not count as state income tax. Params: amount,
    # documents, boxes.
    "not_state_tax",            # also kinds: voluntary_plan, flat_local_tax
    "wa_cares_deducted",        # premiums for WA Cares. No official text says whether they count: a reading
    "new_york_insurance_deducted",  # New York's insurance for disability or family leave. It depends on the insurer, whom the
                                # form does not name: open as well
    "amount_differs",           # params: op
})
# What is open about state tax. Nobody owes a difference that comes from these alone.
_OPEN_KINDS = {WA_CARES: "wa_cares_deducted", NEW_YORK: "new_york_insurance_deducted"}
_OPEN_STATE_TAX = frozenset({"state_tax_on_exempt_wages", *_OPEN_KINDS.values()})
# Lines nobody can work out here. They are carried over from the filed return, so they never differ and cause nothing.
NOT_COMPARED_CODES = frozenset({
    "persons_choice",           # line 36, kept for the next year
    "penalty_not_figured",      # line 38, which the calculator leaves out
})
FICA_CODES = frozenset({
    "withheld_while_exempt",
    "nothing_withheld",         # boxes 4 and 6 are empty or 0, as they should be for the exempt time
    "nothing_withheld_while_exempt",    # by the part the person gave: what boxes 4 and 6 show belongs to the other time
    "nothing_withheld_while_due",       # empty boxes for work these taxes are due on: a question for the employer
    # The same of somebody in student status all that time: pay from the own school is exempt for a resident too, IRC
    # 3121(b)(10). Whether the employer is that school is not known, or Form 1098-T shows it.
    "nothing_withheld_student", "nothing_withheld_at_school",
    "split_needed",             # params: periods; exempt for part of the work: pay statements show the tax of that part
    "split_over_boxes",         # the part given is more than boxes 4 and 6
    "resident_not_exempt",
    "family_not_exempt",        # an F-2, J-2, M-2 or Q-3 family member's own pay is not exempt
    "status_not_exempt",        # no F, J, M or Q period of the person's own in the time worked
    # These three are also the ``because`` of the days in FicaFinding.due.
    "document_box_missing",     # params: box
})
FICA_CONDITIONS = frozenset({
    "work_fits_the_visa",               # "performed to carry out the purpose for which the student was admitted"
    "other_exemptions_not_checked",     # school employment, totalization agreements, H-2A
    "additional_medicare_on_return",    # that part of box 6 comes back on Form 8959, never on Form 843
    "excess_social_security_on_return",  # the return may already take part of box 4 as a credit
    "repaid_more_than_withheld",        # by the person's own entries, so one of them is to be looked at again
})
FICA_NOT_CHECKED = frozenset({  # FicaCheck.code: why there is nothing to look at
    "work_visa",                # params: statuses, all the year's. These taxes are due on such work
    "no_such_visa",             # a citizen, a green card, or another status: the exemption is only for F, J, M and Q
    "no_form_w2",               # none of the person's own is entered
    "residency_not_settled",    # and on F, J, M or Q it decides
})
FICA_ROUTE = ("ask_employer_first", "form_843_with_form_8316")
FICA_REPAID = ("keep_the_letter",)  # instead of the route: all of it came back already
DEADLINE_CODES = frozenset({
    "return_due",
    "extended_due",             # only with an extension
    "filed_on_time",            # params: filed_on; instead of these two, with the last day that was open
    "refund_claim",             # three years from filing. This and the next three only while something can be claimed
    "refund_claim_joint",       # instead of it for a joint return in place of a separate one: three years from the day it was due
    "refund_claim_prepaid",     # a late return: withholding and estimated tax drop out of reach earlier
    "refund_claim_1099",        # a return that was due in June: tax withheld on Forms 1099 still counts as paid in April
    "refund_claim_payment",     # two years from a payment, when that is later; amount_limit
    "fica_claim",
    "interest_from",            # only while tax is open: interest runs from the 15th, also where that was a weekend
})
LATER_CODES = frozenset({       # Deadline.later: what is not known, or no text settles, and would make the day a later one
    "nonresident",              # residency is open, and a nonresident without wages under withholding was due in June
    "wages",                    # a nonresident, and lines 1a and 25a are not known
    "other_form",               # a nonresident without such wages who sent Form 1040. The law ties the day in June to the
                                # person, and no text names the day of a return on the wrong form
    "extension",                # Form 4868
    "abroad",                   # the two months for citizens and residents who live and work abroad
    "abroad_residency",         # lived abroad, and whether the person was a resident is open
    "abroad_left",              # lived abroad and was a resident by days alone: whether that still counts in April of the
                                # next year, after leaving for good, no text says
    "abroad_letter",            # Form 4868, and two more months that the IRS was asked for by letter from abroad
    "form_2350",                # the longer extension for people abroad. Later.until is None: its approval names the day
    "disaster",                 # the IRS gave the place more time. Later.until is None: its notice names the day
    "disaster_payment",         # that notice can be about the return alone, or about the tax due on April 15 as well
    "weekend",                  # the end of the three years for tax withheld or prepaid falls on one. IRC 7503 moves it, and
                                # the IRS says so for a late return, not for an amended one
    "joint_day",                # a joint return in place of a separate one, once April 15 is over: a weekend may move the day, and
                                # a nonresident without wages under withholding was due in June. No text says either of it
    "together",                 # more than one of these is true
})
TOTAL_CODES = frozenset({"no_difference", "in_your_favour", "in_the_irs_favour"})
TOTAL_NOTES = frozenset({
    "refund_not_arrived",       # params: amount, which the return as filed or as changed still brings
    "bill_includes_refund",     # params: refund; why the amount due on that paper is not total tax less total payments
    "bill_includes_payments",   # params: paid; the same, for what was paid before
    "bill_includes_interest",   # params: amount; a letter of the IRS asks for that much more than the tax
    "bill_not_explained",       # nothing that was paid or refunded explains it
    "payment_may_hold_interest",  # params: amount, paid beyond the tax, and nobody said how much of it was interest
    "interest_not_answered",    # params: amount, paid later and counted as tax: more is open if part of it was interest
    "extension_payment_added",  # params: amount, paid with Form 4868 and missing from the typed total payments
    "extension_payment_counted_once",  # params: amount, paid with Form 4868 and entered once more among the payments
    "irs_sent_too_much",        # params: amount: of what goes back, the IRS sent that much more than the return asked for
    "other_rate_used",          # params: on_return, expected: interest from abroad by the return, and by the yearly average rate; the first is kept
    "already_changed_by_irs",   # the IRS has made the change: its total tax and total payments are the recomputed ones
    "already_amended",          # the same, by the person's own Form 1040-X
    "claim_time_passed",        # the difference is in the person's favour, and no claim can bring it back any more
    "claim_limited",            # params: limit, the most a claim can still bring back, and less than there is
    "claim_may_be_late",        # by the earliest of the days it could bring back less than that, and not by every one
    "treaty_claim_left_out",    # the return uses a tax treaty, the new figures do not, and nobody has decided about it
    "only_a_reading",           # all of the difference comes from _OPEN_STATE_TAX: nobody owes it for sure
    # The new figures and the return are not of the same people. That is a comparison, and nobody owes or gets the rest of it.
    "separate_beside_joint",    # one person's, and the return was a couple's
    "spouse_return_left_out",   # a couple's, and the other spouse sent a return too, whose amounts are not here
})
# Totals.connection: a sentence for each thing that went back and forth, then one for what the new figures make of it.
CONNECTION_CODES = frozenset({
    "received", "used_for_debt", "on_its_way",  # params: amount, of the refund
    "paid",                     # params: amount, without interest and penalties
    "refund_less",              # params: refund by the new figures, amount that goes back
    "refund_more",              # params: refund by the new figures, amount that comes to the person
    "owed_less",                # params: owed by the new figures, amount that comes back
    "owed_more",                # params: owed by the new figures, amount still to be paid
    "nothing_moves",            # what was paid and refunded is what the new figures ask for
    "irs_bill_not_owed",        # params: bill, which the IRS asks for and nobody has paid; amount, of that not owed by the
                                # new figures. It asks until it is answered. Last, beside another one if money moves too
    # nothing was paid or refunded yet:
    "new_refund",               # params: refund
    "lowers_what_is_owed", "raises_what_is_owed",  # params: before, after
})
UNABLE_CODES = frozenset({
    "filed_return_not_read",            # params: codes
    "main_form_missing",
    "year_differs",
    "not_recomputed",                   # Checkup.problems says why
    "other_form_not_compared",          # line by line: the recomputation is on the other form
    "form_not_given",                   # params: form; not entered, and the return has an amount from it or can have one
    "statement_not_compared",           # the Form 1040-NR of a split year, a statement, was not among them
    "form_not_recomputed",              # params: form; filed, and not in the recomputation
    "several_copies",                   # params: form
    "documents_incomplete",             # a document is missing, not entered or damaged
    "document_kind_not_compared",       # params: document_id, document_kind, and waits: True where only the recomputation is missing
    "document_line_not_read",           # params: check, lines; documents were entered for them, and nobody typed the lines
    "scholarship_above_tuition",        # params: document_id, amount: box 5 of Form 1098-T is so much more than box 1. What
                                        # paid for living costs is income, and the return shows none
    "income_code_not_compared",         # params: document_id, income_code
    "statutory_wages_not_compared",     # params: document_id
    "nonresident_interest_not_compared",  # params: document_id
    "dual_status_amounts_not_compared",
    "document_owner_not_compared",      # params: document_id
    "filing_status_unknown",
    "fica_not_settled",                 # residency is open
    "fica_spouse_not_checked",          # params: document_id
    "filed_date_unknown", "filed_date_impossible", "due_date_depends_on_wages",
    # A return sent after its last day by what is known: what else can have given it more time.
    "extension_unknown", "abroad_unknown", "disaster_unknown",
    "abroad_not_counted",               # the person lived abroad and was a nonresident: no two months more
    "filed_just_after_due",             # params: filed_on, due; the day it was sent counts, not the day it was accepted
    "first_year_choice_late",           # params: filed_on, due; the choice was made on a return sent after its last day
    "first_year_choice_may_be_late",    # the same, and one of those that are open could still have given it more time
    "totals_not_read",                  # params: lines
    "payment_with_return_unknown", "refund_received_unknown", "refund_difference_unexplained",
    "refund_offset_unclear",            # part went to another debt, and the refund was changed too: of which amount?
    "payment_date_impossible",          # params: paid_on
    "adjusted_figures_missing",         # total tax and total payments after the change
    "later_changes_unknown",            # whether the IRS or an amendment changed the return since
    "spouse_return_unknown",            # the new figures are a couple's: whether the other spouse sent a return too
})
AMENDMENT_CODES = frozenset({
    "filed_return_not_read", "not_recomputed", "nothing_to_correct", "dual_status_not_covered", "filing_status_unknown",
    "return_not_covered",               # not_recomputed for good: the calculator does not work out this return
    "line_not_given",                   # params: form, line
    "line_not_confirmed",               # params: form, line
    "original_arithmetic",              # params: form, line
    "interest_in_full_unknown",         # a mistake and another exchange rate would explain line 2b alike
    "form_8938_unknown",                # whether that form was with the return, where it was due and interest from abroad is missing
    "abroad_before_unknown",
    "abroad_before_not_covered",        # params: said; earlier years, or a letter: which procedure fits is not decided here
    "form_8938_left_out",               # params: said; that form was due as well, and by the answer it was not with the return
    "amended_before_unknown", "irs_change_unknown", "adjusted_columns_missing", "adjusted_return_not_covered",
    "already_changed",                  # by the IRS or an amendment, to the very totals worked out here
    "joint_to_separate_not_covered",
    "joint_return_not_open",            # the joint return as filed was not open to the couple (FormCheck.conditions)
    "spouse_return_unknown", "payment_with_return_unknown", "refund_received_unknown", "refund_difference_unexplained",
    "refund_offset_unclear",
    "payment_interest_unknown",         # params: amount, as in those two TOTAL_NOTES: line 16 takes tax alone
    "applied_overpayment_over",         # the amount applied to next year is more than the corrected overpayment
    "extension_payment_differs",        # params: on_return, expected; line 16 of Form 1040-X takes what was paid with Form
                                        # 4868, and whether the IRS has counted it is on the person's account there
    "treaty_claim_left_out",            # as in TOTAL_NOTES: a draft would give the claim up
    "only_a_reading",                   # as in TOTAL_NOTES
    "spouse_return_left_out",           # as in TOTAL_NOTES: column B of Form 1040-X takes the amounts of both returns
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
    source="IRS Pub. 519 (2025), ch. 8, Social Security and Medicare Taxes, Students and Exchange Visitors and Refund of Taxes "
           "Withheld in Error, pp. 60-62; "
           "IRC 3121(b)(10) and (19)", url=_P519)
_CITE_STANDARD = Citation(
    source='IRS Pub. 519 (2025), ch. 6, Restrictions for Dual-Status Taxpayers: "You cannot use the standard deduction allowed '
           'on Form 1040 or 1040-SR", and ch. 5, Standard Deduction', url=_P519)
_CITE_CHOICE = Citation(
    source='IRS Pub. 519 (2025), ch. 1, First-Year Choice: "You cannot file Form 1040 or 1040-SR or the statement until you '
           'meet the substantial presence test for 2026"', url=_P519)
_CITE_JOINT_LATER = Citation(
    source='IRS Pub. 519 (2025), ch. 1, Amended return, pp. 12 and 13: "You must generally file the amended joint return within 3 years '
           'from the date you filed your original U.S. income tax return or 2 years from the date you paid your income tax for '
           'that year, whichever is later"', url=_P519)
_CITE_EDUCATION = Citation(
    source='Instructions for Form 1040-NR (2025), Schedule 3, Line 3, p. 37: "Persons filing Form 1040-NR cannot claim education '
           'credits"', url=_I1040NR)
_CITE_SINGLE = Citation(
    source='Instructions for Form 1040 (2025), Filing Status, Single, p. 13: what has to be true "on December 31, 2025"; IRS Pub. '
           '501 (2025), Marital Status', url=_I1040)
_CITE_HOUSEHOLD = Citation(
    source='IRS Pub. 519 (2025), ch. 5, Head of household, p. 37: "You cannot file as head of household if you are a nonresident '
           'alien at any time during the tax year"', url=_P519)
_CITE_JUNE = Citation(
    source='IRC 6072(c) and 26 CFR 1.6072-1(c): June 15 for "nonresident alien individuals (other than those whose wages are '
           'subject to withholding under chapter 24)"; Instructions for Form 1040-NR (2025), When To File, p. 12; IRS Pub. 519 '
           '(2025), ch. 7, pp. 48-51', url="https://uscode.house.gov/us/usc/t26/s6072/")
_CITE_ABROAD = Citation(
    source='26 CFR 1.6081-5, two more months abroad: for "United States citizens or residents whose tax homes and abodes, in a real '
           'and substantial sense, are outside the United States and Puerto Rico", with a statement attached to the return ((a)(5) '
           'and (b)); IRS Pub. 54 (12-2025), ch. 1, p. 6: "If you file a joint return, either you or your spouse can qualify"',
    url="https://www.ecfr.gov/current/title-26/section-1.6081-5")
_CITE_ABROAD_LONGER = Citation(
    source='IRS Pub. 54 (12-2025), ch. 1, p. 6: "In addition to the 6-month extension, taxpayers who are out of the country can '
           'request a discretionary 2-month additional extension of time to file their income tax return (to December 15 for '
           'calendar-year taxpayers)", by letter, and "Extension of time to meet residency tests", with Form 2350; IRC 6081(a)',
    url="https://www.irs.gov/pub/irs-prior/p54--2025.pdf")
# IRC 7508A(f) is for claims made after December 26, 2025, which is every claim still to come. Before, a postponement did not
# move the look-back (26 CFR 301.7508A-1(b)(4)) but for 2019 and 2020 (Notice 2023-21, which _refund_window_anchor has).
_CITE_DISASTER = Citation(
    source="IRS, Tax relief in disaster situations: the places and the new days; IRC 7508A(a) and (f), as added by Public Law "
           '119-64, section 2(a): the time is "treated as an extension of time for filing" for the limit on a refund',
    url="https://www.irs.gov/newsroom/tax-relief-in-disaster-situations")
_CITE_1099 = Citation(
    source='IRC 6513(b)(1): tax withheld under chapter 24, backup withholding among it (section 3406), counts as paid "on the 15th '
           'day of the fourth month following the close of his taxable year"; IRC 6511(b)(2)(A)',
    url="https://uscode.house.gov/us/usc/t26/s6513/")
_CITE_WEEKEND = Citation(
    source='IRC 7503; IRM 25.6.1.8.5, on a late return: "A postmark date is extended to the next business day if the normal RSED '
           'falls on a weekend or holiday"', url="https://www.irs.gov/irm/part25/irm_25-006-001r")
_CITE_INTEREST = Citation(
    source='IRS Pub. 17 (2025), ch. 1, p. 16: "Interest is charged on tax you don\'t pay by the due date of your return. '
           'Interest is charged even if you get an extension of time for filing."',
    url="https://www.irs.gov/pub/irs-prior/p17--2025.pdf")
_CITE_SENT_TOO_MUCH = Citation(
    source='IRC 6404(e)(2): "The Secretary shall abate the assessment of all interest on any erroneous refund under section 6602 '
           'until the date demand for repayment is made", unless the taxpayer caused it or it is more than $50,000; IRM 20.2.7.7',
    url="https://www.irs.gov/irm/part20/irm_20-002-007r")
_SENT_TOO_MUCH_LIMIT = 50_000
_CITE_CORRECT = Citation(
    source='IRS Pub. 17 (2025), Amended Returns and Claims for Refund, p. 18: "You should correct your return if, after '
           'you have filed it, you find that: 1. You didn\'t report some income, 2. You claimed deductions or credits '
           'you shouldn\'t have claimed, 3. You didn\'t claim deductions or credits you could have claimed, or 4. You '
           'should have claimed a different filing status."',
    url="https://www.irs.gov/pub/irs-prior/p17--2025.pdf")
_CITE_WINDOW = Citation(
    source="Instructions for Form 1040-X (Rev. December 2025), When To File, p. 3; IRC 6511(a) and (b)(2), 6513(a) and "
           "(b), 7503", url="https://www.irs.gov/pub/irs-pdf/i1040x.pdf")
_CITE_JOINT_AFTER = Citation(
    source='IRC 6013(b)(2)(A): no joint return in place of a separate one "after the expiration of 3 years from the last date '
           'prescribed by law for filing the return for such taxable year (determined without regard to any extension of time granted '
           'to either spouse)"; (b)(3)(B) for the claim', url="https://uscode.house.gov/us/usc/t26/s6013/")
_CITE_JOINT_DAY = Citation(
    source='IRC 6072(c): "the 15th day of June" for a nonresident without wages under withholding; 26 CFR 301.7503-1(a): a weekend or a '
           'legal holiday moves "the last day prescribed ... for the performance of any act"',
    url="https://www.ecfr.gov/current/title-26/part-301/section-301.7503-1")
_CITE_NEVER_FILED = Citation(
    source='IRS Pub. 17 (2025), ch. 1, p. 11: "you must generally file within 3 years from the date the return was due (including '
           'extensions) to get that refund"; IRM 25.6.1.8.5: "A postmark date is extended to the next business day if the normal '
           'RSED falls on a weekend or holiday"', url="https://www.irs.gov/pub/irs-prior/p17--2025.pdf")
_CITE_NEXT_DAY = Citation(
    source="Rev. Rul. 2003-41, I.R.B. 2003-17, pp. 814-816, and IR-2022-66: a claim whose own last day is a Saturday, Sunday or "
           "legal holiday is in time on the next business day; a due date that a weekend moved adds no days",
    url="https://www.irs.gov/pub/irs-irbs/irb03-17.pdf")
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
    student: bool = Field(default=False, description="A student's own status, and no practical training.")


class CheckupFacts(_Model):
    """Everything known, whether or not it is enough to compute the return."""

    year: int
    facts: ReturnFacts | None = None
    problems: list[Problem] = Field(default_factory=list, description="Why ``facts`` is None.")
    residency: Residency | None = None
    residency_problems: list[Problem] = Field(default_factory=list)
    documents: list[FactDocument] = Field(default_factory=list)
    documents_damaged: bool = False
    shared_accounts: list[str] = Field(default_factory=list, description="Accounts abroad in both names that count in full on a separate return.")
    statuses: list[Period] = Field(default_factory=list)
    jobs: list[Period] = Field(default_factory=list)
    spouse: Literal["resident", "dual_status", "nonresident"] | None = Field(
        default=None, description="The spouse's own residency, without any choice; None: not married, or not known.")
    spouse_us_person: bool | None = Field(default=None, description="The spouse is a citizen or has a green card. None: not known.")
    choice_continues: bool = Field(
        default=False, description="An earlier year's choice to treat both spouses as residents matters in this year.")
    joint: JointChoice | None = Field(default=None, description="As in FactsResult, after the return that was sent.")
    first_year_choice: Literal["make", "do_not_make"] | None = Field(
        default=None, description="As recorded, as far as the return that was sent leaves it open; also while a question "
                                  "keeps ``facts`` empty.")
    married: bool | None = Field(default=None, description="On December 31, or widowed in the year. None: not answered.")
    choice_sent: residence.FirstYearChoice | None = Field(
        default=None, description="What the return that was sent did about it; None: not known, or no such choice.")
    offered: list[str] = Field(default_factory=list, description="As in FactsResult.")
    open_statuses: list[str] = Field(default_factory=list, description="``statuses`` of FactsResult.")
    status_rests_on: dict[str, list[str]] = Field(default_factory=dict, description="As in FactsResult.")


class TaxPayment(_Model):
    """Money paid to the IRS for the year beside withholding and what the return already counts."""

    kind: Literal["with_return", "after_filing"]
    amount: int = Field(gt=0)
    paid_on: date
    interest: int | None = Field(default=None, ge=0, description="Of that, interest and penalties. The penalty on line 38 "
                                                                 "is known from the return. None: not answered.")

    @property
    def tax(self) -> int:
        return self.amount - (self.interest or 0)


class IrsAdjusted(_Model):
    """The return as the IRS notice, or an earlier amendment, left it. Only total tax and total payments are counted with.
    The amount due on such a paper (line 20 of Form 1040-X, the bill of a CP2000) also takes back the refund that was sent
    before, so it is no balance of the return: it is kept to explain that (:func:`_bill`)."""

    total_tax: int | None = None
    total_payments: int | None = Field(
        default=None, description="Line 33 after the change, without tax paid with the return or later. The payment made "
                                  "with an extension belongs to it; one that is missing is added (:func:`_changed`).")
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
    abroad: bool | None = Field(
        default=None, description="The person, or one of a couple on a joint return, lived and had the main place of work outside "
                                  "the United States and Puerto Rico on April 15: two more months to file, without asking, for a "
                                  "citizen or resident (26 CFR 1.6081-5).")
    disaster: bool | None = Field(
        default=None, description="Because of a disaster, the IRS gave the place where the person lives more time for this return.")
    disaster_until: date | None = Field(default=None, description="The day it gave.")
    payments: list[TaxPayment] | None = None
    refund_received: int | None = Field(default=None, ge=0, description="Without interest; 0 when none came.")
    refund_difference: Literal["treasury_offset", "not_yet_issued"] | None = None
    irs_changed: bool | None = None
    irs_adjusted: IrsAdjusted | None = None
    amended_before: bool | None = None
    abroad_before: Literal["no", "yes", "not_sure"] | None = Field(
        default=None, description="Interest of accounts abroad was left out in an earlier year as a U.S. resident as well, or the "
                                  "IRS has written about them, or it was left out on purpose. Counts where the reason "
                                  "foreign_interest_left_out is there.")
    interest_in_full: bool | None = Field(
        default=None, description="Line 2b had the interest of every bank and form that is entered. Counts where Checkup.other_rate is set.")
    form_8938_sent: Literal["yes", "no", "not_sure"] | None = Field(
        default=None, description="Form 8938 was with the return. Counts where it was due and interest from abroad is in doubt.")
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


class Hint(_Model):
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
    status_answers: list[str] = Field(
        default_factory=list, description="With other_filing_status: the answers that keep out the status on the return.")
    problems: list[Problem] = Field(default_factory=list)
    statement: bool = Field(default=False, description="Whether the section 6013 statement was with the return decides here.")
    test_met_on: date | None = Field(default=None, description="No return with the First-Year Choice before this day.")
    choice_closed: Hint | None = Field(default=None, description="One of CHOICE_CLOSED. Only beside a Form 1040 that a "
                                                                 "nonresident sent.")
    joint_choice_until: date | None = Field(
        default=None, description="With joint_return_without_statement: until then the couple can, in general, still make the "
                                  "choice on an amended joint return. Never moved from a weekend: 26 CFR 301.7503-1(a) may move it, "
                                  "and the earlier day is the safe one. None: the day the return was sent is not known.")
    joint_reasons: list[str] = Field(default_factory=list, description="Why no choice is open: joint_choice.REASONS.")
    by_choice: Literal["g", "h"] | None = Field(
        default=None, description="The new figures treat both as residents all year: IRC 6013(g) or (h).")
    education_credit: int | None = Field(default=None, description="With education_credit_not_open: line 29 of the filed "
                                                                   "Form 1040 and line 3 of its Schedule 3 together.")
    citations: list[Citation] = Field(default_factory=lambda: [_CITE_FORM])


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


class NotCompared(_Model):
    form: str
    line: str
    code: str = Field(description="One of NOT_COMPARED_CODES.")


class FicaFinding(_Model):
    document_id: str
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    exempt: list[Period] = Field(default_factory=list, description="The exempt part of the time worked, by status.")
    due: list[Period] = Field(default_factory=list, description="The rest of it, by status: the taxes are due. Why: "
                                                                "``params.because``.")
    social_security: Decimal | None = None
    medicare: Decimal | None = None
    additional_medicare: Decimal | None = Field(default=None, description="Left out of ``withheld`` and ``amount``.")
    withheld: Decimal | None = Field(default=None, description="In the exempt time, both taxes. None unless code is "
                                                               "withheld_while_exempt.")
    repaid: Decimal = Field(default=Decimal(0), description="By the employer, so far.")
    amount: Decimal | None = Field(default=None, description="Still open: ``withheld`` less ``repaid``.")
    at_most: Decimal | None = Field(default=None, description="Boxes 4 and 6 together, when the part is not known.")
    conditions: list[str] = Field(default_factory=list)


class FicaCheck(_Model):
    """Its own money, outside the income tax difference."""

    code: str | None = Field(default=None, description="Why there is nothing to look at (FICA_NOT_CHECKED).")
    params: dict[str, Any] = Field(default_factory=dict)
    findings: list[FicaFinding] = Field(default_factory=list)
    withheld: Decimal | None = Field(default=None, description="In the exempt time, by all employers. None while a finding is open.")
    repaid: Decimal | None = Field(default=None, description="By the employers, so far. None while a finding is open.")
    amount: Decimal | None = Field(default=None, description="Still open. None while a finding is open.")
    route: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=lambda: [_CITE_FICA])


class Later(_Model):
    why: str = Field(description="One of LATER_CODES.")
    until: date | None = Field(default=None, description="The day then. None: only a paper of the IRS names it (_UNDATED).")


class Deadline(_Model):
    code: str
    date: date  # the earliest that any reading gives: the one to act by
    passed: bool = Field(description="Over in every reading: today, or for the last day of a return that was sent, when it was.")
    unsure: bool = Field(default=False, description="Over by the day shown, and not in every reading.")
    later: list[Later] = Field(default_factory=list, description="What is open and would make it later. Empty once it is over in "
                                                                 "every reading, but for the day that interest runs from.")
    params: dict[str, Any] = Field(default_factory=dict)
    amount_limit: int | None = Field(default=None, description="The most a claim by then can bring back.")
    citations: list[Citation] = Field(default_factory=list)


class ReturnTotals(_Model):
    """Lines 24 and 33 to 38. ``applied`` and ``penalty`` are those of the filed return in each of the three."""

    total_tax: int | None = None
    total_payments: int | None = None
    overpaid: int = 0
    applied: int = Field(default=0, description="Of the overpayment, applied to next year.")
    owed: int = 0
    penalty: int = Field(default=0, description="Estimated tax penalty: inside ``owed``, or taken out of the refund.")
    outcome: Outcome = Field(description="What the person gets or has to pay: line 35a or 37. More applied to next year than "
                                         "is left over is owed too.")


class Totals(_Model):
    """Four separate amounts (ADR-0003). Federal income tax only; no penalty or interest for later.

    ``still_open`` is the outcome of ``recomputed``, plus ``paid``, less ``interest``, ``refund_received`` and
    ``refund_offset``."""

    federal_only: Literal[True] = True
    as_filed: ReturnTotals | None = None
    assumed_blank: list[str] = Field(default_factory=list, description="Lines not given and taken as blank here.")
    irs_adjusted: ReturnTotals | None = None
    recomputed: ReturnTotals | None = None
    paid: int | None = Field(default=None, description="Paid with the return and since.")
    interest: int | None = Field(default=None, description="Of ``paid``, interest and penalties as far as they are known, "
                                                           "without the penalty that is in ``owed``.")
    refund_received: int | None = None
    refund_offset: int = Field(default=0, description="Of the refund, used for another debt.")
    difference: int | None = Field(default=None, description="Recomputed less as filed (or as adjusted); + to you.")
    code: str | None = Field(default=None, description="One of TOTAL_CODES.")
    still_open: int | None = Field(default=None, description="+ further refund, - tax still to pay, after the payments made "
                                                             "and the refund that was sent. One that has not come is in it.")
    direction: Literal["pay", "claim"] | None = Field(
        default=None, description="Which way an amendment would go, by ``difference``: more tax, or money to claim in time. "
                                  "None: neither, or it only lowers tax that was never paid. What is open to pay is "
                                  "``still_open`` alone.")
    connection: list[Hint] = Field(default_factory=list, description="Codes of CONNECTION_CODES, in order: how the amounts "
                                                                     "hang together. Only with a difference.")
    notes: list[Hint] = Field(default_factory=list, description="Codes of TOTAL_NOTES.")
    citations: list[Citation] = Field(default_factory=list)


class WithTreaty(_Model):
    """The same checkup with a claim as the answer to every treaty question that is open (``questions``; "I don't know" is
    open too). Whether the person can claim is theirs to find out."""

    questions: list[str]
    recomputed: ReturnTotals
    difference: int | None = None
    code: str | None = Field(default=None, description="One of TOTAL_CODES.")
    still_open: int | None = None
    fits: bool = Field(default=False, description="Then no line of the return differs: it made this claim, and nothing else is "
                                                  "in question.")


class Checkup(_Model):
    year: int
    form_check: FormCheck
    document_checks: list[DocumentCheck] = Field(default_factory=list)
    arithmetic: list[ArithmeticCheck] = Field(default_factory=list)
    arithmetic_checked: int = Field(default=0, description="Printed calculations whose every line was given.")
    line_diffs: list[LineDiff] = Field(default_factory=list)
    not_compared: list[NotCompared] = Field(default_factory=list, description="Lines with an amount that nobody can judge here.")
    fica: FicaCheck
    deadlines: list[Deadline] = Field(default_factory=list)
    totals: Totals
    other_rate: Literal["used", "asked"] | None = Field(
        default=None, description="Line 2b fits another posted exchange rate than the calculator's. ``used``: the new figures keep it. ``asked``: "
                                  "a mistake would explain the line too, and FilingHistory.interest_in_full decides.")
    abroad_as_filed: bool = Field(default=False, description="The return has the interest of every bank abroad that is entered: by the rows of "
                                                             "its Schedule B, or at another rate.")
    with_treaty: WithTreaty | None = Field(default=None, description="None too while a claim takes answers nobody has given.")
    computed: ComputedReturn | None = Field(default=None, description="With lines 36 and 38 as filed.")
    facts: ReturnFacts | None = Field(
        default=None, exclude=True, repr=False,
        description="What ``computed`` was worked out from, for ``packet``: without a First-Year Choice that the return that "
                    "was sent did not make. In no dump.")
    problems: list[Problem] = Field(default_factory=list, description="Why there is no recomputation.")
    unable: list[Unable] = Field(default_factory=list)
    residency: Residency | None = None


class AmendmentDraft(_Model):
    """Not advice to amend. ``result`` is the calc op's own (Form1040XResult or AmendNRResult), or None with every
    missing fact in ``missing``."""

    op: Literal["form_1040x", "amend_1040nr"] | None = None
    form: Literal["1040", "1040-NR"] | None = Field(default=None, description="The main form of the new figures.")
    switch: bool = Field(default=False, description="Another main form was filed. Both ways go through amend_1040nr.")
    filed_status: FilingStatus | None = None
    expected_status: FilingStatus | None = None
    result: Any = None
    explanation: list[str] = Field(default_factory=list, description="For Part II, in English like the form: why the return "
                                                                     "changes, then the op's explanation_points.")
    further: bool = Field(default=False, description="A refund was paid before, or is on its way: another one is a further one.")
    missing: list[Unable] = Field(default_factory=list)
    blank_fits: bool = Field(default=False, description="The filed return adds up when every line_not_given is blank.")
    detail: str | None = Field(default=None, description="With engine_refused: the op's words, for a log.")


class _Unables(list):
    def say(self, code: str, **params: Any) -> None:
        found = Unable(code=code, params=params)
        if found not in self:
            self.append(found)


# ── the facts of a workspace ─────────────────────────────────────────────────
def _not_this_year(year: int) -> Problem:
    return Problem(code="year_not_covered", params={"year": year}, kind="out_of_scope")


def checkup_facts(ws: Workspace, *, today: date | None = None) -> CheckupFacts:
    """:func:`known_facts` for a check, which only a year with final law and forms has."""
    if ws.year not in RETURN_YEARS:
        return CheckupFacts(year=ws.year, problems=[_not_this_year(ws.year)])
    return known_facts(ws, today=today)


def known_facts(ws: Workspace, *, today: date | None = None) -> CheckupFacts:
    """:func:`facts_from_workspace`, and beside it everything a check or a question can use when the return cannot be computed."""
    today = today or date.today()
    with ws.locked():
        result = facts_from_workspace(ws, today=today, sent=return_sent(ws))
        out = CheckupFacts(year=ws.year, facts=result.facts, problems=result.problems, offered=result.offered,
                           open_statuses=result.statuses, choice_sent=result.first_year_choice, joint=result.joint,
                           status_rests_on=result.status_rests_on)
        if any(p.code in ("year_not_covered", "year_not_over") for p in result.problems):
            return out
        profile = Profile.model_validate(ws.load_profile() or {})
        interview = ws.load_interview() or {}
        out.residency, out.residency_problems, _ = residence.settle(profile, interview, ws.year, counted_to(ws.year, today))
        out.spouse = residence.spouse_residency(profile, interview, ws.year)
        if out.joint is not None and out.joint.sides[1].december_31 is not None:
            out.spouse = out.joint.sides[1].residency.status
        out.spouse_us_person = residence.spouse_us_person(profile, interview, ws.year)
        out.choice_continues = residence.choice_continues(profile, interview, ws.year, out.residency)
        marital = profile.household.marital_status if profile.household is not None else None
        out.married = residence.married_for_year(profile, ws.year) if answered(marital) else None
        said = (interview.get("return_answers") or {}).get(CHOICE)
        out.first_year_choice = residence.choice_left(said if said in ("make", "do_not_make") else None, out.choice_sent)
        try:
            out.documents = [FactDocument(id=d.id, kind=d.kind, owner=d.owner, payer=d.payer, boxes=d.boxes)
                             for d in list_documents(ws)]
        except EnteredDocumentError:
            out.documents_damaged = True
        if out.facts is not None:
            before, out.documents = out.documents, whole_accounts(out.documents, out.facts.filing_status)
            out.shared_accounts = [d.id for d, now in zip(before, out.documents, strict=True) if d.owner != now.owner]
    if profile.immigration is not None:
        out.statuses = [Period(start=p.start, end=p.end, name=p.status, student=nonresident.as_student(p.status.strip().upper())
                               and p.sub_status in (None, "student")) for p in profile.immigration.visa_timeline]
    first = date(ws.year, 1, 1)
    out.jobs = [Period(start=j.start or first, end=j.end, name=j.employer) for j in profile.employment.get(ws.year, ())]
    return out


def return_sent(ws: Workspace) -> Sent | None:
    """The stored return that was sent. A file that cannot be read says nothing here."""
    from taxfill_core.filed_return import as_filed, read_filed  # local: it reads this module

    try:
        data = ws.load_filed() or {}
        form, history = data["filed"]["form"], data.get("history") or {}
        day = history.get("filed_on")
        status = data["filed"].get("filing_status")
        joint = None if status is None else status == _JOINT
        if form not in _MAIN:
            return None
        extended, due, longer = history.get("extended"), None, None
        if history.get("disaster_until") or history.get("abroad"):  # else the usual days
            told = date.fromisoformat(history["disaster_until"]) if history.get("disaster") and history.get("disaster_until") else None
            if told is not None and not postponed_days(ws.year)[0] <= told <= postponed_days(ws.year)[1]:
                told = None
            known = _Reading(extended=bool(extended), disaster=told is not None, postponed=told)
            days, there = _days_of(known, ws.year), _days_of(known._replace(abroad=bool(history.get("abroad"))), ws.year)
            due, longer = days.due, there.extended if extended is not False else there.due if there.due > days.due else None
        return Sent(form, date.fromisoformat(day) if day else None, history.get("joint_statement") if joint else None, extended,
                    joint=joint, spouse_filed=history.get("spouse_filed") if joint is False else None, due=due, longer=longer,
                    wages=_wages(_Filed(as_filed(read_filed(data["filed"], ws.year), ws.year), ws.year), form))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):  # a newer version's file too
        return None


def _as_sent(given: CheckupFacts, filed: FiledReturn, history: FilingHistory) -> CheckupFacts:
    """With the First-Year Choice only where the return that was sent made it, and could."""
    said = given.first_year_choice or (given.facts.answers.get(CHOICE) if given.facts is not None else None)
    if given.facts is not None and given.facts.by_choice is not None:  # joint_choice.settle has looked at the return
        return given
    sent = given.choice_sent or residence.choice_sent(given.residency, said, filed.form if filed.ok else None, history.filed_on)
    facts = given.facts if given.facts is None or sent in (None, "made") else without_choice(given.facts, sent)
    return given.model_copy(update={"facts": facts, "choice_sent": sent, "first_year_choice": residence.choice_left(said, sent)})


def _given(facts: ReturnFacts | CheckupFacts) -> CheckupFacts:
    if isinstance(facts, CheckupFacts):
        return facts
    result = facts.residency.result or {}
    periods = (result.get("inputs") or {}).get("visa_periods") or []
    return CheckupFacts(
        year=facts.year, facts=facts, residency=facts.residency, documents=facts.documents,
        statuses=[Period(start=p["start"], end=p.get("end"), name=p["status"]) for p in periods],
        married=facts.answers.get("taxpayer.married_at_year_end", facts.filing_status.startswith("married") or None),
        first_year_choice=facts.answers.get(CHOICE))


# ── the filed lines ──────────────────────────────────────────────────────────
_MAIN = {"1040": "f1040", "1040-NR": "f1040nr"}
_JOINT = "married_filing_jointly"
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


def _is_cell(node: tuple[str, str]) -> bool:
    """A column of a row or of a part, on Form 8949 or Schedule D."""
    return node[0].startswith("f8949") or node[0] == "sched_d" and "." in node[1]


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
          ("f8959", "7"): "additional_medicare_tax", ("f8960", "17"): "net_investment_income_tax",
          ("f8995", "15"): "business_income_deduction", ("sched_8812", "27"): "additional_child_tax_credit", ("sched_3", "3"): "education_credit",
          ("f8863", "8"): "refundable_education_credit"}
_STATE_TAX = {("sched_a", "5e"): "5d", ("sched_a_nr", "1b"): "1a"}  # after the year's limit, and before it
_TREATY, _RATES, _INDIA = "taxpayer.treaty_exemption", "taxpayer.treaty_investment_rates", "taxpayer.treaty_standard_deduction"
_NEC_CELL = re.compile(r"([123459])[abc]?\.?([a-e])")  # a row of income on Schedule NEC, and the column of its rate
_NEC_KINDS = {"1": "dividends", "2": "interest", "3": "royalties", "4": "royalties", "5": "royalties", "9": "capital_gains"}
_NEC_PERCENT = {"a": 10, "b": 15}
_INTEREST_LINES = frozenset({("sched_b", "2"), ("sched_b", "4")})
_EDUCATION = frozenset({("f1040", "29"), ("sched_3", "3")})


class _Trace:
    """Walks both returns line by line. For every line: the recomputed amount, and the filed one, or where the line was
    not given the amount its own inputs make. A line is a cause when its filed amount is not what its inputs make.
    ``split``: a dual-status year."""

    def __init__(self, filed: _Filed, computed: ComputedReturn, status: FilingStatus | None,
                 checks: list[DocumentCheck], facts: ReturnFacts, split: bool, rows: filed_interest.Rows | None = None, rate_open: bool = False,
                 shared: Iterable[str] = ()):
        self.filed, self.computed, self.status, self.facts, self.split = filed, computed, status, facts, split
        self.checks = {(r.form, r.line): c for c in checks if len(c.lines) == 1 for r in c.lines}
        self.rows = rows  # those of interest on the Schedule B that was sent
        self.rate_open = rate_open  # another exchange rate would explain the interest too, and nobody has said which it is
        self.shared = list(shared)  # accounts abroad in both names, on a separate return
        self.main = _MAIN[computed.form]
        self._rules: dict[_Node, _Rule | None] = {}
        self._amounts: dict[_Node, int] = {}
        self._own: dict[_Node, list[Reason]] = {}
        self._claim: tuple[str, int, str] | None = None
        self._printed: list[tuple[tuple[str, ...], ComputedReturn]] | None = None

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
        if node in _STATE_TAX:
            return _Rule(kind="limit", inputs=[(form, _STATE_TAX[node]), (self.main, "11b")],
                         work=lambda v: min(max(0, v[0]), self._state_tax_limit(v[1])))
        printed = _relation(form, year, name)
        if printed is not None and name not in printed[2]:  # a line in its own relation has a limit, not a calculation
            relation, expr, reads = printed
            return _Rule(kind="relation", inputs=[(form, r) for r in reads], text=relation,
                         work=lambda v: _evaluate(form, year, expr, dict(zip(reads, v))))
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
        if source.op in ("tax_table", "tax_schedule", "capital_gain_worksheet"):
            return _Rule(kind="tax", inputs=inputs, work=lambda v: self._tax(dict(zip(inputs, v)), self.computed.filing_status))
        if source.op == "subtract" and len(inputs) == 2:
            return _Rule(kind="step", inputs=inputs, work=lambda v: v[0] - v[1])
        if source.op in ("smaller_of", "larger_of") and len(inputs) == len(source.inputs) > 1:
            return _Rule(kind="opaque", inputs=inputs, work=min if source.op == "smaller_of" else max)
        if source.op == "credit_limit":  # the tax, less the credits that come first; and no more than the form gives
            def left(v: list[int]) -> int:
                tax = sum(a if f == self.main else -a for (f, _), a in zip(inputs, v) if f != form)
                return max(0, min([tax, *([sum(own)] if (own := [a for (f, _), a in zip(inputs, v) if f == form]) else [])]))
            return _Rule(kind="opaque", inputs=inputs, work=left)
        return _Rule(kind="opaque", inputs=inputs)

    def _limit_status(self) -> str:
        """A married head of household has the limit of a separate return for state taxes: IRC 164(b)(6)."""
        status = self.computed.filing_status
        married = status == "head_of_household" and self.facts.answers.get("taxpayer.married_at_year_end")
        return "married_filing_separately" if married else status

    def _state_tax_limit(self, income: int) -> int:
        return salt_limit(law(self.computed.year).tax.salt_cap, income, self._limit_status())[0]

    def _tax(self, on: Mapping[_Node, int], status: str, *, ordinary: bool = False) -> int:
        """Line 16. ``ordinary``: without the lower rates for qualified dividends and long-term gains."""
        year, income = self.computed.year, max(0, on[self.main, "15"])
        if ordinary or len(on) == 1:
            return calc.tax_from_taxable_income(income, status, year).tax
        gain = on.get(("sched_d", "15"), on.get(("f1040", "7a"), 0))  # without Schedule D: a fund's distributions
        short = on.get(("sched_d", "16"), gain) - gain
        return calc.tax_with_preferential_rates(income, max(0, on.get(("f1040", "3a"), 0)), gain, short, status, year).tax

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
            found = self._find_own(node) if self.known(node) and self.differs(node) else []
            self._own[node] = [*self._same_number(node), *self._half_of_joint(node), *found] if found else []
        return self._own[node]

    def _find_own(self, node: _Node) -> list[Reason]:
        form, name = node
        rule, amount, expected = self.rule(node), self.amount(node), self.worked(node)
        if (named := self._education_cause(node) or self._rate_cause(node)) is not None:
            return [named]
        if told := self._state_tax_causes(node):
            return told
        if told := self._interest_causes(node) or self._beside_the_rows(node):
            return told
        explained = amount == expected or rule is not None and rule.work is None and any(self.differs(i) for i in rule.inputs)
        if not explained and (named := self._treaty_cause(node) or self._child_cause(node)) is not None:
            return [named]
        if not explained and (told := self._share_causes(node)):
            return told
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
            if self.line(node).source.op in ("standard_deduction", "itemized_deductions"):  # a dependent's, from line 1z
                return [self._deduction(node)]
            return [Reason(code="amount_differs", params={"op": self.line(node).source.op})]
        if abs(amount - expected) <= (_slack(self.filed, form, len(rule.inputs)) if rule.kind == "relation" else 0):
            return []
        assumed = [i for i in rule.inputs if not self.known(i)]
        if rule.kind == "carry" and assumed:
            other = rule.inputs[0][0]
            if other in self.filed.forms:
                return [self._left_out(node) or Reason(code="lines_not_given", params={"lines": [_name(i) for i in assumed]})]
            if amount == 0:
                return self._not_on_return(rule.inputs[0])
            if not self._points_to(node, other):
                return self._of_documents(node, self._behind_a_schedule(rule.inputs[0]))
            return [Reason(code="schedule_not_given", params={"form": other})]
        if rule.kind == "tax" and (told := self._tax_cause(rule, amount)):
            return told
        if assumed:
            return [self._left_out(node) or Reason(code="lines_not_given", params={"lines": [_name(i) for i in assumed]})]
        if rule.kind == "carry":
            if amount == 0 and node in (("sched_1a", "36a"), ("sched_1a", "36b")):  # nobody 65 on it, though the line above is filled in
                return [self._missing(("sched_1a", "37"))]
            return [Reason(code="not_carried", params={"expected": expected, "form": rule.inputs[0][0],
                                                       "line": rule.inputs[0][1]})]
        if rule.kind == "limit":
            return [self._limit_cause(amount, self.amount(rule.inputs[0]), self.amount(rule.inputs[1]))]
        if rule.kind == "tax":
            return [Reason(code="tax_from_rate_schedule" if self._by_schedule(node, rule) else "tax_lookup_differs",
                           params={"expected": expected})]
        if rule.kind == "opaque":
            return [Reason(code="amount_differs", params={"op": self.line(node).source.op})]
        return [Reason(code="arithmetic", params={"expected": expected, "relation": rule.text})]

    def _status_reason(self) -> Reason:
        return Reason(code="filing_status_differs", params={"filed": self.status, "expected": self.computed.filing_status})

    def _tax_cause(self, rule: _Rule, amount: int) -> list[Reason]:
        """Line 16 as another filing status, or the ordinary rates, would make it."""
        on, mine = {i: self.amount(i) for i in rule.inputs}, self.computed.filing_status
        for status in dict.fromkeys(s for s in (mine, self.status) if s is not None):
            other = [] if status == mine else [self._status_reason()]
            if other and self._tax(on, status) == amount:
                return other
            if len(on) > 1 and self._tax(on, status, ordinary=True) == amount:
                kinds = [k for k, there in (("qualified_dividends", on.get(("f1040", "3a"))), ("long_term_gain", max(
                    on.get(("sched_d", "15"), 0), on.get(("f1040", "7a"), 0)) > 0)) if there]
                return [Reason(code="preferential_rates_not_used", params={"expected": self._tax(on, mine), "kinds": kinds}), *other]
        return []

    def _limit_cause(self, amount: int, paid: int, income: int) -> Reason:
        """State tax on Schedule A against the smaller of what was paid and the limit: IRC 164(b)(6) and (7)."""
        block, mine = law(self.computed.year).tax.salt_cap, self._limit_status()
        half = mine == "married_filing_separately"
        limit, lowered, _ = salt_limit(block, income, mine)
        old = law(self.computed.year - 1).tax.salt_cap["cap_mfs" if half else "cap"]
        if self.status not in (None, self.computed.filing_status) and amount == min(paid, salt_limit(block, income, self.status)[0]):
            return self._status_reason()
        if amount == min(paid, old):
            return Reason(code="state_tax_limit_old", params={"limit": limit, "old": old})
        if not lowered:
            return Reason(code="state_tax_limit", params={"limit": limit})
        phase = block["phase_down"]
        rate, threshold = Decimal(str(phase["reduction_rate"])), phase["magi_threshold_mfs" if half else "magi_threshold"]
        return Reason(code="state_tax_limit_reduced", params={
            "limit": limit, "full": block["cap"], "income": income, "threshold": threshold, "over": income - threshold,
            "percent": int(rate * 100), "cut": irs_round(rate * (income - threshold)), "lowest": phase["floor"], "half": half})

    def _by_schedule(self, node: _Node, rule: _Rule) -> bool:
        if len(rule.inputs) > 1:
            return False
        year, income = self.computed.year, max(0, self.amount(rule.inputs[0]))
        tax = law(year).tax
        if income >= tax.tax_table.applies_below:
            return False
        status = self.computed.filing_status  # a surviving spouse uses the joint brackets
        status = _JOINT if status == "qualifying_surviving_spouse" else status
        rates = calc._schedule_tax(Decimal(income), tax.rate_schedules.schedules[status])
        return irs_round(rates[0]) == self.amount(node)

    # an amount that the return leaves out
    def _missing(self, node: _Node, **more: Any) -> Reason | None:
        """The whole amount of this line is not on the return, in words of its own where it has some."""
        amount = abs(self.right(node))
        if not amount:
            return None
        if self._only_for_this_status(node):
            return self._status_reason()
        if node == ("sched_1a", "37"):
            people = {who: self.right(("sched_1a", name)) for who, name in (("taxpayer", "36a"), ("spouse", "36b"))}
            return Reason(code="senior_deduction_not_used", params={
                "amount": amount, "each": self.right(("sched_1a", "35")), "people": sum(map(bool, people.values())),
                "questions": [f"{who}.birth_date" for who, there in people.items() if there], **more})
        if node in (("f8960", "17"), ("sched_2", "12")):
            return Reason(code="net_investment_income_tax_missing", params={
                "amount": amount, "threshold": self.right(("f8960", "14")), **more})
        if node == ("f1040", "19"):
            return self._children(node, 0, **more)
        if node in _INTEREST_LINES or node == (self.main, "2b"):
            told = self._interest_left_out(amount, whole=True, **more)  # one sentence, so only where it says all of it
            return told[0] if len(told) == 1 else None
        if node == ("sched_1", "8z") and self.line(node).source.op == "treaty_exemption":
            return Reason(code="treaty_exemption_not_on_return", params={"amount": amount, **more})
        if node == ("sched_1", "8k"):
            added = next(n.params for n in self.computed.notes if n.code == "share_pay_added")
            return Reason(code="share_pay_not_on_return", params={"amount": amount, "documents": added["documents"], **more})
        return None

    def _interest_causes(self, node: _Node) -> list[Reason]:
        if node not in _INTEREST_LINES and node != (self.main, "2b"):
            return []
        if node == (self.main, "2b") and self.rows is not None and self.amount(node) != self.amount(("sched_b", "4")):
            return []  # what the rows lack is said there, and this line has a mistake of its own
        return self._interest_left_out(self.right(node) - self.amount(node), whole=self.amount(node) == 0)

    def _abroad_behind(self, node: _Node) -> list[tuple[str, Decimal, str]]:
        """The entries abroad with their interest and currency: those of a row of Schedule B, or all of them for a line with the sum."""
        row = (m := _PAYER_ROW.fullmatch(node[1])) is not None and node[0] == "sched_b" and m[1] == "interest"
        if not row and node not in _INTEREST_LINES and node != (self.main, "2b"):
            return []
        behind = {r.document_id for r in self.line(node).source.inputs} if row and self.line(node) is not None else None
        return [(n.params["document_id"], Decimal(n.params["foreign"]), n.params["currency"]) for n in self.computed.notes
                if n.code in ("foreign_interest_counted", "long_deposit_part") and (behind is None or n.params["document_id"] in behind)]

    def _half_of_joint(self, node: _Node) -> list[Reason]:
        """Of an account in both names the return has half. That can be right: whose the interest is "is determined by local law"
        (Pub. 550 (2025), p. 5). One account decides, or all of them."""
        if not self.shared or (missing := self.right(node) - self.amount(node)) <= 2:  # any small amount would fit
            return []
        worth = foreign_interest.dollars(self.computed.notes)
        ids = [e[0] for e in self._abroad_behind(node) if e[0] in self.shared]
        fits = [some for some in ([i] for i in ids) if abs(worth[some[0]] / 2 - missing) <= 1]
        if len(ids) > 1 and abs(sum((worth[i] for i in ids), Decimal(0)) / 2 - missing) <= 1:
            fits.append(ids)
        return [Reason(code="half_of_joint_account", params={"amount": missing, "documents": fits[0]})] if len(fits) == 1 else []

    def _same_number(self, node: _Node) -> list[Reason]:
        """The return has the number of a foreign currency as dollars, or the person typed dollars here as that currency. Nobody but the
        person knows which. One entry decides, or all of them in one currency."""
        worth, other = foreign_interest.dollars(self.computed.notes), self.amount(node) - self.right(node)
        entries = [e for e in self._abroad_behind(node) if e[2] != "USD"]
        choices = [[e] for e in entries] + ([entries] if len(entries) > 1 and len({e[2] for e in entries}) == 1 else [])
        # With a difference of a dollar or two any small amount would fit.
        choices = [some for some in choices if abs(sum((e[1] - worth[e[0]] for e in some), Decimal(0))) > 2 and abs(other) > 2]
        fits = [some for some in choices if abs(sum((e[1] - worth[e[0]] for e in some), Decimal(0)) - other) <= 1] or [
            # Another paper is missing too: then the line is just that number.
            some for some in choices if abs(sum((e[1] for e in some), Decimal(0)) - self.amount(node)) <= 1]
        if len(fits) != 1:
            return []
        return [Reason(code="same_number_in_dollars", params={
            "amount": irs_round(sum((e[1] for e in fits[0]), Decimal(0))), "currency": fits[0][0][2], "documents": [e[0] for e in fits[0]]})]

    def _beside_the_rows(self, node: _Node) -> list[Reason]:
        """Line 2 or 6 of Schedule B, where the payers that differ do not make up its whole difference."""
        if (part := {("sched_b", "2"): "interest", ("sched_b", "6"): "dividend"}.get(node)) is None:
            return []
        rows = [("sched_b", n) for n in self.filed.money_lines("sched_b") if (m := _PAYER_ROW.fullmatch(n)) and m[1] == part]
        by_row = [self.right(n) - self.amount(n) for n in rows if self.differs(n)]
        rounding = sum(bool(self.right(n)) for n in rows)
        if not by_row or abs(self.right(node) - self.amount(node) - sum(by_row)) <= rounding:
            return []
        return [Reason(code="amount_differs", params={"op": self.line(node).source.op})]

    def _interest_left_out(self, missing: int, whole: bool, **more: Any) -> list[Reason]:
        """The papers whose interest the return lacks, those of banks abroad apart from the U.S. forms: the ones without a row, or without
        a Schedule B those that come to just what is missing. Empty where none fit, or others would fit as well: Part II of
        Form 1040-X is signed, so no paper is named by a guess."""
        abroad = {i: a for i, a in foreign_interest.dollars(self.computed.notes).items() if irs_round(a)}
        if not abroad or missing <= 0 or self.rate_open:
            return []
        papers, check = {d.id: d for d in self.facts.documents}, self.checks.get((self.main, "2b"))
        each = dict(abroad)
        for r in check.boxes if check is not None else ():
            if (d := papers.get(r.document_id)) is not None and d.kind not in foreign_papers.KINDS:
                each[d.id] = each.get(d.id, Decimal(0)) + (money(d, r.box) or Decimal(0))
        each = {i: a for i, a in each.items() if a}
        if self.status not in (None, _JOINT) and any(papers[i].owner != "taxpayer" for i in each):
            return []  # a spouse's papers had no place on a return that was sent alone
        if self.rows is not None and self.rows.known:
            fits = [self.rows.left_out]
        else:
            fits = filed_interest.some_that_fit(each, missing, whole=whole)
            if not fits or any(not fits[0] <= other for other in fits) or self.rows is not None and fits[0] & self.rows.there:
                return []
        left = [i for i in each if i in fits[0]]
        exact = sum((each[i] for i in left), Decimal(0))
        amount = missing if abs(exact - missing) <= 1 else irs_round(exact)  # beside it a row can have another rate
        there, here = [i for i in left if i in abroad], [i for i in left if i not in abroad]
        share = irs_round(sum((abroad[i] for i in there), Decimal(0))) if here else amount
        found = [Reason(code="foreign_interest_left_out", params={"amount": share, "documents": there, **more})] if there else []
        if here:
            found.append(Reason(code="other_interest_left_out", params={
                "amount": amount - share if there else amount, "documents": here, **more}))
        return found

    def _share_causes(self, node: _Node) -> list[Reason]:
        """The filed amount is what the line comes to when the cost of these shares is the one that the broker printed, for all of
        the sales or for some, or with no more of a wash sale than box 1g has. A broker may not add the pay (26 CFR
        1.6045-1(d)(6)(ii)(A)), and looks at one account alone (paragraph (d)(6)(iii))."""
        if node[0] == "sched_1" or node == (self.main, "8"):  # the pay itself
            return []
        for found, no_wash, before in self._as_the_broker_shows():
            if self._worked_on(before, node) == self.amount(node) or _is_cell(node) and self._same_gain(before):
                return self._broker_reasons(found, no_wash)
        return []

    def _broker_reasons(self, found: tuple[str, ...], no_wash: bool) -> list[Reason]:
        out, notes = [], self.computed.notes
        if found:
            out.append(Reason(code="share_cost_as_printed", params={**_cost_of_shares(self.computed, found), "documents": list(found)}))
        wash = next((n.params for n in notes if n.code == "wash_sales_worked_out"), None)
        if wash is not None and (no_wash or set(found) & set(wash["documents"])):  # a sale as the broker printed it has the broker's box 1g too
            out.append(Reason(code="wash_sale_not_on_return", params={k: wash[k] for k in ("documents", "amount", "printed")}))
        return out

    def _same_gain(self, before: ComputedReturn) -> bool:
        """The gains of the return that was sent, whatever row or line each sale stands on: a corrected sale can move to another one."""
        gains = [n for n in ((self.main, "7a"), ("sched_d", "7"), ("sched_d", "15"), ("sched_d", "16"), ("sched_nec", "18")) if self.known(n)]
        return all(self._worked_on(before, n) == self.amount(n) for n in gains) and any(self.differs(n) for n in gains)

    def _worked_on(self, done: ComputedReturn, node: _Node) -> int:
        line = done.forms.get(node[0], {}).get(node[1])
        return _signed(*node, line.amount) if line is not None else 0

    def _as_the_broker_shows(self) -> list[tuple[tuple[str, ...], bool, ComputedReturn]]:
        """The return with the printed cost of all of the shares, or of some, with or without the wash sales that the broker does not
        show, and with or without the pay that no Form W-2 has: first what agrees with the most lines that were sent, so that one sale is
        not named for another."""
        if self._printed is None:
            ids = [n.params["document_id"] for n in self.computed.notes if n.code == "share_cost" and n.params["cost"] != (n.params["printed"] or 0)]
            some = [c for size in (range(len(ids), 0, -1) if len(ids) < 5 else (len(ids), 1)) for c in itertools.combinations(ids, size)]
            washes = [False, True] if any(n.code == "wash_sales_worked_out" for n in self.computed.notes) else [False]
            ways, tried = [False, True] if self.line(("sched_1", "8k")) else [False], []
            for no_wash, found, left_out in itertools.product(washes, [*some, ()], ways):
                if not found and not no_wash:
                    continue
                try:
                    tried.append((found, no_wash, compute_return(self.facts.model_copy(update={
                        "printed_cost": list(found), "share_pay_left_out": left_out, "wash_sales_left_out": no_wash}))))
                except OutOfScope:
                    continue
            sent = [(form, name) for form in self.filed.forms for name in self.filed.money_lines(form) if self.known((form, name))]
            self._printed = sorted(tried, key=lambda t: -sum(self._worked_on(t[2], n) == self.amount(n) for n in sent))
        return self._printed

    def _children(self, node: _Node, amount: int, **more: Any) -> Reason:
        """``amount`` on line 19, line 28 or Schedule 8812 line 5 against what the entered children and others give."""
        expected, five, whole = self.right(node), ("sched_8812", "5"), node == ("f1040", "19")
        rule, each, other = law(self.computed.year).credits.child_tax_credit, *self._for_a_child()
        children, others = (self.right(("sched_8812", n)) for n in ("4", "6"))
        used = next((a for a in (each, other) if children and amount and amount == (
            children * a if node == five else self._as_if(node, {five: children * a}))), None)
        read = [r.question for n in ("4", "6") if (found := self.line(("sched_8812", n))) for r in found.source.inputs if r.question]
        params = {"on_return": amount, "expected": expected, "children": children, "used": used, "persons": list(dict.fromkeys(
            q.partition(".")[0] for q in read if q.endswith(".can_be_claimed"))), **more}
        if node == ("f1040", "28"):
            return Reason(code="additional_child_credit_differs", params=params)
        limit = self.right(("sched_8812", "13")) if whole else 0
        return Reason(code="child_credit_lower" if amount < expected else "child_credit_higher", params={
            **params, "child_amount": rule["per_qualifying_child"], "others": others if whole else 0, "other_amount": other,
            "cut": self.right(("sched_8812", "11")) if whole else 0, "limit": limit if limit and expected == limit else None})

    def _for_a_child(self) -> tuple[int, int]:
        """What is often taken by mistake for a child under 17: last year's amount, and that for another dependent."""
        return (law(self.computed.year - 1).credits.child_tax_credit["per_qualifying_child"],
                law(self.computed.year).credits.child_tax_credit["credit_for_other_dependents"])

    def _not_on_return(self, node: _Node) -> list[Reason]:
        """The schedule of this line was not with the return: by name what it brings, as far as it has one."""
        if self._only_for_this_status(node):
            return [self._status_reason()]
        found = {n: reason for n in self._made_of(node) if (reason := self._missing(n)) is not None}
        named = {reason.code: reason for reason in found.values()}
        if named and sum(r.params.get("amount", r.params.get("expected")) for r in named.values()) == abs(self.right(node)):
            return list(named.values())
        whole = Reason(code="schedule_not_on_return", params={"form": node[0], "line": node[1], **self._origin(node, found)})
        return [whole, *named.values()]

    def _only_for_this_status(self, node: _Node) -> bool:
        """All of the amount is a tax above an income that hangs on the filing status, and by the wages and the income of the
        return none of it is due with the status it was sent with."""
        if self.status in (None, self.computed.filing_status):
            return False
        tax, made, due = law(self.computed.year).tax, self._made_of(node), 0
        for line, base, over in ((("f8959", "18"), "1a", tax.additional_medicare_tax.thresholds),
                                 (("f8960", "17"), "11a", tax.niit.thresholds)):
            if line in made and self.amount((self.main, base)) <= over[self.status]:
                due += self.right(line)
        return due == abs(self.right(node)) != 0

    def _made_of(self, node: _Node) -> list[_Node]:
        """The computed lines behind this one, itself first. The main form is left out: a credit is held against the whole
        tax, which would name every document."""
        todo, out = [node], []
        while todo:
            here = todo.pop(0)
            found = self.line(here)
            if here in out or found is None or not found.amount or here[0] == self.main:
                continue
            out.append(here)
            todo += [(r.form, r.line) for r in found.source.inputs if r.form and r.line]
        return out

    def _left_out(self, node: _Node) -> Reason | None:
        """The lines behind this one were not all given. The one amount that alone makes up the difference, if there is just
        one: whole lines that seem to be missing, and what is often taken for the child tax credit or a treaty."""
        fits: list[tuple[_Node, int]] = []  # (line, amount), from the nearest line on
        seen: set[_Node] = set()

        def look(at: _Node, inside: bool) -> int:
            """How many separate amounts fit from here on; ``inside``: a line above fits already."""
            if at in seen or self.known(at):
                return 0
            seen.add(at)
            tries = [0] if self.right(at) else []
            if at == ("sched_8812", "5") and self.right(at):
                tries.append(self.right(("sched_8812", "4")) * self._for_a_child()[0])
            if at == ("sched_1", "8z") and not self.right(at) and self._treaty()[0] == "open":
                tries = [-self._treaty()[1]]
            found = next((amount for amount in tries if self._as_if(node, {at: amount}) == self.amount(node)), None)
            if found is not None:
                fits.append((at, found))
            rule = self.rule(at)
            inner = sum(look(i, inside or found is not None) for i in (rule.inputs if rule is not None else ()))
            return int(found is not None and not inside) + inner

        if sum(look(i, False) for i in self.rule(node).inputs) != 1:
            return None
        for at, amount in fits:
            if at == ("sched_8812", "5") and amount:
                line = next(n for n in (("f1040", "19"), ("f1040", "28")) if self._as_if(n, {at: amount}) != self.right(n))
                return self._children(line, self._as_if(line, {at: amount}), seems=True)
            if at == ("sched_1", "8z") and amount:
                return self._not_claimed(-amount, seems=True)
            if (named := self._missing(at, seems=True)) is not None:
                return named
        at = fits[0][0]
        if at[0] == "sched_nec" and (rate := self._lower_rate()) is not None:
            return rate
        return Reason(code="line_left_out", params={**_name(at), "amount": self.right(at), **self._origin(at), "seems": True})

    def _as_if(self, node: _Node, amounts: dict[_Node, int]) -> int | None:
        """The line as its inputs make it, with these amounts on lines that were not given."""
        other = copy.copy(self)
        other._amounts = dict(amounts)
        return other.worked(node)

    # a treaty, and the credits that a nonresident has not
    def _treaty(self) -> tuple[str, int, str]:
        """What the calculator gives once the person claims exempt pay: "open" and the amount; "asked" while that takes another
        answer; "closed" and why, where it works no such claim for this person."""
        if self._claim is None:
            answers = {**self.facts.answers, _TREATY: "claim"}
            try:
                done = compute_return(self.facts.model_copy(update={"answers": answers}))
            except OutOfScope as exc:
                why = next((p.code for p in exc.problems if p.code in ("treaty_time_limit_over", "treaty_claim_not_covered")), "")
                self._claim = ("closed" if why else "asked", 0, why)
            else:
                line = done.forms.get(*(("f1040nr", {}) if done.form == "1040-NR" else ("sched_1", {}))).get(
                    "1a" if done.form == "1040-NR" else "8z")
                left = line.amount if line is not None else 0
                amount = self._pay() - left if done.form == "1040-NR" else -left
                self._claim = ("open", amount, "") if amount > 0 else ("closed", 0, "treaty_claim_not_covered")
        return self._claim

    def _pay(self) -> int:
        """Box 1 of the taxpayer's own Forms W-2."""
        return irs_round(sum((money(d, "1") or Decimal(0) for d in self.facts.documents
                              if d.kind == "W-2" and d.owner == "taxpayer"), Decimal(0)))

    def _treaty_cause(self, node: _Node) -> Reason | None:
        """Pay that a treaty exempts, where it stands: Pub. 519 (2025) p. 68 for a resident, i1040nr (2025) pp. 17-19."""
        if node == ("sched_1", "8z") and self.amount(node) <= 0 and not self.facts.residency.citizen:
            there, here = -self.amount(node), -self.right(node)
        elif node == ("f1040", "8") and "sched_1" not in self.filed.forms and self.amount(node) < 0 == self.right(node):
            there, here = -self.amount(node), 0
            if self._treaty()[:2] != ("open", there):
                return None
        elif node in (("f1040nr", "1a"), ("f1040nr", "1k"), ("sched_oi", "1e")) or (
                node[0] == "sched_oi" and node[1].endswith(".exempt_amount")):
            taxed, whole = ("f1040nr", "1a"), ("f1040nr", "1k")
            here = self._pay() - self.right(taxed)
            others = self.right(whole) - here  # grants and interest have articles of their own
            left = None if self.filed.get(*taxed) is None else self._pay() - self.amount(taxed)
            shown = None if self.filed.get(*whole) is None else self.amount(whole) - others
            if node == taxed:
                there, again = left, shown
            elif node[1] in ("1k", "1e"):
                there, again = self.amount(node) - others, left
            else:
                there, again = self.amount(node) if self.right(node) in (0, here) else None, left
            if there is None or there not in (0, again, self._treaty()[1]):
                return None  # something else is off on this line
        else:
            return None
        if there == here:
            return None
        if here:
            return Reason(code="treaty_amount_differs", params={"expected": here}) if there else (
                Reason(code="treaty_exemption_not_on_return", params={"amount": here}))
        return self._not_claimed(there)

    def _not_claimed(self, amount: int, **more: Any) -> Reason | None:
        state, _, why = self._treaty()
        if state == "closed":
            if nonresident.offer(self.facts) == "unread" or self.facts.residency.country is None:
                return None  # nothing is known here about that treaty
            return Reason(code="treaty_amount_not_covered", params={"amount": amount, "why": why, **more})
        return Reason(code="treaty_amount_not_claimed", params={
            "amount": amount, "answered": self.facts.answers.get(_TREATY) == "do_not_claim", **more})

    def _rate_cause(self, node: _Node) -> Reason | None:
        """The same income in two columns of Schedule NEC, or line 23a with less than the full rate gives."""
        if node[0] == "sched_nec" and (cell := _NEC_CELL.fullmatch(node[1])):
            less = self.amount(node) < self.right(node)
            return self._lower_rate(_NEC_KINDS[cell[1]]) if less == (cell[2] == "c") else None
        if node != ("f1040nr", "23a") or "sched_nec" in self.filed.forms or self.facts.answers.get(_RATES) == "claim":
            return None
        there, whole = self.amount(node), self.right(node)
        percent = next((p for p in _NEC_PERCENT.values() if abs(whole * p / 30 - there) <= 1), None)
        kinds = {_NEC_KINDS[cell[1]] for name in self.computed.forms.get("sched_nec", {}) if (cell := _NEC_CELL.fullmatch(name))}
        return self._rate(percent, kinds.pop() if len(kinds) == 1 else None) if percent and whole else None

    def _lower_rate(self, kind: str | None = None) -> Reason | None:
        """Income in a column of a treaty's rate that the new figures tax in column (c), because nobody claimed the rate."""
        if self.facts.answers.get(_RATES) == "claim":
            return None
        rows = {n: cell for n in self.filed.money_lines("sched_nec") if (cell := _NEC_CELL.fullmatch(n))}
        for name, cell in rows.items():
            mine = _NEC_KINDS[cell[1]]
            if cell[2] == "c" or kind not in (None, mine) or (self.filed.get("sched_nec", name) or 0) <= self.right(("sched_nec", name)):
                continue
            if any(self.right(("sched_nec", n)) for n, other in rows.items() if other[2] == "c" and _NEC_KINDS[other[1]] == mine):
                return self._rate(_NEC_PERCENT.get(cell[2]), mine)
        return None

    def _rate(self, percent: int | None, kind: str | None) -> Reason:
        if nonresident.offer(self.facts) == "unread":
            return Reason(code="treaty_rate_not_covered", params={"percent": percent, "usual": 30, "kind": kind})
        return Reason(code="treaty_rate_not_claimed", params={
            "percent": percent, "usual": 30, "kind": kind, "answered": self.facts.answers.get(_RATES) == "do_not_claim"})

    def _state_tax_causes(self, node: _Node) -> list[Reason]:
        """More state tax than the new figure: all of box 17, where that leaves out what belongs to wages that a treaty exempts,
        or beside it what is no state income tax on a Form W-2."""
        abroad = self.main == "f1040nr"
        first, last = (("sched_a_nr", "1a"), ("sched_a_nr", "8")) if abroad else (("sched_a", "5a"), ("sched_a", "17"))
        found, given = self.line(first), first[0] in self.filed.forms
        there, like, least = self.amount(node), irs_round, 0
        if node == (self.main, "12" if abroad else "12e"):
            if found is not None and not given:
                like = lambda tax: self._as_if(last, {first: irs_round(tax)})  # noqa: E731
            elif found is None and given and there > self.right(node):  # it made Schedule A larger than the standard deduction
                there, least = self.amount(first), there - self.right(node)
            else:
                return []
        elif node not in (first, ("sched_a_nr", "1a")):
            return []
        papers = [d for d in self.facts.documents if d.kind == "W-2"]
        typed = (self.facts.answers.get("taxpayer.itemized_amounts") or {}).get("state_local_tax", 0)
        ways = [(self.right(node) if self.split else sum(state_tax_boxes(papers).values(), typed), [])]
        if found is not None and found.source.op == "state_tax_on_taxed_wages":
            ways = [(ways[0][0], [self._on_exempt_wages()]), (found.amount, [])]
        beside = no_state_tax(papers)[:8]  # every choice of them is tried
        for size in range(len(beside) + 1):
            for (paid, told), some in itertools.product(ways, itertools.combinations(beside, size)):
                more = sum(amount for *_, amount in some)
                if (told or some) and more >= least and (made := like(paid + more)) is not None and (
                        abs(made - there) <= bool(some)):  # a return can have each amount rounded by itself
                    return [*told, *self._no_state_tax(some), *([self._deduction(node)] if least else [])]
        return []

    def _no_state_tax(self, rows: Iterable[tuple[str, FactDocument, str, Decimal]]) -> list[Reason]:
        found: dict[str, list] = {code: [] for code in ("not_state_tax", *_OPEN_KINDS.values())}
        for row in rows:
            found[_OPEN_KINDS.get(row[0], "not_state_tax")].append(row)
        return [Reason(code=code, params={
            "amount": irs_round(sum(amount for *_, amount in some)),
            **_papers(Ref(document_id=d.id, box=name) for _, d, name, _ in some),
            **({"kinds": list(dict.fromkeys(kind for kind, *_ in some))} if code == "not_state_tax" else {}),
        }) for code, some in found.items() if some]

    def _on_exempt_wages(self) -> Reason:
        found, forms = self.line(("sched_a_nr", "1a")), [d for d in self.facts.documents if d.kind == "W-2" and state_tax_boxes([d])]
        paid = sum(map(sum, (state_tax_boxes([d]).values() for d in forms)), Decimal(0))
        whole, wages, state = irs_round(paid), None, None
        if len(forms) == 1 and (state := money(forms[0], "16")):
            left = nonresident.state_tax_left_out(self.facts) / Fraction(paid)
            wages = irs_round(state - state * left.numerator / left.denominator)
        return Reason(code="state_tax_on_exempt_wages", params={
            "state_tax": whole, "expected": found.amount, "wages": wages, "state_wages": None if wages is None else irs_round(state)})

    def _education_cause(self, node: _Node) -> Reason | None:
        """Pub. 519 (2025) p. 42: no education credit for somebody who was a nonresident at any time of the year. Beside what
        the lines of Form 8863 say about each other."""
        if not (self.split or self.main == "f1040nr") or node not in _EDUCATION and node[0] != "f8863" or self.right(node):
            return None
        credit = self.amount(node) if node in _EDUCATION else sum(self.filed.get(*n) or 0 for n in _EDUCATION)
        return Reason(code="education_credit_not_open", params={"amount": credit})

    def _child_cause(self, node: _Node) -> Reason | None:
        """Another amount for the children than the entered ones give, where the return shows no more than the amount."""
        amount, four = self.amount(node), ("sched_8812", "4")
        if node == ("sched_8812", "5"):
            return self._children(node, amount) if self.right(node) and not self.differs(four) else None
        if node not in (("f1040", "19"), ("f1040", "28")) or "sched_8812" in self.filed.forms:
            return None
        if amount > self.right(node) and (source := self.line(four).source if self.line(four) else self.not_due(four)):
            told = self._counted(source, True)
            if told.code == "person_not_counted":
                return told
        return self._children(node, amount)

    def _origin(self, node: _Node, named: Iterable[_Node] = ()) -> dict[str, Any]:
        """What the amount of a computed schedule comes from: the documents and answers behind it, and what it is about,
        besides the lines ``named`` by a reason of their own."""
        made = self._made_of(node)
        about = next((_ABOUT[n] for n in made if n in _ABOUT and n not in named), None)
        read = self._behind_a_schedule(node)
        return {**_papers(read), "questions": list(dict.fromkeys(r.question for r in read if r.question)), "about": about}

    def _behind_a_schedule(self, node: _Node) -> list[Ref]:
        return [r for n in self._made_of(node) or [node] if (found := self.line(n)) is not None for r in found.source.inputs]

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
            return self._of_documents(node, source.inputs)
        if amount == 0 and source.op in ("excess_social_security", "eic_table"):
            return [Reason(code="credit_not_claimed")]
        if amount == 0 and node == ("sched_1", "8k"):
            return [self._missing(node)]
        return [Reason(code="amount_differs", params={"op": source.op})]

    def _of_documents(self, node: _Node, read: Iterable[Ref]) -> list[Reason]:
        """A spouse's papers have no place on a return that was sent alone: what they bring to the line is the filing status."""
        check, read = self.checks.get(node), list(read)
        abroad = [r.question for r in read if (r.question or "").endswith(f".{joint_choice.FOREIGN_PAY}")]
        if abroad and self.amount(node) < self.right(node):
            left_out = Reason(code="foreign_pay_left_out", params={
                "amount": irs_round(sum(Decimal(str(self.facts.answers[key])) for key in abroad)), "questions": abroad})
            if check is None or check.code == "matches":
                return [left_out]
            return [*self._of_documents(node, [r for r in read if r.question not in abroad]), left_out]
        alone = {} if self.status in (None, _JOINT) else {d.id for d in self.facts.documents if d.owner != "taxpayer"}
        mine = [r for r in read if r.document_id not in alone]
        status = [self._status_reason()] if len(mine) < len(read) else []
        if check is not None and check.code == "matches" or status and not _papers(mine)["documents"]:
            return status or [Reason(code="rounding")]
        hints = check.hints if check is not None else []
        return [Reason(code="documents_differ", params=_papers(mine)), *(Reason(code=h.code, params=h.params) for h in hints), *status]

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
        # The date of birth stands beside everybody. It decides only for whom it makes too old for the child tax credit.
        year = self.computed.year
        young = {f"dependent_{i}.birth_date" for i, d in enumerate(self.facts.dependents, 1) if d.born and year - d.born.year < 17}
        questions = [q for q in questions if q not in young]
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
            return Reason(code="treaty_standard_deduction_not_claimed", params={
                "answered": self.facts.answers.get(_INDIA) == "do_not_claim"})
        return Reason(code="no_standard_deduction_nonresident")

    def _deduction(self, node: _Node) -> Reason:
        year, amount = self.computed.year, self.amount(node)
        attached, expected = self.filed.get("sched_a", "17"), self.right(node)
        mine = self.computed.filing_status
        claimed = [f"{p}.claimed_as_dependent" for p, box in (("taxpayer", "12a.you_dependent"), ("spouse", "12a.spouse_dependent"))
                   if box in self.computed.boxes.get("f1040", ())]
        if self.line(node).source.op == "itemized_deductions":
            if amount not in _deductions(self.status or mine, year):
                return Reason(code="amount_differs", params={"op": "itemized_deductions"})
            if amount < expected:
                return Reason(code="itemized_deduction_larger", params={"standard": amount, "expected": expected})
            if self.status not in (None, mine):
                return self._status_reason()
            # The standard deduction of the return is not open, or not as high: why comes first, and not the size.
            people = ("taxpayer", "spouse") if mine == _JOINT else ("taxpayer",)
            return self._while_married(amount) or Reason(code="answers_differ", params={
                "questions": claimed or [f"{p}.{q}" for p in people for q in ("birth_date", "blind")] + self._spouse_box()})
        if node == ("f1040nr", "12") and amount not in _standard_amounts(year):
            return Reason(code="treaty_standard_deduction_not_used", params={"itemized": amount, "expected": expected})
        if self.status in (None, mine) and (limited := self._over_state_tax_limit(amount, expected)) is not None:
            return limited
        if attached and attached == amount:
            return Reason(code="standard_deduction_larger", params={"itemized": amount, "expected": expected}) if (
                amount < expected) else Reason(code="itemized_on_return")
        if self.status not in (None, mine) and amount in _deductions(self.status, year):
            return self._status_reason()
        if (told := self._while_married(amount)) is not None:
            return told
        if amount in _deductions(mine, year) and not claimed:
            return Reason(code="age_or_blindness", params={"expected": self.right(node)})
        return Reason(code="standard_deduction_differs", params={"expected": self.right(node)})

    def _spouse_box(self) -> list[str]:
        """The answers behind a box on line 12d for the spouse on a separate return: "your spouse had no income, isn't filing a
        return, and can't be claimed as a dependent on another person's return" (Instructions for Form 1040 (2025), p. 33; IRC
        63(f)(1)(B) and 151(b))."""
        alone = self.facts.answers.get("taxpayer.spouse_no_income_not_filing")
        if self.computed.filing_status != "married_filing_separately" or alone is None:
            return []
        about = ["claimed_as_dependent"] if self.facts.answers.get("spouse.claimed_as_dependent") else ["birth_date", "blind"]
        return ["taxpayer.spouse_no_income_not_filing", *(f"spouse.{q}" for q in about if alone)]

    def _over_state_tax_limit(self, amount: int, expected: int) -> Reason | None:
        """The return itemizes more state and local tax than counts (IRC 164(b)(6)), and without that the standard deduction is
        larger. Where Schedule A was not entered, the amount has to be the one the answers give without the half limit."""
        if self.main != "f1040":
            return None
        attached, used = self.filed.get("sched_a", "17"), self.filed.get("sched_a", "5e")
        income, status = self.amount(("f1040", "11b")), self._limit_status()
        if "sched_a" not in self.filed.forms and any(
                n.code == "itemized_limits_while_married" and n.params["amount"] == amount for n in self.computed.notes):
            told = self.facts.answers.get("taxpayer.itemized_amounts") or {}
            paid = sum((told.get(k, 0) for k in ("state_local_tax", "real_estate_tax", "personal_property_tax")), Decimal(0))
            paid += sum(state_tax_boxes([d for d in self.facts.documents if d.kind == "W-2"]).values(), Decimal(0))
            used = min(irs_round(paid), salt_limit(law(self.computed.year).tax.salt_cap, income, self.computed.filing_status)[0])
        elif attached != amount or used is None:
            return None
        limit = self._state_tax_limit(income)
        itemized = amount - (used - limit)
        if used <= limit or not itemized < expected < amount:
            return None
        return Reason(code="itemized_over_state_tax_limit", params={
            "limit": limit, "itemized": itemized, "expected": expected, "half": status == "married_filing_separately"})

    def _while_married(self, amount: int) -> Reason | None:
        """The answer about the spouse that leaves another standard deduction than the one on the return, or none."""
        noted = {n.code for n in self.computed.notes if n.params.get("amount") == amount}
        for there, questions in (
                ("12b" in self.computed.boxes.get("f1040", ()), ["taxpayer.spouse_itemizes"]),
                ("age_amount_while_married" in noted, why_married(self.facts.answers)),
                ("spouse_age_as_head_of_household" in noted, ["taxpayer.spouse_no_income_not_filing"])):
            if there:
                return Reason(code="answers_differ", params={"questions": questions})
        return None

    def undecided(self, diffs: list[LineDiff]) -> str | None:
        """Why nobody can say that the difference is owed, as one of TOTAL_NOTES."""
        if self.claim_left_out(diffs):
            return "treaty_claim_left_out"
        causes = {r.code for d in diffs for r in d.reasons} - {"follows", "rounding"}
        return "only_a_reading" if causes and causes <= _OPEN_STATE_TAX else None

    def claim_left_out(self, diffs: list[LineDiff]) -> bool:
        """The return uses a tax treaty and the new figures do not, while nobody has decided about it: the person has not
        answered, or TaxFill does not work that claim. The whole difference can be this benefit alone."""
        noted = {n.code: n.params for n in self.computed.notes}
        asked, unread = noted.get("treaty_not_claimed", {}).get("questions", []), "treaty_not_checked" in noted
        reasons = [r for d in diffs for r in d.reasons]
        if any(r.code == "treaty_standard_deduction_not_claimed" and not r.params["answered"] for r in reasons):
            return True
        if unread or _RATES in asked:  # Schedule NEC: every column but (c) is a lower rate than 30%
            lower = [("sched_nec", n) for n in self.filed.money_lines("sched_nec") if (cell := _NEC_CELL.fullmatch(n)) and cell[2] != "c"]
            taxed = ("f1040nr", "23a")
            if any((self.filed.get(*node) or 0) > self.right(node) for node in lower) or "sched_nec" not in self.filed.forms and (
                    0 < (self.filed.get(*taxed) or 0) < self.right(taxed)):
                return True
        if self.facts.answers.get(_TREATY) in ("claim", "do_not_claim") or self.facts.residency.citizen:
            return False
        exempt, whole = ("sched_1", "8z"), ("f1040nr", "1k")
        there = max(-(self.filed.get(*exempt) or 0), self.filed.get(*whole) or 0) > max(-self.right(exempt), self.right(whole)) or any(
            r.code in ("treaty_amount_not_claimed", "treaty_amount_not_covered") for r in reasons)
        return there and self._treaty()[2] != "treaty_time_limit_over"

    # the list
    def diffs(self, unable: _Unables) -> list[LineDiff]:
        reached, there = self._reached(), self._with_the_return()
        out = []
        for form in dict.fromkeys([self.main, *self.computed.forms, *self.filed.forms]):
            copy = _COPY.fullmatch(form)
            if copy:  # which copy answers to which is not known
                unable.say("several_copies", form=copy[1])
                continue
            if form not in self.filed.forms:
                if form == "f1040nr" and self.main == "f1040":  # a statement: no figure of the return comes from it
                    unable.say("statement_not_compared")
                elif form in there:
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

    def _with_the_return(self) -> set[str]:
        """The forms given, and those that the return's own lines point to. Where a line that takes its amount from another
        form is blank, that form was not there: nothing is left to enter, and what it would bring is a difference on the line."""
        takes = {(form, name): other for form, lines in self.computed.forms.items() for name, line in lines.items()
                 if len(read := {r.form for r in line.source.inputs}) == 1 and (other := next(iter(read))) not in (None, form)}
        # Form 8960 goes along above a threshold, tax or none. Without a tax it changes no figure: nobody is asked for it.
        there = {*self.filed.forms, *(self.computed.forms.keys() - takes.values() - {"f8960"})}
        for _ in self.computed.forms:  # a schedule can take from one that takes from a third
            there |= {other for node, other in takes.items() if node[0] in there and self._points_to(node, other)}
        return there

    def _points_to(self, node: _Node, other: str) -> bool:
        amount = self.filed.get(*node)  # None: nobody looked at the line, or its form is not entered either
        if other == "sched_b":  # needed only over that amount, or for an account abroad
            return amount is None or amount > SCHEDULE_B_OVER or "7a.yes" in self.computed.boxes.get(other, ())
        standard = node in (("f1040", "12e"), ("f1040nr", "12")) and amount in _standard_amounts(self.computed.year)
        return amount != 0 and not standard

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


def claims_on(filed: FiledReturn) -> frozenset[str]:
    """The treaty questions that this return answers itself with a claim: a standard deduction on Form 1040-NR, pay taken out
    as exempt, and income in a column of Schedule NEC below 30%."""
    if not filed.ok or filed.year not in RETURN_YEARS:
        return frozenset()
    lines = _Filed(filed, filed.year)
    found = {
        _INDIA: lines.get("f1040nr", "12") in _standard_amounts(filed.year),
        _TREATY: (lines.get("f1040nr", "1k") or 0) > 0 or (lines.get("sched_1", "8z") or 0) < 0,
        _RATES: any((lines.get("sched_nec", n) or 0) > 0 for n in lines.money_lines("sched_nec")
                    if (cell := _NEC_CELL.fullmatch(n)) and cell[2] != "c")}
    return frozenset(key for key, there in found.items() if there)


# ── the form ─────────────────────────────────────────────────────────────────
def _status(facts: CheckupFacts) -> str | None:
    """The residency status the return is made under. A nonresident who makes the First-Year Choice has a dual-status
    year, Form 1040 with a statement (Pub. 519 (2025) pp. 10-11), also while a question of the return is still open, but
    not once the calculator has found that the choice cannot be made."""
    if facts.facts is not None and facts.facts.by_choice is not None:
        return "resident"
    status = facts.residency.status if facts.residency is not None else None
    said = facts.first_year_choice or (facts.facts.answers.get(CHOICE) if facts.facts else None)
    if status == "nonresident" and said == "make" and not any(
            p.code in ("first_year_choice_not_available", "first_year_choice_waits") for p in facts.problems):
        return "dual_status"
    return status


def _joint(filed: FiledReturn, facts: CheckupFacts) -> residence.JointReturn | None:
    """On what terms a joint Form 1040 was open to this couple. None: another return, or not known."""
    if not filed.ok or filed.form != "1040" or STATUS_OF_BOX.get(filed.filing_status or "") != _JOINT:
        return None
    if facts.joint is not None and facts.joint.state != "not_settled":
        return joint_choice.terms(facts.joint)
    return residence.joint_return(facts.residency, facts.spouse, facts.first_year_choice)


def _both_residents(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory) -> bool:
    """Both spouses are treated as residents all year, by the choice of an earlier year or of this return, or because they make
    it now."""
    if facts.facts is not None:
        return facts.facts.by_choice is not None
    joint = _joint(filed, facts)
    if facts.joint is not None and facts.joint.state == "in_force":
        return True
    if facts.choice_continues and (joint is not None or _status(facts) != "resident"):
        return True
    return bool(history.joint_statement) and joint == "needs_choice"


def _not_judged(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory) -> Problem | None:
    """Why the return is not worked again although its own facts would allow it."""
    settled = facts.joint is not None and facts.joint.state != "not_settled"  # then ``problems`` has what is open
    if not settled and _both_residents(filed, facts, history):
        return Problem(code="section_6013_election_not_covered", kind="out_of_scope")
    if facts.residency is not None and history.joint_statement is None and _joint(filed, facts) == "needs_choice":
        return Problem(code="joint_statement_unknown", kind="missing")
    return None


_CHOICE = {"not_recorded": "first_year_choice_not_recorded", "not_made": "first_year_choice_not_made", "too_early": "first_year_choice_too_early",
           "not_open": "first_year_choice_not_open"}


def _india_standard(computed: ComputedReturn | None) -> bool:
    """The new Form 1040-NR has the standard deduction, which only the treaty with India gives to a nonresident."""
    line = computed.forms["f1040nr"].get("12") if computed is not None and computed.form == "1040-NR" else None
    return line is not None and line.source.op == "standard_deduction"


def _form_check(filed: FiledReturn, lines: _Filed, facts: CheckupFacts, history: FilingHistory,
                computed: ComputedReturn | None, choice_until: date | None = None) -> FormCheck:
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
        open_ = facts.residency_problems or facts.problems
        left = bool(open_) and all(p.code == "left_before_year_end" for p in open_)
        return FormCheck(code="left_before_year_end" if left else "residency_not_settled", filed=form, expected=None,
                         filed_status=was, expected_status=is_, problems=open_)
    reasons = facts.joint.reasons if facts.joint is not None else []
    status, met_on = _status(facts), residency.next_year_test_met_on
    expected = "1040-NR" if status == "nonresident" else "1040"
    conditions: list[str] = []  # the weightiest first
    cites = [_CITE_FORM]
    if joint in ("needs_choice", "not_open"):
        conditions.append("joint_return_without_statement" if joint == "needs_choice" else "joint_return_of_two_nonresidents")
        cites += [_CITE_JOINT, _CITE_JOINT_LATER] if joint == "needs_choice" else [_CITE_JOINT]
        if history.joint_statement and joint == "needs_choice":
            conditions.pop()
            cites.pop()
        elif {"choice_used", "choice_ended", "spouse_died"} & set(reasons):
            conditions[-1] = "joint_choice_closed"
        elif {"first_year_choice_not_made", "sent_before_the_day"} & set(reasons):
            conditions[-1] = "joint_choice_not_settled"
    choice = _CHOICE.get(facts.choice_sent or "")
    couple = facts.facts.by_choice if facts.facts is not None else None
    if couple is not None and joint == "needs_choice" and history.joint_statement and couple.first_year:
        met_on = couple.day  # theirs went with the joint return, and joint_choice.settle has held a day that is known against it
        if None in (met_on, history.filed_on):
            choice = "first_year_choice_day_unknown"
    if facts.choice_sent == "made" and None in (met_on, history.filed_on):
        choice = "first_year_choice_day_unknown"
    if choice is not None:
        conditions.append(choice)
        cites.append(_CITE_CHOICE)
    deduction = lines.get("f1040", "12e")
    if form == "1040" and expected == "1040-NR" and not _india_standard(computed) and (
            deduction is None or deduction not in (0, lines.get("sched_a", "17"))):
        conditions.append("no_standard_deduction_nonresident")
        cites.append(_CITE_STANDARD)
    credit = (lines.get("f1040", "29") or 0) + (lines.get("sched_3", "3") or 0) if form == "1040" != expected else 0
    if credit:
        conditions.append("education_credit_not_open")
        cites.append(_CITE_EDUCATION)
    if was == "single" and facts.married:
        conditions.append("married_filed_single")
        cites.append(_CITE_SINGLE)
    if was == "head_of_household" and status in ("nonresident", "dual_status"):
        conditions.append("head_of_household_nonresident")
        cites.append(_CITE_HOUSEHOLD)
    if None not in (was, is_) and was != is_:
        conditions.append("other_filing_status")
    closed = residence.choice_closed_by(residency) if form == "1040" != expected else None
    code = ("filed_form_unknown" if form is None else "other_form" if form != expected else
            "dual_status_statement" if status == "dual_status" else "same_form")
    return FormCheck(code=code, filed=form, expected=expected, residency=status, filed_status=was, expected_status=is_,
                     status_answers=facts.status_rests_on.get(was or "", []) if "other_filing_status" in conditions else [],
                     conditions=conditions, statement=joint == "needs_choice", citations=cites, education_credit=credit or None,
                     joint_choice_until=choice_until if "joint_return_without_statement" in conditions else None,
                     joint_reasons=reasons if joint == "not_open" else [],
                     by_choice=couple.section if couple is not None else None,
                     choice_closed=Hint(code=closed[0], params=closed[1]) if closed is not None else None,
                     test_met_on=met_on if choice in ("first_year_choice_too_early", "first_year_choice_day_unknown") else None)


# ── the documents ────────────────────────────────────────────────────────────
# Form 1042-S (2025), box 1: the income codes with one place on the return whoever received them.
_DIVIDEND_CODES = frozenset({"06", "07", "08", "34", "40", "52", "53", "56"})
_INTEREST_CODES = frozenset({"01", "02", "04", "05", "30", "31", "33", "51", "54"})
_SCHOLARSHIP_CODE = "16"
_EXEMPT_BY_TREATY = "04"            # box 3a
_NOT_EXEMPT = frozenset({"", "00"})
# Kinds with no line of their own here and nothing a return would leave out.
_INTEREST_ABROAD = {foreign_papers.INTEREST: "interest", foreign_papers.DEPOSIT: "interest_at_end"}  # in the currency of the account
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
        elif any(b.key == box and b.required for b in DOCUMENT_SPECS[document.kind].boxes):
            self.missing.append((document, box))
        else:
            self.blank.append((document, box))


def _code(document: FactDocument, box: str) -> str:
    raw = document.boxes.get(box)
    text = raw.strip() if isinstance(raw, str) else ""
    return text.zfill(2) if text.isdigit() else text


def _scholarship(d: FactDocument, filed: _Filed, facts: CheckupFacts, unable: _Unables) -> None:
    """Pub. 970 (2025) pp. 5-7: a scholarship is free of tax as far as it pays for tuition, fees, books and equipment, "room and
    board" is not among them, and the taxable part goes on Schedule 1, line 8r, of either form. How it was spent is on no
    form. With a Form 1042-S for a scholarship the school has judged it."""
    paid, granted = (money(d, box) or Decimal(0) for box in ("1", "5"))
    over = irs_round(granted - paid)
    if over > 0 and not filed.get("sched_1", "8r") and not any(
            other.kind == "1042-S" and _code(other, "1") == _SCHOLARSHIP_CODE for other in facts.documents):
        unable.say("scholarship_above_tuition", document_id=d.id, amount=over)


def _document_checks(filed: _Filed, form: str, status: FilingStatus | None, facts: CheckupFacts, split: bool,
                     unable: _Unables, computed: ComputedReturn | None) -> list[DocumentCheck]:
    """A recomputation took every kind of document that was entered, or it would have refused."""
    used, dollars = computed is not None, foreign_interest.dollars(computed.notes) if computed is not None else {}
    main, abroad = _MAIN[form], form == "1040-NR"
    nec = [("sched_nec", f"{row}.{column}") for row in ("1a", "1b", "1c") for column in "abcde"]
    nec_interest = [("sched_nec", f"{row}.{column}") for row in ("2a", "2b", "2c") for column in "abcde"]
    rows = {
        "wages": _Row("wages", [(main, "1a"), (main, "1k")] if abroad else [(main, "1a")]),
        "tax_exempt_interest": _Row("tax_exempt_interest", [(main, "2a")]),
        "interest": _Row("interest", [(main, "2b"), *(nec_interest if abroad else ())]),
        "qualified_dividends": _Row("qualified_dividends", [(main, "3a")]),
        "dividends": _Row("dividends", [(main, "3b"), *(nec if abroad else ())]),
        "withheld_w2": _Row("withheld_w2", [(main, "25a")]),
        "withheld_1099": _Row("withheld_1099", [(main, "25b")]),
        "withheld_other": _Row("withheld_other", [(main, "25g")]) if abroad else
        _Row("withheld_other", [(main, "25c")], less=[("f8959", "24")]),
    }
    skip: set[str] = {"tax_exempt_interest", "qualified_dividends"} if abroad else set()
    if split:  # income of the nonresident part is taxed by its own rules, so a year's total is no measure
        skip |= {"tax_exempt_interest", "interest", "qualified_dividends", "dividends"}
        if any(d.kind in ("1099-INT", "1099-DIV", "1042-S", *foreign_papers.KINDS) for d in facts.documents):
            unable.say("dual_status_amounts_not_compared")
    joint = status == _JOINT
    no_credit = facts.residency is not None and facts.residency.status != "resident"  # then tuition is on no line at all
    for d in facts.documents:
        if d.kind in _SILENT_KINDS:
            continue
        if d.owner != "taxpayer" and not joint and not (d.owner == "joint" and d.kind in foreign_papers.KINDS):
            unable.say("document_owner_not_compared", document_id=d.id)
            continue
        if d.kind in foreign_papers.KINDS and used:  # a nonresident's is on no line
            if d.id in dollars:
                rows["interest"].boxes.append((d, _INTEREST_ABROAD[d.kind], dollars[d.id]))
            continue
        if d.kind == nonresident.SCHOOL_FORM:
            _scholarship(d, filed, facts, unable)
            if no_credit:
                continue
        _place(d, rows, skip, abroad, unable, used)
    if facts.documents_damaged or any(
            p.code in ("document_missing", "document_not_entered", "document_damaged") for p in facts.problems):
        unable.say("documents_incomplete")
    cite = _CITE_NR if abroad else _CITE_1040
    out = [c for name in DOCUMENT_CHECKS if name not in skip and (
        c := _compare(rows[name], filed, facts.documents, cite[name])) is not None]
    for c in out:
        if c.code == "line_not_read" and c.boxes:
            unable.say("document_line_not_read", check=c.check, lines=c.params["lines"])
        if c.check == "wages" and c.code == "return_higher" and (paid := _foreign_pay(facts)) and abs(c.difference + paid) <= 1:
            c.hints = [Hint(code="foreign_pay_on_return", params={"amount": irs_round(paid)})]
    return out


def _foreign_pay(facts: CheckupFacts) -> Decimal:
    """What a return by the choice of a couple has beside the Forms W-2."""
    if facts.facts is None or facts.facts.by_choice is None:
        return Decimal(0)
    return sum((Decimal(str(facts.facts.answers.get(f"{p}.{joint_choice.FOREIGN_PAY}") or 0)) for p in joint_choice.PEOPLE), Decimal(0))


def _place(d: FactDocument, rows: dict[str, _Row], skip: set[str], abroad: bool, unable: _Unables, used: bool) -> None:
    if d.kind == "W-2":
        if d.boxes.get("13_statutory"):  # Schedule C, not line 1a
            unable.say("statutory_wages_not_compared", document_id=d.id)
        else:
            rows["wages"].add(d, "1")
        rows["withheld_w2"].add(d, "2")
    elif d.kind == "1099-INT":
        rows["withheld_1099"].add(d, "4")
        if abroad:  # bank interest is not taxed and not reported unless connected with a business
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
        rows["withheld_other"].add(d, "10")  # the credit, also after box 8 (withheld by others) and box 9 (repaid)
        code, exempt = _code(d, "1"), _code(d, "3a")
        if exempt == _EXEMPT_BY_TREATY and abroad:
            rows["wages"].add(d, "2")  # line 1k holds every treaty-exempt amount, wages of a Form W-2 included
        elif exempt in _NOT_EXEMPT and code in _DIVIDEND_CODES:
            rows["dividends"].add(d, "2")
        elif exempt in _NOT_EXEMPT and code in _INTEREST_CODES:
            rows["interest"].add(d, "2")
        else:
            unable.say("income_code_not_compared", document_id=d.id, income_code=code)
    else:
        if d.kind == "W-2G":
            rows["withheld_1099" if abroad else "withheld_other"].add(d, "4")
        elif "1099" in d.kind:
            box = _WITHHELD_1099.get(d.kind, "4")
            if any(b.key == box for b in DOC_SPECS[d.kind].boxes):
                rows["withheld_1099"].add(d, box)
        if not used:
            waits = {"waits": True} if d.kind in worked_kinds() else {}  # it has a rule, and only the calculation is missing
            unable.say("document_kind_not_compared", document_id=d.id, document_kind=d.kind, **waits)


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


# Work on these visas is work like anybody's: "you must pay social security and Medicare taxes in most cases" (Pub. 519 (2025)
# p. 60). The pay of a diplomat (A) or of an international organization's staff (G) can be exempt, so these are not listed.
_WORK_VISA_RE = re.compile(r"^(?:H\s*-?\s*(?:1B1?|4)|L\s*-?\s*[12]|O\s*-?\s*[13]|TN|TD|E\s*-?\s*[123])(?![0-9A-Z])")


def _fica(facts: CheckupFacts, history: FilingHistory, on_return: bool, unable: _Unables) -> FicaCheck:
    """Boxes 4 and 6 against the visa timeline. The exemption is a nonresident's, for the own F, J, M or Q status. Empty
    boxes show no tax held back, which is how the Form W-2 of someone who owes none looks. Whom it does not concern is known
    before the residency is."""
    out = FicaCheck()
    residency, year = facts.residency, facts.year
    whole = _days(date(year, 1, 1), None, year)
    names: list[str] = []
    own, family, visit, enrolled = set(), set(), set(), set()
    for p in facts.statuses:
        days = _days(p.start, p.end, year)
        if days and p.name not in names:
            names.append(p.name)
        if p.student:
            enrolled |= days
        if fica_principal_status(p.name):
            own |= days
        elif calc.FICA_DEPENDANT_STATUS_RE.match(p.name.strip().upper()):
            family |= days
        elif calc._visitor_status(p.name):
            visit |= days
    if not own and not family and (names or residency is not None):
        work = bool(names) and all(_WORK_VISA_RE.match(n.strip().upper()) for n in names)
        out.code, out.params = ("work_visa", {"statuses": names}) if work else ("no_such_visa", {})
        return out
    w2s = [d for d in facts.documents if d.kind == "W-2"]
    schools = {same_name(d.payer) for d in facts.documents if d.kind == nonresident.SCHOOL_FORM and d.owner == "taxpayer"} - {""}
    if not any(d.owner == "taxpayer" for d in w2s):
        out.code = "no_form_w2"
    if residency is None or (residency.result is not None and residency.result.get("definitive") is False) or (
            residency.status == "dual_status" and residency.starting_date is None):
        out.code = out.code or "residency_not_settled"
        if any(money(d, b) for d in w2s for b in ("4", "6")):
            unable.say("fica_not_settled")
        return out
    abroad = {"nonresident": whole, "resident": set()}.get(residency.status)
    if abroad is None:
        abroad = {d for d in whole if d < residency.starting_date.toordinal()}
    began = min(p.start for p in facts.statuses).toordinal()
    exempt = own & abroad
    # A visit is no time worked, and neither is the time before the first status. Any other day counts against it.
    idle = (visit & abroad) | {d for d in whole if d < began}
    for d in w2s:
        taxed = money(d, "4") or money(d, "6")
        if d.owner != "taxpayer":
            if taxed:
                unable.say("fica_spouse_not_checked", document_id=d.id)
            continue
        jobs = [_days(j.start, j.end, year) for j in facts.jobs if d.payer and same_name(j.name) == same_name(d.payer)]
        worked = (set().union(*jobs) if jobs else whole) - idle
        rest = worked - exempt
        # With the status in that time, it is residency that ends the exemption.
        because = "resident_not_exempt" if rest & own else "family_not_exempt" if rest & family else "status_not_exempt"
        base: dict[str, Any] = {"document_id": d.id, "exempt": _held(facts, worked & exempt), "due": _held(facts, rest)}
        if worked & exempt:
            out.findings.append(_fica_finding(d, worked, exempt, base, because, history, on_return, year) if taxed else
                                FicaFinding(**base, code="nothing_withheld", params={"because": because} if base["due"] else {}))
        elif taxed:
            out.findings.append(FicaFinding(**base, code=because, conditions=["other_exemptions_not_checked"]))
        elif base["due"] and rest <= enrolled:
            out.findings.append(FicaFinding(**base, params={"because": because}, code=(
                "nothing_withheld_at_school" if same_name(d.payer) in schools else "nothing_withheld_student")))
        elif base["due"]:
            out.findings.append(FicaFinding(**base, code="nothing_withheld_while_due", params={"because": because},
                                            conditions=["other_exemptions_not_checked"]))
    back = [f for f in out.findings if f.code == "withheld_while_exempt"]
    if any(f.amount for f in back):
        out.route = list(FICA_ROUTE)
    elif back:
        out.route = list(FICA_REPAID)
    if out.findings and not any(f.code in ("split_needed", "split_over_boxes", "document_box_missing") for f in out.findings):
        out.withheld, out.repaid, out.amount = (
            sum((getattr(f, name) or Decimal(0) for f in back), Decimal(0)) for name in ("withheld", "repaid", "amount"))
    return out


def _held(facts: CheckupFacts, days: set[int]) -> list[Period]:
    """These days, by the status held on them. Days without a recorded one are left out."""
    held: dict[str, set[int]] = {}
    for p in facts.statuses:
        held.setdefault(p.name, set()).update(_days(p.start, p.end, facts.year) & days)
    return sorted((span for name, some in held.items() for span in _spans(some, name)), key=lambda s: s.start)


def _fica_finding(d: FactDocument, worked: set[int], exempt: set[int], base: dict[str, Any], because: str,
                  history: FilingHistory, on_return: bool, year: int) -> FicaFinding:
    social, medicare = money(d, "4"), money(d, "6")
    mine = worked & exempt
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
    withheld, repaid = social + medicare, history.fica_repaid.get(d.id, Decimal(0))
    if repaid > withheld:
        conditions.append("repaid_more_than_withheld")
    elif not withheld:  # all of it belongs to the time when these taxes are due: nothing to ask this employer for
        return FicaFinding(**base, code="nothing_withheld_while_exempt", params={"because": because})
    return FicaFinding(**base, code="withheld_while_exempt", social_security=social, medicare=medicare, withheld=withheld,
                       repaid=repaid, additional_medicare=extra or None, conditions=conditions,
                       amount=max(Decimal(0), withheld - repaid))


# ── deadlines ────────────────────────────────────────────────────────────────
# Pub. 17 (2025), ch. 1, Filing late: an electronically filed return is on time when "the authorized electronic return
# transmitter postmarks the transmission by the due date", and the IRS says some days later that it was accepted. A filing
# date no further than this behind the due date may be that later day.
_ACCEPTED_AFTER = timedelta(days=5)


def first_payment_day(year: int) -> date:
    """Tax cannot be paid with a return, or after it, before the year is over."""
    return date(year + 1, 1, 1)


def postponed_days(year: int) -> tuple[date, date]:
    """The first and the last day that a notice about a disaster can have given for the return of ``year``: after April 15, and
    "a period of up to 1 year" (IRC 7508A(a)) after December 15, the last day that Form 4868 or a letter from abroad gives."""
    return date(year + 1, 4, 16), date(year + 2, 12, 31)


class _Reading(NamedTuple):
    """The facts behind the days. One that is open is read both ways, and each of them only makes a day later."""

    june: bool = False              # a nonresident without wages under withholding: IRC 6072(c)
    abroad: bool = False            # two more months to file: 26 CFR 1.6081-5(a)(5)
    extended: bool = False          # six more months with Form 4868: 26 CFR 1.6081-4
    letter: bool = False            # and two more by letter from abroad: Pub. 54 (12-2025), p. 6
    form_2350: bool = False         # abroad, and more time to meet a test for the foreign earned income exclusion
    disaster: bool = False          # more time by a notice of the IRS: IRC 7508A
    postponed: date | None = None   # the day it named. None: not known, so the most that the law allows
    paid_later: bool = False        # the notice was about the tax due on the 15th as well
    weekend: bool = False           # IRC 7503 also moves the end of the three years for tax withheld and prepaid
    joint: date | None = None       # the latest that the last day for a joint return after a separate one can be


# Only a paper that the person has names the day: Later.until is None.
_UNDATED = frozenset({"disaster", "form_2350"})


class _Days(NamedTuple):
    counted: date       # an early return counts as filed on this day: IRC 6513(a). Neither a weekend nor more time moves it
    paid: date          # tax withheld, estimated tax and an early payment count as paid on this one
    more: timedelta     # so much more than three years before a claim a payment is in reach: IRC 6511(b)(2)(A)
    chapter_24: date    # and tax withheld on wages, pensions and by backup withholding counts as paid on this one: 6513(b)(1)
    due: date           # the last day to send the return without having asked for more time
    extended: date      # and with Form 4868
    last: date          # the one of the two that this person had
    interest: date      # interest runs from here
    free: date          # and tax paid by this day has none: a weekend counts here


def _after(day: date, years: int, more: timedelta = timedelta(0)) -> date:
    return date.fromisoformat(_plus_years((day + more).isoformat(), years))


def _days_of(r: _Reading, year: int) -> _Days:
    known, april, june = law(year).deadlines, date(year + 1, 4, 15), date(year + 1, 6, 15)
    counted, six_months = (june, date(year + 1, 12, 15)) if r.june else (april, date(year + 1, 10, 15))
    # Notice 2020-23 put the return for 2019 on July 15, that of a nonresident without wages too: that year has no day in June.
    printed = date.fromisoformat((getattr(known, "nonwage_1040nr_due_date", None) if r.june else None) or known.filing_due_date)
    chapter_24 = date.fromisoformat(_refund_window_anchor(year, known.filing_due_date))  # April 15, but for 2019 and 2020
    paid = max(chapter_24, counted)
    due = max(printed, calc._roll_7503(june)) if r.abroad else printed
    extended = max(due, calc._roll_7503(six_months))
    last = extended if r.extended else due
    # Two times that run together are not added: IRM 25.6.1.5, "do not count the same days twice".
    reach = max([paid, *([june] if r.abroad else []), *([six_months] if r.extended else [])])
    if r.letter or r.form_2350:
        # Form 2350 (2025), p. 3: "up to 90 days after the end of the year following the year you moved" is the most.
        longer = date(year + 2, 3, 31) if r.form_2350 else date(year + 1, 12, 15)
        last = extended = max(extended, calc._roll_7503(longer))
        reach = max(reach, longer)
    interest = paid
    if r.disaster:
        new = r.postponed or _after(last, 1)
        last, reach = max(last, new), max(reach, new)
        due, extended = (due, last) if r.extended else (last, max(extended, last))
        interest = max(paid, new) if r.paid_later else paid
    return _Days(counted, paid, reach - paid, chapter_24, due, extended, last, interest, max(printed, interest))


# What is not known about the last day for a claim. It is no gap of the checkup while there is nothing to claim.
_ABOUT_A_CLAIM = frozenset({
    "filed_date_unknown", "extension_unknown", "abroad_unknown", "disaster_unknown", "due_date_depends_on_wages"})


def _wages(lines: _Filed, form: str | None) -> bool | None:
    """Whether the return has wages, or tax withheld from them. None: neither is there, and one of the two lines is not known."""
    said = [lines.get(_MAIN[form], n) if form else None for n in ("1a", "25a")]
    return True if any(said) else None if None in said else False


class _Calendar:
    """The days of one return, by what is known (``known``) and with each open fact that would make them later (``open``).
    ``unsent``: a first return that is still to be sent. Today counts as the day of sending."""

    def __init__(self, filed: FiledReturn, lines: _Filed, given: CheckupFacts, history: FilingHistory, year: int, today: date,
                 unsent: bool = False, computed: ComputedReturn | None = None):
        """``computed``: what the facts lead to. A joint return in place of a separate one has a last day of its own."""
        self.lines, self.history, self.year, self.today, self.unsent = lines, history, year, today, unsent
        self.form = filed.form if filed.ok else None
        was = STATUS_OF_BOX.get(filed.filing_status or "") if filed.ok else None
        self.was_joint = was == _JOINT
        self.to_joint = not unsent and was not in (None, _JOINT) and computed is not None and computed.filing_status == _JOINT
        self.maybe_joint = not unsent and was not in (None, _JOINT) and computed is None and bool(given.married)
        self.gaps = _Unables()
        day = today if unsent else history.filed_on
        if day is None:
            self.gaps.say("filed_date_unknown")
        elif day <= date(year, 12, 31) or day > today:
            self.gaps.say("filed_date_impossible")
            day = None
        self.filed_on = day
        self.years = law(year).deadlines.refund_statute_of_limitations
        self.known, self.open = self._read(filed, given)
        self.first = _days_of(self.known, year)
        self.late = day is not None and day > self.first.last   # by what is known
        if "disaster" in self.open:
            # Somebody who sent it in time is not asked about a disaster: :meth:`deadlines` says it beside the interest.
            self.open["disaster"]["paid_later"] = self.late
        self.latest = self._with(*self.open)
        self.late_for_sure = self.late and day > _days_of(self.latest, year).last
        self._say_what_is_open()

    def _with(self, *whys: str) -> _Reading:
        return self.known._replace(**{name: value for why in whys for name, value in self.open[why].items()})

    def _read(self, filed: FiledReturn, given: CheckupFacts) -> tuple[_Reading, dict[str, dict[str, Any]]]:
        history, known, open_ = self.history, {"extended": bool(self.history.extended)}, {}
        status = _status(given)     # Pub. 519 (2025), p. 48: that on December 31 decides
        if status in (None, "nonresident") and not _both_residents(filed, given, history):
            wages = _wages(self.lines, self.form)
            if wages:
                pass
            elif status is None:
                open_["nonresident"] = {"june": True}
            elif wages is None:
                open_["wages"] = {"june": True}
            elif self.form == "1040":
                open_["other_form"] = {"june": True}
            else:
                known["june"] = True
            if wages is None and (self.form == "1040-NR" or self.form and status):
                self.gaps.say("due_date_depends_on_wages")
        if history.extended is None:
            open_["extension"] = {"extended": True}
        self.two_months = _two_months(filed, given, history)
        # Form 4868 runs from April 15 as well, so with it the two months add nothing. What the IRS gives beyond the two matters
        # to a return that came after them.
        if history.abroad is not False and self.two_months != "no":
            on, sure = self.filed_on or self.today, _Reading(**known)
            if history.extended is not False and on > _days_of(sure._replace(extended=True), self.year).last:
                open_["abroad_letter"] = {"extended": True, "letter": True}
            if on > _days_of(sure._replace(abroad=True), self.year).last:
                open_["form_2350"] = {"form_2350": True}
        if history.abroad is not False and not history.extended and self.two_months != "no":
            if history.abroad is None:
                open_["abroad"] = {"abroad": True}
            elif self.two_months == "yes":
                known["abroad"] = True
            else:
                open_["abroad_left" if self.two_months == "left" else "abroad_residency"] = {"abroad": True}
        first, last = postponed_days(self.year)
        if history.disaster and history.disaster_until is not None and first <= history.disaster_until <= last:
            # Example 6 of 26 CFR 301.7508A-1(f): a time that began after April 15 moves the day that Form 4868 gave, and
            # interest still runs from April 15. A return that was due on April 15 itself was postponed with its tax.
            plain = history.extended is False and not history.abroad
            known |= {"disaster": True, "postponed": history.disaster_until, "paid_later": plain}
            if not plain:
                open_["disaster_payment"] = {"paid_later": True}
        elif history.disaster is not False:
            open_["disaster"] = {"disaster": True}
        if self.today > self.joint_until:   # before that day is over it is the only one that is named
            open_["joint_day"] = {"joint": joint_choice.joint_closed(self.year, given.residency, _wages(self.lines, self.form))}
        if self.unsent:     # IRM 25.6.1.8.5 says it for a first return
            known["weekend"] = True
        else:
            open_["weekend"] = {"weekend": True}
        return _Reading(**known), open_

    def _say_what_is_open(self) -> None:
        history, say = self.history, self.gaps.say
        if self.late:
            if "extension" in self.open:
                say("extension_unknown")
            if history.abroad is None and self.open.keys() & {"abroad", "abroad_letter", "form_2350"}:
                say("abroad_unknown")
            if "disaster" in self.open:
                say("disaster_unknown")
            readings = [self.known, *(self._with(why) for why in self.open if why not in _UNDATED)]
            for day in sorted({_days_of(r, self.year).last for r in readings}):
                if day < self.filed_on <= day + _ACCEPTED_AFTER:
                    say("filed_just_after_due", filed_on=self.filed_on.isoformat(), due=day.isoformat())
        if history.abroad and self.two_months == "no" and not history.extended and (self.late or self.filed_on is None):
            say("abroad_not_counted")

    @property
    def joint_until(self) -> date:
        return joint_choice.joint_until(self.year)

    # ── a claim, in one reading ──
    def claim(self, r: _Reading) -> date:
        """Three years from filing. A return sent after the 15th counts from the day it was sent, also one sent in time on the
        Monday after a weekend, or with more time. A joint return after a separate one counts as filed on the day the return was due
        (IRC 6013(b)(3)(B)), and cannot come later than :attr:`joint_until`, or what else that day can be."""
        if self.to_joint:
            return r.joint or self.joint_until
        return calc._roll_7503(_after(max(self.filed_on, _days_of(r, self.year).counted), self.years.years_from_filing))

    def choice(self) -> date | None:
        """The last day for the section 6013 choice on an amended joint return, "before the expiration of the period prescribed in
        section 6511(a)" (26 CFR 1.6013-6(a)(4)(i)). After a separate return a joint one has to be open too: :attr:`joint_until`. Section
        7503 moves the last day of an act "within a prescribed period" from a weekend (26 CFR 301.7503-1(a)), and names a claim for
        refund; whether it moves this one is not said, so the earlier day stands."""
        if self.filed_on is None or self.unsent:
            return None
        paid = [p.paid_on for p in self.history.payments or () if first_payment_day(self.year) <= p.paid_on <= self.today]
        last = max([_after(max(self.filed_on, self.first.counted), self.years.years_from_filing),
                    *(_after(day, self.years.years_from_payment) for day in paid)])
        return last if self.was_joint else min(last, self.joint_until)

    def _in_reach(self, r: _Reading, paid_on: date) -> date:
        """The last day on which a claim made in time still reaches tax that counts as paid on ``paid_on``."""
        until = _after(paid_on, self.years.years_from_filing, _days_of(r, self.year).more)
        return calc._roll_7503(until) if r.weekend else until

    def prepaid(self, r: _Reading) -> date:
        """Of tax withheld and estimated tax. After a return sent in time it is that of the claim (Rev. Rul. 2003-41)."""
        days, claim = _days_of(r, self.year), self.claim(r)
        return claim if self.filed_on <= days.last else min(claim, self._in_reach(r, days.paid))

    def on_1099(self, r: _Reading) -> date:
        return min(self.claim(r), self._in_reach(r, _days_of(r, self.year).chapter_24))

    def claimable(self, r: _Reading, beside: int | None) -> int | None:
        """The most that a claim made today can bring back: IRC 6511(b)(2). None: no limit, or the filing date is not known.
        ``beside``: what was withheld and prepaid without the tax on Forms 1099, less the refund that was sent, which is taken
        out of the latest payments (IRM 25.6.1.5). None: not known."""
        if self.filed_on is None:
            return None
        days, today, limit = _days_of(r, self.year), self.today, self.years
        paid = [(p.tax, max(p.paid_on, days.paid)) for p in self.history.payments or ()
                if first_payment_day(self.year) <= p.paid_on <= today]
        if today > self.claim(r):  # (B): the two years before the claim. No joint return is made after a separate one by then
            if self.to_joint:
                return 0
            return sum(tax for tax, on in paid if today <= calc._roll_7503(_after(on, limit.years_from_payment)))
        withheld = 0
        if today <= self.prepaid(r):
            if not r.june or beside is None or today <= self.on_1099(r):
                return None
            withheld = max(0, beside)
        return withheld + sum(tax for tax, on in paid if today <= self._in_reach(r, on))  # (A)

    # ── the days ──
    def _later(self, day: Callable[[_Reading], date]) -> list[Later]:
        first = day(self.known)
        out = sorted((Later(why=why, until=None if why in _UNDATED else then) for why in self.open
                      if (then := day(self._with(why))) > first), key=lambda item: item.until or date.max)
        def together(*without: str) -> date | None:
            named = [item.until for item in out if item.until is not None and item.why not in without]
            both = day(self._with(*(why for why in self.open if why not in _UNDATED and why not in without)))
            return both if len(named) > 1 and both > max(named) else None
        # The letter goes to December 15, and so does Form 4868 of a nonresident without wages, who has no such letter.
        both = together() or together("abroad_letter")
        return [*out, Later(why="together", until=both)] if both is not None else out

    def deadlines(self, fica: FicaCheck, on_1099: bool) -> list[Deadline]:
        """Every day. :func:`_that_concern` keeps those that matter to this person. ``on_1099``: tax was withheld on a Form 1099,
        or may have been."""
        year, today, sent = self.year, self.today, self.filed_on
        known, out = law(year).deadlines, []
        june = self.known.june or any(change.get("june") for change in self.open.values())

        def add(code: str, day: Callable[[_Reading], date], cites: list[Citation], limit: int | None = None,
                on: date = today, last: Callable[[_Reading], date] | None = None, **params: Any) -> None:
            """``on``: the day that is held against it. ``last``: the last one in time, where ``day`` is no weekday."""
            last = last or day
            passed = on > last(self.latest)
            later = [] if passed and sent is not None and code != "interest_from" else self._later(day)
            whys = {item.why for item in later}
            more = [cite for cite, about in (
                (_CITE_JUNE, {"nonresident", "wages", "other_form"}), (_CITE_ABROAD, {"abroad", "abroad_residency", "abroad_left"}),
                (_CITE_ABROAD_LONGER, {"abroad_letter", "form_2350"}), (_CITE_DISASTER, {"disaster", "disaster_payment"}),
                (_CITE_WEEKEND, {"weekend"}), (_CITE_JOINT_DAY, {"joint_day"})) if about & whys]
            out.append(Deadline(code=code, date=day(self.known), passed=passed, unsure=not passed and on > last(self.known),
                                later=later, params=params, amount_limit=limit, citations=[*cites, *more]))

        def of(name: str) -> Callable[[_Reading], date]:
            return lambda r: getattr(_days_of(r, year), name)

        cite = known.citation_1040nr if self.known.june or self.form == "1040-NR" else known.citation
        cite = [cite if isinstance(cite, Citation) else Citation.model_validate(cite)]
        cite += [_CITE_ABROAD] * self.known.abroad + [_CITE_DISASTER] * self.known.disaster
        # What is not known about Form 4868 moves the day the return was due. Once it is known, that form has a day of its own.
        add("return_due", of("due" if self.known.extended else "last"), cite, on=sent or today)
        add("extended_due", of("extended"), cite, on=sent or today)
        # A return sent in time raises no question about a disaster, so what one would change is a sentence, and no open point.
        # Only a notice for a payment due on April 15 moves this day, and with an answer that is settled or a point of its own.
        add("interest_from", of("interest"), [_CITE_INTEREST], last=of("free"),
            **({"disaster": "unknown"} if "disaster" in self.open and not self.late else {}))
        if any(f.code == "split_needed" or f.amount for f in fica.findings):  # nothing is left to claim once it was all repaid
            until = date.fromisoformat(_refund_window_expiry(year, known.filing_due_date, self.years.years_from_filing))
            add("fica_claim", lambda r: until, [_CITE_FICA_WINDOW])
        if sent is None:
            return out
        if self.unsent:     # it is its own claim, for what was withheld and prepaid: IRC 6511(b)(2)(A)
            def reach(paid: str) -> Callable[[_Reading], date]:
                return lambda r: self._in_reach(r, getattr(_days_of(r, year), paid))

            counted = self.first.paid + self.first.more
            add("refund_claim", reach("paid"), [_CITE_NEVER_FILED, _CITE_NEXT_DAY], counted_from=counted.isoformat(),
                weekend=reach("paid")(self.known) != _after(counted, self.years.years_from_filing))
            if june and on_1099:
                add("refund_claim_1099", reach("chapter_24"), [_CITE_1099, _CITE_NEVER_FILED])
            return out
        if not self.late:   # in time by the earliest day, so what would make that day later does not matter
            add("filed_on_time", lambda r: self.first.last, cite, filed_on=sent.isoformat())
        # Not considered: more time for a disability, bad debts and the foreign tax credit, and a disaster at the end of the
        # three years.
        if self.to_joint:
            add("refund_claim_joint", self.claim, [_CITE_JOINT_AFTER], counted_from=date(year + 1, 4, 15).isoformat())
        else:
            add("refund_claim", self.claim, [_CITE_WINDOW], counted_from=max(sent, self.first.counted).isoformat())
            if self.maybe_joint:  # nobody knows yet what the new return is, and a joint one has less time
                add("refund_claim_joint", lambda r: r.joint or self.joint_until, [_CITE_JOINT_AFTER], counted_from=date(year + 1, 4, 15).isoformat())
        claim = self.claim(self.known)
        if self.prepaid(self.known) < claim:
            add("refund_claim_prepaid", self.prepaid, [_CITE_WINDOW])
        if june and on_1099 and self.on_1099(self.known) < self.claim(self.latest):
            add("refund_claim_1099", self.on_1099, [_CITE_1099, _CITE_WINDOW])
        paid = []
        for payment in sorted(self.history.payments or (), key=lambda p: p.paid_on):
            if first_payment_day(year) <= payment.paid_on <= today:
                paid.append(payment)
            else:
                self.gaps.say("payment_date_impossible", paid_on=payment.paid_on.isoformat())
        for payment in paid:
            two_years = calc._roll_7503(_after(payment.paid_on, self.years.years_from_payment))
            if two_years > claim and not self.to_joint and not any(d.code == "refund_claim_payment" and d.date == two_years for d in out):
                within = sum(p.tax for p in paid if p.paid_on >= payment.paid_on)
                add("refund_claim_payment", lambda r, day=two_years: day, [_CITE_WINDOW], limit=within,
                    counted_from=payment.paid_on.isoformat())
        return out


def _two_months(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory) -> str:
    """Whether the two months of 26 CFR 1.6081-5(a)(5) are for this person when they lived abroad, or for one of a couple on a
    joint return (Pub. 54 (12-2025), p. 6), whoever of the two is entered first. "yes": a citizen or a green card holder. "left":
    a resident by days, who may be none any more in April of the next year. "open": residency is not settled. "no": a
    nonresident."""
    own, status = facts.residency, _status(facts)
    found = {"open" if own is None else "no" if status == "nonresident" else
             "yes" if own.citizen or own.result is None or own.result.get("is_lawful_permanent_resident") else "left"}
    if filed.ok and STATUS_OF_BOX.get(filed.filing_status or "") == _JOINT:
        found.add("yes" if facts.spouse_us_person else {None: "open", "nonresident": "no"}.get(facts.spouse, "left"))
    if _both_residents(filed, facts, history):
        found.add("left")
    return next(kind for kind in ("yes", "left", "open", "no") if kind in found)


class DueDays(NamedTuple):
    """The last day to send the return, as far as it is certain. What else the page asks about the history hangs on it."""

    due: date
    abroad: date | None     # for somebody who lived abroad. None: the two months are not for this person
    abroad_sure: bool       # they are, once the person says so: not where residency is open or by days alone
    extended: date          # with Form 4868


def due_days(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory | None = None) -> DueDays:
    history, year = history or FilingHistory(), facts.year
    sent = filed if filed.ok and filed.year == year else FiledReturn(ok=False)
    given = _as_sent(facts, sent, history)
    plain = history.model_copy(update={"extended": False, "abroad": False, "disaster": False})
    calendar = _Calendar(sent, _Filed(sent, year), given, plain, year, date.max)
    return DueDays(calendar.first.due, _days_of(calendar.known._replace(abroad=True), year).due if calendar.two_months != "no" else None,
                   calendar.two_months == "yes", calendar.first.extended)


def days_of(filed: FiledReturn, facts: CheckupFacts, history: FilingHistory, today: date, computed: ComputedReturn | None = None,
            *, unsent: bool = False) -> tuple[_Calendar, list[Deadline]]:
    """The calendar of a return and every day of it, as :func:`checkup` has them. ``unsent``: see :class:`_Calendar`."""
    year, lines = facts.year, _Filed(filed, facts.year)
    if not unsent:
        facts = _as_sent(facts, filed, history)
        history, _ = _counted_once(lines, computed, history, year)
    calendar = _Calendar(filed, lines, facts, history, year, today, unsent, computed)
    return calendar, calendar.deadlines(FicaCheck(), _withheld_on_1099(lines, filed.form if filed.ok else None, computed) != 0)


def _withheld_on_1099(lines: _Filed, form: str | None, computed: ComputedReturn | None) -> int | None:
    """Line 25b, as filed or as worked out again, whichever is more. None: not known."""
    said = [lines.get(_MAIN[form], "25b")] if form is not None else []
    if computed is not None:
        said.append(line.amount if (line := computed.forms[_MAIN[computed.form]].get("25b")) is not None else 0)
    return max((amount for amount in said if amount is not None), default=None)


def _beside_1099(computed: ComputedReturn | None, history: FilingHistory) -> int | None:
    """For :meth:`_Calendar.claimable`: line 33 of the new Form 1040-NR without line 25b, less the refund that was sent."""
    if computed is None or computed.form != "1040-NR":
        return None
    total, on_1099 = (line.amount if (line := computed.forms["f1040nr"].get(n)) is not None else 0 for n in ("33", "25b"))
    return total - on_1099 - (history.refund_received or 0) if on_1099 else None


def _that_concern(dates: list[Deadline], history: FilingHistory, claim: bool, unpaid: bool) -> list[Deadline]:
    """No day that is over without harm, no extension nobody asked for, no last day to claim when there is nothing to claim,
    and a day for paying only while tax is open."""
    on_time = [d for d in dates if d.code == "filed_on_time"]
    left_out = {"filed_on_time": True, "return_due": bool(on_time), "extended_due": bool(on_time) or not history.extended,
                "interest_from": not unpaid}
    return on_time + [d for d in dates if not left_out.get(d.code, d.code.startswith("refund_claim") and not claim)]


# ── the four amounts ─────────────────────────────────────────────────────────
def _outcome(net: int) -> Outcome:
    return Outcome(kind="refund" if net > 0 else "owed" if net < 0 else "even", amount=abs(net))


# Instructions for Form 1040 (2025), p. 63: the choice of line 36 "can't be changed later", and p. 65: the penalty of line 38
# is a figure of the person, or of the IRS when the line is left blank.
_CARRIED = {"36": "persons_choice", "38": "penalty_not_figured"}


def _carried(computed: ComputedReturn, filed: _Filed, form: str) -> tuple[ComputedReturn, list[NotCompared]]:
    """The new figures with lines 36 and 38 as filed, and lines 35a and 37 as they follow from them."""
    theirs, main = _MAIN[form], _MAIN[computed.form]
    taken = {line: amount for line in _CARRIED if (amount := filed.get(theirs, line))}
    if not taken:
        return computed, []
    s = Sheet(computed.year)
    s.forms = {key: dict(rows) for key, rows in computed.forms.items()}
    for line, amount in taken.items():
        s.put(main, line, amount, "document", "as_filed", [Ref(form=theirs, line=line)])
    s.derive(main, "37")
    _, expr, reads = _relation(main, computed.year, "35a")
    refund = _evaluate(main, computed.year, expr, {name: s.amount(main, name) for name in reads})
    s.put(main, "35a", max(0, refund), "calculation", "subtract" if len(taken) == 1 else "calculate",
          [Ref(form=main, line=name) for name in reads if s.amount(main, name)])
    rows = {name: line for name, line in s.forms[main].items() if line.amount or name not in ("35a", "37")}
    s.forms[main] = {f.line: rows[f.line] for f in _pack(main, computed.year).fields if f.line in rows}  # as printed
    outcome = _outcome(s.amount(main, "33") - s.amount(main, "24") - sum(taken.values()))
    return computed.model_copy(update={"forms": s.forms, "outcome": outcome}), [
        NotCompared(form=theirs, line=line, code=_CARRIED[line]) for line in taken]


def _net(t: ReturnTotals) -> int:
    """Total payments less total tax. The penalty is inside line 37."""
    return t.overpaid - max(0, t.owed - t.penalty)


def _as_return(tax: int, payments: int, first: ReturnTotals | None) -> ReturnTotals:
    """Other totals on the lines of the filed return, with its lines 36 and 38."""
    net, applied, penalty = payments - tax, first.applied if first else 0, first.penalty if first else 0
    return ReturnTotals(total_tax=tax, total_payments=payments, overpaid=max(0, net), applied=applied, penalty=penalty,
                        owed=max(0, penalty - net), outcome=_outcome(net - applied - penalty))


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
    over, applied, owed, penalty = (got[n] or 0 for n in ("34", "36", "37", "38"))
    return ReturnTotals(
        total_tax=got["24"], total_payments=got["33"], overpaid=over, applied=applied, owed=owed, penalty=penalty,
        outcome=_outcome(-owed if owed else over - applied - penalty)), blank


class _Books(_Model):
    """What went back and forth with the IRS after the return was sent."""

    paid: list[int] = Field(default_factory=list)  # each payment without interest and penalties, but with that of line 38
    silent: list[int] = Field(default_factory=list)  # of each, what may hold interest that nobody named
    kept: int = 0            # lines 36 and 38 of the filed return
    sent: int = 0            # of the refund: received, or used for another debt
    awaited: int = 0         # of the refund: not issued yet
    open: str | None = None  # the code of what is not known about the refund

    def balance(self, net: int) -> int:
        """What is open, + to the person, when total payments less total tax should have been ``net``. Lines 16 to 21 of
        Form 1040-X work it out in the same way, but for the penalty of line 38, which that form leaves out."""
        return net + sum(self.paid) - self.kept - self.sent

    def due(self, first: ReturnTotals) -> int:
        """What line 37 of the filed return asked for."""
        return max(0, self.kept - _net(first))

    @property
    def sums(self) -> list[int]:
        """What was paid in all: before the first payment, and after each."""
        return [0, *itertools.accumulate(self.paid)]


def _paid(history: FilingHistory) -> int:
    return sum(p.amount for p in history.payments or ())


def _said(history: FilingHistory) -> int | None:
    """The outcome as the paper about the change prints it, + to the person."""
    paper = history.irs_adjusted
    return None if paper is None or paper.overpaid is None and paper.owed is None else (paper.overpaid or 0) - (paper.owed or 0)


def _charges(history: FilingHistory, books: _Books) -> list[int]:
    """The interest and penalties a bill can have in it, as far as they were named: none, those of one payment, or all."""
    return [0, *(p.interest for p in history.payments or () if p.interest), _paid(history) - sum(books.paid)]


def _books(first: ReturnTotals, changed: ReturnTotals | None, history: FilingHistory) -> _Books:
    """Line 37 asks for the penalty of line 38 too, so a payment without interest and penalties still has that one in it.
    In a payment with the return it is what is over the tax. In a later one, whoever is asked for the penalties counts it, or
    leaves it out because the return itself shows it: then the payments come to just what was due only without it."""
    payments = sorted(history.payments or (), key=lambda p: (p.kind != "with_return", p.paid_on))
    with_return = [p for p in payments if p.kind == "with_return"]
    penalty, asked, silent = min(first.penalty, first.owed), first.owed, []
    if all(p.interest is None for p in with_return):
        penalty -= max(0, min(penalty, sum(p.amount for p in with_return) - (first.owed - penalty)))
    for p in payments:
        over = p.amount
        if p.kind == "with_return":  # up to line 37 it is what the return itself asked for
            over, asked = max(0, over - asked), max(0, asked - over)
        silent.append(over if p.interest is None else 0)

    def reading(inside: int) -> _Books:
        paid = []
        for p in payments:
            mine = min(inside, p.interest or 0)
            inside -= mine
            paid.append(p.tax + mine)
        return _refund(first, changed, history, _Books(paid=paid, silent=silent, kept=first.applied + first.penalty), len(with_return))

    # What settles the return in force counts more than the outcome on the paper, and that more than what settled the return
    # as it was filed; the first of two equals is taken.
    return max((reading(penalty), reading(0)), key=lambda b: (
        b.balance(_net(changed or first)) == 0, changed is not None and _explained(first, changed, b, history, [0]) is not None,
        0 < b.due(first) in b.sums))


def _counted_once(filed: _Filed, computed: ComputedReturn | None, history: FilingHistory, year: int) -> tuple[FilingHistory, int]:
    """The history without the payment made with the extension, and how much that was. Total payments hold it already: line 10
    of Schedule 3 takes "any amount you paid with Form 4868" (Instructions for Form 1040 (2025), p. 117), and Form 1040-X
    has it on line 16 once (Instructions, p. 9). So one that was sent before the return and comes to just that is the same
    money. Interest is no part of such a payment."""
    known = computed.forms.get("sched_3", {}).get("10") if computed is not None else None
    amounts = {amount for amount in (filed.get("sched_3", "10"), known.amount if known is not None else 0) if amount}
    due = date.fromisoformat(law(year).deadlines.filing_due_date)
    before = [p for p in history.payments or () if not p.interest and (
        p.paid_on < history.filed_on if history.filed_on is not None else p.paid_on <= due)]
    same = [p for p in before if p.amount in amounts][:1] or (before if sum(p.amount for p in before) in amounts else [])
    if not same:
        return history, 0
    left = [p for p in history.payments or () if not any(p is other for other in same)]
    return history.model_copy(update={"payments": left}), sum(p.amount for p in same)


def _refund(first: ReturnTotals, changed: ReturnTotals | None, history: FilingHistory, books: _Books, with_return: int) -> _Books:
    """What became of the refund. The IRS can change a return before the refund goes out or after, and before or after more
    tax was paid. Any of these amounts explains itself; another one needs a reason. ``with_return``: how many of the
    payments went with it."""
    usual, after = [max(0, first.overpaid - books.kept)], (0, with_return, len(books.paid))
    if changed is not None:
        usual += [max(0, _net(changed) - books.kept + books.sums[n]) for n in after]
    received, why = history.refund_received, history.refund_difference
    if received is None:  # what may only be interest in a payment is no refund that somebody could name
        sure = [usual[0], *(amount - sum(books.silent[:n]) for amount, n in zip(usual[1:], after))]
        books.open = "refund_received_unknown" if any(amount > 0 for amount in sure) else None
        return books
    larger, two, said = {a for a in usual if a > received}, history.irs_changed and history.amended_before, _said(history)
    books.sent = received

    def on_paper(sent: int) -> bool:
        """The outcome the paper prints counts this very refund. A refund between two changes shows up nowhere else."""
        left = 0 if changed is None else _net(changed) - books.kept - sent
        return bool(said) and any(left + paid - said in _charges(history, books) for paid in books.sums)

    if why == "not_yet_issued" and larger:
        books.awaited = max(0, usual[-1] - received)
    elif why == "treasury_offset" and (larger or two):
        # On a paper with a refund, that one is the last part of what was sent, after the refund of the return or alone.
        borne_out = {a for a in larger if on_paper(a) or said and said > 0 and a - said in (0, usual[0])}
        possible = borne_out or (set() if two else larger)
        if len(possible) == 1:
            books.sent = possible.pop()
        else:
            books.open = "refund_offset_unclear"
    else:
        fits = {max(0, _net(t) - books.kept + paid) for t in (first, changed) if t is not None for paid in books.sums}
        # A refund that is lower by what may be interest says so with the interest: :func:`_unsaid`.
        if received not in fits and not on_paper(received) and not (
                0 < books.balance(_net(changed or first)) <= sum(books.silent)):
            books.open = "refund_difference_unexplained"
    return books


def _unsaid(first: ReturnTotals, changed: ReturnTotals | None, new: ReturnTotals | None, books: _Books,
            history: FilingHistory) -> int:
    """Of the payments, what may hold interest that nobody named. There is none in payments that come to just what was due,
    by the return as filed, as changed or as it should be. Nor in those for a return that is not paid in full yet: "the
    amount will be applied to tax, penalty, and interest, in that order" (Rev. Proc. 2002-26, sec. 3.02). But when the
    return as filed was paid up later, the IRS can have billed the interest on that by itself. What was due between two
    changes is not known."""
    asked, paid = books.due(first), books.sums
    in_time = paid[:1 + sum(p.kind == "with_return" for p in history.payments or ())]
    due = [books.kept + books.sent - _net(t) for t in (changed or first, new) if t is not None]
    settled = [asked] if books.awaited else [asked, *due]  # a refund that is awaited was worked out from the payments
    known = max(n for n, total in enumerate(paid) if n == 0 or total in settled)
    partly = paid[-1] < due[0] and (asked in in_time or paid[-1] < asked) and not (history.irs_changed and history.amended_before)
    return 0 if partly else sum(books.silent[known:])


def _may_be_interest(first: ReturnTotals, changed: ReturnTotals | None, new: ReturnTotals, books: _Books, unsaid: int) -> int:
    """How much it would be: what was paid beyond the tax, by the return that comes closest."""
    beyond = [books.balance(_net(t)) - books.awaited for t in (changed or first, new)]
    if books.due(first):
        beyond.append(next((paid for paid in books.sums if paid >= books.due(first)), 0) - books.due(first))
    return min([over for over in beyond if over > 0] + [unsaid])


def _beyond(first: ReturnTotals, changed: ReturnTotals, books: _Books, history: FilingHistory) -> dict[tuple[int, int], int]:
    """By which refund and which payments the paper can have counted: what its outcome asks for beyond the tax. Lines 16 to
    21 of Form 1040-X print that calculation, and a CP2000 bill works the same way: it can come before the refund or after,
    after other payments, or count nothing but the change."""
    said, out = _said(history), books.sent + books.awaited + books.kept
    if said is None:
        return {}
    refunds = [0, _net(first), out, books.kept]
    if history.irs_changed and history.amended_before:  # a refund of the first change can be among them, not that of the paper
        refunds.append(books.sent + books.kept - (0 if books.awaited else max(0, said)))
    return {(refund, paid): _net(changed) - refund + paid - said for refund in refunds for paid in books.sums}


def _explained(first: ReturnTotals, changed: ReturnTotals, books: _Books, history: FilingHistory,
               charges: Iterable[int]) -> tuple[int, int] | None:
    """The refund and the payments that explain the outcome on the paper to the dollar, the fewest charges first."""
    beyond = _beyond(first, changed, books, history)
    return next((counted for charge in charges for counted, over in beyond.items() if over == charge), None)


def _bill(first: ReturnTotals, changed: ReturnTotals, books: _Books, history: FilingHistory, unsaid: int = 0) -> Hint | None:
    """Why the outcome on the paper is not its total payments less its total tax: it settles what went back and forth
    before. ``unsaid``: what may be interest."""
    said = _said(history)
    if said is None:
        return None
    charges = [*_charges(history, books), books.balance(_net(changed)) - books.awaited if unsaid else 0]
    counted = _explained(first, changed, books, history, charges)
    if counted is not None:
        refund, paid = counted
        if refund > first.penalty:  # that of line 38 alone was never sent to anybody
            return Hint(code="bill_includes_refund", params={"refund": refund})
        return Hint(code="bill_includes_payments", params={"paid": paid}) if paid else None
    beyond, out = _beyond(first, changed, books, history), books.sent + books.awaited + books.kept
    if any(0 < over <= unsaid for over in beyond.values()):
        return None
    more = min((over for (refund, _), over in beyond.items() if refund == out and over > 0), default=0)
    if history.irs_changed and 0 < 2 * more <= -said:  # all that is open, and not more than that again
        return Hint(code="bill_includes_interest", params={"amount": more})
    return Hint(code="bill_not_explained")


def _changed(first: ReturnTotals | None, new: ReturnTotals | None, history: FilingHistory,
             extension: int) -> tuple[ReturnTotals | None, int]:
    """The return as the IRS or an amendment left it, from its total tax and total payments alone, and the payment made
    with an extension if it had to be added. Form 1040-X has it on line 16, not on lines 12 to 15 (Instructions, p. 9), so
    it is easily left out: the typed total is then lower by just that than the first return's, or than the new one when the
    change brought other payments too. It stays out when the outcome on the paper fits the typed total better: the IRS can
    also have taken that payment back. When both totals are known ones, or neither is, only that outcome can show it."""
    paper = history.irs_adjusted
    if paper is None or None in (paper.total_tax, paper.total_payments) or (
            history.irs_changed is False and history.amended_before is False):
        return None, 0
    typed = _as_return(paper.total_tax, paper.total_payments, first)
    if not extension or first is None:
        return typed, 0
    whole = _as_return(paper.total_tax, paper.total_payments + extension, first)
    known = {t.total_payments for t in (first, new) if t is not None}
    if typed.total_payments in known and whole.total_payments not in known:
        return typed, 0
    missing = whole.total_payments in known and typed.total_payments not in known

    def doubt(t: ReturnTotals) -> int:
        books = _books(first, t, history)
        if books.open is not None:  # without the refund, no bill can be explained or found to be wrong
            return 1
        found = _bill(first, t, books, history, _unsaid(first, t, None, books, history))
        return 0 if found is None else {"bill_includes_interest": 1, "bill_not_explained": 2}.get(found.code, 0)

    if _said(history) is not None:
        missing = doubt(whole) <= doubt(typed) if missing else doubt(whole) == 0 < doubt(typed)
    return (whole, extension) if missing else (typed, 0)


def _connection(new: ReturnTotals, before: ReturnTotals, books: _Books, received: int, still_open: int) -> list[Hint]:
    """How the amounts hang together, a sentence each: what was refunded and paid, then what the new figures make of it. A
    refund that is on its way comes by itself, apart from what an amendment moves (Instructions for Form 1040-X, p. 10)."""
    def signed(t: ReturnTotals) -> int:
        return -t.outcome.amount if t.outcome.kind == "owed" else t.outcome.amount

    now, was, paid = signed(new), signed(before), sum(books.paid)
    moves = still_open - books.awaited
    out = []
    if received:
        out.append(Hint(code="received", params={"amount": received}))
    if books.sent > received:
        out.append(Hint(code="used_for_debt", params={"amount": books.sent - received}))
    if books.awaited:
        out.append(Hint(code="on_its_way", params={"amount": books.awaited}))
    if paid:
        out.append(Hint(code="paid", params={"amount": paid}))
    if not out:
        return [Hint(code="new_refund", params={"refund": now}) if now > 0 else
                Hint(code="lowers_what_is_owed" if now > was else "raises_what_is_owed",
                     params={"before": max(0, -was), "after": -now})]
    if not moves:
        return [*out, Hint(code="nothing_moves")]
    if now > 0 or now == 0 and books.sent + books.awaited:
        return [*out, Hint(code="refund_more" if moves > 0 else "refund_less", params={"refund": now, "amount": abs(moves)})]
    return [*out, Hint(code="owed_less" if moves > 0 else "owed_more", params={"owed": -now, "amount": abs(moves)})]


def _more_on_it(filed: _Filed, computed: ComputedReturn, documents: list[FactDocument]) -> bool:
    """The joint return shows more income or withholding than the taxpayer's own documents and answers explain. Whose it is, nobody
    has said."""
    own = {"1a": ("W-2", ("1",)), "2b": ("1099-INT", ("1", "3")), "3b": ("1099-DIV", ("1a",)), "25d": ("W-2", ("2",))}
    lines = computed.forms[_MAIN[computed.form]]
    for name in ("1a", "2b", "3b", "7a", "8", "25d"):
        kind, names = own.get(name, ("", ()))
        papers = [money(d, box) or 0 for d in documents if d.kind == kind for box in names]
        known = max(irs_round(sum(papers, Decimal(0))), lines[name].amount if name in lines else 0)
        if (filed.get("f1040", name) or 0) > known + len(papers):
            return True
    return False


def _others(was: FilingStatus | None, is_: FilingStatus | None, history: FilingHistory, filed: _Filed, given: CheckupFacts,
            computed: ComputedReturn | None) -> str | None:
    """Why the new figures are not of the people who sent the return: then what was paid and refunded says nothing about them.
    A couple of whom only one sent a return has no such trouble, and neither has a joint return that was not open to them and
    that holds the income and the withholding of the taxpayer alone."""
    if None in (was, is_) or (was == _JOINT) == (is_ == _JOINT):
        return None
    if was == _JOINT and given.joint is not None and given.joint.state in ("open", "not_open") and given.documents and all(
            d.owner == "taxpayer" for d in given.documents) and not filed.get("f1040", "26") and not _more_on_it(
            filed, computed, given.documents):
        return None
    if was == _JOINT:
        return "separate_beside_joint"
    return {None: "spouse_return_unknown", True: "spouse_return_left_out"}.get(history.spouse_filed)


class _Claimable(NamedTuple):
    """:meth:`_Calendar.claimable`, in the reading with the latest days and in the one with the earliest."""

    most: int | None = None
    least: int | None = None


def _totals(filed: _Filed, form: str | None, computed: ComputedReturn | None, history: FilingHistory, claimable: _Claimable,
            unable: _Unables, undecided: str | None = None, others: str | None = None) -> tuple[Totals, int | None]:
    """The amounts, and what a claim could bring back. None: the difference is not known. ``undecided``: the one of TOTAL_NOTES
    that says why nobody knows whether a difference is owed (:meth:`_Trace.undecided`). ``others``: :func:`_others`."""
    def mine(form: str, line: str) -> int:
        found = computed.forms.get(form, {}).get(line) if computed is not None else None
        return found.amount if found is not None else 0

    out = Totals(refund_received=history.refund_received, citations=[_CITE_CORRECT, _CITE_WINDOW])
    if form is not None:
        out.as_filed, out.assumed_blank = _as_filed(filed, _MAIN[form], unable)
    first = out.as_filed
    if computed is not None:
        main = _MAIN[computed.form]
        out.recomputed = _as_return(mine(main, "24"), mine(main, "33"), first)
    changed, added = _changed(first, out.recomputed, history, filed.get("sched_3", "10") or mine("sched_3", "10"))
    out.irs_adjusted = changed
    unknown = changed is None and bool(history.irs_changed or history.amended_before)
    if unknown:
        unable.say("adjusted_figures_missing")
    books, unsaid = _Books(paid=[p.tax for p in history.payments or ()]), 0
    if first is not None:
        books = _books(first, changed, history)
        unsaid = _unsaid(first, changed, out.recomputed, books, history)
    received = history.refund_received or 0
    out.refund_offset = max(0, books.sent - received)
    if history.payments is not None:
        out.paid = _paid(history)
        out.interest = out.paid - sum(books.paid)
    if added:
        out.notes.append(Hint(code="extension_payment_added", params={"amount": added}))
    if books.awaited:
        out.notes.append(Hint(code="refund_not_arrived", params={"amount": books.awaited}))
    if changed is not None and first is not None and books.open is None and (
            bill := _bill(first, changed, books, history, unsaid)):
        out.notes.append(bill)
        if bill.code == "bill_not_explained" and out.refund_offset:  # which refund went to the debt was only worked out
            books.open, out.refund_offset = "refund_offset_unclear", 0
    before = changed or first
    if before is None or out.recomputed is None or unknown:
        return out, None
    in_force = books.balance(_net(before))
    same = changed is not None and (changed.total_tax, changed.total_payments) == (
        out.recomputed.total_tax, out.recomputed.total_payments)
    if same:
        out.notes.append(Hint(code="already_changed_by_irs" if history.irs_changed else "already_amended"))
        undecided = None
    if others in TOTAL_NOTES:
        out.notes.append(Hint(code=others))
    elif others:
        unable.say(others)
    # With income or payments of the spouse on the joint return, a difference may not even have the right direction.
    alone = others == "separate_beside_joint" and changed is None and all(
        filed.get(_MAIN[form], n) == mine(_MAIN[computed.form], n) for n in ("9", "33"))
    if not others or same or alone:
        out.difference = _net(out.recomputed) - _net(before)
        out.code = ("no_difference" if out.difference == 0 else
                    "in_your_favour" if out.difference > 0 else "in_the_irs_favour")
    settled = first is not None
    if undecided:
        out.notes.append(Hint(code=undecided))
        settled = settled and not out.difference
    if changed is None and None in (history.irs_changed, history.amended_before):
        unable.say("later_changes_unknown")
        settled = False
    if history.payments is None and in_force < 0:
        unable.say("payment_with_return_unknown")
        settled = False
    if books.open is not None:
        unable.say(books.open)
        settled = False
    if others:
        return out, None if out.difference is None else max(0, out.difference)
    back, rest = max(0, out.difference), books.balance(_net(out.recomputed))
    if settled and unsaid and rest > 0:
        doubt = _may_be_interest(first, changed, out.recomputed, books, unsaid)
        out.notes.append(Hint(code="payment_may_hold_interest", params={"amount": doubt}))
    elif settled:
        out.still_open = rest
        if unsaid:
            out.notes.append(Hint(code="interest_not_answered", params={"amount": unsaid}))
        # What is on its way, or what the change itself brings, needs no claim any more.
        back = max(0, out.still_open - max(0, books.awaited if changed is None else in_force))
        if out.difference:
            out.connection = _connection(out.recomputed, before, books, received, out.still_open)
            spared = min(-in_force, rest - in_force) if history.irs_changed else 0
            if spared > 0:  # the letter still stands, whatever the figures here say
                out.connection = [h for h in out.connection if h.code != "nothing_moves"] + [
                    Hint(code="irs_bill_not_owed", params={"bill": -in_force, "amount": spared})]
        if history.irs_changed and not history.amended_before:
            over = min(-rest, books.sent - max(0, first.overpaid - books.kept))
            if 0 < over <= _SENT_TOO_MUCH_LIMIT:
                out.notes.append(Hint(code="irs_sent_too_much", params={"amount": over}))
                out.citations = [*out.citations, _CITE_SENT_TOO_MUCH]
    most, least = (back if limit is None else min(back, limit) for limit in claimable)
    if most < back:
        out.notes.append(Hint(code="claim_limited", params={"limit": most}) if most else Hint(code="claim_time_passed"))
    if least < most:
        out.notes.append(Hint(code="claim_may_be_late"))
    if undecided:
        pass
    elif out.difference < 0:
        out.direction = "pay"
    elif out.difference and most:
        out.direction = "claim"
    return out, back


def left_after(filed: FiledReturn, history: FilingHistory, year: int, results: Iterable[int | None]) -> list[int | None]:
    """What is still open of each result, + to the person, after the refund that came for the first return and what was paid on it. None:
    the result or what went back and forth is not known, or a payment with Form 4868 stands on the return and not in every result."""
    results, lines = list(results), _Filed(filed, year)
    first = _as_filed(lines, _MAIN[filed.form], _Unables())[0] if filed.ok and filed.form in _MAIN else None
    if first is None or (history.irs_changed, history.amended_before) != (False, False) or lines.get("sched_3", "10") or (
            history.payments is None and _net(first) < 0) or (books := _books(first, None, history)).open is not None:
        return [None] * len(results)
    return [None if result is None else books.balance(result) for result in results]


def _with_treaty(trace: _Trace, form: str, checks: list[DocumentCheck], history: FilingHistory, claimable: _Claimable,
                 others: str | None) -> WithTreaty | None:
    filed, facts = trace.filed, trace.facts
    asked = next((n.params["questions"] for n in trace.computed.notes if n.code == "treaty_not_claimed"), [])
    if not asked:
        return None
    try:
        claimed = facts.model_copy(update={"answers": {**facts.answers, **dict.fromkeys(asked, "claim")},
                                           "unknown": [key for key in facts.unknown if key not in asked]})
        done, _ = _carried(compute_return(claimed), filed, form)
    except OutOfScope:
        return None
    totals, _ = _totals(filed, form, done, history, claimable, _Unables(), None, others)
    again = _Trace(filed, done, trace.status, checks, claimed, trace.split)
    return WithTreaty(questions=asked, recomputed=totals.recomputed, difference=totals.difference, code=totals.code,
                      still_open=totals.still_open, fits=done.form == form and not again.diffs(_Unables()))


# ── the checkup ──────────────────────────────────────────────────────────────
def checkup(filed: FiledReturn, facts: ReturnFacts | CheckupFacts, history: FilingHistory | None = None, *,
            today: date | None = None) -> Checkup:
    """Everything that can be checked. What cannot is in ``unable``, never left out in silence."""
    given, history, today = _given(facts), history or FilingHistory(), today or date.today()
    unable = _Unables()
    year = given.year
    readable = filed.ok and filed.year == year and year in RETURN_YEARS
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
    given = _as_sent(given, compared, history)
    computed, problems = None, list(given.problems)
    stopped = _not_judged(compared, given, history) if year in RETURN_YEARS else _not_this_year(year)
    if stopped is not None:
        problems = [stopped]
    elif given.facts is not None:
        try:
            computed = compute_return(given.facts)
        except OutOfScope as exc:
            problems = exc.problems
    if computed is None:
        unable.say("not_recomputed")
    history, twice = _counted_once(lines, computed, history, year) if year in RETURN_YEARS else (history, 0)
    not_compared: list[NotCompared] = []
    if computed is not None and form is not None:
        computed, not_compared = _carried(computed, lines, form)
    if form is not None and status is None:
        unable.say("filing_status_unknown")

    checks: list[DocumentCheck] = []
    if form is not None:
        split = _status(given) == "dual_status" and not _both_residents(compared, given, history)
        taken = status or (given.facts.filing_status if given.facts else None)
        checks = _document_checks(lines, form, taken, given, split, unable, computed)
    aligned, rows, other_rate, by_average = lines, None, None, None
    if computed is not None and computed.form == form == "1040":
        reading, aligned, rows = _interest_as_filed(lines, computed, given.facts, checks, status, history.interest_in_full)
        if reading is not None and reading.asked:
            other_rate = "asked"
        elif reading is not None:
            with_rates = given.facts.model_copy(update={"filed_rates": reading.rates})
            other_rate, by_average = "used", _interest_abroad(computed)
            given = given.model_copy(update={"facts": with_rates})
            computed, not_compared = _carried(compute_return(with_rates), lines, form)
            checks = _document_checks(lines, form, taken, given, split, unable, computed)
            _, aligned, rows = _interest_as_filed(lines, computed, with_rates, checks, status, True, settled=True)
    diffs: list[LineDiff] = []
    trace = undecided = None
    if computed is not None and form is not None:
        trace = _Trace(aligned, computed, status, checks, given.facts, _status(given) == "dual_status",
                       rows, other_rate == "asked", given.shared_accounts)
        if computed.form != form:
            unable.say("other_form_not_compared")
        else:
            diffs = trace.diffs(unable)
        undecided = trace.undecided(diffs)
    on_return = bool(lines.get("sched_3", "11"))
    arithmetic, checked = _arithmetic(lines)
    fica = _fica(given, history, on_return, unable) if year in RETURN_YEARS else FicaCheck()
    calendar, dates, claimable = None, [], _Claimable()
    if year in RETURN_YEARS:
        calendar = _Calendar(compared, lines, given, history, year, today, computed=computed)
        on_1099, beside = _withheld_on_1099(lines, form, computed), _beside_1099(computed, history)
        dates = calendar.deadlines(fica, on_1099 != 0)
        claimable = _Claimable(*(calendar.claimable(r, beside) for r in (calendar.latest, calendar.known)))
    others = _others(status, computed.filing_status if computed is not None else None, history, lines, given, computed)
    totals, back = _totals(lines, form, computed, history, claimable, unable, undecided, others)
    with_treaty = None if trace is None else _with_treaty(trace, form, checks, history, claimable, others)
    # Interest on what the IRS sent by itself is not expected before it asks for the money: IRC 6404(e)(2).
    by_itself = next((n.params["amount"] for n in totals.notes if n.code == "irs_sent_too_much"), 0)
    unpaid = totals.direction == "pay" if totals.still_open is None else totals.still_open < -by_itself
    undated = calendar.gaps if calendar is not None else ()
    for gap in undated:
        # A disaster can also have moved the day that interest runs from.
        if back != 0 or gap.code not in _ABOUT_A_CLAIM or unpaid and gap.code == "disaster_unknown":
            unable.say(gap.code, **gap.params)
    couple = given.facts.by_choice if given.facts is not None else None
    of_a_couple = status == _JOINT and history.joint_statement and couple is not None and bool(couple.first_year)
    if (given.choice_sent == "made" or of_a_couple) and calendar is not None and calendar.late and not any(
            gap.code.startswith("filed_") for gap in undated):
        unable.say("first_year_choice_late" if calendar.late_for_sure else "first_year_choice_may_be_late",
                   filed_on=calendar.filed_on.isoformat(), due=calendar.first.last.isoformat())
    if twice:
        totals.notes.insert(0, Hint(code="extension_payment_counted_once", params={"amount": twice}))
    if by_average is not None:
        totals.notes.insert(0, Hint(code="other_rate_used", params={"on_return": _interest_abroad(computed), "expected": by_average}))
    deadlines = _that_concern(dates, history, claim=back != 0, unpaid=unpaid)
    return Checkup(
        year=year, form_check=_form_check(compared, lines, given, history, computed, calendar.choice() if calendar is not None else None),
        document_checks=checks,
        arithmetic=arithmetic, arithmetic_checked=checked, line_diffs=diffs, not_compared=not_compared, fica=fica,
        deadlines=deadlines, totals=totals, other_rate=other_rate,
        abroad_as_filed=other_rate == "used" or rows is not None and rows.abroad == "same", with_treaty=with_treaty, computed=computed,
        facts=given.facts if computed is not None else None,
        problems=problems if computed is None else [], unable=list(unable), residency=given.residency)


def _interest_abroad(computed: ComputedReturn) -> int:
    return irs_round(sum(foreign_interest.dollars(computed.notes).values(), Decimal(0)))


def _interest_as_filed(filed: _Filed, computed: ComputedReturn, facts: ReturnFacts, checks: list[DocumentCheck], status: FilingStatus | None,
                       in_full: bool | None, settled: bool = False) -> tuple[filed_interest.Reading | None, _Filed, filed_interest.Rows | None]:
    """Whether line 2b fits another exchange rate, the return with the rows of its Schedule B as they are here, and how they agree.
    ``settled``: the figures already have the rate of the return."""
    papers, boxes = {d.id: d for d in facts.documents}, next((c.boxes for c in checks if c.check == "interest"), [])
    abroad = {n.params["document_id"]: filed_interest.Entry(Decimal(n.params["foreign"]), n.params["currency"], a)
              for n in computed.notes if n.code in ("foreign_interest_counted", "long_deposit_part")
              if (a := foreign_interest.dollars([n])[n.params["document_id"]])}
    us: dict[str, Decimal] = {}
    for r in boxes:
        if (d := papers.get(r.document_id)) is not None and d.kind not in foreign_papers.KINDS and (a := money(d, r.box)):
            us[d.id] = us.get(d.id, Decimal(0)) + a
    aligned, rows = _rows_as_here(filed, computed, abroad, us, settled)
    line, expected = filed.get("f1040", "2b"), computed.forms["f1040"].get("2b")
    alone = status not in (None, _JOINT) and any(papers[i].owner != "taxpayer" for i in (*abroad, *us))
    if not abroad or line is None or expected is None or not boxes or alone:  # a spouse's papers were no part of a return sent alone
        return None, aligned, rows
    return filed_interest.read_rate(line, expected.amount, abroad, us, computed.year, rows=rows, in_full=in_full), aligned, rows


_PAYER_ROW = re.compile(r"(interest|dividend)_(\d+)\.amount")


def _rows_as_here(filed: _Filed, computed: ComputedReturn, abroad: Mapping[str, filed_interest.Entry], us: Mapping[str, Decimal],
                  settled: bool) -> tuple[_Filed, filed_interest.Rows | None]:
    """Schedule B lists payers in any order and in as many rows as one likes, so its rows are compared by their amounts. Second: how the
    rows of Part I agree."""
    there, of_interest = filed.forms.get("sched_b"), None
    if there is None or "sched_b" not in computed.forms:
        return filed, None
    lines = {name: line for name, line in there.lines.items() if _PAYER_ROW.fullmatch(name) is None}
    for part, total in (("interest", "2"), ("dividend", "6")):
        def mine(name: str) -> bool:
            return (found := _PAYER_ROW.fullmatch(name)) is not None and found[1] == part

        ours = [filed_interest.Part(name, line.amount, frozenset(r.document_id for r in line.source.inputs if r.document_id))
                for name, line in computed.forms["sched_b"].items() if mine(name) and line.amount]
        theirs = {name: amount for name in there.lines if mine(name) and (amount := filed.get("sched_b", name))}
        whole = sum(theirs.values())
        known = bool(theirs) and not any(map(mine, there.unread)) and abs((filed.get("sched_b", total) or 0) - whole) <= len(theirs)
        rows = filed_interest.match_rows(theirs, ours, abroad if part == "interest" else {}, us, computed.year, known=known, settled=settled)
        for m in rows.matches:
            if m.how == "same" or settled:
                lines |= {p.line: there.lines[m.theirs[0]].model_copy(update={"amount": p.amount}) for p in m.ours}
            elif len(m.ours) == 1:
                lines[m.ours[0].line] = there.lines[m.theirs[0]].model_copy(update={"amount": sum(theirs[name] for name in m.theirs)})
        used, left, rest = {p.line for p in ours}, rows.left, rows.rest
        if not left:  # rows that nothing here explains
            free = [name for n in range(1, PAYERS[part] + 1) if (name := f"{part}_{n}.amount") not in used]
            lines |= {here: there.lines[name] for here, name in zip(free, rest)}
        elif len(left) == len(rest) and (len(left) == 1 or whole == sum(p.amount for p in ours)):
            by_size = sorted(rest, key=lambda name: theirs[name]), sorted(left, key=lambda p: p.amount)
            lines |= {p.line: there.lines[name] for name, p in zip(*by_size)}
        # Else which row is which is not known, and line 2 or 6 has the difference.
        if part == "interest" and theirs:
            of_interest = rows
    aligned = copy.copy(filed)
    aligned.forms = {**filed.forms, "sched_b": there.model_copy(update={"lines": lines})}
    return aligned, of_interest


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
    if result.year in RETURN_YEARS:
        history, _ = _counted_once(_Filed(filed, result.year), computed, history, result.year)
    if not filed.ok or filed.form is None or filed.year != result.year:
        missing.say("filed_return_not_read")
    if computed is None:
        missing.say("return_not_covered" if any(p.kind == "out_of_scope" for p in result.problems) else "not_recomputed")
    if missing:
        out.missing = list(missing)
        return out
    out.op = "form_1040x" if filed.form == computed.form == "1040" else "amend_1040nr"
    out.form, out.switch = computed.form, filed.form != computed.form
    first, changed, notes = result.totals.as_filed, result.totals.irs_adjusted, {n.code: n for n in result.totals.notes}
    was, is_ = STATUS_OF_BOX.get(filed.filing_status or ""), computed.filing_status
    out.filed_status, out.expected_status = was, is_
    adjusted = bool(history.amended_before or history.irs_changed)
    # The statement alone is a reason to amend: the choice is made with it (26 CFR 1.6013-6(a)(4)).
    repaired = result.form_check.by_choice is not None and "joint_return_without_statement" in result.form_check.conditions
    # What the draft would start from is the return as it stands now: a change of the IRS can be the mistake itself.
    if any(code.startswith("already_") for code in notes):  # its totals are the ones worked out here
        missing.say("already_changed")
    elif (history.amended_before, history.irs_changed) == (False, False) and not (
            out.switch or result.line_diffs or was != is_ or repaired):
        missing.say("nothing_to_correct")
    if missing:
        out.missing = list(missing)
        return out
    if result.other_rate == "asked":  # first of all: it decides whether interest from abroad is missing
        out.missing = [Unable(code="interest_in_full_unknown")]
        return out
    if result.form_check.residency == "dual_status":  # by the days or by the First-Year Choice
        missing.say("dual_status_not_covered")
    for code in ("treaty_claim_left_out", "only_a_reading", "spouse_return_left_out"):
        if code in notes:
            missing.say(code)
    if adjusted and out.op == "amend_1040nr":
        missing.say("adjusted_return_not_covered")
    if was == _JOINT != is_:
        closed = {"joint_return_without_statement", "joint_return_of_two_nonresidents", "joint_choice_closed",
                  "joint_choice_not_settled"} & set(result.form_check.conditions)
        missing.say("joint_return_not_open" if closed else "joint_to_separate_not_covered")
    # Which of the procedures for accounts abroad fits then is a question for a professional ("consult with professional tax or
    # legal advisors": IRS, Options available for U.S. taxpayers with undisclosed foreign financial assets).
    left_out = interest_abroad_in_doubt(result)
    if left_out and history.abroad_before in ("yes", "not_sure"):
        missing.say("abroad_before_not_covered", said=history.abroad_before)
    # Without that form the time in which the IRS can assess the tax does not end (IRC 6501(c)(8)(A)).
    form_8938 = left_out and any(note.code == "form_8938_due" for note in result.computed.notes)
    if form_8938 and history.form_8938_sent in ("no", "not_sure"):
        missing.say("form_8938_left_out", said=history.form_8938_sent)
    if missing:  # no answer and no line would change that, so nothing else is asked for
        out.missing = list(missing)
        return out
    if was is None:
        missing.say("filing_status_unknown")
    if history.amended_before is None:
        missing.say("amended_before_unknown")
    if history.irs_changed is None:
        missing.say("irs_change_unknown")
    if left_out and history.abroad_before is None:
        missing.say("abroad_before_unknown")
    if form_8938 and history.form_8938_sent is None:
        missing.say("form_8938_unknown")
    columns = history.irs_adjusted.columns if history.irs_adjusted else None
    if adjusted and columns is None:
        missing.say("adjusted_columns_missing")
    to_joint = was is not None and was != is_ == _JOINT
    if to_joint and history.spouse_filed is None:
        missing.say("spouse_return_unknown")
    for unsaid in {"payment_may_hold_interest", "interest_not_answered"} & set(notes):
        missing.say("payment_interest_unknown", **notes[unsaid].params)

    lines, main = _Filed(filed, result.year), _MAIN[filed.form]
    original, out.blank_fits = _original(lines, main, _X_LINES[main], missing)
    if out.switch and main == "f1040":  # stands beside line 14 of Form 1040-NR; nobody is asked for a printed sum
        original["14"] = sum(original.get(n, 0) for n in ("12e", "13a", "13b"))
    third = {}
    if main == "f1040" and original.get("31"):
        third, fits = _original(lines, "sched_3", _S3_LINES, missing, {"15": original["31"]})
        out.blank_fits = out.blank_fits and fits
    if out.op == "form_1040x" and not adjusted:
        there, here = (rows.get("10", 0) for rows in (third, {
            n: line.amount for n, line in computed.forms.get("sched_3", {}).items()}))
        if there != here and not (original.get("31") and "10" not in third):  # that one is asked for
            missing.say("extension_payment_differs", on_return=there, expected=here)
    for check in result.arithmetic:
        if check.form in (main, "sched_3"):
            missing.say("original_arithmetic", form=check.form, line=check.line)
    corrected = {n: line.amount for n, line in computed.forms[_MAIN[computed.form]].items()}  # with lines 36 and 38 as filed
    if corrected.get("36", 0) > max(0, corrected.get("34", 0) - corrected.get("38", 0)):
        missing.say("applied_overpayment_over")
    books = _Books() if first is None else _books(first, changed, history)
    payments = _payments(original, first, changed or first, books, history, adjusted, missing)
    if adjusted and columns is not None and first is not None:
        # Line 18: "Enter the overpayment from your original return", with any more the change brought (p. 10). It is what
        # left the IRS, or will still, whatever the papers say, and what the return used of it itself.
        used = first.applied + first.penalty - min(first.penalty, first.owed)
        columns = {**columns, "18": books.sent + books.awaited + used}
        if books.open is not None:
            missing.say(books.open)
    if missing:
        out.missing = list(missing)
        return out
    out.further = bool(books.sent + books.awaited)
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
                result.year, before, after, payments,
                residency=_form_settled(
                    result.residency, result.year, by_choice=result.form_check.by_choice is not None),
                india_treaty_standard_deduction=_india_standard(computed),
                original_filed_date=history.filed_on.isoformat() if history.filed_on else None)
    except ValueError as exc:
        out.missing, out.detail = [Unable(code="engine_refused")], str(exc)
        return out
    head = 0 if out.op == "form_1040x" else 1  # which return is attached, and why
    points = list(out.result.explanation_points)
    if head and points[0].startswith("Amending Form 1040-NR:"):  # nothing else on Form 1040-X says which year it is
        points[0] = points[0].replace("Form 1040-NR:", f"Form 1040-NR for {result.year}:", 1)
    elif head and result.residency.citizen:  # the op calls everybody on Form 1040 a resident alien
        points[0] = f"Form 1040 attached, in place of the original Form 1040-NR: I was a U.S. citizen or resident for all of {result.year}."
    out.explanation = [*points[:head], *_reasons(result, was, is_, adjusted, out.switch), *points[head:]]
    return out


def _form_settled(residency: Residency | None, year: int, *, by_choice: bool = False) -> Mapping[str, Any] | None:
    """The result of the residency tool, on which a switch of form rests. It has nothing to work out for a citizen, or for
    a green card held all year: they file Form 1040. So do two who chose to be residents."""
    if by_choice:
        return {"target_year": year, "return_form": "1040", "definitive": True}
    if residency is None or residency.result is not None or residency.status != "resident":
        return residency.result if residency else None
    return {"target_year": year, "return_form": "1040", "definitive": True}


# The amounts that come from papers: what they are, and the paper.
_ON_PAPER = {
    "1a": ("wages", "Form W-2"), "2a": ("tax-exempt interest", "Form 1099"), "2b": ("taxable interest", "Form 1099-INT"),
    "3a": ("qualified dividends", "Form 1099-DIV"), "3b": ("ordinary dividends", "Form 1099-DIV"),
    "25a": ("federal income tax withheld", "Form W-2"), "25b": ("federal income tax withheld", "Form 1099"),
    "25g": ("federal income tax withheld", "Form 1042-S"),
}
_PLURAL = ("wages", "ordinary dividends", "qualified dividends")
_CLAIMED = "I claim the exemption of {amount} of income under {treaty}."
# Causes that have words of their own; the amounts are those of the reason. The names are those of the 2025 forms.
_WHY = {
    "net_investment_income_tax_missing": "Net investment income tax of {amount} was left off the original return.",
    "senior_deduction_not_used": "The enhanced deduction for seniors of {amount} was left off the original return.",
    "preferential_rates_not_used": "The original return did not use the lower tax rates for {kinds}.",
    "tax_from_rate_schedule": "The tax was not taken from the Tax Table, which gives {expected}.",
    "state_tax_limit": "The limit for state and local taxes is {limit}.",
    "state_tax_limit_reduced": "The limit for state and local taxes is {limit}.",
    "state_tax_limit_old": "The limit for state and local taxes is {limit}, not {old} as on the original return.",
    "itemized_over_state_tax_limit": "The limit for state and local taxes is {limit}. With it my itemized deductions are "
                                     "{itemized}, and the standard deduction of {expected} is larger.",
    "standard_deduction_larger": "The standard deduction of {expected} is larger than the itemized deductions of {itemized} on "
                                 "the original return.",
    "itemized_deduction_larger": "My itemized deductions of {expected} are larger than the standard deduction of {standard} on "
                                 "the original return.",
    "foreign_pay_left_out": "Pay of {amount} for work outside the United States was left off the original return.",
    "treaty_exemption_not_on_return": f"{_CLAIMED} The original return did not take it out.",
    "treaty_amount_not_claimed": "The original return took out {amount} of income as exempt by a treaty. I do not claim that "
                                 "exemption.",
    "treaty_standard_deduction_not_used": "I claim the standard deduction of {expected} under Article 21(2) of the United "
                                          "States-India income tax treaty.",
    "treaty_standard_deduction_not_claimed": "The original return used the standard deduction under Article 21(2) of the United "
                                             "States-India income tax treaty. I do not claim it.",
    "treaty_rate_not_claimed": "The original return used a lower tax rate by a treaty. I do not claim that rate.",
    "state_tax_on_exempt_wages": "Of the state income tax of {state_tax}, I deduct the {expected} on wages that are taxed. The rest "
                                 "is on wages that are exempt by a treaty.",
    "share_cost_as_printed": "I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, "
                             "{printed}. My cost is {cost}{made_of}. The attached statement explains it sale by sale.",
    "wash_sale_not_on_return": "Wash sales (section 1091): {wash}. The original return has {printed}.",
    "share_pay_not_on_return": "Pay of {amount} from shares of an employer purchase or option plan is not on a Form W-2 and was left "
                               "off the original return.",
    "not_state_tax": "The original return deducted {amount} for {kinds} as state income tax. It is not deductible.",
    "wa_cares_deducted": "The original return deducted {amount} of premiums for WA Cares as state income tax. I do not deduct them.",
    "new_york_insurance_deducted": "The original return deducted {amount} of contributions to insurance for disability or paid family "
                                   "leave in New York as state income tax. I do not deduct them.",
    "child_credit_lower": "The child tax credit for {year} is {child_amount} for each child. The original return used {used}.",
    "child_credit_higher": "The child tax credit for {year} is {child_amount} for each child. The original return used {used}.",
}
_MADE_OF = ", of which {} was taxed as pay"
_MOVED = " and {} is the loss of another sale (wash sale, section 1091)"
_WASH = ("losses of {} on shares are not allowed now, because I got other shares of the same company within 30 days before or after the sales. "
         "They are in the cost of those other shares")
_KINDS = {"qualified_dividends": "qualified dividends", "long_term_gain": "long-term capital gains",
          "voluntary_plan": "a voluntary or private insurance plan", "flat_local_tax": "a flat local tax"}
_ABOUT_WORDS = {
    "student_loan_interest": "The student loan interest deduction", "additional_medicare_tax": "Additional Medicare Tax",
    "excess_social_security": "The credit for excess social security tax withheld",
    "net_investment_income_tax": "Net investment income tax", "additional_child_tax_credit": "The additional child tax credit",
    "education_credit": "An education credit (Form 8863)",
    "refundable_education_credit": "The refundable part of the American opportunity credit (Form 8863)",
}
# Lines of Schedule A (Form 1040-NR), and lines without a printed name of their own.
_DEDUCTED = {"1b": "state and local income taxes", "5": "gifts to U.S. charities"}
_NAMED = {("sched_8812", "4"): "Number of qualifying children under age 17", ("sched_8812", "6"): "Number of other dependents"}
_STATUS_WORDS = {
    "single": "Single", "married_filing_jointly": "Married filing jointly", "head_of_household": "Head of household",
    "married_filing_separately": "Married filing separately", "qualifying_surviving_spouse": "Qualifying surviving spouse",
}


def interest_abroad_in_doubt(result: Checkup) -> bool:
    """The return as it was sent may lack interest of a bank abroad: its line 2b is another than the new one, and U.S. forms alone
    do not explain that. Then earlier years, a letter of the IRS and Form 8938 matter, whatever amount was reported."""
    computed = result.computed
    abroad = {i for i, a in foreign_interest.dollars(computed.notes).items() if irs_round(a)} if computed is not None else set()
    if not abroad or result.other_rate == "asked" or result.abroad_as_filed:
        return False
    if result.form_check.filed == "1040-NR" and computed.form == "1040":  # it has no place for this interest
        return result.form_check.by_choice is None  # with the choice of a couple it becomes taxable only now
    lines = [d for d in result.line_diffs if (d.form, d.line) in _INTEREST_LINES or (d.form, d.line) == (_MAIN[computed.form], "2b")]
    reasons = [r for d in lines for r in d.reasons if r.code != "follows"]
    if any(r.code == "foreign_interest_left_out" for d in result.line_diffs for r in d.reasons):
        return True
    if any(r.code == "other_interest_left_out" or r.code == "one_document_twice" and not abroad & set(r.params["documents"])
           for r in reasons):
        return False
    return any(d.line == "2b" and any(r.code != "rounding" for r in d.reasons) for d in lines)


def _where_abroad(computed: ComputedReturn, documents: Iterable[str]) -> tuple[list[dict[str, Any]], str]:
    """The notes about these entries, and " in China"."""
    wanted = set(documents)
    notes = [n.params for n in computed.notes if n.code in ("foreign_interest_counted", "long_deposit_part")
             and n.params["document_id"] in wanted]
    countries = sorted({n["country"] for n in notes})
    return notes, f" in {' and '.join(countries)}" if 0 < len(countries) < 4 else " outside the United States"


def _abroad_words(computed: ComputedReturn, params: Mapping[str, Any]) -> str:
    """The interest of banks abroad, with the amounts in their currency as far as Part II has room for them."""
    notes, where = _where_abroad(computed, params["documents"])
    changed = [f"{Decimal(n['foreign']):,.2f} {n['currency']} at {n['rate']}" for n in notes if n["currency"] != "USD"]
    shown = f" ({'; '.join(changed)})" if 0 < len(changed) == len(notes) < 4 else ""
    return f"I left out interest of {_dollars(params['amount'])}{shown} from {'a bank account' if len(notes) == 1 else 'bank accounts'}" \
           f"{where}. The corrected return includes it, with Schedule B."


# Shares from an employer and interest left out come with several reasons at once. None of them may be missing in Part II, whose
# text goes on a page of its own where it is long.
_ALWAYS_TOLD = frozenset({"share_cost_as_printed", "share_pay_not_on_return", "wash_sale_not_on_return", "foreign_interest_left_out",
                          "other_interest_left_out"})


def _cost_of_shares(computed: ComputedReturn, documents: Iterable[str]) -> dict[str, Any]:
    wanted = set(documents)
    of = [n.params for n in computed.notes if n.code == "share_cost" and n.params["document_id"] in wanted]
    return {"documents": [p["document_id"] for p in of], **{k: sum(p[k] or 0 for p in of) for k in ("printed", "cost", "pay", "added")}}


def _of_shares(code: str, params: Mapping[str, Any], computed: ComputedReturn) -> dict[str, str]:
    if code == "wash_sale_not_on_return":
        return {"wash": _WASH.format(_dollars(params["amount"])) if params["amount"] else "no loss on my shares is disallowed"}
    if code != "share_cost_as_printed" or any(n.params.get("unasked") and n.params["document_id"] in params["documents"]
                                              for n in computed.notes if n.code == "share_cost"):
        return {"made_of": ""}  # a loss of an earlier year can be in what counts as pay here, and nobody was asked
    return {"made_of": _MADE_OF.format(_dollars(params["pay"])) + (_MOVED.format(_dollars(params["added"])) if params.get("added") else "")}


def _shares_on_the_other_form(computed: ComputedReturn) -> list[str]:
    """What the new return has about shares from an employer and the broker's papers do not. No line of the other form is compared, so
    nothing is said about what the original return had."""
    out, notes = [], computed.notes
    if corrected := [n.params["document_id"] for n in notes if n.code == "share_cost" and n.params["cost"] != (n.params["printed"] or 0)]:
        params = _cost_of_shares(computed, corrected)
        out.append(f"I sold shares that I received from my employer. My cost is {_dollars(params['cost'])}"
                   f"{_of_shares('share_cost_as_printed', params, computed)['made_of']}. The attached statement explains it sale by sale.")
    for n in notes:
        if n.code == "wash_sales_worked_out":
            out.append(f"Wash sales (section 1091): {_of_shares('wash_sale_not_on_return', n.params, computed)['wash']}.")
        elif n.code == "share_pay_added":
            out.append(f"Pay of {_dollars(n.params['amount'])} from shares of an employer purchase or option plan is not on a Form W-2. "
                       f"The corrected return includes it.")
    return out


def _why(d: LineDiff, causes: Mapping[str, dict[str, Any]], computed: ComputedReturn) -> list[str]:
    """The causes of this line that have words of their own. None of them when they do not explain all of it."""
    named = {code: params for code, params in causes.items() if code in _WHY and params.get("used", 0) is not None}
    out = [_abroad_words(computed, params)] if (params := causes.get("foreign_interest_left_out")) else []
    if params := causes.get("other_interest_left_out"):
        what, paper = _ON_PAPER["2b"]
        source = f"a {paper}" if len(params["documents"]) == 1 else paper.replace("Form", "Forms")
        out.append(f"{_capital(what)} of {_dollars(params['amount'])} from {source} was left off the original return.")
    out += [_WHY[code].format(kinds=" and ".join(_KINDS[k] for k in params.get("kinds", ())), year=computed.year, **{
        "treaty": _treaty_name(computed, params.get("amount")), **_of_shares(code, params, computed),
        **{k: _dollars(v) for k, v in params.items() if isinstance(v, int)},
    }) for code, params in named.items()]
    what = _ON_PAPER.get(d.line, ("",))[0]
    if d.form == "f1040nr" and what and causes.keys() & {"belongs_on_form", "not_taxed_here"}:
        there = causes.get("belongs_on_form")
        return [f"{_capital(what)} of {_dollars(d.as_filed)} belong{'s' if what.endswith('interest') else ''} on "
                f"{_pack(there['form'], computed.year).form}, not on line {d.line}." if there else
                f"{_capital(what)} of {_dollars(d.as_filed)} {'is' if what.endswith('interest') else 'are'} not taxed for a "
                f"nonresident alien."]
    if causes.get("schedule_not_on_return", {}).get("form") == "sched_a_nr":
        rows = computed.forms["sched_a_nr"]
        parts = {name: rows[line].amount for line, name in _DEDUCTED.items() if line in rows and rows[line].amount}
        if parts and sum(parts.values()) == d.difference:
            return [f"The original return did not deduct {' and '.join(f'{name} of {_dollars(a)}' for name, a in parts.items())}."]
    if "schedule_not_on_return" in causes:
        about = causes["schedule_not_on_return"]["about"]
        rest = abs(d.difference) - sum(params["amount"] for params in named.values())
        if not any(what == about and computed.forms[form][line].amount == rest for (form, line), what in _ABOUT.items()):
            return []
        out.append(f"{_ABOUT_WORDS[about]} of {_dollars(rest)} was left off the original return.")
    return out


def _reasons(result: Checkup, was: FilingStatus, is_: FilingStatus, adjusted: bool, switch: bool = False) -> list[str]:
    """Part II of Form 1040-X asks why: the filing status, amounts of a paper that was left out, then the other differences
    that follow from no further one. After a change, the comparison with the return as it was sent says nothing about the
    changed figures. After a ``switch`` of form no line is compared, and the treaty is what the new return claims by itself."""
    out = [] if was == is_ else [_status_reason(was, is_, result.year)]
    section = result.form_check.by_choice
    if section is not None and (switch or was != is_ or "joint_return_without_statement" in result.form_check.conditions):
        out.append(f"My spouse and I choose under section 6013({section}) of the Internal Revenue Code to be treated as U.S. "
                   f"residents for all of {result.year}. The signed statement is attached.")
    if adjusted:
        return [*out, "Column A shows the return as it was changed after it was filed."]
    if switch:
        claimed = [line.amount for name, line in result.computed.forms.get("sched_oi", {}).items()
                   if name.endswith(".exempt_amount") and line.amount]
        abroad = {i: a for i, a in foreign_interest.dollars(result.computed.notes).items() if irs_round(a)}
        if abroad:  # Form 1040-NR has no place for it
            notes, where = _where_abroad(result.computed, abroad)
            who = "As U.S. residents we" if is_ == _JOINT else "As a U.S. resident I"
            out.append(f"{who} also report interest of {_dollars(irs_round(sum(abroad.values(), Decimal(0))))} from "
                       f"{'a bank account' if len(notes) == 1 else 'bank accounts'}{where}.")
        out += _shares_on_the_other_form(result.computed)
        return [*out, *(_CLAIMED.format(amount=_dollars(a), treaty=_treaty_name(result.computed, a)) for a in claimed)]
    left_out: dict[tuple[str, ...], tuple[list[str], list[str]]] = {}
    others, diffs, always = [], result.line_diffs, set()
    if any(n.code in ("share_cost", "wash_sales_worked_out") for n in result.computed.notes):
        # A corrected sale can stand on another row than before: two rows of one number are then two sales, and only the gain compares.
        gain = [d for d in diffs if (d.form, d.line) in ((main, "7a") for main in _MAIN.values())]
        cells = [d for d in diffs if _is_cell((d.form, d.line)) and not any(r.code in _WHY or r.code == "follows" for r in d.reasons)]
        if gain and cells:
            diffs = [d for d in diffs if d not in cells]
            if not any(r.code != "follows" for d in gain for r in d.reasons):
                plain = [Reason(code="amount_differs", params={"op": "share_cost_adjustment"})]
                diffs = [d.model_copy(update={"reasons": plain}) if d in gain else d for d in diffs]
    for d in diffs:
        causes = {r.code: r.params for r in d.reasons if r.code not in ("follows", "rounding", "filing_status_differs")}
        if not causes:
            continue
        what, paper = _ON_PAPER.get(d.line, ("", "")) if d.form in _MAIN.values() else ("", "")
        papers = causes.get("documents_differ", causes.get("schedule_not_on_return", {})).get("documents", [])
        missed = papers if d.as_filed == 0 else causes.get("one_document_left_out", {}).get("documents", [])[:1]
        abroad = [i for i in papers if i in foreign_interest.dollars(result.computed.notes)] if what else []
        if abroad:  # which paper is missing is not known, or _interest_left_out() had said it
            notes, where = _where_abroad(result.computed, abroad)
            mine = [f"bank account{'s' if len(notes) != 1 else ''}{where}"]
            if forms := len(papers) - len(abroad):
                mine.insert(0, paper if forms == 1 else paper.replace("Form", "Forms"))
            others.append(f"{_capital(what)}: {_dollars(d.as_filed)} on the original return. My {' and my '.join(mine)} "
                          f"show{'s' if len(papers) == 1 else ''} {_dollars(d.recomputed)}.")
        elif what and papers and missed and not {"one_document_twice", "other_box_used"} & set(causes):
            amounts, names = left_out.setdefault(tuple(missed), ([], []))
            amounts.append(f"{what} of {_dollars(d.difference)}")
            names.append(paper)
        elif what and papers:
            shown = f"{paper} shows" if len(papers) == 1 else f"{paper.replace('Form', 'Forms')} show"
            others.append(f"{_capital(what)}: {_dollars(d.as_filed)} on the original return. My {shown} {_dollars(d.recomputed)}.")
        else:
            shown = str if d.line in COUNT_LINES.get(d.form, ()) else _dollars
            why = _why(d, causes, result.computed) or [
                f"{_payer_row(result, d) or _line_words(d.form, d.line, result.year)}: {shown(d.as_filed)} on the original return. It should be "
                f"{shown(d.recomputed)}."]
            others += [t for t in why if t not in others]
            if causes.keys() & _ALWAYS_TOLD:
                always.update(why)
    for papers, (amounts, names) in left_out.items():
        what = " and ".join([", ".join(amounts[:-1]), amounts[-1]] if amounts[1:] else amounts)
        paper = max(names, key=len)  # of Form 1099 and Form 1099-INT, the second
        source = f"a {paper}" if len(papers) == 1 else paper.replace("Form", "Forms")
        out.append(f"{_capital(what)} from {source} {'were' if amounts[1:] or what.startswith(_PLURAL) else 'was'} left off the original return.")
    told = [*out, *others]
    first = [t for t in told if t not in always][:4]
    return [t for t in told if t in always or t in first]


def _status_reason(was: FilingStatus, is_: FilingStatus, year: int) -> str:
    """Pub. 17 (2025), ch. 2: married or unmarried on the last day counts for the whole year, and so does a marriage that
    ended by death during the year."""
    married = ("married_filing_jointly", "married_filing_separately")
    if is_ in married and was not in married:
        why = f"I am considered married for all of {year}"
    elif is_ == _JOINT:
        why = "my spouse and I choose to file a joint return"
    elif is_ == "single" and was in married:
        why = f"I was not married on December 31, {year}"
    else:
        rules = f"meet the rules for {_STATUS_WORDS[was if is_ == 'single' else is_].lower()}"
        why = f"I do not {rules}" if is_ == "single" else f"I {rules}"
    return f"I am changing my filing status from {_STATUS_WORDS[was]} to {_STATUS_WORDS[is_]}, because {why}."


def _treaty_name(computed: ComputedReturn, amount: int | None) -> str:
    """"Article 20(c) of the income tax treaty with China", as the calculator wrote it on Schedule OI or on Schedule 1."""
    told, rows = computed.entries.get("sched_oi", {}), computed.forms.get("sched_oi", {})
    for name, line in rows.items():
        item, _, column = name.partition(".")
        if column == "exempt_amount" and line.amount == amount:
            return f"Article {told[f'{item}.article']} of the income tax treaty with {told[f'{item}.country']}"
    what = computed.entries.get("sched_1", {}).get("8z.type", "").split(", ")  # Exempt income, China, Article 20(c)
    return f"{what[2]} of the income tax treaty with {what[1]}" if len(what) == 3 else "a treaty"


def _capital(words: str) -> str:
    return words[:1].upper() + words[1:]


def _dollars(amount: int) -> str:
    return f"{'-' if amount < 0 else ''}${abs(amount):,}"


def _payer_row(result: Checkup, d: LineDiff) -> str:
    """A row of Schedule B: "Schedule B, line 1, Example Bank (China)". Where several rows differ, whose is which was not certain."""
    if d.form != "sched_b" or (row := _PAYER_ROW.fullmatch(d.line)) is None:
        return ""
    place = f"Schedule B, line {'1' if row[1] == 'interest' else '5'}"
    others = [o for o in result.line_diffs if o.form == d.form and (r := _PAYER_ROW.fullmatch(o.line)) is not None and r[1] == row[1]]
    found = result.computed.forms["sched_b"].get(d.line)
    ids = {r.document_id for r in found.source.inputs} if found is not None else set()
    names = {foreign_interest.payer(p) if p.kind in foreign_papers.KINDS else p.payer.strip()
             for p in (result.facts.documents if result.facts is not None else ()) if p.id in ids}
    name = names.pop() if len(names) == 1 and len(others) == 1 else ""
    return f"{place}, {name}" if name and name.isascii() else place


def _line_words(form: str, line: str, year: int) -> str:
    """"Tax (line 16)", from the words printed on the form. A line that is only a sum has no other name."""
    name = re.search(r"Schedule [\w-]+( \(Form 1040-NR\))?", _pack(form, year).form)
    place = f"line {line}" if form in _MAIN.values() else f"{name[0] if name else f'Form {_pack(form, year).form}'}, line {line}"
    label = _NAMED.get((form, line)) or next((k.label for k in KEY_LINES.get(form, ()) if k.line == line), "")
    label = re.sub(r"^(This is|These are) (your )?|( \(see instructions\)|(?<!U\.S)\. .*)$", "", label)
    if not label or re.match(r"(Add|Subtract|Enter|Combine|Totals|If|Amount from) ", label):
        return _capital(place)
    return f"{_capital(label)} ({place})"


@functools.lru_cache(maxsize=16)
def _sums(form: str, year: int) -> tuple[tuple[tuple[str, ...], bool, dict[str, int]], ...]:
    """The printed sums and differences: the lines left of the equals sign, whether it stops at zero, and the lines on the
    right with +1 or -1. A smaller-of or a rate is left out."""
    pack, out = _pack(form, year), []
    names = frozenset(f.line for f in pack.fields)
    for relation in pack.relations:
        equation, guard = split_relation_guard(relation)
        left, _, expr = (part.strip() for part in equation.partition("=="))
        floor = re.fullmatch(r"max\(0, ([^()]+)\)", expr)
        inner = floor[1] if floor else expr
        if guard is None and not re.search(r"m(in|ax)\(|[*/]", inner):
            read = _Names()
            evaluate_expression(inner, read, names)
            out.append((tuple(left.split(" + ")), bool(floor), {
                name: int(evaluate_expression(inner, {name: 1}, names)) for name in read.asked}))
    return tuple(out)


_BELOW_ZERO = frozenset({"7a", "8", "9", "11a", "11b"})  # the lines of a main form that can be


def _worked_out(filed: _Filed, form: str, known: Mapping[str, int]) -> dict[str, int]:
    """``known`` with every line that the printed calculations leave no choice about: a sum of known lines, the one part
    that is missing from a sum, and the parts that have to be blank because the others make up the whole of it."""
    out, before = dict(known), 0
    while len(out) > before:
        before = len(out)
        for left, floor, terms in _sums(form, filed.year):
            there = [n for n in left if n not in out]
            here = [n for n in terms if n not in out]
            total = sum(out.get(n, 0) for n in left)
            value = sum(sign * out.get(n, 0) for n, sign in terms.items())
            if there and floor and value <= 0 and all(terms[n] < 0 for n in here):
                rest, parts = -total, dict.fromkeys(there, 1)
            elif there and not here:
                rest, parts = value - total, dict.fromkeys(there, 1)
            elif here and not there and (total or not floor or value == 0 and all(terms[n] > 0 for n in here)):
                rest, parts = total - value, {n: terms[n] for n in here}
            else:
                continue
            rest = 0 if abs(rest) <= _slack(filed, form, len(terms)) else rest
            if len(parts) == 1:
                (name, sign), = parts.items()
                if rest * sign >= 0 or name in _BELOW_ZERO:
                    out[name] = rest * sign
            elif not rest and len(set(parts.values())) == 1 and not _BELOW_ZERO & set(parts):
                out |= dict.fromkeys(parts, 0)
    return out


def _do_not_add_up(filed: _Filed, form: str, known: Mapping[str, int]) -> list[str]:
    """The printed sums among these amounts that do not hold."""
    out = []
    for left, floor, terms in _sums(form, filed.year):
        if all(n in known for n in (*left, *terms)):
            value = sum(sign * known[n] for n, sign in terms.items())
            if abs((max(0, value) if floor else value) - sum(known[n] for n in left)) > _slack(filed, form, len(terms)):
                out.append(left[0])
    return out


def _original(lines: _Filed, form: str, wanted: tuple[str, ...], missing: _Unables,
              given: Mapping[str, int] = {}) -> tuple[dict[str, int], bool]:
    """The filed lines the draft needs, and whether all that is asked for can be blank. Nobody is asked for what the printed
    arithmetic proves, nor for a sum whose parts are asked for: who says that all of these lines are blank would be wrong
    about a sum."""
    known = {n: amount for n in lines.money_lines(form)
             if (amount := lines.get(form, n)) is not None and not lines.confirm(form, n)}
    found = _worked_out(lines, form, {**given, **known})

    def parts(name: str) -> list[str] | None:
        """What to ask for ``name``. None: something the draft has no use for."""
        if name in found:
            return []
        rule = next(((left, terms) for left, _, terms in _sums(form, lines.year) if left[0] == name), None)
        below = [None] if rule is None else [parts(n) for n in (*rule[0][1:], *rule[1])]
        if None in below:
            return [name] if name in wanted else None
        return [n for some in below for n in some]

    asked = []
    for name in wanted:
        read = lines.get(form, name)
        if read is not None and read != found.get(name):
            missing.say("line_not_confirmed", form=form, line=name)
        elif read is None:
            asked += [n for n in parts(name) if n not in asked and lines.get(form, n) is None]
    for name in (n for n in wanted if n in asked):
        missing.say("line_not_given", form=form, line=name)
    for name in _do_not_add_up(lines, form, found):
        missing.say("original_arithmetic", form=form, line=name)
    blank, sums = _worked_out(lines, form, {**found, **dict.fromkeys(asked, 0)}), {left[0] for left, _, _ in _sums(form, lines.year)}
    fits = not _do_not_add_up(lines, form, blank) and not any(blank[n] for n in blank.keys() - found.keys() - sums)
    return {n: found[n] for n in wanted if n in found}, fits


def _payments(original: dict[str, int], first: ReturnTotals | None, in_force: ReturnTotals | None, books: _Books,
              history: FilingHistory, adjusted: bool, missing: _Unables) -> dict[str, Any]:
    """Lines 16 and 18 of Form 1040-X. Line 16 takes the tax alone: "don't include payments of interest or penalties"
    (Instructions for Form 1040-X, p. 9). Of a payment that also covers line 38, the tax comes first."""
    out: dict[str, Any] = {}
    due = max(0, original.get("37", 0) - original.get("38", 0))
    if history.payments is None:
        if due:
            missing.say("payment_with_return_unknown")
    elif first is not None:
        penalty = min(first.penalty, first.owed)
        needed = max(0, books.sent + books.kept - first.penalty - _net(in_force))
        tax = sum(books.paid) - max(0, min(penalty, sum(books.paid) - needed))
        at_once = sum(p.amount for p in history.payments if p.kind == "with_return")
        with_return = min(due, at_once, tax)
        if original.get("37"):
            out["paid_with_original"] = with_return
        if tax > with_return:
            out["paid_after_filing"] = tax - with_return
    refund = original.get("35a", first.outcome.amount if first is not None and first.outcome.kind == "refund" else 0)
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
