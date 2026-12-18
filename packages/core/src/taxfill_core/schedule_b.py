"""Schedule B (Form 1040), Interest and Ordinary Dividends, line by line (Phase K P1-09b).

``schedule_b`` is the calc op for walkthrough finding P1-09's Schedule B totals (they were the agent's own
arithmetic). It lays out the face for TY2023-2026, payer row by payer row, in whole dollars, and REFUSES where it would
have to guess. Read 2026-12-17 off the faces (irs-prior/f1040sb--<year>.pdf; the 2026 face is FINAL, "Created
6/9/26") and the instructions (irs-prior/i1040sb--<year>.pdf; the 2026 edition is final, dated Nov 6, 2026). The four
faces print the same lines, rows and words but for the year; the four instructions differ only where noted below.

* Who must file. The instructions' General Instructions: "Use Schedule B (Form 1040) if any of the following
  applies." Every bullet is a reason in ``schedule_b_reasons`` (:data:`_WHO_MUST_FILE`): "You had over $1,500 of
  taxable interest or ordinary dividends"; "You received interest from a seller-financed mortgage and the buyer used
  the property as a personal residence"; "You have accrued interest from a bond"; "You are reporting original issue
  discount (OID) of less than the amount shown on Form 1099-OID"; "You are reporting interest income of less than the
  amount shown on a Form 1099 due to amortizable bond premium"; "You are claiming the exclusion of interest from
  series EE or I U.S. savings bonds issued after 1989"; "You received interest or ordinary dividends as a nominee";
  "You had a financial interest in, or signature authority over, a financial account in a foreign country or you
  received a distribution from, or were a grantor of, or transferor to, a foreign trust".
* Line 1 / line 5 rows. "List each payer's name and the amount"; each row is rounded on its own and lines 2 and 6
  add the rows as entered ("Add the amounts on line 1"). Seller-financed mortgage interest: "list first any interest
  the buyer paid you on a mortgage or other form of seller financing. Be sure to show the buyer's name, address, and
  SSN" (the face: "Also show that buyer's social security number and address"), so such a row is REFUSED unless the
  caller confirms ``buyer_identified``.
* Subtractions. Nominees: "Under your last entry on line 1, put a subtotal of all interest listed on line 1. Below
  this subtotal, enter "Nominee Distribution" and show the total interest you received as a nominee. Subtract this
  amount from the subtotal and enter the result on line 2" (line 5 / line 6 the same for dividends). Accrued
  interest: "identify the amount to be subtracted as "Accrued Interest""; OID: "as "OID Adjustment""; amortizable
  bond premium: "as "ABP Adjustment"". Each kind is one row (the total of that kind, added with cents and rounded
  once), entered as a negative number under a "Subtotal" row that adds the payer rows as entered. For OID and ABP
  "if the payer reported to you a net amount ... no reduction ... is permitted on Schedule B for the bond" (2024-2026;
  2023 prints "may be needed" / "is needed"), so those rows carry a ``confirm`` entry. Both belong to one bond ("on
  Schedule B for the bond"), so an OID or ABP entry must name its line 1 payer and is capped at that payer's interest;
  an ABP above it is REFUSED with Pub 550's "Bond premium amortization more than interest" rule (the difference is an
  itemized deduction, not a Schedule B subtraction). Pub 550 (2023, 2024 and 2025 alike) lays out two more
  subtractions the same way, placed after the instructions' four: "Below the subtotal, enter "U.S. Savings Bond
  Interest Previously Reported" and enter amounts previously reported or interest accrued before you received the
  bond" and "Below this subtotal, enter "Frozen Deposits" and show the amount of interest that you are excluding";
  neither is a bullet of who must file. A subtraction of exactly 0 is REFUSED (its row would print nothing true and
  could add a false who-must-file reason). The subtractions are first compared with the interest listed with cents
  (an excess is REFUSED); when they fit with cents but their rows, each kind rounded once, come to more than the
  Subtotal (whose payer rows are rounded each), the largest row is reduced by the excess and ``confirm`` says so.
* Overflow. "If you still need more space, attach separate statements using the same format as lines 1 and 5, but
  show your totals on Schedule B. Put your name and social security number (SSN) on the statements and attach them at
  the end of your return." The rows per part are read off the year's sched_b pack (``interest_N`` / ``dividend_N``:
  14 and 15 on every 2023-2026 face). When the payer rows and the subtotal block do not fit, the last payer row that
  fits reads "See attached statement" with the statement's total, and ``statements`` carries the rest in the line 1
  / line 5 format, headed with the [NAME] and [SSN] placeholders (taxfill_core.statements: calc output never carries
  the filer's identity).
* Line 3. "If, during <year>, you cashed series EE or I U.S. savings bonds issued after 1989 and you paid qualified
  higher education expenses ... See Form 8815"; the amount is Form 8815's "Excludable savings bond interest" (the
  face: "Attach Form 8815"). Form 8815 is not computed here. Its Who Can Take the Exclusion: "3. Your filing status is
  any status except married filing separately" (printed on Form 8815 itself for 2023-2025, in the separate
  Instructions for Form 8815 for 2026), so line 3 on a separate return, or without a filing status, is REFUSED, and so
  is a line 3 above line 2 that is above it with cents too. A line 3 above line 2 only because the line 1 rows are
  rounded each (two rows of 100.49 give line 2 200; an exclusion of 200.98 rounds to 201) is entered as line 2, with a
  ``confirm``.
* Tax-exempt interest never enters Schedule B: "Don't report on line 1 any tax-exempt interest"; "Enter the total on
  line 2a of your Form 1040 or 1040-SR. However, if you acquired a tax-exempt bond at a premium, only report the net
  amount ... (that is, the excess of the tax-exempt interest received during the year over the amortized bond premium
  for the year)", the same for tax-exempt OID and acquisition premium, and "Also include ... any exempt-interest
  dividends from a mutual fund ... box 12 of Form 1099-DIV". The rows are added with cents, the premiums subtracted,
  and the net rounded once for the Form 1040 line (form_lines ``f1040.tax_exempt_interest``). A premium larger than
  the interest is REFUSED: the instructions print no rule for that excess. A tax-exempt row may omit its payer (it
  never prints on Schedule B, and line 1's "List each payer's name" is for the interest listed there); its source is
  still required.
* Qualified dividends (``f1040.qualified_dividends``) are Form 1099-DIV box 1b, added with cents and rounded once.
  Pub 550 (2023, 2024 and 2025 alike) lists, among what is kept off the qualified dividends line, "Qualified
  dividends you received as a nominee", so a dividend nominee row must say how much of it is box 1b (``qualified``, 0
  when none), or it is REFUSED. Pub 550: "The amount in Form 1099-DIV, box 1b is already included in box 1a", so a
  nominee row splits the payer's dividends: its qualified part may not be more than the payer's qualified dividends,
  nor its other part (amount less qualified) more than the payer's other dividends (per named payer; for rows naming
  none, against the totals), or it is REFUSED. When rounding alone puts the qualified dividends (rounded once) above
  line 6 (rows rounded each), they are entered as line 6, with a ``confirm``.
* Amounts are Decimal. A text amount is digits with optional comma thousands groups, an optional "$" and a dot
  before the cents ("1,234.56", "$1,234.56", "1234"); anything else ("1.234,56", "12,34.50", "1e3", "(1,234)") is a
  ValueError, as are true / false, NaN and the infinities.
* Part III. The face: "You must complete this part if you (a) had over $1,500 of taxable interest or ordinary
  dividends; (b) had a foreign account; or (c) received a distribution from, or were a grantor of, or a transferor to,
  a foreign trust". Line 7a's first question and line 8 are never defaulted: a missing answer is REFUSED. The FinCEN
  question is asked only "If "Yes,"" (a Yes without its answer is REFUSED); 7b only "If you are required to file
  FinCEN Form 114" (a Yes without a country is REFUSED). 7b's countries fill its two write-in lines; the rest go to a
  statement ("Attach a separate statement if you need more space") the same way as the payer rows. Form 8938, FinCEN
  Form 114 and Form 3520 / 3520-A are ``confirm`` entries in the instructions' words, with the year's figures: the
  FBAR civil penalty "up to $10,000" (2023-2025; "up to $16,536" in 2026, "subject to adjustment for inflation") and
  the Form 3520-A due date (March 15, 2024; March 17, 2025; March 16, 2026; March 15, 2027).

Whether a payer name or the 7b countries fit their boxes is measured as fill_form measures (taxfill_core.textfit)
against the year's pinned blank when it is cached; without it nothing is measured and ``confirm`` says so (and says
which: the blank is not cached, or it is cached but could not be measured, with the error).

Every printed Form 1040 line comes from the year's ``form_lines`` (P-015); Schedule B's own lines are its pack keys,
so ``lines`` goes to ``fill_form(form="sched_b")`` as is and ``independent`` (every money line filled, the rows
included) is verify_form's recompute. Unsupported: Form 1040-NR filers (the destinations are Form 1040's lines) and
the Form 8815 computation (its result is line 3's input).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation, FormLineError, form_line, load_knowledge

OP = "schedule_b"
FORM_KEY = "sched_b"
YEARS = (2023, 2024, 2025, 2026)
_MFS = "married_filing_separately"
_STATUSES = ("single", "married_filing_jointly", "married_filing_separately", "head_of_household",
             "qualifying_surviving_spouse")
_STATEMENT = "See attached statement"
_SUBTOTAL = "Subtotal"
_HEAD = "[NAME]  [SSN]"
# The face's notes and the instructions' first bullet: "over $1,500" (every 2023-2026 face and instructions).
_OVER = 1_500
# The labels, in the instructions' order (Nominees, Accrued interest, OID, Amortizable bond premium), then the two
# Pub 550 prints for the same layout ("Several rows above ... line 2, enter a subtotal ... Below the subtotal, enter
# "U.S. Savings Bond Interest Previously Reported" and enter amounts previously reported or interest accrued before
# you received the bond"; "put a subtotal of all interest income. Below this subtotal, enter "Frozen Deposits" and
# show the amount of interest that you are excluding"), placed after the instructions' four. Read 2026-12-17 in
# irs-prior/p550--2025.pdf (extracted text irs-prior_p550--2025.txt:1936-1946 and 2035-2049, right then left column),
# --2024 (:1970-1971, 2060-2075) and --2023 (:1783-1784, 1871-1883): the same words in all three editions.
_INTEREST_KINDS = {"nominee": "Nominee Distribution", "accrued_interest": "Accrued Interest",
                   "oid": "OID Adjustment", "abp": "ABP Adjustment",
                   "savings_bond_previously_reported": "U.S. Savings Bond Interest Previously Reported",
                   "frozen_deposits": "Frozen Deposits"}
_PUB550_KINDS = ("savings_bond_previously_reported", "frozen_deposits")
# OID and ABP are per bond: "no reduction ... is permitted on Schedule B for the bond" (i1040sb, OID and Amortizable
# bond premium), so the entry must name its line 1 payer and the per-payer cap always runs.
_PER_BOND_KINDS = ("oid", "abp")
_DIVIDEND_KINDS = {"nominee": "Nominee Distribution"}
# A text amount: digits, optional comma thousands groups, an optional "$", a dot before the cents.
_AMOUNT_RE = re.compile(r"^-?\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$")
# Pub 550, How To Report Dividend Income, Qualified dividends (2025 edition, irs-prior_p550--2025.txt:2541-2548, right
# column; the same words in --2024.txt:2591-2595 and --2023.txt:2448-2453).
_PUB550_BOX_1B = "\"The amount in Form 1099-DIV, box 1b is already included in box 1a\""
_PUB550_NOMINEE_Q = "\"Qualified dividends you received as a nominee\""
# Pub 550, How To Report Amortization (Taxable Bonds), "Bond premium amortization more than interest" (2025 edition,
# irs-prior_p550--2025.txt:3789-3792; the same words in --2024.txt:3780-3783 and --2023.txt:3600-3603). The sentence
# ends with the Schedule A line, which is not quoted here (P-015: no typed line numbers).
_PUB550_ABP_EXCESS = ("\"If the amount of your bond premium amortization for an accrual period is more than the "
                      "qualified stated interest for the period, you can include the difference in Other Itemized "
                      "Deductions on Schedule A (Form 1040)\"")
_TAX_EXEMPT_KINDS = ("bond_premium", "acquisition_premium")
_INTEREST_KEYS = {"payer", "amount", "source", "seller_financed", "buyer_identified", "allow_identical"}
_DIVIDEND_KEYS = {"payer", "amount", "qualified", "source", "allow_identical"}
_TAX_EXEMPT_KEYS = {"payer", "amount", "source", "allow_identical"}
_WHO_MUST_FILE_KINDS = ("nominee", "accrued_interest", "oid", "abp")   # the kinds that are a who-must-file bullet
_FOREIGN_KEYS = {"has_interest_or_signature_authority", "fincen_114_required", "countries"}
_ROW_RE = re.compile(r"^(interest|dividend)_(\d+)\.(payer|amount)$")

# The instructions' "Use Schedule B (Form 1040) if any of the following applies" list, verbatim (2023-2026).
_WHO_MUST_FILE = {
    "over_1500": "You had over $1,500 of taxable interest or ordinary dividends.",
    "seller_financed": "You received interest from a seller-financed mortgage and the buyer used the property as a "
                       "personal residence.",
    "accrued_interest": "You have accrued interest from a bond.",
    "oid": "You are reporting original issue discount (OID) of less than the amount shown on Form 1099-OID.",
    "abp": "You are reporting interest income of less than the amount shown on a Form 1099 due to amortizable bond "
           "premium.",
    "savings_bonds": "You are claiming the exclusion of interest from series EE or I U.S. savings bonds issued after "
                     "1989.",
    "nominee": "You received interest or ordinary dividends as a nominee.",
    "foreign": "You had a financial interest in, or signature authority over, a financial account in a foreign country "
               "or you received a distribution from, or were a grantor of, or transferor to, a foreign trust.",
}

# Per-year words of the instructions (irs-prior/i1040sb--<year>.pdf, read 2026-12-17).
_FBAR_PENALTY = {
    2023: "a civil penalty up to $10,000 ... a civil penalty equal to the greater of $100,000 or 50% of the balance in "
          "the account at the time of the violation",
    2024: "a civil penalty up to $10,000 ... a civil penalty equal to the greater of $100,000 or 50% of the balance in "
          "the account at the time of the violation",
    2025: "a civil penalty up to $10,000 ... a civil penalty equal to the greater of $100,000 or 50% of the balance in "
          "the account at the time of the violation",
    2026: "a civil penalty up to $16,536 ... a civil penalty up to the greater of $165,353 or 50% of the balance in "
          "the account at the time of the violation ... The civil penalty amounts listed are subject to adjustment "
          "for inflation",
}
_FORM_3520A_DUE = {2023: "March 15, 2024", 2024: "March 17, 2025", 2025: "March 16, 2026", 2026: "March 15, 2027"}
# OID / ABP when the payer already netted the amount: 2023 "may be needed" / "is needed"; 2024-2026 "is permitted".
_NET_REDUCTION = {2023: ("may be needed", "is needed")}
# The CAUTION "The market discount on a tax-exempt bond is taxable interest income and not tax-exempt interest" is
# printed from the 2024 edition on (absent from i1040sb--2023).
_MARKET_DISCOUNT_CAUTION = frozenset({2024, 2025, 2026})


class StatementRow(BaseModel):
    """One row of an attached statement: a payer and its amount (line 1 / 5 format), or a 7b country."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(description="The payer's name (line 1 / line 5) or the country (line 7b).")
    amount: int | None = Field(default=None, description="The row's whole-dollar amount (None for a 7b country).")
    source: str | None = Field(default=None, description="The caller's provenance for the row.")


