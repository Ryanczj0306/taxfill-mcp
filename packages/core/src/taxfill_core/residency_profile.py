"""One reading of a profile's residency facts, shared by intake, the estimate and compare_scenarios (JR1 review).

JR1 (P-043) gated readiness on a residency answer that is not settled. The review (TR-1, TR-2, TR-6) found the
surfaces reading the same profile differently: intake applied the gate to a green card that starts after the year
but not to one that starts inside it, the estimate fell back to the raw ``us_person`` answer, and intake settled a
recount from I-94 counts that the estimate still called open. Every rule that decides those questions lives here
now, so ``intake_checklist`` is ready exactly when ``estimate_refund`` is definitive for the same profile — but for day
counts and statuses that are missing and cannot change the answer (:func:`open_counts`): the estimate does without them,
the intake asks for them, since the forms report them:

* :func:`lpr_view` — whether the person was a lawful permanent resident in the year. ``identity.us_person`` True is a
  citizen or green-card holder, and a recorded green-card start (``lpr_start``) AFTER the year means the person
  was not one in it (Pub 519 (2025) ch. 1, Green Card Test: "You are a resident for tax purposes if you are a lawful
  permanent resident of the United States at any time during calendar year 2025").
* :func:`gate_applies` — whose residency must be settled before a return is prepared: a visa filer, a green-card
  holder whose card starts after the year or inside it (Pub 519 (2025) p. 10: "If you meet the green card test at
  any time during a calendar year, but do not meet the substantial presence test for that year, your residency
  starting date is the first day in the calendar year on which you are present in the United States as a lawful
  permanent resident"), and a declared U.S. person with a visa timeline.
* :func:`classify_person` — the one call into :func:`taxfill_core.residency.classify`, with the green-card view,
  the first U.S. entry, the first day present, and the years whose day counts come from a document or a computation
  (``documented_days``: classify settles a recount on them).
"""

from __future__ import annotations

from bisect import bisect_left
from datetime import date
from itertools import product
from typing import Any, NamedTuple

from taxfill_core import residency
from taxfill_core.schemas.profile import Answer, Provenance, ResidencyFacts

__all__ = [
    "answered",
    "certain_nonresident",
    "classify_person",
    "days_by_year",
    "documented_years",
    "first_year_choice",
    "gate_applies",
    "green_card_after_year",
    "green_card_in_year",
    "left_in_year",
    "lpr_view",
    "missing_day_counts",
    "most_day_counts",
    "open_counts",
    "prior_year_form",
    "prior_year_resident",
    "settled_nonresident",
    "two_nonresidents",
    "unrecorded",
    "us_person_for_year",
]


def answered(answer: Any) -> bool:
    """True when an Answer is present with a non-None value."""
    return answer is not None and getattr(answer, "value", None) is not None


def lpr_view(person: Any, year: int | None) -> tuple[bool, date | None]:
    """(is_lawful_permanent_resident, lpr_start) for ``year``: ``us_person`` True is a citizen or green-card holder,
    classified on the green card test (never routed to Form 1040-NR) with the recorded green-card start; one whose
    recorded green card started AFTER ``year`` was not a U.S. person in it."""
    us = getattr(person, "us_person", None) if person is not None else None
    if not answered(us) or us.value is not True:
        return False, None
    recorded = getattr(person, "lpr_start", None)
    start = recorded.value if answered(recorded) else None
    if start is not None and year is not None and start.year > year:
        return False, None
    return True, start


def green_card_after_year(person: Any, year: int | None) -> bool:
    """A declared U.S. person whose recorded green card started after ``year`` — a visa filer for that year."""
    us = getattr(person, "us_person", None) if person is not None else None
    recorded = getattr(person, "lpr_start", None) if person is not None else None
    return year is not None and answered(us) and us.value is True and answered(recorded) and recorded.value.year > year


def green_card_in_year(person: Any, year: int | None) -> bool:
    """A declared U.S. person whose recorded green card started inside ``year`` after January 1 — a possible
    dual-status year (Pub 519 (2025) p. 10), whatever the visa timeline holds."""
    is_lpr, start = lpr_view(person, year)
    return is_lpr and start is not None and year is not None and start.year == year and start > date(year, 1, 1)


