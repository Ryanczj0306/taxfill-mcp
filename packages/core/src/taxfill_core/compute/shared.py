"""What every scope does the same way: the checks of the documents, the questions about payments and pay statements, who
can reach a credit, the time a treaty gives a student, the lines that take Form W-2 boxes, the taxes on wages beside
income tax, the deduction for people 65 or older, who is paid a credit (Schedule 3-A), and the last lines of the return.

A rule two scopes need is here once. test_compute_shared.py holds every scope to the document checks."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from taxfill_core import calc, foreign_papers
from taxfill_core.compute import w2
from taxfill_core.compute.engine import ANY_BOX, Check, law, money, source
from taxfill_core.compute.models import FactDocument, Note, Outcome, ReturnFacts
from taxfill_core.compute.questions import SAME_PAPER, is_none
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.compute.years import ESTIMATE_YEARS
from taxfill_core.form_8959 import form_8959
from taxfill_core.knowledge import Citation, list_treaty_countries, load_treaty, normalize_treaty_country
from taxfill_core.schedule_a import ScheduleAParams, _year_rules  # Private in core: 2025's and 2026's are kept in two places.

__all__ = [
    "NO_FIGURES", "PAYMENTS", "SAME_DOCUMENT", "ask_for_w2", "born_65", "boxes", "check_box14_state", "check_box14_told", "check_documents",
    "check_payments", "check_paystubs", "check_savers_credit", "child_of_another", "check_words", "eic_age", "eic_in_reach", "entered", "excess_social_security",
    "foreign_accounts", "main_home_in_us", "no_state_tax", "no_state_tax_notes", "refund_or_owed", "check_state_refund", "item_notes", "refuse_item", "refundable_credits", "sale_day",
        "schedule_a_figures", "senior_deduction", "standard_deduction", "state_tax_boxes", "student_time", "taxes_on_wages",
    "work_authorization",
]

ME = "taxpayer"
EXCHANGE = ("F-1", "J-1", "M-1", "Q-1")

# The questionnaire's answer in words, and the question for its dollars.
PAYMENTS = {
    "estimated_payments": "estimated_tax_paid",
    "prior_year_overpayment_applied": "overpayment_applied",
    "extension": "extension_paid",
}


def _says(facts: ReturnFacts, question: str) -> Any:
    return facts.answers.get(f"{ME}.{question}")


def boxes(documents: Iterable[FactDocument], *names: str) -> dict[tuple[str, str], Decimal]:
    return {(d.id, name): amount for d in documents for name in names if (amount := money(d, name)) is not None}


# ── documents ────────────────────────────────────────────────────────────────
# What makes two forms of one kind and payer the same paper typed twice: the amounts, and the boxes in words that tell two
# papers with the same amounts apart.
SAME_DOCUMENT: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "W-2": (("1", "2", "3", "4", "5", "6"), ()),
    "1042-S": (("2", "7a"), ("1",)),
    "1098-E": (("1",), ()), "1099-G": (("2",), ()),
    "1098-T": (("1", "5"), ()),
    "1099-B": (("1d", "1e", "1g"), ("1a", "1b", "1c")),
    "1099-DIV": (("1a", "1b", "2a", "3", "4", "12"), ()),
    "1099-INT": (("1", "2", "3", "4", "8"), ()),
    "1099-MISC": (("2", "4"), ()),
    foreign_papers.INTEREST: (("interest", "tax_withheld", "highest_balance"), ("country", "currency")),
    foreign_papers.DEPOSIT: (("deposit_amount", "interest_at_end", "tax_withheld"), ("country", "currency", "first_day", "last_day")),
}
NO_FIGURES = frozenset({"1095-B", "1095-C", "paystub", "3921", "3922", "5498"})  # nothing on the return comes from these
# One income on two kinds of form: the income code of a Form 1042-S, and where a Form 1099 has the same income. Wages are
# not here: Form 1042-S holds the treaty-exempt part and Form W-2 the rest, and the two can be equal.
_ALSO_ON_A_1099 = {
    "01": ("1099-INT", ("1", "3")), "29": ("1099-INT", ("1", "3")), "06": ("1099-DIV", ("1a",)),
    "10": ("1099-MISC", ("2",)), "11": ("1099-MISC", ("2",)), "12": ("1099-MISC", ("2",)),
}


def check_documents(check: Check, unused: Iterable[str] = ()) -> None:
    """The same income typed twice is taxed twice, and so is its withholding. A payee has several copies of a Form 1042-S,
    and a payer who changes its mind about the person's status sends both a Form 1099 and a Form 1042-S. Two real documents
    can be alike too, so each pair is asked about. ``unused``: kinds that bring no figure to this return."""
    before: list[FactDocument] = []
    for d in check.facts.documents:
        if d.kind in unused:
            continue
        for other in before:
            if d.owner == other.owner and _one_payer(d, other) and (_same_paper(d, other) or _same_income(d, other)):
                _ask_pair(check, other, d)
        before.append(d)


def _ask_pair(check: Check, one: FactDocument, two: FactDocument) -> None:
    pair = {"documents": [one.id, two.id]}
    asked = {**pair, "question": SAME_PAPER, "person": "+".join(sorted((one.id, two.id)))}
    key = f"{asked['person']}.{SAME_PAPER}"
    said = check.facts.answers.get(key)
    if said == "same":
        check.add("missing", "same_document_entered_twice", **pair)
    elif said != "different":
        if key in check.facts.unknown:
            check.add("unknown", "question_unknown", **asked)
        else:
            check.add("missing", "possible_duplicate_document", **asked)


def _one_payer(d: FactDocument, other: FactDocument) -> bool:
    """A name nobody typed tells no two payers apart."""
    one, two = w2.same_name(d.payer), w2.same_name(other.payer)
    return one == two or not one or not two


def _same_paper(d: FactDocument, other: FactDocument) -> bool:
    if d.kind != other.kind or d.kind not in SAME_DOCUMENT:
        return False
    amounts, words = SAME_DOCUMENT[d.kind]
    return any(money(d, n) for n in amounts) and all((money(d, n) or 0) == (money(other, n) or 0) for n in amounts) and all(
        _said(d, n) == _said(other, n) for n in words)


def _said(d: FactDocument, name: str) -> str:
    raw = str(d.boxes.get(name) or "")
    return read_day(raw) or " ".join(raw.split()).casefold().lstrip("0")


def _same_income(d: FactDocument, other: FactDocument) -> bool:
    """Form 1042-S is in whole dollars ("You must round off cents": its Instructions (2025), p. 24)."""
    if other.kind == "1042-S":
        d, other = other, d
    if d.kind != "1042-S" or not (paid := calc.irs_round(money(d, "2") or 0)):
        return False
    kind, names = _ALSO_ON_A_1099.get(str(d.boxes.get("1") or "").strip().zfill(2), ("", ()))
    return other.kind == kind and any(calc.irs_round(money(other, n) or 0) == paid for n in names)


def read_day(raw: Any) -> str | None:
    """A date as Form 8949's calculator takes it, or VARIOUS or INHERITED. None when it cannot be read."""
    text = str(raw or "").strip()
    if text.upper() in ("VARIOUS", "INHERITED"):
        return text.upper()
    for pattern in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return None


