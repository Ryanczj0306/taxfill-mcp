"""The people on the list, each held against the whole test: whose dependent somebody is, and whom a household is kept up for.

One look at a person asks only what the answers so far leave open, so a young child who lives with the filer brings no more
than two questions. The filing status and the credits both read the same look (facts.py, household.py).

Read 2026-12-25: Instructions for Form 1040 (2025), Head of household and Qualifying surviving spouse, pp. 14-15, and Who
Qualifies as Your Dependent, Steps 1 to 4, pp. 17-21; Pub. 501 (2025), Table 4, p. 10, and Tiebreaker rules, pp. 15-18.
For a child who is no dependent: IRC 32(c)(3), 2(b)(1)(A)(i) and 152(c)(4); Instructions for Form 1040 (2025), Line 27a, Step 3,
p. 41, and Married child and Qualifying child of more than one person, p. 44."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from taxfill_core.compute.models import Dependent

__all__ = ["CLAIMS", "FIRST", "OWN_CHILD", "UNLISTED", "Ask", "Person", "income_limit", "keeps_home_for", "look", "may_be_child",
           "own_child_at_home", "surviving_child"]

Ask = Callable[[str, str], Any]  # (question, person): the answer, or None while it is open

# Whose dependent somebody is where more than one person could say so (pp. 19-21): an own child at home, another child at home,
# an own child who lived elsewhere, a stepchild or a foster child who did, a qualifying relative.
CLAIMS = ("own_child", "other_child", "elsewhere", "no_parent_elsewhere", "relative")
# The first two of a child who is nobody's dependent and still counts for one person alone: IRC 152(c)(4).
UNLISTED = {"own_child": "own_child_unlisted", "other_child": "other_child_unlisted"}
# After a no about an own child at home: "Children of divorced or separated parents" and "Qualifying child of more than one
# person", pp. 20-21. Only these two give the child to somebody else without Form 8332.
FIRST = ("other_parent_first", "relative_first", "neither")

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
    released: bool = False  # the other parent claims this child, by Form 8332, and the rest stays with the filer
    of_a_parent: bool = False  # the filer, or one of the couple, is a parent of this child
    taken: bool = False  # somebody else claims this person, and by right
    shared: bool = False  # supported by several, none above half, who agreed in writing: a dependent, and no home for the status
    kept: bool = False  # somebody else listed this child, and not by right: it stays the filer's
    claim: str = ""  # which rule decides who can claim: CLAIMS. The words of "can_be_claimed" follow it
    why: str = ""  # the question whose answer keeps the person from being a dependent
    elsewhere: bool = False  # an own child of the age who lived with somebody else
    with_others: bool = False  # the same of a child of whom nobody on the return is a parent: a qualifying relative at most
    unlisted: bool = False  # no dependent, and a child of the filer all the same: for the home, or for the credit looked at
    open: bool = False  # a question about them is still open
    last: str = ""  # the last question that was answered


def look(year: int, key: str, row: Dependent, filers: Sequence[date], ask: Ask, *, for_home: bool = False,
         joint: bool = False, separate: bool = False, married: bool = False, for_credit: bool = False) -> Person:
    """``filers``: the birth dates of those whose return it is. ``for_home``: also what only a filing status hangs on, the
    tests of a child who is no citizen or resident. ``joint``: the return of a couple, on which a stepchild is the child of
    one of the two. ``separate``: the return of a married person without the spouse. ``married``: ask of a child who cannot
    be a dependent whether they are married. ``for_credit``: the tests of the earned income credit, for which a child need
    not be a dependent, and which has no support test ("determined without regard to paragraph (1)(D)", IRC 32(c)(3)(A)). A
    birth date that is missing is asked by the caller."""
    p = Person(key, row)

    def say(question: str, person: str) -> Any:
        said = ask(question, person)
        if said is None:
            p.open = True
        else:
            p.last = f"{person}.{question}"
        return said

    if row.born is None or row.us_status is None:
        p.open = True
    return _look(p, year, filers, say, for_home or for_credit, joint, separate, married or for_credit, for_credit)


def _look(p: Person, year: int, filers: Sequence[date], ask: Ask, unlisted: bool, joint: bool, separate: bool,
          married: bool, for_credit: bool) -> Person:
    key, row = p.key, p.row

    def no(question: str) -> Person:
        p.dependent, p.why = False, p.why or f"{key}.{question}"
        return p

    if row.us_status is False:  # Step 2, question 1. Table 4: a child still counts for the household
        no("us_status")
        if not unlisted:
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
    if p.dependent is False and not p.lived:  # nothing else can make them count
        p.qualifying = False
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
            if age >= 16:  # neither test has an age (IRC 152(c)(1)(D) and (E)); nobody is asked about a younger child
                if not (for_credit and p.dependent is False):
                    said = ask("supports_self", key)
                    if said is None:
                        return p
                    if said:
                        no("supports_self")
                        if not for_credit:
                            p.qualifying = False
                            return p
                # "An individual who is married as of the close of the taxpayer's taxable year" counts only as a dependent:
                # IRC 32(c)(3)(B), and 2(b)(1)(A)(i) for the home ("Your unmarried qualifying child who isn't your dependent":
                # Instructions for Form 1040 (2025), p. 14). It settles the joint return as well.
                question = "married_at_year_end" if married and p.dependent is False else "joint_return"
                said = ask(question, key)
                if said is None:
                    return p
                if said:
                    p.qualifying = False
                    return no(question)
            p.qualifying = True
        elif of_age and (relation == "child" or joint and relation == "stepchild"):  # parents who live apart have own rules (p. 20)
            p.qualifying, p.elsewhere, p.claim = False, True, "elsewhere"
            if p.dependent is None and (said := ask("can_be_claimed", key)) is not None:
                p.dependent, p.taken = bool(said), not said
                p.why = "" if said else f"{key}.can_be_claimed"
            return p
        elif of_age and relation in OWN_CHILD:
            # Form 8332 makes a child who lived elsewhere "the qualifying child or qualifying relative of the noncustodial parent"
            # alone (IRC 152(e)(1)), and a stepparent or a foster parent is no parent (p. 21). Without a home in common only Step 4
            # is left. Its last test, "who wasn't a qualifying child of any taxpayer", comes first: with a parent at home it ends it.
            p.with_others, p.claim = True, "no_parent_elsewhere"
            said = separate and relation == "stepchild" or ask("can_be_claimed", key)
            if said is None:
                return p
            if not said:
                p.qualifying, p.taken = False, True
                return no("can_be_claimed")
    if not p.qualifying:
        p.qualifying = False
        if p.dependent is False:  # no citizen or resident: only a child helps the filing status
            return p
        if separate and relation == "stepchild":
            # "In the case of the remarriage of a parent, support of a child received from the parent's spouse shall be treated as
            # received from the parent" (IRC 152(d)(5)(A)(ii); Pub. 501 (2025), Remarried parent). So nothing the filer paid counts
            # as theirs, and nobody has to be asked. That the spouse is the child's parent is taken from the word "stepchild".
            return no("relation")
        for question, wanted in (  # Step 4, p. 19
                *((() if relation in _RELATED else (("lived_all_year", True),)) if p.lived else ()),
                ("income_under_limit", True), ("paid_most_support", True),
                *((("joint_return", False),) if relation in _CHILD_LINE and age >= 16 else ())):
            said = ask(question, key)
            if said is None:
                return p
            if question == "paid_most_support" and not said:  # "Multiple support agreements", p. 21; Form 2120
                said = agreed = ask("multiple_support", key)
                if agreed is None:
                    return p
                p.shared = bool(agreed)
            if said is not wanted:
                return no(question)
        if relation not in _RELATED and not p.lived:
            return no("lived_with_you")
    # "The term 'parent' means a biological or adoptive parent": a stepparent alone comes after the child's own (p. 21).
    own = p.of_a_parent = relation == "child" or joint and relation == "stepchild"
    p.claim = p.claim if p.with_others else "relative" if not p.qualifying else "own_child" if own else "other_child"
    if p.dependent is False:  # nobody can list this child, so no Form 8332 matters. Who comes first does: IRC 152(c)(4)
        p.claim = UNLISTED[p.claim]
        said = ask("can_be_claimed", key)
        if said is False and own:
            said = p.kept = ask("who_comes_first", key) == "neither"
        p.unlisted, p.taken = bool(said) and not p.open, said is False and not p.open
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
        if released and not own:
            # Form 8332 gives the other parent the credits of a dependent alone. "The custodial parent or another taxpayer, if
            # eligible, can claim the child for the earned income credit and these other benefits" (p. 21), and between the two
            # a parent comes first, and without a parent's claim the higher AGI: IRC 152(c)(4), which only 152(e) sets aside.
            first = ask("who_comes_first", key)
            if first is None:
                return p
            released = first == "neither"
        p.released = p.unlisted = bool(released)
        if own and not released:
            first = ask("who_comes_first", key)
            if first is None:
                return p
            if first == "neither":  # whoever listed the child: without the form the claim stays with this parent
                p.dependent, p.kept = True, True
                return p
    p.taken = not p.released
    return no("can_be_claimed")


def may_be_child(relationship: str | None) -> bool:
    """Whether these words, which another program may have chosen, can mean "a child or stepchild (not a foster child)": Pub. 501
    (2025), Qualifying Surviving Spouse, p. 11. IRC 2(a)(1)(B)(i) says "a son, stepson, daughter, or stepdaughter", without the
    foster child of 152(f)(1)."""
    words = (relationship or "").strip().casefold().replace(" ", "_")
    return words in ("child", "stepchild") or words not in _LINES and "foster" not in words and "grand" not in words


def own_child_at_home(people: Iterable[Person]) -> bool | None:
    """Whether a child of the filer at home can make them unmarried after six months apart: "a child (within the meaning of
    section 152(f)(1)) with respect to whom such individual is entitled to a deduction ... under section 151 (or would be so
    entitled but for section 152(e))", IRC 7703(b)(1). That is any dependent child, stepchild or foster child, a grown one
    and one supported by several too, and a child the other parent claims by Form 8332. "You can claim this child as your
    dependent": Instructions for Form 1040 (2025), p. 15."""
    open_ = False
    for p in people:
        if p.lived and p.relation in OWN_CHILD and (p.dependent or p.released):
            return True
        open_ = open_ or p.dependent is None and p.lived is not False and (p.relation is None or p.relation in OWN_CHILD)
    return None if open_ else False


def keeps_home_for(people: Sequence[Person], ask: Ask, *, own_child: bool = False) -> bool | None:
    """Whether the household is kept up for one of them: Head of household, Test 1 or 2 (p. 14). ``own_child``: a married
    person who lived apart needs a child of their own at home, and more than half of the cost, to count as unmarried (p. 15)."""
    if own_child:
        unmarried = own_child_at_home(people) and ask("paid_home_cost", "taxpayer")
        if not unmarried:
            return unmarried
    open_ = False
    at_home, parents = False, []
    for p in people:
        if p.shared:
            continue  # "any person you claimed as a dependent under a multiple support agreement": p. 14, Tests 1 and 2
        if p.relation is None:
            open_ = open_ or p.row.born is None or p.dependent is None or p.qualifying is None
            continue
        if p.qualifying and p.lived and (p.dependent or p.unlisted):
            at_home = True
        elif p.dependent and p.relation in _RELATED and p.lived:
            at_home = True
        elif p.dependent and p.relation in _PARENTS:
            parents.append(p)
        elif p.dependent is None or p.row.us_status is False and p.open:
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
