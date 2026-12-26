"""What Form 1040-NR allows and taxes in its own way, read off the profile for the estimate.

* Dependents. A nonresident alien has "the deduction for personal exemptions allowed by section 151, except that only one
  exemption shall be allowed under section 151 unless the taxpayer is a resident of a contiguous country or is a national of
  the United States" (IRC 873(b)(3)), and the child tax credit needs that deduction (24(a)). Treaties add
  residents of South Korea and, by Article 21(2), students and business apprentices from India (Pub. 519 ch. 5, Residents
  of South Korea; Students and business apprentices from India). The Instructions for Form 1040-NR say so on lines 19 and
  28 of every year from 2019 to the draft for 2026: "No other persons filing Form 1040-NR can claim the child tax credit or
  the credit for other dependents." A dual-status year is not under this rule (Pub. 519 ch. 6, Tax Credits and Payments).
* Social security. "85 percent of any social security benefit ... shall be included in gross income" at the flat 30% of
  871(a)(1), and "section 86 shall not apply" (IRC 871(a)(3)): no worksheet, no deduction, no bracket, and not in adjusted
  gross income (Form 1040-NR, Schedule NEC). Pub. 915, Nonresident aliens, names the treaties that end or lower the tax,
  the same ones in the editions of 2019, 2022, 2024, 2025 and 2026.
* Investments. Dividends, and interest that is not on a bank deposit, are taxed at a flat 30% of the gross amount (IRC
  871(a)(1)(A)) or at a treaty rate, except portfolio interest (871(h)). Net gains are taxed at 30% if the person was in the
  United States on 183 days or more of the year, else not at all (871(a)(2)). No deduction, no loss against other income.
  The treaty rates are read as compute/nonresident.py reads them. That module refuses to claim a treaty's exemption of
  gains (Canada, Mexico), because each keeps some of them; here only the high end has it.
* Pay a treaty exempts. Form W-2, box 1, does not contain the part that Form 1042-S reports: that part goes on Schedule OI
  and line 1k and is never taken off the wages. "Do not include this exempt income on any other line of Form 1040-NR"
  (Instructions for Form 1040-NR (2025) p. 19, line 1k; p. 18, line 1a, Example 1).
* A split year. Treas. Reg. 1.871-13(a)(1) taxes it "under two different sets of rules, one relating to resident aliens for
  the period of residence and the other relating to nonresident aliens for the period of nonresidence". Dividends paid in
  the part as a nonresident bear the flat rate above. When they were paid is not recorded. After a departure the tax home
  is abroad, so gains have their source there (IRC 865(a)(2), (g)(1)) and are not taxed.
* Self-employment. "The term 'self-employment income' means the net earnings from self-employment derived by an individual
  (other than a nonresident alien individual, except as provided by an agreement under section 233 of the Social Security
  Act)" (IRC 1402(b)): no self-employment tax, so no half of it to deduct, and no Additional Medicare Tax on the profit.
  The election to be treated as a resident does not reach it. It holds "for purposes of chapters 1, 5, and 24" (Treas. Reg.
  1.6013-6(a)(1)), and the self-employment tax is chapter 2.

The profile records the country of citizenship. It stands here for the country of residence the law asks for, and the
sentences say so. A spouse's country is not part of the profile.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Literal, NamedTuple

from taxfill_core import residency, residency_profile
from taxfill_core.calc import fica_principal_status, irs_round
from taxfill_core.compute.nonresident import InvestmentIncome, investment_rates
from taxfill_core.knowledge import (
    Citation,
    TreatyTeacherArticle,
    list_treaty_countries,
    load_treaty,
    normalize_treaty_country,
)
from taxfill_core.schemas.profile import Profile, Spouse, VisaPeriod

if TYPE_CHECKING:
    from taxfill_core.estimate import IncomeSnapshot

__all__ = [
    "FLAT_TAX_SOURCE", "DependentsRule", "ExemptPay", "Reading", "benefits_note", "country_key", "country_name", "departure_note",
    "departure_readings", "dependents_note", "dependents_rule", "dividends_before_arrival", "exempt_pay", "exempt_pay_notes",
    "flat_rate_part", "investment_notes", "nonresident_readings", "nonresidents_by_end", "resident_readings",
    "self_employment_notes", "single_while_married", "split_year_dividends_note", "student_from_india", "teachers_exemption_note", "untold_exempt_pay",
]

# How a citizenship can be written beside the names normalize_treaty_country knows: ISO codes and the word for a citizen.
_WRITTEN = {word: key for key, words in {
    "canada": "ca can canadian", "mexico": "mx mex mexican", "india": "in ind indian",
    "korea": "kr kor korean south_korean korea_republic_of", "egypt": "eg egy egyptian", "germany": "de deu german",
    "ireland": "ie irl irish", "israel": "il isr israeli", "italy": "it ita italian", "japan": "jp jpn japanese",
    "romania": "ro rou romanian", "switzerland": "ch che swiss", "united_kingdom": "gb gbr uk british great_britain",
}.items() for word in words.split()}

STATUTORY_RATE = Decimal("0.30")  # IRC 871(a)(1), the same in every year
GAIN_DAYS = 183  # IRC 871(a)(2), the same in every year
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
    dividends: Decimal = STATUTORY_RATE
    interest: Decimal = STATUTORY_RATE  # interest that is not on a bank deposit
    gains: Decimal = STATUTORY_RATE
    exempt_elsewhere: int = 0  # how much of the treaty-exempt pay no income field contains, beyond what is recorded
    no_se_tax: tuple[int, ...] = ()  # which persons of the return owe no self-employment tax, by their place on it
    standard_by_treaty: bool = False  # an itemized amount that equals the standard deduction is that of a student from India
    standard_taken: bool = False  # a student from India takes that deduction, though nobody entered it
    as_nonresident: tuple[str, ...] = ()  # the kinds of a split year's investments that were all paid while a nonresident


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


def _home(profile: Profile) -> str | None:
    """The country of the home outside the time here, as recorded; the citizenship only stands in for it."""
    facts = profile.residency_facts
    return facts.home_country.value if facts is not None and facts.home_country is not None else None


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


def _who(profile: Profile, person: int) -> Profile | Spouse | None:
    """You, or your spouse for ``person`` 1."""
    return profile if person == 0 else profile.household.spouse if profile.household is not None else None


def _timeline(profile: Profile, person: int) -> list[VisaPeriod]:
    """The recorded visa periods, the first one first."""
    immigration = getattr(_who(profile, person), "immigration", None)
    return sorted(immigration.visa_timeline, key=lambda p: p.start) if immigration is not None else []


def _own_stays(profile: Profile, person: int, year: int) -> tuple[list[VisaPeriod], list[VisaPeriod]]:
    """The periods of the year in an F, J, M or Q status of one's own: for studies or training, and for teaching or research."""
    stays = [p for p in _timeline(profile, person)
             if fica_principal_status(p.status) and p.start.year <= year and (p.end is None or p.end.year >= year)]
    teaching = [p for p in stays if "student" not in (name := p.status.lower())
                and any(word in name for word in ("teacher", "professor", "research", "scholar"))]
    return [p for p in stays if p not in teaching], teaching


