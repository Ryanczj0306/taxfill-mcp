"""New York Form IT-201 (2025) of a full-year resident with wages, interest and dividends, with the resident taxes of New York
City and Yonkers. The figures are those of the 2025 instructions: knowledge/state_returns/ny_2025.yaml."""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from taxfill_core.amounts import whole_dollars
from taxfill_core.compute.engine import money
from taxfill_core.compute.models import ComputedReturn, Note, OutOfScope, Outcome, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.sheet import answer, line
from taxfill_core.compute.states.base import (
    COMMON,
    ComputedState,
    Row,
    StateReturn,
    StateSheet,
    Work,
    by_steps,
    figures,
    refs,
    schedule_tax,
    table_tax,
)

__all__ = ["QUESTIONS", "city_tax", "return_of", "state_tax"]

F, FED = "it201", "f1040"
ITEMS = ("other_state_tax", "irc125", "college_withdrawal", "other_state_bonds", "excluded_pay", "withheld_on_1099",
         "moving_expenses", "other_differences")
QUESTIONS: tuple[Question, ...] = (
    *COMMON,
    Question("city", "choice", (), ("nyc", "yonkers", "neither", "changed")),
    Question("yonkers_work", "yes_no"),
    Question("retirement_414h", "money"),
    Question("college_savings", "money"),
    Question("state_items", "items", ([],), ITEMS),
)
_BOX = {"single": "single", "married_filing_jointly": "mfj", "head_of_household": "hoh", "qualifying_surviving_spouse": "qss"}
# Box 20 as employers print it.
_LOCALITIES = {"NYC": "nyc", "NY CITY": "nyc", "NEW YORK CITY": "nyc", "NEW YORK": "nyc", "NYC RESIDENT": "nyc", "NYCRES": "nyc", "CITY NYC": "nyc",
               "YONKERS": "yonkers", "YONKERS CITY": "yonkers", "CITY OF YONKERS": "yonkers", "YON": "yonkers", "YONKERS RES": "yonkers",
               "YONKERS NONRES": "yonkers"}

_PUBLIC = re.compile(r"414 ?\(?H", re.IGNORECASE)  # box 14: a contribution to a public retirement plan, line 21


def _rows(rows: list, exceptions: Mapping[int, str] | None = None) -> tuple[Row, ...]:
    return tuple((over, Decimal((exceptions or {}).get(over, base)), Decimal(rate)) for over, base, rate in rows)


