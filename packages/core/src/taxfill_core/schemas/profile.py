"""Guided-intake profile schema — dev plan section 4.

The profile is the resumable record of everything the interview learns about
one taxpayer. Two design rules from the dev plan:

1. **Incremental by design.** Filing realistically spans days while users
   hunt for documents, so every section is optional; ``intake_checklist``
   (M3) looks at a partial profile and returns the *next* questions and
   required documents. An empty ``Profile()`` is valid.

2. **Every leaf answer carries provenance** — ``user_stated``,
   ``document(file, page)``, or ``computed``. Hard rule: never invent a
   value; unknown stays absent and is reported as a gap.

Disambiguation by design (section 4): the identity mailing address is the
address where the user receives mail TODAY — never a historical address.
Historical addresses live under the state footprint (they drive state
scoping), and are never auto-copied into the return's address box.
Treaty-relevant facts (visa status) are date-range *periods*, never a single
"what's your status" answer: an F-1 to H-1B transition year can still claim
a student-article treaty benefit on income earned during the student period
(see pitfall P-004 in knowledge/pitfalls.yaml).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from taxfill_core.calc import (
    FICA_DEPENDANT_STATUS_RE,
    FICA_DEPENDANTS_COVERED,
    FilingStatusInput,
    is_valid_routing_number,
)
from taxfill_core.withholding import W4Facts

T = TypeVar("T")

ProvenanceKind = Literal["user_stated", "document", "computed"]
DocumentStatus = Literal["have", "missing", "not_applicable"]
# Whose income a document reports. On a joint return each W-2/1099 belongs to
# the taxpayer or the spouse who earned it; the default is the taxpayer.
DocumentOwner = Literal["taxpayer", "spouse"]


class Provenance(BaseModel):
    """Where an answer came from: the user, a document (file + page), or a computation."""

    model_config = ConfigDict(extra="forbid")

    kind: ProvenanceKind
    file: str | None = Field(default=None, description="Workspace-relative document path (kind='document' only).")
    page: int | None = Field(default=None, ge=1, description="1-based page within the document (kind='document' only).")

    @model_validator(mode="after")
    def _check_kind_payload(self) -> "Provenance":
        if self.kind == "document":
            if not self.file:
                raise ValueError(
                    "provenance kind 'document' requires 'file' (the source document path); "
                    "add 'page' too when known"
                )
        elif self.file is not None or self.page is not None:
            raise ValueError(
                f"provenance kind '{self.kind}' must not carry 'file' or 'page' — "
                f"those belong to 'document' provenance only"
            )
        return self

    @classmethod
    def user_stated(cls) -> "Provenance":
        return cls(kind="user_stated")

    @classmethod
    def document(cls, file: str, page: int | None = None) -> "Provenance":
        return cls(kind="document", file=file, page=page)

    @classmethod
    def computed(cls) -> "Provenance":
        return cls(kind="computed")


class Answer(BaseModel, Generic[T]):
    """A leaf answer: the value plus where it came from."""

    model_config = ConfigDict(extra="forbid")

    value: T
    provenance: Provenance


class DateRange(BaseModel):
    """A closed or ongoing date range; ``end`` is None while the period is still ongoing."""

    model_config = ConfigDict(extra="forbid")

    start: date
    end: date | None = None

    @model_validator(mode="after")
    def _check_order(self) -> "DateRange":
        if self.end is not None and self.end < self.start:
            raise ValueError(f"date range end {self.end} is before start {self.start} — swap or fix the dates")
        return self


VisaSubStatus = Literal["student", "opt", "stem_opt", "cap_gap", "employment", "dependent", "other"]


# JT1c (P-023): the question Schedule 3-A (2026) asks, answered by 8 U.S.C. 1641's own categories.
QualifiedAlienStatus = Literal[
    "us_citizen", "us_national",
    # 8 U.S.C. 1641(b)(1)-(8)
    "lpr", "asylee", "refugee", "parolee_1yr", "deportation_withheld", "conditional_entrant",
    "cuban_haitian_entrant", "cofa_resident",
    # 8 U.S.C. 1641(c)(1)-(3) and (c)(4)
    "battered_alien", "t_nonimmigrant",
    "none_of_these",
]
_QUALIFIED_ALIEN_DOC = (
    "JT1c (P-023): the answer to Schedule 3-A (2026) — 'Are you or your spouse a U.S. citizen, U.S. national, or "
    "qualified alien?' — as of the DATE THE RETURN IS FILED (Treas. Reg. 1.32-4(e), T.D. 10064). A qualified alien is "
    "on 8 U.S.C. 1641's list: lpr (green-card holder), asylee (asylum GRANTED, not applied for), refugee, "
    "parolee_1yr (paroled for at least 1 year), deportation_withheld, conditional_entrant, cuban_haitian_entrant "
    "and cofa_resident are 1641(b)(1)-(8); battered_alien (the IRS decides the case) and t_nonimmigrant (T status "
    "or a pending application for it) are 1641(c). A green card or asylum applied for is not enough. Tax residency "
    "is NOT the test: an H-1B or F-1 resident alien is none_of_these. None = not asked (us_person True answers it: "
    "a citizen or green-card holder)."
)


class VisaPeriod(DateRange):
    """One period of the visa status timeline (eligibility is per-period, not per-year).

    ``sub_status`` is the H1 vocabulary the bare status string cannot carry: OPT,
    STEM OPT and cap-gap are all F-1 — the prefix rules for exempt-individual
    residency are unchanged — but they are the periods where the filer is WORKING
    full-time, whose end date sets the H-1B boundary, and whose FICA answer a
    planning session turns on. An H-1B period's start is the I-797 approval
    start date, never the offer or onboarding date.
    """

    status: str = Field(description="Immigration status during the period, e.g. 'F-1', 'H-1B', 'J-1'.")
    sub_status: VisaSubStatus | None = Field(
        default=None,
        description=(
            "What the person was DOING inside the status: student / opt / stem_opt / cap_gap "
            "(all F-1; work authorization changes, residency prefix rules do not) / employment "
            "(H-1B etc.) / dependent / other. None = not asked (older profiles load unchanged)."
        ),
    )
    provenance: Provenance

    def fica_exempt_hint(self) -> tuple[bool | None, str]:
        """(hint, why): whether this period's wages are typically FICA-exempt.

        DERIVED, never stored, so it cannot contradict the timeline. The rule is
        STATUS-based (IRC 3121(b)(19); Pub 519): F/J student periods — including
        OPT / STEM OPT / cap-gap, which are still F-1 — are exempt WHILE the
        person is a nonresident exempt individual; employment statuses are not,
        and FICA starts at the status boundary (the I-797 start date). The
        residency half of the test is classify()'s job — this hint plus that
        result feed calc op employee_fica's per-segment fica_exempt input.
        """
        f_or_j = self.status.strip().upper().startswith(("F", "J"))
        if FICA_DEPENDANT_STATUS_RE.match(self.status.strip().upper()):
            # JR1 (P-046): the dependants' classes are covered — Pub 519 (2025) p. 61.
            return False, (
                "F-2 / J-2 / M-2 / Q-3 (a spouse or child of the principal): COVERED by FICA — "
                + FICA_DEPENDANTS_COVERED + " The IRC 3121(b)(19) exemption "
                "is STATUS-based and reaches only the principal's F/J/M/Q class; confirm residency with classify()."
            )
        if self.sub_status in ("student", "opt", "stem_opt", "cap_gap") or (
            self.sub_status is None and f_or_j
        ):
            if f_or_j:
                return True, (
                    "F/J student-category period (incl. OPT/STEM OPT/cap-gap — still F-1 under immigration "
                    "law, USCIS): wages for services that carry out the visa's purpose are FICA-exempt while "
                    "a NONRESIDENT alien (IRC 3121(b)(19); Pub 519) — not once a resident alien. The "
                    "exemption is STATUS-based, not marital — a §6013(g) election does not end it. "
                    "Confirm the residency half with classify()."
                )
        if self.sub_status == "employment" or self.status.strip().upper().startswith("H"):
            return False, (
                "Employment status: FICA applies from the status boundary — for H-1B that is the I-797 "
                "approval start date, never the offer or onboarding date."
            )
        return None, (
            "No FICA rule derivable from this status/sub_status alone — decide per Pub 15/Pub 519 and "
            "pass the judgment to calc op employee_fica explicitly."
        )


class Immigration(BaseModel):
    """Immigration facts (only when applicable)."""

    model_config = ConfigDict(extra="forbid")

    visa_timeline: list[VisaPeriod] = Field(
        default_factory=list,
        description="Exact date-range periods; mid-year status changes matter for treaty eligibility (P-004).",
    )
    first_us_entry: Answer[date] | None = None


class ResidencyFacts(BaseModel):
    """Inputs to the Substantial Presence Test and exempt-individual analysis (M1)."""

    model_config = ConfigDict(extra="forbid")

    days_in_us: dict[int, Answer[int]] = Field(
        default_factory=dict,
        description="Days physically present in the US, keyed by calendar year; computed from I-94 history when provided.",
    )
    first_day_present: dict[int, Answer[date]] = Field(
        default_factory=dict,
        description=(
            "JR1 (P-043): the first day physically present in the US in a calendar year, keyed by that year "
            "(from I-94 travel history). In a year the substantial presence test is met after a year that was "
            "not a resident year, residency starts on that day (Pub 519 (2025) pp. 9-10: 'generally the first "
            "day you are present in the United States during that calendar year'), so a date after January 1 "
            "makes the year dual-status. Empty = not asked (older profiles load unchanged)."
        ),
    )
    home_country_address: Answer[str] | None = None
    home_country: Answer[Literal["canada", "mexico", "korea", "india", "other"]] | None = Field(
        default=None,
        description=(
            "Of a nonresident: the country where the home is outside the time here for school or work, not the one of the "
            "passport. On Form 1040-NR it decides whether dependents count (Pub. 519, chapter 5). None: the citizenship stands in."
        ),
    )
    section_6013_election: Answer[bool] | None = Field(
        default=None,
        description=(
            "The §6013(g)/(h) election to treat a nonresident-alien spouse as a U.S. resident (P-018). "
            "True = the couple makes it for this tax year, or made it earlier and it remains in effect; "
            "False = declined; None = not asked. Pub 519 ch. 1, Nonresident Spouse Treated as a Resident: "
            "'If you make this choice, you and your spouse are treated for income tax purposes as "
            "residents for your entire tax year' — so the residency answer becomes RESIDENT for BOTH "
            "spouses whatever the visa timeline and day counts say (IRC 6013(g)(1): 'for purposes of "
            "chapter 1 for all of such taxable year, and ... for purposes of chapter 24 (relating to wage "
            "withholding)' — not FICA, so an F/J exempt individual's social security and Medicare "
            "exemption is unchanged). The choice is JOINT and needs a spouse at year end ('If, at the end "
            "of your tax year, you are married and one spouse is a U.S. citizen or a resident alien and "
            "the other spouse is a nonresident alien, you can choose ...'), so it is recorded ONCE, here "
            "on the taxpayer's residency facts, never on Spouse.residency_facts, and it is applied only "
            "when the household is married for the year — household.marital_status 'married', or "
            "'widowed' with spouse_death_year in the tax year (Pub 519, Ending the Choice: 'The death of "
            "either spouse ends the choice, beginning with the first tax year following the year the "
            "spouse died') — or, marital status unanswered, a confirmed married_filing_jointly or "
            "married_filing_separately status (Pub 501: 'You can choose married filing separately as your "
            "filing status if you are married'); never onto a single or head-of-household figure; and never "
            "when the recorded facts show neither spouse a U.S. citizen or resident at any time in the year "
            "(IRC 6013(g)(3): the election 'shall not apply for any taxable year if neither spouse is a "
            "citizen or resident of the United States at any time during such year'; Pub 519, Suspending "
            "the Choice). "
            "Two choices share this fact: IRC 6013(g) (a nonresident spouse at year end) — 'You must file "
            "a joint income tax return for the year you make the choice, but you and your spouse can file "
            "joint or separate returns in later years' — and IRC 6013(h) (the dual-status year: both "
            "spouses U.S. citizens or residents at year end, one a nonresident at the start) — 'You and "
            "your spouse must file a joint return for the year of the choice' and 'Neither you nor your "
            "spouse can make this choice for any later tax year' (Pub 519 ch. 1, Choosing Resident Alien "
            "Status), so True in a later year means a continuing 6013(g) election."
        ),
    )


class Identity(BaseModel):
    """Who is filing."""

    model_config = ConfigDict(extra="forbid")

    name: Answer[str] | None = None
    tax_id: Answer[str] | None = Field(default=None, description="SSN or ITIN.")
    dob: Answer[date] | None = None
    us_person: Answer[bool] | None = Field(
        default=None,
        description=(
            "True if a U.S. citizen or lawful permanent resident (green-card holder) — a U.S. tax "
            "resident, never a Form 1040-NR filer, and all filing statuses are available. A "
            "green-card holder's FIRST green-card year can still be dual-status (JR1, P-043; Pub 519 "
            "(2025) p. 10: the residency starting date is the first day present as a lawful permanent "
            "resident, or the substantial presence test's starting date if earlier) — record lpr_start "
            "beside any visa timeline. False routes to the immigration section and residency "
            "determination. None means not yet asked (intake gates on it)."
        ),
    )
    lpr_start: Answer[date] | None = Field(
        default=None,
        description=(
            "JR1 (P-043): the first day as a lawful permanent resident (the green card's 'Resident Since' "
            "date) — only for a us_person who is a green-card holder, not a citizen. A start inside the tax "
            "year with no earlier residency can make the year dual-status (NOT supported by taxfill); a start "
            "after the tax year means the green card test does not reach that year. None = not asked "
            "(older profiles load unchanged)."
        ),
    )
    citizenship_country: Answer[str] | None = Field(
        default=None,
        description=(
            "Country of citizenship (e.g. 'China', 'India') — drives the per-country tax-treaty "
            "benefit lookup (knowledge/treaties/) and the estimate's treaty cross-check. Treaty "
            "eligibility technically follows RESIDENCE in the treaty country immediately before "
            "US entry, which usually matches citizenship for students/scholars — confirm with "
            "the user when the two differ. None means not yet asked."
        ),
    )
    qualified_alien_status: Answer[QualifiedAlienStatus] | None = Field(default=None, description=_QUALIFIED_ALIEN_DOC)
    claimed_as_dependent: Answer[bool] | None = Field(
        default=None,
        description=(
            "True when another person, a parent for example, CAN claim you as a dependent for the tax year, whether "
            "they do or not (Form 1040: 'Someone can claim you as a dependent'). The standard deduction is then "
            "limited (IRC 63(c)(5)), and there is no earned income credit without a child and no credit for "
            "dependents of your own. None = not recorded."
        ),
    )
    claimant_has_to_file: Answer[bool] | None = Field(
        default=None,
        description=(
            "Beside claimed_as_dependent=True: whether that person has to file a return, or files for more than a refund of "
            "withheld or estimated tax. If not, only your standard deduction is limited (IRC 152(b)(1))."
        ),
    )
    claimed_on_another_return: Answer[bool] | None = Field(
        default=None,
        description=(
            "Beside claimed_as_dependent=True: whether that person does claim you. Then the education credit and the student "
            "loan interest are not yours (IRC 25A(g)(3), 221(c))."
        ),
    )
    eic_child_of_another: Answer[bool] | None = Field(
        default=None,
        description=(
            "Whether you count as somebody else's qualifying child for the earned income credit: a parent or relative, for "
            "example, with whom you lived for more than half of the year while under 19, or under 24 and a full-time student. "
            "Then you have no such credit (IRC 32(c)(1)(B)), unless eic_other_has_to_file is False."
        ),
    )
    eic_other_has_to_file: Answer[bool] | None = Field(
        default=None,
        description=(
            "Beside eic_child_of_another=True: whether that person has to file, or files for more than a refund of withheld or "
            "estimated tax (Instructions for Form 1040, line 27a, Step 3)."
        ),
    )
    blind: Answer[bool] | None = Field(
        default=None,
        description=(
            "True when you were blind at the end of the tax year (Form 1040, line 12d): totally, or with an eye doctor's "
            "statement that you cannot see better than 20/200 in the better eye with glasses or that your field of vision "
            "is 20 degrees or less. It raises the standard deduction (IRC 63(f)(2)). None = not recorded."
        ),
    )
    mailing_address: Answer[str] | None = Field(
        default=None,
        description=(
            "The address where the user receives mail TODAY — not where they lived "
            "during the tax year; the IRS sends bills and notices here (pitfall P-002). "
            "Historical addresses belong in state_footprint."
        ),
    )


class Dependent(BaseModel):
    """One dependent (household section)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    relationship: str | None = Field(
        default=None,
        description=(
            "To the filer, in a word: child, stepchild, foster_child, grandchild, sibling, niece, nephew, parent, "
            "grandparent, aunt, uncle, cousin, friend, partner, partner's child, roommate, other (no relative). The refund "
            "estimate gives a parent, grandparent, aunt, uncle or in-law the credit for other dependents only, and a cousin, "
            "friend, partner, partner's child, roommate or other too, as a member of the household; a stepchild is the child "
            "of a husband or wife. Any other word, like other_relative, leaves it open, and the range holds both."
        ),
    )
    dob: date | None = None
    has_ssn: bool | None = Field(
        default=None,
        description=(
            "True when the dependent has a work-eligible SSN (required for the Child Tax "
            "Credit and to count as an EITC qualifying child); False for ITIN/ATIN "
            "dependents (still eligible for the $500 ODC); None = not asked."
        ),
    )
    is_us_citizen_national_or_resident: bool | None = Field(
        default=None,
        description=(
            "The §152(b)(3) gate: a dependent must be a U.S. citizen, national or resident (or a "
            "resident of Canada/Mexico) — an NRA partner or relative abroad CANNOT be claimed no "
            "matter how much support was paid, which is exactly the mistake a no-experience filer "
            "makes after reading 'qualifying relative'. False = none of the three (excluded from every "
            "credit with a disclosure). Somebody who meets the gate only by living in Canada or Mexico is True here "
            "and True in only_resident_of_canada_or_mexico: a dependent who brings neither the child tax credit nor "
            "the credit for other dependents (Instructions for Schedule 8812). True also for an adopted "
            "child who lived all year in the household of a U.S. citizen or national (§152(b)(3)(B)); None = not "
            "asked (counted as before)."
        ),
    )
    lived_with_you: bool | None = Field(
        default=None,
        description=(
            "True when this person lived with you for more than half of the tax year (Form 1040, Dependents, row 5). Time "
            "away at school, in hospital, on holiday or in military service counts as time at home. For somebody who was born, "
            "adopted, placed with you or died in the year, only the time from then or until then counts: more than half of it is "
            "enough (Instructions for Form 1040, Exceptions to time lived with you). A child who did not brings no earned income "
            "credit (IRC 32(c)(3)) and no head of household status, and the child tax credit only with the other "
            "parent's Form 8332 (IRC 152(e)). A cousin, friend or partner who did not is no dependent. None = not recorded."
        ),
    )
    full_time_student: bool | None = Field(
        default=None,
        description=(
            "True when this person was enrolled full time at a school in any part of five calendar months of the tax year "
            "(Form 1040, Dependents, row 6). A child of 19 to 23 counts for the earned income credit only then (IRC "
            "152(c)(3)(A)(ii)). None = not recorded."
        ),
    )
    permanently_disabled: bool | None = Field(
        default=None,
        description=(
            "True when this person is permanently and totally disabled: unable to do any substantial gainful activity, and a "
            "doctor has found that it lasts at least a year or can lead to death (Form 1040, Dependents, row 6). A child then "
            "counts for the earned income credit at any age (IRC 152(c)(3)(B)). None = not recorded."
        ),
    )
    only_resident_of_canada_or_mexico: bool | None = Field(
        default=None,
        description=(
            "Beside is_us_citizen_national_or_resident=True: True when the person meets that gate only "
            "by living in Canada or Mexico. Such a dependent brings no Child Tax Credit and no $500 "
            "credit, which are for a U.S. citizen, national or resident alien. None = not asked."
        ),
    )
    # The rest of the official test, one fact each, under the names the return calculator gives its questions. Instructions
    # for Form 1040 (2025), Who Qualifies as Your Dependent, pp. 17-21. None: not recorded, and the likely answer is taken.
    can_be_claimed: bool | None = Field(
        default=None,
        description=(
            "Whether you can be the one who lists this person. Rules decide it, not who lists the person first: a parent "
            "with whom the child lived more nights comes first, after the same number of nights the one with the higher AGI, "
            "and any other relative only when no parent claims the child and their own AGI is higher (IRC 152(c)(4)). For your "
            "child who lived elsewhere: True with the other parent's signed Form 8332. That form counts for a parent only: for a "
            "foster child, or a stepchild on your return without the child's parent, who lived elsewhere, True means that the "
            "child is nobody's qualifying child (IRC 152(d)(1)(D))."
        ),
    )
    released_to_other_parent: bool | None = Field(
        default=None,
        description=(
            "True when you let the child's other parent claim this child by Form 8332 or a similar statement. The other "
            "parent then has the child tax credit; head of household, the earned income credit and the child care credit "
            "stay with you, where the child lived (IRC 152(e))."
        ),
    )
    who_comes_first: Literal["other_parent_first", "relative_first", "neither"] | None = Field(
        default=None,
        description=(
            "Beside can_be_claimed=False, for your own child who lived with you, without Form 8332: 'other_parent_first' (both of you list the "
            "child, who lived longer with the other parent, or the same time and that parent's AGI is higher), 'relative_first' "
            "(you leave the child to a relative in your home with a higher AGI), 'neither' (somebody else listed the child "
            "without such a reason: the child stays yours). For a stepchild who lived with you, on your return without the child's "
            "parent, beside released_to_other_parent=True: whether a parent comes first ('other_parent_first': one with whom the child "
            "lived for more than half of the year uses the child for head of household, the earned income credit or the credit for care, "
            "or does not but has the same AGI or a higher one; whether that parent would get any of these does not matter), another person with a higher AGI ('relative_first'), or nobody ('neither'). A stepparent "
            "is no parent for that rule (IRC 152(c)(4))."
        ),
    )
    joint_return: bool | None = Field(
        default=None,
        description=(
            "True when this person files a joint return with a husband or wife, and not only to get withheld or estimated tax "
            "back: then no dependent (IRC 152(b)(2))."
        ),
    )
    supports_self: bool | None = Field(
        default=None,
        description="True when this person paid for more than half of their own support: then no qualifying child (IRC 152(c)(1)(D)).",
    )
    placed_by_agency: bool | None = Field(
        default=None,
        description=(
            "Of a foster child: placed with you by an agency or a court. False: a child whom the parents left with you is no "
            "foster child for taxes, only a member of the household (IRC 152(f)(1)(C))."
        ),
    )
    lived_all_year: bool | None = Field(
        default=None,
        description=(
            "Whether this person lived in your home all year; of a person who was born or died in the year, all of that time. A "
            "cousin, friend or partner is a dependent only then (IRC 152(d)(2)(H)), and a child opens the status of a "
            "qualifying surviving spouse only then."
        ),
    )
    income_under_limit: bool | None = Field(
        default=None,
        description=(
            "Of anybody who is not your qualifying child (a parent, or a child of 19 or older who is no student): whether their "
            "own taxable income was under the limit of the year (IRC 152(d)(1)(B); 2025: $5,200, 2026: $5,300)."
        ),
    )
    paid_most_support: bool | None = Field(
        default=None,
        description="Of the same people: whether you paid for more than half of their support (IRC 152(d)(1)(C)).",
    )
    multiple_support: bool | None = Field(
        default=None,
        description=(
            "Beside paid_most_support=False: several of you together paid more than half, nobody alone, you more than 10%, and "
            "the others sign that you claim the person (Form 2120, IRC 152(d)(3)). The person is your dependent and brings the "
            "$500 credit, and never head of household."
        ),
    )
    paid_home_cost: bool | None = Field(
        default=None,
        description=(
            "Of your father or mother who did not live with you: whether you paid more than half the cost of their own main "
            "home all year. Then a dependent parent makes you head of household (IRC 2(b)(1)(B))."
        ),
    )
    provenance: Provenance


