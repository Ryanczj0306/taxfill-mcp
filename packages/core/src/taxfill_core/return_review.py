"""What the person has checked on the forms, ``review.json`` beside ``filed.json``, and the state of every cell.

No state is stored. :func:`review` works it out at each read from the packet, the checks and the stored file. For a cell that
was confirmed the file has its value and everything it rested on then: its inputs, the lines those come from, and so on down
to the boxes of the documents and the answers. It counts as checked only while all of that is as it was. So a correction
three lines before a figure is seen there too, also where a limit or the rounding leaves the figure itself alone.

Plain arithmetic that the paper prints (:data:`ARITHMETIC`) need not be compared by hand. Such a line follows from the lines
before it, once the check of a relation that settles its amount has passed and every line in that relation is settled.
Without such a check, or where the sources go round in a circle, it is an item to look at like everything else. So is a sum
that has lost a line: a blank adds up as zero, and no arithmetic shows that something is missing. For that the file also
keeps the lines that each one was last worked from.

A page of our own is one item, :data:`PAGE_TEXT` of its code: the person reads it whole. The file has a digest of it, because
the text repeats amounts and payers of documents that may be deleted.

The file has the rules of :mod:`taxfill_core.filed_return`: owner-only JSON with a ``schema``, written atomically under the
workspace lock, refused behind a link, changed only by who names the stored revision, and removed by ``purge_return``.

Who a dependent is, the file says only as a digest: it needs no name and no birth date, and would keep them after the
person took somebody off the list.

What was confirmed is forgotten when the person takes it back, when a document or a filed return that it rested on is
deleted, or a dependent has gone, and with the return.
A cell that is gone for another reason (another goal, an answer that makes a form unnecessary) keeps its record. When it
comes back with the same value on the same grounds it is checked, because that is what the person looked at; else it has
changed.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from datetime import date
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from pydantic_core import to_jsonable_python

from taxfill_core.calc import irs_round
from taxfill_core.compute.engine import all_questions
from taxfill_core.compute.lines import form_of
from taxfill_core.compute.models import Dependent, Ref, Residency, ReturnFacts
from taxfill_core.compute.years import ESTIMATE_YEARS, RETURN_YEARS
from taxfill_core.entered_documents import looks_like_tax_id
from taxfill_core.filler import PLANNING_STAMP
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import CELL_RULES, STATEMENT_CODES
from taxfill_core.packet_models import (
    STAMP_REASONS,
    ByHand,
    Cell,
    CellAt,
    CellSource,
    Goal,
    Packet,
    PaperCheck,
    StampReason,
    source_of,
)
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP, half_width, has_plain_form, unprintable
from taxfill_core.return_answers import questions_revision
from taxfill_core.schemas.formpack import split_relation_guard
from taxfill_core.verify import evaluate_expression
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError

__all__ = [
    "ARITHMETIC", "EXPLANATION_LETTERS", "EXPLANATION_LINES", "PAGE_TEXT", "REVIEW_CODES", "CellState", "Change",
    "CheckedCell", "Export", "FormsRevision", "Progress", "Review", "ReviewError", "ReviewRef", "Reviewed", "Worked",
    "acknowledge", "delete_review", "export_grounds", "forget_deleted", "forms_revision", "known_besides", "load_review", "mark", "note_export",
    "review", "save_explanation",
]

# The steps the paper itself proves. Any other one is an item: no printed calculation shows a table, a limit, a worksheet, or
# a sum that was taken with its cents.
ARITHMETIC = frozenset({"copy", "add", "subtract", "subtract_not_below_zero", "multiply", "calculate"})

PAGE_TEXT = "text"  # the ``line`` of a :class:`~taxfill_core.packet_models.Statement`, whose code is the ``sheet``

REVIEW_CODES = frozenset({
    "cell_not_there",      # {sheet, line}: "?" for a name that is not shaped like one
    "cell_failed",         # {sheet, line}: a check found that it does not fit
    "by_hand_not_there",   # {code}
    "too_long",            # {field, lines, letters}: what one attached page holds
    "not_printable",       # {field, plain}: a letter that the form's font does not have; ``plain``: it has a plain form
    "looks_like_tax_id",   # {field}
    "invalid",             # {fields}: not the shape of the request
    "review_damaged",
})
# "Explain each change in Part II. If you need more space, attach a statement" (Instructions for Form 1040-X (Rev. December
# 2025), Column B, p. 7). Part II itself holds about 17 lines of 127 letters, one attached page about 40 of 90.
EXPLANATION_LINES, EXPLANATION_LETTERS = 40, 90
_NAME = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*")

At = tuple[str, str]  # (sheet, line)


class ReviewError(ValueError):
    """What was asked cannot be stored, or what is stored cannot be read. ``problems`` lists every reason; none repeats a
    value."""

    def __init__(self, *problems: tuple[str, dict[str, Any]]):
        self.problems = [{"code": code, "params": params} for code, params in problems]
        super().__init__(", ".join(code for code, _ in problems))


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── what is stored ───────────────────────────────────────────────────────────
class ReviewRef(Ref):
    """An input as it is stored."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    filed: bool = Field(default=False, description="A line of the return as it was filed, not one of the packet's.")


