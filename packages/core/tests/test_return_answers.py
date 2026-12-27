"""The calculator's questions, round after round, and where the answers go. Invented data, some of it from hand_cases."""
from __future__ import annotations

import pytest
from test_compute_facts import FAMILY, ROW, STUDENT, alien, couple, plain

from hand_cases import TODAY, load, settle
from taxfill_core.checkup import checkup_facts
from taxfill_core.compute.questions import Question
from taxfill_core.compute_return import all_questions, compute_return
from taxfill_core.entered_documents import create_document, delete_document
from taxfill_core.filed_return import save_filed_return
from taxfill_core.return_answers import (
    ReturnAnswerError,
    follow_dependents,
    return_questions,
    save_return_answer,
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


@pytest.mark.parametrize("first, second", [("short", "long"), ("long", "short")])
def test_losses_of_both_terms_are_answered_one_after_the_other(tmp_path, first, second):
    _, _, ws = settle(load("rw01_single_68000"), tmp_path)
    say(ws, "other_items", ["capital_loss_carryover"])
    say(ws, f"capital_loss_carryover_{first}", "1000")
    assert (q := shown(ws)[f"taxpayer.capital_loss_carryover_{second}"]).needed and q.state == "open"
    assert not any(q.needed for q in say(ws, f"capital_loss_carryover_{second}", "8000").questions)
    done = compute_return(checkup_facts(ws, today=TODAY).facts)
    assert {n: done.forms["sched_d"][n].amount for n in ("6", "14", "16", "21")} == (
        {"6": 1000, "14": 8000, "16": -9000, "21": 3000} if first == "short" else
        {"6": 8000, "14": 1000, "16": -9000, "21": 3000})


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
    assert q.options == ["married_filing_jointly", "married_filing_separately"]  # nobody on the list to keep a home for
    say(ws, "filing_status", "married_filing_separately")
    kept = ws.load_profile()["household"]["filing_status"]
    assert kept == {"value": "married_filing_separately", "provenance": {"kind": "user_stated"}}
    assert shown(ws)["taxpayer.filing_status"].value == "married_filing_separately"
    say(ws, "filing_status", state="clear")
    assert shown(ws)["taxpayer.filing_status"].state == "open"


STATUSES = ["married_filing_jointly", "married_filing_separately", "head_of_household"]


@pytest.mark.parametrize("mine, theirs, offered, note", [
    ("citizen", "citizen", STATUSES, None),
    ("citizen", "never here", STATUSES, "joint_return_needs_choice"),   # both sign a statement: IRC 6013(g)
    # Instructions for Form 1040-NR (2025), p. 2: "A nonresident alien filing Form 1040-NR cannot have a Married filing jointly
    # or a Head of household filing status." With the statement there is a joint return, on Form 1040.
    (STUDENT, "citizen", STATUSES[:2], "joint_return_needs_choice"),
])
def test_the_filing_status_question_says_what_a_joint_return_takes(tmp_path, mine, theirs, offered, note):
    profile, interview = couple(mine, theirs, dependents=[ROW])
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes={"1": "68000.00", "2": "6800.00"})
    q = shown(ws).pop("taxpayer.filing_status")
    assert (q.state, q.value, q.options, q.note) == ("open", None, offered, note)
    if STATUSES[2] not in offered:
        with pytest.raises(ReturnAnswerError) as exc:
            say(ws, "filing_status", STATUSES[2])
        assert exc.value.code == "answer_not_readable"


@pytest.mark.parametrize("chosen", [None, "head_of_household"])  # it may stand there from before the days were entered
def test_two_nonresidents_have_no_filing_status_to_choose(tmp_path, chosen):
    """Nothing opens a joint return to them, and nobody of them is head of household."""
    profile, interview = couple(STUDENT, FAMILY, **({"filing_status": {"value": chosen, "provenance": {"kind": "user_stated"}}} if chosen else {}))
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes={"1": "68000.00", "2": "6800.00"})
    assert "taxpayer.filing_status" not in shown(ws)
    found = {(p.code, p.params.get("question")) for p in return_questions(ws, today=TODAY).problems}
    assert ("question_open", "filing_status") not in found and "facts_contradict" not in {code for code, _ in found}


def test_a_joint_status_chosen_before_the_days_says_why_it_is_not_open(tmp_path):
    """"Married filing separately" stands there from before: it stays on show, the only one left, with the reason."""
    profile, interview = couple(STUDENT, FAMILY, filing_status={"value": "married_filing_separately", "provenance": {"kind": "user_stated"}})
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes={"1": "68000.00", "2": "6800.00"})
    q = shown(ws)["taxpayer.filing_status"]
    assert (q.state, q.value, q.options, q.note) == ("answered", STATUSES[1], [STATUSES[1]], "joint_return_not_open")
    say(ws, "filing_status", state="clear")
    assert "taxpayer.filing_status" not in shown(ws)


