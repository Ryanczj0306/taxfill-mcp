"""Foreign tax without Form 1116, dependent care (Form 2441), education (Form 8863), children (Schedule 8812) and
the earned income credit.

Read 2026-12-22: Form 2441 and its instructions (2025); Form 8863 and its instructions (2025); Schedule 8812 and its
instructions (2025); Instructions for Form 1040 (2025), Lines 27a, 27b, and 27c, pp. 40-46, and Schedule 3 lines 1
and 4, pp. 115-116; Instructions for Form 1116 (2025), Election To Claim the Foreign Tax Credit Without Filing Form 1116.
For 2026, read 2026-12-23: the draft Instructions for Form 8863 (Sep 11, 2026), pp. 1-2; IRC 25A(g)(1)."""
from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute.common import SEPARATE, Work
from taxfill_core.compute.deductions import child_rule
from taxfill_core.compute.engine import money
from taxfill_core.compute.household import (
    Member, as_member, can_be_claimed, claimed_elsewhere, dependent_taxpayer, filer_ssn, for_credit, note_the_law, reached,
    still_married,
)
from taxfill_core.compute.shared import boxes, check_savers_credit, child_of_another, eic_age, eic_in_reach, eic_income_below_limit
from taxfill_core.compute.sheet import Sheet, answer, box, line

__all__ = ["Care", "additional_child_credit", "care_benefits", "care_credit", "child_credit", "earned_income_credit",
           "education", "foreign_tax", "savers_credit"]


# ── Schedule 3 line 1 ────────────────────────────────────────────────────────
_FOREIGN_TAX = ("foreign_income_all_on_us_forms", "foreign_shares_held_16_days", "foreign_tax_creditable")


def foreign_tax(w: Work) -> None:
    """The credit for foreign tax on Forms 1099-INT and 1099-DIV when it needs no Form 1116. Electing it is the person's own
    act, and so is each of the five conditions. Form 6251 takes the same credit off both taxes it compares (lines 8 and
    10), so the minimum tax check does not change."""
    s, three = w.s, "sched_3"
    found = {**boxes(w.docs("1099-INT"), "6"), **boxes(w.docs("1099-DIV"), "7")}
    paid = {key: a for key, a in found.items() if a > 0}
    if not paid:
        # On none of these forms: Form 1116. What a bank abroad took off has a note of its own.
        if w.ticked("foreign_tax_paid") and not w.abroad.tax_withheld:
            w.refuse("item_not_covered", item="foreign_tax_paid")
        return
    if any(w.abroad.amounts.values()):
        # Without Form 1116 only if all foreign income is "shown on a payee statement" (IRC 904(j)(2)(A)(ii) and (3)(A)(ii)), and a
        # bank abroad sends none. No credit is lost: it goes on Form 1116, now or by an amended return within ten years.
        return w.note("foreign_tax_credit_needs_form_1116", amount=calc.irs_round(sum(paid.values())))
    limits = w.law.credits.foreign_tax_credit["de_minimis_election"]["creditable_foreign_taxes_limit"]
    limit, total = limits["joint_return" if w.joint else "other"], sum(paid.values())
    if total > limit:
        return w.refuse("foreign_tax_credit_not_covered", limit=limit)
    said = w.need("foreign_tax_credit")
    if said == "do_not_claim":
        w.note("foreign_tax_credit_not_claimed")
    if said != "claim":
        return
    met = {q: w.need(q) for q in _FOREIGN_TAX}
    if False in met.values():
        return w.refuse("foreign_tax_credit_not_covered", questions=[q for q, a in met.items() if a is False])
    if None in met.values():
        return
    done = calc.foreign_tax_credit_election(total, True, True, w.year, w.status, regular_tax=s.amount("f1040", "16"))
    read, cited = [box(*key) for key in paid], [w.cite("foreign_tax_credit"), done.citation]
    if done.credit_lost_to_regular_tax_cap:
        w.note("foreign_tax_over_the_tax_is_lost", amount=done.credit_lost_to_regular_tax_cap)
        read.append(line("f1040", "16"))
    if not done.credit_on_schedule_3:
        return s.blank(three, ["1"], read, cited)
    whole = not done.credit_lost_to_regular_tax_cap
    s.put(three, "1", done.credit_on_schedule_3, "document" if whole else "law", "sum_boxes" if whole else "smaller_of", read,
          cited)


# ── Form 2441 ────────────────────────────────────────────────────────────────
class Care:
    """Who the care was for, what it cost, and what an employer paid of it."""

    def __init__(self) -> None:
        self.people: list[Member] = []
        self.cost: dict[str, Decimal] = {}
        self.wages: dict[str, int] = {}
        self.benefits = 0  # lines 24 and 25


