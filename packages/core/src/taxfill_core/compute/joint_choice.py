"""The joint return by choice: a married couple of whom one was no U.S. resident for the whole year, and who may choose to be
treated as residents all year (IRC 6013(g) and (h)).

Which choice is open rests on each one's own residency, which residence.py settles:

* 6013(g): one of the two is a citizen or resident on December 31, the other a nonresident. It goes on in later years until it
  ends (Pub. 519 (2025) ch. 1, pp. 13-14; 26 CFR 1.6013-6).
* 6013(h): both are citizens or residents on December 31, and at least one was a nonresident on January 1. It holds for one year, once
  in a lifetime (Pub. 519 (2025) ch. 1, pp. 11-12; 26 CFR 1.6013-7).
* A First-Year Choice comes before either and makes December 31 a resident's. Where it can be made, there is more than one way, and
  the couple decides (IRC 7701(b)(4); Pub. 519 (2025) ch. 1, pp. 10-11).

Nothing here chooses. Both spouses are asked, and without two answers there is no such return.

Read 2026-12-25: the texts named, and Instructions for Form 1040 (2025), pp. 13-14."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any, NamedTuple, Protocol, get_args

from taxfill_core import calc, residency
from taxfill_core.compute import residence
from taxfill_core.compute.common import Work
from taxfill_core.compute.models import ByChoice, JointChoice, JointOption, Note, Person, Problem, Residency, ReturnFacts, Side
from taxfill_core.compute.questions import Question
from taxfill_core.schemas.profile import Profile

__all__ = ["ANSWERS", "CHOOSE", "EARLIER", "OWED_BEFORE", "QUESTIONS", "REASONS", "TOO_LATE", "TOGETHER", "TOGETHER_BEFORE", "Sent", "ask", "both_choose",
           "foreign_pay", "joint_closed", "joint_until", "notes", "possible", "settle", "taken", "terms", "turned_down", "with_choice", "without"]

PEOPLE: tuple[Person, ...] = get_args(Person)
CHOOSE, EARLIER = "joint_choice", "earlier_joint_choice"
FIRST_YEAR, LAST_YEAR = "first_year_choice", "first_year_choice_last_year"
FOREIGN_PAY, PAY_TAXED, OTHER_FOREIGN = "foreign_pay", "foreign_pay_taxed", "other_foreign_income"
TOGETHER, TOGETHER_BEFORE, OWED_BEFORE = "investment_tax_together", "investment_tax_together_before", "investment_tax_owed_before"
COUNTRY, MORTGAGE = "country_of_citizenship", "mortgage_within_separate_limit"
_ANSWERS = ("choose", "do_not_choose")
# Of the two, in any marriage: a choice under (g) that still holds, one that ended, one under (h).
_EARLIER = ("none", "g_in_force", "g_ended", "h_used", "g_ended_and_h_used")

QUESTIONS = (
    Question(CHOOSE, "choice", _ANSWERS, _ANSWERS),      # of each: both have to sign it
    Question(EARLIER, "choice", _EARLIER, _EARLIER),
    # Only on a return by the choice, which has the income of both from all countries from January 1 on.
    Question("treaty_residence_abroad", "yes_no", (True, False)),  # one of them says under a treaty to be a resident elsewhere
    Question(FOREIGN_PAY, "money", (Decimal("0.00"),)),  # pay for work outside the U.S. that is on no Form W-2, in dollars
    Question(PAY_TAXED, "yes_no", (True, False)),        # another country took or takes tax from it
    Question(OTHER_FOREIGN, "yes_no", (True, False)),    # rent, sales, a pension, a business: whatever no document here shows
    Question(TOGETHER, "yes_no", (True, False)),         # the second election, on Form 8960
    Question(TOGETHER_BEFORE, "yes_no", (True, False)),  # made in an earlier year of a choice under (g) that is still in force
    Question(OWED_BEFORE, "yes_no", (True, False)),      # the resident owed that tax alone in an earlier year: then it is too late
    # Of the spouse, for a return of their own beside the joint one (joint_compare.py). The profile has the taxpayer's.
    Question(COUNTRY, "words"),
    Question(MORTGAGE, "yes_no", (True, False)),         # all of the interest would count on a separate return too, with half the limit
)
ANSWERS = frozenset({"treaty_residence_abroad", FOREIGN_PAY, PAY_TAXED, OTHER_FOREIGN, TOGETHER, TOGETHER_BEFORE, OWED_BEFORE})

# Why no choice is open. "nobody_a_resident": both were nonresidents on December 31, and no First-Year Choice can change that.
# "spouse_died": not worked here, which does not say that the couple had none. The last two are about a return that was sent. Whoever
# did not make the First-Year Choice as 26 CFR 301.7701(b)-4(c)(3)(v) says "must file his or her income tax return for the current
# year as a nonresident alien", but for "clear and convincing evidence" of steps taken in time ((c)(3)(vi)).
# TOO_LATE is about every couple, also one that needs no choice.
TOO_LATE = "too_late_after_separate"
REASONS = frozenset({TOO_LATE, "nobody_a_resident", "spouse_died", "choice_ended", "choice_used", "choice_rests", "first_year_choice_closed",
                     "first_year_choice_not_made", "sent_before_the_day"})


def joint_until(year: int) -> date:
    """The last day for a joint return after a separate one: not "after the expiration of 3 years from the last date prescribed by
    law for filing the return for such taxable year (determined without regard to any extension of time granted to either
    spouse)", IRC 6013(b)(2)(A). April 15 also for whom June 15 was named, and not moved from a weekend: the earlier day is safe.
    It is the day that is shown. Nothing is refused before :func:`joint_closed`."""
    return date(year + 4, 4, 15)


def joint_closed(year: int, own: Residency | None, wages: bool | None) -> date:
    """The latest day that this can be. The law itself names June 15 for a nonresident without wages under withholding (IRC 6072(c)),
    which the person may have been while ``own`` or ``wages`` is not known. A weekend or a holiday in the District of Columbia moves "the last day
    prescribed ... for the performance of any act", also of one "within a prescribed period" (26 CFR 301.7503-1(a)). No text names
    the joint return with either, so this day is not advised to anybody. For a taxpayer "affected by a
    federally declared disaster" the IRS "may specify a postponement period", also for filing (26 CFR 301.7508A-1(b)(1), (c)(1)(i)).
    Nothing here knows of it, so the words for the person name it."""
    june = not wages and (own is None or own.status == "nonresident")
    return calc._roll_7503(date(year + 4, 6 if june else 4, 15))


class Sent(NamedTuple):
    """A return that was sent: the main form, the day, whether a joint one had the statement of the choice, and whether there was more
    time to file. None: not known. ``joint``: it was a joint one. ``spouse_filed``: beside a separate one the spouse sent one too.
    ``due`` and ``longer``: its last day without and with Form 4868, where they are not the usual ones. ``wages``: it has wages or
    tax withheld from them."""

    form: str
    filed_on: date | None = None
    statement: bool | None = None
    extended: bool | None = None
    joint: bool | None = None
    spouse_filed: bool | None = None
    due: date | None = None
    longer: date | None = None
    wages: bool | None = None

    @property
    def statement_open(self) -> bool:
        """A joint return, and nobody has said whether both signed the statement of the choice."""
        return bool(self.joint) and self.statement is None

    def too_late(self, year: int, today: date, own: Residency | None) -> bool:
        """The time for a joint return in place of this separate one is over for sure. Of one spouse is enough: IRC 6013(b)(1)."""
        return self.joint is False and today > joint_closed(year, own, self.wages)

    def past_the_safe_day(self, year: int, today: date) -> bool:
        """The day that is shown is over. The time itself may not be: :meth:`too_late`."""
        return self.joint is False and today > joint_until(year)

    def last_days(self, year: int) -> tuple[date, date | None]:
        """The day the return was due, and the one with more time, with Form 4868 or for a stay abroad. None: there was no more."""
        due, longer, *_ = calc._return_due_date(year)
        return self.due or due, self.longer or (None if self.extended is False else longer)


# ── which choice is open ─────────────────────────────────────────────────────
def _side(profile: Profile, interview: Mapping[str, Any], year: int, today: date, who: Person,
          own: Residency | None, problems: list[Problem]) -> Side:
    if own is None or problems:
        return Side(person=who, residency=own, problems=problems)
    first, last = {"resident": ("resident", "resident"), "dual_status": ("nonresident", "resident"),
                   "nonresident": ("nonresident", "nonresident")}[own.status]
    return Side(person=who, residency=own, january_1=first, december_31=last,
                first_year=residence.first_year(profile, interview, year, today, own, who))


def _options(sides: list[Side]) -> list[JointOption]:
    """Every way, by the status on December 31 after each set of First-Year Choices."""
    out = []
    able = [s.person for s in sides if s.first_year is not None]
    for makers in ([], *([p] for p in able), able if len(able) == 2 else None):
        if makers is None:
            continue
        away = [s.person for s in sides if s.december_31 == "nonresident" and s.person not in makers]
        if len(away) == 2:
            continue
        found = [s.first_year for s in sides if s.person in makers]
        days = [f.day for f in found]
        out.append(JointOption(
            section="g" if away else "h", first_year_choices=makers,
            # (g): "the nonresident spouse"; (h): everybody who was no resident on January 1 (Instructions for Form 1040 (2025), p. 14).
            names=away or [s.person for s in sides if s.january_1 == "nonresident"],
            met=all(f.met for f in found), day=max(days) if days and None not in days else None))
    return out


def _said_before(profile: Profile, year: int) -> bool:
    """A joint return of the last three years was filed with one of the choices. It only leads to a question, so a Form 1040-NR in
    between does not end the search, as it does in residence.choice_continues."""
    filed = profile.prior_filings
    return filed is not None and any(
        residency.prior_year_return_form(filed.return_forms, before + 1) == "1040_with_6013_election" for before in range(year - 3, year))


def _family_alone(one: Residency, other: Residency, year: int) -> bool:
    """Days of the year that are left out as those of the family of an exempt individual, while the other one was none. The family
    is exempt "only if the spouse's ... visa status are derived from and dependent on the visa classification of the exempt
    individual" (26 CFR 301.7701(b)-3(b)(8)): what holds then is not said."""
    def left_out(own: Residency, *, family: bool) -> set[int]:
        given, exempt = (own.result or {}).get("inputs") or {}, (own.result or {}).get("exempt_years")
        if not exempt:
            return set()
        rows = [p for p in given["visa_periods"] if calc.FICA_DEPENDANT_STATUS_RE.match(p["status"].strip().upper())] if family else given["visa_periods"]
        since, days = given.get("lpr_start"), residency._exempt_ordinals(
            residency._normalize_periods(rows), year, residency.ExemptYearsResult.model_validate(exempt))
        return {day for day in days if not since or day < date.fromisoformat(str(since)).toordinal()}

    return bool(left_out(one, family=True) - left_out(other, family=False))


