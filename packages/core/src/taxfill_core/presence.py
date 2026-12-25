"""From a first entry and the trips abroad to the day counts :func:`taxfill_core.residency.classify` reads.

From the first entry onward a person is in the United States except for the trips. Pub 519 (2025) ch. 1, Days of
Presence in the United States: "You are treated as present in the United States on any day you are physically
present in the country at any time during the day", so the day of leaving and the day of coming back both count and
only the full days in between do not. The counting itself is :func:`taxfill_core.calc.presence_days_by_year`.

What Pub 519 leaves out of that rule is not applied here: every result names it in the note ``exceptions_not_applied``.
Exempt-individual days (F, J, M, Q) are not left out either: ``classify`` does that from the visa timeline.

Nothing is guessed. Trips that contradict each other raise :class:`PresenceError` with one code per problem; a count
the answers do not settle is None. Codes carry years and positions, never a date the user typed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.calc import presence_days_by_year
from taxfill_core.knowledge import Citation
from taxfill_core.residency import is_exempt_category_status
from taxfill_core.schemas.profile import Provenance

__all__ = [
    "CITATION_PRESENCE",
    "NOTE_CODES",
    "PRESENCE_EXCEPTIONS",
    "PROBLEM_CODES",
    "PresenceError",
    "PresenceNote",
    "PresenceResult",
    "YearPresence",
    "count_presence",
    "counted_to",
    "presence_years",
    "stays_onward",
]

CITATION_PRESENCE = Citation(
    source="IRS Pub. 519 (2025), ch. 1 'Days of Presence in the United States' and 'First Year of Residency'",
    url="https://www.irs.gov/publications/p519",
)

# Read 2026-12-21 in Pub 519 (2025) ch. 1. All but the last are "Do not count the following as days of presence"
# (territories: "The term does not include U.S. territories or U.S. airspace"); the last moves only the starting date:
# "you do not have to count up to 10 days of actual presence" with a closer connection and a tax home abroad.
PRESENCE_EXCEPTIONS = (
    "commuter_canada_mexico",
    "transit_under_24_hours",
    "foreign_vessel_crew",
    "medical_condition",
    "nato_visa",
    "us_territory_days",
    "start_date_up_to_10_days",
)

PROBLEM_CODES = (
    "bad_date",                  # {field: first_entry | left | returned, trip?}
    "bad_day_count",             # {year?}
    "no_trips_contradicted",     # {}
    "trip_reversed",             # {trip}
    "trip_before_first_entry",   # {trip}
    "trips_overlap",             # {trip, other}
    "open_trip_not_last",        # {trip, other}
    "stated_too_many",           # {year, most}
)
NOTE_CODES = (
    "exceptions_not_applied",    # {exceptions}
    "first_entry_missing",       # {}
    "trips_not_answered",        # {}
    "first_entry_in_future",     # {}
    "still_away",                # {trip}
    "trip_after_today",          # {trip}
    "entry_after_tax_year",      # {year}
    "year_not_over",             # {year, through}
    "year_not_started",          # {year}
    "stated_differs_from_trips", # {year, stated, from_trips}
    "stated_counts_future_days", # {year}
    "first_day_unknown",         # {year}
)

_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class PresenceNote(BaseModel):
    """A code the front end translates, and its parameters."""

    model_config = ConfigDict(extra="forbid")

    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class PresenceError(ValueError):
    """The answers contradict each other. ``problems`` lists every one found; ``trip`` is a position in the input."""

    def __init__(self, problems: list[PresenceNote]):
        self.problems = problems
        super().__init__(", ".join(p.code for p in problems))


class YearPresence(BaseModel):
    """One calendar year."""

    model_config = ConfigDict(extra="forbid")

    days: int | None = Field(default=None, description="Days present; None when the answers do not settle it.")
    first_day: date | None = Field(
        default=None,
        description="The first day present in THIS calendar year (what classify calls first_day_present), or None.",
    )
    source: Literal["trips", "stated", "before_entry"] | None = None
    from_trips: int | None = Field(default=None, description="The count the trips give, also under a stated count.")
    through: date | None = Field(default=None, description="Today, when the year is not over: ``from_trips`` stops there.")


class PresenceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tax_year: int
    years: dict[int, YearPresence]
    stays: list[tuple[date, date]] = Field(description="The stays the count rests on, first and last day included.")
    notes: list[PresenceNote]
    citations: list[Citation]

    def to_record(self) -> dict[str, dict[str, dict[str, Any]]]:
        """``residency_facts`` entries for the profile, JSON-ready: ``days_in_us`` and ``first_day_present``.

        They are user-stated, never "computed": classify settles a near-the-line recount on a computed count, which
        means one taken from I-94 history, and these come from memory. A count so far for a year AFTER the tax year
        is left out: classify would read it as that year's total and refuse the First-Year Choice as "NOT met".
        """
        told = Provenance.user_stated().model_dump(mode="json")
        days: dict[str, Any] = {}
        first: dict[str, Any] = {}
        for year, seen in self.years.items():
            if seen.days is None or (year > self.tax_year and seen.through is not None and seen.source == "trips"):
                continue
            days[str(year)] = {"value": seen.days, "provenance": told}
            if seen.first_day is not None:
                first[str(year)] = {"value": seen.first_day.isoformat(), "provenance": told}
        return {"days_in_us": days, "first_day_present": first}


def presence_years(tax_year: int, visa_periods: Iterable[Any] = ()) -> list[int]:
    """The years classify needs a count for, newest first: the tax year, the two before it, and every earlier year an
    F, J, M or Q period touches. A period is a mapping or an object with ``status``, ``start`` and ``end``."""
    years = {tax_year, tax_year - 1, tax_year - 2}
    for period in visa_periods:
        status, start, end = (
            period.get(k) if isinstance(period, Mapping) else getattr(period, k, None) for k in ("status", "start", "end")
        )
        if not status or not is_exempt_category_status(status):
            continue
        first, last = _date(start), _date(end)
        if first is not None:
            years.update(range(first.year, min(last.year if last else tax_year, tax_year) + 1))
    return sorted(years, reverse=True)


def _date(value: Any) -> date | None:
    """A date, or an exact ISO string; None for anything else."""
    if isinstance(value, datetime):
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _ISO.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def counted_to(year: int, today: date) -> date:
    """The day to count to for the return of a year, and so its last one while the year still runs: someone here today is taken
    to stay. A trip on record that is still to come is one all the same."""
    return max(today, date(year, 12, 31))


def _days_in_year(year: int) -> int:
    return (date(year, 12, 31) - date(year, 1, 1)).days + 1


def _read_trips(
    trips: Iterable[Any], entry: date | None, problems: list[PresenceNote],
) -> list[tuple[date, date | None, int]]:
    """(left, returned, position) in date order; what is wrong with them goes into ``problems``."""
    rows: list[tuple[date, date | None, int]] = []
    for i, trip in enumerate(trips):
        raw = trip if isinstance(trip, Mapping) else {k: getattr(trip, k, None) for k in ("left", "returned")}
        left, back = _date(raw.get("left")), _date(raw.get("returned"))
        if left is None:
            problems.append(PresenceNote(code="bad_date", params={"field": "left", "trip": i}))
        if raw.get("returned") is not None and back is None:
            problems.append(PresenceNote(code="bad_date", params={"field": "returned", "trip": i}))
        elif left is not None and back is not None and back < left:
            problems.append(PresenceNote(code="trip_reversed", params={"trip": i}))
        elif left is not None:
            if entry is not None and left < entry:
                problems.append(PresenceNote(code="trip_before_first_entry", params={"trip": i}))
            rows.append((left, back, i))
    rows.sort(key=lambda r: (r[0], r[1] or date.max, r[2]))
    if rows:
        ahead = rows[0]  # the trip so far that ends last
        for row in rows[1:]:
            pair = {"trip": ahead[2], "other": row[2]}
            if ahead[1] is None:
                problems.append(PresenceNote(code="open_trip_not_last", params=pair))
            elif row[0] < ahead[1]:  # coming back and leaving again on one day is fine
                problems.append(PresenceNote(code="trips_overlap", params=pair))
            if ahead[1] is not None and (row[1] is None or row[1] > ahead[1]):
                ahead = row
    return rows


def _read_stated(
    stated: Mapping[Any, Any] | None, entry: date | None, problems: list[PresenceNote],
) -> dict[int, int]:
    counts: dict[int, int] = {}
    for key, value in (stated or {}).items():
        text = str(key)
        if isinstance(key, bool) or not re.fullmatch(r"(19|20)[0-9]{2}", text):
            problems.append(PresenceNote(code="bad_day_count"))
            continue
        year = int(text)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            problems.append(PresenceNote(code="bad_day_count", params={"year": year}))
            continue
        most = _days_in_year(year)
        if entry is not None and entry.year >= year:
            most = max(0, (date(year, 12, 31) - entry).days + 1)
        if value > most:
            problems.append(PresenceNote(code="stated_too_many", params={"year": year, "most": most}))
            continue
        counts[year] = value
    return counts


def _stays(entry: date, trips: list[tuple[date, date | None, int]], today: date) -> list[tuple[date, date]]:
    """The time in the US from the first entry through ``today``: everything but the trips."""
    stays: list[tuple[date, date]] = []
    start: date | None = entry
    for left, back, _ in trips:
        stays.append((start, left))
        start = back
        if start is None:
            break
    if start is not None:
        stays.append((start, date.max))
    return [(a, min(b, today)) for a, b in stays if a <= today]


def count_presence(
    first_entry: date | str | None,
    trips: Iterable[Any] = (),
    *,
    tax_year: int,
    today: date,
    no_trips: bool = False,
    stated: Mapping[Any, Any] | None = None,
    years: Iterable[int] | None = None,
) -> PresenceResult:
    """Day counts and the first day present for each of ``years`` (default: the tax year and the two before it).

    ``first_entry`` is the first day ever in the US. ``trips`` are ``{"left", "returned"}`` rows in any order, with
    ``returned`` None while the person is still away; no trips counts as an answer only with ``no_trips``. ``stated``
    is the user's own count per year and wins over the trips (note ``stated_differs_from_trips``). Counting stops at
    ``today``, so a year still running holds the days so far and says so in ``through``.
    """
    problems: list[PresenceNote] = []
    entry = _date(first_entry)
    if first_entry is not None and entry is None:
        problems.append(PresenceNote(code="bad_date", params={"field": "first_entry"}))
    rows = _read_trips(trips, entry, problems)
    if no_trips and rows:
        problems.append(PresenceNote(code="no_trips_contradicted"))
    counts = _read_stated(stated, entry, problems)
    if problems:
        raise PresenceError(problems)

    notes = [PresenceNote(code="exceptions_not_applied", params={"exceptions": list(PRESENCE_EXCEPTIONS)})]

    def note(code: str, **params: Any) -> None:
        notes.append(PresenceNote(code=code, params=params))

    known = entry is not None and (bool(rows) or no_trips)
    if entry is None:
        note("first_entry_missing")
    elif not known and entry <= today:
        note("trips_not_answered")
    if entry is not None and entry > today:
        note("first_entry_in_future")
    if entry is not None and entry.year > tax_year:
        note("entry_after_tax_year", year=tax_year)
    for left, back, i in rows:
        if left > today or (back is not None and back > today):
            note("trip_after_today", trip=i)
        elif back is None:
            note("still_away", trip=i)

    stays = _stays(entry, rows, today) if known else []
    counted = presence_days_by_year(stays)
    result: dict[int, YearPresence] = {}
    for year in sorted(set(years) if years is not None else {tax_year, tax_year - 1, tax_year - 2}, reverse=True):
        jan1, dec31 = date(year, 1, 1), date(year, 12, 31)
        seen = YearPresence(through=today if jan1 <= today < dec31 else None)
        if entry is not None and entry > dec31:
            seen.days, seen.from_trips, seen.source = 0, 0, "before_entry"
        elif jan1 > today:
            note("year_not_started", year=year)
        elif known:
            seen.days = seen.from_trips = counted.get(year, 0)
            seen.source = "trips"
            seen.first_day = next((max(a, jan1) for a, b in stays if a <= dec31 and b >= jan1), None)
        if year in counts and seen.source != "before_entry":
            _apply_stated(year, counts[year], seen, entry, today, note)
        if seen.through is not None and seen.source == "trips":
            note("year_not_over", year=year, through=today.isoformat())
        result[year] = seen
    return PresenceResult(tax_year=tax_year, years=result, stays=stays, notes=notes, citations=[CITATION_PRESENCE])


def stays_onward(
    first_entry: date | str | None, trips: Iterable[Any] = (), *, tax_year: int, today: date, no_trips: bool = False,
) -> list[tuple[date, date]]:
    """The stays as they go on to the end of the year after the tax year, which tell whether somebody has left."""
    return count_presence(first_entry, trips, tax_year=tax_year, today=counted_to(tax_year + 1, today), no_trips=no_trips).stays


def _apply_stated(year: int, count: int, seen: YearPresence, entry: date | None, today: date, note: Any) -> None:
    """The user's own count takes over; the first day stays only where it still fits that count."""
    seen.days, seen.source = count, "stated"
    if seen.from_trips is not None and seen.from_trips != count:
        note("stated_differs_from_trips", year=year, stated=count, from_trips=seen.from_trips)
    if count > max(0, (min(today, date(year, 12, 31)) - date(year, 1, 1)).days + 1):
        note("stated_counts_future_days", year=year)
    first = seen.first_day
    if first is None and entry is not None and entry.year == year:
        first = entry
    if count == _days_in_year(year):
        first = date(year, 1, 1)
    # classify refuses a first day that leaves fewer days in the year than the count.
    fits = first is not None and 0 < count <= (date(year, 12, 31) - first + timedelta(days=1)).days
    seen.first_day = first if fits else None
    if count and not fits:
        note("first_day_unknown", year=year)
