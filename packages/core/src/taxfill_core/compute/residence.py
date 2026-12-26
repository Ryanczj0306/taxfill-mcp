"""The person's residency for the return, settled or with what is missing.

``residency_profile.classify_person`` decides. As on the residency page of the web app, an answer the engine calls not
definitive is no answer, and neither is one that rests on a fact only the questionnaire knows is open: citizen or green
card, since when, the tax year's own days, a stay that ended before December 31.

A couple can choose to be treated as residents whatever their own residency is (IRC 6013(g) and (h)): joint_choice.py.
:func:`joint_return` and :func:`choice_continues` say it as far as only one of the two is settled; nobody's choice is ever
made here."""
from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any, Literal

from taxfill_core import first_year_choice, residency, residency_profile
from taxfill_core.calc import presence_days_by_year
from taxfill_core.compute.models import FirstYear, Note, Person, Problem, Residency
# Private in core: one rule for when an election is in effect, or open to the couple, and for the spouse's own residency.
from taxfill_core.intake import _classification_from_facts, _election_in_effect, _election_unavailable, _married_for_year
from taxfill_core.presence import PresenceError, count_presence, presence_years, stays_onward
from taxfill_core.schemas.profile import Profile, ResidencyFacts

__all__ = ["FirstYearChoice", "JointReturn", "choice_closed_by", "choice_continues", "choice_left", "choice_sent",
           "death_year", "first_year", "joint_return", "resident_last_year", "settle", "spouse_residency", "spouse_us_person"]

Interview = Mapping[str, Any]
JointReturn = Literal["open", "needs_choice", "chosen", "not_open"]
FirstYearChoice = Literal["made", "closed", "too_early", "not_open", "not_recorded", "not_made"]
# The engine's open questions, as the questionnaire names them.
_ASKED = {
    "immigration.visa_timeline": "visa_periods",
    "immigration.first_us_entry": "first_entry",
    "immigration.lpr_start": "green_card_since",
    "residency.first_day_present": "first_day_present",
    "prior_filings.return_form": "filed_forms",
}


class _Open:
    def __init__(self, unknown: list[str], who: Person):
        self.unknown, self.who = unknown, who
        self.problems: list[Problem] = []

    def ask(self, question: str, year: int | None = None) -> None:
        known = f"{self.who}.{question}" not in self.unknown
        found = Problem(
            code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
            params={"question": question, "person": self.who, **({} if year is None else {"year": year})})
        if found not in self.problems:
            self.problems.append(found)

    def say(self, code: str, kind: str = "out_of_scope", **params: Any) -> None:
        self.problems.append(Problem(code=code, params=params, kind=kind))


def _value(answer: Any) -> Any:
    return answer.value if residency_profile.answered(answer) else None


def _practical_training(period: Any) -> bool:
    """OPT is work after or beside the studies, all of it in F-1 or M-1 status: a sub-status, or a word in the status."""
    return period.sub_status in ("opt", "stem_opt", "cap_gap") or re.search(r"\bOPT\b", period.status.upper()) is not None


def _facts_of(profile: Profile, interview: Interview, who: Person) -> tuple[Any, Any, ResidencyFacts | None]:
    """Who the person is, the visas and the recorded days. The green card date and the citizenship of a spouse are in the
    questionnaire's answers, not in the profile."""
    if who == "taxpayer":
        return profile.identity, profile.immigration, profile.residency_facts
    spouse = profile.household.spouse if profile.household is not None else None
    if spouse is None:
        return None, None, None
    since = (interview.get("green_card_since") or {}).get("spouse") if _value(spouse.us_person) else None
    country = (interview.get("return_answers") or {}).get("spouse.country_of_citizenship")
    return SimpleNamespace(us_person=spouse.us_person, citizenship_country=SimpleNamespace(value=country) if country else None, lpr_start=SimpleNamespace(
        value=date.fromisoformat(since)) if since else None), spouse.immigration, spouse.residency_facts