def _student(profile: Profile, person: int, year: int) -> bool:
    """In a status for one's own studies or training in the year, or no visa timeline that could say so."""
    return not _timeline(profile, person) or bool(_own_stays(profile, person, year)[0])


def student_from_india(profile: Profile, year: int, person: int) -> bool | None:
    """Somebody whom Art. 21(2) of the treaty with India can give the standard deduction (Pub. 519, ch. 5, "Students and business
    apprentices from India"). None: the citizenship is not recorded; a spouse's never is."""
    country = _country(profile, person)
    return (country == "india" or None) if country in (None, "india") and _student(profile, person, year) else False


def dependents_rule(profile: Profile, year: int) -> DependentsRule:
    said = profile.identity.qualified_alien_status if profile.identity is not None else None
    if said is not None and said.value == "us_national":
        return DependentsRule("yes", "national")
    key = _home(profile) or country_key(profile)
    if key is None:
        return DependentsRule("open", "not_recorded")
    if key in ("canada", "mexico"):
        return DependentsRule("yes", "resident")
    if key == "korea":
        return DependentsRule("open", "korea")
    if key == "india":
        return DependentsRule("open", "india") if _student(profile, 0, year) else DependentsRule("no", "not_student")
    return DependentsRule("no", "other")


def single_while_married(profile: Profile, year: int, *, split_year: bool) -> bool:
    """Whether the rate column for single people is open to this married filer of Form 1040-NR, who lives apart with a child at
    home: residents of Canada, Mexico and South Korea, U.S. nationals, and from 2020 on students and business apprentices from
    India (Instructions for Form 1040-NR, "Married persons who live apart", of every year from 2019 to the draft for 2026).
    In a split year the same without India (Pub. 519, chapter 6, Tax rates)."""
    rule = dependents_rule(profile, year)
    return rule.why in ("national", "resident", "korea") or rule.why == "india" and year >= 2020 and not split_year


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
    country, home = country_name(profile), _home(profile)
    taken = f"Your recorded citizenship, {country}, is taken as the country you are a resident of. If your home is in another country, record residency_facts.home_country."
    if home is not None:
        country = {"korea": "South Korea", "other": "another country"}.get(home, home.capitalize())
        taken = f"Your home is recorded as {country} (residency_facts.home_country)."
    if spouse_claims:
        return f"Your dependents are counted on your spouse's separate Form 1040, not on your Form 1040-NR. {who}" + (
            f" {taken}" if country else "")
    if rule.answer == "yes":
        return f"The credits for your dependents are counted. {who} {taken}" + (
            f" If you are not a resident of {country}, this estimate is {other_way}." if other_way and home is None else "")
    change = f" With the credits this estimate is {other_way}." if other_way else ""
    if rule.why == "not_recorded":
        text = f"{who} Record identity.citizenship_country, or residency_facts.home_country."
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
def _country(profile: Profile, person: int) -> str | None:
    return country_key(profile) if person == 0 else None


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
    country = _country(profile, person)
    if country in _BENEFITS_EXEMPT_KEYS:
        return (_BENEFITS_FREE,) * 3
    if country == "switzerland":  # "the tax so charged shall not exceed 15 percent of the gross amount" (Article 19(4))
        return (_BENEFITS_SWISS,) * 3
    return _BENEFITS_TAXED, _BENEFITS_TAXED, _BENEFITS_FREE if country in (None, "india") else _BENEFITS_TAXED