def sale_day(check: Check, d: FactDocument) -> str | None:
    """Form 1099-B, box 1c. A sale of another year belongs on that year's return."""
    day = read_day(d.boxes.get("1c"))
    if day and day[0].isdigit() and date.fromisoformat(day).year != check.facts.year:
        check.refuse("sale_in_another_year", document_id=d.id)
    return day


# ── who can reach a credit or a deduction ────────────────────────────────────
def born_65(year: int, born: date | None) -> bool:
    return born is not None and born < law(year).tax.obbba_schedule_1a.senior_deduction.born_before


def standard_deduction(
    year: int, status: str, old: int, blind: int, *, claimed: bool = False, earned: int = 0,
) -> tuple[int, list[Citation]]:
    """``claimed``: someone can claim the filer, or a spouse on a joint return, as a dependent. The earned income then limits
    the basic amount, and what age and blindness add stays whole (the worksheet for line 12e, lines 2 to 4c)."""
    whole = calc.standard_deduction(status, year, old, blind)
    if not claimed:
        return whole.amount, [whole.citation]
    rule, basic = law(year).credits.dependent_standard_deduction, calc.standard_deduction(status, year).amount
    limited = min(basic, max(rule["least"], earned + rule["added_to_earned_income"]))
    return limited + whole.amount - basic, [Citation.model_validate(rule["citation"]), whole.citation]


