"""Interest from banks abroad on a return that was sent: the exchange rate it may have used, and the rows of Schedule B, Part I.

The IRS "has no official exchange rate. Generally, it accepts any posted exchange rate that is used consistently" (irs.gov, "Yearly
average currency exchange rates"), and interest of an account may be changed at the rate of the day (26 CFR 1.988-2(b)(1)). So a
line 2b that fits such a rate is no mistake, and the new figures then keep it.

Read 2026-12-27: that page; Federal Reserve Board, Foreign Exchange Rates H.10, each day of 2025; U.S. Treasury, Treasury Reporting
Rates of Exchange, record dates December 31, 2024 to December 31, 2025."""
from __future__ import annotations

import itertools
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from taxfill_core.calc import irs_round
from taxfill_core.foreign_papers import Rates

__all__ = ["Entry", "Match", "Part", "Reading", "Rows", "fits_dollar", "match_rows", "read_rate", "some_that_fit"]

# The lowest and the highest rate for one dollar that was posted for 2025: the days of the H.10 and the ends of the quarters of the
# Treasury. Where the H.10 has no such currency, the Treasury's alone.
_POSTED_2025 = {
    "CNY": ("6.993", "7.350"), "INR": ("84.27", "91.03"), "HKD": ("7.750", "7.850"), "TWD": ("28.88", "33.21"),
    "JPY": ("140.81", "158.31"), "KRW": ("1353.5", "1481.45"), "CAD": ("1.355", "1.461"), "GBP": ("0.727", "0.823"),
    "EUR": ("0.844", "0.980"), "SGD": ("1.271", "1.373"), "AUD": ("1.490", "1.673"), "BRL": ("5.285", "6.184"),
    "MXN": ("17.908", "20.945"), "THB": ("31.01", "34.84"),
    "BDT": ("119.0", "123.0"), "IDR": ("16067.13", "16649.99"), "MYR": ("4.056", "4.468"), "NPR": ("136.75", "143.79"),
    "PHP": ("56.443", "58.911"), "PKR": ("278.4", "284.8"), "VND": ("25480.0", "26425.0")}
_BANK = Decimal("0.01")  # a bank buys and sells a little beside these rates. In no text
_MOST = 10               # with more papers, the ways to choose some of them are too many, and one of them would fit by chance


@dataclass(frozen=True)
class Entry:
    """The taxed interest of one entry abroad."""

    foreign: Decimal
    currency: str
    dollars: Decimal  # at the rate of the calculator


@dataclass(frozen=True)
class Reading:
    """``rates``: the currency for one dollar at which the interest comes to what the return has. ``asked``: a mistake would
    explain the amount too, so only the person can say it."""

    rates: dict[str, Decimal]
    asked: bool = False


@dataclass(frozen=True)
class Part:
    """A row that Schedule B should have: its amount, the U.S. forms in it, and its interest from abroad."""

    line: str
    amount: int
    papers: frozenset[str]


def _inverse(currency: str, year: int) -> tuple[Decimal, Decimal] | None:
    """The fewest and the most dollars for one unit."""
    if currency == "USD":
        return Decimal(1), Decimal(1)
    if year != 2025 or currency not in _POSTED_2025:
        return None
    low, high = (Decimal(rate) for rate in _POSTED_2025[currency])
    return 1 / (high * (1 + _BANK)), 1 / (low * (1 - _BANK))


def _span(entries: Iterable[Entry], year: int) -> tuple[Decimal, Decimal] | None:
    least = most = Decimal(0)
    for e in entries:
        if (each := _inverse(e.currency, year)) is None:
            return None
        least, most = least + e.foreign * each[0], most + e.foreign * each[1]
    return least, most


def some_that_fit(each: Mapping[str, Decimal], missing: int, *, whole: bool = False) -> list[set[str]]:
    """The papers that together come to what is missing, to the dollar: both sums are rounded."""
    sizes = [len(each)] if whole else range(1, len(each) + 1) if len(each) <= _MOST else ()
    return [set(some) for size in sizes for some in itertools.combinations(each, size)
            if abs(sum((each[i] for i in some), Decimal(0)) - missing) <= 1]


def fits_dollar(entries: Iterable[Entry], amount: int, year: int) -> bool:
    """Whether ``amount`` is this interest at a posted rate."""
    span = _span(entries, year)
    return span is not None and irs_round(span[0]) <= amount <= irs_round(span[1])


