"""What Form 1040-NR allows and taxes in its own way, read off the profile for the estimate.

* Dependents. "With respect to an individual (other than an individual who is a citizen or resident of the United States)
  ... only one exemption shall be allowed under section 151 unless the taxpayer is a resident of a contiguous country or is
  a national of the United States" (IRC 873(b)(3)), and the child tax credit needs that deduction (24(a)). Treaties add
  residents of South Korea and, by Article 21(2), students and business apprentices from India (Pub. 519 ch. 5, Residents
  of South Korea; Students and business apprentices from India). The Instructions for Form 1040-NR say so on lines 19 and
  28 of every year from 2019 to the draft for 2026: "No other persons filing Form 1040-NR can claim the child tax credit or
  the credit for other dependents." A dual-status year is not under this rule (Pub. 519 ch. 6, Tax Credits and Payments).
* Social security. "85 percent of any social security benefit ... shall be included in gross income" at the flat 30% of
  871(a)(1), and "section 86 shall not apply" (IRC 871(a)(3)): no worksheet, no deduction, no bracket, and not in adjusted
  gross income (Form 1040-NR, Schedule NEC). Pub. 915, Nonresident aliens, names the treaties that end or lower the tax,
  the same ones in the editions of 2019, 2022, 2024, 2025 and 2026.

The profile records the country of citizenship. It stands here for the country of residence the law asks for, and the
sentences say so. A spouse's country is not part of the profile.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Literal, NamedTuple

from taxfill_core import residency
from taxfill_core.calc import irs_round
from taxfill_core.knowledge import Citation, normalize_treaty_country
from taxfill_core.schemas.profile import Profile

if TYPE_CHECKING:
    from taxfill_core.estimate import IncomeSnapshot

__all__ = [
    "FLAT_TAX_SOURCE", "DependentsRule", "Reading", "benefits_note", "country_key", "country_name", "dependents_note",
    "dependents_rule", "flat_rate_part", "nonresident_readings",
]

# How a citizenship can be written beside the names normalize_treaty_country knows: ISO codes and the word for a citizen.
_WRITTEN = {word: key for key, words in {
    "canada": "ca can canadian", "mexico": "mx mex mexican", "india": "in ind indian",
    "korea": "kr kor korean south_korean korea_republic_of", "egypt": "eg egy egyptian", "germany": "de deu german",
    "ireland": "ie irl irish", "israel": "il isr israeli", "italy": "it ita italian", "japan": "jp jpn japanese",
    "romania": "ro rou romanian", "switzerland": "ch che swiss", "united_kingdom": "gb gbr uk british great_britain",
}.items() for word in words.split()}

STATUTORY_RATE = Decimal("0.30")  # IRC 871(a)(1), the same in every year
FLAT_TAX_SOURCE = Citation(
    source="IRC 871(a) (tax on nonresident alien individuals: income not connected with a U.S. business)",
    url="https://uscode.house.gov/us/usc/t26/s871/",
)


class Benefits(NamedTuple):
    """How a nonresident's social security benefits are taxed: the part that counts, and the rate on it."""

    part: Decimal
    rate: Decimal


_BENEFITS_TAXED = Benefits(Decimal("0.85"), STATUTORY_RATE)
_BENEFITS_SWISS = Benefits(Decimal(1), Decimal("0.15"))
_BENEFITS_FREE = Benefits(Decimal(0), Decimal(0))


class Reading(NamedTuple):
    """One way to read what the profile leaves open. A return is priced on its point first, then on both ends."""

    dependents: bool = True  # a nonresident's dependents count
    benefits: Benefits = _BENEFITS_TAXED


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
    def readings(self) -> tuple[bool, bool, bool]:
        """The point, the low and the high end: an open answer counts the credits at the high end only."""
        return {"yes": (True, True, True), "no": (False, False, False), "open": (False, False, True)}[self.answer]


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


# ── income at a flat rate ────────────────────────────────────────────────────
# ``person`` is 0 for the taxpayer and 1 for the spouse.
def _whose(person: int) -> str:
    return "On your spouse's Form 1040-NR the" if person else "On Form 1040-NR your"


