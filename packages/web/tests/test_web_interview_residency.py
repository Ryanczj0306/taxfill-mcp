"""The questionnaire's residency answers, case by case.

Each case is answered through HTTP. Its expected outcome is worked by hand from IRS Pub. 519 (2025), chapter 1, and is
written beside the case; the same facts are also written straight into a profile and given to ``classify_person``, so the
page, the engine and the publication are three separate witnesses.

The rules used (Pub 519 ch. 1): the test is 31 days in the year and 183 weighted days over three years (all of this
year's, 1/3 of last year's, 1/6 of the year before); a student on F, J, M or Q does not count days in up to 5 calendar
years, any part of a year being a year; a teacher or trainee does not in 2 of the last 6 years; residency starts on the
first day present in the year, or the first day as a green-card holder, for someone who was not a resident the year
before.
"""
from __future__ import annotations

import json
from datetime import date

import pytest
from web_client import Answers, client_for

from taxfill_core.residency_profile import classify_person, prior_year_form, prior_year_resident
from taxfill_core.schemas.profile import Profile

TODAY = date(2026, 12, 21)
SAID = {"kind": "user_stated"}


@pytest.fixture
def client(tmp_path):
    return client_for(tmp_path / "ws", today=lambda: TODAY)


def period(status, start, end=None, activity=None):
    return {"status": status, "activity": activity, "start": start, "end": end}


def stay(answers, periods, entry, trips=(), person="taxpayer", **counts):
    answers.say("us_status", "neither", person=person)
    answers.say("visa_periods", periods, person=person)
    answers.say("first_entry", entry, person=person)
    answers.say("presence", {"trips": list(trips), "no_trips": not trips,
                             "day_counts": {k.strip("y"): v for k, v in counts.items()}}, person=person)
    return answers.conclusion if person == "taxpayer" else answers.conclusion["spouse"]


def by_hand(year, timeline, entry, days, first_day=None, us_person=False, lpr_start=None, forms=None):
    """classify_person on a profile written here, not by the questionnaire."""
    def leaf(value):
        return {"value": value, "provenance": SAID}

    profile = Profile.model_validate({
        "identity": {"us_person": leaf(us_person), **({"lpr_start": leaf(lpr_start)} if lpr_start else {})},
        "immigration": {
            "visa_timeline": [{"status": s, "start": a, "end": b, "provenance": SAID} for s, a, b in timeline],
            "first_us_entry": leaf(entry)},
        "residency_facts": {"days_in_us": {str(y): leaf(n) for y, n in days.items()},
                            "first_day_present": {str(year): leaf(first_day)} if first_day else {}},
        **({"prior_filings": {"return_forms": {str(y): leaf(f) for y, f in forms.items()}}} if forms else {}),
    })
    return classify_person(
        profile.immigration, profile.residency_facts, year, person=profile.identity,
        prior_year_resident=prior_year_resident(profile, year), prior_year_return_form=prior_year_form(profile, year))


def agree(shown, engine, *, status, form, start=None):
    """The page, the engine and the hand-worked answer."""
    assert (shown["status"], shown["return_form"], shown["definitive"]) == (status, form, True), shown
    assert engine.definitive and engine.return_form == form
    assert engine.classification == {"dual_status": "dual_status_candidate"}.get(status, status)
    assert shown["facts"].get("residency_starting_date") == engine.residency_starting_date
    if start is not None:
        assert engine.residency_starting_date == start
    assert shown["facts"]["exempt_years"] == [r.year for r in engine.exempt_years.records if r.exempt]
    assert shown["facts"]["weighted_days"] == engine.spt.weighted_days_exact
    assert shown["citations"] and all(c["url"].startswith("https://www.irs.gov/") for c in shown["citations"])
    assert not {"other_rule_applies", "not_settled_other"} & set(shown["reason_codes"])


