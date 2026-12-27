"""The questionnaire: which questions there are, which of the engine's questions each one answers, and how an answer is
read from the profile and written to it.

The profile is the record, so another program's answers show up here. What the profile has no field for goes into
``interview.json`` (:class:`Extra`). A write changes only the fields it asks about: every other fact keeps its value and
its provenance. No tax rule is decided here; which question is open comes from ``intake_checklist``.

Refusals are :class:`ApiError` with field paths or a stable code, never the value.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import TypedDict

# Private in core, imported so that these rules exist once: what looks like a tax ID, which free-text document kinds
# record an answer, and which category a visa status belongs to.
from taxfill_core.compute.joint_choice import Sent
from taxfill_core.entered_documents import _plain, looks_like_tax_id
from taxfill_core.intake import (
    _mentions_1095a,
    _mentions_dependent_care,
    _mentions_foreign_account,
    _mentions_w2,
)
from taxfill_core.presence import presence_years
from taxfill_core.schemas.profile import Profile
from taxfill_web.countries import COUNTRIES, code_of
from taxfill_web.errors import ApiError

Person = Literal["taxpayer", "spouse"]
STEPS = ("status", "presence", "household", "states", "documents", "earlier")
STATED = {"kind": "user_stated"}
_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TEXT_MAX = 500
_ROWS_MAX = 200
_EARLIEST = date(1920, 1, 1)


def _iso_day(text: str) -> str:
    date.fromisoformat(text)
    return text


_Year = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
_Day = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(_iso_day)]


class _Entry(TypedDict, total=False):
    value: int | str
    provenance: dict[str, Any]


class Presence(BaseModel):
    """One person's trips and counts as typed, and what they last wrote to the profile (``written``): an entry there
    that differs was recorded by another program and is never replaced by trips."""

    model_config = ConfigDict(extra="allow")
    trips: list[dict[str, Any]] = Field(default_factory=list)
    no_trips: bool = False
    day_counts: dict[_Year, int] = Field(default_factory=dict)
    first_day: _Day | None = None
    written: dict[Literal["days_in_us", "first_day_present"], dict[_Year, _Entry]] = Field(default_factory=dict)

    def answered(self) -> bool:
        return bool(self.trips or self.no_trips or self.day_counts)


class Extra(BaseModel):
    """``interview.json``: answers without a field in the profile. A key a later version adds is kept."""

    model_config = ConfigDict(extra="allow")
    unknown: list[str] = Field(default_factory=list, description="'taxpayer.first_entry': answered 'I don't know'.")
    us_status: dict[str, str] = Field(default_factory=dict, description="Citizen or green card; the profile says only 'one of them'.")
    green_card_since: dict[str, _Day] = Field(default_factory=dict, description="The spouse's; the profile has only the taxpayer's.")
    ever_in_us: dict[str, bool] = Field(default_factory=dict)
    presence: dict[str, Presence] = Field(default_factory=dict)
    forms_unknown: list[int] = Field(default_factory=list)
    filed_years: list[int] | None = Field(default=None, description="The list last written to the profile.")
    no_dependents: bool = False
    other_filers: bool = False
    set_aside: dict[str, Any] = Field(
        default_factory=dict, description="Rows as stored when their question was answered 'I don't know'. No program reads them.")


@dataclass
class Facts:
    """One return's answers while they are read or changed. ``profile`` is the stored JSON, changed in place."""

    year: int
    today: date
    profile: dict[str, Any]
    extra: Extra
    asked: set[str] = field(default_factory=set)       # the engine's open questions, indexes removed
    relevant: set[str] = field(default_factory=set)    # deductions-and-payments questions the documents raise
    open: dict[str, set[str]] = field(default_factory=dict)   # person: classify's open questions
    wants_first_day: set[str] = field(default_factory=set)
    computed: dict[str, dict[int, dict[str, Any]]] = field(default_factory=dict)
    stays: dict[str, list[tuple[date, date]]] = field(default_factory=dict)  # person: the time in the US, up to today
    onward: dict[str, list[tuple[date, date]]] = field(default_factory=dict)  # and on to the end of the next year
    papers: dict[str, tuple[str, dict[str, Any]]] = field(default_factory=dict)  # file: kind and boxes, as entered
    sent: Sent | None = None  # the return of the year that was sent, in a checkup
    joint_choice: bool = False  # a joint return by choice is open to the couple, or an earlier choice is in force

    def model(self) -> Profile:
        return Profile.model_validate(self.profile)

    def get(self, *path: str) -> Any:
        node: Any = self.profile
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        return node

    def value(self, *path: str) -> Any:
        found = self.get(*path)
        return found.get("value") if isinstance(found, dict) else None

    def put(self, path: Sequence[str], value: Any) -> None:
        """Set one key. None removes it, and the empty objects that leaves behind."""
        nodes = [self.profile]
        for key in path[:-1]:
            child = nodes[-1].get(key)
            if not isinstance(child, dict):
                if value is None:
                    return
                child = nodes[-1][key] = {}
            nodes.append(child)
        if value is not None:
            nodes[-1][path[-1]] = value
            return
        nodes[-1].pop(path[-1], None)
        for node, key in zip(reversed(nodes[:-1]), reversed(path[:-1])):
            if node[key]:
                break
            del node[key]

    def state(self, path: Sequence[str], value: Any) -> None:
        """Set one leaf answer. The same value keeps its provenance."""
        if value is None:
            self.put(path, None)
        elif self.value(*path) != value:
            self.put(path, {"value": value, "provenance": dict(STATED)})


