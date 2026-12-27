"""The return as the person filed it, and what happened to it afterwards: ``filed.json`` beside the profile.

Money lines and checkboxes only: no name, address, tax ID or text line is stored, and never the PDF. A line is one of
three things, and they stay three: an amount, blank on the return, or not known (``unread``, or not there at all). A line
the reader wants looked at (``confirm``) does not count until its name is in ``confirmed``.

The rules are those of :mod:`taxfill_core.entered_documents`: owner-only JSON with a ``schema``, written atomically under
the workspace lock, refused behind a link, changed only by who names the stored revision, and removed by
``purge_return``. Every amount goes through :func:`~taxfill_core.read_return.filed_from_entries`, read or typed.
"""
from __future__ import annotations

import functools
import unicodedata
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, ValidationError, ValidationInfo, field_validator

from taxfill_core.calc import irs_round
from taxfill_core.checkup import FicaPart, FilingHistory, IrsAdjusted, TaxPayment, first_payment_day, postponed_days
from taxfill_core.compute.models import STATUS_OF_BOX, FilingStatus
from taxfill_core.compute.questions import _money as _read_money  # private in core: one reading of a typed amount
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.entered_documents import _plain
from taxfill_core.form_1040x import _ADJUSTED_LINES
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import (
    MAIN_FORMS,
    READABLE_FORMS,
    FiledBox,
    FiledForm,
    FiledLine,
    FiledReturn,
    ReadProblem,
    filed_from_entries,
)
from taxfill_core.verify import parse_money
from taxfill_core.workspace import Workspace, WorkspaceVersionError

__all__ = [
    "ADJUSTED_LINES", "FILED_CODES", "FiledRecord", "FiledReturnError", "History", "SavedBox", "SavedLine", "SavedReturn",
    "as_filed", "delete_filed_return", "forget_documents", "from_reading", "load_filed_return", "read_filed", "read_history",
    "save_filed_return", "save_history", "to_confirm",
]

FILED_CODES = frozenset({
    "unknown_form",             # {}: the name is the caller's own text, so it is not repeated
    "unknown_line",             # {form, line}: "?" when the name is not shaped like a line
    "not_an_amount",            # {form, line}
    "amount_too_large",         # {form, line}: nine digits or more, the length of a tax ID
    "unknown_filing_status",    # {}
    "two_returns",              # {forms}: lines of both main forms
    "nothing_entered",          # no line has an amount
    "invalid",                  # {fields}: not the shape of the request
    "filed_damaged",
})
# Column A of Form 1040-X "as previously adjusted": every one of these is needed. Line 18 is worked out from the refund
# that was sent (checkup.amendment_draft), because the one on an earlier Form 1040-X is that paper's own.
ADJUSTED_LINES = _ADJUSTED_LINES
_MAIN_OF = {name: key for key, name in MAIN_FORMS.items()}
_BOX_OF_STATUS = {long: short for short, long in STATUS_OF_BOX.items()}


class FiledReturnError(ValueError):
    """What was sent cannot be stored, or what is stored cannot be read. ``problems`` lists every reason; none repeats a
    value."""

    def __init__(self, *problems: tuple[str, dict[str, Any]]):
        self.problems = [{"code": code, "params": params} for code, params in problems]
        super().__init__(", ".join(code for code, _ in problems))


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


# ── the lines ────────────────────────────────────────────────────────────────
How = Literal["typed", "field", "position"]


class SavedLine(_Model):
    state: Literal["amount", "blank", "unread"]
    amount: str | None = Field(default=None, description="'6800.00', cents kept; only with ``amount``.")
    how: How = "typed"
    page: int | None = Field(default=None, ge=1, le=1000)
    confirm: bool = Field(default=False, description="Does not count before its name is in ``confirmed``.")


class SavedBox(_Model):
    checked: bool | None = Field(description="None: could not be read.")
    how: How = "typed"
    page: int | None = Field(default=None, ge=1, le=1000)
    confirm: bool = False


