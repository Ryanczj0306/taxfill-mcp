"""Interest, dividends and simple stock sales: Schedule B, Form 8949, Schedule D, and Form 8960.

Read 2026-12-22: Instructions for Form 1040 (2025), Lines 2a to 3b and 7a, pp. 25-26 and 31; Instructions for Schedule B,
Schedule D and Form 8949 (2025); Instructions for Form 8960 (2025), pp. 1 and 5-7."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core import calc
from taxfill_core.compute import employer_stock, foreign_interest, joint_choice
from taxfill_core.compute.common import SEPARATE, Work
from taxfill_core.compute.engine import money
from taxfill_core.compute.household import still_married, without_spouse
from taxfill_core.compute.models import FactDocument
from taxfill_core.compute.shared import ME, boxes, foreign_accounts, read_day, sale_day
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.compute.wash_sales import years
from taxfill_core.form_8949 import _term_from_dates, form_8949  # private: one count of "more than 1 year"
from taxfill_core.schedule_b import schedule_b
from taxfill_core.schedule_d import ScheduleDResult, schedule_d

__all__ = ["DOCUMENTS", "Sales", "carryover_note", "form_8960", "interest_and_dividends", "sales", "share_pay"]

DOCUMENTS = {
    "1099-INT": frozenset({"payer_name", "1", "2", "3", "4", "6", "8"}),
    "1099-DIV": frozenset({"payer_name", "1a", "1b", "2a", "3", "4", "5", "7", "12"}),
    # 1f, 2_ordinary, 3_collectibles, 3_qof, 7 and 13 each need a rule that is not here.
    "1099-B": frozenset({
        "applicable_8949_checkbox", "1a", "1b", "1c", "1d", "1e", "1g", "2_short_term", "2_long_term", "4", "5",
        "6_gross_proceeds", "6_net_proceeds", "12"}),
}
_REQUIRED = {"1099-INT": ("1",), "1099-DIV": ("1a",), "1099-B": ("1d",)}  # and box 1e, unless its shares came from an employer
_TERM_OF_BOX = {"A": "short", "B": "short", "D": "long", "E": "long"}  # printed on a Form 1099-B
# Code X is box B or E: "the holding period is unknown" to the broker (Instructions for Form 1099-B). The dates tell it.
_NOT_REPORTED = ("B", "E", "X")
_ROW_OF_BOX = {"A": "1b", "B": "2", "C": "3", "D": "8b", "E": "9", "F": "10"}
_CARRYOVER = ("capital_loss_carryover_short", "capital_loss_carryover_long")


def _check_documents(w: Work) -> None:
    for kind, names in _REQUIRED.items():
        for d in w.docs(kind):
            for name in names:
                if money(d, name) is None:
                    w.check.need_box(d, name)
            for name in DOCUMENTS[kind]:
                words = kind == "1099-B" and name in ("1a", "1b", "1c")
                if name[0].isdigit() and isinstance(d.boxes.get(name), str) and not words and (money(d, name) or 0) < 0:
                    w.refuse("negative_amount", document_id=d.id, box=name)
    for d in w.docs("1099-DIV"):
        if (qualified := money(d, "1b")) and qualified > (money(d, "1a") or 0):
            w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["1a", "1b"])


def interest_and_dividends(w: Work, since: date | None = None) -> None:
    """Form 1040 lines 2a to 3b, Schedule B when it is due, and Schedule 1 line 18. ``since``: foreign_interest.income."""
    _check_documents(w)
    w.abroad = abroad = foreign_interest.income(w, since)
    f = "f1040"
    interest, dividends = w.docs("1099-INT"), w.docs("1099-DIV")
    if interest and w.need("interest_adjustments"):
        w.refuse("interest_adjustments_not_covered")
    if dividends and w.need("dividend_adjustments"):
        w.refuse("dividend_adjustments_not_covered")
    # Box 3 lowers the cost of the shares and is income only past it (Pub 550).
    if any(money(d, "3") for d in dividends) and w.need("nondividend_over_basis"):
        w.refuse("nondividend_over_basis_not_covered")
    w.add(f, "2a", {**boxes(interest, "8"), **boxes(dividends, "12")})
    taxable = w.add(f, "2b", {**boxes(interest, "1", "3"), **abroad.amounts}, citations=abroad.citations)
    w.add(f, "3a", boxes(dividends, "1b"))
    ordinary = w.add(f, "3b", boxes(dividends, "1a"))
    w.add("sched_1", "18", boxes(interest, "2"))
    _schedule_b(w, interest, dividends, taxable, ordinary, abroad)


PAYERS = {"interest": 14, "dividend": 15}  # the rows of lines 1 and 5, the same in 2025 and 2026
MORE = "See attached statement"
_Row = tuple[str, dict[tuple[str, str], Decimal]]  # the payer, and the boxes with what it paid


def _as_printed(part: str, found: list[_Row]) -> list[_Row]:
    """"If you still need more space, attach separate statements using the same format as lines 1 and 5, but show your totals on
    Schedule B" (its instructions (2025), p. 1): the last row then has the sum of that page."""
    if len(found) <= PAYERS[part]:
        return found
    kept = PAYERS[part] - 1
    return [*found[:kept], (MORE, {key: a for _, mine in found[kept:] for key, a in mine.items()})]


