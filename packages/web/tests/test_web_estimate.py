"""The estimate of 2026 over HTTP: from a pay stub to the forms, the file and what comes next. The figures are those of the
hand cases named with each test (packages/core/tests/data/hand_cases_2026). People are invented."""
from __future__ import annotations

import io
from datetime import date

import pytest
from forms_client import PERSONAL, SECRETS, Forms, items
from pypdf import PdfReader
from test_web_forms import cell, forms
from web_client import WRITE, client_for, code

from taxfill_core.filler import REHEARSAL_STAMP
from taxfill_core.packet_pdf import PLANNING_STAMP

HERE = {"trips": [], "no_trips": True, "day_counts": {}}
STUB = {"pay_date": "2026-12-15", "gross_current": "4000", "gross_ytd": "92000", "federal_withholding_current": "550",
        "federal_withholding_ytd": "12650", "pretax_401k_current": "200", "pretax_401k_ytd": "4600", "section_125_current": "80",
        "section_125_ytd": "1840"}


class Clock:
    def __init__(self) -> None:
        self.day = date(2026, 12, 22)

    def __call__(self) -> date:
        return self.day


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def paid(tmp_path, clock) -> Forms:
    """Hand case e20: a citizen paid 4,000 on the 15th and the last day of the month. One pay day is still to come."""
    story = Forms(tmp_path / "ws", client_for(tmp_path / "ws", today=clock), year=2026)
    story.say("us_status", "citizen")
    story.household(birth_date="1992-07-07", extension=None)
    story.document(STUB, "paystub", payer="Example Systems")
    story.finish(job_goes_on=True, pay_frequency="semimonthly", citizen_or_work_authorized=True)
    return story


@pytest.fixture
def owing(tmp_path, clock) -> Forms:
    """Hand case e27: from F-1 to H-1B on October 1, 2026, with two Forms W-2. 1,876 is owed on Form 1040-NR."""
    story = Forms(tmp_path / "ws", client_for(tmp_path / "ws", today=clock), year=2026)
    story.say("us_status", "neither")
    story.say("visa_periods", [{"status": "F-1", "activity": "student", "start": "2022-08-10", "end": "2026-09-30"},
                               {"status": "H-1B", "activity": None, "start": "2026-10-01", "end": None}])
    story.say("first_entry", "2022-08-10")
    story.say("presence", HERE)
    story.say("citizenship", "BR")
    story.household(birth_date="1998-09-09", extension=None)
    story.document({"1": "52000", "2": "5500", "16": "52000", "17": "2400"}, payer="Example Lakefront Software")
    story.document({"1": "31000", "2": "4700", "3": "31000", "4": "1922", "5": "31000", "6": "449.50", "16": "31000", "17": "1700"},
                   payer="Example Prairie Systems")
    story.finish()
    return story


def codes(steps: list[dict]) -> list[str]:
    return [step["code"] for step in steps]


def test_a_pay_stub_stands_in_for_the_form_w2(paid):
    figures = paid.get("calculation")
    assert (figures["year"], figures["goal"], figures["due"]) == (2026, "estimate", {"date": "2027-04-15", "passed": False})
    assert figures["computed"]["outcome"] == {"kind": "refund", "amount": "2389.00"} and figures["pay_ahead"] is None
    lines = {line["line"]: line["amount"] for line in figures["computed"]["forms"]["f1040"]}
    assert {name: lines[name] for name in ("1a", "12e", "15", "16", "24a", "25a", "35a")} == {
        "1a": "89280.00", "12e": "16100.00", "15": "73180.00", "16": "10811.00", "24a": "10811.00", "25a": "13200.00", "35a": "2389.00"}
    assert {"year_not_over_yet", "projected_from_paystub", "drafts_used"} <= {note["code"] for note in figures["computed"]["notes"]}

    view = forms(paid)
    assert (view["goal"], view["goals"]) == ("estimate", ["estimate"])
    wages = cell(view, "f1040", "1a")
    assert (wages["value"], wages["source"]["op"]) == ("89280.00", "projected_from_paystub")
    (stub,) = view["documents"]
    assert {each["document_id"] for each in wages["source"]["inputs"] if "document_id" in each} == {stub["id"]}
    # Nothing that only the return to file needs is a task here.
    assert all(not entry["needed"] for entry in view["by_hand"])
    for goal in ("file", "amend", "compare"):
        r = paid.send("GET", f"forms?goal={goal}")
        assert (r.status_code, code(r)) == (422, "goal_not_available")


def test_nothing_personal_is_on_an_estimate(paid):
    """Nobody files it. The page asks for none, and the server takes none."""
    view = forms(paid)
    r = paid.export(view, personal=PERSONAL)
    assert (r.status_code, code(r), r.json()["error"]["params"]) == (422, "invalid_request", {"fields": ["body.personal"]})
    made = paid.export(view, personal={})
    assert made.status_code == 200 and "-ESTIMATE-Form-1040-20" in made.headers["content-disposition"]
    assert not any(secret in made.content.decode("latin-1") for secret in SECRETS)


