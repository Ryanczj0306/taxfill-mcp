"""``resident_common``: a U.S. resident all year, any filing status, with wages, interest, dividends and simple stock sales.

Beside what ``resident_w2`` works: a spouse, dependents, interest from banks abroad, Schedule B, Form 8949 and Schedule D with a loss carried in,
qualified dividends and long-term gains at their own rates, student loan interest, Schedule A when it is larger, gifts of
money without it (from 2026 on), Schedule 1-A, foreign tax that needs no Form 1116, the child tax credit and Schedule 8812,
Form 2441, Form 8863, the earned income credit with children, Form 8960, and the pay a treaty exempts for someone who came
to study (:mod:`taxfill_core.compute.resident_treaty`). Anything else refuses by code.

The return is worked once, in the order of the forms, by the parts in ``compute/``. A part asks for a fact when a line
depends on it, so the reasons come from the same pass that gives the figures. With any reason there is no figure.

Read 2026-12-22: Instructions for Form 1040 (2025) and the forms' own instructions, named in each part."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from taxfill_core.compute import credits, deductions, foreign_interest, household, investments, joint_choice, resident_treaty, shared, w2
from taxfill_core.compute.common import ANSWERS, QUESTIONS, SEPARATE, Work
from taxfill_core.compute.questions import SHARE_ANSWERS
from taxfill_core.compute.shared import boxes
from taxfill_core.compute.engine import ANY_BOX, Check, Scope, money
from taxfill_core.compute.models import STATUS_OF_BOX, ComputedReturn, OutOfScope, Problem, ReturnFacts
from taxfill_core.compute.scopes import resident_w2 as base
from taxfill_core.datadir import knowledge_dir
from taxfill_core.form_8959 import form_8959

__all__ = ["SCOPE"]

_BOX = {status: box for box, status in STATUS_OF_BOX.items()}
# Items of the checklist that are worked here. The dollars come from a document or a question of their own.
_ITEMS = frozenset({"overtime_pay", "tip_income", "car_loan_interest", "student_loan_interest", "education_costs",
                    "capital_loss_carryover", "foreign_tax_paid"})
_INCOME = ("W-2", "1099-INT", "1099-DIV", "1099-B", *foreign_interest.DOCUMENTS)


def _matches(facts: ReturnFacts) -> list[Problem]:
    if facts.residency.status == "resident":
        return []
    return [Problem(code="residency_not_covered", params={"residency": facts.residency.status}, kind="out_of_scope")]


# ── what is asked of every return ────────────────────────────────────────────
def _start(w: Work, w2s: list[Any]) -> dict[str, Decimal]:
    """The questions nobody is spared. Returns the dollars to itemize."""
    check, facts = w.check, w.facts
    household.check_filers(w)
    if not any(d.kind in _INCOME for d in facts.documents):
        shared.ask_for_w2(check)
    shared.check_documents(check)
    shared.check_paystubs(check)
    for person in w.people:
        w2.check_w2s(check, [d for d in w2s if d.owner == person], w.says("birth_date", person), w2.OVERTIME,
                     frozenset({"TT", "TP"}))  # qualified overtime and tips, for Schedule 1-A
    _both_medicare(w, w2s)
    if w.need("marketplace_insurance"):
        w.refuse("answer_not_covered", question="marketplace_insurance", person="taxpayer")
    for item in w.need("other_items") or ():
        if item not in _ITEMS:
            shared.refuse_item(w.check, item)
    shared.check_state_refund(check)
    shared.check_payments(check)
    shared.check_box14_told(check, w2s)
    resident_treaty.check_treaty(check, worked=True)
    return shared.check_words(check, "itemizable_items", "itemized_amounts") or {}


def _both_medicare(w: Work, w2s: list[Any]) -> None:
    """Form 8959 adds both spouses, so a second small job needs its boxes too."""
    if not w.joint:
        return
    total = sum((max(money(d, "5") or Decimal(0), money(d, "1") or Decimal(0)) for d in w2s), Decimal(0))
    if total > w.law.tax.additional_medicare_tax.thresholds[w.status]:
        for d in w2s:
            for name in ("5", "6"):
                if money(d, name) is None:
                    w.check.need_box(d, name)


# ── the return ───────────────────────────────────────────────────────────────
def _work(facts: ReturnFacts) -> Work:
    w = Work(facts)
    s, f = w.s, "f1040"
    w2s = w.docs("W-2")
    items = _start(w, w2s)
    married = household.couple(w)
    members = household.dependents(w)
    s.tick(f, f"filing_status.{_BOX[w.status]}")
    if (choice := w.facts.by_choice) is not None and (w.status == "married_filing_jointly" or "spouse" in choice.names):
        s.tick(f, "filing_status.nra_spouse_election")
    s.tick(f, "digital_assets.no")
    shared.work_authorization(s, f, w.check, w.people)

    # income
    w.exempt = resident_treaty.exempt_pay(w)
    care = credits.care_benefits(w, members, w2s)
    w.add(f, "1a", boxes(w2s, "1"), joint_choice.foreign_pay(w), [w.cite("wages")])
    s.derive(f, "1z")
    investments.interest_and_dividends(w)
    sold = investments.sales(w)
    investments.share_pay(w)
    s.derive(f, "9")
    deductions.adjustments(w)
    s.derive(f, "11a")
    s.derive(f, "11b")

    # deductions and tax
    deductions.deduction(w, items, w2s)
    deductions.schedule_1a(w, w2s)
    deductions.business_income(w, sold)
    deductions.itemized_limit_box(w)
    s.derive(f, "14")
    s.derive(f, "15")
    deductions.income_tax(w, sold)
    deductions.alternative_minimum_tax(w, sold)
    investments.carryover_note(w, sold)

    # credits against the tax, each after the ones before it
    credits.foreign_tax(w)
    credits.care_credit(w, care, w2s)
    credits.education(w, members)
    credits.savers_credit(w, w2s)
    if any(s.amount("sched_3", n) for n in ("1", "2", "3")):
        s.derive("sched_3", "8")
        s.copy(f, "20", "sched_3", "8")
    credits.child_credit(w, members)
    if s.amount(f, "19") or s.amount(f, "20"):
        s.derive(f, "21")
    s.derive(f, "22")
    withheld_medicare = _other_taxes(w, w2s)
    s.derive(f, "total_tax")

    # payments
    _payments(w, w2s, withheld_medicare)
    in_us = credits.earned_income_credit(w, members, married)
    _schedule_3_payments(w, w2s)
    credits.additional_child_credit(w, w2s)
    shared.refundable_credits(s, f, w.check, w.notes)
    s.derive(f, "33")
    household.tick_dependents(w, members)
    # A child who lived here with the filer says it for the filer alone.
    if any(in_us.values()) and not w.joint or shared.main_home_in_us(w.check, w.people):
        s.tick(f, "main_home_in_us")
    return w


def _medicare_status(w: Work, w2s: list[Any]) -> str:
    """Whose threshold Form 8959 takes: $125,000 "in the case of a married taxpayer (as defined in section 7703) filing a
    separate return", IRC 3101(b)(2)(B), and a return as head of household is a separate return (Pub. 501 (2025), p. 8). The
    form lists $200,000 for every head of household, so the note has the difference."""
    if w.status != "head_of_household" or sum(boxes(w2s, "5").values(), Decimal(0)) <= (
            w.law.tax.additional_medicare_tax.thresholds[SEPARATE]) or not household.still_married(w):
        return w.status
    tax, printed = (form_8959(x, w.year, w2s=w2.medicare_rows(w2s)).additional_medicare_tax for x in (SEPARATE, w.status))
    if tax != printed:
        w.note("medicare_tax_limit_while_married", amount=tax - printed)
    else:  # the form goes along above this limit, and a few dollars more round to no tax
        w.note("medicare_tax_limit_while_married_same_tax")
    return SEPARATE


def _other_taxes(w: Work, w2s: list[Any]) -> int:
    """Schedule 2 Part II. Returns Form 8959 line 24, the withholding it moves to Form 1040 line 25c."""
    s, two = w.s, "sched_2"
    withheld = shared.taxes_on_wages(s, w.facts, w2s, _medicare_status(w, w2s))
    invested = investments.each_alone(w) if w.facts.by_choice is not None else investments.form_8960(s, w.status, w.year, w)
    if invested and s.amount("sched_a", "5a"):
        w.note("niit_state_tax_not_deducted")  # Form 8960 line 9b, by a method the person chooses
    if two in s.forms:
        s.derive(two, "21")
        s.copy("f1040", "23", two, "21")
    return withheld


def _payments(w: Work, w2s: list[Any], withheld_medicare: int) -> None:
    s, f = w.s, "f1040"
    w.add(f, "25a", boxes(w2s, "2"))
    w.add(f, "25b", boxes([d for d in w.facts.documents if d.kind in _INCOME[1:]], "4"))
    if withheld_medicare:
        s.copy(f, "25c", "f8959", "24")
    s.derive(f, "25d")
    shared.entered(s, w.facts, f, "26", ("estimated_tax_paid", "overpayment_applied"))


def _schedule_3_payments(w: Work, w2s: list[Any]) -> None:
    """The extension payment and the credit for too much Social Security tax."""
    s, three = w.s, "sched_3"
    shared.entered(s, w.facts, three, "10", ("extension_paid",))
    w.notes += shared.excess_social_security(s, w.facts, w2s, w.people)
    if s.amount(three, "10") or s.amount(three, "11"):
        s.derive(three, "15")
        s.copy("f1040", "31", three, "15")


def _finish(w: Work) -> ComputedReturn:
    s, f = w.s, "f1040"
    outcome = shared.refund_or_owed(s, f)
    s.finish()
    w.notes += shared.underpayment_notes(s, f, outcome)
    if told := resident_treaty.treaty_note(w.facts):
        w.note(told)
    w.notes += shared.item_notes(w.facts)
    return ComputedReturn(
        year=w.year, form="1040", filing_status=w.status, scope_id=SCOPE.id, forms=s.forms, boxes=s.boxes, entries=w.entries,
        not_due=s.not_due, notes=w.notes, outcome=outcome)


# ── the scope ────────────────────────────────────────────────────────────────
_last: list[tuple[ReturnFacts, str, Check, ComputedReturn | None]] = []


def _run(facts: ReturnFacts) -> tuple[Check, ComputedReturn | None]:
    """Checking and computing are one pass, so a return that was just checked is not worked again."""
    rules = str(knowledge_dir())
    kept = _last[0] if _last else None
    if kept is not None and kept[:2] == (facts, rules):
        return kept[2:]
    w = _work(facts)
    done = None if w.check.problems else _finish(w)
    _last[:] = [(facts.model_copy(deep=True), rules, w.check, done)]
    return w.check, done


def _check(check: Check) -> None:
    found = _run(check.facts)[0]
    check.take(found.problems, found.offered)


def _compute(facts: ReturnFacts) -> ComputedReturn:
    found, done = _run(facts)
    if done is None:
        raise OutOfScope(list(found.problems))
    return done.model_copy(deep=True)


SCOPE = Scope(
    id="resident_common", order=20, matches=_matches, check=_check, compute=_compute,
    documents={
        "W-2": w2.BOXES | {"7", "10", "14b"}, "1095-B": ANY_BOX, "1095-C": ANY_BOX, "paystub": ANY_BOX, **investments.DOCUMENTS,
        **foreign_interest.DOCUMENTS,
        **shared.INFORMING, "1099-G": frozenset({"payer_name", "2"}), "1098-E": frozenset({"lender_name", "1"}), "1098-T": frozenset({"filer_name", "1", "5", "7"}),
    },
    answers=base.SCOPE.answers | ANSWERS | {"child_care", "sold_employer_stock", "incentive_shares_kept", *SHARE_ANSWERS, "loan_in_own_name"} | joint_choice.ANSWERS | foreign_interest.ANSWERS,
    questions=(*QUESTIONS, *joint_choice.QUESTIONS, *foreign_interest.QUESTIONS),
)
