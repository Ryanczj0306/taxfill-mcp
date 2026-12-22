"""``nonresident_wages``: Form 1040-NR for a nonresident all year, single or married filing separately, whose income is
wages on Forms W-2, with the part a treaty exempts (Form 1042-S or inside the W-2).

The rules and their sources are in :mod:`taxfill_core.compute.nonresident`."""
from __future__ import annotations

from taxfill_core.compute import nonresident
from taxfill_core.compute.engine import Scope
from taxfill_core.compute.models import Problem, ReturnFacts

__all__ = ["SCOPE"]


def _matches(facts: ReturnFacts) -> list[Problem]:
    out = nonresident.is_nonresident_return(facts)
    if nonresident.has_investments(facts):  # nonresident_income
        out.append(Problem(code="investment_income_not_covered", kind="out_of_scope"))
    return out


SCOPE = Scope(
    id="nonresident_wages", order=30, matches=_matches,
    check=lambda c: nonresident.check(c, investments=False),
    compute=lambda facts: nonresident.compute(facts, SCOPE.id),
    documents=nonresident.WAGE_DOCUMENTS, answers=nonresident.ANSWERS, questions=nonresident.QUESTIONS,
)