class CheckedCell(_Model):
    value: bool | int | str = Field(description="Of a page of our own its digest.")
    inputs: list[tuple[ReviewRef, Any]] = Field(
        default_factory=list, description="Everything it rested on, the nearest first; None for what was blank.")
    at: str = ""


_Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,40}$")]


class Export(_Model):
    """One file that was made. Only keys and codes: no amount, no name."""

    at: str = Field(default="", pattern=r"^[0-9TZ:.+-]{0,40}$")
    goal: Goal
    sheets: list[_Key]
    stamp: str | None = Field(default=None, pattern=r"^[A-Z][A-Z \u2014-]{0,79}$", description="The words on every page.")
    reasons: list[StampReason] = Field(default_factory=list)
    grounds: str = Field(default="", pattern=r"^[0-9a-f]{0,64}$", description="What it was made from: :func:`export_grounds`.")


class Worked(_Model):
    """A line as it was when something was last confirmed, or before a line it was worked from went. The amounts are None
    once a document has been deleted."""

    value: bool | int | str | None = None
    inputs: list[tuple[ReviewRef, bool | int | str | None]] = Field(
        description="The lines right before it, as far as the person has looked at them.")


class Review(_Model):
    revision: str = Field(default="", description='Send it back with a change. "" when nothing is stored.')
    checked: dict[str, dict[str, CheckedCell]] = Field(default_factory=dict, description="Sheet: line.")
    worked: dict[str, dict[str, Worked]] = Field(default_factory=dict, description="Sheet: line. ``mark`` keeps it.")
    explanation: str | None = Field(default=None, description="The person's text for Part II of Form 1040-X.")
    by_hand: list[ByHand] = Field(default_factory=list, description="What the person said they will do on the paper.")
    exports: list[Export] = Field(default_factory=list)


# ── what is worked out ───────────────────────────────────────────────────────
class Change(_Model):
    """Something behind a cell that is not what it was when the cell was confirmed. ``before`` and ``now`` are None as well
    where the file has a digest: another person stands in the list of dependents."""

    ref: ReviewRef
    how: Literal["value", "added", "removed"]
    before: Any = None
    now: Any = None


class CellState(_Model):
    state: Literal["open", "checked", "changed", "follows", "waits", "failed"]
    before: bool | int | str | None = Field(
        default=None, description="``changed``: the value that was confirmed. None for a page of our own, and for a sum "
                                  "after a document was deleted.")
    changes: list[Change] = Field(default_factory=list, description="``changed``: why, the nearest first.")


class Progress(_Model):
    items: int = Field(description="Cells the person looks at. The others follow from them, or wait for them.")
    checked: int
    changed: int
    failed: int


class Reviewed(_Model):
    states: dict[str, dict[str, CellState]]
    progress: Progress
    stamp: list[StampReason] = Field(description="Why every page is stamped. Empty: nothing stands against signing it.")


def _same(one: Any, other: Any) -> bool:
    """True is not 1 here, and an answer can be a list or an object."""
    return json.dumps(one, sort_keys=True) == json.dumps(other, sort_keys=True)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _shown(value: Any) -> Any:
    return None if isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) else value  # nobody can read a digest


@functools.lru_cache(maxsize=64)
def _lines(pack: str, year: int) -> frozenset[str]:
    return frozenset(f.line for f in federal_pack(pack, year).fields)


def _inputs(cell: Cell) -> list[ReviewRef]:
    """What a source names, and what it leaves unsaid: the filing status, which every table, limit and worksheet goes by, the
    country of a treaty, and whose answer 'dependent_1' is, which is only a place in the list."""
    source = cell.source
    found = [ReviewRef(**ref.model_dump(), filed=source.kind == "filed" and ref.form is not None) for ref in source.inputs]
    if source.kind in ("law", "calculation") and source.op not in ARITHMETIC:
        found.append(ReviewRef(question="taxpayer.filing_status"))
    if source.op in ("treaty_exemption", "times_rate"):
        found.append(ReviewRef(question="taxpayer.citizenship"))
    people = [ref.question.partition(".")[0] for ref in found if ref.question and ref.question.startswith("dependent_")]
    return [*found, *(ReviewRef(question=person) for person in people)]


