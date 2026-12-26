"""The shapes of a packet: the sheets that go together, and what stands in each cell of them.

Shared by ``packet`` (what is on the sheets), ``packet_pdf`` (onto paper and back), ``return_review`` (what the person has
checked) and ``filing_steps`` (what to do with the paper). Codes and values only; the one text here is that of a
:class:`Statement`, which is printed, in English.
"""
from __future__ import annotations

import re
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from taxfill_core.compute.models import ComputedReturn, Note, Ref, ReturnFacts, Source
from taxfill_core.compute.years import ESTIMATE_YEARS
from taxfill_core.knowledge import Citation
from taxfill_core.read_return import FiledReturn

__all__ = [
    "PACKET_CODES", "STAMP_REASONS", "Address", "Bank", "Blank", "ByHand", "Cell", "CellAt", "CellSource", "Goal", "Packet",
    "PacketError", "PaperAnswers", "PaperCheck", "PaperQuestion", "PersonLine", "Personal", "Sheet", "StampReason",
    "Statement", "source_of",
]

Goal = Literal["file", "amend", "compare", "estimate"]

# Why every page is stamped. No reason: nothing stands against signing it.
StampReason = Literal["estimate", "comparison", "too_early", "check_failed", "not_checked", "question_open", "by_hand_open"]
STAMP_REASONS: tuple[StampReason, ...] = get_args(StampReason)

PACKET_CODES = frozenset({
    "year_not_covered",  # {year}: there are no forms of that year here, or it can only be estimated and the goal is another
    "amendment_incomplete",  # {missing: [{code, params}]}: what the draft of the amended return still needs
    "blank_needed",      # {forms}: an official blank is not on this computer yet
    "fill_refused",      # {form, lines}: the filler would not write it
    "does_not_fit",      # {form, line}: longer than its cell; never cut
    "not_printable",     # {field}: a letter that the form's font does not have
    "read_back_failed",  # {form, line}: the printed page does not say what the packet says
    "stamp_failed",      # {form, page}
})


class PacketError(ValueError):
    """No paper. ``params`` holds form keys, lines and names of fields, never a value."""

    def __init__(self, code: str, **params: Any):
        self.code, self.params = code, params
        super().__init__(f"{code} {params}" if params else code)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── what stands in a cell ────────────────────────────────────────────────────
class CellSource(_Model):
    """Where a cell comes from. The calculator's four kinds, and two more: ``filed``, a line of the return as it was filed,
    and ``scope``, a fact that holds for every return of this kind (``code`` says which: "not a trust")."""

    kind: Literal["document", "calculation", "law", "answer", "filed", "scope"]
    op: str = Field(default="", description="One of compute_return.OPS, or empty.")
    code: str | None = None
    inputs: list[Ref] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


def source_of(source: Source) -> CellSource:
    if source.op == "as_filed":  # the checkup takes lines 36 and 38 over from the return that was sent
        return CellSource(**{**source.model_dump(), "kind": "filed", "op": "copy"})
    return CellSource(**source.model_dump())


class Cell(_Model):
    """A filled place. An amount is in whole dollars with its sign; ``box`` is always True: an empty box is no cell."""

    kind: Literal["amount", "count", "box", "text"]
    value: bool | int | str
    source: CellSource
    statement: str | None = Field(default=None, description="The code of the page of our own that has what the cell has no room for.")


class Blank(_Model):
    """A place that the form wants filled and the packet leaves open. Exactly one of the three says how it is filled."""

    field: str | None = Field(default=None, description="A detail of :class:`Personal`: 'taxpayer.tax_id', 'address.zip'.")
    question: str | None = Field(default=None, description="The key of an open paper question: 'taxpayer.oi_visa_change'.")
    by_hand: str | None = Field(default=None, description="The code of a :class:`ByHand`.")

    @property
    def why(self) -> Literal["personal", "question", "by_hand"]:
        return "personal" if self.field else "question" if self.question else "by_hand"


class CellAt(_Model):
    sheet: str
    line: str


