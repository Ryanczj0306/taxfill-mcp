"""The filled forms as JSON for the page: every cell with its place, its source and its state. Codes, ids, decimal strings
and shares of a page; the only sentences are those of a page of our own, which is printed in English."""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core.compute.engine import law
from taxfill_core.compute.models import FactDocument, Outcome
from taxfill_core.filing_steps import FilingSteps, choice_too_late, pay_ahead_by, return_due
from taxfill_core.packet_models import ByHand, Cell, CellAt, CellSource, Packet, PaperCheck, PaperQuestion
from taxfill_core.packet_pdf import FilledSheet
from taxfill_core.return_review import PAGE_TEXT, CellState, Change, Review, Reviewed, known_besides, review
from taxfill_web.checkup_view import _cited, _computed, _params, _refs, count_lines, document_name, money
from taxfill_web.countries import COUNTRIES, code_of
from taxfill_web.library import goals
from taxfill_web.packets import Made, State
from taxfill_web.personal import inputs


def _about(params: Mapping[str, Any]) -> dict[str, Any]:
    """The parameters of the paper's own codes: amounts as strings, countries as codes, which the page has names for."""
    out = _params(params)
    return {**out, **{name: code_of(out[name]) or out[name] for name in ("country", "treaty", "residence") if out.get(name)}}


# ── the forms ────────────────────────────────────────────────────────────────
def _value(kind: str, value: Any) -> Any:
    return money(value) if kind == "amount" and type(value) is int else value


def _source(source: CellSource) -> dict[str, Any]:
    out = {"kind": source.kind, "op": source.op, "inputs": _refs(source.inputs), "citations": _cited(source.citations)}
    return out if source.code is None else {**out, "code": source.code}


def _place(sheet: FilledSheet, line: str) -> dict[str, Any]:
    box = sheet.boxes.get(line)
    return {"page": None if box is None else box.page, "rects": [] if box is None else [
        {name: round(getattr(rect, name), 5) for name in ("left", "top", "width", "height")} for rect in box.rects]}


def _change(change: Change, packet: Packet) -> dict[str, Any]:
    """``before`` and ``now`` of a line are amounts; those of a box or an answer are as they were typed."""
    ref = change.ref
    sheet = packet.sheet(ref.form) if ref.form else None
    counted = ref.line in count_lines(packet.year).get(sheet.pack if sheet else ref.form or "", ())
    kind = "amount" if ref.form and not ref.filed and not counted else "text"
    return {"ref": {**ref.model_dump(exclude_none=True, exclude={"filed"}), **({"filed": True} if ref.filed else {})},
            "how": change.how, "before": _value(kind, change.before), "now": _value(kind, change.now)}


def _state(state: CellState, kind: str, packet: Packet) -> dict[str, Any]:
    if state.state != "changed":
        return {"state": state.state}
    return {"state": "changed", "before": _value(kind, state.before), "changes": [_change(c, packet) for c in state.changes]}


def _as_filed(made: Made) -> dict[tuple[str, str], dict[str, Any]]:
    """What the filed return has on the same line, and by how much the new figure is more. No difference is given where
    core compared nothing."""
    if made.checked is None or made.filed is None:
        return {}
    out = {(form, line): {"as_filed": money(found.amount), "difference": None}
           for form, filed in made.filed.forms.items() for line, found in filed.lines.items() if found.amount is not None}
    now = made.computed.forms if made.computed is not None else {}
    for (form, line), said in out.items():
        found = now.get(form, {}).get(line)
        if found is not None and money(found.amount) == said["as_filed"]:
            said["difference"] = money(0)
    return out | {(d.form, d.line): {"as_filed": money(d.as_filed), "difference": money(d.difference)}
                  for d in made.checked.line_diffs}


def asked(entry: ByHand) -> dict[str, Any]:
    """An entry as the page has it, which sends it back when the person says that they will do it."""
    return {"code": entry.code, "params": _about(entry.params)}


