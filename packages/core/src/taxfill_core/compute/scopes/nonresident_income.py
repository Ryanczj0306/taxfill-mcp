"""``nonresident_income``: a nonresident with dividends, interest, royalties or sales, with or without wages. Schedule NEC,
beside everything ``nonresident_wages`` does.

The rules and their sources are in :mod:`taxfill_core.compute.nonresident`, with why a 1099 given to a nonresident belongs
on Schedule NEC."""
from __future__ import annotations

from taxfill_core.compute import nonresident
from taxfill_core.compute.engine import Scope
from taxfill_core.compute.models import Problem, ReturnFacts

__all__ = ["SCOPE"]


def _matches(facts: ReturnFacts) -> list[Problem]:
    out = nonresident.is_nonresident_return(facts)
    if not nonresident.has_investments(facts):
        out.append(Problem(code="no_investment_income", kind="out_of_scope"))
    return out


SCOPE = Scope(
    id="nonresident_income", order=31, matches=_matches,
    check=lambda c: nonresident.check(c, investments=True),
    compute=lambda facts: nonresident.compute(facts, SCOPE.id),
    documents=nonresident.INCOME_DOCUMENTS, answers=nonresident.ANSWERS, questions=nonresident.QUESTIONS,
)