def care_benefits(w: Work, members: list[Member], w2s: list[Any]) -> Care:
    """Form 2441 Part III: the part of box 10 that is taxed goes on Form 1040 line 1e. It comes before the income."""
    care, s, form = Care(), w.s, "f2441"
    received = {k: a for k, a in boxes(w2s, "10").items() if a}
    paid = bool(w.need("child_care")) if members else bool(w.says("child_care"))
    care.wages = {p: calc.irs_round(sum(boxes((d for d in w2s if d.owner == p), "1").values(), Decimal(0))) for p in w.people}
    if not paid and not received:
        return care
    if w.status == SEPARATE:
        if received:
            w.refuse("care_benefits_on_separate_return_not_covered")  # line 19 takes the spouse's own earnings
        # Married people file jointly for the credit, unless they lived apart and kept up the home alone (p. 2).
        if paid and w.need("separated_from_spouse"):
            w.refuse("separated_spouse_care_not_covered")
        return care
    # A head of household by a nonresident spouse alone is married for this credit, but not after six months apart: IRC 21(e)(4)
    # wants a home for "a qualifying individual", who need not be an own child as in 7703(b), and "over half of the cost" of it.
    if still_married(w) and not (w.need("apart_last_six_months") and w.need("paid_home_cost")):
        if received:
            w.refuse("care_benefits_on_separate_return_not_covered")
        w.note("care_credit_needs_a_joint_return")
        return care
    for m in members:
        # "Under age 13" on the day of the care: a child who turned 13 in the year counts until then.
        young = m.age < 13 or m.age == 13 and (m.born.month, m.born.day) != (1, 1)
        # "Your qualifying child who is your dependent and who was under age 13", or whom the other parent claims by Form 8332;
        # at any other age or as another relative only somebody unable to care for themselves (Instructions for Form 2441, p. 1).
        # The second only on the return of a parent: "You were the child's custodial parent" (the same page; IRC 21(e)(5)).
        if m.lived_with_you and (m.dependent or m.released and m.of_a_parent) and (
                young and m.qualifying or w.need("unable_to_care_for_self", m.person)):
            care.people.append(m)
            cost = w.need("care_expenses", m.person) or Decimal(0)
            # "Don't include amounts paid to" these people (p. 2 of 2025; IRC 21(e)(6)).
            family = (w.need("care_paid_to_family", m.person) or Decimal(0)) if cost else Decimal(0)
            if family > cost:
                w.check.add("missing", "facts_contradict", questions=["care_expenses", "care_paid_to_family"])
            care.cost[m.person] = max(Decimal(0), cost - family)
    if paid and not any(care.cost.values()) and all(w.says("care_expenses", m.person) is not None for m in care.people):
        if any(w.says("care_expenses", m.person) for m in care.people) or len(care.people) < len(members):
            w.note("care_costs_left_out")  # paid to the family, or for somebody on the list who does not count
        else:
            w.refuse("care_for_unlisted_person_not_covered")
    if not received:
        return care
    rule = w.law.tax.dependent_care.dependent_care_benefits
    for p in w.people:  # past the limit an employer may have put it in box 1 as well, and line 12 leaves that out
        if sum((a for (d, _), a in received.items() if any(x.id == d and x.owner == p for x in w2s)), Decimal(0)) > (
                rule.exclusion_max):
            w.refuse("care_benefits_over_limit_not_covered", person=p)
    w.add(form, "12", received, citations=[w.cite("dependent_care")])
    for name, question in (("13", "care_benefits_carried_in"), ("14", "care_benefits_not_used")):
        w.need(question)
        w.add(form, name, {}, {f"taxpayer.{question}": w.dollars(question)}, [w.cite("dependent_care")])
    if s.derive(form, "15") < 0:
        w.check.add("missing", "facts_contradict", questions=["care_benefits_not_used"])
        return care
    w.add(form, "16", {}, {f"{p}.care_expenses": a for p, a in care.cost.items()}, [w.cite("dependent_care")])
    s.derive(form, "17")
    _earned(w, care, ("18", "19"), s.amount(form, "17"), {})
    s.derive(form, "20")
    s.put(form, "21", rule.exclusion_max, "law", "fixed_amount", (), [w.cite("dependent_care")])
    s.tick(form, "22.no")
    s.put(form, "22", 0, "law", "fixed_amount", (), [w.cite("dependent_care")])
    s.derive(form, "23")
    s.derive(form, "24")
    care.benefits = s.put(form, "25", min(s.amount(form, "20"), s.amount(form, "21")), "calculation", "smaller_of",
                          [line(form, "20"), line(form, "21")], [w.cite("dependent_care")])
    if s.derive(form, "26"):
        s.copy("f1040", "1e", form, "26")
    return care


def _earned(w: Work, care: Care, names: tuple[str, str], needed: int, extra: dict[str, int]) -> None:
    """Lines 4 and 5, or 18 and 19: each spouse's own earnings, and one person's twice."""
    s, form = w.s, "f2441"
    for p, name in zip(w.people, names):
        amount = care.wages[p] + extra.get(p, 0)
        s.put(form, name, amount, "document", "sum_boxes",
              [line("f1040", "1z")] if extra and not w.joint else _wage_boxes(w, p), [w.cite("dependent_care")])
        if p == "taxpayer" and amount - w.exempt < min(amount, needed):
            w.refuse("treaty_exempt_pay_not_settled", about="care_credit")  # compute/resident_treaty.py
        # A spouse who studied full time or could not look after themselves counts as earning $250 or $500 a month.
        if w.joint and amount < needed:
            for question in ("full_time_student", "unable_to_care_for_self"):
                if w.need(question, p):
                    w.refuse("student_or_disabled_spouse_not_covered", person=p)
    if not w.joint:
        s.copy(form, names[1], form, names[0])


