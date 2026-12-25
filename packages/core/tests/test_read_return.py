"""read_return: a filed return read back from fields, from a printed copy, and from typed lines. Synthetic data only."""
from __future__ import annotations

import io
import os
import random
import re
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from pypdf import PageObject, PdfReader, PdfWriter, Transformation
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject
from reportlab.pdfgen import canvas

import taxfill_core.read_return as rr
from pdf_fixtures import make_acroform_pdf
from taxfill_core.compute.lines import count_lines
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import REHEARSAL_STAMP, fill_form
from taxfill_core.line_boxes import federal_pack, line_boxes
from taxfill_core.read_return import (
    BLOCKING_CODES,
    COUNT_LINES,
    KEY_LINES,
    PARENTHESES_LINES,
    READABLE_FORMS,
    FiledReturn,
    combine,
    filed_from_entries,
    read_return,
    read_return_bytes,
)
from taxfill_core.verify import read_pdf_fields

NAME, SURNAME, SSN = "Quillon", "Zyzzyva", "999-88-4586"


def blank_of(form_key: str, year: int = 2025) -> Path:
    pack = federal_pack(form_key, year)
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} {form_key} blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


def sample(form_key: str, seed: int, share: float = 0.6) -> tuple[dict, dict[str, int], dict[str, bool]]:
    """Fill values, the amounts and the checkbox states they make, for a random but valid form."""
    rng = random.Random(f"{form_key}{seed}")
    amounts, options = {}, {}
    boxes: dict[str, bool] = {}
    for f in federal_pack(form_key, 2025).fields:
        if f.type == "money" and rng.random() < share:
            amounts[f.line] = rng.choice([0, rng.randint(1, 9), rng.randint(10, 999), rng.randint(1000, 999_999),
                                          -rng.randint(1, 99_999)])
        elif f.type == "checkbox":
            boxes[f.line] = False
            group = "filing" if f.line.startswith("filing_status.") and "election" not in f.line else None
            options.setdefault(group or f.group or f.field, []).append(f.line)
    for group, lines in options.items():
        if group == "filing" or rng.random() < share:
            boxes[rng.choice(lines)] = True
    if not amounts and not any(boxes.values()):  # Form 8843 has no amounts
        boxes[next(iter(boxes))] = True
    return {**amounts, **{line: True for line, on in boxes.items() if on}}, amounts, boxes


def filled(form_key: str, values: dict, out: Path) -> Path:
    lines = {f.line for f in federal_pack(form_key, 2025).fields}
    who = {"name": f"{NAME} {SURNAME}", "name.first": NAME, "name.last": SURNAME, "identifying_number": SSN}
    fill_form(federal_pack(form_key, 2025), {**{k: v for k, v in who.items() if k in lines}, **values},
              blank_of(form_key), out)
    return out


def printed(source: Path, out: Path) -> Path:
    """The file as a print-to-PDF gives it: every field drawn into the page, no field left."""
    document = pdfium.PdfDocument(str(source))
    document.init_forms()
    for page in document:
        assert pdfium_c.FPDFPage_Flatten(page.raw, pdfium_c.FLAT_PRINT) != pdfium_c.FLATTEN_FAIL
    document.save(str(out))
    document.close()
    return out


def joined(out: Path, *sources: Path) -> Path:
    writer = PdfWriter()
    for source in sources:
        writer.append(str(source))
    writer.write(str(out))
    return out


def codes(result: FiledReturn) -> list[str]:
    return [p.code for p in result.problems]


def read(path: Path) -> FiledReturn:
    return read_return_bytes(path.read_bytes())


def assert_read(result: FiledReturn, form_key: str, amounts: dict, boxes: dict, *, confirm: bool = False) -> None:
    assert result.ok, result.problems
    form = result.forms[form_key]
    assert form.unread == []
    money = {f.line for f in federal_pack(form_key, 2025).fields if f.type == "money"}
    assert {k: v.amount for k, v in form.lines.items() if k in money and v.raw} == amounts
    assert {k for k, v in form.lines.items() if k in money and not v.raw} == money - set(amounts)
    assert {k: b.checked for k, b in form.boxes.items()} == boxes
    assert {v.confirm for v in [*form.lines.values(), *form.boxes.values()]} <= {confirm}


# ── fields ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("form_key", READABLE_FORMS)
def test_an_official_form_reads_back_as_it_was_filled(tmp_path, form_key):
    values, amounts, boxes = sample(form_key, 1)
    path = filled(form_key, values, tmp_path / "f.pdf")
    result = read(path)
    assert_read(result, form_key, amounts, boxes)
    # The same answer as the verifier's own dump of the file.
    dump, pack = read_pdf_fields(path), federal_pack(form_key, 2025)
    for f in pack.fields:
        if f.type == "money":
            assert result.forms[form_key].lines[f.line].raw == dump[f"{pack.acroform_root}.{f.field}"], f.line