def _who(facts: ReturnFacts, place: int) -> str | None:
    """Who 'dependent_2' is, None past the end of the list. A corrected spelling makes nobody else of a child, so the name
    counts only where the birth date does not say who it is: none is given, or twins have the same."""
    if place > len(facts.dependents):
        return None
    who = facts.dependents[place - 1]
    alone = who.born is not None and sum(other.born == who.born for other in facts.dependents) == 1
    return _digest(who.model_dump(mode="json", exclude={"name": alone}))


def known_besides(facts: ReturnFacts) -> dict[str, Any]:
    """What is known besides the answers, by the names that sources have for it (those of ``compute.residence``). classify
    ends a stay that goes on today. Here one that goes beyond the year has no end, or a page would change every night. In an
    estimate the days are counted to the end of the year, so there one that goes on to its last day has no end either: when
    the year is over, nothing has changed."""
    last = f"{facts.year}-12-31"
    ended = f"{facts.year}-12-30" if facts.year in ESTIMATE_YEARS else last

    def settled_on(person: str, own: Residency) -> dict[str, Any]:
        given = (own.result or {}).get("inputs") or {}
        return {
            f"{person}.citizenship": own.country,
            f"{person}.visa_periods": given.get("visa_periods"),
            f"{person}.presence": {
                "stays": [[came, left if left <= ended else None] for came, left in given.get("stays") or () if came <= last],
                "days": {year: days for year, days in (given.get("days_by_year") or {}).items() if int(year) <= facts.year},
                "first_day": given.get("first_day_present")},
            f"{person}.first_entry": given.get("first_us_entry"),
            f"{person}.green_card_since": given.get("lpr_start") or given.get("is_lawful_permanent_resident"),
            f"{person}.filed_forms": given.get("prior_year_return_form"),
        }

    return {
        "taxpayer.filing_status": facts.filing_status,
        "taxpayer.dependents": _digest([_who(facts, n + 1) for n in range(len(facts.dependents))]),
        **settled_on("taxpayer", facts.residency),
        **(settled_on("spouse", facts.by_choice.own["spouse"]) if facts.by_choice else {}),
    }


class _Amounts:
    """The amounts of one relation by the names in it: a line of its own sheet, or '<sheet>.<line>'. Remembers what was asked
    for. ``moved`` is counted ``by`` dollars more."""

    def __init__(self, packet: "_Cells", sheet: str, moved: At | None, by: int):
        self.packet, self.sheet, self.moved, self.by = packet, sheet, moved, by
        self.read: list[At] = []

    def get(self, name: str) -> int | None:
        sheet, _, line = name.partition(".")
        at = (sheet, line) if sheet in self.packet.packs else (self.sheet, name)
        self.read.append(at)
        cell = self.packet.cells.get(at)
        if cell is None:
            return None
        if cell.kind not in ("amount", "count"):
            raise ValueError("not a number")
        return cell.value + (self.by if at == self.moved else 0)


