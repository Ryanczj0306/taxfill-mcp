"""``dual_status_wages``: the year a person became a U.S. resident, with Form W-2 wages only.

An adapter to :func:`taxfill_core.dual_status.dual_status_return`, which holds the rules, their sources and its reading of
the layout. Form 1040 is the return with the whole year's figures; Form 1040-NR is the statement for the nonresident
part. This module asks how the pay splits between the two parts, builds both forms line by line and stops if a line
differs from that operation's.

* The split is a fact only the paystubs hold. It is asked, for all Forms W-2 together, and never worked out from days.
* The First-Year Choice (Pub. 519 (2025) pp. 10-11) is used only when the person says they make it, and only when
  :func:`taxfill_core.first_year_choice.first_year_choice` finds every condition met.
* No standard deduction: state income tax is the one itemized deduction here."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core import calc, residency
from taxfill_core.compute import nonresident, shared, w2
from taxfill_core.compute.engine import ANY_BOX, Check, Scope, law, money, source
from taxfill_core.compute.models import ComputedReturn, Note, Outcome, Problem, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.shared import PAYMENTS, boxes, check_words, entered
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.dual_status import DualStatusResult, dual_status_return
from taxfill_core.first_year_choice import FirstYearChoiceResult, first_year_choice
from taxfill_core.schedule_a import salt_limit

__all__ = ["SCOPE"]

ME = "taxpayer"
R, NR = "f1040", "f1040nr"
WAGES, WITHHELD, STATE = ("nonresident_period_wages", "nonresident_period_withholding", "nonresident_period_state_tax")
_ZERO = (Decimal("0.00"),)
QUESTIONS = (
    *(Question(name, "money", _ZERO) for name in (WAGES, WITHHELD, STATE)),
    Question("first_year_choice_last_year", "yes_no"),
    *(q for q in nonresident.QUESTIONS if q.id in ("first_year_choice", "worked_outside_us")),
)


def _says(facts: ReturnFacts, question: str) -> Any:
    return facts.answers.get(f"{ME}.{question}")


def _w2s(facts: ReturnFacts) -> list:
    return [d for d in facts.documents if d.kind == "W-2"]


def _state_boxes(facts: ReturnFacts) -> dict[tuple[str, str], Decimal]:
    return shared.state_tax_boxes(_w2s(facts))


def _by_choice(facts: ReturnFacts) -> bool:
    return facts.residency.status == "nonresident" and _says(facts, "first_year_choice") == "make"


def _matches(facts: ReturnFacts) -> list[Problem]:
    out: list[tuple[str, dict[str, Any]]] = []
    if facts.residency.status != "dual_status" and not _by_choice(facts):
        out.append(("residency_not_covered", {"residency": facts.residency.status}))
    return [Problem(code=code, params=params, kind="out_of_scope") for code, params in out]


def _check(c: Check) -> None:
    facts, documents = c.facts, _w2s(c.facts)
    if facts.dependents:
        c.refuse("dependents_not_covered")
    if facts.filing_status not in nonresident.STATUSES:
        c.refuse("filing_status_not_covered", filing_status=facts.filing_status)
    if facts.dependents or facts.filing_status not in nonresident.STATUSES:
        return
    born = c.need("birth_date")
    if shared.born_65(facts.year, born):
        c.refuse("age_65_not_covered")
    for d in facts.documents:
        if d.owner != ME:
            c.refuse("document_owner_not_covered", document_id=d.id, owner=d.owner)
    if not documents:
        c.add("missing", "document_missing", document_kind="W-2", owner=ME)
    shared.check_documents(c)
    shared.check_paystubs(c)
    w2.check_w2s(c, documents, born)
    for d in documents:
        for name, code, amount in w2.box12(d):
            if code in w2.UNCOLLECTED and amount:
                c.refuse("w2_code_not_covered", document_id=d.id, box=name, w2_code=code)
    for question in ("marketplace_insurance", "foreign_accounts", "worked_outside_us"):
        if c.need(question):
            c.refuse("answer_not_covered", question=question, person=ME)
    for item in c.need("other_items") or ():
        c.refuse("item_not_covered", item=item)
    shared.check_payments(c)
    shared.check_box14_told(c, documents)
    if _says(facts, "extension_paid"):
        c.refuse("answer_not_covered", question="extension_paid", person=ME)
    for item, amount in (check_words(c, "itemizable_items", "itemized_amounts") or {}).items():
        if amount:
            c.refuse("item_not_covered", item=item)  # which part of the year it was paid in, and under which rules
    if facts.residency.country is None:
        c.need("citizenship")
    if "claim" in (_says(facts, "treaty_exemption"), _says(facts, "treaty_standard_deduction")):
        c.refuse("treaty_claim_not_covered")
    choice = _choice(c)
    split = [c.need(WAGES), c.need(WITHHELD), *([c.need(STATE)] if _state_boxes(facts) else [])]
    if any(money(d, "1") is None or money(d, "2") is None for d in documents) or None in split or not documents:
        return
    totals = [_total(facts, "1"), _total(facts, "2"), sum(_state_boxes(facts).values(), Decimal(0))]
    for question, part, total in zip((WAGES, WITHHELD, STATE), split, totals):
        if part > total:
            c.add("missing", "facts_contradict", questions=[question])
    if any(p.code == "facts_contradict" for p in c.problems):
        return
    _check_figures(c)
    if choice is not False and not c.problems:
        try:
            _work(facts)
        except ValueError:  # its text repeats figures, so only the code goes on
            c.refuse("dual_status_not_covered")


def _total(facts: ReturnFacts, name: str) -> Decimal:
    return sum(boxes(_w2s(facts), name).values(), Decimal(0))


def _check_figures(c: Check) -> None:
    facts, documents = c.facts, _w2s(c.facts)
    wages = calc.irs_round(_total(facts, "1"))
    limit, *_ = salt_limit(law(facts.year).tax.salt_cap, wages, facts.filing_status)
    if sum(_itemized(facts)) > limit:
        c.refuse("state_tax_limit_not_covered")
    withheld = [str(amount) for amount in (
        sum(boxes(group, "4").values(), Decimal(0)) for group in w2.by_employer(documents).values())]
    if calc.excess_ss(withheld, facts.year).credit:
        c.refuse("excess_social_security_not_covered")
    shared.check_savers_credit(c, documents, ME, wages)


def _choice(c: Check) -> bool | None:
    """Whether the First-Year Choice can be made: None when it is not asked for."""
    if not _by_choice(c.facts):
        return None
    last_year = c.need("first_year_choice_last_year")
    if not ((c.facts.residency.result or {}).get("inputs") or {}).get("stays"):
        c.add("missing", "question_open", question="presence", person=ME, year=c.facts.year)
        return False
    if last_year is None:
        return False
    if _resident_last_year(c.facts) is None:
        c.add("missing", "question_open", question="filed_forms", person=ME, year=c.facts.year - 1)
        return False
    try:
        elected = _elected(c.facts)
    except ValueError:
        elected = None
    if elected is None or not elected.elected:
        c.refuse("first_year_choice_not_available")
        return False
    return True


def _days_next_year(facts: ReturnFacts) -> int | None:
    """Days here in the year after, as far as the recorded stays go: the test of that year must be met already."""
    given = facts.residency.result["inputs"]
    if given.get("following_year_days") is not None:
        return given["following_year_days"]
    stays = [(date.fromisoformat(str(a)), date.fromisoformat(str(b))) for a, b in given["stays"]]
    return calc.presence_days_by_year(stays).get(facts.year + 1, 0)


def _resident_last_year(facts: ReturnFacts) -> bool | None:
    """Whether either residency test was met for the year before: recorded, or settled by that year's own days."""
    given, year = facts.residency.result["inputs"], facts.year - 1
    if given.get("prior_year_resident") is not None:
        return given["prior_year_resident"]
    days = {int(y): n for y, n in given["days_by_year"].items() if int(y) <= year}
    if given.get("lpr_start") or year not in days:
        return None
    if not days[year]:  # the substantial presence test needs 31 days in the year itself
        return False
    if not {year - 1, year - 2} <= set(days):
        return None
    try:
        found = residency.classify(given["visa_periods"], days, year, first_us_entry=given.get("first_us_entry"))
    except ValueError:
        return None
    return found.classification != "nonresident" if found.definitive else None


