"""From a workspace to :class:`ReturnFacts`, or to everything that is still open.

Nothing is assumed: a row that says a document exists needs the entered document, an answer in words needs its dollars,
and "I don't know" is reported as that."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from datetime import date
from typing import Any, get_args

from taxfill_core import calc, residency_profile
from taxfill_core.benefit_status import benefit_answer, benefit_view
from taxfill_core.compute import joint_choice, paystubs, people, residence, shared
from taxfill_core.compute.engine import YEARS, Check, all_questions, checked, law, money
from taxfill_core.compute.lines import printed
from taxfill_core.compute.models import ByChoice, Dependent, FactDocument, FactsResult, FilingStatus, JointChoice, Note, Problem, Residency, ReturnFacts
from taxfill_core.compute.questions import ABOUT_DOCUMENTS, ABOUT_PAIRS, RETIRED, is_none, read_answer
from taxfill_core.compute.resident_treaty import treaty_state
from taxfill_core.compute.years import ESTIMATE_YEARS, RETURN_YEARS
from taxfill_core.extract import DOC_SPECS
from taxfill_core.foreign_papers import DEPOSIT, INTEREST
from taxfill_core.foreign_papers import KINDS as ABROAD
from taxfill_core.entered_documents import EnteredDocumentError, list_documents
# Private in core: which free-text rows record an answer.
from taxfill_core.intake import _mentions_1095a, _mentions_dependent_care, _mentions_foreign_account
from taxfill_core.presence import counted_to
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace

__all__ = ["allowed_statuses", "entered", "facts_from_workspace", "facts_of", "likely_lines", "people_on_list", "without_choice"]

CHOICE = "taxpayer.first_year_choice"
JOINT, HOUSEHOLD = "married_filing_jointly", "head_of_household"
SPOUSE_RESIDENT = "spouse.resident_all_year"

# Rows of the document inventory that are really a yes or no: "missing" is yes, "not_applicable" is no.
_MARKERS = {
    "marketplace_insurance": _mentions_1095a,
    "foreign_accounts": _mentions_foreign_account,
    "child_care": _mentions_dependent_care,
}
_WORDS = ("itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
          "hsa_coverage", "employer_stock_sales")  # ira_basis and dividend_boxes say nothing that the documents do not
_IRA_HSA = ("traditional_ira", "roth_ira", "hsa")
# Where a box, or a ticked item, usually brings an amount on Form 1040 or a schedule. _NONRESIDENT_TOO: the lines of these
# that a nonresident's interest, dividends and sales do not reach, so they have the same use on Form 1040-NR.
_USUALLY_ON = {
    (INTEREST, "interest"): ("2b",), (DEPOSIT, "interest_at_end"): ("2b",),
    ("1099-INT", "1"): ("2b",), ("1099-INT", "3"): ("2b",), ("1099-INT", "6"): ("20", "sched_3.1"),
    ("1099-DIV", "1a"): ("3b",), ("1099-DIV", "1b"): ("3a",), ("1099-DIV", "2a"): ("7a",), ("1099-DIV", "7"): ("20", "sched_3.1"),
    ("1099-B", "1d"): ("7a",), ("1099-NEC", "1"): ("8", "23"), ("1099-G", "1"): ("8", "sched_1.7"),
    ("1098-E", "1"): ("10", "sched_1.21"), ("1098-T", "1"): ("20", "29", "sched_3.3"),
}
_ITEMS_USUALLY_ON = {
    "interest_or_dividends": ("2b", "3b"), "investment_sales": ("7a",), "self_employment": ("8", "23"),
    "unemployment": ("8", "sched_1.7"), "overtime_pay": ("schedule_1a",), "tip_income": ("schedule_1a",), "car_loan_interest": ("schedule_1a",),
    "student_loan_interest": ("10", "sched_1.21"), "ira_contribution": ("10", "sched_1.20"),
    "education_costs": ("20", "29", "sched_3.3"), "foreign_tax_paid": ("20", "sched_3.1"),
}
_NONRESIDENT_TOO = {"8": "8", "10": "10", "schedule_1a": "schedule_1a", "19": "19", "23": "23b", "25b": "25b", "26": "26"}


def _missing(code: str, **params: Any) -> Problem:
    return Problem(code=code, params=params, kind="missing")


def _out(code: str, **params: Any) -> Problem:
    return Problem(code=code, params=params, kind="out_of_scope")


def without_choice(facts: ReturnFacts, sent: residence.FirstYearChoice) -> ReturnFacts:
    """The facts of a return that did not make the First-Year Choice, or not so that it counts: a nonresident's all year,
    whatever was answered."""
    note = Note(code="first_year_choice_closed")
    return facts.model_copy(update={
        "answers": {**facts.answers, CHOICE: "do_not_make"}, "unknown": [k for k in facts.unknown if k != CHOICE],
        "notes": [*facts.notes, note] if sent == "closed" and note not in facts.notes else facts.notes})


def facts_from_workspace(
    ws: Workspace, *, today: date | None = None, sent: joint_choice.Sent | None = None,
) -> FactsResult:
    """Read one return under the workspace lock. ``today`` is for tests. ``sent``: about a
    return that was sent already. A profile or questionnaire file that cannot be read raises, as its own
    loaders do."""
    today = today or date.today()
    year = ws.year
    if year not in YEARS:
        return FactsResult(problems=[_out("year_not_covered", year=year)])
    if today <= date(year, 12, 31) and year not in ESTIMATE_YEARS:
        return FactsResult(problems=[_out("year_not_over", year=year)])
    problems: list[Problem] = []
    with ws.locked():
        profile = Profile.model_validate(ws.load_profile() or {})
        interview: Mapping[str, Any] = ws.load_interview() or {}
        try:
            documents: list[FactDocument] | None = entered(ws)
        except EnteredDocumentError as exc:
            documents = None
            problems += [_missing(p.code, **p.params) for p in exc.problems]
    return facts_of(profile, interview, documents, year, today, sent, problems)


def facts_of(
    profile: Profile, interview: Mapping[str, Any], papers: list[FactDocument] | None, year: int, today: date,
    sent: joint_choice.Sent | None = None, problems: Iterable[Problem] = (),
) -> FactsResult:
    """The same from what the files hold. ``papers``: None when a document could not be read."""
    running, damaged, documents, problems = today <= date(year, 12, 31), papers is None, list(papers or ()), list(problems)
    notes = [Note(code="year_not_over_yet", params={"until": f"{year}-12-31"})] if running else []
    files = {f"documents/entered/{d.id}.json" for d in documents}
    answers, unknown = _answers(profile, interview, year, problems, {d.id for d in documents})
    if any(d.kind in ABROAD for d in documents):  # an entry about a bank abroad says yes by itself
        answers["taxpayer.foreign_accounts"], unknown = True, [k for k in unknown if k != "taxpayer.foreign_accounts"]
    if running and "taxpayer.extension" not in answers:  # nobody can ask for more time to file yet
        answers["taxpayer.extension"], unknown = "none", [k for k in unknown if k != "taxpayer.extension"]
    if year in ESTIMATE_YEARS:
        documents, open_, more_notes = paystubs.stand_in(profile, documents, answers, unknown, year, today)
        problems += open_
        notes += more_notes
    if not damaged:
        problems += _inventory(profile, files, documents) + _employers(profile, documents, year)
    residency, open_, more_notes = residence.settle(profile, interview, year, counted_to(year, today))
    problems += open_
    notes += more_notes
    choice = residence.choice_sent(residency, answers.get(CHOICE), *(sent or (None, None))[:2])
    couple = joint_choice.settle(profile, interview, year, counted_to(year, today), residency, open_, answers, sent)
    if couple is not None and couple.sides[1].december_31 is not None:  # settled by the days, before what was said
        answers[SPOUSE_RESIDENT] = couple.sides[1].residency.status == "resident"
        unknown = [k for k in unknown if k != SPOUSE_RESIDENT]
    if sent is not None and sent.statement and couple is not None and couple.state == "open":  # both signed it
        answers |= {f"{p}.{joint_choice.CHOOSE}": "choose" for p in ("taxpayer", "spouse")}
    chosen, asked = _by_choice(profile, interview, couple, answers, unknown, sent)
    problems += asked
    theirs = couple.sides[1].residency.status if couple is not None and couple.sides[1].december_31 is not None else (
        residence.spouse_residency(profile, interview, year))
    joint = residence.joint_return(residency, theirs, residence.choice_left(answers.get(CHOICE), choice))
    if chosen is not None and chosen.in_force:
        joint = "open"
    elif chosen is not None or couple is not None and couple.state == "open" and joint_choice.both_choose(answers):
        joint = "chosen"  # also while something else about the choice is still asked
    elif couple is not None and (couple.state == "not_open" or couple.state == "open" and joint_choice.turned_down(answers)):
        joint = "not_open" if couple.state == "open" else joint_choice.terms(couple)
    late = sent is not None and sent.too_late(year, today, residency)
    if late:
        joint = "not_open"
    # The choice of an earlier joint return makes the spouse a resident on every later return, also on one of the filer's own:
    # Instructions for Form 1040 (2025), p. 13; Pub. 501 (2025), p. 9: "You are considered married if you choose to treat your
    # spouse as a resident alien".
    continues = chosen is not None or (couple is None or couple.state == "not_settled") and (
        residence.choice_continues(profile, interview, year, residency))
    alone = {**answers, SPOUSE_RESIDENT: True} if continues else answers
    abroad = chosen is None and residency is not None and residency.status != "resident"
    status, more = _filing_status(profile, interview, year, joint, abroad, alone, unknown)
    # What they are asked about the choice settles the status too.
    problems += [p for p in more if not (asked and p.params.get("question") == "filing_status")]
    if status is not None and status != JOINT and _of_household(profile, "filing_status") == JOINT:
        notes.append(Note(code="joint_return_not_open", params={
            "reasons": [joint_choice.TOO_LATE] if late else couple.reasons if couple is not None else []}))
    if status == JOINT and sent is not None and sent.past_the_safe_day(year, today):
        notes.append(Note(code="joint_return_safe_day_over", params={"day": joint_choice.joint_until(year).isoformat()}))
    documents = whole_accounts(documents, status)
    dependents = _dependents(profile, interview, problems)
    if status is not None and printed("f1040", "credits_held_back", year):  # the forms from 2026 on
        answers |= _on_the_filing_day(profile, interview, status, year, today)
        unknown = [k for k in unknown if k not in answers]
    if chosen is not None or continues and status in ("married_filing_separately", HOUSEHOLD):
        answers[SPOUSE_RESIDENT] = True
    left = allowed_statuses(profile, year, joint, abroad, interview=interview, answers=alone)
    statuses = list(left) if isinstance(left, tuple) else []
    rests_on = status_rests_on(profile, interview, year, joint, abroad, alone)
    deciding = status is None and chosen is None and bool(asked)  # the status comes with the decision
    if residency is None or open_ or status is None and not deciding or damaged:  # without every document no scope can be judged
        return FactsResult(problems=_unique(problems), first_year_choice=choice, statuses=statuses, status_rests_on=rests_on, joint=couple)
    facts = ReturnFacts(
        year=year, form="1040-NR" if residency.status == "nonresident" else "1040", filing_status=status or JOINT,
        residency=residency, documents=documents, dependents=dependents, answers=answers, unknown=unknown, notes=notes,
        spouse_died_in_year=_of_household(profile, "marital_status") == "widowed" and (
            _of_household(profile, "spouse_death_year") == year))
    whole = facts
    if chosen is not None:
        facts, choice = joint_choice.with_choice(facts, chosen), None
    else:
        facts = joint_choice.without(facts)
    if choice not in (None, "made"):
        facts = without_choice(facts, choice)
    scope, inside = checked(facts)
    if choice == "made" and any(p.code == "first_year_choice_not_available" for p in inside.problems):
        choice = "not_open"  # by the days of the year itself, which only that scope counts
        facts = without_choice(facts, choice)
        scope, inside = checked(facts)
    if chosen is None and couple is not None and (asked or status == JOINT and joint_choice.terms(couple) == "needs_choice"):
        _either_way(facts, whole, couple, inside, allowed_statuses(profile, year, "not_open", abroad, interview=interview, answers=alone))
    elif chosen is None and couple is not None and couple.state == "open" and (sent is None or sent.form == "1040") and not (
            _of_household(profile, "filing_status") or joint_choice.turned_down(answers)) and (
            refused := [p for p in inside.problems if p.kind == "out_of_scope"]):
        was = inside.problems
        _either_way(facts, whole, couple, inside, (facts.filing_status,))
        if all(p in inside.problems for p in refused):
            inside.problems = was
        else:  # the joint return is not refused: what is missing is the decision
            ask = _Asking(answers, unknown)
            for person in joint_choice.PEOPLE:
                ask(joint_choice.CHOOSE, person)
            inside.problems += ask.problems
    inside.problems = [_waiting(p, profile, interview, residency, year, today) for p in inside.problems]
    problems = _unique([*problems, *(paystubs.on_the_paystub(p, documents) for p in inside.problems)])
    return FactsResult(facts=None if problems else facts, problems=problems, scope_id=scope.id,
                       # What the questionnaire settles is not asked again; an answer given to the question itself stays.
                       offered=[key for key in inside.offered if key not in answers or key in (interview.get("return_answers") or {})],
                       first_year_choice=choice, statuses=statuses, status_rests_on=rests_on, joint=couple)


def whole_accounts(documents: list[FactDocument], status: str | None) -> list[FactDocument]:
    """An account abroad in both names is on a separate return like one of the person's own, with all of its interest: whose the
    interest is "is determined by local law" (Pub. 550 (2025), p. 5), which nobody reads here, and all of it is never too little.
    The reports count the whole account for each owner (31 CFR 1010.350(e)(1)). A note says so."""
    if status in (None, JOINT):
        return documents
    return [d.model_copy(update={"owner": "taxpayer"}) if d.kind in ABROAD and d.owner == "joint" else d for d in documents]


def _either_way(facts: ReturnFacts, whole: ReturnFacts, couple: JointChoice, inside: Check, apart: Iterable[str]) -> None:
    """While the couple decides, leave of the problems those that the return has with the choice and without it. Any other is
    settled by the decision, so nobody can say yet that it is one. ``apart``: the statuses a return without the choice can
    have. ``whole``: with the answers that only the return by the choice reads."""
    alone = [checked(facts.model_copy(update={"filing_status": status}))[1] for status in apart]
    together = whole.model_copy(update={"filing_status": JOINT, "answers": {**whole.answers, SPOUSE_RESIDENT: True}})
    joint = [checked(joint_choice.with_choice(together, way))[1] for way in joint_choice.possible(couple, whole.answers)]
    ways = [*alone, *joint] if joint else []
    inside.problems = [p for p in alone[0].problems if ways and all(p in way.problems for way in ways)]
    inside.offered = [key for key in alone[0].offered if ways and all(key in way.offered for way in ways)]
    refused = ways and all(any(p.kind == "out_of_scope" for p in way.problems) for way in ways)
    if refused and not any(p.kind == "out_of_scope" for p in inside.problems):  # each for another reason, or with other words
        inside.refuse("neither_way_covered")


def _waiting(problem: Problem, profile: Profile, interview: Mapping[str, Any], residency: Residency, year: int, today: date) -> Problem:
    """The First-Year Choice that is not open yet, in place of one that the days do not allow: "You cannot file Form 1040 or 1040-SR
    or the statement until you meet the substantial presence test for 2026" (Pub. 519 (2025) p. 11). Only today tells them apart."""
    if problem.code != "first_year_choice_not_available" or today > date(year + 1, 12, 31):
        return problem
    found = residence.first_year(profile, interview, year, counted_to(year, today), residency, "taxpayer")
    if found is None or found.met:
        return problem
    due, *_ = calc._return_due_date(year)
    return _missing("first_year_choice_waits", day=found.day.isoformat() if found.day else None,
                    by=due.isoformat() if today <= due else None)


