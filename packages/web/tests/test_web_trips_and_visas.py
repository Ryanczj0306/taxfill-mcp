"""Visa periods and trips together: which days count, when residency starts or may end, and what is asked next.

Each case is answered through HTTP. The expected figures are worked by hand from IRS Pub. 519 (2025), chapter 1:
"Do not count the following as days of presence in the United States for the substantial presence test. ... Days you are
an exempt individual"; "your residency starting date is generally the first day you are present in the United States
during that calendar year"; Last Year of Residency, "Your residency termination date is December 31, 2025, unless you
qualify for an earlier date". All people are invented.
"""
from __future__ import annotations

import json
from datetime import date

import pytest
from web_client import WRITE, Answers, client_for, code

TODAY = date(2026, 12, 21)
SAID = {"kind": "user_stated"}


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def client(root):
    return client_for(root, today=lambda: TODAY)


def period(status, start, end=None, activity=None):
    return {"status": status, "activity": activity, "start": start, "end": end}


def f1(start, end=None):
    return period("F-1", start, end, "student")


def trip(left, returned=None):
    return {"left": left, "returned": returned}


def stay(answers, periods, entry, *trips, **counts):
    answers.say("us_status", "neither")
    answers.say("visa_periods", periods)
    answers.say("first_entry", entry)
    return answers.say("presence", {"trips": list(trips), "no_trips": not trips,
                                    "day_counts": {k.strip("y"): n for k, n in counts.items()}})["conclusion"]


def outcome(shown):
    return shown["status"], shown["return_form"], shown["definitive"]


# ── days that count ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(("year", "periods", "left", "back", "counted"), [
    # The fifth calendar year on F-1. October 1 to December 31: 31 + 30 + 31.
    (2025, [f1("2021-08-20", "2025-06-15"), period("H-1B", "2025-10-01")], "2025-06-15", "2025-10-01", 92),
    # September 1 to December 31: 30 + 31 + 30 + 31.
    (2025, [f1("2021-08-20", "2025-03-31"), period("O-1", "2025-09-01")], "2025-03-31", "2025-09-01", 122),
    # Tax year 2026 up to December 21: 31 + 30 + 21. To December 31 it would be 92.
    (2026, [f1("2022-08-20", "2026-06-15"), period("H-1B", "2026-10-01")], "2026-06-15", "2026-10-01", 82),
])
def test_time_abroad_between_two_visas_does_not_count(client, year, periods, left, back, counted):
    shown = stay(Answers(client, year=year), periods, periods[0]["start"], trip(left, back))
    assert outcome(shown) == ("nonresident", "1040-NR", True) and shown["facts"]["counted"] == counted


def test_last_years_days_are_split_by_the_trips(client):
    # F-1 to September 30, 2024, H-1B from October 1, abroad from October 5 to July 25, 2025. 2025: 7 + 31 + 30 + 31 +
    # 30 + 31 = 160. 2024: October 1 to 5, 5 days. 160 + 5/3 = 161 2/3, under 183.
    answers = Answers(client)
    stay(answers, [f1("2021-08-20", "2024-09-30"), period("H-1B", "2024-10-01")], "2021-08-20",
         trip("2024-10-05", "2025-07-25"))
    shown = answers.say("filed_forms", {"2024": "1040-NR"})["conclusion"]
    assert outcome(shown) == ("nonresident", "1040-NR", True)
    assert (shown["facts"]["counted"], shown["facts"]["counted_last"], shown["facts"]["weighted_days"]) == (160, 5, "161 2/3")
    # Back on July 20: 165 days and 166 2/3. The engine asks for a recount this close to 183, and no form is named.
    shown = answers.say("presence", {"trips": [trip("2024-10-05", "2025-07-20")], "no_trips": False, "day_counts": {}})[
        "conclusion"]
    assert (shown["facts"]["counted"], shown["facts"]["weighted_days"]) == (165, "166 2/3")
    assert outcome(shown) == ("undetermined", "undetermined", False) and "recount_days" in shown["reason_codes"]


