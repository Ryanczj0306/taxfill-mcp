"""A return of a year that is not over, and a pay stub in place of the Form W-2 (compute/paystubs.py). Invented data.

``test_every_pay_day_of_the_year`` has a payroll calendar of its own: whatever pay stub of the year is at hand, the projected
form is the sum of the checks that are paid in the year."""
from datetime import date, timedelta
from decimal import Decimal

import hand_cases
import pytest
from test_compute_facts import W2, alien, plain, plain_2026, said

from taxfill_core.checkup import known_facts
from taxfill_core.compute import paystubs, w2
from taxfill_core.compute.models import FactDocument, Problem
from taxfill_core.compute_return import compute_return, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.return_answers import ReturnAnswerError, return_questions, save_return_answer
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace

NOW, FEBRUARY = date(2026, 12, 23), date(2027, 2, 1)
TOLD = {"kind": "user_stated"}
STUB = {"pay_date": "2026-12-15", "gross_current": "4000.00", "gross_ytd": "92000.00",
        "federal_withholding_current": "550.00", "federal_withholding_ytd": "12650.00"}
GOES_ON = {"job_goes_on": True, "pay_frequency": "semimonthly"}


@pytest.fixture
def saved(tmp_path):
    def run(profile, interview, kind="W-2", year=2026, **boxes):
        ws = Workspace.open(tmp_path, year)
        ws.save_answers(profile=profile, interview=interview, expected_revision=None)
        return ws, create_document(ws, kind=kind, payer="Example Co", boxes=boxes).id
    return run


# ── a year that is not over ──────────────────────────────────────────────────
def test_the_year_goes_on_as_it_is(saved):
    ws, _ = saved(*plain_2026(), **W2)
    running, over = (facts_from_workspace(ws, today=day) for day in (NOW, FEBRUARY))
    assert running.problems == over.problems == []
    notes = [(n.code, n.params) for n in compute_return(running.facts).notes]
    assert notes[0] == ("year_not_over_yet", {"until": "2026-12-31"})
    one, two = compute_return(running.facts), compute_return(over.facts)
    assert one.forms == two.forms and one.outcome == two.outcome and one.notes[1:] == two.notes


@pytest.mark.parametrize("trips, status", [
    ([], "dual_status"),  # here since July 2: 62 days until today, and 183 with the rest of the year
    ([("2026-10-01", None)], "nonresident"),  # leaves for good after 92
    ([("2026-10-01", "2026-12-01")], "nonresident"),  # sixty full days away
])
def test_someone_here_today_stays_but_for_the_trips_on_record(saved, trips, status):
    profile, interview = plain_2026()
    alien(profile, interview, [("H-1B", None, "2026-07-02", None)], trips)
    ws, _ = saved(profile, interview, **W2)
    assert known_facts(ws, today=date(2026, 9, 1)).residency.status == status


def test_a_change_of_status_that_is_still_to_come(saved):
    profile, interview = plain_2026()
    alien(profile, interview, [("F-1", "student", "2024-08-10", "2026-12-28"), ("H-1B", None, "2026-12-29", None)])
    ws, _ = saved(profile, interview, **W2)
    found = known_facts(ws, today=NOW)
    assert found.residency.statuses_in_year == ["F-1", "H-1B"] and found.residency.status == "nonresident"
    assert "year_not_over" not in {p.code for p in found.problems}


# ── what the form is worked from ─────────────────────────────────────────────
def stub(id_="s1", payer="Example Co", owner="taxpayer", **boxes):
    """A pay stub like STUB; a box given as None is empty."""
    return FactDocument(id=id_, kind="paystub", owner=owner, payer=payer, boxes={k: v for k, v in {**STUB, **boxes}.items() if v is not None})


def form(id_="w1", payer="Example Co"):
    return FactDocument(id=id_, kind="W-2", owner="taxpayer", payer=payer, boxes={"1": "50000.00", "2": "5000.00"})


def about(id_="s1", **answers):
    return {f"{id_}.{question}": value for question, value in answers.items()}


def stand_in(*documents, answers=None, today=NOW, profile=None, unknown=()):
    out, problems, notes = paystubs.stand_in(profile or Profile(), list(documents), answers or {}, unknown, 2026, today)
    return out, [(p.code, p.params) for p in problems], {n.code: n.params["pay_days"] for n in notes}


