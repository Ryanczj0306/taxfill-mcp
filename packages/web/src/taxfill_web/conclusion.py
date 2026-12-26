"""The residency conclusion of one person, as codes.

The answer is ``residency_profile.classify_person``'s, unchanged. The engine explains itself in English sentences; the
codes here come from its structured result (the day test, the exempt years, the open questions, the citations) and from
its own helper functions, never from the wording. What has no code is announced with ``other_rule_applies`` or
``not_settled_other``, beside the engine's citations, and never dropped.

The page is stricter than the engine, never looser. An answer is ``undetermined`` with no return form when the engine
calls it not definitive, when the person has not said whether they are a U.S. person or since when they hold a green
card, when the tax year's own days are not recorded (classify counts them as zero without calling that open; core's
``certain_nonresident`` makes the same exception), and when the year is not over and its remaining days could still make
a nonresident a resident.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

from taxfill_core import calc, dual_status, residency, residency_profile
from taxfill_core.compute import joint_choice, residence
from taxfill_core.compute.engine import law
from taxfill_core.compute.models import JointChoice, Residency
# Private in core, imported so that the page and intake agree on when an election is in effect or not available.
from taxfill_core.intake import (
    _confirmed_status,
    _election_in_effect,
    _mentions_foreign_account,
)
from taxfill_core.knowledge import Citation
from taxfill_core.line_boxes import federal_pack
from taxfill_core.presence import CITATION_PRESENCE, counted_to, presence_years
from taxfill_core.schemas.profile import Immigration, Profile, ResidencyFacts
from taxfill_web.questions import Facts, Person, following_year, green_card_since, married, us_status

__all__ = ["OTHER_CODES", "REASON_CODES", "Conclusion", "conclude", "household_conclusion", "joint_view"]

CITATION_ALIEN = Citation(
    source="IRS Pub. 519 (2025), Introduction: \"For tax purposes, an alien is an individual who is not a U.S. citizen.\"",
    url="https://www.irs.gov/publications/p519",
)
CITATION_STUDENT_LIMIT = Citation(
    source="IRS Pub. 519 (2025), ch. 1, Exempt individual, Students: exempt for more than 5 calendar years only if \"You "
           "establish that you do not intend to reside permanently in the United States. You have substantially complied with "
           "the requirements of your visa.\"",
    url="https://www.irs.gov/pub/irs-prior/p519--2025.pdf",
)
CITATION_CHOICE_GOES_ON = Citation(
    source="IRS Pub. 519 (2025), ch. 1, Nonresident Spouse Treated as a Resident, Suspending the Choice and Ending the Choice; "
           "Instructions for Form 1040 (2025), p. 13: \"This choice remains in effect in subsequent years until terminated.\"",
    url="https://www.irs.gov/pub/irs-prior/p519--2025.pdf",
)
OTHER_CODES = ("other_rule_applies", "not_settled_other")
REASON_CODES = (
    # who
    "us_status_missing", "us_citizen", "citizen_with_green_card_date", "citizen_with_visa", "citizen_or_green_card", "green_card_test_met",
    "green_card_start_missing", "green_card_started_in_year", "green_card_after_year", "green_card_few_days",
    # the day test
    "substantial_presence_met", "substantial_presence_not_met", "fewer_than_31_days", "just_over_183_days",
    "never_in_us", "student_days_exempt", "scholar_days_exempt", "part_year_exempt", "student_limit_reached",
    "scholar_limit_reached", "exempt_year_without_days", "exempt_time_after_start",
    # a split year
    "dual_status_year", "may_be_dual_status", "arrived_in_year", "exempt_status_ended_in_year", "first_day_after_january_1",
    "resident_from_january_1", "status_change_does_not_split",
    # the year before
    "prior_year_resident", "prior_year_contradiction", "prior_year_return_check", "prior_year_choice_not_made",
    "prior_year_return_missing", "resident_last_year",
    # what is missing or does not fit
    "may_be_resident", "visa_periods_missing", "visa_periods_incomplete", "visa_starts_after_entry", "first_entry_missing", "days_missing",
    "recount_days", "year_not_over", "first_day_missing", "program_missing", "government_visa_not_supported", "status_is_work_permit",
    "year_without_status", "first_day_does_not_fit", "facts_do_not_fit",
    # choices and exceptions the engine names and does not decide
    "closer_connection_possible", "left_before_year_end", "first_year_choice_possible", "first_year_choice_waits",
    "first_year_choice_not_open", "section_6013_election_recorded", "section_6013_election_continues",
    *OTHER_CODES,
)

# The codes that say what a citation is there for. One the engine gives with none of them present makes the generic code
# appear, so a reason without a code of its own is still announced.
_SAID_BY: dict[str, frozenset[str]] = {
    residency.CITATION_EXEMPT_STUDENT.source: frozenset({
        "student_days_exempt", "student_limit_reached", "exempt_year_without_days", "green_card_test_met"}),
    residency.CITATION_EXEMPT_TEACHER.source: frozenset({
        "scholar_days_exempt", "scholar_limit_reached", "exempt_year_without_days", "green_card_test_met"}),
    residency.CITATION_GREEN_CARD.source: frozenset({"green_card_test_met"}),
    residency.CITATION_CLOSER_CONNECTION.source: frozenset({
        "closer_connection_possible", "recount_days", "fewer_than_31_days"}),
    residency.CITATION_RESIDENCY_DATES.source: frozenset({
        "dual_status_year", "may_be_dual_status", "resident_from_january_1", "left_before_year_end",
        "prior_year_contradiction", "resident_last_year", "status_change_does_not_split"}),
    residency.CITATION_PUB519_2025.source: frozenset({
        "dual_status_year", "may_be_dual_status", "first_day_missing", "green_card_start_missing",
        "prior_year_return_check", "student_limit_reached", "first_year_choice_possible", "first_year_choice_waits",
        "first_year_choice_not_open"}),
    residency.CITATION_RESIDENCY_EXAMPLES.source: frozenset({
        "dual_status_year", "may_be_dual_status", "exempt_time_after_start", "resident_last_year"}),
    residency.CITATION_USCIS_OPT.source: frozenset({
        "visa_periods_incomplete", "visa_starts_after_entry", "year_without_status"}),
    residency.CITATION_SECTION_6013.source: frozenset({"section_6013_election_recorded"}),
}


@dataclass
class Conclusion:
    """One person's outcome. ``open`` and ``result`` are for the questionnaire, not for the page."""

    codes: list[str] = field(default_factory=list)
    missing: list[dict[str, Any]] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    status: str = "undetermined"
    return_form: str = "undetermined"
    definitive: bool = False
    supported: bool = True
    limits: dict[str, Any] | None = None
    result: residency.ClassificationResult | None = None

    @property
    def open(self) -> set[str]:
        return set(self.result.open_questions) if self.result is not None else set()

    def say(self, *codes: str) -> None:
        self.codes.extend(c for c in codes if c not in self.codes)

    def lacks(self, question: str, person: Person, year: int | None = None) -> None:
        entry = {"question": question, "person": person, **({} if year is None else {"year": year})}
        if entry not in self.missing:
            self.missing.append(entry)

    def shown(self) -> dict[str, Any]:
        cited = {c.url + c.source: {"title": c.source, "url": c.url} for c in self.citations}
        return {
            "status": self.status, "return_form": self.return_form, "definitive": self.definitive,
            "supported": self.supported, "reason_codes": self.codes, "facts": self.facts, "missing": self.missing,
            "citations": list(cited.values()), "limits": self.limits,
        }