@pytest.mark.parametrize(("student_until", "work_from", "left", "back", "counted"), [
    ("2025-05-31", "2025-06-01", "2025-05-20", "2025-06-20", 195),  # 11 + 31 + 31 + 30 + 31 + 30 + 31
    # 9 + 31 + 30 + 31 + 30 + 31 + 31 + 30 + 31 + 30 + 31
    ("2025-01-31", "2025-02-01", "2025-01-20", "2025-02-20", 315),
])
def test_residency_starts_on_a_day_spent_here(client, student_until, work_from, left, back, counted):
    shown = stay(Answers(client), [f1("2022-08-20", student_until), period("H-1B", work_from)], "2022-08-20", trip(left, back))
    assert outcome(shown) == ("dual_status", "dual_status", True)
    assert (shown["facts"]["counted"], shown["facts"]["residency_starting_date"]) == (counted, back)


def test_an_own_count_is_not_split_by_the_trips(client):
    # The count wins over the trips and does not say which days it means, so the most that can count are taken: 92.
    shown = stay(Answers(client), [f1("2021-08-20", "2025-06-15"), period("H-1B", "2025-10-01")], "2021-08-20",
                 trip("2025-06-15", "2025-10-01"), y2025=250)
    assert shown["facts"]["days"] == 250 and shown["facts"]["counted"] == 92 and shown["status"] == "nonresident"


# ── leaving ──────────────────────────────────────────────────────────────────
def test_leaving_for_good_may_split_the_year(client):
    # January 1 to August 31, 2025: 243 days. December 31 is the end of residency unless an earlier date is qualified for.
    answers = Answers(client)
    shown = stay(answers, [period("H-1B", "2021-03-01")], "2021-03-01", trip("2025-08-31"))
    assert outcome(shown) == ("resident", "1040", True) and shown["facts"]["counted"] == 243
    assert "left_before_year_end" in shown["reason_codes"] and "resident_from_january_1" not in shown["reason_codes"]
    assert shown["facts"]["last_day_present"] == "2025-08-31"
    assert any("Residency" in c["title"] for c in shown["citations"])


@pytest.mark.parametrize(("left", "back", "may_end"), [
    ("2025-12-20", "2026-01-05", False),  # home over the new year and here since: a resident in 2026 too
    ("2025-04-30", "2026-11-01", True),   # 2026 to December 31: 61 + 120/3 + 366/6 = 162, no resident then
])
def test_coming_back_the_next_year(client, left, back, may_end):
    answers = Answers(client)
    shown = stay(answers, [period("H-1B", "2021-03-01")], "2021-03-01", trip(left, back))
    assert shown["status"] == "resident"
    assert ("left_before_year_end" in shown["reason_codes"]) is may_end
    assert ("resident_from_january_1" in shown["reason_codes"]) is not may_end


@pytest.mark.parametrize(("left", "back", "gone"), [
    ("2026-12-18", "2027-01-10", False),  # away today, and a day to come back is on record
    ("2026-12-26", "2027-01-10", False),  # planned
    ("2026-12-18", None, True),
])
def test_a_trip_over_the_new_year_while_the_year_runs(client, left, back, gone):
    shown = stay(Answers(client, year=2026), [period("H-1B", "2022-01-10")], "2022-01-10", trip(left, back))
    assert ("left_before_year_end" in shown["reason_codes"]) is gone