def schedule_a_figures(year: int) -> ScheduleAParams:
    return _year_rules(law(year)).params


def eic_in_reach(year: int, earned: int, agi: int, children: int, *, joint: bool = False, invested: int = 0) -> bool:
    """The income leaves an earned income credit possible: Instructions for Form 1040, Lines 27a to 27c, Steps 1, 2 and 5."""
    rule = law(year).credits.earned_income_tax_credit
    top = rule["by_qualifying_children"]["3+" if children > 2 else str(children)][
        "phaseout_complete_mfj" if joint else "phaseout_complete_other"]
    return 0 < earned < top and agi < top and invested <= rule["investment_income_limit"]


def eic_income_below_limit(year: int, agi: int, children: int, *, joint: bool = False) -> bool:
    """Step 1, question 1: line 11b alone. The box on line 27c is named only from question 2 on."""
    return eic_in_reach(year, 1, agi, children, joint=joint)


def eic_age(year: int, born: date | None) -> bool:
    """The age a filer without a qualifying child needs: Step 4."""
    age = law(year).credits.earned_income_tax_credit["childless_age"]
    return born is not None and date.fromisoformat(age["born_after"]) < born < date.fromisoformat(age["born_before"])


_REASONS = {  # of their own: a home that was sold many do not take for income, and half of a partner's pay nobody expects
    "property_sale": "property_sale_not_covered", "registered_partner": "community_property_not_covered"}


def refuse_item(check: Check, item: str) -> None:
    """Refuse a ticked item, unless it leaves the return as it is; then ``item_notes`` has a word on it."""
    if item in _REASONS:
        check.refuse(_REASONS[item])
    elif item != "state_tax_refund" and item not in _HARMLESS:  # ``check_state_refund`` asks about the first
        check.refuse("item_not_covered", item=item)


# "No income is recognized when you exercise an option under an employee stock purchase plan" (Form 3922), nor when an incentive
# option is exercised (IRC 421(a); employer_stock.py refuses where the minimum tax could want it), and a Form 5498 with
# the value of the account and money put into a Roth IRA: "Do not deduct on your income tax return" (its box 10).
INFORMING: dict[str, frozenset[str] | None] = {
    "3921": ANY_BOX, "3922": ANY_BOX,
    "5498": frozenset({"trustee_name", "participant_name", "account_number", "5", "7_ira", "7_roth_ira", "10"}),
}


def _roth_ira(facts: ReturnFacts) -> bool:
    return "roth_ira_contribution" in (facts.answers.get(f"{ME}.other_items") or ()) or any(
        money(d, "10") for d in facts.documents if d.kind == "5498")


_HARMLESS = {"roth_ira_contribution": "roth_ira_changes_nothing", "gift_from_abroad": "form_3520_due"}


def _state_refund(facts: ReturnFacts) -> bool:
    return "state_tax_refund" in (facts.answers.get(f"{ME}.other_items") or ()) or any(
        money(d, "2") for d in facts.documents if d.kind == "1099-G")


def check_state_refund(check: Check) -> None:
    """"None of your refund is taxable if, in the year you paid the tax, you ... didn't itemize deductions" (Instructions for
    Form 1040 (2025), p. 88). A nonresident with state tax nearly always did."""
    if _state_refund(check.facts) and check.need("itemized_refund_year"):
        check.refuse("item_not_covered", item="state_tax_refund")


def _shares_left(facts: ReturnFacts) -> bool:
    from taxfill_core.compute.employer_stock import all_sold  # it reads days with this module

    return any(d.kind == "3922" and not all_sold(facts, d) for d in facts.documents)


