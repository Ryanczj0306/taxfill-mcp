"""Adjustments, the standard or itemized deduction, Schedule 1-A, the tax, and the check for alternative minimum tax.

Read 2026-12-22: Instructions for Form 1040 (2025), Lines 12b to 12e, pp. 33-34, Line 16, pp. 36-38, Schedule 1 line 21,
pp. 98-99, and Schedule 1-A, pp. 101-110; Schedule A and its instructions (2025); Form 6251 and its instructions (2025)."""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import lines, w2
from taxfill_core.compute.common import SEPARATE, Work
from taxfill_core.compute.engine import money
from taxfill_core.compute.household import can_be_claimed, claimed_elsewhere, considered_age, filer_ssn
from taxfill_core.compute.investments import Sales
from taxfill_core.compute.shared import born_65, boxes, schedule_a_figures, senior_deduction, standard_deduction
from taxfill_core.compute.sheet import Sheet, answer, line
from taxfill_core.schedule_a import salt_limit, work_schedule_a

__all__ = ["adjustments", "alternative_minimum_tax", "child_rule", "deduction", "income_tax", "schedule_1a",
           "tentative_minimum_tax"]


# ── Schedule 1 Part II ───────────────────────────────────────────────────────
def adjustments(w: Work) -> None:
    """Early withdrawal penalty (already on line 18) and student loan interest."""
    s, one = w.s, "sched_1"
    loans = w.docs("1098-E")
    if w.ticked("student_loan_interest") and not loans:
        w.check.add("missing", "document_missing", document_kind="1098-E", owner="taxpayer")
    for d in loans:
        if money(d, "1") is None:
            w.check.need_box(d, "1")
        elif money(d, "1") < 0:
            w.refuse("negative_amount", document_id=d.id, box="1")
    paid = {k: a for k, a in boxes(loans, "1").items() if a > 0}
    if paid:
        magi = s.amount("f1040", "9") - s.amount(one, "18")
        done = calc.student_loan_interest_deduction(sum(paid.values()), magi, w.status, w.year)
        if done.deduction and claimed_elsewhere(w):
            s.blank(one, ["21"], [answer(f"{p}.claimed_on_another_return") for p in can_be_claimed(w)],
                    [w.cite("student_loan_interest")])
            w.note("student_loan_interest_not_for_a_dependent")
        elif done.deduction:
            w.add(one, "21", paid, citations=[done.citation, w.cite("student_loan_interest")])
            if s.amount(one, "21") != done.deduction:  # over $2,500, or phased out
                found = s.forms[one]["21"].source
                s.put(one, "21", done.deduction, "law", "student_loan_phaseout",
                      [*found.inputs, line("f1040", "9")], found.citations)
        elif w.status == SEPARATE:
            w.note("student_loan_interest_not_on_separate_return")
    if s.amount(one, "18") or s.amount(one, "21"):
        s.derive(one, "26")
        s.copy("f1040", "10", one, "26")


# ── line 12 ──────────────────────────────────────────────────────────────────
def _age_boxes(w: Work) -> list[str]:
    """Whose age and blindness count, with the boxes of line 12d ticked."""
    counted = list(w.people)
    if w.status == SEPARATE and w.need("spouse_no_income_not_filing"):
        w.need("birth_date", "spouse")
        w.need("blind", "spouse")
        if w.need("claimed_as_dependent", "spouse") is False:
            counted.append("spouse")
    for person in counted:
        who = "you" if person == "taxpayer" else "spouse"
        if born_65(w.year, w.says("birth_date", person)):
            w.s.tick_born_65(who)
        if w.says("blind", person):
            w.s.tick("f1040", f"12d.{who}_blind")
    return counted


