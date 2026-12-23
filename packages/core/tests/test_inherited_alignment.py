"""P-048 (2026-12-23): a box that fill_form writes states its own text alignment.

/Q (0 left, 1 centred, 2 right) is an inheritable field attribute. Many state blanks set it on the field only, and the
box on the page is a kid widget below that field, without one. pdfium looks it up on the field; macOS PDFKit (Preview)
draws a filled box itself and reads /Q on the box alone, so it drew the value from the left. On Delaware's re-issued
PIT-NON 2023 the amounts of lines 61-72 stood at the left of their cells. On Oregon's OR-40 dollar boxes, a
right-aligned comb of 11 cells, 123 stood in the three cells of the millions.

The PDFKit renders were read by eye (macOS only). These tests hold what fixed them: the /Q on each written box.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from pdf_fixtures import make_acroform_pdf
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, NumberObject

from taxfill_core.fetch import OfflineFetchError, fetch_pack_blank
from taxfill_core.filler import _qualified_name, fill_form
from taxfill_core.schemas.formpack import FormPack, load_pack

STATES = Path(__file__).resolve().parents[3] / "formpacks" / "states"

# field -> (/Q on the field, /Q on its box, /Q the written box must state)
SHAPES = {
    "right": (2, None, 2),
    "centred": (1, None, 1),
    "left": (0, None, None),      # left is every viewer's default: nothing to state
    "silent": (None, None, None),
    "own": (2, 0, 0),             # a box that states its own /Q keeps it
}
PACK = FormPack.model_validate({
    "form": "ALIGNED-1", "jurisdiction": "federal", "tax_year": 2023,
    "source_url": "https://www.irs.gov/pub/irs-pdf/aligned1.pdf", "pdf_sha256": "...", "acroform_root": "p",
    "fields": [{"line": name, "field": name, "type": "text"} for name in [*SHAPES, "unwritten"]],
})


def _box_alignment(pdf: Path) -> dict[str, list[int | None]]:
    """Field name -> the /Q each of its widgets states itself, None for a widget that states none."""
    found: dict[str, list[int | None]] = {}
    for page in PdfReader(str(pdf)).pages:
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if annot.get("/Subtype") == "/Widget":
                own = annot.get("/Q")
                found.setdefault(_qualified_name(annot), []).append(None if own is None else int(own))
    return found


@pytest.fixture
def aligned_blank(tmp_path: Path) -> Path:
    """Fields with their boxes as kid widgets, /Q where SHAPES puts it; "right" has two boxes, as a page header has."""
    plain = make_acroform_pdf(tmp_path / "plain.pdf", [{"name": f"p.{name}", "hierarchical": True}
                                                       for name in [*SHAPES, "unwritten"]])
    writer = PdfWriter(clone_from=str(plain))
    annots = writer.pages[0]["/Annots"]
    for ref in list(annots):
        box = ref.get_object()
        field = box["/Parent"].get_object()
        name = str(field["/T"])
        on_field, on_box, _ = SHAPES.get(name, (2, None, None))
        for node, value in ((field, on_field), (box, on_box)):
            if value is not None:
                node[NameObject("/Q")] = NumberObject(value)
        if name == "right":
            twin = writer._add_object(DictionaryObject(box))
            field["/Kids"].append(twin)
            annots.append(twin)
    out = tmp_path / "blank.pdf"
    writer.write(out)
    return out


def test_p048_a_written_box_states_the_alignment_it_inherits(aligned_blank: Path, tmp_path: Path):
    before = _box_alignment(aligned_blank)
    assert before == {"p.right": [None, None], "p.unwritten": [None],
                      **{f"p.{name}": [on_box] for name, (_, on_box, _) in SHAPES.items() if name != "right"}}
    fill_form(PACK, {name: "123" for name in SHAPES}, aligned_blank, tmp_path / "filled.pdf")
    after = _box_alignment(tmp_path / "filled.pdf")
    assert after == {"p.right": [2, 2], "p.unwritten": [None],   # both boxes of a field; none on a box not written
                     **{f"p.{name}": [wanted] for name, (_, _, wanted) in SHAPES.items() if name != "right"}}


# pack -> its lines whose box inherits /Q 2 on the pinned blank (a box each), with a demo amount
REAL_BOXES = {
    "de/2023/pit_non": {str(line): 1000 + line for line in range(61, 73)},
    "or/2025/or40": {str(line): 123 for line in (*range(7, 20), 37, 53)},
}


@pytest.mark.network
@pytest.mark.parametrize("key", REAL_BOXES)
def test_p048_right_aligned_amounts_on_the_blanks_that_showed_it(key: str, tmp_path: Path):
    pack = load_pack(STATES / key / "pack.yaml")
    try:
        blank = Path(fetch_pack_blank(pack))
    except OfflineFetchError as exc:  # pragma: no cover - offline with a cold cache
        pytest.skip(f"cache empty and network unreachable: {exc}")
    field_of = {pf.line: pf.field for pf in pack.fields}
    shipped = _box_alignment(blank)
    assert {line: shipped[field_of[line]] for line in REAL_BOXES[key]} == {line: [None] for line in REAL_BOXES[key]}
    fill_form(pack, REAL_BOXES[key], blank, tmp_path / "filled.pdf")
    filled = _box_alignment(tmp_path / "filled.pdf")
    assert {line: filled[field_of[line]] for line in REAL_BOXES[key]} == {line: [2] for line in REAL_BOXES[key]}
