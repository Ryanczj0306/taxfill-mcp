"""Verification engine — dev plan section 10.

Verification is an INDEPENDENT pass over what is actually on disk: it never
imports the filler. The small value normalizers below deliberately
reimplement the filler's documented rendering rules so a filler bug cannot
hide behind shared code. Every check maps to a known pitfall id where one
exists (``knowledge/pitfalls.yaml``), and every report lists those pitfalls
as PASS/FAIL so agents and users see the self-check happening.

Documented rendering rules (mirror of the filler's spec, on purpose):

* **money** lines are filled in WHOLE DOLLARS: IRS rounding (50 cents or
  more rounds away from zero), rendered as a plain integer string with no
  commas, currency symbols, or cents (``1234.50 -> "1235"``, ``-2.5 -> "-3"``).
  A ``format: money_comma_cells`` line (a comb whose printed face spends
  cells on commas: the OR Form OR-40 dollar boxes) is written comma-grouped
  (``1,234,567``); :func:`parse_money` drops the commas on the way back, so
  the line verifies, and relations and the recompute see the number.
  A ``format: money_parentheses`` line (Form 1040-X columns A-C and line 19:
  "Show any negative numbers ... in parentheses") writes a negative amount as
  ``(123)``; it reads back as -123, and a ``-123`` on such a line is a
  different rendering, so an assertion of -123 FAILs against it (JX1);
* **comb** fields — and any field with ``format: ssn_digits_only`` — take
  DIGITS ONLY; dashes overflow comb cells (pitfall P-001). The exception is
  ``format: ssn_dash_cells``, an 11-cell comb whose printed face puts a dash
  in cells 4 and 7: it is written 'ddd-dd-dddd'. Every such line is compared
  by its digits, so a value written with or without its dashes verifies;
* plain **text** is stripped and internal whitespace runs collapse to one
  space;
* **checkboxes** carry the pack's ``on_state`` when checked and ``"/Off"``
  (or no ``/V`` at all) when not.

Relation grammar (``pack.relations``)::

    relation := expr '==' expr [ 'unless' GUARD ]
    expr     := term (('+' | '-') term)*
    term     := unary (('*' | '/') unary)*
    unary    := '-' unary | atom
    atom     := NUMBER | LINE | '(' expr ')'
              | ('max' | 'min') '(' expr (',' expr)* ')'
              | 'sum' '(' LINE '..' LINE ')'
    LINE     := [0-9]+[a-z]?          e.g. '9', '24', '1a'
              | [0-9]+[a-z]? ('_' [A-Za-z0-9]+)+   e.g. '1z_A' (a column suffix; JW2c)
              | word id               e.g. 'L1e' (letter-led identifier)
              | either, then ('.' segment)*   e.g. '10.a', 'ai.27.d' (dotted keys)
    GUARD    := the line key of one CHECKBOX line of the same pack   e.g. 'alt_tax_method'

The ``unless`` clause (Phase K JK28, 2026-10-16) is for a face that prints a box telling the reader a line is computed
another way: IA 1040's "Check if using alternate tax (line 5), tax reduction calculation (line 12), or low-income
exemption", whose Income Tax Reduction Worksheet (41-146) puts its own amount on line 12, so ``12 == max(7 - 11, 0)``
fails that correct return. ``12 == max(7 - 11, 0) unless alt_tax_method`` is reported SKIPPED (visible, never failing
``ok``) while the box is checked in the on-disk dump — the box's export value, e.g. IA's recycled ``/Spouse over 65``,
not ``/Off`` — and is evaluated as usual while it is not. :func:`verify_form` and :func:`verify_filing` read the box
from the PDF; a bare :func:`relations` call reads it from its ``fields`` dump, and without one every guard reads as
unchecked, so the relation is enforced (a guard only ever suspends a check the PDF itself shows the filer opted out
of). The pack schema validates the clause at load (``schemas.formpack.split_relation_guard``: one guard, after the
equation, naming a checkbox line of the pack) and rejects it in ``cross_form`` rules.

Disambiguation rule: a bare integer token (e.g. ``24``) is a LINE REFERENCE
when the pack's field map or the supplied values contain that line key;
otherwise it is a numeric literal (so ``37 == max(0, 24 - 33)`` reads ``0``
as zero). Tokens with a letter suffix and word identifiers are always line
references. ``sum()`` range endpoints must share the same numeric prefix and
carry single lowercase-letter suffixes; the range expands inclusively
(``1a..1h`` -> 1a, 1b, ..., 1h). A referenced line with no supplied value is
treated as 0 (IRS blank-means-zero), but every blank-as-zero substitution is
listed in the report. Evaluation is EXACT-DECIMAL arithmetic (never binary
floats — a multi-operand cent-level sum landing exactly on the .50 boundary
must round like the IRS says, not like float accumulation drifts). Both
sides are compared in whole dollars: exact integer equality after IRS
rounding. Non-finite or non-numeric operand values become FAIL checks (a
data failure, never a crash); only malformed relation STRINGS raise
ValueError (a pack-authoring error).

Disk is the source of truth for relation math and the recompute pass: the
numeric value of every money line found in the on-disk dump is parsed from
the dump itself, and any caller-supplied ``values`` entry for an on-disk
money line is cross-checked against it — divergence is a FAIL. Supplied
values only SUPPLEMENT lines absent from the dump (e.g. another form's
carry-over amounts). A self-consistent ``values`` dict can therefore never
green-light a PDF whose disk state was never checked.

A relation may also read a checkbox or a text line (P-047): a ticked box is
1 and an unticked one 0, a text line is the number typed there (blank 0; a
word FAILs). DE PIT-RES 2023's "Enter number of boxes checked on Line 26b" is
``26b.boxes_checked == 26b.spouse_over_60 + 26b.self_over_60``. Here too the
dump wins over ``values``; no other check reads these lines as numbers.

Cross-form grammar (``pack.cross_form``): ``<ref> == <ref>`` where each ref
is either a local line id or ``<form_key>.<line>`` (split at the FIRST dot).
``form_key`` is the caller-assigned key of another :class:`FilingItem`
passed to :func:`verify_filing`. A rule states the usual return; what the
forms allow beside it (a part that stays blank, several copies of a form, the
statement of a year with two residencies) is in :mod:`taxfill_core.cross_form`,
which works all rules.

Investment chain (P1-09b, :func:`_investment_checks`): engine checks no
``<ref> == <ref>`` rule can express, reported in the same cross_form
section. Schedule D rows 1b, 2, 3, 8b, 9 and 10 (columns d, e, g, h) equal
the sum of the line 2 totals of EVERY Form 8949 item whose part has that
row's box checked (A/G -> 1b, B/H -> 2, C/I -> 3, D/J -> 8b, E/K -> 9,
F/L -> 10; G-L from 2025), the Form 1040 capital gain line (form_lines
``f1040.capital_gain``) equals line 16 when a gain, minus line 21 when a
loss, 0 when zero, and line 21 is the smaller of the loss and $3,000
($1,500 married filing separately, read off the filing's Form 1040).

Amended returns (JX1, P-042, :func:`_amended_return_checks`): a Form 1040-X's
column C equals the corrected Form 1040 it attaches (the one federal Form
1040 or 1040-NR item of its year; two FAIL, none is SKIPPED with the face's
"Attach a completed Form 1040, 1040-SR, or 1040-NR" caution) line by line
through the year's form_lines keys, lines 12 and 15 adding Schedule 3's
lines; beside a Form 1040-NR its page 1 carries no amount (the paper
procedure); its header year is the pack's and a line 23 amount names a later
year (verify_form checks the header too).

Clipping heuristic (pitfall P-001): the font size is parsed from the
widget's ``/DA`` default-appearance string (``<size> Tf``); ``0 Tf`` means
auto-size and is safe. Otherwise the value's advance at that size — each
glyph's Helvetica AFM width, or exactly 0.6 em a glyph when the /DA font is a
Courier face (Phase J JS3c: the face is resolved through the AcroForm /DR
/BaseFont, falling back to Acrobat's Courier aliases /Cour /CoBo /CoOb /CoBO),
or the font's own /Widths when its /DR font is another face that carries them
(Phase K JEe3: ND-1's Verdana, IA 1040's Calibri; ink to the full advance)
— is compared against the room INSIDE the widget: its width less the border
the viewer draws on each side, 1 pt when the widget declares none (Phase K
JEe: renders cut the last glyph of a value that fills the rect edge to edge;
the measurements are in :mod:`taxfill_core.textfit`, the one measure fill_form
and verify share). A comb box with a /MaxLen prints a character a cell, so
only its MaxLen counts. A missing
``/DA`` conservatively assumes 10 pt. A multiline widget (``/Ff`` bit 13)
wraps, so its wrapped lines (0.5 em a character, the average Helvetica
glyph) are counted against the rows its height holds.
A pack ``maxlen`` binds a scanned widget that has no ``/MaxLen`` of its own
(Phase J JEa). An empty or whitespace-only value is never a clipping
candidate, in the widget scan or the pack-maxlen fallback: nothing visible
prints (WV IT-140's untouched state-picker combos hold five spaces under a
maxlen-2 hint).

ReadOnly text widgets (``/Ff`` bit 1) and the clipping scan: the flag does
NOT mean "the filler never writes it". Packs deliberately keep over a
thousand ReadOnly widgets MAPPED — a state DOR sets the bit on cells its own
JavaScript owns (running totals, the page-2/3/4 name + SSN mirror cells) and
taxfill never runs that JavaScript, so the filler must write them or they
file BLANK (pitfall P-007 class 4; the per-pack allowlist lives in
``tests/test_readonly_widget_mapping.py``). A ReadOnly widget is therefore
scanned exactly when the pack's field map BINDS its qualified name — the
filler could have written it — and skipped otherwise: an unmapped ReadOnly
widget holds a value baked into the blank (NC D-400's fixed-18pt "PRINT"
margin banner, IL-1040's "Help" tooltip) that the user can neither change
nor see clipped, and those false positives are why the skip exists at all.
Callers with a pack in scope (:func:`verify_form`, :func:`verify_filing`)
thread :func:`bound_widget_names` into the reader; a bare
:func:`clipping_scan` / :func:`read_text_widgets` call on a path with no
``bound_names`` keeps every ReadOnly widget out of the scan, because without
the field map it cannot tell a mirror cell from a banner. Until 2026-09-11
the collector skipped every ReadOnly widget unconditionally, so a mapped
ReadOnly widget was reachable only through a pack ``maxlen`` hint — no check
of the widget's own /MaxLen or width, and nothing at all for a hint-less
binding — on exactly the field shape P-001 exists for (WI Form 1's ReadOnly
maxlen-3/2/4 SSN mirror cells).

Binding is necessary but not sufficient: "the pack maps it" says the filler
COULD have written a widget, not that THIS fill did. A pack can map a
ReadOnly widget whose value the DOR baked into the blank (AL-40 2023 once
mapped its twelve instruction panels, MO-1040 its five checkbox captions),
and a fill that never supplies that line leaves the blank's text in place —
so the widened scan FAILed P-001 on every real AL/MO fill over text the filer
never wrote. :func:`verify_form` and :func:`verify_filing` therefore also
compare each mapped ReadOnly widget against the pack's sha-pinned blank and
skip it while its /V is still byte-identical to the blank's (the filler never
rewrites a line it was not given, so an untouched widget keeps the blank's
exact value). The blank is looked up in the local fetch cache only — verify
never downloads — and when it is not there every mapped ReadOnly widget is
scanned and each such FAIL says the blank could not be consulted — fail
loud, not blind. ``test_verify_readonly_sweep.py`` holds every repo pack to
zero clipping FAILs on a one-line fill, and to mapping no ReadOnly widget
whose blank text already clips — so for a shipped pack even the no-blank
fallback cannot FAIL on text the fill did not write.

Page-header mirrors (Phase K JK28): a pack that declares ``mirrors`` (a line
repeating other lines at the top of a later page, CA Form 540's "Your name:" /
"Your SSN or ITIN:" on Sides 2-6) gets one identity check per mirror,
:func:`mirror_checks`. The value a header must hold is computed from the
values ON DISK with ``schemas.formpack.mirror_ladder`` (the template's full
value, then the abbreviations the pack's ``mirror_abbreviations`` allow) and
measured against the mirror's own widgets with ``taxfill_core.textfit``: the
functions the filler builds mirrors with. Those are shared on purpose, unlike
the normalizers above: the template language and the box arithmetic must mean
one thing on both sides, and the check stays independent where it matters,
because its inputs are read back from the PDF, never taken from the filler or
the caller. A header its box cuts off FAILs, and so does an abbreviation of a
value that fits; an abbreviation passes only when the full value does not fit
and it does. A value written with digits, dashes and spaces only is compared
by its digits (an SSN dashed on one side and not the other is the same number).
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from taxfill_core.datadir import home_display, user_path
# fetch's own URL -> cache-file lookup (never a download): verify FINDS a pinned blank, it never fetches one.
from taxfill_core.fetch import cached_blank_path
from taxfill_core.knowledge import FormLineError, assert_pack_filing_grade, form_line, form_line_entry
from taxfill_core.schemas.formpack import (
    MONEY_PARENTHESES,
    SSN_DASH_CELLS,
    SSN_DASH_CELLS_MAXLEN,
    SSN_DASH_CELLS_RE,
    SSN_DIGITS_ONLY,
    SSN_FORMATS,
    FormPack,
    PackField,
    mirror_digit_lines,
    mirror_ladder,
    mirror_order,
    mirror_sources,
    mirror_words,
    split_relation_guard,
    ssn_dash_cells_text,
)
from taxfill_core.textfit import (
    BORDER_PT,
    CUT_TOLERANCE_PT,
    Fit,
    FontWidths,
    WidgetBox,
    advance,
    font_widths,
    ink_overrun,
    is_bold,
    widget_box,
    widget_inset,
)
from taxfill_core.textfit import fit as box_fit

__all__ = [
    "AssertionCheck",
    "CheckboxCheck",
    "ClippingCheck",
    "CrossFormCheck",
    "FilingItem",
    "IdentityCheck",
    "PitfallCheck",
    "RecomputeCheck",
    "RegressionDiff",
    "RelationCheck",
    "TextWidget",
    "VerifyReport",
    "assertion_diff",
    "bound_widget_names",
    "checkbox_audit",
    "clipping_scan",
    "digits_only",
    "independent_recompute",
    "irs_round",
    "mirror_checks",
    "normalize_text",
    "parse_money",
    "qualified_field_name",
    "read_pdf_fields",
    "read_text_widgets",
    "regression_diff",
    "relations",
    "render_money",
    "verify_filing",
    "verify_form",
]

Status = Literal["PASS", "FAIL", "SKIPPED"]
PASS: Status = "PASS"
FAIL: Status = "FAIL"
# SKIPPED marks a check that could not be evaluated in this run (e.g. a
# cross_form rule whose target form is legitimately not part of the filing).
# Skipped checks stay visible in the report but never flip ``ok`` — silence
# would hide them, FAIL would reject legitimate filings.
SKIPPED: Status = "SKIPPED"

# --- Clipping-scan constants (documented in the module docstring) ----------
_AVG_CHAR_WIDTH_RATIO = 0.5  # average Helvetica glyph width as a fraction of font size
_MONOSPACE_CHAR_WIDTH_RATIO = 0.6  # every Courier glyph is 600/1000 em: exact, not an average (JS3c)
_DA_FONT_RE = re.compile(r"/([^\s/()<>\[\]{}%]+)\s+\d+(?:\.\d+)?\s+Tf")
_COURIER_ALIASES = frozenset({"Cour", "CoBo", "CoOb", "CoBO"})  # Acrobat's /DR names for the four Courier faces
_LINE_HEIGHT_RATIO = 1.2  # a wrapped line's height as a multiple of the font size (multiline boxes)
_MULTILINE_FLAG = 1 << 12  # /Ff bit 13
_COMB_FLAG = 1 << 24  # /Ff bit 25: with a /MaxLen, one character a cell across the width


def _quadding(own: object, default: object) -> int:
    """A widget's /Q (its own or inherited), else the AcroForm's, else 0; anything but 0, 1 or 2 reads as 0."""
    for value in (own, default):
        try:
            q = int(value)  # type: ignore[call-overload]
        except (TypeError, ValueError):
            continue
        return q if q in (0, 1, 2) else 0
    return 0
_DEFAULT_FONT_SIZE = 10.0  # conservative assumption when a widget carries no /DA
_FONT_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s+Tf")

_NON_DIGIT_RE = re.compile(r"\D+")
_WS_RE = re.compile(r"\s+")
_LETTER_RANGE_ENDPOINT_RE = re.compile(r"(\d+)([a-z])")


# ---------------------------------------------------------------------------
# Normalizers — small, pure, and intentionally duplicated from the filler's
# documented rules so verification stays an independent pass.
# ---------------------------------------------------------------------------


def irs_round(value: int | float | str | Decimal) -> int:
    """Round to whole dollars per IRS rules: 50 cents or more rounds away from zero."""
    try:
        decimal_value = value if isinstance(value, Decimal) else Decimal(str(value).strip())
        if not decimal_value.is_finite():  # NaN/Infinity slip through Decimal()
            raise InvalidOperation
        with localcontext() as ctx:
            ctx.prec = 50  # quantize raises above the default 28-digit context
            return int(decimal_value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError(
            f"cannot round {value!r} to whole dollars — pass a finite number "
            f"(digits with an optional sign and decimal point)"
        ) from None


def digits_only(value: str) -> str:
    """Strip every non-digit character (comb / ssn_digits_only rendering)."""
    return _NON_DIGIT_RE.sub("", value)


def normalize_text(value: str) -> str:
    """Strip and collapse internal whitespace runs to single spaces."""
    return _WS_RE.sub(" ", value.strip())


def render_money(value: int | float | str | Decimal, parentheses: bool = False) -> str:
    """Whole-dollar rendering: plain integer string, no commas/symbols/cents.

    ``parentheses`` (a ``format: money_parentheses`` line, JX1) writes a negative amount as ``(123)``."""
    whole = irs_round(value)
    if parentheses and whole < 0:
        return f"({-whole})"
    return str(whole)


def parse_money(raw: object) -> Decimal | None:
    """Parse a money value from a filled field or an intended value.

    Accepts numbers and strings with optional '$', thousands commas, spaces,
    a leading '-', or accountant parentheses for negatives ('(123)' -> -123).
    Returns None for blank, non-numeric, or non-finite input ('NaN' and
    'Infinity' are not money; callers decide how to report None).
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float, Decimal)):
        parsed = Decimal(str(raw))
        return parsed if parsed.is_finite() else None
    text = str(raw).strip()
    if not text:
        return None
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    text = text.replace("$", "").replace(",", "").replace(" ", "")
    if text.startswith("-"):
        negative = not negative
        text = text[1:]
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if not value.is_finite():  # Decimal() accepts 'NaN'/'Infinity'; money is finite
        return None
    return -value if negative else value


def _checkbox_is_on(raw: str | None) -> bool:
    """A checkbox is off when /V is absent, empty, or any spelling of /Off."""
    if raw is None:
        return False
    text = raw.strip()
    if not text:
        return False
    return text.lstrip("/").casefold() != "off"


def _checkbox_member_selected(pack: FormPack, pack_field: PackField, fields: Mapping[str, str]) -> bool:
    """True when this group member is the SELECTED option, not just non-/Off.

    Several radio options can share ONE AcroForm field (e.g. filing-status
    c1_3[0] with states /1../5): every member then reads the SAME on-disk
    value, so :func:`_checkbox_is_on` is True for all of them even though one
    option is selected. The selected member is the one whose ``on_state``
    equals the field's value; members on their OWN field read their own
    on_state when checked and /Off otherwise — so matching on_state is the
    one rule that is correct for both shapes.
    """
    raw = _lookup_raw(pack, pack_field, fields)
    if not _checkbox_is_on(raw):
        return False
    on_state = pack_field.on_state or "/1"
    return raw.strip().lstrip("/").casefold() == on_state.strip().lstrip("/").casefold()


def _coerce_checkbox_state(value: object, on_state: str) -> bool:
    """Interpret an intended checkbox value as checked/unchecked."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    text = str(value).strip()
    if text == on_state:
        return True
    low = text.casefold()
    if low in ("", "off", "/off", "false", "no", "n", "0"):
        return False
    if low in ("true", "yes", "y", "x", "on", "1"):
        return True
    if text.startswith("/"):
        # A slash-led PDF state name that is neither this field's on_state
        # nor /Off: never coerce it to 'checked' — the agent asserted a
        # wrong export value and must be told, not silently passed.
        raise ValueError(
            f"checkbox value {value!r} is ambiguous — it looks like a PDF state name but is neither "
            f"this field's on_state {on_state!r} nor '/Off'; supply true/false (or yes/no), or the "
            f"exact on_state from the pack (the filler writes the pack's on_state when true and /Off "
            f"when false)"
        )
    raise ValueError(
        f"checkbox value {value!r} is ambiguous — supply true/false (or yes/no); "
        f"the filler writes the pack's on_state when true and /Off when false"
    )


def expected_rendering(pack_field: PackField, value: object) -> str:
    """What the filler's documented rules would write to disk for ``value``."""
    if pack_field.type == "checkbox":
        on_state = pack_field.on_state or "/1"
        return on_state if _coerce_checkbox_state(value, on_state) else "/Off"
    if value is None or (isinstance(value, str) and not value.strip()):
        return ""  # an intentional "this line must be blank" assertion
    if pack_field.type == "money":
        parsed = parse_money(value)
        if parsed is None:
            raise ValueError(
                f"line '{pack_field.line}': expected money value {value!r} is not a "
                f"number — pass digits with an optional sign/decimal point "
                f"(the form is filled in whole dollars)"
            )
        return render_money(parsed, parentheses=pack_field.format == MONEY_PARENTHESES)
    text = str(value)
    if pack_field.comb or pack_field.format in SSN_FORMATS:
        # P-026: the literal 'NRA' belongs in the MFS entry space, never in an SSN or
        # comb box, and the filler refuses it there. It still survives normalization on
        # EVERY such line so it can never digit-strip to "": an assertion of 'NRA' fails
        # against a blank box, and a box that holds 'NRA' (a PDF filled before the fix)
        # fails an assertion of the real number or of a blank.
        if text.strip().upper() == "NRA":
            return "NRA"
        return digits_only(text)
    return normalize_text(text)


def normalize_on_disk(pack_field: PackField, raw: str) -> str:
    """Normalize an on-disk raw value with the same rules as the intended side."""
    if pack_field.type == "checkbox":
        return raw if _checkbox_is_on(raw) else "/Off"
    if not raw.strip():
        return ""
    if pack_field.type == "money":
        parsed = parse_money(raw)
        if parsed is None:
            return normalize_text(raw)
        if pack_field.format == MONEY_PARENTHESES and irs_round(parsed) < 0 and "(" not in raw:
            return render_money(parsed)  # '-123' where the form wants '(123)': never equal to the expected side
        return render_money(parsed, parentheses=pack_field.format == MONEY_PARENTHESES)
    if pack_field.comb or pack_field.format in SSN_FORMATS:
        if raw.strip().upper() == "NRA":  # P-026: see expected_rendering
            return "NRA"
        return digits_only(raw)
    return normalize_text(raw)


def qualified_field_name(pack: FormPack, pack_field: PackField) -> str:
    """Fully qualified AcroForm name: ``<acroform_root>.<field path>``.

    Flat AcroForms (e.g. CA FTB) have top-level field names and an empty
    ``acroform_root``, so the name is the field itself with no leading dot.
    """
    return f"{pack.acroform_root}.{pack_field.field}" if pack.acroform_root else pack_field.field


def _lookup_raw(pack: FormPack, pack_field: PackField, fields: Mapping[str, str]) -> str | None:
    """Find the on-disk raw value for a pack field in a field dump.

    Tries the fully qualified name first, then the bare field path (tolerates
    packs whose ``field`` already includes the root).
    """
    qualified = qualified_field_name(pack, pack_field)
    if qualified in fields:
        return fields[qualified]
    if pack_field.field in fields:
        return fields[pack_field.field]
    return None


def bound_widget_names(pack: FormPack) -> frozenset[str]:
    """Every AcroForm name the filler could write for ``pack`` — its bound widgets.

    Both spellings :func:`_lookup_raw` tolerates are included for every
    field: ``<acroform_root>.<field>`` and the bare ``field`` (flat state
    AcroForms have an empty root; a few packs carry the root inside
    ``field``). This is the set :func:`read_text_widgets` consults to decide
    whether a ReadOnly text widget could have been written by the filler
    (collect it) or can only hold a value baked into the blank (skip it). It
    is the first of two filters: :func:`verify_form` / :func:`verify_filing`
    also drop a bound ReadOnly widget still holding the pinned blank's own
    value — see the module docstring.
    """
    names: set[str] = set()
    for pack_field in pack.fields:
        names.add(qualified_field_name(pack, pack_field))
        names.add(pack_field.field)
    return frozenset(names)


# ---------------------------------------------------------------------------
# Result models
# ---------------------------------------------------------------------------


class AssertionCheck(BaseModel):
    """One line of the assertion diff: intended value vs what is on disk."""

    model_config = ConfigDict(extra="forbid")

    line: str
    status: Status
    expected: str
    actual: str | None = None
    detail: str


class RelationCheck(BaseModel):
    """One pack relation evaluated against the supplied line values."""

    model_config = ConfigDict(extra="forbid")

    relation: str
    status: Status
    lhs: int | None = None
    rhs: int | None = None
    blank_as_zero: list[str] = Field(default_factory=list)
    detail: str


class RecomputeCheck(BaseModel):
    """One line of the independent recompute pass (no-LLM-arithmetic rule)."""

    model_config = ConfigDict(extra="forbid")

    line: str
    status: Status
    filled: int | None = None
    recomputed: int
    detail: str


class ClippingCheck(BaseModel):
    """One filled text widget/field checked for MaxLen and width overflow."""

    model_config = ConfigDict(extra="forbid")

    name: str
    status: Status
    detail: str


class CheckboxCheck(BaseModel):
    """One required checkbox or checkbox group audited for an answer."""

    model_config = ConfigDict(extra="forbid")

    group: str
    status: Status
    members: list[str] = Field(default_factory=list)
    detail: str


class IdentityCheck(BaseModel):
    """One identity field compared across every form in the filing."""

    model_config = ConfigDict(extra="forbid")

    field: str
    status: Status
    values: dict[str, str] = Field(default_factory=dict, description="form_key -> normalized on-disk value.")
    detail: str


class CrossFormCheck(BaseModel):
    """One cross-form relation ('1k == sched_oi.L1e') across filing items."""

    model_config = ConfigDict(extra="forbid")

    form_key: str
    relation: str
    status: Status
    lhs: int | None = None
    rhs: int | None = None
    blank_as_zero: list[str] = Field(default_factory=list)
    detail: str


class RegressionDiff(BaseModel):
    """Field-level diff vs a baseline dump, proving only intended fields changed.

    Informational by design: the verifier cannot know which changes were
    intended, so this section never flips :attr:`VerifyReport.ok` — the
    caller compares the diff against the change it meant to make.
    """

    model_config = ConfigDict(extra="forbid")

    added: dict[str, str] = Field(default_factory=dict, description="name -> new value (absent from baseline).")
    removed: dict[str, str] = Field(default_factory=dict, description="name -> old value (absent from current dump).")
    changed: dict[str, tuple[str, str]] = Field(default_factory=dict, description="name -> (old, new).")

    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.changed)


class PitfallCheck(BaseModel):
    """One known-pitfall self-check (knowledge/pitfalls.yaml) shown PASS/FAIL."""

    model_config = ConfigDict(extra="forbid")

    id: str
    status: Status
    detail: str


class TextWidget(BaseModel):
    """Geometry + appearance of one text widget, as the clipping scan needs it."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value: str = ""
    max_len: int | None = Field(default=None, ge=1, description="PDF /MaxLen (e.g. comb cell count).")
    da: str | None = Field(
        default=None,
        description="PDF /DA default-appearance string, e.g. '/Helv 9 Tf 0 g'; '0 Tf' means auto-size.",
    )
    rect_width: float = Field(default=0.0, ge=0.0, description="Widget rectangle width in points; 0 when unknown.")
    rect_height: float = Field(default=0.0, ge=0.0, description="Widget rectangle height in points; 0 when unknown.")
    multiline: bool = Field(
        default=False,
        description="/Ff bit 13 (Multiline): the viewer WRAPS the text, so the width heuristic counts lines (JEa).",
    )
    monospace: bool | None = Field(
        default=None,
        description=(
            "The /DA font is a Courier face, so every glyph is 0.6 em and the width estimate uses 0.6, not "
            "the Helvetica average 0.5 (JS3c). read_text_widgets resolves it through the AcroForm /DR "
            "/BaseFont; None (a record built by hand) infers it from the /DA name — Acrobat's Courier aliases."
        ),
    )
    read_only: bool = Field(
        default=False,
        description=(
            "PDF /Ff bit 1 (ReadOnly) is set. Only widgets the pack's field map binds are "
            "collected with this flag — a form-computed or mirrored cell the filler has to "
            "write itself (P-007 class 4); unmapped ReadOnly widgets are never collected."
        ),
    )
    inset: float = Field(
        default=BORDER_PT,
        ge=0.0,
        description=(
            "Points the viewer gives up on EACH side of the box to its border (textfit.widget_inset: the /BS or "
            "/Border width, 1 when none is declared). The width test measures against the width less twice this "
            "(Phase K JEe)."
        ),
    )
    comb: bool = Field(
        default=False,
        description="/Ff bit 25 (Comb): with a /MaxLen the viewer prints one character a cell, so width is not measured.",
    )
    bold: bool | None = Field(
        default=None,
        description=(
            "The /DA font is a bold face (thinner side bearings, so less of an overrun is absorbed); None: unknown, "
            "measured with the thinner of both weights (textfit.bearings, Phase K JEe)."
        ),
    )
    quadding: int = Field(
        default=0,
        ge=0,
        le=2,
        description=(
            "/Q, the field's (or the AcroForm's) alignment: 0 left, 1 centred, 2 right. A centred value overruns on "
            "both sides and a right-aligned one on the left (textfit.ink_overrun, Phase K JEe)."
        ),
    )
    font_widths: FontWidths | None = Field(
        default=None,
        description=(
            "The /DA font's /Widths when its AcroForm /DR font is a face other than Helvetica, Arial, Courier or Times "
            "and carries them (ND-1's Verdana, IA 1040's Calibri): the advance the viewer lays the value out by "
            "(textfit.font_widths, Phase K JEe3). None: the Helvetica or Courier measure."
        ),
    )


class VerifyReport(BaseModel):
    """Aggregated verification report for one form or a whole filing.

    ``ok`` is True only when every check in every section passes —
    except :attr:`regression`, which is informational (see RegressionDiff).
    ``pitfall_checks`` always covers at least P-001 (clipping) and P-003
    (required checkboxes); :func:`verify_filing` adds P-002
    (address/identity), and :func:`verify_form` adds it when
    ``confirmed_current_address`` is supplied.
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    form_keys: list[str] = Field(default_factory=list)
    assertions: list[AssertionCheck] = Field(default_factory=list)
    relations: list[RelationCheck] = Field(default_factory=list)
    recompute: list[RecomputeCheck] = Field(default_factory=list)
    clipping: list[ClippingCheck] = Field(default_factory=list)
    checkboxes: list[CheckboxCheck] = Field(default_factory=list)
    identity: list[IdentityCheck] = Field(default_factory=list)
    cross_form: list[CrossFormCheck] = Field(default_factory=list)
    regression: RegressionDiff | None = None
    blank_as_zero: list[str] = Field(default_factory=list)
    pitfall_checks: list[PitfallCheck] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# PDF reading — thin, isolated pypdf layer (everything else works on dicts)
