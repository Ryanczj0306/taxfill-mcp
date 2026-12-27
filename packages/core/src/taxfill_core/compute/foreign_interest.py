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

* A question comes again where the answers do not fit together, and what stays open stops the return: a deposit that shows no interest
  yet, one that ended and went on somewhere, accounts that are not entered.

Read 2026-12-24: the texts named here; Schedule B (2025) and its instructions; IRC 904(j)(2)(A) and (3)(A)(ii); 26 CFR 1.6049-5."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from taxfill_core import calc, foreign_papers
from taxfill_core.compute import joint_choice
from taxfill_core.compute.engine import money
from taxfill_core.compute.models import FactDocument, Note, ReturnFacts
from taxfill_core.compute.questions import Question
from taxfill_core.compute.w2 import same_name
from taxfill_core.compute.years import ESTIMATE_YEARS
from taxfill_core.foreign_papers import DEPOSIT, KINDS, Rates
from taxfill_core.knowledge import Citation

if TYPE_CHECKING:
    from taxfill_core.compute.common import Work

__all__ = ["ANSWERS", "DOCUMENTS", "QUESTIONS", "Abroad", "accounts", "beside", "countries", "day_limit", "dollars", "income",
           "nonresident_notes", "not_known", "papers", "payer", "yearly_parts", "yield_percent"]

PRODUCTS, ALL_ENTERED, LEFT_OUT = "foreign_account_products", "foreign_accounts_all_entered", "foreign_interest_left_out"
CHECKED, CREDITS, EARLY, EARLIER = "foreign_interest_checked", "interest_credits", "deposit_ended_early", "deposit_earlier_years"
AFTER, IN_BALANCE, ONE_DAY = "deposit_money_after", "deposit_in_balance", "foreign_accounts_over_day_limit"
IN_INTEREST = "deposit_interest_in_account"
_YES_NO = (True, False)
QUESTIONS = (
    # What the income of the accounts is. "Not sure" counts as no deposit.
    Question(PRODUCTS, "choice", ("bank_interest",), ("bank_interest", "long_deposit", "recurring_deposit", "something_else", "not_sure")),
    Question(ALL_ENTERED, "yes_no", _YES_NO, without="foreign_accounts_may_be_missing"),  # also the accounts without interest
    # Something that is not entered yet: beside much money and next to no interest, and where not all accounts are entered.
    Question(LEFT_OUT, "yes_no", (False,), without="foreign_interest_looks_low"),
    # Each about one entry; the person is its id.
    Question(CHECKED, "yes_no", (True,), without="foreign_interest_looks_high"),
    Question(CREDITS, "credits", ([],)),  # the interest by the day of each credit, in a year with two residencies
    Question(EARLY, "yes_no", (False,)),  # or bought from somebody, or sold
    Question(EARLIER, "choice", ("declared",), ("declared", "not_declared", "not_resident_then")),
    # Of a deposit that ended in the year: "If you renew a CD at maturity, it is treated as a redemption and a purchase of a new
    # certificate" (Pub. 550 (2025), p. 20).
    Question(AFTER, "choice", ("left",), ("long_deposit", "account", "left")),
    # Of an account: the interest of a deposit that ended stands in its list too.
    Question(IN_INTEREST, "yes_no", (False,)),
    # Of an account: its balances have a running deposit in them that is entered by itself.
    Question(IN_BALANCE, "yes_no", (False,), without="deposit_may_count_twice"),
    Question(ONE_DAY, "yes_no", _YES_NO),      # more than day_limit() on one day, where the money may only have moved
)
ANSWERS = frozenset({"foreign_accounts", "foreign_account_income", "foreign_accounts_over_10000", *(q.id for q in QUESTIONS)})
DOCUMENTS = {kind: frozenset(b.key for b in spec.boxes) for kind, spec in foreign_papers.SPECS.items()}