def _rates(entries: list[Entry], us: Decimal, target: int, year: int) -> dict[str, Decimal] | None:
    """One place between the lowest and the highest rates, the same for each currency, in as few digits as will do."""
    span = _span(entries, year)
    if span is None or not irs_round(us + span[0]) <= target <= irs_round(us + span[1]):
        return None
    least, most = span
    place = min(Decimal(1), max(Decimal(0), (target - us - least) / (most - least))) if most > least else Decimal(0)
    exact = {e.currency: 1 / (low + place * (high - low)) for e in entries if e.currency != "USD"
             for low, high in [_inverse(e.currency, year)]}
    for digits in range(3, 9):
        found = {c: rate.quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP) for c, rate in exact.items()}
        total = us + sum((Rates(found.get(e.currency, Decimal(1)), Decimal(1)).income(e.foreign) for e in entries), Decimal(0))
        if irs_round(total) == target:
            return found
    return None


def read_rate(filed: int, expected: int, abroad: Mapping[str, Entry], us: Mapping[str, Decimal], year: int, *,
              rows: Rows | None = None, in_full: bool | None = None) -> Reading | None:
    """The rates at which the interest from abroad on the return is right. ``expected``: line 2b at the calculator's rate. ``rows``: those
    of the Schedule B that was sent. ``in_full``: the person's answer whether line 2b had the interest of all papers.

    The rows decide where they are known: the banks abroad show the rate, and what the U.S. forms lack is no matter of a rate. Without
    them a mistake in a U.S. form looks the same as another rate, and the person is asked."""
    if in_full is False or not any(e.currency != "USD" for e in abroad.values()):
        return None
    entries, total = list(abroad.values()), sum(us.values(), Decimal(0))
    rounding, unsure = (len(abroad) + len(us) + 1) // 2, bool(us)  # each amount can be rounded by itself
    if rows is not None and rows.abroad == "same":
        if rows.left or rows.rest:
            return None
        rounding += rows.count  # each row was rounded, and line 2 from the cents
        if abs(filed - expected) > rounding:
            return None
    elif rows is not None and rows.known:
        if rows.abroad == "rate":
            line = filed if abs(filed - rows.whole) <= rows.count else rows.whole
            rates = _rates(entries, total, line + rows.short, year)
            return None if rates is None else Reading(rates)
        if not rows.rest:  # a bank abroad has no row
            return None
        rounding, unsure = 0, True
    if filed == expected or (rates := _rates(entries, total, filed, year)) is None:
        return None
    if in_full or abs(filed - expected) <= rounding:
        return Reading(rates)
    every = {i: e.dollars for i, e in abroad.items()} | dict(us)
    return Reading(rates, unsure or expected > filed and bool(some_that_fit(every, expected - filed)))


# ── the rows of Schedule B ───────────────────────────────────────────────────
How = Literal["same", "rate"]


@dataclass(frozen=True)
class Match:
    """Rows of the return and rows here that are the same interest. One payer can have several rows, and several payers one."""

    theirs: tuple[str, ...]
    ours: tuple[Part, ...]
    how: How


@dataclass(frozen=True)
class Rows:
    """``left`` and ``rest``: rows here, and of the return, without a partner. ``known``: every row of the return was read, and they
    add up to its total."""

    matches: list[Match]
    left: list[Part]
    rest: list[str]
    theirs: Mapping[str, int]
    abroad: How | None  # how the banks abroad agree, all of them. None: one of them does not
    known: bool = False
    maybe: frozenset[str] = frozenset()  # banks abroad whose interest, at another rate, is the amount of rows that went to another payer

    @property
    def whole(self) -> int:
        return sum(self.theirs.values())

    @property
    def count(self) -> int:
        return len(self.theirs)

    @property
    def short(self) -> int:
        """What the rows without a partner lack."""
        return sum(p.amount for p in self.left) - sum(self.theirs[line] for line in self.rest)

    @property
    def there(self) -> frozenset[str]:
        """The papers that have a row on the return, or may have one."""
        return frozenset().union(self.maybe, *(p.papers for m in self.matches for p in m.ours))

    @property
    def left_out(self) -> frozenset[str]:
        """The papers that have no row, where every row is the interest of other papers. Empty where that is not certain."""
        papers = frozenset().union(*(p.papers for p in self.left))
        return papers if self.known and not self.rest and not papers & self.there else frozenset()


def _some(of: Collection[Any], least: int) -> Iterable[tuple[Any, ...]]:
    sizes = range(least, len(of) + 1) if len(of) <= _MOST else (least,)
    return itertools.chain.from_iterable(itertools.combinations(of, size) for size in sizes)


