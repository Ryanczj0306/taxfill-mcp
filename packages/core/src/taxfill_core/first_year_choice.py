"""The First-Year Choice (IRC 7701(b)(4)) for TY2025 — calc op ``first_year_choice`` (P-045, FY1).

What it does: says whether the choice CAN be made for 2025 on the facts given, which facts are missing, whether it is
still waiting on the 2026 substantial presence test, which 31-day period qualifies and the residency starting date it
gives, a DRAFT of the statement the choice needs, and the timing. It NEVER makes the choice: ``elected`` is True only
when the caller passes ``elect=True`` AND every condition is met, and even then the choice is made only by the filer,
by attaching the signed statement to a filed Form 1040 — taxfill files nothing.

Sources, read 2026-12-20 (the texts are quoted in the result):

* IRC 7701(b)(4) (the election) via IRS Pub. 519 (2025), ch. 1, First-Year Choice, pp. 10-11: "If you do not meet
  either the green card test or the substantial presence test for 2024 or 2025 and you did not choose to be treated
  as a resident for part of 2024, but you meet the substantial presence test for 2026, you can choose to be treated
  as a U.S. resident for part of 2025. To make this choice, you must: 1. Be present in the United States for at least
  31 days in a row in 2025, and 2. Be present in the United States for at least 75% of the number of days beginning
  with the first day of the 31-day period and ending with the last day of 2025. For purposes of this 75% requirement,
  you can treat up to 5 days of absence from the United States as days of presence in the United States." "When
  counting the days of presence in (1) and (2) above, do not count the days you were in the United States under any
  of the exceptions discussed earlier under Days of Presence in the United States." (exempt-individual days count
  neither as presence nor as absence: the person was in the United States).
* The residency starting date: "the first day of the earliest 31-day period (described in (1) above) that you use to
  qualify for the choice"; "If you are present for more than one 31-day period but you satisfy condition (2) above
  only for a later 31-day period, your residency starting date is the first day of the later 31-day period."
  Examples 1 and 2 (Juan DaSilva: Nov 1 - Dec 1 and Dec 17 - Dec 31 present, 46 / 61 = 75.4%; and with five more
  days of absence) are regression tests. A day of arrival or departure is a day of presence (Example 1 counts
  December 1, the day of departure, inside the 31-day period).
* The statement: "You must attach a statement to Form 1040 or 1040-SR to make the first-year choice for 2025. The
  statement must contain your name and address and specify the following. • That you are making the first-year
  choice for 2025. • That you were not a resident in 2024. • That you are a resident under the substantial presence
  test in 2026. • The number of days of presence in the United States during 2026. • The date or dates of your 31-day
  period of presence and the period of continuous presence in the United States during 2025. • The date or dates of
  absence from the United States during 2025 that you are treating as days of presence."
* Timing: "You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for
  2026. If you have not met the test for 2026 as of April 15, 2026, you can request an extension of time for filing
  your 2025 Form 1040 or 1040-SR until a reasonable period after you have met that test. To request an extension to
  file until October 15, 2026, use Form 4868. ... You should pay with this extension the amount of tax you expect to
  owe for 2025 figured as if you were a nonresident alien the entire year. You can use Form 1040-NR to figure the
  tax." "Once you make the first-year choice, you may not revoke it without the approval of the IRS." "If you do not
  follow the procedures discussed here for making the first-year choice, you will be treated as a nonresident alien
  for all of 2025. However, this does not apply if you can show by clear and convincing evidence that you took
  reasonable actions to become aware of the filing procedures and significant steps to comply with the procedures."
* The year it makes: a dual-status year (Pub. 519 (2025) ch. 6), filed on paper ("Dual-status taxpayers cannot e-file
  their U.S. income tax return for tax year 2025", p. 48) as a Form 1040 "Dual Status Return" with a Form 1040-NR
  "Dual Status Stmt" — calc op ``dual_status_return`` prepares the wage-only case.

Residency is never inferred from a visa: the days counted come from the presence dates and day counts given, and the
exempt-individual days from the residency engine's exempt-year analysis of the visa timeline (an H-1B label does not
make anyone a resident; an F-1 / OPT / STEM OPT day inside the 5-year student limit is not counted).
"""

from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation
from taxfill_core.residency import (
    _exempt_ordinals,
    _normalize_periods,
    _union_ordinals,
    classify,
)

