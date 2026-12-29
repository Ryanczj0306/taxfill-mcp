"""``StatesView``: the returns of the states, for the page. Codes and figures, no sentences."""
from __future__ import annotations

from datetime import date
from typing import Any

from taxfill_core.compute.states import ComputedState, StateReturn, StateReturns
from taxfill_core.entered_documents import EnteredDocumentError, list_documents
from taxfill_core.workspace import Workspace
from taxfill_web.checkup_view import _source, money

__all__ = ["states"]

_DUE = {2025: "2026-04-15"}  # Form 540 booklet p. 3, and the instructions for Form IT-201, line 80


def _computed(done: ComputedState) -> dict[str, Any]:
    return {
        "outcome": {"kind": done.outcome.kind, "amount": money(done.outcome.amount)},
        "forms": {form: [{"line": name, "amount": money(line.amount), "source": _source(line.source)} for name, line in lines.items()]
                  for form, lines in done.forms.items()},
        "notes": [n.model_dump() for n in done.notes]}


def _result(found: StateReturn) -> dict[str, Any]:
    return {"form": found.form, "questions": [q.model_dump(mode="json") for q in found.questions],
            "problems": [{"code": p.code, "kind": p.kind, "params": {k: money(v) if k == "most" else v for k, v in p.params.items()}}
                         for p in found.problems],
            "computed": None if found.computed is None else _computed(found.computed)}


def states(ws: Workspace, found: StateReturns, today: date) -> dict[str, Any]:
    """The caller holds the lock."""
    try:
        documents = {d.id: {"kind": d.kind, "payer": d.payer} for d in list_documents(ws)}
    except EnteredDocumentError:
        documents = {}
    due = _DUE.get(found.year)
    return {"revision": ws.states_revision(), "year": found.year, "residence_known": found.residence_known,
            "due": due and {"date": due, "passed": today.isoformat() > due}, "documents": documents,
            "states": [{"state": e.state, "role": e.role, "must_file": e.must_file, "result": e.result and _result(e.result)}
                       for e in found.states]}