def test_the_first_year_choice_is_offered_and_never_made_here(tmp_path):
    _, _, ws = settle(load("ds08_first_year_choice_w2_only"), tmp_path)
    interview = ws.load_interview()
    interview["presence"]["taxpayer"]["day_counts"] = {"2026": 183}     # the choice waits for the test of 2026
    ws.save_answers(interview=interview)
    # A return still to be made: the choice is the person's. In a checkup it is behind them: did the return make it?
    q = next(q for q in return_questions(ws, today=TODAY, sent=False).questions if q.id == "first_year_choice")
    assert (q.control, q.options, q.value) == ("choice", ["make", "do_not_make"], "make")
    q = shown(ws)["taxpayer.first_year_choice"]
    assert (q.control, q.options, q.optional, q.value, q.needed) == ("yes_no", [], True, True, False)
    after = say(ws, "first_year_choice", state="clear")
    q = next(q for q in after.questions if q.id == "first_year_choice")
    assert (q.state, q.value, q.optional, q.needed) == ("open", None, True, False)
    assert checkup_facts(ws, today=TODAY).first_year_choice is None
    for value, stored in ((False, "do_not_make"), (True, "make")):
        say(ws, "first_year_choice", value)
        assert shown(ws)["taxpayer.first_year_choice"].value is value
        assert ws.load_interview()["return_answers"]["taxpayer.first_year_choice"] == stored
        assert checkup_facts(ws, today=TODAY).first_year_choice == stored
    with pytest.raises(ReturnAnswerError):
        say(ws, "first_year_choice", "make")
    _, _, ws = settle(load("rw01_single_68000"), tmp_path / "b")
    assert "taxpayer.first_year_choice" not in shown(ws)


def test_what_the_return_is_worked_without_is_offered(tmp_path):
    # Nobody has to decide about a treaty, or say what accounts abroad held, before there are figures.
    _, _, ws = settle(load("nw03b_china_5000_not_on_1042s"), tmp_path)
    drop(ws, "taxpayer.treaty_exemption")
    for state in ("open", "unknown"):
        q = shown(ws)["taxpayer.treaty_exemption"]
        assert (q.state, q.optional, q.needed) == (state, True, False) and checkup_facts(ws, today=TODAY).facts is not None
        say(ws, "treaty_exemption", state="unknown")
    assert (say(ws, "treaty_exemption", "claim").problems, shown(ws)["taxpayer.treaty_exemption"].optional) == ([], True)
    _, _, ws = settle(load("rw01_single_68000"), tmp_path / "b")
    profile = ws.load_profile()
    profile["income_documents"] = [
        {**row, "status": "missing"} if "foreign account" in row["kind"] else row for row in profile["income_documents"]]
    ws.save_answers(profile=profile)
    q = shown(ws)["taxpayer.foreign_accounts_over_10000"]
    assert (q.state, q.optional, q.needed, q.control) == ("open", True, False, "yes_no")


def test_a_treaty_question_brings_the_treaty_and_the_year(tmp_path):
    _, _, ws = settle(load("nw03b_china_5000_not_on_1042s"), tmp_path)
    q = shown(ws)["taxpayer.treaty_exemption"]
    assert q.treaty.country and q.treaty.citation.url.startswith("https://www.irs.gov/")
    _, _, ws = settle(load("nw12_korea_opt_to_h1b"), tmp_path / "k")
    if "taxpayer.student_arrival_in_time" in shown(ws):
        assert shown(ws)["taxpayer.student_arrival_in_time"].year == 2021    # five taxable years


