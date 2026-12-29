"""Which states a person has a return in, and each one worked out as far as it is covered."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.compute.engine import compute_return
from taxfill_core.compute.facts import facts_from_workspace
from taxfill_core.compute.models import ComputedReturn, FactsResult, OutOfScope, Problem, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.states import ca, ny
from taxfill_core.compute.states.base import StateReturn
from taxfill_core.schemas.profile import Profile
from taxfill_core.statescope import state_scope
from taxfill_core.workspace import Workspace

__all__ = ["COVERED_STATES", "COVERED_YEARS", "QUESTIONS", "STATE_FORMS", "StateEntry", "StateReturns", "returns_from_workspace", "state_returns"]

_RETURNS: dict[str, Callable[[ReturnFacts, ComputedReturn, Mapping[str, Any]], StateReturn]] = {"CA": ca.return_of, "NY": ny.return_of}
STATE_FORMS = {"CA": (ca.F, ca.CA), "NY": (ny.F,)}  # the return itself first
QUESTIONS: dict[str, dict[str, Question]] = {"CA": {q.id: q for q in ca.QUESTIONS}, "NY": {q.id: q for q in ny.QUESTIONS}}
COVERED_STATES = tuple(_RETURNS)
COVERED_YEARS = (2025,)


class StateEntry(BaseModel):
    """One state the person lived or worked in. ``result`` is None for one without an income tax."""

    model_config = ConfigDict(extra="forbid")

    state: str
    role: str
    must_file: bool
    result: StateReturn | None = None


class StateReturns(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int
    residence_known: bool = Field(description="Both where the person lived and where they worked is answered.")
    states: list[StateEntry] = Field(default_factory=list)


def _problem(code: str, kind: str = "out_of_scope", **params: Any) -> Problem:
    return Problem(code=code, params=params, kind=kind)


def state_returns(profile: Profile, found: FactsResult, said: Mapping[str, Mapping[str, Any]], year: int) -> StateReturns:
    """``said``: the answers by state, as states.json has them."""
    lived = profile.state_footprint.get(year)
    if lived is None or not lived.is_complete():
        return StateReturns(year=year, residence_known=False)
    scope = state_scope(profile, year).states
    federal, stopped = None, False
    if found.facts is not None:
        try:
            federal = compute_return(found.facts)
        except OutOfScope:
            stopped = True
    out = []
    for filing in scope:
        entry = StateEntry(state=filing.state, role=filing.filing_role, must_file=filing.must_file and filing.income_tax)
        if entry.must_file:
            why = []
            if filing.state not in _RETURNS:
                why = [_problem("state_not_covered")]
            elif year not in COVERED_YEARS:
                why = [_problem("state_year_not_covered", year=year)]
            elif filing.filing_role != "resident":
                why = [_problem("state_part_of_year_not_covered", role=filing.filing_role)]
            elif others := [s.state for s in scope if s.state != filing.state and s.must_file and s.income_tax]:
                why = [_problem("state_two_states_not_covered", states=others)]
            elif federal is None:
                # What the federal return waits for, or why there is none, stands on its own pages.
                blocked = stopped or any(p.kind == "out_of_scope" for p in found.problems)
                why = [_problem("state_federal_not_covered") if blocked else _problem("state_federal_first", "missing")]
            entry.result = StateReturn(state=filing.state, form=STATE_FORMS.get(filing.state, ("",))[0], problems=why) if why else (
                _RETURNS[filing.state](found.facts, federal, said.get(filing.state) or {}))
        out.append(entry)
    return StateReturns(year=year, residence_known=True, states=out)


def returns_from_workspace(ws: Workspace, *, today: date | None = None) -> StateReturns:
    """The same, read from disk under the return's lock."""
    from taxfill_core.compute.states.answers import load_state_answers  # noqa: PLC0415  # it reads QUESTIONS from here

    with ws.locked():
        profile = Profile.model_validate(ws.load_profile() or {})
        return state_returns(profile, facts_from_workspace(ws, today=today), load_state_answers(ws), ws.year)