def item_notes(facts: ReturnFacts) -> list[Note]:
    """Gifts from abroad: "More than $100,000 from a nonresident alien individual or a foreign estate" (Instructions for Form
    3520 (Rev. December 2025), p. 2), of a U.S. person only."""
    ticked = facts.answers.get(f"{ME}.other_items") or ()
    out = [code for item, code in _HARMLESS.items() if item in ticked and (item != "gift_from_abroad" or facts.form == "1040")]
    out += ["roth_ira_changes_nothing"] if _roth_ira(facts) and "roth_ira_changes_nothing" not in out else []
    out += ["espp_purchase_not_taxed"] if _shares_left(facts) else []
    out += ["state_refund_not_taxed"] if _state_refund(facts) else []
    return [Note(code=code) for code in out]


def child_of_another(check: Check) -> bool | None:
    """Step 3 question 6 and Step 4 question 5 of the earned income credit, with "Check No if the other person isn't required to
    file, and isn't filing" or files only for a refund of withheld or estimated tax (Instructions for Form 1040 (2025), p. 42)."""
    child = check.need("eic_child_of_another")
    return check.need("eic_other_has_to_file") if child else child


def check_savers_credit(check: Check, documents: Iterable[FactDocument], person: str, agi: int) -> None:
    """Form 8880 is not worked: refuse when it would give a credit. The caller knows whether any tax is left for it."""
    rule, born = law(check.facts.year).credits.savers_credit, check.facts.answers.get(f"{person}.birth_date")
    saved = _roth_ira(check.facts) or any((a or 0) > 0 for d in documents if d.owner == person for _, code, a in w2.box12(d) if code in w2.DEFERRALS)
    if saved and born and agi <= rule["agi_limit"][check.facts.filing_status] and (
            born <= date.fromisoformat(rule["not_born_after"])):
        if check.need("full_time_student", person) is False:
            can_be = check.facts.answers.get(f"{person}.claimed_as_dependent")
            if not can_be or check.need("claimed_on_another_return", person) is False:
                check.refuse("savers_credit_may_be_due")


def student_time(facts: ReturnFacts) -> str | None:
    """The years a treaty counts from the arrival of a student: 'past' when they are over, 'open' when the arrival for this
    stay is not clear, None when they are running or the treaty counts none.

    U.S.-Korea convention, Art. 21(1): "for a period not exceeding 5 taxable years from the date of his arrival", and Art.
    21(4) for a stay as a teacher and a student together. The year of arrival is the first. An earlier entry for another
    reason, or a year away, can mean a later arrival, and only the person knows it."""
    country = facts.residency.country and normalize_treaty_country(facts.residency.country)
    if country not in list_treaty_countries() or (student := load_treaty(country).student) is None:
        return None
    if student.time_limit_taxable_years is None:
        return None
    oldest = facts.year - student.time_limit_taxable_years + 1  # an arrival in this year or later still counts
    given = (facts.residency.result or {}).get("inputs") or {}
    periods = sorted((p for p in given.get("visa_periods") or () if str(p["start"]) <= f"{facts.year}-12-31"),
                     key=lambda p: str(p["start"]))
    first = str(given.get("first_us_entry") or (periods[0]["start"] if periods else ""))
    if first and int(first[:4]) >= oldest:
        return None
    if (said := facts.answers.get(f"{ME}.student_arrival_in_time")) is not None:
        return None if said else "past"
    start = _since(periods)
    if not first or start is None or int(start[:4]) >= oldest:
        return "open"
    days = {int(y): n for y, n in (given.get("days_by_year") or {}).items()}
    return "open" if any(days.get(y) == 0 for y in range(int(max(start, first)[:4]), facts.year)) else "past"


def _since(periods: list[dict[str, Any]]) -> str | None:
    """Since when the person has held F, J, M or Q status without a break."""
    start: str | None = None
    for p in reversed(periods):
        if not str(p["status"]).strip().upper().startswith(EXCHANGE):
            if start is not None:
                break
            continue  # a later status in the same year
        if start is not None and p.get("end") and (
                date.fromisoformat(str(p["end"])) + timedelta(days=1) < date.fromisoformat(start)):
            break
        start = str(p["start"])
    return start


# ── questions ────────────────────────────────────────────────────────────────
def check_words(check: Check, words: str, dollars: str) -> Any:
    """The dollars of an answer in words: none when the words say so, else the amount question."""
    said, amount = _says(check.facts, words), _says(check.facts, dollars)
    if amount is not None:
        if amount and is_none(said):
            check.add("missing", "facts_contradict", questions=[words, dollars])
        return amount
    if said is None:
        check.need(words)
    elif not is_none(said):
        check.need(dollars)
    return None


