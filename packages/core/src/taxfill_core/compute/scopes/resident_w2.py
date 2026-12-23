"""``resident_w2``: a single U.S. resident all year whose income is wages on Forms W-2, with the standard deduction.

Computed: the standard deduction with age and blindness, and of a filer someone can claim as a dependent, Schedule 1-A's
deduction for people 65 or older, the tax,
Additional Medicare Tax (Form 8959), uncollected Social Security and Medicare tax (W-2 codes A, B, M, N), the credit for
too much Social Security tax from two or more employers, the earned income credit without a child, and payments beside
withholding. Whatever else could change the return refuses: a credit that may be due, itemized deductions that may be
larger, a treaty exemption the person wants.

Alternative minimum tax is not figured because it cannot apply here: the income is wages and the standard deduction is
the one add-back. For single, Form 6251 (2025) takes 26% (28% over $239,100) of wages over $88,100, an exemption that
shrinks from $626,350; the regular tax on the same wages is higher everywhere (test_compute_return.py scans it).

Read 2026-12-22: Instructions for Form 1040 (2025), pp. 23-46 and 106-117; Schedule 1-A, 2 and 3 (2025); Form 8959."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import shared, w2
from taxfill_core.compute.engine import ANY_BOX, Check, Scope, law, money, source
from taxfill_core.compute.models import ComputedReturn, FactDocument, Note, Problem, ReturnFacts
from taxfill_core.compute.sheet import Sheet, answer, line
from taxfill_core.knowledge import Citation, list_treaty_countries, load_treaty, normalize_treaty_country

__all__ = ["SCOPE", "TREATY_NOTES", "check_treaty", "treaty_state"]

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


def _eic_in_reach(facts: ReturnFacts, born: date) -> bool:
    """Wages and age leave a credit possible: Instructions, Step 4 question 2 (p. 41) and Step 5 question 3 (p. 42)."""
    return shared.eic_in_reach(facts.year, _wages(facts), _wages(facts), 0) and shared.eic_age(facts.year, born)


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
    for question in ("marketplace_insurance", "foreign_accounts"):
        if check.need(question):
            check.refuse("answer_not_covered", question=question, person=ME)
    for item in check.need("other_items") or ():
        check.refuse("item_not_covered", item=item)
    shared.check_payments(check)
    shared.check_box14_told(check, documents)
    check_treaty(check)
    items = shared.check_words(check, "itemizable_items", "itemized_amounts")
    if born is None or blind is None or any(money(d, "1") is None for d in documents) or not documents:
        return  # nothing below can be judged without these
    _check_itemizing(check, documents, born, items or {})
    _check_credits(check, documents, born)


def _check_itemizing(check: Check, documents: list[FactDocument], born: date, items: dict[str, Decimal]) -> None:
    """Refuse when Schedule A could beat the standard deduction. The total here is the most it could be."""
    tax = law(check.facts.year).tax
    local = sum((money(d, b) or Decimal(0) for d in documents for b in ("17", "19")), w2.box14_state_taxes(documents))
    local += sum(items.get(k, Decimal(0)) for k in ("state_local_tax", "real_estate_tax", "personal_property_tax"))
    medical = items.get("medical", Decimal(0)) - tax.schedule_a.medical_agi_floor_rate * _wages(check.facts)
    most = min(local, Decimal(tax.salt_cap["cap"])) + max(medical, Decimal(0)) + sum(
        items.get(k, Decimal(0)) for k in ("mortgage_interest", "charity", "other"))
    if most > _standard(check.facts, born)[0]:
        check.refuse("itemizing_may_be_larger")


def _check_credits(check: Check, documents: list[FactDocument], born: date) -> None:
    facts, wages = check.facts, _wages(check.facts)
    eic = _eic_in_reach(facts, born)
    if eic or _born_65(facts, born):
        valid = check.need("ssn_valid_for_work")
        if eic and valid is not False:
            home, child = check.need("main_home_in_us"), check.need("eic_child_of_another")
            if home is not False and child is not True:
                # Step 4, question 6 (p. 42): household.dependent_taxpayer has the rule and its exception.
                claimed = _says(facts, "claimed_as_dependent") and check.need("claimant_has_to_file") is not False
                if not claimed and check.need("eic_disallowed_before"):
                    check.refuse("eic_after_disallowance_not_covered")  # Form 8862, p. 43
    if _standard(facts, born)[0] < wages:
        shared.check_savers_credit(check, documents, ME, wages)


def check_treaty(check: Check) -> None:
    """A treaty can exempt wages of someone who is a U.S. resident by now. The choice is the person's."""
    if treaty_state(check.facts) == "ask":
        if check.need("treaty_exemption") == "claim":
            check.refuse("treaty_claim_not_covered")
    elif treaty_state(check.facts) == "country":
        check.need("citizenship")


# What a resident reads about a treaty that the figures do not use, by ``treaty_state``.
TREATY_NOTES = {"ask": "treaty_exemption_not_claimed", "unread": "treaty_not_checked",
                "teacher": "treaty_teacher_not_checked"}


