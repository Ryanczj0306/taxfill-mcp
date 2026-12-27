"""The working state of a whole Form 1040, and the questions its parts share.

A part of the return (household.py, investments.py, deductions.py, credits.py) works on one :class:`Work`: it reads the
facts, writes lines on ``work.s`` and asks through ``work.need``. An open question gives None there and the part goes on
with the plainest reading, so that one pass finds as many reasons as it can. A pass with any problem gives no figure:
:func:`taxfill_core.compute.scopes.resident_common` drops everything it computed."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import people
from taxfill_core.compute.employer_stock import Shares
from taxfill_core.compute.engine import Check, law, source
from taxfill_core.compute.models import FactDocument, Note, Ref, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.knowledge import Citation

__all__ = ["ANSWERS", "JOINT", "QUESTIONS", "RELATIONS", "SEPARATE", "Work"]

JOINT = "married_filing_jointly"
SEPARATE = "married_filing_separately"

# The relationships the questionnaire offers, and those it cannot tell apart. "Another relative" is two: an aunt, uncle,
# stepparent or in-law need not live with the filer, a cousin has to all year (Instructions for Form 1040 (2025), p. 19).
RELATIONS = ("child", "stepchild", "foster_child", "grandchild", "sibling", "niece_or_nephew", "parent", "grandparent",
             "aunt_uncle_or_in_law", "distant_relative", "other")

_ANY = (True, False)
_NOTHING = (Decimal("0.00"),)


def _q(id_: str, neutral: tuple[Any, ...] = _ANY, **more: str) -> Question:
    return Question(id_, "yes_no", neutral, **more)


# Asked only where a line depends on it. ``person`` is taxpayer, spouse, or dependent_1, dependent_2, ... in the order of
# the dependents. A neutral answer changes no return that does not ask.
QUESTIONS: tuple[Question, ...] = (
    # the couple
    _q("resident_all_year"),                    # spouse: a U.S. citizen or resident for all of the year
    Question("spouse_died_on", "date"),         # in the tax year, where an age hangs on the day
    _q("apart_last_six_months"),                # the spouse was not in the home from July to December
    # keeping up a home
    _q("paid_home_cost"),                       # more than half; dependent: of a parent's own home, all year
    _q("joint_return_was_open"),                # in the year the spouse died
    _q("married_at_year_end"),                  # head of household
    _q("spouse_itemizes", (False,)),            # separate returns
    _q("community_property_state", (False,)),   # lived in one while married, on a return without the spouse
    _q("spouse_no_income_not_filing", (False,)),  # and is nobody's dependent: then the spouse's age and blindness count
    _q("separated_from_spouse"),                # apart all of the last 6 months, or legally separated and apart at the end
    # a dependent
    _q("can_be_claimed"),                       # nobody else comes before the filer; people.CLAIMS has the rules
    Question("relation", "choice", RELATIONS, RELATIONS),
    _q("lived_with_you"),                       # more than half the year; school and illness count as home
    _q("lived_with_you_in_us"),
    _q("lived_all_year"),
    _q("placed_by_agency"),                     # a foster child, by an agency or a court
    _q("supports_self"),                        # paid more than half of the own support
    _q("joint_return"),                         # files one, and not only for a refund of withheld tax
    _q("income_under_limit"),
    _q("paid_most_support"),
    _q("multiple_support"),                     # after a no: Form 2120, the others agreed in writing
    _q("released_to_other_parent"),             # Form 8332, or the like
    # Of an own child at home after two times no, and of a stepchild whom a parent released to the other one by Form 8332.
    Question("who_comes_first", "choice", people.FIRST, people.FIRST),
    _q("permanently_disabled"),
    _q("has_itin_or_atin"),                     # any number for taxes by the due date; also of a filer
    _q("unlisted_child", (False,)),             # a child who lived there and is not among the dependents
    _q("credits_disallowed_before", (False,)),  # child tax credit or American opportunity credit: Form 8862
    # interest, dividends, sales
    _q("interest_adjustments", (False,)),       # nominee, accrued interest, bond premium, OID, seller-financed, excluded
    _q("dividend_adjustments", (False,)),       # nominee, shares held too short for box 1b, boxes not entered here
    _q("nondividend_over_basis", (False,)),     # 1099-DIV box 3 came to more than the shares cost
    _q("sales_adjustments", (False,)),          # a basis to correct, gifts, collectibles, employer stock, QOF, small business
    _q("foreign_account_income", (False,)),     # income of a foreign account; asked while no bank abroad is entered
    _q("foreign_accounts_over_10000", without="fbar_not_decided"),
    _q("foreign_trust", (False,)),
    # foreign tax on Forms 1099-DIV and 1099-INT: the credit without Form 1116, and what has to be true of it
    Question("foreign_tax_credit", "choice", ("claim", "do_not_claim"), ("claim", "do_not_claim")),
    _q("foreign_income_all_on_us_forms"),       # all of the year's foreign income is interest and dividends, on U.S. forms
    _q("foreign_shares_held_16_days"),          # at least 16 days each, and nothing owed to someone else for the payments
    _q("foreign_tax_creditable"),               # owed, no refund or lower treaty rate, a recognized country; no Form 4563
    Question("capital_loss_carryover_short", "money", _NOTHING),
    Question("capital_loss_carryover_long", "money", _NOTHING),
    # a filer under 24
    _q("earned_over_half_support"),
    _q("parent_alive"),
    # school
    Question("education_expenses", "money", _NOTHING),  # to the school, whoever paid; after scholarships and tax-free help
    Question("education_books", "money", _NOTHING),     # bought elsewhere: counts for the American opportunity credit alone
    _q("eligible_school"),                      # its students can get U.S. federal student aid
    _q("aotc_claimed_four_years"),
    _q("half_time_toward_degree"),
    _q("finished_four_years"),
    _q("drug_felony"),
    # care
    Question("care_expenses", "money", _NOTHING),       # for care in the year; under 13, or while unable to care for self
    # Of that, to the spouse, the child's other parent, an own child under 19, or somebody who can be listed as a dependent.
    Question("care_paid_to_family", "money", _NOTHING),
    _q("unable_to_care_for_self"),
    Question("care_benefits_carried_in", "money", _NOTHING),
    Question("care_benefits_not_used", "money", _NOTHING),  # given up, or carried to the next year
    # deductions
    _q("mortgage_fully_deductible"),            # all of it bought, built or improved the home, and within the debt limit
    Question("mortgage_insurance_premiums", "money", _NOTHING),  # on that loan; Schedule A has a line for them from 2026 on
    Question("charity_not_cash", "money", _NOTHING),    # the part of itemized_amounts.charity that was not money
    Question("charity_not_public", "money", _NOTHING),  # of the money, what Form 1040 line 12f leaves out: IRC 170(p)
    Question("qualified_tips", "money", _NOTHING),
    Question("qualified_overtime", "money", _NOTHING),  # the half of time-and-a-half, in box 1. On Form W-2 from 2026 on
    Question("car_loan_interest", "money", _NOTHING),
)
ANSWERS = frozenset(q.id for q in QUESTIONS)


class Work:
    def __init__(self, facts: ReturnFacts):
        self.facts = facts
        self.check = Check(facts)
        self.s = Sheet(facts.year)
        self.notes: list[Note] = []
        self.entries: dict[str, dict[str, str]] = {}
        self.exempt = 0  # of the taxpayer's pay, by treaty: on line 1z and off again on line 8
        self.year = facts.year
        self.form = "f1040" if facts.form == "1040" else "f1040nr"  # the return itself, for a part that both forms have
        self.status = facts.filing_status
        self.listed: list[people.Person] = []  # everybody on the list, as household.dependents saw them
        self.home_child = False  # an own child at home, dependent or released: household.dependents
        self.shared_child = False  # one supported by several, and nobody who opens Head of household: household.dependents
        self.joint = facts.filing_status == JOINT
        self.people: tuple[str, ...] = ("taxpayer", "spouse") if self.joint else ("taxpayer",)
        self.law = law(facts.year)
        # Where Schedule D's rows came from: documents on lines 1a and 8a, Form 8949 pages on the others.
        self.direct: dict[str, list[FactDocument]] = {}
        self.abroad: Any = None  # what foreign_interest.py worked out of the entries about banks abroad
        self.shares = Shares()  # what employer_stock.py found out about each Form 1099-B
        self.pages: dict[str, list[tuple[str, str]]] = {}

    def cite(self, key: str) -> Citation:
        return source(self.year, key)

    # ── reading ──────────────────────────────────────────────────────────────
    def says(self, question: str, person: str = "taxpayer") -> Any:
        return self.facts.answers.get(f"{person}.{question}")

    def need(self, question: str, person: str = "taxpayer") -> Any:
        return self.check.need(question, person)

    def refuse(self, code: str, **params: Any) -> None:
        self.check.refuse(code, **params)

    def note(self, code: str, **params: Any) -> None:
        found = Note(code=code, params=params)
        if found not in self.notes:
            self.notes.append(found)

    def docs(self, kind: str, owner: str | None = None) -> list[FactDocument]:
        return [d for d in self.facts.documents if d.kind == kind and owner in (None, d.owner)]

    def ticked(self, item: str) -> bool:
        return item in (self.says("other_items") or ())

    def dollars(self, question: str, person: str = "taxpayer") -> Decimal:
        return self.says(question, person) or Decimal(0)

    def for_status(self, amounts: Any) -> Any:
        """A threshold with a joint figure and one for every other return."""
        return amounts["married_filing_jointly" if self.joint else "other"]

    # ── writing ──────────────────────────────────────────────────────────────
    def add(self, form: str, name: str, boxes: Mapping[tuple[str, str], Decimal], answers: Mapping[str, Decimal] | None = None,
            citations: Iterable[Citation] = ()) -> int:
        """Boxes and amounts the person gave, added with their cents. Nothing is written when there is nothing."""
        answers = {k: v for k, v in (answers or {}).items() if v}
        boxes = {k: v for k, v in boxes.items() if v}
        if not boxes and not answers:
            return 0
        inputs: list[Ref] = [*(box(*key) for key in boxes), *(answer(key) for key in answers)]
        return self.s.put(
            form, name, calc.irs_round(sum([*boxes.values(), *answers.values()], Decimal(0))),
            "document" if boxes else "answer", "sum_boxes" if boxes else "entered", inputs, citations)

    def carry(self, form: str, name: str, from_form: str, from_line: str) -> int:
        """Copy an amount to another form, unless it is zero there."""
        if not self.s.amount(from_form, from_line):
            self.s.blank(form, [name], [line(from_form, from_line)])
            return 0
        return self.s.copy(form, name, from_form, from_line)
