"""Adjustments, the standard or itemized deduction, Schedule 1-A, the tax, and the check for alternative minimum tax.

Read 2026-12-22: Instructions for Form 1040 (2025), Lines 12b to 12e, pp. 33-34, Line 16, pp. 36-38, Schedule 1 line 21,
pp. 98-99, and Schedule 1-A, pp. 101-110; Schedule A and its instructions (2025); Form 6251 and its instructions (2025).
For 2026, read 2026-12-23: Schedule 1-A and Form 6251; the drafts of Schedule A, of its instructions (Dec 8, 2026) and of the
Instructions for Form 1040 (Nov 24, 2026), Line 12f, p. 37, and Schedule 1-A, pp. 105-111; IRC 68, 170(p), 224 and 225."""
from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import lines, w2
from taxfill_core.compute.common import SEPARATE, Work
from taxfill_core.compute.engine import money
from taxfill_core.compute.household import (
    can_be_claimed, claimed_elsewhere, considered_age, filer_ssn, note_the_law, reached, still_married, why_married,
    without_spouse,
)
from taxfill_core.compute.investments import Sales
from taxfill_core.compute.shared import (
    born_65,
    boxes,
    check_box14_state,
    no_state_tax,
    no_state_tax_notes,
    schedule_a_figures,
    senior_deduction,
    standard_deduction,
    state_tax_boxes,
)
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.knowledge import Citation
from taxfill_core.qbi import qbi_deduction
from taxfill_core.schedule_a import salt_limit, work_schedule_a

__all__ = ["adjustments", "alternative_minimum_tax", "business_income", "child_rule", "deduction", "income_tax", "itemized_limit_box",
           "schedule_1a", "tentative_minimum_tax"]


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
        if done.deduction and not claimed_elsewhere(w):  # "You are legally obligated to pay interest": Pub. 970 (2025), p. 33
            if len(own := {k: a for k, a in paid.items() if w.need("loan_in_own_name", k[0]) is not False}) < len(paid):
                w.note("student_loan_of_another")
                paid, done = own, calc.student_loan_interest_deduction(sum(own.values()), magi, w.status, w.year)
        if done.deduction and claimed_elsewhere(w):
            s.blank(one, ["21"], [answer(f"{p}.claimed_on_another_return") for p in can_be_claimed(w)],
                    [w.cite("student_loan_interest")])
            w.note("student_loan_interest_not_for_a_dependent")
        elif done.deduction and still_married(w):
            # "If a taxpayer is married as of the close of a taxable year, he or she is entitled to a deduction under this section
            # only if the taxpayer and the taxpayer's spouse file a joint return": 26 CFR 1.221-1(b)(3), by IRC 7703 (221(e)(2)
            # and (3)). The instructions refuse it to "married filing separately" alone (p. 98).
            s.blank(one, ["21"], [answer(key) for key in why_married(w.facts.answers)],
                    [w.cite("student_loan_interest")])
            w.note("student_loan_interest_needs_a_joint_return", amount=done.deduction)
        elif done.deduction:
            w.add(one, "21", paid, citations=[done.citation, w.cite("student_loan_interest")])
            if s.amount(one, "21") != done.deduction:  # over $2,500, or phased out
                found = s.forms[one]["21"].source
                s.put(one, "21", done.deduction, "law", "student_loan_phaseout",
                      [*found.inputs, line("f1040", "9")], found.citations)
        elif w.status == SEPARATE and paid:
            w.note("student_loan_interest_not_on_separate_return")
            note_the_law(w)
    if s.amount(one, "18") or s.amount(one, "21"):
        s.derive(one, "26")
        s.copy("f1040", "10", one, "26")


# ── line 12 ──────────────────────────────────────────────────────────────────
def _spouse_counts(w: Work, forced: bool) -> bool:
    """The spouse's age and blindness on a return without the spouse: "if ... an additional exemption is allowable to the
    taxpayer for such spouse under section 151(b)", so with no gross income and as nobody's dependent (IRC 63(f)(1)(B) and
    (2)(B)). Pub. 501 (2025), p. 23, has it for "a separate return", which "includes a return claiming ... head of household"
    (p. 8). The instructions, p. 33, tell a head of household to check no box for the spouse. Who counts as unmarried after
    living apart has no spouse in this section (63(g)). Nothing is asked where nothing can hang on it."""
    if w.status != SEPARATE:
        born, blind = w.says("birth_date", "spouse"), w.says("blind", "spouse")
        young = born is not None and not born_65(w.year, born) and blind is False
        if forced or young or not without_spouse(w) or (
                w.home_child and w.says("apart_last_six_months") and w.says("paid_home_cost")):
            return False
    if not w.need("spouse_no_income_not_filing"):
        return False
    w.need("birth_date", "spouse")
    w.need("blind", "spouse")
    if w.need("claimed_as_dependent", "spouse") is not False:
        return False
    return w.status == SEPARATE or bool(reached(w, "spouse", 65) or w.says("blind", "spouse")) and still_married(w)