# ── the sheets ───────────────────────────────────────────────────────────────
class Sheet(_Model):
    key: str = Field(description="The pack's key; a further copy has its number: 'f8949_2'.")
    pack: str
    copy_no: int = Field(default=1, ge=1)
    role: Literal["amended_return", "return", "statement", "schedule", "attachment"] = Field(
        description="``statement``: the second main form of a dual-status year. ``attachment``: a form that is no schedule "
                    "of the return, as Form 8843.")
    sequence: str | None = Field(default=None, description="Attachment Sequence No. as printed: '12A'.")
    cells: dict[str, Cell] = Field(default_factory=dict)
    blanks: dict[str, Blank] = Field(default_factory=dict)
    not_asked: list[str] = Field(
        default_factory=list, description="Lines that the form or its checks want filled, and that the instructions leave "
                                          "empty here: Part III of a teacher's Form 8843. No failed check, and a page with "
                                          "nothing else on it does not go along.")
    people: dict[str, str] = Field(default_factory=dict, description="Row: the person it is about ('dependent_1'); '' is the "
                                                                     "whole sheet, as a further Form 8863.")
    top: str = Field(default="", description="Words across the top of page 1, where the form has no cell: 'Deceased', the "
                                             "name and the day. '{spouse.full}' is that detail of :class:`Personal`, or a "
                                             "line to write on; so is '{}'.")


class ByHand(_Model):
    """What the person has to write, sign or add on paper."""

    code: str = Field(description="One of packet.BY_HAND_CODES.")
    params: dict[str, Any] = Field(default_factory=dict)
    needed: bool = Field(default=True, description="The packet is not finished without it, so an unstamped export waits "
                                                   "until the person has said that they will do it.")
    at: list[CellAt] = Field(default_factory=list, description="Its places on the sheets; ``line`` may be one that no pack "
                                                               "has ('signature'). Empty for paper that the person adds.")


class Statement(_Model):
    """A page of our own that goes along because the instructions ask for one. The person's name and tax ID head it at
    the export."""

    code: str = Field(description="One of packet.STATEMENT_CODES.")
    params: dict[str, Any] = Field(default_factory=dict)
    title: str
    text: list[str] = Field(description="English paragraphs, as they are printed.")
    details: dict[int, str] = Field(
        default_factory=dict, description="A paragraph that ends with a line to write on: the detail of :class:`Personal` "
                                          "that is printed there instead, if it is typed for the export.")
    running: dict[int, int] = Field(
        default_factory=dict, description="A paragraph with a count that goes on every day until a year is over, and what "
                                          "of it stays the same: the days that are not in it. return_review goes by that, "
                                          "or the page would have to be checked again each morning.")
    signed: bool = Field(default=False, description="Needs a signature of its own.")
    people: list[str] = Field(default_factory=list, description="Whose page it is, and who signs it if it is signed: the "
                                                               "statement of one spouse on a joint return. Empty: of those "
                                                               "who sign the return.")
    inputs: list[Ref] = Field(default_factory=list, description="The answers that it repeats, beside the paper's questions "
                                                                "that name it in ``at``.")
    citations: list[Citation] = Field(default_factory=list)


# ── what only the paper asks ─────────────────────────────────────────────────
class PaperAnswers(_Model):
    """interview.json's ``paper_answers`` and ``paper_by_hand``, both by '<person>.<question>'."""

    answers: dict[str, Any] = Field(default_factory=dict)
    by_hand: list[str] = Field(default_factory=list, description="'I will write it on the paper myself.'")


class PaperQuestion(_Model):
    """A fact that changes no amount. ``rows`` takes a list of objects with the keys in ``columns``."""

    id: str
    person: str = "taxpayer"
    control: Literal["text", "date", "country", "yes_no", "choice", "number", "rows"]
    options: list[str] = Field(default_factory=list, description="Of a text: phrases to pick from, others are fine too. Of "
                                                                 "rows: ['none'] when an empty list is an answer.")
    columns: list["PaperQuestion"] = Field(default_factory=list)
    most: int | None = Field(
        default=None, description="Letters that fit the cell, rows that fit the form, or the greatest number.")
    optional: bool = Field(default=False, description="The instructions let a person leave it empty.")
    state: Literal["open", "answered", "by_hand"] = "open"
    value: Any = None
    params: dict[str, Any] = Field(default_factory=dict, description="Years, countries and dates the wording needs.")
    at: list[CellAt] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.person}.{self.id}"


