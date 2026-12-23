"""The shapes of a packet: the sheets that go together, and what stands in each cell of them.

Shared by ``packet`` (what is on the sheets), ``packet_pdf`` (onto paper and back), ``return_review`` (what the person has
checked) and ``filing_steps`` (what to do with the paper). Codes and values only; the one text here is that of a
:class:`Statement`, which is printed, in English.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.compute.models import Note, Ref, Source
from taxfill_core.knowledge import Citation

__all__ = [
    "PACKET_CODES", "Address", "Bank", "Blank", "ByHand", "Cell", "CellAt", "CellSource", "Goal", "Packet", "PacketError",
    "PaperAnswers", "PaperCheck", "PaperQuestion", "PersonLine", "Personal", "Sheet", "Statement", "source_of",
]

Goal = Literal["file", "amend", "compare", "estimate"]

PACKET_CODES = frozenset({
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
    return CellSource(**source.model_dump())


class Cell(_Model):
    """A filled place. An amount is in whole dollars with its sign; ``box`` is always True, because an empty box is no cell."""

    kind: Literal["amount", "count", "box", "text"]
    value: bool | int | str
    source: CellSource


class Blank(_Model):
    """A place that the form wants filled and the packet leaves open. Exactly one of the three says how it is filled."""

    field: str | None = Field(default=None, description="A detail of :class:`Personal`: 'taxpayer.tax_id', 'address.street'.")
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


class ByHand(_Model):
    """What the person has to write, sign or add on paper."""

    code: str = Field(description="One of packet.BY_HAND_CODES.")
    params: dict[str, Any] = Field(default_factory=dict)
    needed: bool = Field(default=True, description="The packet is not finished without it, so an unstamped export waits "
                                                   "until the person has said that they will do it.")
    at: list[CellAt] = Field(default_factory=list, description="Its places on the sheets. Empty for a form that has no pack.")


class Statement(_Model):
    """A page of our own that goes along because the instructions ask for one. The person's name and tax ID head it at
    the export."""

    code: str = Field(description="One of packet.STATEMENT_CODES.")
    params: dict[str, Any] = Field(default_factory=dict)
    title: str
    text: list[str] = Field(description="English paragraphs, as they are printed.")
    signed: bool = Field(default=False, description="Needs a signature of its own.")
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
    control: Literal["text", "date", "country", "yes_no", "choice", "rows"]
    options: list[str] = Field(default_factory=list)
    columns: list["PaperQuestion"] = Field(default_factory=list)
    most: int | None = Field(default=None, description="Letters that fit the cell, or rows that fit the form.")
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

    def sheet(self, key: str) -> Sheet | None:
        return next((s for s in self.sheets if s.key == key), None)


class PaperCheck(_Model):
    """One result of ``verify_filing`` or of reading the paper back, without its sentence."""

    part: Literal["assertions", "relations", "clipping", "checkboxes", "identity", "cross_form", "read_back"]
    form: str = Field(description="The key of the sheet.")
    lines: list[str] = Field(default_factory=list)
    relation: str | None = Field(default=None, description="As the pack prints it: '9 == 1z + 2b'.")
    status: Literal["PASS", "FAIL", "SKIPPED"]


# ── personal details: typed for one export, never stored ─────────────────────
class _Private(BaseModel):
    """Neither its text nor an error about it shows a value: these objects pass through code that may log or raise."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(...)"

    __str__ = __repr__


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

    :attr:`Blank.field` names a detail: ``<person>.first``, ``.last``, ``.full`` ("First Last"), ``.tax_id``, ``.occupation``,
    ``.ip_pin``; ``couple.full``, the "Name(s) shown on return", with both names on a joint return; ``address.<part>`` and
    ``address.line``, all of it in one line; ``home_address``; ``phone``; ``email``; ``bank.routing``, ``bank.account``,
    ``bank.checking``, ``bank.savings``.
    """

    people: dict[str, PersonLine] = Field(default_factory=dict, description="'taxpayer', 'spouse', 'dependent_1', ...")
    address: Address = Field(default_factory=Address)
    home_address: str = Field(default="", description="Form 8843: the address in the country of residence, in one line.")
    phone: str = ""
    email: str = ""
    bank: Bank = Field(default_factory=Bank)


PaperQuestion.model_rebuild()
