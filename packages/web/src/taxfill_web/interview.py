"""The questionnaire of one return: read it, show it, change one answer.

Everything runs under the year's lock. The revision covers the profile and ``interview.json``, so an answer given on an
old page is refused rather than laid over someone else's.
"""
from __future__ import annotations

import contextlib
import copy
import functools
import json
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

from pydantic import ValidationError

from taxfill_core.checkup import return_sent
from taxfill_core.entered_documents import entered_boxes
from taxfill_core.intake import _deductions_payments_questions, intake_checklist
from taxfill_core.presence import PresenceError, PresenceNote, PresenceResult, count_presence, stays_onward
from taxfill_core.return_answers import follow_dependents
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError
from taxfill_web.conclusion import household_conclusion
from taxfill_web.errors import ApiError
from taxfill_web.questions import (
    ACTIVITIES,
    BY_KEY,
    LATER,
    OF_BOTH,
    QUESTIONS,
    STATED,
    STEPS,
    Extra,
    Facts,
    Person,
    Presence,
    Question,
    at,
    counted_years,
    dependent_notes,
    engine_id,
    following_year,
    form_years,
    fourth_year,
    married,
    may_file_jointly,
    period_notes,
    us_status,
    years_for,
)

PEOPLE: tuple[Person, ...] = ("taxpayer", "spouse")
# A change to one of these can contradict the trips or the counts, which is then refused.
_PRESENCE_QUESTIONS = ("first_entry", "presence", "ever_in_us")
# The engine asks these of the day totals alone. The conclusion also has the days themselves, and may need neither.
_SETTLED_BY_STAYS = {"residency.days_in_us.recount", "residency.first_day_present"}


# ── load ─────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def readable(ws: Workspace) -> Iterator[None]:
    """A write needs a readable meta.json, so a read says it too. What else cannot be read inside is said the same way."""
    try:
        ws._check_version()
        yield
    except WorkspaceVersionError:
        raise ApiError(409, "newer_schema") from None
    except (ValueError, AttributeError, RecursionError):  # not JSON, or not a profile: said without quoting it
        raise ApiError(409, "answers_damaged") from None


def load(ws: Workspace, today: date) -> tuple[Facts, str]:
    """The stored answers and their revision. The caller holds the lock."""
    with readable(ws):
        profile = ws.load_profile()
        facts = Facts(ws.year, today, {} if profile is None else profile, Extra.model_validate(ws.load_interview() or {}))
        facts.model()
        facts.papers = entered_boxes(ws)
        facts.sent = return_sent(ws)
    return facts, ws.answers_revision()


# ── days ─────────────────────────────────────────────────────────────────────
def _same(entry: dict[str, Any], written: dict[str, Any] | None) -> bool:
    """Whether a profile entry is the one written here. Another program may save it again with its empty fields."""
    return written is not None and entry["value"] == written["value"] and entry["provenance"]["kind"] == STATED["kind"]


def count_days(f: Facts, p: Person) -> tuple[PresenceResult | None, dict[str, dict[str, Any]]]:
    """One person's days, and what another program recorded about them. Raises :class:`PresenceError`.

    A year another program counted (from an I-94, say) keeps its count until the user types another one for it."""
    typed = f.extra.presence.get(p)
    written = typed.written if typed is not None else {}
    recorded = {
        name: {y: entry for y, entry in (f.get(*at(p, "residency_facts", name)) or {}).items()
               if entry is not None and not _same(entry, written.get(name, {}).get(y))}
        for name in ("days_in_us", "first_day_present")
    }
    if typed is not None:
        recorded["days_in_us"] = {y: a for y, a in recorded["days_in_us"].items()
                                  if y not in typed.day_counts or typed.day_counts[y] == a["value"]}
        if typed.first_day is not None:
            recorded["first_day_present"].pop(str(f.year), None)
    if typed is None and not recorded["days_in_us"]:
        return None, recorded
    counted = counted_years(f, p)
    stated = {int(y): n for y, n in typed.day_counts.items()} if typed is not None else {}
    stated |= {int(y): a["value"] for y, a in recorded["days_in_us"].items()}
    stated = {y: n for y, n in stated.items() if y in counted}
    if f.extra.ever_in_us.get(p) is False:
        stated = {y: stated.get(y, 0) for y in counted}
    return count_presence(
        f.value(*at(p, "immigration", "first_us_entry")), typed.trips if typed is not None else (), tax_year=f.year,
        today=f.today, no_trips=typed.no_trips if typed is not None else False, stated=stated, years=counted,
    ), recorded


