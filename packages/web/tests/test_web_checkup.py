"""The checkup over HTTP, from the answers to the figures. The rules are tested in core; here: the stories, what must not
be said while something is open, and that nothing of the engine's own words gets out. All people are invented."""
from __future__ import annotations

import itertools
import json
import re
from datetime import date

import pytest
from checkup_client import (
    ABROAD,
    BILL,
    BILL_PAID,
    FITTING,
    GATE,
    HERE,
    ORDINARY,
    SENT,
    TWO_NONRESIDENTS,
    W2,
    Checkup,
    begin,
    gate,
    typed,
    with_a_w2_left_out,
)
from web_client import client_for, code

from taxfill_core.checkup import (
    AMENDMENT_CODES,
    CONNECTION_CODES,
    DEADLINE_CODES,
    DOCUMENT_CODES,
    FICA_CODES,
    FORM_CODES,
    NOT_COMPARED_CODES,
    REASON_CODES,
    TOTAL_CODES,
    TOTAL_NOTES,
    UNABLE_CODES,
)
from taxfill_web import checkup_view

FICA_W2 = {**W2, "3": "68000", "4": "4216", "5": "68000", "6": "986"}
F1 = ("F-1", "2023-08-10", "student")


@pytest.fixture
def story(tmp_path):
    return Checkup(tmp_path / "ws")


def diffs(view):
    return {d["line"]: d for d in view["line_diffs"]}


def words(view):
    """The answer as text, without the ids of the documents: those are random and can hold any three digits."""
    return re.sub(r"\bd_[0-9a-f]{16}\b", "document", json.dumps(view))


def assert_no_figure(view):
    assert view["computed"] is None and view["line_diffs"] == [] and view["totals"]["recomputed"] is None
    assert view["totals"]["difference"] is None and view["totals"]["still_open"] is None and view["totals"]["code"] is None


def assert_codes(view):
    """Every code is one the text has to cover."""
    assert view["form_check"]["code"] in FORM_CODES
    assert {c["code"] for c in view["document_checks"]} <= set(DOCUMENT_CODES)
    assert {r["code"] for d in view["line_diffs"] for r in d["reasons"]} <= set(REASON_CODES)
    assert {f["code"] for f in view["fica"]["findings"]} <= set(FICA_CODES)
    assert {d["code"] for d in view["deadlines"]} <= set(DEADLINE_CODES)
    assert {u["code"] for u in view["unable"]} <= set(UNABLE_CODES)
    assert view["totals"]["code"] in {None, *TOTAL_CODES} and {n["code"] for n in view["totals"]["notes"]} <= TOTAL_NOTES
    assert {c["code"] for c in view["totals"]["connection"]} <= CONNECTION_CODES
    assert {n["code"] for n in view["not_compared"]} <= NOT_COMPARED_CODES
    assert 1 <= len(view["next"]) <= checkup_view.MOST_STEPS and {s["code"] for s in view["next"]} <= set(checkup_view.NEXT_CODES)
    assert view["summary"]["income_tax"] in checkup_view.SUMMARY_CODES and view["summary"]["fica"] in checkup_view.FICA_SUMMARY_CODES
    assert {c["code"] for c in view["checked"]} <= set(checkup_view.CHECKED_CODES)


def strings(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if k != "citations":
                yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)
    elif isinstance(value, str):
        yield value


# ── the gate story ───────────────────────────────────────────────────────────
def test_the_gate_story(tmp_path):
    # Single, wages 68,000. 68,000 - 15,750 = 52,250; tax 6,415. Filed with 6,200 withheld: 215 owed. The W-2 has 6,800:
    # 6,800 - 6,415 = 385 back. 215 + 385 = 600.
    view = gate(tmp_path / "ws").get("checkup")
    assert_codes(view)
    totals = view["totals"]
    assert totals["as_filed"]["outcome"] == {"kind": "owed", "amount": "215.00"}
    assert totals["recomputed"]["outcome"] == {"kind": "refund", "amount": "385.00"}
    assert (totals["difference"], totals["code"], totals["federal_only"]) == ("600.00", "in_your_favour", True)
    assert [d["line"] for d in view["line_diffs"] if d["root"]] == ["25a"] and view["line_diffs"][0]["line"] == "25a"
    cause = diffs(view)["25a"]
    assert (cause["as_filed"], cause["recomputed"], cause["difference"]) == ("6200.00", "6800.00", "600.00")
    assert cause["reasons"][0]["code"] == "documents_differ" and cause["source"]["inputs"][0]["box"] == "2"
    assert all(d["reasons"][0]["caused_by"] == [{"form": "f1040", "line": "25a"}] for d in view["line_diffs"][1:])
    assert view["summary"] == {"income_tax": "differences_found", "fica": "not_checked"} and view["problems"] == []


def test_a_return_that_agrees_says_what_was_checked_and_no_verdict(tmp_path):
    story = gate(tmp_path / "ws")
    story.file({**GATE, "25a": "6,800", "25d": "6,800", "33": "6,800", "34": "385", "35a": "385", "37": "0"})
    view = story.get("checkup")
    assert (view["line_diffs"], view["arithmetic"], view["totals"]["difference"]) == ([], [], "0.00")
    assert view["summary"]["income_tax"] == "none_found"
    assert {c["code"] for c in view["checked"]} == {"form", "documents", "arithmetic", "lines"}
    assert not re.search(r"\b(correct|right|ready)\b", " ".join(strings(view)))
    # One line nobody could read, or one still to be confirmed, and it is not finished.
    lines = typed({**GATE, "25a": "6,800", "25d": "6,800", "33": "6,800", "34": "385", "35a": "385", "37": "0"})
    lines["f1040"]["1a"] = {"state": "amount", "amount": "68000", "how": "position", "page": 1}
    story.ok("PUT", "filed", {"form": "1040", "filing_status": "single", "lines": lines, "revision": story.get("filed")["revision"]})
    view = story.get("checkup")
    assert view["summary"]["income_tax"] == "not_finished" and view["to_confirm"] == [{"form": "f1040", "line": "1a"}]