class SavedReturn(_Model):
    form: Literal["1040", "1040-NR"] | None = Field(description="None only in a reading: schedules without a main form.")
    filing_status: FilingStatus | None = None
    lines: dict[str, dict[str, SavedLine]] = Field(description="Form key: line. A line left out was not looked at.")
    boxes: dict[str, dict[str, SavedBox]] = Field(default_factory=dict)
    copies: list[str] = Field(default_factory=list, description="Forms of which the return has further copies, not kept.")
    confirmed: dict[str, list[str]] = Field(default_factory=dict)


@functools.lru_cache(maxsize=64)
def _names(form: str, year: int, type_: str) -> tuple[str, ...]:
    return tuple(f.line for f in federal_pack(form, year).fields if f.type == type_)


def _cents(amount: Decimal) -> str:
    return f"{abs(amount) if amount == 0 else amount:.2f}"


def from_reading(filed: FiledReturn) -> SavedReturn:
    """What :func:`~taxfill_core.read_return.read_return` read, in the shape that is stored. Nothing is confirmed. Text
    lines are left out: the comparison uses none."""
    lines: dict[str, dict[str, SavedLine]] = {}
    boxes: dict[str, dict[str, SavedBox]] = {}
    year = filed.year or RETURN_YEARS[-1]
    for key, form in filed.forms.items():
        rows = lines[key] = {}
        ticks = boxes[key] = {}
        for name in _names(key, year, "money"):
            found = form.lines.get(name)
            if found is None or name in form.unread:
                rows[name] = SavedLine(state="unread", how="field")
                continue
            about = {"how": found.how, "page": found.page, "confirm": found.confirm}
            if found.amount is None:
                rows[name] = SavedLine(state="unread" if found.raw.strip() else "blank", **about)
            else:
                exact = parse_money(found.raw)
                rows[name] = SavedLine(state="amount", amount=_cents(Decimal(found.amount) if exact is None else exact), **about)
        for name in _names(key, year, "checkbox"):
            box = form.boxes.get(name)
            ticks[name] = SavedBox(checked=None, how="field") if box is None or name in form.unread else SavedBox(
                checked=box.checked, how=box.how, page=box.page, confirm=box.confirm)
    return SavedReturn(form=filed.form, filing_status=STATUS_OF_BOX.get(filed.filing_status or ""), lines=lines,
                       boxes=boxes, copies=sorted(filed.copies))


def _status_box(saved: SavedReturn) -> tuple[str, str, SavedBox] | None:
    """The ticked box the filing status was read from."""
    main = _MAIN_OF.get(saved.form or "")
    short = _BOX_OF_STATUS.get(saved.filing_status or "")
    for name, box in saved.boxes.get(main or "", {}).items():
        group, _, option = name.partition(".")
        if group == "filing_status" and short and option in (short, saved.filing_status) and box.checked:
            return main, name, box
    return None


def to_confirm(saved: SavedReturn) -> list[tuple[str, str]]:
    """(form, line) of what was read and does not count yet: lines, and the box of the filing status. No other checkbox
    is used in the comparison."""
    out = [(form, name) for form, rows in saved.lines.items() for name, line in rows.items()
           if line.confirm and line.state != "unread" and name not in saved.confirmed.get(form, ())]
    status = _status_box(saved)
    if status is not None and status[2].confirm and status[1] not in saved.confirmed.get(status[0], ()):
        out.append(status[:2])
    return out