def test_the_whole_return_in_one_file_with_clashing_and_renamed_fields(tmp_path):
    keys = ("f1040", "sched_1", "sched_b", "sched_d", "f8949", "sched_8812")
    truth = {k: sample(k, 7) for k in keys}
    parts = [filled(k, truth[k][0], tmp_path / f"{k}.pdf") for k in keys]

    clash = joined(tmp_path / "clash.pdf", *parts)      # several forms own topmostSubform[0].Page1[0].f1_02[0]
    prefixed = PdfWriter()
    for i, part in enumerate(parts):
        reader = PdfReader(str(part))
        reader.add_form_topname(f"doc{i}")
        prefixed.append(reader)
    prefixed.write(str(tmp_path / "prefixed.pdf"))
    renamed = PdfWriter(clone_from=str(clash))          # names that mean nothing
    count = 0
    for page in renamed.pages:
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            for key in ("/V", "/FT", "/Ff"):
                node = annot
                while key not in annot and node.get("/Parent") is not None:
                    node = node["/Parent"].get_object()
                    if key in node:
                        annot[NameObject(key)] = node[key]
            annot.pop("/Parent", None)
            count += 1
            annot[NameObject("/T")] = TextStringObject(f"Text{count}")
    renamed.write(str(tmp_path / "renamed.pdf"))
    bare = PdfWriter()                                   # the pages alone: no /AcroForm at all
    for part in parts:
        for page in PdfReader(str(part)).pages:
            bare.add_page(page)
    bare.write(str(tmp_path / "bare.pdf"))

    for path in (clash, tmp_path / "prefixed.pdf", tmp_path / "renamed.pdf", tmp_path / "bare.pdf"):
        result = read(path)
        assert result.form == "1040" and result.filing_status is not None
        for k in keys:
            assert_read(result, k, truth[k][1], truth[k][2])


def test_checkboxes_tied_together_by_the_joining_program_ask_for_confirmation(tmp_path):
    """macOS gives every widget of one name the first one's state when it joins PDFs."""
    a = filled("f1040", {"12a.you_dependent": True, "1a": 5, "filing_status.single": True}, tmp_path / "a.pdf")
    b = filled("sched_1", {"1": 7}, tmp_path / "b.pdf")
    writer = PdfWriter(clone_from=str(joined(tmp_path / "j.pdf", a, b)))
    seen: dict[str, tuple] = {}
    for page in writer.pages:
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if rr._inherited(annot, "/FT") != "/Btn":
                continue
            name = rr._widget_qualified_name(annot) + str(sorted(annot["/AP"]["/N"].keys()))
            state = seen.setdefault(name, (annot["/AS"], rr._inherited(annot, "/V") or NameObject("/Off")))
            annot[NameObject("/AS")], annot[NameObject("/V")] = state
    writer.write(str(tmp_path / "tied.pdf"))
    result = read(tmp_path / "tied.pdf")
    wrong = result.forms["sched_1"].boxes["14.storage_fees_only"]
    assert wrong.checked and wrong.confirm           # what the file shows, and not to be trusted
    assert "linked_fields" in codes(result)
    assert not result.forms["f1040"].lines["1a"].confirm and not result.forms["sched_1"].lines["1"].confirm


def test_a_value_moved_off_its_line_is_unread(tmp_path):
    path = filled("f1040", {"1a": 100, "24": 200, "filing_status.single": True}, tmp_path / "a.pdf")
    writer = PdfWriter(clone_from=str(path))
    box = line_boxes("f1040", 2025, download=False)["1b"].rects[0].pdf
    for ref in writer.pages[0]["/Annots"]:
        annot = ref.get_object()
        if rr._inherited(annot, "/V") == "100":
            annot[NameObject("/Rect")] = ArrayObject([FloatObject(v) for v in box])
    writer.write(str(tmp_path / "moved.pdf"))
    form = read(tmp_path / "moved.pdf").forms["f1040"]
    assert {"1a", "1b"} <= set(form.unread) and form.lines["24"].amount == 200


def test_a_checkbox_whose_value_and_look_disagree_is_unread(tmp_path):
    path = filled("f1040", {"1a": 100, "12c": True, "filing_status.single": True}, tmp_path / "a.pdf")
    writer = PdfWriter(clone_from=str(path))
    changed = 0
    for page in writer.pages:
        for ref in page["/Annots"]:
            annot = ref.get_object()
            if annot.get("/AS") == "/1" and page is writer.pages[1]:
                annot[NameObject("/AS")] = NameObject("/Off")
                changed += 1
    assert changed == 1
    writer.write(str(tmp_path / "b.pdf"))
    assert "12c" in read(tmp_path / "b.pdf").forms["f1040"].unread