def deduction(w: Work, items: dict[str, Decimal], w2s: list[Any]) -> None:
    """Form 1040 line 12e: the standard deduction, or Schedule A when it is larger or when a spouse itemizes."""
    s, f = w.s, "f1040"
    forced = w.status == SEPARATE and bool(w.need("spouse_itemizes"))
    claimed = can_be_claimed(w)
    for person in claimed:
        s.tick(f, f"12a.{'you' if person == 'taxpayer' else 'spouse'}_dependent")
    counted = _age_boxes(w)
    old = sum(born_65(w.year, w.says("birth_date", p)) for p in counted)
    blind = sum(bool(w.says("blind", p)) for p in counted)
    standard, cited = standard_deduction(w.year, w.status, old, blind, claimed=bool(claimed), earned=s.amount(f, "1z"))
    if forced:
        s.tick(f, "12b")
    if not _itemize(w, items, w2s, 0 if forced else standard, forced):
        if forced:
            s.put(f, "12e", 0, "law", "standard_deduction", [answer("taxpayer.spouse_itemizes")], [w.cite("deduction_line")])
        else:
            read = [answer(f"{p}.{q}") for p in counted for q in ("birth_date", "blind")]
            if claimed:
                read = [line(f, "1z"), *(answer(f"{p}.claimed_as_dependent") for p in claimed), *read]
            s.put(f, "12e", standard, "law", "standard_deduction", read, [*cited, w.cite("deduction_line")])


def _itemize(w: Work, items: dict[str, Decimal], w2s: list[Any], standard: int, forced: bool) -> bool:
    s, f, form = w.s, "f1040", "sched_a"
    withheld = boxes(w2s, "17", "19")
    programs = w2.box14_state_taxes(w2s)
    agi = s.amount(f, "11b")
    state = {"itemized_amounts": items.get("state_local_tax", Decimal(0))}
    local = sum(withheld.values(), Decimal(0)) + programs + state["itemized_amounts"]
    gifts = items.get("charity", Decimal(0))
    other = items.get("other", Decimal(0))
    given: dict[str, Any] = {
        "medical_expenses": items.get("medical", 0), "state_local_income_taxes": local,
        "real_estate_taxes": items.get("real_estate_tax", 0), "personal_property_taxes": items.get("personal_property_tax", 0),
        "mortgage_interest_1098": items.get("mortgage_interest", 0), "acquisition_debt_within_limit": True,
        "mortgage_all_for_home": True,
    }
    if agi < 0:
        if other + gifts + sum(items.values(), local) > standard:
            w.refuse("itemized_deductions_not_covered")
        return False
    try:
        done = work_schedule_a(w.law, agi, w.status, standard_deduction_amount=standard, **given)
    except ValueError:
        w.refuse("itemized_deductions_not_covered")
        return False
    if gifts and s.prints(f, "gifts") or done.itemized_total + gifts + other > standard and s.prints(form, "17z"):
        w.refuse("itemized_deductions_not_covered")  # the gifts line and the Schedule A of 2026
        return False
    if done.itemized_total + gifts + other <= standard:
        return False
    # Schedule A may be the larger one: now what it depends on.
    if other:
        w.refuse("other_itemized_not_covered")
    if items.get("mortgage_interest") and w.need("mortgage_fully_deductible") is False:
        w.refuse("mortgage_interest_limit_not_covered")  # Pub 936's worksheet
    if gifts:
        not_cash = w.need("charity_not_cash") or Decimal(0)
        rule = schedule_a_figures(w.year)
        if not_cash > gifts:
            w.check.add("missing", "facts_contradict", questions=["itemized_amounts", "charity_not_cash"])
            return False
        if not_cash > rule.form_8283_over:  # "You must attach Form 8283 if over $500": Schedule A line 12
            w.refuse("gifts_of_property_not_covered")
        if calc.irs_round(gifts) > agi * rule.charitable_lowest_limit_rate:  # Pub 526's limits
            w.refuse("gifts_over_limit_not_covered")
            return False
        given |= {"gifts_cash": gifts - not_cash, "gifts_noncash": not_cash}
        done = work_schedule_a(w.law, agi, w.status, standard_deduction_amount=standard, **given)
    if done.itemized_total <= standard:
        return False
    if w.exempt and local:
        w.refuse("treaty_exempt_pay_not_settled", about="state_tax_deduction")  # compute/resident_treaty.py
    told = answer("taxpayer.itemized_amounts")
    entered = {"1": [told], "5b": [told], "5c": [told], "8a": [told], "11": [told, answer("taxpayer.charity_not_cash")],
               "12": [answer("taxpayer.charity_not_cash")]}
    for name, amount in done.lines.items():
        if isinstance(amount, bool) or not isinstance(amount, int):
            continue
        if name == "5a":
            w.add(form, "5a", {**withheld, **({(d.id, "14a"): a for d in w2s if (a := w2.box14_state_taxes([d]))})},
                  {"taxpayer.itemized_amounts": state["itemized_amounts"]}, [done.citation])
        elif name == "2":
            s.copy(form, "2", f, "11b")
        elif name == "5e":  # the year's limit decides, whether or not it cuts anything off
            lowered = salt_limit(w.law.tax.salt_cap, agi, w.status)[1]
            s.put(form, name, amount, "law", "state_tax_limit_reduced" if lowered else "smaller_of",
                  [line(form, "5d"), line(f, "11b")], done.citations)
        elif name in entered:
            s.put(form, name, amount, "answer", "entered", entered[name], [done.citation])
        else:
            s.derive(form, name)
        if s.amount(form, name) != amount:
            raise ValueError(f"Schedule A line {name}: work_schedule_a and the printed arithmetic differ")
    s.put(f, "12e", done.itemized_total, "calculation", "itemized_deductions", [line(form, "total")], [w.cite("deduction_line")])
    if not s.amount(form, "5a"):
        w.note("sales_tax_not_considered")
    if w.status == SEPARATE and not forced:
        w.note("spouse_must_itemize_too")
    return True