def numbered(d):
    return {name: value for name, value in d.boxes.items() if name[0].isdigit()}


def projected(*documents, **more):
    """The boxes of the one form that comes out, with nothing open."""
    (d,), problems, _ = stand_in(*documents, **more)
    assert problems == []
    return numbered(d)


def test_the_boxes_of_the_form():
    """One check to come. Gross pay 96,000; to a plan 4,800, to a Roth account 960, health premiums 1,920, a health FSA 480,
    a dependent care FSA 1,200 and a train card 720. Boxes 3 and 5: 96,000 - 4,320 = 91,680, 6.2% and 1.45% of it 5,684.16 and
    1,329.36; box 1: 91,680 - 4,800 = 86,880. The Roth part is taxed (Instructions for Forms W-2 and W-3 (2026), pp. 17-22)."""
    each = {"pretax_401k": 200, "roth_401k": 40, "section_125": 80, "health_fsa": 20, "dependent_care_fsa": 50, "commuter": 30,
            "state_withholding": 210}
    boxes = {f"{name}_{when}": f"{amount * times}.00" for name, amount in each.items() for when, times in (("current", 1), ("ytd", 23))}
    assert projected(stub(**boxes), answers=about(**GOES_ON)) == {
        "1": "86880.00", "2": "13200.00", "3": "91680.00", "4": "5684.16", "5": "91680.00", "6": "1329.36",
        "10": "1200.00", "12a": "D 4800.00", "12b": "AA 960.00", "17": "5040.00"}


def test_a_plan_of_a_school_or_a_hospital():
    """The same check to come, with a 403(b): 4,800 before tax are not in box 1 and are in 3 and 5, 960 of Roth are in all
    three. Box 12 has codes E and BB for them (Instructions for Forms W-2 and W-3 (2026), pp. 17, 21 and 22)."""
    boxes = {f"{name}_{when}": f"{amount * times}.00" for name, amount in (("pretax_403b", 200), ("roth_403b", 40))
             for when, times in (("current", 1), ("ytd", 23))}
    assert projected(stub(**boxes), answers=about(**GOES_ON)) == {
        "1": "91200.00", "2": "13200.00", "3": "96000.00", "4": "5952.00", "5": "96000.00", "6": "1392.00",
        "12d": "E 4800.00", "12e": "BB 960.00"}


@pytest.mark.parametrize("id_", [id_ for id_ in hand_cases.ids(2026) if id_[:3] in ("e20", "e21")])
def test_the_forms_worked_by_hand(id_, tmp_path):
    """By somebody who had not seen the program; the returns with them are in test_hand_cases_2026.py."""
    case = hand_cases.load(id_)
    (paper,) = hand_cases.settle(case, tmp_path)[0].facts.documents
    expected = case["expected"]["projected_w2"]
    (plan,) = expected.pop("box_12")
    assert numbered(paper) == {name.removeprefix("box_"): f"{amount:.2f}" for name, amount in expected.items()} | {
        "12a": f"{plan['code']} {plan['amount']:.2f}"}