def test_text_typed_over_the_form_leaves_its_line_unread(tmp_path):
    path = filled("f1040", {"1a": 100, "24": 200, "filing_status.single": True}, tmp_path / "a.pdf")
    writer = PdfWriter(clone_from=str(path))
    box = line_boxes("f1040", 2025, download=False)["1a"].rects[0].pdf
    note = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/FreeText"),
        NameObject("/Rect"): ArrayObject([FloatObject(v) for v in box]),
        NameObject("/Contents"): TextStringObject("999"), NameObject("/DA"): TextStringObject("/Helv 9 Tf 0 g"),
    })
    writer.pages[0]["/Annots"].append(writer._add_object(note))
    writer.write(str(tmp_path / "b.pdf"))
    result = read(tmp_path / "b.pdf")
    assert result.forms["f1040"].unread == ["1a"] and "typed_over_form" in codes(result)


# ── a printed copy, read by position ─────────────────────────────────────────


@pytest.mark.parametrize("form_key", READABLE_FORMS)
@pytest.mark.parametrize("seed", [2, 3])
def test_a_printed_copy_reads_by_position(tmp_path, form_key, seed):
    values, amounts, boxes = sample(form_key, seed, 1.0 if seed == 2 else 0.3)
    result = read(printed(filled(form_key, values, tmp_path / "f.pdf"), tmp_path / "p.pdf"))
    assert_read(result, form_key, amounts, boxes, confirm=True)
    assert "needs_confirmation" in codes(result)


def _laid(page: PageObject, turn: int, rotate: int, scale: float) -> PageObject:
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    out = PageObject.create_blank_page(None, h if turn % 2 else w, w if turn % 2 else h)
    move = {0: (0, 0), 1: (h, 0), 2: (w, h), 3: (0, w)}[turn]
    place = Transformation().scale(scale).translate(w * (1 - scale) / 2, h * (1 - scale) / 2)
    out.merge_transformed_page(page, place.rotate(90 * turn).translate(*move))
    out[NameObject("/Rotate")] = NumberObject(rotate)
    return out


@pytest.mark.parametrize(("turn", "rotate", "scale"), [(0, 0, 0.94), (0, 0, 1.03), (1, 90, 1), (2, 180, 1), (1, 0, 1)])
@pytest.mark.parametrize("form_key", ["f1040nr", "sched_nec"])
def test_a_printed_copy_that_was_scaled_or_turned(tmp_path, form_key, turn, rotate, scale):
    values, amounts, boxes = sample(form_key, 4)
    writer = PdfWriter()
    for page in PdfReader(str(printed(filled(form_key, values, tmp_path / "f.pdf"), tmp_path / "p.pdf"))).pages:
        writer.add_page(_laid(page, turn, rotate, scale))
    writer.write(str(tmp_path / "t.pdf"))
    assert_read(read(tmp_path / "t.pdf"), form_key, amounts, boxes, confirm=True)


@pytest.mark.parametrize("form_key", ["f1040", "sched_d", "sched_nec", "f8949"])
def test_other_programs_fonts_and_places_give_the_amount_or_nothing(tmp_path, form_key):
    """Amounts set by another program: other faces, sizes and offsets, commas and cents, some too wide for the box.

    A line may be unread. An amount that was not printed on that line may never come out."""
    right = 0
    for seed in range(6):
        rng = random.Random(seed)
        font, truth = rng.choice(["Helvetica", "Courier", "Times-Roman", "Helvetica-Bold"]), {}
        writer = PdfWriter()
        for number, page in enumerate(PdfReader(str(blank_of(form_key))).pages, 1):
            buffer = io.BytesIO()
            sheet = canvas.Canvas(buffer, pagesize=(float(page.mediabox.width), float(page.mediabox.height)))
            for line, box in line_boxes(form_key, 2025, download=False).items():
                if box.page != number or box.type != "money" or rng.random() < 0.4:
                    continue
                n = rng.choice([rng.randint(0, 9), rng.randint(10, 99_999), rng.randint(1000, 9_999_999)])
                text = rng.choice([str(n), f"{n:,}", f"{n:,}.00", f"({n:,})"])
                size = rng.choice([7, 8, 9, 10])
                sheet.setFont(font, size)
                x0, y0, x1, _ = box.rects[0].pdf
                x = x1 - 2 - sheet.stringWidth(text, font, size) if rng.random() < 0.8 else x0 + 2
                sheet.drawString(x + rng.uniform(-3, 3), y0 + 2 + rng.uniform(-1.5, 1.5), text)
                truth[line] = -n if "(" in text else n
            sheet.showPage()
            sheet.save()
            page.pop("/Annots", None)
            page.merge_page(PdfReader(io.BytesIO(buffer.getvalue())).pages[0])
            writer.add_page(page)
        writer.write(str(tmp_path / "o.pdf"))
        result = read(tmp_path / "o.pdf")
        for line, value in result.forms[form_key].lines.items():
            assert value.amount == truth.get(line), (seed, line, value.raw)
            right += value.amount is not None
    assert right > 60


