"""From cells to paper and back: the filled forms of a packet, their pictures, and one flat PDF to sign and mail.

:func:`typeset` writes every sheet on its official blank through ``filler.fill_form`` and runs ``verify_filing`` over the
set; :func:`page_png` shows a page; :func:`bind` puts the flat sheets, the statements and the stamp into one file and reads
that file back before it gives it away. Reading back looks at the paper, not at the values that made it: every entry must
stand in its own cell with ink on it, every other cell must be empty, and pixel for pixel each page must be the official
blank with the stamp, but for the lines of an entry and the ticks, which must look as in the form that the filler wrote.

Privacy: names, tax IDs, the address and the bank account pass through here. They stand in the bytes returned and, for as
long as :func:`typeset` runs, in its work folder, where they are overwritten before they are removed; never in an error, a
log line or a ``repr``. The filler's messages and the PDF libraries' warnings can quote a value, so neither leaves this
module.

pdfium is not thread-safe. All that uses it here, in ``filler``, ``stamp``, ``line_boxes`` and ``overlay`` as well, runs
under :data:`LOCK`; whoever else uses pdfium in the same process takes it too.
"""
from __future__ import annotations

import io
import logging
import os
import re
import struct
import threading
import unicodedata
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager, suppress
from ctypes import byref, c_double
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from pypdf import PageObject, PdfReader, PdfWriter

from taxfill_core.cross_form import of_two_returns
from taxfill_core.fetch import cached_blank_path, fetch_pack_blank
from taxfill_core.filler import PLANNING_STAMP, fill_form, rehearsal_only, rehearsal_stamp
from taxfill_core.line_boxes import LineBox, LineRect, Rect, federal_pack, line_boxes
from taxfill_core.overlay import _overlay_page, _text_op, text_width
from taxfill_core.packet_models import (
    Address,
    Blank,
    ByHand,
    CellAt,
    Packet,
    PacketError,
    PaperCheck,
    PersonLine,
    Personal,
    Sheet,
    Statement,
)
from taxfill_core.read_return import PARENTHESES_LINES
from taxfill_core.render import _PNG_SIGNATURE, _png_chunk
from taxfill_core.schemas.formpack import MONEY_PARENTHESES, FormPack, split_relation_guard
from taxfill_core.stamp import (
    _ASCENT,
    _RGB,
    STAMP_EDGE_MARGIN,
    STAMP_SIZES,
    StampRefused,
    _device_rect,
    _obstacles,
    draw_stamp,
    stamp_check,
)
from taxfill_core.textfit import BORDER_PT, CUT_TOLERANCE_PT
from taxfill_core.verify import (
    _MIRROR_CHECK_LABEL,
    FilingItem,
    VerifyReport,
    _lines_read,
    clipping_scan,
    digits_only,
    expected_rendering,
    normalize_text,
    qualified_field_name,
    read_text_widgets,
    verify_filing,
)
from taxfill_core.workspace import WorkspaceBusyError, WorkspaceMissingError, _try_lock, scrub_file

__all__ = ["COMPARISON_STAMP", "DRAFT_STAMP", "LOCK", "FilledSheet", "Typeset", "bind", "clear_work", "half_width",
           "has_plain_form", "page_png", "stamp_of", "typeset", "unprintable"]

LOCK = threading.RLock()

DRAFT_STAMP = "DRAFT - NOT CHECKED - DO NOT FILE"
COMPARISON_STAMP = "COMPARISON - NOT FOR FILING"
# pt from the edge, for these two: at actual size many a printer leaves the outer 12 pt white. With more than 14 the first page
# of Form 1040 has room only between its lines.
_STAMP_MARGIN = 14.0

PNG_WIDTHS = (600, 2400)
_PRINT_SCALE = 300 / 72  # the read-back looks at the page as a 300 dpi printer draws it
_DARK = 140              # grey level under which a pixel is ink
# A box, 1.2 pt inside its border. Measured at 300 dpi on 45 ticked and 546 empty boxes: a tick covers 0.101 to 0.119 of
# it, and an empty box has nothing.
_TICK_INSET = 1.2
_TICK_INK = (0.05, 0.3)
_TOP = (36.0, 771.0, 576.0)  # x, baseline and right end of :attr:`Sheet.top`, over the printed head of Form 1040-X


# ── what is typeset ──────────────────────────────────────────────────────────
@dataclass(frozen=True, repr=False)
class FilledSheet:
    """One form, filled and flat."""

    pdf: bytes
    form: bytes  # the same as the filler wrote it, with its fields
    boxes: dict[str, LineBox]  # of the lines on the shown pages, which are counted from 1
    # The pages of ``pdf`` that are shown and bound: no draft's cover, no instructions, and none of which nothing is asked.
    numbers: tuple[int, ...]
    printed: dict[str, str | bool]  # what stands in each filled cell, "top" included; True is a tick
    blank: Path
    stamped: bool  # the filler put its rehearsal stamp on it, which says whether the form is a draft
    first: int  # the page of the blank that has "Page 1" on it, or would

    @property
    def on_paper(self) -> list[int]:
        """The page number that each shown page has on paper: 2 for a further copy that is page 2 alone."""
        return [number - self.first + 1 for number in self.numbers]

    @property
    def pages(self) -> int:
        return len(self.numbers)


@dataclass(frozen=True, repr=False)
class Typeset:
    packet: Packet
    sheets: dict[str, FilledSheet]
    checks: list[PaperCheck]
    not_checked: list[PaperCheck]
    papers: list["_Paper"]  # the statements, laid out with the name and tax ID


@dataclass(frozen=True, repr=False)
class _Paper:
    """One page of a statement: words at (x, baseline, size), and lines to write on."""

    statement: str
    words: list[tuple[float, float, float, str]]
    rules: list[tuple[float, float, float]]  # (x0, y, x1)


