"""What only the paper asks: what counts as an answer, and where it is kept. All data is invented."""
from __future__ import annotations

import pytest
from test_packet import _read_the_law_once  # noqa: F401 - the fixture works by being imported

from hand_cases import TODAY, load, settle
from taxfill_core.compute_return import compute_return, facts_from_workspace
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import PaperAnswers, PaperQuestion
from taxfill_core.paper_questions import (
    PAPER_QUESTIONS,
    load_paper,
    paper_questions,
    read_paper_answer,
    save_paper_answer,
)
from taxfill_core.return_answers import ReturnAnswerError, follow_dependents, questions_revision, save_return_answer
from taxfill_core.workspace import Workspace, WorkspaceConflictError

PLACE = {"name": "Example College", "address": "1 College Road, Springfield, IL 62704-1234", "phone": "+1 (217) 555-0101"}
SCHOOL = {"name": "Example College", "address": "1 College Road", "form_1098t": True, "form_1098t_before": False}


def save(ws, question, value=None, *, person="taxpayer", state="answered", revision=None):
    revision = questions_revision(ws) if revision is None else revision
    return save_paper_answer(ws, question=question, person=person, state=state, value=value, revision=revision)


# ── what counts as an answer ─────────────────────────────────────────────────
@pytest.mark.parametrize("question, value, kept", [
    ("green_card_applied", False, False),
    ("tax_residence", "  South   Korea ", "South Korea"), ("tax_residence", "U.S. Virgin Islands", "U.S. Virgin Islands"),
    ("relationship_word", "Grandniece", "Grandniece"), ("relationship_word", "x" * 15, "x" * 15),
    ("visa_on_last_day", "Present in U.S.-No U.S. immigration status", "Present in U.S.-No U.S. immigration status"),
    ("spouse_died_on", "2025-06-09", "2025-06-09"),
    ("spouse_died_on", "1900-01-01", "1900-01-01"), ("spouse_died_on", "2100-12-31", "2100-12-31"),
    ("other_citizenships", [], []),
    ("other_citizenships", [{"country": "Portugal"}], [{"country": "Portugal"}]),
    ("other_citizenships", [{"country": "Brazil"}] * 100, [{"country": "Brazil"}] * 100),
    ("school", [PLACE], [PLACE]),  # a ZIP code with four more digits and a phone number are no tax ID
    ("schools", [SCHOOL, SCHOOL], [SCHOOL, SCHOOL]),
    ("days_present", [{"year": 2023, "days": 0}], [{"year": 2023, "days": 0}]),
    ("days_present", [{"year": 2024, "days": 366}], [{"year": 2024, "days": 366}]),
    ("visits", [{"departed": None, "entered": "2025-03-01"}], [{"entered": "2025-03-01"}]),  # still here
    ("visits", [{"entered": "2025-03-01", "departed": "2025-03-01"}], [{"entered": "2025-03-01", "departed": "2025-03-01"}]),
    # In any order, and back on the day of the departure.
    ("visits", [{"entered": "2025-06-01"}, {"entered": "2025-01-05", "departed": "2025-06-01"}],
     [{"entered": "2025-06-01"}, {"entered": "2025-01-05", "departed": "2025-06-01"}]),
    ("last_return", [{"year": 2023, "form": "1040-NR-EZ"}], [{"year": 2023, "form": "1040-NR-EZ"}]),
])
def test_an_answer_is_stored_as_it_was_read(question, value, kept):
    assert read_paper_answer(PAPER_QUESTIONS[question], value) == kept