def _by_choice(
    profile: Profile, interview: Mapping[str, Any], couple: JointChoice | None, answers: Mapping[str, Any], unknown: list[str],
    sent: joint_choice.Sent | None = None,
) -> tuple[ByChoice | None, list[Problem]]:
    """What the couple chose, or what to ask because they want a joint return that needs the choice."""
    if couple is None or couple.state == "not_needed":
        return None, []
    wanted = _of_household(profile, "filing_status") == JOINT and not joint_choice.turned_down(answers)
    if couple.state == "not_open":
        # In the year of the death an earlier choice under (g) still holds, whatever they file.
        holds = answers.get(f"taxpayer.{joint_choice.EARLIER}") == "g_in_force"
        return None, [_out("joint_choice_after_death_not_covered")] if "spouse_died" in couple.reasons and (wanted or holds) else []
    ask = _Asking(answers, [*unknown, *(interview.get("unknown") or [])])
    if couple.state == "not_settled":  # the taxpayer's own open questions are said already
        mine, theirs = couple.sides
        earlier = [p for p in couple.problems if p not in mine.problems and p not in theirs.problems]
        away = mine.residency is not None and mine.residency.status != "resident"
        return None, earlier or (theirs.problems if away and (wanted or joint_choice.both_choose(answers)) else [])
    if couple.state == "open" and sent is not None and sent.statement_open:
        return None, [_missing("joint_statement_unknown")]  # they may have made the choice already
    if couple.state == "open" and not wanted and not joint_choice.both_choose(answers):
        said = any(f"{p}.{joint_choice.CHOOSE}" in (*answers, *unknown) for p in joint_choice.PEOPLE)
        if said and not joint_choice.turned_down(answers) and _of_household(profile, "filing_status") is None:
            for p in joint_choice.PEOPLE:  # one has begun to decide: the other's word is missing, and nothing else yet
                ask(joint_choice.CHOOSE, p)
        return None, ask.problems
    return joint_choice.taken(couple, ask), ask.problems