class _Cells:
    """The cells of a packet: what stands behind each, and what its checks prove."""

    def __init__(self, packet: Packet):
        self.packet = packet
        self.packs = {sheet.key: sheet.pack for sheet in packet.sheets}
        pages: dict[str, list[Any]] = {}  # two pages can have one code: Form 8843, lines 7 and 11
        for page in packet.statements:  # of a count that goes on every day, what stays the same
            text = [page.running.get(number, paragraph) for number, paragraph in enumerate(page.text)]
            pages.setdefault(page.code, []).append([page.title, text])
        self.pages = {(code, PAGE_TEXT): Cell(kind="text", value=_digest(text), source=CellSource(kind="answer"))
                      for code, text in pages.items()}
        self.cells: dict[At, Cell] = {
            (s.key, line): cell for s in packet.sheets for line, cell in s.cells.items()} | self.pages
        # And the lines of a schedule that stays out of an amended return, because others still come from them.
        self.known = {(form, line): Cell(kind="amount", value=found.amount, source=source_of(found.source))
                      for form, lines in (packet.computed.forms if packet.computed else {}).items() if form not in self.packs
                      for line, found in lines.items()} | self.cells
        self.paper = {q.key: q.value for q in packet.questions}
        self.told = known_besides(packet.facts) if packet.facts else {}
        self._before: dict[At, set[At]] = {}

    # what stands behind a cell
    def rests_on(self, at: At) -> dict[ReviewRef, Any]:
        """Its inputs, what they come from, and so on to the boxes and the answers, the nearest first."""
        found: dict[ReviewRef, Any] = {}
        if at[1] == "explanation":  # its cell may say only that a page is attached
            found[ReviewRef(question="explanation")] = self.packet.explanation
        steps = [at]
        for step in steps:  # grows as it is read, and ends: each input is taken once
            for ref in _inputs(self.known[step]) if step in self.known else ():
                if ref not in found:
                    found[ref] = to_jsonable_python(self._value(ref))
                    if ref.form and not ref.filed:
                        steps.append((ref.form, ref.line))
        return found

    def _value(self, ref: ReviewRef) -> Any:
        """None for a blank line, a box that was not typed, a question that was not asked, and a document that is gone."""
        if ref.question in self.paper:
            return self.paper[ref.question]
        here, packet = ref.form in self.packs and not ref.filed, self.packet
        given = packet.filed if ref.filed else packet.computed if ref.form else packet.facts
        if given is None and not here:  # never a guess: what cannot be compared must not count as unchanged
            raise ValueError("a cell rests on what the packet lacks: build it with its facts, the computed and the filed "
                             "return")
        if ref.filed:
            form = given.forms.get(ref.form)
            line, box = (form.lines.get(ref.line), form.boxes.get(ref.line)) if form else (None, None)
            return line.raw if line else box.checked if box else None
        if ref.form:
            return cell.value if (cell := self.known.get((ref.form, ref.line))) else None
        if ref.document_id:
            document = next((d for d in given.documents if d.id == ref.document_id), None)
            if document is None or ref.box is None:
                return document
            about = {"payer": document.payer, "payer_name": document.payer, "owner": document.owner, "kind": document.kind}
            return {**about, **document.boxes}.get(ref.box)
        return self._answer(ref.question or "")

    def _answer(self, key: str) -> Any:
        facts = self.packet.facts
        if key in self.told:
            return self.told[key]
        if key in facts.answers:
            return facts.answers[key]
        person, _, name = key.partition(".")
        if person == "history":  # payments, and what the IRS made of the return: amounts that Form 1040-X itself shows
            return None
        if re.fullmatch(r"dependent_[1-9][0-9]?", person):
            place = int(person[10:])
            field = {"birth_date": "born", "relation": "relationship"}.get(name, name)
            if field in ("", "name", "born"):
                return _who(facts, place)
            if field in Dependent.model_fields:
                return getattr(next(iter(facts.dependents[place - 1:]), None), field, None)
        if name in all_questions():
            return None
        # A name that nothing here has. What it says cannot be seen, so any change to what the packet was made from counts.
        rest = facts.model_dump(mode="json", exclude={"notes": True, "residency": {"result", "next_year_test_met_on"}})
        return _digest(to_jsonable_python([self.told, rest, self.packet.filed]))

    def about_nobody(self, kept: CheckedCell) -> bool:
        """Whether it rests on a dependent who has gone. No goal has such a cell any more."""
        return any(re.fullmatch(r"dependent_[1-9][0-9]?", ref.question or "") and self._answer(ref.question) is None
                   for ref, _ in kept.inputs)

    # what the checks say
    def _holds(self, check: PaperCheck, moved: At | None = None, by: int = 0) -> tuple[bool, set[At]]:
        """Whether a relation holds on this packet's amounts, and the cells it reads. Raises ValueError or ArithmeticError
        for one that cannot be worked."""
        amounts = _Amounts(self, check.form, moved, by)
        names = _lines(self.packs[check.form], self.packet.year)
        left, right = (irs_round(evaluate_expression(side, amounts, names))
                       for side in split_relation_guard(check.relation)[0].split("=="))
        return left == right, set(amounts.read)

    def named(self, at: At) -> set[At]:
        """The lines of this return that its source names."""
        source = self.known[at].source
        return {(ref.form, ref.line) for ref in source.inputs if ref.form and source.kind != "filed"}

    def _comes_from(self, at: At, other: At) -> bool:
        """Whether ``other`` is one of the lines behind ``at``, near or far."""
        if at not in self._before:
            seen: set[At] = set()
            steps = [at]
            for step in steps:
                new = (self.named(step) & self.known.keys()) - seen
                seen |= new
                steps += new
            self._before[at] = seen
        return other in self._before[at]

    def _is_arithmetic(self, at: At) -> bool:
        cell = self.cells.get(at)
        return (cell is not None and cell.kind in ("amount", "count") and cell.source.kind == "calculation"
                and cell.source.op in ARITHMETIC and all(ref.form for ref in cell.source.inputs))

    def _comes_out(self, at: At) -> bool:
        """Whether a cell is what its own inputs come to. The engine's rules (Schedule D from every Form 8949, column C of
        Form 1040-X) are no relation of a pack, and a check gives only their lines."""
        cell = self.cells[at]
        amounts = [found.value if (found := self.cells.get((ref.form, ref.line))) else 0 for ref in cell.source.inputs]
        if not amounts or not all(type(a) is int for a in amounts):
            return False
        rest = amounts[0] - sum(amounts[1:])
        return cell.value == {"add": sum(amounts), "subtract": rest, "subtract_not_below_zero": max(0, rest),
                              "copy": amounts[0] if len(amounts) == 1 else None}.get(cell.source.op)

    def proofs(self, checks: Iterable[PaperCheck]) -> dict[At, list[set[At]]]:
        """For each line of plain arithmetic the other cells of every passed check that settles its amount. A relation
        settles a line if it has the line and all its inputs, no line that comes from it, and a dollar more or less breaks
        it: ``5e == min(5e, 5d, 40000)`` does not, nor does ``10 * 8 == 4 * 8`` with line 8 blank."""
        found: dict[At, list[set[At]]] = {}
        for check in checks:
            if check.status != "PASS" or check.part not in ("relations", "cross_form") or check.form not in self.packs:
                continue
            if check.relation is None:
                for at in ((check.form, line) for line in check.lines):
                    if self._is_arithmetic(at) and self._comes_out(at):
                        found.setdefault(at, []).append(self.named(at) & self.cells.keys())
                continue
            try:
                holds, read = self._holds(check)
                for at in read if holds else ():
                    others = (read & self.cells.keys()) - {at}
                    if self._is_arithmetic(at) and self.named(at) <= read \
                            and not any(self._comes_from(other, at) for other in others) \
                            and not self._holds(check, at, 1)[0] and not self._holds(check, at, -1)[0]:
                        found.setdefault(at, []).append(others)
            except (ValueError, ArithmeticError):
                continue
        return found

    def failed(self, checks: Iterable[PaperCheck]) -> set[At]:
        """Every cell a failed check names, on both sides: nobody can say yet which one is wrong."""
        named: set[At] = set()
        for check in checks:
            if check.status == "FAIL":
                named |= {(check.form, line) for line in check.lines}
                if check.relation is not None and check.form in self.packs:
                    try:
                        named |= self._holds(check)[1]
                    except (ValueError, ArithmeticError):
                        pass
        return named & self.cells.keys()