def check_payments(check: Check) -> None:
    for words, dollars in PAYMENTS.items():
        check_words(check, words, dollars)


def foreign_accounts(check: Check) -> bool | None:
    """Whether there were accounts abroad. "I don't know" leaves a report open (FinCEN Form 114, Schedule B line 7a) and not the
    figures: what such an account paid is asked by itself (foreign_interest.not_known). None: not known."""
    if f"{ME}.foreign_accounts" in check.facts.unknown:
        return check.offer("foreign_accounts")
    return check.need("foreign_accounts")


def ask_for_w2(check: Check, *, job: bool = False) -> None:
    """No Form W-2 is among the documents. Only the person knows whether one is missing or there never was one; without pay
    on a Form W-2 there is nothing here to work on. Before the employers send the forms "no" would be everybody's answer, so
    the question is then about the job, and a pay stub will do (compute/paystubs.py). ``job``: ask about the job after a "no" to
    the form too. A nonresident without wages subject to withholding files by June 15 (IRC 6072(c)), and a form that never
    came does not say that there were no wages."""
    early = check.facts.year in ESTIMATE_YEARS
    found = check.need("any_job" if early else "any_w2")
    if found and early:
        check.add("missing", "pay_paper_missing", year=check.facts.year)
    elif found:
        check.add("missing", "document_missing", document_kind="W-2", owner=ME)
    elif found is False and (early or not job or check.need("any_job") is not None):
        check.refuse("pay_without_w2_not_covered")


def check_paystubs(check: Check) -> None:
    """A pay statement of an employer without a Form W-2 from it: that form is still to come."""
    for d in check.facts.documents:
        if d.kind == "paystub" and w2.same_name(d.payer):
            mine = [x for x in check.facts.documents if x.kind == "W-2" and x.owner == d.owner]
            if w2.same_name(d.payer) not in w2.by_employer(mine):
                check.add("missing", "document_missing", document_kind="W-2", owner=d.owner)


def work_authorization(s: Sheet, form: str, check: Check, people: Iterable[str]) -> None:
    """Page 1 from 2026 on: "At the time you file your return, are you, and your spouse if filing jointly, a U.S. citizen,
    U.S. national, or an alien lawfully authorized to work in the U.S.?" No amount depends on it, so it may stay open."""
    for person in people:
        name = "citizen_or_work_authorized" + ("" if form == "f1040nr" else ".you" if person == ME else ".spouse")
        if s.prints(form, f"{name}.yes") and (said := check.offer("citizen_or_work_authorized", person)) is not None:
            s.tick(form, f"{name}.{'yes' if said else 'no'}")


def main_home_in_us(check: Check, people: Iterable[str]) -> bool:
    """The box beside the address on page 1: "Check here if your main home, and your spouse's if filing a joint return, was in the
    U.S. for more than half of 2025." No amount hangs on the box, so it may stay open. One "no" settles it for both."""
    people = list(people)
    if any(check.facts.answers.get(f"{p}.main_home_in_us") is False for p in people):
        return False
    return all([check.offer("main_home_in_us", p) for p in people])  # a list: each of them is offered


def check_box14_told(check: Check, documents: list[FactDocument]) -> None:
    """Box 14 told in words, and on no entered form."""
    if f"{ME}.w2_box14" in check.facts.unknown or not is_none(_says(check.facts, "w2_box14") or "none"):
        if not any(d.boxes.get("14a") for d in documents):
            for d in documents:
                check.need_box(d, "14a")


def check_box14_state(check: Check, documents: list[FactDocument]) -> None:
    """Asked only where state tax is deducted: the same letters are a state's fund here and a private plan there. A row of
    another state than the one in box 15 has to say so itself ("NJ DI")."""
    for d in documents:
        unclear = {name for name, kind, _ in w2.state_rows(d) if kind == w2.UNCLEAR}
        if "19" in unclear:
            check.need_box(d, "20")
        if "14a" in unclear:
            if d.boxes.get("15_state"):
                check.refuse("box_14_not_covered", document_id=d.id, box="14a")
            else:
                check.need_box(d, "15_state")


