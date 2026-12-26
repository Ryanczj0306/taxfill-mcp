"""Federal residency classification — dev plan sections 3 and 8.

Implements the Substantial Presence Test (SPT), the exempt-individual
calendar-year rules for F/J/M/Q statuses, and the nonresident / resident /
dual-status-candidate classification that scopes which federal returns a
user files (1040 vs 1040-NR, Form 8843).

Every rule below was verified against IRS Publication 519 (U.S. Tax Guide
for Aliens) and the IRS international-taxpayer pages on 2026-06-11:

* **Substantial presence test** — resident when physically present at least
  31 days during the current year AND 183 days during the 3-year window,
  counting "all the days you were present in the current year, and 1/3 of
  the days you were present in the first year before the current year, and
  1/6 of the days you were present in the second year before the current
  year." Pub 519's worked example: 120 days present in each of three years
  counts 120 + 40 + 20 = 180 -> NOT a resident. Fractions are kept exact
  (``fractions.Fraction``) and never rounded.
  https://www.irs.gov/individuals/international-taxpayers/substantial-presence-test

* **Exempt individual — students (F/J/M/Q)** — "You will not be an exempt
  individual as a student if you have been exempt as a teacher, trainee,
  student, Exchange Visitor, or Cultural Exchange Visitor on an 'F', 'J',
  'M', or 'Q' visa for any part of more than 5 calendar years": a LIFETIME
  total of 5 calendar years, where any partial calendar year consumes a
  whole year. A calendar year with ZERO days of US presence consumes
  nothing: an exempt individual is someone temporarily IN the United
  States, so with no presence there was no part of the year in which the
  person was exempt — the year counts toward neither the student 5-year
  limit nor the teacher/trainee 2-of-6 lookback. (The beyond-5-years
  carve-out for taxpayers who establish to the IRS that they do not intend
  to reside permanently in the US is NOT modeled in v1 — results say so
  when the limit bites.)
  https://www.irs.gov/individuals/international-taxpayers/exempt-individual-who-is-a-student

* **Exempt individual — teachers and trainees (J/Q non-students)** — "You
  will not be an exempt individual as a teacher or trainee if you were
  exempt as a teacher, trainee, or student for any part of 2 of the 6
  calendar years preceding the current year." (The foreign-employer
  compensation exception that stretches this to 3-of-6 is NOT modeled in
  v1 — results say so when the limit bites.)
  https://www.irs.gov/individuals/international-taxpayers/exempt-individuals-teachers-and-trainees

* **Residency starting date / dual status** — "If you meet the substantial
  presence test for a calendar year, your residency starting date is
  generally the first day you are present in the United States during that
  calendar year"; an exempt individual "is not considered to be present in
  the United States", so the starting date may be later than arrival — the
  classic mid-year split (e.g. F-1 -> H-1B). The engine FLAGS dual-status
  candidates with a plain-language explanation; the agent + user decide.
  https://www.irs.gov/individuals/international-taxpayers/residency-starting-and-ending-dates

* **Residency in the preceding year** (JF5b, P-018; IRC 7701(b), Treas. Reg.
  301.7701(b)-4 and Pub 519 (2025) ch. 1 read 2026-09-27) — "An alien
  individual who was a United States resident during any part of the preceding
  calendar year and who is a United States resident for any part of the current
  year will be considered to be taxable as a resident at the beginning of the
  current year" (Treas. Reg. 301.7701(b)-4(e)(1)), so ``prior_year_resident=True``
  with the SPT met is a full-year resident (no arrival split). The fact is the
  return filed for the prior year (PriorFilings.return_forms on a profile —
  :func:`prior_year_resident_from_return_forms`); the form is evidence, not the
  test, so True with the SPT NOT met is a flagged CONTRADICTION, never definitive.

* **Green card test** — a lawful permanent resident at any time during the
  calendar year is a resident for tax purposes regardless of the SPT.
  https://www.irs.gov/individuals/international-taxpayers/alien-residency-green-card-test

* **§6013(g)/(h) election** (P-018; Pub 519 (2025) ch. 1, Pub 501 (2025)
  and IRC 6013(g)/(h) read 2026-09-25) — "If you make this choice, you and
  your spouse are treated for income tax purposes as residents for your
  entire tax year", so ``section_6013_election=True`` returns ``resident``
  with no dual-status flag and keeps the day-count answer as
  ``classification_without_election``: the election covers "chapter 1 for
  all of such taxable year" and chapter 24 wage withholding only, so FICA
  (chapter 21) and the election's own precondition still follow the SPT
  answer. They are two choices — 6013(g) (a nonresident spouse at year end;
  it continues into later years) and 6013(h) (the year a nonresident becomes
  a resident, both spouses residents at year end; one year only, a different
  statement) — and :func:`section_6013_texts` quotes the one that applies.
  https://www.irs.gov/publications/p519

* **Closer connection exception** — someone who meets the SPT but was
  present fewer than 183 countable days in the current year (exempt-
  individual days are not days of presence under IRC 7701(b)), keeps a tax
  home in a foreign country, and has a closer connection to it can still be
  a nonresident (Form 8840). Mentioned in ``reasons`` where relevant; never
  computed in v1.
  https://www.irs.gov/individuals/international-taxpayers/closer-connection-exception-to-the-substantial-presence-test

* **Is the answer settled?** (JR1, P-043; Pub 519 (2025) pp. 9-11 and 48,
  the IRS Tax Residency Status Examples 6, 7, 9 and 10, and the USCIS OPT
  page, read 2026-12-19) — every result says whether it is ``definitive``,
  which ``open_questions`` would settle it, which ``return_form`` it leads
  to, and whether taxfill ``supported`` that return. A nonresident answer is
  never definitive on POSITIVE evidence the timeline is truncated (a
  ``first_us_entry`` before the first period, or a first period on OPT /
  STEM OPT / cap-gap, which immigration law lets follow only earlier study).
  The arrival split keys on the first covered day of the year, the
  residency starting date follows ``first_day_present`` and ``lpr_start``
  (the earlier of the SPT and green-card starting dates), and a dual-status
  year — return and statement — is never an ordinary return here: no
  split-year figures are computed, ``supported`` is False and
  ``unsupported_reason`` says where it goes (P-045 audit): calc op
  ``dual_status_return`` for a TY2025 wage-only year inside its bounds, a
  hand-off for everything else. :func:`first_year_choice_status` refuses the
  First-Year Choice until the following year's SPT is met; calc op
  ``first_year_choice`` works the TY2025 choice and never makes it.

Scope notes (v1):

* Substantial compliance with visa requirements is assumed; the agent must
  confirm it with the user.
* Foreign government-related individuals (A/G visas other than A-3/G-5) are
  exempt with NO year limit and are not modeled — a prescriptive error tells
  the caller how to handle them. Professional athletes at charitable events
  and medical-condition days are likewise out of scope and simply count, as
  are the other don't-count day categories (Canada/Mexico commuters,
  under-24-hour transit, foreign-vessel crew) — exclude those days when
  building ``days_by_year``.
* Dependents (F-2/J-2/...) share the principal's category: describe the
  status so the category is visible, e.g. ``"J-2 (dependent of J-1
  researcher)"``.
* The visa timeline is assumed complete: every day counted in
  ``days_by_year`` falls inside some declared period (add a ``"B-2
  visitor"`` period for tourist stays). ``classify`` rejects day counts in
  years with no covering period.

Module coupling: mostly standalone by design. ``days_by_year`` arrives as
plain input (conceptually produced by ``calc.presence_days`` from I-94
history in a later milestone) and ``visa_periods`` rows are
shape-compatible with ``schemas/profile.py`` ``VisaPeriod`` (``status`` /
``start`` / ``end``, where ``end=None`` while the period is ongoing) — this
module imports neither, so the integrator wires them later. The one shared
import is the :class:`~taxfill_core.knowledge.Citation` model (source +
url), so residency results cite Pub 519 in exactly the same shape calc
results cite the knowledge packs (dev plan section 8).
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from fractions import Fraction
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.dual_status import HANDOFF as _DS_HANDOFF
from taxfill_core.dual_status import SCOPE as _DS_SCOPE
from taxfill_core.knowledge import Citation

ExemptCategory = Literal["student", "teacher_trainee"]
ExemptCoverage = Literal["full_year", "partial_year"]
Classification = Literal["nonresident", "resident", "dual_status_candidate"]

CITATION_SPT = Citation(
    source="IRS Pub. 519 (U.S. Tax Guide for Aliens), 'Substantial Presence Test'",
    url="https://www.irs.gov/individuals/international-taxpayers/substantial-presence-test",
)
CITATION_EXEMPT_STUDENT = Citation(
    source="IRS Pub. 519, 'Exempt individual — who is a student'",
    url="https://www.irs.gov/individuals/international-taxpayers/exempt-individual-who-is-a-student",
)
CITATION_EXEMPT_TEACHER = Citation(
    source="IRS Pub. 519, 'Exempt individuals: teachers and trainees'",
    url="https://www.irs.gov/individuals/international-taxpayers/exempt-individuals-teachers-and-trainees",
)
CITATION_RESIDENCY_DATES = Citation(
    source="IRS Pub. 519, 'Residency starting and ending dates'",
    url="https://www.irs.gov/individuals/international-taxpayers/residency-starting-and-ending-dates",
)
CITATION_GREEN_CARD = Citation(
    source="IRS Pub. 519, 'Green card test'",
    url="https://www.irs.gov/individuals/international-taxpayers/alien-residency-green-card-test",
)
CITATION_CLOSER_CONNECTION = Citation(
    source="IRS Pub. 519, 'Closer connection exception to the substantial presence test' (Form 8840)",
    url=(
        "https://www.irs.gov/individuals/international-taxpayers/"
        "closer-connection-exception-to-the-substantial-presence-test"
    ),
)
CITATION_SECTION_6013 = Citation(
    source=(
        "IRS Pub. 519, ch. 1 'Nonresident Spouse Treated as a Resident' (IRC 6013(g)) / "
        "'Choosing Resident Alien Status' (IRC 6013(h))"
    ),
    url="https://www.irs.gov/publications/p519",
)
# JR1 (P-043): read 2026-12-19 — Pub 519 (2025) on irs.gov/pub/irs-pdf/p519.pdf (printed page numbers), the IRS
# Tax Residency Status Examples page (last reviewed 15-Dec-2026) and the USCIS OPT page (last reviewed 11/25/2024).
CITATION_PUB519_2025 = Citation(
    source=(
        "IRS Pub. 519 (2025), ch. 1 'First Year of Residency', 'Residency starting date' and 'First-Year Choice' "
        "(pp. 9-11); ch. 6 'Dual-Status Tax Year', 'Forms To File' (p. 48)"
    ),
    url="https://www.irs.gov/pub/irs-pdf/p519.pdf",
)
CITATION_RESIDENCY_EXAMPLES = Citation(
    source="IRS, 'Tax residency status examples' (Examples 6, 7, 9 and 10)",
    url="https://www.irs.gov/individuals/international-taxpayers/tax-residency-status-examples",
)
CITATION_USCIS_OPT = Citation(
    source="USCIS, 'Optional Practical Training (OPT) for F-1 Students' — immigration law, not IRS text",
    url=(
        "https://www.uscis.gov/working-in-the-united-states/students-and-exchange-visitors/"
        "optional-practical-training-opt-for-f-1-students"
    ),
)

# JR1 (P-043): the premise that OPT / STEM OPT / cap-gap time is F-1 time comes from immigration law, not from
# an IRS text (no IRS text read says practical training is exempt-student time); the student rules then apply.
OPT_IS_F1_PREMISE = (
    "Immigration law, not IRS text — USCIS, 'Optional Practical Training (OPT) for F-1 Students': \"Optional "
    "practical training (OPT) is temporary employment that is directly related to an F-1 student’s major area of "
    "study.\" So an OPT / STEM OPT / cap-gap period is read as time in F-1 status, and its days follow the IRS "
    "student rules (the 5-calendar-year limit) like any other F-1 day — the OPT label itself decides nothing."
)
# Why a timeline whose FIRST period is OPT / STEM OPT / cap-gap is missing earlier U.S. time (JR1, P-043).
TIMELINE_STARTS_ON_OPT = (
    "USCIS, 'Optional Practical Training (OPT) for F-1 Students' (immigration law, not IRS text): \"You may apply "
    "to participate in pre-completion OPT after you have been lawfully enrolled on a full-time basis for one full "
    "academic year\" (\"You do not need to have had F-1 status for the one full academic year; you can satisfy the "
    "“one full academic year” requirement even if you had another nonimmigrant status during that time.\"); \"You "
    "may apply to participate in post-completion OPT after completing your studies.\"; a STEM OPT extension needs "
    "an \"initial grant of post-completion OPT employment authorization\"; and a cap-gap extension is for \"an F-1 "
    "student with a timely filed H-1B petition and change of status request\" whose \"F-1 status and employment "
    "authorization will expire\". So the study (and any status) before the first OPT / cap-gap period is U.S. time "
    "the timeline leaves out (an inference from those texts)."
)
# Pub 519 (2025) p. 9, First Year of Residency, and pp. 9-10, Residency starting date (JR1).
FIRST_YEAR_OF_RESIDENCY = (
    "Pub 519 (2025) p. 9, First Year of Residency: \"If you are a U.S. resident for the calendar year, but you were "
    "not a U.S. resident at any time during the preceding calendar year, you are a U.S. resident only for the part "
    "of the calendar year that begins on the residency starting date. You are a nonresident alien for the part of "
    "the year before that date.\" Pp. 9-10: \"If you meet the substantial presence test for a calendar year, your "
    "residency starting date is generally the first day you are present in the United States during that calendar "
    "year.\""
)
RESIDENCY_START_DE_MINIMIS = (
    "Pub 519 pp. 9-10: \"you do not have to count up to 10 days of actual presence in the United States if on those "
    "days you establish that: • You had a closer connection to a foreign country than to the United States, and • "
    "Your tax home was in that foreign country.\" (a signed statement is required; \"you must include those days "
    "when determining whether you meet the substantial presence test\") — not computed here."
)
# Pub 519 (2025) p. 10 — the green-card residency starting date (JR1).
GREEN_CARD_START = (
    "Pub 519 (2025) p. 10: \"If you meet the green card test at any time during a calendar year, but do not meet the "
    "substantial presence test for that year, your residency starting date is the first day in the calendar year on "
    "which you are present in the United States as a lawful permanent resident. If you meet both the substantial "
    "presence test and the green card test, your residency starting date is the earlier of the first day during the "
    "year you are present in the United States under the substantial presence test or as a lawful permanent "
    "resident.\""
)
# Pub 519 (2025) ch. 6 and p. 48 — the dual-status year (JR1: never an ordinary return; P-045 audit, 2026-12-21: the
# one prepared case is calc op dual_status_return's TY2025 wage-only year, said with its bounds; everything else is
# refused and handed off). Quotes re-read 2026-12-21 on p519--2025.pdf: ch. 6 Introduction (p. 45) and Forms To File
# (p. 48). The texts below are dual_status_unsupported_reason(year)'s; DUAL_STATUS_UNSUPPORTED is the TY2025 one.
_DUAL_STATUS_RULES = (
    "Pub 519 (2025) ch. 6: \"In determining your U.S. income tax liability for a dual-status tax year, different rules "
    "apply for the part of the year you are a resident of the United States and the part of the year you are a "
    "nonresident.\" The residency engine computes no split-year figures. The return is a paper Form 1040 with Form "
    "1040-NR as its statement for an arrival year, or the reverse for a departure (Pub 519 p. 48: \"Check the “Other” "
    "checkbox on top of the return and write “Dual Status Return” on the entry line. Attach a statement to your return "
    "to show the income for the part of the year you are a nonresident. You can use Form 1040-NR as the statement, but "
    "be sure to check the “Other” checkbox on top of that return and write “Dual Status Stmt” on the entry line.\"; "
    "\"Dual-status taxpayers cannot e-file their U.S. income tax return for tax year 2025.\")."
)
_DUAL_STATUS_6013H = (
    "A married filer may instead make the IRC 6013(h) choice, under which \"The special instructions and restrictions "
    "for dual-status taxpayers in chapter 6 do not apply to you.\""
)
DUAL_STATUS_UNSUPPORTED = (
    "DUAL-STATUS YEAR — not an ordinary Form 1040 or Form 1040-NR, and not prepared by the ordinary fill path. "
    + _DUAL_STATUS_RULES + " " + _DS_SCOPE + " — run it with this result (residency_basis 'substantial_presence_test' "
    "or 'green_card'). " + _DS_HANDOFF + " " + _DUAL_STATUS_6013H
)


def dual_status_unsupported_reason(year: int) -> str:
    """The unsupported_reason of a dual-status ``year``: the TY2025 bounded text (calc op dual_status_return), or a
    plain NOT SUPPORTED for any other year (the op works TY2025 only)."""
    if year == 2025:
        return DUAL_STATUS_UNSUPPORTED
    return (
        f"NOT SUPPORTED by taxfill: a dual-status {year} — calc op dual_status_return works TY2025 only, so no "
        f"dual-status return or statement is prepared for {year}. " + _DUAL_STATUS_RULES + " Use a paid preparer or "
        "follow Pub 519 ch. 6 by hand. " + _DUAL_STATUS_6013H
    )


# Pub 519 (2025) p. 7, Students (re-read 2026-12-21 on p519--2025.pdf): the student exemption ends after any part of
# 5 calendar years unless BOTH showings are made. The engine never makes them for the user (P-045 audit, control iii).
STUDENT_LIMIT_PREFIX = "STUDENT LIMIT"
STUDENT_LIMIT_REASON = (
    "STUDENT LIMIT — the F/J/M/Q student days of {year} are COUNTED toward the substantial presence test: earlier "
    "years used up the exemption. Pub 519 (2025) p. 7: \"You will not be an exempt individual as a student in 2025 if "
    "you have been exempt as a teacher, trainee, or student for any part of more than 5 calendar years unless you meet "
    "both of the following requirements. • You establish that you do not intend to reside permanently in the United "
    "States. • You have substantially complied with the requirements of your visa.\" taxfill does not work that "
    "showing (the facts and circumstances, and the Form 8843 that claims the exclusion) and never treats those days as "
    "exempt on its own: ASK the user whether they mean to make it — if so, that is a position for a paid preparer "
    "(record it with workspace_record_position); the answer here stays the counted one."
)


def _ds_short(year: int) -> str:
    """The one-clause form of :func:`dual_status_unsupported_reason` for the reasons list (P-045 audit)."""
    if year == 2025:
        return ("a dual-status year is prepared only by calc op dual_status_return, inside its TY2025 wage-only "
                "bounds (see unsupported_reason); anything else is NOT supported by taxfill")
    return f"a dual-status {year} is NOT supported by taxfill (calc op dual_status_return works TY2025 only)"


# The §6013(g)/(h) election's effect, quoted (P-018). Read 2026-09-25 on Pub 519
# (2025) ch. 1 (irs.gov/publications/p519), Pub 501 (2025) and IRC 6013(g)/(h) on
# uscode.house.gov. They are TWO choices with different rules, so they are two
# texts: IRC 6013(g) — at year end one spouse is a nonresident alien and the other
# a U.S. citizen or resident ("Nonresident Spouse Treated as a Resident"; it
# continues into later years) — and IRC 6013(h) — the year a nonresident alien
# becomes a resident, both spouses U.S. citizens or residents at year end
# ("Choosing Resident Alien Status"; one year only, a different statement). One
# text per choice, so the residency tool, the estimator and intake say the same
# thing, and section_6013_texts() picks which one applies from the no-election
# residency answers.
SECTION_6013G_EFFECT = (
    "IRC 6013(g) — Pub 519 ch. 1, Nonresident Spouse Treated as a Resident: \"If you make this choice, you "
    "and your spouse are treated for income tax purposes as residents for your entire tax year. Neither you "
    "nor your spouse can claim under any tax treaty not to be a U.S. resident. You are both taxed on "
    "worldwide income. You must file a joint income tax return for the year you make the choice, but you "
    "and your spouse can file joint or separate returns in later years.\" And: \"If you file a joint "
    "return under this provision, the special instructions and restrictions for dual-status taxpayers in "
    "chapter 6 do not apply to you.\""
)
SECTION_6013G_PRECONDITION = (
    "The IRC 6013(g) choice needs a spouse who is a U.S. citizen or resident at year end — Pub 519 ch. 1: "
    "\"If, at the end of your tax year, you are married and one spouse is a U.S. citizen or a resident alien "
    "and the other spouse is a nonresident alien, you can choose to treat the nonresident spouse as a U.S. "
    "resident. This includes situations in which one spouse is a nonresident alien at the beginning of the "
    "tax year, but a resident alien at the end of the year, and the other spouse is a nonresident alien at "
    "the end of the year.\" Two spouses who are both nonresident aliens at year end cannot MAKE it. An "
    "election made in an EARLIER year that remains in effect is tested differently — IRC 6013(g)(3): it "
    "\"shall not apply for any taxable year if neither spouse is a citizen or resident of the United States "
    "at any time during such year\" (Pub 519, Suspending the Choice)."
)
SECTION_6013G_STATEMENT = (
    "How to make the IRC 6013(g) choice (Pub 519 ch. 1, How To Make the Choice): \"check the box in the "
    "Filing Status section of Form 1040 or 1040-SR and enter the name of the nonresident spouse in the entry "
    "space, and attach a statement, signed by both spouses, to your joint return for the first tax year for "
    "which the choice applies\", containing \"A declaration that one spouse was a nonresident alien and the "
    "other spouse a U.S. citizen or resident alien on the last day of your tax year, and that you choose to "
    "be treated as U.S. residents for the entire tax year\" and \"The name, address, and TIN of each "
    "spouse\"; in a later year: \"Also, check the box and enter their name if you and your nonresident "
    "spouse made the choice to be treated as residents in a prior year and the choice remains in effect.\""
)
SECTION_6013H_EFFECT = (
    "IRC 6013(h), the year a nonresident alien becomes a resident — Pub 519 ch. 1, Choosing Resident Alien "
    "Status: \"You and your spouse are treated as U.S. residents for the entire year for income tax "
    "purposes.\" \"You and your spouse are taxed on worldwide income.\" \"You and your spouse must file a "
    "joint return for the year of the choice.\" \"Neither you nor your spouse can make this choice for any "
    "later tax year, even if you are separated, divorced, or remarried.\" \"The special instructions and "
    "restrictions for dual-status taxpayers in chapter 6 do not apply to you.\" Pub 501: \"You can only make "
    "this choice for 1 year, and it doesn't apply to any future years.\" Unless an IRC 6013(g) election made "
    "in an earlier year remains in effect — Pub 519's Note: \"If you previously made that choice and it is "
    "still in effect, you do not need to make the choice explained here\" (IRC 6013(g)(3): it applies \"to "
    "all subsequent taxable years until terminated\"); this year is then a later year of that election, "
    "which may be filed jointly or separately."
)
SECTION_6013H_PRECONDITION = (
    "The IRC 6013(h) choice — Pub 519 ch. 1, Choosing Resident Alien Status: \"If you are a dual-status "
    "alien, you can choose to be treated as a U.S. resident for the entire year if all of the following "
    "apply\": \"You were a nonresident alien at the beginning of the year.\" \"You are a resident alien or "
    "U.S. citizen at the end of the year.\" \"You are married to a U.S. citizen or resident alien at the end "
    "of the year.\" \"Your spouse joins you in making the choice.\" \"This includes situations in which both "
    "you and your spouse were nonresident aliens at the beginning of the tax year and both of you are "
    "resident aliens at the end of the tax year.\""
)
SECTION_6013H_STATEMENT = (
    "How to make the IRC 6013(h) choice (Pub 519 ch. 1, Choosing Resident Alien Status — Making the choice): "
    "\"check the box in the Filing Status section of the Form 1040 or 1040-SR and enter the name of the "
    "dual-status spouse(s) in the entry space, and attach a statement signed by both spouses to your joint "
    "return for the year of the choice\", containing \"A declaration that you both qualify to make the "
    "choice and that you choose to be treated as U.S. residents for the entire tax year\" and \"The name, "
    "address, and TIN (social security number (SSN) or individual taxpayer identification number (ITIN)) of "
    "each spouse\". No new statement when an earlier IRC 6013(g) election remains in effect (Pub 519's Note: "
    "\"If you previously made that choice and it is still in effect, you do not need to make the choice "
    "explained here\") — then \"check the box and enter their name if you and your nonresident spouse made "
    "the choice to be treated as residents in a prior year and the choice remains in effect\"."
)
SECTION_6013_FICA = (
    "The election does NOT reach FICA: IRC 6013(g)(1) treats the electing nonresident as a resident \"(A) "
    "for purposes of chapter 1 for all of such taxable year, and (B) for purposes of chapter 24 (relating "
    "to wage withholding)\" (IRC 6013(h)(1) says the same of the dual-status year) — social security and "
    "Medicare tax is chapter 21, where IRC 3121(b)(19) still excludes \"Service which is performed by a "
    "nonresident alien individual for the period he is temporarily present in the United States as a "
    "nonimmigrant under subparagraph (F), (J), (M), or (Q) of section 101(a)(15) of the Immigration and "
    "Nationality Act, as amended, and which is performed to carry out the purpose specified in subparagraph "
    "(F), (J), (M), or (Q), as the case may be\" — service that carries out the visa's purpose. So an F/J/M/Q "
    "exempt individual's FICA exemption is unchanged: pass the classification WITHOUT the election "
    "(classification_without_election) to calc op employee_fica."
)

# What declining the choice leaves (Pub 501 (2025), Considered Unmarried, read
# 2026-09-25): no joint return — but head of household stays open to the citizen or
# resident spouse who has another qualifying person.
SECTION_6013_DECLINE = (
    "Declining the election means no joint return — the nonresident spouse, if required to file (Pub 519 ch. 7: "
    "\"Nonresident aliens who are required to file an income tax return should use Form 1040-NR\"), files Form "
    "1040-NR (married filing separately; in a dual-status year, the dual-status return and statement Pub 519 "
    "ch. 6 describes), and the "
    "U.S. citizen or resident spouse files married filing separately, or head of "
    "household with another qualifying person (Pub 501, Considered Unmarried: \"You are considered unmarried "
    "for head of household purposes if your spouse was a nonresident alien at any time during the year and "
    "you don't choose to treat your nonresident spouse as a resident alien. However, your spouse isn't a "
    "qualifying person for head of household purposes.\")."
)

# Without the election there is no joint return with a nonresident alien (Pub 519 (2025),
# Frequently Asked Questions, read 2026-09-26) — the text a joint status that the facts
# rule out is answered with (P-018).
SECTION_6013_NO_JOINT = (
    "Pub 519, Frequently Asked Questions: \"Generally, you cannot file as married filing jointly if either "
    "spouse was a nonresident alien at any time during the tax year. However, nonresident aliens married to "
    "U.S. citizens or residents can choose to be treated as U.S. residents and file joint returns.\""
)

# The election has no effect in a year NEITHER spouse is a U.S. citizen or resident at any
# time (IRC 6013(g)(3) on uscode.house.gov and Pub 519 (2025) ch. 1, Suspending the
# Choice, read 2026-09-26). Worded on the facts RECORDED: a green card held for part of the
# year, or presence the timeline leaves out, can hide part-year residency. A taxpayer whose
# prior-year return (PriorFilings.return_forms) reads as a resident is never a CERTAIN
# nonresident (certain_nonresident), so this text never answers one (JF5b).
SECTION_6013_SUSPENDED = (
    "On the facts recorded here NEITHER spouse is a U.S. citizen or resident at any time in the year (each "
    "classifies nonresident on their own visa timeline and day counts), and then the election is NOT "
    "available — a new one cannot be made (Pub 519 ch. 1: the choice needs \"one spouse is a U.S. citizen or "
    "a resident alien\" at the end of the year), and one made in an earlier year does not apply: IRC "
    "6013(g)(3), \"any such election shall not apply for any taxable year if neither spouse is a citizen or "
    "resident of the United States at any time during such year\"; Pub 519 ch. 1, Suspending the Choice: "
    "\"The choice to be treated as a resident alien is suspended for any tax year (after the tax year you "
    "made the choice) if neither spouse is a U.S. citizen or resident alien at any time during the tax "
    "year. This means each spouse must file a separate return as a nonresident alien for that year if either "
    "meets the filing requirements for nonresident aliens discussed in chapter 7\". So it is NOT applied: "
    "married filing separately, each spouse who meets the nonresident filing requirements on Form 1040-NR. "
    "If either of you was a U.S. "
    "resident for part of the year on facts not recorded here — a green card held for part of it, or U.S. "
    "presence the visa timeline or day counts leave out — the election may still apply: record the full "
    "visa timeline and days in the US, and the return you (the taxpayer) filed for the prior year "
    "(prior_filings.return_forms: a prior-year resident is never treated as a certain nonresident here — the "
    "spouse's prior-year return is not yet a recorded fact), and rerun."
)

# Which choice a couple is making, from each spouse's residency WITHOUT the election:
# 'us' (a declared U.S. citizen or green-card holder), 'resident', 'nonresident'
# (full year), 'dual_status_candidate' (this classifier flags a dual-status year only
# when the SPT is met with a nonresident part BEFORE the residency starting date — an
# arrival year) or None (unknown).
Section6013Kind = Literal["g", "h", "either"]


def section_6013_kind(
    taxpayer: str | None, spouse: str | None, *, recorded: bool = False, prior_year_election: bool = False,
) -> Section6013Kind:
    """'g', 'h', or 'either' (not decidable from the facts on file) — P-018.

    IRC 6013(g) when either spouse is a nonresident alien for the whole year (so at
    year end); IRC 6013(h) when one spouse's year is a dual-status arrival year and
    the other is a U.S. citizen or resident (or also arrived) — both residents at
    year end, one nonresident at the start; otherwise 'either'.

    ``recorded``: the election is a RECORDED answer (true = elect, or an earlier
    election remains in effect). Facts that point to 6013(h) then give 'either': a
    6013(g) election made in an earlier year continues (IRC 6013(g)(3)) and Pub 519's
    Note says "If you previously made that choice and it is still in effect, you do
    not need to make the choice explained here".

    ``prior_year_election`` (JF5b part 3b): the TAXPAYER's return for the preceding
    year is recorded as a joint Form 1040 under the election (PriorFilings.return_forms
    '1040_with_6013_election'). Then the kind is 'g' — never 'h' or 'either': an IRC
    6013(g) election made earlier "shall apply to the taxable year for which made and
    to all subsequent taxable years until terminated" (IRC 6013(g)(3); Pub 501: "This
    choice remains in effect in subsequent years until terminated"), and a 6013(h)
    choice for that year does not continue (Pub 501: "You can only make this choice for
    1 year, and it doesn't apply to any future years") and cannot be made again — IRC
    6013(h)(2): "such 2 individuals shall be ineligible to make an election under this
    subsection for any subsequent taxable year". A joint return this year therefore rests
    on a 6013(g) election, the one continuing (or, after a 6013(h) year, a new one).
    """
    if prior_year_election:
        return "g"
    if taxpayer == "nonresident" or spouse == "nonresident":
        return "g"
    at_year_end_us = ("us", "resident", "dual_status_candidate")
    if (taxpayer == "dual_status_candidate" and spouse in at_year_end_us) or (
        spouse == "dual_status_candidate" and taxpayer in at_year_end_us
    ):
        return "either" if recorded else "h"
    return "either"


def section_6013_texts(kind: Section6013Kind) -> tuple[str, str, str]:
    """The (effect, precondition, statement) texts for ``kind`` — both, conditionally, for 'either'."""
    if kind == "g":
        return SECTION_6013G_EFFECT, SECTION_6013G_PRECONDITION, SECTION_6013G_STATEMENT
    if kind == "h":
        return SECTION_6013H_EFFECT, SECTION_6013H_PRECONDITION, SECTION_6013H_STATEMENT
    g_if = "If on the last day of the year one of you is a nonresident alien, it is the IRC 6013(g) choice: "
    h_if = (
        "If you are both U.S. citizens or residents on the last day and one of you was a nonresident alien on "
        "the first day (a dual-status year), it is the IRC 6013(h) choice instead: "
    )
    return (
        f"{g_if}{SECTION_6013G_EFFECT} {h_if}{SECTION_6013H_EFFECT}",
        f"{SECTION_6013G_PRECONDITION} {SECTION_6013H_PRECONDITION}",
        f"{g_if}{SECTION_6013G_STATEMENT} {h_if}{SECTION_6013H_STATEMENT}",
    )


def section_6013_effect_quote(kind: Section6013Kind) -> str:
    """The one-sentence Pub 519 effect quote for ``kind`` (both, joined by 'or', for 'either')."""
    g_quote = (
        "'you and your spouse are treated for income tax purposes as residents for your entire tax year' "
        "(Pub 519 ch. 1, Nonresident Spouse Treated as a Resident — IRC 6013(g))"
    )
    h_quote = (
        "'You and your spouse are treated as U.S. residents for the entire year for income tax purposes' "
        "(Pub 519 ch. 1, Choosing Resident Alien Status — IRC 6013(h))"
    )
    return g_quote if kind == "g" else h_quote if kind == "h" else f"{g_quote}, or {h_quote}"


# Back-compatible names: the 'either' texts, for surfaces that know neither spouse's facts.
SECTION_6013_EFFECT, SECTION_6013_PRECONDITION, SECTION_6013_STATEMENT = section_6013_texts("either")

# Residency in the PRECEDING year (JF5b, P-018). Read 2026-09-27: IRC 7701(b) on
# uscode.house.gov ("in effect on September 26, 2026"), Treas. Reg. 301.7701(b)-4 on
# ecfr.gov, and Pub 519 (2025) ch. 1. The partial-year (dual-status arrival) rule reaches
# only an alien who was NOT a resident at any time in the preceding year; anyone else who
# is a resident for any part of the current year is a resident from January 1.
PRIOR_YEAR_RESIDENCY_LAW = (
    "Treas. Reg. 301.7701(b)-4(e)(1), Residency in prior year: \"An alien individual who was a United States "
    "resident during any part of the preceding calendar year and who is a United States resident for any part "
    "of the current year will be considered to be taxable as a resident at the beginning of the current year. "
    "For purposes of this paragraph (e)(1), it is immaterial whether an individual is considered to be a "
    "resident under the substantial presence test or the green card test.\" Pub 519 ch. 1, Residency during "
    "the preceding year: \"If you were a U.S. resident during any part of the preceding calendar year and you "
    "are a U.S. resident for any part of the current year, you will be considered a U.S. resident at the "
    "beginning of the current year.\" The partial-year rule of IRC 7701(b)(2)(A)(i) applies only to an alien "
    "who \"was not a resident of the United States at any time during the preceding calendar year\"."
)
# IRC 7701(b)(4)(A)(ii): the First-Year Choice needs an individual who "was not a resident of
# the United States under paragraph (1)(A) with respect to the calendar year immediately
# preceding the election year".
FIRST_YEAR_CHOICE_BARRED = (
    "Pub 519's First-Year Choice is not open to a prior-year resident: IRC 7701(b)(4)(A)(ii) requires that the "
    "individual \"was not a resident of the United States under paragraph (1)(A) with respect to the calendar "
    "year immediately preceding the election year\"."
)
# IRC 7701(b)(1)(A)/(B): residency comes from the tests alone ("if (and only if)"), so the
# form a prior-year return was filed on is evidence, never the test.
_RESIDENT_IF_AND_ONLY_IF = (
    "IRC 7701(b)(1)(A): an alien \"shall be treated as a resident of the United States with respect to any "
    "calendar year if (and only if)\" the green card test, the substantial presence test or the first-year "
    "election is met"
)

# The prior year's return (PriorFilings.return_forms[target_year - 1]) as the prior-year
# residency fact classify() takes. '1040' is a resident's return for the year and
# 'dual_status' a split year (a resident "during any part of the preceding calendar year"
# is enough); '1040-NR' is a nonresident's; 'not_filed' says nothing; and a joint Form 1040
# under the §6013(g)/(h) election is NOT read as residency — the election treats the
# spouse as a resident "for purposes of chapter 1" (IRC 6013(g)(1)), while IRC 7701(b)(1)
# defines residency by the three tests, and no text read says which one the carryover
# follows (a labeled judgment: prior_year_election_reason).
PRIOR_RETURN_RESIDENT: dict[str, bool | None] = {
    "1040": True,
    "dual_status": True,
    "1040-NR": False,
    "not_filed": None,
    "1040_with_6013_election": None,
}


def prior_year_return_form(return_forms: Mapping[Any, Any] | None, target_year: int) -> str | None:
    """The return recorded for ``target_year - 1`` (a plain value or an Answer's ``.value``), or None."""
    if not return_forms:
        return None
    entry = None
    for key, value in return_forms.items():
        try:
            if int(key) == target_year - 1:
                entry = value
                break
        except (TypeError, ValueError):
            continue
    value = getattr(entry, "value", entry)
    return str(value) if value is not None else None


def prior_year_resident_from_return_forms(
    return_forms: Mapping[Any, Any] | None, target_year: int, *,
    visa_periods: Iterable[Any] | None = None, days_by_year: Mapping[Any, int] | None = None,
) -> bool | None:
    """The prior-year residency fact from PriorFilings.return_forms — the entry for
    ``target_year - 1`` ONLY (IRC 7701(b)(2)(A)(i) and Treas. Reg. 301.7701(b)-4(e)(1) look
    at "the preceding calendar year"); a missing entry, 'not_filed' and
    '1040_with_6013_election' are None (unknown). Never inferred from filed_years.

    JR1 review, round 2 (TR-9): given the visa timeline and day counts, 'not_filed' for a prior year whose own
    First-Year Choice was open (:func:`prior_year_choice_was_open`) is False — that year was a nonresident year
    under the tests, and the choice is made only on a filed return: Pub 519 (2024) pp. 10-11, "You must attach a
    statement to Form 1040 or 1040-SR to make the first-year choice for 2024", and "If you do not follow the
    procedures discussed here for making the first-year choice, you will be treated as a nonresident alien for
    all of 2024"."""
    form = prior_year_return_form(return_forms, target_year)
    if form is None:
        return None
    if (form == "not_filed" and visa_periods is not None and days_by_year is not None
            and prior_year_choice_was_open(visa_periods, days_by_year, target_year)):
        return False
    return PRIOR_RETURN_RESIDENT.get(form)


def prior_year_choice_was_open(visa_periods: Iterable[Any], days_by_year: Mapping[Any, int], target_year: int) -> bool:
    """True when, on this visa timeline and these day counts, ``target_year - 1`` was a nonresident year under the
    tests whose own First-Year Choice was open (IRS Example 8: "S could make the first-year choice ... and qualify
    for a residency starting date of 08-15-2024") — the return filed for it then decides (JR1 review, TR-9).
    False when the facts cannot be read."""
    try:
        year = _validate_target_year(target_year)
        return _prior_year_facts(_normalize_periods(visa_periods), _normalize_days(days_by_year), year)[2]
    except (ValueError, AssertionError, TypeError):
        return False


def prior_year_election_reason(target_year: int) -> str:
    """Why a prior-year joint Form 1040 under the §6013(g)/(h) election is not read as
    prior-year residency — a labeled judgment, with what to record instead."""
    prior = target_year - 1
    return (
        f"Your {prior} return is recorded as a joint Form 1040 under the §6013(g)/(h) election "
        f"(prior_filings.return_forms). It is NOT read here as residency in {prior} — a judgment, because the law "
        f"read does not settle it: the election treats the spouse as a resident \"for purposes of chapter 1 for "
        f"all of such taxable year\" (IRC 6013(g)(1)), while IRC 7701(b)(1) defines residency by the tests alone "
        f"({_RESIDENT_IF_AND_ONLY_IF}), and the rule that makes a prior-year resident a resident from January 1 "
        f"(Treas. Reg. 301.7701(b)-4(e)(1)) does not say which one it follows. Whether {prior} was a resident "
        f"year WITHOUT the election decides it: record the days in the U.S. for {prior}, {prior - 1} and "
        f"{prior - 2} and the visa timeline covering them, so {prior} can be classified on its own facts."
    )


# JF5b part 3b (P-018): the election a prior-year joint return rests on CONTINUES. IRC 6013(g)
# on uscode.house.gov ("in effect on September 24, 2026") and Pub 519 (2025) ch. 1, Suspending
# the Choice and Ending the Choice, and Pub 501 (2025), read 2026-09-27.
SECTION_6013G_DURATION = (
    "IRC 6013(g)(3): \"An election under this subsection shall apply to the taxable year for which made and to all "
    "subsequent taxable years until terminated under paragraph (4) or (5); except that any such election shall not "
    "apply for any taxable year if neither spouse is a citizen or resident of the United States at any time during "
    "such year.\""
)
SECTION_6013_ENDING = (
    "Pub 519 ch. 1, Ending the Choice: \"Once made, the choice to be treated as a resident applies to all later "
    "years unless suspended (as explained earlier under Suspending the Choice) or ended in one of the following "
    "ways.\" — revocation (\"Either spouse can revoke the choice for any tax year, provided they make the "
    "revocation by the due date for filing the tax return for that tax year.\"), the death of either spouse, a "
    "legal separation under a decree of divorce or separate maintenance, or the IRS ending it for inadequate "
    "records; and \"If the choice is ended in one of the following ways, neither spouse can make this choice in "
    "any later tax year.\""
)


def earlier_election_goes_on(target_year: int, prior: int, otherwise: str = "") -> str:
    """The choice behind the joint return of ``prior``, taken as going on: nobody recorded that it ended. ``otherwise``: the
    result if it did. One text for the estimate and intake."""
    return (
        f"Your joint return for {prior} treated your spouse as a U.S. resident (the section 6013 choice, "
        f"prior_filings.return_forms). Nobody recorded that this choice ended, so for {target_year} it is taken as going on: "
        f"IRC 6013(g)(3), and \"This choice remains in effect in subsequent years until terminated\" (Instructions for Form 1040 "
        f"(2025), p. 13). Both of you count as residents with your worldwide income, on a joint or "
        f"separate return, and a nonresident spouse does not open head of household: \"You are considered married if you choose "
        f"to treat your spouse as a resident alien\" (Pub. 501). Only six months apart with your own child at home still open "
        f"it.{otherwise} It ended if one of you revoked it, or by a legal separation or an earlier death. It also does not go on if it was the "
        f"choice for the year in which your spouse became a resident (6013(h)), which holds for that year only. Record "
        f"residency_facts.section_6013_election: true if it is still in effect, false if not."
    )


def prior_year_election_continues(target_year: int) -> str:
    """The prior-year joint return under the §6013(g)/(h) election, with no election recorded for
    ``target_year``: the election it rests on may continue, so the fact must be recorded — never
    applied from the prior-year return alone (JF5b part 3b, P-018)."""
    prior = target_year - 1
    return (
        f"Your {prior} return is recorded as a joint Form 1040 under the §6013(g)/(h) election "
        f"(prior_filings.return_forms), and no election is recorded for {target_year} — so this is NOT applied here: "
        f"an IRC 6013(g) election made for {prior} (or earlier) continues until it is ended. {SECTION_6013G_DURATION} "
        f"Pub 501: \"This choice remains in effect in subsequent years until terminated.\" {SECTION_6013_ENDING} "
        f"(A {prior} IRC 6013(h) choice covered that year only — Pub 501: \"You can only make this choice for 1 year, "
        f"and it doesn't apply to any future years.\") Record residency_facts.section_6013_election for "
        f"{target_year}: true if the election is still in effect (a later year of it: joint or separate returns, "
        f"and no new statement), false if it was ended — and rerun."
    )

def prior_year_election_read_as_continuing(target_year: int, *, confirmed_joint_candidate: bool = False) -> str:
    """The prior-year joint return under the election when this year's figures already run under it — a
    confirmed joint status read as the election (JF5a) — or, with ``confirmed_joint_candidate``, when the
    confirmed joint figure is valid only by electing (a citizen with a nonresident spouse). One text for
    the estimate and intake (JF5b part 3b, P-018)."""
    prior = target_year - 1
    if confirmed_joint_candidate:
        return (
            f"Your {prior} return is recorded as a joint Form 1040 under the §6013(g)/(h) election, and the confirmed "
            f"joint figure for {target_year} is valid only if that election is still in effect (IRC 6013(g)(3): it "
            f"\"shall apply to the taxable year for which made and to all subsequent taxable years until "
            f"terminated\") — record residency_facts.section_6013_election (true while it remains in effect)."
        )
    return (
        f"Your {prior} return is recorded as a joint Form 1040 under the §6013(g)/(h) election, and the confirmed "
        f"joint status is read as that election continuing (IRC 6013(g)(3): it \"shall apply to the taxable year for "
        f"which made and to all subsequent taxable years until terminated\") — record "
        f"residency_facts.section_6013_election (true while it remains in effect) to make it a recorded fact."
    )


# When the weighted total falls short of 183 but lands at or above this
# value, the nonresident result reminds the user to recount days and that
# the closer-connection exception exists (dev plan: the engine flags, the
# agent + user decide). 165 weighted days ~= within 10% of the threshold.
_NEAR_183_WEIGHTED = 165
# JR1 review (TR-5): the same band ABOVE the line (183 to 200 weighted days), and a current-year count within
# 3 days under the 31-day prong, carry a "double-check the day counts" note — on a resident answer it stays
# definitive (a documented design choice: the counts as recorded decide), unlike the nonresident band.
_NEAR_183_ABOVE = 201
_NEAR_31_DAYS = 3
DOUBLE_CHECK_PREFIX = "DOUBLE-CHECK THE DAY COUNTS"
DOCUMENTED_DAYS_PREFIX = "DAY COUNTS FROM I-94 HISTORY"

# F and M visas are always students for the exempt-individual rules.
_FM_STATUS_RE = re.compile(r"^[fm](?:\d|\b)")
# J and Q visas split into students vs teachers/trainees by program category.
_JQ_STATUS_RE = re.compile(r"^[jq](?:\d|\b)")
# WORK AUTHORIZATIONS users routinely type in place of the visa status. Under
# IMMIGRATION law (USCIS — not an IRS text; OPT_IS_F1_PREMISE) OPT / STEM OPT /
# cap-gap / CPT are work authorizations of an F-1 (or M-1) student, so the
# person's status, and with it the exempt-individual category, is unchanged
# while working (the IRS student rules then decide the year). Before this
# guard existed, a period entered as bare 'OPT' matched no prefix, its days
# silently counted toward the SPT, and classify() flipped nonresident→resident
# on a wording difference ('F-1 OPT' vs 'OPT', identical facts). "practical
# training" catches the spelled-out forms (Optional/Curricular Practical
# Training); \b keeps 'opt' from firing inside ordinary words.
_WORK_AUTH_RE = re.compile(r"\b(?:opt|cpt|cap[- ]gap|practical training)\b")
# Statuses that, under immigration law, can only FOLLOW earlier U.S. study (JR1, P-043 — TIMELINE_STARTS_ON_OPT):
# OPT, STEM OPT and cap-gap. CPT is left out: its prerequisite was not read.
_FOLLOWS_STUDY_RE = re.compile(r"\b(?:opt|cap[- ]gap|optional practical training)\b")
# Foreign government-related A/G visas (exempt with no year limit; v1 rejects
# them prescriptively, except A-3/G-5 which are NOT exempt and count normally).
_AG_STATUS_RE = re.compile(r"^([ag])\s*-?\s*([1-5])\b")

# DS-2019 box-4 program categories that Pub 519 buckets as teachers/trainees.
_TEACHER_TRAINEE_KEYWORDS = (
    "teacher",
    "trainee",
    "researcher",
    "research scholar",
    "scholar",
    "professor",
    "intern",
    "physician",
    "specialist",
    "au pair",
    "camp counselor",
    "summer work",
)


class _Period(NamedTuple):
    """A normalized visa period plus its exempt-individual category (None = days count)."""

    status: str
    start: date
    end: date | None  # None while the period is still ongoing
    category: ExemptCategory | None
    sub_status: str | None = None  # the profile's VisaPeriod.sub_status ('opt', 'stem_opt', 'cap_gap', ...), if given


class SPTResult(BaseModel):
    """Outcome of the substantial presence test for one target year."""

    model_config = ConfigDict(extra="forbid")

    target_year: int
    meets_spt: bool = Field(description="True when BOTH the 31-day and the 183-weighted-day prongs are met.")
    meets_31_day_test: bool
    meets_183_day_test: bool
    days_current_year: int
    days_first_preceding_year: int
    days_second_preceding_year: int
    weighted_days: float = Field(description="Exact weighted total as a float, for display only.")
    weighted_days_exact: str = Field(description="Exact weighted total, e.g. '180' or '182 2/3' — never rounded.")
    inputs: dict[str, Any] = Field(description="Echo of the inputs this result was computed from.")
    work: str = Field(description="The day-count arithmetic, shown step by step.")
    citations: list[Citation]


class ExemptYearRecord(BaseModel):
    """One calendar year's exempt-individual evaluation."""

    model_config = ConfigDict(extra="forbid")

    year: int
    exempt: bool
    categories: list[ExemptCategory] = Field(
        default_factory=list,
        description="Categories under which the exemption applies this year (empty when exempt=False).",
    )
    coverage: ExemptCoverage | None = Field(
        default=None,
        description=(
            "'full_year' when exempt periods cover the entire declared status timeline for the year "
            "(all days present are excluded); 'partial_year' when only part is covered; None when not exempt."
        ),
    )
    reason: str


class ExemptYearsResult(BaseModel):
    """Which calendar years' presence days are excluded from the SPT, and why."""

    model_config = ConfigDict(extra="forbid")

    target_year: int
    records: list[ExemptYearRecord] = Field(
        description="One record per calendar year with any F/J/M/Q-category period, earliest through target_year."
    )
    fully_exempt_years: list[int] = Field(
        description="Years whose presence days are excluded entirely from the SPT."
    )
    partially_exempt_years: list[int] = Field(
        description="Years where only days inside the exempt period(s) are excluded — per-year totals cannot be split."
    )
    exempt_period_days: dict[int, int] = Field(
        default_factory=dict,
        description=(
            "For each exempt calendar year, how many calendar days the qualifying exempt period(s) cover — "
            "the rest of the year is the most that can count toward the SPT (partial-year cap)."
        ),
    )
    inputs: dict[str, Any] = Field(description="Echo of the inputs this result was computed from.")
    work: str
    citations: list[Citation]


ReturnForm = Literal["1040", "1040-NR", "dual_status", "undetermined"]


class FirstYearChoiceStatus(BaseModel):
    """Pub 519's First-Year Choice (IRC 7701(b)(4)) for one year — refused until it can be made (JR1, P-043).

    The residency engine never assembles the choice: it makes the year a dual-status year (a resident only from the
    first day of the qualifying 31-day period), so ``supported`` is always False here. ``available`` says whether
    the conditions the engine CAN check hold; the rest (31 days in a row, the 75% test, no choice for the prior
    year) are the agent's and the user's to confirm from the travel history — for TY2025 calc op
    ``first_year_choice`` checks them on the I-94 stays, and only the user's explicit decision (elect=true) makes
    it an election (P-045 audit). ``unsupported_reason`` says which.
    """

    model_config = ConfigDict(extra="forbid")

    target_year: int
    available: bool = Field(
        description=(
            "False = REFUSED here (refused_reason says why: the following year's substantial presence test is "
            "not met or not recorded, fewer than 31 countable days, the test already met, a prior-year resident). "
            "True = the conditions the engine can check hold; the choice is still NOT made or assembled here "
            "(supported False) — for TY2025 calc op first_year_choice works it and never elects for the user."
        )
    )
    refused_reason: str | None = None
    following_year_spt_met: bool | None = Field(
        default=None, description="The substantial presence test for target_year + 1; None = its days were not given."
    )
    conditions: str = Field(description="Pub 519 (2025) pp. 10-11's conditions and filing rule, quoted.")
    supported: bool = Field(default=False, description="Always False: the residency engine does not assemble the "
                                                       "dual-status return; unsupported_reason says what does (TY2025: "
                                                       "calc ops first_year_choice and dual_status_return).")
    unsupported_reason: str
    citations: list[Citation]


class ClassificationResult(BaseModel):
    """Federal residency classification candidate — the engine flags, the agent + user decide."""

    model_config = ConfigDict(extra="forbid")

    target_year: int
    classification: Classification
    reasons: list[str]
    inputs: dict[str, Any] = Field(description="Echo of the inputs this classification was computed from.")
    work: str = Field(description="Exempt-year narration, day exclusions, and the SPT arithmetic.")
    citations: list[Citation]
    spt: SPTResult
    exempt_years: ExemptYearsResult
    is_lawful_permanent_resident: bool
    section_6013_election: bool = Field(
        default=False,
        description=(
            "True when the §6013(g)/(h) election was applied: the classification is then 'resident' for the "
            "ENTIRE year (Pub 519 ch. 1), whatever the substantial presence test says."
        ),
    )
    nonresident_may_flip: bool = Field(
        default=False,
        description=(
            "True when the (no-election) answer is 'nonresident' only because a preceding lookback year the "
            "visa timeline covers is missing from days_by_year and counted as 0, AND real presence in it could "
            "bring the weighted total to 183 (the 'may be WRONG' reason). Such an answer is never asserted — "
            "e.g. by the IRC 6013(g)(3) gate on the §6013(g)/(h) election (P-018)."
        ),
    )
    classification_without_election: Classification | None = Field(
        default=None,
        description=(
            "Under the §6013(g)/(h) election, the answer the visa timeline and day counts give WITHOUT it "
            "(None when no facts were given, or when no election was applied). The election reaches "
            "chapter 1 and chapter 24 only (IRC 6013(g)(1)), so THIS is the classification calc op "
            "employee_fica takes, and it decides the election's precondition (a U.S. citizen or resident "
            "spouse at year end)."
        ),
    )
    prior_year_resident: bool | None = Field(
        default=None,
        description=(
            "The prior-year residency fact this classification used (JF5b, P-018): True = a U.S. resident "
            "during any part of target_year - 1, False = not, None = unknown. On a profile it comes from "
            "PriorFilings.return_forms[target_year - 1] ('1040' / 'dual_status' True, '1040-NR' False, "
            "otherwise None). True with the substantial presence test met = resident from January 1, no "
            "dual-status arrival split (Treas. Reg. 301.7701(b)-4(e)(1)); True with it NOT met = 'nonresident' "
            "with a first-position CONTRADICTION reason, never called definitive."
        ),
    )
    definitive: bool = Field(
        default=True,
        description=(
            "JR1 (P-043): False when the answer could change on a fact not recorded — a missing lookback year "
            "that could flip it, a timeline provably truncated (a first_us_entry before the first period, or a "
            "first period on OPT / STEM OPT / cap-gap), a weighted total within recount range of 183, a "
            "CONTRADICTION with the recorded prior year, an unknown first day present in a possible arrival "
            "year, or a green card with no start date beside visa history in the year. open_questions names "
            "what settles it. Never file on a non-definitive answer."
        ),
    )
    open_questions: list[str] = Field(
        default_factory=list,
        description=(
            "Stable ids of the facts that would settle or complete the answer: 'immigration.visa_timeline', "
            "'immigration.first_us_entry', 'immigration.lpr_start', 'residency.first_day_present', "
            "'residency.days_in_us.<year>'. Some are asked only for a complete record (definitive stays True)."
        ),
    )
    return_form: ReturnForm = Field(
        default="undetermined",
        description=(
            "The federal return this answer leads to: '1040' (resident, or under the §6013(g)/(h) election), "
            "'1040-NR' (a definitive nonresident), 'dual_status' (a split year — not an ordinary return: see "
            "unsupported_reason; TY2025 wage-only years go to calc op dual_status_return) or 'undetermined' (not "
            "definitive)."
        ),
    )
    supported: bool = Field(
        default=True,
        description="False for a dual-status year: the ordinary fill path does not prepare it and no figures are "
                    "computed here. unsupported_reason names the one prepared case (TY2025 wage-only, calc op "
                    "dual_status_return, with its bounds) and the hand-off for everything else.",
    )
    unsupported_reason: str | None = None
    residency_starting_date: str | None = Field(
        default=None,
        description=(
            "A split (dual-status) year's earliest possible residency starting date, ISO — the first countable "
            "day of presence on the timeline, or the green-card start when earlier (Pub 519 pp. 9-10); None "
            "otherwise. The 10-day closer-connection exclusion can move it later; it is not computed."
        ),
    )
    first_year_choice: FirstYearChoiceStatus | None = Field(
        default=None,
        description=(
            "Pub 519's First-Year Choice for target_year (no green card): refused until the following year's "
            "substantial presence test is met, and never assembled (supported False). None for a green-card holder."
        ),
    )


def _fmt_fraction(value: Fraction) -> str:
    """Render a non-negative Fraction as '40', '2/3', or '182 2/3' (never rounded)."""
    if value.denominator == 1:
        return str(value.numerator)
    whole, remainder = divmod(value.numerator, value.denominator)
    if whole == 0:
        return f"{remainder}/{value.denominator}"
    return f"{whole} {remainder}/{value.denominator}"


def _validate_target_year(target_year: Any) -> int:
    if isinstance(target_year, bool) or not isinstance(target_year, int):
        raise ValueError(
            f"target_year must be an int calendar year like 2024, got {type(target_year).__name__} — "
            f"pass the tax year being classified"
        )
    if not 1900 <= target_year <= 2100:
        raise ValueError(
            f"target_year {target_year} is outside 1900..2100 — pass the 4-digit tax year being classified"
        )
    return target_year


def _coerce_year_key(key: Any) -> int:
    if isinstance(key, bool):
        raise ValueError(f"days_by_year key {key!r} is not a calendar year — use int years like 2024")
    if isinstance(key, int):
        year = key
    elif isinstance(key, str) and key.strip().isdigit():
        year = int(key.strip())
    else:
        raise ValueError(
            f"days_by_year key {key!r} is not a calendar year — use int years like 2024 "
            f"(digit strings such as '2024' are also accepted)"
        )
    if not 1900 <= year <= 2100:
        raise ValueError(f"days_by_year year {year} is outside 1900..2100 — use 4-digit calendar years")
    return year


def _normalize_days(days_by_year: Any) -> dict[int, int]:
    if not isinstance(days_by_year, Mapping):
        raise ValueError(
            f"days_by_year must be a mapping of calendar year -> whole days present, e.g. {{2024: 120}} — "
            f"got {type(days_by_year).__name__}"
        )
    out: dict[int, int] = {}
    for key, value in days_by_year.items():
        year = _coerce_year_key(key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(
                f"days_by_year[{year}] must be a whole number of days (int), got {value!r} — "
                f"any partial day of presence counts as a full day (IRS Pub. 519); "
                f"recount whole days from I-94 travel history"
            )
        max_days = 366 if calendar.isleap(year) else 365
        if not 0 <= value <= max_days:
            raise ValueError(
                f"days_by_year[{year}] = {value} is outside 0..{max_days} — {year} has {max_days} days; "
                f"recount days present from I-94 travel history"
            )
        if year in out:
            raise ValueError(
                f"days_by_year has duplicate entries for year {year} (mixed int and string keys) — keep one"
            )
        out[year] = value
    return out


def _coerce_date(value: Any, where: str, *, required: bool) -> date | None:
    if value is None:
        if required:
            raise ValueError(f"{where} is required — provide a datetime.date or an ISO 'YYYY-MM-DD' string")
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError(
                f"{where} = {value!r} is not an ISO date — use 'YYYY-MM-DD' (e.g. '2020-01-15')"
            ) from None
    raise ValueError(
        f"{where} must be a datetime.date or an ISO 'YYYY-MM-DD' string, got {type(value).__name__}"
    )


def is_exempt_category_status(status: str) -> bool:
    """True when ``status`` is an F/J/M/Q exempt-category visa string (IRS Pub. 519).

    Unlike the strict categorizer this never raises: a bare ``"J-1"`` (ambiguous
    between student and teacher/trainee limits) still returns True — either way
    its calendar years need day counts before :func:`classify` can run. A bare
    work-authorization string ('OPT', 'STEM OPT', 'cap-gap', 'CPT') also returns
    True: under immigration law (USCIS, not an IRS text) those are periods of
    F-1/M-1 student status, so intake must collect
    the same day counts — classify() itself will then raise the prescriptive
    rename error rather than silently counting the days.
    """
    normalized = " ".join(status.lower().split())
    return bool(
        _FM_STATUS_RE.match(normalized)
        or _JQ_STATUS_RE.match(normalized)
        or _WORK_AUTH_RE.search(normalized)
    )


def category_not_recorded(status: str, sub_status: str | None = None) -> bool:
    """A J or Q status without a word on what it was for: a student's, or a teacher's or trainee's (IRC 7701(b)(5)(C), (D))."""
    normalized = " ".join(status.lower().split())
    return bool(_JQ_STATUS_RE.match(normalized)) and sub_status != "student" and not any(
        word in normalized for word in ("student", *_TEACHER_TRAINEE_KEYWORDS))


def _categorize_status(status: str, *, index: int) -> ExemptCategory | None:
    """Map a visa status string to its exempt-individual category (None = days count normally)."""
    normalized = " ".join(status.lower().split())
    if _FM_STATUS_RE.match(normalized):
        return "student"
    if _JQ_STATUS_RE.match(normalized):
        if "student" in normalized:
            return "student"
        if any(keyword in normalized for keyword in _TEACHER_TRAINEE_KEYWORDS):
            return "teacher_trainee"
        # J-2 is the family of a J-1 visitor and Q-3 that of a Q-2 one: the visitor's program counts, under the own status.
        own, holder = {"j2": ("J-2", "J-1"), "q3": ("Q-3", "Q-2")}.get(
            normalized[:3].replace("-", "")[:2], (f"{normalized[0].upper()}-1", None))
        whose = f" of the {holder} holder whose family member this is" if holder else ""
        raise ValueError(
            f"visa_periods[{index}] status {status!r} is ambiguous for the exempt-individual rules: J and Q "
            f"visas can be students (up to 5 exempt calendar years, lifetime) or teachers/trainees (the "
            f"2-of-6-preceding-years rule) — IRS Pub. 519. Resubmit with the program category{whose}, e.g. "
            f"'{own} student' or '{own} researcher' / '{own} teacher' / '{own} trainee'"
            + (" (printed in box 4 of Form DS-2019)." if normalized[0] == "j" else ".")
        )
    ag = _AG_STATUS_RE.match(normalized)
    if ag:
        letter, visa_class = ag.group(1), ag.group(2)
        if (letter, visa_class) in (("a", "3"), ("g", "5")):
            return None  # A-3 / G-5 holders are NOT exempt individuals (Pub 519) — days count normally.
        raise ValueError(
            f"visa_periods[{index}] status {status!r}: foreign government-related individuals (A/G visas "
            f"other than A-3/G-5) are exempt individuals with NO calendar-year limit (IRS Pub. 519) and are "
            f"not supported in v1 — exclude those days from days_by_year yourself, record the exclusion in "
            f"RECONCILIATION.md, and resubmit without the A/G period."
        )
    if _WORK_AUTH_RE.search(normalized):
        raise ValueError(
            f"visa_periods[{index}] status {status!r} names a WORK AUTHORIZATION, not a visa status: "
            f"under immigration law (USCIS, not an IRS text) OPT / STEM OPT / cap-gap / CPT are work "
            f"authorizations of an F-1 (or M-1) STUDENT, and the exempt-individual rules (IRS Pub. 519) "
            f"turn on the status. Treating this period as a "
            f"non-student would silently count its days toward the Substantial Presence Test and can "
            f"flip the classification to resident on a wording difference. Resubmit with the underlying "
            f"visa class in the status, e.g. 'F-1 OPT' or 'F-1 STEM OPT' (the class is printed on the "
            f"I-20; an M-1 student's practical training is 'M-1 OPT')."
        )
    return None


def _pick(raw: Any, key: str) -> Any:
    if isinstance(raw, Mapping):
        return raw.get(key)
    return getattr(raw, key, None)


def _normalize_periods(visa_periods: Any, *, categories: bool = True) -> list[_Period]:
    """The periods, checked. Without ``categories`` only their dates are wanted, and a status that has none is no error."""
    if isinstance(visa_periods, (str, bytes)) or not isinstance(visa_periods, Iterable):
        raise ValueError(
            f"visa_periods must be a list of periods shaped like "
            f"{{'status': 'F-1', 'start': date(2020, 1, 15), 'end': None}} — got {type(visa_periods).__name__}"
        )
    out: list[_Period] = []
    for index, raw in enumerate(visa_periods):
        status = _pick(raw, "status")
        if not isinstance(status, str) or not status.strip():
            raise ValueError(
                f"visa_periods[{index}] needs a non-empty string 'status' "
                f"(e.g. 'F-1', 'J-1 researcher', 'H-1B') — got {status!r}"
            )
        status = status.strip()
        start = _coerce_date(_pick(raw, "start"), f"visa_periods[{index}].start", required=True)
        end = _coerce_date(_pick(raw, "end"), f"visa_periods[{index}].end", required=False)
        assert start is not None  # required=True guarantees it
        if end is not None and end < start:
            raise ValueError(
                f"visa_periods[{index}] ('{status}') has end {end.isoformat()} before start "
                f"{start.isoformat()} — swap or fix the dates; use end=None while the period is ongoing"
            )
        sub_status = _pick(raw, "sub_status")
        # A bare "J-1" with "student" recorded as what the person did is the 'J-1 student' the categories ask for.
        said = f"{status} student" if sub_status == "student" and _JQ_STATUS_RE.match(status.lower()) else status
        out.append(_Period(status=status, start=start, end=end,
                           category=_categorize_status(said, index=index) if categories else None,
                           sub_status=sub_status if isinstance(sub_status, str) else None))
    return out


def _ordinals_in_year(period: _Period, year: int) -> range:
    """Day ordinals of ``year`` covered by ``period`` (empty range when no overlap)."""
    year_start = date(year, 1, 1).toordinal()
    year_end = date(year, 12, 31).toordinal()
    start = max(period.start.toordinal(), year_start)
    end = min((period.end or date.max).toordinal(), year_end)
    return range(start, end + 1) if end >= start else range(0)


def _union_ordinals(periods: Iterable[_Period], year: int) -> set[int]:
    covered: set[int] = set()
    for period in periods:
        covered.update(_ordinals_in_year(period, year))
    return covered


def most_days(visa_periods: Iterable[Any], year: int, first_day: date | None = None) -> int:
    """The most days of ``year`` that the declared periods leave room for, none of them before ``first_day``."""
    days = _union_ordinals(_normalize_periods(visa_periods, categories=False), year)
    return len(days) if first_day is None else sum(day >= first_day.toordinal() for day in days)


def _clipped_span(period: _Period, year: int) -> str:
    year_start, year_end = date(year, 1, 1), date(year, 12, 31)
    start = max(period.start, year_start)
    end = min(period.end or year_end, year_end)
    return f"{start.isoformat()}..{end.isoformat()}"


def _statuses(periods: Iterable[_Period]) -> str:
    return ", ".join(sorted({p.status for p in periods}))


def _year_list(years: Iterable[int]) -> str:
    return ", ".join(str(y) for y in years)


def _days_in_year(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


def _serialize_periods(periods: Iterable[_Period]) -> list[dict[str, Any]]:
    """JSON-clean echo of the visa timeline for result ``inputs``."""
    return [
        {"status": p.status, "start": p.start.isoformat(), "end": p.end.isoformat() if p.end else None}
        for p in periods
    ]


def _dedup_citations(citations: Iterable[Citation]) -> list[Citation]:
    out: list[Citation] = []
    for citation in citations:
        if citation not in out:
            out.append(citation)
    return out


def substantial_presence_test(days_by_year: Mapping[Any, int], target_year: int) -> SPTResult:
    """Run the substantial presence test for ``target_year`` (IRS Pub. 519).

    ``days_by_year`` maps calendar years to whole days physically present in
    the US (years absent from the mapping count as 0 days — never silently:
    a missing preceding year is called out in ``work``, with a flip warning
    when real counts for it could change a not-met result). The test is met
    when the taxpayer was present at least 31 days during ``target_year``
    AND the weighted 3-year total — all current-year days, plus 1/3 of the
    first preceding year's days, plus 1/6 of the second preceding year's
    days — is at least 183. Fractions are exact and never rounded: Pub 519's
    own example (120 days in each of three years) totals exactly 180 and
    fails the test.

    Days passed here must already exclude exempt-individual days — use
    :func:`classify` to apply the exempt-year rules first.
    """
    year = _validate_target_year(target_year)
    days = _normalize_days(days_by_year)
    current = days.get(year, 0)
    first_preceding = days.get(year - 1, 0)
    second_preceding = days.get(year - 2, 0)
    weighted_first = Fraction(first_preceding, 3)
    weighted_second = Fraction(second_preceding, 6)
    weighted = current + weighted_first + weighted_second
    meets_31 = current >= 31
    meets_183 = weighted >= 183
    meets = meets_31 and meets_183
    work = (
        f"SPT {year}: {current} ({year}) + {first_preceding}/3 = {_fmt_fraction(weighted_first)} ({year - 1}) "
        f"+ {second_preceding}/6 = {_fmt_fraction(weighted_second)} ({year - 2}) "
        f"= {_fmt_fraction(weighted)} weighted days (fractions kept exact, never rounded). "
        f"31-day test: {current} {'>= 31 -> met' if meets_31 else '< 31 -> NOT met'}. "
        f"183-day test: {_fmt_fraction(weighted)} {'>= 183 -> met' if meets_183 else '< 183 -> NOT met'}. "
        f"Substantial presence test {'MET' if meets else 'NOT met'} for {year}."
    )
    # Never treat missing preceding years as 0 SILENTLY: say so in the work, and
    # when the not-met conclusion could flip on those years' real counts, say that.
    missing_preceding = sorted(y for y in (year - 1, year - 2) if y not in days)
    if missing_preceding:
        yl = _year_list(missing_preceding)
        plural = "s" if len(missing_preceding) > 1 else ""
        work += f" NOTE: days for {yl} not provided — treated as 0."
        if meets_31 and not meets_183:
            work += (
                f" If you were present in the US during {yl}, the weighted total is understated and this "
                f"NOT-met result may flip to met (resident) — provide the day count{plural} for {yl} "
                f"(0 is a valid answer for a year spent entirely outside the US)."
            )
        else:
            work += (
                f" Provide the actual count{plural} if you were in the US then "
                f"(0 is a valid answer for a year spent entirely outside the US)."
            )
    return SPTResult(
        target_year=year,
        meets_spt=meets,
        meets_31_day_test=meets_31,
        meets_183_day_test=meets_183,
        days_current_year=current,
        days_first_preceding_year=first_preceding,
        days_second_preceding_year=second_preceding,
        weighted_days=float(weighted),
        weighted_days_exact=_fmt_fraction(weighted),
        inputs={"days_by_year": days, "target_year": year},
        work=work,
        citations=[CITATION_SPT],
    )


def _exempt_individual_years(
    periods: list[_Period],
    target_year: int,
    days_by_year: Mapping[int, int] | None = None,
) -> ExemptYearsResult:
    category_periods = [p for p in periods if p.category is not None]
    has_students = any(p.category == "student" for p in category_periods)
    has_teachers = any(p.category == "teacher_trainee" for p in category_periods)

    records: list[ExemptYearRecord] = []
    fully_exempt: list[int] = []
    partially_exempt: list[int] = []
    exempt_period_days: dict[int, int] = {}
    exempt_year_set: set[int] = set()  # calendar years exempt under ANY category, in chronological order
    work_lines: list[str] = []

    if category_periods:
        first_year = min(p.start.year for p in category_periods)
        for year in range(first_year, target_year + 1):
            students = [
                p for p in category_periods if p.category == "student" and _ordinals_in_year(p, year)
            ]
            teachers = [
                p for p in category_periods if p.category == "teacher_trainee" and _ordinals_in_year(p, year)
            ]
            if not students and not teachers:
                continue

            # Pub 519: an exempt individual is someone temporarily IN the US
            # on an F/J/M/Q visa — with ZERO days of presence the person was
            # never exempt for any part of the year, so it consumes neither
            # the student 5-year limit nor the teacher 2-of-6 lookback.
            if days_by_year is not None:
                statuses_label = _statuses(students + teachers)
                if year not in days_by_year:
                    raise ValueError(
                        f"the visa timeline has an exempt-category period ({statuses_label}) overlapping "
                        f"{year} but days_by_year has no entry for {year} — whether {year} counts toward "
                        f"the exempt-individual limits depends on actual US presence (with zero days "
                        f"present you were never an exempt individual for any part of {year}, IRS Pub. "
                        f"519); add {year} to days_by_year with the days present that year (0 is a valid "
                        f"answer for a year spent entirely outside the US)"
                    )
                if days_by_year[year] == 0:
                    record = ExemptYearRecord(
                        year=year,
                        exempt=False,
                        categories=[],
                        coverage=None,
                        reason=(
                            f"not an exempt-individual year despite the {statuses_label} period(s): "
                            f"days_by_year reports 0 days of US presence in {year}, so you were not an "
                            f"exempt individual for any part of {year} — the year counts toward neither "
                            f"the student lifetime-5 limit nor the teacher/trainee 2-of-6 lookback "
                            f"(IRS Pub. 519: an exempt individual is someone temporarily present in the US)"
                        ),
                    )
                    records.append(record)
                    work_lines.append(f"{record.year}: {record.reason}")
                    continue

            qualifying: list[_Period] = []
            categories: list[ExemptCategory] = []
            reason_bits: list[str] = []

            if students:
                prior = sorted(y for y in exempt_year_set if y < year)
                if len(prior) < 5:
                    qualifying.extend(students)
                    categories.append("student")
                    reason_bits.append(
                        f"student exemption applies ({_statuses(students)}): exempt calendar year "
                        f"#{len(prior) + 1} of the lifetime 5 — any part of a calendar year counts as a "
                        f"whole year (IRS Pub. 519)"
                    )
                else:
                    reason_bits.append(
                        f"student exemption does NOT apply ({_statuses(students)}): already exempt for any "
                        f"part of 5 calendar years ({_year_list(prior)}) — Pub 519 ends the student "
                        f"exemption after 5 calendar years unless the taxpayer establishes to the IRS that "
                        f"they do not intend to reside permanently in the US (not worked here: the days are "
                        f"COUNTED; a claim is a position for a paid preparer — see the STUDENT LIMIT reason)"
                    )
            if teachers:
                lookback = sorted(y for y in exempt_year_set if year - 6 <= y <= year - 1)
                if len(lookback) < 2:
                    qualifying.extend(teachers)
                    categories.append("teacher_trainee")
                    reason_bits.append(
                        f"teacher/trainee exemption applies ({_statuses(teachers)}): exempt for any part of "
                        f"only {len(lookback)} ({_year_list(lookback) or 'none'}) of the 6 preceding "
                        f"calendar years — under the 2-of-6 limit (IRS Pub. 519)"
                    )
                else:
                    reason_bits.append(
                        f"teacher/trainee exemption does NOT apply ({_statuses(teachers)}): exempt as a "
                        f"teacher, trainee, or student for any part of {len(lookback)} of the 6 preceding "
                        f"calendar years ({_year_list(lookback)}) — Pub 519 allows the exemption only when "
                        f"that count is below 2 (a foreign-employer-compensation exception exists but is not "
                        f"modeled in v1; if it applies, exclude those days from days_by_year yourself and "
                        f"record the position in RECONCILIATION.md)"
                    )

            if qualifying:
                exempt_year_set.add(year)
                exempt_days = _union_ordinals(qualifying, year)
                exempt_period_days[year] = len(exempt_days)
                all_period_days = _union_ordinals(periods, year)
                coverage: ExemptCoverage = "full_year" if exempt_days == all_period_days else "partial_year"
                if coverage == "full_year":
                    fully_exempt.append(year)
                    reason_bits.append(
                        f"the exempt period(s) cover the whole declared status timeline in {year}, so ALL "
                        f"days present in {year} are excluded from the SPT"
                    )
                else:
                    partially_exempt.append(year)
                    spans = ", ".join(_clipped_span(p, year) for p in qualifying)
                    reason_bits.append(
                        f"the exempt period(s) cover only part of {year} ({spans}); only days present "
                        f"during the exempt part are excluded from the SPT"
                    )
                record = ExemptYearRecord(
                    year=year, exempt=True, categories=categories, coverage=coverage,
                    reason="; ".join(reason_bits),
                )
            else:
                record = ExemptYearRecord(
                    year=year, exempt=False, categories=[], coverage=None, reason="; ".join(reason_bits)
                )
            records.append(record)
            work_lines.append(f"{record.year}: {record.reason}")

    if not category_periods:
        work = (
            "No F, J, M, or Q exempt-category periods in the visa timeline — no days are excluded from "
            "the SPT as an exempt individual (IRS Pub. 519)."
        )
    else:
        work = "\n".join(
            [f"Exempt-individual analysis through {target_year}:"] + [f"  {line}" for line in work_lines]
        )

    citations: list[Citation] = []
    if has_students:
        citations.append(CITATION_EXEMPT_STUDENT)
    if has_teachers:
        citations.append(CITATION_EXEMPT_TEACHER)

    return ExemptYearsResult(
        target_year=target_year,
        records=records,
        fully_exempt_years=fully_exempt,
        partially_exempt_years=partially_exempt,
        exempt_period_days=exempt_period_days,
        inputs={
            "visa_periods": _serialize_periods(periods),
            "days_by_year": dict(days_by_year) if days_by_year is not None else None,
            "target_year": target_year,
        },
        work=work,
        citations=citations,
    )


def exempt_individual_years(
    visa_periods: Iterable[Any],
    target_year: int,
    days_by_year: Mapping[Any, int] | None = None,
) -> ExemptYearsResult:
    """Determine which calendar years' presence days the SPT must exclude, and why.

    Applies the two Pub 519 exempt-individual limits chronologically from the
    first F/J/M/Q period through ``target_year``:

    * **Students (F/J/M/Q)**: exempt for a LIFETIME total of 5 calendar
      years; any partial calendar year consumes a whole year. Years exempt
      under ANY category (teacher, trainee, or student) count toward the 5.
    * **Teachers/trainees (J/Q non-students)**: exempt unless exempt as a
      teacher, trainee, OR student for any part of 2 of the 6 preceding
      calendar years.

    ``visa_periods`` rows need ``status`` (e.g. ``"F-1"``, ``"J-1
    researcher"``, ``"H-1B"``), ``start``, and ``end`` (``None`` while
    ongoing) — dicts or ``schemas.profile.VisaPeriod``-shaped objects both
    work. Bare ``"J-1"``/``"Q-1"`` is rejected with instructions to add the
    DS-2019 program category, because students and teachers follow
    different limits.

    ``days_by_year`` (optional, recommended): calendar year -> whole days
    physically present in the US. When supplied, a category-period year
    with ZERO days of presence consumes no exempt year (with no US presence
    the person was never an exempt individual for any part of that year —
    Pub 519), and a category-period year MISSING from the mapping is
    rejected with instructions to supply its count (0 is a valid answer).
    Without it, presence is ASSUMED for every category-period year — pass
    the day counts whenever they are known (:func:`classify` always does).
    """
    year = _validate_target_year(target_year)
    periods = _normalize_periods(visa_periods)
    days = _normalize_days(days_by_year) if days_by_year is not None else None
    return _exempt_individual_years(periods, year, days)


def _mid_year_category_changes(periods: list[_Period], target_year: int) -> list[tuple[_Period, _Period]]:
    """Status changes inside target_year that cross an exempt-category boundary.

    Only ADJACENT periods pair (the earlier one ends the day before, or overlaps, the later one's start):
    across a gap the person was not in that earlier status in the year at all (JR1: IRS Example 9 — an F-1
    period that ended in 2023 and a J-1 period from 08-01-2024 are not a 2024 status change)."""
    jan1 = date(target_year, 1, 1)
    ordered = sorted(periods, key=lambda p: (p.start, p.end or date.max))
    return [
        (previous, current)
        for previous, current in zip(ordered, ordered[1:])
        if current.start.year == target_year and current.start > jan1 and previous.category != current.category
        and (previous.end is None or (current.start - previous.end).days <= 1)
    ]


def _exempt_ordinals(periods: list[_Period], year: int, exempt: ExemptYearsResult) -> set[int]:
    """Day ordinals of ``year`` that are exempt-individual days (the qualifying periods of an exempt year)."""
    record = next((r for r in exempt.records if r.year == year and r.exempt), None)
    if record is None:
        return set()
    return _union_ordinals([p for p in periods if p.category in record.categories], year)


def _normalize_stays(stays: Iterable[Any] | None) -> list[tuple[date, date]]:
    """``stays`` as (first day, last day) pairs, both days present."""
    out: list[tuple[date, date]] = []
    for index, raw in enumerate(stays or ()):
        try:
            first, last = raw
        except (TypeError, ValueError):
            raise ValueError(f"stays[{index}] must be a (first day, last day) pair") from None
        a = _coerce_date(first, f"stays[{index}] first day", required=True)
        b = _coerce_date(last, f"stays[{index}] last day", required=True)
        assert a is not None and b is not None
        if b < a:
            raise ValueError(f"stays[{index}] ends before it starts")
        out.append((a, b))
    return out


def _present_by_year(stays: list[tuple[date, date]], days: Mapping[int, int]) -> dict[int, set[int]]:
    """Day ordinals present, for each year whose recorded count is exactly what the stays give. Another count (the
    person's own, or one from I-94 history) wins over the stays, which then do not say which days it means."""
    if not stays:
        return {}
    out: dict[int, set[int]] = {}
    for year, count in days.items():
        jan1, dec31 = date(year, 1, 1).toordinal(), date(year, 12, 31).toordinal()
        present: set[int] = set()
        for first, last in stays:
            present.update(range(max(first.toordinal(), jan1), min(last.toordinal(), dec31) + 1))
        if len(present) == count:
            out[year] = present
    return out


def _countable_range(
    periods: list[_Period], year: int, reported: int, exempt: ExemptYearsResult, present: set[int] | None, *,
    truncated: bool,
) -> tuple[int, int]:
    """The fewest and the most days of a partially exempt year that can count.

    Pub 519 (2025) p. 5, Days of Presence: "Do not count the following as days of presence in the United States
    for the substantial presence test. ... Days you are an exempt individual." With the days present known
    (``present``) they are counted one by one. A total alone cannot be split: at most the non-exempt days the periods
    cover, plus any reported day no period covers at all; at least what is left when every exempt day was spent here.
    Days outside every period have no known status, so they are in the most and not in the fewest. A provably
    truncated timeline does not bound the days, so there the whole non-exempt span can count."""
    exempt_days = _exempt_ordinals(periods, year, exempt)
    covered = _union_ordinals(periods, year)
    if present is not None:
        counted = present - exempt_days
        return len(counted & covered), len(counted)
    ceiling = _days_in_year(year) - len(exempt_days)
    if truncated:
        return max(0, reported - len(exempt_days)), min(reported, ceiling)
    outside = max(0, reported - len(covered))
    most = min(reported, ceiling, len(covered - exempt_days) + outside)
    return min(most, max(0, reported - len(exempt_days) - outside)), most


class _StartFacts(NamedTuple):
    """Where the residency starting date can fall in a year (JR1, P-043)."""

    first_covered: date | None     # the first day of the year a declared period covers
    first_countable: date | None   # the first covered day that is not an exempt-individual day
    start: date | None             # the earliest possible starting date: first_countable, moved by first_day_present
    exempt_first: bool             # exempt days come before the first countable day
    exempt_after: bool             # exempt days come after the first countable day (IRS Example 10)


def _start_facts(
    periods: list[_Period], year: int, exempt: ExemptYearsResult, first_present: date | None,
    present: set[int] | None = None,
) -> _StartFacts:
    covered = sorted(_union_ordinals(periods, year))
    exempt_days = _exempt_ordinals(periods, year, exempt)
    countable = [o for o in covered if o not in exempt_days]
    first_countable = date.fromordinal(countable[0]) if countable else None
    start = first_countable
    if first_present is not None and countable and first_present.toordinal() > countable[0]:
        later = [o for o in countable if o >= first_present.toordinal()]
        start = date.fromordinal(later[0]) if later else first_present
    if present is not None:
        # Pub 519 (2025) pp. 9-10: "your residency starting date is generally the first day you are present in the
        # United States during that calendar year", exempt days not being days of presence. A day abroad is not one.
        here = [o for o in countable if o in present]
        start = date.fromordinal(here[0]) if here else start
    return _StartFacts(
        first_covered=date.fromordinal(covered[0]) if covered else None,
        first_countable=first_countable,
        start=start,
        exempt_first=bool(exempt_days) and bool(countable) and min(exempt_days) < countable[0],
        exempt_after=bool(exempt_days) and bool(countable) and max(exempt_days) > countable[0],
    )


def _split_triggers(periods: list[_Period], year: int, facts: _StartFacts, first_present: date | None) -> list[str]:
    """Plain-language facts that put the residency starting date after January 1 (JR1, P-043)."""
    jan1 = date(year, 1, 1)
    triggers: list[str] = []
    if facts.first_covered is not None and facts.first_covered > jan1:
        triggers.append(
            f"Your first status period in {year} starts {facts.first_covered.isoformat()}: on the declared timeline "
            f"you were not in the US earlier in {year}, so the residency starting date is on or after that day and "
            f"the part of {year} before it is a nonresident period — whatever earlier periods the timeline holds "
            f"(IRS Example 9: an F-1 student who left in 2023 and returned as a J-1 researcher on 08-01-2024 — "
            f"\"D's residency starting date is 08-01-2024\" and \"2024: D is a dual-status individual and will file a "
            f"dual-status income tax return.\")."
        )
    if facts.exempt_first and facts.first_countable is not None and facts.first_countable > jan1:
        triggers.append(
            f"You were an exempt individual early in {year}: days while exempt are not days of presence, so the "
            f"residency starting date is the first day you were present after the exempt part — on or after "
            f"{facts.first_countable.isoformat()} (IRS 'Residency starting and ending dates': \"such an individual’s "
            f"residency starting date under the substantial presence test may be later than when the “exempt "
            f"individual” arrived in the United States\")."
        )
        for previous, current in _mid_year_category_changes(periods, year):
            if previous.category is not None and current.category is None:
                triggers.append(
                    f"Your status changed from {previous.status} to {current.status} on {current.start.isoformat()}, "
                    f"partway through {year} — the exempt-to-non-exempt change of the classic dual-status year "
                    f"(e.g. F-1 -> H-1B)."
                )
    if first_present is not None and first_present > jan1:
        triggers.append(
            f"Your first day present in the US in {year} was {first_present.isoformat()} (first_day_present), so the "
            f"residency starting date is on or after it. {FIRST_YEAR_OF_RESIDENCY}"
        )
    return triggers


def _exempt_after_note(year: int) -> str:
    """The ending-date default when the exempt part of the year comes after residency began (IRS Example 10)."""
    return (
        f"Part of {year} was exempt-individual time AFTER the residency starting date: an exempt individual is not "
        f"\"present\" for the residency ending date, but by default that date is still December 31 of {year} — an "
        f"earlier one needs a foreign tax home and a closer connection for the rest of the year (not computed). IRS "
        f"Example 10 (a J-1 researcher who became an F-1 student on 08-10-2024): \"M's residency starting date is "
        f"01-01-2024\", \"M’s residency ending date was 12-31-2024\", and \"2024: M will file Form 1040 as a U.S. "
        f"resident.\""
    )


def _truncation_evidence(periods: list[_Period], first_entry: date | None, year: int) -> list[str]:
    """POSITIVE evidence the declared timeline leaves out earlier U.S. time (JR1, P-043); [] when none.

    (a) the first U.S. entry is before the first declared period, in an earlier calendar year or in a year the
    lookback reaches (a few days inside an already-covered older year change no count); (b) the first declared
    period is OPT / STEM OPT / cap-gap, which (immigration law, USCIS) only follows earlier study."""
    if not periods:
        return []
    earliest = min(p.start for p in periods)
    first = [p for p in periods if p.start == earliest]
    out: list[str] = []
    if first_entry is not None and first_entry < earliest and (
        first_entry.year < earliest.year or earliest.year >= year - 2
    ):
        out.append(
            f"your first U.S. entry ({first_entry.isoformat()}) is before the first declared period "
            f"({first[0].status} from {earliest.isoformat()})"
        )
    opt = next((p for p in first if p.sub_status in ("opt", "stem_opt", "cap_gap")
                or _FOLLOWS_STUDY_RE.search(" ".join(p.status.lower().split()))), None)
    if opt is not None:
        out.append(
            f"the first declared period is {opt.status} (from {opt.start.isoformat()}), and {TIMELINE_STARTS_ON_OPT}"
        )
    return out


def _truncation_could_flip(days: dict[int, int], year: int) -> bool:
    """With the timeline truncated, could earlier U.S. time make this year's SPT met? Upper bound: every
    reported day countable (earlier exempt years can use up the exemption) and a lookback year with no count
    at its full length. The 31-day prong still binds on the reported current-year count."""
    current = days.get(year, 0)
    if current < 31:
        return False
    potential = (
        Fraction(current)
        + Fraction(days.get(year - 1, _days_in_year(year - 1)), 3)
        + Fraction(days.get(year - 2, _days_in_year(year - 2)), 6)
    )
    return potential >= 183


FIRST_YEAR_CHOICE_RULES = (
    "Pub 519 (2025) pp. 10-11, First-Year Choice (written for 2025; each later year moves by one): \"If you do not "
    "meet either the green card test or the substantial presence test for 2024 or 2025 and you did not choose to be "
    "treated as a resident for part of 2024, but you meet the substantial presence test for 2026, you can choose to "
    "be treated as a U.S. resident for part of 2025.\" You must \"Be present in the United States for at least 31 "
    "days in a row in 2025\" and \"for at least 75% of the number of days beginning with the first day of the "
    "31-day period and ending with the last day of 2025. For purposes of this 75% requirement, you can treat up to 5 "
    "days of absence from the United States as days of presence in the United States.\" \"When counting the days of "
    "presence in (1) and (2) above, do not count the days you were in the United States under any of the exceptions "
    "discussed earlier under Days of Presence in the United States\" (exempt-individual days do not count). The "
    "residency starting date \"is the first day of the earliest 31-day period (described in (1) above) that you use "
    "to qualify for the choice.\" \"You cannot file Form 1040 or 1040-SR or the statement until you meet the "
    "substantial presence test for 2026. If you have not met the test for 2026 as of April 15, 2026, you can request "
    "an extension of time for filing your 2025 Form 1040 or 1040-SR until a reasonable period after you have met "
    "that test.\" \"You should pay with this extension the amount of tax you expect to owe for 2025 figured as if "
    "you were a nonresident alien the entire year.\" \"Once you make the first-year choice, you may not revoke it "
    "without the approval of the IRS.\""
)
FIRST_YEAR_CHOICE_UNSUPPORTED = (
    "The First-Year Choice makes the year a dual-status year (a nonresident before the first day of the qualifying "
    "31-day period, a resident from it); the residency engine neither makes the choice nor computes split-year "
    "figures. For TY2025 (P-045 audit): calc op first_year_choice works the conditions on the I-94 stays, the "
    "residency starting date, the statement DRAFT and the timing, and NEVER elects — only the user's explicit decision "
    "(elect=true on an available result) does; calc op dual_status_return then prepares the resulting dual-status "
    "year only inside its wage-only bounds. Without the choice the year stays a nonresident year (Form 1040-NR). "
    "Anything outside those bounds is NOT SUPPORTED by taxfill: use a paid preparer or follow Pub 519 by hand."
)


def first_year_choice_unsupported_reason(year: int) -> str:
    """The FirstYearChoiceStatus.unsupported_reason for ``year``: the TY2025 bounded text, or NOT SUPPORTED."""
    if year == 2025:
        return FIRST_YEAR_CHOICE_UNSUPPORTED
    return (
        f"NOT SUPPORTED by taxfill: the First-Year Choice for {year} makes it a dual-status year (a nonresident before "
        f"the first day of the qualifying 31-day period, a resident after it); calc ops first_year_choice and "
        f"dual_status_return work TY2025 only, so neither the choice nor the return is worked for {year} — use a paid "
        f"preparer or follow Pub 519 by hand."
    )


def _fyc_window_possible(
    periods: list[_Period], year: int, exempt: ExemptYearsResult, countable_current: int, present: set[int] | None = None,
) -> bool:
    """Could the First-Year Choice's presence conditions hold on this timeline (JR1 review, TR-9)? Pub 519 (2025)
    p. 10: "at least 31 days in a row" and "at least 75% of the number of days beginning with the first day of
    the 31-day period and ending with the last day of 2025", treating "up to 5 days of absence" as presence;
    exempt-individual days do not count. An upper bound: presence on every non-exempt day the declared periods
    cover, and never more than the countable days reported. When the count is more than the periods cover the
    timeline does not bound it, so the conditions are not ruled out. With the days ``present`` known, the
    conditions are worked on those days."""
    exempt_days = _exempt_ordinals(periods, year, exempt)
    countable = sorted((_union_ordinals(periods, year) if present is None else present) - exempt_days)
    if countable_current > len(countable):
        return True
    dec31 = date(year, 12, 31).toordinal()
    run = 0
    runs: dict[int, int] = {}   # ordinal -> length of the run of consecutive countable days starting there
    for o in reversed(countable):
        run = run + 1 if (o + 1) in runs else 1
        runs[o] = run
    for index, start in enumerate(countable):
        if runs[start] < 31:
            continue
        window = dec31 - start + 1
        present = min(len(countable) - index, countable_current)
        if 4 * min(window, present + 5) >= 3 * window:
            return True
    return False


def _first_year_choice(
    periods: list[_Period], days: dict[int, int], year: int, *, countable_current: int, spt_met: bool,
    prior_resident: bool | None, following: int | None, exempt: ExemptYearsResult,
    stays: list[tuple[date, date]], present: set[int] | None,
) -> FirstYearChoiceStatus:
    """The First-Year Choice for ``year`` on these facts — refused unless it can be made (JR1, P-043)."""
    nxt = year + 1
    met: bool | None = None
    refused: str | None = None
    if spt_met:
        refused = (
            f"not applicable — the substantial presence test is met for {year} (the choice is for a year in which "
            f"neither test is met)."
        )
    elif prior_resident is True:
        refused = FIRST_YEAR_CHOICE_BARRED
    elif countable_current < 31:
        refused = (
            f"only {countable_current} countable day(s) in {year} — the choice needs \"at least 31 days in a row\", "
            f"and exempt-individual days do not count toward them."
        )
    elif not _fyc_window_possible(periods, year, exempt, countable_current, present):
        refused = (
            f"the visa timeline leaves no qualifying period in {year}: the choice needs \"at least 31 days in a "
            f"row\" and presence on \"at least 75% of the number of days beginning with the first day of the 31-day "
            f"period and ending with the last day of\" the year (up to 5 days of absence count as presence; "
            f"exempt-individual days do not count), and even presence on every non-exempt day the declared periods "
            f"cover falls short of that."
        )
    elif following is None:
        refused = (
            f"the substantial presence test for {nxt} is not recorded (following_year_days) — Pub 519: \"You cannot "
            f"file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for 2026\" "
            f"(for {year}, the test for {nxt}). Until it is met the return is a nonresident's; an extension (Form 4868) "
            f"is the way to wait, paying \"figured as if you were a nonresident alien the entire year\"."
        )
    else:
        try:
            met = _classify(periods, {**days, nxt: following}, nxt, derive_prior=False, stays=stays).spt.meets_spt
        except (ValueError, AssertionError) as exc:
            refused = f"the substantial presence test for {nxt} cannot be run on these facts: {exc}"
        else:
            if not met:
                refused = (
                    f"the substantial presence test for {nxt} is NOT met on {following} day(s) present in {nxt} — "
                    f"Pub 519: \"You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial "
                    f"presence test for 2026\" (for {year}, the test for {nxt})."
                )
    return FirstYearChoiceStatus(
        target_year=year,
        available=refused is None,
        refused_reason=refused,
        following_year_spt_met=met,
        conditions=FIRST_YEAR_CHOICE_RULES,
        supported=False,
        unsupported_reason=first_year_choice_unsupported_reason(year),
        citations=[CITATION_PUB519_2025],
    )


FIRST_YEAR_CHOICE_PREFIX = "FIRST-YEAR CHOICE"


def _first_year_choice_reason(status: FirstYearChoiceStatus) -> str:
    year = status.target_year
    if status.available:
        return (
            f"{FIRST_YEAR_CHOICE_PREFIX} — may be open for {year}: the substantial presence test for {year + 1} is met "
            f"on the days recorded, and {year} has at least 31 countable days. Still to confirm from the travel "
            f"history: 31 days in a row, the 75% test and no choice made for {year - 1}. It is the user's DECISION, "
            f"never made for them. {status.unsupported_reason} Without the choice this nonresident answer stands. "
            f"{FIRST_YEAR_CHOICE_RULES}"
        )
    return (
        f"{FIRST_YEAR_CHOICE_PREFIX} — not available here for {year}: {status.refused_reason} "
        + (f"Once the facts allow it, it is still the user's decision: {status.unsupported_reason}"
           if year == 2025 else f"If it later can be made: {status.unsupported_reason}")
    )


# Instructions for Form 1040-X (Rev. December 2025; irs.gov/pub/irs-pdf/i1040x.pdf, read 2026-12-19), Resident and
# nonresident aliens — the correction a prior return on the wrong form needs (JR1).
_FORM_1040X_SWITCH = (
    "Instructions for Form 1040-X: \"Use Form 1040-X to amend Form 1040-NR. Also use Form 1040-X if you should have "
    "filed Form 1040 instead of Form 1040-NR, or vice versa.\""
)


def classify(
    visa_periods: Iterable[Any],
    days_by_year: Mapping[Any, int],
    target_year: int,
    *,
    is_lawful_permanent_resident: bool = False,
    section_6013_election: bool = False,
    prior_year_resident: bool | None = None,
    first_us_entry: Any = None,
    lpr_start: Any = None,
    first_day_present: Any = None,
    following_year_days: int | None = None,
    documented_days: Iterable[int] | None = None,
    prior_year_return_form: str | None = None,
    stays: Iterable[Any] | None = None,
) -> ClassificationResult:
    """Classify federal residency for ``target_year``: nonresident, resident, or dual-status candidate.

    Pipeline (IRS Pub. 519): (1) evaluate exempt-individual years from the
    visa timeline AND the per-year day counts — a category-period year with
    ZERO days of US presence consumes no exempt year (nobody is "exempt for
    any part of" a year they never set foot in the US), and a
    category-period year missing from ``days_by_year`` is rejected with
    instructions (0 is a valid answer); (2) zero out presence days for
    fully exempt years among the target year and its two preceding years;
    (3) run the substantial presence test on the adjusted day counts;
    (4) when the SPT is met, find the residency starting date — the first
    covered day of the year that is not an exempt-individual day, moved by
    ``first_day_present`` — and flag a dual-status candidate when it falls
    after January 1 and the prior year was not a resident year.
    The green card test overrides the SPT:
    ``is_lawful_permanent_resident=True`` -> resident, or a dual-status
    candidate when ``lpr_start`` falls inside the year with no earlier residency.

    The engine flags; the agent + user decide. Every result carries its
    inputs, the day-count work, and Pub 519 citations. Partially exempt
    years cannot be split with per-year day totals, so the MAXIMUM possible
    non-exempt-part days are counted: at most the non-exempt days the declared
    periods cover (the whole span outside the exempt period when the timeline
    is provably truncated) — conservative toward residency. When even
    that ceiling fails the SPT, the nonresident answer is definitive and
    the reasons say so (no recount needed); otherwise a reason explains how
    to recount and tighten the answer. When the SPT is met only because of that
    maximum, the answer is not definitive.

    ``stays`` (optional) are the stays in the US as (first day, last day) pairs,
    both days present. In a year whose ``days_by_year`` count they give exactly,
    the days are then counted one by one: exempt days are left out, the residency
    starting date is a day actually present, and the First-Year Choice's 31-day
    and 75% conditions are worked on them. A year with another count ignores them.

    The visa timeline must cover every year with counted presence days —
    add a period (e.g. ``"B-2 visitor"``) for stays under other statuses,
    or the call is rejected with instructions. Conversely, a preceding
    lookback year (target-1 / target-2) that a declared period covers but
    ``days_by_year`` lacks is counted as 0 WITH an explicit warning — made
    prominent when a nonresident answer could flip to resident on the real
    counts. The target year itself is never counted as 0: the call is
    rejected with instructions, unless no count of it could meet the test.
    Supply all three years (0 is a valid answer).

    ``section_6013_election=True`` applies the §6013(g)/(h) election (P-018):
    the couple are "treated for income tax purposes as residents for your
    entire tax year" (Pub 519 ch. 1), so the classification is ``resident``
    with no dual-status flag, whatever the SPT says. The day-count analysis
    still runs and its answer is kept as ``classification_without_election``
    (None when no timeline or day counts were given): the election reaches
    chapter 1 and chapter 24 only (IRC 6013(g)(1)), so that answer is the one
    FICA follows, and it decides the election's precondition — a U.S.
    citizen or resident spouse at year end.

    ``prior_year_resident`` (JF5b, P-018) is the prior-year residency fact —
    True when the individual was a U.S. resident during any part of
    ``target_year - 1`` (a Form 1040 or a dual-status return for that year),
    False when not, None when unknown. Treas. Reg. 301.7701(b)-4(e)(1): such
    an individual "who is a United States resident for any part of the
    current year will be considered to be taxable as a resident at the
    beginning of the current year", and the partial-year rule of IRC
    7701(b)(2)(A)(i) reaches only an alien who "was not a resident of the
    United States at any time during the preceding calendar year". So True
    with the SPT met is ``resident`` from January 1: no arrival split and no
    First-Year Choice (IRC 7701(b)(4)(A)(ii)); the departure note is kept.
    True with the SPT NOT met stays ``nonresident`` — residency comes from the
    tests "if (and only if)" (IRC 7701(b)(1)(A)) — with a first-position
    CONTRADICTION reason, unless the same timeline makes the prior year a
    resident year too (IRS Example 6: an ordinary nonresident year after a
    resident one). None (unknown) is read from the facts when they classify
    the prior year (JR1).

    JR1 (P-043) — whether the answer is settled. ``first_us_entry`` (the
    first day ever in the U.S.), ``first_day_present`` (the first day present
    in ``target_year``), ``lpr_start`` (the first day as a lawful permanent
    resident; with ``is_lawful_permanent_resident=True`` only) and
    ``following_year_days`` (days present in ``target_year + 1``, for the
    First-Year Choice) are optional. The result says whether it is
    ``definitive``, what would settle it (``open_questions``), the
    ``return_form`` it leads to, and whether taxfill ``supported`` that
    return: a dual-status year is NOT (no split-year figures). A nonresident
    answer is never definitive when the timeline is provably truncated — a
    ``first_us_entry`` before the first period, or a first period on OPT /
    STEM OPT / cap-gap (immigration law: those follow earlier study) — and
    earlier U.S. time could flip it. Without such evidence the timeline is
    assumed complete, as before.

    The JR1 review fixes. ``documented_days`` names the years whose
    ``days_by_year`` count comes from I-94 travel history (a document, or a
    computation from it), not memory: an answer that is open ONLY for a
    recount of those counts (the near-183 band, a non-exempt lookback year
    beside a capped one) is then settled — the one rule intake, the estimate
    and this tool share. A green card that starts inside the year with no
    visa timeline recorded leaves the prior year unknown (intake never asks a
    green-card holder for one), so that dual-status answer is not definitive.
    A recorded prior-year resident's return that the timeline cannot support
    (the CHECK THE PRIOR-YEAR RETURN judgment) is not definitive when its
    other reading would split ``target_year``. And a prior year the First-Year
    Choice could have made a resident year (the following year's test met,
    and the timeline leaves room for its 31-day and 75% conditions) is
    unknown until the return filed for it is recorded.

    JR1 review, round 2. ``prior_year_return_form`` is the return recorded
    for ``target_year - 1`` (PriorFilings.return_forms: '1040', '1040-NR',
    'dual_status', '1040_with_6013_election', 'not_filed'); it is read only
    where ``prior_year_resident`` is unknown and that prior year's own
    First-Year Choice was open, so every value has a defined outcome there:
    'not_filed' is a choice not made (Pub 519 (2024) pp. 10-11: the choice is
    made with "a statement to Form 1040 or 1040-SR", and "If you do not follow
    the procedures discussed here for making the first-year choice, you will
    be treated as a nonresident alien for all of 2024"), so the prior year was
    not a resident year; a joint return under the §6013(g)/(h) election
    leaves it unknown with nothing further to record (the reason says why, and
    what can settle the year); and '1040' / 'dual_status' / '1040-NR' read as
    ``prior_year_resident`` does. A recorded form is never asked for again.
    """
    return _classify(
        visa_periods, days_by_year, target_year,
        is_lawful_permanent_resident=is_lawful_permanent_resident,
        section_6013_election=section_6013_election,
        prior_year_resident=prior_year_resident,
        first_us_entry=first_us_entry,
        lpr_start=lpr_start,
        first_day_present=first_day_present,
        following_year_days=following_year_days,
        documented_days=documented_days,
        prior_year_return_form=prior_year_return_form,
        derive_prior=True,
        stays=stays,
    )


def _validate_following_year_days(value: Any, year: int) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"following_year_days must be a whole number of days present in the US in {year + 1} (int), got "
            f"{value!r} — count them from I-94 travel history"
        )
    if not 0 <= value <= _days_in_year(year + 1):
        raise ValueError(
            f"following_year_days = {value} is outside 0..{_days_in_year(year + 1)} — {year + 1} has "
            f"{_days_in_year(year + 1)} days"
        )
    return value


def _validate_documented_days(value: Any) -> set[int]:
    """The years whose day count comes from I-94 travel history (``documented_days``), as a set of ints."""
    if value is None:
        return set()
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ValueError(
            f"documented_days must be a list of years (e.g. [2025, 2024]) whose days_by_year count comes from I-94 "
            f"travel history, got {value!r}"
        )
    try:
        return {_coerce_year_key(y) for y in value}
    except ValueError:
        raise ValueError(
            f"documented_days must list calendar years (e.g. [2025, 2024]) whose days_by_year count comes from I-94 "
            f"travel history, got {value!r}"
        ) from None


def _category_years(periods: list[_Period], upto: int) -> set[int]:
    """Calendar years up to ``upto`` an F/J/M/Q exempt-category period overlaps — each needs a day count."""
    return {
        y for p in periods if p.category is not None
        for y in range(p.start.year, upto + 1) if _ordinals_in_year(p, y)
    }


def _prior_year_facts(
    periods: list[_Period], days: dict[int, int], year: int, stays: list[tuple[date, date]] | None = None,
) -> tuple[bool | None, list[str], bool]:
    """Whether the same visa timeline and day counts make ``year - 1`` a resident year (True: resident for any
    part of it), not one (False), or cannot say (None) — JR1 — with, for None, the open questions that settle it.
    A year no period covers and no count records is a year with no U.S. presence (the timeline is assumed
    complete). JR1 review (TR-9): a prior year whose own First-Year Choice is available — Pub 519 (2025) p. 10,
    "you can choose to be treated as a U.S. resident for part of 2025" once the next year's test is met; IRS
    Example 8: "S could make the first-year choice ... and qualify for a residency starting date of
    08-15-2024" — may have been a resident year after all, so it is unknown until its return is recorded. The
    third value says so (the prior year's own First-Year Choice was open: the return filed for it decides)."""
    prior = year - 1
    covered = any(_ordinals_in_year(p, prior) for p in periods)
    # Every count classify needs for the prior year (TR-3: asked at once, not one year per round).
    needed = {prior} | _category_years(periods, prior) | {
        y for y in (prior - 1, prior - 2) if any(_ordinals_in_year(p, y) for p in periods)
    }
    missing = [f"residency.days_in_us.{y}" for y in sorted(needed) if y not in days]
    if prior not in days:
        return (None, missing, False) if covered else (False, [], False)
    if days[prior] == 0:
        return False, [], False
    try:
        own = _classify(periods, days, prior, derive_prior=False, stays=stays)
    except (ValueError, AssertionError):
        return None, missing or ["immigration.visa_timeline"], False
    if own.classification in ("resident", "dual_status_candidate"):
        return True, [], False
    if own.first_year_choice is not None and own.first_year_choice.available:
        return None, ["prior_filings.return_form"], True
    if own.definitive:
        return False, [], False
    return (None, [q for q in own.open_questions if q != "immigration.first_us_entry"] or ["immigration.visa_timeline"],
            False)


def _dedup(items: Iterable[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


RESIDENCY_START_PREFIX = "RESIDENCY STARTING DATE"
GREEN_CARD_START_PREFIX = "GREEN CARD STARTING DATE"
EXAMPLE_6_NOTE_PREFIX = "AN ORDINARY NONRESIDENT YEAR"


def _classify(
    visa_periods: Iterable[Any],
    days_by_year: Mapping[Any, int],
    target_year: int,
    *,
    is_lawful_permanent_resident: bool = False,
    section_6013_election: bool = False,
    prior_year_resident: bool | None = None,
    first_us_entry: Any = None,
    lpr_start: Any = None,
    first_day_present: Any = None,
    following_year_days: int | None = None,
    documented_days: Iterable[int] | None = None,
    prior_year_return_form: str | None = None,
    derive_prior: bool = True,
    stays: Iterable[Any] | None = None,
) -> ClassificationResult:
    if prior_year_resident is not None and not isinstance(prior_year_resident, bool):
        raise ValueError(
            f"prior_year_resident must be true, false or null (unknown), not {prior_year_resident!r} — true when "
            f"you were a U.S. resident during any part of the preceding year (a Form 1040 or a dual-status return "
            f"for it), false when not (a Form 1040-NR)"
        )
    year = _validate_target_year(target_year)
    days = _normalize_days(days_by_year)
    periods = _normalize_periods(visa_periods)
    jan1 = date(year, 1, 1)
    first_entry = _coerce_date(first_us_entry, "first_us_entry", required=False)
    lpr_date = _coerce_date(lpr_start, "lpr_start", required=False)
    first_present = _coerce_date(first_day_present, "first_day_present", required=False)
    following = _validate_following_year_days(following_year_days, year)
    documented = _validate_documented_days(documented_days)
    stay_list = _normalize_stays(stays)
    present = _present_by_year(stay_list, days)
    if first_present is None and present.get(year):
        first_present = date.fromordinal(min(present[year]))
    if prior_year_return_form is not None and prior_year_return_form not in PRIOR_RETURN_RESIDENT:
        raise ValueError(
            f"prior_year_return_form must be one of {sorted(PRIOR_RETURN_RESIDENT)} (the return filed for "
            f"{year - 1}), got {prior_year_return_form!r}"
        )
    if following is None and year + 1 in days:
        following = days[year + 1]
    if lpr_date is not None and not is_lawful_permanent_resident:
        raise ValueError(
            f"lpr_start = {lpr_date.isoformat()} is given but is_lawful_permanent_resident is false — pass "
            f"is_lawful_permanent_resident=true when the green card was held at any time in {year}, or drop lpr_start"
        )
    if lpr_date is not None and lpr_date.year > year:
        raise ValueError(
            f"lpr_start = {lpr_date.isoformat()} is after {year}: the green card test does not reach {year} — "
            f"classify {year} with is_lawful_permanent_resident=false on the visa timeline and day counts"
        )
    if first_present is not None:
        if first_present.year != year:
            raise ValueError(
                f"first_day_present = {first_present.isoformat()} is not in {year} — it is the first day you were "
                f"present in the US during {year} (from I-94 travel history)"
            )
        remaining = (date(year, 12, 31) - first_present).days + 1
        if days.get(year, 0) == 0 or days.get(year, 0) > remaining:
            raise ValueError(
                f"first_day_present = {first_present.isoformat()} does not fit days_by_year[{year}] = "
                f"{days.get(year, 0)}: the days present in {year} must be at least 1 and at most the {remaining} "
                f"day(s) from that date to December 31 — correct one of them from I-94 travel history"
            )
    # A lawful permanent resident is a resident regardless of the SPT, so the
    # exempt analysis is informational there — do not demand day counts for
    # every category year (assume presence, the legacy reading) and never
    # block a green-card holder on an incomplete I-94 history.
    exempt = _exempt_individual_years(periods, year, None if is_lawful_permanent_resident else days)

    lookback_years = (year, year - 1, year - 2)
    if not is_lawful_permanent_resident:
        # The green card test skips this: a lawful permanent resident is a
        # resident regardless of the SPT and has no visa timeline to declare.
        if not periods and any(days.get(y, 0) > 0 for y in lookback_years):
            reported = next(y for y in lookback_years if days.get(y, 0) > 0)
            raise ValueError(
                f"visa_periods is empty but days_by_year reports {days[reported]} day(s) present in "
                f"{reported} — supply the full status timeline (e.g. status 'F-1', 'H-1B', or 'B-2 "
                f"visitor' with start/end dates) so the exempt-individual rules can be applied; for a "
                f"lawful permanent resident with no visa timeline, pass is_lawful_permanent_resident=True"
            )
        for y in lookback_years:
            if days.get(y, 0) > 0 and not any(_ordinals_in_year(p, y) for p in periods):
                raise ValueError(
                    f"days_by_year reports {days[y]} day(s) present in {y} but the visa timeline has no "
                    f"status period covering {y} — add the missing period to visa_periods (e.g. status "
                    f"'B-2 visitor' or 'H-1B' with its start/end dates) so the exempt-individual rules can "
                    f"be applied, or correct the day count"
                )

    facts = _start_facts(periods, year, exempt, first_present, present.get(year))
    if (
        first_present is not None and not is_lawful_permanent_resident and facts.first_covered is not None
        and first_present < facts.first_covered
    ):
        raise ValueError(
            f"first_day_present = {first_present.isoformat()} is before the first day the visa timeline covers in "
            f"{year} ({facts.first_covered.isoformat()}) — add the period covering it (e.g. status 'B-2 visitor' "
            f"with its dates) or correct the date"
        )

    reasons: list[str] = []
    work_lines: list[str] = [exempt.work]
    citations: list[Citation] = [CITATION_SPT, *exempt.citations]
    open_questions: list[str] = []
    definitive = True
    start_date: date | None = None

    # JR1: POSITIVE evidence the timeline leaves out earlier U.S. time; without it the timeline is assumed
    # complete (a year no period covers and no count records had no U.S. presence).
    truncation = [] if is_lawful_permanent_resident else _truncation_evidence(periods, first_entry, year)
    truncation_flip = bool(truncation) and _truncation_could_flip(days, year)

    # Preceding lookback years that a declared status period covers but days_by_year
    # lacks: the SPT can only treat them as 0, which is monotone-safe for a resident
    # conclusion but NOT for a nonresident one — flag them, never stay silent.
    missing_prior: list[int] = (
        []
        if is_lawful_permanent_resident
        else sorted(
            y
            for y in (year - 1, year - 2)
            if y not in days and any(_ordinals_in_year(p, y) for p in periods)
        )
    )

    adjusted: dict[int, int] = {}
    partial_capped: list[int] = []  # partially exempt lookback years, counted at the maximum possible
    fewest: dict[int, int] = {}     # the least each partially exempt year can count (adjusted holds the most)
    for y in lookback_years:
        if y != year and y not in days:
            # Leave the year absent (not a silent 0) so the SPT work flags it explicitly.
            continue
        n = days.get(y, 0)
        if y in exempt.fully_exempt_years and n > 0:
            work_lines.append(
                f"{y}: {n} day(s) present excluded from the SPT — exempt-individual year covering the whole "
                f"declared timeline (Pub 519: an exempt individual is not considered present in the US)."
            )
            n = 0
        elif y in exempt.partially_exempt_years and n > 0:
            # At most the non-exempt days the declared periods cover can count — the maximum possible, still
            # conservative toward residency (_countable_range); with the stays known, the days themselves.
            fewest[y], capped = _countable_range(periods, y, n, exempt, present.get(y), truncated=bool(truncation))
            ceiling = _days_in_year(y) - exempt.exempt_period_days.get(y, 0)
            if y in present:
                work_lines.append(
                    f"{y}: {n} day(s) present, {n - capped} of them exempt-individual days on the recorded stays; "
                    f"{capped} counted."
                )
            elif capped < n:
                span = (
                    f"The non-exempt part of {y} spans {ceiling} calendar day(s)" if capped == ceiling else
                    f"Of the {ceiling} calendar day(s) of {y} outside the exempt part, the visa timeline accounts for "
                    f"{capped} (Pub 519: a day counts only when you were in the US and not an exempt individual)"
                )
                reasons.append(
                    f"{y} was an exempt-individual year for only PART of the year: only days present during "
                    f"the non-exempt part count toward the SPT, but a per-year day total cannot be split. "
                    f"{span}, so at most {capped} of "
                    f"the {n} reported day(s) can count — {capped} day(s) were counted (the maximum "
                    f"possible; conservative toward residency)."
                )
                work_lines.append(
                    f"{y}: counted min({n} reported, {ceiling} non-exempt calendar days) = {capped} day(s)."
                    if capped == ceiling else
                    f"{y}: counted {capped} of {n} reported day(s): the most the visa timeline leaves non-exempt."
                )
            else:
                reasons.append(
                    f"{y} was an exempt-individual year for only PART of the year: only days present during "
                    f"the non-exempt part count toward the SPT, but a per-year day total cannot be split, "
                    f"so all {n} day(s) were counted (the maximum possible; conservative toward residency)."
                )
            if y not in present:
                partial_capped.append(y)
            n = capped
        adjusted[y] = n

    spt = substantial_presence_test(adjusted, year)
    work_lines.append(spt.work)

    # JF1b.7: the most the SPT could count on this timeline — a fully exempt year 0, a partially
    # exempt year its non-exempt calendar span, any other lookback year every day of it. Below 183
    # weighted (or under the 31-day current-year prong) no recount of days can meet the test, so
    # the nonresident answer is definitive and no "recount" warning is given. JR1: unless the timeline
    # is provably truncated it is assumed complete, so a non-exempt year counts at most the days its
    # periods cover (IRS Example 9: an F-1 period ending 06-30-2023 leaves 181 days in 2023), or the
    # reported count if higher — a year no period covers and no count records is 0.
    #
    # JR1 review, round 2: a partially exempt year follows the same rule — Pub 519 (2025) p. 5, Days of Presence:
    # "You are treated as present in the United States on any day you are physically present in the country at
    # any time during the day", and "Do not count ... Days you are an exempt individual" — so it counts at most the
    # NON-exempt days its periods cover, or the days counted for it above if higher; the whole
    # non-exempt span only when the timeline is provably truncated. (A gap between an F-1 period and the next
    # status is not presence the recount could find, just as a year no period covers is not.)
    def _max_countable(y: int) -> int:
        if y in exempt.fully_exempt_years:
            return 0
        if y in exempt.partially_exempt_years:
            if truncation:
                return _days_in_year(y) - exempt.exempt_period_days.get(y, 0)
            covered = len(_union_ordinals(periods, y) - _exempt_ordinals(periods, y, exempt))
            return max(covered, adjusted.get(y, 0))
        if truncation:
            return _days_in_year(y)
        return max(len(_union_ordinals(periods, y)), days.get(y, 0))

    max_weighted = _max_countable(year) + Fraction(_max_countable(year - 1), 3) + Fraction(_max_countable(year - 2), 6)
    recount_cannot_meet = _max_countable(year) < 31 or max_weighted < 183
    # JR1 review, round 2: the years a recount could still raise — the tax year itself included (it can be the
    # partially exempt year) — so a non-definitive answer always names the counts to recount.
    open_years = [y for y in (year, year - 1, year - 2) if adjusted.get(y, 0) < _max_countable(y)]

    # The days of the tax year decide both parts of the test (IRC 7701(b)(3)(A)): without a count of them there is no
    # answer, unless no count could change it.
    covering = [p for p in periods if _ordinals_in_year(p, year)]
    if year not in days and covering and not is_lawful_permanent_resident:
        if not recount_cannot_meet:
            raise ValueError(
                f"days_by_year has no entry for {year}, but the visa timeline has a period ({_statuses(covering)}) in "
                f"{year} and the substantial presence test turns on the days of {year} first; add {year} to "
                f"days_by_year with the days present that year (0 is a valid answer for a year spent entirely outside "
                f"the US)"
            )
        reasons.append(
            f"No count for {year} was given, and none is needed: even with a stay on every day of {year} that the "
            f"recorded periods cover, the substantial presence test is not met."
        )

    # The prior year's residency on the facts themselves (JR1): read when the recorded fact is unknown.
    lpr_in_year = lpr_date is not None and lpr_date.year == year
    prior_from_facts, prior_settle, prior_choice_open = (
        _prior_year_facts(periods, days, year, stay_list)
        if derive_prior and (not is_lawful_permanent_resident or lpr_in_year)
        else (None, [], False)
    )
    if is_lawful_permanent_resident and lpr_in_year and not periods and year - 1 not in days:
        # JR1 review (TR-1): a green-card holder is never asked for a visa timeline, so an empty one is not
        # "no U.S. presence before" — the status held before the card (or an immigrant-visa entry) is unknown.
        prior_from_facts, prior_settle = None, ["immigration.visa_timeline", f"residency.days_in_us.{year - 1}"]
        prior_choice_open = False
    prior_resident = prior_year_resident if prior_year_resident is not None else prior_from_facts
    # JR1 review, round 2 (TR-9): on the First-Year-Choice path the recorded prior-year return decides — every
    # value with a defined outcome, and a recorded form is never asked for again.
    prior_form_reason: str | None = None
    prior_form_unsettled = False
    if prior_choice_open and prior_year_return_form is not None and prior_year_resident is not True:
        prior_settle = []
        if prior_year_return_form == "not_filed":
            # prior_year_resident_from_return_forms reads it the same way (False) when given the facts.
            prior_resident = False
            prior_form_reason = _prior_choice_not_filed_reason(year)
        elif prior_year_return_form == "1040_with_6013_election" and prior_year_resident is None:
            prior_form_unsettled = True
            prior_form_reason = _prior_choice_election_reason(year)
        elif prior_year_resident is None:
            prior_resident = PRIOR_RETURN_RESIDENT[prior_year_return_form]

    # The test is met on the MOST days a partially exempt year can count. When it fails on the fewest, the answer
    # rests on days nobody has shown to be non-exempt (Pub 519 (2025) p. 5: "Do not count ... Days you are an exempt
    # individual"), so it is not definitive.
    rests_on_most: list[int] = []
    if spt.meets_spt and not is_lawful_permanent_resident and any(fewest[y] < adjusted[y] for y in fewest):
        if not substantial_presence_test({**adjusted, **fewest}, year).meets_spt:
            rests_on_most = [y for y in fewest if fewest[y] < adjusted[y]]
            definitive = False
            uncovered = [y for y in rests_on_most
                         if y in present or days[y] > len(_union_ordinals(periods, y))]
            open_questions.extend(f"residency.days_in_us.{y}" for y in rests_on_most if y not in present)
            if uncovered:
                open_questions.append("immigration.visa_timeline")
            reasons.append(
                f"NOT SETTLED: the substantial presence test is met for {year} only if the most days possible in "
                f"{_year_list(rests_on_most)} were spent here outside the exempt part; with the fewest possible it is "
                f"not met and you would be a nonresident. "
                + (f"Some days in {_year_list(uncovered)} fall in no declared period: add the status you held then. "
                   if uncovered else "")
                + f"To settle it, recount days present in the non-exempt part of {_year_list(rests_on_most)} only, "
                f"from I-94 history, and give that count instead of the year's total."
            )
    # A total that is more than can count is not the recount asked for, whatever its source.
    unsplit_total = any(y not in present and days[y] > adjusted[y] for y in rests_on_most)

    # With the stays known: days here in no declared period, in a year read as exempt. They are not counted, but
    # when counting them would meet the test the status held then decides the answer.
    if not spt.meets_spt and present and not is_lawful_permanent_resident:
        outside = {y: len(present[y] - _union_ordinals(periods, y)) for y in exempt.fully_exempt_years
                   if y in present and y in adjusted}
        if any(outside.values()) and substantial_presence_test(
                {y: n + outside.get(y, 0) for y, n in adjusted.items()}, year).meets_spt:
            definitive = False
            open_questions.append("immigration.visa_timeline")
            reasons.append(
                f"NOT SETTLED: you were here on day(s) of {_year_list(sorted(y for y, n in outside.items() if n))} "
                f"that no declared period covers. If you were not an exempt individual then, they count and could meet "
                f"the substantial presence test: add the status you held on those days."
            )

    if partial_capped and not is_lawful_permanent_resident:
        if spt.meets_spt:
            fyc_note = (
                " If the recount fails the substantial presence test, the answer becomes nonresident, and Pub 519's "
                "First-Year Choice is then the way to be a resident for part of the year — refused until the "
                "following year's test is met, and worked for TY2025 only by calc op first_year_choice (never "
                "elected for you)."
                if prior_resident is not True else ""
            )
            reasons.append(
                f"To tighten the answer, recount days present during the non-exempt part of "
                f"{_year_list(partial_capped)} from I-94 history and resubmit those counts.{fyc_note}"
            )
        elif prior_year_resident is True:
            # JF5b: a prior-year resident who fails the SPT is a contradiction to flag, never
            # a definitive answer — and the First-Year Choice is closed (IRC 7701(b)(4)(A)(ii)).
            reasons.append(
                f"The counted day(s) for {_year_list(partial_capped)} already assume presence on every possible "
                f"non-exempt day of the visa timeline AS RECORDED, and even then the SPT is not met — so no recount "
                f"of those days changes it on this timeline. The timeline itself is what the prior-year residency "
                f"calls into question (see the CONTRADICTION reason). If you were in fact a U.S. resident during "
                f"{year - 1}, Pub 519's First-Year Choice is closed (IRC 7701(b)(4)(A)(ii)); under reading (2) — a "
                f"prior-year Form 1040 filed in error — it may still be open: review with your agent."
            )
        elif recount_cannot_meet and truncation_flip:
            reasons.append(
                f"The counted day(s) for {_year_list(partial_capped)} already assume presence on every possible "
                f"non-exempt day of the visa timeline AS RECORDED, so no recount of those days changes it — but the "
                f"timeline itself is incomplete (see the first reason), and the earlier U.S. time it leaves out can "
                f"change which days are exempt."
            )
        elif recount_cannot_meet:
            reasons.append(
                f"This nonresident answer is definitive despite the partial-year exemption: the counted "
                f"day(s) for {_year_list(partial_capped)} count every reported day as non-exempt, and even with "
                f"presence on every non-exempt day the recorded visa timeline allows the SPT is not met — no "
                f"recount can change it. (An election may still change the return: see the FIRST-YEAR CHOICE "
                f"reason.)"
            )
        else:
            # JF1b.7: the capped years count every reported day, but a count is below the most the timeline
            # allows — more days there could still meet the SPT, so the answer is not called definitive. Here
            # open_years is never empty: were every count at its maximum, the SPT result would be the maximum's.
            definitive = False
            open_questions.extend(f"residency.days_in_us.{y}" for y in open_years)
            reasons.append(
                f"The counted day(s) for {_year_list(partial_capped)} count every reported day as non-exempt (a "
                f"per-year total cannot be split), but the count for {_year_list(open_years)} "
                f"{'is' if len(open_years) == 1 else 'are'} below the most the recorded visa timeline allows: with "
                f"presence on every such day the weighted total could reach {_fmt_fraction(max_weighted)} — recount "
                f"days present in {_year_list(open_years)} from I-94 history before relying on nonresident status."
            )


    def _first_day_question(lead: str) -> None:
        """Residency from January 1 only if present that day: ask when the count leaves it open (JR1)."""
        nonlocal definitive
        if first_present is None and days.get(year, 0) < _days_in_year(year):
            definitive = False
            open_questions.append("residency.first_day_present")
            reasons.append(
                f"{RESIDENCY_START_PREFIX} — not settled: {lead} {days.get(year, 0)} day(s) present in {year} leave "
                f"open whether you were present on January 1. If you were not, {year} is a dual-status year "
                f"(a nonresident before your first day present) — record first_day_present (the first day in the US "
                f"in {year}, from I-94 history). {FIRST_YEAR_OF_RESIDENCY} {RESIDENCY_START_DE_MINIMIS}"
            )
            citations.append(CITATION_PUB519_2025)

    conflict = ""
    if is_lawful_permanent_resident:
        classification: Classification = "resident"
        reasons.insert(
            0,
            f"Green card test: a lawful permanent resident at any time during {year} is a resident for tax "
            f"purposes regardless of the substantial presence test (IRS Pub. 519). If permanent residence "
            f"was granted partway through {year} and you were not already a resident, the first year can be "
            f"dual-status — the green-card start date (lpr_start) decides it, and {_ds_short(year)}.",
        )
        citations.append(CITATION_GREEN_CARD)
        lpr_mid_year = lpr_in_year and lpr_date is not None and lpr_date > jan1
        if prior_year_resident is True:
            reasons.append(
                f"You were also a U.S. resident during {year - 1} (the prior-year residency fact), so {year} is a "
                f"resident year from January 1 — no dual-status first year. {PRIOR_YEAR_RESIDENCY_LAW}"
            )
            citations.append(CITATION_RESIDENCY_DATES)
        elif lpr_mid_year and prior_from_facts is True:
            reasons.append(
                f"On the recorded visa timeline and day counts {year - 1} was a resident year too, so {year} is a "
                f"resident year from January 1 — no dual-status first year. {PRIOR_YEAR_RESIDENCY_LAW}"
            )
            citations.append(CITATION_RESIDENCY_DATES)
        elif lpr_mid_year and lpr_date is not None:
            spt_start = facts.start if spt.meets_spt else None
            start = min(lpr_date, spt_start) if spt_start is not None else lpr_date
            if start > jan1:
                classification = "dual_status_candidate"
                start_date = start
                reasons.append(
                    f"{GREEN_CARD_START_PREFIX} — {year} looks like a SPLIT (dual-status) year: the green card "
                    f"started {lpr_date.isoformat()}"
                    + (
                        f" and the substantial presence test is met from {spt_start.isoformat()} at the earliest"
                        if spt_start is not None
                        else ", and the substantial presence test is not met for the year"
                    )
                    + f", so the residency starting date is on or after {start.isoformat()} and the part of {year} "
                    f"before it is a nonresident period. {GREEN_CARD_START} IRS Example 7 (an F-1 student who became "
                    f"a lawful permanent resident on 05-15-2025): \"K can file as a dual-status individual (Form 1040 "
                    f"with Form 1040-NR attached as a schedule)\". This is a flag, not a determination — and "
                    f"{_ds_short(year)}."
                )
                citations.extend([CITATION_PUB519_2025, CITATION_RESIDENCY_EXAMPLES])
                if prior_resident is None:
                    definitive = False
                    if prior_form_unsettled and prior_form_reason is not None:
                        reasons.append(prior_form_reason)
                    else:
                        open_questions.extend(prior_settle or ["immigration.visa_timeline"])
                        reasons.append(_prior_unknown_reason(year, periods, prior_settle, green_card=True))
            else:
                _first_day_question(f"the green card started {lpr_date.isoformat()}, but the substantial presence "
                                    f"test is met from January 1 on the timeline; the")
        elif lpr_date is None:
            in_year_visa = any(p.category is not None and _ordinals_in_year(p, year) for p in periods)
            arrival = facts.first_covered is not None and facts.first_covered > jan1
            if in_year_visa or arrival:
                definitive = False
                open_questions.append("immigration.lpr_start")
                reasons.append(
                    f"{GREEN_CARD_START_PREFIX} — not recorded: the visa timeline shows "
                    f"{'an F/J/M/Q period' if in_year_visa else 'an arrival partway through the year'} in {year}, so "
                    f"the green card may have started during {year} — then {year} can be a dual-status year (resident "
                    f"only from the residency starting date). Record lpr_start (the first day as a lawful permanent "
                    f"resident, on the green card) and rerun. {GREEN_CARD_START}"
                )
                citations.append(CITATION_PUB519_2025)
        if days.get(year, 0) < 31:
            # A green-card holder living abroad often assumes absence ends US tax
            # residency — it does not. Flag abandonment and the treaty tie-breaker.
            reasons.append(
                f"You report only {days.get(year, 0)} day(s) of US presence in {year}, but living abroad does "
                f"NOT end green-card residency: lawful-permanent-resident status persists for tax purposes "
                f"until it is formally abandoned (Form I-407 or a final administrative or judicial "
                f"determination), and worldwide income remains reportable on Form 1040 in the meantime "
                f"(IRS Pub. 519, 'Green card test'). If you are treated as a tax resident of a country with a "
                f"US income-tax treaty, you MAY take a treaty tie-breaker position to be taxed as a "
                f"nonresident (disclosed on Form 8833) — that position has green-card/immigration and "
                f"expatriation-tax consequences (Form 8854 can apply to long-term residents). Not computed "
                f"in v1 — review IRS Pub. 519 with your agent before relying on either path."
            )
    elif spt.meets_spt:
        split = facts.start is not None and facts.start > jan1
        triggers = _split_triggers(periods, year, facts, first_present) if split else []
        if split and prior_resident is not True:
            classification = "dual_status_candidate"
            start_date = facts.start
            if prior_form_reason is not None and prior_resident is False:
                prior_note = (
                    f"Your {year - 1} return is recorded as 'not_filed', so no First-Year Choice was made for "
                    f"{year - 1} (see {PRIOR_YEAR_CHOICE_PREFIX}), and the partial-year rule of IRC 7701(b)(2)(A)(i) "
                    f"applies."
                )
            elif prior_year_resident is False:
                prior_note = (
                    f"Your {year - 1} return is recorded as Form 1040-NR (the prior-year residency fact); if "
                    f"{year - 1} was in fact not a resident year, the partial-year rule of IRC 7701(b)(2)(A)(i) "
                    f"applies."
                )
            elif prior_from_facts is False:
                prior_note = (
                    f"On the recorded visa timeline and day counts {year - 1} was not a resident year, so the "
                    f"partial-year rule of IRC 7701(b)(2)(A)(i) applies; if you were in fact a US resident during "
                    f"any part of {year - 1}, you are a resident from January 1 of {year} instead."
                )
            else:
                prior_note = (
                    f"Note: if you were also a US resident during any part of {year - 1}, you are a resident "
                    f"from January 1 of {year} instead."
                )
            reasons.append(
                f"The substantial presence test is met for {year}, but {year} looks like a SPLIT year: you "
                f"were likely a nonresident for the early part of {year} and a resident from your residency "
                f"starting date — on these facts on or after {facts.start.isoformat()} (generally the first day "
                f"you were present in the US not as an exempt individual — IRS Pub. 519, 'Residency starting and "
                f"ending dates'). This is a flag, not a determination — you and your agent decide; and "
                f"{_ds_short(year)}. {prior_note} {RESIDENCY_START_DE_MINIMIS}"
            )
            reasons.extend(triggers)
            if facts.exempt_after:
                reasons.append(_exempt_after_note(year))
            citations.extend([CITATION_RESIDENCY_DATES, CITATION_PUB519_2025, CITATION_RESIDENCY_EXAMPLES])
            if prior_year_resident is False and prior_from_facts is True:
                definitive = False
                open_questions.append("prior_filings.return_form")
                reasons.insert(
                    0,
                    f"{PRIOR_YEAR_CHECK_PREFIX} — a judgment about the recorded facts, not a determination: your "
                    f"{year - 1} return is recorded as Form 1040-NR, but the same visa timeline and day counts make "
                    f"{year - 1} a resident (or dual-status) year — and then {year} is a resident year from January 1, "
                    f"not a split year (Treas. Reg. 301.7701(b)-4(e)(1)). If the timeline is right, the {year - 1} "
                    f"return may need to be corrected with Form 1040-X ({_FORM_1040X_SWITCH}); if the Form 1040-NR "
                    f"was right, correct the timeline. Then rerun.",
                )
            elif prior_resident is None:
                definitive = False
                if prior_form_unsettled and prior_form_reason is not None:
                    reasons.append(prior_form_reason)
                else:
                    # A recorded prior-year return is never asked for again (JR1 review, round 2).
                    settle = (prior_settle if year - 1 not in days or prior_year_return_form is not None
                              else _dedup([*prior_settle, "prior_filings.return_form"]))
                    open_questions.extend(settle)
                    reasons.append(_prior_unknown_reason(year, periods, settle, green_card=False))
        else:
            classification = "resident"
            reasons.append(
                f"Substantial presence test met for {year}: at least 31 days present in {year} and the "
                f"weighted 3-year total ({spt.weighted_days_exact}) is at least 183 (IRS Pub. 519)."
            )
            if prior_year_resident is True:
                # JF5b: no residency starting date falls inside the year — the arrival
                # triggers and the First-Year Choice pointers do not apply.
                carried = (
                    f"Resident from January 1 of {year}: you were a U.S. resident during {year - 1} (the "
                    f"prior-year residency fact — a resident's or a dual-status return for {year - 1}) and you are "
                    f"a resident for {year} under the substantial presence test, so no residency starting date "
                    f"falls inside {year}. {PRIOR_YEAR_RESIDENCY_LAW}"
                )
                if split:
                    carried += (
                        f" The visa timeline alone would flag {year} as a split (dual-status) year — an "
                        f"exempt-individual period, a first arrival or a status change partway through {year} — "
                        f"but that partial-year rule does not reach a prior-year resident, so there is no arrival "
                        f"split in {year}. {FIRST_YEAR_CHOICE_BARRED}"
                    )
                reasons.append(carried)
                citations.append(CITATION_RESIDENCY_DATES)
                # JR1: whenever the recorded facts make year-1 a FULLY exempt year or give it fewer than 31 days —
                # which neither the SPT nor the First-Year Choice (IRC 7701(b)(4): exempt days are not days of
                # presence) can make a resident year — with or without an arrival split in this year.
                conflict = _prior_year_conflict(periods, days, year, exempt, exempt_only=True)
                if conflict:
                    # The form is evidence, never the test (IRC 7701(b)(1)(A)): a recorded prior-year
                    # return the recorded timeline cannot support is flagged FIRST, as a judgment. The
                    # classification stands on the recorded fact (JF5b); the judgment names reading (b).
                    reasons.insert(0, _prior_year_check_reason(year, conflict))
                    # JR1 review (TR-4, REG-2): reading (b) — the prior year was not a resident year — puts the
                    # residency starting date on the first day of presence (Pub 519 (2025) p. 9, First Year of
                    # Residency). When that could be after January 1 (the timeline splits the year, or the first
                    # day present is not recorded and the count leaves it open), the two readings give different
                    # returns for this year: not definitive until the prior-year form or the timeline is corrected.
                    open_first_day = first_present is None and days.get(year, 0) < _days_in_year(year)
                    if split or open_first_day:
                        definitive = False
                        open_questions.append("prior_filings.return_form")
                        if open_first_day and not split:
                            open_questions.append("residency.first_day_present")
                        reasons.append(
                            f"{PRIOR_YEAR_CHECK_PREFIX} — so this resident answer is NOT definitive: under reading "
                            f"(b) {year} "
                            + ("is a split (dual-status) year on the recorded timeline, residency starting on or after "
                               f"{facts.start.isoformat()}" if split and facts.start is not None else
                               f"is a resident year from January 1 only if you were present on January 1 — the "
                               f"{days.get(year, 0)} day(s) present in {year} leave that open")
                            + f" — and {_ds_short(year)}. Settle it first: correct the "
                            f"visa timeline (reading (a)) or the return recorded for {year - 1} (reading (b))"
                            + (f", and record first_day_present (the first day in the US in {year}, from I-94 history)"
                               if open_first_day and not split else "")
                            + f". {FIRST_YEAR_OF_RESIDENCY}"
                        )
                        citations.append(CITATION_PUB519_2025)
            elif prior_resident is True:
                reasons.append(
                    f"Resident from January 1 of {year}: on the recorded visa timeline and day counts {year - 1} was "
                    f"a resident (or dual-status) year too, and you are a resident for {year} under the substantial "
                    f"presence test, so no residency starting date falls inside {year}. {PRIOR_YEAR_RESIDENCY_LAW}"
                )
                citations.append(CITATION_RESIDENCY_DATES)
            else:
                _first_day_question(
                    f"{year - 1} was not a resident year{' on the recorded facts' if prior_resident is False else ' (or is not known to be)'}, "
                    f"so residency starts on the first day present in {year}; the"
                )
            if facts.exempt_after and not split:
                reasons.append(_exempt_after_note(year))
                citations.append(CITATION_RESIDENCY_EXAMPLES)
            # A mid-year category change in a NON-exempt target year does not
            # split the year (the earlier status' days already counted), so it
            # is not a split trigger — explain why instead. (In an exempt year
            # the starting-date facts above already cover it.)
            target_exempt = year in exempt.partially_exempt_years or year in exempt.fully_exempt_years
            for previous, current in [] if (split or target_exempt) else _mid_year_category_changes(periods, year):
                reasons.append(
                    f"Your status changed from {previous.status} to {current.status} on "
                    f"{current.start.isoformat()}, but your {previous.status} days in {year} already "
                    f"counted toward the SPT ({year} was not an exempt-individual year — the exemption was "
                    f"used up or never applied), so the status change does not split the year: you are a "
                    f"full-year resident if you were present from January 1 of {year} (IRS Pub. 519, the "
                    f"residency starting date is the first day of presence)."
                )
                citations.append(CITATION_RESIDENCY_DATES)
        # JR1 review (TR-5, a documented design choice): a total just over the line stays definitive on the
        # counts as recorded — the recount band makes only a NONRESIDENT answer non-definitive — but it says,
        # plainly, that one day fewer would change the return (Pub 519: any part of a day is a day present).
        if spt.weighted_days < _NEAR_183_ABOVE and year not in documented:
            reasons.append(
                f"{DOUBLE_CHECK_PREFIX}: your weighted total ({spt.weighted_days_exact}) is just over the 183-day line, "
                f"so a recount matters — a total under 183 would make you a nonresident for {year} (Form 1040-NR). "
                f"Recount days present in {year} and the two years before from I-94 history (\"You are treated as "
                f"present in the United States on any day you are physically present in the country at any time "
                f"during the day\" — Pub 519). This answer is taken on the counts as recorded."
            )
        # IRC 7701(b)(5)/Pub 519: exempt-individual days are not 'days of
        # presence', so the Form 8840 fewer-than-183-days screen uses the
        # SPT-countable (adjusted) current-year count, not raw presence.
        if adjusted[year] < 183:
            reasons.append(
                f"Closer-connection exception exists: you were present {adjusted[year]} countable day(s) in "
                f"{year} (fewer than 183 — for this test, exempt-individual days do not count as days of "
                f"presence). Someone who meets the SPT can still be treated as a nonresident "
                f"by keeping a tax home in a foreign country for the entire year and a closer connection to "
                f"it than to the US (claimed on Form 8840) — but NOT if they applied for, or took steps "
                f"toward, lawful permanent resident status (a green card) during {year}. Not computed in v1 "
                f"— review IRS Pub. 519 'Closer connection exception' and decide with your agent."
            )
            citations.append(CITATION_CLOSER_CONNECTION)
        latest_period_end = max(((p.end or date.max) for p in periods), default=date.max)
        if latest_period_end < date(year, 12, 31):
            reasons.append(
                f"Your last declared status period ends {latest_period_end.isoformat()}, before the end of "
                f"{year}. By default the residency ending date is still December 31 of {year}; it can be "
                f"your last day of presence only if, for the rest of the year, you were not present in the "
                f"US, had a closer connection to a foreign country, were not a US resident during any part "
                f"of {year + 1}, and you attach the required statement (IRS Pub. 519, 'Residency starting "
                f"and ending dates'). Not computed in v1 — decide with your agent."
            )
            citations.append(CITATION_RESIDENCY_DATES)
        if truncation and classification == "dual_status_candidate":
            definitive = False
            open_questions.append("immigration.visa_timeline")
            reasons.append(
                f"The visa timeline looks incomplete — {'; and '.join(truncation)}. Earlier U.S. residency it leaves "
                f"out could make {year} a resident year from January 1 (no split): add every period from your first "
                f"U.S. entry, with the days present in each year, and rerun."
            )
            citations.append(CITATION_USCIS_OPT)
    else:
        classification = "nonresident"
        reasons.append(
            f"Substantial presence test NOT met for {year} — see the day-count work; classification: "
            f"nonresident alien for {year}."
        )
        if spt.meets_183_day_test:
            reasons.append(
                f"Your weighted total ({spt.weighted_days_exact}) is at least 183, but you were present only "
                f"{adjusted[year]} day(s) in {year}, below the 31-day minimum, so the SPT is not met. "
                f"Double-check the {year} day count from I-94 history"
                + (f" ({DOUBLE_CHECK_PREFIX}: at 31 days you would be a resident — Form 1040, not Form 1040-NR)"
                   if adjusted[year] >= 31 - _NEAR_31_DAYS and year not in documented else "")
                + ". For reference, even when the SPT is "
                "met, the closer-connection exception (Form 8840) can preserve nonresident status — not "
                "computed in v1."
            )
            citations.append(CITATION_CLOSER_CONNECTION)
        elif spt.weighted_days >= _NEAR_183_WEIGHTED and not recount_cannot_meet:
            # JF1b.7: never "recount" a total no recount can raise to 183 (a count capped by the
            # non-exempt span) — the definitive reason above says so instead. JR1: a total this close
            # is not definitive until the count is checked.
            definitive = False
            open_questions.append(f"residency.days_in_us.{year}")
            reasons.append(
                f"Your weighted total ({spt.weighted_days_exact}) is close to the 183-day threshold — "
                f"recount days present from I-94 history before relying on nonresident status. If a recount "
                f"crosses 183, the closer-connection exception (Form 8840) may still preserve nonresident "
                f"status — not computed in v1; review IRS Pub. 519 'Closer connection exception'."
            )
            citations.append(CITATION_CLOSER_CONNECTION)

    may_flip = False
    if missing_prior:
        yl = _year_list(missing_prior)
        those = "that year" if len(missing_prior) == 1 else "those years"
        open_questions.extend(f"residency.days_in_us.{y}" for y in missing_prior)
        base = (
            f"days_by_year has no entry for {yl} even though your declared status timeline covers {those} — "
            f"{those} counted as 0 days in the SPT"
        )
        provide = f"provide day counts for {yl} (0 is a valid answer for a year spent entirely outside the US)"
        if classification == "nonresident":
            # Could real presence in the missing years flip the result? Only when the
            # 31-day current-year prong holds AND maximal presence could reach 183.
            potential = (
                Fraction(spt.days_current_year)
                + Fraction(spt.days_first_preceding_year, 3)
                + Fraction(spt.days_second_preceding_year, 6)
                + sum(Fraction(_days_in_year(y), 3 if y == year - 1 else 6) for y in missing_prior)
            )
            if spt.meets_31_day_test and potential >= 183:
                # A nonresident answer that rests on missing-years-as-zero is NOT
                # monotone-safe: make the caveat the first thing the caller reads.
                may_flip = True
                reasons.insert(
                    0,
                    f"{MAY_FLIP_PREFIX}: {base}. You were present "
                    f"{adjusted[year]} day(s) in {year} (at least 31), so if you were in the US during {yl} "
                    f"the weighted 3-year total could reach 183 and the classification would FLIP to "
                    f"resident (worldwide income on Form 1040, not Form 1040-NR) — {provide} and "
                    f"reclassify before relying on this result (IRS Pub. 519, substantial presence test).",
                )
            elif not spt.meets_31_day_test:
                reasons.append(
                    f"Note: {base}. This nonresident result does not turn on {those}: with "
                    f"{adjusted[year]} day(s) present in {year} the 31-day minimum is not met, and "
                    f"prior-year days cannot change that — still, {provide} for a complete record "
                    f"(IRS Pub. 519)."
                )
            else:
                stands = (
                    f"so {those} cannot change this answer on {'its' if len(missing_prior) == 1 else 'their'} own "
                    f"(see the CONTRADICTION reason)"
                    if prior_year_resident is True else "so this nonresident result stands"
                )
                reasons.append(
                    f"Note: {base}. Even the maximum possible presence in {yl} could not bring the "
                    f"weighted total to 183, {stands} — still, {provide} for a "
                    f"complete record (IRS Pub. 519)."
                )
        else:
            reasons.append(
                f"Note: {base}. A {classification.replace('_', '-')} conclusion is safe on that score "
                f"(more presence days only push toward residency), but {provide} for a complete record "
                f"(IRS Pub. 519)."
            )

    if truncation and classification == "nonresident":
        evidence = "; and ".join(truncation)
        open_questions.append("immigration.visa_timeline")
        if first_entry is None:
            open_questions.append("immigration.first_us_entry")
        if any("OPT" in t or "cap-gap" in t for t in truncation):
            citations.append(CITATION_USCIS_OPT)
        if truncation_flip:
            may_flip = True
            reasons.insert(
                0,
                f"{MAY_FLIP_PREFIX}: the visa timeline is provably incomplete — {evidence}. Earlier U.S. time it "
                f"leaves out can use up exempt-individual years (a student is exempt for any part of at most 5 "
                f"calendar years — IRC 7701(b)(5)(E)(ii)) and add lookback days, so days counted as exempt here could "
                f"count and the classification could FLIP to resident (worldwide income on Form 1040, not Form "
                f"1040-NR). Add every period from your FIRST U.S. entry (status and dates — e.g. the F-1 study before "
                f"OPT) with the days present in each year it covers, then reclassify (IRS Pub. 519).",
            )
        else:
            reasons.append(
                f"Note: the visa timeline looks incomplete — {evidence} — but with {days.get(year, 0)} day(s) "
                f"reported in {year} no earlier U.S. time can meet the substantial presence test for {year}, so this "
                f"nonresident answer stands; still, add the earlier periods for a complete record."
            )

    if prior_year_resident is True and classification == "nonresident" and not is_lawful_permanent_resident:
        if prior_from_facts is True and not may_flip:
            # JR1 (IRS Example 6): the same timeline makes the prior year a resident year, so this is an
            # ordinary nonresident year after a resident one — the SPT is applied year by year.
            reasons.append(
                f"{EXAMPLE_6_NOTE_PREFIX} AFTER A RESIDENT ONE — your {year - 1} return is recorded as a resident's "
                f"(or dual-status) return, and the same visa timeline and day counts make {year - 1} a resident year "
                f"too, so this is not a contradiction: the substantial presence test is applied year by year (IRS "
                f"Example 6, a B-2 visitor who became an F-1 student: \"Since the substantial presence test is "
                f"applied on a year-to-year basis, R is a nonresident for calendar year 2024.\"), and prior-year "
                f"residency carries to January 1 only for someone who \"is a United States resident for any part of "
                f"the current year\" (Treas. Reg. 301.7701(b)-4(e)(1)). The {year - 1} residency ending date is a "
                f"{year - 1} question (by default December 31 of {year - 1})."
            )
            citations.extend([CITATION_RESIDENCY_EXAMPLES, CITATION_RESIDENCY_DATES])
        else:
            # JF5b: made the FIRST reason (ahead of any "may be WRONG" caveat) — a labeled
            # judgment about whether the facts are complete, never a definitive answer.
            definitive = False
            open_questions.extend(["immigration.visa_timeline", "immigration.first_us_entry"])
            reasons.insert(0, _prior_year_contradiction_reason(periods, days, year, exempt, stay_list))
            citations.append(CITATION_RESIDENCY_DATES)

    if may_flip:
        definitive = False

    # JR1 review (TR-6): an answer open ONLY for a recount of recorded day counts (the near-183 band, a
    # non-exempt lookback year beside a capped one) is settled once those counts come from I-94 travel history —
    # the rule intake, the estimate and this tool share, so a ready intake is a definitive estimate.
    recount = [q for q in open_questions if q != "immigration.first_us_entry"]
    if not definitive and not may_flip and recount and all(
        q.startswith("residency.days_in_us.") and q.rsplit(".", 1)[1].isdigit()
        and int(q.rsplit(".", 1)[1]) in documented and int(q.rsplit(".", 1)[1]) in days
        for q in recount
    ) and not unsplit_total:
        definitive = True
        open_questions = [q for q in open_questions if q not in recount]
        reasons.append(
            f"{DOCUMENTED_DAYS_PREFIX} — the recount this answer asks for is done: the day counts for "
            f"{_year_list(sorted(int(q.rsplit('.', 1)[1]) for q in recount))} come from I-94 travel history "
            f"(documented_days), not memory, so the answer is settled on them."
        )

    if prior_form_reason is not None and not prior_form_unsettled:
        reasons.append(prior_form_reason)

    if any(rec.year == year and not rec.exempt and "student exemption does NOT apply" in (rec.reason or "")
           for rec in exempt.records):
        # P-045 audit (control iii): a 6th student year is never treated as exempt on the engine's own — said here.
        reasons.append(STUDENT_LIMIT_REASON.replace("{year}", str(year)))
        citations.append(CITATION_PUB519_2025)
    fyc: FirstYearChoiceStatus | None = None
    if not is_lawful_permanent_resident:
        fyc = _first_year_choice(
            periods, days, year, countable_current=adjusted.get(year, 0), spt_met=spt.meets_spt,
            prior_resident=prior_resident, following=following, exempt=exempt,
            stays=stay_list, present=present.get(year),
        )
        if classification == "nonresident" and adjusted.get(year, 0) >= 31 and prior_year_resident is not True:
            reasons.append(_first_year_choice_reason(fyc))
            citations.append(CITATION_PUB519_2025)

    if (
        first_entry is None and not is_lawful_permanent_resident and classification != "resident"
        and any(r.exempt for r in exempt.records)
    ):
        # Non-blocking: earlier F/J/M/Q years than the timeline shows would change the exempt count.
        open_questions.append("immigration.first_us_entry")

    if classification == "dual_status_candidate":
        return_form: ReturnForm = "dual_status"
    elif not definitive:
        return_form = "undetermined"
    else:
        return_form = "1040" if classification == "resident" else "1040-NR"
    supported = return_form != "dual_status"

    without_election: Classification | None = None
    if section_6013_election:
        # P-018: the election overrides the SPT answer for income tax, and only for
        # income tax — the day-count answer is kept, never discarded. Which choice it
        # is follows from that answer: a full-year nonresident is the 6013(g) spouse;
        # otherwise the spouse's facts (not given here) decide between (g) and (h).
        no_facts = not periods and not days and not is_lawful_permanent_resident
        without_election = None if no_facts else classification
        effect, precondition, _statement = section_6013_texts(
            section_6013_kind(without_election, None, recorded=True)
        )
        lead = (
            f"§6013(g)/(h) election applied: RESIDENT for all of {year}, whatever the substantial presence "
            f"test says, and no dual-status split. {effect} {precondition} {SECTION_6013_FICA}"
        )
        if no_facts:
            reasons = [
                lead,
                "No visa timeline or day counts were given, so the answer WITHOUT the election is not computed "
                "(classification_without_election is None) — record them to check the precondition and FICA.",
            ]
        else:
            reasons = [
                lead,
                f"Without the election the visa timeline and day counts give "
                f"'{without_election}' for {year} (classification_without_election); the reasons below "
                f"explain that answer, which still decides the precondition above and FICA.",
                *reasons,
            ]
        classification = "resident"
        citations.append(CITATION_SECTION_6013)
        definitive, return_form, supported, start_date = True, "1040", True, None

    return ClassificationResult(
        target_year=year,
        classification=classification,
        reasons=reasons,
        inputs={
            "visa_periods": _serialize_periods(periods),
            "days_by_year": days,
            "target_year": year,
            "is_lawful_permanent_resident": is_lawful_permanent_resident,
            "section_6013_election": section_6013_election,
            "prior_year_resident": prior_year_resident,
            "first_us_entry": first_entry.isoformat() if first_entry else None,
            "lpr_start": lpr_date.isoformat() if lpr_date else None,
            "first_day_present": first_present.isoformat() if first_present else None,
            "following_year_days": following,
            "documented_days": sorted(documented) if documented else None,
            "prior_year_return_form": prior_year_return_form,
            **({"stays": [[a.isoformat(), b.isoformat()] for a, b in stay_list]} if stay_list else {}),
        },
        work="\n".join(work_lines),
        citations=_dedup_citations(citations),
        spt=spt,
        exempt_years=exempt,
        is_lawful_permanent_resident=is_lawful_permanent_resident,
        section_6013_election=section_6013_election,
        classification_without_election=without_election,
        nonresident_may_flip=may_flip,
        prior_year_resident=prior_year_resident,
        definitive=definitive,
        open_questions=_dedup(open_questions),
        return_form=return_form,
        supported=supported,
        unsupported_reason=None if supported else dual_status_unsupported_reason(year),
        residency_starting_date=start_date.isoformat() if start_date else None,
        first_year_choice=fyc,
    )


CONTRADICTION_PREFIX = "CONTRADICTION"


def _prior_year_conflict(
    periods: list[_Period], days: dict[int, int], year: int, exempt, *, exempt_only: bool = False,
    stays: list[tuple[date, date]] | None = None,
) -> str:
    """The clause naming why the recorded facts cannot support a resident's return for year-1, or ''.

    ``exempt_only``: only a year neither the substantial presence test nor the First-Year Choice
    can make a resident year: fully exempt, or fewer than 31 recorded days. The other
    nonresident-year conflict is judged only when year-1's days are recorded, and it is worded
    as the substantial presence test's answer — the First-Year Choice (IRC 7701(b)(4)) can still
    make such a year a resident year for its last part."""
    prior = year - 1
    if prior in exempt.fully_exempt_years:
        return (
            f" — and the recorded visa timeline makes {prior} itself a FULLY exempt-individual year (its days do "
            f"not count as U.S. presence), so on these facts {prior} could not have been a substantial-presence "
            f"year, which conflicts with a resident's return for {prior}"
        )
    if days.get(prior, 31) < 31:
        return (
            f" — and the same visa timeline and day counts classify {prior} itself as a NONRESIDENT year: the "
            f"{days[prior]} day(s) recorded for it are fewer than the 31 that the substantial presence test and the "
            f"First-Year Choice each ask for (IRC 7701(b)(3)(A)(i), (4)(A)(iv)(I)), which conflicts with a resident's "
            f"return for {prior} unless you held a green card then"
        )
    if exempt_only or prior not in days:
        return ""
    try:
        own = _classify(periods, days, prior, derive_prior=False, stays=stays) if periods else None
    except (ValueError, AssertionError):
        own = None
    if own is not None and own.classification == "nonresident" and not own.nonresident_may_flip:
        return (
            f" — and the same visa timeline and day counts classify {prior} itself as a NONRESIDENT year on the "
            f"substantial presence test, which conflicts with a resident's return for {prior} unless the First-Year "
            f"Choice (IRC 7701(b)(4)) was made for it"
        )
    return ""


PRIOR_YEAR_UNKNOWN_PREFIX = "WHETHER THE PRIOR YEAR WAS A RESIDENT YEAR IS NOT KNOWN"
_PRIOR_CHOICE_OPEN_CLAUSE = "the First-Year Choice was open for it"


def _prior_unknown_reason(year: int, periods: list[_Period], settle: list[str], *, green_card: bool) -> str:
    """Why a split year is not settled: the prior year could have been a resident year (JR1 review, TR-1 / TR-9).
    Pub 519 (2025) p. 10, Residency during the preceding year — quoted in PRIOR_YEAR_RESIDENCY_LAW."""
    prior = year - 1
    what: list[str] = []
    if "immigration.visa_timeline" in settle:
        what.append(
            "no visa timeline is recorded — the status you held before the green card, with its dates, or the day you "
            "entered on an immigrant visa"
            if green_card and not periods else
            f"the visa timeline does not classify {prior} — record every period from your first U.S. entry"
        )
    missing = [q.rsplit(".", 1)[1] for q in settle if q.startswith("residency.days_in_us.")]
    if missing:
        what.append(f"the days you were present in the U.S. in {', '.join(missing)} (0 is a valid answer)")
    if "prior_filings.return_form" in settle:
        what.append(
            f"the return you filed for {prior}: on these facts {prior} was a nonresident year under the substantial "
            f"presence test, but {_PRIOR_CHOICE_OPEN_CLAUSE} (the {year} test is met), and a dual-status "
            f"{prior} return making that choice treats you as a U.S. resident for part of {prior} (Pub 519 (2025) "
            f"p. 10: \"you can choose to be treated as a U.S. resident for part of 2025\"; IRS Example 8: \"S could "
            f"make the first-year choice ... and qualify for a residency starting date of 08-15-2024\")"
        )
    return (
        f"{PRIOR_YEAR_UNKNOWN_PREFIX} — so this split-year answer is not settled: if you were a U.S. resident during "
        f"any part of {prior}, {year} is a resident year from January 1 instead, with no split. "
        f"{PRIOR_YEAR_RESIDENCY_LAW} Record {'; and '.join(what) if what else 'the facts for ' + str(prior)}, then "
        f"rerun."
    )


PRIOR_YEAR_CHOICE_PREFIX = "THE PRIOR-YEAR RETURN AND THE FIRST-YEAR CHOICE"


def _prior_choice_not_filed_reason(year: int) -> str:
    """'not_filed' recorded for a prior year whose own First-Year Choice was open (JR1 review, round 2, TR-9)."""
    prior = year - 1
    return (
        f"{PRIOR_YEAR_CHOICE_PREFIX} — your {prior} return is recorded as 'not_filed'. On these facts {prior} was a "
        f"nonresident year under the substantial presence test, and only the First-Year Choice could have made it a "
        f"resident year — a choice made on a filed return: Pub 519 ({prior}) pp. 10-11, \"You must attach a "
        f"statement to Form 1040 or 1040-SR to make the first-year choice for {prior}\", and \"If you do not follow "
        f"the procedures discussed here for making the first-year choice, you will be treated as a nonresident alien "
        f"for all of {prior}\" (unless \"you can show by clear and convincing evidence that you took reasonable "
        f"actions to become aware of the filing procedures and significant steps to comply with the procedures\"). "
        f"So {prior} is read as a nonresident year, and {year}'s residency starts on its residency starting date. If "
        f"you still file the {prior} return making the choice (a dual-status return with the choice statement), "
        f"record 'dual_status' for {prior} and rerun."
    )


def _prior_choice_election_reason(year: int) -> str:
    """A joint return under the §6013(g)/(h) election recorded for a prior year whose own First-Year Choice was
    open (JR1 review, round 2, TR-9): whether that was a resident year turns on which election it was."""
    prior = year - 1
    return (
        f"{PRIOR_YEAR_UNKNOWN_PREFIX} — so this answer is not settled, and the recorded facts cannot settle it: your "
        f"{prior} return is recorded as a joint Form 1040 under the §6013(g)/(h) election, and on these facts {prior} "
        f"was a nonresident year under the substantial presence test with the First-Year Choice open. Which election "
        f"that return made decides it, and the recorded form does not say: the IRC 6013(h) choice needs you to be \"a "
        f"resident alien or U.S. citizen at the end of the year\" (Pub 519 ({prior}) p. 11, Choosing Resident Alien "
        f"Status) — on these facts only through the First-Year Choice, which makes {prior} a resident year and {year} "
        f"a resident year from January 1; an IRC 6013(g) election (a citizen or resident spouse) needs no First-Year "
        f"Choice, and it is not read as residency (a judgment: the election treats the spouse as a resident \"for "
        f"purposes of chapter 1\", IRC 6013(g)(1)). If the election is still in effect for {year}, record "
        f"residency_facts.section_6013_election true (both spouses are then residents for the whole year). "
        f"Otherwise prepare the {year} return outside taxfill (a paid preparer, or Pub 519 by hand)."
    )


def prior_year_choice_reason(result: ClassificationResult) -> str | None:
    """The reason that reads a 'not_filed' prior year as one whose First-Year Choice was not made, or None."""
    return next((r for r in result.reasons if r.startswith(PRIOR_YEAR_CHOICE_PREFIX)), None)


def prior_year_choice_open(result: ClassificationResult) -> bool:
    """True when ``result`` waits on the return filed for the prior year because that year's own First-Year
    Choice was open (JR1 review, TR-9) — the prior-year question is then worded around that choice."""
    return any(r.startswith(PRIOR_YEAR_UNKNOWN_PREFIX) and _PRIOR_CHOICE_OPEN_CLAUSE in r for r in result.reasons)


PRIOR_YEAR_CHECK_PREFIX = "CHECK THE PRIOR-YEAR RETURN"


def _prior_year_check_reason(year: int, conflict: str) -> str:
    """The first-position judgment when the SPT is met but the recorded facts cannot support the
    recorded prior-year resident's return (JF5b): the classification stands, the flag names why."""
    prior = year - 1
    return (
        f"{PRIOR_YEAR_CHECK_PREFIX} — a judgment about the recorded facts, not a determination: your {prior} return "
        f"is recorded as a resident's (or dual-status) return, so {year} is treated as a resident year from January "
        f"1{conflict}. The form is evidence, never the test — {_RESIDENT_IF_AND_ONLY_IF}. Two readings: (a) the "
        f"visa timeline or the day counts are incomplete (e.g. exempt years really past the student limit), and "
        f"resident from January 1 stands; (b) the {prior} return was filed on the wrong form (a Form 1040 filed by "
        f"an exempt F/J student does not make anyone a resident), so {prior} was not a resident year, and {year}'s "
        f"residency starts on the residency starting date — the first day of presence that is not an "
        f"exempt-individual day (IRC 7701(b)(2)(A)(i), (iii)) — which splits {year} (a dual-status year) unless that "
        f"is January 1. Under reading (b) the {prior} return itself may need to be corrected with Form 1040-X, as a "
        f"Form 1040-NR ({_FORM_1040X_SWITCH}). Record the full visa timeline from your FIRST U.S. entry and the days "
        f"for every year it covers, then rerun."
    )


def _prior_year_contradiction_reason(
    periods: list[_Period], days: dict[int, int], year: int, exempt, stays: list[tuple[date, date]] | None = None,
) -> str:
    """The first-position reason for a prior-year resident whose recorded facts fail the SPT (JF5b)."""
    prior = year - 1
    conflict = _prior_year_conflict(periods, days, year, exempt, stays=stays)
    return (
        f"{CONTRADICTION_PREFIX} — a judgment about whether the recorded facts are complete, not a determination: "
        f"you were a U.S. resident during {prior} (the prior-year residency fact: a resident's or a dual-status "
        f"return for {prior}), but on the visa timeline and day counts recorded here the substantial presence "
        f"test is NOT met for {year}{conflict}. On complete facts that answer would stand — "
        f"{_RESIDENT_IF_AND_ONLY_IF}, and prior-year residency carries to January 1 only for someone who \"is a "
        f"United States resident for any part of the current year\" (Treas. Reg. 301.7701(b)-4(e)(1)) — so the "
        f"classification stays 'nonresident', but it is NOT definitive. Three readings: (1) the visa timeline or "
        f"day counts are incomplete — e.g. a timeline that starts too late marks years as exempt-individual years "
        f"that were really past the student limit (IRC 7701(b)(5)(E)(ii): no student exemption \"For any calendar "
        f"year after the 5th calendar year for which an individual was an exempt individual\", unless the "
        f"individual establishes what it requires), and those days would then count; (2) the {prior} return was "
        f"filed on the wrong form (a Form 1040 filed by an exempt F/J student does not make anyone a resident); "
        f"(3) you genuinely left the United States or became an exempt individual again, so {year} is a full "
        f"nonresident year and {prior}'s residency ended on its residency termination date. Record what settles "
        f"it: the full visa timeline from your FIRST U.S. entry (every F/J/M/Q period), the days in the U.S. for "
        f"every year it covers, and the return you actually filed for {prior} (prior_filings.return_forms) — then "
        f"rerun."
    )


MAY_FLIP_PREFIX = "IMPORTANT — this nonresident result may be WRONG"


def may_flip_reason(result: ClassificationResult) -> str | None:
    """classify's "may be WRONG" reason when ``nonresident_may_flip`` is set, else None (JF5b.6)."""
    if not result.nonresident_may_flip:
        return None
    return next((r for r in result.reasons if r.startswith(MAY_FLIP_PREFIX)), None)


def missing_lookback_years(visa_periods: Iterable[Any], days_by_year: Mapping[Any, int], target_year: int) -> list[int]:
    """The preceding lookback years (target-1 / target-2) a declared period covers but
    ``days_by_year`` lacks — the years classify counts as 0 with a warning."""
    periods = _normalize_periods(visa_periods, categories=False)
    days = _normalize_days(days_by_year)
    return sorted(
        y for y in (target_year - 1, target_year - 2)
        if y not in days and any(_ordinals_in_year(p, y) for p in periods)
    )


def prior_year_contradiction(result: ClassificationResult) -> str | None:
    """The CONTRADICTION reason of a prior-year resident who fails the SPT, or None (JF5b)."""
    return next((r for r in result.reasons if r.startswith(CONTRADICTION_PREFIX)), None)


def prior_year_check(result: ClassificationResult) -> str | None:
    """The CHECK THE PRIOR-YEAR RETURN judgment (SPT met, the recorded prior-year return unsupported), or None."""
    return next((r for r in result.reasons if r.startswith(PRIOR_YEAR_CHECK_PREFIX)), None)


def timeline_completeness(visa_periods: Iterable[Any], target_year: int, first_us_entry: Any = None) -> list[str]:
    """POSITIVE evidence that the visa timeline leaves out earlier U.S. time (JR1, P-043), as plain-language
    clauses; [] when there is none (the timeline is then assumed complete): a ``first_us_entry`` before the
    first declared period, or a first period on OPT / STEM OPT / cap-gap — which, under immigration law
    (USCIS, not an IRS text), only follows earlier study."""
    year = _validate_target_year(target_year)
    periods = _normalize_periods(visa_periods)
    return _truncation_evidence(periods, _coerce_date(first_us_entry, "first_us_entry", required=False), year)


def first_year_choice_status(
    visa_periods: Iterable[Any],
    days_by_year: Mapping[Any, int],
    target_year: int,
    *,
    following_year_days: int | None = None,
    prior_year_resident: bool | None = None,
    first_us_entry: Any = None,
    stays: Iterable[Any] | None = None,
) -> FirstYearChoiceStatus:
    """Pub 519's First-Year Choice for ``target_year`` (JR1, P-043): REFUSED (``available`` False, with the reason)
    unless the substantial presence test is met for ``target_year + 1`` on ``following_year_days`` — Pub 519
    (2025): "You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence
    test for 2026" — and never assembled (``supported`` False: the choice makes the year a dual-status year)."""
    result = classify(
        visa_periods, days_by_year, target_year, prior_year_resident=prior_year_resident,
        first_us_entry=first_us_entry, following_year_days=following_year_days, stays=stays,
    )
    assert result.first_year_choice is not None  # set for every classification without a green card
    return result.first_year_choice


# The reasons a caller must not drop when it summarizes a classification (JR1, P-043): they can change the
# return or say the answer is not settled. classify's own reason texts, matched by their stable openings.
_MATERIAL_REASON_STARTS = (
    MAY_FLIP_PREFIX,
    CONTRADICTION_PREFIX,
    PRIOR_YEAR_CHECK_PREFIX,
    RESIDENCY_START_PREFIX,
    GREEN_CARD_START_PREFIX,
    FIRST_YEAR_CHOICE_PREFIX,
    PRIOR_YEAR_UNKNOWN_PREFIX,
    PRIOR_YEAR_CHOICE_PREFIX,
    DOCUMENTED_DAYS_PREFIX,
    "Closer-connection exception exists",
    "The visa timeline looks incomplete",
    "Note: the visa timeline looks incomplete",
)
_MATERIAL_REASON_PARTS = ("is close to the 183-day threshold", "recount days present in", DOUBLE_CHECK_PREFIX)


def material_reasons(result: ClassificationResult) -> list[str]:
    """classify's reasons that can change the return or unsettle the answer — the recount, the closer
    connection, the First-Year Choice, the residency and green-card starting dates, a truncated timeline,
    the prior-year judgments (JR1: forwarded by the estimate and intake, never dropped)."""
    return [
        r for r in result.reasons
        if r.startswith(_MATERIAL_REASON_STARTS) or any(part in r for part in _MATERIAL_REASON_PARTS)
    ]


def nonresident_rests_on_missing_lookback(visa_periods: Iterable[Any], days_by_year: Mapping[Any, int], target_year: int) -> bool:
    """True when a preceding lookback year the visa timeline covers is missing from ``days_by_year``.

    :func:`classify` counts such a year (``target_year - 1`` or ``target_year - 2``)
    as 0 days, with a warning. Intake's classification treats any 'nonresident'
    answer resting on one as unknown and asks for the days (the conservative
    interview rule). The IRC 6013(g)(3) gate uses the narrower
    :func:`certain_nonresident` instead, because there "unknown" applies the
    election.
    """
    periods = _normalize_periods(visa_periods)
    days = _normalize_days(days_by_year)
    covered: set[int] = set()
    for p in periods:
        end_year = min(p.end.year if p.end else target_year, target_year)
        covered.update(range(p.start.year, end_year + 1))
    return any(y not in days and y in covered for y in (target_year - 1, target_year - 2))


def certain_nonresident(
    visa_periods: Iterable[Any], days_by_year: Mapping[Any, int], target_year: int,
    *, prior_year_resident: bool | None = None, first_us_entry: Any = None, documented_days: Iterable[int] | None = None,
) -> bool:
    """True when the facts classify 'nonresident' definitively (JR1: ``definitive``) — no missing
    lookback year or provably truncated timeline could flip it, and no recount could.

    The IRC 6013(g)(3) gate on the §6013(g)/(h) election (P-018): the election
    "shall not apply for any taxable year if neither spouse is a citizen or resident
    of the United States at any time during such year", judged on the recorded facts.
    A nonresident answer that real presence in a missing lookback year could turn
    resident (``nonresident_may_flip``) is not certain; one that cannot turn on the
    missing years is. The estimator and intake both call this, so they never
    disagree on whether the election is available. A prior-year resident
    (``prior_year_resident`` True — PriorFilings.return_forms) is never a certain
    nonresident: failing the SPT then contradicts the recorded prior year (JF5b).
    """
    if prior_year_resident is True:
        return False
    try:
        result = classify(visa_periods, days_by_year, target_year, first_us_entry=first_us_entry,
                          documented_days=documented_days)
    except (ValueError, AssertionError):
        return False
    return result.classification == "nonresident" and not result.nonresident_may_flip and result.definitive