class ScheduleBStatement(BaseModel):
    """A statement attached because the rows do not fit the face."""

    model_config = ConfigDict(extra="forbid")

    line: str = Field(description="The Schedule B line it continues: '1', '5' or '7b'.")
    face_row: str = Field(description="The sched_b pack key that reads 'See attached statement'.")
    title: str
    rows: list[StatementRow]
    total: int | None = Field(description="The total shown on the face row (None for 7b).")
    text: str = Field(description="The statement as it is attached, headed [NAME] [SSN].")


class ScheduleBResult(BaseModel):
    """Result of :func:`schedule_b`: Schedule B (Form 1040), every row and line."""

    model_config = ConfigDict(extra="forbid")

    taxable_interest: int = Field(description="Line 4: goes to Form 1040 (form_lines f1040.taxable_interest).")
    ordinary_dividends: int = Field(description="Line 6: goes to Form 1040 (form_lines f1040.ordinary_dividends).")
    tax_exempt_interest: int = Field(description="Net tax-exempt interest for Form 1040 (f1040.tax_exempt_interest); "
                                                 "never on Schedule B.")
    qualified_dividends: int = Field(description="Form 1099-DIV box 1b less any received as a nominee, added with "
                                                 "cents and rounded once (f1040.qualified_dividends).")
    schedule_b_required: bool = Field(description="True when any bullet of the instructions' 'Use Schedule B ... if "
                                                  "any of the following applies' list applies.")
    schedule_b_reasons: list[str] = Field(description="The bullets that apply, verbatim, with the figures; plus Pub 550's "
                                                      "layout when a Pub 550 subtraction is below the subtotal.")
    part_iii_required: bool = Field(description="The face: Part III must be completed (over $1,500 of taxable interest "
                                                "or ordinary dividends, a foreign account, or a foreign trust).")
    rows_per_part: dict[str, int] = Field(description="Rows on the face, read off the year's sched_b pack: "
                                                      "{'interest': line 1 rows, 'dividends': line 5 rows}.")
    lines: dict[str, int | str | bool] = Field(description="Every line to fill, keyed by the sched_b pack's own keys "
                                                           "(rows, totals, Part III boxes and 7b). Pass to fill_form("
                                                           "form='sched_b') with the name and identifying_number.")
    independent: dict[str, int] = Field(description="The money lines of `lines` (the rows included): verify_form's "
                                                    "`independent` for the sched_b pack.")
    statements: list[ScheduleBStatement] = Field(default_factory=list)
    destinations: dict[str, int] = Field(description="Keyed by form_lines role: f1040.taxable_interest, "
                                                     "f1040.ordinary_dividends, f1040.tax_exempt_interest, "
                                                     "f1040.qualified_dividends.")
    sources: dict[str, list[str]] = Field(description="Per money line and destination, the sources it adds.")
    confirm: list[str] = Field(default_factory=list, description="Facts the filer must confirm before filing.")
    inputs: dict[str, Any]
    work: str
    citation: Citation
    citations: list[Citation]


# ── parsing helpers ─────────────────────────────────────────────────────────────────────────────────────────────────


def _refuse(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text} No number is given here.")