def test_hidden_or_drawn_values_are_unread(tmp_path):
    """White text and a value drawn as lines: the text layer and the page image disagree."""
    page = PdfReader(str(blank_of("sched_b"))).pages[0]
    boxes = line_boxes("sched_b", 2025, download=False)
    page.pop("/Annots")
    buffer = io.BytesIO()
    sheet = canvas.Canvas(buffer, pagesize=(612, 792))
    at = {line: boxes[line].rects[0].pdf for line in ("2", "4", "6")}
    sheet.setFont("Helvetica", 9)
    sheet.drawString(at["2"][0] + 20, at["2"][1] + 2, "500")
    sheet.setFillGray(1)
    sheet.drawString(at["4"][0] + 20, at["4"][1] + 2, "900")
    sheet.setLineWidth(1.5)
    for i in range(3):
        sheet.line(at["6"][0] + 10 + 8 * i, at["6"][1] + 3, at["6"][0] + 15 + 8 * i, at["6"][1] + 9)
    sheet.save()
    page.merge_page(PdfReader(io.BytesIO(buffer.getvalue())).pages[0])
    writer = PdfWriter()
    writer.add_page(page)
    writer.write(str(tmp_path / "h.pdf"))
    form = read(tmp_path / "h.pdf").forms["sched_b"]
    assert form.lines["2"].amount == 500 and {"4", "6"} <= set(form.unread)


# ── nothing private comes back ───────────────────────────────────────────────


@pytest.mark.parametrize("how", ["fields", "print"])
def test_names_ids_and_bank_numbers_never_come_back(tmp_path, how):
    secrets = {"name.first": NAME, "name.last": SURNAME, "identifying_number": SSN, "occupation": "Falconer",
               "mailing_address.street": "77 Hollyhock Row", "mailing_address.city": "Umbertown", "35b": "021000021",
               "35d": "445566778", "phone": "5550142236", "dependent_1.first_name": "Oriel",
               "dependent_1.ssn": "999-88-4587", "filing_status.single": True, "1a": 60_000}
    parts = [filled("f1040nr", secrets, tmp_path / "a.pdf"),
             filled("sched_b", {"interest_1.payer": "Wexcombe Bank", "interest_1.amount": 12}, tmp_path / "b.pdf"),
             filled("sched_oi", {"a": "China", "b": SURNAME, "e": "F-1", "h.2025": "365", "treaty_1.country": "China",
                                 "treaty_1.article": "20(c)", "treaty_1.exempt_amount": 5000,
                                 "g.visit_1.entered": "01/15"}, tmp_path / "c.pdf")]
    path = joined(tmp_path / "all.pdf", *parts)
    if how == "print":
        path = printed(path, tmp_path / "print.pdf")
    result = read(path)
    assert result.ok and result.forms["f1040nr"].lines["1a"].amount == 60_000
    told = result.model_dump_json().casefold()
    for secret in (NAME, SURNAME, "999884586", "999-88", "falconer", "hollyhock", "umbertown", "021000021",
                   "445566778", "5550142236", "oriel", "999884587", "wexcombe"):
        assert secret.casefold() not in told, secret
    oi = result.forms["sched_oi"]
    assert {k: oi.lines[k].raw.casefold() for k in ("a", "e", "h.2025", "treaty_1.article", "g.visit_1.entered")} == {
        "a": "china", "e": "f-1", "h.2025": "365", "treaty_1.article": "20(c)", "g.visit_1.entered": "01/15"}
    assert "b" in oi.unread                          # a surname where a country belongs


@pytest.mark.parametrize(("form", "line", "good", "bad"), [
    ("f8949", "short_term.1.row01.b", ["Various", "INHERITED", "01/15/2025", "1/5/25", "01152025", "20250115", "2025-01-15"],
     ["Marguerite", "Mei Lin", "12345678", "13012025", "02/30/2025", "99/99"]),
    ("f8949", "short_term.1.row01.f", ["B", "BOQ", "B, W", "BW"], ["LEE", "ANN", "WB", "BB", "A"]),
    ("sched_nec", "16.row1.c", ["03/04/2025"], ["Olsen"]),
    ("sched_oi", "a", ["China", "P.R. CHINA", "Korea, South", "Canada and France", "Côte d'Ivoire", "Mexico / U.S.A."],
     ["Marguerite", "Mei Lin", "China, Mei Lin", "CHINA 5", ""]),
    ("sched_oi", "e", ["F-1", "f1", "F-1 OPT", "J-1 (08/15/2023)", "Permanent resident", "None"],
     ["Marguerite", "Lee F-1", "F-1 12345678", "OK"]),
    ("sched_oi", "h.2025", ["365", "120 days"], ["999"]),
    ("sched_oi", "g.visit_1.entered", ["01/15", "02/29"], ["15/40"]),
    ("f8843", "1a", ["F-1 08/15/2023", "J1"], ["Ann"]), ("f8843", "11.2024", ["F", "J"], ["Al"]),
    ("f8843", "2", ["India"], ["Ann Lee"]), ("f8843", "3a", ["India"], ["Q1234567"]),
])
def test_text_comes_from_closed_lists(form, line, good, bad):
    said = lambda raw: rr._text(form, line, raw, rr._Private())  # noqa: E731
    assert [g for g in good if said(g) is None] == [] and [b for b in bad if said(b) is not None] == []