def _sections(profile: Profile, p: Person) -> tuple[Immigration | None, ResidencyFacts | None]:
    if p == "taxpayer":
        return profile.immigration, profile.residency_facts
    spouse = profile.household.spouse if profile.household is not None else None
    return (spouse.immigration, spouse.residency_facts) if spouse is not None else (None, None)


def _identity(f: Facts, profile: Profile, p: Person) -> Any:
    """What classify_person reads of the person. The profile has no green-card date for a spouse, so it is added."""
    if p == "taxpayer":
        return profile.identity
    since = green_card_since(f, p)
    us = us_status(f, p)
    return SimpleNamespace(
        us_person=SimpleNamespace(value=None if us is None else us != "neither"),
        lpr_start=SimpleNamespace(value=date.fromisoformat(since)) if since and us == "green_card" else None,
    )


def conclude(f: Facts, profile: Profile, p: Person) -> Conclusion:
    out = Conclusion(facts={"year": f.year})
    if f.today < date(f.year, 12, 31):
        out.facts["year_running"] = True
    imm, rf = _sections(profile, p)
    person = _identity(f, profile, p)
    prior = residency_profile.prior_year_resident(profile, f.year) if p == "taxpayer" else None
    prior_form = residency_profile.prior_year_form(profile, f.year) if p == "taxpayer" else None

    if _election_in_effect(profile, f.year):  # recorded by another program; it makes both spouses residents
        out.say("section_6013_election_recorded")
        out.citations.append(residency.CITATION_SECTION_6013)
        out.status, out.return_form, out.definitive = "resident", "1040", True
        return out
    us = us_status(f, p)
    if us is None:
        out.say("us_status_missing")
        out.lacks("us_status", p)
        out.citations += [CITATION_ALIEN, residency.CITATION_SPT]
        return out
    if us == "green_card" and green_card_since(f, p) is None:
        out.say("green_card_start_missing")
        out.lacks("green_card_since", p)
        out.citations += [residency.CITATION_GREEN_CARD, residency.CITATION_PUB519_2025]
        return out

    since = green_card_since(f, p)
    if us == "citizen" and since is not None and since > f"{f.year}-01-01":
        # The engine reads the date alone and would split a citizen's year, so one of the two has to be corrected.
        out.say("citizen_with_green_card_date")
        out.lacks("green_card_since", p)
        out.citations += [CITATION_ALIEN, residency.CITATION_GREEN_CARD]
        return out

    history = imm is not None and bool(imm.visa_timeline)
    if us == "citizen":
        # A citizen holds no visa. A period that runs into the year, or has no end, contradicts one of the two answers.
        if history and any(x.end is None or x.end.year >= f.year for x in imm.visa_timeline):
            out.say("citizen_with_visa")
            out.lacks("us_status", p)
            out.lacks("visa_periods", p)
            out.citations.append(CITATION_ALIEN)
            return out
        return _us_person(f, out, us, rf)
    in_year = residency_profile.us_person_for_year(person, f.year)
    if in_year and not history and not residency_profile.green_card_in_year(person, f.year):
        return _us_person(f, out, us, rf)
    if residency_profile.green_card_after_year(person, f.year):
        out.say("green_card_after_year")
        out.citations.append(residency.CITATION_GREEN_CARD)

    if f.extra.ever_in_us.get(p) is False and not history and not in_year:
        # classify_person answers None without a visa timeline. Someone never in the U.S. has none, and classify itself
        # takes an empty timeline with zero days.
        out.say("never_in_us")
        result = residency.classify([], residency_profile.days_by_year(rf), f.year)
    else:
        result = residency_profile.classify_person(
            imm, rf, f.year, person=person, prior_year_resident=prior, prior_year_return_form=prior_form,
            stays=f.stays.get(p))
    if result is None:
        _not_computed(f, out, p, imm, rf, first_entry_known=imm is not None and residency_profile.answered(imm.first_us_entry))
        return out
    out.result = result
    if result.classification == "nonresident" and _year_could_change_it(f, p, imm, rf, result):
        out.say("year_not_over")
        out.lacks("presence", p, f.year)
    _explain(f, out, p, imm, rf, result, prior_form)
    if result.classification == "dual_status_candidate":
        # A spouse's own return is not prepared here, so only the general bound is said.
        out.limits = _dual_limits(profile, f.year, result) if p == "taxpayer" else {
            "tax_year": dual_status.YEAR, "within": False, "outside": ["spouse"], "inputs_open": 0}
    return out


