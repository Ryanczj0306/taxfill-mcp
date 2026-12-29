"""What the returns of the states share: the facts they start from, the questions they ask, and the form while it is filled."""
from __future__ import annotations

import functools
from collections.abc import Iterable, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.amounts import whole_dollars
from taxfill_core.compute.engine import money
from taxfill_core.compute.models import (
    ComputedReturn,
    FactDocument,
    Line,
    Note,
    OutOfScope,
    Outcome,
    Problem,
    Ref,
    ReturnFacts,
    Source,
)
from taxfill_core.compute.questions import Question
from taxfill_core.compute.sheet import OPS, Sheet, answer, box
from taxfill_core.datadir import knowledge_dir, read_yaml
from taxfill_core.discovery import load_form_pack
from taxfill_core.knowledge import Citation
from taxfill_core.verify import relations

__all__ = ["COMMON", "STATE_OPS", "ComputedState", "StateQuestion", "StateReturn", "StateSheet", "Work", "by_steps", "figures",
           "question_key", "refs", "schedule_tax", "table_tax"]

# How a figure on a state's form came about: the federal ones that fit, and these.
STATE_OPS = (
    "copy", "add", "subtract", "subtract_not_below_zero", "calculate", "sum_boxes", "entered", "count", "smaller_of", "fixed_amount",
    "tax_table", "tax_schedule", "standard_deduction", "credit_phaseout",
    "from_federal",          # a line of the federal return
    "tax_worksheet",         # New York: above an income the lower brackets are taken back
    "surtax",                # a rate of the income above an amount
    "household_credit",      # New York's tables by income and family
    "city_surcharge",        # Yonkers: a share of the state tax
    "school_credit",         # New York City
    "us_interest",           # interest on what the United States owes, which no state may tax
)
_FEDERAL = "f1040"

# What every state asks. Each state adds its own.
COMMON: tuple[Question, ...] = (
    Question("both_residents", "yes_no"),   # a joint return: both lived there all year
    Question("us_dividends", "money"),      # the part of a fund's dividends from what the United States owes
    Question("use_tax", "money"),           # on purchases without sales tax
    Question("paid_ahead", "money"),        # estimated tax, with an extension, and applied from last year
)
# Lines of Form 1040 with income that is not covered. Whatever is not wages, interest or dividends is on one of them.
_NOT_COVERED = ("1b", "1c", "1d", "1e", "1f", "1g", "1h", "1i", "2a", "4a", "4b", "5a", "5b", "6a", "6b", "7a", "8", "10")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StateQuestion(_Model):
    """One question of a state, open or answered. ``value`` is as it is stored: an amount is '120.00'."""

    id: str
    control: Literal["yes_no", "money", "choice", "items"]
    options: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    value: Any = None


class ComputedState(_Model):
    """A whole state return in whole dollars. One computation, which may not serve as its own check (ADR-0003)."""

    forms: dict[str, dict[str, Line]] = Field(description="Form pack key: line: figure. A blank line has no entry.")
    boxes: dict[str, list[str]] = Field(default_factory=dict)
    entries: dict[str, dict[str, str]] = Field(default_factory=dict, description="Form pack key: line: a number of people or months.")
    outcome: Outcome
    notes: list[Note] = Field(default_factory=list)


class StateReturn(_Model):
    """``computed`` once nothing is open, else ``problems``. ``questions`` are all that matter with the answers so far."""

    state: str
    form: str
    questions: list[StateQuestion] = Field(default_factory=list)
    problems: list[Problem] = Field(default_factory=list)
    computed: ComputedState | None = None


def question_key(state: str, id_: str) -> str:
    """'ca.use_tax': how a source names the answer."""
    return f"{state.lower()}.{id_}"


def figures(state: str, year: int) -> dict[str, Any]:
    """The facts that only this calculator reads. Do not change them."""
    return _load(knowledge_dir() / "state_returns" / f"{state.lower()}_{year}.yaml")


@functools.lru_cache(maxsize=8)
def _load(path: Path) -> dict[str, Any]:
    return read_yaml(path)


# ── tax ──────────────────────────────────────────────────────────────────────
Row = tuple[int, Decimal, Decimal]  # over, tax there, rate