def _benefits_tax(benefits: int, how: Benefits) -> int:
    return irs_round(how.rate * irs_round(how.part * benefits))


def benefits_note(profile: Profile, person: int, benefits: int, *, counted: bool = True) -> str:
    """The tax on a nonresident's social security benefits in words, with what settles it. ``counted``: Form 1040-NR is the
    estimate, and not only the other reading of a residency that is not settled, which has one figure in the range."""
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
    if _country(profile, person) is not None:
        text += f" {_taken(profile)}"
        if high != how:
            text += (" From India only benefits for work for a government body in the United States are exempt, for someone "
                     "who is a resident and a national of India" + (": the high end leaves the tax out." if counted else "."))
        return text
    lead = "The high end leaves the tax out: " if counted else ""
    return f"{text} {lead}{_record_country(person) if counted else _record_country(person).capitalize()}."


def _invested(income: IncomeSnapshot) -> dict[str, int]:
    """The investment income Schedule NEC is for. Interest on a bank deposit is free (IRC 871(i)(2)(A))."""
    return {
        "dividends": income.dividends, "interest": income.interest - income.bank_deposit_interest,
        "gains": max(0, income.capital_gain_long + income.capital_gain_short)}


def _percent(rate: Decimal) -> str:
    return f"{(rate * 100).normalize():f}%"


def _treaty(country: str | None, knowledge_dir) -> InvestmentIncome | None:
    return investment_rates(country, knowledge_dir) if country in list_treaty_countries(knowledge_dir) else None


def _days(profile: Profile, person: int, year: int) -> int | None:
    """The recorded days in the United States in the year, those of an exempt student included."""
    who = _who(profile, person)
    return residency_profile.days_by_year(who.residency_facts if who is not None else None).get(year)


def _rates(profile: Profile, year: int, person: int, knowledge_dir) -> dict[str, tuple[Decimal, Decimal, Decimal]]:
    """The rate on each kind of investment income: the point, the low and the high end."""
    country, days = _country(profile, person), _days(profile, person, year)
    treaty = _treaty(country, knowledge_dir)
    dividends = lowest = treaty.dividends.rate if treaty is not None else STATUTORY_RATE
    if country is None:
        lowest = min((investment_rates(c, knowledge_dir).dividends.rate for c in list_treaty_countries(knowledge_dir)),
                     default=STATUTORY_RATE)
    interest = treaty.interest.rate if treaty is not None else STATUTORY_RATE
    gains = STATUTORY_RATE if days is None or days >= GAIN_DAYS else Decimal(0)
    open_gains = days is None or country is None or (treaty is not None and treaty.capital_gains.rate == 0)
    return {
        "dividends": (dividends, dividends, lowest), "interest": (interest, interest, Decimal(0)),
        "gains": (gains, gains, Decimal(0) if open_gains else gains)}