# ---------------------------------------------------------------------------


def _pdf_text(value: object) -> str:
    """Decode a PDF string value to str (pypdf can hand back raw bytes).

    pypdf returns a ByteStringObject (a ``bytes`` subclass) when a string is
    not valid PDFDocEncoding/UTF-16; plain ``str()`` would render ``b'...'``.
    """
    if isinstance(value, bytes):
        if value.startswith((b"\xfe\xff", b"\xff\xfe")):
            try:
                return value.decode("utf-16")
            except UnicodeDecodeError:
                pass
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return value.decode("latin-1")
    return str(value)


_INHERITED_FIELD_KEYS = ("/FT", "/Ff", "/V")


def pdf_field_dicts(reader: object) -> dict[str, Mapping]:
    """``{fully_qualified_field_name: field dict}`` — pypdf's ``get_fields()``, or a walk when pypdf cannot build it.

    pypdf 6's ``get_fields()`` raises ``KeyError('/AP')`` on a radio field one of whose kid widgets carries no
    /AP dictionary at all: AZ Form 140NR 2023's "Filing Status" (four kids, no appearance, no on-state name), and AZ
    Form 140PY 2023's "Filing Status" (four kids) and "Res Status" (two kids), likewise without /AP.
    Only that error falls back. The walk follows /AcroForm /Fields and /Kids and keys every node that carries a
    /T by its dotted qualified name, as ``get_fields()`` does; each value carries the node's own keys plus the
    inherited /FT, /Ff and /V, which is what the callers read.
    """
    try:
        return reader.get_fields() or {}  # type: ignore[attr-defined]
    except KeyError as exc:
        if exc.args != ("/AP",):
            raise
    acroform = reader.trailer["/Root"].get("/AcroForm")  # type: ignore[attr-defined]
    out: dict[str, Mapping] = {}
    if acroform is None:
        return out
    fields = acroform.get_object().get("/Fields")
    stack = [(ref, "", {}) for ref in reversed(fields.get_object() if fields is not None else [])]
    seen: set[int] = set()
    while stack:
        ref, prefix, inherited = stack.pop()
        node = ref.get_object()
        if id(node) in seen:
            continue
        seen.add(id(node))
        title = node.get("/T")
        name = f"{prefix}.{title}" if prefix and title else (str(title) if title else prefix)
        carried = dict(inherited)
        carried.update({key: node[key] for key in _INHERITED_FIELD_KEYS if key in node})
        if title:
            out[name] = {**carried, **{key: node[key] for key in node.keys() if key != "/Kids"}}
        kids = node.get("/Kids")
        for kid in reversed(kids.get_object() if kids is not None else []):
            stack.append((kid, name, carried))
    return out


def read_pdf_fields(pdf_path: str | Path) -> dict[str, str]:
    """Dump ``{fully_qualified_field_name: raw_value}`` from a filled PDF."""
    from pypdf import PdfReader  # local import keeps the pypdf layer isolated

    path = user_path(pdf_path)  # "~/..." as an agent types it (Phase K JK28); messages show "~" again
    if not path.is_file():
        raise FileNotFoundError(
            f"no PDF at {home_display(path)} — pass the filled PDF written by fill_form "
            f"(check the workspace drafts/ directory) or a blank from fetch_blank"
        )
    reader = PdfReader(str(path))
    raw_fields = pdf_field_dicts(reader)
    if not raw_fields:
        raise ValueError(
            f"{home_display(path)} has no AcroForm fields — it is not a fillable form; "
            f"re-download the blank with fetch_blank from the pack's official "
            f"source_url and refill it"
        )
    dump: dict[str, str] = {}
    for name, field in raw_fields.items():
        value = field.get("/V")
        dump[name] = "" if value is None else _pdf_text(value)
    return dump


def _inherited(obj: Mapping, key: str) -> object | None:
    """Resolve a possibly inherited PDF dictionary key via the /Parent chain."""
    node, hops = obj, 0
    while node is not None and hops < 64:
        if key in node:
            return node[key]
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
        hops += 1
    return None


def _widget_qualified_name(obj: Mapping) -> str:
    """Join /T parts up the /Parent chain into a fully qualified field name."""
    parts: list[str] = []
    node, hops = obj, 0
    while node is not None and hops < 64:
        title = node.get("/T")
        if title:
            parts.append(str(title))
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
        hops += 1
    return ".".join(reversed(parts))


def read_text_widgets(
    pdf_path: str | Path,
    *,
    bound_names: Collection[str] | None = None,
) -> list[TextWidget]:
    """Collect every text widget's value, /MaxLen, /DA and rect width via pypdf.

    ``bound_names`` is the set of qualified AcroForm names the filler could
    have written — :func:`bound_widget_names` of the pack being verified. A
    ReadOnly text widget (``/Ff`` bit 1) is collected only when its qualified
    name is in that set (its value came from the filler: a DOR-computed total
    or a page-2/3/4 name/SSN mirror the pack keeps mapped because taxfill
    never runs the form's JavaScript — P-007 class 4); every other ReadOnly
    widget is skipped, because its value is baked into the blank (NC D-400's
    "PRINT" banner, IL-1040's "Help" tooltip) and flagging it is a false
    positive. With ``bound_names=None`` (no pack in scope) ALL ReadOnly
    widgets are skipped — the reader cannot tell a mirror from a banner.

    The reader reads ONE PDF, so it cannot see the second filter the pack-
    aware callers apply: :func:`verify_form` / :func:`verify_filing` also skip
    a bound ReadOnly widget whose value is still the pinned blank's own (a
    mapped banner the fill never touched). A direct call with ``bound_names``
    therefore reports such a widget as-is.
    """
    from pypdf import PdfReader  # local import keeps the pypdf layer isolated

    path = user_path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"no PDF at {home_display(path)} — pass the filled PDF written by fill_form "
            f"(check the workspace drafts/ directory)"
        )
    reader = PdfReader(str(path))
    acroform = reader.trailer["/Root"].get("/AcroForm")
    default_da = acroform.get_object().get("/DA") if acroform is not None else None
    default_q = acroform.get_object().get("/Q") if acroform is not None else None
    base_fonts = _dr_base_fonts(acroform.get_object() if acroform is not None else None)
    dr_widths = _dr_font_widths(acroform.get_object() if acroform is not None else None)

    widgets: list[TextWidget] = []
    for page in reader.pages:
        for annot_ref in page.get("/Annots") or []:
            annot = annot_ref.get_object()
            if annot.get("/Subtype") != "/Widget":
                continue
            if _inherited(annot, "/FT") != "/Tx":
                continue
            # ReadOnly text widgets (Ff bit 1). The flag does NOT mean "the
            # filler never writes it": packs keep over a thousand ReadOnly
            # widgets MAPPED on purpose (state-DOR running totals and page-2/3/4
            # name + SSN mirror cells whose JavaScript taxfill never runs —
            # unmapped they would file BLANK; P-007 class 4). So: scan a
            # ReadOnly widget exactly when the pack BINDS its name (the filler
            # could have written it), and skip it otherwise — an unmapped
            # ReadOnly widget holds a value baked into the blank (NC D-400's
            # fixed-18pt "PRINT" banner, IL-1040's "Help" tooltip) that the
            # user can neither change nor see clipped, which is the false
            # positive the skip exists for.
            flags = _inherited(annot, "/Ff")
            read_only = flags is not None and bool(int(flags) & 1)
            name = _widget_qualified_name(annot)
            if read_only and (bound_names is None or name not in bound_names):
                continue
            rect = annot.get("/Rect")
            rect_width = abs(float(rect[2]) - float(rect[0])) if rect else 0.0
            rect_height = abs(float(rect[3]) - float(rect[1])) if rect else 0.0
            value = _inherited(annot, "/V")
            max_len = _inherited(annot, "/MaxLen")
            da = _inherited(annot, "/DA") or default_da
            widgets.append(
                TextWidget(
                    name=name,
                    value="" if value is None else _pdf_text(value),
                    max_len=int(max_len) if max_len is not None and int(max_len) >= 1 else None,
                    da=_pdf_text(da) if da is not None else None,
                    rect_width=rect_width,
                    rect_height=rect_height,
                    multiline=flags is not None and bool(int(flags) & _MULTILINE_FLAG),
                    monospace=_da_is_monospace(_pdf_text(da) if da is not None else None, base_fonts),
                    read_only=read_only,
                    inset=widget_inset(annot),
                    comb=flags is not None and bool(int(flags) & _COMB_FLAG),
                    quadding=_quadding(_inherited(annot, "/Q"), default_q),
                    bold=_da_is_bold(_pdf_text(da) if da is not None else None, base_fonts),
                    font_widths=_da_font_widths(_pdf_text(da) if da is not None else None, dr_widths),
                )
            )
    return widgets


# ---------------------------------------------------------------------------
# Assertion diff — every filled field re-read from disk vs intended values
# ---------------------------------------------------------------------------


def _nothing_to_write(value: object) -> bool:
    """None, blank text or a zero amount — what fill_form drops on an unfillable line (filler._is_empty_value)."""
    if value is None or isinstance(value, bool):
        return value is None
    text = value.strip() if isinstance(value, str) else str(value)
    if not text:
        return True
    try:
        return Decimal(text) == 0
    except (InvalidOperation, ValueError):
        return False


def hand_written_amounts(pack: FormPack, expected: Mapping[str, object] | None) -> dict[str, Decimal]:
    """The amounts ``expected`` declares for the pack's unfillable lines (P-036): line -> amount.

    An unfillable line is hand-written on the printed return, so the PDF cannot show it; a total that adds it must
    still include it. The caller declares the amount in ``expected`` and the relation math counts it. A value that
    is empty or not a plain amount declares nothing.
    """
    amounts: dict[str, Decimal] = {}
    for line, want in (expected or {}).items():
        if line not in pack.unfillable_lines or _nothing_to_write(want):
            continue
        amount = parse_money(want)
        if amount is not None:
            amounts[line] = amount
    return amounts


def _lines_read(equation: str, among: Collection[str]) -> list[str]:
    """The lines of ``among`` a relation's equation reads, members of a ``sum(a..b)`` range included."""
    if not among:
        return []
    tokens = _tokenize(equation)
    read: set[str] = set()
    for i, (kind, text) in enumerate(tokens):
        if kind not in ("lineid", "name"):
            continue
        read.add(text)
        if tokens[i + 1 : i + 2] == [("op", "..")] and i + 2 < len(tokens):
            start, end = _LETTER_RANGE_ENDPOINT_RE.fullmatch(text), _LETTER_RANGE_ENDPOINT_RE.fullmatch(tokens[i + 2][1])
            if start and end and start.group(1) == end.group(1):
                read.update(f"{start.group(1)}{chr(c)}" for c in range(ord(start.group(2)), ord(end.group(2)) + 1))
    return [line for line in among if line in read]


def hand_written_check(pack: FormPack, line: str, want: object) -> AssertionCheck:
    """The SKIPPED row for an amount the caller declares on an unfillable line (P-036).

    The PDF cannot show the line, so nothing is compared; the row tells the reader to hand-write it and says what
    the declaration did — counted by the relations that read the line, or by none (then nothing checked it).
    """
    amount = hand_written_amounts(pack, {line: want}).get(line)
    readers = [r for r in pack.relations if line in _lines_read(split_relation_guard(r)[0], [line])]
    if amount is None:
        effect = "It is not a plain amount, so no relation counted it"
    elif readers:
        effect = f"The relation(s) that read the line counted {irs_round(amount)}: " + "; ".join(readers)
    else:
        effect = ("No relation of this pack reads the line, so nothing checked the amount: every printed total "
                  "that includes it is the filer's to confirm")
    return AssertionCheck(
        line=line,
        status=SKIPPED,
        expected=str(want),
        detail=(
            f"line '{line}' is not on this PDF and cannot be: {pack.unfillable_lines[line].why}. Not checked — "
            f"hand-write {want!r} on the printed return's line. {effect}"
        ),
    )


def shared_field_checks(pack: FormPack, fields: Mapping[str, str]) -> list[AssertionCheck]:
    """FAIL for every field the pack declares shared between printed rows (P-036) that holds a value on disk.

    fill_form never writes one, but a value typed into the PDF afterwards (or written by another tool) prints on
    every row the field serves — the wrong-row defect the declaration exists to prevent.
    """
    rows: dict[str, list[str]] = {}
    for line, entry in pack.unfillable_lines.items():
        rows.setdefault(entry.field, []).append(line)
    checks: list[AssertionCheck] = []
    for name, lines in rows.items():
        root = f"{pack.acroform_root}." if pack.acroform_root else ""
        bare = name[len(root):] if root and name.startswith(root) else name
        qualified = f"{root}{bare}"
        raw = fields.get(qualified, fields.get(bare))
        if raw is None or not raw.strip() or raw.strip() == "/Off":
            continue
        checks.append(
            AssertionCheck(
                line=" / ".join(sorted(lines)),
                status=FAIL,
                expected="",
                actual=raw,
                detail=(
                    f"field '{qualified}' carries {raw!r}, and the blank prints that one field on more than one "
                    f"row (lines {sorted(lines)}): the value shows on each of them. Clear the field (refill the "
                    f"form with fill_form, which never writes it) and hand-write the amount on the row it "
                    f"belongs to"
                ),
            )
        )
    return checks


def assertion_diff(
    pack: FormPack,
    fields: Mapping[str, str],
    expected: Mapping[str, object],
) -> list[AssertionCheck]:
    """Per-line PASS/FAIL comparing on-disk values against intended values.

    Both sides are normalized with the documented rendering rules, so a
    formatting difference (commas, dashes, whitespace) that renders the same
    value passes, while a value difference fails. Render safety (clipping)
    is checked separately by :func:`clipping_scan` — a dashed SSN can match
    its intended digits here and still fail the clipping scan (P-001).
    """
    by_line = {f.line: f for f in pack.fields}
    checks: list[AssertionCheck] = []
    for line, want in expected.items():
        pack_field = by_line.get(line)
        if pack_field is None and line in pack.unfillable_lines:
            # P-036: the pack knows the line but the blank cannot take it, so the PDF has nothing to compare. An
            # empty value is the filler's "nothing to write" (the same record passes fill and verify); a value is the
            # amount the caller says is hand-written, which the relations count (hand_written_amounts).
            if _nothing_to_write(want):
                continue
            checks.append(hand_written_check(pack, line, want))
            continue
        if pack_field is None:
            checks.append(
                AssertionCheck(
                    line=line,
                    status=FAIL,
                    expected=str(want),
                    detail=(
                        f"line '{line}' is not in the {pack.form} pack's field map — "
                        f"list the valid line keys with get_form_map('{pack.form}', "
                        f"{pack.tax_year}) and resubmit using one of those"
                    ),
                )
            )
            continue
        try:
            want_rendered = expected_rendering(pack_field, want)
        except ValueError as exc:
            checks.append(AssertionCheck(line=line, status=FAIL, expected=str(want), detail=str(exc)))
            continue
        raw = _lookup_raw(pack, pack_field, fields)
        if raw is None:
            checks.append(
                AssertionCheck(
                    line=line,
                    status=FAIL,
                    expected=want_rendered,
                    detail=(
                        f"field '{qualified_field_name(pack, pack_field)}' is missing from "
                        f"the PDF dump — refill the form with fill_form, or fix the pack's "
                        f"acroform_root/field path if the blank truly lacks this field"
                    ),
                )
            )
            continue
        actual_normalized = normalize_on_disk(pack_field, raw)
        if actual_normalized == want_rendered:
            checks.append(
                AssertionCheck(
                    line=line,
                    status=PASS,
                    expected=want_rendered,
                    actual=raw,
                    detail=f"on-disk value matches the intended value for line '{line}'",
                )
            )
        else:
            checks.append(
                AssertionCheck(
                    line=line,
                    status=FAIL,
                    expected=want_rendered,
                    actual=raw,
                    detail=(
                        f"line '{line}': intended {want_rendered!r} but the PDF carries "
                        f"{raw!r} (normalized {actual_normalized!r}) — refill the line "
                        f"with fill_form and re-verify"
                    ),
                )
            )
    return checks


# ---------------------------------------------------------------------------
# Relation math — safe mini-evaluator (no eval()), grammar in module docstring
# ---------------------------------------------------------------------------

# A LINE may carry dot-separated segments ('10.a', 'ai.27.d' — a column of a table, formpacks/CONVENTIONS.md's
# dotted keys; Phase J JP5c). Floats match first ('0.10' stays a number), and a segment needs a character after
# its dot, so the range operator in 'sum(1a..1h)' still splits. A digit-led line may carry an underscore suffix
# ('1z_A', Schedule CA (540)'s column keys; JW2c): before, '1z_A' split into '1z' and '_A' and no relation could name it.
_TOKEN_RE = re.compile(
    r"(?P<ws>\s+)"
    r"|(?P<float>\d+\.\d+)"
    r"|(?P<lineid>\d+[a-z]?(?:_[A-Za-z0-9]+)*(?:\.[a-z0-9_]+)*)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[a-z0-9_]+)*)"
    r"|(?P<op>==|\.\.|[+\-*/(),])"
)


def _grammar_error(relation: str, reason: str) -> ValueError:
    return ValueError(
        f"could not parse relation '{relation}': {reason} — supported grammar is "
        f"'<expr> == <expr>' with + - * / parentheses, max(...), min(...), and "
        f"sum(1a..1h) ranges over digit+letter line ids; fix the relation string "
        f"in pack.yaml (see the verify module docstring for the full grammar)"
    )


