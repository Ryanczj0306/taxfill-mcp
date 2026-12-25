"""What the profile says about the filer of a return beyond the income, as the estimate reads it.

``estimate_refund`` prices every return through one function, which takes the :class:`FilerFacts` of its filer. A
:class:`FilerView` reads them from the profile, gives the other readings of what the profile leaves open, and says each
in words with its amount.

Somebody else can claim the filer. Being claimable and being claimed do not do the same (read 2026-12-23):

* Claimable: the standard deduction of the worksheet for dependents (IRC 63(c)(5); Instructions for Form 1040 (2025),
  p. 35) and no premium tax credit (IRC 36B(c)(1)(D); Instructions for Form 8962 (2025), Who Can Take the PTC).
* Claimable by a person who has to file: also no dependents of one's own (IRC 152(b)(1); pp. 18-19) and no earned income
  credit without a child (IRC 32(c)(1)(A)(ii)(III); p. 42).
* Claimed: also no education credit and no student loan interest deduction (IRC 25A(g)(3), 221(c); pp. 115 and 98).

The children. One counts for the earned income credit who lived with the filer for more than half of the year and is under
19, or under 24 and a full-time student, or permanently and totally disabled (IRC 32(c)(3)(A), 152(c)(1)(B), (3); p. 41;
Pub. 596 (2025), p. 11). Married people need a joint return for that credit, but for separated spouses with a child at
home, from 2021 (IRC 32(d)(2)(B); p. 44). The child tax credit and the credit for other dependents go to the parent the child did
not live with only by Form 8332 (IRC 152(e)(2); pp. 20-21).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, NamedTuple

from taxfill_core.calc import standard_deduction, tax_from_taxable_income, tax_with_preferential_rates
from taxfill_core.compute.household import considered_age
from taxfill_core.compute.w2 import same_name
from taxfill_core.schemas.profile import Dependent, Profile

__all__ = ["CLAIMABLE", "CLAIMED", "LIMITED", "NOBODY", "FilerFacts", "FilerView", "can_be_a_child", "dependent_deduction",
           "dependents_of", "homes", "idle", "is_foster_child", "is_housemate", "is_own_child", "lives_elsewhere",
           "makes_a_surviving_spouse", "net_unearned", "poverty_line_of", "tax_at_the_parents_rate"]

# How far somebody else's claim to the filer reaches; each step holds the one before it.
NOBODY, LIMITED, CLAIMABLE, CLAIMED = range(4)

_JOINT = "married_filing_jointly"

# The recorded relationship, one word by itself (same_name takes out spaces and signs). None of these people can be a
# qualifying child (IRC 152(c)(2): a child, a brother or sister, or a descendant of one), so they bring the credit for other
# dependents only. A relative of the first group may live elsewhere (152(d)(2)(C), (D), (F), (G)); the others are dependents
# only as members of the household (152(d)(2)(H)). A word that is not here decides nothing.
_RELATIVES = frozenset(map(same_name, (
    "parent", "mother", "father", "mom", "mum", "dad", "stepparent", "stepmother", "stepfather", "grandparent", "grandmother",
    "grandfather", "grandma", "grandpa", "great-grandparent", "great-grandmother", "great-grandfather", "aunt", "uncle",
    "parent-in-law", "mother-in-law", "father-in-law", "son-in-law", "daughter-in-law", "brother-in-law", "sister-in-law")))
_HOUSEMATES = frozenset(map(same_name, (
    "cousin", "friend", "partner", "unmarried partner", "domestic partner", "life partner", "girlfriend", "boyfriend", "fiance",
    "fiancee", "fiancé", "significant other", "roommate", "housemate", "flatmate", "foster parent")))


# Of those who can be a qualifying child, who is no son or daughter: IRC 7703(b)(1) asks for a child of 152(f)(1).
_KIN = frozenset(map(same_name, (
    "sibling", "brother", "sister", "half-brother", "half-sister", "stepbrother", "stepsister", "nephew", "niece", "grandchild",
    "grandson", "granddaughter", "great-grandchild", "great-grandson", "great-granddaughter")))

# A child for every rule here but one: the qualifying surviving spouse needs "a son, stepson, daughter, or stepdaughter" (IRC
# 2(a)(1)(B)(i); Instructions for Form 1040: "a child or stepchild (not a foster child)").
_FOSTER = frozenset(map(same_name, ("foster", "foster child", "foster son", "foster daughter")))


# Nothing recorded, or a word that leaves open whether it is one of those people.
_UNTOLD = frozenset(("", *map(same_name, ("other", "relative", "other relative"))))


class FilerFacts(NamedTuple):
    """The facts about the filer of ONE return; the defaults say that nothing is known."""

    claim: int = NOBODY
    parents_rate: bool = False  # Form 8615 with parents in the highest bracket
    scholarship: bool = False  # the other income is a taxable scholarship: earned, for the deduction of a dependent
    eic_children: int = 0  # the children who count for the earned income credit
    unnumbered_child: bool = False  # none counts, but one would with a Social Security number
    wrong_age: bool = False  # an age that is not settled is taken as outside the limits of that credit without a child
    no_child: tuple[int, ...] = ()  # the places of those taken as nobody who can be a qualifying child
    left_out: tuple[int, ...] = ()  # the places of the dependents whom this reading does not claim
    separated: bool = False  # apart from the spouse, with a child at home: the earned income credit without a joint return
    blind: int = 0  # the filers of the return who are blind: boxes on line 12d, a higher standard deduction
    spouse_blind: bool | str = False  # the same of a spouse who is no filer of it; the key of an open fact when it is not sure
    tips: int = 0  # cash tips on the W-2s, all taken as qualified tips: a deduction on Schedule 1-A
    child_ssns: bool = False  # every dependent for whom that is not recorded has a Social Security number valid for work
    home: str | None = None  # whose federal poverty line the premium tax credit takes: alaska, hawaii, other; None: no home recorded
    apart: bool | None = False  # a child at home and the spouse not: unmarried wherever section 7703 decides; None: not recorded
    care_alone: bool | None = False  # unmarried for Form 2441 on a separate return; None: open whether the filer paid for the home
    immigrant: bool = False  # recorded as no U.S. citizen: below the poverty line the premium tax credit had an exception
    care_persons: int | None = None  # how many qualifying persons for care the profile leaves; None: it speaks against nobody
    past: str = ""  # a rule of past_years taken as if it applied in full, to see what it can bring
    earned_2019: int = 0  # the same for the choice to use what was earned in 2019
    exempt_pay: int = 0  # what a tax treaty may leave untaxed of the filer's pay, though nobody recorded it (estimate_nra)

    def has_child(self, year: int) -> bool:
        """For the earned income credit a filer with a qualifying child: no limits of age, and an exception for separated
        spouses (IRC 32(c)(1)(A)(i), (d)(2)). From 2021 on also when no child has a Social Security number; the credit is then
        that of somebody without a child (Pub. L. 117-2, sec. 9622(a); Instructions for Form 1040 (2025), p. 41, Step 3)."""
        return self.eic_children > 0 or self.unnumbered_child and year >= 2021


# ── the figures ──────────────────────────────────────────────────────────────
def dependent_deduction(whole: int, status: str, year: int, earned: int, rule: Mapping[str, Any], knowledge_dir=None) -> int:
    """The worksheet for dependents: earned income and a small amount on top, at least a fixed one, at most the status's own
    basic deduction. What age and blindness add to the ``whole`` deduction stays."""
    basic = standard_deduction(status, year, knowledge_dir=knowledge_dir).amount
    return min(basic, max(rule["least"], earned + rule["added_to_earned_income"])) + whole - basic


def net_unearned(taxable: int, unearned: int, over: int) -> int:
    """Form 8615, lines 1 to 5: what is over the year's amount, not more than the taxable income."""
    return min(max(0, unearned - over), taxable)