def _schedule_b(w: Work, interest: list[FactDocument], dividends: list[FactDocument], taxable: int, ordinary: int,
                entries: foreign_interest.Abroad) -> None:
    abroad = foreign_accounts(w.check)
    form = "sched_b"

    def rows(documents: list[FactDocument], *names: str) -> list[_Row]:
        return [(d.payer.strip() or d.id, mine) for d in documents if any((mine := boxes([d], *names)).values())]

    banks = [(foreign_interest.payer(d), mine) for d, mine in entries.rows]
    parts = {"interest": _as_printed("interest", [*rows(interest, "1", "3"), *banks]), "dividend": _as_printed("dividend", rows(dividends, "1a"))}
    given = {part: [{"payer": name, "amount": str(sum(mine.values(), Decimal(0))), "source": next(iter(mine))[0]}
                    for name, mine in found] for part, found in parts.items()}
    try:
        done = schedule_b(w.year, w.status, interest=given["interest"], dividends=given["dividend"], foreign_trust=False,
                          foreign_accounts={"has_interest_or_signature_authority": False})
    except ValueError:
        if not any(p.code == "negative_amount" for p in w.check.problems):  # already said
            w.refuse("schedule_b_not_covered")
        return None
    if abroad is None and f"{ME}.foreign_accounts" in w.facts.unknown:
        foreign_interest.not_known(w)
    if not done.schedule_b_required and not abroad:
        return None
    for d in [*interest, *dividends]:
        if not d.payer.strip() and (taxable or ordinary):
            w.check.need_box(d, "payer_name")
    for part, found in parts.items():
        for i, (name, mine) in enumerate(found, 1):
            w.add(form, f"{part}_{i}.amount", mine, citations=entries.citations if entries.amounts.keys() & mine.keys() else ())
            if name == MORE:
                w.entries.setdefault(form, {})[f"{part}_{i}.payer"] = MORE
    # "Add the amounts on line 1": the rows as printed, each in whole dollars. Lines 2b and 3b then follow the schedule.
    s, f = w.s, "f1040"
    for name, part, target in (("2", "interest", "2b"), ("6", "dividend", "3b")):
        found = parts[part]
        listed = [n for i in range(1, len(found) + 1) if (n := f"{part}_{i}.amount") in s.forms.get(form, {})]
        if not listed:
            continue
        exact = sum((a for _, mine in found for a in mine.values()), Decimal(0))
        # With amounts from other currencies: "include cents when adding the amounts and round off only the total" (Instructions
        # for Form 1040 (2025), p. 23). The lines above can then seem to be off by a dollar.
        cents = name == "2" and bool(banks)
        s.put(form, name, calc.irs_round(exact) if cents else sum(s.amount(form, n) for n in listed), "calculation",
              "add_with_cents" if cents else "add", [line(form, n) for n in listed], [done.citation])
        if cents and (rows_sum := sum(s.amount(form, n) for n in listed)) != s.amount(form, name):
            w.note("schedule_b_added_with_cents", listed=rows_sum, total=s.amount(form, name))
        if name == "2":
            s.derive(form, "4")
        s.copy(f, target, form, "4" if name == "2" else "6")
    if s.amount(f, "3a") > s.amount(f, "3b"):  # by the rounding of the rows alone
        s.copy(f, "3a", f, "3b")
    for name in ("4", "6"):  # the calculator's own totals
        if not (name == "4" and banks) and name in done.independent and done.independent[name] != w.s.amount(form, name):
            raise ValueError(f"Schedule B line {name}: schedule_b and the lines here differ")
    if w.need("foreign_trust"):
        w.refuse("foreign_trust_not_covered")
    w.s.tick(form, "8.no")
    if abroad is not None:
        w.s.tick(form, "7a.yes" if abroad else "7a.no")
    if abroad:
        foreign_interest.accounts(w, entries)
    return None


# ── sales ────────────────────────────────────────────────────────────────────
class Sales:
    """Schedule D's result, or a plain capital gain distribution (``done`` is None)."""

    def __init__(self, done: ScheduleDResult | None, distributions: int, given: dict[str, Any] | None = None):
        self.done, self.given = done, given
        self.long = done.net_long_term if done else distributions
        self.short = done.net_short_term if done else 0

    @property
    def net_capital_gain(self) -> int:
        """Line 3 of the Qualified Dividends and Capital Gain Tax Worksheet."""
        return max(0, self.long + min(self.short, 0))


