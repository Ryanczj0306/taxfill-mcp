"""The steps of the results page (``next``): each one, their order, and what every code of the engine leads to.

The results are put together by hand, so that each has the one thing that is tried. The tables below have every code: one
that is new in the engine has to be given its step, or "keep_papers" for nothing to do.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from taxfill_core import checkup as engine
from taxfill_core.checkup import (
    AmendmentDraft,
    Checkup,
    CheckupFacts,
    Deadline,
    FicaCheck,
    FicaFinding,
    FormCheck,
    Hint,
    LineDiff,
    Reason,
    ReturnTotals,
    Totals,
    Unable,
    WithTreaty,
)
from taxfill_core.compute.models import ComputedReturn, Line, Note, Outcome, Problem, Residency, ReturnFacts, Source
from taxfill_core.filed_return import FiledRecord, History, as_filed, read_filed
from taxfill_web import checkup_view as view

PAPERS, DOC = [("keep_papers",)], "d_0000000000000001"
OPEN = Problem(code="question_open", params={"question": "blind", "person": "taxpayer"}, kind="missing")
OUTSIDE = Problem(code="document_kind_not_covered", params={"document_id": DOC, "document_kind": "1099-R"}, kind="out_of_scope")
STATEMENT = Problem(code="joint_statement_unknown", kind="missing")
TREATY = Note(code="treaty_not_claimed", params={"questions": ["taxpayer.treaty_exemption"]})
CHOICE = "first_year_choice_day_unknown"


def lines(**changed) -> dict:
    return {"1a": {"state": "amount", "amount": "68000", "how": "typed"}, "2b": {"state": "blank", "how": "typed"}, **changed}


def result_of(*, filed=lines(), history=(), problems=(), notes=(), form="same_form", conditions=(), met_on=None, unable=(),
              totals=(), said=None, reasons=(), findings=(), claim_over=False, facts=(), unknown=None, draft=("line_not_given",),
              connection=(), treaty=None, today=date(2026, 8, 3)) -> dict:
    """The view of a return that agrees in everything, but for what is given. ``reasons``: why line 8 differs. ``draft`` is
    what the draft misses. ``treaty``: the outcome with a claim, and whether the return fits then."""
    record = FiledRecord(revision="", history=History(**dict(history)), filed=None if filed is None else read_filed(
        {"form": "1040", "filing_status": "single", "lines": {"f1040": filed}}, 2025))
    money = {"difference": 0, "code": "no_difference", "still_open": 0, **dict(totals)}
    done = ComputedReturn(
        year=2025, form="1040", filing_status="single", scope_id="made_up", outcome=Outcome(kind="even", amount=0), notes=list(notes),
        forms={"f1040": {"1a": Line(amount=68000, source=Source(kind="document", op="sum"))}})
    result = Checkup(
        year=2025, residency=Residency(status="resident"), computed=None if problems else done, problems=list(problems),
        form_check=FormCheck(code=form, filed="1040", expected="1040", conditions=list(conditions), test_met_on=met_on),
        unable=[Unable(code=code, params={"document_id": DOC, "amount": 12000} if code.startswith("scholarship_") else {}) for code in unable],
        fica=FicaCheck(findings=list(findings)),
        line_diffs=[LineDiff(form="f1040", line="8", as_filed=0, recomputed=0, difference=0, reasons=[
            c if isinstance(c, Reason) else Reason(code=c)]) for c in reasons],
        totals=Totals(**money, notes=[Hint(code=c, params=p) for c, p in (said or {}).items()], recomputed=outcome(0),
                      connection=[Hint(code=c, params=p) for c, p in dict(connection).items()]),
        with_treaty=None if treaty is None else WithTreaty(
            questions=["taxpayer.treaty_exemption"], recomputed=outcome(treaty[0]), still_open=treaty[0], fits=treaty[1]),
        deadlines=[Deadline(code="fica_claim", date=date(2029, 4, 15), passed=claim_over)] if findings else [])
    known = CheckupFacts(year=2025, **dict(facts), facts=None if unknown is None else ReturnFacts(
        year=2025, form="1040", filing_status="single", residency=Residency(status="resident"), unknown=unknown))
    params = {"extension_payment_differs": {"on_return": 0, "expected": 909}}
    return view.checkup(result, record, as_filed(record.filed, 2025), known, AmendmentDraft(missing=[Unable(
        code=code, params={"form": "f1040", "line": "2b"} if code.startswith("line_") else params.get(code, {})) for code in draft]), today)


def steps(**given) -> list[tuple]:
    return [(s["code"], *s["params"].values()) for s in result_of(**given)["next"]]


def outcome(back: int) -> ReturnTotals:
    return ReturnTotals(outcome=Outcome(kind="refund" if back > 0 else "owed" if back else "even", amount=abs(back)))


def owed(amount: int) -> dict:
    return {"difference": -amount, "code": "tax_owed", "still_open": -amount}


def pay(amount: str | None, code: str = "withheld_while_exempt", *conditions: str) -> FicaFinding:
    return FicaFinding(document_id=DOC, code=code, conditions=list(conditions), amount=None if amount is None else Decimal(amount))


# ── every code of the engine ─────────────────────────────────────────────────
# With nothing else to say. Of the first group none can stand beside a full comparison.
UNABLE = {
    **dict.fromkeys(("filed_return_not_read", "main_form_missing", "year_differs", "not_recomputed", "other_form_not_compared",
                     "fica_not_settled"), None),
    **dict.fromkeys(("form_not_given", "totals_not_read", "filing_status_unknown", "due_date_depends_on_wages",
                     "document_line_not_read"), "confirm_lines"),
    **dict.fromkeys(("filed_date_unknown", "filed_date_impossible", "extension_unknown", "abroad_unknown", "disaster_unknown",
                     "first_year_choice_may_be_late", "payment_with_return_unknown", "refund_received_unknown", "refund_difference_unexplained", "refund_offset_unclear", "payment_date_impossible",
                     "adjusted_figures_missing", "later_changes_unknown", "spouse_return_unknown"), "add_history"),
    "scholarship_above_tuition": "check_scholarship", "first_year_choice_late": "ask_professional",
    # A part of the return that was not compared, and nothing to enter: the person can still look at it.
    **dict.fromkeys(("form_not_recomputed", "several_copies", "documents_incomplete"), "check_entries"),
    **dict.fromkeys(("statement_not_compared", "document_kind_not_compared", "income_code_not_compared", "statutory_wages_not_compared",
                     "nonresident_interest_not_compared", "dual_status_amounts_not_compared", "document_owner_not_compared",
                     "fica_spouse_not_checked", "filed_just_after_due", "abroad_not_counted"), "keep_papers"),
}
NOTES = {
    "refund_not_arrived": ("wait_for_refund", "385.00"),
    "payment_may_hold_interest": ("add_history",), "interest_not_answered": ("add_history",),
    "bill_not_explained": ("check_entries",), "claim_time_passed": ("ask_professional",),
    **dict.fromkeys(("bill_includes_refund", "bill_includes_payments", "bill_includes_interest", "extension_payment_added",
                     "extension_payment_counted_once", "other_rate_used", "irs_sent_too_much", "only_a_reading",
                     "already_changed_by_irs", "already_amended", "claim_limited", "claim_may_be_late",
                     # their step comes from a question, or from the draft
                     "treaty_claim_left_out", "separate_beside_joint", "spouse_return_left_out"), ("keep_papers",)),
}
# What a draft misses, with a difference: the step after "check_entries".
DRAFT = {
    **dict.fromkeys(("line_not_given", "line_not_confirmed", "original_arithmetic"), "read_draft"),
    **dict.fromkeys(("amended_before_unknown", "irs_change_unknown", "adjusted_columns_missing", "spouse_return_unknown",
                     "payment_with_return_unknown", "refund_received_unknown", "refund_difference_unexplained",
                     "refund_offset_unclear", "payment_interest_unknown", "abroad_before_unknown", "interest_in_full_unknown",
                     "form_8938_unknown"), "add_history"),
    "extension_payment_differs": "check_extension_payment",
    **dict.fromkeys(("dual_status_not_covered", "return_not_covered", "adjusted_return_not_covered", "joint_to_separate_not_covered",
                     "joint_return_not_open", "applied_overpayment_over", "treaty_claim_left_out", "spouse_return_left_out",
                     "engine_refused", "abroad_before_not_covered", "form_8938_left_out"), "ask_professional"),
    # Said elsewhere as well (UNABLE, the summary), and no step of their own.
    **dict.fromkeys(("filed_return_not_read", "not_recomputed", "filing_status_unknown", "nothing_to_correct", "already_changed",
                     "only_a_reading"), None),
}
FICA = {
    "withheld_while_exempt": "ask_employer", "nothing_withheld_while_due": "ask_employer",
    "split_needed": "add_history", "split_over_boxes": "add_history", "document_box_missing": "check_entries",
    # Where nothing is withheld from students at their own school, that is normal: IRC 3121(b)(10).
    **dict.fromkeys(("nothing_withheld_student", "nothing_withheld_at_school"), "keep_papers"),
    **dict.fromkeys(("nothing_withheld", "nothing_withheld_while_exempt", "resident_not_exempt", "family_not_exempt",
                     "status_not_exempt"), "keep_papers"),
}


def test_the_tables_have_every_code():
    assert (UNABLE.keys(), NOTES.keys(), DRAFT.keys(), FICA.keys()) == (
        engine.UNABLE_CODES, engine.TOTAL_NOTES, engine.AMENDMENT_CODES, engine.FICA_CODES)


@pytest.mark.parametrize("code, step", [(c, s) for c, s in UNABLE.items() if s])
def test_what_could_not_be_checked(code, step):
    assert steps(unable=[code]) == [(step, "12000.00") if step == "check_scholarship" else (step,)]


@pytest.mark.parametrize("code, step", NOTES.items())
def test_what_is_said_about_the_money(code, step):
    assert steps(said={code: {"amount": 385}}, totals={"still_open": 385 if code == "refund_not_arrived" else 0}) == [step]


@pytest.mark.parametrize("code, step", DRAFT.items())
def test_what_a_draft_misses(code, step):
    found = steps(totals={"difference": 600, "still_open": 600}, draft=[code])
    more = ("0.00", "909.00") if step == "check_extension_payment" else ()
    assert sorted(found) == sorted([("check_entries",), *([(step, *more)] if step else [])])
    assert steps(draft=[code]) == PAPERS          # without a difference nobody is asked for a draft


@pytest.mark.parametrize("code, step", FICA.items())
def test_social_security_and_medicare_tax(code, step):
    assert steps(findings=[pay("5202" if code == "withheld_while_exempt" else None, code)]) == [(step,)]


# ── one by one ───────────────────────────────────────────────────────────────
def test_nothing_to_do():
    assert steps() == PAPERS
    # The IRS has made the change, and what it asked for was paid: the lines of the first return still differ.
    assert steps(said={"already_changed_by_irs": {}}, draft=["already_changed"]) == PAPERS


def test_nothing_was_entered():
    nothing = {"filed": None, "unable": ["filed_return_not_read", "later_changes_unknown", "form_not_given"],
               "totals": {"difference": None, "code": None, "still_open": None}, "draft": ["filed_return_not_read"]}
    assert steps(**nothing) == [("enter_return",)]
    assert steps(**nothing, problems=[OPEN]) == [("enter_return",), ("answer_questions",)]


def test_an_open_question():
    assert steps(problems=[OPEN]) == [("answer_questions",)]
    # Answers cannot help where TaxFill has no figures at all.
    assert steps(problems=[OUTSIDE]) == steps(problems=[OPEN, OUTSIDE]) == [("ask_professional",)]
    # The statement of a joint return is asked for with the history, and the other questions are not kept back for it.
    assert steps(problems=[STATEMENT]) == [("add_history",)]
    assert steps(problems=[STATEMENT], facts={"problems": [OPEN]}) == [("answer_questions",), ("add_history",)]


def test_an_answer_that_would_change_the_figures():
    made = {"form": "other_form", "conditions": ["first_year_choice_not_recorded"]}
    assert steps(**made) == [("answer_questions",), ("check_entries",)]
    # Then the visas and the days alone decide between the two forms, so they come first.
    assert steps(**made, facts={"first_year_choice": "do_not_make"}) == [("check_residency",), ("check_entries",), ("read_draft",)]


def test_a_treaty_claim_that_nobody_has_decided_on():
    dont_know = {"notes": [TREATY], "unknown": ["taxpayer.treaty_exemption"]}
    # Not answered, or "I don't know": as long as a claim would change the outcome, there is something to do, and to pay
    # after it. Whether it would is not known where the claim takes more answers.
    for given in ({"notes": [TREATY]}, dont_know):
        for treaty in ((580, False), None):
            assert steps(**given, treaty=treaty) == [("settle_treaty",)]
        assert steps(**given, treaty=(-928, False), totals={"still_open": -1463}) == [("settle_treaty",), ("pay_balance", "1463.00")]
        assert steps(**given, treaty=(0, False)) == PAPERS      # the claim brings nothing
        assert result_of(**given, treaty=(0, False))["with_treaty"] is None
    assert result_of(notes=[TREATY], treaty=(580, False))["with_treaty"]["recomputed"]["outcome"] == {"kind": "refund", "amount": "580.00"}
    # Something else differs too: the draft would be made without the claim, so it waits for a first answer.
    assert steps(notes=[TREATY], treaty=(580, False), totals=owed(765)) == [("settle_treaty",), ("check_entries",), ("pay_balance", "765.00")]
    assert ("read_draft",) in steps(**dont_know, treaty=(580, False), totals=owed(765))


def test_a_treaty_claim_that_the_new_figures_leave_out():
    left = {"totals": {"difference": -567, "code": "in_the_irs_favour", "still_open": None}, "said": {"treaty_claim_left_out": {}},
            "draft": ["treaty_claim_left_out"], "reasons": [Reason(code="treaty_amount_not_claimed", params={"answered": False})]}
    unknown = {"notes": [TREATY], "unknown": ["taxpayer.treaty_exemption"]}
    # Nobody is told to pay or to give the claim up. A claim that TaxFill does not work out is one for a professional.
    for given in ({"notes": [TREATY]}, unknown):
        assert steps(**left, **given, treaty=(567, False)) == [("settle_treaty",), ("check_entries",)]
        # The return fits with the claim: only the answer is missing, and nothing has to be looked for.
        fits = result_of(**left, **given, treaty=(567, True))
        assert [s["code"] for s in fits["next"]] == ["settle_treaty"] and fits["summary"]["income_tax"] == "not_finished"
    assert steps(**left) == [("check_entries",), ("ask_professional",)]


def test_one_reading_of_the_instructions_is_nothing_to_pay_or_to_amend():
    reading = {"totals": {"difference": -5, "code": "in_the_irs_favour", "still_open": None}, "said": {"only_a_reading": {}},
               "draft": ["only_a_reading"], "reasons": ["state_tax_on_exempt_wages"]}
    assert steps(**reading) == PAPERS


def test_accounts_abroad():
    """Instructions for Schedule B (2025), p. 3, line 7a: above $10,000 a report of its own, "Do not attach". So three
    other steps leave room for it."""
    due, open_ = Note(code="fbar_due"), Note(code="fbar_not_decided", params={"questions": ["taxpayer.foreign_accounts_over_10000"]})
    assert (steps(notes=[due]), steps(notes=[open_])) == ([("file_fbar", "extended")], [("check_fbar",)])
    busy = {"unable": ["form_not_given", "refund_received_unknown"], "totals": owed(765)}
    assert steps(**busy) == [("confirm_lines",), ("add_history",), ("check_entries",), ("read_draft",)]
    assert steps(**busy, notes=[due]) == [("confirm_lines",), ("add_history",), ("check_entries",), ("file_fbar", "extended")]
    for on, time in ((date(2026, 4, 15), "open"), (date(2026, 10, 15), "extended"), (date(2026, 10, 16), "late")):
        assert steps(notes=[due], today=on) == [("file_fbar", time)]


def test_the_day_that_the_first_year_choice_waits_for():
    sent, met = {"filed_on": "2026-06-10"}, date(2026, 6, 2)
    assert steps(conditions=[CHOICE], history=sent) == [("enter_trips", 2026)]
    assert steps(conditions=[CHOICE], met_on=met) == [("add_history",)]
    assert steps(conditions=[CHOICE]) == [("enter_trips", 2026), ("add_history",)]
    # The figures hold only if the choice counts.
    assert steps(conditions=[CHOICE], history=sent, totals=owed(765)) == [("enter_trips", 2026), ("check_entries",)]


def test_lines_that_wait():
    read = {"state": "amount", "amount": "68000", "how": "position", "confirm": True, "page": 1}
    for waiting in (lines(**{"1a": read}), lines(**{"25a": {"state": "unread", "how": "position", "page": 2}})):
        assert steps(filed=waiting) == [("confirm_lines",)]
        # What is open to pay can still change, and so can the draft.
        assert steps(filed=waiting, totals=owed(765)) == [("confirm_lines",), ("check_entries",)]


def test_a_schedule_that_was_not_entered():
    """It shows where a difference starts. The amounts and the draft do not wait for it."""
    every = [("confirm_lines",), ("check_entries",), ("read_draft",), ("pay_balance", "765.00")]
    assert steps(unable=["form_not_given"], totals=owed(765)) == every
    assert steps(reasons=["schedule_not_given"], totals=owed(765)) == every        # an amount from a schedule nobody computed
    assert steps(reasons=["schedule_not_on_return"], totals=owed(765)) == every[1:]     # it was not there, so there is none to enter
    assert steps(unable=["totals_not_read"], totals=owed(765)) == every[:2]


def test_a_difference():
    assert steps(totals=owed(765)) == [("check_entries",), ("read_draft",), ("pay_balance", "765.00")]
    assert steps(totals={"difference": 600, "still_open": 600}) == [("check_entries",), ("read_draft",)]
    # What the draft has no use for does not keep it back.
    assert steps(totals=owed(765), findings=[pay(None, "split_needed")]) == [
        ("add_history",), ("check_entries",), ("read_draft",), ("pay_balance", "765.00")]
    late = {"totals": {"difference": 600, "still_open": 600}, "said": {"claim_time_passed": {}}}
    assert steps(**late) == [("check_entries",), ("ask_professional",)]       # a claim cannot bring it back
    # Whether it still can is open: the draft stays on offer.
    assert steps(**{**late, "said": {"claim_may_be_late": {}}}) == [("check_entries",), ("read_draft",)]


def test_more_was_paid_than_the_return_asks_for():
    # By the entries, and no refund on its way explains it.
    assert steps(totals={"still_open": 385}) == [("check_payments", "385.00")]
    # The change of the IRS or the person's own one brings it: then it comes without anything more.
    for already in ("already_changed_by_irs", "already_amended"):
        assert steps(totals={"still_open": 385}, said={already: {}}) == [("wait_for_refund", "385.00")]
        # Of these 385, 300 were paid after the return was sent: that part is a payment to look up.
        paid = {"payments": [{"kind": "after_filing", "amount": "307", "paid_on": "2026-06-15", "interest": "7"}]}
        assert steps(totals={"still_open": 385}, said={already: {}}, history=paid) == [
            ("check_payments", "300.00"), ("wait_for_refund", "85.00")]
    # With Form 4868, and the return does not show it: Form 1040-X takes it on line 16, but the IRS may have counted it already.
    assert steps(totals={"difference": 909, "still_open": 909}, draft=["extension_payment_differs"]) == [
        ("check_extension_payment", "0.00", "909.00"), ("check_entries",)]


def test_a_bill_of_the_irs_that_the_new_figures_do_not_owe():
    """Pub. 594 (Rev. 1-2026), p. 2: "If you disagree with the information on the bill, call the number on it". It stands
    until then, whatever is worked out here."""
    bill = {"totals": {"difference": 440, "still_open": 0}, "connection": {"irs_bill_not_owed": {"bill": 440, "amount": 440}}}
    assert steps(**bill, draft=["adjusted_columns_missing"]) == [("answer_irs", "440.00", "440.00"), ("add_history",), ("check_entries",)]


def test_only_the_change_of_the_irs_differs_from_the_new_figures():
    """The return as it was sent has them already. Then there is nothing to amend: a letter is answered, and money that came
    by mistake goes back. Only a claim for money needs Form 1040-X."""
    changed = {"history": {"irs_changed": True, "amended_before": False}, "draft": ["adjusted_columns_missing"]}
    sent = {"as_filed": outcome(645), "difference": -900, "still_open": -900}
    assert steps(**changed, totals=sent) == [("check_entries",), ("pay_balance", "900.00")]
    assert steps(**{**changed, "draft": ["line_not_given"]}, totals=sent) == [("check_entries",), ("pay_balance", "900.00")]
    # 440 were paid on a bill that the new figures do not owe; and a return that was changed by the person's own Form 1040-X.
    assert steps(**changed, totals={**sent, "difference": 440, "still_open": 440}) == [("add_history",), ("check_entries",)]
    own = {**changed, "history": {"irs_changed": False, "amended_before": True}}
    assert steps(**own, totals=sent) == [("add_history",), ("check_entries",), ("pay_balance", "900.00")]


def test_tax_that_is_still_unpaid():
    assert steps(totals={"still_open": -765}) == [("pay_balance", "765.00")]
    # One that has not come is no money to pay back, and the first return can be too low all the same.
    assert steps(totals={"difference": -200, "still_open": 385}, said={"refund_not_arrived": {"amount": 585}}) == [
        ("check_entries",), ("read_draft",), ("wait_for_refund", "585.00")]
    assert steps(totals={"difference": -785, "still_open": -200}, said={"refund_not_arrived": {"amount": 585}}) == [
        ("check_entries",), ("read_draft",), ("pay_balance", "200.00"), ("wait_for_refund", "585.00")]


def test_what_an_employer_held_back():
    repaid = {"history": {"fica_repaid": {DOC: "0"}}}
    assert steps(findings=[pay("5202")]) == [("ask_employer",)]
    assert steps(findings=[pay("5202")], **repaid) == [("fica_claim",)]
    assert steps(findings=[pay("0")], history={"fica_repaid": {DOC: "5202"}}) == PAPERS
    assert steps(findings=[pay("5202")], claim_over=True) == steps(findings=[pay("5202")], claim_over=True, **repaid) == PAPERS
    assert steps(findings=[pay(None, "nothing_withheld_while_due")], claim_over=True) == [("ask_employer",)]
    assert steps(findings=[pay("0", "withheld_while_exempt", "repaid_more_than_withheld")]) == [("check_repayment",)]


# ── together ─────────────────────────────────────────────────────────────────
def test_the_order_and_no_more_than_four():
    everything = {"problems": [OPEN], "conditions": [CHOICE], "unable": ["form_not_given", "refund_received_unknown"],
                  "totals": {"still_open": 385}, "said": {"refund_not_arrived": {"amount": 385}, "claim_time_passed": {}},
                  "findings": [pay("5202"), pay(None, "document_box_missing")]}
    first = [("answer_questions",), ("enter_trips", 2026), ("confirm_lines",), ("add_history",)]
    assert steps(**everything) == first
    assert steps(**everything, filed=None) == [("enter_return",), *first[:2], ("check_entries",)]
    del everything["problems"], everything["conditions"], everything["unable"]
    assert steps(**everything) == [("check_entries",), ("wait_for_refund", "385.00"), ("ask_employer",), ("ask_professional",)]
    two = [pay("5202"), FicaFinding(document_id="d_2", code="withheld_while_exempt", amount=Decimal(765))]
    assert steps(totals=owed(765), findings=two, history={"fica_repaid": {DOC: "0"}}, draft=["dual_status_not_covered"]) == [
        ("check_entries",), ("pay_balance", "765.00"), ("ask_employer",), ("fica_claim",)]


def test_every_step_is_tried_above():
    source = open(__file__, encoding="utf-8").read()
    assert all(f'"{code}"' in source for code in view.NEXT_CODES) and view.MOST_STEPS == 4