def tax_at_the_parents_rate(
    own_tax: int, taxable: int, unearned: int, preferential: int, over: int, status: str, year: int, knowledge_dir=None,
) -> int:
    """Form 8615 with parents in the highest bracket: the most that the tax on a young person's return can be.

    Lines 1 to 5: what is over the year's amount, not more than the taxable income. Lines 8 to 13: the tax on it on top of
    the parents' income. Lines 14 to 18: the rest at the filer's own rate, and never less than the whole at that rate. The
    ``preferential`` income (qualified dividends and long-term gain) is spread evenly, as in the Line 5 Worksheets."""
    net = net_unearned(taxable, unearned, over)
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


def _age(d: Dependent, year: int) -> int:
    """The age at the end of the year; -1 when it is not recorded."""
    return year - d.dob.year if d.dob is not None else -1


def is_housemate(d: Dependent) -> bool:
    """A dependent only as a member of the household all year."""
    return same_name(d.relationship or "") in _HOUSEMATES


def can_be_a_child(d: Dependent) -> bool:
    """The recorded relationship allows a qualifying child."""
    return same_name(d.relationship or "") not in _RELATIVES | _HOUSEMATES


def untold(d: Dependent) -> bool:
    """What the person is to the filer is not recorded."""
    return same_name(d.relationship or "") in _UNTOLD