def entered(ws: Workspace) -> list[FactDocument]:
    return [FactDocument(id=d.id, kind=d.kind, owner=d.owner, payer=d.payer, boxes=d.boxes) for d in list_documents(ws)]


def likely_lines(ws: Workspace, *, today: date | None = None) -> frozenset[tuple[str, str]]:
    """The lines (form, line) of a return as typed that the facts on record make likely to have an amount, beside those every
    return has: to ask for them first. Nothing is worked out, so open questions do not matter. What cannot be read names none."""
    year = ws.year
    if year not in RETURN_YEARS:
        return frozenset()
    with ws.locked():
        profile, interview = Profile.model_validate(ws.load_profile() or {}), ws.load_interview() or {}
        try:
            documents = entered(ws)
        except EnteredDocumentError:
            documents = []
    answers, _ = _answers(profile, interview, year, [], {d.id for d in documents})
    dependents = _dependents(profile, interview, [])
    names: set[str] = set()
    for (kind, name), lines in _USUALLY_ON.items():
        if any(d.kind == kind and money(d, name) for d in documents):
            names.update(lines)
    for item in answers.get("taxpayer.other_items") or ():
        names.update(_ITEMS_USUALLY_ON.get(item, ()))
    if any(d.kind.startswith("1099") and money(d, "4") for d in documents):
        names.add("25b")
    if dependents:
        names.add("19")
        if any(d.born is None or d.born.year > year - 17 for d in dependents):
            names.add("28")  # paid out where the tax is used up
    if answers.get("taxpayer.child_care"):
        names.add("20")
    if any(shared.born_65(year, answers.get(f"{who}.birth_date")) for who in ("taxpayer", "spouse")):
        names.add("schedule_1a")
    if any((said := answers.get(f"taxpayer.{q}")) and not is_none(said) for q in ("estimated_payments", "prior_year_overpayment_applied")):
        names.add("26")
    tax = law(year).tax
    if any((money(d, "5") or 0) > tax.additional_medicare_tax.single_w2_filing_trigger for d in documents if d.kind == "W-2"):
        names.update(("23", "sched_2.medicare_on_wages"))
        if {"2b", "3b", "7a"} & names:
            names.add("sched_2.net_investment")
    residency, *_ = residence.settle(profile, interview, year, today or date.today())
    if residency is not None and residency.status == "resident" and treaty_state(ReturnFacts(
            year=year, form="1040", filing_status="single", residency=residency, documents=documents, answers=answers)) == "student":
        names.update(("8", "sched_1.8z"))
    out = {tuple(name.split(".")) if "." in name else ("f1040", name) for name in names}
    out |= {("f1040nr", _NONRESIDENT_TOO[name]) for name in names if name in _NONRESIDENT_TOO}
    return frozenset((form, printed(form, name, year)) for form, name in out)