def us_person_for_year(person: Any, year: int | None) -> bool | None:
    """True for a citizen or green-card holder in ``year``; False for a declared non-U.S. person, or a green-card
    holder whose card started after the year; None when ``us_person`` is not answered."""
    us = getattr(person, "us_person", None) if person is not None else None
    if not answered(us):
        return None
    return lpr_view(person, year)[0]


def prior_year_form(profile: Any, year: int | None) -> str | None:
    """The TAXPAYER's recorded return for ``year - 1`` (PriorFilings.return_forms), or None."""
    pf = getattr(profile, "prior_filings", None)
    if year is None or pf is None:
        return None
    return residency.prior_year_return_form(pf.return_forms, year)


def earlier_choice(profile: Any, year: int | None) -> int | None:
    """The year of the last joint return under the section 6013 choice, where nothing recorded says whether that choice still
    goes on in ``year``. IRC 6013(g)(3): it applies "to all subsequent taxable years until terminated". A Form 1040-NR or a
    dual-status return after it leaves nothing to go on; a Form 1040 does not. Three years back, as the return calculator."""
    filed, facts = getattr(profile, "prior_filings", None), getattr(profile, "residency_facts", None)
    if year is None or filed is None or (facts is not None and answered(facts.section_6013_election)):
        return None
    for before in range(year - 1, year - 4, -1):
        form = residency.prior_year_return_form(filed.return_forms, before + 1)
        if form == "1040_with_6013_election":
            return before
        if form in ("1040-NR", "dual_status"):
            return None
    return None


def prior_year_resident(profile: Any, year: int | None) -> bool | None:
    """The TAXPAYER's prior-year residency fact for ``year``: PriorFilings.return_forms[year - 1] only (JF5b;
    never filed_years), read with the taxpayer's visa timeline and day counts — so a 'not_filed' prior year whose
    own First-Year Choice was open is not a resident year (JR1 review, round 2:
    residency.prior_year_resident_from_return_forms). The spouse has no prior-filings fact."""
    pf = getattr(profile, "prior_filings", None)
    if year is None or pf is None:
        return None
    imm = getattr(profile, "immigration", None)
    return residency.prior_year_resident_from_return_forms(
        pf.return_forms, year,
        visa_periods=list(imm.visa_timeline) if imm is not None else [],
        days_by_year=days_by_year(getattr(profile, "residency_facts", None)),
    )


def days_by_year(rf: Any) -> dict[int, int]:
    """The recorded days present per year (``residency_facts.days_in_us``)."""
    if rf is None:
        return {}
    return {y: a.value for y, a in rf.days_in_us.items() if a is not None and a.value is not None}


def documented_years(rf: Any) -> list[int]:
    """The years whose day count comes from a document or a computation (I-94 travel history), not memory."""
    if rf is None:
        return []
    return sorted(
        y for y, a in rf.days_in_us.items()
        if a is not None and a.value is not None and a.provenance.kind != "user_stated"
    )


def gate_applies(profile: Any, year: int | None) -> bool:
    """Whether the residency gate applies to the TAXPAYER for ``year``: a visa filer (``us_person`` False, or
    unanswered with a visa timeline), a green-card holder whose card starts after the year or inside it, or a
    declared U.S. person with a visa timeline."""
    ident, imm = profile.identity, profile.immigration
    history = imm is not None and bool(imm.visa_timeline)
    us = getattr(ident, "us_person", None) if ident is not None else None
    if not answered(us):
        return history
    if us.value is False:
        return True
    return green_card_after_year(ident, year) or green_card_in_year(ident, year) or history


# classify_problem's answers when a fact is simply not recorded yet (the days / timeline questions ask for it).
NOT_RECORDED = ("no tax year was given", "no visa timeline is recorded", "no days in the U.S. are recorded")


