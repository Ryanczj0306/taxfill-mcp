"""Guided-intake interview engine — dev plan section 4.

``intake_checklist(profile)`` looks at a *partial* :class:`Profile` and returns
the next questions to ask and the documents to collect, so any agent can run a
consistent interview without rediscovering the flow. It is the server's half of
the "INTAKE" step (section 2): the server supplies the structure (what to ask,
in what order, with which built-in clarifications); the agent supplies the UI.

Design rules enforced here:

- **Incremental.** Every profile section is optional; the checklist returns only
  what is still needed for the current state. An empty profile yields the first
  batch; a complete one yields ``ready_to_fill=True`` with no questions.
- **Never invent.** The checklist asks; it never fills. Unknown stays a gap.
- **Disambiguation by design.** Questions users predictably get wrong ship with a
  built-in clarification (``disambiguation``): the mailing address is where mail
  arrives TODAY (P-002), visa facts are date-range *periods* not a single status
  (P-004), and "married" is not a filing status — the couple elects MFJ or MFS.
- **Residency-gated.** Citizens/green-card holders skip the immigration section
  and may use any filing status; visa holders get the immigration + residency
  questions, and a nonresident-alien result removes married-filing-jointly and
  head-of-household (Form 1040-NR has no such box).
"""
from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core import dual_status, residency, residency_profile
from taxfill_core.calc import (
    _FICA_RESIDENT_CONVERSE,
    FICA_BECOME_RESIDENT,
    FICA_STATUS_CHANGE,
    fica_principal_status,
    fica_status_change,
)
from taxfill_core.estimate_family import (
    apart_with_a_child,
    death_year,
    family,
    is_housemate,
    is_own_child,
    kept_home,
    lived_apart,
    open_questions,
    opens_head,
    spouses_home,
    untold,
)
from taxfill_core.knowledge import form_line
from taxfill_core.schemas.profile import Answer, Profile
from taxfill_core.worksheet import intake_worksheet

__all__ = ["IntakeQuestion", "RequiredDocument", "IntakeChecklist", "example_profile", "intake_checklist"]

# Section order = the §2 interview flow. Questions are returned in this order.
SECTIONS = (
    "identity",
    "immigration",
    "residency",
    "household",
    "state_footprint",
    "income_documents",
    "deductions_and_payments",
    "retirement",
    "banking",
    "prior_filings",
)


class IntakeQuestion(BaseModel):
    """One thing to ask the user, with the clarification and the reason baked in."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Stable dotted id, e.g. 'identity.mailing_address' — agents key answers off this.")
    section: str = Field(description="Which profile section this fills.")
    prompt: str = Field(description="The question to ask the user, in plain language.")
    why: str = Field(description="One-line reason the return needs this — shown to anxious users.")
    disambiguation: str | None = Field(
        default=None,
        description="Built-in clarification for a predictably-misanswered question (P-002/P-004/filing status).",
    )
    answers_into: str = Field(
        description="The exact profile field path(s) the answer populates, comma-separated when several — dots "
                    "descend, '[]' is one entry of a list, and a year-keyed section takes the tax year as the "
                    "next segment: 'identity.mailing_address', 'income_documents[]', "
                    "'state_footprint.2025.lived[]'. A leaf answer is {value, provenance} (example_profile).")


class RequiredDocument(BaseModel):
    """A document the filing needs, with its current have/missing/N-A status."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(description="Document kind, e.g. 'W-2', 'passport_id_page', 'I-94', 'I-20', '1098-T'.")
    why: str = Field(description="Why the filing needs it.")
    status: str = Field(default="missing", description="have | missing | not_applicable — from the profile when known.")


class IntakeChecklist(BaseModel):
    """The server's answer to 'what next?': questions, documents, and readiness."""

    model_config = ConfigDict(extra="forbid")

    next_questions: list[IntakeQuestion] = Field(default_factory=list)
    required_documents: list[RequiredDocument] = Field(default_factory=list)
    ready_to_fill: bool = Field(
        default=False,
        description="True when the minimum facts to begin a draft return are present (more may still sharpen it) "
                    "and no deductions-and-payments question is open and residency is settled (ready_to_fill_blockers).",
    )
    ready_to_fill_blockers: list[str] = Field(
        default_factory=list,
        description="JW2a: the ids of the open deductions-and-payments questions (in next_questions) that keep "
                    "ready_to_fill false. 'none' and 'unknown' are answers and clear a blocker. JR1 (P-043), first: "
                    "'residency.undetermined' (a visa filer's residency is not settled — no timeline or day counts, "
                    "or an answer that is not definitive; the next_questions say what settles it) and "
                    "'residency.dual_status_unsupported' (a dual-status year outside calc op dual_status_return's "
                    "TY2025 wage-only bounds: refused, handed off) or 'residency.dual_status_return' (a dual-status "
                    "year inside them whose inputs are not all recorded yet: prepare it with that op, never as an "
                    "ordinary return).",
    )
    progress: str = Field(default="", description="Human-readable progress, e.g. '3 of 9 sections started'.")
    notes: list[str] = Field(default_factory=list, description="Gating explanations and assumptions surfaced to the user.")
    example_profile: dict | None = Field(
        default=None,
        description=(
            "JW2a: present ONLY on the start state (empty profile) — a small profile in the exact shape the tools "
            "accept, with fictitious values: a leaf answer is {value, provenance}; provenance.kind is "
            "'user_stated', 'document' (with file and optionally page) or 'computed'; year-keyed sections "
            "(state_footprint, deductions_and_payments, ...) use the tax year as the key; dates are YYYY-MM-DD. "
            "It validates as a Profile. Build the filer's own profile in this shape; never save the example."
        ),
    )
    worksheet: str | None = Field(
        default=None,
        description=(
            "The full onboarding worksheet (markdown), present ONLY on the start state (empty "
            "profile): a zero-experience user fills it in once instead of being interviewed cold. "
            "Other languages via taxfill_core.worksheet.intake_worksheet('zh-CN')."
        ),
    )


# ── helpers ──────────────────────────────────────────────────────────────────


def _has(answer: Answer | None) -> bool:
    """True when an Answer is present with a non-None value (a real answer, not a gap)."""
    return answer is not None and getattr(answer, "value", None) is not None


def _q(qid, section, prompt, why, answers_into, disambiguation=None) -> IntakeQuestion:
    return IntakeQuestion(
        id=qid, section=section, prompt=prompt, why=why, answers_into=answers_into, disambiguation=disambiguation
    )


def _marital(profile: Profile) -> str | None:
    """The closed marital-status fact ('married' / 'unmarried' / 'widowed'), or None."""
    hh = profile.household
    if hh is None or not _has(hh.marital_status):
        return None
    return str(hh.marital_status.value)


def _prior_year_resident(profile: Profile, tax_year: int | None) -> bool | None:
    """The TAXPAYER's prior-year residency fact — PriorFilings.return_forms[tax_year - 1] only
    (JF5b; residency_profile.prior_year_resident, the estimator's rule: a 'not_filed' prior year
    whose own First-Year Choice was open is not a resident year). The spouse has no
    prior-filings fact, so spouse classifications never take one."""
    return residency_profile.prior_year_resident(profile, tax_year)


def _prior_year_form(profile: Profile, tax_year: int | None) -> str | None:
    """The TAXPAYER's recorded return for ``tax_year - 1`` (PriorFilings.return_forms), or None — classify reads it
    where that year's own First-Year Choice was open (JR1 review, round 2; the estimator passes it too)."""
    return residency_profile.prior_year_form(profile, tax_year)


def _non_us_for_year(person, tax_year: int | None) -> bool:
    """A declared non-U.S. person in ``tax_year``: us_person False, or a green card that started after the year
    (JR1 review, TR-2 — residency_profile.us_person_for_year, the estimator's rule)."""
    return residency_profile.us_person_for_year(person, tax_year) is False


def _facts_result(
    imm, rf, tax_year: int | None, *, prior_year_resident: bool | None = None, person=None,
    prior_year_form: str | None = None,
):
    """The full residency.classify result on one person's facts (JR1), or None when it cannot be computed —
    residency_profile.classify_person, the one call the estimator makes too (JR1 review, TR-1 / TR-6).
    ``prior_year_form`` is the TAXPAYER's recorded prior-year return (:func:`_prior_year_form`)."""
    return residency_profile.classify_person(
        imm, rf, tax_year, person=person, prior_year_resident=prior_year_resident,
        prior_year_return_form=prior_year_form,
    )


def _classification_from_facts(
    imm, rf, tax_year: int | None, *, prior_year_resident: bool | None = None, person=None,
    prior_year_form: str | None = None,
) -> str | None:
    """Best-effort federal residency classification from explicit facts, or None.

    Works on any person's immigration + residency facts (the taxpayer's, or the
    spouse's own facts on the §6013(g)/(h) path). Returns 'nonresident' /
    'resident' / 'dual_status_candidate' only when a visa timeline and per-year
    day counts (and a target year) are present AND the answer is ``definitive``
    (JR1, P-043: a truncated timeline, a recount, an unknown first day present or
    green-card start, a CONTRADICTION — never asserted); otherwise None so callers
    gate conditionally rather than asserting a result. ``person`` (the identity or
    the spouse) carries us_person / lpr_start: a declared U.S. person is classified
    on the green card test, never as a nonresident.

    A 'nonresident' result that rests on treating a MISSING preceding lookback year as
    0 days (the visa timeline covers tax_year-1/tax_year-2 but days_in_us lacks them)
    is NOT asserted — real counts for those years could flip it to resident, so this
    returns None and intake keeps the conditional framing plus the follow-up question.

    ``prior_year_resident`` (the TAXPAYER's prior-year return, JF5b) goes to the
    classifier: a prior-year resident who meets the substantial presence test is a
    resident from January 1, and a 'nonresident' answer that contradicts the recorded
    prior year is not definitive (None — a note carries the CONTRADICTION reason).
    """
    result = _facts_result(imm, rf, tax_year, prior_year_resident=prior_year_resident, person=person,
                           prior_year_form=prior_year_form)
    # JR1 review (TR-4, REG-2): a CHECK THE PRIOR-YEAR RETURN answer is not definitive when its other reading
    # would split the year, but the recorded prior-year return still classifies it (resident from January 1,
    # Treas. Reg. 301.7701(b)-4(e)(1)) — readiness is gated by _residency_blockers, not by this classification.
    if result is None or (not result.definitive and residency.prior_year_check(result) is None):
        return None
    classification = result.classification
    days_by_year = result.inputs["days_by_year"]
    if classification == "nonresident" and residency.nonresident_rests_on_missing_lookback(
        imm.visa_timeline, days_by_year, tax_year,
    ):
        return None
    return classification


def _election_recorded(profile: Profile) -> bool:
    """True when residency_facts.section_6013_election is answered True (P-018)."""
    rf = profile.residency_facts
    return rf is not None and _has(rf.section_6013_election) and rf.section_6013_election.value is True


def _married_for_year(profile: Profile, tax_year: int | None) -> bool:
    """Married on Dec 31, or widowed IN the tax year — Pub 501 (2025): "If your spouse died
    during the year, you are considered married for the whole year for filing status
    purposes." — or after it: "if your spouse died in 2026 before filing a return for 2025, you can file a joint return"
    (Instructions for Form 1040 (2025), p. 12). (The estimator's rule, estimate._married_for_year.)"""
    marital = _marital(profile)
    if marital == "married":
        return True
    died = death_year(profile.household)
    return marital == "widowed" and tax_year is not None and died is not None and died >= tax_year


_MARRIED_STATUSES = ("married_filing_jointly", "married_filing_separately")


def _confirmed_status(profile: Profile) -> str | None:
    hh = profile.household
    return str(hh.filing_status.value) if hh is not None and _has(hh.filing_status) else None


def _election_unavailable(profile: Profile, tax_year: int | None) -> bool:
    """Neither spouse a U.S. citizen or resident on the recorded facts (P-018): both classify
    nonresident without the election and neither is a declared U.S. person — IRC 6013(g)(3):
    the election "shall not apply for any taxable year if neither spouse is a citizen or
    resident of the United States at any time during such year". The estimator's rule
    (estimate._election_state, both on residency.certain_nonresident); a spouse of
    unknown residency cannot be judged."""
    ident = profile.identity
    if ident is not None and _has(ident.us_person) and ident.us_person.value is True:
        return False
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    if sp is None or (_has(sp.us_person) and sp.us_person.value is True):
        return False
    return _certain_nonresident(
        profile.immigration, profile.residency_facts, tax_year,
        prior_year_resident=_prior_year_resident(profile, tax_year),
    ) and _certain_nonresident(sp.immigration, sp.residency_facts, tax_year)


def _certain_nonresident(imm, rf, tax_year: int | None, *, prior_year_resident: bool | None = None) -> bool:
    """'nonresident' on these facts, and no missing lookback year could flip it — the IRC
    6013(g)(3) gate's rule, shared with the estimator (residency.certain_nonresident).
    Narrower than :func:`_classification_from_facts`' interview rule, because at the gate
    an unknown answer APPLIES the election. A prior-year resident (the taxpayer's
    ``prior_year_resident`` True) is never certain (JF5b); the spouse has no such fact."""
    if tax_year is None or imm is None or not imm.visa_timeline or rf is None or not rf.days_in_us:
        return False
    days = residency_profile.days_by_year(rf)
    return bool(days) and residency_profile.certain_nonresident(
        imm, rf, tax_year, days, prior_year_resident=prior_year_resident)


def _election_in_effect(profile: Profile, tax_year: int | None = None) -> bool:
    """The §6013(g)/(h) election applies: recorded True, on a marriage, available (P-018).

    The choice needs a spouse — Pub 519 ch. 1: "If, at the end of your tax year, you
    are married and one spouse is a U.S. citizen or a resident alien and the other
    spouse is a nonresident alien, you can choose to treat the nonresident spouse as
    a U.S. resident" — so a recorded flag without a marriage is not applied, nor on a
    confirmed status with no spouse on it (head of household exists only without the
    election — Pub 501, Considered Unmarried). The year of a spouse's death counts
    (Pub 519 ch. 1, Ending the Choice: "The death of either spouse ends the choice,
    beginning with the first tax year following the year the spouse died"; the estimator
    prices MFJ/MFS in that year — JF1b.9). An
    unanswered marital status with a confirmed married status (MFJ or MFS — Pub 501:
    "You can choose married filing separately as your filing status if you are
    married") counts too, the estimator's rule (estimate._election_marriage_ok). And it
    is never applied when neither spouse is a U.S. citizen or resident on the recorded
    facts (:func:`_election_unavailable`).
    """
    if not _election_recorded(profile):
        return False
    status = _confirmed_status(profile)
    if status is not None and status not in _MARRIED_STATUSES:
        return False
    married = _married_for_year(profile, tax_year) or (_marital(profile) is None and status in _MARRIED_STATUSES)
    return married and not _election_unavailable(profile, tax_year)


def _choice_applies(profile: Profile, tax_year: int | None = None) -> bool:
    """:func:`_election_in_effect`, and the same beside a confirmed head of household who lived apart from the spouse for six
    months with an own child at home (IRC 7703(b), 2(c)): that status does not need a nonresident spouse, so the recorded
    choice stands. The estimator's rule (estimate._election_marriage_ok)."""
    if _election_in_effect(profile, tax_year):
        return True
    return (_election_recorded(profile) and _confirmed_status(profile) == "head_of_household" and tax_year is not None
            and _married_for_year(profile, tax_year) and apart_with_a_child(profile, tax_year) is True
            and death_year(profile.household) != tax_year
            and kept_home(profile, tax_year) is not False and not _election_unavailable(profile, tax_year))


def _earlier_choice_taken(profile: Profile, tax_year: int | None) -> int | None:
    """The year of the joint return whose section 6013 choice the estimate takes as going on, because nobody recorded that it
    ended: for a citizen or resident beside a spouse who is no resident on their own (estimate._election_state)."""
    earlier = residency_profile.earlier_choice(profile, tax_year)
    own, ident = _classification_without_election(profile, tax_year), profile.identity
    resident = own == "resident" or own is None and ident is not None and _has(ident.us_person) and ident.us_person.value is True
    if earlier is None or not resident or not _married_for_year(profile, tax_year) or _confirmed_status(profile) not in (
            None, *_MARRIED_STATUSES, "head_of_household"):
        return None
    spouse = profile.household.spouse
    if spouse is None or _has(spouse.us_person) and spouse.us_person.value is True or not _has(spouse.us_person) and not (
            spouse.immigration is not None and spouse.immigration.visa_timeline):
        return None
    return earlier if _spouse_classification(profile, tax_year, honor_election=False) != "resident" else None


def _classification_without_election(profile: Profile, tax_year: int | None) -> str | None:
    """The TAXPAYER's classification from the visa timeline and day counts alone.

    The answer FICA follows even under the §6013(g)/(h) election: IRC 6013(g)(1)
    treats the electing spouse as a resident only "for purposes of chapter 1" and
    "for purposes of chapter 24 (relating to wage withholding)". It takes the taxpayer's
    prior-year residency fact (PriorFilings.return_forms, JF5b)."""
    return _classification_from_facts(
        profile.immigration, profile.residency_facts, tax_year,
        prior_year_resident=_prior_year_resident(profile, tax_year), person=profile.identity,
        prior_year_form=_prior_year_form(profile, tax_year),
    )


def _residency_classification(profile: Profile, tax_year: int | None) -> str | None:
    """The TAXPAYER's best-effort federal residency classification (see
    :func:`_classification_from_facts` for the trust rules).

    'resident' whenever the §6013(g)/(h) election is in effect (P-018): "you and
    your spouse are treated for income tax purposes as residents for your entire
    tax year" (Pub 519 ch. 1), whatever the day counts say."""
    if _choice_applies(profile, tax_year):
        return "resident"
    return _classification_without_election(profile, tax_year)


def _spouse_classification(profile: Profile, tax_year: int | None, *, honor_election: bool = True) -> str | None:
    """The SPOUSE's own best-effort residency classification, or None.

    Runs on the spouse's OWN visa timeline and day counts (Spouse.immigration /
    Spouse.residency_facts) — whether the couple even needs the §6013(g)/(h)
    election is decided by the spouse's classification, never the taxpayer's.
    Under the election in effect the spouse is a resident too (P-018), unless
    ``honor_election`` is False (the no-election answer). No prior-year residency fact:
    PriorFilings is the taxpayer's, and the Spouse model has no prior filings (JF5b).
    """
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    if sp is None:
        return None
    if honor_election and _choice_applies(profile, tax_year):
        return "resident"
    return _classification_from_facts(sp.immigration, sp.residency_facts, tax_year, person=sp)


def _section_6013_kind(profile: Profile, tax_year: int | None) -> str:
    """Which choice the couple is making — IRC 6013(g), 6013(h) or 'either' (residency.section_6013_kind),
    from each spouse's residency WITHOUT the election. Intake only ever meets the election as a
    recorded answer or a question that also covers one made earlier, so facts pointing to 6013(h)
    give 'either': an earlier 6013(g) election may still be in effect — unless the TAXPAYER's
    prior-year return is recorded as a joint Form 1040 under the election
    (PriorFilings.return_forms '1040_with_6013_election'), which makes it 6013(g): a continuing
    election (IRC 6013(g)(3)), never a new 6013(h) (JF5b part 3b, the estimator's rule)."""
    ident = profile.identity
    taxpayer = _classification_without_election(profile, tax_year)
    if taxpayer is None and ident is not None and _has(ident.us_person) and ident.us_person.value is True:
        taxpayer = "us"
    hh = profile.household
    sp = hh.spouse if hh is not None else None
    spouse = None
    if sp is not None:
        spouse = (
            "us" if _has(sp.us_person) and sp.us_person.value is True
            else _spouse_classification(profile, tax_year, honor_election=False)
        )
    return residency.section_6013_kind(
        taxpayer, spouse, recorded=True, prior_year_election=_prior_year_election_return(profile, tax_year),
    )


def _prior_year_election_return(profile: Profile, tax_year: int | None) -> bool:
    """The TAXPAYER's return for tax_year - 1 is recorded as a joint Form 1040 under the §6013(g)/(h)
    election (PriorFilings.return_forms '1040_with_6013_election') — JF5b part 3b."""
    pf = profile.prior_filings
    if tax_year is None or pf is None:
        return False
    return residency.prior_year_return_form(pf.return_forms, tax_year) == "1040_with_6013_election"


def _continuing_election_open(profile: Profile, tax_year: int | None) -> bool:
    """A joint return of the last three years under the election with NO election answer recorded for this year:
    the election it rests on may continue (IRC 6013(g)(3)), so intake asks the fact (JF5b part 3b)."""
    return residency_profile.earlier_choice(profile, tax_year) is not None


def _election_in_effect_note(profile: Profile, tax_year: int | None) -> str:
    """The election's effect as intake states it (P-018) — the residency module's quotes,
    for the choice the couple's facts point to."""
    effect, precondition, statement = residency.section_6013_texts(_section_6013_kind(profile, tax_year))
    return (
        "The §6013(g)/(h) election is recorded (residency_facts.section_6013_election): both spouses are "
        "RESIDENTS for the whole year for income tax, whatever the visa timeline and day counts say — Form "
        "1040, the standard deduction, worldwide income, and no dual-status split. "
        f"{effect} {precondition} {residency.SECTION_6013_FICA} {statement} (file_and_pay's manifest flag "
        "section_6013_election adds the statement to the assembly checklist.)"
    )


def _has_f1_period(profile: Profile) -> bool:
    """True when the visa timeline declares an F-1 (student) period.

    Prefers the H1 sub_status vocabulary (student/opt/stem_opt/cap_gap are all
    F-1 postures) and falls back to the status prefix for older profiles."""
    imm = profile.immigration
    if imm is None:
        return False
    return any(
        p.sub_status in ("student", "opt", "stem_opt", "cap_gap")
        or p.status.strip().upper().replace("-", "").startswith("F1")
        for p in imm.visa_timeline
    )