def _age_boxes(w: Work, forced: bool) -> list[str]:
    """Whose age and blindness count, with the boxes of line 12d ticked."""
    counted = list(w.people)
    if not w.joint and _spouse_counts(w, forced):
        counted.append("spouse")
    for person in counted:
        who = "you" if person == "taxpayer" else "spouse"
        if reached(w, person, 65):
            w.s.tick_born_65(who)
        if w.says("blind", person):
            w.s.tick("f1040", f"12d.{who}_blind")
    return counted


def deduction(w: Work, items: dict[str, Decimal], w2s: list[Any]) -> None:
    """Form 1040 line 12e: the standard deduction, or Schedule A when it is larger or when a spouse itemizes. Without Schedule
    A gifts of money count too from 2026 on, on line 12f."""
    s, f = w.s, "f1040"
    # Zero for "a married individual filing a separate return where either spouse itemizes deductions", with "marital status ...
    # determined under section 7703": IRC 63(c)(6)(A) and (g). Line 12b names married filing separately alone. Whether the couple
    # lived apart is asked only after a yes.
    apart = w.home_child and w.says("apart_last_six_months") and w.says("paid_home_cost")
    forced = without_spouse(w) and (w.status == SEPARATE or not apart) and bool(w.need("spouse_itemizes")) and still_married(w)
    claimed = can_be_claimed(w)
    for person in claimed:
        s.tick(f, f"12a.{'you' if person == 'taxpayer' else 'spouse'}_dependent")
    counted = _age_boxes(w, forced)
    beside = w.status != SEPARATE and not w.joint and "spouse" in counted  # a head of household's: no chart has it
    old, blind = (sum(bool(x) for x in found) for found in zip(*(
        (reached(w, p, 65), w.says("blind", p)) for p in (w.people if beside else counted))))
    standard, cited = standard_deduction(w.year, w.status, old, blind, claimed=bool(claimed), earned=s.amount(f, "1z"))
    printed, extra = standard, w.law.tax.standard_deduction.additional_aged_or_blind
    if (old or blind) and w.status != SEPARATE and still_married(w):
        # The higher amount for age and blindness is for somebody "who is not married and is not a surviving spouse", again by
        # section 7703: IRC 63(f)(3) and (g). The charts have it for every head of household.
        standard -= (old + blind) * (extra.unmarried - extra.married)
    if beside:
        standard += (reached(w, "spouse", 65) + bool(w.says("blind", "spouse"))) * extra.married
    if forced:
        s.tick(f, "12b")
    if forced or reached(w, "taxpayer", 65) or w.says("blind"):  # 63(f)(3) has more for somebody unmarried
        note_the_law(w)
    itemized = _itemize(w, items, w2s, 0 if forced else standard, forced)
    if w.status != SEPARATE and printed > max(s.amount(f, "12e"), 0 if forced else standard):
        w.note("standard_deduction_while_married" if forced else "age_amount_while_married", amount=printed)
    if itemized:
        return
    if beside:
        w.note("spouse_age_as_head_of_household", amount=printed)
    if forced:
        s.put(f, "12e", 0, "law", "standard_deduction", [answer("taxpayer.spouse_itemizes")], [w.cite("deduction_line")])
    else:
        read = [answer(f"{p}.{q}") for p in counted for q in ("birth_date", "blind")]
        if printed != standard:
            read.append(answer("taxpayer.marital_status"))
        if claimed:
            read = [line(f, "1z"), *(answer(f"{p}.claimed_as_dependent") for p in claimed), *read]
        s.put(f, "12e", standard, "law", "standard_deduction", read, [*cited, w.cite("deduction_line")])
    if gifts := _gifts_beside(w, items):
        told = [answer(f"taxpayer.{q}") for q in ("itemized_amounts", "charity_not_cash", "charity_not_public")]
        whole = gifts == calc.irs_round(items["charity"] - w.dollars("charity_not_cash") - w.dollars("charity_not_public"))
        s.put(f, "gifts", gifts, *(("answer", "entered", told) if whole else ("law", "smaller_of", [*told, line(f, "11b")])),
              [w.law.charitable_contributions.citation])