def settle(
    profile: Profile, interview: Mapping[str, Any], year: int, today: date, own: Residency | None, problems: list[Problem],
    answers: Mapping[str, Any], sent: Sent | None = None,
) -> JointChoice | None:
    """What is open to the couple. ``own`` and ``problems`` are the taxpayer's of :func:`residence.settle`. None: not married
    for the year."""
    if not residence.married_for_year(profile, year):
        return None
    theirs, more, _ = residence.settle(profile, interview, year, today, "spouse")
    sides = [_side(profile, interview, year, today, "taxpayer", own, problems),
             _side(profile, interview, year, today, "spouse", theirs, more)]
    open_ = [p for s in sides for p in s.problems]

    def found(state: str, **more: Any) -> JointChoice:
        return JointChoice(state=state, sides=sides, **more)

    late = [TOO_LATE] if sent is not None and sent.too_late(year, today, own) else []
    if any(s.residency is None for s in sides) or open_:
        return found("not_settled", problems=open_)
    if all(s.january_1 == s.december_31 == "resident" for s in sides):
        return found("not_needed", reasons=late)
    for one, other in (sides, reversed(sides)):
        one.family_alone = _family_alone(one.residency, other.residency, year)
    died = residence.death_year(profile)
    before = answers.get(f"taxpayer.{EARLIER}")
    if before in (None, "none") and _said_before(profile, year):
        return found("not_settled", problems=[
            Problem(code="question_open", kind="missing", params={"question": EARLIER, "person": "taxpayer"}) if before is None else
            Problem(code="facts_contradict", kind="missing", params={"questions": [EARLIER, "filed_forms"]})])
    if before == "g_in_force":
        if all(s.december_31 == "nonresident" for s in sides):
            return found("not_open", reasons=["choice_rests"])  # Pub. 519 (2025) p. 14, Suspending the choice
        if died == year:  # (g) holds for all of that year, on a separate return too (26 CFR 1.6013-6(b)(2)): not worked here
            return found("not_open", reasons=["spouse_died"])
        # Who becomes a resident in a year that (g) covers needs no (h): 26 CFR 1.6013-7(b).
        names = [s.person for s in sides if s.december_31 == "nonresident"] or [s.person for s in sides if s.january_1 == "nonresident"]
        return found("in_force", options=[JointOption(section="g", names=names)], reasons=late)
    if late:
        return found("not_open", reasons=late)
    options, reasons = _options(sides), []
    if not options:
        reasons.append("nobody_a_resident")

    def keep(allowed: list[JointOption], reason: str) -> None:
        nonlocal options
        if options and not allowed:
            reasons.append(reason)
        options = allowed

    # The regulations close either choice to a person of an earlier one, also with another spouse, and Pub. 519 (2025), pp. 11 and
    # 14, says the same. The Code speaks of "such two individuals".
    keep([o for o in options if not (o.section == "g" and before in ("g_ended", "g_ended_and_h_used"))], "choice_ended")
    keep([o for o in options if not (o.section == "h" and before in ("h_used", "g_ended_and_h_used"))], "choice_used")
    keep([o for o in options if not any(answers.get(f"{p}.{LAST_YEAR}") for p in o.first_year_choices)], "first_year_choice_closed")
    if sent is not None:
        # The First-Year Choice is made on the return for the year (IRC 7701(b)(4)(E)). Nobody is told that it can come later. The
        # separate return of the taxpayer says nothing about the spouse, whose own can still make it until its last day.
        # What is known about more time is the taxpayer's; the spouse may have had it alone. A return of theirs is not entered here.
        last = max(calc._return_due_date(year)[1], *(day for day in sent.last_days(year) if day))
        spouse_can = sent.spouse_filed is not False or today <= last
        with_it = sent.form == "1040" and sent.statement is not False

        def on_it(o: JointOption) -> list[Side]:
            return [s for s in sides if s.person in o.first_year_choices and (s.person == "taxpayer" or sent.joint is not False)]

        keep([o for o in options if (with_it or not on_it(o)) and (len(on_it(o)) == len(o.first_year_choices) or spouse_can)],
             "first_year_choice_not_made")
        keep([o for o in options if sent.filed_on is None or all(s.first_year.met and (
            s.first_year.day is None or s.first_year.day <= sent.filed_on) for s in on_it(o))], "sent_before_the_day")
    # "the statement must contain the name and address of the executor, administrator, or other person making the election on behalf
    # of the deceased spouse", who signs it (26 CFR 1.6013-6(a)(4)(ii)): that is not worked here. A choice that was made stands.
    keep([o for o in options if died is None or died > year and sent is not None and sent.statement], "spouse_died")
    return found("open", options=options) if options else found("not_open", reasons=reasons)