def test_what_was_left_with_the_irs_for_next_year_is_no_difference(tmp_path):
    """385 overpaid, 100 of it for 2026 and 285 refunded. The choice is the person's: lines 35a and 37 follow from it."""
    story = gate(tmp_path / "ws")
    story.file({**GATE, **dict.fromkeys(("25a", "25d", "33"), "6,800"), "34": "385", "35a": "285", "36": "100", "37": "0"})
    story.history(**SENT, refund_received="285")
    view = story.get("checkup")
    assert_codes(view)
    assert (view["line_diffs"], view["summary"]["income_tax"], view["totals"]["still_open"]) == ([], "none_found", "0.00")
    assert view["not_compared"] == [{"form": "f1040", "line": "36", "code": "persons_choice"}]
    assert view["totals"]["recomputed"]["applied"] == "100.00" and [s["code"] for s in view["next"]] == ["keep_papers"]
    # Nobody has compared it, so it is not among the lines that were.
    lines = next(c["count"] for c in view["checked"] if c["code"] == "lines")
    story.file({**GATE, **dict.fromkeys(("25a", "25d", "33"), "6,800"), "34": "385", "35a": "385", "37": "0"})
    assert next(c["count"] for c in story.get("checkup")["checked"] if c["code"] == "lines") == lines + 1


def test_an_unread_line_is_never_zero(tmp_path):
    story = gate(tmp_path / "ws")
    lines = typed(GATE)
    lines["f1040"]["25a"] = {"state": "unread", "how": "field"}
    story.ok("PUT", "filed", {"form": "1040", "filing_status": "single", "lines": lines, "revision": story.get("filed")["revision"]})
    view = story.get("checkup")
    assert "25a" not in diffs(view) and {"form": "f1040", "line": "25a"} in view["unread"]
    assert [c["code"] for c in view["document_checks"] if c["check"] == "withheld_w2"] != ["return_lower"]
    assert '"as_filed": "0.00"' not in json.dumps([c for c in view["document_checks"] if c["check"] == "withheld_w2"])


# ── nothing while the identity is open ───────────────────────────────────────
STAYS = {
    "us_status": "neither",
    "visa_periods": [{"status": "F-1", "activity": "student", "start": "2023-08-10", "end": None}],
    "first_entry": "2023-08-10",
    "presence": {"trips": [], "no_trips": True, "day_counts": {}},
}


def test_no_incomplete_answer_set_gives_a_figure(tmp_path):
    """Every set of the identity answers but the whole one, each gap once as not answered and once as "I don't know"."""
    story = Checkup(tmp_path / "ws")
    story.household()
    story.document(FICA_W2)
    story.file(GATE)
    story.history(filed_on="2026-04-10", amended_before=False, irs_changed=False,
                  payments=[{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}])
    for question, value in STAYS.items():
        story.say(question, value)
    story.say("citizenship", "BR")
    story.settle()
    whole = story.get("checkup")
    assert whole["residency"]["status"] == "nonresident" and whole["computed"] is not None
    figures = {line["amount"] for lines in whole["computed"]["forms"].values() for line in lines} - {"0.00"}
    figures -= {f"{int(v.replace(',', '')):.2f}" for v in GATE.values()} | {f"{int(v):.2f}" for v in FICA_W2.values()}
    figures.add(whole["totals"]["recomputed"]["outcome"]["amount"])
    assert len(figures) > 1

    tried = 0
    for size in range(len(STAYS)):
        for given in itertools.combinations(STAYS, size):
            for gap in ("clear", "unknown"):
                for question in reversed(STAYS):
                    story.put(question, state="clear")
                for question in STAYS:
                    if question in given:
                        story.put(question, STAYS[question])
                    elif gap == "unknown":
                        story.put(question, state="unknown")
                view, draft = story.get("checkup"), story.ok("POST", "checkup/amendment")
                text = words([view, draft, story.get("return-questions")])
                assert view["residency"] is None, given
                assert_no_figure(view)
                assert not [f for f in figures if f in text], (given, gap)
                assert draft["result"] is None and view["fica"]["amount"] is None
                assert view["form_check"]["code"] == "residency_not_settled" and view["form_check"]["expected"] is None
                tried += 1
    assert tried == 2 * (2 ** len(STAYS) - 1)


@pytest.mark.parametrize("missing", ["us_status", "birth_date", "marital_status", "dependents"])
def test_an_open_answer_of_a_citizen_gives_no_figure(tmp_path, missing):
    story = gate(tmp_path / "ws")
    story.say(missing, state="clear")
    view = story.get("checkup")
    assert_no_figure(view)
    assert "385" not in words(view)
    assert view["summary"]["income_tax"] != "none_found"


# ── who files what ───────────────────────────────────────────────────────────
def test_a_nonresident_who_filed_form_1040(story):
    story.household()
    story.stay(*F1, country="CN")
    story.document(FICA_W2)
    story.file(GATE)
    view = story.get("checkup")                                  # before the questions: the form is already told
    assert (view["form_check"]["code"], view["form_check"]["expected"]) == ("other_form", "1040-NR")
    assert_no_figure(view)
    page = story.get("return-questions")
    treaty = next(q for q in page["questions"] if q["id"] == "treaty_exemption")
    assert (treaty["state"], treaty["value"], treaty["treaty"]["country"]) == ("open", None, "CN")   # never preselected
    story.settle()
    view = story.get("checkup")
    assert_codes(view)
    assert view["computed"]["form"] == "1040-NR" and view["line_diffs"] == []
    assert "other_form_not_compared" in {u["code"] for u in view["unable"]}
    assert view["summary"] == {"income_tax": "differences_found", "fica": "found"}
    # 4,216 + 986, in its own box: no part of the income tax.
    assert (view["fica"]["amount"], view["fica"]["findings"][0]["code"]) == ("5202.00", "withheld_while_exempt")
    assert "5202.00" not in json.dumps(view["totals"])