class Packet(_Model):
    goal: Goal
    year: int
    sheets: list[Sheet] = Field(description="In the order in which they are put together.")
    questions: list[PaperQuestion] = Field(default_factory=list)
    by_hand: list[ByHand] = Field(default_factory=list)
    statements: list[Statement] = Field(default_factory=list)
    explanation: str | None = Field(default=None, description="Part II of Form 1040-X as it will be printed.")
    notes: list[Note] = Field(default_factory=list)
    facts: ReturnFacts | None = Field(
        default=None, exclude=True, repr=False,
        description="What ``build_packet`` was given, for return_review: a cell names the boxes and answers it comes from, "
                    "and what they say is here. In no dump.")
    computed: ComputedReturn | None = Field(
        default=None, exclude=True, repr=False,
        description="The same for the lines of a schedule that is not among the sheets: an amended return leaves out one "
                    "that has not changed.")
    filed: FiledReturn | None = Field(
        default=None, exclude=True, repr=False, description="The same for the cells of kind ``filed``.")

    def sheet(self, key: str) -> Sheet | None:
        return next((s for s in self.sheets if s.key == key), None)

    @property
    def signers(self) -> list[str]:
        """Who signs, 'taxpayer' and 'spouse', as the packet's ``signature`` entry says: a spouse who died does not. Nobody
        signs the estimate of a year that cannot be filed yet."""
        if self.year in ESTIMATE_YEARS:
            return []
        (people,) = (entry.params["people"] for entry in self.by_hand if entry.code == "signature")
        return people


class PaperCheck(_Model):
    """One result of ``verify_filing`` or of reading the paper back, without its sentence."""

    part: Literal["assertions", "relations", "clipping", "checkboxes", "identity", "cross_form", "read_back"]
    form: str = Field(description="The key of the sheet.")
    lines: list[str] = Field(default_factory=list)
    relation: str | None = Field(default=None, description="As the pack prints it: '9 == 1z + 2b'.")
    status: Literal["PASS", "FAIL", "SKIPPED"]


# ── personal details: typed for one export, never stored ─────────────────────
class _Private(BaseModel):
    """Neither its text nor an error about it shows what was typed, nor a name that is none of its own ("*" in the error's
    ``loc``): these objects pass through code that may log or raise."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    @model_validator(mode="wrap")
    @classmethod
    def _tell_nothing(cls, data: Any, handler: Any) -> Any:
        """``hide_input_in_errors`` speaks for the error's text alone: ``errors()`` and ``json()`` have the input as well."""
        try:
            return handler(data)
        except ValidationError as error:
            found = error.errors(include_input=False)
        raise ValidationError.from_exception_data(cls.__name__, [
            {"type": e["type"], "loc": tuple("*" if n == 0 and name not in cls.model_fields else name
                                             for n, name in enumerate(e["loc"])),
             "ctx": e.get("ctx", {}), "input": None} for e in found], hide_input=True)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(...)"

    __str__ = __repr__


_PERSON = re.compile(r"taxpayer|spouse|dependent_[1-9][0-9]?")


class PersonLine(_Private):
    first: str = Field(default="", description="First name and middle initial.")
    last: str = ""
    tax_id: str = Field(default="", description="SSN or ITIN, digits only.")
    occupation: str = ""
    ip_pin: str = ""


class Address(_Private):
    street: str = ""
    apt: str = ""
    city: str = ""
    state: str = Field(default="", description="Two letters.")
    zip: str = ""
    foreign_country: str = ""
    foreign_province: str = ""
    foreign_postal: str = ""


class Bank(_Private):
    routing: str = ""
    account: str = ""
    kind: Literal["checking", "savings"] | None = None


class Personal(_Private):
    """All of it may be empty: what is empty is written by hand.

    :attr:`Blank.field` and :attr:`Statement.details` name a detail: ``<person>.first``, ``.last``, ``.full`` ("First Last"),
    ``.tax_id``, ``.occupation``, ``.ip_pin``; ``couple.full``, the "Name(s) shown on return", with both names on a joint
    return; ``address.<part>``, ``address.line``, all of it in one line, and ``address.us_line``, the same if it is in the
    United States; ``home_address``; ``spouse_address``; ``phone``; ``email``; ``bank.routing``, ``bank.account``, ``bank.checking``,
    ``bank.savings``.
    """

    people: dict[str, PersonLine] = Field(default_factory=dict, description="'taxpayer', 'spouse', 'dependent_1', ...")
    address: Address = Field(default_factory=Address)
    home_address: str = Field(default="", description="The address in the country of residence, in one line: a treaty "
                                                      "statement asks for it.")
    spouse_address: str = Field(default="", description="Of a husband or wife who lives elsewhere, in one line: the statement "
                                                        "of a joint return by choice wants it. Empty: that of the return.")
    phone: str = ""
    email: str = ""
    bank: Bank = Field(default_factory=Bank)

    @field_validator("people", mode="before")
    @classmethod
    def _only_people(cls, people: Any) -> Any:
        """The key names a detail that cannot be printed (``not_printable``), so it is one of ours and not repeated here."""
        if isinstance(people, dict) and not all(_PERSON.fullmatch(str(key)) for key in people):
            raise ValueError("not a person of the return")
        return people


PaperQuestion.model_rebuild()
