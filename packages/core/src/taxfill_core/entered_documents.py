"""Tax documents the user types in from the paper: box values, kept as printed, one JSON file per document.

The boxes are :data:`taxfill_core.extract.DOC_SPECS`, and for interest from banks abroad, which no U.S. form shows,
:data:`taxfill_core.foreign_papers.SPECS`. A box nobody typed is absent, which is never the same as zero.
Boxes that hold an SSN, a TIN or an EIN are not offered and not stored, and text that looks like one is refused.

The file under ``documents/entered/`` is the record. Each document also has a row in ``profile.income_documents``
(found again by its ``file``), so the CLI and the MCP server see it. Both change under the workspace lock in an order
that never leaves a row without its file; a file left without its row by a kill gets it at the next change. Rows of
other programs are not touched.

:func:`check_document` returns codes for figures worth a second look. No code means nothing odd was found, not that the
document is right.
"""

from __future__ import annotations

import functools
import re
import secrets
import unicodedata
from collections.abc import Callable, Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core import foreign_papers
from taxfill_core.extract import DOC_SPECS, BoxSpec, _coerce, check_boxes
from taxfill_core.knowledge import load_knowledge
from taxfill_core.schemas.profile import IncomeDocument, Provenance
from taxfill_core.w2_codes import code_entry, parse_box12
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError

__all__ = [
    "CHECK_CODES",
    "FIRST_KINDS",
    "PROBLEM_CODES",
    "DocumentCheck",
    "DocumentProblem",
    "EnteredDocument",
    "EnteredDocumentError",
    "EnteredDocumentNotFound",
    "check_document",
    "create_document",
    "delete_document",
    "document_kinds",
    "entered_boxes",
    "list_documents",
    "looks_like_tax_id",
    "read_boxes",
    "update_document",
]

Owner = Literal["taxpayer", "spouse", "joint"]
OWNERS: tuple[Owner, ...] = ("taxpayer", "spouse", "joint")
FIRST_KINDS = ("W-2", "1042-S", "1099-INT", "1099-DIV", "1099-B")
# One person's by nature: an employee's wages, an IRA, an HSA, a benefit record.
_ONE_PERSON = frozenset({"W-2", "paystub", "SSA-1099", "1099-R", "5498", "1099-SA", "5498-SA", "3921", "3922",
                         "1095-C", "IRA custodian statement"})
_ID_TYPES = frozenset({"ssn", "tin", "ein"})
_ROW_FILE = re.compile(r"documents/entered/(d_[0-9a-f]{16})\.json")
_TEXT_MAX = 500

PROBLEM_CODES = (
    "kind_not_available",   # {}
    "owner_not_available",  # {}
    "payer_invalid",        # {}
    "unknown_box",          # {}: the key is the caller's own text, so it is not repeated
    "box_not_stored",       # {box}: an SSN, TIN or EIN box
    "looks_like_tax_id",    # {box} or {field: "payer"}
    "box_given_twice",      # {box}: under its key and an older label
    "box_invalid",          # {box, type}
    "document_damaged",     # {id}
    "amount_needs_commas",  # {box}: nine digits in a row, which could be a tax ID, where an amount in won or yen can be as large
    "currency_not_offered", # {box}
    "country_not_readable", # {box}: not a name in Latin letters, or the United States
    "day_not_readable",     # {box}
)
CHECK_CODES = (
    "ss_tax_off_rate",               # {expected, entered, rate}
    "ss_wages_over_base",            # {base}
    "ss_tax_over_max",               # {max}
    "medicare_tax_off_rate",         # {expected, entered, rate}
    "medicare_wages_below_ss_wages",
    "withholding_over_income",       # tax withheld is more than the income beside it
    "tax_off_printed_rate",          # {expected, entered, rate}: Form 1042-S
    "part_over_total",               # a box that is part of another is larger than it
    "negative_amount",
    "box12_not_recognized",
    "box12_code_without_amount",
    "box12_amount_without_code",
    "state_not_recognized",          # not the letters of a state or territory
    "box14b_before_2026",
    "tips_code_without_occupation",
    "occupation_code_without_tips",
    "occupation_code_not_qualified",
    "both_terms_checked",
    "basis_reported_and_noncovered",
    "basis_reported_without_term",
    "loss_not_allowed",
    "form_8949_box_disagrees",
    "balance_over_highest",          # abroad: more on December 31 than the highest balance of the year
    "days_in_wrong_order",           # abroad: a deposit that ends before it begins
    "form_is_void",                  # Form 1095-A: none of its figures count, and none of the earlier form's
    "engine_finding",                # {rule, severity}: a finding of another document kind
)