def test_a_first_year_choice_is_offered_made_and_kept_while_a_question_is_open(story):
    story.household()
    story.stay("H-1B", "2025-08-01", country="BR", y2026=183)
    story.document({"1": "60000", "2": "6000"})
    story.file({"1a": "60,000", "25a": "6,000"})
    assert story.get("checkup")["form_check"]["expected"] == "1040-NR"
    offered = next(q for q in story.get("return-questions")["questions"] if q["id"] == "first_year_choice")
    # The return is behind the person, so the question is whether it made the choice.
    assert (offered["value"], offered["optional"], offered["needed"], offered["control"]) == (None, True, False, "yes_no")
    assert story.get("checkup")["next"][0]["code"] == "answer_questions"
    assert story.answer("first_year_choice", True).status_code == 200
    # Other questions are open, so there is no figure. The choice is already part of the comparison.
    view = story.get("checkup")
    assert_no_figure(view)
    assert (view["form_check"]["code"], view["form_check"]["expected"]) == ("dual_status_statement", "1040")
    assert view["residency"]["first_year_choice"] == "make"
    page = story.settle()
    # The box beside the address changes no figure, so its question is the one that may stay open.
    assert [(q["id"], q["optional"]) for q in page["questions"] if q["state"] != "answered"] == [("main_home_in_us", True)]
    view = story.get("checkup")
    assert_codes(view)
    assert view["computed"]["form"] == "1040" and view["form_check"]["code"] == "dual_status_statement"
    assert "answer_questions" not in {step["code"] for step in view["next"]}
    # Of 2026 only a number of days is known, not the day from which the choice could count.
    assert story.ok("POST", "checkup/amendment")["open"] == [{"code": "first_year_choice_day_unknown", "params": {}}]
    story.answer("first_year_choice", state="clear")
    assert story.get("checkup")["form_check"]["expected"] == "1040-NR"
    # Yes would make any draft from the figures of Form 1040-NR void.
    assert story.ok("POST", "checkup/amendment")["open"] == [{"code": "first_year_choice_not_recorded", "params": {}}]


@pytest.mark.parametrize(("today", "is_open"), [(date(2026, 6, 1), False), (date(2026, 6, 2), True)])
def test_every_page_says_the_same_about_the_first_year_choice(tmp_path, today, is_open):
    """A student until September 30, 2025, then H-1B: 92 days count in 2025 and none in 2024, so 2026 needs
    183 - 92/3 = 152 1/3 of them. The 153rd day of 2026 is June 2."""
    story = Checkup(tmp_path / "ws", client_for(tmp_path / "ws", today=lambda: today))
    story.household()
    story.stay("F-1", "2021-08-20", "student", country="CN")
    story.say("visa_periods", [{"status": "F-1", "activity": "student", "start": "2021-08-20", "end": "2025-09-30"},
                               {"status": "H-1B", "activity": None, "start": "2025-10-01", "end": None}])
    story.document(W2)
    story.file(GATE)
    assert ("first_year_choice_possible" in story.read()["conclusion"]["reason_codes"]) is is_open
    assert ("first_year_choice" in {q["id"] for q in story.get("return-questions")["questions"]}) is is_open
    story.settle()
    view = story.get("checkup")
    assert view["computed"]["form"] == "1040-NR"
    assert ("first_year_choice_not_recorded" in view["form_check"]["conditions"]) is is_open
    # That is said once: the note is for somebody whose return is still to be made.
    assert "first_year_choice_available" not in {n["code"] for n in view["computed"]["notes"]}


# ── the questions ────────────────────────────────────────────────────────────
def test_only_a_question_that_is_shown_takes_an_answer(tmp_path):
    story = gate(tmp_path / "ws")
    for question, person, value, error in (
            ("treaty_exemption", "taxpayer", "claim", "question_not_available"), ("blind", "spouse", True, "question_not_available"),
            ("ZZ-secret", "taxpayer", True, "question_not_available"), ("blind", "taxpayer", "ZZ-secret", "invalid_request")):
        r = story.answer(question, value, person=person)
        assert (r.status_code, code(r)) == (422, error) and "ZZ" not in r.text
    assert story.answer("blind", state="unknown").status_code == 200
    q = next(q for q in story.get("return-questions")["questions"] if q["id"] == "blind")
    assert (q["state"], q["value"]) == ("unknown", None)
    view = story.get("checkup")
    assert_no_figure(view)
    assert view["problems"] == [{"code": "question_unknown", "kind": "unknown", "params": {"question": "blind", "person": "taxpayer"}}]


def test_a_question_about_a_dependent_is_asked_here_and_nowhere_else(story):
    """The list of dependents is complete; only the calculator's own questions about the child are open."""
    story.say("us_status", "citizen")
    story.household(dependents=[{"name": "Robin Example", "relationship": "child", "born": "2015-02-03", "has_ssn": True, "us_status": "us"}])
    story.document(W2)
    page = story.get("return-questions")
    assert {q["id"] for q in page["questions"] if q["person"] == "dependent_1"} == {"lived_with_you"}  # and what follows from it later
    assert not [e for e in page["elsewhere"] if e.get("question") == "dependents"]
    page = story.settle(**WITH_KID)
    assert [e["question"] for e in page["elsewhere"]] == ["child_care"]         # this one is the questionnaire's


def test_what_belongs_elsewhere_says_where(story):
    story.say("us_status", "citizen")
    story.household()
    story.say("marital_status", state="clear")
    page = story.get("return-questions")
    assert {"place": "questionnaire", "step": "household", "question": "marital_status", "person": "taxpayer",
            "code": "question_open"} in page["elsewhere"]
    assert page["questions"] == [] or all(q["id"] != "marital_status" for q in page["questions"])
    story.say("marital_status", "unmarried")
    story.document({"1": "100", "2": "10"})
    story.document({"1": "100", "2": "10"}, payer="Example Systems")
    page = story.settle(same_document="same")
    assert [e["code"] for e in page["elsewhere"] if e["place"] == "documents"] == ["same_document_entered_twice"]