def test_f1_since_2020_is_a_resident_in_2025(client):
    # 2020 to 2024 are the five calendar years, so all 365 days of 2025 count: resident. In the US on January 1, so all year.
    shown = stay(Answers(client), [period("F-1", "2020-08-20", activity="student")], "2020-08-20")
    engine = by_hand(2025, [("F-1", "2020-08-20", None)], "2020-08-20",
                     {2020: 134, 2021: 365, 2022: 365, 2023: 365, 2024: 366, 2025: 365}, "2025-01-01")
    agree(shown, engine, status="resident", form="1040")
    assert shown["facts"]["exempt_years"] == [2020, 2021, 2022, 2023, 2024] and shown["facts"]["counted"] == 365
    assert {"substantial_presence_met", "student_limit_reached", "resident_from_january_1"} <= set(shown["reason_codes"])
    # The limit has an exception, which nobody but the IRS decides. The page links the text of the publication.
    assert [c["title"] for c in shown["citations"] if "do not intend to reside permanently" in c["title"]]


def test_f1_since_2020_back_on_january_20_has_a_dual_status_year(client):
    # The same student, abroad from December 10, 2024 to January 20, 2025. January 20 to December 31 is 12 + 334 = 346
    # days, which meets the test, and residency starts on the first day present: January 20.
    answers = Answers(client)
    shown = stay(answers, [period("F-1", "2020-08-20", activity="student")], "2020-08-20",
                 [{"left": "2024-12-10", "returned": "2025-01-20"}])
    # In the US on January 1 to December 10, 2024: 366 - 21 = 345.
    engine = by_hand(2025, [("F-1", "2020-08-20", None)], "2020-08-20",
                     {2020: 134, 2021: 365, 2022: 365, 2023: 365, 2024: 345, 2025: 346}, "2025-01-20")
    agree(shown, engine, status="dual_status", form="dual_status", start="2025-01-20")
    assert {"dual_status_year", "first_day_after_january_1", "student_limit_reached"} <= set(shown["reason_codes"])
    # A dual-status return is its own outcome, with the bounds of what TaxFill can prepare.
    assert shown["supported"] is False
    assert shown["limits"]["tax_year"] == 2025 and shown["limits"]["inputs_open"] > 0


@pytest.mark.parametrize(("entry", "exempt"), [
    ("2021-08-20", [2021, 2022, 2023, 2024, 2025]),
    ("2022-08-20", [2022, 2023, 2024, 2025]),
])
def test_f1_since_2021_or_2022_is_a_nonresident_in_2025(client, entry, exempt):
    # 2025 is the fifth, or the fourth, calendar year: none of its days count.
    shown = stay(Answers(client), [period("F-1", entry, activity="student")], entry)
    days = {y: 366 if y == 2024 else 365 for y in range(int(entry[:4]) + 1, 2026)} | {int(entry[:4]): 134}
    days |= {y: 0 for y in (2023, 2024) if y not in days}
    agree(shown, by_hand(2025, [("F-1", entry, None)], entry, days, "2025-01-01"), status="nonresident", form="1040-NR")
    assert shown["facts"]["exempt_years"] == exempt and shown["facts"]["counted"] == 0
    assert {"substantial_presence_not_met", "student_days_exempt"} <= set(shown["reason_codes"])


def test_f1_since_2021_is_a_resident_in_2026(client):
    # 2026 is the sixth calendar year. By December 21 there are 355 days, already more than 183.
    answers = Answers(client, year=2026)
    shown = stay(answers, [period("F-1", "2021-08-20", activity="student")], "2021-08-20")
    engine = by_hand(2026, [("F-1", "2021-08-20", None)], "2021-08-20",
                     {2021: 134, 2022: 365, 2023: 365, 2024: 366, 2025: 365, 2026: 355}, "2026-01-01")
    agree(shown, engine, status="resident", form="1040")
    assert shown["facts"]["days"] == 355
    assert answers.question("presence")["computed"]["2026"]["through"] == "2026-12-21"