def investment_notes(
    profile: Profile, year: int, person: int, income: IncomeSnapshot, knowledge_dir, *, counted: bool = True,
) -> list[str]:
    """How a nonresident's investments are taxed, in words: an entry a kind, each with what settles it. ``counted`` as in
    benefits_note."""
    country, name, days = _country(profile, person), country_name(profile), _days(profile, person, year)
    treaty, rates, amounts = _treaty(country, knowledge_dir), _rates(profile, year, person, knowledge_dir), _invested(income)
    whose, present = _whose(person), f"{'your spouse was' if person else 'you were'} in the United States on"
    # What the country has to do with the rate, said once.
    about_country = [
        f" {_taken(profile)}" if treaty is not None else
        f" A tax treaty can lower the rate: {_record_country(person)}." if country is None else
        f" This estimate has no treaty rates for {name}: if a tax treaty gives a lower one (IRS Tax Treaty Table 1), the tax "
        f"is lower."]
    notes: list[str] = []

    def taxed(kind: str, words: str) -> str:
        rate = rates[kind][0]
        if not rate:
            return f"{whose} {words} not taxed"
        return (f"{whose} {words} taxed at a flat {_percent(rate)} of the full amount (${irs_round(rate * amounts[kind]):,}), "
                f"without deductions (Schedule NEC)")

    def said_once() -> str:
        return about_country.pop() if about_country else ""

    def by_treaty(kind: str) -> str:
        source = f", by the tax treaty with {name} ({getattr(treaty, kind).article}); without it the rate is 30%" if treaty else ""
        return f"{source}.{said_once()}"

    if amounts["dividends"]:
        point, _low, high = rates["dividends"]
        notes.append(
            taxed("dividends", f"dividends of ${amounts['dividends']:,} are") + by_treaty("dividends")
            + ((f" The high end has {_percent(high)}." if counted else f" The lowest such rate is {_percent(high)}.")
               if high != point else "")
            + " Dividends of foreign companies, and what a fund reports as interest-related dividends, are not taxed.")
    if amounts["interest"]:
        notes.append(
            taxed("interest", f"interest of ${amounts['interest']:,} that is not recorded as bank interest is")
            + by_treaty("interest")
            + ((" The high end leaves the tax out, because most of such interest is free of it: on" if counted else
                " Most of such interest is free of the tax: on") + " a bank deposit (record it in "
               "bank_deposit_interest), and on most bonds and U.S. Treasury securities when the payer has a Form W-8BEN (IRC "
               "871(h))." if rates["interest"][0] else ""))
    net = income.capital_gain_long + income.capital_gain_short
    sold = f"net gains of ${net:,} from sales are"
    if net < 0:
        notes.append(f"{whose} net loss of ${-net:,} from sales is not deducted: losses count only against gains of the same "
                     f"year (Schedule NEC).")
    elif net:
        if not rates["gains"][0]:
            text = (f"{taxed('gains', sold)}: {present} {days} days of {year}, and only from {GAIN_DAYS} days on are they taxed "
                    f"(IRC 871(a)(2)).")
        elif days is None:
            text = (f"{taxed('gains', sold)} if {present} {GAIN_DAYS} days or more of {year}, and not at all if on fewer (IRC "
                    f"871(a)(2)). {'The high end leaves the tax out: record' if counted else 'Record'} "
                    f"{'household.spouse.' if person else ''}residency_facts.days_in_us.")
        else:
            text = f"{taxed('gains', sold)}: {present} {days} days of {year}, {GAIN_DAYS} or more (IRC 871(a)(2))." + (
                f" The tax treaty with {name} leaves most gains to that country ({treaty.capital_gains.article})"
                f"{', so the high end leaves the tax out' if counted else ''}.{said_once()}" if treaty is not None and treaty.capital_gains.rate == 0 else
                f" Some tax treaties end this tax{', so the high end leaves it out' if counted else ''}: {_record_country(person)}."
                if country is None else said_once() if treaty is None else "")
        if rates["gains"][0]:
            text += (" They are not taxed either when the main place of work (the tax home, IRC 865(g)) is outside the United "
                     "States: this estimate assumes that it is not.")
        notes.append(f"{text} Gains on real estate in the United States are taxed at the regular rates, whatever the days (IRC "
                     f"897): that is not worked out here.")
    pension = income.total_income() - sum((
        income.wages, income.interest, income.dividends, income.self_employment_net, income.other_income))
    for words, amount, right, flat in (
            ("other income", income.other_income, "a student's taxable scholarship", "prizes, gambling winnings, royalties and rents"),
            ("pension income", pension, "a pension for work in the United States", "a pension for other work")):
        if amount:
            notes.append(f"{whose} {words} of ${amount:,} is taxed at the regular rates, which is right for {right}. On {flat} a "
                         f"flat 30% of the full amount is due instead, or a treaty rate (Schedule NEC).")
    return notes


def dividends_before_arrival(profile: Profile, year: int, knowledge_dir) -> Reading:
    """A year of arrival whose dividends were all paid while you were a nonresident."""
    return Reading(dividends=_rates(profile, year, 0, knowledge_dir)["dividends"][0], as_nonresident=("dividends",))


def split_year_dividends_note(profile: Profile, dividends: int, reading: Reading, other_way: str, knowledge_dir) -> str:
    """The dividends of a year of arrival in words. ``other_way``: this estimate with ``reading``."""
    by_treaty = _treaty(country_key(profile), knowledge_dir) is not None
    source = f"by the tax treaty with {country_name(profile)}" if by_treaty else "or a lower rate by a tax treaty"
    return (
        f"The dividends of ${dividends:,} are taxed at the rates of a resident, as if all of them were paid after your "
        f"residency began. What was paid before is taxed at a flat {_percent(reading.dividends)} instead ({source}), without "
        f"deductions (Treas. Reg. 1.871-13(a)(1)): if that is all of it, this estimate is {other_way}.")