# ── the first days here ──────────────────────────────────────────────────────
@pytest.mark.parametrize("periods,entry", [
    ([f1("2025-08-15")], "2025-08-10"), ([period("H-1B", "2025-03-10")], "2025-03-05"),
])
def test_an_entry_before_the_visa_history_is_named_and_can_be_put_right(client, periods, entry):
    answers = Answers(client)
    shown = stay(answers, periods, entry)
    assert outcome(shown) == ("undetermined", "undetermined", False)
    assert "visa_starts_after_entry" in shown["reason_codes"]
    assert (shown["facts"]["here_from"], shown["facts"]["visa_from"]) == (entry, periods[0]["start"])
    assert [m["question"] for m in shown["missing"]] == ["visa_periods", "first_entry"]
    note, = answers.question("visa_periods")["notes"]
    assert note == {"code": "starts_after_first_entry",
                    "params": {"period": 0, "here_from": entry, "visa_from": periods[0]["start"]}}
    fixed = answers.say("visa_periods", [{**periods[0], "start": entry}])["conclusion"]
    assert fixed["definitive"] and answers.question("visa_periods")["notes"] == []


def test_a_first_day_from_another_program_can_be_corrected(client, root):
    answers = Answers(client)
    stay(answers, [period("H-1B", "2022-10-01")], "2022-10-01")
    path = root / "2025" / "profile.json"
    profile = json.loads(path.read_text(encoding="utf-8"))
    profile["residency_facts"]["first_day_present"]["2025"] = {"value": "2025-01-12", "provenance": SAID}
    path.write_text(json.dumps(profile), encoding="utf-8")
    shown = answers.read()["conclusion"]
    assert not shown["definitive"]
    assert {"question": "first_day_present", "person": "taxpayer"} in shown["missing"]
    assert answers.question("first_day_present")["value"] == "2025-01-12"
    assert answers.say("first_day_present", "2025-01-01")["conclusion"]["status"] == "resident"


def test_an_earlier_visa_left_out_is_named_with_both_dates(client):
    shown = stay(Answers(client), [f1("2021-08-15")], "2015-07-01")
    assert "visa_starts_after_entry" in shown["reason_codes"] and "visa_periods_incomplete" not in shown["reason_codes"]
    assert (shown["facts"]["here_from"], shown["facts"]["visa_from"]) == ("2015-07-01", "2021-08-15")


# ── the third year before ────────────────────────────────────────────────────
def test_the_third_year_before_decides_last_years_residency(client, root):
    # 2024: January 1 to May 10 = 131 days, 2023: December = 31, 2022: January 10 to May 30 = 141.
    # 131 + 31/3 + 141/6 = 164 5/6, so 2024 was a nonresident's and residency starts on January 10, 2025.
    periods = [period("H-1B", "2022-01-10", "2024-05-10"), period("O-1", "2025-01-10")]
    answers = Answers(client)
    shown = stay(answers, periods, "2022-01-10", trip("2022-05-30", "2023-12-01"), trip("2024-05-10", "2025-01-10"))
    assert outcome(shown) == ("dual_status", "dual_status", True)
    assert shown["facts"]["residency_starting_date"] == "2025-01-10"
    q = answers.question("presence")
    assert q["years"] == [2025, 2024, 2023, 2022] and q["computed"]["2022"]["days"] == 141
    # To June 30, 2022 it is 172 days and 2024 comes to 170. That is close enough to 183 for the engine to ask for a
    # recount, or for the form filed for 2024, which settles it.
    shown = answers.say("presence", {"trips": [trip("2022-06-30", "2023-12-01"), trip("2024-05-10", "2025-01-10")],
                                     "no_trips": False, "day_counts": {}})["conclusion"]
    assert not shown["definitive"] and answers.question("presence")["computed"]["2022"]["days"] == 172
    shown = answers.say("filed_forms", {"2024": "1040-NR"})["conclusion"]
    assert outcome(shown) == ("dual_status", "dual_status", True)