def as_filed(saved: SavedReturn | None, year: int, *, unconfirmed: bool = False) -> FiledReturn:
    """The return for :func:`~taxfill_core.checkup.checkup`. A line that is not confirmed is not known, so it is in
    ``unread``; with ``unconfirmed`` it is given with its mark, for ``amendment_draft`` to name it."""
    if saved is None or saved.form is None:
        return FiledReturn(ok=False, problems=[ReadProblem(code="nothing_entered", blocking=True)])
    waiting = set(to_confirm(saved))
    forms: dict[str, FiledForm] = {}
    problems: list[ReadProblem] = []
    for key in dict.fromkeys([_MAIN_OF[saved.form], *saved.lines, *saved.boxes]):
        used = {name: line for name, line in saved.lines.get(key, {}).items()
                if line.state != "unread" and (unconfirmed or (key, name) not in waiting)}
        amounts = {name: line.amount for name, line in used.items() if line.state == "amount"}
        read = filed_from_entries(key, amounts, year=year) if amounts else None
        if read is not None and not read.ok:  # checked when it was stored
            raise FiledReturnError(("filed_damaged", {}))
        problems += [p for p in read.problems if p.code == "cents"] if read is not None else []
        lines = {name: FiledLine(
            raw=line.amount or "", amount=read.forms[key].lines[name].amount if line.state == "amount" else None,
            page=line.page, how=line.how, confirm=(key, name) in waiting) for name, line in used.items()}
        forms[key] = FiledForm(
            lines=lines, unread=[n for n in _names(key, year, "money") if n not in lines],
            boxes={name: FiledBox(checked=box.checked, page=box.page, how=box.how, confirm=box.confirm)
                   for name, box in saved.boxes.get(key, {}).items() if box.checked is not None})
    status, box = saved.filing_status, _status_box(saved)
    if box is not None and box[:2] in waiting:
        status = None
    if status is None:
        problems.append(ReadProblem(code="filing_status_missing", blocking=False))
    return FiledReturn(
        ok=True, form=saved.form, year=year, filing_status=_BOX_OF_STATUS[status] if status else None, forms=forms,
        copies={form: [FiledForm()] for form in saved.copies}, problems=problems)


def read_filed(raw: Any, year: int) -> SavedReturn:
    """What the page sent, checked and in one form. Raises :class:`FiledReturnError` with every wrong entry."""
    if year not in RETURN_YEARS:
        raise FiledReturnError(("invalid", {"fields": ["year"]}))
    raw = dict(raw) if isinstance(raw, Mapping) else {}
    if not isinstance(raw.get("form"), str) or raw["form"] not in _MAIN_OF:  # a list has no hash
        raise FiledReturnError(("unknown_form", {}))
    main, problems = _MAIN_OF[raw["form"]], []
    for part in ("lines", "boxes", "confirmed"):
        forms = raw.get(part) or {}
        if not isinstance(forms, Mapping) or any(not isinstance(rows, Mapping if part != "confirmed" else list)
                                                 for rows in forms.values()):
            raise FiledReturnError(("invalid", {"fields": [part]}))
        if not set(forms) <= set(READABLE_FORMS):
            raise FiledReturnError(("unknown_form", {}))
        if part != "confirmed" and (set(forms) & set(MAIN_FORMS)) - {main}:
            raise FiledReturnError(("two_returns", {"forms": sorted(MAIN_FORMS)}))
    copies = raw.get("copies") or []
    if not isinstance(copies, list) or any(form not in READABLE_FORMS for form in copies):
        raise FiledReturnError(("invalid", {"fields": ["copies"]}))
    status = raw.get("filing_status")
    if status is not None:
        fits = status in get_args(FilingStatus) and not any(
            p.code == "unknown_filing_status" for p in filed_from_entries(main, {}, year=year, filing_status=status).problems)
        if not fits:
            problems.append(("unknown_filing_status", {}))
    lines = {form: _read_lines(form, rows, year, problems) for form, rows in (raw.get("lines") or {}).items()}
    boxes = {form: _read_boxes(form, rows, year, problems) for form, rows in (raw.get("boxes") or {}).items()}
    if not problems and not any(line.state == "amount" for line in lines.get(main, {}).values()):
        problems.append(("nothing_entered", {}))
    if problems:
        raise FiledReturnError(*problems)
    said = raw.get("confirmed") or {}
    confirmed = {form: [name for rows in (lines, boxes) for name, entry in rows.get(form, {}).items()
                        if entry.confirm and name in names] for form, names in said.items()}
    return SavedReturn(form=raw["form"], filing_status=status, lines={k: v for k, v in lines.items() if v},
                       boxes={k: v for k, v in boxes.items() if v}, copies=sorted(set(copies)),
                       confirmed={k: v for k, v in confirmed.items() if v})