# ── the year of a departure ──────────────────────────────────────────────────
def departure_readings(
    profile: Profile, year: int, person: int, income: IncomeSnapshot, knowledge_dir,
) -> tuple[Reading, Reading]:
    """How much came in after the departure is not recorded: the reading with the most tax, and the one with the least."""
    most, _low, least, *_ = nonresident_readings(profile, year, person, income, knowledge_dir)
    free = ("deposits", "interest", "gains", *(() if least.benefits.rate else ("benefits",)))
    return (most._replace(no_se_tax=(), as_nonresident=("dividends", "interest", "benefits")),
            least._replace(interest=Decimal(0), gains=Decimal(0), as_nonresident=free))


def departure_note(
    year: int, mine: date | None, theirs: date | None, *, joint: Literal["none", "closed", "choice"], lost: list[str],
    other_way: str | None, people: list[tuple[int, IncomeSnapshot, Reading]],
) -> str:
    """The year of a departure in words (IRC 7701(b)(2)(B); Treas. Reg. 301.7701(b)-4(b)(2), -8(a)(3)(ii), (b)(3)).

    ``mine``, ``theirs``: the end of your and of your spouse's last status. ``joint``: this estimate has no joint return, or
    one that is closed then, or one that is open by the choice of IRC 6013(g). ``lost``: the credits of this estimate that a
    split year bars. ``other_way``: this estimate with the year split, None without your spouse's own amounts. ``people``:
    who left (0 you, 1 your spouse), with the snapshot and the reading with the most tax."""
    both = mine is not None and theirs is not None
    who, whose = ("you and your spouse", "your") if both else ("you", "your") if mine else ("your spouse", "your spouse's")
    days = [f"{day:%B} {day.day}, {year}" for day in (mine, theirs) if day is not None]
    ends = (f"{whose} last recorded status ends on {days[0]}" if not both else "your last recorded status and your spouse's "
            f"end on {days[0]}" if mine == theirs else
            f"your last recorded status ends on {days[0]} and your spouse's on {days[1]}")
    lost = ["standard deduction" + ("" if both or joint == "none" else f" on {whose} return"), *lost,
            *(["joint return"] if joint == "closed" else [])]
    text = [
        f"{ends[0].upper()}{ends[1:]}. This estimate treats {who} as resident in the United States until December 31. If {who} "
        f"left for good, {whose} residence ended on {whose} last day here (IRC 7701(b)(2)(B)) and the year is split: no "
        f"{', no '.join(lost)} (Pub. 519, chapter 6)."]
    if joint == "choice":
        text.append(f"A joint return is then open only if one of you is a U.S. citizen or resident on December 31 and you both "
                    f"choose to have {who} taxed as a resident for the whole year, on income from all countries (IRC 6013(g)).")
    text.append(f"{'Without that choice' if joint == 'choice' else 'Then'} count on {other_way} instead." if other_way else
                "Record your spouse's own amounts in income.spouse to see the figure without that choice.")
    text.append(
        f"This holds if for the rest of {year} {whose} main place of work was in another country and {whose} ties to it were "
        f"closer than to the United States, and there is no U.S. residence at any time in {year + 1}. {whose.capitalize()} "
        f"return is then Form 1040-NR, with Form 1040 for the time before and a signed statement of these facts (Treas. Reg. "
        f"301.7701(b)-8).")
    for person, income, most in people if other_way else []:
        deposits = income.bank_deposit_interest - income.bank_deposit_interest_nonresident_period
        rates = {name: rate for name, amount, rate in (
            ("bank interest", deposits, 0), ("gains from sales", _invested(income)["gains"], 0),
            ("dividends", income.dividends, most.dividends), ("other interest", _invested(income)["interest"], most.interest),
            ("social security benefits", income.social_security_benefits, most.benefits.part * most.benefits.rate),
        ) if amount > 0}
        free = [name for name, rate in rates.items() if not rate]
        other = [f"{name} at a flat {_percent(rate)}{' (less by some tax treaties)' if rate == STATUTORY_RATE else ''}"
                 for name, rate in rates.items() if rate]
        if income.self_employment_net >= SE_FLOOR:
            other.append("a business profit without self-employment tax")
        if free or other:
            text.append(
                f"What came in after {'your spouse' if person else 'you'} left is taxed in another way: "
                + "; ".join(([f"{' and '.join(free)} not at all"] if free else []) + other)
                + ". The amount here counts the higher tax."
                + (f" Record that bank interest in {'spouse.' if person else ''}bank_deposit_interest_nonresident_period."
                   if deposits > 0 else ""))
    return " ".join([*text, f"If {who} stayed, record the status held since then in the visa timeline."])