FBAR_OVER = 10_000                    # "exceeding $10,000", 31 CFR 1010.306(c): exactly that much is not over
_SMALL = 1_000                        # dollars: below it, no question about interest of 0
_DEPOSIT_LOW, _DEPOSIT_HIGH = Decimal("1"), Decimal("10")  # percent a year. In no text either
_LOW_IN = {"INR": Decimal("4")}  # where banks pay more, the interest of one year in place of all still looks like a rate
_FORM_8938 = {True: (100_000, 150_000), False: (50_000, 75_000)}  # joint return or not: on December 31, on any day
_LOW, _HIGH = Decimal("0.001"), Decimal("0.1")   # of the highest balance. In no text: they bring up a question and change no figure
_FAIR = Decimal("0.9")                # "a reasonable approximation of the greatest value" (FinCEN, FBAR instructions, p. 10)
_ABOUT = Decimal("0.95")              # of the interest: typed amounts can be off a little. In no text
_AFTER_TAX = Decimal("0.6")           # of the interest: what may have arrived after the tax of all years of a deposit. In no text
_CHANGED = 5_000                      # dollars: a rise of 4% then makes the $200 of IRC 988(e)(2)
_TREATY = {"china": 10, "india": 15}  # percent of the interest that country may keep: Article 10(2); Article 11(2)(b)
_CENT = Decimal("0.01")
_LONG = Citation(source="26 CFR 1.1272-1(b)(1): interest at the end of more than a year is income of each year",
                 url="https://www.ecfr.gov/current/title-26/section-1.1272-1")


@dataclass
class _Account:
    document: FactDocument
    highest: int | None   # dollars, rounded up
    year_end: int | None  # of an account; what a deposit held on December 31 follows from its days
    first: date | None = None  # of a deposit
    last: date | None = None
    paid_in: int = 0  # of a deposit; ``highest`` has the interest in it once it ended
    to_account: bool = False  # the money of a deposit went into an account when it ended

    @property
    def is_deposit(self) -> bool:
        return self.document.kind == DEPOSIT


@dataclass
class Abroad:
    """What the entries give. ``amounts``: the taxed interest in dollars with cents, by the box it comes from."""

    papers: list[FactDocument] = field(default_factory=list)
    amounts: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    credited: Decimal = Decimal(0)  # in the whole year, taxed or not
    held: list[_Account] = field(default_factory=list)
    settled: bool = True  # no entry has a stop or a question of its own
    citations: list[Citation] = field(default_factory=list)
    since: date | None = None  # see income()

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
    found, before = Abroad(papers=papers(w.facts), since=since), len(w.check.problems)
    for d in found.papers:
        if (word := foreign_papers.fund_word(d.payer)) is not None:
            w.refuse("foreign_entry_names_a_fund", document_id=d.id, word=word)
        missing = [b.key for b in foreign_papers.SPECS[d.kind].boxes if b.required and b.key != "highest_balance" and not d.boxes.get(b.key)]
        for name in (*(() if d.payer.strip() else ("payer_name",)), *missing):
            w.check.need_box(d, name)
        currency = str(d.boxes.get("currency") or "")
        rate = foreign_papers.rates(currency, w.year) if currency else None
        if rate is not None and currency in w.facts.filed_rates:
            rate = replace(rate, average=w.facts.filed_rates[currency], average_name="filed")
        negative = [name for name in DOCUMENTS[d.kind] if name not in _WORDS and (money(d, name) or 0) < 0]
        for name in negative:
            w.refuse("negative_amount", document_id=d.id, box=name)
        if missing or negative or rate is None:
            continue
        (_deposit if d.kind == DEPOSIT else _interest)(w, d, rate, since, found)
        if currency != "USD" and (source := foreign_papers.citation(w.year, currency)) not in found.citations:
            found.citations.append(source)
    _interest_twice(w, found)
    if found.citations or found.amounts:
        found.citations.insert(0, foreign_papers.WORLDWIDE)
    if any(a.document.kind == DEPOSIT and (a.document.id, "interest_at_end") in found.amounts for a in found.held):
        found.citations.append(_LONG)
    found.settled = len(w.check.problems) == before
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
               rate=str(rate.average), average=rate.average_name, dollars=calc.irs_round(dollars), country=str(d.boxes["country"]))
    _tax_kept(w, d, rate, kept, counted)


def _tax_kept(w: Work, d: FactDocument, rate: Rates, kept: Decimal, counted: Decimal) -> None:
    """The credit needs Form 1116 beside income that is on no U.S. form (IRC 904(j)(2)(A), (3)(A)(ii))."""
    if not kept:
        return
    percent = _TREATY.get(str(d.boxes["country"]).casefold())
    most = None if percent is None else min(kept, counted * percent / 100)
    w.note("foreign_bank_tax_not_credited", document_id=d.id, taken_off=calc.irs_round(rate.income(kept)), percent=percent,
           at_most=None if most is None else calc.irs_round(rate.income(most)))


