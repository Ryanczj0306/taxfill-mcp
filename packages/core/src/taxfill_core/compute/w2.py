"""Forms W-2 on a return: what each box does, shared by the scopes with wages.

Read 2026-12-22 in the Instructions for Form 1040 (2025), pp. 23-25 (lines 1a to 1h), pp. 113 and 117 (Schedule 2 lines
11 and 13, Schedule 3 line 11), and in the Instructions for Employee on the back of the 2025 Form W-2 (box 12)."""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from taxfill_core.compute.engine import Check, law, money
from taxfill_core.compute.models import FactDocument
from taxfill_core.w2_codes import parse_box12

__all__ = [
    "BOXES", "DEFERRALS", "FLAT", "FUND", "OVERTIME", "PLAN", "UNCLEAR", "UNCOLLECTED", "WA_CARES", "box12", "box14_labels",
    "by_employer", "check_w2s", "medicare_rows", "same_name", "state_rows",
]

# The boxes with a rule here or without an effect on the federal return (13_retirement matters to an IRA deduction,
# 13_sick_pay to nobody's return, 16, 18 and 20 to a state's). A filled box outside the list refuses: 7 (tips), 8 (line
# 1c), 10 (Form 2441), 11 (Schedule 1 line 8t), 13_statutory (Schedule C), 14b.
BOXES = frozenset({
    "employer_name", "employee_name", "1", "2", "3", "4", "5", "6", "12a", "12b", "12c", "12d", "13_retirement",
    "13_sick_pay", "14a", "15_state", "16", "17", "18", "19", "20",
})
_BOX12 = ("12a", "12b", "12c", "12d")
# Schedule 2 line 13. B and N are also withholding on Form 8959 line 19.
UNCOLLECTED = frozenset({"A", "B", "M", "N"})
_MEDICARE_UNCOLLECTED = frozenset({"B", "N"})
_ONE_LIMIT = frozenset({"D", "E", "F", "AA", "BB"})  # IRC 402(g), one limit for all plans together
_GOVERNMENT = frozenset({"G", "EE"})                  # IRC 457(b), its own limit of the same amount
DEFERRALS = _ONE_LIMIT | _GOVERNMENT
# Already in box 1 or never taxed, with nothing to enter: C group-term life insurance, J sick pay, L expense
# reimbursement, P moving costs, V stock options, Y 409A deferrals, DD health coverage, FF small-employer health
# arrangement, GG and HH 83(i) stock. H, K, Q, R, T, W, Z and II each belong on a form or line not worked here, and S
# (SIMPLE plans) has a lower limit ("$16,500 if you have only SIMPLE plans", p. 24) that knowledge/ does not carry.
_NO_ENTRY = frozenset({"C", "J", "L", "P", "V", "Y", "DD", "FF", "GG", "HH"})

# Box 14 has no fixed labels. What stands there for a state or a town is one of these; any other label could be a deduction
# (overtime, tips) or another tax (railroad), so it refuses.
# FUND: state income tax if the person itemizes. "Mandatory contributions" to the funds that the Instructions for Schedule A
# (2025), line 5a, and Pub. 17 (2025), p. 97, name, and those a state's law on paid family and medical leave takes from the pay
# (Rev. Rul. 2025-4, holding 1).
# PLAN: none. "Employee contributions to private or voluntary disability plans aren't deductible" (Pub. 17, same page).
# FLAT: none. A fixed amount for having a job in a place could only be a miscellaneous deduction, and "you can't claim them as a
# deduction for taxes elsewhere on your return" (Pub. 529 (2017), p. 5, Occupational Taxes); that kind ended with 2017.
# WA_CARES: Washington's insurance for long-term care. No text of the IRS says what it is, so it is left out and said.
# UNCLEAR: the label needs the state, or box 19 its name. Counted, as the most it can be, until shared.check_box14_state has
# settled it.
FUND, PLAN, FLAT, WA_CARES, UNCLEAR = "fund", "voluntary_plan", "flat_local_tax", "wa_cares", "unclear"


def _in(funds: str, plans: str = "") -> dict[str, str]:
    return {**dict.fromkeys(funds.split(), FUND), **dict.fromkeys(plans.split(), PLAN)}