def test_change_to_h1b_on_october_1(client):
    # An F-1 student since 2021 is still within the five years. Only October 1 to December 31 counts: 92 days, under 183.
    shown = stay(Answers(client), [period("F-1", "2021-08-20", "2025-09-30", "student"), period("H-1B", "2025-10-01")],
                 "2021-08-20")
    engine = by_hand(2025, [("F-1", "2021-08-20", "2025-09-30"), ("H-1B", "2025-10-01", None)], "2021-08-20",
                     {2021: 134, 2022: 365, 2023: 365, 2024: 366, 2025: 365}, "2025-01-01")
    agree(shown, engine, status="nonresident", form="1040-NR")
    assert shown["facts"]["counted"] == 92 and "part_year_exempt" in shown["reason_codes"]


def test_the_same_change_after_the_five_years_does_not_split_the_year(client):
    # Since 2020 the five years are used up, so all of 2025 counts and the visa change starts nothing.
    shown = stay(Answers(client), [period("F-1", "2020-08-20", "2025-09-30", "student"), period("H-1B", "2025-10-01")],
                 "2020-08-20")
    engine = by_hand(2025, [("F-1", "2020-08-20", "2025-09-30"), ("H-1B", "2025-10-01", None)], "2020-08-20",
                     {2020: 134, 2021: 365, 2022: 365, 2023: 365, 2024: 366, 2025: 365}, "2025-01-01")
    agree(shown, engine, status="resident", form="1040")
    assert "status_change_does_not_split" in shown["reason_codes"]


def test_opt_and_stem_opt_are_still_f1(client):
    # OPT is work on F-1 status: the calendar years go on counting from 2021, and 2025 is the fifth.
    answers = Answers(client)
    shown = stay(answers, [period("F-1", "2021-08-20", "2024-06-30", "student"), period("F-1", "2024-07-01", "2025-06-30", "opt"),
                           period("F-1", "2025-07-01", activity="stem_opt")], "2021-08-20")
    engine = by_hand(2025, [("F-1", "2021-08-20", None)], "2021-08-20",
                     {2021: 134, 2022: 365, 2023: 365, 2024: 366, 2025: 365}, "2025-01-01")
    agree(shown, engine, status="nonresident", form="1040-NR")
    assert [p["activity"] for p in answers.question("visa_periods")["value"]] == ["student", "opt", "stem_opt"]


@pytest.mark.parametrize(("entry", "status", "form", "exempt"), [
    ("2024-09-01", "nonresident", "1040-NR", [2024, 2025]),  # the second of two years
    ("2023-09-01", "resident", "1040", [2023, 2024]),        # exempt in 2 of the 6 years before: 2025 counts
])
def test_j1_scholar(client, entry, status, form, exempt):
    answers = Answers(client)
    shown = stay(answers, [period("J-1", entry, activity="research_scholar")], entry)
    days = {2023: 122, 2024: 366} if entry[:4] == "2023" else {2023: 0, 2024: 122}
    agree(shown, by_hand(2025, [("J-1 research scholar", entry, None)], entry, days | {2025: 365}, "2025-01-01"),
          status=status, form=form)
    assert shown["facts"]["exempt_years"] == exempt
    assert ("scholar_limit_reached" if status == "resident" else "scholar_days_exempt") in shown["reason_codes"]


def test_j1_student_has_the_students_five_years(client):
    shown = stay(Answers(client), [period("J-1", "2023-09-01", activity="student")], "2023-09-01")
    agree(shown, by_hand(2025, [("J-1 student", "2023-09-01", None)], "2023-09-01", {2023: 122, 2024: 366, 2025: 365},
                         "2025-01-01"), status="nonresident", form="1040-NR")
    assert shown["facts"]["exempt_years"] == [2023, 2024, 2025]


def test_a_j1_without_its_program_is_not_guessed(client):
    shown = stay(Answers(client), [period("J-1", "2023-09-01")], "2023-09-01")
    assert (shown["status"], shown["return_form"]) == ("undetermined", "undetermined")
    assert "program_missing" in shown["reason_codes"]
    assert {"question": "visa_periods", "person": "taxpayer"} in shown["missing"]