@pytest.mark.parametrize("change, answers, wages, withheld", [
    ({}, GOES_ON, 96000, 13200),
    # from the middle of the year: 13 checks to come
    ({"pay_date": "2026-06-15", "gross_ytd": "44000.00", "federal_withholding_ytd": "6050.00"}, GOES_ON, 96000, 13200),
    # a job that ended before the check on the pay stub, between two checks, and on a pay day
    ({"pay_date": "2026-08-31", "gross_ytd": "64000.00", "federal_withholding_ytd": "8800.00"},
     {"job_goes_on": False, "job_last_day": date(2026, 8, 28)}, 64000, 8800),
    ({"pay_date": "2026-08-31", "gross_ytd": "64000.00", "federal_withholding_ytd": "8800.00"},
     {"job_goes_on": False, "job_last_day": date(2026, 9, 20), "pay_frequency": "semimonthly"}, 72000, 9900),
    ({"pay_date": "2026-08-31", "gross_ytd": "64000.00", "federal_withholding_ytd": "8800.00"},
     {"job_goes_on": False, "job_last_day": date(2026, 9, 15), "pay_frequency": "semimonthly"}, 68000, 9350),
    # a bonus of 10,000 in this check: the others had 88,000 with 12,100 withheld, 13.75%
    ({"gross_current": "14000.00", "gross_ytd": "102000.00", "federal_withholding_current": "2750.00", "federal_withholding_ytd": "14850.00"},
     {**GOES_ON, "usual_gross_pay": Decimal("4000.00")}, 106000, 15400),
    # the first check of a new job: its own shares, for a usual pay that is higher
    ({"gross_current": "1000.00", "gross_ytd": "1000.00", "federal_withholding_current": "80.00", "federal_withholding_ytd": "80.00"},
     {**GOES_ON, "usual_gross_pay": Decimal("2000.00")}, 3000, 240),
    # leave without pay until the year ends
    ({"gross_current": "0.00", "federal_withholding_current": "0.00"}, {**GOES_ON, "usual_gross_pay": Decimal("0.00")}, 92000, 12650),
    # the last pay stub of the year needs no answer, and nothing of the period
    ({"pay_date": "12/31/2026", "gross_current": None, "gross_ytd": "96000.00", "federal_withholding_current": None,
      "federal_withholding_ytd": "13200.00"}, {}, 96000, 13200),
])
def test_the_year_from_one_pay_stub(change, answers, wages, withheld):
    boxes = projected(stub(**change), answers=about(**answers))
    assert (boxes["1"], boxes["2"]) == (f"{wages}.00", f"{withheld}.00")


@pytest.mark.parametrize("day, checks, answers, asked", [
    ("2026-12-15", 23, {}, ["job_goes_on", "pay_frequency"]),
    ("2026-12-15", 23, {"job_goes_on": False}, ["job_last_day", "pay_frequency"]),
    ("2026-12-18", 26, {"job_goes_on": True, "pay_frequency": "biweekly"}, ["last_pay_day"]),  # January 1 is a Friday
    ("2026-12-17", 26, {"job_goes_on": True, "pay_frequency": "biweekly"}, []),  # December 31 is a Thursday
    ("2026-12-24", 52, {"job_goes_on": True, "pay_frequency": "weekly"}, ["last_pay_day"]),  # a Thursday, or for Christmas Day
    ("2026-12-25", 26, {"pay_frequency": "biweekly"}, []),  # the next is January 8, 2027, whatever becomes of the job
    ("2026-10-30", 10, {"job_goes_on": True, "pay_frequency": "monthly"}, ["last_pay_day"]),  # for October 31 or November 1
    ("2026-11-30", 11, {"job_goes_on": True, "pay_frequency": "monthly"}, []),
    ("2026-12-15", 20, GOES_ON, ["usual_gross_pay"]),  # 80,000 so far, and 23 checks of 4,000 would be 92,000
    ("2026-12-15", 24, GOES_ON, []),  # 4% off
])
def test_only_what_a_figure_hangs_on_is_asked(day, checks, answers, asked):
    _, problems, _ = stand_in(stub(pay_date=day, gross_ytd=f"{checks * 4000}.00"), answers=about(**answers))
    assert problems == [("question_open", {"question": q, "person": "s1"}) for q in asked]


@pytest.mark.parametrize("final, wages", [(date(2026, 12, 31), 108000), (date(2026, 12, 18), 104000)])
def test_the_last_pay_day_decides_what_new_year_leaves_open(final, wages):
    paper = stub(pay_date="2026-12-18", gross_ytd="104000.00")
    answers = about(job_goes_on=True, pay_frequency="biweekly", last_pay_day=final)
    assert projected(paper, answers=answers)["1"] == f"{wages}.00"
    for wrong in (date(2026, 12, 17), date(2027, 1, 4)):
        assert stand_in(paper, answers={**answers, "s1.last_pay_day": wrong})[1] == [
            ("facts_contradict", {"questions": ["last_pay_day"], "person": "s1"})]