def _wage_boxes(w: Work, person: str) -> list[Any]:
    return _boxes(w.docs("W-2", person), "1")


def _taken(s: Sheet, *names: str) -> list[Any]:
    """The credits on Schedule 3 that come before another one and leave it less tax."""
    return [line("sched_3", n) for n in names if s.amount("sched_3", n)]


def care_credit(w: Work, care: Care, w2s: list[Any]) -> None:
    """Form 2441 Part II, on Schedule 3 line 2."""
    s, form = w.s, "f2441"
    if not any(care.cost.values()):
        return
    rule = w.law.tax.dependent_care
    several = len(care.people) > 1
    cap = rule.expense_cap.two_or_more_qualifying_persons if several else rule.expense_cap.one_qualifying_person
    total = calc.irs_round(sum(care.cost.values()))
    # Lines 4 and 5 are of line 1z, which holds the taxed benefits; lines 18 and 19 leave them out (p. 5).
    taxed = s.amount("f1040", "1e")
    shares = {p: sum(boxes((d for d in w2s if d.owner == p), "10").values(), Decimal(0)) for p in w.people}
    extra = {p: 0 for p in w.people}
    if taxed:
        extra = {p: calc.irs_round(taxed * a / sum(shares.values())) for p, a in shares.items()}
        extra[w.people[0]] += taxed - sum(extra.values())
    kept = max(0, min(cap - care.benefits, total - care.benefits))
    if not kept:
        return
    limit = s.amount("f1040", "18") - s.amount("sched_3", "1")
    if limit <= 0:  # "if zero or less, stop; you can't take the credit"
        s.blank(form, ["*"], [line("f1040", "18")])
        return s.blank("sched_3", ["2"], [line("f1040", "18")])
    # "don't include in column (d) any benefits shown on line 28": taken off the first person listed, then the next.
    left = Decimal(care.benefits)
    for i, m in enumerate(care.people, 1):
        off = min(left, care.cost[m.person])
        left -= off
        if i <= 3:
            key = f"{m.person}.care_expenses"
            s.put(form, f"qualifying_person_{i}.expenses", calc.irs_round(care.cost[m.person] - off), "answer",
                  "calculate" if off else "entered", [answer(key), *([line(form, "25")] if off else [])], [w.cite("dependent_care")])
            if m.age >= 13 and w.says("unable_to_care_for_self", m.person):
                s.tick(form, f"qualifying_person_{i}.disabled")
    if len(care.people) > 3:
        s.tick(form, "qualifying_persons.more_than_three")
        w.note("care_statement_needed")
    if care.benefits or "12" in s.forms.get(form, {}):
        s.put(form, "27", cap, "law", "fixed_amount", (), [rule.citation])
        s.put(form, "28", care.benefits, "calculation", "add", [line(form, "24"), line(form, "25")], [w.cite("dependent_care")])
        s.derive(form, "29")
        s.put(form, "30", total - care.benefits, "calculation", "calculate",
              [*(answer(f"{p}.care_expenses") for p, a in care.cost.items() if a), line(form, "28")], [w.cite("dependent_care")])
        s.derive(form, "31")
        s.copy(form, "3", form, "31")
    else:
        s.put(form, "3", kept, "answer" if kept == total else "law", "entered" if kept == total else "smaller_of",
              [answer(f"{p}.care_expenses") for p, a in care.cost.items() if a], [rule.citation])
    _earned(w, care, ("4", "5"), kept, extra)
    s.derive(form, "6")
    s.copy(form, "7", "f1040", "11a")
    earned = [s.amount(form, "4"), s.amount(form, "5")]
    done = calc.dependent_care_credit(total, len(care.people), earned[0], earned[1] if w.joint else None,
                                      max(0, s.amount(form, "7")), w.status, w.year, care.benefits)
    if done.allowed_expenses != s.amount(form, "6"):
        raise ValueError("Form 2441 line 6: dependent_care_credit and the printed arithmetic differ")
    if not done.credit and "12" not in s.forms[form]:  # one of the two earned nothing: no form to attach
        del s.forms[form]
        s.boxes.pop(form, None)
        s.blank(form, ["*"], [line("f1040", "1z")])
        return s.blank("sched_3", ["2"], [line("f1040", "1z")])
    s.put(form, "9a", done.credit, "law", "care_credit_rate", [line(form, "6"), line(form, "7")], [done.citation])
    s.put(form, "9b", 0, "law", "fixed_amount", (), [s.face(form, "9b")])
    s.derive(form, "9c")
    s.put(form, "10", limit, "calculation", "credit_limit", [line("f1040", "18"), *_taken(s, "1")],
          [w.cite("dependent_care")])
    if s.derive(form, "11"):
        s.copy("sched_3", "2", form, "11")
    w.note("care_provider_needed")  # Part I: name, address and tax ID