def _classify_or_problem(
    imm: Any, rf: Any, year: int | None, *, person: Any, prior_year_resident: bool | None, section_6013_election: bool,
    prior_year_return_form: str | None = None, stays: Any = None, following_year_days: int | None = None,
) -> tuple[residency.ClassificationResult | None, str | None]:
    if year is None:
        return None, NOT_RECORDED[0]
    is_lpr, lpr_start = lpr_view(person, year)
    timeline = list(imm.visa_timeline) if imm is not None else []
    if not timeline and not green_card_in_year(person, year):
        return None, NOT_RECORDED[1]
    days = days_by_year(rf)
    if not days and not is_lpr:
        return None, NOT_RECORDED[2]
    first_entry = imm.first_us_entry.value if imm is not None and answered(imm.first_us_entry) else None
    first_day = rf.first_day_present.get(year) if rf is not None else None
    try:
        return residency.classify(
            timeline, days, year, prior_year_resident=prior_year_resident,
            is_lawful_permanent_resident=is_lpr, lpr_start=lpr_start, first_us_entry=first_entry,
            first_day_present=first_day.value if answered(first_day) else None,
            section_6013_election=section_6013_election, documented_days=documented_years(rf),
            prior_year_return_form=prior_year_return_form, stays=stays, following_year_days=following_year_days,
        ), None
    except (ValueError, AssertionError) as exc:
        # Incomplete or contradictory inputs — cannot classify yet; callers gate conditionally.
        return None, str(exc)


def classify_person(
    imm: Any, rf: Any, year: int | None, *, person: Any = None, prior_year_resident: bool | None = None,
    section_6013_election: bool = False, prior_year_return_form: str | None = None, stays: Any = None,
    following_year_days: int | None = None,
) -> residency.ClassificationResult | None:
    """The full :func:`residency.classify` result on one person's recorded facts, or None when it cannot be
    computed: no visa timeline (except a green card that starts inside the year — then the empty timeline is
    itself what is missing, and classify says so), no day counts (a green-card holder needs none), or facts classify
    rejects. ``prior_year_return_form`` is the TAXPAYER's recorded return for the prior year (classify reads it
    where the prior year's own First-Year Choice was open — JR1 review, round 2); a spouse has none. ``stays`` are the
    stays in the US behind the day counts, which the profile has no field for (the web app keeps the trips).
    ``following_year_days`` are the days of the year after, where the record has no total for it yet."""
    return _classify_or_problem(
        imm, rf, year, person=person, prior_year_resident=prior_year_resident,
        section_6013_election=section_6013_election, prior_year_return_form=prior_year_return_form, stays=stays,
        following_year_days=following_year_days,
    )[0]


def classify_problem(
    imm: Any, rf: Any, year: int | None, *, person: Any = None, prior_year_resident: bool | None = None,
    prior_year_return_form: str | None = None,
) -> str | None:
    """Why :func:`classify_person` returns None — classify's own message for facts it rejects — or None."""
    return _classify_or_problem(
        imm, rf, year, person=person, prior_year_resident=prior_year_resident, section_6013_election=False,
        prior_year_return_form=prior_year_return_form,
    )[1]


def left_in_year(imm: Any, rf: Any, year: int, *, person: Any = None) -> date | None:
    """The day the last recorded status of ``year`` ended, when that was before December 31 and nothing recorded shows a
    longer stay: no green card, not every day of the year in the country, no residence in the year after.

    IRC 7701(b)(2)(B): no residence for the part of a year "after the last day in such calendar year on which the
    individual was present in the United States", given a closer connection to a foreign country in that part and no
    residence "at any time during the next calendar year"."""
    last, days = date(year, 12, 31), days_by_year(rf)
    ends = [p.end or last for p in (imm.visa_timeline if imm is not None else []) if p.start <= last]
    if not ends or max(ends) >= last or max(ends).year < year or lpr_view(person, year)[0]:
        return None
    after = classify_person(imm, rf, year + 1, person=person) if year + 1 in days else None
    stayed = days.get(year, 0) >= last.timetuple().tm_yday or (after is not None and after.classification != "nonresident")
    return None if stayed else max(ends)


def missing_day_counts(imm: Any, rf: Any, year: int) -> list[int]:
    """The years classify needs a day count for and does not find: ``year``, the two before it where the visa timeline
    reaches them, and every year up to it in F, J, M or Q status."""
    needed = {year} | {
        y for p in (imm.visa_timeline if imm is not None else [])
        for y in range(p.start.year, min(year, p.end.year if p.end is not None else year) + 1)
        if y >= year - 2 or residency.is_exempt_category_status(p.status)}
    return sorted(needed - set(days_by_year(rf)))


def _first_day(imm: Any, rf: Any, year: int) -> date | None:
    """The first day in the country that is recorded for ``year``: the year's own, or the first of all."""
    own = rf.first_day_present.get(year) if rf is not None else None
    entry = imm.first_us_entry
    return own.value if answered(own) else entry.value if answered(entry) else None