def _elected(facts: ReturnFacts) -> FirstYearChoiceResult:
    given = facts.residency.result["inputs"]
    return first_year_choice(
        facts.year, given["visa_periods"], {int(y): n for y, n in given["days_by_year"].items()},
        presence=[{"arrive": a, "depart": b} for a, b in given["stays"]],
        following_year_days=_days_next_year(facts), prior_year_resident=_resident_last_year(facts),
        prior_year_choice=_says(facts, "first_year_choice_last_year"),
        lawful_permanent_resident=bool(given.get("is_lawful_permanent_resident")),
        first_us_entry=given.get("first_us_entry"), elect=True)


def _itemized(facts: ReturnFacts) -> tuple[int, int]:
    """State tax of the nonresident and the resident part, which add to the rounded total."""
    total = calc.irs_round(sum(_state_boxes(facts).values(), Decimal(0)))
    first = min(calc.irs_round(_says(facts, STATE) or 0), total) if total else 0
    return first, total - first


def _work(facts: ReturnFacts) -> DualStatusResult:
    documents, settled = _w2s(facts), facts.residency
    wages, withheld = calc.irs_round(_total(facts, "1")), calc.irs_round(_total(facts, "2"))
    before = min(calc.irs_round(_says(facts, WAGES)), wages), min(calc.irs_round(_says(facts, WITHHELD)), withheld)
    medicare = calc.irs_round(sum((money(d, "5") or money(d, "1") or Decimal(0) for d in documents), Decimal(0)))
    if _by_choice(facts):
        chosen = _elected(facts).model_dump(mode="json")
        basis: dict[str, Any] = {"residency_basis": "first_year_choice", "first_year_choice": chosen,
                                 "change_date": chosen["residency_starting_date"]}
    else:
        if settled.result is None or settled.starting_date is None:
            raise ValueError("no settled starting date")
        start = settled.starting_date.isoformat()
        green = (settled.result.get("inputs") or {}).get("lpr_start") == start
        basis = {"residency_basis": "green_card" if green else "substantial_presence_test", "residency": settled.result,
                 "change_date": start}
    first, second = _itemized(facts)
    return dual_status_return(
        facts.year, "arrival", filing_status=facts.filing_status,
        wages=[{"label": "Forms W-2", "box1": wages, "box2": withheld, "medicare_wages": medicare,
                "nonresident_period": {"wages": before[0], "withholding": before[1]},
                "resident_period": {"wages": wages - before[0], "withholding": withheld - before[1]}}],
        itemized_deductions={"nonresident_period": first, "resident_period": second},
        estimated_payments=calc.irs_round(sum(
            (_says(facts, q) or Decimal(0) for q in ("estimated_tax_paid", "overpayment_applied")), Decimal(0))), **basis)


