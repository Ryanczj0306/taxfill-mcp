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
from taxfill_core.compute.wash_sales import CENT as _cent
from taxfill_core.compute.wash_sales import Row, WashSales, around
from taxfill_core.compute.wash_sales import cents as _cents
from taxfill_core.compute.wash_sales import dollars as _dollars
from taxfill_core.compute.wash_sales import years as _years
from taxfill_core.knowledge import Citation

__all__ = ["CITATIONS", "OWN", "PAPERS", "Sale", "Shares", "all_sold", "asked_about", "is_many", "kept_options", "paper_names_a_plan", "printed", "some_shares",
           "work"]

OWN, OWN_TOO, RSU, RESTRICTED, ESPP, OPTION, ISO, OTHER = SHARE_SOURCES
PAPERS = {"3921": ISO, "3922": ESPP}
_PRICE = {"3921": "3", "3922": "5"}      # what was paid for one share
_NUMBER = {"3921": "5", "3922": "6"}     # how many came
_SURE = Decimal(1)                       # amounts of two papers that differ by no more than their rounding
_SHARES = Decimal("0.0005")
_ZERO = Decimal(0)
_SPLITS = tuple(map(Decimal, ("1.5", *"2 3 4 5 6 7 8 10 15 20 25 50 100".split())))  # what one share usually becomes
_ROUND_SHARES = (Decimal("0.85"), Decimal("0.90"), Decimal("0.95"))  # what a plan's price is of the value
SPLIT = frozenset({"split_in_the_year", "split_day"})  # asked once for a company
AROUND = SPLIT | {"replacement_shares", "replacement_in_ira", "taken_last_year"}  # questions about the days around a sale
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
    gone: bool = False  # there are more in the 61 days, and they were sold before these shares or with them
    start: date | None = None  # the holding period counts from there, and that makes it another term: days of shares sold at a loss
    rows: tuple[Row, ...] = ()  # where not all shares have the same term, or some have a gain and some a loss that does not count
    inputs: tuple[Ref, ...] = ()
    unasked: bool = False  # ``pay`` can hold the loss of a sale of an earlier year: a label of the Form W-2 covers it all, and nobody was asked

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
    earlier: Decimal = _ZERO  # the loss of a sale of last year in the cost of a share


@dataclass
class Shares:
    """``sales``: every sale whose cost is worked out here. ``plain``: those where the broker's cost stands."""

    sales: dict[str, Sale] = field(default_factory=dict)
    plain: set[str] = field(default_factory=set)
    notes: list[Note] = field(default_factory=list)
    either_term: list[tuple[str, Decimal]] = field(default_factory=list)  # (sale, gain or loss): a year or less by the days that are known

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


def is_many(d: FactDocument) -> bool:
    """A broker's total of many sales has no single day."""
    return _day(d, "1c") is None or _day(d, "1b") is None


_COUNT = re.compile(r"\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:sh|shs|shr|shrs|share|shares)\b\.?\s*(?:of\s+)?", re.IGNORECASE)


def _told(d: FactDocument) -> Decimal | None:
    """The number of shares in box 1a: "100 sh. XYZ Co." is the example that the form itself prints."""
    found = _COUNT.match(str(d.boxes.get("1a") or ""))
    return Decimal(found[1].replace(",", "")) if found else None


def _days(d: FactDocument) -> tuple[date, date] | None:
    """The day the shares came and the day they were sold. None for a total of many lots."""
    came, gone = _day(d, "1b"), _day(d, "1c")
    return None if came is None or gone is None else (came, gone)


# What a name can end with and still be the same company's: "EXAMPLE CORP CL A COM", "Example Corporation".
_ENDINGS = frozenset("inc incorporated corp corporation co company companies ltd limited llc plc lp nv sa ag se group grp holdings holding hldgs "
                     "com common capital stock shs shares ord ordinary adr ads new".split())
_CLASS = re.compile(r"\b(?:cl|class|series|ser)\s+[a-z]\b")


def _key(name: str) -> str:
    """A company's name without its legal form and the class of the shares."""
    words = re.sub(r"[^0-9a-z&]+", " ", re.sub(r"['’]|\([^)]*\)", "", name.casefold()))
    words = (_CLASS.sub(" ", words) or words).split()
    while len(words) > 1 and words[-1] in _ENDINGS:
        words.pop()
    return w2.same_name("".join(words[1:] if words[:1] == ["the"] and words[1:] else words))


def _printed_name(d: FactDocument) -> str:
    """The company as this paper prints it. On a Form W-2 it is the employer, which can be a part of it."""
    if d.kind == "1099-B":
        return _COUNT.sub("", str(d.boxes.get("1a") or ""), count=1).strip()
    return str(d.boxes.get("corporation_name") or d.boxes.get("transferor_name") or d.payer or "").strip()


def _company(d: FactDocument) -> str:
    return _key(_printed_name(d))


def some_shares(d: FactDocument, shares: Decimal) -> str:
    """Column (a) of Form 8949 for a part of a sale: "40 sh Example Corp"."""
    return f"{shares.normalize():f} sh {_COUNT.sub('', str(d.boxes.get('1a') or 'Shares'), count=1).strip()}"