def _unique(problems: list[Problem]) -> list[Problem]:
    out: list[Problem] = []
    for problem in problems:
        if problem not in out:
            out.append(problem)
    return out


def _answers(
    profile: Profile, interview: Mapping[str, Any], year: int, problems: list[Problem], ids: set[str],
) -> tuple[dict[str, Any], list[str]]:
    """Every answer by key, and the keys answered "I don't know"."""
    known = all_questions()
    out: dict[str, Any] = {}
    if profile.identity is not None and residency_profile.answered(profile.identity.dob):
        out["taxpayer.birth_date"] = profile.identity.dob.value
    spouse = profile.household.spouse if profile.household is not None else None
    if spouse is not None and residency_profile.answered(spouse.dob):
        out["spouse.birth_date"] = spouse.dob.value
    for id_, mentions in _MARKERS.items():
        rows = [d for d in profile.income_documents if mentions(d.kind)]
        if rows:
            out[f"taxpayer.{id_}"] = any(d.status != "not_applicable" for d in rows)
    count = len(profile.household.dependents) if profile.household is not None else 0
    people = ("taxpayer", "spouse", *(f"dependent_{i}" for i in range(1, count + 1)))  # in the order of the list

    def about(person: str, id_: str) -> list[str]:
        """The documents a key names, as many as its question is about; else none."""
        named = person.split("+") if id_ in ABOUT_DOCUMENTS and person not in people else []
        return named if len(named) == (2 if id_ in ABOUT_PAIRS else 1) else []

    def deleted(person: str, id_: str) -> bool:
        return not set(about(person, id_)) <= ids

    unknown = [k for k in interview.get("unknown") or []
               if (id_ := k.partition(".")[2]) in known and not deleted(k.partition(".")[0], id_)]
    payments, savings = profile.deductions_and_payments.get(year), profile.retirement_contributions.get(year)
    for id_ in _WORDS:
        said = getattr(payments, id_) if payments is not None else None
        if residency_profile.answered(said) and said.value.strip():
            if said.value.strip().casefold() == "unknown":  # how the profile keeps "I don't know"
                unknown.append(f"taxpayer.{id_}")
            else:
                out[f"taxpayer.{id_}"] = said.value
    for id_ in _IRA_HSA:
        said = getattr(savings, id_) if savings is not None else None
        if residency_profile.answered(said):
            out[f"taxpayer.{id_}"] = said.value
    for key, value in (interview.get("return_answers") or {}).items():
        person, _, id_ = key.partition(".")
        question = known.get(id_)
        if id_ in RETIRED or deleted(person, id_):
            continue
        try:
            if question is None or not question.stored or not (
                    about(person, id_) if id_ in ABOUT_DOCUMENTS else person in people):
                raise ValueError
            if value is not None:
                out[key] = read_answer(question, value)
        except ValueError:
            problems.append(_missing("answer_not_readable", question=id_, person=person))
    if "taxpayer.main_home_in_us" not in out and (home := _main_home(profile, year)) is not None:
        out["taxpayer.main_home_in_us"] = home
    tax_id = profile.identity.tax_id if profile.identity is not None else None
    if residency_profile.answered(tax_id) and tax_id.value.strip().startswith("9"):  # an ITIN, never a number for work
        out["taxpayer.ssn_valid_for_work"] = False
    if spouse is not None:
        if residency_profile.answered(spouse.tax_id) and spouse.tax_id.value.strip().startswith("9"):
            out["spouse.ssn_valid_for_work"] = False
    if (found := residence.spouse_residency(profile, interview, year)) is not None:  # by the visa rows, before what was said
        out[SPOUSE_RESIDENT] = found == "resident"
    if (stock := out.pop("taxpayer.employer_stock_sales", None)) is not None:  # in words: which sales, or "none"
        out.setdefault("taxpayer.sold_employer_stock", not is_none(stock))
    unknown = [k for k in unknown if k != "taxpayer.employer_stock_sales"]
    if profile.household is not None and residency_profile.answered(profile.household.marital_status):
        out["taxpayer.married_at_year_end"] = residence.married_for_year(profile, year)
    unknown = [k for k in dict.fromkeys(unknown) if k not in out]
    return out, unknown


