"""The questions a return rests on, beyond the documents.

Three sources feed :attr:`ReturnFacts.answers`: the profile and ``interview.json`` (the questionnaire already asks
those), and ``interview.json``'s ``return_answers`` for what neither has a field for: ``{"taxpayer.blind": false}``,
checked by :func:`read_answer`. "I don't know" is an entry in interview.json's ``unknown``, as everywhere.

A question is asked only when a scope needs it, by the problem ``question_open``. Every answer that is not ``neutral``
must be declared by the scope that computes the return, or the scope refuses (:mod:`taxfill_core.compute.engine`).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

__all__ = ["ABOUT_DOCUMENTS", "ABOUT_PAIRS", "ABOUT_PAYSTUBS", "ABROAD_ANSWERS", "ITEMIZED", "OTHER_ITEMS", "QUESTIONS", "SAME_JOB", "SAME_PAPER",
           "RETIRED", "SHARE_ANSWERS", "SHARE_SOURCES", "Question", "is_none", "read_answer"]

# What else can change a federal return, as one checklist. Nothing ticked is the answer [].
OTHER_ITEMS = (
    # income no entered document shows
    "self_employment", "household_work_without_w2", "unreported_tips", "interest_or_dividends", "investment_sales",
    "digital_assets", "rental_or_royalty", "partnership_estate_or_trust", "unemployment", "state_tax_refund",
    "social_security", "retirement_distribution", "disability_pension", "taxable_scholarship", "gambling_or_prizes",
    "alimony", "cancelled_debt", "foreign_income", "inmate_wages", "clergy_or_church_wages", "medicaid_waiver_payments",
    "property_sale", "registered_partner", "gift_from_abroad", "other_income", "capital_loss_carryover",
    # deductions
    "overtime_pay", "tip_income", "car_loan_interest", "student_loan_interest", "educator_expenses", "ira_contribution",
    "roth_ira_contribution",
    "hsa_contribution", "military_or_performer_expenses", "casualty_or_disaster_loss",
    # credits and other taxes
    "education_costs", "adoption", "home_energy", "clean_vehicle", "foreign_tax_paid", "retirement_savings_distribution",
    "prior_year_amt_credit", "household_employee", "early_retirement_withdrawal", "first_home_credit_repayment",
    "incentive_stock_options", "other_credit_or_tax",
)
# Schedule A items beyond the W-2's own state tax, in whole or with cents.
ITEMIZED = ("state_local_tax", "real_estate_tax", "personal_property_tax", "mortgage_interest", "charity", "medical", "other")

# Asked about two documents, not about a person: the key is "<id>+<id>.same_document", the ids in sorted order.
SAME_PAPER, SAME_JOB = "same_document", "same_job"
ABOUT_PAIRS = frozenset({SAME_PAPER, SAME_JOB})
# Asked about a pay stub that stands in for a Form W-2. paystubs.py reads them before there is a scope.
ABOUT_PAYSTUBS = frozenset({SAME_JOB, "job_goes_on", "job_last_day", "pay_frequency", "usual_gross_pay", "last_pay_day"})
# About the shares on one Form 1099-B (employer_stock.py). Each is asked only where no paper settles it.
SHARE_SOURCES = ("own_money", "own_money_beside_plan", "rsu", "restricted_stock", "espp", "option", "incentive_option", "other")
SHARE_ANSWERS = (
    "share_source", "adjusted_cost", "share_value", "share_count", "share_split", "share_price_paid", "taxed_as_pay", "plan_under_423",
    "section_83b_copy", "grant_work_abroad", "small_company_shares", "loss_in_a_lot", "replacement_shares", "replacement_in_ira",
    "split_in_the_year", "split_day", "wash_sale_in_cost", "earlier_wash_sale",
    "last_year_loss_in_every_share", "taken_last_year", "same_company")
# These and the questions about one document, whose key has its id: "<id>.student_wages_on_w2".
# About one entry of a bank abroad (foreign_interest.py).
ABROAD_ANSWERS = ("foreign_interest_checked", "interest_credits", "deposit_ended_early", "deposit_earlier_years", "deposit_money_after",
                  "deposit_interest_in_account", "deposit_in_balance")
ABOUT_DOCUMENTS = ABOUT_PAIRS | ABOUT_PAYSTUBS | {"student_wages_on_w2", "loan_in_own_name", *SHARE_ANSWERS, *ABROAD_ANSWERS}

# No longer asked. An answer that is still in a file is passed over: the questions in its place ask for more than it said.
RETIRED = frozenset({"stock_pay_not_in_cost"})

Control = Literal["yes_no", "date", "words", "money", "number", "lots", "credits", "choice", "items", "amounts"]


@dataclass(frozen=True)
class Question:
    """``neutral``: the answers that change nothing on any return. ``stored``: kept in ``return_answers``; the others are
    read from the profile and interview.json and are answered in the questionnaire. ``without``: the note of a return that
    was worked without the answer, for a question that may stay open (``Check.offer``). ``above_zero``: a number that is never 0."""

    id: str
    control: Control
    neutral: tuple[Any, ...] = (False,)
    options: tuple[str, ...] = ()
    stored: bool = True
    without: str = ""
    above_zero: bool = False


def _known(id_: str, control: Control, neutral: tuple[Any, ...] = (False,), **more: str) -> Question:
    return Question(id_, control, neutral, stored=False, **more)


QUESTIONS: tuple[Question, ...] = (
    _known("birth_date", "date"),
    _known("marketplace_insurance", "yes_no"),
    _known("foreign_accounts", "yes_no", without="fbar_not_decided"),
    _known("child_care", "yes_no"),
    # In words. "none" is the neutral answer (is_none).
    *(_known(name, "words") for name in (
        "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
        "hsa_coverage")),
    # From the profile's retirement_contributions, which the questionnaire does not ask.
    *(_known(name, "money", (0,)) for name in ("traditional_ira", "roth_ira", "hsa")),
    Question("any_w2", "yes_no", (True, False)),  # only when no Form W-2 is entered: is one missing, or was there none?
    Question("any_job", "yes_no", (True, False)),  # in its place until the employers send the forms; of a nonresident after a "no" to it
    Question("blind", "yes_no"),
    Question("claimed_as_dependent", "yes_no"),
    # Only of someone who can be claimed, and only when a line depends on it.
    Question("claimed_on_another_return", "yes_no", (True, False)),  # somebody does claim them for the year
    # The one who could claim them has to file, or files for more than a refund of withheld or estimated tax.
    Question("claimant_has_to_file", "yes_no", (True, False)),
    Question("other_items", "items", ([],), OTHER_ITEMS),
    # The dollars behind three answers in words. Federal payments only.
    *(Question(name, "money", (Decimal("0.00"),)) for name in (
        "estimated_tax_paid", "overpayment_applied", "extension_paid")),
    Question("itemized_amounts", "amounts", ({},), ITEMIZED),
    # Asked only when a credit or deduction is within reach.
    Question("ssn_valid_for_work", "yes_no", (True, False)),
    Question("main_home_in_us", "yes_no", (True, False), without="main_home_not_answered"),  # also a box on page 1
    # The status on the day the return is filed, on the forms from 2026 on. facts.py answers what the profile settles.
    Question("citizen_or_work_authorized", "yes_no", (True, False), without="work_authorization_not_answered"),
    Question("citizen_or_qualified_alien", "yes_no", (True, False)),  # either spouse on a joint return: Schedule 3-A line 8
    Question("sold_employer_stock", "yes_no", (True, False)),  # only when no paper of a plan is entered
    # Of a year with a Form 3921: whether shares of such an option are still held.
    Question("incentive_shares_kept", "yes_no", (False,)),
    # Each about one Form 1099-B; the person is its id.
    Question("share_source", "choice", ("own_money",), SHARE_SOURCES),
    Question("adjusted_cost", "money", ()),       # of the whole sale, from the broker's supplement
    Question("share_value", "number", (), above_zero=True),        # of one share on the day it became the person's own
    Question("share_count", "number", (), above_zero=True),
    Question("share_split", "number", (Decimal(1),), above_zero=True),  # what one share of that day has become
    Question("share_price_paid", "money", ()),    # of the whole sale, where box 1e does not have it
    Question("taxed_as_pay", "money", ()),        # the part of the cost that is in box 1 of a Form W-2
    Question("plan_under_423", "yes_no", (True, False)),
    Question("section_83b_copy", "choice", ("no",), ("no", "with_copy", "without_copy")),
    Question("grant_work_abroad", "yes_no", (False,)),
    Question("small_company_shares", "yes_no", (False,)),
    Question("loss_in_a_lot", "yes_no", (False,)),
    Question("replacement_shares", "lots", ([],)),  # got from 30 days before to 30 days after the sale, and on no paper entered
    Question("replacement_in_ira", "yes_no", (False,)),
    # Asked once for a company, where the sold shares and the new ones are counted on two days.
    Question("split_in_the_year", "yes_no", (False,)),
    Question("split_day", "date", ()),
    Question("wash_sale_in_cost", "money", (Decimal("0.00"),)),  # what box 1g of another sale has added to the broker's cost
    Question("earlier_wash_sale", "money", (Decimal("0.00"),)),  # what a sale of an earlier year has added to the cost, beside price and pay
    Question("last_year_loss_in_every_share", "yes_no", (True,)),  # of a sale with that loss, where new shares came around it
    # Of the shares that came by January 30: how many of each day a loss of last year went into, all or none of a day. Asked once for a company.
    Question("taken_last_year", "lots", ([],)),
    # Where two names only begin alike. A plain answer is none: a yes and a no both can lower the tax.
    Question("same_company", "yes_no", ()),
    # Beside a refund of state income tax: the return of the year that tax was for had itemized deductions.
    Question("itemized_refund_year", "yes_no", (True, False)),
    Question("foreign_pay_for_us_work", "yes_no", (True, False)),  # of a nonresident, beside income from outside the U.S.
    Question("loan_in_own_name", "yes_no", (True, False)),  # of one Form 1098-E: the filer has to pay the loan back
    Question("eic_child_of_another", "yes_no", (True, False)),
    # After a yes: that person has to file, or files for more than a refund of withheld or estimated tax. Else it is a no.
    Question("eic_other_has_to_file", "yes_no", (True, False)),
    Question("eic_disallowed_before", "yes_no", (True, False)),
    Question("full_time_student", "yes_no", (True, False)),
    Question("treaty_exemption", "choice", ("do_not_claim",), ("claim", "do_not_claim"), without="treaty_not_claimed"),
    Question(SAME_PAPER, "choice", ("different", "same"), ("different", "same")),
    Question("student_arrival_in_time", "yes_no", (True, False)),  # here for this stay since the year in the problem or later
    # Each only where a pay day of the year is still to come after the pay stub's, or a figure hangs on it (paystubs.py).
    Question(SAME_JOB, "yes_no", (True, False)),  # a pay stub, and a Form W-2 or a later pay stub with another employer's name
    Question("job_goes_on", "yes_no", (True, False)),  # to December 31
    Question("job_last_day", "date"),
    # "semimonthly" is the 15th and the last day of the month, as in paystub.py. The 1st and the 15th are two other days.
    Question("pay_frequency", "choice", (), ("weekly", "biweekly", "semimonthly", "semimonthly_other", "monthly", "other")),
    Question("usual_gross_pay", "money"),  # of one pay period, where this pay stub's is out of line with the year
    Question("last_pay_day", "date"),  # of the year, where the last pay may come on either side of New Year
)

_NONE = frozenset({"none", "no", "0", "n/a", "nothing"})
# Commas only where they group thousands: "6800,00" read without its comma would be a hundred times too much. Eight digits
# at most: nine are a tax ID typed into the wrong field, and none is kept.
_MONEY = re.compile(r"\$?(?:[0-9]{1,3},[0-9]{3}|[0-9]{1,2}(?:,[0-9]{3}){2}|[0-9]{1,8})(?:\.[0-9]{1,2})?")


# A number of shares, or the price of one: brokers print up to six decimals.
_NUMBER = re.compile(r"\$?(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})(?:\.[0-9]{1,6})?")


_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def is_none(words: Any) -> bool:
    """An answer in words that says "nothing". Anything longer is not guessed at."""
    return isinstance(words, str) and unicodedata.normalize("NFKC", words).strip().rstrip(".").casefold() in _NONE


def _money(value: Any) -> Decimal:
    text = unicodedata.normalize("NFKC", str(value)).strip() if isinstance(value, (str, int, Decimal)) else ""
    if isinstance(value, bool) or not _MONEY.fullmatch(text):
        raise ValueError("not an amount")
    try:
        return Decimal(text.replace(",", "").removeprefix("$")).quantize(Decimal("0.01"))
    except InvalidOperation:  # pragma: no cover - the pattern bounds it
        raise ValueError("not an amount") from None


def _number(value: Any) -> Decimal:
    text = unicodedata.normalize("NFKC", str(value)).strip() if isinstance(value, (str, int, Decimal)) else ""
    if isinstance(value, bool) or not _NUMBER.fullmatch(text):
        raise ValueError("not a number")
    return Decimal(text.replace(",", "").removeprefix("$"))


def _lots(value: Any) -> list[dict[str, str]]:
    """Shares day by day: [{"day": "2025-05-15", "shares": "40"}], the earliest first. No shares at all are []."""
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError("not a list of days")
    out = []
    for lot in value:
        if not isinstance(lot, dict) or set(lot) != {"day", "shares"} or not isinstance(lot["day"], str) or not _DAY.fullmatch(lot["day"]):
            raise ValueError("not a day with a number of shares")
        shares = _number(lot["shares"])
        if not shares:
            raise ValueError("a day without shares")
        out.append({"day": date.fromisoformat(lot["day"]).isoformat(), "shares": f"{shares.normalize():f}"})
    return sorted(out, key=lambda lot: lot["day"])


def _credits(value: Any) -> list[dict[str, str]]:
    """Interest day by day, in the currency of the account: [{"day": "2025-06-18", "amount": "12450.00"}], the earliest first."""
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError("not a list of days")
    out = []
    for credit in value:
        if not isinstance(credit, dict) or set(credit) != {"day", "amount"} or not isinstance(credit["day"], str) or (
                not _DAY.fullmatch(credit["day"])):
            raise ValueError("not a day with an amount")
        amount = _money(credit["amount"])
        if not amount:
            raise ValueError("a day without an amount")
        out.append({"day": date.fromisoformat(credit["day"]).isoformat(), "amount": str(amount)})
    return sorted(out, key=lambda credit: credit["day"])


def read_answer(question: Question, value: Any) -> Any:
    """A stored answer in its own type. ValueError, without the value, when it is not one the question takes."""
    if question.control == "yes_no" and isinstance(value, bool):
        return value
    if question.control == "money":
        return _money(value)
    if question.control == "number":
        number = _number(value)
        if question.above_zero and not number:
            raise ValueError("0 is not an answer to this question")
        return number
    if question.control == "lots":
        return _lots(value)
    if question.control == "credits":
        return _credits(value)
    if question.control == "date" and question.stored and isinstance(value, str) and _DAY.fullmatch(value):
        return date.fromisoformat(value)
    if question.control == "words" and question.stored and isinstance(value, str) and 0 < len(value.strip()) <= 60:
        return value.strip()
    if question.control == "choice" and isinstance(value, str) and value in question.options:
        return value
    if question.control == "items" and isinstance(value, list) and all(v in question.options for v in value):
        return [o for o in question.options if o in value]
    if question.control == "amounts" and isinstance(value, dict) and set(value) <= set(question.options):
        return {k: _money(value[k]) for k in question.options if k in value}
    raise ValueError(f"{question.id}: not an answer to this question")