def is_own_child(d: Dependent) -> bool:
    """A son, a daughter, a stepchild or a foster child, as far as the recorded relationship tells (IRC 152(f)(1))."""
    return can_be_a_child(d) and same_name(d.relationship or "") not in _KIN


def is_foster_child(d: Dependent) -> bool:
    return same_name(d.relationship or "") in _FOSTER


def makes_a_surviving_spouse(d: Dependent) -> bool:
    """A son, a daughter or a stepchild, as far as the recorded relationship tells."""
    return is_own_child(d) and not is_foster_child(d)


def dependents_of(profile: Profile) -> list[Dependent]:
    """The people who can be the filer's dependents: nobody who is not a U.S. citizen, national or resident (IRC 152(b)(3);
    who lives in Canada or Mexico can be one, and brings no credit either), and no friend or cousin recorded as living
    elsewhere (152(d)(2)(H)). The one list for every place that names a dependent by its position."""
    return [d for d in (profile.household.dependents if profile.household is not None else [])
            if d.is_us_citizen_national_or_resident is not False and not (is_housemate(d) and d.lived_with_you is False)]


def apart_with_a_child(profile: Profile) -> bool | None:
    """IRC 7703(b), for somebody who is married: a dependent child lived with the filer for more than half of the year, and the
    spouse did not in its last six months. None: one of the two is not recorded."""
    at_home = {d.lived_with_you for d in dependents_of(profile) if is_own_child(d)} - {False}
    apart = _value(profile.household, "spouses_lived_apart_all_year")
    return bool(at_home) and (True if apart and True in at_home else None)


def homes(profile: Profile, year: int) -> set[str]:
    """The states where the filer lived in the year, as recorded."""
    footprint = profile.state_footprint.get(year)
    return {period.state.strip().upper() for period in footprint.lived} if footprint is not None else set()


def poverty_line_of(lived: set[str]) -> str | None:
    """The table of Form 8962. Who moved in the year takes the one "with the higher dollar amounts" (Instructions for Form
    8962, line 4): Alaska's are the highest of every year, Hawaii's come next."""
    return "alaska" if "AK" in lived else "hawaii" if "HI" in lived else "other" if lived else None


def idle(snap: Any) -> bool:
    """No income and nothing to file for. The age and the blindness of that spouse count on the other one's separate return
    (Form 1040 line 12d: "if your spouse had no income, isn't filing a return, and can't be claimed as a dependent"; IRC
    63(f)(1)(B) and (2)(B))."""
    return not any((snap.total_income(), snap.capital_gain_long, snap.capital_gain_short, snap.social_security_benefits,
                    snap.federal_withholding, snap.estimated_payments))


def lives_elsewhere(d: Dependent, year: int) -> bool:
    """A child under 19 recorded as not living with the filer. A grown person may be the filer's parent, whose home does not
    matter."""
    return d.lived_with_you is False and 0 <= _age(d, year) < 19 and can_be_a_child(d)


