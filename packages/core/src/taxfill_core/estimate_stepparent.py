"""A stepchild whom one parent released to the other by Form 8332, on the return of the stepparent alone: what the refund estimate
says while nobody recorded who comes first for the rest.

The form gives the other parent the child tax credit alone. "The custodial parent or another taxpayer, if eligible, can claim the
child for the earned income credit and these other benefits" (Instructions for Form 1040 (2025), p. 21; IRC 152(e) and 32(c)(3)(A),
2(b)(1)(A)(i)). A stepparent is no parent there, so any parent who claims the child comes first, then whoever has a higher AGI:
IRC 152(c)(4)(A) and (C). The estimate counts nothing for the child until that is recorded, and its range holds the other case."""
from __future__ import annotations

from taxfill_core.estimate_family import family
from taxfill_core.schemas.profile import Profile

__all__ = ["as_nobody_first", "note", "open_places", "without_the_status"]


def open_places(profile: Profile, year: int) -> list[int]:
    """The places in the list of the stepchildren of whom it is not recorded."""
    return [i for i, m in enumerate(family(profile, year)) if m.stepparent_open]


def as_nobody_first(profile: Profile, places: list[int]) -> Profile:
    """The profile with the answer that nobody comes before the stepparent."""
    household = profile.household
    assert household is not None
    listed = [d.model_copy(update={"who_comes_first": "neither"}) if i in places else d for i, d in enumerate(household.dependents)]
    return profile.model_copy(update={"household": household.model_copy(update={"dependents": listed})})


def without_the_status(profile: Profile, *, separate: bool) -> list[Profile]:
    """The profile without a confirmed head of household, which only such a child may open. ``separate``: and once more with the
    separate return of a married person, because without a status the estimate takes the joint one."""
    household = profile.household
    if household is None or household.filing_status is None or household.filing_status.value != "head_of_household":
        return []
    statuses = [None] + [household.filing_status.model_copy(update={"value": "married_filing_separately"})] * separate
    return [profile.model_copy(update={"household": household.model_copy(update={"filing_status": s})}) for s in statuses]


def note(count: int, year: int, result: str) -> str:
    """``result``: the estimate if nobody comes first, in words."""
    who = "your stepchild" if count == 1 else f"{count} of your stepchildren"
    return (f"A parent let the other parent claim {who} by Form 8332 (released_to_other_parent). The child tax credit is then the other "
            "parent's. Head of household and the earned income credit can still be yours, but a parent comes before a stepparent (IRC "
            f"152(c)(4)): one who lived with the child for more than half of {year} and uses the child for one of them or the credit for "
            "care, or does not but has the same AGI as you or a higher one. Whether that parent would get any of these does not matter (Pub. "
            "596, Example 7). So does anybody else who lived with the child that long and has a higher AGI. Whether there "
            "is such a person is not recorded (household.dependents, who_comes_first), so this estimate counts nothing for the child. If "
            f"there is none ('neither'), it comes to {result}. The range holds that figure.")