@pytest.mark.parametrize("change, found", [
    ({"federal_withholding_ytd": None}, [("document_box_missing", {"document_id": "s1", "box": "federal_withholding_ytd"})]),
    ({"pay_date": None}, [("document_box_missing", {"document_id": "s1", "box": "pay_date"})]),
    ({"pay_date": "last Friday"}, [("box_not_readable", {"document_id": "s1", "box": "pay_date"})]),
    ({"pay_date": "2025-12-15"}, [("paystub_of_another_year", {"document_id": "s1", "year": 2026})]),
    ({"pretax_401k_ytd": "4600.00"}, [("document_box_missing", {"document_id": "s1", "box": "pretax_401k_current"})]),
    ({"section_125_current": "80.00"}, [("document_box_missing", {"document_id": "s1", "box": "section_125_ytd"})]),
    ({"pretax_401k_current": "200.00", "pretax_401k_ytd": "20.00"},
     [("facts_contradict", {"document_id": "s1", "boxes": ["pretax_401k_current", "pretax_401k_ytd"]})]),
    ({"pretax_401k_current": "0.00", "pretax_401k_ytd": "90000.00"},
     [("facts_contradict", {"document_id": "s1", "boxes": ["gross_ytd", "federal_withholding_ytd", "pretax_401k_ytd"]})]),
    ({"gross_ytd": "-92000.00"}, None),
])
def test_what_a_pay_stub_lacks(change, found):
    _, problems, _ = stand_in(stub(**change), answers=about(**GOES_ON))
    assert problems == found if found is not None else ("negative_amount", {"document_id": "s1", "box": "gross_ytd"}) in problems


def test_a_rhythm_of_its_own_is_refused():
    assert stand_in(stub(), answers=about(job_goes_on=True, pay_frequency="other"))[1] == [("pay_schedule_not_covered", {"document_id": "s1"})]


# ── the taxes for Social Security and Medicare, and the plan ─────────────────
def student(until=None):
    return Profile.model_validate({"immigration": {"visa_timeline": [
        {"status": "F-1", "sub_status": "student", "start": "2024-08-10", "end": until, "provenance": TOLD}]}})


def test_the_pay_of_a_student():
    """Often without the two taxes (IRC 3121(b)(19)), so the rates say nothing: the pay stub has to."""
    answers = about(**GOES_ON)
    assert stand_in(stub(), answers=answers, profile=student())[1] == [
        ("document_box_missing", {"document_id": "s1", "box": f"{tax}_ytd"}) for tax in ("social_security", "medicare")]
    assert stand_in(stub(), answers=answers, profile=student("2025-12-31"))[1] == []
    none = projected(stub(social_security_ytd="0.00", medicare_ytd="0.00"), answers=answers, profile=student())
    assert [none[n] for n in "3456"] == ["0.00"] * 4 and none["1"] == "96000.00"
    # H-1B from October 1: withheld on 5 checks so far, 20,000, and on the one to come
    since = projected(stub(social_security_ytd="1240.00", medicare_ytd="290.00"), answers=answers, profile=student("2026-09-30"))
    assert [since[n] for n in "3456"] == ["24000.00", "1488.00", "24000.00", "348.00"]


def test_a_spouses_status_is_the_spouses():
    profile = Profile.model_validate({"household": {"spouse": student().model_dump(mode="json", include={"immigration"})}})
    assert stand_in(stub(), answers=about(**GOES_ON), profile=profile)[1] == []
    assert len(stand_in(stub(owner="spouse"), answers=about(**GOES_ON), profile=profile)[1]) == 2


def test_high_pay():
    """288,000 in the year. Social Security stops at 184,500 (11,439.00), and Medicare has 0.9% more over 200,000:
    4,176.00 + 792.00."""
    change = {"gross_current": "12000.00", "gross_ytd": "276000.00", "federal_withholding_current": "2500.00", "federal_withholding_ytd": "57500.00"}
    for typed in ({}, {"social_security_ytd": "11439.00", "medicare_ytd": "4686.00"}):
        boxes = projected(stub(**change, **typed), answers=about(**GOES_ON))
        assert [boxes[n] for n in "123456"] == ["288000.00", "60000.00", "184500.00", "11439.00", "288000.00", "4968.00"]