def days_onward(f: Facts, p: Person) -> list[tuple[date, date]]:
    typed = f.extra.presence.get(p)
    return stays_onward(
        f.value(*at(p, "immigration", "first_us_entry")), typed.trips if typed is not None else (), tax_year=f.year, today=f.today,
        no_trips=typed.no_trips if typed is not None else False)


def write_days(f: Facts, p: Person) -> None:
    """Bring the profile's day counts in line with the trips. Raises :class:`PresenceError` and changes nothing."""
    typed = f.extra.presence.get(p)
    if typed is None:
        return
    result, recorded = count_days(f, p)
    assert result is not None
    record = result.to_record()
    first, days = record["first_day_present"], record["days_in_us"]
    year = str(f.year)
    if typed.first_day is not None and year not in first and days.get(year, {}).get("value") and (
            days[year]["value"] <= (date(f.year, 12, 31) - date.fromisoformat(typed.first_day)).days + 1):
        first[year] = {"value": typed.first_day, "provenance": dict(STATED)}
    for name, new in record.items():
        path = at(p, "residency_facts", name)
        kept = recorded[name]
        mine = {y: a for y, a in new.items() if y not in kept}
        f.put(path, {**kept, **mine} or None)
        typed.written[name] = mine


def _refresh(f: Facts, changed: Question | None = None) -> dict[Person, list[PresenceNote]]:
    """Recount both people. A contradiction is refused when the answer just given made it; otherwise it was there before
    (another program changed a fact), so it is shown and the profile keeps what it has."""
    problems: dict[Person, list[PresenceNote]] = {}
    for p in PEOPLE:
        try:
            write_days(f, p)
        except PresenceError as exc:
            if changed is not None and changed.person == p and changed.id in _PRESENCE_QUESTIONS:
                raise ApiError(422, exc.problems[0].code, **exc.problems[0].params) from None
            problems[p] = exc.problems
    return problems


# ── "I don't know" about rows ────────────────────────────────────────────────
def _rows_at(f: Facts, q: Question) -> tuple[str, ...] | None:
    return {"visa_periods": at(q.person, "immigration", "visa_timeline"), "dependents": ("household", "dependents"),
            "state_periods": ("state_footprint", str(f.year))}.get(q.id)


def _set_aside(f: Facts, q: Question) -> None:
    """Keep the rows typed so far. They leave the profile, where every program would go on reading them."""
    path, typed = _rows_at(f, q), f.extra.presence.get(q.person)
    rows = f.get(*path) if path is not None else None
    if q.id == "presence" and typed is not None and typed.answered():
        rows = typed.model_dump(mode="json", include={"trips", "no_trips", "day_counts"})
    if rows:
        f.extra.set_aside[q.key] = copy.deepcopy(rows)


def _bring_back(f: Facts, q: Question) -> bool:
    rows = f.extra.set_aside.pop(q.key, None)
    path = _rows_at(f, q)
    if not rows or q.read(f, q.person) is not None:
        return False
    if path is not None:
        f.put(path, rows)
        return True
    try:
        kept = Presence.model_validate(rows)
    except ValidationError:
        return False
    typed = f.extra.presence.setdefault(q.person, Presence())
    typed.trips, typed.no_trips, typed.day_counts = kept.trips, kept.no_trips, kept.day_counts
    return True


# ── change ───────────────────────────────────────────────────────────────────
def _equal(a: Any, b: Any) -> bool:
    """As JSON, where ``1`` is not ``true``."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _children(profile: dict[str, Any]) -> list[tuple[str | None, Any]]:
    """Who is where in the list of dependents. The calculator's answers name them by place ("dependent_1")."""
    return [(row.get("name"), row.get("dob")) for row in (profile.get("household") or {}).get("dependents") or ()]


