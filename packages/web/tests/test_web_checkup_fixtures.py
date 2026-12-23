"""What the checkup's routes really answer, for the page's tests.

``frontend/tests/checkup-routes.fixture.json`` holds one answer for each story. Here each is asked for again and compared. After a
change, write them again (the blank forms have to be in the cache) and run ``npx vitest run``:

    python packages/web/tests/test_web_checkup_fixtures.py --write
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest
from checkup_client import (
    ABROAD,
    BILL,
    BILL_PAID,
    GATE,
    SENT,
    TWO_NONRESIDENTS,
    W2,
    Checkup,
    begin,
    filled_pdf,
    gate,
    printed_pdf,
    typed,
    typed_over,
    with_a_w2_left_out,
)
from web_client import WRITE, client_for

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "checkup-routes.fixture.json"
FILED_LATE = {"filed_on": "2026-04-10", "extended": False, "amended_before": False, "irs_changed": False,
              "payments": [{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}]}
AGREES = {**GATE, "25a": "6,800", "25d": "6,800", "33": "6,800", "34": "385", "35a": "385", "37": "0"}


def filed_empty(root: Path) -> dict:
    return Checkup(root).get("filed")


def filed(root: Path) -> dict:
    """The key lines typed, the rest never looked at, and the history."""
    story = Checkup(root)
    lines = {name: line for name, line in typed(GATE)["f1040"].items() if name in GATE or name == "2b"}
    story.ok("PUT", "filed", {"form": "1040", "filing_status": "single", "lines": {"f1040": lines}, "revision": ""})
    return story.history(**FILED_LATE, refund_received="0")


def import_preview(root: Path) -> dict:
    """A printed copy: every line to confirm, one of them unread."""
    data = printed_pdf(filled_pdf(root.parent, {**GATE, "filing_status.single": True}))
    response = Checkup(root).upload(typed_over(data, "25a", "999"))
    assert response.status_code == 200, response.text
    return response.json()


def lines_refused(root: Path) -> dict:
    response = Checkup(root).send("PUT", "filed", {
        "form": "1040", "lines": typed({"1a": "sixty", "24": "999884586"}), "revision": ""})
    assert response.status_code == 422
    return response.json()


def questions_round(root: Path) -> dict:
    """The first round of a student from China: a treaty question, nothing chosen."""
    return _student(root).get("return-questions")


def questions_elsewhere(root: Path) -> dict:
    story = Checkup(root)
    story.say("us_status", "neither")
    story.household()
    return story.get("return-questions")


def questions_first_year_choice(root: Path) -> dict:
    return _arrived(root).get("return-questions")


def questions_answered(root: Path) -> dict:
    return gate(root).get("return-questions")


def checkup_differences(root: Path) -> dict:
    story = gate(root)
    story.history(**FILED_LATE)
    return story.get("checkup")


def checkup_none(root: Path) -> dict:
    story = gate(root)
    story.file(AGREES)
    story.history(**{**FILED_LATE, "payments": []}, refund_received="385")
    return story.get("checkup")


def checkup_residency_open(root: Path) -> dict:
    story = Checkup(root)
    story.say("us_status", "neither")
    story.household()
    story.document(W2)
    story.file(GATE)
    return story.get("checkup")


def checkup_to_confirm(root: Path) -> dict:
    story = gate(root)
    lines = typed(GATE)
    lines["f1040"]["1a"] = {"state": "amount", "amount": "68000", "how": "position", "page": 1}
    lines["f1040"]["25a"] = {"state": "unread", "how": "position", "page": 2}
    story.ok("PUT", "filed", {"form": "1040", "filing_status": "single", "lines": lines,
                              "revision": story.get("filed")["revision"]})
    return story.get("checkup")


def checkup_wrong_form(root: Path) -> dict:
    """A nonresident who filed Form 1040, everything answered. Boxes 3 to 6 are empty, as on a student's Form W-2."""
    story = _student(root)
    story.file(GATE)
    story.settle()
    return story.get("checkup")