def _amount(value: Any, name: str) -> Decimal:
    """A Decimal amount. A text amount must be well formed (``_AMOUNT_RE``): a comma only between thousands groups and
    a dot only before the cents, so "1.234,56", "12,34.50" or "1e3" is never read as some other number."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} must be a number, not {value!r}")
    if isinstance(value, str):
        text = value.strip()
        if not _AMOUNT_RE.match(text):
            raise ValueError(f"{name} is not a well-formed amount: '{value}' (digits, optional comma thousands groups, "
                             f"a dot before cents, e.g. 1,234.56)")
        return Decimal(text.replace(",", "").replace("$", ""))
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name} must be a number, got {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return number


def _positive_in(value: Any, name: str) -> Decimal:
    """An amount the instructions give as a positive figure (a payer's amount, a subtraction): negative is REFUSED."""
    amount = _amount(value, name)
    if amount < 0:
        raise _refuse(f"{name} is {value!r}, a negative amount where the instructions give none (a subtraction is "
                      f"passed as the positive amount subtracted; a loss of interest is not entered on Schedule B).")
    return amount


def _dollars(value: Decimal | int) -> int:
    """IRS whole-dollar rounding: 50 cents or more rounds away from zero."""
    from taxfill_core.verify import irs_round  # noqa: PLC0415

    return irs_round(value)


def _fmt(n: int) -> str:
    return f"-${-n:,}" if n < 0 else f"${n:,}"


def _cents(d: Decimal) -> str:
    return f"-${-d:,.2f}" if d < 0 else f"${d:,.2f}"


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _text(value: Any, name: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text, got {value!r}")
    return " ".join(value.split())


def _flag(value: Any, name: str) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be true or false, got {value!r}")
    return value


class _Row:
    """One payer row as given (cents kept) with its whole-dollar amount."""

    __slots__ = ("allow_identical", "amount", "buyer_identified", "exact", "index", "payer", "qualified",
                 "qualified_given", "seller_financed", "source")

    def __init__(self, index: int, payer: str, exact: Decimal, source: str) -> None:
        self.index = index
        self.payer = payer
        self.exact = exact
        self.amount = _dollars(exact)
        self.source = source
        self.seller_financed = False
        self.buyer_identified = False
        self.allow_identical = False
        self.qualified = Decimal(0)
        self.qualified_given = False


def _who(row: _Row) -> str:
    """A row's payer for a message (a tax-exempt row may have none)."""
    return row.payer or "no payer"


def _rows(items: Any, name: str, keys: set[str], *, payer_required: bool = True) -> list[_Row]:
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        raise ValueError(f"{name} must be a list of mappings, got {items!r}")
    out: list[_Row] = []
    for i, item in enumerate(items):
        where = f"{name}[{i}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be a mapping {{{', '.join(sorted(keys))}}}, got {item!r}")
        unknown = set(item) - keys
        if unknown:
            raise ValueError(f"{where} has unknown keys {sorted(unknown)}; use {', '.join(sorted(keys))}")
        if "amount" not in item:
            raise ValueError(f"{where} needs an 'amount'")
        payer = _text(item.get("payer"), f"{where}.payer")
        if not payer and payer_required:
            raise _refuse(f"{where} has no payer name: the instructions say \"List each payer's name and the amount\" "
                          f"(a brokerage firm's statement is listed under the firm's name).")
        source = _text(item.get("source"), f"{where}.source")
        if not source:
            raise _refuse(f"{where} ({payer or 'no payer'}) has no source: every row carries its provenance (e.g. "
                          f"\"Fictional Bank 1099-INT 2025, box 1\") so a re-imported statement can be told from a "
                          f"second payment.")
        row = _Row(i, payer, _positive_in(item["amount"], f"{where}.amount"), source)
        row.allow_identical = _flag(item.get("allow_identical"), f"{where}.allow_identical")
        out.append(row)
    return out


def _refuse_identical(rows: list[_Row], name: str, extra: Any = None) -> list[str]:
    """REFUSE two rows equal in payer, amount and source (and ``extra``) unless both carry allow_identical; return the
    rows the caller confirmed as separate payments (for ``confirm``)."""
    seen: dict[tuple, _Row] = {}
    allowed: list[str] = []
    for row in rows:
        key = (_norm(row.payer), row.exact, _norm(row.source), extra(row) if extra else None)
        first = seen.get(key)
        if first is None:
            seen[key] = row
            continue
        if not (first.allow_identical and row.allow_identical):
            raise _refuse(
                f"{name}[{first.index}] and {name}[{row.index}] are identical ({_who(row)}, {_cents(row.exact)}, "
                f"source {row.source!r}): a statement imported twice would count the income twice. If they are two "
                f"separate payments, pass allow_identical=true on both rows.")
        allowed.append(f"{name}[{first.index}] and {name}[{row.index}] ({_who(row)}, {_cents(row.exact)})")
    return allowed


# ── the year's pack ────────────────────────────────────────────────────────────────────────────────────────────────


def _load_pack(year: int):
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / FORM_KEY / "pack.yaml"
    if not path.is_file():
        raise _refuse(f"no Schedule B pack ships for {year}, so its rows have no keys.")
    return load_pack(path)


def _capacity(pack, part: str) -> int:
    """How many line 1 (``interest``) or line 5 (``dividend``) rows the face prints: the run interest_1..N of the pack
    with both a payer and an amount field."""
    have: dict[int, set[str]] = {}
    for field in pack.fields:
        m = _ROW_RE.match(field.line)
        if m and m.group(1) == part:
            have.setdefault(int(m.group(2)), set()).add(m.group(3))
    n = 0
    while have.get(n + 1) == {"payer", "amount"}:
        n += 1
    return n


class _Unmeasured:
    """A cached blank whose widgets could not be measured (the error kept for ``confirm``)."""

    __slots__ = ("error",)

    def __init__(self, error: str) -> None:
        self.error = error


_MEASURED: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, list] | _Unmeasured] = {}


def _boxes(source_url: str, sha256: str, names: tuple[tuple[str, str], ...]) -> dict[str, list] | _Unmeasured | None:
    """The widgets of the text lines ``names`` ((line, qualified field name), ...) on the pinned blank, measured as
    fill_form measures them; None when the blank is not cached (nothing is downloaded here), an :class:`_Unmeasured`
    with the error when it is cached but could not be measured. A cached file's result (measured or not) is kept per
    file; an absent one is looked up again on the next call (fetch_blank may have warmed it since)."""
    from taxfill_core.fetch import cached_blank_path  # noqa: PLC0415

    path = cached_blank_path(source_url, sha256)
    if path is None:
        return None
    key = (str(path), names)
    if key not in _MEASURED:
        try:
            from pypdf import PdfWriter  # noqa: PLC0415

            from taxfill_core.filler import _mirror_boxes  # noqa: PLC0415

            boxes = _mirror_boxes(PdfWriter(clone_from=str(path)), {q for _, q in names})
        except Exception as exc:  # noqa: BLE001 — an unreadable blank: measure nothing, and say why
            _MEASURED[key] = _Unmeasured(f"{type(exc).__name__}: {exc}")
        else:
            _MEASURED[key] = {line: boxes.get(q, []) for line, q in names}
    return _MEASURED[key]


class _Fit:
    """Whether a text fits its sched_b box: measured on the cached blank, or unknown (None) without it."""

    def __init__(self, pack) -> None:
        from taxfill_core.verify import qualified_field_name  # noqa: PLC0415

        names = tuple((f.line, qualified_field_name(pack, f)) for f in pack.fields
                      if f.type == "text" and (f.line.endswith(".payer") or f.line in ("7b", "7b.continued")))
        found = _boxes(pack.source_url, pack.pdf_sha256, names)
        self.error = found.error if isinstance(found, _Unmeasured) else None
        self.boxes = found if isinstance(found, dict) else None

    @property
    def measured(self) -> bool:
        return self.boxes is not None

    def __call__(self, line: str, text: str) -> tuple[bool | None, str]:
        if self.boxes is None:
            return None, (f"the blank is cached but could not be measured ({self.error})" if self.error
                          else "the blank is not cached")
        from taxfill_core.textfit import fit  # noqa: PLC0415

        result = fit(text, self.boxes.get(line, []))
        return result.fits, result.detail