class Spouse(BaseModel):
    """The spouse as a full second taxpayer (married-filing-jointly or -separately).

    A joint return is two people on one form: the spouse has their own identity
    (name, SSN/ITIN, DOB), their own income documents (tagged ``owner='spouse'``
    in ``income_documents``), and — when an NRA spouse is involved — their own
    immigration and residency facts. Treating an NRA spouse as a U.S. resident to
    file jointly is the §6013(g)/(h) election (worldwide income becomes taxable).
    The election is a joint choice that makes BOTH spouses residents, so it is
    recorded once, on the taxpayer's ``Profile.residency_facts.section_6013_election``
    (P-018) — a copy on ``Spouse.residency_facts`` is refused, never a second
    source of truth.
    """

    model_config = ConfigDict(extra="forbid")

    name: Answer[str] | None = None
    tax_id: Answer[str] | None = Field(
        default=None,
        description=(
            "Spouse's SSN or ITIN. The answer 'NRA' records a spouse who has no SSN or ITIN and "
            "needs none (a married-filing-separately return); on the FORM that literal goes in "
            "the MFS entry space below the filing status checkboxes, never in the spouse-SSN box "
            "(P-026: the filler refuses it on every identifying-number line)."
        ),
    )
    dob: Answer[date] | None = None
    us_person: Answer[bool] | None = Field(
        default=None,
        description=(
            "True if the spouse is a U.S. citizen or lawful permanent resident — mirrors "
            "Identity.us_person. Gates whether the spouse needs the Substantial Presence Test / "
            "visa path at all and whether a §6013(g)/(h) election (treating an NRA spouse as a "
            "U.S. resident to file jointly) even arises. None means not yet asked."
        ),
    )
    immigration: Immigration | None = Field(
        default=None, description="Spouse's visa timeline — drives the NRA-spouse §6013(g)/(h) decision."
    )
    qualified_alien_status: Answer[QualifiedAlienStatus] | None = Field(
        default=None, description="The spouse's own answer; mirrors Identity.qualified_alien_status. " + _QUALIFIED_ALIEN_DOC
    )
    claimed_as_dependent: Answer[bool] | None = Field(
        default=None,
        description=(
            "The spouse's own answer; mirrors Identity.claimed_as_dependent. It limits the spouse's separate return. "
            "Nobody can claim a person who files a joint return, unless that return is filed only to get withheld or "
            "estimated tax back (Instructions for Form 1040, line 12a)."
        ),
    )
    blind: Answer[bool] | None = Field(
        default=None,
        description="The spouse's own answer; mirrors Identity.blind. It counts on a joint return and on the spouse's own.",
    )
    residency_facts: ResidencyFacts | None = None

    @model_validator(mode="after")
    def _election_lives_on_the_taxpayer(self) -> "Spouse":
        if self.residency_facts is not None and self.residency_facts.section_6013_election is not None:
            raise ValueError(
                "household.spouse.residency_facts.section_6013_election is not where the §6013(g)/(h) "
                "election is recorded — the choice is joint and makes BOTH spouses residents for the whole "
                "year (Pub 519 ch. 1), so record it once as residency_facts.section_6013_election on the "
                "taxpayer's profile and leave the spouse's copy unset"
            )
        return self