class DocumentProblem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class EnteredDocumentError(ValueError):
    """What was sent cannot be stored. ``problems`` lists every reason; none repeats a value."""

    def __init__(self, problems: list[DocumentProblem]):
        self.problems = problems
        super().__init__(", ".join(p.code for p in problems))


class EnteredDocumentNotFound(LookupError):
    """No entered document has this id."""


class DocumentCheck(BaseModel):
    """Something to compare with the paper again. ``boxes`` are keys of the document's kind."""

    model_config = ConfigDict(extra="forbid")

    code: str
    boxes: list[str]
    params: dict[str, Any] = Field(default_factory=dict)


class EnteredDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    owner: Owner
    payer: str = ""
    boxes: dict[str, str | bool] = Field(
        description="Only what was typed: money as '6800.00', checkboxes as true or false, the rest as text."
    )
    revision: str = Field(description="Send it back with a change.")
    missing: list[str] = Field(description="Boxes a return almost always needs that are not entered.")
    checks: list[DocumentCheck]


def _problem(code: str, **params: Any) -> EnteredDocumentError:
    return EnteredDocumentError([DocumentProblem(code=code, params=params)])


# ── the boxes ────────────────────────────────────────────────────────────────
DOCUMENT_SPECS = {**DOC_SPECS, **foreign_papers.SPECS}


def _boxes(kind: str) -> list[BoxSpec]:
    """The kind's boxes. A pay stub prints each amount for the period and for the year, and the pay still to come is worked
    from the first (compute/paystubs.py): beside a year to date that DOC_SPECS has alone stands its own box for the period."""
    boxes = DOCUMENT_SPECS[kind].boxes
    if kind != "paystub":
        return boxes
    known, out = {b.key for b in boxes}, []
    for b in boxes:
        now = b.key.removesuffix("_ytd") + "_current"
        if b.key.endswith("_ytd") and now not in known:
            out.append(BoxSpec(key=now, label=b.label.replace("year to date", "this period"), type=b.type))
        out.append(b)
    return out


def _offered(kind: str) -> list[BoxSpec]:
    return [b for b in _boxes(kind) if b.type not in _ID_TYPES]


def document_kinds() -> list[dict[str, Any]]:
    """Every kind that can be entered, the common ones first, without the boxes that hold a tax ID."""
    order = [*FIRST_KINDS, *(k for k in DOCUMENT_SPECS if k not in FIRST_KINDS)]
    return [
        {
            "kind": k, "title": DOCUMENT_SPECS[k].title, "source_url": DOCUMENT_SPECS[k].source_url,
            "owners": list(_owners(k)), "more_boxes": DOCUMENT_SPECS[k].more_boxes,
            **({"currencies": list(foreign_papers.CURRENCIES), "rates": foreign_papers.rate_table()} if k in foreign_papers.KINDS else {}),
            "boxes": [{"key": b.key, "label": b.label, "type": b.type, "required": b.required} for b in _offered(k)],
        }
        for k in order
    ]


def _owners(kind: str) -> tuple[Owner, ...]:
    return OWNERS[:2] if kind in _ONE_PERSON else OWNERS


# "6,800.00", "$6800", "-12.5". Commas only where they group thousands: "6800,00" read without its comma would be
# a hundred times too much, so it is refused.
_MONEY = re.compile(r"-?\$?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?")
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
# Nine digits as an SSN (3-2-4), an EIN (2-7), or in the other groupings they are typed in. The separators of one number
# are of one kind, so an amount with a year after it ("120.50 2025") is not read as 3-2-4.
_TAX_ID = re.compile(r"(?<![0-9])(?:[0-9]{3}([-.])[0-9]{2}\1[0-9]{4}|[0-9]{2}[-.][0-9]{7}|[0-9]{3}[-.][0-9]{6}"
                     r"|[0-9]{3}([-.])[0-9]{3}\2[0-9]{3}|[0-9]{9})(?![0-9])")
_SEPARATORS = re.compile(r"[\s.\-\u2043\u30fc]+")