def _table(rows: tuple[Row, ...], income: int, first: int) -> int:
    """The printed tables: from 0, ``first``, 25 and 50, then 50 at a time, "at least ... but less than"."""
    low, high = (0, first) if income < first else (first, 25) if income < 25 else (25, 50) if income < 50 else (income // 50 * 50, income // 50 * 50 + 50)
    return table_tax(rows, Decimal(low), Decimal(high))


def _part(amount: int, whole: int) -> Decimal:
    """"Divide ... and round the result to the fourth decimal place"."""
    return (Decimal(min(amount, whole)) / whole).quantize(Decimal("0.0001"), ROUND_HALF_UP)


def state_tax(taxable: int, income: int, status: str, year: int = 2025) -> tuple[int, str]:
    """Line 39 and how it was found. ``income`` is line 33: above 107,650 the worksheets take the lower brackets back."""
    law = figures("NY", year)
    rows = _rows(law["state_schedule"][status])
    scheduled = whole_dollars(schedule_tax(rows, taxable))
    if income <= law["worksheets_over"]:
        if taxable < law["table_below"]:
            return _table(_rows(law["state_schedule"][status], law["state_table_exceptions"].get(status)), taxable, 13), "tax_table"
        return scheduled, "tax_schedule"
    sheets = law["state_worksheets"]
    spread, highest = sheets["spread"], sheets["highest"]
    if income > highest["over"]:
        return whole_dollars(taxable * Decimal(highest["rate"])), "tax_worksheet"
    flat = sheets[status]["flat"]
    if taxable <= flat["up_to"]:
        whole = whole_dollars(taxable * Decimal(flat["rate"]))
        over = income - law["worksheets_over"]
        return whole if over >= spread else scheduled + whole_dollars((whole - scheduled) * _part(over, spread)), "tax_worksheet"
    over, base, more = [step for step in sheets[status]["steps"] if taxable > step[0]][-1]
    return scheduled + base + whole_dollars(more * _part(income - over, spread)), "tax_worksheet"


def city_tax(taxable: int, status: str, year: int = 2025) -> tuple[int, str]:
    """Line 47a."""
    law = figures("NY", year)
    rows = _rows(law["city_schedule"][status])
    if taxable < law["table_below"]:
        return _table(rows, taxable, 18), "tax_table"
    return whole_dollars(schedule_tax(rows, taxable)), "tax_schedule"


class _NewYork(Work):
    def household_credit(self, alone: str, family: str) -> int:
        """Tables 1, 2, 4 and 5: by the federal income, and for a family by "the number of ... dependents plus one for you
        and one for your spouse" on a joint return."""
        if self.claimed:
            return 0
        income = self.line("11a")
        if self.status == "single":
            return (by_steps(self.law[alone], income) or (0,))[0]
        first, each = by_steps(self.law[family], income) or (0, 0)
        return first + each * (len(self.people) + len(self.dependents) - 1)

    def local_tax(self) -> dict[str, dict[tuple[str, str], Decimal]]:
        """Box 19 of each Form W-2, by the city in box 20."""
        out: dict[str, dict[tuple[str, str], Decimal]] = {"nyc": {}, "yonkers": {}}
        for d in self.w2s:
            if amount := money(d, "19"):
                name = " ".join(str(d.boxes.get("20") or "").upper().replace(".", "").split())
                if city := _LOCALITIES.get(name):
                    out[city][d.id, "19"] = amount
                else:
                    self.refuse("state_local_tax_unclear", "missing", document_id=d.id)
        return out


def return_of(facts: ReturnFacts, federal: ComputedReturn, said: Mapping[str, Any]) -> StateReturn:
    w = _NewYork("NY", facts, federal, said, QUESTIONS)
    law = w.law
    w.check_federal()
    w.check_w2s()
    if w.claimed and w.status != "single":
        w.refuse("state_claimed_not_covered")
    w.both_here()
    city = w.ask("city")
    if city == "changed":
        w.refuse("state_city_changed")
    if city in ("nyc", "neither") and w.ask("yonkers_work"):
        w.refuse("state_yonkers_work_not_covered")  # Form Y-203
    fund = w.fund_interest() or Decimal(0)
    public = (w.ask("retirement_414h") if w.w2s else None) or Decimal(0)
    if w.said.get("retirement_414h") is not None and not public:
        for d in w.w2s:
            if any(_PUBLIC.search(str(v)) for k, v in d.boxes.items() if k.startswith("14")):
                w.refuse("state_414h_on_w2", "missing", document_id=d.id)
    saved = w.ask("college_savings")
    use_tax, paid = w.ask("use_tax"), w.ask("paid_ahead")
    w.checklist()
    local = w.local_tax()
    out = StateReturn(state="NY", form=F, questions=w.questions, problems=w.problems)
    if w.problems:
        return out

    s = StateSheet(w.year, "NY", federal)
    s.tick(F, f"A_filing_status::{_BOX[w.status]}")
    s.tick(F, "B_itemized_federal::no")
    s.tick(F, f"C_can_be_claimed_dependent::{'yes' if w.claimed else 'no'}")
    if isinstance(abroad := w.says("foreign_accounts"), bool):
        s.tick(F, f"D1_foreign_account::{'yes' if abroad else 'no'}")
    if city == "yonkers":
        s.tick(F, "D2_1_maintain_quarters_yonkers::yes")
        s.write(F, "D2_2_months_you_in_yonkers", "12")
        if w.joint:
            s.write(F, "D2_3_months_spouse_in_yonkers", "12")
    else:
        s.tick(F, "D_work_in_yonkers::no")
    if city == "nyc":
        s.write(F, "F_1_months_you_in_nyc", "12")
        if w.joint:
            s.write(F, "F_2_months_spouse_in_nyc", "12")

    # income
    for name, theirs in (("1", "1z"), ("2", "2b"), ("3", "3b")):
        if w.line(theirs):
            s.put(F, name, w.line(theirs), "calculation", "from_federal", [line(FED, theirs)])
    s.derive(F, "17")
    s.put(F, "19", w.line("11a"), "calculation", "from_federal", [line(FED, "11a")])
    if whole_dollars(public):
        s.put(F, "21", whole_dollars(public), "answer", "entered", [w.ref("retirement_414h")], w.cite("additions"))
    s.derive(F, "24")
    us = w.us_interest()
    if less := whole_dollars(sum(us.values(), fund)):
        s.put(F, "28", less, "document" if us else "answer", "us_interest", [*refs(us), *([w.ref("us_dividends")] if fund else [])],
              w.cite("us_interest"))
    most = law["plan_529_limit"][w.status]
    if into := min(whole_dollars(saved), most):
        s.put(F, "30", into, "answer", "smaller_of" if whole_dollars(saved) > most else "entered", [w.ref("college_savings")],
              w.cite("plan_529"))
    s.derive(F, "32")
    income = s.put(F, "33", s.amount(F, "24") - s.amount(F, "32"), "calculation", "subtract", [line(F, "24"), line(F, "32")], [s.face(F, "33")])
    s.tick(F, "34_deduction::standard")
    s.put(F, "34", law["standard_deduction"]["single_claimed" if w.claimed else w.status], "law", "standard_deduction",
          [answer("taxpayer.claimed_as_dependent")] if w.claimed else [], w.cite("deduction"))
    left = s.put(F, "35", max(0, income - s.amount(F, "34")), "calculation", "subtract_not_below_zero", [line(F, "33"), line(F, "34")],
                 [s.face(F, "35")])
    if w.dependents:
        s.put(F, "36", len(w.dependents) * law["dependent_exemption"], "law", "fixed_amount", [], w.cite("dependents"))
    # "If line 36 is more than line 35, leave line 37 blank", and 38 with it: no taxable income.
    if (taxable := left - s.amount(F, "36")) >= 0:
        s.put(F, "37", taxable, "calculation", "subtract", [line(F, "35"), line(F, "36")], [s.face(F, "37")])
        s.put(F, "38", taxable, "calculation", "copy", [line(F, "37")], [s.face(F, "38")])
    taxable = max(0, taxable)

    # New York State
    amount, how = state_tax(taxable, income, w.status, w.year)
    s.put(F, "39", amount, "law", how, [line(F, "38"), *([line(F, "33")] if how == "tax_worksheet" else [])], w.cite(how))
    if credit := w.household_credit("household_single", "household_family"):
        s.put(F, "40", credit, "law", "household_credit", [line(FED, "11a")], w.cite("household"))
    s.derive(F, "43")
    s.put(F, "44", max(0, amount - s.amount(F, "43")), "calculation", "subtract_not_below_zero", [line(F, "39"), line(F, "43")],
          [s.face(F, "44")])
    state = s.derive(F, "46")

    # New York City and Yonkers
    if city == "nyc":
        s.put(F, "47", taxable, "calculation", "copy", [line(F, "38")], [s.face(F, "47")])
        amount, how = city_tax(taxable, w.status, w.year)
        s.put(F, "47a", amount, "law", how, [line(F, "47")], w.cite("city_table" if how == "tax_table" else "city_schedule"))
        if credit := w.household_credit("city_household_single", "city_household_family"):
            s.put(F, "48", credit, "law", "household_credit", [line(FED, "11a")], w.cite("city_household"))
        s.put(F, "49", max(0, amount - s.amount(F, "48")), "calculation", "subtract_not_below_zero", [line(F, "47a"), line(F, "48")],
              [s.face(F, "49")])
        s.derive(F, "52")
        s.put(F, "54", s.amount(F, "52"), "calculation", "copy", [line(F, "52")], [s.face(F, "54")])
    elif city == "yonkers":
        s.put(F, "55", whole_dollars(state * Decimal(law["yonkers_rate"])), "law", "city_surcharge", [line(F, "46")], w.cite("yonkers"))
    s.derive(F, "58")
    s.put(F, "59", whole_dollars(use_tax), "answer", "entered", [w.ref("use_tax")], w.cite("use_tax"))
    total = s.derive(F, "61")
    s.put(F, "62", total, "calculation", "copy", [line(F, "61")], [s.face(F, "62")])

    # payments and refundable credits
    if city == "nyc" and not w.claimed:
        if w.line("11a") <= law["school_fixed"]["limit"]:
            s.put(F, "69", law["school_fixed"][w.status], "law", "fixed_amount", [line(FED, "11a")], w.cite("school_fixed"))
        rate = law["school_rate"]
        over, base = rate[w.status]
        credit = whole_dollars(taxable * Decimal(rate["low"]) if taxable <= over else base + (taxable - over) * Decimal(rate["high"]))
        if w.line("11a") <= rate["limit"] and credit:
            s.put(F, "69a", credit, "law", "school_credit", [line(F, "47")], w.cite("school_rate"))
    for name, found in (("72", w.boxes("17")), ("73", local["nyc"]), ("74", local["yonkers"])):
        if found:
            s.add_boxes(F, name, found, w.cite("withheld"))
    if whole_dollars(paid):
        s.put(F, "75", whole_dollars(paid), "answer", "entered", [w.ref("paid_ahead")], w.cite("withheld"))
    paid_lines = [n for n in ("69", "69a", "72", "73", "74", "75") if s.amount(F, n)]
    payments = s.put(F, "76", sum(s.amount(F, n) for n in paid_lines), "calculation", "add" if len(paid_lines) > 1 else "copy",
                     [line(F, n) for n in paid_lines], [s.face(F, "76")])
    outcome = Outcome(kind="even", amount=0)
    if payments > total:
        s.put(F, "77", payments - total, "calculation", "subtract", [line(F, "76"), line(F, "62")], [s.face(F, "77")])
        for name, source in (("78", "77"), ("78b", "78")):
            s.put(F, name, payments - total, "calculation", "copy", [line(F, source)], [s.face(F, name)])
        outcome = Outcome(kind="refund", amount=payments - total)
    elif total > payments:
        s.put(F, "80", total - payments, "calculation", "subtract", [line(F, "62"), line(F, "76")], [s.face(F, "80")])
        outcome = Outcome(kind="owed", amount=total - payments)
    try:
        s.finish()
    except OutOfScope as exc:
        return out.model_copy(update={"problems": exc.problems})

    for document in dict.fromkeys(d for name, taxes in local.items() if name != city for d, _ in taxes):
        w.notes.append(Note(code="state_local_tax_elsewhere", params={"document_id": document}))
    if credits := _left_out(w, city):
        w.notes.append(Note(code="state_credits_left_out", params={"credits": credits}))
    w.notes.append(Note(code="state_it2_needed"))
    # Items D2(1) and E ask about a second home in the other cities, which is not asked here.
    w.notes.append(Note(code="state_quarters_by_hand", params={"items": [i for i, own in (("D2", "yonkers"), ("E", "nyc")) if city != own]}))
    w.outcome_note(outcome)
    del s.forms[FED]
    return out.model_copy(update={"computed": ComputedState(
        forms={F: s.forms[F]}, boxes=s.boxes, entries=s.entries, outcome=outcome, notes=w.notes)})


def _left_out(w: Work, city: str) -> list[str]:
    """The credits with a form of their own that this person may have. Each can only lower the tax or raise the refund."""
    income, law = w.line("11a"), w.law
    out = []
    if w.line("27a"):
        out.append("earned_income")
    young = [d for d in w.dependents if d.born is None or d.born > date(w.year - law["child_credit_under"], 12, 31)]
    if young:
        out += ["child", "child_care"]
    if any(d.kind == "1098-T" for d in w.facts.documents):
        out.append("tuition")
    if income <= law["real_property_credit_income"] and not w.claimed:
        out.append("real_property")
    if city == "nyc" and w.dependents:
        limits = law["elimination_credit"]["joint" if w.status in ("married_filing_jointly", "qualifying_surviving_spouse") else "other"]
        if income <= limits[min(len(w.dependents), len(limits)) - 1] + law["elimination_credit"]["above"]:
            out.append("city_elimination")
    return out