# ── the op ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def schedule_b(
    year: int = 2025,
    filing_status: str | None = None,
    interest: list[dict[str, Any]] | None = None,
    interest_adjustments: list[dict[str, Any]] | None = None,
    excludable_savings_bond_interest: Any = None,
    tax_exempt_interest: list[dict[str, Any]] | None = None,
    tax_exempt_adjustments: list[dict[str, Any]] | None = None,
    dividends: list[dict[str, Any]] | None = None,
    dividend_adjustments: list[dict[str, Any]] | None = None,
    foreign_accounts: dict[str, Any] | None = None,
    foreign_trust: bool | None = None,
    knowledge_dir: str | Path | None = None,
) -> ScheduleBResult:
    """Schedule B (Form 1040), line by line. See the module docstring for the rules and their sources.

    Args:
        year: 2023-2026 (2026: the final face and instructions; the year's knowledge pack is planning-only).
        filing_status: needed when line 3 is used (Form 8815 bars a separate return).
        interest: [{payer, amount, source, seller_financed?, buyer_identified?, allow_identical?}] — one row per
            Form 1099-INT / 1099-OID (box 1 / box 8 as reported, nominee and accrued amounts included) or other
            taxable interest. ``seller_financed``: interest the buyer paid on a seller-financed mortgage of property
            the buyer used as a personal residence (listed first); it needs ``buyer_identified`` true, the caller's
            confirmation that ``payer`` carries the buyer's name, address and SSN as the face asks.
        interest_adjustments: [{kind: nominee | accrued_interest | oid | abp | savings_bond_previously_reported |
            frozen_deposits, amount, payer?, source?}] — positive amounts (0 is REFUSED), subtracted under the
            Subtotal row. ``payer`` names the line 1 payer it belongs to: optional, but REQUIRED for oid and abp.
        excludable_savings_bond_interest: Form 8815's "Excludable savings bond interest" -> line 3 (a number, or
            {amount, source}).
        tax_exempt_interest: [{payer?, amount, source, allow_identical?}] — 1099-INT box 8, 1099-OID box 2 / 11,
            1099-DIV box 12.
        tax_exempt_adjustments: [{kind: bond_premium | acquisition_premium, amount, source?}] (0 is REFUSED).
        dividends: [{payer, amount, qualified?, source, allow_identical?}] — 1099-DIV box 1a and its box 1b.
        dividend_adjustments: [{kind: nominee, amount, qualified, payer?, source?}] — ``qualified`` is the box 1b
            part of the nominee amount (0 when none); Pub 550 keeps it off the qualified dividends line.
        foreign_accounts: REQUIRED {has_interest_or_signature_authority, fincen_114_required?, countries?}.
        foreign_trust: REQUIRED (line 8): a distribution from, or grantor of, or transferor to, a foreign trust.
        allow_identical (on a row): the caller confirms a row identical to another (payer, amount, source) is a
            separate payment; without it on both rows the pair is REFUSED as a re-import.
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int tax year, got {year!r}")
    if year not in YEARS:
        raise _refuse(f"the op ships for TY{YEARS[0]}-{YEARS[-1]}, whose Schedule B faces and instructions were read; "
                      f"{year} was not.")
    if filing_status is not None and filing_status not in _STATUSES:
        raise ValueError(f"unknown filing_status {filing_status!r} — use one of: {', '.join(_STATUSES)}")
    try:
        kpack = load_knowledge("federal", year, base_dir=knowledge_dir)
    except FileNotFoundError:
        raise _refuse(f"there is no federal knowledge pack for {year}.") from None
    try:  # every Form 1040 line the result names must be on the year's face (P-015): checked before any arithmetic
        for role in ("f1040.taxable_interest", "f1040.ordinary_dividends", "f1040.tax_exempt_interest",
                     "f1040.qualified_dividends"):
            form_line(kpack, role)
    except FormLineError as exc:
        raise _refuse(str(exc)) from None
    pack = _load_pack(year)
    cap = {"interest": _capacity(pack, "interest"), "dividends": _capacity(pack, "dividend")}
    if not cap["interest"] or not cap["dividends"]:
        raise _refuse(f"the {year} sched_b pack has no interest_N / dividend_N rows to fill.")
    measure = _Fit(pack)

    # ── Part III first: never guessed ─────────────────────────────────────────
    if foreign_accounts is None:
        raise _refuse(
            f"foreign_accounts is missing. Line 7a asks \"At any time during {year}, did you have a financial interest "
            f"in or signature authority over a financial account (such as a bank account, securities account, or "
            f"brokerage account) located in a foreign country?\" and Part III is never guessed. Pass "
            f"{{has_interest_or_signature_authority: true|false, fincen_114_required?, countries?}}.")
    if not isinstance(foreign_accounts, dict):
        raise ValueError(f"foreign_accounts must be a mapping {{{', '.join(sorted(_FOREIGN_KEYS))}}}, got "
                         f"{foreign_accounts!r}")
    unknown = set(foreign_accounts) - _FOREIGN_KEYS
    if unknown:
        raise ValueError(f"foreign_accounts has unknown keys {sorted(unknown)}; use {', '.join(sorted(_FOREIGN_KEYS))}")
    has_foreign = foreign_accounts.get("has_interest_or_signature_authority")
    if has_foreign is None:
        raise _refuse("foreign_accounts.has_interest_or_signature_authority is missing: line 7a's first question is "
                      "never defaulted.")
    if not isinstance(has_foreign, bool):
        raise ValueError(f"foreign_accounts.has_interest_or_signature_authority must be true or false, got "
                         f"{has_foreign!r}")
    fincen = foreign_accounts.get("fincen_114_required")
    if fincen is not None and not isinstance(fincen, bool):
        raise ValueError(f"foreign_accounts.fincen_114_required must be true or false, got {fincen!r}")
    raw_countries = foreign_accounts.get("countries")
    if raw_countries is None:
        raw_countries = []
    elif isinstance(raw_countries, str):
        raw_countries = [raw_countries]
    if not isinstance(raw_countries, (list, tuple)):
        raise ValueError(f"foreign_accounts.countries must be a list of country names, got {raw_countries!r}")
    countries: list[str] = []
    for i, c in enumerate(raw_countries):
        name = _text(c, f"foreign_accounts.countries[{i}]")
        if name and _norm(name) not in {_norm(x) for x in countries}:
            countries.append(name)
    if has_foreign and fincen is None:
        raise _refuse("line 7a is \"Yes\" but fincen_114_required is missing: the face then asks \"If \"Yes,\" are you "
                      "required to file FinCEN Form 114, Report of Foreign Bank and Financial Accounts (FBAR), to "
                      "report that financial interest or signature authority?\" (see FinCEN Form 114 and its "
                      "instructions at FINCEN.gov). It is never defaulted.")
    if has_foreign and fincen and not countries:
        raise _refuse("FinCEN Form 114 is required but no country is given: line 7b, \"If you are required to file "
                      "FinCEN Form 114, list the name(s) of the foreign country(ies) where the financial account(s) is "
                      "(are) located\". Pass foreign_accounts.countries.")
    if not has_foreign and fincen:
        raise _refuse("fincen_114_required is true but line 7a's answer is \"No\": the FinCEN question is asked only "
                      "\"If \"Yes,\"\" and FinCEN Form 114 reports a financial interest in or signature authority "
                      "over a foreign account. Correct one of the two answers.")
    if not has_foreign and countries:
        raise _refuse(f"countries ({', '.join(countries)}) are given but line 7a's answer is \"No\" (no financial "
                      f"interest in or signature authority over a foreign account). Correct one of the two.")
    if foreign_trust is None:
        raise _refuse(f"foreign_trust is missing. Line 8 asks \"During {year}, did you receive a distribution from, or "
                      f"were you the grantor of, or transferor to, a foreign trust?\" and is never defaulted.")
    if not isinstance(foreign_trust, bool):
        raise ValueError(f"foreign_trust must be true or false, got {foreign_trust!r}")

    # ── Part I rows ───────────────────────────────────────────────────────────
    confirm: list[str] = []
    i_rows = _rows(interest, "interest", _INTEREST_KEYS)
    for row, item in zip(i_rows, interest or [], strict=True):
        row.seller_financed = _flag(item.get("seller_financed"), f"interest[{row.index}].seller_financed")
        row.buyer_identified = _flag(item.get("buyer_identified"), f"interest[{row.index}].buyer_identified")
        if row.seller_financed and not row.buyer_identified:
            raise _refuse(
                f"interest[{row.index}] ({row.payer}) is seller-financed mortgage interest without buyer_identified. "
                f"The face: \"If any interest is from a seller-financed mortgage and the buyer used the property as a "
                f"personal residence, see the instructions and list this interest first. Also show that buyer's "
                f"social security number and address\"; the instructions: \"Be sure to show the buyer's name, "
                f"address, and SSN\". Put them in the payer text and pass buyer_identified=true.")
    identical = _refuse_identical(i_rows, "interest", lambda r: r.seller_financed)
    # Seller-financed interest is listed first; the rest keep the caller's order.
    i_rows = [r for r in i_rows if r.seller_financed] + [r for r in i_rows if not r.seller_financed]
    interest_exact = sum((r.exact for r in i_rows), Decimal(0))

    i_adjust = _adjustments(interest_adjustments, "interest_adjustments", _INTEREST_KINDS, i_rows, dividends=False)
    # The subtractions against the interest listed, with cents: an excess here is in the input, not the rounding.
    i_taken = sum((a["exact"] for a in i_adjust), Decimal(0))
    if i_taken > interest_exact:
        raise _refuse(
            f"the subtractions under line 1 ({_fmt(_rounded_kinds(i_adjust))}) are more than the subtotal of the "
            f"interest listed ({_fmt(sum(r.amount for r in i_rows))}); with cents, {_cents(i_taken)} against "
            f"{_cents(interest_exact)}. The instructions subtract them \"from the subtotal\": the amounts they remove "
            f"must first be reported on line 1 (\"report the total on line 1\").")
    d_rows = _rows(dividends, "dividends", _DIVIDEND_KEYS)
    for row, item in zip(d_rows, dividends or [], strict=True):
        if item.get("qualified") is not None:
            row.qualified = _positive_in(item["qualified"], f"dividends[{row.index}].qualified")
            row.qualified_given = True
            if row.qualified > row.exact:
                raise _refuse(f"dividends[{row.index}] ({row.payer}): qualified dividends {_cents(row.qualified)} are "
                              f"more than the ordinary dividends {_cents(row.exact)}. Form 1099-DIV box 1b is part of "
                              f"box 1a, never more.")
    identical += _refuse_identical(d_rows, "dividends", lambda r: r.qualified)
    d_adjust = _adjustments(dividend_adjustments, "dividend_adjustments", _DIVIDEND_KINDS, d_rows, dividends=True)
    d_exact = sum((r.exact for r in d_rows), Decimal(0))
    d_taken = sum((a["exact"] for a in d_adjust), Decimal(0))
    if d_taken > d_exact:
        raise _refuse(
            f"the nominee subtraction under line 5 ({_fmt(_rounded_kinds(d_adjust))}) is more than the subtotal of the "
            f"dividends listed ({_fmt(sum(r.amount for r in d_rows))}); with cents, {_cents(d_taken)} against "
            f"{_cents(d_exact)}. The instructions subtract it \"from the subtotal\": the dividends received as a "
            f"nominee must first be reported on line 5.")
    # The nominee rows split into box 1b and the rest, as the dividends listed do (Pub 550: box 1b is part of box 1a;
    # the nominee's box 1b part leaves the qualified dividends). Per named payer in _adjustments; here on the totals,
    # which is the test for nominee rows that name no payer.
    q_listed = sum((r.qualified for r in d_rows), Decimal(0))
    q_nominee = sum((a["qualified"] for a in d_adjust), Decimal(0))
    if q_nominee > q_listed:
        raise _refuse(f"the qualified dividends received as a nominee ({_cents(q_nominee)}) are more than the "
                      f"qualified dividends listed ({_cents(q_listed)}). Pub 550: {_PUB550_BOX_1B}, and the nominee's "
                      f"box 1b part ({_PUB550_NOMINEE_Q}) comes out of the box 1b listed.")
    if d_taken - q_nominee > d_exact - q_listed:
        raise _refuse(
            f"the nominee rows' non-qualified part, {_cents(d_taken - q_nominee)} (amount {_cents(d_taken)} less "
            f"qualified {_cents(q_nominee)}), is more than the non-qualified dividends listed, "
            f"{_cents(d_exact - q_listed)} (box 1a {_cents(d_exact)} less box 1b {_cents(q_listed)}), so the "
            f"qualified dividends left would be more than the ordinary dividends left. Pub 550: {_PUB550_BOX_1B}; only "
            f"the nominee's own box 1b part ({_PUB550_NOMINEE_Q}) leaves the qualified dividends. Pass each nominee "
            f"row's qualified as its share of box 1b.")

    # ── lay out the two parts ─────────────────────────────────────────────────
    lines: dict[str, int | str | bool] = {}
    sources: dict[str, list[str]] = {}
    statements: list[ScheduleBStatement] = []
    rounding: list[str] = []   # confirm entries for the figures capped because each row is rounded on its own
    i_layout = _lay_out(year, "interest", cap["interest"], i_rows, i_adjust, _INTEREST_KINDS, lines, sources,
                        statements)
    d_layout = _lay_out(year, "dividend", cap["dividends"], d_rows, d_adjust, _DIVIDEND_KINDS, lines, sources,
                        statements)
    rounding += [x for x in (i_layout["capped"], d_layout["capped"]) if x]

    # Line 2 = the rows as entered: the subtotal less each subtraction row (never below 0: an excess with cents is
    # refused above, and one from rounding alone is capped in _lay_out).
    line2 = i_layout["total"]
    line2_exact = interest_exact - i_taken

    # Line 3 (Form 8815).
    line3 = 0
    line3_exact = Decimal(0)
    line3_source: str | None = None
    line3_echo: dict[str, Any] | None = None
    if excludable_savings_bond_interest is not None:
        raw3 = excludable_savings_bond_interest
        if isinstance(raw3, dict):
            unknown = set(raw3) - {"amount", "source"}
            if unknown or "amount" not in raw3:
                raise ValueError(f"excludable_savings_bond_interest must be a number or {{amount, source}}, got "
                                 f"{raw3!r}")
            line3_source = _text(raw3.get("source"), "excludable_savings_bond_interest.source") or None
            raw3 = raw3["amount"]
        line3_exact = _positive_in(raw3, "excludable_savings_bond_interest")
        line3 = _dollars(line3_exact)
        line3_echo = {"amount": str(line3_exact), "source": line3_source}
    line3_claimed = line3
    if line3:
        if filing_status is None:
            raise _refuse("line 3 (Form 8815's excludable savings bond interest) needs filing_status: Form 8815's Who "
                          "Can Take the Exclusion, \"3. Your filing status is any status except married filing "
                          "separately\".")
        if filing_status == _MFS:
            raise _refuse("line 3 on a separate return: Form 8815's Who Can Take the Exclusion, \"3. Your filing status "
                          "is any status except married filing separately\". The series EE / I bond interest stays "
                          "taxable on line 1; leave line 3 blank.")
        if line3 > line2 and line3_exact > line2_exact:
            raise _refuse(f"line 3 ({_fmt(line3)}) is more than line 2 ({_fmt(line2)}); with cents, "
                          f"{_cents(line3_exact)} against {_cents(line2_exact)}. Form 8815 excludes part or all of the "
                          f"series EE / I bond interest, which must first be reported on line 1 (\"Include interest "
                          f"from series EE, H, HH, and I U.S. savings bonds\").")
        if line3 > line2:
            # Within line 2 with cents: above it only because each line 1 row is rounded on its own.
            rounding.append(
                f"Line 3 is entered as {_fmt(line2)}, line 2, not {_fmt(line3)} (Form 8815's {_cents(line3_exact)} "
                f"rounded): the {_fmt(line3 - line2)} difference comes only from rounding each line 1 row on its own "
                f"(with cents, line 3's {_cents(line3_exact)} is within line 2's {_cents(line2_exact)}). Line 4 is "
                f"$0. Form 8815 cannot exclude more than the interest on line 2.")
            line3 = line2
    line4 = line2 - line3
    if i_layout["rows"]:
        lines["2"] = line2
        sources["2"] = [r.source for r in i_rows] + [a["source"] for a in i_adjust]
        if line3_claimed:
            lines["3"] = line3
            sources["3"] = [line3_source or "Form 8815"]
        lines["4"] = line4
        sources["4"] = sources["2"] + sources.get("3", [])
    elif line3_claimed:  # unreachable: line 3 above line 2 (0) is refused
        raise _refuse("line 3 without any interest on line 1.")
    line6 = d_layout["total"]
    if d_layout["rows"]:
        lines["6"] = line6
        sources["6"] = [r.source for r in d_rows] + [a["source"] for a in d_adjust]

    # ── qualified dividends and tax-exempt interest (Form 1040 only) ─────────
    q_exact = q_listed - q_nominee
    q_rounded = _dollars(q_exact)
    qualified = q_rounded
    if q_rounded > line6:
        # With cents the qualified dividends are within line 6's (the checks above), so only the rounding differs:
        # line 6 adds rows rounded each, the qualified dividends are added with cents and rounded once.
        qualified = line6
        rounding.append(
            f"Qualified dividends {_cents(q_exact)}, added with cents and rounded once, are {_fmt(q_rounded)}, above "
            f"line 6 ({_fmt(line6)}) only because each line 5 row is rounded on its own: Form 1040 line "
            f"{form_line(kpack, 'f1040.qualified_dividends')} is entered as {_fmt(line6)}, line 6. Box 1b is part of "
            f"box 1a (Pub 550: {_PUB550_BOX_1B}), and e-file treats qualified dividends above ordinary dividends as "
            f"an error.")
    te_rows = _rows(tax_exempt_interest, "tax_exempt_interest", _TAX_EXEMPT_KEYS, payer_required=False)
    identical += _refuse_identical(te_rows, "tax_exempt_interest")
    te_adjust = _tax_exempt_adjustments(tax_exempt_adjustments)
    te_gross = sum((r.exact for r in te_rows), Decimal(0))
    te_premium = sum((a["exact"] for a in te_adjust), Decimal(0))
    if te_premium > te_gross:
        raise _refuse(f"the amortized premium ({_cents(te_premium)}) is more than the tax-exempt interest "
                      f"({_cents(te_gross)}). The instructions report \"the excess of the tax-exempt interest received "
                      f"during the year over the amortized bond premium for the year\" and print no rule for a premium "
                      f"larger than the interest.")
    tax_exempt = _dollars(te_gross - te_premium)

    # ── Part III lines ────────────────────────────────────────────────────────
    lines["7a.yes"], lines["7a.no"] = has_foreign, not has_foreign
    if has_foreign:
        lines["7a.fincen.yes"], lines["7a.fincen.no"] = bool(fincen), not fincen
    on_7b: list[str] = []
    if has_foreign and fincen:
        on_7b = _lay_out_7b(year, countries, measure, lines, statements)
    lines["8.yes"], lines["8.no"] = foreign_trust, not foreign_trust

    # ── who must file ────────────────────────────────────────────────────────
    reasons: list[str] = []
    if line4 > _OVER or line6 > _OVER:
        reasons.append(f"{_WHO_MUST_FILE['over_1500']} Line 4 is {_fmt(line4)}; line 6 is {_fmt(line6)}.")
    if any(r.seller_financed for r in i_rows):
        reasons.append(_WHO_MUST_FILE["seller_financed"])
    kinds = {a["kind"] for a in i_adjust}
    for kind in ("accrued_interest", "oid", "abp"):
        if kind in kinds:
            reasons.append(_WHO_MUST_FILE[kind])
    if line3_claimed:
        reasons.append(f"{_WHO_MUST_FILE['savings_bonds']} Line 3 is {_fmt(line3)}.")
    if "nominee" in kinds or d_adjust:
        reasons.append(_WHO_MUST_FILE["nominee"])
    if has_foreign or foreign_trust:
        reasons.append(_WHO_MUST_FILE["foreign"])
    pub550_labels = " and ".join(f"\"{_INTEREST_KINDS[k]}\"" for k in _PUB550_KINDS if k in kinds)
    if pub550_labels:
        # Not a bullet of the instructions' list, but Pub 550 lays the subtraction out on Schedule B (the full Form
        # 1099-INT amount on line 1, the subtraction below the subtotal): only Schedule B shows why Form 1040's
        # taxable interest is below the Form 1099-INT amount, so it is attached (lead review 2026-12-17).
        reasons.append(f"Pub 550 (not a bullet of the instructions' list) lays out {pub550_labels} on Schedule B: the "
                       f"full Form 1099-INT amount on line 1 and the subtraction below the subtotal, so Schedule B "
                       f"shows why line 4 ({_fmt(line4)}) is below the Form 1099-INT amount.")
    part_iii = line4 > _OVER or line6 > _OVER or has_foreign or foreign_trust

    # ── confirm ──────────────────────────────────────────────────────────────
    confirm += _confirm_entries(year, kpack, i_rows, i_adjust, d_rows, d_adjust, te_rows, te_adjust, line3_claimed,
                                has_foreign, bool(fincen), countries, foreign_trust, statements, identical, qualified)
    confirm += rounding
    if not reasons:
        confirm.append(
            f"Schedule B is not required (no bullet of the instructions' \"Use Schedule B (Form 1040) if any of the "
            f"following applies\" list applies): the taxable interest {_fmt(line4)} and the ordinary dividends "
            f"{_fmt(line6)} go on Form 1040 lines {form_line(kpack, 'f1040.taxable_interest')} and "
            f"{form_line(kpack, 'f1040.ordinary_dividends')} directly; attaching it anyway is harmless.")
    for key, text in sorted(lines.items(), key=lambda kv: kv[0]):
        if isinstance(text, str) and key.endswith(".payer") and text != _STATEMENT:
            fits, detail = measure(key, text)
            if fits is False:
                confirm.append(f"{key} \"{text}\" is wider than its box ({detail}): verify_form's clipping check will "
                               f"fail it. Shorten the payer name (an abbreviation the payer's statement allows) and "
                               f"call again.")
    if not measure.measured and (lines.get("7b") or i_layout["rows"] or d_layout["rows"]):
        if measure.error:
            confirm.append(f"The {year} Schedule B blank is cached but could not be measured ({measure.error}), so "
                           f"whether the payer names and the line 7b countries fit their boxes was not measured (all 7b "
                           f"countries are on its first line): verify_form's clipping check measures them after "
                           f"fill_form.")
        else:
            confirm.append(f"The {year} Schedule B blank is not cached, so whether the payer names and the line 7b "
                           f"countries fit their boxes was not measured (all 7b countries are on its first line): "
                           f"verify_form's clipping check measures them after fill_form. Warm the blank with fetch_blank "
                           f"and call again to lay 7b out over both lines.")
    if year == 2026:
        confirm.append("TY2026: the Schedule B face (Created 6/9/26) and its instructions (Nov 6, 2026) are final, but "
                       "the 2026 federal knowledge pack is planning-only: fill_form and verify_form refuse the year "
                       "outside rehearsal.")

    # ── work ─────────────────────────────────────────────────────────────────
    parts = [f"Schedule B ({year}){', ' + filing_status if filing_status else ''}."]
    if i_layout["rows"]:
        parts.append(f"Part I: {i_layout['text']}; line 2 = {_fmt(line2)}"
                     + (f"; line 3 {_fmt(line3)} (Form 8815)" if line3_claimed else "")
                     + f"; line 4 = {_fmt(line4)}, to Form 1040 or 1040-SR, line "
                     f"{form_line(kpack, 'f1040.taxable_interest')}.")
    if d_layout["rows"]:
        parts.append(f"Part II: {d_layout['text']}; line 6 = {_fmt(line6)}, to Form 1040 or 1040-SR, line "
                     f"{form_line(kpack, 'f1040.ordinary_dividends')}.")
    if d_rows:
        parts.append(f"Qualified dividends (box 1b{' less those received as a nominee' if d_adjust else ''}) "
                     f"{_cents(q_exact)}, added with cents and rounded once: "
                     + (f"{_fmt(q_rounded)}, capped at line 6, {_fmt(qualified)}," if qualified != q_rounded
                        else _fmt(qualified))
                     + f" on Form 1040 line {form_line(kpack, 'f1040.qualified_dividends')}.")
    if te_rows:
        parts.append(f"Tax-exempt interest {_cents(te_gross)}"
                     + (f" less amortized premium {_cents(te_premium)}" if te_adjust else "")
                     + f" = {_fmt(tax_exempt)} on Form 1040 line {form_line(kpack, 'f1040.tax_exempt_interest')}, "
                     f"never on Schedule B.")
    parts.append(
        f"Part III: 7a {'Yes' if has_foreign else 'No'}"
        + (f"; FinCEN Form 114 {'Yes' if fincen else 'No'}" if has_foreign else "")
        + (f"; 7b {', '.join(on_7b)}" if on_7b else "")
        + (f" (and {len(countries) - len(on_7b)} on the attached statement)" if len(on_7b) < len(countries) and fincen
           else "")
        + f"; 8 {'Yes' if foreign_trust else 'No'}"
        + ("" if part_iii else " (Part III answered though the face does not require it)") + ".")
    parts.append("Each payer row is rounded on its own; lines 2 and 6 add the rows as entered.")

    order = {f.line: i for i, f in enumerate(pack.fields)}
    lines = {k: lines[k] for k in sorted(lines, key=lambda k: order[k])}
    independent = {k: v for k, v in lines.items() if isinstance(v, int) and not isinstance(v, bool)}
    destinations = {"f1040.taxable_interest": line4, "f1040.ordinary_dividends": line6,
                    "f1040.tax_exempt_interest": tax_exempt, "f1040.qualified_dividends": qualified}
    sources["f1040.taxable_interest"] = sources.get("4", [])
    sources["f1040.ordinary_dividends"] = sources.get("6", [])
    sources["f1040.tax_exempt_interest"] = [r.source for r in te_rows] + [a["source"] for a in te_adjust]
    sources["f1040.qualified_dividends"] = ([r.source for r in d_rows if r.qualified] +
                                            [a["source"] for a in d_adjust if a["qualified"]])

    # What was given, in the shape it is given in (a replay of `inputs` is the same call).
    inputs = {
        "year": year, "filing_status": filing_status,
        "interest": [{"payer": r.payer, "amount": str(r.exact), "source": r.source,
                      "seller_financed": r.seller_financed, "buyer_identified": r.buyer_identified,
                      "allow_identical": r.allow_identical}
                     for r in sorted(i_rows, key=lambda r: r.index)],
        "interest_adjustments": [{"kind": a["kind"], "amount": str(a["exact"]), "payer": a["payer"],
                                  "source": a["given_source"]} for a in i_adjust],
        "excludable_savings_bond_interest": line3_echo,
        "tax_exempt_interest": [{"payer": r.payer or None, "amount": str(r.exact), "source": r.source,
                                 "allow_identical": r.allow_identical} for r in te_rows],
        "tax_exempt_adjustments": [{"kind": a["kind"], "amount": str(a["exact"]), "source": a["given_source"]}
                                   for a in te_adjust],
        "dividends": [{"payer": r.payer, "amount": str(r.exact), "qualified": str(r.qualified) if r.qualified_given
                       else None, "source": r.source, "allow_identical": r.allow_identical} for r in d_rows],
        "dividend_adjustments": [{"kind": a["kind"], "amount": str(a["exact"]), "qualified": str(a["qualified"]),
                                  "payer": a["payer"], "source": a["given_source"]} for a in d_adjust],
        "foreign_accounts": {"has_interest_or_signature_authority": has_foreign, "fincen_114_required": fincen,
                             "countries": countries},
        "foreign_trust": foreign_trust,
    }
    face = Citation(source=f"Schedule B (Form 1040) {year}, Interest and Ordinary Dividends, Parts I-III",
                    url=f"https://www.irs.gov/pub/irs-prior/f1040sb--{year}.pdf")
    instructions = Citation(
        source=f"Instructions for Schedule B (Form 1040) ({year}): General Instructions (who must use it); Line 1 "
               f"(seller-financed mortgages, nominees, accrued interest, OID, amortizable bond premium, tax-exempt "
               f"interest); Line 3; Line 5; Part III (lines 7a, 7b and 8)",
        url=f"https://www.irs.gov/pub/irs-prior/i1040sb--{year}.pdf")
    citations = [face, instructions]
    if line3_claimed or filing_status == _MFS:
        citations.append(Citation(
            source=f"Form 8815 ({year}), Who Can Take the Exclusion, item 3 (married filing separately)",
            url=(f"https://www.irs.gov/pub/irs-prior/i8815--{year}.pdf" if year >= 2026
                 else f"https://www.irs.gov/pub/irs-prior/f8815--{year}.pdf")))
    pub_year = min(year, 2025)  # the 2026 edition of Pub 550 is not posted; 2025 is the latest read
    if d_rows:
        citations.append(Citation(
            source=f"Pub. 550 ({pub_year}), How To Report Dividend Income, Qualified dividends (\"Do not include any "
                   f"of the following ... Qualified dividends you received as a nominee\"; \"The amount in Form "
                   f"1099-DIV, box 1b is already included in box 1a\")",
            url=f"https://www.irs.gov/pub/irs-prior/p550--{pub_year}.pdf"))
    p550_interest = [section for kind, section in (
        ("savings_bond_previously_reported", "How To Report Interest Income, U.S. savings bond interest previously "
                                             "reported (\"U.S. Savings Bond Interest Previously Reported\")"),
        ("frozen_deposits", "How To Report Interest Income, Frozen deposits (\"Frozen Deposits\")"),
        ("abp", "How To Report Amortization (Taxable Bonds), Bond premium amortization more than interest"),
    ) if kind in kinds]
    if p550_interest:
        citations.append(Citation(source=f"Pub. 550 ({pub_year}), " + "; ".join(p550_interest),
                                  url=f"https://www.irs.gov/pub/irs-prior/p550--{pub_year}.pdf"))
    return ScheduleBResult(
        taxable_interest=line4,
        ordinary_dividends=line6,
        tax_exempt_interest=tax_exempt,
        qualified_dividends=qualified,
        schedule_b_required=bool(reasons),
        schedule_b_reasons=reasons,
        part_iii_required=bool(part_iii),
        rows_per_part=cap,
        lines=lines,
        independent=independent,
        statements=statements,
        destinations=destinations,
        sources=sources,
        confirm=confirm,
        inputs=inputs,
        work=" ".join(parts),
        citation=instructions,
        citations=citations,
    )


# ── the pieces ─────────────────────────────────────────────────────────────────────────────────────────────────────


def _rounded_kinds(adjust: list[dict]) -> int:
    """The subtraction rows' total as entered: each kind added with cents and rounded once."""
    return sum(_dollars(sum((a["exact"] for a in adjust if a["kind"] == kind), Decimal(0)))
               for kind in dict.fromkeys(a["kind"] for a in adjust))