@pytest.mark.parametrize("born, plan", [("1990-05-05", 24500), ("1970-05-05", 25500), (None, 24500)])
def test_a_plan_takes_no_more_than_the_limit(born, plan):
    """23,500 so far and 2,000 a check. The limit of 2026 is 24,500, and 32,500 from age 50 on (IRC 402(g), 414(v))."""
    answers = about(**GOES_ON) | ({"taxpayer.birth_date": date.fromisoformat(born)} if born else {})
    boxes = projected(stub(pretax_401k_current="2000.00", pretax_401k_ytd="23500.00"), answers=answers)
    assert boxes["12a"] == f"D {plan}.00" and boxes["1"] == f"{96000 - plan}.00" and boxes["5"] == "96000.00"
    half = projected(stub(pretax_401k_current="1000.00", pretax_401k_ytd="11750.00", roth_401k_current="1000.00", roth_401k_ytd="11750.00"),
                     answers=answers)
    assert (half["12a"], half["12b"]) == (f"D {plan // 2}.00", f"AA {plan // 2}.00")


# ── several papers ───────────────────────────────────────────────────────────
def ids(*documents, **more):
    out, problems, notes = stand_in(*documents, **more)
    return [d.id for d in out], problems, [*notes.get("projected_from_paystub", [])]


def test_two_jobs():
    answers = {**about("s1", **GOES_ON), **about("s2", job_goes_on=False, job_last_day=date(2026, 6, 30)), "s1+s2.same_job": False}
    first = stub("s2", "Other Co", pay_date="2026-06-30", gross_ytd="12000.00", federal_withholding_ytd="1500.00")
    out, problems, _ = stand_in(stub("s1"), first, answers=answers)
    assert problems == [] and [(d.payer, d.boxes["1"]) for d in out] == [("Example Co", "96000.00"), ("Other Co", "12000.00")]


def test_the_latest_pay_stub_has_the_earlier_ones():
    june = stub("s1", "EXAMPLE CO.", pay_date="2026-06-30", gross_ytd="48000.00", federal_withholding_ytd="6600.00")
    for papers in ((june, stub("s2")), (stub("s2"), june)):
        assert ids(*papers, answers=about("s2", **GOES_ON)) == (["s2"], [], ["s2"])
    of_january = stub("s3", pay_date="2027-01-15", gross_ytd="4000.00", federal_withholding_ytd="550.00")
    assert ids(of_january, stub("s2"), answers=about("s2", **GOES_ON)) == (["s2"], [], ["s2"])
    # Another payroll service began to count anew: the year to date is not the year's.
    anew = stub("s2", gross_ytd="44000.00", federal_withholding_ytd="6050.00")
    assert ("facts_contradict", {"document_id": "s2", "boxes": ["gross_ytd"]}) in stand_in(june, anew, answers=about("s2", **GOES_ON))[1]


def test_the_form_takes_the_place_of_the_pay_stub():
    assert ids(stub(), form(payer="EXAMPLE CO.")) == (["w1"], [], [])
    assert ids(stub(pay_date="2027-01-15"), form()) == (["w1"], [], [])


def test_one_job_under_two_names_is_never_counted_twice():
    asked = ("question_open", {"question": "same_job", "person": "s1+w1"})
    legal = form(payer="Example Holdings LLC")
    assert ids(stub(), legal) == (["w1"], [asked], [])  # and nothing else about this pay stub yet
    assert ids(stub(), legal, unknown=["s1+w1.same_job"])[1] == [("question_unknown", asked[1])]
    assert ids(stub(), legal, form("w2", "Third Co"), answers={"s1+w1.same_job": True}) == (["w1", "w2"], [], [])
    assert ids(stub(), legal, answers={"s1+w1.same_job": False, **about(**GOES_ON)}) == (["s1", "w1"], [], ["s1"])
    earlier = stub("s0", "Example", pay_date="2026-06-30")
    assert ids(earlier, stub(), answers=about(**GOES_ON)) == (["s1"], [("question_open", {"question": "same_job", "person": "s0+s1"})], ["s1"])
    assert ids(earlier, stub(), answers={**about(**GOES_ON), "s0+s1.same_job": True}) == (["s1"], [], ["s1"])