def by_hand(entry: ByHand, stored: Review, made: Made) -> dict[str, Any]:
    said = [e.model_dump(mode="json") for e in stored.by_hand]
    return {**asked(entry), "needed": entry.needed,
            **_places(entry.at, made), "acknowledged": entry.model_dump(mode="json") in said}


def _places(places: list[CellAt], made: Made) -> dict[str, Any]:
    """``people`` only where these sheets are each about one person: the Forms 8843 of a couple with a joint return by choice."""
    whose = {at.sheet: found.people.get("") for at in places if (found := made.packet.sheet(at.sheet)) is not None}
    people = list(dict.fromkeys(person for person in whose.values() if person))
    return {"at": [_at(at, made) for at in places], **({"people": people} if people else {})}


def _at(at: CellAt, made: Made) -> dict[str, Any]:
    """``page``: the one printed on the paper, None for a page of our own and for a line that no form has."""
    sheet = made.typeset.sheets.get(at.sheet) if made.typeset is not None else None
    box = sheet.boxes.get(at.line) if sheet is not None else None
    return {"sheet": at.sheet, "line": at.line, "page": None if box is None else sheet.on_paper[box.page - 1]}


def _answers(made: Made) -> dict[str, Any]:
    """What was answered to each question that something on the paper rests on, by its key. A key that has no answer has no
    entry. Countries as codes, amounts as strings."""
    packet, facts = made.packet, made.packet.facts
    people = {} if facts is None else {f"dependent_{n}": person for n, person in enumerate(facts.dependents, 1)}
    none = {note.params["person"] for note in packet.computed.notes if note.code == "not_a_dependent"} if packet.computed else ()
    told = {} if facts is None else {
        **known_besides(facts), **facts.answers, "taxpayer.dependents": len(facts.dependents) - len(none)}
    told |= {q.key: _said_in_codes(q, q.value) for q in packet.questions if q.value is not None}
    sources = [*(cell.source.inputs for sheet in packet.sheets for cell in sheet.cells.values()), *(s.inputs for s in packet.statements)]
    out = {}
    for key in dict.fromkeys(ref.question for read in sources for ref in read if ref.question):
        person, _, name = key.partition(".")
        value = told.get(key)
        if value is None and person in people:
            value = getattr(people[person], {"birth_date": "born", "relation": "relationship"}.get(name, name), None)
        if name == "citizenship" and value:
            value = code_of(value) or value
        if value is not None:
            out[key] = _json(value)
    return out


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return money(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(name): _json(each) for name, each in value.items()}
    return [_json(each) for each in value] if isinstance(value, (list, tuple, set, frozenset)) else value


def _check(check: PaperCheck) -> dict[str, Any]:
    return check.model_dump(mode="json", exclude_none=True)


def documents(found: list[FactDocument]) -> list[dict[str, Any]]:
    return [document_name(d) for d in found]


def details(packet: Packet) -> list[str]:
    """What the person types for these pages, in the order of the paper: 'taxpayer.first', 'address.zip'."""
    fields = [blank.field for sheet in packet.sheets for blank in sheet.blanks.values() if blank.field]
    fields += [name for sheet in packet.sheets for name in re.findall(r"\{(.+?)\}", sheet.top)]
    fields += [name for page in packet.statements for name in page.details.values()]
    return list(dict.fromkeys(name for field in fields for name in inputs(field)))


def questions_open(packet: Packet) -> int:
    return sum(q.state == "open" and not q.optional for q in packet.questions)