def terms(joint: JointChoice) -> residence.JointReturn:
    """On what terms a joint return is open, in the words of residence.joint_return. A death closes nothing by itself."""
    if TOO_LATE in joint.reasons:
        return "not_open"
    if joint.state == "open" or "spouse_died" in joint.reasons:
        return "needs_choice"
    return "not_open" if joint.state == "not_open" else "open"


# ── what the couple decided ──────────────────────────────────────────────────
class Asking(Protocol):
    def __call__(self, question: str, person: str = "taxpayer") -> Any: ...

    def contradict(self, *questions: str) -> None: ...


def both_choose(answers: Mapping[str, Any]) -> bool:
    return all(answers.get(f"{p}.{CHOOSE}") == "choose" for p in PEOPLE)


def turned_down(answers: Mapping[str, Any]) -> bool:
    return any(answers.get(f"{p}.{CHOOSE}") == "do_not_choose" for p in PEOPLE)


def possible(joint: JointChoice, answers: Mapping[str, Any]) -> list[ByChoice]:
    """Every return by the choice that can still come out of what is open, to see what each of them would ask or refuse."""
    own = {s.person: s.residency for s in joint.sides}
    if None in own.values():
        return []
    if joint.state == "not_settled":  # only whether an earlier choice still holds is open: then this return is one of two residents
        return [ByChoice(section="g", in_force=True, names=["spouse"], own=own)]
    fit = [o for o in joint.options if all(
        (said := answers.get(f"{p}.{FIRST_YEAR}")) is None or (said == "make") == (p in o.first_year_choices) for p in PEOPLE)]
    return [_way(joint, o) for o in fit or joint.options]