# ── Form 8863 ────────────────────────────────────────────────────────────────
# In the form's order, each with the answer that says "Go to line 31", the lifetime learning credit. The form prints every
# answer up to that one, so each of them is asked; what comes after it is not.
_LINES_23_TO_26 = (("23", "aotc_claimed_four_years", True), ("24", "half_time_toward_degree", False),
                   ("25", "finished_four_years", True), ("26", "drug_felony", True))


def education(w: Work, members: list[Member]) -> None:
    """Both education credits: the nonrefundable part on Schedule 3 line 3, the refundable part on Form 1040 line 29."""
    s, form = w.s, "f8863"
    members = [m for m in members if m.dependent]
    students = [*w.people, *(m.person for m in members)]
    forms = w.docs("1098-T")
    if not (w.ticked("education_costs") or forms or any(w.dollars("education_expenses", p) for p in students)):
        return
    if w.status == SEPARATE:
        note_the_law(w)
        return w.note("education_credits_not_on_separate_return")
    # "You, or your spouse, were a nonresident alien for any part of 2025 and the nonresident alien did not elect to be treated
    # as a resident alien": Instructions for Form 1040 (2025), p. 115. Only a joint return makes that choice.
    if not w.joint and w.says("married_at_year_end") and w.need("resident_all_year", "spouse") is False:
        return _no_education(w, [answer("spouse.resident_all_year")], "education_credits_need_a_joint_return")
    rule = w.law.tax.education_credits
    status = "married_filing_jointly" if w.joint else "other"
    magi, span = s.amount("f1040", "11a"), getattr(rule.aotc.phaseout, status)
    if span != getattr(rule.llc.phaseout, status):  # pragma: no cover - equal since 2021
        raise ValueError("the two education credits phase out over different incomes")
    if magi >= span.end:
        return _no_education(w, [line("f1040", "11a")], "education_credits_income_too_high")
    if claimed_elsewhere(w):  # the school costs count as the claimant's (Instructions for Form 8863, p. 2)
        return _no_education(w, [answer(f"{p}.claimed_on_another_return") for p in can_be_claimed(w)],
                             "education_credits_not_for_a_dependent")
    for d in forms:
        if (money(d, "5") or 0) > (money(d, "1") or 0):
            w.note("scholarship_more_than_tuition", document_id=d.id)
    aotc: list[tuple[str, Decimal]] = []
    lifetime: list[tuple[str, Decimal]] = []
    for person in students:
        spent = w.need("education_expenses", person)
        if not spent:
            continue
        # "An eligible educational institution is generally any accredited public, nonprofit, or proprietary (private) college,
        # university, vocational school ... eligible to participate in a student aid program": Instructions for Form 8863
        # (2025), p. 6. Only such a school sends Form 1098-T.
        if not any(d.owner == person for d in forms) and w.need("eligible_school", person) is False:
            w.note("school_not_eligible", person=person)
            continue
        if rule.ssn_requirement:  # from 2026 on: one filer's number, and that of a student who is a dependent
            if not any(filer_ssn(w).values()):
                return _no_education(w, [answer(f"{p}.ssn_valid_for_work") for p in w.people],
                                     "education_credits_need_a_work_number", [rule.citation])
            if any(m.person == person and not m.has_ssn for m in members):
                w.note("student_needs_a_work_number", person=person)
                continue
        # "You can't claim any education credit for a student without a number for taxes": IRC 25A(g)(1); p. 3 of 2025.
        elif any(m.person == person and not m.has_ssn for m in members) and w.need("has_itin_or_atin", person) is False:
            w.note("student_needs_a_number", person=person)
            continue
        stopped = any(w.need(question, person) is stops for _, question, stops in _LINES_23_TO_26)
        if not stopped:  # books count wherever they were bought; for the other credit only what had to be paid to the school (p. 4)
            spent += w.need("education_books", person) or Decimal(0)
        (lifetime if stopped else aotc).append((person, spent))
    if not aotc and not lifetime:
        return None
    if aotc and w.need("credits_disallowed_before"):
        w.refuse("credit_after_disallowance_not_covered")
    most = 2 * rule.aotc.first_dollar_cap  # line 27: "Don't enter more than $4,000", $2,000 for each of the two steps
    for i, (person, spent) in enumerate([*aotc, *lifetime]):
        page = form if i == 0 else f"{form}_{i + 1}"  # Part III, one copy for each student
        told, dollars = [answer(f"{person}.education_expenses")], calc.irs_round(spent)
        if (person, spent) in aotc and w.dollars("education_books", person):
            told.append(answer(f"{person}.education_books"))
        if (person, spent) in aotc:
            for name in ("23.no", "24.yes", "25.no", "26.no"):
                s.tick(page, name)
            s.put(page, "27", min(dollars, most), "answer" if dollars <= most else "law",
                  "entered" if dollars <= most else "smaller_of", told, [w.cite("education")])
            for name in ("28", "29", "30"):
                s.derive(page, name)
        else:
            _why_not_first(w, person, page)
            s.put(page, "31", dollars, "answer", "entered", told, [w.cite("education")])
    pages = [form if i == 0 else f"{form}_{i + 1}" for i in range(len(aotc) + len(lifetime))]
    if aotc:
        s.put(form, "1", sum(s.amount(p, "30") for p in pages), "calculation", "add",
              [line(p, "30") for p in pages if "30" in s.forms[p]], [w.cite("education")])
        _phaseout(w, ("2", "3", "4", "5"), span)
        first = _left(s, "7", ("1", "4", "5"), rule.citation)
        if child_rule(w):
            s.tick(form, "7.box")
        elif back := calc.irs_round(first * rule.aotc.refundable_fraction):
            s.put(form, "8", back, "law", "multiply", [line(form, "7")], [rule.citation])
        s.derive(form, "9")
    if lifetime:
        s.put(form, "10", sum(s.amount(p, "31") for p in pages), "calculation", "add",
              [line(p, "31") for p in pages if "31" in s.forms[p]], [w.cite("education")])
        s.derive(form, "11")
        s.derive(form, "12")
        _phaseout(w, ("13", "14", "15", "16"), span)
        _left(s, "18", ("12", "15", "16"), rule.citation)
    _check_education(w, [s.amount(p, "27") for p in pages if "27" in s.forms[p]])
    limit = s.amount("f1040", "18") - s.amount("sched_3", "1") - s.amount("sched_3", "2")
    whole = s.amount(form, "9") + s.amount(form, "18")
    allowed = min(whole, max(0, limit))
    s.put(form, "19", allowed, "calculation", "credit_limit",
          [*(line(form, n) for n in ("9", "18") if n in s.forms[form]), line("f1040", "18"),
           *_taken(s, "1", "2")], [w.cite("education")])
    w.carry("sched_3", "3", form, "19")
    w.carry("f1040", "29", form, "8")
    w.note("school_details_needed")  # line 22: name, address and EIN of the school
    return None


