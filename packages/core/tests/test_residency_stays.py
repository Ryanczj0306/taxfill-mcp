"""Days that can count in a partly exempt year, and the stays behind a count.

Every expected figure is worked by hand from IRS Pub. 519 (2025), chapter 1. The rules, quoted from it: Days of Presence
in the United States, "Do not count the following as days of presence in the United States for the substantial presence
test. ... Days you are an exempt individual"; Substantial Presence Test, "31 days during 2025; and 183 days during the
3-year period that includes 2025, 2024, and 2023", counting "All the days you were present in 2025, 1/3 of the days you were present in 2024, and 1/6 of the
days you were present in 2023"; Residency starting date under substantial presence test, "your
residency starting date is generally the first day you are present in the United States during that calendar year".
"""
from __future__ import annotations

from datetime import date

import pytest

from taxfill_core.presence import count_presence
from taxfill_core.residency import classify, first_year_choice_status

TODAY = date(2027, 6, 1)


def period(status, start, end=None):
    return {"status": status, "start": start, "end": end}


def facts(year, entry, trips, first_year):
    """The day counts, and the stays they come from."""
    seen = count_presence(entry, [{"left": a, "returned": b} for a, b in trips], tax_year=year, today=TODAY,
                          no_trips=not trips, years=range(first_year, year + 1))
    return {y: row.days for y, row in seen.years.items()}, seen.stays


# (periods, first entry, trips, tax year, days that count by hand)
BETWEEN_VISAS = [
    # F-1 since August 2021: 2021 to 2025 are the five calendar years. Only October 1 to December 31 count, 31 + 30 + 31.
    ([period("F-1", "2021-08-20", "2025-06-15"), period("H-1B", "2025-10-01")], "2021-08-20",
     [("2025-06-15", "2025-10-01")], 2025, 92),
    # The same with O-1 from September 1: 30 + 31 + 30 + 31. The 90 days of January to March were spent on F-1.
    ([period("F-1", "2021-08-20", "2025-03-31"), period("O-1", "2025-09-01")], "2021-08-20",
     [("2025-03-31", "2025-09-01")], 2025, 122),
    # Tax year 2026, F-1 since 2022: 2026 is the fifth year.
    ([period("F-1", "2022-08-20", "2026-06-15"), period("H-1B", "2026-10-01")], "2022-08-20",
     [("2026-06-15", "2026-10-01")], 2026, 92),
]


@pytest.mark.parametrize("with_stays", [False, True])
@pytest.mark.parametrize(("periods", "entry", "trips", "year", "counted"), BETWEEN_VISAS)
def test_time_abroad_between_two_visas_is_not_presence(periods, entry, trips, year, counted, with_stays):
    days, stays = facts(year, entry, trips, int(entry[:4]))
    result = classify(periods, days, year, first_us_entry=entry, stays=stays if with_stays else None)
    assert result.spt.days_current_year == counted < 183
    assert (result.classification, result.return_form, result.definitive) == ("nonresident", "1040-NR", True)


def test_a_total_that_only_might_meet_the_test_settles_nothing():
    # F-1 to September 30, 2024, H-1B from October 1, 2024, abroad October 5, 2024 to July 25, 2025. 2025: July 25 to
    # December 31 = 7 + 31 + 30 + 31 + 30 + 31 = 160. 2024: October 1 to 5 = 5 days not on F-1. 160 + 5/3 = 161 2/3.
    periods = [period("F-1", "2021-08-20", "2024-09-30"), period("H-1B", "2024-10-01")]
    days, stays = facts(2025, "2021-08-20", [("2024-10-05", "2025-07-25")], 2021)
    assert (days[2024], days[2025]) == (279, 160)
    known = classify(periods, days, 2025, first_us_entry="2021-08-20", stays=stays)
    assert known.spt.weighted_days_exact == "161 2/3"
    assert (known.return_form, known.definitive) == ("1040-NR", True)

    # The totals alone allow 92 days in 2024, and 160 + 92/3 = 190 2/3 would meet the test: open, wherever they are from.
    for documented in (None, [2024, 2025]):
        guess = classify(periods, days, 2025, first_us_entry="2021-08-20", documented_days=documented)
        assert not guess.definitive and "residency.days_in_us.2024" in guess.open_questions
    # The count the reason asks for, of the non-exempt days alone, settles it.
    split = classify(periods, {**days, 2024: 5}, 2025, first_us_entry="2021-08-20", documented_days=[2024, 2025])
    assert (split.spt.weighted_days_exact, split.return_form, split.definitive) == ("161 2/3", "1040-NR", True)


