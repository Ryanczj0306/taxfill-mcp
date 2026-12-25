"""Forms W-2 on a return: what each box does, shared by the scopes with wages.

Read 2026-12-22 in the Instructions for Form 1040 (2025), pp. 23-25 (lines 1a to 1h), pp. 113 and 117 (Schedule 2 lines
11 and 13, Schedule 3 line 11), and in the Instructions for Employee on the back of the 2025 Form W-2 (box 12). For 2026:
the draft Instructions for Form 1040, pp. 26-28 and 115-120, and the General Instructions for Forms W-2 and W-3 (2026),
pp. 22-24 (codes TA, TP and TT, box 14b)."""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from taxfill_core.compute.engine import Check, block, law, money
from taxfill_core.compute.models import FactDocument
from taxfill_core.w2_codes import codes_for, parse_box12

__all__ = [
    "BOXES", "DEFERRALS", "OVERTIME", "UNCOLLECTED", "UNCOLLECTED_MEDICARE", "box12", "box12_amounts", "box14_labels",
    "box14_state_taxes", "by_employer", "check_w2s", "deferral_limit", "medicare_rows", "same_name",
]

# The boxes with a rule here or without an effect on the federal return (13_retirement matters to an IRA deduction,
# 13_sick_pay to nobody's return, 16, 18 and 20 to a state's). A filled box outside the list refuses: 7 (tips), 8 (line
# 1c), 10 (Form 2441), 11 (Schedule 1 line 8t), 13_statutory (Schedule C), 14b (the occupation of the tips in code TP).
_BOX12 = ("12a", "12b", "12c", "12d", "12e")  # four rows on the paper; a pay stub can fill five (paystubs.py)
BOXES = frozenset({
    "employer_name", "employee_name", "1", "2", "3", "4", "5", "6", *_BOX12, "13_retirement", "13_sick_pay", "14a", "15_state",
    "16", "17", "18", "19", "20",
})
# On Schedule 2 ("uncollected" in lines.py). B and N are also withholding on Form 8959 line 19.
UNCOLLECTED = frozenset({"A", "B", "M", "N"})
UNCOLLECTED_MEDICARE = frozenset({"B", "N"})
_ONE_LIMIT = frozenset({"D", "E", "F", "AA", "BB"})  # IRC 402(g), one limit for all plans together
_GOVERNMENT = frozenset({"G", "EE"})                  # IRC 457(b), its own limit of the same amount
DEFERRALS = _ONE_LIMIT | _GOVERNMENT
# Already in box 1 or never taxed, with nothing to enter: C group-term life insurance, J sick pay, L expense
# reimbursement, P moving costs, V stock options, Y 409A deferrals, DD health coverage, FF small-employer health
# arrangement, GG and HH 83(i) stock. H, K, Q, R, T, W, Z and II each belong on a form or line not worked here, and S
# (SIMPLE plans) has a lower limit ("$16,500 if you have only SIMPLE plans", p. 24) that knowledge/ does not carry.
_NO_ENTRY = frozenset({"C", "J", "L", "P", "V", "Y", "DD", "FF", "GG", "HH"})
_TRUMP_ACCOUNT = "TA"  # what the employer paid into one: not income up to a limit

# Box 14 has no fixed labels. State programs count as state income tax if the person itemizes (Instructions for Schedule
# A (2025), line 5a). Any other label could be a deduction (overtime, tips) or another tax (railroad), so it refuses.
_STATE_PROGRAMS = frozenset({
    "SDI", "CASDI", "VPDI", "CAVPDI", "VDI", "NYSDI", "NJSDI", "TDI", "RITDI", "RISDI", "NJTDI", "DI", "NJDI", "FLI", "NJFLI",
    "PFL", "NYPFL", "CAPFL", "PFML", "MAPFML", "WAPFML", "CTPFML", "CTPL", "PML", "WAPML", "WAPFL", "SUI", "NJSUI", "WF",
    "SWF", "WFSWF", "NJWFSWF", "UIWFSWF", "UIHCWD", "NJUIHCWD", "LST",
})
_NO_EFFECT = frozenset({
    "RSU", "RSUS", "UNION", "UNIONDUES", "DUES", "S125", "SEC125", "SECTION125", "CAFE125", "CAF125", "125", "MEDICAL",
    "DENTAL", "VISION", "HEALTH", "414H", "IRC414H", "NY414H", "GTL", "PARKING", "TRANSIT", "COMMUTER",
})
# "Some employers may choose to provide for the amount of qualified overtime compensation using Form W-2, box 14", named
# "overtime premium" or "FLSA Overtime Premium" (Instructions for Form 1040 (2025), Schedule 1-A, p. 106). Only a scope
# that asks for the amount takes the label: it can also stand for the whole pay of those hours.
OVERTIME = frozenset({
    "OVERTIME", "OVERTIMEPREMIUM", "FLSAOVERTIME", "FLSAOVERTIMEPREMIUM", "FLSAOT", "OTPREMIUM", "QUALIFIEDOVERTIME",
    "QUALIFIEDOT", "QUALIFIEDOVERTIMECOMPENSATION",
})
_BOX14 = re.compile(r"(.+?)[\s:=$\-]+([0-9][0-9,]*(?:\.[0-9]{1,2})?)")