def _gifts_beside(w: Work, items: dict[str, Decimal], needed: Decimal | int = 0) -> int:
    """Form 1040 line 12f, from 2026 on: gifts of money to public charities without Schedule A, up to $1,000, or $2,000 on a
    joint return. IRC 170(p) drops the floor of 0.5% and keeps the limit of 60% of the income (170(b)(1)(G)(i)). It leaves
    out what went to a supporting organization or a donor-advised fund, which is asked only if the line can reach
    ``needed``."""
    gifts, rule = items.get("charity", Decimal(0)), w.law.charitable_contributions
    if not gifts or not w.s.prints("f1040", "gifts"):
        return 0
    share = schedule_a_figures(w.year).charitable_cash_limit_rate * max(0, w.s.amount("f1040", "11b"))
    most = min(rule.nonitemizer.cap.for_status(w.status), calc.irs_round(share))
    if not most:
        return 0
    for question in ("charity_not_cash", "charity_not_public"):
        gifts -= w.need(question) or 0
        if gifts < 0:
            w.check.add("missing", "facts_contradict", questions=["itemized_amounts", question])
        if (most := max(0, min(most, calc.irs_round(gifts)))) < max(1, needed):
            break
    return most


def _itemize(w: Work, items: dict[str, Decimal], w2s: list[Any], standard: int, forced: bool) -> bool:
    s, f, form = w.s, "f1040", "sched_a"
    withheld = state_tax_boxes(w2s)
    agi = s.amount(f, "11b")
    state = {"itemized_amounts": items.get("state_local_tax", Decimal(0))}
    local = sum(withheld.values(), Decimal(0)) + state["itemized_amounts"]
    gifts = items.get("charity", Decimal(0))
    other = items.get("other", Decimal(0))
    rule = schedule_a_figures(w.year)
    within = calc.irs_round(gifts) <= agi * rule.charitable_lowest_limit_rate  # Pub 526's limits
    given: dict[str, Any] = {
        "medical_expenses": items.get("medical", 0), "state_local_income_taxes": local,
        "real_estate_taxes": items.get("real_estate_tax", 0), "personal_property_taxes": items.get("personal_property_tax", 0),
        "mortgage_interest_1098": items.get("mortgage_interest", 0), "acquisition_debt_within_limit": True,
        "mortgage_all_for_home": True,
    }
    # "Half the applicable limitation amount in the case of a married individual filing a separate return": IRC 164(b)(6), and
    # 163(h)(3)(E) for mortgage insurance. Neither refers to section 7703, so living apart changes nothing. Schedule A and its
    # instructions say "if married filing separately", so a note has what their words would leave.
    halved = w.status != SEPARATE and without_spouse(w)
    if halved:
        given["married_without_spouse"] = True

    def by_the_words(beside: Decimal = Decimal(0)) -> int:
        printed = work_schedule_a(
            w.law, agi, w.status, standard_deduction_amount=standard, **{**given, "married_without_spouse": False})
        return calc.irs_round(printed.itemized_total + beside)

    if agi < 0:
        most = sum(items.values(), local - state["itemized_amounts"])
        if most <= standard:
            return False
        # 7.5% of it is no floor for medical costs, and gifts are over every limit (Pub 526 (2025), p. 27: "if any result is zero
        # or less, enter -0-"), so they go to later years, which is not covered. No other line reads the income.
        if items.get("medical") or gifts:
            w.refuse("itemized_deductions_not_covered")
            return False
    left = gifts + other  # what ``given`` has no place for yet
    newer = s.prints(form, "8d")
    if newer:
        # Where line 18 cuts the total, the income has long taken all of Schedule 1-A. Line 13b is not covered.
        given |= {"schedule_1a_deduction": 0, "qbi_deduction": 0}
        if within:  # not all of the gifts count here: 0.5% of the income comes off
            not_cash = min(gifts, w.dollars("charity_not_cash"))
            given |= {"gifts_cash": gifts - not_cash, "gifts_noncash": not_cash}
            left = other
    try:
        # A higher income leaves nothing of the premiums. From where on, a trial with $1,000 tells.
        if newer and items.get("mortgage_interest") and work_schedule_a(
                w.law, agi, w.status, standard_deduction_amount=standard, mortgage_insurance_premiums=1000, **given).lines.get("8d"):
            given["mortgage_insurance_premiums"] = w.need("mortgage_insurance_premiums") or 0
        done = work_schedule_a(w.law, agi, w.status, standard_deduction_amount=standard, **given)
    except ValueError:
        w.refuse("itemized_deductions_not_covered")
        return False
    most = done.itemized_total + left
    needed = standard + _gifts_beside(w, items, most - standard)
    if most + sum(amount for *_, amount in no_state_tax(w2s)) > needed:
        w.notes += no_state_tax_notes(w2s)
    if most <= needed:
        if halved and (printed := by_the_words(left)) > needed:
            w.note("itemized_limits_while_married", amount=printed)
        return False
    # Schedule A may be the larger one: now what it depends on.
    check_box14_state(w.check, w2s)
    if other:
        w.refuse("other_itemized_not_covered")
    if items.get("mortgage_interest") and w.need("mortgage_fully_deductible") is False:
        # Pub 936's worksheet. Half the limit here as well (IRC 163(h)(3)(B)(ii) and (F)), by the law and not by the words.
        w.refuse("mortgage_interest_limit_while_married" if halved else "mortgage_interest_limit_not_covered")
    if gifts:
        not_cash = w.need("charity_not_cash") or Decimal(0)
        if not_cash > gifts:
            w.check.add("missing", "facts_contradict", questions=["itemized_amounts", "charity_not_cash"])
            return False
        if not_cash > rule.form_8283_over:  # "You must attach Form 8283 if over $500": Schedule A line 12
            w.refuse("gifts_of_property_not_covered")
        if not within:
            w.refuse("gifts_over_limit_not_covered")
            return False
        given |= {"gifts_cash": gifts - not_cash, "gifts_noncash": not_cash}
        done = work_schedule_a(w.law, agi, w.status, standard_deduction_amount=standard, **given)
    if halved and (printed := by_the_words()) > max(done.itemized_total, standard):
        w.note("itemized_limits_while_married", amount=printed)
    if done.itemized_total <= standard:
        return False
    if w.exempt and local:
        w.refuse("treaty_exempt_pay_not_settled", about="state_tax_deduction")  # compute/resident_treaty.py
    told = answer("taxpayer.itemized_amounts")
    entered = {"1": [told], "5b": [told], "5c": [told], "8a": [told], "11": [told, answer("taxpayer.charity_not_cash")],
               "12": [answer("taxpayer.charity_not_cash")]}
    explained = _new_lines(w, done.lines, given) if newer else {}
    for name, amount in done.lines.items():
        if isinstance(amount, bool) or not isinstance(amount, int):
            continue
        if name == "5a":
            w.add(form, "5a", withheld, {"taxpayer.itemized_amounts": state["itemized_amounts"]}, [s.face(form, "5a")])
        elif name == "2":
            s.copy(form, "2", f, "11b")
        elif name == "5e":  # the year's limit decides, whether or not it cuts anything off
            lowered = salt_limit(w.law.tax.salt_cap, agi, SEPARATE if halved else w.status)[1]
            s.put(form, name, amount, "law", "state_tax_limit_reduced" if lowered else "smaller_of",
                  [line(form, "5d"), line(f, "11b")], [s.face(form, name), Citation.model_validate(w.law.tax.salt_cap["citation"])])
        elif name in entered:
            s.put(form, name, amount, "answer", "entered", entered[name], [s.face(form, name)])
        elif name in explained:
            s.put(form, name, amount, *explained[name], done.citations)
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


