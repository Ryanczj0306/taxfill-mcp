"""What a tax treaty still gives a U.S. resident who came to study, and what is only said about a treaty.

Read 2026-12-22: Pub. 519 (2025) ch. 9, pp. 66-68; the U.S.-China treaty, Article 20, and its Technical Explanation.

* A resident can claim a student's article only where an exception to the saving clause keeps it. "Some exceptions to the
  saving clause apply to all resident aliens (for example, under the United States-People's Republic of China treaty);
  others apply only to resident aliens who are not lawful permanent residents of the United States (green card holders)".
* The pay stays on Form 1040, line 1a, as Form W-2 has it. The exempt amount goes "in parentheses, on Schedule 1 (Form
  1040), line 8z", with "Exempt income," the country and the article. A student's claim needs no Form 8833.
* Only pay for work done as a student counts, as in :mod:`taxfill_core.compute.nonresident`. Whether the person meets the
  article ("solely for the purpose of his education, training", "only for such period of time as is reasonably necessary")
  is theirs to say: the claim is offered and never made for them.
* Exempt pay is no earned income for the additional child tax credit: "Income excluded under a tax treaty is also excluded
  from the computation of earned income on line 18a" (Instructions for Schedule 8812 (2025), p. 3).
* Three amounts are not settled by what was read, and the claim refuses where one of them would change a figure
  (``treaty_exempt_pay_not_settled``). The earned income credit: the worksheet starts from line 1z with the exempt pay in it
  (Instructions for Form 1040 (2025), p. 42), and Pub. 596 (2025), p. 8, says "Employee pay is earned income only if it is
  taxable". The care credit: Form 2441 limits the cost to earned income. State tax withheld from exempt pay: IRC 265(a)(1)
  allows no deduction for it, and nothing says how a resident divides it.
* A teacher's or researcher's article is not worked. H-1B and O-1 do not say who is one, so that is asked."""
from __future__ import annotations

from decimal import Decimal

from taxfill_core import calc
from taxfill_core.compute import nonresident, shared
from taxfill_core.compute.common import Work
from taxfill_core.compute.engine import Check, money
from taxfill_core.compute.models import ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.sheet import Sheet, answer, box
from taxfill_core.knowledge import list_treaty_countries, load_treaty, normalize_treaty_country

__all__ = ["ANSWERS", "EXEMPT", "QUESTIONS", "check_treaty", "exempt_pay", "not_claimed", "treaty_note", "treaty_state"]

ME, ONE, EXEMPT = "taxpayer", "sched_1", "8z"
CLAIM, TEACHER = "treaty_exemption", "taught_or_researched"
QUESTIONS = (Question(TEACHER, "yes_no", (True, False)),)  # H-1B or O-1: taught or did research at a school in the year
ANSWERS = frozenset({CLAIM, TEACHER, nonresident.STUDENT_WAGES, "student_arrival_in_time"})
_GREEN_CARD_TOO = frozenset({"china"})  # the treaties whose exception reaches every resident: Pub. 519 (2025), p. 66


# ── who ──────────────────────────────────────────────────────────────────────
def _green_card(facts: ReturnFacts) -> bool:
    """A lawful permanent resident in the year. Without a visa on record nothing else makes a resident who is no citizen."""
    if facts.residency.result is None:
        return not facts.residency.citizen and not facts.residency.statuses_in_year
    return bool((facts.residency.result.get("inputs") or {}).get("is_lawful_permanent_resident"))


def _studied(facts: ReturnFacts) -> bool:
    """A student's visa in the year. With a green card all year: the last visa before it was a student's, as far as one is
    on record, and something entered here shows that they still studied."""
    held = nonresident.statuses(facts)
    if held or not _green_card(facts):
        return any(nonresident.as_student(s) for s in held)
    visas = sorted(((facts.residency.result or {}).get("inputs") or {}).get("visa_periods") or (), key=lambda p: str(p["start"]))
    if visas and not nonresident.as_student(str(visas[-1]["status"]).strip().upper()):
        return False
    return any(facts.answers.get(f"{ME}.{q}") for q in ("full_time_student", "education_expenses")) or any(
        d.kind == "1098-T" and d.owner == ME for d in facts.documents)