# ── letters ──────────────────────────────────────────────────────────────────
# pdfium sets an entry in the form's own font only as far as Latin-1 goes. For the punctuation at U+2000 it takes whatever
# Asian font the computer has: a wide gap after every curly apostrophe, a font no other reader finds in the file, and an
# en dash that vanishes. So typographic marks are written plain.
_MARK = "special_processing.other"  # the box "Other" on top of Form 1040, and its entry line
_PLAIN = str.maketrans({
    **dict.fromkeys("\u2018\u2019\u201a\u201b\u2032\u02bc", "'"), **dict.fromkeys("\u201c\u201d\u201e\u201f\u2033", '"'),
    **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"), "\u2026": "...",
})
# For Š, Ž, Œ and Ÿ it takes a font of the computer as well, so they are refused like the letters of other alphabets.
_LETTERS = frozenset(map(chr, [*range(0x20, 0x7F), *range(0xA1, 0xAD), *range(0xAE, 0x100)])) | set("€™")
_BASE = str.maketrans({"Œ": "OE", "œ": "oe", "Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "ı": "i"})  # NFD leaves these whole
_FULL_WIDTH = {**{0xFF01 + i: 0x21 + i for i in range(94)}, 0x3000: " ", 0x3001: ",", 0x3002: "."}


def half_width(text: str) -> str:
    """What a Chinese keyboard types in full width, as plain letters, digits and marks."""
    return text.translate(_FULL_WIDTH)


def _plain(text: str) -> str:
    """``text`` as it is printed: composed accents, plain punctuation, single spaces. Line breaks stay; marks that only steer
    a text go (category Cf: a number copied from a phone's contacts has them around it)."""
    text = unicodedata.normalize("NFC", half_width(text))
    text = "".join(letter for letter in text if unicodedata.category(letter) != "Cf")
    return "\n".join(" ".join(line.split()) for line in text.translate(_PLAIN).splitlines()).strip()


def unprintable(text: str) -> list[str]:
    """The letters of ``text`` that the forms' font does not have: Chinese, emoji, Greek."""
    return sorted(set(_plain(text)) - _LETTERS - {"\n"})


def has_plain_form(text: str) -> bool:
    """Whether all that :func:`unprintable` finds can be written without its mark: S for Š, OE for Œ."""
    return all(unicodedata.normalize("NFD", letter.translate(_BASE))[0].isascii() for letter in unprintable(text))


def _check_letters(packet: Packet, personal: Personal) -> None:
    """Before anything is filled. Personal details first, under the names the person typed them in."""
    texts = {f"{person}.{name}": value for person, line in personal.people.items() for name, value in line}
    texts |= {f"address.{name}": value for name, value in personal.address}
    texts |= {name: getattr(personal, name) for name in ("home_address", "spouse_address", "phone", "email")}
    texts |= {f"bank.{name}": getattr(personal.bank, name) for name in ("routing", "account")}
    texts |= {f"{sheet.key}.{line}": cell.value for sheet in packet.sheets for line, cell in sheet.cells.items()
              if isinstance(cell.value, str)}
    texts |= {f"statement.{s.code}": "\n".join([s.title, *s.text]) for s in packet.statements}
    for field, text in texts.items():
        # "The account number can be up to 17 characters (both numbers and letters). Include hyphens but omit spaces and
        # special symbols." (i1040gi (2025) p. 63, line 35d) Which one to leave out, only the person knows.
        if unprintable(text) or field == "bank.account" and re.search(r"[^A-Za-z0-9 -]", _plain(text)):
            raise PacketError("not_printable", field=field)


# ── personal details ─────────────────────────────────────────────────────────
def _joined(*parts: str, by: str = " ") -> str:
    return by.join(" ".join(_plain(part).split()) for part in parts if _plain(part))


def _details(personal: Personal, sheet: Sheet, pack: FormPack, blank: Path, joint: bool) -> dict[str, str | bool]:
    """Every personal detail of a sheet, by its line."""
    out = {line: _detail(personal, entry.field, line, joint) for line, entry in sheet.blanks.items() if entry.field}
    couples = {qualified_field_name(pack, field): field.line for field in pack.fields
               if field.line in out and sheet.blanks[field.line].field == "couple.full"} if joint else {}
    if couples:
        widgets = [widget.model_copy(update={"value": out[couples[widget.name]]})
                   for widget in read_text_widgets(blank, bound_names=couples) if widget.name in couples]
        for name in {check.name for check in clipping_scan(widgets) if check.status == "FAIL"}:
            out[couples[name]] = _detail(personal, "couple.full", couples[name], joint, short=True)
    return out


def _in_one_line(address: Address) -> str:
    apt = _plain(address.apt)
    if apt and not re.match(r"[A-Za-z]{2,}\W|#", apt):
        apt = f"Apt. {apt}"  # "12B" says nothing without the form's own "Apt. no."
    return _joined(address.street, apt, address.city, _joined(address.state, address.zip),
                   _joined(address.foreign_province, address.foreign_postal), address.foreign_country, by=", ")


def _detail(personal: Personal, field: str, line: str, joint: bool, *, short: bool = False) -> str | bool:
    """The detail that a :class:`Blank` names, written for the cell ``line``. Empty: it is written by hand. ``short``: a last
    name that a couple shares only once, for a cell that is too short for both names."""
    owner, _, part = field.rpartition(".")
    if not owner:
        return _joined(getattr(personal, part)) or (_in_one_line(personal.address) if part == "spouse_address" else "")
    if owner == "address":
        if part == "us_line" and personal.address.foreign_country:
            return ""
        return _in_one_line(personal.address) if part in ("line", "us_line") else _joined(getattr(personal.address, part))
    if owner == "bank":
        if part in ("checking", "savings"):
            return personal.bank.kind == part
        return _joined(getattr(personal.bank, part)).replace(" ", "")
    if owner == "couple":
        people = [personal.people.get(person) or PersonLine() for person in ("taxpayer", "spouse")[:1 + joint]]
        names = [_joined(person.first, person.last) for person in people]
        # "Enter your name (and your spouse's name if filing a joint return) exactly as it is entered on your return"
        # (Instructions for Form 8959 (2025), p. 3): Form 1040 has the first and the last name of each. The other schedules
        # say only "Name(s) shown on return".
        if short and joint and _joined(people[0].last) == _joined(people[1].last):
            names[0] = _joined(people[0].first)  # "Ana & Luis Example"
        return " & ".join(names) if all(names) else ""  # half of the names would look like all of them
    person = personal.people.get(owner) or PersonLine()
    if part == "full":
        return _joined(person.first, person.last)
    if part == "tax_id":  # digits alone on every sheet: most cells take nothing else, and it must be the same on all
        digits = digits_only(person.tax_id)
        slices = {"area": slice(0, 3), "group": slice(3, 5), "serial": slice(5, 9)}
        return digits[slices.get(line.rpartition("_")[2], slice(None))]
    return _joined(getattr(person, part))


# ── files ────────────────────────────────────────────────────────────────────
def clear_work(folder: Path) -> None:
    """Remove a work folder and what a killed call left in it, overwritten first: whole forms with a person's details. The
    app does that at its start for every return. One that another running app is using stays, and so does one that holds a
    return or folders, which is a ``ValueError``."""
    if folder.is_symlink():
        folder.unlink()  # never through a link to somewhere else
    left = list(folder.iterdir()) if folder.is_dir() else []
    if any(entry.name == "meta.json" or entry.is_dir() and not entry.is_symlink() for entry in left):
        raise ValueError("this is no work folder: it holds a return, or folders. Nothing was removed.")
    if folder / _IN_USE in left and _hold(folder, for_long=False) is None:
        return
    for entry in left:
        scrub_file(entry)
    with suppress(OSError):
        folder.rmdir()


_IN_USE = ".lock"  # held for as long as the folder is worked in: the system lets go of it when a program is killed


def _hold(folder: Path, *, for_long: bool = True) -> int | None:
    """The open lock file; None when somebody else has it. Without ``for_long`` it is let go at once, and the answer is what
    counts."""
    held = os.open(folder / _IN_USE, os.O_RDWR | os.O_CREAT, 0o600)
    free = _try_lock(held)
    if not (free and for_long):
        os.close(held)
    return held if free else None


@contextmanager
def _work(folder: Path) -> Iterator[Path]:
    """The folder that the sheets pass through: its owner's alone, and there only as long as they do. It lies in a return's
    folder. Where that one is not there, or goes in the meantime, somebody deleted the return, and nothing may bring it back:
    not this, and not the filler, which makes the folder of what it writes."""
    clear_work(folder)
    sign = folder.parent / "meta.json"
    lives, deleted, held = sign.exists(), False, None
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        folder.chmod(0o700)
        if (held := _hold(folder)) is None:
            raise WorkspaceBusyError("another program is making the forms of this return; try again in a moment")
        yield folder
    except FileNotFoundError:
        if folder.parent.is_dir() and sign.exists() == lives:
            raise
        deleted = True
    finally:
        if held is not None:
            os.close(held)
        clear_work(folder)
        if lives and not sign.exists():
            deleted = True
            with suppress(OSError):
                folder.parent.rmdir()  # only an empty one goes
    if deleted:
        raise WorkspaceMissingError("the return was deleted before its forms were typeset")


@contextmanager
def _quiet() -> Iterator[None]:
    """pypdf and pypdfium2 name what they stumble over in their warnings, a field's value included."""
    loggers = [logging.getLogger(name) for name in ("pypdf", "pypdfium2")]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.CRITICAL + 1)
    try:
        yield
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.setLevel(level)


def _written(writer: PdfWriter) -> bytes:
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _flat(pdf: bytes) -> bytes:
    """The entries as part of the page. ``init_forms`` comes first: only then does pdfium draw each entry itself, wrapped
    where the cell wraps; what pypdf wrote for a long text runs off the page."""
    with closing(pdfium.PdfDocument(pdf)) as document:
        document.init_forms()
        for number in range(len(document)):
            with closing(document[number]) as page:
                pdfium_c.FPDFPage_Flatten(page.raw, pdfium_c.FLAT_PRINT)
        out = io.BytesIO()
        document.save(out)
    return out.getvalue()


class _Form(NamedTuple):
    """An official blank, read once."""

    pdf: bytes  # with nothing on it, drawn as the filled one is: what every filled page is held against
    # Its pages with fields. One without is a draft's cover, instructions (Form 8843 pages 3 and 4, Form 8833 pages 3 to 5)
    # or left blank on purpose, and no part of the return.
    numbers: tuple[int, ...]
    fields: tuple[list[Rect], ...]  # of each page, for the stamp to keep clear of: a flat page has none left


@lru_cache(maxsize=64)
def _empty(blank: Path, _sha256: str) -> _Form:
    writer = PdfWriter(clone_from=str(blank))
    numbers = tuple(number for number, page in enumerate(writer.pages, 1)
                    if any(ref.get_object().get("/Subtype") == "/Widget" for ref in page.get("/Annots") or []))
    fields = tuple(_obstacles(page) for page in writer.pages)
    writer.set_need_appearances_writer(True)
    return _Form(_flat(_written(writer)), numbers, fields)


@lru_cache(maxsize=64)
def _empty_stamped(blank: Path, sha256: str, stamp: str, top: Rect | None) -> bytes:
    empty = _empty(blank, sha256)
    return _written(_stamped(empty.pdf, blank, stamp, _with_top(empty.fields, top), blank.name))


def _with_top(fields: Sequence[list[Rect]], top: Rect | None) -> Sequence[list[Rect]]:
    """What the stamp keeps clear of, with the words across the top of the first page."""
    return fields if top is None else [[*fields[0], top], *fields[1:]]


def _margin(stamp: str) -> float:
    return _STAMP_MARGIN if stamp in (DRAFT_STAMP, COMPARISON_STAMP) else STAMP_EDGE_MARGIN


def _stamped(pdf: bytes, blank: Path, stamp: str, fields: Sequence[list[Rect]], key: str) -> PdfWriter:
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf)).pages:  # what else is in the file takes longer to copy than all pages together
        _add_page(writer, page)
    try:
        draw_stamp(writer, blank, stamp, extra_obstacles=fields, what=key, margin=_margin(stamp))
    except StampRefused as error:
        raise PacketError("stamp_failed", form=key, page=int(re.search(r"page (\d+)", str(error))[1])) from None
    return writer