def _with_value(path: Path, line: str, value: str, out: Path) -> Path:
    pack = federal_pack("f1040", 2025)
    name = f"{pack.acroform_root}.{next(f.field for f in pack.fields if f.line == line)}"
    writer = PdfWriter(clone_from=str(path))
    for page in writer.pages:
        for ref in page["/Annots"]:
            if rr._widget_qualified_name(ref.get_object()) == name:
                ref.get_object()[NameObject("/V")] = TextStringObject(value)
    writer.write(str(out))
    return out


@pytest.mark.parametrize(("value", "amount"), [
    ("1,234", 1234), ("$1,234.50", 1235), ("(500)", -500), ("-500", -500), ("-0-", 0), ("0", 0),
    ("999884586", None), ("999-88-4586", None), ("see stmt 1", None), ("1e5", None), ("1,23", None), ("12 34", None),
    ("NaN", None), ("445566", None), ("٣٤", None), ("(500", None),
])
def test_what_an_amount_box_may_hold(tmp_path, value, amount):
    path = filled("f1040", {"24": 1, "35d": "445566", "filing_status.single": True}, tmp_path / "a.pdf")
    result = read(_with_value(path, "1a", value, tmp_path / "b.pdf"))
    form = result.forms["f1040"]
    if amount is None:                               # an ID, the account number, words, or no plain amount
        assert form.unread == ["1a"] and value not in result.model_dump_json()
    else:
        assert form.lines["1a"].amount == amount and form.unread == []


# ── what is refused, and why ─────────────────────────────────────────────────


def _refused(result: FiledReturn, code: str) -> None:
    assert not result.ok and result.forms == {} and result.form is None
    assert codes(result) == [code] and code in BLOCKING_CODES


def test_other_years_forms_and_empty_blanks():
    for year, key, code in ((2024, "f1040", "other_year"), (2025, "f1040x", "amended_return"),
                            (2025, "f1040", "empty_form"), (2025, "f4868", "not_a_return"),
                            (2025, "f8863", "not_a_return")):
        _refused(read(blank_of(key, year)), code)


def test_a_stamped_draft_a_scan_and_a_locked_file(tmp_path):
    path = filled("f1040", {"1a": 100, "filing_status.single": True}, tmp_path / "a.pdf")
    stamp = io.BytesIO()
    sheet = canvas.Canvas(stamp, pagesize=(612, 792))
    sheet.drawString(200, 770, REHEARSAL_STAMP)
    sheet.save()
    writer = PdfWriter(clone_from=str(path))
    writer.pages[0].merge_page(PdfReader(stamp).pages[0])
    writer.write(str(tmp_path / "draft.pdf"))
    _refused(read(tmp_path / "draft.pdf"), "draft")

    scan = canvas.Canvas(str(tmp_path / "scan.pdf"), pagesize=(612, 792))
    for page in pdfium.PdfDocument(str(path)):
        scan.drawInlineImage(page.render(scale=1).to_pil(), 0, 0, 612, 792)
        scan.showPage()
    scan.save()
    _refused(read(tmp_path / "scan.pdf"), "scanned")

    for password, ok in (("", True), ("secret", False)):
        writer = PdfWriter(clone_from=str(path))
        writer.encrypt(user_password=password, owner_password="owner", algorithm="RC4-128")
        writer.write(str(tmp_path / "locked.pdf"))
        result = read(tmp_path / "locked.pdf")
        if ok:                                       # only printing or copying is restricted
            assert result.forms["f1040"].lines["1a"].amount == 100
        else:
            _refused(result, "encrypted")


def test_copies_missing_pages_and_two_returns(tmp_path):
    status = {"filing_status.single": True}
    one = filled("f1040", {"1a": 100, "24": 7, **status}, tmp_path / "1.pdf")
    two = filled("f1040", {"1a": 200, **status}, tmp_path / "2.pdf")
    nr = filled("f1040nr", {"1a": 200, **status}, tmp_path / "3.pdf")
    _refused(read(joined(tmp_path / "x.pdf", one, two)), "two_returns")
    _refused(read(joined(tmp_path / "x.pdf", one, nr)), "two_returns")
    assert read(joined(tmp_path / "x.pdf", one, one)).forms["f1040"].lines["1a"].amount == 100
    again = printed(_with_value(one, "1a", "100.00", tmp_path / "4.pdf"), tmp_path / "5.pdf")
    twice = read(joined(tmp_path / "x.pdf", one, again))  # the fillable file and its print
    assert twice.ok and not twice.forms["f1040"].lines["1a"].confirm
    assert read(joined(tmp_path / "x.pdf", blank_of("f1040"), one)).forms["f1040"].lines["1a"].amount == 100

    sales = [filled("f8949", {"short_term.2.h": n}, tmp_path / f"s{n}.pdf") for n in (5, 6)]
    result = read(joined(tmp_path / "x.pdf", one, *sales))
    assert result.forms["f8949"].lines["short_term.2.h"].amount == 5
    assert result.copies["f8949"][0].lines["short_term.2.h"].amount == 6 and "several_copies" in codes(result)

    writer = PdfWriter()
    writer.add_page(PdfReader(str(one)).pages[0])
    writer.write(str(tmp_path / "first.pdf"))
    result = read(tmp_path / "first.pdf")
    assert "page_missing" in codes(result) and "24" in result.forms["f1040"].unread
    assert "24" not in result.forms["f1040"].lines   # not read is never blank


