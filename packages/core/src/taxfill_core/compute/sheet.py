"""The forms while they are filled in: every figure with its source, and the arithmetic the forms print.

A line the form computes from other lines is worked from the pack's own relation (:meth:`Sheet.derive`), so its inputs
are the lines that relation read. :meth:`Sheet.finish` then checks every relation of every form and every amount one
form carries to another.

A line whose number is another one on another year's form is written by its name in lines.py, everywhere below. What is
kept has the number that is printed on this year's form."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from decimal import Decimal

from taxfill_core.calc import irs_round
from taxfill_core.compute.lines import form_of, not_every_year, printed
from taxfill_core.compute.models import Line, OutOfScope, Problem, Ref, Source
from taxfill_core.discovery import load_form_pack
from taxfill_core.knowledge import Citation
from taxfill_core.verify import evaluate_expression, relations

__all__ = ["OPS", "Sheet", "answer", "box", "line"]

# How a figure came about. A scope that needs another one adds it here.
OPS = (
    "copy", "add", "subtract", "subtract_not_below_zero", "multiply", "calculate",  # the form's own arithmetic
    "sum_boxes",                    # document boxes added with their cents, then rounded
    "add_with_cents",               # Schedule B line 2 with amounts from other currencies: the lines above before their rounding
    "projected_from_paystub",       # the same with a pay stub in place of a Form W-2 (engine._from_paystubs)
    "entered",                      # an amount the person gave
    "as_filed",                     # checkup.py: taken over from the return that was sent
    "tax_table", "tax_schedule",
    "standard_deduction",
    "additional_medicare_tax",
    "excess_social_security",
    "eic_table",
    "fixed_amount",                 # an amount the law or the form prints
    "treaty_exemption",             # the part of the income a treaty exempts
    "wages_less_treaty_exemption",  # W-2 wages without that part
    "state_tax_on_taxed_wages",     # state tax without the share that belongs to treaty-exempt wages
    "times_rate",                   # a treaty rate the form has no column for
    "period_share",                 # one period's part of a dual-status year
    "no_standard_deduction",        # 0 deductions in a dual-status year, which has none without items
    # resident_common
    "count",                        # people, or a whole number of steps of $1,000
    "smaller_of", "larger_of",
    "state_tax_limit_reduced",      # Schedule A line 5e in the worksheet that lowers the year's limit for a high income
    "capital_gain_worksheet",       # tax with qualified dividends or a net capital gain at their own rates
    "share_cost",                   # Form 8949 and Schedule NEC: what was paid for shares of an employer, and what was taxed as pay
    "share_cost_adjustment",        # Form 8949, column (g): the reported cost less that one, and a loss that a wash sale moves on
    "share_part",                   # Form 8949: a sale on two rows, because its shares have two terms or a gain and a loss
    "share_pay",                    # Schedule 1 line 8k: pay in shares that no Form W-2 shows
    "capital_loss_limit",
    "itemized_deductions",          # Form 1040 line 12e from Schedule A
    "mortgage_insurance_phaseout",  # Schedule A from 2026 on: the premiums, less what the income takes away
    "gifts_floor",                  # and the gifts, less 0.5% of the income
    "net_investment_income_tax",
    "student_loan_phaseout", "credit_phaseout",
    "care_credit_rate",             # Form 2441 line 9a
    "credit_limit",                 # the tax left for a nonrefundable credit
    "federal_public_benefit",       # Schedule 3-A line 8: whether the refunded part of the credits is paid
    "own_share",                    # joint_choice.py: one spouse's own boxes, and half of those of both
    "not_due",                      # worked, and comes to nothing: ComputedReturn.not_due
    "not_taxed",                    # also in not_due: income on a document that does not belong on this line
)


# A line of a part that may stay blank, and the first line of that part: Form 2441 Part II, when only the employer's benefits
# are figured.
_PART = {("f2441", "7"): "3"}


def line(form: str, name: str) -> Ref:
    return Ref(form=form, line=name)


def box(document_id: str, name: str) -> Ref:
    return Ref(document_id=document_id, box=name)


def answer(key: str) -> Ref:
    return Ref(question=key)


class _Read(dict):
    """Remembers which lines an expression looked up and found."""

    def __init__(self, values: Mapping[str, int], names: frozenset[str]):
        super().__init__(values)
        self.names = names
        self.read: list[str] = []
        self.blank: list[str] = []

    def get(self, key, default=None):
        seen = self.read if key in self else self.blank
        if key not in seen:
            seen.append(key)
        return super().get(key, default)


def _op(expr: str, values: _Read, total: Decimal) -> str:
    """What the relation did with the lines that are filled: a blank one leaves no step to explain."""
    if len(values.read) == 1 and values[values.read[0]] == total:
        return "copy"
    expr = re.sub(r" [+-] (\w+)", lambda m: m[0] if m[1] in values.read or m[1] not in values.names else "", expr)
    if "*" in expr:
        return "multiply"
    if " - " in expr:
        # max(0, a - b + c) is more than one step
        if " + " in expr:
            return "calculate"
        return "subtract_not_below_zero" if expr.startswith("max(") else "subtract"
    return "add" if "+" in expr or "sum(" in expr else "copy"


def _failed(form: str, relation: str) -> OutOfScope:
    return OutOfScope([Problem(code="internal_check_failed", params={"form": form, "relation": relation}, kind="out_of_scope")])


class Sheet:
    def __init__(self, year: int):
        self.year = year
        self.forms: dict[str, dict[str, Line]] = {}
        self.boxes: dict[str, list[str]] = {}
        self.not_due: dict[str, dict[str, Source]] = {}

    def pack(self, form: str):
        return load_form_pack(form_of(form), self.year, "federal")

    def _lines(self, form: str) -> dict[str, str]:
        """The lines and boxes of the year's form in their order, with their type. One "reserved for future use" is none."""
        return {f.line: f.type for f in self.pack(form).fields if not f.reserved}

    def prints(self, form: str, name: str) -> bool:
        """Whether the year's form has this line: how a rule asks for the year."""
        return printed(form, name, self.year) in self._lines(form)

    def number(self, form: str, name: str) -> str:
        if (number := printed(form, name, self.year)) is None:
            raise ValueError(f"{form} {self.year} has no line for {name!r}: ask Sheet.prints first")
        return number

    def face(self, form: str, name: str) -> Citation:
        """The line as the form itself prints it."""
        pack = self.pack(form)
        title = pack.form if pack.form.startswith(("Schedule", "Form ")) else f"Form {pack.form}"
        return Citation(source=f"{title} {self.year}, line {self.number(form, name)}", url=pack.source_url)

    def _refs(self, inputs: Iterable[Ref]) -> list[Ref]:
        return [r if r.form is None or (number := self.number(r.form, r.line)) == r.line else line(r.form, number) for r in inputs]

    def amount(self, form: str, name: str) -> int:
        """A blank line is zero, and so is one the year's form does not have."""
        found = self.forms.get(form, {}).get(printed(form, name, self.year))
        return found.amount if found is not None else 0

    def put(
        self, form: str, name: str, amount: int, kind: str, op: str, inputs: Iterable[Ref] = (),
        citations: Iterable[Citation] = (),
    ) -> int:
        if op not in OPS:
            raise ValueError(f"unknown op {op!r}: add it to sheet.OPS")
        self.forms.setdefault(form, {})[self.number(form, name)] = Line(
            amount=amount, source=Source(kind=kind, op=op, inputs=self._refs(inputs), citations=list(citations)))
        return amount

    def add_boxes(self, form: str, name: str, amounts: Mapping[tuple[str, str], Decimal], citations: Iterable[Citation] = ()) -> int:
        """Document boxes, ``{(document id, box): amount}``. Instructions for Form 1040 (2025), p. 23: "If you have to
        add two or more amounts to figure the amount to enter on a line, include cents when adding the amounts and round
        off only the total"."""
        return self.put(form, name, irs_round(sum(amounts.values(), Decimal(0))), "document", "sum_boxes",
                        [box(d, b) for d, b in amounts], citations)

    def copy(self, form: str, name: str, from_form: str, from_line: str) -> int:
        return self.put(form, name, self.amount(from_form, from_line), "calculation", "copy", [line(from_form, from_line)])

    def _read(self, form: str, number: str) -> tuple[str, _Read, Decimal] | None:
        """The arithmetic the form prints for a line, the lines it read and its result. One that reads the line itself is
        only a limit on it (Schedule A line 5e)."""
        pack = self.pack(form)
        for relation in pack.relations:
            left, _, expr = (part.strip() for part in relation.partition("=="))
            if left == number or left.startswith(f"{number} + "):
                values = _Read({k: v.amount for k, v in self.forms.get(form, {}).items()}, frozenset(f.line for f in pack.fields))
                total = evaluate_expression(expr, values, values.names)
                if number not in (*values.read, *values.blank):
                    return expr, values, total
        return None

    def derive(self, form: str, name: str) -> int:
        """The line as the pack's relation computes it. ``35a + 36 == ...`` puts the whole amount on 35a. A sum it reads that
        not every year prints comes first, when a line of it is filled."""
        number = self.number(form, name)
        found = self._read(form, number)
        if found is None:
            raise ValueError(f"{form} prints no arithmetic for line {number}")
        if waiting := [n for n in found[1].blank if self._is_waiting(form, n)]:
            for between in waiting:
                self.derive(form, between)
            found = self._read(form, number)
        expr, values, total = found
        return self.put(form, name, irs_round(total), "calculation", _op(expr, values, total),
                        [line(form, read) for read in values.read])

    def _is_waiting(self, form: str, number: str) -> bool:
        found = self._read(form, number) if number in not_every_year(form, self.year) else None
        return found is not None and (bool(found[1].read) or any(self._is_waiting(form, n) for n in found[1].blank))

    def blank(self, form: str, names: Iterable[str], inputs: Iterable[Ref], citations: Iterable[Citation] = (),
              op: str = "not_due") -> None:
        """Lines that stay blank because of ``inputs``. "*": the form is not needed. A figure put there later wins."""
        found = Source(kind="calculation", op=op, inputs=self._refs(inputs), citations=list(citations))
        for name in names:
            self.not_due.setdefault(form, {})[self.number(form, name)] = found

    def tick(self, form: str, name: str) -> None:
        self.boxes.setdefault(form, []).append(name)

    def tick_born_65(self, who: str) -> None:
        """Form 1040 line 12d, "you" or "spouse". The box prints a date that is another one each year."""
        start = f"12d.{who}_born_before_"
        self.tick("f1040", next(f.line for f in self.pack("f1040").fields if f.line.startswith(start)))

    def finish(self, statement: str | None = None) -> None:
        """Every printed relation and every carried amount, or a refusal: a wrong figure never leaves here. ``statement``:
        the form of a dual-status year that stops at line 25d, its payment totals being the other form's."""
        for form, lines in list(self.forms.items()):
            known = self._lines(form)
            for name in [*lines, *self.boxes.get(form, ())]:
                if name not in known or (known[name] == "checkbox") != (name not in lines):
                    raise _failed(form, f"line {name}")
            self.forms[form] = {name: lines[name] for name in known if name in lines}  # as printed
            for check in relations(self.pack(form), {k: v.amount for k, v in lines.items()}):
                if form == statement and check.relation.split("==")[0].strip() in ("33", "34", "37"):
                    continue
                if check.status != "PASS":
                    raise _failed(form, check.relation)
        self.not_due = {form: kept for form, lines in self.not_due.items()
                        if (kept := {n: v for n, v in lines.items() if n not in self.forms.get(form, {})})}
        for form in {*self.forms, *self.boxes}:
            # Only the first copy carries amounts to another form. Schedules 1 to 3 go with the return, not its statement.
            if form_of(form) != form or form == statement:
                continue
            for relation in self.pack(form).cross_form:
                self._carried(form, relation)

    def _carried(self, form: str, relation: str) -> None:
        found = re.fullmatch(r"(\S+) == (\w+)\.(\S+)", relation)
        if found is None:
            raise ValueError(f"{form}: cannot read the cross-form relation {relation!r}")
        mine, other, theirs = found.groups()
        # The pack names both returns a schedule can go with; only one of them is in this filing.
        if other in ("f1040", "f1040nr") and other not in self.forms:
            return
        if (first := _PART.get((form, mine))) and first not in self.forms.get(form, {}):
            return
        if self.amount(form, mine) != self.amount(other, theirs):
            raise _failed(form, relation)