def _taken(profile: Profile) -> str:
    return f"Your recorded citizenship, {country_name(profile)}, is taken as the country you are a resident of."


def _record_country(person: int) -> str:
    return "the profile has no place for your spouse's country" if person else "record identity.citizenship_country"


# Pub. 915: "Under tax treaties with the following countries, residents of these countries are exempt from U.S. tax on their
# benefits." The treaty with Chile leaves the tax to the country that pays (Article 18(3)), so Chile is not one of them.
_BENEFITS_EXEMPT = ("Canada", "Egypt", "Germany", "Ireland", "Israel", "Italy", "Japan", "Romania", "United Kingdom")
_BENEFITS_EXEMPT_KEYS = frozenset(normalize_treaty_country(name) for name in _BENEFITS_EXEMPT)


def _benefits(profile: Profile, person: int) -> tuple[Benefits, Benefits, Benefits]:
    """The point, the low and the high end. From India only benefits for work for a U.S. government body are exempt (Pub. 915),
    so that stays open, like a country that is not recorded."""
    country = country_key(profile) if person == 0 else None
    if country in _BENEFITS_EXEMPT_KEYS:
        return (_BENEFITS_FREE,) * 3
    if country == "switzerland":  # "the tax so charged shall not exceed 15 percent of the gross amount" (Article 19(4))
        return (_BENEFITS_SWISS,) * 3
    return _BENEFITS_TAXED, _BENEFITS_TAXED, _BENEFITS_FREE if country in (None, "india") else _BENEFITS_TAXED


def _benefits_tax(benefits: int, how: Benefits) -> int:
    return irs_round(how.rate * irs_round(how.part * benefits))


def benefits_note(profile: Profile, person: int, benefits: int) -> str:
    """The tax on a nonresident's social security benefits in words, with what settles it."""
    how, _low, high = _benefits(profile, person)
    lead = f"{_whose(person)} social security benefits of ${benefits:,} are"
    exempt = f"residents of {', '.join(_BENEFITS_EXEMPT[:-1])} and the {_BENEFITS_EXEMPT[-1]}"
    tax = f"${_benefits_tax(benefits, how if how.rate else _BENEFITS_TAXED):,}"
    if how == _BENEFITS_FREE:
        return (f"{lead} not taxed: tax treaties exempt {exempt} (Pub. 915). {_taken(profile)} For a resident of none of "
                f"these countries the tax is {tax}.")
    if how == _BENEFITS_SWISS:
        return (f"{lead} taxed at 15% of the full amount ({tax}), without deductions: the rate of the tax treaty with "
                f"Switzerland (Pub. 915). {_taken(profile)}")
    text = (f"{lead} taxed at a flat 30% of 85% of them ({tax}), without deductions (Schedule NEC). By tax treaty {exempt} "
            f"pay nothing, and residents of Switzerland 15% (Pub. 915).")
    if person == 0 and country_key(profile) is not None:
        text += f" {_taken(profile)}"
        if high != how:
            text += (" From India only benefits for work for a government body in the United States are exempt, for someone "
                     "who is a resident and a national of India: the high end leaves the tax out.")
        return text
    return f"{text} The high end leaves the tax out: {_record_country(person)}."


# ── pricing ──────────────────────────────────────────────────────────────────
def nonresident_readings(profile: Profile, year: int, person: int, income: IncomeSnapshot) -> list[Reading]:
    """How one nonresident's return is priced: the point first, then the low and the high end where they differ."""
    dependents = dependents_rule(profile, year).readings if person == 0 else (True,) * 3
    benefits = _benefits(profile, person) if income.social_security_benefits else (_BENEFITS_TAXED,) * 3
    return list(dict.fromkeys(map(Reading, dependents, benefits)))


def flat_rate_part(income: IncomeSnapshot, reading: Reading) -> tuple[IncomeSnapshot, int]:
    """Take what is taxed at a flat rate off a nonresident's snapshot: the rest, and the tax on the social security
    benefits."""
    rest = income.model_copy(update={"social_security_benefits": 0})
    return rest, _benefits_tax(income.social_security_benefits, reading.benefits)