def _plain(text: str) -> str:
    """NFKC (a Chinese keyboard types full-width digits and commas), one kind of dash, single spaces."""
    return " ".join(unicodedata.normalize("NFKC", text).translate(_DASHES).split())


def looks_like_tax_id(text: str) -> bool:
    """Whether the text holds an SSN, a TIN or an EIN, however its groups are set apart. ``text`` is not changed."""
    def one(run: re.Match[str]) -> str:
        return "." if set(run[0]) == {"."} else "-"

    return _TAX_ID.search(_SEPARATORS.sub(one, _plain(text))) is not None


def _is_cusip(digits: str) -> bool:
    """Nine digits whose last is the check digit of a CUSIP, the number a broker prints beside a security."""
    total = sum(sum(divmod(int(d) * (1 + i % 2), 10)) for i, d in enumerate(digits[:8]))
    return (10 - total % 10) % 10 == int(digits[8])


def _without_cusips(text: str) -> str:
    return re.sub(r"(?<![0-9])[0-9]{9}(?![0-9])", lambda m: "CUSIP" if _is_cusip(m[0]) else m[0], text)


def _read_box(box: BoxSpec, value: Any, *, security: bool = False) -> str | bool:
    """The value as stored. ``security``: the box describes what was sold, where a CUSIP belongs. Raises
    :class:`EnteredDocumentError`."""
    bad = _problem("box_invalid", box=box.key, type=box.type)
    if box.type == "checkbox":
        if not isinstance(value, bool):
            raise bad
        return value
    if not isinstance(value, str):  # a JSON number has already lost the printed figure
        raise bad
    text = _plain(value)
    if box.type == "money":
        digits = len(re.sub(r"[^0-9]", "", text.partition(".")[0]))
        if not _MONEY.fullmatch(text) or digits > 9:
            raise bad
        if digits == 9:  # an SSN typed or pasted into the wrong box: no amount here is that large
            raise _problem("looks_like_tax_id", box=box.key)
        amount, ok = _coerce(text, "money")
        if not ok:
            raise bad
        cents = Decimal(amount).quantize(Decimal("0.01"))
        return str(abs(cents) if cents == 0 else cents)
    if len(text) > _TEXT_MAX or not text.isprintable():
        raise bad
    # The point of a price per share ("185.123456") is no separator of a tax ID.
    if not (box.type == "number" and "." in text) and looks_like_tax_id(_without_cusips(text) if security else text):
        raise _problem("looks_like_tax_id", box=box.key)
    if box.type in ("int", "number", "state"):
        coerced, ok = _coerce(text, box.type)
        if not ok:
            raise bad
        return str(coerced)
    return text


def _day_abroad(text: str) -> str | None:
    day = foreign_papers.read_day(text)
    return day.isoformat() if day is not None else None


_ABROAD: dict[str, tuple[Callable[[str], str | None], str]] = {
    "currency": (foreign_papers.read_currency, "currency_not_offered"), "country": (foreign_papers.read_country, "country_not_readable"),
    "first_day": (_day_abroad, "day_not_readable"), "last_day": (_day_abroad, "day_not_readable")}


def _read_abroad(box: BoxSpec, value: Any) -> str | bool:
    """A box of an entry about a bank abroad. Won and yen make amounts of nine digits and more. Those are taken with their
    commas or their decimals, as a bank prints them and as they are stored: nine bare digits can still be a tax ID."""
    if box.type != "money" or not isinstance(value, str):
        stored = _read_box(box, value)
        if box.key not in _ABROAD:
            return stored
        read, code = _ABROAD[box.key]
        if (known := read(str(stored))) is None:
            raise _problem(code, box=box.key)
        return known
    text = _plain(value)
    digits = len(re.sub(r"[^0-9]", "", text.partition(".")[0]))
    if digits < 9:
        return _read_box(box, value)
    if not _MONEY.fullmatch(text) or digits > 12:
        raise _problem("box_invalid", box=box.key, type=box.type)
    if digits == 9 and "," not in text and "." not in text:
        raise _problem("amount_needs_commas", box=box.key)
    return str(Decimal(text.replace(",", "").replace("$", "")).quantize(Decimal("0.01")))