def settle(
    profile: Profile, interview: Interview, year: int, today: date, who: Person = "taxpayer",
) -> tuple[Residency | None, list[Problem], list[Note]]:
    """The person's own residency for ``year``, or the problems that keep it open. What a couple chose is not in it
    (joint_choice.py), but for a choice that another program recorded: which of the two it was, that record does not say."""
    out = _Open(interview.get("unknown") or [], who)
    person, imm, recorded = _facts_of(profile, interview, who)
    periods = sorted(imm.visa_timeline, key=lambda p: p.start) if imm is not None else []
    in_year = [p for p in periods if p.start.year <= year and (p.end is None or p.end.year >= year)]
    since = _value(person.lpr_start) if person is not None else None
    us = _value(person.us_person) if person is not None else None
    chosen = (interview.get("us_status") or {}).get(who)
    if _election_in_effect(profile, year):
        out.say("section_6013_election_not_covered")
        return None, out.problems, []
    if us is None:
        out.ask("us_status")
        return None, out.problems, []
    if us and chosen == "green_card" and since is None:
        out.ask("green_card_since")
        return None, out.problems, []

    def settled(**kw: Any) -> Residency:
        return Residency(country=_value(person.citizenship_country), statuses_in_year=[p.status for p in in_year],
                         practical_training=any(_practical_training(p) for p in in_year), **kw)

    if us and chosen == "citizen":
        # A citizen has neither a green card that starts in the year or later nor a visa that reaches it.
        if since is not None and since > date(year, 1, 1):
            out.say("facts_contradict", "missing", questions=["us_status", "green_card_since"])
        if in_year or any(p.start.year > year for p in periods):
            out.say("facts_contradict", "missing", questions=["us_status", "visa_periods"])
        return (None if out.problems else settled(status="resident", citizen=True)), out.problems, []
    if residency_profile.us_person_for_year(person, year) and not periods and (
            not residency_profile.green_card_in_year(person, year)):
        return settled(status="resident", citizen=False), [], []

    if who == "spouse" and not us and not periods and (interview.get("ever_in_us") or {}).get(who) is False:
        never = residency.classify([], residency_profile.days_by_year(recorded), year)
        return settled(status="nonresident", result=never.model_dump(mode="json"), next_year="nonresident"), [], []
    facts, stays, so_far, onward = _presence(imm, recorded, interview, year, today, out)
    if out.problems:
        return None, out.problems, []
    classified = _classifier(profile, who, person, imm, facts, stays, year)
    result, met_on = classified(), None
    if so_far is not None and result is not None and result.classification == "nonresident":
        # The First-Year Choice needs the next year's test. Days still to come cannot undo it once it is met.
        met = classified(so_far)
        if _choice_open(met):
            result, met_on = met, _met_on(lambda days: _choice_open(classified(days)), stays, year + 1, so_far)
    if result is None:
        _not_computed(out, imm, interview, facts, year)
        return None, out.problems, []
    if year not in residency_profile.days_by_year(facts) and not result.is_lawful_permanent_resident:
        out.ask("presence", year)
    if not result.definitive:
        for id_ in result.open_questions:
            if id_.startswith("residency.days_in_us."):
                out.ask("presence", int(id_.rsplit(".", 1)[1]))
            elif id_ in _ASKED:
                out.ask(_ASKED[id_], year - 1 if id_ == "prior_filings.return_form" else None)
        if not out.problems:
            out.say("residency_not_settled", "missing")
    elif result.spt.meets_spt and not result.is_lawful_permanent_resident:
        ended = bool(periods) and all(p.end is not None and p.end < date(year, 12, 31) for p in periods)
        left = last_day_here(result, onward) or (max(p.end for p in periods) if ended else None)
        if left is not None:
            # Pub 519 (2025) ch. 1, Last Year of Residency: residency can end when the stay does, a dual-status year.
            out.say("left_before_year_end", last_day=left.isoformat())
    if out.problems:
        return None, out.problems, []
    notes = []
    if result.classification != "nonresident" and residency.CITATION_CLOSER_CONNECTION in result.citations and (
            not result.is_lawful_permanent_resident and result.spt.meets_spt):
        notes.append(Note(code="closer_connection_not_considered"))
    start = result.residency_starting_date
    status = "dual_status" if result.classification == "dual_status_candidate" else result.classification
    found = settled(status=status, starting_date=date.fromisoformat(start) if start and status == "dual_status" else None,
                    result=result.model_dump(mode="json"), next_year_test_met_on=met_on,
                    next_year={"nonresident": _next_year(result, stays, so_far), "dual_status": "resident"}.get(status))
    return found, out.problems, notes


