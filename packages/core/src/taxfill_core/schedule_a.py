"""Schedule A (Form 1040), itemized deductions, line by line (Phase K P1-09).

``schedule_a_deductions`` is the calc op for walkthrough finding P1-09: every Schedule A figure on the KG10 return was
the agent's own arithmetic, and ``tax.salt_cap`` was read by no op. The op works the face in whole dollars, each line
from the rounded lines above it, for TY2023-2025, and REFUSES where it would have to guess:

* Line 5e, the state and local tax (SALT) limit, is the year's ``tax.salt_cap`` applied as the instructions apply it
  (:func:`salt_limit`). 2023 and 2024 print it on the face: "Enter the smaller of line 5d or $10,000 ($5,000 if
  married filing separately)". 2025 adds an income phase-down, the State and Local Tax Deduction Worksheet of the
  Instructions for Schedule A (2025), read 2026-12-17: "1. ... Enter $40,000"; "2. Enter the amount from Form 1040
  or 1040-SR, line 11b"; "3a. Enter any income from Puerto Rico that you excluded", "3b./3c. Enter the amount from
  Form 2555, line 45 / line 50", "3d. Enter the amount from Form 4563, line 15"; "5. Enter $500,000 ($250,000 if
  married filing separately)"; "7. Multiply line 6 by 30% (0.30)"; "9. Enter the larger of the amount on line 8 or
  $10,000"; "10. ... Enter the smaller of the amount on line 9 (half the amount on line 9 if married filing
  separately) or the amount from Schedule A, line 5d". The worksheet prints no rounding rule; Schedule A is a
  whole-dollar form, so each worksheet line is rounded to whole dollars before the next reads it (half a dollar
  rounds up), and the separate return halves the rounded line 9 (the block's ``cap_mfs`` / ``cap``).
* Line 3 is AGI times the year's medical floor (``tax.schedule_a.medical_agi_floor_rate``, "Multiply line 2 by 7.5%
  (0.075)"), and lines 1-4 are filled only when there are medical expenses.
* Gifts to charity: Pub 526, "If your total contributions for the year are 20% or less of your AGI, you don't need
  to read the rest of this section". Above that the only case computed is cash alone, all to 60%-limit
  organizations, within "60% of your AGI"; anything else needs Pub 526 Worksheet 2, which the op does not work, so it
  REFUSES.
* Home mortgage interest: the op works no Pub 936 worksheet. It takes the interest only when the filer confirms the
  debt is within the instructions' limits and every dollar of it bought, built or improved the home; otherwise it
  REFUSES.
* Gambling losses on line 16 are capped at the gambling winnings: the instructions' line 16 list, "Gambling losses
  (gambling losses include, but aren't limited to, the cost of nonwinning bingo, lottery, and raffle tickets) but only
  to the extent of gambling winnings" (IRC 165(d)). They come in as ``gambling_losses``, and an ``other_itemized`` row
  whose type names gambling, wagering, betting, bingo, lottery, raffle, casino, sweepstakes, poker, keno or slot
  machines (``_GAMBLING_RE``) joins them under the same cap; a loss without the winnings is REFUSED.
* A negative AGI with medical expenses is REFUSED: line 3 ("Multiply line 2 by 7.5%") would be negative and line 4
  ("Subtract line 3 from line 1") larger than the expenses themselves, and the instructions print no rule for it.
* A write-in row longer than the pack's ``maxlen`` (2025's single 79-character rows) cannot be filled. Line 16 then
  reads "See attached statement" with the statement's text in ``confirm`` (the line 16 instructions: "If you are
  filing a paper return and you can't fit all your expenses on the dotted lines next to line 16, attach a statement
  instead showing the type and amount of each expense"); lines 6 and 8b print no such rule, so a row too long there is
  REFUSED with the limit.
* 2026 is REFUSED: the 2026 Schedule A renumbers its lines and adds the IRC 68 Itemized Deductions Worksheet and the
  0.5%-of-AGI charitable floor, whose instructions this repo has not read (the 2026 knowledge pack declares
  ``schedule_a`` deliberately absent). Form 1040-NR filers use Schedule A (Form 1040-NR), the sched_a_nr pack.

Every printed line number comes from the year's ``form_lines`` block (``sched_a.<role>``, P-015); the write-in rows
and the election box are read from the sched_a pack itself, so ``lines`` are the pack's own keys:
``fill_form(form="sched_a", values=lines)`` takes them as they are, and ``independent`` (the money lines) is what
``verify_form`` compares in its recompute.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation, form_line, form_line_entry, load_knowledge

FORM_KEY = "sched_a"
_MFS = "married_filing_separately"
_STATUSES = ("single", "married_filing_jointly", "married_filing_separately", "head_of_household",
             "qualifying_surviving_spouse")
# form_lines roles of the Schedule A money lines, in face order (the designators live in the YAML).
_ROLES = ("medical_expenses", "agi", "medical_floor", "medical_deduction", "income_or_sales_tax", "real_estate_tax",
          "personal_property_tax", "salt_total", "salt_deduction", "other_taxes", "taxes_total", "mortgage_1098",
          "mortgage_not_1098", "points_not_1098", "mortgage_total", "investment_interest", "interest_total",
          "gifts_cash", "gifts_noncash", "gifts_carryover", "gifts_total", "casualty_theft", "other_itemized", "total")
_MEDICAL = ("medical_expenses", "agi", "medical_floor", "medical_deduction")
# The lines the face fills only when there is something on them (a blank reads as zero in the relations).
_OPTIONAL = ("income_or_sales_tax", "real_estate_tax", "personal_property_tax", "other_taxes", "mortgage_1098",
             "mortgage_not_1098", "points_not_1098", "investment_interest", "gifts_cash", "gifts_noncash",
             "gifts_carryover", "casualty_theft", "other_itemized")
_GROUP_TOTALS = {"salt_total": ("income_or_sales_tax", "real_estate_tax", "personal_property_tax"),
                 "salt_deduction": ("salt_total",), "taxes_total": ("salt_deduction", "other_taxes"),
                 "mortgage_total": ("mortgage_1098", "mortgage_not_1098", "points_not_1098"),
                 "interest_total": ("mortgage_total", "investment_interest"),
                 "gifts_total": ("gifts_cash", "gifts_noncash", "gifts_carryover")}
_MAGI_ADDITIONS = ("puerto_rico", "form_2555", "form_4563")
# A line-16 type that names gambling: the instructions' "gambling losses include, but aren't limited to, the cost of
# nonwinning bingo, lottery, and raffle tickets", and the other words a gambling loss goes by.
_GAMBLING_RE = re.compile(
    r"gambl|wager|\bbet(s|ting)?\b|bingo|lotter|lotto|raffle|casino|sweepstake|poker|\bkeno\b|slot machine|"
    r"\bslots\b|pari-?mutuel|horse ?rac|sports ?book|blackjack|roulette|\bcraps\b",
    re.IGNORECASE,
)
_STATEMENT = "See attached statement"


class SaltWorksheet(BaseModel):
    """The year's limit on the state and local tax deduction (line 5e) and how it was reached."""

    model_config = ConfigDict(extra="forbid")

    paid: int = Field(description="Schedule A line 5d: the state and local taxes paid.")
    limit: int = Field(description="The year's limit for this return after any income phase-down.")
    deductible: int = Field(description="Line 5e: the smaller of the taxes paid and the limit.")
    reduced: bool = Field(description="True when the income phase-down cut the limit below the year's cap (the "
                                      "cap for a separate return, half the year's cap, on one).")
    magi: int | None = Field(default=None, description="The worksheet's modified AGI (AGI plus the Puerto Rico, "
                                                       "Form 2555 and Form 4563 amounts); None in a year with no "
                                                       "phase-down.")
    steps: list[str] = Field(default_factory=list, description="The worksheet, step by step, in whole dollars.")