def read_boxes(kind: str, raw: Mapping[str, Any]) -> dict[str, str | bool]:
    """The typed boxes as stored, in the form's order. An empty one (None or blank) is left out. Raises
    :class:`EnteredDocumentError` with every problem found."""
    if kind not in DOCUMENT_SPECS:
        raise _problem("kind_not_available")
    problems: list[DocumentProblem] = []
    keys = {k: b for b in _boxes(kind) for k in (b.key, *b.aliases)}
    found: dict[str, str | bool] = {}
    for key, value in raw.items():
        box = keys.get(key)
        if box is None:
            problems.append(DocumentProblem(code="unknown_box"))
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if box.type in _ID_TYPES:
            problems.append(DocumentProblem(code="box_not_stored", params={"box": box.key}))
            continue
        try:
            stored = _read_abroad(box, value) if kind in foreign_papers.KINDS else (
                _read_box(box, value, security=(kind, box.key) == ("1099-B", "1a")))
        except EnteredDocumentError as exc:
            problems.extend(exc.problems)
            continue
        if found.setdefault(box.key, stored) != stored:
            problems.append(DocumentProblem(code="box_given_twice", params={"box": box.key}))
    if problems:
        raise EnteredDocumentError(problems)
    return {b.key: found[b.key] for b in _offered(kind) if b.key in found}


# ── checks ───────────────────────────────────────────────────────────────────
# Payroll rounds each payday, so a year's total can sit some cents off rate x wages: up to half a cent a payday,
# 26 cents for weekly pay. A dollar leaves room and still catches a misplaced digit.
_TOLERANCE = Decimal("1.00")
_CENT = Decimal("0.01")
_NEVER_NEGATIVE = frozenset({"W-2", "1042-S", "1099-INT", "1099-DIV", *foreign_papers.KINDS})
# (tax withheld, the income boxes it was taken from)
_WITHHELD: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "W-2": (("2", ("1",)), ("17", ("16",)), ("19", ("18",))),
    "1042-S": (("7a", ("2",)), ("10", ("2",))),
    "1099-INT": (("4", ("1", "3", "8")),),
    "1099-DIV": (("4", ("1a", "2a", "3", "12")),),
    "1099-B": (("4", ("1d", "13")),),
    foreign_papers.INTEREST: (("tax_withheld", ("interest",)),),
    foreign_papers.DEPOSIT: (("tax_withheld", ("interest_at_end",)),),
    "paystub": (("federal_withholding_ytd", ("gross_ytd",)), ("state_withholding_ytd", ("gross_ytd",))),
}
_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA "
    "RI SC SD TN TX UT VT VA WA WV WI WY PR GU VI AS MP".split())
# (part, whole): the recipient instructions print the first as a part of the second.
_PART_OF: dict[str, tuple[tuple[str, str], ...]] = {
    "1099-DIV": (("1b", "1a"), ("5", "1a")), "1099-NEC": (("1b", "1"), ("1d", "1")),
    "1099-MISC": (("13a", "3"), ("14", "3")), "1099-K": (("1c", "1a"),),
    # of a pay stub those that check_boxes does not compare
    "paystub": tuple((f"{name}_current", f"{name}_ytd") for name in (
        "state_withholding", "pretax_401k", "roth_401k", "pretax_403b", "roth_403b", "section_125", "hsa", "health_fsa",
        "dependent_care_fsa", "commuter")),
}


def check_document(kind: str, boxes: Mapping[str, str | bool], tax_year: int) -> list[DocumentCheck]:
    """Codes for figures that do not fit together. ``boxes`` are as :func:`read_boxes` returns them."""
    money = {b.key: Decimal(str(boxes[b.key])) for b in _offered(kind) if b.type == "money" and b.key in boxes}
    out: list[DocumentCheck] = []

    def add(code: str, keys: list[str], **params: Any) -> None:
        out.append(DocumentCheck(code=code, boxes=[k for k in keys if k in boxes] or keys, params=params))

    if kind in _NEVER_NEGATIVE:
        for key, amount in money.items():
            if amount < 0:
                add("negative_amount", [key])
    for tax, incomes in _WITHHELD.get(kind, ()):
        present = [k for k in incomes if k in money]
        if tax in money and present and money[tax] > max(Decimal(0), sum(money[k] for k in present)):
            add("withholding_over_income", [tax, *present])
    for part, whole in _PART_OF.get(kind, ()):
        if part in money and whole in money and money[part] > money[whole]:
            add("part_over_total", [part, whole])
    for box in _offered(kind):
        if box.type == "state" and boxes.get(box.key, "AL") not in _STATES:
            add("state_not_recognized", [box.key])
    if kind == "W-2":
        for key in ("12a", "12b", "12c", "12d"):
            entry = parse_box12(boxes.get(key))
            if entry is not None and entry[1] is None:
                add("box12_code_without_amount", [key])
            elif key in boxes and _MONEY.fullmatch(str(boxes[key])):
                add("box12_amount_without_code", [key])
        _check_payroll(boxes, money, tax_year, add)
    if kind == "1042-S":
        _check_1042s(boxes, money, add)
    if kind in foreign_papers.KINDS:
        if money.get("balance_december_31", 0) > money.get("highest_balance", money.get("balance_december_31", 0)):
            add("balance_over_highest", ["balance_december_31", "highest_balance"])
        if "first_day" in boxes and "last_day" in boxes and str(boxes["last_day"]) <= str(boxes["first_day"]):
            add("days_in_wrong_order", ["first_day", "last_day"])
        return out
    _engine_findings(kind, boxes, tax_year, add)
    return out