def _paper(made: Made, stored: Review, done: Reviewed) -> dict[str, Any]:
    packet, printed, filed = made.typeset.packet, made.typeset, _as_filed(made)
    pages = {code: lines[PAGE_TEXT] for code, lines in done.states.items() if packet.sheet(code) is None}

    def cell(key: str, line: str, found: Cell) -> dict[str, Any]:
        said = filed.get((key, line)) if found.kind in ("amount", "count") else None
        return {"line": line, "kind": found.kind, "value": _value(found.kind, found.value), **_place(printed.sheets[key], line),
                **_state(done.states[key][line], found.kind, packet), "source": _source(found.source),
                **({"statement": found.statement} if found.statement else {}),
                **({"filed": said} if said else {})}

    return {
        "sheets": [{"key": s.key, "form": s.pack, "copy": s.copy_no, "role": s.role, "sequence": s.sequence,
                    "pages": printed.sheets[s.key].pages, "numbers": printed.sheets[s.key].on_paper, "people": s.people,
                    "top": {"text": re.sub(r"\{.*?\}", "_____", s.top), **_place(printed.sheets[s.key], "top")} if s.top else None}
                   for s in packet.sheets],
        "cells": {s.key: [cell(s.key, line, found) for line, found in s.cells.items()] for s in packet.sheets},
        "blanks": {s.key: [{"line": line, **_place(printed.sheets[s.key], line), "why": blank.why,
                            "what": blank.field or blank.question or blank.by_hand} for line, blank in s.blanks.items()]
                   for s in packet.sheets},
        "personal": details(packet),
        "questions_open": questions_open(packet),
        "by_hand": [by_hand(entry, stored, made) for entry in packet.by_hand],
        "answers": _answers(made),
        "statements": [{"code": page.code, "params": _about(page.params), "title": page.title, "text": page.text,
                        "signed": page.signed, "people": page.people or packet.signers, "citations": _cited(page.citations), "inputs": _refs(page.inputs),
                        **_state(pages[page.code], "text", packet)}
                       for page in packet.statements],
        "checks": [_check(c) for c in printed.checks],
        "not_checked": [_check(c) for c in printed.not_checked],
        "progress": done.progress.model_dump(),
        "stamp": done.stamp,
        "explanation": None if packet.explanation is None else {
            "text": packet.explanation, "own": stored.explanation is not None},
        "notes": [{"code": n.code, "params": _about(n.params)} for n in packet.notes],
    }


_NOTHING: Mapping[str, Any] = {
    "sheets": [], "cells": {}, "blanks": {}, "personal": [], "questions_open": 0, "by_hand": [],
    "answers": {}, "statements": [], "checks": [],
    "not_checked": [], "progress": {"items": 0, "checked": 0, "changed": 0, "failed": 0}, "stamp": [], "explanation": None,
    "notes": []}


def reviewed(made: Made, stored: Review) -> Reviewed:
    return review(made.typeset.packet, made.typeset.checks, stored)


def outcome(made: Made) -> Outcome | None:
    """What this packet brings or costs: for an amended return beside the refund or the payment that there was already."""
    if made.draft is None or made.draft.result is None:
        return made.computed.outcome if made.computed is not None else None
    line = made.draft.result.bottom_line
    return Outcome(kind="refund" if line > 0 else "owed" if line < 0 else "even", amount=abs(line))


def _outcome(made: Made) -> dict[str, Any] | None:
    found = outcome(made)
    return None if found is None else {"kind": found.kind, "amount": money(found.amount)}


def forms(found: State, made: Made, today: date) -> dict[str, Any]:
    """``FormsView``. Without figures there is no sheet, and ``problems`` and ``elsewhere`` say why."""
    paper = _NOTHING if made.typeset is None else _paper(made, found.stored, reviewed(made, found.stored))
    late = None if made.packet is None else choice_too_late(made.packet, today)
    if late is not None:
        paper = {**paper, "notes": [{"code": late.code, "params": late.params}, *paper["notes"]]}
    return {"revision": found.revision, "figures": found.figures, "year": made.year, "goal": made.goal,
            "goals": list(goals(made.kind, made.year)), "outcome": _outcome(made), **paper,
            "documents": documents(made.documents), "names": made.names,
            "exported": found.exported,
            "problems": made.problems, "elsewhere": made.elsewhere, "form_8843": made.form_8843}