# ── Schedule 1-A ─────────────────────────────────────────────────────────────
def schedule_1a(w: Work, w2s: list[Any]) -> None:
    """Tips and overtime on a Form W-2, car loan interest, and the deduction for people 65 or older. None but the car
    loan is open to a separate return, and each needs a Social Security number valid for work."""
    together = w.status != SEPARATE
    tipped = {p: [d for d in w2s if d.owner == p and money(d, "7")] for p in w.people}
    tips, overtime = {}, {}
    if w.ticked("tip_income") or any(tipped.values()) or any(w.dollars("qualified_tips", p) for p in w.people):
        tips = {p: a for p in w.people if (a := w.need("qualified_tips", p))}
    if w.ticked("overtime_pay") or any(w.dollars("qualified_overtime", p) for p in w.people) or any(
            w2.box14_labels(d) & w2.OVERTIME for d in w2s):
        overtime = {p: a for p in w.people if (a := w.need("qualified_overtime", p))}
    car = w.dollars("car_loan_interest")
    if w.ticked("car_loan_interest"):
        car = w.need("car_loan_interest") or Decimal(0)
    for p, amount in tips.items():
        if amount > sum(boxes(tipped[p], "7").values(), Decimal(0)):
            w.refuse("tips_beyond_box_7_not_covered", person=p)  # Form 4070 records or Form 4137
        if any((money(d, "5") or 0) > w.law.tax.employee_social_security.ss_wage_base for d in tipped[p]):
            w.refuse("tips_over_wage_base_not_covered", person=p)  # box 7 leaves tips out then (p. 103)
    for p, amount in overtime.items():
        if amount > sum(boxes((d for d in w2s if d.owner == p), "1").values(), Decimal(0)):
            w.check.add("missing", "facts_contradict", questions=["qualified_overtime"], person=p)
    seniors = [p for p in w.people if born_65(w.year, w.says("birth_date", p))]
    if not together:
        if tips or overtime:
            w.note("tips_and_overtime_not_on_separate_return")
        tips, overtime, seniors = {}, {}, []
    if tips or overtime or seniors:
        valid = filer_ssn(w)
        tips, overtime = ({p: a for p, a in x.items() if valid[p]} for x in (tips, overtime))
        seniors = [p for p in seniors if valid[p]]
    for item, asked in (("tip_income", tips), ("overtime_pay", overtime), ("car_loan_interest", car)):
        if asked and not w.s.prints("sched_1a", "14a"):  # these parts of the schedule have another layout in 2026
            w.refuse("item_not_covered", item=item)
            return
    if not (tips or overtime or car or seniors):
        return
    magi = w.s.amount("f1040", "11b")
    done = calc.schedule_1a_deductions(
        magi, w.status, w.year, qualified_tips=sum(tips.values(), Decimal(0)), car_loan_interest=car,
        qualified_overtime=sum(overtime.values(), Decimal(0)), seniors_qualifying=len(seniors))
    if not done.total_deduction:
        w.s.blank("sched_1a", ["*"], [line("f1040", "11b")])
        return
    parts, rule = {p.part: p for p in done.parts if p.deduction}, w.law.tax.obbba_schedule_1a
    s, a = w.s, "sched_1a"
    s.copy(a, "1", "f1040", "11b")
    s.derive(a, "3")
    if "II" in parts:
        _tips(w, tips, tipped, parts["II"], rule.tips.phaseout, done.citation)
    if "III" in parts:
        w.add(a, "14a", {}, {f"{p}.qualified_overtime": x for p, x in overtime.items()}, [done.citation])
        s.derive(a, "overtime_total")
        _steps(s, a, parts["III"], "overtime", rule.overtime.phaseout, done.citation)
    if "IV" in parts:
        w.add(a, "car_first", {}, {"taxpayer.car_loan_interest": car}, [done.citation])
        s.copy(a, "car_total", a, "car_first")
        _steps(s, a, parts["IV"], "car", rule.car_loan_interest.phaseout, done.citation)
        w.note("vehicle_number_needed")  # column (i), and a line for each vehicle
    if "V" in parts:
        senior_deduction(s, w.year, seniors, parts["V"], done.citation)
    for part, last in (("II", ["tips_left"]), ("III", ["overtime_left"]), ("IV", ["car_left"]),
                       ("V", ["seniors_you", "seniors_spouse"])):
        if part in {p.part for p in done.parts} - set(parts):  # the income leaves nothing of it
            s.blank(a, last, [line(a, "3")])
    if s.derive(a, "total") != done.total_deduction:
        raise ValueError("Schedule 1-A: schedule_1a_deductions and the printed steps differ")
    s.copy("f1040", "schedule_1a", a, "total")