def _interest_twice(w: Work, found: Abroad) -> None:
    """When a deposit ends, the bank writes its whole interest into the list of the account, and whoever adds that list up has it
    in both entries. Income counts once, and of a long deposit only the part of the year (IRC 1272(a)(1), (d)(2))."""
    ended = [a.document for a in found.held if a.last is not None and a.last.year == w.year
             and (found.since is None or a.last >= found.since)]
    for a in found.held:
        whole = money(a.document, "interest") or Decimal(0)
        if not a.is_deposit and any(_holds_interest(a.document, whole, d, w.joint) for d in ended) and w.need(IN_INTEREST, a.document.id):
            w.check.add("missing", "deposit_interest_counted_twice", document_id=a.document.id)


def _holds_interest(account: FactDocument, whole: Decimal, deposit: FactDocument, together: bool) -> bool:
    """At any bank, because one bank can be written in two ways, and on a joint return of either spouse."""
    paid = money(deposit, "interest_at_end") or Decimal(0)
    return whole >= paid * (_AFTER_TAX if money(deposit, "tax_withheld") else _ABOUT) > 0 and all(
        account.boxes.get(name) == deposit.boxes.get(name) for name in ("country", "currency")) and (
        together or account.owner == deposit.owner or "joint" in (account.owner, deposit.owner))


# ── a deposit for more than one year ─────────────────────────────────────────
def _anniversary(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # February 29
        return date(day.year + years, 3, 1)


def _yield(amount: Decimal, interest: Decimal, first: date, last: date) -> tuple[Decimal, int]:
    """(1 + the constant yield, compounded once a year; the full years of the term)."""
    full = 0
    while _anniversary(first, full + 1) <= last:
        full += 1
    rest = last - _anniversary(first, full)
    length = full + Decimal(rest.days) / Decimal((_anniversary(first, full + 1) - _anniversary(first, full)).days)
    return ((amount + interest) / amount) ** (1 / length), full


def yield_percent(d: FactDocument) -> str | None:
    """What a deposit pays a year by its entry, as "2.54"; None while that cannot be worked out."""
    first, last = (foreign_papers.read_day(str(d.boxes.get(name) or "")) for name in ("first_day", "last_day"))
    amount, interest = money(d, "deposit_amount"), money(d, "interest_at_end")
    if d.kind != DEPOSIT or first is None or last is None or last <= first or not amount or interest is None or min(amount, interest) < 0:
        return None
    return _shown((_yield(amount, interest, first, last)[0] - 1) * 100)


def yearly_parts(amount: Decimal, interest: Decimal, first: date, last: date) -> dict[int, Decimal]:
    """The interest by calendar year. "the rate is constant over the term" and compounded once a year; within a year of the
    deposit it is counted by days (26 CFR 1.1272-1(b)(1)(i) to (iii)). The last part is what is left, so they add up exactly."""
    growth, _ = _yield(amount, interest, first, last)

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
    kept = money(d, "tax_withheld") or Decimal(0)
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
    if not interest:
        return w.check.add("missing", "deposit_interest_needed", document_id=d.id)
    if kept > interest:
        w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["interest_at_end", "tax_withheld"])
    ends = last.year == w.year
    found.held.append(_Account(d, rate.balance(amount + interest if ends else amount), None, first, last, rate.balance(amount)))
    if since is not None and last < since:  # all of it was earned and paid before the first day as a resident (IRC 872(a))
        return w.note("foreign_interest_in_two_parts", document_id=d.id, since=since.isoformat(), currency=str(d.boxes["currency"]),
                      counted=[], not_counted=[{"day": last.isoformat(), "amount": _shown(interest)}])
    growth, full = _yield(amount, interest, first, last)
    percent = (growth - 1) * 100
    # The interest of one year in place of all, a rate in place of an amount, a year mistyped: the figures still look like a deposit.
    if (not _LOW_IN.get(str(d.boxes["currency"]), _DEPOSIT_LOW) <= percent <= _DEPOSIT_HIGH or last > _anniversary(first, 6)) and w.need(CHECKED, d.id) is False:
        w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["deposit_amount", "interest_at_end", "first_day", "last_day"])
    if w.need(EARLY, d.id):
        return w.refuse("deposit_ended_early_not_covered", document_id=d.id, person=d.id)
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
        part, left = interest if ends else Decimal(0), Decimal(0)
    _tax_kept(w, d, rate, kept, part)
    if not part and not spread:
        return w.note("deposit_taxed_at_the_end", document_id=d.id, year=last.year, short=last <= _anniversary(first, 1))
    dollars = rate.income(part)
    if part:  # none is left for a deposit that ended on January 1
        found.amounts[d.id, "interest_at_end"] = dollars
    currency, country = str(d.boxes["currency"]), str(d.boxes["country"])
    if spread:
        w.note("long_deposit_part", document_id=d.id, foreign=_shown(part), currency=currency, rate=str(rate.average),
               average=rate.average_name, dollars=calc.irs_round(dollars), country=country, foreign_left=_shown(left), percent=_shown(percent))
    else:
        w.note("foreign_interest_counted", document_id=d.id, foreign=_shown(part), currency=currency, rate=str(rate.average),
               average=rate.average_name, dollars=calc.irs_round(dollars), country=country)