def _tokenize(relation: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(relation):
        match = _TOKEN_RE.match(relation, pos)
        if match is None:
            raise _grammar_error(relation, f"unexpected character {relation[pos]!r} at position {pos}")
        if match.lastgroup != "ws":
            tokens.append((match.lastgroup or "", match.group()))
        pos = match.end()
    return tokens


class _Tokens:
    """A token stream with prescriptive parse errors."""

    def __init__(self, relation: str) -> None:
        self.relation = relation
        self.items = _tokenize(relation)
        self.pos = 0

    def peek(self) -> tuple[str | None, str | None]:
        if self.pos < len(self.items):
            return self.items[self.pos]
        return (None, None)

    def next(self) -> tuple[str, str]:
        kind, text = self.peek()
        if kind is None or text is None:
            raise _grammar_error(self.relation, "unexpected end of expression")
        self.pos += 1
        return kind, text

    def expect_op(self, op: str) -> None:
        kind, text = self.peek()
        if kind != "op" or text != op:
            found = repr(text) if kind is not None else "end of expression"
            raise _grammar_error(self.relation, f"expected '{op}' but found {found}")
        self.pos += 1


class _BadOperand(Exception):
    """A line value that is not a finite number (data failure, not grammar)."""

    def __init__(self, line: str, value: object) -> None:
        super().__init__(line)
        self.line = line
        self.value = value


def _parse_expr(toks: _Tokens, line_names: frozenset[str], resolve) -> Decimal:
    value = _parse_term(toks, line_names, resolve)
    while True:
        kind, text = toks.peek()
        if kind == "op" and text in ("+", "-"):
            toks.next()
            right = _parse_term(toks, line_names, resolve)
            value = value + right if text == "+" else value - right
        else:
            return value


def _parse_term(toks: _Tokens, line_names: frozenset[str], resolve) -> Decimal:
    value = _parse_unary(toks, line_names, resolve)
    while True:
        kind, text = toks.peek()
        if kind == "op" and text in ("*", "/"):
            toks.next()
            right = _parse_unary(toks, line_names, resolve)
            value = value * right if text == "*" else value / right
        else:
            return value


def _parse_unary(toks: _Tokens, line_names: frozenset[str], resolve) -> Decimal:
    kind, text = toks.peek()
    if kind == "op" and text == "-":
        toks.next()
        return -_parse_unary(toks, line_names, resolve)
    return _parse_atom(toks, line_names, resolve)


def _parse_args(toks: _Tokens, line_names: frozenset[str], resolve) -> list[Decimal]:
    toks.expect_op("(")
    args = [_parse_expr(toks, line_names, resolve)]
    while toks.peek() == ("op", ","):
        toks.next()
        args.append(_parse_expr(toks, line_names, resolve))
    toks.expect_op(")")
    return args


def _parse_sum_range(toks: _Tokens, resolve) -> Decimal:
    toks.expect_op("(")
    start_kind, start = toks.next()
    toks.expect_op("..")
    end_kind, end = toks.next()
    toks.expect_op(")")
    start_match = _LETTER_RANGE_ENDPOINT_RE.fullmatch(start) if start_kind == "lineid" else None
    end_match = _LETTER_RANGE_ENDPOINT_RE.fullmatch(end) if end_kind == "lineid" else None
    if (
        start_match is None
        or end_match is None
        or start_match.group(1) != end_match.group(1)
        or ord(end_match.group(2)) < ord(start_match.group(2))
    ):
        raise _grammar_error(
            toks.relation,
            f"sum() range '{start}..{end}' is invalid — endpoints must share the same "
            f"numeric prefix and carry single lowercase-letter suffixes in order, "
            f"e.g. sum(1a..1h)",
        )
    prefix = start_match.group(1)
    return sum(
        (
            resolve(f"{prefix}{chr(code)}")
            for code in range(ord(start_match.group(2)), ord(end_match.group(2)) + 1)
        ),
        Decimal(0),
    )


def _parse_atom(toks: _Tokens, line_names: frozenset[str], resolve) -> Decimal:
    kind, text = toks.next()
    if kind == "float":
        return Decimal(text)
    if kind == "lineid":
        if text.isdigit() and text not in line_names:
            return Decimal(text)  # bare integer not mapped anywhere -> numeric literal
        return resolve(text)
    if kind == "name":
        if toks.peek() == ("op", "("):
            if text == "sum":
                return _parse_sum_range(toks, resolve)
            if text in ("max", "min"):
                args = _parse_args(toks, line_names, resolve)
                return max(args) if text == "max" else min(args)
            raise _grammar_error(
                toks.relation, f"unknown function '{text}' — supported functions: max(), min(), sum()"
            )
        return resolve(text)
    if kind == "op" and text == "(":
        value = _parse_expr(toks, line_names, resolve)
        toks.expect_op(")")
        return value
    raise _grammar_error(toks.relation, f"unexpected token {text!r}")


def _eval_relation_sides(
    relation: str,
    values: Mapping[str, float | int | Decimal],
    line_names: frozenset[str],
) -> tuple[Decimal, Decimal, list[str]]:
    """Evaluate both sides of '<expr> == <expr>' in exact Decimal; returns (lhs, rhs, blanks)."""
    blanks: list[str] = []

    def resolve(line: str) -> Decimal:
        value = values.get(line)
        if value is None:
            blanks.append(line)
            return Decimal(0)
        if isinstance(value, bool):
            raise _BadOperand(line, value)
        try:
            # str() round-trips the shortest float repr, so 50.4 stays
            # exactly 50.4 — never the binary 50.39999... artifact.
            number = Decimal(str(value).strip())
        except InvalidOperation:
            raise _BadOperand(line, value) from None
        if not number.is_finite():
            raise _BadOperand(line, value)
        return number

    lhs, rhs = _parse_relation(relation, line_names, resolve)
    return lhs, rhs, list(dict.fromkeys(blanks))


def _parse_relation(relation: str, line_names: frozenset[str], resolve) -> tuple[Decimal, Decimal]:
    """Parse '<expr> == <expr>' (no guard clause), resolving each line through ``resolve``; returns (lhs, rhs)."""
    toks = _Tokens(relation)
    lhs = _parse_expr(toks, line_names, resolve)
    toks.expect_op("==")
    rhs = _parse_expr(toks, line_names, resolve)
    trailing_kind, trailing = toks.peek()
    if trailing_kind is not None:
        raise _grammar_error(relation, f"unexpected trailing token {trailing!r}")
    return lhs, rhs


def _check_grammar_only(relation: str, line_names: frozenset[str]) -> None:
    """Raise on a malformed equation without evaluating it (a SKIPPED relation's string must still be well formed).

    Every line resolves to 1, so no blank denominator can stop the parse halfway; a literal arithmetic failure such
    as ``1 / (1 - 1)`` is data, not grammar, and passes here as it would FAIL (not raise) when evaluated.
    """
    try:
        _parse_relation(relation, line_names, lambda _line: Decimal(1))
    except (ZeroDivisionError, InvalidOperation):
        pass
    except RecursionError:
        raise _grammar_error(relation, "the expression nests too deeply to evaluate — flatten the parentheses") from None


def evaluate_expression(
    expr: str,
    values: Mapping[str, float | int | Decimal],
    line_names: frozenset[str] | None = None,
) -> Decimal:
    """Evaluate ONE arithmetic expression in the relation grammar against ``values``.

    Supports ``+ - * /``, parentheses, ``max()/min()/sum(1a..1h)`` and line-id
    references — the same grammar the verifier uses for ``lhs == rhs`` relations,
    exposed here for one-sided evaluation. Missing/blank refs count as 0
    (IRS blank-means-zero). ``line_names`` is the set of ids that are real lines
    (a bare integer NOT in the set is a numeric literal); defaults to ``values`` keys.
    Raises :class:`ValueError` on a malformed expression (a pack-authoring error).

    This is the compute engine behind the hand-fill worksheet for print-only forms
    (:mod:`taxfill_core.handfill`).
    """
    names = frozenset(line_names) if line_names is not None else frozenset(values)

    def resolve(line: str) -> Decimal:
        value = values.get(line)
        if value is None:
            return Decimal(0)
        if isinstance(value, bool):
            raise _BadOperand(line, value)
        try:
            number = Decimal(str(value).strip())
        except InvalidOperation:
            raise _BadOperand(line, value) from None
        if not number.is_finite():
            raise _BadOperand(line, value)
        return number

    toks = _Tokens(expr)
    result = _parse_expr(toks, names, resolve)
    trailing_kind, trailing = toks.peek()
    if trailing_kind is not None:
        raise _grammar_error(expr, f"unexpected trailing token {trailing!r}")
    return result


def _operands_on_disk(pack: FormPack, relation: str, fields: Mapping[str, str]) -> dict[str, object]:
    """P-047: the operands of a relation that are no money line, as the PDF holds them.

    A checkbox line is 1 when it is ticked (of options sharing one field, only the chosen one) and 0 when it is not,
    so a printed "Enter number of boxes checked" can be checked against its boxes. A text line is its number, None when
    it is blank, and its own words when they are no number, which fails the relation. A line the dump lacks is left
    out.
    """
    by_line = {f.line: f for f in pack.fields if f.type != "money"}
    read: dict[str, object] = {}
    for line in _lines_read(split_relation_guard(relation)[0], by_line):
        raw = _lookup_raw(pack, by_line[line], fields)
        if raw is None:
            continue
        if by_line[line].type == "checkbox":
            read[line] = int(_checkbox_member_selected(pack, by_line[line], fields))
        else:
            number = parse_money(raw)
            read[line] = number if number is not None else raw.strip() or None
    return read


def _in_words(equation: str) -> str:
    """What a total with a condition says. Schedule E, line 41 is written "41 == (26 + 32 + ...) * min(1.0, max(41, -41, ...))",
    because the grammar has no "if": the factor is 0 when all lines after it are blank, and 1 otherwise. A failure is never about
    the factor, so it names the sum alone."""
    found = re.fullmatch(r"\s*(\w+) == \(([\w +]+)\) \* min\(1\.0, max\(.*", equation)
    if not found:
        return ""
    *lines, last = found[2].split(" + ")
    return f"line {found[1]} is the sum of lines {', '.join(lines)} and {last}; "


def _check_relation(
    relation: str,
    values: Mapping[str, float | int | Decimal],
    line_names: frozenset[str],
    box_checked=None,
    unfillable: Mapping[str, object] | None = None,
    on_disk: Mapping[str, object] | None = None,
) -> RelationCheck:
    """One relation, reported under its full pack string (guard clause included).

    ``box_checked(line) -> bool`` reads an ``unless`` guard's box from the on-disk dump (:func:`relations`); None
    means no dump was supplied, so a guard reads as unchecked and the relation is evaluated.

    ``unfillable`` is the pack's ``unfillable_lines`` (P-036). Such a line is hand-written, so it reaches the math
    only as a declared amount in ``values``; undeclared it counts as 0 like any blank, and a failure says that a
    hand-written amount there must be declared.

    ``on_disk`` is :func:`_operands_on_disk`'s reading of this relation's boxes and text lines (P-047); it wins over
    ``values``, and the detail names what was read.
    """
    values = {**values, **(on_disk or {})}
    equation, guard = split_relation_guard(relation)
    checked = box_checked(guard) if guard is not None and box_checked is not None else None
    if checked:
        _check_grammar_only(equation, line_names)
        return RelationCheck(
            relation=relation,
            status=SKIPPED,
            detail=(
                f"relation '{relation}' not checked: box '{guard}' is checked on this PDF, and the pack suspends this "
                f"relation while it is — the box marks a return the form's instructions complete another way (a "
                f"worksheet, an alternate method, or lines they say to skip; the pack's comment on this relation "
                f"quotes them), so this arithmetic does not apply. Check the relation's lines against those "
                f"instructions instead"
            ),
        )
    if guard is None:
        guard_note = ""
    elif checked is None:
        guard_note = (f". The pack suspends this relation while box '{guard}' is checked; no field dump was "
                      f"supplied to read that box, so the relation was checked")
    else:
        guard_note = (f". The pack suspends this relation only while box '{guard}' is checked, and it is not checked "
                      f"on this PDF; check that box only if the form's instructions call for it on this return")
    try:
        lhs, rhs, blanks = _eval_relation_sides(equation, values, line_names)
    except (ZeroDivisionError, InvalidOperation):
        # decimal raises DivisionByZero (a ZeroDivisionError) for x/0 and
        # InvalidOperation for 0/0 — both are the same data failure here.
        return RelationCheck(
            relation=relation,
            status=FAIL,
            detail=(
                f"division by zero while evaluating '{relation}' — a denominator line "
                f"is blank or zero; fill the denominator line (blank lines count as 0) "
                f"or correct the relation in pack.yaml"
            ),
        )
    except _BadOperand as exc:
        return RelationCheck(
            relation=relation,
            status=FAIL,
            detail=(
                f"line '{exc.line}' carries a non-numeric or non-finite value {exc.value!r} — "
                f"relation math needs finite dollar amounts; refill the line (or correct the "
                f"supplied value) and re-verify"
            ),
        )
    except RecursionError:
        raise _grammar_error(
            relation,
            "the expression nests too deeply to evaluate — flatten the parentheses",
        ) from None
    try:
        lhs_dollars, rhs_dollars = irs_round(lhs), irs_round(rhs)
    except ValueError:
        return RelationCheck(
            relation=relation,
            status=FAIL,
            detail=(
                f"a side of '{relation}' evaluates to an amount that cannot be rounded to whole "
                f"dollars (non-finite or astronomically large) — check the relation's literals in "
                f"pack.yaml and the line values, then re-verify"
            ),
        )
    blank_note = f"; blank-as-zero: {', '.join(blanks)}" if blanks else ""
    named = _lines_read(equation, unfillable or {})      # sum(a..b) members included
    declared = [k for k in named if k not in blanks]
    undeclared = [k for k in named if k in blanks]
    if declared:
        blank_note += ("; counted as declared (hand-written, not on the PDF): "
                       + ", ".join(f"{k} = {irs_round(values[k])}" for k in declared))
    if counted := [f"{k} = {v}" for k, v in (on_disk or {}).items() if v is not None]:
        blank_note += f"; read from the PDF (a ticked box is 1): {', '.join(counted)}"
    if lhs_dollars == rhs_dollars:
        return RelationCheck(
            relation=relation,
            status=PASS,
            lhs=lhs_dollars,
            rhs=rhs_dollars,
            blank_as_zero=blanks,
            detail=f"{lhs_dollars} == {rhs_dollars} (whole dollars, IRS rounding){blank_note}",
        )
    left = equation.split("==", 1)[0].strip()
    if undeclared:
        # P-036: the pack cannot write these lines, so they read as 0 here. If the printed return carries a
        # hand-written amount on one, the arithmetic is right only with that amount counted.
        return RelationCheck(
            relation=relation,
            status=FAIL,
            lhs=lhs_dollars,
            rhs=rhs_dollars,
            blank_as_zero=blanks,
            detail=(
                f"relation '{relation}' failed: left side = {lhs_dollars}, right side = {rhs_dollars} (difference "
                f"{lhs_dollars - rhs_dollars:+d}){blank_note} — line(s) {undeclared} cannot be written on this "
                f"blank and count as 0 here. If the printed return carries a hand-written amount there, declare it "
                f"so this relation counts it: verify_form's expected (e.g. expected={{{undeclared[0]!r}: <amount>}}) "
                f"or, in verify_filing, the item's expected. If nothing is hand-written there, a line on the right "
                f"is wrong or the left side is (it must equal the right side, {rhs_dollars}); fix it and "
                f"re-verify{guard_note}"
            ),
        )
    if left in line_names and left in blanks:
        # Phase K JK5: a blank total line (CA 540 line 33 after a fill through line 31) used to get "recompute the
        # input lines with calc" — no calc op makes a form's own subtraction; the relation already has the value.
        remedy = (f"line '{left}' is blank, and the form's own arithmetic on the right side gives {rhs_dollars}: "
                  f"fill it once every line on the right is final, then re-verify")
    else:
        remedy = (f"either a line on the right is wrong (recompute any calc-derived line, such as the tax, with calc "
                  f"and refill it) or the left side is (it must equal the right side, {rhs_dollars}); fix it and "
                  f"re-verify")
    return RelationCheck(
        relation=relation,
        status=FAIL,
        lhs=lhs_dollars,
        rhs=rhs_dollars,
        blank_as_zero=blanks,
        detail=(
            f"relation '{relation}' failed: left side = {lhs_dollars}, right side = "
            f"{rhs_dollars} (difference {lhs_dollars - rhs_dollars:+d}){blank_note} — {_in_words(equation)}{remedy}{guard_note}"
        ),
    )


def relations(
    pack: FormPack,
    values: Mapping[str, float | int | Decimal],
    *,
    fields: Mapping[str, str] | None = None,
) -> list[RelationCheck]:
    """Evaluate every ``pack.relations`` entry against the supplied line values.

    Missing lines count as 0 (IRS blank-means-zero) and each substitution is
    listed in the check's ``blank_as_zero``. Arithmetic is exact Decimal and
    sides are compared in whole dollars (exact integer equality after IRS
    rounding). Non-finite or non-numeric values become FAIL checks; only
    malformed relation strings raise :class:`ValueError` (a pack-authoring
    error, not a data failure) with a prescriptive message.

    ``fields`` (an on-disk dump, as :func:`read_pdf_fields` returns it) decides
    each ``unless <box>`` guard (Phase K JK28): a relation whose box is checked
    there is SKIPPED. Without it every guard reads as unchecked and the
    relation is evaluated. Each check's ``relation`` is the full pack string.
    The checkbox and text lines a relation reads come from that dump too
    (P-047): a ticked box is 1, an unticked one 0, a text line its number.

    Note: :func:`verify_form` / :func:`verify_filing` derive the values for
    on-disk money lines from the PDF dump itself — call them rather than
    feeding this function self-reported numbers.
    """
    # P-036: an unfillable line is a LINE (a bare digit key must not read as a numeric literal), present or not.
    line_names = frozenset(f.line for f in pack.fields) | frozenset(values) | frozenset(pack.unfillable_lines)
    by_line = {f.line: f for f in pack.fields}

    def box_checked(line: str) -> bool:
        pack_field = by_line.get(line)
        if pack_field is None or pack_field.type != "checkbox":
            # The schema refuses this at load; a pack edited after validation can still carry it.
            raise ValueError(
                f"an 'unless' guard names {line!r}, which is not a checkbox line of {pack.form} {pack.tax_year} — "
                f"name the checkbox line whose check suspends the relation (fix the relation in pack.yaml)"
            )
        return _checkbox_member_selected(pack, pack_field, fields)

    reader = box_checked if fields is not None else None
    return [_check_relation(relation, values, line_names, reader, pack.unfillable_lines,
                            _operands_on_disk(pack, relation, fields) if fields is not None else None)
            for relation in pack.relations]


# ---------------------------------------------------------------------------
# Disk-derived line values — relation math and the recompute pass run on what
# is actually in the PDF, never on a caller's self-reported numbers alone
# ---------------------------------------------------------------------------


def _disk_money_values(
    pack: FormPack, fields: Mapping[str, str]
) -> tuple[dict[str, Decimal], set[str], dict[str, str]]:
    """Money line values as actually on disk: (parsed, blank lines, garbage raw)."""
    parsed: dict[str, Decimal] = {}
    blank: set[str] = set()
    garbage: dict[str, str] = {}
    for pack_field in pack.fields:
        if pack_field.type != "money":
            continue
        raw = _lookup_raw(pack, pack_field, fields)
        if raw is None:
            continue  # field absent from the dump entirely
        if not raw.strip():
            blank.add(pack_field.line)
            continue
        value = parse_money(raw)
        if value is None:
            garbage[pack_field.line] = raw
        else:
            parsed[pack_field.line] = value
    return parsed, blank, garbage


def _merge_disk_and_supplied(
    pack: FormPack,
    fields: Mapping[str, str],
    supplied: Mapping[str, float | int] | None,
) -> tuple[dict[str, float | int | Decimal], list[AssertionCheck]]:
    """Numeric line values for relation/cross-form/recompute math, tied to disk.

    The on-disk dump is authoritative for every money line it contains;
    caller-supplied values only supplement lines absent from the dump and are
    cross-checked against the disk otherwise — divergence, a non-numeric
    money value on disk, or a non-finite supplied value each become a FAIL
    check (reported in the assertions section).
    """
    parsed, blank, garbage = _disk_money_values(pack, fields)
    checks: list[AssertionCheck] = []
    for line, raw in sorted(garbage.items()):
        checks.append(
            AssertionCheck(
                line=line,
                status=FAIL,
                expected="a numeric whole-dollar amount",
                actual=raw,
                detail=(
                    f"money line '{line}' carries non-numeric text {raw!r} on disk — relation math "
                    f"and the independent recompute run on the ON-DISK numbers; refill the line via "
                    f"fill_form with the calc result and re-verify"
                ),
            )
        )
    merged: dict[str, float | int | Decimal] = dict(parsed)
    for line, value in (supplied or {}).items():
        if line in garbage:
            continue  # already failed above; nothing trustworthy to compare
        try:
            supplied_dollars = irs_round(value)
        except (ValueError, TypeError):
            checks.append(
                AssertionCheck(
                    line=line,
                    status=FAIL,
                    expected="a finite number",
                    actual=str(value),
                    detail=(
                        f"the value supplied to the verifier for line '{line}' is not a finite "
                        f"number ({value!r}) — resubmit a plain dollar amount"
                    ),
                )
            )
            continue
        if line in merged:
            disk_dollars = irs_round(merged[line])
            if supplied_dollars != disk_dollars:
                checks.append(
                    AssertionCheck(
                        line=line,
                        status=FAIL,
                        expected=str(supplied_dollars),
                        actual=str(merged[line]),
                        detail=(
                            f"line '{line}': the verifier was given {supplied_dollars} but the PDF "
                            f"carries {disk_dollars} on disk — relation math and the recompute run "
                            f"on the ON-DISK number; refill the line via fill_form (or correct the "
                            f"supplied value) and re-verify"
                        ),
                    )
                )
            # The disk value stays authoritative either way.
        elif line in blank:
            if supplied_dollars != 0:
                checks.append(
                    AssertionCheck(
                        line=line,
                        status=FAIL,
                        expected=str(supplied_dollars),
                        actual="",
                        detail=(
                            f"line '{line}': the verifier was given {supplied_dollars} but the line "
                            f"is BLANK on disk (blank means 0) — fill the line via fill_form with "
                            f"the calc result and re-verify"
                        ),
                    )
                )
            else:
                merged[line] = 0  # blank-means-zero, confirmed by the caller
        else:
            merged[line] = value  # supplement: line not on this form's dump
    return merged, checks


# ---------------------------------------------------------------------------
# Independent recompute — the verifier's half of the no-LLM-arithmetic rule
# ---------------------------------------------------------------------------


def independent_recompute(
    values: Mapping[str, float | int | Decimal],
    independent: Mapping[str, float | int],
    unfillable: Mapping[str, object] | None = None,
) -> list[RecomputeCheck]:
    """Diff filled values against independently recomputed numbers.

    ``independent`` comes from a second pass of the calc engine over the
    versioned data packs (the caller supplies it); this function only
    compares, in whole dollars. Relation math proves internal consistency —
    this pass proves agreement with the authoritative tables.
    """
    checks: list[RecomputeCheck] = []
    for line, number in independent.items():
        recomputed = irs_round(number)
        filled_raw = values.get(line)
        if filled_raw is None and line in (unfillable or {}):
            # P-036: fill_form refuses this line, so "fill it" would be advice nobody can follow.
            checks.append(
                RecomputeCheck(
                    line=line,
                    status=FAIL,
                    recomputed=recomputed,
                    detail=(
                        f"line '{line}' was independently recomputed as {recomputed}, but this blank cannot "
                        f"take the line ({getattr(unfillable[line], 'why', unfillable[line])}). Hand-write "
                        f"{recomputed} on the printed return and declare it to the verifier (expected="
                        f"{{{line!r}: {recomputed}}}) so it is compared and counted in the relations"
                    ),
                )
            )
            continue
        if filled_raw is None:
            checks.append(
                RecomputeCheck(
                    line=line,
                    status=FAIL,
                    recomputed=recomputed,
                    detail=(
                        f"line '{line}' was independently recomputed as {recomputed} but no "
                        f"filled value was supplied — fill the line via fill_form with the "
                        f"calc result, or drop it from the recompute set if it is not on "
                        f"this form"
                    ),
                )
            )
            continue
        filled = irs_round(filled_raw)
        if filled == recomputed:
            checks.append(
                RecomputeCheck(
                    line=line,
                    status=PASS,
                    filled=filled,
                    recomputed=recomputed,
                    detail=f"line '{line}': filled value {filled} matches the independent recompute",
                )
            )
        else:
            checks.append(
                RecomputeCheck(
                    line=line,
                    status=FAIL,
                    filled=filled,
                    recomputed=recomputed,
                    detail=(
                        f"line '{line}': filled value {filled} disagrees with the independent "
                        f"recompute {recomputed} — the filled number must come from calc over "
                        f"the versioned tables (no-LLM-arithmetic rule); rerun calc, refill "
                        f"the line, and re-verify"
                    ),
                )
            )
    return checks


# ---------------------------------------------------------------------------
# Clipping scan — pitfall P-001
# ---------------------------------------------------------------------------


def _da_is_monospace(da: str | None, base_fonts: Mapping[str, str] | None = None) -> bool:
    """True when a /DA string's font is a Courier face (JS3c).

    ``base_fonts`` maps the AcroForm /DR font resource names to their /BaseFont; a resolved BaseFont decides.
    An unresolvable name counts as Courier when it is one of Acrobat's aliases or itself names Courier.
    """
    match = _DA_FONT_RE.search(da or "")
    if match is None:
        return False
    name = match.group(1)
    base = (base_fonts or {}).get(name)
    if base:
        return "courier" in base.lower()
    return name in _COURIER_ALIASES or "courier" in name.lower()


def _da_is_bold(da: str | None, base_fonts: Mapping[str, str] | None = None) -> bool:
    """Whether a /DA string's font is a bold face (textfit.is_bold, through the /DR /BaseFont); a /DA naming no font
    gets the viewer's default, regular Helvetica."""
    match = _DA_FONT_RE.search(da or "")
    return is_bold(match.group(1), base_fonts) if match is not None else False


def _dr_base_fonts(acroform: Mapping | None) -> dict[str, str]:
    """The AcroForm /DR /Font resource names -> /BaseFont (without the slash); empty when absent."""
    try:
        fonts = acroform["/DR"].get_object()["/Font"].get_object() if acroform is not None else None
    except (KeyError, AttributeError, TypeError):
        return {}
    out: dict[str, str] = {}
    for key, ref in (fonts or {}).items():
        try:
            base = ref.get_object().get("/BaseFont")
        except AttributeError:
            continue
        if base is not None:
            out[str(key).lstrip("/")] = str(base).lstrip("/")
    return out


def _dr_font_widths(acroform: Mapping | None) -> dict[str, FontWidths]:
    """The AcroForm /DR /Font resource names -> their :func:`textfit.font_widths` (Phase K JEe3), for the faces that
    carry /Widths and are not Helvetica, Arial, Courier or Times; empty when absent."""
    try:
        fonts = acroform["/DR"].get_object()["/Font"].get_object() if acroform is not None else None
    except (KeyError, AttributeError, TypeError):
        return {}
    out: dict[str, FontWidths] = {}
    for key, ref in (fonts or {}).items():
        widths = font_widths(ref.get_object() if hasattr(ref, "get_object") else ref)
        if widths is not None:
            out[str(key).lstrip("/")] = widths
    return out


def _da_font_widths(da: str | None, dr_widths: Mapping[str, FontWidths]) -> FontWidths | None:
    """The /Widths of a /DA string's font, through the /DR fonts; None when it names no font or one without them."""
    match = _DA_FONT_RE.search(da or "")
    return dr_widths.get(match.group(1)) if match is not None else None


def _font_size_from_da(da: str | None) -> float | None:
    """Parse the font size from a /DA string; None when no '<size> Tf' found."""
    if not da:
        return None
    match = _FONT_SIZE_RE.search(da)
    return float(match.group(1)) if match else None


def _coerce_widgets(source: Sequence[TextWidget | Mapping]) -> list[TextWidget]:
    return [w if isinstance(w, TextWidget) else TextWidget.model_validate(w) for w in source]


_READ_ONLY_NOTE = (
    " [this is a ReadOnly widget the pack maps — a form-computed or mirrored cell the filler "
    "had to write because taxfill never runs the form's JavaScript (P-007 class 4); the fix is "
    "the value or the pack's maxlen hint, never the widget]"
)


def clipping_scan(
    source: str | Path | Sequence[TextWidget | Mapping],
    *,
    bound_names: Collection[str] | None = None,
) -> list[ClippingCheck]:
    """Flag filled text widgets whose value would clip (pitfall P-001).

    Accepts a filled PDF path or pre-parsed :class:`TextWidget` records
    (plain dicts are coerced). Two checks per non-empty widget, in order:

    1. ``len(value) > /MaxLen`` — hard clipping; the PDF silently drops the
       overflow (invisible in field dumps; this is the P-001 SSN incident);
    2. width — the value's advance at the /DA size (Helvetica's AFM widths, 0.6 em
       a glyph for a Courier face, the font's own /Widths for another /DR face
       that carries them — Phase K JEe3: :func:`taxfill_core.textfit.advance`) vs the
       room INSIDE the box: its width less the border the viewer draws on each
       side (:func:`taxfill_core.textfit.widget_inset`, 1 pt when the widget
       declares none — Phase K JEe: a value that fills the rect edge to edge
       renders with its last glyph cut). ``0 Tf`` auto-size is safe; a missing
       /DA assumes 10 pt; a comb box with a /MaxLen prints one character a cell,
       so only its MaxLen counts. A MULTILINE widget (``/Ff`` bit 13) wraps, so
       its lines are counted against the rows its height holds (1.2 x the font
       size each) instead.

    ``bound_names`` (a path source only) is forwarded to
    :func:`read_text_widgets`: pass :func:`bound_widget_names` of the pack so
    the ReadOnly widgets the pack maps — the filler wrote them — are scanned
    too. Without it every ReadOnly widget stays out of the scan.
    """
    widgets = (
        read_text_widgets(source, bound_names=bound_names)
        if isinstance(source, (str, Path))
        else _coerce_widgets(source)
    )
    checks: list[ClippingCheck] = []
    for widget in widgets:
        if not widget.value.strip():
            continue  # nothing visible written, nothing to clip (see _pack_maxlen_checks)
        length = len(widget.value)
        note = _READ_ONLY_NOTE if widget.read_only else ""
        if widget.max_len is not None and length > widget.max_len:
            overflow = length - widget.max_len
            checks.append(
                ClippingCheck(
                    name=widget.name,
                    status=FAIL,
                    detail=(
                        f"field '{widget.name}': value is {length} characters but MaxLen is "
                        f"{widget.max_len} — the last {overflow} character(s) would be silently "
                        f"clipped (pitfall P-001); shorten the value and refill (SSN/EIN comb "
                        f"fields take digits only: use format 'ssn_digits_only')" + note
                    ),
                )
            )
            continue
        font_size = _font_size_from_da(widget.da)
        if font_size == 0:
            checks.append(
                ClippingCheck(
                    name=widget.name,
                    status=PASS,
                    detail=f"field '{widget.name}': auto-sized font (0 Tf) — the viewer shrinks text to fit; safe",
                )
            )
            continue
        assumed = ""
        if font_size is None:
            font_size = _DEFAULT_FONT_SIZE
            assumed = " (no /DA on the widget; assumed 10pt)"
        if widget.rect_width <= 0:
            checks.append(
                ClippingCheck(
                    name=widget.name,
                    status=PASS,
                    detail=(
                        f"field '{widget.name}': widget width unknown (rect width 0) — width "
                        f"heuristic skipped; MaxLen check passed, confirm visually with render_form"
                    ),
                )
            )
            continue
        if widget.comb and widget.max_len is not None:
            checks.append(
                ClippingCheck(
                    name=widget.name,
                    status=PASS,
                    detail=(
                        f"field '{widget.name}': a comb box ({widget.max_len} cells, one character each) — the "
                        f"{length}-character value is within its MaxLen, so nothing is cut"
                    ),
                )
            )
            continue
        monospace = widget.monospace if widget.monospace is not None else _da_is_monospace(widget.da)
        ratio = _MONOSPACE_CHAR_WIDTH_RATIO if monospace else _AVG_CHAR_WIDTH_RATIO
        metric = "Courier metric" if monospace else "Helvetica metrics"
        room = widget.rect_width - 2 * widget.inset
        inside = (
            f"the {room:.1f}pt inside the {widget.rect_width:.1f}pt widget (less {widget.inset:g}pt on each side, "
            f"where the viewer draws the border)"
        )
        if widget.multiline and widget.rect_height > 0:
            # A multiline box wraps: count the lines each paragraph needs against the rows the box height holds
            # (a row per 1.2 x the font size), instead of one line against the width. The estimate keeps the full
            # width: its 0.5-em average and word-blind wrap are coarser than the border inset (Phase K JEe).
            per_line = widget.rect_width / (ratio * font_size)
            needed = sum(max(1, math.ceil(len(part) / per_line)) for part in re.split(r"\r\n|\r|\n", widget.value))
            rows = max(1, int(widget.rect_height // (font_size * _LINE_HEIGHT_RATIO)))
            checks.append(ClippingCheck(
                name=widget.name,
                status=FAIL if needed > rows else PASS,
                detail=(
                    f"field '{widget.name}': multiline box — the value needs about {needed} line(s) of "
                    f"~{per_line:.0f} characters at {font_size:g}pt{assumed}; the {widget.rect_height:.1f}pt-high "
                    f"box holds {rows}" + (" — text may be visually clipped (pitfall P-001); shorten the "
                                           "explanation or attach a statement, then re-render" + note
                                           if needed > rows else "")
                ),
            ))
            continue
        bold = widget.bold if widget.bold is not None else _da_is_bold(widget.da)
        widths = None if monospace else widget.font_widths
        if widths is not None:  # Phase K JEe3: the face's own /Widths, ink to the full advance
            metric = f"{widths.name}'s /Widths"
        elif not monospace:
            metric = {True: "Helvetica-Bold metrics", False: "Helvetica metrics"}.get(
                bold, "Helvetica metrics, the wider weight")
        estimated = advance(widget.value, font_size, courier=monospace, bold=bold, widths=widths)
        over = ink_overrun(widget.value, WidgetBox(
            widget.rect_width, font_size, "", monospace, False, widget.inset, widget.quadding, bold, widths,
        ))
        side = {0: "right", 1: "both sides", 2: "left"}[widget.quadding]
        measure = (
            f"len {length} x {ratio:g} x {font_size:g}pt {metric}{assumed}" if monospace
            else f"{length} characters at {font_size:g}pt, {metric}{assumed}"
        )
        if over > CUT_TOLERANCE_PT + 1e-6:
            checks.append(
                ClippingCheck(
                    name=widget.name,
                    status=FAIL,
                    detail=(
                        f"field '{widget.name}': estimated text width {estimated:.1f}pt ({measure}; its ink "
                        f"overruns by {over:.1f}pt on the {side}) exceeds {inside} — text may be visually "
                        f"clipped (pitfall P-001); shorten this field's value or switch the "
                        f"field to auto-size, then re-render to confirm" + note
                    ),
                )
            )
        else:
            checks.append(
                ClippingCheck(
                    name=widget.name,
                    status=PASS,
                    detail=(
                        f"field '{widget.name}': fits — estimated {estimated:.1f}pt"
                        + (" (its ink stays inside)" if estimated > room else "")
                        + f" within {inside}{assumed}"
                    ),
                )
            )
    return checks


_NO_BLANK_NOTE = (
    " [the pack's sha-pinned blank is not in the local blank cache (or does not match the pack's "
    "pdf_sha256), so verify could not tell a "
    "value this fill wrote from one the DOR baked into the blank: run fetch_blank for this form "
    "and re-verify — a mapped ReadOnly widget still holding the blank's own text is then skipped; "
    "a FAIL on a widget the blank leaves empty stays a real FAIL]"
)


def _pinned_blank(pack: FormPack) -> Path | None:
    """The pack's sha-pinned blank if it is ALREADY in the local blank cache, else None.

    Looks exactly where :func:`taxfill_core.fetch.fetch_blank` caches
    ``pack.source_url`` — the blank every fill path fills from, so after a fill
    it is normally there — and accepts the file only when its sha256 equals
    ``pack.pdf_sha256``. It never downloads: verification is an offline pass
    over what is on disk, and a stale or foreign file under the cache name is
    treated as absent, not trusted.
    """
    return cached_blank_path(pack.source_url, pack.pdf_sha256)


def _drop_blank_owned(pack: FormPack, widgets: Sequence[TextWidget]) -> tuple[list[TextWidget], bool]:
    """Drop the mapped ReadOnly widgets this fill did not write; report whether the blank was read.

    A bound ReadOnly widget whose value is byte-identical to the SAME widget's
    value on the pack's pinned blank still holds the DOR's baked-in text (a
    mapped banner or caption the fill never supplied — the filler leaves an
    unsupplied line untouched), so its clipping is the blank's, not this
    fill's. Everything else passes through, including a ReadOnly widget whose
    value DIFFERS from the blank's (the filler wrote it — scan it) and every
    editable widget. Returns ``(widgets to scan, blank_consulted)``;
    ``blank_consulted`` is False only when a valued ReadOnly widget needed the
    comparison and :func:`_pinned_blank` found no blank, in which case nothing
    is dropped.
    """
    if not any(widget.read_only and widget.value.strip() for widget in widgets):
        return list(widgets), True  # nothing a scan would judge: no blank read at all
    blank = _pinned_blank(pack)
    if blank is None:
        return list(widgets), False
    baked = {
        widget.name: widget.value
        for widget in read_text_widgets(blank, bound_names=bound_widget_names(pack))
        if widget.read_only and widget.value
    }
    kept = [
        widget
        for widget in widgets
        if not (widget.read_only and widget.value and baked.get(widget.name) == widget.value)
    ]
    return kept, True


def _widget_clipping_checks(pack: FormPack, widgets: Sequence[TextWidget]) -> list[ClippingCheck]:
    """:func:`clipping_scan` over a filled PDF's widgets, minus what the blank still owns.

    The pack-aware entry point :func:`verify_form` and :func:`verify_filing`
    share: blank-owned ReadOnly widgets are dropped (:func:`_drop_blank_owned`),
    and when the pinned blank could not be consulted every FAIL on a ReadOnly
    widget says so, with the command that fixes it.
    """
    scanned, blank_consulted = _drop_blank_owned(pack, widgets)
    checks = clipping_scan(scanned) + _bound_maxlen_checks(pack, scanned)
    if blank_consulted:
        return checks
    read_only_names = {widget.name for widget in scanned if widget.read_only}
    return [
        check.model_copy(update={"detail": check.detail + _NO_BLANK_NOTE})
        if check.status == FAIL and check.name in read_only_names
        else check
        for check in checks
    ]


def _bound_maxlen_checks(pack: FormPack, widgets: Sequence[TextWidget]) -> list[ClippingCheck]:
    """The pack's ``maxlen`` on a scanned widget that carries no /MaxLen of its own (Phase J JEa).

    A scanned widget suppresses :func:`_pack_maxlen_checks` for its line, and :func:`clipping_scan` knows only
    the widget's own /MaxLen — so a pack maxlen on a widget without one (GA 500's ``STATE1`` picker, WV IT-140's
    ``it140_totex5``) was enforced by the filler alone. Only widgets this fill wrote reach here: a mapped ReadOnly
    widget still holding the blank's own text was dropped by :func:`_drop_blank_owned` first.
    """
    by_name = {qualified_field_name(pack, pf): pf for pf in pack.fields if pf.type != "checkbox" and pf.maxlen}
    checks: list[ClippingCheck] = []
    for widget in widgets:
        pf = by_name.get(widget.name)
        if pf is None or widget.max_len is not None or not widget.value.strip():
            continue
        length = len(widget.value)
        if length > pf.maxlen:
            checks.append(ClippingCheck(
                name=widget.name, status=FAIL,
                detail=(f"field '{widget.name}' (line '{pf.line}'): value is {length} characters but the pack's "
                        f"maxlen is {pf.maxlen} and the widget carries no /MaxLen of its own — the printed box "
                        f"holds {pf.maxlen} (pitfall P-001); refill line '{pf.line}' with a value that fits"
                        + (_READ_ONLY_NOTE if widget.read_only else "")),
            ))
        else:
            checks.append(ClippingCheck(
                name=widget.name, status=PASS,
                detail=f"field '{widget.name}' (line '{pf.line}'): {length} character(s) within the pack maxlen "
                       f"{pf.maxlen}",
            ))
    return checks


def _pack_maxlen_checks(
    pack: FormPack,
    fields: Mapping[str, str],
    skip_names: frozenset[str] = frozenset(),
) -> list[ClippingCheck]:
    """MaxLen-only clipping checks derived from the pack (no geometry needed).

    Lets P-001 be checked from a plain field dump even when widget geometry
    was not parsed. Fields already covered by a scanned widget are skipped.
    """
    checks: list[ClippingCheck] = []
    for pack_field in pack.fields:
        if pack_field.type == "checkbox" or pack_field.maxlen is None:
            continue
        qualified = qualified_field_name(pack, pack_field)
        # A widget covers this field only on a whole-name-component match:
        # exact, or a '.'-boundary suffix (a deeper root). A bare endswith()
        # would let 'OtherPage1[0].f1_7[0]' suppress 'Page1[0].f1_7[0]'.
        dotted_suffix = f".{pack_field.field}"
        if any(
            name == qualified or name == pack_field.field or name.endswith(dotted_suffix)
            for name in skip_names
        ):
            continue
        raw = _lookup_raw(pack, pack_field, fields)
        if raw is None or not raw.strip():
            # Nothing visible to clip. Whitespace-only is how an untouched /Ch
            # combo can ship: WV IT-140 2023's seven blank state pickers hold
            # five spaces under a maxlen-2 hint, so every real fill that left
            # them alone FAILed P-001 on text nobody wrote — and a viewer that
            # drops trailing spaces prints nothing either way.
            continue
        length = len(raw)
        if length > pack_field.maxlen:
            overflow = length - pack_field.maxlen
            checks.append(
                ClippingCheck(
                    name=f"{qualified} (line {pack_field.line})",
                    status=FAIL,
                    detail=(
                        f"line '{pack_field.line}': value is {length} characters but the pack's "
                        f"maxlen is {pack_field.maxlen} — the last {overflow} character(s) would "
                        f"be silently clipped (pitfall P-001); refill line '{pack_field.line}' "
                        f"with a value that fits (comb fields take digits only)"
                    ),
                )
            )
        else:
            checks.append(
                ClippingCheck(
                    name=f"{qualified} (line {pack_field.line})",
                    status=PASS,
                    detail=f"line '{pack_field.line}': {length} character(s) within maxlen {pack_field.maxlen}",
                )
            )
    return checks


# ---------------------------------------------------------------------------
# Checkbox audit — pitfall P-003
# ---------------------------------------------------------------------------


def checkbox_audit(pack: FormPack, fields: Mapping[str, str]) -> list[CheckboxCheck]:
    """Audit required checkboxes and required checkbox groups (pitfall P-003).

    A group is required when ANY member is marked ``required``; it fails when
    every member is /Off (the question was silently left unanswered — the
    8843 line 12 / Sched OI item I incident). Ungrouped required checkboxes
    fail individually when /Off. Every group (required or not) also fails when
    MORE than one member is checked: the options of one question are mutually
    exclusive (the two-filing-status incident). Non-required ungrouped boxes
    are not audited.
    """
    groups: dict[str, list[PackField]] = {}
    singles: list[PackField] = []
    for pack_field in pack.fields:
        if pack_field.type != "checkbox":
            continue
        if pack_field.group:
            groups.setdefault(pack_field.group, []).append(pack_field)
        elif pack_field.required:
            singles.append(pack_field)

    checks: list[CheckboxCheck] = []
    for group_id, members in groups.items():
        member_lines = [member.line for member in members]
        # Count SELECTED members, not merely non-/Off ones: radio options
        # sharing one field all read the same value, so on_state-matching is
        # the only count that is right for both radio and separate-field groups.
        on_lines = [
            member.line
            for member in members
            if _checkbox_member_selected(pack, member, fields)
        ]
        # At-most-one holds for every group, required or not: the members of
        # one question are mutually exclusive, so >1 checked is always invalid.
        if len(on_lines) > 1:
            checks.append(
                CheckboxCheck(
                    group=group_id,
                    status=FAIL,
                    members=member_lines,
                    detail=(
                        f"checkbox group '{group_id}' has {len(on_lines)} boxes checked "
                        f"({', '.join(on_lines)}) — exactly one is allowed; the options of one "
                        f"question are mutually exclusive, so uncheck all but one via fill_form "
                        f"and re-verify"
                    ),
                )
            )
            continue
        if not any(member.required for member in members):
            continue
        if on_lines:
            checks.append(
                CheckboxCheck(
                    group=group_id,
                    status=PASS,
                    members=member_lines,
                    detail=f"required checkbox group '{group_id}' is answered (at least one box checked)",
                )
            )
        else:
            checks.append(
                CheckboxCheck(
                    group=group_id,
                    status=FAIL,
                    members=member_lines,
                    detail=(
                        f"required checkbox group '{group_id}' is unanswered — every member "
                        f"is /Off (pitfall P-003); answer the question by setting exactly one "
                        f"of {', '.join(member_lines)} to true via fill_form, then re-verify"
                    ),
                )
            )
    for pack_field in singles:
        if _checkbox_is_on(_lookup_raw(pack, pack_field, fields)):
            checks.append(
                CheckboxCheck(
                    group=pack_field.line,
                    status=PASS,
                    members=[pack_field.line],
                    detail=f"required checkbox '{pack_field.line}' is checked",
                )
            )
        else:
            checks.append(
                CheckboxCheck(
                    group=pack_field.line,
                    status=FAIL,
                    members=[pack_field.line],
                    detail=(
                        f"required checkbox '{pack_field.line}' is unanswered (/Off) — "
                        f"set it to true via fill_form (pitfall P-003); if this is one box "
                        f"of a yes/no question, give both boxes a shared 'group' in the pack"
                    ),
                )
            )
    return checks


# ---------------------------------------------------------------------------
# Regression diff
# ---------------------------------------------------------------------------


def regression_diff(fields: Mapping[str, str], baseline: Mapping[str, str]) -> RegressionDiff:
    """Field-level diff of the current dump vs a baseline dump.

    Proves "only intended fields changed": compare the result against the
    edit you meant to make. Purely informational — see :class:`RegressionDiff`.
    """
    added = {name: value for name, value in fields.items() if name not in baseline}
    removed = {name: value for name, value in baseline.items() if name not in fields}
    changed = {
        name: (baseline[name], fields[name])
        for name in fields
        if name in baseline and fields[name] != baseline[name]
    }
    return RegressionDiff(added=added, removed=removed, changed=changed)


# ---------------------------------------------------------------------------
# Cross-form verification — verify_filing
# ---------------------------------------------------------------------------


class FilingItem(BaseModel):
    """One form of the filing as :func:`verify_filing` needs it."""

    model_config = ConfigDict(extra="forbid")

    form_key: str = Field(
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
        description="Caller-assigned key other forms' cross_form rules use, e.g. 'sched_oi'.",
    )
    pack: FormPack
    fields: dict[str, str] | None = Field(
        default=None, description="On-disk field dump (read_pdf_fields output)."
    )
    pdf_path: Path | None = Field(default=None, description="Filled PDF to dump when 'fields' is not given.")

    @field_validator("pdf_path")
    @classmethod
    def _expand_home(cls, value: Path | None) -> Path | None:
        # verify_filing's items[].pdf_path may be "~/..." (Phase K JK28): a JSON argument is never shell-expanded.
        return user_path(value) if value is not None else None
    values: dict[str, float] = Field(
        default_factory=dict,
        description=(
            "Supplemental numeric line values for relation/cross-form math. The on-disk dump is "
            "authoritative for money lines it contains: entries here are cross-checked against the "
            "disk (divergence fails) and only supplement lines absent from the dump."
        ),
    )

    @model_validator(mode="after")
    def _check_disk_source(self) -> "FilingItem":
        if self.fields is None and self.pdf_path is None:
            raise ValueError(
                f"filing item '{self.form_key}': supply 'fields' (a read_pdf_fields dump) "
                f"or 'pdf_path' (the filled PDF) — verification re-reads what is actually "
                f"on disk"
            )
        return self

    def on_disk_fields(self) -> dict[str, str]:
        if self.fields is not None:
            return self.fields
        assert self.pdf_path is not None  # guaranteed by _check_disk_source
        return read_pdf_fields(self.pdf_path)


# The returns a "fill in your address only if you are filing this form by itself and not with your (U.S.) tax return"
# form can ride with: the individual income-tax returns. Not every signed pack is one: Form 843 (a claim), Form 8316
# (an employer-refusal statement) and Form W-7 (an ITIN application) are filed without a return, and a state return
# is not the U.S. tax return those captions name (Phase K JK27 final review).
_INCOME_TAX_RETURN_FORMS = frozenset({"1040", "1040SR", "1040NR", "1040X"})


def _return_keys(items: Sequence[FilingItem]) -> frozenset[str]:
    """Form keys of the federal individual income-tax returns (Form 1040, 1040-SR, 1040-NR, 1040-X) in a filing.

    Form 1040-X counts: the Form 8606 instructions file a revised 8606 "with Form 1040-X".
    """
    return frozenset(
        item.form_key for item in items
        if item.pack.jurisdiction == "federal"
        and re.sub(r"[^0-9A-Z]", "", item.pack.form.upper()) in _INCOME_TAX_RETURN_FORMS
    )


def _filed_with_a_return(items: Sequence[FilingItem]) -> frozenset[str]:
    """Form keys of the items that travel WITH a Form 1040, 1040-SR or 1040-NR of the same filing.

    For these, the lines a pack declares in ``standalone_only_lines`` (the "Fill in your address only if you are
    filing this form by itself" boxes of Forms 8843, 8606 and 5329) are correctly blank.
    """
    returns = _return_keys(items)
    return frozenset(item.form_key for item in items if returns - {item.form_key})


# ---------------------------------------------------------------------------
# Investment chain — Form 8949 -> Schedule D -> Form 1040 (P1-09b)
# ---------------------------------------------------------------------------
# Engine checks, not pack cross_form rules: a Schedule D row is the total of EVERY Form 8949 page with that box checked,
# and verify_filing gives each page its own form_key, so no '<ref> == <ref>' rule can name them (the JW2c note in the
# sched_d packs); the Form 1040 capital gain line takes line 16 or line 21 by the sign of line 16; and the line 21 cap
# reads the filing status off Form 1040. Read off the faces (pdftotext -layout of the IRS PDFs, 2026-12-17):
#   Form 8949 (2023) and (2024), Part I line 2: "Enter each total here and include on your Schedule D, line 1b (if Box A
#   above is checked), line 2 (if Box B above is checked), or line 3 (if Box C above is checked)"; Part II: "line 8b (if
#   Box D above is checked), line 9 (if Box E above is checked), or line 10 (if Box F above is checked)".
#   Form 8949 (2025), and the 2026 draft (footer "Created 4/1/26") word for word: "line 1b (if Box A or Box G above is
#   checked), line 2 (if Box B or Box H above is checked), or line 3 (if Box C or Box I above is checked)"; Part II:
#   "line 8b (if Box D or Box J above is checked), line 9 (if Box E or Box K above is checked), or line 10 (if Box F or
#   Box L above is checked)". Every part's line 2: "Totals. Add the amounts in columns (d), (e), (g), and (h)".
#   Schedule D (2023)-(2026), Part I/II rows: "1b Totals for all transactions reported on Form(s) 8949 with Box A [or
#   Box G] checked" (2, 3, 8b, 9, 10 alike). Part III: "If line 16 is a gain, enter the amount from line 16 on Form
#   1040, 1040-SR, or 1040-NR, line 7" (7a from 2025); "If line 16 is a loss, skip lines 17 through 20 below. Then, go
#   to line 21"; "If line 16 is zero, skip lines 17 through 21 below and enter -0- on Form 1040 ..."; "17 ... No. Skip
#   lines 18 through 21"; "20 ... Don't complete lines 21 and 22 below"; "21 If line 16 is a loss, enter here and on
#   Form 1040, 1040-SR, or 1040-NR, line 7[a], the smaller of: The loss on line 16; or ($3,000), or if married filing
#   separately, ($1,500)", "Note: When figuring which amount is smaller, treat both amounts as positive numbers." The
#   line 21 box is printed inside "( )", so it is read as an absolute value: either sign on disk verifies.
_F8949_CODE = "8949"
_SCHEDULE_D_CODE = "SCHEDULEDFORM1040"  # "Schedule D (Form 1040)", normalized as _return_keys does
_F1040_CODE = "1040"
_F1040NR_CODE = "1040NR"
# Box letter -> (Form 8949 part, Schedule D row), from the faces quoted above. G through L exist from the 2025 revision;
# the boxes a page can check are the ones its own Form 8949 pack maps (short_term.box.<x> / long_term.box.<x>).
_F8949_BOX_ROUTE: dict[str, tuple[str, str]] = {
    "a": ("short_term", "1b"), "g": ("short_term", "1b"),
    "b": ("short_term", "2"), "h": ("short_term", "2"),
    "c": ("short_term", "3"), "i": ("short_term", "3"),
    "d": ("long_term", "8b"), "j": ("long_term", "8b"),
    "e": ("long_term", "9"), "k": ("long_term", "9"),
    "f": ("long_term", "10"), "l": ("long_term", "10"),
}
_SCHEDULE_D_8949_ROWS: tuple[tuple[str, str], ...] = (
    ("1b", "short_term"), ("2", "short_term"), ("3", "short_term"),
    ("8b", "long_term"), ("9", "long_term"), ("10", "long_term"),
)
_F8949_PART_LABEL = {"short_term": "Part I (short-term)", "long_term": "Part II (long-term)"}
_F8949_TOTAL_COLUMNS = ("d", "e", "g", "h")
_CAPITAL_LOSS_CAP = 3000  # Schedule D line 21: "($3,000)" (2023-2026 faces)
_CAPITAL_LOSS_CAP_MFS = 1500  # "or if married filing separately, ($1,500)"


class _RoutedPart(NamedTuple):
    """One Form 8949 part (page 1 or 2 of one filing item) with exactly one box checked."""

    form_key: str
    part: str
    box: str  # the checked box letter, lower case
    totals: dict[str, Decimal | None]  # line 2 column -> on-disk amount (None: blank)


def _form_code(pack: FormPack) -> str | None:
    """The federal form a pack is, normalized like :func:`_return_keys`; None for a state pack."""
    if pack.jurisdiction != "federal":
        return None
    return re.sub(r"[^0-9A-Z]", "", pack.form.upper())


def _amount(values: Mapping[str, float | int | Decimal], line: str) -> Decimal | None:
    """A disk-derived line value as Decimal (None: blank or absent)."""
    raw = values.get(line)
    if raw is None:
        return None
    return raw if isinstance(raw, Decimal) else Decimal(str(raw))


def _box_letters(boxes: Iterable[str]) -> str:
    """'a', 'g' -> 'A or G' (the faces' own spelling)."""
    return " or ".join(sorted(box.upper() for box in boxes))


def _f8949_parts(
    item: FilingItem, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal]
) -> tuple[list[_RoutedPart], list[CrossFormCheck]]:
    """Route each part of one Form 8949 item by the box checked on it; a part that cannot be routed is a FAIL."""
    routed: list[_RoutedPart] = []
    checks: list[CrossFormCheck] = []
    key = item.form_key
    for part in ("short_term", "long_term"):
        boxes = [
            f for f in item.pack.fields if f.type == "checkbox" and f.line.startswith(f"{part}.box.")
        ]
        checked = [f.line.rsplit(".", 1)[1] for f in boxes if _checkbox_member_selected(item.pack, f, fields)]
        amounts = {
            f.line: value for f in item.pack.fields
            if f.type == "money" and f.line.startswith(f"{part}.")
            and (value := _amount(values, f.line)) is not None and value != 0
        }
        label = _F8949_PART_LABEL[part]
        relation = f"{key}.{part}.box"
        if len(checked) > 1:
            checks.append(CrossFormCheck(
                form_key=key, relation=relation, status=FAIL,
                detail=(
                    f"{key}: Form 8949 {label} has boxes {_box_letters(checked)} checked — the face says \"Check only "
                    f"one box\", and each box's totals go to a different Schedule D row, so this page counts toward "
                    f"none; file a separate Form 8949 page for each box (calc form_8949 lays them out) and re-verify"
                ),
            ))
            continue
        if not checked:
            if amounts:
                shown = ", ".join(f"{line} {irs_round(value)}" for line, value in list(amounts.items())[:4])
                more = ", ..." if len(amounts) > 4 else ""
                checks.append(CrossFormCheck(
                    form_key=key, relation=relation, status=FAIL,
                    detail=(
                        f"{key}: Form 8949 {label} carries amounts ({shown}{more}) but no box "
                        f"({_box_letters(f.line.rsplit('.', 1)[1] for f in boxes)}) is checked, so its line 2 totals "
                        f"belong to no Schedule D row — check the one box that matches how the transactions were "
                        f"reported (calc form_8949 routes each transaction) and re-verify"
                    ),
                ))
            continue
        box = checked[0]
        route = _F8949_BOX_ROUTE.get(box)
        if route is None or route[0] != part:  # a pack-authoring error: the box is not on this part of any face
            checks.append(CrossFormCheck(
                form_key=key, relation=relation, status=FAIL,
                detail=(
                    f"{key}: Form 8949 {label} has box '{box}' checked, which no Form 8949 face prints on this part — "
                    f"fix the pack's {part}.box.* lines and re-verify"
                ),
            ))
            continue
        routed.append(_RoutedPart(key, part, box, {c: _amount(values, f"{part}.2.{c}") for c in _F8949_TOTAL_COLUMNS}))
    return routed, checks


def _f8949_page_signature(item: FilingItem, fields: Mapping[str, str], part: str) -> tuple[tuple[str, str], ...]:
    """The transaction rows of one part as on disk (line -> normalized value, non-blank only)."""
    rows = []
    for pack_field in item.pack.fields:
        if not pack_field.line.startswith(f"{part}.1."):
            continue
        raw = _lookup_raw(item.pack, pack_field, fields)
        if raw is None or not raw.strip():
            continue
        rows.append((pack_field.line, normalize_on_disk(pack_field, raw)))
    return tuple(sorted(rows))


def _filing_status(item: FilingItem, fields: Mapping[str, str]) -> str | None:
    """The one filing-status box selected on a Form 1040 ('mfs', 'single', ...), or None (none or several)."""
    selected = [
        f.line.rsplit(".", 1)[-1] for f in item.pack.fields
        if f.type == "checkbox" and f.group == "filing_status" and _checkbox_member_selected(item.pack, f, fields)
    ]
    return selected[0] if len(selected) == 1 else None


def _several_returns_of_a_year(items: Sequence[FilingItem]) -> bool:
    """Two Forms 1040 of one year, as of two spouses who file apart. A Form 1040 beside a Form 1040-NR can be one person's year with
    two residencies."""
    mains = [(i.pack.tax_year, _form_code(i.pack)) for i in items if _form_code(i.pack) in (_F1040_CODE, _F1040NR_CODE)]
    return len(set(mains)) < len(mains)


def _of_one_of_several(
    check: CrossFormCheck, returns: list[list[FilingItem]] | None, items: Sequence[FilingItem],
) -> CrossFormCheck:
    """A failure in a filing with several federal returns of one year is none: 'f8949_2' is the second page of one person or
    the form of the other one, and the keys do not tell which."""
    if check.status != FAIL or returns is not None and not _several_returns_of_a_year(items):
        return check
    return check.model_copy(update={"status": SKIPPED, "detail": (
        f"{check.form_key}: not checked, because this filing has several federal returns and the form_keys do not tell for sure "
        f"which forms belong together. Verify each federal return in a call of its own. Read as one return: {check.detail}")})


def _investment_checks(
    items: Sequence[FilingItem],
    fields_by_key: Mapping[str, Mapping[str, str]],
    values_by_key: Mapping[str, Mapping[str, float | int | Decimal]],
) -> list[CrossFormCheck]:
    """The Form 8949 -> Schedule D -> Form 1040 chain (P1-09b), as cross_form checks.

    * Schedule D rows 1b, 2, 3, 8b, 9 and 10, columns (d), (e), (g) and (h), each equal the sum of the line 2 totals of
      EVERY Form 8949 item in the filing whose part has that row's box checked (A or G -> 1b, B or H -> 2, C or I -> 3,
      D or J -> 8b, E or K -> 9, F or L -> 10), whatever its form_key. A part with amounts and no box, or with two
      boxes, FAILs; so does a Form 8949 of another tax year and more than one Schedule D. A part that repeats another
      (same part, box and rows) is SKIPPED with a caution that it may be a statement attached twice, and IS counted:
      the Schedule D row decides. Form 8949 with no Schedule D (and a nonzero Schedule D row with no Form 8949) is
      SKIPPED with a caution naming the amounts.
    * The Form 1040 capital gain line (form_lines ``f1040.capital_gain``: 7 to 2024, 7a from 2025) equals line 16 when
      it is a gain, minus line 21 (read as an absolute value) when it is a loss, and 0 when it is zero. SKIPPED when
      either form is absent; a Form 1040-NR filing is SKIPPED (outside P1-09b).
    * Line 21 is the smaller of the loss on line 16 and $3,000 ($1,500 when the filing's Form 1040 has married filing
      separately checked), and blank when line 16 is not a loss. With no readable filing status it PASSes when
      min(loss, 1,500) == min(loss, 3,000) == line 21, is SKIPPED when it equals one of the two, and FAILs otherwise.

    A filing with neither a Schedule D nor a Form 8949 gets a check only when its Form 1040 capital gain line is
    nonzero (SKIPPED, a caution: that amount is correct without Schedule D only when the form says Schedule D is not
    required). Blank lines read as zero and are listed in ``blank_as_zero``.
    """
    f8949 = [item for item in items if _form_code(item.pack) == _F8949_CODE]
    sched_ds = [item for item in items if _form_code(item.pack) == _SCHEDULE_D_CODE]
    f1040s = [item for item in items if _form_code(item.pack) == _F1040_CODE]
    nrs = [item for item in items if _form_code(item.pack) == _F1040NR_CODE]
    checks: list[CrossFormCheck] = []
    if not f8949 and not sched_ds:
        checks.extend(_capital_gain_without_schedule_d(f1040s, values_by_key, attached_8949=False))
        return checks
    if len(sched_ds) > 1:
        keys = [item.form_key for item in sched_ds]
        return [CrossFormCheck(
            form_key=keys[0], relation="one Schedule D per return", status=FAIL,
            detail=(
                f"{', '.join(keys)}: {len(keys)} Schedule D items in one filing — a return files one Schedule D, so "
                f"the Form 8949 totals and the Form 1040 capital gain line cannot be tied to either; keep the one "
                f"that belongs to this return and re-verify"
            ),
        )]
    sched_d = sched_ds[0] if sched_ds else None

    # Form 8949: route every part by its box; refuse a page of another year; caution on a page that repeats another.
    reference = sched_d or (f1040s[0] if len(f1040s) == 1 else None)
    routed: list[_RoutedPart] = []
    letters_by_row: dict[str, set[str]] = {}
    seen_pages: dict[tuple, str] = {}
    years = sorted({item.pack.tax_year for item in f8949})
    if reference is None and len(years) > 1:
        checks.append(CrossFormCheck(
            form_key=f8949[0].form_key, relation="Form 8949 items of one tax year", status=FAIL,
            detail=(
                f"{', '.join(item.form_key for item in f8949)}: Form 8949 items of tax years {years} in one filing — "
                f"a return reports the sales of its own year only; drop the other year's pages and re-verify"
            ),
        ))
    for item in f8949:
        key = item.form_key
        for pack_field in item.pack.fields:
            if pack_field.type == "checkbox" and ".box." in pack_field.line:
                part, _, box = pack_field.line.partition(".box.")
                route = _F8949_BOX_ROUTE.get(box)
                if route is not None and route[0] == part:
                    letters_by_row.setdefault(route[1], set()).add(box)
        if reference is not None and item.pack.tax_year != reference.pack.tax_year:
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}.tax_year == {reference.form_key}.tax_year", status=FAIL,
                detail=(
                    f"{key}: this Form 8949 is the {item.pack.tax_year} form but {reference.form_key} is "
                    f"{reference.pack.tax_year}'s — a return reports the sales of its own year on that year's Form "
                    f"8949 (a sale dated in another year belongs to that year's return); its totals are not counted. "
                    f"Refill it on the {reference.pack.tax_year} Form 8949 and re-verify"
                ),
            ))
            continue
        parts, part_checks = _f8949_parts(item, fields_by_key[key], values_by_key[key])
        checks.extend(part_checks)
        for routed_part in parts:
            signature = _f8949_page_signature(item, fields_by_key[key], routed_part.part)
            if signature:
                first = seen_pages.setdefault((routed_part.part, routed_part.box, signature), key)
                if first != key:
                    # A page that repeats another row for row is not proof of a re-import: calc form_8949 itself lays
                    # out two identical pages for 22 identical sales the filer confirmed with allow_identical, and on
                    # a joint return i8949 (2025) says "You and your spouse may list your transactions on separate
                    # forms or you may combine them. However, you must include on your Schedule D the totals from all
                    # Forms 8949 for both you and your spouse." So the repeat is SKIPPED with a caution and the page
                    # IS counted; the Schedule D row then decides (a re-import that Schedule D did not count FAILs
                    # there). Review V1, 2026-12.
                    row = _F8949_BOX_ROUTE[routed_part.box][1]
                    checks.append(CrossFormCheck(
                        form_key=key, relation=f"{key}.{routed_part.part} != {first}.{routed_part.part}",
                        status=SKIPPED,
                        detail=(
                            f"{key}: Form 8949 {_F8949_PART_LABEL[routed_part.part]} (box "
                            f"{routed_part.box.upper()}) repeats {first}'s page row for row — NOT checked as a "
                            f"duplicate, and counted toward Schedule D line {row}: identical pages can be separate "
                            f"sales (lots confirmed with calc form_8949's allow_identical, or each spouse's own Form "
                            f"8949 on a joint return). Caution: it may be the same statement attached twice (a "
                            f"re-imported statement counts its sales twice). CONFIRM at review that these are "
                            f"separate sales; if the page was attached twice, drop the duplicate item, recompute with "
                            f"calc schedule_d, and re-verify"
                        ),
                    ))
            routed.append(routed_part)

    for row, part in _SCHEDULE_D_8949_ROWS:
        feeding = [p for p in routed if _F8949_BOX_ROUTE[p.box][1] == row]
        boxes = letters_by_row.get(row, set())
        sum_of = f"sum(f8949[{'|'.join(sorted(b.upper() for b in boxes))}].{part}.2" if boxes else f"sum(f8949.{part}.2"
        where = f"box {_box_letters(boxes)} checked" if boxes else "the box for this row checked"
        if sched_d is None:
            nonzero = [
                f"{p.form_key} {p.part}.2.{c} {irs_round(v)}" for p in feeding for c, v in p.totals.items()
                if v is not None and irs_round(v) != 0
            ]
            if feeding:
                checks.append(CrossFormCheck(
                    form_key=feeding[0].form_key, relation=f"sched_d.{row} == {sum_of})", status=SKIPPED,
                    detail=(
                        f"{', '.join(dict.fromkeys(p.form_key for p in feeding))}: the Form 8949 line 2 totals with "
                        f"{where} not checked against Schedule D line {row}: no Schedule D is part of this filing"
                        + (f" — caution: {', '.join(nonzero)} (nonzero); these totals must be carried to Schedule D "
                           f"line {row}, so attach Schedule D and re-verify" if nonzero else "")
                    ),
                ))
            continue
        sd_key = sched_d.form_key
        sd_values = values_by_key[sd_key]
        sd_row = {c: _amount(sd_values, f"{row}.{c}") for c in _F8949_TOTAL_COLUMNS}
        sd_nonzero = {c: v for c, v in sd_row.items() if v is not None and irs_round(v) != 0}
        if not feeding and not sd_nonzero:
            continue  # nothing on either side of this row
        if not f8949:
            checks.append(CrossFormCheck(
                form_key=sd_key, relation=f"{sd_key}.{row} == {sum_of})", status=SKIPPED,
                detail=(
                    f"{sd_key}: Schedule D line {row} not checked against Form 8949: no Form 8949 is part of this "
                    f"filing — caution: "
                    + ", ".join(f"{row}.{c} is {irs_round(v)}" for c, v in sd_nonzero.items())
                    + f" (nonzero); line {row} is the total of every Form 8949 with {where}, so attach each Form 8949 "
                    f"page (one filing item per copy) and re-verify"
                ),
            ))
            continue
        for column in _F8949_TOTAL_COLUMNS:
            relation = f"{sd_key}.{row}.{column} == {sum_of}.{column})"
            blanks: list[str] = []
            lhs = sd_row[column]
            if lhs is None:
                blanks.append(f"{sd_key}.{row}.{column}")
            rhs = Decimal(0)
            terms: list[str] = []
            for p in feeding:
                total = p.totals[column]
                if total is None:
                    blanks.append(f"{p.form_key}.{p.part}.2.{column}")
                    total = Decimal(0)
                rhs += total
                terms.append(f"{p.form_key} box {p.box.upper()} {irs_round(total)}")
            lhs_dollars, rhs_dollars = irs_round(lhs or Decimal(0)), irs_round(rhs)
            added = " + ".join(terms) if terms else f"no Form 8949 page with {where}"
            blank_note = f"; blank-as-zero: {', '.join(blanks)}" if blanks else ""
            if lhs_dollars == rhs_dollars:
                checks.append(CrossFormCheck(
                    form_key=sd_key, relation=relation, status=PASS, lhs=lhs_dollars, rhs=rhs_dollars,
                    blank_as_zero=blanks,
                    detail=f"{sd_key}: {lhs_dollars} == {rhs_dollars} ({added}; whole dollars){blank_note}",
                ))
            else:
                checks.append(CrossFormCheck(
                    form_key=sd_key, relation=relation, status=FAIL, lhs=lhs_dollars, rhs=rhs_dollars,
                    blank_as_zero=blanks,
                    detail=(
                        f"{sd_key}: Schedule D line {row} column ({column}) is {lhs_dollars}, but the line 2 column "
                        f"({column}) totals of the Form 8949 pages with {where} add to {rhs_dollars} ({added})"
                        f"{blank_note} — the row is the total of every such page, each counted once; recompute with "
                        f"calc schedule_d from calc form_8949's pages, refill the wrong form, and re-verify"
                    ),
                ))

    if sched_d is None:
        checks.extend(_capital_gain_without_schedule_d(f1040s, values_by_key, attached_8949=True))
        return checks
    checks.extend(_capital_gain_line_checks(sched_d, f1040s, nrs, fields_by_key, values_by_key))
    return checks