def _alike(a: str, b: str) -> bool:
    """A name nobody typed tells no two companies apart. Two that only begin alike can be one ("AMERICAN AIRLS", "American Airlines")
    or two (American Express): :meth:`_Reader.one_company` asks."""
    return not a or not b or a.startswith(b[:8]) or b.startswith(a[:8])


def _of_owner(facts: ReturnFacts, d: FactDocument, kind: str) -> list[FactDocument]:
    return [x for x in facts.documents if x.kind == kind and ("joint" in (d.owner, x.owner) or x.owner == d.owner)]


def paper_names_a_plan(documents: Iterable[FactDocument]) -> bool:
    """Form 3921 or 3922, code V in box 12, or a label of box 14 says that the person has shares from an employer."""
    return any(d.kind in PAPERS or _pay_in_shares(d) for d in documents)


def _pay_in_shares(d: FactDocument) -> bool:
    return d.kind == "W-2" and bool(w2.box14_labels(d) & w2.SHARE_PAY.keys() or any(code == "V" for _, code, _ in w2.box12(d)))


def printed(d: FactDocument) -> Decimal:
    return money(d, "1e") or _ZERO


class _Reader:
    def __init__(self, check: Check, sold: list[FactDocument], gains: bool = True):
        self.check, self.facts, self.sold, self.gains = check, check.facts, sold, gains
        self.out = Shares()
        self.of_a_plan: set[str] = set()  # the sales whose shares came from an employer
        self.options: dict[str, _Option] = {}
        self.cost_open: set[str] = set()  # sales whose cost waits for ``wash_sale_in_cost``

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

    # ── which company ────────────────────────────────────────────────────────
    def named_like(self, a: str, b: str) -> tuple[FactDocument, list[str]]:
        """Of two names of which one at least is on a sale: the sale that ``same_company`` is asked of, and the names it is compared with,
        as printed. One answer is about all of them."""
        sales = [d for d in self.facts.documents if d.kind == "1099-B" and _company(d)]
        order = list(dict.fromkeys(map(_company, sales)))
        mine = max((n for n in (a, b) if n in order), key=order.index)
        other = {n: _printed_name(d) for d in reversed(self.facts.documents)
                 if (n := _company(d)) and (d.kind in ("1099-B", *PAPERS) or _pay_in_shares(d))
                 and n != mine and _alike(mine, n) and (n not in order or order.index(n) < order.index(mine))}
        same = [d for d in sales if _company(d) == mine]
        head = next((d for d in same if self.said(d, "same_company") is not None), same[0])
        return head, sorted(other.values())

    def one_company(self, a: str, b: str, *, ask: bool = True) -> bool:
        """"Ordinarily, stocks or securities of one corporation are not considered substantially identical to stocks or securities of
        another corporation" (Pub. 550 (2025), p. 87)."""
        if a == b or not a or not b:
            return True
        if not _alike(a, b):
            return False
        head, _ = self.named_like(a, b)
        return bool(self.need(head, "same_company") if ask else self.said(head, "same_company"))

    # ── which plan ───────────────────────────────────────────────────────────
    def papers(self, d: FactDocument, plan: str = "") -> list[FactDocument]:
        """The Forms 3921 and 3922 of the day these shares came: box 2, and never box 7, the day they left. Where one of them names
        the company that was sold, those of other companies are not among them."""
        day, mine = _day(d, "1b"), _company(d)
        found = [] if day is None else [p for kind, name in PAPERS.items() if plan in ("", name)
                                        for p in _of_owner(self.facts, d, kind) if _day(p, "2") == day]
        return next(filter(None, ([p for p in found if mine and _company(p) and like(mine, _company(p))] for like in (str.__eq__, _alike))), found)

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
        same = [p for p in self.papers(d) if _company(d) and _company(p) and _alike(_company(d), _company(p))
                and (not shown or self.split_shown(d, p))]
        if same:
            self.against(d, ["share_source"], ["1b", "1e"])
        elif shown is not None and not shown:
            self.against(d, ["share_source"], ["1e"])
        else:
            self.out.plain.add(d.id)

    def of_company(self, d: FactDocument) -> list[FactDocument]:
        """Every sale of shares of this company, the totals of many lots among them."""
        mine = _company(d)
        return [x for x in self.facts.documents if x.kind == "1099-B" and self.one_company(mine, _company(x))]

    def beside_a_plan(self, d: FactDocument) -> bool:
        """Whether an employer gives shares of the company whose shares were bought on the market: another sale, a Form 3921 or 3922,
        the employer's name on a Form W-2 with pay in shares, or the answer says so."""
        mine = _company(d)
        if self.said(d, "share_source") == OWN_TOO:
            return True
        found = [_company(x) for x in self.facts.documents if x.id in self.of_a_plan or x.kind in PAPERS
                 or x.kind == "1099-B" and self.said(x, "share_source") == OWN_TOO or mine and _company(x) and _pay_in_shares(x)]
        return any(self.one_company(mine, name) for name in sorted(found, key=lambda name: name not in ("", mine)))

    def own_money_beside_a_plan(self) -> list[Sale]:
        """A loss on shares from the market is replaced by those of a plan as by any others: IRC 1091(a) does not ask how the sold
        shares were got, and a broker looks at one account alone."""
        out, alone = [], []
        for d in self.sold:
            if d.id not in self.out.plain or (shown := money(d, "1e")) is None or (price := money(d, "1d")) is None:
                continue
            lost, many = shown >= price + _cent, is_many(d)
            if not (lost or many or self.passed_on(d) or self.said(d, "wash_sale_in_cost")):  # a loss that is in box 1e has to come out
                continue
            if not self.beside_a_plan(d):
                if (counts := shown - price - (money(d, "1g") or _ZERO)) >= _cent:
                    alone.append((d.id, counts))
            elif many:
                if not self.lots(d) and lost:
                    self.lack("lot_with_a_loss_in_a_total", d)
            elif (bought := self.bought(d)) is not None:
                self.out.plain.discard(d.id)
                out.append(bought)
        if alone:  # the employer can have another name than the company whose shares it gives
            self.note("bought_loss_without_wash_sale", documents=[id_ for id_, _ in alone], amount=_dollars(sum(loss for _, loss in alone)))
        return out

    # ── what a broker has put into a cost already ────────────────────────────
    def passed_on(self, d: FactDocument) -> list[FactDocument]:
        """The sales with a wash sale in box 1g that can have raised the broker's cost of these shares: "The broker must increase the
        basis of the purchased covered security by the amount of loss disallowed on the sale transaction" (26 CFR
        1.6045-1(d)(6)(iii)(A))."""
        if (days := _days(d)) is None:
            return []
        return [x for x in self.facts.documents if x.kind == "1099-B" and x.id != d.id and (money(x, "1g") or _ZERO) > 0
                and (sold := _day(x, "1c")) and around(sold)[0] <= days[0] <= around(sold)[1] and self.one_company(_company(d), _company(x))]

    def without_wash(self, d: FactDocument, cost: Decimal) -> Decimal | None:
        """A cost of the broker's without that amount: wash_sales.py adds the loss as it is with the right cost. Without a box 1g it asks
        for the amount itself, once it has a loss for these shares."""
        others = self.passed_on(d)
        if not others and not self.said(d, "wash_sale_in_cost"):
            return cost
        if (inside := self.need(d, "wash_sale_in_cost")) is None:
            return None
        if inside >= cost or others and not self.loss_without_box_1g(d) and inside > sum((money(x, "1g") for x in others), _ZERO) + _SURE:
            self.too_much(d)
            return None
        if inside > _SURE and self.said(d, "adjusted_cost") is not None:  # box 1e can have the loss where the adjusted cost has none
            if abs(printed(d) - inside - cost) <= _SURE:
                self.against(d, ["wash_sale_in_cost", "adjusted_cost"], ["1e"])
                return None
            if (self.said(d, "taxed_as_pay") or _ZERO) > cost - inside + _SURE:
                self.against(d, ["wash_sale_in_cost", "adjusted_cost", "taxed_as_pay"])
                return None
            self.note("broker_loss_taken_out", document_id=d.id, amount=_dollars(inside), cost=_dollars(cost - inside))
        return cost - inside

    def loss_without_box_1g(self, d: FactDocument) -> bool:
        """Whether another sale could have raised this cost too: of "noncovered securities ... boxes 1b, 1e, 1f, 1g, and 2 may be blank"
        (Form 1099-B (2025), Box 5). What its loss is comes out in wash_sales.py."""
        came = _days(d)[0]
        return any(x.id != d.id and not money(x, "1g") and (sold := _day(x, "1c")) and around(sold)[0] <= came <= around(sold)[1]
                   for x in self.of_company(d))

    def too_much(self, d: FactDocument) -> None:
        """No loss of this year is as large as the amount that the answer takes out of the cost."""
        if others := self.passed_on(d):
            self.check.add("missing", "facts_contradict", document_id=others[0].id, person=d.id, questions=["wash_sale_in_cost"], boxes=["1g"])
        elif self.said(d, "adjusted_cost") is not None:
            self.against(d, ["wash_sale_in_cost", "adjusted_cost"])
        else:
            self.against(d, ["wash_sale_in_cost"], ["1e"])

    def cost_can_hold_a_loss(self, d: FactDocument) -> bool:
        """The cost is one that the broker worked out. The price on Form 3921 or 3922 and the value of a share have no loss in them."""
        return self.said(d, "adjusted_cost") is not None and self.paper_of(d) is None or self.said(d, "share_source") in (OWN, OWN_TOO)

    def too_little(self, d: FactDocument) -> None:
        """Less was told than box 1g has, though the broker has to add it: for covered shares of one account (26 CFR
        1.6045-1(d)(6)(iii)(A)). Sure only where nothing else can have taken the loss and the cost told of is that of box 1e."""
        inside = self.said(d, "wash_sale_in_cost")
        others = [] if inside is None else self.passed_on(d)
        left = sum((money(x, "1g") for x in others), _ZERO) - (inside or _ZERO)
        if left <= _SURE or any((x.owner, w2.same_name(x.payer)) != (d.owner, w2.same_name(d.payer)) for x in others):
            return
        wash, told = WashSales(self), self.said(d, "adjusted_cost")
        sure = all(x.boxes.get("12") for x in (d, *others)) and (told is None or abs(told - printed(d)) <= _SURE) and all(
            _days(x) for x in self.of_company(d)) and all(
            [y.id for y in wash.around(x)] == [d.id] and not self.kept_on_papers(x) and wash.none_told(x) for x in others)
        if sure:
            self.check.add("missing", "facts_contradict", document_id=others[0].id, person=d.id, questions=["wash_sale_in_cost"], boxes=["1g"])
        else:
            self.note("broker_loss_not_in_cost", document_id=d.id, other=others[0].id, amount=_dollars(left))

    def early(self, came: date | None) -> bool:
        """Whether a sale of the year before can have reached shares of this day. A total of many lots has none, and can have such shares."""
        return came is None or came <= date(self.facts.year, 1, 30)

    def earlier_loss(self, d: FactDocument, paid: Decimal, worth: Decimal) -> Decimal | None:
        """What box 1e has above the price on Form 3921 or 3922 can be the loss of a sale of an earlier year, which belongs in the cost (IRC
        1091(d)). ``worth``: these shares on the day they came, which some brokers print instead of the price. A loss in box 1g of this
        year can be in it too, or have gone to other shares, so it does not settle the question."""
        came, shown = _day(d, "1b"), printed(d)
        over, near = shown - paid, [x for x in self.passed_on(d) if _day(x, "1c") <= _day(d, "1c")]
        if came is None or not self.early(came) or over <= _SURE:
            return _ZERO
        if not near and abs(shown - worth) <= Decimal("0.05"):  # to the cent: price and loss together can come near the value
            return _ZERO
        said = self.need(d, "earlier_wash_sale")
        if said is not None and said > over + _SURE:
            self.against(d, ["earlier_wash_sale"], ["1e"])
            return None
        if said and worth > paid + _SURE and shown > worth + _SURE and said > shown - worth + _SURE:
            self.note("earlier_loss_can_hold_pay", document_id=d.id, amount=_dollars(said), room=_dollars(shown - worth))
        if said and near and said > over - (moved := sum((money(x, "1g") for x in near), _ZERO)) + _SURE:  # wash_sales.py adds that loss
            self.note("earlier_loss_can_hold_this_year", document_id=d.id, other=near[0].id, amount=_dollars(said), printed=_dollars(moved))
        return said

    def term(self, s: Sale) -> Sale:
        """Box 2 says long-term, and the days are a year or less. That can be wrong, counted from the grant: code T. But a broker also
        counts the days of shares that were sold at a loss before (26 CFR 1.6045-1(d)(7)(ii)), here in a sale of last year."""
        d, days = s.document, _days(s.document)
        if s.many or s.rows or s.start or days is None or not d.boxes.get("2_long_term") or days[1] > _years(days[0], 1) or (
                not self.early(days[0]) or self.passed_on(d)):
            return s
        if s.plan == OWN or self.said(d, "earlier_wash_sale"):
            return replace(s, start=_years(days[1], -1) - timedelta(days=1))  # the broker's term: its own first day is on no paper
        self.note("term_by_the_days", document_id=d.id)
        return s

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

    def below_box_1e(self, d: FactDocument, cost: Decimal) -> None:
        """A loss that the broker has put into box 1e belongs in the adjusted cost too. One of this year is asked about."""
        if printed(d) > cost + _SURE and not self.passed_on(d):
            self.note("adjusted_cost_below_box_1e", document_id=d.id, adjusted=_dollars(cost), printed=_dollars(printed(d)))

    def by_value(self, d: FactDocument) -> tuple[Decimal, list[Ref]] | None:
        """The supplement's cost, or without one the value of a share on the day times the number of shares."""
        if (cost := self.adjusted(d)) is not None:
            # The cost of the whole statement, or of one share, typed for this sale. Shares held for years can have gained much.
            price = money(d, "1d")
            if price and (cost >= price * Decimal("1.5") or cost * 10 <= price):
                self.note("share_cost_far_from_price", document_id=d.id, adjusted=_dollars(cost), amount=_dollars(price))
            self.below_box_1e(d, cost)
            bare = self.without_wash(d, cost)
            return None if bare is None else (bare, self.refs(d, "adjusted_cost", "wash_sale_in_cost"))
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
        if plan in (OWN, OWN_TOO):
            self.own_money(d)
            return None
        self.of_a_plan.add(d.id)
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
        shown = None if self.passed_on(d) or self.said(d, "wash_sale_in_cost") else money(d, "1e")  # it is no price paid while a loss can be in it
        if shown and shown < cost - _SURE and not (plan == RSU and shown * 100 > cost and not many and self.early(_day(d, "1b"))):
            paid = shown
        elif plan == RSU:  # more than a par value is no price: a loss of last year can be in box 1e
            paid = _ZERO
        else:  # box 1e is empty or 0, or the broker has added the pay already: it does not say what was paid
            paid = self.need(d, "share_price_paid")
            if paid is None:
                return None
            if paid > cost + _SURE:
                self.against(d, ["share_price_paid", "adjusted_cost" if self.said(d, "adjusted_cost") is not None else "share_value"])
                return None
            paid = min(paid, cost)
            if cost - paid <= _SURE and self.said(d, "section_83b_copy") != "with_copy":
                self.note("share_paid_is_whole_cost", document_id=d.id, paid=_dollars(paid))
        return Sale(d, plan, cost, paid, cost - paid, many=many, inputs=(*told, *refs, *self.refs(
            d, "share_price_paid", "taxed_as_pay", "earlier_wash_sale")))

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
        if not shown or self.passed_on(d) or self.said(d, "wash_sale_in_cost"):  # the price paid is on neither paper, and the pay of the year hangs on it
            self.lack("share_lots_apart", d)
            return None
        self.below_box_1e(d, cost)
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
        earlier = self.earlier_loss(d, price * count, value * count)
        if earlier is None:
            return None
        found = self.with_paper(d, p, _cents(price * count), _cents(pay * count), names, earlier)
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

    def with_paper(self, d: FactDocument, p: FactDocument, paid: Decimal, pay: Decimal, names: Iterable[str],
                   earlier: Decimal = _ZERO) -> Sale | None:
        """``earlier``: the loss of a sale of last year, which is neither price nor pay."""
        shown = money(d, "1e")
        if shown and abs(shown - paid) <= _SURE:
            paid = shown  # the broker's cents
        cost, said = paid + pay + earlier, self.adjusted(d)
        if said is not None and abs(said - cost) > max(_SURE, cost / 1000):
            self.lack("share_costs_disagree", d, adjusted=f"{said:.2f}", worked=f"{cost:.2f}")
            return None
        refs = [*(box(p.id, name) for name in ("1", "2", *names, _NUMBER[p.kind]) if p.boxes.get(name)), box(d.id, "1d")]
        return Sale(d, PAPERS[p.kind], cost, paid, pay,
                    inputs=(*refs, *self.refs(d, "share_count", "share_split", "adjusted_cost", "taxed_as_pay", "earlier_wash_sale")))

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
        earlier = self.earlier_loss(d, price * count, value * count)
        if earlier is None:
            return None
        if earlier and not (each := self.need(d, "last_year_loss_in_every_share")):  # the limit to the gain is that of each share
            if each is False:
                self.lack("last_year_loss_in_some_shares", d)
            return None
        # "the excess (if any) of the amount realized ... over the adjusted basis" (IRC 422(c)(2)(B))
        spread, gain = max(_ZERO, value - price), max(_ZERO, (proceeds - earlier) / count - price)
        self.options[d.id] = option = _Option(p, count, price, value, spread, min(spread, gain), earlier / count)
        return self.option_sale(d, option, _ZERO) if spread <= gain else Sale(d, ISO, _cents(price * count) + earlier)  # then wash() settles the pay

    def option_sale(self, d: FactDocument, o: _Option, replaced: Decimal) -> Sale | None:
        """"does not apply if the disposition is a sale or exchange with respect to which a loss (if sustained) would not be
        recognized", as in a wash sale (26 CFR 1.422-1(b)(2)(ii)): the limit to the gain falls away. Share by share: section
        422(c)(2) speaks of "a share"."""
        pay = o.least * o.count + (o.spread - o.least) * replaced
        return self.with_paper(d, o.paper, _cents(o.price * o.count), _cents(pay), ("3", "4"), _cents(o.earlier * o.count))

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
        out = [s for s in found if s.document.id in self.cost_open]
        found = [s for s in found if s not in out]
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

    def paystub(self, s: Sale) -> dict[str, bool]:
        """There is no Form W-2 for this pay yet: a pay stub stands in for it."""
        came = _day(s.document, "1b")
        now = s.plan in (ESPP, ISO) or came is None or came.year == self.facts.year
        return {"paystub": True} if now and any(d.projected for d in _of_owner(self.facts, s.document, "W-2")) else {}

    def no_pay(self, s: Sale, missing: Decimal) -> Decimal | None:
        """What is in the cost and on no Form W-2 can be the loss of a sale of an earlier year, which the broker's adjusted cost has too (IRC
        1091(d); 26 CFR 1.6045-1(d)(6)(iii)(A)): no pay, and the Form W-2 is right without it."""
        if not self.early(_day(s.document, "1b")):
            return _ZERO
        said = self.need(s.document, "earlier_wash_sale")
        if said is not None and said > missing + _SURE:
            self.against(s.document, ["earlier_wash_sale", "taxed_as_pay", "adjusted_cost"])
            return None
        return said

    def label_has_just_these(self, s: Sale, found: Iterable[Sale]) -> bool:
        """The Form W-2 shows as much pay as all costs of the year have, to the dollar: then none of them has a loss in it."""
        code, year = s.plan == OPTION, self.facts.year
        these = [x for x in found if x.document.owner == s.document.owner and x.plan not in (OWN, ESPP, ISO) and (x.plan == OPTION) is code
                 and ((day := _day(x.document, "1b")) is None or day.year == year)]
        forms = _of_owner(self.facts, s.document, "W-2")
        shown = sum(w2.box12_amounts(forms, frozenset({"V"})).values(), _ZERO) if code else _labels(forms, "rsu")
        return s in these and abs(shown - sum((x.pay for x in these), _ZERO)) <= _SURE

    def unasked(self, s: Sale) -> Sale:
        """The Form W-2 has pay for all of the cost, which is no proof: box 14 has the shares that were kept too. So a loss of an earlier
        year can be in an adjusted cost (IRC 1091(d)). The sum is the same, but its days count too (IRC 1223(3)), and it can be in some of
        the shares alone. That matters where new shares came around the sale. Nobody asks for those beside a gain."""
        d, days = s.document, _days(s.document)
        if self.said(d, "adjusted_cost") is None or self.paper_of(d) is not None or not self.early(_day(d, "1b")):
            return s
        if days is not None:
            same = [(x, _days(x)) for x in self.facts.documents if x.kind == "1099-B" and _days(x) and self.one_company(
                _company(d), _company(x), ask=False)]
            taken = next((t for x, _ in same if (t := self.said(x, "taken_last_year")) is not None), None)
            told = taken is not None and days[0] >= around(min(gone for _, (_, gone) in same))[0]
            if told and days[0].isoformat() not in {lot["day"] for lot in taken}:
                return s
            if not told and (s.replaced or any(gone > days[1] and came <= around(days[1])[1] and came >= around(days[1])[0] and x is not d
                                               for x, (came, gone) in same)):
                self.note("earlier_loss_not_asked", document_id=d.id)
            elif not told:
                self.under_a_gain(s)
        return replace(s, unasked=True)

    def under_a_gain(self, s: Sale) -> None:
        """Some shares can have a loss of their own under the gain of all, or under a result of nothing, and new shares take it away (IRC
        1091(a) and (d)). Of a sale without a loss nobody asks for new shares."""
        d, days = s.document, _days(s.document)
        said = any(n.code == "loss_under_a_gain" and n.params["document_id"] == d.id for n in self.out.notes)
        if days is not None and (money(d, "1d") or _ZERO) >= s.cost and self.said(d, "replacement_shares") is None and not said:
            first, last = around(days[1])
            self.note("loss_under_a_gain", document_id=d.id, first=first.isoformat(), last=last.isoformat())

    def of_the_day(self, mine: list[Sale], forms: list[FactDocument]) -> list[Sale]:
        year, five = self.facts.year, [a for d in forms if not d.projected and (a := money(d, "5"))]
        shown = {"V": sum(w2.box12_amounts(forms, frozenset({"V"})).values(), _ZERO), "rsu": _labels(forms, "rsu")}
        for s in mine:  # box 1e stands as the price paid, and a broker can have added the loss of an earlier year to it
            if s.plan == OPTION and s.paid and s.paid == s.shown and self.early(_day(s.document, "1b")) and not self.said(
                    s.document, "earlier_wash_sale"):
                self.under_a_gain(s)
        for plan in dict.fromkeys(s.plan for s in mine):
            these = [s for s in mine if s.plan == plan and s.pay > 0]
            # A total of many lots has no year of its own: only a paper that covers all of them says it for this one.
            dated = [s for s in these if (day := _day(s.document, "1b")) is None or day.year == year]
            total, on_form = sum((s.pay for s in dated), _ZERO), shown["V" if plan == OPTION else "rsu"]
            covered = on_form >= total - _SURE
            unsettled = set()
            for s in these:
                d = s.document
                if s in dated and covered:
                    if not self.label_has_just_these(s, mine):
                        mine[mine.index(s)] = self.unasked(s)
                    continue
                paid = self.need_pay(s)
                if paid is None or paid >= s.pay - _SURE:
                    continue
                lost = self.no_pay(s, s.pay - paid)
                if lost is None:
                    unsettled.add(d.id)
                elif paid < s.pay - lost - _SURE:
                    self.lack("share_pay_not_on_w2", d, amount=_dollars(s.pay - lost - paid), **self.paystub(s))
                elif lost:
                    mine[mine.index(s)] = replace(s, pay=s.pay - lost)
            ids = {s.document.id for s in dated} - unsettled
            dated = [s for s in mine if s.document.id in ids]
            total, now = sum((s.pay for s in dated), _ZERO), [s for s in dated if _day(s.document, "1b") is not None]
            # Box 14 has no fixed labels, and another Form W-2 may be missing: this is said and stops nothing.
            if 0 < on_form < total - _SURE and all((self.said(s.document, "taxed_as_pay") or _ZERO) >= s.pay - _SURE for s in dated):
                self.note("share_pay_over_label", documents=[s.document.id for s in dated], amount=_dollars(total), printed=_dollars(on_form))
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
        by_label: set[str] = set()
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
                    by_label.add(s.document.id)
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
            by_label.clear()
        elif room and not there and abs(room - total) <= Decimal("0.01"):
            self.note("share_pay_may_be_on_w2", document_id=due[0].document.id, amount=_dollars(total))
        mine = [self.unasked(s) if s.document.id in by_label else s for s in mine]
        out = [replace(s, off_w2=s.pay - on_form[s.document.id]) if s.pay > 0 else s for s in mine]
        left = [s for s in out if s.off_w2 >= Decimal("0.5")]
        if left:
            self.note("share_pay_added", documents=[s.document.id for s in left], amount=_dollars(sum(s.off_w2 for s in left)),
                      **self.paystub(left[0]))
        return [replace(s, off_w2=_ZERO) if s not in left else s for s in out]

    # ── for wash_sales.py ────────────────────────────────────────────────────
    company, days = staticmethod(_company), staticmethod(_days)

    def limited(self, d: FactDocument) -> _Option | None:
        """The option of a sale whose pay is limited to the gain, unless the shares were replaced."""
        option = self.options.get(d.id)
        return option if option is not None and option.least < option.spread else None

    def bought(self, d: FactDocument) -> Sale | None:
        """Shares from the market whose cost or loss is no longer the broker's alone. None: a question is open."""
        cost = self.without_wash(d, printed(d))
        return None if cost is None else Sale(d, OWN, cost, paid=cost, inputs=(*self.refs(d, "wash_sale_in_cost"),))

    def rests(self, code: str, d: FactDocument, amount: Decimal) -> None:
        first, last = around(_day(d, "1c"))
        self.note(code, document_id=d.id, amount=_dollars(amount), first=first.isoformat(), last=last.isoformat())

    def kept_on_papers(self, sale: FactDocument) -> list[tuple[str, date, Decimal, date]]:
        """(id, day, shares, day of that number) of what each Form 3921 or 3922 of this company and of the 61 days has besides the
        shares that were sold on this return."""
        mine, out, (first, last) = _company(sale), [], around(_day(sale, "1c"))
        for p in self.facts.documents:
            came = _day(p, "2") if p.kind in PAPERS else None
            if came and first <= came <= last and _number(p, _NUMBER[p.kind]) and self.one_company(mine, _company(p)) and (
                    kept := self.left_of(p)) > 0:
                after = [_day(d, "1c") for d in self.from_paper(p) if (self.said(d, "share_split") or 1) != 1]
                out.append((p.id, came, kept, max(after, default=came)))
        return out

    def left_of(self, p: FactDocument) -> Decimal:
        """The shares of a Form 3921 or 3922 that were not sold on this return."""
        sold = self.from_paper(p)
        split = max((self.said(d, "share_split") or Decimal(1) for d in sold), default=Decimal(1))
        return (_number(p, _NUMBER[p.kind]) or _ZERO) * split - sum((self.shares(d) or _ZERO for d in sold), _ZERO)

    def left_to_the_broker(self, found: list[Sale]) -> list[Sale]:
        """For checkup.py: the right cost, and of wash sales what the broker shows."""
        out = []
        for s in found:
            option = self.options.get(s.document.id)
            s = s if option is None else self.option_sale(s.document, option, _ZERO) or s
            out.append(replace(s, cost=printed(s.document) if s.plan == OWN else s.cost, disallowed=money(s.document, "1g") or _ZERO))
        return out

    def say_wash_sales(self, found: list[Sale]) -> None:
        """Where they are others than the broker's. The loss on bought shares and their cost change with nothing else said about them."""
        other = [s for s in found if abs(s.disallowed - (money(s.document, "1g") or _ZERO)) > _SURE]
        moved = [s for s in found if s.plan == OWN and s.shown is not None and abs(s.cost - s.shown) > _SURE]
        if told := other or moved and [s for s in found if s.disallowed > 0]:
            self.note("wash_sales_worked_out", documents=[s.document.id for s in told], amount=_dollars(sum((s.disallowed for s in told), _ZERO)),
                      printed=_dollars(sum(((money(s.document, "1g") or _ZERO) for s in told), _ZERO)))

    # ── all of it ────────────────────────────────────────────────────────────
    def run(self) -> Shares:
        as_printed, before = set(self.facts.printed_cost), len(self.check.problems)
        found = [s for d in self.sold if (s := self.read(d)) is not None]
        if self.gains:
            found += self.own_money_beside_a_plan()
        if found and any(code in _DEFERRED for d in self.facts.documents if d.kind == "W-2" for _, code, _ in w2.box12(d)):
            self.check.refuse("deferred_share_pay_not_covered")
        # A loss can go into the cost of any other sale, so all of them have to be read first.
        if len(self.check.problems) == before:
            found = self.left_to_the_broker(found) if self.facts.wash_sales_left_out else WashSales(self).work(found)
            if len(self.check.problems) == before:
                for d in self.sold:
                    self.too_little(d)
                self.say_wash_sales(found)
                found = [self.term(s) for s in found]
        # Until then the pay of an incentive option is not settled.
        found = self.check_pay(found if len(self.check.problems) == before else [s for s in found if s.document.id not in self.options])
        if self.facts.share_pay_left_out:
            found = [replace(s, off_w2=_ZERO) for s in found]
        found = [replace(s, cost=printed(s.document), disallowed=money(s.document, "1g") or _ZERO, start=None, rows=())
                 if s.document.id in as_printed else s for s in found]
        self.out.either_term = [x for x in self.out.either_term if x[0] not in as_printed]
        same = [s for s in found if s.plan == OWN and s.shown == s.cost and not s.wash and not s.rows and s.start is None]
        self.out.plain |= {s.document.id for s in same}  # nothing of the broker's was wrong
        found = [s for s in found if s not in same]
        self.out.sales |= {s.document.id: s for s in found}
        for s in found:
            if s.plan != OWN:
                count = None if s.many else self.shares(s.document)
                self.note("share_cost", document_id=s.document.id, printed=None if s.shown is None else _dollars(s.shown), cost=_dollars(s.cost),
                          paid=_dollars(s.paid), pay=_dollars(s.pay), added=_dollars(s.cost - s.paid - s.pay), on_return=_dollars(s.off_w2),
                          each=f"{s.cost / count:.2f}" if count else None, **({"unasked": True} if s.unasked else {}))
            if s.many and not (s.shown is not None and abs(s.shown - s.cost) < _cent and s.document.boxes.get("12")):
                self.note("list_of_lots_needed", document_id=s.document.id)
        # Whatever came of the questions: no sale of these shares goes on with the broker's cost and without a word.
        for d in self.sold:
            if d.id not in self.out.sales and d.id not in self.out.plain and not self.check.problems:
                self.lack("share_cost_not_shown", d)
        return self.out


