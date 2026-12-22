"""line_boxes: where each line of a form is printed, checked on rendered pages."""
from __future__ import annotations

import re

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.pdfgen import canvas

from taxfill_core.datadir import formpacks_dir
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.line_boxes import LineBoxError, federal_pack, line_boxes, shown_box, view_box
from taxfill_core.packbuild import extract_fields
from taxfill_core.render import render_pdf

CHECKED_ON_PAGES = ("f1040", "f1040nr", "sched_b", "sched_d", "sched_nec", "sched_oi", "sched_a", "f8949")
FORMS = sorted(p.parent.name for p in (formpacks_dir() / "federal" / "2025").glob("*/pack.yaml"))


def blank_of(form_key: str):
    pack = federal_pack(form_key, 2025)
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the 2025 {form_key} blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_relative_box_is_where_the_page_image_shows_it(tmp_path, rotation):
    """A black bar in a page with a CropBox and /Rotate, found again in the pixels render_pdf writes."""
    plain, turned = tmp_path / "plain.pdf", tmp_path / "turned.pdf"
    bar = (120.0, 500.0, 300.0, 520.0)
    page = canvas.Canvas(str(plain), pagesize=(612, 792))
    page.rect(bar[0], bar[1], bar[2] - bar[0], bar[3] - bar[1], stroke=0, fill=1)
    page.save()
    writer = PdfWriter(clone_from=str(plain))
    writer.pages[0].cropbox = RectangleObject((40, 60, 560, 700))
    writer.pages[0].rotate(rotation)
    writer.write(str(turned))
    left, top, right, bottom = view_box(bar, shown_box(PdfReader(str(turned)).pages[0]), rotation)
    image = Image.open(render_pdf(turned, tmp_path, dpi=144)[0].path).convert("L")
    x0, y0, x1, y1 = image.point(lambda v: 255 if v < 128 else 0).getbbox()
    assert (x0, y0, x1, y1) == pytest.approx(
        (left * image.width, top * image.height, right * image.width, bottom * image.height), abs=1.5)


@pytest.mark.parametrize("form_key", FORMS)
def test_every_pack_line_has_a_box_on_its_page(form_key):
    blank = blank_of(form_key)
    boxes = line_boxes(form_key, 2025, download=False)
    pack = federal_pack(form_key, 2025)
    assert [f.line for f in pack.fields] == list(boxes)
    rounded = {(i["name"], i["page"]): i["rect"] for i in extract_fields(blank) if i["type"] == "text"}
    names = {f.line: f"{pack.acroform_root}.{f.field}" if pack.acroform_root else f.field for f in pack.fields}
    for line, box in boxes.items():
        for rect in box.rects:
            assert 0 <= rect.left < rect.left + rect.width <= 1 and 0 <= rect.top < rect.top + rect.height <= 1
        if box.type != "checkbox" and len(box.rects) == 1:
            assert box.rects[0].pdf == pytest.approx(rounded[names[line], box.page], abs=0.51)


@pytest.mark.parametrize("form_key", CHECKED_ON_PAGES)
def test_a_filled_value_is_printed_inside_its_box(tmp_path, form_key):
    """Every money line gets its own number: pdfium's text inside the box, and ink where the page image says."""
    blank = blank_of(form_key)
    pack, boxes = federal_pack(form_key, 2025), line_boxes(form_key, 2025, download=False)
    values = {f.line: 1000 + 7 * i for i, f in enumerate(f for f in pack.fields if f.type == "money")}
    fill_form(pack, values, blank, tmp_path / "filled.pdf")
    document = pdfium.PdfDocument(str(tmp_path / "filled.pdf"))
    document.init_forms()
    for page in document:
        assert pdfium_c.FPDFPage_Flatten(page.raw, pdfium_c.FLAT_PRINT) != pdfium_c.FLATTEN_FAIL
    document.save(str(tmp_path / "flat.pdf"))
    flat = pdfium.PdfDocument(str(tmp_path / "flat.pdf"))
    texts = [page.get_textpage() for page in flat]
    after = [Image.open(p.path).convert("L") for p in render_pdf(tmp_path / "flat.pdf", tmp_path, dpi=144)]
    before = [Image.open(p.path).convert("L") for p in render_pdf(blank, tmp_path / "blank", dpi=144)]
    for line, value in values.items():
        box = boxes[line]
        rect = box.rects[0]
        x0, y0, x1, y1 = rect.pdf
        inside = texts[box.page - 1].get_text_bounded(x0 - 1, y0 - 1, x1 + 1, y1 + 1)
        assert re.sub(r"\D", "", inside) == str(value), line

        def ink(image):
            w, h = image.size
            area = image.crop((round(rect.left * w) + 3, round(rect.top * h) + 3,
                               round((rect.left + rect.width) * w) - 3, round((rect.top + rect.height) * h) - 3))
            return area.point(lambda v: 1 if v < 150 else 0).histogram()[1]

        assert ink(after[box.page - 1]) > ink(before[box.page - 1]) + 30, line


@pytest.mark.parametrize("form_key", ["f1040", "f1040nr", "sched_a", "sched_d"])
def test_the_line_number_is_printed_beside_the_box(form_key):
    document = pdfium.PdfDocument(str(blank_of(form_key)))
    texts = [page.get_textpage() for page in document]
    checked = 0
    for line, box in line_boxes(form_key, 2025, download=False).items():
        if box.type != "money" or not re.fullmatch(r"[0-9]{1,2}[a-z]?", line):
            continue
        x0, y0, _, y1 = box.rects[0].pdf
        beside = texts[box.page - 1].get_text_bounded(x0 - 32, y0 - 1, x0 + 1, y1 + 1)
        assert line in re.findall(r"[0-9]+[a-z]?", beside), (line, beside)
        checked += 1
    assert checked >= 12


def test_checkboxes_that_share_a_field_have_their_own_boxes():
    blank_of("f1040")
    boxes = line_boxes("f1040", 2025, download=False)
    places = {boxes[f"filing_status.{s}"].rects[0].pdf for s in ("single", "mfj", "mfs", "hoh", "qss")}
    assert len(places) == 5


def test_labels_come_from_knowledge():
    blank_of("f1040")
    boxes = line_boxes("f1040", 2025, download=False)
    assert "adjusted gross income" in boxes["11a"].label
    assert boxes["name.first"].label is None


def test_refusals_carry_a_code(tmp_path, monkeypatch):
    for key in ("nope", "../f1040", "fincen114"):
        with pytest.raises(LineBoxError) as caught:
            line_boxes(key, 2025, download=False)
        assert caught.value.code == "unknown_form"
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "none"))
    with pytest.raises(LineBoxError) as caught:
        line_boxes("f1040", 2025, download=False)
    assert caught.value.code == "blank_needed"
    other = tmp_path / "other.pdf"
    canvas.Canvas(str(other)).save()
    with pytest.raises(LineBoxError) as caught:
        line_boxes("f1040", 2025, blank=other)
    assert caught.value.code == "not_the_official_blank"