class OtherTaxpayer(BaseModel):
    """Another taxpayer in the SAME household who files their own return (H2, N-2).

    The modal international-student household is an unmarried couple: two
    returns, one rent, one budget. Modeling the second person is what lets the
    product SAY three things agents otherwise carry in their heads: you file
    separately; an NRA partner cannot be claimed as a dependent (§152(b)(3));
    and marrying mid-plan opens the §6013(g)/(h) election — which
    compare_scenarios can price as a what-if TODAY.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    relationship: Literal["unmarried_partner", "roommate", "relative", "other"]
    us_person: bool | None = Field(
        default=None,
        description="Their own citizen/resident answer (None = not asked); drives the dependent guard note.",
    )
    note: str = Field(default="", description="Free context, e.g. 'NRA (J-1 scholar), files 1040-NR'.")
    provenance: Provenance


class Household(BaseModel):
    """Filing-status facts, the chosen filing status, the spouse, and dependents."""

    model_config = ConfigDict(extra="forbid")

    marital_status: Answer[Literal["married", "unmarried", "widowed"]] | None = Field(
        default=None,
        description=(
            "Marital status on Dec 31 of the tax year — a closed, machine-checkable FACT, not "
            "the filing status. 'married' opens MFJ/MFS; 'unmarried' opens single/HOH; "
            "'widowed' opens the qualifying-surviving-spouse path (with a dependent child and a "
            "recent spouse death)."
        ),
    )
    hoh_qualifying_person: Answer[bool] | None = Field(
        default=None,
        description=(
            "Head-of-household FACT: True when the taxpayer paid more than half the cost of "
            "keeping up a home for a qualifying person (e.g. a child or dependent relative) who "
            "lived with them more than half the year. The whole test in one answer: it is taken as "
            "it is, unless the people recorded in dependents speak against it. None means not yet asked."
        ),
    )
    spouse_death_year: Answer[int] | None = Field(
        default=None,
        description=(
            "Qualifying-surviving-spouse FACT: the calendar year the spouse died. QSS is "
            "available for the two tax years AFTER the year of death (the year of death itself "
            "is normally a joint-return year). None means not asked / not applicable."
        ),
    )
    spouse_died_on: Answer[date] | None = Field(
        default=None,
        description=(
            "The day the spouse died, when it was in the tax year. A person counts as 65 from the day before the 65th "
            "birthday, and only if that day came before the death (Pub. 501)."
        ),
    )
    paid_home_cost: Answer[bool] | None = Field(
        default=None,
        description=(
            "Whether you paid more than half the cost of keeping up your own home (rent, mortgage interest, property tax, "
            "insurance, repairs, utilities, food eaten there; public aid counts as paid by others). With the people in "
            "dependents it decides head of household, so hoh_qualifying_person need not be judged by hand."
        ),
    )
    apart_last_six_months: Answer[bool] | None = Field(
        default=None,
        description=(
            "Of a married person: whether the spouse's home was somewhere else for all of the last six months of the year. Time "
            "away for work, school or illness is not living apart. With your child at home you then count as unmarried (IRC 7703(b)) and can "
            "have the earned income credit without a joint return (IRC 32(d)(2)(B))."
        ),
    )
    maintained_home_for_dependent_child: Answer[bool] | None = Field(
        default=None,
        description=(
            "Qualifying-surviving-spouse FACT: True when the taxpayer paid more than half the "
            "cost of keeping up the main home of a dependent child for the year. Required (with "
            "spouse_death_year) for the qualifying_surviving_spouse status; None means not asked."
        ),
    )
    spouses_lived_apart_all_year: Answer[bool] | None = Field(
        default=None,
        description=(
            "Separate-return FACT (IRC 86(c)(1)(C)(ii), JF2.5): True when you and your spouse lived apart "
            "at ALL times during the tax year. A married individual who does not file a joint return and "
            "did NOT live apart at all times has a $0 base amount for taxable Social Security; one who did "
            "uses the $25,000 of IRC 86(c)(1)(A). True, with a child who lived with you, also gives the earned income "
            "credit without a joint return, from 2021 (IRC 32(d)(2)(B)). Unanswered, a separate figure assumes you did "
            "not."
        ),
    )
    other_taxpayers: list[OtherTaxpayer] = Field(
        default_factory=list,
        description="Other people in the household who file their OWN returns (unmarried partner, roommate).",
    )
    no_other_taxpayers: Answer[bool] | None = Field(
        default=None,
        description=(
            "True = the filer confirmed nobody else in the household files their own return; None = "
            "not asked. The sentinel that lets an empty other_taxpayers list mean 'none' instead of "
            "'never asked' (the same ambiguity StateFootprintYear's sentinels resolve)."
        ),
    )
    filing_status: Answer[FilingStatusInput] | None = Field(
        default=None,
        description=(
            "The CHOSEN federal filing status. 'Married' is not a status: a married couple "
            "elects married_filing_jointly or married_filing_separately (a position with "
            "dollar consequences, decided in the positions step). Nonresident-alien (1040-NR) "
            "filers cannot use married_filing_jointly or head_of_household — the residency "
            "result gates which statuses are offered."
        ),
    )
    spouse: Spouse | None = Field(
        default=None,
        description="The spouse as a second taxpayer; present on a married_filing_jointly or _separately return.",
    )
    dependents: list[Dependent] = Field(default_factory=list)


class ResidencePeriod(DateRange):
    """Where the user LIVED for a date range (drives state residency classification)."""

    state: str = Field(description="Two-letter state/territory code, e.g. 'CA', or 'ABROAD'.")
    provenance: Provenance


class WorkPeriod(DateRange):
    """Where the user WORKED for a date range; remote vs on-site matters for state sourcing."""

    state: str = Field(description="Two-letter state/territory code, e.g. 'CA', or 'ABROAD' — where the WORK was performed.")
    remote: bool | None = Field(default=None, description="True if the work was performed remotely.")
    employer_state: str | None = Field(
        default=None,
        description=(
            "Where the EMPLOYER sits when that differs from where the work was performed — the "
            "remote-work trap: a convenience-of-the-employer state (NY, DE, NE, PA, ...) can source "
            "remote wages to the employer's state, creating a second state return the worked-state "
            "answer alone never reveals. None = same as `state` / not asked."
        ),
    )
    provenance: Provenance


class StateFootprintYear(BaseModel):
    """Lived/worked date ranges for one tax year.

    An empty ``lived`` or ``worked`` list is AMBIGUOUS on its own — it can mean
    "not asked yet" or "genuinely none". The sentinels below resolve it: intake
    keeps asking until each dimension is either populated or explicitly denied,
    so a partial answer can never silently pass for a complete one, and a filer
    with no US residence or no US work can still terminate the interview.
    """

    model_config = ConfigDict(extra="forbid")

    lived: list[ResidencePeriod] = Field(default_factory=list)
    worked: list[WorkPeriod] = Field(default_factory=list)
    no_us_residence: bool | None = Field(
        default=None,
        description=(
            "True = the filer confirmed they had NO US residence at any point in this year "
            "(lived abroad all year); None = not asked. Set it instead of leaving `lived` "
            "ambiguously empty."
        ),
    )
    no_us_work: bool | None = Field(
        default=None,
        description=(
            "True = the filer confirmed NO US work in this year (no job, or worked only "
            "abroad); None = not asked. Set it instead of leaving `worked` ambiguously empty."
        ),
    )

    def is_complete(self) -> bool:
        """Both dimensions answered: each is populated or explicitly denied."""
        return bool(self.lived or self.no_us_residence) and bool(self.worked or self.no_us_work)


class IncomeDocument(BaseModel):
    """One entry of the income document inventory (W-2, 1099-NEC, 1098-T, K-1, ...)."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(description="Document kind, e.g. 'W-2', '1099-NEC', '1099-INT', '1098-T', 'K-1'.")
    status: DocumentStatus
    file: str | None = Field(default=None, description="Workspace-relative path once the document is collected.")
    owner: DocumentOwner = Field(
        default="taxpayer",
        description="Whose income this document reports — on a joint return each document is tagged to the taxpayer or the spouse who earned it.",
    )
    provenance: Provenance