def test_a_married_person_is_asked_for_the_status(story):
    story.say("us_status", "citizen")
    story.household()
    story.say("marital_status", "married")
    story.document(W2)
    q = next(q for q in story.get("return-questions")["questions"] if q["id"] == "filing_status")
    assert (q["state"], q["value"], q["options"]) == (
        "open", None, ["married_filing_jointly", "married_filing_separately"])
    assert story.answer("filing_status", "married_filing_jointly").status_code == 200
    # Only now the spouse's birth date matters, and the questionnaire asks for it.
    assert {"spouse"} == {e["person"] for e in story.get("return-questions")["elsewhere"]}
    story.say("us_status", "citizen", person="spouse")
    story.say("birth_date", "1995-02-02", person="spouse")
    story.settle()
    # 68,000 - 31,500 = 36,500; tax at 36,525: 2,385 + 12% x 12,675 = 3,906. 6,800 - 3,906 = 2,894 back.
    assert story.get("checkup")["computed"]["outcome"] == {"kind": "refund", "amount": "2894.00"}


# ── every way to a question ──────────────────────────────────────────────────
STUDENT = [{"status": "F-1", "activity": "student", "start": "2021-08-15", "end": "2023-05-31"},
           {"status": "F-1", "activity": "opt", "start": "2023-06-01", "end": "2025-08-14"}]
KID = {"name": "Robin Example", "relationship": "child", "born": "2015-02-03", "has_ssn": True, "us_status": "us"}
SEPARATE = {"filing_status": "married_filing_separately", "married_at_year_end": True, "spouse_itemizes": False}
WITH_KID = {"can_be_claimed": True, "paid_home_cost": True, "ssn_valid_for_work": True, "lived_with_you": True, "lived_with_you_in_us": True, "credits_disallowed_before": False}
# What each person says first, and what they answer to the calculator. Everything else is answered only where a link leads.
PEOPLE = {
    "a citizen": ({"us_status": "citizen"}, {}),
    "a spouse abroad without income": (ABROAD, {**SEPARATE, "spouse_no_income_not_filing": True}),
    "a head of household with a spouse abroad without income": (
        {**ABROAD, "dependents": [KID]},
        {**SEPARATE, **WITH_KID, "filing_status": "head_of_household", "spouse_no_income_not_filing": True, "apart_last_six_months": False}),
    "a green card after years as a student": (
        {"us_status": "green_card", "green_card_since": "2025-08-15", "visa_periods": STUDENT, "first_entry": "2021-08-15",
         "presence": HERE}, {}),
    "a couple": ({"us_status": "citizen", "marital_status": "married", "spouse.us_status": "citizen"},
                 {"filing_status": "married_filing_jointly"}),
    "widowed in the year": ({"us_status": "citizen", "marital_status": "widowed", "spouse_death_year": 2025},
                            {"filing_status": "married_filing_jointly", "resident_all_year": True}),
    "widowed before, with a child": (
        {"us_status": "citizen", "marital_status": "widowed", "spouse_death_year": 2022, "dependents": [KID]}, WITH_KID),
    "a surviving spouse": ({"us_status": "citizen", "marital_status": "widowed", "spouse_death_year": 2024}, {}),
    "a student": ({"us_status": "neither", "visa_periods": [{**STUDENT[0], "start": "2023-08-15", "end": None}]}, {}),
}
# What each of them has to be asked, and once had no question on the page, or the wrong one.
ONCE_WITHOUT_A_PAGE = {
    "a spouse abroad without income": "spouse.birth_date",
    "a head of household with a spouse abroad without income": "spouse.birth_date", "widowed in the year": "spouse.birth_date",
    "a green card after years as a student": "taxpayer.citizenship", "widowed before, with a child": "taxpayer.child_care",
    "a student": "taxpayer.first_entry"}


@pytest.mark.parametrize("who", PEOPLE)
def test_a_link_to_a_question_leads_to_a_question(tmp_path, who):
    """A page that says "answer this elsewhere" must not be a dead end: the questionnaire shows that question, takes an
    answer to it, and stops asking for it."""
    first, said = PEOPLE[who]
    story = begin(tmp_path / "ws", first)
    followed: list[dict] = []
    while links := [e for e in story.settle(**said)["elsewhere"] if e["place"] == "questionnaire"]:
        link = next((e for e in links if e not in followed), None)
        assert link is not None, links                          # every one of them was answered, and is still asked for
        followed.append(link)
        story.read()
        shown = story.question(link["question"], link["person"])
        assert shown is not None and shown["step"] == link["step"], link
        story.say(link["question"], FITTING[link["question"]], person=link["person"])
    assert ONCE_WITHOUT_A_PAGE.get(who, "taxpayer.dependents") in {f"{e['person']}.{e['question']}" for e in followed}
    view = story.get("checkup")
    assert view["computed"] is not None, view["problems"]


def test_a_married_person_is_asked_about_both(tmp_path):
    """Accounts abroad and tax already paid of either spouse go on a joint return."""
    for marital, variant in (("married", "couple"), ("unmarried", None)):
        story = begin(tmp_path / marital, {"us_status": "citizen", "marital_status": marital})
        for question in ("foreign_accounts", "estimated_payments", "extension"):
            assert story.question(question).get("variant") == variant


def test_nobody_is_asked_for_a_citizenship_that_decides_nothing(tmp_path):
    for first in ({"us_status": "citizen"}, {"us_status": "green_card", "green_card_since": "2015-01-01"}):
        assert begin(tmp_path / first["us_status"], first).question("citizenship") is None