def test_a_count_for_the_third_year_before_is_accepted(client):
    answers = Answers(client)
    stay(answers, [period("H-1B", "2022-01-10", "2024-05-10"), period("O-1", "2025-01-10")], "2022-01-10")
    counts = {"2025": 356, "2024": 131, "2023": 31}
    shown = answers.say("presence", {"trips": [], "no_trips": False, "day_counts": counts})["conclusion"]
    assert not shown["definitive"] and {"question": "presence", "person": "taxpayer", "year": 2022} in shown["missing"]
    assert answers.question("presence")["years"] == [2025, 2024, 2023, 2022]
    answers.say("presence", {"trips": [], "no_trips": False, "day_counts": {**counts, "2022": 172}})
    assert answers.question("presence")["value"]["day_counts"]["2022"] == 172
    assert {"question": "presence", "person": "taxpayer", "year": 2022} not in answers.conclusion["missing"]
    # A year no visa period touches is still not asked about.
    assert code(answers.put("presence", {"day_counts": {**counts, "2021": 5}})) == "invalid_request"


# ── the First-Year Choice ────────────────────────────────────────────────────
def test_the_first_year_choice_reads_the_next_years_days_so_far(client):
    # H-1B from October 1, 2025 with no day away: 92 days in 2025, and 355 days of 2026 by December 21.
    shown = stay(Answers(client), [f1("2022-08-20", "2025-09-30"), period("H-1B", "2025-10-01")], "2022-08-20")
    assert shown["status"] == "nonresident" and "first_year_choice_possible" in shown["reason_codes"]
    assert shown["facts"]["next_year_met"] is True


def test_the_first_year_choice_waits_or_is_ruled_out(root):
    # On March 1, 2026 there are 60 days so far. 60 + 92/3 is far under 183, and the year still can reach it.
    early = client_for(root, today=lambda: date(2026, 3, 1))
    periods = [f1("2022-08-20", "2025-09-30"), period("H-1B", "2025-10-01")]
    shown = stay(Answers(early), periods, "2022-08-20")
    assert "first_year_choice_waits" in shown["reason_codes"] and "next_year_met" not in shown["facts"]
    # Never 31 days in a row on H-1B in 2025: three weeks here, three away, and so on.
    away = [trip("2025-10-20", "2025-11-05"), trip("2025-11-25", "2025-12-10"), trip("2025-12-28", "2026-01-10")]
    late = client_for(root.parent / "late", today=lambda: TODAY)
    shown = stay(Answers(late), periods, "2022-08-20", *away)
    assert shown["status"] == "nonresident" and shown["facts"]["counted"] >= 31
    assert "first_year_choice_not_open" in shown["reason_codes"]


# ── a citizen ────────────────────────────────────────────────────────────────
def test_a_citizen_with_a_past_visa_is_a_citizen(client):
    answers = Answers(client)
    stay(answers, [period("H-1B", "2012-10-01", "2016-05-01")], "2012-10-01")
    shown = answers.say("us_status", "citizen")["conclusion"]
    assert outcome(shown) == ("resident", "1040", True) and shown["reason_codes"] == ["us_citizen"]


def test_a_citizen_with_a_visa_today_is_asked_which_holds(client):
    answers = Answers(client)
    stay(answers, [period("H-1B", "2022-10-01")], "2022-10-01")
    shown = answers.say("us_status", "citizen")["conclusion"]
    assert outcome(shown) == ("undetermined", "undetermined", False) and shown["reason_codes"] == ["citizen_with_visa"]
    assert [m["question"] for m in shown["missing"]] == ["us_status", "visa_periods"]
    assert answers.question("visa_periods") is not None