# By the state in front of the name, or in box 15 ("*": the same with any other state). Hawaii has no fund ("does not assess a
# disability tax (SDI)", its labor department): the employer buys the insurance. New York's comes from insurers too, but there
# the IRS names the fund, and "state family leave programs" in general. New Hampshire's leave insurance is voluntary (RSA
# 21-I:100). WF and SWF (New Jersey) and STT (Oregon's statewide transit tax) stand in no list of the IRS. They pass its test for
# an income tax, a compulsory percentage of the wages (Rev. Rul. 2025-4, p. 10).
_PROGRAMS = {
    **dict.fromkeys(("SDI", "DI", "TDI"), _in("CA NJ NY RI", "HI")), "DBL": _in("NY"),
    **dict.fromkeys(("PFL", "PFML", "PFMLI", "PML"), _in("CA CO CT DE MA ME MN NJ NY OR RI WA", "NH")),
    **dict.fromkeys(("SUI", "UI", "UC"), _in("AK CA NJ PA")), **dict.fromkeys(("WF", "SWF"), _in("NJ")),
    **dict.fromkeys(("FLI", "FAMLI"), _in("*", "NH")), **dict.fromkeys(("UIWFSWF", "WFSWF", "UIHCWD", "STT"), _in("*")),
}
_STATES = sorted({state for where in _PROGRAMS.values() for state in where} - {"*"})
_PROGRAM = re.compile(rf"({'|'.join(_STATES)}|NYS)?({'|'.join(_PROGRAMS)})")
_ONE_MEANING = {
    **dict.fromkeys(("CTPL", "DEPL", "MNPL", "ORPL"), FUND),  # "PL" alone can be pay for a leave
    **dict.fromkeys(("VPDI", "CAVPDI", "VDI", "CAVDI"), PLAN), **dict.fromkeys(("PALST", "HEADTAX"), FLAT),
    **dict.fromkeys(("WACARES", "WACARESFUND", "WACARESLTC", "WALTC", "WALTSS", "LTSS"), WA_CARES),
}
# A word of the name, and the states where it stands for such a tax ("": in any). OPT is also stock options.
_FLAT_WORDS = {"LST": "", "EMST": "", "OPT": "CO PA", "CSF": "WV"}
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
# "DI P.P. # XXXXXXXXXX": the number of a private plan and no amount, "to be entered only by employers who have an approved
# contributory Private Disability Plan" (New Jersey Division of Taxation, M-6025). What New Jersey's row "DI" has goes to that
# plan, whatever the row is called.
_PLAN_NUMBER = re.compile(r"(?:NJ\W*)?T?(DI|FLI)\W*P\W*P\W*(?:NO\b\W*)?[\w\-/]*", re.IGNORECASE)
_PRIVATE = {"DI": ("DI", "SDI", "TDI"), "FLI": ("FLI",)}


def box12(document: FactDocument) -> list[tuple[str, str, Decimal | None]]:
    """(box, code, amount) of every box 12 row that can be read."""
    out = []
    for name in _BOX12:
        read = parse_box12(document.boxes.get(name) or None)
        if read is not None:
            out.append((name, read[0], Decimal(read[1]) if read[1] else None))
    return out