def treaty_state(facts: ReturnFacts) -> str | None:
    """'student' when a treaty file here exempts an amount of a student's pay and its exception reaches this person;
    'scholar' for a teacher or researcher (J, Q) with an article of that kind; 'country' when the citizenship is missing;
    'unread' for a country without a treaty file here; 'teacher' when there is an article for teachers and researchers and
    the visa (H-1B, O-1) does not say whether the person is one."""
    if facts.residency.citizen:
        return None
    held = nonresident.statuses(facts)
    exchange = any(s.startswith(shared.EXCHANGE) for s in held)
    if facts.residency.country is None:
        return "country" if exchange else None
    country = normalize_treaty_country(facts.residency.country)
    if country not in list_treaty_countries():
        return "unread" if exchange else None
    treaty = load_treaty(country)
    student, teacher = treaty.student, treaty.teacher_researcher
    if student is not None and student.saving_clause_exception and student.compensation_limit and _studied(facts) and (
            shared.student_time(facts) != "past") and (country in _GREEN_CARD_TOO or not _green_card(facts)):
        return "student"
    if teacher is not None and teacher.saving_clause_exception:
        if any(s.startswith(("J-1", "Q-1")) and not nonresident.as_student(s) for s in held):
            return "scholar"
        return "teacher" if any(s.startswith(("H-1B", "O-1")) for s in held) else None
    return None


# ── what is asked and said ───────────────────────────────────────────────────
def check_treaty(c: Check, *, worked: bool) -> None:
    """The return is worked without a claim until the person makes it. ``worked``: the scope writes a student's claim."""
    found = treaty_state(c.facts)
    if found == "country":
        c.need("citizenship")
    elif any(money(d, "1") for d in c.facts.documents if d.kind == "W-2" and d.owner == ME):
        if found in ("student", "scholar"):
            c.offer(CLAIM)
        elif found == "teacher":
            c.offer(TEACHER)
    if c.facts.answers.get(f"{ME}.{CLAIM}") == "claim" and not (worked and found == "student"):
        c.refuse("treaty_time_limit_over" if shared.student_time(c.facts) == "past" else "treaty_claim_not_covered")


def treaty_note(facts: ReturnFacts) -> str | None:
    """What the person reads about a treaty that the figures do not use. A claim nobody decided on yet has the note of its
    question."""
    found, said = treaty_state(facts), facts.answers.get
    if found in ("student", "scholar"):
        return "treaty_exemption_not_claimed" if said(f"{ME}.{CLAIM}") == "do_not_claim" else None
    if found == "teacher":
        return "treaty_teacher_not_checked" if said(f"{ME}.{TEACHER}") else None
    if found is None and facts.residency.country is None and not facts.residency.citizen and _green_card(facts) and _studied(facts) and (
            any(money(d, "1") for d in facts.documents if d.kind == "W-2" and d.owner == ME)):
        return "treaty_green_card_not_checked"  # nobody with a green card all year is asked for the citizenship
    return "treaty_not_checked" if found == "unread" else None


# ── Schedule 1 line 8z ───────────────────────────────────────────────────────
def not_claimed(s: Sheet, facts: ReturnFacts) -> None:
    """The line is blank by the person's answer, so that a return with the amount can be told why."""
    if treaty_state(facts) == "student":
        s.blank(ONE, [EXEMPT], [answer(f"{ME}.{CLAIM}")])


def exempt_pay(w: Work) -> int:
    """Schedule 1 line 8z, and with it Form 1040 line 8. Returns the exempt amount."""
    facts, s = w.facts, w.s
    if treaty_state(facts) != "student" or w.says(CLAIM) != "claim":
        not_claimed(s, facts)
        return 0
    if shared.student_time(facts) == "open":
        nonresident.ask_arrival(w.check)
    paid = shared.boxes(w.docs("W-2", ME), "1")
    earned, told = sum(paid.values(), Decimal(0)), [CLAIM]
    if _green_card(facts) or any(not nonresident.as_student(status) for status in nonresident.statuses(facts)):
        part = w.need(nonresident.STUDENT_WAGES)
        if part is not None and part > earned:
            w.check.add("missing", "facts_contradict", questions=[nonresident.STUDENT_WAGES])
        earned = min(earned, part or Decimal(0))
        told.append(nonresident.STUDENT_WAGES)
    country = facts.residency.country
    done = calc.treaty_benefit(country, "student_wages", earned, year=w.year, resident_alien=True)
    read, cited = [*(box(*key) for key in paid), *(answer(f"{ME}.{q}") for q in told)], [done.citation]
    if not done.exempt_amount:
        s.blank(ONE, [EXEMPT], read, cited)
        return 0
    s.put(ONE, EXEMPT, -done.exempt_amount, "law", "treaty_exemption", read, cited)
    article = load_treaty(country).student.compensation_limit_ref.replace("Art.", "Article")
    w.entries[ONE] = {f"{EXEMPT}.type": f"Exempt income, {country}, {article}"}
    for name in ("9", "10"):
        s.derive(ONE, name)
    s.copy("f1040", "8", ONE, "10")
    if facts.residency.practical_training:
        w.note("treaty_student_work_is_your_position")
    return done.exempt_amount