def test_h1b_arrival_in_april(client):
    # April 10 to December 31 is 21 + 31 + 30 + 31 + 31 + 30 + 31 + 30 + 31 = 266 days, over 183: resident from April 10.
    shown = stay(Answers(client), [period("H-1B", "2025-04-10")], "2025-04-10")
    engine = by_hand(2025, [("H-1B", "2025-04-10", None)], "2025-04-10", {2023: 0, 2024: 0, 2025: 266}, "2025-04-10")
    agree(shown, engine, status="dual_status", form="dual_status", start="2025-04-10")
    assert shown["facts"]["days"] == 266
    assert {"dual_status_year", "arrived_in_year"} <= set(shown["reason_codes"])


def test_green_card_in_june(client):
    # An F-1 student since 2022 whose green card starts June 15: June 15 to December 31 is 200 counted days, and both the
    # day test and the green card start on June 15.
    answers = Answers(client)
    answers.say("us_status", "green_card")
    answers.say("green_card_since", "2025-06-15")
    answers.say("visa_periods", [period("F-1", "2022-08-20", "2025-06-14", "student")])
    answers.say("first_entry", "2022-08-20")
    shown = answers.say("presence", {"trips": [], "no_trips": True, "day_counts": {}})["conclusion"]
    engine = by_hand(2025, [("F-1", "2022-08-20", "2025-06-14")], "2022-08-20", {2022: 134, 2023: 365, 2024: 366, 2025: 365},
                     "2025-01-01", us_person=True, lpr_start="2025-06-15")
    agree(shown, engine, status="dual_status", form="dual_status", start="2025-06-15")
    assert {"green_card_test_met", "green_card_started_in_year"} <= set(shown["reason_codes"])


def test_green_card_from_before_the_year_and_its_missing_date(client):
    answers = Answers(client)
    shown = answers.say("us_status", "green_card")["conclusion"]
    assert shown["status"] == "undetermined" and shown["missing"] == [{"question": "green_card_since", "person": "taxpayer"}]
    assert answers.question("green_card_since")["needed"]
    shown = answers.say("green_card_since", "2019-03-01")["conclusion"]
    assert (shown["status"], shown["return_form"], shown["reason_codes"]) == ("resident", "1040", ["green_card_test_met"])


def test_a_citizen_with_a_recent_green_card_date_is_asked_which_holds(client):
    answers = Answers(client)
    answers.say("us_status", "green_card")
    answers.say("green_card_since", "2025-06-15")
    shown = answers.say("us_status", "citizen")["conclusion"]
    assert (shown["status"], shown["reason_codes"]) == ("undetermined", ["citizen_with_green_card_date"])
    assert answers.question("green_card_since")["value"] == "2025-06-15"
    assert answers.say("green_card_since", state="clear")["conclusion"]["reason_codes"] == ["us_citizen"]


def test_us_citizen(client):
    answers = Answers(client)
    shown = answers.say("us_status", "citizen")["conclusion"]
    assert (shown["status"], shown["return_form"], shown["definitive"]) == ("resident", "1040", True)
    assert shown["reason_codes"] == ["us_citizen"] and shown["missing"] == []
    # Nothing about visas or days is asked of a citizen.
    assert not [q["id"] for q in answers.page["questions"] if q["id"] in ("visa_periods", "first_entry", "presence")]


def test_missing_days_give_no_answer(client):
    answers = Answers(client)
    answers.say("us_status", "neither")
    answers.say("visa_periods", [period("H-1B", "2024-10-01")])
    answers.say("first_entry", "2024-10-01")
    for shown in (answers.conclusion, answers.say("presence", state="unknown")["conclusion"]):
        assert (shown["status"], shown["return_form"], shown["definitive"]) == ("undetermined", "undetermined", False)
        assert "days_missing" in shown["reason_codes"]
        assert {"question": "presence", "person": "taxpayer", "year": 2025} in shown["missing"]
    assert answers.question("presence")["state"] == "unknown" and not answers.question("presence")["needed"]