def _year_could_change_it(
    f: Facts, p: Person, imm: Any, rf: ResidencyFacts, result: residency.ClassificationResult,
) -> bool:
    """A count that stops today, in a tax year still running: would staying to December 31 change the answer? The engine
    is asked again with those days. A count the person typed is their total for the year."""
    left = (date(f.year, 12, 31) - f.today).days
    count = rf.days_in_us.get(f.year)
    typed = f.extra.presence.get(p)
    if left <= 0 or count is None or typed is None or str(f.year) in typed.day_counts:
        return False
    more = min(count.value + left, (date(f.year + 1, 1, 1) - date(f.year, 1, 1)).days)
    longer = rf.model_copy(update={"days_in_us": {**rf.days_in_us, f.year: count.model_copy(update={"value": more})}})
    given = result.inputs
    then = residency_profile.classify_person(
        imm, longer, f.year, person=None, prior_year_resident=given["prior_year_resident"],
        stays=_staying(f, p, date(f.year, 12, 31)))
    return then is None or not then.definitive or then.classification != "nonresident"


def _staying(f: Facts, p: Person, last: date) -> list[tuple[date, date]]:
    """The person's stays, and every day after today up to ``last`` spent here."""
    known = f.stays.get(p) or []
    return [*known, (f.today + timedelta(days=1), last)] if known and f.today < last else known


