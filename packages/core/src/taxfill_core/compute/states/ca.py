"""California Form 540 (2025) of a full-year resident with wages, interest and dividends, with Schedule CA (540) where the
state's income is not the federal one. The figures are those of the 2025 booklet: knowledge/states/ca and state_returns."""
from __future__ import annotations

import functools
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from taxfill_core.amounts import whole_dollars
from taxfill_core.compute.models import ComputedReturn, Note, OutOfScope, Outcome, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.shared import born_65
from taxfill_core.compute.sheet import answer, line
from taxfill_core.compute.states.base import COMMON, ComputedState, Row, StateReturn, StateSheet, Work, refs, schedule_tax, table_tax
from taxfill_core.datadir import knowledge_dir, read_yaml

__all__ = ["QUESTIONS", "brackets", "return_of", "tax"]

F, CA, FED = "form540", "sched_ca_540", "f1040"
ITEMS = ("registered_partner", "other_state_tax", "excluded_pay", "stock_options", "health_savings", "other_state_bonds",
         "withheld_on_1099", "moving_expenses", "other_differences")
QUESTIONS: tuple[Question, ...] = (
    *COMMON,
    Question("health_coverage", "yes_no"),
    Question("renter", "yes_no"),
    Question("state_items", "items", ([],), ITEMS),
)
_BOX = {"single": "single", "married_filing_jointly": "mfj", "head_of_household": "hoh", "qualifying_surviving_spouse": "qss"}
_CENT = Decimal("0.01")


@functools.lru_cache(maxsize=2)
def _law(year: int) -> dict[str, Any]:
    return read_yaml(knowledge_dir() / "states" / "ca" / f"{year}.yaml")["tax"]


def _as(status: str) -> str:
    """The booklet has one column for a couple and a surviving spouse."""
    return "married_filing_jointly" if status == "qualifying_surviving_spouse" else status


@functools.lru_cache(maxsize=8)
def brackets(status: str, year: int = 2025) -> tuple[Row, ...]:
    """Schedule X, Y or Z: each bracket with the tax up to it, in cents as printed."""
    rows, base = [], Decimal(0)
    for row in _law(year)["brackets"][_as(status)]:
        rate = Decimal(str(row["rate"]))
        rows.append((row["over"], base, rate))
        if row["but_not_over"] is not None:
            base += ((row["but_not_over"] - row["over"]) * rate).quantize(_CENT, ROUND_HALF_UP)
    return tuple(rows)


def tax(income: int, status: str, year: int = 2025, *, table_up_to: int = 100000) -> int:
    """Line 31. The table's first row is 1 to 50, then come 100 at a time: 51 to 150 goes by 100."""
    if income > table_up_to:
        return whole_dollars(schedule_tax(brackets(status, year), income))
    if income <= 50:
        return 0
    low = 50 + (income - 51) // 100 * 100
    return table_tax(brackets(status, year), Decimal(low), Decimal(min(low + 100, table_up_to)))