# ── pay a treaty exempts ─────────────────────────────────────────────────────
class ExemptPay(NamedTuple):
    """Pay a tax treaty may leave untaxed, of which nobody said anything. ``amount``: the most, 0 where this estimate has no
    amounts for the country, or the country is not recorded."""

    amount: int
    text: str


def _within_the_teachers_years(teaching: list[VisaPeriod], teacher: TreatyTeacherArticle, year: int) -> bool:
    """Whether the treaty's time for teachers and researchers still runs in ``year``."""
    start, end = teaching[0].start, max(p.end or date.max for p in teaching)
    last = start.replace(year=start.year + teacher.years, day=min(start.day, 28))
    # India: "If the individual's visit to the United States exceeds 2 years, the exemption is lost for the entire visit."
    return last >= (min(end, date(year, 12, 31)) if teacher.retroactive_loss else date(year, 1, 1))


def teachers_exemption_note(profile: Profile, year: int, amount: int, knowledge_dir) -> str | None:
    """The treaty-exempt ``amount`` of somebody recorded as a teacher or researcher only, beside the treaty's own article for
    them. None for everybody else, and where no treaty file has such an article."""
    studies, teaching = _own_stays(profile, 0, year)
    country = country_key(profile)
    if studies or not teaching or country not in list_treaty_countries(knowledge_dir):
        return None
    teacher = load_treaty(country, base_dir=knowledge_dir).teacher_researcher
    if teacher is None:
        return None
    article, name = _article(teacher.article), country_name(profile)
    rule = (f"Under the tax treaty with {name} the pay of a teacher or researcher is not taxed for up to {teacher.years} years, "
            f"for work at a university or another recognized institution, and for research only in the public interest ({article})."
            + (" Whoever stays longer loses this for the whole time." if teacher.retroactive_loss else ""))
    if _within_the_teachers_years(teaching, teacher, year):
        return f"${amount:,} is entered as treaty-exempt. {rule} Check that your work was of that kind."
    began = teaching[0].start
    return (f"${amount:,} is entered as treaty-exempt, but the time for it seems to be over. {rule} Your {teaching[0].status} status "
            f"began on {began:%B} {began.day}, {began.year}. If nothing else exempts the pay, enter 0 in treaty_exempt_income.")


def exempt_pay(
    profile: Profile, year: int, person: int, income: IncomeSnapshot, knowledge_dir, *, nonresident: bool,
) -> ExemptPay | None:
    """Many treaties leave the pay of a student or trainee untaxed up to an amount a year, and that of a teacher or researcher
    for some years (Pub. 901, "Students and Apprentices" and "Professors, Teachers, and Researchers"), of residents too
    (the exceptions to the saving clause). Canada leaves a nonresident's pay untaxed that is small (Art. XV(2)(a))."""
    studies, teaching = _own_stays(profile, person, year)
    studies_open = nonresident and not _timeline(profile, person)
    country, name = _country(profile, person), country_name(profile)
    pay = income.wages + max(0, income.self_employment_net)
    if not pay or "treaty_exempt_income" in income.model_fields_set:
        return None
    if country in list_treaty_countries(knowledge_dir):
        treaty = load_treaty(country, base_dir=knowledge_dir)
        small, student, teacher = treaty.employment_de_minimis, treaty.student, treaty.teacher_researcher
        by_treaty = f"Under the tax treaty with {name}"
        if nonresident and small is not None and 0 < income.wages <= (small.amount or 0):
            return ExemptPay(income.wages, (
                f"{by_treaty} the pay of somebody who lives there is not taxed here in a year when it is at most ${small.amount:,} "
                f"in all ({_article(small.article)})."))
        if teaching and teacher is not None and income.wages:
            if _within_the_teachers_years(teaching, teacher, year):
                return ExemptPay(income.wages, (
                    f"{by_treaty} the pay of a teacher or researcher who came from there is not taxed for up to {teacher.years} "
                    f"years, for work at a university or another recognized institution ({_article(teacher.article)})."
                    + (" Whoever stays longer loses this for the whole time." if teacher.retroactive_loss else "")))
        years = year + 1 - min((p.start.year for p in _timeline(profile, person) if fica_principal_status(p.status)), default=year)
        limit = student.compensation_limit if student is not None else None
        # A J or Q status alone does not say whether it was a student's or a teacher's: the most either of them leaves untaxed.
        untold = [p for p in studies if residency.category_not_recorded(p.status, p.sub_status)]
        if untold and teacher is not None and income.wages > (limit or 0) and _within_the_teachers_years(untold, teacher, year):
            return ExemptPay(income.wages, (
                f"{by_treaty} the pay of a teacher or researcher who came from there is not taxed for up to {teacher.years} years, for "
                f"work at a university or another recognized institution ({_article(teacher.article)})."
                + (" Whoever stays longer loses this for the whole time." if teacher.retroactive_loss else "")
                + (f" Of the pay of a student or trainee up to ${limit:,} a year is not taxed ({student.compensation_limit_ref})."
                   if limit else "")
                + f" Your {untold[0].status} status does not say which of them you were (immigration.visa_timeline)."))
        if (studies or studies_open) and student is not None and student.compensation_limit is not None and (
                years <= (student.time_limit_taxable_years or years)):
            return ExemptPay(min(pay, student.compensation_limit), (
                f"{by_treaty} up to ${student.compensation_limit:,} a year of the pay of a student or trainee who came from there "
                f"is not taxed ({student.compensation_limit_ref})."))
        return None
    if not (studies or teaching):
        return None
    return ExemptPay(0, (
        "The profile has no place for your spouse's country." if person else
        "Your country is not recorded (identity.citizenship_country)." if country is None else
        f"This estimate has no amounts of the tax treaty with {name}, if there is one.") + (
        f" Many tax treaties leave part of a student's or trainee's pay untaxed, and for some years all pay of a teacher or "
        f"researcher (IRS Publication 901). If that applies, record the amount in {'income.spouse.' * person}treaty_exempt_income: "
        f"the result is then higher."))