@functools.lru_cache(maxsize=16)
def _payroll_law(year: int) -> Any:
    """The year's rates and wage base. Kept: the knowledge file is large, and every listed W-2 asks for them."""
    return load_knowledge("federal", year).tax.employee_social_security


def _check_payroll(
    boxes: Mapping[str, str | bool], money: dict[str, Decimal], year: int, add: Callable[..., None],
) -> None:
    """W-2 boxes 3 to 7 against the year's rates and wage base (federal pack, employee_social_security)."""
    try:
        law = _payroll_law(year)
    except FileNotFoundError:
        return
    if law is None:
        return
    # Codes A, B, M and N report social security or Medicare tax that was NOT withheld: boxes 4 and 6 are then short
    # by design (Instructions for Forms W-2 and W-3, Box 12).
    codes = [p[0] for k in ("12a", "12b", "12c", "12d") if k in boxes and (p := parse_box12(boxes[k]))]
    uncollected = any((code_entry(c, tax_year=year) or {}).get("route") == "uncollected_tax" for c in codes)
    # Box 7 tips are social security wages too, and the wage base covers both boxes together.
    ss_wages = money["3"] + money.get("7", Decimal(0)) if "3" in money else None
    over_base = ss_wages is not None and ss_wages > law.ss_wage_base
    if over_base:
        add("ss_wages_over_base", ["3", "7"], base=f"{law.ss_wage_base:.2f}")
    if "4" in money and money["4"] > law.max_withholding + _TOLERANCE:
        add("ss_tax_over_max", ["4"], max=f"{law.max_withholding:.2f}")
    elif "4" in money and ss_wages is not None and not over_base and not uncollected:
        expected = (law.rate * ss_wages).quantize(_CENT)
        if abs(money["4"] - expected) > _TOLERANCE:
            add("ss_tax_off_rate", ["4", "3", "7"], expected=str(expected), entered=str(money["4"]), rate=str(law.rate))
    if "5" in money and "6" in money and law.medicare_rate is not None and not uncollected:
        expected = law.medicare_rate * money["5"]
        if law.additional_medicare_withholding_rate and law.additional_medicare_withholding_threshold:
            above = max(Decimal(0), money["5"] - law.additional_medicare_withholding_threshold)
            expected += law.additional_medicare_withholding_rate * above
        expected = expected.quantize(_CENT)
        if abs(money["6"] - expected) > _TOLERANCE:
            add("medicare_tax_off_rate", ["6", "5"], expected=str(expected), entered=str(money["6"]),
                rate=str(law.medicare_rate))
    if "5" in money and ss_wages is not None and money["5"] < ss_wages:
        add("medicare_wages_below_ss_wages", ["5", "3", "7"])


def _check_1042s(boxes: Mapping[str, str | bool], money: dict[str, Decimal], add: Callable[..., None]) -> None:
    """Box 7a against the rate the form itself prints in box 3b."""
    if "2" not in money or "7a" not in money or "3b" not in boxes:
        return
    try:
        rate = Decimal(str(boxes["3b"]).rstrip("% "))
    except InvalidOperation:
        return
    if not (rate.is_finite() and 0 <= rate <= 100):
        return
    expected = (money["2"] * rate / 100).quantize(_CENT)
    if abs(money["7a"] - expected) > _TOLERANCE:
        add("tax_off_printed_rate", ["7a", "2", "3b"], expected=str(expected), entered=str(money["7a"]), rate=str(rate))