def _pack(sheet: Sheet, year: int) -> FormPack:
    """The sheet's pack, for a bank's numbers as they were typed. That of Form 1040-NR takes the hyphens out of both, and on
    each form the cells of the account number take digits alone, where the IRS wants its letters and hyphens as well
    (i1040gi (2025) p. 63, line 35d; i1040nr (2025) p. 23 sends its reader there).

    And for amounts below zero: "put the amount in parentheses rather than using a minus sign" (Pub. 17 (2025) p. 16, as the
    Instructions for Form 8949 (2025) p. 8 and for Schedule D (2025) p. 10). Some boxes have them printed already."""
    pack = federal_pack(sheet.pack, year)
    changed = {line: {"format": None, "comb": blank.field == "bank.routing"} for line, blank in sheet.blanks.items()
               if blank.field in ("bank.routing", "bank.account")}
    changed |= {line: {"format": MONEY_PARENTHESES} for line, cell in sheet.cells.items()
                if cell.kind == "amount" and cell.value < 0 and line not in PARENTHESES_LINES.get(sheet.pack, ())}
    if not changed:
        return pack
    return pack.model_copy(update={"fields": [f.model_copy(update=changed.get(f.line, {})) for f in pack.fields]})


# ── typeset ──────────────────────────────────────────────────────────────────
def typeset(packet: Packet, personal: Personal | None = None, *, folder: Path, download: bool = False) -> Typeset:
    """Every sheet of ``packet`` on its official blank, with what ``personal`` gives for its ``blanks``, and the checks.

    An estimate has no personal details, whatever is given: nobody files it.

    Go on with ``Typeset.packet``: it is the packet as it is printed. Words of the packet that ``packet.py`` took to fit and
    that do not after all are left for the pen there, as its entry ``not_printed``.

    ``folder`` is where the sheets pass through as files: mode 0700, made here in the folder of a return, and gone
    afterwards, whatever happens. With ``download`` a blank that is not on this computer is fetched from its official address
    (``fetch.FetchError``).
    Raises :class:`PacketError`: ``not_printable``, ``blank_needed``, ``fill_refused``, ``does_not_fit`` for a personal
    detail, ``read_back_failed``; :class:`~taxfill_core.workspace.WorkspaceMissingError` when the return was deleted. A
    ``folder`` that holds a return or other folders is a ``ValueError``, and is left as it is.
    """
    if personal is None or packet.goal == "estimate":
        personal = Personal()
    while True:
        try:
            return _typeset(packet, personal, Path(folder), download)
        except PacketError as error:
            key, line = error.params.get("form"), error.params.get("line")
            if error.code != "does_not_fit" or (cell := packet.sheet(key).cells.get(line)) is None or cell.kind != "text":
                raise
            packet = _left_for_the_pen(packet, key, line)