def at(person: Person, section: str, *rest: str) -> tuple[str, ...]:
    """Where one person's section is in the profile. The spouse's identity fields are on the spouse itself."""
    if person == "taxpayer":
        return section, *rest
    return ("household", "spouse", *(() if section == "identity" else (section,)), *rest)


# ── refusals and typed input ─────────────────────────────────────────────────
def invalid(*path: object) -> ApiError:
    """The place of the refused value in what was sent, never the value."""
    return ApiError(422, "invalid_request", fields=[".".join(map(str, ("body", "value", *path)))])


def _read_date(value: Any, *path: object, low: date = _EARLIEST, high: date = date(2100, 12, 31)) -> str:
    if not isinstance(value, str) or not _ISO.fullmatch(value):
        raise invalid(*path)
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise invalid(*path) from None
    if not low <= day <= high:
        raise invalid(*path)
    return value


def _read_text(value: Any, *path: object) -> str:
    text = _plain(value) if isinstance(value, str) else ""
    if not text or len(text) > _TEXT_MAX or not text.isprintable():
        raise invalid(*path)
    if looks_like_tax_id(text):
        raise ApiError(422, "looks_like_tax_id", field=".".join(map(str, ("body", "value", *path))))
    return text


def _read_bool(value: Any, *path: object) -> bool:
    if not isinstance(value, bool):
        raise invalid(*path)
    return value


def _read_row(row: Any, known: set[str], *path: object) -> dict[str, Any]:
    if not isinstance(row, dict) or not set(row) <= known:
        raise invalid(*path)
    return row


