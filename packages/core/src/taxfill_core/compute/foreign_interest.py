"""Interest from banks abroad, on no U.S. form: from the amounts of the accounts to line 2b, Schedule B and the two reports.

"you must report income from sources outside the United States ... whether or not you receive a Form W-2 ... or Form 1099 from
the foreign payer" (Pub. 525 (2025), p. 2). A nonresident does not (IRC 872(a), 862(a)(1)). Covered is interest of accounts and
deposits. Funds, structured deposits, insurance and the like have rules of their own and refuse, however small they are.

* Dollars: the amount before the tax abroad, divided by the yearly average rate (foreign_papers.py). Each bank with cents, and
  only the sum rounded: "include cents when adding the amounts and round off only the total" (Instructions for Form 1040 (2025), p. 23).
* A deposit for more than a year that pays at the end: a part of the interest is income of each year, at a constant yield (IRC
  1272(a)(1); 26 CFR 1.1272-1(b)(1), 1.1275-1(d)).
* A year with two residencies: the day of the credit decides, not the days it was earned in (Pub. 519 (2025), p. 45; 26 CFR
  1.871-13(b)). Nothing is divided by days.
* Balances decide two reports and no line but Schedule B's Part III: FinCEN Form 114 (31 CFR 1010.350, 1010.306(c)), a person's
  own, and Form 8938, which goes with the return (Instructions for Form 8938 (Rev. November 2021), p. 2).

Read 2026-12-24: the texts named here; Schedule B (2025) and its instructions; IRC 904(j)(2)(A) and (3)(A)(ii); 26 CFR 1.6049-5."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from taxfill_core import calc, foreign_papers
from taxfill_core.compute import joint_choice
from taxfill_core.compute.engine import money
from taxfill_core.compute.models import FactDocument, Note, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.w2 import same_name
from taxfill_core.foreign_papers import DEPOSIT, KINDS, Rates
from taxfill_core.knowledge import Citation

if TYPE_CHECKING:
    from taxfill_core.compute.common import Work

__all__ = ["ANSWERS", "DOCUMENTS", "QUESTIONS", "Abroad", "accounts", "countries", "dollars", "income", "nonresident_notes", "papers", "payer", "yearly_parts"]

PRODUCTS, ALL_ENTERED, LEFT_OUT = "foreign_account_products", "foreign_accounts_all_entered", "foreign_interest_left_out"
CHECKED, CREDITS, EARLY, EARLIER = "foreign_interest_checked", "interest_credits", "deposit_ended_early", "deposit_earlier_years"
_YES_NO = (True, False)
QUESTIONS = (
    # What the income of the accounts is. "Not sure" counts as no deposit.
    Question(PRODUCTS, "choice", ("bank_interest",), ("bank_interest", "something_else", "recurring_deposit", "not_sure")),
    Question(ALL_ENTERED, "yes_no", _YES_NO, without="foreign_accounts_may_be_missing"),  # also the accounts without interest
    # Beside much money and next to no interest: something that is not entered yet.
    Question(LEFT_OUT, "yes_no", (False,), without="foreign_interest_looks_low"),
    # Each about one entry; the person is its id.
    Question(CHECKED, "yes_no", (True,), without="foreign_interest_looks_high"),
    Question(CREDITS, "credits", ([],)),  # the interest by the day of each credit, in a year with two residencies
    Question(EARLY, "yes_no", (False,)),  # or bought from somebody, or sold
    Question(EARLIER, "choice", ("declared",), ("declared", "not_declared", "not_resident_then")),
)
ANSWERS = frozenset({"foreign_accounts", "foreign_account_income", "foreign_accounts_over_10000", *(q.id for q in QUESTIONS)})
DOCUMENTS = {kind: frozenset(b.key for b in spec.boxes) for kind, spec in foreign_papers.SPECS.items()}

FBAR_OVER = 10_000                    # "exceeding $10,000", 31 CFR 1010.306(c): exactly that much is not over
_FORM_8938 = {True: (100_000, 150_000), False: (50_000, 75_000)}  # joint return or not: on December 31, on any day
_LOW, _HIGH = Decimal("0.001"), Decimal("0.1")   # of the highest balance. In no text: they bring up a question and change no figure
_CHANGED = 5_000                      # dollars: a rise of 4% then makes the $200 of IRC 988(e)(2)
_TREATY = {"china": 10, "india": 15}  # percent of the interest that country may keep: Article 10(2); Article 11(2)(b)
_CENT = Decimal("0.01")
_LONG = Citation(source="26 CFR 1.1272-1(b)(1): interest at the end of more than a year is income of each year",
                 url="https://www.ecfr.gov/current/title-26/section-1.1272-1")


@dataclass
class _Account:
    document: FactDocument
    highest: int | None   # dollars, rounded up
    year_end: int | None


@dataclass
class Abroad:
    """What the entries give. ``amounts``: the taxed interest in dollars with cents, by the box it comes from."""

    papers: list[FactDocument] = field(default_factory=list)
    amounts: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    credited: Decimal = Decimal(0)  # in the whole year, taxed or not
    held: list[_Account] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)

    @property
    def rows(self) -> list[tuple[FactDocument, dict[tuple[str, str], Decimal]]]:
        """Schedule B, line 1: a row for each bank in each country, whatever the number of its accounts."""
        out: dict[tuple[str, str], tuple[FactDocument, dict[tuple[str, str], Decimal]]] = {}
        for d in self.papers:
            if mine := {key: a for key, a in self.amounts.items() if key[0] == d.id and a}:
                name = same_name(d.payer) or d.id, str(d.boxes.get("country", "")).casefold()
                out.setdefault(name, (d, {}))[1].update(mine)
        return list(out.values())

    @property
    def tax_withheld(self) -> bool:
        return any(money(d, "tax_withheld") for d in self.papers)


def papers(facts: ReturnFacts) -> list[FactDocument]:
    return [d for d in facts.documents if d.kind in KINDS]


def payer(d: FactDocument) -> str:
    """As Schedule B names it: the bank and, in brackets, the country."""
    return f"{d.payer.strip()} ({d.boxes['country']})"


def nonresident_notes(facts: ReturnFacts) -> list[Note]:
    """"gross income includes only" what is from the U.S. or belongs to a business there (IRC 872(a)), and only citizens and
    residents send an FBAR (31 CFR 1010.350(b))."""
    abroad = papers(facts) or facts.answers.get("taxpayer.foreign_accounts")
    return [Note(code="foreign_interest_not_taxed_here")] if abroad else []


def countries(facts: ReturnFacts) -> list[str]:
    """For Schedule B, line 7b: where the accounts are that belong on an FBAR. Empty while not all of them are entered."""
    if not facts.answers.get(f"taxpayer.{ALL_ENTERED}"):
        return []
    none = joint_choice.only_by_choice(facts.by_choice) if facts.by_choice is not None else []
    return list(dict.fromkeys(str(d.boxes["country"]) for d in papers(facts) if d.owner not in none))


def dollars(notes: Iterable[Note]) -> dict[str, Decimal]:
    """The taxed interest of each entry with cents, as the notes of a finished return have it."""
    return {n.params["document_id"]: (Decimal(n.params["foreign"]) / Decimal(n.params["rate"])).quantize(_CENT, ROUND_HALF_UP)
            for n in notes if n.code in ("foreign_interest_counted", "long_deposit_part")}


# ── the interest ─────────────────────────────────────────────────────────────
def income(w: Work, since: date | None = None) -> Abroad:
    """``since``: the first day as a resident, in a year that began as a nonresident."""
    found = Abroad(papers=papers(w.facts))
    for d in found.papers:
        if (word := foreign_papers.fund_word(d.payer)) is not None:
            w.refuse("foreign_entry_names_a_fund", document_id=d.id, word=word)
        missing = [b.key for b in foreign_papers.SPECS[d.kind].boxes if b.required and b.key != "highest_balance" and not d.boxes.get(b.key)]
        for name in (*(() if d.payer.strip() else ("payer_name",)), *missing):
            w.check.need_box(d, name)
        currency = str(d.boxes.get("currency") or "")
        rate = foreign_papers.rates(currency, w.year) if currency else None
        negative = [name for name in DOCUMENTS[d.kind] if name not in _WORDS and (money(d, name) or 0) < 0]
        for name in negative:
            w.refuse("negative_amount", document_id=d.id, box=name)
        if missing or negative or rate is None:
            continue
        (_deposit if d.kind == DEPOSIT else _interest)(w, d, rate, since, found)
        if currency != "USD":
            found.citations = [foreign_papers.WORLDWIDE, foreign_papers.citations(w.year)[0]]
    if found.amounts and not found.citations:
        found.citations = [foreign_papers.WORLDWIDE]
    if any(a.document.kind == DEPOSIT and (a.document.id, "interest_at_end") in found.amounts for a in found.held):
        found.citations.append(_LONG)
    return found


_WORDS = frozenset({"payer_name", "country", "currency", "first_day", "last_day"})


def _shown(amount: Decimal) -> str:
    return f"{amount.quantize(_CENT, ROUND_HALF_UP):.2f}"


def _interest(w: Work, d: FactDocument, rate: Rates, since: date | None, found: Abroad) -> None:
    whole, kept = money(d, "interest") or Decimal(0), money(d, "tax_withheld") or Decimal(0)
    if kept > whole:
        w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["interest", "tax_withheld"])
    highest, year_end = money(d, "highest_balance"), money(d, "balance_december_31")
    if highest is not None and year_end is not None and year_end > highest:
        w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["highest_balance", "balance_december_31"])
    found.held.append(_Account(d, None if highest is None else rate.balance(highest), None if year_end is None else rate.balance(year_end)))
    if highest is not None and whole > highest * _HIGH:
        if w.check.offer(CHECKED, d.id) is False:
            w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["interest", "highest_balance"])
    found.credited += rate.income(whole)
    counted = whole
    if since is not None and whole:
        credits = w.need(CREDITS, d.id)
        if credits is None:
            return
        if sum((Decimal(c["amount"]) for c in credits), Decimal(0)) != whole or any(
                date.fromisoformat(c["day"]).year != w.year for c in credits):
            return w.check.add("missing", "interest_credits_differ", document_id=d.id)
        taxed = [c for c in credits if date.fromisoformat(c["day"]) >= since]
        counted = sum((Decimal(c["amount"]) for c in taxed), Decimal(0))
        w.note("foreign_interest_in_two_parts", document_id=d.id, since=since.isoformat(), currency=str(d.boxes["currency"]),
               counted=taxed, not_counted=[c for c in credits if c not in taxed])
    dollars = rate.income(counted)
    if counted:
        found.amounts[d.id, "interest"] = dollars
        w.note("foreign_interest_counted", document_id=d.id, foreign=_shown(counted), currency=str(d.boxes["currency"]),
               rate=str(rate.average), dollars=calc.irs_round(dollars), provisional=rate.provisional, country=str(d.boxes["country"]))
    if kept:
        percent = _TREATY.get(str(d.boxes["country"]).casefold())
        most = None if percent is None else min(kept, counted * percent / 100)
        w.note("foreign_bank_tax_not_credited", document_id=d.id, taken_off=calc.irs_round(rate.income(kept)), percent=percent,
               at_most=None if most is None else calc.irs_round(rate.income(most)))


# ── a deposit for more than one year ─────────────────────────────────────────
def _anniversary(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # February 29
        return date(day.year + years, 3, 1)


def yearly_parts(amount: Decimal, interest: Decimal, first: date, last: date) -> dict[int, Decimal]:
    """The interest by calendar year. "the rate is constant over the term" and compounded once a year; within a year of the
    deposit it is counted by days (26 CFR 1.1272-1(b)(1)(i) to (iii)). The last part is what is left, so they add up exactly."""
    full = 0
    while _anniversary(first, full + 1) <= last:
        full += 1
    rest = last - _anniversary(first, full)
    length = full + Decimal(rest.days) / Decimal((_anniversary(first, full + 1) - _anniversary(first, full)).days)
    growth = ((amount + interest) / amount) ** (1 / length)

    def earned(day: date) -> Decimal:
        """All of the interest up to the beginning of a day."""
        if day <= first:
            return Decimal(0)
        if day >= last:
            return interest
        n = 0
        while _anniversary(first, n + 1) <= day:
            n += 1
        start, end = _anniversary(first, n), _anniversary(first, n + 1)
        base = amount * growth ** n
        if end > last:  # the short piece at the end: what is left, by its own days
            step, end = amount + interest - base, last
        else:
            step = base * (growth - 1)
        return (base - amount + step * (day - start).days / (end - start).days).quantize(_CENT, ROUND_HALF_UP)

    return {year: earned(date(year + 1, 1, 1)) - earned(date(year, 1, 1)) for year in range(first.year, last.year + 1)}


def _deposit(w: Work, d: FactDocument, rate: Rates, since: date | None, found: Abroad) -> None:
    amount, interest = money(d, "deposit_amount") or Decimal(0), money(d, "interest_at_end") or Decimal(0)
    days = {name: foreign_papers.read_day(str(d.boxes[name])) for name in ("first_day", "last_day")}
    for name, day in days.items():
        if day is None:
            w.check.add("missing", "box_not_readable", document_id=d.id, box=name)
    first, last = days["first_day"], days["last_day"]
    if first is None or last is None:
        return
    if last <= first or not amount:
        return w.check.add("missing", "facts_contradict", document_id=d.id,
                           boxes=["first_day", "last_day"] if last <= first else ["deposit_amount"])
    if first.year > w.year or last.year < w.year:
        return w.check.add("missing", "deposit_of_another_year", document_id=d.id)
    ends = last.year == w.year
    found.held.append(_Account(d, rate.balance(amount + interest if ends else amount), rate.balance(Decimal(0) if ends else amount)))
    if w.need(EARLY, d.id):
        return w.refuse("deposit_ended_early_not_covered", document_id=d.id, person=d.id)
    full = last.year - first.year - (_anniversary(first, last.year - first.year) > last)
    # Not spread: a term of one year or less (IRC 1272(a)(2)(C)), or less than 0.25% of the end amount for each full year (1273(a)(3)).
    spread = last > _anniversary(first, 1) and interest >= (amount + interest) * full / 400
    if spread:
        if since is not None and first < since:
            return w.refuse("deposit_before_residency_not_covered", document_id=d.id)
        if first.year < w.year:
            said = w.need(EARLIER, d.id)
            if said == "not_resident_then":
                return w.refuse("deposit_before_residency_not_covered", document_id=d.id)
            if said == "not_declared":
                return w.refuse("deposit_parts_not_declared", document_id=d.id, person=d.id)
        parts = yearly_parts(amount, interest, first, last)
        part, left = parts[w.year], sum((a for year, a in parts.items() if year > w.year), Decimal(0))
    else:
        part, left = interest if ends and (since is None or last >= since) else Decimal(0), Decimal(0)
    found.credited += rate.income(part)
    if not part:
        return
    dollars = rate.income(part)
    found.amounts[d.id, "interest_at_end"] = dollars
    currency, country = str(d.boxes["currency"]), str(d.boxes["country"])
    if spread:
        w.note("long_deposit_part", document_id=d.id, foreign=_shown(part), currency=currency, rate=str(rate.average),
               dollars=calc.irs_round(dollars), provisional=rate.provisional, country=country, foreign_left=_shown(left))
    else:
        w.note("foreign_interest_counted", document_id=d.id, foreign=_shown(part), currency=currency, rate=str(rate.average),
               dollars=calc.irs_round(dollars), provisional=rate.provisional, country=country)


# ── Schedule B, Part III, and the reports beside the return ──────────────────
def _sum(amounts: Iterable[int | None]) -> int:
    return sum(a or 0 for a in amounts)


def accounts(w: Work, found: Abroad) -> None:
    """What the accounts are asked about, the second box of line 7a, and what the FBAR and Form 8938 need."""
    if found.papers or w.need("foreign_account_income"):
        said = w.need(PRODUCTS)
        if said in ("something_else", "not_sure"):
            w.refuse("foreign_account_income_not_covered", said=said)
        elif said == "recurring_deposit":
            w.refuse("recurring_deposit_not_covered")
        elif said and not found.papers:
            w.check.add("missing", "foreign_interest_not_entered")
    by_choice = joint_choice.only_by_choice(w.facts.by_choice) if w.facts.by_choice is not None else []
    # "The aggregate of the maximum account values", and each owner of a joint account reports all of it.
    mine = {p: [a for a in found.held if a.document.owner in (p, "joint")] for p in w.people if p not in by_choice}
    totals = {p: _sum(a.highest for a in held) for p, held in mine.items()}
    known = all(a.highest is not None for a in found.held)
    whole = w.check.offer(ALL_ENTERED) if found.papers else None
    if any(total > FBAR_OVER for total in totals.values()):
        over: bool | None = True
    elif found.papers and whole and known:
        over = False
        w.note("fbar_not_due", total=max(totals.values(), default=0))
    elif found.papers and whole is None:
        over = None
    else:
        over = w.check.offer("foreign_accounts_over_10000")
    if over is not None:
        w.s.tick("sched_b", "7a.fincen.yes" if over else "7a.fincen.no")
    if over:
        w.note("fbar_due")  # line 7b also asks for the country
        for p, held in mine.items():
            if totals[p] > FBAR_OVER:
                w.note("fbar_accounts", person=p, total=totals[p], accounts=[
                    {"document_id": a.document.id, "amount": a.highest} for a in held if a.highest is not None])
        # "a resident alien under 26 U.S.C. 7701(b)": 31 CFR 1010.350(b)(2). The question leaves out the accounts of who is none.
        for p in by_choice:
            w.note("fbar_without_accounts_of", person=p)
    _form_8938(w, found, whole is True and known)
    highest = _sum(a.highest for a in found.held)
    if over and found.credited < max(highest, 1) * _LOW and w.check.offer(LEFT_OUT):
        w.check.add("missing", "foreign_interest_not_entered")
    if highest > _CHANGED and any(d.boxes.get("currency") != "USD" for d in found.papers):
        w.note("foreign_money_changed")
    if any(rate is not None and rate.provisional for rate in (
            foreign_papers.rates(str(d.boxes.get("currency")), w.year) for d in found.papers)):
        w.note("foreign_rates_provisional", year=w.year)


def _form_8938(w: Work, found: Abroad, complete: bool) -> None:
    """"more than $50,000 on the last day of the tax year or more than $75,000 at any time during the tax year", twice that on a
    joint return, of people who live in the U.S. A spouse who is a resident by the couple's choice counts too (26 CFR 1.6038D-1(a)(2))."""
    at_end, any_day = _FORM_8938[w.joint]
    highest, last = _sum(a.highest for a in found.held), _sum(a.year_end for a in found.held)
    open_ = [a.document.id for a in found.held if a.year_end is None]
    if highest > any_day or last > at_end:
        w.note("form_8938_due", highest=highest, year_end=None if open_ else last,
               limit_year_end=at_end, limit_any_day=any_day)
    elif highest > at_end and open_:
        w.note("form_8938_year_end_missing", documents=open_, limit_year_end=at_end, limit_any_day=any_day)
    elif found.papers and complete:
        w.note("form_8938_under_limits", highest=highest, limit_year_end=at_end, limit_any_day=any_day)
    else:
        w.note("form_8938_not_checked")