def _on_the_filing_day(profile: Profile, interview: Mapping[str, Any], status: str, year: int, today: date) -> dict[str, bool]:
    """What the profile settles of the two questions about the status on the day the return is filed. A citizen or green card
    holder may work. benefit_status.py reads who is a citizen, a national or a qualified alien; its other answers are open."""
    def card_or_citizen(person: Any) -> bool:
        since = getattr(person, "lpr_start", None)
        return person is not None and residency_profile.answered(person.us_person) and person.us_person.value and (
            not residency_profile.answered(since) or since.value <= today)

    spouse = profile.household.spouse if profile.household is not None else None
    out = {f"{name}.citizen_or_work_authorized": True
           for name, person in (("taxpayer", profile.identity), ("spouse", spouse)) if card_or_citizen(person)}
    paid = {"qualified": True, "not_listed": False}.get(benefit_answer(status, *benefit_view(profile, year, today)))
    # A spouse's card can have come after the year. The profile has no place for its day, the questionnaire has; one spouse is
    # enough on a joint return (draft Instructions for Form 1040 (2026), Schedule 3-A).
    if status == "married_filing_jointly" and (interview.get("us_status") or {}).get("spouse") in ("green_card", "citizen"):
        since = (interview.get("green_card_since") or {}).get("spouse")
        if since and str(since) <= max(today, date(year + 1, 1, 1)).isoformat():
            paid = out["spouse.citizen_or_work_authorized"] = True
        elif not since and not card_or_citizen(spouse):
            paid = paid or None
    return out if paid is None else {**out, "taxpayer.citizen_or_qualified_alien": paid}