def _new_lines(w: Work, amounts: dict[str, Any], given: dict[str, Any]) -> dict[str, tuple[str, str, list[Any]]]:
    """Kind, step and inputs of the Schedule A lines from 2026 on that are no arithmetic of the face alone: 8d, 15 and 18
    come from worksheets of the instructions, and line 3 is a rate the pack does not repeat."""
    s, form, income = w.s, "sched_a", line("f1040", "11b")
    gifts, total = s.number(form, "gifts"), s.number(form, "total")
    paid = [answer("taxpayer.mortgage_insurance_premiums")]
    parts = [n for n in ("4", "7", "10", gifts) if n in amounts]
    if amounts[total] < sum(amounts[n] for n in parts):  # the cut in the 37% bracket
        last = "law", "itemized_deductions", [*(line(form, n) for n in parts), income]
    else:
        last = "calculation", "add" if len(parts) > 1 else "copy", [line(form, n) for n in parts]
    whole = amounts.get("8d") == calc.irs_round(given.get("mortgage_insurance_premiums", 0))
    return {
        "3": ("calculation", "multiply", [line(form, "2")]),
        "8d": ("answer", "entered", paid) if whole else ("law", "mortgage_insurance_phaseout", [*paid, income]),
        gifts: ("law", "gifts_floor", [*(line(form, n) for n in ("11", "12") if n in amounts), income]),
        total: last,
    }