_BY_RULE = {
    ("V22", None): "box12_not_recognized",
    ("V23", None): "box14b_before_2026",
    ("V24", ("12", "14b")): "tips_code_without_occupation",
    ("V27", ("2",)): "both_terms_checked",
    ("V27", ("12", "5")): "basis_reported_and_noncovered",
    ("V27", ("12", "2")): "basis_reported_without_term",
    ("V27", ("7",)): "loss_not_allowed",
    ("V27", ("applicable_8949_checkbox",)): "form_8949_box_disagrees",
    ("V34", ("void",)): "form_is_void",
}


def _engine_findings(
    kind: str, boxes: Mapping[str, str | bool], year: int, add: Callable[..., None],
) -> None:
    """The warnings and errors of the checks behind extract_document as codes. Their "info" findings say where a box goes
    on the return, which is not something to look at again."""
    keys = [b.key for b in _offered(kind)]
    read = {b.key: boxes[b.key] for b in DOC_SPECS[kind].boxes if b.key in boxes}
    for found in check_boxes(kind, read, year):
        if found.severity == "info":
            continue
        # A finding may name a printed box that DOC_SPECS splits ("2" is 2_short_term and 2_long_term, "12" is 12a-12d).
        where = [k for b in found.boxes for k in ([b] if b in keys else
                 [k for k in keys if k in boxes and re.fullmatch(re.escape(b) + r"(_.+|[a-d])", k)])]
        named = _BY_RULE.get((found.rule_id, tuple(found.boxes))) or _BY_RULE.get((found.rule_id, None))
        if found.rule_id == "V24" and named is None:
            named = "occupation_code_not_qualified" if 'includes "000"' in found.message else "occupation_code_without_tips"
        if named == "box12_not_recognized":
            # The amount alone has its own code.
            where = [k for k in where if not _MONEY.fullmatch(str(boxes.get(k)))]
            if not where:
                continue
        if named is None:
            add("engine_finding", where, rule=found.rule_id, severity=found.severity)
        else:
            add(named, where)


# ── the store ────────────────────────────────────────────────────────────────
def _read_owner(kind: str, owner: Any) -> Owner:
    if owner not in _owners(kind):
        raise _problem("owner_not_available")
    return owner


def _read_payer(payer: Any) -> str:
    if payer is None:
        return ""
    text = _plain(payer) if isinstance(payer, str) else None
    if text is None or len(text) > _TEXT_MAX or not text.isprintable():
        raise _problem("payer_invalid")
    if looks_like_tax_id(text):
        raise _problem("looks_like_tax_id", field="payer")
    return text


def _read_input(kind: Any, owner: Any, payer: Any, boxes: Any) -> dict[str, Any]:
    """The four fields as stored, or every problem at once."""
    if not isinstance(kind, str) or kind not in DOCUMENT_SPECS:
        raise _problem("kind_not_available")
    problems: list[DocumentProblem] = []
    data: dict[str, Any] = {"kind": kind}
    for name, read in (("owner", lambda: _read_owner(kind, owner)), ("payer", lambda: _read_payer(payer)),
                       ("boxes", lambda: read_boxes(kind, boxes or {}))):
        try:
            data[name] = read()
        except EnteredDocumentError as exc:
            problems.extend(exc.problems)
    if problems:
        raise EnteredDocumentError(problems)
    return data


def _load(ws: Workspace, doc_id: str) -> dict[str, Any] | None:
    """The stored fields, checked again: a file edited by hand must not reach a caller half read."""
    try:
        data = ws.load_entered(doc_id)
        if data is None:
            return None
        order = data.get("order")
        return {**_read_input(data.get("kind"), data.get("owner"), data.get("payer"), data.get("boxes")),
                "order": order if isinstance(order, int) else 0}
    except WorkspaceVersionError:
        raise
    except (OSError, ValueError, AttributeError, TypeError, RecursionError):  # an OSError's text has the path
        raise _problem("document_damaged", id=doc_id) from None