def treaty_state(facts: ReturnFacts) -> str | None:
    """'ask' when a shipped treaty exempts wages of a student (F, J, M, Q) or a teacher or researcher (J, Q) and excepts
    the article from its saving clause; 'country' when the citizenship is missing; 'unread' for a country without a
    treaty file here; 'teacher' when such an article for teachers and researchers exists and the visa (H-1B, O-1) does
    not say whether the person is one."""
    held = [s.strip().upper() for s in facts.residency.statuses_in_year]
    if facts.residency.citizen or not held:
        return None
    exchange = any(s.startswith(shared.EXCHANGE) for s in held)
    if facts.residency.country is None:
        return "country" if exchange else None
    if normalize_treaty_country(facts.residency.country) not in list_treaty_countries():
        return "unread" if exchange else None
    treaty = load_treaty(facts.residency.country)
    student, teacher = treaty.student, treaty.teacher_researcher
    if exchange and student is not None and student.saving_clause_exception and student.compensation_limit and (
            shared.student_time(facts) != "past"):
        return "ask"
    if teacher is not None and teacher.saving_clause_exception:
        if any(s.startswith(("J-1", "Q-1")) and "STUDENT" not in s for s in held):
            return "ask"
        return "teacher" if any(s.startswith(("H-1B", "O-1")) for s in held) else None
    return None


# ── the forms ────────────────────────────────────────────────────────────────
def _compute(facts: ReturnFacts) -> ComputedReturn:
    s, documents, notes = Sheet(facts.year), _w2s(facts), []
    f, born, blind = "f1040", _says(facts, "birth_date"), bool(_says(facts, "blind"))
    s.tick(f, "filing_status.single")
    s.tick(f, "digital_assets.no")
    if _says(facts, "main_home_in_us"):
        s.tick(f, "main_home_in_us")

    # income
    s.add_boxes(f, "1a", shared.boxes(documents, "1"))
    s.forms[f]["1a"].source.citations.append(source(facts.year, "wages"))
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
    if "sched_2" in s.forms:
        s.derive("sched_2", "21")
        s.copy(f, "23", "sched_2", "21")
    for name in ("18", "22", "24"):
        s.derive(f, name)

    # payments
    s.add_boxes(f, "25a", shared.boxes(documents, "2"))
    if withheld_medicare:
        s.copy(f, "25c", "f8959", "24")
    s.derive(f, "25d")
    shared.entered(s, facts, f, "26", ("estimated_tax_paid", "overpayment_applied"))
    _credits(s, facts, documents, notes, born)
    s.derive(f, "33")
    outcome = shared.refund_or_owed(s, f)
    s.finish()

    if outcome.kind == "owed" and outcome.amount >= law(facts.year).tax.estimated_tax_safe_harbor.underpayment_de_minimis:
        notes.append(Note(code="underpayment_penalty_not_figured"))  # line 38
    if told := TREATY_NOTES.get(treaty_state(facts) or ""):
        notes.append(Note(code=told))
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
    shared.senior_deduction(s, s.year, (ME,), next(p for p in done.parts if p.part == "V"), done.citation)
    s.derive(a, "38")
    s.copy("f1040", "13b", a, "38")
    return None


def _credits(s: Sheet, facts: ReturnFacts, documents: list[FactDocument], notes: list[Note], born: date) -> None:
    f = "f1040"
    # Earned income credit, no qualifying child
    income = [line(f, "1z"), line(f, "11b")]
    s.blank(f, ["27a"], income if shared.eic_age(facts.year, born) else [*income, answer(f"{ME}.birth_date")])
    if _eic_in_reach(facts, born):
        keys = ("ssn_valid_for_work", "main_home_in_us", "eic_child_of_another")
        valid, home, child = (_says(facts, k) for k in keys)
        claimed = _says(facts, "claimed_as_dependent") and _says(facts, "claimant_has_to_file")
        if valid and home and not child and claimed:
            s.blank(f, ["27a"], [*income, *(answer(f"{ME}.{k}") for k in ("claimed_as_dependent", "claimant_has_to_file"))])
        elif valid and home and not child:
            earned = s.amount(f, "1z")
            credit = calc.eitc(earned, s.amount(f, "11b"), 0, STATUS, facts.year)
            if credit.eitc:
                s.put(f, "27a", credit.eitc, "law", "eic_table",
                      [line(f, "1z"), line(f, "11b"), *(answer(f"{ME}.{k}") for k in ("birth_date", *keys))],
                      [credit.citation, source(facts.year, "earned_income_credit")])
        else:
            s.tick(f, "27c")
            s.blank(f, ["27a"], [*income, *(answer(f"{ME}.{k}") for k in keys)])
    # Schedule 3 Part II
    shared.entered(s, facts, "sched_3", "10", ("extension_paid",))
    notes += shared.excess_social_security(s, facts, documents, (ME,))
    if "sched_3" in s.forms:
        s.derive("sched_3", "15")
        s.copy(f, "31", "sched_3", "15")
    if s.amount(f, "27a") or s.amount(f, "31"):
        s.derive(f, "32")


SCOPE = Scope(
    id="resident_w2", order=10, matches=_matches, check=_check, compute=_compute,
    documents={"W-2": w2.BOXES, "1095-B": ANY_BOX, "1095-C": ANY_BOX, "paystub": ANY_BOX},
    answers=frozenset({
        "any_w2", "birth_date", "blind", "claimed_as_dependent", "claimed_on_another_return", "claimant_has_to_file", "other_items",
        "marketplace_insurance", "foreign_accounts",
        "itemizable_items", "itemized_amounts", *shared.PAYMENTS, *shared.PAYMENTS.values(), "w2_box14", "ssn_valid_for_work",
        "main_home_in_us", "eic_child_of_another", "eic_disallowed_before", "full_time_student", "treaty_exemption",
    }),
)