def _join(left: list[Part], rest: dict[str, int]) -> Match | None:
    """Several rows of the return that make one here, or one that makes several here. Each row is rounded by itself."""
    ways = [Match(some, (part,), "same") for part in left for some in _some(rest, 2)
            if abs(sum(rest[line] for line in some) - part.amount) <= (len(some) + 1) // 2]
    ways += [Match((line,), some, "same") for line in rest for some in _some(left, 2)
             if abs(sum(p.amount for p in some) - rest[line]) <= (len(some) + 1) // 2]
    return min(ways, key=lambda m: (abs(sum(p.amount for p in m.ours) - sum(rest[line] for line in m.theirs)), len(m.theirs) + len(m.ours)),
               default=None)


def match_rows(theirs: Mapping[str, int], ours: list[Part], abroad: Mapping[str, Entry], us: Mapping[str, Decimal], year: int, *,
               known: bool = False, settled: bool = False) -> Rows:
    """Which row of the return is which here. Nothing prescribes the order of the payers, nor how many rows one has: first those with the
    same amount, then those a dollar apart, then rows that add up to one, and last interest from abroad at another posted rate.
    ``settled``: nothing is missing beside that rate, or it is known what."""
    out: list[Match] = []
    left, rest = list(ours), {line: amount for line, amount in theirs.items() if amount}

    def is_abroad(part: Part) -> bool:
        return bool(part.papers & abroad.keys())

    def at_a_rate(lines: Iterable[str], parts: Collection[Part]) -> bool:
        papers = [i for p in parts for i in p.papers]
        here = irs_round(sum((us.get(i, Decimal(0)) for i in papers), Decimal(0)))
        return fits_dollar([abroad[i] for i in papers if i in abroad], sum(theirs[line] for line in lines) - here, year)

    def take(found: Match) -> None:
        out.append(found)
        for part in found.ours:
            left.remove(part)
        for line in found.theirs:
            del rest[line]

    def one_by_one(how: How, test: Callable[[str, Part], bool]) -> None:
        for line, amount in sorted(rest.items(), key=lambda row: row[1]):
            if near := [p for p in left if test(line, p)]:
                take(Match((line,), (min(near, key=lambda p: abs(p.amount - amount)),), how))

    one_by_one("same", lambda line, p: rest[line] == p.amount)
    one_by_one("same", lambda line, p: abs(rest[line] - p.amount) <= 1)
    while found := _join(left, rest):
        take(found)
    foreign = [p for p in left if is_abroad(p)]
    if foreign and rest:
        home, whole, before = len(left) > len(foreign), tuple(rest), (list(out), list(left), dict(rest))
        several = sum(any(at_a_rate([line], [p]) for p in foreign) for line in rest) > len(foreign)
        one_by_one("rate", lambda line, p: is_abroad(p) and at_a_rate([line], [p]))
        done = not any(map(is_abroad, left))
        if home and several:  # a wrong amount of a U.S. bank can be the row of the bank abroad
            out, left, rest = before
        elif not done or rest and not home:
            (out, left, rest), found = before, (out, left, rest)
            if not at_a_rate(whole, foreign):
                out, left, rest = found
            elif len(whole) != len(foreign) and not any(at_a_rate(whole, some) for some in _some(foreign, 1) if len(some) < len(foreign)) \
                    and not (home and any(at_a_rate(some, foreign) for some in _some(whole, 1) if len(some) < len(whole))):
                take(Match(whole, tuple(foreign), "rate"))
            # Else a bank without a row would explain the rows too, and nothing is certain.
    # A paper without a row can be in the row of another, or be the one that the row is about. Then the row is nobody's for certain.
    while not settled and (unsure := next((m for m in out if m.how == "rate" and any(
            at_a_rate(m.theirs, some) or at_a_rate(m.theirs, (*m.ours, *some)) for some in _some(left, 1))), None)):
        out.remove(unsure)
        left += unsure.ours
        rest |= {line: theirs[line] for line in unsure.theirs}
    counted = {i for i, e in abroad.items() if irs_round(e.dollars)}
    ways: list[How] = ["same", "rate"]
    settled = next((how for how in ways if counted <= {
        i for m in out if m.how in ("same", how) for p in m.ours for i in p.papers}), None)
    maybe = frozenset().union(*(p.papers for p in left if is_abroad(p) and any(at_a_rate(some, [p]) for m in out for some in _some(m.theirs, 1))))
    return Rows(out, left, list(rest), theirs, settled, known, maybe)