OP = "first_year_choice"
YEARS = (2025,)
_P519_URL = "https://www.irs.gov/pub/irs-pdf/p519.pdf"
_P519 = Citation(source="IRS Pub. 519 (2025), ch. 1, First-Year Choice (pp. 10-11); ch. 6, Forms To File (p. 48)",
                 url=_P519_URL)
_IRC = Citation(source="IRC 7701(b)(4), First-year election (as summarized by Pub. 519 (2025) pp. 10-11)",
                url="https://www.irs.gov/publications/p519")
_F4868 = Citation(source="Form 4868 (2025), Application for Automatic Extension of Time To File",
                  url="https://www.irs.gov/pub/irs-prior/f4868--2025.pdf")

Status = Literal["available", "pending_next_year_spt", "missing_facts", "not_available"]

RULE_TEXT = (
    "Pub. 519 (2025) pp. 10-11: \"you must: 1. Be present in the United States for at least 31 days in a row in 2025, "
    "and 2. Be present in the United States for at least 75% of the number of days beginning with the first day of the "
    "31-day period and ending with the last day of 2025. For purposes of this 75% requirement, you can treat up to 5 "
    "days of absence from the United States as days of presence in the United States.\" \"When counting the days of "
    "presence in (1) and (2) above, do not count the days you were in the United States under any of the exceptions "
    "discussed earlier under Days of Presence in the United States.\""
)
NO_REVOKE = ("Pub. 519 (2025) p. 11: \"Once you make the first-year choice, you may not revoke it without the "
             "approval of the IRS.\"")
NOT_FOLLOWED = (
    "Pub. 519 (2025) p. 11: \"If you do not follow the procedures discussed here for making the first-year choice, you "
    "will be treated as a nonresident alien for all of 2025. However, this does not apply if you can show by clear and "
    "convincing evidence that you took reasonable actions to become aware of the filing procedures and significant "
    "steps to comply with the procedures.\""
)
WAIT_FOR_SPT = (
    "Pub. 519 (2025) p. 11: \"You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial "
    "presence test for 2026. If you have not met the test for 2026 as of April 15, 2026, you can request an extension "
    "of time for filing your 2025 Form 1040 or 1040-SR until a reasonable period after you have met that test. To "
    "request an extension to file until October 15, 2026, use Form 4868.\" \"You should pay with this extension the "
    "amount of tax you expect to owe for 2025 figured as if you were a nonresident alien the entire year. You can use "
    "Form 1040-NR to figure the tax. Enter the tax on Form 4868.\""
)


def _refuse(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text}")


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    met: bool | None = Field(description="True / False, or None when a missing fact decides it.")
    detail: str


class QualifyingPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: str = Field(description="First day of the qualifying 31-day period = the residency starting date.")
    end_of_31_days: str
    continuous_presence_end: str = Field(description="Last day of the unbroken run of counted presence from start.")
    window_days: int = Field(description="Days from start through December 31, both counted.")
    presence_days: int = Field(description="Counted days of presence in the window (exempt days not counted).")
    absence_days: int = Field(description="Days in the window not physically in the United States.")
    absence_days_treated_as_presence: list[str] = Field(
        description="The fewest absence days (at most 5, earliest first) the 75% test needs — the filer may name "
                    "other absence days of the window instead; the statement lists the ones used.")
    required_days: int = Field(description="ceil(75% x window_days).")
    ratio_exact: str