# ── the figures ──────────────────────────────────────────────────────────────
def calculation(found: State, made: Made, today: date) -> dict[str, Any]:
    """``CalculationView``."""
    due, ahead, wait, computed = None, None, None, _computed(made.computed)
    if made.packet is not None:
        choice = made.packet.facts.by_choice if made.packet.facts is not None else None
        if choice is not None and not choice.met:
            wait = {"day": choice.day and choice.day.isoformat()}
        due = return_due(made.packet, today)
        if made.goal == "estimate":
            ahead = pay_ahead_by(made.packet, made.computed.outcome, today)
    deadlines = law(made.year).deadlines  # "June 15", without wages subject to withholding: IRC 6072(c)
    usual = date.fromisoformat((made.no_wages and getattr(deadlines, "nonwage_1040nr_due_date", None)) or deadlines.filing_due_date)
    return {"revision": found.revision, "year": made.year, "goal": made.goal, "computed": computed,
            # Without figures nobody knows more than the usual day.
            "due": {"date": usual.isoformat(), "passed": today > usual} if due is None else {"date": due.date.isoformat(), "passed": due.passed or due.unsure},
            "pay_ahead": None if ahead is None else ahead.isoformat(), "wait": wait,
            "questions_open": questions_open(made.packet) if made.packet is not None else 0,
            "documents": documents(made.documents), "count_lines": count_lines(made.year),
            "problems": made.problems, "elsewhere": made.elsewhere, "form_8843": made.form_8843}


# ── the paper's own questions ────────────────────────────────────────────────
def _said_in_codes(question: PaperQuestion, value: Any) -> Any:
    """An answer with every country as its code. One that this app does not know, from another program, stays a name."""
    if value is None:
        return None
    if question.control == "country":
        return code_of(value) or value
    if question.control == "rows":
        columns = {column.id: column for column in question.columns}
        return [{name: _said_in_codes(columns[name], said) for name, said in row.items()} for row in value]
    return value


def from_codes(question: PaperQuestion, value: Any) -> Any:
    """The way back, for core. What has another shape goes through as it is, and core refuses it."""
    if question.control == "country":
        return COUNTRIES.get(value, "") if isinstance(value, str) else value
    if question.control == "rows" and isinstance(value, list):
        columns = {column.id: column for column in question.columns}
        return [{name: from_codes(columns[name], said) if name in columns else said for name, said in row.items()}
                if isinstance(row, dict) else row for row in value]
    return value


def _question(question: PaperQuestion) -> dict[str, Any]:
    out = question.model_dump(mode="json", include={"id", "person", "control", "options", "most", "optional", "state", "params"})
    return {**out, "params": _about(question.params), "value": _said_in_codes(question, question.value), "at": [at.model_dump() for at in question.at],
            "columns": [c.model_dump(mode="json", include={"id", "control", "options", "most", "optional"}) for c in question.columns],
            "citations": _cited(question.citations)}


def paper_questions(found: State, made: Made) -> dict[str, Any]:
    return {"revision": found.revision, "year": made.year, "goal": made.goal,
            "questions": [] if made.packet is None else [_question(q) for q in made.packet.questions],
            "documents": documents(made.documents), "problems": made.problems, "elsewhere": made.elsewhere, "form_8843": made.form_8843}


# ── what to do with the paper ────────────────────────────────────────────────
_DOLLARS = ("amount", "minimum", "high_income", "tax", "paid", "to_pay", "highest", "year_end")
PARTS = ("sign", "assemble", "pay", "mail", "beside", "keep", "dates")


def steps(found: FilingSteps, stamp: list[str], made: Made, exported: dict[str, Any] | None) -> dict[str, Any]:
    def param(name: str, value: Any) -> Any:
        if name == "places":
            return [{**place, "params": _about(place["params"]), **_places([CellAt(**at) for at in place["at"]], made)} for place in value]
        if name == "accounts":
            return [{**whose, "total": money(whose["total"]), "accounts": [
                {**_about(held), "amount": money(held["amount"])} for held in whose["accounts"]]} for whose in value]
        return money(value) if name in _DOLLARS and value is not None else value

    return {"year": made.year, "goal": made.goal, "stamp": stamp, "exported": exported, "names": made.names, "outcome": _outcome(made),
            "form_8843": made.form_8843, **{part: [
        {"code": s.code, "params": {name: param(name, value) for name, value in s.params.items()},
         "needed": s.needed, "citations": _cited(s.citations)}
        for s in getattr(found, part)] for part in PARTS}}