def most_day_counts(imm: Any, rf: Any, year: int) -> dict[int, int]:
    """The recorded day counts, and for each that is missing (:func:`missing_day_counts`) the most days that the recorded
    statuses leave room for."""
    return days_by_year(rf) | {
        y: residency.most_days(imm.visa_timeline, y, _first_day(imm, rf, y)) for y in missing_day_counts(imm, rf, year)}


class OpenCounts(NamedTuple):
    """What day counts that are missing leave open (:func:`open_counts`)."""

    answers: list[residency.ClassificationResult]  # classify's, the first with the most days
    possible: frozenset[str]                       # every classification that the missing counts allow


def _nonresident_whatever_the_status(imm: Any, rf: Any, year: int, **facts: Any) -> OpenCounts | None:
    """classify's nonresident answer for somebody who is no U.S. person and whose statuses do not classify, or None.

    A status can only take days out of the substantial presence test (IRC 7701(b)(5)), never add any. So where every day
    recorded counts, every day not recorded was a day in the country, and the test is still not met, no status and no
    number of days makes a resident of this person."""
    if us_person_for_year(facts.get("person"), year) is not False:
        return None
    entry = imm.first_us_entry.value if imm is not None and answered(imm.first_us_entry) else None
    rf = ResidencyFacts() if rf is None else rf
    stay = [{"status": "status not recorded", "start": date(year - 2, 1, 1), "end": None}]
    days = days_by_year(rf)
    few = days.get(year, 31) < 31   # then the test is not met whatever the years before hold ((3)(A)(i))
    counted = {y: 0 if few else residency.most_days(stay, y, entry) for y in range(year - 2, year + 1)} | days
    first_day = rf.first_day_present.get(year)
    try:
        answer = residency.classify(
            stay, counted, year, prior_year_resident=facts.get("prior_year_resident"),
            section_6013_election=facts.get("section_6013_election", False),
            first_day_present=first_day.value if answered(first_day) else None, documented_days=documented_years(rf),
            prior_year_return_form=facts.get("prior_year_return_form"))
    except (ValueError, AssertionError):
        return None
    return OpenCounts([answer], frozenset({answer.classification})) if answer.classification == "nonresident" else None


def _programs(imm: Any) -> list[Any]:
    """The visa history once for every reading of its J and Q statuses of which nobody recorded whether they were a student's or a
    teacher's, researcher's or trainee's; empty when there is none, or too many of them.

    The days of a student do not count for five calendar years, those of the others in a year with fewer than two such years
    among the six before it (IRC 7701(b)(5)(E)). So the first two calendar years are the same for all of them."""
    periods = list(imm.visa_timeline) if imm is not None else []
    bare = [i for i, p in enumerate(periods) if residency.category_not_recorded(p.status, p.sub_status)]
    return [] if not 0 < len(bare) < 5 else [
        imm.model_copy(update={"visa_timeline": [
            p.model_copy(update={"status": f"{p.status} {program[i]}"}) if i in program else p for i, p in enumerate(periods)]})
        for program in (dict(zip(bare, some)) for some in product(("student", "teacher"), repeat=len(bare)))]


def _whatever_the_program(imm: Any, rf: Any, year: int, **facts: Any) -> OpenCounts | None:
    """classify's answers on all of :func:`_programs`, where they are one and the same classification; or None."""
    answers: list[residency.ClassificationResult] = []
    possible: set[str] = set()
    for read in _programs(imm):
        own = classify_person(read, rf, year, **facts)
        found = OpenCounts([own], frozenset({own.classification})) if own is not None else open_counts(read, rf, year, **facts)
        if found is None:
            return None
        answers += found.answers
        possible |= found.possible
    return OpenCounts(answers, frozenset(possible)) if len(possible) == 1 else None


def certain_nonresident(imm: Any, rf: Any, year: int, days: dict[int, int], *, prior_year_resident: bool | None = None) -> bool:
    """:func:`residency.certain_nonresident` on one person's facts with these day counts, on every reading of the history."""
    return all(residency.certain_nonresident(
        read.visa_timeline, days, year, prior_year_resident=prior_year_resident,
        first_us_entry=imm.first_us_entry.value if answered(imm.first_us_entry) else None,
        documented_days=documented_years(rf)) for read in _programs(imm) or [imm])


