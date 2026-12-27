"""What the return calculator takes and gives. Codes and figures only, no sentences."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation

__all__ = [
    "ByChoice", "ComputedReturn", "Dependent", "FactDocument", "FactsResult", "FirstYear", "JointChoice", "JointOption", "Line", "Note",
    "OutOfScope", "Outcome", "Person", "Problem", "Ref", "Residency", "ReturnFacts", "STATUS_OF_BOX", "Side", "Source",
]

Person = Literal["taxpayer", "spouse"]

FilingStatus = Literal[
    "single", "married_filing_jointly", "married_filing_separately", "head_of_household", "qualifying_surviving_spouse",
]
# Form 1040's checkbox names, which a filed return keeps, and the names used everywhere else.
STATUS_OF_BOX: dict[str, FilingStatus] = {
    "single": "single", "mfj": "married_filing_jointly", "mfs": "married_filing_separately",
    "hoh": "head_of_household", "qss": "qualifying_surviving_spouse"}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── refusals ─────────────────────────────────────────────────────────────────
class Problem(_Model):
    """One reason there is no figure. ``params`` holds ids, years and positions, never what the person typed."""

    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    kind: Literal["missing", "unknown", "out_of_scope"] = Field(
        description="missing: not answered or entered yet. unknown: the person answered 'I don't know'. out_of_scope: the "
                    "facts are there and this version does not compute them.")


class OutOfScope(ValueError):
    """The return is not computed. ``problems`` lists every reason found, and nothing is returned beside them."""

    def __init__(self, problems: list[Problem]):
        self.problems = problems
        super().__init__(", ".join(p.code for p in problems))


# ── facts ────────────────────────────────────────────────────────────────────
class FactDocument(_Model):
    """An entered document: money as '6800.00', checkboxes as true or false. An absent box was not typed."""

    id: str
    kind: str
    owner: Literal["taxpayer", "spouse", "joint"] = "taxpayer"
    payer: str = ""
    boxes: dict[str, str | bool] = Field(default_factory=dict)
    projected: dict[str, list["Ref"]] = Field(
        default_factory=dict, description="Of a Form W-2 that a pay stub stands in for: its boxes, and the pay stub's boxes and "
                                          "the answers each is worked from (paystubs.py). ``boxes`` has those of both papers.")


class Dependent(_Model):
    name: str
    relationship: str | None = None
    born: date | None = None
    has_ssn: bool | None = None
    us_status: bool | None = Field(default=None, description="A U.S. citizen, national or resident, or a resident of Canada or "
                                                             "Mexico.")
    only_canada_or_mexico: bool | None = Field(default=None, description="``us_status`` rests on the home in Canada or Mexico "
                                                                         "alone: a dependent who brings no credit.")


class Residency(_Model):
    """The settled answer of ``residency_profile.classify_person``, or of the citizen and green card tests."""

    status: Literal["resident", "nonresident", "dual_status"]
    starting_date: date | None = Field(default=None, description="The residency starting date of a dual-status year.")
    citizen: bool = False
    country: str | None = Field(default=None, description="Country of citizenship, as the profile has it.")
    statuses_in_year: list[str] = Field(default_factory=list, description="Visa statuses held in the tax year.")
    practical_training: bool = Field(default=False, description="Some of the tax year was OPT, STEM OPT or the cap gap after it.")
    result: dict[str, Any] | None = Field(default=None, description="classify's own result, when it was asked.")
    next_year_test_met_on: date | None = Field(
        default=None, description="The day the next year's substantial presence test was met, where the First-Year Choice is "
                                  "open and the stays are known. Pub. 519 (2025) ch. 1: no Form 1040 with it before that day.")
    next_year: Literal["resident", "nonresident"] | None = Field(
        default=None, description="The status in the next year, by its days so far. None: not known, or it was not asked.")


class FirstYear(_Model):
    """The First-Year Choice of one person, by the days: open now (``met``), or once enough days of the next year are over."""

    start: date = Field(description="The first of the 31 days in a row, and with the choice the first day of residency.")
    end_of_31_days: date
    present_until: date = Field(description="The last day of the stay without a break that starts there, in the tax year.")
    absences_counted: list[date] = Field(default_factory=list, description="At most five days abroad that count as days here.")
    met: bool = Field(description="The next year's day test is met by the days so far.")
    day: date | None = Field(description="No Form 1040 with the choice before that day: the day the next year's test was met, or "
                                         "without ``met`` the first on which it can be. None: not known, because only a total of "
                                         "days is on record or the person is away.")
    days_needed: int = Field(description="Days in the next year that the test takes.")
    days_next_year: int = Field(description="Of those, the days so far.")
    counted_to: date | None = Field(default=None, description="The day they are counted to. None: that year has not begun.")


class Side(_Model):
    """One of the couple, without any choice of the two."""

    person: Person
    residency: Residency | None = None
    january_1: Literal["resident", "nonresident"] | None = None
    december_31: Literal["resident", "nonresident"] | None = Field(default=None, description="Without a First-Year Choice.")
    first_year: FirstYear | None = Field(default=None, description="None: that choice is not open, or nobody needs it.")
    family_alone: bool = Field(default=False, description="Days are left out as those of a student's or visitor's family, while the "
                                                          "other one was no exempt individual. Whether they count is not settled.")
    problems: list[Problem] = Field(default_factory=list, description="What keeps the residency open.")


class JointOption(_Model):
    """One way to a joint return by choice."""

    section: Literal["g", "h"] = Field(description="IRC 6013(g), which goes on in later years, or 6013(h), once in a lifetime.")
    first_year_choices: list[Person] = Field(default_factory=list, description="Who makes the First-Year Choice before it.")
    names: list[Person] = Field(description="Whose name goes beside the box in the Filing Status section.")
    met: bool = Field(default=True, description="Every First-Year Choice in it can be made by now.")
    day: date | None = Field(default=None, description="The return cannot be sent before. None: no First-Year Choice, or not known.")


class JointChoice(_Model):
    """Whether two spouses can choose to be treated as U.S. residents all year and file jointly. Nobody's choice is made
    here, and the order of ``options`` says nothing about which is better."""

    state: Literal["not_needed", "open", "in_force", "not_open", "not_settled"]
    sides: list[Side] = Field(default_factory=list, description="The taxpayer and the spouse.")
    options: list[JointOption] = Field(default_factory=list, description="With open; with in_force the one that goes on.")
    reasons: list[str] = Field(default_factory=list, description="With not_open: joint_choice.REASONS. TOO_LATE also with not_needed and in_force.")
    problems: list[Problem] = Field(default_factory=list, description="With not_settled: the questions, and what cannot be judged.")


class ByChoice(_Model):
    """The return treats both spouses as U.S. residents all year because they chose it. Their own residency still decides
    about Social Security and Medicare tax, Form 8843 and what a treaty gives a student."""

    section: Literal["g", "h"]
    in_force: bool = Field(description="Made for an earlier year: no new statement, but the box and the name again.")
    names: list[Person]
    own: dict[Person, Residency]
    first_year: dict[Person, FirstYear] = Field(default_factory=dict, description="Of each who makes the First-Year Choice.")
    met: bool = True
    day: date | None = Field(default=None, description="As in JointOption.")


class ReturnFacts(_Model):
    """Everything known about one return.

    ``answers`` is keyed ``<person>.<question>``, as the questionnaire is ("taxpayer.birth_date"); a question without a
    key was not answered. ``unknown`` lists the keys answered "I don't know". The questions are
    :data:`taxfill_core.compute.questions.QUESTIONS` and those a scope adds.
    """

    year: int
    form: Literal["1040", "1040-NR"] = Field(description="A year that ends as a resident is a 1040, dual status included.")
    filing_status: FilingStatus
    residency: Residency
    documents: list[FactDocument] = Field(default_factory=list)
    dependents: list[Dependent] = Field(default_factory=list)
    answers: dict[str, Any] = Field(default_factory=dict)
    unknown: list[str] = Field(default_factory=list)
    notes: list["Note"] = Field(default_factory=list, description="Carried into the computed return.")
    spouse_died_in_year: bool = False
    printed_cost: list[str] = Field(default_factory=list, exclude=True, description=(
        "Ids of Forms 1099-B whose cost is taken as the broker printed it, an empty one as 0: how checkup.py finds that a return "
        "that was sent did so. Never of a return that is worked out for somebody."))
    share_pay_left_out: bool = Field(default=False, exclude=True, description=(
        "For checkup.py too: the pay in shares that no Form W-2 has is not on the return either."))
    wash_sales_left_out: bool = Field(default=False, exclude=True, description=(
        "For checkup.py too: of wash sales the return has what the broker printed in box 1g, and nothing more."))
    filed_rates: dict[str, Decimal] = Field(default_factory=dict, exclude=True, description=(
        "For checkup.py too: the currency for one dollar at which a return that was sent seems to have changed interest from abroad."))
    by_choice: ByChoice | None = Field(default=None, description="``residency`` is then a resident's all year. None: by nobody's choice.")


class FactsResult(_Model):
    """``facts`` once nothing stops a computation, else every reason in ``problems``."""

    facts: ReturnFacts | None = None
    problems: list[Problem] = Field(default_factory=list)
    scope_id: str | None = Field(default=None, description="The scope that computes these facts, or the nearest one.")
    offered: list[str] = Field(default_factory=list, description="Keys of questions that may stay open: the return is worked "
                                                                 "without an answer, and a note says what that leaves out.")
    first_year_choice: str | None = Field(default=None, description="residence.FirstYearChoice, for a return that was sent.")
    statuses: list[str] = Field(default_factory=list, description="The filing statuses the answers so far leave open.")
    status_rests_on: dict[str, list[str]] = Field(
        default_factory=dict, description="By filing status: the answers that keep it out (facts.status_rests_on).")
    joint: JointChoice | None = Field(default=None, description="Of a married couple: the joint return by choice.")


# ── the return ───────────────────────────────────────────────────────────────
class Ref(_Model):
    """One input of a line: a line of a form, a box of a document, or an answer."""

    form: str | None = None
    line: str | None = None
    document_id: str | None = None
    box: str | None = None
    question: str | None = Field(default=None, description="'taxpayer.birth_date'")


class Source(_Model):
    kind: Literal["document", "calculation", "law", "answer"]
    op: str = Field(description="One of taxfill_core.compute.sheet.OPS.")
    inputs: list[Ref] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class Line(_Model):
    amount: int
    source: Source


class Outcome(_Model):
    kind: Literal["refund", "owed", "even"]
    amount: int = Field(ge=0)


class Note(_Model):
    """Something the person should know that does not stop the computation."""

    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class ComputedReturn(_Model):
    """A whole return in whole dollars. These figures are one computation: they may not be handed to ``verify_form`` as
    its own ``independent`` check (ADR-0003)."""

    year: int
    form: Literal["1040", "1040-NR"]
    filing_status: FilingStatus
    scope_id: str
    forms: dict[str, dict[str, Line]] = Field(description="Form pack key: line: figure. A blank line has no entry.")
    boxes: dict[str, list[str]] = Field(default_factory=dict, description="Form pack key: checkboxes to tick.")
    entries: dict[str, dict[str, str]] = Field(
        default_factory=dict, description="Form pack key: line: text to write (a date, a country, a treaty article).")
    not_due: dict[str, dict[str, Source]] = Field(
        default_factory=dict, description="Lines that were worked and stay blank, with the lines, boxes or answers that "
                                          "decide it. '*' is every other line of a form that is not needed.")
    outcome: Outcome
    notes: list[Note] = Field(default_factory=list)


FactDocument.model_rebuild()
ReturnFacts.model_rebuild()