def _adjustments(items: Any, name: str, kinds: dict[str, str], rows: list[_Row], *, dividends: bool) -> list[dict]:
    """The subtraction rows, one per kind in the instructions' order: each kind's amounts added with cents and rounded
    once ("show the total interest you received as a nominee")."""
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        raise ValueError(f"{name} must be a list of mappings, got {items!r}")
    keys = {"kind", "amount", "payer", "source"} | ({"qualified"} if dividends else set())
    by_payer: dict[str, list[_Row]] = {}
    for r in rows:
        by_payer.setdefault(_norm(r.payer), []).append(r)
    listed = "line 5" if dividends else "line 1"
    out: list[dict] = []
    for i, item in enumerate(items):
        where = f"{name}[{i}]"
        if not isinstance(item, dict) or set(item) - keys or "kind" not in item or "amount" not in item:
            raise ValueError(f"{where} must be a mapping {{{', '.join(sorted(keys))}}} with kind and amount, got "
                             f"{item!r}")
        kind = item["kind"]
        if kind not in kinds:
            raise ValueError(f"{where}.kind must be one of {', '.join(kinds)}, got {kind!r}")
        label = kinds[kind]
        exact = _positive_in(item["amount"], f"{where}.amount")
        if exact == 0:
            bullet = (f", and it would add the who-must-file reason \"{_WHO_MUST_FILE[kind].rstrip('.')}\" that "
                      f"does not apply" if kind in _WHO_MUST_FILE_KINDS else "")
            raise _refuse(f"{where} (\"{label}\") has an amount of 0: a $0 row under the subtotal subtracts nothing and "
                          f"prints nothing true{bullet}. Leave the entry out.")
        payer = _text(item.get("payer"), f"{where}.payer")
        if kind in _PER_BOND_KINDS and not payer:
            raise _refuse(f"{where} (\"{label}\") names no payer. The instructions tie it to one bond (\"no reduction "
                          f"... is permitted on Schedule B for the bond\" when its payer already netted it), so it must "
                          f"name the {listed} payer whose Form 1099 reports that bond: it is then capped at that payer's "
                          f"interest and never taken from another payer's.")
        source = _text(item.get("source"), f"{where}.source")
        entry: dict[str, Any] = {"kind": kind, "exact": exact, "payer": payer or None,
                                 "source": source or f"{where} ({label})", "given_source": source or None,
                                 "qualified": Decimal(0)}
        if dividends:
            if item.get("qualified") is None:
                raise _refuse(f"{where} (dividends received as a nominee, {_cents(exact)}) does not say how much of it "
                              f"is qualified (Form 1099-DIV box 1b). Pub 550: \"Do not include any of the following on "
                              f"Form 1040 ... Qualified dividends you received as a nominee\". Pass qualified (0 when "
                              f"none of it is).")
            entry["qualified"] = _positive_in(item["qualified"], f"{where}.qualified")
            if entry["qualified"] > exact:
                raise _refuse(f"{where}: its qualified part {_cents(entry['qualified'])} is more than the nominee "
                              f"amount {_cents(exact)}.")
        if payer and not by_payer.get(_norm(payer)):
            raise _refuse(f"{where} names payer {payer!r}, which is not on {listed}: the instructions report the "
                          f"payer's total on {listed} first (\"report the total on {listed}\") and subtract below "
                          f"the subtotal.")
        out.append(entry)
    for payer_key in dict.fromkeys(_norm(a["payer"]) for a in out if a["payer"]):
        mine = by_payer[payer_key]
        named = [a for a in out if a["payer"] and _norm(a["payer"]) == payer_key]
        has = sum((r.exact for r in mine), Decimal(0))
        abp = sum((a["exact"] for a in named if a["kind"] == "abp"), Decimal(0))
        if abp > has:
            raise _refuse(
                f"the ABP Adjustment naming {mine[0].payer} ({_cents(abp)}) is more than that payer's interest listed "
                f"({_cents(has)}). It subtracts premium only up to the bond's interest; Pub 550, Bond premium "
                f"amortization more than interest: {_PUB550_ABP_EXCESS}. \"But your deduction is limited to the amount "
                f"by which your total interest inclusions on the bond in prior accrual periods is more than your total "
                f"bond premium deductions on the bond in prior periods.\" Enter as abp at most the bond's interest; "
                f"the difference is not a Schedule B entry.")
        taken = sum((a["exact"] for a in named), Decimal(0))
        if taken > has:
            raise _refuse(f"the subtractions naming {mine[0].payer} ({_cents(taken)}) are more than that payer's "
                          f"amount listed ({_cents(has)}).")
        if dividends:
            q_taken = sum((a["qualified"] for a in named), Decimal(0))
            q_has = sum((r.qualified for r in mine), Decimal(0))
            if q_taken > q_has:
                raise _refuse(f"the qualified dividends received as a nominee from {mine[0].payer} "
                              f"({_cents(q_taken)}) are more than that payer's qualified dividends ({_cents(q_has)}). "
                              f"Pub 550: {_PUB550_BOX_1B}, and the nominee's box 1b part ({_PUB550_NOMINEE_Q}) comes "
                              f"out of that payer's box 1b.")
            if taken - q_taken > has - q_has:
                raise _refuse(
                    f"the nominee's non-qualified part from {mine[0].payer}, {_cents(taken - q_taken)} (amount "
                    f"{_cents(taken)} less qualified {_cents(q_taken)}), is more than that payer's non-qualified "
                    f"dividends, {_cents(has - q_has)} (box 1a {_cents(has)} less box 1b {_cents(q_has)}), so the "
                    f"qualified dividends left would be more than the ordinary dividends left. Pub 550: "
                    f"{_PUB550_BOX_1B}; only the nominee's own box 1b part ({_PUB550_NOMINEE_Q}) leaves the qualified "
                    f"dividends. Pass the nominee's qualified as its share of that payer's box 1b.")
    return out