def open_counts(imm: Any, rf: Any, year: int, **facts: Any) -> OpenCounts | None:
    """classify's answers where it lacks nothing but day counts, or where no status changes them (:func:`_whatever_the_program`,
    :func:`_nonresident_whatever_the_status`), or None. ``facts`` are :func:`classify_person`'s.

    More days only push towards residency (IRC 7701(b)(3)(A); an exempt year without a day is not used up), so every
    answer lies between the most days that the recorded statuses leave room for and none at all. The third reading is a
    dual-status year where the counts allow one: somebody who came just after January 1, and was here before that on as
    many days as leave the year before a nonresident's."""
    if (same := _whatever_the_program(imm, rf, year, **facts)) is not None:
        return same
    missing = missing_day_counts(imm, rf, year) if imm is not None and imm.visa_timeline else []
    if not missing:
        return _nonresident_whatever_the_status(imm, rf, year, **facts)
    most = {y: n for y, n in most_day_counts(imm, rf, year).items() if y in missing}
    fewest = {y: int(rf is not None and answered(rf.first_day_present.get(y))) for y in missing}
    rf = ResidencyFacts() if rf is None else rf

    def classified(counts: dict[int, int], of: int = year, **more: Any) -> residency.ClassificationResult | None:
        given = {y: Answer(value=n, provenance=Provenance.user_stated()) for y, n in counts.items()}
        return classify_person(imm, rf.model_copy(update={"days_in_us": {**rf.days_in_us, **given}}), of, **more)

    def resident_before(days: int) -> bool:
        before = classified(late | {last: days}, year - 1, person=facts.get("person"))
        return before is None or before.classification != "nonresident"

    late = most | ({year: max(most[year] - 1, fewest[year])} if year in most else {})
    if last := next((y for y in (year - 1, year - 2) if y in most), None):
        late[last] = max(bisect_left(range(most[last] + 1), True, key=resident_before) - 1, fewest[last])
    answers = [classified(counts, **facts) for counts in (most, fewest, late)]
    if None in answers:
        return _nonresident_whatever_the_status(imm, rf, year, **facts)
    possible = {r.classification for r in answers}
    if any(r.classification == "resident" and "residency.first_day_present" in r.open_questions for r in answers):
        possible.add("dual_status_candidate")
    return OpenCounts(answers, frozenset(possible))


def unrecorded(imm: Any, rf: Any, year: int) -> list[str]:
    """The intake questions on the facts classify needs for ``year`` and does not find. Without a visa timeline: that, and the
    days of the three years the substantial presence test counts (IRC 7701(b)(3)(A)(ii))."""
    if imm is None or not imm.visa_timeline:
        days = days_by_year(rf)
        return ["immigration.visa_timeline", *(f"residency.days_in_us.{y}" for y in (year - 2, year - 1, year) if y not in days)]
    return [f"residency.days_in_us.{y}" for y in missing_day_counts(imm, rf, year)]


def settled_nonresident(imm: Any, rf: Any, year: int, *, person: Any = None) -> tuple[bool, list[str]]:
    """(whether the recorded facts settle that this person was not a U.S. resident at any time in ``year``, the intake
    questions that would settle it).

    IRC 7701(b)(1)(A): an alien is a resident "if (and only if)" by a green card, the substantial presence test or the
    first-year election, and each of the last two needs 31 days of presence ((3)(A)(i); (4)(A)(iv)(I)) — so a recorded
    count under 31 settles it whatever the other years hold. A higher one, or one that is missing in a year of the visa
    timeline, does where classify's own answer for the year asks for nothing more and that year's First-Year Choice was
    closed."""
    days, card = days_by_year(rf).get(year), getattr(person, "lpr_start", None)
    if lpr_view(person, year)[0] or (answered(card) and card.value.year <= year):
        return False, []
    if days is None and (imm is None or not residency.most_days(imm.visa_timeline, year)):
        return False, [f"residency.days_in_us.{year}"]
    if days is not None and days < 31:
        return True, []
    own = classify_person(imm, rf, year, person=person)
    opened = open_counts(imm, rf, year, person=person) if own is None else None
    answers = [own] if own is not None else opened.answers if opened is not None else []
    settled = bool(answers) and all(
        a.classification == "nonresident" and a.definitive and not a.open_questions
        and not (a.first_year_choice is not None and a.first_year_choice.available) for a in answers)
    return settled, list(own.open_questions) if own is not None else [
        f"residency.days_in_us.{y}" for y in missing_day_counts(imm, rf, year) if not settled]