def test_a_total_that_meets_the_test_either_way_is_settled():
    # H-1B from February 1, 340 days in 2025: at least 340 - 31 = 309 of them were not on F-1.
    result = classify([period("F-1", "2021-08-20", "2025-01-31"), period("H-1B", "2025-02-01")],
                      {2021: 134, 2022: 365, 2023: 365, 2024: 366, 2025: 340}, 2025, first_us_entry="2021-08-20")
    assert (result.classification, result.definitive) == ("dual_status_candidate", True)


def test_days_in_no_declared_period_are_named():
    # Here all of 2025, on F-1 to June 15 and H-1B from October 1. June 16 to September 30 is 107 days in no period: they
    # are 92 + 107 = 199 days if that was not F-1 time, and 92 if it was.
    days, stays = facts(2025, "2021-08-20", [], 2021)
    for given in (None, stays):
        result = classify([period("F-1", "2021-08-20", "2025-06-15"), period("H-1B", "2025-10-01")], days, 2025,
                          first_us_entry="2021-08-20", stays=given)
        assert not result.definitive and "immigration.visa_timeline" in result.open_questions
    # The same when no later period is declared at all.
    ended = classify([period("F-1", "2021-08-20", "2025-05-31")], days, 2025, first_us_entry="2021-08-20", stays=stays)
    assert not ended.definitive and "immigration.visa_timeline" in ended.open_questions


@pytest.mark.parametrize(("start", "trip", "first_day", "counted"), [
    # June 20 to December 31: 11 + 31 + 31 + 30 + 31 + 30 + 31 = 195.
    ("2025-06-01", ("2025-05-20", "2025-06-20"), "2025-06-20", 195),
    # February 20 to December 31: 9 + 306 = 315.
    ("2025-02-01", ("2025-01-20", "2025-02-20"), "2025-02-20", 315),
])
def test_residency_starts_on_a_day_spent_here(start, trip, first_day, counted):
    before = date.fromordinal(date.fromisoformat(start).toordinal() - 1).isoformat()
    periods = [period("F-1", "2021-08-20", before), period("H-1B", start)]
    days, stays = facts(2025, "2021-08-20", [trip], 2021)
    result = classify(periods, days, 2025, first_us_entry="2021-08-20", stays=stays)
    assert result.spt.days_current_year == counted
    assert (result.classification, result.residency_starting_date) == ("dual_status_candidate", first_day)
    assert result.definitive


def test_stays_that_do_not_give_the_count_are_not_used():
    periods = [period("F-1", "2021-08-20", "2025-05-31"), period("H-1B", "2025-06-01")]
    days, stays = facts(2025, "2021-08-20", [("2025-05-20", "2025-06-20")], 2021)
    other = {**days, 2025: days[2025] + 1}
    with_stays = classify(periods, other, 2025, stays=stays)
    without = classify(periods, other, 2025)
    assert with_stays.spt == without.spt and with_stays.residency_starting_date == without.residency_starting_date


def test_the_first_year_choice_needs_31_days_in_a_row_actually_spent_here():
    # Pub 519 (2025) p. 10: "Be present in the United States for at least 31 days in a row in 2025".
    periods = [period("F-1", "2021-08-20", "2025-09-30"), period("H-1B", "2025-10-01")]

    def choice(trips):
        days, stays = facts(2025, "2021-08-20", trips, 2021)
        return first_year_choice_status(periods, days, 2025, following_year_days=365, first_us_entry="2021-08-20",
                                        stays=stays)

    assert choice([]).available
    # November 10 to 30 abroad: October 1 to November 10 is 41 days in a row, and 19 days of 92 is under a quarter.
    assert choice([("2025-11-10", "2025-11-30")]).available
    # Away October 20 to 25, November 20 to 25 and December 20 to 25: no run reaches 31 days (November 25 to
    # December 20 is 26).
    assert not choice([("2025-10-20", "2025-10-26"), ("2025-11-20", "2025-11-25"), ("2025-12-20", "2025-12-25")]).available


def test_bad_stays_are_refused():
    with pytest.raises(ValueError, match="ends before"):
        classify([period("H-1B", "2025-01-01")], {2025: 5}, 2025, stays=[("2025-02-01", "2025-01-01")])
    with pytest.raises(ValueError, match="pair"):
        classify([period("H-1B", "2025-01-01")], {2025: 5}, 2025, stays=[5])