def _capital_gain_key(item: FilingItem) -> str | CrossFormCheck:
    """The pack line key of a Form 1040's capital gain line (form_lines ``f1040.capital_gain``), or a SKIPPED check.

    Text names the line through ``form_line(year, 'f1040.capital_gain')`` itself (P-015), which carries a draft marker
    when the year's entry was read off a draft; the key is the bare designator.
    """
    year = item.pack.tax_year
    try:
        key = form_line_entry(year, "f1040.capital_gain").line
        form_line(year, "f1040.capital_gain")  # raises for a line the year's face does not have
    except FormLineError as exc:
        return CrossFormCheck(
            form_key=item.form_key, relation=f"{item.form_key}.capital_gain", status=SKIPPED,
            detail=f"{item.form_key}: the Form 1040 capital gain line is not recorded for {year} ({exc}); not checked",
        )
    assert key is not None  # form_line raised for an absent entry
    return key


def _capital_gain_without_schedule_d(
    f1040s: Sequence[FilingItem],
    values_by_key: Mapping[str, Mapping[str, float | int | Decimal]],
    *,
    attached_8949: bool,
) -> list[CrossFormCheck]:
    """SKIPPED: a Form 1040 whose capital gain line has no Schedule D in the filing to come from."""
    checks: list[CrossFormCheck] = []
    for item in f1040s:
        resolved = _capital_gain_key(item)
        if isinstance(resolved, CrossFormCheck):
            if attached_8949:
                checks.append(resolved)
            continue
        key, year = resolved, item.pack.tax_year
        value = _amount(values_by_key[item.form_key], key)
        nonzero = value is not None and irs_round(value) != 0
        if not nonzero and not attached_8949:
            continue
        caution = (
            f" — caution: line {form_line(year, 'f1040.capital_gain')} is {irs_round(value)} (nonzero); it is right "
            f"without Schedule D only when Schedule D is not required (the Form 1040 instructions' capital gain "
            f"distributions only case, with its box checked); otherwise attach Schedule D and re-verify"
            if nonzero else ""
        )
        checks.append(CrossFormCheck(
            form_key=item.form_key, relation=f"{item.form_key}.{key} == sched_d.16 or -sched_d.21", status=SKIPPED,
            detail=(
                f"{item.form_key}: Form 1040 line {form_line(year, 'f1040.capital_gain')} not checked against "
                f"Schedule D: no Schedule D is part of this filing{caution}"
            ),
        ))
    return checks