# ── Schedule B, Part III, and the reports beside the return ──────────────────
def _sum(amounts: Iterable[int | None]) -> int:
    return sum(a or 0 for a in amounts)


def not_known(w: Work) -> None:
    """After "I don't know" to the question about accounts abroad: interest of one that turns up later would change the tax."""
    if w.need("foreign_account_income"):
        w.check.add("missing", "foreign_interest_not_entered")


def accounts(w: Work, found: Abroad) -> None:
    """What the accounts are asked about, the second box of line 7a, and what the FBAR and Form 8938 need."""
    if found.papers or w.need("foreign_account_income"):
        said = w.need(PRODUCTS)
        if said in ("something_else", "not_sure"):
            w.refuse("foreign_account_income_not_covered", said=said)
        elif said == "recurring_deposit":
            w.refuse("recurring_deposit_not_covered")
        elif said == "long_deposit" and not any(d.kind == DEPOSIT for d in found.papers):
            w.check.add("missing", "long_deposit_not_entered")
        elif said and not found.papers:
            w.check.add("missing", "foreign_interest_not_entered")
    _money_went_on(w, found)
    by_choice = joint_choice.only_by_choice(w.facts.by_choice) if w.facts.by_choice is not None else []
    # "The aggregate of the maximum account values", and each owner of a joint account reports all of it.
    mine = {p: [a for a in found.held if a.document.owner in (p, "joint")] for p in w.people if p not in by_choice}
    totals = {p: _sum(a.highest for a in held) for p, held in mine.items()}
    known = all(a.highest is not None for a in found.held)
    whole = _all_entered(w) if found.papers else None
    if any(total > FBAR_OVER for total in totals.values()):
        over: bool | None = True
    elif found.papers and whole and known:
        over = False
        w.note("fbar_not_due", total=max(totals.values(), default=0), provisional=w.year in ESTIMATE_YEARS)
    elif found.papers and whole is None and f"taxpayer.{ALL_ENTERED}" not in w.facts.unknown:
        over = None  # that question comes first
    else:
        over = w.check.offer("foreign_accounts_over_10000")
    if over is not None:
        w.s.tick("sched_b", "7a.fincen.yes" if over else "7a.fincen.no")
    if over:
        w.note("fbar_due")  # line 7b also asks for the country
        for p, held in mine.items():
            if totals[p] > FBAR_OVER:
                w.note("fbar_accounts", person=p, total=totals[p], accounts=[
                    {"document_id": a.document.id, "amount": a.highest, "until": a.last and a.last.isoformat()}
                    for a in held if a.highest is not None])
        # "a resident alien under 26 U.S.C. 7701(b)": 31 CFR 1010.350(b)(2). The question leaves out the accounts of who is none.
        for p in by_choice:
            w.note("fbar_without_accounts_of", person=p)
    if w.facts.dependents:
        w.note("fbar_of_a_child")  # "a child is responsible for filing his or her own FBAR report": FinCEN
    due = _form_8938(w, found, whole is True and known)
    _counted_twice(w, found, mine, bool(over or due))
    _left_out(w, found, whole, bool(over))
    if found.papers:
        w.note("foreign_money_of_others")  # whose the interest is, "is determined by local law" (Pub. 550 (2025), p. 5)
    if _sum(a.highest for a in found.held) > _CHANGED and any(d.boxes.get("currency") != "USD" for d in found.papers):
        w.note("foreign_money_changed")
    if any(rate is not None and rate.provisional for rate in (
            foreign_papers.rates(str(d.boxes.get("currency")), w.year) for d in found.papers)):
        w.note("foreign_rates_provisional", year=w.year)