def test_nobody_is_asked_for_more_time_before_the_year_is_over(paid, clock):
    def asked() -> set[str]:
        return {question["id"] for question in paid.read()["questions"]}

    assert "extension" not in asked()
    clock.day = date(2027, 1, 1)
    assert "extension" in asked()


def test_the_file_is_never_for_filing(paid):
    """Before anything is looked at and after everything was, and with nothing typed for it."""
    for stamp, view in (("estimate,not_checked,question_open", forms(paid)), ("estimate", None)):
        if view is None:
            paid.answer_the_paper()
            view = paid.check_all()
        made = paid.export(view, personal=None, acknowledged=[])
        assert (made.status_code, made.headers["x-taxfill-stamp"]) == (200, stamp)
        pages = [page.extract_text() for page in PdfReader(io.BytesIO(made.content)).pages]
        assert len(pages) == 2 and all(PLANNING_STAMP in text or REHEARSAL_STAMP in text for text in pages)
        assert "10811" in pages[1]
    (row,) = paid.client.get("/api/history").json()
    exported = [event for event in row["events"] if event["code"] == "exported"]
    assert exported and all(event["params"]["goal"] == "estimate" for event in exported)


def test_the_form_w2_takes_the_place_of_the_pay_stub(paid, clock):
    """What was looked at and did not change stays so."""
    forms(paid)
    paid.answer_the_paper()
    before = paid.check_all()
    assert before["progress"]["checked"] == before["progress"]["items"]
    clock.day = date(2027, 2, 2)
    paid.say("extension", "none")
    # 90,000 - 16,100 = 73,900: 5,800 + 22% of (73,925 - 50,400) = 10,975.50, printed as 10,976.
    paid.document({"1": "90000", "2": "13200"})
    figures = paid.get("calculation")
    assert figures["computed"]["outcome"] == {"kind": "refund", "amount": "2224.00"}
    assert not {"year_not_over_yet", "projected_from_paystub"} & {note["code"] for note in figures["computed"]["notes"]}
    after = paid.forms()
    assert {(at["sheet"], at["line"]) for at in items(after, "changed")} == {("f1040", "1a"), ("f1040", "16"), ("f1040", "25a")}
    assert after["progress"]["checked"] == before["progress"]["checked"] - 3


def test_tax_can_be_paid_ahead_until_the_last_day(owing, clock):
    """1,876 is at least 1,000 (Form 1040-ES (NR) (2026), p. 1), and the last payment is due on January 15, 2027 (p. 3)."""
    figures = owing.get("calculation")
    assert figures["computed"]["outcome"] == {"kind": "owed", "amount": "1876.00"} and figures["pay_ahead"] == "2027-01-15"
    forms(owing)  # the steps look at the printed forms: skipped without the blanks
    asked = {"goal": "estimate", "state": None, "foreign": False, "paid_online": False, "deposit": False}
    steps = owing.ok("POST", "filing-steps", asked)
    assert [steps[part] for part in ("sign", "assemble", "pay", "keep")] == [[]] * 4
    assert codes(steps["mail"]) == ["not_for_filing", "pay_estimated_tax", "wait_for_final_forms", "look_again"]
    offer = steps["mail"][1]
    assert not offer["needed"] and offer["params"]["by"] == "2027-01-15" and offer["params"]["form"] == "1040-ES (NR)"
    assert all(source["url"].startswith("https://www.irs.gov/") for source in offer["citations"])

    clock.day = date(2027, 1, 15)
    owing.read()
    owing.say("extension", "none")  # the one question that comes with the new year
    assert owing.get("calculation")["pay_ahead"] == "2027-01-15"
    clock.day = date(2027, 1, 16)
    assert owing.get("calculation")["pay_ahead"] is None
    assert "pay_estimated_tax" not in codes(owing.ok("POST", "filing-steps", asked)["mail"])


def test_the_end_of_the_year_alone_changes_nothing(owing, clock):
    """The days of a year that runs are counted to its end, for somebody who stays. When it is over they are the same days."""
    forms(owing)
    owing.answer_the_paper(citizen_or_work_authorized=True)
    assert {at["sheet"] for at in items(owing.check_all(), "checked")} >= {"sched_oi", "f8843"}
    clock.day = date(2027, 2, 2)
    owing.read()
    owing.say("extension", "none")  # the one question that comes with the new year
    after = owing.forms()
    assert items(after, "changed") == [] and after["progress"]["checked"] == after["progress"]["items"]


def test_a_return_of_2026_cannot_be_checked_or_amended_yet(tmp_path, clock):
    client = client_for(tmp_path / "ws", today=clock)
    for kind in ("checkup", "amend"):
        r = client.post("/api/returns", json={"year": 2026, "kind": kind}, headers=WRITE)
        assert (r.status_code, code(r)) == (422, "kind_not_available")
