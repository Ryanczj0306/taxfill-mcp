"""Which scope computes a return, and the guard in front of every scope.

A scope is one file in ``compute/scopes/`` with a module-level ``SCOPE``; nothing else has to be registered, so scopes
can be written side by side. A scope declares the documents, boxes and answers it uses. What it does not declare makes
it refuse: that is how a fact nobody planned for is noticed."""
from __future__ import annotations

import functools
import importlib
import pkgutil
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from taxfill_core.compute.lines import form_of
from taxfill_core.compute.models import ComputedReturn, FactDocument, Note, OutOfScope, Problem, ReturnFacts, Source
from taxfill_core.compute.questions import ABOUT_PAYSTUBS, QUESTIONS, SAME_PAPER, Question, is_none
from taxfill_core.compute.years import ESTIMATE_YEARS, RETURN_YEARS
from taxfill_core.datadir import knowledge_dir
from taxfill_core.discovery import load_form_pack
from taxfill_core.knowledge import Citation, KnowledgePack, load_knowledge

__all__ = ["YEARS", "ANY_BOX", "Check", "Scope", "all_questions", "block", "checked", "compute_return", "law", "money",
           "scopes", "source", "worked_kinds"]

YEARS = (*RETURN_YEARS, *ESTIMATE_YEARS)
ANY_BOX: frozenset[str] | None = None  # every box of the kind may be filled


@dataclass(frozen=True)
class Scope:
    """``matches`` names what keeps these facts out of the scope altogether (filing status, residency); a scope that does
    not match is asked nothing more. ``check`` adds every problem inside it. ``compute`` runs only when there is none."""

    id: str
    order: int  # the first that takes the facts computes them
    matches: Callable[[ReturnFacts], list[Problem]]
    check: Callable[["Check"], None]
    compute: Callable[[ReturnFacts], ComputedReturn]
    documents: Mapping[str, frozenset[str] | None]  # kind: the boxes that may be filled
    answers: frozenset[str] = frozenset()  # question ids whose answer the scope reads
    questions: tuple[Question, ...] = field(default=())  # its own, beside compute.questions.QUESTIONS


class Check:
    """Collects a scope's problems. ``need`` and ``refuse`` never stop at the first. ``offered``: the keys of the questions
    the return is computed without."""

    def __init__(self, facts: ReturnFacts):
        self.facts = facts
        self.problems: list[Problem] = []
        self.offered: list[str] = []

    def add(self, kind: str, code: str, **params: Any) -> None:
        found = Problem(code=code, params=params, kind=kind)
        if found not in self.problems:
            self.problems.append(found)

    def refuse(self, code: str, **params: Any) -> None:
        self.add("out_of_scope", code, **params)

    def need(self, question: str, person: str = "taxpayer") -> Any:
        """The answer, or None with ``question_open`` or ``question_unknown`` added."""
        key = f"{person}.{question}"
        if key in self.facts.unknown:
            self.add("unknown", "question_unknown", question=question, person=person)
            return None
        value = self.facts.answers.get(key)
        if value is None:
            self.add("missing", "question_open", question=question, person=person)
        return value

    def offer(self, question: str, person: str = "taxpayer") -> Any:
        """The answer, or None: then the return is worked without it, and ``Question.without`` is the note that says so."""
        key = f"{person}.{question}"
        if key not in self.offered:
            self.offered.append(key)
        return self.facts.answers.get(key)

    def take(self, problems: Iterable[Problem], offered: Iterable[str]) -> None:
        """What another check of the same facts found."""
        for p in problems:
            self.add(p.kind, p.code, **p.params)
        self.offered += [key for key in offered if key not in self.offered]

    def need_box(self, document: FactDocument, box: str) -> None:
        self.add("missing", "document_box_missing", document_id=document.id, box=box)


@functools.lru_cache(maxsize=8)
def _pack(year: int, base: str) -> KnowledgePack:
    return load_knowledge("federal", year, base_dir=base)


def law(year: int) -> KnowledgePack:
    """The year's federal knowledge, read once (a pack takes about a tenth of a second). Do not change it."""
    return _pack(year, str(knowledge_dir()))


def block(year: int, name: str) -> dict[str, Any]:
    """Facts that only the calculator reads, such as ``nonresident_income``: at the top of the year's knowledge, under
    ``tax``, or with all the others in ``return_calculator`` while no other tool may show them (output freeze KG8)."""
    pack = law(year)
    top = pack.model_extra or {}
    return next(place[name] for place in (top, pack.tax.model_extra or {}, top.get("return_calculator") or {}) if name in place)


def source(year: int, key: str) -> Citation:
    """Where the year's form or instructions print a rule."""
    return Citation.model_validate(block(year, "return_sources")[key])


def money(document: FactDocument, box: str) -> Decimal | None:
    """A money box, or None when it was not typed."""
    raw = document.boxes.get(box)
    return Decimal(raw) if isinstance(raw, str) and raw else None


@functools.cache
def scopes() -> tuple[Scope, ...]:
    package = importlib.import_module("taxfill_core.compute.scopes")
    found = [importlib.import_module(f"{package.__name__}.{m.name}").SCOPE
             for m in pkgutil.iter_modules(package.__path__) if not m.name.startswith("_")]
    if len({s.id for s in found}) != len(found):
        raise ValueError("two scopes share an id")
    return tuple(sorted(found, key=lambda s: (s.order, s.id)))


@functools.cache
def worked_kinds() -> frozenset[str]:
    """The kinds of documents that some scope works with."""
    return frozenset(kind for scope in scopes() for kind in scope.documents)


@functools.cache
def all_questions() -> dict[str, Question]:
    out = {q.id: q for q in QUESTIONS}
    for scope in scopes():
        for question in scope.questions:
            if out.setdefault(question.id, question) != question:
                raise ValueError(f"two questions share the id {question.id}")
    return out