def _classifier(
    profile: Profile, who: Person, person: Any, imm: Any, facts: ResidencyFacts | None, stays: list[tuple[date, date]], year: int,
) -> Callable[..., residency.ClassificationResult | None]:
    """The engine's answer on the person's facts, for so many days in the year after. Only the taxpayer's earlier returns are
    on record; for a spouse the days of the year before say whether they were a resident then."""
    before = residency_profile.prior_year_resident(profile, year) if who == "taxpayer" else None
    form = residency_profile.prior_year_form(profile, year) if who == "taxpayer" else None

    def classified(following_year_days: int | None = None) -> residency.ClassificationResult | None:
        return residency_profile.classify_person(
            imm, facts, year, person=person, stays=stays or None, following_year_days=following_year_days,
            prior_year_resident=before, prior_year_return_form=form)

    if who == "spouse" and (found := classified()) is not None:
        before = resident_last_year(found.inputs, year)
    return classified


def resident_last_year(given: Mapping[str, Any], year: int) -> bool | None:
    """Whether either residency test was met for the year before ``year``: recorded, or settled by that year's own days."""
    before = year - 1
    if given.get("prior_year_resident") is not None:
        return given["prior_year_resident"]
    days = {int(y): n for y, n in given["days_by_year"].items() if int(y) <= before}
    if given.get("lpr_start") or before not in days:
        return None
    if not days[before]:  # the substantial presence test needs 31 days in the year itself
        return False
    if not {before - 1, before - 2} <= set(days):
        return None
    try:
        found = residency.classify(given["visa_periods"], days, before, first_us_entry=given.get("first_us_entry"))
    except ValueError:
        return None
    return found.classification != "nonresident" if found.definitive else None


def first_year(profile: Profile, interview: Interview, year: int, today: date, own: Residency, who: Person) -> FirstYear | None:
    """The First-Year Choice of somebody who was a nonresident all year, by the days alone: Pub. 519 (2025) ch. 1, pp. 10-11. None:
    it is not open, whatever days are still to come. Whether the choice was made for the year before is asked elsewhere.

    "You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for 2026": the day is
    counted from the stays on record, and from the day after ``today`` on as if every day were spent here."""
    if own.status != "nonresident":
        return None
    out = _Open([], who)
    person, imm, recorded = _facts_of(profile, interview, who)
    facts, stays, so_far, _ = _presence(imm, recorded, interview, year, today, out)
    if out.problems or not stays or imm is None or not imm.visa_timeline:
        return None
    classified = _classifier(profile, who, person, imm, facts, stays, year)
    most = (date(year + 1, 12, 31) - date(year, 12, 31)).days
    if not _choice_open(result := classified(most)):
        return None
    recorded_days = residency_profile.days_by_year(facts)
    if so_far is None and year + 1 not in recorded_days and today < date(year + 1, 1, 1):
        so_far = 0  # that year has not begun
    counted = recorded_days.get(year + 1, so_far) or 0
    needed = bisect.bisect_left(range(1, most + 1), True, key=lambda days: _choice_open(classified(days))) + 1
    met, day = counted >= needed, None
    if not met and counted + max(0, (date(year + 1, 12, 31) - today).days) < needed:
        return None  # not with every day that is left of that year either
    if met:
        day = _nth_day(stays, year + 1, needed) if so_far is not None else None  # a total alone names no day
    elif so_far is not None and max(b for _, b in stays) >= today:
        day = today + timedelta(days=needed - counted)
    here, last = first_year_choice._presence_ordinals([{"arrive": a, "depart": b} for a, b in stays], year), date(year, 12, 31)
    exempt = residency._exempt_ordinals(residency._normalize_periods(result.inputs["visa_periods"]), year, result.exempt_years)
    period, *_ = first_year_choice._windows(here, here - exempt, year)
    if period is None:
        return None
    return FirstYear(start=period.start, end_of_31_days=period.end_of_31_days, present_until=period.continuous_presence_end,
                     absences_counted=period.absence_days_treated_as_presence, met=met, day=day, days_needed=needed,
                     days_next_year=counted, counted_to=today if today > last else None)


