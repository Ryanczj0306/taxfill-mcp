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
from typing import Any

from taxfill_core.compute import w2
from taxfill_core.compute.engine import Check, money
from taxfill_core.compute.models import FactDocument, Note, Ref, ReturnFacts
from taxfill_core.compute.questions import SHARE_SOURCES
from taxfill_core.compute.sheet import answer, box
from taxfill_core.compute.shared import EXCHANGE, read_day
from taxfill_core.knowledge import Citation

__all__ = ["CITATIONS", "OWN", "PAPERS", "Sale", "Shares", "is_many", "kept_options", "paper_names_a_plan", "printed", "work"]

OWN, RSU, RESTRICTED, ESPP, OPTION, ISO, OTHER = SHARE_SOURCES
PAPERS = {"3921": ISO, "3922": ESPP}
_PRICE = {"3921": "3", "3922": "5"}      # what was paid for one share
_NUMBER = {"3921": "5", "3922": "6"}     # how many came
_SURE = Decimal(1)                       # amounts of two papers that differ by no more than their rounding
_SHARES = Decimal("0.0005")
_WINDOW = timedelta(days=30)
_ZERO = Decimal(0)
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
    inputs: tuple[Ref, ...] = ()

    @property
    def shown(self) -> Decimal | None:
        return money(self.document, "1e")

    @property
    def wash(self) -> bool:
        """Also where the broker counted a wash sale and there is none: code W then stands with 0 (Instructions for Form 8949)."""
        return bool(self.disallowed or money(self.document, "1g"))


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

    # what is asked of one sale
    def said(self, d: FactDocument, question: str) -> Any:
        return self.facts.answers.get(f"{d.id}.{question}")

    def unknown(self, d: FactDocument, question: str) -> bool:
        return f"{d.id}.{question}" in self.facts.unknown

    def need(self, d: FactDocument, question: str) -> Any:
        return self.check.need(question, d.id)

    def refuse(self, code: str, d: FactDocument, **params: Any) -> None:
        self.check.refuse(code, document_id=d.id, person=d.id, **params)

    def against(self, d: FactDocument, questions: list[str], boxes: Iterable[str] = ()) -> None:
        self.check.add("missing", "facts_contradict", document_id=d.id, person=d.id, questions=questions, boxes=list(boxes))

    def note(self, code: str, **params: Any) -> None:
        self.out.notes.append(Note(code=code, params=params))

    def count(self, d: FactDocument) -> Decimal | None:
        told, said = _told(d), self.said(d, "share_count")
        if told is None:
            said = self.need(d, "share_count")
            return said or None
        if said is not None and abs(said - told) > _SHARES:
            self.against(d, ["share_count"], ["1a"])
            return None
        return told

    def refs(self, d: FactDocument, *questions: str) -> list[Ref]:
        return [answer(f"{d.id}.{q}") for q in questions if self.said(d, q) is not None]

    # ── which plan ───────────────────────────────────────────────────────────
    def papers(self, d: FactDocument, plan: str = "") -> list[FactDocument]:
        """The Forms 3921 and 3922 of the day these shares came: box 2, and never box 7, the day they left."""
        day = _day(d, "1b")
        return [] if day is None else [p for kind, name in PAPERS.items() if plan in ("", name)
                                       for p in _of_owner(self.facts, d, kind) if _day(p, "2") == day]

    def fits(self, d: FactDocument, p: FactDocument) -> bool:
        """The broker's cost is the price on this paper, or its value on that day, for the shares that were sold."""
        count, shown = _told(d) or self.said(d, "share_count"), money(d, "1e")
        prices = [_number(p, _PRICE[p.kind]), _number(p, "4")]
        return bool(count and shown) and any(x and abs(x * count - shown) <= _SURE for x in prices)

    def plan(self, d: FactDocument) -> tuple[str | None, FactDocument | None]:
        said = self.said(d, "share_source")
        found = [p for p in self.papers(d) if self.fits(d, p)]
        if len({PAPERS[p.kind] for p in found}) == 1:
            plan = PAPERS[found[0].kind]
            if said not in (None, plan):
                self.against(d, ["share_source"], ["1b", "1e"])
                return None, None
            return plan, found[0]
        if said is None:
            self.need(d, "share_source")
            return None, None
        here = self.papers(d, said) if said in (ESPP, ISO) else []
        if len(here) > 1:  # two purchases on one day, and the broker's cost is neither price
            self.refuse("share_paper_not_clear", d)
            return None, None
        return said, here[0] if here else None

    # ── the cost ─────────────────────────────────────────────────────────────
    def split(self, d: FactDocument, p: FactDocument | None = None) -> Decimal | None:
        """How many shares one share of that day has become. The price or value on a paper of the day belongs to the shares of the
        day, and a split leaves the cost of the lot as it is. The broker's own cost shows that there was none."""
        if _day(d, "1b") == _day(d, "1c") or p is not None and self.fits(d, p):
            return Decimal(1)
        return self.need(d, "share_split") or None

    def adjusted(self, d: FactDocument) -> Decimal | None:
        """The right cost as the broker's supplement prints it. Never 0: nothing that vests is worth nothing."""
        said = self.said(d, "adjusted_cost")
        if said is not None and not said:
            self.refuse("share_cost_not_shown", d)
            return None
        return said

    def by_value(self, d: FactDocument) -> tuple[Decimal, list[Ref]] | None:
        """The supplement's cost, or without one the value of a share on the day times the number of shares."""
        if (cost := self.adjusted(d)) is not None:
            return cost, self.refs(d, "adjusted_cost")
        if self.said(d, "adjusted_cost") is not None:
            return None
        if not self.unknown(d, "adjusted_cost"):
            self.need(d, "adjusted_cost")
            return None
        if is_many(d) or self.unknown(d, "share_value"):
            self.refuse("share_cost_not_shown", d)
            return None
        value, count, split = self.need(d, "share_value"), self.count(d), self.split(d)
        if not value or not count or not split:
            if value is not None and not value:
                self.refuse("share_cost_not_shown", d)
            return None
        # A price far below the value on the paper can be a fall, or a split that nobody thought of.
        if split == 1 and (price := (money(d, "1d") or _ZERO) / count) <= value * 2 / 3:
            self.note("share_price_fell_or_split", document_id=d.id, value=f"{value:f}", price=f"{price:.2f}")
        return _cents(value / split * count), self.refs(d, "share_value", "share_count", "share_split")

    def read(self, d: FactDocument) -> Sale | None:
        """The cost and its parts, before anything about a wash sale or the Form W-2."""
        plan, paper = self.plan(d)
        if plan is None:
            return None
        if plan == OWN:
            self.out.plain.add(d.id)
            return None
        if plan == OTHER:
            self.refuse("share_source_not_covered", d)
            return None
        held = _day(d, "1b"), _day(d, "1c")
        # "The section 1202 exclusion applies only to QSB stock held for more than 5 years" (Instructions for Schedule D (2025), p. 7).
        if None not in held and held[1] > _years(held[0], 5) and self.need(d, "small_company_shares"):
            self.refuse("small_company_shares_not_covered", d)
        self.work_abroad(d, paper)
        many = is_many(d)
        if many:
            self.lots(d)
        if plan == ISO:
            return self.incentive(d, paper, many)
        if plan == ESPP:
            return self.purchase(d, paper, many)
        refs: list[Ref] = []
        if plan == RESTRICTED:
            chosen = self.need(d, "section_83b_copy")
            if chosen == "without_copy":
                self.refuse("section_83b_copy_needed", d)
            refs = self.refs(d, "section_83b_copy")
        elif plan == OPTION and not many and held[0].year == self.facts.year and not self.codes_v(d):
            self.refuse("option_kind_not_clear", d)  # no Form 3921 and no code V: which kind of option decides about the pay
            return None
        return self.by_day(d, plan, many, refs)

    def by_day(self, d: FactDocument, plan: str, many: bool, refs: list[Ref]) -> Sale | None:
        """Pay of the day the shares came: RSU, restricted stock, an option of the ordinary kind, a plan outside section 423."""
        found = self.by_value(d)
        if found is None:
            return None
        cost, told = found
        shown = money(d, "1e")
        paid = shown if shown and shown < cost - _SURE else _ZERO
        return Sale(d, plan, cost, paid, cost - paid, many=many, inputs=(*told, *refs, *self.refs(d, "taxed_as_pay")))

    def lots(self, d: FactDocument) -> None:
        """A loss hides in a total of many lots, and with it a wash sale."""
        lost = self.need(d, "loss_in_a_lot")
        if lost or money(d, "1g"):
            self.refuse("lot_with_a_loss_in_a_total", d)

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
                self.refuse("share_cost_not_shown", d)
            elif self.said(d, "adjusted_cost") is None:
                self.need(d, "adjusted_cost")
            return None
        shown = money(d, "1e")
        if not shown:  # the price paid is on neither paper, and the pay of the year hangs on it
            self.refuse("share_lots_apart", d)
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
        if count > came[0] * split + _SHARES:  # more were sold than came: a split, or another lot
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
            self.check.add("missing", "share_costs_disagree", document_id=d.id, person=d.id, adjusted=f"{said:.2f}", worked=f"{cost:.2f}")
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
            self.refuse("share_lots_apart", d)
            return None
        if p is None:
            self.check.add("missing", "document_missing", document_kind="3921", owner=d.owner)
            return None
        given, prices, proceeds = self.of_paper(d, p), self.boxes(p, "3", "4"), money(d, "1d")
        if given is None or prices is None or proceeds is None:
            return None
        count, split = given
        price, value = (x / split for x in prices)
        spread, gain = max(_ZERO, value - price), max(_ZERO, proceeds / count - price)
        pay = min(spread, gain) * count
        # "does not apply if the disposition is a sale or exchange with respect to which a loss (if sustained) would not be
        # recognized", as in a wash sale (26 CFR 1.422-1(b)(2)(ii)). Share by share: section 422(c)(2) speaks of "a share".
        replaced = self.replaced(d, spread * count - pay, "share_pay_rests_on_answer") if proceeds < value * count - _cent else None
        if replaced is not None:
            pay += (spread - min(spread, gain)) * replaced
        return self.with_paper(d, p, _cents(price * count), _cents(pay), ("3", "4"))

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

    def of_the_day(self, mine: list[Sale], forms: list[FactDocument]) -> list[Sale]:
        year, five = self.facts.year, [a for d in forms if (a := money(d, "5"))]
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
                paid = self.need(d, "taxed_as_pay")
                if paid is not None and paid < s.pay - _SURE:
                    self.refuse("share_pay_not_on_w2", d, amount=_dollars(s.pay - paid))
            if five and now and sum(five) < sum(s.pay for s in now) - _SURE:  # this pay is in box 5 too, which has no limit
                self.refuse("share_pay_not_on_w2", now[0].document, amount=_dollars(sum(s.pay for s in now) - sum(five)))
        return mine

    def of_the_sale(self, mine: list[Sale], forms: list[FactDocument]) -> list[Sale]:
        """This pay stands in box 1 and never in boxes 3 and 5 (Instructions for Forms W-2 and W-3 (2025), p. 17), so box 1 with
        the deferrals of box 12 has to be larger than box 5 by at least that much. It can only contradict, never prove."""
        due = [s for s in mine if s.pay > 0]
        if not due:
            return mine
        total, room = sum((s.pay for s in due), _ZERO), None
        if forms and all(money(d, "5") for d in forms):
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
                elif (said := self.need(s.document, "taxed_as_pay")) is not None:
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
                if (said := self.need(s.document, "taxed_as_pay")) is not None:
                    on_form[s.document.id] = min(s.pay, said)
        elif room and not there and abs(room - total) <= Decimal("0.01"):
            self.note("share_pay_may_be_on_w2", document_id=due[0].document.id, amount=_dollars(total))
        out = [replace(s, off_w2=s.pay - on_form[s.document.id]) if s.pay > 0 else s for s in mine]
        left = [s for s in out if s.off_w2 >= Decimal("0.5")]
        if left:
            self.note("share_pay_added", documents=[s.document.id for s in left], amount=_dollars(sum(s.off_w2 for s in left)))
        return [replace(s, off_w2=_ZERO) if s not in left else s for s in out]

    # ── wash sales ───────────────────────────────────────────────────────────
    def arrivals(self, sale: FactDocument) -> list[list[Any]]:
        """[day, shares, the Form 1099-B they were sold on] of the shares of this company that the papers show, besides the ones
        that were sold here. Kept shares of the same lot are among them; the sold ones do not replace themselves."""
        out: list[list[Any]] = []
        mine, day = _company(sale), _day(sale, "1b")
        lots: dict[tuple[date, str], list[FactDocument]] = {}
        for d in self.facts.documents:
            if d.kind == "1099-B" and not is_many(d) and _one_company(mine, _company(d)):
                lots.setdefault((_day(d, "1b"), ""), []).append(d)
        for (came, _), group in lots.items():
            for d in group:
                if d.id != sale.id and came != day and _told(d):
                    out.append([came, _told(d), d.id])
        for p in self.facts.documents:
            came = _day(p, "2") if p.kind in PAPERS else None
            number = _number(p, _NUMBER[p.kind]) if came else None
            name = w2.same_name(str(p.boxes.get("corporation_name") or p.boxes.get("transferor_name") or p.payer or ""))
            if not number or name and mine and not _one_company(mine, name):
                continue
            from_it = [d for d in lots.get((came, ""), []) if self.fits(d, p) or self.said(d, "share_source") == PAPERS[p.kind]]
            kept = number - sum((_told(d) or _ZERO for d in from_it), _ZERO)
            if kept > 0:
                out.append([came, kept, None])
        return sorted(out, key=lambda x: (x[0], x[2] is None))

    def replaced(self, d: FactDocument, loss: Decimal, rests: str = "share_loss_rests_on_answer") -> Decimal | None:
        """How many of the sold shares were replaced from 30 days before to 30 days after the sale. What the papers show counts,
        whatever the answer is."""
        count, sold = self.count(d), _day(d, "1c")
        if count is None or sold is None:
            return None
        there = sum((n - self.used.get((day, id_), _ZERO) for day, n, id_ in self.arrivals(d) if abs(day - sold) <= _WINDOW), _ZERO)
        if there >= count:
            return count
        said = self.need(d, "replacement_shares")
        if said is None:
            return None
        if said and self.need(d, "replacement_in_ira"):
            self.refuse("loss_replaced_in_ira_not_covered", d)  # Rev. Rul. 2008-5: lost for good, and no cost goes up
            return None
        if not said and not there and (money(d, "1g") or _ZERO) > 0:
            self.against(d, ["replacement_shares"], ["1g"])  # the broker saw other shares
            return None
        if not said and not there:
            self.note(rests, document_id=d.id, amount=_dollars(loss), first=(sold - _WINDOW).isoformat(),
                      last=(sold + _WINDOW).isoformat())
        return min(count, max(said, there))

    def wash(self, found: list[Sale]) -> list[Sale]:
        """Section 1091: the loss goes to the new shares "in accordance with the order of their acquisition (beginning with the
        earliest acquisition)" (26 CFR 1.1091-1(c)), into their cost, with the days the old ones were held (Pub. 550
        (2025), ch. 4, Wash Sales)."""
        by_id = {s.document.id: s for s in found}
        order = sorted((s for s in found if not s.many), key=lambda s: (_day(s.document, "1c"), _day(s.document, "1b")))
        for d in [s.document for s in order]:
            s = by_id[d.id]
            loss = s.cost - (money(d, "1d") or _ZERO)
            if loss < _cent:
                continue
            count = self.count(d)
            k = self.replaced(d, loss)
            if not k or not count:
                continue
            taken = loss * k / count
            if s.plan == ISO:  # the replaced shares have the whole spread as pay, and all of the loss is theirs
                taken = min(loss, max(_ZERO, (_number(self.papers(d, ISO)[0], "4") / (self.said(d, "share_split") or 1) * count
                                             - (money(d, "1d") or _ZERO)) * k / count))
            taken = _cents(taken)
            by_id[d.id] = replace(s, disallowed=taken, replaced=k, inputs=(*s.inputs, *self.refs(d, "replacement_shares")))
            self.pass_on(d, k, taken, by_id)
        for s in by_id.values():
            printed_ = money(s.document, "1g")
            if printed_ and s.disallowed < printed_ - _SURE:
                self.note("wash_sale_smaller_than_box_1g", document_id=s.document.id, amount=_dollars(s.disallowed),
                          printed=_dollars(printed_))
        return list(by_id.values())

    def pass_on(self, d: FactDocument, k: Decimal, taken: Decimal, by_id: dict[str, Sale]) -> None:
        """The loss into the cost of the new shares: on this return where they were sold in the year too, else a note to keep."""
        sold, came, left = _day(d, "1c"), _day(d, "1b"), k
        for day, n, id_ in self.arrivals(d):
            free = n - self.used.get((day, id_), _ZERO)
            if abs(day - sold) > _WINDOW or free <= 0 or left <= 0:
                continue
            here = min(free, left)
            self.used[day, id_] = self.used.get((day, id_), _ZERO) + here
            if id_ is None:
                continue
            other = next(x for x in self.facts.documents if x.id == id_)
            gone, start = _day(other, "1c"), day - (sold - came)
            # Sold before this sale, or long-term by the days of the old shares: the lot would be on two rows.
            if gone < sold or (gone > _years(day, 1)) != (gone > _years(start, 1)) or id_ not in by_id and id_ not in self.out.plain:
                self.refuse("wash_sale_chain_not_covered", d, other=id_)
                return
            more = _cents(taken * here / k)
            new = by_id.get(id_) or Sale(other, OWN, printed(other), paid=printed(other))
            by_id[id_] = replace(new, cost=new.cost + more, inputs=(*new.inputs, *(
                self.refs(d, "adjusted_cost", "share_value") or [box(d.id, "1d")])))
            self.out.plain.discard(id_)
            taken, k, left = taken - more, k - here, left - here
        if left > 0:
            self.note("wash_sale_keep", document_id=d.id, amount=_dollars(taken), shares=f"{left.normalize():f}", days=(sold - came).days)

    # ── all of it ────────────────────────────────────────────────────────────
    def run(self) -> Shares:
        self.used: dict[tuple[date, str | None], Decimal] = {}
        as_printed = set(self.facts.printed_cost)
        found = []
        for d in self.sold:
            if (s := self.read(d)) is not None:
                found.append(s)
        if found and any(code in _DEFERRED for d in self.facts.documents if d.kind == "W-2" for _, code, _ in w2.box12(d)):
            self.check.refuse("deferred_share_pay_not_covered")
        before = len(self.check.problems)
        found = self.check_pay(found)
        if len(self.check.problems) == before:
            found = self.wash(found)
        if self.facts.share_pay_left_out:
            found = [replace(s, off_w2=_ZERO) for s in found]
        found = [replace(s, cost=printed(s.document), disallowed=_ZERO) if s.document.id in as_printed else s for s in found]
        self.out.sales |= {s.document.id: s for s in found}
        for s in found:
            if s.plan != OWN:
                self.note("share_cost", document_id=s.document.id, printed=_dollars(printed(s.document)), cost=_dollars(s.cost),
                          paid=_dollars(s.paid), pay=_dollars(s.pay), added=_dollars(s.cost - s.paid - s.pay))
            if s.many and not (s.shown is not None and abs(s.shown - s.cost) < _cent and s.document.boxes.get("12")):
                self.note("list_of_lots_needed", document_id=s.document.id)
        return self.out


_cent = Decimal("0.005")


def _cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")


def _dollars(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), rounding="ROUND_HALF_UP"))


def _labels(forms: Iterable[FactDocument], kind: str) -> Decimal:
    return sum((amount for d in forms for label, amount in w2.box14_amounts(d) if w2.SHARE_PAY.get(label) == kind), _ZERO)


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
