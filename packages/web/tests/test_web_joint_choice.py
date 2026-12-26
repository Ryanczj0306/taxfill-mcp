"""The joint return by choice (IRC 6013(g), (h)) as the pages get it: who has it, what it leads to beside the returns without it,
and what the couple says. All people and amounts are invented; the tax is worked by hand from the 2025 tables."""
from __future__ import annotations

from datetime import date

import pytest
from checkup_client import ABROAD, FROM_OCTOBER, GATE, SENT, TWO_NONRESIDENTS, Checkup, a_couple, answer_rest
from web_client import client_for

def ways(view: dict) -> dict[str, tuple[str, str, str]]:
    return {w["way"]: (w["amounts"]["income"], w["amounts"]["total_tax"], w["back"]) for w in view["ways"]}


def test_a_spouse_abroad(tmp_path):
    """Joint: 68,000 - 31,500 = 36,500. The Tax Table has 10% of 23,850 + 12% of 12,675 = 3,906 (36,525). Without the choice, married
    filing separately: 68,000 - 15,750 = 52,250, 6,415 as for a single person."""
    story = a_couple(tmp_path / "ws", ABROAD)
    view = story.get("joint-choice")
    assert view["joint"]["state"] == "open" and view["joint"]["options"] == [
        {"section": "g", "first_year_choices": [], "names": ["spouse"], "met": True, "day": None}]
    assert ways(view) == {"joint_by_choice": ("68000.00", "3906.00", "2894.00"), "without_choice": ("68000.00", "6415.00", "385.00")}
    # Nobody has decided. The page can lead them to their two cards, and nothing is picked there.
    assert (view["answers"], view["question"]) == ({"taxpayer": None, "spouse": None}, "taxpayer.joint_choice")
    cards = {(q["person"], q["id"]): q for q in story.get("return-questions")["questions"]}
    for person in ("taxpayer", "spouse"):
        card = cards[person, "joint_choice"]
        assert (card["options"], card["value"], card["needed"], card["optional"]) == (["choose", "do_not_choose"], None, False, True)


def test_not_sure_changes_nothing_and_says_what_is_missing(tmp_path):
    story = a_couple(tmp_path / "ws", ABROAD)
    before = story.get("joint-choice")["ways"]
    assert story.answer("joint_choice", "choose").status_code == 200
    assert story.answer("joint_choice", person="spouse", state="unknown").status_code == 200
    view = story.get("joint-choice")
    assert (view["answers"], view["question"]) == ({"taxpayer": "choose", "spouse": "unknown"}, "spouse.joint_choice")
    assert view["ways"] == before
    assert story.get("calculation")["computed"] is None  # one of the two is no choice, and nobody picked another way
    story.answer("filing_status", "married_filing_jointly")
    assert ("question_unknown", {"question": "joint_choice", "person": "spouse"}) in [
        (p["code"], p["params"]) for p in story.get("calculation")["problems"]]


@pytest.mark.parametrize(("said", "form", "back"), [("choose", "married_filing_jointly", "2894.00"),
                                                   ("do_not_choose", "married_filing_separately", "385.00")])
def test_the_figures_of_the_way_they_take(said, form, back, tmp_path):
    """Either way one filing status is left, and nobody is asked for it."""
    story = a_couple(tmp_path / "ws", ABROAD)
    for person in ("taxpayer", "spouse"):
        story.answer("joint_choice", said, person=person)
    assert "filing_status" not in {q["id"] for q in story.get("return-questions")["questions"]}
    computed = answer_rest(story).get("calculation")["computed"]
    assert (computed["filing_status"], computed["outcome"]["amount"]) == (form, back)


def test_two_who_have_to_wait_for_the_first_year_choice(tmp_path):
    """F-1 and F-2 until September. 92 days in 2025 count, a third is 30 2/3: the test of 2026 is met with 153 days, on June 2."""
    story = a_couple(tmp_path / "ws", FROM_OCTOBER)
    assert story.read()["conclusion"]["status"] == "nonresident"
    view = story.get("joint-choice")
    assert [(o["section"], o["first_year_choices"], o["met"], o["day"]) for o in view["joint"]["options"]] == [
        ("g", ["taxpayer"], False, "2026-06-02"), ("g", ["spouse"], False, "2026-06-02"), ("h", ["taxpayer", "spouse"], False, "2026-06-02")]
    # Nobody has to want a joint return first: without the choice there is none on the list.
    assert view["question"] == "taxpayer.joint_choice"
    assert view["extension"] == {"tax": view["ways"][-1]["amounts"]["total_tax"], "paid": "6800.00", "to_pay": "3080.00"}
    for person in ("taxpayer", "spouse"):
        story.answer("joint_choice", "choose", person=person)
    asked = {(q["person"], q["id"]) for q in story.get("return-questions")["questions"] if q["needed"]}
    assert {("taxpayer", "first_year_choice"), ("spouse", "first_year_choice")} <= asked