def test_which_pay_stubs_no_longer_count():
    legal = form(payer="Example Holdings LLC")
    assert paystubs.replaced([stub(), form(payer="EXAMPLE CO.")], {}) == ["s1"]
    assert [paystubs.replaced([stub(), legal], {"s1+w1.same_job": said}) for said in (None, False, True)] == [[], [], ["s1"]]
    assert paystubs.replaced([stub("s0", pay_date="2026-06-30"), stub()], {}) == []
    assert paystubs.replaced([stub(), form(payer="EXAMPLE CO.").model_copy(update={"owner": "spouse"})], {}) == []


def test_a_paper_without_a_name():
    assert ids(stub(payer=""), answers=about(**GOES_ON)) == (["s1"], [], ["s1"])  # one job, whatever its name
    assert ids(stub(payer="", employer_name="Example Co"), form()) == (["w1"], [], [])
    assert ids(stub(payer=""), form())[1] == [("document_box_missing", {"document_id": "s1", "box": "employer_name"})]
    assert ids(stub(), form(payer=""))[1] == [("document_box_missing", {"document_id": "w1", "box": "employer_name"})]


def test_a_pay_day_that_has_passed():
    answers = about(**GOES_ON)
    assert "newer_paystub_exists" not in stand_in(stub(), answers=answers)[2]
    assert stand_in(stub(), answers=answers, today=date(2026, 12, 31))[2]["newer_paystub_exists"] == {"s1": ["2026-12-31"]}
    june = stub(pay_date="2026-06-15", gross_ytd="44000.00", federal_withholding_ytd="6050.00")
    assert stand_in(june, answers=answers)[2]["newer_paystub_exists"] == {"s1": [
        "2026-06-30", *(f"2026-{month:02}-{day}" for month in range(7, 12) for day in (15, 31 if month in (7, 8, 10) else 30)),
        "2026-12-15"]}


# ── every pay day of the year ────────────────────────────────────────────────
HOLIDAYS = {date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3),
            date(2026, 9, 7), date(2026, 10, 12), date(2026, 11, 11), date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1)}
FIRST, LAST = date(2026, 1, 1), date(2026, 12, 31)


def on_a_bank_day(due, step):
    """The day itself, or the next one before it (-1) or after it (1) on which banks work."""
    while due.weekday() > 4 or due in HOLIDAYS:
        due += timedelta(days=step)
    return due


def every(days, start):
    return [start + timedelta(days=days * i) for i in range(60) if start + timedelta(days=days * i) <= date(2027, 1, 14)]