def _capital_gain_line_checks(
    sched_d: FilingItem,
    f1040s: Sequence[FilingItem],
    nrs: Sequence[FilingItem],
    fields_by_key: Mapping[str, Mapping[str, str]],
    values_by_key: Mapping[str, Mapping[str, float | int | Decimal]],
) -> list[CrossFormCheck]:
    """Schedule D line 16 / 21 -> the Form 1040 capital gain line, and the line 21 cap."""
    checks: list[CrossFormCheck] = []
    sd_key = sched_d.form_key
    sd_values = values_by_key[sd_key]
    line_16, line_21 = _amount(sd_values, "16"), _amount(sd_values, "21")
    net = irs_round(line_16) if line_16 is not None else 0
    entered_21 = abs(irs_round(line_21)) if line_21 is not None else 0
    f1040 = f1040s[0] if len(f1040s) == 1 and f1040s[0].pack.tax_year == sched_d.pack.tax_year else None

    # (1) the Form 1040 capital gain line.
    if len(f1040s) > 1:
        checks.append(CrossFormCheck(
            form_key=f1040s[0].form_key, relation="one Form 1040 per return", status=FAIL,
            detail=(
                f"{', '.join(item.form_key for item in f1040s)}: {len(f1040s)} Form 1040 items in one filing — "
                f"Schedule D line 16 belongs to one return; keep that return's Form 1040 and re-verify"
            ),
        ))
    elif f1040s and f1040 is None:
        item = f1040s[0]
        checks.append(CrossFormCheck(
            form_key=item.form_key, relation=f"{item.form_key}.tax_year == {sd_key}.tax_year", status=FAIL,
            detail=(
                f"{item.form_key}: this Form 1040 is the {item.pack.tax_year} form but {sd_key} is "
                f"{sched_d.pack.tax_year}'s Schedule D — file each year's Schedule D with that year's return, then "
                f"re-verify"
            ),
        ))
    elif f1040 is not None:
        resolved = _capital_gain_key(f1040)
        if isinstance(resolved, CrossFormCheck):
            checks.append(resolved)
        else:
            key = resolved
            if key not in {f.line for f in f1040.pack.fields}:
                checks.append(CrossFormCheck(
                    form_key=f1040.form_key, relation=f"{f1040.form_key}.{key}", status=FAIL,
                    detail=(
                        f"{f1040.form_key}: the {f1040.pack.tax_year} Form 1040 pack maps no line '{key}' (form_lines "
                        f"f1040.capital_gain), so the capital gain line cannot be read — fix the pack and re-verify"
                    ),
                ))
            else:
                checks.append(_form_1040_capital_gain_check(
                    f1040.form_key, f1040.pack.tax_year, key, values_by_key[f1040.form_key], sd_key, line_16, line_21,
                ))
    elif nrs:
        keys = ", ".join(item.form_key for item in nrs)
        checks.append(CrossFormCheck(
            form_key=nrs[0].form_key, relation=f"{nrs[0].form_key}.capital_gain == {sd_key}.16 or -{sd_key}.21",
            status=SKIPPED,
            detail=(
                f"{keys}: a Form 1040-NR filing — the investment checks (and calc schedule_d) do not cover Form "
                f"1040-NR filers, whose capital gains follow the nonresident rules; compare Schedule D lines 16 and 21 "
                f"with the Form 1040-NR capital gain line by hand"
            ),
        ))
    else:
        checks.append(CrossFormCheck(
            form_key=sd_key, relation=f"f1040.capital_gain == {sd_key}.16 or -{sd_key}.21", status=SKIPPED,
            detail=(
                f"{sd_key}: Schedule D line 16 not checked against Form 1040: no Form 1040 is part of this filing"
                + (f" — caution: line 16 is {net} (nonzero); attach the return and re-verify" if net else "")
            ),
        ))

    # (2) line 21: the smaller of the loss and the cap when line 16 is a loss; blank otherwise.
    if net >= 0:
        relation = f"{sd_key}.21 == 0 when {sd_key}.16 >= 0"
        if entered_21:
            checks.append(CrossFormCheck(
                form_key=sd_key, relation=relation, status=FAIL, lhs=entered_21, rhs=0,
                detail=(
                    f"{sd_key}: Schedule D line 21 is {entered_21} but line 16 is {net}, not a loss — line 21 is "
                    f"completed only for a loss (a gain or zero skips it); clear line 21 and re-verify"
                ),
            ))
        else:
            checks.append(CrossFormCheck(
                form_key=sd_key, relation=relation, status=PASS, lhs=0, rhs=0,
                detail=f"{sd_key}: line 16 is {net}, not a loss, and line 21 is blank",
            ))
        return checks
    loss = -net
    status = _filing_status(f1040, fields_by_key[f1040.form_key]) if f1040 is not None else None
    blank_note = f"; blank-as-zero: {sd_key}.21" if line_21 is None else ""
    if status is None:
        low, high = min(loss, _CAPITAL_LOSS_CAP_MFS), min(loss, _CAPITAL_LOSS_CAP)
        relation = (
            f"{sd_key}.21 == min(-{sd_key}.16, {_CAPITAL_LOSS_CAP}; {_CAPITAL_LOSS_CAP_MFS} if married filing "
            f"separately)"
        )
        why = "no Form 1040 of this year in the filing" if f1040 is None else "no single filing status checked on it"
        # Line 21 is one of two amounts, never a value between them (review V2): min(loss, 1,500) when married filing
        # separately, min(loss, 3,000) otherwise. A loss of 1,500 or less makes them equal, so no status is needed.
        if entered_21 == low == high:
            checks.append(CrossFormCheck(
                form_key=sd_key, relation=relation, status=PASS, lhs=entered_21, rhs=high,
                detail=(
                    f"{sd_key}: line 21 {entered_21} == the loss {loss} on line 16, the smaller amount under every "
                    f"filing status (min(loss, {_CAPITAL_LOSS_CAP_MFS:,}) == min(loss, {_CAPITAL_LOSS_CAP:,}) == "
                    f"{high}; whole dollars), so the filing status is not needed ({why})"
                ),
            ))
            return checks
        if entered_21 in (low, high):
            checks.append(CrossFormCheck(
                form_key=sd_key, relation=relation, status=SKIPPED,
                detail=(
                    f"{sd_key}: Schedule D line 21 is {entered_21} for a loss of {loss} on line 16 — the amount for "
                    f"married filing separately is min(loss, {_CAPITAL_LOSS_CAP_MFS:,}) = {low} and the amount for "
                    f"every other status is min(loss, {_CAPITAL_LOSS_CAP:,}) = {high}, so which is right depends on "
                    f"the filing status, and there is {why}; add the return to the filing and re-verify"
                ),
            ))
            return checks
        checks.append(CrossFormCheck(
            form_key=sd_key, relation=relation, status=FAIL, lhs=entered_21, rhs=high,
            blank_as_zero=[f"{sd_key}.21"] if line_21 is None else [],
            detail=(
                f"{sd_key}: Schedule D line 21 is {entered_21}, but line 16 is a loss of {loss}, and line 21 is "
                f"\"the smaller of: The loss on line 16; or ($3,000), or if married filing separately, ($1,500)\" — "
                + (f"{high} under every filing status" if low == high else f"{low} or {high} by filing status")
                + f", never {entered_21}{blank_note}; recompute with calc schedule_d, refill line 21 and the Form "
                f"1040 capital gain line, and re-verify"
            ),
        ))
        return checks
    cap = _CAPITAL_LOSS_CAP_MFS if status == "mfs" else _CAPITAL_LOSS_CAP
    want = min(loss, cap)
    relation = f"{sd_key}.21 == min(-{sd_key}.16, {cap})"
    status_text = "married filing separately" if status == "mfs" else f"filing status '{status}'"
    if status == "hoh" and entered_21 == _CAPITAL_LOSS_CAP_MFS < want:
        # IRC 1211(b)(1) halves the cap for "a married individual filing a separate return" and does not refer to section
        # 7703, so it holds for a head of household who is still married. No box of the return says whether they are.
        checks.append(CrossFormCheck(
            form_key=sd_key, relation=relation, status=SKIPPED,
            detail=(
                f"{sd_key}: Schedule D line 21 is {entered_21} for a loss of {loss} on line 16, with head of household "
                f"checked on {f1040.form_key} — that is the amount for somebody who is married and files without the "
                f"spouse (IRC 1211(b)(1); IRS Pub. 550 (2025), p. 101), and {want} for somebody unmarried; the return does "
                f"not say which, so confirm that the filer is married"
            ),
        ))
    elif entered_21 == want:
        checks.append(CrossFormCheck(
            form_key=sd_key, relation=relation, status=PASS, lhs=entered_21, rhs=want,
            detail=(
                f"{sd_key}: line 21 {entered_21} == min(loss {loss}, cap {cap}) ({status_text} on "
                f"{f1040.form_key}; whole dollars)"
            ),
        ))
    else:
        checks.append(CrossFormCheck(
            form_key=sd_key, relation=relation, status=FAIL, lhs=entered_21, rhs=want,
            blank_as_zero=[f"{sd_key}.21"] if line_21 is None else [],
            detail=(
                f"{sd_key}: Schedule D line 21 is {entered_21}, but with line 16 a loss of {loss} and {status_text} "
                f"checked on {f1040.form_key} it is the smaller of the loss and {cap}: {want}{blank_note} — "
                f"recompute with calc schedule_d, refill line 21 and the Form 1040 capital gain line, and re-verify"
            ),
        ))
    return checks


def _form_1040_capital_gain_check(
    f1040_key: str,
    year: int,
    key: str,
    f1040_values: Mapping[str, float | int | Decimal],
    sd_key: str,
    line_16: Decimal | None,
    line_21: Decimal | None,
) -> CrossFormCheck:
    """Form 1040 capital gain line == line 16 (a gain), -|line 21| (a loss), 0 (zero)."""
    blanks: list[str] = []
    value = _amount(f1040_values, key)
    if value is None:
        blanks.append(f"{f1040_key}.{key}")
    if line_16 is None:
        blanks.append(f"{sd_key}.16")
    net = irs_round(line_16) if line_16 is not None else 0
    if net > 0:
        want, source = net, f"line 16 ({net}, a gain)"
    elif net < 0:
        if line_21 is None:
            blanks.append(f"{sd_key}.21")
        want = -abs(irs_round(line_21)) if line_21 is not None else 0
        source = f"minus line 21 ({want}; line 16 is a loss of {-net})"
    else:
        want, source = 0, "0 (line 16 is zero)"
    filled = irs_round(value) if value is not None else 0
    relation = (
        f"{f1040_key}.{key} == ({sd_key}.16 if {sd_key}.16 > 0; -|{sd_key}.21| if {sd_key}.16 < 0; 0 if "
        f"{sd_key}.16 == 0)"
    )
    blank_note = f"; blank-as-zero: {', '.join(blanks)}" if blanks else ""
    if filled == want:
        return CrossFormCheck(
            form_key=f1040_key, relation=relation, status=PASS, lhs=filled, rhs=want, blank_as_zero=blanks,
            detail=(
                f"{f1040_key}: line {form_line(year, 'f1040.capital_gain')} {filled} == Schedule D {source} (whole "
                f"dollars){blank_note}"
            ),
        )
    return CrossFormCheck(
        form_key=f1040_key, relation=relation, status=FAIL, lhs=filled, rhs=want, blank_as_zero=blanks,
        detail=(
            f"{f1040_key}: Form 1040 line {form_line(year, 'f1040.capital_gain')} is {filled}, but {sd_key} gives "
            f"{want}: Schedule D {source}"
            f"{blank_note} — a gain carries line 16, a loss the capped line 21 as a negative number, zero carries 0; "
            f"refill the Form 1040 line from the schedule_d result and re-verify"
        ),
    )


# JW2c (P1-04): a first-name identity line and the separate middle-initial line beside it, as packs name them
# ("name.first" -> "name.middle_initial", "name.spouse_first" -> "name.spouse_middle_initial", "tp_first_name" ->
# "tp_middle_initial", "FIRSTNAME" -> "MIDDLEINITIAL"; IA 1040 prints "First Name MI" and maps "name.mi"; OR-40
# prints "First name" and "Initial" and maps "name.initial"). Form W-7 prints "1a First name Middle name Last name"
# and maps "name.middle", a full middle name whose first letter is the initial. A pack that maps the identity line
# without such a sibling carries a combined box: Form 1040's "Your first name and middle initial".
_MIDDLE_INITIAL_SIBLINGS = (
    ("first_name", "middle_initial"), ("FIRSTNAME", "MIDDLEINITIAL"), ("first", "middle_initial"),
    ("first", "mi"), ("first", "initial"),
)
_MIDDLE_NAME_SIBLINGS = (("first", "middle"),)


def _middle_initial_line(pack: FormPack, name: str) -> tuple[str, bool] | None:
    """The separate middle-initial (or middle-name) line this pack maps beside identity line ``name``, or None (a
    combined box). The flag is True for a full middle name, whose first letter is the initial."""
    lines = {f.line for f in pack.fields}
    for siblings, full in ((_MIDDLE_INITIAL_SIBLINGS, False), (_MIDDLE_NAME_SIBLINGS, True)):
        for old, new in siblings:
            head, found, tail = name.rpartition(old)
            if found and f"{head}{new}{tail}" in lines:
                return f"{head}{new}{tail}", full
    return None


# JW2c verifier round 1: the separate unit box beside a street identity line. Form 1040 prints "Home address (number
# and street)" and "Apt. no." apart (key mailing_address.apt; Form 540 "Apt. no/ste. no.", apt_no; LA IT-540 a unit
# type and number, unit_number; DC D-40 a second address line, street2), while one-box states print the apartment
# inside the street box: ME 1040ME "Current Mailing Address (P.O. Box, street, and apartment number)", KY 740
# "Mailing Address (Number and Street including Apartment Number or P.O. Box)".
_STREET_UNIT_SIBLINGS = ("apt", "apt_no", "unit_number", "street2")
# Unit designators, dropped from both sides of a composed street comparison: "Apt. no." holds just "4B" while the
# one-box street reads "100 Main St Apt 4B" or "100 Main St #4B".
_UNIT_DESIGNATORS = frozenset({"apt", "apartment", "unit", "ste", "suite", "no", "number", "lot", "rm", "room"})


def _street_unit_lines(pack: FormPack, name: str) -> list[str]:
    """The separate unit lines this pack maps beside street identity line ``name`` (empty: a one-box street)."""
    head, found, tail = name.rpartition("street")
    if not found or tail:
        return []
    lines = {f.line for f in pack.fields}
    return [f"{head}{unit}" for unit in _STREET_UNIT_SIBLINGS if f"{head}{unit}" in lines]


def _street_words(value: str) -> tuple[str, ...]:
    """A street with its unit, as case-folded words without punctuation or unit designators."""
    return tuple(word for word in _ADDR_TOKEN_RE.findall(value.casefold()) if word not in _UNIT_DESIGNATORS)


# Per-person identity fields whose other (per-filing) forms are still compared among themselves.
_PER_PERSON_REST_COMPARED = frozenset({"name"})

# P1-09b e2e: SSN / TIN identity lines, compared by their digits when every value is 9 digits once spaces and hyphens
# are dropped. The packs that carry `format: ssn_digits_only` (Form 8949, Form 1040) write '999-88-1234' as
# '999881234' while others (Schedule D, Schedule B) write it as given, and both faces print the same filer's number
# (Schedule D "Your social security number"; Form 8949 "Social security number or taxpayer identification number"),
# so the dashes alone FAILed a correct filing. Also any identity line some item's pack formats as an SSN.
_SSN_IDENTITY_LINES = frozenset({"identifying_number", "spouse.identifying_number", "spouse_identifying_number",
                                 "spouse_ssn"})
_SSN_NINE_DIGITS_RE = re.compile(r"[0-9]{9}")  # ASCII digits only: a bare \d also matches other scripts' digits


def _is_ssn_identity_line(name: str, items: Sequence[FilingItem]) -> bool:
    """True for an SSN / TIN identity line: a known SSN key, or one some item's pack formats as an SSN."""
    return name in _SSN_IDENTITY_LINES or any(
        f.line == name and f.format in SSN_FORMATS for item in items for f in item.pack.fields
    )


def _ssn_digits(values: Iterable[str]) -> list[str] | None:
    """Each value's 9 digits with spaces and hyphens dropped, or None when any value is not 9 digits that way."""
    digits = [value.replace(" ", "").replace("-", "") for value in values]
    return digits if all(_SSN_NINE_DIGITS_RE.fullmatch(d) for d in digits) else None


def _first_and_initial(value: str) -> tuple[str, str]:
    """Split 'first name and middle initial' into (first name, initial), periods dropped, spaces collapsed, case-folded.

    A trailing one-letter word is the initial: 'Avery J.' -> ('avery', 'j'); 'Mary Ann' -> ('mary ann', '');
    'Joe' -> ('joe', ''), so 'Jo' + 'E' never passes for 'Joe'.
    """
    words = value.replace(".", " ").casefold().split()
    if len(words) > 1 and len(words[-1]) == 1:
        return " ".join(words[:-1]), words[-1]
    return " ".join(words), ""


def _forms_of_one_spouse(items: Sequence[FilingItem], fields_by_key: Mapping[str, Mapping[str, str]]) -> set[tuple[str, str]]:
    """The (form_key, line) of the name and number on the Schedules C and SE of a joint return that are those of one spouse.

    "Show the name of the spouse with self-employment income on Schedule SE. If both spouses have self-employment income, each must
    file a separate Schedule SE" (its instructions, 2023-2026); Schedule C asks for the "Name of proprietor". The other forms
    carry both names and the first number, so these are held against the persons on Form 1040: the number has to be that of one of
    them, and the name has to have the first and last name of the same one."""
    returns = [item for item in items if _form_code(item.pack) == _F1040_CODE]
    if len(returns) != 1:
        return set()

    def text(item: FilingItem, line: str) -> str:
        field = next((f for f in item.pack.fields if f.line == line), None)
        return (_lookup_raw(item.pack, field, fields_by_key[item.form_key]) or "").strip() if field else ""

    main = returns[0]
    joint = next((f for f in main.pack.fields if f.line == "filing_status.mfj"), None)
    if joint is None or not _checkbox_member_selected(main.pack, joint, fields_by_key[main.form_key]):
        return set()
    persons = [(text(main, number).replace("-", "").replace(" ", ""), text(main, first), text(main, last)) for number, first, last in (
        ("identifying_number", "name.first", "name.last"),
        ("spouse.identifying_number", "spouse.first_name", "spouse.last_name"))]
    found: set[tuple[str, str]] = set()
    for item in items:
        if item.pack.tax_year != main.pack.tax_year or item.pack.form not in ("Schedule C (Form 1040)", "Schedule SE (Form 1040)"):
            continue
        digits = text(item, "identifying_number").replace("-", "").replace(" ", "")
        person = next((p for p in persons if digits and p[0] == digits), None)
        if person is None:
            continue
        found.add((item.form_key, "identifying_number"))
        words = [part.casefold().replace(".", " ").replace(",", " ").split() for part in (*person[1:], text(item, "name"))]
        if words[0] and words[1] and {words[0][0], *words[1]} <= set(words[2]):
            found.add((item.form_key, "name"))
    return found


def _identity_checks(
    items: Sequence[FilingItem],
    fields_by_key: Mapping[str, Mapping[str, str]],
) -> list[IdentityCheck]:
    attached = _filed_with_a_return(items)
    identity_names: list[str] = []
    for item in items:
        for name in item.pack.identity_fields:
            if name not in identity_names:
                identity_names.append(name)

    checks: list[IdentityCheck] = []
    one_spouse = _forms_of_one_spouse(items, fields_by_key)
    for name in identity_names:
        of_a_spouse: dict[str, str] = {}
        values_by_form: dict[str, str] = {}
        initials_by_form: dict[str, str] = {}  # JW2c: the separate middle initial, for packs that map one
        units_by_form: dict[str, str] = {}  # JW2c: the separate unit box(es) beside a street line
        blank_by_rule: list[str] = []
        for item in items:
            pack_field = next((f for f in item.pack.fields if f.line == name), None)
            if pack_field is None:
                continue  # schedules legitimately omit some identity lines
            if name in item.pack.identity_excluded_lines:
                continue  # JW2c: same key, a different box (KY 740 "Last, First, MI"; OR-40 last name; AR first name)
            raw = _lookup_raw(item.pack, pack_field, fields_by_key[item.form_key]) or ""
            value = normalize_on_disk(pack_field, raw)
            initial_line = _middle_initial_line(item.pack, name)
            if initial_line is not None:
                initial_key, full_middle_name = initial_line
                initial_field = next(f for f in item.pack.fields if f.line == initial_key)
                initial_raw = _lookup_raw(item.pack, initial_field, fields_by_key[item.form_key]) or ""
                initial = normalize_on_disk(initial_field, initial_raw).strip()
                initials_by_form[item.form_key] = initial[:1] if full_middle_name else initial
            unit_lines = _street_unit_lines(item.pack, name)
            if unit_lines:
                units = []
                for unit_line in unit_lines:
                    unit_field = next(f for f in item.pack.fields if f.line == unit_line)
                    units.append(normalize_on_disk(
                        unit_field, _lookup_raw(item.pack, unit_field, fields_by_key[item.form_key]) or ""))
                units_by_form[item.form_key] = " ".join(unit for unit in units if unit)
            if not value and name not in item.pack.identity_fields:
                # A pack that MAPS a line without DECLARING it in its own
                # identity_fields is not promising to carry it, so a BLANK there is
                # "not applicable on this form", not a mismatch. Form 8606 is the
                # shipped case that forced this: its page-1 address block prints
                # "Fill in Your Address Only if You Are Filing This Form by Itself
                # and Not With Your Tax Return", so on the ordinary ATTACHED path
                # every address box is correctly blank — and because this function
                # takes the UNION of every pack's identity_fields and then evaluated
                # each name against every pack that merely MAPPED it, f1040nr's
                # declared mailing_address.street was compared against 8606's
                # correct blank and FAILed every normal 8606 filing (found
                # 2026-08-26 by the Phase-I1 adversarial pack review, reproduced end
                # to end). Two things keep P-002's protection intact: a NON-blank
                # value is still compared, so a typo'd address on a schedule is
                # still caught; and a pack that DECLARES the name is never skipped,
                # which is also why values_by_form can never come out empty here
                # (identity_fields entries are schema-checked to be real lines).
                continue
            if not value and item.form_key in attached and name in item.pack.standalone_only_lines:
                # The form prints "Fill in your address(es) only if you are filing this form by itself and not
                # with your (U.S.) tax return", and this filing holds the return: the blank is what the form asks
                # for. Form 8843 DECLARES mailing_address (a standalone 8843 must carry the current address,
                # P-002), so the 8606 rule above never reached it, and every correct 1040-NR + 8843 filing FAILed
                # here (Phase K JK27, found by the journey-2 golden). A filled value is still compared.
                blank_by_rule.append(item.form_key)
                continue
            if (item.form_key, name) in one_spouse:
                of_a_spouse[item.form_key] = value
                continue
            values_by_form[item.form_key] = value
        if of_a_spouse and not values_by_form:
            checks.append(IdentityCheck(
                field=name, status=PASS, values=of_a_spouse,
                detail=f"identity field '{name}': {', '.join(of_a_spouse)} name(s) one of the two persons on Form 1040"))
            continue
        if not values_by_form and blank_by_rule:
            checks.append(
                IdentityCheck(
                    field=name,
                    status=SKIPPED,
                    detail=(
                        f"identity field '{name}' is blank on {', '.join(blank_by_rule)}, which carry it only "
                        f"when filed by themselves; this filing holds a return "
                        f"({', '.join(sorted(_return_keys(items)))}), so the blank is correct and there is "
                        f"nothing to compare"
                    ),
                )
            )
            continue
        if not values_by_form:
            checks.append(
                IdentityCheck(
                    field=name,
                    status=FAIL,
                    detail=(
                        f"identity field '{name}' is declared in identity_fields but no "
                        f"pack in this filing maps a line with that key — add the line to "
                        f"fields[] in the pack(s) or remove it from identity_fields"
                    ),
                )
            )
            continue
        # JW2c (P1-04): when one form prints "first name" and "initial" in separate boxes and another prints one
        # "first name and middle initial" box (Form 1040), each form's value is read as first name + initial (periods
        # dropped, spaces collapsed, case-folded). The first names must match, and so must the initials where both
        # forms carry one: 'Avery J.' matches 'Avery' + 'J' (and W-7's 'Avery' + middle name 'Jordan'), and an initial
        # left off one form is no difference (a blank initial box, or a combined box holding the first name alone,
        # passed before JW2c too); 'Avery J.' against 'Avery' + 'K' and 'Avery' against 'Avory' still differ. Forms
        # that all print the same shape compare as before.
        initials = {key: initials_by_form[key] for key in values_by_form if key in initials_by_form}
        composed = 0 < len(initials) < len(values_by_form)
        composed_note = ""
        if composed:
            values_by_form = {
                key: f"{value} {initials[key]}".strip() if key in initials else value
                for key, value in values_by_form.items()
            }
            combined = [key for key in values_by_form if key not in initials]
            composed_note = (
                f" (compared as first name + middle initial: {', '.join(sorted(initials))} print(s) a separate "
                f"initial box, {', '.join(combined)} one box; an initial on one form only is no difference; "
                f"periods, extra spaces and case ignored)"
            )
        listing = ", ".join(f"{key}={value!r}" for key, value in values_by_form.items())
        if composed:
            parsed = [_first_and_initial(value) for value in values_by_form.values()]
            firsts = {first for first, _ in parsed}
            if len(firsts) == 1 and len({initial for _, initial in parsed if initial}) <= 1:
                distinct = firsts
            else:
                distinct = {f"{first} {initial}".strip() for first, initial in parsed}
        else:
            distinct = {value.casefold() for value in values_by_form.values()}
            # P1-09b e2e (widen only): an SSN written '999-88-1234' on one form and '999881234' on another is one
            # number. Only when every value is 9 digits once spaces and hyphens are dropped; a different SSN, a blank
            # or 'NRA' still differs.
            if len(distinct) > 1 and _is_ssn_identity_line(name, items):
                digits = _ssn_digits(values_by_form.values())
                if digits is not None and len(set(digits)) == 1:
                    distinct = set(digits)
                    composed_note = " (compared as SSN digits: spaces and hyphens ignored)"
            # JW2c verifier round 1 (widen only): a street that differs as printed passes when one form prints the
            # apartment in its own box and another inside the street box, and street + unit there reads the same
            # words as the one-box street (unit designators, punctuation and case ignored). A different street or
            # unit still differs.
            units = {key: units_by_form[key] for key in values_by_form if key in units_by_form}
            if len(distinct) > 1 and 0 < len(units) < len(values_by_form):
                with_units = {
                    key: f"{value} {units[key]}".strip() if key in units else value
                    for key, value in values_by_form.items()
                }
                if len({_street_words(value) for value in with_units.values()}) == 1:
                    distinct = {next(iter(distinct))}
                    composed_note = (
                        f" (compared as street + unit: {', '.join(sorted(units))} print(s) the unit in a separate "
                        f"box, {', '.join(key for key in values_by_form if key not in units)} inside the street "
                        f"box; unit designators, punctuation and case ignored)"
                    )
        if distinct == {""}:
            checks.append(
                IdentityCheck(
                    field=name,
                    status=FAIL,
                    values=values_by_form,
                    detail=(
                        f"identity field '{name}' is blank on every form ({listing}) — "
                        f"fill it on each form via fill_form before verifying"
                    ),
                )
            )
        elif len(distinct) > 1 and any(
            name in item.pack.identity_per_person
            for item in items
            if item.form_key in values_by_form
        ) and not (
            # JW2c verifier round 1: Forms 8606 and 5329 declare "name" per person, and the schedules beside them carry
            # "Name(s) shown on Form 1040"; a name typo between two schedules still fails, as it did before the
            # declaration. identifying_number keeps its whole-field SKIP: Schedules C and SE carry the SSN of the
            # person they are about without declaring it, so comparing the rest could fail a correct joint return.
            name in _PER_PERSON_REST_COMPARED
            and len({
                value.casefold() for key, value in values_by_form.items()
                if not any(item.form_key == key and name in item.pack.identity_per_person for item in items)
            }) > 1
        ):
            # PER-PERSON identity field: the difference is legitimate, so FAIL would
            # reject a correct return (Form 8889's box is printed "Social security
            # number of HSA beneficiary"; Form 8606's header is "If married, file a
            # separate form for each spouse required to file" — on a joint return
            # either legitimately carries the SPOUSE's SSN while the 1040 carries the
            # primary filer's). SKIPPED is the status this repo already defines for
            # exactly this shape: "silence would hide them, FAIL would reject
            # legitimate filings". Both values stay printed, so a genuine typo is
            # still in front of the operator at the mandatory review step.
            owners = sorted(
                item.form_key for item in items
                if item.form_key in values_by_form and name in item.pack.identity_per_person
            )
            checks.append(
                IdentityCheck(
                    field=name,
                    status=SKIPPED,
                    values=values_by_form,
                    detail=(
                        f"identity field '{name}' differs across the filing: {listing} — NOT checked, "
                        f"because {', '.join(owners)} declare(s) it PER PERSON: that form is filed per "
                        f"spouse, so its value belongs to the person the form is about and may "
                        f"legitimately differ from the return's primary filer. CONFIRM at review that "
                        f"each value belongs to the right person; if they should match, this is a typo "
                        f"the gate cannot catch for you"
                    ),
                )
            )
        elif len(distinct) > 1:
            checks.append(
                IdentityCheck(
                    field=name,
                    status=FAIL,
                    values=values_by_form,
                    detail=(
                        f"identity field '{name}' differs across the filing: {listing}{composed_note} — "
                        f"every form must carry the same value; refill the mismatched "
                        f"form(s). For addresses, use the user's CURRENT mailing address "
                        f"(where they receive mail TODAY — pitfall P-002)"
                    ),
                )
            )
        else:
            sample = next(iter(values_by_form.values()))
            scope = (
                f"matches on all {len(values_by_form)} forms"
                if len(values_by_form) > 1
                else "present on one form only — nothing to cross-check"
            )
            checks.append(
                IdentityCheck(
                    field=name,
                    status=PASS,
                    values=values_by_form,
                    detail=f"identity field '{name}' {scope}: {sample!r}{composed_note}",
                )
            )
    return checks


