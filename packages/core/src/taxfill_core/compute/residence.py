"""The person's residency for the return, settled or with what is missing.

``residency_profile.classify_person`` decides. As on the residency page of the web app, an answer the engine calls not
definitive is no answer, and neither is one that rests on a fact only the questionnaire knows is open: citizen or green
card, since when, the tax year's own days, a stay that ended before December 31."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

from taxfill_core import residency, residency_profile
from taxfill_core.calc import presence_days_by_year
from taxfill_core.compute.models import Note, Problem, Residency
# Private in core: one rule for when an election is in effect.
from taxfill_core.intake import _election_in_effect
from taxfill_core.presence import PresenceError, count_presence, presence_years
from taxfill_core.schemas.profile import Profile, ResidencyFacts

__all__ = ["settle"]

Interview = Mapping[str, Any]
# The engine's open questions, as the questionnaire names them.
_ASKED = {
    "immigration.visa_timeline": "visa_periods",
    "immigration.first_us_entry": "first_entry",
    "immigration.lpr_start": "green_card_since",
    "residency.first_day_present": "first_day_present",
    "prior_filings.return_form": "filed_forms",
}


class _Open:
    def __init__(self, unknown: list[str]):
        self.unknown = unknown
        self.problems: list[Problem] = []

    def ask(self, question: str, year: int | None = None) -> None:
        known = f"taxpayer.{question}" not in self.unknown
        found = Problem(
            code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
            params={"question": question, "person": "taxpayer", **({} if year is None else {"year": year})})
        if found not in self.problems:
            self.problems.append(found)

    def say(self, code: str, kind: str = "out_of_scope", **params: Any) -> None:
        self.problems.append(Problem(code=code, params=params, kind=kind))


def _value(answer: Any) -> Any:
    return answer.value if residency_profile.answered(answer) else None


def settle(
    profile: Profile, interview: Interview, year: int, today: date,
) -> tuple[Residency | None, list[Problem], list[Note]]:
    """The taxpayer's residency for ``year``, or the problems that keep it open."""
    out = _Open(interview.get("unknown") or [])
    person, imm = profile.identity, profile.immigration
    periods = sorted(imm.visa_timeline, key=lambda p: p.start) if imm is not None else []
    in_year = [p for p in periods if p.start.year <= year and (p.end is None or p.end.year >= year)]
    since = _value(person.lpr_start) if person is not None else None
    us = _value(person.us_person) if person is not None else None
    chosen = (interview.get("us_status") or {}).get("taxpayer")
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
        return Residency(country=_value(person.citizenship_country), statuses_in_year=[p.status for p in in_year], **kw)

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

    facts, stays = _presence(profile, interview, year, today, out)
    if out.problems:
        return None, out.problems, []
    result = residency_profile.classify_person(
        imm, facts, year, person=person, stays=stays or None,
        prior_year_resident=residency_profile.prior_year_resident(profile, year),
        prior_year_return_form=residency_profile.prior_year_form(profile, year))
    if result is None:
        _not_computed(out, profile, facts, year)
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
        left = _left(result, stays, periods, today)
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
    return settled(status=status, starting_date=date.fromisoformat(start) if start and status == "dual_status" else None,
                   result=result.model_dump(mode="json")), [], notes


def _presence(
    profile: Profile, interview: Interview, year: int, today: date, out: _Open,
) -> tuple[ResidencyFacts | None, list[tuple[date, date]]]:
    """The day counts and the stays behind them. The questionnaire wrote its counts to the profile on the day they were
    typed; the trips are counted again here, so a year that was still running then is whole now. What another program
    recorded stays."""
    facts, imm = profile.residency_facts, profile.immigration
    typed = (interview.get("presence") or {}).get("taxpayer")
    if not typed:
        return facts, []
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
    try:
        seen = count_presence(
            _value(imm.first_us_entry) if imm is not None else None, typed.get("trips") or (), tax_year=year, today=today,
            no_trips=bool(typed.get("no_trips")), stated={y: n for y, n in stated.items() if y in years}, years=years)
    except PresenceError:
        out.say("facts_contradict", "missing", questions=["first_entry", "presence"])
        return facts, []
    record = seen.to_record()
    first = {**record["first_day_present"], **others("first_day_present")}
    if typed.get("first_day"):
        first[str(year)] = {"value": typed["first_day"], "provenance": {"kind": "user_stated"}}
    kept = {y: a for y, a in (recorded.get("days_in_us") or {}).items() if int(y) not in years}
    return ResidencyFacts.model_validate({
        **recorded, "days_in_us": {**kept, **record["days_in_us"], **days}, "first_day_present": first,
    }), seen.stays


def _not_computed(out: _Open, profile: Profile, facts: ResidencyFacts | None, year: int) -> None:
    periods = profile.immigration.visa_timeline if profile.immigration is not None else []
    days = residency_profile.days_by_year(facts)
    if not periods:
        out.ask("visa_periods")
    for y in presence_years(year, periods):
        if y not in days:
            out.ask("presence", y)
    if not out.problems:  # classify refuses the facts as they are
        out.say("facts_contradict", "missing", questions=["visa_periods", "presence", "first_day_present"])


def _left(
    result: residency.ClassificationResult, stays: list[tuple[date, date]], periods: list[Any], today: date,
) -> date | None:
    """The last day in the US, when it is before December 31 and the person is a nonresident all of the next year (Pub
    519 (2025) ch. 1: "not a U.S. resident during any part of 2026"), or the end of the last visa period."""
    year = result.target_year
    end = date(year, 12, 31)
    ended = bool(periods) and all(p.end is not None and p.end < end for p in periods)
    visa_end = max(p.end for p in periods) if ended else None
    if not stays:
        return visa_end
    here = [min(b, end) for a, b in stays if a <= end and b.year >= year]
    if not here or max(here) in (end, today):
        return visa_end
    following = date(year + 1, 12, 31)
    if stays[-1][1] == today and today < following:  # someone here today is taken to stay
        stays = [*stays, (today + timedelta(days=1), following)]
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
            return visa_end
    return max(here)
