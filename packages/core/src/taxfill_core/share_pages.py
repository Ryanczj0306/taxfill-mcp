"""What the paper says about shares from an employer beside the amounts: which row each sale stands on, the page that explains the
cost, the totals that need a list of their lots, and the Forms W-2 behind a corrected cost.

Read 2026-12-26. "If you don't use the actual cost, attach an explanation of your basis" and, where a wash sale takes away less than
box 1g says, "attach a statement explaining the difference" (Instructions for Form 8949 (2025), pp. 6 and 10). Schedule NEC has no
column for a code: "if necessary, attach statement of descriptive details not shown below" (its line 16). Of the cost: 26 CFR
1.83-4(b)(1) and 1.421-2(b)(1)(i), IRC 423(c); of what a broker leaves out: 26 CFR 1.6045-1(d)(6)(ii)(A)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from taxfill_core.compute import employer_stock, nonresident, w2
from taxfill_core.compute.employer_stock import ESPP, ISO, OPTION, OWN, RESTRICTED, RSU, Sale
from taxfill_core.compute.engine import Check, money
from taxfill_core.compute.lines import form_of
from taxfill_core.compute.models import ComputedReturn, FactDocument, Ref, ReturnFacts
from taxfill_core.compute.shared import read_day
from taxfill_core.packet_models import Blank

__all__ = ["Row", "explanation", "pay_papers", "rows"]

_ROW = re.compile(r"((?:short|long)_term\.1\.row\d+|16\.row\d)\.d")
_BY_DAY = "section 83; 26 CFR 1.83-4(b)(1)"
_EARLY = "26 CFR 1.421-2(b)(1)(i)"
_PLANS = {
    OWN: "bought with my own money", RSU: f"restricted stock units ({_BY_DAY})", RESTRICTED: f"restricted stock ({_BY_DAY})",
    OPTION: f"stock option or purchase plan, taxed when the shares came ({_BY_DAY})",
    ESPP: "employee stock purchase plan (sections 421 and 423)", ISO: f"incentive stock option, sold early ({_EARLY})",
}
_ESPP_HELD = {True: "employee stock purchase plan, both holding periods kept (section 423(c))",
              False: f"employee stock purchase plan, sold early ({_EARLY})"}


class Row(NamedTuple):
    """A sale of shares from an employer where it stands: ``line`` "short_term.1.row01" of Form 8949 with the letter of its box, or
    "16.row1" of Schedule NEC, which has none."""

    sheet: str
    line: str
    box: str
    sale: Sale


def _sales(facts: ReturnFacts, form: str) -> dict[str, Sale]:
    if form == "sched_nec":  # never the statement of a dual-status year: such a return takes no Form 1099-B
        return nonresident._shares(facts).sales
    return employer_stock.work(Check(facts), [d for d in facts.documents if d.kind == "1099-B"]).sales


def rows(facts: ReturnFacts, computed: ComputedReturn) -> list[Row]:
    """In the order of the forms. A sale whose cost is the one the broker shows stands on Schedule D alone, and is not among them."""
    out: list[Row] = []
    sales: dict[str, dict[str, Sale]] = {}
    for sheet, lines in computed.forms.items():
        if (form := form_of(sheet)) not in ("f8949", "sched_nec"):
            continue
        for name, found in lines.items():
            if (match := _ROW.fullmatch(name)) is None:
                continue
            if form not in sales:
                sales[form] = _sales(facts, form)
            sale = next((s for ref in found.source.inputs if (s := sales[form].get(ref.document_id or ""))), None)
            if sale is not None:
                part = name.partition(".")[0]
                letter = next((box.rpartition(".")[2].upper() for box in computed.boxes.get(sheet, ()) if box.startswith(f"{part}.box.")), "")
                out.append(Row(sheet, match[1], letter, sale))
    return out


def _dollars(amount: Decimal | None) -> str:
    return "none" if amount is None else f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


def _date(d: FactDocument, name: str) -> str:
    day = read_day(d.boxes.get(name)) or ""
    if not day[:1].isdigit():
        return "on several days"
    return _day(date.fromisoformat(day))


_ON_THIS_RETURN = "Taxed as pay (Schedule 1 (Form 1040), line 8k, of this return): {}"


def _parts(sale: Sale, year: int) -> list[str]:
    """What the cost is made of. The lines add up to it, to the cent."""
    d, shown, added = sale.document, sale.shown, sale.cost - sale.paid - sale.pay
    out = []
    if sale.plan == OWN:
        out.append(f"Amount paid: {_dollars(sale.paid)}")
    elif sale.unasked:  # what counts as pay can hold the loss of an earlier year, and this page is signed for
        out.append(f"Amount paid, amount taxed as pay, and any loss of a sale in an earlier year (section 1091(d)), together: "
                   f"{_dollars(sale.paid + sale.pay - sale.off_w2)}")
        if sale.off_w2:
            out.append(_ON_THIS_RETURN.format(_dollars(sale.off_w2)))
    # Shares that vest cost nothing or next to nothing: a cost that the broker shows is no price that was paid.
    elif sale.plan == RSU and shown:
        out.append(f"Amount paid and amount taxed as pay, together: {_dollars(sale.paid + sale.pay)}")
    else:
        of_sale, came = sale.plan in (ESPP, ISO), read_day(d.boxes.get("1b")) or ""
        when = f"Form W-2 for {year if of_sale else came[:4]}" if of_sale or came[:1].isdigit() else "Form W-2 of the year when the shares came"
        out.append(f"Amount paid: {_dollars(sale.paid)}")
        if sale.pay > sale.off_w2 or not sale.pay:
            out.append(f"Taxed as pay{f' ({when})' if sale.pay else ''}: {_dollars(sale.pay - sale.off_w2)}")
        if sale.off_w2:
            out.append(_ON_THIS_RETURN.format(_dollars(sale.off_w2)))
    if added:
        out.append(f"Loss of an earlier wash sale, added to the cost: {_dollars(added)}")
    return [*out, f"My cost: {_dollars(sale.cost)}", f"Cost shown on Form 1099-B: {_dollars(shown)}"]


_ELSEWHERE = ", not counting shares that already took the loss of another sale (26 CFR 1.1091-1(e))"


_GONE = ", not counting shares that came in that time and were sold before these or with them"


def _wash(sale: Sale) -> list[str]:
    box_1g, loss = money(sale.document, "1g") or Decimal(0), sale.cost - (money(sale.document, "1d") or Decimal(0))
    if box_1g - sale.disallowed < 1:
        return [f"Loss not allowed because of a wash sale: {_dollars(sale.disallowed)}"] if sale.disallowed else []
    said = f"Wash sale: Form 1099-B shows {_dollars(box_1g)} in box 1g. With my cost "
    if loss <= 0 and not sale.disallowed:
        return [f"{said}there is no loss, so no loss is disallowed."]
    if sale.rows:  # some of the shares had a loss, whatever the whole sale had
        loss = sum((max(Decimal(0), part.cost - part.proceeds) for part in sale.rows), Decimal(0))
    said += f"the loss is {_dollars(loss)}. "
    besides = f"{_ELSEWHERE if sale.elsewhere else ''}{_GONE if sale.gone else ''}"
    if not sale.disallowed:
        return [f"{said}None of these shares were replaced within 30 days before or after the sale{besides}, "
                "so no loss is disallowed."]
    return [f"{said}The number of these shares that were replaced within 30 days before or after the sale is "
            f"{sale.replaced.normalize():f}{besides}, so {_dollars(sale.disallowed)} of the loss is not allowed."]


def _place(row: Row) -> str:
    _, _, copy = row.sheet.removeprefix("sched_nec").removeprefix("f8949").partition("_")
    at = int(row.line.rpartition("row")[2])
    if row.box:
        return f"Form 8949{f' (copy {copy})' if copy else ''}, Part {'I' if row.line.startswith('short') else 'II'}, box {row.box}, row {at}"
    return f"Schedule NEC (Form 1040-NR), line 16, row {at}"


def _day(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def _held(sale: Sale, on: list[Row]) -> list[str]:
    """Why shares stand in Part II though column (b) has a later day: IRC 1223(3)."""
    if not on[0].box:  # tax on Schedule NEC does not ask how long
        return []
    longer = "Because of a wash sale, the time that shares sold before were held counts too (section 1223(3)). "
    if sale.start is not None:
        return [f"{longer}These shares count as held since {_day(sale.start)}."]
    came = read_day(sale.document.boxes.get("1b")) or ""
    return [f"{longer}{part.shares.normalize():f} of these shares count as held since {_day(part.start)}."
            for part in sale.rows if part.start.isoformat() < came]


def _sale(on: list[Row], number: int, facts: ReturnFacts) -> str:
    """One sale, on one row or divided into several."""
    row = on[0]
    sale, d = row.sale, row.sale.document
    many = "This row has the totals of many lots. The attached list has each of them."
    plan = _ESPP_HELD[sale.held] if sale.plan == ESPP and sale.held is not None else _PLANS[sale.plan]
    if facts.answers.get(f"{d.id}.section_83b_copy") == "with_copy":
        plan = f"restricted stock, taxed at the transfer by an election under section 83(b) ({_BY_DAY})"
    name = " ".join(str(d.boxes.get("1a") or "Shares").split())
    out = [f"{number}. {name}{f' (sold by {d.payer.strip()})' if d.payer.strip() else ''}", *map(_place, on),
           *([many] if sale.many else [f"Acquired {_date(d, '1b')}, sold {_date(d, '1c')}"]), f"Plan: {plan}", *_parts(sale, facts.year)]
    if not row.box:  # Schedule NEC has no place for what a cost is made of, nor for a wash sale
        proceeds = money(d, "1d") or Decimal(0)
        gain = proceeds - sale.cost
        out.append(f"Sales price: {_dollars(proceeds)}; {'gain' if gain >= 0 else 'loss'}: {_dollars(abs(gain))}")
    return "\n".join([*out, *_held(sale, on), *_wash(sale)])


def explanation(found: list[Row], facts: ReturnFacts, joint: bool) -> tuple[list[str | tuple[str, str, Blank]], list[Ref]]:
    """The paragraphs of the page, and the boxes and answers they rest on. On a joint return each sale is under the name of the
    person whose shares they are."""
    own = ", except those marked as bought with my own money" if any(row.sale.plan == OWN for row in found) else ""
    earlier = ", and the loss of an earlier wash sale where there was one" if any(row.sale.unasked for row in found) else ""
    out: list[str | tuple[str, str, Blank]] = [
        f"I received the shares below under plans of an employer{own}. My cost is the amount I paid plus the amount that was taxed as pay{earlier}. "
        "Form 1099-B can show less, because a broker may not add the pay to the cost of shares granted or acquired after 2013 (26 CFR "
        "1.6045-1(d)(6)(ii)(A)). Amounts here have cents; those on the forms are whole dollars."]
    inputs: list[Ref] = []
    number = 0
    for owner, field in (("taxpayer", "taxpayer.full"), ("spouse", "spouse.full"), ("joint", "couple.full")):
        mine = [row for row in found if row.sale.document.owner == owner]
        if mine and joint:
            out.append((f"{owner}_shares", "Shares of", Blank(field=field)))
        for id_ in dict.fromkeys(row.sale.document.id for row in mine):
            number += 1
            on = [row for row in mine if row.sale.document.id == id_]
            out.append(_sale(on, number, facts))
            row, d = on[0], on[0].sale.document
            inputs += [ref for ref in (*(Ref(document_id=d.id, box=name) for name in ("1a", "1b", "1c", "1d", "1e", "1g") if d.boxes.get(name)),
                                       *row.sale.inputs) if ref not in inputs]
    return out, inputs


def pay_papers(facts: ReturnFacts, computed: ComputedReturn) -> dict[str, set[str]]:
    """Form 1099-B: the Forms W-2 of this return that hold the pay in its cost. Where one of them says so in box 12 or 14, the others
    are not among them."""
    out: dict[str, set[str]] = {}
    for sale in (row.sale for row in rows(facts, computed)):
        came = read_day(sale.document.boxes.get("1b")) or ""
        this_year = sale.plan in (ESPP, ISO) or not came[:1].isdigit() or came[:4] == str(facts.year)
        if sale.plan == OWN or sale.pay <= sale.off_w2 or not this_year:
            continue
        forms = [d for d in facts.documents if d.kind == "W-2" and ("joint" in (d.owner, sale.document.owner) or d.owner == sale.document.owner)]
        named = [d for d in forms if w2.box14_labels(d) & w2.SHARE_PAY.keys() or any(code == "V" for _, code, _ in w2.box12(d))]
        out[sale.document.id] = {d.id for d in named or forms}
    return out