def itemized_limit_box(w: Work) -> None:
    """Schedule A line 18 from 2026 on: "Is the amount on Form 1040 or 1040-SR, line 11b, minus the amounts on lines 13a and
    13b of that form, more than $384,350?" The question comes after Schedule 1-A, and not everybody who answers yes loses
    something."""
    s, form = w.s, "sched_a"
    if form in s.forms and s.prints(form, "18.may_be_limited"):
        left = s.amount("f1040", "11b") - s.amount("f1040", "schedule_1a")
        most = w.law.tax.itemized_limitation["schedule_a_screen_over"]
        s.tick(form, "18.may_be_limited" if left > most else "18.not_limited")


# ── Schedule 1-A ─────────────────────────────────────────────────────────────
def schedule_1a(w: Work, w2s: list[Any]) -> None:
    """Tips and overtime on a Form W-2, car loan interest, and the deduction for people 65 or older. None but the car
    loan is open to a separate return, and each needs a Social Security number valid for work. Form 1040-NR has tips and
    overtime alone (its instructions (2025), p. 34 and Part IV); the caller lets no other item through."""
    s, a = w.s, "sched_1a"
    coded = s.prints(a, "16a.iii")  # a line for each employer, with what stands in box 12 of its Form W-2: from 2026 on
    tipped = {p: [d for d in w2s if d.owner == p and money(d, "7")] for p in w.people}
    tips, overtime = _coded_pay(w, w2s) if coded else _told_pay(w, w2s, tipped)
    car = w.dollars("car_loan_interest")
    if w.ticked("car_loan_interest") and w.form == "f1040":
        car = w.need("car_loan_interest") or Decimal(0)
    if not coded:
        _check_told_pay(w, w2s, tipped, tips, overtime)
    seniors = [p for p in w.people if reached(w, p, 65)]
    if (tips or overtime or seniors) and still_married(w):  # Parts II, III and V: a married person files jointly
        if w.status != SEPARATE:
            w.note("deductions_need_a_joint_return")
        elif tips or overtime:
            w.note("tips_and_overtime_not_on_separate_return")
        note_the_law(w)
        tips, overtime, seniors = {}, {}, []
    if tips or overtime or seniors:
        valid = filer_ssn(w)
        tips, overtime = ({p: a for p, a in x.items() if valid[p]} for x in (tips, overtime))
        seniors = [p for p in seniors if valid[p]]
    if not (tips or overtime or car or seniors):
        return
    magi = s.amount(w.form, "11b")
    done = calc.schedule_1a_deductions(
        magi, w.status, w.year, qualified_tips=sum(tips.values(), Decimal(0)), car_loan_interest=car,
        qualified_overtime=sum(overtime.values(), Decimal(0)), seniors_qualifying=len(seniors))
    if not done.total_deduction:
        s.blank(a, ["*"], [line(w.form, "11b")])
        return
    parts, rule = {p.part: p for p in done.parts if p.deduction}, w.law.tax.obbba_schedule_1a
    employers: list[str] = []
    s.copy(a, "1", w.form, "11b")
    s.derive(a, "3")
    if "II" in parts:
        if coded:
            employers += _employers_tips(w, tips, w2s, done.citation)
        else:
            _tips(w, tips, tipped, done.citation)
        s.derive(a, "tips_total")
        _steps(s, a, parts["II"], "tips", rule.tips.phaseout, done.citation)
    if "III" in parts:
        if coded:
            employers += _employers_overtime(w, overtime, w2s, done.citation)
        else:
            w.add(a, "14a", {}, {f"{p}.qualified_overtime": x for p, x in overtime.items()}, [done.citation])
        s.derive(a, "overtime_total")
        _steps(s, a, parts["III"], "overtime", rule.overtime.phaseout, done.citation)
    if "IV" in parts:
        w.add(a, "car_first", {}, {"taxpayer.car_loan_interest": car}, [done.citation])
        s.copy(a, "car_total", a, "car_first")
        for name in ("28a.original_use.yes", "28a.us_final_assembly.yes"):  # the question asks for such a car only
            if s.prints(a, name):
                s.tick(a, name)
        _steps(s, a, parts["IV"], "car", rule.car_loan_interest.phaseout, done.citation)
        w.note("vehicle_number_needed")  # column (i), and a line for each vehicle
    if "V" in parts:
        senior_deduction(s, w.year, seniors, parts["V"])
    if employers:  # column (ii) wants each one's EIN, which is not kept here
        w.note("employer_number_needed", form=a, lines=[
            cell for name in employers for cell in (f"{name}.i", f"{name}.ii") if cell not in w.entries[a]])
    for part, last in (("II", ["tips_left"]), ("III", ["overtime_left"]), ("IV", ["car_left"]),
                       ("V", ["seniors_you", "seniors_spouse"])):
        if part in {p.part for p in done.parts} - set(parts):  # the income leaves nothing of it
            s.blank(a, last, [line(a, "3")])
    if s.derive(a, "total") != done.total_deduction:
        raise ValueError("Schedule 1-A: schedule_1a_deductions and the printed steps differ")
    s.copy(w.form, "schedule_1a", a, "total")