@pytest.mark.parametrize("question, value", [
    ("green_card_applied", "no"), ("green_card_applied", 1), ("green_card_applied", None),
    ("tax_residence", ""), ("tax_residence", "Atlantis"), ("tax_residence", ["China"]),
    ("tax_residence", "United States"), ("passport_country", "U.S.A."),  # the paper asks for a foreign country
    ("foreign_account_countries", [{"country": "Brazil and America"}]),
    ("relationship_word", "x" * 16), ("relationship_word", " "),
    ("services_described", "\u7814\u7a76"),  # letters that the form's font lacks
    ("services_described", "My number is 999-88-1234"), ("services_described", "999881234"),
    ("green_card_steps_explained", "x" * 201), ("tax_residence", None), ("last_return", None), ("last_return", {}),
    ("spouse_died_on", "06/09/2025"), ("spouse_died_on", "2025-02-30"), ("spouse_died_on", "0025-06-09"),
    ("spouse_died_on", "1899-12-31"), ("spouse_died_on", "2101-01-01"),
    ("other_citizenships", [{"country": "Brazil"}] * 101),
    ("spouse_died_on", 2025),
    ("visits", []),  # nothing says that "none" is an answer
    ("visits", [{"departed": "2025-03-01"}]),
    ("visits", [{"entered": "2025-03-02", "departed": "2025-03-01"}]),  # left before they came
    ("visits", [{"entered": "2025-01-05"}, {"entered": "2025-08-20", "departed": "2025-12-20"}]),  # came twice, left once
    ("visits", [{"entered": "2025-01-05", "departed": "2025-05-01"}] * 2),
    ("visits", [{"entered": "2025-04-01", "departed": "2025-06-01"}, {"entered": "2025-03-05", "departed": "2025-04-02"}]),
    ("visits", {"entered": "2025-03-01"}), ("visits", ["2025-03-01"]),
    ("other_citizenships", [{"country": "Portugal", "since": "2020"}]),
    ("school", [PLACE, PLACE]), ("schools", [SCHOOL] * 3), ("schools", [{**SCHOOL, "form_1098t": None}]),
    ("days_present", [{"year": 2023, "days": 367}]), ("days_present", [{"year": 2023, "days": -1}]),
    ("days_present", [{"year": 2023, "days": True}]), ("days_present", [{"year": 2023, "days": "12"}]),
    ("last_return", [{"year": 2023, "form": "1120"}]),
])
def test_what_is_no_answer(question, value):
    with pytest.raises(ValueError) as refused:
        read_paper_answer(PAPER_QUESTIONS[question], value)
    assert str(refused.value) == f"{question}: not an answer to this question"  # never the value
    assert refused.value.__cause__ is refused.value.__context__ is None  # nor an error before it, which can quote one


def test_the_questions_themselves():
    for id_, question in PAPER_QUESTIONS.items():
        assert question.id == id_ and question.state == "open" and question.at == []
        assert bool(question.columns) == (question.control == "rows")
        for column in question.columns:
            assert column.columns == [] and (column.control == "choice") == bool(column.options)
        for option in question.options:
            if question.control == "text":  # a phrase to pick is an answer
                assert read_paper_answer(question, option) == option
            else:
                assert (question.control, option, read_paper_answer(question, [])) == ("rows", "none", [])


# ── where it is kept ─────────────────────────────────────────────────────────
def test_a_return_with_nothing_in_it_yet(tmp_path):
    empty = Workspace.open(tmp_path, 2025)
    assert load_paper(empty) == PaperAnswers()
    assert save(empty, "presidential_fund", False) == load_paper(empty) == PaperAnswers(
        answers={"taxpayer.presidential_fund": False})


@pytest.fixture
def ws(tmp_path):
    _, _, ws = settle(load("rc06_two_children_refundable"), tmp_path)  # a joint return with two children
    return ws


def test_answered_by_hand_and_open_again(ws):
    before = ws.load_interview()
    assert load_paper(ws) == PaperAnswers()
    save(ws, "presidential_fund", False)
    kept = save(ws, "presidential_fund", True, person="spouse")
    assert kept == load_paper(ws) == PaperAnswers(answers={
        "taxpayer.presidential_fund": False, "spouse.presidential_fund": True})
    # Answered or by hand, never both.
    kept = save(ws, "presidential_fund", state="by_hand")
    assert kept == load_paper(ws) == PaperAnswers(
        answers={"spouse.presidential_fund": True}, by_hand=["taxpayer.presidential_fund"])
    assert save(ws, "presidential_fund", state="by_hand") == kept  # once
    assert save(ws, "presidential_fund", True).by_hand == []
    for person in ("taxpayer", "spouse"):
        kept = save(ws, "presidential_fund", state="clear", person=person)
    assert kept == load_paper(ws) == PaperAnswers()
    # Everything else in the file is as it was.
    assert {k: v for k, v in ws.load_interview().items() if not k.startswith("paper_")} == before


def test_an_answer_that_is_refused_changes_nothing(ws):
    save(ws, "presidential_fund", True)
    before = ws.load_interview()
    for question, person, value, code in (
            ("nope", "taxpayer", True, "question_not_available"),
            ("presidential_fund", "dependent_3", True, "question_not_available"),
            ("presidential_fund", "neighbour", True, "question_not_available"),
            ("presidential_fund", "taxpayer", "ZZ-secret-ZZ", "answer_not_readable"),
            ("presidential_fund", "taxpayer", None, "answer_not_readable")):
        with pytest.raises(ReturnAnswerError) as refused:
            save(ws, question, value, person=person)
        assert refused.value.code == code and "ZZ" not in str(refused.value)
    with pytest.raises(ReturnAnswerError) as refused:  # not taken for "clear"
        save(ws, "presidential_fund", False, state="anwsered")
    assert refused.value.code == "answer_not_readable"
    assert ws.load_interview() == before
    assert "dependent_2.full_time_student" in save(ws, "full_time_student", True, person="dependent_2").answers