class Banking(BaseModel):
    """Direct deposit / payment account; the routing number is checksum-validated at intake."""

    model_config = ConfigDict(extra="forbid")

    routing_number: Answer[str]
    account_number: Answer[str]
    account_type: Literal["checking", "savings"] | None = None

    @model_validator(mode="after")
    def _check_routing(self) -> "Banking":
        # Deliberately does NOT echo the submitted value (PII-safe errors).
        if not is_valid_routing_number(self.routing_number.value):
            raise ValueError(
                "routing_number failed ABA validation (must be exactly 9 digits with a "
                "valid checksum) — re-read it from the bottom-left of a check or the "
                "bank's official website and resubmit digits only"
            )
        return self


# The return filed for an earlier year (PriorFilings.return_forms; JF5b, P-018).
PriorReturnForm = Literal["1040", "1040-NR", "dual_status", "1040_with_6013_election", "not_filed"]


class PriorFilings(BaseModel):
    """Which years were filed before, plus late-filing context.

    ``prior_year_agi`` / ``prior_year_total_tax`` feed the §6654 estimated-tax
    safe harbor (calc op ``estimated_tax_safe_harbor``): the required annual
    payment is the smaller of 90% of the current year's tax and 100% of the
    prior year's (110% when prior AGI is high) — so a mid-year planning session
    cannot answer "am I withholding enough?" without these two figures. Both
    come straight off the prior-year Form 1040 (the lines ``form_lines`` records as ``f1040.agi`` and
    ``f1040.total_tax`` for that year). New fields default None, so profiles saved before they existed
    still load.
    """

    model_config = ConfigDict(extra="forbid")

    filed_years: Answer[list[int]] | None = None
    late_filing_context: Answer[str] | None = None
    prior_year_agi: Answer[int] | None = Field(
        default=None,
        description="The PRIOR year's AGI (that return's Form 1040 AGI line, form_lines f1040.agi) — drives the "
                    "110%-vs-100% safe-harbor tier.",
    )
    prior_year_total_tax: Answer[int] | None = Field(
        default=None,
        description="The PRIOR year's total tax (that return's Form 1040 total-tax line, form_lines f1040.total_tax) "
                    "— the base the safe-harbor percentage applies to.",
    )
    return_forms: dict[int, Answer[PriorReturnForm]] = Field(
        default_factory=dict,
        description=(
            "Which federal return was filed for each earlier year, keyed by that year (JF5b, P-018): '1040' "
            "(a resident's return for the whole year), '1040-NR' (a nonresident's), 'dual_status' (a split year: "
            "a Form 1040 with a Form 1040-NR statement, or the reverse), '1040_with_6013_election' (a joint "
            "Form 1040 made under the §6013(g)/(h) election to treat a nonresident spouse as a resident), or "
            "'not_filed'. The residency classifier reads ONLY the entry for the year before the tax year — "
            "IRC 7701(b)(2)(A)(i) starts residency partway through a year only for an alien who 'was not a "
            "resident of the United States at any time during the preceding calendar year', and Treas. Reg. "
            "301.7701(b)-4(e)(1): 'An alien individual who was a United States resident during any part of "
            "the preceding calendar year and who is a United States resident for any part of the current year "
            "will be considered to be taxable as a resident at the beginning of the current year.' So '1040' "
            "and 'dual_status' read as a prior-year resident, '1040-NR' as not, and 'not_filed' and "
            "'1040_with_6013_election' as unknown (not filing says nothing about residency, and whether an "
            "election year counts for that rule is not settled). The form is evidence, not the test "
            "(IRC 7701(b)(1)(A): a resident 'if (and only if)' a residency test is met). Never inferred from "
            "filed_years."
        ),
    )