def _settled(first: Iterable[At], needs: Mapping[At, list[set[At]]]) -> set[At]:
    """``first``, and every cell that is settled once all of one of its ``needs`` are. A circle settles nothing."""
    done = set(first)
    while more := {at for at, ways in needs.items() if at not in done and any(way <= done for way in ways)}:
        done |= more
    return done


def _lost(kept: Worked | None, cells: _Cells) -> list[tuple[ReviewRef, Any]]:
    return [(ref, was) for ref, was in kept.inputs if (ref.form, ref.line) not in cells.known] if kept else []


def _compared(kept: CheckedCell | None, value: bool | int | str, now: Mapping[ReviewRef, Any]) -> CellState:
    if kept is None:
        return CellState(state="open")
    before = dict(kept.inputs)
    changes = [Change(ref=ref, how="added", now=_shown(says)) if ref not in before else
               Change(ref=ref, how="value", before=_shown(before[ref]), now=_shown(says))
               for ref, says in now.items() if ref not in before or not _same(before[ref], says)]
    changes += [Change(ref=ref, how="removed", before=_shown(said)) for ref, said in before.items() if ref not in now]
    if not changes and _same(kept.value, value):
        return CellState(state="checked")
    return CellState(state="changed", before=kept.value, changes=changes)


def review(packet: Packet, checks: Iterable[PaperCheck], stored: Review) -> Reviewed:
    """The state of every cell, how far the person is, and why the paper is still stamped.

    ``checks`` are those of this packet (``Typeset.checks``); what could not be checked proves nothing. An open question that
    may be left empty is no reason for a stamp. Raises ValueError for a packet without the facts its cells rest on."""
    checks, cells = list(checks), _Cells(packet)
    failed, proofs = cells.failed(checks), cells.proofs(checks)
    found = {at: CellState(state="failed") for at in failed}
    for sheet, line in proofs.keys() - failed:
        if lost := _lost(kept := stored.worked.get(sheet, {}).get(line), cells):
            found[sheet, line] = CellState(state="changed", before=kept.value, changes=[
                Change(ref=ref, how="removed", before=was) for ref, was in lost])
    unproven = found.keys() | cells.cells.keys() - proofs.keys()
    waiting = {at: proofs[at] for at in _settled(unproven, proofs) - unproven}
    for at in cells.cells.keys() - waiting.keys() - found.keys():
        kept = stored.checked.get(at[0], {}).get(at[1])
        found[at] = _compared(kept, cells.cells[at].value, cells.rests_on(at) if kept is not None else {})
    done = _settled((at for at, state in found.items() if state.state == "checked"), waiting)
    found |= {at: CellState(state="follows" if at in done else "waits") for at in waiting}
    found |= {at: CellState(state=found[at].state) for at in cells.pages}  # nobody can read a digest

    said = [entry.model_dump(mode="json") for entry in stored.by_hand]
    states = [state.state for state in found.values()]
    reasons: dict[StampReason, bool] = {
        "estimate": packet.goal == "estimate" or packet.year not in RETURN_YEARS,
        "comparison": packet.goal == "compare",
        # "You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for" the next year:
        # Pub. 519 (2025) p. 11, on the First-Year Choice.
        "too_early": packet.goal in ("file", "amend") and packet.facts is not None and packet.facts.by_choice is not None and (
            not packet.facts.by_choice.met),
        "check_failed": any(check.status == "FAIL" for check in checks),
        "not_checked": any(state in ("open", "changed", "waits") for state in states),
        "question_open": any(q.state == "open" and not q.optional for q in packet.questions),
        "by_hand_open": any(entry.needed and entry.model_dump(mode="json") not in said for entry in packet.by_hand),
    }
    return Reviewed(
        states={sheet.key: {line: found[sheet.key, line] for line in sheet.cells} for sheet in packet.sheets} | {
            code: {line: found[code, line]} for code, line in cells.pages},
        progress=Progress(items=len(states) - states.count("follows") - states.count("waits"),
                          **{name: states.count(name) for name in ("checked", "changed", "failed")}),
        stamp=[reason for reason in STAMP_REASONS if reasons[reason]])