def _labels(forms: Iterable[FactDocument], kind: str) -> Decimal:
    return sum((amount for d in forms for label, amount in w2.box14_amounts(d) if w2.SHARE_PAY.get(label) == kind), _ZERO)


def asked_about(documents: list[FactDocument], answers: dict[str, Any], document_id: str, question: str) -> dict[str, Any]:
    """What a question about one sale names beside it: ``first`` and ``last`` of the days it is about, the new shares ``on_papers``,
    which are not to be entered again, the ``year`` of the Form W-2 to look at, or the ``companies`` to compare. ``answers``: those about the sales, in their own types."""
    facts = SimpleNamespace(documents=documents, answers=answers, unknown=[])
    look, d = _Reader(Check(facts), []), next((x for x in documents if x.id == document_id), None)  # type: ignore[arg-type]
    if d is None or d.kind != "1099-B":
        return {}
    came, sold = _day(d, "1b"), _day(d, "1c")
    if question == "same_company":
        name = _company(d)
        return {"companies": [_printed_name(d), *look.named_like(name, name)[1]]} if name else {}
    if question == "taxed_as_pay":
        paper = look.paper_of(d)
        of_sale = (PAPERS[paper.kind] if paper is not None else look.said(d, "share_source")) in (ESPP, ISO) and (
            look.said(d, "plan_under_423") is not False)
        day = sold if of_sale else came
        if day is None:
            return {}
        stub = any(x.kind == "paystub" and (paid := _day(x, "pay_date")) and paid.year == day.year for x in documents if x.owner == d.owner)
        return {"year": day.year, **({"paystub": True} if stub else {})}
    if question not in AROUND or came is None or sold is None:
        return {}
    wash = WashSales(look)
    if question == "taken_last_year":  # the new shares that a sale of this year and one of the year before can both reach
        return {"first": wash.all_days(d)[0].isoformat(), "last": date(sold.year, 1, 30).isoformat()}
    first, last = wash.all_days(d) if question in SPLIT else around(sold)
    return {"first": first.isoformat(), "last": last.isoformat(), **({"on_papers": [
        {"day": day.isoformat(), "shares": f"{n.normalize():f}"} for day, n in wash.shown(d)]} if question == "replacement_shares" else {})}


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
        elif kept := check.need("incentive_shares_kept"):
            check.refuse("incentive_shares_kept_not_covered", document_id=p.id)
        elif kept is False and gone < came * max(splits, default=Decimal(1)) - _SHARES and (gone or not any(_day(d, "1b") == used for d in sold)):
            # The answer says that all were sold, and the entries do not have them all: a Form 1099-B can still be on its way.
            check.add("missing", "option_shares_not_all_sold", document_id=p.id, question="incentive_shares_kept",
                      shares=f"{(came * max(splits, default=Decimal(1))).normalize():f}", sold=f"{gone.normalize():f}")


def work(check: Check, sold: Iterable[FactDocument], *, gains: bool = True) -> Shares:
    """Every Form 1099-B of the return. ``gains``: False where the gain itself is not taxed, of a nonresident: then only pay that
    no Form W-2 has can matter, and only a person who has told of such shares is asked."""
    sold, facts = list(sold), check.facts
    told = facts.answers.get("taxpayer.sold_employer_stock")
    kept_options(check, sold)
    if not sold:
        return Shares()
    if paper_names_a_plan(facts.documents):
        yes = True
    else:
        yes = told if not gains else check.need("sold_employer_stock")
    if not yes:
        return Shares(plain={d.id for d in sold} if yes is False or not gains else set())
    if not gains:
        reader = _Reader(check, sold)
        statutory = [d for d in sold if reader.papers(d) or check.need("share_source", d.id) in (ESPP, ISO)]
        out = _Reader(check, statutory, gains=False).run()
        out.plain |= {d.id for d in sold} - out.sales.keys()
        return out
    return _Reader(check, sold).run()