def _exempt_category_years_from(imm, tax_year: int) -> set[int]:
    """Calendar years up to ``tax_year`` overlapped by an F/J/M/Q exempt-category period.

    residency.classify() rejects the call unless days_in_us has an entry for every
    one of these years, so intake must ask for exactly this set (plus the SPT's
    three lookback years) — otherwise the interview dead-ends on a classify error.
    Takes the Immigration facts directly so the same rule covers the taxpayer AND
    the spouse (whose own classification drives the §6013(g)/(h) path).
    """
    if imm is None:
        return set()
    years: set[int] = set()
    for p in imm.visa_timeline:
        if not residency.is_exempt_category_status(p.status):
            continue
        end_year = min(p.end.year if p.end else tax_year, tax_year)
        years.update(range(p.start.year, end_year + 1))
    return years


# ── section handlers: each appends the questions still needed ─────────────────


def _claim_to_filer_questions(profile: Profile, tax_year: int | None, out: list[IntakeQuestion]) -> None:
    """Whether the filer is somebody else's dependent or child: asked of who is young enough for a parent to claim (IRC 152(c)(3))."""
    ident = profile.identity
    if ident is None or not _has(ident.dob) or tax_year is None or tax_year - ident.dob.value.year >= 24 or (
            _married_for_year(profile, tax_year)):
        return
    if not _has(ident.claimed_as_dependent):
        out.append(_q("identity.claimed_as_dependent", "identity",
                      f"Can someone else, such as a parent, claim you as a dependent for {tax_year}?",
                      "It lowers your standard deduction and ends some credits, whether that person claims you or not.",
                      "identity.claimed_as_dependent"))
    elif ident.claimed_as_dependent.value:
        if not _has(ident.claimed_on_another_return):
            out.append(_q("identity.claimed_on_another_return", "identity",
                          f"Did someone actually list you as a dependent on a {tax_year} return?",
                          "The education credits and the student loan interest go only to somebody who was not listed.",
                          "identity.claimed_on_another_return", disambiguation="Ask the person who could have done it."))
        if not _has(ident.claimant_has_to_file) and not (_has(ident.claimed_on_another_return)
                                                         and ident.claimed_on_another_return.value):
            out.append(_q("identity.claimant_has_to_file", "identity",
                          f"Does the person who can claim you have to file a {tax_year} tax return, or do they file one for another "
                          "reason than to get withheld or estimated tax back?",
                          "If not, you are not treated as a dependent for the credits (IRC 152(b)(1)).",
                          "identity.claimant_has_to_file"))
    if profile.household is not None and profile.household.dependents:
        if not _has(ident.eic_child_of_another):
            out.append(_q("identity.eic_child_of_another", "identity",
                          f"Did you live for more than half of {tax_year} with a parent, grandparent, brother, sister, aunt or uncle, "
                          "while you were under 19, or a full-time student under 24?",
                          "Somebody who counts as another person's child has no earned income credit (IRC 32(c)(1)(B)).",
                          "identity.eic_child_of_another",
                          disambiguation="Answer yes only if you were also younger than that person. Permanently and totally "
                                         "disabled: yes at any age."))
        elif ident.eic_child_of_another.value and not _has(ident.eic_other_has_to_file):
            out.append(_q("identity.eic_other_has_to_file", "identity",
                          f"Does the person whose child you count as have to file a {tax_year} tax return?",
                          "If that person need not file, and does not or only to get withheld tax back, you can still take the "
                          "earned income credit.", "identity.eic_other_has_to_file"))


def _identity_questions(profile: Profile, out: list[IntakeQuestion]) -> None:
    ident = profile.identity
    if ident is None or not _has(ident.name):
        out.append(_q("identity.name", "identity", "What is your full legal name (as on your SSN/ITIN)?",
                      "It must match IRS records and appear identically on every form.", "identity.name"))
    if ident is None or not _has(ident.tax_id):
        out.append(_q("identity.tax_id", "identity", "What is your SSN or ITIN?",
                      "Every return is filed under your taxpayer ID.", "identity.tax_id"))
    if ident is None or not _has(ident.dob):
        out.append(_q("identity.dob", "identity", "What is your date of birth?",
                      "It affects the standard deduction (age 65+) and some credits.", "identity.dob"))
    if ident is None or not _has(ident.us_person):
        out.append(_q("identity.us_person", "identity",
                      "Are you a U.S. citizen or lawful permanent resident (green-card holder)?",
                      "It decides whether the Substantial Presence Test and a nonresident return apply.",
                      "identity.us_person",
                      disambiguation="Answer yes only for citizens and green-card holders. People on F/J/H/L/etc. "
                                     "visas answer no — we then check residency by your days in the U.S."))
    if ident is None or not _has(ident.mailing_address):
        out.append(_q("identity.mailing_address", "identity", "What is your current mailing address?",
                      "The IRS mails bills, notices, and any paper refund here.", "identity.mailing_address",
                      disambiguation="Give the address where you receive mail TODAY — NOT where you lived during the "
                                     "tax year. Where you lived that year is asked separately (it drives state filing)."))


def _immigration_questions(
    profile: Profile, out: list[IntakeQuestion], notes: list[str], tax_year: int | None = None,
) -> None:
    ident = profile.identity
    # Gated: only for non-US-persons in the year (JR1 review, TR-2: a green card that started after the year
    # is a visa filer's year). If citizenship is unknown, the identity question above asks it first; if they
    # are a US person, skip entirely (a green-card holder's gate asks its own questions: _residency_follow_ups).
    if not _non_us_for_year(ident, tax_year):
        return
    imm = profile.immigration
    if imm is None or not imm.visa_timeline:
        out.append(_q("immigration.visa_timeline", "immigration",
                      "Walk your U.S. immigration timeline SEGMENT BY SEGMENT: for each period, the status, "
                      "what you were doing in it (sub_status), and exact start/end dates.",
                      "Treaty benefits, residency AND the FICA switch-on are decided per visa period, not per year.",
                      "immigration.visa_timeline",
                      disambiguation="Worked example — F-1 student 2022-08-24 → 2024-05-17; F-1 OPT 2024-06-10 → "
                                     "2025-06-09 (sub_status: opt; still F-1 under immigration law (USCIS: OPT is an F-1 "
                                     "student's work authorization), so the exempt-individual rules still apply — the "
                                     "residency tool decides — but now WORKING); H-1B 2025-10-01 → present (sub_status: employment). sub_status "
                                     "vocabulary: student / opt / stem_opt / cap_gap / employment / dependent / other. "
                                     "Consecutive periods should be CONTIGUOUS (each start = the prior end + 1 day), "
                                     "so the example's two breaks (2024-05-18 → 2024-06-09, and 2025-06-10 → "
                                     "2025-09-30, e.g. cap_gap) each need a period of their own or a corrected "
                                     "date; an H-1B period starts on the "
                                     "I-797 APPROVAL start date — never the offer or onboarding date. Mid-year "
                                     "changes matter: an F-1→H-1B year can still claim a student-period treaty "
                                     "benefit on income earned while you were the student (pitfall P-004), and FICA "
                                     "starts at the employment boundary (calc op employee_fica takes these segments)."))
    if imm is not None and len(imm.visa_timeline) >= 2:
        ordered = sorted(imm.visa_timeline, key=lambda p: p.start)
        for prev, nxt in zip(ordered, ordered[1:]):
            if prev.end is None:
                notes.append(
                    f"Visa timeline: the {prev.status} period starting {prev.start.isoformat()} has no end "
                    f"date but a later {nxt.status} period follows — set the earlier period's end (for an "
                    f"F-1→H-1B change, the day before the I-797 start)."
                )
                break
            gap = (nxt.start - prev.end).days
            if gap > 1:
                notes.append(
                    f"Visa timeline gap: {prev.status} ends {prev.end.isoformat()} but {nxt.status} starts "
                    f"{nxt.start.isoformat()} ({gap - 1} day(s) uncovered) — fill the gap (cap-gap? travel "
                    f"abroad?) or correct the dates; residency day counts and FICA both key on the boundary."
                )
                break
    if imm is None or not _has(imm.first_us_entry):
        out.append(_q("immigration.first_us_entry", "immigration", "When did you first enter the U.S.?",
                      "It anchors the exempt-individual count in the Substantial Presence Test.",
                      "immigration.first_us_entry"))