@pytest.mark.parametrize("country, boxes, lines, question", [
    ("India", {"1": "36400.00", "2": "3100.00", "17": "1300.00"}, {"f1040nr": {"1a": 36400, "12": 15750}}, "treaty_standard_deduction"),
    ("China", {"1": "14200.00", "2": "980.00"}, {"f1040nr": {"1a": 9200, "1k": 5000}}, "treaty_exemption"),
    ("China", {"1": "14200.00", "2": "980.00"}, {"f1040nr": {"1a": 14200, "12": 0}, "sched_nec": {"1a.a": 3000}}, "treaty_investment_rates"),
])
def test_a_treaty_that_the_return_uses_is_no_offer(tmp_path, country, boxes, lines, question):
    # The figures are there without an answer, but they cannot be compared with this return: so it is not one to be skipped.
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2023-08-15", None)])
    profile["identity"]["citizenship_country"]["value"] = country
    interview["return_answers"] = {k: v for k, v in interview["return_answers"].items() if k not in (
        "taxpayer.blind", "taxpayer.claimed_as_dependent")} | {"taxpayer.dividends_from_us_companies": True}
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes=boxes)
    if question == "treaty_investment_rates":
        create_document(ws, kind="1099-DIV", payer="Example Broker", boxes={"1a": "3000.00"})
    before = shown(ws)[f"taxpayer.{question}"]
    assert (before.state, before.needed, before.optional, before.note) == ("open", False, True, None)
    save_filed_return(ws, {"form": "1040-NR", "filing_status": "single", "lines": {
        form: {n: {"state": "amount", "amount": str(a)} if a else {"state": "blank"} for n, a in rows.items()}
        for form, rows in lines.items()}}, revision=ws.filed_revision())
    after = shown(ws)
    used = after[f"taxpayer.{question}"]
    assert (used.state, used.needed, used.optional, used.note) == ("open", False, False, "used_on_return")
    # The standard deduction of a student from India takes two more answers, which are asked at the same time.
    more = {"taxpayer.blind", "taxpayer.claimed_as_dependent"}
    assert more & after.keys() == (more if question == "treaty_standard_deduction" else set())
    say(ws, question, "do_not_claim")
    assert shown(ws)[f"taxpayer.{question}"].note == "used_on_return" and not more & shown(ws).keys()
    # A return that is still to be made claims nothing yet.
    assert next(q for q in return_questions(ws, today=TODAY, sent=False).questions if q.id == question).note is None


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


ANA, LEO, MAX = ("Ana Reed", "2015-05-05"), ("Leo Reed", "2018-01-02"), ("Max Reed", "2018-01-02")


@pytest.mark.parametrize(("before", "after", "one", "two"), [
    ([ANA, LEO], [ANA, LEO, MAX], "dependent_1", "dependent_2"),
    ([ANA, LEO], [LEO], None, "dependent_1"),                                # who is left keeps the own answers
    ([ANA, LEO], [ANA], "dependent_1", None),
    ([ANA, LEO], [], None, None),
    ([ANA, LEO], [("Anna Reed", ANA[1]), LEO], "dependent_1", "dependent_2"),  # a letter put right
    ([ANA, LEO], [("Ana", ANA[1]), LEO], "dependent_1", "dependent_2"),
    ([ANA, LEO], [(ANA[0], "2015-05-06"), LEO], "dependent_1", "dependent_2"),
    ([(ANA[0], None), LEO], [ANA, LEO], "dependent_1", "dependent_2"),
    ([ANA, LEO], [("Tom Reed", ANA[1]), LEO], None, "dependent_2"),          # somebody else in this place
    ([ANA, LEO], [("Anna Reed", "2020-01-01"), LEO], None, "dependent_2"),
    ([LEO, MAX], [MAX], None, "dependent_1"),                                # twins
    ([("王小明", ANA[1]), LEO], [("王晓明", ANA[1]), LEO], "dependent_1", "dependent_2"),
])
def test_answers_about_dependents_stay_with_the_person(before, after, one, two):
    kept = follow_dependents({"unknown": ["dependent_1.a", "taxpayer.b"], "x": 3,
                              "return_answers": {"dependent_1.c": 1, "dependent_2.c": 2, "spouse.d": 3}}, before, after)
    assert kept == {"unknown": [*([f"{one}.a"] if one else []), "taxpayer.b"], "x": 3, "return_answers": {
        **({f"{one}.c": 1} if one else {}), **({f"{two}.c": 2} if two else {}), "spouse.d": 3}}


def test_every_question_can_be_shown():
    controls = {q.control for q in all_questions().values() if q.stored}
    assert controls <= {"yes_no", "money", "number", "lots", "credits", "choice", "items", "amounts", "date", "words"}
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


def test_a_joint_return_asks_for_both(tmp_path):
    """Income, costs and payments of both spouses go on it, so the words name both."""
    profile, interview = couple("citizen", "citizen")
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes={"1": "68000.00", "2": "6800.00"})
    say(ws, "filing_status", "married_filing_jointly")
    assert shown(ws)["taxpayer.other_items"].variant == "joint"
    say(ws, "filing_status", "married_filing_separately")
    assert shown(ws)["taxpayer.other_items"].variant is None