def test_answers_about_a_dependent_go_with_the_list(tmp_path):
    story = gate(tmp_path / "ws")
    path = next((tmp_path / "ws").rglob("interview.json"))
    kept = json.loads(path.read_text(encoding="utf-8"))
    kept["return_answers"]["dependent_1.full_time_student"] = True
    path.write_text(json.dumps(kept), encoding="utf-8")
    story.read()
    story.say("other_filers", False)
    assert "dependent_1.full_time_student" in json.loads(path.read_text(encoding="utf-8"))["return_answers"]
    mira = {"relationship": "child", "born": "2015-05-05", "has_ssn": True}
    story.say("dependents", [{"name": "Mira"} | mira])
    after = json.loads(path.read_text(encoding="utf-8"))["return_answers"]
    assert "dependent_1.full_time_student" not in after and "taxpayer.blind" in after
    kept = json.loads(path.read_text(encoding="utf-8"))
    kept["return_answers"]["dependent_1.full_time_student"] = True
    path.write_text(json.dumps(kept), encoding="utf-8")
    story.read()
    story.say("dependents", [{"name": "Myra"} | mira])  # a letter put right: the same child
    assert "dependent_1.full_time_student" in json.loads(path.read_text(encoding="utf-8"))["return_answers"]


def test_joint_figures_beside_the_return_of_one_spouse(tmp_path):
    """Two citizens, 68,000 and 20,000 of wages. He sent a return of his own and got 385. Together 56,500 are taxed with 6,306
    of the 7,800 withheld: 1,494 back. Whether 1,109 of it is still theirs depends on what she sent."""
    story = begin(tmp_path / "ws", {"us_status": "citizen", "marital_status": "married", "spouse.us_status": "citizen"})
    story.document({"1": "20000", "2": "1000"}, payer="Second Example", owner="spouse")
    story.file({**GATE, **dict.fromkeys(("25a", "25d", "33"), "6,800"), "34": "385", "35a": "385", "37": "0"},
               status="married_filing_separately")
    story.finish(filing_status="married_filing_jointly")
    for she_filed, open_, steps in ((None, None, ["add_history", "check_entries"]), (True, None, ["check_entries", "ask_professional"]),
                                    (False, "1109.00", ["check_entries", "read_draft"])):
        story.history(**SENT, refund_received="385", spouse_filed=she_filed)
        view = story.get("checkup")
        totals = view["totals"]
        assert [totals[side]["outcome"]["amount"] for side in ("as_filed", "recomputed")] == ["385.00", "1494.00"]
        assert (totals["difference"], totals["still_open"]) == (open_, open_)
        assert [step["code"] for step in view["next"]] == steps
        assert view["summary"]["income_tax"] == "differences_found"


# ── a joint return with a nonresident ────────────────────────────────────────
def test_a_joint_return_with_a_spouse_abroad_asks_for_the_statement_first(tmp_path):
    story = begin(tmp_path / "ws", ABROAD)
    story.file({**GATE, **dict.fromkeys(("25a", "25d", "33"), "6,800"), "34": "385", "35a": "385", "37": "0"}, status="married_filing_jointly")
    view = story.get("checkup")
    check = view["form_check"]
    assert (check["code"], check["expected"], check["statement"]) == ("joint_statement_unknown", None, True)
    assert "joint_statement_unknown" in {p["code"] for p in view["problems"]} and view["residency"]["status"] == "resident"
    assert_no_figure(view)
    assert view["summary"]["income_tax"] == "not_finished" and "form" not in {c["code"] for c in view["checked"]}
    # No statement: the return was not open to them like this, even where Form 1040 is the resident's form.
    assert story.history(joint_statement=False)["history"]["joint_statement"] is False
    check = story.get("checkup")["form_check"]
    assert (check["code"], check["conditions"], check["statement"]) == ("same_form", ["joint_return_without_statement"], True)
    # With it, both are residents all year, and nothing is said against the form. Nobody is asked again whether they choose.
    story.history(joint_statement=True)
    view = story.get("checkup")
    check = view["form_check"]
    assert (check["code"], check["conditions"], check["statement"]) == ("same_form", [], True)
    asked = {q["id"] for q in story.get("return-questions")["questions"]}
    assert "earlier_joint_choice" in asked and "joint_choice" not in asked
    assert_no_figure(view)
    assert_codes(view)


def test_two_nonresidents_are_told_that_no_joint_return_is_open_to_them(tmp_path):
    story = begin(tmp_path / "ws", TWO_NONRESIDENTS)
    # "A nonresident alien filing Form 1040-NR cannot have a Married filing jointly or a Head of household filing status"
    # (Instructions for Form 1040-NR (2025), p. 2). One status is left, so there is nothing to ask.
    assert "filing_status" not in {q["id"] for q in story.get("return-questions")["questions"]}
    story.file(GATE, status="married_filing_jointly")
    check = story.get("checkup")["form_check"]
    assert check["conditions"].count("joint_return_of_two_nonresidents") == 1 and check["statement"] is False
    assert (check["code"], check["expected"]) == ("other_form", "1040-NR")


# ── after the return was sent ────────────────────────────────────────────────
@pytest.fixture(scope="module")
def left_out(tmp_path_factory):
    return with_a_w2_left_out(tmp_path_factory.mktemp("left_out") / "ws")


@pytest.mark.parametrize(("who", "note"), [("irs_changed", "already_changed_by_irs"), ("amended_before", "already_amended")])
def test_a_bill_that_takes_the_refund_back_leaves_nothing_open(left_out, who, note):
    """Typed as they stand on a Form CP2000 or on Form 1040-X: line 20 has the refund in it."""
    left_out.history(**{**SENT, who: True}, **BILL)
    view = left_out.get("checkup")
    totals = view["totals"]
    assert (totals["difference"], totals["still_open"]) == ("0.00", "-4050.00")       # changed, and not paid yet
    assert view["summary"]["income_tax"] == "balance_unpaid"
    left_out.history(**{**SENT, who: True, "payments": [BILL_PAID]}, **BILL)
    view = left_out.get("checkup")
    totals = view["totals"]
    assert_codes(view)
    assert (totals["difference"], totals["code"], totals["still_open"]) == ("0.00", "no_difference", "0.00")
    assert totals["irs_adjusted"]["outcome"] == {"kind": "owed", "amount": "1945.00"}
    assert totals["notes"] == [{"code": "bill_includes_refund", "params": {"refund": "2105.00"}}, {"code": note, "params": {}}]
    assert view["summary"]["income_tax"] == "already_changed" and view["line_diffs"]
    draft = left_out.ok("POST", "checkup/amendment")
    assert draft["result"] is None and [m["code"] for m in draft["missing"]] == ["already_changed"]


