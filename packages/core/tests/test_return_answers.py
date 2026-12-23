"""The calculator's questions, round after round, and where the answers go. Invented data, some of it from hand_cases."""
from __future__ import annotations

import pytest
from test_compute_facts import FAMILY, STUDENT, couple

from hand_cases import TODAY, load, settle
from taxfill_core.checkup import checkup_facts
from taxfill_core.compute.questions import Question
from taxfill_core.compute_return import all_questions
from taxfill_core.entered_documents import create_document, delete_document
from taxfill_core.return_answers import (
    ReturnAnswerError,
    return_questions,
    save_return_answer,
    without_dependents,
)
from taxfill_core.workspace import Workspace, WorkspaceConflictError


def shown(ws):
    return {q.key: q for q in return_questions(ws, today=TODAY).questions}


def say(ws, question, value=None, *, person="taxpayer", state="answered", revision=None):
    revision = return_questions(ws, today=TODAY).revision if revision is None else revision
    return save_return_answer(ws, question=question, person=person, state=state, value=value, revision=revision, today=TODAY)


def drop(ws, *keys):
    """Take stored answers away, to have them asked again."""
    interview = ws.load_interview()
    interview["return_answers"] = {k: v for k, v in interview["return_answers"].items() if k not in keys}
    ws.save_answers(interview=interview)


def test_open_answered_unknown_and_open_again(tmp_path):
    _, _, ws = settle(load("rw01_single_68000"), tmp_path)
    assert {q.state for q in shown(ws).values()} == {"answered"} and not any(q.needed for q in shown(ws).values())
    drop(ws, "taxpayer.blind")
    q = return_questions(ws, today=TODAY).questions[0]
    assert (q.key, q.state, q.value, q.needed, q.control) == ("taxpayer.blind", "open", None, True, "yes_no")
    assert next(x for x in say(ws, "blind", False).questions if x.id == "blind").value is False
    assert checkup_facts(ws, today=TODAY).facts is not None
    after = say(ws, "blind", state="unknown")
    q = next(x for x in after.questions if x.id == "blind")
    assert (q.state, q.value, q.needed) == ("unknown", None, False)
    assert "taxpayer.blind" in ws.load_interview()["unknown"] and "taxpayer.blind" not in ws.load_interview()["return_answers"]
    assert [p.code for p in after.problems] == ["question_unknown"]
    assert shown(ws)["taxpayer.blind"].state == "unknown"
    say(ws, "blind", state="clear")
    assert shown(ws)["taxpayer.blind"].state == "open" and "taxpayer.blind" not in ws.load_interview()["unknown"]


def test_only_a_question_that_is_asked_and_only_a_fitting_answer(tmp_path):
    _, _, ws = settle(load("rw01_single_68000"), tmp_path)
    before = ws.load_interview()
    for question, person, value, code in (
            ("treaty_exemption", "taxpayer", "claim", "question_not_available"), ("blind", "spouse", True, "question_not_available"),
            ("filing_status", "taxpayer", "single", "question_not_available"), ("nope", "taxpayer", 1, "question_not_available"),
            ("blind", "taxpayer", "ZZ-secret-ZZ", "answer_not_readable"), ("blind", "taxpayer", None, "answer_not_readable")):
        with pytest.raises(ReturnAnswerError) as caught:
            say(ws, question, value, person=person)
        assert caught.value.code == code and "ZZ" not in str(caught.value)
    assert ws.load_interview() == before


def test_a_change_in_another_window_is_a_conflict(tmp_path):
    _, _, ws = settle(load("rw01_single_68000"), tmp_path)
    old = return_questions(ws, today=TODAY).revision
    say(ws, "blind", True)
    with pytest.raises(WorkspaceConflictError):
        say(ws, "blind", False, revision=old)
    # An answer can be about the figures of a document, so a document that changed counts too.
    old = return_questions(ws, today=TODAY).revision
    create_document(ws, kind="1099-INT", payer="Example Bank", boxes={"1": "5"})
    with pytest.raises(WorkspaceConflictError):
        say(ws, "blind", False, revision=old)
    assert shown(ws)["taxpayer.blind"].value is True


def test_a_married_person_chooses_the_filing_status_and_nothing_is_chosen_before(tmp_path):
    _, _, ws = settle(load("rf01_missing_filing_status"), tmp_path)
    q = shown(ws)["taxpayer.filing_status"]
    assert (q.state, q.value, q.needed) == ("open", None, True)
    assert q.options == ["married_filing_jointly", "married_filing_separately", "head_of_household"]
    say(ws, "filing_status", "married_filing_separately")
    kept = ws.load_profile()["household"]["filing_status"]
    assert kept == {"value": "married_filing_separately", "provenance": {"kind": "user_stated"}}
    assert shown(ws)["taxpayer.filing_status"].value == "married_filing_separately"
    say(ws, "filing_status", state="clear")
    assert shown(ws)["taxpayer.filing_status"].state == "open"


