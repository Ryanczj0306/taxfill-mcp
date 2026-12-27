"""Wash sales of shares from an employer: which new shares take which loss, share by share (IRC 1091; 26 CFR 1.1091-1).

Every new lot has its day: the papers show those that were sold and those on a Form 3921 or 3922, the answer
``replacement_shares`` has the others, day by day. So "the order of their acquisition (beginning with the earliest acquisition)"
(1.1091-1(c)) is never guessed.

Three points have no text of their own, and the reading is written down in hand_cases_stock/rules.yaml: shares that went with the
sold ones from the same day, or were gone before that sale, do not replace them; of one day the shares that were sold later in the
year come before those that were kept; equal lots of one day of sales go by the larger loss."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, NamedTuple

from taxfill_core.compute.engine import money
from taxfill_core.compute.models import FactDocument
from taxfill_core.compute.sheet import box
from taxfill_core.compute.w2 import same_name

if TYPE_CHECKING:
    from taxfill_core.compute.employer_stock import Sale, _Reader

__all__ = ["CENT", "Lot", "Row", "WashSales", "around", "cents", "dollars", "years"]

_WINDOW = timedelta(days=30)
_ZERO = Decimal(0)
_SURE = Decimal(1)  # a loss that a question is worth, and the rounding of two papers
CENT = Decimal("0.005")


class Row(NamedTuple):
    """A part of one sale with a term of its own, because only a part of its shares took over days from shares that were sold at a
    loss. ``printed``: its part of box 1e."""

    shares: Decimal
    proceeds: Decimal
    printed: Decimal | None
    cost: Decimal
    disallowed: Decimal
    start: date


class Lot(NamedTuple):
    """New shares. ``sold_on``: the Form 1099-B they were sold on in the year, None for shares that were kept. ``counted``: the day
    their number is one of, for a split makes another one of it."""

    key: str
    day: date
    shares: Decimal
    counted: date
    sold_on: FactDocument | None = None


@dataclass
class _Part:
    """Shares of one sale that are alike: ``extra``, what a loss has added to the cost of each, and ``start``, the day their holding
    period counts from. ``replaced`` and ``lost``: how many a wash sale is about, and the loss on each of those. ``longer``: they were
    held for more days than that, those of shares sold in an earlier year, and no paper here has them."""

    shares: Decimal
    start: date
    extra: Decimal = _ZERO
    replaced: Decimal = _ZERO
    lost: Decimal = _ZERO
    longer: bool = False


def _first(lots: list[Lot], shares: Decimal) -> list[Lot]:
    """So many of them, from the first on."""
    out = []
    for lot in lots:
        here = min(lot.shares, shares)
        if here > 0:
            out.append(lot._replace(shares=here))
            shares -= here
    return out


def around(sold: date) -> tuple[date, date]:
    """The 61 days: "beginning 30 days before the date of such sale ... and ending 30 days after such date" (IRC 1091(a))."""
    return sold - _WINDOW, sold + _WINDOW


def years(day: date, more: int) -> date:
    try:
        return day.replace(year=day.year + more)
    except ValueError:  # February 29
        return date(day.year + more, 2, 28)


def _long(start: date, sold: date) -> bool:
    return sold > years(start, 1)


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")


def _at_most(disallowed: Decimal, loss: Decimal) -> Decimal:
    """What is replaced is no more than the loss of the row, whatever the cents of its shares add up to."""
    return min(disallowed, max(_ZERO, loss))


def dollars(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), rounding="ROUND_HALF_UP"))


class WashSales:
    def __init__(self, reader: _Reader):
        self.r = reader
        self.used: dict[str, Decimal] = {}  # of each lot, the shares that a loss has gone to
        self.heads: set[str] = set()
        self.parts: dict[str, list[_Part]] = {}
        self.settled: set[str] = set()      # the sales whose loss has gone where it goes
        self.late: list[FactDocument] = []  # and those of them that a loss of the same day came to afterwards
        self.moved: set[str] = set()        # those whose loss went to shares that were not sold on the same day
        self.last_year: set[tuple[str, date]] = set()  # (sale asked, day): new shares that all took a loss of the year before
        self.spans: list[tuple[FactDocument, date, date]] = []  # a split after the one day and up to the other upsets what was counted
        self.unprinted: list[tuple[Decimal, list[FactDocument]]] = []  # a loss without a box 1g, and the sold shares whose cost can hold it

    # ── the new shares ───────────────────────────────────────────────────────
    def of_company(self, sale: FactDocument) -> list[FactDocument]:
        """Every sale of this company's shares that has a day of its own."""
        return [d for d in self.r.of_company(sale) if self.r.days(d)]

    def named(self, d: FactDocument) -> bool:
        """A sale without a name can be of any company. Where the return has several, box 1a has to say which."""
        names = [n for x in self.r.facts.documents if x.kind == "1099-B" and (n := self.r.company(x))]
        bare = [x for x in self.of_company(d) if not self.r.company(x)]
        if not bare or all(self.r.one_company(names[0], n, ask=False) for n in names[1:]):
            return True
        for x in bare:
            self.r.check.add("missing", "box_not_readable", document_id=x.id, box="1a")
        return False

    def around(self, sale: FactDocument) -> list[FactDocument]:
        """The other sales whose shares came in the 61 days."""
        gone = self.r.days(sale)[1]
        return [d for d in self.of_company(sale) if d.id != sale.id and abs(self.r.days(d)[0] - gone) <= _WINDOW]

    def on_papers(self, sale: FactDocument, *, ask: bool = True) -> list[Lot] | None:
        """The lots of the 61 days that the papers show, besides the sold one. What was left of the same lot is among them where it was
        sold later; what went with these shares, or before them, does not replace them. None: a number of shares is not known."""
        out, came, gone = [], *self.r.days(sale)
        for d in self.around(sale):
            day, left = self.r.days(d)
            if left < gone or (left, day) == (gone, came):
                continue
            count = self.r.count(d) if ask else self.r.shares(d)
            if count is None:
                if ask:
                    return None
                continue
            out.append(Lot(d.id, day, count, left, d))
        return out + [Lot(paper, day, n, counted) for paper, day, n, counted in self.r.kept_on_papers(sale) if abs(day - gone) <= _WINDOW]

    def shown(self, sale: FactDocument) -> list[tuple[date, Decimal]]:
        """What the question names as counted already: every lot of the 61 days on a paper, also where it does not replace anything."""
        gone = self.r.days(sale)[1]
        lots = [(self.r.days(d)[0], self.r.shares(d)) for d in self.of_company(sale)] + [(day, n) for _, day, n, _ in self.r.kept_on_papers(sale)]
        by_day: dict[date, Decimal] = {}
        for day, n in lots:
            if n and abs(day - gone) <= _WINDOW:
                by_day[day] = by_day.get(day, _ZERO) + n
        return sorted(by_day.items())

    def asked(self, d: FactDocument) -> FactDocument:
        """The sale that the question about other shares is asked of: one for all sales of this company on a day."""
        same = [x for x in self.of_company(d) if self.r.days(x)[1] == self.r.days(d)[1]]
        head = next((x for x in same if self.r.said(x, "replacement_shares") is not None), None) or next(
            (x for x in same if x.id in self.heads or self.r.unknown(x, "replacement_shares")), d)
        self.heads.add(head.id)
        return head

    def none_told(self, d: FactDocument) -> bool:
        """The answer says that no other shares came in the 61 days."""
        said = [lots for x in self.of_company(d) if (lots := self.r.said(x, "replacement_shares")) is not None and self.r.days(x)[1] == self.r.days(d)[1]]
        days = [date.fromisoformat(lot["day"]) for x in self.of_company(d) for lot in self.r.said(x, "replacement_shares") or ()]
        return bool(said) and not any(abs(day - self.r.days(d)[1]) <= _WINDOW for day in days)

    def told(self, d: FactDocument) -> list[Lot] | None:
        """The other shares of the 61 days, which only the person knows. What was said for another sale is a fact of these days too."""
        head = self.asked(d)
        if self.r.need(head, "replacement_shares") is None:
            return None
        found: dict[date, dict[str, Decimal]] = {}
        for x in self.of_company(d):
            first, last = around(self.r.days(x)[1])
            for lot in self.r.said(x, "replacement_shares") or ():
                day = date.fromisoformat(lot["day"])
                if not first <= day <= last:
                    self.r.lack("other_shares_day_outside", x, question="replacement_shares", date=day.isoformat(),
                                first=first.isoformat(), last=last.isoformat())
                    return None
                here = found.setdefault(day, {})
                here[x.id] = here.get(x.id, _ZERO) + Decimal(lot["shares"])
        out, sold = [], self.r.days(d)[1]
        for day, said in sorted(found.items()):
            if abs(day - sold) > _WINDOW:
                continue
            if len(set(said.values())) > 1:
                one, other = list(said)[:2]
                self.r.check.add("missing", "other_shares_differ", document_id=other, person=other, other=one, question="replacement_shares",
                                 date=day.isoformat())
                return None
            source = next(x for x in self.of_company(d) if x.id == (head.id if head.id in said else next(iter(said))))
            in_ira = self.r.need(source, "replacement_in_ira")
            if in_ira:  # Rev. Rul. 2008-5: lost for good, and no cost goes up
                self.r.check.refuse("loss_replaced_in_ira_not_covered", document_id=d.id, person=source.id)
            if in_ira is not False:
                return None
            out.append(Lot(f"told {self.of_company(d)[0].id} {day}", day, next(iter(said.values())), day))
        return out

    def lots(self, d: FactDocument) -> list[Lot] | None:
        """All new shares around this sale, the earliest first. None: not known yet."""
        if not self.named(d):
            return None
        shown, told = self.on_papers(d), self.told(d)
        if shown is None or told is None:
            return None
        if not shown and not told and (money(d, "1g") or _ZERO) > 0 and not self.around(d):
            self.r.against(d, ["replacement_shares"], ["1g"])  # the broker saw other shares, and no paper has any
            return None
        return sorted([*shown, *told], key=lambda x: (x.day, self.r.days(x.sold_on)[1] if x.sold_on else date.max))

    def free(self, lots: list[Lot]) -> list[Lot]:
        """Of these, what no other loss has gone to: "The acquisition of any share of stock ... which results in the
        nondeductibility of a loss ... shall be disregarded in determining the deductibility of any other loss" (1.1091-1(e))."""
        left = [x._replace(shares=x.shares - self.used.get(x.key, _ZERO)) for x in lots]
        return [x for x in left if x.shares > 0]

    # ── what the year before has taken ───────────────────────────────────────
    def without_last_year(self, d: FactDocument, lots: list[Lot]) -> bool:
        """New shares that a loss of last December went into take no other (1.1091-1(e)). Only the person knows them. Where only some of
        a day took one, no text says which of them were sold since: no figure. False: not known."""
        head = self.asked_once(d, "taken_last_year")
        if (told := self.r.need(head, "taken_last_year")) is None:
            return False
        taken = {date.fromisoformat(x["day"]): Decimal(x["shares"]) for x in told}
        first, last = around(self.r.days(d)[1])
        near = [day for day in taken if first <= day <= last or not self.r.early(day)]  # each has to be a day on which shares came
        for day in sorted({*near, *(x.day for x in lots if self.r.early(x.day))}):
            if (head.id, day) in self.last_year:
                continue
            sold = [x for x in self.of_company(d) if self.r.days(x)[0] == day] if self.r.early(day) else []
            if not (count := taken.get(day, _ZERO)):
                if other := next((x for x in sold if self.r.said(x, "earlier_wash_sale")), None):
                    self.r.check.add("missing", "facts_contradict", document_id=other.id, person=head.id, questions=["taken_last_year"], boxes=["1e"])
                    return False
                continue
            here = {x.id: self.r.count(x) for x in sold} | {
                x.key: x.shares for x in lots if x.day == day and x.sold_on is None and self.r.early(day)}
            if None in here.values():
                return False
            if count > (came := sum(here.values(), _ZERO)):
                self.r.against(head, ["taken_last_year", "replacement_shares"])
                return False
            if count < came:
                self.r.check.refuse("last_year_loss_in_some_new_shares_not_covered", document_id=head.id, person=head.id, date=day.isoformat(),
                                    shares=f"{count.normalize():f}", came=f"{came.normalize():f}")
                return False
            self.used |= here
            self.last_year.add((head.id, day))
            self.r.note("new_shares_taken_last_year", document_id=head.id, date=day.isoformat(), shares=f"{count.normalize():f}")
            for x in sold:
                if not self.r.said(x, "earlier_wash_sale"):
                    self.r.note("last_year_loss_not_added", document_id=x.id)
        return True

    def all_took(self, d: FactDocument) -> bool:
        return (self.asked_once(d, "taken_last_year").id, self.r.days(d)[0]) in self.last_year

    def spread(self, d: FactDocument) -> bool:
        """A loss of last year in the cost of these shares counts as the same for each. Where it went into some alone, those can have a
        loss and the others a gain, and new shares take only the loss (IRC 1091(d); 1.1091-1(c))."""
        return not self.r.said(d, "earlier_wash_sale") or self.all_took(d) or bool(self.r.need(d, "last_year_loss_in_every_share"))

    def gain(self, d: FactDocument) -> None:
        """A sale with a gain in all can have such shares too. Without new shares nothing hangs on it."""
        if not self.spread(d) and self.r.said(d, "last_year_loss_in_every_share") is False and self.free(self.lots(d) or []):
            self.r.lack("last_year_loss_in_some_shares", d)

    # ── the losses ───────────────────────────────────────────────────────────
    def loss(self, d: FactDocument, s: Sale, part: _Part, replaced: bool) -> Decimal:
        """Of one share. For an incentive option that was sold below its value the pay, and so the cost, hangs on whether the share was
        replaced (26 CFR 1.422-1(b)(2)(ii))."""
        option, price = self.r.limited(d), (money(d, "1d") or _ZERO) / self.count(d)
        base = s.cost / self.count(d) if option is None else option.price + option.earlier + (option.spread if replaced else option.least)
        return base + part.extra - price

    def count(self, d: FactDocument) -> Decimal:
        return sum((p.shares for p in self.parts[d.id]), _ZERO)

    def at_loss(self, d: FactDocument, s: Sale) -> list[_Part]:
        """The parts with a loss, or whose pay could still make one, the largest first."""
        found = [(self.loss(d, s, p, True), p) for p in self.parts[d.id]
                 if self.r.limited(d) is not None or self.loss(d, s, p, False) * p.shares >= CENT]
        return [p for _, p in sorted(found, key=lambda x: -x[0])]

    def work(self, found: list[Sale]) -> list[Sale]:
        """"in the order in which the stock ... were disposed of (beginning with the earliest disposition)", on one day in the order
        they were acquired, where nothing else tells it (1.1091-1(b)). The loss goes into the cost of the new shares, with the days
        the old ones were held (Pub. 550 (2025), ch. 4, Wash Sales; IRC 1223(3))."""
        by_id = {s.document.id: s for s in found}
        done: set[str] = set()
        while True:
            # Bought shares that an earlier loss went to are in the row as well: their cost is no longer the broker's.
            waiting = [s for s in by_id.values() if not s.many and s.document.id not in done
                       and (self.r.gains or self.r.limited(s.document) is not None)]
            if not waiting:
                break
            s = min(waiting, key=lambda s: (*reversed(self.r.days(s.document)), -self.by_share(s)))
            d = s.document
            done.add(d.id)
            if d.id not in self.parts:
                if s.cost - (money(d, "1d") or _ZERO) < CENT and self.r.limited(d) is None:
                    self.gain(d)
                    continue
                if (count := self.r.count(d)) is None:
                    continue
                self.parts[d.id] = [_Part(count, self.r.days(d)[0])]
            if not (losing := self.at_loss(d, s)):
                self.gain(d)
                continue
            if (lots := self.lots(d)) is None:
                continue
            self.settle(d, losing, lots, by_id, done)
        for d in self.late:
            if all(p.replaced >= p.shares for p in self.at_loss(d, by_id[d.id])):
                continue  # the loss that came afterwards has left a gain, or all is replaced
            lots = self.lots(d) or []
            if any(x.sold_on is None or self.r.days(x.sold_on)[1] != self.r.days(d)[1] for x in self.free(lots)):
                self.r.refuse("wash_sale_chain_not_covered", d, other=next(x.key for x in lots if x.sold_on is not None))
        for s in by_id.values():
            self.more_than_the_losses(s.document, by_id)
            self.passed_on_again(s, by_id)
        if self.r.check.problems or self.split_between():
            return list(by_id.values())
        self.say_if_the_order_matters(by_id)
        self.say_what_is_not_in_the_cost()
        return [self.finished(s) for s in by_id.values()]

    # ── a split ──────────────────────────────────────────────────────────────
    def asked_once(self, d: FactDocument, question: str) -> FactDocument:
        """The sale that a question about the company is asked of: one for all its sales."""
        same = sorted(self.of_company(d), key=lambda x: self.r.days(x)[1])
        return next((x for x in same if self.r.said(x, question) is not None), None) or next(
            (x for x in same if self.r.unknown(x, question)), same[0])

    def all_days(self, d: FactDocument) -> tuple[date, date]:
        """The 61 days of every sale of the company, from the first to the last."""
        sold = [self.r.days(x)[1] for x in self.of_company(d)]
        return around(min(sold))[0], around(max(sold))[1]

    def split_between(self) -> bool:
        """"an equal number of the shares" (1.1091-1(c)): the new shares and the sold ones are counted on two days, and after a split
        one share is several. No text says how to match them then, so there is no figure if the split came in between."""
        before = len(self.r.check.problems)
        for d, start, end in self.spans:
            head = self.asked_once(d, "split_in_the_year")
            first, last = self.all_days(d)
            # An answer about the cost can have told of the split already.
            known = any((self.r.said(x, "share_split") or 1) != 1 and self.r.days(x)[0] >= first for x in self.of_company(d))
            if not (known or self.r.need(head, "split_in_the_year")) or (day := self.r.need(head, "split_day")) is None:
                continue
            if not first <= day <= last:
                self.r.against(head, ["split_in_the_year", "split_day"])
            elif start < day <= end:
                self.r.check.refuse("split_around_loss_not_covered", document_id=d.id, person=head.id, date=day.isoformat())
        return len(self.r.check.problems) > before

    def by_share(self, s: Sale) -> Decimal:
        """The loss on a share, for lots that came and went on the same days."""
        count = self.r.shares(s.document)
        extra = sum((p.shares * p.extra for p in self.parts.get(s.document.id, ())), _ZERO)
        return (s.cost + extra - (money(s.document, "1d") or _ZERO)) / count if count else _ZERO

    def open(self, lot: Lot, sold: date) -> Decimal:
        """Of these new shares, those that have not been replaced themselves by a sale of the same day."""
        if lot.sold_on is None or lot.sold_on.id not in self.settled or self.r.days(lot.sold_on)[1] != sold:
            return lot.shares
        rest = self.parts[lot.sold_on.id][0]
        return min(lot.shares, rest.shares - rest.replaced)

    def settle(self, d: FactDocument, losing: list[_Part], lots: list[Lot], by_id: dict[str, Sale], done: set[str]) -> None:
        sold, left = self.r.days(d)[1], sum((p.shares for p in losing), _ZERO)
        free, need = self.free(lots), left
        chosen = _first(free, need)
        if any(self.r.early(x.day) for x in chosen):
            if not self.without_last_year(d, lots):
                return
            free = self.free(lots)
            chosen = _first(free, need)
        if any(x.shares > self.open(x, sold) for x in chosen):
            # Two lots of one day would each replace the other. No text says where that ends. Shares that were replaced themselves are
            # passed over: the loss goes on into what came besides, and with nothing left there all these shares are gone and it counts.
            chosen = _first([x._replace(shares=min(x.shares, self.open(x, sold))) for x in free], need)
        if chosen and not self.spread(d):
            if self.r.said(d, "last_year_loss_in_every_share") is False:
                self.r.lack("last_year_loss_in_some_shares", d)
            return
        left -= sum((x.shares for x in chosen), _ZERO)
        self.spans += [(d, min(sold, x.counted), max(sold, x.counted)) for x in chosen if x.counted != sold]
        replaced = sum((x.shares for x in chosen), _ZERO)
        if self.r.limited(d) is not None:
            if (worked := self.r.option_sale(d, self.r.options[d.id], replaced)) is None:
                return
            by_id[d.id] = worked
        if not self.costs_are_known(d, losing, lots, chosen, by_id):
            return
        self.settled.add(d.id)
        asked = [*self.r.refs(self.asked(d), "replacement_shares"), *self.r.refs(
            self.asked_once(d, "split_in_the_year"), "split_in_the_year", "split_day")]
        if any(self.r.early(x.day) for x in lots):
            asked += self.r.refs(self.asked_once(d, "taken_last_year"), "taken_last_year")
        asked += self.r.refs(d, "last_year_loss_in_every_share")
        by_id[d.id] = replace(by_id[d.id], replaced=replaced, elsewhere=left > 0 and any(self.used.get(x.key) for x in lots),
                              gone=left > 0 and len(self.around(d)) > sum(x.sold_on is not None for x in lots),
                              inputs=(*by_id[d.id].inputs, *(r for r in asked if r not in by_id[d.id].inputs)))
        if any(x.sold_on is None or self.r.days(x.sold_on)[1] > sold for x in chosen):
            self.moved.add(d.id)
        kept: dict[int, tuple[Decimal, Decimal]] = {}  # days: shares, dollars
        earlier = bool(self.r.said(d, "earlier_wash_sale") or self.all_took(d))
        for part in losing:
            part.lost = self.loss(d, by_id[d.id], part, True)
            while part.replaced < part.shares and chosen:
                lot = chosen[0]
                here = min(part.shares - part.replaced, lot.shares)
                chosen[0] = lot._replace(shares=lot.shares - here)
                if not chosen[0].shares:
                    chosen.pop(0)
                part.replaced += here
                self.used[lot.key] = self.used.get(lot.key, _ZERO) + here
                held, longer = sold - part.start, part.longer or earlier
                if lot.sold_on is None:
                    days = 0 if longer else held.days
                    shares, amount = kept.get(days, (_ZERO, _ZERO))
                    kept[days] = shares + here, amount + here * part.lost
                elif self.r.gains and not self.give(d, lot, _Part(here, lot.day - held, part.lost, longer=longer), by_id, done):
                    return
        for days, (shares, amount) in kept.items():
            self.r.note("wash_sale_keep", document_id=d.id, amount=dollars(amount), shares=f"{shares.normalize():f}", days=days)
        totals = [x.id for x in self.r.of_company(d) if not self.r.days(x)]
        if totals and any(x.key.startswith("told") for x in lots):
            self.r.note("new_shares_in_a_total", document_id=d.id, documents=totals)

    def costs_are_known(self, d: FactDocument, losing: list[_Part], lots: list[Lot], chosen: list[Lot], by_id: dict[str, Sale]) -> bool:
        """The broker can have put this loss into the cost of the new shares already, and box 1g "may be blank" where the sold ones
        are not covered (Form 1099-B (2025), Box 5). Asked of all shares of the day of those that take it here, for its rows need not
        be in this order. It sees its own account alone: where the loss goes to shares that can be in another one, asked of all, and
        also of those that a loss of last year has gone to: that sale can have been in another one."""
        def account(x: FactDocument) -> tuple[str, str, str]:  # each plan can have one of its own
            return x.owner, same_name(x.payer), by_id[x.id].plan if x.id in by_id else "own_money"

        lost = sum((p.shares * self.loss(d, by_id[d.id], p, True) for p in losing), _ZERO)
        if lost <= _SURE:
            return True
        apart = any(x.sold_on is None or account(x.sold_on) != account(d) for x in chosen)
        days, before = {x.day for x in chosen}, {day for _, day in self.last_year}
        count = sum((x.shares for x in lots if x.day in before) if not chosen else (x.shares for x in chosen), _ZERO)
        share = min(Decimal(1), count / sum((p.shares for p in losing), _ZERO))
        return self.cost_is_known(d, [x for x in lots if apart or x.day in days | before], lost * share, by_id)

    def cost_is_known(self, d: FactDocument, lots: list[Lot], lost: Decimal, by_id: dict[str, Sale]) -> bool:
        """Whether it is said how much of a loss on ``d`` is in the cost of these shares."""
        known, told = True, []
        for x in lots:
            if (other := x.sold_on) is None or not self.r.cost_can_hold_a_loss(other) or self.costs_as_much(d, other, by_id):
                continue
            if other.id in by_id and self.r.label_has_just_these(by_id[other.id], by_id.values()):
                continue
            if self.r.said(other, "wash_sale_in_cost") is not None:
                told += [other] if (other.owner, same_name(other.payer)) == (d.owner, same_name(d.payer)) else []
                continue
            self.r.need(other, "wash_sale_in_cost")
            self.r.cost_open.add(other.id)
            known = False
        if known and told and lost > _SURE and not money(d, "1g"):
            self.unprinted.append((lost, told))
        return known

    def passed_on_again(self, s: Sale, by_id: dict[str, Sale]) -> None:
        """A loss that the broker has put into these shares makes a loss of its own when they are sold, and it goes on into the next ones
        there. By the law it can have stopped at shares that the broker does not see. What went on by the law too holds the loss that came
        in (IRC 1091(d)) and is listed with the loss of this sale, so only the rest can be missing in the next cost."""
        d = s.document
        if (inside := self.r.said(d, "wash_sale_in_cost") or _ZERO) > _SURE and self.r.days(d) and (
                lost := min(inside, theirs := s.cost + inside - (money(d, "1d") or _ZERO))) > _SURE:
            by_law = sum((p.replaced * p.lost for p in self.parts.get(d.id, ())), _ZERO)
            self.cost_is_known(d, self.on_papers(d, ask=False) or [], min(lost, theirs - by_law), by_id)

    def say_what_is_not_in_the_cost(self) -> None:
        """With a box 1g, :meth:`_Reader.too_little` does this. Without one nothing on paper tells that a 0 is wrong, and then the loss
        counts twice (IRC 1091(d))."""
        groups: list[tuple[Decimal, dict[str, FactDocument]]] = []  # losses that can be in the cost of the same shares
        for lost, told in self.unprinted:
            here, apart = {x.id: x for x in told}, []
            for group in groups:
                if here.keys() & group[1].keys():
                    lost, here = lost + group[0], group[1] | here
                else:
                    apart.append(group)
            groups = [*apart, (lost, here)]
        amount, documents = _ZERO, []
        for lost, here in groups:
            printed = {x.id: money(x, "1g") or _ZERO for d in here.values() for x in self.r.passed_on(d)}
            inside = sum((self.r.said(d, "wash_sale_in_cost") for d in here.values()), _ZERO)
            if (left := lost - max(_ZERO, inside - sum(printed.values(), _ZERO))) > _SURE:
                amount, documents = amount + left, [*documents, *here]
        if documents:
            self.r.note("loss_told_not_in_cost", documents=[d.id for d in self.r.sold if d.id in documents], amount=dollars(amount))

    def costs_as_much(self, d: FactDocument, other: FactDocument, by_id: dict[str, Sale]) -> bool:
        """Shares of one lot, and a share of either sale costs the same: the loss on the one is not in the other."""
        one, two, n, m = by_id[d.id], by_id.get(other.id), self.r.shares(d), self.r.shares(other)
        return bool(two is not None and one.plan == two.plan and self.r.days(d)[0] == self.r.days(other)[0] and n and m
                    and abs(one.cost / n * m - two.cost) <= _SURE)

    def more_than_the_losses(self, d: FactDocument, by_id: dict[str, Sale]) -> None:
        """An answer above all losses that can have moved into these shares."""
        if not self.r.said(d, "wash_sale_in_cost") or not self.r.days(d):
            return
        limit = _ZERO
        for x in self.of_company(d):
            if x.id == d.id or abs(self.r.days(d)[0] - self.r.days(x)[1]) > _WINDOW:
                continue
            s, price = by_id.get(x.id), money(x, "1d") or _ZERO
            if x.id in self.parts and s is not None:
                loss = sum((p.shares * max(_ZERO, self.loss(x, s, p, True)) for p in self.parts[x.id]), _ZERO)
            else:
                loss = max(_ZERO, s.cost - price if s is not None else _ZERO)
            # By the cost of the broker too, with what it has put into that one before.
            theirs = s.cost + (self.r.said(x, "wash_sale_in_cost") or _ZERO) - price if s is not None else _ZERO
            limit += max(money(x, "1g") or _ZERO, loss, theirs, (money(x, "1e") or _ZERO) - price)
        if self.r.said(d, "wash_sale_in_cost") > limit + _SURE:
            self.r.too_much(d)

    def give(self, d: FactDocument, lot: Lot, part: _Part, by_id: dict[str, Sale], done: set[str]) -> bool:
        """The loss into the cost of shares that were sold on this return too."""
        other = lot.sold_on
        if other.id not in by_id and other.id not in self.r.out.plain:
            self.r.refuse("wash_sale_chain_not_covered", d, other=other.id)
            return False
        if other.id not in by_id:
            if (bought := self.r.bought(other)) is None:
                return False
            by_id[other.id] = bought
        self.r.out.plain.discard(other.id)
        by_id[other.id] = replace(by_id[other.id], inputs=(*by_id[other.id].inputs, *(
            self.r.refs(d, "adjusted_cost", "share_value") or [box(d.id, "1d")])))
        parts = self.parts.setdefault(other.id, [_Part(self.r.shares(other), lot.day)])
        rest = parts[0]
        if other.id not in self.settled:
            done.discard(other.id)
        else:
            self.late.append(other)
        rest.shares -= part.shares
        parts.append(part)
        return True

    # ── what comes of it ─────────────────────────────────────────────────────
    def allowed(self, s: Sale) -> Decimal:
        """The part of the losses on this sale that counts."""
        return sum(((p.shares - p.replaced) * max(_ZERO, self.loss(s.document, s, p, False)) for p in self.parts[s.document.id]), _ZERO)

    def say_if_the_order_matters(self, by_id: dict[str, Sale]) -> None:
        """Form 1099-B shows no hour. Where the new shares are too few for all losses of a day, the order of the trades decides which of
        them count: that of the acquisitions holds only if it "cannot be determined" (1.1091-1(b))."""
        seen: set[str] = set()
        for id_ in [i for i in by_id if i in self.settled]:
            if id_ in seen:
                continue
            gone = self.r.days(by_id[id_].document)[1]
            same = [by_id[x.id] for x in self.of_company(by_id[id_].document) if x.id in self.settled and self.r.days(x)[1] == gone]
            seen |= {s.document.id for s in same}
            losses = {(p.lost.quantize(Decimal("0.01")), _long(p.start, gone)) for s in same for p in self.parts[s.document.id] if p.lost > 0}
            if len(same) > 1 and len(losses) > 1 and any(s.document.id in self.moved for s in same) and any(self.allowed(s) >= 1 for s in same):
                self.r.note("order_of_sales_can_matter", documents=[s.document.id for s in same], date=gone.isoformat())

    def finished(self, s: Sale) -> Sale:
        d, id_ = s.document, s.document.id
        if id_ in self.settled:
            option = self.r.limited(d)
            if option is not None and (open_ := self.count(d) - s.replaced) > 0:
                self.r.rests("share_pay_rests_on_answer", d, (option.spread - option.least) * open_)
            if (counts := self.allowed(s)) >= CENT:
                self.r.rests("share_loss_rests_on_answer", d, counts)
        if id_ in self.parts:
            parts = [p for p in self.parts[id_] if p.shares > 0]
            open_ = [(p.replaced - p.shares) * self.loss(d, s, p, False) for p in parts if p.longer and not _long(p.start, self.r.days(d)[1])]
            self.r.out.either_term += [(id_, amount) for amount in open_ if abs(amount) >= CENT]
            s = replace(s, disallowed=cents(sum((p.replaced * p.lost for p in parts), _ZERO)))
            s = self.with_rows(s, parts)
            s = replace(s, cost=s.cost + cents(sum((p.shares * p.extra for p in parts), _ZERO)))
        printed = money(d, "1g")
        if printed and s.disallowed < printed - 1:
            self.r.note("wash_sale_smaller_than_box_1g", document_id=id_, amount=dollars(s.disallowed), printed=dollars(printed))
        return s

    def with_rows(self, s: Sale, parts: list[_Part]) -> Sale:
        """One row for the sale, or one for each term. A loss that does not count needs a loss on its own row, so it never stands on one
        with shares that had a gain."""
        (came, gone), count, proceeds = self.r.days(s.document), self.count(s.document), money(s.document, "1d") or _ZERO

        def row(group: list[_Part]) -> Row:
            n = sum((p.shares for p in group), _ZERO)
            price = proceeds / count
            cost = sum((p.shares * price + (p.shares - p.replaced) * self.loss(s.document, s, p, False)
                        + p.replaced * self.loss(s.document, s, p, True) for p in group), _ZERO)
            return Row(n, cents(n * price), None if s.shown is None else cents(s.shown * n / count), cents(cost),
                       cents(sum((p.replaced * p.lost for p in group), _ZERO)), max(p.start for p in group))

        groups = [[p for p in parts if _long(p.start, gone) is term] for term in (False, True)]
        rows = []
        for group in filter(None, groups):
            one = row(group)
            if one.disallowed and one.cost - one.proceeds < one.disallowed - 1:
                rows += [row(g) for g in ([p for p in group if not p.replaced], [p for p in group if p.replaced]) if g]
            else:
                rows.append(one)
        if len(rows) == 1:
            return replace(s, disallowed=_at_most(s.disallowed, rows[0].cost - rows[0].proceeds),
                           start=rows[0].start if _long(rows[0].start, gone) != _long(came, gone) else None)
        total = s.cost + cents(sum((p.shares * p.extra for p in parts), _ZERO))
        last = rows[-1]  # the cents that rounding leaves
        rows[-1] = last._replace(
            proceeds=proceeds - sum((r.proceeds for r in rows[:-1]), _ZERO), cost=total - sum((r.cost for r in rows[:-1]), _ZERO),
            printed=None if s.shown is None else s.shown - sum((r.printed for r in rows[:-1]), _ZERO),
            disallowed=s.disallowed - sum((r.disallowed for r in rows[:-1]), _ZERO))
        rows = [r._replace(disallowed=_at_most(r.disallowed, r.cost - r.proceeds)) for r in rows]
        return replace(s, rows=tuple(rows), disallowed=sum((r.disallowed for r in rows), _ZERO))