def test_interest_in_a_payment_is_asked_for_and_is_no_refund(left_out):
    """The bill of 4,050 was paid with 63 of interest. The difference is no refund, and once it is told all is settled."""
    paid = {**BILL_PAID, "amount": "4113"}
    for interest, open_, notes, step in ((None, None, ["payment_may_hold_interest"], "add_history"), ("63", "0.00", [], "keep_papers"),
                                         ("0", "63.00", [], "check_payments")):
        left_out.history(**{**SENT, "irs_changed": True, "payments": [{**paid, "interest": interest}]}, **BILL)
        view = left_out.get("checkup")
        totals = view["totals"]
        assert_codes(view)
        assert (totals["paid"], totals["interest"], totals["still_open"]) == ("4113.00", f"{interest or 0}.00", open_)
        assert [n["code"] for n in totals["notes"] if "interest" in n["code"]] == notes and [s["code"] for s in view["next"]] == [step]
        assert all(n["params"] == {"amount": "63.00"} for n in totals["notes"] if "interest" in n["code"])


def on_wages(root, wages, withheld, lines, **more):
    """A single citizen with one Form W-2 whose Form 1040 has the standard deduction of 15,750. ``lines`` go on top."""
    story = Checkup(root)
    story.say("us_status", "citizen")
    story.household(**more)
    story.document({"1": str(wages), "2": str(withheld)})
    story.file({**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), f"{wages:,}"), **dict.fromkeys(("12e", "14"), "15,750"),
                "15": f"{wages - 15750:,}", **dict.fromkeys(("25a", "25d"), f"{withheld:,}"), **lines})
    return story


def test_a_payment_with_form_4868_counts_once_also_when_it_is_named_twice(tmp_path):
    """118,000 - 15,750 = 102,250, tax 17,409; 16,500 withheld, so 909 short. Paid once, on April 14, and named both as paid
    with the extension and as a payment. The return left it off Schedule 3, line 10: it asked for 909 that were paid."""
    tax = dict.fromkeys(("16", "18", "22", "24"), "17,409")
    story = on_wages(tmp_path / "ws", 118_000, 16_500, {**tax, "33": "16,500", "37": "909"}, extension="Form 4868")
    story.settle(extension_paid="909")
    once = {"payments": [{"kind": "with_return", "amount": "909", "paid_on": "2026-04-14"}], "filed_on": "2026-09-10", "extended": True}
    story.history(**{**SENT, **once})
    view = story.get("checkup")
    totals = view["totals"]
    assert_codes(view)
    assert (totals["difference"], totals["still_open"]) == ("909.00", "0.00")  # not 909 to come back
    assert {"code": "extension_payment_counted_once", "params": {"amount": "909.00"}} in totals["notes"]
    assert view["next"][0] == {"code": "check_extension_payment", "params": {"on_return": "0.00", "expected": "909.00"}}
    # Line 16 of Form 1040-X has the payment, whatever the return says. No draft makes a claim of it.
    draft = story.ok("POST", "checkup/amendment")
    assert draft["result"] is None and "extension_payment_differs" in [m["code"] for m in draft["missing"]]


@pytest.mark.parametrize("paid", [False, True])
def test_a_bill_that_these_figures_do_not_owe_is_to_be_answered(tmp_path, paid):
    """90,000 - 15,750 = 74,250, tax 11,255; 11,900 withheld, 645 back. That was right. The IRS made it 11,695 and asks
    for 440."""
    story = on_wages(tmp_path / "ws", 90_000, 11_900, {
        **dict.fromkeys(("16", "18", "22", "24"), "11,255"), "33": "11,900", "34": "645", "35a": "645"})
    story.settle()
    since = [{"kind": "after_filing", "amount": "440", "paid_on": "2026-11-02", "interest": "0"}] if paid else []
    story.history(**{**SENT, "irs_changed": True, "refund_received": "645", "payments": since, "irs_adjusted": {
        "total_tax": "11695", "total_payments": "11900", "owed": "440"}})
    view = story.get("checkup")
    totals = view["totals"]
    assert_codes(view)
    assert (totals["difference"], totals["still_open"]) == ("440.00", "440.00" if paid else "0.00")
    bill = {"code": "irs_bill_not_owed", "params": {"bill": "440.00", "amount": "440.00"}}
    said = {c["code"] for c in totals["connection"]}
    # Unpaid, the letter stands until somebody answers it. Paid, there is something to claim.
    assert (bill in totals["connection"], "nothing_moves" in said) == (not paid, False)
    assert (view["next"][0] == {"code": "answer_irs", "params": bill["params"]}) is not paid


def test_money_still_owed_is_no_question_of_choice(left_out):
    left_out.history(**SENT, refund_received="2105")
    view = left_out.get("checkup")
    assert (view["totals"]["difference"], view["totals"]["code"]) == ("-4050.00", "in_the_irs_favour")
    assert view["summary"]["income_tax"] == "differences_found" and view["totals"]["notes"] == []
    interest = next(d for d in view["deadlines"] if d["code"] == "interest_from")
    assert (interest["date"], interest["passed"]) == ("2026-04-15", True) and "p17" in interest["citations"][0]["url"]