def _no_education(w: Work, reasons: list[Any], note: str, citations: Iterable[Any] = ()) -> None:
    for form, name in (("f8863", "*"), ("sched_3", "3"), ("f1040", "29")):
        w.s.blank(form, [name], reasons, citations)
    w.note(note)


def _left(s: Sheet, name: str, reads: tuple[str, str, str], citation: Any) -> int:
    """Line 7 "Multiply line 1 by line 6", and line 18 "Multiply line 12 by line 17": from the whole dollars of the form.
    Lines 6 and 17 are the income left over the width, at most 1.000. The form lets them have more than three places."""
    credit, room, width = (s.amount("f8863", n) for n in reads)
    return s.put("f8863", name, calc.irs_round(credit * min(Decimal(1), Decimal(room) / width)), "law", "credit_phaseout",
                 [line("f8863", n) for n in reads], [citation])


def _check_education(w: Work, first: list[int]) -> None:
    """``calc.education_credits`` keeps cents to the end, so it can be a dollar away for each student."""
    done = calc.education_credits(first, w.s.amount("f8863", "10"), w.s.amount("f1040", "11a"), w.status, w.year)
    for name, amount in (("7", done.aotc_total), ("18", done.llc_amount)):
        if abs(w.s.amount("f8863", name) - amount) > max(1, len(first)):
            raise ValueError(f"Form 8863 line {name}: education_credits and the printed arithmetic differ")


def _why_not_first(w: Work, person: str, page: str) -> None:
    """Lines 23 to 26 as far as the first answer that leads to line 31."""
    for name, question, stops in _LINES_23_TO_26:
        said = w.says(question, person)
        w.s.tick(page, f"{name}.{'yes' if said else 'no'}")
        if said is stops:
            return


def _phaseout(w: Work, names: tuple[str, str, str, str], span: Any) -> None:
    """Form 8863 lines 2 to 5, and 13 to 16. Lines 6 and 17 are the decimal, which is text on the form."""
    s, form = w.s, "f8863"
    top, income, room, width = names
    s.put(form, top, span.end, "law", "fixed_amount", (), [w.law.tax.education_credits.citation])
    s.copy(form, income, "f1040", "11a")
    s.derive(form, room)
    s.put(form, width, span.end - span.start, "law", "fixed_amount", (), [w.law.tax.education_credits.citation])


# ── Form 8880 ────────────────────────────────────────────────────────────────
def savers_credit(w: Work, w2s: list[Any]) -> None:
    """Form 8880 is not worked: refuse when it would give a credit."""
    left = w.s.amount("f1040", "18") - sum(w.s.amount("sched_3", n) for n in ("1", "2", "3"))
    if left <= 0:
        return
    for p in w.people:
        check_savers_credit(w.check, w2s, p, w.s.amount("f1040", "11b"))