def _left_for_the_pen(packet: Packet, key: str, line: str) -> Packet:
    packet = packet.model_copy(deep=True)
    sheet = packet.sheet(key)
    del sheet.cells[line]
    sheet.blanks[line] = Blank(by_hand="not_printed")
    if (entry := next((entry for entry in packet.by_hand if entry.code == "not_printed"), None)) is None:
        packet.by_hand.append(entry := ByHand(code="not_printed"))
    entry.at.append(CellAt(sheet=key, line=line))
    return packet


def _typeset(packet: Packet, personal: Personal, folder: Path, download: bool) -> Typeset:
    _check_letters(packet, personal)
    packs = {sheet.key: _pack(sheet, packet.year) for sheet in packet.sheets}
    blanks = {key: fetch_pack_blank(pack) if download else cached_blank_path(pack.source_url, pack.pdf_sha256)
              for key, pack in packs.items()}
    if missing := sorted({sheet.pack for sheet in packet.sheets if blanks[sheet.key] is None}):
        raise PacketError("blank_needed", forms=missing)
    joint = any("filing_status.mfj" in sheet.cells for sheet in packet.sheets)

    with LOCK, _quiet(), _work(folder) as work:
        sheets: dict[str, FilledSheet] = {}
        filled_in: dict[str, dict[str, object]] = {}
        for sheet in packet.sheets:
            details = _details(personal, sheet, packs[sheet.key], blanks[sheet.key], joint)
            values = {line: value for line, value in details.items() if value}
            values |= {line: _plain(cell.value) if isinstance(cell.value, str) else cell.value
                       for line, cell in sheet.cells.items()}
            filled_in[sheet.key] = values
            top = re.sub(r"\{(.*?)\}", lambda part: part[1] and _detail(personal, part[1], "", joint) or "_" * 30,
                         sheet.top)
            sheets[sheet.key] = _fill(sheet, packs[sheet.key], values, blanks[sheet.key], work / f"{sheet.key}.pdf", top)
        # The files alone: the calculator's figures would only prove themselves.
        report = verify_filing([FilingItem(form_key=key, pack=packs[key], pdf_path=work / f"{key}.pdf") for key in sheets],
                               rehearsal=any(filled.stamped for filled in sheets.values()))
        if main := _marked_beside_amounts(packet):
            # A Form 1040 marked "Amended" is to the engine the right form in place of a wrong one, and Form 1040-X stays empty
            # beside it (Instructions for Form 1040-X, p. 2). For the choice of a couple it carries the mark beside amounts
            # (Pub. 519 (2025) pp. 12 and 13), which are held against the return as it is without the mark.
            _fill(main, packs[main.key], {line: value for line, value in filled_in[main.key].items() if not line.startswith(_MARK)},
                  blanks[main.key], work / "unmarked.pdf", "")
            report.cross_form = verify_filing(
                [FilingItem(form_key=key, pack=packs[key], pdf_path=work / f"{'unmarked' if key == main.key else key}.pdf")
                 for key in sheets], rehearsal=any(filled.stamped for filled in sheets.values())).cross_form
        clipped: dict[str, set[str | None]] = defaultdict(set)
        for check in report.clipping:
            if check.status == "FAIL":
                form, _, field = check.name.partition(": ")
                clipped[form].add(next((line.line for line in packs[form].fields
                                        if qualified_field_name(packs[form], line) == field.split(" (line ")[0]), None))
        for key, filled in sheets.items():
            _check_fit(key, filled, packs[key].pdf_sha256, clipped[key])
    checks, not_checked = _paper_checks(report, packet, packs, sheets)
    papers = [paper for statement in packet.statements for paper in _laid_out(statement, packet, personal, joint)]
    return Typeset(packet, sheets, checks, not_checked, papers)


def _marked_beside_amounts(packet: Packet) -> Sheet | None:
    """The Form 1040 marked "Amended" behind a Form 1040-X with amounts."""
    amounts = any(sheet.pack == "f1040x" and "1" in sheet.cells for sheet in packet.sheets)
    return next((sheet for sheet in packet.sheets if amounts and sheet.pack == "f1040" and (
        mark := sheet.cells.get(f"{_MARK}_text")) and mark.value == "Amended"), None)


def _fill(sheet: Sheet, pack: FormPack, values: dict[str, object], blank: Path, path: Path, top: str) -> FilledSheet:
    fields = {field.line: field for field in pack.fields}
    if unknown := sorted(values.keys() - fields.keys()):  # the filler's text would quote every line that there is
        raise PacketError("fill_refused", form=sheet.key, lines=unknown)
    if broken := [line for line, value in values.items() if isinstance(value, str) and "\n" in value]:
        # A cell of one line drops a line break, and the words around it run together.
        tall = {widget.name for widget in read_text_widgets(blank) if widget.multiline}
        values |= {line: " ".join(values[line].split())
                   for line in broken if qualified_field_name(pack, fields[line]) not in tall}
    printed: dict[str, str | bool] = {}
    for line, value in values.items():
        field = fields[line]
        printed[line] = True if field.type == "checkbox" else expected_rendering(field, value)
        if field.maxlen and field.type != "checkbox" and len(str(value)) > field.maxlen:
            raise PacketError("does_not_fit", form=sheet.key, line=line)
        if isinstance(value, str) and printed[line] != normalize_text(value):  # some packs take marks out without a word
            raise PacketError("fill_refused", form=sheet.key, lines=[line])
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    rehearsal, refused = rehearsal_only(pack), None
    try:
        result = fill_form(pack, values, blank, path, rehearsal=rehearsal)
    except ValueError as error:  # its text quotes the lines, and values beside them
        refused = sorted(set(re.findall(r"'([^']*)'", str(error))) & set(values))
    if refused is not None:      # raised out here, so that the filler's error does not travel along as its context
        raise PacketError("fill_refused", form=sheet.key, lines=refused)
    # What a form prints twice, as the name on page 2 of Form 8949, the filler adds by itself.
    printed |= {line: result.written[qualified_field_name(pack, fields[line])] for line in result.mirrored}
    for line, template in pack.mirrors.items():  # it leaves one blank that has no room; what was typed is its source
        if source := next((source for source in printed if line not in printed and f"{{{source}}}" in template), None):
            raise PacketError("does_not_fit", form=sheet.key, line=source)

    boxes = line_boxes(sheet.pack, pack.tax_year, download=False)
    asked = {box.page for line, box in boxes.items() if line not in sheet.not_asked}
    numbers = tuple(number for number in _empty(blank, pack.pdf_sha256).numbers if number in asked)
    boxes = {line: box.model_copy(update={"page": numbers.index(box.page) + 1})
             for line, box in boxes.items() if box.page in asked}
    printed = {line: text for line, text in printed.items() if line in boxes}  # no head of a page that is not shown
    form = path.read_bytes()
    if top:
        form, boxes["top"] = _with_words_on_top(form, top, sheet.key)
        printed["top"] = top
    return FilledSheet(_flat(form), form, boxes, numbers, printed, blank, rehearsal, _empty(blank, pack.pdf_sha256).numbers[0])