def test_a_refund_that_has_not_come_is_said(left_out):
    left_out.history(**SENT, refund_received="0", refund_difference="not_yet_issued")
    totals = left_out.get("checkup")["totals"]
    assert totals["notes"] == [{"code": "refund_not_arrived", "params": {"amount": "2105.00"}}]
    assert (totals["still_open"], totals["direction"]) == ("-1945.00", "pay")
    # Line 18 of Form 1040-X takes the 2,105 back all the same, so the draft says it too.
    draft = left_out.ok("POST", "checkup/amendment")
    assert (draft["result"]["bottom_line"], draft["direction"], draft["notes"]) == ("-4050.00", "pay", totals["notes"])


def test_too_large_a_refund_that_has_not_come_is_no_tax_to_pay(tmp_path):
    """7,000 withheld on the return and 6,800 on the W-2: 585 back instead of 385, and nothing has come yet."""
    story = gate(tmp_path / "ws")
    wrong = {**GATE, "25a": "7000", "25d": "7000", "33": "7000", "34": "585", "35a": "585"}
    wrong.pop("37")
    story.ok("PUT", "filed", {"form": "1040", "filing_status": "single", "lines": typed(wrong),
                              "revision": story.get("filed")["revision"]})
    story.history(**SENT, refund_received="0", refund_difference="not_yet_issued")
    view, draft = story.get("checkup"), story.ok("POST", "checkup/amendment")
    totals = view["totals"]
    # An amendment would go the way of more tax. That nothing is to be paid now is for ``still_open`` to say.
    assert (totals["difference"], totals["still_open"], totals["direction"]) == ("-200.00", "385.00", "pay")
    assert "interest_from" not in [d["code"] for d in view["deadlines"]] and "pay_balance" not in [s["code"] for s in view["next"]]
    assert (draft["result"]["bottom_line"], draft["direction"], draft["interest_from"]) == ("-200.00", "pay", None)
    assert [(c["code"], *c["params"].values()) for c in draft["totals"]["connection"]] == [
        ("on_its_way", "585.00"), ("refund_less", "385.00", "200.00")]
    assert draft["notes"] == totals["notes"] == [{"code": "refund_not_arrived", "params": {"amount": "585.00"}}]


@pytest.mark.parametrize(("sent", "disaster", "note"), [
    ("2026-04-10", None, {"code": "claim_time_passed", "params": {}}),
    ("2026-08-20", False, {"code": "claim_limited", "params": {"limit": "215.00"}}),
    ("2026-08-20", None, {"code": "claim_may_be_late", "params": {}}),
])
def test_what_time_has_left_of_a_claim_is_on_both_pages(tmp_path, sent, disaster, note):
    """On June 1, 2029: the return of April 2026 can no longer be claimed on. One sent late, in August 2026, still can,
    but the claim no longer reaches what was withheld, only the 215 paid with it. Where the IRS gave more time because of a
    disaster, it can still reach all of it, so as long as nobody has said there was none that is not called over."""
    story = gate(tmp_path / "ws")
    story.client = client_for(tmp_path / "ws", today=lambda: date(2029, 6, 1))
    story.history(**{**SENT, "filed_on": sent, "abroad": False, "disaster": disaster,
                     "payments": [{"kind": "with_return", "amount": "215", "paid_on": sent}]})
    view, draft = story.get("checkup"), story.ok("POST", "checkup/amendment")
    assert view["totals"]["difference"] == "600.00" and view["totals"]["notes"] == [note] == draft["notes"]
    assert view["totals"]["direction"] == draft["direction"] == (None if note["code"] == "claim_time_passed" else "claim")
    assert draft["result"]["bottom_line"] == "600.00"


# ── an amendment draft ───────────────────────────────────────────────────────
def test_an_amendment_draft_says_what_is_missing_and_then_shows_the_columns(tmp_path):
    story = gate(tmp_path / "ws")
    draft = story.ok("POST", "checkup/amendment")
    assert draft["result"] is None and {m["code"] for m in draft["missing"]} <= set(AMENDMENT_CODES)
    assert {"amended_before_unknown", "irs_change_unknown"} <= {m["code"] for m in draft["missing"]}
    story.history(filed_on="2026-04-10", extended=False, amended_before=False, irs_changed=False,
                  payments=[{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}])
    before = story.get("filed")["revision"]
    draft = story.ok("POST", "checkup/amendment")
    assert (draft["op"], draft["form"], draft["switch"], draft["missing"]) == ("form_1040x", "1040", False, [])
    row = next(c for c in draft["result"]["columns"] if c["line"] == "12")
    assert (row["original"], row["net_change"], row["correct"]) == ("6200.00", "600.00", "6800.00")
    lines = {x["line"]: x["amount"] for x in draft["result"]["lines"]}
    # 6,800 withheld + 215 paid = 7,015; less the tax of 6,415: 600.
    assert (lines["16"], lines["17"], lines["22"], draft["result"]["bottom_line"]) == ("215.00", "7015.00", "600.00", "600.00")
    assert story.get("filed")["revision"] == before
    assert "confirm" not in draft["result"] and "calc" not in json.dumps(draft)
    # What the page needs to connect the amounts is what the results have, and the text for the form says why first.
    view = story.get("checkup")
    assert draft["totals"] == view["totals"] and [(c["code"], *c["params"].values()) for c in draft["totals"]["connection"]] == [
        ("paid", "215.00"), ("refund_more", "385.00", "600.00")]
    assert (draft["filed_status"], draft["expected_status"], draft["further"]) == ("single", "single", False)
    assert re.search(r"withheld.+\$6,200.+Form W-2 shows \$6,800", draft["result"]["explanation"][0])
    # Only that there is a draft is known to the results. Its own figures wait until the person asks.
    assert "read_draft" in [s["code"] for s in view["next"]] and "7015" not in words(view) and "Form W-2 shows" not in json.dumps(view)