def box12(document: FactDocument) -> list[tuple[str, str, Decimal | None]]:
    """(box, code, amount) of every box 12 row that can be read."""
    out = []
    for name in _BOX12:
        read = parse_box12(document.boxes.get(name) or None)
        if read is not None:
            out.append((name, read[0], Decimal(read[1]) if read[1] else None))
    return out


def box12_amounts(documents: list[FactDocument], codes: frozenset[str]) -> dict[tuple[str, str], Decimal]:
    """{(document id, box): amount} of the rows with one of the codes, as ``shared.boxes`` gives the other boxes."""
    return {(d.id, name): amount for d in documents for name, code, amount in box12(d) if code in codes and amount}


def _box14(document: FactDocument) -> list[tuple[str, Decimal]] | None:
    """(label, amount) rows, or None when the box cannot be read. Rows are separated by ; or a line break, or by a comma
    before a letter."""
    raw = document.boxes.get("14a")
    rows = [r.strip() for r in re.split(r"[;\n]|,(?=\s*[A-Za-z])", raw) if r.strip()] if isinstance(raw, str) else []
    out = []
    for row in rows:
        found = _BOX14.fullmatch(row)
        if found is None:
            return None
        out.append((re.sub(r"[^0-9A-Z]", "", found[1].upper()), Decimal(found[2].replace(",", ""))))
    return out


def box14_labels(document: FactDocument) -> set[str]:
    return {label for label, _ in _box14(document) or ()}


def box14_state_taxes(documents: list[FactDocument]) -> Decimal:
    return sum((a for d in documents for label, a in _box14(d) or () if label in _STATE_PROGRAMS), Decimal(0))


def same_name(payer: str) -> str:
    """One employer's name as a key: case, spaces and punctuation do not make another employer."""
    return re.sub(r"[^0-9a-z]", "", payer.casefold())


def by_employer(documents: list[FactDocument]) -> dict[str, list[FactDocument]]:
    out: dict[str, list[FactDocument]] = {}
    for document in documents:
        out.setdefault(same_name(document.payer) or document.id, []).append(document)
    return out


def medicare_rows(documents: list[FactDocument]) -> list[dict[str, str]]:
    """``w2s`` for :func:`taxfill_core.form_8959.form_8959`."""
    return [{
        "box5": str(money(d, "5") or 0), "box6": str(money(d, "6") or 0),
        "uncollected_medicare": str(sum(box12_amounts([d], UNCOLLECTED_MEDICARE).values(), Decimal(0))),
    } for d in documents]