def checkup_fica_found(root: Path) -> dict:
    """The same student, and the employer took Social Security and Medicare tax."""
    story = _student(root, **{"3": "68000", "4": "4216", "5": "68000", "6": "986"})
    story.file(GATE)
    story.settle()
    return story.get("checkup")


def checkup_first_year_choice(root: Path) -> dict:
    story = _arrived(root)
    story.answer("first_year_choice", "make")
    # No standard deduction in a dual-status year. Tax on 60,025: 5,578.50 + 22% x 11,550 = 8,119.50.
    story.file({**dict.fromkeys(("1a", "1z", "9", "11a", "11b", "15"), "60,000"), **dict.fromkeys(("16", "18", "22", "24"), "8,120"),
                **dict.fromkeys(("25a", "25d", "33"), "6,000"), "37": "2,120"})
    story.settle()
    return story.get("checkup")


def questions_two_nonresidents(root: Path) -> dict:
    """A couple on F-1 and F-2: no joint return among the options, and a word on why."""
    return begin(root, TWO_NONRESIDENTS).get("return-questions")


def questions_without_w2(root: Path) -> dict:
    """No document says what the person was paid. Is a Form W-2 missing, or was there none?"""
    story = Checkup(root)
    story.say("us_status", "citizen")
    story.household()
    return story.get("return-questions")


def checkup_statement_unknown(root: Path) -> dict:
    """A joint return with a spouse who was never in the United States. Nobody said whether the statement was with it."""
    story = begin(root, ABROAD)
    story.file(AGREES, status="married_filing_jointly")
    return story.get("checkup")


def checkup_two_nonresidents(root: Path) -> dict:
    return _two_who_filed_jointly(root).get("checkup")


def amendment_two_nonresidents(root: Path) -> dict:
    return _two_who_filed_jointly(root).ok("POST", "checkup/amendment")


def checkup_owed(root: Path) -> dict:
    """A forgotten Form W-2: 1,945 too little withheld, and 2,105 came back by mistake."""
    return _left_out(root).get("checkup")


def amendment_owed(root: Path) -> dict:
    return _left_out(root).ok("POST", "checkup/amendment")


def checkup_changed_by_irs(root: Path) -> dict:
    """The same person after the letter of the IRS and a payment of 4,050: nothing is open."""
    return _left_out(root, irs_changed=True, payments=[BILL_PAID], **BILL).get("checkup")


def amendment_already_changed(root: Path) -> dict:
    return _left_out(root, irs_changed=True, payments=[BILL_PAID], **BILL).ok("POST", "checkup/amendment")


def checkup_claim_over(root: Path) -> dict:
    return _in_june_2029(root).get("checkup")


def amendment_claim_over(root: Path) -> dict:
    return _in_june_2029(root).ok("POST", "checkup/amendment")


def checkup_split_year(root: Path) -> dict:
    """On F-1 until March 31, on H-1B from April 1, and the standard deduction taken all the same."""
    story = Checkup(root)
    story.household()
    story.say("us_status", "neither")
    story.say("citizenship", "CN")
    story.say("visa_periods", [{"status": "F-1", "activity": "student", "start": "2021-08-20", "end": "2025-03-31"},
                               {"status": "H-1B", "activity": None, "start": "2025-04-01", "end": None}])
    story.say("first_entry", "2021-08-20")
    story.say("presence", {"trips": [], "no_trips": True, "day_counts": {}})
    story.document({"1": "90000", "2": "13000", "3": "90000", "4": "5580", "5": "90000", "6": "1305"})
    story.file({**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), "90,000"), **dict.fromkeys(("12e", "14"), "15,750"), "15": "74,250",
                **dict.fromkeys(("16", "18", "22", "24"), "11,255"), **dict.fromkeys(("25a", "25d", "33"), "13,000"),
                **dict.fromkeys(("34", "35a"), "1,745")})
    story.settle(nonresident_period_wages="20000", nonresident_period_withholding="2800")
    story.history(**{**SENT, "filed_on": "2026-03-10"}, refund_received="1745")
    return story.get("checkup")