# ── the store ────────────────────────────────────────────────────────────────
def load_review(ws: Workspace) -> Review:
    """What is stored. Raises ``review_damaged`` for a file that cannot be read; :func:`delete_review` removes it."""
    with ws.locked():
        try:
            data = ws.load_review()
            if data is None:
                return Review()
            data = {key: value for key, value in data.items() if key != "schema"}
            return Review.model_validate({**data, "revision": ws.review_revision()})
        except WorkspaceVersionError:
            raise
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):  # an OSError's text has the path
            raise ReviewError(("review_damaged", {})) from None


def _opened(ws: Workspace, revision: str) -> Review:
    stored = load_review(ws)
    if stored.revision != revision:
        raise WorkspaceConflictError("what was checked changed since it was read; reload it and check again")
    return stored


def _store(ws: Workspace, stored: Review, now: str, **change: Any) -> Review:
    stored = stored.model_copy(update=change)
    data = stored.model_dump(mode="json", exclude={"revision"}, exclude_defaults=True)
    return stored.model_copy(update={"revision": ws.save_review(data, expected_revision=stored.revision, now=now)})


def _name(text: str) -> str:
    """A name from a request, which is not repeated unless it is shaped like one of ours."""
    return text if len(text) <= 80 and _NAME.fullmatch(text) and not looks_like_tax_id(text) else "?"


def _fields(exc: ValidationError, model: type[BaseModel]) -> dict[str, Any]:
    wrong = (error["loc"][0] if error["loc"] else "" for error in exc.errors())
    return {"fields": sorted({str(name) if name in model.model_fields else "*" for name in wrong})}


