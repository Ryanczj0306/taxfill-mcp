"""Early bottom-line estimator — dev plan sections 2 (step 3) and 12 (UX).

``estimate_refund(profile, year, income)`` puts a preliminary refund/owed RANGE
on the table as soon as the first income document is confirmed, with its
composition, the assumptions behind it, and what would tighten it. It is built
on the SAME deterministic ``calc`` engine as the final return (never model
arithmetic) and every result is labeled ESTIMATE.

Honesty rules baked in (UX principle 1; eval scenario (j)):
- a RANGE, never fake point precision — the width comes from what is still
  unconfirmed (most importantly the filing status), computed by running calc
  under each plausible assumption;
- credits are ESTIMATED whenever their inputs are present (CTC/ODC, EITC,
  AOTC, the dependent-care credit, premium tax credit, excess-SS
  withholding), with every approximation disclosed as an assumption — never
  silently omitted and never silently invented;
- qualified dividends / net capital gain use the preferential-rate worksheet
  (``calc.tax_with_preferential_rates``) whenever such income is present — for
  RESIDENTS only: a nonresident's dividends, interest and gains are taxed apart
  at the flat rates of Schedule NEC (``estimate_nra``);
- a nonresident's US bank-deposit interest is EXCLUDED when the snapshot
  characterizes it (``bank_deposit_interest``, IRC 871(i)(2)(A) — N-8, P-013):
  the amount excluded and the statute are disclosed, interest entered without
  that character is taxed at the flat rate and left out at the high end, and
  on a joint return (which a nonresident reaches only through the §6013(g)/(h)
  election) the exclusion is switched OFF, because the election — not the
  marriage — makes the payee a resident;
- the §6013(g)/(h) election is RESIDENCY, applied before any rule runs
  (P-018): recorded as ``residency_facts.section_6013_election`` on a household
  married for the year (the year of a spouse's death included), or read from
  a confirmed joint status of a filer whose own residency is nonresident — a
  joint return that exists only under the election — it makes both spouses
  "residents for your entire tax year" (Pub 519 ch. 1), so the standard
  deduction, the preferential rates and NIIT apply and the deposit exclusion
  is off on a joint AND a separate status, while FICA keeps following the
  day-count answer (IRC 6013(g)(1) reaches chapters 1 and 24 only). Its texts
  quote IRC 6013(g) or 6013(h) — two choices with different statements,
  durations and NIIT defaults — whichever the facts point to. It is NOT
  applied onto a status with no spouse, nor when the recorded facts show
  neither spouse a U.S. citizen or resident (IRC 6013(g)(3)); a recorded
  DECLINE drops married-filing-jointly for a couple with a nonresident in it,
  and a joint status those facts rule out is priced married-filing-separately
  with the contradiction named first;
- each spouse's separate (two-return MFS) return follows that spouse's OWN
  classification (P-018), never the taxpayer's: a US-citizen spouse's Form
  1040 gets the standard deduction (unless the couple itemizes — IRC
  63(c)(6)(A); both methods are priced) and the preferential rates; a
  nonresident spouse's Form 1040-NR gets no standard deduction and the flat
  rates of Schedule NEC on investment income; a spouse of unknown residency is
  priced both ways in the range.

The profile supplies the qualitative picture (filing status, dependents, which
documents are still missing); ``income`` supplies the confirmed dollar amounts
from extracted-and-confirmed documents (the profile schema holds an inventory,
not amounts).
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from functools import cache, partial
from itertools import combinations
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PrivateAttr, model_validator

from taxfill_core import dual_status, estimate_child_elsewhere, estimate_stepparent, past_years, residency, residency_profile
from taxfill_core.benefit_status import BenefitStatus, benefit_answer, benefit_people, benefit_view, refunded_part
from taxfill_core.calc import (
    FICA_STATUS_CHANGE,
    fica_principal_status,
    fica_status_change,
    additional_medicare_tax,
    dependent_care_credit,
    education_credits,
    excess_ss,
    irs_round,
    niit,
    ptc_annual,
    schedule_1a_deductions,
    se_tax,
    standard_deduction,
    student_loan_interest_deduction,
    tax_from_taxable_income,
    tax_with_preferential_rates,
    taxable_social_security,
    treaty_benefit,
)
from taxfill_core.compute.deductions import tentative_minimum_tax
from taxfill_core.compute.w2 import same_name
from taxfill_core.estimate_nra import (
    FLAT_TAX_SOURCE,
    Reading,
    benefits_note,
    country_name,
    departure_note,
    departure_readings,
    dependents_note,
    dependents_rule,
    dividends_before_arrival,
    exempt_pay,
    exempt_pay_notes,
    flat_rate_part,
    investment_notes,
    nonresident_readings,
    nonresidents_by_end,
    resident_readings,
    self_employment_notes,
    single_while_married,
    split_year_dividends_note,
    student_from_india,
    teachers_exemption_note,
    untold_exempt_pay,
)
from taxfill_core.estimate_family import (
    apart_with_a_child,
    can_be_a_child,
    counted_birth,
    death_year,
    family,
    is_foster_child,
    is_housemate,
    is_own_child,
    kept_home,
    lived_apart,
    opens_head,
    spouses_home,
)
from taxfill_core.filer_facts import (
    CLAIMABLE,
    CLAIMED,
    NOBODY,
    FilerFacts,
    FilerView,
    dependent_deduction,
    homes,
    idle,
    net_unearned,
    poverty_line_of,
    tax_at_the_parents_rate,
)
from taxfill_core.knowledge import (
    Citation,
    form_line,
    load_knowledge,
    load_treaty,
    provisional_marker,
)
from taxfill_core.schedule_a import salt_limit
from taxfill_core.schemas.profile import Answer, Profile, Provenance, ResidencyFacts, Spouse

__all__ = [
    "IncomeSnapshot",
    "CompositionLine",
    "BottomLineResult",
    "DeltaLine",
    "MissingBlock",
    "StatusComparison",
    "ItemizingComparison",
    "Roadmap",
    "RefundEstimate",
    "estimate_refund",
    "form5329_lines",
    "safe_harbor_inputs_from_estimate",
]

_LABEL = "ESTIMATE"
# The forward-looking sibling (H4): a bottom line computed on a PROVISIONAL
# (planning-only) pack is labeled PROJECTION, never ESTIMATE. ESTIMATE means
# "partial data for a CLOSED year — this converges to the filed number";
# PROJECTION means "a future year whose forms do not exist — this can never
# converge to a filed number, and fill/verify refuse the year outright".
_PROJECTION_LABEL = "PROJECTION"


class _Dep(NamedTuple):
    """One dependent, as the credits see them."""

    age: int | None  # at December 31, None without a date of birth, below zero when born after the year
    ssn: bool | None  # a Social Security number valid for work
    child: bool = True  # False: the recorded relationship cannot make a qualifying child
    housemate: bool = False  # a dependent only as a member of the household all year, and that is not recorded
    credit: bool = True  # False: a dependent only by living in Canada or Mexico, who brings no credit


# The IncomeSnapshot fields its validator checks against each other (JF1b.6): a subset and
# its parent (qualified_dividends of dividends; bank_deposit_interest of interest, and
# bank_deposit_interest_nonresident_period of bank_deposit_interest), and the dependent-care
# expenses that need a qualifying person. A change to one member alone can leave an
# intermediate snapshot invalid, so compare_scenarios' input walk applies the overridden
# members of a group together, as ONE step. Keep this beside _check_internal_consistency:
# test_compare_scenarios fails for a validator whose fields are not grouped here.
INCOME_LINKED_FIELDS: tuple[frozenset[str], ...] = (
    frozenset({"interest", "bank_deposit_interest", "bank_deposit_interest_nonresident_period"}),
    frozenset({"dividends", "qualified_dividends"}),
    frozenset({"dependent_care_expenses", "dependent_care_persons"}),
    frozenset({"medicare_wages", "medicare_tax_withheld"}),  # box 6 needs box 5 (JF3)
    frozenset({"treaty_exempt_income", "treaty_exempt_on_1042s"}),
)


class RetirementDistribution(BaseModel):
    """One Form 1099-R as read (JR3a): the estimator decides its taxable amount from the box 7 codes.

    Instructions for Forms 1099-R and 5498 (2026): a recharacterization carries "-0- (zero) in box 2a" with code
    N or R; a direct rollover is code G (box 2a -0- except a Roth-bound rollover of pre-tax money); code Q is a
    qualified Roth distribution; code P marks an excess contribution "taxable in" the PRIOR year. A traditional
    IRA's box 2a is the GROSS amount with box 2b 'Taxable amount not determined' checked, so an IRA with basis
    needs its own taxable figure (calc op ira_pro_rata) in ``taxable_override``."""

    model_config = ConfigDict(extra="forbid")

    gross: int = Field(ge=0, description="Box 1 — gross distribution.")
    taxable_amount: int | None = Field(default=None, ge=0, description="Box 2a — taxable amount; None when blank.")
    taxable_not_determined: bool = Field(default=False, description="Box 2b, 'Taxable amount not determined'.")
    total_distribution: bool = Field(default=False, description="Box 2b, 'Total distribution'.")
    codes: str = Field(default="", description="Box 7 (7a from 2026) distribution code(s), e.g. '7', 'G', '1B', 'JP'.")
    ira_sep_simple: bool = Field(default=False, description="Box 7 (7b from 2026) IRA/SEP/SIMPLE checkbox.")
    rolled_over: int = Field(
        default=0, ge=0,
        description="The recipient's disposition: what they rolled over within 60 days (not on the form).",
    )
    taxable_override: int | None = Field(
        default=None, ge=0,
        description="The recipient's own taxable figure (e.g. calc op ira_pro_rata's for an IRA with basis); wins "
                    "over box 2a.",
    )
    early_exception_amount: int = Field(
        default=0, ge=0, description="The part that meets an IRC 72(t)(2) exception (the additional tax: JR3c).",
    )
    federal_withholding: int = Field(
        default=0, ge=0,
        description="Box 4 — informational only: include it in the snapshot's federal_withholding as well.",
    )
    converted_to_roth: bool = Field(
        default=False,
        description="JR3b: this traditional/SEP/SIMPLE IRA distribution was converted to a Roth IRA (Form 8606 line "
                    "8), not kept (line 7).",
    )
    label: str = Field(default="", description="Which 1099-R (payer / account), for the assumptions.")


class IraPoolFacts(BaseModel):
    """One person's traditional/SEP/SIMPLE IRA pool for Form 8606 Part I (JR3b). IRC 408(d)(2) treats all of a
    person's such IRAs as one contract, and Form 8606 is filed per person, so a spouse's pool never merges."""

    model_config = ConfigDict(extra="forbid")

    basis_carryforward: int = Field(
        ge=0, description="Form 8606 line 2: nondeductible basis from earlier years. 0 is the explicit no-basis answer.",
    )
    nondeductible_contributions_this_year: int = Field(default=0, ge=0, description="Form 8606 line 1.")
    contributions_made_after_year_end: int = Field(
        default=0, ge=0, description="Form 8606 line 4: the part of line 1 made January 1 - April 15 of the next year.",
    )
    dec31_total_value: int | None = Field(
        default=None, ge=0,
        description="Form 8606 line 6: the December 31 value of ALL the person's traditional/SEP/SIMPLE IRAs "
                    "(extract.dec31_total_value_from_statements sums the year-end statements). Needed when there "
                    "is basis.",
    )


# Box 7 codes the estimator prices at $0 whatever box 2a says, and the one it moves to the prior year.
_RETIREMENT_ZERO_CODES = {"N": "a recharacterization", "R": "a recharacterization", "Q": "a qualified Roth distribution"}


def _from_roth(item: RetirementDistribution) -> bool:
    """Money kept out of a Roth IRA that Form 8606 Part III settles. Instructions for Forms 1099-R and 5498 (2025), box 2a: the
    payer uses code J or T for it (Q where it knows that nothing is taxed), and 8 or P besides J for a contribution returned."""
    from taxfill_core.distribution_codes import parse_box7  # noqa: PLC0415

    codes = set(parse_box7(item.codes))
    return bool(codes & {"J", "T"}) and not codes & {"8", "P"} and item.gross > item.rolled_over


def _retirement_taxable(item: RetirementDistribution) -> tuple[int, str | None]:
    """(taxable amount, the disclosure key or None) for one 1099-R, from its box 7 codes (JR3a)."""
    from taxfill_core.distribution_codes import parse_box7  # noqa: PLC0415

    codes = parse_box7(item.codes)
    if item.taxable_override is not None:
        return max(0, item.taxable_override - item.rolled_over), None
    if "P" in codes:
        return 0, "prior_year"
    if set(codes) & set(_RETIREMENT_ZERO_CODES):
        return 0, None
    if item.taxable_amount is None:
        if set(codes) & {"G", "H"}:
            return 0, None
        return max(0, item.gross - item.rolled_over), "roth_open" if _from_roth(item) else "blank_2a"
    note = ("ira_gross" if item.taxable_not_determined and item.ira_sep_simple else
            "roth_open" if item.taxable_not_determined and _from_roth(item) else "roth_j" if "J" in codes else None)
    return max(0, item.taxable_amount - item.rolled_over), note


def _printed_money(value: Any) -> Any:
    """A money box as the document prints it — 34180, 34180.25, "34,180.25", "$34,180.25" — cents kept."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        return value.replace(",", "").replace("$", "").strip()
    return value


# JW2a (walkthrough P1-18): a W-2 prints dollars and cents, so a box is taken as printed and the cents are
# kept until a total is formed — Instructions for Form 1040 (2025), Rounding Off to Whole Dollars: "To round,
# drop amounts under 50 cents and increase amounts from 50 to 99 cents to the next dollar", and "If you have
# to add two or more amounts to figure the amount to enter on a line, include cents when adding the amounts
# and round off only the total."
PrintedMoney = Annotated[Decimal, BeforeValidator(_printed_money), Field(ge=0)]


class W2Box12(BaseModel):
    """One box 12 entry (JT4a)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(description="The code as printed (D, W, TT, ...) — knowledge/forms/w2_box12_codes.yaml.")
    amount: PrintedMoney = Field(description="The amount as printed, cents included.")


# Deferrals before income tax: not in box 1, and pay for Social Security and Medicare tax (IRC 3121(a)(5), (v)(1)(A), (v)(3)).
# Designated Roth contributions (AA, BB, EE) and code H are in box 1 already (Instructions for Forms W-2 and W-3).
_NOT_IN_BOX_1 = ("D", "E", "F", "G", "S")
_EMPLOYER_TAKES_OVER = 200_000   # above it the employer itself withholds the 0.9% (IRC 3102(f)(1)), in every year


class W2Facts(BaseModel):
    """One Form W-2 as read (JT4a) — the boxes the estimator prices. Give ``IncomeSnapshot.w2s`` and the
    aggregates (wages, ss_wages, medicare_wages, the per-employer box 4 / box 6 lists, the box 10 benefits,
    the box 12 TT overtime) are derived from them; an aggregate given as well must agree, or the snapshot is
    refused. A box that is blank on the form is 0: give it. Of the boxes 3 to 6, one that is left out counts as not recorded."""

    model_config = ConfigDict(extra="forbid")

    employer: str = Field(
        default="",
        description="The employer's name as printed. Forms with one name count as one employer for the excess social "
                    "security credit, which only different employers can bring.",
    )
    box1: PrintedMoney = Field(default=Decimal(0), description="Wages, tips, other compensation.")
    box2: PrintedMoney = Field(default=Decimal(0), description="Federal income tax withheld.")
    box3: PrintedMoney = Field(default=Decimal(0), description="Social security wages.")
    box4: PrintedMoney = Field(default=Decimal(0), description="Social security tax withheld.")
    box5: PrintedMoney = Field(default=Decimal(0), description="Medicare wages and tips.")
    box6: PrintedMoney = Field(default=Decimal(0), description="Medicare tax withheld.")
    box7: PrintedMoney = Field(default=Decimal(0), description="Social security tips.")
    box10: PrintedMoney = Field(default=Decimal(0), description="Dependent care benefits.")
    box12: list[W2Box12] = Field(default_factory=list)
    box14b: list[str] = Field(default_factory=list, description="2026 onward: Treasury Tipped Occupation Code(s).")
    box17: PrintedMoney = Field(
        default=Decimal(0),
        description="State income tax withheld — the total of the form's box 17 lines (JW2a). It is never added to "
                    "federal_withholding; the estimate weighs it against the standard deduction.",
    )

    @property
    def ss_pay(self) -> Decimal:
        """The pay with Social Security tax, boxes 3 and 7. Box 1 and the deferrals it leaves out stand in when neither was
        given."""
        return self.box3 + self.box7 if self.model_fields_set & {"box3", "box7"} else self.box1 + self.not_in_box1

    @property
    def not_in_box1(self) -> Decimal:
        """The deferrals of box 12 that box 1 leaves out and boxes 3 and 5 do not."""
        return sum((e.amount for e in self.box12 if e.code.strip().upper() in _NOT_IN_BOX_1), Decimal(0))

    @property
    def medicare_shown(self) -> Decimal:
        """The pay with Medicare tax, box 5. When it was not given, what the other boxes show: at least boxes 3 and 7, which are
        the same pay up to the wage base, or box 1 with what it leaves out."""
        return self.box5 if "box5" in self.model_fields_set else max(self.box3 + self.box7, self.box1 + self.not_in_box1)

    @property
    def medicare_pay(self) -> Decimal:
        """The pay that the Additional Medicare Tax counts. Without box 5 what one form shows above $200,000 is left out: the
        employer withholds its 0.9%, and without box 5 nothing withheld is credited. So it is owed and withheld alike."""
        shown = self.medicare_shown
        return shown if "box5" in self.model_fields_set else min(shown, Decimal(_EMPLOYER_TAKES_OVER))

    @property
    def box5_missing(self) -> bool:
        """Box 6 is given and box 5 is not: whether box 6 holds Additional Medicare Tax cannot be told."""
        return bool(self.box6) and "box5" not in self.model_fields_set

    def coded(self, *codes: str) -> int:
        """The box 12 total for the given codes, in whole dollars (cents added first, then rounded)."""
        return irs_round(sum((e.amount for e in self.box12 if e.code.strip().upper() in codes), Decimal(0)))


_W2_402G_CODES = ("D", "E", "F", "S", "AA", "BB")   # IRC 402(g)(3) and 402A(c)(1) (w2_box12_codes.yaml)


def _whole(amounts) -> int:
    """Whole dollars from amounts as printed: the cents are added first and only the total is rounded."""
    return irs_round(sum(amounts, Decimal(0)))


def _coded_total(w2s: list[W2Facts], *codes: str) -> int:
    """The box 12 total for the given codes across every W-2, in whole dollars."""
    return _whole(e.amount for w in w2s for e in w.box12 if e.code.strip().upper() in codes)


class _Employer(NamedTuple):
    name: str  # as the form prints it, blank when it was not given
    withheld: Decimal  # box 4 of all its forms
    forms: int = 1


def _employers(person: "IncomeSnapshot", *, nameless_as_one: bool = False) -> list[_Employer]:
    """Who withheld this person's social security tax. The excess credit is for "wages from more than one employer" (IRC
    6413(c)(1)), so the forms with one name count together. A form without a name is an employer of its own or, with
    ``nameless_as_one``, from the employer that withheld the most. A given list has one entry per employer already."""
    if not person.w2s:
        return [_Employer("", Decimal(v)) for v in person.ss_withheld_by_employer]
    found: dict[Any, _Employer] = {}
    for i, w in enumerate(person.w2s):
        name = w.employer.strip()
        key = same_name(name) or name or i
        before = found.get(key, _Employer(name, Decimal(0), 0))
        found[key] = _Employer(before.name, before.withheld + w.box4, before.forms + 1)
    employers = sorted((e for e in found.values() if e.withheld), key=lambda e: (not e.name, -e.withheld))
    if nameless_as_one and employers:
        first, *rest = employers
        more = sum(e.withheld for e in rest if not e.name)
        employers = [first._replace(withheld=first.withheld + more), *(e for e in rest if e.name)]
    return employers


class _Care(NamedTuple):
    """Form 2441 Part III on one return: what employers paid for dependent care (W-2 box 10)."""

    received: int = 0  # line 15
    untaxed: int = 0  # lines 24 and 25, which lower the credit's expense limit
    why: str = ""  # what the rest, line 26, is over

    @property
    def taxed(self) -> int:
        return self.received - self.untaxed


def _care_received(person: "IncomeSnapshot", plan_limit: int) -> int:
    """One person's box 10. What a form shows above the limit of a plan is not counted again: "don't include amounts reported
    in box 10 that exceed your plan's exclusion and are therefore reported as wages in box 1" (Form 2441, line 12)."""
    own = person.dependent_care_benefits
    return min(own, _whole(min(w.box10, Decimal(plan_limit)) for w in person.w2s)) if person.w2s else own


def _care_cap(pack_tax: Any, persons: int) -> int:
    """The most that the cost of care counts for the credit (Form 2441 line 3 or 27)."""
    cap = pack_tax.dependent_care.expense_cap
    return cap.one_qualifying_person if persons == 1 else cap.two_or_more_qualifying_persons


def _care_exclusion(received: int, limit: int, costs: int, earned: list[int]) -> _Care:
    """Form 2441 lines 15 to 26: "the smallest of" the benefits, the care costs, each spouse's earned income and the limit
    stays out of income, and the rest is taxed."""
    lowest = max(0, min(earned))
    untaxed, why = min(
        (received, ""),
        (limit, f"at most ${limit:,} a year can stay untaxed on this return, or less if your plan allows less"),
        (costs, f"the care cost ${costs:,}" if costs else "no cost of care counts here"),
        (lowest, f"the spouse who earned less earned ${lowest:,}" if len(earned) > 1 else f"you earned ${lowest:,}"),
        key=lambda bound: bound[0])
    return _Care(received, untaxed, why)


def _same_total(given: Any, per_form: Any) -> bool:
    """A list typed beside the forms may have an entry per form or per employer: its total has to agree, up to rounding."""
    return isinstance(per_form, list) and isinstance(given, list) and all(isinstance(v, (int, float)) for v in given) and (
        abs(sum(given) - sum(per_form)) <= len(per_form))


def _w2_aggregates(w2s: list[W2Facts]) -> dict[str, Any]:
    return {
        "wages": _whole(w.box1 for w in w2s),
        "ss_wages": _whole(w.ss_pay for w in w2s),
        "medicare_wages": _whole(w.medicare_pay for w in w2s),
        # One entry per form, each its own printed amount rounded: _employers puts the forms of one employer together.
        "ss_withheld_by_employer": [r for w in w2s if (r := irs_round(w.box4))],
        "medicare_tax_withheld": [r for w in w2s if (r := irs_round(w.box6))],
        "dependent_care_benefits": _whole(w.box10 for w in w2s),
    }


def _box1_stands_in(person: "IncomeSnapshot", total: str, *boxes: str) -> bool:
    """Pay without these boxes of Form W-2, or without the ``total`` that has them."""
    if person.w2s:
        return any(w.box1 and not w.model_fields_set & {*boxes} for w in person.w2s)
    return person.wages > 0 and getattr(person, total) is None


def _untold_box6(people: Iterable["IncomeSnapshot"], rate: Decimal) -> list[tuple[Decimal, Decimal]]:
    """The forms with box 6 and without box 5 whose box 6 is more than ``rate`` of the Medicare wages that their other boxes
    show, each as (box 6, those wages). A dollar of difference is rounding, and of a pay above $200,000 box 6 has the 0.9% too."""
    shown = [(w.box6, w.medicare_shown) for p in people for w in p.w2s if w.box5_missing]
    return [(box6, pay) for box6, pay in shown if box6 - rate * pay > 1 and pay <= _EMPLOYER_TAKES_OVER]


def _with_box5_from_box6(person: "IncomeSnapshot", rule: Any) -> "IncomeSnapshot":
    """This person with each missing box 5 at the pay whose usual Medicare tax is box 6: 1.45%, and 0.9% more on what one
    employer paid above $200,000 (IRC 3102(f)(1)). The same object if no such box is missing."""
    rate, trigger = rule.regular_medicare_withholding_rate, rule.single_w2_filing_trigger
    if rate is None or trigger is None or not any(w.box5_missing for w in person.w2s):
        return person

    def pay(box6: Decimal) -> Decimal:
        over = box6 - rate * trigger
        return Decimal(irs_round(box6 / rate if over <= 0 else trigger + over / (rate + rule.rate)))

    forms = [w.model_copy(update={"box5": pay(w.box6)}) if w.box5_missing else w for w in person.w2s]
    return person.model_copy(update={"w2s": forms, "medicare_wages": _w2_aggregates(forms)["medicare_wages"]})


def _with_box5_as_box3(person: "IncomeSnapshot", wage_base: int | None) -> "IncomeSnapshot":
    """This person with each missing box 5 at boxes 3 and 7, where these show less pay than box 1 does: "The wages and tips
    subject to Medicare tax are the same as those subject to social security tax (boxes 3 and 7) except that there is no wage
    base limit for Medicare tax" (Instructions for Forms W-2 and W-3, box 5). At the wage base they say nothing, and box 6 tells
    more. The same object if there is no such form."""
    if not person.w2s:
        lower = person.medicare_wages is None and person.ss_wages is not None and person.ss_wages < min(
            person.wages, person.wages if wage_base is None else wage_base)
        return person.model_copy(update={"medicare_wages": person.ss_wages}) if lower else person

    def lower_pay(w: W2Facts) -> bool:
        pay = w.box3 + w.box7
        return ("box5" not in w.model_fields_set and not w.box6 and bool(w.model_fields_set & {"box3", "box7"})
                and pay < w.medicare_shown and (wage_base is None or pay < wage_base))

    if not any(map(lower_pay, person.w2s)):
        return person
    forms = [w.model_copy(update={"box5": w.box3 + w.box7}) if lower_pay(w) else w for w in person.w2s]
    return person.model_copy(update={"w2s": forms, "medicare_wages": _w2_aggregates(forms)["medicare_wages"]})


def _with_usual_withholding(person: "IncomeSnapshot", pack_tax: Any, children: int) -> "IncomeSnapshot":
    """This person with every box 4 and box 6 of Form W-2 that was not given at what the law takes from the pay: 6.2% up to the
    wage base, 1.45%, and 0.9% of what one employer paid above $200,000 (IRC 3101, 3102(f)); wages without forms count as one
    employer's. The same object if no box is missing, or if none can matter: at a pay up to the wage base nothing comes back,
    and only the child tax credit of three or more children rests on the tax."""
    ess, addmed = pack_tax.employee_social_security, pack_tax.additional_medicare_tax
    if ess is None or addmed is None or addmed.regular_medicare_withholding_rate is None:
        return person
    given = {"box3": person.ss_wages, "box4": sum(person.ss_withheld_by_employer) or None, "box5": person.medicare_wages,
             "box6": sum(person.medicare_tax_withheld) or None}
    forms = person.w2s or [W2Facts(box1=person.wages, **{box: v for box, v in given.items() if v is not None})]
    if children < 3 and max(sum(w.ss_pay for w in forms), sum(w.medicare_shown for w in forms)) <= ess.ss_wage_base:
        return person
    missing = [{box: tax for box, tax in (
        ("box4", ess.rate * min(w.ss_pay, ess.ss_wage_base)),
        ("box6", addmed.regular_medicare_withholding_rate * w.medicare_shown
         + addmed.rate * max(Decimal(0), w.medicare_shown - (addmed.single_w2_filing_trigger or 0))),
    ) if tax and box not in w.model_fields_set} for w in forms]
    if not any(missing):
        return person
    # With box 6 worked from the pay, that pay is box 5 too: the credit for what was withheld on top needs both.
    forms = [w.model_copy(update=boxes | ({"box5": w.medicare_shown} if "box6" in boxes else {}))
             for w, boxes in zip(forms, missing)]
    totals = _w2_aggregates(forms)
    taxes = {k: totals[k] for k in ("ss_withheld_by_employer", "medicare_tax_withheld") if person.w2s or not getattr(person, k)}
    return person.model_copy(update=taxes | {"medicare_wages": totals["medicare_wages"], "w2s": forms if person.w2s else []})


def _w2_tax_words(people: list["IncomeSnapshot"], ess: Any, *, couple_in_one: bool) -> tuple[str, str]:
    """Why the missing boxes 4 and 6 matter, and what their usual amounts take for granted (_OPEN_FACTS, "w2_taxes")."""
    usual = "your employers took the usual amounts"
    over = next((p for p in people if ess is not None
                 and max(p.wages, p.ss_wages or 0, p.medicare_wages or 0) > ess.ss_wage_base), None)
    if over is None:
        return "With three or more children the refunded part of the child tax credit can rest on it.", usual
    if not over.w2s:
        usual = "one employer gave you all this pay and took the usual amounts"
    elif len(over.w2s) > 1 and (couple_in_one or not all(w.employer.strip() for w in over.w2s)):
        usual += " and the forms are from different employers of one person"
    return "What was taken above the limits of the year comes back with the return.", usual


def _foreign_tax_paid(snap: "IncomeSnapshot") -> int:
    """The foreign tax this snapshot shows (JW2a), a spouse's included — named in the roadmap, never priced."""
    people = [snap, *([snap.spouse] if snap.spouse is not None else [])]
    return _whole(p.foreign_tax_paid or Decimal(0) for p in people)


def _state_local_tax_paid(snap: "IncomeSnapshot") -> int:
    """The state and local tax this snapshot shows (JW2a): the W-2s' box 17 plus other_state_local_taxes."""
    return _whole([*(w.box17 for w in snap.w2s), snap.other_state_local_taxes or Decimal(0)])


class IncomeSnapshot(BaseModel):
    """Confirmed dollar amounts so far (whole dollars).

    Every field defaults to 0 so an estimate can run off a single confirmed
    document. ``itemized_deductions`` is None unless the user is itemizing (then
    the larger of it and the standard deduction is used). For a married couple,
    amounts are taxpayer + spouse COMBINED unless ``spouse`` is provided — then
    this snapshot is the primary taxpayer's own amounts and ``spouse`` carries the
    other spouse's, enabling a TRUE two-return MFS comparison (MFJ combines them).
    """

    model_config = ConfigDict(extra="forbid")

    wages: int = Field(default=0, ge=0, description="W-2 box 1 wages (all W-2s).")
    federal_withholding: int = Field(
        default=0, ge=0,
        description="Federal income tax WITHHELD (IRC 31: W-2 box 2, 1099-R/1099/W-2G box 4, backup withholding; "
                    "the Form 1040 withholding lines). Estimated payments, an applied overpayment and an extension "
                    "payment go in `estimated_payments`, never here.",
    )
    estimated_payments: int = Field(
        default=0, ge=0,
        description="Federal payments that are NOT withholding: Form 1040-ES payments and a prior-year overpayment "
                    "applied (the Form 1040 estimated tax payments line), plus an amount paid with Form 4868 "
                    "(Schedule 3). Not deemed paid ratably (IRC 6654(g)(1) covers withholding only). For MFS, a couple's JOINT 1040-ES payments "
                    "are split between the two snapshots as the spouses agree (Pub 505).",
    )
    interest: int = Field(
        default=0, ge=0,
        description=(
            "Taxable interest (1099-INT). A money market fund's payout is a DIVIDEND, not interest (Pub 550: "
            "\"amounts you receive from money market funds should be reported as dividends, not as "
            "interest\") — enter it in `dividends` (JF2.3, P-013 rule (g))."
        ),
    )
    bank_deposit_interest: int = Field(
        default=0, ge=0,
        description=(
            "The part of `interest` that is interest on DEPOSITS — with a US bank (a person carrying on "
            "the banking business), a savings institution (S&L / credit union / building and loan), or an "
            "insurance company holding amounts under an agreement to pay interest (IRC 871(i)(3)) — and "
            "that is NOT effectively connected with a US trade or business. A SUBSET of `interest`, like "
            "qualified_dividends of dividends (enter the deposit portion of 1099-INT box 1 in BOTH). For a "
            "NONRESIDENT alien this amount is excluded from income: IRC 871(i)(1)-(2)(A) impose no tax on "
            "'interest on deposits, if such interest is not effectively connected with the conduct of a "
            "trade or business within the United States'; Pub 519 ch. 3 (Exclusions From Gross Income — "
            "Interest Income) excludes it from gross income; the Instructions for Form 1040-NR (Exception 3 "
            "under the taxable-interest line, form_lines f1040nr.taxable_interest) say not to report it there. "
            "For a RESIDENT it changes nothing (all interest "
            "is taxable). In a DUAL-STATUS year only the part received before the residency starting date "
            "is excluded — record it in bank_deposit_interest_nonresident_period; the rest is taxed as "
            "resident-period interest. Under the §6013(g)/(h) election, which treats both spouses as residents for the "
            "whole year (Pub 519 ch. 1), it is taxed on a JOINT and on a SEPARATE return alike (a joint "
            "return is the only way a nonresident reaches one): the election, not the marriage, ends the "
            "exclusion. Interest left in `interest` "
            "without this character is taxed for a nonresident at the flat 30% or treaty rate of Schedule NEC, and not "
            "at all at the high end, because much of it is exempt portfolio interest (IRC 871(h)). Treasury / "
            "savings-bond interest (1099-INT box 3) and bond interest are NOT deposits — leave them out."
        ),
    )
    bank_deposit_interest_nonresident_period: int = Field(
        default=0, ge=0,
        description=(
            "The part of `bank_deposit_interest` RECEIVED before the residency starting date of a DUAL-STATUS "
            "year (a nonresident alien for part of the year, a resident for the rest), or after the last day in "
            "the country of someone who left it for good — a SUBSET of "
            "bank_deposit_interest, as that is of interest. Only on a return whose payee's OWN residency is a "
            "dual-status year and no §6013(g)/(h) election is in effect, this amount is excluded from income "
            "and the rest of bank_deposit_interest is taxed as resident-period interest: Treas. Reg. "
            "1.871-13(a)(1) taxes the year 'under two different sets of rules, one relating to resident aliens "
            "for the period of residence and the other relating to nonresident aliens for the period of "
            "nonresidence', and IRC 871(i)(1)-(2)(A) impose no tax on the nonresident's 'interest on deposits, "
            "if such interest is not effectively connected with the conduct of a trade or business within the "
            "United States' (Pub 519 ch. 6: U.S.-source income of either part is taxable 'unless specifically "
            "exempt under the Internal Revenue Code'). The law keys on receipt, so take the amount paid or "
            "credited before that date from the account statements — never a proration. The residency "
            "starting date under the substantial presence test is generally the first day of presence in the "
            "year (Pub 519 ch. 1). Under the election 1.871-13 'does not apply', so nothing is excluded; for a "
            "full-year resident or nonresident the field changes nothing (a nonresident's whole "
            "bank_deposit_interest is excluded)."
        ),
    )
    dividends: int = Field(
        default=0, ge=0,
        description=(
            "Ordinary dividends, 1099-DIV box 1a (includes qualified) — money market fund payouts included "
            "(Pub 550). A NONRESIDENT alien pays a flat 30%, or the treaty rate of the recorded country, on the full "
            "amount (Schedule NEC). A fund's interest-related dividend (IRC 871(k)(1)(A)) is "
            "exempt from the 30% tax — never `bank_deposit_interest`, and not modeled here (P-013 rule (g))."
        ),
    )
    qualified_dividends: int = Field(
        default=0, ge=0,
        description="1099-DIV box 1b — the subset of `dividends` taxed at preferential rates.",
    )
    capital_gain_long: int = Field(
        default=0,
        description="Net LONG-term capital gain (+) or loss (-) — 1099-B/Schedule D. Signed. For employer stock the cost includes "
                    "what was taxed as pay on Form W-2 (the shares of an RSU, the discount of an ESPP), which box 1e of Form "
                    "1099-B often leaves out: add it to the cost first. A NONRESIDENT alien pays a "
                    "flat 30% on the net gain, long and short together, if in the United States on 183 days or more of the "
                    "year, else nothing (IRC 871(a)(2)); a net loss is not deducted.",
    )
    capital_gain_short: int = Field(
        default=0,
        description="Net SHORT-term capital gain (+) or loss (-) — taxed as ordinary income. Signed. Cost as for capital_gain_long.",
    )
    self_employment_net: int = Field(
        default=0,
        description="Net profit (+) or loss (-) from self-employment (Schedule C line 31). Signed. A NONRESIDENT alien owes no "
                    "self-employment tax on it (IRC 1402(b)).",
    )
    retirement_distributions: list[RetirementDistribution] = Field(
        default_factory=list,
        description="JR3a: each Form 1099-R as read — the estimator prices each from its box 7 codes (Q/N/R $0, "
                    "G/H box 2a, P moved to the prior year, an IRA's 2b-checked gross flagged for ira_pro_rata). "
                    "Mutually exclusive with retirement_income_taxable, the manual figure.",
    )
    # JR3c: IRC 4973 — 6% of an IRA excess contribution left in at year end, capped per person at the IRAs'
    # December 31 value (4973(a): "shall not exceed 6 percent of the value of the account").
    traditional_ira_excess: int = Field(
        default=0, ge=0, description="Form 5329 line 16: the traditional-IRA excess contributions at year end.")
    roth_ira_excess: int = Field(
        default=0, ge=0, description="Form 5329 line 24: the Roth IRA excess contributions at year end.")
    traditional_ira_dec31_value: int | None = Field(
        default=None, ge=0,
        description="The Dec 31 value of the traditional IRAs (with that year's contributions made next year) — the "
                    "excise cap. None: no cap applied (disclosed).")
    roth_ira_dec31_value: int | None = Field(
        default=None, ge=0, description="The same for the Roth IRAs.")
    ira_pool: IraPoolFacts | None = Field(
        default=None,
        description="JR3b: THIS person's IRA pool — required when a traditional-IRA 1099-R has box 2b 'Taxable amount "
                    "not determined' (Form 8606 Part I prices it). Per person: the joint view never merges pools.",
    )
    retirement_income_taxable: int = Field(
        default=0, ge=0,
        description=(
            "The TAXABLE amount of IRA distributions and pensions/annuities — what Form 1040's two "
            "'taxable amount' lines for them take — taxed as ordinary income. It is NOT simply 1099-R box "
            "2a: for a traditional-IRA distribution or a Roth conversion the payer reports the GROSS "
            "amount in box 2a with box 2b 'Taxable amount not determined' checked (Instructions for "
            "Forms 1099-R and 5498 (2026): 'report the total amount distributed from a traditional IRA "
            "in box 2a. This will be the same amount reported in box 1'), so a filer with nondeductible "
            "basis would overstate AGI by that basis — run calc op ira_pro_rata (Form 8606) and enter "
            "its taxable figure. Box 7 codes N and R (a recharacterized IRA contribution) and H (a "
            "designated Roth account rolled directly to a Roth IRA) are $0 taxable; code G (a direct "
            "rollover) is $0 too when box 2a is -0-, EXCEPT where the payer puts the taxable amount in box "
            "2a: a direct rollover from a pre-tax plan to a Roth IRA (calc op roth_conversion, source "
            "plan_to_roth_ira) or to a designated Roth account in the same plan (an in-plan Roth rollover), "
            "and designated Roth matching/nonelective contributions."
        ),
    )
    social_security_benefits: int = Field(
        default=0, ge=0,
        description="SSA-1099 box 5 net benefits; the TAXABLE portion is computed by the engine (0-85%). A nonresident gets "
                    "Form SSA-1042S (box 5 too): 85% of the benefits is taxed apart from other income at a flat 30%, unless a "
                    "tax treaty ends or lowers that (IRC 871(a)(3), Pub. 915).",
    )
    other_income: int = Field(default=0, ge=0, description="Other taxable income not in the fields above.")
    treaty_exempt_income: int = Field(
        default=0, ge=0,
        description=(
            "Income exempt under a tax treaty, the whole amount: what Form 1042-S reports as exempt, and the exempt part of "
            "W-2 wages when the employer did not honor the treaty. It is excluded from income before tax, except the part "
            "in `treaty_exempt_on_1042s`, which is in no income field. A nonresident's dividends, interest and gains do "
            "not belong here: the estimate applies the treaty rate to them. WHERE it is reported "
            "turns on residency (P-016): a nonresident uses Schedule OI item L and the Form 1040-NR "
            "treaty-exempt line; a RESIDENT alien claiming a saving-clause exception enters it in "
            "parentheses on Schedule 1's other-income line with 'Exempt income', the country and the "
            "article (Pub 519 ch. 9). The estimate's assumption names the year's line for the profile's "
            "classification. The treaty country, article, dollar cap, and saving-clause analysis are the "
            "AGENT'S confirmed judgment (trust-the-agent semantics, like itemized_deductions) — the engine "
            "does not validate treaty eligibility."
        ),
    )
    treaty_exempt_on_1042s: int | None = Field(
        default=None, ge=0,
        description=(
            "The part of `treaty_exempt_income` that is on Form 1042-S and in no income field here. An employer that honors "
            "the treaty leaves it out of W-2 box 1, so it is reported and never subtracted (Instructions for Form 1040-NR: "
            "'Do not include this exempt income on any other line'). 0 = none, all of it is inside the income entered. Not "
            "recorded: the point subtracts the whole amount, the low end nothing."
        ),
    )
    student_loan_interest_paid: int = Field(
        default=0, ge=0,
        description="1098-E box 1, only of a loan that you, or your spouse on a joint return, have to pay back: interest paid on the "
                    "loan of a child or another person is not deducted (Pub. 970, chapter 4). The engine applies "
                    "the $2,500 cap and the MAGI phase-out (MFS: not allowed).",
    )
    pre_agi_adjustments: int = Field(
        default=0, ge=0,
        description=(
            "Other above-the-line adjustments the agent has CONFIRMED eligible (IRA/HSA/educator...); "
            "eligibility and limits are the agent's judgment, like itemized_deductions."
        ),
    )
    # JF7 (LD-09): the OBBBA Schedule 1-A deductions (P.L. 119-21, taxable years 2025-2028) are taken
    # BELOW AGI, after the standard or itemized deduction: pre_agi_adjustments would move every MAGI test,
    # and itemized_deductions is max()'d away against the standard deduction. calc op
    # schedule_1a_deductions prices them; eligibility stays the caller's judgment, quoted in its work.
    qualified_tips: int = Field(
        default=0, ge=0,
        description="Qualified tips (Schedule 1-A Part II): voluntary cash tips in an occupation on the IRS tipped list. "
                    "Left out while a W-2 shows tips: none is deducted, and the estimate says what they could bring. 0: "
                    "none qualifies.",
    )
    qualified_overtime_premium: int = Field(
        default=0, ge=0,
        description="Qualified overtime compensation (Schedule 1-A Part III): only for hours above 40 in a week, and only the "
                    "extra half that the federal law (FLSA) requires on top of the usual pay for them; not what a state law or a contract adds.",
    )
    car_loan_interest: int = Field(
        default=0, ge=0,
        description="Qualified passenger vehicle loan interest (Schedule 1-A Part IV): a new, US-assembled vehicle for "
                    "personal use, the loan made after 2024 and secured by it, the VIN on the return.",
    )
    # JF9: IRC 170(p) (P.L. 119-21, taxable years beginning after December 31, 2025).
    charitable_cash_nonitemizer: int = Field(
        default=0, ge=0,
        description="Cash gifts that count for the non-itemizer deduction (IRC 170(p)): to a 170(b)(1)(A) "
                    "organization, not a 509(a)(3) supporting organization and not a donor advised fund — calc op "
                    "charitable_deduction checks each gift. Capped per return and used only where itemizing does "
                    "not win, on a nonresident's return too; 2020, 2021 and 2026 onward.",
    )
    senior_taxpayer: bool | None = Field(
        default=None,
        description="Schedule 1-A Part V: this snapshot's filer is 65 or older at year end with a valid SSN. None = "
                    "derived by estimate_refund from the profile's date of birth; a recorded tax ID that is no SSN ends it.",
    )
    senior_spouse: bool | None = Field(
        default=None,
        description="The same for the spouse, counted on a joint return only. None = derived from the profile.",
    )
    ss_withheld_by_employer: list[int] = Field(
        default_factory=list,
        description="W-2 box 4 Social Security tax withheld, ONE ENTRY PER EMPLOYER (excess-SS credit needs 2+). With w2s "
                    "it holds one entry per form, and the names of the employers decide which belong together.",
    )
    # JF3 (pitfall P-019, box1-standin): box 1 leaves out the 401(k)/403(b) deferrals that boxes 3
    # and 5 keep, and an exempt F/J student's boxes 3 and 5 are $0 — so neither Form 8959 nor
    # Schedule SE may be priced on box 1 when the box itself is known.
    medicare_wages: int | None = Field(
        default=None, ge=0,
        description=(
            "W-2 box 5 Medicare wages and tips, the total of all W-2s — what Form 8959 prices (\"Medicare "
            "wages and tips from Form W-2, box 5. If you have more than one Form W-2, enter the total of the "
            "amounts from box 5\"). None: box 1 `wages` stands in, or `ss_wages` where it is higher, disclosed."
        ),
    )
    ss_wages: int | None = Field(
        default=None, ge=0,
        description=(
            "W-2 boxes 3 + 7 (social security wages and tips), the total of all W-2s — what Schedule SE "
            "subtracts from the social security wage base (\"total of boxes 3 and 7 on Form(s) W-2\"). "
            "None: box 1 `wages` stands in, disclosed."
        ),
    )
    medicare_tax_withheld: list[int] = Field(
        default_factory=list,
        description=(
            "W-2 box 6 Medicare tax withheld, ONE ENTRY PER EMPLOYER. What exceeds 1.45% of box 5 is Additional "
            "Medicare Tax withholding (Form 8959's withholding reconciliation), credited with federal income "
            "tax withholding — do NOT also add it to federal_withholding. Requires medicare_wages."
        ),
    )
    aotc_qualified_expenses: list[int] = Field(
        default_factory=list,
        description="AOTC-qualified education expenses, one entry per eligible student (1098-T-informed): tuition, fees and course "
                    "materials for a school whose students can get U.S. federal student aid, less tax-free scholarships. What the "
                    "student or anybody else paid counts as paid by you when the student is your dependent, and what others paid "
                    "for you as paid by you (Instructions for Form 8863).",
    )
    aotc_students_ssn_ok: list[bool | None] = Field(
        default_factory=list,
        description="JT1e (2026 onward, P-024): one entry per aotc_qualified_expenses entry — True when the student is "
                    "you or your spouse, or a dependent issued a valid SSN (valid for employment) before the return's "
                    "due date including extensions; False for a dependent with only an ITIN/ATIN; missing or None = "
                    "not known, and that student's credit is NOT ESTIMATED.",
    )
    education_ssn_taxpayer: bool | None = Field(
        default=None,
        description="JT1e: this snapshot's filer holds a valid SSN issued before the due date. None = derived by "
                    "estimate_refund from the profile's tax ID (an ITIN starts with 9); still None = not known. The "
                    "earned income credit and, from 2025, the child tax credit and the deductions for tips and overtime "
                    "ask for the same number: False = none.",
    )
    education_ssn_spouse: bool | None = Field(
        default=None, description="The same for the spouse, counted on a joint return only. None = derived.",
    )
    dependent_care_expenses: int = Field(
        default=0, ge=0,
        description=(
            "Qualified child/dependent-care expenses paid so you (and your spouse) could work — the "
            "Form 2441 line 2 total, BEFORE the caps. Leave out what you paid to your spouse, to the child's other "
            "parent, to your own child under 19 or to somebody who is your dependent (IRC 21(e)(6)). "
            "Household-level: put it on the primary snapshot."
        ),
    )
    dependent_care_persons: int = Field(
        default=0, ge=0,
        description=(
            "Number of qualifying persons the care expenses were for (your qualifying child under 13, not the child of a "
            "friend whom you support / spouse or dependent incapable of self-care) — 1 vs 2+ sets the Form 2441 expense cap."
        ),
    )
    aca_premiums: int = Field(default=0, ge=0, description="Form 1095-A line 33A — annual enrollment premiums.")
    aca_slcsp: int = Field(default=0, ge=0, description="Form 1095-A line 33B — annual SLCSP premiums.")
    aca_aptc: int = Field(default=0, ge=0, description="Form 1095-A line 33C — annual advance PTC paid.")
    itemized_deductions: int | None = Field(
        default=None, ge=0,
        description="Total itemized deductions, if itemizing. From 2026: the total BEFORE the limit at the 37% bracket (IRC 68; "
                    "Schedule A's last worksheet) — the estimate works that limit itself.")
    other_state_local_taxes: PrintedMoney | None = Field(
        default=None,
        description=(
            "JW2a: state and local taxes paid in the year that are NOT in the W-2s' box 17, as printed (cents "
            "kept): W-2 box 19 local income tax, a mandatory state disability or family leave contribution in box "
            "14 (not a voluntary or private plan such as VPDI, nor a flat local tax such as LST; New York's NYSDI "
            "and NYPFL only when the insurer is the state's own, NYSIF), state estimated payments, real estate "
            "tax, the value-based part of a yearly vehicle fee — and box "
            "17 itself when no w2s are given. Never priced on its own: with no itemized_deductions, the estimate "
            "weighs box 17 plus this figure, after the year's limit (tax.salt_cap), against the standard "
            "deduction. Leave it out of itemized_deductions' place: when you know the whole Schedule A total, "
            "pass that instead. None = not collected."
        ),
    )
    foreign_tax_paid: PrintedMoney | None = Field(
        default=None,
        description=(
            "JW2a: foreign income tax paid, as printed (Form 1099-DIV box 7, or a payer's statement). The point counts "
            "no foreign tax credit; up to $300 ($600 on a joint return), where the credit may need no Form 1116, the "
            "high end of the range does. The roadmap names Schedule 3 and Form 1116. None = not collected."
        ),
    )
    spouse: "IncomeSnapshot | None" = Field(
        default=None,
        description="The spouse's own amounts (enables a true two-return MFS comparison). One level only.",
    )
    # JT4a: the W-2s as read. The aggregates above derive from them when not given, and must agree when given.
    w2s: list[W2Facts] = Field(
        default_factory=list,
        description="THIS person's Forms W-2 (boxes 1-7, 10, 12, 14b). wages, ss_wages, medicare_wages, "
                    "ss_withheld_by_employer, medicare_tax_withheld and dependent_care_benefits derive from them; "
                    "federal_withholding defaults to the box 2 total and may only be larger (other withholding: "
                    "1099/W-2G box 4, backup withholding; estimated payments go in estimated_payments); "
                    "qualified_overtime_premium defaults to the code TT total.",
    )
    dependent_care_benefits: int = Field(
        default=0, ge=0,
        description="W-2 box 10 employer-provided dependent care benefits, without what is also in box 1. Form 2441 Part III "
                    "decides which part is income (over the year's limit, the care costs or the lower earned income); the "
                    "rest reduces the dependent care credit's expense limit. With w2s it may be less than their box 10 "
                    "total: what was really received, without what was forfeited or carried to the next year.",
    )

    @model_validator(mode="before")
    @classmethod
    def _derive_from_w2s(cls, data: Any) -> Any:
        if not isinstance(data, dict) or not data.get("w2s"):
            return data
        w2s = [w if isinstance(w, W2Facts) else W2Facts.model_validate(w) for w in data["w2s"]]
        derived = _w2_aggregates(w2s)
        # A total typed with box 1 in place of a box that was not given is no other figure, only a poorer stand-in; and the
        # total of box 5 as the forms show it is right, though ``medicare_pay`` counts less of it.
        box1_for = {"ss_wages": _whole(w.ss_pay if w.model_fields_set & {"box3", "box7"} else w.box1 for w in w2s),
                    "medicare_wages": _whole(w.box5 if "box5" in w.model_fields_set else w.box1 for w in w2s)}
        shown = {"medicare_wages": _whole(w.medicare_shown for w in w2s)}
        out = dict(data)
        mismatches = []
        for key, value in derived.items():
            given = out.get(key)
            if key == "dependent_care_benefits" and isinstance(given, int) and 0 < given < value:
                continue  # what was received: the rest was forfeited or carried to the next year (Form 2441 line 14)
            if given in (None, [], 0) or given == value or _same_total(given, value) or given in (box1_for.get(key), shown.get(key)):
                out[key] = value
            else:
                mismatches.append(f"{key} {given!r} vs the W-2s' {shown.get(key, value)!r}")
        box2 = _whole(w.box2 for w in w2s)
        if out.get("federal_withholding") in (None, 0):
            out["federal_withholding"] = box2
        elif out["federal_withholding"] < box2:
            mismatches.append(f"federal_withholding {out['federal_withholding']} is below the W-2s' box 2 total {box2}")
        tt = _coded_total(w2s, "TT")
        if tt and out.get("qualified_overtime_premium") in (None, 0):
            out["qualified_overtime_premium"] = tt
        if mismatches:
            raise ValueError(
                "the W-2 facts and the aggregates disagree: " + "; ".join(mismatches) + " — pass the W-2s alone "
                "(the aggregates derive from them) or fix the figure that was typed from the wrong box")
        return out

    @property
    def ss_pay(self) -> int:
        """Boxes 3 and 7 of all forms, or what stands in for them."""
        return self.wages if self.ss_wages is None else self.ss_wages

    @property
    def medicare_pay(self) -> int:
        """Box 5 of all forms, or what stands in for it: box 1, or boxes 3 and 7 where they show more."""
        return max(self.wages, self.ss_wages or 0) if self.medicare_wages is None else self.medicare_wages

    @model_validator(mode="after")
    def _check_internal_consistency(self) -> "IncomeSnapshot":
        if self.qualified_dividends > self.dividends:
            raise ValueError(
                f"qualified_dividends ({self.qualified_dividends}) cannot exceed dividends "
                f"({self.dividends}) — box 1b is a subset of box 1a"
            )
        if self.bank_deposit_interest > self.interest:
            raise ValueError(
                f"bank_deposit_interest ({self.bank_deposit_interest}) cannot exceed interest "
                f"({self.interest}) — it is the deposit-character SUBSET of the 1099-INT box 1 total, so "
                f"enter the deposit portion in both fields"
            )
        if self.bank_deposit_interest_nonresident_period > self.bank_deposit_interest:
            raise ValueError(
                f"bank_deposit_interest_nonresident_period ({self.bank_deposit_interest_nonresident_period}) "
                f"cannot exceed bank_deposit_interest ({self.bank_deposit_interest}) — it is the SUBSET of the "
                f"deposit interest received before the residency starting date, so the same dollars are also in "
                f"bank_deposit_interest (and in interest)"
            )
        if (self.treaty_exempt_on_1042s or 0) > self.treaty_exempt_income:
            raise ValueError(
                f"treaty_exempt_on_1042s ({self.treaty_exempt_on_1042s}) cannot exceed treaty_exempt_income "
                f"({self.treaty_exempt_income}) — it is the part of it that Form 1042-S reports, so enter it in both fields"
            )
        if self.medicare_tax_withheld and self.medicare_wages is None:
            raise ValueError(
                "medicare_tax_withheld (W-2 box 6) requires medicare_wages (W-2 box 5) — the Additional Medicare "
                "Tax withholding is box 6 less 1.45% of box 5, so it cannot be credited without box 5"
            )
        if any(v < 0 for v in self.medicare_tax_withheld):
            raise ValueError("medicare_tax_withheld entries are W-2 box 6 amounts and cannot be negative")
        if self.dependent_care_expenses > 0 and self.dependent_care_persons < 1:
            raise ValueError(
                f"dependent_care_expenses ({self.dependent_care_expenses}) requires "
                f"dependent_care_persons >= 1 — the number of qualifying persons sets the Form 2441 "
                f"expense cap, so the credit cannot be estimated without it (never silently dropped)"
            )
        if self.spouse is not None and self.spouse.spouse is not None:
            raise ValueError("spouse.spouse must be None — one nesting level only")
        if self.retirement_distributions and self.retirement_income_taxable:
            raise ValueError(
                "pass retirement_distributions (each 1099-R, interpreted per box 7 code) OR "
                "retirement_income_taxable (your own taxable total), not both — the same distributions "
                "would be counted twice"
            )
        return self

    def unjudged_tips(self, year: int) -> int:
        """The cash tips on the W-2s that can be qualified tips (IRC 224, 2025 to 2028), while qualified_tips is not given:
        box 12 code TP, and in 2025, when the form had no such code, box 7 (Instructions for Form 1040 (2025), p. 103).
        000 alone in box 14b is an occupation that is not on the IRS list (Instructions for Forms W-2 and W-3 (2026))."""
        if not 2025 <= year <= 2028 or "qualified_tips" in self.model_fields_set:
            return 0
        w2s = [w for w in self.w2s if {code.strip() for code in w.box14b} != {"000"}]
        return _coded_total(w2s, "TP") or (_whole(w.box7 for w in w2s) if year == 2025 else 0)

    def total_income(self) -> int:
        """Ordinary-income components only — capital gains/losses and the taxable part of
        Social Security are status-dependent and computed by the estimate, not here."""
        return (
            self.wages + self.interest + self.dividends + self.self_employment_net
            + self.retirement_income_taxable + self.other_income
            + sum(_retirement_taxable(item)[0] for item in self.retirement_distributions)
        )

    def combined_with_spouse(self) -> "IncomeSnapshot":
        """The MFJ view: every amount summed across both spouses (lists concatenated).

        ``dependent_care_persons`` is household-level, so the combined view takes
        the MAX (the same qualifying persons must never double the expense cap)."""
        if self.spouse is None:
            return self
        s = self.spouse
        joint = IncomeSnapshot(
            **{
                f: getattr(self, f) + getattr(s, f)
                for f in (
                    "wages", "federal_withholding", "estimated_payments", "interest", "bank_deposit_interest",
                    "bank_deposit_interest_nonresident_period", "dividends", "qualified_dividends",
                    "capital_gain_long", "capital_gain_short", "self_employment_net",
                    "social_security_benefits", "other_income",
                    "treaty_exempt_income", "student_loan_interest_paid", "pre_agi_adjustments",
                    "dependent_care_expenses", "aca_premiums", "aca_slcsp", "aca_aptc",
                    "qualified_tips", "qualified_overtime_premium", "car_loan_interest", "charitable_cash_nonitemizer",
                    "dependent_care_benefits",
                )
            },
            **_joint_retirement(self, s),
            traditional_ira_excess=_capped_excess(self, "traditional") + _capped_excess(s, "traditional"),
            roth_ira_excess=_capped_excess(self, "roth") + _capped_excess(s, "roth"),
            senior_taxpayer=self.senior_taxpayer,
            senior_spouse=s.senior_taxpayer,
            ss_withheld_by_employer=[*self.ss_withheld_by_employer, *s.ss_withheld_by_employer],
            aotc_qualified_expenses=[*self.aotc_qualified_expenses, *s.aotc_qualified_expenses],
            aotc_students_ssn_ok=[*_ssn_oks(self), *_ssn_oks(s)],
            education_ssn_taxpayer=self.education_ssn_taxpayer,
            education_ssn_spouse=s.education_ssn_taxpayer,
            medicare_tax_withheld=[*self.medicare_tax_withheld, *s.medicare_tax_withheld],
            # JF3: a W-2 box summed across the couple; a spouse who did not give it contributes the stand-in
            # (disclosed by the caller), and neither giving it keeps it None.
            medicare_wages=_box_or_wages_sum(self, s, "medicare_wages"),
            ss_wages=_box_or_wages_sum(self, s, "ss_wages"),
            dependent_care_persons=max(self.dependent_care_persons, s.dependent_care_persons),
            treaty_exempt_on_1042s=(
                None
                if self.treaty_exempt_on_1042s is None and s.treaty_exempt_on_1042s is None
                else (self.treaty_exempt_on_1042s or 0) + (s.treaty_exempt_on_1042s or 0)
            ),
            itemized_deductions=(
                None
                if self.itemized_deductions is None and s.itemized_deductions is None
                else (self.itemized_deductions or 0) + (s.itemized_deductions or 0)
            ),
            other_state_local_taxes=(
                None
                if self.other_state_local_taxes is None and s.other_state_local_taxes is None
                else (self.other_state_local_taxes or Decimal(0)) + (s.other_state_local_taxes or Decimal(0))
            ),
            foreign_tax_paid=(
                None
                if self.foreign_tax_paid is None and s.foreign_tax_paid is None
                else (self.foreign_tax_paid or Decimal(0)) + (s.foreign_tax_paid or Decimal(0))
            ),
        )
        # The forms come last, past the check of typed totals: one spouse may have given amounts only. With forms of both,
        # "include cents when adding the amounts and round off only the total" (Instructions for Form 1040, Rounding Off).
        forms = [*self.w2s, *s.w2s]
        exact = {} if not (self.w2s and s.w2s) else {
            **_w2_aggregates(forms), "federal_withholding": max(joint.federal_withholding, _whole(w.box2 for w in forms)),
            "dependent_care_benefits": joint.dependent_care_benefits}
        return joint.model_copy(update={"w2s": forms, **exact})


def _pooled(item: RetirementDistribution) -> bool:
    """A traditional/SEP/SIMPLE IRA item whose taxable part Form 8606 Part I decides (JR3b)."""
    from taxfill_core.distribution_codes import parse_box7  # noqa: PLC0415

    codes = set(parse_box7(item.codes))
    return (item.ira_sep_simple and item.taxable_not_determined and item.taxable_override is None
            and not codes & (set(_RETIREMENT_ZERO_CODES) | {"P", "G", "H"}))


def _resolve_ira_pool(snap: "IncomeSnapshot", year: int, knowledge_dir, who: str) -> "IncomeSnapshot":
    """Price one person's 2b-checked IRA items through calc op ira_pro_rata with THEIR pool (JR3b); the result
    rides on each item as taxable_override, so the joint view can concatenate without merging pools."""
    items = snap.retirement_distributions
    pooled = [i for i in items if _pooled(i)]
    if not pooled:
        return snap
    pool = snap.ira_pool
    if pool is None:
        raise ValueError(
            f"the {who}'s traditional-IRA 1099-R has box 2b 'Taxable amount not determined', so Form 8606 Part I "
            f"decides the taxable part (IRC 408(d)(2) pro-rata) — pass ira_pool for the {who}: "
            f"{{basis_carryforward: <Form 8606 line 2>, nondeductible_contributions_this_year: <line 1>, "
            f"dec31_total_value: <line 6>}}, or {{basis_carryforward: 0}} when there is no nondeductible basis")
    conv = [i for i in pooled if i.converted_to_roth]
    kept = [i for i in pooled if not i.converted_to_roth]
    basis = pool.basis_carryforward + pool.nondeductible_contributions_this_year
    if basis == 0:
        taxable_conv = sum(i.gross for i in conv)
        taxable_kept = sum(max(0, i.gross - i.rolled_over) for i in kept)
    else:
        if pool.dec31_total_value is None:
            raise ValueError(
                f"the {who}'s IRA pool carries basis, so Form 8606 line 6 is needed: pass ira_pool.dec31_total_value "
                f"(the December 31 value of every traditional/SEP/SIMPLE IRA — the year-end statements, "
                f"extract.dec31_total_value_from_statements)")
        from taxfill_core.calc import ira_pro_rata  # noqa: PLC0415

        pr = ira_pro_rata(
            dec31_total_value=pool.dec31_total_value, amount_converted=sum(i.gross for i in conv),
            other_distributions=sum(max(0, i.gross - i.rolled_over) for i in kept),
            nondeductible_basis_carryforward=pool.basis_carryforward,
            nondeductible_contributions_this_year=pool.nondeductible_contributions_this_year,
            contributions_made_after_year_end=pool.contributions_made_after_year_end, year=year,
            knowledge_dir=knowledge_dir)
        taxable_conv, taxable_kept = pr.taxable_conversion, pr.taxable_other_distributions

    def share(group: list[RetirementDistribution], total: int, base) -> dict[int, int]:
        weights = [base(i) for i in group]
        whole = sum(weights)
        out, given = {}, 0
        for n, (i, w) in enumerate(zip(group, weights)):
            part = total - given if n == len(group) - 1 else (total * w // whole if whole else 0)
            out[id(i)] = part
            given += part
        return out

    parts = {**share(conv, taxable_conv, lambda i: i.gross), **share(kept, taxable_kept, lambda i: max(0, i.gross - i.rolled_over))}
    resolved = [i.model_copy(update={"taxable_override": parts[id(i)], "rolled_over": 0,
                                     "label": (i.label or f"box 7 {i.codes or '(blank)'}") + f" ({who}'s Form 8606)"})
                if id(i) in parts else i for i in items]
    return snap.model_copy(update={"retirement_distributions": resolved})


def _capped_excess(snap: "IncomeSnapshot", kind: str) -> int:
    """One person's IRA excess, capped at that person's December 31 value (IRC 4973(a)) — JR3c."""
    excess, value = getattr(snap, f"{kind}_ira_excess"), getattr(snap, f"{kind}_ira_dec31_value")
    return excess if value is None else min(excess, value)


# IRC 72(t)(1): "10 percent of the portion of such amount which is includible in gross income"; 72(t)(6): 25% for a
# SIMPLE IRA distribution in the first 2 years; 72(t)(2)(A)(ix): not on the net income of a 408(d)(4) return
# (box 7 code 8 with J or 1). IRC 4973(a): 6 percent. Read 2026-09-27 (uscode.house.gov).
_EARLY_RATE, _EARLY_RATE_SIMPLE, _EXCESS_EXCISE_RATE = Decimal("0.10"), Decimal("0.25"), Decimal("0.06")


def _early_distribution_tax(items: list[RetirementDistribution]) -> tuple[int, set[str]]:
    """Form 5329 Part I: the additional tax on the early distributions (codes 1, J; S at 25%) — JR3c."""
    from taxfill_core.distribution_codes import parse_box7  # noqa: PLC0415

    base10 = base25 = 0
    keys: set[str] = set()
    for item in items:
        codes = set(parse_box7(item.codes))
        taxable, key = _retirement_taxable(item)
        if key == "prior_year" or not codes & {"1", "J", "S"}:
            continue
        if "8" in codes:
            keys.add("early_corrective")
            continue
        part = max(0, taxable - item.early_exception_amount)
        if item.early_exception_amount:
            keys.add("early_exception")
        if "S" in codes:
            base25 += part
        else:
            base10 += part
    return irs_round(_EARLY_RATE * base10 + _EARLY_RATE_SIMPLE * base25), keys


def form5329_lines(income: "IncomeSnapshot", year: int, *, knowledge_dir: str | Path | None = None) -> dict[str, int]:
    """ONE person's Form 5329 lines 1-4 and 16-17 / 24-25, recomputed from the JR3c rules (Phase J JR4a).

    The independent recompute for a filled Form 5329: pass the result as ``verify_form(..., independent=...)``.
    Form 5329 is per person ("complete a separate form for each of you"), so pass the taxpayer's own snapshot
    or ``income.spouse`` — never a joint merge. Line 1 carries every code 1 / J / S taxable part, a code 8
    corrective distribution's earnings included ("include the earnings as an early distribution on line 1 of
    Form 5329 ... Report this amount on line 2 and enter exception number 21"); line 2 is those earnings plus
    each item's early_exception_amount; line 4 is the estimator's own 10% / 25%. Lines 16 / 24 are the snapshot's
    excess and 17 / 25 its 6% on the smaller of the excess or the December 31 value. Parts with nothing to
    report are left out, as the filer leaves them blank."""
    from taxfill_core.distribution_codes import parse_box7  # noqa: PLC0415
    from taxfill_core.knowledge import form_line_entry  # noqa: PLC0415

    def line(key: str) -> str:   # the bare designator: form_line() carries a draft year's marker text
        return str(form_line_entry(year, key, base_dir=knowledge_dir).line)

    snap = _resolve_ira_pool(income, year, knowledge_dir, "taxpayer")
    line1 = line2 = 0
    for item in snap.retirement_distributions:
        codes = set(parse_box7(item.codes))
        taxable, key = _retirement_taxable(item)
        if key == "prior_year" or not codes & {"1", "J", "S"}:
            continue
        line1 += taxable
        line2 += taxable if "8" in codes else min(taxable, item.early_exception_amount)
    out: dict[str, int] = {}
    if line1:
        early_tax, _ = _early_distribution_tax(snap.retirement_distributions)
        out |= {"1": line1, "2": line2, "3": line1 - line2,
                line("f5329.early_distribution_tax"): early_tax}
    for kind, total_line, key in (("traditional", "16", "f5329.traditional_excess_tax"),
                                  ("roth", "24", "f5329.roth_excess_tax")):
        excess = getattr(snap, f"{kind}_ira_excess")
        if excess:
            out[total_line] = excess
            out[line(key)] = irs_round(
                _EXCESS_EXCISE_RATE * _capped_excess(snap, kind))
    return out


def _joint_retirement(a: "IncomeSnapshot", b: "IncomeSnapshot") -> dict[str, Any]:
    """The joint view of retirement income (JR3a): the manual figures summed when neither spouse lists 1099-Rs;
    otherwise the lists concatenated, a spouse's manual figure riding along as an override item."""
    if not a.retirement_distributions and not b.retirement_distributions:
        return {"retirement_income_taxable": a.retirement_income_taxable + b.retirement_income_taxable}
    items = []
    for snap, who in ((a, "taxpayer"), (b, "spouse")):
        items += snap.retirement_distributions
        if snap.retirement_income_taxable:
            items.append(RetirementDistribution(gross=snap.retirement_income_taxable,
                                                taxable_override=snap.retirement_income_taxable,
                                                label=f"{who}'s retirement_income_taxable"))
    return {"retirement_distributions": items}


def _box_or_wages_sum(a: "IncomeSnapshot", b: "IncomeSnapshot", field: str) -> int | None:
    """A W-2 box (medicare_wages / ss_wages) summed over two snapshots, its stand-in where one is missing; None when neither
    snapshot carries it and box 1 is the stand-in of both (JF3)."""
    pays = [p.medicare_pay if field == "medicare_wages" else p.ss_pay for p in (a, b)]
    if getattr(a, field) is None and getattr(b, field) is None and sum(pays) == a.wages + b.wages:
        return None
    return sum(pays)


class CompositionLine(BaseModel):
    """One line of the 'how we got here' breakdown — and one row of a reconciling LEDGER.

    The breakdown reads as a worksheet narrative (income → AGI → taxable income →
    tax → credits → payments), so the raw ``amount`` column deliberately mixes
    altitudes and does NOT sum to the bottom line. ``slot``/``role``/``effect``
    are the machine-readable layer underneath the narrative:

    * ``slot`` — a stable key from the closed ``_LEDGER_SLOTS`` registry, so two
      computations of the same shape (two filing statuses, two scenarios, two
      years) can be diffed row-by-row instead of by fuzzy label matching.
    * ``role`` — ``operand`` rows are the ones that independently move the bottom
      line; ``explanatory`` rows (income items, adjustments, the deduction) only
      explain HOW the income-tax operand got its magnitude; ``subtotal`` rows
      (Total income, AGI, Taxable income, Total tax, the bottom line itself) are
      printed running totals.
    * ``effect`` — the row's signed contribution to the bottom line (+ pushes
      toward refund). Zero for every non-operand row. The invariant the whole
      Phase H stack leans on: ``sum(line.effect) == bottom``, exactly, in
      integers — enforced at runtime by ``_reconcile``, so a new line added
      without its effect fails loudly instead of silently unbalancing every
      downstream delta.
    """

    model_config = ConfigDict(extra="forbid")

    label: str
    amount: int
    slot: str = Field(default="", description="Stable ledger key from _LEDGER_SLOTS ('' only in legacy constructions).")
    role: Literal["operand", "explanatory", "subtotal"] = Field(
        default="explanatory",
        description="operand = independently moves the bottom line; explanatory/subtotal = narrative only.",
    )
    effect: int = Field(
        default=0,
        description="Signed contribution to the bottom line (+ toward refund); 0 for non-operand rows.",
    )


_OPERAND, _EXPLANATORY, _SUBTOTAL = "operand", "explanatory", "subtotal"

# The closed slot registry. Adding a composition line means adding its slot HERE
# first — _line() refuses unknown slots, so the ledger vocabulary can never grow
# by accident, and every consumer (status comparison today; H4's projection and
# H7's scenario diff next) can treat the set as total.
_LEDGER_SLOTS: dict[str, str] = {
    # narrative (effect 0)
    "capital_gain": _EXPLANATORY,
    "capital_loss": _EXPLANATORY,
    "taxable_social_security": _EXPLANATORY,
    "treaty_exempt_exclusion": _EXPLANATORY,
    "deposit_interest_exclusion": _EXPLANATORY,
    "taxed_care_benefits": _EXPLANATORY,
    "half_se_adjustment": _EXPLANATORY,
    "student_loan_interest_deduction": _EXPLANATORY,
    "other_adjustments": _EXPLANATORY,
    "deduction": _EXPLANATORY,
    "qbi_deduction": _EXPLANATORY,
    "schedule_1a_deductions": _EXPLANATORY,
    "nonitemizer_charitable_deduction": _EXPLANATORY,
    "total_income": _SUBTOTAL,
    "agi": _SUBTOTAL,
    "taxable_income": _SUBTOTAL,
    "total_tax": _SUBTOTAL,
    "bottom_line": _SUBTOTAL,
    # operands (effect = -amount unless overridden)
    "income_tax": _OPERAND,
    "foreign_tax_credit": _OPERAND,   # in the high end only: no fact on the profile settles it
    "education_credits_nonrefundable": _OPERAND,
    "dependent_care_credit_nonrefundable": _OPERAND,
    "odc_nonrefundable": _OPERAND,
    "ctc_odc_nonrefundable": _OPERAND,
    "se_tax": _OPERAND,
    "additional_medicare_tax": _OPERAND,
    "niit": _OPERAND,
    "aptc_repayment": _OPERAND,
    "alternative_minimum_tax": _OPERAND,
    "early_distribution_additional_tax": _OPERAND,
    "ira_excess_contribution_excise": _OPERAND,
    "nonresident_investment_tax": _OPERAND,        # IRC 871(a)(1)-(2), Schedule NEC: outside the brackets and the credits
    "nonresident_social_security_tax": _OPERAND,   # IRC 871(a)(3), the same
    "withholding": _OPERAND,
    "estimated_payments": _OPERAND,
    "additional_medicare_withholding": _OPERAND,
    "excess_ss_credit": _OPERAND,
    "actc_refundable": _OPERAND,
    "ctc_refundable_2021": _OPERAND,
    "dependent_care_credit_refundable_2021": _OPERAND,
    "eitc": _OPERAND,
    "aotc_refundable": _OPERAND,
    "public_benefit_held_back": _OPERAND,   # P-023: the refunded part of the credits above that is not paid
    "net_ptc": _OPERAND,
    "recovery_rebate": _OPERAND,   # in no figure: past_years asks what the credit can bring
    # the true-two-return MFS path folds the spouse's whole return into one row;
    # its effect is +amount (the spouse's bottom line adds directly), the one
    # exception to effect = -amount.
    "spouse_mfs_return": _OPERAND,
}


def _line(slot: str, label: str, amount: int, *, effect: int | None = None) -> CompositionLine:
    """Build a ledger-aware composition line; the slot decides the role and default effect."""
    role = _LEDGER_SLOTS.get(slot)
    if role is None:
        raise RuntimeError(
            f"composition slot {slot!r} is not in _LEDGER_SLOTS — register it (and decide its role) "
            f"before emitting it; the closed registry is what keeps status/scenario diffs total"
        )
    if effect is None:
        effect = -amount if role == _OPERAND else 0
    if role != _OPERAND and effect != 0:
        raise RuntimeError(f"slot {slot!r} is {role}, whose effect must be 0 — got {effect}")
    return CompositionLine(label=label, amount=amount, slot=slot, role=role, effect=effect)


def _reconcile(bottom: int, lines: list[CompositionLine]) -> None:
    """Enforce the ledger invariant: the operand effects sum EXACTLY to the bottom line.

    Runs on every computation (it is integer arithmetic over a few dozen rows, not
    a test-only property), so a composition line added without its effect — or an
    operand mislabeled explanatory — fails the very first estimate it touches
    instead of silently unbalancing every downstream comparison and scenario diff.
    """
    unslotted = [ln.label for ln in lines if ln.slot not in _LEDGER_SLOTS]
    if unslotted:
        raise RuntimeError(
            f"composition line(s) built without a registered slot: {unslotted} — construct lines "
            f"via _line() so the ledger stays total"
        )
    total_effect = sum(ln.effect for ln in lines)
    if total_effect != bottom:
        by_slot = {ln.slot: ln.effect for ln in lines if ln.effect}
        raise RuntimeError(
            f"ledger does not reconcile: sum(effect) = {total_effect} but bottom = {bottom} "
            f"(residue {bottom - total_effect}); nonzero effects: {by_slot}. A line that moves "
            f"the bottom line was added without its effect (or with the wrong sign) — fix the "
            f"emitting site, never this check."
        )


class BottomLineResult(BaseModel):
    """One filing status's computed bottom line with its reconciling ledger."""

    model_config = ConfigDict(extra="forbid")

    bottom: int = Field(description="Signed bottom line (+ refund, - owed).")
    lines: list[CompositionLine]
    spouse_lines: list[CompositionLine] = Field(
        default=[], description="A two-return pair: the lines of the spouse's return, which ``lines`` folds into one.")
    citations: list[Citation]
    federal_public_benefit: int = Field(
        default=0, ge=0,
        description="P-023: the refunded part of the credits in this figure, Schedule 3-A's federal public benefit "
                    "(both returns of a two-return pair; 0 in a year without the block).")
    public_benefit_held: int = Field(
        default=0, ge=0,
        description="How far ``bottom`` rises if it is paid, where the answer is no or doubtful: ``bottom`` leaves it out.")
    public_benefit_possible: int = Field(
        default=0, ge=0, description="``public_benefit_held`` where the answer is only doubtful: the high end counts it.")
    public_benefit_open: int = Field(
        default=0, ge=0,
        description="How far ``bottom`` falls if it is not paid, where nothing is recorded or the IRS decides: ``bottom`` "
                    "counts it, the low end does not.")
    outside_tax: int = Field(
        default=0, ge=0, description="Tax in the total that these credits cannot pay (outside subtitle A).")
    care: tuple[_Care, ...] = Field(default=(), description="Form 2441 Part III of this return, or of each of two separate ones.")
    itemized_cut: tuple[int, ...] = Field(
        default=(), description="What IRC 68 takes off the itemized deductions of this return, or of each of two separate ones.")
    open_facts: dict[str, int] = Field(
        default_factory=dict,
        description="Facts that are not recorded and move ``bottom``: how far the other reading of each alone moves it.")
    low: int = Field(
        default=0, description="The lowest result of the open facts' readings, ``public_benefit_open`` left out.")
    high: int = Field(
        default=0, description="The highest one, ``public_benefit_possible`` counted.")


class MissingBlock(BaseModel):
    """A knowledge block an INPUT engaged but the year's pack does not carry.

    The machine-readable twin of the 'NOT ESTIMATED' assumptions: same gates,
    same computation, produced side by side — prose for the human, this for the
    consumers (H4's projection contract and H7's scenario diff need to know which
    rows of a planning-year ledger are missing rather than zero).
    """

    model_config = ConfigDict(extra="forbid")

    block: str = Field(description="Pack path of the absent block, e.g. 'credits.child_tax_credit'.")
    item: str = Field(description="The human item that went unpriced, e.g. 'child tax credit / ODC (and EITC)'.")
    direction: Literal["understates_refund", "overstates_refund", "either"] = Field(
        description="Which way the ABSENCE skews this estimate's bottom line."
    )


class StatusCandidate(BaseModel):
    """One filing status that was computed, with its signed bottom line."""

    model_config = ConfigDict(extra="forbid")

    status: str
    bottom_line: int = Field(description="Signed bottom line under this status (+ refund, - owed).")


class DeltaLine(BaseModel):
    """One ledger row of the best-vs-worst diff: WHERE the dollar difference comes from.

    ``delta`` is the row's contribution to the headline difference (best minus
    worst, in bottom-line effect terms). The rows sum EXACTLY to
    ``StatusComparison.delta`` — enforced at construction — which is the table a
    caller would otherwise rebuild by hand.
    """

    model_config = ConfigDict(extra="forbid")

    slot: str = Field(description="Ledger slot from the closed registry (same key on both sides).")
    label: str = Field(description="Human label for the row (taken from the best side when both have it).")
    best_effect: int = Field(description="This slot's signed bottom-line effect under the recommended status.")
    worst_effect: int = Field(description="This slot's signed bottom-line effect under the worst status.")
    delta: int = Field(description="best_effect - worst_effect; the rows sum exactly to the headline delta.")


class StatusComparison(BaseModel):
    """MFJ-vs-MFS (and other) side-by-side comparison (eval (l)).

    Shows BOTH amounts, the dollar delta between best and worst, a recommendation
    (the status with the most refund / least owed), and the joint-liability caveat
    whenever both MFJ and MFS are on the table.
    """

    model_config = ConfigDict(extra="forbid")

    candidates: list[StatusCandidate] = Field(description="Every computed status with its signed bottom line.")
    recommended_status: str = Field(description="The status with the highest signed bottom line (most refund / least owed).")
    delta: int = Field(description="Absolute dollar difference between the best and worst computed status.")
    delta_lines: list[DeltaLine] = Field(
        default_factory=list,
        description=(
            "Itemized best-vs-worst attribution: which ledger slots the delta comes from, largest "
            "first. The rows sum exactly to `delta` — a diff that does not reconcile is never emitted."
        ),
    )
    joint_liability_caveat: str | None = Field(
        default=None,
        description=(
            "Set when both MFJ and MFS are candidates: MFJ is jointly-and-severally liable; MFS "
            "avoids that but usually costs more. None otherwise."
        ),
    )


class Roadmap(BaseModel):
    """The personalized roadmap (dev plan section 2 step 3): returns/forms, missing docs, time."""

    model_config = ConfigDict(extra="forbid")

    returns_and_forms: list[str] = Field(
        default_factory=list,
        description=(
            "The federal return (best-effort from residency / us_person), then — JW2a — each schedule or form an "
            "input that is present or a line of the figure implies, marked 'Likely:' (a 'Compare:' entry when the "
            "deduction method is open), then one 'State return' entry per state the profile's state footprint "
            "requires (taxfill_core.statescope; state tax is never estimated). Not exhaustive: see `note`."
        ),
    )
    note: str = Field(
        default="",
        description="How to read returns_and_forms: what 'Likely:' means, that the list is not exhaustive, and "
                    "that this estimate's dollar figures are the federal return only.",
    )
    missing_documents: list[str] = Field(
        default_factory=list,
        description="Income documents not yet in hand (status 'missing') — honest gaps, never invented. A document "
                    "recorded 'not_applicable' is an answer, not a gap, and is never listed.",
    )
    estimated_time: str = Field(default="", description="Coarse honest estimate of time to finish.")


class ItemizingComparison(BaseModel):
    """JW2a (walkthrough P1-07): the state and local tax the inputs already show, weighed against the standard
    deduction when no itemized total was given. The figures are the PRIMARY status's return (on a two-return
    married-filing-separately pair, your own return's)."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["exceeds_standard", "close", "below", "not_estimated"] = Field(
        description="For the primary status. 'exceeds_standard': the tax alone, after the year's limit, is more "
                    "than the standard deduction the point uses, and the range holds the figure that itemizes it; "
                    "'close': it is at least half of that standard deduction (this estimate's threshold, not a tax "
                    "rule) and other items could close the gap; 'below': under half — reported only when "
                    "other_statuses is not empty; 'not_estimated': the year's pack carries no limit "
                    "(tax.salt_cap), so the comparison was not made.")
    state_local_tax_paid: int = Field(description="W-2 box 17 plus other_state_local_taxes, whole dollars.")
    limit: int | None = Field(
        description="The year's limit on that deduction for this return (Schedule A's state and local taxes line).")
    deductible: int | None = Field(description="The smaller of the two: what the tax alone gives as itemized.")
    standard_deduction: int = Field(description="The standard deduction it is weighed against.")
    itemized_bottom_line: int | None = Field(
        default=None,
        description="The signed bottom line under the primary status when that tax alone is itemized — in the "
                    "range (None unless it differs from the point).")
    other_statuses: dict[str, int] = Field(
        default_factory=dict,
        description="Other candidate statuses under which that tax alone beats the status's standard deduction: "
                    "status -> the signed bottom line itemizing it, which the range holds.")
    collect: list[str] = Field(description="The other Schedule A items to collect before settling the deduction.")
    message: str = Field(description="The finding in words (the same text is in assumptions; what_would_change_it "
                                     "says what to collect).")


class RefundEstimate(BaseModel):
    """A preliminary, honest bottom line.

    ``label`` is the output CONTRACT (H4): 'ESTIMATE' for a closed year (partial
    data converging to the filed number) and 'PROJECTION' for a planning year
    computed on a provisional pack (can never converge to a filed number —
    fill/verify refuse the year, and `provisional`/`missing_blocks` say why).
    """

    model_config = ConfigDict(extra="forbid")

    label: str = Field(
        default=_LABEL,
        description="'ESTIMATE' (closed year) or 'PROJECTION' (planning year on a provisional pack).",
    )
    year: int
    filing_status_used: str = Field(description="The status the composition is shown for (primary candidate).")
    status_assumed: bool = Field(description="True when filing status was not confirmed and had to be assumed.")
    low: int = Field(description="Low end of the bottom line (signed: + refund, - owed) — least favorable plausible case.")
    high: int = Field(description="High end (signed) — most favorable plausible case.")
    point: int = Field(description="Bottom line under the primary status (signed: + refund, - owed).")
    headline: str = Field(description="One-line plain-language summary of the range.")
    composition: list[CompositionLine] = Field(default_factory=list)
    comparison: StatusComparison | None = Field(
        default=None,
        description="Side-by-side status comparison (eval (l)); present whenever >=2 candidate statuses were computed.",
    )
    roadmap: Roadmap | None = Field(default=None, description="Returns/forms, missing documents, and time-to-finish.")
    itemizing_comparison: ItemizingComparison | None = Field(
        default=None,
        description="JW2a: set when state and local tax is known, no itemized total was given, and that tax alone "
                    "exceeds or comes close to the standard deduction (or the year's pack has no limit to apply).",
    )
    provisional: dict | None = Field(
        default=None,
        description=(
            "Set when the year's knowledge pack is planning-only (authored before that year's forms "
            "published). The bottom line is then PROJECTION-grade: sound for budgeting, never for a "
            "filed return. Absent on filing-grade years."
        ),
    )
    missing_blocks: list[MissingBlock] = Field(
        default_factory=list,
        description=(
            "Knowledge blocks an input ENGAGED but the year's pack does not carry — the structured twin "
            "of the 'NOT ESTIMATED' assumptions. Empty on a fully-covered year; never silently empty on "
            "a planning year whose absent blocks were engaged."
        ),
    )
    assumptions: list[str] = Field(default_factory=list)
    what_would_change_it: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    residency_caveat: str | None = Field(
        default=None,
        description=(
            "The residency caveat these figures ran under (also in assumptions and what_would_change_it): the "
            "§6013(g)/(h) election in effect (P-018), the election as a joint CANDIDATE for a nonresident or "
            "dual-status taxpayer, a dual-status year, or a nonresident spouse direction — "
            "None when there is none. compare_scenarios surfaces it per scenario."
        ),
    )
    residency_definitive: bool | None = Field(
        default=None,
        description=(
            "JR1 (P-043): whether the taxpayer's residency answer these figures ran under is settled — the residency "
            "tool's definitive (True under a §6013(g)/(h) election, and for a declared U.S. person with no visa "
            "history); False when it is not (the range brackets the other reading, the first notes say why); None "
            "when no residency answer could be computed."
        ),
    )
    federal_return: Literal["1040", "1040-NR", "dual_status", "undetermined"] = Field(
        default="undetermined",
        description=(
            "JR1 (P-043): the federal return these facts lead to — '1040', '1040-NR', 'dual_status' (the figures are "
            "a full-year approximation, never the return: a TY2025 wage-only year inside calc op dual_status_return's "
            "bounds is prepared by that op, anything else is NOT supported — residency_caveat says which) or "
            "'undetermined' (residency not settled or not known: never routed to Form 1040-NR by default)."
        ),
    )
    # P-023: how far ``point`` moves if the open Schedule 3-A answer goes the other way (+ when it leaves the money out,
    # - when it counts it). Not in the output: compare_scenarios shows no range, so it names the other figure in words.
    _benefit_swing: int = PrivateAttr(default=0)


def _marital(profile: Profile) -> str | None:
    """The closed marital-status fact ('married' / 'unmarried' / 'widowed'), or None."""
    hh = profile.household
    if hh is None or hh.marital_status is None or hh.marital_status.value is None:
        return None
    return str(hh.marital_status.value)


def _is_married(profile: Profile) -> bool:
    return _marital(profile) == "married"


def _married_for_year(profile: Profile, year: int | None) -> bool:
    """Married for the tax year's filing-status purposes: married on Dec 31, or widowed
    in the tax year itself or after it. Pub 501 (2025), Spouse died during the year: "If your spouse
    died during the year, you are considered married for the whole year for filing
    status purposes. If you didn't remarry before the end of the tax year, you can file
    a joint return for yourself and your deceased spouse." Instructions for Form 1040 (2025), p. 12: "if your
    spouse died in 2026 before filing a return for 2025, you can file a joint return". The §6013(g)/(h) election
    survives that year too — Pub 519 ch. 1, Ending the Choice: "The death of either
    spouse ends the choice, beginning with the first tax year following the year the
    spouse died."
    """
    marital = _marital(profile)
    if marital == "married":
        return True
    died = death_year(profile.household)
    return marital == "widowed" and year is not None and died is not None and died >= year


def _confirmed_status(profile: Profile) -> str | None:
    hh = profile.household
    if hh is None or hh.filing_status is None or not hh.filing_status.value:
        return None
    return str(hh.filing_status.value)


_MARRIED_STATUSES = ("married_filing_jointly", "married_filing_separately")


def _election_marriage_ok(profile: Profile, year: int | None) -> bool:
    """The marriage the §6013(g)/(h) election needs, on a figure that has a spouse (P-018).

    Married for the year, or an unanswered marital status with a confirmed married
    status — MFJ or MFS is itself a statement of marriage (Pub 501: "You can choose
    married filing separately as your filing status if you are married"). Never onto
    a status with no spouse on it: a confirmed single / head-of-household / QSS status,
    or the year of a spouse's death with no confirmed status, whose only candidate
    here was 'single' until JF1b.9 gave it the married candidates. An explicit 'unmarried'
    (or a widowed status outside the year of death) is not a marriage at all.

    Head of household goes with the election in one case: after six months apart with an own child at home (IRC 7703(b),
    2(c)), where it does not need a nonresident spouse.
    """
    status = _confirmed_status(profile)
    if status == "head_of_household" and year is not None and apart_with_a_child(profile, year) is True and (
            _can_be_head(profile, year, False)):
        return True
    if status is not None and status not in _MARRIED_STATUSES:
        return False
    if _married_for_year(profile, year):   # the year of death has MFJ/MFS candidates (JF1b.9)
        return True
    return _marital(profile) is None and status in _MARRIED_STATUSES


def _election_not_applied_reason(profile: Profile, year: int | None, *, unavailable: bool = False) -> str:
    """Why a recorded election was not applied on the marriage test (P-018) — the facts as
    they stand, never a guessed 'not married' for an unanswered question. ``unavailable``:
    the IRC 6013(g)(3) facts hold, which answers first (intake says the same)."""
    status = _confirmed_status(profile)
    marital = _marital(profile)
    if unavailable and _married_for_year(profile, year):
        if marital == "married":
            # The residency caveat already quotes the rule in full for a married nonresident.
            return (
                "neither spouse is a U.S. citizen or resident at any time in the year on the recorded facts, so the "
                "election does not apply (IRC 6013(g)(3) — the residency caveat quotes it)"
            )
        return residency_profile.two_nonresidents(profile, year)[1].rstrip(".")
    if status == "head_of_household":
        return (
            "the confirmed status is head of household, which exists only WITHOUT the election (Pub 501, Considered "
            "Unmarried: \"You are considered unmarried for head of household purposes if your spouse was a "
            "nonresident alien at any time during the year and you don't choose to treat your nonresident spouse as "
            "a resident alien\"), unless you lived apart for the last six months of the year with your own child at home "
            "(IRC 7703(b); household.apart_last_six_months, lived_with_you of the child) — for an election made in an earlier year that means ending it, and Pub 519 ch. 1 "
            "(Ending the Choice): \"If the choice is ended in one of the following ways, neither spouse can make "
            "this choice in any later tax year.\""
        )
    if status is not None and status not in _MARRIED_STATUSES:
        return f"the confirmed status ({status}) has no spouse on the return, and the election needs one"
    needs = (
        " — the election needs a spouse at year end (Pub 519 ch. 1: \"If, at the end of your tax year, you are "
        "married and one spouse is a U.S. citizen or a resident alien and the other spouse is a nonresident alien, "
        "you can choose ...\")"
    )
    if marital is None:
        return "household.marital_status is not answered (and no married filing status is confirmed)" + needs
    return "the household is not married for the year (married on December 31, or widowed during the year)" + needs


def _confirmed_true(answer) -> bool:
    """True only when an Answer is present with value True (not a gap, not False)."""
    return answer is not None and answer.value is True


def _qss_window_open(hh, year: int | None) -> bool:
    """Qualifying surviving spouse is available ONLY for the two tax years AFTER the spouse's
    death (tax year == death year + 1 or + 2).

    The year of death itself is normally a joint-return year, and more than two years out is
    single/HOH. An unknown death year or unknown tax year returns False (conservative).
    """
    if hh is None or year is None:
        return False
    died = death_year(hh)
    return died is not None and 1 <= year - died <= 2


def _candidate_statuses(
    profile: Profile, classification: str | None = None, year: int | None = None, *, no_joint: bool = False,
    election_candidate: bool = False, nra_spouse_hoh: bool = False, spouse_read_nra: bool = False,
    single_apart: bool = False, own_open: bool = False,
) -> tuple[list[str], bool]:
    """Return (ordered candidate statuses, status_assumed). Primary (headline) is first.

    A dependent keeps head of household in the range only when the recorded relationship allows it: not for somebody who is a
    dependent only as a member of the household (IRC 2(b)(3)(B)(i)), and not for a relative recorded as neither a citizen,
    national nor resident, who is no dependent (Pub 501, Table 4: a qualifying child counts "whether or not the child meets
    the citizen or resident test").

    ``classification`` is the computed federal residency result ('resident' /
    'nonresident' / 'dual_status_candidate' / None). A confirmed NONRESIDENT
    alien files Form 1040-NR, which cannot use married_filing_jointly or
    head_of_household, so those statuses are dropped from the candidate set.
    A DUAL-STATUS candidate year carries the same restrictions (Pub 519:
    generally no joint return absent a §6013(g)/(h) election, no HOH), so
    MFJ/HOH are dropped there too — disclosed loudly upstream.

    ``no_joint`` (P-018): the §6013(g)/(h) election is recorded as DECLINED and the
    no-election facts put a nonresident in the couple, so there is no joint return
    (Pub 519 FAQ: "Generally, you cannot file as married filing jointly if either
    spouse was a nonresident alien at any time during the tax year"). The candidates and their
    order are those of ``nra_spouse_hoh`` (below) without the joint return: declining the
    choice is what head of household beside a nonresident spouse asks for.

    ``election_candidate`` (JF5b part 3b, P-018): a married NONRESIDENT or dual-status
    filer with no election answer, no decline and the election not ruled out (IRC
    6013(g)(3)) keeps married-filing-JOINTLY as a CANDIDATE — the figure under the
    §6013(g)/(h) election, priced on resident rules by the caller — behind the
    no-election married-filing-separately primary. The choice belongs to the COUPLE
    (Pub 519 ch. 1: "one spouse is a U.S. citizen or a resident alien and the other spouse
    is a nonresident alien"), so the nonresident filer sees it as the citizen filer does.

    ``nra_spouse_hoh`` (JF1b.10, P-018): a citizen or resident whose spouse is, or may be, a
    nonresident alien, with no election recorded and none declined, keeps head of household as a
    candidate behind the joint and separate figures, on the same qualifying-person test — Pub 501,
    Considered Unmarried: "You are considered unmarried for head of household purposes if your
    spouse was a nonresident alien at any time during the year and you don't choose to treat your
    nonresident spouse as a resident alien." It exists only if the couple does not elect. IRC 6013(a)(1): "no joint return
    shall be made if either the husband or wife at any time during the taxable year is a nonresident alien", so the joint
    return can need a choice nobody recorded. It comes last, behind the return that needs none: married filing separately, or
    head of household where the person who opens it is recorded and the spouse was a nonresident for sure for all or part of the
    year, or is read as one because the choice was declined (``spouse_read_nra``), or lived apart. ``own_open``: the same for a
    filer whose own residency the record leaves open.

    ``single_apart``: a nonresident who may file as single although married (estimate_nra.single_while_married) and of whom the
    profile speaks of living apart or of the home. The headline where all of it is recorded.
    """
    hh = profile.household
    restricted = classification in ("nonresident", "dual_status_candidate")
    # Who of the list can open head of household, by the whole official test as far as it is recorded.
    home_for = bool(opens_head(profile, year))
    if hh is not None and hh.filing_status is not None and hh.filing_status.value:
        confirmed = str(hh.filing_status.value)
        if confirmed == "head_of_household" and restricted:
            # JF1b.12: a nonresident alien (Pub 519 ch. 5: "You cannot file as head of household if you
            # are a nonresident alien at any time during the tax year") or a dual-status year (ch. 6:
            # "You cannot use the head of household Tax Table column") cannot use the confirmed status,
            # so the figure is the status the filer CAN use — married filing separately for a married
            # filer, single otherwise — and the caveat names the swap.
            usable = "married_filing_separately" if (_is_married(profile) or _married_for_year(profile, year)) else "single"
            return [usable], False
        return [confirmed], False
    kept = kept_home(profile, year)
    against = kept and _head_contradicted(profile, year)   # then the other status is the headline, and a note says so
    kept = kept and not against
    # JF1b.9: the year of a spouse's death is a married year for filing status (Pub 501: "If your
    # spouse died during the year, you are considered married for the whole year for filing status
    # purposes. If you didn't remarry before the end of the tax year, you can file a joint return for
    # yourself and your deceased spouse").
    if _married_for_year(profile, year):
        # A nonresident-alien (1040-NR) filer cannot use MFJ; neither (generally) can a
        # dual-status-year filer absent a §6013 election — the primary becomes MFS, and the
        # joint return the election opens stays a candidate (JF5b part 3b).
        if restricted:
            single = ["single"] if single_apart else []
            ways = ([*single, "married_filing_separately"] if kept and apart_with_a_child(profile, year) else
                    ["married_filing_separately", *single])
            return [*ways, *(["married_filing_jointly"] if election_candidate else [])], True
        if no_joint or nra_spouse_hoh:
            hoh = kept or against or (home_for and kept is not False)
            apart = ["married_filing_separately", *(["head_of_household"] if hoh else [])]
            joint = [] if no_joint else ["married_filing_jointly"]
            head = kept and not own_open and (spouse_read_nra or apart_with_a_child(profile, year))
            return [*(apart[::-1] if head else apart), *joint], True
        hoh = ["head_of_household"] if hh is not None and _can_be_head(profile, year, False) else []
        if own_open:
            return ["married_filing_separately", *hoh, "married_filing_jointly"], True
        return ["married_filing_jointly", "married_filing_separately", *hoh], True
    more: list[str] = []
    if _marital(profile) == "widowed":
        # A surviving spouse in the two tax years after the death, with the home of a dependent child (IRC 2(a)): the
        # headline when both are recorded. In a later year that home makes a head of household (IRC 2(b)). A year of
        # death that is not recorded leaves the joint return open too, which belongs to the year of the death.
        died, child_home = death_year(hh), spouses_home(profile, year)
        # Only a son, a daughter or a stepchild opens that status; a home for a foster child, or for one whom the other parent
        # claims by Form 8332, makes a head of household.
        able = any(m.makes_a_surviving_spouse for m in family(profile, year)) or bool(child_home) and not hh.dependents
        if able and child_home and _qss_window_open(hh, year):
            return ["qualifying_surviving_spouse", "single"], True
        if able and child_home is not False and (died is None or _qss_window_open(hh, year)):
            more.append("qualifying_surviving_spouse")
        if died is None and not restricted:
            more.append("married_filing_jointly")
        if child_home and kept is None:
            kept = opens_head(profile, year) is not False
        elif child_home is False:
            home_for = bool(opens_head(profile, year, other_than_spouses_child=True))
    # Unmarried. Head of household is offered only as the PRIMARY (headline) when the
    # qualifying-person test is confirmed True; otherwise single is the conservative
    # headline but HoH stays in the candidate list (with a dependent) so the range
    # still brackets the HoH outcome. A nonresident alien (1040-NR) cannot use HOH at
    # all, and a dual-status-year filer generally cannot either (Pub 519).
    if not restricted and kept:
        return ["head_of_household", "single", *more], True
    if not restricted and (against or home_for and kept is not False):
        return ["single", "head_of_household", *more], True
    return ["single", *more], True


_MFJ = "married_filing_jointly"
_MFS = "married_filing_separately"

_BOTTOM_LINE_LABEL = "Estimated refund (+) or amount owed (-)"
_TOO_LOW = "This bottom line likely UNDERSTATES your refund or overstates what you owe."
_DEPOSIT_EXCLUSION_LABEL = (
    "Less: US bank-deposit interest excluded (IRC 871(i)(2)(A) — not income to a nonresident)"
)
# JF5b (P-018, P-013): a dual-status year's nonresident part — Treas. Reg. 1.871-13(a)(1).
_DUAL_DEPOSIT_EXCLUSION_LABEL = (
    "Less: US bank-deposit interest received before the residency starting date excluded (IRC 871(i)(2)(A); "
    "Treas. Reg. 1.871-13(a)(1) — the nonresident part of a dual-status year)"
)

_JOINT_LIABILITY_CAVEAT = (
    "Filing jointly (MFJ) makes both spouses jointly and severally liable for the whole tax; "
    "filing separately (MFS) avoids that shared liability but usually costs more in tax. Weigh "
    "the dollar difference against the liability you take on."
)

# Mirrors intake.py's §6013(g)/(h) wording: a nonresident alien filing 1040-NR cannot
# use MFJ unless they elect to be treated as a U.S. resident, which taxes worldwide income.
# The election makes the COUPLE'S worldwide income taxable, so an elected-MFJ number is
# only meaningful when the nonresident spouse's foreign income is in the inputs. The
# shared worldwide-income-inputs warning is one fragment reused by every §6013 caveat
# direction (primary-filer-NRA, conditional, and NRA-spouse).
_WORLDWIDE_INPUT_WARNING = (
    "an elected-MFJ figure is only valid when the nonresident "
    "spouse's WORLDWIDE (foreign) income is included in the inputs — put it in the spouse "
    "snapshot's other_income — otherwise an MFJ-vs-MFS comparison overstates the MFJ advantage."
)

_SECTION_6013_CAVEAT = (
    "As a nonresident alien (Form 1040-NR) you cannot file jointly (MFJ); filing jointly "
    "requires electing under §6013(g)/(h) to treat the nonresident alien as a U.S. resident "
    "— which makes their worldwide income taxable. Showing married-filing-separately instead. "
    "If you weigh that election: " + _WORLDWIDE_INPUT_WARNING
)

# When residency is not yet computable for a visa holder, the 1040-NR restriction is conditional.
_SECTION_6013_CONDITIONAL_CAVEAT = (
    "If your residency result is nonresident alien, Form 1040-NR cannot use MFJ/HOH; filing "
    "jointly would then require electing under §6013(g)/(h) to treat the nonresident alien as a "
    "U.S. resident — which makes their worldwide income taxable. Confirm your residency to "
    "tighten this. Under that election any MFJ figure is only valid when the nonresident "
    "spouse's WORLDWIDE (foreign) income is included in the inputs (the spouse snapshot's "
    "other_income) — without it the MFJ-vs-MFS delta overstates the MFJ advantage."
)

# JF1b.2: the same conditional frame for a filer with no spouse on the facts (unmarried, or
# the marital status unanswered and no married status confirmed) — the election needs a
# spouse at year end, so it is not named; the 1040-NR restrictions are. Pub 519 (2025) ch. 5,
# read 2026-09-27: "Nonresident aliens cannot claim the standard deduction." and "You cannot
# file as head of household if you are a nonresident alien at any time during the tax year."
_NONRESIDENT_CONDITIONAL_CAVEAT = (
    "If your residency result is nonresident alien, you file Form 1040-NR and this figure — priced on resident "
    "rules until your residency is known — changes: Pub 519 ch. 5, \"Nonresident aliens cannot claim the standard "
    "deduction\", and \"You cannot file as head of household if you are a nonresident alien at any time during "
    "the tax year.\""
)

# A number that is not recorded may still exist: a spouse who works or worked here has an SSN. Pub 519 (2025), Frequently Asked
# Questions: "If your spouse does not have and is not eligible to get an SSN, they must apply for an individual taxpayer
# identification number (ITIN)."
_SPOUSE_NUMBER = (
    " No SSN or ITIN is recorded for your spouse. If your spouse has one, record it (household.spouse.tax_id).")
_SPOUSE_ITIN = "Only a spouse who has neither and cannot get an SSN applies for an ITIN"

# The OTHER direction of the same election (H1 follow-up): the PRIMARY filer is a US
# person / resident alien, and it is the SPOUSE who is (or may be) the nonresident.
# §6013(a)(1) bars a joint return when EITHER spouse is a nonresident alien absent the
# election, so MFJ stays a CANDIDATE here but only with the election + its trade-offs.
def _spouse_6013_caveat(
    direction: str, spouse_has_tin: bool, *, mfj_shown: bool = True, part_year: bool = False, joint: str | None = None,
    ask: str = "", split: bool = False,
) -> str:
    """Compose the NRA-spouse §6013(g)/(h) caveat: confirmed vs conditional lead, the
    shared worldwide-income-inputs warning, and the W-7/ITIN last mile when the spouse
    has no SSN/ITIN on file. ``mfj_shown`` False (a confirmed non-joint status) drops the
    'shown as a candidate' clause the figure would contradict (P-018). ``part_year``: the spouse's own dual-status year.
    ``joint``: the joint return's figure in words, where the estimate is the one without it. ``ask``: what settles whether the
    spouse was a nonresident, where that is open. ``split``: the spouse's own amounts are entered, and the spouse's separate
    return is in the estimate."""
    alone = "your two separate returns" if split else "the return without your spouse on it"
    lead = (
        "Your spouse's own residency result is NONRESIDENT alien"
        if direction == "nonresident"
        else "Your spouse was a nonresident alien for part of the year"
        if part_year
        else "Your spouse may be a nonresident alien (their residency is not confirmed)"
    )
    shown = "married-filing-jointly is shown as a candidate, but " if mfj_shown else ""
    if joint is not None and ask:
        lead = (
            f"This estimate is {alone}. Whether your spouse was a U.S. resident is not settled by what "
            f"is recorded. A joint return gives {joint}. It needs no choice if your spouse was a resident for the whole year. If "
            "not, both of you have to choose it, and nobody recorded that (residency_facts.section_6013_election). Record "
            f"{ask} to settle it. " + lead)
    elif joint is not None:
        lead = (
            f"This estimate is {alone}, because nobody recorded the choice that a joint return "
            f"needs here (residency_facts.section_6013_election). With that choice the joint return gives {joint}. " + lead)
    text = (
        f"{lead}: {shown}a joint return with a "
        "nonresident-alien spouse is only valid by electing under §6013(g)/(h) to treat the "
        "spouse as a U.S. resident — which makes the spouse's WORLDWIDE income taxable, and the "
        "election statement (signed by BOTH spouses) must be attached to the first joint return. "
        "If you weigh that election: " + _WORLDWIDE_INPUT_WARNING
    )
    if not spouse_has_tin:
        text += (
            _SPOUSE_NUMBER + " A joint return needs it. " + _SPOUSE_ITIN + ": "
            "Form W-7 is filed WITH the return, and the whole package mails to the IRS ITIN "
            "Operation in Austin, TX. On a married-filing-separately return, if your spouse doesn't have "
            "and isn't required to have an SSN or ITIN, enter 'NRA' in the entry space below the filing "
            "status checkboxes instead (Pub 501) — never in the spouse-SSN box (P-026)."
        )
    return text


def _section_6013_candidate_caveat(
    *, own_classification: str, kind: str, joint: int, spouse_class: str | None, spouse_needs_itin: bool,
    continuing_from: int | None = None,
) -> str:
    """The §6013(g)/(h) caveat when the election is a CANDIDATE for a nonresident or dual-status
    TAXPAYER (JF5b part 3b, P-018): the point is the no-election married-filing-separately
    return, and the married-filing-jointly candidate is the figure IF the couple makes the
    election — priced on resident rules — with the same worldwide-income, FICA, statement
    and W-7 caveats as the reverse couple's. ``spouse_class`` is the spouse's residency
    without the election ('us' for a declared U.S. person; None when not on file): the
    precondition cannot be judged without it, and the caveat says what to record."""
    dual = own_classification == "dual_status_candidate"
    own = "a DUAL-STATUS year (a nonresident alien for part of it)" if dual else "NONRESIDENT alien"
    point_return = (
        "the dual-status return and statement Pub 519 ch. 6 describes" if dual else "Form 1040-NR")
    effect, precondition, statement = residency.section_6013_texts(kind)
    record_spouse = (
        "record household.spouse.us_person (a U.S. citizen or green-card holder) or, if your spouse is not one, "
        "the spouse's visa timeline (household.spouse.immigration.visa_timeline) and days in the US "
        "(household.spouse.residency_facts.days_in_us), and rerun"
    )
    if spouse_class is None and dual:
        condition = (
            "Which choice it is turns on your spouse's residency at the end of the year, which is not on file: IRC "
            "6013(h) if your spouse is a U.S. citizen or resident then, IRC 6013(g) if your spouse is a nonresident "
            "alien (Pub 519 ch. 1: \"This includes situations in which one spouse is a nonresident alien at the "
            "beginning of the tax year, but a resident alien at the end of the year, and the other spouse is a "
            f"nonresident alien at the end of the year.\") — {record_spouse}. {precondition}"
        )
    elif spouse_class is None:
        condition = (
            "Whether you can make it is NOT settled on these facts: the choice needs a spouse who is a U.S. citizen or "
            "resident at the end of the year (Pub 519 ch. 1: \"If, at the end of your tax year, you are married and one "
            "spouse is a U.S. citizen or a resident alien and the other spouse is a nonresident alien, you can choose "
            "to treat the nonresident spouse as a U.S. resident.\"), and your spouse's residency is not on file — "
            f"{record_spouse}. If your spouse is a nonresident alien all year too, the election is available only if "
            "one of you makes the First-Year Choice (IRC 6013(g)(3), 7701(b)(4))."
        )
    elif spouse_class == "nonresident" and not dual:
        condition = (
            "On the recorded facts your spouse classifies nonresident too, which would rule the election out unless one of "
            "you makes the First-Year Choice (IRC 7701(b)(4)) — IRC "
            "6013(g)(3): it \"shall not apply for any taxable year if neither spouse is a citizen or resident of the "
            "United States at any time during such year\" — but one of the nonresident answers is not settled (it "
            "rests on a lookback year missing from the day counts, or on the prior-year return), so the candidate is "
            f"kept: record the missing facts and rerun. {precondition}"
        )
    else:
        condition = precondition
    text = (
        f"Your own residency result is {own}, and no §6013(g)/(h) election is recorded, so the point is married "
        f"filing separately WITHOUT it ({point_return}). {residency.SECTION_6013_NO_JOINT} Married-filing-jointly is "
        f"shown as a CANDIDATE ({_signed_dollars(joint)}, + refund / - owed): "
        + (f"the figure IF the election made for {continuing_from} is still in effect — a later year of it, so no new "
           "statement (check the box and enter the spouse's name) — "
           if continuing_from is not None else "the figure IF you and your spouse make the election — ")
        + "priced under RESIDENT rules for both spouses for the whole year: the standard deduction, the "
        "regular and preferential rates, NIIT evaluated (see the NIIT note), the credits a resident may claim, and "
        f"no IRC 871(i)(2)(A) deposit-interest exclusion. {effect} That figure is only valid when BOTH spouses' "
        "WORLDWIDE (foreign) income is in the inputs (other_income on each snapshot) — yours included: foreign "
        "income a nonresident's return leaves out becomes taxable under the election — otherwise the MFJ-vs-MFS "
        f"comparison overstates the MFJ advantage. {residency.SECTION_6013_FICA} "
        + ("" if continuing_from is not None else f"{statement} ") + condition
    )
    if spouse_needs_itin:
        # The joint return and the election statement name EACH spouse's TIN (Pub 519 ch. 1: "The name,
        # address, and TIN of each spouse") — whichever spouse is the nonresident.
        text += (
            _SPOUSE_NUMBER + " The joint return and the election statement need each spouse's "
            "TIN (Pub 519 ch. 1: \"The name, address, and TIN of each spouse\"). " + _SPOUSE_ITIN + ", with Form W-7, filed "
            "WITH the return."
        )
    return text + (
        " To price the election as your choice, record residency_facts.section_6013_election: true to elect (or if "
        "one made in an earlier year remains in effect), false to decline — and then the filing status."
    )


def _classified(imm, rf, year: int, **facts):
    """classify's answer on one person's facts, or None. Day counts that are missing and cannot change it are not needed for
    it; where they leave a dual-status or a nonresident year, never a full year's residence, it is the dual-status one, not
    settled (residency_profile.open_counts)."""
    result = residency_profile.classify_person(imm, rf, year, **facts)
    opened = residency_profile.open_counts(imm, rf, year, **facts) if result is None else None
    if opened is None:
        return result
    if len({r.classification_without_election for r in opened.answers}) > 1:
        return None   # under the election everybody is a resident, and the answer without it stays open
    if len(opened.possible) == 1:
        return next((r for r in opened.answers if not r.definitive), opened.answers[0])
    if "resident" in opened.possible:
        return None
    return opened.answers[0].model_copy(update={
        "definitive": False, "return_form": "undetermined", "open_questions": residency_profile.unrecorded(imm, rf, year),
        "reasons": [f"NOT SETTLED: with too few days in the U.S. in {year} it is a nonresident's year."]})


def _spouse_own_classification(profile: Profile, year: int) -> str | None:
    """The SPOUSE's residency from the spouse's OWN visa timeline and day counts, or None.

    None when the spouse is absent, a declared US person (no SPT applies), or has no
    facts that classify — never borrowed from the taxpayer, and never guessed. It
    ignores the §6013(g)/(h) election: callers that honor the election ask for it
    separately (it makes both spouses residents; this is the answer without it).
    :func:`_spouse_own_result` is the full result (its ``nonresident_may_flip``).
    """
    result = _spouse_own_result(profile, year)
    return result.classification if result is not None else None


def _departures(
    profile: Profile, year: int, classification: str | None, *, married: bool,
) -> tuple[date | None, date | None]:
    """The end of the last recorded status, yours and your spouse's, of a resident who may have left for good in ``year``
    (residency_profile.left_in_year)."""
    spouse = profile.household.spouse if married and profile.household is not None else None
    return (
        residency_profile.left_in_year(profile.immigration, profile.residency_facts, year, person=profile.identity)
        if classification == "resident" else None,
        residency_profile.left_in_year(spouse.immigration, spouse.residency_facts, year, person=spouse)
        if spouse is not None and _spouse_own_classification(profile, year) == "resident" else None)


def _spouse_own_result(profile: Profile, year: int):
    """The SPOUSE's own :class:`residency.ClassificationResult` (see
    :func:`_spouse_own_classification`), or None — so a caller can read
    ``nonresident_may_flip`` (JF5b.6), not only the string.

    The spouse has no prior-filings fact (PriorFilings is the taxpayer's; the Spouse
    model has no prior_filings), so the prior-year residency fact is None here — the
    classifier's reading without it.
    """
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    if sp is None or (sp.us_person is not None and sp.us_person.value is True):
        return None
    return _classified(sp.immigration, sp.residency_facts, year, person=sp)


def _spouse_nra_direction(profile: Profile, year: int) -> str | None:
    """Detect the US-person/RA-filer + NRA-spouse direction from the profile.

    Returns 'nonresident' when the spouse's OWN facts classify nonresident,
    'conditional' when the spouse is a declared non-US-person, or one with a visa
    history and no such answer, whose residency is not computable (unknown stays conditional — never asserted; a full classify
    is not attempted when the facts are absent), and None when there is no NRA
    direction (no spouse, a US-person spouse, or spouse facts classifying
    resident). Like :func:`_spouse_own_classification` it is the answer WITHOUT
    the §6013(g)/(h) election; estimate_refund drops the direction when the
    election is in effect (both spouses are then residents).
    """
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    if sp is None:
        return None
    if sp.us_person is not None and sp.us_person.value is True:
        return None
    classification = _spouse_own_classification(profile, year)
    if classification == "resident":
        return None
    if classification == "nonresident":
        return "nonresident"
    if classification == "dual_status_candidate":
        return "conditional"
    foreign = sp.us_person is not None and sp.us_person.value is False or (
        sp.immigration is not None and bool(sp.immigration.visa_timeline))
    return "conditional" if foreign else None


def _spouse_separate_return_note(
    profile: Profile, year: int, *, spouse_nonresident: bool, income: "IncomeSnapshot",
    deduction_method: str | None = None, assumed: bool = False, dual_status: bool = False, dual_point: bool = False,
    bracketed: bool = False, by_treaty: bool = False,
) -> str:
    """Which rules the spouse's SEPARATE (two-return MFS) return ran under, and why (P-018).

    Each spouse's separate return follows that spouse's OWN classification —
    Pub 519, Frequently Asked Questions: "If your spouse does not make this
    choice, you must file a separate return on Form 1040 or 1040-SR. Your spouse
    must file Form 1040-NR." — so a US
    citizen spouse of a nonresident gets the regular rates and (unless the
    couple itemizes — IRC 63(c)(6)(A)) the standard deduction, and a nonresident
    spouse of a resident gets none of them. ``deduction_method`` is the couple's
    method on the two returns ('itemize' / 'standard' / None when neither had
    itemized deductions to weigh). ``assumed``: the spouse's residency is unknown and the
    nonresident reading is the one a recorded decline rests on (P-018). ``dual_point`` (JF5b
    part 3b): the spouse's own dual-status year, priced under Pub 519 ch. 6 at the point. ``bracketed``: the
    range holds another reading of it, told in its own note. ``by_treaty``: it takes the standard deduction of a
    student from India.
    """
    sp = profile.household.spouse if profile.household is not None else None
    if dual_point:
        used = 0 if deduction_method == "standard" else (income.itemized_deductions or 0)
        decline = (
            " — the nonresident alien the recorded decline rests on is this spouse, a nonresident alien for part of "
            "the year" if assumed else ""
        )
        return (
            "The spouse's separate return was computed under Pub 519 ch. 6's DUAL-STATUS restrictions for the point, "
            "because the spouse's own visa timeline and day counts show a dual-status year (a nonresident alien before "
            f"the residency starting date, a resident after it){decline}: NO standard deduction "
            f"({_DUAL_STATUS_STANDARD_DEDUCTION} — ${used:,} of the spouse's itemized deductions used), "
            "married-filing-separately rates (Pub 519 ch. 6, Tax rates: a married dual-status filer who does not "
            "choose to file jointly \"must use the Tax Table column or Tax Computation Worksheet for married filing "
            f"separately\"), and no earned income or education credit ({_DUAL_STATUS_CREDITS}). It is a FULL-YEAR "
            "approximation — one snapshot: the preferential rates and NIIT are kept on the whole year's income (the "
            f"NIIT may be OVERSTATED: {_DUAL_STATUS_NIIT}), and nonresident-period U.S.-source income that is not "
            "effectively connected \"is subject to the flat 30% rate or lower treaty rate\" (Pub 519 ch. 6, How To "
            "Figure Your Tax), which is not split out here."
            + (" The range also prices that return for the whole year (the note on the spouse's residency)."
               if bracketed else "")
        )
    if spouse_nonresident:
        used = 0 if deduction_method == "standard" else (income.itemized_deductions or 0)
        if assumed and dual_status:
            because = (
                "the spouse's own facts show a dual-status year (a nonresident alien for part of it) and the recorded "
                "decline rests on a nonresident alien in the couple — you are a U.S. person or a resident — so the "
                "point prices the spouse's return as a nonresident's"
            )
        elif assumed:
            because = (
                "the recorded decline rests on a nonresident alien in the couple and you are a U.S. person or a "
                "resident, so the spouse of unknown residency is priced as the nonresident"
            )
        else:
            because = "what is recorded about the spouse's time in the U.S. makes them a nonresident alien"
        if assumed and dual_status:
            return (
                f"The spouse's separate return was computed under NONRESIDENT rules (Form 1040-NR), because "
                f"{because}. That approximates a dual-status year as a full-year nonresident's return — Pub 519 "
                f"ch. 6: \"You must file Form 1040 or 1040-SR if you are a dual-status taxpayer who becomes a "
                f"resident during the year and who is a U.S. resident on the last day of the tax year\" — so the "
                f"range also prices the resident reading."
            )
        deduction = ("the standard deduction by the tax treaty with India" if by_treaty else
                     "no standard deduction (\"Nonresident aliens cannot claim the standard deduction\", Pub 519 ch. 5 — "
                     f"${used:,} of the spouse's itemized deductions used)")
        return (
            f"The spouse's separate return was computed under NONRESIDENT rules (Form 1040-NR), because "
            f"{because} — without the "
            f"§6013(g)/(h) election, \"Your spouse must file Form 1040-NR\" (Pub 519, Frequently Asked "
            f"Questions): {deduction}, flat rates on investment income (Schedule NEC), and no NIIT."
        )
    if sp is not None and sp.us_person is not None and sp.us_person.value is True:
        why = "the spouse is a declared U.S. citizen or lawful permanent resident"
    elif _spouse_own_classification(profile, year) in ("resident", "dual_status_candidate"):
        why = "what is recorded about the spouse's time in the U.S. does not make them a nonresident alien"
    else:
        why = (
            "the spouse's own residency is not established (no visa timeline and day counts that classify them) — "
            "if the spouse is a nonresident alien, their Form 1040-NR takes no standard deduction (\"Nonresident "
            "aliens cannot claim the standard deduction\", Pub 519 ch. 5), so record "
            f"{_residency_ask(profile, year, spouse=True)} and rerun"
        )
    deduction = (
        "their own itemized deductions — the couple itemizes, so the standard deduction is zero on both returns "
        "(IRC 63(c)(6)(A); see the married-filing-separately deduction note)"
        if deduction_method == "itemize"
        else "the standard deduction"
    )
    return (
        f"The spouse's separate return was computed under RESIDENT rules (Form 1040 — {deduction}, and the "
        f"regular and preferential rates), not under your nonresident classification: each spouse's separate "
        f"return follows that spouse's OWN residency, and {why}."
    )


# IRC 63(c)(6) (uscode.house.gov) and Pub 501 (2025), Married persons who filed separate
# returns — read 2026-09-25. The two separate returns of a married couple share one
# deduction method; the estimate prices both and keeps the better total.
_MFS_DEDUCTION_LAW = (
    "IRC 63(c)(6): \"In the case of- (A) a married individual filing a separate return where either spouse "
    "itemizes deductions, (B) a nonresident alien individual, ... the standard deduction shall be zero.\" Pub "
    "501: \"You and your spouse can use the method that gives you the lower total tax, even though one of you "
    "may pay more tax than you would have paid by using the other method. You both must use the same method of "
    "claiming deductions. If one itemizes deductions, the other should itemize because the other spouse won't "
    "qualify for the standard deduction.\" Itemizing is itself an election — IRC 63(e)(1): \"Unless an "
    "individual makes an election under this subsection for the taxable year, no itemized deduction shall be "
    "allowed for the taxable year\" — so a nonresident spouse's Form 1040-NR may claim none, which is the "
    "'neither itemizes' method."
)


def _mfs_deduction_method_note(
    method: str, self_income: "IncomeSnapshot", spouse_income: "IncomeSnapshot", *,
    self_nonresident: bool, spouse_nonresident: bool, self_dual: bool = False, spouse_dual: bool = False,
) -> str:
    """Disclose the couple's deduction method on the two-return MFS pair (IRC 63(c)(6)(A)).
    ``self_dual`` / ``spouse_dual``: that return is a dual-status year's, which has no standard
    deduction either (Pub 519 ch. 6 — JF5b)."""
    no_sd = {
        "nra": " (a nonresident alien has no standard deduction, so its Form 1040-NR claims none)",
        "dual": " (a dual-status year has no standard deduction — Pub 519 ch. 6 — so that return claims none)",
    }
    rows = [
        ("your", self_income, "nra" if self_nonresident else "dual" if self_dual else None),
        ("the spouse's", spouse_income, "nra" if spouse_nonresident else "dual" if spouse_dual else None),
    ]
    if method == "itemize":
        amounts = " and ".join(f"${snap.itemized_deductions or 0:,} on {who} return" for who, snap, _ in rows)
        chosen = (
            f"BOTH ITEMIZE — each separate return deducts its own itemized deductions ({amounts}) and neither "
            "takes the standard deduction."
        )
    else:
        forgone = [
            f"{who} ${snap.itemized_deductions:,} of itemized deductions" + (no_sd[kind] if kind else "")
            for who, snap, kind in rows
            if (snap.itemized_deductions or 0) > 0
        ]
        chosen = (
            "NEITHER ITEMIZES — each resident return takes the standard deduction, so "
            + " and ".join(forgone)
            + " go unused."
        )
    return (
        "Married filing separately (two returns): the couple uses ONE deduction method. "
        f"{_MFS_DEDUCTION_LAW} Both methods were priced and the better combined total is shown: {chosen}"
    )


def _treaty_cross_check(
    country: str, treaty_amount: int, year: int, knowledge_dir, total_wages: int = 0
) -> str | None:
    """Cross-check the entered treaty-exempt amount against the country's student-wage rule.

    Returns an ASSUMPTION string when the amount is not fully supported as
    student WAGES (it exceeds the country's dollar limit, or the country has
    no wage exclusion at all) — never a hard block, because scholarship /
    payments-from-abroad components are legitimately exempt without the wage
    limit. ``total_wages`` (snapshot wages, spouse-combined) matters for the
    de-minimis countries: their rule is an all-or-nothing cliff on TOTAL
    employment remuneration, so a partial claim under the threshold is still
    unsupported when total wages exceed it. Returns None when the country is
    not a shipped treaty pack (the generic trust-the-agent disclosure stands
    alone) or the amount is within the wage limit.
    """
    try:
        check = treaty_benefit(country, "student_wages", treaty_amount, year=year, knowledge_dir=knowledge_dir)
    except FileNotFoundError:
        return None  # country not shipped — keep today's generic disclosure only
    if check.taxable_remainder <= 0:
        # Within the claimed-amount rule. But a de-minimis country's rule (Canada
        # Art. XV) is an ALL-OR-NOTHING CLIFF on TOTAL US employment remuneration,
        # not a cap on the claimed portion (final-review finding).
        try:
            pack = load_treaty(country, base_dir=knowledge_dir)
        except (FileNotFoundError, ValueError):
            return None
        dm = pack.employment_de_minimis
        has_wage_limit = pack.student is not None and pack.student.compensation_limit is not None
        if dm is not None and dm.amount is not None and not has_wage_limit and total_wages > dm.amount:
            return (
                f"Treaty cross-check ({pack.country}): the {dm.article} ${dm.amount:,} rule is "
                f"ALL-OR-NOTHING on TOTAL US employment remuneration — the wages entered "
                f"(${total_wages:,}) exceed it, so NO part of them is exempt under that rule (the "
                f"${treaty_amount:,} entered as treaty-exempt is unsupported as wages); only the "
                f"treaty's alternative test (183-day/employer/PE) could exempt them. Validate with "
                f"the calc op treaty_benefit before relying on this estimate."
            )
        return None
    if check.exempt_amount > 0:
        # A dollar limit exists (China $5,000 / Korea $2,000) and the entry exceeds it.
        return (
            f"${treaty_amount:,} entered as treaty-exempt EXCEEDS the {check.country} student-wage limit — "
            f"{check.limits_applied[0]} — confirm the breakdown before filing: scholarship grants and "
            f"payments from abroad are SEPARATELY exempt without that limit (so a mixed amount can be "
            f"legitimate), but wages beyond it are not. Validate each component with the calc op "
            f"treaty_benefit (income_class 'scholarship' / 'payments_from_abroad')."
        )
    return (
        f"Treaty cross-check ({check.country}): the ${treaty_amount:,} entered as treaty-exempt is NOT "
        f"supported as student WAGES by the {check.country} treaty pack. {check.work}"
    )


def _treaty_reporting_text(
    year: int, classification: str | None, declared_us_person: bool, knowledge_dir
) -> str:
    """Where treaty-exempt income is reported, branched on residency (P-016).

    A nonresident reports it on Schedule OI item L and the Form 1040-NR
    treaty-exempt line. A resident alien files Form 1040, which has no
    Schedule OI: Pub 519 ch. 9 ('Resident Aliens') pairs the income on its
    usual line, when an information return (W-2, 1042-S, 1099) reported it as
    taxable, with the amount claimed "in parentheses" on Schedule 1's
    other-income line, "Exempt income", the treaty country and the article —
    the parenthetical offsets that inclusion, which is how this estimate
    models it (the income in full, the exempt amount subtracted).
    Resident means a computed 'resident' classification. A profile with no
    computed classification that declares a US person files Form 1040 too,
    but it may be a US CITIZEN, whom the saving clause keeps taxable, so its
    text says "Form 1040" (not "a resident alien's") and carries that caveat.
    A dual-status candidate or an unknown residency gets both, conditionally.
    Each line is read off the year's face through ``form_line``.
    """
    nonresident = (
        f"on Form 1040-NR, Schedule OI item L and Form 1040-NR line "
        f"{form_line(year, 'f1040nr.treaty_exempt', base_dir=knowledge_dir)} (attach the 1042-S when one "
        f"was issued)"
    )
    entry = (
        f"when a W-2, 1042-S, 1099 or other information return reported the income as taxable, the income "
        f"stays on its usual line AND the amount claimed is entered IN PARENTHESES on Schedule 1 line "
        f"{form_line(year, 'sched1.other_income', base_dir=knowledge_dir)} (Schedule 1 (Form 1040), other "
        f"income), with \"Exempt income,\" the treaty country and the article — the parenthetical offsets "
        f"that inclusion, as this estimate models it (Pub 519 ch. 9, 'Resident Aliens'); income no "
        f"information return reported may instead be left off the return, and is then not also entered in "
        f"parentheses"
    )
    exception = (
        "generally keeps a treaty benefit only through a saving-clause exception, and no Form 8833 is needed "
        "for a student, trainee or teacher article (Pub 519 ch. 9, Form 8833 exception 2)"
    )
    resident = f"on a resident alien's Form 1040: {entry}; a resident {exception}"
    if classification == "resident":
        return (
            f"On the return it is reported {resident} — Schedule OI and the Form 1040-NR treaty line belong "
            f"to a NONRESIDENT's return, not this one."
        )
    if classification is None and declared_us_person:
        return (
            f"This profile declares a US person with no residency computed, so the return is Form 1040: {entry}. "
            f"If the filer is a US CITIZEN, the treaty exemption generally does not apply at all — the saving "
            f"clause \"preserves or 'saves' the right of the United States to tax its citizens and residents "
            f"as if the tax treaty had not come into effect\" (Pub 519 ch. 9), and every shipped treaty "
            f"pack's student and teacher exception excludes US citizens (the calc op treaty_benefit quotes "
            f"each exception); a resident alien {exception}. Schedule OI and the Form "
            f"1040-NR treaty line belong to a NONRESIDENT's return, not this one."
        )
    if classification == "nonresident":
        return f"On the return it is reported {nonresident}."
    why = (
        "this is a dual-status candidate year: one return plus a statement for the other part of the "
        "year (Pub 519 ch. 6), each part under its own rules"
        if classification == "dual_status_candidate"
        else "this profile's residency is not established"
    )
    return (
        f"Where it is reported depends on residency ({why}): as a NONRESIDENT, {nonresident}; as a "
        f"RESIDENT alien, {resident}."
    )


def _spouse_has_tin(profile: Profile) -> bool:
    """True when a real spouse SSN/ITIN is on file.

    The answer 'NRA' is the no-TIN marker the profile may hold as a fact; on the form it
    goes in the MFS entry space, never the spouse-SSN box (P-026)."""
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    if sp is None or sp.tax_id is None or not sp.tax_id.value:
        return False
    return str(sp.tax_id.value).strip().upper() != "NRA"


# A dual-status year with no §6013(g)/(h) election (JF5b.2, P-018). Pub 519 (2025) ch. 6,
# Restrictions for Dual-Status Taxpayers and Tax Credits and Payments; ch. 1, Dual-Status
# Aliens and Choosing Resident Alien Status; IRC 32(c)(1)(D), 25A(g)(7), 22(f); Treas. Reg.
# 1.1411-2(a)(2)(ii) — read 2026-09-27. The point prices the restrictions; the range's other
# end is the full-year-resident figure, only where some route could make it lawful.
_DUAL_STATUS_STANDARD_DEDUCTION = (
    "\"You cannot use the standard deduction allowed on Form 1040 or 1040-SR. However, you can itemize any "
    "allowable deductions.\""
)
_DUAL_STATUS_CREDITS = (
    "\"You cannot claim the education credits, EIC, or credit for the elderly or the disabled unless you are "
    "married and you choose to be treated as a resident\" for the whole year by filing jointly (Pub 519 ch. 6; "
    "IRC 32(c)(1)(D), 25A(g)(7), 22(f))"
)
_DUAL_STATUS_NIIT = (
    "Treas. Reg. 1.1411-2(a)(2)(ii): \"The only income the individual must take into account for purposes of "
    "section 1411 is the income he or she receives during the portion of the year for which he or she is "
    "treated as a resident of the United States.\""
)
_DUAL_STATUS_TWO_RULES = (
    "Treas. Reg. 1.871-13(a)(1) figures a dual-status year \"under two different sets of rules, one relating to "
    "resident aliens for the period of residence and the other relating to nonresident aliens for the period of "
    "nonresidence\""
)
_DUAL_STATUS_ELECTION_ENDS = (
    "A §6013(g)/(h) election ENDS it: Treas. Reg. 1.871-13(a)(1) — \"This section does not apply to alien "
    "individuals treated as residents for the entire taxable year under section 6013 (g) or (h).\""
)


class _DualRoutes(NamedTuple):
    """Which routes could make a dual-status year's full-year-resident figure lawful (JF5b.2)."""

    prior_year: bool      # (i) nothing recorded rules out a residence in the year before
    married: str | None   # (ii) 'married' / 'unanswered' — the election is open; None = closed
    prior_form: str | None
    declined: bool
    # JR1 review, round 2 (TR-9): the prior year's own First-Year Choice was open on the recorded timeline and
    # day counts — those facts are already recorded, so they are not what settles route (i).
    prior_choice_open: bool = False
    prior_settled: bool = False     # the recorded statuses and days of the year before, not its return, closed route (i)
    prior_days: int | None = None   # its recorded days
    prior_ask: str = ""             # the facts not recorded that would settle route (i), in words

    def resident_figure_open(self, *, joint_candidate: bool) -> bool:
        """The same status under resident rules is lawful by some route: (i), or (ii) when the
        election's joint figure is not priced as its own candidate (JF5b part 3b — then route
        (ii) points at that candidate). (iii), the dates on the timeline, is always named but
        never opens the range alone."""
        return self.prior_year or (self.married is not None and not joint_candidate)


def _facts_in_words(questions: Iterable[str], *, spouse: bool = False) -> str:
    """Open intake questions on residency as facts to record, each with the profile field that holds it."""
    whose, at = ("the spouse's", "household.spouse.") if spouse else ("your", "")
    asked = list(dict.fromkeys(questions))
    years = [q.rsplit(".", 1)[1] for q in asked if q.startswith("residency.days_in_us.")]
    listed = " and ".join([", ".join(years[:-1]), years[-1]] if len(years) > 1 else years)
    facts = [f"{whose} days in the U.S. in {listed} ({at}residency_facts.days_in_us)"] if years else []
    if "immigration.first_us_entry" in asked:
        facts.append(f"{whose} first entry into the U.S. ({at}immigration.first_us_entry)")
    if "immigration.visa_timeline" in asked:
        facts.append(f"every U.S. status {'the spouse has' if spouse else 'you have'} held, with its dates "
                     f"({at}immigration.visa_timeline)")
    return " and ".join(facts)


def _timeline_problem_in_words(problem: str, *, spouse: bool = False) -> str:
    """What the residency engine cannot read in a visa timeline (its own message), as a fact to record; '' for another
    message."""
    whose, at = ("the spouse's", "household.spouse.") if spouse else ("your", "")
    field = f"({at}immigration.visa_timeline)"
    quoted = re.search(r"status (['\"])(.+?)\1", problem)
    status = quoted.group(2) if quoted else "a status"
    if "is ambiguous for the exempt-individual rules" in problem:
        letter = status[:1].upper()
        paper = " (box 4 of Form DS-2019 says which)" if letter == "J" else ""
        kind = re.match(r"([jq])-?([123])(?!\d)", status.strip().lower())
        family = {"j2": "J-1", "q3": "Q-2"}.get("".join(kind.groups())) if kind is not None else None
        if family is not None:   # the husband, wife or child of the exchange visitor, whose program decides (Pub 519 ch. 1)
            own = f"{letter}-{kind.group(2)}"
            return (f"whether the {family} holder through whom {'the spouse has' if spouse else 'you have'} {own} status was a "
                    f"student or a teacher, researcher or trainee{paper}, in {whose} {own} status itself, for example "
                    f"'{own} student' or '{own} researcher' {field},")
        return (f"whether {whose} {status} status was that of a student or of a teacher, researcher or trainee{paper}, in the "
                f"status itself, for example '{letter}-1 student' or '{letter}-1 researcher' {field},")
    if "names a WORK AUTHORIZATION" in problem:
        return f"the status behind '{status}', which is a permission to work and no status, for example 'F-1 OPT' {field},"
    if (alone := re.search(r"reports (\d+) day\(s\) present in (\d{4}) but the visa timeline", problem)) is not None:
        count, in_year = alone.groups()
        return (f"{whose} U.S. status in {in_year}, with its dates ({at}immigration.visa_timeline: {count} days in the U.S. are "
                f"recorded for {in_year} and no status)")
    if "foreign government-related" in problem:
        return f"{whose} days in the U.S. without the days in {status} status, which do not count ({at}residency_facts.days_in_us)"
    if "first_day_present" in problem:
        return (f"{whose} first day in the U.S. in the year so that it agrees with the day count and the statuses "
                f"({at}residency_facts.first_day_present)")
    return ""


def _residency_ask(profile: Profile, year: int, *, spouse: bool = False) -> str:
    """What to record so that your residency, or your spouse's, can be judged: the facts that are missing or that the
    residency engine cannot read, no others."""
    person = profile.household.spouse if spouse and profile.household is not None else None if spouse else profile
    imm, facts = getattr(person, "immigration", None), getattr(person, "residency_facts", None)
    problem = residency_profile.classify_problem(
        imm, facts, year, person=person if spouse else profile.identity,
        prior_year_resident=None if spouse else _prior_year_resident(profile, year),
        prior_year_return_form=None if spouse else _prior_year_form(profile, year)) or ""
    asks = [_facts_in_words(residency_profile.unrecorded(imm, facts, year), spouse=spouse),
            _timeline_problem_in_words(problem, spouse=spouse)]
    return " and ".join(a for a in asks if a) or (
        f"what is wrong or left out in {'the spouse' if spouse else 'your'}{chr(39) + 's' if spouse else ''} visa timeline and "
        "days in the U.S.")


def _year_before(profile: Profile, year: int, *, spouse: bool = False) -> tuple[bool, str]:
    """(whether the recorded days settle that you — or your spouse — were not a U.S. resident at any time in ``year`` - 1,
    the facts that would settle it, in words). A joint return under the §6013(g)/(h) election for that year leaves it
    open: the law read does not say whether such a year counts as residence (residency.prior_year_election_reason)."""
    person = (profile.household.spouse if profile.household is not None else None) if spouse else profile.identity
    source = person if spouse else profile
    settled, asks = residency_profile.settled_nonresident(
        getattr(source, "immigration", None), getattr(source, "residency_facts", None), year - 1, person=person)
    return settled and _prior_year_form(profile, year) != "1040_with_6013_election", _facts_in_words(asks, spouse=spouse)


def _dual_status_routes(profile: Profile, year: int, *, declined: bool) -> _DualRoutes:
    """The routes open on the recorded facts for a dual-status year (JF5b.2, P-018).

    (i) A prior-year resident is a resident from January 1 (Pub 519 ch. 1, "Residency
    during the preceding year"), so the year is not dual-status — open unless the
    prior-year fact is recorded False (a Form 1040-NR) or the recorded days settle it
    (_year_before). (ii) The §6013(g)/(h) election
    (Pub 519 ch. 6: "the rules of this chapter do not apply to you for that year") needs a
    spouse at year end — "If you are single at the end of the year, you cannot make this
    choice." (Pub 519 ch. 1) — so it is open when the household is married for the year
    (or the marital status is unanswered with a confirmed married status), 'unanswered'
    when neither the marital status nor a status is on file, and closed after a recorded
    DECLINE (the user's explicit fact) or on facts with no spouse. (iii) Wrong dates on the
    visa timeline is a labeled judgment the caveat always names.
    """
    prior = _prior_year_resident(profile, year)
    marital, status = _marital(profile), _confirmed_status(profile)
    married: str | None = None
    if not declined:
        if marital == "married" or (marital is None and status in _MARRIED_STATUSES):
            married = "married"
        elif _married_for_year(profile, year):
            married = "death_year"   # widowed in the tax year: not ruled out, never asserted
        elif marital is None and status is None:
            married = "unanswered"
    imm, rf = profile.immigration, profile.residency_facts
    choice_open = residency.prior_year_choice_was_open(
        list(imm.visa_timeline) if imm is not None else [], residency_profile.days_by_year(rf), year,
    )
    settled, ask = _year_before(profile, year) if prior is None else (False, "")
    return _DualRoutes(prior_year=prior is not False and not settled, married=married,
                       prior_form=_prior_year_form(profile, year), declined=declined, prior_choice_open=choice_open,
                       prior_settled=settled, prior_days=residency_profile.days_by_year(rf).get(year - 1), prior_ask=ask)


def _not_resident_before(routes: _DualRoutes, year: int) -> str:
    """What closed route (i): the recorded days of the year before, or its recorded return."""
    if not routes.prior_settled:
        return (f"your {year - 1} return is recorded as '{routes.prior_form}' (prior_filings.return_forms — read as not a "
                f"U.S. resident in {year - 1}, so residency starts partway through {year})")
    if routes.prior_days is not None and routes.prior_days < 31:
        why = (f"you were in the U.S. on {routes.prior_days} days of {year - 1} and no green card is recorded for it, so "
               f"you were not a U.S. resident then (without a green card that takes at least 31 days: IRC "
               f"7701(b)(3)(A)(i) and (4)(A)(iv)(I))")
    else:
        why = f"the statuses and days recorded make {year - 1} a nonresident year (IRC 7701(b)(1)(A) and (3))"
    return f"{why}, and residency starts partway through {year}"


def _prior_year_route(routes: _DualRoutes, year: int) -> str:
    """Route (i) in words: what would make you a resident from January 1 of ``year``, and the facts that settle it."""
    form, last = routes.prior_form, year - 1
    recorded = f"(i) your {last} return is recorded as '{form}'"
    election = f"if the election is still in effect for {year}, record residency_facts.section_6013_election true"
    why = "not filing says nothing about residency"
    settles = [routes.prior_ask] if routes.prior_ask else []
    if form in ("1040", "dual_status"):
        lead, settle = f"{recorded} (a U.S. resident then)", ""
    elif form is None:
        lead = f"(i) you were a U.S. resident during {last}"
        settle = f" — record {', or '.join([*settles, f'the return you filed for {last} in prior_filings.return_forms'])}"
    else:
        if form == "1040_with_6013_election":
            why = "a joint return under the election is not read as residency"
        lead = f"{recorded}, which does not settle {last}'s residency ({why}) — if you were in fact a U.S. resident during {last}"
        # JR1 review, round 2 (TR-9): on the First-Year-Choice path the timeline and days are recorded; which election
        # the joint return made is what decides — the residency reason says how.
        settle = (
            f" — the recorded visa timeline and days do not settle it: {last} was a nonresident year with the First-Year "
            "Choice open, so it turns on whether that joint return made the IRC 6013(h) choice with the First-Year "
            f"Choice (see the residency reason); {election}" if routes.prior_choice_open
            else f" — record {settles[0]} to settle it" if settles
            else f" — {election}" if form == "1040_with_6013_election" else "")
    return (f"{lead}: you are then a resident from January 1 of {year} and the year is not dual-status (Pub 519 ch. 1: "
            "\"If you were a U.S. resident during any part of the preceding calendar year and you are a U.S. resident for "
            "any part of the current year, you will be considered a U.S. resident at the beginning of the current "
            f"year.\"){settle}")


_DS_OUT_OF_SCOPE_FIELDS = (
    "interest", "dividends", "capital_gain_long", "capital_gain_short", "self_employment_net",
    "retirement_income_taxable", "social_security_benefits", "other_income", "treaty_exempt_income",
    "student_loan_interest_paid", "pre_agi_adjustments", "qualified_tips", "qualified_overtime_premium",
    "car_loan_interest", "aotc_qualified_expenses", "dependent_care_expenses", "aca_premiums", "aca_aptc",
    "foreign_tax_paid",
)


def _dual_status_scope(profile: Profile, year: int, income: "IncomeSnapshot") -> "dual_status.ScopeCheck":
    """calc op dual_status_return's bounds on the profile (dual_status.profile_scope) and on this snapshot: any
    income, adjustment or credit input beyond W-2 wages, or Medicare wages over the Additional Medicare threshold."""
    other = [f for f in _DS_OUT_OF_SCOPE_FIELDS if getattr(income, f, 0)]
    if getattr(income, "retirement_distributions", None):
        other.append("retirement_distributions")
    scope = dual_status.profile_scope(profile, year, other_income=other)
    status = _confirmed_status(profile)
    limit = {"single": 200_000, "married_filing_separately": 125_000}.get(status or "single", 200_000)
    medicare = (_whole(w.medicare_shown for w in income.w2s) if income.w2s else income.medicare_wages) or income.wages
    if medicare and medicare > limit:
        scope.failed.append(f"Medicare wages {medicare:,} over {limit:,}: the Additional Medicare Tax (Form 8959) for "
                            f"a dual-status year is not worked")
    return scope


def _dual_status_lead(year: int, scope: "dual_status.ScopeCheck | None") -> str:
    """The dual-status caveat's first words (P-045 audit): a full-year approximation either way; inside calc op
    dual_status_return's bounds it names that op as the preparer, outside them NOT SUPPORTED with the failed bound."""
    if scope is not None and scope.in_scope:
        pending = (" Before running it, record: " + "; ".join(scope.pending) + ".") if scope.pending else ""
        return (
            "FULL-YEAR APPROXIMATION, not the dual-status return — on the recorded facts this TY2025 year is inside "
            "calc op dual_status_return's bounds (" + dual_status.SCOPE + "): that op prepares the split-year Form 1040 "
            "and Form 1040-NR statement whose figures are filed, not these." + pending + " "
            + dual_status.PAPER_ONLY + " "
        )
    failed = "; ".join(scope.failed) if scope is not None else f"TY{year} not checked against the bounds"
    return (
        "NOT SUPPORTED: full-year approximation — outside calc op dual_status_return's TY2025 wage-only bounds ("
        + failed + "), taxfill does not prepare this dual-status return (use a paid preparer or follow Pub 519 ch. 6 "
        "by hand). "
    )


def _dual_status_caveat(
    year: int, primary: str, *, itemized_used: int, routes: _DualRoutes, resident_reading: int | None,
    niit: bool, married: bool = False, confirmed: bool = False, otherwise_bracketed: bool = False,
    marital_unanswered: bool = False, hoh_not_priced: bool = False, joint_candidate: int | None = None,
    scope: "dual_status.ScopeCheck | None" = None,
) -> str:
    """The dual-status caveat: the point (Pub 519 ch. 6's restrictions), the approximation it
    is, and the range — the full-year-resident figure with the route that would make it
    lawful, or why no route is open (JF5b.2, P-018). ``joint_candidate`` (JF5b part 3b): the
    married-filing-jointly candidate's bottom line — the §6013(g)/(h) election's joint figure,
    priced on its own, so route (ii) points at it instead of the same status under resident
    rules."""
    if primary == _MFS:
        rates = (
            "married-filing-separately rates (Pub 519 ch. 6, Tax rates: a married dual-status filer who does not "
            "choose to file jointly \"must use the Tax Table column or Tax Computation Worksheet for married filing "
            "separately\")"
        )
    elif married:
        # Pub 519 ch. 6 names the column for a MARRIED dual-status filer whatever status is priced.
        why = "it is the confirmed status" if confirmed else "it is the status priced here"
        rates = (
            f"the {primary} rates as priced, because {why} — but Pub 519 ch. 6, Tax rates, names married filing "
            "separately for a married dual-status filer who does not choose to file jointly: \"You cannot use the "
            "Tax Table column or Tax Computation Worksheet for married filing jointly or single. However, you may be "
            "able to file as single if you lived apart from your spouse during the last 6 months of the year and you "
            "are a: • Married resident of Canada, Mexico, or South Korea; or • Married U.S. national.\""
        )
    elif primary == "head_of_household":
        rates = (
            "the head_of_household rates as priced, only because that status is confirmed — Pub 519 ch. 6: \"You "
            "cannot use the head of household Tax Table column or Tax Computation Worksheet.\" (single is the "
            "column left for an unmarried filer)"
        )
    elif primary == "single" and marital_unanswered:
        rates = (
            "single rates IF you are unmarried (household.marital_status is not answered) — a married dual-status "
            "filer who does not choose to file jointly \"must use the Tax Table column or Tax Computation Worksheet "
            "for married filing separately\" (Pub 519 ch. 6, Tax rates)"
        )
    elif primary == "single":
        rates = (
            "single rates — an inference: ch. 6 names the rate column only for a married filer, and it bars the "
            "joint return and head of household, which leaves single"
        )
    else:
        rates = f"the {primary} rates as priced (ch. 6 names the rate column only for a married filer)"
    # JF1b.2: the election is a married couple's choice, so an unmarried filer's caveat never
    # names it (no spouse at year end on these facts, and no recorded decline).
    unmarried = routes.married is None and not routes.declined and not married
    text = (
        # JR1 (P-043): every dual-status figure is labeled, first, as a full-year approximation and never the return;
        # P-045 audit: with the route — calc op dual_status_return inside its TY2025 wage-only bounds, or NOT SUPPORTED
        # with the bound that failed.
        _dual_status_lead(year, scope)
        + "Your residency result flags a DUAL-STATUS year — a nonresident alien before the residency starting date "
        "and a resident after it (Pub 519 ch. 1: \"You are a nonresident alien for the part of the year before that "
        "date.\")" + ("" if unmarried else " — and no §6013(g)/(h) election is recorded") + ". The point applies "
        "Pub 519 ch. 6, Restrictions for "
        f"Dual-Status Taxpayers: NO standard deduction ({_DUAL_STATUS_STANDARD_DEDUCTION} — ${itemized_used:,} of "
        f"itemized deductions used); no joint return and no head of household; {rates}; and no earned income credit, "
        f"education credit or credit for the elderly or the disabled — {_DUAL_STATUS_CREDITS}; the elderly credit is "
        "not modeled here at all. Every number is still a FULL-YEAR approximation — one snapshot for the whole "
        "year, where the real return is a split-year Form 1040 + Form 1040-NR (one of them the statement for the "
        "other part of the year): resident-period income from all sources and nonresident-period effectively "
        "connected income are taxed at the graduated rates, while nonresident-period U.S.-source income that is "
        "not effectively connected \"is subject to the flat 30% rate or lower treaty rate. You cannot take any "
        "deductions against this income.\" (Pub 519 ch. 6, How To Figure Your Tax). This estimate splits nothing "
        "by period except the deposit interest recorded in bank_deposit_interest_nonresident_period."
    )
    if niit:
        text += (
            " NIIT is figured on the whole year's investment income (less any deposit interest recorded as received "
            "before the residency starting date), but " + _DUAL_STATUS_NIIT
            + " — so the NIIT here may be OVERSTATED."
        )
    joint_cond = {
        "unanswered": "IF you are married at the end of the year (household.marital_status is not answered)",
        "death_year": (
            "IF the choice is open in the year of your spouse's death (Pub 501: \"If your spouse died during the "
            "year, you are considered married for the whole year for filing status purposes\" — this estimate does "
            "not decide it)"
        ),
    }.get(routes.married or "", "you are married at the end of the year")
    joint_route = None if joint_candidate is None else (
        f"(ii) {joint_cond} and you and your spouse choose the §6013(g)/(h) election to be "
        "treated as U.S. residents for the whole year — a JOINT return that makes worldwide income taxable (Pub 519 "
        "ch. 6: \"If you are married and choose to be a nonresident spouse treated as a resident, as explained in "
        "chapter 1, the rules of this chapter do not apply to you for that year.\"): that is the married-filing-"
        f"jointly CANDIDATE, the election's joint figure ({_signed_dollars(joint_candidate)}, + refund / - owed — "
        "the §6013(g)/(h) candidate caveat gives its terms)"
    )
    if resident_reading is not None:
        opened: list[str] = []
        if routes.prior_year:
            opened.append(_prior_year_route(routes, year))
        if routes.married is not None and joint_route is None:
            cond = {
                "married": "you are married at the end of the year",
                "unanswered": "IF you are married at the end of the year (household.marital_status is not answered)",
                "death_year": (
                    "IF the choice is open in the year of your spouse's death (Pub 501: \"If your spouse died during "
                    "the year, you are considered married for the whole year for filing status purposes\" — this "
                    "estimate does not decide it)"
                ),
            }[routes.married]
            opened.append(
                f"(ii) {cond} and you and your spouse choose the §6013(g)/(h) election to be treated as U.S. "
                "residents for the whole year — a JOINT return that makes worldwide income taxable (Pub 519 ch. 6: "
                "\"If you are married and choose to be a nonresident spouse treated as a resident, as explained in "
                "chapter 1, the rules of this chapter do not apply to you for that year.\"); this end of the range is "
                "the same status under resident rules, not the joint figure — record "
                "residency_facts.section_6013_election to price the election"
            )
        text += (
            " The range ALSO prices the full-year-resident figure — the same inputs under resident rules for the "
            f"whole year, with the standard deduction and the credits ({primary}: {_signed_dollars(resident_reading)}, "
            "+ refund / - owed). It is lawful only by one of these routes: " + "; ".join(opened)
            + "; or (iii) the dates on the visa timeline are wrong (the dual-status flag rests on them — a labeled "
            "judgment)."
            + (" That end prices the same statuses as the point: head of household, which a full-year resident with "
               "a qualifying person may use, is not priced here." if hoh_not_priced else "")
            + (f" The other route is priced as its own figure: {joint_route}." if joint_route is not None else "")
        )
    elif joint_route is not None:
        text += (
            " No route to the standard deduction on THIS return is open on these facts: "
            f"{_not_resident_before(routes, year)} — unless the dates on the visa "
            f"timeline are wrong. The one route to resident rules is {joint_route}, which the range includes."
        )
    else:
        why = (
            "the §6013(g)/(h) election is recorded as DECLINED"
            if routes.declined
            else "you are not married at the end of the year on these facts, so no joint-return choice opens resident "
            "rules (Pub 519 ch. 1: \"If you are single at the end of the year, you cannot make this choice.\")"
            if unmarried
            else "the §6013(g)/(h) election needs a spouse at the end of the year and none is on these facts (Pub 519 "
            "ch. 1: \"If you are single at the end of the year, you cannot make this choice.\")"
        )
        text += (
            " No route to the standard deduction is open on these facts, so the range "
            + ("adds no full-year-resident figure (it is bracketed only by the other readings named here)"
               if otherwise_bracketed else "is this figure alone")
            + f": {_not_resident_before(routes, year)}, and {why} — unless the dates on the visa "
            "timeline are wrong."
        )
    return text + " Confirm the split-year treatment before relying on these numbers."


def _dual_status_credits_note(
    income: "IncomeSnapshot", unrestricted: "BottomLineResult", *, in_range: bool, joint_candidate: bool = False,
) -> str | None:
    """The EITC and education-credit disclosures extended to a dual-status year (JF5b.2):
    what the dual-status point does not claim, and what the full-year-resident figure
    would — with its amounts (P-013 rule (d): name the dollars). ``joint_candidate`` (JF5b
    part 3b): the election's joint figure is priced as its own candidate, with its own credits."""
    effects = {line.slot: -line.amount for line in unrestricted.lines}
    eitc = effects.get("eitc", 0)
    edu = effects.get("education_credits_nonrefundable", 0) + effects.get("aotc_refundable", 0)
    if not (eitc or edu or income.aotc_qualified_expenses):
        return None
    parts: list[str] = []
    if income.aotc_qualified_expenses:
        parts.append(
            "Education expenses were provided but NO education credit was estimated on the dual-status figure: IRC "
            "25A(g)(7) — \"If the taxpayer is a nonresident alien individual for any portion of the taxable year, this "
            "section shall apply only if such individual is treated as a resident alien of the United States for "
            "purposes of this chapter by reason of an election under subsection (g) or (h) of section 6013.\""
        )
    if eitc:
        parts.append(
            "NO earned income credit on the dual-status figure: IRC 32(c)(1)(D) — the eligible individual \"shall not "
            "include any individual who is a nonresident alien individual for any portion of the taxable year\" "
            "unless treated as a resident by reason of the §6013(g)/(h) election."
        )
    claimed = [f"${amount:,} of {name}" for name, amount in (("earned income credit", eitc), ("education credits", edu))
               if amount]
    if claimed:
        where = (
            "The full-year-resident figure in the range claims "
            if in_range
            else "Under resident rules for the whole year on this return (computed for comparison only — no route to "
            "that figure is open on these facts; the election's route is the married-filing-jointly candidate, priced "
            "with the credits a joint return may claim) the same inputs would claim "
            if joint_candidate
            else "Under resident rules for the whole year (computed for comparison only — no route to that figure is "
            "open on these facts) the same inputs would claim "
        )
        parts.append(where + " and ".join(claimed) + " (Pub 519 ch. 6 Caution).")
        if unrestricted.public_benefit_possible:   # P-023: claimed is not paid
            parts.append(
                f"Schedule 3-A may hold back ${unrestricted.public_benefit_possible:,} of them, and that figure leaves it out.")
        elif unrestricted.public_benefit_held:
            parts.append(
                f"Schedule 3-A lowers that figure by ${unrestricted.public_benefit_held:,}: the refunded part is not paid.")
    return " ".join(parts)


def _dual_deposit_note(
    snap: "IncomeSnapshot", *, whose: str, in_range: bool, joint_taxes: bool = False,
) -> str | None:
    """The deposit-interest disclosure for a dual-status payee's return (JF5b.3, P-013, P-018):
    the nonresident-period subset EXCLUDED and the rest taxed, or — with no split recorded —
    the amount taxed in full and what to record. ``whose`` is '' for your return or the
    spouse's lead-in; ``joint_taxes``: a joint-return candidate taxes it (election only)."""
    deposit, period = snap.bank_deposit_interest, snap.bank_deposit_interest_nonresident_period
    uncharacterized = snap.interest - deposit
    if deposit <= 0 and uncharacterized <= 0:
        return None
    field = "the spouse snapshot's bank_deposit_interest_nonresident_period" if whose else (
        "bank_deposit_interest_nonresident_period")
    law = (
        f"{_DUAL_STATUS_TWO_RULES}; for the nonresident part IRC 871(i)(1) imposes no tax on 871(i)(2)(A) \"interest "
        "on deposits, if such interest is not effectively connected with the conduct of a trade or business within "
        "the United States\" (Pub 519 ch. 6: U.S.-source income is taxable in either part \"unless specifically "
        "exempt under the Internal Revenue Code or a tax treaty provision\"), and for the resident part \"you are "
        "taxed on income from all sources\" (Pub 519 ch. 6)"
    )
    tail = ((" The full-year-resident figure in the range taxes all of it." if not whose else
             " The range's full-year-resident reading of the spouse's return taxes all of it.") if in_range else "") + (
        " The joint-return figure taxes it: a joint return with a spouse who is a nonresident alien for part of the "
        "year exists only under the §6013(g)/(h) election." if joint_taxes else "")
    sentences: list[str] = []
    if period > 0:
        rest = deposit - period
        sentences.append(
            f"{whose}US bank-deposit interest of ${period:,} received before the residency starting date was EXCLUDED "
            f"from income" + (f", and the other ${rest:,} of bank_deposit_interest was taxed as resident-period "
                              "interest" if rest else "")
            + f": {law}. The exclusion rests on the CHARACTER and the DATE you entered — the amount paid or credited "
            "before the residency starting date, from the account statements, never a proration. "
            + _DUAL_STATUS_ELECTION_ENDS + tail
        )
    elif deposit > 0:
        sentences.append(
            f"{whose}${deposit:,} of bank_deposit_interest was taxed IN FULL"
            + ("" if whose else " on the dual-status figure")
            + ": none of it is recorded as received before the residency starting date. In a dual-status year the "
            "part received before "
            "that date — the nonresident part — is excluded if it is deposit interest not effectively connected with "
            f"a U.S. trade or business, and the rest is taxed as resident-period interest: {law}. Record the amount "
            f"paid or credited before the residency starting date (from the account statements — never a proration) "
            f"in {field} and rerun. " + _DUAL_STATUS_ELECTION_ENDS + tail
        )
    if uncharacterized > 0:
        sentences.append(
            f"{whose}${uncharacterized:,} of interest was entered WITHOUT deposit character (interest minus "
            "bank_deposit_interest) and was taxed in full. If part of it is interest on a deposit with a US bank, "
            "savings institution or insurance company, not effectively connected with a US trade or business, and "
            "received before the residency starting date, 871(i)(2)(A) excludes that part — put the deposit portion "
            f"in bank_deposit_interest and the part received before that date in {field}, and rerun."
        )
    return " ".join(sentences)


# The W-7 / ITIN last mile under the election (eval (o); P-018) — Pub 519 (2025),
# Frequently Asked Questions and ch. 5, Identification Number (read 2026-09-25): the
# joint return and its statement carry each spouse's TIN, so a spouse with neither an
# SSN nor an ITIN, who cannot get an SSN, applies for an ITIN with Form W-7 filed WITH the return.
_SECTION_6013_ITIN_NOTE = (
    _SPOUSE_NUMBER + " Pub 519, Frequently Asked Questions: \"If you are a U.S. citizen or "
    "resident and you choose to treat your nonresident spouse as a resident and file a joint tax return, your "
    "nonresident spouse needs an SSN or ITIN\", and the election statement carries each spouse's TIN. "
    + _SPOUSE_ITIN + " (Pub 519 ch. 5: \"If you do not have an ITIN and are not eligible to get an SSN, you must apply "
    "for an ITIN. For details on how to do so, see Form W-7 and its instructions.\"): Form W-7 is filed WITH "
    "the return, and the whole package mails to the IRS ITIN Operation in Austin, TX."
)


def _section_6013_caveat_in_effect(
    *, implied: bool, mfs_candidate: bool, own_classification: str | None = None, kind: str = "either",
    marital_inferred: bool = False, spouse_needs_itin: bool = False, goes_on: str = "",
) -> str:
    """The caveat for an estimate computed UNDER the §6013(g)/(h) election (P-018).

    The worldwide-income and FICA caveats stay (the ROADMAP's rule): the election
    makes both spouses residents for income tax only. ``implied`` is the confirmed
    married-filing-jointly status of a filer whose own residency is nonresident (or
    a dual-status year, ``own_classification``) — a joint return that exists only
    under the election. ``kind`` is residency.section_6013_kind's answer — IRC
    6013(g), 6013(h) or 'either' — and picks the quoted effect, precondition and
    statement. ``marital_inferred`` means the marital status is unanswered and the
    confirmed married status stood in for it; ``spouse_needs_itin`` adds the W-7 last
    mile for a non-US spouse with no TIN. (An election the facts rule out is never
    applied — see :func:`_section_6013_no_joint_caveat`.) ``goes_on``: the choice of an earlier joint return that nobody
    recorded as ended, in words (residency.earlier_election_goes_on).
    """
    effect, precondition, statement = residency.section_6013_texts(kind)
    if goes_on:
        lead = goes_on
    elif implied:
        own = (
            "a dual-status year (nonresident for part of it)"
            if own_classification == "dual_status_candidate"
            else "nonresident alien"
        )
        lead = (
            f"Your filing status is married-filing-jointly and your own residency result is {own}: a joint "
            f"return with a nonresident alien exists only under the §6013(g)/(h) election ({residency.SECTION_6013_NO_JOINT}), "
            "so this estimate applies the election — record it as residency_facts.section_6013_election: true."
        )
    else:
        lead = "A §6013(g)/(h) election is recorded (residency_facts.section_6013_election)."
        if marital_inferred:
            lead += (
                " household.marital_status is unanswered, so the confirmed married filing status was read as the "
                "marriage the election needs — confirm the marital status."
            )
    text = (
        f"{lead} {effect} So every figure here uses RESIDENT rules for both spouses: the standard deduction, "
        "the regular and preferential rates, NIIT evaluated (see the NIIT note for the Treas. Reg. "
        "1.1411-2(a)(2)(iii)/(iv) default where a spouse is a nonresident or arriving), and no IRC 871(i)(2)(A) deposit-interest "
        "exclusion. Every figure is only valid when BOTH spouses' WORLDWIDE (foreign) income is in the inputs "
        "(other_income on each snapshot) — otherwise it overstates the election's advantage. "
        f"{residency.SECTION_6013_FICA} {statement} (file_and_pay's manifest flag section_6013_election adds "
        "the statement to the assembly checklist.)"
    )
    if spouse_needs_itin:
        text += _SECTION_6013_ITIN_NOTE
    if mfs_candidate:
        g_mfs = (
            "under IRC 6013(g) it is the posture of a LATER year of a continuing election — for the year the "
            "choice is made the return must be joint, so there filing separately means NOT electing; rerun "
            "without the election for that figure."
        )
        h_mfs = (
            "under a NEW IRC 6013(h) choice there is none — the return for the year of the choice must be joint "
            "and the choice covers that one year only, so filing separately means NOT making it; rerun without "
            "the election for that figure — UNLESS an IRC 6013(g) election made in an earlier year remains in "
            "effect (IRC 6013(g)(3)): this is then a later year of that election, separate returns are available, "
            "and no new statement is attached."
        )
        text += " A married-filing-separately figure under the election: " + (
            g_mfs if kind == "g" else h_mfs if kind == "h" else f"{g_mfs} And {h_mfs}"
        )
    return f"{text} {precondition}"


def _section_6013_no_joint_caveat(
    *, joint_blocked: bool, precondition_unmet: bool, recorded: bool, spouse_unknown: bool = False,
    unavailable: bool = False, two_nonresidents: tuple[bool, str] = (False, ""), spouse_ask: str = "",
) -> str:
    """The caveat when the facts rule out a joint return (P-018): a recorded DECLINE with a
    nonresident in the couple, or an election that cannot apply because neither spouse is
    a U.S. citizen or resident (IRC 6013(g)(3)). ``joint_blocked``: a confirmed joint
    status those facts rule out — named FIRST, priced married-filing-separately, and the
    user asked to correct one of the two facts. ``unavailable``: the IRC 6013(g)(3) facts
    hold, so a DECLINE is never answered with "record the election as true" — on those
    facts the election is not available at all. ``two_nonresidents``: residency_profile.two_nonresidents, for that couple."""
    choice_open, why = two_nonresidents
    if choice_open:
        return " ".join([
            "The confirmed filing status is married filing jointly, but a joint return is not open yet."
            if joint_blocked else
            "The choice of a joint return is recorded as declined (residency_facts.section_6013_election)." if unavailable
            and not precondition_unmet else
            "The choice of a joint return is recorded (residency_facts.section_6013_election), but it is not open yet.",
            why, "This is your choice to make: the estimate counts on separate returns."])
    if precondition_unmet or unavailable:
        if precondition_unmet:
            source = (
                "A §6013(g)/(h) election is recorded (residency_facts.section_6013_election), but it was NOT applied."
                if recorded else
                "Your filing status is married-filing-jointly, which with a nonresident alien exists only under the "
                "§6013(g)/(h) election — and that election was NOT applied."
            )
        else:
            source = (
                "residency_facts.section_6013_election is recorded as FALSE (declined) — and on these facts the "
                "election is not available in any case."
            )
        body = f"{source} {why}"
        if joint_blocked:
            return (
                "CONTRADICTION — the confirmed status married-filing-jointly is not a filing option on these facts: "
                f"{residency.SECTION_6013_NO_JOINT} {body} This estimate prices married-filing-separately instead "
                "and shows no joint figure: change the filing status to married-filing-separately — each of you "
                "who meets the nonresident filing requirements files Form 1040-NR — or correct the residency "
                "facts, and rerun."
            )
        return body
    # A recorded decline — the user's explicit residency fact.
    may = " (or may be)" if spouse_unknown else ""
    if joint_blocked:
        lead = (
            "CONTRADICTION — the confirmed status is married-filing-jointly, but residency_facts.section_6013_election "
            f"is recorded as FALSE (declined), and on the facts without the election one of you is{may} a nonresident "
            f"alien. {residency.SECTION_6013_NO_JOINT} So a joint return exists only under the election you declined: "
            "this estimate prices married-filing-separately WITHOUT the election and shows no joint figure. Correct "
            "one of the two facts — record the election as true (you are making it, or one made in an earlier year "
            "remains in effect), or change the filing status — and rerun."
        )
    else:
        lead = (
            "residency_facts.section_6013_election is recorded as FALSE (declined), and on the facts without the "
            f"election one of you is{may} a nonresident alien — so there is no joint return, and married-filing-"
            f"jointly is not a candidate here. {residency.SECTION_6013_NO_JOINT}"
        )
    unknown = (
        f" If your spouse is in fact a U.S. resident (they pass the substantial presence test), no election is "
        f"needed and a joint return is open: record {spouse_ask} and rerun."
        if spouse_unknown else ""
    )
    return f"{lead} {residency.SECTION_6013_DECLINE}{unknown}"


# NIIT under the election (P-018). Treas. Reg. 1.1411-2(a)(2)(iii) and (iv) on eCFR
# and the Instructions for Form 8960 (2025), 'Election To File Jointly With
# Nonresident Spouse—Section 6013(g) or 6013(h)', read 2026-09-25: the chapter-1
# election does not by itself reach chapter 2A, so the joint NIIT figure is the one
# a SECOND election produces, and the default differs between the two choices.
_SECTION_6013G_NIIT = (
    "For IRC 6013(g), Treas. Reg. 1.1411-2(a)(2)(iii)(B): \"Married taxpayers who file a joint Federal income "
    "tax return pursuant to a section 6013(g) election for purposes of chapter 1 and chapter 24 also may elect "
    "to be treated as making a section 6013(g) election for purposes of chapter 2A\"; without it the default "
    "applies — (iii)(A): \"the spouses will be treated as married filing separately for purposes of section "
    "1411\", the U.S. citizen or resident spouse figures their own net investment income and modified AGI "
    "against the $125,000 married-filing-separately threshold, and \"the nonresident alien spouse will not be "
    "subject to tax under section 1411\"."
)
_SECTION_6013H_NIIT = (
    "For IRC 6013(h), Treas. Reg. 1.1411-2(a)(2)(iv)(B): \"Married taxpayers who file a joint Federal income "
    "tax return pursuant to a section 6013(h) election for purposes of chapter 1 and chapter 24 also may elect "
    "to be treated as making a section 6013(h) election for purposes of chapter 2A for such tax year\"; "
    "without it the default applies — (iv)(A): \"each spouse will be treated as married filing separately for "
    "the entire year for purposes of section 1411\" (each against the $125,000 threshold), and \"The spouse "
    "who becomes a United States resident during the tax year will be subject to section 1411 only with "
    "respect to income received for the portion of the year for which he or she is treated as a United States "
    "resident.\""
)
_SECTION_6013_NIIT_I8960 = (
    "The Instructions for Form 8960: \"To make either election under section 6013(g) or section 6013(h), for "
    "NIIT purposes, use your combined items of income, gain, loss, and deduction from your joint return to "
    "figure your NII and MAGI; use the married filing jointly return applicable threshold amount ($250,000); "
    "and check the appropriate checkbox near the top of Form 8960, Part I\""
)
# The same instructions put "The election must be made for the first tax year in which the U.S.
# taxpayer is subject to NIIT." in a paragraph that covers BOTH elections, but the regulation
# attaches the first-year rule to 6013(g) only ((iii)(B)(2)); (iv)(B)(2) sets none for 6013(h).
# So the sentence rides the 6013(g) text and never a 6013(h) one (JF5b part 3a).
_SECTION_6013_NIIT_I8960_FIRST_YEAR = (
    "\"The election must be made for the first tax year in which the U.S. taxpayer is subject to NIIT.\""
)


def _section_6013_niit_i8960(kind: str) -> str:
    """The Form 8960 instructions' how-to, with the first-year sentence only where it governs."""
    if kind == "h":
        return _SECTION_6013_NIIT_I8960 + "."
    if kind == "g":
        return f"{_SECTION_6013_NIIT_I8960}, and {_SECTION_6013_NIIT_I8960_FIRST_YEAR}"
    return (
        f"{_SECTION_6013_NIIT_I8960}, and, for IRC 6013(g), {_SECTION_6013_NIIT_I8960_FIRST_YEAR} (the "
        "regulation sets no first-year condition for IRC 6013(h): (iv)(B)(2))."
    )


_SECTION_6013G_NIIT_TIMING = (
    "for IRC 6013(g), 1.1411-2(a)(2)(iii)(B)(2): it must be made \"for the first taxable year beginning after "
    "December 31, 2013, in which the United States taxpayer is subject to tax under section 1411\", and \"The "
    "determination of whether the United States taxpayer is subject to tax under section 1411 is made without "
    "regard to the effect of the section 6013(g) election\" — so it is not yet available in a year the U.S. "
    "spouse would owe no NIIT on their own."
)
_SECTION_6013H_NIIT_TIMING = (
    "for IRC 6013(h), 1.1411-2(a)(2)(iv)(B)(2): taxpayers making the chapter-1 election \"may elect to have "
    "their section 6013(h) election apply for purposes of chapter 2A\", on \"an original or amended return for "
    "the taxable year for which the election is made\"."
)
# Treas. Reg. 1.1411-2(a)(2)(iii)(B)(2) and (B)(3), (a)(2)(ii) — eCFR, read 2026-09-27.
_SECTION_6013G_FIRST_YEAR = (
    "\"for the first taxable year beginning after December 31, 2013, in which the United States taxpayer is "
    "subject to tax under section 1411\""
)
_SECTION_6013G_WITHOUT_REGARD = (
    "\"The determination of whether the United States taxpayer is subject to tax under section 1411 is made "
    "without regard to the effect of the section 6013(g) election\""
)
_SECTION_6013G_CONTINUES = (
    "\"once made, the duration and termination of the section 6013(g) election for chapter 2A is governed by "
    "the rules of section 6013(g)(2) through (g)(6)\""
)
_SECTION_6013G_NO_EFFECT = "\"such original election will have no effect for that year and all future years\""
_SECTION_6013G_NRA_NOT_SUBJECT = "\"the nonresident alien spouse will not be subject to tax under section 1411\""
_SECTION_6013G_JOINT_ONLY = (
    "\"Married taxpayers who file a joint Federal income tax return pursuant to a section 6013(g) election\""
)
_SECTION_6013H_PORTION = (
    "\"only with respect to income received for the portion of the year for which he or she is treated as a "
    "United States resident\""
)
_DUAL_STATUS_NIIT_PORTION = (
    "Treas. Reg. 1.1411-2(a)(2)(ii): \"The only income the individual must take into account for purposes of "
    "section 1411 is the income he or she receives during the portion of the year for which he or she is "
    "treated as a resident of the United States\""
)

# The composition label of a joint figure whose NIIT is the default (JF5b part 3a).
_NIIT_DEFAULT_LABEL = (
    "Plus: Net investment income tax (Form 8960 — the §6013 default: married filing separately for NIIT, each "
    "spouse subject on their own figures against the $125,000 threshold, a nonresident spouse not subject)"
)


class _NiitOverride(NamedTuple):
    """A figure's NIIT priced by the caller, not from its own snapshot (JF5b part 3a, P-018)."""

    amount: int
    label: str = _NIIT_DEFAULT_LABEL
    citations: tuple[Citation, ...] = ()


_NIIT_ZERO = _NiitOverride(0)

# How "U.S." each spouse's no-election residency is (residency.section_6013_kind's inputs), to
# tell the U.S. citizen or resident spouse from the nonresident one, and the arriving spouse.
_US_RANK = {"us": 4, "resident": 3, None: 2, "dual_status_candidate": 1, "nonresident": 0}


class _NiitReading(NamedTuple):
    """One reading of the NIIT default under the election: Treas. Reg. 1.1411-2(a)(2)(iii)
    ('g', IRC 6013(g)) or (iv) ('h', IRC 6013(h)). Sides: 0 you, 1 your spouse."""

    paragraph: str             # 'g' or 'h'
    us: int | None             # 'g': the U.S. citizen or resident spouse
    arriving: tuple[int, ...]  # 'h': the spouse(s) who become residents during the year; 'g': the
    #                            nonresident spouse of a continuing election who arrives this year
    low: int                   # the default's low end (a resident-period split not recorded)
    high: int                  # the default's high end (each spouse's own full-year figure)
    available: bool            # the second (chapter-2A) election can be reached this year
    point: int                 # the NIIT this reading's joint figure uses
    reach: tuple[int, ...]     # every NIIT amount this reading's joint figure can take


def _niit_readings(
    kind: str, classes: tuple[str | None, str | None], own: tuple[int, int], elected: int,
) -> tuple[_NiitReading, ...]:
    """The NIIT default's readings under the §6013(g)/(h) election (JF5b part 3a, P-018).

    ``classes``: each spouse's residency WITHOUT the election ('us' for a declared U.S.
    person — residency.section_6013_kind's inputs). ``own``: each spouse's own NIIT, their
    own snapshot run under the married-filing-separately rules against the $125,000
    threshold. ``elected``: the joint figure's combined-income NIIT (the second election's).

    'g' — (iii)(A): the U.S. citizen or resident spouse's own NIIT, and $0 for the spouse
    who is a nonresident without the election ("the nonresident alien spouse will not be
    subject to tax under section 1411"); a U.S. spouse in a dual-status year counts only
    resident-period income ((a)(2)(ii), a reading — (iii)(A) does not mention it), which is
    not recorded, so their default runs from $0 to their full-year figure. The second
    election is reachable only when the U.S. spouse is subject on their own figures
    ((iii)(B)(2)); the reading's joint figure is the default. When the facts do not tell
    which spouse is the U.S. one (the same rank), both assignments are readings.
    'h' — (iv)(A): each spouse against $125,000, the arriving spouse "only with respect to
    income received for the portion of the year for which he or she is treated as a United
    States resident" — no period split is recorded, so the default runs from the other
    spouse's own NIIT (arriving: $0) to both full-year figures. (iv)(B)(2) sets no first-year
    condition, so the couple takes the lower: the joint figure is min(elected, high) —
    ``high`` not under the true default on income that is all positive — and min(elected, low)
    is reachable too. A side that is a U.S. person or a full-year resident on its own facts never
    takes the nonresident or the arriving role; when no reading remains, there is no default.
    'either' gives both paragraphs.
    """
    ranks = [_US_RANK.get(c, 2) for c in classes]
    readings: list[_NiitReading] = []
    # (iii)(A) reaches only "a United States citizen or resident who is married to a nonresident
    # alien individual", and (iv)(A) only a spouse "who is a nonresident alien individual at the
    # beginning of any taxable year" — so a side that is a U.S. person or a full-year resident on
    # its own facts never takes the nonresident or the arriving role. No reading, no default.
    both_nra = classes[0] == classes[1] == "nonresident"

    # A definite 'g' with no full-year nonresident in the couple is a CONTINUING 6013(g) election
    # (JF5b part 3b: a prior-year election return, residency.section_6013_kind) — its nonresident
    # spouse may be the one arriving this year.
    continuing_g = kind == "g" and "nonresident" not in classes

    def _can_be_nra(side: int) -> bool:
        return classes[side] in ("nonresident", None) or (
            classes[side] == "dual_status_candidate" and (kind == "either" or continuing_g))

    for paragraph in (["g"] if kind == "g" else ["h"] if kind == "h" else ["g", "h"]):
        if paragraph == "g":
            us_sides = [0, 1] if ranks[0] == ranks[1] else [0 if ranks[0] > ranks[1] else 1]
            us_sides = [u for u in us_sides if _can_be_nra(1 - u) and (classes[u] != "nonresident" or both_nra)]
            for u in us_sides:
                high = own[u]
                low = 0 if classes[u] == "dual_status_candidate" else high
                arriving_nra: tuple[int, ...] = ()
                if continuing_g and classes[1 - u] == "dual_status_candidate":
                    # The nonresident spouse becomes a resident this year: (iv)(A)'s facts ("married to
                    # an individual who is a nonresident alien individual at the beginning of any taxable
                    # year, but is a United States resident at the close of such taxable year") — subject
                    # on resident-period income only, not recorded: from $0 to their full-year figure.
                    arriving_nra = (1 - u,)
                    high += own[1 - u]
                available = own[u] > 0   # (iii)(B)(2): the U.S. spouse subject on their OWN figures
                reach = {high, low} | ({elected} if available else set())
                readings.append(_NiitReading("g", u, arriving_nra, low, high, available, high, tuple(sorted(reach))))
        else:
            arriving = tuple(i for i in (0, 1) if classes[i] == "dual_status_candidate")
            if not arriving:
                arriving = tuple(i for i in (0, 1) if classes[i] is None)
            if not arriving:
                continue
            high = own[0] + own[1]
            low = sum(own[i] for i in (0, 1) if i not in arriving)
            point = min(elected, high)
            readings.append(_NiitReading(
                "h", None, arriving, low, high, True, point, tuple(sorted({point, min(elected, low)})),
            ))
    return tuple(readings)


class _NiitPriced(NamedTuple):
    """The NIIT default as priced on the election figures (JF5b part 3a)."""

    classes: tuple[str | None, str | None]
    own: tuple[int, int]
    elected: int | None                # the joint figure's combined-income NIIT (None: no joint figure)
    readings: tuple[_NiitReading, ...]
    point: int | None                  # the NIIT the joint POINT uses
    reach: tuple[int, ...]             # every NIIT amount the joint RANGE prices (point included)
    separate_zero: tuple[int, ...]     # sides whose separate-return NIIT the POINT prices at $0
    separate_bracket: tuple[int, ...]  # sides whose $0 separate-return NIIT only the RANGE prices


def _price_niit(
    kind: str, classes: tuple[str | None, str | None], own: tuple[int, int], elected: int | None,
    *, separate: bool,
) -> _NiitPriced:
    """Which NIIT each election figure's point and range use (JF5b part 3a, P-018).

    One reading (a definite 'g' or 'h'): the joint point is that reading's figure. Several
    ('either', or a 'g' whose U.S. spouse the facts do not name): the point keeps the
    combined-income figure and the range covers every reading. ``separate``: the election
    leaves separate returns open — the spouse who is a nonresident without the election
    owes $0 there ((iii)(A); the chapter-2A election is open only on a joint return), at the
    point for a definite 'g' and in the range otherwise.
    """
    readings = _niit_readings(kind, classes, own, elected or 0)
    settled = len(readings) == 1
    point = reach = None
    if elected is not None:
        point = readings[0].point if settled else elected
        reach = tuple(sorted({point, *(x for r in readings for x in r.reach)}))
    nonresident_sides = tuple(sorted({1 - r.us for r in readings if r.paragraph == "g"}))
    # An arriving nonresident spouse of a continuing 6013(g) election (JF5b part 3b) owes NIIT on
    # resident-period income — not recorded — so its separate return keeps the resident-rules
    # figure at the point and $0 only in the range, as an unsettled reading does.
    arriving_sides = tuple(sorted({i for r in readings if r.paragraph == "g" for i in r.arriving}))
    full_nra_sides = tuple(i for i in nonresident_sides if i not in arriving_sides)
    separate_zero = full_nra_sides if separate and settled and readings[0].paragraph == "g" else ()
    separate_bracket = (
        nonresident_sides if separate and not settled
        else arriving_sides if separate else ()
    )
    return _NiitPriced(classes, own, elected, readings, point, reach or (), separate_zero, separate_bracket)


def _who(side: int) -> str:
    return ("you", "your spouse")[side]


def _owe(side: int) -> str:
    return ("owe", "owes")[side]


def _their(side: int) -> str:
    return ("your", "their")[side]


def _poss(side: int) -> str:
    return ("your", "your spouse's")[side]


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _niit_g_reading_text(r: _NiitReading, priced: _NiitPriced, *, full: bool) -> str:
    """One IRC 6013(g) reading of the default, in words."""
    u, n = r.us, 1 - r.us
    own = priced.own
    if full and r.arriving:
        # JF5b part 3b: a continuing 6013(g) election in the year its nonresident spouse arrives.
        return (
            f"{_cap(_who(u))} — the U.S. citizen or resident spouse — {_owe(u)} ${own[u]:,} on {_their(u)} own net "
            "investment income and modified AGI, figured under the married-filing-separately rules against the "
            f"$125,000 threshold; {_who(n)}, the spouse who was a nonresident alien at the start of the year and a "
            f"resident at its close, {'are' if n == 0 else 'is'} subject {_SECTION_6013H_PORTION} — Treas. Reg. "
            "1.1411-2(a)(2)(iv)(A), whose facts (\"married to an individual who is a nonresident alien individual at "
            "the beginning of any taxable year, but is a United States resident at the close of such taxable year\") "
            "fit this later year of a continuing 6013(g) election (a reading: (iii)(A)'s "
            f"{_SECTION_6013G_NRA_NOT_SUBJECT} speaks of a nonresident) — a split this estimate does not record, so "
            f"between $0 and {_their(n)} full-year ${own[n]:,}: {_niit_default_span(r)}; the point uses the full-year "
            f"${r.high:,} and the range ${r.low:,} too"
        )
    if full:
        text = (
            f"{_cap(_who(u))} — the U.S. citizen or resident spouse — {_owe(u)} ${own[u]:,} on {_their(u)} own net "
            "investment income and modified AGI, figured under the married-filing-separately rules against the "
            f"$125,000 threshold, and {_who(n)} $0 ({_SECTION_6013G_NRA_NOT_SUBJECT}): a default of ${r.high:,}"
        )
        if r.low != r.high:
            text += (
                f". {_cap(_who(u))} {'are' if u == 0 else 'is'} in a dual-status year, and only resident-period income "
                f"counts ({_DUAL_STATUS_NIIT_PORTION} — a reading here, since (iii)(A) does not mention it) — a split "
                f"this estimate does not record — so the default may be as low as ${r.low:,}; the point uses the "
                f"full-year ${r.high:,} and the range ${r.low:,} too"
            )
        return text
    text = (
        f"with {_who(u)} as the U.S. citizen or resident spouse, {_their(u)} own ${own[u]:,} against $125,000 and "
        + (f"{_who(n)} on resident-period income only (between $0 and ${own[n]:,}, not recorded): "
           f"{_niit_default_span(r)}" if r.arriving else
           f"$0 for {_who(n)}"
           + (f" (as low as ${r.low:,} on resident-period income only, not recorded)" if r.low != r.high else ""))
    )
    if priced.elected is not None:
        text += (
            f", the second election's ${priced.elected:,} reachable only if this is the first year the U.S. spouse "
            "is subject to NIIT ((iii)(B)(2)) — or if one was made in that earlier first year and continues "
            f"({_SECTION_6013G_CONTINUES})" if r.available
            else ", the second election cannot be MADE this year (on their own figures the U.S. spouse owes no NIIT, "
            "(iii)(B)(2)) unless one made in an earlier year continues (not recorded)"
        )
    return text


def _niit_default_span(r: _NiitReading) -> str:
    return f"a default of ${r.high:,}" if r.low == r.high else f"a default between ${r.low:,} and ${r.high:,}"


def _niit_h_reading_text(r: _NiitReading, priced: _NiitPriced, *, full: bool) -> str:
    """The IRC 6013(h) reading of the default, in words."""
    own = priced.own
    others = [i for i in (0, 1) if i not in r.arriving]
    if not full:
        who = "each of you" if len(r.arriving) == 2 else _who(r.arriving[0])
        text = (
            f"each spouse against $125,000 on their own figures, {who} on resident-period income only (not recorded "
            f"separately): {_niit_default_span(r)}"
        )
        if priced.elected is not None:
            text += (
                f", or the second election's ${priced.elected:,}, which has no first-year condition for 6013(h) "
                "((iv)(B)(2))"
            )
        return text
    parts = [
        f"{_who(i)} {_owe(i)} ${own[i]:,} on {_their(i)} own figures under the married-filing-separately rules"
        for i in others
    ]
    if len(r.arriving) == 2:
        parts.append(
            "each of you becomes a U.S. resident during the year and is subject " + _SECTION_6013H_PORTION
            + " — applied to each of you, a reading, since (iv)(A) speaks of one arriving spouse — a split this "
            f"estimate does not record (one snapshot for the year), so between $0 and your full-year ${own[0]:,} and "
            f"between $0 and your spouse's ${own[1]:,}"
        )
    else:
        a = r.arriving[0]
        parts.append(
            f"{_who(a)}, the spouse who becomes a U.S. resident during the year, {'are' if a == 0 else 'is'} subject "
            + _SECTION_6013H_PORTION + " — a split this estimate does not record (one snapshot for the year), so "
            + (f"between $0 and {_their(a)} full-year ${own[a]:,}" if own[a] else
               f"$0 (on {_their(a)} full-year figures too)")
        )
    return "; ".join(parts) + f": {_niit_default_span(r)}"


def _niit_settle_advice(kind: str, classes: tuple[str | None, str | None]) -> str:
    """What to record so a single reading of the NIIT default is left: for 'either', the
    prior-year return (an earlier 6013(g) election still in effect decides the paragraph)
    and any residency not on file; for a 6013(g) couple both classified nonresident, which
    spouse is the U.S. citizen or resident."""
    wanted = []
    if None in classes or classes == ("nonresident", "nonresident"):
        wanted.append("the visa timeline and days in the US (or the U.S.-person answer) of each spouse")
    if kind != "g":
        wanted.append(
            "the prior-year return (prior_filings.return_forms — a '1040_with_6013_election' entry shows a 6013(g) "
            "election made in an earlier year)"
        )
    return "Record " + " and ".join(wanted) + " to settle it."


def _section_6013_niit_note(
    *, joint: bool, separate: bool, kind: str = "either", priced: _NiitPriced | None = None,
    no_default: bool = False, spouse_split: bool = False, candidate: bool = False, continuing_from: int | None = None,
) -> str:
    """How NIIT was priced under the §6013(g)/(h) election, and what the default is (P-018).

    ``joint`` / ``separate``: which candidate figures carry the election (both when a
    recorded election leaves MFJ and MFS open). ``kind`` picks the 1.1411-2(a)(2)
    paragraph — (iii) for IRC 6013(g), (iv) for IRC 6013(h), both for 'either'.
    ``priced`` (JF5b part 3a): the default as priced from each spouse's own snapshot
    (:func:`_price_niit`); None when the income is one combined snapshot, so the default
    cannot be split — the note then names ``income.spouse`` as what would price it.
    ``candidate`` (JF5b part 3b): no election is recorded — the joint figure is the
    married-filing-jointly CANDIDATE, the figure IF the couple makes it.
    """
    regs = (
        _SECTION_6013G_NIIT if kind == "g"
        else _SECTION_6013H_NIIT if kind == "h"
        else f"{_SECTION_6013G_NIIT} {_SECTION_6013H_NIIT}"
    )
    parts = [
        (f"NIIT under the §6013(g)/(h) election — on the married-filing-jointly CANDIDATE, the figure IF the election "
         f"made for {continuing_from} is still in effect:" if continuing_from is not None else
         "NIIT under the §6013(g)/(h) election — on the married-filing-jointly CANDIDATE, the figure IF you make it "
         "(no election is recorded):") if candidate and joint else "NIIT under the §6013(g)/(h) election:"
    ]
    if no_default:
        return (
            "NIIT under the §6013(g)/(h) election: on their own facts both spouses are U.S. citizens or residents "
            "for this year, so neither default paragraph applies — Treas. Reg. 1.1411-2(a)(2)(iii)(A) reaches only "
            "\"a United States citizen or resident who is married to a nonresident alien individual\" and (iv)(A) "
            "only a spouse \"who is a nonresident alien individual at the beginning of any taxable year\" — so NIIT "
            "follows the ordinary joint or separate rules on these figures."
        )
    if joint and priced is None and spouse_split:
        parts.append(
            "each spouse's own figures and the couple's combined figure were priced from the spouse snapshot, and "
            "NIIT is $0 on every reading — the Treas. Reg. 1.1411-2(a)(2)(iii)/(iv) default and the second election "
            "alike — so the election's NIIT treatment does not change this estimate."
        )
        return " ".join(parts)
    if joint and priced is None:
        timing = {
            "g": _SECTION_6013G_NIIT_TIMING,
            "h": _SECTION_6013H_NIIT_TIMING,
        }.get(kind, f"{_SECTION_6013G_NIIT_TIMING.rstrip('.')}; {_SECTION_6013H_NIIT_TIMING}")
        parts.append(
            "the joint-return figure evaluates the net investment income tax on the couple's combined income "
            "against the joint threshold — it ASSUMES the optional SECOND election, to apply the election for NIIT "
            "(chapter 2A) too. Without it the DEFAULT applies — the spouses are treated as married filing "
            "separately for NIIT, each against the separate threshold, and under IRC 6013(g) the nonresident "
            "spouse is not subject at all — which may be HIGHER or LOWER than the joint figure and is not priced "
            "here: the income is one combined snapshot, so each spouse's own net investment income and modified "
            "AGI are unknown — enter the spouse's own amounts in income.spouse to price it. When the second "
            f"election is available: {timing} " + _section_6013_niit_i8960(kind)
        )
    elif joint and priced is not None and priced.elected is not None:
        parts.append(_niit_joint_priced_text(kind, priced))
    if separate and (priced is None or not (priced.separate_zero or priced.separate_bracket)):
        parts.append(
            ("And each" if joint else "Each")
            + " separate return here evaluates the net investment income tax on that spouse's own income "
            "against the married-filing-separately threshold, as a resident's would — so if the spouse who is a "
            "nonresident without the election has investment income, their NIIT on a separate figure may be "
            "overstated (the defaults below)"
            + ("; enter the spouse's own amounts in income.spouse to price it." if priced is None else ".")
        )
    elif separate:
        parts.append(_niit_separate_priced_text(priced, joint=joint))
    parts.append(
        "The chapter-1 election does not by itself reach NIIT (chapter 2A). " + regs
    )
    return " ".join(parts)


def _niit_joint_priced_text(kind: str, priced: _NiitPriced) -> str:
    """The joint figure's priced NIIT default, in words (JF5b part 3a)."""
    elected = priced.elected
    combined = (
        f"the combined-income figure the second election gives (${elected:,}: the couple's combined net investment "
        "income and modified AGI against the $250,000 joint threshold)"
    )
    lead = (
        "the joint-return figure's NIIT is the DEFAULT unless the couple also makes the optional SECOND "
        "(chapter 2A) election. "
    )
    readings = priced.readings
    if len(readings) == 1 and readings[0].paragraph == "g":
        r = readings[0]
        u = r.us
        text = (
            lead + "Priced here for IRC 6013(g) (Treas. Reg. 1.1411-2(a)(2)(iii)(A): \"the spouses will be treated "
            "as married filing separately for purposes of section 1411\"): " + _niit_g_reading_text(r, priced, full=True)
            + ". "
        )
        if not r.available:
            text += (
                f"The joint figure uses it — NIIT ${r.high:,} — and the second election is NOT available this year: "
                f"(iii)(B)(2) requires it {_SECTION_6013G_FIRST_YEAR}, and {_SECTION_6013G_WITHOUT_REGARD} — "
                f"reading \"subject to tax under section 1411\" as owing NIIT on {_their(u)} own figures, {_who(u)} "
                f"{_owe(u)} none, so this is not that year, and an election made anyway fails ((iii)(B)(3): "
                f"{_SECTION_6013G_NO_EFFECT}). So the second election cannot be MADE this year; {combined} applies "
                f"only if a chapter-2A election made in an earlier year continues ({_SECTION_6013G_CONTINUES}) — a "
                "fact this profile does not record, so it is not in the range. "
            )
        else:
            text += (
                f"The joint figure uses the default (${r.high:,}), which applies unless a chapter-2A election is made "
                "this year or one made in an earlier year continues. The range also "
                f"prices {combined}, reachable only if this is the first taxable year the U.S. spouse is subject to "
                f"NIIT — (iii)(B)(2): {_SECTION_6013G_FIRST_YEAR}, and {_SECTION_6013G_WITHOUT_REGARD} — or if "
                f"the second election was made in that year and continues ({_SECTION_6013G_CONTINUES}); which "
                "earlier year was the first is a fact this profile does not record. "
            )
        return text + _section_6013_niit_i8960("g")
    if len(readings) == 1:
        r = readings[0]
        return (
            lead + "Priced here for IRC 6013(h) (Treas. Reg. 1.1411-2(a)(2)(iv)(A): \"each spouse will be treated "
            "as married filing separately for the entire year for purposes of section 1411\", each against the "
            "$125,000 threshold): " + _niit_h_reading_text(r, priced, full=True) + ". The second election has no "
            "first-year condition for 6013(h) — (iv)(B)(2): taxpayers making the chapter-1 election \"may elect "
            "to have their section 6013(h) election apply for purposes of chapter 2A\" — so the couple can take "
            f"the lower: the joint figure uses ${r.point:,}, the lower of {combined} and the default's high end "
            f"(${r.high:,}, on income that is all positive not below the true default), and the range also prices "
            f"${min(elected, r.low):,} (with "
            "the default's low end). " + _section_6013_niit_i8960("h")
        )
    lows, highs = min(priced.reach), max(priced.reach)
    g_texts = [_niit_g_reading_text(r, priced, full=False) for r in readings if r.paragraph == "g"]
    h_texts = [_niit_h_reading_text(r, priced, full=False) for r in readings if r.paragraph == "h"]
    if kind == "g":
        why = (
            "On the facts on file both of you classify as nonresident without the election, so which of you is the "
            "U.S. citizen or resident spouse (IRC 6013(g) needs one) is not settled, and it decides the figure. "
            "Under IRC 6013(g) ((iii)(A)): " + "; or, ".join(g_texts) + ". "
        )
    else:
        why = (
            "Which paragraph governs is not settled on these facts — IRC 6013(g) when a spouse is a nonresident "
            "alien at year end (or a 6013(g) election made in an earlier year is still in effect), IRC 6013(h) when "
            "a spouse becomes a resident during the year — and the kind decides which figure is lawful. Under IRC "
            "6013(g) ((iii)(A)): " + "; or, ".join(g_texts) + ". Under IRC 6013(h) ((iv)(A)): "
            + "; ".join(h_texts) + ". "
        )
    return (
        lead + why + f"The joint figure keeps {combined}; the range covers every reading (NIIT from ${lows:,} to "
        f"${highs:,}). " + _niit_settle_advice(kind, priced.classes) + " " + _section_6013_niit_i8960(kind)
    )


def _niit_separate_priced_text(priced: _NiitPriced, *, joint: bool) -> str:
    """The separate returns' NIIT under the election, in words (JF5b part 3a)."""
    lead = "And on" if joint else "On"
    own = priced.own
    if priced.separate_zero:
        n = priced.separate_zero[0]
        u = 1 - n
        text = (
            f"{lead} each separate return here, {_who(n)} — the spouse who is a nonresident without the election — "
            f"{_owe(n)} NIIT $0: (iii)(A) {_SECTION_6013G_NRA_NOT_SUBJECT}, and the chapter-2A election is open only "
            f"to {_SECTION_6013G_JOINT_ONLY}."
        )
        if own[n] > 0:
            text += (
                f" The range also prices that return under resident rules (NIIT ${own[n]:,} on {_their(n)} own "
                "figures against $125,000) — the reading in which a chapter-2A election made in an earlier joint "
                "year carries over; the texts read do not settle what a continuing election does in a year the "
                "couple files separately."
            )
        text += (
            f" {_cap(_poss(u))} separate return owes NIIT ${own[u]:,} on either "
            "reading."
        )
        return text
    sides = priced.separate_bracket
    arriving = [i for r in priced.readings if r.paragraph == "g" for i in r.arriving]
    if len(priced.readings) == 1 and arriving:
        # JF5b part 3b: a continuing 6013(g) election in the year its nonresident spouse arrives.
        a = arriving[0]
        return (
            f"{lead} each separate return here the net investment income tax is evaluated on each spouse's own "
            f"income against the $125,000 threshold under resident rules; {_poss(a)} return — the spouse who becomes "
            f"a resident during the year — is subject {_SECTION_6013H_PORTION} (Treas. Reg. 1.1411-2(a)(2)(iv)(A)'s "
            "facts, a reading), a split this estimate does not record, so the range also prices that return's NIIT "
            "at $0."
        )
    return (
        f"{lead} each separate return here the net investment income tax is evaluated on each spouse's own income "
        "against the $125,000 threshold under resident rules; the range also prices "
        + (_poss(sides[0]) if len(sides) == 1 else "each spouse's")
        + " separate-return NIIT at $0 — the (iii)(A) default for the spouse who is a nonresident without the "
        f"election ({_SECTION_6013G_NRA_NOT_SUBJECT}). Which spouse that is, and what a continuing chapter-2A "
        "election does in a year the couple files separately, are not settled on these facts and the texts read."
    )


# JF1b.10 (P-018): the rules a head of household on the nonresident-spouse route still meets as a
# MARRIED individual — IRC 2(b)(2)(B) makes the filer unmarried only "For purposes of this
# subsection" (26 U.S.C. 21, 25A, 36B, 86, 221, 1211, 3101, Treas. Reg. 1.1211-1, 1.1411-2 and the
# 2025 Form 8863 and 8962 instructions, read 2026-09-27; 224, 225 and 151(d)(5)(C), read 2026-12-23). Keyed by the
# _bottom_line(married_7703=True) note that fired.
_MARRIED_7703_RULES = {
    "m7703_education": (
        "no education credit — Treas. Reg. 1.25A-1(h): \"If a taxpayer or the taxpayer's spouse is a nonresident alien for "
        "any portion of the taxable year, no education tax credit is allowed unless the nonresident alien is treated as a "
        "resident alien by reason of an election under section 6013(g) or (h)\" (see also IRC 25A(g)(6))"
    ),
    "m7703_dependent_care": (
        "no child and dependent care credit — IRC 21(e)(2): \"If the taxpayer is married at the close of the "
        "taxable year, the credit shall be allowed under subsection (a) only if the taxpayer and his spouse file a "
        "joint return for the taxable year.\" (its living-apart exception, 21(e)(4), is the other route)"
    ),
    "m7703_sli": (
        "no student loan interest deduction — IRC 221(e)(2): \"If the taxpayer is married at the close of the "
        "taxable year, the deduction shall be allowed under subsection (a) only if the taxpayer and the taxpayer's "
        "spouse file a joint return for the taxable year.\" ((e)(3): \"Marital status shall be determined in "
        "accordance with section 7703.\")"
    ),
    "m7703_schedule_1a": (
        "no deduction for tips, overtime or an age of 65 on Schedule 1-A — IRC 224(f), 225(e) and 151(d)(5)(C)(v): \"If "
        "the taxpayer is a married individual (within the meaning of section 7703), this section shall apply only if the "
        "taxpayer and the taxpayer's spouse file a joint return for the taxable year.\""
    ),
    "m7703_capital_loss": (
        "the capital-loss deduction is limited to $1,500 — IRC 1211(b)(1): \"$3,000 ($1,500 in the case of a "
        "married individual filing a separate return)\"; Treas. Reg. 1.1211-1(b)(7)(i): \"In the case of a husband "
        "or a wife who files a separate return\""
    ),
    "m7703_ptc": (
        "no premium tax credit, so the advance payments are repaid, from 2026 in full and before up to the limit — IRC "
        "36B(c)(1)(C): \"If the taxpayer is married (within the meaning of section 7703) at the close of the taxable "
        "year, the taxpayer shall be treated as an applicable taxpayer only if the taxpayer and the taxpayer's "
        "spouse file a joint return for the taxable year.\" The 2025 Form 8962 instructions' Exception 1 reaches "
        "only a separate return filed \"because you meet the requirements for Married persons who live apart "
        "under Head of Household in the Instructions for Form 1040\", and Exception 2 only married filing "
        "separately"
    ),
    "m7703_niit": (
        "the net investment income tax uses the $125,000 married-filing-separately threshold — Treas. Reg. "
        "1.1411-2(a)(2)(iii)(A): \"In the case of a United States citizen or resident who is married to a "
        "nonresident alien individual, the spouses will be treated as married filing separately for purposes of "
        "section 1411.\" (the instructions for Form 8960 say the same; their table for line 14 has $200,000 for every head of "
        "household)"
    ),
    "m7703_addmed": (
        "Additional Medicare Tax uses the $125,000 threshold — IRC 3101(b)(2)(B): \"in the case of a married "
        "taxpayer (as defined in section 7703) filing a separate return, ½ of the dollar amount determined under "
        "subparagraph (A)\"; the table in the Instructions for Form 8959 prints $200,000 for every head of household and "
        "does not speak of this case"
    ),
    "m7703_social_security": (
        "the taxable-Social-Security worksheet uses a $0 base amount, assuming you and your spouse did not live "
        "apart at all times during the year, as the married-filing-separately candidate does — IRC 86(c)(1)(C): "
        "\"zero in the case of a taxpayer who— (i) is married as of the close of the taxable year (within the "
        "meaning of section 7703) but does not file a joint return for such year, and (ii) does not live apart from "
        "his spouse at all times during the taxable year\" (lived apart all year: the $25,000 of (A) — record "
        "household.spouses_lived_apart_all_year)"
    ),
}


# The refundable credits IRC 6654(f)(4) takes off the tax: the part IV credits other than section 31's
# (the excess social security credit is section 31(b), withholding — its own input). In full, also where Schedule 3-A
# holds the refunded part back: that rule changes who is paid, not the credit (T.D. 10064: "PRWORA does not alter how
# those credits are calculated under the Code"), so public_benefit_held_back is not netted here.
_REFUNDABLE_CREDIT_SLOTS = (
    "actc_refundable", "ctc_refundable_2021", "dependent_care_credit_refundable_2021", "eitc", "aotc_refundable",
    "net_ptc",
)


def safe_harbor_inputs_from_estimate(estimate: "RefundEstimate") -> dict[str, int]:
    """The calc op estimated_tax_safe_harbor inputs one estimate's ledger already carries (JF4), read off
    the primary figure's slots: ``projected_tax`` (total tax), ``expected_withholding`` (the withholding
    row — the Additional Medicare Tax withholding is its own input), ``excess_ss_credit``,
    ``additional_medicare_withheld`` and ``refundable_credits``. The filing status, year and prior-year
    figures are the caller's.

    F2: ``expected_withholding`` is the section 31 withholding row only. The ``estimated_payments`` row
    (1040-ES, applied overpayment, extension payment) is NOT withholding: it is not deemed paid ratably
    (6654(g)(1)), nor does it reduce the 6654(e)(1) $1,000 balance. Price those payments with calc
    underpayment_penalty's dated ``payments``."""
    by: dict[str, int] = {}
    for line in estimate.composition:
        by[line.slot] = by.get(line.slot, 0) + line.amount
    return {
        "projected_tax": by.get("total_tax", 0),
        "expected_withholding": -by.get("withholding", 0),
        "excess_ss_credit": -by.get("excess_ss_credit", 0),
        "additional_medicare_withheld": -by.get("additional_medicare_withholding", 0),
        "refundable_credits": -sum(by.get(s, 0) for s in _REFUNDABLE_CREDIT_SLOTS),
    }


def _addmed_box_note(
    income: IncomeSnapshot, year: int, knowledge_dir, statuses: list[str], *, taxed: list[str], primary: str, withheld: bool,
    box5_open: bool,
) -> str | None:
    """The Form 8959 disclosure (JF3, pitfall P-019): what was priced, what stood in for box 5,
    and the box-6 credit. It fires when the tax is in a figure (``taxed``: the statuses that have it), when box 6 was
    given, or when box 1 stood in and box 1 plus the year's 402(g) deferral limit reaches the lowest threshold priced — a
    deferrer's box 5 can cross it while box 1 does not, and the loss would otherwise be silent. ``box5_open``: what box 6 tells
    of a missing box 5 moves the result, and the sentence on that open fact says what is not credited."""
    people = [income, *([income.spouse] if income.spouse is not None else [])]
    standin = [p for p in people if _box1_stands_in(p, "medicare_wages", "box5")]
    box6_given = any(p.medicare_tax_withheld for p in people)
    pack = load_knowledge("federal", year, base_dir=knowledge_dir)
    params = pack.tax.additional_medicare_tax
    if params is None:
        return None
    threshold = min(params.thresholds[s] for s in statuses if s in params.thresholds)
    limits = pack.contribution_limits
    limit = limits.elective_deferral_402g.limit if limits is not None else None
    box5 = sum(p.medicare_pay for p in people)
    # Where the other boxes show more than box 1, they were counted instead of it, and so were the deferrals.
    raised = [p for p in standin if any("box5" not in w.model_fields_set and w.medicare_shown > w.box1 for w in p.w2s)
              or not p.w2s and p.medicare_pay > p.wages]
    unseen = len(standin) - len(raised)
    reach = unseen > 0 and limit is not None and box5 < threshold <= box5 + limit * unseen
    cut = any(w.medicare_shown > w.medicare_pay for p in standin for w in p.w2s)
    if not (taxed or box6_given or reach or cut and threshold <= box5):
        return None
    text = (
        "Additional Medicare Tax (Form 8959): 0.9% of Medicare wages (W-2 box 5) and self-employment earnings "
        "over the status threshold" + (" is in this figure." if primary in taxed else
                                       " is $0 here, and it is in the figure of another filing status of the range." if taxed else
                                       " is $0 on these amounts.")
    )
    if raised:
        text += (
            " Box 5 is not given for every form, so this estimate counts the pay that the other boxes show: box 1 with the "
            f"deferrals of box 12 that it leaves out (codes {', '.join(_NOT_IN_BOX_1[:-1])} and {_NOT_IN_BOX_1[-1]}), or boxes 3 "
            "and 7 where they show more. An exempt F/J student's box 5 is $0. Enter "
            + ("box 5 of every form (w2s)." if raised[0].w2s else "medicare_wages (W-2 box 5)."))
    elif standin:
        who = "" if len(people) == 1 else (" for both spouses" if len(standin) == 2 else (
            " for you" if standin[0] is income else " for your spouse"))
        text += (
            f" Box 1 wages stood in for box 5{who}: box 5 keeps the 401(k)/403(b) deferrals box 1 leaves out, and "
            "an exempt F/J student's box 5 is $0, so enter "
            + ("box 5 of every form (w2s)." if standin[0].w2s else "medicare_wages (W-2 box 5).")
        )
    if cut:
        text += (
            f" What one form shows above ${_EMPLOYER_TAKES_OVER:,} is not counted: the employer itself withholds the 0.9% on that "
            "part (IRC 3102(f)(1)), so nothing more is owed for it.")
    if reach:
        text += (
            f" {'That pay' if raised else 'Box 1'} is under the ${threshold:,} threshold, but {'it' if raised else 'box 1'} plus "
            f"the year's ${limit:,} 402(g) deferral limit reaches it, so box 5 may cross it."
        )
    rate = params.regular_medicare_withholding_rate
    if not box5_open and rate is not None and (untold := _untold_box6(people, rate)):
        text += (
            f" Box 6 of {'a form' if len(untold) == 1 else f'{len(untold)} forms'} without box 5 (${_whole(b for b, _ in untold):,}) "
            f"is more than 1.45% of the pay that the other boxes show (${_whole(pay for _, pay in untold):,}). Only box 5 tells "
            "whether that is Additional Medicare Tax, so this estimate credits none of it.")
    if withheld:
        text += (
            " The Additional Medicare Tax your employers withheld — W-2 box 6 above \"your regular Medicare tax "
            "withholding on Medicare wages\" (1.45% of box 5) — is credited with your federal withholding."
        )
    return text


def _overwithheld_notes(
    people: list[tuple[str, IncomeSnapshot]], year: int, knowledge_dir, *, couple_in_one: bool,
) -> list[str]:
    """One employer that withheld more social security tax than one person can owe: "you can't claim the excess on your
    return. The employer should adjust the tax for you. If the employer doesn't adjust the overcollection, you can file a
    claim for refund using Form 843" (Instructions for Form 1040, Schedule 3, excess social security tax withheld)."""
    rule = load_knowledge("federal", year, base_dir=knowledge_dir).tax.employee_social_security
    if rule is None:
        return []
    notes = []
    for whose, person in people:
        for e in _employers(person):
            over = irs_round(e.withheld - rule.max_withholding)
            if over > 0 and couple_in_one and e.forms > 1:  # two forms with one name can be two people's
                notes.append(
                    f"The Forms W-2 of {e.name or 'one employer'} together show ${over:,} more Social Security tax (box 4) than the "
                    f"{year} limit of ${rule.max_withholding:,.2f} for one person. If one of you had all of these forms, the "
                    "employer owes that money back: ask for it, or claim it with Form 843. If they belong to both of you, each has "
                    "a limit of their own: give each spouse's own forms (income.spouse).")
            elif over > 0:
                notes.append(
                    f"{e.name or 'One employer'} withheld ${over:,} more of {whose} Social Security tax (W-2 box 4) than the "
                    f"{year} limit of ${rule.max_withholding:,.2f} for one person. That money is not in this estimate, "
                    f"because the tax return does not pay back the mistake of one employer: ask {e.name or 'the employer'} "
                    f"for it, and if it does not pay, claim it with Form 843 (Instructions for Form 1040, Schedule 3 line "
                    f"{form_line(year, 'sched3.excess_ss', base_dir=knowledge_dir)}).")
    return notes


# A fact that nobody recorded and that moves the result: what this estimate takes for it, the effect of the other answer
# ({by}), and the field that settles it. The keys are those of BottomLineResult.open_facts.
_OPEN_FACTS = {
    "qualified_dividends":
        "Qualified dividends are taxed less than others, and which part of yours is qualified is not recorded (Form 1099-DIV, box "
        "1b). This estimate takes none of them as qualified. If all of them are, the result is {by}. Record box 1b in "
        "qualified_dividends, 0 if it is empty.",
    "treaty_pay":
        "{treaty_pay} Nothing is recorded in treaty_exempt_income, so this estimate taxes all of the pay entered. If that contains "
        "the untaxed part, the result is {by}: record the amount. If Form 1042-S shows the untaxed part, box 1 of your Form W-2 "
        "does not contain it, and nothing changes.",
    "ptc_gap":
        "The premium tax credit needs columns A and B of Form 1095-A, and {ptc_gap} So this estimate counts no credit. {ptc_most}, "
        "the result is {by}. If column B is blank or 0 on the form, find the amount with HealthCare.gov/Tax-Tool or Pub. 974 "
        "(Instructions for Form 8962).",
    "ptc_expected":
        "Your household income is below 100% of the federal poverty line. A premium tax credit then needs this: when the "
        "Marketplace granted the advance payments, it expected an income of at least 100% of that line, and you had told it what "
        "you knew{ptc_alien}. That is usual with advance payments, so this estimate counts the credit. If it is not so, the result "
        "is {by}. The Marketplace's eligibility notice shows the income it expected.",
    "ptc_immigrant":
        "Your household income is below 100% of the federal poverty line, and you had no advance payments for your Marketplace "
        "insurance. Then there is a premium tax credit only for people who are lawfully here without U.S. citizenship and cannot "
        "get Medicaid because of their immigration status. This estimate counts none. If that is your case, the result is {by}.",
    "roth_basis":
        "Your Form 1099-R shows money from a Roth IRA and leaves open how much of it is taxed. This estimate taxes all of it. What "
        "you paid into Roth IRAs yourself comes out first and is not taxed (Form 8606, Part III). After age 59 1/2 nothing is "
        "taxed if your first payment into a Roth IRA was at least five years before. If nothing is taxed, the result is {by}. "
        "Work out the taxed part on that form and record it (retirement_distributions: taxable_override).",
    "spouse_itemizes":
        "This estimate takes the standard deduction. You cannot take it if your spouse itemizes deductions on a separate return "
        "(IRC 63(c)(6)(A)){itemize_head}. Then only your own itemized deductions count ({own_itemized}), and the result is {by}. "
        "Give your spouse's own amounts (income.spouse), also when there are none.",
    "home":
        "No home is recorded for {year}, so the premium tax credit takes the federal poverty line of the 48 states and DC. "
        "Alaska and Hawaii have a higher one: with a home in Alaska the result is {by}. Record where you lived "
        "(state_footprint).",
    "w2_taxes":
        "The Social Security and Medicare tax taken from your pay (W-2 boxes 4 and 6) is not recorded, or not for every form. "
        "{w2_why} If {w2_if}, the result is {by}. Enter boxes 3 to 6 of every form (w2s).",
    "w2_box5":
        "Box 6 of a Form W-2 is given without box 5. The other boxes stand in for box 5 in the Additional Medicare Tax, and nothing "
        "of that box 6 is credited. If box 6 is the usual Medicare tax (1.45%, and 0.9% more on what one employer paid above $200,000), box "
        "5 follows from it and the result is {by}. Enter box 5 of every form (w2s).",
    "w2_box3":
        "Boxes 3 and 7 of a Form W-2 show less pay than the rest of the form, and box 5 is not given. This estimate counts the "
        "higher pay in the Additional Medicare Tax. Below the year's limit for Social Security tax, box 5 is usually the same as boxes 3 "
        "and 7 together: then the result is {by}. Enter box 5 of every form (w2s, or medicare_wages).",
    "employer_names":
        "The credit for too much Social Security tax takes every Form W-2 without an employer's name as another employer. "
        "Only different employers can bring this credit: if one employer gave you several of these forms, the result is {by}. "
        "Record the employer of each form (w2s: employer).",
    "whose_forms":
        "The credit for too much Social Security tax takes all of these employers as ONE person's employers. The limit is per "
        "person: if some of the forms are your spouse's, the result is up to {by}. Give each spouse's own amounts "
        "(income.spouse).",
    "household_member":
        "A cousin, friend, partner or roommate is your dependent only if the person lived with you all year as a member of your "
        "household (IRC 152(d)(2)(H)). This estimate takes it that yours did. If not, the result is {by}: take the person out "
        "of the dependents.",
    "tips_overtime_earner":
        "Tips and overtime are deducted only for the spouse who earned them, and only if that spouse has a Social Security "
        "number valid for work (IRC 224(e) and 225(d)). One of you has none. This estimate takes it that the other one earned "
        "them all; if not, the result is up to {by}. Give each spouse's own amounts (income.spouse).",
    "care_costs":
        "What your employers paid for dependent care (W-2 box 10) stays untaxed only up to what the care cost, and no cost is "
        "recorded. This estimate takes it that the care cost at least as much; if there was no such cost, the result is {by}. "
        "Record the cost of the year (dependent_care_expenses) and for how many people it was (dependent_care_persons).",
    "car_loan_1040nr":
        "The interest on your car loan is deducted here. For 2025 the instructions for Form 1040-NR said that nonresidents "
        "generally cannot deduct it. The draft for {year} no longer says so. If you cannot, the result is {by}.",
    "care_apart":
        "A separate return has no credit for child care, and less of an employer's care benefits stays untaxed. You lived apart "
        "from your spouse all year, so both change if your child lived in your home for more than half of {year} and you paid more "
        "than half of what the home cost (Form 2441, Married Persons Filing Separately). Then the result is {by}. Record it "
        "(household.hoh_qualifying_person, and lived_with_you of the child).",
    "care_unused":
        "If you did not receive the part of the dependent care benefits (W-2 box 10) that is above the care cost, because it "
        "was forfeited or is kept for next year, that part is not income and the result is {by}: record only what you received "
        "(dependent_care_benefits).",
    "care_earners":
        "The dependent care figures take it that BOTH spouses have earned income of at least the cost of the care, because the "
        "lower of the two limits the credit and the untaxed benefits (Form 2441). If one spouse earned nothing, the result is "
        "{by}. Give each spouse's own amounts (income.spouse).",
    "age_65":
        "No date of birth is recorded for {whom}, so this estimate takes the amounts for people under 65. If {born} before "
        "January 2, {birth_year}{number}, the result is {by}.",
    "loss_1211":
        "The law and the form give different limits for the capital loss of a head of household who is still married. The law "
        "allows $1,500 on every separate return of a married person (IRC 1211(b)(1)), and this estimate follows it. Schedule D has "
        "$1,500 only for the status married filing separately, and $3,000 for yours. With $3,000 the result is {by}.",
    "loan_221":
        "The law and the instructions differ on the student loan interest of a head of household who is still married. The law "
        "wants a joint return (IRC 221(e)(2); 26 CFR 1.221-1(b)(3)), so this estimate deducts nothing. The instructions for Form "
        "1040 refuse the deduction only to the status married filing separately. With it the result is {by}.",
    "addmed_3101":
        "The law and the form differ on the Additional Medicare Tax of a head of household who is still married. The law starts at "
        "$125,000 of pay for every married person without a joint return (IRC 3101(b)(2)(B)), and this estimate follows it. Form "
        "8959 has $200,000 for every head of household. With that the result is {by}.",
    "amt_55":
        "The law and the form differ on the alternative minimum tax of a head of household who is still married. The law gives half "
        "of a couple's exemption, ${amt_half:,} (IRC 55(d)(1)), and this estimate follows it. Form 6251 has ${amt_head:,} for every "
        "head of household. With that the result is {by}.",
    "amt_state_tax":
        "The alternative minimum tax (Form 6251) does not allow the deduction for state and local taxes. Of the itemized deductions "
        "you entered, only what is in W-2 box 17 is known to be such tax. If your total holds as much of it as the limit allows, "
        "real estate tax for example, the result is {by}. Record it (other_state_local_taxes; 0 if there is none).",
    "niit_apart":
        "The net investment income tax starts at an income of $200,000 here, because you lived apart from your spouse with your "
        "child at home, so the law does not take you as married (IRC 1411(b)(2) and 7703(b)). The regulation and the instructions "
        "for Form 8960 have $125,000 for people with a nonresident spouse and do not speak of living apart. With $125,000 the "
        "result is {by}.",
    "apart_7703":
        "You can be head of household because your spouse is a nonresident alien. Many other rules still take you as married and "
        "filing separately. That changes if your spouse did not live in your home in the last six months of {year} and your child "
        "lived there for more than half of the year (IRC 7703(b)): the head-of-household result is then {by}. Record "
        "household.spouses_lived_apart_all_year if you lived apart all year, and the child's lived_with_you.",
    "aotc_refundable":
        "The refunded part of the American opportunity credit is counted. It is not refunded if {aotc_if} (Form 8863, line 7). "
        "In that case the result is {by}.",
    "eic_child_ssn":
        "No Social Security number valid for work is recorded for your child. The earned income credit here is therefore the small "
        "one for people without a child, as the IRS instructions for {year} allow. The law of {year} gave such a parent no credit "
        "at all (IRC 32(c)(1)(F), in force until 2020). If the IRS follows the law, the result is {by}.",
    "foreign_tax":
        "You entered foreign tax, and this estimate counts no credit for it. If all of it was taken from interest and dividends "
        "that Forms 1099 report to you, and you meet the other conditions that the Form 1040 instructions list for "
        "Schedule 3, the foreign tax credit needs no Form 1116 and the result is {by}.",
    "spouse_died":
        "Your spouse died in the year of the 65th birthday. A person counts as 65 from the day before that birthday on. This "
        "estimate takes it that your spouse died earlier; if not, the result is {by}. Record the day (household.spouse_died_on).",
    "age_head":
        "For age 65 and blindness the law and the instructions for Form 1040 differ when a head of household is still married. The "
        "law gives each the amount of married people, ${age_each:,}, and counts your spouse too if your spouse has no income and "
        "is nobody's dependent (IRC 63(f) and (g)); this estimate follows it. The chart for the standard deduction has ${age_chart:,} "
        "for every head of household, and nothing for the spouse. With the chart the result is {by}.",
    "spouse_box":
        "On a separate return your spouse's age or blindness raises your standard deduction only if your spouse had no income, files no "
        "return and nobody can claim your spouse as a dependent. This estimate does not count it; if all three are true, the "
        "result is {by}. Give your spouse's own amounts (income.spouse), also when there are none.",
}


def _married_7703_note(keys: set[str], apart: bool | None) -> str:
    """The married-filing-separately rules a nonresident-spouse-route head-of-household figure met (JF1b.10). ``apart``: the
    filer is not married under section 7703 (7703(b)), and only the rules that go by the nonresident spouse are left."""
    rules = [text for key, text in _MARRIED_7703_RULES.items() if key in keys]
    return (
        "You and your spouse lived apart and your child lived with you, so on the head-of-household return you do not count "
        "as married (IRC 7703(b)). What goes by the nonresident spouse stays: " + "; ".join(rules) + "."
        if apart else
        "Head of household on the nonresident-spouse route makes you unmarried ONLY for the filing status — IRC "
        "2(b)(2)(B) reads \"For purposes of this subsection— ... a taxpayer shall be considered as not married at "
        "the close of his taxable year if at any time during the taxable year his spouse is a nonresident alien\" — "
        "so the head-of-household rates and standard deduction apply, while the rules that ask whether a married "
        "individual files a joint return still read you as filing separately: " + "; ".join(rules) + "."
    )


def _hoh_pair_note(
    *, spouse_nra: bool, weighed: bool, unsettled: bool, alternative: int | None, snapshot: bool = True,
    taxpayer_nonresident: bool = False, eitc_child: bool = True, spouse_dual: bool = False,
    candidate: bool = False, ask: str = "", separated: bool = False, apart: bool = False, by_the_form: int | None = None,
) -> str:
    """What a married filer's head-of-household figure is, by route (P-018; Pub 501 and Pub 519).
    ``spouse_dual`` (JF5b part 3b): the spouse's separate return inside it runs under Pub 519 ch. 6's
    dual-status restrictions on either route — the route changes only your return. ``candidate``
    (JF1b.10): the figure is a candidate with no §6013(g)/(h) election recorded, so it exists only
    without one. ``ask``: what to record on the spouse's residency. ``separated``: recorded as living apart with a child at
    home (IRC 32(d)(2)(B)); ``apart``: the same for section 7703. ``by_the_form``: the figure with the standard deduction
    beside a spouse who itemizes."""
    free = (
        " You may take the standard deduction even if your spouse itemizes (Pub 501: \"The head of "
        "household filing status allows you to choose the standard deduction even if your spouse chooses "
        "to itemize deductions.\"), so the better combination is used; the spouse's separate return "
        "itemizes whenever you do (IRC 63(c)(6)(A))."
    )
    if taxpayer_nonresident:
        return (
            "The head-of-household figure prices the confirmed status as given — the residency caveat explains why "
            "a nonresident alien cannot use it (Pub 519 ch. 5)."
            + (" The spouse's separate return inside it is priced on "
               + ("Pub 519 ch. 6's dual-status rules" if spouse_dual else "resident rules")
               + f", and the spouse's residency is not settled — record {ask}."
               if unsettled and snapshot else "")
        )
    text = (
        "The head-of-household figure is your own head-of-household return PLUS the spouse's separate return"
        if snapshot else
        "The head-of-household figure is your own head-of-household return (no spouse income snapshot was given, "
        "so the spouse's separate return is not in it)"
    )
    eitc_quote = (
        "Pub 519 ch. 5: \"Even if you are considered unmarried for head of household purposes because you are "
        "married to a nonresident alien, you may still be considered married for purposes of the earned income "
        "credit (EIC). In that case, you will need to meet the special rule for separated spouses to claim the "
        "credit.\""
    )
    spouse_rules = " on Pub 519 ch. 6's dual-status rules" if spouse_dual else None
    if spouse_nra:
        text += (
            ((spouse_rules or " on Form 1040-NR rules") if snapshot else "")
            + " — head of household here rests on your spouse being a nonresident alien (Pub 501, Considered "
            "Unmarried: \"You are considered unmarried for head of household purposes if your spouse was a "
            "nonresident alien at any time during the year and you don't choose to treat your nonresident spouse "
            "as a resident alien.\"). "
            + ("The earned income credit on it counts you as a separated spouse with a child at home" if separated else
               "No earned income credit is computed on it") + f" — {eitc_quote}"
        )
        if candidate:
            text += (
                " No §6013(g)/(h) election is recorded, so this figure exists only if you and your spouse do NOT make "
                "it — the married-filing-jointly figure is the one under the election."
            )
        if weighed and apart:
            text += free
        elif weighed:
            text += (
                " Both of you use the same method for the deductions, as on the married-filing-separately pair: the standard "
                "deduction is zero for \"a married individual filing a separate return where either spouse itemizes "
                "deductions\", and section 7703 decides who is married there (IRC 63(c)(6)(A) and (g))."
                + (" Form 1040 has the box for a spouse who itemizes only for the status married filing separately. By its "
                   f"words you keep the standard deduction beside your spouse's itemized deductions: then the result is "
                   f"{_phrase(by_the_form)}. The range holds that figure too." if by_the_form is not None else "")
            )
    else:
        text += (
            ((spouse_rules or " on resident rules") if snapshot else "")
            + " — head of household through living apart (Pub 501, Considered Unmarried: \"Your spouse didn't "
            "live in your home during the last 6 months of the tax year\", among its tests)."
        )
        if not eitc_child:
            text += (
                " No earned income credit is computed on it: Pub 501, \"You may be considered unmarried for the "
                "purpose of using head of household status but not for other purposes, such as claiming the EIC\", "
                "and the separated-spouse rule for the EIC needs a qualifying child."
            )
        if weighed:
            text += free
    if unsettled and alternative is not None:
        no_eitc = "" if separated else ", no EITC"
        if snapshot and not spouse_dual:
            other = "resident rules (head of household through living apart)" if spouse_nra else (
                f"Form 1040-NR rules (head of household through the nonresident-spouse rule{no_eitc})")
            priced = f"the spouse's return on {other}"
        else:
            priced = "the other route (" + (
                "head of household through living apart" if spouse_nra
                else f"head of household through the nonresident-spouse rule{no_eitc}") + ")"
        text += (
            f" Your spouse's residency is not settled, so the range also prices {priced}: "
            f"{'+' if alternative >= 0 else '-'}${abs(alternative):,}. Record {ask} to settle it."
        )
    elif unsettled:
        text += (
            " Your spouse's residency is not settled: if the spouse is a U.S. resident, head of household would "
            f"instead need the living-apart test — record {ask} to settle it."
            if spouse_nra else
            f" Your spouse's residency is not settled — record {ask}."
        )
    return text


def _slot_effects(lines: list[CompositionLine]) -> tuple[dict[str, int], dict[str, str]]:
    """Aggregate a ledger's operand effects (and a label) per slot."""
    effects: dict[str, int] = {}
    lbls: dict[str, str] = {}
    for ln in lines:
        if ln.role != _OPERAND:
            continue
        effects[ln.slot] = effects.get(ln.slot, 0) + ln.effect
        lbls.setdefault(ln.slot, ln.label)
    return effects, lbls


def _delta_lines(best: "BottomLineResult", worst: "BottomLineResult") -> list[DeltaLine]:
    """Itemize best-minus-worst per ledger slot; the rows sum EXACTLY to the headline delta.

    This is the attribution the _build_comparison of old threw away (it kept only
    the two bottom lines), forcing callers to rebuild the "where does the
    difference come from" table by hand.
    Because both sides reconcile (sum(effect) == bottom, enforced per computation),
    the per-slot differences sum to best.bottom - worst.bottom by construction —
    still re-checked here so a future aggregation bug fails loudly, never quietly.
    """
    best_fx, best_lbl = _slot_effects(best.lines)
    worst_fx, worst_lbl = _slot_effects(worst.lines)
    rows = []
    for slot in best_fx.keys() | worst_fx.keys():
        b, w = best_fx.get(slot, 0), worst_fx.get(slot, 0)
        if b == w:
            continue
        rows.append(DeltaLine(
            slot=slot,
            label=best_lbl.get(slot) or worst_lbl.get(slot) or slot,
            best_effect=b,
            worst_effect=w,
            delta=b - w,
        ))
    rows.sort(key=lambda r: (-abs(r.delta), r.slot))
    residue = (best.bottom - worst.bottom) - sum(r.delta for r in rows)
    if residue != 0:
        raise RuntimeError(
            f"delta attribution does not reconcile: rows sum to "
            f"{sum(r.delta for r in rows)} but the bottom lines differ by "
            f"{best.bottom - worst.bottom} (residue {residue}) — a ledger stopped reconciling "
            f"or a non-operand row grew a nonzero effect; fix the emitting site, never this check."
        )
    return rows


def _build_comparison(outcomes: dict[str, "BottomLineResult"]) -> StatusComparison | None:
    """Build the side-by-side comparison when >=2 statuses were computed (eval (l))."""
    if len(outcomes) < 2:
        return None
    candidates = [StatusCandidate(status=s, bottom_line=r.bottom) for s, r in outcomes.items()]
    values = [c.bottom_line for c in candidates]
    # Recommended = the most-favorable signed bottom line (most refund / least owed).
    best_status = max(outcomes, key=lambda s: outcomes[s].bottom)
    worst_status = min(outcomes, key=lambda s: outcomes[s].bottom)
    delta = abs(max(values) - min(values))
    statuses = {c.status for c in candidates}
    caveat = _JOINT_LIABILITY_CAVEAT if {_MFJ, _MFS} <= statuses else None
    return StatusComparison(
        candidates=candidates,
        recommended_status=best_status,
        delta=delta,
        delta_lines=_delta_lines(outcomes[best_status], outcomes[worst_status]),
        joint_liability_caveat=caveat,
    )


def _section_6013_recorded(profile: Profile) -> bool:
    """True when residency_facts.section_6013_election is answered True (P-018)."""
    rf = profile.residency_facts
    return rf is not None and _confirmed_true(rf.section_6013_election)


def _prior_year_form(profile: Profile, year: int) -> str | None:
    """The TAXPAYER's return for ``year - 1`` (PriorFilings.return_forms), or None (JF5b)."""
    return residency_profile.prior_year_form(profile, year)


def _prior_year_resident(profile: Profile, year: int) -> bool | None:
    """The TAXPAYER's prior-year residency fact, from PriorFilings.return_forms[year - 1] only — never from
    filed_years (JF5b) — intake's rule (residency_profile.prior_year_resident): a 'not_filed' prior year whose own
    First-Year Choice was open is not a resident year (JR1 review, round 2)."""
    return residency_profile.prior_year_resident(profile, year)


def _lpr_view(ident, year: int) -> tuple[bool, Any]:
    """(is_lawful_permanent_resident, lpr_start) for ``year`` (JR1, P-043) — intake's rule, shared
    (residency_profile.lpr_view): us_person True is a citizen or green-card holder; a recorded green-card start
    after the year makes it not one in that year."""
    return residency_profile.lpr_view(ident, year)


def _us_person_for_year(profile: Profile, year: int) -> bool | None:
    """The taxpayer's per-year U.S.-person answer (JR1 review, TR-2): True for a citizen or green-card holder in
    ``year``, False for a declared non-U.S. person or a green card that started after the year, None unanswered."""
    return residency_profile.us_person_for_year(profile.identity, year)


def _classify_residency(profile: Profile, year: int, *, section_6013_election: bool | None = None):
    """Best-effort residency classification from the profile, or None when not computable.

    The §6013(g)/(h) election (P-018) wins over the visa timeline and day counts:
    under it the couple are "treated for income tax purposes as residents for your
    entire tax year" (Pub 519 ch. 1), so the result is resident-shaped — even with
    no facts on file — and keeps the day-count answer as
    ``classification_without_election``. ``section_6013_election`` None follows the
    profile: the recorded fact, applied only on the marriage the choice needs
    (:func:`_election_marriage_ok` — married for the year, the year of a spouse's
    death included, or an unanswered marital status with a confirmed joint status).

    The TAXPAYER's prior-year residency fact (:func:`_prior_year_resident`, JF5b) is
    passed to the classifier: a prior-year resident who meets the substantial presence
    test is a resident from January 1 (Treas. Reg. 301.7701(b)-4(e)(1)), and one who
    fails it gets a first-position CONTRADICTION reason. A prior-year joint Form 1040
    under the election is not read as residency; the result's reasons say so
    (residency.prior_year_election_reason).
    """
    elected = (
        _section_6013_recorded(profile) and _election_marriage_ok(profile, year)
        if section_6013_election is None
        else section_6013_election
    )
    # JR1 (P-043): a declared U.S. person (a citizen or green-card holder) is classified on the green card
    # test with the recorded green-card start — never as a nonresident; one whose green card started after
    # the year was not a U.S. person in it. JR1 review (TR-1, TR-6): the one call intake makes too
    # (residency_profile.classify_person) — a green card starting inside the year is classified even with no
    # visa timeline, and day counts from I-94 history settle a recount (documented_days).
    result = _classified(
        profile.immigration, profile.residency_facts, year, person=profile.identity,
        prior_year_resident=_prior_year_resident(profile, year), section_6013_election=elected,
        prior_year_return_form=_prior_year_form(profile, year),
    )
    if result is None:
        # No facts, or an incomplete/contradictory timeline that cannot be classified yet — fall back to the
        # us_person best-effort rather than guessing (the election still decides residency when it is in
        # effect; its no-election answer is unknown).
        return residency.classify([], {}, year, section_6013_election=True) if elected else None
    if _prior_year_form(profile, year) == "1040_with_6013_election":
        result = result.model_copy(update={"reasons": [*result.reasons, residency.prior_year_election_reason(year)]})
    return result


def _spouse_6013_status(profile: Profile, year: int) -> str | None:
    """The spouse's residency WITHOUT the election, for residency.section_6013_kind:
    'us' for a declared U.S. person, else the spouse's own classification (or None)."""
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    if sp is None:
        return None
    if sp.us_person is not None and sp.us_person.value is True:
        return "us"
    return _spouse_own_classification(profile, year)


def _gate_classification(
    classification: str | None, imm, rf, year: int, *, prior_year_resident: bool | None = None,
) -> str | None:
    """``classification`` for the IRC 6013(g)(3) gate: 'nonresident' only when it is CERTAIN —
    a nonresident answer that real presence in a missing lookback year could flip is
    unknown (None), and so is one that contradicts a recorded prior-year residency
    (``prior_year_resident`` True — the taxpayer's PriorFilings.return_forms; the spouse
    has no such fact). The rule intake's gate shares (residency.certain_nonresident)."""
    if classification != "nonresident" or imm is None or not imm.visa_timeline:
        return classification
    certain = residency_profile.certain_nonresident(
        imm, rf, year, residency_profile.most_day_counts(imm, rf, year), prior_year_resident=prior_year_resident)
    return classification if certain else None


class _ElectionState(NamedTuple):
    """How the §6013(g)/(h) election stands for one profile and year (P-018)."""

    residency_result: Any
    election: bool          # the figures run under the election
    goes_on: int | None     # the year of the joint return whose choice is taken as going on: nobody recorded that it ended
    implied: bool           # read from a confirmed joint status, not recorded
    declined: bool          # residency_facts.section_6013_election recorded False
    marital_inferred: bool  # a recorded election applied on an unanswered marital status + a married status
    own_classification: str | None  # the taxpayer's residency WITHOUT the election
    kind: str               # residency.section_6013_kind: 'g' / 'h' / 'either'
    precondition_unmet: bool  # sought (recorded or implied) but NOT applied: neither spouse a US citizen/resident
    unavailable: bool       # the IRC 6013(g)(3) facts hold (sought or not): neither spouse a US citizen/resident
    nonresident_in_couple: bool  # the no-election facts put a (possible) nonresident in the couple
    no_joint: bool          # no joint return on these facts: a recorded decline, or precondition_unmet
    joint_blocked: bool     # a confirmed MFJ status that no_joint rules out — priced MFS, named first
    taxpayer_6013: str | None = None  # section_6013_kind's inputs: 'us' for a declared U.S. person,
    spouse_6013: str | None = None    # else the no-election classification (JF5b part 3a's NIIT default)
    certain_6013: tuple[str | None, str | None] = (None, None)  # the two again, None for a nonresident answer that may flip


def _election_state(profile: Profile, year: int) -> _ElectionState:
    """Classify residency once, applying the §6013(g)/(h) election before any rule (P-018).

    A recorded election applies on the marriage it needs (:func:`_election_marriage_ok`).
    A confirmed joint status of a filer whose own residency is nonresident (or a
    dual-status year) IS the election posture: a joint return with a nonresident alien
    exists only under it (Pub 519, FAQ: "Generally, you cannot file as married filing
    jointly if either spouse was a nonresident alien at any time during the tax year"),
    so the figure is never a joint return under 1040-NR rules — unless the election is
    recorded as DECLINED, the user's explicit fact, which beats that reading. An
    election (recorded or implied) is NOT applied when the recorded facts show neither
    spouse a U.S. citizen or resident (IRC 6013(g)(3); a spouse of unknown residency
    cannot be judged, so it applies). ``joint_blocked``: a confirmed joint status those
    facts rule out, which the estimate prices married-filing-separately and names
    first. compare_scenarios reads this too, so a comparison says what each scenario
    ran under.
    """
    base = _classify_residency(profile, year, section_6013_election=False)
    own = base.classification if base is not None else None
    rf = profile.residency_facts
    declined = rf is not None and rf.section_6013_election is not None and rf.section_6013_election.value is False
    confirmed = _confirmed_status(profile)
    marriage_ok = _election_marriage_ok(profile, year)
    recorded = _section_6013_recorded(profile) and marriage_ok
    spouse_direction = _spouse_nra_direction(profile, year) if _married_for_year(profile, year) or (
        _marital(profile) is None and confirmed in _MARRIED_STATUSES) else None
    # A choice made with an earlier return goes on (IRC 6013(g)(3)) for a citizen or resident beside a spouse who is no
    # resident on their own. Where the filer is the nonresident, the point still waits for the answer (JF5b part 3b).
    us = _us_person_for_year(profile, year)
    earlier = residency_profile.earlier_choice(profile, year) if spouse_direction is not None and (
        us is True or own == "resident" or own is None and us is None and not _foreign_citizen(profile)) and (
        own not in ("nonresident", "dual_status_candidate")) else None
    goes_on = earlier if marriage_ok else None
    implied = (
        not recorded and not declined and own in ("nonresident", "dual_status_candidate")
        and marriage_ok and confirmed == _MFJ
    )
    # JR1 review (TR-2): the per-year view — a green card that started after the year is not a U.S. person in it.
    us_declared = _us_person_for_year(profile, year) is True
    taxpayer = "us" if us_declared else own
    spouse = _spouse_6013_status(profile, year)
    # IRC 6013(g)(3): "shall not apply for any taxable year if neither spouse is a citizen or
    # resident of the United States at any time during such year" — judged on the recorded
    # facts (both classify full-year nonresident; neither declared a U.S. person), and a
    # nonresident answer that a missing lookback year could flip is unknown, never
    # asserted (residency.certain_nonresident — intake's gate shares it).
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    certain = (
        _gate_classification(
            taxpayer, profile.immigration, profile.residency_facts, year,
            prior_year_resident=_prior_year_resident(profile, year),
        ),
        _gate_classification(spouse, sp.immigration, sp.residency_facts, year) if sp is not None else None,
    )
    unavailable = certain == ("nonresident", "nonresident")
    unmet = (recorded or implied) and unavailable
    election = (recorded or implied or goes_on is not None) and not unmet
    residency_result = _classify_residency(profile, year, section_6013_election=True) if election else base
    nonresident_in_couple = own in ("nonresident", "dual_status_candidate") or spouse_direction is not None
    no_joint = not election and ((declined and nonresident_in_couple) or unmet)
    return _ElectionState(
        residency_result=residency_result,
        election=election,
        goes_on=goes_on,
        implied=implied and election,
        declined=declined,
        marital_inferred=election and not implied and goes_on is None and _marital(profile) is None,
        own_classification=own,
        # A recorded answer on (h) facts may be an earlier 6013(g) election still in effect
        # ('either'); a joint status read as the election, or the election as a CANDIDATE with
        # no answer recorded (JF5b part 3b), is a new choice. A prior-year joint return under the
        # election makes it 6013(g), which continues (residency.section_6013_kind).
        kind="g" if goes_on is not None else residency.section_6013_kind(
            taxpayer, spouse, recorded=_section_6013_recorded(profile),
            prior_year_election=_prior_year_form(profile, year) == "1040_with_6013_election",
        ),
        precondition_unmet=unmet,
        unavailable=unavailable,
        nonresident_in_couple=nonresident_in_couple,
        no_joint=no_joint,
        joint_blocked=no_joint and confirmed == _MFJ,
        taxpayer_6013=taxpayer,
        spouse_6013=spouse,
        certain_6013=certain,
    )


# Form 8843 (2025), Who Must File and When and Where To File (irs.gov/pub/irs-pdf/
# f8843.pdf, read 2026-09-25). The election changes residency for income tax, not the
# substantial presence test's day count, so an exempt individual's days are still
# excluded — and FICA and every later year's SPT follow that count (P-018).
_FORM_8843_UNDER_ELECTION = (
    "Form 8843 — the exempt-individual days are still excluded from the substantial presence test under the "
    "election (FICA and later years' residency follow that count). Form 8843 (2025), Who Must File: an alien "
    "individual \"must file Form 8843 to explain the basis of your claim that you can exclude days of presence "
    "in the United States for purposes of the substantial presence test because you: • Were an exempt "
    "individual\". Its When and Where To File covers only attaching it to the nonresident return and mailing "
    "it alone when no return is due — it does not address a joint Form 1040, so confirm how to file it with "
    "the election return."
)


def _phrase(v: int) -> str:
    return f"a refund of about ${v:,}" if v > 0 else (f"owing about ${-v:,}" if v < 0 else "breaking even")


def _signed_dollars(value: int) -> str:
    return f"{'+' if value >= 0 else '-'}${abs(value):,}"


def _missing_lookback_text(imm, rf, year: int) -> str:
    """The lookback years a person's timeline covers but their day counts lack, as text."""
    if imm is None or not imm.visa_timeline or rf is None:
        return f"{year - 1} or {year - 2}"
    days = {y: a.value for y, a in rf.days_in_us.items() if a is not None and a.value is not None}
    years = residency.missing_lookback_years(imm.visa_timeline, days, year)
    return " and ".join(str(y) for y in years) if years else f"{year - 1} or {year - 2}"


# What a year can be for somebody who is no U.S. person: its name, and the rules that price it.
_RESIDENCIES = {
    "resident": ("a Form 1040 (resident alien)", "Form 1040 rules"),
    "dual_status_candidate": ("a dual-status", "a dual-status year"),
    "nonresident": ("a Form 1040-NR (nonresident alien)", "Form 1040-NR rules"),
}


def _foreign_citizen(profile: Profile) -> bool:
    """The recorded citizenship is that of another country."""
    recorded = getattr(profile.identity, "citizenship_country", None)
    country = str(recorded.value).strip().upper().replace(".", "") if recorded is not None and recorded.value else ""
    return country not in ("", "US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA", "THE UNITED STATES")


def _open_residencies(profile: Profile, year: int, *, spouse: bool = False) -> tuple[str, ...]:
    """The answers that missing day counts leave open for you, or for your spouse; empty where they leave one, or where more
    than day counts is missing."""
    person = profile.household.spouse if spouse else profile.identity
    source = person if spouse else profile
    opened = residency_profile.open_counts(
        source.immigration, source.residency_facts, year, person=person,
        **({} if spouse else {"prior_year_resident": _prior_year_resident(profile, year),
                              "prior_year_return_form": _prior_year_form(profile, year)}))
    return tuple(r for r in _RESIDENCIES if opened is not None and r in opened.possible and len(opened.possible) > 1)


def _unsettled_residency_notes(
    profile: Profile, year: int, *, primary: str, contradiction: str | None, flip_reason: str | None,
    resident_reading: int | None, election: bool, spouse_result, spouse_flip_reason: str | None,
    spouse_flip_alternative: int | None, unsettled_result=None, other_readings: dict[str, int],
    residencies: Iterable[str], other_status: str,
) -> list[str]:
    """The notes an unsettled nonresident answer puts FIRST in the estimate (JF5b, P-018).

    The taxpayer's CONTRADICTION with a recorded prior-year residency (residency's
    first-position reason, a labeled judgment) and classify's "may be WRONG" reason, each
    quoted as the classifier gives it, with the resident reading the range prices; then the
    spouse's own answer that may flip, with the spouse-resident reading of the two-return
    MFS pair. ``residencies``: the answers that the recorded facts leave open, the point's first,
    ``other_readings`` the figures of the others.
    """
    notes: list[str] = []

    def bracket(reading: str) -> str:
        return (
            f" The point prices Form 1040-NR rules; the range ALSO prices the same inputs under RESIDENT rules for "
            f"the whole year ({primary}: {_signed_dollars(resident_reading)}, + refund / - owed) — {reading}."
        )

    under_election = (
        " The figures here run under the §6013(g)/(h) election and are a resident's either way; this answer still "
        "decides FICA (the withheld-in-error note) and the election's precondition."
    )
    if contradiction is not None:
        text = contradiction
        if resident_reading is not None:
            text += bracket(
                f"the reading in which the timeline is incomplete (reading (1) above) and {year} meets the "
                f"substantial presence test after all: as a prior-year resident you would then be a resident from "
                f"January 1 (Treas. Reg. 301.7701(b)-4(e)(1)), so this full-year figure is that reading; under "
                f"readings (2) and (3) the Form 1040-NR point stands"
            )
        elif election:
            text += under_election
        notes.append(text)
    if flip_reason is not None:
        text = flip_reason
        if resident_reading is not None and contradiction is None and "provably incomplete" in flip_reason:
            # JR1 (P-043): a truncated timeline — the earlier U.S. time it leaves out, not a missing count.
            text += bracket(
                f"if the earlier U.S. time the timeline leaves out makes {year} meet the substantial presence test, "
                f"residency would start on the first day of presence in {year} (January 1 if {year - 1} was a "
                f"resident year too), so this full-year figure is the favorable bound"
            )
        elif resident_reading is not None and contradiction is None:
            years = _missing_lookback_text(profile.immigration, profile.residency_facts, year)
            start = (
                f"the first day of presence in {year}"
                if _prior_year_resident(profile, year) is False
                else f"the first day of presence in {year} (January 1 if you were also a U.S. resident during "
                f"{year - 1} — record the return you filed for {year - 1} in prior_filings.return_forms)"
            )
            text += bracket(
                f"if real presence in {years} meets the substantial presence test — residency would then start on "
                f"{start}, so this full-year figure is the favorable bound"
            )
        elif election and contradiction is None:
            text += under_election
        notes.append(text)
    if unsettled_result is not None and contradiction is None and flip_reason is None:
        # JR1 (P-043): an answer classify does not call definitive for another reason — its open questions name
        # what settles it; the figure is bracketed by the reading the open question allows.
        # The CHECK THE PRIOR-YEAR RETURN judgment has its own note (JR1 review, TR-4) — not repeated here.
        why = [r for r in residency.material_reasons(unsettled_result)
               if not r.startswith((residency.FIRST_YEAR_CHOICE_PREFIX, residency.PRIOR_YEAR_CHECK_PREFIX))]
        asks = ", ".join(q for q in unsettled_result.open_questions if q != "immigration.first_us_entry")
        lead = (
            f"RESIDENCY NOT SETTLED (federal return: {unsettled_result.return_form}) — the "
            f"{unsettled_result.classification.replace('_', ' ')} "
            f"answer for {year} is not definitive" + (f" until {asks} is answered" if asks else "") + ". "
            + (" ".join(why) + " " if why else "")
        )
        if resident_reading is not None:
            lead += bracket("the reading in which the recount or the missing facts make you a resident").lstrip()
        for reading, amount in other_readings.items():
            lead += (
                ("The point prices a dual-status year" if unsettled_result.classification == "dual_status_candidate" else
                 "The point prices Form 1040 rules for the whole year")
                + "; the range ALSO prices the same inputs as "
                + ("a full-year NONRESIDENT (Form 1040-NR rules" if reading == "nonresident"
                   else "a DUAL-STATUS year (Pub 519 ch. 6's restrictions — a full-year approximation, which "
                        "taxfill does NOT SUPPORT as a return")
                + f"; {other_status}: {_signed_dollars(amount)}, + refund / - owed)."
            )
        notes.append(lead)
    elif other_readings:
        who = (
            f"your recorded visa history does not classify {year} (whether a green-card holder's {year} is a "
            f"resident year from January 1 or a dual-status year turns on the U.S. time before the card)"
            if _us_person_for_year(profile, year) is True else
            "you are recorded as a citizen of another country (identity.citizenship_country), and not whether you are also a U.S. "
            "citizen or hold a green card (identity.us_person)" if _us_person_for_year(profile, year) is None else
            f"you are not a U.S. person in {year}, and the facts recorded do not settle your residency"
        )
        first, *_ = residencies
        notes.append(
            f"RESIDENCY NOT DETERMINED (federal return: undetermined) — {who}, so this is either "
            f"{' or '.join(_RESIDENCIES[r][0] for r in residencies)} year. The point prices {_RESIDENCIES[first][1]}; the range "
            "ALSO prices " + " and ".join(
                f"{_RESIDENCIES[r][1]} ({other_status}: {_signed_dollars(n)}, + refund / - owed)" for r, n in other_readings.items())
            + ". Record " + ("identity.us_person and, if the answer is no, " if _us_person_for_year(profile, year) is None else "")
            + f"{_residency_ask(profile, year)} to settle it."
        )
    if spouse_flip_reason is not None and spouse_result is not None:
        sp = profile.household.spouse if profile.household is not None else None
        years = _missing_lookback_text(sp.immigration if sp else None, sp.residency_facts if sp else None, year)
        text = (
            f"The SPOUSE's own nonresident classification may be WRONG: the spouse's days in the U.S. have no entry "
            f"for {years} although the spouse's visa timeline covers {'them' if ' and ' in years else 'it'} "
            f"(counted as 0 days), and with "
            f"{spouse_result.spt.days_current_year} day(s) present in {year} (at least 31) real presence in {years} "
            f"could bring the weighted 3-year total to 183 and FLIP the spouse to resident (IRS Pub. 519, "
            f"substantial presence test)."
        )
        presence = f"real presence in {years}"
        ask = f"the spouse's days in the U.S. for {years} (0 is a valid answer)"
        left_out = re.search(r"provably incomplete — (.+?)\. Earlier U\.S\. time", spouse_flip_reason)
        if left_out is not None:   # not a count is missing, but the time before the first recorded status
            presence = "the earlier U.S. time"
            evidence = re.sub(r", and USCIS.*", ", a permission to work that only follows studies here",
                              left_out.group(1).replace("your first", "the first"))
            ask = ("every U.S. status the spouse held since the first entry, with its dates (household.spouse.immigration."
                   "visa_timeline), and the days of each year in it (household.spouse.residency_facts.days_in_us)")
            text = (
                "The SPOUSE's own nonresident classification may be WRONG: the spouse's visa timeline leaves out earlier U.S. "
                f"time. In it {evidence}. A student's days stay uncounted for five "
                "calendar years at most (IRC 7701(b)(5)(E)(ii)). If the time left out has used them up, the days of "
                f"{year} count, and the spouse can be a resident.")
        if spouse_flip_alternative is not None:
            text += (
                f" The spouse's separate return was priced on Form 1040-NR rules for the point; the range ALSO prices "
                f"it under RESIDENT rules for the whole year — married filing separately would then total "
                f"{_signed_dollars(spouse_flip_alternative)} (+ refund / - owed) — if {presence} meets "
                f"the substantial presence test, the spouse's residency would then start on the first day of "
                f"presence in {year} (January 1 if the spouse was also a U.S. resident during {year - 1}, which real "
                f"presence in {year - 1} can itself establish), so this full-year figure is the favorable bound."
            )
        text += f" Record {ask} and rerun."
        notes.append(text)
    return notes


# ── JW2a (walkthrough P1-07): the state and local tax the inputs show, against the standard deduction ──────
# "Close" is this estimate's own threshold, not a tax rule: the tax alone, after the limit, is at least half
# of the standard deduction, so the other Schedule A items (below) could plausibly carry the total past it.
_SALT_CLOSE_SHARE = Decimal("0.5")
# Schedule A (Form 1040) (2025) and its instructions, read 2026-11-12. Line 5a: "State and local income taxes
# withheld from your salary during 2025. Your Form(s) W-2 will show these amounts", and "Mandatory contributions
# you made to the California, New Jersey, or New York Nonoccupational Disability Benefit Fund; Rhode Island
# Temporary Disability Benefit Fund; or Washington State Supplemental Workmen's Compensation Fund", "State and
# local estimated tax payments made during 2025, including any part of a prior year refund that you chose to have
# credited to your 2025 state or local income taxes" (read 2026-11-16: the payment date decides the year), and
# "Mandatory contributions to state family leave programs". Line 5c: personal property taxes "but only if the
# taxes were based on value alone and were imposed on a yearly basis ... You can deduct only the part of the fee
# that was based on the car's value." Line 3 of the form: "Multiply line 2 by 7.5% (0.075)". Lines 5b, 8a, 11.
# Pub. 17 (2025), p. 97, read 2026-12-24: "Employee contributions to private or voluntary disability plans aren't
# deductible." A flat occupational tax, and New York's insurers: compute/w2.py.
_ITEMS_TO_COLLECT: tuple[str, ...] = (
    "other state and local taxes: a mandatory state disability or family leave contribution (often W-2 box 14, "
    "box 14a from 2026; the Schedule A instructions for state and local income taxes list the funds that count; a "
    "voluntary or private plan such as California's VPDI and a flat local tax such as Pennsylvania's LST do not, and "
    "New York's NYSDI and NYPFL do for certain only when the insurer is the state's own, NYSIF), "
    "local income tax (W-2 box 19), state estimated payments made during the year (by payment date, including a "
    "prior-year state refund applied to the year), and the value-based part of a yearly vehicle licence or "
    "registration fee",
    "real estate tax on a home you own",
    "home mortgage interest (Form 1098)",
    "gifts to charity",
    "medical and dental costs, if large: only the part over 7.5% of AGI counts",
)


# The State and Local Tax Deduction Worksheet, Instructions for Schedule A (2025), read 2026-11-12, 2026-11-13 and
# 2026-12-17: the worksheet lives in schedule_a.salt_limit (P1-09), shared with calc op schedule_a_deductions, which
# rounds each worksheet line to whole dollars and halves the rounded result for a separate return. The worksheet's
# income figure is AGI plus the Puerto Rico, Form 2555 and Form 4563 amounts; the estimate passes AGI alone.
def _salt_limit(block: dict, agi: int, status: str) -> tuple[int, bool]:
    """(the year's limit on the state and local tax deduction for one return, whether the income phase-down
    reduced it) — :func:`taxfill_core.schedule_a.salt_limit` without its steps. AGI stands in for the worksheet's
    income figure: the Puerto Rico, Form 2555 and Form 4563 add-backs are not modeled."""
    limit, reduced, _ = salt_limit(block, agi, status)
    return limit, reduced


def _salt_source(paid_box17: int, paid_other: int) -> str:
    parts = [f"W-2 box 17 ${paid_box17:,}"] if paid_box17 else []
    if paid_other:
        parts.append(f"other_state_local_taxes ${paid_other:,}")
    return " + ".join(parts)


# Schedule B (Form 1040), read on each year's form (2023, 2024, 2025; the 2026 draft created 4/7/26): "Note: If
# line 4 is over $1,500, you must complete Part III" and the same for line 6; Instructions for Form 1040 (2025),
# line 2b: "you must fill in and attach Schedule B if the total is over $1,500 or any of the other conditions
# listed at the beginning of the Schedule B instructions applies to you", and line 3b the same for dividends.
_SCHEDULE_B_OVER: dict[int, int] = {2023: 1500, 2024: 1500, 2025: 1500, 2026: 1500}
_ROADMAP_NOTE = (
    "Entries marked 'Likely:' are derived from the inputs given so far — a schedule or form is listed only when "
    "one of them or a line of this figure implies it — so the list is NOT exhaustive and each entry is to confirm against the "
    "form's own instructions. The dollar figures in this estimate are the FEDERAL return only: a 'State return' "
    "entry names a return the state footprint requires (state_scope has the role, forms and warnings), and no "
    "state tax is estimated."
)


# Sources for _likely_forms, read 2026-11-12/13. Instructions for Form 1040 (2025) — line 7a: "If you sold a capital
# asset, such as a stock, bond, or digital asset, you must complete and attach Form 8949 and Schedule D" (two
# exceptions follow); Schedule 2 line 11: "See Form 8959 and its instructions if the total of your 2025 wages and
# any self-employment income was more than" the status's amount (knowledge tax.additional_medicare_tax carries
# them, and the estimate prices the tax); Schedule 3 line 1: "If you paid income tax to a foreign country or U.S.
# territory, you may be able to take this credit. Generally, you must complete and attach Form 1116 to do so", then
# "Exception. You don't have to complete Form 1116 to take this credit if all of the following apply" (five
# conditions; the entry points there and repeats none of them). Instructions for Form 8889 (2025), Who Must File:
# "You, your employer, or someone else made contributions to your HSA." Instructions for Form 8606 (2025), Who Must
# File: "You made nondeductible contributions to a traditional IRA for 2025", "You received distributions from a
# traditional IRA in 2025 and your basis in these IRAs is more than zero", "You converted an amount from a
# traditional IRA to a Roth IRA in 2025", and distributions from a Roth IRA "other than a rollover, recharacterization, or
# return of certain contributions".
def _likely_forms(
    income: IncomeSnapshot, year: int, lines: list[CompositionLine], itemizing: "ItemizingComparison | None",
) -> list[str]:
    """The schedules and forms a Form 1040 filer's inputs imply (JW2a, P1-07) — each from an input that is
    present. The entries name forms, never line numbers (P-015); the sources are quoted in the comment above."""
    people = [income, *([income.spouse] if income.spouse is not None else [])]
    out: list[str] = []
    slots = {ln.slot: ln for ln in lines}
    deduction = slots.get("deduction")
    if deduction is not None and deduction.label.startswith("Less: itemized deductions") and deduction.amount:
        out.append(f"Likely: Schedule A (Form 1040) — this estimate itemizes ${-deduction.amount:,}.")
    elif itemizing is not None and itemizing.verdict == "exceeds_standard":
        out.append(
            f"Likely: Schedule A (Form 1040) — the state and local tax already known (${itemizing.deductible:,} "
            f"after the limit) is more than the ${itemizing.standard_deduction:,} standard deduction; total the "
            f"schedule and pass itemized_deductions.")
    elif itemizing is not None:
        out.append(
            f"Compare: Schedule A (Form 1040) or the standard deduction — state and local tax of "
            f"${itemizing.state_local_tax_paid:,} is already known against a ${itemizing.standard_deduction:,} "
            f"standard deduction; collect the other itemized deductions before settling (itemizing_comparison).")
    interest = sum(p.interest for p in people)
    dividends = sum(p.dividends for p in people)
    over = _SCHEDULE_B_OVER.get(year)
    if over is None:
        if interest or dividends:
            out.append(f"Likely: Schedule B (Form 1040) if taxable interest or ordinary dividends pass the {year} "
                       f"form's threshold (not carried here for {year}) — ${interest:,} and ${dividends:,} were given.")
    elif interest > over or dividends > over:
        which = [part for part, on in (
            (f"taxable interest of ${interest:,}", interest > over),
            (f"ordinary dividends of ${dividends:,}", dividends > over)) if on]
        out.append(f"Likely: Schedule B (Form 1040) — {' and '.join(which)} "
                   f"{'are each' if len(which) > 1 else 'is'} over ${over:,}.")
    if any(p.capital_gain_long or p.capital_gain_short for p in people):
        out.append("Likely: Schedule D (Form 1040) — capital gains or losses were given.")
        out.append("Likely: Form 8949 — the sales behind them are listed there, unless one of the exceptions in "
                   "the Form 1040 instructions (Capital Gain or (Loss)) applies.")
    hsa = sum(_coded_total(p.w2s, "W") for p in people)
    if hsa:
        out.append(f"Likely: Form 8889 — W-2 box 12 code W shows ${hsa:,} of HSA contributions (one form per "
                   f"account holder).")
    converted = any(item.converted_to_roth for p in people for item in p.retirement_distributions)
    from_roth = any(_from_roth(item) for p in people for item in p.retirement_distributions)
    basis = any(p.ira_pool is not None and (p.ira_pool.nondeductible_contributions_this_year
                                            or p.ira_pool.basis_carryforward) for p in people)
    if converted or basis or from_roth:
        why = " and ".join(part for part, on in (
            ("money came out of a Roth IRA", from_roth),
            ("a traditional IRA amount was converted to a Roth IRA", converted),
            ("nondeductible IRA contributions or basis were given", basis)) if on)
        out.append(f"Likely: Form 8606 — {why} (one form per person).")
    foreign_tax = _foreign_tax_paid(income)
    if foreign_tax:
        out.append(f"Likely: Schedule 3 (Form 1040), the foreign tax credit — ${foreign_tax:,} of foreign tax was "
                   f"given; Form 1116 unless the exception in the Form 1040 instructions (Foreign Tax Credit) "
                   f"applies. The credit is not in this estimate.")
    if any(p.self_employment_net for p in people):
        out.append("Likely: Schedule C (Form 1040) — self-employment income or loss was given"
                   + ("; and Schedule SE — self-employment tax is in this estimate."
                      if slots.get("se_tax") is not None and slots["se_tax"].amount else "."))
        if "qbi_deduction" in slots:
            out.append("Likely: Form 8995 (the qualified business income deduction in this estimate).")
    return out


# What the lines of the figure need, read 2026-12-23. Instructions for Form 1040 (2025): the EIC worksheets, "If you have a
# qualifying child, complete and attach Schedule EIC" (every year since 2019); line 28, "complete Schedule 8812 and attach
# it", which since the 2021 edition figures the other child credits too (before, a worksheet in the instructions did);
# Schedule 2 line 8, Form 5329 and its exception for code 1; Schedule 2 lines 11 and 12, Forms 8959 and 8960; "you must
# attach Form 8962 to your return to reconcile", except for 2020 (IRS, IR-2021-84); line 1e, Form 2441 for box 10 of a W-2.
# Draft Instructions for Form 1040 (2026), Schedule 3-A: complete it "only if you have" amounts of the EIC, the additional
# child tax credit or the refundable American opportunity credit (or the adoption credit, not in this estimate).
def _forms_of_the_figure(
    income: IncomeSnapshot, year: int, lines: list[CompositionLine], eic_child: bool,
) -> list[str]:
    """The forms behind the credits and the additional taxes of a Form 1040 or 1040-NR figure."""
    on = {ln.slot for ln in lines if ln.amount}
    people = [income, *([income.spouse] if income.spouse is not None else [])]
    child_credits = {"actc_refundable", "ctc_refundable_2021"} | (
        {"ctc_odc_nonrefundable", "odc_nonrefundable"} if year >= 2021 else set())
    entries = (
        ("eitc" in on and eic_child, "Schedule EIC (Form 1040) — for the earned income credit of somebody with a child at home."),
        (on & child_credits, "Schedule 8812 (Form 1040) — the credit for children or other dependents is in this estimate."),
        (year >= 2026 and on & {"eitc", "actc_refundable", "aotc_refundable"},
         "Schedule 3-A (Form 1040) — new for 2026, for the earned income credit, the additional child tax credit and the "
         "refundable American opportunity credit."),
        (on & {"education_credits_nonrefundable", "aotc_refundable"},
         "Form 8863 — an education credit is in this estimate."),
        (on & {"dependent_care_credit_nonrefundable", "dependent_care_credit_refundable_2021"}
         or any(p.dependent_care_benefits for p in people),
         "Form 2441 — for the child and dependent care credit, or for dependent care benefits in box 10 of a W-2."),
        ("schedule_1a_deductions" in on,
         "Schedule 1-A (Form 1040) — deductions for tips, overtime, car loan interest or an age of 65 are in this estimate."),
        (on & {"net_ptc", "aptc_repayment"} or year != 2020 and any(p.aca_aptc for p in people),
         "Form 8962 — it settles the premium tax credit with the advance payments on Form 1095-A."),
        (on & {"additional_medicare_tax", "additional_medicare_withholding"},
         "Form 8959 — Medicare wages or self-employment income are over the Additional Medicare Tax threshold for this "
         "filing status, or Medicare tax was withheld above the regular rate."),
        (on & {"nonresident_investment_tax", "nonresident_social_security_tax"},
         "Schedule NEC (Form 1040-NR) — for the income taxed at a flat rate, such as dividends or Social Security benefits."),
        ("alternative_minimum_tax" in on, "Form 6251 — the alternative minimum tax is in this estimate."),
        ("niit" in on, "Form 8960 — net investment income tax is in this estimate."),
        (on & {"early_distribution_additional_tax", "ira_excess_contribution_excise"}
         or any(item.early_exception_amount for p in people for item in p.retirement_distributions),
         "Form 5329 — for the additional tax on an early distribution or on an excess IRA contribution, and to claim an "
         "exception. Not needed when all of it is an early distribution, code 1 in box 7 of every Form 1099-R is right and "
         "no exception applies."),
    )
    return [f"Likely: {text}" for needed, text in entries if needed]


def _state_return_entries(profile: Profile, year: int, knowledge_dir) -> list[str]:
    """One entry per state return the profile's state footprint requires (statescope) — named, never priced."""
    if profile.state_footprint.get(year) is None:
        return []
    from taxfill_core.statescope import state_scope  # noqa: PLC0415

    role_words = {"resident": "resident", "part_year": "part-year resident", "nonresident": "nonresident"}

    def forms_text(forms: list[str]) -> str:
        """The forms in one short phrase: a pack's form note can run to a paragraph, so the entry keeps its first
        sentence (at most 160 characters) and state_scope keeps the rest."""
        text = ", ".join(forms).strip()
        if not text:
            return "see the state revenue department"
        head = text.split(". ")[0].rstrip(".")
        if len(head) > 160:
            head = head[:160].rsplit(" ", 1)[0]
        return head if head == text.rstrip(".") else head + " … (state_scope has the full note)"

    return [
        f"State return: {f.state} {role_words.get(f.filing_role, f.filing_role)} return — "
        f"{forms_text(f.forms)} (state tax is not estimated here)."
        for f in state_scope(profile, year, base_dir=knowledge_dir).states if f.must_file
    ]


def _undetermined_return_entry(open_questions: list[str]) -> str:
    """The roadmap's return entry when residency is not settled (JR1, P-043)."""
    asks = [q for q in open_questions if q != "immigration.first_us_entry"] or list(open_questions)
    return (
        "Undetermined: Form 1040 (resident alien) or Form 1040-NR (nonresident alien) — or a dual-status year, which "
        "taxfill does not support — the residency answer is not settled"
        + (f"; answer {', '.join(dict.fromkeys(asks))} (the residency tool) first" if asks else "")
        + " (see the RESIDENCY notes in the assumptions)."
    )


def _form_8843_entry(profile: Profile, year: int, result) -> list[str]:
    """['Form 8843'] only when an F/J/M/Q exempt-individual period reaches the year (JR1): the exempt years
    classify found, else a declared F/J/M/Q period overlapping the year."""
    if result is not None:
        exempt = year in result.exempt_years.fully_exempt_years or year in result.exempt_years.partially_exempt_years
        return ["Form 8843"] if exempt else []
    imm = profile.immigration
    overlap = imm is not None and any(
        residency.is_exempt_category_status(p.status) and p.start.year <= year and (p.end is None or p.end.year >= year)
        for p in imm.visa_timeline
    )
    return ["Form 8843"] if overlap else []


def _build_roadmap(
    profile: Profile, year: int, result=None, *, kind: str = "either", income: IncomeSnapshot | None = None,
    lines: list[CompositionLine] | None = None, itemizing: "ItemizingComparison | None" = None, eic_child: bool = False,
    knowledge_dir=None,
) -> Roadmap:
    """Returns/forms (from residency when computable, else us_person), missing docs, time.

    ``kind`` is the §6013 choice (residency.section_6013_kind) when the election is applied. JW2a: with
    ``income`` (and the primary figure's ``lines``) a Form 1040 filer also gets the schedules and forms the
    inputs imply, and every filer the state return(s) the state footprint requires."""
    forms: list[str] = []
    form_1040 = False   # a whole-year Form 1040 (never the dual-status pair): the likely list applies
    if result is not None:
        if result.section_6013_election:
            # P-018: under the election both spouses file as residents; the election is
            # made ON the return, and IRC 6013(g) and 6013(h) take different statements
            # (Pub 519 ch. 1, How To Make the Choice / Choosing Resident Alien Status).
            forms = ["Form 1040", "§6013(g)/(h) election: " + residency.section_6013_texts(kind)[2]]
            form_1040 = True
            exempt_this_year = year in result.exempt_years.fully_exempt_years or (
                year in result.exempt_years.partially_exempt_years
            )
            if result.classification_without_election in ("nonresident", "dual_status_candidate") and (
                exempt_this_year
            ):
                forms.append(_FORM_8843_UNDER_ELECTION)
        elif not result.definitive and result.classification != "dual_status_candidate":
            # JR1 (P-043): an answer classify does not call definitive names no return form.
            forms = [_undetermined_return_entry(result.open_questions), *_form_8843_entry(profile, year, result)]
        elif result.classification == "resident":
            forms, form_1040 = ["Form 1040"], True
        elif result.classification == "nonresident":
            forms = ["Form 1040-NR", *_form_8843_entry(profile, year, result)]
        else:  # dual_status_candidate — ONE return + ONE statement for the split year (Pub 519 ch. 6)
            # JR1 (P-043) / P-045 audit: the dual-status return is prepared only by calc op dual_status_return inside
            # its TY2025 wage-only bounds; outside them the steps stay, as the hand-off. Pub 519 (2025) p. 48 marks the 2025 return with the new
            # "Other" checkbox; earlier years' instructions say "across the top".
            marking = (
                "check the 'Other' checkbox on top of the return and write 'Dual Status Return' on the entry line "
                "(Pub 519 (2025) p. 48 — for 2025 the \"Other\" checkbox was added on Forms 1040, 1040-SR and "
                "1040-NR; earlier years: 'Dual-Status Return' across the top)"
                if year >= 2025 else "write 'Dual-Status Return' across the top"
            )
            statement = (
                "check the 'Other' checkbox and write 'Dual Status Stmt' on the entry line (Pub 519 (2025) p. 48; "
                "earlier years: 'Dual-Status Statement' across the top)"
                if year >= 2025 else "marked 'Dual-Status Statement' across the top"
            )
            scope = _dual_status_scope(profile, year, income if income is not None else IncomeSnapshot())
            route = (
                "Form 1040 — the dual-status RETURN if the residency answer settles as dual-status (it is NOT "
                "definitive yet: settle the residency open questions first — calc op dual_status_return refuses an "
                "unsettled answer); then that op prepares it inside its TY2025 wage-only bounds; paper only — "
                "\"Dual-status taxpayers cannot e-file their U.S. income tax return for tax year 2025\" (Pub 519 "
                "(2025) p. 48)."
                if scope.in_scope and not result.definitive else
                "Form 1040 — the dual-status RETURN, prepared by calc op dual_status_return: the recorded facts are "
                "inside its TY2025 wage-only bounds (it refuses anything else); paper only — \"Dual-status taxpayers "
                "cannot e-file their U.S. income tax return for tax year 2025\" (Pub 519 (2025) p. 48)."
                if scope.in_scope else
                "Form 1040 — NOT SUPPORTED by taxfill (a dual-status year outside calc op dual_status_return's TY2025 "
                f"wage-only bounds: {'; '.join(scope.failed)}; no split-year figures, no return or statement "
                "assembled, and no e-file for tax year 2025 — Pub 519 (2025) p. 48; use a paid preparer or follow "
                "Pub 519 ch. 6 by hand)."
            )
            forms = [
                f"{route} The dual-status RETURN for an arrival year (resident on December 31): {marking}; it "
                "reports worldwide income for the resident part of the year (Pub 519 ch. 6).",
                "Form 1040-NR — attached as the dual-status STATEMENT for the nonresident part of the "
                f"year: {statement} (it is not signed separately). "
                "For a DEPARTURE year (nonresident on December 31) the roles reverse: Form 1040-NR is "
                "the return and Form 1040 is the statement (Pub 519 ch. 6).",
                # JR1 review (TR-10a): only when an F/J/M/Q exempt period reaches the year (_form_8843_entry).
                *(["Form 8843 — documents the exempt-individual days of the nonresident part of the year."]
                  if _form_8843_entry(profile, year, result) else []),
                "Residency start date: under the substantial presence test, residency starts on the "
                "FIRST DAY you were present in the US during the year the test is met (days as an "
                "exempt individual do not count; up to 10 days of presence with a closer connection to and a tax "
                "home in a foreign country need not be counted for the start date); under the green-card test, on "
                "the first day you were a lawful permanent resident (Pub 519 ch. 1, 'Residency starting date').",
                "First-Year Choice election (IRC 7701(b)(4); Pub 519 ch. 1) — itself a dual-status year: for "
                "TY2025 calc op first_year_choice works it and NEVER elects (only your decision, elect=true, does), "
                "and calc op dual_status_return prepares the wage-only year it makes; any other year or scope is NOT "
                "SUPPORTED by taxfill. If you arrived too late to meet the SPT, you may CHOOSE residency from the "
                "first day of a qualifying presence period — at least 31 consecutive days present, and present for "
                "at least 75% of the days from that first day through December 31 (up to 5 days of absence count "
                "as presence; exempt-individual days do not count) — but only if you met neither the green card "
                "test nor the substantial presence test for the prior year (and made no choice for it), and only "
                "once the FOLLOWING year's SPT is met (usually: extend with Form 4868, paying the tax figured as if "
                "you were a nonresident alien the entire year, and wait). The choice is "
                "a signed statement attached to the return declaring the facts; once made it may not be revoked "
                "without IRS approval. It is a recorded POSITION — record it with workspace_record_position, citing "
                "Pub 519; the residency tool's first_year_choice says whether these facts allow it.",
                "Dual-status restrictions: NO standard deduction (deductions must be itemized), and "
                "married filers use married-filing-separately (single if unmarried — an inference, ch. 6 "
                "names the column only for a married filer) — no joint return "
                "and no head of household absent a §6013(g)/(h) election to be treated as a full-year "
                "resident (Pub 519 ch. 6, 'Restrictions for Dual-Status Taxpayers'); and NO earned income "
                "credit, education credits (AOTC/LLC) or credit for the elderly or the disabled without that "
                "election (Pub 519 ch. 6, Tax Credits and Payments: \"You cannot claim the education credits, "
                "EIC, or credit for the elderly or the disabled unless you are married and you choose to be "
                "treated as a resident\" for the whole year by filing jointly; IRC 32(c)(1)(D), 25A(g)(7), "
                "22(f)).",
                "Due date: an arrival-year dual-status return (resident at year end) is due April 15; "
                "a departure-year return (nonresident at year end) is due April 15 when you had wages "
                "subject to US withholding, otherwise June 15 — the 15th day of the 6th month "
                "(Pub 519 ch. 7, 'When To File').",
            ]
    else:
        # JR1 review (TR-2): the per-year view — a green card that started after the year is a visa filer's year.
        us_for_year = _us_person_for_year(profile, year)
        if us_for_year is True:
            forms, form_1040 = ["Form 1040"], True
        elif us_for_year is False:
            # JR1 (P-043): a declared non-U.S. person with no residency answer is not routed to Form 1040-NR.
            forms = [_undetermined_return_entry(
                residency_profile.unrecorded(profile.immigration, profile.residency_facts, year)),
                     *_form_8843_entry(profile, year, None)]
    if form_1040 and income is not None:
        forms = [*forms, *_likely_forms(income, year, lines or [], itemizing)]
    if income is not None and (form_1040 or forms[:1] == ["Form 1040-NR"]):
        forms = [*forms, *_forms_of_the_figure(income, year, lines or [], eic_child)]
    forms = [*forms, *_state_return_entries(profile, year, knowledge_dir)]

    # JW2a (P1-07): only 'missing' is a gap — 'not_applicable' records a NO (intake's 1095-A and
    # foreign-account answers), so it is never reported as missing.
    missing = sorted({d.kind for d in profile.income_documents if d.status == "missing"})

    if missing:
        time = "Roughly 1-2 hours once the missing documents are in hand."
    elif profile.income_documents:
        time = "Roughly 30-60 minutes — the income documents are in hand."
    else:
        time = "Hard to estimate until the income documents are inventoried."

    return Roadmap(returns_and_forms=forms, note=_ROADMAP_NOTE, missing_documents=missing, estimated_time=time)


# ---------------------------------------------------------------------------
# Credit helpers (parameters come from the knowledge pack's cited credits block;
# the CTC worksheet arithmetic lives here — deterministic and data-driven; the EITC is the EIC Table,
# calc.eic_table_credit).
# ---------------------------------------------------------------------------


def _dependent_infos(profile: Profile, year: int) -> list[_Dep]:
    """The dependents of the credits. Somebody who is not a U.S. citizen, national or resident is none (IRC 152(b)(3)), and
    who is one only by living in Canada or Mexico brings no credit (Instructions for Schedule 8812). Nobody born after the year
    is one, nor anybody whom another recorded fact rules out (estimate_family)."""
    return [_Dep(year - m.row.dob.year if m.row.dob is not None else None, m.row.has_ssn, child=m.of_credit_age,
                 housemate=is_housemate(m.row) and m.row.lived_all_year is None, credit=not m.row.only_resident_of_canada_or_mexico)
            for m in family(profile, year) if m.dependent]


def _phaseout_reduction(magi: int, threshold: int) -> int:
    """Schedule 8812 phase-out: $50 per $1,000 (or FRACTION — the excess is rounded
    UP to the next $1,000 first) of MAGI above the threshold."""
    excess = max(0, magi - threshold)
    return 50 * -(-excess // 1000)


def _earned_income(person: IncomeSnapshot, half_se: int, exempt_elsewhere: bool = False) -> int:
    """One person's earned income for the EITC, the additional child tax credit and Form 2441: the pay that is in gross
    income, so without its treaty-exempt part (IRC 32(c)(2)(A)(i)), plus the business profit or less the loss (Treas. Reg.
    1.32-2(c)(2)), less the deductible half of the self-employment tax (EIC Worksheet B, line 1d). Below zero when the
    loss is larger: a joint return adds up both spouses first (Worksheet B), Form 2441 looks at each of them. What Form
    1042-S reports is not in the wages; ``exempt_elsewhere``: the same for exempt pay of which nobody said it."""
    on_1042s = person.treaty_exempt_on_1042s
    inside = 0 if on_1042s is None and exempt_elsewhere else person.treaty_exempt_income - (on_1042s or 0)
    return person.wages - min(inside, person.wages) + person.self_employment_net - half_se


def _eitc_amount(cfg: dict, status: str, agi: int, earned: int, n_qc: int) -> int:
    """EITC: the EIC Table's figure (calc.eic_table_credit) when the pack carries its eic_table; otherwise the
    ratio approximation — phase-in at max_credit/earned_income_amount, phase-out (on the GREATER of AGI or earned
    income) at max_credit/(complete-begin)."""
    key = "3+" if n_qc >= 3 else str(n_qc)
    row = cfg["by_qualifying_children"][key]
    if cfg.get("eic_table") is not None and "credit_rate" in row:
        from taxfill_core.calc import eic_table_credit  # noqa: PLC0415

        return eic_table_credit(Decimal(earned), Decimal(agi), row, status == _MFJ, cfg["eic_table"])[0]
    max_credit = Decimal(row["max_credit"])
    credit = min(max_credit, max_credit / Decimal(row["earned_income_amount"]) * earned)
    mfj = status == _MFJ
    begin = Decimal(row["phaseout_begins_mfj" if mfj else "phaseout_begins_other"])
    complete = Decimal(row["phaseout_complete_mfj" if mfj else "phaseout_complete_other"])
    phase_base = max(Decimal(agi), earned)
    if phase_base > begin:
        phaseout_rate = max_credit / (complete - begin)
        credit = min(credit, max_credit - phaseout_rate * (phase_base - begin))
    return irs_round(max(Decimal(0), credit))


def _payroll_tax(people: tuple[IncomeSnapshot, ...]) -> int:
    """The social security and Medicare tax withheld from these people's pay (W-2 boxes 4 and 6, Schedule 8812 line 21)."""
    return irs_round(sum((sum(w.box4 + w.box6 for w in p.w2s) if p.w2s else
                          Decimal(sum(p.ss_withheld_by_employer) + sum(p.medicare_tax_withheld)) for p in people), Decimal(0)))


def _box_missing(person: IncomeSnapshot, box: str, total: str) -> bool:
    """Pay is recorded, and this box of a Form W-2, or the ``total`` that stands for it, was never given."""
    if person.w2s:
        return any(w.box1 and box not in w.model_fields_set for w in person.w2s)
    return person.wages > 0 and total not in person.model_fields_set


def _withholding_missing(person: IncomeSnapshot) -> bool:
    """Pay without box 2 of its Form W-2, and no larger total that tells the tax withheld."""
    return _box_missing(person, "box2", "federal_withholding") and (
        not person.w2s or person.federal_withholding <= _whole(w.box2 for w in person.w2s))


def _payroll_tax_words(person: IncomeSnapshot) -> tuple[str, str]:
    """The social security and Medicare tax taken from this person's pay, with its boxes on Form W-2, and what a claim for all
    of it brings. Two blanks when nothing was taken."""
    ss, medicare = bool(person.ss_withheld_by_employer), bool(person.medicare_tax_withheld)
    if not (ss or medicare):
        return "", ""
    total = f"${_payroll_tax((person,)):,}"
    taken = (f"{total} of Social Security and Medicare tax (W-2 boxes 4 and 6)" if ss and medicare else
             f"{total} of Social Security tax (W-2 box 4)" if ss else f"{total} of Medicare tax (W-2 box 6)")
    more = ("the box-6 Medicare tax" if ss and not medicare and _box_missing(person, "box6", "medicare_tax_withheld") else
            "the box-4 Social Security tax" if medicare and not ss and _box_missing(person, "box4", "ss_withheld_by_employer") else "")
    return taken, (f"AT LEAST the {total} PLUS {more} withheld, which is not recorded: add box 4 + box 6 from each W-2 for the "
                   "actual claim amount." if more else f"the {total}.")


def _after_the_itemized_limit(rule: Any, itemized: int, agi: int, status: str) -> int:
    """The itemized deductions after IRC 68 (from 2026), as the Itemized Deduction Worksheet of Schedule A works it; Schedule A
    (Form 1040-NR) has the same one. Its line 3 also takes the Schedule 1-A and business income deductions off the AGI: at
    these incomes the first are phased out and the second is not taken here."""
    if not isinstance(rule, dict):
        return itemized
    over = max(0, agi - int(rule["bracket_starts_over"][status]))
    return itemized - irs_round(min(itemized, over) * Decimal(str(rule["worksheet_rate"])))


class _GiftRule(NamedTuple):
    """Cash gifts that count without itemizing (IRC 170(p); in 2020 IRC 62(a)(22)): the most on this return, whether they come
    off above the adjusted gross income (only 2020), and whether a nonresident needs the standard deduction for them, which
    the treaty gives a student from India (2020 and 2021: Instructions for Form 1040-NR)."""

    limit: int
    above_agi: bool = False
    with_standard_only: bool = False


def _gift_rule(pack: Any, status: str) -> _GiftRule | None:
    """The year's rule, None in a year without one: a gift then counts on Schedule A only."""
    if pack.charitable_contributions is not None:
        return _GiftRule(pack.charitable_contributions.nonitemizer.cap.for_status(status))
    kept = getattr(pack.tax, "charitable_contributions", None)
    if kept is None:
        return None
    rule = kept["nonitemizer"]
    return _GiftRule(rule["cap"].get(status, rule["cap"]["other"]), rule["adjustment_to_income"], with_standard_only=True)


_GIFT_LINES = (("Form 1040", "f1040.charitable_nonitemizer"), ("Form 1040-NR", "f1040nr.charitable_nonitemizer"))


def _gift_notes(notes: set[str], pack: Any, year: int) -> list[str]:
    """What became of the cash gifts entered for who does not itemize, in a year that has a rule for them."""
    most, joint, separate = (_gift_rule(pack, s).limit for s in ("single", _MFJ, _MFS))
    limits = (f"${most:,}" + (f" (${joint:,} on a joint return)" if joint != most else "")
              + (f" (${separate:,} on a separate return)" if separate != most else ""))
    if pack.charitable_contributions is None:   # 2020 and 2021
        on_1040, on_nr = (f"{form} line {form_line(pack, slot)} ({year})" for form, slot in _GIFT_LINES)
        taken = (f"Your cash gifts to charity are deducted without itemizing, up to {limits}: {{}}. They count only if they went "
                 f"to a public charity, not to a supporting organization or a donor advised fund.")
        from_india = f"{on_nr} is only for a student or business apprentice from India who takes the standard deduction"
        texts = {
            "charitable_nonitemizer": taken.format(on_1040),
            "charitable_without_standard": taken.format(from_india),
            "charitable_not_for_nonresidents":
                f"The cash gifts you entered are not in this estimate: {from_india}. Anybody else counts a gift among the "
                f"itemized deductions of Form 1040-NR.",
            "charitable_itemized_won":
                "The cash gifts entered for who does not itemize are not used, because itemizing is better here. The itemized "
                "deductions you entered have to contain them.",
        }
    else:
        texts = {
            "charitable_without_standard":
                f"Cash gifts are deducted without itemizing on the return of a nonresident or of a split year, up to "
                f"${most:,} (IRC 170(p) and 873(b)(2)). They count only "
                f"if they went to a public charity (IRC 170(b)(1)(A)), not to a supporting organization or a donor advised "
                f"fund. Form 1040-NR for {year} is final and has the line for them. Its instructions are still a draft and "
                f"allow the same.",
            "charitable_nonitemizer":
                f"IRC 170(p) was taken with the standard deduction: charitable_cash_nonitemizer, capped at {limits}, "
                "is taken as your cash gifts to 170(b)(1)(A) organizations — not a "
                "509(a)(3) supporting organization (TEOS SO, SONFI, SOUNK) and not a donor advised fund. calc op "
                "charitable_deduction checks each gift and its substantiation.",
            "charitable_itemized_won":
                "Itemizing won, so charitable_cash_nonitemizer is not used: IRC 170(p) applies only \"if the "
                "individual does not elect to itemize deductions\". Your itemized_deductions figure must already "
                "count only the gifts above 0.5% of AGI (IRC 170(b)(1)(I), 2026 onward).",
        }
    return [text for key, text in texts.items()
            if key in notes and not (key == "charitable_itemized_won" and "charitable_nonitemizer" in notes)]


class _Deduction(NamedTuple):
    amount: int
    label: str
    gifts: int = 0  # the cash gifts that count beside it, for who does not itemize


def _deduction(
    itemized: int, standard: _Deduction, gift: int, *, mode: str | None, given: bool, nonresident: bool, dual_status: bool,
    mfs: bool, treaty_standard: bool, take_standard: bool, gift_with_standard_only: bool,
) -> _Deduction:
    """The deduction of a return: ``standard`` or ``itemized``, by the couple's ``mode`` (_price) or as the larger of the two.
    ``treaty_standard``: an entered amount of the standard deduction is what the treaty with India gives a student;
    ``take_standard``: that student takes it."""
    if nonresident:
        # The Form 1040-NR itemized line (2025 line 12, 2026 12a) is ITEMIZED-ONLY (typically state/local income tax
        # withheld): a nonresident alien cannot take the standard deduction (Pub 519), but for a student from India whose
        # spouse does not itemize. The max(itemized, standard) logic must never run here for anybody else.
        entered = treaty_standard and itemized == standard.amount
        if mode != "itemize" and (take_standard and itemized < standard.amount or entered):
            out = _Deduction(standard.amount, "Less: standard deduction (Form 1040-NR, tax treaty with India, Art. 21(2))")
        elif mode == "standard":
            out = _Deduction(0, "Less: itemized deductions (1040-NR — none claimed, so the spouse's separate return keeps "
                                "the standard deduction: IRC 63(c)(6)(A))")
        else:
            out = _Deduction(0 if entered else itemized,
                             "Less: itemized deductions (1040-NR — nonresidents cannot take the standard deduction)")
    elif dual_status:
        # Pub 519 ch. 6, Restrictions for Dual-Status Taxpayers: "You cannot use the standard
        # deduction allowed on Form 1040 or 1040-SR. However, you can itemize any allowable
        # deductions." The Instructions for Form 1040-NR, Restrictions for Dual-Status Taxpayers:
        # "You can't take the standard deduction even for the part of the year you were a resident
        # alien."
        if mode == "standard":
            out = _Deduction(0, "Less: itemized deductions (dual-status year — none claimed, so the spouse's separate return "
                                "keeps the standard deduction: IRC 63(c)(6)(A))")
        else:
            out = _Deduction(itemized, "Less: itemized deductions (dual-status year — no standard deduction: Pub 519 ch. 6)")
    elif mode == "itemize":
        out = _Deduction(itemized, (
            "Less: itemized deductions (married filing separately — the couple itemizes, so the standard "
            "deduction is zero: IRC 63(c)(6)(A))"
            if mfs else
            "Less: itemized deductions (the better method on the couple's two returns)"))
    # JF9: IRC 170(p) rides with the standard deduction, so the method comparison is itemized vs
    # standard + the capped non-itemizer amount.
    elif mode is None and given and itemized > standard.amount + gift:
        return _Deduction(itemized, "Less: itemized deductions")
    else:
        return standard._replace(gifts=gift)
    # IRC 170(p) asks only that the individual "does not elect to itemize deductions", and IRC 873(b)(2) allows a
    # nonresident "the deduction for charitable contributions and gifts allowed by section 170". The restrictions of a
    # split year do not name it. The same holds for somebody whose spouse itemizes on the other separate return. Beside the
    # standard deduction a student from India may take, it comes on top.
    if treaty_standard and out.amount == standard.amount:
        return out._replace(gifts=gift)
    if gift > out.amount and not (nonresident and gift_with_standard_only):
        return out._replace(amount=0, gifts=gift)
    return out


def _schedule_1a_engaged(income: IncomeSnapshot, seniors: int) -> bool:
    return bool(income.qualified_tips or income.qualified_overtime_premium or income.car_loan_interest or seniors)


def _tips_and_overtime(people: tuple[IncomeSnapshot, ...], status: str, take_out: bool) -> tuple[int, int, set[str]]:
    """The tips and the overtime that count on this return, and what has to be said about them. IRC 224(e), 225(d): no
    deduction without a Social Security number, and "the spouse who received" them is the one who needs it (Instructions for
    Schedule 1-A). ``take_out``: the reading in which the spouse without a number earned what a couple gave as one amount."""
    tips = overtime = 0
    said: set[str] = set()
    for i, person in enumerate(people):
        if not (person.qualified_tips or person.qualified_overtime_premium):
            continue
        ssn = {person.education_ssn_taxpayer}
        if status == _MFJ and len(people) == 1:
            ssn.add(person.education_ssn_spouse)
        if False in ssn:
            said.add(f"tips_overtime_no_ssn_{i}" if ssn == {False} else "tips_overtime_earner")
            if ssn == {False} or take_out:
                continue
        elif None in ssn:
            said.add("tips_overtime_ssn_open")
        tips += person.qualified_tips
        overtime += person.qualified_overtime_premium
    return tips, overtime, said


def _aged(profile: Profile, year: int, income: IncomeSnapshot) -> tuple[bool | str, bool | str]:
    """Whether you and your spouse were 65 or older at the end of ``year``: born before January 2 of year - 64 (Form 1040 line
    12d; IRC 63(f)(1); the pack's senior_deduction.born_before is test-pinned to it), or what the caller said (senior_taxpayer,
    senior_spouse). Where nothing says it, the key of the open fact. A spouse who died in the year counts only if 65 was reached,
    "on the day before the person's 65th birthday": open without the day of death (household.spouse_died_on)."""
    household = profile.household
    spouse = household.spouse if household is not None else None
    died, on = death_year(household), getattr(getattr(household, "spouse_died_on", None), "value", None)

    def aged(person, said: bool | None) -> bool | str:
        dob = getattr(getattr(person, "dob", None), "value", None)
        if dob is None:
            return "age_65" if said is None else said
        if person is spouse and died == year and on is None and date(year - 65, 1, 2) < dob < date(year - 64, 1, 2):
            return "spouse_died"
        dob = counted_birth(dob, on if person is spouse else None, year)
        return dob < date(year - 64, 1, 2)

    return aged(profile.identity, income.senior_taxpayer), aged(
        spouse, income.senior_spouse if income.spouse is None else income.spouse.senior_taxpayer)


def _valid_ssn(tax_id_answer) -> bool | None:
    """A recorded tax ID read as the SSN the credits need (education from 2026, the earned income credit, the child tax
    credit from 2025): True for an SSN, False for an ITIN (it starts with 9) or words such as 'NRA', None when none is
    recorded or the number is masked or cut short (JT1e). Whether an SSN is 'valid for employment' is not on the
    profile — disclosed."""
    tax_id = re.sub(r"[\s-]", "", str(getattr(tax_id_answer, "value", "") or ""))
    if len(tax_id) == 9 and tax_id.startswith("9"):
        return False
    if tax_id.isdigit() and len(tax_id) == 9:
        return True
    return None if not tax_id or re.search(r"[\d*#]", tax_id) else False


def _ssn_missing(income: "IncomeSnapshot", status: str) -> tuple[bool, bool]:
    """(some filer, every filer) of this return is known to have no SSN: a joint return has two filers."""
    people = [income.education_ssn_taxpayer is False]
    if status == _MFJ:
        people.append(income.education_ssn_spouse is False)
    return any(people), all(people)


def _widowed_note(
    profile: Profile, year: int, priced: dict[str, BottomLineResult], *, by_choice: bool, split: bool,
) -> str | None:
    """Which figures of a widowed person hang on the year of the death and on the home of the child, and the fields that settle
    them. ``by_choice``: one of the couple is or may be a nonresident, so the joint return has a note of its own. ``split``: your
    spouse's amounts are entered."""
    household = profile.household
    if household is None or _confirmed_status(profile) is not None or _marital(profile) != "widowed":
        return None
    kept = "you paid more than half the cost of keeping up the home where your dependent child lived all year"
    joint, surviving = (_phrase(priced[s].bottom) if s in priced else None for s in (_MFJ, "qualifying_surviving_spouse"))
    died = death_year(household)
    if died is not None and died > year:   # married at the end of the year (IRC 7703(a)(1))
        return None if joint is None or by_choice else (
            f"Your spouse died in {died}, so you were still married for {year}. A joint return for {year}, with your spouse's income of the "
            f"whole year too, is still possible. {'It' if split else 'On your income alone it'} comes to {joint}. A separate return "
            f"comes to {_phrase(priced[_MFS].bottom)}. Record household.filing_status to settle it.")
    if died == year:   # a married person's year (IRC 6013(a)(2), 7703(a)(1))
        return None if joint is None or by_choice else (
            f"Your spouse died in {year}, so you can still file a joint return for {year} if you did not marry again before the end "
            f"of the year, with your spouse's income up to the death too. {'It' if split else 'On your income alone it'} comes to {joint}. A separate "
            f"return for {year} comes to {_phrase(priced[_MFS].bottom)}. Record household.filing_status to settle it.")
    if joint is not None:
        return (
            f"The year in which your spouse died is not recorded (household.spouse_death_year). Your filing status for {year} "
            f"depends on it. If it was {year}, you can still file a joint return, with your spouse's income up to the death too; "
            f"on your income alone it comes to {joint}."
            + (f" If it was {year - 1} or {year - 2} and {kept}, you are a qualifying surviving spouse: {surviving}."
               if surviving else "")
            + f" {'Both' if surviving else 'That is'} only if you did not marry again. The other figures are for a death in an earlier year.")
    if surviving is not None and spouses_home(profile, year) is None:
        when = "" if died is not None else f"your spouse died in {year - 1} or {year - 2} (household.spouse_death_year), "
        return (f"If {when}{kept} (household.maintained_home_for_dependent_child), and you did not marry again, you are a qualifying "
                f"surviving spouse for {year}: {surviving}.")
    return None


def _can_be_head(profile: Profile, year: int, spouse_nra: bool) -> bool:
    """Whether what is recorded lets a married filer be head of household: with a child at home, and beside a nonresident spouse
    (IRC 2(b)(2)(B)) or living apart (2(c), 7703(b))."""
    household = profile.household
    kept = kept_home(profile, year)
    if kept is False or not _married_for_year(profile, year) or death_year(household) == year:
        return False
    if spouse_nra:
        return bool(kept) or any(can_be_a_child(m.row) and m.row.lived_with_you for m in family(profile, year)) and bool(
            opens_head(profile, year))
    # Not to every couple with a child: only where the profile speaks of living apart or of the home.
    return apart_with_a_child(profile, year) is not False and bool(kept or lived_apart(profile))


def _head_contradicted(profile: Profile, year: int) -> bool:
    """hoh_qualifying_person says yes, and by what is recorded nobody listed opens that status."""
    household = profile.household
    said = getattr(household.hoh_qualifying_person, "value", None) if household is not None else None
    return bool(said) and opens_head(profile, year) is False


def _head_contradicted_note(year: int, status: str, head: BottomLineResult | None) -> str:
    return (
        "CHECK YOUR HOUSEHOLD: you recorded that you kept up a home for a qualifying person (household.hoh_qualifying_person), but "
        "nobody in your list opens head of household by what is recorded about them (household.dependents): a child or a relative "
        "who is your dependent has to live with you for more than half of the year, except your father or mother, and somebody whose "
        f"support you share under Form 2120 does not count (Instructions for Form 1040, Head of household). This is the result of "
        f"{status.replace('_', ' ')}." + (f" With head of household it is {_phrase(head.bottom)}: that is right if the person is not on the list."
                                          if head is not None else ""))


def _status_conflict(profile: Profile, year: int) -> str | None:
    """What is recorded against the confirmed filing status, in words. A person or a fact that is merely not recorded says
    nothing against it."""
    status, household, marital = _confirmed_status(profile), profile.household, _marital(profile)
    if status is None:
        return None
    died, kept, home = death_year(household), kept_home(profile, year), spouses_home(profile, year)
    listed, wed = household.dependents, _married_for_year(profile, year)
    nobody = "nobody in your list of dependents who lived with you (household.dependents) is"
    if status in _MARRIED_STATUSES:
        if marital == "unmarried":
            return "you are recorded as unmarried (household.marital_status)"
        return (f"your spouse died in {died} (household.spouse_death_year)"
                if marital == "widowed" and died is not None and died < year else None)
    if status == "single":
        return None if not wed else (
            "you are recorded as married (household.marital_status)" if marital == "married" else
            f"your spouse died in {died}, and you count as married for {year} (household.spouse_death_year)")
    if status == "head_of_household":
        if kept is False:
            return ("you recorded that you kept up no home for a qualifying person (household.hoh_qualifying_person)"
                    if household.hoh_qualifying_person is not None else
                    "you recorded that you did not pay more than half the cost of your home (household.paid_home_cost)")
        chosen = residency_profile.earlier_choice(profile, year)
        if wed and (chosen or _section_6013_recorded(profile)) and _spouse_nra_direction(profile, year) is not None and (
                apart_with_a_child(profile, year) is not True):
            return ((f"your joint return for {chosen} treated your spouse as a U.S. resident (prior_filings.return_forms), and "
                     "nobody recorded that this choice ended" if chosen else
                     "you recorded the choice to treat your spouse as a U.S. resident (residency_facts.section_6013_election)")
                    + ". While it is in effect, a nonresident spouse does not open that status (IRC 6013(g)(3); Pub. 501: \"You are "
                    "considered married if you choose to treat your spouse as a resident alien\"). Only the last six months of the "
                    "year apart, with your own child at home, open it, and that is not recorded (household.apart_last_six_months). If the choice "
                    "ended, record residency_facts.section_6013_election as false")
        return (f"{nobody} a child or a relative who opens that status"
                + ", as long as it is not recorded whether a parent comes first for your stepchild (who_comes_first)" * bool(
                    estimate_stepparent.open_places(profile, year)) if opens_head(profile, year) is False else None)
    if marital not in (None, "widowed"):
        return f"you are recorded as {marital}, not as widowed (household.marital_status)"
    if died is not None and not _qss_window_open(household, year):
        return (f"your spouse died in {died} (household.spouse_death_year), and the status is for the two years after the year of "
                "the death")
    if home is False:
        if household.maintained_home_for_dependent_child is not None:
            return "you recorded that you kept up no home for a dependent child (household.maintained_home_for_dependent_child)"
        if getattr(household.paid_home_cost, "value", None) is False:
            return "you recorded that you did not pay more than half the cost of your home (household.paid_home_cost)"
    if listed and not any(m.makes_a_surviving_spouse for m in family(profile, year)):
        if any(is_own_child(d) and not is_foster_child(d) and d.lived_with_you is not False for d in listed):
            return (f"{nobody} a child or stepchild who opens this status: one who lived there all year and whom you can claim as a "
                    "dependent, or could if the child had less income or filed no joint return")
        return f"{nobody} your child or stepchild" + (
            ", and a foster child does not open this status" if any(map(is_foster_child, listed)) else "")
    return None


def _conflict_note(status: str, conflict: str, year: int, fitting: dict[str, BottomLineResult]) -> str:
    """The confirmed status does not fit what is recorded: what fits, with the result."""
    names = {s: s.replace("_", " ") for s in (status, *fitting)}
    results = ", or to ".join(f"{_phrase(r.bottom)} as {names[s]}" for s, r in fitting.items())
    return (f"CHECK YOUR FILING STATUS: you confirmed {names[status]} for {year}, but {conflict}. This estimate keeps the status you "
            f"confirmed. If the record is right, the estimate comes to {results}. Correct one of the two.")


def _head_note(year: int, spouse_nra: bool, result: BottomLineResult) -> str:
    """When a married filer can file as head of household, and with what result."""
    child, paid = f"your child lived in your home for more than half of {year}", "you paid more than half of its cost"
    return (
        (f"Your spouse is a nonresident alien, so you can file as head of household if {child} and {paid} (IRC 2(b)(2)(B))."
         if spouse_nra else
         f"You can file as head of household without your spouse if {child}, {paid}, and your spouse did not live there in the "
         "last six months of the year (IRC 2(c) and 7703(b)).")
        + f" The result is then {_phrase(result.bottom)}. Record household.filing_status if that is you.")


def _single_apart_note(year: int, result: BottomLineResult, *, counted: bool) -> str:
    """When a married filer of Form 1040-NR can file as single (Instructions for Form 1040-NR, Filing Status). ``counted``: it
    is the estimate."""
    tests = (f"your child lived in your home for more than half of {year}, you paid more than half of its cost, and your spouse "
             "did not live there in the last six months of the year")
    return (
        f"You are married and still file Form 1040-NR as single here, because {tests} (Instructions for Form 1040-NR, Filing "
        "Status). If one of these is not so, the separate return counts." if counted else
        f"You can file Form 1040-NR as single although you are married, if {tests} (Instructions for Form 1040-NR, Filing "
        f"Status). The result is then {_phrase(result.bottom)}. Record household.filing_status if that is you.")


def _childless_age(cfg: dict, year: int, dobs: tuple[date | None, ...]) -> bool | None:
    """IRC 32(c)(1)(A)(ii)(II): without a qualifying child the filer "(or, if the individual is married, either the
    individual or the individual's spouse) has attained age 25 but not attained age 65 before the close of the taxable
    year". The packs from 2025 on carry the two printed dates. 2021 alone (32(n)): no upper age, 24 for a student and 19
    for anybody else. None when that, or a date of birth that could decide, is not recorded."""
    ages = cfg.get("childless_age") or {}
    after = date.min if year == 2021 else date.fromisoformat(ages.get("born_after", f"{year - 65}-12-31"))
    before = date.fromisoformat(ages.get("born_before", f"{year - (23 if year == 2021 else 24)}-01-02"))
    if any(d is not None and after < d < before for d in dobs):
        return True
    return None if any(d is None or (year == 2021 and d < date(2003, 1, 2)) for d in dobs) else False


def _ssn_oks(snap: "IncomeSnapshot") -> list[bool | None]:
    """aotc_students_ssn_ok padded to one entry per student (JT1e)."""
    n = len(snap.aotc_qualified_expenses)
    return [*snap.aotc_students_ssn_ok, *[None] * n][:n]


def _with_education_ssn(profile: Profile, income: IncomeSnapshot) -> IncomeSnapshot:
    """JT1e: fill each snapshot's education SSN facts from the profile's tax IDs when the caller left them None."""
    def known(flag: bool | None, person) -> bool | None:
        return flag if flag is not None else _valid_ssn(getattr(person, "tax_id", None))

    tp = known(income.education_ssn_taxpayer, profile.identity)
    sp = known(income.education_ssn_spouse, profile.household.spouse if profile.household is not None else None)
    update: dict[str, Any] = {"education_ssn_taxpayer": tp, "education_ssn_spouse": sp}
    if income.spouse is not None and income.spouse.education_ssn_taxpayer is None:   # the joint view reads it from there
        update["spouse"] = income.spouse.model_copy(update={"education_ssn_taxpayer": sp, "education_ssn_spouse": tp})
    return income.model_copy(update=update)


def _bottom_line(income: IncomeSnapshot, status: str, year: int, knowledge_dir, **how) -> BottomLineResult:
    """One return's figure (_price) with its range: _price names the facts that are not recorded and takes one reading of
    each, and here the figure is worked again with the other one. Two facts can move it the other way together than each
    alone (taxed care benefits raise the tax, and the child credit that is refunded), so every reading counts for both ends:
    all combinations of up to four facts; of more, each alone, all, and those that move it the same way."""
    result = _price(income, status, year, knowledge_dir, **how)
    how["notes"] = None

    @cache
    def reread(facts: frozenset[str]) -> BottomLineResult:
        return _price(income, status, year, knowledge_dir, other_way=facts, **how) if facts else result

    moves = {fact: reread(frozenset({fact})).bottom - result.bottom for fact in result.open_facts}
    together = range(len(moves) + 1) if len(moves) < 5 else (0, 1, len(moves))
    readings = [*(reread(frozenset(some)) for n in together for some in combinations(moves, n)),
                *(reread(frozenset(f for f, by in moves.items() if by * sign > 0)) for sign in (-1, 1))]
    return result.model_copy(update={
        "open_facts": {f: by for f, by in moves.items() if by},
        "low": min(r.bottom - r.public_benefit_open for r in readings),
        "high": max(r.bottom + r.public_benefit_possible for r in readings)})


def _price(
    income: IncomeSnapshot,
    status: str,
    year: int,
    knowledge_dir,
    *,
    nonresident: bool = False,
    deps: list[_Dep] | tuple[_Dep, ...] = (),
    people: tuple[IncomeSnapshot, ...] = (),
    notes: set[str] | None = None,
    deduction_mode: str | None = None,
    married_for_eitc: bool = False,
    dual_status: bool = False,
    nonresident_period_deposit: bool = False,
    niit_override: _NiitOverride | None = None,
    married_7703: bool = False,
    married_separate: bool = False,
    spouses_apart_all_year: bool = False,
    benefit_kind: str = "unknown",
    dobs: tuple[date | None, ...] = (None,),
    aged: tuple[bool | str, bool | str] = (False, False),
    other: IncomeSnapshot | None = None,
    other_owes_se_tax: bool = True,
    other_way: frozenset[str] = frozenset(),
    reading: Reading = Reading(),
    facts: FilerFacts = FilerFacts(),
    nra_by_choice: bool = False,
) -> BottomLineResult:
    """Compute the signed bottom line for one filing status. Returns (value, composition, citations).

    Pipeline: income (capital-loss limit, taxable Social Security) -> above-the-line
    adjustments (½ SE tax, student-loan interest) -> deduction -> tax (preferential
    rates when qualified dividends / net capital gain are present) and excess-APTC
    repayment -> nonrefundable credits (education, CTC/ODC) -> other taxes (SE,
    8959, 8960) -> payments and refundable credits (withholding, excess-SS, ACTC,
    EITC, refundable AOTC, net PTC).

    ``nonresident`` skips NIIT (Form 8960 does not apply to nonresident aliens),
    the EITC, and education credits (NRAs are ineligible for both absent a
    residency election); Additional Medicare Tax applies to NRA Medicare wages,
    so it is kept. A nonresident also gets NO standard deduction (Form 1040-NR
    line 12 is itemized-only — the supplied itemized_deductions or $0 is used,
    never max()ed against the standard deduction) and NO preferential-rate
    worksheet: dividends, interest and gains leave the return's income and are
    taxed at the flat rates of Schedule NEC (estimate_nra.flat_rate_part). US
    bank-deposit interest is exempt (IRC 871(i)(2)(A)):
    ``income.bank_deposit_interest`` comes off income BEFORE the total, never on
    a joint return, which a nonresident reaches only through the §6013(g)/(h)
    election that treats both spouses as residents for the whole year (Pub 519
    ch. 1). ``nonresident`` describes THIS snapshot's payee (P-018): the
    spouse's separate MFS return passes the spouse's OWN classification, never
    the taxpayer's, and under the election every snapshot is resident. ``deps``
    is the dependents' (age at year end, has_ssn) list — the profile itself is
    never needed here.

    ``people``: each filer's OWN snapshot when ``income`` is a couple's combined (joint)
    one. Schedule SE (own W-2 wages consume only the own SS wage base), earned income, the
    excess-SS credit (its own 2+-employer gate) and Form 8959's withholding are worked per
    person. Empty: ``income`` is treated as one person's amounts (the single/no-split
    behavior).

    ``notes`` is an optional accumulator of disclosure keys the caller turns
    into assumptions (e.g. the below-100%-FPL PTC eligibility caveat, read off
    the PtcAnnualResult). Pure and deterministic.

    ``deduction_mode`` is the COUPLE's deduction method on a two-return MFS pair
    (IRC 63(c)(6)(A): "a married individual filing a separate return where either
    spouse itemizes deductions" has a standard deduction of zero): 'itemize' — this
    return deducts its own itemized amount (or $0), never the standard deduction;
    'standard' — this return takes the standard deduction, and a nonresident's
    Form 1040-NR claims no itemized deductions so the other spouse keeps theirs;
    None — this return alone (the larger of the two for a resident); 'open' — a separate return whose spouse's
    method nobody recorded.

    ``dual_status`` (JF5b, P-018): THIS return is a dual-status year's (no §6013(g)/(h)
    election) and runs under Pub 519 ch. 6, Restrictions for Dual-Status Taxpayers —
    "You cannot use the standard deduction allowed on Form 1040 or 1040-SR. However, you
    can itemize any allowable deductions." (the deduction is the supplied itemized amount
    or $0, as on the nonresident path, including the 'standard' pair mode), and no EITC
    (IRC 32(c)(1)(D)) and no education credit (IRC 25A(g)(7)); the rates, the preferential
    worksheet and NIIT stay the resident ones (one snapshot for the whole year — the
    caller discloses the approximation). ``nonresident_period_deposit``: the PAYEE's own
    year is dual-status, so only ``income.bank_deposit_interest_nonresident_period`` is
    excluded — Treas. Reg. 1.871-13(a)(1) prices the nonresident part under the nonresident
    rules, where 871(i)(2)(A) applies, and the resident part under the resident rules —
    even when ``nonresident`` prices this return as a full-year nonresident's (the spouse's
    assumed reading, P-018). ``dual_status`` implies it. The excluded amount is also out of
    NIIT's investment income: it is not income at all, and Treas. Reg. 1.1411-2(a)(2)(ii)
    counts only "the income he or she receives during the portion of the year for which he
    or she is treated as a resident of the United States".

    ``niit_override`` (JF5b part 3a, P-018): THIS figure's NIIT is not the one its own
    snapshot gives — under the §6013(g)/(h) election the joint figure's NIIT is the
    Treas. Reg. 1.1411-2(a)(2)(iii)(A)/(iv)(A) default (each spouse's own figures under
    the married-filing-separately rules) unless the second, chapter-2A election is made,
    and a separate return of the spouse who is a nonresident without the election owes
    none under (iii)(A). The caller prices that amount from independent runs; NIIT adds to
    the total tax and nothing after it, so the rest of the return is unchanged.

    ``married_7703`` (JF1b.10, P-018): THIS is a head-of-household return on the
    nonresident-spouse route, and its filer is still MARRIED outside the filing-status
    subsection — IRC 2(b)(2)(B) reads "For purposes of this subsection— ... a taxpayer shall
    be considered as not married at the close of his taxable year if at any time during the
    taxable year his spouse is a nonresident alien". The head-of-household rates and standard
    deduction stay; every provision that asks whether a married individual files a joint or a
    separate return reads this one as filing separately: no education credit (IRC 25A(g)(6)),
    no dependent care credit (21(e)(2)), no student loan interest deduction (221(e)(2)-(3)), no deduction
    for tips, overtime or seniors (224(f), 225(e), 151(d)(5)(C)(v)),
    the $1,500 capital-loss limit (1211(b)(1); Treas. Reg. 1.1211-1(b)(7)(i)), no premium tax
    credit (36B(c)(1)(C)), the married-filing-separately NIIT threshold (Treas. Reg.
    1.1411-2(a)(2)(iii)(A) with (d)(1)(ii)) and Additional Medicare Tax threshold (IRC
    3101(b)(2)(B)), and a zero taxable-Social-Security base amount (IRC 86(c)(1)(C), on the
    married-filing-separately candidate's lived-together assumption). Each gate that changes
    the figure adds an ``m7703_*`` key to ``notes``. The lived-apart route never passes it: IRC
    7703(b) makes that filer unmarried for each provision that refers to section 7703.

    ``married_separate`` (JF2.5): THIS return is a married individual's separate return for IRC
    1211(b)(1) — "$1,500 in the case of a married individual filing a separate return" — which does
    not refer to section 7703, so a head of household through living apart is still married for it
    (Pub 501: "You may be considered unmarried for the purpose of using head of household status but
    not for other purposes"); ``married_7703`` and married filing separately imply it.
    ``spouses_apart_all_year`` (JF2.5): the spouses lived apart at ALL times during the year
    (household.spouses_lived_apart_all_year), so a separate return's taxable-Social-Security base
    amount is the $25,000 of IRC 86(c)(1)(A), not the $0 of 86(c)(1)(C).

    JF3 (pitfall P-019): Form 8959 prices ``income.medicare_pay`` (W-2 box 5; the other boxes stand in when
    it is not given); Schedule SE subtracts each person's ``ss_wages`` (boxes 3 + 7; box 1 when None) from the
    wage base; and boxes 6 and 5 of each person who gave box 6 price the Additional Medicare Tax
    withholding credit (box 6 less 1.45% of box 5, the rate from the pack's employee_social_security
    block).

    ``benefit_kind`` (P-023): Schedule 3-A's answer for THIS return, a ``BenefitStatus.kind``. 'not_listed' and 'doubtful' take
    the refunded part of the credits out of the bottom line, and 'doubtful' reports it as ``public_benefit_possible``,
    which only the high end counts; 'unknown' and 'agency_decides' leave it in and report it as ``public_benefit_open``,
    which the low end leaves out; 'qualified' pays it. The default is the open answer, so a caller that says nothing
    never promises the money.

    ``dobs``: the dates of birth of the filers of THIS return, for the age test of the earned income credit without a
    qualifying child (_childless_age). ``aged``: whether the filer and the spouse count as 65 or older on THIS return, for the
    higher standard deduction and the senior deduction; the key of an open fact where that is not recorded (_aged).

    ``other``: on one of two separate returns, the other spouse's own snapshot (Form 2441 line 19 asks for that spouse's
    earned income). ``other_owes_se_tax`` False: a nonresident, whose profit bears no self-employment tax.

    ``other_way``: the facts, by their key in ``open_facts``, that this run reads the other way. A rule that needs a fact
    nobody recorded puts its key into ``open_facts`` and takes one reading; _bottom_line runs the other one for the range.

    ``reading`` (estimate_nra): how this figure reads the facts of a nonresident's return the profile can leave open.

    ``nra_by_choice``: the spouse counts as a resident only by the section 6013 choice, which does not reach the net investment
    income tax (IRC 6013(g)(1): chapter 1 and chapter 24).

    ``facts`` (filer_facts): what the profile says about the filer of THIS return beyond the income: whether somebody else
    can claim this person, how many children count for the earned income credit, and what a reading of the range assumes.
    """
    if nonresident and not reading.dependents:
        deps = ()
    open_facts: set[str] = set()
    citations: list[Citation] = []
    comp: list[CompositionLine] = []
    if any(_retirement_taxable(item)[1] == "roth_open" for item in income.retirement_distributions):
        open_facts.add("roth_basis")
        if "roth_basis" in other_way:
            income = income.model_copy(update={"retirement_distributions": [
                item.model_copy(update={"taxable_override": 0}) if _retirement_taxable(item)[1] == "roth_open" else item
                for item in income.retirement_distributions]})
    if facts.exempt_pay:
        open_facts.add("treaty_pay")
        if "treaty_pay" in other_way:
            def untaxed(snap: IncomeSnapshot) -> IncomeSnapshot:
                return snap.model_copy(update={"treaty_exempt_income": snap.treaty_exempt_income + facts.exempt_pay,
                                               "treaty_exempt_on_1042s": snap.treaty_exempt_on_1042s or 0})
            income, people = untaxed(income), tuple(untaxed(p) if i == 0 else p for i, p in enumerate(people))
    investment_tax = benefits_tax = 0
    # A nonresident is on a joint return only through the election (below).
    if (nonresident and status != _MFJ) or (dual_status and reading.as_nonresident):
        rest, investment_tax, benefits_tax = flat_rate_part(income, reading)
        if rest != income:
            citations.append(FLAT_TAX_SOURCE)
        income = rest
    if (ordinary := sum(p.dividends for p in people or (income,) if "qualified_dividends" not in p.model_fields_set)) and income.dividends:
        open_facts.add("qualified_dividends")
        if "qualified_dividends" in other_way:
            income = income.model_copy(update={"qualified_dividends": income.qualified_dividends + ordinary})
    pack = load_knowledge("federal", year, base_dir=knowledge_dir)
    pack_tax = pack.tax
    credits_block = pack.credits
    mfs = status == _MFS
    # With a child at home and the spouse living elsewhere the head of household on the nonresident-spouse route is not married
    # under IRC 7703 either (7703(b)). One rule goes by the nonresident spouse and stays (nra_status): the education credits
    # (Treas. Reg. 1.25A-1(h)). On the net investment income tax see below.
    nra_spouse, nra_status = married_7703, _MFS if married_7703 else status
    if nra_spouse and facts.apart is None:
        open_facts.add("apart_7703")
    if nra_spouse and (facts.apart or "apart_7703" in other_way):
        married_7703 = False
        # IRC 32(d)(2) goes by 7703(a) since 2021, and its own rule for a separated spouse wants a qualifying child.
        married_for_eitc = married_for_eitc and year >= 2021 and not facts.has_child(year)
    # JF1b.10: a married individual's SEPARATE return — married filing separately, or a
    # head of household still married under IRC 7703 (the nonresident-spouse route).
    separate = mfs or married_7703
    sep_status = _MFS if married_7703 else status  # the status each married-separately rule keys on
    open_facts.update(a for a in aged if isinstance(a, str))
    is_65 = [a in other_way if isinstance(a, str) else a for a in aged]
    dobs = tuple(date(year - 65, 1, 1) if dob is None and old else dob for dob, old in zip(dobs, is_65))
    if isinstance(facts.spouse_blind, str):
        open_facts.add(facts.spouse_blind)
    is_blind = facts.spouse_blind in other_way if isinstance(facts.spouse_blind, str) else facts.spouse_blind
    if deduction_mode == "open" and not separate:   # not married under section 7703: no spouse's choice reaches this return
        deduction_mode = None
    elif deduction_mode == "open":
        open_facts.add("spouse_itemizes")
        deduction_mode = "itemize" if "spouse_itemizes" in other_way else None

    # ── Income ──────────────────────────────────────────────────────────────
    base = income.total_income()

    # The §871(i)(2)(A) bank-deposit-interest exclusion (N-8, P-013). Statute read
    # on uscode.house.gov: 871(i)(1) "No tax shall be imposed under paragraph (1)(A)
    # or (1)(C) of subsection (a) on any amount described in paragraph (2)";
    # 871(i)(2)(A) "Interest on deposits, if such interest is not effectively
    # connected with the conduct of a trade or business within the United States";
    # 871(i)(3) defines "deposits" (banking business / savings institutions /
    # insurance-company amounts held under an agreement to pay interest). Pub 519
    # ch. 3 (Exclusions From Gross Income — Interest Income) excludes it from income,
    # and the Instructions for Form 1040-NR (line 2b, Exception 3) keep it off line
    # 2b — so it comes off BEFORE "Total income", which then matches the return.
    # Only the CHARACTERIZED subset is excluded: the 871(i)(2)(A) condition is about
    # character, so the rest of `interest` is taxed at a flat rate (flat_rate_part).
    # The exclusion is OFF under the §6013(g)/(h) election: "you
    # and your spouse are treated for income tax purposes as residents for your
    # entire tax year" (Pub 519 ch. 1, Nonresident Spouse Treated as a Resident) —
    # the election, not the marriage, ends it (the N-14 trap). estimate_refund
    # applies the election as RESIDENCY (P-018), so an elected snapshot arrives with
    # nonresident=False on MFJ and MFS alike; the MFJ gate below stays as the last
    # line of defense, because a nonresident is on a joint return ONLY through it.
    # JF5b: a dual-status payee's year splits (Treas. Reg. 1.871-13(a)(1)), so only the
    # deposit interest received in the nonresident part is excluded — never the whole.
    deposit_excluded = 0
    period_only = dual_status or nonresident_period_deposit
    if status != _MFJ and (period_only or nonresident):
        deposit_excluded = (
            income.bank_deposit_interest_nonresident_period if period_only else income.bank_deposit_interest
        )
    if deposit_excluded > 0:
        base -= deposit_excluded
        comp.append(
            _line(
                "deposit_interest_exclusion",
                label=_DUAL_DEPOSIT_EXCLUSION_LABEL if period_only else _DEPOSIT_EXCLUSION_LABEL,
                amount=-deposit_excluded,
            )
        )

    half_se = 0
    se_amount = 0
    # Schedule SE is PER PERSON: one spouse's W-2 wages never absorb the other spouse's
    # SE wage base; without a split the snapshot is one person's amounts.
    se_citation = None
    people = people or (income,)
    given = people
    ess = pack_tax.employee_social_security
    as_box3 = tuple(_with_box5_as_box3(person, ess.ss_wage_base if ess is not None else None) for person in people)
    if any(filled is not person for filled, person in zip(as_box3, people)):
        open_facts.add("w2_box3")
        if "w2_box3" in other_way:
            people = as_box3
    usual = tuple(_with_usual_withholding(person, pack_tax, len(deps)) for person in people)
    if any(filled is not person for filled, person in zip(usual, people)):
        open_facts.add("w2_taxes")
        if "w2_taxes" in other_way:
            people = usual
    if pack_tax.additional_medicare_tax is not None:
        told = tuple(_with_box5_from_box6(person, pack_tax.additional_medicare_tax) for person in people)
        if any(filled is not person for filled, person in zip(told, people)):
            open_facts.add("w2_box5")
            if "w2_box5" in other_way:
                people = told
    if people is not given:
        income = income.model_copy(update={"medicare_wages": sum(p.medicare_pay for p in people)})
    se_profit = 0  # Form 8959, the line for self-employment income: only the profits that owe the tax, no loss
    own_earned: list[int] = []  # each person's earned income, a loss included
    for i, person in enumerate(people):
        own_half = 0
        if person.self_employment_net >= 400 and i not in reading.no_se_tax:
            # Schedule SE: the W-2 social security wages (boxes 3 + 7) consume the wage base first;
            # box 1 stands in only when the box is not given — disclosed (JF3, P-019).
            if notes is not None and _box1_stands_in(person, "ss_wages", "box3", "box7"):
                counted = any(w.not_in_box1 and not w.model_fields_set & {"box3", "box7"} for w in person.w2s)
                notes.add("se_deferrals_standin" if counted else "se_box1_standin")
            se = se_tax(person.self_employment_net, year, knowledge_dir,
                        w2_ss_wages=person.ss_pay)
            own_half = se.deduction_half
            if se.se_tax:
                se_profit += person.self_employment_net
            se_amount += se.se_tax
            half_se += own_half
            se_citation = se.citation
        own_earned.append(_earned_income(person, own_half, bool(reading.exempt_elsewhere)))
    if se_citation is not None:
        citations.append(se_citation)

    # Dependent care benefits (W-2 box 10), Form 2441 Part III: what may not stay out of income goes on Form 1040 line 1e.
    # A pack without the year's limit leaves them all out, and the caller names it.
    care_apart = facts.care_alone is True   # Form 2441 as an unmarried person's, though on a separate return
    if mfs and facts.care_alone is None and (income.dependent_care_expenses > 0 or income.dependent_care_benefits > 0):
        open_facts.add("care_apart")
        care_apart = "care_apart" in other_way
    care_separate = separate and not care_apart
    care = _Care()
    in_care: list[int] = []  # each person's benefits
    if pack_tax.dependent_care is not None:
        rule = pack_tax.dependent_care.dependent_care_benefits
        in_care = [_care_received(person, rule.exclusion_max) for person in people]
    if received := sum(in_care):
        costs = income.dependent_care_expenses
        earners = list(own_earned)
        if care_separate and other is not None:
            costs += other.dependent_care_expenses
            other_se = other.self_employment_net
            earners.append(_earned_income(other, 0 if other_se < 400 or not other_owes_se_tax else se_tax(
                other_se, year, knowledge_dir, w2_ss_wages=other.ss_pay).deduction_half))
        elif care_separate or status == _MFJ and len(people) == 1:  # nobody recorded what the spouse earned
            open_facts.add("care_earners")
            if "care_earners" in other_way:
                earners.append(0)
        if facts.care_persons == 0:
            costs = 0
        elif not costs:
            open_facts.add("care_costs")
            costs = 0 if "care_costs" in other_way else received
        elif costs < received:
            open_facts.add("care_unused")
            if "care_unused" in other_way:
                received = costs
        care = _care_exclusion(received, rule.exclusion_max_mfs if care_separate else rule.exclusion_max, costs, earners)
        citations.append(pack_tax.dependent_care.citation)
    if care.taxed:
        base += care.taxed
        comp.append(_line("taxed_care_benefits", label="Taxable dependent care benefits (Form 2441 line 26)", amount=care.taxed))

    # Capital gains/losses: short + long combined; a net LOSS is deductible only up
    # to $3,000 per year ($1,500 MFS) — the disallowed remainder carries forward.
    # This snapshot has no year-to-year state, so it clamps and DISCLOSES rather than
    # carrying: calc.capital_loss_limitation owns the IRC 1212(b) carryover chain, with
    # the short/long character preserved. Keep the two in step if either changes.
    st, lt = income.capital_gain_short, income.capital_gain_long
    combined_gain = st + lt
    capital = combined_gain
    if combined_gain > 0:
        comp.append(_line("capital_gain", label="Capital gain (net short-term + long-term)", amount=capital))
    elif combined_gain < 0:
        loss_cap = 1500 if (separate or married_separate) else 3000
        if loss_cap == 1500 and not mfs and combined_gain < -loss_cap:   # a married head of household: form and law differ
            open_facts.add("loss_1211")
            if "loss_1211" in other_way:
                loss_cap = 3000
        capital = max(combined_gain, -loss_cap)
        if married_7703 and combined_gain < -loss_cap and notes is not None:
            notes.add("m7703_capital_loss")
        elif married_separate and not separate and combined_gain < -loss_cap and notes is not None:
            notes.add("hoh_capital_loss_1211")  # the lived-apart head of household (JF2.5)
        if capital != combined_gain:
            comp.append(
                _line("capital_loss", 
                    label=f"Capital loss (limited to ${loss_cap:,} — the annual capital-loss cap)",
                    amount=capital,
                )
            )
        else:
            comp.append(_line("capital_loss", label="Capital loss (net short-term + long-term)", amount=capital))

    earned = max(0, sum(own_earned) + care.taxed)

    # The standard deduction, and the cash gifts beside it. 2020 took them off above AGI (Form 1040 line 10b), and both the
    # worksheet for social security benefits (line 6) and the one for student loan interest (line 3) subtract that line.
    resident = not (nonresident or dual_status)   # for the others it is what the treaty gives a student from India
    head = status == "head_of_household"
    std = standard_deduction(status, year, age_65_plus=sum(is_65[:1] if head else is_65) * resident,
                             blind=(facts.blind + is_blind * (not head)) * resident, knowledge_dir=knowledge_dir)
    whole = std.amount
    if head and married_7703 and resident and (any(is_65) or facts.blind or is_blind):
        # Married under section 7703 (IRC 63(g)): the amount of married people for age and blindness (63(f)(3)), and the spouse's
        # own, once "an additional exemption is allowable to the taxpayer for such spouse" (63(f)(1)(B) and (2)(B)). The caller
        # passes only a spouse without income whom nobody can claim. The chart and p. 33 of the instructions say otherwise.
        extra = pack_tax.standard_deduction.additional_aged_or_blind
        by_law = whole - (is_65[0] + facts.blind) * (extra.unmarried - extra.married) + (sum(is_65[1:]) + is_blind) * extra.married
        if by_law != whole:
            open_facts.add("age_head")
            whole = whole if "age_head" in other_way else by_law
    standard, std_citations = _Deduction(whole, "Less: standard deduction"), [std.citation]
    if facts.claim and resident:
        rule = credits_block.dependent_standard_deduction
        standard = _Deduction(dependent_deduction(
            whole, status, year, rule=rule, knowledge_dir=knowledge_dir,
            earned=earned + (income.other_income if facts.scholarship else 0)),
            standard.label + " (limited: somebody can claim you as a dependent)")
        std_citations.append(Citation(**rule["citation"]))
    gift_rule = _gift_rule(pack, status) if income.charitable_cash_nonitemizer else None
    gift = min(income.charitable_cash_nonitemizer, gift_rule.limit) if gift_rule is not None else 0

    def deducted(itemized: int) -> _Deduction:
        return _deduction(itemized, standard, gift, mode=deduction_mode, given=income.itemized_deductions is not None,
                          nonresident=nonresident, dual_status=dual_status, mfs=mfs,
                          treaty_standard=reading.standard_by_treaty, take_standard=reading.standard_taken,
                          gift_with_standard_only=gift_rule is not None and gift_rule.with_standard_only)

    gift_above_agi = deducted(income.itemized_deductions or 0).gifts if gift and gift_rule.above_agi else 0
    adjustments = income.pre_agi_adjustments + gift_above_agi

    # Taxable Social Security (worksheet). The worksheet's 'other income' input is
    # approximated as every other AGI item net of the above-the-line adjustments
    # EXCLUDING the student-loan-interest deduction (IRC 86(b)(2) figures modified
    # AGI without section 221); tax-exempt interest is not tracked (assumed $0).
    taxable_ss = 0
    if income.social_security_benefits > 0 and notes is not None:
        notes.add("ss_worksheet" if pack_tax.taxable_social_security is not None else "ss_worksheet_absent")
    if (income.social_security_benefits > 0 and pack_tax.taxable_social_security is not None
            and facts.past != past_years.BENEFITS):
        ss_other_income = base + capital - half_se - adjustments
        ss_res = taxable_social_security(
            income.social_security_benefits,
            ss_other_income,
            0,  # tax-exempt interest not tracked — disclosed as an assumption
            filing_status=sep_status,
            year=year,
            # A separate return assumes the spouses did not live apart all year unless recorded (JF2.5).
            mfs_lived_with_spouse=separate and not spouses_apart_all_year,
            knowledge_dir=knowledge_dir,
        )
        if married_7703 and not spouses_apart_all_year and notes is not None:
            notes.add("m7703_social_security")
        taxable_ss = ss_res.taxable_benefits
        citations.append(ss_res.citation)
        if taxable_ss:
            comp.append(
                _line("taxable_social_security", label="Taxable Social Security benefits (worksheet)", amount=taxable_ss)
            )

    total_income = base + capital + taxable_ss
    comp.append(_line("total_income", label="Total income", amount=total_income))

    # Treaty-exempt income that is inside the income entered comes off BEFORE tax. The part on Form 1042-S is in no
    # income field, so it is not subtracted. The exclusion is clamped so income can never go negative overall: it takes
    # total income to a floor of 0, and a clamp is disclosed upstream (a treaty amount
    # larger than the income entered is an input problem, never a negative income).
    exempt = income.treaty_exempt_income - (income.treaty_exempt_on_1042s or 0) - reading.exempt_elsewhere
    if exempt > 0:
        treaty_excluded = min(exempt, max(0, total_income))
        if treaty_excluded < exempt and notes is not None:
            notes.add("treaty_exclusion_clamped")
        if treaty_excluded:
            comp.append(
                _line("treaty_exempt_exclusion", 
                    label="Less: treaty-exempt income (tax treaty — confirm the article and your state's conformity)",
                    amount=-treaty_excluded,
                )
            )
            total_income -= treaty_excluded

    # ── Above-the-line adjustments ──────────────────────────────────────────
    if half_se:
        comp.append(_line("half_se_adjustment", label="Less: ½ self-employment tax (adjustment)", amount=-half_se))

    sli = 0
    if income.student_loan_interest_paid > 0 and facts.claim < CLAIMED and pack_tax.student_loan_interest is not None:
        # Section 221 MAGI = AGI computed WITHOUT the SLI deduction itself.
        magi_for_sli = total_income - half_se - adjustments
        sli_res = student_loan_interest_deduction(
            income.student_loan_interest_paid, magi_for_sli, sep_status, year, knowledge_dir
        )
        if married_7703:   # a married head of household: the law asks for a joint return, the instructions do not
            open_facts.add("loan_221")
            if "loan_221" in other_way:
                sli_res = student_loan_interest_deduction(
                    income.student_loan_interest_paid, magi_for_sli, status, year, knowledge_dir)
        sli = sli_res.deduction  # MFS gets $0 by rule inside the op
        if sli:
            citations.append(sli_res.citation)
            comp.append(_line("student_loan_interest_deduction", label="Less: student loan interest deduction", amount=-sli))
        elif notes is not None:
            # A supplied 1098-E must never vanish silently: the deduction computed
            # to $0 (MFS by rule, or MAGI at/above the phase-out ceiling) — cite the
            # op's own work and surface the why upstream.
            citations.append(sli_res.citation)
            notes.add("m7703_sli" if married_7703 else "sli_zero_mfs" if mfs else "sli_zero_phaseout")

    if income.pre_agi_adjustments > 0:
        comp.append(
            _line("other_adjustments", 
                label="Less: other above-the-line adjustments (confirmed)",
                amount=-income.pre_agi_adjustments,
            )
        )

    def gift_line(amount: int) -> CompositionLine:
        where = [f"{form} line {form_line(year, slot, base_dir=knowledge_dir)}" for (form, slot), here in zip(
            _GIFT_LINES, (not nonresident, nonresident or dual_status)) if here]
        return _line(
            "nonitemizer_charitable_deduction", amount=-amount,
            label=f"Less: charitable contribution deduction for non-itemizers ({' or '.join(where)}"
                  f"{'' if gift_rule.above_agi else '; IRC 170(p)'})")

    if gift_above_agi:
        comp.append(gift_line(gift_above_agi))
    agi = total_income - half_se - sli - adjustments
    if facts.past == past_years.UNEMPLOYMENT:
        agi -= past_years.untaxed_unemployment(agi, [p.other_income for p in people], status == _MFJ and len(people) == 1)
    comp.append(_line("agi", label="Adjusted gross income (AGI)", amount=agi))

    # ── Deduction and taxable income ────────────────────────────────────────
    limit_rule = getattr(pack_tax, "itemized_limitation", None)
    itemized = _after_the_itemized_limit(limit_rule, income.itemized_deductions or 0, agi, status)
    deduction, label, nonitemizer = deducted(itemized)
    if resident:
        citations.extend(std_citations)
        if notes is not None:
            notes.update(key for key, on in (("age_65_counted", any(is_65)), ("blind_counted", facts.blind + is_blind)) if on)
    if notes is not None and gift:
        notes.add("charitable_without_standard" if nonitemizer and not resident else
                  "charitable_nonitemizer" if nonitemizer else
                  "charitable_not_for_nonresidents" if nonresident and gift_rule.with_standard_only else
                  "charitable_itemized_won")
    comp.append(_line("deduction", label=label, amount=-deduction))
    itemized_cut = 0
    if label.startswith("Less: itemized deductions") and deduction == itemized:
        itemized_cut = (income.itemized_deductions or 0) - itemized
    if itemized_cut:
        citations.append(Citation(**limit_rule["worksheet_citation"]))
    if gift_above_agi:
        nonitemizer = 0   # it is in the AGI already
    elif nonitemizer:
        comp.append(gift_line(nonitemizer))

    # JF7: the Schedule 1-A deductions, below AGI and after the deduction (P.L. 119-21). MAGI is AGI: the
    # estimator models none of Schedule 1-A Part I's add-backs (Puerto Rico, Form 2555, Form 4563).
    sched1a_total = seniors_left = 0
    # Part V, for each filer of the return: 65 or older, and no recorded tax ID that is no Social Security number (IRC
    # 151(d)(5)(C)(ii) and (iv)). A number that is not recorded is assumed, and said.
    numbers = (income.education_ssn_taxpayer, income.education_ssn_spouse)
    senior = [old and ssn is not False if said is None else said
              for old, ssn, said in zip(is_65, numbers, (income.senior_taxpayer, income.senior_spouse))]
    seniors = sum(senior if status == _MFJ else senior[:1])
    car_loan = income.car_loan_interest
    if nonresident and car_loan and pack_tax.obbba_schedule_1a is not None:
        if year == 2025:   # "Generally, nonresident aliens are not eligible" (Instructions for Form 1040-NR (2025), p. 34)
            car_loan = 0
            if notes is not None:
                notes.add("car_loan_1040nr")
        else:   # the draft for 2026 sends nonresidents to the rules for everybody
            open_facts.add("car_loan_1040nr")
            car_loan = 0 if "car_loan_1040nr" in other_way else car_loan
    # A Form 1040-NR with nothing connected with a U.S. business has no income these deductions could lower.
    if (_schedule_1a_engaged(income, seniors) or facts.tips) and pack_tax.obbba_schedule_1a is not None and not (
            nonresident and agi <= 0):
        tips, overtime, said = income.qualified_tips, income.qualified_overtime_premium, set()
        if not separate:  # a married person's separate return forfeits them, with a number or without
            tips, overtime, said = _tips_and_overtime(people, status, "tips_overtime_earner" in other_way)
        open_facts.update(said & _OPEN_FACTS.keys())
        s1a = schedule_1a_deductions(
            magi=agi, filing_status=sep_status, year=year, qualified_tips=tips + facts.tips, qualified_overtime=overtime,
            car_loan_interest=car_loan, seniors_qualifying=seniors, knowledge_dir=knowledge_dir,
        )
        sched1a_total = s1a.total_deduction
        seniors_left = sum(p.deduction for p in s1a.parts if p.part == "V")
        citations.append(s1a.citation)
        if notes is not None:
            notes.update(said)
            if s1a.parts:
                notes.add("schedule_1a")
            notes.update(f"schedule_1a_{p.part}" for p in s1a.parts if p.deduction)
            if any(p.forfeited_reason for p in s1a.parts):
                notes.add("m7703_schedule_1a" if married_7703 else "schedule_1a_forfeit")
            if (agi > deduction + nonitemizer and None in numbers[:2 if status == _MFJ else 1]
                    and any(p.part == "V" and p.deduction for p in s1a.parts)):
                notes.add("senior_ssn_open")
        if sched1a_total:
            where = (f"Form 1040-NR line {form_line(year, 'f1040nr.sched_1a', base_dir=knowledge_dir)}" if nonresident
                     else f"Form 1040 line {form_line(year, 'f1040.sched_1a', base_dir=knowledge_dir)}")
            comp.append(_line("schedule_1a_deductions", label=f"Less: Schedule 1-A deductions ({where})",
                              amount=-sched1a_total))

    taxable, qbi = max(0, agi - deduction - sched1a_total - nonitemizer), 0
    net_gain_preferential = max(0, lt + min(st, 0))  # Schedule D 'smaller of 15/16, floor 0'
    # IRC 199A as Form 8995 works it: 20% of the business profit less half the self-employment tax, within 20% of the
    # taxable income over the net capital gain. Above the year's threshold, or in a year whose pack carries no block, it
    # is named and not taken.
    qbi_profit = income.self_employment_net - half_se
    if qbi_profit > 0 and taxable:
        qbi_rule = pack_tax.qbi_deduction
        if qbi_rule is not None and taxable <= qbi_rule.thresholds[status]:
            gain = income.qualified_dividends + net_gain_preferential
            qbi = min(irs_round(qbi_rule.rate * qbi_profit), irs_round(qbi_rule.rate * max(0, taxable - gain)))
            taxable -= qbi
            citations.append(qbi_rule.citation)
            qbi_form = "f1040nr" if nonresident else "f1040"
            comp.append(_line(
                "qbi_deduction", amount=-qbi,
                label=f"Less: qualified business income deduction (Form {'1040-NR' if nonresident else '1040'} line "
                      f"{form_line(year, f'{qbi_form}.qbi_deduction', base_dir=knowledge_dir)}; IRC 199A)"))
        if notes is not None:
            notes.add("qbi_absent" if qbi_rule is None else
                      "qbi_taken" if comp[-1].slot == "qbi_deduction" else "qbi_above_threshold")
    comp.append(_line("taxable_income", label="Taxable income", amount=taxable))

    # ── Income tax (preferential rates when QD / net capital gain present) ──
    # Residents only: a nonresident's investments are not in this income (flat_rate_part).
    if (
        (income.qualified_dividends + net_gain_preferential) > 0
        and not nonresident
        and pack_tax.capital_gains_brackets is not None
    ):
        pref = tax_with_preferential_rates(
            taxable, income.qualified_dividends, lt, st, status, year, knowledge_dir
        )
        income_tax = pref.tax
        citations.append(pref.citation)
        comp.append(
            _line("income_tax", 
                label="Income tax (qualified dividends / net capital gain at preferential rates)",
                amount=income_tax,
            )
        )
    else:
        tax_res = tax_from_taxable_income(taxable, status, year, knowledge_dir)
        income_tax = tax_res.tax
        citations.append(tax_res.citation)
        comp.append(_line("income_tax", label="Income tax", amount=income_tax))
    if facts.parents_rate and not nonresident:   # a reading of the range, never the point: the ledger holds the point's
        unearned = base + capital + taxable_ss - care.taxed - income.wages - income.self_employment_net
        preferential, over = income.qualified_dividends + net_gain_preferential, credits_block.child_unearned_income["over"]
        income_tax = past_years.tax_at_the_trust_rates(
            income_tax, taxable, net_unearned(taxable, unearned, over), preferential, status, knowledge_dir,
        ) if year == 2019 else tax_at_the_parents_rate(
            income_tax, taxable, unearned, preferential, over, status, year, knowledge_dir)
        comp[-1] = _line("income_tax", label=f"{comp[-1].label} (Form 8615)", amount=income_tax)

    deps = [d._replace(ssn=True if d.ssn is None and facts.child_ssns else d.ssn, child=d.child and i not in facts.no_child)
            for i, d in enumerate(deps) if i not in facts.left_out]
    if any(d.housemate for d in deps):
        open_facts.add("household_member")
        if "household_member" in other_way:
            deps = [d for d in deps if not d.housemate]

    # Premium tax credit reconciliation (Form 8962, annual method). Household income
    # is approximated as AGI + the NONTAXABLE part of Social Security (the 8962 MAGI
    # add-back); household size counts the filer, the spouse on a joint return, and
    # every dependent. An excess advance payment is part of
    # the tax that the credits below pay: Schedule 2 Part I -> Form 1040 line 18 "Add lines 16 and 17" (2019: line 12b).
    net_ptc = 0
    ptc_repayment = 0
    # A filer somebody can claim gets no credit (IRC 36B(c)(1)(D)); on the return of one who is claimed there is no Form 8962.
    premiums, slcsp = (0, 0) if facts.claim else (income.aca_premiums, income.aca_slcsp)
    if (premiums > 0 or slcsp > 0 or income.aca_aptc > 0) and facts.claim < CLAIMED and pack_tax.ptc is not None:
        household_income = max(0, agi + (income.social_security_benefits - taxable_ss))
        if not (premiums and slcsp or facts.claim):   # no credit without both, and the other way the most that it can be
            open_facts.add("ptc_gap")
            if "ptc_gap" in other_way:
                premiums = premiums or slcsp or income.aca_aptc
                slcsp = slcsp or premiums + household_income
        household_size = 1 + (1 if status == _MFJ else 0) + (len(deps) if facts.claim < CLAIMABLE else 0)
        if facts.home is None:
            open_facts.add("home")
        form_8962 = partial(
            ptc_annual, household_income, household_size, annual_aptc=income.aca_aptc, filing_status=sep_status, year=year,
            state=facts.home or ("alaska" if "home" in other_way else "other"), knowledge_dir=knowledge_dir)
        ptc_res = form_8962(annual_premiums=premiums, annual_slcsp=slcsp)
        # Below 100% of the poverty line there is a credit only by an exception (Instructions for Form 8962, line 5): advance
        # payments made on an expected income of at least 100%, or, until 2025, an immigrant's want of Medicaid.
        below_line = ptc_res.fpl_pct < 100
        if below_line and ptc_res.ptc:
            open_facts.add("ptc_expected")
            if "ptc_expected" in other_way:
                ptc_res = form_8962(annual_premiums=0, annual_slcsp=0)
        if married_7703 and notes is not None:
            notes.add("m7703_ptc")
        citations.append(ptc_res.citation)
        net_ptc, ptc_repayment = ptc_res.net_ptc, ptc_res.repayment
        if below_line and not income.aca_aptc and sep_status != _MFS:
            if facts.immigrant and year < 2026:
                open_facts.add("ptc_immigrant")
                if "ptc_immigrant" in other_way:
                    net_ptc = max(0, min(irs_round(premiums), irs_round(slcsp) - ptc_res.contribution))
            elif notes is not None:
                notes.add("ptc_below_100_fpl_no_aptc")
        if notes is not None and ptc_repayment and not pack_tax.ptc.repayment_limitation:
            notes.add("aptc_repaid_in_full" if ptc_res.contribution is not None else "ptc_above_400_fpl")
        if ptc_repayment:
            comp.append(
                _line("aptc_repayment", 
                    label="Plus: excess advance premium tax credit repayment (Form 8962)",
                    amount=ptc_repayment,
                )
            )

    # Form 6251: the exemption in place of the standard deduction, or of the state and local tax on Schedule A, and of the
    # deduction for seniors (lines 1a and 2a). What else can change the income there (line 2b on) is in no field here. It is a
    # part of the tax that the credits pay (Schedule 2, line 2, and Form 1040, line 18).
    amt = 0
    amt_rule = getattr(credits_block, "alternative_minimum_tax", None)
    if amt_rule and resident and taxable:
        itemizes, back = label.startswith("Less: itemized deductions"), deduction
        amt_status = _MFS if married_7703 else status
        if itemizes:
            known, block = _state_local_tax_paid(income), getattr(pack_tax, "salt_cap", None)
            limit = _salt_limit(block, agi, _MFS if married_separate or married_7703 else status)[0] if isinstance(block, dict) else known
            back = deduction if deduction <= known else min(known, limit)
            if income.other_state_local_taxes is None and back < min(deduction, limit):   # the total can hold more, up to the limit
                open_facts.add("amt_state_tax")
                back = min(deduction, limit) if "amt_state_tax" in other_way else back
        if married_7703:   # a married head of household: Form 6251 has the exemption of an unmarried one
            open_facts.add("amt_55")
            amt_status = status if "amt_55" in other_way else _MFS
        preferential = income.qualified_dividends + net_gain_preferential
        amt = max(0, tentative_minimum_tax(
            amt_rule, pack_tax.capital_gains_brackets, amt_status, agi - (deduction + sched1a_total + nonitemizer + qbi) + seniors_left + back,
            preferential, max(0, taxable - preferential), brackets=status) - income_tax - ptc_repayment)
        if amt:
            citations.append(Citation(**amt_rule["citation"]))
            comp.append(_line("alternative_minimum_tax", label="Plus: alternative minimum tax (Form 6251)", amount=amt))
            if notes is not None:
                notes.add("amt")

    # ── Nonrefundable credits (limited by the income tax and the repayment, floor 0) ──
    remaining_tax = income_tax + ptc_repayment + amt

    # Foreign tax credit, before the others (Schedule 3 line 1): a small amount on interest and dividends needs no Form 1116
    # (IRC 904(j)). Nothing on the profile tells whether the conditions are met: not at the point, and in the high end.
    ftc_cfg = getattr(credits_block, "foreign_tax_credit", None) if credits_block is not None else None
    if income.foreign_tax_paid and ftc_cfg and not nonresident and not dual_status:
        small = ftc_cfg["de_minimis_election"]["creditable_foreign_taxes_limit"]["joint_return" if status == _MFJ else "other"]
        if notes is not None:
            notes.add("foreign_tax_small" if income.foreign_tax_paid <= small else "foreign_tax_over")
        if income.foreign_tax_paid <= small:
            open_facts.add("foreign_tax")
            if "foreign_tax" in other_way:
                used_ftc = min(irs_round(income.foreign_tax_paid), remaining_tax)
                remaining_tax -= used_ftc
                comp.append(_line("foreign_tax_credit", label="Less: foreign tax credit (without Form 1116)", amount=-used_ftc))

    # Education credits first — the Schedule 8812 credit-limit worksheet subtracts
    # Schedule 3 credits before the CTC gets what is left. A nonresident alien
    # cannot claim them (Form 8863 bars NRAs absent a residency election).
    # A dual-status year without the election is barred too — IRC 25A(g)(7): "If the taxpayer is a
    # nonresident alien individual for any portion of the taxable year, this section shall apply only
    # if such individual is treated as a resident alien ... by reason of an election under subsection
    # (g) or (h) of section 6013."
    aotc_refundable = 0
    edu_expenses = list(income.aotc_qualified_expenses) if facts.claim < CLAIMED else []
    edu_rule = pack_tax.education_credits.ssn_requirement if pack_tax.education_credits is not None else None
    if edu_expenses and edu_rule is not None and not nonresident and not dual_status and status != _MFS:
        # JT1e (P-024): IRC 25A(g)(1) as amended — the filer's valid SSN (one spouse's on a joint return, the Form
        # 8863 instructions) and, for a dependent student, the student's. A student not known to meet it is left
        # out and NOT ESTIMATED; one known not to is left out.
        filer = income.education_ssn_taxpayer
        if status == _MFJ and edu_rule.one_spouse_suffices_on_joint_return:
            pair = (income.education_ssn_taxpayer, income.education_ssn_spouse)
            filer = True if True in pair else (None if None in pair else False)
        oks = _ssn_oks(income)
        if notes is not None:
            if filer is False:
                notes.add("edu_ssn_filer_missing")
            elif filer is None:
                notes.add("edu_ssn_filer_unknown")
            else:
                if False in oks:
                    notes.add("edu_ssn_student_missing")
                if None in oks:
                    notes.add("edu_ssn_student_unknown")
        edu_expenses = [e for e, ok in zip(edu_expenses, oks) if filer is True and ok is True]
    if (
        edu_expenses and not nonresident and not dual_status
        and pack_tax.education_credits is not None
    ):
        edu = education_credits(
            edu_expenses, 0, magi=agi, filing_status=nra_status, year=year,
            knowledge_dir=knowledge_dir,
        )
        if nra_spouse and notes is not None:
            notes.add("m7703_education")
        if edu.total_credit:
            citations.append(edu.citation)
        aotc_refundable = edu.aotc_refundable
        # Form 8863 line 7 (IRC 25A(i)): some filers under 24 get no refunded part. Born on January 1 counts as a year older
        # (Instructions for Form 8615).
        if aotc_refundable and status != _MFJ and (dobs[0] is None or dobs[0] > date(year - 23, 1, 1)):
            open_facts.add("aotc_refundable")
            if "aotc_refundable" in other_way:
                aotc_refundable = 0
        used_edu = min(edu.total_credit - aotc_refundable, remaining_tax)
        if used_edu:
            remaining_tax -= used_edu
            comp.append(_line("education_credits_nonrefundable", label="Less: education credits (nonrefundable part)", amount=-used_edu))

    # Child and dependent care credit (Form 2441 -> Schedule 3 line 2), when the
    # expenses and qualifying-person count are supplied. Per-spouse earned income
    # comes from the spouse split (people) when available; a combined MFJ
    # snapshot assumes both spouses earn at least the allowed expenses — an open
    # fact. MFS gets $0 by rule inside the op (also disclosed). 2021 (ARPA):
    # refundable per the pack flag — it joins the payments, not this bucket.
    dc_refundable = 0
    care_persons = income.dependent_care_persons if facts.care_persons is None else min(
        income.dependent_care_persons, facts.care_persons)
    if (
        income.dependent_care_expenses > 0
        and care_persons > 0
        and facts.claim < CLAIMABLE
        and pack_tax.dependent_care is not None
    ):
        if care_separate:
            if notes is not None and "care_apart" not in open_facts:
                notes.add("m7703_dependent_care" if married_7703 else "dependent_care_mfs")
        else:
            if status == _MFJ:
                if len(own_earned) > 1:
                    # Line 1z, which lines 4 and 5 start from, holds the taxed benefits: each spouse's share by box 10.
                    dc_earned, dc_spouse_earned = (
                        max(0, e + (care.taxed * b // sum(in_care) if care.taxed else 0)) for e, b in zip(own_earned, in_care))
                else:
                    # Combined amounts cannot split earned income per spouse: assume
                    # both spouses clear the limitation.
                    open_facts.add("care_earners")
                    dc_earned = earned
                    dc_spouse_earned = 0 if "care_earners" in other_way else earned
            else:
                dc_earned, dc_spouse_earned = earned, None
            dc = dependent_care_credit(
                income.dependent_care_expenses,
                care_persons,
                dc_earned,
                spouse_earned_income=dc_spouse_earned,
                agi=max(0, agi),
                filing_status="single" if care_apart else status,
                year=year,
                employer_benefits=care.untaxed,   # W-2 box 10: line 28 takes lines 24 and 25
                knowledge_dir=knowledge_dir,
            )
            if dc.credit:
                citations.append(dc.citation)
                if dc.refundable:
                    dc_refundable = dc.credit
                else:
                    used_dc = min(dc.credit, remaining_tax)
                    if used_dc:
                        remaining_tax -= used_dc
                        comp.append(
                            _line("dependent_care_credit_nonrefundable", 
                                label="Less: child and dependent care credit (Form 2441, nonrefundable)",
                                amount=-used_dc,
                            )
                        )
                    elif notes is not None:
                        # The credit computed but earlier credits consumed all the income
                        # tax — supplied inputs must never vanish silently.
                        notes.add("dependent_care_squeezed")
            elif notes is not None:
                # Credit computed to $0 — disclose WHY instead of dropping the inputs.
                if dc_spouse_earned is not None and min(dc_earned, dc_spouse_earned) <= 0:
                    notes.add("dependent_care_spouse_no_earned")
                elif care.untaxed and care.untaxed >= min(income.dependent_care_expenses, _care_cap(pack_tax, care_persons)):
                    notes.add("dependent_care_covered")
                else:
                    notes.add("dependent_care_zero")

    # Child tax credit / credit for other dependents. Qualifying child = a relationship
    # that allows it, DOB known, age at year end under the year's limit (17; 18 in 2021),
    # and a work-eligible SSN; every other dependent gets the $500 ODC. Somebody who may be
    # a child but has no DOB is excluded entirely (surfaced as an assumption upstream).
    known_deps = [d for d in deps if d.credit and (0 <= d.age if d.age is not None else not d.child)]
    children = [d for d in known_deps if d.child]
    ctc_cfg = getattr(credits_block, "child_tax_credit", None) if credits_block is not None else None
    actc = actc_room = 0
    qc_ages: list[int] = []
    rctc = 0
    if ctc_cfg and known_deps and facts.claim < CLAIMABLE:
        child_age_limit = int(ctc_cfg.get("child_under_age", 17))
        qc_ages = [d.age for d in children if d.age < child_age_limit and d.ssn is True]
        # IRC 24(h)(7)(A)(i), from tax year 2025: the filer's SSN, on a joint return one spouse's. Without it a qualifying
        # child counts as any other dependent ((h)(4)(C)).
        if qc_ages and ctc_cfg.get("taxpayer_ssn_requirement") and _ssn_missing(income, status)[1]:
            qc_ages = []
            if notes is not None:
                notes.add("ctc_no_ssn")
        n_odc = len(known_deps) - len(qc_ages)
        odc_total = int(ctc_cfg["credit_for_other_dependents"]) * n_odc
        if qc_ages or n_odc:
            citations.append(Citation(**ctc_cfg["citation"]))
        if ctc_cfg.get("arpa_expanded"):
            # 2021 (ARPA): $3,600 under age 6 / $3,000 otherwise; a two-tier phase-out
            # (tier 1 trims only the increase over the $2,000 base, capped per status;
            # tier 2 trims the remainder at the regular thresholds); FULLY refundable
            # (no 15%-of-earned-income ACTC computation). ODC stays nonrefundable.
            under6 = int(ctc_cfg["per_qualifying_child_under_6"])
            per_child = int(ctc_cfg["per_qualifying_child"])
            expanded = sum(under6 if a < 6 else per_child for a in qc_ages)
            base_credit = int(ctc_cfg["pre_arpa_base_per_child"]) * len(qc_ages)
            increase = expanded - base_credit
            tier1_reduction = min(
                _phaseout_reduction(agi, int(ctc_cfg["increased_amount_phaseout_threshold"][status])),
                int(ctc_cfg["increased_amount_phaseout_cap"][status]),
                increase,
            )
            combined = base_credit + increase - tier1_reduction + odc_total
            after_phaseout = max(
                0, combined - _phaseout_reduction(agi, int(ctc_cfg["base_credit_phaseout_threshold"][status]))
            )
            # The 2021 Schedule 8812 preserves the ODC part first (line 14a); the CTC
            # remainder is the fully refundable RCTC.
            odc_part = min(odc_total, after_phaseout)
            rctc = after_phaseout - odc_part
            used_odc = min(odc_part, remaining_tax)
            if used_odc:
                remaining_tax -= used_odc
                comp.append(
                    _line("odc_nonrefundable", label="Less: credit for other dependents (nonrefundable)", amount=-used_odc)
                )
        elif qc_ages or n_odc:
            per_child = int(ctc_cfg["per_qualifying_child"])
            combined = per_child * len(qc_ages) + odc_total
            after_phaseout = max(
                0, combined - _phaseout_reduction(agi, int(ctc_cfg["magi_phaseout_threshold"][status]))
            )
            used_ctc = min(after_phaseout, remaining_tax)
            if used_ctc:
                remaining_tax -= used_ctc
                comp.append(
                    _line("ctc_odc_nonrefundable", 
                        label="Less: child tax credit / credit for other dependents (nonrefundable)",
                        amount=-used_ctc,
                    )
                )
            if qc_ages:
                # Additional CTC (refundable): min(leftover credit, per-child cap,
                # 15% of earned income over $2,500). ODC never refunds, but the
                # per-child cap bounds any leftover the way Schedule 8812 does.
                actc_cap = int(ctc_cfg["additional_ctc_refundable_cap_per_child"]) * len(qc_ages)
                ei_limit = irs_round(max(Decimal(0), Decimal("0.15") * (max(earned, facts.earned_2019) - 2500)))
                actc_room = max(0, min(after_phaseout - used_ctc, actc_cap))
                actc = min(actc_room, ei_limit)   # three or more children: also Part II-B, once the EITC is known

    income_tax_after_credits = remaining_tax

    # ── Other taxes (Schedule 2) ────────────────────────────────────────────
    if se_amount:
        comp.append(_line("se_tax", label="Plus: self-employment tax", amount=se_amount))

    addmed_amount = 0
    addmed_wage = 0   # JT1c: the wage part, Schedule 2 Section B (outside subtitle A) from 2026
    # JF3 (P-019): Form 8959 prices W-2 box 5, never box 1 when box 5 is known — an exempt F/J
    # student's box 5 is $0, and a 401(k) deferrer's box 5 is above box 1. Without it, what the other boxes show.
    medicare_wages = income.medicare_pay
    needs_8959 = False
    if (medicare_wages or se_profit) and pack_tax.additional_medicare_tax is not None:
        if married_7703:   # a married head of household: Form 8959 has the threshold of an unmarried one
            open_facts.add("addmed_3101")
        addmed = additional_medicare_tax(
            medicare_wages, status if "addmed_3101" in other_way else sep_status, year, se_net_profit=se_profit,
            knowledge_dir=knowledge_dir)
        needs_8959 = bool(addmed.additional_medicare_tax) or medicare_wages > addmed.threshold
        if addmed.additional_medicare_tax:
            if married_7703 and notes is not None:
                notes.add("m7703_addmed")
            addmed_amount = addmed.additional_medicare_tax
            addmed_wage = irs_round(addmed.wage_portion)
            citations.append(addmed.citation)
            comp.append(
                _line("additional_medicare_tax", 
                    label="Plus: Additional Medicare Tax (Form 8959, 0.9% over threshold)",
                    amount=addmed_amount,
                )
            )

    niit_amount = 0
    # The excluded deposit interest is not income, so it is not investment income either
    # (it is nonzero here only on a dual-status payee's return: a nonresident has no NIIT).
    investment_income = income.interest - deposit_excluded + income.dividends + capital
    # NRAs are generally not subject to NIIT (Form 8960 instructions).
    if niit_override is not None:
        niit_amount = niit_override.amount
        if niit_amount:
            citations.extend(niit_override.citations)
            comp.append(_line("niit", label=niit_override.label, amount=niit_amount))
    elif investment_income > 0 and not nonresident and pack_tax.niit is not None:
        # The regulation and the instructions treat a couple with a nonresident "as married filing separately". After six months
        # apart with a child at home the filer is no "married taxpayer (as defined in section 7703)", IRC 1411(b)(2), and neither
        # text speaks of that.
        niit_status = sep_status
        if nra_spouse and not married_7703 or nra_by_choice and head:
            open_facts.add("niit_apart")
            niit_status = _MFS if "niit_apart" in other_way else status
        niit_res = niit(investment_income, agi, niit_status, year, knowledge_dir=knowledge_dir)
        if niit_res.niit:
            if married_7703 and notes is not None:
                notes.add("m7703_niit")
            niit_amount = niit_res.niit
            citations.append(niit_res.citation)
            comp.append(
                _line("niit", 
                    label="Plus: Net investment income tax (Form 8960, 3.8% over MAGI threshold)",
                    amount=niit_amount,
                )
            )

    # JR3c: Form 5329 -> Schedule 2 — the 72(t) additional tax and the 4973 excise.
    early_tax, early_keys = _early_distribution_tax(income.retirement_distributions)
    if notes is not None:
        notes.update(early_keys)
    if early_tax:
        comp.append(_line(
            "early_distribution_additional_tax", amount=early_tax,
            label=f"Plus: additional tax on early distributions (Form 5329 line "
                  f"{form_line(year, 'f5329.early_distribution_tax', base_dir=knowledge_dir)} -> Schedule 2 line "
                  f"{form_line(year, 'sched2.retirement_additional_tax', base_dir=knowledge_dir)})"))
    excise = (irs_round(_EXCESS_EXCISE_RATE * _capped_excess(income, "traditional"))
              + irs_round(_EXCESS_EXCISE_RATE * _capped_excess(income, "roth")))
    if excise:
        comp.append(_line(
            "ira_excess_contribution_excise", amount=excise,
            label=f"Plus: 6% excise on excess IRA contributions (Form 5329 lines "
                  f"{form_line(year, 'f5329.traditional_excess_tax', base_dir=knowledge_dir)}/"
                  f"{form_line(year, 'f5329.roth_excess_tax', base_dir=knowledge_dir)} -> Schedule 2 line "
                  f"{form_line(year, 'sched2.ira_excess_excise', base_dir=knowledge_dir)})"))
        if notes is not None and (
                (income.traditional_ira_excess and income.traditional_ira_dec31_value is None)
                or (income.roth_ira_excess and income.roth_ira_dec31_value is None)):
            notes.add("excise_uncapped")
    for slot, amount, on in (("nonresident_investment_tax", investment_tax, "investment income"),
                             ("nonresident_social_security_tax", benefits_tax, "social security benefits")):
        if amount:
            comp.append(_line(slot, amount=amount, label=f"Plus: flat tax on {on} (Form 1040-NR, Schedule NEC)"))
    total_tax = (income_tax_after_credits + se_amount + addmed_amount + niit_amount + early_tax + excise
                 + investment_tax + benefits_tax)
    comp.append(_line("total_tax", label="Total tax", amount=total_tax))

    # ── Payments and refundable credits ─────────────────────────────────────
    # Negative, like every other "Less:" composition line (they reduce what you owe).
    comp.append(_line("withholding", label="Less: federal income tax withheld", amount=-income.federal_withholding))
    payments = income.federal_withholding
    # F2: Form 1040 line 26 (1040-ES payments, a prior-year overpayment applied) and a Form 4868 payment
    # (Schedule 3) — payments, never IRC 31 withholding, so they get their own row (not deemed paid ratably).
    if income.estimated_payments:
        comp.append(_line(
            "estimated_payments",
            label="Less: estimated tax payments, prior-year overpayment applied, extension payment",
            amount=-income.estimated_payments,
        ))
        payments += income.estimated_payments

    # JF3: Additional Medicare Tax withholding — box 6 less "your regular Medicare tax withholding on
    # Medicare wages" (1.45% of box 5); "If zero or less, enter -0-" (Form 8959, 2025). It goes with
    # federal income tax withholding on the 1040. Only the people who gave box 6 are in it, and of their forms only those with
    # box 5: box 1 leaves out deferrals that bear Medicare tax, so it cannot show that anything was withheld in excess.
    addmed_withheld = 0
    gave_box6 = [p for p in people if p.medicare_tax_withheld and p.medicare_wages is not None]
    if gave_box6:
        ess = pack_tax.employee_social_security
        rate = ess.medicare_rate if ess is not None else None
        if rate is None and pack_tax.additional_medicare_tax is not None:
            # P1-09 review: 2023 and 2024 carry no employee_social_security.medicare_rate (adding one would arm the
            # employee_fica guard), but every year from 2019 on carries Form 8959 line 21's own rate.
            rate = pack_tax.additional_medicare_tax.regular_medicare_withholding_rate
        if rate is None:
            if notes is not None:
                notes.add("addmed_withholding_not_priced")
        else:
            # "include cents when adding the amounts and round off only the total" (Instructions for Form 1040)
            forms = [w for p in gave_box6 for w in p.w2s if "box5" in w.model_fields_set]
            box6 = sum(w.box6 for w in forms) + sum(sum(p.medicare_tax_withheld) for p in gave_box6 if not p.w2s)
            box5 = sum(w.box5 for w in forms) + sum(p.medicare_wages for p in gave_box6 if not p.w2s)
            # Form 8959 Part V line by line, as calc op form_8959 fills it: line 19 (box 6) and line 20 (box 5) are
            # whole dollars, line 21 is the rate times line 20 rounded, line 22 the difference, never below zero.
            regular = irs_round(Decimal(irs_round(Decimal(box5))) * rate)
            addmed_withheld = max(0, irs_round(Decimal(box6)) - regular)
            # Who need not file the form (its instructions, Who Must File: one box 5 over the trigger, or the total over the
            # threshold) claims only what an employer withheld on top. The rounding of lines 19 and 21 alone is no such tax.
            rule = pack_tax.additional_medicare_tax
            trigger = rule.single_w2_filing_trigger if rule is not None else None
            needs_8959 = needs_8959 or trigger is not None and any(w.box5 > trigger for w in forms)
            if not needs_8959 and Decimal(box6) - Decimal(box5) * rate <= 1:
                addmed_withheld = 0
            if addmed_withheld:
                payments += addmed_withheld
                comp.append(_line(
                    "additional_medicare_withholding",
                    label=(
                        f"Less: Additional Medicare Tax withheld (Form 8959 Part "
                        f"{form_line(pack, 'f8959.withholding_part')}, with Form 1040 line "
                        f"{form_line(pack, 'f1040.additional_medicare_withholding')})"
                    ),
                    amount=-addmed_withheld,
                ))

    # The excess-SS cap is PER PERSON (Schedule 3 / Topic 608): on a spouse-split
    # joint return each spouse's box-4 list is computed independently — each with
    # its own 2+-employer gate — and the credits are summed. Two or more employers
    # can over-withhold Social Security; a single employer's over-withholding is
    # an employer error, never a return credit.
    xss_credit = 0
    if pack_tax.employee_social_security is not None:
        xss_citation = None
        for person in people:
            employers = _employers(person, nameless_as_one="employer_names" in other_way)
            xss = excess_ss([e.withheld for e in employers], year, knowledge_dir)
            if not xss.credit:
                continue
            if person.w2s and not all(e.name for e in employers):
                open_facts.add("employer_names")
            if status == _MFJ and len(people) == 1:  # a couple's amounts in one: some of the forms may be the spouse's
                open_facts.add("whose_forms")
                if "whose_forms" in other_way:
                    continue
            xss_credit += xss.credit
            xss_citation = xss.citation
        if xss_credit:
            payments += xss_credit
            citations.append(xss_citation)
            comp.append(
                _line("excess_ss_credit", 
                    label="Less: excess Social Security withholding credit (Schedule 3)",
                    amount=-xss_credit,
                )
            )

    actc_at = len(comp)   # its line stands here, its amount waits for the EITC
    if rctc:
        payments += rctc
        comp.append(_line("ctc_refundable_2021", label="Less: child tax credit (2021 — fully refundable)", amount=-rctc))
    if dc_refundable:
        payments += dc_refundable
        comp.append(
            _line("dependent_care_credit_refundable_2021", 
                label="Less: child and dependent care credit (2021 — refundable, Form 2441)",
                amount=-dc_refundable,
            )
        )

    # EITC: never for a nonresident alien; for a married filer only on a joint return, but for a
    # separated spouse with a child at home (IRC 32(d)(2)(B), ``facts.separated``) — so neither on a
    # separate return nor for a head of household who "may still be considered married for purposes of
    # the earned income credit (EIC)" (``married_for_eitc``, Pub 519 ch. 5: the nonresident-spouse
    # route to head of household, or a lived-apart one with no qualifying child); gated by
    # the investment-income limit; needs positive earned income.
    # A dual-status year without the election: IRC 32(c)(1)(D) — the eligible individual "shall
    # not include any individual who is a nonresident alien individual for any portion of the
    # taxable year" absent the §6013(g)/(h) election.
    eitc_cfg = getattr(credits_block, "earned_income_tax_credit", None) if credits_block is not None else None
    eitc = 0
    n_qc_eitc = facts.eic_children
    # Somebody who can be claimed has no credit without a child (IRC 32(c)(1)(A)(ii)(III)). With one only that counts whether
    # they are somebody else's qualifying child (32(c)(1)(B); Instructions for Form 1040 (2025), p. 41, Step 3, question 6).
    own_child = facts.has_child(year)
    barred = facts.eic_none or facts.claim >= CLAIMABLE and not own_child
    married_here = (mfs or married_for_eitc) and not (facts.separated and own_child)
    # What the credit goes by: the year's earned income, or that of 2019 where past_years asks what the choice can bring.
    pay = {earned, max(earned, facts.earned_2019)} - {0}
    if eitc_cfg and not nonresident and not dual_status and not married_here and not barred and pay:
        # Pub 596 Worksheet 1: investment income uses the NET capital gain (Form 1040
        # line 7, floored at 0) — the loss-limited `capital` figure — never the gross
        # positive short/long legs summed separately.
        rich = income.interest + income.dividends + max(0, capital) > int(eitc_cfg["investment_income_limit"])
        eitc = max(_eitc_amount(eitc_cfg, status, agi, amount, n_qc_eitc) for amount in pay)
        # IRC 32(c)(1)(E) and 32(m): the filer's SSN and, on a joint return, the spouse's too.
        no_ssn = _ssn_missing(income, status)[0]
        of_age = own_child or _childless_age(eitc_cfg, year, dobs)
        if notes is not None and eitc and (rich or no_ssn or not of_age):
            notes.add("eitc_investments" if rich else "eitc_no_ssn" if no_ssn else "eitc_age_open" if of_age is None else "eitc_age")
        if rich or no_ssn or of_age is False or (of_age is None and facts.wrong_age):
            eitc = 0
        if eitc and facts.unnumbered_child and not own_child:   # 2019 and 2020: IRC 32(c)(1)(F) and the instructions differ
            open_facts.add("eic_child_ssn")
            eitc *= "eic_child_ssn" not in other_way
        if eitc:
            payments += eitc
            citations.append(Citation(**eitc_cfg["citation"]))
            comp.append(
                _line("eitc",
                    label=("Less: earned income tax credit (refundable, EIC Table)" if eitc_cfg.get("eic_table")
                           else "Less: earned income tax credit (refundable, formula approximation)"),
                    amount=-eitc,
                )
            )

    # Schedule 8812 Part II-B (2019 and 2020: Part II), IRC 24(d)(1)(B)(ii): with three or more children the refundable part
    # may rest on the payroll tax and half of the self-employment tax, less the EITC and the excess credit, if that is more.
    # Additional Medicare Tax as the instructions' worksheet for line 21 takes it. Tier 1 railroad tax is not modeled.
    if len(qc_ages) >= 3 and actc < actc_room and pack_tax.employee_social_security is not None:
        addmed_part = addmed_wage - addmed_withheld + irs_round(Decimal(addmed_amount - addmed_wage) / 2)
        actc = min(actc_room, max(actc, _payroll_tax(people) + addmed_part + half_se - eitc - xss_credit))
    if actc:
        payments += actc
        comp.insert(actc_at, _line(
            "actc_refundable", label="Less: additional child tax credit (refundable)", amount=-actc))

    if aotc_refundable:
        payments += aotc_refundable
        comp.append(
            _line("aotc_refundable", label="Less: American opportunity credit (refundable 40%)", amount=-aotc_refundable)
        )
    if net_ptc:
        payments += net_ptc
        comp.append(_line("net_ptc", label="Less: net premium tax credit (Form 8962)", amount=-net_ptc))
    if facts.past == past_years.REBATE and resident and (facts.claim == NOBODY or status == _MFJ):
        persons = [d for d in deps if d.ssn is not False and (year == 2021 or d.child and d.age is not None and 0 <= d.age < 17)]
        rebate = past_years.recovery_rebate(
            year, status, agi, sum(n is not False for n in numbers[:2 if status == _MFJ else 1]), len(persons))
        payments += rebate
        comp.append(_line("recovery_rebate", label="Less: recovery rebate credit", amount=-rebate))

    # P-023: Schedule 3-A. Two taxes in the total are outside subtitle A, and Schedule 2 (2026) puts both in Section B,
    # which Schedule 3-A leaves out: the wage part of the Additional Medicare Tax (subtitle C) and the excise on excess
    # IRA contributions (subtitle D). The credits keep their full lines, as on the form; what is not paid is a line of
    # its own.
    fpb = held = 0
    outside_tax = addmed_wage + excise
    fpb_cfg = pack.federal_public_benefit
    if fpb_cfg is not None:
        affected = -sum(ln.amount for ln in comp if ln.slot in fpb_cfg.affected_credits)
        fpb = refunded_part(affected, total_tax, outside_tax)
    if fpb:
        citations.append(fpb_cfg.citation)
        if benefit_kind in ("not_listed", "doubtful"):
            held = fpb
            payments -= held
            comp.append(_line("public_benefit_held_back", amount=held,
                              label="Plus: refunded part of the credits, held back (Schedule 3-A)"))

    bottom = payments - total_tax
    comp.append(_line("bottom_line", label=_BOTTOM_LINE_LABEL, amount=bottom))
    _reconcile(bottom, comp)
    return BottomLineResult(
        bottom=bottom, lines=comp, citations=citations, federal_public_benefit=fpb, public_benefit_held=held,
        public_benefit_possible=held if benefit_kind == "doubtful" else 0,
        public_benefit_open=fpb if benefit_kind in ("unknown", "agency_decides") else 0, outside_tax=outside_tax,
        open_facts=dict.fromkeys(sorted(open_facts), 0), care=(care,), itemized_cut=(itemized_cut,),
    )


# How the Schedule 3-A rows start (compare_scenarios finds them by it).
BENEFIT_HELD, BENEFIT_OPEN = "Schedule 3-A lowers this estimate by $", "Schedule 3-A may hold back $"
BENEFIT_RULE = "The rule behind Schedule 3-A"


def _benefit_notes(
    status: str, headline: BottomLineResult, figures: list[BottomLineResult], tp: BenefitStatus, sp: BenefitStatus, rule,
) -> list[str]:
    """What Schedule 3-A does to this estimate, then its rule, in words (P-023). Empty when the headline has no refunded
    part of the credits and no other figure in the range loses one. The sentences name no low end: compare_scenarios
    prints them beside a figure without a range."""
    people = benefit_people(status, tp, sp)
    why = "; ".join([p.why for p in people if p.kind == "qualified"] or [p.why for p in people])
    refunded, elsewhere = headline.federal_public_benefit, max(r.public_benefit_held + r.public_benefit_open for r in figures)
    other = (
        f" On another filing status or reading in this range up to ${elsewhere:,} of the refundable credits is left out "
        f"or still open, because nobody on that return is recorded as a U.S. citizen, a U.S. national or a qualified "
        f"alien." if elsewhere else "")
    may = f"{BENEFIT_OPEN}{refunded:,} of the refundable credits: {why}."
    # Two separate returns can do better with the other deduction method once the money is gone.
    other_method = " and with the other deduction method, then the better one for your two separate returns,"
    if headline.public_benefit_possible:
        finding = (
            f"{may} This estimate leaves that money out. With it"
            f"{other_method if headline.public_benefit_possible != refunded else ''} the result is "
            f"{_phrase(headline.bottom + headline.public_benefit_possible)}: count on that only once your status is settled.")
    elif headline.public_benefit_held:
        finding = (
            f"{BENEFIT_HELD}{headline.public_benefit_held:,}: the refunded part of the credits is not paid, because {why}."
            + (" Without that money your two separate returns do better with the other deduction method, which is used here."
               if headline.public_benefit_held != refunded else ""))
    elif headline.public_benefit_open:
        settled = "the IRS has decided" if benefit_answer(status, tp, sp) == "agency_decides" else "your status is recorded"
        finding = (
            f"{may} This estimate counts that money. Without it"
            f"{other_method if headline.public_benefit_open != refunded else ''} the result is "
            f"{_phrase(headline.bottom - headline.public_benefit_open)}: count on that figure until {settled}.")
    elif refunded:
        finding = (
            f"Schedule 3-A holds nothing back: {why}. The refunded part of the credits, ${refunded:,}, is paid.{other}")
    elif elsewhere:
        finding = f"Schedule 3-A does not touch the headline figure.{other}"
    else:
        return []
    if headline.public_benefit_held or headline.public_benefit_open:
        credits_ = -sum(ln.amount for ln in headline.lines if ln.slot in rule.affected_credits)
        if credits_ > refunded:
            finding += " The part of the credits that pays your own tax stays."
        if headline.outside_tax:
            finding += (
                " These credits cannot pay the Additional Medicare Tax on wages or the 6% tax on excess IRA "
                "contributions, so that part comes out of your withholding or is owed.")
    return [finding, (
        f"{BENEFIT_RULE} is final (T.D. 10064, Treas. Reg. 1.32-4): the part of the earned income credit, the additional "
        f"child tax credit and the refundable American opportunity credit that is more than your tax is paid only to a "
        f"U.S. citizen, a U.S. national or a qualified alien. The list of 8 U.S.C. 1641 has green-card holders, people "
        f"granted asylum, refugees, people paroled into the U.S. for at least one year, people whose removal is withheld, "
        f"conditional entrants, Cuban and Haitian entrants, citizens of Micronesia, the Marshall Islands and Palau living "
        f"here under the Compact, people with T status and some battered family members. An application for asylum or for a "
        f"green card is not enough. {rule.applicability} Your status on the day you file the return that first claims the "
        f"credit counts, so a green card that comes before that day brings the money back. After it, an amended return "
        f"does not, except for a credit that return claims for the first time. On a joint return one spouse is enough. Tax "
        f"residency is not the test: on an H-1B or F-1 visa you can be a resident for tax and still not qualify. You "
        f"declare your status on Schedule 3-A, which is still a draft. The refundable adoption credit falls under the "
        f"rule too, but is not modeled."
    )]


def _ruled_out(profile: Profile, form: str) -> bool:
    """JW2a: a document that the profile records only as not_applicable (no Marketplace coverage, say) is not missing."""
    return {d.status for d in profile.income_documents
            if form in re.sub(r"[^0-9A-Z]", "", d.kind.upper())} == {"not_applicable"}


def _benefit_changes(
    status: str, headline: BottomLineResult, figures: list[BottomLineResult], tp: BenefitStatus, sp: BenefitStatus,
    *, joint: bool, spouse_claims: bool = False,
) -> list[str]:
    """What would move the Schedule 3-A money (P-023). ``joint``: the range holds a joint figure, the only one the
    spouse's answer counts on (the spouse's separate return is priced without dependents, so without these credits),
    unless ``spouse_claims``: the dependents, and so these credits, are on that return and not on yours.
    A row names only what the point itself gains or loses: the other figures have amounts of their own."""
    mine, spouses = "identity.qualified_alien_status", "household.spouse.qualified_alien_status"
    rows: list[str] = []
    held, possible, counted = headline.public_benefit_held, headline.public_benefit_possible, headline.public_benefit_open
    if held and not possible:
        who, field = (("you or your spouse is", f"{mine} or {spouses}") if status == _MFJ else
                      ("your spouse is", spouses) if spouse_claims else ("you are", mine))
        rows.append(
            f"This estimate rises by ${held:,} if {who} a U.S. citizen, a U.S. national or a qualified alien on the day you "
            f"file the return that first claims these credits. A green card that comes before that day counts: record it "
            f"as {field}. One that comes later does not bring back a credit you have already claimed.")
    if any(r.public_benefit_open or r.public_benefit_possible for r in figures):
        people = [(tp, mine), (sp, spouses)] if joint else [(sp, spouses)] if spouse_claims else [(tp, mine)]
        ask = [field for p, field in people if p.kind in ("unknown", "doubtful")]
        decide = [field for p, field in people if p.kind == "agency_decides"]
        if ask:
            effect = ""
            if possible:
                who = "one of you qualifies" if status == _MFJ else "your spouse qualifies" if spouse_claims else "you qualify"
                effect = f" If {who}, this estimate rises by ${possible:,}."
            elif counted and not decide:
                effect = f" With 'none_of_these'{' for both' if len(ask) > 1 else ''} this estimate falls by ${counted:,}."
            rows.append(
                f"Record {' and '.join(ask)}, as it will be on the day you file: the refunded part of the credits is paid "
                f"only to a U.S. citizen, a U.S. national or a qualified alien"
                f"{' (one spouse is enough on a joint return)' if joint else ''}.{effect}")
        else:
            rows.append(
                f"The IRS decides whether a battered alien's case counts, so this money is not certain. Another status on "
                f"the list, such as a green card or asylum, settles it without that: record it as {' or '.join(decide)}.")
    return rows


def estimate_refund(
    profile: Profile,
    year: int,
    income: IncomeSnapshot,
    *,
    knowledge_dir: str | Path | None = None,
    today: date | None = None,
) -> RefundEstimate:
    """Compute a preliminary refund/owed RANGE from a partial profile + confirmed income.

    The range width reflects unconfirmed filing status (computed by running the
    deterministic ``calc`` engine under each plausible status). Credits are
    estimated whenever their inputs are present — CTC/ODC and EITC from the
    dependents' dates of birth and SSN answers, education credits from 1098-T
    expenses, the premium tax credit from 1095-A amounts — with every
    approximation disclosed; unconfirmed/missing documents stay directional
    caveats in ``what_would_change_it``. The result is always labeled ESTIMATE.

    When ``income.spouse`` is provided for a married couple, the
    married-filing-separately candidate is a TRUE two-return comparison (the sum
    of two separately computed MFS returns) instead of the all-on-one worst-case
    bound used when only combined amounts are known.

    Args:
        profile: the partial intake profile (filing status, dependents, document
            inventory). Drives which statuses are plausible and which gaps to flag.
        year: tax year.
        income: confirmed dollar amounts from extracted-and-confirmed documents.
        knowledge_dir: override the knowledge directory (installed-wheel use).
        today: the day the estimate is made (default: today). A status in the profile counts for Schedule 3-A on the
            day the return is filed, so one that has ended, or has not begun, does not count yet (P-023).

    Returns:
        A :class:`RefundEstimate` with low/high/point (signed: + refund, - owed),
        the composition for the primary status, assumptions, what-would-change-it,
        and the calc citations behind the numbers.
    """
    entered = income  # as given: the steps below fill it in
    # Classify residency once and thread it into both status selection and the roadmap
    # (H1): a confirmed nonresident alien files 1040-NR, which cannot use MFJ/HOH.
    # P-018: the §6013(g)/(h) election is RESIDENCY — "you and your spouse are treated
    # for income tax purposes as residents for your entire tax year" (Pub 519 ch. 1) —
    # so it is applied here, once (_election_state: recorded, or read from a confirmed
    # joint status of a nonresident), and every rule downstream (the deduction, NIIT, the
    # rates, the 871(i)(2)(A) exclusion, the candidate statuses) follows from the
    # classification.
    married = _married_for_year(profile, year)   # the year of a spouse's death included (JF1b.9)
    state = _election_state(profile, year)
    residency_result = state.residency_result
    election_implied = state.implied
    own_classification = state.own_classification
    election = state.election
    classification = residency_result.classification if residency_result is not None else None
    nonresident = classification == "nonresident"
    # JF5b (P-018): a dual-status year with no §6013(g)/(h) election (under the election the
    # classification is 'resident') is priced under Pub 519 ch. 6's restrictions for the point.
    dual = classification == "dual_status_candidate"
    # The election reaches chapter 1 and chapter 24 only (IRC 6013(g)(1)), so the FICA
    # disclosure keeps following the day-count answer.
    fica_nonresident = (
        residency_result.classification_without_election if election else classification
    ) == "nonresident"

    # JF5b part 3b (P-018): the election as a CANDIDATE for a nonresident or dual-status
    # TAXPAYER — married, no status confirmed, no answer recorded, and the election not ruled
    # out (IRC 6013(g)(3)): the joint figure it opens is priced on RESIDENT rules for both
    # spouses behind the no-election married-filing-separately primary, as the reverse couple's.
    election_candidate = (
        married and _confirmed_status(profile) is None and not election and not state.declined
        and not state.unavailable and classification in ("nonresident", "dual_status_candidate")
    )
    # JF1b.10 (P-018): head of household as a CANDIDATE for a citizen or resident whose spouse is,
    # or may be, a nonresident alien — no election recorded, none declined (the decline is the
    # no-joint path): Pub 501, Considered Unmarried (_candidate_statuses). It exists only WITHOUT the
    # election and rests on the nonresident-spouse rule, so it is priced on that route (below).
    nra_hoh_candidate = (
        married and not election and not state.no_joint and _confirmed_status(profile) is None
        and classification not in ("nonresident", "dual_status_candidate")
        and _spouse_nra_direction(profile, year) is not None
    )
    # A married filer of Form 1040-NR who lives apart with a child can be single on it.
    single_apart = (
        married and not election and classification in ("nonresident", "dual_status_candidate")
        and _can_be_head(profile, year, False) and single_while_married(profile, year, split_year=dual))
    spouse_direction = _spouse_nra_direction(profile, year) if married and not election else None
    # The spouse's own facts settle a nonresident for all or part of the year.
    spouse_settled_nra = spouse_direction is not None and _spouse_own_classification(profile, year) is not None
    # A recorded decline rests on a nonresident in the couple: where that is not you, it is your spouse. Without any word on
    # your own status the estimate is that of a citizen or resident, so it is your spouse then too.
    taxpayer_not_nra = own_classification not in ("nonresident", "dual_status_candidate") and (
        own_classification == "resident" or _us_person_for_year(profile, year) is True
        or _us_person_for_year(profile, year) is None and not _foreign_citizen(profile)
    )
    spouse_nra_assumed = state.no_joint and spouse_direction == "conditional" and taxpayer_not_nra
    # A filer the residency gate covers whose answer cannot be computed (tp_gated_unknown, below).
    tp_us_for_year = _us_person_for_year(profile, year)
    tp_gated_unknown = residency_result is None and not election and (
        tp_us_for_year is False or tp_us_for_year is None and _foreign_citizen(profile) or (tp_us_for_year is True and residency_profile.gate_applies(profile, year))
    )
    # Without the election, which nobody recorded, there is no joint return with somebody who was a nonresident, and whether
    # one of the couple was is settled or open: the point is the return that needs no such choice.
    # A recorded U.S. person is a resident at the end of the year: only a green card of this year can leave a part without.
    own_open = tp_gated_unknown and (tp_us_for_year is not True or residency_profile.green_card_in_year(profile.identity, year))
    joint_by_choice = nra_hoh_candidate or own_open and married and _confirmed_status(profile) is None
    statuses, status_assumed = _candidate_statuses(
        profile, classification, year, no_joint=state.no_joint, election_candidate=election_candidate,
        nra_spouse_hoh=nra_hoh_candidate, spouse_read_nra=spouse_settled_nra or spouse_nra_assumed, single_apart=single_apart,
        own_open=own_open,
    )
    if state.joint_blocked:
        # P-018: a confirmed joint status the facts rule out (a recorded decline with a
        # nonresident in the couple, or neither spouse a U.S. citizen or resident) is
        # never priced as a joint return under nonresident rules, nor under an election
        # the facts refuse — it is priced married-filing-separately, named FIRST below.
        statuses = [_MFS]
    deps = _dependent_infos(profile, year)
    aged = _aged(profile, year, income)
    income = _with_education_ssn(profile, income)        # JT1e: the 2026 education-credit SSN rule
    # JR3b: each person's 2b-checked IRA items priced through Form 8606 Part I with THEIR OWN pool, before any
    # joint view can concatenate them.
    income = _resolve_ira_pool(income, year, knowledge_dir, "taxpayer")
    if income.spouse is not None:
        income = income.model_copy(update={"spouse": _resolve_ira_pool(income.spouse, year, knowledge_dir, "spouse")})
    spouse_split = income.spouse is not None and married
    # P-018 (the J0 re-verify follow-up) and P-013 rule (e): each spouse's SEPARATE
    # return follows that spouse's OWN classification — never the taxpayer's. A US
    # citizen or resident spouse of a nonresident files Form 1040 (standard deduction,
    # regular and preferential rates, deposit interest taxed); a spouse whose own facts
    # classify nonresident files Form 1040-NR (no standard deduction, the 871(i)(2)(A)
    # exclusion) in either direction; a spouse whose residency is unknown is not
    # assumed nonresident (resident rules, with a disclosure — the no-guessing rule —
    # and the range prices that return under nonresident rules too) — EXCEPT on the
    # no-joint path (a recorded decline), whose premise is a nonresident in the couple:
    # when the taxpayer is not that nonresident, the spouse of unknown residency is
    # (spouse_nra_assumed), every candidate prices the spouse on that one reading, and
    # the range prices the resident one. Under the election both spouses are residents,
    # so the direction is moot.
    spouse_dual_status = spouse_direction == "conditional" and _spouse_own_classification(profile, year) == (
        "dual_status_candidate")
    spouse_nra_reading = spouse_direction == "nonresident" or spouse_nra_assumed
    # JF5b part 3b (P-018): the SPOUSE's own dual-status year (no election) prices the spouse's
    # separate return under Pub 519 ch. 6's restrictions at the point (_bottom_line(dual_status=True):
    # no standard deduction, no EITC or education credit, married-filing-separately rates), the
    # recorded decline's assumed reading included — a spouse who is a nonresident alien for part
    # of the year is the nonresident that reading rests on; the range prices the full-year resident
    # and the full-year nonresident readings of that return.
    spouse_dual_point = spouse_split and spouse_dual_status
    spouse_nonresident = spouse_split and spouse_nra_reading and not spouse_dual_point
    spouse_mfs_return = spouse_split and _MFS in statuses
    # JF5b (P-018, P-013 rule (e)): the SPOUSE's own dual-status year (no election — the
    # direction is None under it) splits the spouse's deposit interest on every separate
    # return priced for the spouse, the assumed nonresident reading included: only the
    # recorded nonresident-period subset is excluded (Treas. Reg. 1.871-13(a)(1)) — except the
    # full-year RESIDENT reading in the range, which has no nonresident part (JF5b part 3b).
    spouse_period_rule = spouse_split and spouse_dual_status
    # A married filer's head of household (Pub 501, Considered Unmarried) comes by one of two
    # routes. The NONRESIDENT-SPOUSE route (spouse_nra_reading) — the spouse's return on Form
    # 1040-NR rules, and the filer "may still be considered married for purposes of the earned
    # income credit (EIC)" (Pub 519 ch. 5), so no EITC but under the separated-spouse rule, with
    # or without a spouse snapshot, and the couple's one deduction method (the
    # literal IRC 63(c)(6)(A) reading). The LIVED-APART route ("Your spouse didn't live in your
    # home during the last 6 months of the tax year") — a resident spouse and a free deduction
    # method (Pub 501); for the EITC the separated-spouse rule needs a qualifying child, so a
    # lived-apart figure with none computes no EITC either.
    # The head-of-household CANDIDATE with no election recorded (JF1b.10) rests on the nonresident-spouse
    # rule, so a spouse of unknown residency is read as the nonresident it needs. On that route the
    # filer is still married outside the filing-status subsection (IRC 2(b)(2)(B): "For purposes of
    # this subsection"), so the return carries _bottom_line(married_7703=True).
    hoh_spouse_nra = spouse_nra_reading or nra_hoh_candidate
    nra_by_choice = election and _spouse_nra_direction(profile, year) is not None
    # JF2.5: the spouses lived apart at ALL times (IRC 86(c)(1)(C)(ii)) — recorded, never assumed.
    death = getattr(getattr(profile.household, "spouse_died_on", None), "value", None)
    apart_all_year = married and profile.household is not None and _confirmed_true(
        profile.household.spouses_lived_apart_all_year)
    notes: set[str] = set()  # disclosure keys accumulated across every candidate status
    mfs_method: dict[str, str | None] = {}  # the couple's deduction method on the two-return MFS pair
    # P-023: who is paid the refunded part of the credits (Schedule 3-A), read once for every figure below.
    benefit_tp, benefit_sp = benefit_view(profile, year, today or date.today())
    people = (profile.identity, profile.household.spouse if profile.household is not None else None)
    born = tuple(counted_birth(p.dob.value if p is not None and p.dob is not None else None, died, year)
                 for p, died in zip(people, (None, death)))   # who died before a birthday of the year did not reach that age
    nra_dependents = dependents_rule(profile, year)   # whether the dependents count on your Form 1040-NR
    own_residency = (state.taxpayer_6013, state.spouse_6013)   # without the election
    nonresidents = nonresidents_by_end(
        own_residency, state.certain_6013,
        tuple(p is not None and p.us_person is not None and p.us_person.value is False for p in people))

    def _priced_return(
        snap: IncomeSnapshot, status: str, *, nonresident: bool, person: int = 0, reading: Reading | None = None,
        notes: set[str] | None = None, people: tuple[IncomeSnapshot, ...] = (), **rules: Any,
    ) -> BottomLineResult:
        """One return at its point, with the low and the high end of what the profile leaves open on it: the readings of a
        nonresident's facts (estimate_nra) here, every other open fact in _bottom_line. ``person`` 1 is your spouse's own
        return, ``people`` the two snapshots of a joint one. ``reading`` prices that one reading alone."""
        point, low, *better = (
            nonresident_readings(profile, year, person, snap, knowledge_dir) if nonresident else
            resident_readings(nonresidents, person, people or (snap,), joint=status == _MFJ, election=election,
                              split_year=bool(rules.get("dual_status"))))
        low = low._replace(exempt_elsewhere=untold_exempt_pay(*(people or (snap,))))
        readings = [reading] if reading is not None else list(dict.fromkeys((point, low, *better)))
        runs = [
            _bottom_line(snap, status, year, knowledge_dir, nonresident=nonresident, reading=r, people=people,
                         notes=notes if i == 0 else None, **rules)
            for i, r in enumerate(readings)
        ]
        return runs[0].model_copy(update={"low": min(r.low for r in runs), "high": max(r.high for r in runs)})

    def _spouse_claims(self_nra: bool, spouse_nra: bool) -> bool:
        """On two separate returns the dependents go on yours, except on a Form 1040-NR that cannot surely claim them
        beside a spouse's Form 1040, which can."""
        return self_nra and not spouse_nra and nra_dependents.answer != "yes"

    # Pay a tax treaty may leave untaxed, though nobody recorded it: yours and your spouse's.
    untold_pay = [exempt_pay(profile, year, i, snap, knowledge_dir, nonresident=(nonresident, spouse_nonresident)[i])
                  if snap is not None else None for i, snap in enumerate((income, income.spouse if married else None))]
    # What the profile says about each filer beyond the income: whether somebody else can claim them (filer_facts).
    view = FilerView(profile, year, income, married=married, resident=not nonresident and not dual,
                     credits=load_knowledge("federal", year, base_dir=knowledge_dir).credits,
                     exempt_pay=untold_pay[0].amount if untold_pay[0] is not None else 0)

    def _apart_without_eitc(facts: FilerFacts) -> bool:
        """The separated-spouse rule (IRC 32(d)(2)) starts in TY2021 and needs a qualifying child; before it a lived-apart
        head of household was unmarried for the EITC under IRC 7703(b)."""
        return year >= 2021 and not facts.has_child(year)

    blind = tuple(getattr(getattr(p, "blind", None), "value", None) is True for p in people)
    # On a separate return the other spouse's age and blindness count only for one whom nobody can claim, among other things.
    may_box = [getattr(getattr(p, "claimed_as_dependent", None), "value", None) is not True for p in people]

    def _mfs_pair(
        spouse_nra: bool, self_status: str = _MFS, *, lived_apart_hoh: bool = False, married_for_eitc: bool = False,
        self_nra: bool | None = None, self_dual: bool | None = None, niit_zero: tuple[int, ...] = (),
        spouse_dual: bool | None = None, spouse_period: bool | None = None, married_7703: bool = False,
        self_reading: Reading | None = None, spouse_reading: Reading | None = None,
        facts: FilerFacts | None = None,
    ) -> tuple[BottomLineResult, str | None, set[str]]:
        """F10: a TRUE two-return MFS comparison — one MFS return per spouse, bottom lines
        summed. All dependents go to one return (_spouse_claims; disclosed as an assumption;
        reallocating them could change it).

        The couple uses ONE deduction method (IRC 63(c)(6)(A): the standard deduction is
        zero for "a married individual filing a separate return where either spouse
        itemizes deductions"), so when either return has itemized deductions both
        methods are priced and the better total is kept — Pub 501: "You and your spouse
        can use the method that gives you the lower total tax". Each run keeps its own
        disclosure keys; only the kept run's reach ``notes``.

        ``lived_apart_hoh``: a head of household considered unmarried because the spouses
        live apart may take the standard deduction while the spouse itemizes — Pub 501,
        Married Filing Separately: "The head of household filing status allows you to
        choose the standard deduction even if your spouse chooses to itemize deductions"
        — so that combination ('standard+itemize') is priced too; the spouse's separate
        return itemizes whenever the head of household does (IRC 63(c)(6)(A)).
        ``married_for_eitc``: the head of household is still married for the EITC (the
        nonresident-spouse route, Pub 519 ch. 5), so no EITC on that return. ``married_7703``: the
        same route's other married-filing-separately rules on your return (JF1b.10, _bottom_line).
        ``self_nra``: the rules YOUR return runs under (None = your classification) —
        False prices the resident reading of a nonresident answer that may flip (JF5b).
        ``self_dual``: your return runs under the dual-status restrictions (None = your
        classification) — False prices the full-year-resident reading of a dual-status year.
        The spouse's return keeps its own deposit rule (``spouse_period_rule``) on every reading.
        ``niit_zero`` (JF5b part 3a): the returns (0 yours, 1 the spouse's) priced with NIIT $0 —
        the spouse who is a nonresident without the §6013 election, Treas. Reg.
        1.1411-2(a)(2)(iii)(A).
        ``spouse_dual`` (JF5b part 3b): the spouse's return runs under Pub 519 ch. 6's dual-status
        restrictions (None = the spouse's own dual-status year, ``spouse_dual_point``) — it wins
        over ``spouse_nra``, which then drives only the head-of-household route; False prices the
        full-year readings. ``spouse_period``: the spouse's nonresident-period deposit rule (None =
        ``spouse_period_rule``; False for the full-year RESIDENT reading, which has no such part). ``facts``: another
        reading of the facts about you (None = the point's). ``self_reading``, ``spouse_reading``: YOUR and the spouse's
        return on this one reading of the open facts (_priced_return).
        """
        self_income = income.model_copy(update={"spouse": None})
        self_nra = nonresident if self_nra is None else self_nra
        self_dual = dual if self_dual is None else self_dual
        spouse_dual = spouse_dual_point if spouse_dual is None else spouse_dual
        spouse_nra = spouse_nra and not spouse_dual
        spouse_period = spouse_period_rule or spouse_dual if spouse_period is None else spouse_period
        facts = view.facts(self_status) if facts is None else facts
        box = (self_status == _MFS or married_7703) and may_box[1] and idle(income.spouse)
        own_box = may_box[0] and idle(self_income)
        self_deps, spouse_deps = ([], deps) if _spouse_claims(self_nra, spouse_nra) else (deps, [])

        def _run(self_mode: str | None, spouse_mode: str | None):
            local: set[str] = set()
            rs = _priced_return(
                self_income, self_status, nonresident=self_nra, reading=self_reading, deps=self_deps, notes=local,
                deduction_mode=self_mode, married_for_eitc=married_for_eitc, dual_status=self_dual,
                niit_override=_NIIT_ZERO if 0 in niit_zero else None, married_7703=married_7703,
                married_separate=True, spouses_apart_all_year=apart_all_year, benefit_kind=benefit_tp.kind,
                dobs=born[:1], aged=(aged[0], box and aged[1]), facts=facts._replace(spouse_blind=box and blind[1]),
                other=income.spouse, other_owes_se_tax=1 not in nonresidents[0], nra_by_choice=nra_by_choice,
            )
            rp = _priced_return(
                income.spouse, _MFS, nonresident=spouse_nra, person=1, reading=spouse_reading, deps=spouse_deps, notes=local,
                deduction_mode=spouse_mode, nonresident_period_deposit=spouse_period, dual_status=spouse_dual,
                niit_override=_NIIT_ZERO if 1 in niit_zero else None, spouses_apart_all_year=apart_all_year,
                benefit_kind=benefit_sp.kind, aged=(aged[1], own_box and aged[0]),
                facts=view.facts(_MFS, spouse=True)._replace(
                    spouse_blind=own_box and blind[0], left_out=facts.left_out, no_child=facts.no_child, child_ssns=facts.child_ssns, past=facts.past,
                    earned_2019=facts.earned_2019),
                other=self_income, other_owes_se_tax=0 not in nonresidents[0],
            )
            return rs, rp, local

        # Two returns with no standard deduction (a nonresident's, IRC 63(c)(6)(B), or a
        # dual-status year's, Pub 519 ch. 6) have none to lose, so the method is weighed only
        # when at least one return is a full-year resident's.
        if (not (self_nra or self_dual) or not (spouse_nra or spouse_dual)) and any(
            (snap.itemized_deductions or 0) > 0 for snap in (self_income, income.spouse)
        ):
            combos = {"standard": ("standard", "standard"), "itemize": ("itemize", "itemize")}
            if lived_apart_hoh:
                combos["standard+itemize"] = ("standard", "itemize")
            runs = {m: _run(*modes) for m, modes in combos.items()}
            method: str | None = max(runs, key=lambda m: (runs[m][0].bottom + runs[m][1].bottom, m == "standard"))
        else:
            method = None
            runs = {None: _run(None, None)}
        res_self, res_spouse, local = runs[method]
        total = res_self.bottom + res_spouse.bottom
        # P-023: the couple takes the method that is better with the money it gets, so what the rule costs is measured
        # between best totals: if all of the refunded part were paid, if the doubtful part were, if the open part is not.
        paid = max(sum(r.bottom + r.public_benefit_held for r in run[:2]) for run in runs.values())
        possible = max(sum(r.bottom + r.public_benefit_possible for r in run[:2]) for run in runs.values())
        unpaid = max(sum(r.bottom - r.public_benefit_open for r in run[:2]) for run in runs.values())
        comp = [
            *res_self.lines[:-1],  # drop the per-return bottom line (a zero-effect subtotal)
            # The spouse's whole return folds into ONE operand row; its bottom
            # line ADDS to the combined total, so effect = +amount — the single
            # exception to the effect = -amount convention.
            _line(
                "spouse_mfs_return",
                label="Spouse's MFS return (computed separately)",
                amount=res_spouse.bottom,
                effect=res_spouse.bottom,
            ),
            _line("bottom_line", label=_BOTTOM_LINE_LABEL, amount=total),
        ]
        _reconcile(total, comp)
        result = BottomLineResult(
            bottom=total, lines=comp, spouse_lines=res_spouse.lines, citations=[*res_self.citations, *res_spouse.citations],
            federal_public_benefit=res_self.federal_public_benefit + res_spouse.federal_public_benefit,
            public_benefit_held=paid - total, public_benefit_possible=possible - total,
            public_benefit_open=total - unpaid, outside_tax=res_self.outside_tax,
            care=res_self.care + res_spouse.care, itemized_cut=res_self.itemized_cut + res_spouse.itemized_cut,
            open_facts={f: res_self.open_facts.get(f, 0) + res_spouse.open_facts.get(f, 0)
                        for f in (*res_self.open_facts, *res_spouse.open_facts)},
            low=max(sum(r.low for r in run[:2]) for run in runs.values()),
            high=max(sum(r.high for r in run[:2]) for run in runs.values()),
        )
        return result, method, local

    def _outcome(
        status: str, *, self_nra: bool | None = None, self_dual: bool | None = None, record: bool = True,
        niit_override: _NiitOverride | None = None, niit_zero: tuple[int, ...] = (), self_reading: Reading | None = None,
        spouse_dual: bool | None = None, spouse_reading: Reading | None = None,
        facts: FilerFacts | None = None,
    ) -> BottomLineResult:
        """One candidate's figure. ``self_nra`` / ``self_dual`` override the rules YOUR return
        runs under (None = your classification); ``record`` False prices a bracketing reading
        with no side effects on the disclosure keys or the deduction method shown (JF5b).
        ``niit_override`` prices a JOINT figure's NIIT as given, ``niit_zero`` the named returns
        of a two-return MFS pair at NIIT $0 (JF5b part 3a: the §6013 NIIT default). ``facts`` prices another reading of
        the facts about you (None = the point's), ``self_reading`` YOUR return on one reading of the open facts
        (_priced_return); ``spouse_dual`` and ``spouse_reading`` are the same two for the spouse's separate return
        (_mfs_pair)."""
        facts = view.facts(status) if facts is None else facts
        self_nra = nonresident if self_nra is None else self_nra
        self_dual = dual if self_dual is None else self_dual
        if status == _MFJ and election_candidate:
            # JF5b part 3b: the joint candidate exists only under the §6013(g)/(h) election, which
            # treats both spouses as residents for the whole year — resident rules, never 1040-NR's.
            self_nra = self_dual = False
        sink = notes if record else None
        if spouse_split:
            if status == _MFS:
                result, method, local = _mfs_pair(
                    spouse_nonresident, self_nra=self_nra, self_dual=self_dual, niit_zero=niit_zero,
                    self_reading=self_reading, spouse_dual=spouse_dual, spouse_reading=spouse_reading,
                    facts=facts,
                )
                if record:
                    notes.update(local)
                    mfs_method["method"] = method
                return result
            if status == "head_of_household":
                # Every married head-of-household figure with a spouse snapshot (a married
                # filer reaches HOH only as "considered unmarried", Pub 501, and only MFJ
                # combines two people's income): your head-of-household return plus the
                # spouse's separate one, on the route hoh_spouse_nra names (above).
                result, method, local = _mfs_pair(
                    hoh_spouse_nra, "head_of_household", lived_apart_hoh=not hoh_spouse_nra or facts.apart is True,
                    married_for_eitc=hoh_spouse_nra or _apart_without_eitc(facts), self_nra=self_nra, self_dual=self_dual,
                    married_7703=hoh_spouse_nra, self_reading=self_reading, spouse_dual=spouse_dual,
                    spouse_reading=spouse_reading, facts=facts,
                )
                if record:
                    notes.update(local)
                    mfs_method["hoh_method"] = method
                return result
            if status == "single":
                # A married nonresident who counts as single: your return, and the spouse's separate one.
                result, _, local = _mfs_pair(
                    spouse_nonresident, status, lived_apart_hoh=True, self_nra=self_nra, self_dual=self_dual,
                    self_reading=self_reading, spouse_dual=spouse_dual, spouse_reading=spouse_reading, facts=facts)
                if record:
                    notes.update(local)
                return result
            # Combined (joint) return: income is summed, but the per-PERSON pieces are worked on
            # each spouse's own snapshot. (A dual-status year has no joint return without the
            # election, so self_dual is False here.)
            return _priced_return(
                income.combined_with_spouse(), status, nonresident=self_nra, reading=self_reading, deps=deps,
                people=(income, income.spouse), dual_status=self_dual, niit_override=niit_override,
                notes=sink, benefit_kind=benefit_answer(status, benefit_tp, benefit_sp), dobs=born, aged=aged,
                facts=facts,
            )
        # A married head of household with no spouse snapshot: the same EITC rule (above).
        married_hoh = status == "head_of_household" and married
        # Your own amounts: nobody said what the spouse has.
        alone = status == _MFS and (_MFJ not in statuses or joint_by_choice)
        box = (alone or married_hoh and hoh_spouse_nra) and may_box[1] and "spouse_box"
        return _priced_return(
            income, status, nonresident=self_nra, reading=self_reading, deps=deps, notes=sink,
            married_for_eitc=married_hoh and (hoh_spouse_nra or _apart_without_eitc(facts)), dual_status=self_dual,
            married_7703=married_hoh and hoh_spouse_nra, married_separate=married_hoh,
            spouses_apart_all_year=married and apart_all_year,
            benefit_kind=benefit_answer(status, benefit_tp, benefit_sp), dobs=born if status == _MFJ else born[:1],
            aged=aged if status == _MFJ else (aged[0], aged[1] is True and box),
            facts=facts._replace(spouse_blind=blind[1] and box),
            deduction_mode="open" if alone or married_hoh and hoh_spouse_nra else None, nra_by_choice=nra_by_choice,
        )

    def _joint_after_first_year_choice() -> str:
        """The joint return two nonresidents may file after a First-Year Choice, in words. A profit from after it bears
        self-employment tax (IRC 1402(b)), and without a second choice each spouse's own investment income bears the net
        investment income tax (Treas. Reg. 1.1411-2(a)(2)(iv))."""
        apart = sum(line.amount for snap in (income.model_copy(update={"spouse": None}), income.spouse) if snap is not None
                    for line in _bottom_line(snap, _MFS, year, knowledge_dir).lines if line.slot == "niit")
        priced = [_outcome(_MFJ, self_nra=False, self_dual=False, record=False, self_reading=reading, niit_override=niit)
                  for reading in (None, Reading()) for niit in (None, _NiitOverride(apart))]
        low, high = min(r.low for r in priced), max(r.high for r in priced)
        return _phrase(low) if low == high else f"between {_phrase(low)} and {_phrase(high)}"

    # The ELECTION posture: every figure under the election, or the joint candidate of a
    # couple whose spouse's own facts classify nonresident (that joint return, too,
    # exists only under the election) — or whose TAXPAYER's do (JF5b part 3b).
    election_figures = election or (_MFJ in statuses and (spouse_nonresident or election_candidate))
    # JF5b part 3a (P-018): the chapter-1 election does not reach NIIT (chapter 2A), so an
    # election figure's NIIT is the Treas. Reg. 1.1411-2(a)(2)(iii)(A) / (iv)(A) DEFAULT —
    # each spouse's own snapshot under the married-filing-separately rules against $125,000,
    # the spouse who is a nonresident without the election at $0 under (iii) — unless the
    # couple makes the second election (combined income against $250,000), which (iii)(B)(2)
    # opens only in the first year the U.S. spouse is subject on their own figures. Priced
    # only with a spouse snapshot: one combined snapshot cannot be split (the note names
    # income.spouse). _price_niit decides the point and the range per reading.
    niit_priced: _NiitPriced | None = None
    niit_citations: tuple[Citation, ...] = ()
    # A default exists only for a couple that can hold a nonresident or an arriving spouse (no
    # U.S.-person / full-year-resident pair), and the gate reads the PRICED amounts — a raw
    # income sum misses a capital loss capped on the return.
    possible_nra = any(c in ("nonresident", "dual_status_candidate", None)
                       for c in (state.taxpayer_6013, state.spouse_6013))
    if election_figures and spouse_split and possible_nra:
        own_niit = tuple(
            next((ln.amount for ln in _bottom_line(snap, _MFS, year, knowledge_dir).lines if ln.slot == "niit"), 0)
            for snap in (income.model_copy(update={"spouse": None}), income.spouse)
        )
        elected_niit = (
            next((ln.amount for ln in _outcome(_MFJ, record=False).lines if ln.slot == "niit"), 0)
            if _MFJ in statuses else None
        )
        if any(own_niit) or elected_niit:
            niit_priced = _price_niit(
                state.kind, (state.taxpayer_6013, state.spouse_6013), own_niit, elected_niit,
                separate=election and _MFS in statuses,
            )
            if not niit_priced.readings:
                niit_priced = None
        niit_params = load_knowledge("federal", year, base_dir=knowledge_dir).tax.niit
        niit_citations = (niit_params.citation,) if niit_params is not None else ()

    def _joint_niit(amount: int) -> _NiitOverride | None:
        """The joint figure priced with ``amount`` of NIIT (None: its own combined-income NIIT)."""
        if niit_priced is None or amount == niit_priced.elected:
            return None
        return _NiitOverride(amount, citations=niit_citations)

    def _point_outcome(
        s: str, *, record: bool = True, self_reading: Reading | None = None, spouse_reading: Reading | None = None,
        facts: FilerFacts | None = None,
    ) -> BottomLineResult:
        """Status ``s`` at its point: the §6013 NIIT default where one is priced (JF5b part 3a). ``facts``: another
        reading of the facts about you."""
        return _outcome(
            s, record=record, self_reading=self_reading, spouse_reading=spouse_reading, facts=facts,
            niit_override=_joint_niit(niit_priced.point) if s == _MFJ and niit_priced is not None else None,
            niit_zero=niit_priced.separate_zero if s == _MFS and niit_priced is not None else (),
        )

    outcomes = {s: _point_outcome(s) for s in statuses}
    primary = statuses[0]
    point, composition, citations = outcomes[primary].bottom, outcomes[primary].lines, outcomes[primary].citations
    # A DEFINITE 6013(h) choice (read from a joint status, never a recorded answer that an
    # earlier 6013(g) election may explain) has no separate figure: "You and your spouse
    # must file a joint return for the year of the choice" (Pub 519 ch. 1). It stays in
    # the disclosure but leaves the range and the comparison.
    priced = {
        s: r for s, r in outcomes.items()
        if not (election and state.kind == "h" and s == _MFS and s != primary)
    }
    # Every figure the range holds, each with its own low and high end: the refunded credits whose answer is not settled
    # (P-023) and what the profile leaves open on a nonresident's return. A settled answer is in the figure itself.
    figures: list[BottomLineResult] = list(priced.values())

    def _reading(result: BottomLineResult) -> int:
        """Put one more reading into the range; its bottom line."""
        figures.append(result)
        return result.bottom

    # JF5b part 3a: every other NIIT amount a reading of the §6013 default can reach bounds the
    # range — on the joint figure (the second election's combined-income figure, the default's
    # ends) and on the separate returns (the spouse who is a nonresident without the election at
    # $0, or at the resident-rules figure a continuing chapter-2A election might carry).
    niit_alternatives: list[tuple[str, int]] = []  # (status, bottom line)
    if niit_priced is not None:
        if _MFJ in priced:
            niit_alternatives.extend(
                (_MFJ, _reading(_outcome(_MFJ, niit_override=_joint_niit(x), record=False)))
                for x in niit_priced.reach if x != niit_priced.point
            )
        if _MFS in priced and niit_priced.separate_zero:
            niit_alternatives.append((_MFS, _reading(_outcome(_MFS, record=False))))
        if _MFS in priced:
            niit_alternatives.extend(
                (_MFS, _reading(_outcome(_MFS, niit_zero=(side,), record=False)))
                for side in niit_priced.separate_bracket
            )
    # A spouse whose residency is not settled (a declared non-US person with no facts
    # that classify them, or a dual-status year) has the separate return computed under
    # RESIDENT rules — never the taxpayer's borrowed flag — and the range brackets the
    # other reading: the same pair with the spouse on Form 1040-NR rules (P-018).
    spouse_nra_alternative: int | None = None
    spouse_dual_alternative: int | None = None
    spouse_resident_alternative: int | None = None   # JF5b part 3b: a dual-status spouse's full-year resident reading
    spouse_ask = ""   # what would settle the year before a dual-status spouse's, in words
    if spouse_mfs_return and spouse_direction == "conditional" and spouse_dual_point:
        # JF5b part 3b: the point is the spouse's dual-status return (Pub 519 ch. 6). The range prices the full-year
        # resident reading where nothing recorded rules out that the spouse was a resident in the year before, and the
        # full-year nonresident one (Form 1040-NR) where the split year rests on days nobody has shown to count.
        settled, spouse_ask = _year_before(profile, year, spouse=True)
        if not settled:
            spouse_resident_alternative = _reading(_mfs_pair(False, spouse_dual=False, spouse_period=False)[0])
        if any(r.startswith("NOT SETTLED") for r in _spouse_own_result(profile, year).reasons):
            spouse_nra_alternative = _reading(_mfs_pair(True, spouse_dual=False, spouse_period=False)[0])
    elif spouse_mfs_return and spouse_direction == "conditional":
        spouse_nra_alternative = _reading(_mfs_pair(not spouse_nonresident)[0])
        if "dual_status_candidate" in _open_residencies(profile, year, spouse=True):
            spouse_dual_alternative = _reading(_mfs_pair(False, spouse_dual=True)[0])
    # The same for a CONFIRMED head-of-household figure: the other route (P-018, above). An
    # unconfirmed candidate's lived-apart reading rests on an unrecorded fact, so the note
    # names it without widening the range.
    hoh_alternative: int | None = None
    hoh_facts = view.facts("head_of_household")
    if (
        "head_of_household" in priced and married and not election and spouse_direction == "conditional"
        and _confirmed_status(profile) == "head_of_household"
        and classification not in ("nonresident", "dual_status_candidate")  # priced as given (JF1b.12)
    ):
        alt_nra = not hoh_spouse_nra
        if spouse_split:
            hoh_alternative = _reading(_mfs_pair(
                alt_nra, "head_of_household", lived_apart_hoh=not alt_nra or hoh_facts.apart is True,
                married_for_eitc=alt_nra or _apart_without_eitc(hoh_facts), married_7703=alt_nra,
            )[0])
        else:
            hoh_alternative = _reading(_priced_return(
                income, "head_of_household", nonresident=nonresident, deps=deps,
                married_for_eitc=alt_nra or _apart_without_eitc(hoh_facts), married_7703=alt_nra, married_separate=True,
                spouses_apart_all_year=apart_all_year, benefit_kind=benefit_tp.kind,
                dobs=born[:1], aged=(aged[0], False), facts=hoh_facts, deduction_mode="open" if alt_nra else None,
            ))
    # Beside a nonresident spouse who itemizes, a head of household has no standard deduction (IRC 63(c)(6)(A) and (g)). The
    # words of Form 1040 leave it.
    hoh_by_the_form: int | None = None
    if (spouse_split and "head_of_household" in priced and hoh_spouse_nra and not election and hoh_facts.apart is not True
            and (income.spouse.itemized_deductions or 0) > 0):
        beside = _mfs_pair(True, "head_of_household", lived_apart_hoh=True, married_for_eitc=True, married_7703=True)[0]
        if beside.bottom > outcomes["head_of_household"].bottom:
            hoh_by_the_form = _reading(beside)
    # JF5b (items 1 and 6): a nonresident answer that is not settled — one that rests on a
    # missing lookback year real presence could flip (classify's nonresident_may_flip, its
    # "may be WRONG" reason), or one that contradicts a recorded prior-year residency (the
    # CONTRADICTION reason) — is priced on Form 1040-NR rules for the point, and the range
    # ALSO prices the same inputs under RESIDENT rules for the whole year: the reading in
    # which it flips. The law does not say which way that moves the bottom line (worldwide
    # income, NIIT and the lost deposit exclusion against the standard deduction), so it is
    # a bracket, never assumed to be the high end.
    tp_contradiction = residency.prior_year_contradiction(residency_result) if residency_result is not None else None
    tp_flip_reason = residency.may_flip_reason(residency_result) if residency_result is not None else None
    # JR1 (P-043): any answer classify does not call definitive (near the 183-day line, a recount, an unknown
    # first day present or green-card start, a truncated timeline) is bracketed too — never priced as settled.
    tp_unsettled = residency_result is not None and not election and not residency_result.definitive
    resident_reading: int | None = None
    if nonresident and (tp_contradiction is not None or tp_flip_reason is not None or tp_unsettled):
        resident_reading = _reading(_outcome(primary, self_nra=False, record=False))
    # JR1 (P-043): the other reading of a RESIDENT answer that is not definitive — a nonresident year when the
    # recount near the 183-day line is open, else a dual-status year (the residency starting date inside the
    # year) — and of a declared non-U.S. person whose residency cannot be computed at all (the point is priced
    # on resident rules, the conditional caveat): Form 1040-NR rules. A dual-status or nonresident return has no
    # joint or head-of-household column, so that reading takes married-filing-separately (married) or single.
    other_status = (_MFS if married else "single") if primary in (_MFJ, "head_of_household") else primary
    # JR1 review (TR-2): a filer the residency gate covers whose answer cannot be computed — a declared non-U.S.
    # person, a green card that started after the year, or a U.S. person whose visa history classify rejects —
    # is priced on resident rules at the point and on Form 1040-NR rules for the range, never settled.
    # Day counts that are missing leave the answers of residency_profile.open_counts; without a visa history it is open.
    residencies = _open_residencies(profile, year) if tp_gated_unknown or tp_unsettled and dual else ()
    if tp_gated_unknown and not residencies:
        residencies = _RESIDENCIES
    others = [r for r in residencies if r != (classification or "resident")]
    if tp_unsettled and not residencies and not nonresident:
        recount = f"residency.days_in_us.{year}" in residency_result.open_questions
        others = ["nonresident"] if recount else [] if dual else ["dual_status_candidate"]
    other_readings = {r: _reading(_outcome(
        other_status, self_nra=r == "nonresident", self_dual=r == "dual_status_candidate", record=False)) for r in others}
    # The year of a departure: the residence of whoever left for good ended on the last day here, and the year is split. The
    # range holds that figure too, with what came in after the departure taxed either way.
    left, spouse_left = (None, None) if election else _departures(profile, year, classification, married=married)
    departed = [(person, snap, *departure_readings(profile, year, person, snap, knowledge_dir)) for person, day, snap in (
        (0, left, income), (1, spouse_left, income.spouse if spouse_split else None)) if day and snap is not None]
    departure: int | None = None
    if departed:
        readings = ({}, {person: most for person, _, most, _ in departed}, {person: least for person, *_, least in departed})
        departure = min(_reading(_outcome(
            other_status if left else _MFS if primary == _MFJ else primary, record=False,
            self_dual=True if left else None, spouse_dual=True if spouse_left else None,
            self_reading=reading.get(0), spouse_reading=reading.get(1))) for reading in readings)
    # The same for the SPOUSE's own nonresident answer that may flip (the spouse has no
    # prior-year fact): the two-return MFS pair also prices the spouse's separate return
    # under resident rules. A spouse whose residency is not settled at all is bracketed
    # above (spouse_nra_alternative, the 'conditional' direction) — never both.
    spouse_result = _spouse_own_result(profile, year) if spouse_direction is not None else None
    spouse_flip_reason = residency.may_flip_reason(spouse_result) if spouse_result is not None else None
    spouse_flip_alternative: int | None = None
    if spouse_flip_reason is not None and spouse_mfs_return and spouse_nonresident:
        spouse_flip_alternative = _reading(_mfs_pair(False)[0])
    # JF5b.2 (P-018): a dual-status year's point prices Pub 519 ch. 6's restrictions; the same
    # inputs under resident rules for the whole year (the standard deduction and the credits)
    # are the range's other end — only where a route could make that figure lawful
    # (_dual_status_routes): a prior-year residency not ruled out, or the election open to a
    # married filer. A recorded Form 1040-NR for the prior year and no spouse (or a recorded
    # decline) leave no route, and the range is the point alone.
    # JF5b part 3b: with the election's JOINT figure priced as its own candidate (election_candidate),
    # route (ii) points at that figure — the same status under resident rules then needs route (i).
    dual_routes = _dual_status_routes(profile, year, declined=state.declined) if dual else None
    dual_unrestricted = _outcome(primary, self_dual=False, record=False) if dual else None
    dual_resident_reading: int | None = None
    if dual_routes is not None and dual_routes.resident_figure_open(joint_candidate=election_candidate):
        dual_resident_reading = _reading(dual_unrestricted)
        # Every candidate status's full-year-resident figure bounds the range, not only the primary's.
        # ...except the MFJ election candidate: it is already priced on resident rules, with its
        # NIIT default (route (ii) is its own figure).
        figures.extend(_outcome(s, self_dual=False, record=False) for s in statuses
                       if s != primary and not (s == _MFJ and election_candidate))

    # JW2a (walkthrough P1-07): the state and local tax the inputs already show (W-2 box 17 plus
    # other_state_local_taxes), weighed against the standard deduction when no itemized total was given.
    # The point stays on the standard deduction — the tax alone is not a Schedule A total — and where that
    # tax, after the year's limit (tax.salt_cap), is more than a candidate's standard deduction the range
    # also prices that candidate itemizing it alone. A nonresident's or dual-status return has no standard
    # deduction to weigh (it says so below instead).
    salt_comparison: ItemizingComparison | None = None
    salt_alternatives: dict[str, int] = {}   # status -> the bottom line itemizing the tax alone, where it differs
    salt_paid_all = _state_local_tax_paid(income) + (_state_local_tax_paid(income.spouse) if spouse_split else 0)
    salt_unused = salt_paid_all > 0 and income.itemized_deductions is None and not (
        spouse_split and income.spouse.itemized_deductions is not None)
    if salt_unused and not nonresident and not dual:
        salt_block = getattr(load_knowledge("federal", year, base_dir=knowledge_dir).tax, "salt_cap", None)
        salt_block = salt_block if isinstance(salt_block, dict) else None

        def _agi_of(result: BottomLineResult) -> int:
            return next((ln.amount for ln in result.lines if ln.slot == "agi"), 0)

        def _salt_case(s: str, *, printed: bool = False) -> tuple[IncomeSnapshot, int, int, int, bool]:
            """(the snapshot that itemizes the tax alone, paid, limit, deductible, phase-down applied) for
            status ``s`` — the figures are the return's own: yours on a two-return pair (the spouse's
            separate return is limited on its own figures), the couple's on a joint return.

            A married head of household has half the limit: "a married individual filing a separate return", IRC 164(b)(6),
            which does not refer to section 7703, so that living apart changes nothing; and "a separate return includes a
            return claiming ... head of household filing status", Pub. 501 (2025), p. 8. ``printed``: the whole limit, by the
            words of Schedule A."""
            own = _MFS if s == "head_of_household" and married and not printed else s
            if spouse_split and s in (_MFS, "head_of_household"):
                own_paid = _state_local_tax_paid(income)
                own_limit, reduced = _salt_limit(salt_block, _agi_of(outcomes[s]), own)
                spouse_agi = _agi_of(_bottom_line(
                    income.spouse, _MFS, year, knowledge_dir, spouses_apart_all_year=apart_all_year))
                spouse_limit, _ = _salt_limit(salt_block, spouse_agi, _MFS)
                snapshot = income.model_copy(update={
                    "itemized_deductions": min(own_paid, own_limit),
                    "spouse": income.spouse.model_copy(update={
                        "itemized_deductions": min(_state_local_tax_paid(income.spouse), spouse_limit)}),
                })
                return snapshot, own_paid, own_limit, min(own_paid, own_limit), reduced
            paid = salt_paid_all if spouse_split else _state_local_tax_paid(income)
            limit, reduced = _salt_limit(salt_block, _agi_of(outcomes[s]), own)
            return income.model_copy(update={"itemized_deductions": min(paid, limit)}), paid, limit, min(paid, limit), reduced

        def _priced_with(snapshot: IncomeSnapshot, s: str) -> BottomLineResult:
            """Status ``s`` at its point on ``snapshot`` in place of the income, with no side effects."""
            nonlocal income
            kept, income = income, snapshot
            try:
                return _point_outcome(s, record=False)
            finally:
                income = kept

        pair_primary = spouse_split and primary in (_MFS, "head_of_household")
        standard = next(-ln.amount for ln in outcomes[primary].lines if ln.slot == "deduction")   # the return's own
        box17 = _whole(w.box17 for w in income.w2s)
        own_paid = _state_local_tax_paid(income)
        if spouse_split and not pair_primary:
            box17 += _whole(w.box17 for w in income.spouse.w2s)
            own_paid = salt_paid_all
        source = _salt_source(box17, own_paid - box17)
        whose = " (your own return's figures; the spouse's separate return is weighed the same way)" if pair_primary else ""
        if salt_block is None:
            if Decimal(own_paid) >= _SALT_CLOSE_SHARE * standard:
                salt_comparison = ItemizingComparison(
                    verdict="not_estimated", state_local_tax_paid=own_paid, limit=None, deductible=None,
                    standard_deduction=standard, collect=list(_ITEMS_TO_COLLECT),
                    message=(
                        f"Compare itemizing with the standard deduction — NOT ESTIMATED here: state and local tax "
                        f"of ${own_paid:,} is already known ({source}){whose}, but the {year} knowledge pack "
                        f"carries no limit for that deduction (tax.salt_cap), so it was not weighed against the "
                        f"${standard:,} standard deduction this estimate uses. Read the limit on that year's "
                        f"Schedule A (the state and local taxes line) first; the what_would_change_it list names "
                        f"what else to collect."
                    ),
                )
        else:
            cases = {s: _salt_case(s) for s in priced}
            for s, case in cases.items():
                itemized = _reading(_priced_with(case[0], s))   # an equal one too: what Schedule 3-A may hold back can differ
                if itemized != outcomes[s].bottom:
                    salt_alternatives[s] = itemized
            by_the_form = ""
            if married and "head_of_household" in cases:
                whole = _salt_case("head_of_household", printed=True)
                if whole[3] > cases["head_of_household"][3]:
                    figure = _reading(_priced_with(whole[0], "head_of_household"))
                    if figure != salt_alternatives.get("head_of_household", outcomes["head_of_household"].bottom):
                        by_the_form = (
                            f" As head of household you are still married and file without your spouse, so half of the year's "
                            f"limit counts (IRC 164(b)(6)). Schedule A has the half only for the status married filing "
                            f"separately. By its words the limit is ${whole[2]:,}, and with ${whole[3]:,} itemized the "
                            f"head-of-household return comes to {_phrase(figure)}. The range holds that figure too.")
            _, paid, limit, deductible, reduced = cases[primary]
            limited = (
                f"${deductible:,} after the {year} limit of ${limit:,} (Schedule A's state and local taxes line"
                + ("; the limit is reduced because AGI is over the phase-down threshold — AGI stands in for the "
                   "worksheet's modified AGI" if reduced else "") + ")"
            )
            others = {s: v for s, v in salt_alternatives.items() if s != primary}
            others_text = (
                f" Under {', '.join(others)} that tax alone is more than the status's standard deduction, and the "
                f"range holds the figure that itemizes it ({', '.join(_phrase(v) for v in others.values())})."
                if others else ""
            )
            known = f"state and local tax of ${paid:,} is already known ({source}){whose}, {limited}"
            if deductible > standard or primary in salt_alternatives:
                verdict, text = "exceeds_standard", (
                    f"Compare itemizing with the standard deduction — the range includes it: {known}, and that "
                    f"alone is MORE than the ${standard:,} standard deduction the point uses. "
                    + (f"Itemizing it alone gives {_phrase(salt_alternatives[primary])} — the point stays on the "
                       f"standard deduction until you pass itemized_deductions."
                       if primary in salt_alternatives else "Itemizing it alone does not move this bottom line.")
                    + others_text + by_the_form
                    + " Other Schedule A items only add to it: the what_would_change_it list names what to collect."
                )
            elif Decimal(deductible) >= _SALT_CLOSE_SHARE * standard:
                verdict, text = "close", (
                    f"Compare itemizing with the standard deduction before settling it: {known} — "
                    f"${standard - deductible:,} short of the ${standard:,} standard deduction the point uses, so "
                    f"the point is unchanged.{others_text}{by_the_form} The what_would_change_it list names what could close "
                    f"the gap."
                )
            else:
                verdict, text = "below", (
                    f"Compare itemizing with the standard deduction{' under the other status' if others else ''}: {known}, well "
                    f"under the ${standard:,} standard deduction the point uses.{others_text}{by_the_form} The what_would_change_it "
                    f"list names what else to collect."
                )
            if verdict != "below" or others or by_the_form:
                salt_comparison = ItemizingComparison(
                    verdict=verdict, state_local_tax_paid=paid, limit=limit, deductible=deductible,
                    standard_deduction=standard, itemized_bottom_line=salt_alternatives.get(primary),
                    other_statuses=others, collect=list(_ITEMS_TO_COLLECT), message=text,
                )
    # What the profile leaves open about the filer (filer_facts): every candidate also with all of it answered the other way.
    @cache
    def _with_facts(s: str, facts: FilerFacts) -> BottomLineResult:
        """Status ``s`` at its point on other facts about you."""
        return _point_outcome(s, record=False, facts=facts)

    filer_open = False
    for s in priced:
        for facts in view.ends(s, outcomes[s]):
            filer_open |= _reading(_with_facts(s, facts)) != outcomes[s].bottom
    low, high = min(r.low for r in figures), max(r.high for r in figures)
    # The choice of an earlier joint return taken as going on: the range holds the estimate for the case that it ended.
    ended: RefundEstimate | None = None
    if state.goes_on is not None:
        ended = estimate_refund(profile.model_copy(update={"residency_facts": (profile.residency_facts or ResidencyFacts()).model_copy(
            update={"section_6013_election": Answer(value=False, provenance=Provenance.computed())})}),
            year, entered, knowledge_dir=knowledge_dir, today=today)
        low, high = min(low, ended.low), max(high, ended.high)
    # A stepchild released by Form 8332, and nobody recorded whether a parent comes first: the range holds both cases.
    nobody_first: RefundEstimate | None = None
    away = estimate_child_elsewhere.open_children(profile, year)
    if stepchildren := estimate_stepparent.open_places(profile, year):
        alone = estimate_child_elsewhere.as_nobody(profile, away) if away else profile
        nobody_first = estimate_refund(estimate_stepparent.as_nobody_first(alone, stepchildren), year, entered,
                                       knowledge_dir=knowledge_dir, today=today)
        separate = _married_for_year(profile, year) and opens_head(profile, year) is False
        for other in (nobody_first, *(estimate_refund(unsaid, year, entered, knowledge_dir=knowledge_dir, today=today)
                                      for unsaid in estimate_stepparent.without_the_status(alone, separate=separate))):
            filer_open |= not low <= other.low <= other.high <= high
            low, high = min(low, other.low), max(high, other.high)
    # A stepchild or a foster child who lived elsewhere, and not every test of a qualifying relative is recorded: the same.
    as_relatives: RefundEstimate | None = None
    if away:
        as_relatives = estimate_refund(estimate_child_elsewhere.as_relatives(profile, away), year, entered,
                                       knowledge_dir=knowledge_dir, today=today)
        filer_open |= not low <= as_relatives.low <= as_relatives.high <= high
        low, high = min(low, as_relatives.low), max(high, as_relatives.high)
    # A stepchild who counts for nothing on a separate return because the spouse is taken to be the parent: the same.
    without_a_parent: RefundEstimate | None = None
    if through_the_spouse := estimate_child_elsewhere.spouses_children(profile, year):
        without_a_parent = estimate_refund(estimate_child_elsewhere.as_no_child_of_the_spouse(profile, through_the_spouse), year, entered,
                                           knowledge_dir=knowledge_dir, today=today)
        filer_open |= not low <= without_a_parent.low <= without_a_parent.high <= high
        low, high = min(low, without_a_parent.low), max(high, without_a_parent.high)
    public_benefit_bracketed = any(r.public_benefit_open or r.public_benefit_possible for r in figures)
    # A fact that nobody recorded: of a nonresident's return (estimate_nra) or of any other (_OPEN_FACTS).
    facts_bracketed = filer_open or any(r.low < r.bottom - r.public_benefit_open or r.high > r.bottom + r.public_benefit_possible
                          for r in figures)

    comparison = _build_comparison(priced)
    roadmap = _build_roadmap(
        profile, year, residency_result, kind=state.kind,
        income=income if spouse_split else income.model_copy(update={"spouse": None}),
        lines=outcomes[primary].lines, itemizing=salt_comparison, eic_child=view.facts(primary).has_child(year),
        knowledge_dir=knowledge_dir,
    )

    # De-duplicate citations by (source, url).
    seen, unique_citations = set(), []
    for c in citations:
        key = (c.source, c.url)
        if key not in seen:
            seen.add(key)
            unique_citations.append(c)

    # The dependents on your Form 1040-NR, at the point or as the other reading of a residency that is not settled.
    nra_figure = nonresident or "nonresident" in other_readings
    spouse_claims = nra_figure and spouse_split and _spouse_claims(True, spouse_nonresident)
    nra_with_dependents = nra_figure and any(d.age is None or d.age >= 0 for d in deps)
    dependents_other_way: BottomLineResult | None = None   # this estimate with the open credits, or without the counted
    if nra_with_dependents and nonresident and not spouse_claims and nra_dependents.answer != "no":
        opened = nra_dependents.answer == "open"
        dependents_other_way = _point_outcome(
            primary, record=opened,
            self_reading=nonresident_readings(profile, year, 0, income, knowledge_dir)[0]._replace(dependents=opened))

    # Everything the candidates' compositions mention, for conditional disclosures
    # (the MFS low end can trigger a line the headline status does not).
    labels = " ".join(line.label for r in (*outcomes.values(), *([dependents_other_way] if dependents_other_way else []))
                      for line in (*r.lines, *(r.spouse_lines if spouse_claims else [])))

    assumptions: list[str] = []
    missing_blocks: list[MissingBlock] = []
    # JF5b: a residency reading (a flip, a CONTRADICTION, an unsettled spouse) keeps a range of its
    # own, so confirming the status alone does not collapse it.
    residency_bracketed = any(v is not None for v in (
        resident_reading, spouse_flip_alternative, spouse_nra_alternative, hoh_alternative, dual_resident_reading,
        spouse_resident_alternative, spouse_dual_alternative, departure, *other_readings.values()))
    # JF5b part 3a: so does a reading of the §6013 NIIT default (its own note names it).
    niit_bracketed = any(v != outcomes[s].bottom for s, v in niit_alternatives)
    kept = " and ".join(part for part, on in (
        ("the residency reading named in these notes", residency_bracketed),
        ("the NIIT default under the §6013 election (its note)", niit_bracketed),
        ("the Schedule 3-A federal public benefit (its note)", public_benefit_bracketed),
        ("the itemizing comparison (its note)", bool(salt_alternatives)),
        ("the open facts named in these notes", facts_bracketed),
    ) if on)
    unmarried_note = (
        "No marital status is recorded (household.marital_status): this is the result of an unmarried person."
        if status_assumed and _marital(profile) is None and income.spouse is None else None)
    if status_assumed and len(statuses) > 1:
        assumptions.append(
            f"Filing status not confirmed — showing the range across {', '.join(statuses)}. "
            + (f"Confirming your status narrows it; {kept} may keep a range of its own."
               if kept else "Confirm your status to get a single number.")
        )
    elif status_assumed:
        assumptions.append(f"Filing status: {primary}, not confirmed"
                           + ("" if unmarried_note else ", the only one that fits what is recorded")
                           + (f"; {kept} may keep a range of its own." if kept else "."))
    elif state.joint_blocked:
        assumptions.append(
            f"Filing status: {primary} — priced in place of the confirmed married_filing_jointly, which these "
            "facts rule out (see the first note)."
        )
    else:
        assumptions.append(f"Filing status: {primary}.")
    citizen_note: str | None = None
    if residency_result is None and not election and tp_us_for_year is None and not tp_gated_unknown:
        # Nobody said who files: the figure is that of a citizen or resident.
        abroad = _reading(_outcome(other_status, self_nra=True, self_dual=False, record=False))
        citizen_note = (
            "Whether you are a U.S. citizen or resident is not recorded (identity.us_person). This is the result of a citizen or "
            "resident." + (f" A nonresident files Form 1040-NR: the estimate then comes to {_phrase(abroad)}." if abroad != point
                           else ""))
        assumptions.append(citizen_note)
    widowed_note = _widowed_note(
        profile, year, priced, by_choice=election or election_candidate or spouse_direction is not None,
        split=spouse_split)
    # The choice of a joint return with a nonresident spouse is declined, and nobody recorded that there is one.
    declined_note: str | None = None
    spouse = profile.household.spouse if profile.household is not None else None
    if (married and state.declined and primary == _MFJ and not state.nonresident_in_couple
            and (spouse is None or spouse.us_person is None) and _spouse_own_classification(profile, year) is None):
        foreign = (spouse or Spouse()).model_copy(update={"us_person": Answer(value=False, provenance=Provenance.computed())})
        other = estimate_refund(profile.model_copy(update={"household": profile.household.model_copy(update={"spouse": foreign})}),
                                year, entered, knowledge_dir=knowledge_dir, today=today)
        declined_note = (
            "You recorded that you do not choose a joint return with a nonresident alien spouse (residency_facts.section_6013_election: "
            "no). Whether your spouse was one is not recorded (household.spouse.us_person), and this estimate takes it that they were a "
            "U.S. citizen or resident. If your spouse was a nonresident alien at any time in the year, there is no joint return without "
            f"that choice (IRC 6013(a)(1)): the estimate then comes to {_phrase(other.point)} as {other.filing_status_used.replace('_', ' ')}.")
    # A married filer who can be head of household, and has recorded no status (then it is in the range) or a separate return.
    head_note: str | None = None
    if married and not nonresident and not dual and _can_be_head(profile, year, hoh_spouse_nra):
        if _confirmed_status(profile) == _MFS:
            head_note = _head_note(year, hoh_spouse_nra, _point_outcome("head_of_household", record=False))
        elif _confirmed_status(profile) is None and not hoh_spouse_nra and "head_of_household" in priced:
            head_note = _head_note(year, False, priced["head_of_household"])
    if single_apart and _confirmed_status(profile) != "single":
        apart = priced["single"] if "single" in priced else _point_outcome("single", record=False)
        if apart.bottom != point or primary == "single":
            head_note = _single_apart_note(year, apart, counted=primary == "single")
    conflict_note: str | None = None
    conflict = None if state.joint_blocked or primary != _confirmed_status(profile) or (
        primary == "single" and (nonresident or dual) and single_while_married(profile, year, split_year=dual)) else _status_conflict(profile, year)
    if conflict is not None:
        open_status = profile.model_copy(update={"household": profile.household.model_copy(update={"filing_status": None})})
        fitting, _ = _candidate_statuses(
            open_status, classification, year, no_joint=state.no_joint,
            nra_spouse_hoh=_spouse_nra_direction(profile, year) is not None,
            spouse_read_nra=spouse_settled_nra or spouse_nra_assumed, own_open=own_open)
        conflict_note = _conflict_note(primary, conflict, year, {
            s: _point_outcome(s, record=False) for s in fitting
            if s != primary and (s != _MFJ or _married_for_year(profile, year))})
    contradicted = _confirmed_status(profile) is None and not nonresident and not dual and _head_contradicted(profile, year)
    if contradicted:
        conflict_note = _head_contradicted_note(year, primary, priced.get("head_of_household"))
    assumptions[:0] = [conflict_note] * (conflict_note is not None)
    assumptions.extend(note for note in (unmarried_note, widowed_note, declined_note, head_note) if note is not None)
    # Pay without a word on the tax that was taken from it is no pay without withholding.
    untold = [whose for whose, snap in (("your", income), ("your spouse's", income.spouse if spouse_split else None))
              if snap is not None and _withholding_missing(snap)]
    no_withholding = (
        f"The federal income tax withheld from {' and '.join(untold)} pay is not recorded, or not for every job (W-2 box 2). This "
        "is the result without it: every dollar that was withheld makes it a dollar better. Enter it (federal_withholding, or "
        "box2 of every form in w2s), 0 if there was none." if untold else None)
    if no_withholding is not None:
        assumptions.append(no_withholding)
    if income.itemized_deductions is None and not nonresident and not dual:
        # A dual-status point takes none (Pub 519 ch. 6 — the dual-status caveat says so).
        counted = [what for what, on in (("age 65 or older", "age_65_counted" in notes), ("blindness", "blind_counted" in notes)) if on]
        assumptions.append(
            "Standard deduction assumed (no itemizing"
            + (f", with the additional amount for {' and for '.join(counted)}" if counted else "")
            + (", no additional amount for blindness" if "blindness" not in counted else "") + ").")
    elif not nonresident and not dual:
        used = next(line for line in composition if line.slot == "deduction")
        if used.label.startswith("Less: standard deduction") and 0 < income.itemized_deductions <= -used.amount:
            assumptions.append(f"This estimate takes the standard deduction of ${-used.amount:,}, because it is not less than the "
                               f"itemized deductions of ${income.itemized_deductions:,} you entered.")
        assumptions.extend(view.blind_note(primary, outcomes[primary], partial(_with_facts, primary), _phrase))
    if married and (head := outcomes.get("head_of_household")) is not None and any(
            ln.slot == "deduction" and ln.label.startswith("Less: itemized deductions") and ln.amount for ln in head.lines):
        block = getattr(load_knowledge("federal", year, base_dir=knowledge_dir).tax, "salt_cap", None)
        limits = [_salt_limit(block, next(ln.amount for ln in head.lines if ln.slot == "agi"), s)[0] for s in (
            _MFS, "head_of_household")] if isinstance(block, dict) else []
        assumptions.append(
            "The itemized deductions you entered are used as they are. As head of household you are still married and file without "
            "your spouse, so two limits are half of what other heads of household have, also if you lived apart: state and local "
            "taxes" + (f" (${limits[0]:,} for {year})" if limits else "") + " and interest on a mortgage (on a debt of up to "
            "$375,000; $500,000 if it is from before December 16, 2017), IRC 164(b)(6) and 163(h)(3)(B) and (F). The words of "
            "Schedule A and Publication 936 have the half only for married filing separately"
            + (f", and ${limits[1]:,} for you" if limits else "") + ". If you counted more than the half, enter a lower total.")
    range_notes: list[str] = []   # the sentences on open facts, which the list of changes repeats
    for s in dict.fromkeys([primary, *([_MFJ] if _MFJ in priced else [])]):
        about = view.notes(s, outcomes[s], partial(_with_facts, s), _phrase)
        assumptions.extend(about)
        range_notes.extend(filter(view.opens, about))
    if nobody_first is not None and {nobody_first.low, nobody_first.point, nobody_first.high} != {point}:
        first = nobody_first.point if nobody_first.point != point else nobody_first.high
        assumptions.append(estimate_stepparent.note(len(stepchildren), year, _phrase(first) + (
            f" as {nobody_first.filing_status_used.replace('_', ' ')}" if first == nobody_first.point else "")))
        range_notes.append(assumptions[-1])
    if as_relatives is not None and as_relatives.point != point:
        assumptions.append(estimate_child_elsewhere.open_note(list(away.values()), year, _phrase(as_relatives.point)))
        range_notes.append(assumptions[-1])
    if without_a_parent is not None and without_a_parent.point != point:
        assumptions.append(estimate_child_elsewhere.spouse_note(len(through_the_spouse), _phrase(without_a_parent.point)))
        range_notes.append(assumptions[-1])
    if salt_comparison is not None:
        assumptions.append(salt_comparison.message)   # JW2a: never a silent standard deduction beside known state tax
        if salt_comparison.verdict == "not_estimated":
            missing_blocks.append(MissingBlock(
                block="tax.salt_cap", item="the itemizing comparison from the state and local tax already known",
                direction="understates_refund",
            ))
    # Up to the limit without Form 1116 the credit is an open fact of the range (_OPEN_FACTS); here is what is not in it.
    foreign_tax_note: str | None = None
    foreign_tax = _foreign_tax_paid(income if spouse_split else income.model_copy(update={"spouse": None}))
    foreign_tax_priced = any("foreign_tax" in r.open_facts for r in outcomes.values())
    if foreign_tax and not foreign_tax_priced and "foreign_tax_small" in notes and "foreign_tax_over" not in notes:
        assumptions.append(
            f"The ${foreign_tax:,} of foreign tax that you entered does not change this result: the foreign tax credit only "
            f"lowers the tax, and here there is no tax left that it could lower.")
    elif foreign_tax and (not foreign_tax_priced or "foreign_tax_over" in notes and spouse_split and primary != _MFJ):
        foreign_tax_note = (
            f"NOT ESTIMATED — the foreign tax credit: ${foreign_tax:,} of foreign tax was given "
            f"(foreign_tax_paid) and no credit for it is in this estimate, so the refund is understated (or the "
            f"amount owed overstated) by up to that amount — the credit is claimed on Schedule 3 (Form 1040), "
            f"with Form 1116{'' if 'foreign_tax_over' in notes else ' unless the exception in the Form 1040 instructions applies'}."
        )
        assumptions.append(foreign_tax_note)
    salt_not_deducted: str | None = None
    if salt_unused and (nonresident or dual):
        salt_not_deducted = (
            f"State and local tax of ${salt_paid_all:,} is recorded (W-2 box 17 / other_state_local_taxes) but is "
            f"NOT deducted in this estimate: this return has no standard deduction and takes only "
            f"itemized_deductions, which was not given. Total the itemized deductions and pass that figure."
        )
        assumptions.append(salt_not_deducted)
    # The nonresident-income disclosures name only amounts that sit on a NONRESIDENT's
    # return (P-018): the primary's when the primary classifies nonresident, and the
    # spouse's SEPARATE (MFS) return when the spouse's OWN facts classify nonresident —
    # in either direction, since each return follows its own payee. spouse_split also
    # requires a confirmed marriage, so an ignored spouse snapshot never inflates a
    # disclosed amount.
    # The spouse's separate return inside a head-of-household figure on the nonresident-spouse
    # route runs on Form 1040-NR rules too, so its amounts are disclosed alike (P-013 rule (c)).
    spouse_hoh_nra_return = (
        spouse_split and "head_of_household" in statuses and hoh_spouse_nra and not election and not spouse_dual_point)
    spouse_nra_return = (spouse_nonresident and spouse_mfs_return) or spouse_hoh_nra_return
    method = mfs_method.get("method")
    # The deduction on a Form 1040-NR: itemized only, but for a student from India.
    india_notes: list[str] = []
    by_treaty: set[int] = set()
    for person, snap in [(0, income)] * nonresident + [(1, income.spouse)] * spouse_nra_return:
        india = student_from_india(profile, year, person)
        whole = standard_deduction(_MFS if person else primary, year, knowledge_dir=knowledge_dir).amount
        who, other = ("your spouse", "the other spouse") if person else ("you", "a spouse")
        treaty = "(tax treaty with India, Art. 21(2); Pub. 519, chapter 5)"
        if india is not False and snap.itemized_deductions == whole:
            by_treaty.add(person)
            assumptions.append(
                f"This estimate takes the standard deduction of ${whole:,} for {who}. Of all nonresidents only a student or business "
                f"apprentice from India may take it {treaty}, and not when {other} itemizes on a separate return.")
            continue
        if not person:
            forgone = (
                " (on the married-filing-separately figure the couple's deduction method claims none of them — see "
                "the married-filing-separately deduction note)"
                if method == "standard" and (income.itemized_deductions or 0) > 0
                else ""
            )
            assumptions.append(
                f"Nonresident aliens cannot take the standard deduction: Form 1040-NR line "
                f"{form_line(year, 'f1040nr.itemized', base_dir=knowledge_dir)} is "
                f"ITEMIZED-only (typically state/local income tax withheld), so this estimate used "
                f"${income.itemized_deductions or 0:,} of itemized deductions{forgone}."
            )
        if india is False:
            continue
        taken = nonresident_readings(profile, year, person, snap, knowledge_dir)[0]._replace(standard_taken=True)
        with_it = _point_outcome(primary, record=False, **{("self_reading", "spouse_reading")[person]: taken}).bottom
        if with_it != point:
            india_notes.append(
                f"Exception: a student or business apprentice from India may take the standard deduction of ${whole:,} {treaty}, "
                f"unless {other} itemizes on a separate return. If {'your spouse is' if person else 'you are'} one, this estimate "
                f"comes to {_phrase(with_it)}. The range holds that figure. To count it, enter {whole} as "
                f"{'income.spouse.' * person}itemized_deductions. It is for somebody who was a resident of India just before coming "
                "here to study. Whether work on OPT after the degree still counts is settled neither by the treaty nor by the IRS "
                "publications."
                + ("" if india else " The profile has no place for your spouse's country." if person else
                   " Your citizenship is not recorded (identity.citizenship_country)."))
    assumptions.extend(india_notes)
    if nra_with_dependents:
        other_way = dependents_other_way.bottom if dependents_other_way is not None else point
        dependents_text = dependents_note(
            profile, year, nra_dependents, spouse_claims=spouse_claims,
            other_way=_phrase(other_way) if other_way != point else None,
            spouse_may_claim=(married and not spouse_split and spouse_direction is None
                              and profile.household.spouse is not None),
        )
        if dependents_text is not None:
            assumptions.append(dependents_text)
    # The notes on the dependents' dates of birth and SSNs speak only where some figure here can count them.
    deps_shown = deps if (
        not nonresident or nra_dependents.answer != "no" or spouse_claims or election_candidate
        or resident_reading is not None) else []
    if _section_6013_recorded(profile) and not election and not state.precondition_unmet:
        assumptions.append(
            "residency_facts.section_6013_election is recorded, but it was NOT applied: "
            f"{_election_not_applied_reason(profile, year, unavailable=state.unavailable)}. Residency follows the "
            "visa timeline and day counts."
        )
    if method is not None:
        assumptions.append(_mfs_deduction_method_note(
            method, income.model_copy(update={"spouse": None}), income.spouse,
            self_nonresident=nonresident, spouse_nonresident=spouse_nonresident, self_dual=dual,
            spouse_dual=spouse_dual_point,
        ))
    if "head_of_household" in outcomes and married:
        assumptions.append(_hoh_pair_note(
            spouse_nra=hoh_spouse_nra, weighed=mfs_method.get("hoh_method") is not None,
            unsettled=spouse_direction == "conditional", alternative=hoh_alternative, snapshot=spouse_split,
            taxpayer_nonresident=classification in ("nonresident", "dual_status_candidate"),
            eitc_child=not _apart_without_eitc(hoh_facts), spouse_dual=spouse_dual_point,
            candidate=nra_hoh_candidate, ask=_residency_ask(profile, year, spouse=True),
            separated=hoh_facts.separated or hoh_facts.apart is True, apart=hoh_facts.apart is True, by_the_form=hoh_by_the_form,
        ))
    if spouse_mfs_return and (nonresident != spouse_nonresident or spouse_dual_point):
        # P-018: the spouse's separate return ran under the spouse's OWN rules — say which (a
        # dual-status spouse's: Pub 519 ch. 6 at the point, JF5b part 3b).
        assumptions.append(_spouse_separate_return_note(
            profile, year, spouse_nonresident=spouse_nonresident, income=income.spouse, deduction_method=method,
            assumed=spouse_nra_assumed, dual_status=spouse_dual_status, dual_point=spouse_dual_point,
            bracketed=spouse_resident_alternative is not None or spouse_nra_alternative is not None, by_treaty=1 in by_treaty,
        ))
    if spouse_dual_point and (spouse_resident_alternative is not None or spouse_nra_alternative is not None):
        # JF5b part 3b: the dual-status spouse's full-year readings, each with the fact it rests on.
        ways = []
        if spouse_resident_alternative is not None:
            elected = not spouse_ask and _prior_year_form(profile, year) == "1040_with_6013_election"
            ways.append(
                "Under RESIDENT rules (Form 1040: the standard deduction, the regular and preferential rates, deposit "
                f"interest taxed in full) married-filing-separately would then total "
                f"{_signed_dollars(spouse_resident_alternative)} (+ refund / - owed): right if "
                + (f"the election on your {year - 1} joint return still applies for {year} (see the note on that return)."
                   if elected else
                   f"your spouse was a U.S. resident during any part of {year - 1} (Pub 519 ch. 1: \"you will be "
                   "considered a U.S. resident at the beginning of the current year\").")
                + (f" Record {spouse_ask} to settle it." if spouse_ask else ""))
        if spouse_nra_alternative is not None:
            ways.append(
                "Under NONRESIDENT rules (Form 1040-NR: no standard deduction, flat rates on investment income, bank "
                f"interest free under IRC 871(i)(2)(A)) it would then total {_signed_dollars(spouse_nra_alternative)}: right if "
                + (f"your spouse was here on too few days. Record {_residency_ask(profile, year, spouse=True)} to settle it."
                   if _open_residencies(profile, year, spouse=True) else
                   "too few of the "
                   "spouse's days fall outside the F, J, M or Q status, which a total for the whole year cannot show. "
                   "Count the days outside that status from the travel history and record that count instead."))
        assumptions.append(
            "The spouse's own facts show a DUAL-STATUS year, so the point prices the spouse's separate return under "
            "Pub 519 ch. 6's restrictions (see the spouse's separate-return note), and the range ALSO prices it for "
            "the whole year. " + " ".join(ways)
        )
    elif spouse_nra_alternative is not None:
        if spouse_nra_assumed:
            reading = (
                "NONRESIDENT rules (Form 1040-NR) for the point estimate — the reading the recorded decline rests "
                "on, since a joint return is ruled out only when a spouse is a nonresident alien — and the range "
                "ALSO prices it under RESIDENT rules (Form 1040: the standard deduction, the regular and "
                "preferential rates, deposit interest taxed"
                + (" except the part recorded as received before the residency starting date" if spouse_period_rule
                   else "") + ")"
            )
        else:
            reading = (
                "RESIDENT rules for the point estimate — never by borrowing your classification — and the range "
                "ALSO prices it under NONRESIDENT rules (Form 1040-NR: no standard deduction, flat rates on investment "
                "income, the "
                + ("IRC 871(i)(2)(A) exclusion only for the deposit interest recorded as received before the residency "
                   "starting date" if spouse_period_rule else "IRC 871(i)(2)(A) deposit-interest exclusion") + ")"
            )
        assumptions.append(
            "The spouse's own residency is not settled (no visa timeline and day counts that classify them, or a "
            f"dual-status year), so the spouse's separate return was computed under {reading}: "
            "married-filing-separately would then total "
            f"{'+' if spouse_nra_alternative >= 0 else '-'}${abs(spouse_nra_alternative):,} (+ refund / - owed)"
            + (f", or {_signed_dollars(spouse_dual_alternative)} with a dual-status year of your spouse"
               if spouse_dual_alternative is not None else "")
            + f". Record {_residency_ask(profile, year, spouse=True)} to settle it."
        )
    # Every Form 1040-NR in the range, as the other reading of a residency that is not settled too: (person, amounts).
    nra_people = ([(0, income)] if nra_figure else []) + (
        [(1, income.spouse)] if spouse_nra_return or (spouse_nra_alternative is not None and not spouse_dual_point) else [])
    on_1040nr = (nonresident, spouse_nra_return)   # at the point, not only in another reading of the range
    for person, snap in nra_people:
        about = investment_notes(profile, year, person, snap, knowledge_dir, counted=on_1040nr[person])
        assumptions.extend(about)
        range_notes.extend(note for note in about if "high end" in note)
    assumptions.extend(self_employment_notes(
        own_residency, nonresidents, [income, *([income.spouse] if spouse_split else [])],
        on_1040nr={person for person, _ in nra_people}, election=election, joint=_MFJ in statuses))
    # N-8 / P-013: the §871(i)(2)(A) exclusion is MODELED, and each disclosure names
    # the amount it applies to — never a generic "may OVERTAX". The EXCLUDED amounts
    # come from the returns _bottom_line actually excluded them on: a nonresident's
    # non-joint return (the MFJ gate taxes it — a nonresident is on a joint return only
    # through the election), and the spouse's separate return when the spouse's own
    # facts classify nonresident. Deriving them from the flag alone once told a
    # nonresident on a contradictory joint status the interest was excluded while the
    # joint figure taxed it (P-013 rule (c): the text must match the number).
    primary_excludes = nonresident and any(s != _MFJ for s in statuses)
    # A dual-status spouse's separate return excludes only the nonresident-period subset, on
    # any reading (JF5b.3): its own note below (_dual_deposit_note), never this one.
    spouse_excludes = spouse_nra_return and not spouse_period_rule
    excluded_snapshots = ([income] if primary_excludes else []) + ([income.spouse] if spouse_excludes else [])
    deposit_total = sum(snap.bank_deposit_interest for snap in excluded_snapshots)
    # A JOINT return taxes BOTH spouses' interest whatever either one's residency, and so
    # does every return under the election; those disclosures name the household amounts.
    joint_snapshots = [income] + ([income.spouse] if spouse_split else [])
    joint_deposit = sum(snap.bank_deposit_interest for snap in joint_snapshots)
    joint_uncharacterized = sum(snap.interest - snap.bank_deposit_interest for snap in joint_snapshots)
    # (election_figures, above: the ELECTION posture.) Its figures tax the interest whatever
    # its character — and so does every joint figure of a nonresident: the MFJ gate taxes the interest there
    # too, even on a contradictory profile the election was not read into.
    joint_posture = election_figures or (nonresident and _MFJ in statuses)
    recorded_election = election and not election_implied and state.goes_on is None
    if deposit_total > 0:
        where = (
            ""
            if primary_excludes
            else " on the spouse's separate (married-filing-separately) return — the spouse's own facts classify "
            "them as a nonresident alien"
            if not spouse_nra_assumed
            else " on the spouse's separate return — priced as a nonresident alien's, the reading the recorded "
            "decline rests on (the spouse's residency is not on file)"
        )
        assumptions.append(
            f"US bank-deposit interest of ${deposit_total:,} was EXCLUDED from income{where}: IRC 871(i)(1) "
            f"imposes no 30% tax on 871(i)(2)(A) 'interest on deposits, if such interest is not "
            f"effectively connected with the conduct of a trade or business within the United States' "
            f"('deposits' per 871(i)(3): deposits with persons carrying on the banking business, "
            f"deposits or withdrawable accounts with savings institutions, and amounts held by an "
            f"insurance company under an agreement to pay interest); Pub 519 ch. 3 (Exclusions From "
            f"Gross Income — Interest Income) excludes it from gross income, and the Instructions for "
            f"Form 1040-NR (Exception 3 under line "
            f"{form_line(year, 'f1040nr.taxable_interest', base_dir=knowledge_dir)}) say not to report it "
            f"there. The exclusion is "
            f"conditioned on the CHARACTER you entered — confirm the payer is a bank, savings "
            f"institution or insurance company and the account is not part of a US trade or business. "
            f"It ENDS if a §6013(g)/(h) election treats you as a resident (the election, not the "
            f"marriage, makes the interest taxable)."
        )
    spouse_deposit_taxed = (
        income.spouse.bank_deposit_interest
        if spouse_mfs_return and not spouse_nonresident and not election and not spouse_period_rule
        and (nonresident or spouse_direction is not None)
        else 0
    )
    if spouse_deposit_taxed > 0:
        assumptions.append(
            f"On the spouse's separate return the spouse's ${spouse_deposit_taxed:,} of "
            f"bank_deposit_interest was NOT excluded: the IRC 871(i)(2)(A) exclusion belongs to a "
            f"NONRESIDENT payee, and the spouse's own facts do not classify them as a nonresident "
            f"alien (a US citizen or resident spouse is taxed on it on their Form 1040). If the "
            f"spouse is a nonresident, record {_residency_ask(profile, year, spouse=True)} and rerun."
        )
    if joint_posture and joint_deposit > 0:
        lead = (
            f"Under the §6013(g)/(h) election recorded on this profile the ${joint_deposit:,} of "
            f"bank_deposit_interest was NOT excluded on any figure here — joint or separate alike: under the "
            f"election"
            if recorded_election
            else f"On the joint-return figure the ${joint_deposit:,} of bank_deposit_interest was NOT "
            f"excluded: a nonresident alien is on a joint return only through the §6013(g)/(h) election, "
            f"under which"
        )
        quote = residency.section_6013_effect_quote(state.kind)
        assumptions.append(
            f"{lead} {quote} — so the IRC 871(i)(2)(A) exclusion does not apply and the interest is taxed. It is "
            f"the ELECTION, not the marriage, that ends the exclusion: married filing separately on Form 1040-NR "
            f"WITHOUT the election keeps it."
        )
    # Under the election the character of the interest no longer matters: telling the
    # filer 871(i)(2)(A) "excludes it — rerun" about an ELECTION figure would contradict
    # the disclosure above (P-013 rule (c)); that note speaks only for a nonresident's
    # own non-election return.
    if joint_posture and joint_uncharacterized > 0:
        figure = "every figure here (joint or separate)" if recorded_election else "the joint-return figure"
        assumptions.append(
            f"${joint_uncharacterized:,} of interest was entered without deposit character and was "
            f"taxed on {figure}. Under the §6013(g)/(h) election both spouses are treated "
            f"as residents for the entire tax year (Pub 519 ch. 1), so that interest is taxable whatever "
            f"its character — the IRC 871(i)(2)(A) deposit-interest exclusion and the Form 1040-NR "
            f"Schedule NEC treatment do not apply under the election."
        )
    declared_non_us_person = _us_person_for_year(profile, year) is False   # JR1 review (TR-2): per year
    if not nonresident and not dual and declared_non_us_person and classification != "resident":
        # P-013 rule (b)'s "taxed and SAID to be" shape for the primary: a filer who
        # DECLARES they are not a US person but whose residency is not established (no
        # visa timeline/day counts that classify it) is taxed on a characterized amount,
        # and the note says why instead of leaving the field silently inert. A dual-status
        # year has its own note (JF5b.3, below — for us_person False or unanswered alike).
        # A resident (or a profile with no identity facts) keeps the resident control: the
        # field changes nothing and says nothing.
        # The spouse's separate return has its own note when it runs on its own rules.
        entered_deposit = income.bank_deposit_interest + (
            income.spouse.bank_deposit_interest
            if spouse_split and not (spouse_nra_return or spouse_period_rule) else 0
        )
        if entered_deposit > 0:
            assumptions.append(
                f"${entered_deposit:,} of bank_deposit_interest was taxed as ordinary interest: the IRC "
                f"871(i)(2)(A) deposit-interest exclusion applies to a NONRESIDENT alien (in a dual-status year, "
                f"to the part received before the residency starting date — bank_deposit_interest_nonresident_period), "
                f"and this profile's residency is not established (record {_residency_ask(profile, year)})."
            )
    # JF5b.3 (P-013, P-018): a dual-status payee's deposit interest splits at the residency
    # starting date (Treas. Reg. 1.871-13(a)(1)) — the note names the dollars excluded and
    # taxed, or, with no split recorded, the amount taxed in full and what to record. It
    # fires for any dual-status filer, us_person False or unanswered, and for the spouse's
    # separate return when the SPOUSE's own year is dual-status.
    if dual:
        note = _dual_deposit_note(
            income.model_copy(update={"spouse": None}) if spouse_split else income, whose="",
            in_range=dual_resident_reading is not None,
        )
        if note is not None:
            assumptions.append(note)
        if income.dividends:
            before = dividends_before_arrival(profile, year, knowledge_dir)
            assumptions.append(split_year_dividends_note(
                profile, income.dividends, before,
                _phrase(_point_outcome(primary, record=False, self_reading=before).bottom), knowledge_dir))
    spouse_return_priced = spouse_split and (_MFS in statuses or "head_of_household" in statuses)
    if spouse_period_rule and spouse_return_priced:
        note = _dual_deposit_note(
            income.spouse, whose="On the spouse's separate return (the spouse's own facts show a dual-status year), ",
            in_range=spouse_resident_alternative is not None, joint_taxes=_MFJ in statuses,
        )
        if note is not None:
            assumptions.append(note)
    treaty_amount = income.treaty_exempt_income + (
        income.spouse.treaty_exempt_income if income.spouse is not None else 0
    )
    if treaty_amount > 0:
        declared_us_person = _us_person_for_year(profile, year) is True   # JR1 review (TR-2): per year
        assumptions.extend(exempt_pay_notes(income, *([income.spouse] if income.spouse is not None else [])))
        assumptions.append(
            f"Treaty-exempt income (${treaty_amount:,}) was taken exactly as supplied: this engine does NOT "
            f"validate treaty eligibility — the treaty country, article, dollar cap, saving-clause analysis, and "
            f"time limits are the agent's confirmed judgment (trust-the-agent semantics, like "
            f"itemized_deductions); confirm the article against the treaty text via get_sources before filing. "
            + _treaty_reporting_text(year, classification, declared_us_person, knowledge_dir)
            + " STATE conformity varies — some states re-tax federally treaty-exempt income; "
            "state_scope shows your state's treatment."
        )
        # Phase G cross-check: when the profile carries a citizenship country with a
        # shipped treaty pack, sanity-check the entered amount against that country's
        # student-wage rule. Advisory only — never a hard block (scholarship and
        # payments-from-abroad components are separately exempt without the wage limit).
        treaty_country = country_name(profile)
        if treaty_country is not None:
            total_wages = income.wages + (income.spouse.wages if income.spouse is not None else 0)
            cross_check = teachers_exemption_note(profile, year, treaty_amount, knowledge_dir) or _treaty_cross_check(
                treaty_country, treaty_amount, year, knowledge_dir, total_wages=total_wages
            )
            if cross_check is not None:
                assumptions.append(cross_check)
    if "treaty_exclusion_clamped" in notes:
        assumptions.append(
            "The treaty-exempt amount entered exceeds the income in this snapshot, so the exclusion was CLAMPED "
            "— income components never go negative overall here. Check the treaty-exempt amount against the "
            "income actually entered before relying on this estimate."
        )
    if "preferential rates" in labels:
        assumptions.append(
            "Qualified dividends / net capital gain taxed at preferential rates via the Qualified "
            "Dividends and Capital Gain Tax Worksheet (the 25%/28% Schedule D Tax Worksheet cases — "
            "unrecaptured section 1250 gain, collectibles — are not modeled)."
        )
    if income.wages and any(snap.capital_gain_long or snap.capital_gain_short for snap in (income, income.spouse) if snap is not None):
        assumptions.append(
            "The capital gain or loss is taken as you entered it. If you sold stock from an employer, what Form W-2 taxed as pay for "
            "these shares is part of their cost, and box 1e of Form 1099-B often leaves it out (Instructions for Form 8949, column "
            "(e) and code B). Without it the same money is taxed twice.")
    loans = {s: r for s, r in outcomes.items() if any(ln.slot == "student_loan_interest_deduction" for ln in r.lines)}
    if loans:
        assumptions.append(
            "The student loan interest is deducted as interest on a loan that you, or your spouse on a joint return, have to pay "
            "back. Interest that you paid on the loan of a child or another person is not yours to deduct (Pub. "
            "970, chapter 4): enter 0 for it.")
    if "Capital loss (limited" in labels:
        assumptions.append(
            "Net capital losses are deductible only up to $3,000 per year ($1,500 married filing "
            "separately) under IRC 1211(b); the disallowed remainder carries FORWARD indefinitely and "
            "KEEPS its short- or long-term character (IRC 1212(b)(1)). This snapshot clamps the "
            "deduction and tracks NO carryover, in either direction: a prior-year carryover coming in "
            "is not applied, and this year's excess is not carried out. Run calc op "
            "capital_loss_limitation for the real numbers — it reproduces Schedule D's Capital Loss "
            "Carryover Worksheet, splits the carryover short/long, and shows the trap this snapshot "
            "cannot see, that a LOW taxable income consumes less of the loss than it deducts and so "
            "leaves a LARGER carryover than 'loss minus $3,000'."
        )
    for person, snap in nra_people:
        if snap.social_security_benefits:
            assumptions.append(benefits_note(profile, person, snap.social_security_benefits, counted=on_1040nr[person]))
            range_notes.extend(assumptions[-1:] * ("high end" in assumptions[-1]))
    if "ss_worksheet" in notes:
        assumptions.append(
            "Taxable Social Security is computed with the benefits worksheet using this snapshot's "
            "other income (tax-exempt interest is not tracked — assumed $0; the student-loan-interest "
            "deduction is excluded from the worksheet's modified AGI per Pub 915)."
            + ("" if _MFS not in statuses else
               " The spouses lived apart at all times during the year (household.spouses_lived_apart_all_year), "
               "so a married-filing-separately figure uses the $25,000 base amount (IRC 86(c)(1)(A))."
               if apart_all_year else
               " A married-filing-separately candidate assumes the spouses did NOT live apart at all times "
               "during the year (IRC 86(c)(1)(C): both thresholds $0) — record "
               "household.spouses_lived_apart_all_year if you lived apart all year.")
            + (" Benefits paid while you were a nonresident are taxed apart from this, at a flat 30% of 85% of them unless a "
               "tax treaty says otherwise (Pub. 519, chapter 6). They are not separated here."
               if dual and income.social_security_benefits else "")
        )
    # Disclose a surtax whenever ANY candidate status includes it (the MFS low end can
    # trigger Form 8959 while the MFJ headline does not).
    addmed_note = _addmed_box_note(income if spouse_split else income.model_copy(update={"spouse": None}),
                                   year, knowledge_dir, statuses, primary=primary,
                                   taxed=[s for s, r in outcomes.items()
                                          if any(ln.slot == "additional_medicare_tax" for ln in r.lines)],
                                   box5_open=any("w2_box5" in r.open_facts for r in outcomes.values()),
                                   withheld="additional_medicare_withholding" in {
                                       ln.slot for r in outcomes.values() for ln in r.lines})
    if addmed_note is not None:
        assumptions.append(addmed_note)
    if "addmed_withholding_not_priced" in notes:
        assumptions.append(
            f"NOT ESTIMATED — Additional Medicare Tax withholding: W-2 box 6 was supplied, but the {year} pack "
            "carries no employee Medicare rate (employee_social_security.medicare_rate, or Form 8959's own "
            "tax.additional_medicare_tax.regular_medicare_withholding_rate), so the credit for box 6 "
            f"above the regular 1.45% of box 5 is not in this figure. {_TOO_LOW}"
        )
    if "Form 8960" in labels:
        assumptions.append(
            "Net investment income tax (Form 8960) included: 3.8% of interest + dividends + net capital "
            "gain over the MAGI threshold, with MAGI approximated by AGI. Rents, royalties, and passive "
            "K-1 income are not captured by this snapshot and would increase it."
        )
    if "se_deferrals_standin" in notes:
        assumptions.append(
            "Self-employment tax: the W-2 social security wages (boxes 3 + 7) consume the Social Security wage base before "
            f"self-employment earnings do (Schedule SE line {form_line(year, 'sched_se.ss_wages', base_dir=knowledge_dir)}). These "
            "boxes are not given for every form, so box 1 stood in for them, with the deferrals of box 12 that it leaves out. Enter "
            "boxes 3 and 7 of every form (w2s).")
    elif "se_box1_standin" in notes:
        assumptions.append(
            "Self-employment tax: the W-2 social security wages (boxes 3 + 7) consume the Social Security wage "
            f"base before self-employment earnings do (Schedule SE line {form_line(year, 'sched_se.ss_wages', base_dir=knowledge_dir)}); "
            "box 1 wages stood in for them because ss_wages was not given — boxes 3 and 7 keep the 401(k) "
            "deferrals box 1 leaves out, so enter ss_wages (W-2 boxes 3 + 7)."
        )

    # F2: a legacy caller may still fold 1040-ES payments into federal_withholding. The bottom line is the
    # same, but the estimated-tax safe harbor would count them as ratable withholding — say so.
    # Only W-2 filers: with no box 2 to compare against there is nothing to measure the excess from (a self-employed
    # 1040-ES filer who folds estimates in gets no note). The spouse is checked only when the spouse's amounts are in.
    for who, snap in (("", income), ("the spouse's ", income.spouse if spouse_split else None)):
        if snap is None or not snap.w2s or snap.estimated_payments:
            continue
        excess = snap.federal_withholding - _whole(w.box2 for w in snap.w2s) - sum(
            rd.federal_withholding for rd in snap.retirement_distributions)
        if excess > 0:
            assumptions.append(
                f"{who}federal_withholding exceeds the W-2 box 2 (+ 1099-R box 4) total by ${excess:,}. If that is "
                "Form 1040-ES payments or a prior-year overpayment applied, pass it as estimated_payments: the "
                "bottom line is the same, but the estimated-tax safe harbor counts withholding as paid ratably. "
                "Other withholding (SSA-1099 voluntary, 1099-G box 4, backup withholding, W-2G box 4) belongs in "
                "federal_withholding; then ignore this note."
            )

    # Married-status candidates: worst-case bound vs true two-return split.
    if (
        status_assumed
        and {_MFJ, _MFS} <= set(statuses)
        and income.spouse is None
    ):
        assumptions.append(
            "The married-filing-separately figure puts ALL combined income, withholding and estimated payments on one MFS "
            "return — a worst-case bound, not a real two-return MFS outcome. Provide each spouse's own "
            "amounts for a true MFJ-vs-MFS comparison."
        )
    if spouse_split and _MFS in statuses:
        assumptions.append(
            "Married-filing-separately shown as a TRUE two-return comparison: each spouse's MFS return "
            "is computed separately from their own amounts and the bottom lines are summed (the MFJ "
            "figure combines both spouses on one return)."
        )
        if deps_shown and not (nonresident and spouse_claims):
            assumptions.append(
                "For the MFS split, ALL dependents were allocated to the primary taxpayer's return; "
                "reallocating dependents between the spouses could change the comparison."
            )
    assumptions.extend(_overwithheld_notes(
        [("your", income), *([("your spouse's", income.spouse)] if spouse_split else [])], year, knowledge_dir,
        couple_in_one=married and not spouse_split))
    joint_shown = _MFJ in statuses
    # The headline's amount for each open fact, or another status's where only that one has it.
    open_facts: dict[str, int] = {}
    for r in outcomes.values():
        open_facts = {**r.open_facts, **open_facts}
    separated = view.separated(priced, _with_facts)
    if (hoh := "head_of_household") in separated and separated[hoh] - outcomes[hoh].bottom == open_facts.get("apart_7703"):
        del open_facts["apart_7703"]   # only the earned income credit rests on it, and its own sentence says so
    no_dob = [i for i in range(2 if joint_shown or spouse_split else 1) if aged[i] == "age_65"]
    whom, born_words, have = {
        (0,): ("you (identity.dob)", "you were born", "have"),
        (1,): ("your spouse (household.spouse.dob)", "your spouse was born", "has"),
        (0, 1): ("you and your spouse (identity.dob, household.spouse.dob)", "both of you were born", "have"),
    }.get(tuple(no_dob), ("", "", ""))
    senior_years = 2025 <= year <= 2028   # IRC 151(d)(5)(C)(i), P.L. 119-21
    numbers = (income.education_ssn_taxpayer, income.education_ssn_spouse)
    number = (f" and {have} a Social Security number valid for work"
              if senior_years and statuses != [_MFS] and any(numbers[i] is None for i in no_dob) else "")
    aotc_age = born[0] and year - born[0].year + (born[0].month == born[0].day == 1)
    support, parent = "you earned less than half of your own support", "a parent of yours was alive at the end of the year"
    aotc_if = (
        f"you were under 24 at the end of the year (record identity.dob), {parent}, and {support}; from 19 on only if you were "
        f"also a full-time student" if aotc_age is None else
        parent if aotc_age < 18 else f"{support} and {parent}" if aotc_age == 18 else
        f"you were a full-time student, {support}, and {parent}")
    ptc_alien = ("; or you are lawfully here without U.S. citizenship and cannot get Medicaid because of your immigration status"
                 if year < 2026 else "")
    year_pack = load_knowledge("federal", year, base_dir=knowledge_dir)
    own_itemized = (f"${income.itemized_deductions:,} recorded" if income.itemized_deductions and 0 not in by_treaty else
                    "none are recorded")
    amt_exemption = (getattr(year_pack.credits, "alternative_minimum_tax", None) or {}).get("exemption", {})
    age_amounts = year_pack.tax.standard_deduction.additional_aged_or_blind
    itemize_head = (", also as head of household while you are still married (63(g)), although Form 1040 has that box only for "
                    "married filing separately") if "head_of_household" in outcomes else ""
    w2_why, w2_if = _w2_tax_words(joint_snapshots, year_pack.tax.employee_social_security,
                                  couple_in_one=joint_shown and not spouse_split)
    ptc_gap, ptc_most = (
        ("the premium of the second lowest cost silver plan (column B, aca_slcsp) is not recorded.",
         "If the credit is at its limit, your own premium") if any(snap.aca_premiums for snap in joint_snapshots) else
        ("your own premium (column A, aca_premiums) is not recorded.",
         "If your plan cost as much as that silver plan") if any(snap.aca_slcsp for snap in joint_snapshots) else
        ("your own premium (column A, aca_premiums) and that of the second lowest cost silver plan (column B, aca_slcsp) are not "
         "recorded.", "If the credit is as high as your advance payments"))
    open_notes = [_OPEN_FACTS[fact].format(
        by=f"${abs(by):,} {'lower' if by < 0 else 'higher'}", year=year, whom=whom, born=born_words, birth_year=year - 64,
        number=number, aotc_if=aotc_if, ptc_alien=ptc_alien, ptc_gap=ptc_gap, ptc_most=ptc_most, own_itemized=own_itemized,
        w2_if=w2_if, w2_why=w2_why, amt_half=amt_exemption.get(_MFS, 0), amt_head=amt_exemption.get("head_of_household", 0), age_each=age_amounts.married, age_chart=age_amounts.unmarried, itemize_head=itemize_head, treaty_pay=untold_pay[0].text if untold_pay[0] is not None else "",
    ) for fact, by in open_facts.items()]
    open_notes += [pay.text for pay in untold_pay if pay is not None and not pay.amount]
    # Rules that no figure here holds, with what they can bring; and whether a refund can still be claimed at all.
    past_notes = past_years.notes(
        year, view.facts(primary), outcomes[primary], partial(_with_facts, primary),
        0 if nonresident else sum(snap.other_income for snap in joint_snapshots),
        getattr(year_pack.credits, "earned_income_tax_credit", None))
    over = past_years.last_day(year, year_pack.deadlines, today or date.today())
    if over is not None and (high > 0 or past_notes):
        assumptions.insert(0, over)
    open_notes += past_notes
    assumptions.extend(open_notes)
    if income.spouse is not None and not spouse_split:
        # Never infer 'married' from income data: the spouse snapshot is IGNORED until
        # the marital-status fact is confirmed — disclosed loudly, never silently.
        assumptions.append(
            "IMPORTANT: a spouse income snapshot was provided but marital status is NOT confirmed as "
            "married, so the spouse's amounts (wages, withholding, estimated payments, everything) were NOT included in "
            "this estimate. Confirm your marital status to enable the MFJ/MFS spouse-split comparison."
        )

    # Dependent-credit disclosures.
    if n_not_us := sum(d.is_us_citizen_national_or_resident is False
                       for d in (profile.household.dependents if profile.household is not None else [])):
        who, them, role = ("One dependent is", "that person", "a dependent") if n_not_us == 1 else (
            f"{n_not_us} dependents are", "them", "dependents")
        left_out, back_in = (
            f"counted for {them} as {role}, and the premium tax credit's household is worked without {them}",
            " and in that household") if income.aca_slcsp or income.aca_aptc else (f"counted for {them} as {role}", "")
        assumptions.append(
            f"{who} recorded as not a U.S. citizen, national or resident, so no credit is {left_out} (IRC 152(b)(3)). Somebody "
            f"who lives in Canada or Mexico can still be your dependent{back_in}, but brings none of the credits for "
            f"dependents either."
        )
    assumptions.extend(view.rulings())
    n_no_dob = sum(1 for d in deps_shown if d.child and d.age is None)
    if n_no_dob:
        assumptions.append(
            f"{n_no_dob} dependent(s) have no date of birth on file and were EXCLUDED from the Child "
            f"Tax Credit / Credit for Other Dependents and the EITC — provide each dependent's date of "
            f"birth (and whether they have a work-eligible SSN) to include them."
        )
    # A dependent with a known DOB but an UNANSWERED has_ssn (None — never asked) is
    # conservatively demoted from the per-child CTC to the ODC. Keep the math
    # conservative, but never silently: name the count and the dollar path.
    ssn_demotion_msg: str | None = None
    dep_ctc_cfg = None
    unconfirmed = [d.age for d in deps_shown if d.child and d.age is not None and d.age >= 0 and d.ssn is None]
    if unconfirmed:
        dep_credits = load_knowledge("federal", year, base_dir=knowledge_dir).credits
        dep_ctc_cfg = getattr(dep_credits, "child_tax_credit", None) if dep_credits is not None else None
    if dep_ctc_cfg:
        known = _with_facts(primary, view.facts(primary, ssns=True))
        if known.bottom != point:   # said only where a number would change the result
            child_age_limit = int(dep_ctc_cfg.get("child_under_age", 17))
            odc = int(dep_ctc_cfg["credit_for_other_dependents"])
            per_child = int(dep_ctc_cfg["per_qualifying_child"])
            under_6 = int(dep_ctc_cfg.get("per_qualifying_child_under_6", per_child))   # 2021
            worth = [under_6 if age < 6 else per_child for age in unconfirmed if age < child_age_limit]
            eic = [sum(ln.amount for ln in r.lines if ln.slot == "eitc") for r in (outcomes[primary], known)]
            ssn_demotion_msg = (
                (f"{len(worth)} dependent(s) under {child_age_limit} were counted for the "
                 f"${odc:,} Credit for Other Dependents ONLY because SSN status was not confirmed — "
                 f"with a work-eligible SSN each qualifies for the Child Tax Credit of ${max(worth):,} "
                 f"instead (up to ${sum(worth) - odc * len(worth):,} more across {len(worth)} dependent(s)). "
                 if worth and view.facts(primary).claim < CLAIMABLE else "")
                + "The earned income credit counts a child only with a work-eligible SSN, and that is not recorded. "
                * (eic[0] != eic[1])
                + f"With an SSN for every dependent the estimate comes to {_phrase(known.bottom)}. The range holds that "
                  "figure. Confirm each dependent's has_ssn."
            )
            assumptions.append(ssn_demotion_msg)
    if year == 2021 and (advance := past_years.advance_note(
            [d.age for d in deps_shown if d.child and d.age is not None and d.ssn is not False])):
        assumptions.append(advance)
    if "earned income tax credit (refundable, formula approximation)" in labels:
        assumptions.append(
            "EITC approximated by the formula (this year's pack carries no EIC Table rule); the official EIC "
            "table uses $50 income bands, so the filed amount can differ by a few dollars."
        )
    # Who may take the two family credits (IRC 32(c), 24(h)(7)), said with the credit and never with the way it is worked.
    filers = {} if nonresident and spouse_claims else {"identity.tax_id": income.education_ssn_taxpayer}
    if joint_shown or not filers:
        filers["household.spouse.tax_id"] = income.education_ssn_spouse
    eic_limit = int((getattr(year_pack.credits, "earned_income_tax_credit", None) or {}).get("investment_income_limit", 0))

    def _investments(status: str) -> int:   # Pub. 596, Worksheet 1; tax-exempt interest belongs to it and has no field here
        filers = joint_snapshots if status == _MFJ else [income]
        return sum(p.interest + p.dividends for p in filers) + max(0, sum(p.capital_gain_long + p.capital_gain_short for p in filers))

    if "eitc_investments" in notes and _investments(primary) > eic_limit:
        assumptions.append(
            f"No earned income credit: interest, dividends and net gains come to ${_investments(primary):,}, and above "
            f"${eic_limit:,} there is none for {year} (IRS Publication 596, Rule 6)."
        )
    if "eitc_no_ssn" in notes:
        own = income.education_ssn_taxpayer is False
        assumptions.append(
            f"No earned income credit{'' if own else ' on the joint return'}: it needs a Social Security number valid for "
            f"work, issued by the due date of the return, of you and, on a joint return, of your spouse too (IRC "
            f"32(c)(1)(E) and 32(m)). {'Your' if own else 'The'} recorded tax ID{'' if own else ' of your spouse'} is not "
            f"one; an ITIN never is."
        )
    ctc_rule = getattr(load_knowledge("federal", year, base_dir=knowledge_dir).credits, "child_tax_credit", None) or {}
    if "ctc_no_ssn" in notes:
        assumptions.append(
            f"No child tax credit on a return where no filer has a Social Security number valid for work (IRC 24(h)(7), "
            f"from tax year 2025; on a joint return one spouse's is enough). An ITIN is not one. Each child counts for the "
            f"${int(ctc_rule['credit_for_other_dependents']):,} credit for other dependents instead (IRC 24(h)(4)(C))."
        )
    child_credit = bool(ctc_rule.get("taxpayer_ssn_requirement")) and "child tax credit" in labels and any(
        d.child and d.age is not None and 0 <= d.age < int(ctc_rule.get("child_under_age", 17)) and d.ssn is True for d in deps)
    assumed = [name for name, on in (
        ("the earned income credit (on a joint return of both spouses; IRC 32(c)(1)(E) and 32(m))",
         "earned income tax credit" in labels),
        ("the child tax credit (on a joint return of one spouse; IRC 24(h)(7), from tax year 2025)",
         child_credit and True not in filers.values()),
        ("the deduction for tips and overtime (of the person who earned them; IRC 224(e) and 225(d))",
         "tips_overtime_ssn_open" in notes),
        ("the deduction for people of 65 or older (of that person; IRC 151(d)(5)(C)(iv))", "senior_ssn_open" in notes),
    ) if on]
    if assumed and None in filers.values():
        assumptions.append(
            f"No tax ID is recorded ({' and '.join(k for k, v in filers.items() if v is None)}), so this estimate assumes "
            f"Social Security numbers valid for work. They are needed for {' and for '.join(assumed)}. With an ITIN "
            f"instead the refund is smaller."
        )
    age_rule = (
        "without a qualifying child the 2021 credit starts at age 19, for a student of five months or more at 24, for "
        "someone who was in foster care or homeless at 18 (IRC 32(n))" if year == 2021 else
        f"without a qualifying child it is only for filers aged 25 to 64 at the end of {year}, on a joint return one spouse "
        f"(IRC 32(c)(1)(A)(ii)(II))")
    if "eitc_age" in notes:
        assumptions.append(f"No earned income credit: {age_rule}. No recorded date of birth is within those ages.")
    blank = [k for k, d in zip(("identity.dob", "household.spouse.dob"), born[:2 if joint_shown else 1]) if d is None]
    if "eitc_age_open" in notes:
        counted = next((-ln.amount for ln in outcomes[primary].lines if ln.slot == "eitc"), 0)
        assumptions.append(
            f"The earned income credit{f' (${counted:,} here)' if counted else ''} is counted, but {age_rule}. "
            + (f"Record {' and '.join(blank)} before you count on it." if blank else
               "At 19 to 23 do not count on it if you were a student.") + " The range also holds the result without it."
        )
    apart_tips = view.separated_note(separated, _phrase), view.tips_note(priced, _with_facts, _phrase)
    for about in apart_tips:
        assumptions.extend(about)
        range_notes.extend(about)
    # Dependent-care credit (Form 2441) disclosures — the credit is never silently
    # computed or silently dropped.
    if "child and dependent care credit" in labels:
        assumptions.append(
            "Child and dependent care credit (Form 2441) estimated from the expenses and "
            "qualifying-person count supplied. Not verified here: that the care let you" + (" and your spouse" if joint_shown else "")
            + " work, the qualifying-person tests, that none of the cost went to your spouse, the child's other parent, your own child "
            "under 19 or a dependent of yours (IRC 21(e)(6)), and each provider's name/address/TIN — "
            "Form 2441 Part I requires the provider TIN or the credit can be denied. "
            + (f"Employer-provided dependent care benefits (W-2 box 10, ${care_untaxed:,} of it untaxed) "
               f"reduce the expense limit (Form 2441 Part III)."
               if (care_untaxed := outcomes[primary].care[0].untaxed) else
               "Employer-provided dependent care benefits (W-2 box 10) REDUCE the credit — none were given; pass "
               "dependent_care_benefits (or the W-2s) if box 10 is nonzero.")
            + (" The deemed $250/$500-per-month income rule for a full-time-student or disabled spouse is not applied."
               if joint_shown else "")
        )
    if "child and dependent care credit (2021" in labels:
        assumptions.append(
            "2021 ARPA: the dependent-care credit was treated as REFUNDABLE, which requires a "
            "principal place of abode in the US (50 states or DC) for more than half of 2021 "
            "(Form 2441 line B) — if that test fails, the credit is nonrefundable and limited by tax."
        )
    if "dependent_care_mfs" in notes:
        assumptions.append(
            "The dependent-care credit is $0 on the married-filing-separately candidate — MFS filers "
            "are generally INELIGIBLE (Form 2441). The exception: you lived apart from your spouse for the last six months of "
            "the year, and the child lived for more than half of it in a home for which you paid more than half "
            "(household.spouses_lived_apart_all_year, household.hoh_qualifying_person)."
        )
    for whose, care in zip(("", "On your spouse's separate return, "), outcomes[primary].care):
        if care.taxed:
            assumptions.append(
                f"{whose}${care.taxed:,} of the ${care.received:,} that employers paid for dependent care (W-2 box 10) is taxed "
                f"as income: {care.why} (Form 2441 Part III).")
    if "dependent_care_squeezed" in notes:
        assumptions.append(
            "The Form 2441 dependent-care credit computed a positive amount but earlier nonrefundable "
            "credits already consumed the entire income tax, so $0 of it is used in this estimate — "
            "it is nonrefundable and cannot exceed the tax (2021 was the one refundable year)."
        )
    if "dependent_care_spouse_no_earned" in notes:
        assumptions.append(
            "The dependent-care credit is $0 because one spouse shows NO earned income — the Form 2441 "
            "limitation uses the LOWER-earning spouse. If that spouse was a full-time student or "
            "disabled, the deemed $250/$500-per-month income rule can restore the credit (agent "
            "judgment; recompute with calc op dependent_care_credit using the deemed amount)."
        )
    after_half = " after half of the self-employment tax" if "self-employment tax" in labels else ""
    if "qbi_taken" in notes:
        assumptions.append(
            f"The qualified business income deduction (IRC 199A) is 20% of the business profit{after_half}, at most 20% of the "
            "taxable income over net capital gain (Form 8995). It is for a business "
            "carried on in the United States. Your own health insurance and retirement plan contributions as a "
            "self-employed person, and a business loss carried from an earlier year, make it smaller."
        )
    if "qbi_above_threshold" in notes:
        assumptions.append(
            "The qualified business income deduction (IRC 199A) is NOT in this estimate: at this taxable income it depends "
            "on the wages and property of the business and on its kind (Form 8995-A), which are not modeled. This bottom "
            "line can UNDERSTATE your refund or overstate what you owe."
        )
    if "qbi_absent" in notes:
        missing_blocks.append(MissingBlock(
            block="tax.qbi_deduction",
            item="qualified business income deduction (Form 8995, IRC 199A)",
            direction="understates_refund",
        ))
        assumptions.append(
            f"NOT ESTIMATED: the qualified business income deduction (IRC 199A), up to 20% of the business profit{after_half}. "
            f"The {year} pack carries no Form 8995 figures, so the deduction was $0. {_TOO_LOW}"
        )
    if "early_corrective" in notes:
        assumptions.append(
            "A corrective distribution (box 7 code 8 with J or 1) owes NO 10% additional tax on its earnings: IRC "
            "72(t)(2)(A)(ix) exempts a distribution \"attributable to withdrawal of net income attributable to a "
            "contribution which is distributed pursuant to section 408(d)(4)\" (Form 5329 exception 21).")
    if "early_exception" in notes:
        assumptions.append(
            "The early_exception_amount you entered was taken off the 10% base (Form 5329 line 2) — the exception "
            "and its number are your judgment; name them on the form.")
    if "excise_uncapped" in notes:
        assumptions.append(
            "The 6% excise on an IRA excess contribution was charged on the whole excess: IRC 4973(a) caps it at 6% of "
            "the account's value at year end — pass traditional_ira_dec31_value / roth_ira_dec31_value for the cap.")
    benefit_rule = load_knowledge("federal", year, base_dir=knowledge_dir).federal_public_benefit
    if benefit_rule is not None:
        assumptions.extend(_benefit_notes(
            primary, outcomes[primary], figures, benefit_sp if nonresident and spouse_claims else benefit_tp, benefit_sp,
            benefit_rule))
    retirement_view = income.combined_with_spouse()
    for item in retirement_view.retirement_distributions:
        name = item.label or f"the 1099-R with box 7 {item.codes or '(blank)'}"
        _t, key = _retirement_taxable(item)
        if key == "prior_year":
            from taxfill_core.distribution_codes import codes_for  # noqa: PLC0415
            title = codes_for(year).get("P", {}).get("title", "taxable in a previous year")
            assumptions.append(
                f"{name}: code P, \"{title}\" (the year's Table 1 of the Instructions for Forms 1099-R and 5498), so "
                f"it is EXCLUDED here — report it on that year's return (amend it if it is filed).")
        elif key == "ira_gross":
            assumptions.append(
                f"{name}: box 2b 'Taxable amount not determined' on an IRA — box 2a is the GROSS amount, used here "
                f"as taxable; with nondeductible basis run calc op ira_pro_rata and pass its figure as "
                f"taxable_override.")
        elif key == "blank_2a":
            assumptions.append(f"{name}: box 2a is blank, so the gross {item.gross:,} is used as taxable — confirm "
                               f"the taxable part (the Simplified Method for a pension with after-tax basis).")
        elif item.label.endswith("'s Form 8606)"):
            assumptions.append(f"{name}: priced through Form 8606 Part I (calc op ira_pro_rata) with that person's own "
                               f"IRA pool — IRC 408(d)(2) pools only one person's IRAs, so a spouse's never mixes in.")
        elif key == "roth_j":
            assumptions.append(f"{name}: code J, an early Roth IRA distribution — its taxable part turns on your "
                               f"Roth contribution and conversion basis (Form 8606 Part III); box 2a is used.")
    charity_view = income.combined_with_spouse()
    if charity_view.charitable_cash_nonitemizer:
        cc_pack = load_knowledge("federal", year, base_dir=knowledge_dir)
        if _gift_rule(cc_pack, "single") is None:
            if year >= 2026:
                missing_blocks.append(MissingBlock(
                    block="charitable_contributions",
                    item="the non-itemizer charitable deduction (IRC 170(p))",
                    direction="understates_refund",
                ))
                assumptions.append(
                    f"The non-itemizer charitable deduction is NOT ESTIMATED for {year}: the {year} knowledge pack "
                    f"has no charitable_contributions block yet — this estimate OVERSTATES the tax by up to its value."
                )
            else:
                assumptions.append(
                    f"charitable_cash_nonitemizer is ignored for {year}: cash gifts count without itemizing only in 2020, in "
                    f"2021 and from 2026 on (IRC 170(p), P.L. 119-21 §70424). For {year} a charitable gift counts only on "
                    f"Schedule A."
                )
        else:
            assumptions.extend(_gift_notes(notes, cc_pack, year))
    if no_ssn := [whose for i, whose in enumerate(("your", "your spouse's")) if f"tips_overtime_no_ssn_{i}" in notes]:
        assumptions.append(
            f"No deduction for {' and '.join(no_ssn)} tips or overtime: the person who earned them needs a Social Security "
            f"number valid for work, issued by the due date of the return (IRC 224(e) and 225(d)). The recorded tax ID is not "
            f"one; an ITIN never is."
        )
    if "car_loan_1040nr" in notes:
        assumptions.append(
            f"The interest on a car loan is not deducted on Form 1040-NR: nonresidents generally cannot (Instructions for Form "
            f"1040-NR ({year}), Schedule 1-A, Part IV).")
    s1a_view = income.combined_with_spouse()
    if _schedule_1a_engaged(s1a_view, bool(s1a_view.senior_taxpayer or s1a_view.senior_spouse or senior_years and True in aged)):
        s1a_pack = load_knowledge("federal", year, base_dir=knowledge_dir)
        if s1a_pack.tax.obbba_schedule_1a is not None:
            # Only what a figure counts: a separate return deducts no tips, no overtime and no senior amount.
            unchecked = [text for part, text in (
                ("II", "that the tips come from an occupation on the list of tipped occupations"),
                ("III", "that the overtime is only the extra half which the FLSA requires for the hours above 40 in a week"),
                ("IV", "that the car was new, was assembled in the U.S. and its VIN is at hand"),
                ("V", "that whoever counts as 65 was so by the end of the year"),
            ) if f"schedule_1a_{part}" in notes and (part != "V" or s1a_view.senior_taxpayer and born[0] is None
                                                     or s1a_view.senior_spouse and born[1] is None)]
            if "schedule_1a" in notes:
                assumptions.append(
                    "Schedule 1-A deductions (P.L. 119-21) were priced below AGI, after the deduction, with calc op "
                    "schedule_1a_deductions: MAGI is taken as AGI (the Puerto Rico / Form 2555 / Form 4563 add-backs "
                    "are not modeled)." + (f" Not checked: {'; '.join(unchecked)}." if unchecked else "")
                    + (" On married filing separately tips, overtime and the senior deduction are FORFEITED; car-loan "
                       "interest is not." if "schedule_1a_forfeit" in notes else "")
                )
        elif senior_years:
            missing_blocks.append(MissingBlock(
                block="tax.obbba_schedule_1a",
                item="Schedule 1-A deductions (tips, overtime, car-loan interest, senior)",
                direction="understates_refund",
            ))
            assumptions.append(
                f"Schedule 1-A amounts were provided but the deductions are NOT ESTIMATED for {year}: the {year} "
                f"knowledge pack has no obbba_schedule_1a block yet — this estimate OVERSTATES the tax by up to "
                f"their value."
            )
        else:
            assumptions.append(
                f"The Schedule 1-A deductions (tips, overtime, car-loan interest, senior) exist for taxable years "
                f"2025-2028 only (P.L. 119-21), so none is taken for {year}."
            )
    if "dependent_care_covered" in notes:
        assumptions.append(
            "There is no credit for the cost of care here: your employer's care benefits (W-2 box 10) already covered, untaxed, all "
            "of the cost that can count (Form 2441, Part III).")
    if "dependent_care_zero" in notes:
        assumptions.append(
            "The dependent-care expenses you supplied produced a $0 Form 2441 credit under the "
            "earned-income and expense-cap limitations — the inputs were evaluated, not dropped; "
            "see the calc op dependent_care_credit for the line-by-line work."
        )
    if load_knowledge("federal", year, base_dir=knowledge_dir).tax.dependent_care is None:
        if income.dependent_care_expenses > 0:
            missing_blocks.append(MissingBlock(
                block="tax.dependent_care",
                item="child and dependent care credit (Form 2441)",
                direction="understates_refund",
            ))
            assumptions.append(
                f"Dependent-care expenses were provided but the child and dependent care credit is "
                f"NOT computed for {year} (no Form 2441 parameters in the knowledge pack) — resolve "
                f"it separately; it could change the bottom line."
            )
        if income.dependent_care_benefits or spouse_split and income.spouse.dependent_care_benefits:
            missing_blocks.append(MissingBlock(
                block="tax.dependent_care",
                item="taxable part of the dependent care benefits (W-2 box 10, Form 2441)",
                direction="overstates_refund",
            ))
            assumptions.append(
                f"The dependent care benefits in W-2 box 10 are left out of income in full, because the {year} knowledge pack "
                f"carries no limit for them (Form 2441 Part III): what is over the limit, the care cost or the lower earned "
                f"income is taxed, and the refund is then smaller."
            )
    if "(Form 8962)" in labels and "ptc_gap" not in open_facts:
        lived = homes(profile, year)
        assumptions.append(
            "Premium tax credit reconciled with the Form 8962 ANNUAL method, with the federal poverty line of "
            + {"alaska": "Alaska", "hawaii": "Hawaii"}.get(poverty_line_of(lived), "the 48 states and DC")
            + (" (you lived in more than one state, and Form 8962 then takes the higher line)"
               if len(lived - {"ABROAD"}) > 1 and poverty_line_of(lived) != "other" else "")
            + ". Household income approximated "
            "as AGI plus nontaxable Social Security. The 1095-A amounts here are treated as FULL-YEAR "
            "totals — for part-year or month-varying coverage, compute the real Form 8962 lines 12-23 "
            "grid with the calc op ptc_monthly (12 rows of 1095-A monthly premium/SLCSP/APTC) and use "
            "that result on the return; shared policies and the alternative marriage-year computation "
            "remain out of scope."
        )
    if income.aca_premiums or income.aca_slcsp or income.aca_aptc:
        pack = load_knowledge("federal", year, base_dir=knowledge_dir)
        if pack.tax.ptc is None:
            missing_blocks.append(MissingBlock(
                block="tax.ptc",
                item="premium tax credit reconciliation (Form 8962)",
                direction="understates_refund" if year == 2020 else "either",
            ))
            assumptions.append(
                f"Form 1095-A amounts were provided but the premium tax credit is NOT computed for "
                f"{year} (the {year} knowledge pack has no Form 8962 figures) — reconcile it separately; "
                + ("for 2020 alone, advance payments above the credit are not paid back and need no Form 8962 (IRS, "
                   "IR-2021-84), so it can only raise the refund."
                   if year == 2020 else "it could change the bottom line in either direction.")
            )
        elif _MFS in statuses:
            assumptions.append(
                "MFS filers are generally not eligible for the premium tax credit (IRC 36B(c)(1)(C)); "
                "the estimate assumes no relief exception (domestic abuse / spousal abandonment)"
                + (" — APTC is repaid up to the Table 5 cap, and in full from 400% of the federal poverty line on."
                   if pack.tax.ptc.repayment_limitation else ".")
            )
    if notes & {"aptc_repaid_in_full", "ptc_above_400_fpl"}:
        assumptions.append(
            "Advance payments for Marketplace insurance (Form 1095-A, column C) above the premium tax credit are repaid in "
            "full: from tax year 2026 on no limit protects you (P.L. 119-21, sec. 71305)."
            + (" With a household income above 400% of the federal poverty line there is no credit at all (IRC "
               "36B(c)(1)(A)), so everything is repaid." if "ptc_above_400_fpl" in notes else "")
        )
    # ── Engaged-but-absent blocks: name every input that ENGAGED a block this
    # year's pack does not carry, with the direction of the error. The 2026
    # planning pack declares whole blocks deliberately absent, and before this
    # disclosure the estimator silently priced them at ZERO — a HoH parent's
    # $2,200 child tax credit simply vanished between the 2025 and 2026 numbers
    # with not one word in the assumptions. That violates this file's own
    # "evaluated, not dropped" rule and made the provisional marker's
    # "sufficient for projections" claim an overstatement. dependent_care and
    # ptc already had this treatment above; these are the gates that did not.
    # (excess-SS / Additional Medicare Tax / NIIT ship in every current pack —
    # instrumenting those gates lands with H4's ledger, not here.)
    pack_for_gaps = load_knowledge("federal", year, base_dir=knowledge_dir)
    known_dep_count = sum(1 for d in deps_shown if (0 <= d.age if d.age is not None else not d.child))
    if known_dep_count and (
        pack_for_gaps.credits is None or getattr(pack_for_gaps.credits, "child_tax_credit", None) is None
    ):
        missing_blocks.append(MissingBlock(
            block="credits.child_tax_credit",
            item="child tax credit / credit for other dependents (and the EITC)",
            direction="understates_refund",
        ))
        assumptions.append(
            f"NOT ESTIMATED — child tax credit / credit for other dependents (and the EITC): the {year} "
            f"pack carries no credits block, so the {known_dep_count} dependent(s) on the profile added "
            f"$0 here. On a filing-grade year these credits are typically worth four figures per child. {_TOO_LOW} "
            f"Resolve them separately before relying on a year-over-year comparison."
        )
    if "ss_worksheet_absent" in notes:
        missing_blocks.append(MissingBlock(
            block="tax.taxable_social_security",
            item="taxable Social Security worksheet",
            direction="overstates_refund",
        ))
        assumptions.append(
            f"NOT ESTIMATED — taxable Social Security: benefits were supplied but the {year} pack has "
            f"no taxable-Social-Security worksheet, so they were treated as $0 taxable. Up to 85% can be "
            f"taxable, so this bottom line likely OVERSTATES your refund or understates what you owe."
        )
    if (
        not nonresident
        # a dual-status point cannot claim it (IRC 25A(g)(7)); only its full-year-resident end can —
        # or the joint candidate under the election (JF5b part 3b)
        and (not dual or dual_resident_reading is not None or election_candidate)
        and income.aotc_qualified_expenses
        and pack_for_gaps.tax.education_credits is None
    ):
        missing_blocks.append(MissingBlock(
            block="tax.education_credits",
            item="education credits (Form 8863 AOTC/LLC)",
            direction="understates_refund",
        ))
        assumptions.append(
            f"NOT ESTIMATED — education credits: 1098-T expenses were supplied but the {year} pack has "
            f"no Form 8863 parameters, so no AOTC/LLC was credited. "
            + ("The full-year-resident figure in the range likely UNDERSTATES your refund (the dual-status point "
               "cannot claim the credit)." if dual else _TOO_LOW)
        )
    # JT4a: what the W-2s say that the snapshot cannot price — each person's IRC 402(g) total, and code W.
    limits = load_knowledge("federal", year, base_dir=knowledge_dir).contribution_limits
    per_person = [("you", income)] + ([("your spouse", income.spouse)] if income.spouse is not None else [])
    for who, snap in per_person:
        if not snap.w2s:
            continue
        deferred = _coded_total(snap.w2s, *_W2_402G_CODES)
        limit = getattr(getattr(limits, "elective_deferral_402g", None), "limit", None) if limits else None
        if limit is not None and deferred > int(limit):
            assumptions.append(
                f"EXCESS DEFERRAL: {who} deferred ${deferred:,} across the W-2s' box 12 codes "
                f"{', '.join(_W2_402G_CODES)} — over the {year} IRC 402(g) limit of ${int(limit):,} before any "
                f"catch-up. The limit is per PERSON across every employer; the excess is income for {year} and must "
                f"be distributed by April 15 of the next year (calc op elective_deferral_room names the room and the "
                f"catch-ups). Not priced here.")
        hsa_w = _coded_total(snap.w2s, "W")
        if hsa_w and snap.pre_agi_adjustments:
            assumptions.append(
                f"Check the HSA figure: {who} has W-2 box 12 code W (${hsa_w:,}) and pre_agi_adjustments were "
                f"given — code W is employer money AND cafeteria-plan deferrals, already out of box 1, so it is "
                f"NEVER also deducted (Form 8889: it goes on the employer-contributions line, which reduces the "
                f"room). Only direct contributions reach Schedule 1 (calc op hsa_deduction).")
    # JT2a: the limit on itemized deductions from 2026 (IRC 68), said only where it takes something off.
    for whose, cut, s in zip(("Your", "On the separate return your spouse's"), outcomes[primary].itemized_cut, (primary, _MFS)):
        if cut:
            limitation = pack_for_gaps.tax.itemized_limitation
            assumptions.append(
                f"{whose} itemized deductions count ${cut:,} less than you entered: from 2026 a return with an adjusted gross "
                f"income over ${int(limitation['bracket_starts_over'][s]):,} (the amount for {s.replace('_', ' ')}) loses "
                f"{Decimal(str(limitation['worksheet_rate'])) * 100:.1f}% of the deductions, or of the income over that amount "
                f"if that is less (IRC 68; the Itemized Deduction Worksheet in the instructions for Schedule A).")
    # The expenses are entered as if they qualify: the credit has conditions that no field asks for.
    aotc_note: str | None = None
    studying = {s: sum(-ln.amount for ln in r.lines if ln.slot in ("education_credits_nonrefundable", "aotc_refundable"))
                for s, r in outcomes.items()}
    if (s := next((s for s in (primary, *priced) if studying.get(s)), None)) is not None:
        def without_expenses(snap: IncomeSnapshot) -> IncomeSnapshot:
            return snap.model_copy(update={"aotc_qualified_expenses": [], "aotc_students_ssn_ok": []})

        kept = income
        income = without_expenses(income.model_copy(update={"spouse": without_expenses(income.spouse)}) if income.spouse else income)
        no_credit = _point_outcome(s, record=False).bottom
        income = kept
        aotc_note = (
            f"The American opportunity credit (${studying[s]:,} here) is only for a student who worked toward a degree at least "
            f"half-time and had not finished the first four years of college before {year}, for at most four tax years, and at a school whose "
            f"students can get U.S. federal student aid (Form 8863). If that is not so, the estimate comes to {_phrase(no_credit)}. The lifetime learning credit may be open "
            "then; it is not in this estimate.")
        assumptions.append(aotc_note)
    # JT1e (P-024): the 2026 SSN rule, disclosed from the candidates' notes.
    edu_rule = pack_for_gaps.tax.education_credits.ssn_requirement if pack_for_gaps.tax.education_credits else None
    if edu_rule is not None:
        rule = (f"from {year} IRC 25A(g)(1) (P.L. 119-21 §70606) allows the American opportunity and lifetime "
                f"learning credits only with a valid SSN — \"valid for employment\" and issued \"before the due date "
                f"of your {year} return (including extensions)\"; on a joint return one spouse's is enough, and a "
                f"dependent student needs one too (draft Instructions for Form 8863 ({year})). An ITIN is not one.")
        if "edu_ssn_filer_missing" in notes:
            assumptions.append(f"No education credit: {rule} The tax ID on file is an ITIN (on a joint return, "
                               f"both spouses').")
        if "edu_ssn_filer_unknown" in notes:
            assumptions.append(f"NOT ESTIMATED — education credits: {rule} No tax ID is recorded "
                               f"(identity.tax_id, and household.spouse.tax_id on a joint return), so the credit is "
                               f"left out. With a valid SSN your result is better.")
        if "edu_ssn_student_missing" in notes:
            assumptions.append(f"No education credit for a dependent student without a valid SSN: {rule}")
        if "edu_ssn_student_unknown" in notes:
            assumptions.append(f"NOT ESTIMATED — education credits, because it is not recorded who studied and whether that "
                               f"person has an SSN: {rule} Pass aotc_students_ssn_ok (one entry per student: True for you, "
                               f"your spouse or a dependent with a valid SSN) — the credit is left out until then.")
    if (
        income.student_loan_interest_paid + (income.spouse.student_loan_interest_paid if income.spouse else 0)
    ) > 0 and pack_for_gaps.tax.student_loan_interest is None:
        missing_blocks.append(MissingBlock(
            block="tax.student_loan_interest",
            item="student-loan interest deduction (IRC 221)",
            direction="understates_refund",
        ))
        assumptions.append(
            f"NOT ESTIMATED — student-loan interest deduction: 1098-E interest was supplied but the "
            f"{year} pack has no IRC 221 phase-out parameters, so the deduction was $0. {_TOO_LOW}"
        )
    if (
        not nonresident
        and (income.qualified_dividends > 0 or income.capital_gain_long > 0)
        and pack_for_gaps.tax.capital_gains_brackets is None
    ):
        missing_blocks.append(MissingBlock(
            block="tax.capital_gains_brackets",
            item="preferential rates for qualified dividends / net capital gain",
            direction="understates_refund",
        ))
        assumptions.append(
            f"NOT ESTIMATED — preferential rates: qualified dividends / long-term gains were supplied "
            f"but the {year} pack has no 0/15/20% breakpoints, so they were taxed at ORDINARY rates. "
            f"This bottom line likely OVERSTATES your tax."
        )
    if "ptc_below_100_fpl_no_aptc" in notes:
        assumptions.append(
            "Your household income is below 100% of the federal poverty line, and you had no advance payments for your Marketplace "
            "insurance, so the premium tax credit is $0."
            + (" There is one exception, which is not in this estimate: people who are lawfully here without U.S. citizenship "
               "and cannot get Medicaid because of their immigration status have the credit." if year < 2026 else "")
        )
    if nonresident and (
        income.aotc_qualified_expenses
        or (income.spouse is not None and income.spouse.aotc_qualified_expenses)
    ):
        assumptions.append(
            "Education expenses were provided but NO education credit was estimated: nonresident "
            "aliens cannot claim education credits (Form 8863 AOTC/LLC) absent a residency election."
        )
    # JF5b.2: the education-credit and EITC disclosures, extended to a dual-status year.
    if dual and dual_unrestricted is not None:
        credits_note = _dual_status_credits_note(
            income.model_copy(update={"spouse": None}) if spouse_split else income, dual_unrestricted,
            in_range=dual_resident_reading is not None, joint_candidate=election_candidate,
        )
        if credits_note is not None:
            assumptions.append(credits_note)
    # A supplied 1098-E that computes to a $0 deduction is disclosed, never dropped.
    sli_paid = income.student_loan_interest_paid + (
        income.spouse.student_loan_interest_paid if income.spouse is not None else 0
    )
    if "sli_zero_phaseout" in notes:
        assumptions.append(
            f"The ${sli_paid:,} of student-loan interest (1098-E) gives a $0 deduction — modified "
            f"AGI is at or above the {year} IRC 221 phase-out ceiling for that status, so the "
            f"deduction phases out entirely. It was computed, not ignored — do NOT re-enter it "
            f"elsewhere (e.g. pre_agi_adjustments)."
        )
    if "sli_zero_mfs" in notes:
        assumptions.append(
            f"The ${sli_paid:,} of student-loan interest (1098-E) gives a $0 deduction on the "
            f"married-filing-separately candidate — MFS filers are not allowed the student-loan-"
            f"interest deduction (IRC 221). It was computed, not ignored."
        )
    # JF1b.10 (P-018): a head-of-household figure on the nonresident-spouse route keeps every
    # married-filing-separately rule outside IRC 2(b) — one note names each that applied.
    married_7703_keys = {k for k in notes if k.startswith("m7703_")}
    if married_7703_keys:
        assumptions.append(_married_7703_note(married_7703_keys, hoh_facts.apart))
    if "hoh_capital_loss_1211" in notes:
        # JF2.5: the lived-apart head of household is still married for IRC 1211(b)(1).
        assumptions.append(
            "The head-of-household figure (through living apart) limits the net capital loss deducted to "
            "$1,500: IRC 1211(b)(1) reads \"$3,000 ($1,500 in the case of a married individual filing a "
            "separate return)\" and does not refer to section 7703, so the living-apart rule that makes you "
            "unmarried for head of household does not reach it — Pub 501: \"You may be considered unmarried "
            "for the purpose of using head of household status but not for other purposes\"; Treas. Reg. "
            "1.1211-1(b)(7)(i): \"In the case of a husband or a wife who files a separate return\". The "
            "Schedule D instructions word the limit \"($1,500 if married filing separately)\"."
        )
    # FICA withheld in error on an exempt nonresident is recovered OFF-return.
    # The election does not reach FICA (IRC 6013(g)(1): chapters 1 and 24 only), so this
    # note follows the day-count answer, not the elected one (P-018).
    nra_fica_msg: str | None = None
    spouse_fica_msg: str | None = None

    def _exempt_category_in_year(imm) -> bool:
        # IRC 3121(b)(19) reaches only an F, J, M or Q nonimmigrant's service (JF1b.11), and not that of a spouse or child
        # in F-2, J-2, M-2 or Q-3 status, who are "covered under social security" (Pub 519 (2025) p. 61).
        return imm is not None and any(
            fica_principal_status(p.status)
            and p.start.year <= year and (p.end is None or p.end.year >= year)
            for p in imm.visa_timeline
        )

    def _since_the_change(imm, whose: str, place: str) -> str | None:
        """The other way round: a status with the exemption that began in the year, after one without it. Only the tax on work
        since then was wrong. None where the year has no such change."""
        stays = sorted((p for p in imm.visa_timeline if p.start.year <= year and (p.end is None or p.end.year >= year)),
                       key=lambda p: p.start)
        for before, after in zip(stays, stays[1:]):
            if fica_principal_status(after.status) and not fica_principal_status(before.status) and (
                    after.start > date(year, 1, 1)) and not re.match(r"[bw]", before.status.strip().lower()):
                return (
                    f"was withheld. The tax on pay for work in {before.status} status was owed. Only since {whose} change to "
                    f"{after.status} on {after.start.isoformat()} can it have been withheld in error: a nonresident alien in F, "
                    "J, M or Q status is generally FICA-EXEMPT (IRC 3121(b)(19)). Split each W-2 at that date (calc op "
                    "employee_fica takes per-period wage segments). The later part of box 4 + box 6 is recovered from the "
                    f"EMPLOYER first, otherwise with Form 843 + Form 8316 — a separate claim, {place}. This estimate does not "
                    "include it.")
        return None

    def _before_the_change(change: tuple[str, str, date], whose: str, place: str) -> str:
        """A year with a change to a status without the exemption (JR1, P-046): only the tax on earlier work was wrong."""
        before, after, start = change
        return (
            f"was withheld. Exempt F/J students and scholars are generally FICA-EXEMPT (IRC 3121(b)(19)) — but only for "
            f"the {before} part of {year}: FICA on wages for services after {whose} change to {after} on "
            f"{start.isoformat()} is OWED, not withheld in error — {FICA_STATUS_CHANGE} Split each W-2 at that date (calc "
            f"op employee_fica takes per-period wage segments): only the {before}-period part of box 4 + box 6 can have "
            f"been withheld in error, recovered from the EMPLOYER first, otherwise with Form 843 + Form 8316 — a separate "
            f"claim, {place}. This estimate does not include it."
        )

    fica_change = (
        fica_status_change(profile.immigration.visa_timeline, year) if profile.immigration is not None else None
    )
    fica_taken, fica_claim = _payroll_tax_words(income)
    # In a dual-status year the time as a nonresident has the exemption too (Pub 519 (2025) p. 61).
    fica_split_year = own_classification == "dual_status_candidate"
    if (fica_nonresident or fica_split_year) and fica_taken and _exempt_category_in_year(profile.immigration):
        venue = (
            "Form 1040" if election else "return for this year" if fica_split_year else
            "1040-NR, nor on the joint Form 1040 of the married-filing-jointly candidate if you make the "
            "§6013(g)/(h) election — it does not reach FICA" if election_candidate else "1040-NR"
        )
        lead = ("If the nonresident answer stands (see the first note): "
                if tp_contradiction is not None or tp_flip_reason is not None or tp_unsettled else "")
        if fica_change is not None:
            nra_fica_msg = (
                lead + f"{fica_taken} "
                + _before_the_change(fica_change, "your", f"NOT on the {venue}")
                + (f" {residency.SECTION_6013_FICA}" if election else "")
            )
        elif (since := _since_the_change(profile.immigration, "your", f"NOT on the {venue}")) is not None:
            nra_fica_msg = lead + f"{fica_taken} {since}" + (f" {residency.SECTION_6013_FICA}" if election else "")
        else:
            nra_fica_msg = (
                lead + f"{fica_taken} was "
                f"withheld, but exempt F/J students and scholars are generally FICA-EXEMPT (IRC "
                f"3121(b)(19)): Social Security/Medicare withheld in error is recovered from the "
                f"EMPLOYER first, otherwise with Form 843 + Form 8316 — a separate claim, NOT on the "
                + venue
                + ". This estimate does not include it. The claim would recover "
                + ("only what was withheld for work before your residency began (box 4 + box 6): after it the tax is owed (Pub "
                   "519 (2025) p. 61)." if fica_split_year else fica_claim)
                + (f" {residency.SECTION_6013_FICA}" if election else "")
            )
        assumptions.append(nra_fica_msg)
    # JF1b.11: the same note for an F/J/M/Q SPOUSE, from the spouse's own snapshot and the
    # spouse's own no-election classification (the election never reaches FICA).
    sp_fica = profile.household.spouse if profile.household is not None else None
    spouse_fica_class = _spouse_own_classification(profile, year) if sp_fica is not None else None
    spouse_taken, spouse_claim = _payroll_tax_words(income.spouse) if spouse_split else ("", "")
    if (
        spouse_taken and sp_fica is not None
        and spouse_fica_class in ("nonresident", "dual_status_candidate")
        and _exempt_category_in_year(sp_fica.immigration)
    ):
        spouse_change = fica_status_change(sp_fica.immigration.visa_timeline, year)
        spouse_dual_year = spouse_fica_class == "dual_status_candidate"
        spouse_fica_msg = f"Your spouse's {spouse_taken} " + (
            _before_the_change(spouse_change, "your spouse's", "not on any return here") if spouse_change is not None else
            _since_the_change(sp_fica.immigration, "your spouse's", "not on any return here") or
            "was withheld, but a nonresident alien in F, J, M or Q status is generally FICA-EXEMPT (IRC 3121(b)(19))"
            + (" for the nonresident part of a dual-status year" if spouse_dual_year else "")
            + ": Social Security/Medicare withheld in error is recovered from the spouse's EMPLOYER first, otherwise "
            "with the spouse's own Form 843 + Form 8316 — a separate claim, not on any return here. This estimate "
            "does not include it; the claim would recover "
            + ("only what was withheld for work before the residency began (box 4 + box 6): after it the tax is owed "
               "(Pub 519 (2025) p. 61)." if spouse_dual_year else
               spouse_claim)
        ) + (f" {residency.SECTION_6013_FICA}" if election or election_figures else "")
        assumptions.append(spouse_fica_msg)
    niit_on_a_figure = any(ln.slot == "niit" and ln.amount for r in outcomes.values() for ln in r.lines)
    if election_figures and (niit_priced is not None or niit_on_a_figure or any(
        snap.interest + snap.dividends + snap.capital_gain_long + snap.capital_gain_short > 0
        for snap in joint_snapshots
    )):
        # P-018: the joint NIIT figure is a SECOND election's result (Treas. Reg.
        # 1.1411-2(a)(2)(iii)(B) for 6013(g), (iv)(B) for 6013(h)); the default is
        # married-filing-separately for NIIT. Every election figure carries it — the
        # recorded election's (joint AND separate), and the joint candidate of a couple
        # whose spouse's own facts classify nonresident.
        assumptions.append(_section_6013_niit_note(
            joint=_MFJ in statuses, separate=election and _MFS in statuses, kind=state.kind, priced=niit_priced,
            no_default=not possible_nra, spouse_split=spouse_split,
            candidate=not election and _confirmed_status(profile) != _MFJ,
            continuing_from=year - 1 if _prior_year_form(profile, year) == "1040_with_6013_election" else None,
        ))
    amt_worked = bool(getattr(year_pack.credits, "alternative_minimum_tax", None)) and not nonresident and not dual
    if "amt" in notes:
        assumptions.append(
            "The alternative minimum tax (Form 6251) is worked from the amounts you entered. It allows neither the standard deduction "
            "nor state and local taxes, and has an exemption of its own. A row of its own shows it where it applies.")
    assumptions.append(
        "Not modeled in this estimate, even where they apply to you: "
        + ("what only the alternative minimum tax counts, such as exercised incentive stock options" if amt_worked else
           "the alternative minimum tax")
        + ", the lifetime learning credit (the calc tool has it), the saver's credit for retirement contributions, a capital loss "
        "carried over from an earlier year, and the limits on single itemized deductions."
    )
    assumptions.append("Before unclaimed credits that have no input here, such as the adoption credit.")

    # §6013(g)/(h) caveat (H1): surfaced in BOTH assumptions and what-would-change-it.
    us_person_false = _us_person_for_year(profile, year) is False   # JR1 review (TR-2): per year
    dual_caveat: str | None = None
    if dual and dual_routes is not None:
        # JF5b.2: the point (Pub 519 ch. 6's restrictions — the deduction the point used is read
        # off its own ledger), the approximation, and the range with its route (or none).
        point_deduction = next((line for line in composition if line.slot == "deduction"), None)
        dual_married = _married_for_year(profile, year) or (
            _marital(profile) is None and _confirmed_status(profile) in _MARRIED_STATUSES)
        dual_caveat = _dual_status_caveat(
            year, primary, itemized_used=-point_deduction.amount if point_deduction is not None else 0,
            routes=dual_routes, resident_reading=dual_resident_reading, niit="Form 8960" in labels,
            married=dual_married, confirmed=_confirmed_status(profile) == primary,
            otherwise_bracketed=dual_resident_reading is None and low != high,
            marital_unanswered=_marital(profile) is None and _confirmed_status(profile) is None,
            joint_candidate=outcomes[_MFJ].bottom if election_candidate else None,
            scope=_dual_status_scope(profile, year, income),
            hoh_not_priced=(
                dual_resident_reading is not None and not dual_married and "head_of_household" not in statuses
                and (bool(profile.household and profile.household.dependents) or _confirmed_true(
                    profile.household.hoh_qualifying_person if profile.household else None))
            ),
        )
    # JF5b part 3b: the election as a CANDIDATE for a nonresident or dual-status taxpayer.
    candidate_caveat = _section_6013_candidate_caveat(
        own_classification=classification, kind=state.kind, joint=outcomes[_MFJ].bottom,
        spouse_class=state.spouse_6013,
        spouse_needs_itin=_spouse_nra_direction(profile, year) is not None and not _spouse_has_tin(profile),
        continuing_from=year - 1 if _prior_year_form(profile, year) == "1040_with_6013_election" else None,
    ) if election_candidate else None
    two_nonresidents = (False, "")
    if state.unavailable:
        two_nonresidents = residency_profile.two_nonresidents(profile, year)
        if two_nonresidents[0]:
            two_nonresidents = residency_profile.two_nonresidents(profile, year, joint=_joint_after_first_year_choice())
    residency_caveat: str | None = None
    if election:
        # P-018: the figures ran UNDER the election — say so, with the worldwide-income,
        # FICA, how-to and precondition caveats (the direction caveats below are moot).
        residency_caveat = _section_6013_caveat_in_effect(
            goes_on=residency.earlier_election_goes_on(
                year, state.goes_on, f" If the choice ended, this estimate comes to {_phrase(ended.point)} as "
                f"{ended.filing_status_used.replace('_', ' ')}." if ended is not None else "") if state.goes_on is not None else "",
            implied=election_implied,
            own_classification=own_classification,
            mfs_candidate=_MFS in statuses,
            kind=state.kind,
            marital_inferred=state.marital_inferred,
            # The W-7 last mile rides the election too (eval (o)): a spouse who is not a
            # U.S. person on the no-election facts and has no SSN/ITIN on file.
            spouse_needs_itin=_spouse_nra_direction(profile, year) is not None and not _spouse_has_tin(profile),
        )
    elif state.no_joint:
        # P-018: a recorded decline with a nonresident in the couple, or an election the
        # facts rule out — no caveat here presents a joint return as available.
        residency_caveat = _section_6013_no_joint_caveat(
            joint_blocked=state.joint_blocked,
            precondition_unmet=state.precondition_unmet,
            recorded=_section_6013_recorded(profile),
            spouse_unknown=spouse_direction == "conditional" and own_classification not in (
                "nonresident", "dual_status_candidate"),
            unavailable=state.unavailable,
            two_nonresidents=two_nonresidents,
            spouse_ask=_residency_ask(profile, year, spouse=True),
        )
        if dual_caveat is not None:
            residency_caveat += " " + dual_caveat
    elif dual_caveat is not None:
        # A dual-status year restricts statuses, the deduction and the credits; MFJ/HOH were
        # dropped and the point prices the restrictions — say so loudly, with the range.
        residency_caveat = dual_caveat + (f" {candidate_caveat}" if candidate_caveat is not None else "")
    elif candidate_caveat is not None:
        # JF5b part 3b: a married nonresident sees the election as a candidate, as the reverse couple does.
        residency_caveat = candidate_caveat
    elif classification == "nonresident" and married:
        # MFJ was dropped for a confirmed married NRA — explain the §6013 election, or, when
        # the spouse's own facts classify nonresident too, that it is not available (P-018).
        residency_caveat = (
            two_nonresidents[1] if two_nonresidents[0] else
            "As a nonresident alien (Form 1040-NR) you cannot file jointly (MFJ). " + two_nonresidents[1]
            if state.unavailable
            else _SECTION_6013_CAVEAT.replace(
                "Showing married-filing-separately instead. ",
                "Married filing separately is generally the status open to you (the exceptions above). "
            ) if _confirmed_status(profile) == "head_of_household"
            else _SECTION_6013_CAVEAT
        )
    elif classification is None and (us_person_false or tp_gated_unknown):
        # Visa holder whose residency is not yet determined — frame it conditionally. The
        # §6013(g)/(h) election is a married couple's choice (JF1b.2): only a household married
        # for the year, or one with a confirmed married status, reads about it; an unmarried
        # (or unanswered) filer gets the 1040-NR restrictions alone.
        residency_caveat = (
            _SECTION_6013_CONDITIONAL_CAVEAT
            if _married_for_year(profile, year) or _confirmed_status(profile) in _MARRIED_STATUSES
            else _NONRESIDENT_CONDITIONAL_CAVEAT
        )
        if joint_by_choice and _MFJ in priced:
            residency_caveat = (
                f"This estimate is {'your two separate returns' if spouse_split else 'your separate return'}. A joint return gives "
                f"{_phrase(outcomes[_MFJ].bottom)}. It needs no choice if "
                f"{'you and your spouse were U.S. residents' if spouse_direction is not None else 'you were a U.S. resident'} for the "
                "whole year. If not, both of you have to choose it, and nobody recorded that "
                f"(residency_facts.section_6013_election). {residency_caveat}")
    elif spouse_direction is not None:
        # The common direction the primary-filer branches miss: a US-person or
        # resident-alien filer whose SPOUSE is (or may be) the nonresident. MFJ
        # stayed a candidate, so the §6013 election trade-offs (worldwide income,
        # the signed statement, the W-7/ITIN last mile) must ride along.
        residency_caveat = _spouse_6013_caveat(
            spouse_direction, _spouse_has_tin(profile), mfj_shown=_MFJ in statuses, part_year=spouse_dual_status,
            joint=_phrase(outcomes[_MFJ].bottom) if nra_hoh_candidate else None,
            ask="" if spouse_settled_nra else _residency_ask(profile, year, spouse=True), split=spouse_split)
    if classification in ("nonresident", "dual_status_candidate") and _confirmed_status(profile) == "head_of_household":
        # Pub 519 ch. 5 (read 2026-09-27) bars the status outright; the confirmed status is
        # priced as given (JF1b.12), and the caveat says it is not open — prepended to whatever
        # residency caveat the facts carry, never replacing it (P-018).
        bar = (
            "A nonresident alien cannot file as head of household — Pub 519 ch. 5: \"You cannot file as head of "
            "household if you are a nonresident alien at any time during the tax year.\""
            if classification == "nonresident" else
            "A dual-status year bars head of household — Pub 519 ch. 6: \"You cannot use the head of household Tax "
            "Table column or Tax Computation Worksheet.\""
        )
        hoh_bar = (
            f"{bar} So this figure prices {statuses[0].replace('_', ' ')} instead of the confirmed head_of_household "
            "status — the status open to you (generally married filing separately for a married filer — Pub 519 "
            "ch. 5 lists exceptions — otherwise single or, if eligible, qualifying surviving spouse); change the "
            "confirmed status to it."
        )
        residency_caveat = hoh_bar if residency_caveat is None else f"{hoh_bar} {residency_caveat}"
    if departed or (spouse_left and _MFJ in statuses):
        leaving = departure_note(
            year, left, spouse_left,
            joint="none" if _MFJ not in statuses else "closed" if left and (
                spouse_left or state.spouse_6013 == "nonresident") else "choice",
            lost=[name for name, slot in (("head of household rates", None), ("earned income credit", "eitc"),
                                          ("education credits", "education_credits_nonrefundable")) if left and (
                any(line.slot == slot for line in composition) if slot else primary == "head_of_household")],
            other_way=None if departure is None else _phrase(departure),
            people=[(person, snap, most) for person, snap, most, _least in departed])
        residency_caveat = leaving if residency_caveat is None else f"{leaving} {residency_caveat}"
    if residency_caveat is not None:
        # A joint status the facts rule out is the first thing the user reads (P-018).
        if state.joint_blocked:
            assumptions.insert(0, residency_caveat)
        else:
            assumptions.append(residency_caveat)
    # JF5b: what the recorded prior-year return did to the residency answer.
    prior_year_check_note: str | None = None
    prior_form = _prior_year_form(profile, year)
    if own_classification == "resident" and _prior_year_resident(profile, year) is True:
        base_result = residency_result
        departing = base_result is not None and any(
            r.startswith("Your last declared status period ends") for r in base_result.reasons)
        assumptions.append(
            f"Residency: a resident from January 1 of {year} — your {year - 1} return is recorded as "
            f"'{prior_form}' (prior_filings.return_forms), so you were a U.S. resident during {year - 1}, and the "
            f"substantial presence test is met for {year}; no residency starting date falls inside {year}, so no "
            f"arrival split. {residency.PRIOR_YEAR_RESIDENCY_LAW}"
            + (
                f" Your last declared status period ends before December 31 of {year}: the residency ending date is "
                f"still December 31, and it is the last day of physical presence in {year} only if IRC 7701(b)(2)(B) "
                f"and Treas. Reg. 301.7701(b)-4(b)(2) are met — for the rest of the year a tax home in a foreign "
                f"country and a closer connection to it, and no U.S. residency during any part of {year + 1} — and the "
                f"statement Pub 519 requires is filed (Pub 519, Residency Starting and Ending Dates)."
                if departing and left is None else ""
            )
        )
        check = residency.prior_year_check(base_result) if base_result is not None else None
        if check is not None:
            assumptions.insert(0, check)
            prior_year_check_note = check
            fj = profile.immigration is not None and any(
                p.status.strip().upper().startswith(("F", "J")) for p in profile.immigration.visa_timeline)
            if fica_taken and fj:
                assumptions.append(
                    "If the CHECK THE PRIOR-YEAR RETURN note's reading (b) holds (the prior-year return was on the "
                    f"wrong form), the F/J part of {year} is a nonresident period, and wages there as an F/J exempt "
                    "individual are generally FICA-EXEMPT (IRC 3121(b)(19)): Social Security/Medicare withheld in "
                    "error is recovered from the EMPLOYER first, otherwise with Form 843 + Form 8316 — a separate "
                    "claim, not on the return."
                )
    elif prior_form == "1040_with_6013_election" and own_classification is not None:
        assumptions.append(residency.prior_year_election_reason(year))
    # JF5b part 3b (P-018): the election a prior-year joint return rests on may CONTINUE (IRC
    # 6013(g)(3)) — never applied from that return alone; the fact for this year is asked for.
    rf_now = profile.residency_facts
    continuing_note: str | None = None
    if (
        prior_form == "1040_with_6013_election"
        and not (rf_now is not None and rf_now.section_6013_election is not None
                 and rf_now.section_6013_election.value is not None)
        and (_married_for_year(profile, year) or _marital(profile) is None)
        and not state.unavailable   # suspended this year (IRC 6013(g)(3)) — the residency caveat says so
    ):
        if state.goes_on is not None or conflict_note is not None and _confirmed_status(profile) == "head_of_household":
            pass   # the caveat on the choice, or the note on the filing status, says all of it
        elif election:
            # A confirmed joint status is read as the election (JF5a): say it continues, not "NOT applied".
            continuing_note = residency.prior_year_election_read_as_continuing(year)
        elif _confirmed_status(profile) == _MFJ and spouse_nonresident:
            continuing_note = residency.prior_year_election_read_as_continuing(year, confirmed_joint_candidate=True)
        else:
            continuing_note = residency.prior_year_election_continues(year)
        if continuing_note is not None:
            assumptions.append(continuing_note)
    # JF5b: an unsettled nonresident answer (a CONTRADICTION with the recorded prior year, or
    # classify's "may be WRONG") is read before anything else, the taxpayer's first.
    residency_front = _unsettled_residency_notes(
        profile, year, primary=primary, contradiction=tp_contradiction, flip_reason=tp_flip_reason,
        resident_reading=resident_reading, election=election, spouse_result=spouse_result,
        spouse_flip_reason=spouse_flip_reason, spouse_flip_alternative=spouse_flip_alternative,
        unsettled_result=residency_result if tp_unsettled and not residencies else None, other_readings=other_readings,
        residencies=residencies, other_status=other_status,
    )
    assumptions[0:0] = residency_front
    # JR1 (P-043): classify's material reasons (the recount, the residency or green-card starting date, the
    # First-Year Choice, a truncated timeline, the closer connection) are forwarded, never dropped.
    forwarded: list[str] = []
    if residency_result is not None and not election:
        shown = " ".join(assumptions)
        forwarded = [r for r in residency.material_reasons(residency_result) if r not in shown]
        assumptions.extend(forwarded)

    changes: list[str] = [*[conflict_note] * (conflict_note is not None), *residency_front, *([prior_year_check_note] if prior_year_check_note else [])]
    if residency_caveat is not None:
        changes.append(residency_caveat)
    changes.extend(forwarded)
    if continuing_note is not None:
        changes.append(continuing_note)
    if ssn_demotion_msg is not None:
        changes.append(ssn_demotion_msg)
    if nra_fica_msg is not None:
        changes.append(nra_fica_msg)
    if spouse_fica_msg is not None:
        changes.append(spouse_fica_msg)
    if income.spouse is not None and not spouse_split:
        changes.append(
            "A spouse income snapshot was provided but NOT included (marital status is unconfirmed, "
            "and married is never inferred from income data); confirming your marital status enables "
            "the MFJ/MFS spouse-split comparison and would change this estimate materially."
        )
    if salt_comparison is not None:
        changes.append(
            "Before settling the deduction, collect the other Schedule A items — " + "; ".join(_ITEMS_TO_COLLECT)
            + " — and, if the Schedule A total is more than the standard deduction, rerun with itemized_deductions "
              "set to that total (the state and local taxes line has its own limit: see the itemizing note)."
        )
    changes.extend(note for note in (salt_not_deducted, foreign_tax_note, *india_notes, no_withholding) if note is not None)
    pending = [d for d in profile.income_documents if d.status == "missing"]   # never 'not_applicable' (JW2a)
    if pending:
        kinds = ", ".join(sorted({d.kind for d in pending}))
        changes.append(f"You have unconfirmed or missing documents ({kinds}); what they show can change this estimate.")
    changes.extend(note for note in (citizen_note, unmarried_note, widowed_note, declined_note, head_note, aotc_note) if note is not None)
    figure = {s: {ln.slot: ln.amount for ln in outcomes[s].lines} for s in priced}
    own_claim = view.facts(primary).claim
    education = load_knowledge("federal", year, base_dir=knowledge_dir).tax.education_credits
    may_study = education is not None and not nonresident and not dual and own_claim < CLAIMED and any(
        s != _MFS and figure[s]["agi"] < getattr(education.aotc.phaseout, _MFJ if s == _MFJ else "other").end for s in priced)
    snapshots = [p for p in (income, income.spouse) if p is not None]
    may_pay_care = not nonresident and not dual and own_claim < CLAIMABLE and any(
        s != _MFS and (year == 2021 or figure[s]["income_tax"]) for s in priced) and any(   # 2021: refundable (IRC 21(g))
        d.dob is not None and 0 <= year - d.dob.year <= 13 and can_be_a_child(d) and d.lived_with_you is not False
        for d in view.dependents)
    with_eic = [s for s in priced if figure[s].get("eitc")]
    # An empty list of dependents means none once the status is confirmed (intake asks for both in this order).
    open_inputs = [text for is_open, text in (
        (status_assumed and not deps and own_claim < CLAIMABLE and (not nonresident or nra_dependents.answer != "no"),
         "your dependents, if you have any, with their dates of birth and SSNs"),
        (n_no_dob, "the date of birth of every dependent"),
        (may_study and not _ruled_out(profile, "1098T") and not any(p.aotc_qualified_expenses for p in snapshots),
         "Form 1098-T expenses, if somebody on the return studied"),
        (may_pay_care and not any(p.dependent_care_expenses for p in snapshots),
         "what you paid for the care of a child under 13 while you worked (dependent_care_expenses, dependent_care_persons)"),
        (not _ruled_out(profile, "1095A") and not any(p.aca_premiums or p.aca_slcsp or p.aca_aptc for p in snapshots),
         "Form 1095-A amounts, if you had health insurance from the Marketplace"),
        ("eitc_age_open" in notes and blank, f"a date of birth for the earned income credit ({' and '.join(blank)})"),
        (with_eic, f"tax-exempt interest of more than ${eic_limit - max(map(_investments, with_eic), default=0):,} (Form 1099-INT, "
                   f"box 8; it has no field here): with investment income above ${eic_limit:,} there is no earned income credit"),
    ) if is_open]
    if open_inputs:
        changes.append(f"Your credits can change with these missing inputs: {'; '.join(open_inputs)}.")
    if figure[primary].get("se_tax") and not figure[primary].get("estimated_payments"):
        changes.append("Quarterly estimated payments you already made are not in this estimate: pass them as estimated_payments, "
                       "they count in full.")
    if status_assumed and len({outcomes[s].bottom for s in priced}) > 1:
        changes.append("Confirming your filing status narrows the range"
                       + (f" ({kept} may keep a range of its own)." if kept else " to one number."))
    changes.extend(open_notes)
    changes.extend(range_notes)
    changes.extend(_benefit_changes(
        primary, outcomes[primary], figures, benefit_tp, benefit_sp, joint=_MFJ in priced,
        spouse_claims=nonresident and spouse_claims))

    # JR1 (P-043): which federal return, and whether the residency answer behind it is settled.
    # JR1 review (TR-2, TR-6): the per-year view, and the gate intake applies — a green card that started after the
    # year, or a U.S. person whose recorded visa history classify cannot read, is not a settled Form 1040.
    us_declared_now = _us_person_for_year(profile, year) is True and not residency_profile.gate_applies(profile, year)
    if election:
        residency_definitive: bool | None = True
        federal_return = "1040"
    elif residency_result is not None and not residencies:
        residency_definitive = residency_result.definitive
        federal_return = residency_result.return_form
    elif us_declared_now:
        residency_definitive, federal_return = True, "1040"
    else:
        residency_definitive, federal_return = None, "undetermined"

    if low == high:
        headline = f"Estimated bottom line: {_phrase(point)} (estimate — see assumptions)."
    elif low > 0:
        headline = f"Estimated refund between ${low:,} and ${high:,} (estimate — see assumptions)."
    elif high < 0:
        headline = f"You likely owe between ${-high:,} and ${-low:,} (estimate — see assumptions)."
    else:
        headline = f"Estimate ranges from {_phrase(low)} to {_phrase(high)} (estimate — see assumptions)."

    # A planning-only year (a pack that still rests on a draft or lacks a block) must
    # never hand back a bottom line shaped exactly like a filing-grade one. calc got
    # this treatment when the guard landed; estimate_refund is the surface an agent
    # actually leads with, so it needs it more, not less.
    marker = provisional_marker("federal", year, base_dir=knowledge_dir)
    provisional = None
    if marker is not None:
        # The first sentence of the pack's own record: which of the year's documents are final and which are drafts.
        sources = marker.reason.partition(". ")[0].rstrip(".") + "."
        provisional = {
            "status": marker.status,
            "authored": marker.authored,
            "meaning": (
                f"PROJECTION-GRADE ONLY. {sources} Some blocks of the federal {year} knowledge pack are deliberately "
                f"ABSENT — any 'NOT ESTIMATED' entries in the assumptions name real items this bottom "
                f"line omits, so read them before comparing it against a filing-grade year. Present "
                f"this as a PROJECTION, never as an estimate of a return you can file — fill_form, "
                f"verify_form and verify_filing all refuse this year."
            ),
            "still_assumed": marker.still_assumed,
        }
        assumptions = [
            f"PROJECTION, not an estimate of a filed return: this tool does not prepare the {year} return yet. {sources}",
            *assumptions,
        ]
        headline = f"PROJECTION (not filing-grade) — {headline}"

    estimate = RefundEstimate(
        label=_PROJECTION_LABEL if provisional is not None else _LABEL,
        year=year,
        filing_status_used=primary,
        status_assumed=status_assumed,
        low=low,
        high=high,
        point=point,
        headline=headline,
        composition=composition,
        comparison=comparison,
        roadmap=roadmap,
        itemizing_comparison=salt_comparison,
        provisional=provisional,
        missing_blocks=missing_blocks,
        assumptions=assumptions,
        what_would_change_it=changes,
        citations=unique_citations,
        residency_caveat=residency_caveat,
        residency_definitive=residency_definitive,
        federal_return=federal_return,
    )
    estimate._benefit_swing = outcomes[primary].public_benefit_possible - outcomes[primary].public_benefit_open
    return estimate
