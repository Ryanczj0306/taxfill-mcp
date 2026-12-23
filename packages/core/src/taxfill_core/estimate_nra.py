"""What Form 1040-NR allows and taxes in its own way, read off the profile for the estimate.

* Dependents. "With respect to an individual (other than an individual who is a citizen or resident of the United States)
  ... only one exemption shall be allowed under section 151 unless the taxpayer is a resident of a contiguous country or is
  a national of the United States" (IRC 873(b)(3)), and the child tax credit needs that deduction (24(a)). Treaties add
  residents of South Korea and, by Article 21(2), students and business apprentices from India (Pub. 519 ch. 5, Residents
  of South Korea; Students and business apprentices from India). The Instructions for Form 1040-NR say so on lines 19 and
  28 of every year from 2019 to the draft for 2026: "No other persons filing Form 1040-NR can claim the child tax credit or
  the credit for other dependents." A dual-status year is not under this rule (Pub. 519 ch. 6, Tax Credits and Payments).

The profile records the country of citizenship. It stands here for the country of residence the law asks for, and the
sentences say so.
"""

from __future__ import annotations

from typing import Literal, NamedTuple

from taxfill_core import residency
from taxfill_core.knowledge import normalize_treaty_country
from taxfill_core.schemas.profile import Profile

__all__ = ["DependentsRule", "Reading", "country_key", "country_name", "dependents_note", "dependents_rule"]

# How a citizenship can be written beside the names normalize_treaty_country knows: ISO codes and the word for a citizen.
_WRITTEN = {
    "ca": "canada", "can": "canada", "canadian": "canada", "mx": "mexico", "mex": "mexico", "mexican": "mexico",
    "in": "india", "ind": "india", "indian": "india", "kr": "korea", "kor": "korea", "korean": "korea",
    "south_korean": "korea", "korea_republic_of": "korea",
}


class Reading(NamedTuple):
    """One way to read what the profile leaves open. A return is priced on its point first, then on both ends."""

    dependents: bool = True  # a nonresident's dependents count


def country_name(profile: Profile) -> str | None:
    """The recorded country of citizenship as written, or None."""
    answer = profile.identity.citizenship_country if profile.identity is not None else None
    return str(answer.value) if answer is not None and answer.value else None


def country_key(profile: Profile) -> str | None:
    """The same as the key of a treaty file ('canada', 'korea'), or None when no country is recorded."""
    name = country_name(profile)
    if name is None:
        return None
    key = normalize_treaty_country(name)
    return _WRITTEN.get(key, key)


# ── dependents ───────────────────────────────────────────────────────────────
class DependentsRule(NamedTuple):
    """Whether the taxpayer's dependents bring a credit on Form 1040-NR. ``why``: national, resident (of Canada or
    Mexico), korea, india, not_student (from India, without a student's status in the year), other, or not_recorded."""

    answer: Literal["yes", "no", "open"]
    why: str

    @property
    def readings(self) -> tuple[bool, ...]:
        """The point first: an open answer counts no credit there."""
        return {"yes": (True,), "no": (False,), "open": (False, True)}[self.answer]


def dependents_rule(profile: Profile, year: int) -> DependentsRule:
    said = profile.identity.qualified_alien_status if profile.identity is not None else None
    if said is not None and said.value == "us_national":
        return DependentsRule("yes", "national")
    key = country_key(profile)
    if key is None:
        return DependentsRule("open", "not_recorded")
    if key in ("canada", "mexico"):
        return DependentsRule("yes", "resident")
    if key == "korea":
        return DependentsRule("open", "korea")
    if key == "india":
        periods = profile.immigration.visa_timeline if profile.immigration is not None else []
        student = not periods or any(
            residency.is_exempt_category_status(p.status) and p.start.year <= year and (p.end is None or p.end.year >= year)
            for p in periods)
        return DependentsRule("open", "india") if student else DependentsRule("no", "not_student")
    return DependentsRule("no", "other")


def dependents_note(
    profile: Profile, year: int, rule: DependentsRule, *, other_way: str | None = None, spouse_claims: bool = False,
    spouse_may_claim: bool = False,
) -> str | None:
    """What Form 1040-NR does to the credits for the dependents, in words. ``other_way``: this estimate with the credits
    (left out) or without them (counted). ``spouse_claims``: they are counted on the spouse's separate Form 1040."""
    if rule.why == "national":
        return None
    who = (
        "On Form 1040-NR only U.S. nationals and residents of Canada and Mexico can claim the child tax credit and the "
        "credit for other dependents, and with conditions residents of South Korea and students and business apprentices "
        "from India (Instructions for Form 1040-NR, line 19)."
    )
    country = country_name(profile)
    taken = f"Your recorded citizenship, {country}, is taken as the country you are a resident of."
    if spouse_claims:
        return f"Your dependents are counted on your spouse's separate Form 1040, not on your Form 1040-NR. {who}" + (
            f" {taken}" if country else "")
    if rule.answer == "yes":
        return f"The credits for your dependents are counted. {who} {taken}" + (
            f" If you are not a resident of {country}, this estimate is {other_way}." if other_way else "")
    change = f" With the credits this estimate is {other_way}." if other_way else ""
    if rule.why == "not_recorded":
        text = f"{who} Record identity.citizenship_country."
    elif rule.why == "korea":
        text = (
            f"{taken} A resident of South Korea can claim them on Form 1040-NR only for a child who lived with you in the "
            f"United States at some time in {year}, and not as an employee of the South Korean government (Pub. 519, "
            f"chapter 5).")
    elif rule.why == "india":
        text = (
            f"{taken} From India a student or business apprentice under Article 21(2) of the tax treaty can claim them on "
            f"Form 1040-NR, by the same rules as a U.S. citizen (Pub. 519, chapter 5).")
    else:
        text = f"{who} {taken}" + (
            f" No student status is recorded for {year}." if rule.why == "not_student" else "")
    return (
        f"The credits for your dependents are not counted on Form 1040-NR. {text}{change}"
        + (" Your spouse can claim them on a separate Form 1040 as a U.S. citizen or resident." if spouse_may_claim else ""))
