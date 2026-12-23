"""From a workspace to :class:`ReturnFacts`, or to everything that is still open.

Nothing is assumed: a row that says a document exists needs the entered document, an answer in words needs its dollars,
and "I don't know" is reported as that."""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from taxfill_core import residency_profile
from taxfill_core.compute import residence
from taxfill_core.compute.engine import YEARS, all_questions, check_facts
from taxfill_core.compute.models import Dependent, FactDocument, FactsResult, Problem, ReturnFacts
from taxfill_core.compute.questions import ABOUT_DOCUMENTS, SAME_PAPER, read_answer
from taxfill_core.extract import DOC_SPECS
from taxfill_core.entered_documents import EnteredDocumentError, list_documents
# Private in core: which free-text rows record an answer, and who counts as married for the year.
from taxfill_core.intake import _married_for_year, _mentions_1095a, _mentions_dependent_care, _mentions_foreign_account
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace

__all__ = ["allowed_statuses", "facts_from_workspace"]

# Rows of the document inventory that are really a yes or no: "missing" is yes, "not_applicable" is no.
_MARKERS = {
    "marketplace_insurance": _mentions_1095a,
    "foreign_accounts": _mentions_foreign_account,
    "child_care": _mentions_dependent_care,
}
_WORDS = ("itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
          "hsa_coverage", "ira_basis", "employer_stock_sales", "dividend_boxes")
_IRA_HSA = ("traditional_ira", "roth_ira", "hsa")


def _missing(code: str, **params: Any) -> Problem:
    return Problem(code=code, params=params, kind="missing")


def _out(code: str, **params: Any) -> Problem:
    return Problem(code=code, params=params, kind="out_of_scope")


def facts_from_workspace(ws: Workspace, *, today: date | None = None) -> FactsResult:
    """Read one return under the workspace lock. ``today`` is for tests. A profile or questionnaire file that cannot be
    read raises, as its own loaders do."""
    today = today or date.today()
    year = ws.year
    if year not in YEARS:
        return FactsResult(problems=[_out("year_not_covered", year=year)])
    if today <= date(year, 12, 31):
        return FactsResult(problems=[_out("year_not_over", year=year)])
    problems: list[Problem] = []
    damaged = False
    with ws.locked():
        profile = Profile.model_validate(ws.load_profile() or {})
        interview: Mapping[str, Any] = ws.load_interview() or {}
        try:
            entered = list_documents(ws)
            files = {f"documents/entered/{d.id}.json" for d in entered}
        except EnteredDocumentError as exc:
            entered, damaged = [], True
            problems += [_missing(p.code, **p.params) for p in exc.problems]
    documents = [FactDocument(id=d.id, kind=d.kind, owner=d.owner, payer=d.payer, boxes=d.boxes) for d in entered]
    answers, unknown = _answers(profile, interview, year, problems, {d.id for d in documents})
    if not damaged:
        problems += _inventory(profile, files) + _employers(profile, documents, year)
    residency, open_, notes = residence.settle(profile, interview, year, today)
    problems += open_
    joint = residence.joint_return(
        residency, residence.spouse_residency(profile, interview, year), answers.get("taxpayer.first_year_choice"))
    status, more = _filing_status(profile, interview, year, joint)
    problems += more
    dependents = _dependents(profile, interview, problems)
    if residency is None or open_ or status is None or damaged:  # without every document no scope can be judged
        return FactsResult(problems=_unique(problems))
    facts = ReturnFacts(
        year=year, form="1040-NR" if residency.status == "nonresident" else "1040", filing_status=status,
        residency=residency, documents=documents, dependents=dependents, answers=answers, unknown=unknown, notes=notes)
    scope, inside = check_facts(facts)
    problems = _unique([*problems, *inside])
    return FactsResult(facts=None if problems else facts, problems=problems, scope_id=scope.id)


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
        return named if len(named) == (2 if id_ == SAME_PAPER else 1) else []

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


def _inventory(profile: Profile, entered: set[str]) -> list[Problem]:
    """Documents the profile names and nobody typed in."""
    out = []
    for row in profile.income_documents:
        if row.status == "not_applicable" or row.file in entered or any(m(row.kind) for m in _MARKERS.values()):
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
    if any(re.search(rf"(?<![0-9a-z]){re.escape(k.casefold())}(?![0-9a-z-])", said) for k in DOC_SPECS):
        return False
    return _FORM_NAME.search(said) is not None


def _employers(profile: Profile, documents: list[FactDocument], year: int) -> list[Problem]:
    """More jobs on record for the year than Forms W-2: one of them is missing."""
    jobs = {" ".join(e.employer.casefold().split()) for e in profile.employment.get(year, ())}
    forms = sum(d.kind == "W-2" for d in documents)
    return [_missing("document_missing", document_kind="W-2", owner="taxpayer")] if len(jobs) > forms else []


def _filing_status(
    profile: Profile, interview: Mapping[str, Any], year: int, joint: residence.JointReturn | None,
) -> tuple[str | None, list[Problem]]:
    """The filing status where the facts leave one, or the one the person confirmed. A choice between two is theirs."""
    unknown = interview.get("unknown") or []

    def ask(question: str) -> tuple[None, list[Problem]]:
        known = f"taxpayer.{question}" not in unknown
        return None, [Problem(code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
                              params={"question": question, "person": "taxpayer"})]

    allowed = allowed_statuses(profile, year, joint)
    if isinstance(allowed, str):
        return ask(allowed)
    chosen = _of_household(profile, "filing_status")
    if chosen is None:
        return (allowed[0], []) if len(allowed) == 1 else ask("filing_status")
    # Single stays open to someone who could file as head of household, never the other way around.
    if chosen in allowed or (chosen == "single" and allowed == ("head_of_household",)):
        return chosen, []
    return None, [_missing("facts_contradict", questions=["filing_status", "marital_status"])]


def _of_household(profile: Profile, name: str) -> Any:
    said = getattr(profile.household, name) if profile.household is not None else None
    return said.value if residency_profile.answered(said) else None


def allowed_statuses(profile: Profile, year: int, joint: residence.JointReturn | None = None) -> tuple[str, ...] | str:
    """The filing statuses the facts leave, or the question that has to be answered before they leave any. ``joint``: on
    what terms a joint return is open to a couple (:func:`~taxfill_core.compute.residence.joint_return`)."""
    marital = _of_household(profile, "marital_status")
    if marital is None:
        return "marital_status"
    if marital == "widowed" and _of_household(profile, "spouse_death_year") is None:
        return "spouse_death_year"
    if _married_for_year(profile, year):
        separate = ("married_filing_separately", "head_of_household")
        return separate if joint == "not_open" else ("married_filing_jointly", *separate)
    # Pub 501 (2025): a surviving spouse for the two years after the year of death, with a dependent child at home.
    surviving = marital == "widowed" and year - 2 <= _of_household(profile, "spouse_death_year") < year
    if surviving and _of_household(profile, "maintained_home_for_dependent_child") is None:
        return "home_for_child"
    if surviving and _of_household(profile, "maintained_home_for_dependent_child"):
        return ("qualifying_surviving_spouse",)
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