def _article(text: str) -> str:
    """'Art. 19' of 'Art. 19 (Teachers, Professors and Researchers)'."""
    return text.partition(" (")[0]


def untold_exempt_pay(*people: IncomeSnapshot) -> int:
    """Treaty-exempt income of which nobody said how much of it is on Form 1042-S."""
    return sum(p.treaty_exempt_income for p in people if p.treaty_exempt_on_1042s is None)


def exempt_pay_notes(*people: IncomeSnapshot) -> list[str]:
    """What Form 1042-S has to do with the treaty-exempt income, in words."""
    notes = []
    if reported := sum(p.treaty_exempt_on_1042s or 0 for p in people):
        notes.append(f"${reported:,} of the treaty-exempt income is on Form 1042-S and in no income entered here, so it is "
                     f"reported and not subtracted.")
    if untold := untold_exempt_pay(*people):
        notes.append(f"Treaty-exempt income of ${untold:,} is subtracted from the income entered. If it is on Form 1042-S, W-2 "
                     f"box 1 does not contain it and nothing must be subtracted: the low end is that case. Record in "
                     f"treaty_exempt_on_1042s how much of it is on Form 1042-S and in no income entered here, 0 if none.")
    return notes


# ── self-employment tax ──────────────────────────────────────────────────────
SE_FLOOR = 400  # no self-employment tax for anyone below (IRC 1402(b)(2))


def nonresidents_by_end(
    own: tuple[str | None, ...], certain: tuple[str | None, ...], foreign: tuple[bool, ...],
) -> tuple[tuple[int, ...], ...]:
    """Who of a couple is a nonresident when the election is left aside (0 you, 1 your spouse): at the point, at the low
    end (only an answer that cannot flip) and at the high end (also for a part of the year, or when nothing is recorded but
    that the person is no U.S. person). ``own`` and ``certain``: estimate._ElectionState; ``foreign``: that record."""
    ends = (
        [kind == "nonresident" for kind in own], [kind == "nonresident" for kind in certain],
        [kind in ("nonresident", "dual_status_candidate") or (kind is None and not_us) for kind, not_us in zip(own, foreign)],
    )
    return tuple(tuple(person for person, yes in enumerate(end) if yes) for end in ends)


def self_employment_notes(
    own: tuple[str | None, ...], nonresidents: tuple[tuple[int, ...], ...], people: list[IncomeSnapshot], *,
    on_1040nr: set[int], election: bool, joint: bool,
) -> list[str]:
    """Who owes no self-employment tax, in words. ``people``: the snapshots, yours first; ``on_1040nr``: who files Form
    1040-NR in a figure; ``joint``: a joint return is among the figures, which a nonresident is on only by the election."""
    notes = []
    point, low, high = nonresidents
    both = joint and len(people) > 1
    for person, (snap, kind) in enumerate(zip(people, own)):
        whose, was = ("your spouse's", "your spouse was") if person else ("your", "you were")
        profit = f"profit of ${snap.self_employment_net:,}"
        if snap.self_employment_net < SE_FLOOR:
            continue
        if kind == "dual_status_candidate" and (both or not joint):
            notes.append(f"Self-employment tax is counted on {whose} whole {profit}. It is due only on what was paid while {was} "
                         f"a resident of the United States (Pub. 519, chapter 8). That part is not recorded, so the high end "
                         f"counts none.")
        elif kind is None and both and person in high:
            notes.append(f"Self-employment tax is counted on {whose} {profit}. If {was} a nonresident none is due, on a joint "
                         f"return too (IRC 1402(b)): the high end leaves it out.")
        elif person in on_1040nr or (kind == "nonresident" and (both or (election and not joint))):
            elected = kind == "nonresident" and (both or election)
            notes.append(f"{_whose(person) if person in on_1040nr else whose.capitalize()} {profit} bears no self-employment tax"
                         + (", and the election does not change that: it is for the income tax (IRC 1402(b), 6013(g)(1))."
                            if elected else " (IRC 1402(b)).")
                         + " It is due only when a social security agreement covers the work in the United States (Instructions "
                           "for Schedule SE)."
                         + (f" {whose.capitalize()} residency is not settled, so the range also has the figure with this tax."
                            if person in point and person not in low else ""))
    if joint and not both and high and people[0].self_employment_net >= SE_FLOOR:
        notes.append("On the joint return self-employment tax is counted on the whole profit. For the time as a nonresident "
                     "none is due, with the election too (IRC 1402(b)), so the high end leaves it out: record your spouse's own "
                     "amounts in income.spouse, also when there are none.")
    return notes


