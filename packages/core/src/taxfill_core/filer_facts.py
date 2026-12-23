"""What the profile says about the filer of a return beyond the income, as the estimate reads it.

``estimate_refund`` prices every return through one function, which takes the :class:`FilerFacts` of its filer. A
:class:`FilerView` reads them from the profile, gives the other readings of what the profile leaves open, and says each
in words with its amount.

Somebody else can claim the filer. Being claimable and being claimed do not do the same (read 2026-12-23):

* Claimable: the standard deduction of the worksheet for dependents (IRC 63(c)(5); Instructions for Form 1040 (2025),
  p. 35) and no premium tax credit (IRC 36B(c)(1)(D); Instructions for Form 8962 (2025), Who Can Take the PTC).
* Claimable by a person who has to file: also no dependents of one's own (IRC 152(b)(1); pp. 18-19) and no earned income
  credit without a child (IRC 32(c)(1)(A)(ii)(III); p. 42).
* Claimed: also no education credit and no student loan interest deduction (IRC 25A(g)(3), 221(c); pp. 115 and 99).

The children. One counts for the earned income credit who lived with the filer for more than half of the year (IRC
32(c)(3)(A), 152(c)(1)(B); p. 41). The child tax credit and the credit for other dependents go to the parent the child did
not live with only by Form 8332 (IRC 152(e)(2); pp. 20-21).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple

from taxfill_core.calc import standard_deduction, tax_from_taxable_income, tax_with_preferential_rates
from taxfill_core.compute.household import considered_age
from taxfill_core.schemas.profile import Dependent, Profile

__all__ = ["CLAIMABLE", "CLAIMED", "LIMITED", "NOBODY", "FilerFacts", "FilerView", "dependent_deduction",
           "lives_elsewhere", "tax_at_the_parents_rate"]

# How far somebody else's claim to the filer reaches; each step holds the one before it.
NOBODY, LIMITED, CLAIMABLE, CLAIMED = range(4)

_JOINT = "married_filing_jointly"


class FilerFacts(NamedTuple):
    """The facts about the filer of ONE return; the defaults say that nothing is known."""

    claim: int = NOBODY
    parents_rate: bool = False  # Form 8615 with parents in the highest bracket
    scholarship: bool = False  # the other income is a taxable scholarship: earned, for the deduction of a dependent
    eic_children: int = 0  # the children who count for the earned income credit
    left_out: tuple[int, ...] = ()  # the places of the dependents whom this reading does not claim


# ── the figures ──────────────────────────────────────────────────────────────
def dependent_deduction(whole: int, status: str, year: int, earned: int, rule: Mapping[str, Any], knowledge_dir=None) -> int:
    """The worksheet for dependents: earned income and a small amount on top, at least a fixed one, at most the status's own
    basic deduction. What age and blindness add to the ``whole`` deduction stays."""
    basic = standard_deduction(status, year, knowledge_dir=knowledge_dir).amount
    return min(basic, max(rule["least"], earned + rule["added_to_earned_income"])) + whole - basic


def tax_at_the_parents_rate(
    own_tax: int, taxable: int, unearned: int, preferential: int, over: int, status: str, year: int, knowledge_dir=None,
) -> int:
    """Form 8615 with parents in the highest bracket: the most that the tax on a young person's return can be.

    Lines 1 to 5: what is over the year's amount, not more than the taxable income. Lines 8 to 13: the tax on it on top of
    the parents' income. Lines 14 to 18: the rest at the filer's own rate, and never less than the whole at that rate. The
    ``preferential`` income (qualified dividends and long-term gain) is spread evenly, as in the Line 5 Worksheets."""
    net = min(max(0, unearned - over), taxable)
    if not net:
        return own_tax
    shared = min(net, preferential * net // unearned)
    rich = 10_000_000  # any taxable income in the highest bracket of every rate schedule
    on_top = (tax_with_preferential_rates(rich + net, shared, 0, 0, _JOINT, year, knowledge_dir).tax
              - tax_from_taxable_income(rich, _JOINT, year, knowledge_dir).tax)
    rest = tax_with_preferential_rates(taxable - net, preferential - shared, 0, 0, status, year, knowledge_dir).tax
    return max(own_tax, on_top + rest)


# ── the profile ──────────────────────────────────────────────────────────────
def _value(person: Any, field: str) -> Any:
    return getattr(getattr(person, field, None), "value", None)


def _is_child(d: Dependent, year: int) -> bool:
    """A child by age: under 19 at the end of the year (IRC 152(c)(3)(A)(i))."""
    return d.dob is not None and 0 <= year - d.dob.year < 19


def lives_elsewhere(d: Dependent, year: int) -> bool:
    """A child recorded as not living with the filer. A grown person may be the filer's parent, whose home does not matter."""
    return d.lived_with_you is False and _is_child(d, year)