_ADDR_TOKEN_RE = re.compile(r"[a-z0-9]+")

# USPS street/unit/directional abbreviations + full state names, canonicalized to ONE
# form so "100 Current Street, Illinois" and "100 Current St, IL" compare equal. The
# form/user may abbreviate either side, so both sides are canonicalized before diffing.
_ADDR_CANON = {
    "street": "st", "avenue": "ave", "boulevard": "blvd", "road": "rd", "drive": "dr",
    "lane": "ln", "court": "ct", "circle": "cir", "place": "pl", "terrace": "ter",
    "parkway": "pkwy", "highway": "hwy", "square": "sq", "trail": "trl", "way": "way",
    "apartment": "apt", "suite": "ste", "unit": "unit", "building": "bldg",
    "floor": "fl", "room": "rm", "north": "n", "south": "s", "east": "e", "west": "w",
    "northeast": "ne", "northwest": "nw", "southeast": "se", "southwest": "sw",
    "post": "po", "box": "box",
}
_STATE_CANON = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca",
    "colorado": "co", "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga",
    "hawaii": "hi", "idaho": "id", "illinois": "il", "indiana": "in", "iowa": "ia",
    "kansas": "ks", "kentucky": "ky", "louisiana": "la", "maine": "me", "maryland": "md",
    "massachusetts": "ma", "michigan": "mi", "minnesota": "mn", "mississippi": "ms",
    "missouri": "mo", "montana": "mt", "nebraska": "ne", "nevada": "nv", "ohio": "oh",
    "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa", "tennessee": "tn", "texas": "tx",
    "utah": "ut", "vermont": "vt", "virginia": "va", "washington": "wa", "wisconsin": "wi",
    "wyoming": "wy",
}
# Multi-word state names must collapse to their USPS code BEFORE tokenization —
# tokenizing first would mangle them ("West Virginia" -> {'w','va'} = Virginia + a
# directional) and false-FAIL every NY/NJ/NC/... filer who spelled the state out.
_STATE_PHRASE_RE = re.compile(
    r"\b(new york|new jersey|new hampshire|new mexico|north carolina|south carolina|"
    r"north dakota|south dakota|rhode island|west virginia|district of columbia|puerto rico)\b"
)
_STATE_PHRASE_CODE = {
    "new york": "ny", "new jersey": "nj", "new hampshire": "nh", "new mexico": "nm",
    "north carolina": "nc", "south carolina": "sc", "north dakota": "nd", "south dakota": "sd",
    "rhode island": "ri", "west virginia": "wv", "district of columbia": "dc", "puerto rico": "pr",
}
# "P.O. Box" / "PO Box" / "Post Office Box" all collapse to one token pre-tokenization
# (otherwise "p", "o" splinters); zip+4 collapses to the 5-digit zip on BOTH sides.
_PO_BOX_RE = re.compile(r"\b(?:p\.?\s*o\.?|post\s+office)\s*box\b")
_ZIP4_RE = re.compile(r"\b(\d{5})-\d{4}\b")
# Tokens that carry no address identity: country designators, filler, and bare unit
# DESIGNATORS (the form prints "Apt. no." and holds just "4B", while the user's
# confirmed string naturally reads "Apt 4B" — the unit NUMBER still carries identity).
# "fl"(oor) is deliberately NOT noise: it is Florida's USPS code.
_ADDR_NOISE = {"usa", "us", "united", "states", "of", "the", "and",
               "apt", "ste", "unit", "bldg", "rm", "no", "number"}


def _addr_tokens(text: str) -> set[str]:
    """Canonical address tokens, lowercased — order/punctuation/abbreviation-agnostic."""
    t = text.casefold()
    t = _ZIP4_RE.sub(r"\1", t)
    t = _PO_BOX_RE.sub("pobox", t)
    t = _STATE_PHRASE_RE.sub(lambda m: _STATE_PHRASE_CODE[m.group(1)], t)
    out = set()
    for tok in _ADDR_TOKEN_RE.findall(t):
        tok = _ADDR_CANON.get(tok, _STATE_CANON.get(tok, tok))
        if tok not in _ADDR_NOISE:
            out.add(tok)
    return out


# zip+4 lives in a SEPARATE component on some packs (DC zip4, OR zip_plus4, MO d.zipext);
# it is optional precision, not address identity — exclude it from the joined comparison.
_ZIP4_COMPONENT_RE = re.compile(r"(?i)zip.?(?:4|_?ext|_?plus_?4)$")


# Which pack lines hold the FILER's own current mailing address. Shipped packs name it
# many ways (mailing_address.street, home_address + city + zip_code, address_line1, ...),
# and many packs also carry addresses that must NOT participate (preparer, spouse-deceased,
# physician, school, landlord, moving-expense, MD's separate PHYSICAL address, ...).
# _FILER_ADDR_INCLUDE selects candidate lines; _FILER_ADDR_EXCLUDE vetoes non-filer ones.
# test_verify pins the exact per-pack selection as a reviewed golden fixture, so a new
# pack whose address lines fall through gets caught by the suite, not in production.
_FILER_ADDR_INCLUDE = re.compile(
    r"""(?ix)^ (?:voucher_\d+\.)? (?:
          mailing_address (?:$|[._])           # mailing_address, .street/.city/..., _line1
        | (?:current_home_|home_|present_)?address (?:_?line_?\d)? $
        | mailing_(?:city|zip|state) \w*
        | city (?:_(?:or_)?(?:town|post_office))? (?:_or_post_office)? (?:_town_post_office)? $
        | city_town_or_post_office $
        | state $
        | zip (?:_?code|_or_postal_code|_ext)? $
        | d\.zip (?:code|ext) $                 # MO's letter-prefixed zip cells
    )"""
)
_FILER_ADDR_EXCLUDE = re.compile(
    r"(?i)spouse|preparer|prep|firm|employer|physician|landlord|school|schhbc|business|"
    r"foreign|home_country|email|crp|movexp|nri_|physical|deceased|estate|voucher\.name|"
    r"^22[ab]\.|in_care_of|care_of"
)


def _is_filer_address_line(line: str) -> bool:
    return bool(_FILER_ADDR_INCLUDE.match(line)) and not _FILER_ADDR_EXCLUDE.search(line)


def _confirmed_address_checks(
    forms: Sequence[tuple[str, FormPack, Mapping[str, str]]],
    confirmed_current_address: str,
    attached: frozenset[str] = frozenset(),
) -> list[IdentityCheck]:
    """Compare each form's TAXPAYER MAILING address against the user-confirmed current address.

    Pitfall P-002's original shape: ONE wrong historical address landing consistently on
    every form passes the cross-form consistency check — only a comparison against the
    address the user confirmed they receive mail at TODAY can catch it.

    Only the FILER's own mailing address participates (see ``_is_filer_address_line``);
    preparer/spouse/physician/school/landlord/physical/foreign addresses are excluded.
    Component-split addresses are joined, both sides are canonicalized (USPS
    abbreviations + state names), and the canonical token SETS must match exactly —
    symmetric, so a wrong house number ('10' vs '100'), a missing city, an extra unit,
    or a stale street all FAIL, while 'Street' vs 'St' and 'Illinois' vs 'IL' PASS.
    A participating form whose address lines are all blank FAILs explicitly (a blank
    return address is exactly the P-002 hazard). ``attached`` names the forms filed WITH a
    return: their ``standalone_only_lines`` are correctly blank and do not make the form
    participate (a filled one still does).
    """
    if not normalize_text(confirmed_current_address):
        raise ValueError(
            "confirmed_current_address is blank — pass the user's CURRENT mailing address "
            "(where they receive mail TODAY, from intake), or omit the parameter"
        )
    want_tokens = _addr_tokens(confirmed_current_address)
    field_label = "mailing_address (vs user-confirmed current address)"

    per_form: dict[str, dict[str, str]] = {}
    participating: set[str] = set()
    for key, pack, fields in forms:
        for pack_field in pack.fields:
            if pack_field.type == "checkbox" or not _is_filer_address_line(pack_field.line):
                continue
            if _ZIP4_COMPONENT_RE.search(pack_field.line):
                continue  # zip+4 is optional precision, not identity
            raw = _lookup_raw(pack, pack_field, fields)
            value = normalize_on_disk(pack_field, raw) if raw is not None else ""
            if not value and key in attached and pack_field.line in pack.standalone_only_lines:
                continue  # "Fill in your address only if you are filing this form by itself" (Phase K JK27)
            participating.add(key)
            if value:
                per_form.setdefault(key, {})[pack_field.line] = value

    if not participating:
        return [
            IdentityCheck(
                field=field_label,
                status=FAIL,
                detail=(
                    "confirmed_current_address was supplied but no pack in this filing maps a "
                    "filer mailing-address line — map the taxpayer's mailing address (e.g. "
                    "'mailing_address.street' / 'home_address' + 'city' + 'zip_code') so the "
                    "P-002 cross-check can run, or omit the parameter"
                ),
            )
        ]

    checks: list[IdentityCheck] = []
    for key in sorted(participating):
        comps = per_form.get(key)
        if not comps:
            checks.append(
                IdentityCheck(
                    field=field_label,
                    status=FAIL,
                    detail=(
                        f"form {key!r} maps filer mailing-address lines but they are all BLANK — "
                        f"fill the current mailing address via fill_form and re-verify (a blank "
                        f"return address is pitfall P-002: IRS mail cannot reach the filer)"
                    ),
                )
            )
            continue
        on_disk = ", ".join(comps[k] for k in sorted(comps))
        disk_tokens = _addr_tokens(on_disk)
        missing = sorted(want_tokens - disk_tokens)
        extra = sorted(disk_tokens - want_tokens)
        if missing or extra:
            checks.append(
                IdentityCheck(
                    field=field_label,
                    status=FAIL,
                    values=comps,
                    detail=(
                        f"form {key!r} mailing address {on_disk!r} differs from the user-confirmed "
                        f"CURRENT mailing address {confirmed_current_address!r}"
                        f"{' (missing: ' + ', '.join(missing) + ')' if missing else ''}"
                        f"{' (unexpected: ' + ', '.join(extra) + ')' if extra else ''} — "
                        f"a consistent but outdated address still sends IRS bills and notices to the "
                        f"wrong place (pitfall P-002); refill the mailing address and re-verify"
                    ),
                )
            )
        else:
            checks.append(
                IdentityCheck(
                    field=field_label,
                    status=PASS,
                    values=comps,
                    detail=(
                        f"form {key!r} mailing address {on_disk!r} matches the user-confirmed current "
                        f"mailing address"
                    ),
                )
            )
    return checks


# The field label of a page-header mirror check: P-002 must not read a mirror line whose key says "address" as the
# filing's return address.
_MIRROR_CHECK_LABEL = "page-header mirror "
# A value written with digits, dashes and spaces only: a number in some dash style (an SSN, an ITIN).
_NUMBER_SHAPE_RE = re.compile(r"[0-9 -]+")


def _mirror_key(pack_field: PackField, text: str) -> str:
    """How a mirror is compared: whitespace-collapsed and case-insensitive, digits only on a comb or SSN line."""
    if pack_field.comb or pack_field.format in SSN_FORMATS:
        digits = digits_only(text)
        if digits:
            return digits
    return normalize_text(text).casefold()


def _mirror_same(pack_field: PackField, actual: str, expected: str) -> bool:
    """Whether an on-disk mirror repeats what its template builds (:func:`_mirror_key`).

    Digits only, too, when BOTH values are written with digits, dashes and spaces alone: CA's "Your SSN or ITIN:"
    header is a plain text box, and 999880101 on Side 1 with 999-88-0101 in the header (or the reverse) is the same
    number (Phase K JK28, 2026-10-16). A value with any other character is compared as text.
    """
    if _mirror_key(pack_field, actual) == _mirror_key(pack_field, expected):
        return True
    digits = digits_only(actual)
    return bool(
        digits
        and digits == digits_only(expected)
        and _NUMBER_SHAPE_RE.fullmatch(actual)
        and _NUMBER_SHAPE_RE.fullmatch(expected)
    )


def _abbreviates(header: str, words: Sequence[tuple[str, bool]]) -> bool:
    """Whether ``header`` is ``words`` with some shortenable words cut to a leading part (an initial, with or without
    a period) or left out and every other word whole, in order, case-insensitively."""
    said = header.casefold().split()
    fits = [[False] * (len(words) + 1) for _ in range(len(said) + 1)]  # fits[i][j]: said[i:] abbreviates words[j:]
    fits[len(said)][len(words)] = True
    for i in range(len(said), -1, -1):
        for j in range(len(words) - 1, -1, -1):
            word, may = words[j]
            if may and fits[i][j + 1]:
                fits[i][j] = True  # the word is left out
            elif i < len(said):
                lead = said[i][:-1] if may and said[i].endswith(".") else said[i]
                kept = (bool(lead) and word.startswith(lead)) if may else said[i] == word
                fits[i][j] = kept and fits[i + 1][j + 1]
    return fits[0][0]


def _mirror_written(pack_field: PackField, value: str) -> str:
    """The text the filler writes for a built mirror value: an ``ssn_digits_only`` line drops dashes and spaces, and
    an ``ssn_dash_cells`` line writes 9 digits as 'ddd-dd-dddd' (Phase K JK28, 2026-10-23)."""
    if pack_field.format == SSN_DIGITS_ONLY:
        return value.replace("-", "").replace(" ", "")
    if pack_field.format == SSN_DASH_CELLS:
        digits = value.replace("-", "").replace(" ", "")
        if len(digits) == 9 and digits.isdigit():
            return ssn_dash_cells_text(digits)
        return digits
    return value


def _mirror_box_refusal(pack_field: PackField, value: str) -> str | None:
    """Why the filler would refuse ``value`` in this mirror's box for its FORM, or None when the box takes it.

    The filler's documented rules, reimplemented like the normalizers above: the P-026 'NRA' refusal on a comb or
    ``ssn_digits_only`` line, then a comb box's MaxLen (after ``ssn_digits_only`` strips dashes and spaces) and its
    digits only. fill_form leaves a mirror blank, with a warning, when its built value breaks one of them. Whether a
    plain box has ROOM for a value (its maxlen and its width) is :func:`_mirror_room`'s question.
    """
    if (pack_field.comb or pack_field.format in SSN_FORMATS) and value.strip().upper() == "NRA":
        return "'NRA' never goes in an identifying-number or comb box, P-026"
    if pack_field.format == SSN_DASH_CELLS:
        digits = value.replace("-", "").replace(" ", "")
        if not pack_field.comb or pack_field.maxlen != SSN_DASH_CELLS_MAXLEN:
            return f"format '{SSN_DASH_CELLS}' needs an {SSN_DASH_CELLS_MAXLEN}-cell comb line (fix the pack)"
        if digits and (len(digits) != 9 or not digits.isdigit()):
            return "the box takes a 9-digit SSN or ITIN in its 3-2-4 cells"
    if not pack_field.comb:
        return None
    text = _mirror_written(pack_field, value)
    if pack_field.maxlen is not None and len(text) > pack_field.maxlen:
        return f"it is {len(text)} characters and the box takes at most {pack_field.maxlen}"
    if text and not text.isdigit() and not (pack_field.format == SSN_DASH_CELLS and SSN_DASH_CELLS_RE.fullmatch(text)):
        return "a comb box takes digits only"
    return None


def _mirror_room(pack_field: PackField, text: str, boxes: Sequence[WidgetBox]) -> Fit:
    """Whether ``text``, as written, fits the mirror's box: the measure fill_form uses (``taxfill_core.textfit``),
    with the line's maxlen as its character budget. A comb box's width is not measured: its maxlen and digits are
    refusals (:func:`_mirror_box_refusal`)."""
    return box_fit(text, boxes, maxlen=pack_field.maxlen, comb=pack_field.comb)


def _and(names: Sequence[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _abbreviation_rule(sources: Sequence[str], shortenable: Sequence[str]) -> str:
    """The pack's abbreviation rule for one mirror, in words: what may shorten and what stays whole."""
    whole = [line for line in sources if line not in shortenable]
    return f"{_and(list(shortenable))} shortened to an initial or left out, {_and(whole)} whole"


def _mirror_remedy(
    mirror: str, full: str, expected: str | None, too_wide: str, refusal: str | None, rule: str, *, blank: bool,
    explain: bool = True,
) -> str:
    """What a FAILing mirror check tells the agent to write.

    ``expected`` is the value fill_form writes (the first rung of ``mirror_ladder`` its box holds; None when none
    does), ``too_wide`` the full value's measurement, ``refusal`` why the box refuses the full value for its form, and
    ``rule`` the pack's abbreviation rule in words. ``explain`` False drops the full value's measurement from an
    abbreviation's reason, for a detail that has just given the header's own.
    """
    if refusal is not None:
        # fill_form refuses the built value and leaves the mirror blank (its warning says so): pointing the agent back
        # at it, or at passing exactly that value, would loop (Phase K JK28, 2026-10-16).
        return (
            f"the box refuses that value ({refusal}), so fill_form cannot build it and leaves it blank — pass "
            f"'{mirror}' yourself with a value the box takes that still repeats it (on a comb or SSN box, the same "
            f"digits); if none exists, the pack's maxlen, format or template does not fit this value: report it, then "
            f"re-verify"
        )
    if expected is None:
        return (
            f"no value the pack allows fits its box, so refill with fill_form, leaving '{mirror}' out (it leaves a "
            f"header its box cannot hold blank), and hand-write it in the box after printing"
        )
    why = "" if expected == full else (
        (f"{full!r} does not fit its box ({too_wide}), so " if explain else "")
        + f"write {expected!r}, the abbreviation the pack's mirror_abbreviations allow ({rule}) that fits: "
    )
    if blank:
        return (
            f"{why}refill with fill_form: it fills the mirrors you leave out (or pass '{mirror}': {expected!r}), then "
            f"re-verify"
        )
    return (
        f"{why}refill with fill_form, leaving '{mirror}' out (fill_form fills the mirrors you leave out) or passing "
        f"exactly {expected!r}, then re-verify"
    )


def _mirror_check(
    pack: FormPack, mirror: str, fields: Mapping[str, str], boxes: Sequence[WidgetBox], where: str
) -> tuple[Status, str, str]:
    """``(status, detail, on-disk value)`` of one mirror (:func:`mirror_checks`)."""
    by_line = {pf.line: pf for pf in pack.fields}
    template = pack.mirrors[mirror]
    sources = mirror_sources(template)
    on_disk = {line: _lookup_raw(pack, by_line[line], fields) or "" for line in sources}
    pack_field = by_line[mirror]
    raw = _lookup_raw(pack, pack_field, fields) or ""
    actual = normalize_text(raw)
    name = f"page-header mirror '{mirror}'{where}"
    shortenable = pack.mirror_abbreviations.get(mirror, [])
    digit_lines = mirror_digit_lines(pack.fields)  # Phase K JK28 (2026-10-23): SSN-format slices read digits
    ladder = mirror_ladder(template, on_disk, shortenable, digit_lines=digit_lines)
    if not ladder:
        held = (f"; the box holds {actual!r}, which no line of this form backs — confirm it at review" if actual
                else "")
        return SKIPPED, (
            f"{name} not checked: every line its template {template!r} reads ({', '.join(sources)}) is blank on disk, "
            f"so there is nothing to mirror{held}"
        ), actual
    full = ladder[0]
    built = f"its template {template!r} builds {full!r} from this form's own lines"
    rule = _abbreviation_rule(sources, shortenable) if shortenable else ""
    refusal = _mirror_box_refusal(pack_field, full)
    rooms = [_mirror_room(pack_field, _mirror_written(pack_field, rung), boxes) for rung in ladder]
    expected = next((rung for rung, room in zip(ladder, rooms) if room.fits is not False), None)

    def remedy(*, blank: bool, explain: bool = True) -> str:
        return _mirror_remedy(mirror, full, expected, rooms[0].detail, refusal, rule, blank=blank, explain=explain)

    if not actual:
        if refusal is None and expected is None:
            shortest = (
                f", nor the shortest abbreviation the pack's mirror_abbreviations allow, {ladder[-1]!r} "
                f"({rooms[-1].detail})" if len(ladder) > 1 else ""
            )
            return SKIPPED, (
                f"{name} is blank: its box cannot hold {full!r} ({rooms[0].detail}){shortest}, so fill_form leaves it "
                f"blank — hand-write it in the box after printing (this check cannot read handwriting)"
            ), actual
        must = full if refusal is not None or expected is None else expected
        return FAIL, f"{name} is BLANK but must repeat {must!r} ({built}) — {remedy(blank=True)}", actual
    room = _mirror_room(pack_field, raw.rstrip(), boxes)  # the header as drawn, its own width
    if _mirror_same(pack_field, actual, full):
        if room.fits is False:
            return FAIL, (
                f"{name} holds {actual!r}, which its box cuts off ({room.detail}) — "
                f"{remedy(blank=False, explain=False)}"
            ), actual
        measured = "" if pack_field.comb else (
            f" ({room.detail})" if room.fits else f" (its width was not measured: {room.detail})"
        )
        return PASS, f"{name} repeats {full!r}, as its template {template!r} builds it{measured}", actual
    words = [(word.casefold(), short) for word, short in mirror_words(template, on_disk, shortenable,
                                                                         digit_lines=digit_lines)]
    if shortenable and _abbreviates(actual, words):
        said = (
            f"{name} holds {actual!r}, an abbreviation of {full!r} (its template {template!r}) that the pack's "
            f"mirror_abbreviations allow ({rule})"
        )
        if rooms[0].fits:
            return FAIL, (
                f"{said}, but {full!r} fits its box ({rooms[0].detail}), so the header must repeat it whole — refill "
                f"with fill_form, leaving '{mirror}' out or passing exactly {full!r}, then re-verify"
            ), actual
        if rooms[0].fits is None:
            return SKIPPED, (
                f"{said}; whether {full!r} fits its box was not measured ({rooms[0].detail}), so this check "
                f"cannot tell whether the abbreviation was needed — verify the filled PDF itself (its path, not a "
                f"field dump)"
            ), actual
        if room.fits is False:
            return FAIL, (
                f"{said}, which its box still cuts off ({room.detail}) — {remedy(blank=False, explain=False)}"
            ), actual
        return PASS, (
            f"{name} abbreviates {full!r} (its template {template!r}) as {actual!r}, which the pack's "
            f"mirror_abbreviations allow ({rule}): {full!r} does not fit its box ({rooms[0].detail})"
            + (f", and {actual!r} fits ({room.detail})" if room.fits else "")
        ), actual
    return FAIL, (
        f"{name} holds {actual!r} but {built}, and the header must repeat them — {remedy(blank=False)}"
    ), actual


def mirror_checks(
    pack: FormPack,
    fields: Mapping[str, str],
    *,
    form_key: str | None = None,
    widgets: Sequence[TextWidget | Mapping] | None = None,
) -> list[IdentityCheck]:
    """One identity check per page-header mirror the pack declares (``pack.mirrors``, Phase K JK28).

    The value a header must hold is computed as fill_form computes it, from this form's own lines AS READ FROM DISK:
    the first value of ``mirror_ladder`` (the template's full value, then the abbreviations the pack's
    ``mirror_abbreviations`` allow) that its box holds, measured with ``taxfill_core.textfit`` against ``widgets``
    (the widgets read off the PDF, each mirror against its own field's). Values compare whitespace-collapsed and
    case-insensitively, by their digits on a comb or ``ssn_digits_only`` line or when both are written with digits,
    dashes and spaces alone.

    * PASS: the header repeats the full value and fits its box; or it abbreviates it as ``mirror_abbreviations``
      allow, the full value does NOT fit and the abbreviation does.
    * FAIL, which flips ``ok``: the header is cut off; it abbreviates a full value that fits; it is blank while a
      value that fits exists; or it holds anything else. The detail names the value to write (or, when the box
      refuses the value for its form, what to pass instead).
    * SKIPPED: the template renders empty (nothing to mirror); the header is blank because no value the pack allows
      fits its box (fill_form leaves it so, and the filer hand-writes it after printing); or it abbreviates a value
      whose box could not be measured, e.g. a field dump with no ``widgets``, so whether it had to is unknown.

    With no widget of the mirror's field to measure, a header that repeats the full value passes and says so.
    ``form_key`` labels the checks of one :func:`verify_filing` item; :func:`verify_form` leaves it out.
    """
    if not pack.mirrors:
        return []
    by_line = {pf.line: pf for pf in pack.fields}
    key = form_key or pack.form
    prefix, where = (f"{form_key}: ", f" on {form_key}") if form_key else ("", "")
    boxes: dict[str, list[WidgetBox]] = {}
    for widget in _coerce_widgets(widgets or []):
        boxes.setdefault(widget.name, []).append(
            widget_box(
                widget.rect_width, widget.da, courier=widget.monospace, multiline=widget.multiline, inset=widget.inset,
                quadding=widget.quadding, bold=widget.bold, widths=widget.font_widths,
            )
        )
    checks: list[IdentityCheck] = []
    for mirror in mirror_order(pack.mirrors):
        pack_field = by_line[mirror]
        own = boxes.get(qualified_field_name(pack, pack_field)) or boxes.get(pack_field.field) or []
        status, detail, actual = _mirror_check(pack, mirror, fields, own, where)
        checks.append(IdentityCheck(
            field=f"{prefix}{_MIRROR_CHECK_LABEL}{mirror}", status=status, values={key: actual}, detail=detail,
        ))
    return checks


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------


def _all_pass(*sections: Sequence) -> bool:
    """True when no check failed (SKIPPED checks are visible but non-fatal)."""
    return all(check.status != FAIL for section in sections for check in section)


def _aggregate_blanks(*sections: Sequence) -> list[str]:
    seen: dict[str, None] = {}
    for section in sections:
        for check in section:
            for blank in check.blank_as_zero:
                seen.setdefault(blank, None)
    return list(seen)


def widget_flag_problems(pdf_path: str | Path, written_names: Iterable[str]) -> tuple[list[str], int]:
    """P-027 on a FILLED PDF: (problems, widgets checked).

    A problem is a written widget still Hidden or NoView, or without the Print flag (its value is in the
    file but on no screen or paper), or a page-covering viewer guard (filler.is_viewer_guard) that is still
    viewable or printable, which would cover the return in any viewer that does not run the form's script.
    """
    from pypdf import PdfReader  # noqa: PLC0415

    from taxfill_core.filler import F_HIDDEN, F_NOVIEW, F_PRINT, is_viewer_guard, visible_box  # noqa: PLC0415

    wanted = set(written_names)
    problems: list[str] = []
    checked = 0
    reader = PdfReader(str(user_path(pdf_path)))
    for index, page in enumerate(reader.pages, 1):
        page_box = visible_box(page)
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if annot.get("/Subtype") != "/Widget":
                continue
            flags = int(annot.get("/F", 0))
            name = _widget_qualified_name(annot)
            if name in wanted:
                checked += 1
                faults = [label for bit, label in ((F_HIDDEN, "Hidden"), (F_NOVIEW, "NoView")) if flags & bit]
                if not flags & F_PRINT:
                    faults.append("no Print flag")
                if faults:
                    problems.append(f"'{name}' on page {index} holds a value but is {', '.join(faults)}")
            elif is_viewer_guard(annot, page_box) and (not flags & F_HIDDEN or flags & F_PRINT):
                problems.append(f"viewer guard '{name}' covers page {index} and is still viewable or printable")
    return problems, checked


def _pitfall_p027(problems: Sequence[str], checked: int) -> PitfallCheck:
    if problems:
        return PitfallCheck(
            id="P-027",
            status=FAIL,
            detail=(
                f"{len(problems)} widget flag problem(s): " + "; ".join(problems[:6])
                + ("; ..." if len(problems) > 6 else "")
                + " — the value would not show or print in a viewer that does not run the form's JavaScript; "
                "refill with fill_form (its flag pass clears Hidden/NoView on written widgets and hides the "
                "page-covering guards) and re-verify"
            ),
        )
    return PitfallCheck(
        id="P-027", status=PASS,
        detail=f"widget flags: {checked} written widget(s) viewable and printable; no page-covering viewer guard left visible",
    )


def _pitfall_p001(clipping: Sequence[ClippingCheck]) -> PitfallCheck:
    failures = sum(1 for check in clipping if check.status == FAIL)
    if failures:
        return PitfallCheck(
            id="P-001",
            status=FAIL,
            detail=(
                f"clipping scan: {failures} of {len(clipping)} filled text field(s) would "
                f"clip — see the clipping section; shorten the value(s) (comb fields take "
                f"digits only), refill, and re-verify"
            ),
        )
    detail = (
        f"clipping scan clean: {len(clipping)} filled text field(s) checked "
        f"(MaxLen + Helvetica width heuristic; auto-size is safe)"
        if clipping
        else "clipping scan: no filled text fields to check"
    )
    return PitfallCheck(id="P-001", status=PASS, detail=detail)


def _pitfall_p002(identity: Sequence[IdentityCheck]) -> PitfallCheck:
    address_checks = [
        check for check in identity
        if "address" in check.field.casefold() and _MIRROR_CHECK_LABEL not in check.field  # JK28: not a mirror
    ]
    if not address_checks:
        return PitfallCheck(
            id="P-002",
            status=PASS,
            detail=(
                "no address identity field declared — add 'mailing_address' to "
                "identity_fields in the packs to enable the current-address cross-check"
            ),
        )
    failures = [check for check in address_checks if check.status == FAIL]
    if failures:
        return PitfallCheck(
            id="P-002",
            status=FAIL,
            detail=(
                "the return address is inconsistent across the filing or differs from the "
                "user-confirmed current address — see the identity section; refill with the "
                "user's CURRENT mailing address (where they receive mail TODAY, not a "
                "historical address)"
            ),
        )
    confirmed = any("user-confirmed" in check.field for check in address_checks)
    addresses = [value for check in address_checks for value in check.values.values()]
    used = addresses[0] if addresses else ""
    if confirmed:
        return PitfallCheck(
            id="P-002",
            status=PASS,
            detail=(
                f"address used across the filing: {used!r} — matches the user-confirmed "
                f"current mailing address"
            ),
        )
    return PitfallCheck(
        id="P-002",
        status=PASS,
        detail=(
            f"address used across the filing: {used!r} — confirm this is where the user "
            f"receives mail TODAY (the IRS sends bills and notices here); pass "
            f"confirmed_current_address to verify_filing to make this check exact"
        ),
    )


def _pitfall_p003(checkboxes: Sequence[CheckboxCheck]) -> PitfallCheck:
    failures = sum(1 for check in checkboxes if check.status == FAIL)
    if failures:
        return PitfallCheck(
            id="P-003",
            status=FAIL,
            detail=(
                f"required-checkbox audit: {failures} of {len(checkboxes)} required "
                f"checkbox(es)/group(s) unanswered — see the checkboxes section; answer "
                f"each named group via fill_form and re-verify"
            ),
        )
    skipped = sum(1 for check in checkboxes if check.status == SKIPPED)
    detail = (
        f"required-checkbox audit clean: {len(checkboxes) - skipped} required checkbox(es)/group(s) answered"
        + (f", {skipped} SKIPPED (see the checkboxes section)" if skipped else "")
        if checkboxes
        else "required-checkbox audit: no required checkboxes declared in this pack"
    )
    return PitfallCheck(id="P-003", status=PASS, detail=detail)


# ── JX1 (P-042): Form 1040-X against the return it amends ─────────────────────────────────────────────────────────────

_F1040X_CODE = "1040X"
_SCHEDULE_3_CODE = "SCHEDULE3FORM1040"  # "Schedule 3 (Form 1040)", normalized as _return_keys does
# 1040-X money lines that must stay blank beside a Form 1040-NR on paper (lines 1-23, Part I's 25 and 27, every column).
_F1040X_NR_BLANK = re.compile(r"^(?:[1-9]|1[0-9]|2[0-3]|2[57])(?:[ab])?(?:\.(?:original|net_change))?$")
# Instructions for Form 1040-X (Rev. December 2025), Resident and nonresident aliens, p. 2, verbatim (bullets joined).
_F1040X_NR_PROCEDURE = (
    "\"If you are filing Form 1040-X on paper to amend Form 1040-NR, or to file the correct return, do the following. "
    "Enter your name, current address, and social security number (SSN) or individual taxpayer identification number "
    "(ITIN) on the front of Form 1040-X. Don't enter any other information on page 1. Also don't complete Part I on "
    "page 2 of Form 1040-X.\""
)


# The three-column lines of the Rev. December 2025 face (line 9 is reserved), in printed order.
_F1040X_COLUMN_LINES = ("1", "2", "3", "4a", "4b", "5", "6", "7", "8", "10", "11", "12", "13", "14", "15")
_F1040X_COLUMNS = ("", ".original", ".net_change")
# Instructions for Form 1040-X (Rev. December 2025), p. 7, the chart under Columns A Through C ("IF you are changing
# only... THEN complete Form 1040-X..."): the rows whose first line is not line 1, by that first line, each with the
# 1040-X lines its change is entered on (the face's captions: 4a "Qualified business income deduction", 4b
# "Deductions for tips, overtime, car loan interest, and seniors from Schedule 1-A", 6 "Tax", 7 "Nonrefundable
# credits", 10 "Other taxes", 12-15 the payments and refundable credits). For the rows starting at 5, 6 and 11 the
# first line itself (taxable income, tax, total tax) is not one of them: those rows leave it as filed.
_F1040X_CHART: dict[str, tuple[str, tuple[str, ...]]] = {
    "4a": ("qualified business income deduction / deductions for tips, overtime, car loan interest, or seniors from "
           "Schedule 1-A (Form 1040) -> lines 4a-23", ("4a", "4b")),
    "5": ("tax before credits -> lines 5-23", ("6",)),
    "6": ("nonrefundable credits / other taxes -> lines 6-23", ("7", "10")),
    "11": ("payments and refundable credits -> lines 11-23", ("12", "13", "14", "15")),
}
_F1040X_CHART_QUOTE = ("the chart in the Instructions for Form 1040-X (Rev. December 2025), Columns A Through C, p. 7 "
                       "(\"IF you are changing only... THEN complete Form 1040-X...\")")


class _F1040XChart(NamedTuple):
    """How a 1040-X reads against the i1040x p. 7 chart (TX1040X-3): see :func:`_f1040x_chart`."""

    blank: frozenset[str] = frozenset()   # every column key of the lines above the row's first line (chart-blank)
    start: str | None = None              # the chart row's first line, when the 1040-X is read by a chart row
    first: str | None = None              # the first three-column line with any column entered
    reaches_above: bool = False           # lines above `first` blank, yet no chart row explains line `first`
    why: str | None = None                # set when the row at 4a fits line `first` but not line 5 (round 3)


def _f1040x_net_change(values: Mapping[str, float | int | Decimal], line: str) -> tuple[int, int, int] | None:
    """(A, B, C) of a three-column line, blank as 0, when it shows a net change (B not 0, or C not A); else None."""
    a, b, c = (irs_round(amount) if (amount := _amount(values, f"{line}{column}")) is not None else 0
               for column in (".original", ".net_change", ""))
    return (a, b, c) if b != 0 or a != c else None


def _f1040x_chart(
    pack: FormPack, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal],
) -> _F1040XChart:
    """The 1040-X lines the i1040x p. 7 chart lets a filer leave blank (TX1040X-3).

    ``first`` is the first three-column line with any column entered (on disk or supplied); every line above it is
    blank in all three columns. A chart row starting at S (4a, 5, 6 or 11) at or above ``first`` fits when line
    ``first`` shows no net change (lines S to ``first`` then read as $0, as calc op form_1040x leaves a $0 line blank,
    and are checked as usual), or when ``first`` is a line the row's change is entered on. The last row that fits is
    used: the lines above its S are chart-blank. When no row fits (line ``first`` changes, yet the rows at or above it
    leave it as filed, e.g. line 11 under "payments and refundable credits -> lines 11-23"), ``reaches_above`` is set:
    the change reaches the blank lines above, which :func:`_f1040x_chart_checks` FAILs. A 1040-X whose first line
    entered is 1, 2 or 3, or with no amount at all, is checked as usual. Only the Rev. December 2025 face (the
    2023-2025 packs) is read so."""
    from taxfill_core.form_1040x import YEARS  # noqa: PLC0415

    if _form_code(pack) != _F1040X_CODE or pack.tax_year not in YEARS:
        return _F1040XChart()
    by_line = {f.line: f for f in pack.fields}

    def entered(key: str) -> bool:
        pack_field = by_line.get(key)
        raw = _lookup_raw(pack, pack_field, fields) if pack_field is not None else None
        return bool((raw or "").strip()) or values.get(key) is not None

    first = next((line for line in _F1040X_COLUMN_LINES
                  if any(entered(f"{line}{column}") for column in _F1040X_COLUMNS)), None)
    if first is None:
        return _F1040XChart()
    at = _F1040X_COLUMN_LINES.index(first)
    starts = [start for start in _F1040X_CHART if _F1040X_COLUMN_LINES.index(start) <= at]
    if not starts:
        return _F1040XChart(first=first)
    changes = _f1040x_net_change(values, first) is not None
    for start in reversed(starts):
        if not changes or first in _F1040X_CHART[start][1]:
            if start == "4a" and (why := _f1040x_row_4a_line_5(values)) is not None:
                return _F1040XChart(first=first, reaches_above=True, why=why)
            above = _F1040X_COLUMN_LINES[:_F1040X_COLUMN_LINES.index(start)]
            return _F1040XChart(frozenset(f"{n}{column}" for n in above for column in _F1040X_COLUMNS), start, first)
    return _F1040XChart(first=first, reaches_above=True)


def _f1040x_row_4a_line_5(values: Mapping[str, float | int | Decimal]) -> str | None:
    """Why line 5 rules out the chart row "qualified business income deduction / ... Schedule 1-A -> lines 4a-23",
    or None when it fits (round 3 of the TX1040X-3 review).

    Under that row lines 1-3 are as filed, so line 5 (face: "Subtract the total of lines 4a and 4b from line 3") can
    change only by lines 4a and 4b: column C line 5 is max(0, X - (4aC - 4aA) - (4bC - 4bA)), where X = 3A - 4aA - 4bA
    is column A line 5 (exactly X when X is positive, or the actual negative taxable income under the Line 5 rule,
    i1040x p. 8). Column A line 5 of $0 may hide a negative X (the Line 5 rule covers only changes on lines 1, 2 and
    4b), so nothing is concluded then. An income change kept as lines 4a-23 (or 4b-23) with lines 1-3 blank shows here:
    its line 5 moves by more than lines 4a and 4b explain."""
    def whole(line: str) -> int:
        amount = _amount(values, line)
        return irs_round(amount) if amount is not None else 0

    a5 = whole("5.original")
    if a5 == 0:
        return None
    moved = sum(whole(n) - whole(f"{n}.original") for n in ("4a", "4b"))
    want, got = max(0, a5 - moved), whole("5")
    if got == want:
        return None
    return (f"the chart row that starts at line 4a, \"{_F1040X_CHART['4a'][0]}\", leaves lines 1-3 as filed, so line 5 "
            f"may change only by lines 4a and 4b: column A {a5:,} less their change of {moved:,} gives column C "
            f"{want:,}, not {got:,}")


def _f1040x_chart_note(chart: _F1040XChart) -> str:
    """The SKIP note for a 1040-X read by a chart row (``chart.start`` set)."""
    start, first = chart.start or "", chart.first or ""
    lines = sorted({b.split(".")[0] for b in chart.blank}, key=_f1040x_line_order)
    between = _F1040X_COLUMN_LINES[_F1040X_COLUMN_LINES.index(start):_F1040X_COLUMN_LINES.index(first)]
    return (f"lines {', '.join(lines)} are blank in columns A, B and C and line {first} is the first line filled"
            + (f" (line{'s' if len(between) > 1 else ''} {', '.join(between)} read as $0)" if between else "")
            + f" — {_F1040X_CHART_QUOTE} lets a 1040-X that changes only \"{_F1040X_CHART[start][0]}\" leave "
            f"the lines above line {start} blank. Right only when nothing on those lines changes; otherwise "
            f"fill them in all three columns (calc op form_1040x fills every line) and re-verify")


_STATEMENT_TOTALS = frozenset({"33", "34", "35a", "37"})


def _dual_status_statement_skips(
    pack: FormPack, fields: Mapping[str, str], checks: Sequence[RelationCheck],
) -> list[RelationCheck]:
    """On a form labelled "Dual Status Stmt", a FAIL of a payment-total relation (lines 33, 34, 35a, 37) is SKIPPED:
    the statement shows its period's withholding on line 25d, and the RETURN totals it ("Enter amounts from the
    attached statement ... in the space to the right of line 25d ... and identify and include them in the amount on
    line 25d", Instructions for Form 1040-NR (2025), Tax withheld). The statement's own refund line stays blank."""
    box, text = _other_entry(pack, fields)
    if not box or not any(m in text for m in _DUAL_STMT):
        return list(checks)
    return [
        check.model_copy(update={"status": SKIPPED, "detail": (
            f"relation '{check.relation}' not checked on a dual-status STATEMENT: the return totals the payments "
            f"(Instructions for Form 1040-NR (2025): the statement's withholding is entered to the right of the "
            f"return's line 25d and included in it)")})
        if check.status == FAIL and check.relation.split("==")[0].strip() in _STATEMENT_TOTALS else check
        for check in checks
    ]


def _f1040x_chart_skips(
    pack: FormPack, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal],
    checks: Sequence[RelationCheck],
) -> list[RelationCheck]:
    """A relation FAIL that reads a line the i1040x p. 7 chart leaves blank is SKIPPED, with the chart (TX1040X-3)."""
    chart = _f1040x_chart(pack, fields, values)
    if chart.start is None:
        return list(checks)
    return [
        check.model_copy(update={"status": SKIPPED, "detail": (
            f"relation '{check.relation}' not checked: it reads "
            f"{', '.join(sorted(set(check.blank_as_zero) & chart.blank))}, and {_f1040x_chart_note(chart)}")})
        if check.status == FAIL and chart.blank & set(check.blank_as_zero) else check
        for check in checks
    ]