def mark(ws: Workspace, packet: Packet, checks: Iterable[PaperCheck], items: Iterable[CellAt | Mapping[str, str]], *,
         checked: bool, revision: str, now: str = "") -> Review:
    """Confirm the items, or take it back, in one write; nothing is stored when one of them is refused.

    ``revision`` is that of ``review.json``. What is stored is what ``packet`` says, so the caller makes sure that it is the
    packet the person saw, by comparing :func:`forms_revision` under the same lock. Raises :class:`ReviewError`
    (``cell_not_there``, ``cell_failed``) or :class:`~taxfill_core.workspace.WorkspaceConflictError`."""
    try:
        wanted = [CellAt.model_validate(item, from_attributes=True) for item in items]
    except ValidationError as exc:
        raise ReviewError(("invalid", _fields(exc, CellAt))) from None
    checks, cells = list(checks), _Cells(packet)
    failed = cells.failed(checks) if checked else set()
    with ws._writing():
        stored = _opened(ws, revision)
        problems = [("cell_failed" if (at.sheet, at.line) in failed else "cell_not_there",
                     {"sheet": _name(at.sheet), "line": _name(at.line)}) for at in wanted
                    if (at.sheet, at.line) in failed or (at.sheet, at.line) not in cells.cells
                    and (checked or at.line not in stored.checked.get(at.sheet, {}))]
        if problems:
            raise ReviewError(*problems)
        kept = {sheet: {line: cell for line, cell in lines.items() if not cells.about_nobody(cell)}
                for sheet, lines in stored.checked.items()}
        for at in wanted:
            lines = kept.setdefault(at.sheet, {})
            if checked:
                lines[at.line] = CheckedCell(value=cells.cells[at.sheet, at.line].value,
                                             inputs=list(cells.rests_on((at.sheet, at.line)).items()), at=now)
            else:
                lines.pop(at.line, None)
        stored = stored.model_copy(update={"checked": {sheet: lines for sheet, lines in kept.items() if lines}})
        confirmed = {(at.sheet, at.line) for at in wanted} if checked else set()
        return _store(ws, stored, now, worked=_worked(cells, cells.proofs(checks), stored, confirmed))


def _worked(cells: _Cells, proofs: Mapping[At, list[set[At]]], stored: Review,
            confirmed: set[At]) -> dict[str, dict[str, Worked]]:
    """What each line is worked from now, for :func:`_lost`. A line that has gone stays in the record of the one it is
    missing from until the person has confirmed that one without it."""
    looked = {(sheet, line) for sheet, lines in stored.checked.items() for line in lines}
    seen = _settled(looked, proofs)
    out = {sheet: dict(lines) for sheet, lines in stored.worked.items()}
    for (sheet, line), cell in cells.cells.items():
        kept = out.setdefault(sheet, {}).pop(line, None)
        lost = _lost(kept, cells) if (sheet, line) not in confirmed else []
        near = cells.named((sheet, line)).union(*proofs.get((sheet, line), [])) & cells.cells.keys()
        inputs = [(ReviewRef(form=at[0], line=at[1]), cells.cells[at].value) for at in sorted(near)
                  if at in seen or (sheet, line) in looked]
        if inputs or lost:
            out[sheet][line] = Worked(value=kept.value if lost else cell.value, inputs=[*inputs, *lost])
    return {sheet: lines for sheet, lines in out.items() if lines}


def acknowledge(ws: Workspace, packet: Packet, said: Collection[ByHand], *, revision: str, export: Mapping[str, Any] | None = None,
                now: str = "") -> Review:
    """What the person will do on the paper: this packet's ``by_hand`` entries, all of them, so one left out is taken back. An
    entry is kept as it was read; one that asks for something else later is open again. ``export``: the file that was made
    with it, as :func:`note_export` has it, in the same write."""
    if unknown := sorted({_name(entry.code) for entry in said if entry not in packet.by_hand}):
        raise ReviewError(*(("by_hand_not_there", {"code": code}) for code in unknown))
    made = [] if export is None else [_export(ws, export, now)]
    asked = [entry.model_dump(mode="json") for entry in packet.by_hand]
    with ws._writing():
        stored = _opened(ws, revision)
        others = [entry for entry in stored.by_hand if entry.model_dump(mode="json") not in asked]
        return _store(ws, stored, now, by_hand=[*others, *(entry for entry in packet.by_hand if entry in said)],
                      exports=[*stored.exports, *(_grounded(ws, stored, one) for one in made)])


def save_explanation(ws: Workspace, text: str | None, *, revision: str, now: str = "") -> Review:
    """The person's own words for Part II of Form 1040-X. None, or nothing but blanks, brings the draft back: "You must
    complete Part II" (Form 1040-X (Rev. December 2025), p. 2). Raises :class:`ReviewError`: ``too_long``, ``not_printable``,
    ``looks_like_tax_id``."""
    text = _printed(text) or None if text else None
    with ws._writing():
        return _store(ws, _opened(ws, revision), now, explanation=text)