def _tips(w: Work, tips: dict[str, Decimal], tipped: dict[str, list[Any]], part: Any, rule: Any, citation: Any) -> None:
    s, a = w.s, "sched_1a"
    told = {f"{p}.qualified_tips": x for p, x in tips.items()}
    if sum(len(tipped[p]) for p in tips) == 1:  # one employer
        w.add(a, "4a", {}, told, [citation])
        s.copy(a, "4c", a, "4a")
    else:  # "enter -0- on lines 4a and 4b", and the total of the worksheet on p. 104 on 4c
        w.add(a, "4c", {}, told, [citation])
    s.derive(a, "tips_total")
    _steps(s, a, part, "tips", rule, citation)


def _steps(s: Sheet, a: str, part: Any, about: str, rule: Any, citation: Any) -> None:
    """The eight lines Parts II, III and IV share: the cap, the income over the threshold, whole thousands of it, the
    reduction, and what is left."""
    total, capped, income, threshold, over, thousands, cut, left = (f"{about}_{step}" for step in lines.STEPS)
    s.put(a, capped, part.tentative, "calculation" if part.tentative == s.amount(a, total) else "law",
          "copy" if part.tentative == s.amount(a, total) else "smaller_of", [line(a, total)], [citation])
    s.copy(a, income, a, "3")
    s.put(a, threshold, part.magi_threshold, "law", "fixed_amount", (), [citation])
    if part.magi_excess <= 0:  # "If zero or less, enter the amount from line 7 on line 13"
        s.copy(a, left, a, capped)
        return
    s.put(a, over, part.magi_excess, "calculation", "subtract", [line(a, income), line(a, threshold)])
    steps = math.floor(part.magi_excess / 1000) if rule.excess_rounding == "down" else math.ceil(part.magi_excess / 1000)
    s.put(a, thousands, steps, "calculation", "count", [line(a, over)], [citation])
    each = rule.reduction_per_1000_of_excess
    s.put(a, cut, steps * each, "calculation", "multiply", [line(a, thousands)], [citation])
    s.put(a, left, max(0, s.amount(a, capped) - steps * each), "calculation", "subtract_not_below_zero",
          [line(a, capped), line(a, cut)])


# ── the tax ──────────────────────────────────────────────────────────────────
def child_rule(w: Work) -> bool:
    """A filer under 24 who may still be supported by a parent. The same three facts bring Form 8615 (Instructions for
    Form 1040, p. 37) and stop the refundable part of the American opportunity credit (Instructions for Form 8863 (2025),
    Line 7)."""
    born = w.says("birth_date")
    if w.joint or born is None or (age := considered_age(born, w.year)) >= 24:
        return False
    if age >= 18:
        if age > 18 and w.need("full_time_student") is not True:
            return False
        if w.need("earned_over_half_support") is not False:
            return False
    return w.need("parent_alive") is not False