def _f1040x_chart_checks(
    key: str, pack: FormPack, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal],
) -> list[CrossFormCheck]:
    """A 1040-X whose lines above its first entered line are blank while that line changes in a way no chart row
    explains FAILs (TX1040X-3): the change reaches above the chart row, so the blank lines changed too."""
    chart = _f1040x_chart(pack, fields, values)
    if not chart.reaches_above or chart.first is None:
        return []
    first = chart.first
    if chart.why is not None:
        return [CrossFormCheck(
            form_key=key, relation=f"{key}: lines above line 4a (i1040x p. 7 chart)", status=FAIL,
            detail=(f"{key}: lines {', '.join(_F1040X_COLUMN_LINES[:_F1040X_COLUMN_LINES.index(first)])} are blank in "
                    f"columns A, B and C, and {chart.why}: the change reaches above the chart row, so lines 1-3 "
                    f"changed too. Complete them in all three columns (lines 1-23 for a change in income, adjustments "
                    f"or deductions; calc op form_1040x fills every line) and re-verify"),
        )]
    at = _F1040X_COLUMN_LINES.index(first)
    above = _F1040X_COLUMN_LINES[:at]
    start = max((s for s in _F1040X_CHART if _F1040X_COLUMN_LINES.index(s) <= at), key=_F1040X_COLUMN_LINES.index)
    row, entered_on = _F1040X_CHART[start]
    a, b, c = _f1040x_net_change(values, first) or (0, 0, 0)
    why = (f"the chart row that starts there, \"{row}\", leaves line {first} as filed (its change is entered on line"
           f"{'s' if len(entered_on) > 1 else ''} {', '.join(entered_on)})" if start == first else
           f"the chart row nearest above, \"{row}\", changes line{'s' if len(entered_on) > 1 else ''} "
           f"{', '.join(entered_on)}, not line {first}, and line{'s' if at - _F1040X_COLUMN_LINES.index(start) > 1 else ''} "
           f"{', '.join(_F1040X_COLUMN_LINES[_F1040X_COLUMN_LINES.index(start):at])} from its first line down "
           f"{'are' if at - _F1040X_COLUMN_LINES.index(start) > 1 else 'is'} blank too")
    return [CrossFormCheck(
        form_key=key, relation=f"{key}: lines above line {first} (i1040x p. 7 chart)",
        status=FAIL,
        detail=(f"{key}: lines {', '.join(above)} are blank in columns A, B and C, yet line {first}, the first line "
                f"filled, changes (column A {a}, column B {b}, column C {c}). {_F1040X_CHART_QUOTE[0].upper()}"
                f"{_F1040X_CHART_QUOTE[1:]} lets the lines above a row's first line stay blank only for that row's "
                f"change, and {why}: the change reaches above the chart row, so the lines above changed too. "
                f"Complete them in all three columns (lines 1-23 for a change in filing status, income, adjustments "
                f"or deductions; calc op form_1040x fills every line) and re-verify"),
    )]


def _f1040x_line_5_checks(
    key: str, pack: FormPack, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal],
) -> list[CrossFormCheck]:
    """Column A line 5 against column A's lines 3, 4a and 4b (TX1040X-4), an engine check: the pack relations cannot
    say it, since the line 5 rule picks between two values.

    The face: "Taxable income. Subtract the total of lines 4a and 4b from line 3", so column A line 5 is max(0, 3A -
    4aA - 4bA); and "If the taxable income on the return you are amending is $0 and you have made changes on Form
    1040-X, line 1, 2, or 4b, enter on line 5, column A, the actual taxable income instead of $0" (Instructions for
    Form 1040-X (Rev. December 2025), Line 5, p. 8), so it is exactly 3A - 4aA - 4bA when that is below zero and line
    1, 2 or 4b changes (column B not 0, or C not A). Nothing is reported for a 1040-X with no amount; it is SKIPPED
    when the chart (p. 7) leaves line 3 blank."""
    from taxfill_core.form_1040x import YEARS  # noqa: PLC0415

    if _form_code(pack) != _F1040X_CODE or pack.tax_year not in YEARS:
        return []
    if not any(_amount(values, f"{n}{column}") is not None for n in _F1040X_COLUMN_LINES for column in _F1040X_COLUMNS):
        return []
    relation = f"{key}.5.original == 3.original - 4a.original - 4b.original (Line 5)"
    chart = _f1040x_chart(pack, fields, values)
    if chart.start is not None and "3.original" in chart.blank:
        return [CrossFormCheck(form_key=key, relation=relation, status=SKIPPED,
                               detail=f"{key}: column A line 5 not checked against lines 3, 4a and 4b: "
                                      f"{_f1040x_chart_note(chart)}")]

    def whole(line: str) -> int:
        amount = _amount(values, line)
        return irs_round(amount) if amount is not None else 0

    actual = whole("3.original") - whole("4a.original") - whole("4b.original")
    changed = [n for n in ("1", "2", "4b") if whole(f"{n}.net_change") or whole(n) != whole(f"{n}.original")]
    want = actual if actual < 0 and changed else max(0, actual)
    lhs_raw = _amount(values, "5.original")
    lhs = irs_round(lhs_raw) if lhs_raw is not None else 0
    rule = (f"the actual taxable income (line 3 - line 4a - line 4b = {actual}), since it is below zero and line "
            f"{', '.join(changed)} changes" if want < 0 else
            f"max(0, line 3 - line 4a - line 4b) = max(0, {actual})")
    ok = lhs == want
    return [CrossFormCheck(
        form_key=key, relation=relation, status=PASS if ok else FAIL, lhs=lhs, rhs=want,
        blank_as_zero=[f"{key}.5.original"] if lhs_raw is None else [],
        detail=(f"{key}: column A line 5 {lhs} == {rule}" if ok else
                f"{key}: column A line 5 is {lhs}, but column A's own lines give {want}: {rule} (\"Taxable income. "
                f"Subtract the total of lines 4a and 4b from line 3\", the face; \"If the taxable income on the "
                f"return you are amending is $0 and you have made changes on Form 1040-X, line 1, 2, or 4b, enter on "
                f"line 5, column A, the actual taxable income instead of $0\", Instructions for Form 1040-X, Line 5, "
                f"p. 8); refill column A and B of line 5 (calc op form_1040x) and re-verify"),
    )]


def _f1040x_line_order(line: str) -> tuple[int, str]:
    """'4a.original' -> (4, 'a.original'): printed order."""
    digits = re.match(r"\d*", line).group(0)
    return (int(digits) if digits else 0, line[len(digits):])


def _f1040x_text(pack: FormPack, fields: Mapping[str, str], line: str) -> str:
    pack_field = next((f for f in pack.fields if f.line == line), None)
    if pack_field is None:
        return ""
    return (_lookup_raw(pack, pack_field, fields) or "").strip()


def _f1040x_header_checks(
    key: str, pack: FormPack, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal], *,
    blank_year_fails: bool,
) -> list[CrossFormCheck]:
    """The 1040-X header year is the pack's year; a line 23 amount names the year it is applied to.

    A blank header FAILs only with ``blank_year_fails`` (verify_filing) and no fiscal year entered; verify_form checks
    a year that is entered."""
    if _form_code(pack) != _F1040X_CODE:
        return []
    year = pack.tax_year
    checks: list[CrossFormCheck] = []
    entered = _f1040x_text(pack, fields, "amended_year")
    relation = f"{key}.amended_year == {year}"
    if entered:
        ok = entered == str(year)
        checks.append(CrossFormCheck(
            form_key=key, relation=relation, status=PASS if ok else FAIL,
            detail=(f"{key}: \"This return is for calendar year\" {entered}" + (
                f" — the {year} Form 1040-X pack figures TY{year}" if ok else
                f", but this is the TY{year} pack: a 1040-X amends one year (\"File a separate Form 1040-X for each "
                f"year you are amending\", Instructions for Form 1040-X, p. 2); refill the year or use that year's "
                f"pack and re-verify")),
        ))
    elif blank_year_fails and not _f1040x_text(pack, fields, "fiscal_year_ended"):
        checks.append(CrossFormCheck(
            form_key=key, relation=relation, status=FAIL,
            detail=(f"{key}: the 1040-X header \"This return is for calendar year (enter year)\" is blank — enter "
                    f"{year} (calc op form_1040x returns it as amended_year) and re-verify"),
        ))
    applied = _amount(values, "23")
    if applied is not None and irs_round(applied) > 0:
        target = _f1040x_text(pack, fields, "23.estimated_tax_year")
        ok = target.isdigit() and len(target) == 4 and int(target) > year
        checks.append(CrossFormCheck(
            form_key=key, relation=f"{key}.23.estimated_tax_year > {year}", status=PASS if ok else FAIL,
            lhs=irs_round(applied),
            detail=(f"{key}: line 23 applies {irs_round(applied)} to the {target} estimated tax" if ok else
                    f"{key}: line 23 applies {irs_round(applied)} to estimated tax but its year is "
                    f"{repr(target) if target else 'blank'} — \"Also enter that tax year in the space provided\" "
                    f"(Instructions for Form 1040-X, Line 23): a year after {year}; refill and re-verify"),
        ))
    return checks


def _f1040x_corrected_returns(x: FilingItem, items: Sequence[FilingItem]) -> list[FilingItem]:
    """The federal Form 1040 / 1040-NR items of a 1040-X's tax year: the corrected return it attaches is the one."""
    return [item for item in items if _form_code(item.pack) in (_F1040_CODE, _F1040NR_CODE)
            and item.pack.tax_year == x.pack.tax_year]


def _f1040x_filled(pack: FormPack, values: Mapping[str, float | int | Decimal]) -> dict[str, int]:
    """A 1040-X's nonzero money lines (whole dollars), any column."""
    money = {f.line: _amount(values, f.line) for f in pack.fields if f.type == "money"}
    return {line: irs_round(v) for line, v in money.items() if v is not None and irs_round(v) != 0}


def _paper_corrected_return(item: FilingItem, fields_by_key: Mapping[str, Mapping[str, str]] | None) -> bool:
    """The corrected return of the i1040x p. 2 paper procedure ("to amend Form 1040-NR, or to file the correct
    return"): a Form 1040-NR, or a Form 1040 whose 'Other' box is checked with "Amended" on its entry line — the
    marking Pub. 519 (2025) p. 51 gives the correct return of a 1040 <-> 1040-NR switch (a resident's ordinary
    1040-X attaches no whole return so marked)."""
    code = _form_code(item.pack)
    if code == _F1040NR_CODE:
        return True
    if code != _F1040_CODE or fields_by_key is None or item.form_key not in fields_by_key:
        return False
    box, text = _other_entry(item.pack, fields_by_key[item.form_key])
    return bool(box) and _AMENDED in text


def _f1040x_paper_nr(
    items: Sequence[FilingItem], values_by_key: Mapping[str, Mapping[str, float | int | Decimal]],
    fields_by_key: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, str]:
    """1040-X form_key -> the Form 1040-NR's, for each 1040-X filled per the i1040x p. 2 paper procedure (TX1040X-2):
    the one return of its year in the filing is a Form 1040-NR, and lines 1-23 and Part I's lines 25 and 27 carry no
    amount (the procedure's "Don't enter any other information on page 1. Also don't complete Part I")."""
    paper: dict[str, str] = {}
    for x in items:
        if _form_code(x.pack) != _F1040X_CODE:
            continue
        same_year = _f1040x_corrected_returns(x, items)
        if len(same_year) == 1 and _paper_corrected_return(same_year[0], fields_by_key) and not any(
                _F1040X_NR_BLANK.match(line) for line in _f1040x_filled(x.pack, values_by_key[x.form_key])):
            paper[x.form_key] = same_year[0].form_key
    return paper


def _f1040x_paper_checkboxes(
    pack: FormPack, fields: Mapping[str, str], checks: Sequence[CheckboxCheck], nr_key: str | None,
) -> list[CheckboxCheck]:
    """Beside a Form 1040-NR, a 1040-X filled per the paper procedure (``nr_key`` from :func:`_f1040x_paper_nr`)
    leaves page 1's required boxes unchecked: a required group on page 1 (its members' fields under the face's
    Page1[0]: the amended return filing status) that is unanswered is SKIPPED with the procedure and its caution
    (TX1040X-2). Two boxes checked still FAIL, and so does every group on any other 1040-X."""
    if nr_key is None:
        return list(checks)
    by_line = {f.line: f for f in pack.fields}
    on_page_1 = {f.line for f in pack.fields if f.field.startswith("Page1[")}
    out: list[CheckboxCheck] = []
    for check in checks:
        members = [by_line[m] for m in check.members if m in by_line]
        if (check.status == FAIL and members and {m.line for m in members} <= on_page_1
                and not any(_checkbox_member_selected(pack, m, fields) for m in members)):
            check = check.model_copy(update={"status": SKIPPED, "detail": (
                f"Form 1040-X: required checkbox group '{check.group}' on page 1 is unanswered, as the paper procedure "
                f"beside a Form 1040-NR ({nr_key}) leaves it: {_F1040X_NR_PROCEDURE} (Instructions for Form 1040-X (Rev. "
                f"December 2025), p. 2); p. 7 puts that procedure before \"Always complete the top of page 1 through "
                f"Amended return filing status\" (\"Unless other specific instructions or rules apply to your return, "
                f"such as those under Resident and nonresident aliens, earlier, applicable to paper filers, follow the "
                f"rules below\"). Caution: paper only — \"If you are electronically filing Form 1040-X to amend Form "
                f"1040-NR, you must complete the Form 1040-X in its entirety\" (p. 2), this box included")})
        out.append(check)
    return out