def _entry(model: type[_Model], raw: Any) -> Any:
    """One line or box, or None. Read by place is always to be confirmed; typed by hand never is."""
    try:
        found = model.model_validate(raw)
    except ValidationError:
        return None
    if found.how == "typed":
        return found.model_copy(update={"confirm": False, "page": None})
    return found.model_copy(update={"confirm": found.confirm or found.how == "position"})


def _read_lines(form: str, rows: Mapping[str, Any], year: int, problems: list[tuple[str, dict[str, Any]]]) -> dict[str, SavedLine]:
    found: dict[str, SavedLine] = {}
    bad, texts = [], {}
    for name, raw in rows.items():
        line = _entry(SavedLine, raw)
        if line is None or (line.state == "amount") != bool(line.amount and line.amount.strip()):
            bad.append(name)
        else:
            found[name] = line
        # An empty text is checked for its line's name alone.
        texts[name] = _plain(line.amount) if line is not None and line.state == "amount" and line.amount else ""
    read = filed_from_entries(form, texts, year=year)
    wrong = {p.params["line"] for p in read.problems if "line" in p.params}
    problems += [(p.code, {"form": form, **p.params}) for p in read.problems if p.blocking and p.code != "nothing_entered"]
    known = _names(form, year, "money")
    problems += [("not_an_amount", {"form": form, "line": name}) for name in bad if name in known and name not in wrong]
    return {name: line.model_copy(update={"amount": _cents(parse_money(texts[name]) or Decimal(0)) if texts[name] else None})
            for name in known if (line := found.get(name)) is not None}


def _read_boxes(form: str, rows: Mapping[str, Any], year: int, problems: list[tuple[str, dict[str, Any]]]) -> dict[str, SavedBox]:
    known = _names(form, year, "checkbox")
    if not set(rows) <= set(known):
        problems.append(("unknown_line", {"form": form, "line": "?"}))
    out = {name: _entry(SavedBox, rows[name]) for name in known if name in rows}
    if None in out.values():
        problems.append(("invalid", {"fields": [f"boxes.{form}"]}))
    return {name: box for name, box in out.items() if box is not None}


# ── the history ──────────────────────────────────────────────────────────────
def _amount(value: Any) -> str:
    """Dollars and cents as typed. A JSON number has already lost the printed figure."""
    if not isinstance(value, str):
        raise ValueError("not an amount")
    text = unicodedata.normalize("NFKC", value).strip()
    return f"{_read_money(text):.2f}"


def _signed(value: Any) -> str:
    text = _plain(value) if isinstance(value, str) else ""
    return _amount(text) if not text.startswith("-") else _cents(-Decimal(_amount(text[1:])))