def _qualifies_for_the_eic(d: Dependent, year: int, filers: Sequence[date | None]) -> bool | None:
    """A qualifying child of the earned income credit (IRC 32(c)(3)(A), 152(c)), with or without a Social Security number: a
    home with the filer, and either permanently and totally disabled, or younger than a filer of the return and under 19 or a
    full-time student under 24. None: a person of 19 to 23 for whom the profile leaves that open, and one who is no U.S.
    resident and of whom no home with the filer in the United States is recorded."""
    age = _age(d, year)
    if age < 0 or not can_be_a_child(d) or d.lived_with_you is False:
        return False
    here = d.lived_with_you or d.is_us_citizen_national_or_resident is not False or None
    if d.permanently_disabled:
        return here
    if age >= 24 or not any(born is None or d.dob > born for born in filers):
        return False
    if age < 19 or d.full_time_student:
        return here
    return None if None in (d.full_time_student, d.permanently_disabled) else False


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
    exempt_pay: int = 0  # FilerFacts.exempt_pay, of you

    @property
    def people(self) -> tuple[Any, Any]:
        household = self.profile.household
        return self.profile.identity, household.spouse if household is not None else None

    @property
    def born(self) -> date | None:
        return _value(self.profile.identity, "dob")

    @property
    def dependents(self) -> list[Dependent]:
        return dependents_of(self.profile)

    @property
    def listed(self) -> list[Dependent]:
        """The dependents, and after them who is none only as neither a U.S. citizen, national nor resident: a qualifying child
        of the earned income credit may be one of them (IRC 32(c)(3)(A) takes section 152(c), and that test is in 152(b))."""
        household = self.profile.household
        return [*self.dependents, *(d for d in (household.dependents if household is not None else [])
                                    if d.is_us_citizen_national_or_resident is False)]

    @property
    def away(self) -> tuple[int, ...]:
        """The places of the children who did not live with you."""
        return tuple(i for i, d in enumerate(self.dependents) if lives_elsewhere(d, self.year))

    @property
    def maybe_no_child(self) -> tuple[int, ...]:
        """The places of the young dependents of whom nobody recorded what they are to you."""
        return tuple(i for i, d in enumerate(self.dependents) if untold(d) and 0 <= _age(d, self.year) < 24)

    def _with_no_child(self, facts: FilerFacts, status: str) -> FilerFacts:
        """The same, and none of maybe_no_child is your child, brother, sister or a descendant of one."""
        if not self.maybe_no_child:
            return facts
        known = [not untold(d) for d in self.listed]
        home = any(on and sure for on, sure in zip(self._qualifies(status), known))
        eic = sum(on is True and sure for on, sure in zip(self._eic(status), known))
        return facts._replace(no_child=self.maybe_no_child, eic_children=eic, unnumbered_child=home and not eic,
                              separated=facts.separated and home)

    @property
    def maybe_foreign(self) -> tuple[int, ...]:
        """The places of the dependents who may be neither a U.S. citizen, national nor resident (IRC 152(b)(3)): it is not
        recorded, and nothing else speaks for it. A Social Security number valid for work does, and so does a home with you for
        more than half of the year, which makes a resident (7701(b)(3)); but a home alone not in the family of somebody recorded as
        no U.S. person, where a child in F-2 or J-2 status is a nonresident for years (7701(b)(5))."""
        visitors = any(_value(p, "us_person") is False for p in self.people)
        return tuple(i for i, d in enumerate(self.dependents) if d.is_us_citizen_national_or_resident is None
                     and not d.has_ssn and (visitors or not d.lived_with_you))

    @property
    def counted_here(self) -> tuple[int, ...]:
        """The places of the other dependents of whom it is not recorded: a number or a home speaks for them, so they count."""
        return tuple(i for i, d in enumerate(self.dependents)
                     if d.is_us_citizen_national_or_resident is None and i not in self.maybe_foreign)

    def _as_foreign(self, status: str, places: tuple[int, ...]) -> FilerFacts:
        """The point of ``status`` if the dependents at these places are neither U.S. citizens, nationals nor residents: no
        dependents, and no children for the rules that ask for one. The earned income credit asks no such status and stays."""
        household, facts = self.profile.household, self.facts(status)
        if not places:
            return facts
        them = [self.dependents[i] for i in places]
        listed = [d.model_copy(update={"is_us_citizen_national_or_resident": False}) if any(d is one for one in them) else d
                  for d in household.dependents]
        view = replace(self, profile=self.profile.model_copy(update={
            "household": household.model_copy(update={"dependents": listed})}))
        return view.facts(status)._replace(left_out=places, eic_children=facts.eic_children,
                                           unnumbered_child=facts.unnumbered_child, separated=facts.separated)

    @property
    def care_persons(self) -> int | None:
        """Form 2441, where a young child is listed who is no qualifying person: one who lived with the other parent (IRC
        21(e)(5)), or who is no dependent for want of U.S. status (21(b)(1)(A), 152(b)(3)). Then the count of the others who
        can be one: under 13 for a part of the year, disabled, or a relative who may be."""
        household, year = self.profile.household, self.year
        if not any(0 <= _age(d, year) <= 13 and can_be_a_child(d) and False in (d.lived_with_you, d.is_us_citizen_national_or_resident)
                   for d in (household.dependents if household is not None else [])):
            return None
        return sum(d.lived_with_you is not False and (bool(d.permanently_disabled) or _age(d, year) <= 13 or not can_be_a_child(d))
                   for d in self.dependents)

    @property
    def _care_alone(self) -> bool | None:
        """IRC 21(e)(4), Form 2441: a married person's separate return has the child care credit, and the full limit for an
        employer's care benefits, after living apart from the spouse for the last six months of the year with a child in a home
        that the filer paid more than half for. None: only the last of it, or the child's home, is not recorded."""
        household = self.profile.household
        child, kept = apart_with_a_child(self.profile), _value(household, "hoh_qualifying_person")
        if child is False or kept is False or _value(household, "spouses_lived_apart_all_year") is not True:
            return False
        return True if child and kept else None

    def _care_shared(self, facts: FilerFacts) -> bool:
        """The recorded cost of care was also for a child who does not count, and nobody said how much of it."""
        return 0 < (facts.care_persons or 0) < self.income.dependent_care_persons

    def _qualifies(self, status: str) -> list[bool | None]:
        """For everybody listed: a qualifying child of the earned income credit on your return of ``status``?"""
        filers = [_value(p, "dob") for p in self.people[:2 if status == _JOINT else 1]]
        return [_qualifies_for_the_eic(d, self.year, filers) for d in self.listed]

    def _eic(self, status: str, ssns: bool = False) -> list[bool | None]:
        """The same with the Social Security number that raises the credit (IRC 32(c)(3)(D)). ``ssns``: with one for each of
        whom that is not recorded."""
        return [on if (ssns if d.has_ssn is None else d.has_ssn) else False
                for d, on in zip(self.listed, self._qualifies(status))]

    def facts(self, status: str, *, spouse: bool = False, ssns: bool = False, open_too: bool = False) -> FilerFacts:
        """The point of the estimate, for your return of ``status`` or the spouse's separate one. ``ssns`` as in _eic;
        ``open_too``: with everybody for whom _qualifies leaves it open."""
        filers = self.people if status == _JOINT else (self.people[spouse],)
        claimable = _value(self.people[spouse], "claimed_as_dependent") is True and status != _JOINT
        facts = FilerFacts(claim=CLAIMABLE if claimable else NOBODY, blind=sum(_value(p, "blind") is True for p in filers),
                           home=poverty_line_of(homes(self.profile, self.year)), care_persons=self.care_persons,
                           immigrant=any(_value(p, "us_person") is False or _value(p, "lpr_start") for p in filers),
                           exempt_pay=0 if spouse else self.exempt_pay)
        if spouse or not self.listed:   # the dependents are on your return
            return facts
        counted, at_home = ([on or on is None and open_too for on in found]
                            for found in (self._eic(status, ssns), self._qualifies(status)))
        apart = self.year >= 2021 and _value(self.profile.household, "spouses_lived_apart_all_year") is True
        return facts._replace(
            eic_children=counted.count(True), unnumbered_child=any(at_home) and not any(counted),
            child_ssns=ssns and any(d.has_ssn is None for d in self.dependents), apart=apart_with_a_child(self.profile),
            care_alone=status == "married_filing_separately" and self._care_alone,
            separated=apart and any(on and d.lived_with_you for d, on in zip(self.listed, at_home)))

    def _tips(self, status: str) -> int:
        """The cash tips on the W-2s of your return of ``status`` that may be deductible, and of which nobody has said so:
        a person who is known to have no Social Security number cannot (IRC 224(e))."""
        own, spouse = self.income, self.income.spouse
        if status == _JOINT and spouse is None:  # one snapshot for the couple
            return 0 if own.education_ssn_taxpayer is own.education_ssn_spouse is False else own.unjudged_tips(self.year)
        filers = (own, spouse) if status == _JOINT else (own,)
        return sum(p.unjudged_tips(self.year) for p in filers if p.education_ssn_taxpayer is not False)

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
        return self._unearned_over(result) and self.born is not None and considered_age(self.born, self.year) < 24

    def _unearned_over(self, result: Any) -> bool:
        unearned = (_amounts(result)["total_income"] - self.income.wages - self.income.self_employment_net
                    - result.care[0].taxed)
        return self.over is not None and unearned > self.over

    def ends(self, status: str, point: Any) -> list[FilerFacts]:
        """The other readings of your return of ``status``, whose result is ``point``: all that the profile leaves open
        answered the worse way, and all of it the better way. (Spouses who lived apart are left to separated_note.)"""
        facts = self.facts(status)
        worse = self._as_foreign(status, self.maybe_foreign)._replace(
            left_out=(*self.away, *self.maybe_foreign), wrong_age="eitc" in _amounts(point) and not facts.has_child(self.year) and (
            self.year == 2021 or any(_value(p, "dob") is None for p in self.people[:2 if status == _JOINT else 1])))
        worse = self._with_no_child(worse, status)
        if self._care_shared(facts):
            worse = worse._replace(care_persons=0)
        better = self.facts(status, ssns=True, open_too=True)._replace(tips=self._tips(status))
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

    @staticmethod
    def opens(note: str) -> bool:
        """The sentence is about a fact that can still move the result."""
        return _HELD in note or "can go down to" in note

    def notes(self, status: str, point: Any, price: Callable[[FilerFacts], Any], say: Callable[[int], str]) -> list[str]:
        """One sentence for each open fact that moves the figure of ``status``. ``price`` is that return on other facts."""
        return [*self._about_you(status, point, price, say), *self._about_the_children(status, point, price, say)]

    def blind_note(self, status: str, point: Any, price: Callable[[FilerFacts], Any], say: Callable[[int], str]) -> list[str]:
        """What blindness would bring where itemized deductions were entered and nobody recorded it."""
        facts = self.facts(status)
        names = ("you are", "identity.blind"), ("your spouse is", "household.spouse.blind")
        open_ = [name for name, p in zip(names, self.people[:2 if status == _JOINT else 1]) if p is not None and _value(p, "blind") is None]
        moved = price(facts._replace(blind=facts.blind + len(open_))).bottom if open_ else point.bottom
        if moved == point.bottom:
            return []
        who = "you and your spouse are both" if len(open_) == 2 else open_[0][0]
        return [f"Blindness raises the standard deduction, and it is not recorded ({', '.join(field for _, field in open_)}). If {who} "
                f"blind, the estimate comes to {say(moved)}."]

    def _about_the_children(self, status: str, point: Any, price: Callable, say: Callable[[int], str]) -> list[str]:
        facts, year, notes = self.facts(status), self.year, []
        counted, eic = self._eic(status), -_amounts(point).get("eitc", 0)
        separated = self.facts(status, ssns=True, open_too=True).separated

        def with_more(n: int) -> int:
            return price(facts._replace(eic_children=facts.eic_children + n, separated=separated)).bottom if n else point.bottom

        if eic and any(on and d.lived_with_you is None for d, on in zip(self.listed, counted)):
            notes.append(f"The earned income credit (${eic:,} here) counts a child only if the child lived with you in the "
                         f"United States for more than half of {year}. That is not recorded (household.dependents, "
                         "lived_with_you).")
        if eic and not facts.eic_children and facts.has_child(year) and (
                price(facts._replace(unnumbered_child=False, separated=False)).bottom != point.bottom):
            known = any(on and d.lived_with_you for d, on in zip(self.listed, self._qualifies(status)))
            apart = self.married and status != _JOINT
            notes.append(f"The earned income credit (${eic:,} here) is the small one for people without a child, because no "
                         "Social Security number valid for work is recorded for your child. You get it "
                         f"{'without a joint return' if apart else 'at any age'} only because the child lived with you for more "
                         f"than half of {year}{' and your spouse did not live with you' * apart} (IRC "
                         f"{'32(d)(2)(B)' if apart else '32(c)(1)(A)(i)'})."
                         + " Where the child lived is not recorded (household.dependents, lived_with_you)." * (not known))
        if self.away:
            without = price(facts._replace(left_out=self.away)).bottom
            text = [f"A child who did not live with you for more than half of {year} (lived_with_you) brings you no earned "
                    "income credit."] * (with_more(sum(bool(self.dependents[i].has_ssn) for i in self.away)) != point.bottom)
            if without != point.bottom:
                text.append("The credit for a child who lived with the other parent is yours only if that parent signs Form "
                            f"8332 for {year} (IRC 152(e)). Without the form the estimate comes to {say(without)}. {_HELD}")
            notes += [" ".join(text)] * bool(text)
        without = price(self._with_no_child(facts, status)).bottom
        if without != point.bottom:
            who = "a dependent" if len(self.maybe_no_child) == 1 else f"{len(self.maybe_no_child)} dependents"
            notes.append(
                f"What {who} is to you is not recorded (household.dependents, relationship). This estimate counts a child, "
                "stepchild, foster child, brother, sister or a descendant of one. Anybody else brings no child tax credit and no "
                f"earned income credit (IRC 152(c)(2)). Then the estimate comes to {say(without)}. {_HELD}"
                .replace("dependents is to", "dependents are to"))
        without = price(self._as_foreign(status, self.maybe_foreign)).bottom
        if without != point.bottom:
            who = "a dependent" if len(self.maybe_foreign) == 1 else f"{len(self.maybe_foreign)} dependents"
            notes.append(
                "Somebody who is neither a U.S. citizen, national nor resident, a parent or a child who lives abroad for example, "
                f"brings you no credit (IRC 152(b)(3)). For {who} that is not recorded (household.dependents, "
                f"is_us_citizen_national_or_resident). If it is so, the estimate comes to {say(without)}. {_HELD}")
        without = price(self._as_foreign(status, self.counted_here)).bottom
        if without != point.bottom:
            here = [self.dependents[i] for i in self.counted_here]
            one = len(here) == 1
            why = " or ".join(["a Social Security number valid for work"] * any(d.has_ssn for d in here)
                              + ["a home with you for more than half of the year"] * any(not d.has_ssn for d in here))
            notes.append(
                f"This estimate counts {'a dependent' if one else f'{len(here)} dependents'} as {'a ' * one}U.S. citizen{'s' * (not one)}, "
                f"national{'s' * (not one)} or resident{'s' * (not one)}, because {why} is recorded. Whether it is so is not "
                f"(household.dependents, is_us_citizen_national_or_resident). If not, {'that person brings' if one else 'they bring'} "
                f"no credit for dependents (IRC 152(b)(3)), and the estimate can go down to {say(without)}.")
        numberless = tuple(i for i, d in enumerate(self.dependents) if d.has_ssn is False)
        without = price(facts._replace(left_out=numberless)).bottom
        if without != point.bottom:
            one = len(numberless) == 1
            notes.append(
                f"{'One dependent is' if one else f'{len(numberless)} dependents are'} recorded without a Social Security number. The "
                f"credit for {'that person' if one else 'them'} counts only with another taxpayer number, an ITIN or ATIN, that was "
                f"issued or applied for by the due date of your {year} return, extensions included (Instructions for Form 1040, "
                f"Who Qualifies as Your Dependent). Without one the estimate comes to {say(without)}.")
        shared = self._care_shared(facts)
        without_care = price(facts._replace(care_persons=0 if shared else None)).bottom
        if facts.care_persons is not None and without_care != point.bottom:
            notes.append(
                f"The cost of care counts only for a child under 13 who lived with you for more than half of {year} and is a U.S. "
                "citizen, national or resident, or for a disabled person in your home (IRC 21(b)(1) and (e)(5)). "
                + ("Not everybody for whom you entered a cost is such a person. The estimate counts the cost as if it was for the "
                   "others: enter only what you paid for them (dependent_care_expenses, dependent_care_persons). Without any it "
                   f"comes to {say(without_care)}. {_HELD}" if shared else
                   "Nobody recorded here is such a person, so this estimate has no child and dependent care credit"
                   + ", and what an employer paid for care (W-2 box 10) is taxed" * any(c.taxed for c in point.care) + "."))
        possible = self._eic(status, ssns=True)
        foreign = [on for d, on, may in zip(self.listed, counted, possible)
                   if may is not False and d.is_us_citizen_national_or_resident is False]
        moved = with_more(len(foreign) - foreign.count(True))
        if eic and any(foreign) or moved != point.bottom:
            notes.append(
                "The earned income credit does not ask whether a child is a U.S. citizen, national or resident. It counts a "
                f"child who lived with you in the United States for more than half of {year} and has a Social Security number "
                "valid for work (IRC 32(c)(3))."
                + (" If both are true of your child (household.dependents, lived_with_you and has_ssn), the estimate comes to "
                   f"{say(moved)}. {_HELD}") * (moved != point.bottom))
        grown = [(d, on) for d, on in zip(self.listed, possible) if _age(d, year) >= 19 and can_be_a_child(d) and (
            on is None or on is False and (
                d.permanently_disabled is None and d.has_ssn is not False and d.lived_with_you is not False))]
        if grown and with_more(len(grown)) != point.bottom:
            open_ = sum(on is None for _, on in grown)
            moved = with_more(open_)
            recorded = any(on and _age(d, year) >= 19 for d, on in zip(self.listed, counted))
            ssn_open = any(d.has_ssn is None for d, _ in grown)
            whose = "dependent" if open_ == 1 else f"{open_} dependents"
            notes.append(
                "For the earned income credit this estimate counts children under 19 only"
                + ", and older ones recorded as students or as disabled" * recorded
                + ". A dependent child, stepchild, foster child, brother, sister or a descendant of one counts too when "
                f"younger than you{' or your spouse' * (status == _JOINT)}, under 24 and a full-time student in five months "
                "of the year, or permanently and totally disabled at any age (IRC 32(c)(3), 152(c)(3))"
                + ", with a Social Security number valid for work" * ssn_open + ". If that goes for "
                + (f"your {whose} of 19 to 23 (household.dependents, full_time_student or permanently_disabled"
                   f"{', and has_ssn' * ssn_open}), the estimate comes to {say(moved)}. {_HELD}" if moved != point.bottom else
                   "one of your dependents, the credit is larger than here."))
        return notes

    def separated(self, priced: Mapping[str, Any], price: Callable[[str, FilerFacts], Any]) -> dict[str, int]:
        """The result of each separate or head-of-household return of a married filer with the earned income credit that it
        has only when the spouses lived apart, where that is open."""
        apart = {}
        for status, point in priced.items():
            facts, counted = self.facts(status), self._eic(status)
            children = len(counted) - counted.count(False)
            if (self.year >= 2021 and self.married and status != _JOINT and (children or facts.unnumbered_child)
                    and not self.facts(status, ssns=True, open_too=True).separated):
                bottom = price(status, facts._replace(separated=True, eic_children=children)).bottom
                if bottom != point.bottom:
                    apart[status] = bottom
        return apart

    def separated_note(self, bottoms: Mapping[str, int], say: Callable[[int], str]) -> list[str]:
        """What ``separated`` found, in words."""
        apart, year = {status.replace("_", "-"): say(bottom) for status, bottom in bottoms.items()}, self.year
        several = len(apart) > 1
        return [
            f"The earned income credit is not counted on the {' and '.join(apart)} {'returns' if several else 'return'} here. "
            "The exception for separated spouses with a child (IRC 32(d)(2)(B), from tax year 2021): the child lived with you "
            f"for more than half of {year}, and you lived apart from your spouse for its last six months, or have a separation "
            f"decree or written agreement and did not live together at the end of {year}. If that goes for you "
            "(household.spouses_lived_apart_all_year and the child's lived_with_you), the estimate comes to "
            + " and to ".join(figure + f" ({status})" * several for status, figure in apart.items()) + "."] * bool(apart)

    def tips_note(
        self, priced: Mapping[str, Any], price: Callable[[str, FilerFacts], Any], say: Callable[[int], str],
    ) -> list[str]:
        """The cash tips on the W-2s that the estimate does not deduct, because the form does not say whether they qualify."""
        tips = {status: self._tips(status) for status in priced}
        bottoms = {status: price(status, self.facts(status)._replace(tips=n)).bottom for status, n in tips.items() if n}
        moved = {status: say(bottom) for status, bottom in bottoms.items() if bottom != priced[status].bottom}
        if not moved and not (bottoms and self.married and _JOINT not in priced):
            return []
        shown, coded = max(tips.values()), self.year > 2025
        return [
            f"Your W-2 shows ${shown:,} of cash tips ({'box 12, code TP' if coded else 'box 7'}). This estimate deducts none "
            "of them, because the form does not say whether they qualify (Schedule 1-A, IRC 224, 2025 to 2028). Tips do when "
            "customers gave them freely, not as an automatic service charge, in an occupation on the IRS list "
            f"(IRS.gov/TippedOccupations{'; box 14b shows its code, and 000 one that is not on the list' * coded}), and the "
            "person who got them has a Social Security number valid for work; a married couple has to file a joint return. "
            "Enter what qualifies as income.qualified_tips, 0 if nothing does."
            + (" If all of it does, the estimate comes to " + " and to ".join(
                figure + f" ({status.replace('_', '-')})" * (len(priced) > 1) for status, figure in moved.items())
               + f". {_HELD}") * bool(moved)]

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
                 "(identity.claimed_as_dependent). If somebody does, ")
                + " and ".join([f"your deduction is ${less:,} instead of ${full:,}"] * (less != full)
                               + [f"you cannot take {lost}"] * bool(lost)
                               + ["your Marketplace insurance is settled on that person's return"] * marketplace)
                + f": it then comes to {say(claimed.bottom)}. {_HELD}")
        if (self.born is None and _value(self.profile.identity, "claimed_as_dependent") is None and self.resident
                and not self.married and not self.listed and hasattr(self.credits, "dependent_standard_deduction")):
            least = price(facts._replace(claim=CLAIMED, parents_rate=self._unearned_over(point))).bottom
            if least != point.bottom:
                notes.append(
                    "Your date of birth is not recorded, nor whether somebody can claim you as a dependent (identity.dob, "
                    "identity.claimed_as_dependent). This estimate takes it that nobody can. If a parent can claim you, which is "
                    f"usual only under 24, the estimate can go down to {say(least)}.")
        if self._taxed_with_the_parents(point) and self.year == 2019:
            trust = price(facts._replace(claim=CLAIMED if claimed is not point else facts.claim, parents_rate=True)).bottom
            if trust != claimed.bottom:
                notes.append(
                    f"Form 8615: for {year}, income beyond pay (interest, dividends, gains, a taxable scholarship) above "
                    f"${self.over:,} is taxed at the rates for estates and trusts, up to 37%. This goes for everybody under 18, for "
                    "a person of 18 and for a full-time student under 24 whose pay did not cover more than half of their support, "
                    f"with a parent alive at the end of the year. Then it comes to {say(trust)}. You can choose your parents' "
                    f"rate instead where that is lower. The point uses your own rate, the least it can be. {_HELD}")
        elif self._taxed_with_the_parents(point):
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
