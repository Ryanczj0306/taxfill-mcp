"""The people on the list, each held against the whole test: whose dependent somebody is, and whom a household is kept up for.

One look at a person asks only what the answers so far leave open, so a young child who lives with the filer brings no more
than two questions. The filing status and the credits both read the same look (facts.py, household.py).

Read 2026-12-25: Instructions for Form 1040 (2025), Head of household and Qualifying surviving spouse, pp. 14-15, and Who
Qualifies as Your Dependent, Steps 1 to 4, pp. 17-21; Pub. 501 (2025), Table 4, p. 10."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from taxfill_core.compute.models import Dependent

__all__ = ["OWN_CHILD", "Ask", "Person", "income_limit", "keeps_home_for", "look", "surviving_child"]

Ask = Callable[[str, str], Any]  # (question, person): the answer, or None while it is open

OWN_CHILD = frozenset({"child", "stepchild", "foster_child"})
# "Son, daughter, stepchild, foster child, brother, sister, stepbrother, stepsister, half brother, half sister, or a
# descendant of any of them (for example, your grandchild, niece, or nephew)": Step 1, p. 17.
_CHILD_LINE = OWN_CHILD | {"grandchild", "sibling", "niece_or_nephew"}
# With these the relatives of Step 4, p. 19, who need not live with the filer.
_RELATED = _CHILD_LINE | {"parent", "grandparent", "aunt_uncle_or_in_law"}
_LINES = _RELATED | {"distant_relative", "other"}
_PARENTS = frozenset({"parent"})  # "your father or mother": a grandparent has to live with the filer (Pub. 501 (2025), p. 9)
_YOUNGER = frozenset({"sibling", "niece_or_nephew"})  # the others are younger by nature, or the test says nothing more

# The income a qualifying relative has to stay under. 2025: Instructions for Form 1040 (2025), Step 4, p. 19, and Rev. Proc.
# 2024-40 sec. 2.24. 2026: Rev. Proc. 2025-32 sec. 4.23, which the year's knowledge also has (credits.qualifying_relative).
_INCOME_UNDER = {2025: 5200, 2026: 5300}


def income_limit(year: int) -> int:
    return _INCOME_UNDER[year]


@dataclass
class Person:
    """What the answers say of one person. None: a question is still open."""

    key: str
    row: Dependent
    relation: str | None = None
    lived: bool | None = None
    student: bool = False
    disabled: bool = False
    qualifying: bool | None = None  # Step 1's qualifying child, citizenship and other claimants aside
    dependent: bool | None = None
    released: bool = False  # the other parent claims this child, by Form 8332
    taken: bool = False  # somebody else claims this person, and by right
    why: str = ""  # the question whose answer keeps the person from being a dependent
    elsewhere: bool = False  # an own child of the age who lived with somebody else


def look(year: int, key: str, row: Dependent, filers: Sequence[date], ask: Ask, *, for_home: bool = False) -> Person:
    """``filers``: the birth dates of those whose return it is. ``for_home``: also what only a filing status hangs on, the
    tests of a child who is no citizen or resident. A birth date that is missing is asked by the caller."""
    p = Person(key, row)

    def no(question: str) -> Person:
        p.dependent, p.why = False, p.why or f"{key}.{question}"
        return p

    if row.us_status is False:  # Step 2, question 1. Table 4: a child still counts for the household
        no("us_status")
        if not for_home:
            return p
    if row.born is None or row.us_status is None:
        return p
    relation = (row.relationship or "").strip().casefold().replace(" ", "_")
    p.relation = relation = relation if relation in _LINES else ask("relation", key)
    if relation is None or p.dependent is False and relation not in _CHILD_LINE:
        return p
    p.lived = ask("lived_with_you", key)
    if p.lived is None:
        return p
    if relation == "foster_child":  # "placed with you by an authorized placement agency or by judgment, decree, or other order"
        placed = ask("placed_by_agency", key)
        if placed is None:
            return p
        if not placed:
            p.relation = relation = "other"
    age = year - row.born.year
    if relation in _CHILD_LINE:
        of_age = age < 19
        if 19 <= age < 24:
            student = ask("full_time_student", key)
            if student is None:
                return p
            p.student = of_age = bool(student)
        if of_age and relation in _YOUNGER and filers and row.born <= min(filers):
            of_age = False
        if not of_age and age >= 19:
            disabled = ask("permanently_disabled", key)
            if disabled is None:
                return p
            p.disabled = of_age = bool(disabled)
        if of_age and p.lived:
            if age >= 16:
                for question in ("supports_self", *(("joint_return",) if age >= 18 else ())):
                    said = ask(question, key)
                    if said is None:
                        return p
                    if said:
                        p.qualifying = False
                        return no(question)
            p.qualifying = True
        elif of_age and relation in OWN_CHILD:  # parents who live apart have rules of their own (p. 20)
            p.qualifying, p.elsewhere = False, True
            if p.dependent is None and (said := ask("can_be_claimed", key)) is not None:
                p.dependent, p.taken = bool(said), not said
                p.why = "" if said else f"{key}.can_be_claimed"
            return p
    if not p.qualifying:
        p.qualifying = False
        if p.dependent is False:  # no citizen or resident: only a child helps the filing status
            return p
        for question, wanted in (  # Step 4, p. 19
                *((() if relation in _RELATED else (("lived_all_year", True),)) if p.lived else ()),
                ("income_under_limit", True), ("paid_most_support", True),
                *((("joint_return", False),) if relation in _CHILD_LINE and age >= 18 else ())):
            said = ask(question, key)
            if said is None:
                return p
            if said is not wanted:
                return no(question)
        if relation not in _RELATED and not p.lived:
            return no("lived_with_you")
    if p.dependent is False:
        return p
    said = ask("can_be_claimed", key)
    if said is None:
        return p
    if said:
        p.dependent = True
        return p
    if p.qualifying and relation in OWN_CHILD - {"foster_child"}:
        released = ask("released_to_other_parent", key)
        if released is None:
            return p
        p.released = bool(released)
    p.taken = not p.released
    return no("can_be_claimed")


def keeps_home_for(people: Iterable[Person], ask: Ask, *, own_child: bool = False) -> bool | None:
    """Whether the household is kept up for one of them: Head of household, Test 1 or 2 (p. 14). ``own_child``: a married
    person who lived apart needs a child, stepchild or foster child who can be claimed or was released (p. 15)."""
    open_ = False
    at_home, parents = False, []
    for p in people:
        if own_child and p.relation is not None and p.relation not in OWN_CHILD:
            continue
        if p.relation is None:
            open_ = open_ or p.row.born is None or p.dependent is None or p.qualifying is None
            continue
        if p.qualifying and p.lived and (p.dependent or p.released or p.row.us_status is False and not own_child):
            at_home = True
        elif p.dependent and p.relation in _RELATED and p.lived and not own_child:
            at_home = True
        elif p.dependent and p.relation in _PARENTS and not own_child:
            parents.append(p)
        elif p.dependent is None:
            open_ = True
    if at_home:
        paid = ask("paid_home_cost", "taxpayer")
        if paid or paid is None:
            return paid
    for p in parents:
        paid = ask("paid_home_cost", p.key)
        if paid:
            return True
        open_ = open_ or paid is None
    return None if open_ else False


def surviving_child(people: Iterable[Person], ask: Ask) -> bool | None:
    """Qualifying surviving spouse (p. 15): a child or stepchild, no foster child, who can be claimed, or could be but for the
    income or a joint return; at home all year; more than half of the cost; and a joint return was open in the year of death."""
    open_ = False
    for p in people:
        if p.relation is None:
            open_ = True
        elif p.relation in ("child", "stepchild") and p.lived:
            if p.dependent is None:
                open_ = True
            elif p.dependent or p.why.endswith((".income_under_limit", ".joint_return")):
                said = [ask("lived_all_year", p.key)]
                if said[0]:
                    said += [ask("paid_home_cost", "taxpayer"), ask("joint_return_was_open", "taxpayer")]
                if all(said):
                    return True
                open_ = open_ or False not in said
    return None if open_ else False
