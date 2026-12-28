"""A stepchild on the return of the stepparent alone, or a foster child, who lived elsewhere: what the refund estimate says about them.

A qualifying child has "the same principal place of abode as the taxpayer for more than one-half of such taxable year" (IRC
152(c)(1)(B)). Only the "noncustodial parent" is excused, with Form 8332 (152(e)(1) and (2)), and "parent" does not "include a stepparent
or foster parent unless that person has adopted the individual" (Instructions for Form 1040 (2025), p. 21). What is left is the qualifying
relative of 152(d): nobody's qualifying child, a gross income under the limit, and more than half of the support. That brings the credit
for other dependents. The estimate counts it once all three are recorded; until then the range holds it."""
from __future__ import annotations

from taxfill_core.compute.people import income_limit
from taxfill_core.compute.years import ESTIMATE_YEARS, RETURN_YEARS
from taxfill_core.estimate_family import Member, family, is_foster_child
from taxfill_core.schemas.profile import Profile

__all__ = ["as_nobody", "as_relatives", "open_children", "open_note", "settled_note"]


def open_children(profile: Profile, year: int) -> dict[int, Member]:
    """Those of whom something is not recorded, by their places in the list."""
    return {i: m for i, m in enumerate(family(profile, year)) if m.relative_open}


def as_relatives(profile: Profile, children: dict[int, Member]) -> Profile:
    """The profile with every test met that nobody recorded."""
    return _with(profile, {i: dict.fromkeys(m.relative_unsaid, True) for i, m in children.items()})


def as_nobody(profile: Profile, children: dict[int, Member]) -> Profile:
    """The profile with them as no dependents, for a figure that shows another open fact alone."""
    return _with(profile, {i: {"can_be_claimed": False} for i in children})


def _with(profile: Profile, facts: dict[int, dict[str, bool]]) -> Profile:
    household = profile.household
    assert household is not None
    listed = [d.model_copy(update=facts.get(i, {})) for i, d in enumerate(household.dependents)]
    return profile.model_copy(update={"household": household.model_copy(update={"dependents": listed})})


def _why(members: list[Member], year: int) -> str:
    """Why there is no child tax credit."""
    foster = [is_foster_child(m.row) for m in members]
    if len(members) == 1:
        who, them = f"Your {'foster child' if foster[0] else 'stepchild'}", "the child"
    else:
        who, them = f"{len(members)} of your {'stepchildren' * (False in foster)}{' and ' * (len(set(foster)) > 1)}{'foster children' * any(foster)}", "them"
    return (f"{who} did not live with you for more than half of {year} (lived_with_you), so there is no child tax credit and no "
            f"earned income credit for {them} (IRC 152(c)(1)(B)). Form 8332 does not change that: it counts only for a parent, and a "
            "stepparent or foster parent is none (IRC 152(e)).")


def settled_note(members: list[Member], year: int) -> str:
    return f"{_why(members, year)} This estimate counts the $500 credit for other dependents, by what you recorded (IRC 152(d))."


def open_note(members: list[Member], year: int, result: str) -> str:
    """``result``: the estimate with the credit, in words."""
    limit = f"${income_limit(year):,}" if year in RETURN_YEARS + ESTIMATE_YEARS else "the limit of the year"
    missing = [name for name in ("can_be_claimed", "income_under_limit", "paid_most_support")
               if any(name in m.relative_unsaid for m in members)]
    names = " and ".join([", ".join(missing[:-1]), missing[-1]] if len(missing) > 1 else missing)
    one = len(members) == 1
    return (f"{_why(members, year)} The $500 credit for other dependents is possible if {'the child is' if one else 'each of them is'} "
            f"nobody's qualifying child, had a taxable income of their own under {limit}, "
            "and you paid for more than half of the support (IRC 152(d)(1)). A child who lives with a parent or another close relative "
            f"is as a rule that person's qualifying child. Not all of this is recorded (household.dependents, {names}), so this "
            f"estimate counts nothing for {'the child' if one else 'them'}. If all of it is so, it comes to {result}. The range holds "
            "that figure.")