class ScheduleADeductionsResult(BaseModel):
    """Result of :func:`schedule_a_deductions`: Schedule A (Form 1040), every line."""

    model_config = ConfigDict(extra="forbid")

    itemized_total: int = Field(description="Schedule A's total line (form_lines sched_a.total).")
    standard_deduction: int = Field(description="The standard deduction this return would take instead.")
    deduction: int = Field(description="The deduction for the return's deduction line (f1040.deduction): the larger "
                                       "of the two, or the itemized total when the filer must or elects to itemize.")
    better: str = Field(description="'itemized' when the itemized total is larger than the standard deduction, "
                                    "else 'standard'.")
    must_itemize: bool = Field(description="True when a married-filing-separately spouse itemizes (the standard "
                                           "deduction is then zero).")
    salt: SaltWorksheet
    lines: dict[str, int | str | bool] = Field(
        description="Every line to fill, keyed by the sched_a pack's own keys: the money lines, the write-in rows "
                    "(other taxes, the seller-financed payee, other itemized deductions), the general sales tax box "
                    "and the elect-to-itemize box when they apply. Pass to fill_form(form='sched_a') with the filer's "
                    "name and identifying_number."
    )
    independent: dict[str, int] = Field(
        description="The money lines of `lines`: verify_form's `independent` for the sched_a pack (the recompute)."
    )
    confirm: list[str] = Field(default_factory=list, description="Facts the filer must confirm before filing.")
    inputs: dict[str, Any]
    work: str
    citation: Citation
    citations: list[Citation]