def schedule_tax(rows: Iterable[Row], income: Decimal | int) -> Decimal:
    """The tax with its cents."""
    income = Decimal(income)
    over, base, rate = [row for row in rows if income > row[0] or row[0] == 0][-1]
    return base + (income - over) * rate


def table_tax(rows: Iterable[Row], low: Decimal, high: Decimal) -> int:
    """A cell of a printed table: the tax at the middle of its row."""
    return whole_dollars(schedule_tax(rows, (low + high) / 2))


def by_steps(rows: Iterable[Iterable[int]], income: int) -> tuple[int, ...] | None:
    """What a table prints beside the first income that is not exceeded. None: beyond its last row."""
    return next((tuple(rest) for limit, *rest in rows if income <= limit), None)


# ── the form ─────────────────────────────────────────────────────────────────
class StateSheet(Sheet):
    """A state's forms beside the finished Form 1040, which they carry lines from."""

    def __init__(self, year: int, state: str, federal: ComputedReturn):
        super().__init__(year)
        self.jurisdiction = f"states/{state.lower()}"
        self.entries: dict[str, dict[str, str]] = {}
        self.forms = {_FEDERAL: dict(federal.forms[_FEDERAL])}

    def pack(self, form: str):
        return load_form_pack(form, self.year, "federal" if form == _FEDERAL else self.jurisdiction)

    def put(self, form: str, name: str, amount: int, kind: str, op: str, inputs: Iterable[Ref] = (),
            citations: Iterable[Citation] = ()) -> int:
        if op not in STATE_OPS and op not in OPS:
            raise ValueError(f"unknown op {op!r}: add it to STATE_OPS")
        self.forms.setdefault(form, {})[name] = Line(
            amount=amount, source=Source(kind=kind, op=op, inputs=list(inputs), citations=list(citations)))
        return amount

    def write(self, form: str, name: str, text: str) -> None:
        self.entries.setdefault(form, {})[name] = text

    def finish(self, statement: str | None = None) -> None:
        """Every printed relation of the state's forms, and what they carry from the federal return and from each other."""
        for form in [f for f in {**self.forms, **self.boxes, **self.entries} if f != _FEDERAL]:
            pack = self.pack(form)
            known = {f.line: f.type for f in pack.fields}
            lines = self.forms.get(form, {})
            wrong = [n for n in lines if known.get(n) != "money"] + [n for n in self.boxes.get(form, ()) if known.get(n) != "checkbox"] + [
                n for n in self.entries.get(form, ()) if known.get(n) != "text"]
            if wrong:
                raise _failed(form, f"line {wrong[0]}")
            for check in relations(pack, {k: v.amount for k, v in lines.items()}):
                if check.status != "PASS":
                    raise _failed(form, check.relation)
            for relation in pack.cross_form:
                self._carried(form, relation)
            self.forms[form] = {name: lines[name] for name in known if name in lines}  # as printed


def _failed(form: str, relation: str) -> OutOfScope:
    return OutOfScope([Problem(code="internal_check_failed", params={"form": form, "relation": relation}, kind="out_of_scope")])