def _with_words_on_top(form: bytes, text: str, key: str) -> tuple[bytes, LineBox]:
    """The filled form with ``text`` over the head of its first page, and the place as a line of its own."""
    (x, y, end), writer = _TOP, PdfWriter(clone_from=io.BytesIO(form))
    size = next((size for size in (9.0, 8.0, 7.0, 6.0) if x + text_width(text, size) <= end), None)
    if size is None:
        raise PacketError("does_not_fit", form=key, line="top")
    page = writer.pages[0]
    page.merge_page(_overlay_page(page, _text_op(x, y, size, text)[0]))
    width, height = (float(side) for side in page.mediabox[2:])
    rect = (x - 0.1 * size, y - 0.25 * size, x + text_width(text, size) + 0.3 * size, y + size)
    return _written(writer), LineBox(line="top", type="text", page=1, rects=(LineRect(
        pdf=rect, left=rect[0] / width, top=1 - rect[3] / height, width=(rect[2] - rect[0]) / width,
        height=(rect[3] - rect[1]) / height),))


def _check_fit(key: str, filled: FilledSheet, sha256: str, clipped: set[str | None]) -> None:
    """Whether the words of each cell stand in it whole, as pdfium set them. ``clipped`` are the cells that the engine finds
    too small. It measures one line of text exactly; for several lines it only estimates, and there the page decides."""
    with closing(pdfium.PdfDocument(filled.pdf)) as sheet, \
            closing(pdfium.PdfDocument(_empty(filled.blank, sha256).pdf)) as blank:
        for page, number in enumerate(filled.numbers, 1):
            cells = {line: text for line, text in filled.printed.items()
                     if text is not True and filled.boxes[line].page == page}
            with closing(sheet[number - 1]) as shown, closing(blank[number - 1]) as empty:
                entered = _entered(shown, empty)
            for line, text in cells.items():
                rects = [rect.pdf for rect in filled.boxes[line].rects]
                letters = [letter for letter in entered if _within(letter, rects)]
                missing = _missing(letters, text)
                if len({letter.y for letter in letters}) > 1:
                    clipped.discard(line)
                    if min(letter.area[1] for letter in letters) < min(rect[1] for rect in rects) + CUT_TOLERANCE_PT:
                        clipped.add(line)
                if line in clipped or (missing and letters):
                    raise PacketError("does_not_fit", form=key, line=line)
                if missing != "":
                    raise PacketError("read_back_failed", form=key, line=line)
    if clipped:
        raise PacketError("does_not_fit", form=key, line=None)


# ── the checks, without their sentences ──────────────────────────────────────
def _paper_checks(report: VerifyReport, packet: Packet, packs: Mapping[str, FormPack],
                  sheets: Mapping[str, FilledSheet]) -> tuple[list[PaperCheck], list[PaperCheck]]:
    """``verify_filing``'s results as (checked, could not be checked). A result about something this packet does not need,
    or a line that is not asked of its sheet, or that waits for a personal detail or an open question, is neither."""
    checks: list[PaperCheck] = []
    not_checked: list[PaperCheck] = []
    by_key = {sheet.key: sheet for sheet in packet.sheets}

    def add(part: str, form: str, lines: Iterable[str], status: str, relation: str | None = None) -> None:
        lines = list(lines)
        if not set(lines) & set(by_key[form].not_asked):
            (not_checked if status == "SKIPPED" else checks).append(
                PaperCheck(part=part, form=form, lines=lines, relation=relation, status=status))

    for check in report.assertions:
        form, _, line = check.line.partition(": ")
        add("assertions", form, [line], check.status)
    for check in report.relations:
        form, _, relation = check.relation.partition(": ")
        add("relations", form, _lines_of(relation, packs[form]), check.status, relation)

    for key, filled in sheets.items():  # typeset has looked at every cell, or there would be nothing to report on
        if words := [line for line, text in filled.printed.items() if text is not True and line != "top"]:
            add("clipping", key, words, "PASS")
            add("read_back", key, words, "PASS")

    for check in report.checkboxes:
        form = check.group.partition(": ")[0]
        unanswered = not any(line in by_key[form].cells for line in check.members)
        if unanswered and any(line in by_key[form].blanks for line in check.members):
            continue
        add("checkboxes", form, check.members, check.status)

    for check in report.identity:
        form, mirror, line = check.field.partition(f": {_MIRROR_CHECK_LABEL}")
        if mirror:
            if check.status != "SKIPPED":  # skipped: there is nothing to repeat
                add("identity", form, [line], check.status)
            continue
        # Two people may each have a Form 8843, so only what comes from the same detail has to agree. A name that the packet
        # itself gives is that of the first sheet's person.
        fields = {key: by_key[key].blanks[check.field].field for key in check.values if check.field in by_key[key].blanks}
        same: dict[str | None, dict[str, str]] = defaultdict(dict)
        for key, value in check.values.items():
            if value:
                same[fields.get(key, next(iter(fields.values()), None))][key] = value
        for values in same.values():
            add("identity", next(iter(values)), [check.field], "PASS" if len(set(values.values())) == 1 else "FAIL")

    apart = {sheet.key for sheet in packet.sheets if sheet.role == "statement"}
    for check in report.cross_form:
        pack = packs[check.form_key]
        own = check.relation in pack.cross_form
        if of_two_returns(check.relation, check.form_key, apart) or (
                check.status == "SKIPPED" and _not_needed(check.relation, by_key[check.form_key], by_key)):
            continue
        lines = _lines_of(check.relation, pack) if own else _named(check.relation, check.form_key, pack)
        add("cross_form", check.form_key, lines, check.status, check.relation if own else None)
    return checks, not_checked


def _lines_of(relation: str, pack: FormPack) -> list[str]:
    """The lines of ``pack`` that a relation of its own reads."""
    return _lines_read(split_relation_guard(relation)[0], [field.line for field in pack.fields])


def _named(relation: str, form: str, pack: FormPack) -> list[str]:
    """The lines of ``form`` in a relation of the engine's own, which is half English: 'f1040.7a == (sched_d.16 if ...'."""
    found = re.findall(rf"\b{re.escape(form)}\.([\w.]*\w)", relation)
    return [field.line for field in pack.fields if field.line in found]


def _forms_in(relation: str) -> set[str]:
    return set(re.findall(r"\b([a-z]\w*)\.\w", relation))


def _not_needed(relation: str, sheet: Sheet, by_key: Mapping[str, Sheet]) -> bool:
    """Whether a relation names a form that is not in the packet because the packet does not need it."""
    absent = _forms_in(relation) - set(by_key)
    if not absent:
        return False
    if absent & {"f1040", "f1040nr"}:
        return True  # a schedule goes with either return; the packet has the other one
    lines = [line for line in sheet.cells if re.search(rf"(?<![\w.]){re.escape(line)}(?![\w.])", relation)]
    return not any(sheet.cells[line].value for line in lines)


# ── statements ───────────────────────────────────────────────────────────────
_LETTER = (612.0, 792.0)
_LEFT, _RIGHT, _BOTTOM = 54.0, 558.0, 66.0
_NUMBER_X = 390.0  # the tax ID, and the date of a signature