def test_a_draft_names_the_schedules_papers_and_states_that_go_with_it(tmp_path):
    """Instructions for Form 1040-X (12/2025), pp. 2 and 11: the schedules that are new or change, and the Forms W-2 that
    support a change. Schedule B is due above 1,500 of interest (Instructions for Schedule B (2025), p. 1)."""
    story = gate(tmp_path / "ws")
    story.history(**{**SENT, "payments": [{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}]})

    def goes_with() -> tuple[dict, list, list | None]:
        draft = story.ok("POST", "checkup/amendment")
        assert draft["result"] is not None and draft["open"] == []
        return {a["form"]: {x["line"]: x["amount"] for x in a["lines"]} for a in draft["attach"]}, draft["papers"], draft["states"]

    assert goes_with() == ({}, ["W-2"], None)  # 600 more of withholding, and nobody has said in which state
    year = {"start": "2025-01-01", "end": "2025-12-31"}
    for lived, worked, employer, states in (("TX", "TX", None, []), ("WA", "WA", None, []), ("CA", "CA", None, ["CA"]),
                                            ("NJ", "NY", None, ["NJ", "NY"]), ("TX", "TX", "NY", None)):
        story.say("state_periods", {
            "lived": [{"state": lived, **year}], "no_us_home": False, "no_us_work": False,
            "worked": [{"state": worked, **year, "remote": employer is not None, "employer_state": employer}]})
        found = goes_with()[2]
        assert (found and sorted(found)) == states, (lived, worked, employer)
    story.document({"1": "2000"}, kind="1099-INT", payer="Example Bank")
    story.settle()
    schedules, papers, _ = goes_with()
    assert (schedules.keys(), schedules["sched_b"]["4"], papers) == ({"sched_b"}, "2000.00", ["W-2"])


def test_lines_nobody_looked_at_are_blank_with_one_request(tmp_path):
    """The page asks once whether they are all blank. One PUT with the saved return and these lines says so."""
    story = gate(tmp_path / "ws")
    story.history(**{**SENT, "payments": [{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}]})
    whole = {name: line for name, line in typed(GATE)["f1040"].items() if name in GATE}
    few = {name: line for name, line in whole.items() if name not in ("14", "18", "22")}

    def put(lines: dict) -> dict:
        now = story.get("filed")
        body = {k: v for k, v in (now["filed"] or {}).items() if k != "to_confirm"}
        story.ok("PUT", "filed", {**body, "form": "1040", "filing_status": "single", "lines": {"f1040": lines}, "revision": now["revision"]})
        return story.ok("POST", "checkup/amendment")

    draft = put(few)
    # Credits could be between line 16 and line 24, in equal amounts: 17 and 23 with 21. The rest is proved by the sums.
    assert draft["open_lines"] == [{"form": "f1040", "line": name, "state": "not_given"} for name in ("17", "21", "23")]
    assert draft["result"] is None and draft["blank_fits"] is True and "read_draft" in [s["code"] for s in story.get("checkup")["next"]]
    draft = put({**story.get("filed")["filed"]["lines"]["f1040"], **{x["line"]: {"state": "blank", "how": "typed"} for x in draft["open_lines"]}})
    assert (draft["missing"], draft["open_lines"], draft["result"]["bottom_line"]) == ([], [], "600.00")
    # Without the deduction and the withholding in between, the lines cannot all be blank, and that is not asked.
    draft = put({name: line for name, line in few.items() if name not in ("12e", "25a", "25d")})
    assert draft["blank_fits"] is False and {"12e", "25d"} <= {x["line"] for x in draft["open_lines"]}
    # One that could not be read has something on it.
    draft = put({**few, "21": {"state": "unread", "how": "position", "page": 2}})
    assert {x["line"]: x["state"] for x in draft["open_lines"]} == {"17": "not_given", "21": "unread", "23": "not_given"}


def test_a_line_to_confirm_is_named_by_the_draft(tmp_path):
    """25d is all of line 33, so the other lines prove 6,200. Read as that, the line needs nobody to look at it for the draft;
    read as anything else, it does."""
    story = gate(tmp_path / "ws")
    lines = typed(GATE)
    for read, asked in (("6200", []), ("6800", [{"form": "f1040", "line": "25d", "state": "to_confirm"}])):
        lines["f1040"]["25d"] = {"state": "amount", "amount": read, "how": "position", "page": 2}
        story.ok("PUT", "filed", {"form": "1040", "filing_status": "single", "lines": lines, "revision": story.get("filed")["revision"]})
        draft = story.ok("POST", "checkup/amendment")
        assert draft["result"] is None and draft["open_lines"] == asked
        assert ("line_not_confirmed" in {m["code"] for m in draft["missing"]}) is bool(asked)
        view = story.get("checkup")
        assert view["to_confirm"] == [{"form": "f1040", "line": "25d"}] and view["next"][0]["code"] == "confirm_lines"


# ── the shape ────────────────────────────────────────────────────────────────
def test_money_is_text_and_the_engines_sentences_stay_inside(tmp_path):
    story = gate(tmp_path / "ws")
    view = story.get("checkup")

    def numbers(value, path=""):
        if isinstance(value, dict):
            return [x for k, v in value.items() for x in numbers(v, f"{path}.{k}")]
        if isinstance(value, list):
            return [x for v in value for x in numbers(v, path)]
        return [path] if isinstance(value, (int, float)) and not isinstance(value, bool) else []

    assert set(numbers(view)) <= {".year", ".checked.count"}
    long = [s for s in strings(view) if len(s.split()) > 3 and not re.fullmatch(r"[\w.() +\-*/,=><]+", s)]
    assert long == [], long
    for form in view["computed"]["forms"].values():
        assert all(re.fullmatch(r"-?[0-9]+\.[0-9]{2}", line["amount"]) for line in form)


def test_every_answer_the_helper_gives_belongs_to_a_question():
    from taxfill_core.compute_return import all_questions

    assert set(ORDINARY) <= {i for i, q in all_questions().items() if q.stored} | {"married_at_year_end", "ssn_valid_for_work"}
