"""Interest from banks abroad on a return that was sent: the exchange rate it may have used, and the rows of Schedule B, Part I.

The IRS "has no official exchange rate. Generally, it accepts any posted exchange rate that is used consistently" (irs.gov, "Yearly
average currency exchange rates"), and interest of an account may be changed at the rate of the day (26 CFR 1.988-2(b)(1)). So a
line 2b that fits such a rate is no mistake, and the new figures then keep it.

Read 2026-12-27: that page; Federal Reserve Board, Foreign Exchange Rates H.10, each day of 2025; U.S. Treasury, Treasury Reporting
Rates of Exchange, record dates December 31, 2024 to December 31, 2025."""
from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from taxfill_core.calc import irs_round
from taxfill_core.foreign_papers import Rates

__all__ = ["Entry", "Part", "Reading", "fits_dollar", "match_rows", "read_rate", "some_that_fit"]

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
    """``rates``: the currency for one dollar at which the interest comes to what the return has. ``asked``: a paper that is
    missing would explain the amount too, so only the person can say it."""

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
              missing: frozenset[str] | None = None, in_full: bool | None = None) -> Reading | None:
    """The rates at which line 2b as filed is right, or lacks nothing but U.S. forms. ``expected``: the line at the calculator's
    rate. ``missing``: the papers without a row on the Schedule B that was sent; None: it is not known, or its rows leave it open.
    ``in_full``: the person's answer whether the return had the interest of all papers."""
    if in_full is False or filed == expected or not any(e.currency != "USD" for e in abroad.values()):
        return None
    if missing is not None and missing & abroad.keys():
        return None
    entries, total = list(abroad.values()), sum(us.values(), Decimal(0))
    if in_full or not missing:
        if (rates := _rates(entries, total, filed, year)) is not None:
            unsure = not in_full and missing is None and expected > filed and bool(
                some_that_fit({i: e.dollars for i, e in abroad.items()} | dict(us), expected - filed))
            return Reading(rates, unsure)
        if in_full or missing is not None:
            return None
    every = {i: e.dollars for i, e in abroad.items()} | dict(us)
    if missing is None and expected > filed and some_that_fit(every, expected - filed):
        return None  # it has a reason to the dollar at the calculator's rate
    if missing and abs(expected - sum((us[i] for i in missing), Decimal(0)) - filed) <= 1:
        return None
    ways = [missing] if missing else [
        frozenset(some) for size in range(1, len(us) + 1) for some in itertools.combinations(us, size)] if len(us) <= _MOST else []
    found = [rates for way in ways if (rates := _rates(
        entries, sum((a for i, a in us.items() if i not in way), Decimal(0)), filed, year)) is not None]
    return Reading(found[0]) if len(found) == 1 else None


# ── the rows of Schedule B ───────────────────────────────────────────────────
Matched = Literal["same", "rate"]


def match_rows(theirs: Mapping[str, int], ours: list[Part], abroad: Mapping[str, Entry], us: Mapping[str, Decimal],
               year: int) -> tuple[dict[str, tuple[str, Matched]], list[Part], list[str]]:
    """Which row of the return is which here, since nothing prescribes an order of the payers: first those with the same amount, then
    those a dollar apart, then interest from abroad at another posted rate. Returns that, and what is left on both sides."""
    out: dict[str, tuple[str, Matched]] = {}
    left, rest = list(ours), {line: amount for line, amount in theirs.items() if amount}

    def at_a_rate(amount: int, part: Part) -> bool:
        inside = [abroad[i] for i in part.papers if i in abroad]
        return bool(inside) and fits_dollar(inside, amount - irs_round(sum((us.get(i, Decimal(0)) for i in part.papers), Decimal(0))), year)

    tests: list[tuple[Matched, Callable[[int, Part], bool]]] = [
        ("same", lambda a, p: a == p.amount), ("same", lambda a, p: abs(a - p.amount) <= 1), ("rate", at_a_rate)]
    for how, test in tests:
        for line, amount in sorted(rest.items(), key=lambda row: row[1]):
            near = sorted((p for p in left if test(amount, p)), key=lambda p: abs(p.amount - amount))
            if near:
                out[line] = (near[0].line, how)
                left.remove(near[0])
                del rest[line]
    return out, left, list(rest)