class EmployerDeferral(BaseModel):
    """One employer plan's elective deferrals for the year (JP2): 402(g) is ONE limit across every
    employer, so a job change needs the old plan's figure too (calc op elective_deferral_room)."""

    model_config = ConfigDict(extra="forbid")

    employer: str = Field(description="The employer sponsoring the plan.")
    pretax: int = Field(default=0, ge=0, description="Pre-tax elective deferrals to this plan (W-2 box 12 code D).")
    roth: int = Field(default=0, ge=0, description="Roth elective deferrals to this plan (W-2 box 12 code AA).")
    provenance: Provenance


class RetirementContributionsYear(BaseModel):
    """Elective deferrals / contributions for one year, split by TAX CHARACTER (N-11, N-15).

    The Roth-vs-pre-tax split is a fact agents kept carrying in their heads
    ("this portion is Roth and the rest is pre-tax") and re-stating on every
    revision: pre-tax 401(k) dollars lower W-2 box 1 today, Roth dollars do
    not, and the two move every MAGI test differently (calc op ``magi_ladder``).
    The calc ops (``contribution_limits`` / ``ira_contribution_eligibility`` /
    ``marginal_dollar_savings``) take explicit arguments — this section just
    PERSISTS the split so a revised number re-runs scenarios instead of a
    memory. For a CLOSED year the actuals come off the W-2 (box 12 codes D/AA,
    W) — this section is for the planning year's elections.
    """

    model_config = ConfigDict(extra="forbid")

    pretax_401k: Answer[int] | None = Field(
        default=None, description="Traditional (pre-tax) elective deferral for the year (W-2 box 12 code D).")
    roth_401k: Answer[int] | None = Field(
        default=None, description="Roth 401(k) elective deferral for the year (W-2 box 12 code AA) — shares the 402(g) limit with pre-tax.")
    traditional_ira: Answer[int] | None = Field(
        default=None, description="Traditional IRA contribution for the year (deductibility depends on employer-plan coverage + MAGI).")
    roth_ira: Answer[int] | None = Field(
        default=None,
        description=(
            "Roth IRA contribution for the year. Record it only AFTER calc op ira_contribution_eligibility "
            "confirms the MAGI phase-out — an ineligible contribution accrues a 6%-per-year excise until fixed."
        ),
    )
    hsa: Answer[int] | None = Field(
        default=None, description="HSA contribution for the year (limit depends on the COVERAGE TIER — see contribution_limits).")
    deferrals_by_employer: list[EmployerDeferral] = Field(
        default_factory=list,
        description=(
            "The year's elective deferrals split by EMPLOYER (JP2) — after a job change the new plan cannot see "
            "the old plan's deferrals, but 402(g) counts both; the input calc op elective_deferral_room takes."
        ),
    )