def _way(joint: JointChoice, way: JointOption) -> ByChoice:
    return ByChoice(section=way.section, in_force=False, names=way.names, own={s.person: s.residency for s in joint.sides}, met=way.met,
                    day=way.day, first_year={s.person: s.first_year for s in joint.sides if s.person in way.first_year_choices})


def taken(joint: JointChoice, ask: Asking) -> ByChoice | None:
    """The way the couple takes, or None with the questions asked through ``ask``. Called when both want a joint return."""
    if joint.state == "in_force":
        return ByChoice(section="g", in_force=True, names=joint.options[0].names, own={s.person: s.residency for s in joint.sides})
    if joint.state != "open":
        return None
    said = [ask(CHOOSE, p) for p in PEOPLE]
    before, left = ask(EARLIER, "taxpayer"), joint.options
    for p in PEOPLE:
        if any(p in o.first_year_choices for o in left):
            # Asked too where every way needs it: it can be taken back only with the consent of the IRS.
            make = ask(FIRST_YEAR, p)
            if make == "make" and ask(LAST_YEAR, p) is None or make is None:
                before = None
            left = [o for o in left if (p in o.first_year_choices) == (make == "make")] if make else left
    if None in (*said, before) or "do_not_choose" in said:
        return None
    if len(left) != 1:
        ask.contradict(FIRST_YEAR, CHOOSE)
        return None
    return _way(joint, left[0])