# ── Schedule 8812 ────────────────────────────────────────────────────────────
def child_credit(w: Work, members: list[Member]) -> None:
    """Part I: the child tax credit and the credit for other dependents, on line 19 of Form 1040 or 1040-NR."""
    s, form = w.s, "sched_8812"
    # Everybody on the list, also who is no dependent: the answer that says so keeps them out of both counts.
    left_out = [n for n in w.notes if n.code == "not_a_dependent"]
    outside = [answer(f"{n.params['person']}.{n.params['question']}") for n in left_out]
    members = [m for m in members if m.dependent]
    children = sum(m.credit == "child_tax_credit" for m in members)
    others = sum(m.credit == "credit_for_other_dependents" for m in members)
    # What keeps a person out of each count, so that a return that counts them can be told why.
    not_a_child = [*(answer(q) for q in dict.fromkeys(m.decided_by for m in members if m.decided_by)), *outside]
    nothing = [*(answer(m.decided_by if m.decided_by.endswith((".us_status", ".has_itin_or_atin")) else f"{m.person}.has_itin_or_atin")
                 for m in members if m.credit is None and m.decided_by), *outside]
    if not children:
        s.blank(form, ["4"], not_a_child)
    if not others:
        s.blank(form, ["6"], nothing or [answer(f"{m.person}.can_be_claimed") for m in members])
    if not children and not others:
        return
    magi = s.amount(w.form, "child_credit_income")
    limit = max(0, s.amount(w.form, "18") - sum(s.amount("sched_3", n) for n in ("1", "2", "3", "4")))
    done = calc.child_tax_credit(children, others, max(0, magi), limit, max(0, s.amount(w.form, "1z")), w.status, w.year)
    if not done.credit_after_phaseout:
        income = [line(w.form, "child_credit_income")]
        s.blank(form, ["*"], income)
        s.blank(w.form, ["19", "28"], income)
        return w.note("child_credit_income_too_high")
    rule = w.law.credits.child_tax_credit
    threshold = rule["magi_phaseout_threshold"][w.status]

    def heads(kind: str) -> list[Any]:
        """Who counts, and what keeps them out of the child tax credit."""
        mine = [m for m in members if m.credit == kind]
        return [answer(q) for q in dict.fromkeys([f"{m.person}.{q}" for m in mine for q in ("birth_date", "can_be_claimed", "lived_with_you")] +
                                                 [m.decided_by for m in mine if m.decided_by])]

    s.copy(form, "1", w.form, "child_credit_income")
    s.derive(form, "3")
    if children:
        s.put(form, "4", children, "answer", "count", [*heads("child_tax_credit"), *not_a_child], [w.cite("child_credit")])
        s.derive(form, "5")
    if others:
        s.put(form, "6", others, "answer", "count", [*heads("credit_for_other_dependents"), *nothing], [w.cite("child_credit")])
        s.derive(form, "7")
    s.derive(form, "8")
    s.put(form, "9", threshold, "law", "fixed_amount", [answer("taxpayer.filing_status")], [done.citation])
    over = max(0, magi - threshold)
    s.put(form, "10", -(-over // 1000) * 1000, "calculation", "subtract_not_below_zero", [line(form, "3"), line(form, "9")],
          [w.cite("child_credit")])
    s.derive(form, "11")
    s.tick(form, "12.yes")
    if s.derive(form, "12") != done.credit_after_phaseout:
        raise ValueError("Schedule 8812 line 12: child_tax_credit and the printed arithmetic differ")
    s.put(form, "13", limit, "calculation", "credit_limit", [line(w.form, "18"), *_taken(s, "1", "2", "3")],
          [w.cite("child_credit")])
    if s.derive(form, "14"):
        s.copy(w.form, "19", form, "14")
    else:
        s.blank(w.form, ["19"], [line(form, "14"), line(w.form, "18")])
    return None


def additional_child_credit(w: Work, w2s: list[Any]) -> None:
    """Part II, on line 28. It reads line 27a, which Form 1040-NR has not, and Schedule 3 line 11, so it comes last."""
    s, form = w.s, "sched_8812"
    children = s.amount(form, "4")
    unused = s.amount(form, "12") - s.amount(form, "14")
    if "14" in s.forms.get(form, {}):  # Part II stops at line 16a or 16b, or line 27 comes to nothing
        s.blank(form, ["16a"], [line(form, "12"), line(form, "14")])
        s.blank(form, ["16b.num_children"], [line(form, "4")])
        s.blank(form, ["16b", "18a", "18b", "21", "22", "24", "26", "27"], [line(form, "16a"), line(form, "4")])
        s.blank(w.form, ["28"], [line(form, "27"), line(w.form, "18"), line(w.form, "1z")])
    if not children or not unused:
        return
    rule = w.law.credits.child_tax_credit
    each = rule["additional_ctc_refundable_cap_per_child"]
    s.put(form, "16a", unused, "calculation", "subtract", [line(form, "12"), line(form, "14")], [w.cite("child_credit")])
    s.copy(form, "16b.num_children", form, "4")
    s.put(form, "16b", children * each, "calculation", "multiply", [line(form, "16b.num_children")], [w.cite("child_credit")])
    s.derive(form, "17")
    if w.exempt:
        s.put(form, "18a", s.amount(w.form, "1z") - w.exempt, "calculation", "wages_less_treaty_exemption",
              [line(w.form, "1z"), line("sched_1", "8z")], [w.cite("child_credit")])
    else:
        s.copy(form, "18a", w.form, "1z")
    if s.amount(form, "18a") > rule["additional_ctc_earned_income_over"]:
        s.tick(form, "19.yes")
        s.derive(form, "19")
        s.derive(form, "20")
    else:
        s.tick(form, "19.no")
        s.put(form, "20", 0, "law", "fixed_amount", [line(form, "18a")], [w.cite("child_credit")])
    many = s.amount(form, "16b") >= rule["additional_ctc_social_security_from"]
    s.tick(form, "20.next.yes" if many else "20.next.no")
    most = "20"
    if many and s.amount(form, "20") < s.amount(form, "17"):
        for d in w2s:
            for name in ("4", "6"):
                if money(d, name) is None:
                    w.check.need_box(d, name)
        # The Additional Medicare Tax and RRTA Tax Worksheet, lines 1 to 6 (p. 9).
        tax = sum(boxes(w2s, "4", "6").values(), Decimal(0))
        more, less = s.amount("f8959", "7"), s.amount("f8959", "22")
        s.put(form, "21", calc.irs_round(tax) + more - less, "document", "sum_boxes",
              [*_boxes(w2s, "4", "6"), *([line("f8959", "7")] if more else []), *([line("f8959", "22")] if less else [])],
              [w.cite("child_credit")])
        w.carry(form, "22", "sched_2", "uncollected")
        s.derive(form, "23")
        paid = [(w.form, "27a"), ("sched_3", "11")]
        s.put(form, "24", sum(s.amount(*x) for x in paid), "calculation", "add", [line(*x) for x in paid if s.amount(*x)],
              [w.cite("child_credit")])
        s.derive(form, "25")
        s.put(form, "26", max(s.amount(form, "20"), s.amount(form, "25")), "calculation", "larger_of",
              [line(form, "20"), line(form, "25")], [w.cite("child_credit")])
        most = "26"
    s.put(form, "27", min(s.amount(form, "17"), s.amount(form, most)), "calculation", "smaller_of",
          [line(form, "17"), line(form, most)], [w.cite("child_credit")])
    if s.amount(form, "27"):
        s.copy(w.form, "28", form, "27")


def _boxes(documents: list[Any], *names: str) -> list[Any]:
    return [box(*key) for key in boxes(documents, *names)]


# ── earned income credit ─────────────────────────────────────────────────────
def _eic_age(w: Work, person: str) -> bool:
    """At least 25 and under 65 at the end of the year, or at the time of death: 25 on the day before the birthday, 65 on the
    birthday itself (Pub. 596 (2025), Rule 11)."""
    if person == "spouse" and w.facts.spouse_died_in_year:
        return reached(w, person, 25) and not reached(w, person, 65, day_before=False)
    return eic_age(w.year, w.says("birth_date", person))


def earned_income_credit(w: Work, members: list[Member], married: bool) -> dict[str, bool]:
    """Form 1040 line 27a or the box on 27c, by the steps of the instructions and in their order, because the box is named at
    some of the stops and not at others. Returns who lived here with the filer."""
    s, f = w.s, "f1040"
    in_us: dict[str, bool] = {}
    earned, agi = s.amount(f, "1z"), s.amount(f, "11b")
    readings = {earned, earned - w.exempt}  # with and without the pay a treaty exempts: compute/resident_treaty.py
    invested = s.amount(f, "2a") + s.amount(f, "2b") + s.amount(f, "3b") + max(0, s.amount(f, "7a"))

    def within(children: int) -> bool:
        # Without any earned income no step before Worksheet A says stop, and its line 2 is zero.
        return any(eic_in_reach(w.year, x, agi, children, joint=w.joint, invested=invested) for x in (readings if earned else {1}))

    def none(*questions: str) -> dict[str, bool]:
        """No credit: the income decides it, and the answers named."""
        s.blank(f, ["27a"], [*(line(f, n) for n in ("1z", "11b", "2a", "2b", "3b", "7a")), *map(answer, questions)],
                [w.cite("earned_income_credit")])
        return in_us

    none()
    if not w.facts.documents:
        return in_us  # nothing is entered yet, so no income says anything

    possible = [m for m in members if m.qualifying]
    listed = sum(m.has_ssn for m in possible)
    who = [m.decided_by if not m.dependent else f"{m.person}.lived_with_you" for m in members]
    out = {n.params["person"]: f"{n.params['person']}.{n.params['question']}" for n in w.notes if n.code == "not_a_dependent"}

    def below() -> bool:
        return eic_income_below_limit(w.year, agi, listed, joint=w.joint)

    # Step 1, question 4: "Were you or your spouse a nonresident alien for any part of 2025?", and then "Otherwise, stop; you can't
    # take the EIC. Check the box on line 27c" (p. 44). The law asks it of the filer alone (IRC 32(c)(1)(D); Pub. 596 (2025),
    # Rule 4), so it takes no credit away here. Nobody is asked: this uses what is known of the spouse.
    abroad = married and not w.joint and w.says("resident_all_year", "spouse") is False
    # A child who is no dependent can count for this credit. They are asked about once something on the return hangs on it.
    together: list[str] = []  # the answer that leaves a married person without the credit, whoever the child is
    if looked := for_credit(w, members, w.says):
        most = listed + sum(p.row.has_ssn is not False for p in looked if p.open or p.unlisted)
        if any(p.open or p.unlisted for p in looked) and eic_income_below_limit(w.year, agi, most, joint=w.joint):
            valid = all(filer_ssn(w).values())
            unsaid = any(w.says("ssn_valid_for_work", p) is None for p in w.people)
            asks = valid and within(most)
            if asks and married and not w.joint and not w.says("apart_last_six_months") and not w.need("separated_from_spouse"):
                asks, together = False, ["taxpayer.separated_from_spouse"]
            if asks or not below() and not unsaid and (abroad or not valid):  # else no figure, and no box, hangs on them
                looked = for_credit(w, members)
        for p in looked:
            out.pop(p.key, None)
            if p.unlisted:
                possible.append(as_member(w, p))
                if p.kept:
                    w.note("claim_stays_with_you", person=p.key)
            elif not p.open:
                out[p.key] = p.last or f"{p.key}.relation"
        listed = sum(m.has_ssn for m in possible)
    who += [*out.values(), *together]
    if not below():  # Step 1, question 1: no box
        return none(*who)
    if within(listed):
        in_us = {m.person: bool(w.need("lived_with_you_in_us", m.person)) for m in possible}
    # Step 1, question 2
    if not all(filer_ssn(w).values()):
        s.tick(f, "27c")
        return none(*(f"{p}.ssn_valid_for_work" for p in w.people))

    def stop(*questions: str, box: bool = False) -> dict[str, bool]:
        if box or abroad:
            s.tick(f, "27c")
        return none(*questions, *(("spouse.resident_all_year",) if abroad else ()))

    if not within(listed):  # Step 2, or question 3 of Step 5: no box
        return stop(*who)
    children = [m for m in possible if in_us[m.person]]
    for m in children:  # "a valid SSN ... issued on or before the due date of your 2025 return (including extensions)", p. 41
        m.has_ssn = m.has_ssn and w.need("ssn_valid_for_work", m.person) is not False
    count = sum(m.has_ssn for m in children)
    if not children and earned and w.status in ("head_of_household", "qualifying_surviving_spouse") and w.need("unlisted_child"):
        w.refuse("unlisted_child_not_covered")
    if not within(count):
        return stop(*(f"{m.person}.lived_with_you_in_us" for m in possible))
    if not children:  # Step 4: a separate return, or an age outside its range, needs no other answer
        if married and not w.joint:
            return stop(*together)
        if not any(_eic_age(w, p) for p in w.people):
            return stop(*(f"{p}.birth_date" for p in w.people))
    apart = False
    if children:  # Step 3, questions 2 to 6
        if married and not w.joint:
            apart = bool(w.says("apart_last_six_months") or w.need("separated_from_spouse"))
            if not apart:
                return stop("taxpayer.separated_from_spouse")
        if not w.joint and child_of_another(w.check):
            return stop("taxpayer.eic_child_of_another", "taxpayer.eic_other_has_to_file", box=True)
    else:  # Step 4
        home = [w.need("main_home_in_us", p) for p in w.people]
        if False in home or not w.joint and child_of_another(w.check):
            return stop(*(f"{p}.main_home_in_us" for p in w.people),
                        *(() if w.joint else ("taxpayer.eic_child_of_another", "taxpayer.eic_other_has_to_file")), box=True)
        # Question 6, which a joint return skips. The box on 27c is not for this answer.
        if not w.joint and can_be_claimed(w) and dependent_taxpayer(w):
            return stop("taxpayer.claimed_as_dependent", "taxpayer.claimant_has_to_file")
    if earned and w.need("eic_disallowed_before"):
        w.refuse("eic_after_disallowance_not_covered")  # Form 8862, p. 43

    def worked(pay: int, income: int) -> calc.EitcResult:
        # A separate return of spouses who live apart uses the column of every return that is not joint.
        return calc.eitc(pay, income, count, "single" if w.status == SEPARATE else w.status, w.year, invested)

    done, *other = (worked(x, agi) for x in sorted(readings, reverse=True))
    credit = done.eitc
    if any(x.eitc != credit for x in other):
        w.refuse("treaty_exempt_pay_not_settled", about="earned_income_credit")
    if not credit:
        # EIC Worksheet A, p. 46: "If line 2 is zero, ... Check the box on Form 1040 or 1040-SR, line 27c." Line 2 is the table on
        # the earned income. No box is named when only line 5, the table on the adjusted gross income, is zero.
        if abroad or not any(worked(x, x).eitc for x in readings):
            s.tick(f, "27c")
        return in_us
    asked = [answer(f"{p}.{q}") for p in w.people for q in ("birth_date", "ssn_valid_for_work")]
    s.put(f, "27a", credit, "law", "eic_table",
          [line(f, "1z"), line(f, "11b"), *(answer(f"{m.person}.lived_with_you_in_us") for m in children), *asked],
          [done.citation, w.cite("earned_income_credit")])
    if apart:
        s.tick(f, "mfs_hoh_lived_apart")
        if abroad:
            w.note("eic_spouse_was_nonresident")
    if children:
        w.note("schedule_eic_needed")
    for m in children:
        if not m.dependent and not m.released:
            w.note("eic_child_not_listed", person=m.person)
    return in_us