def _starts_late(out: Conclusion, here: date | None, periods: list[Any]) -> bool:
    """The time in the US begins before the visa history does: say so with the two dates."""
    if here is None or not periods or here >= (visa := min(x.start for x in periods)):
        return False
    out.say("visa_starts_after_entry")
    out.facts |= {"here_from": here.isoformat(), "visa_from": visa.isoformat()}
    return True


def _without_status(periods: list[Any], stays: list[tuple[date, date]], year: int) -> bool:
    """Whether a day here in the three years of the test falls in no visa period."""
    covered = {o for x in periods for o in range(
        max(x.start, date(year - 2, 1, 1)).toordinal(), min(x.end or date.max, date(year, 12, 31)).toordinal() + 1)}
    return any(o not in covered for a, b in stays for o in range(
        max(a, date(year - 2, 1, 1)).toordinal(), min(b, date(year, 12, 31)).toordinal() + 1))


def _us_person(f: Facts, out: Conclusion, us: str, rf: ResidencyFacts | None) -> Conclusion:
    """A citizen, or a green-card holder all year: the engine's residency gate does not apply to them."""
    out.status, out.return_form, out.definitive = "resident", "1040", True
    if us == "citizen":
        out.say("us_citizen")
        out.citations.append(CITATION_ALIEN)
        return out
    out.say("green_card_test_met" if us == "green_card" else "citizen_or_green_card")
    out.citations += [*([] if us == "green_card" else [CITATION_ALIEN]), residency.CITATION_GREEN_CARD]
    days = residency_profile.days_by_year(rf).get(f.year)
    if days is not None and days < 31:
        out.say("green_card_few_days")
    return out


def _not_computed(
    f: Facts, out: Conclusion, p: Person, imm: Immigration | None, rf: ResidencyFacts | None, *, first_entry_known: bool,
) -> None:
    """classify_person has no answer: name what is missing, or which facts it refuses."""
    out.citations += [residency.CITATION_SPT, CITATION_PRESENCE]
    timeline = list(imm.visa_timeline) if imm is not None else []
    days = residency_profile.days_by_year(rf)
    found = False
    if not timeline:
        out.say("visa_periods_missing")
        out.lacks("visa_periods", p)
        found = True
    for period in timeline:
        try:
            residency.exempt_individual_years([period], f.year)
        except ValueError:
            letter = period.status.strip().upper()[:1]
            out.say("program_missing" if letter in "JQ" else
                    "government_visa_not_supported" if letter in "AG" else "status_is_work_permit")
            out.lacks("visa_periods", p)
            found = True
    if not first_entry_known:
        out.say("first_entry_missing")
        out.lacks("first_entry", p)
    for year in presence_years(f.year, timeline):
        if year not in days:
            out.say("days_missing")
            out.lacks("presence", p, year)
            found = True
        elif timeline and year > f.year - 3 and days[year] > 0 and not any(
            period.start.year <= year and (period.end is None or period.end.year >= year) for period in timeline
        ):
            out.say("year_without_status")
            out.lacks("visa_periods", p, year)
            found = True
    first = rf.first_day_present.get(f.year) if rf is not None else None
    in_trips = [max(a, date(f.year, 1, 1)) for a, b in f.stays.get(p) or [] if a.year <= f.year <= b.year]
    here = in_trips[0] if in_trips else first.value if residency_profile.answered(first) else None
    if not found and _starts_late(out, here, [x for x in timeline if x.end is None or x.end.year >= f.year]):
        out.lacks("visa_periods", p)
        entry = imm.first_us_entry.value if first_entry_known else None
        out.lacks("first_entry" if here == entry else "presence" if in_trips else "first_day_present", p)
        found = True
    if not found and residency_profile.answered(first):
        out.say("first_day_does_not_fit")
        out.lacks("first_day_present", p)
        found = True
    if not found:
        out.say("facts_do_not_fit")
        out.lacks("visa_periods", p)
        out.lacks("presence", p)


