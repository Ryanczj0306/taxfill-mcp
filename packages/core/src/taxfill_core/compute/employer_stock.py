"""Shares from an employer that were sold: the right cost of each sale, its parts, and what a wash sale moves.

The cost is what the person paid and what was taxed as pay. "A broker may not increase initial basis for income recognized upon
the exercise of a compensatory option or the vesting or exercise of other equity-based compensation arrangements" (26 CFR
1.6045-1(d)(6)(ii)(A)), so box 1e of Form 1099-B has the first part alone, or 0, or nothing.

Read 2026-12-24: IRC 83, 421 to 423, 1091; 26 CFR 1.83-4, 1.421-2, 1.422-1, 1.423-2, 1.1091-1; Pub. 525 (2025), pp. 11-14;
Pub. 550 (2025), ch. 4; Pub. 551 (2025), p. 10; Instructions for Form 8949 (2025); Forms 3921 and 3922; General Instructions for
Forms W-2 and W-3 (2025), pp. 17-18. investments.py writes Form 8949 from this, nonresident.py Schedule NEC.

A paper comes before an answer: a question is asked only where no paper settles it."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from taxfill_core.compute import w2
from taxfill_core.compute.engine import Check, money
from taxfill_core.compute.models import FactDocument, Note, Ref, ReturnFacts
from taxfill_core.compute.questions import SHARE_SOURCES
from taxfill_core.compute.sheet import answer, box
from taxfill_core.compute.shared import EXCHANGE, read_day
from taxfill_core.knowledge import Citation

__all__ = ["CITATIONS", "OWN", "PAPERS", "Sale", "Shares", "all_sold", "asked_about", "is_many", "kept_options", "paper_names_a_plan", "printed", "work"]

OWN, RSU, RESTRICTED, ESPP, OPTION, ISO, OTHER = SHARE_SOURCES
PAPERS = {"3921": ISO, "3922": ESPP}
_PRICE = {"3921": "3", "3922": "5"}      # what was paid for one share
_NUMBER = {"3921": "5", "3922": "6"}     # how many came
_SURE = Decimal(1)                       # amounts of two papers that differ by no more than their rounding
_SHARES = Decimal("0.0005")
_WINDOW = timedelta(days=30)
_ZERO = Decimal(0)
_SPLITS = tuple(map(Decimal, ("1.5", *"2 3 4 5 6 7 8 10 15 20 25 50 100".split())))  # what one share usually becomes
_ROUND_SHARES = (Decimal("0.85"), Decimal("0.90"), Decimal("0.95"))  # what a plan's price is of the value
_DEFERRED = frozenset({"GG", "HH"})      # box 12: section 83(i), pay that is taxed in a later year
# Salary put into a retirement plan is in box 5 and not in box 1 (General Instructions for Forms W-2 and W-3 (2025), p. 18).
_IN_BOX_5_ALONE = frozenset({"D", "E", "F", "G", "S"})

CITATIONS = (
    Citation(source="26 CFR 1.83-4(b)(1): the cost is any amount paid and any amount included in income",
             url="https://www.ecfr.gov/current/title-26/section-1.83-4"),
    Citation(source="26 CFR 1.421-2(b)(1): pay for shares of a purchase plan or an incentive option is income of the year of the sale",
             url="https://www.ecfr.gov/current/title-26/section-1.421-2"),
)


@dataclass(frozen=True)
class Sale:
    """One Form 1099-B. ``cost``: the right one, with what an earlier wash sale added. ``pay``: the part of it that was taxed as
    pay, or is on this return. ``off_w2``: of the pay, what no Form W-2 shows. ``disallowed``: the part of the loss that a wash
    sale takes away now. ``many``: a broker's total of many lots."""

    document: FactDocument
    plan: str
    cost: Decimal
    paid: Decimal = _ZERO
    pay: Decimal = _ZERO
    off_w2: Decimal = _ZERO
    disallowed: Decimal = _ZERO
    many: bool = False
    held: bool | None = None  # of a purchase plan: whether both holding periods were kept, where a paper says it
    replaced: Decimal = _ZERO  # how many of the shares a wash sale is about
    elsewhere: bool = False  # there are more in the 61 days, and an earlier loss has gone to them
    inputs: tuple[Ref, ...] = ()

    @property
    def shown(self) -> Decimal | None:
        return money(self.document, "1e")

    @property
    def wash(self) -> bool:
        """Also where the broker counted a wash sale and there is none: code W then stands with 0 (Instructions for Form 8949)."""
        return bool(self.disallowed or money(self.document, "1g"))


@dataclass(frozen=True)
class _Option:
    """Shares of an incentive option, for one share of the day of the sale. ``least``: the pay where the limit to the gain holds."""

    paper: FactDocument
    count: Decimal
    price: Decimal
    value: Decimal
    spread: Decimal
    least: Decimal


@dataclass
class _Told:
    """Shares that the answer for one day of sales tells of and no paper shows. They stand on one line in the order they came, and
    each window of 61 days is a stretch of it, because the windows are equally long: from ``start``, ``size`` of them."""

    company: str
    day: date
    said: Decimal
    start: Decimal
    size: Decimal


@dataclass
class Shares:
    """``sales``: every sale whose cost is worked out here. ``plain``: those where the broker's cost stands."""

    sales: dict[str, Sale] = field(default_factory=dict)
    plain: set[str] = field(default_factory=set)
    notes: list[Note] = field(default_factory=list)

    @property
    def off_w2(self) -> Decimal:
        return sum((s.off_w2 for s in self.sales.values()), _ZERO)

    @property
    def off_w2_inputs(self) -> list[Ref]:
        """What the pay on Schedule 1 line 8k was worked from."""
        out: list[Ref] = []
        for ref in (r for s in self.sales.values() if s.off_w2 for r in s.inputs):
            if ref not in out:
                out.append(ref)
        return out


# ── reading ──────────────────────────────────────────────────────────────────
def _day(d: FactDocument, name: str) -> date | None:
    found = read_day(d.boxes.get(name))
    return date.fromisoformat(found) if found and found[0].isdigit() else None


def _number(d: FactDocument, name: str) -> Decimal | None:
    raw = str(d.boxes.get(name) or "").replace(",", "").removeprefix("$").strip()
    try:
        return Decimal(raw) if raw else None
    except ArithmeticError:
        return None


def _years(day: date, more: int) -> date:
    try:
        return day.replace(year=day.year + more)
    except ValueError:  # February 29
        return date(day.year + more, 2, 28)


def is_many(d: FactDocument) -> bool:
    """A broker's total of many sales has no single day."""
    return _day(d, "1c") is None or _day(d, "1b") is None