def answer(ws: Workspace, today: date, *, question: str, person: str, state: str, value: Any, revision: str) -> dict[str, Any]:
    """Store one answer and return the questionnaire after it. The caller holds the lock."""
    f, now = load(ws, today)
    if revision != now:
        raise ApiError(409, "changed_elsewhere")
    q = BY_KEY.get(f"{person}.{question}")
    if q is None:
        raise ApiError(422, "question_not_available")
    before = copy.deepcopy(f.profile)
    _refresh(f)
    if q not in _prepare(f)[1]:
        raise ApiError(422, "question_not_available")
    if state == "answered" and value is None:
        raise ApiError(422, "invalid_request", fields=["body.value"])
    same = state == "answered" and _equal(value, q.read(f, q.person))  # then nothing is restated
    if q.fixed(f, q.person) and not same:
        raise ApiError(422, "answered_elsewhere")
    restored = state == "clear" and q.key in f.extra.unknown and _bring_back(f, q)
    if state == "unknown":
        _set_aside(f, q)
    elif state == "answered":
        f.extra.set_aside.pop(q.key, None)
    if restored:
        pass
    elif state == "unknown" and q.words:
        q.write(f, q.person, "unknown")
    elif not same:
        q.write(f, q.person, value if state == "answered" else None)
    f.extra.unknown = [k for k in f.extra.unknown if k != q.key]
    if state == "unknown" and not q.words:
        f.extra.unknown.append(q.key)
    # Rows brought back can contradict what was answered meanwhile: then they are shown with the problem, not refused.
    problems = _refresh(f, None if restored else q)
    try:
        f.model()
    except ValidationError:  # the schema refuses what this module let through: say where, never what
        raise ApiError(422, "invalid_request", fields=["body.value"]) from None
    extra = f.extra.model_dump(mode="json")
    if (listed := _children(f.profile)) != (listed_before := _children(before)):
        extra = follow_dependents(extra, listed_before, listed)
    try:
        saved = ws.save_answers(
            profile=f.profile if f.profile != before else None, interview=extra,
            expected_revision=now, now=datetime.now().astimezone().isoformat())
    except WorkspaceConflictError:
        raise ApiError(409, "changed_elsewhere") from None
    return _show(f, saved, problems)


# ── show ─────────────────────────────────────────────────────────────────────
def interview(ws: Workspace, today: date) -> dict[str, Any]:
    """The questionnaire as it stands. The caller holds the lock. Days are recounted up to today and not saved."""
    f, revision = load(ws, today)
    return _show(f, revision, _refresh(f))


def _computed(f: Facts, p: Person) -> dict[int, dict[str, Any]]:
    """The rows of the day table, by year. Also keeps the stays the trips give, for the conclusion."""
    f.stays.pop(p, None)
    f.onward.pop(p, None)
    try:
        result, recorded = count_days(f, p)
    except PresenceError:
        result, recorded = None, {"days_in_us": f.get(*at(p, "residency_facts", "days_in_us")) or {}}
    if result is not None and result.stays:
        f.stays[p] = result.stays
        f.onward[p] = days_onward(f, p)
    typed = f.extra.presence.get(p)
    out: dict[int, dict[str, Any]] = {}
    for year in counted_years(f, p):
        seen = result.years.get(year) if result is not None else None
        other = recorded["days_in_us"].get(str(year))
        row = {"days": None, "first_day": None, "source": None, "from_trips": None, "through": None}
        if seen is not None and (typed is not None or other is not None):
            row = seen.model_dump(mode="json")
        if other is not None:
            row |= {"days": other["value"], "source": "recorded"}
        first = f.value(*at(p, "residency_facts", "first_day_present", str(year)))
        out[year] = row | ({"first_day": first} if first is not None else {})
    return out


@functools.lru_cache(maxsize=8)
def _asked(profile_json: str, year: int) -> tuple[frozenset[str], frozenset[str]]:
    """The engine's open questions, and the deductions-and-payments ones the documents raise, answered or not (the same
    questions on a profile without the answers). Kept, because intake_checklist reads the year's knowledge file each
    time and a change needs the list before and after it; the list before is the one last shown."""
    profile = Profile.model_validate_json(profile_json)
    checklist = intake_checklist(profile, tax_year=year)
    raised: list[Any] = []
    _deductions_payments_questions(profile.model_copy(update={"deductions_and_payments": {}}), raised, year)
    return frozenset(engine_id(q.id) for q in checklist.next_questions), frozenset(q.id for q in raised)


def _prepare(f: Facts) -> tuple[dict[str, Any], list[Question]]:
    """The conclusion, and the questions that matter on these facts."""
    profile = f.model()
    asked, relevant = _asked(profile.model_dump_json(), f.year)
    f.asked, f.relevant = set(asked), set(relevant)
    f.computed = {p: _computed(f, p) for p in PEOPLE if p == "taxpayer" or married(f)}
    conclusion, people = household_conclusion(f, profile)
    f.joint_choice = (conclusion["joint"] or {}).get("state") in ("open", "in_force")
    if people["taxpayer"].definitive and f.stays.get("taxpayer"):
        f.asked -= _SETTLED_BY_STAYS
    f.open = {p: c.open for p, c in people.items()}
    f.wants_first_day = {
        p for p, c in people.items()
        if any(m["question"] == "first_day_present" for m in c.missing)
        or f.computed[p][f.year]["first_day"] is None and c.result is not None
        and ("residency.first_day_present" in c.open or c.result.classification == "dual_status_candidate")
    }
    return conclusion, [q for q in QUESTIONS if q.show(f, q.person)]