def _explain(
    f: Facts, out: Conclusion, p: Person, imm: Immigration | None, rf: ResidencyFacts | None,
    result: residency.ClassificationResult, prior_form: str | None,
) -> None:
    year, spt, open_ = result.target_year, result.spt, result.open_questions
    dual, resident = result.classification == "dual_status_candidate", result.classification == "resident"
    periods = sorted(imm.visa_timeline, key=lambda x: x.start) if imm is not None else []
    days: dict[int, int] = result.inputs["days_by_year"]
    out.citations += result.citations
    out.supported = result.supported
    out.definitive = result.definitive and (year in days or result.is_lawful_permanent_resident) and (
        "year_not_over" not in out.codes)
    if year not in days and not result.is_lawful_permanent_resident:
        out.say("days_missing")
        out.lacks("presence", p, year)
    if out.definitive:
        out.status = "dual_status" if dual else result.classification
        out.return_form = result.return_form

    # who, and the day test
    if result.is_lawful_permanent_resident:
        out.say("citizen_or_green_card" if us_status(f, p) == "citizen_or_green_card" else "green_card_test_met")
        if days.get(year) is not None and days[year] < 31:
            out.say("green_card_few_days")
        if dual and result.residency_starting_date == result.inputs["lpr_start"]:
            out.say("green_card_started_in_year")
    else:
        out.say("substantial_presence_met" if spt.meets_spt else "substantial_presence_not_met")
        if not spt.meets_31_day_test:
            out.say("fewer_than_31_days")
        if spt.meets_spt and spt.weighted_days < residency._NEAR_183_ABOVE and year not in residency_profile.documented_years(rf):
            out.say("just_over_183_days")
    for record in result.exempt_years.records:
        students = _has_category(periods, record.year, "student")
        if record.exempt:
            out.say(*({"student": "student_days_exempt", "teacher_trainee": "scholar_days_exempt"}[c]
                      for c in record.categories))
            if record.coverage == "partial_year" and record.year > year - 3:
                out.say("part_year_exempt")
        elif days.get(record.year) == 0:
            out.say("exempt_year_without_days")
        if days.get(record.year) != 0 and students and "student" not in record.categories:
            out.say("student_limit_reached")
            out.citations.append(CITATION_STUDENT_LIMIT)
        if days.get(record.year) != 0 and _has_category(periods, record.year, "teacher_trainee") and (
                "teacher_trainee" not in record.categories):
            out.say("scholar_limit_reached")

    # the starting date
    if dual:
        out.say("dual_status_year" if out.definitive else "may_be_dual_status")
        _split_causes(out, periods, result)
    changed = any(b.start.year == year and b.start > date(year, 1, 1) and _category(a) != _category(b)
                  for a, b in zip(periods, periods[1:]))
    exempt_now = any(r.year == year and r.exempt for r in result.exempt_years.records)
    if resident and changed and spt.meets_spt:
        out.say("exempt_time_after_start" if exempt_now else "status_change_does_not_split")
    left = residence.last_day_here(result, f.onward.get(p) or []) if spt.meets_spt and not result.is_lawful_permanent_resident else None
    ended = spt.meets_spt and not result.is_lawful_permanent_resident and bool(periods) and all(
        x.end is not None and x.end < date(year, 12, 31) for x in periods)
    if left is not None:
        out.facts["last_day_present"] = left.isoformat()
    if left is not None or ended:
        out.say("left_before_year_end")
        out.citations.append(residency.CITATION_RESIDENCY_DATES)
    elif resident and out.definitive:
        out.say("resident_from_january_1")
    if result.residency_starting_date is not None and out.definitive:
        out.facts["residency_starting_date"] = result.residency_starting_date

    # the year before
    if residency.prior_year_contradiction(result):
        out.say("prior_year_contradiction")
        out.lacks("filed_forms", p, year - 1)
    elif result.prior_year_resident is True:
        out.say("prior_year_resident" if result.classification != "nonresident" else "resident_last_year")
    if residency.prior_year_check(result):
        out.say("prior_year_return_check")
    if residency.prior_year_choice_reason(result):
        out.say("prior_year_choice_not_made")

    # what is open
    incomplete = bool(periods) and not result.is_lawful_permanent_resident and bool(
        residency.timeline_completeness(periods, year, result.inputs["first_us_entry"]))
    if "immigration.visa_timeline" in open_ or incomplete:
        entry = result.inputs["first_us_entry"]
        if not periods:
            out.say("visa_periods_missing")
        elif not _starts_late(out, date.fromisoformat(entry) if entry else None, periods):
            out.say("year_without_status" if _without_status(periods, f.stays.get(p) or [], year) else
                    "visa_periods_incomplete")
    if result.nonresident_may_flip:
        out.say("may_be_resident")
    asked = {
        "immigration.visa_timeline": ("visa_periods", None), "immigration.lpr_start": ("green_card_since", "green_card_start_missing"),
        "immigration.first_us_entry": ("first_entry", "first_entry_missing"),
        "residency.first_day_present": ("first_day_present", "first_day_missing"),
        "prior_filings.return_form": ("filed_forms", None),
    }
    for id_ in open_:
        day_year = int(id_.rsplit(".", 1)[1]) if id_.startswith("residency.days_in_us.") else None
        if day_year is not None:
            out.say("recount_days" if day_year in days else "days_missing")
            if not out.definitive:
                out.lacks("presence", p, day_year)
            continue
        question, code = asked.get(id_, (None, "not_settled_other"))
        if code is not None:
            out.say(code)
        if id_ == "prior_filings.return_form" and (p == "spouse" or prior_form is None):
            out.say("prior_year_return_missing")
        if question is not None and not out.definitive and not (question == "filed_forms" and p == "spouse"):
            out.lacks(question, p, year - 1 if question == "filed_forms" else None)

    # exceptions and choices, named and never taken
    if spt.meets_spt and residency.CITATION_CLOSER_CONNECTION in result.citations:
        out.say("closer_connection_possible")
    if result.classification == "nonresident" and result.first_year_choice is not None and spt.days_current_year >= 31:
        choice, met = _first_year_choice(f, p, result)
        out.say({"possible": "first_year_choice_possible", "waits": "first_year_choice_waits"}.get(
            choice or "", "first_year_choice_not_open"))
        if met:
            out.facts["next_year_met"] = True

    out.facts |= {
        **{f"days{name}": days[y] for name, y in (("", year), ("_last", year - 1), ("_before_last", year - 2)) if y in days},
        "counted": spt.days_current_year, "counted_last": spt.days_first_preceding_year,
        "counted_before_last": spt.days_second_preceding_year,
        "weighted_days": spt.weighted_days_exact,
        "exempt_years": [r.year for r in result.exempt_years.records if r.exempt],
    }
    said = set(out.codes)
    if any(not (_SAID_BY[c.source] & said) for c in result.citations if c.source in _SAID_BY):
        out.say("other_rule_applies")
    if not out.definitive and not out.missing:
        out.say("not_settled_other")