def sales(w: Work) -> Sales:
    """Form 1040 line 7a, with Form 8949 and Schedule D when they are due."""
    f, s = "f1040", w.s
    dividends = w.docs("1099-DIV")
    distributed = {k: a for k, a in boxes(dividends, "2a").items() if a}
    carried = {k: w.dollars(k) for k in _CARRYOVER}
    if w.ticked("capital_loss_carryover") or any(carried.values()):
        for question in _CARRYOVER:  # always both: last year can leave a loss of each term, on lines 6 and 14
            w.need(question)
        if not any(carried.values()) and all(w.says(q) is not None for q in _CARRYOVER):
            w.check.add("missing", "facts_contradict", questions=["other_items", *_CARRYOVER])
    sold = w.docs("1099-B")
    w.shares = employer_stock.work(w.check, sold)
    w.notes += w.shares.notes
    if not sold and not any(carried.values()):
        amount = w.add(f, "7a", distributed, citations=[w.cite("capital_gain_distributions")])
        if amount:
            s.tick(f, "7b.schedule_d_not_required")
        return Sales(None, amount)
    given = _transactions(w, sold)
    if given is None:
        return Sales(None, 0)
    given |= {
        "year": w.year, "filing_status": SEPARATE if without_spouse(w) else w.status, "qof_disposed": False, "form_4952_filed": False,
        "has_qualified_dividends": bool(s.amount(f, "3a")),
        "capital_gain_distributions": [{"amount": str(a), "source": d} for (d, _), a in distributed.items()] or None,
        "carryover": {"short_term": str(carried[_CARRYOVER[0]]), "long_term": str(carried[_CARRYOVER[1]]),
                      "source": "last year's worksheet"} if any(carried.values()) else None,
    }
    try:
        done = schedule_d(**given)
    except ValueError:
        w.refuse("sales_not_covered", documents=[d.id for d in sold])
        return Sales(None, 0)
    _schedule_d(w, done, distributed)
    _either_term(w, done)
    if given["filing_status"] != w.status:
        # "$3,000 ($1,500 if you are married and file a separate return)": Pub. 550 (2025), p. 101; IRC 1211(b)(1); 26 CFR
        # 1.1211-1(b)(7)(i), "a husband or a wife who files a separate return". The face of line 21 says "if married filing
        # separately", so the note has what its words would allow.
        printed = schedule_d(**{**given, "filing_status": w.status}).destinations["f1040.capital_gain"]
        if printed != done.destinations["f1040.capital_gain"]:
            w.note("capital_loss_limit_while_married", amount=-printed)
    return Sales(done, 0, given)


def _either_term(w: Work, done: ScheduleDResult) -> None:
    """Shares that took over a loss count the days of the sold ones too (IRC 1223(3)). Where these had one of an earlier year in them,
    the days before it are on no paper here, and the rows are short-term by the days that are known. The tax depends on the term only
    through the net long-term gain, as far as it is a part of the whole net gain (IRC 1(h), 1222(11))."""
    found = w.shares.either_term
    if not found:
        return
    long, net = Decimal(done.lines.get("15") or 0), Decimal(done.lines.get("16") or 0)
    lowest = long + sum(min(amount, Decimal(0)) for _, amount in found)
    highest = long + sum(max(amount, Decimal(0)) for _, amount in found)
    for id_ in dict.fromkeys(id_ for id_, _ in found):
        if max(Decimal(0), min(lowest, net)) != max(Decimal(0), min(highest, net)):
            w.refuse("days_of_an_earlier_year_not_covered", document_id=id_)
        else:
            w.note("days_of_an_earlier_year_missing", document_id=id_)


def share_pay(w: Work) -> None:
    """Pay in shares that no Form W-2 has: "you must report the ordinary income as wages on Schedule 1 (Form 1040), line 8k, for
    the year of the sale" (Pub. 525 (2025), p. 12)."""
    s, left = w.s, [sale for sale in w.shares.sales.values() if sale.off_w2]
    if not left:
        return
    s.put("sched_1", "8k", calc.irs_round(w.shares.off_w2), "calculation", "share_pay", w.shares.off_w2_inputs,
          employer_stock.CITATIONS[1:])
    for name in ("9", "10"):
        s.derive("sched_1", name)
    s.copy("f1040", "8", "sched_1", "10")