def _show(f: Facts, revision: str, problems: dict[Person, list[PresenceNote]]) -> dict[str, Any]:
    conclusion, listed = _prepare(f)
    missing = [*conclusion["missing"], *((conclusion["spouse"] or {}).get("missing", []))]
    wanted = {f"{m['person']}.{m['question']}" for m in missing}
    questions = [_question(f, q, wanted, problems) for q in listed]
    return {
        "revision": revision,
        "year": f.year,
        "steps": _steps(f, questions),
        "questions": questions,
        "conclusion": conclusion,
        "handled_later": list(dict.fromkeys(LATER[i][0] for i in LATER if i in f.asked)),
    }


def _question(
    f: Facts, q: Question, wanted: set[str], problems: dict[Person, list[PresenceNote]],
) -> dict[str, Any]:
    p = q.person
    value, fixed = q.read(f, p), q.fixed(f, p)
    if q.words and isinstance(value, str) and value.strip().lower() == "unknown":
        state, value = "unknown", None
    elif value is not None or fixed:
        state = "answered"
    else:
        state = "unknown" if q.key in f.extra.unknown else "open"
    out: dict[str, Any] = {
        "id": q.id, "person": p, "step": q.step, "control": q.control, "state": state, "value": value,
        "needed": state != "unknown" and (
            q.key in wanted or (not q.settled(f, p) and any(i in f.asked for i in q.engine))),
    }
    if fixed:
        out["fixed"] = True
    if q.options:
        out["options"] = list(q.options)
    if q.limits is not None:
        out["min"], out["max"] = q.limits(f)
    if q.control == "visa_periods":
        out["activities"] = ACTIVITIES
        out["notes"] = period_notes(value or [], f.value(*at(p, "immigration", "first_us_entry")))
    if q.control == "dependents":
        out["notes"] = dependent_notes(f)
    if q.id in OF_BOTH and may_file_jointly(f):
        out["variant"] = "couple"
    if q.control == "filed_forms":
        out["years"] = form_years(f)
    if q.control == "presence":
        _presence(f, p, out, problems.get(p, []))
    return out


def _presence(f: Facts, p: Person, out: dict[str, Any], problems: list[PresenceNote]) -> None:
    years = years_for(f, p)
    later, fourth = following_year(f), fourth_year(f, p)
    if fourth is not None and (f.computed[p][fourth]["days"] is not None
                               or f"residency.days_in_us.{fourth}" in f.open.get(p, ())):
        years = sorted({*years, fourth}, reverse=True)
    out["years"] = years
    out["optional_years"] = [later] if later is not None else []
    out["computed"] = {str(y): row for y, row in f.computed[p].items()}
    try:
        result, recorded = count_days(f, p)
    except PresenceError as exc:
        result, recorded, problems = None, {}, exc.problems
    notes = [n.model_dump() for n in problems]
    if result is not None:
        mine = {str(y) for y in years} - set(recorded["days_in_us"])
        # An unknown first day is worth a word only where the conclusion waits for it.
        notes += [n.model_dump() for n in result.notes if ("year" not in n.params or str(n.params["year"]) in mine)
                  and (n.code != "first_day_unknown" or p in f.wants_first_day and n.params["year"] == f.year)]
        notes += [{"code": "recorded_elsewhere", "params": {"year": int(y)}}
                  for y in recorded["days_in_us"] if int(y) in years]
    out["notes"] = notes


def _steps(f: Facts, questions: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Where each step stands. A step whose questions do not apply is left out, once that is known."""
    out = []
    for step in STEPS:
        mine = [q for q in questions if q["step"] == step]
        if not mine and us_status(f, "taxpayer") is not None:
            continue
        # The documents themselves are entered on their own page and count here.
        waiting = any(q["needed"] for q in mine) or (step == "documents" and "income_documents.inventory" in f.asked)
        begun = any(q["state"] != "open" for q in mine) or (step == "documents" and bool(f.get("income_documents")))
        out.append({"id": step, "state": "todo" if not begun else "started" if waiting else "done"})
    return out


__all__ = ["PEOPLE", "Presence", "answer", "count_days", "interview", "load", "write_days"]