def _laid_out(statement: Statement, packet: Packet, personal: Personal, joint: bool) -> list[_Paper]:
    """The pages of a statement. Each says whose it is and what it belongs to, because it can come apart from the rest: "Any
    statement you file with your return must show your name, address, and identifying number" (i1040nr (2025) p. 14; Pub. 519
    (2025) p. 48). Without personal details there are lines to write on."""
    name = _detail(personal, "couple.full", "", joint)
    if text_width(name, 11) > _NUMBER_X - 18 - _LEFT:
        name = _detail(personal, "couple.full", "", joint, short=True)
    tax_id = _detail(personal, "taxpayer.tax_id", "", joint)
    # One of the paragraphs may have it: the address in the United States is a line of Form 8233.
    has_address = any(field in ("address.line", "spouse_address") or field == "address.us_line" and not personal.address.foreign_country
                      for field in statement.details.values())
    address = [] if has_address else _wrapped(_detail(personal, "address.line", "", joint), 10)
    main = federal_pack(packet.sheets[0].pack, packet.year)
    form = main.form if main.form.startswith(("Form", "Schedule")) else f"Form {main.form}"
    papers: list[_Paper] = []

    def fresh() -> float:
        words = [(_LEFT, 744, 8, "Name(s) shown on return"), (_NUMBER_X, 744, 8, "Identifying number (SSN or ITIN)"),
                 (_LEFT, 728, 11, name), (_NUMBER_X, 728, 11, tax_id)]
        rules, y = [(_LEFT, 723, _NUMBER_X - 18), (_NUMBER_X, 723, _RIGHT)], 704.0
        if address:
            words.append((_LEFT, 712, 8, "Address"))
            words += [(_LEFT, 697 - 12 * n, 10, line) for n, line in enumerate(address)]
            rules.append((_LEFT, y := 692.0 - 12 * (len(address) - 1), _RIGHT))
            y -= 19
        words.append((_LEFT, y, 10, f"Statement attached to {form}, tax year {packet.year}"))
        y -= 28
        for line in _wrapped(_plain(statement.title) + (" (continued)" if papers else ""), 13):
            words.append((_LEFT, y, 13, line))
            y -= 18
        papers.append(_Paper(statement.code, words, rules))
        return y - 8

    y = fresh()
    for number, paragraph in enumerate(statement.text):
        if typed := _detail(personal, statement.details[number], "", joint) if number in statement.details else "":
            paragraph = f"{paragraph.rstrip('_')}{typed}"  # in place of the line to write on
        for line in _wrapped(_plain(paragraph), 10.5):
            if y < _BOTTOM:
                y = fresh()
            papers[-1].words.append((_LEFT, y, 10.5, line))
            y -= 14
        y -= 8
    if statement.signed:  # "If you are filing a joint return, your spouse must also sign." (i1040gi (2025) p. 65)
        for who in ({"taxpayer": "Your signature", "spouse": "Spouse's signature"}[person] for person in statement.people or packet.signers):
            if y - 48 < _BOTTOM:
                y = fresh()
            y -= 36
            papers[-1].rules.extend([(_LEFT, y, _NUMBER_X - 18), (_NUMBER_X, y, _RIGHT)])
            papers[-1].words.extend([(_LEFT, y - 10, 8, who), (_NUMBER_X, y - 10, 8, "Date")])
            y -= 12
    for number, paper in enumerate(papers, 1):
        count = f"Page {number} of {len(papers)}"
        paper.words.append((_RIGHT - text_width(count, 9), 40, 9, count))
    return papers


def _wrapped(text: str, size: float) -> list[str]:
    """``text`` in lines that fit the page by the real widths of its letters."""
    room, lines = _RIGHT - _LEFT, []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            if line and text_width(f"{line} {word}", size) > room:
                lines.append(line)
                line = ""
            line = f"{line} {word}" if line else word
            while text_width(line, size) > room:  # one word longer than the page is wide
                cut = next(n for n in range(len(line), 0, -1) if text_width(line[:n], size) <= room)
                lines.append(line[:cut])
                line = line[cut:]
        lines.append(line)
    return lines


def _drawn(papers: Sequence[_Paper], stamp: str | None, *, words: bool = True) -> bytes:
    writer = PdfWriter()
    for paper in papers:
        ops = [b"q 0.6 w %.2f %.2f m %.2f %.2f l S Q\n" % (x0, y, x1, y) for x0, y, x1 in paper.rules]
        ops += [_text_op(*word)[0] for word in paper.words] if words else []
        if stamp:  # where draw_stamp puts it on the forms
            size = STAMP_SIZES[0]
            margin = _margin(stamp)
            y = _LETTER[1] - margin - _ASCENT * size
            ops.append(b"q " + _RGB + b" " + _text_op(margin, y, size, stamp)[0] + b"Q\n")
        writer.add_page(_overlay_page(PageObject.create_blank_page(width=_LETTER[0], height=_LETTER[1]), b"".join(ops)))
    return _written(writer)


# ── one file ─────────────────────────────────────────────────────────────────
class _Expected(NamedTuple):
    """What one page of the file has to show: the same page with nothing on it but the stamp, the same page as it was
    written, and each of its cells."""

    form: str
    page: int
    stamp: str | None
    empty: bytes
    written: bytes
    number: int  # of the page in both, from 0
    cells: dict[str, tuple[list[Rect], str | bool]]  # "" for a cell that stays empty


def stamp_of(typeset: Typeset, stamp: str | None) -> str | None:
    """The packet's stamp when its caller asks for ``stamp``: an estimate always has the engine's and a comparison its own."""
    if any(sheet.stamped for sheet in typeset.sheets.values()) or typeset.packet.goal == "estimate":
        return PLANNING_STAMP
    return COMPARISON_STAMP if typeset.packet.goal == "compare" else stamp