def _transactions(w: Work, sold: list[FactDocument]) -> dict[str, Any] | None:
    """Each Form 1099-B as one sale, on Schedule D's own lines or on Form 8949."""
    if sold and w.need("sales_adjustments"):
        w.refuse("sales_adjustments_not_covered")
    before = len(w.check.problems)
    shares = w.shares
    for d in sold:  # a cost that is empty is one only for shares whose cost is worked out from other papers
        if money(d, "1e") is None and d.id in shares.plain:
            w.check.need_box(d, "1e")
    rows: list[dict[str, Any]] = []
    totals: dict[str, list[FactDocument]] = {}
    waits = False
    different = {id_ for key, said in w.facts.answers.items() if said == "different" for id_ in key.partition(".")[0].split("+")}
    for d in sold:
        reported = _basis_reported(w, d)
        terms = [name for name in ("short", "long") if d.boxes.get(f"2_{name}_term")]
        if len(terms) == 2:
            w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["2_short_term", "2_long_term"])
        elif printed := _TERM_OF_BOX.get(_letter(d)):
            _check_term(w, d, printed, terms)
        day_sold = sale_day(w.check, d)
        # A broker's total of many sales: Schedule D lines 1a and 8a take one when the basis was reported and nothing is
        # adjusted (Instructions for Form 8949 (2025), Exception 1). It has no single date.
        sale = shares.sales.get(d.id)
        shown = money(d, "1e")
        # "If box 5 is checked, box 1e may be blank" (Form 1099-B): then nothing wrong was shown, and there is nothing to correct.
        wrong = sale is not None and shown is not None and abs(shown - sale.cost) >= Decimal("0.005")
        if reported and shown is None and sale is not None:
            w.check.need_box(d, "1e")
        many = sale is not None and sale.many and (wrong or not reported)
        nothing_to_adjust = not money(d, "1g") and not wrong and not (sale and sale.disallowed)
        if reported and len(terms) == 1 and nothing_to_adjust and (not d.boxes.get("1c") or day_sold == "VARIOUS"):
            totals.setdefault("1a" if terms == ["short"] else "8a", []).append(d)
            continue
        acquired = read_day(d.boxes.get("1b"))
        if many:  # "see attached statement": a row with a list behind it has no days, but it has a term
            if not terms:
                w.check.need_box(d, "2_long_term")
            acquired, day_sold = "VARIOUS", f"{w.year}-12-31"
        for name, day in () if many else (("1b", acquired), ("1c", day_sold)):
            if not d.boxes.get(name):
                w.check.need_box(d, name)
            elif sale is None and d.id not in shares.plain and str(d.boxes[name]).strip().upper() == "VARIOUS":
                waits = True  # a total of shares from an employer, with a problem of its own already
            elif day is None or name == "1c" and not day[0].isdigit():
                w.check.add("missing", "box_not_readable", document_id=d.id, box=name)
        if acquired == "VARIOUS" and not terms:
            w.check.need_box(d, "2_long_term")
        if not d.boxes.get("1a"):
            w.check.need_box(d, "1a")
        cost = sale.cost if sale is not None else shown or Decimal(0)
        wash = money(d, "1g") if sale is None else sale.disallowed if sale.wash else None
        codes = []
        # Code B: a basis the IRS did not get is corrected in column (e), "and enter -0- in column (g)"; one it did get stays
        # there and is adjusted in column (g) (Instructions for Form 8949 (2025), p. 8).
        if wrong:
            codes.append({"code": "B", "amount": str(shown - cost if reported else Decimal(0))})
        # The broker counted a wash sale and there was none: "enter -0- in column (g)" (Instructions for Form 8949), code W stays.
        if wash or wash is not None and sale is not None:
            codes.append({"code": "W", "amount": str(wash)})
        found = _term_from_dates(*map(date.fromisoformat, (acquired, day_sold))) if sale is not None and not many and all(
            day and day[0].isdigit() for day in (acquired, day_sold)) else None
        row = {
            "id": d.id, "source": d.id, "description": str(d.boxes.get("1a") or d.id), "date_acquired": acquired,
            "date_sold": day_sold, "proceeds": str(money(d, "1d")), "cost_basis": str(shown if wrong and reported else cost),
            "reported_on": "1099-B", "basis_reported_to_irs": bool(reported),
            "reported_term": terms[0] if terms else None, "term": None, "adjustments": codes,
            "allow_identical": d.id in different}
        if sale is not None and sale.rows:
            rows += _rows(row, sale, bool(reported))
            continue
        if sale is not None and sale.start is not None:
            row, found = {**row, **_tacked(sale.start)}, "long"
        if terms and found and found != terms[0]:  # the row goes to the right Part, with code T and nothing in column (g)
            codes.append({"code": "T", "amount": "0"})
            row["term"] = found
        elif terms and acquired == "VARIOUS" or sale is not None and sale.start is not None:
            row["term"] = found or terms[0]
        rows.append(row)
    if waits or len(w.check.problems) > before or any(money(d, b) is None for d in sold for b in ("1d",)):
        return None
    out: dict[str, Any] = {"form_8949_pages": None, "direct": {}}
    if rows:
        try:
            done = form_8949(w.year, rows)
        except ValueError as exc:  # its text names the sale; the person's own words stay here
            named = [r["source"] for r in rows if r["id"] in str(exc)]
            w.refuse("sales_not_covered", documents=list(dict.fromkeys(named or [r["source"] for r in rows])))
            return None
        _form_8949(w, done)
        out |= {k: v for k, v in done.schedule_d_input.items() if v}
        for row, entry in (out["direct"] or {}).items():
            totals.setdefault(row, []).extend(d for d in sold if d.id in entry["transaction_ids"])  # a divided sale has a code
    out["direct"] = {row: {
        "d": str(sum(boxes(group, "1d").values())), "e": str(sum(boxes(group, "1e").values())),
        "transaction_ids": [d.id for d in group]} for row, group in totals.items()} or None
    w.direct = totals
    return out