def return_of(facts: ReturnFacts, federal: ComputedReturn, said: Mapping[str, Any]) -> StateReturn:
    w = Work("CA", facts, federal, said, QUESTIONS)
    w.check_federal()
    w.check_w2s()
    if w.claimed and w.status != "single":
        w.refuse("state_claimed_not_covered")
    w.both_here()
    fund = w.fund_interest() or Decimal(0)
    us = w.us_interest()
    less = whole_dollars(sum(us.values(), fund))
    agi = w.line("11a") - less
    rent = w.law["renters_credit"].get(w.status)
    renter = w.ask("renter") if rent and agi <= rent["limit"] else False
    if w.ask("health_coverage") is False:
        w.refuse("state_health_penalty_not_covered")
    use_tax, paid = w.ask("use_tax"), w.ask("paid_ahead")
    w.checklist()
    out = StateReturn(state="CA", form=F, questions=w.questions, problems=w.problems)
    if w.problems:
        return out

    s = StateSheet(w.year, "CA", federal)
    law, credits = _law(w.year), _law(w.year)["exemption_credits"]
    s.tick(F, f"filing_status.{_BOX[w.status]}")
    if w.claimed:
        s.tick(F, "6")
    old = [p for p in w.people if born_65(w.year, w.says("birth_date", p))]
    counts = {
        "7": 0 if w.claimed else 2 if w.status in ("married_filing_jointly", "qualifying_surviving_spouse") else 1,
        "8": 0 if w.claimed else sum(bool(w.says("blind", p)) for p in w.people),
        "9": 0 if w.claimed else len(old),
        "10": len(w.dependents),
    }
    kinds = {"7": "personal", "8": "blind", "9": "senior", "10": "dependent"}
    exemptions, cited = {}, w.cite("exemptions")
    asked = {"7": [], "8": [answer(f"{p}.blind") for p in w.people], "9": [answer(f"{p}.birth_date") for p in w.people], "10": []}
    for name, count in counts.items():
        if count or name == "7":
            s.write(F, f"{name}.count", str(count))
        exemptions[name] = count * credits["credits"][kinds[name]]["amount"]
        if exemptions[name]:
            s.put(F, name, exemptions[name], "law", "fixed_amount", asked[name], cited)
    s.derive(F, "11")

    s.add_boxes(F, "12", w.boxes("16"))
    s.put(F, "13", w.line("11a"), "calculation", "from_federal", [line(FED, "11a")], [s.face(F, "13")])
    if less:
        _schedule_ca(w, s, us, fund, less)
        s.copy(F, "14", CA, "C27_B")
    s.derive(F, "15")
    s.derive(F, "17")
    deduction = law["standard_deduction"][_as(w.status)]
    inputs = []
    if w.claimed:
        more, least = w.law["claimed_deduction"]["earned_more"], w.law["claimed_deduction"]["least"]
        deduction = min(deduction, max(w.line("1z") + more, least))
        inputs = [answer("taxpayer.claimed_as_dependent"), line(FED, "1z")]
    s.put(F, "18", deduction, "law", "standard_deduction", inputs, w.cite("deduction"))
    taxable = s.derive(F, "19")

    by_table = taxable <= w.law["table_up_to"]
    s.tick(F, "31.tax_table" if by_table else "31.tax_rate_schedule")
    s.put(F, "31", tax(taxable, w.status, w.year, table_up_to=w.law["table_up_to"]), "law", "tax_table" if by_table else "tax_schedule",
          [line(F, "19")], w.cite("tax_table" if by_table else "tax_schedule"))
    _exemption_credits(w, s, credits["agi_limitation"], counts, exemptions)
    s.derive(F, "33")
    s.derive(F, "35")
    if renter:
        s.put(F, "46", rent["credit"], "law", "fixed_amount", [line(F, "17"), w.ref("renter")], w.cite("renters"))
        s.derive(F, "47")
    s.derive(F, "48")
    if taxable > w.law["surtax"]["over"]:
        s.put(F, "62", whole_dollars((taxable - w.law["surtax"]["over"]) * Decimal(w.law["surtax"]["rate"])), "law", "surtax",
              [line(F, "19")], w.cite("surtax"))
    total = s.derive(F, "64")

    if withheld := w.boxes("17"):
        s.add_boxes(F, "71", withheld, w.cite("withheld"))
    if whole_dollars(paid):
        s.put(F, "72", whole_dollars(paid), "answer", "entered", [w.ref("paid_ahead")], w.cite("withheld"))
    s.derive(F, "78")
    s.put(F, "91", whole_dollars(use_tax), "answer", "entered", [w.ref("use_tax")], w.cite("use_tax"))
    if not whole_dollars(use_tax):
        s.tick(F, "91.no_use_tax_owed")
    s.tick(F, "92.full_year_health_coverage")
    for name in ("93", "94", "95"):
        if s.derive(F, name) == 0 and name == "94":
            del s.forms[F]["94"]
    owed = 0
    if s.amount(F, "95") > total:
        s.derive(F, "97")
        s.derive(F, "99")
        s.derive(F, "115")
    else:
        if total > s.amount(F, "95"):
            s.derive(F, "100")
        owing = [n for n in ("94", "100") if s.amount(F, n)]
        if owed := sum(s.amount(F, n) for n in owing):
            s.put(F, "111", owed, "calculation", "add" if len(owing) > 1 else "copy", [line(F, n) for n in owing], [s.face(F, "111")])
            s.put(F, "114", owed, "calculation", "copy", [line(F, "111")], [s.face(F, "114")])
    back = s.amount(F, "115")
    outcome = Outcome(kind="refund", amount=back) if back else Outcome(kind="owed", amount=owed) if owed else Outcome(kind="even", amount=0)
    try:
        s.finish()
    except OutOfScope as exc:
        return out.model_copy(update={"problems": exc.problems})

    earned = w.line("1z")
    left = ["earned_income"] if 0 < earned < w.law["earned_income_credit_below"] and not w.claimed else []
    if w.dependents and s.amount(F, "13") <= 100000:
        left.append("child_care")
    if left:
        w.notes.append(Note(code="state_credits_left_out", params={"credits": left}))
    w.outcome_note(outcome)
    del s.forms[FED]
    return out.model_copy(update={"computed": ComputedState(
        forms={k: s.forms[k] for k in (F, CA) if k in s.forms}, boxes=s.boxes, entries=s.entries, outcome=outcome, notes=w.notes)})


def _schedule_ca(w: Work, s: StateSheet, us: dict[tuple[str, str], Decimal], fund: Decimal, less: int) -> None:
    """Part I: column A as on the federal return, column B what California does not tax. FTB Pub. 1001 puts a fund's part
    on line 2 as well."""
    for theirs, mine in (("1a", "1a_A"), ("2b", "2b_A"), ("3b", "3b_A")):
        if w.line(theirs):
            s.put(CA, mine, w.line(theirs), "calculation", "from_federal", [line(FED, theirs)])
    if w.line("1a"):
        s.derive(CA, "1z_A")
    s.put(CA, "2b_B", less, "document" if us else "answer", "us_interest",
          [*refs(us), *([w.ref("us_dividends")] if fund else [])], w.cite("us_interest"))
    for name in ("B10_A", "B10_B", "C27_A", "C27_B"):
        s.derive(CA, name)


def _exemption_credits(w: Work, s: StateSheet, limits: dict, counts: dict[str, int], amounts: dict[str, int]) -> None:
    """Line 32: line 11, less 6 for each 2,500 above the limit and each exemption (the AGI Limitation Worksheet, p. 14)."""
    over = s.amount(F, "13") - limits["threshold"][_as(w.status)]
    if over <= 0:
        s.put(F, "32", s.amount(F, "11"), "calculation", "copy", [line(F, "11")], w.cite("exemptions"))
        return
    each = -(-over // limits["step"][_as(w.status)]) * limits["reduction_per_step"]
    own = max(0, sum(amounts[n] for n in "789") - each * sum(counts[n] for n in "789"))
    children = max(0, amounts["10"] - each * counts["10"])
    s.put(F, "32", own + children, "law", "credit_phaseout", [line(F, "11"), line(F, "13")], w.cite("exemptions"))