def _printed(text: str) -> str:
    text = "".join(c for c in half_width(text) if unicodedata.category(c) != "Cf")  # no zero-width characters
    text = "\n".join(" ".join(line.split()) for line in text.splitlines()).strip()
    field = {"field": "explanation"}
    problems: list[tuple[str, dict[str, Any]]] = []
    if sum(len(line) // EXPLANATION_LETTERS + 1 for line in text.split("\n")) > EXPLANATION_LINES:
        problems.append(("too_long", {**field, "lines": EXPLANATION_LINES, "letters": EXPLANATION_LETTERS}))
    if unprintable(text):
        problems.append(("not_printable", {**field, "plain": has_plain_form(text)}))
    if looks_like_tax_id(text):
        problems.append(("looks_like_tax_id", field))
    if problems:
        raise ReviewError(*problems)
    return text


def note_export(ws: Workspace, entry: Mapping[str, Any], *, now: str = "") -> Review:
    """Add ``{goal, sheets, stamp, reasons}`` to the log: keys of sheets that a packet can have, and a stamp of ours. It
    takes no revision: it changes nothing that is shown. Raises :class:`ReviewError` ``invalid``."""
    made = _export(ws, entry, now)
    with ws._writing():
        stored = load_review(ws)
        return _store(ws, stored, now, exports=[*stored.exports, _grounded(ws, stored, made)])


def _grounded(ws: Workspace, stored: Review, made: Export) -> Export:
    return made.model_copy(update={"grounds": export_grounds(ws, stored)})


def export_grounds(ws: Workspace, stored: Review) -> str:
    """An id of all that a file is printed from, but for the day and the person's details. A file whose ``grounds`` are not
    these was made before something changed, so it may no longer say what the return says. The order in which something was
    saved counts for nothing: with the same answers again the file fits again."""
    said = {name: sorted(value) if name in ("paper_by_hand", "unknown") and isinstance(value, list) else value  # sets, as lists
            for name, value in (ws.load_interview() or {}).items()}
    parts = [ws.load_profile(), said, ws.load_filed(), *((i, ws.load_entered(i)) for i in ws.entered_ids())]
    return _digest([*parts, stored.explanation])


def _export(ws: Workspace, entry: Mapping[str, Any], now: str) -> Export:
    try:
        made = Export.model_validate({"at": now, **entry})
    except ValidationError as exc:
        raise ReviewError(("invalid", _fields(exc, Export))) from None
    # Asked only here: the log of a version that has more forms, or words its stamp in another way, is not damaged.
    packs = CELL_RULES.get(ws.year, {})
    ours = {"sheets": all(form_of(key) in packs or key in STATEMENT_CODES for key in made.sheets),
            "stamp": made.stamp in (None, DRAFT_STAMP, COMPARISON_STAMP, PLANNING_STAMP)}
    if not all(ours.values()):
        raise ReviewError(("invalid", {"fields": [name for name, is_ours in ours.items() if not is_ours]}))
    return made


def forget_deleted(ws: Workspace, *documents: str, filed: bool = False, now: str = "") -> None:
    """Before these documents, or the ``filed`` return, are deleted: what rested on them is about them, amounts included, so
    it goes first and has to be looked at again. They count as gone, and so does what is no longer there. In ``worked``
    only the names of the lines stay. A file that cannot be read is left as it is."""
    with ws._writing():
        try:
            stored = load_review(ws)
        except (ReviewError, WorkspaceVersionError):
            return
        there, compared = {None, *ws.entered_ids()} - {*documents}, bool(ws.filed_revision()) and not filed
        kept = {sheet: {line: cell for line, cell in lines.items()
                        if all(ref.document_id in there and (compared or not ref.filed) for ref, _ in cell.inputs)}
                for sheet, lines in stored.checked.items()}
        names = {sheet: {line: Worked(inputs=[(ref, None) for ref, _ in found.inputs]) for line, found in lines.items()}
                 for sheet, lines in stored.worked.items()}
        said = [entry for entry in stored.by_hand if "amount" not in entry.params]  # which document it is from, no one knows
        if (kept, names, said) != (stored.checked, stored.worked, stored.by_hand):
            _store(ws, stored, now, checked={sheet: lines for sheet, lines in kept.items() if lines}, worked=names,
                   by_hand=said)


def delete_review(ws: Workspace, *, now: str = "") -> bool:
    """Remove everything that was checked and said. A damaged file goes too."""
    return ws.delete_review(now=now)


# ── what a page shows ────────────────────────────────────────────────────────
class FormsRevision(NamedTuple):
    revision: str  # everything the page of the forms shows
    figures: str   # the same without what was only confirmed: a typeset sheet stays good while it stands


def forms_revision(ws: Workspace, *, today: date) -> FormsRevision:
    """Two ids of what the forms are made from, for every goal of this return. Profile, questionnaire (the paper's own
    answers are in it), entered documents, the filed return with its history, Part II, and the day, because residency and
    what is due go by it. The log of exports is not on the page and does not count."""
    with ws.locked():
        stored = load_review(ws)
        figures = _digest([questions_revision(ws), ws.filed_revision(), stored.explanation, today.isoformat()])
        said = stored.model_dump(mode="json", include={"checked", "worked", "by_hand"})
        return FormsRevision(_digest([figures, said]), figures)