_COUNT = re.compile(r"\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:sh|shs|shr|shrs|share|shares)\b\.?\s*(?:of\s+)?", re.IGNORECASE)


def _told(d: FactDocument) -> Decimal | None:
    """The number of shares in box 1a: "100 sh. XYZ Co." is the example that the form itself prints."""
    found = _COUNT.match(str(d.boxes.get("1a") or ""))
    return Decimal(found[1].replace(",", "")) if found else None


def _company(d: FactDocument) -> str:
    return w2.same_name(_COUNT.sub("", str(d.boxes.get("1a") or ""), count=1))


def _one_company(a: str, b: str) -> bool:
    """A name nobody typed tells no two companies apart."""
    return not a or not b or a.startswith(b[:8]) or b.startswith(a[:8])


def _name(p: FactDocument) -> str:
    """The company on a Form 3921 or 3922."""
    return w2.same_name(str(p.boxes.get("corporation_name") or p.boxes.get("transferor_name") or p.payer or ""))


def _of_owner(facts: ReturnFacts, d: FactDocument, kind: str) -> list[FactDocument]:
    return [x for x in facts.documents if x.kind == kind and ("joint" in (d.owner, x.owner) or x.owner == d.owner)]


def paper_names_a_plan(facts: ReturnFacts) -> bool:
    """Form 3921 or 3922, code V in box 12, or a label of box 14 says that the person has shares from an employer."""
    return any(d.kind in PAPERS or d.kind == "W-2" and (
        w2.box14_labels(d) & w2.SHARE_PAY.keys() or any(code == "V" for _, code, _ in w2.box12(d))) for d in facts.documents)


def printed(d: FactDocument) -> Decimal:
    return money(d, "1e") or _ZERO