def _main_home(profile: Profile, year: int) -> bool | None:
    """Whether the homes on record were in the 50 states or DC for more than half the year; None when they leave it
    open. Instructions for Form 1040 (2025), line 27a: "United States" is the 50 states and the District of Columbia."""
    entry = profile.state_footprint.get(year)
    if entry is None:
        return None
    if entry.no_us_residence:
        return False
    first, last = date(year, 1, 1).toordinal(), date(year, 12, 31).toordinal()
    here: set[int] = set()
    abroad: set[int] = set()
    for row in entry.lived:
        days = range(max(row.start.toordinal(), first), min(row.end.toordinal() if row.end else last, last) + 1)
        (abroad if row.state in ("ABROAD", "PR", "GU", "VI", "AS", "MP") else here).update(days)
    half = (last - first + 1) / 2
    if len(here - abroad) > half:
        return True
    return False if len(abroad - here) >= half else None


def _inventory(profile: Profile, entered: set[str], documents: list[FactDocument]) -> list[Problem]:
    """Documents the profile names and nobody typed in."""
    out, projected = [], Counter(d.owner for d in documents if d.projected)
    for row in profile.income_documents:
        if row.status == "not_applicable" or row.file in entered or any(m(row.kind) for m in _MARKERS.values()):
            continue
        if projected[row.owner] and _names("W-2", row.kind.casefold()):  # a pay stub stands in for it
            projected[row.owner] -= 1
            continue
        if _is_another_form(row.kind):  # nothing the person could type in would answer this
            out.append(_out("document_kind_not_covered", document_kind=row.kind, owner=row.owner))
            continue
        out.append(_missing("document_missing" if row.status == "missing" else "document_not_entered",
                            document_kind=row.kind, owner=row.owner))
    return out


_FORM_NAME = re.compile(r"(?<![0-9a-z])(?:1099-[a-z]+|rrb-1099|1098|w-2c|k-[23]|2439|8805|8288-a)(?![0-9a-z])")


def _is_another_form(kind: str) -> bool:
    """Whether a row names an information return that cannot be typed in here (1099-LTC, 1098). A row is free text: "W-2
    from the library" and "broker's 1099" are documents still to be entered."""
    said = kind.casefold()
    return not any(_names(k, said) for k in DOC_SPECS) and _FORM_NAME.search(said) is not None


def _names(kind: str, said: str) -> bool:
    return re.search(rf"(?<![0-9a-z]){re.escape(kind.casefold())}(?![0-9a-z-])", said) is not None


def _employers(profile: Profile, documents: list[FactDocument], year: int) -> list[Problem]:
    """More jobs on record for the year than Forms W-2: one of them is missing."""
    jobs = {" ".join(e.employer.casefold().split()) for e in profile.employment.get(year, ())}
    forms = sum(d.kind == "W-2" for d in documents)
    return [_missing("document_missing", document_kind="W-2", owner="taxpayer")] if len(jobs) > forms else []


class _Asking:
    """The questions a filing status hangs on. ``problems`` has those that are still open."""

    def __init__(self, answers: Mapping[str, Any], unknown: Collection[str]):
        self.answers, self.unknown, self.problems = answers, unknown, []

    def __call__(self, question: str, person: str = "taxpayer") -> Any:
        key = f"{person}.{question}"
        if (said := self.answers.get(key)) is None:
            known = key not in self.unknown
            self.problems.append(Problem(
                code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
                params={"question": question, "person": person}))
        return said

    def contradict(self, *questions: str) -> None:
        self.problems.append(_missing("facts_contradict", questions=list(questions)))