def with_choice(facts: ReturnFacts, choice: ByChoice) -> ReturnFacts:
    """The facts of two residents for the whole year. What the taxpayer was before stays with the residency: a treaty's rules for
    students rest on it. The First-Year Choices are in ``choice``."""
    # What was said to divide the income between two parts of the year divides nothing on this return.
    gone = {k for k in (*facts.answers, *facts.unknown) if k.partition(".")[2].startswith("nonresident_period_")}
    gone |= {f"{p}.{q}" for p in PEOPLE for q in (FIRST_YEAR, LAST_YEAR, COUNTRY)}
    return facts.model_copy(update={
        "form": "1040", "by_choice": choice, "notes": [*facts.notes, *notes(choice)], "residency": facts.residency.model_copy(update={
            "status": "resident", "starting_date": None, "next_year_test_met_on": None, "next_year": None}),
        **_less(facts, gone)})


def without(facts: ReturnFacts) -> ReturnFacts:
    """Any other return, less the answers that only a return by the choice reads."""
    return facts.model_copy(update=_less(facts, {
        *(f"spouse.{q}" for q in (FIRST_YEAR, LAST_YEAR, COUNTRY)), *(f"{p}.{q}" for p in PEOPLE for q in ANSWERS)}))


def _less(facts: ReturnFacts, gone: set[str]) -> dict[str, Any]:
    """Also less an "I don't know" to the choice itself or to an earlier one: here they are settled or still asked, and no scope reads
    them."""
    gone = gone | {*(f"{p}.{CHOOSE}" for p in PEOPLE), f"taxpayer.{EARLIER}"} & set(facts.unknown)
    return {"answers": {k: v for k, v in facts.answers.items() if k not in gone}, "unknown": [k for k in facts.unknown if k not in gone]}