def _next_year(result: residency.ClassificationResult, stays: list[tuple[date, date]], so_far: int | None,
               ) -> Literal["resident", "nonresident"] | None:
    """What a nonresident is in the year after, by the days there until now. Days still to come cannot undo a test that is
    met; without a count, only somebody who stays a nonresident with every day of it is known."""
    given, year = result.inputs, result.target_year + 1
    counted = {int(y): n for y, n in given["days_by_year"].items()}
    known = counted.get(year, so_far)
    try:
        after = residency.classify(
            given["visa_periods"], {**counted, year: (date(year, 12, 31) - date(year - 1, 12, 31)).days if known is None else known},
            year, first_us_entry=given["first_us_entry"], stays=stays if known is not None else None)
    except ValueError:
        return None
    if after.classification == "nonresident":
        return "nonresident"
    return "resident" if known is not None and after.definitive else None


def _choice_open(result: residency.ClassificationResult | None) -> bool:
    return result is not None and result.first_year_choice is not None and result.first_year_choice.available


def _met_on(open_after: Callable[[int], bool], stays: list[tuple[date, date]], year: int, days: int) -> date | None:
    """The day on which the days in ``year`` were first enough. More days never undo it, so it is found by halves."""
    return _nth_day(stays, year, bisect.bisect_left(range(1, days), True, key=open_after) + 1)


def _nth_day(stays: list[tuple[date, date]], year: int, n: int) -> date | None:
    jan1, dec31 = date(year, 1, 1), date(year, 12, 31)
    here = sorted({day for a, b in stays for day in range(max(a, jan1).toordinal(), min(b, dec31).toordinal() + 1)})
    return date.fromordinal(here[n - 1]) if n <= len(here) else None


# ── a return that was sent ───────────────────────────────────────────────────
def choice_sent(own: Residency | None, said: str | None, form: str | None, filed_on: date | None) -> FirstYearChoice | None:
    """What the return that was sent did about the First-Year Choice. The choice is made on that return and nowhere else: a
    signed statement on Form 1040, which cannot be sent before the next year's test is met. "If you do not follow the
    procedures discussed here for making the first-year choice, you will be treated as a nonresident alien for all of 2025",
    except with clear and convincing evidence of reasonable steps (Pub. 519 (2025) ch. 1, pp. 10-11).

    ``said``: "make" when the person says that the return made it. "made" splits the year, also while the day it was sent
    is not known; with the others the person is a nonresident all year. "closed": Form 1040-NR was sent. "not_open": the
    days do not allow it, or not to this day. "not_made": it was open, and the person says that the return did not make it.
    None: no such choice in this case, or no return is known."""
    if own is None or own.status != "nonresident" or form is None:
        return None
    open_ = ((own.result or {}).get("first_year_choice") or {}).get("available")
    if form == "1040-NR":
        return "closed" if open_ or said == "make" else None
    if open_ is False:
        return "not_open" if said == "make" else None
    met_on = own.next_year_test_met_on
    if said == "do_not_make":
        return "not_made" if open_ else None
    if met_on is not None and filed_on is not None and filed_on < met_on:
        return "too_early"
    return "made" if said == "make" else "not_recorded" if open_ else None