def _tacked(start: date) -> dict[str, str]:
    """"Your holding period for the new stock or securities includes the holding period of the stock or securities sold" (Pub. 550
    (2025), ch. 4, Wash Sales). Column (b) keeps the day the shares came."""
    return {"holding_period_start": start.isoformat(), "holding_period_basis": "a wash sale of shares of the same company"}


_PART = re.compile(r"(.+) part ([0-9]+)")


def _rows(row: dict[str, Any], sale: employer_stock.Sale, reported: bool) -> list[dict[str, Any]]:
    """The sale divided: each part with its share of the price and of the broker's cost, and with the codes that it needs."""
    out = []
    for n, part in enumerate(sale.rows, 1):
        codes = []
        # Also where the whole cost is the broker's: its part goes by the number of shares, and what a loss added does not.
        if part.printed is not None and any(abs(x) >= Decimal("0.005") for x in (sale.shown - sale.cost, part.printed - part.cost)):
            codes.append({"code": "B", "amount": str(part.printed - part.cost if reported else Decimal(0))})
        if part.disallowed or sale.wash and not sale.disallowed:
            codes.append({"code": "W", "amount": str(part.disallowed)})
        came, gone = date.fromisoformat(row["date_acquired"]), date.fromisoformat(row["date_sold"])
        term = "long" if gone > years(part.start, 1) else "short"
        if row["reported_term"] and term != row["reported_term"]:
            codes.append({"code": "T", "amount": "0"})
        out.append({**row, "id": f"{row['id']} part {n}", "description": employer_stock.some_shares(sale.document, part.shares),
                    "proceeds": str(part.proceeds), "cost_basis": str(part.printed if codes and codes[0]["code"] == "B" and reported else part.cost),
                    "term": term, "adjustments": codes, "exception_1": False,  # a part of a sale is no line of Schedule D's own
                    **(_tacked(part.start) if part.start < came else {})})
    return out


def _letter(d: FactDocument) -> str:
    return str(d.boxes.get("applicable_8949_checkbox") or "").strip().upper()


def _check_term(w: Work, d: FactDocument, printed: str, terms: list[str]) -> None:
    """The printed Form 8949 letter names a term too: A and B are on Part I, D and E on Part II."""
    if terms and terms != [printed]:
        w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["applicable_8949_checkbox", f"2_{terms[0]}_term"])
        return
    days = [read_day(d.boxes.get(name)) for name in ("1b", "1c")]
    if days[0] == "INHERITED":  # long-term by rule, whatever the broker printed (Instructions for Form 8949, column (b))
        return
    if all(day and day[0].isdigit() for day in days):
        found = _term_from_dates(*map(date.fromisoformat, days))
        if found is not None and found != printed:
            w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["applicable_8949_checkbox", "1b", "1c"])


def _basis_reported(w: Work, d: FactDocument) -> bool | None:
    """Box 12, box 5 and the printed Form 8949 letter say the same thing. At least one must be there."""
    letter = _letter(d)
    said = set()
    if "12" in d.boxes:
        said.add(bool(d.boxes["12"]))
    if letter in ("A", "D"):
        said.add(True)
    if letter in _NOT_REPORTED or d.boxes.get("5"):
        said.add(False)
    if letter and letter not in ("A", "D", *_NOT_REPORTED):
        w.check.add("missing", "box_not_readable", document_id=d.id, box="applicable_8949_checkbox")
    if len(said) == 2:
        w.check.add("missing", "facts_contradict", document_id=d.id, boxes=["12", "5", "applicable_8949_checkbox"])
        return None
    if not said:
        w.check.need_box(d, "12")
        return None
    return said.pop()