def _filing_status(
    profile: Profile, interview: Mapping[str, Any], year: int, joint: residence.JointReturn | None, abroad: bool,
    answers: Mapping[str, Any], unknown: list[str],
) -> tuple[str | None, list[Problem]]:
    """The filing status where the facts leave one, or the one the person confirmed. A choice between two is theirs."""
    ask = _Asking(answers, [*unknown, *(interview.get("unknown") or [])])

    def open_(question: str) -> tuple[None, list[Problem]]:
        ask(question)
        return None, ask.problems

    chosen = _of_household(profile, "filing_status")
    allowed = allowed_statuses(profile, year, joint, abroad, interview=interview, answers=answers, ask=ask)
    if allowed is None:
        return None, ask.problems
    if isinstance(allowed, str):
        return open_(allowed)
    if chosen == HOUSEHOLD and HOUSEHOLD in allowed and residence.married_for_year(profile, year):
        kept = _married_household(profile, interview, year, answers, ask)  # now what was only possible has to be shown
        if kept is None:
            return None, ask.problems
        if not kept:
            allowed = tuple(s for s in allowed if s != HOUSEHOLD)
    if chosen is None or chosen == HOUSEHOLD and HOUSEHOLD not in allowed:  # said before that was known not to be open
        return (allowed[0], []) if len(allowed) == 1 else open_("filing_status")
    if chosen == JOINT and joint == "not_open":  # the law leaves them no joint return, or one of them does not want the choice
        return (allowed[0], []) if len(allowed) == 1 else open_("filing_status")
    # Single stays open to someone who could file as head of household, never the other way around.
    if chosen in allowed or (chosen == "single" and allowed == (HOUSEHOLD,)):
        return chosen, []
    return None, [_missing("facts_contradict", questions=["filing_status", joint_choice.CHOOSE if joint == "chosen" else "marital_status"])]


def _of_household(profile: Profile, name: str) -> Any:
    said = getattr(profile.household, name) if profile.household is not None else None
    return said.value if residency_profile.answered(said) else None


def _by_questionnaire(interview: Mapping[str, Any]) -> bool:
    """Whether the web questionnaire wrote this workspace. It asked for a home for a relative, or for a child, with a part of
    the test until 2026-12-25; from another program each of the two fields is the whole test, as its description says."""
    return any(name in interview for name in ("us_status", "no_dependents", "presence"))


def allowed_statuses(
    profile: Profile, year: int, joint: residence.JointReturn | None = None, abroad: bool = False, *,
    interview: Mapping[str, Any] | None = None, answers: Mapping[str, Any] | None = None, ask: people.Ask | None = None,
) -> tuple[str, ...] | str | None:
    """The filing statuses the facts leave, or the question that has to be answered before they leave any. ``joint``: on
    what terms a joint return is open to a couple (:func:`~taxfill_core.compute.residence.joint_return`). ``abroad``: not a
    resident all year: "You cannot file as head of household if you are a nonresident alien at any time during the tax year"
    (Pub. 519 (2025) p. 37). None: the people on the list decide it, and ``ask`` was asked what is open about them."""
    interview, answers = interview or {}, answers or {}
    ask = ask or _peek(answers)
    marital = _of_household(profile, "marital_status")
    if marital is None:
        return "marital_status"
    if marital == "widowed" and _of_household(profile, "spouse_death_year") is None:
        return "spouse_death_year"
    if residence.married_for_year(profile, year):
        if joint == "chosen":  # "you and your spouse must file a joint return": Instructions for Form 1040 (2025), p. 14
            return (JOINT,)
        separate = ("married_filing_separately",)
        if not abroad and _married_household(profile, interview, year, answers, _peek(answers)) is not False:
            separate = ("married_filing_separately", HOUSEHOLD)
        return separate if joint == "not_open" else ("married_filing_jointly", *separate)
    listed, told = _listed(profile), not _by_questionnaire(interview)
    seen: list[people.Person] | None = None

    def look() -> list[people.Person]:
        nonlocal seen
        if seen is None:
            seen = _look(listed, year, answers, ask)
        return seen

    # Pub 501 (2025): a surviving spouse for the two years after the year of death, with a dependent child at home.
    if marital == "widowed" and year - 2 <= _of_household(profile, "spouse_death_year") < year:
        kept = _of_household(profile, "maintained_home_for_dependent_child") if told else None
        if kept and listed and not any(
                people.may_be_child(answers.get(f"dependent_{i}.relation") or d.relationship) for i, d in enumerate(listed, 1)):
            kept = None  # the yes was about somebody else on the list
        if kept is None:
            kept = people.surviving_child(look(), ask)
        if kept is None:
            return None
        if kept:
            return ("qualifying_surviving_spouse",)
    if abroad:
        return ("single",)
    relative = _of_household(profile, "hoh_qualifying_person") if told else None
    if relative is None:
        relative = people.keeps_home_for(look(), ask)
    return None if relative is None else (HOUSEHOLD,) if relative else ("single",)


class _Read(dict):
    """Answers, and which of them were looked at."""

    def __init__(self, answers: Mapping[str, Any]):
        super().__init__(answers)
        self.read: dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        if (value := super().get(key, default)) is not None:
            self.read[key] = value
        return value