def test_without_the_official_blank(tmp_path, monkeypatch):
    path = filled("f1040", {"1a": 100, "filing_status.single": True}, tmp_path / "a.pdf")
    flat = printed(path, tmp_path / "b.pdf")
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "none"))
    rr._boxes_on_disk.cache_clear()
    try:
        assert read(path).forms["f1040"].lines["1a"].amount == 100  # the official names are enough
        result = read(flat)
        _refused(result, "blank_needed")
        assert result.problems[0].params == {"forms": ["f1040"]}
        monkeypatch.undo()
        assert read(flat).forms["f1040"].lines["1a"].amount == 100  # that it was missing is not remembered
    finally:
        rr._boxes_on_disk.cache_clear()


def test_a_synthetic_form_without_any_blank(tmp_path, monkeypatch):
    """No official blank needed: the printed words and the official field names of a made-up Schedule B."""
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "none"))
    rr._boxes_on_disk.cache_clear()
    pack = federal_pack("sched_b", 2025)
    kids: dict[str, int] = {}
    specs = []
    for i, f in enumerate(pack.fields):
        kids[f.field] = kids.get(f.field, 0) + 1
        spot = {"x": 60 + 130 * (i % 4), "y": 700 - 30 * (i // 4), "name": f"{pack.acroform_root}.{f.field}"}
        specs.append({**spot, "kind": "checkbox", "on_value": f.on_state, "size": 9} if f.type == "checkbox" else
                     {**spot, "width": 100, "height": 12, "value": "1,250" if f.line == "4" else ""})
    path = make_acroform_pdf(tmp_path / "s.pdf", specs, draw_labels=False, texts=[
        (1, 40, 765, "SCHEDULE B (Form 1040) 2025"), (1, 40, 20, "Schedule B (Form 1040) 2025")])
    try:
        result = read(path)
    finally:
        rr._boxes_on_disk.cache_clear()
    assert result.ok and result.forms["sched_b"].lines["4"].amount == 1250 and "main_form_missing" in codes(result)


# ── hostile files, in the separate process ───────────────────────────────────


def _pdf(content: bytes, *, catalog: bytes = b"", page: bytes = b"", filters: bytes = b"", kids: bytes = b"3 0 R",
         more: tuple[bytes, ...] = ()) -> bytes:
    objects = [b"<</Type/Catalog/Pages 2 0 R" + catalog + b">>", b"<</Type/Pages/Kids[" + kids + b"]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1<</Type/Font/Subtype/Type1"
               b"/BaseFont/Helvetica>>>>>>/Contents 4 0 R" + page + b">>",
               b"<</Length %d%s>>stream\n" % (len(content), filters) + content + b"\nendstream", *more]
    out, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    table = b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + table + \
        b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, len(out))


def _packed(piece: bytes, times: int, first: bytes = b"") -> bytes:
    """``first`` and ``times`` copies of ``piece``, compressed without holding them all in memory."""
    packer = zlib.compressobj(9)
    return b"".join([packer.compress(first), *(packer.compress(piece) for _ in range(times)), packer.flush()])


_TITLE = b"BT /F1 9 Tf 40 765 Td (Form 1040 \\(2025\\) U.S. Individual Income Tax Return) Tj ET "
_WORDS = b"BT /F1 9 Tf 40 700 Td (Nothing to see) Tj ET"
_FLATE = b"/Filter/FlateDecode"
HOSTILE = {
    "empty": (b"", "not_a_pdf"),
    "not a pdf": (b"hello" * 100, "not_a_pdf"),
    "garbage": (b"%PDF-1.7\n" + bytes(range(256)) * 50, "damaged"),
    "page tree loop": (_pdf(_TITLE, kids=b"2 0 R"), "damaged"),
    "stream bomb": (_pdf(_packed(b" " * 1_000_000, 600), filters=_FLATE), "too_much_memory"),
    "drawing bomb": (_pdf(_packed(b"0 0 m 600 700 l S " * 60_000, 100, _TITLE), filters=_FLATE),
                     ("too_much_memory", "too_slow")),
    "deep nesting": (_pdf(_TITLE, page=b"/X " + b"[" * 100_000 + b"]" * 100_000), "damaged"),
    "field loop": (_pdf(_TITLE, page=b"/Annots[5 0 R]", catalog=b"/AcroForm<</Fields[5 0 R]>>", more=(
        b"<</Type/Annot/Subtype/Widget/Rect[0 0 9 9]/T(a)/Parent 6 0 R>>", b"<</T(b)/Parent 5 0 R/Kids[5 0 R]>>")),
        "layout_unknown"),
    "too many fields": (_pdf(_TITLE, page=b"/Annots[" + b"5 0 R " * 100_000 + b"]", more=(
        b"<</Type/Annot/Subtype/Widget/FT/Tx/Rect[0 0 9 9]/T(a)>>",)), "too_complex"),
    "script": (_pdf(_WORDS, catalog=b"/OpenAction<</S/JavaScript/JS(while\\(1\\){})>>"), "not_a_return"),
    "attachment": (_pdf(_WORDS, catalog=b"/Names<</EmbeddedFiles<</Names[(a.exe) 5 0 R]>>>>/Collection<<>>",
                        more=(b"<</Type/Filespec/F(a.exe)>>",)), "not_a_return"),
    "a senior form": (_pdf(b"BT /F1 9 Tf 40 765 Td (Form 1040-SR \\(2025\\) U.S. Income Tax Return for Seniors) Tj ET"),
                      "form_not_supported"),
    "another layout": (_pdf(_TITLE), "layout_unknown"),
    "transcript": (_pdf(b"BT /F1 9 Tf 40 700 Td (Tax Return Transcript) Tj ET"), "transcript"),
}


@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_files_end_in_a_code(tmp_path, name):
    data, code = HOSTILE[name]
    pack = federal_pack("f1040", 2025)
    if code == "layout_unknown" and cached_blank_path(pack.source_url, pack.pdf_sha256) is None:
        code = "blank_needed"  # the official blank tells the layouts apart; without it the reader asks for it
    (tmp_path / "h.pdf").write_bytes(data)
    result = read_return(tmp_path / "h.pdf", memory_mb=512)
    assert not result.ok and codes(result)[0] in ((code,) if isinstance(code, str) else code), codes(result)


def test_the_worker_reads_a_real_form_and_keeps_its_limits(tmp_path):
    path = filled("f1040", {"1a": 100, "filing_status.mfs": True}, tmp_path / "a.pdf")
    result = read_return(path)
    assert result == read(path) and result.filing_status == "mfs"
    _refused(read_return(path, timeout=0.05), "too_slow")
    _refused(read_return(path, memory_mb=20), "too_much_memory")
    _refused(read_return(tmp_path / "missing.pdf"), "file_missing")
    _refused(read_return(tmp_path), "file_missing")
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "pipe")
        _refused(read_return(tmp_path / "pipe"), "file_missing")
    with (tmp_path / "big.pdf").open("wb") as f:
        f.truncate(rr.MAX_BYTES + 1)
    _refused(read_return(tmp_path / "big.pdf"), "too_big")
    _refused(read_return(path, 2024), "year_not_supported")