def _present(ws: Workspace, doc_id: str, data: dict[str, Any]) -> EnteredDocument:
    kind, boxes = data["kind"], data["boxes"]
    return EnteredDocument(
        id=doc_id, kind=kind, owner=data["owner"], payer=data["payer"], boxes=boxes,
        revision=ws.entered_revision(doc_id), missing=[b.key for b in _offered(kind) if b.required and b.key not in boxes],
        checks=check_document(kind, boxes, ws.year),
    )


def _load_all(ws: Workspace) -> dict[str, dict[str, Any] | None]:
    """Every document by id; None for a damaged one, whose row is left as it is."""
    found: dict[str, dict[str, Any] | None] = {}
    for doc_id in ws.entered_ids():
        try:
            data = _load(ws, doc_id)
        except EnteredDocumentError:
            found[doc_id] = None
            continue
        if data is not None:
            found[doc_id] = data
    return found


def _planned_profile(ws: Workspace, documents: Mapping[str, dict[str, Any] | None]) -> dict[str, Any] | None:
    """The profile with one ``income_documents`` row per entered document, or None when it is so already. Worked out
    before anything is written, so a damaged profile stops the change. The caller holds the lock.

    The profile knows no joint owner, so a joint document's row says taxpayer and its file says joint."""
    profile = ws.load_profile()
    if profile is None:
        profile = {}
    rows = profile.get("income_documents") if isinstance(profile, dict) else None
    if not isinstance(profile, dict) or not isinstance(rows, (list, type(None))):
        raise ValueError("the saved profile is damaged; nothing was changed")
    kept: list[Any] = []
    seen: set[str] = set()
    for row in rows or []:
        match = _ROW_FILE.fullmatch(str(row.get("file"))) if isinstance(row, dict) else None
        if match is None:
            kept.append(row)
            continue
        doc_id = match.group(1)
        if doc_id in seen or doc_id not in documents:
            continue
        seen.add(doc_id)
        data = documents[doc_id]
        kept.append(row if data is None else {**row, **_row_facts(data)})
    for doc_id, data in documents.items():
        if doc_id not in seen and data is not None:
            row = IncomeDocument(**_row_facts(data), file=f"documents/entered/{doc_id}.json",
                                 provenance=Provenance.user_stated())
            kept.append(row.model_dump(mode="json"))
    return {**profile, "income_documents": kept} if kept != (rows or []) else None


def _row_facts(data: Mapping[str, Any]) -> dict[str, Any]:
    return {"kind": data["kind"], "status": "have", "owner": "spouse" if data["owner"] == "spouse" else "taxpayer"}


def entered_boxes(ws: Workspace) -> dict[str, tuple[str, dict[str, str | bool]]]:
    """Kind and boxes of every document that can be read, by its ``file`` in the profile row."""
    with ws.locked():
        return {f"documents/entered/{i}.json": (d["kind"], d["boxes"]) for i, d in _load_all(ws).items() if d is not None}


def list_documents(ws: Workspace) -> list[EnteredDocument]:
    """Every entered document, in the order it was entered. Raises ``document_damaged`` for a file that cannot be
    read, because leaving it out would hide income; it can still be deleted by its id."""
    with ws.locked():
        found = {i: d for i in ws.entered_ids() if (d := _load(ws, i)) is not None}
        return [_present(ws, i, d) for i, d in sorted(found.items(), key=lambda kv: (kv[1]["order"], kv[0]))]


def _existing(ws: Workspace, doc_id: str) -> dict[str, Any]:
    _known(ws, doc_id)
    data = _load(ws, doc_id)
    if data is None:
        raise EnteredDocumentNotFound("no such document")
    return data


def _known(ws: Workspace, doc_id: str) -> None:
    if doc_id not in ws.entered_ids():
        raise EnteredDocumentNotFound("no such document")


def _store(
    ws: Workspace, doc_id: str, data: dict[str, Any], others: Mapping[str, dict[str, Any] | None], now: str,
    interview: dict[str, Any] | None = None,
) -> None:
    profile = _planned_profile(ws, {**others, doc_id: data})
    if interview is not None:  # first: a kill after it only has the question asked again
        ws.save_answers(interview=interview, now=now)
    ws.save_entered(doc_id, data, now=now)
    if profile is not None:
        ws.save_profile(profile, now=now)