class _Reader:
    def __init__(self, check: Check, sold: list[FactDocument]):
        self.check, self.facts, self.sold = check, check.facts, sold
        self.out = Shares()
        self.options: dict[str, _Option] = {}
        self.used: dict[tuple[date, str | None], Decimal] = {}  # of the shares on papers, those that a loss has gone to
        self.heads: set[str] = set()
        self.told: list[_Told] = []
        self.front: dict[str, Decimal] = {}  # and of the told ones, by company: all before this place on the line

    # what is asked of one sale
    def said(self, d: FactDocument, question: str) -> Any:
        return self.facts.answers.get(f"{d.id}.{question}")

    def unknown(self, d: FactDocument, question: str) -> bool:
        return f"{d.id}.{question}" in self.facts.unknown

    def need(self, d: FactDocument, question: str) -> Any:
        return self.check.need(question, d.id)

    def refuse(self, code: str, d: FactDocument, **params: Any) -> None:
        self.check.refuse(code, document_id=d.id, person=d.id, **params)

    def lack(self, code: str, d: FactDocument, **params: Any) -> None:
        """A stop that another paper, or another look at an answer, can settle: no case that is not covered."""
        self.check.add("missing", code, document_id=d.id, person=d.id, **params)

    def against(self, d: FactDocument, questions: list[str], boxes: Iterable[str] = ()) -> None:
        self.check.add("missing", "facts_contradict", document_id=d.id, person=d.id, questions=questions,
                       **({"boxes": list(boxes)} if boxes else {}))

    def note(self, code: str, **params: Any) -> None:
        self.out.notes.append(Note(code=code, params=params))

    def count(self, d: FactDocument) -> Decimal | None:
        told, said = _told(d), self.said(d, "share_count")
        if told is None:
            return self.above_zero(d, "share_count")
        if said is not None and abs(said - told) > _SHARES:
            self.against(d, ["share_count"], ["1a"])
            return None
        return told

    def above_zero(self, d: FactDocument, question: str) -> Decimal | None:
        said = self.need(d, question)
        if said is not None and said <= 0:
            self.against(d, [question])
            return None
        return said

    def shares(self, d: FactDocument) -> Decimal | None:
        """:meth:`count` without asking."""
        told = _told(d)
        return self.said(d, "share_count") if told is None else told

    def refs(self, d: FactDocument, *questions: str) -> list[Ref]:
        return [answer(f"{d.id}.{q}") for q in questions if self.said(d, q) is not None]

    # ── which plan ───────────────────────────────────────────────────────────
    def papers(self, d: FactDocument, plan: str = "") -> list[FactDocument]:
        """The Forms 3921 and 3922 of the day these shares came: box 2, and never box 7, the day they left. Where one of them names
        the company that was sold, those of other companies are not among them."""
        day, mine = _day(d, "1b"), _company(d)
        found = [] if day is None else [p for kind, name in PAPERS.items() if plan in ("", name)
                                        for p in _of_owner(self.facts, d, kind) if _day(p, "2") == day]
        return [p for p in found if mine and _name(p) and _one_company(mine, _name(p))] or found

    def fits(self, d: FactDocument, p: FactDocument) -> bool:
        """The broker's cost is the price on this paper, or its value on that day, for the shares that were sold."""
        count, shown = self.shares(d), money(d, "1e")
        prices = [_number(p, _PRICE[p.kind]), _number(p, "4")]
        return bool(count and shown) and any(x and abs(x * count - shown) <= _SURE for x in prices)

    def split_shown(self, d: FactDocument, p: FactDocument) -> Decimal | None:
        """What one share of the paper has become, where the broker's cost shows it: it is the price for so many shares fewer."""
        count, shown = self.shares(d), money(d, "1e")
        if not count or not shown:
            return None
        near = min(_SURE, shown / 1000)
        return next((n for x in (_number(p, _PRICE[p.kind]), _number(p, "4")) for n in _SPLITS
                     if x and abs(x * count / n - shown) <= near), None)

    def paper_of(self, d: FactDocument) -> FactDocument | None:
        """The one Form 3921 or 3922 of these shares, without asking."""
        found = [p for p in self.papers(d) if self.fits(d, p)]
        said = self.said(d, "share_source")
        if not found and said in (ESPP, ISO):
            found = self.papers(d, said)
            return found[0] if len(found) == 1 else None
        return found[0] if len({p.kind for p in found}) == 1 else None

    def from_paper(self, p: FactDocument) -> list[FactDocument]:
        return [d for d in self.facts.documents if d.kind == "1099-B" and self.paper_of(d) is p]

    def plan(self, d: FactDocument) -> tuple[str | None, FactDocument | None]:
        said, paper = self.said(d, "share_source"), self.paper_of(d)
        if paper is not None and self.fits(d, paper):
            if said not in (None, PAPERS[paper.kind]):
                self.against(d, ["share_source"], ["1b", "1e"])
                return None, None
            return PAPERS[paper.kind], paper
        if said is None:
            self.need(d, "share_source")
            return None, None
        if said in (ESPP, ISO) and paper is None and self.papers(d, said):  # two purchases on one day, and the cost is neither price
            self.lack("share_paper_not_clear", d)
            return None, None
        return said, paper

    def own_money(self, d: FactDocument) -> None:
        """The broker's cost stands, unless the papers say that these shares are from a plan. A cost of 0 is no price on the market."""
        shown = money(d, "1e")
        same = [p for p in self.papers(d) if _company(d) and _name(p) and _one_company(_company(d), _name(p))
                and (not shown or self.split_shown(d, p))]
        if same:
            self.against(d, ["share_source"], ["1b", "1e"])
        elif shown is not None and not shown:
            self.against(d, ["share_source"], ["1e"])
        else:
            self.out.plain.add(d.id)

    # ── the cost ─────────────────────────────────────────────────────────────
    def split(self, d: FactDocument, p: FactDocument | None = None) -> Decimal | None:
        """How many shares one share of that day has become. The price or value on a paper of the day belongs to the shares of the
        day, and a split leaves the cost of the lot as it is. The broker's own cost shows that there was none, or that there was one."""
        if _day(d, "1b") == _day(d, "1c") or p is not None and self.fits(d, p):
            return Decimal(1)
        said = self.above_zero(d, "share_split")
        shown = self.split_shown(d, p) if p is not None else None
        if said is not None and shown is not None and said != shown:
            self.against(d, ["share_split"], ["1e"])
            return None
        return said

    def fell(self, d: FactDocument, value: Decimal, count: Decimal) -> None:
        """A price far below the value on the paper can be a fall, or a split that nobody thought of."""
        if self.said(d, "share_split") == 1 and (price := (money(d, "1d") or _ZERO) / count) <= value * 2 / 3:
            self.note("share_price_fell_or_split", document_id=d.id, value=f"{value:f}", price=f"{price:.2f}")

    def adjusted(self, d: FactDocument) -> Decimal | None:
        """The right cost as the broker's supplement prints it. Never 0: nothing that vests is worth nothing."""
        said = self.said(d, "adjusted_cost")
        if said is not None and not said:
            self.lack("share_cost_not_shown", d)
            return None
        return said

    def by_value(self, d: FactDocument) -> tuple[Decimal, list[Ref]] | None:
        """The supplement's cost, or without one the value of a share on the day times the number of shares."""
        if (cost := self.adjusted(d)) is not None:
            # The cost of the whole statement, or of one share, typed for this sale. Shares held for years can have gained much.
            price = money(d, "1d")
            if price and (cost >= price * Decimal("1.5") or cost * 10 <= price):
                self.note("share_cost_far_from_price", document_id=d.id, adjusted=_dollars(cost), amount=_dollars(price))
            return cost, self.refs(d, "adjusted_cost")
        if self.said(d, "adjusted_cost") is not None:
            return None
        if not self.unknown(d, "adjusted_cost"):
            self.need(d, "adjusted_cost")
            return None
        if is_many(d) or self.unknown(d, "share_value"):
            self.lack("share_cost_not_shown", d)
            return None
        value, count, split = self.above_zero(d, "share_value"), self.count(d), self.split(d)
        if not value or not count or not split:
            return None
        self.fell(d, value, count)
        return _cents(value / split * count), self.refs(d, "share_value", "share_count", "share_split")

    def read(self, d: FactDocument) -> Sale | None:
        """The cost and its parts, before anything about a wash sale or the Form W-2."""
        plan, paper = self.plan(d)
        if plan is None:
            return None
        if plan == OWN:
            self.own_money(d)
            return None
        if plan == OTHER:
            self.refuse("share_source_not_covered", d)
            return None
        if _day(d, "1c") is not None and not str(d.boxes.get("1b") or "").strip():
            self.check.need_box(d, "1b")  # one sale, and only the person's own papers may have the day: no total of many
            return None
        held = _day(d, "1b"), _day(d, "1c")
        # "The section 1202 exclusion applies only to QSB stock held for more than 5 years" (Instructions for Schedule D (2025), p. 7).
        if None not in held and held[1] > _years(held[0], 5) and self.need(d, "small_company_shares"):
            self.refuse("small_company_shares_not_covered", d)
        self.work_abroad(d, paper)
        many = is_many(d)
        if many and self.lots(d):
            return None
        found = self.of_plan(d, plan, paper, many)
        if found is not None and many and found.cost > (money(d, "1d") or _ZERO) + _cent:
            self.lack("lot_with_a_loss_in_a_total", d)  # a total below its cost has a lot with a loss, whatever the answer is
        return found

    def of_plan(self, d: FactDocument, plan: str, paper: FactDocument | None, many: bool) -> Sale | None:
        if plan == ISO:
            return self.incentive(d, paper, many)
        if plan == ESPP:
            return self.purchase(d, paper, many)
        refs: list[Ref] = []
        if plan == RESTRICTED:
            chosen = self.need(d, "section_83b_copy")
            if chosen == "without_copy":
                self.lack("section_83b_copy_needed", d)
            refs = self.refs(d, "section_83b_copy")
        elif plan == OPTION and not many and _day(d, "1b").year == self.facts.year and not self.codes_v(d):
            self.lack("option_kind_not_clear", d)  # no Form 3921 and no code V: which kind of option decides about the pay
            return None
        return self.by_day(d, plan, many, refs)

    def by_day(self, d: FactDocument, plan: str, many: bool, refs: list[Ref]) -> Sale | None:
        """Pay of the day the shares came: RSU, restricted stock, an option of the ordinary kind, a plan outside section 423."""
        found = self.by_value(d)
        if found is None:
            return None
        cost, told = found
        shown = money(d, "1e")
        if shown and shown < cost - _SURE:
            paid = shown
        elif plan == RSU:
            paid = _ZERO
        else:  # box 1e is empty or 0, or the broker has added the pay already: it does not say what was paid
            paid = self.need(d, "share_price_paid")
            if paid is None:
                return None
            if paid > cost + _SURE:
                self.against(d, ["share_price_paid", "adjusted_cost" if self.said(d, "adjusted_cost") is not None else "share_value"])
                return None
            paid = min(paid, cost)
        return Sale(d, plan, cost, paid, cost - paid, many=many, inputs=(*told, *refs, *self.refs(d, "share_price_paid", "taxed_as_pay")))

    def lots(self, d: FactDocument) -> bool:
        """A loss hides in a total of many lots, and with it a wash sale."""
        lost = bool(self.need(d, "loss_in_a_lot") or money(d, "1g"))
        if lost:
            self.lack("lot_with_a_loss_in_a_total", d)
        return lost

    def purchase(self, d: FactDocument, p: FactDocument | None, many: bool) -> Sale | None:
        if p is not None and not many:
            return self.purchase_by_paper(d, p)
        named = _of_owner(self.facts, d, "3922") or any(
            w2.SHARE_PAY.get(label) == "espp_sold" for x in _of_owner(self.facts, d, "W-2") for label in w2.box14_labels(x))
        if not named:
            under = self.need(d, "plan_under_423")
            if under is None:
                return None
            if under is False:  # the discount was pay in the year of the purchase, as with an ordinary option
                return self.by_day(d, OPTION, many, self.refs(d, "plan_under_423"))
        cost = self.adjusted(d)
        if cost is None:
            if self.unknown(d, "adjusted_cost") and not many:
                self.check.add("missing", "document_missing", document_kind="3922", owner=d.owner)
            elif self.unknown(d, "adjusted_cost"):
                self.lack("share_cost_not_shown", d)
            elif self.said(d, "adjusted_cost") is None:
                self.need(d, "adjusted_cost")
            return None
        shown = money(d, "1e")
        if not shown:  # the price paid is on neither paper, and the pay of the year hangs on it
            self.lack("share_lots_apart", d)
            return None
        return Sale(d, ESPP, cost, min(shown, cost), max(_ZERO, cost - shown), many=many,
                    inputs=(*self.refs(d, "adjusted_cost", "plan_under_423", "taxed_as_pay"),))

    def boxes(self, p: FactDocument, *names: str) -> list[Decimal] | None:
        out = [_number(p, name) for name in names]
        for name, value in zip(names, out):
            if value is None:
                self.check.need_box(p, name)
        return None if None in out else out

    def of_paper(self, d: FactDocument, p: FactDocument) -> tuple[Decimal, Decimal] | None:
        """(shares sold, shares that one share of the paper has become)."""
        count, split = self.count(d), self.split(d, p)
        came = self.boxes(p, _NUMBER[p.kind])
        if count is None or split is None or came is None:
            return None
        sold = sum((self.shares(x) or _ZERO for x in self.from_paper(p)), _ZERO)
        if max(count, sold) > came[0] * split + _SHARES:  # more were sold than came: a split, or another lot
            if self.said(d, "share_split") is not None:
                self.against(d, ["share_split"], ["1a"])
            else:
                self.check.add("missing", "facts_contradict", document_id=d.id, boxes=["1a"])
            return None
        return count, split

    def purchase_by_paper(self, d: FactDocument, p: FactDocument) -> Sale | None:
        given, prices, granted, bought = self.of_paper(d, p), self.boxes(p, "3", "4", "5"), _day(p, "1"), _day(p, "2")
        if granted is None:
            self.check.need_box(p, "1")
        proceeds = money(d, "1d")
        if given is None or prices is None or granted is None or proceeds is None:
            return None
        (count, split), sold = given, _day(d, "1c")
        first, value, price = (x / split for x in prices)
        self.fell(d, value, count)
        # "until the end of the later of the 1-year period after the stock was transferred to you or the 2-year period after the
        # option was granted" (Pub. 525 (2025), p. 12)
        early = sold <= _years(granted, 2) or sold <= _years(bought, 1)
        if early:
            pay = max(_ZERO, value - price)  # "isn't limited to your gain" (p. 13)
            names = ("4", "5")
        else:
            counted, names = self.price_at_grant(p, *prices), ("3", "5", "8")
            if counted is None:
                return None
            pay = max(_ZERO, min(first - counted / split, proceeds / count - price))
        found = self.with_paper(d, p, _cents(price * count), _cents(pay * count), names)
        return found and replace(found, held=not early)

    def price_at_grant(self, p: FactDocument, first: Decimal, value: Decimal, price: Decimal) -> Decimal | None:
        """Box 8. "If the exercise price per share was fixed or determinable on the date shown in box 1, then box 8 will be
        blank": not every blank box can be read so. A price below 85% of the first day's value, or not below that value, followed
        the day of the purchase (IRC 423(b)(6)), and so did one that is a round share of the value of that day alone."""
        if (told := _number(p, "8")) is not None:
            return told
        def round_share(x: Decimal) -> bool:
            return x > 0 and any(abs(price / x - s) <= Decimal("0.0005") for s in _ROUND_SHARES)

        later = round_share(value)
        if first > 0 and price >= first * Decimal("0.85") - Decimal("0.01") and price < first and (round_share(first) or not later):
            return price
        if not later:
            self.check.need_box(p, "8")
            return None
        counted = price / value * first
        self.note("form_3922_box_8_worked_out", document_id=p.id, price=f"{counted:.2f}")
        return counted

    def with_paper(self, d: FactDocument, p: FactDocument, paid: Decimal, pay: Decimal, names: Iterable[str]) -> Sale | None:
        shown = money(d, "1e")
        if shown and abs(shown - paid) <= _SURE:
            paid = shown  # the broker's cents
        cost, said = paid + pay, self.adjusted(d)
        if said is not None and abs(said - cost) > max(_SURE, cost / 1000):
            self.lack("share_costs_disagree", d, adjusted=f"{said:.2f}", worked=f"{cost:.2f}")
            return None
        refs = [*(box(p.id, name) for name in ("1", "2", *names, _NUMBER[p.kind]) if p.boxes.get(name)), box(d.id, "1d")]
        return Sale(d, PAPERS[p.kind], cost, paid, pay,
                    inputs=(*refs, *self.refs(d, "share_count", "share_split", "adjusted_cost", "taxed_as_pay")))

    def incentive(self, d: FactDocument, p: FactDocument | None, many: bool) -> Sale | None:
        came = _day(d, "1b")
        if came is not None and came.year < self.facts.year:
            self.refuse("incentive_shares_kept_not_covered", d)
            return None
        if many:
            self.lack("share_lots_apart", d)
            return None
        if p is None:
            self.check.add("missing", "document_missing", document_kind="3921", owner=d.owner)
            return None
        given, prices, proceeds = self.of_paper(d, p), self.boxes(p, "3", "4"), money(d, "1d")
        if given is None or prices is None or proceeds is None:
            return None
        count, split = given
        price, value = (x / split for x in prices)
        self.fell(d, value, count)
        spread, gain = max(_ZERO, value - price), max(_ZERO, proceeds / count - price)
        self.options[d.id] = option = _Option(p, count, price, value, spread, min(spread, gain))
        return self.option_sale(d, option, _ZERO) if spread <= gain else Sale(d, ISO, _cents(price * count))  # then wash() settles the pay

    def option_sale(self, d: FactDocument, o: _Option, replaced: Decimal) -> Sale | None:
        """"does not apply if the disposition is a sale or exchange with respect to which a loss (if sustained) would not be
        recognized", as in a wash sale (26 CFR 1.422-1(b)(2)(ii)): the limit to the gain falls away. Share by share: section
        422(c)(2) speaks of "a share"."""
        pay = o.least * o.count + (o.spread - o.least) * replaced
        return self.with_paper(d, o.paper, _cents(o.price * o.count), _cents(pay), ("3", "4"))

    def codes_v(self, d: FactDocument) -> dict[tuple[str, str], Decimal]:
        return w2.box12_amounts(_of_owner(self.facts, d, "W-2"), frozenset({"V"}))

    # ── work abroad ──────────────────────────────────────────────────────────
    def work_abroad(self, d: FactDocument, p: FactDocument | None) -> None:
        """Pay for work done abroad as a nonresident counts for the cost only if somebody could tax it (IRC 83(c)(4) with 72(w)),
        and no paper says so. It is pay for the time from the grant until the shares came (26 CFR 1.861-4(b)(2)(ii)(F))."""
        granted, came, home = _day(p, "1") if p is not None else None, _day(d, "1b"), self.facts.residency
        if came is None and d.boxes.get("2_short_term"):  # a total of lots that were held for a year at most
            came = date(self.facts.year - 1, 1, 1)
        if home.citizen or came is not None and home.status == "resident" and came.year >= self.facts.year:
            return
        given = (home.result or {}).get("inputs") or {}
        periods = sorted((x for x in given.get("visa_periods") or ()), key=lambda x: str(x["start"]))
        first = str(given.get("first_us_entry") or (periods[0]["start"] if periods else ""))
        if first and granted is not None and granted.isoformat() >= first:
            return
        if home.status == "resident" and came is not None and periods:
            working = next((str(x["start"]) for x in periods if not str(x["status"]).strip().upper().startswith(EXCHANGE)), "")
            if working and came.year > int(working[:4]):  # a resident from the year after at the latest
                return
        if self.need(d, "grant_work_abroad"):
            self.refuse("share_pay_from_abroad_not_covered", d)

    # ── the pay on the Form W-2 ──────────────────────────────────────────────
    def check_pay(self, found: list[Sale]) -> list[Sale]:
        """The cost holds the pay only where the pay is taxed. For shares of a section 423 plan and incentive options what is on no
        Form W-2 goes on Schedule 1 line 8k (Pub. 525 (2025), p. 12); for the others the form is wrong and the employer has to
        correct it."""
        out = []
        for owner in dict.fromkeys(s.document.owner for s in found):
            mine = [s for s in found if s.document.owner == owner]
            forms = _of_owner(self.facts, mine[0].document, "W-2")
            out += self.of_the_day([s for s in mine if s.plan not in (ESPP, ISO)], forms)
            out += self.of_the_sale([s for s in mine if s.plan in (ESPP, ISO)], forms)
        return out

    def need_pay(self, s: Sale) -> Decimal | None:
        """The answer, and with the open question the amount to look for."""
        d = s.document
        if self.said(d, "taxed_as_pay") is None and not self.unknown(d, "taxed_as_pay"):
            self.check.add("missing", "question_open", question="taxed_as_pay", person=d.id, amount=_dollars(s.pay))
            return None
        return self.need(d, "taxed_as_pay")

    def of_the_day(self, mine: list[Sale], forms: list[FactDocument]) -> list[Sale]:
        year, five = self.facts.year, [a for d in forms if not d.projected and (a := money(d, "5"))]
        shown = {"V": sum(w2.box12_amounts(forms, frozenset({"V"})).values(), _ZERO), "rsu": _labels(forms, "rsu")}
        for plan in dict.fromkeys(s.plan for s in mine):
            these = [s for s in mine if s.plan == plan and s.pay > 0]
            # A total of many lots has no year of its own: only a paper that covers all of them says it for this one.
            dated = [s for s in these if (day := _day(s.document, "1b")) is None or day.year == year]
            total, on_form = sum((s.pay for s in dated), _ZERO), shown["V" if plan == OPTION else "rsu"]
            covered = on_form >= total - _SURE
            now = [s for s in dated if _day(s.document, "1b") is not None]
            for s in these:
                d = s.document
                if s in dated and covered:
                    continue
                paid = self.need_pay(s)
                if paid is not None and paid < s.pay - _SURE:
                    self.lack("share_pay_not_on_w2", d, amount=_dollars(s.pay - paid))
            if five and now and sum(five) < sum(s.pay for s in now) - _SURE:  # this pay is in box 5 too, which has no limit
                self.lack("share_pay_not_on_w2", now[0].document, amount=_dollars(sum(s.pay for s in now) - sum(five)))
        return mine

    def of_the_sale(self, mine: list[Sale], forms: list[FactDocument]) -> list[Sale]:
        """This pay stands in box 1 and never in boxes 3 and 5 (Instructions for Forms W-2 and W-3 (2025), p. 17), so box 1 with
        the deferrals of box 12 has to be larger than box 5 by at least that much. It can only contradict, never prove. A pay stub shows
        no box 5: the one of the Form W-2 it stands in for is worked out from its gross pay."""
        due = [s for s in mine if s.pay > 0]
        if not due:
            return mine
        total, room = sum((s.pay for s in due), _ZERO), None
        if forms and all(money(d, "5") and not d.projected for d in forms):
            room = sum((max(_ZERO, (money(d, "1") or _ZERO) + sum(w2.box12_amounts([d], _IN_BOX_5_ALONE).values()) - money(d, "5"))
                        for d in forms), _ZERO)
        on_form: dict[str, Decimal] = {}
        for plan, sure, bare in ((ESPP, "espp_sold", "espp"), (ISO, "iso_sold", "iso")):
            these = [s for s in due if s.plan == plan]
            pay, label = sum((s.pay for s in these), _ZERO), _labels(forms, sure)
            if len({s.plan for s in due}) == 1:
                label += _labels(forms, "sold")
            if not label and room is not None and room >= total - _SURE and _labels(forms, bare) >= pay - _SURE:
                label = _labels(forms, bare)  # "ESPP" alone can also be the money that was put into the plan
            for s in these:
                if label > 0 or _labels(forms, sure):
                    on_form[s.document.id] = min(s.pay, label)
                    label -= on_form[s.document.id]
                elif (said := self.need_pay(s)) is not None:
                    on_form[s.document.id] = min(s.pay, said)
        if len(on_form) < len(due):
            return mine
        there = sum(on_form.values(), _ZERO)
        if room is not None and there > room + _SURE:
            told = [s.document for s in due if self.said(s.document, "taxed_as_pay")]
            if told:
                self.check.add("missing", "share_pay_over_w2", document_id=told[0].id, person=told[0].id, amount=_dollars(there),
                               room=_dollars(room))
                return mine
            for s in due:  # a label that the amounts of the same form contradict
                if (said := self.need_pay(s)) is not None:
                    on_form[s.document.id] = min(s.pay, said)
        elif room and not there and abs(room - total) <= Decimal("0.01"):
            self.note("share_pay_may_be_on_w2", document_id=due[0].document.id, amount=_dollars(total))
        out = [replace(s, off_w2=s.pay - on_form[s.document.id]) if s.pay > 0 else s for s in mine]
        left = [s for s in out if s.off_w2 >= Decimal("0.5")]
        if left:
            self.note("share_pay_added", documents=[s.document.id for s in left], amount=_dollars(sum(s.off_w2 for s in left)))
        return [replace(s, off_w2=_ZERO) if s not in left else s for s in out]

    # ── wash sales ───────────────────────────────────────────────────────────
    def of_company(self, sale: FactDocument) -> list[FactDocument]:
        """Every sale of this company's shares that has a day of its own."""
        mine = _company(sale)
        return [d for d in self.facts.documents if d.kind == "1099-B" and not is_many(d) and _one_company(mine, _company(d))]

    def arrivals(self, sale: FactDocument) -> list[tuple[date, Decimal, str | None]]:
        """(day, shares, the Form 1099-B they were sold on) of the shares of this company that the papers show, besides the ones
        that were sold here. What was left of the same lot is among them, also where it was sold later in the year; what went
        with these shares, or before them, does not replace them."""
        out: list[tuple[date, Decimal, str | None]] = []
        mine, day, gone = _company(sale), _day(sale, "1b"), _day(sale, "1c")
        for d in self.of_company(sale):
            came, count = _day(d, "1b"), self.shares(d)
            if d.id != sale.id and count and (came != day or _day(d, "1c") > gone):
                out.append((came, count, d.id))
        for p in self.facts.documents:
            came = _day(p, "2") if p.kind in PAPERS else None
            number = _number(p, _NUMBER[p.kind]) if came else None
            if not number or _name(p) and mine and not _one_company(mine, _name(p)):
                continue
            if (kept := self.left_of(p)) > 0:
                out.append((came, kept, None))
        return sorted(out, key=lambda x: (x[0], x[2] is None))

    def left_of(self, p: FactDocument) -> Decimal:
        """The shares of a Form 3921 or 3922 that were not sold on this return."""
        sold = self.from_paper(p)
        split = max((self.said(d, "share_split") or Decimal(1) for d in sold), default=Decimal(1))
        return (_number(p, _NUMBER[p.kind]) or _ZERO) * split - sum((self.shares(d) or _ZERO for d in sold), _ZERO)

    def in_window(self, d: FactDocument) -> list[tuple[date, Decimal, str | None]]:
        sold = _day(d, "1c")
        return [x for x in self.arrivals(d) if abs(x[0] - sold) <= _WINDOW]

    def free(self, d: FactDocument) -> list[tuple[date, Decimal, str | None]]:
        """Of these, what no other loss has gone to: "The acquisition of any share of stock ... which results in the
        nondeductibility of a loss ... shall be disregarded in determining the deductibility of any other loss" (26 CFR 1.1091-1(e))."""
        left = [(day, n - self.used.get((day, id_), _ZERO), id_) for day, n, id_ in self.in_window(d)]
        return [x for x in left if x[1] > 0]

    def asked(self, d: FactDocument) -> FactDocument:
        """The sale that the question about other shares is asked of: one for all sales of this company on a day."""
        same = [x for x in self.of_company(d) if _day(x, "1c") == _day(d, "1c")]
        if told := [x for x in same if self.said(x, "replacement_shares") is not None]:  # two answers after a day was changed: the larger
            return max(told, key=lambda x: self.said(x, "replacement_shares"))
        first = next((x for x in same if x.id in self.heads or self.unknown(x, "replacement_shares")), d)
        self.heads.add(first.id)
        return first

    def told_of(self, d: FactDocument) -> _Told | None:
        """The other shares of the 61 days that only the answer has."""
        company, sold = _company(d), _day(d, "1c")
        before = [t for t in self.told if _one_company(t.company, company)]
        if before and before[-1].day == sold:
            return before[-1]
        head = self.asked(d)
        said = self.need(head, "replacement_shares")
        if said is None:
            return None
        if said and self.need(head, "replacement_in_ira"):
            # Rev. Rul. 2008-5: lost for good, and no cost goes up
            self.check.refuse("loss_replaced_in_ira_not_covered", document_id=d.id, person=head.id)
            return None
        shown = self.in_window(head)
        size = max(_ZERO, said - sum((n for _, n, _ in shown), _ZERO))
        last = before[-1] if before else None
        start = last.start + last.size if last else _ZERO
        if last and last.size and size and sold - last.day <= 2 * _WINDOW:
            # The windows of the two sales overlap: some shares can be in both answers.
            both = self.need(head, "replacement_counted")
            if both is None:
                return None
            if both > min(said, last.said):
                self.against(head, ["replacement_counted", "replacement_shares"])
                return None
            on_paper = sum((n for day, n, _ in shown if abs(day - last.day) <= _WINDOW), _ZERO)
            start -= min(max(_ZERO, both - on_paper), last.size, size)
        self.told.append(found := _Told(last.company if last else company, sold, said, start, size))
        return found

    def replaced(self, d: FactDocument) -> tuple[Decimal, bool] | None:
        """(how many of the sold shares were replaced from 30 days before to 30 days after the sale, whether a no of the person is
        all that says so). What the papers show counts, whatever the answer is. None: not known yet."""
        count = self.count(d)
        if count is None:
            return None
        there = sum((n for _, n, _ in self.free(d)), _ZERO)
        if there >= count:
            return count, False
        told = self.told_of(d)
        if told is None:
            return None
        shown = self.in_window(d)
        if not told.said and not shown and (money(d, "1g") or _ZERO) > 0:
            self.against(d, ["replacement_shares"], ["1g"])  # the broker saw other shares
            return None
        return min(count, there + self.left_told(told)), not told.said and not shown

    def left_told(self, told: _Told) -> Decimal:
        return max(_ZERO, told.start + told.size - max(told.start, self.front.get(told.company, _ZERO)))

    def rests(self, code: str, d: FactDocument, amount: Decimal) -> None:
        first, last = _around(d)
        self.note(code, document_id=d.id, amount=_dollars(amount), first=first, last=last)

    def wash(self, found: list[Sale]) -> list[Sale]:
        """Section 1091, "in the order in which the stock ... were disposed of (beginning with the earliest disposition)", on one
        day in the order they were acquired (26 CFR 1.1091-1(b)). The loss goes to the new shares "in accordance with the order of
        their acquisition" (1.1091-1(c)), into their cost, with the days the old ones were held (Pub. 550 (2025), ch. 4, Wash Sales)."""
        by_id = {s.document.id: s for s in found}
        done: set[str] = set()
        # Bought shares that an earlier loss went to are in the row as well: their cost is no longer the broker's.
        while waiting := [s.document for s in by_id.values() if not s.many and s.document.id not in done]:
            d = min(waiting, key=lambda d: (_day(d, "1c"), _day(d, "1b")))
            done.add(d.id)
            s, proceeds, option = by_id[d.id], money(d, "1d") or _ZERO, self.options.get(d.id)
            limited = option is not None and option.least < option.spread
            if not limited and s.cost - proceeds < _cent:
                continue
            if (known := self.replaced(d)) is None:
                continue
            k, bare = known
            count = self.count(d)
            if limited:
                added = s.cost - _cents(option.price * count)  # an earlier wash sale
                if bare:
                    self.rests("share_pay_rests_on_answer", d, (option.spread - option.least) * count)
                if (worked := self.option_sale(d, option, k)) is None:
                    continue
                s = by_id[d.id] = replace(worked, cost=worked.cost + added, inputs=(*worked.inputs, *(r for r in s.inputs if r not in worked.inputs)))
            loss = s.cost - proceeds
            if loss < _cent:
                continue
            if bare:
                self.rests("share_loss_rests_on_answer", d, loss)
            if k < count and self.spoken_for(d):
                s = by_id[d.id] = replace(s, elsewhere=True)
            if not k:
                continue
            taken = loss * k / count
            if limited:  # the replaced shares have the whole spread as pay, and all of the loss is theirs
                taken = min(loss, max(_ZERO, option.value * count + added - proceeds) * k / count)
            taken = _cents(taken)
            by_id[d.id] = replace(s, disallowed=taken, replaced=k, inputs=(*s.inputs, *self.refs(
                self.asked(d), "replacement_shares", "replacement_counted")))
            self.pass_on(d, k, taken, by_id)
        for s in by_id.values():
            printed_ = money(s.document, "1g")
            if printed_ and s.disallowed < printed_ - _SURE:
                self.note("wash_sale_smaller_than_box_1g", document_id=s.document.id, amount=_dollars(s.disallowed),
                          printed=_dollars(printed_))
        return list(by_id.values())

    def spoken_for(self, d: FactDocument) -> bool:
        told = self.told_on(d)
        return any(self.used.get((day, id_)) for day, _, id_ in self.in_window(d)) or (
            told is not None and self.left_told(told) < told.size)

    def told_on(self, d: FactDocument) -> _Told | None:
        """What :meth:`told_of` has found for the day of this sale."""
        return next((t for t in reversed(self.told) if t.day == _day(d, "1c") and _one_company(t.company, _company(d))), None)

    def in_order(self, d: FactDocument, k: Decimal) -> list[tuple[date | None, Decimal, str | None]] | None:
        """The shares that this loss goes to, the earliest first. The days of those that only an answer tells of are not known. They
        matter where others were sold in the year too, and not all of them are needed: then it is asked how many came first."""
        shown, told = self.free(d), self.told_on(d)
        left = self.left_told(told) if told is not None else _ZERO
        first = next((i for i, x in enumerate(shown) if x[2] is not None), None)
        if told is None or not left or first is None or k >= sum((n for _, n, _ in shown), left):
            return [*shown, (None, left, None)]
        if (before := self.need(d, "replacement_before")) is None:
            return None
        if before > told.said:
            self.against(d, ["replacement_before", "replacement_shares"])
            return None
        on_paper = sum((n for day, n, _ in self.in_window(d) if day < shown[first][0]), _ZERO)
        gone = max(_ZERO, self.front.get(told.company, _ZERO) - told.start)  # the first of them, to an earlier loss
        early = min(left, max(_ZERO, before - on_paper - gone))
        sure = sum((n for _, n, _ in shown[:first + 1]), early)
        if k > sure and left > early and any(id_ for *_, id_ in shown[first + 1:]):
            self.refuse("wash_sale_chain_not_covered", d, other=next(id_ for *_, id_ in shown[first + 1:] if id_))
            return None
        return [*shown[:first], (None, early, None), *shown[first:], (None, left - early, None)]

    def pass_on(self, d: FactDocument, k: Decimal, taken: Decimal, by_id: dict[str, Sale]) -> None:
        """The loss into the cost of the new shares: on this return where they were sold in the year too, else a note to keep."""
        sold, came, kept, away = _day(d, "1c"), _day(d, "1b"), _ZERO, _ZERO
        order = self.in_order(d, k)
        whole, left = taken, k
        for day, n, id_ in order or ():
            here = min(n, left)
            if here <= 0:
                continue
            left -= here
            if day is None:
                told = self.told_on(d)
                self.front[told.company] = max(told.start, self.front.get(told.company, _ZERO)) + here
            else:
                self.used[day, id_] = self.used.get((day, id_), _ZERO) + here
            if id_ is None:
                kept += here
                continue
            other = next(x for x in self.facts.documents if x.id == id_)
            gone, start = _day(other, "1c"), day - (sold - came)
            # Sold before this sale, or long-term by the days of the old shares: the lot would be on two rows.
            if gone < sold or (gone > _years(day, 1)) != (gone > _years(start, 1)) or id_ not in by_id and id_ not in self.out.plain:
                self.refuse("wash_sale_chain_not_covered", d, other=id_)
                return
            more = _cents(whole * here / k) if left or kept else taken - away
            away += more
            new = by_id.get(id_) or Sale(other, OWN, printed(other), paid=printed(other))
            by_id[id_] = replace(new, cost=new.cost + more, inputs=(*new.inputs, *(
                self.refs(d, "adjusted_cost", "share_value") or [box(d.id, "1d")])))
            self.out.plain.discard(id_)
        if kept > 0:
            self.note("wash_sale_keep", document_id=d.id, amount=_dollars(taken - away), shares=f"{kept.normalize():f}", days=(sold - came).days)

    # ── all of it ────────────────────────────────────────────────────────────
    def run(self) -> Shares:
        as_printed, before = set(self.facts.printed_cost), len(self.check.problems)
        found = [s for d in self.sold if (s := self.read(d)) is not None]
        if found and any(code in _DEFERRED for d in self.facts.documents if d.kind == "W-2" for _, code, _ in w2.box12(d)):
            self.check.refuse("deferred_share_pay_not_covered")
        # A loss can go into the cost of any other sale, so all of them have to be read first.
        if len(self.check.problems) == before:
            found = self.wash(found)
        # Until then the pay of an incentive option is not settled.
        found = self.check_pay(found if len(self.check.problems) == before else [s for s in found if s.document.id not in self.options])
        if self.facts.share_pay_left_out:
            found = [replace(s, off_w2=_ZERO) for s in found]
        found = [replace(s, cost=printed(s.document), disallowed=_ZERO) if s.document.id in as_printed else s for s in found]
        self.out.sales |= {s.document.id: s for s in found}
        for s in found:
            if s.plan != OWN:
                self.note("share_cost", document_id=s.document.id, printed=None if s.shown is None else _dollars(s.shown), cost=_dollars(s.cost),
                          paid=_dollars(s.paid), pay=_dollars(s.pay), added=_dollars(s.cost - s.paid - s.pay))
            if s.many and not (s.shown is not None and abs(s.shown - s.cost) < _cent and s.document.boxes.get("12")):
                self.note("list_of_lots_needed", document_id=s.document.id)
        # Whatever came of the questions: no sale of these shares goes on with the broker's cost and without a word.
        for d in self.sold:
            if d.id not in self.out.sales and d.id not in self.out.plain and not self.check.problems:
                self.lack("share_cost_not_shown", d)
        return self.out