# ── lines ────────────────────────────────────────────────────────────────────
def entered(s: Sheet, facts: ReturnFacts, form: str, name: str, questions: tuple[str, ...]) -> None:
    found = {f"{ME}.{q}": amount for q in questions if (amount := _says(facts, q))}
    if found:
        s.put(form, name, calc.irs_round(sum(found.values(), Decimal(0))), "answer", "entered",
              [answer(key) for key in found], [source(facts.year, "payments")])


def state_tax_boxes(documents: list[FactDocument]) -> dict[tuple[str, str], Decimal]:
    """State and local income tax withheld in the year, the funds of a state for disability, leave and unemployment included."""
    out: dict[tuple[str, str], Decimal] = {}
    for d in documents:
        for name, kind, amount in w2.state_rows(d):
            if kind in (w2.FUND, w2.UNCLEAR):
                out[d.id, name] = out.get((d.id, name), Decimal(0)) + amount
    return out


_NO_STATE_TAX = {w2.PLAN: "voluntary_plan_not_deducted", w2.FLAT: "flat_local_tax_not_deducted", w2.WA_CARES: "wa_cares_not_deducted",
                 w2.NEW_YORK: "new_york_insurance_not_deducted"}


def no_state_tax(documents: list[FactDocument]) -> list[tuple[str, FactDocument, str, Decimal]]:
    """(kind, document, box, amount) of what looks like state income tax on a Form W-2 and is not deducted as one."""
    return [(kind, d, name, amount) for d in documents for name, kind, amount in w2.state_rows(d) if kind in _NO_STATE_TAX]


def no_state_tax_notes(documents: list[FactDocument]) -> list[Note]:
    """One for each kind in a box: two rows of New York's insurance are one thing to read."""
    found: dict[tuple[str, str, str], Decimal] = {}
    for kind, d, name, amount in no_state_tax(documents):
        found[kind, d.id, name] = found.get((kind, d.id, name), Decimal(0)) + amount
    return [Note(code=_NO_STATE_TAX[kind], params={"document_id": id_, "box": name, "amount": calc.irs_round(amount)})
            for (kind, id_, name), amount in found.items()]


def _additional_medicare(facts: ReturnFacts, documents: list[FactDocument], status: str) -> Any:
    """Form 8959's result, or None when there is no form to file.

    Instructions for Form 8959 (2025), Who Must File, p. 1: box 5 of one Form W-2 over $200,000, or the total over the
    threshold of the filing status. Below both, the form is used only when the employers withheld more than 1.45%:
    lines 19 and 21 are each rounded, and their rounding alone is no withholding to claim."""
    if not documents:
        return None
    done = form_8959(status, facts.year, w2s=w2.medicare_rows(documents))
    if not done.file_required:
        return None
    rule = law(facts.year).tax.additional_medicare_tax
    wages = list(boxes(documents, "5").values())
    total = sum(wages, Decimal(0))
    if any(x > rule.single_w2_filing_trigger for x in wages) or total > done.threshold:
        return done
    withheld = sum((Decimal(r["box6"]) + Decimal(r["uncollected_medicare"]) for r in w2.medicare_rows(documents)), Decimal(0))
    return done if withheld - total * rule.regular_medicare_withholding_rate > 1 else None


def taxes_on_wages(s: Sheet, facts: ReturnFacts, documents: list[FactDocument], status: str | None = None) -> int:
    """Additional Medicare Tax and uncollected Social Security and Medicare tax, on Schedule 2. Returns Form 8959 line 24,
    the withholding it moves to line 25c. ``status``: whose threshold counts, where it is not that of the filing status."""
    done = _additional_medicare(facts, documents, status or facts.filing_status)
    if done is not None:
        _write_8959(s, documents, done)
        if s.amount("f8959", "for_schedule_2"):
            s.copy("sched_2", "medicare_on_wages", "f8959", "for_schedule_2")
    elif documents:
        form = "f8959"
        s.blank(form, ["*"], [line(form, "1")])
        for name, read in (("1", "5"), ("19", "6")):
            s.blank(form, [name], [box(*key) for key in boxes(documents, read)])
        s.blank("sched_2", ["medicare_on_wages"], [line(form, "for_schedule_2")])
        s.blank("f1040" if facts.form == "1040" else "f1040nr", ["25c"], [line(form, "24")])
    if uncollected := w2.box12_amounts(documents, w2.UNCOLLECTED):
        s.add_boxes("sched_2", "uncollected", uncollected, [source(facts.year, "uncollected_tax")])
    return done.additional_medicare_withholding if done is not None else 0