def checkup_nonresident_investments(root: Path) -> dict:
    """Bank interest and dividends written on lines 2b and 3b of Form 1040-NR, and the tax figured with the rates, not
    taken from the Tax Table."""
    story = _student(root)
    story.document({"1": "200"}, kind="1099-INT", payer="Example Bank")
    story.document({"1a": "500", "1b": "400"}, kind="1099-DIV", payer="Example Broker")
    story.file({**dict.fromkeys(("1a", "1z"), "68,000"), "2b": "200", "3b": "500", **dict.fromkeys(("9", "11a", "11b", "15"), "68,700"),
                **dict.fromkeys(("16", "18", "22", "24"), "10,028"), **dict.fromkeys(("25a", "25d", "33"), "6,800"), "37": "3,228"},
               form="1040-NR")
    story.settle(dividends_from_us_companies=True, treaty_investment_rates="claim")
    return story.get("checkup")


def checkup_children(root: Path) -> dict:
    """Two children on Schedule 8812, one of them without a Social Security number, and a Form 1098-E nobody used.
    118,000 - 31,500 = 86,500, tax 9,906, less 2 x 2,200."""
    story = Checkup(root)
    child = {"relationship": "child", "us_status": "yes"}
    story.say("us_status", "citizen")
    story.say("marital_status", "married")
    story.say("dependents", [{**child, "name": "Tara Example", "born": "2021-03-03", "has_ssn": True},
                             {**child, "name": "Dev Example", "born": "2016-02-02", "has_ssn": False}])
    story.document({"1": "118000", "2": "8900"})
    story.document({"1": "1900"}, kind="1098-E", payer="Example Lender")
    main = typed({**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), "118,000"), **dict.fromkeys(("12e", "14"), "31,500"),
                  "15": "86,500", **dict.fromkeys(("16", "18"), "9,906"), **dict.fromkeys(("19", "21"), "4,400"),
                  **dict.fromkeys(("22", "24"), "5,506"), **dict.fromkeys(("25a", "25d", "33"), "8,900"),
                  **dict.fromkeys(("34", "35a"), "3,394")})
    children = {**dict.fromkeys(("1", "3"), "118,000"), "4": "2", **dict.fromkeys(("5", "8", "12", "14"), "4,400"),
                **dict.fromkeys(("6", "7", "10", "11"), "0"), "9": "400,000", "13": "9,906"}
    story.ok("PUT", "filed", {"form": "1040", "filing_status": "married_filing_jointly", "revision": story.get("filed")["revision"],
                              "lines": {**main, **typed(children, "sched_8812")}})
    story.finish(filing_status="married_filing_jointly", can_be_claimed=True, relation="child", lived_with_you=True,
                 lived_with_you_in_us=True, has_itin_or_atin=True, credits_disallowed_before=False, unlisted_child=False,
                 full_time_student=False, permanently_disabled=False, married_at_year_end=True, resident_all_year=True)
    return story.get("checkup")


def checkup_fica_repaid(root: Path) -> dict:
    """The student of ``checkup_fica_found``, whose employer paid all of it back."""
    story = _student(root, **{"3": "68000", "4": "4216", "5": "68000", "6": "986"})
    story.file(GATE)
    story.settle()
    paid_back = {d["id"]: "5202" for d in story.get("documents")["documents"]}
    story.history(**SENT, fica_repaid=paid_back)
    return story.get("checkup")


def amendment(root: Path) -> dict:
    story = gate(root)
    story.history(**FILED_LATE)
    return story.ok("POST", "checkup/amendment")