def _tax_exempt_adjustments(items: Any) -> list[dict]:
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        raise ValueError(f"tax_exempt_adjustments must be a list of mappings, got {items!r}")
    out = []
    for i, item in enumerate(items):
        where = f"tax_exempt_adjustments[{i}]"
        if not isinstance(item, dict) or set(item) - {"kind", "amount", "source"} or "kind" not in item \
                or "amount" not in item:
            raise ValueError(f"{where} must be a mapping {{kind, amount, source?}}, got {item!r}")
        if item["kind"] not in _TAX_EXEMPT_KINDS:
            raise ValueError(f"{where}.kind must be one of {', '.join(_TAX_EXEMPT_KINDS)}, got {item['kind']!r}")
        exact = _positive_in(item["amount"], f"{where}.amount")
        if exact == 0:
            raise _refuse(f"{where} ({item['kind']}) has an amount of 0: a premium of $0 subtracts nothing from the "
                          f"tax-exempt interest. Leave the entry out.")
        source = _text(item.get("source"), f"{where}.source")
        out.append({"kind": item["kind"], "exact": exact, "source": source or f"{where} ({item['kind']})",
                    "given_source": source or None})
    return out


def _lay_out(year: int, part: str, capacity: int, rows: list[_Row], adjust: list[dict], kinds: dict[str, str],
             lines: dict[str, int | str | bool], sources: dict[str, list[str]],
             statements: list[ScheduleBStatement]) -> dict[str, Any]:
    """Fill line 1 (``interest``) or line 5 (``dividend``): the payer rows, a statement row when they do not fit, the
    Subtotal row and one subtraction row per kind (negative). Returns the totals, a sentence for ``work`` and, when
    the rows had to be capped at the Subtotal, a ``confirm`` entry (``capped``).

    The caller has refused subtractions above the payer rows with cents, so subtraction rows (each kind rounded once)
    above the Subtotal (payer rows rounded each) come from rounding alone: the largest row is reduced by the excess
    (the next largest after it if one row is not enough), and line 2 / 6 is $0."""
    out: dict[str, Any] = {"rows": bool(rows), "total": 0, "subtotal": 0, "subtracted": 0, "text": "", "capped": None}
    if not rows and not adjust:
        return out
    trailer = [(kind, label) for kind, label in kinds.items() if any(a["kind"] == kind for a in adjust)]
    block = (1 + len(trailer)) if trailer else 0
    face_payers = rows
    statement_rows: list[_Row] = []
    if len(rows) + block > capacity:
        room = capacity - block - 1
        if room < 0:
            raise _refuse(f"the {year} face has {capacity} rows, too few for the subtotal block ({block} rows) and a "
                          f"statement row.")
        face_payers, statement_rows = rows[:room], rows[room:]
    n = 0
    for row in face_payers:
        n += 1
        lines[f"{part}_{n}.payer"] = row.payer
        lines[f"{part}_{n}.amount"] = row.amount
        sources[f"{part}_{n}.amount"] = [row.source]
    which = "1" if part == "interest" else "5"
    statement_total = 0
    if statement_rows:
        n += 1
        statement_total = sum(r.amount for r in statement_rows)
        face_row = f"{part}_{n}.payer"
        lines[face_row] = _STATEMENT
        lines[f"{part}_{n}.amount"] = statement_total
        sources[f"{part}_{n}.amount"] = [r.source for r in statement_rows]
        what = "interest" if part == "interest" else "ordinary dividends"
        title = f"Part {'I' if part == 'interest' else 'II'}, line {which} (continued): {what}"
        body = [f"{r.payer}    {_fmt(r.amount)}" for r in statement_rows]
        statements.append(ScheduleBStatement(
            line=which, face_row=face_row, title=title,
            rows=[StatementRow(text=r.payer, amount=r.amount, source=r.source) for r in statement_rows],
            total=statement_total,
            text="\n".join([_HEAD, f"Schedule B (Form 1040) {year}", title, *body,
                            f"Total (on Schedule B line {which} as \"{_STATEMENT}\")    {_fmt(statement_total)}"]),
        ))
    payer_total = sum(r.amount for r in face_payers) + statement_total
    subtracted = 0
    detail: list[str] = []
    if trailer:
        n += 1
        lines[f"{part}_{n}.payer"] = _SUBTOTAL
        lines[f"{part}_{n}.amount"] = payer_total
        sources[f"{part}_{n}.amount"] = [r.source for r in rows]
        kind_rows = []
        for kind, label in trailer:
            mine = [a for a in adjust if a["kind"] == kind]
            kind_rows.append([label, mine, _dollars(sum((a["exact"] for a in mine), Decimal(0)))])
        rounded = sum(k[2] for k in kind_rows)
        if rounded > payer_total:
            excess = rounded - payer_total
            before = [k[2] for k in kind_rows]
            left = excess
            while left:
                biggest = max(kind_rows, key=lambda k: k[2])   # the first of the largest, in the kinds' order
                take = min(left, biggest[2])
                biggest[2] -= take
                left -= take
            what = "interest" if part == "interest" else "ordinary dividends"
            changed = "; ".join(f"\"{k[0]}\" is entered as {_fmt(-k[2])}, not {_fmt(-was)}"
                                for k, was in zip(kind_rows, before, strict=True) if k[2] != was)
            out["capped"] = (
                f"Line {which}'s subtraction rows, each kind added with cents and rounded once, came to "
                f"{_fmt(rounded)}, {_fmt(excess)} more than the \"{_SUBTOTAL}\" {_fmt(payer_total)}, only because each "
                f"payer row is rounded on its own: with cents the subtractions "
                f"({_cents(sum((a['exact'] for a in adjust), Decimal(0)))}) are within the {what} listed "
                f"({_cents(sum((r.exact for r in rows), Decimal(0)))}). The largest row is reduced by the "
                f"{_fmt(excess)}: {changed}; line {'2' if part == 'interest' else '6'} is $0.")
        for label, mine, amount in kind_rows:
            n += 1
            lines[f"{part}_{n}.payer"] = label
            lines[f"{part}_{n}.amount"] = -amount
            sources[f"{part}_{n}.amount"] = [a["source"] for a in mine]
            subtracted += amount
            detail.append(f"\"{label}\" {_fmt(-amount)}")
    out["subtotal"] = payer_total
    out["subtracted"] = subtracted
    out["total"] = payer_total - subtracted
    text = (f"{len(rows)} payer(s) on line {which} ({capacity} rows on the face): {len(face_payers)} on their own rows"
            + (f", the {len(statement_rows)} more on an attached statement ({_fmt(statement_total)}, row {len(face_payers) + 1} "
               f"\"{_STATEMENT}\")" if statement_rows else ""))
    if trailer:
        text += f"; \"{_SUBTOTAL}\" {_fmt(payer_total)}, then " + ", ".join(detail)
        if out["capped"]:
            text += " (capped at the Subtotal: the excess came from rounding each payer row)"
    out["text"] = text
    return out