def _category(period: Any) -> str | None:
    return residency._categorize_status(period.status, index=0)


def _has_category(periods: list[Any], year: int, category: str) -> bool:
    return any(x.start.year <= year and (x.end is None or x.end.year >= year) and _category(x) == category for x in periods)


def _split_causes(out: Conclusion, periods: list[Any], result: residency.ClassificationResult) -> None:
    """Which facts put the starting date after January 1. The green card has its own code."""
    year = result.target_year
    jan1 = date(year, 1, 1)
    in_year = [x for x in periods if x.start.year <= year and (x.end is None or x.end.year >= year)]
    first = result.inputs["first_day_present"]
    if in_year and min(x.start for x in in_year) > jan1:
        out.say("arrived_in_year")
    if any(r.year == year and r.exempt for r in result.exempt_years.records) and result.spt.meets_spt:
        out.say("exempt_status_ended_in_year")
    if first is not None and first > jan1.isoformat() and result.spt.meets_spt:
        out.say("first_day_after_january_1")


def _first_year_choice(f: Facts, p: Person, result: residency.ClassificationResult) -> tuple[str | None, bool]:
    """'possible' on the recorded days, or on the following year's days so far: more days cannot undo a test that is met.
    'waits' when only days still to come are missing: would the choice be open if every one were spent here? The engine
    answers each. The second value: the following year's test is already met."""
    status = result.first_year_choice
    if status is None:
        return None, False
    if status.available:
        return "possible", True
    given = result.inputs
    if status.following_year_spt_met is not None or given["following_year_days"] is not None:
        return None, False
    year = result.target_year
    full, end = (date(year + 2, 1, 1) - date(year + 1, 1, 1)).days, date(year + 1, 12, 31)

    def available(days: int, stays: list[tuple[date, date]]) -> bool:
        try:
            return residency.first_year_choice_status(
                given["visa_periods"], given["days_by_year"], year, following_year_days=days,
                prior_year_resident=given["prior_year_resident"], first_us_entry=given["first_us_entry"],
                stays=stays).available
        except ValueError:
            return False

    so_far = f.computed.get(p, {}).get(following_year(f) or 0, {}).get("days")
    if so_far is None:
        return "waits" if available(full, f.stays.get(p) or []) else None, False
    if available(so_far, f.stays.get(p) or []):
        return "possible", True
    most = so_far + max(0, (end - f.today).days)
    return "waits" if most > so_far and available(most, _staying(f, p, end)) else None, False