def amendment_missing(root: Path) -> dict:
    return gate(root).ok("POST", "checkup/amendment")


def amendment_other_form(root: Path) -> dict:
    story = _student(root)
    story.file(GATE)
    story.settle()
    story.history(**FILED_LATE)
    return story.ok("POST", "checkup/amendment")


def amendment_back_to_1040(root: Path) -> dict:
    """A resident who filed Form 1040-NR. 68,000 less 2,000 of state tax is 66,000: tax 9,440, so 2,640 owed and paid."""
    story = Checkup(root)
    story.household()
    story.stay("H-1B", "2022-10-01", country="CN", y2025=365, y2024=366, y2023=365)
    story.document(W2)
    story.file({**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), "68,000"), "12": "2,000", "14": "2,000", "15": "66,000",
                **dict.fromkeys(("16", "18", "22", "24"), "9,440"), **dict.fromkeys(("25a", "25d", "33"), "6,800"), "37": "2,640"},
               form="1040-NR")
    story.settle()
    story.history(**{**FILED_LATE, "payments": [{"kind": "with_return", "amount": "2640", "paid_on": "2026-04-10"}]})
    return story.ok("POST", "checkup/amendment")


def _student(root: Path, **boxes: str) -> Checkup:
    story = Checkup(root)
    story.household()
    story.stay("F-1", "2023-08-10", "student", country="CN")
    story.document({**W2, **boxes})
    return story


def _two_who_filed_jointly(root: Path) -> Checkup:
    story = begin(root, TWO_NONRESIDENTS)
    story.file(AGREES, status="married_filing_jointly")
    story.finish(filing_status="married_filing_separately", married_at_year_end=True, spouse_itemizes=False)
    story.history(**SENT, refund_received="385")
    return story


def _left_out(root: Path, **said) -> Checkup:
    story = with_a_w2_left_out(root)
    story.history(**{**SENT, "refund_received": "2105", **said})
    return story


def _in_june_2029(root: Path) -> Checkup:
    """The gate story, after the last day to claim the 600."""
    story = gate(root)
    story.history(**FILED_LATE)
    story.client = client_for(root, today=lambda: date(2029, 6, 1))
    return story


def _arrived(root: Path) -> Checkup:
    story = Checkup(root)
    story.household()
    story.stay("H-1B", "2025-08-01", country="BR", y2026=183)
    story.document({"1": "60000", "2": "6000"})
    return story


STORIES = (
    filed_empty, filed, import_preview, lines_refused, questions_round, questions_elsewhere, questions_first_year_choice,
    questions_answered, checkup_differences, checkup_none, checkup_residency_open, checkup_to_confirm, checkup_wrong_form,
    checkup_fica_found, checkup_first_year_choice, amendment, amendment_missing, amendment_other_form, amendment_back_to_1040,
    questions_two_nonresidents, questions_without_w2, checkup_statement_unknown, checkup_two_nonresidents,
    amendment_two_nonresidents, checkup_owed, amendment_owed, checkup_changed_by_irs, amendment_already_changed, checkup_claim_over,
    amendment_claim_over, checkup_split_year, checkup_nonresident_investments, checkup_children, checkup_fica_repaid)


def answer(story, folder: Path) -> dict:
    """The answer, its random ids and revisions numbered in the order they appear."""
    seen: dict[str, str] = {}

    def number(found: re.Match) -> str:
        width = len(found[2])
        return seen.setdefault(found[0], f"{found[1]}{len(seen) + 1:0{width}x}")

    text = json.dumps(story(folder / "ws"), ensure_ascii=False)
    return json.loads(re.sub(r"\b(d_|)([0-9a-f]{64}|(?<=d_)[0-9a-f]{16})\b", number, text))


@pytest.mark.parametrize("story", STORIES, ids=lambda s: s.__name__)
def test_the_pages_fixture_is_what_the_route_answers(story, tmp_path):
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(saved) == {s.__name__ for s in STORIES}
    assert answer(story, tmp_path) == saved[story.__name__], "write the fixtures again (see the top of this file)"