_cent = Decimal("0.005")


def _cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")


def _dollars(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), rounding="ROUND_HALF_UP"))


def _around(d: FactDocument) -> tuple[str, str]:
    """The 61 days: "beginning 30 days before the date of such sale ... and ending 30 days after such date" (IRC 1091(a))."""
    sold = _day(d, "1c")
    return (sold - _WINDOW).isoformat(), (sold + _WINDOW).isoformat()


def _labels(forms: Iterable[FactDocument], kind: str) -> Decimal:
    return sum((amount for d in forms for label, amount in w2.box14_amounts(d) if w2.SHARE_PAY.get(label) == kind), _ZERO)


def asked_about(documents: list[FactDocument], answers: dict[str, Any], document_id: str, question: str) -> dict[str, Any]:
    """What a question about one sale names beside it: ``first`` and ``last`` of the 61 days, the ``other`` Form 1099-B, or the
    ``year`` of the Form W-2 to look at. ``answers``: those about the sales, in their own types."""
    facts = SimpleNamespace(documents=documents, answers=answers, unknown=[])
    look, d = _Reader(Check(facts), []), next((x for x in documents if x.id == document_id), None)  # type: ignore[arg-type]
    if d is None or d.kind != "1099-B":
        return {}
    came, sold = _day(d, "1b"), _day(d, "1c")
    if question == "taxed_as_pay":
        paper = look.paper_of(d)
        of_sale = (PAPERS[paper.kind] if paper is not None else look.said(d, "share_source")) in (ESPP, ISO) and (
            look.said(d, "plan_under_423") is not False)
        day = sold if of_sale else came
        return {"year": day.year} if day is not None else {}
    if not question.startswith("replacement_") or came is None or sold is None:
        return {}
    first, last = _around(d)
    out = {"first": first, "last": last}
    others = [x for x in look.of_company(d) if x.id != d.id]
    if question == "replacement_counted":
        before = [x for x in others if 0 < (sold - _day(x, "1c")).days <= 60 and look.said(x, "replacement_shares")]
        out |= {"other": max(before, key=lambda x: _day(x, "1c")).id} if before else {}
    elif question == "replacement_before":
        lots = [id_ for _, _, id_ in look.in_window(d) if id_ is not None]
        out |= {"other": lots[0]} if lots else {}
    return out