def _dual_limits(profile: Profile, year: int, result: residency.ClassificationResult) -> dict[str, Any]:
    """TaxFill's bounds for a dual-status year against the recorded facts. The engine lists what fails in words, so each
    fact is put to it alone and the one that fails gives the code."""
    scope = dual_status.profile_scope(profile, year, residency=result)
    outside: list[str] = []
    if scope.failed:
        docs = [(d.kind, d.status) for d in profile.income_documents if d.owner != "spouse"]
        foreign = [d.kind for d in profile.income_documents if _mentions_foreign_account(d.kind)]
        probes = {
            "tax_year": dual_status.scope_check(year, filing_status="single"),
            "filing_status": dual_status.scope_check(
                dual_status.YEAR, filing_status=_confirmed_status(profile), married=residence.married_for_year(profile, year)),
            "dependents": dual_status.scope_check(
                dual_status.YEAR, filing_status="single",
                dependents=len(profile.household.dependents) if profile.household is not None else 0),
            "documents": dual_status.scope_check(
                dual_status.YEAR, filing_status="single", documents=docs, foreign_account_kinds=foreign),
        }
        outside = [code for code, check in probes.items() if check.failed] or ["other"]
    return {"tax_year": dual_status.YEAR, "within": scope.in_scope, "outside": outside, "inputs_open": len(scope.pending)}