# ── the facts and the questions ──────────────────────────────────────────────
class Work:
    """One state's return while its facts are read: collects the questions and every reason for having no figure."""

    def __init__(self, state: str, facts: ReturnFacts, federal: ComputedReturn, said: Mapping[str, Any],
                 questions: Iterable[Question]):
        self.known = {q.id: q for q in questions}
        self.state, self.facts, self.federal, self.said = state, facts, federal, said
        self.year = facts.year
        self.law = figures(state, facts.year)
        self.questions: list[StateQuestion] = []
        self.problems: list[Problem] = []
        self.notes: list[Note] = []
        self.status = facts.filing_status
        self.joint = self.status == "married_filing_jointly"
        self.people = ("taxpayer", "spouse") if self.joint else ("taxpayer",)
        self.w2s = [d for d in facts.documents if d.kind == "W-2"]
        out = {n.params.get("person") for n in federal.notes if n.code == "not_a_dependent"}
        self.dependents = [d for n, d in enumerate(facts.dependents, 1) if f"dependent_{n}" not in out]

    # reading
    def line(self, name: str, form: str = _FEDERAL) -> int:
        found = self.federal.forms.get(form, {}).get(name)
        return found.amount if found else 0

    def says(self, question: str, person: str = "taxpayer") -> Any:
        return self.facts.answers.get(f"{person}.{question}")

    @property
    def claimed(self) -> list[str]:
        """Who can be claimed as a dependent on somebody else's return."""
        return [p for p in self.people if self.says("claimed_as_dependent", p)]

    def cite(self, *names: str) -> list[Citation]:
        return [Citation(**self.law["sources"][name]) for name in names]

    def ref(self, question: str) -> Ref:
        return answer(question_key(self.state, question))

    # problems and questions
    def refuse(self, code: str, kind: str = "out_of_scope", **params: Any) -> None:
        found = Problem(code=code, params=params, kind=kind)
        if found not in self.problems:
            self.problems.append(found)

    def ask(self, id_: str, **params: Any) -> Any:
        """The answer, or None with ``state_question_open`` added. Money as a Decimal."""
        known, value = self.known[id_], self.said.get(id_)
        self.questions.append(StateQuestion(id=id_, control=known.control, options=list(known.options), params=params, value=value))
        if value is None:
            self.refuse("state_question_open", "missing", question=id_)
            return None
        return Decimal(value) if known.control == "money" else value

    # what every state checks
    def check_federal(self) -> None:
        """The state starts from the federal income, so what is on those lines decides what the state has to look at."""
        if self.federal.form != "1040" or self.facts.residency.status != "resident":
            return self.refuse("state_needs_form_1040")
        if self.status == "married_filing_separately":
            return self.refuse("state_filing_status_not_covered", filing_status=self.status)
        if other := [n for n in _NOT_COVERED if self.line(n)]:
            self.refuse("state_income_not_covered", lines=other)
        if any("treaty" in entry.source.op for lines in self.federal.forms.values() for entry in lines.values()):
            self.refuse("state_treaty_not_covered")
        if "sched_a" in self.federal.forms:
            self.refuse("state_itemized_not_covered")
        if any(d.kind == "paystub" or d.projected for d in self.facts.documents):
            self.refuse("state_paystub_not_covered")
        return None

    def check_w2s(self) -> None:
        for d in self.w2s:
            named, wages, withheld = str(d.boxes.get("15_state") or "").strip().upper(), money(d, "16"), money(d, "17")
            if not named:
                if wages or withheld:
                    self.refuse("state_w2_without_state", "missing", document_id=d.id)
                else:
                    self.notes.append(Note(code="state_w2_says_nothing", params={"document_id": d.id}))
            elif named != self.state:
                self.refuse("state_w2_of_another_state", document_id=d.id, state=named)
            elif wages is None:
                self.refuse("state_wages_missing", "missing", document_id=d.id)
            elif abs(wages - (money(d, "1") or Decimal(0))) >= 1:
                self.refuse("state_wages_differ", document_id=d.id)

    def both_here(self) -> None:
        if self.joint and self.ask("both_residents") is False:
            self.refuse("state_spouse_elsewhere")

    def checklist(self) -> None:
        """What else changes this state's return and is not worked out. Nothing ticked is the answer []."""
        for item in self.ask("state_items") or ():
            self.refuse("state_item_not_covered", item=item)

    def fund_interest(self) -> Decimal | None:
        """The part of a fund's dividends that comes from what the United States owes. Asked only where there are dividends."""
        if not self.line("3b"):
            return Decimal(0)
        found = self.ask("us_dividends", most=self.line("3b"))
        if found is not None and whole_dollars(found) > self.line("3b"):
            self.refuse("state_amount_too_high", "missing", question="us_dividends", most=self.line("3b"))
        return found

    # amounts
    def boxes(self, name: str, documents: Iterable[FactDocument] | None = None) -> dict[tuple[str, str], Decimal]:
        found = {(d.id, name): money(d, name) for d in (self.w2s if documents is None else documents)}
        return {key: amount for key, amount in found.items() if amount}

    def us_interest(self) -> dict[tuple[str, str], Decimal]:
        """Form 1099-INT box 3: "Interest on U.S. Savings Bonds and Treasury obligations"."""
        return self.boxes("3", [d for d in self.facts.documents if d.kind == "1099-INT"])

    def outcome_note(self, outcome: Outcome) -> None:
        if outcome.kind == "owed" and outcome.amount >= self.law["penalty_from"]:
            self.notes.append(Note(code="state_underpayment_possible"))


def refs(amounts: Iterable[tuple[str, str]]) -> list[Ref]:
    return [box(document, name) for document, name in amounts]