# The ledger's slots in words, for what one reading takes and another does not.
_NAMES = {
    "student_loan_interest_deduction": "student loan interest deduction",
    "education_credits_nonrefundable": "education credit", "aotc_refundable": "education credit",
    "eitc": "earned income credit",
    "ctc_odc_nonrefundable": "credit for your own dependents", "odc_nonrefundable": "credit for your own dependents",
    "actc_refundable": "credit for your own dependents", "ctc_refundable_2021": "credit for your own dependents",
    "dependent_care_credit_nonrefundable": "child care credit", "dependent_care_credit_refundable_2021": "child care credit",
}
_HELD = "The range holds that figure."


def _amounts(result: Any) -> dict[str, int]:
    return {line.slot: line.amount for line in result.lines}


def _lost(more: Any, less: Any, before: str, between: str) -> str:
    """What the return ``more`` takes and ``less`` does not, in one list."""
    names = [f"{before} {name}" for name in dict.fromkeys(
        name for slot, name in _NAMES.items() if slot in _amounts(more) and slot not in _amounts(less))]
    return f" {between} ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


@dataclass(frozen=True)
class FilerView:
    """The people of one estimate. ``income`` is your own snapshot, ``resident`` a resident all year, ``credits`` the
    credits block of the year's pack."""

    profile: Profile
    year: int
    income: Any
    married: bool
    resident: bool
    credits: Any

    @property
    def people(self) -> tuple[Any, Any]:
        household = self.profile.household
        return self.profile.identity, household.spouse if household is not None else None

    @property
    def born(self) -> date | None:
        return _value(self.profile.identity, "dob")

    @property
    def dependents(self) -> list[Dependent]:
        return self.profile.household.dependents if self.profile.household is not None else []

    @property
    def away(self) -> tuple[int, ...]:
        """The places of the children who did not live with you."""
        return tuple(i for i, d in enumerate(self.dependents) if lives_elsewhere(d, self.year))

    @property
    def _eic_children(self) -> list[Dependent]:
        """Those who count for the earned income credit at the point."""
        return [d for d in self.dependents if _is_child(d, self.year) and d.has_ssn and not lives_elsewhere(d, self.year)]

    def facts(self, status: str, *, spouse: bool = False) -> FilerFacts:
        """The point of the estimate, for your return of ``status`` or the spouse's separate one."""
        claimable = _value(self.people[spouse], "claimed_as_dependent") is True and status != _JOINT
        return FilerFacts(claim=CLAIMABLE if claimable else NOBODY, eic_children=0 if spouse else len(self._eic_children))

    @property
    def claim_open(self) -> bool:
        """Not recorded, for a filer young enough to be a parent's qualifying child: under 24 at the end of the year (IRC
        152(c)(3); a birthday on January 1 counts in the new year, Rev. Rul. 2003-72), with no spouse and no children. A
        nonresident is nobody's dependent, but for residents of Canada and Mexico (152(b)(3)(A))."""
        household = self.profile.household
        return (_value(self.profile.identity, "claimed_as_dependent") is None and self.resident and not self.married
                and self.born is not None and self.year - self.born.year < 24
                and not (household is not None and household.dependents)
                and hasattr(self.credits, "dependent_standard_deduction"))

    @property
    def over(self) -> int | None:
        """The income beyond pay above which Form 8615 applies."""
        return (getattr(self.credits, "child_unearned_income", None) or {}).get("over")

    def _taxed_with_the_parents(self, result: Any) -> bool:
        """Form 8615 can apply: under 24, a birthday on January 1 counting in the old year (Instructions for Form 8615)."""
        unearned = _amounts(result)["total_income"] - self.income.wages - self.income.self_employment_net
        return (self.over is not None and unearned > self.over
                and self.born is not None and considered_age(self.born, self.year) < 24)

    def ends(self, status: str, point: Any) -> list[FilerFacts]:
        """The other readings of your return of ``status``, whose result is ``point``: all that the profile leaves open
        answered the worse way, and all of it the better way."""
        facts = self.facts(status)
        worse, better = facts._replace(left_out=self.away), facts
        if status == _JOINT:  # nobody can claim a person on a joint return, but for one filed to get withheld tax back
            if any(_value(p, "claimed_as_dependent") for p in self.people):
                worse = worse._replace(claim=LIMITED)
        else:
            worse = worse._replace(parents_rate=self._taxed_with_the_parents(point))
            if facts.claim == CLAIMABLE or self.claim_open:
                worse = worse._replace(claim=CLAIMED)
            if facts.claim == CLAIMABLE:
                better = better._replace(claim=LIMITED, scholarship=self.income.other_income > 0)
        return [end for end in (worse, better) if end != facts]

    def notes(self, status: str, point: Any, price: Callable[[FilerFacts], Any], say: Callable[[int], str]) -> list[str]:
        """One sentence for each open fact that moves the figure of ``status``. ``price`` is that return on other facts."""
        return [*self._about_you(status, point, price, say), *self._about_the_children(status, point, price, say)]

    def _about_the_children(self, status: str, point: Any, price: Callable, say: Callable[[int], str]) -> list[str]:
        facts, year, notes = self.facts(status), self.year, []
        eic = -_amounts(point).get("eitc", 0)
        if eic and any(d.lived_with_you is None for d in self._eic_children):
            notes.append(f"The earned income credit (${eic:,} here) counts a child only if the child lived with you in the "
                         f"United States for more than half of {year}. That is not recorded (household.dependents, "
                         "lived_with_you).")
        if self.away:
            more = facts._replace(eic_children=facts.eic_children + sum(bool(self.dependents[i].has_ssn) for i in self.away))
            without = price(facts._replace(left_out=self.away)).bottom
            text = [f"A child who did not live with you for more than half of {year} (lived_with_you) brings you no earned "
                    "income credit."] * (price(more).bottom != point.bottom)
            if without != point.bottom:
                text.append("The credit for a child who lived with the other parent is yours only if that parent signs Form "
                            f"8332 for {year} (IRC 152(e)). Without the form the estimate comes to {say(without)}. {_HELD}")
            notes += [" ".join(text)] * bool(text)
        return notes

    def _about_you(self, status: str, point: Any, price: Callable, say: Callable[[int], str]) -> list[str]:
        facts, year = self.facts(status), self.year
        if status == _JOINT:
            who = [name for name, p in zip(("you", "your spouse"), self.people) if _value(p, "claimed_as_dependent")]
            limited = price(facts._replace(claim=LIMITED)).bottom if who else point.bottom
            return [
                f"Somebody could claim {' and '.join(who)} as a dependent. Nobody can once you file a joint return, so the "
                "joint figure takes the full standard deduction. The one exception is a joint return filed only to get "
                "withheld or estimated tax back"
                + (f": the deduction is then limited, and it comes to {say(limited)}. {_HELD}" if limited != point.bottom
                   else ".")] * bool(who)
        notes: list[str] = []
        claimable, other = facts.claim == CLAIMABLE, self.income.other_income
        marketplace = self.income.aca_slcsp > 0 or self.income.aca_aptc > 0
        if claimable:
            free = price(facts._replace(claim=LIMITED))
            if free.bottom != point.bottom:
                notes.append(
                    "Somebody can claim you as a dependent (identity.claimed_as_dependent), so this estimate counts "
                    f"{_lost(free, point, 'no', 'and')}. Only if this person does not have to file a {year} return, and files "
                    "none or files just to get withheld or estimated tax back, does it count: it then comes to "
                    f"{say(free.bottom)}. {_HELD}")
            if marketplace:
                notes.append("Marketplace health insurance: a person whom somebody can claim gets no premium tax credit, so "
                             "none is counted here, and advance payments count as paid back.")
            earned = price(facts._replace(scholarship=True)).bottom if other > 0 else point.bottom
            if earned != point.bottom:
                notes.append(f"If the other income of ${other:,} is a taxable scholarship, your standard deduction is "
                             f"higher: it then comes to {say(earned)}. {_HELD}")
        claimed = price(facts._replace(claim=CLAIMED)) if claimable or self.claim_open else point
        if claimed.bottom != point.bottom:
            full, less = -_amounts(point)["deduction"], -_amounts(claimed)["deduction"]
            lost = _lost(point, claimed, "the", "or")
            notes.append(
                (f"If somebody does claim you as a dependent for {year}, " if claimable else
                 f"Can somebody, a parent for example, claim you as a dependent for {year}? It is not recorded "
                 "(identity.claimed_as_dependent). If so, ")
                + " and ".join([f"your deduction is ${less:,} instead of ${full:,}"] * (less != full)
                               + [f"you cannot take {lost}"] * bool(lost)
                               + ["your Marketplace insurance is settled on that person's return"] * marketplace)
                + f": it then comes to {say(claimed.bottom)}. {_HELD}")
        if self._taxed_with_the_parents(point):
            both = price(facts._replace(claim=CLAIMED if claimed is not point else facts.claim, parents_rate=True)).bottom
            if both != claimed.bottom:
                age = considered_age(self.born, year)
                who = ("everybody under 18" if age < 18 else ("a person of 18" if age == 18 else "a full-time student under 24")
                       + " whose pay did not cover more than half of their support")
                notes.append(
                    f"Form 8615: above ${self.over:,}, your income beyond pay (interest, dividends, gains, a taxable "
                    "scholarship) is taxed at your parents' rate where that is higher than yours. This goes for "
                    f"{who}, with a parent alive at the end of {year}. The point uses your own rate, the least it can be; "
                    f"with parents in the highest bracket{' and somebody claiming you' * (claimed.bottom != point.bottom)} "
                    f"it comes to {say(both)}. {_HELD}")
        return notes