# ── "I don't know" keeps the rows ────────────────────────────────────────────
def test_i_dont_know_keeps_the_rows_for_later(client, root):
    answers = Answers(client)
    periods = [f1("2021-08-20", "2025-09-30"), period("H-1B", "2025-10-01")]
    stay(answers, periods, "2021-08-20", trip("2024-12-10", "2025-01-20"))
    states = {"lived": [{"state": "CA", "start": "2025-01-01", "end": None}], "worked": [], "no_us_home": False, "no_us_work": False}
    answers.say("state_periods", states)
    whole = json.loads((root / "2025" / "profile.json").read_text(encoding="utf-8"))
    before = {q: answers.question(q)["value"] for q in ("visa_periods", "presence", "state_periods")}
    for question in before:
        answers.say(question, state="unknown")
        assert (answers.question(question)["state"], answers.question(question)["value"]) == ("unknown", None)
    # Nobody reads the rows while the answer is "I don't know".
    stored = json.loads((root / "2025" / "profile.json").read_text(encoding="utf-8"))
    assert "visa_timeline" not in stored["immigration"] and "state_footprint" not in stored
    for question, value in before.items():
        answers.say(question, state="clear")
        assert (answers.question(question)["state"], answers.question(question)["value"]) == ("answered", value)
    assert json.loads((root / "2025" / "profile.json").read_text(encoding="utf-8")) == whole
    answers.say("visa_periods", state="clear")  # a clear without "I don't know" before it does clear
    assert answers.question("visa_periods")["state"] == "open"


def test_rows_that_no_longer_fit_come_back_with_the_problem(client):
    answers = Answers(client)
    stay(answers, [period("H-1B", "2022-10-01")], "2022-10-01", trip("2023-02-01", "2023-03-01"))
    answers.say("presence", state="unknown")
    answers.say("first_entry", "2023-06-01")
    answers.say("presence", state="clear")
    q = answers.question("presence")
    assert q["value"]["trips"] and "trip_before_first_entry" in [n["code"] for n in q["notes"]]
    assert answers.conclusion["status"] == "undetermined"


# ── what an entered W-2 already says ─────────────────────────────────────────
def test_an_entered_w2_is_not_asked_about_again(client):
    answers = Answers(client)
    answers.say("us_status", "citizen")

    def enter(**boxes):
        made = client.post(f"{answers.url}/documents", headers=WRITE, json={
            "kind": "W-2", "owner": "taxpayer", "payer": "Example LLC", "boxes": {"1": "68000", "2": "6800", **boxes}})
        assert made.status_code == 201, made.text
        answers.read()

    enter(**{"14a": "CA SDI 480"})
    assert answers.question("w2_box14") is None and answers.question("hsa_coverage") is None
    enter(**{"12a": "W 1,200.00"})
    assert answers.question("w2_box14") is None
    hsa = answers.question("hsa_coverage")
    assert hsa["needed"] and hsa["variant"] == "code_w"
    answers.say("hsa_coverage", "January to December, self-only")
    assert not answers.question("hsa_coverage")["needed"]


# ── damaged files ────────────────────────────────────────────────────────────
@pytest.mark.parametrize(("name", "text"), [
    ("meta.json", "{"), ("meta.json", "[]"), ("interview.json", '{"schema": 1, "presence": {"taxpayer": {"written": {"days_in_us": {"2025": 5}}}}}'),
    ("interview.json", '{"schema": 1, "presence": {"taxpayer": {"day_counts": {"soon": 5}}}}'),
    ("interview.json", '{"schema": 1, "presence": {"taxpayer": {"first_day": "2025-02-31"}}}'),
    ("interview.json", '{"schema": 1, "green_card_since": {"spouse": "June"}}'),
])
def test_a_damaged_file_answers_alike_on_reading_and_writing(client, root, name, text):
    answers = Answers(client)
    answers.say("us_status", "neither")
    # The id of a return comes from meta.json, so the damage is done first and the id read after it.
    (root / "2025" / name).write_text(text, encoding="utf-8")
    row, = client.get("/api/returns").json()
    answers.url = f"/api/returns/{row['id']}"
    got = [client.get(f"{answers.url}/interview"), answers.put("us_status", "citizen")]
    assert [(r.status_code, code(r)) for r in got] == [(409, "answers_damaged")] * 2
    assert (root / "2025" / name).read_text(encoding="utf-8") == text