def _filled(value: str | bool) -> bool:
    if isinstance(value, bool):
        return value
    try:
        return Decimal(value) != 0
    except ArithmeticError:
        return bool(value.strip())


def _coverage(scope: Scope, check: Check) -> None:
    """Every document kind, every filled box and every answer that says something: used by the scope, or a refusal."""
    for document in check.facts.documents:
        if document.kind not in scope.documents:
            split = check.facts.residency.status == "dual_status" and document.kind in worked_kinds()
            check.refuse("document_kind_not_covered", document_id=document.id, document_kind=document.kind, **({"split_year": True} if split else {}))
            continue
        allowed = scope.documents[document.kind]
        if allowed is not None:
            for name, value in document.boxes.items():
                if name not in allowed and _filled(value) and (name in document.projected or not document.projected):
                    check.refuse("box_not_covered", document_id=document.id, document_kind=document.kind, box=name)
    known = all_questions()
    for key, value in check.facts.answers.items():
        person, _, id_ = key.partition(".")
        question = known.get(id_)
        if id_ in scope.answers or id_ in ABOUT_PAYSTUBS or value is None:  # paystubs.py has read these
            continue
        if question is None or not (value in question.neutral or question.control == "words" and is_none(value)):
            check.refuse("answer_not_covered", question=id_, person=person)
    for key in check.facts.unknown:
        person, _, id_ = key.partition(".")
        # shared.check_documents asks about a pair that is still alike, paystubs.py about a pay stub that is still needed.
        if id_ not in scope.answers and id_ != SAME_PAPER and id_ not in ABOUT_PAYSTUBS:
            check.add("unknown", "question_unknown", question=id_, person=person)


def checked(facts: ReturnFacts) -> tuple[Scope, Check]:
    """The scope that computes these facts and a check without problems, or the nearest scope and all of its problems."""
    if facts.year not in YEARS:
        check = Check(facts)
        check.refuse("year_not_covered", year=facts.year)
        return scopes()[0], check
    tried: list[tuple[Scope, Check, bool, int]] = []
    for scope in scopes():
        check = Check(facts)
        check.take(scope.matches(facts), ())
        inside, unplanned = not check.problems, 0
        if inside:
            _coverage(scope, check)
            unplanned = sum(p.kind == "out_of_scope" for p in check.problems)
            scope.check(check)
            if not check.problems:
                return scope, check
        tried.append((scope, check, inside, unplanned))
    # A scope that matched comes before one that did not. A person who only has questions to answer is asked those of the
    # simplest scope that will do. When none will, the widest says why, the one with the fewest documents, boxes and
    # answers it has no use for: "this document is not covered" would be wrong from a scope next to one that takes it.
    def nearest(entry: tuple[Scope, Check, bool, int]) -> tuple[bool, bool, int, int]:
        scope, check, inside, unplanned = entry
        outside = inside and any(p.kind == "out_of_scope" for p in check.problems)
        return not inside, outside, unplanned, -scope.order if outside else scope.order

    scope, check, *_ = min(tried, key=nearest)
    return scope, check


def _worked_without(check: Check) -> list[Note]:
    """What the figures leave out because an offered question has no answer, one note for the questions that share it."""
    open_: dict[str, list[str]] = {}
    for key in check.offered:
        if check.facts.answers.get(key) is None:
            open_.setdefault(all_questions()[key.partition(".")[2]].without, []).append(key)
    return [Note(code=code, params={"questions": keys}) for code, keys in open_.items() if code]


def _drafts(done: ComputedReturn) -> list[Note]:
    """The forms with a figure that rests on a draft: the form itself is one (its pack says so), or a rule on it was read in
    one (its citation is an irs-dft address)."""
    forms = [form for form in dict.fromkeys(map(form_of, (*done.forms, *done.boxes)))
             if load_form_pack(form, done.year, "federal").source_status == "draft" or any(
                 "irs-dft/" in f"{c.source} {c.url}" for name, lines in done.forms.items() if form_of(name) == form
                 for line in lines.values() for c in line.source.citations)]
    return [Note(code="drafts_used", params={"forms": forms})] if forms else []


def _from_paystubs(done: ComputedReturn, documents: Iterable[FactDocument]) -> ComputedReturn:
    """Where a line reads a box of a Form W-2 that a pay stub stands in for, what that box is worked from. A sum of such boxes is
    a projection."""
    boxes = {(d.id, name): origin for d in documents for name, origin in d.projected.items()}
    if not boxes:
        return done

    def told(source: Source) -> Source:
        found = [boxes.get((ref.document_id, ref.box), [ref]) for ref in source.inputs]
        if found == [[ref] for ref in source.inputs]:
            return source
        return source.model_copy(update={
            "op": "projected_from_paystub" if source.op == "sum_boxes" else source.op,
            "inputs": [ref for i, refs in enumerate(found) for ref in refs if not any(ref in before for before in found[:i])]})

    return done.model_copy(update={
        "forms": {form: {name: line.model_copy(update={"source": told(line.source)}) for name, line in lines.items()}
                  for form, lines in done.forms.items()},
        "not_due": {form: {name: told(source) for name, source in lines.items()} for form, lines in done.not_due.items()}})


def compute_return(facts: ReturnFacts) -> ComputedReturn:
    """The whole return, or :class:`OutOfScope` with every reason and no figure.

    The result is one computation. It may not serve as its own ``independent`` values in ``verify_form``."""
    scope, check = checked(facts)
    if check.problems:
        raise OutOfScope(check.problems)
    done = _from_paystubs(scope.compute(facts), facts.documents)
    return done.model_copy(update={"notes": [*facts.notes, *_worked_without(check), *done.notes, *_drafts(done)]})