def _residency_questions(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> None:
    ident = profile.identity
    # A visa filer for the year — us_person False, or a green card that started after it (JR1 review, TR-2/TR-3).
    if not _non_us_for_year(ident, tax_year):
        return
    rf = profile.residency_facts
    years_known = set(rf.days_in_us) if rf else set()
    days_why = ("The Substantial Presence Test weighs THREE years — all of the tax year's days plus 1/3 of the "
                "first preceding year's and 1/6 of the second's — and every F/J/M/Q year needs a count too. A "
                "year left unanswered is treated as 0 days, which can misclassify a resident as nonresident.")
    days_disambiguation = ("Give a count for EVERY listed year — 0 is a valid answer for a year spent entirely "
                           "outside the U.S. If you can share your I-94 travel history we compute the days for "
                           "you; exact dates beat a guess.")
    if tax_year is not None:
        # classify() needs the tax year, its two preceding years, and every calendar
        # year an F/J/M/Q exempt-category period overlaps — ask for exactly that set,
        # following up on whichever years the profile still lacks.
        needed = {tax_year, tax_year - 1, tax_year - 2} | _exempt_category_years_from(profile.immigration, tax_year)
        missing = sorted(y for y in needed if y not in years_known)
        if missing:
            year_list = ", ".join(str(y) for y in missing)
            out.append(_q("residency.days_in_us", "residency",
                          f"How many days were you physically present in the U.S. in each of these years: "
                          f"{year_list}? (One count per year; answer 0 for a year spent entirely outside the U.S.)",
                          days_why,
                          "residency_facts.days_in_us",
                          disambiguation=days_disambiguation))
    elif rf is None or not years_known:
        out.append(_q("residency.days_in_us", "residency",
                      "How many days were you physically present in the U.S. in the tax year AND in each of the "
                      "two preceding years (plus any year you held F/J/M/Q status)?",
                      days_why,
                      "residency_facts.days_in_us",
                      disambiguation=days_disambiguation))
    if rf is None or not _has(rf.home_country_address):
        out.append(_q("residency.home_country_address", "residency", "What is your home-country address?",
                      "Nonresident returns and some treaty claims require it.", "residency_facts.home_country_address"))


def _dependent_test_questions(
    profile: Profile, tax_year: int | None, married: bool, nonresident_path: bool, out: list[IntakeQuestion],
) -> None:
    """The rest of the official test of who is a dependent and for what (Instructions for Form 1040 (2025), pp. 14-21). Each part
    is asked only of the people for whom the return calculator's own look at them reaches it."""
    hh = profile.household
    if hh is None or not hh.dependents or tax_year is None:
        return
    if nonresident_path and (profile.residency_facts is None or not _has(profile.residency_facts.home_country)):
        out.append(_q("residency.home_country", "residency",
                      "In which country is your home when you are not in the U.S. for school or work?",
                      "On Form 1040-NR only residents of some countries can list dependents.", "residency_facts.home_country",
                      disambiguation="canada, mexico, korea, india or other: the country where you lived before you came, not the "
                                     "one of your passport."))
    couple = married and not lived_apart(profile)
    for i, (member, open_) in enumerate(zip(family(profile, tax_year), open_questions(profile, tax_year), strict=True)):
        dep, name = member.row, member.row.name
        if untold(dep):
            out.append(_q(f"household.dependents[{i}].relationship", "household",
                          f"How is {name} related to you?" + (f" \"{dep.relationship}\" does not settle it." if dep.relationship else ""),
                          "Some credits are only for children and close relatives.", f"household.dependents[{i}].relationship",
                          disambiguation="One of these words: child (also adopted), stepchild (of your husband or wife), foster_child, "
                                         "grandchild, sibling, niece, nephew, parent, grandparent, aunt, uncle, cousin, friend, "
                                         "partner, partner's child, or other for somebody who is no relative."))
        if dep.is_us_citizen_national_or_resident is None and dep.has_ssn is False:
            out.append(_q(f"household.dependents[{i}].is_us_citizen_national_or_resident", "household",
                          f"Was {name} a U.S. citizen, U.S. national or resident alien in {tax_year}, or did they live in Canada or Mexico?",
                          "Nobody else can be a dependent, and somebody who only lives in Canada or Mexico brings no credit.",
                          f"household.dependents[{i}].is_us_citizen_national_or_resident",
                          disambiguation="Only a resident of Canada or Mexico: answer true here and in only_resident_of_canada_or_mexico."))
        if "lived_with_you" in open_:
            out.append(_q(f"household.dependents[{i}].lived_with_you", "household",
                          f"Did {name} live with you for more than half of {tax_year}?",
                          "Most credits for a child need it, and head of household.", f"household.dependents[{i}].lived_with_you",
                          disambiguation="Time away at school, in hospital or on vacation counts as time at home. For someone who "
                                         "was born, adopted or died in the year only the time from then or until then counts."))
            continue   # the rest hangs on it
        if "placed_by_agency" in open_:
            out.append(_q(f"household.dependents[{i}].placed_by_agency", "household",
                          f"Was {name} placed with you by an agency or by a court?",
                          "Only then a foster child counts like your own child.", f"household.dependents[{i}].placed_by_agency"))
        if "full_time_student" in open_:
            out.append(_q(f"household.dependents[{i}].full_time_student", "household",
                          f"Was {name} a full-time student during some part of at least five months of {tax_year}?",
                          "From 19 to 23 only a student counts as your child for the credits.",
                          f"household.dependents[{i}].full_time_student"))
        elif "permanently_disabled" in open_:
            out.append(_q(f"household.dependents[{i}].permanently_disabled", "household",
                          f"Is {name} permanently and totally disabled?",
                          "Then a child counts at any age.", f"household.dependents[{i}].permanently_disabled"))
        if "supports_self" in open_:
            out.append(_q(f"household.dependents[{i}].supports_self", "household",
                          f"Did {name} pay for more than half of their own support in {tax_year}?",
                          "Someone who does is not your dependent as a child.", f"household.dependents[{i}].supports_self",
                          disambiguation="A scholarship does not count as money the child paid."))
        if "joint_return" in open_:
            out.append(_q(f"household.dependents[{i}].joint_return", "household",
                          f"Does {name} file a joint return with a husband or wife for {tax_year}?",
                          "Someone who does is usually not a dependent.", f"household.dependents[{i}].joint_return",
                          disambiguation="Answer no if the couple files only to get withheld or estimated tax back."))
        if "lived_all_year" in open_:
            out.append(_q(f"household.dependents[{i}].lived_all_year", "household",
                          f"Did {name} live in your home for all of {tax_year}?",
                          "A person who is no close relative is a dependent only then.", f"household.dependents[{i}].lived_all_year"))
        if "income_under_limit" in open_:
            out.append(_q(f"household.dependents[{i}].income_under_limit", "household",
                          f"Was {name}'s own taxable income in {tax_year} under the limit for a dependent (2025: $5,200; 2026: $5,300)?",
                          "Apart from your qualifying child, a dependent has to have less than that.",
                          f"household.dependents[{i}].income_under_limit"))
        if "paid_most_support" in open_:
            out.append(_q(f"household.dependents[{i}].paid_most_support", "household",
                          f"Did you pay for more than half of {name}'s support in {tax_year}?",
                          "Apart from your qualifying child, a dependent is somebody whom you mostly support.",
                          f"household.dependents[{i}].paid_most_support"))
        if "multiple_support" in open_:
            out.append(_q(f"household.dependents[{i}].multiple_support", "household",
                          f"Did several of you together pay for more than half of {name}'s support, nobody alone, you more than 10%, "
                          f"and do the others sign that you claim {name}?",
                          "Then you can claim the person with Form 2120, for the $500 credit.",
                          f"household.dependents[{i}].multiple_support"))
        if couple and dep.lived_with_you and is_own_child(dep):  # their own, and nobody comes before the two
            open_ = [question for question in open_ if question != "can_be_claimed"]
        if member.nobodys:
            _claim_to_a_child_of_nobody(i, name, member.seen.why.endswith(".us_status"), tax_year, open_, out)
            continue
        if "can_be_claimed" in open_:
            out.append(_q(f"household.dependents[{i}].can_be_claimed", "household",
                          f"Can you be the one who lists {name} as a dependent for {tax_year}?",
                          "Only one return can list the same person, and rules decide which.", f"household.dependents[{i}].can_be_claimed",
                          disambiguation=(
                              f"Answer no if {name} is the qualifying child of somebody who has to file a return: of a parent, a "
                              "grandparent or another close relative with whom they lived. Form 8332 counts only for a parent, not for a "
                              "stepparent or a foster parent."
                              if member.relative_at_most else
                              f"Yes if the parent with whom {name} lived signed Form 8332 for you, otherwise usually no."
                              if dep.lived_with_you is False and is_own_child(dep) else
                              "Answer no if they are the qualifying child of another person who has to file a return, of a parent in "
                              "the same home for example, or if somebody else claims them."
                              if is_housemate(dep) else
                              "Who listed the person first decides nothing. Answer no if you signed Form 8332 for the other parent, if "
                              "the other parent lists the child too and the child lived longer with them (after the same time: their "
                              "AGI is higher), if you leave the child to a relative in your home with a higher AGI, or, for somebody "
                              "else's child, if a parent claims the child.")))
        if "released_to_other_parent" in open_:
            out.append(_q(f"household.dependents[{i}].released_to_other_parent", "household",
                          f"Do you let the other parent list {name} for {tax_year}, with Form 8332 or a similar signed statement?",
                          "The child tax credit is then theirs; head of household and the earned income credit stay with you.",
                          f"household.dependents[{i}].released_to_other_parent"))
        elif "who_comes_first" in open_ and member.stepparent_open:
            out.append(_q(f"household.dependents[{i}].who_comes_first", "household",
                          f"Does a parent of {name}, or somebody else, come before you for {tax_year}?",
                          "Form 8332 gives the other parent the child tax credit only. Head of household and the earned income credit "
                          "can be yours, but a stepparent comes after the child's parents.",
                          f"household.dependents[{i}].who_comes_first",
                          disambiguation="other_parent_first: a parent with whom the child lived for more than half of the year uses "
                                         "the child for one of the two or the credit for care, or does not but has the same AGI as you "
                                         "or a higher one; whether that parent would get any of these does not matter. "
                                         "relative_first: somebody else lived with the child that long and has a higher AGI than you. "
                                         "neither: there is no such person."))
        elif "who_comes_first" in open_:
            out.append(_q(f"household.dependents[{i}].who_comes_first", "household",
                          f"Why can someone else list {name} for {tax_year}?",
                          "Without one of two reasons the child stays yours, even if somebody else listed the child.",
                          f"household.dependents[{i}].who_comes_first",
                          disambiguation="other_parent_first: the other parent lists the child too, and the child lived longer with them, "
                                         "or the same time and their AGI is higher. relative_first: you leave the child to a relative "
                                         "in your home with a higher AGI. neither: no such reason."))
    # Married, and perhaps without a joint return: the last six months and the home open head of household and the EIC.
    if (married and _married_for_year(profile, tax_year) and _marital(profile) == "married" and not nonresident_path
            and _confirmed_status(profile) in (None, "married_filing_separately", "head_of_household")
            and apart_with_a_child(profile, tax_year) is None and lived_apart(profile) is None):
        out.append(_q("household.apart_last_six_months", "household",
                      f"Did you and your spouse live in different homes for all of the last six months of {tax_year}?",
                      "With a child at home you can then file as head of household without your spouse, and have the earned income "
                      "credit on a separate return (IRC 7703(b), 32(d)).", "household.apart_last_six_months",
                      disambiguation="Time away for illness, school, work or military service does not count as living apart."))
    elif married and not nonresident_path and lived_apart(profile) and apart_with_a_child(profile, tax_year) and (
            kept_home(profile, tax_year) is None):
        out.append(_q("household.paid_home_cost", "household",
                      f"Did you pay more than half the cost of keeping up your home in {tax_year}?",
                      "It is the last part of the test for head of household without your spouse.", "household.paid_home_cost"))


def _claim_to_a_child_of_nobody(i: int, name: str, home: bool, year: int, open_: list[str], out: list[IntakeQuestion]) -> None:
    """A child whom nobody can list still counts for one person alone (IRC 152(c)(4)), and Form 8332 decides nothing there.
    ``home``: head of household hangs on it too, and not only the earned income credit."""
    if "can_be_claimed" in open_:
        out.append(_q(f"household.dependents[{i}].can_be_claimed", "household",
                      f"Can you be the one for whom {name} counts as a child for {year}?",
                      f"Nobody can list {name} as a dependent, but {name} can still count for the earned income credit"
                      f"{' and for head of household' * home}, and for one person only, or one couple with a joint return.",
                      f"household.dependents[{i}].can_be_claimed",
                      disambiguation="Who counted the child first decides nothing. Answer no if the other parent counts the child too "
                                     "and the child lived longer with them (after the same time: their AGI is higher), if you leave "
                                     "the child to a relative in your home with a higher AGI, or, for somebody else's child, if a "
                                     "parent counts the child."))
    if "who_comes_first" in open_:
        out.append(_q(f"household.dependents[{i}].who_comes_first", "household",
                      f"Why can {name} count for someone else for {year}?",
                      "Without one of two reasons the child still counts for you, even if somebody else already counted the child.",
                      f"household.dependents[{i}].who_comes_first",
                      disambiguation="other_parent_first: the other parent counts the child too, and the child lived longer with them, "
                                     "or the same time and their AGI is higher. relative_first: you leave the child to a relative "
                                     "in your home with a higher AGI. neither: no such reason."))


def _household_questions(
    profile: Profile, out: list[IntakeQuestion], notes: list[str], tax_year: int | None
) -> None:
    hh = profile.household
    ident = profile.identity
    visa_holder = _non_us_for_year(ident, tax_year)
    # Gate the 1040-NR status restriction on the COMPUTED residency result (a true
    # NRA), not on us_person — a visa holder who passes the Substantial Presence Test
    # is a RESIDENT ALIEN who CAN use MFJ/HOH and needs no §6013 election. When residency
    # cannot be computed yet, frame the restriction conditionally.
    classification = _residency_classification(profile, tax_year)
    is_nonresident = classification == "nonresident"
    is_resident = classification == "resident"
    # The nonresident path applies if confirmed NRA, or if a visa holder whose residency
    # is not yet computable (conditional framing) — but never for a confirmed resident.
    nonresident_path = is_nonresident or (visa_holder and classification is None)
    residency_unknown = visa_holder and classification is None

    if hh is None or not _has(hh.marital_status):
        out.append(_q("household.marital_status", "household",
                      "Were you married, unmarried, or widowed on December 31 of the tax year?",
                      "Marital status on the last day of the year sets which filing statuses you may use.",
                      "household.marital_status",
                      disambiguation="Answer 'married', 'unmarried', or 'widowed'. This is a fact about Dec 31 — being "
                                     "married is NOT itself a filing status; married couples still choose between "
                                     "filing jointly or separately. Answer 'widowed' only if your spouse died in a "
                                     "recent year (it can open the qualifying-surviving-spouse status)."))
        return  # filing-status question depends on the answer; ask it next round.

    marital = _marital(profile)
    married = marital == "married"
    widowed = marital == "widowed"

    # The SPOUSE's own residency direction (§6013(g)/(h) path): a declared
    # non-US-person spouse whose own facts do NOT classify resident is (or may
    # be) a nonresident alien — a joint return then requires the election.
    sp = hh.spouse
    spouse_non_us = married and sp is not None and _has(sp.us_person) and sp.us_person.value is False
    spouse_class = _spouse_classification(profile, tax_year) if spouse_non_us else None
    spouse_nra_path = spouse_non_us and spouse_class != "resident"
    # The W-7 last mile follows the spouse's residency WITHOUT the election: recording the
    # election makes the spouse a resident for income tax, but they still need a TIN on
    # the joint return (Pub 519 FAQ: "your nonresident spouse needs an SSN or ITIN").
    spouse_needs_tin_path = spouse_non_us and (
        _spouse_classification(profile, tax_year, honor_election=False) != "resident"
    )

    election = _choice_applies(profile, tax_year)
    kind = _section_6013_kind(profile, tax_year)
    unavailable = married and _election_unavailable(profile, tax_year)
    # The not-applied reason judges unavailability on the ESTIMATOR's marriage (married for the
    # year, or an unanswered marital status with a confirmed married status), so a widowed-in-
    # year household with a confirmed married status is told the 6013(g)(3) reason, as the estimate says.
    married_for_reason = _married_for_year(profile, tax_year) or (
        _marital(profile) is None and _confirmed_status(profile) in _MARRIED_STATUSES)
    unavailable_reason = married_for_reason and _election_unavailable(profile, tax_year)
    choice_open, two_nonresidents = (
        residency_profile.two_nonresidents(profile, tax_year) if unavailable or unavailable_reason else (False, ""))
    rf = profile.residency_facts
    declined = rf is not None and _has(rf.section_6013_election) and rf.section_6013_election.value is False
    if _election_recorded(profile) and not election:
        if unavailable or unavailable_reason:
            why = two_nonresidents
        elif _confirmed_status(profile) == "head_of_household":
            why = ("head of household exists only WITHOUT the election (Pub 501, Considered Unmarried: \"You are "
                   "considered unmarried for head of household purposes if your spouse was a nonresident alien at any "
                   "time during the year and you don't choose to treat your nonresident spouse as a resident alien\")"
                   ", unless you lived apart for the last six months of the year with your own child at home (IRC 7703(b); "
                   "household.apart_last_six_months) — for an election made earlier that means ending it: Pub 519 ch. 1 (Ending the Choice), \"If the "
                   "choice is ended in one of the following ways, neither spouse can make this choice in any later "
                   "tax year.\"")
        elif _confirmed_status(profile) is not None and _confirmed_status(profile) not in _MARRIED_STATUSES:
            why = f"the confirmed status ({_confirmed_status(profile)}) has no spouse on the return."
        elif _marital(profile) is None:
            why = ("household.marital_status is not answered (and no married filing status is confirmed), and the "
                   "election needs a spouse at year end. " + residency.section_6013_texts(kind)[1])
        else:
            why = ("the household is not married for the year (married on December 31, or widowed during the year), "
                   "and the election needs a spouse at year end. " + residency.section_6013_texts(kind)[1])
        notes.append(
            "residency_facts.section_6013_election is recorded, but it is NOT applied — residency follows the visa "
            f"timeline and day counts: {why}"
        )
    elif unavailable:
        # Two nonresidents on the recorded facts: the election is not on offer (P-018).
        notes.append("The §6013(g)/(h) election is not asked about. " + two_nonresidents)
    if election:
        notes.append(_election_in_effect_note(profile, tax_year))
    # A recorded DECLINE with a nonresident in the couple leaves no joint return (P-018).
    no_joint = married and not election and (unavailable or (declined and (nonresident_path or spouse_nra_path
                                                                            or classification == "dual_status_candidate")))
    if married:
        if not _has(hh.filing_status) and no_joint:
            citizen_side = spouse_nra_path and not nonresident_path and classification != "dual_status_candidate"
            prompt = (
                "Without the §6013(g)/(h) election there is no joint return"
                + (" (it is recorded as declined)" if declined else "")
                + ": will you file married-filing-separately"
                + (" — or head of household, if you have another qualifying person?" if citizen_side else "?")
            )
            if unavailable:
                # Neither spouse a citizen or resident: nothing to decline and no citizen side —
                # the suspended text, never the decline text (P-018).
                note = residency.SECTION_6013_NO_JOINT + " " + two_nonresidents
            else:
                note = (residency.SECTION_6013_DECLINE + " " + residency.SECTION_6013_NO_JOINT
                        + (" To reopen a joint return, record residency_facts.section_6013_election as true (you are "
                           "making it, or one made earlier remains in effect)." if declined else ""))
            out.append(_q("household.filing_status", "household", prompt,
                          "It changes your brackets, standard deduction, and credit eligibility.",
                          "household.filing_status", disambiguation=note))
        elif no_joint and _confirmed_status(profile) == "married_filing_jointly":
            # The estimate names this CONTRADICTION first; intake says it too (P-018).
            notes.append(
                "CONTRADICTION — the confirmed status is married-filing-jointly, but on these facts there is no joint "
                "return" + (" yet" if choice_open else "") + ": " + residency.SECTION_6013_NO_JOINT + " "
                + (two_nonresidents if unavailable else
                   "residency_facts.section_6013_election is recorded as FALSE (declined). Correct one of the two "
                   "facts — record the election as true (you are making it, or one made earlier remains in effect), "
                   "or change the filing status to married-filing-separately.")
            )
        elif not _has(hh.filing_status):
            note = ("Married couples choose married-filing-jointly (one combined return, usually lower tax, but both "
                    "spouses are jointly liable) or married-filing-separately. We can compute it both ways and show "
                    "the dollar difference.")
            if election:
                g_note = ("under IRC 6013(g), \"You must file a joint income tax return for the year you make the "
                          "choice, but you and your spouse can file joint or separate returns in later years\" (Pub "
                          "519 ch. 1)")
                h_note = ("under a NEW IRC 6013(h) choice, \"You and your spouse must file a joint return for the year "
                          "of the choice\" and it covers that one year only (Pub 519 ch. 1) — unless an IRC 6013(g) "
                          "election made in an earlier year remains in effect (IRC 6013(g)(3)), when this is a later "
                          "year of it and separate returns are available")
                note += " With the §6013(g)/(h) election recorded: " + (
                    g_note if kind == "g" else h_note if kind == "h" else f"{g_note}; {h_note}"
                ) + "."
            elif nonresident_path:
                note += (" If a spouse is a nonresident alien, filing jointly requires the §6013(g)/(h) election to "
                         "treat them as a U.S. resident — which makes their worldwide income taxable.")
            elif spouse_nra_path:
                note += (" Your spouse is (or may be) a nonresident alien: filing jointly requires the §6013(g)/(h) "
                         "election to treat them as a U.S. resident — which makes their worldwide income taxable. "
                         + residency.SECTION_6013_DECLINE)
            # JF1b.10 (P-018): the citizen or resident side keeps head of household open WITHOUT the
            # election (Pub 501, Considered Unmarried) — the estimate prices it as a candidate.
            citizen_side = (spouse_nra_path and not election and not nonresident_path
                            and classification != "dual_status_candidate")
            prompt = ("Do you want to file jointly with your spouse (the §6013(g)/(h) election) or separately — or, "
                      "without the election, head of household if you have another qualifying person?"
                      if citizen_side else "Do you want to file jointly with your spouse or separately?")
            out.append(_q("household.filing_status", "household", prompt,
                          "It changes your brackets, standard deduction, and credit eligibility.",
                          "household.filing_status", disambiguation=note))
        # Spouse as a second taxpayer on a married path.
        if sp is None or not _has(sp.name):
            out.append(_q("household.spouse.name", "household", "What is your spouse's full legal name?",
                          "A joint (or separate) return needs the spouse's identity.", "household.spouse.name"))
        if sp is None or not _has(sp.tax_id):
            if spouse_needs_tin_path:
                # A possible-NRA spouse may hold NEITHER an SSN nor an ITIN — the plain
                # "what is it?" phrasing is a dead end there; say what each path needs.
                out.append(_q("household.spouse.tax_id", "household",
                              "Does your spouse have an SSN or ITIN? If so, what is it?",
                              "Both taxpayers are identified on the return.", "household.spouse.tax_id",
                              disambiguation=(
                                  # After a decline (or with the election unavailable) the separate
                                  # return is the path, so it leads (P-018).
                                  "On a married-filing-separately return, if your spouse doesn't have and isn't "
                                  "required to have an SSN or ITIN, enter 'NRA' in the entry space below the filing "
                                  "status checkboxes (Pub 501, Married Filing Separately) — answer 'NRA' here to "
                                  "record that. On the form it goes in that entry space, never in the spouse-SSN "
                                  "box (P-026)."
                                  if no_joint else
                                  "If your spouse has NEITHER an SSN nor an ITIN: filing jointly (the "
                                  "§6013(g)/(h) election) needs one of them. A spouse who can get an SSN applies "
                                  "for that. Only a spouse who cannot get an SSN applies for an ITIN (Pub 519, "
                                  "Frequently Asked Questions) — Form W-7 is "
                                  "filed WITH the return, and the whole package (return, Form W-7, and "
                                  "the applicant's identity documents) mails to the IRS ITIN Operation "
                                  "in Austin, TX, not the normal where-to-file address. On a married-"
                                  "filing-separately return, if your spouse doesn't have and isn't required to "
                                  "have an SSN or ITIN, enter 'NRA' in the entry space below the filing status "
                                  "checkboxes instead (Pub 501, Married Filing Separately) — answer 'NRA' here "
                                  "to record that. On the form it goes in that entry space, never in the "
                                  "spouse-SSN box (P-026).")))
            else:
                out.append(_q("household.spouse.tax_id", "household", "What is your spouse's SSN or ITIN?",
                              "Both taxpayers are identified on the return.", "household.spouse.tax_id"))
        _section_6013_fact_question(profile, out, tax_year)
        _spouse_residency_questions(profile, out, notes, tax_year)
        # JF2.5 (IRC 86(c)(1)(C)): a married separate return with Social Security benefits turns on
        # whether the spouses lived apart ALL year — asked unless the couple files jointly.
        if (
            not _has(hh.spouses_lived_apart_all_year)
            and _confirmed_status(profile) in (None, "married_filing_separately", "head_of_household")
            and any(_mentions_ssa1099(d.kind) and d.status != "not_applicable" for d in profile.income_documents)
        ):
            out.append(_q("household.spouses_lived_apart_all_year", "household",
                          "Did you and your spouse live apart at ALL times during the year?",
                          "On a separate return it sets how much of your Social Security benefits is taxable.",
                          "household.spouses_lived_apart_all_year",
                          disambiguation="IRC 86(c)(1)(C): a married individual who does not file a joint return "
                                         "and did not live apart from the spouse at all times has a $0 base "
                                         "amount (up to 85% of the benefits taxable from the first dollar); "
                                         "living apart all year gives the $25,000 base amount. A joint return "
                                         "does not use this answer."))
    elif widowed:
        # The year of the spouse's death is a joint-return year (Pub 501: "considered married
        # for the whole year for filing status purposes"), so a joint status there with a
        # nonresident in the couple still needs the §6013(g)/(h) fact (P-018).
        if _married_for_year(profile, tax_year):
            _section_6013_fact_question(profile, out, tax_year)
        # Qualifying-surviving-spouse routing: a recent widow(er) with a dependent child
        # may file as a qualifying surviving spouse — symmetric to the HOH routed question.
        died = death_year(hh)
        born = hh.spouse.dob.value if hh.spouse is not None and _has(hh.spouse.dob) else None
        if died is not None and died == tax_year and not _has(hh.spouse_died_on) and born is not None and (
                born.year == died - 65 or born == date(died - 64, 1, 1)):
            out.append(_q("household.spouse_died_on", "household", "On which day did your spouse die?",
                          "Your spouse would have reached 65 in that year, and the higher standard deduction needs that they did "
                          "before they died.", "household.spouse_died_on"))
        if died is None:
            out.append(_q("household.spouse_death_year", "household",
                          "In what year did your spouse die?",
                          "Qualifying surviving spouse is available for the two tax years AFTER the year of death.",
                          "household.spouse_death_year",
                          disambiguation="The year of death itself is normally a joint-return year; the surviving-"
                                         "spouse status applies to the next two tax years."))
        married_still = died is not None and tax_year is not None and died >= tax_year
        # Whether the home of a dependent child was kept up, and else whether the people listed make a head of household.
        child_home = spouses_home(profile, tax_year) if tax_year is not None else (
            hh.maintained_home_for_dependent_child.value if _has(hh.maintained_home_for_dependent_child) else None)
        heads = opens_head(profile, tax_year, other_than_spouses_child=child_home is False) if tax_year is not None else None
        head = kept_home(profile, tax_year) if tax_year is not None else None
        if not married_still and child_home is None:
            out.append(_q("household.maintained_home_for_dependent_child", "household",
                          "Did you pay more than half the cost of keeping up a home that was the main home of your "
                          "dependent child all year?",
                          "It is the key test for the qualifying-surviving-spouse status.",
                          "household.maintained_home_for_dependent_child",
                          disambiguation="If yes (and your spouse died within the prior two tax years), you may file "
                                         "as a qualifying surviving spouse (the lower married-filing-jointly tax); "
                                         "after an earlier death, as head of household. If no, you file as single."))
        elif not married_still and died is not None and not child_home and heads and head is None and not _has(hh.paid_home_cost) and (
                not _has(hh.filing_status) and not nonresident_path):
            out.append(_q("household.paid_home_cost", "household",
                          f"Did you pay more than half the cost of keeping up your home in {tax_year}?",
                          "With somebody in your home who depends on you it can make you head of household.", "household.paid_home_cost"))
        elif died is not None and not _has(hh.filing_status):
            # Both QSS facts answered -> confirm the filing status so the interview can
            # actually complete (ready_to_fill requires household.filing_status).
            maintained = not married_still and bool(child_home)
            if married_still and died > tax_year:
                suggestion = (f"your spouse died after the end of {tax_year}, so you were married for {tax_year} — normally "
                              "married filing jointly")
            elif married_still:
                suggestion = ("your spouse died during the tax year, which is normally still a joint-return year "
                              "— married filing jointly")
            elif maintained and (tax_year is None or died in (tax_year - 1, tax_year - 2)) and (
                    not hh.dependents or any(m.makes_a_surviving_spouse for m in family(profile, tax_year or died + 1))):   # no foster child
                suggestion = ("you likely qualify as a qualifying surviving spouse (taxed at the "
                              "married-filing-jointly rates)")
            elif (maintained and heads is not False or head and heads) and not nonresident_path and classification != "dual_status_candidate":
                suggestion = "you likely file as head of household"
            else:
                suggestion = "you likely file as single"
            out.append(_q("household.filing_status", "household",
                          f"Based on your answers, {suggestion} — please confirm your filing status.",
                          "A confirmed filing status is required before a draft return can start — it sets your "
                          "brackets, standard deduction, and credit eligibility.",
                          "household.filing_status",
                          disambiguation="Qualifying surviving spouse requires a spouse death in one of the two "
                                         "prior tax years AND keeping up the main home of your dependent child or stepchild, not of a foster child; "
                                         "otherwise an unmarried filer files single (or head of household with a "
                                         "qualifying person)."))
        if nonresident_path:
            notes.append("If your residency result is nonresident alien, Form 1040-NR has a qualifying-surviving-"
                         "spouse box but no head-of-household box.")
    else:
        # Unmarried. Branch the HOH-vs-single advice on the nonresident condition so it
        # agrees with the gating note: Form 1040-NR has no head-of-household box, so do
        # NOT recommend head of household on the nonresident path.
        dual_year = classification == "dual_status_candidate"
        # The whole test in one answer, or the cost of the home with the people listed. Nobody listed who can open it: settled.
        head = kept_home(profile, tax_year) if tax_year is not None else (
            hh.hoh_qualifying_person.value if _has(hh.hoh_qualifying_person) else None)
        if head is None and tax_year is not None and opens_head(profile, tax_year) is False:
            head = False
        if head is None:
            if dual_year:
                # JF1b.12: a dual-status year bars head of household too (Pub 519 ch. 6).
                prompt = ("Did you support a qualifying person (e.g. a child or relative) who lived with you, and "
                          "pay more than half the cost of keeping up their home?")
                disamb = ("This records the qualifying-person fact (the dependent-based credits still read it), but "
                          "your residency result is a dual-status year, and Pub 519 ch. 6 bars head of household "
                          "there: \"You cannot use the head of household Tax Table column or Tax Computation "
                          "Worksheet.\" You file single.")
            elif nonresident_path:
                prompt = ("Did you support a qualifying person (e.g. a child or relative) who lived with you, and "
                          "pay more than half the cost of keeping up their home?")
                disamb = ("This records the head-of-household fact. Note: if your residency result is nonresident "
                          "alien, Form 1040-NR has no head-of-household box, so your options are single, married-"
                          "filing-separately, or qualifying surviving spouse — not head of household."
                          if residency_unknown else
                          "Form 1040-NR has no head-of-household box, so even if you support a qualifying person "
                          "your options as a nonresident alien are single, married-filing-separately, or "
                          "qualifying surviving spouse.")
            else:
                has_dependents = bool(hh.dependents)
                prompt = ("Did you pay more than half the cost of keeping up a home for a qualifying person: your home, where a "
                          "dependent of yours lived with you for more than half of the year, or the own home of your father or "
                          "mother?" if has_dependents else
                          "Do you support a qualifying person (e.g. a child or relative) who lived with you?")
                disamb = ("If yes, you likely file head of household (lower tax than single); if no, single. The person is your "
                          "child, also one whom the other parent claims by Form 8332, or a relative who is your dependent; a "
                          "friend, a cousin or somebody whose support several of you share does not count. A "
                          "recent widow(er) with a dependent child may instead qualify as a surviving spouse.")
            out.append(_q("household.hoh_qualifying_person", "household", prompt,
                          ("An unmarried taxpayer with a qualifying person may file head of household (lower tax "
                           "than single)." if not (nonresident_path or dual_year) else
                           "It records the qualifying-person fact, though a nonresident alien cannot use head of "
                           "household."),
                          "household.hoh_qualifying_person", disambiguation=disamb))
        elif not _has(hh.filing_status):
            # The HOH fact is in: confirm the derived filing status so the unmarried
            # path can actually reach ready_to_fill through the interview alone.
            hoh_fact = bool(head)
            if is_nonresident or dual_year:
                prompt = ("Please confirm your filing status: as an unmarried nonresident alien you file as "
                          "single (Form 1040-NR has no head-of-household box)." if is_nonresident else
                          "Please confirm your filing status: in a dual-status year you file as single (Pub 519 "
                          "ch. 6 bars head of household).")
                disamb = "Answer 'single' to confirm, or correct any earlier answer that is wrong."
            elif hoh_fact and residency_unknown:
                prompt = ("Based on your answers you may qualify for head of household — please confirm your "
                          "filing status: head of household or single?")
                disamb = ("Head of household usually means lower tax than single — but if your residency result "
                          "comes back nonresident alien, Form 1040-NR has no head-of-household box and you file "
                          "single. Confirm residency first if it is still open.")
            elif hoh_fact:
                prompt = ("Based on your answers you likely qualify for head of household — please confirm your "
                          "filing status: head of household or single?")
                disamb = ("Head of household usually means lower tax than single; it requires paying more than "
                          "half the cost of keeping up the home of a qualifying person who lived with you more "
                          "than half the year.")
            else:
                prompt = "Based on your answers you file as single — please confirm your filing status."
                disamb = ("Answer 'single' to confirm — or, if you actually did keep up a home for a qualifying "
                          "person, say so and we revisit head of household.")
            out.append(_q("household.filing_status", "household", prompt,
                          "A confirmed filing status is required before a draft return can start — it sets your "
                          "brackets, standard deduction, and credit eligibility.",
                          "household.filing_status", disambiguation=disamb))

    # Residency-gated status restriction note (conditional when not yet computable).
    if not _has(hh.filing_status):
        if is_nonresident:
            note = ("Nonresident-alien filers (Form 1040-NR) cannot use married-filing-jointly or head of "
                    "household; the available statuses are single, married-filing-separately, or qualifying "
                    "surviving spouse.")
            if _married_for_year(profile, tax_year) and not _election_unavailable(profile, tax_year):
                # JF5b part 3b: either spouse may be the nonresident (Pub 519 ch. 1).
                note += (" A joint Form 1040 is still open under the §6013(g)/(h) election if your spouse is a U.S. "
                         "citizen or resident at the end of the year (Pub 519 ch. 1: \"one spouse is a U.S. citizen "
                         "or a resident alien and the other spouse is a nonresident alien\") — record "
                         "residency_facts.section_6013_election.")
            notes.append(note)
        elif is_resident and not spouse_nra_path and not election:
            notes.append("Your residency result is resident alien, so all filing statuses are available — "
                         "married-filing-jointly and head of household included.")
        elif is_resident and spouse_nra_path:
            # "All statuses available" would be wrong law here: §6013(a)(1) bars a
            # joint return when EITHER spouse is a nonresident alien, absent the
            # election — the spouse-direction note below carries the restriction.
            pass
        elif residency_unknown:
            notes.append("If your residency result is nonresident alien, Form 1040-NR has no married-filing-jointly "
                         "or head-of-household box — the available statuses would be single, married-filing-"
                         "separately, or qualifying surviving spouse. If you are a resident alien, all statuses are "
                         "available. Confirm residency to finalize.")

    # An empty dependents list cannot distinguish "no dependents" from "not asked yet"
    # (the schema has no None sentinel), so the question is asked only until the
    # filing status is confirmed — the last household gate — instead of forever.
    if not hh.dependents and not _has(hh.filing_status):
        out.append(_q("household.dependents", "household",
                      "Do you have any dependents to claim? If so, list each one (name and relationship); "
                      "answer 'none' if you have no dependents.",
                      "Dependents drive the child tax credit, credit for other dependents, and EITC.",
                      "household.dependents",
                      disambiguation="We follow up per dependent for date of birth and SSN — those facts gate "
                                     "the credits."))

    # Dependent-care fact (Form 2441, Phase G item G2): asked once dependents
    # exist, until a dependent-care entry is recorded in the document inventory
    # (any status — 'not_applicable' records a 'no', mirroring the 1095-A
    # pattern; the Household schema has no dedicated fact field).
    if hh.dependents and not any(_mentions_dependent_care(d.kind) for d in profile.income_documents):
        both = " (both spouses)" if married else ""
        out.append(_q("household.dependent_care", "household",
                      f"Did you pay anyone to care for a child or other qualifying person so you{both} "
                      f"could work or look for work?",
                      "Care paid so you could work can be worth the child and dependent care credit "
                      "(Form 2441) — a credit that is silently lost if nobody asks.",
                      "income_documents[]",
                      disambiguation="If yes, add a 'dependent care provider statement' entry to the "
                                     "document inventory (status 'have' or 'missing') — Form 2441 "
                                     "requires each provider's name, address, and TIN (SSN or EIN), and "
                                     "the credit computes from the calc op dependent_care_credit "
                                     "(expenses + how many qualifying persons). If no, add the entry "
                                     "with status 'not_applicable' so the answer is recorded and the "
                                     "interview stops asking. Pay to your spouse, the child's other parent, your own child "
                                     "under 19 or a dependent of yours does not count (IRC 21(e)(6))."))

    # Per-dependent follow-ups: a name-only dependent cannot be evaluated for the
    # CTC/ODC/EITC (the estimator EXCLUDES dependents with no DOB), so ask until
    # every listed dependent has a date of birth and an SSN answer.
    for i, dep in enumerate(hh.dependents):
        if dep.dob is None:
            out.append(_q(f"household.dependents[{i}].dob", "household",
                          f"What is {dep.name}'s date of birth?",
                          "Age gates the Child Tax Credit (under 17), the credit for other dependents, and the "
                          "EITC — a dependent with no date of birth on file is EXCLUDED from these credits.",
                          f"household.dependents[{i}].dob"))
        if dep.has_ssn is None:
            out.append(_q(f"household.dependents[{i}].has_ssn", "household",
                          f"Does {dep.name} have a work-eligible Social Security number?",
                          "The Child Tax Credit and EITC require the dependent to have a work-eligible SSN; a "
                          "dependent with an ITIN/ATIN instead still gets the $500 credit for other dependents.",
                          f"household.dependents[{i}].has_ssn",
                          disambiguation="Answer yes for an SSN that is valid for employment (most SSNs are); "
                                         "answer no if the dependent has an ITIN or ATIN instead of an SSN."))

    _dependent_test_questions(profile, tax_year, married, nonresident_path, out)

    # ── H2: other taxpayers in the household (e.g. an unmarried couple) ──
    # Asked only for UNMARRIED filers (a spouse already has a full model) and
    # only until answered: the sentinel makes an empty list mean "none", not
    # "never asked" — the same ambiguity the state-footprint sentinels resolve.
    if hh is not None and _marital(profile) == "unmarried":
        if not hh.other_taxpayers and not _has(hh.no_other_taxpayers):
            out.append(_q("household.other_taxpayers", "household",
                          "Does anyone else in your household file their own tax return (an unmarried "
                          "partner, a roommate, an adult relative)?",
                          "A shared household is two returns and one budget: knowing who else files stops "
                          "wrong dependent claims and unlocks household-level planning.",
                          "household.other_taxpayers",
                          disambiguation="List each person with their relationship (unmarried_partner / roommate / "
                                         "relative / other) and whether they are a U.S. citizen or resident — or "
                                         "answer 'nobody' (set no_other_taxpayers: true). An unmarried partner is "
                                         "NOT a spouse and NOT (usually) a dependent; they file their own return."))
        partners = [ot for ot in hh.other_taxpayers if ot.relationship == "unmarried_partner"]
        if partners:
            names = ", ".join(ot.name for ot in partners)
            notes.append(
                f"Unmarried partner in the household ({names}): you file SEPARATELY — two returns, no "
                f"MFJ. Married-filing-jointly exists only for spouses; an unmarried couple is two single "
                f"(or HoH) filers, whatever the household economics."
            )
            if any(ot.us_person is False for ot in partners):
                notes.append(
                    "Do NOT claim the partner as a dependent: §152(b)(3) requires a dependent to be a "
                    "U.S. citizen, national or resident (or a Canada/Mexico resident) — a nonresident "
                    "partner fails that gate no matter how much support you paid, which is exactly the "
                    "mistake the 'qualifying relative' label invites."
                )
            # JF1b.8: the election's precondition rides the note — one spouse a U.S. citizen or
            # resident at year end (6013(g)), or becoming a resident during the year (6013(h));
            # two nonresident aliens who both stay nonresident cannot elect (Pub 519 ch. 1).
            notes.append(
                "If you marry mid-plan: marriage opens MFJ — and with a nonresident spouse, only via the "
                "§6013(g)/(h) election (worldwide income becomes taxable; FICA does NOT start on an "
                "exempt spouse's wages), which needs one of you to be a U.S. citizen or resident: at the end "
                "of the year (IRC 6013(g)), or by becoming a resident during it (IRC 6013(h), a dual-status "
                "year). Two nonresident aliens who both stay nonresident all year cannot elect. "
                + residency.SECTION_6013_PRECONDITION
                + " Price the branch TODAY with compare_scenarios (us_resident_election: true) instead of "
                "guessing."
            )


def _section_6013_fact_question(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> None:
    """Record the §6013(g)/(h) election once married-filing-jointly is chosen (P-018).

    A joint return with a nonresident alien exists only under the election (Pub
    519, Frequently Asked Questions: "Generally, you cannot file as married filing
    jointly if either spouse was a nonresident alien at any time during the tax
    year"), and the election is a residency FACT the estimator and residency tool
    need — never left implied by the status. Asked when MFJ is chosen, either
    spouse is (or may be) a nonresident alien on the no-election facts, and the
    fact is still unanswered; either answer stops it.

    JF5b part 3b: the same question is asked, whatever the status, when the TAXPAYER's
    prior-year return is recorded as a joint Form 1040 under the election and no answer
    is recorded for this year — IRC 6013(g)(3): the election applies "to all subsequent
    taxable years until terminated", so it may still be in effect. Until the answer the estimate takes
    it as going on for a citizen or resident with a nonresident spouse, and not where the taxpayer is the
    nonresident (:func:`_earlier_choice_taken`).
    """
    hh = profile.household
    rf = profile.residency_facts
    if rf is not None and _has(rf.section_6013_election):
        return
    if _continuing_election_open(profile, tax_year) and not _election_unavailable(profile, tax_year):
        prior = residency_profile.earlier_choice(profile, tax_year)
        taken = _earlier_choice_taken(profile, tax_year) is not None
        out.append(_q("household.section_6013_election", "household",
                      f"Your {prior} return is recorded as a joint Form 1040 under the §6013(g)/(h) election. Is that "
                      f"election still in effect for {tax_year}? (An IRC 6013(g) election continues until it is ended "
                      "— revoked, a spouse's death, a legal separation, or ended by the IRS. Recorded on YOUR "
                      "residency_facts.section_6013_election — the taxpayer's, never the spouse's: the choice is "
                      "joint.)",
                      "While it is in effect both spouses are \"treated for income tax purposes as residents for your "
                      "entire tax year\" (Pub 519 ch. 1) — Form 1040, the standard deduction, NIIT, worldwide income "
                      "and no deposit-interest exclusion, on a joint or a separate return — so the estimate needs the "
                      "answer: " + ("until then it takes the choice as going on, and a nonresident spouse does not open head of "
                                    "household." if taken else
                                    "it never applies the election from the prior-year return alone."),
                      "residency_facts.section_6013_election",
                      disambiguation="Answer true if the election is still in effect (a later year of it: on a joint "
                                     "return check the box and enter the spouse's name — no new statement), or false "
                                     "if it was ended. " + residency.SECTION_6013G_DURATION + " "
                                     + residency.SECTION_6013_ENDING))
        return
    if hh is None or not _has(hh.filing_status) or hh.filing_status.value != "married_filing_jointly":
        return
    ident = profile.identity
    visa_holder = _non_us_for_year(ident, tax_year)
    own = _classification_without_election(profile, tax_year)
    taxpayer_nra = own in ("nonresident", "dual_status_candidate") or (visa_holder and own is None)
    sp = hh.spouse
    spouse_nra = (
        sp is not None and _has(sp.us_person) and sp.us_person.value is False
        and _spouse_classification(profile, tax_year, honor_election=False) != "resident"
    )
    if not (taxpayer_nra or spouse_nra) or _election_unavailable(profile, tax_year):
        return  # nothing to elect, or (both nonresident on the facts) nothing available — a note says so
    out.append(_q("household.section_6013_election", "household",
                  "You chose married-filing-jointly, and one of you is (or may be) a nonresident alien: a joint "
                  "return with a nonresident alien exists only under the §6013(g)/(h) election. Are you making "
                  "that election for this year (or does one you made earlier remain in effect)? (Recorded on "
                  "YOUR residency_facts.section_6013_election — the taxpayer's, never the spouse's: the choice "
                  "is joint.)",
                  "The election is a residency fact, not only a status choice: under it both spouses are "
                  "\"treated for income tax purposes as residents for your entire tax year\" (Pub 519 ch. 1) — it "
                  "decides the standard deduction, NIIT and the deposit-interest exclusion, and the statement "
                  "both spouses sign.",
                  "residency_facts.section_6013_election",
                  disambiguation="Answer true to elect — attach the statement signed by both spouses to the FIRST "
                                 "joint return the choice applies to (Pub 519 ch. 1) — OR if an election made in an "
                                 "earlier year remains in effect (then check the box and enter the spouse's name; no "
                                 "new statement), or false to decline. "
                                 + residency.SECTION_6013_DECLINE
                                 + " compare_scenarios (us_resident_election) prices both. "
                                 + residency.section_6013_texts(_section_6013_kind(profile, tax_year))[1]))


def _spouse_residency_questions(
    profile: Profile, out: list[IntakeQuestion], notes: list[str], tax_year: int | None
) -> None:
    """The NRA-spouse §6013(g)/(h) battery (married path only).

    A joint return generally requires both spouses to be U.S. persons or
    residents (§6013(a)(1)); whether the couple needs the §6013(g)/(h) election
    is decided by the SPOUSE'S own residency, so intake asks, in dependency
    order and without ever looping (each answered fact stops its question):

    - household.spouse.us_person (the gate — mirrors identity.us_person);
    - the spouse's own visa timeline + per-year day counts (enough for
      residency.classify on the spouse's own facts) when the spouse is not a
      US person;
    - whether the couple makes the §6013(g)/(h) election when the spouse is
      (or may be) a nonresident alien — answered into the residency FACT
      residency_facts.section_6013_election (P-018), so the question stops once
      that fact, or household.filing_status, is recorded; with the election in
      effect the spouse is a resident for the year and nothing more is asked.
    """
    hh = profile.household
    sp = hh.spouse
    if sp is None or not _has(sp.us_person):
        out.append(_q("household.spouse.us_person", "household",
                      "Is your spouse a U.S. citizen or lawful permanent resident (green-card holder)?",
                      "A joint return generally requires both spouses to be U.S. persons or residents — a "
                      "nonresident-alien spouse changes the filing-status options (§6013(g)/(h)).",
                      "household.spouse.us_person",
                      disambiguation="Answer yes only for citizens and green-card holders. A spouse on an "
                                     "F/J/H/L/etc. visa — or living abroad with no U.S. immigration status — "
                                     "answers no; we then check the spouse's own residency by their days in "
                                     "the U.S."))
        return  # the rest of the battery depends on this answer; ask it first.
    if sp.us_person.value is not False:
        return  # a US-person spouse needs no residency check and no election.

    imm = sp.immigration
    if imm is None or not imm.visa_timeline:
        out.append(_q("household.spouse.visa_timeline", "household",
                      "List each U.S. immigration status your spouse has held and its exact start/end dates "
                      "(if your spouse has never held U.S. status — e.g. lives abroad — say so).",
                      "The spouse's own residency (their visa periods plus days in the U.S.) decides whether a "
                      "joint return needs the §6013(g)/(h) election.",
                      "household.spouse.immigration.visa_timeline",
                      disambiguation="Use date ranges, not a single 'current status' — mid-year changes matter, "
                                     "exactly as for your own timeline (pitfall P-004)."))

    rf = sp.residency_facts
    years_known = set(rf.days_in_us) if rf else set()
    spouse_days_why = ("The Substantial Presence Test runs on the SPOUSE'S own days — it decides whether they "
                       "are already a U.S. resident (no election needed to file jointly) or a nonresident alien "
                       "(joint filing then needs the §6013(g)/(h) election).")
    spouse_days_disambiguation = ("Give a count for EVERY listed year — 0 is a valid answer for a year your "
                                  "spouse spent entirely outside the U.S. Their I-94 travel history gives exact "
                                  "dates; exact dates beat a guess.")
    if tax_year is not None:
        needed = {tax_year, tax_year - 1, tax_year - 2} | _exempt_category_years_from(imm, tax_year)
        missing = sorted(y for y in needed if y not in years_known)
        if missing:
            year_list = ", ".join(str(y) for y in missing)
            out.append(_q("household.spouse.days_in_us", "household",
                          f"How many days was your spouse physically present in the U.S. in each of these years: "
                          f"{year_list}? (One count per year; answer 0 for a year spent entirely outside the U.S.)",
                          spouse_days_why,
                          "household.spouse.residency_facts.days_in_us",
                          disambiguation=spouse_days_disambiguation))
    elif rf is None or not years_known:
        out.append(_q("household.spouse.days_in_us", "household",
                      "How many days was your spouse physically present in the U.S. in the tax year AND in each "
                      "of the two preceding years (plus any year they held F/J/M/Q status)?",
                      spouse_days_why,
                      "household.spouse.residency_facts.days_in_us",
                      disambiguation=spouse_days_disambiguation))

    if _choice_applies(profile, tax_year):
        return  # the election is recorded: the spouse is a resident for the year (the household note says so).
    classification = _spouse_classification(profile, tax_year)
    if classification == "resident":
        notes.append("Your spouse's own residency result is RESIDENT alien (they pass the Substantial Presence "
                     "Test), so a joint return is available without a §6013(g)/(h) election.")
        return
    if _has(hh.filing_status) or (profile.residency_facts is not None
                                  and _has(profile.residency_facts.section_6013_election)):
        return  # the election decision is recorded (the fact, or the chosen status) — stop asking.
    if _election_unavailable(profile, tax_year):
        return  # both nonresident on the recorded facts: not available (the household note says so).
    if _continuing_election_open(profile, tax_year):
        return  # household.section_6013_election asks whether the prior-year election continues (JF5b).
    confirmed = classification == "nonresident"
    lead = ("Your spouse's residency result is NONRESIDENT alien."
            if confirmed else
            "Your spouse may be a nonresident alien (their residency is not confirmed yet).")
    out.append(_q("household.spouse.section_6013_election", "household",
                  f"{lead} Are you making the §6013(g)/(h) election — treating your spouse as a U.S. resident "
                  f"so you can file jointly — or declining it? (Unsure? Price both first.) It is recorded on YOUR "
                  f"residency_facts.section_6013_election — the taxpayer's, not household.spouse's: the choice is "
                  f"joint.",
                  "A joint return with a nonresident-alien spouse is only valid WITH the election (§6013(a)(1) "
                  "bars it otherwise); the choice changes the tax, whose income is taxed, and what must be "
                  "attached to the return.",
                  "residency_facts.section_6013_election",
                  disambiguation="Electing under §6013(g)/(h) treats the nonresident spouse as a U.S. RESIDENT: "
                                 "you file married-filing-jointly on your combined WORLDWIDE income — the "
                                 "spouse's foreign income becomes taxable too — and the election statement "
                                 "(signed by BOTH spouses) is attached to the FIRST joint return the choice applies "
                                 "to; if an election made in an earlier year remains in effect, answer true too (check "
                                 "the box and enter the spouse's name; no new statement). "
                                 + residency.SECTION_6013_DECLINE
                                 + " On a married-filing-separately return, if your spouse doesn't have and isn't "
                                 "required to have "
                                 "an SSN or ITIN, enter 'NRA' in the entry space below the filing status checkboxes "
                                 "(Pub 501). To EVALUATE first, price both with "
                                 "compare_scenarios (us_resident_election true on married_filing_jointly vs false "
                                 "on married_filing_separately). To DECIDE, record the TAXPAYER's "
                                 "residency_facts.section_6013_election (true = elect, false = decline) — the "
                                 "residency fact the estimate and the residency tool apply (P-018) — and then "
                                 "the filing status."))
    notes.append(
        ("Your spouse's residency result is nonresident alien: " if confirmed else
         "If your spouse is a nonresident alien: ")
        + "a joint return is only available by electing under §6013(g)/(h) to treat them as a U.S. resident "
          "(their worldwide income becomes taxable). " + residency.SECTION_6013_DECLINE + " "
          # N-14: the label misleads — push back unprompted; "married ⇒ the
          # exclusion is gone" is the conclusion the word invites.
          "It is the ELECTION, not the marriage, that changes the spouse's tax attributes: the §871(i) "
          "exclusion of US bank-deposit interest survives the marriage and ends only if the election is "
          "made — while the F/J FICA exemption is STATUS-based and survives even the election."
    )


# The H3 trigger checklist (worksheet Part 4): each item is a way a one-state
# answer hides a second state return.
_FOOTPRINT_TRIGGERS = (
    "Then confirm each trigger explicitly: (1) moved across state lines mid-year — give the move dates; "
    "(2) lived in one state while working REMOTELY for an employer in another — this often triggers "
    "returns in BOTH states, so give the employer's state per segment; (3) business travel or a short "
    "assignment over ~30 days in another state — which state, how many days; (4) school in one state, "
    "internship in another; (5) the state you lived in and W-2 Box 15 disagree; (6) any period outside "
    "the US; (7) no-income-tax states (WA/TX/FL/NV/SD/WY/AK/TN/NH) still get real date ranges — the "
    "OTHER segment in a taxing state is what makes you file there."
)

_FOOTPRINT_SENTINELS = (
    "If you had no US residence (lived abroad all year) set no_us_residence: true, and if you had no US "
    "work set no_us_work: true — an explicit 'none' ends this question; an empty list does not."
)


def _remote_employer_followup(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> None:
    """The remote-work second-state trap (N-3): a remote segment without the
    employer's state is complete enough to END the interview but not complete
    enough to SCOPE — a convenience-of-the-employer state can source those wages
    to the employer's state, so state_scope cannot warn without knowing it."""
    years = [tax_year] if tax_year is not None else sorted(profile.state_footprint)
    segments = []
    for y in years:
        entry = profile.state_footprint.get(y)
        if entry is None:
            continue
        for p in entry.worked:
            if p.remote and p.employer_state is None and p.state.upper() != "ABROAD":
                until = p.end.isoformat() if p.end else "present"
                segments.append(f"{p.start.isoformat()} to {until}, worked from {p.state.upper()}")
    if not segments:
        return
    out.append(_q("state_footprint.remote_employer_state", "state_footprint",
                  f"For your remote work segment(s) ({'; '.join(segments)}): in which state does the "
                  f"employer sit?",
                  "A convenience-of-the-employer state can source remote wages to the EMPLOYER's state — a "
                  "second state return that 'where did you work' alone never reveals.",
                  f"state_footprint.{tax_year if tax_year is not None else '<tax_year>'}.worked[].employer_state",
                  disambiguation="Set employer_state (two-letter code) on each remote work period. If the "
                                 "employer sits in the same state you worked from, set employer_state equal to "
                                 "state — an explicit answer ends this question; leaving it blank does not."))


def _state_footprint_questions(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> None:
    # Completeness is judged PER YEAR and PER DIMENSION. The old logic returned
    # early whenever ANY footprint entry existed, so a 2023 answer silenced the
    # question for a 2025 interview, an empty entry passed for an answered one,
    # and lived-without-worked passed for complete — three ways for state_scope
    # to run on a footprint the user never actually gave for the asked year.
    if tax_year is not None:
        entry = profile.state_footprint.get(tax_year)
        if entry is not None and entry.is_complete():
            _remote_employer_followup(profile, out, tax_year)
            return
        missing = []
        if entry is None or not (entry.lived or entry.no_us_residence):
            missing.append("LIVED")
        if entry is None or not (entry.worked or entry.no_us_work):
            missing.append("WORKED")
        stale = sorted(y for y in profile.state_footprint if y != tax_year)
        stale_note = (
            f" The footprint on file covers {', '.join(map(str, stale))} — a different year's answer "
            f"never carries over; states and dates change year to year." if stale else ""
        )
        out.append(_q("state_footprint.lived_worked", "state_footprint",
                      f"For {tax_year}: cut the year into SEGMENTS and give, per segment, where you "
                      f"{' and where you '.join(missing)} (with exact date ranges).",
                      "It determines which state returns (if any) you must file and how income is sourced."
                      + stale_note,
                      f"state_footprint.{tax_year}.lived[], state_footprint.{tax_year}.worked[]",
                      disambiguation="One segment per row of the worksheet's Part 4 table: dates, lived state, "
                                     "worked state, remote or not, and the employer's state when it differs from "
                                     "where you worked. Never answer with a single state name — 'I'm in CA' and "
                                     "'I moved WA→CA on March 1' are different returns. " + _FOOTPRINT_TRIGGERS
                                     + " " + _FOOTPRINT_SENTINELS))
        return
    if profile.state_footprint:
        _remote_employer_followup(profile, out, None)
        return
    out.append(_q("state_footprint.lived_worked", "state_footprint",
                  "For the tax year, cut the year into SEGMENTS: for each, where you LIVED and where you "
                  "WORKED, with exact date ranges.",
                  "It determines which state returns (if any) you must file and how income is sourced.",
                  "state_footprint.<tax_year>.lived[], state_footprint.<tax_year>.worked[]",
                  disambiguation="One segment per row of the worksheet's Part 4 table: dates, lived state, "
                                 "worked state, remote or not, and the employer's state when it differs from "
                                 "where you worked. Never answer with a single state name — 'I'm in CA' and "
                                 "'I moved WA→CA on March 1' are different returns. " + _FOOTPRINT_TRIGGERS
                                 + " " + _FOOTPRINT_SENTINELS))


def _mentions_1095a(kind: str) -> bool:
    return "1095A" in re.sub(r"[^0-9A-Z]", "", kind.upper())


def _mentions_ssa1099(kind: str) -> bool:
    """True for an inventory entry that is a Social Security benefit statement (SSA-1099)."""
    return "SSA1099" in re.sub(r"[^0-9A-Z]", "", kind.upper())


def _mentions_dependent_care(kind: str) -> bool:
    """True for any inventory entry recording the dependent-care fact ('dependent
    care provider statement', 'Form 2441', 'childcare receipts', ...)."""
    k = re.sub(r"[^0-9A-Z]", "", kind.upper())
    return "2441" in k or "DEPENDENTCARE" in k or "CHILDCARE" in k or "DAYCARE" in k


def _mentions_foreign_account(kind: str) -> bool:
    """True for any inventory entry recording the FOREIGN-ACCOUNT fact.

    Matches however the agent chose to spell it — "foreign bank statement",
    "FBAR", "FinCEN 114", "Form 8938", "overseas account", "HDFC savings
    (foreign)" — because the ANSWER is what matters, not the wording. Accepts a
    'not_applicable' entry as a recorded NO, the same convention
    :func:`_mentions_1095a` uses, so answering once stops the question.

    EVERY TOKEN HERE IS DISTINCTIVE ON PURPOSE, and a bare "114" is NOT: because
    ``kind`` is free text an agent writes, it routinely carries an ACCOUNT NUMBER
    ("Chase checking acct 1145 statement", "1099-INT acct 1140023"), and matching
    the three digits alone made both of those read as a recorded foreign-account
    answer. Reproduced before the fix, on a DOMESTIC document: the question
    ``income_documents.foreign_accounts`` was suppressed — the steepest-penalty
    question in the interview, silenced by a US bank's account number — while
    :func:`_foreign_account_note` simultaneously fired and told the filer to
    e-file an FBAR for that US account. So the form number is matched only in the
    spellings that name the FORM ("FinCEN 114", "Form 114"), never as loose
    digits. The other tokens are already long enough to be safe ("FBAR",
    "FINCEN", "8938" — a 4-digit IRS form number, the ``_mentions_dependent_care``
    precedent).
    """
    k = re.sub(r"[^0-9A-Z]", "", kind.upper())
    return (
        "FBAR" in k
        or "FINCEN" in k
        or "FORM114" in k
        or "8938" in k
        or "FOREIGNACCOUNT" in k
        or "FOREIGNBANK" in k
        or "FOREIGNFINANCIAL" in k
        or "OVERSEASACCOUNT" in k
        or "OVERSEASBANK" in k
    )


def _mentions_1099int(kind: str) -> bool:
    """True for an inventory entry that names Form 1099-INT ("1099-INT", "1099INT",
    "Form 1099-INT (Chase)"). Seven characters that name the FORM — the P-012 rule,
    never loose digits."""
    return "1099INT" in re.sub(r"[^0-9A-Z]", "", kind.upper())


def _records_interest_character(kind: str) -> bool:
    """True when a 1099-INT entry records WHETHER its interest is deposit interest.

    Both answers spell the word: "1099-INT (bank deposit)" and "1099-INT (not a
    deposit — brokerage/bond interest)" each carry DEPOSIT, so one recorded answer,
    either way, stops :func:`_income_document_questions` asking. The token is a
    WORD, not digits, so an account number can never collide with it (P-012); a
    payer whose name contains "deposit" is a bank, and the question it would
    suppress is then answered by the name itself.
    """
    return "DEPOSIT" in re.sub(r"[^0-9A-Z]", "", kind.upper())


def _records_deposit_interest(kind: str) -> bool:
    """True when a 1099-INT entry's recorded character is DEPOSIT interest — the word DEPOSIT
    without the "not a deposit" answer (:func:`_records_interest_character`'s two answers)."""
    token = re.sub(r"[^0-9A-Z]", "", kind.upper())
    return "DEPOSIT" in token and not any(neg in token for neg in ("NOTADEPOSIT", "NONDEPOSIT", "NOTDEPOSIT", "NODEPOSIT"))


def _records_interest_period(kind: str) -> bool:
    """True when a deposit 1099-INT entry records the amount received before the residency
    starting date (JF5b.3) — the words RESIDENCY START ("residency starting date", "residency
    start date"), a WORD token like DEPOSIT, never digits (P-012)."""
    return "RESIDENCYSTART" in re.sub(r"[^0-9A-Z]", "", kind.upper())


def _income_document_questions(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> None:
    if not profile.income_documents:
        out.append(_q("income_documents.inventory", "income_documents",
                      "What income documents did you receive (W-2, 1099-NEC/INT/DIV/B, 1098-T, K-1, …)?",
                      "Every income document maps to lines on the return; missing ones leave gaps.",
                      "income_documents[]",
                      disambiguation="Include 'have', 'still need', and 'not applicable' for each — we file from "
                                     "documents, never from memory."))
    # Marketplace coverage is the one document users predictably forget to volunteer,
    # and the one whose omission freezes refunds (Form 8962 reconciliation is
    # mandatory when advance premium tax credit was paid) — ask explicitly until a
    # 1095-A entry exists in ANY status ('not_applicable' records a 'no').
    if not any(_mentions_1095a(d.kind) for d in profile.income_documents):
        yr = str(tax_year) if tax_year is not None else "the tax year"
        out.append(_q("income_documents.marketplace_coverage", "income_documents",
                      f"Did you (or anyone on your return) have health insurance through the Marketplace — "
                      f"healthcare.gov or a state exchange — at any point in {yr}?",
                      "Marketplace coverage comes with Form 1095-A; if advance premium tax credit was paid, the "
                      "return MUST reconcile it on Form 8962 — omitting it gets the refund frozen (IRS letter 12C).",
                      "income_documents[]",
                      disambiguation="If yes, add a 1095-A entry to the document inventory (status 'have', or "
                                     "'missing' until you find it). If no, add a 1095-A entry with status "
                                     "'not_applicable' so the interview records the answer and stops asking."))

    # THE FOREIGN ACCOUNT — elicited, never waited for (Phase I4). A filer with a
    # home-country account does not bring it up: it produced no US tax document,
    # often no taxable income at all, and it does not feel like part of "my
    # taxes". But the duty exists REGARDLESS of tax result (Treas. Reg.
    # 1.6038D-2(a)(8); irs.gov's FBAR page says the same for the FBAR), and the
    # non-willful FBAR penalty alone starts at five figures — 31 U.S.C.
    # 5321(a)(5)(B)(i)'s $10,000, inflation-adjusted to $16,536 for penalties
    # assessed on or after 2025-01-17 (31 CFR 1010.821). This repo's own user
    # base (F-1 -> OPT -> H-1B) routinely keeps one. So the question is asked
    # EXPLICITLY, until the inventory records an answer in ANY status —
    # 'not_applicable' is how a NO is recorded, exactly as for the 1095-A. The
    # THRESHOLDS are deliberately in the question text, because "it is only a
    # few thousand dollars" is the wrong reason to say no: the FBAR test is
    # $10,000 AGGREGATE at the highest point, not per account and not at year
    # end.
    if not any(_mentions_foreign_account(d.kind) for d in profile.income_documents):
        yr = str(tax_year) if tax_year is not None else "the tax year"
        out.append(_q("income_documents.foreign_accounts", "income_documents",
                      f"At any point during {yr}, did you{' or your spouse' if _married_for_year(profile, tax_year) else ''} have any bank, brokerage, retirement or "
                      f"other financial account OUTSIDE the United States — including one you only "
                      f"have signing authority over, and including an account back home you barely "
                      f"use? What was the HIGHEST balance each one reached, in its own currency?",
                      "Two separate reports can be required even when the account earned nothing and "
                      "no tax is owed: FinCEN Form 114 (the FBAR) once ALL foreign accounts together "
                      "top $10,000 at any moment in the year, and Form 8938 at higher thresholds. "
                      "Non-willful FBAR penalties start at $10,000 (inflation-adjusted to $16,536 "
                      "for penalties assessed on or after 2025-01-17) — the steepest exposure "
                      "anywhere in this return.",
                      "income_documents[]",
                      disambiguation="Answer with the account's HIGHEST balance during the year, not "
                                     "its year-end balance, and count every account: the FBAR test is "
                                     "$10,000 AGGREGATE across all of them at any one time, so two "
                                     "accounts of $6,000 each are reportable and both can be empty on "
                                     "December 31. It does not matter whether the account produced "
                                     "income, and married-filing-jointly does NOT double the $10,000. "
                                     "If yes, add a 'foreign account statement' entry to the document "
                                     "inventory (status 'have', or 'missing' until you gather the "
                                     "statements) and run calc op foreign_asset_reporting for the "
                                     "cited verdict on BOTH forms. If no, add a 'foreign account "
                                     "statement' entry with status 'not_applicable' so the interview "
                                     "records the answer and stops asking."))

    # THE NONRESIDENT'S 1099-INT (N-8, P-013). The bank sends the form regardless
    # of the payee's status, and a nonresident's interest on a US bank deposit is
    # NOT income — IRC 871(i)(2)(A) ("interest on deposits, if such interest is not
    # effectively connected with the conduct of a trade or business within the
    # United States"; 871(i)(3) defines deposits), Pub 519 ch. 3 (Exclusions From
    # Gross Income — Interest Income), Instructions for Form 1040-NR line 2b,
    # Exception 3 — while bond/brokerage interest on the same form is taxed. The
    # estimator models the exclusion only for interest CHARACTERIZED as deposit
    # interest (IncomeSnapshot.bank_deposit_interest), so the character is asked
    # here, once, for a CONFIRMED nonresident with an uncharacterized 1099-INT in
    # the inventory (a resident's interest is all taxable — nothing to ask). The
    # answer is recorded in the entry's kind, the same free-text convention the
    # 1095-A and foreign-account questions use, and either answer stops the
    # question. The exclusion belongs to the PAYEE (P-013 rule (e), P-018), so a
    # 1099-INT is asked about only when its OWNER classifies nonresident — the
    # taxpayer's own forms on the taxpayer's residency, the spouse's on the spouse's
    # own facts (never the taxpayer's), and nobody's under the §6013(g)/(h) election. A
    # DUAL-STATUS owner is asked too (JF5b.3): the exclusion covers the part of the year before
    # the residency starting date (Treas. Reg. 1.871-13(a)(1)), so the character matters there,
    # and a deposit 1099-INT then gets the period question below.
    owner_class: dict[str, str] = {}
    taxpayer_class = _residency_classification(profile, tax_year)
    if taxpayer_class in ("nonresident", "dual_status_candidate"):
        owner_class["taxpayer"] = taxpayer_class
    spouse_class = _spouse_classification(profile, tax_year) if _marital(profile) == "married" else None
    if spouse_class in ("nonresident", "dual_status_candidate"):
        owner_class["spouse"] = spouse_class
    if owner_class:
        uncharacterized = [
            d for d in profile.income_documents
            if d.owner in owner_class and _mentions_1099int(d.kind) and d.status != "not_applicable"
            and not _records_interest_character(d.kind)
        ]
        if uncharacterized:
            owners = {d.owner for d in uncharacterized}
            asked = owner_class["spouse"] if owners == {"spouse"} else owner_class["taxpayer"]
            result = (
                "NONRESIDENT alien" if asked == "nonresident"
                else "a DUAL-STATUS year (a nonresident alien before the residency starting date, a resident after it)"
            )
            whose = (
                f"Your spouse's residency result is {result} and the document inventory has a 1099-INT of theirs."
                if owners == {"spouse"}
                else f"Your residency result is {result} and your document inventory has a 1099-INT."
            )
            dual_asked = any(owner_class[o] == "dual_status_candidate" for o in owners)
            out.append(_q("income_documents.interest_character", "income_documents",
                          f"{whose} Is that interest from a DEPOSIT account — checking, savings, money market "
                          "or CD — with a US bank, credit union or savings institution (or an amount an "
                          "insurance company holds for you under an agreement to pay interest), and unrelated "
                          "to any US trade or business you run? Or is it something else (bond, brokerage or "
                          "Treasury interest)?",
                          "For a nonresident alien, interest on US bank deposits that is not effectively "
                          "connected with a US trade or business is NOT income: IRC 871(i)(2)(A) exempts it "
                          "from the 30% tax and Pub 519 ch. 3 (Exclusions From Gross Income — Interest Income) "
                          "excludes it from gross income, so it does not go on the Form 1040-NR "
                          + (f"line {form_line(tax_year, 'f1040nr.taxable_interest')} " if tax_year else
                             "taxable-interest line ")
                          + "(the Instructions' Exception 3 for that line). Interest that is NOT deposit "
                          "interest gets no such exclusion — it is taxed on Schedule NEC line 2 at 30%/treaty "
                          "rate, or as effectively connected income, unless a separate exemption such as "
                          "portfolio interest (IRC 871(h)) applies. A §6013(g)/(h) election to file jointly "
                          "ENDS the exclusion; the marriage itself does not."
                          + (" In a DUAL-STATUS year only the part received before the residency starting date "
                             "is excluded — Treas. Reg. 1.871-13(a)(1) taxes the year \"under two different sets "
                             "of rules, one relating to resident aliens for the period of residence and the other "
                             "relating to nonresident aliens for the period of nonresidence\" — and the rest is "
                             "taxed like any resident's interest." if dual_asked else ""),
                          "income_documents[].kind",
                          disambiguation="Record the character in the 1099-INT entry's kind — e.g. "
                                         "'1099-INT (bank deposit)' or '1099-INT (not a deposit — brokerage/bond "
                                         "interest)' — so the interview stops asking. When running "
                                         "estimate_refund, put the deposit portion of box 1 in BOTH `interest` "
                                         "and `bank_deposit_interest` (the second is a subset of the first); "
                                         "Treasury and savings-bond interest (box 3) is not a deposit and stays "
                                         "out of bank_deposit_interest."
                                         + (" For a dual-status year the follow-up asks how much of the deposit "
                                            "interest was received before the residency starting date "
                                            "(bank_deposit_interest_nonresident_period)." if dual_asked else "")))
    # THE DUAL-STATUS YEAR'S SPLIT (JF5b.3, P-013, P-018). A deposit 1099-INT of an owner whose
    # own residency is a dual-status year (no election — under it the classification is
    # resident) is excluded only for the part received before the residency starting date,
    # so that amount is asked, once, and recorded in the entry's kind like the character.
    dual_owners = {o for o, c in owner_class.items() if c == "dual_status_candidate"}
    unsplit = [
        d for d in profile.income_documents
        if d.owner in dual_owners and _mentions_1099int(d.kind) and d.status != "not_applicable"
        and _records_deposit_interest(d.kind) and not _records_interest_period(d.kind)
    ]
    if unsplit:
        yr = str(tax_year) if tax_year is not None else "the tax year"
        spouse_only = {d.owner for d in unsplit} == {"spouse"}
        whose = "Your spouse's" if spouse_only else "Your"
        out.append(_q("income_documents.interest_period", "income_documents",
                      f"{whose} residency result is a DUAL-STATUS year for {yr}, and the document inventory records a "
                      "1099-INT of deposit interest. How much of that interest was received — paid or credited to "
                      "the account — BEFORE the residency starting date? Under the substantial presence test that "
                      f"is generally the first day of presence in {yr} (Pub 519 ch. 1), and a day as an exempt "
                      "individual (such as on an F or J visa) is not a day of presence (IRC 7701(b)(3)(D)).",
                      "In a dual-status year only the deposit interest of the nonresident part is excluded: Treas. "
                      "Reg. 1.871-13(a)(1) taxes the year \"under two different sets of rules, one relating to "
                      "resident aliens for the period of residence and the other relating to nonresident aliens for "
                      "the period of nonresidence\", and IRC 871(i)(2)(A) exempts a nonresident's deposit interest "
                      "that is not effectively connected with a US trade or business; the rest is taxed as "
                      "resident-period interest. Without the amount the estimate taxes all of it. A §6013(g)/(h) "
                      "election ends the exclusion (1.871-13 \"does not apply to alien individuals treated as "
                      "residents for the entire taxable year under section 6013 (g) or (h)\").",
                      "income_documents[].kind",
                      disambiguation="Take the amount from the account statements (0 is a valid answer) — the law "
                                     "keys on receipt, so never prorate the year's total by days. Record it in the "
                                     "1099-INT entry's kind — e.g. '1099-INT (bank deposit; $120 before the "
                                     "residency starting date)' or '1099-INT (bank deposit; none before the "
                                     "residency starting date)' — so the interview stops asking. When running "
                                     "estimate_refund, put it in `bank_deposit_interest_nonresident_period` (a "
                                     "subset of `bank_deposit_interest`"
                                     + ("; the spouse's goes in the spouse snapshot" if dual_owners != {"taxpayer"}
                                        else "") + ")."))


# ── deductions and payments (JW2a, walkthrough P1-06) ─────────────────────────
# The first end-to-end walkthrough reached ready_to_fill with identity, a filing status and one document: nothing
# asked what decides itemizing, what Form 8889 / 8606 / 8949 need beyond the document, or what was already paid.
# This part asks four questions of every filer and one follow-up per document kind in the inventory, records each
# answer in words under deductions_and_payments.<tax year>, and holds ready_to_fill until none is open.
#
# Sources read 2026-11-12/13. Instructions for Schedule A (2025), line 5a: "State and local income taxes
# withheld from your salary during 2025", "State and local estimated tax payments made during 2025, including
# any part of a prior year refund that you chose to have credited to your 2025 state or local income taxes",
# "Mandatory contributions you made to the California, New Jersey, or New York Nonoccupational Disability Benefit
# Fund; Rhode Island Temporary Disability Benefit Fund; or Washington State Supplemental Workmen's Compensation
# Fund", "Mandatory contributions to state family leave programs"; Schedule A line 3: "Multiply line 2 by 7.5%
# (0.075)". Instructions for Form 1040 (2025): line 26, "Enter any estimated federal income tax payments you made
# for 2025. Include any overpayment that you applied to your 2025 estimated tax from your 2024 return or an
# amended return"; Schedule 3 line 10, "If you got an automatic extension of time to file Form 1040, 1040-SR, or
# 1040-NR by filing Form 4868 or by making a payment, enter the amount of the payment or any amount you paid with
# Form 4868"; What if You Can't File on Time?, "An automatic 6-month extension to file doesn't extend the time to
# pay your tax". Instructions for Form 8889 (2025), Who Must File: "You, your employer, or someone else made
# contributions to your HSA"; line 1 (self-only or family HDHP) and the Line 3 Limitation Chart and Worksheet:
# "Go through this chart for each month of 2025". Instructions for Form 8606 (2025): "The term 'traditional IRA'
# includes traditional SEP IRAs and traditional SIMPLE IRAs"; line 6, "Enter the total value of all your
# traditional IRAs as of December 31, 2025, plus any outstanding rollovers". Form 1099-DIV (Rev. January 2024),
# Instructions for Recipient: "Box 5. Shows the portion of the amount in box 1a that may be eligible for the 20%
# qualified business income deduction under section 199A", "Box 7. Shows the foreign tax that you may be able to
# claim as a deduction or a credit on Form 1040 or 1040-SR". Forms 3922 and 3921: the DocSpecs in extract.py.
_DP = "deductions_and_payments"
_DP_HOW = (
    "Record the answer in words as an Answer (value + provenance), amounts as printed. 'none' and 'unknown' are "
    "answers and end the question; a blank does not."
)


def _kind_token(kind: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", kind.upper())


def _is_1099_composite(token: str) -> bool:
    """A brokerage's consolidated / composite Form 1099 statement carries the 1099-DIV and the 1099-B."""
    return "1099" in token and ("CONSOLIDATED" in token or "COMPOSITE" in token)


def _mentions_w2(kind: str) -> bool:
    """A Form W-2 entry ("W-2", "W2 (Example Systems)") — never a Form W-2G (gambling winnings)."""
    return "W2" in _kind_token(kind).replace("W2G", "")


def _mentions_ira_statement(kind: str) -> bool:
    """A Form 1099-R or a Form 5498 — never a Form 5498-SA (an HSA's) or 5498-ESA (an education account's)."""
    token = _kind_token(kind)
    return "1099R" in token or "5498" in token.replace("5498SA", "").replace("5498ESA", "")


def _mentions_1099b(kind: str) -> bool:
    token = _kind_token(kind)
    return "1099B" in token or _is_1099_composite(token)


def _mentions_1099div(kind: str) -> bool:
    token = _kind_token(kind)
    return "1099DIV" in token or _is_1099_composite(token)


def _dp_year(profile: Profile, tax_year: int | None) -> int | None:
    """The year whose deductions-and-payments answers the interview reads: the asked tax year, else the latest
    year the profile's year-keyed answers name — the state footprint's included, so a returning filer's older
    answers are never read as the year the footprint is about (None when no year is on file)."""
    if tax_year is not None:
        return tax_year
    return max((*profile.state_footprint, *profile.deductions_and_payments), default=None)


def _deductions_payments_questions(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> list[str]:
    """Ask what is still open in the deductions-and-payments part; returns the ids asked (the blockers)."""
    year = _dp_year(profile, tax_year)
    entry = profile.deductions_and_payments.get(year) if year is not None else None
    key = str(year) if year is not None else "<tax_year>"
    yr = str(year) if year is not None else "the tax year"
    prior = str(year - 1) if year is not None else "the prior year"
    kinds = [d.kind for d in profile.income_documents if d.status != "not_applicable"]
    # The W-2's "Other" box is box 14 through 2025 and box 14a from 2026 (the W-2 DocSpec in extract.py).
    box14 = "box 14a (box 14 before 2026)" if year is not None and year >= 2026 else "box 14"
    asked: list[str] = []

    def ask(field: str, prompt: str, why: str, extra: str = "") -> None:
        if entry is not None and _has(getattr(entry, field)):
            return
        out.append(_q(f"{_DP}.{field}", _DP, prompt, why, f"{_DP}.{key}.{field}",
                      disambiguation=(extra + " " if extra else "") + _DP_HOW))
        asked.append(f"{_DP}.{field}")

    # Verifier F1: which Schedule A the return uses follows the residency result. Instructions for Form 1040-NR
    # (2025): "Your Schedule A (which is called Schedule A (Form 1040-NR)) doesn't have a line for medical expense
    # deductions"; its line 1a, "state and local income taxes you paid or that were withheld from your salary during
    # 2025 on income connected with a U.S. trade or business"; Gifts to U.S. Charities, "contributions or gifts you
    # gave to U.S. organizations". A dual-status year: "You can't take the standard deduction even for the part of
    # the year you were a resident alien", and "For the period of residence, allowable deductions include all
    # deductions on Schedule A (Form 1040), including medical expenses, real property taxes, and certain interest."
    classification = _residency_classification(profile, year) if _visa_filer(profile, year) else None
    if not _visa_filer(profile, year) or classification == "resident":
        schedule = "1040"
    elif classification == "dual_status_candidate":
        schedule = "dual"
    else:   # nonresident, or a visa filer whose residency is not settled yet
        schedule = "1040nr"
    # A contribution to a state's fund is state income tax on that line 1a too: "employee payments of State income tax"
    # (Rev. Rul. 2025-4, holding 1). What of box 14 is none: compute/w2.py.
    nr_items = (f"state or local income tax beyond the state income tax withheld on a W-2 (a state disability or family "
                f"leave contribution in W-2 {box14}, local income tax, tax paid during {yr} with a state return for an earlier "
                f"year, state estimated payments made during {yr}); gifts "
                f"to U.S. charities")
    not_counted = ("A voluntary or private plan (VPDI in California) and a flat local tax (LST in Pennsylvania) are "
                   "not state income tax. New York's NYSDI and NYPFL are state income tax for certain only when the "
                   "insurer is the state's own, NYSIF.")
    priced_as_itemized = ("estimate_refund deducts nothing on this return unless itemized_deductions (the itemized "
                          "total) is given; W-2 box 17 and other_state_local_taxes are recorded, not deducted.")
    if schedule == "1040":
        ask("itemizable_items",
            f"For {yr}, did you pay any of these, and how much: state or local taxes beyond the state income tax "
            f"withheld on a W-2 (a state disability or family leave amount in W-2 {box14}, local income tax, tax paid during "
            f"{yr} with a state return for {prior} or an earlier year, state "
            f"estimated payments made during {yr} — by payment date, including a state refund from {prior} applied to "
            f"{yr} — the value-based part of a yearly vehicle licence fee); real estate tax; home mortgage interest; "
            f"gifts to charity; large medical or dental costs?",
            "These are the Schedule A items: together with the state income tax withheld (W-2 box 17) they decide "
            "whether itemizing beats the standard deduction.",
            "Pass W-2 box 17 in estimate_refund's w2s and the other state and local taxes in "
            "other_state_local_taxes: the estimate weighs them against the standard deduction. Medical costs count "
            "only over 7.5% of AGI.")
    elif schedule == "1040nr":
        ask("itemizable_items",
            f"For {yr}, did you pay any of these, and how much: {nr_items}?",
            "These are the items of Schedule A (Form 1040-NR), which is not the Schedule A of Form 1040: state and "
            "local income taxes paid or withheld during the year on income connected with a U.S. trade or "
            "business, and gifts to U.S. charities.",
            priced_as_itemized + (
                " Your residency is not settled yet: if it comes out resident for the whole year, or for part of it "
                "(a dual-status year, for the period of residence), the Schedule A (Form 1040) items count too — "
                "add real estate tax, home mortgage interest and large medical or dental costs to this answer."
                if classification is None else ""))
    else:
        ask("itemizable_items",
            f"For {yr}, did you pay any of these, and how much: {nr_items}; and, for the part of {yr} you were a "
            f"resident, the value-based part of a yearly vehicle licence fee, real estate tax, home mortgage interest "
            f"and large medical or dental costs?",
            "A dual-status year takes no standard deduction (Pub 519 ch. 6), so each allowable itemized deduction "
            "counts: for the period of residence the Schedule A (Form 1040) items, \"including medical expenses, "
            "real property taxes, and certain interest\" (Instructions for Form 1040-NR), and for the period of "
            "nonresidence the Schedule A (Form 1040-NR) items.",
            priced_as_itemized)
    ask("estimated_payments",
        f"Did you make estimated tax payments for {yr} — federal (Form 1040-ES) or state? Give each date and amount.",
        f"Federal estimated payments are payments on the return. State ones belong on the state return; for an "
        f"itemized deduction what counts is state estimated payments made during {yr} (by payment date, including "
        f"a state refund from {prior} applied to {yr}), not the year a payment is for.",
        "Federal estimated payments go in estimate_refund's estimated_payments (Form 1040's estimated tax "
        "payments line), never in federal_withholding.")
    ask("extension",
        f"Did you file an extension for {yr} (federal Form 4868, or a state extension), and did you pay anything "
        f"with it, or online marked as an extension payment?",
        "An amount paid with an extension request is a payment on the return (Schedule 3); the extension gives "
        "more time to file, not to pay.",
        "A federal amount paid with Form 4868 goes in estimate_refund's estimated_payments.")
    ask("prior_year_overpayment_applied",
        f"Was any of your {prior} refund applied to {yr} estimated tax instead of being paid out (federal or "
        f"state)?",
        "An overpayment applied from the prior return counts as an estimated payment for this year.",
        "The federal amount goes in estimate_refund's estimated_payments.")
    if any(_mentions_w2(k) for k in kinds):
        ask("w2_box14",
            f"On each W-2, what does {box14} show? Give each label and amount — for example a state disability "
            f"insurance (SDI) or paid family leave contribution.",
            "A mandatory state disability or family leave contribution is a state and local tax on Schedule A "
            "(its instructions for state and local income taxes list the funds that count) and can decide "
            f"itemizing. {not_counted}" if schedule == "1040" else
            "A mandatory state disability or family leave contribution is a state income tax on Schedule A (Form "
            f"1040-NR) too. {not_counted} Box 14 can also show amounts the state return asks about.",
            "Pass a qualifying amount in estimate_refund's other_state_local_taxes." if schedule == "1040" else "")
        ask("hsa_coverage",
            f"Does any W-2 show box 12 code W (employer contributions to a health savings account)? If so, for "
            f"which months of {yr} were you covered by a high-deductible health plan, and was the coverage "
            f"self-only or family?",
            "Code W means Form 8889, whose contribution limit depends on self-only or family coverage and on "
            "the months covered.")
    if any(_mentions_ira_statement(k) for k in kinds):
        ask("ira_basis",
            f"For your traditional, SEP and SIMPLE IRAs: do you have basis (nondeductible contributions — the "
            f"total basis on your last Form 8606), do you own any such IRA besides the one on the form, and what "
            f"was the total value of all of them on December 31, {yr}?",
            "Form 8606 figures the taxable part of a distribution or Roth conversion from the basis and the "
            "December 31 value of ALL traditional, SEP and SIMPLE IRAs, not only the account that paid.",
            "These are estimate_refund's ira_pool figures.")
    if any(_mentions_1099b(k) for k in kinds):
        ask("employer_stock_sales",
            "Is any sale on a Form 1099-B employer stock — from RSUs, an employee stock purchase plan (ESPP) or "
            "stock options? If so, which sales, and do you have Form 3922 (ESPP) or Form 3921 (incentive stock "
            "option) and the vesting or purchase records?",
            "What Form W-2 taxed as pay for the shares is part of their cost, and box 1e of the form often leaves it out: without it "
            "the same money is taxed twice. The basis of employer stock depends on facts the 1099-B may not carry (income already on the W-2, "
            "the Form 3922 / 3921 dates and prices), so it is checked before the gain is reported on Form 8949.")
    if any(_mentions_1099div(k) for k in kinds):
        ask("dividend_boxes",
            "On each Form 1099-DIV, what do box 5 (Section 199A dividends) and box 7 (foreign tax paid) show?",
            "Box 5 may be eligible for the qualified business income deduction, and box 7 is foreign tax you "
            "may be able to claim as a credit or a deduction; estimate_refund prices neither.",
            "Pass box 7 in estimate_refund's foreign_tax_paid so the roadmap names the credit.")
    return asked


def _banking_questions(profile: Profile, out: list[IntakeQuestion]) -> None:
    if profile.banking is not None:
        return
    # 'No direct deposit, thanks' is not representable (Banking requires checksum-valid
    # routing/account numbers), so this OPTIONAL question is only ever asked alongside
    # other pending questions — declining it can never loop the interview forever.
    if not out:
        return
    out.append(_q("banking.account", "banking",
                  "For a refund by direct deposit (or to pay electronically), what are your bank routing and account numbers?",
                  "Direct deposit is the fastest refund; we checksum-validate the routing number.",
                  "banking.routing_number, banking.account_number, banking.account_type",
                  disambiguation="Optional, but strongly advised for a refund: the IRS is phasing out paper refund checks "
                                 "(irs.gov/ModernPayments: the \"phase out of paper tax refund checks beginning "
                                 "Sept. 30, 2025, to the extent permitted by law\"); without an account the "
                                 "refund \"could take longer to process\" and a CP53E notice asks for one "
                                 "(IRS FS-2026-02, Q5). Paying by check still works. If you decline, just skip "
                                 "this (the interview will not insist). Read the routing number from the "
                                 "bottom-left of a check, not the deposit slip."))


def _prior_year_check_holds(profile: Profile, tax_year: int | None) -> bool:
    """True when the TAXPAYER's classification carries the CHECK THE PRIOR-YEAR RETURN judgment (JF5b)."""
    result = _facts_result(
        profile.immigration, profile.residency_facts, tax_year,
        prior_year_resident=_prior_year_resident(profile, tax_year), person=profile.identity,
        prior_year_form=_prior_year_form(profile, tax_year),
    )
    return result is not None and residency.prior_year_check(result) is not None


def _fica_status_change(profile: Profile, tax_year: int | None):
    """The first change in ``tax_year`` from an F/J/M/Q principal period to a status the exemption does not
    reach (H-1B and the like) — (from_status, to_status, start) — or None (JR1, P-046)."""
    imm = profile.immigration
    if tax_year is None or imm is None:
        return None
    return fica_status_change(imm.visa_timeline, tax_year)


def _opt_in_year(profile: Profile, tax_year: int | None) -> bool:
    """An F-1 OPT / STEM OPT / cap-gap period overlapping ``tax_year`` (sub_status, else the status text)."""
    imm = profile.immigration
    if tax_year is None or imm is None:
        return False
    return any(
        p.start.year <= tax_year and (p.end is None or p.end.year >= tax_year)
        and (p.sub_status in ("opt", "stem_opt", "cap_gap") or residency._FOLLOWS_STUDY_RE.search(p.status.lower()))
        for p in imm.visa_timeline
    )


def _fica_exemption_note(profile: Profile, notes: list[str], tax_year: int | None) -> None:
    """FICA note for F/J visa holders (IRC §3121(b)(19)) — withheld in error, or owed (JR1, P-046).

    F/J nonresident aliens generally owe NO Social Security/Medicare tax on services that carry out
    the visa's purpose, yet employers commonly withhold it anyway (W-2 boxes 4/6). The recovery path
    (employer refund, else Form 843 + Form 8316) is separate from the return and invisible unless
    someone says so — intake says so. A computed RESIDENT gets the converse instead (resident-alien
    F/J holders are FICA-liable), and an F-1 -> H-1B year is told that FICA on the H-1B part is owed,
    never "withheld in error"; hedged conditionally while residency is still open. The exemption
    follows residency and the status, not the visa label: F-2/J-2 dependants are covered.
    """
    ident = profile.identity
    if not _non_us_for_year(ident, tax_year):
        return
    imm = profile.immigration
    # An F or J principal's period (the F-2 / J-2 dependants are covered: calc.FICA_DEPENDANTS_COVERED) in the
    # year — one that ended in an earlier year leaves no F/J wages here (JR1 review, TR-10c).
    if imm is None or tax_year is None or not any(
        fica_principal_status(p.status) and p.status.strip().upper().startswith(("F", "J"))
        and p.start.year <= tax_year and (p.end is None or p.end.year >= tax_year)
        for p in imm.visa_timeline
    ):
        return
    # The election does not reach FICA (P-018): the exemption follows the day-count answer.
    classification = _classification_without_election(profile, tax_year)
    checked = classification == "resident" and _prior_year_check_holds(profile, tax_year)
    if classification == "resident" and not checked:
        # JR1 (P-046): the converse — a resident alien's F/J/M/Q wages are covered. Said where it bites: OPT /
        # STEM OPT / cap-gap employment in the year (the common case of an employer still treating it as exempt).
        if not _opt_in_year(profile, tax_year):
            return
        notes.append(
            "FICA: because your residency result is RESIDENT alien, your F/J wages (OPT / STEM OPT included) are NOT "
            "exempt from Social Security and Medicare taxes — " + _FICA_RESIDENT_CONVERSE + " " + FICA_BECOME_RESIDENT
            + " So W-2 boxes 4 and 6 are owed, not withheld in error (calc op employee_fica with residency_classification "
            "'resident')."
        )
        return
    facts = _facts_result(
        imm, profile.residency_facts, tax_year, prior_year_resident=_prior_year_resident(profile, tax_year),
        person=ident, prior_year_form=_prior_year_form(profile, tax_year),
    )
    change = _fica_status_change(profile, tax_year)
    dual_start = (
        date.fromisoformat(facts.residency_starting_date)
        if facts is not None and facts.classification == "dual_status_candidate" and facts.residency_starting_date
        else None
    )
    recovery = (
        " Recovery is separate from this return — ask the employer for a refund first; if the employer will not "
        "refund it, file Form 843 with Form 8316 (mailed separately, NOT attached to the return; IRS Pub. 519, "
        "'Refund of Taxes Withheld in Error')."
    )
    # JR1 review (TR-10c, round 2): after a change to a non-exempt status the claim covers only the F/J part.
    claim = (
        " If boxes 4/6 are nonzero, ASK THE USER: did your employer refuse or fail to refund the "
        "FICA withheld in error? If yes, the Form 843 + Form 8316 claim path applies — the claim amount is "
        + ("W-2 box 4 + box 6 (Social Security plus Medicare tax) from each affected W-2"
           if change is None else
           f"only the {change[0]}-period part of W-2 box 4 + box 6 (Social Security plus Medicare tax on wages before "
           f"{change[2].isoformat()}) from each affected W-2, never the whole of boxes 4 and 6")
        + ", Form 8316 serves as "
        "the employer-refusal statement, and file_and_pay (manifest form '843' with attached_forms "
        "['8316']) produces the claim's own mailing checklist."
    )
    election = (" The recorded §6013(g)/(h) election does not change this: " + residency.SECTION_6013_FICA
                if _choice_applies(profile, tax_year) else "")
    if dual_start is not None:
        # JR1 review (TR-7): a dual-status year is a resident period from the residency starting date — FICA on
        # wages from it is owed (the exemption "does not apply to F-1, J-1, or M-1 students who become resident
        # aliens"); only the nonresident part before it (or before an earlier change to a non-exempt status) can
        # have been withheld in error.
        cut, why = dual_start, FICA_BECOME_RESIDENT
        if change is not None and change[2] < dual_start:
            cut, why = change[2], FICA_STATUS_CHANGE
        notes.append(
            f"FICA in a DUAL-STATUS year: your residency result makes you a resident alien from "
            f"{dual_start.isoformat()} (the residency starting date), so FICA on wages for services from "
            f"{cut.isoformat()} on is OWED, not withheld in error — {why} " + _FICA_RESIDENT_CONVERSE + " Only "
            f"wages before {cut.isoformat()}, for services as an F/J exempt individual in the nonresident part of "
            f"the year, are generally EXEMPT (IRC §3121(b)(19)). Split each W-2 at {cut.isoformat()} with calc op "
            f"employee_fica (per-period wage segments): only the part of boxes 4 and 6 on wages before that date "
            f"can have been withheld in error — never claim the whole of boxes 4 and 6." + recovery
            + " A claim covers only that nonresident-period part (Form 843 with Form 8316)." + election
        )
        return
    definitive_nr = classification == "nonresident" and facts is not None and facts.definitive
    lead = ("If the CHECK THE PRIOR-YEAR RETURN note's reading (b) holds (the prior-year return was on the wrong "
            "form), the F/J part of the year is a nonresident period, and your wages there as an F/J exempt "
            "individual are "
            if checked else
            "Because your residency result is nonresident alien, your wages as an F/J exempt individual are "
            if definitive_nr else
            "If your residency result is nonresident alien, your wages as an F/J exempt individual are ")
    if change is not None:
        boxes = (
            f"Check W-2 boxes 4 and 6 for the {change[0]} part only: FICA on wages for services after your change to "
            f"{change[1]} on {change[2].isoformat()} is OWED, not withheld in error — {FICA_STATUS_CHANGE} Split each "
            f"W-2 at that date with calc op employee_fica (per-period wage segments); only the {change[0]}-period part "
            f"of boxes 4 and 6 can have been withheld in error."
        )
    elif definitive_nr:
        boxes = "Check W-2 boxes 4 and 6: nonzero amounts there were likely withheld in error."
    else:
        boxes = ""
    if not definitive_nr:
        # JR1 review (TR-7): residency is not settled — no "withheld in error" until it is.
        boxes += (
            (" " if boxes else "") + "Your residency for the year is NOT SETTLED yet, so do not treat W-2 boxes 4 and "
            "6 as withheld in error or claim them back until it is: FICA is OWED on wages for any part of the year "
            "you are a resident alien — " + FICA_BECOME_RESIDENT + " " + _FICA_RESIDENT_CONVERSE + " Settle the "
            "residency questions first; only wages for a nonresident period as an F/J exempt individual can have "
            "been withheld in error."
        )
        notes.append(lead + "generally EXEMPT from Social Security and Medicare (FICA) taxes (IRC §3121(b)(19)). "
                     + boxes + recovery + election)
        return
    notes.append(
        lead + "generally EXEMPT from Social Security and Medicare (FICA) taxes (IRC §3121(b)(19)). " + boxes
        + recovery + claim + election
    )


def _foreign_account_note(profile: Profile, notes: list[str], tax_year: int | None) -> None:
    """Once a foreign account IS declared, say what has to happen about it.

    The intake question above only makes the fact impossible to skip; this turns
    a YES into the two filings, their thresholds, their deadlines and the one
    thing filers get wrong about each. Fires only when an inventory entry records
    a foreign account in a status other than 'not_applicable' — a recorded NO
    stays silent.
    """
    declared = [d for d in profile.income_documents
                if _mentions_foreign_account(d.kind) and d.status != "not_applicable"]
    if not declared:
        return
    yr = str(tax_year) if tax_year is not None else "the tax year"
    nxt = str(tax_year + 1) if tax_year is not None else "the following year"
    notes.append(
        f"A foreign financial account is recorded for {yr} ({', '.join(sorted({d.kind for d in declared}))}). "
        f"TWO SEPARATE REPORTS may be required and NEITHER substitutes for the other — 'The Form 8938 "
        f"filing requirement does not replace or otherwise affect a taxpayer's obligation to file "
        f"FinCEN Form 114' (IRS, Comparison of Form 8938 and FBAR requirements). Run calc op "
        f"foreign_asset_reporting (year, filing_status, us_person, lives_abroad, the year-end and "
        f"maximum specified-asset values, and the aggregate maximum ACCOUNT value) for the cited "
        f"verdict on both; it returns required=None plus a must_ask question rather than guessing. "
        f"(1) FBAR / FinCEN Form 114: required once the AGGREGATE maximum value of ALL foreign "
        f"financial accounts exceeds $10,000 at ANY TIME in the CALENDAR year — not per account, not "
        f"at year end, and filing status does not change it. It is filed with FinCEN, E-FILE ONLY "
        f"through the BSA E-Filing System, and is NOT part of the tax return envelope ('You don't "
        f"file the FBAR with your federal tax return'); a PRINTED Form 114 is not accepted, so use "
        f"hand_fill_worksheet('fincen114', {tax_year if tax_year is not None else '<year>'}, "
        f"'federal') to gather the values and then key them in. Due April 15 {nxt} with an AUTOMATIC "
        f"extension to October 15 that needs no request (P.L. 114-41 sec. 2006(b)(11)). "
        f"(2) Form 8938: attaches to the return (formpacks/federal/<year>/f8938) when specified "
        f"foreign financial assets exceed $50,000 on the last day OR $75,000 at any time — $100,000 "
        f"/ $150,000 married filing JOINTLY, 4x those figures only for an IRC 911(d)(1) qualified "
        f"individual abroad. A QUALIFYING SURVIVING SPOUSE takes the $50,000/$75,000 amounts, not the "
        f"joint ones. Both duties exist even if the account earned nothing and no tax is owed "
        f"(Treas. Reg. 1.6038D-2(a)(8)). Authority: get_sources('FBAR')."
    )


def _is_planning_year(tax_year: int) -> bool:
    """True when the year's federal pack is provisional (planning-only) — the only
    case the safe-harbor figures are worth an interview question."""
    from taxfill_core.knowledge import provisional_marker

    return provisional_marker("federal", tax_year) is not None


def _retirement_questions(profile: Profile, out: list[IntakeQuestion], notes: list[str], tax_year: int | None) -> None:
    """The Roth/pre-tax deferral split (N-11) — asked for a PLANNING year only.

    For a closed year the split is already on the W-2 (box 12 codes D/AA, W), so
    re-asking would collect a worse copy of a document fact. For a planning year
    it is an ELECTION still open, the fact agents kept carrying in their heads
    ("this portion is Roth and the rest is pre-tax"), and the input every H8 op
    (contribution_limits / ira_contribution_eligibility / marginal_dollar_savings
    / magi_ladder) needs a persisted home for."""
    if tax_year is None or not _is_planning_year(tax_year):
        return
    entry = profile.retirement_contributions.get(tax_year)
    if entry is None:
        out.append(_q("retirement.deferral_split", "retirement",
                      f"For {tax_year}: what are you putting into retirement/health accounts, split by "
                      f"TAX CHARACTER — pre-tax 401(k) vs Roth 401(k), traditional vs Roth IRA, HSA?",
                      "Pre-tax dollars lower this year's box 1 wages; Roth dollars do not — the split moves "
                      "every MAGI test differently, and a budget that ignores it prices the wrong year.",
                      ", ".join(f"retirement_contributions.{tax_year}.{f}" for f in (
                          "pretax_401k", "roth_401k", "traditional_ira", "roth_ira", "hsa")),
                      disambiguation="Amounts per year, not per paycheck; $0 is an answer (an empty section "
                                     "means 'not asked'). Pre-tax + Roth 401(k) SHARE one 402(g) limit — check "
                                     "calc op contribution_limits for the year's caps, and run "
                                     "ira_contribution_eligibility BEFORE recording any Roth IRA amount: an "
                                     "ineligible contribution accrues a 6%-per-year excise until withdrawn."))
        return
    roth_ira = entry.roth_ira
    if roth_ira is not None and roth_ira.value and roth_ira.value > 0:
        notes.append(
            f"A {tax_year} Roth IRA contribution is recorded (${roth_ira.value:,}): confirm eligibility with "
            f"calc op ira_contribution_eligibility (MAGI phase-out, tested at YEAR-END filing status) — an "
            f"ineligible contribution accrues a 6%-per-year excise tax until corrected, and the same MAGI can "
            f"be excess under one filing status and compliant under another (the joint phase-out range is far "
            f"higher than the single or married-filing-separately one). The fix, by the return's due date "
            f"including extensions, is a withdrawal with its net income (IRC 408(d)(4)) or a recharacterization to a "
            f"traditional IRA (calc op ira_recharacterization)."
        )


def _prior_filings_questions(profile: Profile, out: list[IntakeQuestion], tax_year: int | None = None) -> None:
    # A PriorFilings holding only the prior-year return form (JF5b) has not answered the history.
    if profile.prior_filings is None or profile.prior_filings.filed_years is None:
        out.append(_q("prior_filings.history", "prior_filings",
                      "Which prior years have you filed, and are any years late or unfiled?",
                      "Late filings affect penalties and the 3-year refund statute of limitations.",
                      "prior_filings.filed_years, prior_filings.late_filing_context"))
        return
    # A mid-year PLANNING session cannot answer "am I withholding enough?"
    # without the prior return's AGI and total tax (the IRC 6654 safe harbor —
    # calc op estimated_tax_safe_harbor). Gated on the interview being FOR a
    # planning year (a provisional pack): for a closed-year filing interview
    # these figures are noise, and an ungated version broke the interview-
    # terminates invariant for the modal filer. Only asked once a filed prior
    # year exists to read them from; the fields default None so old profiles load.
    if tax_year is None or not _is_planning_year(tax_year):
        return
    pf = profile.prior_filings
    has_filed_prior = pf.filed_years is not None and bool(pf.filed_years.value)
    if has_filed_prior and (pf.prior_year_agi is None or pf.prior_year_total_tax is None):
        out.append(_q("prior_filings.safe_harbor_figures", "prior_filings",
                      f"From your most recent filed return: what were the AGI (Form 1040 line "
                      f"{form_line(tax_year - 1, 'f1040.agi')}) and the total tax (line "
                      f"{form_line(tax_year - 1, 'f1040.total_tax')})?",
                      "They set your estimated-tax safe harbor — withholding at least 100%/110% of last "
                      "year's tax avoids an underpayment penalty even if this year's income jumps.",
                      "prior_filings.prior_year_agi, prior_filings.prior_year_total_tax",
                      disambiguation=f"Read both straight off the {tax_year - 1} Form 1040: line "
                                     f"{form_line(tax_year - 1, 'f1040.agi')} (adjusted gross income) and line "
                                     f"{form_line(tax_year - 1, 'f1040.total_tax')} (total tax). The 110% tier applies when "
                                     "that AGI was over $150,000 ($75,000 if filing separately this "
                                     "year). Skip if the prior year is still unfiled."))


def _visa_filer(profile: Profile, tax_year: int | None = None) -> bool:
    """identity.us_person answered False — or True with a green card that started after ``tax_year`` (JR1 review,
    TR-2: not a U.S. person in that year) — or unanswered with a visa timeline on file."""
    ident = profile.identity
    if ident is not None and _has(ident.us_person):
        return _non_us_for_year(ident, tax_year)
    imm = profile.immigration
    return imm is not None and bool(imm.visa_timeline)


def _prior_return_form_question(profile: Profile, out: list[IntakeQuestion], tax_year: int | None) -> None:
    """Which return the TAXPAYER filed for tax_year - 1 — the prior-year residency fact (JF5b).

    Asked of a visa filer (us_person False, or unanswered with a visa timeline) for the
    ONE year the residency rules read: Treas. Reg. 301.7701(b)-4(e)(1) makes someone
    "who was a United States resident during any part of the preceding calendar year"
    and is a resident in the current year a resident "at the beginning of the current
    year", and IRC 7701(b)(2)(A)(i)'s partial-year rule reaches only an alien who "was
    not a resident of the United States at any time during the preceding calendar year".
    Stops once answered.
    """
    if tax_year is None or not _visa_filer(profile, tax_year):
        return
    prior = tax_year - 1
    pf = profile.prior_filings
    if pf is not None and residency.prior_year_return_form(pf.return_forms, tax_year) is not None:
        return
    # JF5b.2: on a dual-status answer the prior year decides the estimate's range too — a
    # resident prior year removes the split; a Form 1040-NR confirms it (no standard deduction).
    dual = _residency_classification(profile, tax_year) == "dual_status_candidate"
    before_open = dual and not residency_profile.settled_nonresident(
        profile.immigration, profile.residency_facts, prior, person=profile.identity)[0]
    out.append(_q("prior_filings.return_form", "prior_filings",
                  f"Which federal return did you file for {prior}?",
                  f"If you were a U.S. resident during any part of {prior} and are a resident for any part of "
                  f"{tax_year}, your {tax_year} residency runs from January 1 — no arrival split (Treas. "
                  f"Reg. 301.7701(b)-4(e)(1)). If the {tax_year} answer comes out nonresident, it is checked against "
                  f"{prior} instead of trusted, since the facts may be incomplete. Only {prior}'s return matters for "
                  f"this."
                  + (f" Your {tax_year} result is a DUAL-STATUS year, which takes no standard deduction (Pub 519 ch. "
                     f"6: \"You cannot use the standard deduction allowed on Form 1040 or 1040-SR.\") and no earned "
                     f"income or education credit; the estimate prices that"
                     + (f" and brackets the full-year-resident figure, which a resident {prior} would make the "
                        f"answer — a {prior} Form 1040-NR rules that route out" if before_open else
                        f"; your recorded days rule out the full-year-resident figure a resident {prior} would give")
                     # JF1b.2: the election is a married couple's choice — named only on a marriage.
                     + (" (a married filer keeps the §6013(g)/(h) election's)"
                        if _married_for_year(profile, tax_year) or _confirmed_status(profile) in _MARRIED_STATUSES
                        or _marital(profile) is None else "")
                     + "." if dual else ""),
                  f"prior_filings.return_forms.{prior}",
                  disambiguation=f"Pick one for {prior}: '1040' — a regular Form 1040 (or 1040-SR) as a resident "
                                 f"for the whole year; '1040-NR' — Form 1040-NR, as a nonresident; 'dual_status' — "
                                 f"a split-year (dual-status) return: a Form 1040 with a Form 1040-NR attached as a "
                                 f"statement, or the reverse, for a year you were a resident for only part of it; "
                                 f"'1040_with_6013_election' — a JOINT Form 1040 with your spouse under the election "
                                 f"to treat a nonresident spouse as a U.S. resident (the signed election statement is "
                                 f"attached only to the FIRST year's return; a later year of an election still in "
                                 f"effect counts here too); 'not_filed' — no federal return for {prior}. The form is "
                                 f"evidence, not the test: if it may have been the wrong one, tell your agent — the "
                                 f"visa timeline and day counts decide."))


def _prior_year_residency_note(profile: Profile, notes: list[str], tax_year: int | None) -> None:
    """Say when the TAXPAYER's recorded prior-year return does not settle residency (JF5b):
    a CONTRADICTION (a prior-year resident whose facts fail the substantial presence test),
    or a prior-year joint Form 1040 under the §6013(g)/(h) election (not read as residency)."""
    if tax_year is None:
        return
    pf = profile.prior_filings
    form = residency.prior_year_return_form(pf.return_forms if pf is not None else None, tax_year)
    taken = _earlier_choice_taken(profile, tax_year)
    if taken is not None:
        notes.append(residency.earlier_election_goes_on(tax_year, taken))
        return
    if form == "1040_with_6013_election":
        notes.append(residency.prior_year_election_reason(tax_year))
        # JF5b part 3b: the election that return rests on may continue — ask, never apply it
        # from the prior-year return alone (the estimator's assumption, word for word).
        if _continuing_election_open(profile, tax_year) and (
            _married_for_year(profile, tax_year) or _marital(profile) is None
        ) and not _election_unavailable(profile, tax_year):   # suspended this year: the SUSPENDED note says so
            # The estimator's wording: a confirmed joint status of a nonresident or dual-status taxpayer is
            # read as the election continuing (JF5a); a citizen's confirmed joint figure is valid only by it.
            own = _classification_without_election(profile, tax_year)
            if _confirmed_status(profile) == "married_filing_jointly" and own in ("nonresident", "dual_status_candidate"):
                notes.append(residency.prior_year_election_read_as_continuing(tax_year))
            elif _confirmed_status(profile) == "married_filing_jointly" and _spouse_classification(
                    profile, tax_year, honor_election=False) == "nonresident":
                notes.append(residency.prior_year_election_read_as_continuing(tax_year, confirmed_joint_candidate=True))
            else:
                notes.append(residency.prior_year_election_continues(tax_year))
        return
    if form == "not_filed":
        # JR1 review, round 2 (TR-9): no return for a prior year whose own First-Year Choice was open — the choice
        # was not made, and the reason says what would change that.
        result = _facts_result(
            profile.immigration, profile.residency_facts, tax_year,
            prior_year_resident=_prior_year_resident(profile, tax_year), person=profile.identity,
            prior_year_form=form,
        )
        reason = residency.prior_year_choice_reason(result) if result is not None else None
        if reason is not None:
            notes.append(reason)
        return
    if form is None or residency.PRIOR_RETURN_RESIDENT.get(form) is not True:
        return
    result = _facts_result(profile.immigration, profile.residency_facts, tax_year, prior_year_resident=True,
                           person=profile.identity)
    if result is None:
        return
    reason = residency.prior_year_contradiction(result) or residency.prior_year_check(result)
    if reason is not None:
        notes.append(reason)


# ── required-document derivation ──────────────────────────────────────────────


# JF1b.3: the passport's "why" follows the residency CLASSIFICATION, never us_person alone —
# a visa holder who meets the substantial presence test files as a resident.
_PASSPORT_WHY: dict[str | None, str] = {
    "nonresident": "Identity for a nonresident return.",
    "dual_status_candidate": (
        "Identity for a dual-status (split-year) return — a nonresident for part of the year and a resident for "
        "the rest."
    ),
    "resident": "Identity; the visa history and travel days document your resident-alien answer.",
    None: "Identity; your visa history and travel days decide whether you file as a resident or a nonresident.",
}


def _required_documents(profile: Profile, tax_year: int | None = None) -> list[RequiredDocument]:
    docs: list[RequiredDocument] = []
    ident = profile.identity
    visa_filer = _non_us_for_year(ident, tax_year)
    if visa_filer:
        classification = _residency_classification(profile, tax_year)
        docs.append(RequiredDocument(
            kind="passport_id_page", why=_PASSPORT_WHY.get(classification, _PASSPORT_WHY[None])))
        docs.append(RequiredDocument(kind="visa", why="Confirms immigration status and dates."))
        docs.append(RequiredDocument(kind="I-94", why="Travel history; the Substantial Presence Test counts these days."))
        statuses = " ".join(p.status.upper() for p in (profile.immigration.visa_timeline if profile.immigration else []))
        if "F-1" in statuses or "F1" in statuses:
            docs.append(RequiredDocument(kind="I-20", why="F-1 student status document."))
        if "J-1" in statuses or "J1" in statuses:
            docs.append(RequiredDocument(kind="DS-2019", why="J-1 exchange-visitor status document."))

    # M3-DOC-4: an NRA student (non-US-person with an F-1 period) who has not yet
    # declared any income documents gets the two income docs the spec's NRA-student
    # example names seeded as honest gaps (status='missing' is a gap marker, NOT
    # invented data — it says "we still need this", never asserts a value).
    if visa_filer and _has_f1_period(profile) and not profile.income_documents:
        docs.append(RequiredDocument(kind="W-2", why="Reports wages from on-campus / OPT work that must appear on the return.", status="missing"))
        docs.append(RequiredDocument(kind="1098-T", why="Tuition statement; supports education-related entries for a student.", status="missing"))

    # Reflect the user's declared income-document inventory and its status.
    for d in profile.income_documents:
        docs.append(RequiredDocument(kind=d.kind, why="Reports income that must appear on the return.", status=d.status))
    return docs


def _ready_to_fill(profile: Profile) -> bool:
    """Minimum facts to begin a draft: identity core + a chosen filing status + some income picture."""
    ident = profile.identity
    if ident is None or not (_has(ident.name) and _has(ident.tax_id) and _has(ident.mailing_address) and _has(ident.us_person)):
        return False
    hh = profile.household
    if hh is None or not _has(hh.filing_status):
        return False
    have_income = any(d.status == "have" for d in profile.income_documents)
    return have_income


# JR1 (P-043): readiness never rests on an assumed residency. A visa filer — or a green-card holder with visa
# history — whose residency is not settled is blocked. P-045 audit (2026-12-21): a dual-status year is no longer one
# dead end — inside calc op dual_status_return's bounds (dual_status.SCOPE) it routes to that op and holds readiness
# only until the op's inputs are recorded (residency.dual_status_return); outside them it is refused with the bound
# that failed (residency.dual_status_unsupported).
RESIDENCY_UNDETERMINED = "residency.undetermined"
RESIDENCY_DUAL_STATUS_UNSUPPORTED = "residency.dual_status_unsupported"
RESIDENCY_DUAL_STATUS_RETURN = "residency.dual_status_return"


def _dual_status_scope(profile: Profile, year: int, result) -> dual_status.ScopeCheck:
    """calc op dual_status_return's bounds against the taxpayer's recorded facts (dual_status.profile_scope), read with
    the residency engine's ``result`` for the year — whose starting date says whether a green card in the year settles
    the change date (review fix, 2026-12-21: only when that date IS identity.lpr_start)."""
    return dual_status.profile_scope(profile, year, residency=result)


def _dual_status_basis(profile: Profile, year: int, result) -> str:
    """residency_basis for calc op dual_status_return: 'green_card' when the residency starting date is the green
    card's start, else 'substantial_presence_test' (the engine's two arrival bases)."""
    ident = profile.identity
    lpr = ident.lpr_start.value if ident is not None and _has(ident.lpr_start) else None
    if lpr is not None and result.residency_starting_date == lpr.isoformat():
        return "green_card"
    return "substantial_presence_test"


def _residency_view(profile: Profile, year: int | None):
    """(applies, result): whether the residency gate applies to this filer for ``year`` — a visa filer, a
    green-card holder whose card started after the year or inside it, or a declared U.S. person with a visa
    timeline (residency_profile.gate_applies, the estimator's rule) — and the taxpayer's classify result on the
    recorded facts (None when not computable)."""
    applies = residency_profile.gate_applies(profile, year)
    if not applies or year is None:
        return applies, None
    return applies, _facts_result(
        profile.immigration, profile.residency_facts, year, prior_year_resident=_prior_year_resident(profile, year),
        person=profile.identity, prior_year_form=_prior_year_form(profile, year),
    )


def _residency_blockers(profile: Profile, tax_year: int | None) -> list[str]:
    """JR1 (P-043): the residency ids that keep ready_to_fill false — 'residency.undetermined' (no timeline or
    days, facts classify rejects, or an answer that is not definitive), and for a dual-status year (P-045 audit)
    'residency.dual_status_unsupported' (a bound of calc op dual_status_return fails: refused) or
    'residency.dual_status_return' (inside the bounds, an input the op needs is not recorded yet). The §6013(g)/(h)
    election in effect makes the year a full resident year (no dual-status rules), so it clears them all. JR1 review (TR-6): classify itself
    settles a recount once the counts come from I-94 history (documented_days), so ready here is definitive in
    the estimate too."""
    year = _dp_year(profile, tax_year)
    applies, result = _residency_view(profile, year)
    if not applies or (year is not None and _choice_applies(profile, year)):
        return []
    if result is None:
        return [RESIDENCY_UNDETERMINED]
    out: list[str] = []
    if not result.definitive:
        out.append(RESIDENCY_UNDETERMINED)
    if result.classification == "dual_status_candidate":
        scope = _dual_status_scope(profile, year, result)
        if not scope.in_scope:
            out.append(RESIDENCY_DUAL_STATUS_UNSUPPORTED)
        elif scope.pending:
            out.append(RESIDENCY_DUAL_STATUS_RETURN)
    return out


def _days_question(years: list[int]) -> IntakeQuestion:
    year_list = ", ".join(str(y) for y in years)
    return _q("residency.days_in_us", "residency",
              f"How many days were you physically present in the U.S. in each of these years: {year_list}? (One "
              f"count per year; answer 0 for a year spent entirely outside the U.S.)",
              "The Substantial Presence Test weighs THREE years — all of the tax year's days plus 1/3 of the first "
              "preceding year's and 1/6 of the second's — and every F/J/M/Q year needs a count too. A year left "
              "unanswered is treated as 0 days, which can misclassify a resident as nonresident.",
              "residency_facts.days_in_us",
              disambiguation="Give a count for EVERY listed year — 0 is a valid answer for a year spent entirely "
                             "outside the U.S. If you can share your I-94 travel history we compute the days for "
                             "you; exact dates beat a guess.")


def _asked_years(question: IntakeQuestion) -> list[int]:
    """The years a 'residency.days_in_us' question lists (its prompt names them)."""
    head = question.prompt.split(":", 1)[1] if ":" in question.prompt else ""
    return [int(t) for t in re.findall(r"\b(?:19|20)\d{2}\b", head.split("?", 1)[0])]


# Questions that can clear a residency.* blocker (TR-3): the next_questions list never leaves one without them.
_RESIDENCY_CLEARING_SECTIONS = ("immigration", "residency")
_RESIDENCY_CLEARING_IDS = ("identity.us_person", "identity.lpr_start", "prior_filings.return_form",
                           "household.section_6013_election")
# JR1 review, round 2 (TR-3): residency-section questions whose answers classify never reads — they cannot settle a
# residency.* blocker, so they never count as the question that clears it.
_RESIDENCY_NON_SETTLING_IDS = ("residency.home_country_address", RESIDENCY_DUAL_STATUS_RETURN)
# classify's open-question ids that intake asks under another id.
_OPEN_QUESTION_ASKED_AS = {"immigration.lpr_start": "identity.lpr_start"}


def _settles_residency(question: IntakeQuestion) -> bool:
    """A question whose answer classify (or the residency gate) reads — one that can clear a residency.* blocker."""
    if question.id in _RESIDENCY_NON_SETTLING_IDS:
        return False
    return question.section in _RESIDENCY_CLEARING_SECTIONS or question.id in _RESIDENCY_CLEARING_IDS


def _open_question_asked(out: list[IntakeQuestion], qid: str) -> bool:
    """Whether next_questions asks classify's open question ``qid`` (a day count through the days question or the
    recount; a green-card date as identity.lpr_start)."""
    if qid.startswith("residency.days_in_us.") and qid.rsplit(".", 1)[1].isdigit():
        y = int(qid.rsplit(".", 1)[1])
        return any(q.id == "residency.days_in_us.recount" or (q.id == "residency.days_in_us" and y in _asked_years(q))
                   for q in out)
    return any(q.id == _OPEN_QUESTION_ASKED_AS.get(qid, qid) for q in out)


def _residency_follow_ups(profile: Profile, out: list[IntakeQuestion], notes: list[str], tax_year: int | None) -> None:
    """JR1 (P-043): the questions classify's ``open_questions`` name, asked where no other question asks them,
    and a note when the year is dual-status (P-045 audit: routed to calc op dual_status_return inside its bounds,
    refused with the failed bound outside them) or a First-Year Choice is open (a decision, never made for the user).
    JR1 review (TR-3): a day
    count classify needs that is MISSING is asked too (not only a recount of a stated one), a green-card holder
    with no visa timeline is asked for it, and while a residency.* blocker holds the questions always include one
    that can clear it (or, for a settled dual-status year, the hand-off)."""
    year = _dp_year(profile, tax_year)
    applies, result = _residency_view(profile, year)
    if not applies or year is None:
        return
    asked = {q.id for q in out}
    rf = profile.residency_facts
    ident = profile.identity
    imm = profile.immigration
    key = str(year)
    lpr_start = ident.lpr_start.value if ident is not None and _has(ident.lpr_start) else None
    no_timeline = imm is None or not imm.visa_timeline
    missing_years: list[int] = []
    for qid in result.open_questions if result is not None else []:
        if qid == "immigration.visa_timeline" and qid not in asked:
            asked.add(qid)
            if no_timeline and lpr_start is not None:
                out.append(_q("immigration.visa_timeline", "immigration",
                              f"Your green card started {lpr_start.isoformat()}. Walk your U.S. immigration timeline "
                              f"BEFORE it, segment by segment — each status you held (F-1, H-1B, B-2 ...) with its "
                              f"exact dates — or, if you first came to the U.S. on an immigrant visa, the date you "
                              f"entered. Answer 'none' only if you were never in the U.S. before.",
                              f"If you were a U.S. resident during any part of {year - 1}, {year} is a resident year "
                              f"from January 1; if not, {year} is a dual-status year — a nonresident before the green "
                              f"card started (Pub 519 (2025) p. 10, Residency during the preceding year and Residency "
                              f"starting date under green card test). The status before the card decides it.",
                              "immigration.visa_timeline"))
            else:
                out.append(_q("immigration.visa_timeline", "immigration",
                              f"Your visa timeline looks INCOMPLETE for {year}: add every period from your FIRST U.S. "
                              f"entry — status and exact dates, including the study before any OPT period and any "
                              f"earlier visit — and the days you were present in each year it covers.",
                              "Earlier U.S. time can use up exempt-individual years (a student is exempt for any part "
                              "of at most 5 calendar years) and add substantial-presence days, so the residency answer "
                              "is not settled without it.",
                              "immigration.visa_timeline"))
        elif qid == "immigration.lpr_start" and "identity.lpr_start" not in asked:
            asked.add("identity.lpr_start")
            out.append(_q("identity.lpr_start", "identity",
                          "On what date did your green card start (the 'Resident Since' date on the card)? If you are "
                          "a U.S. citizen by birth, say so instead.",
                          f"A green card that started during {year}, with no earlier U.S. residency, can make {year} a "
                          f"dual-status year (Pub 519 (2025) p. 10: the residency starting date is the first day present "
                          f"as a lawful permanent resident, or the substantial presence test's starting date if earlier).",
                          "identity.lpr_start"))
        elif qid == "residency.first_day_present" and qid not in asked:
            asked.add(qid)
            out.append(_q("residency.first_day_present", "residency",
                          f"What was the FIRST day you were physically in the U.S. in {year}? (From your I-94 travel "
                          f"history.)",
                          f"You meet the substantial presence test for {year} after a year that was not (or may not "
                          f"have been) a resident year, so residency starts on your first day present in {year} (Pub "
                          f"519 (2025) pp. 9-10); after January 1, {year} is a dual-status year.",
                          f"residency_facts.first_day_present.{key}"))
        elif qid == "prior_filings.return_form":
            prior = year - 1
            pf = profile.prior_filings
            recorded = residency.prior_year_return_form(pf.return_forms if pf is not None else None, year)
            check = residency.prior_year_check(result) is not None
            if recorded is not None and not check:
                # JR1 review, round 2: an answered prior-year question never comes back unchanged — classify reads
                # the recorded form (a defined outcome for every value); what is still open is asked on its own.
                continue
            choice = recorded is None and residency.prior_year_choice_open(result)
            if qid in asked and not choice:
                continue
            existing = next((q for q in out if q.id == qid), None)
            if existing is not None:
                out.remove(existing)
            asked.add(qid)
            if check and residency.PRIOR_RETURN_RESIDENT.get(recorded or "") is False:
                # JR1 review, round 3: the mirror CHECK — a nonresident's return recorded for a year the timeline
                # and day counts make a resident (or dual-status) year; the corrections run the other way.
                prompt = (
                    f"Your {prior} return is recorded as '{recorded}', but your visa timeline and day counts make "
                    f"{prior} a resident (or dual-status) year, which a nonresident's return cannot rest on (see the "
                    f"CHECK THE PRIOR-YEAR RETURN note). Which is wrong: the return recorded for {prior}, or the facts "
                    f"(day counts overstated, or an F/J/M/Q period that made those days exempt left out)? Correct the "
                    f"one that is wrong; if the facts are right, the {prior} return may need Form 1040-X."
                )
            elif check:
                prompt = (
                    f"Your {prior} return is recorded as '{recorded}', but your visa timeline and day counts make "
                    f"{prior} a year a resident's return cannot rest on (see the CHECK THE PRIOR-YEAR RETURN note). "
                    f"Which is wrong: the return recorded for {prior}, or the facts (days in the U.S., an earlier F/J "
                    f"period, or exempt years past the student limit, left out)? Correct the one that is wrong."
                )
            elif choice:
                # JR1 review, round 2 (TR-9): the prior year's own First-Year Choice was open — the question is
                # whether the return filed for it made that choice (Pub 519, First-Year Choice).
                prompt = (
                    f"Which federal return did you file for {prior}, and did it make the First-Year Choice? On your "
                    f"recorded facts {prior} was a nonresident year under the substantial presence test, but you could "
                    f"choose to be treated as a U.S. resident for part of it (Pub 519 ({prior}), First-Year Choice) — "
                    f"a choice made only on a dual-status {prior} return with the choice statement attached to Form "
                    f"1040."
                )
            else:
                prompt = f"Which federal return did you file for {prior}?"
            out.append(_q("prior_filings.return_form", "prior_filings", prompt,
                          (f"If your {prior} return made the First-Year Choice, you were a U.S. resident for part of "
                           f"{prior}, so {year} is a resident year from January 1 (Pub 519 (2025) p. 10, Residency "
                           f"during the preceding year); if it did not, {year}'s residency starts on your residency "
                           f"starting date and {year} is a dual-status year." if choice else
                           f"If you were a U.S. resident during any part of {prior}, {year} is a resident year from "
                           f"January 1; if not, residency starts on the residency starting date and {year} can be a "
                           f"dual-status year (Pub 519 (2025) pp. 9-10)."),
                          f"prior_filings.return_forms.{prior}",
                          disambiguation=(
                              f"Pick one for {prior}: 'dual_status' — a dual-status return that made the First-Year "
                              f"Choice (Pub 519: \"You must attach a statement to Form 1040 or 1040-SR to make the "
                              f"first-year choice for {prior}\"); '1040' — a Form 1040 as a resident (on these facts "
                              f"only that choice supports it); '1040-NR' — a nonresident's return (no choice made); "
                              f"'1040_with_6013_election' — a joint Form 1040 with your spouse under the §6013(g)/(h) "
                              f"election; 'not_filed' — no {prior} return (no choice made: \"If you do not follow the "
                              f"procedures discussed here for making the first-year choice, you will be treated as a "
                              f"nonresident alien for all of {prior}\"). The form is evidence, not the test: if the "
                              f"{prior} return was on the wrong form, record the form you filed AND tell your agent — "
                              f"it may need Form 1040-X."
                              if choice else
                              f"Pick one for {prior}: '1040', '1040-NR', 'dual_status', '1040_with_6013_election' or "
                              f"'not_filed'. The form is evidence, not the test: the visa timeline and day counts "
                              f"decide, so if the {prior} return was on the wrong form, record the form you filed AND "
                              f"tell your agent — it may need Form 1040-X.")))
        elif qid.startswith("residency.days_in_us."):
            y = int(qid.rsplit(".", 1)[1])
            answer = rf.days_in_us.get(y) if rf is not None else None
            if answer is None or answer.value is None:
                missing_years.append(y)
            elif answer.provenance.kind == "user_stated" and "residency.days_in_us.recount" not in asked:
                out.append(_q("residency.days_in_us.recount", "residency",
                              f"Recount your days in the U.S. in {y} from your I-94 travel history and record the count "
                              f"with the I-94 as its source (provenance 'document').",
                              "The answer is within a recount of the substantial presence test's 183-day line, so a "
                              "remembered count is not enough to settle it.",
                              "residency_facts.days_in_us"))
                asked.add("residency.days_in_us.recount")
    if missing_years:
        # TR-3: a count classify needs and the profile lacks — merged into the one days question.
        existing = next((q for q in out if q.id == "residency.days_in_us"), None)
        years = sorted(set(missing_years) | set(_asked_years(existing) if existing is not None else []))
        if existing is not None:
            out.remove(existing)
        out.append(_days_question(years))
        asked.add("residency.days_in_us")
    blocked = _residency_blockers(profile, tax_year)
    problem = residency_profile.classify_problem(
        imm, rf, year, person=ident, prior_year_resident=_prior_year_resident(profile, year),
        prior_year_return_form=_prior_year_form(profile, year),
    ) if result is None and RESIDENCY_UNDETERMINED in blocked else None
    missing_count = re.search(r"days_by_year has no entry for ((?:19|20)\d{2})", problem) if problem else None
    if missing_count is not None:
        # TR-3: classify cannot run without a count it names (an F/J/M/Q year) — asked, merged into the one days
        # question.
        existing = next((q for q in out if q.id == "residency.days_in_us"), None)
        years = sorted({int(missing_count.group(1))} | set(_asked_years(existing) if existing is not None else []))
        if existing is not None:
            out.remove(existing)
        out.append(_days_question(years))
    clearing = any(_settles_residency(q) for q in out)
    rejected = problem is not None and missing_count is None and problem not in residency_profile.NOT_RECORDED
    # JR1 review, round 2 (TR-3): a non-definitive answer is cleared only by asking what classify left open — not by
    # any residency-section question (the home-country address settles nothing).
    unasked = (
        result is not None and not result.definitive
        and not any(_open_question_asked(out, q) for q in result.open_questions if q != "immigration.first_us_entry")
    )
    if RESIDENCY_UNDETERMINED in blocked and (rejected or not clearing or unasked):
        # TR-3: the facts do not classify (classify rejects them), or nothing asked can settle the answer — put
        # classify's own message, or its material reasons, in front of the user, whatever else is asked.
        material = residency.material_reasons(result) if result is not None else []
        out.append(_q("residency.facts_check", "residency",
                      (f"Your residency for {year} is NOT settled on the recorded facts, and no other question here "
                       f"settles it. Why: " + " | ".join(material)
                       + " — correct the facts these reasons name (the visa timeline, the day counts, the first day "
                       "present, the return recorded for the prior year), or record what they ask for, then rerun; if "
                       "the facts are right, prepare this return outside taxfill."
                       if result is not None and material else
                       f"Your residency for {year} cannot be determined from the recorded facts"
                       + (f": {problem}" if problem else "")
                       + ". Correct the visa timeline or the day counts it names, then rerun."),
                      "Residency decides the return (Form 1040 or Form 1040-NR, or a dual-status year — prepared only "
                      "by calc op dual_status_return inside its TY2025 wage-only bounds), so nothing is filled until "
                      "it is settled.",
                      "immigration.visa_timeline, residency_facts.days_in_us, residency_facts.first_day_present, "
                      "prior_filings.return_forms"))
    elif RESIDENCY_DUAL_STATUS_UNSUPPORTED in blocked and result is not None:
        # A settled dual-status year outside calc op dual_status_return's bounds: refused. The one question left names
        # the bound that failed, what could change it — the facts behind the split, or (married) the IRC 6013(h)
        # choice — and the hand-off.
        married = _married_for_year(profile, year) or _confirmed_status(profile) in _MARRIED_STATUSES
        failed = _dual_status_scope(profile, year, result).failed
        out.append(_q("residency.dual_status_handoff", "residency",
                      f"{year} is a DUAL-STATUS year on your recorded facts"
                      + (f" (residency starting {result.residency_starting_date})"
                         if result.residency_starting_date else "")
                      + ", and taxfill does not prepare a dual-status return outside calc op dual_status_return's "
                      "TY2025 wage-only bounds — on your facts: " + "; ".join(failed) + ". Check the facts behind "
                      "it — the visa timeline, the days present, the first day present, the return filed for the prior "
                      "year and the income documents — and correct any that is wrong"
                      + ("; or, if you and your spouse both choose to be treated as U.S. residents for the whole "
                         "year (IRC 6013(h)), record that choice" if married else "")
                      + ". Otherwise prepare this return outside taxfill (a paid preparer, or Pub 519 ch. 6 by hand).",
                      residency.dual_status_unsupported_reason(year),
                      "immigration.visa_timeline, residency_facts.first_day_present, prior_filings.return_forms, "
                      "income_documents[], residency_facts.section_6013_election"))
    if RESIDENCY_DUAL_STATUS_RETURN in blocked and result is not None:
        # P-045 audit: inside the bounds, the question collects exactly what the op still needs — never a hand-off.
        scope = _dual_status_scope(profile, year, result)
        out.append(_q(RESIDENCY_DUAL_STATUS_RETURN, "residency",
                      f"{year} is a DUAL-STATUS year on your recorded facts"
                      + (f" (residency starting {result.residency_starting_date})"
                         if result.residency_starting_date else "")
                      + ", and calc op dual_status_return can prepare it if it stays inside its bounds (TY2025, "
                      "W-2 wages only, single or married filing separately, itemized deductions only, no credits). "
                      "Record what it still needs: " + "; ".join(scope.pending) + ".",
                      dual_status.SCOPE + ". The return is a paper Form 1040 marked \"Dual Status Return\" with an "
                      "unsigned Form 1040-NR \"Dual Status Stmt\" — never an ordinary single return. "
                      + dual_status.PAPER_ONLY,
                      "household.filing_status, income_documents[], residency_facts.first_day_present",
                      disambiguation="Each W-2 is split between the nonresident and resident periods by PAY date "
                                     "(the paystubs' year-to-date figures at the last pay date before the residency "
                                     "starting date); the two parts must add to boxes 1 and 2. Any income other than "
                                     "W-2 wages, a credit, a dependent or a treaty-exempt wage puts the year outside "
                                     "the op's bounds — record it, and the interview says so instead."))
    if result is not None and result.classification == "dual_status_candidate" and not _choice_applies(profile, year):
        start = f" ({result.residency_starting_date})" if result.residency_starting_date else ""
        lead = (f"{year} reads as a DUAL-STATUS year (a nonresident before the residency starting date{start}, a "
                f"resident from it). ")
        scope = _dual_status_scope(profile, year, result)
        if not scope.in_scope:
            notes.append(
                lead + "NOT SUPPORTED here — outside calc op dual_status_return's bounds: " + "; ".join(scope.failed)
                + f". {residency.dual_status_unsupported_reason(year)} ready_to_fill stays false "
                f"({RESIDENCY_DUAL_STATUS_UNSUPPORTED})."
            )
        else:
            call = (f"calc op dual_status_return with year {year}, direction 'arrival', change_date "
                    f"'{result.residency_starting_date}', residency_basis '{_dual_status_basis(profile, year, result)}', "
                    f"residency = the residency tool's {year} result"
                    + (f", filing_status '{_confirmed_status(profile)}'" if _confirmed_status(profile) else "")
                    + ", wages = each W-2 split by pay date, itemized_deductions per period")
            notes.append(
                lead + "On the recorded facts it is inside calc op dual_status_return's bounds — "
                + dual_status.SCOPE + f". Prepare it with {call}; then fill_form and verify_filing its "
                "return_document (Form 1040 \"Dual Status Return\", signed) and statement_document (Form 1040-NR "
                "\"Dual Status Stmt\", not signed) and pass its manifest_item to filing_summary / file_and_pay — "
                "never an ordinary Form 1040 or Form 1040-NR. " + dual_status.PAPER_ONLY + " "
                + (f"ready_to_fill stays false until these are recorded ({RESIDENCY_DUAL_STATUS_RETURN}): "
                   + "; ".join(scope.pending) + "." if scope.pending else
                   "Every input the op needs from the profile is recorded; ready_to_fill means: run that op.")
                + " Confirm: " + " ".join(f"{c[0].upper()}{c[1:]}." for c in scope.confirm) + " "
                + dual_status.HANDOFF
            )
    if (result is not None and result.classification == "nonresident" and year == 2025
            and result.first_year_choice is not None and not _choice_applies(profile, year)):
        fyc = result.first_year_choice
        waiting = (not fyc.available and fyc.following_year_spt_met is None and fyc.refused_reason is not None
                   and fyc.refused_reason.startswith(f"the substantial presence test for {year + 1} is not recorded"))
        if fyc.available or waiting:
            notes.append(_first_year_choice_note(year, available=fyc.available))


def _first_year_choice_note(year: int, *, available: bool) -> str:
    """P-045 audit (case c): an open First-Year Choice is a DECISION put to the user, with the 2026-test timing —
    never assumed, never elected here (the residency answer stays the no-choice one: Form 1040-NR)."""
    from taxfill_core.first_year_choice import NO_REVOKE, WAIT_FOR_SPT  # noqa: PLC0415

    return (
        f"{residency.FIRST_YEAR_CHOICE_PREFIX} — a DECISION for you, never made for you: on the recorded facts {year} is "
        f"a nonresident year (Form 1040-NR), and the choice to be treated as a U.S. resident for part of {year} "
        + (f"may be open (the {year + 1} substantial presence test is met on the days recorded)" if available else
           f"is not ruled out — the days present in {year + 1} are not recorded (residency_facts.days_in_us.{year + 1}),"
           f" and the choice can be made only once the {year + 1} test is met")
        + f". Without the choice the Form 1040-NR answer stands, and nothing here assumes it. To weigh it, run calc op "
        f"first_year_choice (year {year}; the visa timeline and days; presence = the stays in {year} from the I-94 "
        f"travel history; following_year_days; prior_year_resident; prior_year_choice) and compare the two outcomes; "
        f"pass elect=true ONLY after you decide — then calc op dual_status_return (residency_basis "
        f"'first_year_choice') prepares the dual-status year, and only inside its bounds: {dual_status.SCOPE}. "
        f"{WAIT_FOR_SPT} {NO_REVOKE}"
    )


_EXAMPLE_YEAR = 2025   # the year the example is keyed by when the caller names none — illustrative only


def example_profile(tax_year: int | None = None) -> dict:
    """A small profile in the exact shape the tools accept, as JSON-ready data (JW2a, walkthrough P1-10).

    Fictitious values. It shows the three things the walkthrough's agent had to learn from validation errors: a
    leaf answer is ``{value, provenance}``; ``provenance.kind`` is ``user_stated``, ``document`` (with ``file``
    and optionally ``page``) or ``computed``; and a year-keyed section (``state_footprint``,
    ``deductions_and_payments``) takes the tax year as its key and date ranges as its rows. A test validates it
    against :class:`Profile`.
    """
    year = tax_year if tax_year is not None else _EXAMPLE_YEAR
    stated = {"kind": "user_stated"}

    def answer(value):
        return {"value": value, "provenance": stated}

    whole_year = {"start": f"{year}-01-01", "end": f"{year}-12-31", "provenance": stated}
    return {
        "identity": {
            "name": answer("Avery Example"),
            "tax_id": answer("999-88-0001"),
            "us_person": answer(True),
            "mailing_address": answer("100 Example Street, San Jose, CA 95113"),
        },
        "household": {"marital_status": answer("unmarried"), "filing_status": answer("single")},
        "state_footprint": {str(year): {
            "lived": [{"state": "CA", **whole_year}],
            "worked": [{"state": "CA", "remote": False, **whole_year}],
        }},
        "income_documents": [
            {"kind": "W-2", "status": "have", "file": "documents/w2.pdf",
             "provenance": {"kind": "document", "file": "documents/w2.pdf", "page": 1}},
            {"kind": "1099-INT", "status": "missing", "provenance": stated},
            {"kind": "1095-A", "status": "not_applicable", "provenance": stated},
        ],
        "deductions_and_payments": {str(year): {
            "itemizable_items": answer("state disability insurance 1,200.50 in W-2 box 14; gifts to charity 600"),
            "estimated_payments": answer("none"),
            "extension": answer("unknown"),
        }},
        "prior_filings": {"filed_years": answer([year - 1])},
    }


def intake_checklist(profile: Profile | None = None, *, tax_year: int | None = None) -> IntakeChecklist:
    """Return the next interview questions + required documents for a partial profile.

    Args:
        profile: the partial profile so far; ``None`` (or ``Profile()``) is the
            start state and yields the opening questions.
        tax_year: when given, residency/state-footprint questions target that
            specific year (e.g. asks for days-in-US in 2023, not "each year").

    Returns:
        An :class:`IntakeChecklist`: ``next_questions`` (ordered by the §2 flow),
        ``required_documents`` (derived from known facts + the declared
        inventory), ``ready_to_fill``, ``progress``, and ``notes`` (gating
        explanations such as the 1040-NR status restriction).
    """
    profile = profile or Profile()
    out: list[IntakeQuestion] = []
    notes: list[str] = []

    _identity_questions(profile, out)
    _claim_to_filer_questions(profile, tax_year, out)
    _immigration_questions(profile, out, notes, tax_year)
    _residency_questions(profile, out, tax_year)
    _household_questions(profile, out, notes, tax_year)
    _state_footprint_questions(profile, out, tax_year)
    _income_document_questions(profile, out, tax_year)
    blockers = _deductions_payments_questions(profile, out, tax_year)
    # JR1 (P-043): residency that is not settled, or a dual-status year, holds readiness back too — first.
    blockers = [*_residency_blockers(profile, tax_year), *blockers]
    _retirement_questions(profile, out, notes, tax_year)
    _prior_filings_questions(profile, out, tax_year)
    _prior_return_form_question(profile, out, tax_year)
    # Banking last: the optional direct-deposit question only accompanies other
    # pending questions (declining it is unrepresentable, so it must never repeat
    # alone and stall the interview) — the sort below restores the display order.
    _banking_questions(profile, out)
    _residency_follow_ups(profile, out, notes, tax_year)
    _fica_exemption_note(profile, notes, tax_year)
    _prior_year_residency_note(profile, notes, tax_year)
    _foreign_account_note(profile, notes, tax_year)

    out.sort(key=lambda q: SECTIONS.index(q.section))

    started = _sections_started(profile)
    return IntakeChecklist(
        next_questions=out,
        required_documents=_required_documents(profile, tax_year),
        # JW2a: a deductions-and-payments question still open holds readiness back, and the result says which.
        ready_to_fill=_ready_to_fill(profile) and not blockers,
        ready_to_fill_blockers=blockers,
        progress=f"{started} of {len(SECTIONS)} sections started",
        notes=notes,
        # The start state hands over the whole onboarding worksheet (H3): a
        # zero-experience user fills in date-ranged tables once instead of
        # being interviewed cold. Any started section drops it — from then on
        # the targeted questions above carry the interview.
        worksheet=intake_worksheet() if started == 0 else None,
        # ... and the profile's shape (JW2a, P1-10), so no agent has to learn it from validation errors.
        example_profile=example_profile(tax_year) if started == 0 else None,
    )


def _sections_started(profile: Profile) -> int:
    started = 0
    if profile.identity is not None:
        started += 1
    if profile.immigration is not None:
        started += 1
    if profile.residency_facts is not None:
        started += 1
    if profile.household is not None:
        started += 1
    if profile.state_footprint:
        started += 1
    if profile.income_documents:
        started += 1
    if profile.deductions_and_payments:
        started += 1
    if profile.retirement_contributions:
        started += 1
    if profile.banking is not None:
        started += 1
    if profile.prior_filings is not None:
        started += 1
    return started