def _amended_return_checks(
    items: Sequence[FilingItem],
    fields_by_key: Mapping[str, Mapping[str, str]],
    values_by_key: Mapping[str, Mapping[str, float | int | Decimal]],
) -> list[CrossFormCheck]:
    """Each federal Form 1040-X against the corrected return it must attach (JX1, P-042), as cross_form checks.

    * The header year is the pack's year (blank FAILs unless a fiscal year is entered) and a line 23 amount names a
      later year (:func:`_f1040x_header_checks`). Beside a Form 1040-NR a blank header year is SKIPPED with the paper
      procedure's caution, since that procedure enters nothing else on page 1; an entered wrong year still FAILs
      (TX1040X-2). verify_filing likewise SKIPS the unanswered amended return filing status of a 1040-X filled per
      that procedure (:func:`_f1040x_paper_checkboxes`).
    * The return amended is the ONE federal Form 1040 or 1040-NR item of the same tax year: two FAIL as ambiguous;
      none is SKIPPED with a caution ("You must: Attach a completed Form 1040, 1040-SR, or 1040-NR, with your
      changes, for the return year entered below", the Rev. December 2025 face); only another year's return FAILs.
    * Beside a Form 1040-NR, a paper 1040-X carries no amounts on page 1 (the i1040x paper procedure): any nonzero
      amount on lines 1-23 or Part I's lines 25 and 27, in any column, FAILs.
    * Beside a Form 1040, column A line 5 is checked against column A's lines 3, 4a and 4b
      (:func:`_f1040x_line_5_checks`, TX1040X-4), and column C of lines 1, 2, 4a, 4b, 5, 6, 7, 8, 10, 11, 13 and 14
      equals the corrected return's line through the year's form_lines keys (calc op form_1040x's crosswalk), and the
      engine checks the two lines that add several: line 12 (withholding plus Schedule 3's excess social security)
      and line 15 (the refundable credits plus Schedule 3's premium tax credit, fuel tax credit and other payments
      total). Schedule 3 is the one sched_3 item of that year; without it its lines read blank, and lines 12 and 15
      are SKIPPED when the Form 1040's Schedule 3 line is nonzero. A 1040-X with no amount at all is SKIPPED (an
      information-only change). A line the i1040x p. 7 chart lets the filer leave blank (every column blank, above
      the first line of the chart row for the change, which may itself be $0 and blank) is SKIPPED with the chart;
      a first filled line whose change reaches above its chart row, with the lines above blank, FAILs
      (:func:`_f1040x_chart`, :func:`_f1040x_chart_checks`, TX1040X-3). A year whose Form 1040 lines are
      not recorded in form_lines (outside calc op form_1040x's TY2023-2025, e.g. a TY2026 rehearsal) is SKIPPED, not
      raised (TX1040X-7).
    """
    from taxfill_core.form_1040x import CROSSWALK, YEARS  # noqa: PLC0415

    checks: list[CrossFormCheck] = []
    returns = [item for item in items if _form_code(item.pack) in (_F1040_CODE, _F1040NR_CODE)]
    for x in (item for item in items if _form_code(item.pack) == _F1040X_CODE):
        key, year = x.form_key, x.pack.tax_year
        fields, values = fields_by_key[key], values_by_key[x.form_key]
        same_year = _f1040x_corrected_returns(x, items)
        beside_nr = len(same_year) == 1 and _paper_corrected_return(same_year[0], fields_by_key)
        checks.extend(_f1040x_header_checks(key, x.pack, fields, values, blank_year_fails=not beside_nr))
        if beside_nr and not _f1040x_text(x.pack, fields, "amended_year") \
                and not _f1040x_text(x.pack, fields, "fiscal_year_ended"):
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}.amended_year == {year}", status=SKIPPED,
                detail=(f"{key}: the 1040-X header year is blank, as the paper procedure beside a Form 1040-NR "
                        f"({same_year[0].form_key}) leaves it: {_F1040X_NR_PROCEDURE} (Instructions for Form 1040-X, "
                        f"p. 2); caution: the attached corrected return names the year, so attach it to the back of "
                        f"the 1040-X with \"Amended\" across its top. An e-filed 1040-X for a Form 1040-NR is "
                        f"completed in its entirety, the year included."),
            ))
        if not beside_nr:  # beside a Form 1040-NR any amount on page 1 FAILs below
            checks.extend(_f1040x_chart_checks(key, x.pack, fields, values)
                          + _f1040x_line_5_checks(key, x.pack, fields, values))
        if len(same_year) > 1:
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: one corrected return attached", status=FAIL,
                detail=(f"{key}: {', '.join(r.form_key for r in same_year)} are all TY{year} returns — the 1040-X "
                        f"attaches the ONE corrected return (\"Attach a completed Form 1040, 1040-SR, or 1040-NR, "
                        f"with your changes\"), so column C cannot be tied to either; keep the corrected return "
                        f"(not a copy of the original) and re-verify"),
            ))
            continue
        if not same_year:
            others = [r for r in returns if r.pack.tax_year != year]
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: one corrected return attached", status=FAIL if others else SKIPPED,
                detail=(f"{key}: the returns in this filing ({', '.join(f'{r.form_key} TY{r.pack.tax_year}' for r in others)}) "
                        f"are not TY{year}'s — the 1040-X attaches the corrected return of the year it amends; "
                        f"refill it on the {year} form and re-verify" if others else
                        f"{key}: column C not tied to a corrected return — none is part of this filing; caution: "
                        f"\"You must: Attach a completed Form 1040, 1040-SR, or 1040-NR, with your changes, for the "
                        f"return year entered below\" (Form 1040-X, Rev. December 2025): add it and re-verify"),
            ))
            continue
        (ret,) = same_year
        filled = _f1040x_filled(x.pack, values)
        if beside_nr:
            on_page = sorted((line for line in filled if _F1040X_NR_BLANK.match(line)), key=_f1040x_line_order)
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: no amounts beside a Form 1040-NR (paper)",
                status=FAIL if on_page else PASS,
                detail=(f"{key}: the corrected return {ret.form_key} is a Form 1040-NR, and on paper "
                        f"{_F1040X_NR_PROCEDURE} (Instructions for Form 1040-X, p. 2)" + (
                            f" — yet {', '.join(f'{line} {filled[line]}' for line in on_page[:6])}"
                            f"{', ...' if len(on_page) > 6 else ''} carry amounts; clear them (fill only the name, "
                            f"address and identifying number, and Part II) and re-verify. (An e-filed 1040-X for a "
                            f"Form 1040-NR is completed in its entirety.)" if on_page else "")),
            ))
            continue
        if not filled:
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: column C == {ret.form_key}", status=SKIPPED,
                detail=(f"{key}: no amount on the 1040-X — right only when no dollar amount changes (\"You are only "
                        f"changing information\", Instructions for Form 1040-X, p. 6); otherwise fill columns A-C "
                        f"(calc op form_1040x) and re-verify"),
            ))
            continue
        if year not in YEARS:
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: column C == {ret.form_key}", status=SKIPPED,
                detail=(f"{key}: column C not tied to {ret.form_key} — the TY{year} Form 1040-X and the Form 1040 "
                        f"lines it reads are not recorded here (calc op form_1040x figures TY2023-2025 on the Rev. "
                        f"December 2025 face); caution: check each line of column C against the corrected return by "
                        f"hand"),
            ))
            continue
        sched3s = [i for i in items if _form_code(i.pack) == _SCHEDULE_3_CODE and i.pack.tax_year == year]
        if len(sched3s) > 1:
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: one Schedule 3", status=FAIL,
                detail=(f"{key}: {', '.join(i.form_key for i in sched3s)} are all TY{year} Schedule 3 items — the "
                        f"corrected return has one; keep it and re-verify (1040-X lines 12 and 15 read it)"),
            ))
            continue
        sched3 = sched3s[0] if sched3s else None
        ret_values = values_by_key[ret.form_key]
        s3_values = values_by_key[sched3.form_key] if sched3 is not None else {}
        try:
            other_payments = _amount(ret_values, form_line_entry(year, "f1040.other_payments").line or "")
            role_keys = {role: form_line_entry(year, role).line
                         for _, roles in CROSSWALK for role in roles} | {
                role: form_line_entry(year, role).line
                for role in ("f1040.taxable_income", "f1040.tax_after_credits", "f1040.total_tax", "f1040.sched_1a")}
        except FormLineError as exc:
            checks.append(CrossFormCheck(
                form_key=key, relation=f"{key}: column C == {ret.form_key}", status=SKIPPED,
                detail=(f"{key}: column C not tied to {ret.form_key} — {exc}; caution: check each line of column C "
                        f"against the corrected return by hand"),
            ))
            continue
        chart = _f1040x_chart(x.pack, fields, values)
        ties = [*((line, roles) for line, roles in CROSSWALK),
                ("5", ("f1040.taxable_income",)), ("8", ("f1040.tax_after_credits",)), ("11", ("f1040.total_tax",))]
        for line, roles in sorted(ties, key=lambda t: _f1040x_line_order(t[0])):
            if line == "4b" and role_keys["f1040.sched_1a"] is None:
                continue  # 2023/2024: the pack's year rule keeps line 4b empty
            terms: list[tuple[str, str, Decimal | None]] = []  # (where, key, amount)
            for role in roles:
                role_key = role_keys[role]
                if role_key is None:
                    continue
                if role.startswith("sched3."):
                    terms.append((sched3.form_key if sched3 is not None else "sched_3", role_key,
                                  _amount(s3_values, role_key) if sched3 is not None else None))
                else:
                    terms.append((ret.form_key, role_key, _amount(ret_values, role_key)))
            relation = f"{key}.{line} == " + " + ".join(f"{where}.{k}" for where, k, _ in terms)
            if chart.start is not None and line in chart.blank:
                checks.append(CrossFormCheck(
                    form_key=key, relation=relation, status=SKIPPED,
                    detail=f"{key}: line {line} column C not tied to {ret.form_key}: {_f1040x_chart_note(chart)}",
                ))
                continue
            uses_s3 = any(r.startswith("sched3.") for r in roles)
            if uses_s3 and sched3 is None and other_payments is not None and irs_round(other_payments) != 0:
                checks.append(CrossFormCheck(
                    form_key=key, relation=relation, status=SKIPPED,
                    detail=(f"{key}: line {line} not checked — {ret.form_key} line "
                            f"{form_line(year, 'f1040.other_payments')} is {irs_round(other_payments)} (Schedule 3) "
                            f"and no Schedule 3 is part of this filing; caution: attach it (its lines go to 1040-X "
                            f"lines 12, 15 and 16) and re-verify"),
                ))
                continue
            lhs_raw = _amount(values, line)
            blanks = ([f"{key}.{line}"] if lhs_raw is None else []) + [
                f"{where}.{k}" for where, k, amount in terms if amount is None]
            lhs = irs_round(lhs_raw or 0)
            rhs = irs_round(sum((amount or Decimal(0) for _, _, amount in terms), Decimal(0)))
            ok = lhs == rhs
            checks.append(CrossFormCheck(
                form_key=key, relation=relation, status=PASS if ok else FAIL, lhs=lhs, rhs=rhs, blank_as_zero=blanks,
                detail=(f"{key}: line {line} column C {lhs} == {rhs} on the corrected return {ret.form_key}" if ok
                        else f"{key}: line {line} column C is {lhs}, but the corrected return {ret.form_key} gives "
                             f"{rhs} ({relation}) — column C is the corrected return's amount (\"Column C ... For any "
                             f"item you don't change, enter the amount from column A\", Instructions for Form 1040-X, "
                             f"p. 7); refigure with calc op form_1040x and re-verify"),
            ))
    return checks


def verify_form(
    pack: FormPack,
    fields: Mapping[str, str] | str | Path,
    *,
    expected: Mapping[str, object] | None = None,
    values: Mapping[str, float | int] | None = None,
    independent: Mapping[str, float | int] | None = None,
    widgets: Sequence[TextWidget | Mapping] | None = None,
    baseline: Mapping[str, str] | None = None,
    confirmed_current_address: str | None = None,
    rehearsal: bool = False,
) -> VerifyReport:
    """Run every single-form check and aggregate a :class:`VerifyReport`.

    ``fields`` may be a field dump (dict) or a filled-PDF path (then the dump
    and, unless ``widgets`` is given, the widget geometry are read from disk).

    Relation math and the independent recompute are tied to DISK: the value
    of every money line present in the dump is parsed from the dump itself;
    ``values`` entries are cross-checked against the disk (divergence is a
    FAIL in the assertions section) and only supplement lines absent from
    the dump. ``expected`` adds the per-line assertion diff; ``baseline``
    adds the informational regression diff; ``confirmed_current_address``
    (the address the user receives mail at TODAY, from intake) adds the
    P-002 address comparison. Clipping and the checkbox audit always run;
    ``pitfall_checks`` always reports P-001 and P-003, plus P-002 when
    ``confirmed_current_address`` is given. Every page-header mirror the pack
    declares (``pack.mirrors``) gets an identity check (:func:`mirror_checks`,
    Phase K JK28), measured against ``widgets`` (read off the PDF when
    ``fields`` is a path; a dump with no widgets cannot measure a header's
    width). When the widgets are read from the
    PDF, the clipping scan covers the ReadOnly widgets the pack maps and reads
    the pack's pinned blank from the local cache (never the network) to skip
    any whose value is still the blank's own — see the module docstring.

    Raises:
        ProvisionalPackError: the year's knowledge pack is planning-only. Verify
            is the mandatory gate before a return is printed and signed, so it
            refuses for the same reason fill does — a green verify against
            projection-grade numbers is exactly the false assurance the marker
            exists to prevent.
    """
    # JT0a: `rehearsal` (core-only) verifies a rehearsal fill — a DRAFT pack, or (JT3d) a final pack in a
    # planning-only year (filler.rehearsal_only); it never lifts the guard for a filing-grade fill.
    if rehearsal:
        from taxfill_core.filler import _require_rehearsable  # noqa: PLC0415

        _require_rehearsable(pack)
    else:
        assert_pack_filing_grade(pack, action="verify a form")

    widgets_from_disk = False
    flag_checks: list[PitfallCheck] = []
    if isinstance(fields, (str, Path)):
        pdf_path = user_path(fields)
        fields = read_pdf_fields(pdf_path)
        if widgets is None:
            # The pack's bound names let the reader scan the ReadOnly widgets
            # the filler wrote (mapped mirrors/totals) while still skipping
            # unmapped ReadOnly banners — see read_text_widgets.
            widgets = read_text_widgets(pdf_path, bound_names=bound_widget_names(pack))
            widgets_from_disk = True
        # P-027 reads the file's annotation flags: the written widgets (the lines in `expected`, else
        # every mapped widget holding a value) must be viewable and printable, and no viewer guard may be.
        if expected is not None:
            written_names = {qualified_field_name(pack, pf) for pf in pack.fields if pf.line in expected}
        else:
            written_names = {n for n in bound_widget_names(pack) if (fields.get(n) or "").strip() not in ("", "/Off")}
            # The filler never touches a line it was not given, so a value the pinned blank already carries
            # (AL 40's hidden "0.00" totals, MO-1040's CalcOption default) is the DOR's, not this fill's.
            blank = _pinned_blank(pack)
            if blank is not None:
                try:
                    baked = read_pdf_fields(blank)
                except ValueError:  # a blank whose /Fields the filler rebuilds (the 2026 Schedule 3-A draft)
                    baked = {}
                written_names = {n for n in written_names if baked.get(n) != fields.get(n)}
        flag_checks = [_pitfall_p027(*widget_flag_problems(pdf_path, written_names))]
    widget_models = _coerce_widgets(widgets or [])

    # P-036: the amounts `expected` declares for unfillable (hand-written) lines join the supplement, so the
    # relations that add such a line count it; an explicit `values` entry for the same line wins.
    supplied = {**hand_written_amounts(pack, expected), **(values or {})}
    merged_values, value_checks = _merge_disk_and_supplied(pack, fields, supplied)
    assertion_checks = (
        assertion_diff(pack, fields, expected) if expected is not None else []
    ) + value_checks + shared_field_checks(pack, fields)
    # TX1040X-3: a 1040-X completed per the i1040x p. 7 chart leaves the lines above the change blank.
    relation_checks = _dual_status_statement_skips(pack, fields, _f1040x_chart_skips(
        pack, fields, merged_values, relations(pack, merged_values, fields=fields)))
    recompute_checks = (
        independent_recompute(merged_values, independent, pack.unfillable_lines) if independent is not None else []
    )
    # Widgets read off the filled PDF drop the mapped ReadOnly ones still
    # holding the blank's own text (see _drop_blank_owned); caller-supplied
    # widget records are scanned as given. The pack-maxlen fallback skips
    # EVERY widget read, dropped or not, so a dropped banner cannot come back
    # through the dump.
    clipping_checks = (
        _widget_clipping_checks(pack, widget_models) if widgets_from_disk
        else clipping_scan(widget_models) + _bound_maxlen_checks(pack, widget_models)
    ) + _pack_maxlen_checks(pack, fields, skip_names=frozenset(w.name for w in widget_models))
    checkbox_checks = checkbox_audit(pack, fields)
    # JX1 (P-042): a Form 1040-X's header year and line 23's year (verify_filing also ties it to the corrected return),
    # a change that reaches above the i1040x p. 7 chart row its blank lines claim (TX1040X-3), and column A line 5
    # against its lines 3, 4a and 4b (TX1040X-4).
    header_checks = (_f1040x_header_checks(pack.form, pack, fields, merged_values, blank_year_fails=False)
                     + _f1040x_chart_checks(pack.form, pack, fields, merged_values)
                     + _f1040x_line_5_checks(pack.form, pack, fields, merged_values))
    identity_checks = (
        _confirmed_address_checks([(pack.form, pack, fields)], confirmed_current_address)
        if confirmed_current_address is not None
        else []
    ) + mirror_checks(pack, fields, widgets=widget_models)  # Phase K JK28: page-header mirrors (none on most packs)
    regression = regression_diff(fields, baseline) if baseline is not None else None

    pitfall_checks = [_pitfall_p001(clipping_checks)]
    if confirmed_current_address is not None:
        pitfall_checks.append(_pitfall_p002(identity_checks))
    pitfall_checks.append(_pitfall_p003(checkbox_checks))
    pitfall_checks.extend(flag_checks)  # P-027, only when the PDF itself was read

    return VerifyReport(
        ok=_all_pass(
            assertion_checks,
            relation_checks,
            recompute_checks,
            clipping_checks,
            checkbox_checks,
            identity_checks,
            flag_checks,
            header_checks,
        ),
        form_keys=[pack.form],
        assertions=assertion_checks,
        relations=relation_checks,
        recompute=recompute_checks,
        clipping=clipping_checks,
        checkboxes=checkbox_checks,
        identity=identity_checks,
        cross_form=header_checks,
        regression=regression,
        blank_as_zero=_aggregate_blanks(relation_checks),
        pitfall_checks=pitfall_checks,
    )


# ── P-045 (DS1 / NX1): the 2025 'Other' entry line — dual-status labels and the paper amendment's "Amended" ─────────

_DUAL_RETURN, _DUAL_STMT, _AMENDED = "DUALSTATUSRETURN", ("DUALSTATUSSTMT", "DUALSTATUSSTATEMENT"), "AMENDED"
_DUAL_LABEL_SOURCE = (
    "Pub. 519 (2025) p. 48: \"Check the “Other” checkbox on top of the return and write “Dual Status Return” on the "
    "entry line. Attach a statement ... be sure to check the “Other” checkbox on top of that return and write “Dual "
    "Status Stmt” on the entry line.\""
)


def _other_entry(pack: FormPack, fields: Mapping[str, str]) -> tuple[bool | None, str]:
    """(the 'Other' box checked — None when the pack has no such box, i.e. before 2025 —, its entry line, normalized)."""
    by_line = {f.line: f for f in pack.fields}
    box = by_line.get("special_processing.other")
    if box is None:
        return None, ""
    text = " ".join(_f1040x_text(pack, fields, line) for line in (
        "special_processing.other_text", "special_processing.other_text_2", "special_processing.other_text_3"))
    return _checkbox_member_selected(pack, box, fields), re.sub(r"[^A-Z]", "", text.upper())


def _other_entry_checks(
    items: Sequence[FilingItem], fields_by_key: Mapping[str, Mapping[str, str]],
) -> list[CrossFormCheck]:
    """The labels on the 2025 'Other' entry line, as cross_form checks.

    * A dual-status year (either return of a year labelled 'Dual Status Return' / 'Dual Status Stmt', or a Form
      1040 and a Form 1040-NR of one year with no Form 1040-X): exactly one Form 1040 and one Form 1040-NR, one
      labelled the return and the other the statement, each with its 'Other' box checked, and the Form 1040 with
      line 12c checked ("If you were a dual-status alien, check the box on line 12c"). Packs without the box
      (before 2025) are not checked.
    * A paper Form 1040-X beside a Form 1040-NR: the corrected return's 'Other' box checked with "Amended" on its
      entry line (Pub. 519 (2025) p. 51: "check the “Other” checkbox on top of the corrected return and write
      “Amended” on the entry line"). Before 2025 the word is written across the top by hand: SKIPPED.
    """
    checks: list[CrossFormCheck] = []
    returns = [i for i in items if _form_code(i.pack) in (_F1040_CODE, _F1040NR_CODE)]
    amended_years = {i.pack.tax_year for i in items if _form_code(i.pack) == _F1040X_CODE}
    for year in sorted({i.pack.tax_year for i in returns}):
        same = [i for i in returns if i.pack.tax_year == year]
        entries = {i.form_key: _other_entry(i.pack, fields_by_key[i.form_key]) for i in same}
        if any(box is None for box, _ in entries.values()):
            continue
        labelled = {k: t for k, (_, t) in entries.items() if _DUAL_RETURN in t or any(m in t for m in _DUAL_STMT)}
        codes = sorted(_form_code(i.pack) for i in same)
        pair = codes == sorted([_F1040_CODE, _F1040NR_CODE])
        if not labelled and not (pair and year not in amended_years):
            continue
        keys = ", ".join(i.form_key for i in same)
        relation = f"TY{year} dual-status return + statement ({keys})"
        problems: list[str] = []
        if not pair and len(same) == 1:
            checks.append(CrossFormCheck(
                form_key=same[0].form_key, relation=relation, status=SKIPPED,
                detail=(f"{relation}: no Form 1040 / Form 1040-NR pair in this filing, so the statement is not "
                        f"checked; caution: attach the dual-status statement (\"You can use Form 1040-NR as the "
                        f"statement\", Pub. 519 (2025) ch. 6) and include it here to verify the pair. "
                        f"{_DUAL_LABEL_SOURCE}")))
            continue
        if not pair:
            problems.append(f"a dual-status filing is one Form 1040 and one Form 1040-NR of the year; found {keys}")
        else:
            roles = {k: ("return" if _DUAL_RETURN in entries[k][1] else "statement"
                         if any(m in entries[k][1] for m in _DUAL_STMT) else None) for k in entries}
            if sorted(r or "" for r in roles.values()) != ["return", "statement"]:
                problems.append("one return must read \"Dual Status Return\" and the other \"Dual Status Stmt\" on "
                                "the 'Other' entry line — got " + ", ".join(f"{k}: {r or 'no label'}" for k, r in
                                                                            roles.items()))
            for k, (box, _) in entries.items():
                if not box:
                    problems.append(f"{k}: the 'Other' box is not checked")
            f1040 = next(i for i in same if _form_code(i.pack) == _F1040_CODE)
            line_12c = next((f for f in f1040.pack.fields if f.line == "12c"), None)
            if line_12c is not None and not _checkbox_member_selected(f1040.pack, line_12c, fields_by_key[f1040.form_key]):
                problems.append(f"{f1040.form_key}: line 12c (\"You were a dual-status alien\") is not checked — "
                                f"Instructions for Form 1040 (2025), Line 12c")
        checks.append(CrossFormCheck(
            form_key=same[0].form_key, relation=relation, status=FAIL if problems else PASS,
            detail=(f"{relation}: " + ("; ".join(problems) + f". {_DUAL_LABEL_SOURCE} Refill and re-verify."
                                       if problems else f"labels, 'Other' boxes and line 12c in place. "
                                                        f"{_DUAL_LABEL_SOURCE} Sign the return only.")),
        ))
    for x in (i for i in items if _form_code(i.pack) == _F1040X_CODE):
        same = _f1040x_corrected_returns(x, items)
        if len(same) != 1 or not _paper_corrected_return(same[0], fields_by_key):
            continue
        ret = same[0]
        box, text = _other_entry(ret.pack, fields_by_key[ret.form_key])
        kind = "1040-NR" if _form_code(ret.pack) == _F1040NR_CODE else "1040"
        relation = f"{ret.form_key}: corrected Form {kind} marked \"Amended\""
        if box is None:
            checks.append(CrossFormCheck(form_key=ret.form_key, relation=relation, status=SKIPPED, detail=(
                f"{relation}: the TY{ret.pack.tax_year} form has no 'Other' box — write \"Amended\" across the top "
                f"of the corrected return by hand (Instructions for Form 1040-X, Resident and nonresident aliens)")))
            continue
        ok = bool(box) and _AMENDED in text
        checks.append(CrossFormCheck(form_key=ret.form_key, relation=relation, status=PASS if ok else FAIL, detail=(
            f"{relation}: " + ("in place" if ok else "check the 'Other' box and write \"Amended\" on its entry line")
            + " — Pub. 519 (2025) p. 51: \"If you amend Form 1040-NR or file the correct return, check the “Other” "
              "checkbox on top of the corrected return and write “Amended” on the entry line\"")))
    return checks


def verify_filing(
    items: Sequence[FilingItem | Mapping],
    *,
    independent: Mapping[str, Mapping[str, float | int]] | None = None,
    confirmed_current_address: str | None = None,
    rehearsal: bool = False,
) -> VerifyReport:
    """Verify a whole filing: identity consistency + cross-form relations.

    Each item also gets its own relation math, required-checkbox audit, and
    pack-maxlen clipping checks (section entries are prefixed with the item's
    ``form_key``). Relation and cross-form math run on DISK-derived money
    values; each item's ``values`` are cross-checked against its dump and
    only supplement lines absent from it (divergence is a FAIL in the
    assertions section). ``independent`` (keyed ``form_key -> {line: expected}``,
    mirroring :func:`verify_form`) runs the independent recompute against each
    item's disk-derived values — the verifier's half of the no-LLM-arithmetic
    rule, guarding the table-lookup lines (1040 line 16/13/19/27, 1040-NR
    16/23a) that no relation covers. ``confirmed_current_address`` (the address
    the user receives mail at TODAY, from intake) compares every on-disk
    address line against it — the P-002 incident shape where ONE wrong
    historical address lands consistently on every form. ``pitfall_checks``
    reports P-001, P-002 (the address used across the filing), and P-003. Each
    item's page-header mirrors get identity checks, labelled with its
    ``form_key`` and measured against the widgets read off its PDF
    (:func:`mirror_checks`, Phase K JK28).

    The cross_form section also carries the investment chain (P1-09b, :func:`_investment_checks`): Schedule D rows 1b,
    2, 3, 8b, 9 and 10 (columns d, e, g, h) against the line 2 totals of every Form 8949 item, grouped by the box
    checked on each part; the Form 1040 capital gain line against Schedule D line 16 / line 21; and the line 21 cap.
    It also ties each Form 1040-X (JX1, :func:`_amended_return_checks`) to the corrected return it attaches: column C
    line by line, no amounts beside a Form 1040-NR (paper procedure), the header year, line 23's year.

    ``rehearsal`` (core only, never the MCP tool) verifies a rehearsal filing of draft / planning-year packs, as
    :func:`verify_form` does (JT4c).

    Raises:
        ProvisionalPackError: any item's year ships a planning-only knowledge
            pack (unless ``rehearsal``). verify_filing does NOT route through :func:`verify_form`, so
            it needs its own call to the guard — without it, the multi-form
            gate (the one a real return actually passes through) would green-
            light a filing built on projection-grade numbers while the
            single-form gate refused.
    """
    from taxfill_core.cross_form import pack_rule_checks, returns_apart  # noqa: PLC0415 - it reads the models of this module

    filing_items = [item if isinstance(item, FilingItem) else FilingItem.model_validate(item) for item in items]
    if not filing_items:
        raise ValueError(
            "verify_filing needs at least one filing item — pass "
            "[{form_key, pack, fields|pdf_path, values}] for every form in the filing"
        )
    # JT4c: `rehearsal` (core-only) verifies a rehearsal filing — every pack a DRAFT or a final in a planning-only
    # year (filler.rehearsal_only), exactly as verify_form(rehearsal=True); it never lifts the guard for a
    # filing-grade pack.
    if rehearsal:
        from taxfill_core.filler import _require_rehearsable  # noqa: PLC0415

        for item in filing_items:
            _require_rehearsable(item.pack)
    else:
        for item in filing_items:
            assert_pack_filing_grade(item.pack, action="verify a filing")
    items_by_key: dict[str, FilingItem] = {}
    for item in filing_items:
        if item.form_key in items_by_key:
            raise ValueError(
                f"duplicate form_key '{item.form_key}' — give every filing item a unique "
                f"key (cross_form rules resolve targets by form_key)"
            )
        items_by_key[item.form_key] = item
    fields_by_key = {item.form_key: item.on_disk_fields() for item in filing_items}

    # Disk-derived numeric values per form (caller values cross-checked).
    values_by_key: dict[str, Mapping[str, float | int | Decimal]] = {}
    value_checks: list[AssertionCheck] = []
    for item in filing_items:
        merged, checks = _merge_disk_and_supplied(item.pack, fields_by_key[item.form_key], item.values)
        values_by_key[item.form_key] = merged
        # P-036: a field the pack declares shared between printed rows must be blank on disk; and an amount the
        # item declares for an unfillable (hand-written) line is counted by its relations, so it is SHOWN — a
        # declaration must never turn a relation green without a trace.
        checks = checks + shared_field_checks(item.pack, fields_by_key[item.form_key]) + [
            hand_written_check(item.pack, line, amount) for line, amount in item.values.items()
            if line in item.pack.unfillable_lines and not _nothing_to_write(amount)]
        value_checks.extend(
            check.model_copy(update={"line": f"{item.form_key}: {check.line}"}) for check in checks
        )

    if independent is not None:
        unknown_keys = sorted(set(independent) - set(items_by_key))
        if unknown_keys:
            raise ValueError(
                f"independent recompute references unknown form_key(s) {unknown_keys} — "
                f"key the recompute set by the filing items' form_key(s) {sorted(items_by_key)}"
            )

    relation_checks: list[RelationCheck] = []
    recompute_checks: list[RecomputeCheck] = []
    clipping_checks: list[ClippingCheck] = []
    checkbox_checks: list[CheckboxCheck] = []
    cross_form_checks: list[CrossFormCheck] = []
    paper_nr = _f1040x_paper_nr(filing_items, values_by_key, fields_by_key)  # 1040-X items filled per the 1040-NR paper procedure
    widgets_by_key: dict[str, list[TextWidget]] = {}  # each item's widgets, for its page-header mirrors (JK28)
    for item in filing_items:
        item_fields = fields_by_key[item.form_key]
        relation_checks.extend(
            # Phase K JK28 (2026-10-23): the detail carries the form_key too, so the MCP summary's failures and
            # skipped lists (built from details) say which item a relation belongs to.
            check.model_copy(update={"relation": f"{item.form_key}: {check.relation}",
                                     "detail": f"{item.form_key}: {check.detail}"})
            for check in _dual_status_statement_skips(item.pack, item_fields, _f1040x_chart_skips(  # TX1040X-3
                item.pack, item_fields, values_by_key[item.form_key],
                relations(item.pack, values_by_key[item.form_key], fields=item_fields)))
        )
        if independent is not None and item.form_key in independent:
            recompute_checks.extend(
                check.model_copy(update={"line": f"{item.form_key}: {check.line}"})
                for check in independent_recompute(
                    values_by_key[item.form_key], independent[item.form_key], item.pack.unfillable_lines
                )
            )
        item_widgets = (
            read_text_widgets(item.pdf_path, bound_names=bound_widget_names(item.pack))
            if item.fields is None and item.pdf_path
            else []
        )
        widgets_by_key[item.form_key] = item_widgets
        clipping_checks.extend(
            check.model_copy(update={"name": f"{item.form_key}: {check.name}"})
            for check in _widget_clipping_checks(item.pack, item_widgets)
            + _pack_maxlen_checks(item.pack, item_fields, skip_names=frozenset(w.name for w in item_widgets))
        )
        checkbox_checks.extend(
            check.model_copy(update={"group": f"{item.form_key}: {check.group}"})
            for check in _f1040x_paper_checkboxes(  # TX1040X-2: the i1040x p. 2 paper procedure
                item.pack, item_fields, checkbox_audit(item.pack, item_fields), paper_nr.get(item.form_key))
        )
    cross_form_checks.extend(pack_rule_checks(filing_items, fields_by_key, values_by_key))
    # P1-09b: Form 8949 -> Schedule D -> Form 1040, engine checks no '<ref> == <ref>' pack rule can express (every
    # Form 8949 page is its own item, and line 16 or line 21 feeds the 1040 by the sign of line 16).
    apart = returns_apart(filing_items)
    for one_return in apart or [filing_items]:
        cross_form_checks.extend(_of_one_of_several(check, apart, filing_items) for check in _investment_checks(
            one_return, fields_by_key, values_by_key))
    # JX1 (P-042): each Form 1040-X against the corrected return it attaches, and its header.
    cross_form_checks.extend(_amended_return_checks(filing_items, fields_by_key, values_by_key))
    # P-045: the 2025 'Other' entry line — dual-status labels, and "Amended" on a paper 1040-X's corrected 1040-NR.
    cross_form_checks.extend(_other_entry_checks(filing_items, fields_by_key))
    identity_checks = [
        check.model_copy(update={"status": SKIPPED, "detail": (
            f"this filing has several federal returns of one year, which can be those of two persons. Verify each federal return "
            f"in a call of its own. Read as one person: {check.detail}")})
        if check.status == FAIL and len(set(check.values.values())) > 1 and _several_returns_of_a_year(filing_items) else check
        for check in _identity_checks(filing_items, fields_by_key)]
    if confirmed_current_address is not None:
        identity_checks.extend(
            _confirmed_address_checks(
                [(item.form_key, item.pack, fields_by_key[item.form_key]) for item in filing_items],
                confirmed_current_address,
                _filed_with_a_return(filing_items),
            )
        )
    for item in filing_items:  # Phase K JK28: each form's page-header mirrors, against that form's own lines
        identity_checks.extend(mirror_checks(
            item.pack, fields_by_key[item.form_key], form_key=item.form_key, widgets=widgets_by_key[item.form_key],
        ))

    return VerifyReport(
        ok=_all_pass(
            value_checks,
            relation_checks,
            recompute_checks,
            clipping_checks,
            checkbox_checks,
            identity_checks,
            cross_form_checks,
        ),
        form_keys=[item.form_key for item in filing_items],
        assertions=value_checks,
        relations=relation_checks,
        recompute=recompute_checks,
        clipping=clipping_checks,
        checkboxes=checkbox_checks,
        identity=identity_checks,
        cross_form=cross_form_checks,
        blank_as_zero=_aggregate_blanks(relation_checks, cross_form_checks),
        pitfall_checks=[
            _pitfall_p001(clipping_checks),
            _pitfall_p002(identity_checks),
            _pitfall_p003(checkbox_checks),
        ],
    )