def test_bytes_reach_the_worker_without_a_file(tmp_path, monkeypatch):
    path = filled("f1040", {"1a": 100, "filing_status.single": True}, tmp_path / "a.pdf")
    data, before = path.read_bytes(), read(path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "none"))    # a temporary file would fail
    assert read_return(data) == before
    big = data + b"\n" * 5_000_000                     # far more than a pipe holds
    for changes, code in (({"timeout": 0.05}, "too_slow"), ({"memory_mb": 20}, "too_much_memory")):
        _refused(read_return(big, **changes), code)
    _refused(read_return(b"x" * (rr.MAX_BYTES + 1)), "too_big")
    _refused(read_return(b""), "not_a_pdf")
    monkeypatch.setattr(rr, "_START", "import os;os.abort()")     # it takes nothing: the write fails, the answer does not
    _refused(read_return(big), "reader_failed")


def test_a_dead_reader_is_a_code(tmp_path, monkeypatch):
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.7")
    monkeypatch.setattr(rr, "_START", "import os;os.abort()")
    _refused(read_return(tmp_path / "a.pdf"), "reader_failed")
    monkeypatch.setattr(rr, "_START", "print('{\"ok\": true, \"evil\": 1}')")
    _refused(read_return(tmp_path / "a.pdf"), "reader_failed")


def test_scripts_and_attachments_in_a_real_return_are_noticed(tmp_path):
    path = filled("f1040", {"1a": 100, "filing_status.single": True}, tmp_path / "a.pdf")
    assert codes(read(path)) == []                   # the IRS's own viewer scripts are not news
    writer = PdfWriter(clone_from=str(path))
    writer.add_js("app.alert('hi');")
    writer.add_attachment("a.txt", b"x")
    writer.write(str(tmp_path / "b.pdf"))
    result = read(tmp_path / "b.pdf")
    assert result.ok and set(codes(result)) == {"scripts_not_run", "attachments_not_read"}


def test_the_reader_needs_no_server_package():
    code = "import sys, taxfill_core.read_return; print(any(m.split('.')[0] in ('mcp', 'fastapi') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout == "False\n"


# ── typed lines ──────────────────────────────────────────────────────────────