def _day(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("not a day")
    return date.fromisoformat(value).isoformat()


Money = Annotated[str, BeforeValidator(_amount)]
Day = Annotated[str, BeforeValidator(_day)]
_DocumentId = Annotated[str, StringConstraints(pattern=r"^d_[0-9a-f]{16}$")]


class _Payment(_Model):
    kind: Literal["with_return", "after_filing"]
    amount: Money
    paid_on: Day
    interest: Money | None = Field(default=None, description="Of the amount, interest and penalties.")

    @field_validator("interest")
    @classmethod
    def _part_of_it(cls, value: str | None, info: ValidationInfo) -> str | None:
        whole = info.data.get("amount")  # missing when it is wrong itself
        if value is not None and whole is not None and Decimal(value) > Decimal(whole):
            raise ValueError("more than the payment")
        return value


class _Adjusted(_Model):
    """The two totals are what is counted with; ``overpaid`` and ``owed`` are the outcome as that paper prints it."""

    total_tax: Money | None = None
    total_payments: Money | None = None
    overpaid: Money | None = None
    owed: Money | None = None
    columns: dict[Literal[ADJUSTED_LINES], Annotated[str, BeforeValidator(_signed)]] | None = Field(  # type: ignore[valid-type]
        default=None, description="Column A of Form 1040-X as adjusted, lines 1 to 15.")


class _Fica(_Model):
    social_security: Money
    medicare: Money


class History(_Model):
    """:class:`~taxfill_core.checkup.FilingHistory` as stored: money as typed, with cents. None is "not answered"."""

    filed_on: Day | None = None
    extended: bool | None = None
    abroad: bool | None = None
    disaster: bool | None = None
    disaster_until: Day | None = None
    payments: list[_Payment] | None = Field(default=None, max_length=100)
    refund_received: Money | None = None
    refund_difference: Literal["treasury_offset", "not_yet_issued"] | None = None
    irs_changed: bool | None = None
    irs_adjusted: _Adjusted | None = None
    amended_before: bool | None = None
    abroad_before: Literal["no", "yes", "not_sure"] | None = None
    interest_in_full: bool | None = None
    form_8938_sent: Literal["yes", "no", "not_sure"] | None = None
    spouse_filed: bool | None = None
    joint_statement: bool | None = None
    fica_parts: dict[_DocumentId, _Fica] = Field(default_factory=dict)
    fica_repaid: dict[_DocumentId, Money] = Field(default_factory=dict)

    def facts(self) -> FilingHistory:
        """For the comparison: whole dollars, rounded as the return's are."""
        def whole(amount: str | None) -> int | None:
            return None if amount is None else irs_round(Decimal(amount))

        def paid(p: _Payment) -> TaxPayment:
            """The tax in it is rounded like a line of the return, and the interest is the rest."""
            amount = whole(p.amount)
            interest = None if p.interest is None else amount - whole(str(Decimal(p.amount) - Decimal(p.interest)))
            return TaxPayment(kind=p.kind, amount=amount, paid_on=date.fromisoformat(p.paid_on), interest=interest)

        changed = self.irs_adjusted
        columns = changed.columns if changed is not None else None
        return FilingHistory(
            filed_on=self.filed_on and date.fromisoformat(self.filed_on), extended=self.extended, abroad=self.abroad,
            disaster=self.disaster, disaster_until=self.disaster_until and date.fromisoformat(self.disaster_until),
            payments=None if self.payments is None else [paid(p) for p in self.payments if whole(p.amount)],
            refund_received=whole(self.refund_received), refund_difference=self.refund_difference, irs_changed=self.irs_changed,
            irs_adjusted=None if changed is None else IrsAdjusted(
                total_tax=whole(changed.total_tax), total_payments=whole(changed.total_payments),
                overpaid=whole(changed.overpaid), owed=whole(changed.owed),
                columns={k: whole(v) for k, v in columns.items()} if columns and set(columns) == set(ADJUSTED_LINES) else None),
            amended_before=self.amended_before, abroad_before=self.abroad_before,
            interest_in_full=self.interest_in_full, form_8938_sent=self.form_8938_sent,
            spouse_filed=self.spouse_filed, joint_statement=self.joint_statement,
            fica_parts={k: FicaPart(social_security=Decimal(v.social_security), medicare=Decimal(v.medicare))
                        for k, v in self.fica_parts.items()},
            fica_repaid={k: Decimal(v) for k, v in self.fica_repaid.items()})


def read_history(raw: Any, *, year: int | None = None, today: date | None = None) -> History:
    """What the page sent. Raises :class:`FiledReturnError` with the places of the wrong fields. With ``year`` and
    ``today`` a payment's date also has to be a day on which tax for that year could be paid, and the day a notice about a
    disaster gave one that such a notice can give."""
    try:
        history = History.model_validate(raw)
    except ValidationError as exc:
        fields = sorted({_place(e["loc"]) for e in exc.errors()})
        raise FiledReturnError(("invalid", {"fields": fields})) from None
    if year is not None and today is not None:
        wrong = [_place(("payments", i, "paid_on")) for i, p in enumerate(history.payments or ())
                 if not first_payment_day(year) <= date.fromisoformat(p.paid_on) <= today]
        first, last = postponed_days(year)
        if history.disaster_until is not None and not first <= date.fromisoformat(history.disaster_until) <= last:
            wrong.append(_place(("disaster_until",)))
        if wrong:
            raise FiledReturnError(("invalid", {"fields": wrong}))
    return history


_KNOWN = {name for model in (History, _Payment, _Adjusted, _Fica) for name in model.model_fields} | set(ADJUSTED_LINES)


def _place(loc: tuple[Any, ...]) -> str:
    """Our own names and row numbers. A key the caller made up is not repeated."""
    return ".".join(["history", *(str(p) if isinstance(p, int) or p in _KNOWN else "*" for p in loc)])


# ── the store ────────────────────────────────────────────────────────────────
class FiledRecord(BaseModel):
    revision: str = Field(description='Send it back with a change. "" when nothing is stored.')
    filed: SavedReturn | None = None
    history: History = Field(default_factory=History)


def load_filed_return(ws: Workspace) -> FiledRecord:
    """What is stored. Raises ``filed_damaged`` for a file that cannot be read; it can still be deleted."""
    with ws.locked():
        try:
            data = ws.load_filed()
            if data is None:
                return FiledRecord(revision=ws.filed_revision())
            filed = data.get("filed")  # checked again: a file edited by hand must not reach a caller half read
            return FiledRecord(revision=ws.filed_revision(), filed=None if filed is None else read_filed(filed, ws.year),
                               history=read_history(data.get("history") or {}))
        except WorkspaceVersionError:
            raise
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):  # an OSError's text has the path
            raise FiledReturnError(("filed_damaged", {})) from None