def _without_pairs(ws: Workspace, doc_id: str) -> dict[str, Any] | None:
    """The questionnaire file without what was said of this document and another one, that they are the same paper or about
    the same job, nor of the figures of a bank abroad, or None when it has nothing of the kind. The answer was about the names
    and figures of that time."""
    interview = ws.load_interview() or {}

    def stale(key: str) -> bool:
        about, _, question = key.partition(".")
        pair = about.split("+")
        return doc_id in pair and (len(pair) == 2 or question in _OF_THE_FIGURES)

    return _without(interview, stale)


_OF_THE_FIGURES = frozenset({"foreign_interest_checked"})
# About all the banks abroad together: another entry can settle them, or make them wrong.
_OF_ALL_ABROAD = frozenset({"taxpayer.foreign_interest_left_out", "taxpayer.foreign_accounts_over_day_limit"})


def _without(interview: dict[str, Any], stale: Callable[[str], bool]) -> dict[str, Any] | None:
    answers, unknown = interview.get("return_answers") or {}, interview.get("unknown") or []
    if not any(map(stale, [*answers, *unknown])):
        return None
    return {**interview, "return_answers": {k: v for k, v in answers.items() if not stale(k)},
            "unknown": [k for k in unknown if not stale(k)]}


def _asked_again(ws: Workspace, kind: str, interview: dict[str, Any] | None, removed: bool = False) -> dict[str, Any] | None:
    """The questionnaire file without what was said of all the banks abroad, when an entry of one is new or another than before.
    That not all of them are entered is asked again as well, and that all are, once an entry is ``removed``."""
    if kind not in foreign_papers.KINDS:
        return interview
    now = interview if interview is not None else ws.load_interview() or {}
    missing = (now.get("return_answers") or {}).get("taxpayer.foreign_accounts_all_entered") is removed
    changed = _without(now, lambda key: key in _OF_ALL_ABROAD or key.endswith((".deposit_in_balance", ".deposit_interest_in_account")) or (  # of another deposit
        missing and key == "taxpayer.foreign_accounts_all_entered"))
    return changed if changed is not None else interview


def create_document(
    ws: Workspace, *, kind: str, owner: str = "taxpayer", payer: str | None = None,
    boxes: Mapping[str, Any] | None = None, now: str = "",
) -> EnteredDocument:
    """Store a new document and its profile row."""
    data = _read_input(kind, owner, payer, boxes)
    with ws._writing():
        others = _load_all(ws)
        data["order"] = 1 + max((d["order"] for d in others.values() if d is not None), default=0)
        doc_id = f"d_{secrets.token_hex(8)}"
        _store(ws, doc_id, data, others, now, _asked_again(ws, kind, None))
        return _present(ws, doc_id, data)


def update_document(
    ws: Workspace, doc_id: str, *, revision: str, owner: str = "taxpayer", payer: str | None = None,
    boxes: Mapping[str, Any] | None = None, now: str = "",
) -> EnteredDocument:
    """Replace the owner, the payer and all boxes; the kind stays. A change of any of them drops the answers about this
    document and another one. Raises :class:`WorkspaceConflictError` when ``revision`` is not the stored one."""
    with ws._writing():
        before = _existing(ws, doc_id)
        if ws.entered_revision(doc_id) != revision:
            raise WorkspaceConflictError("the document changed since it was read; reload it and apply the edit again")
        data = {**_read_input(before["kind"], owner, payer, boxes), "order": before["order"]}
        changed = data != before
        _store(ws, doc_id, data, _load_all(ws), now, _asked_again(ws, data["kind"], _without_pairs(ws, doc_id)) if changed else None)
        return _present(ws, doc_id, data)


def delete_document(ws: Workspace, doc_id: str, *, now: str = "") -> None:
    """Remove what was checked on the forms because of it, the amounts of the filing history that are about it, the profile
    row, and last the file. A kill in between leaves the document listed, to be deleted again."""
    from taxfill_core.filed_return import forget_documents  # it reads amounts with this module
    from taxfill_core.return_review import forget_deleted

    with ws._writing():
        _known(ws, doc_id)
        others = _load_all(ws)
        gone = others.pop(doc_id, None)
        profile = _planned_profile(ws, others)
        interview = _asked_again(ws, gone["kind"], None, removed=True) if gone else None
        if interview is not None:
            ws.save_answers(interview=interview, now=now)
        forget_deleted(ws, doc_id, now=now)
        forget_documents(ws, doc_id, now=now)
        if profile is not None:
            ws.save_profile(profile, now=now)
        ws.delete_entered(doc_id, now=now)