def _amount(value: Any, name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not {value!r}")
    try:
        number = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name} must be a number, got {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return number


def _dollars(value: Decimal | int) -> int:
    """IRS whole-dollar rounding: 50 cents or more rounds away from zero."""
    from taxfill_core.verify import irs_round  # noqa: PLC0415

    return irs_round(value)


def _money_in(value: Any, name: str) -> int:
    """A whole-dollar input that cannot be negative."""
    amount = _dollars(_amount(value if value is not None else 0, name))
    if amount < 0:
        raise ValueError(f"{name} cannot be negative, got {value!r}")
    return amount


def _fmt(n: int) -> str:
    return f"-${-n:,}" if n < 0 else f"${n:,}"


def salt_limit(block: dict[str, Any], magi: int, status: str) -> tuple[int, bool, list[str]]:
    """(the year's limit on the state and local tax deduction for one return, whether the income phase-down reduced
    it, the worksheet's steps) — knowledge ``tax.salt_cap`` applied as the Schedule A instructions apply it (quoted in
    the module docstring). Each worksheet line is rounded to whole dollars before the next reads it; a separate return
    takes the block's ``cap_mfs`` / ``cap`` share (one half) of the rounded result. A block with no ``phase_down``
    (2023, 2024) is the flat cap the face prints."""
    phase = block.get("phase_down") or {}
    mfs = status == _MFS
    cap = int(block["cap"])
    steps = [f"the year's limit {_fmt(cap)}"]
    limit = cap
    threshold = phase.get("magi_threshold_mfs" if mfs else "magi_threshold")
    if threshold is not None:
        threshold = int(threshold)
        if magi > threshold:
            excess = magi - threshold
            cut = _dollars(Decimal(str(phase["reduction_rate"])) * excess)
            floor = int(phase["floor"])
            limit = max(cap - cut, floor)
            steps.append(f"modified AGI {_fmt(magi)} is {_fmt(excess)} over {_fmt(threshold)}; "
                         f"{Decimal(str(phase['reduction_rate'])) * 100:.0f}% of that is {_fmt(cut)}; "
                         f"{_fmt(cap)} - {_fmt(cut)} = {_fmt(cap - cut)}, not below {_fmt(floor)}: {_fmt(limit)}")
        else:
            steps.append(f"modified AGI {_fmt(magi)} is not over {_fmt(threshold)}: no reduction")
    if mfs:
        whole = limit
        limit = _dollars(Decimal(limit) * Decimal(int(block["cap_mfs"])) / Decimal(cap))
        steps.append(f"married filing separately: half of {_fmt(whole)} = {_fmt(limit)}")
    # Reduced is read off the final limit: a separate return's half of a line 9 just under the cap can round back up
    # to the full separate cap (MAGI $250,002: line 9 $39,999, half $19,999.50 -> $20,000), which is no reduction.
    reduced = limit < (int(block["cap_mfs"]) if mfs else cap)
    return limit, reduced, steps


def _pack_fields(year: int) -> dict[str, tuple[str, int | None]]:
    """The year's sched_a pack: line key -> (type, maxlen), in printed order."""
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / FORM_KEY / "pack.yaml"
    if not path.is_file():
        raise ValueError(f"schedule_a_deductions: no Schedule A pack ships for {year}, so its lines have no keys")
    return {f.line: (f.type, getattr(f, "maxlen", None)) for f in load_pack(path).fields}


def _rows(fields: dict[str, tuple[str, int | None]], designator: str) -> list[str]:
    """The pack's write-in rows for a line ('6.type', '6.type_cont', ...), in printed order."""
    return [k for k, (kind, _) in fields.items() if k.startswith(f"{designator}.") and kind == "text"]


def _write_in(rows: list[str], items: list[str]) -> dict[str, str]:
    """Items one per row; whatever does not fit goes on the last row, joined by '; '."""
    if not rows or not items:
        return {}
    out = dict(zip(rows[:-1], items))
    rest = items[len(rows) - 1:]
    if rest:
        out[rows[-1]] = "; ".join(rest)
    return out


def _too_long(fields: dict[str, tuple[str, int | None]], out: dict[str, str]) -> list[tuple[str, int, int]]:
    """(row, length, maxlen) for every write-in row longer than the pack's ``maxlen`` (fill_form would reject it)."""
    return [(k, len(text), fields[k][1]) for k, text in out.items()
            if fields[k][1] is not None and len(text) > int(fields[k][1])]


def _typed_items(items: Any, name: str) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for i, item in enumerate(items or []):
        if not isinstance(item, dict) or set(item) - {"type", "amount"} or "amount" not in item:
            raise ValueError(f"{name}[{i}] must be a mapping {{type, amount}}, got {item!r}")
        kind = str(item.get("type") or "").strip()
        if not kind:
            raise ValueError(f"{name}[{i}] needs a 'type' (the face asks to list the type and amount)")
        out.append((kind, _money_in(item["amount"], f"{name}[{i}].amount")))
    return out


def _refuse(text: str) -> ValueError:
    return ValueError(f"schedule_a_deductions REFUSED: {text} No number is given here.")


def schedule_a_deductions(
    agi: Any,
    filing_status: str = "single",
    year: int = 2025,
    medical_expenses: Any = 0,
    state_local_income_taxes: Any = 0,
    general_sales_taxes: Any = None,
    elect_general_sales_tax: bool = False,
    real_estate_taxes: Any = 0,
    personal_property_taxes: Any = 0,
    other_taxes: list[dict[str, Any]] | None = None,
    salt_magi_additions: dict[str, Any] | None = None,
    mortgage_interest_1098: Any = 0,
    mortgage_interest_not_1098: Any = 0,
    seller_financed_payee: str | None = None,
    mortgage_paid_to_seller: bool | None = None,
    points_not_1098: Any = 0,
    acquisition_debt_within_limit: bool | None = None,
    mortgage_all_for_home: bool | None = None,
    investment_interest: Any = 0,
    gifts_cash: Any = 0,
    gifts_noncash: Any = 0,
    gifts_carryover: Any = 0,
    cash_gifts_all_to_60_percent_organizations: bool = False,
    casualty_theft_loss: Any = 0,
    other_itemized: list[dict[str, Any]] | None = None,
    gambling_losses: Any = 0,
    gambling_winnings: Any = None,
    age_65_plus: int = 0,
    blind: int = 0,
    standard_deduction_amount: Any = None,
    spouse_itemizes: bool = False,
    elect_itemize: bool = False,
    nonresident_alien: bool = False,
    knowledge_dir: str | Path | None = None,
) -> ScheduleADeductionsResult:
    """Schedule A (Form 1040), line by line. See the module docstring for the rules and their sources.

    Args:
        agi: the return's AGI (Form 1040's AGI line, f1040.agi; line 2 copies it).
        state_local_income_taxes / general_sales_taxes: line 5a takes one of them; ``elect_general_sales_tax``
            picks the sales taxes (and checks the face's box).
        salt_magi_additions: {puerto_rico, form_2555, form_4563} — the 2025 worksheet's additions to AGI (Form 2555
            takes both its housing and its income exclusion lines, summed).
        mortgage_interest_1098 / mortgage_interest_not_1098 / points_not_1098: lines 8a-8c; any of them needs
            ``acquisition_debt_within_limit`` and ``mortgage_all_for_home`` True. A line-8b payment to the seller
            needs ``seller_financed_payee`` (name, identifying number and address) — pass
            ``mortgage_paid_to_seller=False`` when it went to someone else.
        investment_interest: Form 4952's deduction. gifts_*: lines 11-13. casualty_theft_loss: Form 4684's amount
            for Schedule A. other_itemized: [{type, amount}] from the instructions' list. gambling_losses: the
            year's gambling losses (nonwinning bingo, lottery and raffle tickets included); with any other_itemized
            row whose type names gambling (``_GAMBLING_RE``) they are capped at ``gambling_winnings``.
        age_65_plus / blind / standard_deduction_amount: the comparison's standard deduction (the amount wins when
            given, e.g. a dependent's reduced one). spouse_itemizes: married filing separately and the spouse
            itemizes, so this return must. elect_itemize: itemize even when the total is smaller (the face's box).
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int tax year, got {year!r}")
    if filing_status not in _STATUSES:
        raise ValueError(f"unknown filing_status {filing_status!r} — use one of: {', '.join(_STATUSES)}")
    if nonresident_alien:
        raise _refuse("a nonresident alien itemizes on Schedule A (Form 1040-NR), not this schedule: fill the "
                      "sched_a_nr pack from its own instructions (state and local income taxes, gifts to U.S. "
                      "charities, casualty losses and the other items that schedule allows).")
    if spouse_itemizes and filing_status != _MFS:
        raise ValueError("spouse_itemizes applies to married filing separately only (the separate return of a "
                         "spouse who itemizes must itemize too)")
    try:
        pack = load_knowledge("federal", year, base_dir=knowledge_dir)
    except FileNotFoundError:
        raise _refuse(f"there is no federal knowledge pack for {year}.") from None
    params = pack.tax.schedule_a
    salt_block = getattr(pack.tax, "salt_cap", None)
    if params is None or not isinstance(salt_block, dict):
        if year == 2026:
            raise _refuse(
                "the 2026 Schedule A renumbers its lines and adds the IRC 68 Itemized Deductions Worksheet (itemized "
                "deductions reduced by 2/37 above the 37% bracket) and the 0.5%-of-AGI floor on charitable gifts; "
                "their instructions are not read into this repo (the 2026 knowledge pack declares schedule_a "
                "deliberately absent). Compute 2026 itemized deductions from the 2026 Instructions for Schedule A "
                "when they post; estimate_refund's itemizing comparison gives a projection meanwhile.")
        raise _refuse(f"the {year} federal knowledge pack carries no Schedule A block (tax.schedule_a and "
                      f"tax.salt_cap); the op ships for TY2023-2025. Read the {year} Schedule A and its instructions "
                      f"first.")
    fields = _pack_fields(year)
    role_key = {role: form_line_entry(pack, f"{FORM_KEY}.{role}").line for role in _ROLES}

    def ln(role: str) -> str:
        return form_line(pack, f"{FORM_KEY}.{role}")

    agi_amt = _dollars(_amount(agi, "agi"))
    v: dict[str, int] = {}
    confirm: list[str] = []
    notes: list[str] = []

    # ── Medical and dental (lines 1-4) ─────────────────────────────────────────
    medical = _money_in(medical_expenses, "medical_expenses")
    floor_rate = params.medical_agi_floor_rate
    if medical and agi_amt < 0:
        raise _refuse(
            f"AGI {_fmt(agi_amt)} is negative, so line {ln('medical_floor')} (\"Multiply line {ln('agi')} by "
            f"{floor_rate * 100:.1f}%\") would be negative and line {ln('medical_deduction')} (\"Subtract line {ln('medical_floor')} from line "
            f"{ln('medical_expenses')}\") larger than the medical expenses themselves; the Instructions for Schedule A "
            f"({year}) print no rule for a negative AGI. Work lines {ln('medical_expenses')}-{ln('medical_deduction')} "
            f"from IRC 213(a) with a preparer, or call again without medical_expenses for the other lines.")
    v["medical_expenses"] = medical
    v["agi"] = agi_amt
    v["medical_floor"] = max(0, _dollars(Decimal(agi_amt) * floor_rate))
    v["medical_deduction"] = max(0, medical - v["medical_floor"])

    # ── Taxes (lines 5a-7) ─────────────────────────────────────────────────────
    income_taxes = _money_in(state_local_income_taxes, "state_local_income_taxes")
    sales = None if general_sales_taxes is None else _money_in(general_sales_taxes, "general_sales_taxes")
    if elect_general_sales_tax and sales is None:
        raise ValueError("elect_general_sales_tax needs general_sales_taxes (the actual amount or the IRS table "
                         "amount from the instructions' worksheet)")
    v["income_or_sales_tax"] = sales if elect_general_sales_tax else income_taxes
    if not elect_general_sales_tax and sales is not None and sales > income_taxes:
        notes.append(f"general sales taxes {_fmt(sales)} are more than the income taxes {_fmt(income_taxes)}: "
                     f"pass elect_general_sales_tax=true to take them instead (one or the other, never both)")
    v["real_estate_tax"] = _money_in(real_estate_taxes, "real_estate_taxes")
    v["personal_property_tax"] = _money_in(personal_property_taxes, "personal_property_taxes")
    v["salt_total"] = v["income_or_sales_tax"] + v["real_estate_tax"] + v["personal_property_tax"]
    additions = dict(salt_magi_additions or {})
    unknown = set(additions) - set(_MAGI_ADDITIONS)
    if unknown:
        raise ValueError(f"salt_magi_additions has unknown keys {sorted(unknown)}; use {', '.join(_MAGI_ADDITIONS)}")
    added = sum(_money_in(additions.get(k), f"salt_magi_additions.{k}") for k in _MAGI_ADDITIONS)
    phase = salt_block.get("phase_down")
    magi = agi_amt + added if phase else None
    limit, reduced, steps = salt_limit(salt_block, magi if magi is not None else agi_amt, filing_status)
    v["salt_deduction"] = min(v["salt_total"], limit)
    taxes = _typed_items(other_taxes, "other_taxes")
    v["other_taxes"] = sum(a for _, a in taxes)
    v["taxes_total"] = v["salt_deduction"] + v["other_taxes"]

    # ── Interest (lines 8a-10) ─────────────────────────────────────────────────
    v["mortgage_1098"] = _money_in(mortgage_interest_1098, "mortgage_interest_1098")
    v["mortgage_not_1098"] = _money_in(mortgage_interest_not_1098, "mortgage_interest_not_1098")
    v["points_not_1098"] = _money_in(points_not_1098, "points_not_1098")
    mortgage = v["mortgage_1098"] + v["mortgage_not_1098"] + v["points_not_1098"]
    mfs = filing_status == _MFS
    if mortgage and not (acquisition_debt_within_limit is True and mortgage_all_for_home is True):
        new = params.acquisition_debt_limit_mfs if mfs else params.acquisition_debt_limit
        old = params.grandfathered_debt_limit_mfs if mfs else params.grandfathered_debt_limit
        raise _refuse(
            f"home mortgage interest {_fmt(mortgage)} is deductible in full only when every dollar of the debt "
            f"bought, built or substantially improved the home securing it and the debt is within the limits "
            f"({_fmt(new)} of debt taken out after December 15, 2017; {_fmt(old)} on or before; the Instructions for "
            f"Schedule A ({year}), Limits on home mortgage interest). Pass acquisition_debt_within_limit=true and "
            f"mortgage_all_for_home=true once both are confirmed; otherwise figure the deductible interest with "
            f"Pub 936's worksheet, which calc does not work.")
    payee = (seller_financed_payee or "").strip()
    if v["mortgage_not_1098"] and not payee and mortgage_paid_to_seller is not False:
        raise _refuse(
            f"interest not on Form 1098 (line {ln('mortgage_not_1098')}) paid to the person the home was bought from "
            f"needs that person's name, identifying number and address on the face. Pass seller_financed_payee, or "
            f"mortgage_paid_to_seller=false when it went to someone else.")
    v["mortgage_total"] = mortgage
    v["investment_interest"] = _money_in(investment_interest, "investment_interest")
    v["interest_total"] = v["mortgage_total"] + v["investment_interest"]

    # ── Gifts to charity (lines 11-14) ─────────────────────────────────────────
    v["gifts_cash"] = _money_in(gifts_cash, "gifts_cash")
    v["gifts_noncash"] = _money_in(gifts_noncash, "gifts_noncash")
    v["gifts_carryover"] = _money_in(gifts_carryover, "gifts_carryover")
    v["gifts_total"] = v["gifts_cash"] + v["gifts_noncash"] + v["gifts_carryover"]
    low = params.charitable_lowest_limit_rate
    cash_rate = params.charitable_cash_limit_rate
    if v["gifts_total"] and Decimal(v["gifts_total"]) > Decimal(agi_amt) * low:
        cash_only = not v["gifts_noncash"] and not v["gifts_carryover"]
        if not (cash_only and cash_gifts_all_to_60_percent_organizations
                and Decimal(v["gifts_cash"]) <= Decimal(agi_amt) * cash_rate):
            raise _refuse(
                f"gifts of {_fmt(v['gifts_total'])} are more than {low * 100:.0f}% of AGI {_fmt(agi_amt)} (Pub 526 "
                f"({year}): \"If your total contributions for the year are 20% or less of your AGI, you don't need to "
                f"read the rest of this section\"). The only case computed above that is cash alone, every dollar to "
                f"a 60%-limit organization (pass cash_gifts_all_to_60_percent_organizations=true), within "
                f"{cash_rate * 100:.0f}% of AGI; noncash gifts, a carryover or other organizations need Pub 526 "
                f"Worksheet 2, which calc does not work.")

    # ── Casualty and other (lines 15-16) ───────────────────────────────────────
    v["casualty_theft"] = _money_in(casualty_theft_loss, "casualty_theft_loss")
    others = _typed_items(other_itemized, "other_itemized")
    gambling = [(k, a) for k, a in others if _GAMBLING_RE.search(k)]
    direct_loss = _money_in(gambling_losses, "gambling_losses")
    if direct_loss:
        gambling.append(("gambling_losses", direct_loss))
    if gambling:
        if gambling_winnings is None:
            raise _refuse(
                f"gambling losses ({', '.join(f'{k} {_fmt(a)}' for k, a in gambling)}) are deductible only to the "
                f"extent of gambling winnings (the Instructions for Schedule A ({year}), line 16: \"gambling losses "
                f"include, but aren't limited to, the cost of nonwinning bingo, lottery, and raffle tickets\"; IRC "
                f"165(d)): pass gambling_winnings (the winnings on the return's other-income line).")
        winnings = _money_in(gambling_winnings, "gambling_winnings")
        loss = sum(a for _, a in gambling)
        allowed = min(loss, winnings)
        if allowed < loss:
            notes.append(f"gambling losses {_fmt(loss)} capped at the winnings {_fmt(winnings)} (IRC 165(d)): "
                         f"{_fmt(allowed)}")
        others = [(k, a) for k, a in others if not _GAMBLING_RE.search(k)] + ([("Gambling losses", allowed)]
                                                                                if allowed else [])
    v["other_itemized"] = sum(a for _, a in others)
    v["total"] = (v["medical_deduction"] + v["taxes_total"] + v["interest_total"] + v["gifts_total"]
                  + v["casualty_theft"] + v["other_itemized"])

    # ── The comparison ─────────────────────────────────────────────────────────
    if spouse_itemizes:
        standard = 0
        std_text = "zero: the spouse itemizes on a separate return, so this return must itemize too"
    elif standard_deduction_amount is not None:
        standard = _money_in(standard_deduction_amount, "standard_deduction_amount")
        std_text = f"{_fmt(standard)} (passed)"
    else:
        from taxfill_core.calc import standard_deduction  # noqa: PLC0415

        standard = standard_deduction(filing_status, year, age_65_plus=age_65_plus, blind=blind,
                                      knowledge_dir=knowledge_dir).amount
        std_text = f"{_fmt(standard)} ({filing_status}, {year})"
    better = "itemized" if v["total"] > standard else "standard"
    elect_box = bool(elect_itemize and v["total"] < standard)
    deduction = v["total"] if (spouse_itemizes or elect_itemize) else max(v["total"], standard)

    # ── Lines, in the pack's keys ──────────────────────────────────────────────
    lines: dict[str, int | str | bool] = {}
    for role in _ROLES:
        if role in _MEDICAL and not medical:
            continue
        if role in _OPTIONAL and not v[role]:
            continue
        if role in _GROUP_TOTALS and not any(v[r] for r in _GROUP_TOTALS[role]):
            continue
        lines[role_key[role]] = v[role]
    independent = {k: val for k, val in lines.items() if isinstance(val, int) and not isinstance(val, bool)}
    if elect_general_sales_tax and v["income_or_sales_tax"]:
        box = next((k for k, (kind, _) in fields.items()
                    if k.startswith(f"{role_key['income_or_sales_tax']}.") and kind == "checkbox"), None)
        if box:
            lines[box] = True
    if v["other_taxes"]:
        rows_6 = _write_in(_rows(fields, role_key["other_taxes"]), [f"{k} {_fmt(a)}" for k, a in taxes])
        for row, length, most in _too_long(fields, rows_6):
            raise _refuse(
                f"the line {ln('other_taxes')} write-in '{row}' would be {length} characters and the {year} pack's "
                f"field holds at most {most} (fill_form would reject it): shorten each other_taxes type (the "
                f"instructions ask only for \"the type and amount of each tax\").")
        lines.update(rows_6)
    if v["mortgage_not_1098"] and payee:
        rows_8b = _write_in(_rows(fields, role_key["mortgage_not_1098"]), [payee])
        for row, length, most in _too_long(fields, rows_8b):
            raise _refuse(
                f"the seller's name, identifying number and address for line {ln('mortgage_not_1098')} ('{row}') "
                f"are {length} characters and the {year} pack's field holds at most {most} (fill_form would reject "
                f"it): abbreviate the address (street, city, state and ZIP) so seller_financed_payee fits.")
        lines.update(rows_8b)
    statement: list[str] = []
    if v["other_itemized"]:
        items_16 = [f"{k} {_fmt(a)}" for k, a in others]
        rows_16 = _write_in(_rows(fields, role_key["other_itemized"]), items_16)
        if _too_long(fields, rows_16):
            statement = items_16
            rows_16 = _write_in(_rows(fields, role_key["other_itemized"]), [_STATEMENT])
        lines.update(rows_16)
    if elect_box:
        box = next((k for k, (kind, _) in fields.items() if kind == "checkbox" and "." not in k), None)
        if box:
            lines[box] = True

    # ── Confirm ────────────────────────────────────────────────────────────────
    if v["gifts_cash"] or v["gifts_noncash"]:
        confirm.append("Every gift of $250 or more needs a contemporaneous written acknowledgment from the "
                       "organization, and no gift counts for which you got a benefit unless the benefit's value "
                       "comes off (the Schedule A gifts lines say \"see instructions\"; Pub 526).")
    if v["gifts_noncash"] > 500:
        confirm.append(f"Noncash gifts of {_fmt(v['gifts_noncash'])}: the face says \"You must attach Form 8283 if "
                       f"over $500\" (line {ln('gifts_noncash')}); over $5,000 for one item or group of similar items "
                       f"also needs a qualified appraisal (Form 8283 Section B).")
    if v["gifts_carryover"]:
        confirm.append("The carryover is last year's unused charitable deduction, from the carryover worksheet in "
                       "Pub 526: confirm its amount and its limit category.")
    if v["casualty_theft"]:
        confirm.append(f"Line {ln('casualty_theft')} takes only a loss from a federally declared disaster (other than "
                       f"a net qualified disaster loss), figured on Form 4684, which must be attached.")
    if v["investment_interest"]:
        confirm.append(f"Line {ln('investment_interest')} is Form 4952's deduction (attach it if required): it is "
                       "limited to net investment income.")
    if v["points_not_1098"]:
        confirm.append(f"Points on line {ln('points_not_1098')} follow Pub 936's special rules (deductible in full "
                       "only for a loan to buy or build the main home; otherwise spread over the loan's life).")
    if others:
        confirm.append(f"Each line-{ln('other_itemized')} item must be on the instructions' list of other itemized "
                       "deductions.")
    if statement:
        confirm.append(f"Line {ln('other_itemized')}'s items do not fit its dotted line, so it reads \"{_STATEMENT}\": "
                       f"attach a statement showing the type and amount of each expense ({'; '.join(statement)}; total "
                       f"{_fmt(v['other_itemized'])}).")
    if magi is not None and magi > agi_amt:
        confirm.append(f"The SALT worksheet's modified AGI adds {_fmt(added)} to AGI (the Puerto Rico income "
                       "excluded and the Form 2555 and Form 4563 amounts): confirm each figure.")
    confirm.append(f"The total goes on Form 1040 line {form_line(pack, 'f1040.deduction')} only if this return "
                   "itemizes; a dependent's standard deduction is limited, so pass standard_deduction_amount for one.")

    # ── Work ───────────────────────────────────────────────────────────────────
    pct = f"{floor_rate * 100:.1f}%"
    parts = [f"Schedule A ({year}), {filing_status}, AGI {_fmt(agi_amt)}."]
    if medical:
        parts.append(f"Line {ln('medical_expenses')}: medical and dental {_fmt(medical)}; line {ln('agi')} AGI "
                     f"{_fmt(agi_amt)}; line {ln('medical_floor')} = {pct} = {_fmt(v['medical_floor'])}; line "
                     f"{ln('medical_deduction')} = {_fmt(v['medical_deduction'])}. The AGI is the amount on Form 1040 "
                     f"line {form_line(pack, 'f1040.agi')}.")
    parts.append(
        f"Line {ln('income_or_sales_tax')}: {'general sales' if elect_general_sales_tax else 'state and local income'} "
        f"taxes {_fmt(v['income_or_sales_tax'])}; line {ln('real_estate_tax')} {_fmt(v['real_estate_tax'])}; line "
        f"{ln('personal_property_tax')} {_fmt(v['personal_property_tax'])}; line {ln('salt_total')} = "
        f"{_fmt(v['salt_total'])}. Line {ln('salt_deduction')}: " + "; ".join(steps)
        + f"; the smaller of {_fmt(v['salt_total'])} and {_fmt(limit)} = {_fmt(v['salt_deduction'])}. Line "
        f"{ln('other_taxes')} {_fmt(v['other_taxes'])}; line {ln('taxes_total')} = {_fmt(v['taxes_total'])}.")
    if mortgage or v["investment_interest"]:
        parts.append(f"Lines {ln('mortgage_1098')}-{ln('points_not_1098')}: {_fmt(v['mortgage_1098'])} + "
                     f"{_fmt(v['mortgage_not_1098'])} + {_fmt(v['points_not_1098'])} = line {ln('mortgage_total')} "
                     f"{_fmt(mortgage)} (the debt confirmed within the limits and all for the home); line "
                     f"{ln('investment_interest')} {_fmt(v['investment_interest'])}; line {ln('interest_total')} = "
                     f"{_fmt(v['interest_total'])}.")
    if v["gifts_total"]:
        parts.append(f"Lines {ln('gifts_cash')}-{ln('gifts_carryover')}: cash {_fmt(v['gifts_cash'])}, other "
                     f"{_fmt(v['gifts_noncash'])}, carryover {_fmt(v['gifts_carryover'])}; line {ln('gifts_total')} = "
                     f"{_fmt(v['gifts_total'])} ("
                     + (f"at or below {low * 100:.0f}% of AGI, so no Pub 526 limit applies"
                        if Decimal(v["gifts_total"]) <= Decimal(agi_amt) * low else
                        f"cash alone to 60%-limit organizations, within {cash_rate * 100:.0f}% of AGI")
                     + ").")
    if v["casualty_theft"] or v["other_itemized"]:
        parts.append(f"Line {ln('casualty_theft')} {_fmt(v['casualty_theft'])}; line {ln('other_itemized')} "
                     f"{_fmt(v['other_itemized'])}.")
    parts.append(
        f"Line {ln('total')} = {_fmt(v['medical_deduction'])} + {_fmt(v['taxes_total'])} + {_fmt(v['interest_total'])} "
        f"+ {_fmt(v['gifts_total'])} + {_fmt(v['casualty_theft'])} + {_fmt(v['other_itemized'])} = "
        f"{_fmt(v['total'])}. Standard deduction {std_text}: "
        + ("must itemize" if spouse_itemizes else f"{better} is larger")
        + (" — elected to itemize anyway (the face's box)" if elect_box else "")
        + f"; Form 1040 line {form_line(pack, 'f1040.deduction')} = {_fmt(deduction)}.")
    if notes:
        parts.append("Notes: " + "; ".join(notes) + ".")
    parts.append("Whole dollars, each line from the rounded lines above it.")

    inputs = {
        "agi": agi_amt, "filing_status": filing_status, "year": year, "medical_expenses": medical,
        "state_local_income_taxes": income_taxes, "general_sales_taxes": sales,
        "elect_general_sales_tax": elect_general_sales_tax, "real_estate_taxes": v["real_estate_tax"],
        "personal_property_taxes": v["personal_property_tax"], "other_taxes": [list(t) for t in taxes],
        "salt_magi_additions": added, "mortgage_interest_1098": v["mortgage_1098"],
        "mortgage_interest_not_1098": v["mortgage_not_1098"], "points_not_1098": v["points_not_1098"],
        "investment_interest": v["investment_interest"], "gifts_cash": v["gifts_cash"],
        "gifts_noncash": v["gifts_noncash"], "gifts_carryover": v["gifts_carryover"],
        "casualty_theft_loss": v["casualty_theft"], "other_itemized": [list(o) for o in others],
        "gambling_losses": direct_loss,
        "spouse_itemizes": spouse_itemizes, "elect_itemize": elect_itemize,
    }
    face = Citation(source=f"Schedule A (Form 1040) {year}, Itemized Deductions",
                    url=f"https://www.irs.gov/pub/irs-prior/f1040sa--{year}.pdf")
    salt_citation = Citation(**salt_block["citation"])
    citations = [params.citation, face, salt_citation]
    if v["gifts_total"]:
        citations.append(params.charitable_citation)
    return ScheduleADeductionsResult(
        itemized_total=v["total"],
        standard_deduction=standard,
        deduction=deduction,
        better=better,
        must_itemize=spouse_itemizes,
        salt=SaltWorksheet(paid=v["salt_total"], limit=limit, deductible=v["salt_deduction"], reduced=reduced,
                           magi=magi, steps=steps),
        lines=lines,
        independent=independent,
        confirm=confirm,
        inputs=inputs,
        work=" ".join(parts),
        citation=params.citation,
        citations=citations,
    )