def test_typed_lines_become_a_filed_return():
    result = filed_from_entries("1040", {"1a": "52,300", "11a": 52300, "34": "1,204.50", "37": "", "2b": None, "17": "-0-"},
                                filing_status="single")
    form = result.forms["f1040"]
    assert result.ok and result.form == "1040" and result.filing_status == "single" and codes(result) == ["cents"]
    assert {k: v.amount for k, v in form.lines.items()} == {"1a": 52300, "11a": 52300, "34": 1205, "17": 0}
    assert {v.how for v in form.lines.values()} == {"typed"}
    assert {"37", "2b", "24"} <= set(form.unread)    # not given is not zero


def test_every_wrong_entry_is_reported_without_its_value():
    result = filed_from_entries("1040-NR", {"99": 1, "1a": "about 5k", "24": "999884586", "999-88-4586": 1, "9": True},
                                filing_status="mfj")
    assert not result.ok and result.forms == {}
    assert [(p.code, p.params.get("line")) for p in result.problems] == [
        ("unknown_line", "99"), ("not_an_amount", "1a"), ("amount_too_large", "24"), ("unknown_line", "?"),
        ("not_an_amount", "9"), ("unknown_filing_status", None)]
    assert "99988" not in result.model_dump_json() and "5k" not in result.model_dump_json()
    assert codes(filed_from_entries("1040", {})) == ["nothing_entered"]
    assert codes(filed_from_entries("540", {"1": 1})) == ["unknown_form"]
    assert codes(filed_from_entries("1040", {"1a": 1}, year=2024)) == ["year_not_supported"]


def test_combine_joins_a_return_and_its_schedules():
    main = filed_from_entries("1040-NR", {"24": 900}, filing_status="single")
    nec = filed_from_entries("sched_nec", {"15": 300})
    assert codes(nec) == ["main_form_missing"]
    whole = combine([nec, main])
    assert whole.ok and whole.form == "1040-NR" and whole.filing_status == "single" and codes(whole) == []
    assert set(whole.forms) == {"f1040nr", "sched_nec"}
    assert codes(combine([main, filed_from_entries("1040", {"24": 900})])) == ["two_returns"]
    assert codes(combine([main, filed_from_entries("1040", {"x": 1})])) == ["unknown_line"]
    assert not combine([]).ok


# ── the tables ───────────────────────────────────────────────────────────────


def _face(form_key: str) -> str:
    text = " ".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(str(blank_of(form_key))))
    return re.sub(r"\s+", " ", re.sub(r"( ?\.){3,}", " ", text)).replace("’", "'")


@pytest.mark.parametrize("form_key", READABLE_FORMS)
def test_key_lines_are_money_lines_with_the_faces_words(form_key):
    money = {f.line for f in federal_pack(form_key, 2025).fields if f.type == "money"}
    face = _face(form_key)
    for key in KEY_LINES[form_key]:
        assert key.line in money, key
        assert key.label in face, key
    assert len({k.line for k in KEY_LINES[form_key]}) == len(KEY_LINES[form_key])


@pytest.mark.parametrize("form_key", READABLE_FORMS)
def test_parentheses_lines_are_the_boxes_printed_in_parentheses(form_key):
    texts = [p.get_textpage() for p in pdfium.PdfDocument(str(blank_of(form_key)))]
    found = set()
    for line, box in line_boxes(form_key, 2025, download=False).items():
        if box.type == "money":
            x0, y0, x1, y1 = box.rects[0].pdf
            sides = [texts[box.page - 1].get_text_bounded(a, y0, b, y1) for a, b in ((x0 - 8, x0 + 3), (x1 - 3, x1 + 8))]
            if "(" in sides[0] and ")" in sides[1]:
                found.add(line)
    assert found == set(PARENTHESES_LINES.get(form_key, ()))


@pytest.mark.parametrize("year", [2025, 2026])
@pytest.mark.parametrize("form_key", READABLE_FORMS)
def test_count_lines_are_the_boxes_whose_words_ask_for_a_number(form_key, year):
    texts = [p.get_textpage() for p in pdfium.PdfDocument(str(blank_of(form_key, year)))]
    found = set()
    for line, box in line_boxes(form_key, year, download=False).items():
        if box.type == "money":
            x0, y0, _, y1 = box.rects[0].pdf
            beside = texts[box.page - 1].get_text_bounded(0, y0, x0, y1)  # line 6 of Schedule 8812 ends beside its box
            if re.search(r"Number of|whole number|or who do not have the required social security number", beside):
                found.add(line)
    assert found == count_lines(form_key, year)
    if year == 2025:
        assert found == set(COUNT_LINES.get(form_key, ()))


def test_every_code_used_is_published():
    source = Path(rr.__file__).read_text(encoding="utf-8")
    used = set(re.findall(r'_(?:problem|Refused)\(\s*"([a-z_]+)"', source))
    assert used <= BLOCKING_CODES | rr.NOTICE_CODES
    assert not BLOCKING_CODES & rr.NOTICE_CODES