class NextYearSPT(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int
    status: Literal["met", "not_met", "pending"]
    days_recorded: int | None
    projected_earliest_date: str | None = Field(
        description="PROJECTION: the earliest day the next year's test can be met if the filer is present, in a "
                    "non-exempt status, every day from January 1 — never a fact.")
    days_needed: int | None
    work: str


class FirstYearChoiceResult(BaseModel):
    """The First-Year Choice for one year: eligibility, dates, missing facts, statement draft and timing."""

    model_config = ConfigDict(extra="forbid")

    year: int
    status: Status = Field(description="'available' (every condition met), 'pending_next_year_spt' (everything "
                                       "met but the next year's substantial presence test is not yet recorded), "
                                       "'missing_facts', or 'not_available' (a condition fails).")
    eligible: bool
    elected: bool = Field(description="True ONLY when elect=True was passed and status is 'available'. Never "
                                      "inferred: the filer makes the choice by attaching the signed statement.")
    election_refused_reason: str | None = None
    conditions: list[Condition]
    not_available_reasons: list[str]
    missing_facts: list[str] = Field(description="Stable ids of the facts to collect.")
    residency_starting_date: str | None
    qualifying_period: QualifyingPeriod | None
    earlier_31_day_periods_failing_75_percent: list[str] = Field(
        description="Starts of 31-day periods before the qualifying one that failed the 75% test (Pub. 519: the "
                    "start is the later period's then).")
    next_year_spt: NextYearSPT
    without_the_choice: dict[str, Any] = Field(description="The residency engine's answer for the year without the "
                                                           "choice: classification, return_form, definitive.")
    with_the_choice: str
    statement_draft: str
    statement_is_final: bool = Field(description="False: a DRAFT (placeholders for name, address and TIN; not an "
                                                 "election). True only with elected.")
    timing: list[str]
    next_step: str
    confirm: list[str]
    inputs: dict[str, Any]
    work: str
    citations: list[Citation]


def _date(value: Any, name: str) -> date:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise _refuse(f"{name} must be an ISO date YYYY-MM-DD, got {value!r}.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise _refuse(f"{name} must be an ISO date YYYY-MM-DD, got {value!r}.") from None


def _presence_ordinals(presence: Any, year: int) -> set[int]:
    """Physical-presence days of ``year`` from [{arrive, depart}] (both days counted; depart may be omitted while still
    present, which reads as present through December 31)."""
    if isinstance(presence, (str, bytes)) or not isinstance(presence, list):
        raise _refuse("presence must be a list of {arrive: 'YYYY-MM-DD', depart: 'YYYY-MM-DD' | null} stays in the "
                      "United States (from I-94 travel history), each day of arrival and departure counted as present.")
    out: set[int] = set()
    lo, hi = date(year, 1, 1).toordinal(), date(year, 12, 31).toordinal()
    for i, stay in enumerate(presence):
        if not isinstance(stay, Mapping) or set(stay) - {"arrive", "depart"} or "arrive" not in stay:
            raise _refuse(f"presence[{i}] must be {{arrive, depart?}}, got {stay!r}.")
        arrive = _date(stay["arrive"], f"presence[{i}].arrive")
        depart = date(year, 12, 31) if stay.get("depart") is None else _date(stay["depart"], f"presence[{i}].depart")
        if depart < arrive:
            raise _refuse(f"presence[{i}] departs {depart} before it arrives {arrive}.")
        out.update(range(max(arrive.toordinal(), lo), min(depart.toordinal(), hi) + 1))
    return out


def _iso(ordinal: int) -> str:
    return date.fromordinal(ordinal).isoformat()


def _windows(present: set[int], counted: set[int], year: int) -> tuple[QualifyingPeriod | None, list[str], bool]:
    """(the earliest qualifying period, earlier 31-day period starts that failed 75%, any 31-day run at all)."""
    dec31 = date(year, 12, 31).toordinal()
    ordered = sorted(counted)
    run_from: dict[int, int] = {}
    for o in reversed(ordered):
        run_from[o] = run_from.get(o + 1, 0) + 1
    failed: list[str] = []
    any_run = False
    for s in ordered:
        if run_from[s] < 31:
            continue
        any_run = True
        window = dec31 - s + 1
        pres = sum(1 for o in ordered if o >= s)
        absent = [o for o in range(s, dec31 + 1) if o not in present]
        required = (3 * window + 3) // 4  # ceil(0.75 x window): "at least 75%"
        need = max(0, required - pres)
        if need <= min(5, len(absent)):
            credited = absent[:need]
            return QualifyingPeriod(
                start=_iso(s), end_of_31_days=_iso(s + 30), continuous_presence_end=_iso(s + run_from[s] - 1),
                window_days=window, presence_days=pres, absence_days=len(absent),
                absence_days_treated_as_presence=[_iso(o) for o in credited], required_days=required,
                ratio_exact=f"({pres} + {len(credited)}) / {window} = {Fraction(pres + len(credited), window)} "
                            f"= {float(Fraction(pres + len(credited), window)):.4f}",
            ), failed, any_run
        if (s - 1) not in run_from:  # the first day of a run: one entry per run
            failed.append(_iso(s))
    return None, failed, any_run


def _projected_spt(year: int, counted_cur: int, counted_prev: int) -> tuple[int, str]:
    """Days present in year + 1 the next year's test needs, and the earliest date if present from January 1."""
    nxt = year + 1
    shortfall = Fraction(183) - Fraction(counted_cur, 3) - Fraction(counted_prev, 6)
    need = max(31, -(-shortfall.numerator // shortfall.denominator) if shortfall > 0 else 0)
    return need, (date(nxt, 1, 1) + timedelta(days=need - 1)).isoformat()


def first_year_choice(
    year: int,
    visa_periods: list[Any],
    days_by_year: Mapping[Any, int],
    presence: list[Any] | None = None,
    following_year_days: int | None = None,
    prior_year_resident: bool | None = None,
    prior_year_choice: bool | None = None,
    lawful_permanent_resident: bool = False,
    first_us_entry: Any = None,
    as_of: str | None = None,
    extension_filed: bool | None = None,
    elect: bool = False,
) -> FirstYearChoiceResult:
    """The First-Year Choice for ``year`` (TY2025). See the module docstring for the rules and their sources.

    Args:
        visa_periods / days_by_year / first_us_entry: as the residency tool takes them (days_by_year[year] = the
            whole days physically present in ``year``, exempt days included; the engine excludes them).
        presence: the stays in the United States in ``year`` [{arrive, depart}] from I-94 travel history (both days
            counted). Required for the 31-day and 75% tests; missing -> 'first_year_choice.presence'.
        following_year_days: days present in year + 1 (the next year's substantial presence test); None = pending.
        prior_year_resident: False when year - 1 was a nonresident year (neither test met); None = a missing fact.
        prior_year_choice: False when no First-Year Choice was made for year - 1; None = a missing fact.
        lawful_permanent_resident: True if a green card was held at any time in ``year`` (the choice is then not for
            this year: the green card test decides).
        as_of / extension_filed: today's date (ISO) and whether Form 4868 was filed, for the timing guidance.
        elect: True only when the user has decided to make the choice; taxfill still files nothing.
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise _refuse(f"year must be an int, got {year!r}.")
    if year not in YEARS:
        raise _refuse(f"the First-Year Choice is worked for TY2025 only (its rules were verified against Pub. 519 "
                      f"(2025)); {year} is outside. No answer is given for it.")
    for flag, name in ((elect, "elect"), (lawful_permanent_resident, "lawful_permanent_resident")):
        if not isinstance(flag, bool):
            raise _refuse(f"{name} must be true or false, got {flag!r}.")
    for flag, name in ((prior_year_resident, "prior_year_resident"), (prior_year_choice, "prior_year_choice"),
                       (extension_filed, "extension_filed")):
        if flag is not None and not isinstance(flag, bool):
            raise _refuse(f"{name} must be true, false or null, got {flag!r}.")
    if following_year_days is not None and (isinstance(following_year_days, bool)
                                            or not isinstance(following_year_days, int)
                                            or not 0 <= following_year_days <= 366):
        raise _refuse(f"following_year_days must be a whole number of days 0-366, got {following_year_days!r}.")
    today = _date(as_of, "as_of") if as_of is not None else None
    nxt, prev = year + 1, year - 1

    result = classify(visa_periods, days_by_year, year, is_lawful_permanent_resident=lawful_permanent_resident,
                      prior_year_resident=prior_year_resident, first_us_entry=first_us_entry,
                      following_year_days=following_year_days)
    periods = _normalize_periods(visa_periods)
    exempt_days = _exempt_ordinals(periods, year, result.exempt_years)
    spt = result.spt
    fyc = result.first_year_choice

    conditions: list[Condition] = []
    reasons: list[str] = []
    missing: list[str] = []

    def cond(cid: str, text: str, met: bool | None, detail: str) -> None:
        conditions.append(Condition(id=cid, text=text, met=met, detail=detail))
        if met is False:
            reasons.append(f"{text}: {detail}")

    cond("no_green_card", f"the green card test is not met for {year}", not lawful_permanent_resident,
         "a green card was held in the year: residency follows the green card test, not this choice"
         if lawful_permanent_resident else "no green card in the year")
    cond("no_spt_current", f"the substantial presence test is not met for {year}", not spt.meets_spt,
         f"weighted days {spt.weighted_days_exact} ({spt.work})" if spt.meets_spt else
         f"weighted days {spt.weighted_days_exact} < 183 or fewer than 31 counted days")
    cond("prior_year_nonresident", f"neither test was met for {prev}",
         None if prior_year_resident is None else not prior_year_resident,
         "not recorded (prior_year_resident)" if prior_year_resident is None else
         f"{prev} was a resident year: Treas. Reg. 301.7701(b)-4(e)(1) makes {year} a resident year from January 1"
         if prior_year_resident else f"{prev} was a nonresident year")
    if prior_year_resident is None:
        missing.append("residency.prior_year_resident")
    cond("no_prior_choice", f"no First-Year Choice was made for {prev}",
         None if prior_year_choice is None else not prior_year_choice,
         "not recorded (prior_year_choice)" if prior_year_choice is None else
         f"a choice for {prev} was made" if prior_year_choice else f"no choice was made for {prev}")
    if prior_year_choice is None:
        missing.append("first_year_choice.prior_year_choice")

    period: QualifyingPeriod | None = None
    failed: list[str] = []
    counted: set[int] = set()
    if presence is None:
        missing.append("first_year_choice.presence")
        cond("31_days_in_a_row", f"at least 31 days in a row of counted presence in {year}", None,
             "the stays (presence) are not recorded — the 31-day and 75% tests need dates, not a day count")
        cond("75_percent", f"presence on at least 75% of the days from the 31-day period's start to December 31, {year}",
             None, "the stays (presence) are not recorded")
    else:
        present = _presence_ordinals(presence, year)
        recorded = days_by_year.get(year, days_by_year.get(str(year)))
        if recorded is not None and recorded != len(present):
            raise _refuse(f"the stays give {len(present)} day(s) present in {year} but days_by_year[{year}] is "
                          f"{recorded}: the two records disagree. Recount from the I-94 travel history (each day of "
                          f"arrival and departure counts) and pass the same facts to both.")
        uncovered = present - _union_ordinals(periods, year)
        if uncovered:
            missing.append("immigration.visa_timeline")
        counted = present - exempt_days
        period, failed, any_run = _windows(present, counted, year)
        excluded = len(present & exempt_days)
        excl = (f" ({excluded} day(s) present as an exempt individual are not counted — Pub. 519: \"do not count the "
                f"days you were in the United States under any of the exceptions\")" if excluded else "")
        cond("31_days_in_a_row", f"at least 31 days in a row of counted presence in {year}", any_run,
             (f"{len(counted)} counted day(s){excl}; " + ("a run of 31 counted days exists" if any_run else
                                                           "no run of 31 counted days")))
        cond("75_percent", f"presence on at least 75% of the days from the 31-day period's start to December 31, {year}",
             period is not None if any_run else False,
             f"qualifies from {period.start}: {period.ratio_exact} >= 3/4 (up to 5 absence days treated as presence)"
             if period else "no 31-day period reaches 75% even with 5 absence days treated as presence"
             + (f" (31-day periods starting {', '.join(failed[:4])} fall short)" if failed else ""))

    # The next year's substantial presence test.
    need, projected = _projected_spt(year, spt.days_current_year, spt.days_first_preceding_year)
    if following_year_days is None:
        nys = NextYearSPT(year=nxt, status="pending", days_recorded=None, projected_earliest_date=projected,
                          days_needed=need, work=(
                              f"{nxt} test: days in {nxt} + {spt.days_current_year}/3 + {spt.days_first_preceding_year}/6"
                              f" >= 183 and >= 31 days in {nxt}: at least {need} day(s) present in {nxt}; PROJECTED "
                              f"earliest {projected} if present in a non-exempt status every day from January 1, {nxt}."))
        if "residency.days_in_us." + str(nxt) not in missing:
            missing.append(f"residency.days_in_us.{nxt}")
    else:
        # The engine leaves following_year_spt_met None when it stops at an earlier condition: run the test here.
        engine = fyc.following_year_spt_met if fyc else None
        met = bool(engine) if engine is not None else following_year_days >= need
        nys = NextYearSPT(year=nxt, status="met" if met else "not_met", days_recorded=following_year_days,
                          projected_earliest_date=None, days_needed=need, work=(
                              f"the residency engine ran the {nxt} test on {following_year_days} day(s) present in "
                              f"{nxt}: {'met' if met else 'NOT met'}"
                              + ("" if engine is not None else f" (at least {need} day(s) needed)")
                              + ("" if met or not fyc or not fyc.refused_reason else f" ({fyc.refused_reason})")))
        if not met:
            reasons.append(f"the substantial presence test for {nxt} is not met on {following_year_days} day(s): "
                           f"the choice needs it (Pub. 519 p. 10)")
    conditions.append(Condition(id="next_year_spt", text=f"the substantial presence test is met for {nxt}",
                                met=None if nys.status == "pending" else nys.status == "met", detail=nys.work))

    if reasons:
        status: Status = "not_available"
    elif set(missing) - {f"residency.days_in_us.{nxt}"}:
        status = "missing_facts"
    elif nys.status == "pending":
        status = "pending_next_year_spt"
    else:
        status = "available"
    elected = elect and status == "available"
    refused_election = None
    if elect and not elected:
        refused_election = (f"elect=true is NOT applied: the status is '{status}'"
                            + (f" ({'; '.join(reasons)})" if reasons else
                               f" (missing: {', '.join(missing)})" if missing else "") +
                            ". The choice can be made only when every condition is met and the next year's test is "
                            "met; nothing was elected.")

    # Statement draft (Pub. 519 p. 11's items, in its order).
    start = period.start if period else "[NOT DETERMINED]"
    d26 = str(following_year_days) if following_year_days is not None and nys.status == "met" else (
        f"[NOT YET KNOWN — the {nxt} substantial presence test is not met on the facts recorded]")
    absences = ", ".join(period.absence_days_treated_as_presence) if period and \
        period.absence_days_treated_as_presence else "None"
    head = ("FIRST-YEAR CHOICE STATEMENT — attach to the paper Form 1040 marked \"Dual Status Return\"" if elected else
            "DRAFT — NOT AN ELECTION. taxfill does not make this choice; the filer makes it only by signing this "
            "statement and attaching it to a filed Form 1040")
    statement = "\n".join([
        head,
        "Name: [YOUR NAME]",
        "Address: [YOUR ADDRESS]",
        "Identifying number: [SSN OR ITIN]",
        f"1. I am making the first-year choice under section 7701(b)(4) of the Internal Revenue Code for {year}.",
        f"2. I was not a resident of the United States in {prev}.",
        f"3. I am a resident of the United States under the substantial presence test in {nxt}.",
        f"4. Number of days of presence in the United States during {nxt}: {d26}.",
        (f"5. My 31-day period of presence in {year}: {period.start} through {period.end_of_31_days}; my period of "
         f"continuous presence in the United States in {year}: {period.start} through {period.continuous_presence_end}."
         if period else f"5. 31-day period and period of continuous presence in {year}: [NOT DETERMINED]."),
        f"6. Dates of absence from the United States during {year} that I am treating as days of presence: {absences}.",
    ])

    # Timing.
    due = date(nxt, 4, 15)
    extended = date(nxt, 10, 15)
    timing = [WAIT_FOR_SPT,
              f"Dual-status returns are paper only (Pub. 519 (2025) p. 48: \"Dual-status taxpayers cannot e-file "
              f"their U.S. income tax return for tax year {year}.\"); mail to the dual-status address in the "
              f"Instructions for Form 1040-NR (Austin, TX 73301-0215 without a payment; P.O. Box 1303, Charlotte, NC "
              f"28201-1303 with one).",
              NO_REVOKE]
    if nys.status == "pending":
        timing.append(f"The {nxt} test is not met on the facts recorded; PROJECTED earliest {projected} (if present "
                      f"in a non-exempt status every day from January 1, {nxt}).")
        if projected > extended.isoformat():
            timing.append(f"TIMING RISK: the projected date {projected} is after {extended.isoformat()}, the date Form "
                          f"4868 extends to; Pub. 519 allows filing \"a reasonable period after you have met that "
                          f"test\" but names only Form 4868 — get professional advice before relying on the choice.")
    if today is not None:
        if today <= due and nys.status != "met":
            timing.append(f"As of {today}: file Form 4868 by {due} and pay with it the {year} tax figured as if a "
                          f"nonresident alien the entire year (Form 1040-NR figures it).")
        elif today > extended and (nys.status != "met" or extension_filed is False):
            timing.append(f"As of {today}: {extended} has passed. If no return was filed, the procedure was not "
                          f"followed: {NOT_FOLLOWED} Get professional advice; taxfill does not prepare a late choice.")
        elif today > due and extension_filed is False:
            timing.append(f"As of {today}: {due} has passed with no Form 4868 recorded — the return was due then; "
                          f"interest and penalties may apply. {NOT_FOLLOWED}")
        elif nys.status == "met":
            last = extended if extension_filed else due
            when = (f"due {last}{' (extended by Form 4868)' if extension_filed else ''}" if extension_filed is not None
                    else f"due {due}, or {extended} if Form 4868 was filed (extension_filed not recorded)")
            timing.append(f"As of {today}: the {nxt} test is met, so the Form 1040 and statement may be filed; {when}"
                          + (" — that date has passed: file now and expect interest and penalties." if today > (
                              extended if extension_filed is None else last) else "."))
    elif nys.status == "met":
        timing.append(f"The {nxt} test is met: the Form 1040 and statement may be filed (due {due}, or {extended} "
                      f"with Form 4868).")

    without = {"classification": result.classification, "return_form": result.return_form,
               "definitive": result.definitive, "open_questions": result.open_questions}
    with_choice = (f"a dual-status {year}: a nonresident before {start}, a resident from {start} — Form 1040 marked "
                   f"\"Dual Status Return\" with a Form 1040-NR \"Dual Status Stmt\" (Pub. 519 (2025) p. 48); no "
                   f"standard deduction, no joint return, no head of household, no EIC / education credits (ch. 6)")
    if elected:
        next_step = (f"calc op dual_status_return with direction 'arrival', change_date '{start}', residency_basis "
                     f"'first_year_choice' and first_year_choice = this result; attach the signed statement.")
    elif status == "available":
        next_step = ("Every condition is met. Compare the two outcomes before deciding: the nonresident return "
                     "(return_form above) and calc op dual_status_return with this residency starting date. Pass "
                     "elect=true only after the user decides.")
    elif status == "pending_next_year_spt":
        next_step = f"Wait for the {nxt} test (see timing); meanwhile the {year} return is a nonresident's."
    elif status == "missing_facts":
        next_step = f"Collect: {', '.join(missing)}; then run this op again."
    else:
        next_step = f"The choice is not available: the {year} answer is the residency engine's ({result.return_form})."

    confirm = [
        "Recount the stays from the I-94 travel history (i94.cbp.dhs.gov): each day of arrival and departure is a day "
        "of presence; the 31-day and 75% tests run on those dates.",
        "Exempt-individual days (F/J/M/Q inside the limits) are not counted: the visa timeline decides which days "
        "those are; a visa label alone never makes anyone a resident.",
        "The choice can cost tax: a dual-status year has no standard deduction and no joint return (Pub. 519 ch. 6).",
    ]
    work = (f"{year}: classification without the choice '{result.classification}' (return {result.return_form}); "
            f"{len(counted)} counted day(s) of presence; "
            + (f"qualifying period from {period.start}: {period.ratio_exact}. " if period else "no qualifying period. ")
            + nys.work)
    return FirstYearChoiceResult(
        year=year, status=status, eligible=status == "available", elected=elected,
        election_refused_reason=refused_election, conditions=conditions, not_available_reasons=reasons,
        missing_facts=missing, residency_starting_date=period.start if period and not reasons else None,
        qualifying_period=period, earlier_31_day_periods_failing_75_percent=failed if period else [],
        next_year_spt=nys, without_the_choice=without, with_the_choice=with_choice, statement_draft=statement,
        statement_is_final=elected, timing=timing, next_step=next_step, confirm=confirm,
        inputs={"year": year, "visa_periods": result.inputs.get("visa_periods"), "days_by_year": result.inputs.get(
            "days_by_year"), "presence": presence, "following_year_days": following_year_days,
                "prior_year_resident": prior_year_resident, "prior_year_choice": prior_year_choice,
                "lawful_permanent_resident": lawful_permanent_resident, "first_us_entry": first_us_entry,
                "as_of": as_of,
                "extension_filed": extension_filed, "elect": elect},
        work=work, citations=[_P519, _IRC, _F4868],
    )
