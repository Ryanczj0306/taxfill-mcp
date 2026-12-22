"""Where each line of a form is printed, for a page image with a highlight on one line.

:func:`line_boxes` answers, for every line of a federal pack, its page and the rectangles of its entry box, in PDF
points (user space, origin bottom-left) and as shares of the page a viewer shows (origin top-left, after the CropBox
and /Rotate), so a front end can lay a highlight over an image of any size. The positions are read from the official
blank's own widgets, never typed here.

Privacy: this module reads official blanks only; nothing a taxpayer entered passes through it.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.datadir import formpacks_dir, user_path
from taxfill_core.fetch import cached_blank_path, compute_sha256, fetch_pack_blank
from taxfill_core.filler import visible_box
from taxfill_core.knowledge import load_knowledge
from taxfill_core.packbuild import extract_fields
from taxfill_core.schemas.formpack import FormPack, load_pack
from taxfill_core.verify import qualified_field_name

__all__ = ["LineBox", "LineBoxError", "LineRect", "boxes_on", "federal_pack", "line_boxes", "view_box"]

Rect = tuple[float, float, float, float]

_FORM_KEY_RE = re.compile(r"[a-z0-9_]{1,40}")


class LineBoxError(ValueError):
    """The boxes cannot be given; ``code`` says why (``unknown_form``, ``blank_needed``, ``not_the_official_blank``)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class LineRect(BaseModel):
    """One entry box, twice: in PDF points and as shares of the page shown."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pdf: Rect = Field(description="(x0, y0, x1, y1) in PDF points, user space, origin bottom-left.")
    left: float = Field(description="Share of the shown page's width, from its left edge.")
    top: float = Field(description="Share of the shown page's height, from its top edge.")
    width: float
    height: float


class LineBox(BaseModel):
    """One pack line on the official blank."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    line: str
    type: str = Field(description="The pack's field type: text, checkbox or money.")
    page: int = Field(ge=1, description="1-based page of the blank.")
    rects: tuple[LineRect, ...] = Field(min_length=1)
    label: str | None = Field(default=None, description="The printed words of the line, where knowledge/ records them.")


@dataclass(frozen=True)
class Widget:
    """One AcroForm widget of a page, with its exact rectangle (extract_fields rounds it to whole points)."""

    name: str
    rect: Rect
    on_states: tuple[str, ...]
    annot: Mapping


def page_widgets(infos: Iterator[Mapping], page: object) -> list[Widget]:
    """The page's widgets. ``infos`` is ``iter(extract_fields(pdf))``: both walk the pages in the same order."""
    out: list[Widget] = []
    for ref in page.get("/Annots") or []:  # type: ignore[attr-defined]
        annot = ref.get_object()
        if annot.get("/Subtype") != "/Widget":
            continue
        if not _has_name(annot):
            continue
        info = next(infos)
        x0, y0, x1, y1 = (float(v) for v in annot["/Rect"])
        out.append(Widget(info["name"], (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)),
                          tuple(info["on_states"]), annot))
    return out


def _has_name(annot: Mapping) -> bool:
    node, hops = annot, 0
    while node is not None and hops < 64:
        if node.get("/T"):
            return True
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
        hops += 1
    return False


def shown_box(page: object) -> Rect:
    """The rectangle a viewer shows: the CropBox, cut to the MediaBox."""
    x0, y0, x1, y1 = visible_box(page)
    media = page.mediabox  # type: ignore[attr-defined]
    mx, my = sorted((float(media.left), float(media.right))), sorted((float(media.bottom), float(media.top)))
    cut = (max(x0, mx[0]), max(y0, my[0]), min(x1, mx[1]), min(y1, my[1]))
    return cut if cut[2] > cut[0] and cut[3] > cut[1] else (mx[0], my[0], mx[1], my[1])


def view_box(rect: Rect, shown: Rect, rotation: int) -> Rect:
    """``rect`` (user space) as (left, top, right, bottom) shares of the page shown, after its clockwise /Rotate."""
    x0, y0, x1, y1 = shown
    w, h = x1 - x0, y1 - y0
    a, b, c, d = (rect[0] - x0) / w, (rect[1] - y0) / h, (rect[2] - x0) / w, (rect[3] - y0) / h
    turn = rotation % 360
    if turn == 90:      # the user space's left edge is the top, its bottom edge the left
        return b, a, d, c
    if turn == 180:
        return 1 - c, b, 1 - a, d
    if turn == 270:
        return 1 - d, 1 - c, 1 - b, 1 - a
    return a, 1 - d, c, 1 - b