class DeductionsAndPaymentsYear(BaseModel):
    """One tax year's answers to the deductions-and-payments part of the interview (JW2a, walkthrough P1-06).

    Each field holds the filer's answer IN WORDS, with amounts as printed — "none" and "unknown" are answers
    (they end the question); a field left None was never asked. The dollar figures go to the tools as their own
    inputs (estimate_refund's other_state_local_taxes / itemized_deductions / federal_withholding /
    estimated_payments / foreign_tax_paid, the calc ops): this section records that the question was put and what came back, so
    intake's ready_to_fill can wait for it. Every field is optional, so a profile saved before this section
    existed still loads.
    """

    model_config = ConfigDict(extra="forbid")

    # Asked of every filer.
    itemizable_items: Answer[str] | None = Field(
        default=None,
        description="State and local taxes beyond W-2 box 17 (state disability or family leave amounts, local "
                    "income tax, state estimated payments, the value-based part of a vehicle licence fee), real "
                    "estate tax, home mortgage interest, gifts to charity, large medical costs — what was paid.")
    estimated_payments: Answer[str] | None = Field(
        default=None, description="Estimated tax payments for the year, federal and state: dates and amounts.")
    extension: Answer[str] | None = Field(
        default=None,
        description="Whether an extension was filed (federal Form 4868, a state one) and any payment made with it.")
    prior_year_overpayment_applied: Answer[str] | None = Field(
        default=None,
        description="Any prior-year overpayment applied to this year's estimated tax, federal and state.")
    # Asked when the document inventory holds the kind named.
    w2_box14: Answer[str] | None = Field(
        default=None, description="A W-2: each box 14 label and amount (state disability, family leave, ...).")
    hsa_coverage: Answer[str] | None = Field(
        default=None,
        description="A W-2: whether box 12 shows code W and, if so, the months of high-deductible health plan "
                    "coverage and the tier (self-only or family).")
    ira_basis: Answer[str] | None = Field(
        default=None,
        description="A 1099-R or Form 5498: IRA basis (nondeductible contributions), every other traditional, "
                    "SEP or SIMPLE IRA, and their total value on December 31.")
    employer_stock_sales: Answer[str] | None = Field(
        default=None,
        description="A 1099-B: whether any sale is employer stock (RSUs, an ESPP, options) and whether Form 3922 "
                    "/ Form 3921 and the vesting or purchase records are in hand.")
    dividend_boxes: Answer[str] | None = Field(
        default=None,
        description="A 1099-DIV: box 5 (Section 199A dividends) and box 7 (foreign tax paid).")

    @model_validator(mode="after")
    def _answers_are_not_blank(self) -> "DeductionsAndPaymentsYear":
        for name in type(self).model_fields:
            answer = getattr(self, name)
            if answer is not None and not str(answer.value).strip():
                raise ValueError(
                    f"deductions_and_payments.{name}: a blank answer records nothing — write 'none' or 'unknown', "
                    f"or leave the field out until it is asked")
        return self