def monthly(*days):
    out = []
    for month in range(13):
        first = date(2026 + month // 12, month % 12 + 1, 1)
        end = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
        out += [min(first + timedelta(days=n - 1), end) for n in days]
    return out


WORKDAYS = [day for day in (date(2026, 1, 1) + timedelta(days=i) for i in range(14)) if day.weekday() < 5]
SCHEDULES = [
    *(("weekly", every(7, day)) for day in WORKDAYS[:5]), *(("biweekly", every(14, day)) for day in WORKDAYS),
    ("semimonthly", monthly(15, 31)),
    *(("semimonthly_other", monthly(*days)) for days in ((1, 15), (1, 16), (2, 17), (5, 20), (7, 22), (10, 25), (12, 27), (13, 28))),
    *(("monthly", monthly(day)) for day in (1, 2, 3, 5, 10, 15, 20, 25, 28, 30, 31)),
]
EMPLOYERS = {"early": (-1, -1), "late": (1, 1), "late for January only": (-1, 1)}


@pytest.mark.parametrize("employer", EMPLOYERS)
@pytest.mark.parametrize("often, due", SCHEDULES, ids=[f"{often}-{due[1]:%m-%d}" for often, due in SCHEDULES])
def test_every_pay_day_of_the_year(often, due, employer):
    """Employers who pay before a weekend or a holiday, after it, and before it but for the first days of January."""
    in_year, in_january = EMPLOYERS[employer]
    checks = [on_a_bank_day(day, in_year if FIRST < day <= LAST else in_january) for day in due]
    of_the_year = [day for day in checks if FIRST <= day <= LAST]
    for paid in of_the_year:
        so_far = sum(day <= paid for day in of_the_year)
        paper = stub(pay_date=paid.isoformat(), gross_current="1000.10", gross_ytd=str(Decimal("1000.10") * so_far),
                     federal_withholding_current="90.07", federal_withholding_ytd=str(Decimal("90.07") * so_far))
        answers = about(job_goes_on=True, pay_frequency=often)
        asked = [p["question"] for _, p in stand_in(paper, answers=answers)[1]]
        assert set(asked) <= {"usual_gross_pay", "last_pay_day"}
        answers |= about(usual_gross_pay=Decimal("1000.10")) if "usual_gross_pay" in asked else {}
        answers |= about(last_pay_day=of_the_year[-1]) if "last_pay_day" in asked else {}
        boxes = projected(paper, answers=answers)
        assert (boxes["1"], boxes["2"]) == (str(Decimal("1000.10") * len(of_the_year)), str(Decimal("90.07") * len(of_the_year))), paid


# ── in the return ────────────────────────────────────────────────────────────
@pytest.fixture
def workspace(saved):
    return lambda **boxes: saved(*plain_2026(), "paystub", **{**STUB, **boxes})


def say(ws, id_, question, value, state="answered"):
    revision = return_questions(ws, today=NOW).revision
    return save_return_answer(ws, question=question, person=id_, state=state, value=value, revision=revision, today=NOW)


def answered(ws, id_, **answers):
    for question, value in (answers or GOES_ON).items():
        say(ws, id_, question, value)
    return facts_from_workspace(ws, today=NOW)


def test_the_questions_of_a_pay_stub(workspace):
    ws, id_ = workspace()
    asked = {q.id: q for q in return_questions(ws, today=NOW).questions if q.needed}
    assert set(asked) == {"job_goes_on", "pay_frequency"} and {q.person for q in asked.values()} == {id_}
    assert asked["pay_frequency"].documents == [id_] and "semimonthly" in asked["pay_frequency"].options
    after = say(ws, id_, "job_goes_on", False)
    day = next(q for q in after.questions if q.id == "job_last_day")
    assert (day.control, day.needed, day.value) == ("date", True, None)
    for wrong in ("2026-02-30", "12/20/2026", 20261220, True):
        with pytest.raises(ReturnAnswerError, match="answer_not_readable"):
            say(ws, id_, "job_last_day", wrong)
    after = say(ws, id_, "job_last_day", "2026-12-14")
    assert next(q for q in after.questions if q.id == "job_last_day").value == "2026-12-14"
    assert after.problems == [] and ws.load_interview()["return_answers"][f"{id_}.job_last_day"] == "2026-12-14"
    assert facts_from_workspace(ws, today=NOW).facts.documents[0].boxes["1"] == "92000.00"


def test_the_figures_say_where_they_come_from(workspace):
    ws, id_ = workspace(pretax_401k_current="200.00", pretax_401k_ytd="4600.00", section_125_current="80.00", section_125_ytd="1840.00")
    facts = answered(ws, id_).facts
    done, (paper,) = compute_return(facts), facts.documents
    wages, withheld = (done.forms["f1040"][name].source for name in ("1a", "25a"))
    assert (wages.op, wages.kind, withheld.op) == ("projected_from_paystub", "document", "projected_from_paystub")
    assert [r.box or r.question for r in wages.inputs] == [
        "gross_ytd", "gross_current", "pretax_401k_ytd", "pretax_401k_current", "section_125_ytd", "section_125_current",
        f"{id_}.job_goes_on", f"{id_}.pay_frequency"]
    assert [r.box or r.question for r in withheld.inputs] == [
        "federal_withholding_ytd", "federal_withholding_current", f"{id_}.job_goes_on", f"{id_}.pay_frequency"]
    assert {r.document_id for r in wages.inputs if r.box} == {id_} and all(r.box in paper.boxes for r in wages.inputs if r.box)
    assert all(r.question in facts.answers for r in wages.inputs if r.question)
    assert [(n.code, n.params) for n in done.notes[:2]] == [
        ("year_not_over_yet", {"until": "2026-12-31"}), ("projected_from_paystub", {
            "documents": [id_], "pay_days": {id_: ["2026-12-31"]}})]


def test_the_form_changes_only_where_the_wages_come_from(workspace):
    """The same amounts typed from a Form W-2 give the same return, and need no answer about the pay stub any more."""
    ws, id_ = workspace()
    before = compute_return(answered(ws, id_).facts)
    create_document(ws, kind="W-2", payer="Example Co", boxes=projected(stub(), answers=about(**GOES_ON)))
    after = facts_from_workspace(ws, today=NOW)
    done = compute_return(after.facts)
    assert [d.kind for d in after.facts.documents] == ["W-2"] and not after.facts.documents[0].projected
    assert {f: {n: line.amount for n, line in lines.items()} for f, lines in done.forms.items()} == {
        f: {n: line.amount for n, line in lines.items()} for f, lines in before.forms.items()}
    assert done.forms["f1040"]["1a"].source.op == "sum_boxes" and "projected_from_paystub" not in {n.code for n in done.notes}


def test_two_employers_and_the_wage_base(workspace):
    """130,000 at each job: 8,060 withheld twice, 11,439 at most, so 4,681 comes back (Schedule 3 line 11)."""
    big = {"gross_current": "5000.00", "gross_ytd": "125000.00", "federal_withholding_current": "900.00", "federal_withholding_ytd": "20000.00"}
    ws, one = workspace(**big)
    two = create_document(ws, kind="paystub", payer="Other Co", boxes={**STUB, **big}).id
    pair = "+".join(sorted((one, two)))
    say(ws, pair, "same_job", False)
    for id_ in (one, two):
        found = answered(ws, id_, **GOES_ON, usual_gross_pay="5000")  # 23 checks of 5,000 are 115,000
    assert found.problems == []
    done = compute_return(found.facts)
    assert done.forms["f1040"]["1a"].amount == 260000 and done.forms["sched_3"]["11"].amount == 4681


def test_what_no_pay_stub_shows_waits_for_the_form():
    facts = [FactDocument(id="s1", kind="W-2", owner="taxpayer", projected={"1": []}), form()]

    def told(code, kind="missing", **params):
        found = paystubs.on_the_paystub(Problem(code=code, kind=kind, params=params), facts)
        return found.code, found.params
    assert told("document_box_missing", document_id="s1", box="16") == ("paystub_does_not_show", {"document_id": "s1", "box": "16"})
    assert told("document_box_missing", document_id="s1", box="1") == ("document_box_missing", {"document_id": "s1", "box": "gross_ytd"})
    assert told("document_box_missing", document_id="w1", box="16") == ("document_box_missing", {"document_id": "w1", "box": "16"})
    assert told("w2_code_not_covered", "out_of_scope", document_id="s1", box="12c", w2_code="W") == (
        "box_not_covered", {"document_id": "s1", "box": "hsa_ytd", "document_kind": "paystub"})


def test_an_hsa_through_payroll_is_named_by_its_box(workspace):
    ws, id_ = workspace(hsa_current="100.00", hsa_ytd="2300.00")
    assert said(answered(ws, id_)) == [("out_of_scope", "box_not_covered", {"document_id": id_, "document_kind": "paystub", "box": "hsa_ytd"})]


def test_a_form_that_is_on_the_list_and_still_to_come(workspace):
    ws, id_ = workspace()
    for found in ([], [("missing", "document_missing", {"document_kind": "W-2 from Example Co", "owner": "taxpayer"})]):
        profile = ws.load_profile()  # one such form is this pay stub's, and a second one is another's
        profile["income_documents"].append({"kind": "W-2 from Example Co", "status": "missing", "provenance": TOLD})
        ws.save_answers(profile=profile, interview=ws.load_interview(), expected_revision=None)
        assert [(p.kind, p.code, p.params) for p in answered(ws, id_).problems] == found


def test_in_2025_a_pay_stub_is_no_document_for_a_return(saved):
    ws, _ = saved(*plain(), "paystub", 2025, **{**STUB, "pay_date": "2025-12-15"})
    found = said(facts_from_workspace(ws, today=NOW))
    assert ("missing", "document_missing", {"document_kind": "W-2", "owner": "taxpayer"}) in found or "any_w2" in {
        p.get("question") for _, _, p in found}
    assert not {q.id for q in return_questions(ws, today=NOW).questions} & {"job_goes_on", "pay_frequency"}


def test_the_limit_is_one_rule():
    assert [w2.deferral_limit(2026, date(born, 7, 1)) for born in (1990, 1976, 1966, 1963, 1962)] == [24500, 32500, 35750, 35750, 32500]
