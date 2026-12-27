"""``resident_w2``: a single U.S. resident all year whose income is wages on Forms W-2, with the standard deduction.

Computed: the standard deduction with age and blindness, and of a filer someone can claim as a dependent, Schedule 1-A's
deduction for people 65 or older, the tax,
Additional Medicare Tax (Form 8959), uncollected Social Security and Medicare tax (W-2 codes A, B, M, N), the credit for
too much Social Security tax from two or more employers, the earned income credit without a child and who is paid it
(Schedule 3-A), and payments beside withholding. Whatever else could change the return refuses: a credit that may be due,
itemized deductions that may be larger, a gift that counts without itemizing, a treaty exemption the person claims
(``resident_common`` works a student's).

Alternative minimum tax is not figured because it cannot apply here: the income is wages and the standard deduction is
the one add-back. For single, Form 6251 takes 26% (28% over $239,100 in 2025, $244,500 in 2026) of wages over an exemption
($88,100; $90,100) that shrinks from $626,350 by 25% (2025) and from $500,000 by 50% (2026); the regular tax on the same
wages is higher everywhere (test_compute_return.py scans it).

Read 2026-12-22: Instructions for Form 1040 (2025), pp. 23-46 and 106-117; Schedule 1-A, 2 and 3 (2025); Form 8959. For
2026: Form 1040, Schedules 1-A, 2 and 3, Form 8959, and the drafts of the instructions and of Schedule 3-A."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import investments, resident_treaty, shared, w2
from taxfill_core.compute.engine import ANY_BOX, Check, Scope, law, money, source
from taxfill_core.compute.models import ComputedReturn, FactDocument, Note, Problem, ReturnFacts
from taxfill_core.compute.sheet import Sheet, answer, line
from taxfill_core.knowledge import Citation

__all__ = ["SCOPE"]

ME = "taxpayer"
STATUS = "single"


# ── reading the facts ────────────────────────────────────────────────────────
def _w2s(facts: ReturnFacts) -> list[FactDocument]:
    return [d for d in facts.documents if d.kind == "W-2"]


def _says(facts: ReturnFacts, question: str) -> Any:
    return facts.answers.get(f"{ME}.{question}")


def _wages(facts: ReturnFacts) -> int:
    """Form 1040 line 1a, which is the whole adjusted gross income in this scope."""
    return calc.irs_round(sum((money(d, "1") or Decimal(0) for d in _w2s(facts)), Decimal(0)))


def _born_65(facts: ReturnFacts, born: date) -> bool:
    return shared.born_65(facts.year, born)


def _standard(facts: ReturnFacts, born: date) -> tuple[int, list[Citation]]:
    return shared.standard_deduction(
        facts.year, STATUS, int(_born_65(facts, born)), int(bool(_says(facts, "blind"))),
        claimed=bool(_says(facts, "claimed_as_dependent")), earned=_wages(facts))


def _eic_income(facts: ReturnFacts) -> bool:
    """Step 1, question 1 (p. 40). Wages are the whole income here, so question 3 of Step 5 is the same one."""
    return shared.eic_income_below_limit(facts.year, _wages(facts), 0)


# ── what keeps the return out ────────────────────────────────────────────────
def _matches(facts: ReturnFacts) -> list[Problem]:
    out = []
    if facts.residency.status != "resident":
        out.append(("residency_not_covered", {"residency": facts.residency.status}))
    if facts.filing_status != STATUS:
        out.append(("filing_status_not_covered", {"filing_status": facts.filing_status}))
    if facts.dependents:
        out.append(("dependents_not_covered", {}))
    return [Problem(code=code, params=params, kind="out_of_scope") for code, params in out]


def _check(check: Check) -> None:
    facts, documents = check.facts, _w2s(check.facts)
    born, blind = check.need("birth_date"), check.need("blind")
    for d in facts.documents:
        if d.owner != ME:
            check.refuse("document_owner_not_covered", document_id=d.id, owner=d.owner)
    if not documents:
        shared.ask_for_w2(check)
    shared.check_documents(check)
    shared.check_paystubs(check)
    w2.check_w2s(check, documents, born)
    check.need("claimed_as_dependent")
    for question, said in (("marketplace_insurance", check.need("marketplace_insurance")),
                           # Not known: what such an account paid has to be asked, which the next scope does.
                           ("foreign_accounts", shared.foreign_accounts(check) or f"{ME}.foreign_accounts" in facts.unknown)):
        if said:
            check.refuse("answer_not_covered", question=question, person=ME)
    for item in check.need("other_items") or ():
        shared.refuse_item(check, item)
    shared.check_state_refund(check)
    shared.check_payments(check)
    shared.check_box14_told(check, documents)
    resident_treaty.check_treaty(check, worked=False)
    s = Sheet(facts.year)
    shared.work_authorization(s, "f1040", check, (ME,))
    shared.main_home_in_us(check, (ME,))  # offered here, so that a note says when nobody has answered
    items = shared.check_words(check, "itemizable_items", "itemized_amounts") or {}
    if items.get("charity") and s.prints("f1040", "gifts"):
        check.refuse("itemized_deductions_not_covered")
    if born is None or blind is None or any(money(d, "1") is None for d in documents) or not documents:
        return  # nothing below can be judged without these
    _check_itemizing(check, documents, born, items)
    _check_credits(check, documents, born)
    if not check.problems and s.prints("f1040", "credits_held_back") and _eic_income(facts) and shared.eic_age(facts.year, born):
        _work(facts, check)  # only the finished lines tell whether a part of the credit is paid out: Schedule 3-A


def _check_itemizing(check: Check, documents: list[FactDocument], born: date, items: dict[str, Decimal]) -> None:
    """Refuse when Schedule A could beat the standard deduction. The total here is the most it could be."""
    # With what is no state tax: where that alone would decide, resident_common says why it does not.
    local = sum(shared.state_tax_boxes(documents).values(), sum(a for *_, a in shared.no_state_tax(documents)))
    local += sum(items.get(k, Decimal(0)) for k in ("state_local_tax", "real_estate_tax", "personal_property_tax"))
    year = check.facts.year
    medical = items.get("medical", Decimal(0)) - shared.schedule_a_figures(year).medical_agi_floor_rate * _wages(check.facts)
    most = min(local, Decimal(law(year).tax.salt_cap["cap"])) + max(medical, Decimal(0)) + sum(
        items.get(k, Decimal(0)) for k in ("mortgage_interest", "charity", "other"))
    if most > _standard(check.facts, born)[0]:
        check.refuse("itemizing_may_be_larger")


def _check_credits(check: Check, documents: list[FactDocument], born: date) -> None:
    facts, wages = check.facts, _wages(check.facts)
    eic = _eic_income(facts)
    if eic or _born_65(facts, born):
        valid = check.need("ssn_valid_for_work")
        if eic and valid is not False and shared.eic_age(facts.year, born):
            home, child = check.need("main_home_in_us"), shared.child_of_another(check)
            if home is not False and child is not True:
                # Step 4, question 6 (p. 42): household.dependent_taxpayer has the rule and its exception.
                claimed = _says(facts, "claimed_as_dependent") and check.need("claimant_has_to_file") is not False
                if not claimed and wages and check.need("eic_disallowed_before"):
                    check.refuse("eic_after_disallowance_not_covered")  # Form 8862, p. 43
    if _standard(facts, born)[0] < wages:
        shared.check_savers_credit(check, documents, ME, wages)


# ── the forms ────────────────────────────────────────────────────────────────
def _work(facts: ReturnFacts, check: Check) -> tuple[Sheet, list[Note]]:
    s, documents, notes = Sheet(facts.year), _w2s(facts), []
    f, born, blind = "f1040", _says(facts, "birth_date"), bool(_says(facts, "blind"))
    s.tick(f, "filing_status.single")
    s.tick(f, "digital_assets.no")
    shared.work_authorization(s, f, check, (ME,))
    if shared.main_home_in_us(check, (ME,)):
        s.tick(f, "main_home_in_us")

    # income
    s.add_boxes(f, "1a", shared.boxes(documents, "1"))
    s.forms[f]["1a"].source.citations.append(source(facts.year, "wages"))
    resident_treaty.not_claimed(s, facts)
    for name in ("1z", "9", "11a", "11b"):
        s.derive(f, name)

    # deductions
    (standard, cited), over_65 = _standard(facts, born), _born_65(facts, born)
    claimed = bool(_says(facts, "claimed_as_dependent"))
    if claimed:
        s.tick(f, "12a.you_dependent")
    s.put(f, "12e", standard, "law", "standard_deduction", [
        *([line(f, "1z"), answer(f"{ME}.claimed_as_dependent")] if claimed else []), answer(f"{ME}.birth_date"),
        answer(f"{ME}.blind")], cited)
    if over_65:
        s.tick_born_65("you")
        if _says(facts, "ssn_valid_for_work"):
            _senior(s)
    if blind:
        s.tick(f, "12d.you_blind")
    s.derive(f, "14")
    taxable = s.derive(f, "15")

    # tax
    tax = calc.tax_from_taxable_income(taxable, STATUS, facts.year)
    s.put(f, "16", tax.tax, "law", "tax_table" if tax.method == "tax_table" else "tax_schedule", [line(f, "15")],
          [tax.citation])
    withheld_medicare = shared.taxes_on_wages(s, facts, documents)
    investments.form_8960(s, STATUS, facts.year)  # no tax: a form to attach above a threshold
    if "sched_2" in s.forms:
        s.derive("sched_2", "21")
        s.copy(f, "23", "sched_2", "21")
    for name in ("18", "22", "total_tax"):
        s.derive(f, name)

    # payments
    s.add_boxes(f, "25a", shared.boxes(documents, "2"))
    if withheld_medicare:
        s.copy(f, "25c", "f8959", "24")
    s.derive(f, "25d")
    shared.entered(s, facts, f, "26", ("estimated_tax_paid", "overpayment_applied"))
    _credits(s, facts, documents, notes, born)
    shared.refundable_credits(s, f, check, notes)
    s.derive(f, "33")
    return s, notes


def _compute(facts: ReturnFacts) -> ComputedReturn:
    s, notes = _work(facts, Check(facts))
    outcome = shared.refund_or_owed(s, "f1040")
    s.finish()
    notes += shared.underpayment_notes(s, "f1040", outcome)
    if told := resident_treaty.treaty_note(facts):
        notes.append(Note(code=told))
    notes += shared.item_notes(facts)
    return ComputedReturn(
        year=facts.year, form="1040", filing_status=STATUS, scope_id=SCOPE.id, forms=s.forms, boxes=s.boxes,
        not_due=s.not_due, notes=notes, outcome=outcome)


def _senior(s: Sheet) -> None:
    """Schedule 1-A Part V. The form's own steps, checked against calc's figure."""
    a = "sched_1a"
    magi = s.amount("f1040", "11b")
    done = calc.schedule_1a_deductions(magi, STATUS, s.year, seniors_qualifying=1)
    if not done.total_deduction:
        return s.blank(a, ["*"], [line("f1040", "11b")])
    s.copy(a, "1", "f1040", "11b")
    s.derive(a, "3")
    shared.senior_deduction(s, s.year, (ME,), next(p for p in done.parts if p.part == "V"))
    s.derive(a, "total")
    s.copy("f1040", "schedule_1a", a, "total")
    return None


def _credits(s: Sheet, facts: ReturnFacts, documents: list[FactDocument], notes: list[Note], born: date) -> None:
    f = "f1040"
    # Earned income credit, no qualifying child: the income, the number (Step 1), then the age (Step 4), as the instructions ask
    income, aged = [line(f, "1z"), line(f, "11b")], shared.eic_age(facts.year, born)
    s.blank(f, ["27a"], income if aged else [*income, answer(f"{ME}.birth_date")])
    if _eic_income(facts) and not _says(facts, "ssn_valid_for_work"):
        s.tick(f, "27c")
        s.blank(f, ["27a"], [*income, answer(f"{ME}.ssn_valid_for_work")])
    elif _eic_income(facts) and aged:
        keys = ("ssn_valid_for_work", "main_home_in_us", "eic_child_of_another")
        home, child = _says(facts, "main_home_in_us"), _says(facts, "eic_child_of_another")
        if child:
            child, keys = _says(facts, "eic_other_has_to_file"), (*keys, "eic_other_has_to_file")
        claimed = _says(facts, "claimed_as_dependent") and _says(facts, "claimant_has_to_file")
        if home and not child and claimed:
            s.blank(f, ["27a"], [*income, *(answer(f"{ME}.{k}") for k in ("claimed_as_dependent", "claimant_has_to_file"))])
        elif home and not child:
            earned = s.amount(f, "1z")
            done = calc.eitc(earned, s.amount(f, "11b"), 0, STATUS, facts.year)
            if done.eitc:
                s.put(f, "27a", done.eitc, "law", "eic_table",
                      [line(f, "1z"), line(f, "11b"), *(answer(f"{ME}.{k}") for k in ("birth_date", *keys))],
                      [done.citation, source(facts.year, "earned_income_credit")])
            else:  # EIC Worksheet A, p. 46: "If line 2 is zero, ... Check the box on Form 1040 or 1040-SR, line 27c."
                s.tick(f, "27c")
        else:
            s.tick(f, "27c")
            s.blank(f, ["27a"], [*income, *(answer(f"{ME}.{k}") for k in keys)])
    # Schedule 3 Part II
    shared.entered(s, facts, "sched_3", "10", ("extension_paid",))
    notes += shared.excess_social_security(s, facts, documents, (ME,))
    if "sched_3" in s.forms:
        s.derive("sched_3", "15")
        s.copy(f, "31", "sched_3", "15")


SCOPE = Scope(
    id="resident_w2", order=10, matches=_matches, check=_check, compute=_compute,
    documents={"W-2": w2.BOXES, "1095-B": ANY_BOX, "1095-C": ANY_BOX, "paystub": ANY_BOX},
    answers=frozenset({
        "any_job", "any_w2", "birth_date", "blind", "claimed_as_dependent", "claimed_on_another_return", "claimant_has_to_file", "other_items",
        "marketplace_insurance", "foreign_accounts",
        "itemized_refund_year", "itemizable_items", "itemized_amounts", *shared.PAYMENTS, *shared.PAYMENTS.values(), "w2_box14", "ssn_valid_for_work",
        "main_home_in_us", "eic_child_of_another", "eic_other_has_to_file", "eic_disallowed_before", "full_time_student", "citizen_or_work_authorized",
        "citizen_or_qualified_alien", *resident_treaty.ANSWERS,
    }),
    questions=resident_treaty.QUESTIONS,
)