def only_by_choice(choice: ByChoice) -> list[Person]:
    """Who is a resident by nothing but the choice of the couple. It reaches chapters 1 and 24 of the Code (IRC 6013(g)(1), (h)(1)) and
    makes nobody a resident under section 7701(b), as the First-Year Choice does."""
    return [p for p, own in choice.own.items() if own.status == "nonresident" and p not in choice.first_year]


def notes(choice: ByChoice) -> list[Note]:
    out = []
    if not choice.met:
        out.append(Note(code="joint_return_not_before", params={"day": choice.day.isoformat() if choice.day else None}))
    if choice.section == "g" and {r.status for r in choice.own.values()} == {"dual_status", "nonresident"}:
        # Pub. 519 (2025) p. 13 speaks of one nonresident at the end of the year, the form of "dual-status spouse(s)" too.
        out.append(Note(code="joint_choice_name_not_settled", params={"names": list(choice.names)}))
    return out


# ── what only this return needs ──────────────────────────────────────────────
def ask(w: Work) -> None:
    """Both are taxed on the income of the whole year from all countries: Pub. 519 (2025) pp. 11 and 13."""
    if w.need("treaty_residence_abroad"):
        # "Neither you nor your spouse can claim under any tax treaty not to be a U.S. resident": Pub. 519 (2025) p. 13; for (h)
        # 26 CFR 1.6013-7(a)(2) with 1.6013-6(a)(2)(v).
        w.refuse("treaty_residence_abroad_not_covered")
    for p in w.people:
        if w.need(FOREIGN_PAY, p) and w.need(PAY_TAXED, p):
            w.refuse("foreign_tax_on_pay_not_covered", person=p)  # Form 1116 or Form 2555
        if w.need(OTHER_FOREIGN, p):
            w.refuse("other_foreign_income_not_covered", person=p)
    student = [v for v in w.facts.by_choice.own["spouse"].statuses_in_year if v.strip().upper().startswith(("F", "J", "M", "Q"))]
    if student and w.docs("W-2", "spouse"):
        w.note("spouse_treaty_not_checked")  # a treaty is worked for the taxpayer alone, whose country is known


def foreign_pay(w: Work) -> dict[str, Decimal]:
    """For Form 1040 line 1a: Pub. 17 (2025) p. 47, foreign wages "even if you don't receive a Form W-2"."""
    if w.facts.by_choice is None:
        return {}
    paid = {f"{p}.{FOREIGN_PAY}": w.dollars(FOREIGN_PAY, p) for p in w.people}
    if any(paid.values()):
        w.note("foreign_pay_exclusion_not_checked")
    return paid