def test_only_a_couple_has_a_spouse(tmp_path):
    _, _, single = settle(load("rw01_single_68000"), tmp_path)
    with pytest.raises(ReturnAnswerError) as refused:
        save(single, "presidential_fund", True, person="spouse")
    assert refused.value.code == "question_not_available"


def test_a_change_in_another_window_is_a_conflict(ws):
    old = questions_revision(ws)
    save(ws, "presidential_fund", True)
    with pytest.raises(WorkspaceConflictError):
        save(ws, "presidential_fund", False, revision=old)
    assert load_paper(ws).answers == {"taxpayer.presidential_fund": True}
    # The calculator's questions share the revision.
    old = questions_revision(ws)
    save_return_answer(ws, question="blind", person="taxpayer", state="answered", value=False, revision=old, today=TODAY)
    save(ws, "presidential_fund", False)
    assert ws.load_interview()["return_answers"]["taxpayer.blind"] is False


def test_nothing_of_it_reaches_the_calculator(ws):
    before = facts_from_workspace(ws, today=TODAY)
    assert before.facts is not None and before.problems == []
    # A name the calculator knows too: what it was told stays what it was.
    for question, value in (("main_home_in_us", False), ("presidential_fund", True), ("other_citizenships", [])):
        save(ws, question, value)
    save(ws, "full_time_student", True, person="dependent_1")
    save(ws, "separated_from_spouse", state="by_hand")
    after = facts_from_workspace(ws, today=TODAY)
    assert (after.facts, after.problems) == (before.facts, [])


def test_what_was_said_of_a_dependent_goes_where_the_dependent_goes(ws):
    save(ws, "full_time_student", True, person="dependent_1")
    save(ws, "permanently_disabled", state="by_hand", person="dependent_2")
    save(ws, "dependents_changed", True)
    kept = save(ws, "presidential_fund", True)
    assert len(kept.answers) == 3 and len(kept.by_hand) == 1
    interview, ann, ben = ws.load_interview(), ("Ann", "2015-05-05"), ("Ben", "2017-07-07")

    def after(*people):
        ws.save_answers(interview=follow_dependents(interview, [ann, ben], people))
        return load_paper(ws)

    fund = {"taxpayer.presidential_fund": True}
    assert after(("Anne", ann[1]), ben) == kept  # a name that is put right
    same = fund | {"taxpayer.dependents_changed": True}
    assert after(ben, ann) == PaperAnswers(
        answers=same | {"dependent_2.full_time_student": True}, by_hand=["dependent_1.permanently_disabled"])
    # Whoever left takes the answers along, and whether the list is another than on the filed return is open again.
    assert after(ben) == PaperAnswers(answers=fund, by_hand=["dependent_1.permanently_disabled"])
    assert after(ann, ben, ("Cem", "2020-02-02")) == PaperAnswers(
        answers=fund | {"dependent_1.full_time_student": True}, by_hand=["dependent_2.permanently_disabled"])
    assert after() == PaperAnswers(answers=fund)


# ── what is open ─────────────────────────────────────────────────────────────
def test_the_questions_of_a_packet_and_their_answers(ws):
    facts = facts_from_workspace(ws, today=TODAY).facts
    done = compute_return(facts)
    first = paper_questions(facts, done, load_paper(ws))
    assert first == build_packet("file", facts, done, paper=PaperAnswers()).questions
    assert {(q.key, q.state, q.optional) for q in first} == {(key, "open", True) for key in (
        "taxpayer.presidential_fund", "spouse.presidential_fund", "dependent_1.full_time_student",
        "dependent_1.permanently_disabled", "dependent_2.full_time_student", "dependent_2.permanently_disabled")} | {
        ("taxpayer.digital_assets", "open", False)}
    save(ws, "presidential_fund", True)
    save(ws, "presidential_fund", state="by_hand", person="spouse")
    now = {q.key: q for q in paper_questions(facts, done, load_paper(ws), goal="compare")}
    assert now.keys() == {q.key for q in first}
    assert (now["taxpayer.presidential_fund"].state, now["taxpayer.presidential_fund"].value) == ("answered", True)
    assert (now["spouse.presidential_fund"].state, now["spouse.presidential_fund"].value) == ("by_hand", None)
    # The list itself is never changed by a packet.
    assert PAPER_QUESTIONS["presidential_fund"] == PaperQuestion(id="presidential_fund", control="yes_no", optional=True)