def test_a_year_still_running_can_change_the_answer(client):
    # H-1B from July 5, 2026: by December 21 that is 170 days, and staying to December 31 makes it 180, under 183 either
    # way. From July 1 it is 174 now and 184 at the end of the year: no answer yet, unless the year's total is given.
    answers = Answers(client, year=2026)
    shown = stay(answers, [period("H-1B", "2026-07-05")], "2026-07-05")
    assert (shown["status"], shown["facts"]["days"]) == ("nonresident", 170)
    answers = Answers(client_for(client.app.state.library.root.parent / "other", today=lambda: TODAY), year=2026)
    shown = stay(answers, [period("H-1B", "2026-07-01")], "2026-07-01")
    assert (shown["status"], shown["return_form"], shown["facts"]["days"]) == ("undetermined", "undetermined", 174)
    assert "year_not_over" in shown["reason_codes"]
    assert {"question": "presence", "person": "taxpayer", "year": 2026} in shown["missing"]
    shown = answers.say("presence", {"trips": [], "no_trips": True, "day_counts": {"2026": 184}})["conclusion"]
    assert shown["status"] == "dual_status"
    # In May, 112 days are far under 183; the engine alone calls that a nonresident.
    answers = Answers(client_for(client.app.state.library.root.parent / "may", today=lambda: date(2026, 5, 1)), year=2026)
    shown = stay(answers, [period("H-1B", "2026-01-10")], "2026-01-10")
    assert shown["facts"]["days"] == 112
    assert by_hand(2026, [("H-1B", "2026-01-10", None)], "2026-01-10", {2024: 0, 2025: 0, 2026: 112}).definitive
    assert (shown["status"], shown["definitive"]) == ("undetermined", False)


def test_facts_that_contradict_each_other(client):
    # A nonresident by the days (exempt student since 2022) who filed last year as a resident: Pub 519 gives a resident of
    # last year January 1 as the start, so the two cannot both hold and the page gives no answer.
    answers = Answers(client)
    stay(answers, [period("F-1", "2022-08-20", activity="student")], "2022-08-20")
    shown = answers.say("filed_forms", {"2024": "1040"})["conclusion"]
    engine = by_hand(2025, [("F-1", "2022-08-20", None)], "2022-08-20", {2022: 134, 2023: 365, 2024: 366, 2025: 365},
                     "2025-01-01", forms={2024: "1040"})
    assert not engine.definitive
    assert (shown["status"], shown["return_form"]) == ("undetermined", "undetermined")
    assert "prior_year_contradiction" in shown["reason_codes"]
    assert {"question": "filed_forms", "person": "taxpayer", "year": 2024} in shown["missing"]


def test_resident_married_to_a_nonresident(client):
    # H-1B since 2022 is a resident in 2025; the spouse, never in the US, has no day to count and is a nonresident.
    answers = Answers(client)
    stay(answers, [period("H-1B", "2022-10-01")], "2022-10-01")
    answers.say("marital_status", "married")
    answers.say("us_status", "neither", person="spouse")
    assert answers.conclusion["spouse"]["status"] == "undetermined"
    answers.say("ever_in_us", False, person="spouse")
    shown = answers.conclusion
    assert (shown["status"], shown["return_form"]) == ("resident", "1040")
    assert (shown["spouse"]["status"], shown["spouse"]["definitive"]) == ("nonresident", True)
    assert "never_in_us" in shown["spouse"]["reason_codes"]
    # The IRC 6013(g) choice is described as possible and nothing is recorded.
    assert shown["joint"] == {"state": "open", "reasons": [], "earlier": False, "made": False, "statement_open": False,
                              "extend_by": None, "family_alone": [], "options": [
        {"section": "g", "first_year_choices": [], "names": ["spouse"], "met": True, "day": None}]}
    stored = json.loads((client.app.state.library.root / "2025" / "profile.json").read_text(encoding="utf-8"))
    assert stored["residency_facts"]["days_in_us"] and "section_6013_election" not in stored["residency_facts"]