def joint_view(joint: JointChoice | None, sent: joint_choice.Sent | None, year: int, today: date) -> dict[str, Any] | None:
    """The joint return by choice (IRC 6013(g), (h)) as the pages show it. None: not married for the year, or both are residents all
    year. ``earlier``: whether a choice of an earlier year still holds is asked first. ``made``: they made it with the return that was
    sent, whose statement both signed, so nobody offers it to them. ``statement_open``: whether that return had the statement is not
    known, and nothing else is said before. ``extend_by``: the last day for Form 4868, None once it is over."""
    if joint is None or joint.state == "not_needed":
        return None
    return {**joint.model_dump(mode="json", include={"state", "options", "reasons"}),
            "family_alone": [s.person for s in joint.sides if s.family_alone],
            "earlier": any(p.params.get("question") == joint_choice.EARLIER for p in joint.problems),
            "made": joint.state == "open" and sent is not None and bool(sent.statement),
            "statement_open": joint.state == "open" and sent is not None and sent.statement_open,
            "extend_by": due.isoformat() if today <= (due := calc._return_due_date(year)[0]) else None}


def _joint(f: Facts, profile: Profile) -> JointChoice | None:
    interview, today = f.extra.model_dump(mode="json"), counted_to(f.year, f.today)
    own, problems, _ = residence.settle(profile, interview, f.year, today)
    return joint_choice.settle(profile, interview, f.year, today, own, problems, interview.get("return_answers") or {}, f.sent)


def _under_the_choice(f: Facts, profile: Profile, own: Conclusion) -> Conclusion | None:
    """An earlier return was filed with the choice to treat both spouses as residents, and it goes on (one rule with the
    calculator: ``residence.choice_continues``). Then the person's own residency does not lead to the form of the return.
    Whether that choice was the one for a single year (IRC 6013(h)) is not known, so no form is named at all."""
    if not own.definitive or not residence.choice_continues(
            profile, f.extra.model_dump(mode="json"), f.year, Residency(status=own.status)):
        return None
    return replace(own, codes=["section_6013_election_continues", *own.codes], status="undetermined",
                   return_form="undetermined", definitive=False, limits=None, citations=[CITATION_CHOICE_GOES_ON, *own.citations])


def household_conclusion(f: Facts, profile: Profile) -> tuple[dict[str, Any], dict[Person, Conclusion]]:
    """The taxpayer's conclusion, with the spouse's own under ``spouse`` when married; and beside it what each person's own
    facts say, which the questionnaire goes by."""
    found: dict[Person, Conclusion] = {"taxpayer": conclude(f, profile, "taxpayer")}
    shown = found["taxpayer"]
    if married(f):
        found["spouse"] = conclude(f, profile, "spouse")
        if (chosen := _under_the_choice(f, profile, shown)) is not None:
            shown = chosen
    spouse = found.get("spouse")
    return {**shown.shown(), "spouse": spouse.shown() if spouse is not None else None,
            "joint": joint_view(_joint(f, profile), f.sent, f.year, f.today) if spouse is not None else None,
            "form_8843": _form_8843(f.year, [person for person, own in found.items() if _days_left_out(own, f.year)])}, found


def _days_left_out(own: Conclusion, year: int) -> bool:
    """On F, J, M or Q, and the days of the year do not count for that."""
    years = own.result.exempt_years if own.result is not None else None
    return years is not None and any(record.year == year and record.exempt for record in years.records)


def _form_8843(year: int, people: list[Person]) -> dict[str, Any] | None:
    """Everybody who leaves out days as an exempt individual files one: with their own return, or alone by the day a
    nonresident without wages has for one (Form 8843 (2025), p. 3). Children are known here only by name, so the page says
    that it is for them too. ``address``: None as long as the year's is not published."""
    if not people:
        return None
    pack, rules = federal_pack("f8843", year), law(year)
    where = getattr(rules.mailing_addresses, "f8843_standalone", None)
    alone_by = getattr(rules.deadlines, "nonwage_1040nr_due_date", None) or rules.deadlines.filing_due_date
    return {"people": people, "alone_by": alone_by, "address": where and where["address"],
            "form": pack.source_url, "citations": [{"title": f"Form 8843 ({year}), When and Where To File", "url": pack.source_url}]}