JOINT, *SEPARATE = STATUSES = ["married_filing_jointly", "married_filing_separately", "head_of_household"]


@pytest.mark.parametrize("mine, theirs, offered, note", [
    ("citizen", "citizen", STATUSES, None),
    ("citizen", "never here", STATUSES, "joint_return_needs_choice"),   # both sign a statement: IRC 6013(g)
    (STUDENT, FAMILY, SEPARATE, "joint_return_not_open"),               # nothing opens a joint return to two nonresidents
])
def test_the_filing_status_question_says_what_a_joint_return_takes(tmp_path, mine, theirs, offered, note):
    profile, interview = couple(mine, theirs)
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes={"1": "68000.00", "2": "6800.00"})
    q = shown(ws).pop("taxpayer.filing_status")
    assert (q.state, q.value, q.options, q.note) == ("open", None, offered, note)
    if JOINT not in offered:
        with pytest.raises(ReturnAnswerError) as exc:
            say(ws, "filing_status", JOINT)
        assert exc.value.code == "answer_not_readable"


def test_the_first_year_choice_is_offered_and_never_made_here(tmp_path):
    _, _, ws = settle(load("ds08_first_year_choice_w2_only"), tmp_path)
    interview = ws.load_interview()
    interview["presence"]["taxpayer"]["day_counts"] = {"2026": 183}     # the choice waits for the test of 2026
    ws.save_answers(interview=interview)
    q = shown(ws)["taxpayer.first_year_choice"]
    assert (q.optional, q.value, q.needed) == (True, "make", False)
    after = say(ws, "first_year_choice", state="clear")
    q = next(q for q in after.questions if q.id == "first_year_choice")
    assert (q.state, q.value, q.optional, q.needed) == ("open", None, True, False)
    assert checkup_facts(ws, today=TODAY).first_year_choice is None
    _, _, ws = settle(load("rw01_single_68000"), tmp_path / "b")
    assert "taxpayer.first_year_choice" not in shown(ws)


def test_a_treaty_question_brings_the_treaty_and_the_year(tmp_path):
    _, _, ws = settle(load("nw03b_china_5000_not_on_1042s"), tmp_path)
    q = shown(ws)["taxpayer.treaty_exemption"]
    assert q.treaty.country and q.treaty.citation.url.startswith("https://www.irs.gov/")
    _, _, ws = settle(load("nw12_korea_opt_to_h1b"), tmp_path / "k")
    if "taxpayer.student_arrival_in_time" in shown(ws):
        assert shown(ws)["taxpayer.student_arrival_in_time"].year == 2021    # five taxable years


def test_two_papers_that_look_the_same(tmp_path):
    _, _, ws = settle(load("rf13_same_document_entered_twice"), tmp_path)
    same = [q for q in shown(ws).values() if q.id == "same_document"]
    assert len(same) == 1 and len(same[0].documents) == 2 and same[0].person == "+".join(same[0].documents)
    say(ws, "same_document", "different", person=same[0].person)
    assert shown(ws)[same[0].key].value == "different"
    delete_document(ws, same[0].documents[0])
    assert same[0].key not in shown(ws)                     # its paper is gone, and so is the question


def test_a_stored_answer_that_cannot_be_read_is_asked_again(tmp_path):
    _, _, ws = settle(load("rw01_single_68000"), tmp_path)
    interview = ws.load_interview()
    interview["return_answers"]["taxpayer.blind"] = "perhaps"
    ws.save_answers(interview=interview)
    q = shown(ws)["taxpayer.blind"]
    assert (q.state, q.value, q.problem) == ("open", None, "answer_not_readable")


def test_answers_about_dependents_go_when_the_list_changes():
    kept = without_dependents({"unknown": ["dependent_1.a", "taxpayer.b"], "return_answers": {"dependent_2.c": 1, "spouse.d": 2}, "x": 3})
    assert kept == {"unknown": ["taxpayer.b"], "return_answers": {"spouse.d": 2}, "x": 3}


def test_every_question_can_be_shown():
    controls = {q.control for q in all_questions().values() if q.stored}
    assert controls <= {"yes_no", "money", "choice", "items", "amounts"}
    assert all(isinstance(q, Question) for q in all_questions().values())


def test_a_status_that_no_longer_fits_can_be_replaced(tmp_path):
    _, _, ws = settle(load("rw01_single_68000"), tmp_path)
    profile = ws.load_profile()
    profile["household"]["filing_status"] = {"value": "married_filing_jointly", "provenance": {"kind": "user_stated"}}
    ws.save_answers(profile=profile)
    q = shown(ws)["taxpayer.filing_status"]
    assert (q.state, q.value, q.options, q.problem) == ("open", None, ["single"], "facts_contradict")
    with pytest.raises(ReturnAnswerError):
        say(ws, "filing_status", "married_filing_separately")
    say(ws, "filing_status", state="clear")
    assert checkup_facts(ws, today=TODAY).facts.filing_status == "single"