def _all_entered(w: Work) -> bool | None:
    """Needed, because an account that is left out can have interest. "I don't know" leaves that to the next question."""
    key = f"taxpayer.{ALL_ENTERED}"
    return w.check.offer(ALL_ENTERED) if key in w.facts.unknown else w.need(ALL_ENTERED)


def _left_out(w: Work, found: Abroad, whole: bool | None, over: bool) -> None:
    """Whether interest is missing. The return waits for the answer where accounts are missing, and otherwise says what looks odd."""
    plain = [a for a in found.held if not a.is_deposit]
    highest = _sum(a.highest for a in plain)
    credited = found.credited
    low = over and (bool(plain) or not found.papers) and credited < max(highest, 1) * _LOW or any(
        (a.highest or 0) > _SMALL and not money(a.document, "interest") for a in plain)
    if found.papers and (whole is False or f"taxpayer.{ALL_ENTERED}" in w.facts.unknown):
        said = w.need(LEFT_OUT)
    elif low and found.settled:
        said = w.check.offer(LEFT_OUT)
    else:
        return
    if said:
        w.check.add("missing", "foreign_interest_not_entered")
    elif said is False and low and plain:
        w.note("foreign_interest_stays_low", interest=calc.irs_round(credited), highest=highest, deposits=len(plain) < len(found.held))
    if whole is False:
        w.note("foreign_accounts_not_entered")


def _money_went_on(w: Work, found: Abroad) -> None:
    """Where the money of a deposit is that ended in the year. It earns interest again there, and Form 8938 counts it on December 31.
    One that ended on December 31 itself counts there for that day, and what follows is of the next year."""
    for a in found.held:
        if a.last is None or a.last.year != w.year or a.last == date(w.year, 12, 31):
            continue
        said = w.need(AFTER, a.document.id)
        begun = [b for b in found.held if b.first is not None and a.last <= b.first]
        if said == "long_deposit":
            entered = bool(begun)
        elif said == "account":  # all of it was there on that day; the balance may be a fair estimate
            a.to_account = True
            there = _sum(b.highest for b in found.held if not b.is_deposit) + _sum(b.paid_in for b in begun)
            entered = there >= (a.highest or 0) * _FAIR
        else:
            continue
        if not entered:
            boxes = [money(a.document, name) or Decimal(0) for name in ("deposit_amount", "interest_at_end")]
            w.check.add("missing", "deposit_money_not_entered", document_id=a.document.id, said=said,
                        foreign=_shown(sum(boxes, Decimal(0))), currency=str(a.document.boxes["currency"]))


def _counted_twice(w: Work, found: Abroad, mine: dict[Any, list[_Account]], shown: bool) -> None:
    """"each account must be valued separately" (FinCEN, FBAR Line Item Filing Instructions, p. 10). A bank shows one sum for the
    account and its deposits, so whoever enters both may count a deposit twice. The return waits for the answer only where a
    report hangs on it; where one is due anyway (``shown``), the amounts to copy do. Money that a deposit paid into the account
    when it ended was in both, one after the other: each counts it. On the last day of the year, though, it is in one of them only,
    and Form 8938 asks for the value on that day (its instructions (Rev. November 2021), p. 4)."""
    end, limit = date(w.year, 12, 31), _FORM_8938[w.joint][0]
    running: dict[str, list[_Account]] = {}
    ended: dict[str, list[_Account]] = {}
    for a in found.held:
        if a.is_deposit:
            continue
        for b in found.held:
            if b.last == end:
                if _may_have_gone_to(a.document, b.document) and (a.year_end or 0) >= (b.highest or 0) * _FAIR:
                    ended.setdefault(a.document.id, []).append(b)
            elif b.is_deposit and _same_bank(a.document, b.document) and (a.highest or 0) >= b.paid_in > 0 and not b.to_account:
                running.setdefault(a.document.id, []).append(b)

    def once(*lists: Iterable[list[_Account]]) -> list[_Account]:
        return list({b.document.id: b for some in lists for inside in some for b in inside}.values())

    def hangs(total: int, more: int, limit: int) -> bool:
        return total > limit >= total - more

    during = {b.document.id for b in once(running.values())}
    fbar = any(hangs(_sum(a.highest for a in held), _sum(a.highest for a in held if a.document.id in during), FBAR_OVER) for held in mine.values())
    form_8938 = hangs(_at_year_end(found.held, w.year), _at_year_end(once(running.values(), ended.values()), w.year), limit)
    documents = [a.document for a in found.held]
    for a in found.held:
        if (id_ := a.document.id) in running and (fbar or form_8938 or shown) or id_ in ended and form_8938:
            if (w.need if fbar or form_8938 else w.check.offer)(IN_BALANCE, id_):
                w.check.add("missing", "deposit_counted_twice", document_id=id_, which=beside(a.document, documents, w.year))