@lru_cache(maxsize=64)
def _pack(path: str, mtime_ns: int) -> FormPack:
    return load_pack(path)


def federal_pack(form_key: str, year: int) -> FormPack:
    """The federal pack ``formpacks/federal/<year>/<form_key>``, by its folder name (``f1040``, ``sched_b``)."""
    path = formpacks_dir() / "federal" / str(int(year)) / str(form_key) / "pack.yaml"
    if not _FORM_KEY_RE.fullmatch(str(form_key)) or not path.is_file():
        raise LineBoxError("unknown_form", f"there is no fillable {year} federal pack with that form key")
    return _pack(str(path), path.stat().st_mtime_ns)


@lru_cache(maxsize=16)
def _labels(year: int) -> dict[tuple[str, str], str]:
    lines = load_knowledge("federal", year).form_lines or {}
    return {(entry.url, entry.line): entry.printed for entry in lines.values() if entry.line is not None}


def boxes_on(pack: FormPack, pdf_path: str | Path) -> dict[str, LineBox]:
    """Every line of ``pack`` that has a widget on this PDF, in the pack's order (checkboxes that share one field are
    told apart by their on-state). :func:`line_boxes` checks that the PDF is the official blank; this does not."""
    from pypdf import PdfReader

    from taxfill_core.overlay import page_geometry

    path = user_path(pdf_path)
    infos = iter(extract_fields(path))
    by_name: dict[str, list[tuple[int, Widget]]] = {}
    frames: dict[int, tuple[Rect, int]] = {}
    for number, page in enumerate(PdfReader(str(path)).pages, 1):
        for widget in page_widgets(infos, page):
            by_name.setdefault(widget.name, []).append((number, widget))
            if number not in frames:
                frames[number] = (shown_box(page), int(page_geometry(path, number)["rotation"]))
    labels = _labels(pack.tax_year) if pack.jurisdiction == "federal" else {}
    out: dict[str, LineBox] = {}
    for field in pack.fields:
        found = by_name.get(qualified_field_name(pack, field)) or by_name.get(field.field) or []
        if field.type == "checkbox" and len(found) > 1:
            found = [f for f in found if (field.on_state or "/1") in f[1].on_states]
        if not found:
            continue
        number = found[0][0]
        rects = []
        for _, widget in (f for f in found if f[0] == number):
            left, top, right, bottom = view_box(widget.rect, *frames[number])
            rects.append(LineRect(pdf=tuple(round(v, 3) for v in widget.rect), left=round(left, 6), top=round(top, 6),
                                  width=round(right - left, 6), height=round(bottom - top, 6)))
        out[field.line] = LineBox(line=field.line, type=field.type, page=number, rects=tuple(rects),
                                  label=labels.get((pack.source_url, field.line)))
    return out


@lru_cache(maxsize=64)
def _cached_boxes(form_key: str, year: int, blank: str, sha256: str, pack_mtime: int) -> dict[str, LineBox]:
    return boxes_on(federal_pack(form_key, year), blank)


def line_boxes(form_key: str, year: int, *, blank: str | Path | None = None, download: bool = True
               ) -> dict[str, LineBox]:
    """``{line: LineBox}`` for a federal form, read from its pinned official blank.

    ``blank`` names a copy already on disk (it must be the pinned file); without it the cached blank is used, or
    downloaded from the pack's official address unless ``download`` is False. Raises :class:`LineBoxError`, or
    ``fetch.FetchError`` when a download fails.
    """
    pack = federal_pack(form_key, year)
    if blank is not None:
        path: Path | None = user_path(blank)
        if compute_sha256(path) != pack.pdf_sha256.lower():
            raise LineBoxError("not_the_official_blank", f"that PDF is not the pinned {year} blank of {pack.form}")
    else:
        path = cached_blank_path(pack.source_url, pack.pdf_sha256)
        if path is None:
            if not download:
                raise LineBoxError("blank_needed", f"the official {year} blank of {pack.form} is not on this computer")
            path = fetch_pack_blank(pack)
    source = formpacks_dir() / "federal" / str(int(year)) / form_key / "pack.yaml"
    return dict(_cached_boxes(form_key, int(year), str(path), pack.pdf_sha256, source.stat().st_mtime_ns))