def _lay_out_7b(year: int, countries: list[str], measure: _Fit, lines: dict[str, int | str | bool],
                statements: list[ScheduleBStatement]) -> list[str]:
    """Line 7b's two write-in lines, the countries joined by ', ' as many as each holds; when they do not all fit, the
    second line reads 'See attached statement' and the statement lists the countries not on the first line. Returns the
    countries on the face."""
    if not measure.measured:
        lines["7b"] = ", ".join(countries)
        return list(countries)

    def take(line: str, start: int) -> int:
        end = start
        while end < len(countries) and measure(line, ", ".join(countries[start:end + 1]))[0] is not False:
            end += 1
        return end

    first = take("7b", 0)
    second = take("7b.continued", first)
    if second == len(countries):
        if first:
            lines["7b"] = ", ".join(countries[:first])
        if second > first:
            lines["7b.continued"] = ", ".join(countries[first:second])
        return list(countries)
    # They do not all fit: the last line that fits reads "See attached statement".
    face_row = "7b.continued" if first else "7b"
    if first:
        lines["7b"] = ", ".join(countries[:first])
    lines[face_row] = _STATEMENT
    rest = countries[first:]
    title = "Part III, line 7b (continued): foreign country(ies) where the financial account(s) is (are) located"
    statements.append(ScheduleBStatement(
        line="7b", face_row=face_row, title=title, rows=[StatementRow(text=c) for c in rest], total=None,
        text="\n".join([_HEAD, f"Schedule B (Form 1040) {year}", title, *rest]),
    ))
    return countries[:first]