def beside(account: FactDocument, documents: Iterable[FactDocument], year: int) -> str:
    """Which deposits may be in the balances of this account: "running" ones at its bank, one that "ended" on December 31, or "both"."""
    running = ended = False
    for d in documents:
        if d.kind != DEPOSIT:
            continue
        if foreign_papers.read_day(str(d.boxes.get("last_day") or "")) == date(year, 12, 31):
            ended = ended or _may_have_gone_to(account, d)
        else:
            running = running or _same_bank(account, d)
    return "both" if running and ended else "ended" if ended else "running"


def _may_have_gone_to(account: FactDocument, deposit: FactDocument) -> bool:
    """At another bank too, or at the same one written in another way."""
    return account.boxes.get("currency") == deposit.boxes.get("currency")


def _same_bank(a: FactDocument, b: FactDocument) -> bool:
    return same_name(a.payer) == same_name(b.payer) and a.boxes.get("country") == b.boxes.get("country") and bool(same_name(a.payer))


def day_limit(joint: bool) -> int:
    """Of Form 8938, for all accounts together on any one day."""
    return _FORM_8938[joint][1]


def _on_day(deposits: list[_Account], day: date) -> int:
    """What the deposits held together. One that begins on the day another ends has the same money."""
    before = _sum(d.highest for d in deposits if d.first and d.last and d.first < day <= d.last)
    return max(before, _sum(d.highest for d in deposits if d.first and d.last and d.first <= day < d.last))


def _on_one_day(deposits: list[_Account]) -> int:
    """The most that they held on any day."""
    return max((_on_day(deposits, day) for d in deposits for day in (d.first, d.last) if day is not None), default=0)


def _at_year_end(held: list[_Account], year: int) -> int:
    return _sum(a.year_end for a in held) + _on_day([a for a in held if a.is_deposit], date(year, 12, 31))


def _form_8938(w: Work, found: Abroad, complete: bool) -> bool | None:
    """"the total value ... is more than $50,000 on the last day of the tax year or more than $75,000 at any time during the tax
    year", twice that on a joint return, of people who live in the U.S. (its instructions (Rev. November 2021), p. 4). "At any
    time" is one day, so money that moved between accounts counts once. A spouse who is a resident by the couple's choice counts
    too (26 CFR 1.6038D-1(a)(2)). In a year of two parts only the days as a resident count (p. 8), and nobody has said whether
    the highest balance is from one of them."""
    at_end, any_day = _FORM_8938[w.joint]
    limits = {"limit_year_end": at_end, "limit_any_day": any_day}
    plain = [a for a in found.held if not a.is_deposit]
    deposits = _on_one_day([a for a in found.held if a.last is not None and (found.since is None or a.last >= found.since)])
    most = _sum(a.highest for a in plain) + deposits
    last = _at_year_end(found.held, w.year)
    surely = max([deposits, last, *(a.highest or 0 for a in plain if found.since is None)])
    open_ = [a.document.id for a in plain if a.year_end is None]
    due: bool | None = surely > any_day or last > at_end
    if not due and open_ and most > at_end:
        if w.year in ESTIMATE_YEARS:  # nobody can know that balance before the year is over
            w.note("form_8938_year_end_missing", documents=open_, **limits)
            return None
        for id_ in open_:
            w.check.add("missing", "year_end_balance_needed", document_id=id_, limit=at_end)
        return None
    if not due and most > any_day:
        due = w.need(ONE_DAY)
    if due:
        # With a balance still open, what is known is the reason only where it is over the limit by itself.
        known = not open_ or last > at_end
        w.note("form_8938_due", highest=most, year_end=last if known else None, at_least=bool(open_) and known, **limits)
    elif due is False and found.papers and complete:
        w.note("form_8938_under_limits", highest=most, provisional=w.year in ESTIMATE_YEARS, **limits)
    elif due is False:
        w.note("form_8938_not_checked")
    return due