def income_tax(w: Work, found: Sales) -> None:
    s, f = w.s, "f1040"
    taxable, dividends = s.amount(f, "15"), s.amount(f, "3a")
    unearned = s.amount(f, "2b") + s.amount(f, "3b") + s.amount(f, "7a") - s.amount("sched_1", "18")
    if unearned > w.law.credits.child_unearned_income["over"] and child_rule(w):
        w.refuse("child_unearned_income_tax_not_covered")  # Form 8615, at the parent's rate
    if dividends or found.net_capital_gain:
        done = calc.tax_with_preferential_rates(taxable, dividends, found.long, found.short, w.status, w.year)
        read = [line(f, "15"), *([line(f, "3a")] if dividends else [])]
        if found.net_capital_gain:
            read += [line("sched_d", "15"), line("sched_d", "16")] if found.done else [line(f, "7a")]
        s.put(f, "16", done.tax, "law", "capital_gain_worksheet", read, [done.citation, w.cite("capital_gain_worksheet")])
    else:
        plain = calc.tax_from_taxable_income(taxable, w.status, w.year)
        s.put(f, "16", plain.tax, "law", "tax_table" if plain.method == "tax_table" else "tax_schedule", [line(f, "15")],
              [plain.citation])
    s.derive(f, "18")


# ── Form 6251 ────────────────────────────────────────────────────────────────
def tentative_minimum_tax(rule: Any, rates: Any, status: str, income: int, preferential: int, ordinary: int) -> int:
    """Form 6251 (2025) lines 4 to 9 without a foreign tax credit. ``income`` is line 4 before the addition for separate
    returns, ``preferential`` and ``ordinary`` lines 4 and 5 of the Qualified Dividends and Capital Gain Tax Worksheet."""
    separate, gains = status == SEPARATE, rule["capital_gain_rates"]

    def share(amount: int, rate: Any) -> int:
        return calc.irs_round(amount * Decimal(str(rate)))

    def flat(amount: int) -> int:  # lines 7, 18 and 39
        over = rule["second_rate_over_mfs" if separate else "second_rate_over"]
        first, second = (Decimal(str(rule["rates"][k])) for k in ("first", "second"))
        return calc.irs_round(amount * first if amount <= over else amount * second - over * (second - first))

    if separate and income > rule["mfs_addition"]["over"]:
        extra = rule["mfs_addition"]
        income += min(extra["maximum"], share(income - extra["over"], extra["rate"]))
    over = max(0, income - rule["exemption_phaseout_begins"][status])
    exemption = max(0, rule["exemption"][status] - share(over, rule["exemption_phaseout_rate"]))
    base = max(0, income - exemption)  # line 6, and 12
    if not base or not preferential:
        return flat(base)
    rest = base - min(base, preferential)                                       # 17
    zero = max(0, rates.max_zero_rate_amount[status] - ordinary)                # 21
    held = min(base, preferential)                                              # 22
    at_0 = min(zero, held)                                                      # 23
    room = max(0, rates.max_15_percent_rate_amount[status] - zero - ordinary)   # 29
    at_15 = min(held - at_0, room)                                              # 30
    at_20 = held - at_0 - at_15                                                 # 33
    return min(flat(rest) + share(at_15, gains["middle"]) + share(at_20, gains["top"]), flat(base))


def alternative_minimum_tax(w: Work, found: Sales) -> None:
    """Refuse when Form 6251 would add tax. Nothing here but the deductions changes between the two taxes."""
    s, f = w.s, "f1040"
    kept = s.amount(f, "14") - s.amount("sched_1a", "seniors_left")
    back = s.amount("sched_a", "7") if "sched_a" in s.forms else s.amount(f, "12e")
    preferential = s.amount(f, "3a") + found.net_capital_gain
    ordinary = max(0, s.amount(f, "15") - preferential)
    least = tentative_minimum_tax(w.law.credits.alternative_minimum_tax, w.law.tax.capital_gains_brackets, w.status,
                                  s.amount(f, "11b") - kept + back, preferential, ordinary)
    if least > s.amount(f, "16"):
        w.refuse("alternative_minimum_tax_not_covered")