def _compute(facts: ReturnFacts) -> ComputedReturn:
    done, s, documents = _work(facts), Sheet(facts.year), _w2s(facts)
    state = _state_boxes(facts)
    cited = done.citations

    # the return: the whole year
    s.add_boxes(R, "1a", boxes(documents, "1"))
    s.forms[R]["1a"].source.citations.append(source(facts.year, "wages"))
    for name in ("1z", "9", "11a", "11b"):
        s.derive(R, name)
    if state:
        s.put(R, "12e", sum(_itemized(facts)), "document", "sum_boxes", [box(*key) for key in state], cited)
    s.derive(R, "14")
    s.derive(R, "15")
    tax = calc.tax_from_taxable_income(s.amount(R, "15"), facts.filing_status, facts.year)
    s.put(R, "16", tax.tax, "law", "tax_table" if tax.method == "tax_table" else "tax_schedule", [line(R, "15")],
          [tax.citation])
    for name in ("18", "22", "24"):
        s.derive(R, name)
    s.add_boxes(R, "25a", boxes(documents, "2"))
    s.derive(R, "25d")
    entered(s, facts, R, "26", ("estimated_tax_paid", "overpayment_applied"))
    for name in ("33", "34", "37"):
        s.derive(R, name)
    if s.amount(R, "34"):
        s.derive(R, "35a")

    # the statement: the part of the year as a nonresident
    period = next(p for p in done.periods if p.period == "nonresident")
    for name, amount, question in (("1a", period.taxable_wages, WAGES), ("12", period.itemized_deductions, STATE),
                                   ("25a", period.withholding, WITHHELD)):
        if amount or name == "1a":
            s.put(NR, name, amount, "answer", "period_share", [answer(f"{ME}.{question}")], cited)
    for name in ("1z", "9", "11a", "11b", "14", "15"):
        s.derive(NR, name)
    if period.withholding:
        s.derive(NR, "25d")

    entries: dict[str, dict[str, str]] = {}
    for form, document in ((R, done.return_document), (NR, done.statement_document)):
        amounts = {}
        for name, value in document.values.items():
            if value is True:
                s.tick(form, name)
            elif isinstance(value, str):
                entries.setdefault(form, {})[name] = value
            else:
                amounts[name] = value
        s.forms[form] = {name: found for name, found in s.forms[form].items()
                         if found.amount or name not in ("34", "37")}
        if {name: found.amount for name, found in s.forms[form].items() if found.amount} != amounts:
            raise ValueError(f"{form}: the lines differ from dual_status_return's")
    s.finish(statement=NR)

    notes = [Note(code="dual_status_paper_only")]
    if period.withholding:  # "Stmt" and the amount, to the right of line 25d
        notes.append(Note(code="dual_status_statement_withholding", params={"amount": period.withholding}))
    if _by_choice(facts):
        notes.append(Note(code="first_year_choice_statement_needed"))
    if s.amount(R, "37") >= law(facts.year).tax.estimated_tax_safe_harbor.underpayment_de_minimis:
        notes.append(Note(code="underpayment_penalty_not_figured"))
    records = ((facts.residency.result or {}).get("exempt_years") or {}).get("records") or ()
    if any(r["year"] == facts.year and r["exempt"] for r in records):
        notes.append(Note(code="form_8843_goes_with_it"))
    found = nonresident.offer(facts)
    if found is not None:
        notes.append(Note(code="treaty_not_checked" if found == "unread" else "treaty_exemption_not_claimed"))
    refund, owed = s.amount(R, "34"), s.amount(R, "37")
    return ComputedReturn(
        year=facts.year, form="1040", filing_status=facts.filing_status, scope_id=SCOPE.id, forms=s.forms, boxes=s.boxes,
        entries=entries, not_due=s.not_due, notes=notes,
        outcome=Outcome(kind="refund" if refund else "owed" if owed else "even", amount=refund or owed))


SCOPE = Scope(
    id="dual_status_wages", order=40, matches=_matches, check=_check, compute=_compute,
    documents={"W-2": w2.BOXES, "1095-B": ANY_BOX, "1095-C": ANY_BOX, "paystub": ANY_BOX},
    answers=frozenset({
        "birth_date", "blind", "claimed_as_dependent", "other_items", "marketplace_insurance", "foreign_accounts",
        "itemizable_items", "itemized_amounts", *PAYMENTS, *PAYMENTS.values(), "w2_box14", "full_time_student",
        "treaty_exemption", "treaty_standard_deduction", *(q.id for q in QUESTIONS),
    }),
    questions=QUESTIONS,
)