def _cell(w: Work, form: str, name: str, column: str, id_: str, value: Any, cited: Any) -> None:
    """One cell of a row: the amounts with their source, and as text the columns that no document has in these words."""
    part = _PART.fullmatch(id_)
    d = next(d for d in w.docs("1099-B") if d.id == (part[1] if part else id_))
    s, sale = w.s, w.shares.sales.get(d.id)
    words = w.entries.setdefault(form, {})
    if part and column == "a":
        words[name] = employer_stock.some_shares(d, sale.rows[int(part[2]) - 1].shares)
    if column == "a" and sale is not None and sale.many:
        words[name] = ", ".join(filter(None, (d.payer.strip(), "see attached statement")))
    elif column == "f" and sale is not None:
        words[name] = "".join(sorted({*str(value or ""), *("M" if sale.many else "")})) or None
    if not isinstance(value, int) or column not in "deg":
        return  # the other descriptions, the dates and the code of box 1g are in the document
    shown = [box(d.id, "1e")] if d.boxes.get("1e") else []
    if part and (column == "d" or column == "e" and value == calc.irs_round(sale.rows[int(part[2]) - 1].printed or 0) and shown):
        s.put(form, name, value, "calculation", "share_part", [box(d.id, "1a"), *([box(d.id, "1d")] if column == "d" else shown)], [cited])
        return
    if column == "d" or sale is None:
        s.put(form, name, value, "document", "sum_boxes", [box(d.id, {"d": "1d", "e": "1e", "g": "1g"}[column])], [cited])
        return
    if column == "e" and value == calc.irs_round(sale.shown or 0) and shown:
        s.put(form, name, value, "document", "sum_boxes", shown, [cited])
    elif column == "e":
        s.put(form, name, value, "calculation", "share_cost", [*(shown if sale.paid else []), *sale.inputs],
              [employer_stock.CITATIONS[0], cited])
    else:
        s.put(form, name, value, "calculation", "share_cost_adjustment",
              [*shown, *sale.inputs, *([box(d.id, "1g")] if d.boxes.get("1g") else [])], [employer_stock.CITATIONS[0], cited])


def _form_8949(w: Work, done: Any) -> None:
    s = w.s
    for copy in done.copies:
        form = copy.form_key
        rows = {part: next((p.transaction_ids for p in done.pages if p.form_key == form and p.part == part), [])
                for part in ("I", "II")}
        for name, value in copy.lines.items():
            if value is True:
                s.tick(form, name)
                continue
            found = re.fullmatch(r"(short|long)_term\.1\.row([0-9]+)\.([a-g])", name)
            if found:
                document = rows["I" if found[1] == "short" else "II"][int(found[2]) - 1]
                _cell(w, form, name, found[3], document, value, done.citation)
            elif s.derive(form, name) != value:
                raise ValueError(f"Form 8949 {name}: form_8949 and the printed arithmetic differ")
    for texts in (w.entries.get(copy.form_key) for copy in done.copies):
        for name in [n for n in texts or () if texts[n] is None]:
            del texts[name]
    w.pages = {}
    for page in done.pages:
        w.pages.setdefault(_ROW_OF_BOX[page.box], []).append((page.form_key, "short_term" if page.part == "I" else "long_term"))


def _schedule_d(w: Work, done: ScheduleDResult, distributed: dict[tuple[str, str], Decimal]) -> None:
    s, form = w.s, "sched_d"
    asked = {"6": _CARRYOVER[0], "14": _CARRYOVER[1]}
    for name, value in done.lines.items():
        row, _, column = name.partition(".")
        if value is True:
            s.tick(form, name)
        elif not isinstance(value, int) or isinstance(value, bool):
            continue
        elif row in ("1a", "8a") and column in ("d", "e"):
            s.put(form, name, value, "document", "sum_boxes", [box(d.id, f"1{column}") for d in w.direct[row]], [done.citation])
        elif column in ("d", "e", "g"):
            s.put(form, name, value, "calculation", "add",
                  [line(key, f"{part}.2.{column}") for key, part in w.pages[row]], [done.citation])
        elif name in asked:
            s.put(form, name, value, "answer", "entered", [answer(f"taxpayer.{asked[name]}")], [done.citation])
        elif name == "13":
            s.put(form, name, value, "document", "sum_boxes", [box(*key) for key in distributed], [done.citation])
        elif name == "21":
            s.put(form, name, value, "law", "capital_loss_limit", [line(form, "16")], [done.citation])
        elif s.derive(form, name) != value:
            raise ValueError(f"Schedule D line {name}: schedule_d and the printed arithmetic differ")
        elif not s.forms[form][name].source.inputs:  # nothing of that term was sold
            del s.forms[form][name]
    if "21" not in s.forms[form]:  # only a loss is limited
        s.blank(form, ["21"], [line(form, "16")])
    amount = done.destinations["f1040.capital_gain"]
    source = "21" if amount < 0 else "16"
    if amount or done.lines.get("16") == 0:
        s.put("f1040", "7a", amount, "calculation", "capital_loss_limit" if amount < 0 else "copy", [line(form, source)],
              [done.citation])


def carryover_note(w: Work, found: Sales) -> None:
    """What is left of a loss for next year: the Capital Loss Carryover Worksheet, once the deductions are known."""
    if found.done is None or found.done.net_capital >= 0:
        return
    f = "f1040"
    before = w.s.amount(f, "11b") - w.s.amount(f, "7a") - w.s.amount(f, "14")
    left = schedule_d(**{**found.given, "taxable_income_before_capital_loss": before}).carryover_to_next_year
    if left is not None and (left.short_term or left.long_term):
        w.note("capital_loss_left_for_next_year", short_term=left.short_term, long_term=left.long_term)