def _of_documents(ws: Workspace, history: History, *gone: str) -> History:
    """The history without the amounts typed about documents that are gone."""
    there = {*ws.entered_ids()} - {*gone}
    return history.model_copy(update={
        name: {k: v for k, v in getattr(history, name).items() if k in there} for name in ("fica_parts", "fica_repaid")})


def _store(ws: Workspace, filed: SavedReturn | None, history: History, revision: str, now: str) -> FiledRecord:
    history = _of_documents(ws, history)
    data = {"filed": filed.model_dump(mode="json") if filed is not None else None, "history": history.model_dump(mode="json")}
    return FiledRecord(revision=ws.save_filed(data, expected_revision=revision, now=now), filed=filed, history=history)


def save_filed_return(ws: Workspace, raw: Mapping[str, Any], *, revision: str, now: str = "") -> FiledRecord:
    """Replace the form, its lines and boxes; the history stays. Raises :class:`FiledReturnError`, or
    :class:`~taxfill_core.workspace.WorkspaceConflictError` when ``revision`` is not the stored one."""
    filed = read_filed(raw, ws.year)
    with ws._writing():
        return _store(ws, filed, load_filed_return(ws).history, revision, now)


def save_history(ws: Workspace, raw: Any, *, revision: str, now: str = "", today: date | None = None) -> FiledRecord:
    """Replace the history; the lines stay."""
    history = read_history(raw, year=ws.year, today=today or date.today())
    with ws._writing():
        return _store(ws, load_filed_return(ws).filed, history, revision, now)


def forget_documents(ws: Workspace, *gone: str, now: str = "") -> None:
    """Before these documents are deleted: what was typed about them goes first. A file that cannot be read is left as it is;
    its page offers to delete it."""
    with ws._writing():
        try:
            record = load_filed_return(ws)
        except (FiledReturnError, WorkspaceVersionError):
            return
        if record.revision and (left := _of_documents(ws, record.history, *gone)) != record.history:
            _store(ws, record.filed, left, record.revision, now)


def delete_filed_return(ws: Workspace, *, now: str = "") -> bool:
    """Remove what was checked against the lines, then them and the history, which is about them. A damaged file goes too."""
    from taxfill_core.return_review import forget_deleted  # it reads the filed return with this module

    with ws._writing():
        forget_deleted(ws, filed=True, now=now)
        return ws.delete_filed(now=now)
