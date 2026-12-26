"""From a workspace to :class:`ReturnFacts`, or to everything that is still open.

Nothing is assumed: a row that says a document exists needs the entered document, an answer in words needs its dollars,
and "I don't know" is reported as that."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from datetime import date
from typing import Any

from taxfill_core import residency_profile
from taxfill_core.benefit_status import benefit_answer, benefit_view
from taxfill_core.compute import paystubs, residence, shared
from taxfill_core.compute.engine import YEARS, all_questions, checked, law, money
from taxfill_core.compute.lines import printed
from taxfill_core.compute.models import Dependent, FactDocument, FactsResult, Note, Problem, ReturnFacts
from taxfill_core.compute.questions import ABOUT_DOCUMENTS, ABOUT_PAIRS, is_none, read_answer
from taxfill_core.compute.resident_treaty import treaty_state
from taxfill_core.compute.years import ESTIMATE_YEARS, RETURN_YEARS
from taxfill_core.extract import DOC_SPECS
from taxfill_core.entered_documents import EnteredDocumentError, list_documents
# Private in core: which free-text rows record an answer, and who counts as married for the year.
from taxfill_core.intake import _married_for_year, _mentions_1095a, _mentions_dependent_care, _mentions_foreign_account
from taxfill_core.presence import counted_to
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace

__all__ = ["allowed_statuses", "facts_from_workspace", "likely_lines", "without_choice"]

CHOICE = "taxpayer.first_year_choice"

# Rows of the document inventory that are really a yes or no: "missing" is yes, "not_applicable" is no.
_MARKERS = {
    "marketplace_insurance": _mentions_1095a,
    "foreign_accounts": _mentions_foreign_account,
    "child_care": _mentions_dependent_care,
}
_WORDS = ("itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
          "hsa_coverage", "ira_basis", "employer_stock_sales", "dividend_boxes")
_IRA_HSA = ("traditional_ira", "roth_ira", "hsa")
# Where a box, or a ticked item, usually brings an amount on Form 1040 or a schedule. _NONRESIDENT_TOO: the lines of these
# that a nonresident's interest, dividends and sales do not reach, so they have the same use on Form 1040-NR.
_USUALLY_ON = {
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
    ws: Workspace, *, today: date | None = None, sent: tuple[str, date | None] | None = None,
) -> FactsResult:
    """Read one return under the workspace lock. ``today`` is for tests. ``sent``: the main form ("1040" or "1040-NR") of a
    return that was sent already, and the day. A profile or questionnaire file that cannot be read raises, as its own
    loaders do."""
    today = today or date.today()
    year = ws.year
    if year not in YEARS:
        return FactsResult(problems=[_out("year_not_covered", year=year)])
    running = today <= date(year, 12, 31)
    if running and year not in ESTIMATE_YEARS:
        return FactsResult(problems=[_out("year_not_over", year=year)])
    problems: list[Problem] = []
    notes = [Note(code="year_not_over_yet", params={"until": f"{year}-12-31"})] if running else []
    damaged = False
    with ws.locked():
        profile = Profile.model_validate(ws.load_profile() or {})
        interview: Mapping[str, Any] = ws.load_interview() or {}
        try:
            documents = _entered(ws)
        except EnteredDocumentError as exc:
            documents, damaged = [], True
            problems += [_missing(p.code, **p.params) for p in exc.problems]
    files = {f"documents/entered/{d.id}.json" for d in documents}
    answers, unknown = _answers(profile, interview, year, problems, {d.id for d in documents})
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
    choice = residence.choice_sent(residency, answers.get(CHOICE), *(sent or (None, None)))
    joint = residence.joint_return(
        residency, residence.spouse_residency(profile, interview, year), residence.choice_left(answers.get(CHOICE), choice))
    status, more = _filing_status(profile, interview, year, joint, residency is not None and residency.status != "resident")
    problems += more
    dependents = _dependents(profile, interview, problems)
    if status is not None and printed("f1040", "credits_held_back", year):  # the forms from 2026 on
        answers |= _on_the_filing_day(profile, status, year, today)
        unknown = [k for k in unknown if k not in answers]
    if (residency is not None and residency.status == "resident" and status in ("married_filing_separately", "head_of_household")
            and residence.spouse_residency(profile, interview, year) in ("dual_status", "nonresident")
            and not residence.choice_continues(profile, interview, year, residency)):
        answers["spouse.resident_all_year"] = False  # a joint return is asked about it, and a choice made for one still holds
    if status == "married_filing_jointly" and residence.spouse_residency(profile, interview, year) == "resident":
        answers.setdefault("spouse.resident_all_year", True)
    if residency is None or open_ or status is None or damaged:  # without every document no scope can be judged
        return FactsResult(problems=_unique(problems), first_year_choice=choice)
    facts = ReturnFacts(
        year=year, form="1040-NR" if residency.status == "nonresident" else "1040", filing_status=status,
        residency=residency, documents=documents, dependents=dependents, answers=answers, unknown=unknown, notes=notes)
    if choice not in (None, "made"):
        facts = without_choice(facts, choice)
    scope, inside = checked(facts)
    if choice == "made" and any(p.code == "first_year_choice_not_available" for p in inside.problems):
        choice = "not_open"  # by the days of the year itself, which only that scope counts
        facts = without_choice(facts, choice)
        scope, inside = checked(facts)
    problems = _unique([*problems, *(paystubs.on_the_paystub(p, documents) for p in inside.problems)])
    return FactsResult(facts=None if problems else facts, problems=problems, scope_id=scope.id,
                       # What the questionnaire settles is not asked again; an answer given to the question itself stays.
                       offered=[key for key in inside.offered if key not in answers or key in (interview.get("return_answers") or {})],
                       first_year_choice=choice)


def _entered(ws: Workspace) -> list[FactDocument]:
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
            documents = _entered(ws)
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
        if deleted(person, id_):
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
        if (interview.get("us_status") or {}).get("spouse") == "citizen":
            out["spouse.resident_all_year"] = True
    if profile.household is not None and residency_profile.answered(profile.household.marital_status):
        out["taxpayer.married_at_year_end"] = _married_for_year(profile, year)
    unknown = [k for k in dict.fromkeys(unknown) if k not in out]
    return out, unknown


def _on_the_filing_day(profile: Profile, status: str, year: int, today: date) -> dict[str, bool]:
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


def _filing_status(
    profile: Profile, interview: Mapping[str, Any], year: int, joint: residence.JointReturn | None, abroad: bool,
) -> tuple[str | None, list[Problem]]:
    """The filing status where the facts leave one, or the one the person confirmed. A choice between two is theirs."""
    unknown = interview.get("unknown") or []

    def ask(question: str) -> tuple[None, list[Problem]]:
        known = f"taxpayer.{question}" not in unknown
        return None, [Problem(code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
                              params={"question": question, "person": "taxpayer"})]

    allowed = allowed_statuses(profile, year, joint, abroad)
    if isinstance(allowed, str):
        return ask(allowed)
    chosen = _of_household(profile, "filing_status")
    if chosen is None or abroad and chosen == "head_of_household":  # said before that was known not to be open
        return (allowed[0], []) if len(allowed) == 1 else ask("filing_status")
    # Single stays open to someone who could file as head of household, never the other way around.
    if chosen in allowed or (chosen == "single" and allowed == ("head_of_household",)):
        return chosen, []
    return None, [_missing("facts_contradict", questions=["filing_status", "marital_status"])]


def _of_household(profile: Profile, name: str) -> Any:
    said = getattr(profile.household, name) if profile.household is not None else None
    return said.value if residency_profile.answered(said) else None


def allowed_statuses(profile: Profile, year: int, joint: residence.JointReturn | None = None,
                     abroad: bool = False) -> tuple[str, ...] | str:
    """The filing statuses the facts leave, or the question that has to be answered before they leave any. ``joint``: on
    what terms a joint return is open to a couple (:func:`~taxfill_core.compute.residence.joint_return`). ``abroad``: not a
    resident all year: "You cannot file as head of household if you are a nonresident alien at any time during the tax year"
    (Pub. 519 (2025) p. 37)."""
    marital = _of_household(profile, "marital_status")
    if marital is None:
        return "marital_status"
    if marital == "widowed" and _of_household(profile, "spouse_death_year") is None:
        return "spouse_death_year"
    if _married_for_year(profile, year):
        separate = ("married_filing_separately",) if abroad else ("married_filing_separately", "head_of_household")
        return separate if joint == "not_open" else ("married_filing_jointly", *separate)
    # Pub 501 (2025): a surviving spouse for the two years after the year of death, with a dependent child at home.
    surviving = marital == "widowed" and year - 2 <= _of_household(profile, "spouse_death_year") < year
    if surviving and _of_household(profile, "maintained_home_for_dependent_child") is None:
        return "home_for_child"
    if surviving and _of_household(profile, "maintained_home_for_dependent_child"):
        return ("qualifying_surviving_spouse",)
    if abroad:
        return ("single",)
    relative = _of_household(profile, "hoh_qualifying_person")
    if relative is None and (marital == "unmarried" or _has_dependents(profile)):
        return "home_for_relative"
    return ("head_of_household",) if relative else ("single",)


def _has_dependents(profile: Profile) -> bool:
    return profile.household is not None and bool(profile.household.dependents)


def _dependents(profile: Profile, interview: Mapping[str, Any], problems: list[Problem]) -> list[Dependent]:
    if not _has_dependents(profile):
        if not interview.get("no_dependents"):
            known = "taxpayer.dependents" not in (interview.get("unknown") or [])
            problems.append(Problem(
                code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
                params={"question": "dependents", "person": "taxpayer"}))
        return []
    return [Dependent(name=d.name, relationship=d.relationship, born=d.dob, has_ssn=d.has_ssn,
                      us_status=d.is_us_citizen_national_or_resident) for d in profile.household.dependents]