def first_year_choice(
    imm: Any, rf: Any, year: int, *, person: Any = None, prior_year_resident: bool | None = None,
) -> tuple[bool, bool | None]:
    """(whether the recorded facts leave this person the First-Year Choice for ``year``, given enough days in the year after;
    whether the days recorded for the year after meet its substantial presence test, None where none are recorded)."""
    def available(following: int | None) -> bool:
        own = classify_person(
            imm, rf, year, person=person, prior_year_resident=prior_year_resident, following_year_days=following)
        return own is not None and own.first_year_choice is not None and own.first_year_choice.available

    return available(date(year + 1, 12, 31).timetuple().tm_yday), (
        available(None) if year + 1 in days_by_year(rf) else None)


def two_nonresidents(profile: Any, year: int, *, joint: str | None = None) -> tuple[bool, str]:
    """(whether a First-Year Choice can open a joint return to this couple of two nonresidents, the rule in words).

    IRC 6013(h)(1) needs a spouse who is a resident at the close of the year and was none at its beginning, married to a
    citizen or resident; Treas. Reg. 1.6013-7(a)(1): "Two married individuals who are nonresident aliens at the beginning of
    a taxable year and who are U.S. citizens or residents on the last day of that taxable year qualify for the election."
    IRC 6013(g)(2) needs one who is a nonresident then, married to a citizen or resident. The election of IRC 7701(b)(4)
    makes an alien "a resident of the United States for the portion of the election year which begins on the 1st day of the
    earliest testing period": both opens the first, one alone the second. ``joint``: the joint return's figure in words."""
    spouse = profile.household.spouse
    choices = {
        "you": first_year_choice(profile.immigration, profile.residency_facts, year, person=profile.identity,
                                 prior_year_resident=prior_year_resident(profile, year)),
        "your spouse": first_year_choice(spouse.immigration, spouse.residency_facts, year, person=spouse)}
    able = {who: met for who, (possible, met) in choices.items() if possible}
    if not able:
        return False, residency.SECTION_6013_SUSPENDED
    both, after = len(able) == 2, year + 1
    who = "one or both of you make" if both else "you make" if "you" in able else "your spouse makes"
    text = [
        f"On the facts recorded both of you are nonresident aliens for all of {year}. Then there is no joint return (IRC "
        f"6013(g)(3)), unless {who} the First-Year Choice (IRC 7701(b)(4)): to be a U.S. resident from a day in {year} on."]
    if both:
        text.append(
            f"If both of you make it, you can then choose together to be taxed as residents for the whole year and file one "
            f"joint Form 1040 (IRC 6013(h)), for {year} only. If only one of you makes it, the joint return is open by IRC "
            f"6013(g) instead, and that choice stays in force for later years until it is ended (Pub. 519, chapter 1).")
    else:
        text.append(
            "One of you is then a resident on December 31, and you can choose together to be taxed as residents for the whole "
            "year and file one joint Form 1040 (IRC 6013(g)). That choice stays in force for later years until it is ended "
            "(Pub. 519, chapter 1).")
    text.append(
        f"Whoever makes the First-Year Choice was no U.S. resident in {year - 1}, was here in {year} for at least 31 days in a "
        f"row and on at least 75% of the days from the first of them to December 31 (exempt days in F, J, M or Q status do not "
        f"count), and meets the substantial presence test for {after}.")
    whose = {"you": "your", "your spouse": "your spouse's"}
    for met, says in ((True, "meet that test"), (False, "do not meet that test")):
        if people := [whose[name] for name in able if able[name] is met]:
            text.append(f"{' and '.join(people).capitalize()} days recorded for {after} {says}.")
    if unknown := [name for name in able if able[name] is None]:
        fields = [("" if name == "you" else "household.spouse.") + "residency_facts.days_in_us" for name in unknown]
        text.append(f"Record {' and '.join(whose[name] for name in unknown)} days in the U.S. in {after} "
                    f"({' and '.join(fields)}) to settle that.")
    text.append(
        "The joint return cannot be sent before the test is met; Form 4868 gives more time, with the tax of the separate "
        "returns paid by the regular due date.")
    text.append(
        "On the joint return all income of both of you from all countries is taxed"
        + (f". If all of it is recorded here, that return gives {joint}." if joint else "."))
    return True, " ".join(text)
