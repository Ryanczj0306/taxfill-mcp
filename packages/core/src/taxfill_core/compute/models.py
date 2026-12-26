"""What the return calculator takes and gives. Codes and figures only, no sentences."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation

__all__ = [
    "ComputedReturn", "Dependent", "FactDocument", "FactsResult", "Line", "Note", "OutOfScope", "Outcome", "Problem",
    "Ref", "Residency", "ReturnFacts", "STATUS_OF_BOX", "Source",
]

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