def _label(name: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", name.upper())


def _state(document: FactDocument) -> str:
    return str(document.boxes.get("15_state") or "")


def _kind(name: str, state: str) -> str | None:
    """What a label of box 14, or the name of a place in box 20, stands for in this state. None: nothing of a state's."""
    words = {state, *re.findall(r"[A-Z]+", name.upper())}
    if any(not where or words & set(where.split()) for word, where in _FLAT_WORDS.items() if word in words):
        return FLAT
    label = _label(name)
    if found := _PROGRAM.fullmatch(label):
        where = _PROGRAMS[found[2]]
        return where.get(found[1][:2], where.get("*")) if found[1] else where.get(state, where.get("*", UNCLEAR))
    return _ONE_MEANING.get(label)


def _box14(document: FactDocument) -> list[tuple[str, str | None, Decimal]] | None:
    """(label, kind, amount) rows, or None when the box cannot be read. Rows are separated by ; or a line break, by a comma
    before a letter, or by a space after cents."""
    raw = document.boxes.get("14a")
    split = r"[;\n]|,(?=\s*[A-Za-z])|(?<=\.[0-9]{2})\s+(?=[A-Za-z])"
    rows = [r.strip() for r in re.split(split, raw) if r.strip()] if isinstance(raw, str) else []
    numbers = {row: _PRIVATE[found[1].upper()] for row in rows if (found := _PLAN_NUMBER.fullmatch(row))}
    out = []
    for row in rows:
        if row in numbers:
            continue
        found = _BOX14.fullmatch(row)
        if found is None:
            return None
        label = _label(found[1])
        private = any(label.removeprefix("NJ") in names for names in numbers.values())
        out.append((label, PLAN if private else _kind(found[1], _state(document)), Decimal(found[2].replace(",", ""))))
    return out


def box14_labels(document: FactDocument) -> set[str]:
    return {label for label, _, _ in _box14(document) or ()}


def state_rows(document: FactDocument) -> list[tuple[str, str, Decimal]]:
    """(box, kind, amount) of all that the form shows for a state or a town. Box 19 goes by the name in box 20. In two states it
    can only be a fixed amount. Colorado: "No new ... local district income tax shall be imposed" (its constitution, article X,
    20(8)(a)). West Virginia: its Tax Division lists sales and business taxes and fees of the cities (TSD-100), no income tax;
    Morgantown takes $3 a week. In California only the name can say it: for 2025 the state wants "CASDI or SDI withheld" there
    unless a local tax fills the box, and "VPDI" from an employer with its own plan (EDD, DE 44 (1-25), p. 70)."""
    state, name = _state(document), str(document.boxes.get("20") or "")
    town = _kind(name, state) or (FLAT if state in ("CO", "WV") else FUND)
    if town == UNCLEAR:
        town = FUND
    if state == "CA" and not name:
        town = UNCLEAR
    rows = [("17", FUND, money(document, "17")), ("19", town, money(document, "19")),
            *(("14a", kind, amount) for _, kind, amount in _box14(document) or () if kind is not None)]
    return [(box, kind, amount) for box, kind, amount in rows if amount]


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
        "uncollected_medicare": str(sum((a or 0 for _, c, a in box12(d) if c in _MEDICARE_UNCOLLECTED), Decimal(0))),
    } for d in documents]


def check_w2s(
    check: Check, documents: list[FactDocument], born: date | None, also: frozenset[str] = frozenset(),
) -> None:
    """One person's Forms W-2. ``also``: box 14 labels the scope has a rule for. Adds a problem for each figure this
    module has no rule for, and for each empty box that could change a line."""
    deferred: Mapping[str, Decimal] = {}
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
            if code not in _NO_ENTRY | UNCOLLECTED | DEFERRALS:
                check.refuse("w2_code_not_covered", document_id=d.id, box=name, w2_code=code)
            elif amount is None and code in UNCOLLECTED | DEFERRALS:
                check.need_box(d, name)
            elif code in DEFERRALS:
                deferred = {**deferred, code: deferred.get(code, Decimal(0)) + amount}
        rows = _box14(d)
        if rows is None:
            check.add("missing", "box_not_readable", document_id=d.id, box="14a")
        elif any(kind is None and label not in _NO_EFFECT | also for label, kind, _ in rows):
            check.refuse("box_14_not_covered", document_id=d.id, box="14a")
    _check_deferrals(check, deferred, born)
    _check_social_security(check, documents)
    _check_medicare(check, documents)


def _check_deferrals(check: Check, deferred: Mapping[str, Decimal], born: date | None) -> None:
    """Line 1h: "If the total amount you ... deferred for 2025 under all plans was more than $23,500 (excluding catch-up
    contributions ...), include the excess on line 1h". The excess itself is not worked here."""
    year = check.facts.year
    rule = law(year).contribution_limits.elective_deferral_402g
    age = year - born.year if born is not None else 0
    limit = rule.limit + (rule.catch_up_60_63 if 60 <= age <= 63 else rule.catch_up_50 if age >= 50 else 0)
    if any(sum(a for c, a in deferred.items() if c in plans) > limit for plans in (_ONE_LIMIT, _GOVERNMENT)):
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
    """Form 8959 needs boxes 5 and 6 once the wages come near its lowest threshold for the filing status."""
    rule = law(check.facts.year).tax.additional_medicare_tax
    status = check.facts.filing_status
    # On a joint return this is one spouse of two, so half the threshold is already near.
    near = rule.thresholds[status] / (2 if status == "married_filing_jointly" else 1)
    wages = [max(money(d, "5") or Decimal(0), (money(d, "1") or Decimal(0)) + sum(
        (a or 0 for _, c, a in box12(d) if c in DEFERRALS), Decimal(0))) for d in documents]
    for d in documents:
        if money(d, "5") is None and (money(d, "6") or sum(wages) > near):
            check.need_box(d, "5")
        if money(d, "6") is None and sum(wages) > near:
            check.need_box(d, "6")