def test_a_choice_of_an_earlier_year_goes_on(client):
    """F-1 since 2022, married to a citizen, and the 2024 return was a joint Form 1040 with the choice to treat both as
    residents. Instructions for Form 1040 (2025), p. 13: "This choice remains in effect in subsequent years until
    terminated." So the student's own nonresidence no longer names the form, and no other form is named either."""
    answers = Answers(client)
    own = stay(answers, [period("F-1", "2022-08-20", activity="student")], "2022-08-20")
    assert (own["status"], own["return_form"], own["definitive"]) == ("nonresident", "1040-NR", True)
    answers.say("marital_status", "married")
    answers.say("us_status", "citizen", person="spouse")
    answers.say("filed_forms", {"2024": "1040_with_6013_election", "2023": "1040-NR", "2022": "1040-NR"})
    shown = answers.conclusion
    assert (shown["status"], shown["return_form"], shown["definitive"]) == ("undetermined", "undetermined", False)
    assert shown["reason_codes"][0] == "section_6013_election_continues"
    assert "student_days_exempt" in shown["reason_codes"]                       # what the days alone say is still told
    assert (shown["joint"]["state"], shown["joint"]["earlier"]) == ("not_settled", True)  # which choice, and whether it ended
    assert any("remains in effect" in c["title"] for c in shown["citations"])
    assert (shown["missing"], shown["limits"]) == ([], None)
    # A plain Form 1040-NR in between leaves nothing that could go on, and neither does a divorce.
    answers.say("filed_forms", {"2024": "1040-NR", "2023": "1040_with_6013_election", "2022": "1040-NR"})
    assert answers.conclusion["return_form"] == "1040-NR"
    answers.say("filed_forms", {"2024": "1040_with_6013_election", "2023": "1040-NR", "2022": "1040-NR"})
    answers.say("marital_status", "unmarried")
    assert answers.conclusion["return_form"] == "1040-NR"


def test_a_spouse_with_a_visa_is_classified_on_their_own_facts(client):
    answers = Answers(client)
    answers.say("us_status", "citizen")
    answers.say("marital_status", "married")
    # On F-1 since 2023: 2025 is the third calendar year, so no day counts.
    shown = stay(answers, [period("F-1", "2023-08-20", activity="student")], "2023-08-20", person="spouse")
    engine = by_hand(2025, [("F-1", "2023-08-20", None)], "2023-08-20", {2023: 134, 2024: 366, 2025: 365}, "2025-01-01")
    agree(shown, engine, status="nonresident", form="1040-NR")
    assert answers.conclusion["reason_codes"] == ["us_citizen"]
    assert [o["section"] for o in answers.conclusion["joint"]["options"]] == ["g"]


def test_nothing_is_lost_when_the_app_restarts_between_answers(tmp_path):
    def restarted(row_id=None):
        return Answers(client_for(tmp_path / "ws", today=lambda: TODAY), row_id=row_id)

    answers = restarted()
    for question, value in (
        ("us_status", "neither"), ("citizenship", "IN"),
        ("visa_periods", [period("F-1", "2020-08-20", activity="student")]), ("first_entry", "2020-08-20"),
        ("presence", {"trips": [{"left": "2024-12-10", "returned": "2025-01-20"}], "no_trips": False, "day_counts": {}}),
        ("marital_status", "unmarried"), ("filed_forms", {"2024": "1040-NR", "2023": "unknown"}),
    ):
        said = answers.say(question, value)
        answers = restarted(answers.id)
        assert answers.page == said
        assert answers.question(question)["value"] == value
    assert answers.conclusion["status"] == "dual_status"