def test_a_return_that_was_sent(tmp_path):
    """The joint return had 385 back, and they got it. With the choice 2,894 is right: 2,509 more. Without it 385: nothing is left."""
    story = a_couple(tmp_path / "ws", ABROAD, kind="checkup")
    lines = {**GATE, **dict.fromkeys(("25a", "25d", "33"), "6,800"), "34": "385", "35a": "385", "37": "0"}
    story.file(lines, status="married_filing_jointly")
    story.history(**SENT, joint_statement=False)
    view = story.get("joint-choice")
    assert [w["still"] for w in view["ways"]] == [None, None] and view["made"] is False  # nobody has said what came back
    story.history(**SENT, joint_statement=False, refund_received="385", spouse_filed=False)
    view = story.get("joint-choice")
    assert {w["way"]: (w["back"], w["still"]) for w in view["ways"]} == {
        "joint_by_choice": ("2894.00", "2509.00"), "without_choice": ("385.00", "0.00")}
    story.history(**SENT, joint_statement=True, refund_received="385", spouse_filed=False)
    assert story.get("joint-choice")["made"] is True


def test_the_page_says_when_a_return_that_waits_can_be_sent(tmp_path):
    story = a_couple(tmp_path / "ws", FROM_OCTOBER)
    assert story.get("calculation")["wait"] is None
    for person in ("taxpayer", "spouse"):
        story.answer("joint_choice", "choose", person=person)
    for person in ("taxpayer", "spouse"):
        assert story.answer("first_year_choice", "make", person=person).status_code == 200
    answer_rest(story)
    assert story.get("calculation")["wait"] == {"day": "2026-06-02"}


def test_the_papers_of_the_spouse_stay_while_nothing_is_decided(tmp_path):
    """They count on the joint return, so nobody is told to take them out: what is missing is the decision."""
    story = a_couple(tmp_path / "ws", FROM_OCTOBER)
    story.document({"1": "20000", "2": "1000"}, payer="Second Example", owner="spouse")

    def missing():
        return [(p["code"], p["params"].get("person")) for p in story.get("calculation")["problems"]]

    assert missing() == [("question_open", "taxpayer"), ("question_open", "spouse")]
    story.answer("joint_choice", "choose")
    assert missing() == [("question_open", "spouse")]
    story.answer("joint_choice", "do_not_choose", person="spouse")
    assert missing() == [("document_owner_not_covered", None)]


def test_two_students_have_no_choice(tmp_path):
    story = a_couple(tmp_path / "ws", TWO_NONRESIDENTS, citizenship="CN")
    view = story.get("joint-choice")
    assert (view["joint"]["state"], view["joint"]["reasons"], view["ways"], view["question"]) == ("not_open", ["nobody_a_resident"], [], None)
    assert story.read()["conclusion"]["joint"] == view["joint"]
    assert not {"joint_choice", "filing_status"} & {q["id"] for q in story.get("return-questions")["questions"]}


def test_nothing_is_said_to_a_couple_that_needs_no_choice(tmp_path):
    story = Checkup(tmp_path / "ws", kind="new")
    assert story.get("joint-choice")["joint"] is None and story.read()["conclusion"]["joint"] is None  # nothing is known yet
    story.say("us_status", "citizen")
    story.say("marital_status", "married")
    story.say("us_status", "citizen", person="spouse")
    assert story.get("joint-choice")["joint"] is None and story.read()["conclusion"]["joint"] is None


@pytest.mark.parametrize("year", [2024, 2026])
def test_the_questionnaire_of_another_year_names_the_choice_too(year, tmp_path):
    story = Checkup(tmp_path / "ws", client=client_for(tmp_path / "ws", today=lambda: date(2026, 12, 22)), kind="new", year=year)
    for key, value in ABROAD.items():
        person, _, question = key.rpartition(".")
        story.say(question, value, person=person or "taxpayer")
    assert story.conclusion["joint"]["options"][0]["section"] == "g"