def bind(typeset: Typeset, *, stamp: str | None) -> bytes:
    """One flat PDF: the sheets in the packet's order, the statements last, :func:`stamp_of` on every page. A sheet that the
    filler stamped keeps the words it has, for a draft form is to be called one.

    The file is read back first: :class:`PacketError` ``read_back_failed`` or ``stamp_failed`` (for a statement ``form`` is
    its code), and there is no file.
    """
    stamp = stamp_of(typeset, stamp)
    with LOCK, _quiet():
        out = PdfWriter()
        expected: list[_Expected] = []
        for key, sheet in typeset.sheets.items():
            pack = federal_pack(typeset.packet.sheet(key).pack, typeset.packet.year)
            blank = _empty(sheet.blank, pack.pdf_sha256)
            top = sheet.boxes["top"].rects[0].pdf if "top" in sheet.boxes else None
            pages = _stamped_pages(key, sheet, stamp, _with_top(blank.fields, top))
            own = rehearsal_stamp(pack) if sheet.stamped else stamp
            empty = _empty_stamped(sheet.blank, pack.pdf_sha256, own, top) if own else blank.pdf
            for page, number in enumerate(sheet.numbers, 1):
                _add_page(out, pages[number - 1])
                expected.append(_Expected(key, page, own, empty, sheet.form, number - 1, {
                    line: ([rect.pdf for rect in box.rects], sheet.printed.get(line, ""))
                    for line, box in sheet.boxes.items() if box.page == page}))
        if typeset.papers:
            empty, written = (_drawn(typeset.papers, stamp, words=words) for words in (False, True))
            for number, page in enumerate(PdfReader(io.BytesIO(written)).pages):
                _add_page(out, page)
                paper = typeset.papers[number]
                nth = sum(other.statement == paper.statement for other in typeset.papers[:number]) + 1
                # Measured on every letter: the ink reaches 0.22 of the size down, 0.90 up, 0.05 to the left of its place and
                # 0.24 beyond its width.
                expected.append(_Expected(paper.statement, nth, stamp, empty, written, number, {
                    str(n): ([(x - 0.1 * size, y - 0.25 * size, x + text_width(text, size) + 0.3 * size, y + size)], text)
                    for n, (x, y, size, text) in enumerate(paper.words, 1)}))
        out.metadata = None
        out.pdf_header = "%PDF-1.7"
        # What a print dialog offers first: one side, at the size it has. "It is unacceptable to intermingle forms" on the
        # two sides of a sheet (Pub. 1167 (Rev. 10-2026), 6.2.6, p. 28).
        wishes = out.create_viewer_preferences()
        wishes.duplex, wishes.print_scaling = "/Simplex", "/None"
        data = _written(out)
        _read_back(data, expected)
    return data


def _stamped_pages(key: str, sheet: FilledSheet, stamp: str | None, fields: Sequence[list[Rect]]) -> Sequence[PageObject]:
    if not stamp or sheet.stamped:
        return PdfReader(io.BytesIO(sheet.pdf)).pages
    return _stamped(sheet.pdf, sheet.blank, stamp, fields, key).pages


# The page and what it is drawn with. The file has no form, script, attachment, link or metadata of the blank.
_OF_A_PAGE = {"/Type", "/Parent", "/MediaBox", "/CropBox", "/Rotate", "/Resources", "/Contents", "/Group"}
_OF_THE_FILE = {"/Type", "/Pages", "/ViewerPreferences"}


def _add_page(out: PdfWriter, page: PageObject) -> None:
    out.add_page(page, excluded_keys=[name for name in page if name not in _OF_A_PAGE])


# ── reading it back ──────────────────────────────────────────────────────────
# A gap where pdfium supposes a space. The digits of a comb have them, and a real space becomes one between two letters that
# the form's font lacks: "Aleš Šimek".
_GAP = "\x1f"


class _Letter(NamedTuple):
    text: str
    x: float  # where it stands on its line
    y: float
    size: float

    @property
    def area(self) -> Rect:
        """Where its ink is, by its place and size. pdfium's own box of a letter is no measure: the forms do not bring the
        font of their entries along, and the one that stands in for it keeps the shape of the last letter drawn, in any file.
        The box of a "0" was 4.7 pt wide, and 6.7 pt after another form."""
        return self.x, self.y - 0.22 * self.size, self.x + text_width(self.text, self.size), self.y + 0.9 * self.size


class _Print(NamedTuple):
    """A page as a printer draws it."""

    rows: list[bytes]
    box: Rect
    rotation: int

    def area(self, rect: Rect, margin: float = 0.0) -> tuple[int, int, int, int]:
        """(left, top, right, bottom) in pixels, of a rectangle in the page's own points."""
        wide = (rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin)
        left, top, right, bottom = _device_rect(self.box, self.rotation, _PRINT_SCALE, wide)
        return max(0, left), max(0, top), right, bottom

    def ink(self, rect: Rect, margin: float = 0.0) -> float:
        left, top, right, bottom = self.area(rect, margin)
        pixels = b"".join(row[left:right] for row in self.rows[top:bottom])
        return sum(pixel < _DARK for pixel in pixels) / max(1, len(pixels))

    def lines(self, letters: Iterable[_Letter], rects: Iterable[Rect]) -> Iterator[tuple[int, int, int, int]]:
        """The lines of these letters as far as they are in the cell. Measured on every letter in the font of the entries:
        the ink reaches 0.09 of the size out of its area at the left, 0.10 at the right and 0.03 below. A pixel is 0.03
        more."""
        lines: dict[float, list[_Letter]] = defaultdict(list)
        for letter in letters:
            lines[letter.y].append(letter)
        cells = [self.area(rect, 0.25) for rect in rects]
        for line in lines.values():
            size = max(letter.size for letter in line)
            left, top, right, bottom = self.area((
                min(letter.area[0] for letter in line) - 0.2 * size, min(letter.area[1] for letter in line) - 0.15 * size,
                max(letter.area[2] for letter in line) + 0.3 * size, max(letter.area[3] for letter in line) + 0.1 * size))
            yield from ((max(left, cell[0]), max(top, cell[1]), min(right, cell[2]), min(bottom, cell[3])) for cell in cells)


def _print(page: pdfium.PdfPage) -> _Print:
    with closing(page.render(scale=_PRINT_SCALE, grayscale=True, optimize_mode="print")) as bitmap:
        data, stride = bytes(bitmap.buffer), bitmap.stride
        rows = [data[y * stride:y * stride + bitmap.width] for y in range(bitmap.height)]
    return _Print(rows, tuple(page.get_bbox()), page.get_rotation() % 360)


def _places(text: pdfium.PdfTextPage) -> Iterator[tuple[int, tuple[str, float, float]]]:
    """Each letter of a page's text by its index: what it is, and where it stands on its line."""
    x, y = c_double(), c_double()
    for index in range(text.count_chars()):
        letter = chr(pdfium_c.FPDFText_GetUnicode(text.raw, index))
        if pdfium_c.FPDFText_IsGenerated(text.raw, index) == 1:
            if letter != " ":
                continue  # the end of a line
            letter = _GAP
        pdfium_c.FPDFText_GetCharOrigin(text.raw, index, byref(x), byref(y))
        # 0x02 is how it gives a hyphen at the end of a line.
        yield index, ("-" if letter == "\x02" else letter, round(x.value, 1), round(y.value, 1))


def _entered(page: pdfium.PdfPage, empty: pdfium.PdfPage) -> list[_Letter]:
    """The letters that the page has and the empty one lacks."""
    with closing(empty.get_textpage()) as text:
        printed = Counter(place for _, place in _places(text))
    entered = []
    with closing(page.get_textpage()) as text:
        for index, place in _places(text):
            if printed[place]:
                printed[place] -= 1
            else:
                entered.append(_Letter(*place, pdfium_c.FPDFText_GetFontSize(text.raw, index)))
    return entered