def _write_8959(s: Sheet, documents: list[FactDocument], done: Any) -> None:
    """The calc module's own lines, with where each one came from."""
    form = "f8959"
    read = {"1": [box(*key) for key in boxes(documents, "5")],
            "19": [box(*key) for key in (*boxes(documents, "6"), *w2.box12_amounts(documents, w2.UNCOLLECTED_MEDICARE))]}
    for name, amount in done.lines.items():
        if name in read:
            s.put(form, name, amount, "document", "sum_boxes", read[name], done.citations)
        elif name == "5":
            s.put(form, name, amount, "law", "fixed_amount", (), done.citations)
        elif s.derive(form, name) != amount:
            raise ValueError(f"Form 8959 line {name}: form_8959 and the printed arithmetic differ")


def senior_deduction(s: Sheet, year: int, seniors: Iterable[str], part: Any) -> None:
    """Schedule 1-A Part V, from ``calc``'s own part."""
    a, rule = "sched_1a", law(year).tax.obbba_schedule_1a.senior_deduction
    citation = Citation(source="IRC 151(d)(5)(C) (deduction for seniors)", url="https://uscode.house.gov/us/usc/t26/s151/")
    whole = rule.amount_per_qualifying_individual
    income, threshold, over, reduction, each = (f"seniors_{n}" for n in ("income", "threshold", "over", "cut", "each"))
    s.copy(a, income, a, "3")
    s.put(a, threshold, part.magi_threshold, "law", "fixed_amount", (), [citation])
    # "Subtract line 32 from line 31. If zero or less, enter $6,000 on line 35" (2025)
    if part.magi_excess > 0:
        s.put(a, over, part.magi_excess, "calculation", "subtract", [line(a, income), line(a, threshold)])
        cut = calc.irs_round(part.magi_excess * Decimal(str(rule.phaseout.rate)))
        s.put(a, reduction, cut, "calculation", "multiply", [line(a, over)], [citation])
        s.put(a, each, max(0, whole - cut), "calculation", "subtract_not_below_zero", [line(a, reduction)], [citation])
    else:
        s.put(a, each, whole, "law", "fixed_amount", [line(a, income), line(a, threshold)], [citation])
    for person, name in ((ME, "seniors_you"), ("spouse", "seniors_spouse")):
        if person in seniors:  # and whose birth date it hangs on
            s.put(a, name, s.amount(a, each), "calculation", "copy", [line(a, each), answer(f"{person}.birth_date")])
    s.derive(a, "seniors_left")


def excess_social_security(s: Sheet, facts: ReturnFacts, documents: list[FactDocument], people: Iterable[str]) -> list[Note]:
    """Schedule 3 line 11: Social Security tax past the year's most, each person against their own limit. What one
    employer took too much is the employer's to give back (Instructions for Form 1040, p. 117) and only a note.

    "If you have to add two or more amounts to figure the amount to enter on a line, include cents when adding the amounts and
    round off only the total" (Instructions for Form 1040 (2025), p. 23)."""
    total, read, cited, notes = Decimal(0), [], [], []
    for person in people:
        groups = w2.by_employer([d for d in documents if d.owner == person])
        taxed = {name: sum(boxes(group, "4").values(), Decimal(0)) for name, group in groups.items()}
        if not taxed:
            continue
        done = calc.excess_ss([str(a) for a in taxed.values()], facts.year)
        notes += [Note(code="one_employer_withheld_too_much_social_security", params={"document_id": group[0].id})
                  for name, group in groups.items() if taxed[name] > done.max_withholding]
        excess = max(Decimal(0), done.counted_total - done.max_withholding) if len(taxed) > 1 else Decimal(0)
        if excess:
            total += excess
            read += [box(*key) for group in groups.values() for key in boxes(group, "4")]
            cited = [done.citation]
    if total := calc.irs_round(total):
        s.put("sched_3", "11", total, "document", "excess_social_security", read, cited)
    return notes