def choice_closed_by(own: Residency) -> tuple[str, dict[str, int]] | None:
    """Which day count keeps the First-Year Choice from somebody who was here in the year as no exempt individual: Pub. 519
    (2025) p. 10, with up to 5 days of absence counted as presence. None: it is open, something else is in the way, or the
    stays are not known."""
    result = own.result or {}
    found, given, year = result.get("first_year_choice") or {}, result.get("inputs") or {}, result.get("target_year")
    if own.status != "nonresident" or found.get("available") is not False or given.get("prior_year_resident"):
        return None
    if found.get("following_year_spt_met") is False:
        return "next_year_test_not_met", {}
    stays = [{"arrive": a, "depart": b} for a, b in given.get("stays") or ()]
    exempt = residency.ExemptYearsResult.model_validate(result["exempt_years"]) if result.get("exempt_years") else None
    if not stays or exempt is None:
        return None
    periods = residency._normalize_periods(given["visa_periods"])
    here = first_year_choice._presence_ordinals(stays, year) - residency._exempt_ordinals(periods, year, exempt)
    if not here:
        return None
    last, runs = date(year, 12, 31).toordinal(), {}
    for day in sorted(here, reverse=True):
        runs[day] = runs.get(day + 1, 0) + 1
    if max(runs.values()) < 31:
        return "days_in_a_row", {"days": max(runs.values()), "needed": 31}
    counted = [(last - day + 1, min(last - day + 1, sum(d >= day for d in here) + 5)) for day, run in runs.items() if run >= 31]
    window, days = max(counted, key=lambda c: c[1] / c[0])
    needed = (3 * window + 3) // 4
    return ("days_to_year_end", {"days": days, "needed": needed, "window": window}) if days < needed else None


def choice_left(said: str | None, sent: FirstYearChoice | None) -> str | None:
    """The person's answer as far as the return that was sent leaves it one; None: nobody has said."""
    return "do_not_make" if sent in ("closed", "too_early", "not_open") else said


# ── a couple ─────────────────────────────────────────────────────────────────
def married_for_year(profile: Profile, year: int) -> bool:
    """Married for the year's return: on December 31, or until the spouse's death in that year (intake's rule), and also
    somebody whose spouse died after it. Instructions for Form 1040 (2025), p. 12: "if your spouse died in 2026 before filing a
    return for 2025, you can file a joint return"."""
    died = death_year(profile)
    return _married_for_year(profile, year) or died is not None and died > year


def death_year(profile: Profile) -> int | None:
    """The year in which the spouse of somebody who is widowed died."""
    household = profile.household
    return _value(household.spouse_death_year) if household is not None and _value(household.marital_status) == "widowed" else None


def choice_continues(profile: Profile, interview: Interview, year: int, own: Residency | None) -> bool:
    """A joint return of an earlier year was filed with the choice of section 6013, one of the couple is no resident on
    their own for the whole of ``year``, and nothing recorded says that the choice ended. Instructions for Form 1040 (2025),
    p. 13: "This choice remains in effect in subsequent years until terminated"; Pub. 519 (2025) ch. 1: it is suspended while
    neither spouse is a citizen or resident. A return without it in between (Form 1040-NR, a dual-status year) leaves nothing
    to continue; Form 1040 does not."""
    facts, filed = profile.residency_facts, profile.prior_filings
    if filed is None or (facts is not None and residency_profile.answered(facts.section_6013_election)):
        return False
    if _election_unavailable(profile, year) or (
            joint_return(own, spouse_residency(profile, interview, year), None) != "needs_choice"):
        return False
    for before in range(year - 1, year - 4, -1):
        form = residency.prior_year_return_form(filed.return_forms, before + 1)
        if form == "1040_with_6013_election":
            return True
        if form in ("1040-NR", "dual_status"):
            return False
    return False