class PayrollDeductions(BaseModel):
    """What one job takes out of each paycheck, by TAX CHARACTER (JP3a) — the facts that turn gross pay into
    W-2 boxes 1, 3 and 5. Pre-tax amounts lower box 1 (and, except the 401(k) and 403(b), boxes 3 and 5 too); post-tax
    amounts lower nothing. Per pay period, in dollars and cents as the stub prints them."""

    model_config = ConfigDict(extra="forbid")

    pretax_401k: Decimal = Field(default=Decimal(0), ge=0, description="Pre-tax elective deferral (W-2 box 12 D).")
    section_125: Decimal = Field(
        default=Decimal(0), ge=0, description="Cafeteria-plan premiums (health, dental, vision) under IRC 125.")
    hsa_cafeteria: Decimal = Field(
        default=Decimal(0), ge=0, description="HSA contributions through the cafeteria plan (W-2 box 12 W).")
    health_fsa: Decimal = Field(default=Decimal(0), ge=0, description="Health FSA salary reduction.")
    dependent_care_fsa: Decimal = Field(
        default=Decimal(0), ge=0, description="Dependent care FSA (W-2 box 10; IRC 129).")
    commuter_132f: Decimal = Field(
        default=Decimal(0), ge=0, description="Qualified transportation fringe salary reduction (IRC 132(f)).")
    roth_401k: Decimal = Field(default=Decimal(0), ge=0, description="POST-tax: Roth elective deferral (box 12 AA).")
    after_tax_401k: Decimal = Field(default=Decimal(0), ge=0, description="POST-tax: after-tax plan contribution.")
    plan_loan_repayment: Decimal = Field(default=Decimal(0), ge=0, description="POST-tax: 401(k) loan repayment.")
    pretax_403b: Decimal = Field(
        default=Decimal(0), ge=0, description="Pre-tax elective deferral to a 403(b) plan (W-2 box 12 E).")
    roth_403b: Decimal = Field(
        default=Decimal(0), ge=0, description="POST-tax: Roth elective deferral to a 403(b) plan (box 12 BB).")

    @model_serializer(mode="wrap")
    def _omit_an_absent_403b(self, handler: SerializerFunctionWrapHandler):
        # The output freeze: a record without a 403(b) is written as it always was. No return annotation, so that the
        # JSON schema keeps the fields.
        data = handler(self)
        for name in ("pretax_403b", "roth_403b"):
            if not getattr(self, name):
                data.pop(name, None)
        return data