def refundable_credits(s: Sheet, form: str, check: Check, notes: list[Note]) -> None:
    """The refundable credits and the payments of Schedule 3 together: line 32, or 32a to 32c where Schedule 3-A can hold
    back a part."""
    # Form 1040-NR has no line 27a, and its line 29 is tax paid with Form 1040-C.
    to_a_person = any(s.amount(form, name) for name in (("27a", "28", "29", "30") if form == "f1040" else ("28", "30")))
    if not to_a_person and not s.amount(form, "31"):
        return
    s.derive(form, "credits")
    if to_a_person and s.prints(form, "credits_held_back") and not check.problems:  # with one, the lines it reads may still change
        _schedule_3a(s, form, check, notes)


def _schedule_3a(s: Sheet, form: str, check: Check, notes: list[Note]) -> None:
    """What is left of the four credits after the income tax is a federal public benefit. It is paid only to somebody who
    is a U.S. citizen, a U.S. national or a qualified alien (8 U.S.C. 1641) on the day the return is filed, and on a joint
    return one of the two is enough: Treas. Reg. 1.32-4(b) to (e)."""
    a, question = "sched_3a", "citizen_or_qualified_alien"
    if form == "f1040":
        s.copy(a, "1a", form, "credits")
        s.copy(a, "1b", form, "31")
        s.put(a, "2", s.amount(a, "1a") - s.amount(a, "1b"), "calculation", "subtract", [line(a, "1a"), line(a, "1b")])
    else:  # "If you are filing Form 1040-NR ... enter -0-", and "add Form 1040-NR, lines 28 and 30": 30, adoption, is not worked
        for name in ("1a", "1b"):
            s.put(a, name, 0, "law", "fixed_amount", (), [law(s.year).federal_public_benefit.citation])
        s.copy(a, "2", form, "28")
    s.copy(a, "3", form, "total_tax")
    s.copy(a, "4", "sched_2", "employment_taxes")
    s.derive(a, "5")
    benefit = s.derive(a, "6")
    s.tick(a, "6.yes" if benefit else "6.no")
    if benefit:
        s.tick(a, "7.yes")  # "Do you want to receive your federal public benefit?"
        paid = check.need(question)
        if f"{ME}.{question}" in check.facts.unknown:
            check.add("unknown", "federal_public_benefit_undecided", amount=benefit)
        s.tick(a, "8.yes" if paid else "8.no")
        s.put(a, "8", 0 if paid else benefit, "law", "federal_public_benefit", [line(a, "6"), answer(f"{ME}.{question}")],
              [law(s.year).federal_public_benefit.citation])
        if not paid:
            notes.append(Note(code="federal_public_benefit_not_paid", params={"amount": benefit}))
    s.copy(form, "credits_held_back", a, "8" if benefit else "6")


def refund_or_owed(s: Sheet, form: str) -> Outcome:
    """Lines 34, 35a and 37. The one that is zero stays blank."""
    refund, owed = s.derive(form, "34"), s.derive(form, "37")
    for name, amount in (("34", refund), ("37", owed)):
        if not amount:
            del s.forms[form][name]
    if refund:
        s.derive(form, "35a")
    return Outcome(kind="refund" if refund else "owed" if owed else "even", amount=refund or owed)


def underpayment_notes(s: Sheet, form: str, outcome: Outcome) -> list[Note]:
    """Of a penalty that nobody worked out. None can come under $1,000 owed, or when 90% of this year's tax was withheld: Form
    2210 (2025), lines 1 to 7, and its instructions for lines 3 and 6. Last year's tax could rule it out too, and is not known
    here."""
    rule, excess = law(s.year).tax.estimated_tax_safe_harbor, s.amount("sched_3", "11")
    withheld = sum(s.amount(form, line) for line in ("25d", "25e", "25f", "25g")) + excess
    credits = s.amount(form, "credits") - s.amount("sched_3", "10") - excess
    if outcome.kind != "owed" or outcome.amount < rule.underpayment_de_minimis or (
            withheld >= rule.current_year_pct * (s.amount(form, "total_tax") - credits)):
        return []
    return [Note(code="underpayment_penalty_not_figured")]  # line 38