def spouse_residency(profile: Profile, interview: Interview, year: int) -> Literal["resident", "dual_status", "nonresident"] | None:
    """The spouse's own residency, a citizen's included and any choice left out; None where the facts leave it open.
    "dual_status" also stands for a spouse of whom only is known that they were no resident all year."""
    if not married_for_year(profile, year):
        return None
    spouse = profile.household.spouse if profile.household is not None else None
    us = _value(spouse.us_person) if spouse is not None else None
    since = (interview.get("green_card_since") or {}).get("spouse") if us else None  # the profile has only the taxpayer's
    if us and (since is None or since <= f"{year}-01-01"):
        return "resident"
    if us is False and (interview.get("ever_in_us") or {}).get("spouse") is False:
        return "nonresident"
    if us is not None:
        found = _classification_from_facts(spouse.immigration, spouse.residency_facts, year, person=SimpleNamespace(
            us_person=spouse.us_person, lpr_start=SimpleNamespace(value=date.fromisoformat(since)) if since else None))
        if found is not None:
            return "dual_status" if found == "dual_status_candidate" else found
        if since is not None and since.startswith(str(year)):  # a resident from that day at the latest
            return "dual_status"
    said = (interview.get("return_answers") or {}).get("spouse.resident_all_year")
    return None if said is None else "resident" if said else "dual_status"


def spouse_us_person(profile: Profile, interview: Interview, year: int) -> bool | None:
    """The spouse is a citizen, or had a green card by the end of ``year``. None: not married, or not answered."""
    if not married_for_year(profile, year):
        return None
    spouse = profile.household.spouse if profile.household is not None else None
    us = _value(spouse.us_person) if spouse is not None else None
    since = (interview.get("green_card_since") or {}).get("spouse")
    return us and (since is None or since <= f"{year}-12-31")


def joint_return(own: Residency | None, spouse: str | None, first_year_choice: str | None) -> JointReturn | None:
    """On what terms a joint return is open to a couple: IRC 6013(a)(1), (g) and (h); Pub. 519 (2025) ch. 1. "open": to two
    residents. "needs_choice": one of them was no resident for the whole year, so both have to choose to be treated as
    residents. "chosen": they did, which facts.py knows. "not_open": neither was a citizen or resident, and that choice asks for
    one who is at the end of the year.
    None: not known. ``spouse`` is :func:`spouse_residency`'s answer. The First-Year Choice, where it is open and not turned
    down, can make the end of the year a resident's."""
    status = own.status if own is not None else None
    if status == "nonresident" and first_year_choice != "do_not_make" and (
            ((own.result or {}).get("first_year_choice") or {}).get("available")):
        status = "dual_status"
    if status == spouse == "nonresident":
        return "not_open"
    if {"nonresident", "dual_status"} & {status, spouse}:
        return "needs_choice"
    return "open" if status == spouse == "resident" else None