def _read_rows(value: Any, known: set[str], *path: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > _ROWS_MAX:
        raise invalid(*path)
    return [_read_row(row, known, *path, i) for i, row in enumerate(value)]


def _merge_rows(
    stored: Sequence[dict[str, Any]], new: Sequence[dict[str, Any]], key: Sequence[str],
) -> list[dict[str, Any]]:
    """The new rows as stored ones. A row that says the same keeps everything it had; one with the same ``key`` takes
    only what changed; the rest are the user's own. ``new`` holds profile fields without provenance."""
    left = list(stored)

    def same(row: dict[str, Any], want: dict[str, Any], fields: Sequence[str]) -> bool:
        return all(row.get(f) == want.get(f) for f in fields)

    out: list[dict[str, Any] | None] = [None] * len(new)
    for fields in (None, key):
        for i, want in enumerate(new):
            if out[i] is not None:
                continue
            found = next((row for row in left if same(row, want, fields or list(want))), None)
            if found is None:
                continue
            left.remove(found)
            changed = {k: v for k, v in want.items() if found.get(k) != v}
            out[i] = {**found, **changed, "provenance": dict(STATED)} if changed else found
    return [row if row is not None else {**{k: v for k, v in want.items() if v is not None}, "provenance": dict(STATED)}
            for row, want in zip(out, new)]


# ── status ───────────────────────────────────────────────────────────────────
STATUSES = (
    "F-1", "F-2", "J-1", "J-2", "M-1", "M-2", "Q-1", "H-1B", "H-4", "L-1", "L-2", "O-1", "TN", "E-2", "E-3", "B-1/B-2",
    "VWP", "A-1", "A-2", "A-3", "G-1", "G-2", "G-3", "G-4", "G-5", "other",
)
# J and Q programs decide which exempt-individual rule applies, and the engine reads the program out of the status text
# ("J-1 research scholar"). A J-2 follows the J-1 holder's program (Pub 519 ch. 1, Exempt individual: immediate family).
_PROGRAMS: dict[tuple[str, str], tuple[str, str | None]] = {
    ("J-1", "student"): ("J-1 student", "student"),
    ("J-1", "student_intern"): ("J-1 student intern", "student"),
    **{("J-1", code): (f"J-1 {text}", None) for code, text in (
        ("research_scholar", "research scholar"), ("short_term_scholar", "short-term scholar"),
        ("professor", "professor"), ("teacher", "teacher"), ("trainee", "trainee"), ("intern", "intern"),
        ("specialist", "specialist"), ("physician", "physician"), ("au_pair", "au pair"),
        ("camp_counselor", "camp counselor"), ("summer_work_travel", "summer work travel"))},
    ("J-2", "dependent_of_student"): ("J-2 dependent of a J-1 student", "dependent"),
    ("J-2", "dependent_of_scholar"): ("J-2 dependent of a J-1 scholar", "dependent"),
    ("Q-1", "trainee"): ("Q-1 trainee", None),
    ("other", ""): ("Other", None),
}
_SHOWN = {stored: codes for codes, stored in _PROGRAMS.items()}
ACTIVITIES: dict[str, list[str]] = {
    "F-1": ["student", "opt", "stem_opt", "cap_gap"],
    "M-1": ["student", "opt"],
    **{s: [a for (status, a) in _PROGRAMS if status == s] for s in ("J-1", "J-2", "Q-1")},
}


def _shown_period(row: Mapping[str, Any]) -> dict[str, Any]:
    status, activity = _SHOWN.get((row.get("status", ""), row.get("sub_status")), (row.get("status"), row.get("sub_status")))
    return {"status": status, "activity": activity or None, "start": row.get("start"), "end": row.get("end")}


def _read_periods(f: Facts, p: Person) -> Any:
    rows = f.get(*at(p, "immigration", "visa_timeline"))
    return [_shown_period(r) for r in rows] if rows else None


def _write_periods(f: Facts, p: Person, value: Any) -> None:
    path = at(p, "immigration", "visa_timeline")
    if value is None:
        return f.put(path, None)
    stored = f.get(*path) or []
    shown = [_shown_period(r) for r in stored]
    rows = _read_rows(value, {"status", "activity", "start", "end"})
    if not rows:
        raise invalid()
    new = []
    for i, row in enumerate(rows):
        status, activity = row.get("status"), row.get("activity")
        if status not in STATUSES and status not in [s["status"] for s in shown]:
            raise invalid(i, "status")
        if activity is not None and activity not in ACTIVITIES.get(status, ()) and (status, activity) not in [
            (s["status"], s["activity"]) for s in shown
        ]:
            raise invalid(i, "activity")
        start = _read_date(row.get("start"), i, "start")
        end = None if row.get("end") is None else _read_date(row["end"], i, "end", low=date.fromisoformat(start))
        text, sub = _PROGRAMS.get((status, activity or ""), (status, activity))
        new.append({"status": text, "sub_status": sub, "start": start, "end": end})
    order = sorted(range(len(new)), key=lambda i: new[i]["start"])
    for a, b in zip(order, order[1:]):
        if new[a]["end"] is None:
            raise ApiError(422, "open_period_not_last", period=a, other=b)
        if new[b]["start"] <= new[a]["end"]:
            raise ApiError(422, "periods_overlap", period=a, other=b)
    f.put(path, _merge_rows(stored, new, ("status", "start")))


def period_notes(rows: Sequence[Mapping[str, Any]], first_entry: str | None = None) -> list[dict[str, Any]]:
    """What another program's timeline, or a gap in this one, leaves to look at. ISO dates sort as text."""
    order = sorted(range(len(rows)), key=lambda i: rows[i]["start"])
    notes: list[dict[str, Any]] = []
    if order and first_entry is not None and first_entry < rows[order[0]]["start"]:
        notes.append({"code": "starts_after_first_entry", "params": {
            "period": order[0], "here_from": first_entry, "visa_from": rows[order[0]]["start"]}})
    for a, b in zip(order, order[1:]):
        end, start = rows[a]["end"], rows[b]["start"]
        if end is None:
            notes.append({"code": "open_period_not_last", "params": {"period": a, "other": b}})
        elif start <= end:
            notes.append({"code": "periods_overlap", "params": {"period": a, "other": b}})
        elif (gap := (date.fromisoformat(start) - date.fromisoformat(end)).days - 1) > 0:
            notes.append({"code": "gap_between_periods", "params": {"period": a, "other": b, "days": gap}})
    return notes


US_STATUSES = ("citizen", "green_card", "neither")


def us_status(f: Facts, p: Person) -> str | None:
    """``citizen_or_green_card`` when the profile says it is one of the two and nothing says which."""
    us, chosen = f.value(*at(p, "identity", "us_person")), f.extra.us_status.get(p)
    if us is None:
        return None
    if us is False:
        # The spouse's green card can start after the year: the profile has no date for it (see _write_card).
        return "green_card" if p == "spouse" and chosen == "green_card" and p in f.extra.green_card_since else "neither"
    if chosen in ("citizen", "green_card"):
        return chosen
    return "green_card" if p == "taxpayer" and f.value("identity", "lpr_start") else "citizen_or_green_card"


def _write_us_status(f: Facts, p: Person, value: Any) -> None:
    if value is not None and value not in US_STATUSES:
        raise invalid()
    if value is None:
        f.extra.us_status.pop(p, None)
    else:
        f.extra.us_status[p] = value
    f.state(at(p, "identity", "us_person"), None if value is None else value != "neither")
    if p == "spouse" and value == "green_card":
        _spouse_card(f)


def _spouse_card(f: Facts) -> None:
    """The profile says only whether the spouse is a U.S. person, with no start date. For a return, one whose card
    starts after its year is not."""
    since = f.extra.green_card_since.get("spouse")
    f.state(at("spouse", "identity", "us_person"), since is None or since <= f"{f.year}-12-31")


def green_card_since(f: Facts, p: Person) -> str | None:
    return f.value("identity", "lpr_start") if p == "taxpayer" else f.extra.green_card_since.get(p)


def _write_card(f: Facts, p: Person, value: Any) -> None:
    if value is not None:
        value = _read_date(value, high=f.today)
    if p == "taxpayer":
        return f.state(("identity", "lpr_start"), value)
    f.extra.green_card_since.pop(p, None)
    if value is not None:
        f.extra.green_card_since[p] = value
    if f.extra.us_status.get(p) == "green_card":
        _spouse_card(f)


def _read_country(f: Facts, p: Person) -> Any:
    name = f.value(*at(p, "identity", "citizenship_country"))
    return code_of(name) if name else None


def _write_country(f: Facts, p: Person, value: Any) -> None:
    if value is not None and (not isinstance(value, str) or value not in COUNTRIES):
        raise invalid()
    if value is None or value != _read_country(f, p):
        f.state(at(p, "identity", "citizenship_country"), None if value is None else COUNTRIES[value])


def _write_ever(f: Facts, p: Person, value: Any) -> None:
    if value is None:
        f.extra.ever_in_us.pop(p, None)
    else:
        f.extra.ever_in_us[p] = _read_bool(value)
        f.extra.presence.setdefault(p, Presence())


# ── presence (the counting is in interview.count_days) ───────────────────────
def years_for(f: Facts, p: Person) -> list[int]:
    return presence_years(f.year, f.get(*at(p, "immigration", "visa_timeline")) or ())


def following_year(f: Facts) -> int | None:
    """The year after the tax year, once it has begun: only the First-Year Choice reads it."""
    return f.year + 1 if date(f.year + 1, 1, 1) <= f.today else None


def fourth_year(f: Facts, p: Person) -> int | None:
    """The third year before the tax year, when a visa period touches it. It is no part of this year's test, but it is
    part of last year's, and being a resident last year decides when residency starts."""
    year = f.year - 3
    touched = any(r["start"][:4] <= str(year) and (r.get("end") is None or r["end"][:4] >= str(year))
                  for r in f.get(*at(p, "immigration", "visa_timeline")) or ())
    return year if touched and year not in years_for(f, p) else None


def counted_years(f: Facts, p: Person) -> list[int]:
    """Every year whose days are counted, whether or not one is asked about."""
    return [y for y in (*years_for(f, p), fourth_year(f, p), following_year(f)) if y is not None]


def _counted_years(f: Facts, p: Person) -> set[str]:
    return {str(y) for y in counted_years(f, p)}


def _write_first_entry(f: Facts, p: Person, value: Any) -> None:
    if value is not None:
        value = _read_date(value, high=f.today)
        f.extra.presence.setdefault(p, Presence())
    f.state(at(p, "immigration", "first_us_entry"), value)


def _read_presence(f: Facts, p: Person) -> Any:
    typed = f.extra.presence.get(p)
    settled = all(f.computed.get(p, {}).get(y, {}).get("days") is not None for y in years_for(f, p))
    if not settled and (typed is None or not typed.answered()):
        return None
    typed = typed or Presence()
    years = _counted_years(f, p)
    return {"trips": typed.trips, "no_trips": typed.no_trips,
            "day_counts": {y: n for y, n in typed.day_counts.items() if y in years}}


def _write_presence(f: Facts, p: Person, value: Any) -> None:
    typed = f.extra.presence.setdefault(p, Presence())
    if value is None:
        typed.trips, typed.no_trips, typed.day_counts = [], False, {}
        return
    value = _read_row(value, {"trips", "no_trips", "day_counts"})
    trips = _read_rows(value.get("trips", []), {"left", "returned"}, "trips")
    no_trips = _read_bool(value.get("no_trips", False), "no_trips")
    counts, years = value.get("day_counts", {}), _counted_years(f, p)
    if not isinstance(counts, dict) or not set(counts) <= years:
        raise invalid("day_counts")
    for year in years:
        if year in counts and (type(counts[year]) is not int or not 0 <= counts[year] <= 366):
            raise invalid("day_counts", year)
    if not (trips or no_trips or counts):
        raise invalid()
    # A count for a year that is not asked about now (a visa period was removed) waits until it is again.
    typed.day_counts = {**{y: n for y, n in typed.day_counts.items() if y not in years}, **counts}
    typed.trips = [{"left": r.get("left"), "returned": r.get("returned")} for r in trips]
    typed.no_trips = no_trips


def _write_first_day(f: Facts, p: Person, value: Any) -> None:
    typed = f.extra.presence.setdefault(p, Presence())
    year = str(f.year)
    if value is None:
        typed.first_day = None
        return f.put(at(p, "residency_facts", "first_day_present", year), None)
    typed.first_day = _read_date(value, low=date(f.year, 1, 1), high=min(f.today, date(f.year, 12, 31)))
    days = f.value(*at(p, "residency_facts", "days_in_us", year))
    if days is not None and not 1 <= days <= (date(f.year, 12, 31) - date.fromisoformat(value)).days + 1:
        raise ApiError(422, "first_day_does_not_fit", year=f.year)
    f.state(at(p, "residency_facts", "first_day_present", year), value)


# ── household ────────────────────────────────────────────────────────────────
US_OF_DEPENDENT = ("us", "canada_mexico", "no")
RELATIONSHIPS = ("child", "stepchild", "foster_child", "grandchild", "sibling", "parent", "grandparent", "other_relative",
                 "other")


def married(f: Facts) -> bool:
    return f.value("household", "marital_status") == "married"


def _died_in_year(f: Facts) -> bool:
    return f.value("household", "marital_status") == "widowed" and (f.value("household", "spouse_death_year") or 0) >= f.year


def _spouse_age(f: Facts, p: Person) -> bool:
    """The spouse's birth date decides something on a joint return, also of the year the spouse died in, and on one that a
    couple can choose; and on a return without the spouse when the spouse had no income: the calculator's own question, answered
    on another page."""
    if not (married(f) or _died_in_year(f)):
        return False
    told = (f.extra.model_extra or {}).get("return_answers") or {}
    return (f.value("household", "filing_status") == "married_filing_jointly" or f.joint_choice
            or told.get("taxpayer.spouse_no_income_not_filing") is True or bool(f.value(*at(p, "identity", "dob"))))


def _shown_dependent(row: Mapping[str, Any]) -> dict[str, Any]:
    us, only = row.get("is_us_citizen_national_or_resident"), row.get("only_resident_of_canada_or_mexico")
    # Yes without the second fact is an answer to the question as it was: both in one. It is open again.
    return {"name": row.get("name"), "relationship": row.get("relationship"), "born": row.get("dob"),
            "has_ssn": row.get("has_ssn"),
            "us_status": "no" if us is False else None if us is None or only is None else "canada_mexico" if only else "us"}


def dependent_notes(f: Facts) -> list[dict[str, Any]]:
    """The rows whose yes about citizenship or residency is from when the question held two in one."""
    return [{"code": "us_status_split", "params": {"row": i}} for i, row in enumerate(f.get("household", "dependents") or [])
            if row.get("is_us_citizen_national_or_resident") and row.get("only_resident_of_canada_or_mexico") is None]


def _read_dependents(f: Facts, p: Person) -> Any:
    rows = f.get("household", "dependents")
    return [_shown_dependent(r) for r in rows] if rows else [] if f.extra.no_dependents else None


def _write_dependents(f: Facts, p: Person, value: Any) -> None:
    f.extra.no_dependents = value == []
    if value is None or value == []:
        return f.put(("household", "dependents"), None)
    stored = f.get("household", "dependents") or []
    new = []
    for i, row in enumerate(_read_rows(value, {"name", "relationship", "born", "has_ssn", "us_status"})):
        relationship, us = row.get("relationship"), row.get("us_status")
        if relationship is not None and relationship not in (*RELATIONSHIPS, *(r.get("relationship") for r in stored)):
            raise invalid(i, "relationship")
        if us not in (None, *US_OF_DEPENDENT):
            raise invalid(i, "us_status")
        name = _read_text(row.get("name"), i, "name")
        # The answer from when both were one question is kept as it is until the question is answered again.
        before = us is None and any(r.get("name") == name and _shown_dependent(r)["us_status"] is None
                                    and r.get("is_us_citizen_national_or_resident") for r in stored)
        new.append({
            "name": name, "relationship": relationship,
            "dob": None if row.get("born") is None else _read_date(row["born"], i, "born", high=f.today),
            "has_ssn": None if row.get("has_ssn") is None else _read_bool(row["has_ssn"], i, "has_ssn"),
            "is_us_citizen_national_or_resident": True if before else None if us is None else us != "no",
            "only_resident_of_canada_or_mexico": None if us in (None, "no") else us == "canada_mexico",
        })
    f.put(("household", "dependents"), _merge_rows(stored, new, ("name",)))


def _read_others(f: Facts, p: Person) -> Any:
    if f.get("household", "other_taxpayers") or f.extra.other_filers:
        return True
    return False if f.value("household", "no_other_taxpayers") is True else None


def _write_others(f: Facts, p: Person, value: Any) -> None:
    """The profile records "nobody" or the people themselves. That somebody does, without who, is kept here."""
    f.extra.other_filers = value is not None and _read_bool(value)
    f.state(("household", "no_other_taxpayers"), True if value is False else None)


# ── states ───────────────────────────────────────────────────────────────────
STATES = tuple(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA "
    "RI SC SD TN TX UT VT VA WA WV WI WY PR GU VI AS MP ABROAD".split()
)
_LIVED, _WORKED = ("state", "start", "end"), ("state", "start", "end", "remote", "employer_state")


def _read_states(f: Facts, p: Person) -> Any:
    entry = f.get("state_footprint", str(f.year))
    if not entry:
        return None
    return {"lived": [{k: r.get(k) for k in _LIVED} for r in entry.get("lived") or ()],
            "worked": [{k: r.get(k) for k in _WORKED} for r in entry.get("worked") or ()],
            "no_us_home": entry.get("no_us_residence") is True, "no_us_work": entry.get("no_us_work") is True}


def _write_states(f: Facts, p: Person, value: Any) -> None:
    path = ("state_footprint", str(f.year))
    if value is None:
        return f.put(path, None)
    value = _read_row(value, {"lived", "worked", "no_us_home", "no_us_work"})
    entry = dict(f.get(*path) or {})
    for name, known, none, flag in (("lived", _LIVED, "no_us_home", "no_us_residence"),
                                    ("worked", _WORKED, "no_us_work", "no_us_work")):
        stored = entry.get(name) or []
        states = (*STATES, *(r.get("state") for r in stored))
        new = []
        for i, row in enumerate(_read_rows(value.get(name, []), set(known), name)):
            if row.get("state") not in states:
                raise invalid(name, i, "state")
            start = _read_date(row.get("start"), name, i, "start", high=date(f.year, 12, 31))
            low = max(date.fromisoformat(start), date(f.year, 1, 1))  # the period has to touch the tax year
            read = {"state": row["state"], "start": start,
                    "end": None if row.get("end") is None else _read_date(row["end"], name, i, "end", low=low)}
            if row.get("remote") is not None:
                read["remote"] = _read_bool(row["remote"], name, i, "remote")
            elif "remote" in row:
                read["remote"] = None
            # Left out means not asked by this page, so a stored one stays.
            if "employer_state" in row:
                if row["employer_state"] not in (None, *STATES, *(r.get("employer_state") for r in stored)):
                    raise invalid(name, i, "employer_state")
                read["employer_state"] = row["employer_state"]
            new.append(read)
        nothing = None if none not in value else _read_bool(value[none], none)
        if new and nothing:
            raise invalid(none)
        entry[name] = _merge_rows(stored, new, ("state", "start"))
        if new or nothing is False:
            entry.pop(flag, None)
        elif nothing:
            entry[flag] = True
        if not entry[name]:
            entry.pop(name)
    if not entry:
        raise invalid()
    f.put(path, entry)


# ── documents, deductions and payments ───────────────────────────────────────
# intake records these three answers as rows of the document inventory: "missing" is yes, "not_applicable" is no.
MARKERS: dict[str, tuple[str, Callable[[str], bool]]] = {
    "marketplace_insurance": ("1095-A", _mentions_1095a),
    "foreign_accounts": ("foreign account statement", _mentions_foreign_account),
    "child_care": ("dependent care provider statement", _mentions_dependent_care),
}
PAYMENTS = ("itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
            "hsa_coverage")


def _marker(name: str) -> tuple[Callable, Callable, Callable]:
    kind, mentions = MARKERS[name]

    def rows(f: Facts) -> list[dict[str, Any]]:
        return [r for r in f.get("income_documents") or () if mentions(r["kind"])]

    def ours(row: dict[str, Any]) -> bool:
        return row["kind"] == kind and row["status"] != "have" and not row.get("file")

    def read(f: Facts, p: Person) -> Any:
        return any(r["status"] != "not_applicable" for r in rows(f)) if rows(f) else None

    def fixed(f: Facts, p: Person) -> bool:
        return not all(map(ours, rows(f)))

    def write(f: Facts, p: Person, value: Any) -> None:
        if value is not None and _read_bool(value) == read(f, p):
            return
        kept = [r for r in f.get("income_documents") or () if not mentions(r["kind"])]
        if value is not None:
            kept.append({"kind": kind, "status": "missing" if value else "not_applicable", "provenance": dict(STATED)})
        f.put(("income_documents",), kept or None)

    return read, write, fixed


def _payment(name: str) -> tuple[Callable, Callable]:
    def path(f: Facts) -> tuple[str, ...]:
        return "deductions_and_payments", str(f.year), name

    def read(f: Facts, p: Person) -> Any:
        return f.value(*path(f))

    def write(f: Facts, p: Person, value: Any) -> None:
        f.state(path(f), None if value is None else _read_text(value))

    return read, write


def _on_paper(f: Facts, mentions: Callable[[str], bool]) -> list[dict[str, Any]] | None:
    """The boxes of every document of a kind, or None when one of them is not typed in here."""
    rows = [r for r in f.get("income_documents") or () if mentions(r["kind"]) and r["status"] != "not_applicable"]
    if not rows or any(r.get("file") not in f.papers for r in rows):
        return None
    return [f.papers[r["file"]][1] for r in rows]


# Asked once and for both spouses on a joint return: on file, the words name the spouse too.
OF_BOTH = frozenset({"foreign_accounts", "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied"})


def may_file_jointly(f: Facts) -> bool:
    return f.value("household", "marital_status") == "married" or _died_in_year(f)


def _paper_says(f: Facts, name: str) -> bool:
    """Whether the entered documents already answer this question. The form asks for every box as printed, so for these
    two an empty box is one the paper leaves empty. Code W stops the calculation, whatever the months and the plan are."""
    return name in ("w2_box14", "hsa_coverage") and _on_paper(f, _mentions_w2) is not None


# ── earlier years ────────────────────────────────────────────────────────────
FORMS = ("1040", "1040-NR", "dual_status", "1040_with_6013_election", "not_filed")


def form_years(f: Facts) -> list[int]:
    return [f.year - 1, f.year - 2, f.year - 3]


def _read_forms(f: Facts, p: Person) -> Any:
    found = {}
    for year in form_years(f):
        form = f.value("prior_filings", "return_forms", str(year))
        if form is not None:
            found[str(year)] = form
        elif year in f.extra.forms_unknown:
            found[str(year)] = "unknown"
    return found or None


def _write_forms(f: Facts, p: Person, value: Any) -> None:
    years = form_years(f)
    if value is None:
        value = {}
    elif not isinstance(value, dict) or not value or not set(value) <= {str(y) for y in years}:
        raise invalid()
    for year in years:
        if value.get(str(year), "unknown") not in (*FORMS, "unknown"):
            raise invalid(year)
    for year in years:
        form = value.get(str(year))
        f.state(("prior_filings", "return_forms", str(year)), None if form == "unknown" else form)
    f.extra.forms_unknown = [y for y in years if value.get(str(y)) == "unknown"]
    # The engine's filing history is a list of years. It is written only when these answers settle it, and a list
    # another program recorded stays.
    known = [value.get(str(y)) for y in years]
    settled = None if None in known or "unknown" in known else sorted(
        y for y, form in zip(years, known) if form != "not_filed")
    recorded = f.value("prior_filings", "filed_years")
    if recorded is None or recorded == f.extra.filed_years:
        f.state(("prior_filings", "filed_years"), settled)
        f.extra.filed_years = settled


# ── the list ─────────────────────────────────────────────────────────────────
def _always(f: Facts, p: Person) -> bool:
    return True


@dataclass(frozen=True)
class Question:
    """``engine``: the ids of intake.py this answers, for the taxpayer and for the spouse. ``fixed``: the stored answer
    belongs to a document or cannot be shown, so it is not changed here. ``settled``: the answer is complete and lives in
    ``interview.json``, where the engine does not see it and goes on asking."""

    id: str
    person: Person
    step: str
    control: str
    read: Callable[[Facts, Person], Any]
    write: Callable[[Facts, Person, Any], None]
    engine: tuple[str, ...] = ()
    show: Callable[[Facts, Person], bool] = _always
    options: tuple[str, ...] = ()
    limits: Callable[[Facts], tuple[Any, Any]] | None = None
    fixed: Callable[[Facts, Person], bool] = lambda f, p: False
    settled: Callable[[Facts, Person], bool] = lambda f, p: False
    words: bool = False  # the profile keeps "unknown" as the answer itself

    @property
    def key(self) -> str:
        return f"{self.person}.{self.id}"


def _leaf(*path: str, read: Callable[..., Any]) -> tuple[Callable, Callable]:
    """A plain answer of one section."""
    def get(f: Facts, p: Person) -> Any:
        return f.value(*at(p, *path))

    def put(f: Facts, p: Person, value: Any) -> None:
        f.state(at(p, *path), None if value is None else read(f, value))

    return get, put


def _one_of(options: Sequence[str]) -> Callable[[Facts, Any], Any]:
    def read(f: Facts, value: Any) -> Any:
        if not isinstance(value, str) or value not in options:
            raise invalid()
        return value

    return read


def _death_year(f: Facts, value: Any) -> int:
    if type(value) is not int or not f.year - 100 <= value <= f.today.year:
        raise invalid()
    return value


def _flag(f: Facts, value: Any) -> bool:
    return _read_bool(value)


def _words(f: Facts, value: Any) -> str:
    return _read_text(value)


def _marital(*wanted: str) -> Callable[[Facts, Person], bool]:
    return lambda f, p: f.value("household", "marital_status") in wanted


def _of_couple(show: Callable[[Facts, Person], bool]) -> Callable[[Facts, Person], bool]:
    return lambda f, p: (p == "taxpayer" or married(f)) and show(f, p)


def _visa_path(f: Facts, p: Person) -> bool:
    """Someone whose residency the engine reads from visa periods and days: not a U.S. person in the year, a green card
    that starts inside it, or a recorded visa history."""
    us, since = us_status(f, p), green_card_since(f, p)
    if us is None or f.extra.ever_in_us.get(p) is False:
        return False
    in_or_after = us != "neither" and since is not None and since > f"{f.year}-01-01"
    return us == "neither" or in_or_after or bool(f.get(*at(p, "immigration", "visa_timeline")))


def _card(f: Facts, p: Person) -> bool:
    us = us_status(f, p)
    return us not in (None, "neither") and (
        us == "green_card" or green_card_since(f, p) is not None or "identity.lpr_start" in f.asked
        or "immigration.lpr_start" in f.open.get(p, ()))


def _first_day(f: Facts, p: Person) -> bool:
    typed = f.extra.presence.get(p)
    return _visa_path(f, p) and (p in f.wants_first_day or (typed is not None and typed.first_day is not None))


def _country_is_odd(f: Facts, p: Person) -> bool:
    name = f.value(*at(p, "identity", "citizenship_country"))
    return bool(name) and code_of(name) is None


def _past(f: Facts) -> tuple[Any, Any]:
    return _EARLIEST.isoformat(), f.today.isoformat()


def _person(p: Person) -> list[Question]:
    def ids(own: str, spouse: str) -> tuple[str, ...]:
        return (own,) if p == "taxpayer" else (spouse,)

    out = [
        Question("us_status", p, "status", "choice", us_status, _write_us_status,
                 ids("identity.us_person", "household.spouse.us_person"), _of_couple(_always), US_STATUSES),
        Question("green_card_since", p, "status", "date", green_card_since, _write_card,
                 ("identity.lpr_start",) if p == "taxpayer" else (), _of_couple(_card), limits=_past),
        Question("visa_periods", p, "status", "visa_periods", _read_periods, _write_periods,
                 ids("immigration.visa_timeline", "household.spouse.visa_timeline"), _of_couple(_visa_path), STATUSES,
                 limits=lambda f: (_EARLIEST.isoformat(), "2100-12-31")),
        Question("first_entry", p, "presence", "date", lambda f, q: f.value(*at(q, "immigration", "first_us_entry")),
                 _write_first_entry, ("immigration.first_us_entry",) if p == "taxpayer" else (), _of_couple(_visa_path),
                 limits=_past),
        Question("presence", p, "presence", "presence", _read_presence, _write_presence,
                 ("residency.days_in_us", "residency.days_in_us.recount") if p == "taxpayer"
                 else ("household.spouse.days_in_us",), _of_couple(_visa_path)),
        Question("first_day_present", p, "presence", "date",
                 lambda f, q: f.value(*at(q, "residency_facts", "first_day_present", str(f.year))), _write_first_day,
                 ("residency.first_day_present",) if p == "taxpayer" else (), _of_couple(_first_day),
                 limits=lambda f: (f"{f.year}-01-01", min(f.today, date(f.year, 12, 31)).isoformat())),
    ]
    if p == "spouse":
        # intake asks to "say so" when a spouse never held a U.S. status, and has no field for it.
        out.insert(2, Question("ever_in_us", p, "status", "yes_no", lambda f, q: f.extra.ever_in_us.get(q), _write_ever,
                               (), _of_couple(lambda f, q: us_status(f, q) == "neither")))
    else:
        # A treaty can also matter to someone whose green card began after years on a visa.
        out.insert(2, Question("citizenship", p, "status", "country", _read_country, _write_country, (), lambda f, q: (
            us_status(f, q) == "neither" or us_status(f, q) == "green_card" and _visa_path(f, q)), fixed=_country_is_odd))
    return out


def _yes(id_: str, step: str, field_: str, engine: str, show: Callable) -> Question:
    return Question(id_, "taxpayer", step, "yes_no", *_leaf("household", field_, read=_flag), (engine,), show)


def _build() -> tuple[Question, ...]:
    own: Person = "taxpayer"
    asked_yes = _yes("lived_apart", "household", "spouses_lived_apart_all_year", "household.spouses_lived_apart_all_year",
                     lambda f, p: married(f) and ("household.spouses_lived_apart_all_year" in f.asked
                                                  or f.value("household", "spouses_lived_apart_all_year") is not None))
    markers = {}
    for name in MARKERS:
        read, write, fixed = _marker(name)
        markers[name] = lambda engine, step, show=_always, n=name, r=read, w=write, x=fixed: Question(
            n, own, step, "yes_no", r, w, (engine,), show, fixed=x)
    birthday = _leaf("identity", "dob", read=lambda f, v: _read_date(v, high=f.today))
    marital = ("married", "unmarried", "widowed")
    return (
        *_person(own),
        Question("name", own, "household", "text", *_leaf("identity", "name", read=_words), ("identity.name",)),
        Question("birth_date", own, "household", "date", *birthday, ("identity.dob",), limits=_past),
        Question("marital_status", own, "household", "choice", *_leaf("household", "marital_status", read=_one_of(marital)),
                 ("household.marital_status",), options=marital),
        Question("name", "spouse", "household", "text", *_leaf("identity", "name", read=_words), ("household.spouse.name",),
                 _of_couple(_always)),
        *_person("spouse"),
        Question("birth_date", "spouse", "household", "date", *birthday, (), _spouse_age, limits=_past),
        asked_yes,
        Question("spouse_death_year", own, "household", "integer", *_leaf("household", "spouse_death_year", read=_death_year),
                 ("household.spouse_death_year",), _marital("widowed"), limits=lambda f: (f.year - 100, f.today.year)),
        Question("dependents", own, "household", "dependents", _read_dependents, _write_dependents,
                 ("household.dependents", "household.dependents[].dob", "household.dependents[].has_ssn"),
                 _marital(*marital), RELATIONSHIPS,
                 settled=lambda f, p: f.extra.no_dependents and not f.get("household", "dependents")),
        markers["child_care"]("household.dependent_care", "household", lambda f, p: bool(f.get("household", "dependents"))),
        Question("other_filers", own, "household", "yes_no", _read_others, _write_others, ("household.other_taxpayers",),
                 _marital("unmarried"), fixed=lambda f, p: bool(f.get("household", "other_taxpayers")),
                 settled=lambda f, p: f.extra.other_filers),
        Question("state_periods", own, "states", "state_periods", _read_states, _write_states,
                 ("state_footprint.lived_worked", "state_footprint.remote_employer_state"), options=STATES),
        markers["marketplace_insurance"]("income_documents.marketplace_coverage", "documents"),
        markers["foreign_accounts"]("income_documents.foreign_accounts", "documents"),
        *(Question(name, own, "documents", "text", *_payment(name), (f"deductions_and_payments.{name}",),
                   lambda f, p, n=name: f"deductions_and_payments.{n}" in f.relevant and not _paper_says(f, n)
                   and not (n == "extension" and f.today.year <= f.year),  # nobody can ask for more time before the year is over
                   ("none",), words=True)
          for name in PAYMENTS),
        Question("filed_forms", own, "earlier", "filed_forms", _read_forms, _write_forms,
                 ("prior_filings.return_form", "prior_filings.history"), options=(*FORMS, "unknown"),
                 settled=lambda f, p: len(_read_forms(f, p) or ()) == len(form_years(f))),
    )


QUESTIONS = _build()
BY_KEY = {q.key: q for q in QUESTIONS}

# ── engine questions this version does not ask ───────────────────────────────
# id: (code for the page, why not here). test_web_interview.py walks intake.py and fails on an id that is in neither.
LATER: dict[str, tuple[str, str]] = {
    "identity.tax_id": ("tax_id", "asked when a form is filled, so it is on disk no earlier than needed"),
    "household.spouse.tax_id": ("tax_id", "the same, for the spouse"),
    "identity.mailing_address": ("address", "asked when a form is filled"),
    "residency.home_country_address": ("address", "asked when a Form 1040-NR is filled; it settles no residency"),
    "banking.account": ("bank_account", "asked with the refund, and optional"),
    "household.filing_status": ("filing_status", "a choice with dollar consequences: asked beside the figures of each"),
    "household.section_6013_election": ("section_6013_election", "an election: described, never asked for in P2"),
    "household.spouse.section_6013_election": ("section_6013_election", "the same choice, asked by intake elsewhere"),
    "income_documents.interest_character": ("bank_interest", "asked with the interest lines of the calculation"),
    "income_documents.interest_period": ("bank_interest", "the same, for a dual-status year"),
    "retirement.deferral_split": ("retirement_savings", "a planning-year election: belongs to the 2026 estimate"),
    "prior_filings.safe_harbor_figures": ("last_year_figures", "a planning-year input: belongs to the 2026 estimate"),
}
# Shown elsewhere than as a question: the documents page, or the conclusion itself.
SHOWN_ELSEWHERE: dict[str, str] = {
    "household.hoh_qualifying_person": "the calculator asks each part of the test, of whom it can concern",
    "household.maintained_home_for_dependent_child": "the same",
    **{f"household.dependents[].{part}": "the same" for part in (
        "relationship", "is_us_citizen_national_or_resident", "lived_with_you", "placed_by_agency", "full_time_student",
        "permanently_disabled", "supports_self", "joint_return", "lived_all_year", "income_under_limit", "paid_most_support",
        "multiple_support", "can_be_claimed", "released_to_other_parent", "who_comes_first")},
    **{f"household.{fact}": "the same" for fact in ("paid_home_cost", "apart_last_six_months", "spouse_died_on")},
    **{f"identity.{fact}": "the calculator asks it of whom it can concern" for fact in (
        "claimed_as_dependent", "claimed_on_another_return", "claimant_has_to_file", "eic_child_of_another", "eic_other_has_to_file")},
    "residency.home_country": "the calculator asks it where a nonresident lists somebody",
    "income_documents.inventory": "the documents page",
    "deductions_and_payments.employer_stock_sales": "the calculator asks it where shares were sold, and then for their cost",
    "deductions_and_payments.dividend_boxes": "the boxes are typed in with the form",
    "deductions_and_payments.ira_basis": "no return with money from an IRA is worked out",
    "residency.facts_check": "conclusion: reason codes and `missing`",
    "residency.dual_status_handoff": "conclusion: `limits`",
    "residency.dual_status_return": "conclusion: `limits`",
}


def engine_id(question_id: str) -> str:
    """An intake id without its row numbers: ``household.dependents[2].dob`` is ``household.dependents[].dob``."""
    return re.sub(r"\[\d+\]", "[]", question_id)
