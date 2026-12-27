"""``dual_status_wages``: the year a person became a U.S. resident, with Form W-2 wages, and interest and ordinary dividends
on Forms 1099, and interest from banks abroad.

An adapter to :func:`taxfill_core.dual_status.work_dual_status`, which holds the rules, their sources and its reading of
the layout. Form 1040 is the return with the whole year's figures; Form 1040-NR is the statement for the nonresident
part. This module asks how the pay splits between the two parts, builds both forms line by line and stops if a line
differs from that working's.

* The split is a fact only the paystubs hold. It is asked, for all Forms W-2 together, and never worked out from days.
* Forms 1099-INT and 1099-DIV: income belongs to the part of the year in which it was received (Pub. 519 (2025) p. 45,
  Income Subject to Tax). That is asked too, one question for all documents of a kind. The working above takes wages
  only, so here it still holds the residency rules and the wages, and the rest is worked in this file:

  - The resident part is ordinary income of Form 1040, lines 2b to 3b, with Schedule B when it is due.
  - In the nonresident part neither is connected with a job in the U.S. Dividends are taxed at 30% or a treaty's rate
    with no deduction (Schedule NEC); that tax goes on Schedule 2 of Form 1040, line 17o in 2025 (Instructions for Form
    1040-NR (2025), p. 14). Interest is left out when it is bank interest or portfolio interest, and else refuses. Both are the
    rules of :mod:`taxfill_core.compute.nonresident`.
  - Interest from banks abroad counts by the day of each credit, from the first day as a resident on
    (:mod:`taxfill_core.compute.foreign_interest`). What came before is income of nobody the U.S. taxes.
  - The net investment income tax covers the resident part only, with its whole threshold (Instructions for Form 8960
    (2025), Dual-status individual). It refuses where it would be due.
  - Alternative minimum tax is not figured, as in :mod:`taxfill_core.compute.nonresident`: below the income where that
    tax starts, the regular tax is never the smaller one (test_compute_dual_status.py scans it).
* The statement shows Schedule NEC's tax from line 23a to the total tax, as its own arithmetic prints; its other tax lines,
  its payment total and its refund stay blank. So does the question on page 1 about work in the U.S. from 2026 on, which is
  answered on the return.
* The First-Year Choice (Pub. 519 (2025) pp. 10-11) is used only when the person says they make it, and only when
  :func:`taxfill_core.first_year_choice.first_year_choice` finds every condition met.
* No standard deduction: state income tax is the one itemized deduction here, each part of the year's on its own Schedule A.
  From 2026 on an income in the 37% bracket cuts itemized deductions. No text says how two schedules share the cut, so that
  refuses."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import deductions, foreign_interest, investments, nonresident, residence, shared, w2
from taxfill_core.compute.common import Work
from taxfill_core.compute.engine import ANY_BOX, Check, Scope, law, money, source
from taxfill_core.compute.models import ComputedReturn, FactDocument, Note, Outcome, Problem, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.shared import PAYMENTS, boxes, check_words, entered
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.dual_status import BY_PERIOD, NO_STANDARD_DEDUCTION, DualStatusYear, work_dual_status
from taxfill_core.first_year_choice import YEARS as FIRST_YEAR_CHOICE_YEARS
from taxfill_core.first_year_choice import FirstYearChoiceResult, first_year_choice
from taxfill_core.schedule_a import salt_limit

__all__ = ["SCOPE"]

ME = "taxpayer"
R, NR = "f1040", "f1040nr"
WAGES, WITHHELD, STATE = ("nonresident_period_wages", "nonresident_period_withholding", "nonresident_period_state_tax")
# Received before the residency starting date: of boxes 1 and 3 of the Forms 1099-INT; of boxes 1a and 1b of the Forms
# 1099-DIV; and of box 4 of both.
INTEREST, DIVIDENDS, QUALIFIED, WITHHELD_1099 = (
    "nonresident_period_interest", "nonresident_period_dividends", "nonresident_period_qualified_dividends",
    "nonresident_period_other_withholding")
_BOXES_OF = {INTEREST: ("1099-INT", ("1", "3")), DIVIDENDS: ("1099-DIV", ("1a",)), QUALIFIED: ("1099-DIV", ("1b",))}
_ZERO = (Decimal("0.00"),)
# Asked about income of the nonresident part, and about income of the resident part.
_ON_NEC = ("dividends_from_us_companies", "interest_from_bank_deposits", "foreign_status_certified", "treaty_investment_rates")
_ON_1040 = ("interest_adjustments", "dividend_adjustments", "foreign_trust", "earned_over_half_support", "parent_alive")
QUESTIONS = (
    *(Question(name, "money", _ZERO) for name in (WAGES, WITHHELD, STATE, *_BOXES_OF, WITHHELD_1099)),
    Question("first_year_choice_last_year", "yes_no"),
    *(q for q in nonresident.QUESTIONS if q.id in ("first_year_choice", "worked_outside_us", *_ON_NEC)),
)


def _says(facts: ReturnFacts, question: str) -> Any:
    return facts.answers.get(f"{ME}.{question}")


def _w2s(facts: ReturnFacts) -> list:
    return [d for d in facts.documents if d.kind == "W-2"]


def _1099s(facts: ReturnFacts, *kinds: str) -> list[FactDocument]:
    return [d for d in facts.documents if d.kind in (kinds or ("1099-INT", "1099-DIV"))]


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
        shared.ask_for_w2(c)
    shared.check_documents(c, unused=(nonresident.SCHOOL_FORM,))
    shared.check_paystubs(c)
    w2.check_w2s(c, documents, born)
    for d in documents:
        for name, code, amount in w2.box12(d):
            if code in w2.UNCOLLECTED and amount:
                c.refuse("w2_code_not_covered", document_id=d.id, box=name, w2_code=code)
    for question, said in (("marketplace_insurance", c.need("marketplace_insurance")),
                           ("worked_outside_us", nonresident.worked_abroad(c))):
        if said:
            c.refuse("answer_not_covered", question=question, person=ME)
    for item in c.need("other_items") or ():
        if item != nonresident.SCHOOL_COSTS:
            shared.refuse_item(c, item)
    shared.check_state_refund(c)
    shared.check_payments(c)
    shared.check_box14_told(c, documents)
    shared.check_box14_state(c, documents)
    shared.work_authorization(Sheet(facts.year), R, c, (ME,))
    shared.main_home_in_us(c, (ME,))  # offered here, so that a note says when nobody has answered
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
    if any(p.code.startswith("first_year_choice_") for p in c.problems):  # then nothing is divided into two parts of the year
        return
    shared.foreign_accounts(c)
    received = _check_1099s(c)
    split = [c.need(WAGES), c.need(WITHHELD), *([c.need(STATE)] if _state_boxes(facts) else [])]
    if any(money(d, "1") is None or money(d, "2") is None for d in documents) or None in split or not (
            documents and received):
        return
    totals = [_total(facts, "1"), _total(facts, "2"), sum(_state_boxes(facts).values(), Decimal(0))]
    for question, part, total in zip((WAGES, WITHHELD, STATE), split, totals):
        if part > total:
            c.add("missing", "facts_contradict", questions=[question])
    if any(p.code == "facts_contradict" for p in c.problems):
        return
    _check_figures(c, _resident_income(facts))
    if choice is not False and not c.problems:
        try:
            _work(facts)
        except ValueError:  # its text repeats figures, so only the code goes on
            c.refuse("dual_status_not_covered")


def _total(facts: ReturnFacts, name: str) -> Decimal:
    return sum(boxes(_w2s(facts), name).values(), Decimal(0))


def _check_figures(c: Check, resident: Work) -> None:
    facts, documents = c.facts, _w2s(c.facts)
    invested = resident.s.amount(R, "2b") + resident.s.amount(R, "3b")
    agi = calc.irs_round(_total(facts, "1")) + invested
    if invested and calc.niit(invested, agi, facts.filing_status, facts.year).niit:
        c.refuse("dual_status_not_covered")
    if invested > law(facts.year).credits.child_unearned_income["over"]:
        if deductions.child_rule(resident):
            c.refuse("child_unearned_income_tax_not_covered")  # Form 8615, at the parent's rate
        c.take(resident.check.problems, resident.check.offered)
    limit, *_ = salt_limit(law(facts.year).tax.salt_cap, agi, facts.filing_status)
    if sum(_itemized(facts)) > limit:
        c.refuse("state_tax_limit_not_covered")
    bracket = getattr(law(facts.year).tax, "itemized_limitation", None)
    if bracket and sum(_itemized(facts)) and agi > bracket["bracket_starts_over"][facts.filing_status]:
        c.refuse("itemized_deductions_not_covered")
    withheld = [str(amount) for amount in (
        sum(boxes(group, "4").values(), Decimal(0)) for group in w2.by_employer(documents).values())]
    if calc.excess_ss(withheld, facts.year).credit:
        c.refuse("excess_social_security_not_covered")
    shared.check_savers_credit(c, documents, ME, agi)


# ── Forms 1099 ───────────────────────────────────────────────────────────────
def _add(documents: Iterable[FactDocument], *names: str) -> Decimal:
    return sum(boxes(documents, *names).values(), Decimal(0))


def _received(facts: ReturnFacts) -> dict[str, tuple[Decimal, Decimal | None]]:
    """Question: (the year's total on the documents, the part received while a nonresident). The part is None when only
    the person can say it. Qualified dividends and withholding go with their income when that is all in one part."""
    out: dict[str, tuple[Decimal, Decimal | None]] = {}

    def part(question: str, total: Decimal, whole: Decimal | None = None, before: Decimal | None = None) -> None:
        known = whole is not None and before is not None
        if not total or known and not before:
            out[question] = total, Decimal(0)
        elif known and before == whole:
            out[question] = total, total
        else:
            out[question] = total, _says(facts, question)

    for question in (INTEREST, DIVIDENDS):
        kind, names = _BOXES_OF[question]
        part(question, _add(_1099s(facts, kind), *names))
    (interest, i), (dividends, d) = out[INTEREST], out[DIVIDENDS]
    part(QUALIFIED, _add(_1099s(facts, "1099-DIV"), "1b"), dividends, d)
    part(WITHHELD_1099, _add(_1099s(facts), "4"), interest + dividends, None if i is None or d is None else i + d)
    return out


def _check_1099s(c: Check) -> bool:
    """Whether the Forms 1099 are settled: each amount is there, and in one part of the year or the other."""
    facts, before = c.facts, len(c.problems)
    for d in _1099s(facts):
        needed = ("1", "3") if d.kind == "1099-INT" else ("1a",)
        if all(money(d, name) is None for name in needed):
            c.need_box(d, needed[0])
        for name in (*needed, "1b", "4"):
            if (money(d, name) or 0) < 0:
                c.refuse("negative_amount", document_id=d.id, box=name)
        if (money(d, "1b") or 0) > (money(d, "1a") or 0):
            c.add("missing", "facts_contradict", document_id=d.id, boxes=["1a", "1b"])
    if len(c.problems) > before:
        return False
    found = _received(facts)
    for question in (INTEREST, DIVIDENDS):
        if found[question][1] is None:
            c.need(question)
    if len(c.problems) > before:
        return False
    for question in (QUALIFIED, WITHHELD_1099):
        if found[question][1] is None:
            c.need(question)
    if len(c.problems) > before:
        return False
    for question, (total, part) in found.items():
        if part > total:
            c.add("missing", "facts_contradict", questions=[question])
    (dividends, d), (qualified, q) = found[DIVIDENDS], found[QUALIFIED]
    if q > d or qualified - q > dividends - d:
        c.add("missing", "facts_contradict", questions=[DIVIDENDS, QUALIFIED])
    if len(c.problems) > before:
        return False
    earlier = Check(_nonresident_part(facts))
    nonresident.check_investments(earlier)
    c.take(earlier.problems, earlier.offered)
    later = _resident_income(facts)
    c.take(later.check.problems, later.check.offered)
    if "sched_b" in later.s.forms and any(
            0 < found[q][1] < found[q][0] and len(_paying(facts, q)) > 1 for q in (INTEREST, DIVIDENDS)):
        c.refuse("schedule_b_not_covered")  # it lists each payer, and the split is of all of them together
    return len(c.problems) == before


def _paying(facts: ReturnFacts, question: str) -> list[FactDocument]:
    kind, names = _BOXES_OF[question]
    return [d for d in _1099s(facts, kind) if _add([d], *names)]


def _documents_of(facts: ReturnFacts, question: str, amounts: dict[str, Decimal]) -> list[FactDocument]:
    """The documents of one part of the year: as they are when all of the income is in it, else the first of them with the
    part's own ``amounts``. The sources of such a line are set by :func:`_name_the_split`."""
    total, amount = _received(facts)[question][0], next(iter(amounts.values()))
    if not amount:
        return []
    documents = _paying(facts, question)
    return documents if amount == total else [
        documents[0].model_copy(update={"boxes": {name: str(a) for name, a in amounts.items()}})]


def _nonresident_part(facts: ReturnFacts) -> ReturnFacts:
    """The facts for Schedule NEC. Interest is only checked there, so its documents stay whole."""
    found = _received(facts)
    interest = _paying(facts, INTEREST) if found[INTEREST][1] else []
    return facts.model_copy(update={"documents": [
        *interest, *_documents_of(facts, DIVIDENDS, {"1a": found[DIVIDENDS][1]})]})


def _resident_income(facts: ReturnFacts) -> Work:
    """Form 1040 lines 2b to 3b and Schedule B."""
    left = {question: total - part for question, (total, part) in _received(facts).items()}
    w = Work(facts.model_copy(update={"documents": [
        *_documents_of(facts, INTEREST, {"1": left[INTEREST]}),
        *_documents_of(facts, DIVIDENDS, {"1a": left[DIVIDENDS], "1b": left[QUALIFIED]}), *foreign_interest.papers(facts)]}))
    investments.interest_and_dividends(w, _first_day(facts))
    return w


def _first_day(facts: ReturnFacts) -> date | None:
    """The residency starting date. Interest abroad that was credited before it is not taxed (26 CFR 1.871-13(b))."""
    if not _by_choice(facts):
        return facts.residency.starting_date
    try:
        chosen = _elected(facts).residency_starting_date
    except (KeyError, TypeError, ValueError):  # _choice says what is missing
        return None
    return date.fromisoformat(str(chosen)) if chosen else None


def _name_the_split(s: Sheet, facts: ReturnFacts) -> None:
    """A line with a part of a document's income names the documents and the answer that divides them."""
    found = _received(facts)
    for question, form, name, row in ((INTEREST, R, "2b", "interest_1.amount"), (DIVIDENDS, R, "3b", "dividend_1.amount"),
                                      (QUALIFIED, R, "3a", ""), (DIVIDENDS, "sched_nec", None, "")):
        total, part = found[question]
        if not 0 < part < total:
            continue
        if row in s.forms.get("sched_b", {}):  # the line is a copy of the schedule's total
            form, name = "sched_b", row
        names = [name] if name else [n for n in s.forms.get(form, {}) if n.startswith("1a.")]
        kind, read = _BOXES_OF[question]
        inputs = [*(box(*key) for key in boxes(_1099s(facts, kind), *read)), answer(f"{ME}.{question}")]
        for name in names:
            if name in s.forms.get(form, {}):
                also = s.forms[form][name].source.citations
                s.put(form, name, s.amount(form, name), "answer", "period_share", inputs, [*also, BY_PERIOD])


def _choice(c: Check) -> bool | None:
    """Whether the First-Year Choice can be made: None when it is not asked for."""
    if not _by_choice(c.facts):
        return None
    if c.facts.year not in FIRST_YEAR_CHOICE_YEARS:
        c.refuse("first_year_choice_year_not_covered", year=c.facts.year)
        return False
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
    return residence.resident_last_year(facts.residency.result["inputs"], facts.year)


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


def _work(facts: ReturnFacts) -> DualStatusYear:
    documents, settled = _w2s(facts), facts.residency
    wages, withheld = calc.irs_round(_total(facts, "1")), calc.irs_round(_total(facts, "2"))
    before = min(calc.irs_round(_says(facts, WAGES)), wages), min(calc.irs_round(_says(facts, WITHHELD)), withheld)
    subject = (money(d, "5") if money(d, "5") is not None else money(d, "1") for d in documents)  # a typed 0 is a student's
    medicare = calc.irs_round(sum((a or Decimal(0) for a in subject), Decimal(0)))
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
    return work_dual_status(
        facts.year, "arrival", filing_status=facts.filing_status,
        wages=[{"label": "Forms W-2", "box1": wages, "box2": withheld, "medicare_wages": medicare,
                "nonresident_period": {"wages": before[0], "withholding": before[1]},
                "resident_period": {"wages": wages - before[0], "withholding": withheld - before[1]}}],
        itemized_deductions={"nonresident_period": first, "resident_period": second},
        estimated_payments=calc.irs_round(sum(
            (_says(facts, q) or Decimal(0) for q in ("estimated_tax_paid", "overpayment_applied")), Decimal(0))), **basis)


def _compute(facts: ReturnFacts) -> ComputedReturn:
    done, resident, documents = _work(facts), _resident_income(facts), _w2s(facts)
    s, state, found = resident.s, _state_boxes(facts), _received(facts)
    entries: dict[str, dict[str, str]] = {}
    notes = [Note(code="dual_status_paper_only"), *shared.no_state_tax_notes(documents), *resident.notes]

    # the return: the whole year
    shared.work_authorization(s, R, Check(facts), (ME,))
    if shared.main_home_in_us(Check(facts), (ME,)):
        s.tick(R, "main_home_in_us")
    s.add_boxes(R, "1a", boxes(documents, "1"))
    s.forms[R]["1a"].source.citations.append(source(facts.year, "wages"))
    for name in ("1z", "9", "11a", "11b"):
        s.derive(R, name)
    # Steps to the earned income credit: with an income below its limit the next stop is "Were you or your spouse a nonresident
    # alien for any part of 2025?", and there: "Otherwise, stop; you can't take the EIC. Check the box on line 27c." (Instructions
    # for Form 1040 (2025), Step 1, questions 1 and 4, p. 40, and Nonresident aliens, p. 44; the draft for 2026 says the same.)
    if shared.eic_income_below_limit(facts.year, s.amount(R, "11b"), 0):
        s.tick(R, "27c")
    if state:
        _schedules_a(resident, facts, done)
    _deductions(s, R)
    s.derive(R, "15")
    deductions.income_tax(resident, investments.Sales(None, 0))
    s.derive(R, "22")
    nonresident.schedule_nec(s, _nonresident_part(facts), entries, notes)
    if s.amount(NR, "23a"):
        s.put("sched_2", "nec", s.amount("sched_nec", "15"), "calculation", "copy", [line("sched_nec", "15")], [s.face("sched_2", "nec")])
        for name in ("other_additional", "21"):
            s.derive("sched_2", name)
        s.copy(R, "23", "sched_2", "21")
    investments.form_8960(s, facts.filing_status, facts.year)  # with no tax on it: a year with one is refused
    s.derive(R, "total_tax")
    s.add_boxes(R, "25a", boxes(documents, "2"))
    withheld, before = found[WITHHELD_1099]
    if withheld:
        s.add_boxes(R, "25b", {key: a for key, a in boxes(_1099s(facts), "4").items() if a})
    s.derive(R, "25d")
    entered(s, facts, R, "26", ("estimated_tax_paid", "overpayment_applied"))
    for name in ("33", "34", "37"):
        s.derive(R, name)
    if s.amount(R, "34"):
        s.derive(R, "35a")

    # the statement: the part of the year as a nonresident
    period = done.nonresident
    for name, amount, question in (("1a", period.taxable_wages, WAGES), ("deduction", period.itemized_deductions, STATE),
                                   ("25a", period.withholding, WITHHELD)):
        if amount or name == "1a":
            s.put(NR, name, amount, "answer", "period_share", [answer(f"{ME}.{question}")], [BY_PERIOD])
    if calc.irs_round(before):
        read = [box(*key) for key in boxes(_1099s(facts), "4")]
        s.put(NR, "25b", calc.irs_round(before), "answer", "period_share",
              [*read, *(answer(f"{ME}.{q}") for q in (INTEREST, DIVIDENDS, WITHHELD_1099) if _says(facts, q) is not None)],
              [BY_PERIOD])
    for name in ("1z", "9", "11a", "11b"):
        s.derive(NR, name)
    _deductions(s, NR)
    s.derive(NR, "15")
    if s.amount(NR, "23a"):
        for name in ("23d", "total_tax", "tax_with_land_sale"):
            if s.prints(NR, name):
                s.derive(NR, name)
    if period.withholding or s.amount(NR, "25b"):
        s.derive(NR, "25d")
    _name_the_split(s, facts)

    for form, values in ((R, done.return_values), (NR, done.statement_values)):
        amounts = {}
        for name, value in values.items():
            if value is True:
                s.tick(form, name)
            elif isinstance(value, str):
                entries.setdefault(form, {})[name] = value
            else:
                amounts[name] = value
        s.forms[form] = {name: line_ for name, line_ in s.forms[form].items()
                         if line_.amount or name not in ("34", "37")}
        # With other income that working, which takes wages only, still settles these.
        settled = {"1a", "1z", s.number(NR, "deduction"), "12e", "25a"} if _1099s(facts) or foreign_interest.papers(facts) else {*amounts, *s.forms[form]}
        if {name: line_.amount for name, line_ in s.forms[form].items() if line_.amount and name in settled} != {
                name: amount for name, amount in amounts.items() if name in settled}:
            raise ValueError(f"{form}: the lines differ from work_dual_status's")
    s.finish(statement=NR)

    if s.amount(NR, "25d"):  # "Stmt" and the amount, to the right of line 25d
        notes.append(Note(code="dual_status_statement_withholding", params={"amount": s.amount(NR, "25d")}))
    if found[INTEREST][1]:
        notes.append(Note(code="interest_not_taxed"))
    if found[DIVIDENDS][1]:
        notes.append(Note(code="payer_form_fits_now"))  # the year ends as a resident, who gives Form W-9
        if _says(facts, "treaty_investment_rates") == "do_not_claim":
            notes.append(Note(code="treaty_rates_not_claimed"))
    notes += [*nonresident.school_notes(facts), *shared.item_notes(facts)]
    if _by_choice(facts):
        notes.append(Note(code="first_year_choice_statement_needed"))
    refund, owed = s.amount(R, "34"), s.amount(R, "37")
    outcome = Outcome(kind="refund" if refund else "owed" if owed else "even", amount=refund or owed)
    notes += shared.underpayment_notes(s, R, outcome)
    records = ((facts.residency.result or {}).get("exempt_years") or {}).get("records") or ()
    if any(r["year"] == facts.year and r["exempt"] for r in records):
        notes.append(Note(code="form_8843_goes_with_it"))
    offered = nonresident.offer(facts)
    if offered is not None:
        notes.append(Note(code="treaty_not_checked" if offered == "unread" else "treaty_exemption_not_claimed"))
    return ComputedReturn(
        year=facts.year, form="1040", filing_status=facts.filing_status, scope_id=SCOPE.id, forms=s.forms, boxes=s.boxes,
        entries=entries, not_due=s.not_due, notes=notes, outcome=outcome)


def _deductions(s: Sheet, form: str) -> None:
    """Line 14. With nothing above it, it is 0 by a rule and no sum: such a year has no standard deduction."""
    if not s.derive(form, "14"):
        s.put(form, "14", 0, "law", "no_standard_deduction", (), [NO_STANDARD_DEDUCTION])


def _schedules_a(resident: Work, facts: ReturnFacts, done: DualStatusYear) -> None:
    """State tax of each part on that part's own Schedule A, and both on Form 1040 line 12e. Schedule A (Form 1040) prints
    that its total goes there; in a dual-status year the deduction of the statement is added to it."""
    s, (first, second) = resident.s, _itemized(facts)
    read = [*(box(*key) for key in _state_boxes(facts)), answer(f"{ME}.{STATE}")]
    if second:
        s.put("sched_a", "5a", second, "answer", "period_share", read, [s.face("sched_a", "5a"), BY_PERIOD])
        s.derive("sched_a", "5d")
        s.put("sched_a", "5e", second, "law", "smaller_of", [line("sched_a", "5d"), line(R, "11b")], [s.face("sched_a", "5e")])  # _check_figures
        s.derive("sched_a", "7")
        if s.prints("sched_a", "18.not_limited"):  # from 2026 on the total has a question before it: ``_check_figures``
            s.put("sched_a", "total", second, "calculation", "copy", [line("sched_a", "7")])
            deductions.itemized_limit_box(resident)
        else:
            s.derive("sched_a", "total")
    if first:
        s.put("sched_a_nr", "1a", first, "answer", "period_share", read, [s.face("sched_a_nr", "1a"), BY_PERIOD])
        nonresident.state_tax_within_limit(s, facts.filing_status, done.nonresident.taxable_wages)
        nonresident.total_itemized(s, facts.filing_status, done.nonresident.taxable_wages)
    s.put(R, "12e", first + second, "calculation", "add",
          [*([line("sched_a", "total")] if second else []), *([line("sched_a_nr", "total")] if first else [])], [NO_STANDARD_DEDUCTION])


SCOPE = Scope(
    id="dual_status_wages", order=40, matches=_matches, check=_check, compute=_compute,
    documents={
        # 1099-INT box 2 and the other boxes of a 1099-DIV refuse.
        "W-2": w2.BOXES, "1099-INT": frozenset({"payer_name", "1", "3", "4"}),
        "1099-DIV": frozenset({"payer_name", "1a", "1b", "4"}), "1095-B": ANY_BOX, "1095-C": ANY_BOX, "paystub": ANY_BOX,
        nonresident.SCHOOL_FORM: ANY_BOX, **foreign_interest.DOCUMENTS,
    },
    answers=frozenset({
        "any_job", "any_w2", "birth_date", "blind", "claimed_as_dependent", "other_items", "marketplace_insurance", "foreign_accounts",
        "itemized_refund_year", "itemizable_items", "itemized_amounts", *PAYMENTS, *PAYMENTS.values(), "w2_box14", "full_time_student",
        "citizen_or_work_authorized", "citizen_or_qualified_alien", "main_home_in_us",
        "treaty_exemption", "treaty_standard_deduction", *_ON_1040, *(q.id for q in QUESTIONS),
        # Left from a treaty claim that was taken back (a claim that stands refuses). They change nothing here: no pay is
        # exempt, and there is no standard deduction for a spouse's itemizing to take away.
        nonresident.STUDENT_WAGES, nonresident.ON_W2, "spouse_itemizes", *nonresident.SCHOOL_ANSWERS,
    }) | foreign_interest.ANSWERS,
    questions=QUESTIONS,
)
