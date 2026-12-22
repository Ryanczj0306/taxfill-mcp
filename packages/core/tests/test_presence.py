"""Trips to day counts. Expected figures are counted by hand in the comments."""
import random
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from taxfill_core.intake import _exempt_category_years_from
from taxfill_core.presence import NOTE_CODES, PROBLEM_CODES, PresenceError, count_presence, presence_years
from taxfill_core.residency import classify
from taxfill_core.residency_profile import classify_person, documented_years
from taxfill_core.schemas.profile import Immigration, ResidencyFacts

LATE = date(2026, 12, 21)


def trip(left, returned=None):
    return {"left": left, "returned": returned}


def run(entry, trips=(), *, year=2025, today=LATE, **kw):
    return count_presence(entry, trips, tax_year=year, today=today, no_trips=kw.pop("no_trips", not trips), **kw)


def table(result):
    return {y: (v.days, v.first_day and v.first_day.isoformat()) for y, v in result.years.items()}


def codes(result):
    return [n.code for n in result.notes]


def refused(*args, **kw):
    with pytest.raises(PresenceError) as exc:
        run(*args, **kw)
    assert {p.code for p in exc.value.problems} <= set(PROBLEM_CODES)
    return [(p.code, p.params) for p in exc.value.problems]


def test_pub_519_juan_first_year_choice_example():
    # Pub 519 (2025) ch. 1, First-Year Choice, Example 1: came November 1, 2025, left December 1, back December 17,
    # stayed: "46 total days of presence". November 1-30 is 30, December 1 is 1, December 17-31 is 15: 46.
    r = run("2025-11-01", [trip("2025-12-01", "2025-12-17")])
    assert table(r) == {2025: (46, "2025-11-01"), 2024: (0, None), 2023: (0, None)}
    assert [r.years[y].source for y in (2025, 2024, 2023)] == ["trips", "before_entry", "before_entry"]


def test_pub_519_ivan_starting_date_example():
    # Pub 519 (2025) ch. 1, First Year of Residency: January 6-10, then from March 1. January 6-10 is 5 days, March 1
    # to December 31 is 365 - 59 = 306: 311. The publication lets Ivan prove a March 1 start (up to 10 days left
    # out); that is not applied, so the first day is January 6 and the note says so.
    r = run("2025-01-06", [trip("2025-01-10", "2025-03-01")])
    assert table(r)[2025] == (311, "2025-01-06")
    assert r.notes[0].code == "exceptions_not_applied" and "start_date_up_to_10_days" in r.notes[0].params["exceptions"]


def test_the_day_of_leaving_and_of_coming_back_count():
    # Away June 10 to June 24: June 11-23 are the 13 full days abroad. 365 - 13 = 352.
    assert table(run("2020-08-15", [trip("2025-06-10", "2025-06-24")]))[2025] == (352, "2025-01-01")
    # Out and back on one day, or the next day: no full day abroad.
    assert table(run("2020-08-15", [trip("2025-06-10", "2025-06-10")]))[2025] == (365, "2025-01-01")
    assert table(run("2020-08-15", [trip("2025-06-10", "2025-06-11")]))[2025] == (365, "2025-01-01")


def test_a_trip_across_the_year_end_and_a_leap_year():
    # Away December 20, 2023 to January 10, 2024. 2023: December 21-31 is 11 days abroad, 365 - 11 = 354.
    # 2024 has 366 days; January 1-9 is 9 abroad: 357, and the first day present in 2024 is January 10.
    r = run("2020-08-15", [trip("2023-12-20", "2024-01-10")])
    assert table(r) == {2025: (365, "2025-01-01"), 2024: (357, "2024-01-10"), 2023: (354, "2023-01-01")}
    # February 29 abroad: away February 28 to March 1, 2024 is one full day.
    assert table(run("2020-08-15", [trip("2024-02-28", "2024-03-01")]))[2024] == (365, "2024-01-01")


def test_a_whole_year_abroad():
    # Left June 30, 2023 (181 days: 31+28+31+30+31+30), back February 1, 2025 (365 - 31 = 334).
    r = run("2020-08-15", [trip("2023-06-30", "2025-02-01")])
    assert table(r) == {2025: (334, "2025-02-01"), 2024: (0, None), 2023: (181, "2023-01-01")}


def test_an_open_trip():
    # Left September 30, 2025 and still away: 273 days (31+28+31+30+31+30+31+31+30).
    r = run("2020-08-15", [trip("2025-09-30")], years=[2026, 2025])
    assert table(r) == {2026: (0, None), 2025: (273, "2025-01-01")}
    assert "still_away" in codes(r)