def _missing(letters: Iterable[_Letter], text: str) -> str | None:
    """What is left of ``text`` after these letters, read line by line. None when they say something else."""
    lines: dict[float, list[_Letter]] = defaultdict(list)
    for letter in letters:
        lines[letter.y].append(letter)
    rest = " ".join(text.split())
    for _, line in sorted(lines.items(), reverse=True):
        said = "".join(letter.text for letter in sorted(line, key=lambda letter: letter.x))
        for letter in re.sub(rf"{_GAP}* [ {_GAP}]*", " ", said).strip(f" {_GAP}"):
            if letter == _GAP:
                rest = rest.removeprefix(" ")
            elif rest.startswith(letter):
                rest = rest[1:]
            else:
                return None
        rest = rest.lstrip()
    return rest


def _within(letter: _Letter, rects: Iterable[Rect]) -> bool:
    left, bottom, right, top = letter.area
    x, y = (left + right) / 2, (bottom + top) / 2
    return any(rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3] for rect in rects)


def _read_back(data: bytes, expected: Sequence[_Expected]) -> None:
    """Raises at the first place where the file does not say what the packet says, or says more."""
    with closing(pdfium.PdfDocument(data)) as document:
        reader = PdfReader(io.BytesIO(data))
        if len(document) != len(expected) or reader.trailer["/Root"].keys() - _OF_THE_FILE:
            raise PacketError("read_back_failed", form=expected[-1].form, line=None)
        for want, page in zip(expected, reader.pages, strict=True):
            if page.keys() - _OF_A_PAGE:  # a note over an amount, or a page of twice the size, is not in every picture of it
                raise PacketError("read_back_failed", form=want.form, line=None)
        checks = {stamp: stamp_check(data, stamp)["pages"] for stamp in {want.stamp for want in expected} - {None}}
        for index, want in enumerate(expected):
            if want.stamp and not checks[want.stamp][index]["ok"]:
                raise PacketError("stamp_failed", form=want.form, page=want.page)
        for index, want in enumerate(expected):
            with closing(pdfium.PdfDocument(want.empty)) as blank, closing(pdfium.PdfDocument(want.written)) as form:
                form.init_forms()
                with closing(document[index]) as page, closing(blank[want.number]) as empty, \
                        closing(form[want.number]) as written:
                    _compare(want, page, empty, written)


def _compare(want: _Expected, page: pdfium.PdfPage, empty: pdfium.PdfPage, written: pdfium.PdfPage) -> None:
    def fail(line: str | None) -> None:
        raise PacketError("read_back_failed", form=want.form, line=line)

    filled = {line: cell for line, cell in want.cells.items() if cell[1] != ""}
    found: dict[str, list[_Letter]] = {line: [] for line in filled}
    for letter in _entered(page, empty):
        at = next((line for line, (rects, _) in want.cells.items() if _within(letter, rects)), None)
        if at in found:
            found[at].append(letter)
        elif letter.text not in (" ", _GAP):
            fail(at)

    printed, clean, form = _print(page), _print(empty), _print(written)
    if not len(printed.rows) == len(clean.rows) == len(form.rows):
        fail(None)
    entries: list[tuple[int, int, int, int]] = []
    for line, (rects, text) in filled.items():
        if _missing(found[line], "" if text is True else text) != "":
            fail(line)
        # More ink than the form's own rules have there, or it is white or transparent.
        if not all(printed.ink(letter.area) > clean.ink(letter.area) for letter in found[line]
                   if letter.text not in (" ", _GAP)):
            fail(line)
        if text is True and not all(_TICK_INK[0] <= printed.ink(rect, -_TICK_INSET) <= _TICK_INK[1] for rect in rects):
            fail(line)
        entries += [printed.area(rect, 0.25) for rect in rects] if text is True else printed.lines(found[line], rects)

    # A letter that reaches out of the inside of its cell is cut there, 1 pt from the border, or not: pdfium leaves the clip
    # out when its box of the letters lies within, and its boxes depend on what it drew before. Both are the same entry.
    cells = [(printed.area(rect, 0.25), printed.area(rect, -BORDER_PT)) for rects, _ in filled.values() for rect in rects]

    def cut_or_not(x: int, y: int) -> bool:
        for (left, top, right, bottom), (first, _, end, _) in cells:
            if top <= y < bottom and (left <= x < first or end <= x < right):
                reach = range(x, first + 1) if x < first else range(end - 1, x + 1)  # without a gap from the inside
                return any(all(page.rows[y][i] != clean.rows[y][i] for i in reach) for page in (printed, form))
        return False

    for y, (row, blank_row, form_row) in enumerate(zip(printed.rows, clean.rows, form.rows, strict=True)):
        if row == blank_row == form_row:
            continue
        due = bytearray(blank_row)
        for left, top, right, bottom in entries:
            if top <= y < bottom:
                due[left:right] = form_row[left:right]
        if row != due:
            x = next((i for i, (a, b) in enumerate(zip(row, due, strict=True)) if a != b and not cut_or_not(i, y)), None)
            areas = ((line, printed.area(rect)) for line, (rects, _) in want.cells.items() for rect in rects)
            if x is not None:
                fail(next((line for line, (left, top, right, bottom) in areas if left <= x < right and top <= y < bottom),
                          None))


# ── a picture of a page ──────────────────────────────────────────────────────
def page_png(typeset: Typeset, key: str, page: int, *, width: int) -> bytes:
    """Page ``page`` (from 1) of a sheet as a PNG ``width`` pixels wide; a width under 600 or over 2400 becomes that.

    Raises ``KeyError`` for a sheet that is not in the packet and ``IndexError`` for a page it does not have.
    """
    sheet = typeset.sheets[key]
    if not 1 <= page <= sheet.pages:
        raise IndexError(f"{key} has {sheet.pages} pages")
    width = min(max(width, PNG_WIDTHS[0]), PNG_WIDTHS[1])
    with LOCK, closing(pdfium.PdfDocument(sheet.pdf)) as document, closing(document[sheet.numbers[page - 1] - 1]) as shown:
        with closing(shown.render(scale=(width - 0.5) / shown.get_width(), prefer_bgrx=True)) as bitmap:  # it rounds up
            width, height = bitmap.width, bitmap.height
            pixels = memoryview(bytes(bitmap.buffer)).cast("I")  # one number for each pixel; such rows have no padding
    # A form has a few inks and their edges, about 1,000 shades. Told apart by fewer bits they fit a palette of 256, each
    # with its commonest shade, so white stays white and black black.
    shades = Counter(pixels)
    for bits in range(8, 0, -1):
        mask = 0x010101 * (0xFF << (8 - bits) & 0xFF)
        palette: dict[int, int] = {}
        for shade, _ in shades.most_common():
            palette.setdefault(shade & mask, shade)
        if len(palette) <= 256:
            break
    place = {shade: index for index, shade in enumerate(palette)}
    indexes = bytes(map({shade: place[shade & mask] for shade in shades}.__getitem__, pixels))
    rows = b"".join(b"\0" + indexes[y * width:(y + 1) * width] for y in range(height))
    return (_PNG_SIGNATURE + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + _png_chunk(b"PLTE", b"".join((shade & 0xFFFFFF).to_bytes(3, "big") for shade in palette.values()))
            + _png_chunk(b"IDAT", zlib.compress(rows, 6)) + _png_chunk(b"IEND", b""))