def status_rests_on(profile: Profile, interview: Mapping[str, Any], year: int, joint: residence.JointReturn | None,
                    abroad: bool, answers: Mapping[str, Any]) -> dict[str, list[str]]:
    """For every filing status that is not the one of these answers: the answers that keep it out, each of them alone. With
    another answer there the status would be open. Where no single answer does that, those after which something else would
    have to be asked first."""
    def allowed(said: Mapping[str, Any]) -> tuple[str, ...] | str | None:
        return allowed_statuses(profile, year, joint, abroad, interview=interview, answers=said)

    seen = _Read(answers)
    now = allowed(seen)
    if not isinstance(now, tuple):
        return {}
    married, marital = residence.married_for_year(profile, year), _of_household(profile, "marital_status")
    chosen, listed = _of_household(profile, "filing_status"), _has_dependents(profile)

    def others(value: Any) -> list[Any]:
        return [not value] if isinstance(value, bool) else [v for v in people.FIRST if v != value] if value in people.FIRST else []

    changed = {key: [allowed({**answers, key: other}) for other in others(value)] for key, value in seen.read.items()}
    out: dict[str, list[str]] = {}
    for status in get_args(FilingStatus):
        if status in now:
            out[status] = ["taxpayer.filing_status"] if chosen else []
        elif status.startswith("married_filing") != married and status != HOUSEHOLD:
            out[status] = ["taxpayer.marital_status"]
        elif status == "qualifying_surviving_spouse" and marital != "widowed":
            out[status] = ["taxpayer.marital_status"]
        elif status == "qualifying_surviving_spouse" and not year - 2 <= _of_household(profile, "spouse_death_year") < year:
            out[status] = ["taxpayer.spouse_death_year"]
        elif status in (HOUSEHOLD, "qualifying_surviving_spouse") and not listed:
            out[status] = [] if abroad else ["taxpayer.dependents"]
        else:
            sure = [key for key, found in changed.items() if any(isinstance(then, tuple) and status in then for then in found)]
            out[status] = sure or [key for key, found in changed.items() if any(not isinstance(then, tuple) for then in found)]
            if not out[status] and status in (HOUSEHOLD, "qualifying_surviving_spouse") and not abroad:
                out[status] = ["taxpayer.dependents"]  # who they are, when they were born, and their residency
    return out


def _peek(answers: Mapping[str, Any]) -> people.Ask:
    return lambda question, person="taxpayer": answers.get(f"{person}.{question}")


def people_on_list(profile: Profile, interview: Mapping[str, Any], year: int) -> list[people.Person]:
    """What the answers so far make of each person on the list, for the words of the questions about them."""
    answers, _ = _answers(profile, interview, year, [], set())
    joint = _of_household(profile, "filing_status") == "married_filing_jointly"
    filers = [born for who in ("taxpayer", *(("spouse",) if joint else ())) if (born := answers.get(f"{who}.birth_date"))]
    return [people.look(year, f"dependent_{i}", d, filers, _peek(answers), joint=joint, for_credit=True)
            for i, d in enumerate(_listed(profile), 1)]


def _look(listed: list[Dependent], year: int, answers: Mapping[str, Any], ask: people.Ask, *, separate: bool = False) -> list[people.Person]:
    born = answers.get("taxpayer.birth_date")
    return [people.look(year, f"dependent_{i}", d, [born] if born else [], ask, for_home=True, married=True, separate=separate)
            for i, d in enumerate(listed, 1)]


def _married_household(profile: Profile, interview: Mapping[str, Any], year: int, answers: Mapping[str, Any],
                       ask: people.Ask) -> bool | None:
    """Whether a married person is head of household: with a spouse who was a nonresident at any time in the year, for the
    same people as the unmarried; else after living apart for the last six months, for an own child. Instructions for Form
    1040 (2025), pp. 14-15. The status is never open to somebody whose spouse, a resident, died in the year."""
    listed = _listed(profile)
    if not listed:
        return False
    if SPOUSE_RESIDENT in answers:  # by the visa rows, by an earlier choice, or as it was answered
        resident = answers[SPOUSE_RESIDENT]
    elif (found := residence.spouse_residency(profile, interview, year)) is not None:
        resident = found == "resident"
    elif (resident := ask("resident_all_year", "spouse")) is None:
        return None
    if not resident:
        return people.keeps_home_for(_look(listed, year, answers, ask, separate=True), ask)
    if _of_household(profile, "marital_status") == "widowed" and _of_household(profile, "spouse_death_year") == year:
        return False
    relation = {"child", "stepchild", "foster_child", None}
    if not any((answers.get(f"dependent_{i}.relation") or d.relationship) in relation for i, d in enumerate(listed, 1)):
        return False
    apart = ask("apart_last_six_months", "taxpayer")
    if not apart:
        return apart
    return people.keeps_home_for(_look(listed, year, answers, ask, separate=True), ask, own_child=True)


def _has_dependents(profile: Profile) -> bool:
    return profile.household is not None and bool(profile.household.dependents)


def _dependents(profile: Profile, interview: Mapping[str, Any], problems: list[Problem]) -> list[Dependent]:
    if not _has_dependents(profile):
        # The questionnaire asks for the list once the marital status is known, and until then that question is the open one.
        if not interview.get("no_dependents") and _of_household(profile, "marital_status") is not None:
            known = "taxpayer.dependents" not in (interview.get("unknown") or [])
            problems.append(Problem(
                code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
                params={"question": "dependents", "person": "taxpayer"}))
        return []
    return _listed(profile)


def _listed(profile: Profile) -> list[Dependent]:
    return [Dependent(name=d.name, relationship=d.relationship, born=d.dob, has_ssn=d.has_ssn,
                      us_status=d.is_us_citizen_national_or_resident,
                      only_canada_or_mexico=d.only_resident_of_canada_or_mexico)
            for d in (profile.household.dependents if profile.household is not None else ())]