def test_a_year_still_running_stops_today():
    # January 1 to December 21, 2026 is 365 - 10 = 355.
    r = run("2020-08-15", year=2026)
    assert r.years[2026].days == 355 and r.years[2026].through == LATE
    assert [n.params for n in r.notes if n.code == "year_not_over"] == [{"year": 2026, "through": "2026-12-21"}]
    # The last day of the year is the whole year.
    assert run("2020-08-15", today=date(2025, 12, 31)).years[2025].through is None
    # A year not begun is unknown, not zero; a return planned for next week does not add days.
    r = run("2020-08-15", [trip("2026-12-18", "2026-12-30")], year=2026, years=[2027, 2026])
    # Through December 18: 365 - 13 = 352.
    assert r.years[2027].days is None and r.years[2026].days == 352
    assert {"year_not_started", "trip_after_today"} <= set(codes(r))


def test_entry_after_the_tax_year():
    r = run("2026-02-01")
    assert table(r) == {2025: (0, None), 2024: (0, None), 2023: (0, None)}
    assert "entry_after_tax_year" in codes(r)


@pytest.mark.parametrize("trips,expected", [
    ([trip("2025-03-10", "2025-03-01")], [("trip_reversed", {"trip": 0})]),
    ([trip("2025-05-01", "2025-05-20"), trip("2025-05-10", "2025-05-15")], [("trips_overlap", {"trip": 0, "other": 1})]),
    # The long trip still runs when the third begins, whatever order they were typed in.
    ([trip("2025-06-20", "2025-06-22"), trip("2025-05-01", "2025-07-01"), trip("2025-05-02", "2025-05-03")],
     [("trips_overlap", {"trip": 1, "other": 2}), ("trips_overlap", {"trip": 1, "other": 0})]),
    ([trip("2025-05-01"), trip("2025-08-01", "2025-08-10")], [("open_trip_not_last", {"trip": 0, "other": 1})]),
    ([trip("2020-08-14", "2020-08-20")], [("trip_before_first_entry", {"trip": 0})]),
    ([trip("2025-02-30", "2025-03-01")], [("bad_date", {"field": "left", "trip": 0})]),
    ([trip("2025-02-01", "3/1/2025")], [("bad_date", {"field": "returned", "trip": 0})]),
])
def test_contradictory_trips_are_refused(trips, expected):
    assert refused("2020-08-15", trips) == expected


def test_other_refusals():
    assert refused("nonsense") == [("bad_date", {"field": "first_entry"})]
    assert refused("2020-08-15", [trip("2025-05-01", "2025-05-03")], no_trips=True) == [("no_trips_contradicted", {})]
    assert refused("2020-08-15", stated={"2025": 366, "x": 1, "2024": True, "2023": -1}) == [
        ("stated_too_many", {"year": 2025, "most": 365}), ("bad_day_count", {}),
        ("bad_day_count", {"year": 2024}), ("bad_day_count", {"year": 2023})]
    # First entry December 1, 2025 leaves 31 days, and none in 2024.
    assert refused("2025-12-01", stated={2025: 32, 2024: 1}) == [
        ("stated_too_many", {"year": 2025, "most": 31}), ("stated_too_many", {"year": 2024, "most": 0})]


def test_back_and_away_again_on_one_day():
    # Abroad May 2-9 (8 days) and May 11-19 (9 days); May 10 counts once. 365 - 17 = 348.
    r = run("2020-08-15", [trip("2025-05-10", "2025-05-20"), trip("2025-05-01", "2025-05-10")])
    assert r.years[2025].days == 348


def test_a_stated_count_wins_and_says_so():
    r = run("2020-08-15", [trip("2025-06-10", "2025-06-24")], stated={"2025": 340, "2024": 366})
    assert (r.years[2025].days, r.years[2025].from_trips, r.years[2025].source) == (340, 352, "stated")
    assert [n.params for n in r.notes if n.code == "stated_differs_from_trips"] == [
        {"year": 2025, "stated": 340, "from_trips": 352}]
    assert (r.years[2024].days, r.years[2024].source) == (366, "stated")


def test_a_first_day_that_no_longer_fits_the_stated_count_is_dropped():
    # Back February 1: at most 334 days are left, so 350 cannot start there.
    r = run("2020-08-15", [trip("2024-12-01", "2025-02-01")], stated={2025: 350})
    assert r.years[2025].first_day is None and "first_day_unknown" in codes(r)
    # The full year has only one first day.
    assert run("2020-08-15", [trip("2024-12-01", "2025-02-01")], stated={2025: 365}).years[2025].first_day == date(2025, 1, 1)