def check_w2s(
    check: Check, documents: list[FactDocument], born: date | None, also: frozenset[str] = frozenset(),
    codes: frozenset[str] = frozenset(),
) -> None:
    """One person's Forms W-2. ``also``: box 14 labels the scope has a rule for, and ``codes``: codes of box 12. Adds a
    problem for each figure this module has no rule for, and for each empty box that could change a line."""
    known = (_NO_ENTRY | UNCOLLECTED | DEFERRALS | {_TRUMP_ACCOUNT} | codes) & codes_for(check.facts.year).keys()
    totals: dict[str, Decimal] = {}
    for d in documents:
        for name in ("1", "2"):
            if money(d, name) is None:
                check.need_box(d, name)
        for name in ("1", "2", "3", "4", "5", "6", "16", "17", "18", "19"):
            if (money(d, name) or 0) < 0:
                check.refuse("negative_amount", document_id=d.id, box=name)
        for name in _BOX12:
            raw = d.boxes.get(name)
            if raw and parse_box12(raw) is None:
                check.add("missing", "box_not_readable", document_id=d.id, box=name)
        for name, code, amount in box12(d):
            if code not in known:
                check.refuse("w2_code_not_covered", document_id=d.id, box=name, w2_code=code)
            elif amount is not None:
                totals[code] = totals.get(code, Decimal(0)) + amount
            elif code not in _NO_ENTRY:
                check.need_box(d, name)
        if d.boxes.get("14b") and "TP" not in known:
            check.refuse("box_not_covered", document_id=d.id, document_kind=d.kind, box="14b")
        rows = _box14(d)
        if rows is None:
            check.add("missing", "box_not_readable", document_id=d.id, box="14a")
        elif any(label not in _STATE_PROGRAMS | _NO_EFFECT | also for label, _ in rows):
            check.refuse("box_14_not_covered", document_id=d.id, box="14a")
    _check_deferrals(check, totals, born)
    paid_in = totals.get(_TRUMP_ACCOUNT)
    if paid_in and paid_in > block(check.facts.year, "trump_account_contributions")["limit"]:
        check.refuse("trump_account_contributions_over_limit")  # what is over it is income on line 1h
    _check_social_security(check, documents)
    _check_medicare(check, documents)


def deferral_limit(year: int, born: date | None) -> int:
    """What a person can defer into retirement plans in the year, with the catch-up of their age: IRC 402(g) and 414(v)."""
    rule = law(year).contribution_limits.elective_deferral_402g
    age = year - born.year if born is not None else 0
    return rule.limit + (rule.catch_up_60_63 if 60 <= age <= 63 else rule.catch_up_50 if age >= 50 else 0)


def _check_deferrals(check: Check, totals: Mapping[str, Decimal], born: date | None) -> None:
    """Line 1h: "If the total amount you ... deferred for 2025 under all plans was more than $23,500 (excluding catch-up
    contributions ...), include the excess on line 1h". The excess itself is not worked here."""
    limit = deferral_limit(check.facts.year, born)
    if any(sum(a for c, a in totals.items() if c in plans) > limit for plans in (_ONE_LIMIT, _GOVERNMENT)):
        check.refuse("excess_deferral_possible")


def _check_social_security(check: Check, documents: list[FactDocument]) -> None:
    """The credit for too much Social Security tax needs every box 4, but only where it could be due."""
    rule = law(check.facts.year).tax.employee_social_security
    if len(documents) < 2:
        return
    wages = sum((money(d, "3") or money(d, "1") or Decimal(0) for d in documents), Decimal(0))
    for d in documents:
        if money(d, "4") is None and (money(d, "3") or wages > rule.ss_wage_base):
            check.need_box(d, "4")
    if sum((money(d, "4") or 0 for d in documents), Decimal(0)) > rule.max_withholding:
        for d in documents:
            if not same_name(d.payer):  # one employer or two decides whether there is a credit
                check.need_box(d, "employer_name")


def _check_medicare(check: Check, documents: list[FactDocument]) -> None:
    """Form 8959 needs boxes 5 and 6 once the wages come near its lowest threshold for the filing status. It counts all
    Medicare tax over 1.45% of the wages in box 5 as withheld too much, so any of that tax needs its wages."""
    rule = law(check.facts.year).tax.additional_medicare_tax
    status = check.facts.filing_status
    # On a joint return this is one spouse of two, so half the threshold is already near.
    near = rule.thresholds[status] / (2 if status == "married_filing_jointly" else 1)
    wages = [max(money(d, "5") or Decimal(0), (money(d, "1") or Decimal(0)) + sum(
        (a or 0 for _, c, a in box12(d) if c in DEFERRALS), Decimal(0))) for d in documents]
    for d in documents:
        if money(d, "5") is None and (money(d, "6") or box12_amounts([d], UNCOLLECTED_MEDICARE) or sum(wages) > near):
            check.need_box(d, "5")
        if money(d, "6") is None and sum(wages) > near:
            check.need_box(d, "6")