def _confirm_entries(year: int, kpack, i_rows: list[_Row], i_adjust: list[dict], d_rows: list[_Row],
                     d_adjust: list[dict], te_rows: list[_Row], te_adjust: list[dict], line3: int, has_foreign: bool,
                     fincen: bool, countries: list[str], foreign_trust: bool, statements: list[ScheduleBStatement],
                     identical: list[str], qualified: int) -> list[str]:
    out: list[str] = []
    kinds = {a["kind"] for a in i_adjust}
    if any(r.seller_financed for r in i_rows):
        out.append("Seller-financed mortgage interest is listed first with the buyer's name, address and SSN. The "
                   "instructions: \"You must also let the buyer know your SSN. If you don't show the buyer's name, "
                   "address, and SSN, or let the buyer know your SSN, you may have to pay a $50 penalty.\"")
    if "nominee" in kinds:
        forms = ("a Form 1099-INT or a Form 1099-OID, as applicable," if year >= 2026 else "a Form 1099-INT")
        filed = ("Forms 1096 and 1099-INT or 1099-OID, as applicable," if year >= 2026 else "Forms 1096 and 1099-INT")
        out.append(f"Interest received as a nominee: \"you must give the actual owner {forms} (unless the owner is your "
                   f"spouse) and file {filed} with the IRS\" (Instructions for Schedule B, Nominees).")
    if d_adjust:
        out.append("Dividends received as a nominee: \"you must give the actual owner a Form 1099-DIV (unless the owner "
                   "is your spouse) and file Forms 1096 and 1099-DIV with the IRS\". Their qualified part is kept off "
                   f"Form 1040 line {form_line(kpack, 'f1040.qualified_dividends')} (Pub 550).")
    if "accrued_interest" in kinds:
        out.append("\"Accrued Interest\" is the interest you paid the seller when you bought a bond between interest "
                   "payment dates (\"this interest is taxable to the seller\"); its Form 1099 amount must be on line 1.")
    permitted = _NET_REDUCTION.get(year, ("is permitted", "is permitted"))
    if "oid" in kinds:
        out.append(f"\"OID Adjustment\": only when the OID reported is less than Form 1099-OID box 1 or box 8. \"If the "
                   f"payer reported to you a net amount of OID on the bond reflecting the offset of the gross amount "
                   f"of OID by any acquisition premium, no reduction of the amount of OID income reported to you by the "
                   f"payer {permitted[0]}\" on Schedule B for the bond.")
    if "abp" in kinds:
        out.append(f"\"ABP Adjustment\": only if you elect to reduce the interest on a taxable bond by its amortizable "
                   f"bond premium. \"If the payer reported to you a net amount of interest income on the bond "
                   f"reflecting the offset ... by the amortizable bond premium, no reduction of the amount of interest "
                   f"income reported to you by the payer {permitted[1]}\" on Schedule B for the bond. Premium above the "
                   f"bond's interest is not subtracted here (Pub 550: {_PUB550_ABP_EXCESS}, within its limit).")
    pub_year = min(year, 2025)
    if "savings_bond_previously_reported" in kinds:
        out.append(f"\"U.S. Savings Bond Interest Previously Reported\" (Pub 550 ({pub_year}), U.S. savings bond "
                   f"interest previously reported; the Schedule B instructions do not print this label): line 1 "
                   f"carries \"all the interest shown on your Form 1099-INT\", and the row subtracts \"amounts "
                   f"previously reported or interest accrued before you received the bond\" (interest reported each "
                   f"year as it accrued, interest a decedent's final return included, a plan distribution's value "
                   f"already taxed).")
    if "frozen_deposits" in kinds:
        out.append(f"\"Frozen Deposits\" (Pub 550 ({pub_year}), Frozen deposits; the Schedule B instructions do not "
                   f"print this label): line 1 carries \"the full amount of interest shown on your Form 1099-INT\", "
                   f"and the row is the interest on deposits you could not withdraw at the end of {year}: \"the "
                   f"interest that was credited on the frozen deposits minus the sum of\" the net amount you withdrew "
                   f"during the year and the amount you could have withdrawn at its end. \"The interest you exclude "
                   f"is treated as credited to your account in the following year. You must include it in income in "
                   f"the year you can withdraw it.\"")
    if line3:
        out.append("Line 3 is Form 8815's \"Excludable savings bond interest\" (attach Form 8815; calc does not work "
                   "it): series EE or I bonds issued after 1989, cashed this year, qualified higher education "
                   "expenses, the modified AGI limit, and the bond interest itself included on line 1.")
    if te_rows or te_adjust:
        text = ("Tax-exempt interest (1099-INT box 8, 1099-OID box 2 and box 11, exempt-interest dividends in "
                "1099-DIV box 12) is not on Schedule B. \"If an amount is shown in box 9 of Form 1099-INT, you must "
                "generally report it\" on Form 6251 (specified private activity bond interest; see the Instructions "
                "for Form 6251).")
        if year in _MARKET_DISCOUNT_CAUTION:
            text += (" \"The market discount on a tax-exempt bond is taxable interest income and not tax-exempt "
                     "interest\": it belongs on line 1.")
        if te_adjust:
            text += (" Subtract only the premium amortized for the year on a bond whose payer reported the gross "
                     "interest (a payer's net figure already reflects it).")
        out.append(text)
    missing_q = [r.payer for r in d_rows if not r.qualified_given]
    if missing_q:
        out.append(f"No qualified amount (Form 1099-DIV box 1b) was given for {', '.join(missing_q)}: read as $0 for "
                   f"Form 1040 line {form_line(kpack, 'f1040.qualified_dividends')}. Pass qualified for each "
                   f"1099-DIV.")
    if qualified:
        out.append(f"Qualified dividends are box 1b as reported. Pub 550 keeps off Form 1040 line "
                   f"{form_line(kpack, 'f1040.qualified_dividends')} dividends \"on stock for which you did not meet the "
                   f"holding period\" and the other items it lists.")
    if has_foreign:
        out.append("Line 7a \"Yes\": \"Check the \"Yes\" box even if you aren't required to file FinCEN Form 114.\" "
                   "Regardless of FinCEN Form 114, \"you may be required to file Form 8938, Statement of Specified "
                   "Foreign Financial Assets, with your income tax return\" (Part III TIP).")
        if fincen:
            out.append(f"FinCEN Form 114 is filed electronically with Treasury's Financial Crimes Enforcement Network, "
                       f"not attached to the return (\"Do not attach FinCEN Form 114 to your tax return\"); a person "
                       f"required to file it who does not may face {_FBAR_PENALTY[year]} (Instructions for Schedule B "
                       f"({year}), Line 7a).")
        else:
            out.append(f"FinCEN Form 114 answered \"No\": a U.S. person with a financial interest in or signature "
                       f"authority over foreign financial accounts must file it \"if the aggregate value of foreign "
                       f"financial accounts exceeds $10,000 at any time during {year}\"; confirm, and see FinCEN Form "
                       f"114's exceptions."
                       + (f" Line 7b is only for those required to file it, so {', '.join(countries)} "
                          f"{'is' if len(countries) == 1 else 'are'} not listed." if countries else ""))
    else:
        out.append(f"Line 7a \"No\": no financial interest in or signature authority over a financial account located "
                   f"in a foreign country at any time during {year}. The instructions' financial account includes a "
                   f"securities, brokerage, savings, demand, checking, deposit or time deposit account, a commodity "
                   f"futures or options account, an insurance or annuity policy with a cash value, and shares in a "
                   f"foreign mutual fund or similar pooled fund.")
    if foreign_trust:
        out.append(f"Line 8 \"Yes\": \"If you received a distribution from a foreign trust, you must provide additional "
                   f"information ... a loan of cash or marketable securities is generally considered to be a "
                   f"distribution. See the Instructions for Form 3520\". \"If you were the grantor of, or transferor "
                   f"to, a foreign trust that existed during {year}, you may have to file Form 3520. Don't attach Form "
                   f"3520 to Form 1040 or Form 1040-SR. Instead, file it at the address shown in its instructions.\" "
                   f"A grantor-trust owner must see that the trust files Form 3520-A, \"due on {_FORM_3520A_DUE[year]}, "
                   f"for a calendar year trust\".")
    else:
        out.append(f"Line 8 \"No\": no distribution from, and not the grantor of or transferor to, a foreign trust "
                   f"during {year}; \"a loan of cash or marketable securities is generally considered to be a "
                   f"distribution\".")
    if statements:
        out.append("Attach the statement(s) at the end of the return, each headed with your name and SSN (the "
                   "instructions: \"Put your name and social security number (SSN) on the statements and attach them "
                   "at the end of your return\"); [NAME] and [SSN] are placeholders.")
    if identical:
        out.append("Rows confirmed as separate payments though identical (allow_identical): " + "; ".join(identical)
                   + ". Confirm neither is a statement imported twice.")
    return out