class EmploymentRecord(BaseModel):
    """One job in one tax year (JP3a): the payroll facts a paystub shows and a projection needs."""

    model_config = ConfigDict(extra="forbid")

    employer: str = Field(description="A label for the employer.")
    start: date | None = Field(default=None, description="First day of employment in the year (None: all year).")
    end: date | None = Field(default=None, description="Last day of employment (None: still employed).")
    pay_frequency: Literal["weekly", "biweekly", "semimonthly", "monthly", "quarterly", "semiannually", "annually",
                           "daily"] | None = None
    first_pay_date: date | None = Field(
        default=None, description="The year's first pay date at this job — the W-2 counts checks by PAY date.")
    gross_per_period: Decimal | None = Field(default=None, ge=0, description="Regular gross pay per period.")
    w4: W4Facts | None = Field(default=None, description="The Form W-4 on file (calc op withholding_projection).")
    deductions_per_period: PayrollDeductions = Field(default_factory=PayrollDeductions)
    provenance: Provenance

    @model_validator(mode="after")
    def _dates_in_order(self) -> "EmploymentRecord":
        if self.start and self.end and self.end < self.start:
            raise ValueError(f"employment at {self.employer}: end {self.end} is before start {self.start}")
        if self.first_pay_date and self.end and self.first_pay_date > self.end + timedelta(days=45):
            raise ValueError(f"employment at {self.employer}: first_pay_date {self.first_pay_date} is long after end "
                             f"{self.end} — re-read the stub")
        return self


class Profile(BaseModel):
    """The whole intake profile. Every section is optional — intake fills it incrementally."""

    model_config = ConfigDict(extra="forbid")

    identity: Identity | None = None
    immigration: Immigration | None = None
    residency_facts: ResidencyFacts | None = None
    household: Household | None = None
    state_footprint: dict[int, StateFootprintYear] = Field(
        default_factory=dict,
        description="Lived/worked date ranges keyed by tax year.",
    )
    income_documents: list[IncomeDocument] = Field(default_factory=list)
    retirement_contributions: dict[int, RetirementContributionsYear] = Field(
        default_factory=dict,
        description="Roth/pre-tax deferral split keyed by tax year (planning-year elections; N-11).",
    )
    deductions_and_payments: dict[int, DeductionsAndPaymentsYear] = Field(
        default_factory=dict,
        description="The deductions-and-payments answers keyed by tax year (JW2a): itemizable items, estimated "
                    "and extension payments, a prior-year overpayment applied, and the follow-ups a W-2, "
                    "1099-R / Form 5498, 1099-B or 1099-DIV in the inventory raises.",
    )
    banking: Banking | None = None
    prior_filings: PriorFilings | None = None
    employment: dict[int, list[EmploymentRecord]] = Field(
        default_factory=dict,
        description="Jobs keyed by tax year (JP3a): dates, pay frequency, first pay date, W-4 and per-period "
                    "deductions by tax character — the input a paystub-to-W-2 projection reads.",
    )