def test_unanswered_is_not_zero():
    r = run(None, no_trips=False, stated={2025: 200})
    assert table(r) == {2025: (200, None), 2024: (None, None), 2023: (None, None)}
    assert {"first_entry_missing", "first_day_unknown"} <= set(codes(r))
    r = run("2024-03-01", no_trips=False)
    assert table(r) == {2025: (None, None), 2024: (None, None), 2023: (0, None)} and "trips_not_answered" in codes(r)
    # The year of the first entry has its first day even when only the count is known.
    r = run("2024-03-01", no_trips=False, stated={2024: 200})
    assert table(r)[2024] == (200, "2024-03-01")


def test_against_a_day_by_day_count():
    """Every day is asked on its own: is there a trip it falls strictly inside?"""
    rng = random.Random(519)
    for _ in range(400):
        entry = date(2021, 1, 1) + timedelta(days=rng.randrange(900))
        cuts = sorted(rng.sample(range(0, 2100), 2 * rng.randrange(0, 6)))
        rows = [[entry + timedelta(days=a), entry + timedelta(days=b)] for a, b in zip(cuts[::2], cuts[1::2])]
        if rows and rng.random() < 0.3:
            rows[-1][1] = None
        today = date(2025, 1, 1) + timedelta(days=rng.randrange(900))
        shuffled = rng.sample(rows, len(rows))
        r = run(entry, [trip(*row) for row in shuffled], years=range(2020, 2028), today=today)
        for year, seen in r.years.items():
            here = []
            day = date(year, 1, 1)
            while day.year == year and day <= today:
                if day >= entry and not any(a < day and (b is None or day < b) for a, b in rows):
                    here.append(day)
                day += timedelta(days=1)
            if date(year, 1, 1) > today and entry.year <= year:
                assert seen.days is None
                continue
            assert seen.days == len(here), (entry, rows, today, year)
            assert seen.first_day == (here[0] if here else None)
        assert {n.code for n in r.notes} <= set(NOTE_CODES)


def test_every_count_is_one_classify_accepts():
    rng = random.Random(7701)
    for _ in range(100):
        entry = date(2023, 1, 1) + timedelta(days=rng.randrange(1000))
        away = entry + timedelta(days=rng.randrange(300))
        r = run(entry, [trip(away, away + timedelta(days=rng.randrange(300)))])
        classify([{"status": "H-1B", "start": entry}], {y: v.days for y, v in r.years.items()}, 2025,
                 first_us_entry=entry, first_day_present=r.years[2025].first_day)


def test_the_years_are_the_ones_intake_asks_for():
    periods = [{"status": "F-1", "start": "2019-08-20", "end": "2021-05-30"},
               {"status": "H-1B", "start": "2021-10-01", "end": None}]
    assert presence_years(2025, periods) == [2025, 2024, 2023, 2021, 2020, 2019]
    assert presence_years(2025) == [2025, 2024, 2023]
    imm = Immigration(visa_timeline=[{**p, "provenance": {"kind": "user_stated"}} for p in periods])
    assert set(presence_years(2025, imm.visa_timeline)) == _exempt_category_years_from(imm, 2025) | {2025, 2024, 2023}


def _facts(record):
    return ResidencyFacts.model_validate(record)


def test_the_profile_entries_are_told_not_documented():
    record = run("2024-12-10", [trip("2024-12-20", "2025-01-05")]).to_record()
    facts = _facts(record)
    assert facts.first_day_present[2025].value == date(2025, 1, 5) and facts.days_in_us[2025].value == 361  # 365 - 4
    assert documented_years(facts) == []


def test_recorded_following_year_days_already_reach_the_first_year_choice():
    """residency_profile passes every recorded year, and classify takes year + 1 from them: nothing to add there."""
    # H-1B from October 1, 2025: 92 days (31+30+31), under 183, and the whole of 2026 after it.
    imm = Immigration(visa_timeline=[{"status": "H-1B", "start": "2025-10-01", "provenance": {"kind": "user_stated"}}],
                      first_us_entry={"value": "2025-10-01", "provenance": {"kind": "user_stated"}})
    person = SimpleNamespace(us_person=None, lpr_start=None)

    def choice(today):
        r = run("2025-10-01", today=today, years=[2026, 2025, 2024, 2023])
        return classify_person(imm, _facts(r.to_record()), 2025, person=person).first_year_choice

    after = choice(date(2027, 1, 2))
    assert after.available and after.following_year_spt_met is True
    # While 2026 runs its count so far is no answer: classify must say "not recorded", never "NOT met on 31 days".
    running = choice(date(2026, 1, 31))
    assert not running.available and running.following_year_spt_met is None and "is not recorded" in running.refused_reason