# ── Form 8960 ────────────────────────────────────────────────────────────────
def form_8960(s: Sheet, status: str, year: int, couple: Work | None = None) -> int:
    """Net investment income tax, on Schedule 2. Taxable interest, dividends and line 7a are all of the investment
    income these documents hold. "Attach Form 8960 to your return if your modified adjusted gross income (MAGI) is greater
    than the applicable threshold amount" (Instructions for Form 8960 (2025), p. 1, Who Must File): also when no tax comes
    of it, because there is no such income. The line of Schedule 2 stays blank then. ``couple``: the return of somebody who
    can be married, whose threshold rests on the spouse too."""
    form, f = "f8960", "f1040"
    rests = [line(f, name) for name in ("2b", "3b", "7a")]
    income = sum(s.amount(f, ref.line) for ref in rests)
    done = calc.niit(income, s.amount(f, "11a"), status, year)
    if couple is not None and status != SEPARATE and without_spouse(couple):
        # "In the case of a United States citizen or resident who is married to a nonresident alien individual, the spouses will be
        # treated as married filing separately for purposes of section 1411": 26 CFR 1.1411-2(a)(2)(iii)(A), and so the
        # instructions (2025), pp. 2 and 23. Who lived apart with an own child is no "married taxpayer (as defined in section
        # 7703)", IRC 1411(b)(2), but neither text says that of them, so the note has the other limit.
        lower = calc.niit(income, s.amount(f, "11a"), SEPARATE, year)
        more = lower.niit - done.niit
        if lower.magi_excess and still_married(couple):  # above this limit the form goes along, tax or none
            done = lower
            if more:
                couple.note("investment_tax_limit_while_married", amount=more)
            else:  # line 14 is not what the instructions list for the status, so it is explained all the same
                couple.note("investment_tax_limit_while_married_same_tax")
        elif more and couple.says("resident_all_year", "spouse") is False:
            couple.note("investment_tax_limit_after_living_apart", amount=more)
    if not done.niit:
        s.blank("sched_2", ["net_investment"], [*rests, line(f, "11a")])
    if not done.magi_excess:
        s.blank(form, ["*"], [*rests, line(f, "11a")])
        return 0
    return _fill_8960(s, done)


def _fill_8960(s: Sheet, done: calc.NiitResult) -> int:
    """Form 8960 with the figures of Form 1040."""
    form, f = "f8960", "f1040"
    for name, source in (("1", "2b"), ("2", "3b"), ("5a", "7a")):
        if s.amount(f, source):
            s.copy(form, name, f, source)
        else:
            s.blank(form, [name], [line(f, source)])
    s.copy(form, "13", f, "11a")
    return _finish_8960(s, done)


def _finish_8960(s: Sheet, done: calc.NiitResult) -> int:
    form = "f8960"
    if s.amount(form, "5a"):
        s.derive(form, "5d")
    if any(s.amount(form, name) for name in ("1", "2", "5a")):
        s.derive(form, "8")
    else:
        s.put(form, "8", 0, "calculation", "not_due", [line("f1040", "9")])  # none in the total income
    s.derive(form, "12")
    s.put(form, "14", int(done.threshold), "law", "fixed_amount", (), [done.citation])
    s.derive(form, "15")
    s.derive(form, "16")
    s.put(form, "17", done.niit, "law", "net_investment_income_tax", [line(form, "16")], [done.citation])
    return s.copy("sched_2", "net_investment", form, "17") if done.niit else 0