# ── pricing ──────────────────────────────────────────────────────────────────
def resident_readings(
    nonresidents: tuple[tuple[int, ...], ...], person: int, people: tuple[IncomeSnapshot, ...], *, joint: bool, election: bool,
    split_year: bool,
) -> tuple[Reading, ...]:
    """The point, the low and the high end of a return under the resident rules: who on it owes no self-employment tax.
    ``people``: the snapshots on it. A joint return with one does not say whose the profit is."""
    if all(snap.self_employment_net < SE_FLOOR for snap in people):
        return (Reading(),) * 3
    if joint and len(people) > 1:
        return tuple(Reading(no_se_tax=who) for who in nonresidents)
    free = (tuple(person in who for who in nonresidents) if election and not joint else
            (False, False, bool(nonresidents[2]) if joint else split_year))
    return tuple(Reading(no_se_tax=(0,) if yes else ()) for yes in free)


def nonresident_readings(
    profile: Profile, year: int, person: int, income: IncomeSnapshot, knowledge_dir,
) -> tuple[Reading, ...]:
    """How one nonresident's return is priced: the point, the low and the high end. For a student whose country is not recorded a
    fourth one, as somebody from India."""
    dependents = dependents_rule(profile, year).readings if person == 0 else (True,) * 3
    benefits = _benefits(profile, person) if income.social_security_benefits else (_BENEFITS_TAXED,) * 3
    rates = _rates(profile, year, person, knowledge_dir)
    invested = (rates[kind] if amount else (STATUTORY_RATE,) * 3 for kind, amount in _invested(income).items())
    from_india = student_from_india(profile, year, person)
    point, low, high = (Reading(*facts, no_se_tax=(0,), standard_by_treaty=from_india is not False)
                        for facts in zip(dependents, benefits, *invested))
    if from_india is None:
        treaty = _treaty("india", knowledge_dir)
        return point, low, high, high._replace(
            standard_taken=True, dividends=treaty.dividends.rate if treaty is not None else high.dividends,
            gains=high.gains if _days(profile, person, year) is None else point.gains)
    return point, low, high._replace(standard_taken=from_india)


def _flat_tax(columns: Iterable[tuple[Decimal, int]]) -> int:
    """Schedule NEC, lines 13 to 15: a column adds up the amounts of one rate."""
    totals: dict[Decimal, int] = {}
    for rate, amount in columns:
        totals[rate] = totals.get(rate, 0) + amount
    return sum(irs_round(rate * amount) for rate, amount in totals.items())


def flat_rate_part(income: IncomeSnapshot, reading: Reading) -> tuple[IncomeSnapshot, int, int]:
    """Take what Schedule NEC is for off a nonresident's snapshot: the rest, the tax on the investments and the tax on the
    social security benefits. Of a split year only what was paid while a nonresident (Reading.as_nonresident)."""
    kinds = reading.as_nonresident or ("dividends", "interest", "gains", "benefits")
    invested = {kind: amount for kind, amount in _invested(income).items() if kind in kinds}
    taken = {
        "dividends": {"dividends": 0, "qualified_dividends": 0}, "interest": {"interest": income.bank_deposit_interest},
        "deposits": {"bank_deposit_interest_nonresident_period": income.bank_deposit_interest},
        "gains": {"capital_gain_long": 0, "capital_gain_short": 0}, "benefits": {"social_security_benefits": 0}}
    if reading.as_nonresident and not invested.get("gains"):   # a loss of the time as a resident stays
        taken["gains"] = {}
    rest = income.model_copy(update={field: left for kind in kinds for field, left in taken[kind].items()})
    benefits = (reading.benefits.rate, irs_round(reading.benefits.part * (
        income.social_security_benefits - rest.social_security_benefits)))
    columns = [(getattr(reading, kind), amount) for kind, amount in invested.items()]
    investments = _flat_tax(columns)
    return rest, investments, _flat_tax([*columns, benefits]) - investments