def _presence(
    imm: Any, facts: ResidencyFacts | None, interview: Interview, year: int, today: date, out: _Open,
) -> tuple[ResidencyFacts | None, list[tuple[date, date]], int | None, list[tuple[date, date]]]:
    """The day counts, the stays behind them, the next year's days by those stays, so far or the whole of it (None: not known, or
    the record has another total, whose days nobody can name), and the stays as they go on to the end of the next year, for
    :func:`last_day_here`. The questionnaire wrote its counts to the profile on the day they were typed; the trips are counted
    again here, so a year that was still running then is whole now. What another program recorded stays."""
    typed = (interview.get("presence") or {}).get(out.who)
    if not typed:
        return facts, [], None, []
    periods = imm.visa_timeline if imm is not None else []
    years = {*presence_years(year, periods), year + 1}
    if any(p.start.year <= year - 3 and (p.end is None or p.end.year >= year - 3) for p in periods):
        years.add(year - 3)
    recorded = facts.model_dump(mode="json", exclude_none=True) if facts is not None else {}
    written = typed.get("written") or {}

    def others(name: str) -> dict[str, Any]:
        mine = written.get(name) or {}
        return {y: a for y, a in (recorded.get(name) or {}).items()
                if a["value"] != (mine.get(y) or {}).get("value") or a["provenance"]["kind"] != "user_stated"}

    counts = typed.get("day_counts") or {}
    days = {y: a for y, a in others("days_in_us").items() if counts.get(y, a["value"]) == a["value"]}
    stated = {int(y): n for y, n in counts.items()} | {int(y): a["value"] for y, a in days.items()}
    entry, trips = _value(imm.first_us_entry) if imm is not None else None, typed.get("trips") or ()
    given: dict[str, Any] = {"tax_year": year, "today": today, "no_trips": bool(typed.get("no_trips"))}
    try:
        seen = count_presence(entry, trips, **given, stated={y: n for y, n in stated.items() if y in years}, years=years)
        onward = stays_onward(entry, trips, **given)
    except PresenceError:
        out.say("facts_contradict", "missing", questions=["first_entry", "presence"])
        return facts, [], None, []
    record = seen.to_record()
    first = {**record["first_day_present"], **others("first_day_present")}
    if typed.get("first_day"):
        first[str(year)] = {"value": typed["first_day"], "provenance": {"kind": "user_stated"}}
    kept = {y: a for y, a in (recorded.get("days_in_us") or {}).items() if int(y) not in years}
    counted = {**kept, **record["days_in_us"], **days}
    # A year that is over is in the record like any other. Its days keep their dates as long as the total is that of the stays.
    total, by_trips = counted.get(str(year + 1)), seen.years[year + 1].from_trips
    return ResidencyFacts.model_validate({**recorded, "days_in_us": counted, "first_day_present": first}), seen.stays, (
        by_trips if total is None or total["value"] == by_trips else None), onward


def _not_computed(out: _Open, imm: Any, interview: Interview, facts: ResidencyFacts | None, year: int) -> None:
    days = residency_profile.days_by_year(facts)
    periods = imm.visa_timeline if imm is not None else []
    typed = (interview.get("presence") or {}).get(out.who) or {}
    if not periods:
        out.ask("visa_periods")
    # The trips are told, and no day can be counted from them without the first entry: that is the answer to ask for.
    from_trips = bool(periods) and (typed.get("trips") or typed.get("no_trips")) and _value(imm.first_us_entry) is None
    for y in presence_years(year, periods):
        if y not in days:
            out.ask("first_entry") if from_trips else out.ask("presence", y)
    if not out.problems:  # classify refuses the facts as they are
        out.say("facts_contradict", "missing", questions=["visa_periods", "presence", "first_day_present"])


def last_day_here(result: residency.ClassificationResult, stays: list[tuple[date, date]]) -> date | None:
    """The last day in the US, when it is before December 31 and the person is a nonresident all of the next year: Pub 519
    (2025) ch. 1, Last Year of Residency, lets residency end early only for one who is "not a U.S. resident during any part of
    2026". ``stays`` are those of :func:`presence.stays_onward`: somebody away over the New Year has not left."""
    year = result.target_year
    end = date(year, 12, 31)
    here = [min(b, end) for a, b in stays if a <= end and b.year >= year]
    if not here or max(here) == end:
        return None
    days = presence_days_by_year(stays).get(year + 1, 0)
    if days:
        given = result.inputs
        try:
            after = residency.classify(
                given["visa_periods"], {**given["days_by_year"], year + 1: days}, year + 1,
                first_us_entry=given["first_us_entry"], stays=stays)
        except ValueError:
            return max(here)
        if after.classification != "nonresident":
            return None
    return max(here)