def all_sold(facts: ReturnFacts, p: FactDocument) -> bool:
    """Whether every share of this Form 3921 or 3922 was sold on this return."""
    return bool(_number(p, _NUMBER[p.kind])) and _Reader(Check(facts), []).left_of(p) <= _SHARES


def kept_options(check: Check, sold: list[FactDocument]) -> None:
    """Shares of an incentive option that were exercised in the year and kept: "Enter this adjustment on Form 6251, line 2i"
    (Pub. 525 (2025), p. 12), and a second cost for that tax later. Also without any sale."""
    facts = check.facts
    for p in facts.documents:
        used = _day(p, "2") if p.kind == "3921" else None
        if p.kind == "3921" and used is None:
            check.need_box(p, "2")
        if used is None or used.year != facts.year:
            continue
        gone = sum((_told(d) or facts.answers.get(f"{d.id}.share_count") or _ZERO for d in sold if _day(d, "1b") == used and (
            facts.answers.get(f"{d.id}.share_source") in (None, ISO))), _ZERO)
        came, splits = _number(p, "5"), [facts.answers.get(f"{d.id}.share_split") or Decimal(1) for d in sold if _day(d, "1b") == used]
        if came is None:
            check.need_box(p, "5")
        elif gone < came * max(splits, default=Decimal(1)) - _SHARES and (gone or not sold or not any(
                _day(d, "1b") == used for d in sold)):
            check.refuse("incentive_shares_kept_not_covered", document_id=p.id)
        elif check.need("incentive_shares_kept"):
            check.refuse("incentive_shares_kept_not_covered", document_id=p.id)


def work(check: Check, sold: Iterable[FactDocument], *, gains: bool = True) -> Shares:
    """Every Form 1099-B of the return. ``gains``: False where the gain itself is not taxed, of a nonresident: then only pay that
    no Form W-2 has can matter, and only a person who has told of such shares is asked."""
    sold, facts = list(sold), check.facts
    told = facts.answers.get("taxpayer.sold_employer_stock")
    kept_options(check, sold)
    if not sold:
        return Shares()
    if paper_names_a_plan(facts):
        yes = True
    else:
        yes = told if not gains else check.need("sold_employer_stock")
    if not yes:
        return Shares(plain={d.id for d in sold} if yes is False or not gains else set())
    if not gains:
        reader = _Reader(check, sold)
        statutory = [d for d in sold if reader.papers(d) or check.need("share_source", d.id) in (ESPP, ISO)]
        out = _Reader(check, statutory).run()
        out.plain |= {d.id for d in sold} - out.sales.keys()
        return out
    return _Reader(check, sold).run()