def test_the_fixtures_show_what_their_names_say():
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    states = {line["state"] for line in saved["import_preview"]["lines"]["f1040"].values()}
    assert states == {"amount", "blank", "unread"} and saved["import_preview"]["to_confirm"]
    assert saved["checkup_differences"]["totals"]["difference"] == "600.00"
    assert saved["checkup_none"]["summary"]["income_tax"] == "none_found"
    assert saved["checkup_residency_open"]["form_check"]["code"] == "residency_not_settled"
    assert saved["checkup_wrong_form"]["form_check"]["code"] == "other_form"
    assert saved["checkup_fica_found"]["fica"]["amount"] == "5202.00"
    assert saved["amendment"]["result"] and saved["amendment_missing"]["missing"]
    # Both directions of a changed form go through amend_1040nr. Back on Form 1040: 6,800 + 2,640 paid - 6,415 tax = 3,025.
    there, back = saved["amendment_other_form"], saved["amendment_back_to_1040"]
    assert [(d["op"], d["form"], d["switch"], d["result"]["corrected"]["form"]) for d in (there, back)] == [
        ("amend_1040nr", "1040-NR", True, "1040-NR"), ("amend_1040nr", "1040", True, "1040")]
    assert back["result"]["bottom_line"] == "3025.00"
    reasons = {name: {d["line"]: [r["code"] for r in d["reasons"]] for d in view["line_diffs"]}
               for name, view in saved.items() if name.startswith("checkup_")}
    assert {q["id"]: q["note"] for q in saved["questions_two_nonresidents"]["questions"]}["filing_status"] == "joint_return_not_open"
    assert "any_w2" in {q["id"] for q in saved["questions_without_w2"]["questions"]}
    assert saved["checkup_statement_unknown"]["form_check"]["code"] == "joint_statement_unknown"
    assert "joint_return_of_two_nonresidents" in saved["checkup_two_nonresidents"]["form_check"]["conditions"]
    assert [m["code"] for m in saved["amendment_two_nonresidents"]["missing"]] == ["joint_return_not_open"]
    assert saved["checkup_owed"]["totals"]["still_open"] == saved["amendment_owed"]["result"]["bottom_line"] == "-4050.00"
    assert saved["checkup_changed_by_irs"]["summary"]["income_tax"] == "already_changed"
    assert [m["code"] for m in saved["amendment_already_changed"]["missing"]] == ["already_changed"]
    assert {n["code"] for v in ("checkup_claim_over", "amendment_claim_over") for n in saved[v].get("notes", saved[v].get("totals", {}).get(
        "notes", []))} == {"claim_time_passed"}
    assert reasons["checkup_split_year"]["12e"] == ["no_standard_deduction_split_year"]
    assert saved["checkup_split_year"]["fica"]["findings"][0]["params"]["periods"] == [{"start": "2025-01-01", "end": "2025-03-31"}]
    # What the calculator does not compare does not keep the checkup of a split year open for good.
    assert saved["checkup_first_year_choice"]["summary"]["income_tax"] == "none_found"
    found = reasons["checkup_nonresident_investments"]
    assert (found["2b"], found["3b"], found["16"][0]) == (["not_taxed_here"], ["belongs_on_form"], "tax_from_rate_schedule")
    assert reasons["checkup_children"]["4"] == ["person_not_counted"]
    assert saved["checkup_fica_repaid"]["fica"]["route"] == ["keep_the_letter"]
    assert WRITE["Origin"] not in FIXTURE.read_text(encoding="utf-8")


if __name__ == "__main__" and "--write" in sys.argv:
    out = {}
    for story in STORIES:
        with tempfile.TemporaryDirectory() as folder:
            out[story.__name__] = answer(story, Path(folder))
    FIXTURE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