# 2025: the W-2 has no amount of its own for either deduction, so the person gives both.
def _told_pay(w: Work, w2s: list[Any], tipped: dict[str, list[Any]]) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    tips, overtime = {}, {}
    if w.ticked("tip_income") or any(tipped.values()) or any(w.dollars("qualified_tips", p) for p in w.people):
        tips = {p: a for p in w.people if (a := w.need("qualified_tips", p))}
    if w.ticked("overtime_pay") or any(w.dollars("qualified_overtime", p) for p in w.people) or any(
            w2.box14_labels(d) & w2.OVERTIME for d in w2s):
        overtime = {p: a for p in w.people if (a := w.need("qualified_overtime", p))}
    return tips, overtime


def _check_told_pay(w: Work, w2s: list[Any], tipped: dict[str, list[Any]], tips: dict[str, Decimal],
                    overtime: dict[str, Decimal]) -> None:
    for p, amount in tips.items():
        if amount > sum(boxes(tipped[p], "7").values(), Decimal(0)):
            w.refuse("tips_beyond_box_7_not_covered", person=p)  # Form 4070 records or Form 4137
        if any((money(d, "5") or 0) > w.law.tax.employee_social_security.ss_wage_base for d in tipped[p]):
            w.refuse("tips_over_wage_base_not_covered", person=p)  # box 7 leaves tips out then (p. 103)
    for p, amount in overtime.items():
        if amount > sum(boxes((d for d in w2s if d.owner == p), "1").values(), Decimal(0)):
            w.check.add("missing", "facts_contradict", questions=["qualified_overtime"], person=p)


def _tips(w: Work, tips: dict[str, Decimal], tipped: dict[str, list[Any]], citation: Any) -> None:
    s, a = w.s, "sched_1a"
    told = {f"{p}.qualified_tips": x for p, x in tips.items()}
    if sum(len(tipped[p]) for p in tips) == 1:  # one employer
        w.add(a, "4a", {}, told, [citation])
        if s.prints(a, "4b"):  # "If Form 4137 is not filed, enter -0-" (2025), and a return with that form is refused
            s.put(a, "4b", 0, "law", "fixed_amount", (), [s.face(a, "4b")])
        s.copy(a, "4c", a, "4a")
    else:  # "enter -0- on lines 4a and 4b", and the total of the worksheet on p. 104 on 4c
        for name in ("4a", "4b"):
            if s.prints(a, name):
                s.put(a, name, 0, "law", "fixed_amount", (), [s.face(a, name)])
        w.add(a, "4c", {}, told, [citation])


# From 2026 on an amount counts when it is "included on statements furnished to the individual" (IRC 224(a) and 225(a)):
# Form W-2 box 12, code TT for overtime and code TP for tips. The schedule has a line for each employer.
_Paid = list[tuple[str, dict[tuple[str, str], Decimal]]]  # an employer's name, and its boxes with the code


def _paid(w2s: list[Any], person: str, code: str) -> _Paid:
    groups = w2.by_employer([d for d in w2s if d.owner == person]).values()
    return [(group[0].payer, found) for group in groups if (found := w2.box12_amounts(group, frozenset({code})))]


def _tips_paid(w2s: list[Any], person: str) -> _Paid:
    """Without the tips of an occupation that is not on the list. "If any tips were received in a nonqualifying occupation,
    then “000” must be input as one of the occupation code(s)": alone it leaves none that count (Instructions for Forms W-2
    and W-3 (2026), Box 14b, p. 24)."""
    return _paid([d for d in w2s if set(re.findall(r"[0-9]+", str(d.boxes.get("14b") or ""))) != {"000"}], person, "TP")


def _dollars(paid: _Paid) -> list[int]:
    return [calc.irs_round(sum(found.values())) for _, found in paid]