# ── two who chose to be residents ────────────────────────────────────────────
def each_alone(w: Work) -> int:
    """The same tax on a return by the choice of IRC 6013(g) or (h), which does not reach it: without a second election, made on
    Form 8960, "you'll be treated under the default method as married filing separately" (Instructions for Form 8960 (2025), pp. 2-3).
    Each has their own income and $125,000. A nonresident is not under this tax (IRC 1411(e)(1)); who was a resident for a part of
    the year is for that part alone. No text says how an account of both is split: half each is the reading here."""
    s, f, choice = w.s, "f1040", w.facts.by_choice
    rests = [line(f, name) for name in ("2b", "3b", "7a", "11a")]
    total = sum(s.amount(f, ref.line) for ref in rests[:3])
    sold = w.joint and bool(w.docs("1099-B") or any(w.dollars(q) for q in _CARRYOVER))
    alone: dict[str, tuple[dict[str, int], calc.NiitResult]] = {}
    for p in w.people:
        if p in joint_choice.only_by_choice(choice):
            continue
        own = _own_income(w, p)
        if sold:  # whose gain it was is not worked out: all of it counts for each, to see whether anything hangs on it
            own["5a"] = max(0, s.amount(f, "7a"))
        alone[p] = own, calc.niit(own["1"] + own["2"] + own["5a"], own["13"], SEPARATE, w.year)
    due = [p for p, (_, done) in alone.items() if done.niit]
    together = calc.niit(total, s.amount(f, "11a"), w.status, w.year) if w.joint else None
    if not w.joint and choice.in_force and choice.own["taxpayer"].status != "resident":
        own = _own_income(w, "taxpayer")
        if calc.niit(own["1"] + own["2"] + own["5a"], own["13"], SEPARATE, w.year).niit and w.need(joint_choice.TOGETHER_BEFORE):
            # With the second election nobody is a nonresident for this tax. Its effect is written for a joint return alone.
            w.refuse("investment_tax_apart_not_covered")
            return 0
    if together is not None and sum(done.niit for _, done in alone.values()) != together.niit:
        elected = _second_election(w, bool(due))
        if elected:
            w.note("investment_tax_election_goes_on" if choice.section == "g" else "investment_tax_election_made")
            tax = _fill_8960(s, together)
            s.tick("f8960", f"elections.section_6013{choice.section}")
            return tax
        if elected is None:
            return 0
    if due and (len(due) > 1 or sold or choice.own[due[0]].status != "resident" or w.joint and s.amount(f, "10")):
        w.refuse("investment_tax_of_each_not_covered", people=due)
        return 0
    over = [p for p, (_, done) in alone.items() if done.magi_excess]
    if not due:
        s.blank("sched_2", ["net_investment"], rests)
    if len(over) != 1 or sold or choice.own[over[0]].status != "resident":
        s.blank("f8960", ["*"], rests)
        if over:  # "Attach Form 8960 to your return if your [MAGI] is greater than the applicable threshold amount", tax or none
            w.note("investment_tax_form_of_each", people=over)
        return 0
    own, done = alone[over[0]]
    if not w.joint:
        return _fill_8960(s, done)
    for name in ("1", "2", "5a"):
        if own[name]:
            s.put("f8960", name, own[name], "document", "own_share", _own_boxes(w, over[0], name))
        else:
            s.blank("f8960", [name], [rests[("1", "2", "5a").index(name)]])
    s.put("f8960", "13", own["13"], "document", "own_share", [ref for name in ("1a", "1", "2", "5a") for ref in _own_boxes(w, over[0], name)])
    w.note("investment_tax_each_alone", person=over[0])
    return _finish_8960(s, done)


def _second_election(w: Work, due: bool) -> bool | None:
    """Whether the couple is taken together for this tax. None: something is still asked. ``due``: one of them owes it alone.

    With (g) it is made "for the first taxable year ... in which the United States taxpayer is subject to tax under section 1411 ...
    without regard to the effect of the section 6013(g) election", and then goes on: 26 CFR 1.1411-2(a)(2)(iii)(B)(2). Made for another
    year it has "no effect" ((B)(3)). So where nobody owes the tax alone, only one of an earlier year can hold, and where the
    resident owed it before, none can be made now."""
    choice = w.facts.by_choice
    if choice.in_force and (before := w.need(joint_choice.TOGETHER_BEFORE)) is not False:
        return before
    if choice.section == "g":
        if not due:
            return False
        if (owed := w.need(joint_choice.OWED_BEFORE)) is None:
            return None
        if owed:
            w.note("investment_tax_election_too_late")
            return False
    return w.need(joint_choice.TOGETHER)


# By line of Form 8960, and Form 1040 line 1a: where one spouse's own income stands.
_OWN = {"1a": ("W-2", ("1",)), "1": ("1099-INT", ("1", "3")), "2": ("1099-DIV", ("1a",)), "5a": ("1099-DIV", ("2a",))}


def _own_documents(w: Work, person: str, name: str) -> dict[tuple[str, str], Decimal]:
    kind, names = _OWN[name]
    out = boxes(w.docs(kind, person), *names)
    out |= {key: amount / 2 for key, amount in boxes(w.docs(kind, "joint"), *names).items()}
    if name == "1" and w.abroad is not None:  # Form 8960 line 1 takes line 2b, and that has the interest from abroad
        owners = {d.id: d.owner for d in w.abroad.papers}
        out |= {key: amount / (2 if owners[key[0]] == "joint" else 1) for key, amount in w.abroad.amounts.items()
                if owners[key[0]] in (person, "joint")}
    return out


def _own_boxes(w: Work, person: str, name: str) -> list[Any]:
    paid = [answer(f"{person}.foreign_pay")] if name == "1a" and w.dollars("foreign_pay", person) else []
    return [box(*key) for key in _own_documents(w, person, name)] + paid


def _own_income(w: Work, person: str) -> dict[str, int]:
    """One spouse's lines of Form 8960. On line 13 no deduction from income is taken off, because nobody has said whose it is."""
    s, f = w.s, "f1040"
    if not w.joint:
        return {"1": s.amount(f, "2b"), "2": s.amount(f, "3b"), "5a": s.amount(f, "7a"), "13": s.amount(f, "11a")}
    exact = {name: sum(_own_documents(w, person, name).values(), Decimal(0)) for name in _OWN}
    exact["1a"] += w.dollars("foreign_pay", person)
    out = {name: calc.irs_round(amount) for name, amount in exact.items()}
    return {**out, "13": calc.irs_round(sum(exact.values(), Decimal(0))) - (w.exempt if person == "taxpayer" else 0)}
