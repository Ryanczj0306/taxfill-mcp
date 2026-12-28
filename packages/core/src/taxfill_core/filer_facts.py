"""What the profile says about the filer of a return beyond the income, as the estimate reads it.

``estimate_refund`` prices every return through one function, which takes the :class:`FilerFacts` of its filer. A
:class:`FilerView` reads them from the profile, gives the other readings of what the profile leaves open, and says each
in words with its amount.

Somebody else can claim the filer. Being claimable and being claimed do not do the same (read 2026-12-23):

* Claimable: the standard deduction of the worksheet for dependents (IRC 63(c)(5); Instructions for Form 1040 (2025),
  p. 35) and no premium tax credit (IRC 36B(c)(1)(D); Instructions for Form 8962 (2025), Who Can Take the PTC).
* Claimable by a person who has to file: also no dependents of one's own (IRC 152(b)(1); pp. 18-19) and no earned income
  credit without a child (IRC 32(c)(1)(A)(ii)(III); p. 42). With a child of one's own that credit asks something else: whether
  the filer is a qualifying child of another person (32(c)(1)(B); p. 41, Step 3, question 6).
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
from functools import cached_property
from typing import Any, NamedTuple

from taxfill_core.calc import standard_deduction, tax_from_taxable_income, tax_with_preferential_rates
from taxfill_core.compute.household import considered_age
from taxfill_core.estimate_child_elsewhere import settled_note
from taxfill_core.estimate_family import (
    Member,
    apart_with_a_child,
    can_be_a_child,
    family,
    is_housemate,
    kept_home,
    lived_apart,
    untold,
)
from taxfill_core.schemas.profile import Dependent, Profile

__all__ = ["CLAIMABLE", "CLAIMED", "LIMITED", "NOBODY", "FilerFacts", "FilerView", "dependent_deduction", "homes", "idle",
           "net_unearned", "poverty_line_of", "tax_at_the_parents_rate"]

# How far somebody else's claim to the filer reaches; each step holds the one before it.
NOBODY, LIMITED, CLAIMABLE, CLAIMED = range(4)

_JOINT = "married_filing_jointly"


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
    eic_none: bool = False  # the filer counts as somebody else's qualifying child: no earned income credit of their own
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


def _qualifies_for_the_eic(member: Member, year: int, filers: Sequence[date | None]) -> bool | None:
    """A qualifying child of the earned income credit (IRC 32(c)(3)(A), 152(c)), with or without a Social Security number: a
    home with the filer, no other person who claims the child by right, no joint return, and either permanently and totally disabled, or younger than a filer of the return and under 19 or a
    full-time student under 24. None: a person of 19 to 23 for whom the profile leaves that open, one who is no U.S.
    resident and of whom no home with the filer in the United States is recorded, and one who is recorded as a resident of Canada or
    Mexico only: who lived here for more than half of the year is as a rule a U.S. resident (32(c)(3)(C), 7701(b)(3)). Who pays for the child does not matter here
    (IRC 32(c)(3)(A) leaves out 152(c)(1)(D) and 152(e))."""
    d = member.row
    age = _age(d, year)
    if age < 0 or not can_be_a_child(d) or d.lived_with_you is False or member.taken or d.joint_return and age >= 16:
        return False
    here = None if d.only_resident_of_canada_or_mexico else d.lived_with_you or d.is_us_citizen_national_or_resident is not False or None
    if d.permanently_disabled:
        return here
    if age >= 24 or not any(born is None or d.dob > born for born in filers):
        return False
    if age < 19 or d.full_time_student:
        return here
    return None if None in (d.full_time_student, d.permanently_disabled) else False


# Why somebody of the list is no dependent, by the fact that says so.
_WHY_NOT = {
    "can_be_claimed": "somebody else has the claim (can_be_claimed)",
    "joint_return": "a person who files a joint return is no dependent (joint_return, IRC 152(b)(2))",
    "supports_self": "a child who paid for more than half of their own support is no dependent (supports_self, IRC 152(c)(1)(D))",
    "income_under_limit": "their own income was not under the limit (income_under_limit, IRC 152(d)(1)(B))",
    "paid_most_support": "you did not pay for more than half of their support (paid_most_support, IRC 152(d)(1)(C))",
    "multiple_support": "you did not pay for more than half of their support, and no agreement for Form 2120 is recorded (paid_most_support)",
    "relation": "what you pay for a stepchild counts as paid by your spouse, the child's parent (IRC 152(d)(5)(A)(ii))",
    "lived_all_year": "they did not live with you all year and are no relative (lived_all_year, IRC 152(d)(2)(H))",
}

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

    @cached_property
    def members(self) -> list[Member]:
        """Everybody listed: first the dependents, in the order that every place here counts them by."""
        return sorted(family(self.profile, self.year), key=lambda m: not m.dependent)

    @property
    def dependents(self) -> list[Dependent]:
        return [m.row for m in self.members if m.dependent]

    @property
    def listed(self) -> list[Dependent]:
        """The dependents, and after them everybody else of the list: a qualifying child of the earned income credit need not be a
        U.S. citizen, national or resident (IRC 32(c)(3)(A) takes section 152(c), and that test is in 152(b)), nor stay your
        dependent when the other parent has Form 8332."""
        return [m.row for m in self.members]

    @property
    def elsewhere(self) -> tuple[int, ...]:
        """The places of your children who did not live with you."""
        return tuple(i for i, m in enumerate(self.members) if m.dependent and m.seen.elsewhere)

    @property
    def away(self) -> tuple[int, ...]:
        """Those of them of whom nobody recorded whether the other parent signed Form 8332."""
        return tuple(i for i, m in enumerate(self.members) if m.claim_open)

    @property
    def with_the_parent(self) -> tuple[int, ...]:
        """The places of the stepchildren who count on the couple's joint return and not on a separate one of yours."""
        return tuple(i for i, m in enumerate(self.members) if m.counts_with_the_parent)

    @staticmethod
    def _less(facts: FilerFacts, places: Sequence[int]) -> FilerFacts:
        """The same without the dependents at these places too."""
        return facts._replace(left_out=tuple(sorted({*facts.left_out, *places})))

    @property
    def unsupported(self) -> tuple[int, ...]:
        """The places of the relatives and grown children whose income, or your part of whose support, is not recorded."""
        return tuple(i for i, m in enumerate(self.members) if m.income_open and not self._housemate_open(m))

    @staticmethod
    def _housemate_open(m: Member) -> bool:
        """The open fact "household_member" of the estimate takes this person out already."""
        return is_housemate(m.row) and m.row.lived_all_year is None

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
        return view.facts(status)._replace(left_out=self._less(facts, places).left_out, eic_children=facts.eic_children,
                                           unnumbered_child=facts.unnumbered_child, separated=facts.separated)

    @property
    def care_persons(self) -> int | None:
        """Form 2441, where a young child is listed who is no qualifying person: one who lived with the other parent (IRC
        21(e)(5)), or who is no dependent for want of U.S. status (21(b)(1)(A), 152(b)(3)). Then the count of the others who
        can be one: under 13 for a part of the year, disabled, or a relative who may be."""
        year = self.year
        able = [m.row for m in self.members if self._at_home(m)]
        if not any(0 <= _age(d, year) <= 13 and can_be_a_child(d) and not any(d is one for one in able) for d in self.listed):
            return None
        return sum(self._needs_care(m) for m in self.members)

    @staticmethod
    def _at_home(m: Member) -> bool:
        return (m.dependent or m.released_by_you) and m.row.lived_with_you is not False

    def _needs_care(self, m: Member) -> bool:
        """Under 13 for a part of the year, disabled, or a relative who may be."""
        return self._at_home(m) and (
            bool(m.row.permanently_disabled) or _age(m.row, self.year) <= 13 or not can_be_a_child(m.row))

    @property
    def _care_alone(self) -> bool | None:
        """IRC 21(e)(4), Form 2441: a married person's return without the spouse has the child care credit, and the full limit for
        an employer's care benefits, after living apart from the spouse for the last six months of the year in a home that the
        filer paid more than half for and that was also the home of "a qualifying individual". That is anybody whose care brings the
        credit, a grandchild too, and not only an own child as in 7703(b). None: only the cost, or that home, is not recorded."""
        child, kept = apart_with_a_child(self.profile, self.year), kept_home(self.profile, self.year)
        if child is not True and (homes_ := {m.row.lived_with_you for m in self.members if self._needs_care(m)}):
            child = True if True in homes_ else None
        if child is False or kept is False or lived_apart(self.profile) is not True:
            return False
        return True if child and kept else None

    def _care_shared(self, facts: FilerFacts) -> bool:
        """The recorded cost of care was also for a child who does not count, and nobody said how much of it."""
        return 0 < (facts.care_persons or 0) < self.income.dependent_care_persons

    def _qualifies(self, status: str) -> list[bool | None]:
        """For everybody listed: a qualifying child of the earned income credit on your return of ``status``?"""
        filers = [_value(p, "dob") for p in self.people[:2 if status == _JOINT else 1]]
        return [_qualifies_for_the_eic(m, self.year, filers) for m in self.members]

    def _eic(self, status: str, ssns: bool = False) -> list[bool | None]:
        """The same with the Social Security number that raises the credit (IRC 32(c)(3)(D)). ``ssns``: with one for each of
        whom that is not recorded."""
        return [on if (ssns if d.has_ssn is None else d.has_ssn) else False
                for d, on in zip(self.listed, self._qualifies(status))]

    def facts(self, status: str, *, spouse: bool = False, ssns: bool = False, open_too: bool = False) -> FilerFacts:
        """The point of the estimate, for your return of ``status`` or the spouse's separate one. ``ssns`` as in _eic;
        ``open_too``: with everybody for whom _qualifies leaves it open."""
        filers = self.people if status == _JOINT else (self.people[spouse],)
        claim = NOBODY if status == _JOINT else self._claim(self.people[spouse])
        # A couple whose status is open is read as filing jointly, and with one snapshot the separate return is yours alone.
        left_out = () if status == _JOINT or spouse or self.income.spouse is not None else self.with_the_parent
        facts = FilerFacts(claim=claim, left_out=left_out, blind=sum(_value(p, "blind") is True for p in filers),
                           home=poverty_line_of(homes(self.profile, self.year)), care_persons=self.care_persons,
                           immigrant=any(_value(p, "us_person") is False or _value(p, "lpr_start") for p in filers),
                           exempt_pay=0 if spouse else self.exempt_pay,
                           eic_none=status != _JOINT and not spouse and self._somebody_elses_child(claim))
        if spouse or not self.listed:   # the dependents are on your return
            return facts
        counted, at_home = ([on or on is None and open_too for on in found]
                            for found in (self._eic(status, ssns), self._qualifies(status)))
        apart = self.year >= 2021 and lived_apart(self.profile) is True
        return facts._replace(
            eic_children=counted.count(True), unnumbered_child=any(at_home) and not any(counted),
            child_ssns=ssns and any(d.has_ssn is None for d in self.dependents), apart=apart_with_a_child(self.profile, self.year),
            care_alone=(self._care_alone if status == "married_filing_separately" else
                        status == "head_of_household" and self._care_alone is True),
            separated=apart and any(on and d.lived_with_you for d, on in zip(self.listed, at_home)))

    def _somebody_elses_child(self, claim: int) -> bool:
        """You count as another person's qualifying child for the earned income credit. Not recorded: likely where somebody can
        claim you and you are under 24, the oldest a student can be for it (IRC 152(c)(3))."""
        said = _value(self.people[0], "eic_child_of_another")
        if said is None:
            return claim >= CLAIMABLE and (self.born is None or self.year - self.born.year < 24)
        return said and _value(self.people[0], "eic_other_has_to_file") is not False

    @staticmethod
    def _claim(person: Any) -> int:
        """How far somebody else's claim to this person reaches, as recorded."""
        if _value(person, "claimed_as_dependent") is not True:
            return NOBODY
        if _value(person, "claimed_on_another_return"):
            return CLAIMED
        return LIMITED if _value(person, "claimant_has_to_file") is False else CLAIMABLE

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
            left_out=self._less(facts, (*self.away, *self.maybe_foreign, *self.unsupported)).left_out,
            wrong_age="eitc" in _amounts(point) and not facts.has_child(self.year) and (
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
            me, claimed = self.people[0], _value(self.people[0], "claimed_on_another_return")
            if facts.claim in (LIMITED, CLAIMABLE) and claimed is None or self.claim_open:
                worse = worse._replace(claim=CLAIMED)
            if facts.claim == CLAIMABLE:
                better = better._replace(claim=LIMITED if _value(me, "claimant_has_to_file") is None else CLAIMABLE,
                                         scholarship=self.income.other_income > 0)
            better = better._replace(eic_none=facts.eic_none and None not in (
                _value(me, "eic_child_of_another"), _value(me, "eic_other_has_to_file")))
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
        if self.elsewhere:
            without = price(self._less(facts, self.away)).bottom
            text = [f"A child who did not live with you for more than half of {year} (lived_with_you) brings you no earned "
                    "income credit."] * (with_more(sum(bool(self.dependents[i].has_ssn) for i in self.elsewhere)) != point.bottom)
            if without != point.bottom:
                text.append("The credit for a child who lived with the other parent is yours only if that parent signs Form "
                            f"8332 for {year} (IRC 152(e)). Without the form the estimate comes to {say(without)}. {_HELD}")
            notes += [" ".join(text)] * bool(text)
        without = price(self._less(facts, self.unsupported)).bottom
        if without != point.bottom:
            one = len(self.unsupported) == 1
            limit = (getattr(self.credits, "qualifying_relative", None) or {}).get("gross_income_under")
            notes.append(
                f"{'One dependent is' if one else f'{len(self.unsupported)} dependents are'} not your qualifying child, like a parent "
                "or a grown child. Such a person is your dependent only with a taxable income of their own under "
                f"{f'${limit:,}' if limit else 'the limit of the year'}, and if you paid for more than half of their support or have "
                "the others' signatures for Form 2120 (IRC 152(d)). That is not recorded (household.dependents, income_under_limit "
                f"and paid_most_support). If it is not so, the estimate comes to {say(without)}. {_HELD}"
                + " Head of household then needs another qualifying person too." * (status == "head_of_household"))
        without = price(self._with_no_child(facts, status)).bottom
        if without != point.bottom:
            who = "a dependent" if len(self.maybe_no_child) == 1 else f"{len(self.maybe_no_child)} dependents"
            words = " and ".join(dict.fromkeys(f'"{d.relationship}"' for i in self.maybe_no_child if (d := self.dependents[i]).relationship))
            notes.append(
                f"What {who} is to you is not recorded (household.dependents, relationship)"
                + f": {words} does not settle it" * bool(words) + ". This estimate counts a child, "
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
        without = price(self._less(facts, numberless)).bottom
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
        beyond = [on for d, on in zip(self.listed, possible) if d.only_resident_of_canada_or_mexico and on is not False]
        moved = with_more(len(beyond))
        if moved != point.bottom:
            notes.append(
                "The earned income credit counts a child only if the child lived with you in the United States for more than half of "
                f"{year} (IRC 32(c)(3)(C)). For a child recorded as a resident of Canada or Mexico only (household.dependents, "
                "only_resident_of_canada_or_mexico) this estimate counts none. A child who lived here that long is as a rule a U.S. "
                f"resident: then correct the record. With that credit the estimate comes to {say(moved)}. {_HELD}")
        foreign = [on for d, on, may in zip(self.listed, counted, possible)
                   if may is not False and d.is_us_citizen_national_or_resident is False and not d.only_resident_of_canada_or_mexico]
        moved = with_more(len(foreign) - foreign.count(True))
        if eic and any(foreign) or moved != point.bottom:
            notes.append(
                "The earned income credit does not ask whether a child is a U.S. citizen, national or resident. It counts a "
                f"child who lived with you in the United States for more than half of {year} and has a Social Security number "
                "valid for work (IRC 32(c)(3))."
                + (" If both are true of your child (household.dependents, lived_with_you and has_ssn), the estimate comes to "
                   f"{say(moved)}. {_HELD}") * (moved != point.bottom))
        grown = [(d, on) for d, on in zip(self.listed, possible) if _age(d, year) >= 19 and can_be_a_child(d) and (
            not d.only_resident_of_canada_or_mexico) and (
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

    def rulings(self) -> list[str]:
        """What recorded facts decide about the people of the list, each in a sentence."""
        out = [why for m in self.members if not m.dependent and not m.released
               and (why := _WHY_NOT.get(m.seen.why.rpartition(".")[2])) is not None]
        notes = [f"Not counted as your dependent: {'one person' if out.count(why) == 1 else f'{out.count(why)} people'}, because {why}."
                 for why in dict.fromkeys(out)]
        if any(m.released_by_you for m in self.members):
            notes.append(
                "The other parent claims your child by Form 8332 (released_to_other_parent), so the child tax credit is not in this "
                "estimate. Head of household, the earned income credit and the child care credit still go by the child who lived "
                "with you (IRC 152(e)).")
        # "You were the child's custodial parent" (Instructions for Form 2441 (2025), p. 1): no stepparent is.
        if any(m.released and not m.released_by_you for m in self.members):
            notes.append(
                "One parent let the other claim your stepchild by Form 8332 (released_to_other_parent), so the child tax credit is not "
                "in this estimate. Head of household and the earned income credit still go by the child who lived with you. The credit "
                "for care is the parent's alone (IRC 21(e)(5)).")
        if any(m.seen.kept and not m.nobodys for m in self.members):
            notes.append(
                "Somebody else listed your child, but nothing recorded gives them the claim (who_comes_first: neither): without "
                "Form 8332 the child stays on the return of the parent with whom the child lived longer (IRC 152(c)(4)). This "
                "estimate counts the child for you. The IRS can write to both of you about it.")
        filers = [_value(p, "dob") for p in self.people]
        if any(m.nobodys and m.row.can_be_claimed is None and not m.row.released_to_other_parent and m.row.has_ssn is not False
               and _qualifies_for_the_eic(m, self.year, filers) for m in self.members):
            notes.append(
                "A child who is not your dependent can still count for you: the earned income credit asks neither for U.S. citizenship nor "
                "who pays for the child (IRC 32(c)(3)(A)). This estimate counts the child for you wherever the income allows that "
                "credit. If the other parent or a relative comes first (IRC 152(c)(4)), record can_be_claimed false "
                "(household.dependents): the child then brings you nothing.")
        if any(m.nobodys and m.row.can_be_claimed is False and m.row.who_comes_first == "neither" and not m.taken for m in self.members):
            notes.append(
                "Somebody else counted your child, but nothing recorded gives them the right to (who_comes_first: neither). The child "
                "lived with you, so this estimate counts the child for you (IRC 152(c)(4)). The IRS can write to both of you about it.")
        count = len(self.with_the_parent)
        if count and self.income.spouse is None and _value(self.profile.household, "filing_status") is None:
            who, them = ("Your stepchild counts", "the child") if count == 1 else (f"{count} of your stepchildren count", "them")
            notes.append(
                f"{who} here only on a joint return, because your spouse is the parent. A separate return of yours has no credit for {them}: "
                "without a home in common Form 8332 counts only for a parent (IRC 152(c)(1)(B) and (e)), and what you pay for a stepchild "
                "counts as paid by your spouse (IRC 152(d)(5)(A)(ii)).")
        if away := [m for m in self.members if m.dependent and m.relative_at_most and _age(m.row, self.year) < 17
                    and not m.row.only_resident_of_canada_or_mexico]:
            notes.append(settled_note(away, self.year))
        if any(m.dependent and m.seen.shared for m in self.members):
            notes.append(
                "Support shared under Form 2120 brings you the $500 credit for other dependents, and never head of household "
                "(Pub. 501). The signed statements of the others belong to your papers, and the form to the return.")
        if any(m.dependent and is_housemate(m.row) and m.row.can_be_claimed is None and 0 <= _age(m.row, self.year) < 24
               for m in self.members):
            notes.append(
                "A young person in your home who is no relative for this test, like a partner's child, is your dependent only if they are not "
                "the qualifying child of another taxpayer (IRC 152(d)(1)(D)). A parent in the same home counts as one, unless that "
                "parent need not file a return and files none, or only to get withheld tax back. This estimate takes it that nobody "
                "has that claim. If somebody does, record can_be_claimed false (household.dependents).")
        if any(m.dependent and m.row.only_resident_of_canada_or_mexico for m in self.members):
            notes.append(
                "A dependent who is no U.S. citizen, national or resident and only lives in Canada or Mexico brings neither the "
                "child tax credit nor the credit for other dependents (Instructions for Schedule 8812).")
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
        claimable, other = facts.claim in (LIMITED, CLAIMABLE), self.income.other_income
        files, does = (_value(self.people[0], name) for name in ("claimant_has_to_file", "claimed_on_another_return"))
        if facts.claim == CLAIMED:
            notes.append(f"Somebody claims you as a dependent for {year} (identity.claimed_on_another_return). So your standard deduction "
                         "is limited, and the credits for dependents and education, the student loan interest and an earned income "
                         "credit without a child are not yours.")
        child_of = _value(self.people[0], "eic_child_of_another")
        if facts.eic_none:
            alone = price(facts._replace(eic_none=False)).bottom
            if alone != point.bottom and child_of is None:
                notes.append(
                    "With a child of your own the earned income credit does not ask whether somebody can claim you. It asks whether "
                    "you count as another person's child: younger than a parent or relative in whose home you lived for more than "
                    "half of the year, and under 19, a full-time student under 24, or permanently and totally disabled (IRC "
                    "32(c)(1)(B)). That is not recorded (identity.eic_child_of_another), so no such credit is counted. If you do not, "
                    f"the estimate comes to {say(alone)}. {_HELD}")
            elif alone != point.bottom:
                notes.append(
                    "You count as somebody else's child for the earned income credit (identity.eic_child_of_another), so none is counted "
                    "(IRC 32(c)(1)(B))." + (
                        " That does not go for you if this person need not file a return, and files none or files only to get withheld "
                        f"or estimated tax back (identity.eic_other_has_to_file): the estimate then comes to {say(alone)}. {_HELD}"
                    ) * (_value(self.people[0], "eic_other_has_to_file") is None))
        marketplace = self.income.aca_slcsp > 0 or self.income.aca_aptc > 0
        if claimable:
            free = price(facts._replace(claim=LIMITED, eic_none=facts.eic_none and (child_of is not None or bool(files))))
            if free.bottom != point.bottom and files:
                notes.append(
                    "Somebody who has to file can claim you as a dependent (identity.claimed_as_dependent), so this estimate counts "
                    f"{_lost(free, point, 'no', 'and')}.")
            elif free.bottom != point.bottom:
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
        claimed = price(facts._replace(claim=CLAIMED)) if claimable and does is None or self.claim_open else point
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