def _coded_pay(w: Work, w2s: list[Any]) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Whole dollars, employer by employer as the lines have them. Code TT is the overtime that counts. Code TP is every tip in
    cash, so the person says how much of it customers chose to give, in an occupation on the list."""
    signs = {
        "TP": ("tip_income", [d for d in w2s if money(d, "7")], "tips_not_on_the_w2", "tips_on_the_w2_to_come"),
        "TT": ("overtime_pay", [d for d in w2s if w2.box14_labels(d) & w2.OVERTIME], "overtime_not_on_the_w2",
               "overtime_on_the_w2_to_come"),
    }
    with_code = {code: [d for d in w2s if w2.box12_amounts([d], frozenset({code}))] for code in signs}
    if w.status == SEPARATE:
        if any(with_code[code] or shown or w.ticked(item) for code, (item, shown, *_) in signs.items()):
            w.note("tips_and_overtime_not_on_separate_return")
            note_the_law(w)
        return {}, {}
    to_come = any(d.projected for d in w2s)  # a pay stub shows no such code
    for code, (item, shown, left_out, later) in signs.items():
        if any(d not in with_code[code] for d in shown) or w.ticked(item) and not with_code[code] and not to_come:
            w.note(left_out)
        if w.ticked(item) and to_come:
            w.note(later)
    tips, overtime = {}, {}
    for p in w.people:
        if amount := sum(_dollars(_paid(w2s, p, "TT"))):
            overtime[p] = Decimal(amount)
        if paid := _tips_paid(w2s, p):
            most, said = sum((sum(found.values()) for _, found in paid), Decimal(0)), w.need("qualified_tips", p) or Decimal(0)
            if said > most:
                w.refuse("tips_beyond_code_tp_not_covered", person=p)  # Form 4137
            if amount := sum(_dollars(paid)) if said == most else calc.irs_round(said):
                tips[p] = Decimal(amount)
        elif _paid(w2s, p, "TP"):
            w.note("tips_occupation_not_listed", person=p)
    return tips, overtime


def _employers_overtime(w: Work, overtime: dict[str, Decimal], w2s: list[Any], citation: Any) -> list[str]:
    """Line 16, and 17 "Add lines 16a through 16e, column (iii)". Returns the lines it used."""
    rows = [row for p in overtime for row in _paid(w2s, p, "TT")]
    names = _employer_lines(w, "16", [employer for employer, _ in rows], "overtime_pay")
    for name, (_, found) in zip(names, rows):
        w.add("sched_1a", f"{name}.iii", found, citations=[citation])
    _add_column(w.s, "17", [f"{name}.iii" for name in names], citation)
    return names


def _employers_tips(w: Work, tips: dict[str, Decimal], w2s: list[Any], citation: Any) -> list[str]:
    """Line 4, and 5 "Add lines 4a through 4e, column (v)". Returns the lines it used."""
    s, a, rows = w.s, "sched_1a", []
    for p, amount in tips.items():
        paid = _tips_paid(w2s, p)
        if amount != sum(_dollars(paid)) and len(paid) > 1:  # whose tips count only the person can say
            w.add(a, "5", {}, {f"{x}.qualified_tips": y for x, y in tips.items()}, [citation])
            w.note("tips_by_employer_needed")
            return []
        rows += [(p, employer, found, amount if len(paid) == 1 else one) for (employer, found), one in zip(paid, _dollars(paid))]
    names = _employer_lines(w, "4", [employer for _, employer, *_ in rows], "tip_income")
    for name, (p, _, found, amount) in zip(names, rows):
        s.put(a, f"{name}.iii", int(amount), "answer", "entered", [answer(f"{p}.qualified_tips"), *(box(*key) for key in found)],
              [citation])
        s.put(a, f"{name}.iv", 0, "law", "fixed_amount", (), [citation])  # "If Form 4137 is not filed, enter -0-"
        s.put(a, f"{name}.v", int(amount), "calculation", "larger_of", [line(a, f"{name}.iii"), line(a, f"{name}.iv")], [citation])
    _add_column(s, "5", [f"{name}.v" for name in names], citation)
    return names


def _employer_lines(w: Work, number: str, employers: list[str], item: str) -> list[str]:
    """The lines 16a to 16e, or 4a to 4e, that the employers take, with their names in column (i)."""
    names = [f"{number}{letter}" for letter in "abcde"]
    if len(employers) > len(names):  # "complete additional Schedule(s) 1-A"
        w.refuse("too_many_employers_not_covered", item=item)
    w.entries.setdefault("sched_1a", {}).update((f"{name}.i", employer) for name, employer in zip(names, employers) if employer)
    return names[:len(employers)]


def _add_column(s: Sheet, total: str, cells: list[str], citation: Any) -> None:
    s.put("sched_1a", total, sum(s.amount("sched_1a", c) for c in cells), "calculation", "add" if len(cells) > 1 else "copy",
          [line("sched_1a", c) for c in cells], [citation])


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


# ── Form 8995 ────────────────────────────────────────────────────────────────
def business_income(w: Work, found: Sales) -> None:
    """20% of the dividends of real estate funds, Form 1099-DIV box 5, for an income up to the form's threshold. Nothing else
    that Form 8995 takes is covered. A fund that holds a few such shares prints some dollars here."""
    s, f, form = w.s, "f1040", "f8995"
    paid = {k: a for k, a in boxes(w.docs("1099-DIV"), "5").items() if a}
    if not paid:
        return
    off = [n for n in ("12e", "gifts", "schedule_1a") if s.prints(f, n) and s.amount(f, n)]
    income = max(0, s.amount(f, "11b") - sum(s.amount(f, n) for n in off))
    gains = {"schedule_d_long_term": s.amount("sched_d", "15"), "schedule_d_net": s.amount("sched_d", "16")} if found.done else {
        "net_capital_gain": s.amount(f, "7a")}
    try:
        done = qbi_deduction(income, w.status, w.year, qualified_reit_dividends=sum(paid.values()),
                             qualified_dividends=s.amount(f, "3a"), **gains)
    except ValueError:  # above the threshold: Form 8995-A. And a year without the figures of the form
        for document_id, name in paid:
            w.refuse("box_not_covered", document_id=document_id, document_kind="1099-DIV", box=name)
        return
    if not done.deduction:
        s.blank(form, ["*"], [box(*key) for key in paid])
        return
    w.add(form, "6", paid, citations=done.citations)
    for name in ("8", "9", "10"):
        s.derive(form, name)
    s.put(form, "11", income, "calculation", "subtract_not_below_zero", [line(f, "11b"), *(line(f, n) for n in off)], done.citations)
    gain = ([line("sched_d", "15"), line("sched_d", "16")] if found.done else [line(f, "7a")]) if found.net_capital_gain else []
    s.put(form, "12", s.amount(f, "3a") + found.net_capital_gain, "calculation", "add",
          [*([line(f, "3a")] if s.amount(f, "3a") else []), *gain], done.citations)
    for name in ("13", "14", "15"):
        s.derive(form, name)
    if s.amount(form, "15") != done.deduction:
        raise ValueError("Form 8995: qbi_deduction and the printed lines differ")
    s.copy(f, "business_income", form, "15")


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
def tentative_minimum_tax(
    rule: Any, rates: Any, status: str, income: int, preferential: int, ordinary: int, *, brackets: str | None = None,
) -> int:
    """Form 6251 (2025) lines 4 to 9 without a foreign tax credit. ``income`` is line 4 before the addition for separate
    returns, ``preferential`` and ``ordinary`` lines 4 and 5 of the Qualified Dividends and Capital Gain Tax Worksheet.
    ``brackets``: the status whose rates a gain has (lines 19 and 25), where it is not ``status``."""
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
    brackets = brackets or status
    zero = max(0, rates.max_zero_rate_amount[brackets] - ordinary)              # 21
    held = min(base, preferential)                                              # 22
    at_0 = min(zero, held)                                                      # 23
    room = max(0, rates.max_15_percent_rate_amount[brackets] - zero - ordinary)  # 29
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

    def more(status: str) -> bool:
        return tentative_minimum_tax(
            w.law.credits.alternative_minimum_tax, w.law.tax.capital_gains_brackets, status, s.amount(f, "11b") - kept + back,
            preferential, ordinary, brackets=w.status) > s.amount(f, "16")

    # "50 percent ... in the case of a married individual who files a separate return", with "marital status ... determined under
    # section 7703": IRC 55(d)(1) for the exemption, 55(b)(1)(C) for the 28% rate. The rates on a gain stay those of section 1(h)
    # (55(b)(3)). Form 6251 lists the larger exemption for every head of household.
    if more(w.status):
        w.refuse("alternative_minimum_tax_not_covered")
    elif w.status == "head_of_household" and more(SEPARATE) and still_married(w):
        listed = w.law.credits.alternative_minimum_tax["exemption"]
        w.refuse("alternative_minimum_tax_while_married", exemption=listed[SEPARATE], amount=listed[w.status])
